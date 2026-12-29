"""IBKR SLB borrow rate provider (free FTP usa.txt + OPRA Put-Call Parity cross-check).

Phase 1 ($0 data upgrade):
- Primary source: IBKR public FTP short-stock borrow fee table (`ftp2.interactivebrokers.com/usa.txt`)
  cached locally with configurable TTL (default 60 minutes).
- Cross-check / fallback: Implied forward & borrow rate inferred from same-expiry ATM Call/Put
  mid prices via F(T) = K + exp(rT) * (C - P) and b_impl = r - q_eff - (1/T) * ln(F(T) / S_adj).
"""

from __future__ import annotations

import ftplib
import io
import json
import logging
import math
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Optional, Tuple

logger = logging.getLogger(__name__)

DEFAULT_FTP_HOST = "ftp2.interactivebrokers.com"
DEFAULT_FTP_USER = "shortstock"
DEFAULT_FTP_PASS = ""
DEFAULT_FTP_FILE = "usa.txt"
DEFAULT_CACHE_TTL_SECONDS = 3600
DIVERGENCE_WARNING_THRESHOLD_DECIMAL = 0.015  # 1.50 percentage points annualized


def parse_ibkr_shortstock_text(text: str) -> Dict[str, Dict[str, Any]]:
    """Parse IBKR pipe-delimited usa.txt into {SYMBOL: {fee_rate_decimal, rebate_rate_decimal, available}}."""
    records: Dict[str, Dict[str, Any]] = {}
    if not text:
        return records
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split("|")
        if len(parts) < 8:
            continue
        sym = parts[0].strip().upper()
        if not sym or sym == "SYM":
            continue
        cur = parts[1].strip().upper()
        if cur and cur != "USD":
            continue
        fee_raw = parts[6].strip()
        rebate_raw = parts[5].strip()
        avail_raw = parts[7].strip().lstrip(">").replace(",", "")

        fee_pct: Optional[float] = None
        if fee_raw and fee_raw.upper() != "NA":
            try:
                val = float(fee_raw)
                if math.isfinite(val) and val >= 0.0:
                    fee_pct = val
            except ValueError:
                fee_pct = None

        rebate_pct: Optional[float] = None
        if rebate_raw and rebate_raw.upper() != "NA":
            try:
                val = float(rebate_raw)
                if math.isfinite(val):
                    rebate_pct = val
            except ValueError:
                rebate_pct = None

        available_shares: Optional[int] = None
        if avail_raw and avail_raw.upper() != "NA":
            try:
                val = int(float(avail_raw))
                if val >= 0:
                    available_shares = val
            except ValueError:
                available_shares = None

        records[sym] = {
            "symbol": sym,
            "currency": cur or "USD",
            "fee_rate_percent": fee_pct,
            "fee_rate_decimal": (fee_pct / 100.0) if fee_pct is not None else None,
            "rebate_rate_percent": rebate_pct,
            "available_shares": available_shares,
        }
    return records


def infer_implied_borrow_rate(
    *,
    spot: float,
    strike: float,
    call_mid: float,
    put_mid: float,
    risk_free_rate: float,
    time_to_expiration: float,
    dividend_yield: float = 0.0,
    discrete_dividends: Optional[Iterable[Tuple[float, float]]] = None,
) -> Dict[str, Any]:
    """Infer market-implied forward price F(T) and annualized borrow rate b_impl from ATM C/P parity."""
    inputs = (spot, strike, call_mid, put_mid, risk_free_rate, time_to_expiration, dividend_yield)
    if any(isinstance(v, bool) for v in inputs):
        return {"status": "unavailable", "reason": "boolean_input_not_allowed"}
    try:
        S, K, C, P, r, T, q = (float(v) for v in inputs)
    except (TypeError, ValueError):
        return {"status": "unavailable", "reason": "non_numeric_input"}
    if not all(math.isfinite(v) for v in (S, K, C, P, r, T, q)):
        return {"status": "unavailable", "reason": "non_finite_input"}
    if S <= 0 or K <= 0 or C < 0 or P < 0 or T <= 0:
        return {"status": "unavailable", "reason": "invalid_domain"}

    pv_divs = 0.0
    has_discrete = False
    if discrete_dividends:
        for item in discrete_dividends:
            try:
                t_div, amt = float(item[0]), float(item[1])
            except (TypeError, ValueError, IndexError):
                continue
            if math.isfinite(t_div) and math.isfinite(amt) and 0.0 < t_div < T and amt > 0.0:
                pv_divs += amt * math.exp(-r * t_div)
                has_discrete = True

    s_adj = (S - pv_divs) if has_discrete else S
    eff_q = 0.0 if has_discrete else q
    if s_adj <= 0:
        return {"status": "unavailable", "reason": "dividends_exceed_spot"}

    forward = K + math.exp(r * T) * (C - P)
    if not math.isfinite(forward) or forward <= 0:
        return {"status": "unavailable", "reason": "non_positive_implied_forward"}

    # F(T) = S_adj * exp((r - eff_q - b) * T)  =>  b = r - eff_q - (1/T)*ln(F/S_adj)
    b_impl = r - eff_q - (math.log(forward / s_adj) / T)
    if not math.isfinite(b_impl):
        return {"status": "unavailable", "reason": "non_finite_implied_borrow"}

    return {
        "status": "available",
        "implied_forward": round(forward, 6),
        "implied_borrow_rate_decimal": round(b_impl, 6),
        "implied_borrow_rate_percent": round(b_impl * 100.0, 4),
        "effective_dividend_yield": eff_q,
        "pv_discrete_dividends": round(pv_divs, 6),
    }


class IBKRBorrowRateProvider:
    """Fetch, cache, and cross-validate US equity SLB borrow fee rates."""

    def __init__(
        self,
        cache_dir: str | Path = "cache/borrow_rates",
        cache_ttl_seconds: int = DEFAULT_CACHE_TTL_SECONDS,
        ftp_host: str = DEFAULT_FTP_HOST,
        ftp_file: str = DEFAULT_FTP_FILE,
        timeout_seconds: float = 15.0,
    ) -> None:
        self.cache_dir = Path(cache_dir)
        self.cache_file = self.cache_dir / "ibkr_usa_shortstock.json"
        self.cache_ttl_seconds = max(60, int(cache_ttl_seconds))
        self.ftp_host = ftp_host
        self.ftp_file = ftp_file
        self.timeout_seconds = float(timeout_seconds)
        self._memory_records: Optional[Dict[str, Dict[str, Any]]] = None
        self._memory_loaded_at: float = 0.0

    def _load_disk_cache(self) -> Optional[Dict[str, Dict[str, Any]]]:
        if not self.cache_file.exists():
            return None
        try:
            payload = json.loads(self.cache_file.read_text(encoding="utf-8"))
            fetched_ts = float(payload.get("fetched_epoch") or 0.0)
            if (time.time() - fetched_ts) > self.cache_ttl_seconds:
                return None
            records = payload.get("records")
            if isinstance(records, dict) and records:
                return records
        except Exception as exc:
            logger.debug("Borrow rate disk cache read skipped: %s", exc)
        return None

    def _save_disk_cache(self, records: Dict[str, Dict[str, Any]]) -> None:
        try:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            payload = {
                "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "fetched_epoch": time.time(),
                "source": f"ftp://{self.ftp_host}/{self.ftp_file}",
                "record_count": len(records),
                "records": records,
            }
            tmp_path = self.cache_file.with_suffix(".json.tmp")
            tmp_path.write_text(json.dumps(payload), encoding="utf-8")
            tmp_path.replace(self.cache_file)
        except Exception as exc:
            logger.debug("Borrow rate disk cache write failed: %s", exc)

    def _download_ftp_text(self) -> str:
        buf = io.BytesIO()
        with ftplib.FTP(self.ftp_host, timeout=self.timeout_seconds) as ftp:
            ftp.login(DEFAULT_FTP_USER, DEFAULT_FTP_PASS)
            ftp.retrbinary(f"RETR {self.ftp_file}", buf.write)
        return buf.getvalue().decode("utf-8", errors="replace")

    def load_table(self, *, force_refresh: bool = False, allow_network: bool = True) -> Dict[str, Dict[str, Any]]:
        now = time.time()
        if (
            not force_refresh
            and self._memory_records is not None
            and (now - self._memory_loaded_at) <= self.cache_ttl_seconds
        ):
            return self._memory_records

        if not force_refresh:
            disk = self._load_disk_cache()
            if disk is not None:
                self._memory_records = disk
                self._memory_loaded_at = now
                return disk

        if not allow_network:
            return {}

        try:
            text = self._download_ftp_text()
            records = parse_ibkr_shortstock_text(text)
            if records:
                self._memory_records = records
                self._memory_loaded_at = now
                self._save_disk_cache(records)
                logger.info("* IBKR FTP 借券費率表已載入: %d 檔美股 (%s)", len(records), self.ftp_file)
            return records
        except Exception as exc:
            logger.warning("! IBKR FTP 借券費率表下載失敗 (%s): %s", self.ftp_host, exc)
            return {}

    def get_borrow_rate(
        self,
        ticker: str,
        *,
        spot: Optional[float] = None,
        strike: Optional[float] = None,
        call_mid: Optional[float] = None,
        put_mid: Optional[float] = None,
        risk_free_rate: Optional[float] = None,
        time_to_expiration: Optional[float] = None,
        dividend_yield: float = 0.0,
        discrete_dividends: Optional[Iterable[Tuple[float, float]]] = None,
        allow_network: bool = True,
    ) -> Dict[str, Any]:
        """Resolve annualized borrow fee rate b with FTP primary + OPRA parity cross-check."""
        sym = str(ticker or "").strip().upper()
        table = self.load_table(allow_network=allow_network)
        ftp_entry = table.get(sym) if sym else None
        ftp_rate = ftp_entry.get("fee_rate_decimal") if isinstance(ftp_entry, dict) else None

        implied_info: Dict[str, Any] = {"status": "unavailable"}
        if (
            spot is not None and strike is not None and call_mid is not None
            and put_mid is not None and risk_free_rate is not None and time_to_expiration is not None
        ):
            implied_info = infer_implied_borrow_rate(
                spot=spot,
                strike=strike,
                call_mid=call_mid,
                put_mid=put_mid,
                risk_free_rate=risk_free_rate,
                time_to_expiration=time_to_expiration,
                dividend_yield=dividend_yield,
                discrete_dividends=discrete_dividends,
            )

        implied_rate = (
            implied_info.get("implied_borrow_rate_decimal")
            if implied_info.get("status") == "available"
            else None
        )

        warnings = []
        divergence_pct_pts = None
        if ftp_rate is not None and implied_rate is not None:
            diff = abs(float(ftp_rate) - float(implied_rate))
            divergence_pct_pts = round(diff * 100.0, 4)
            if diff > DIVERGENCE_WARNING_THRESHOLD_DECIMAL:
                warnings.append("borrow_rate_divergence_warning")

        if ftp_rate is not None:
            return {
                "status": "available",
                "ticker": sym,
                "borrow_rate_decimal": round(float(ftp_rate), 6),
                "borrow_rate_percent": round(float(ftp_rate) * 100.0, 4),
                "available_shares": ftp_entry.get("available_shares"),
                "rebate_rate_percent": ftp_entry.get("rebate_rate_percent"),
                "source": "ibkr_ftp_usa_txt",
                "implied_borrow_rate_decimal": implied_rate,
                "implied_forward": implied_info.get("implied_forward"),
                "divergence_percent_points": divergence_pct_pts,
                "warnings": warnings,
            }

        if implied_rate is not None:
            clamped_impl = max(0.0, float(implied_rate))
            return {
                "status": "available",
                "ticker": sym,
                "borrow_rate_decimal": round(clamped_impl, 6),
                "borrow_rate_percent": round(clamped_impl * 100.0, 4),
                "available_shares": None,
                "rebate_rate_percent": None,
                "source": "opra_put_call_parity_implied",
                "implied_borrow_rate_decimal": implied_rate,
                "implied_forward": implied_info.get("implied_forward"),
                "divergence_percent_points": None,
                "warnings": ["ftp_borrow_rate_unavailable_using_parity_implied"],
            }

        return {
            "status": "unavailable",
            "ticker": sym,
            "borrow_rate_decimal": None,
            "borrow_rate_percent": None,
            "available_shares": None,
            "rebate_rate_percent": None,
            "source": None,
            "implied_borrow_rate_decimal": None,
            "implied_forward": None,
            "divergence_percent_points": None,
            "warnings": ["borrow_rate_unavailable"],
        }
