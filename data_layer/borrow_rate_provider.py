"""IBKR SLB borrow rate provider (free FTP usa.txt + OPRA Put-Call Parity cross-check).

Phase 1 + Hardening (H-08 / L-06):
- Primary source: IBKR public FTP short-stock borrow fee table (`ftp2.interactivebrokers.com/usa.txt`)
  cached locally with configurable TTL, stale-cache fallback on FTP failure, and negative-cache cooldown.
- Cross-check / fallback: Implied forward & borrow rate inferred from same-expiry ATM Call/Put
  mid prices via exact no-arbitrage forward parity:
    F(T) = K + exp(rT) * (C - P) = S * exp((r - b) * T) - sum(D_i * exp(r * (T - t_i)))
    b_impl = r - (1/T) * ln((F(T) + sum(D_i * exp(r * (T - t_i)))) / S)
"""

from __future__ import annotations

import ftplib
import io
import json
import logging
import math
import os
import threading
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
DEFAULT_FTP_FAILURE_COOLDOWN_SECONDS = 300
DIVERGENCE_WARNING_THRESHOLD_DECIMAL = 0.015  # 1.50 percentage points annualized
MAX_PLAUSIBLE_IMPLIED_BORROW_DECIMAL = 2.0
MIN_PLAUSIBLE_IMPLIED_BORROW_DECIMAL = -0.25


def _normalize_ibkr_shortstock_keys(sym: str) -> list[str]:
    """Return candidate IBKR usa.txt lookup keys (handles BRK.B / BRK-B -> BRK B)."""
    base = str(sym or "").strip().upper()
    if not base:
        return []
    candidates = [base]
    for alt in (
        base.replace(".", " "),
        base.replace("-", " "),
        base.replace(" ", "."),
        base.replace("-", "."),
    ):
        if alt not in candidates:
            candidates.append(alt)
    return candidates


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

        # H-08: Never let a later duplicate NA row overwrite an earlier valid fee_rate_percent!
        existing = records.get(sym)
        if existing is not None and existing.get("fee_rate_percent") is not None and fee_pct is None:
            continue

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
    """Infer market-implied forward price F(T) and annualized borrow rate b_impl from ATM C/P parity.

    H-08 exact discrete-dividend forward formula:
      F(T) = K + exp(rT) * (C - P)
      F(T) = S * exp((r - b) * T) - sum(D_i * exp(r * (T - t_i)))
      => b_impl = r - (1/T) * ln((F(T) + sum(D_i * exp(r * (T - t_i)))) / S)
    """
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
    fv_divs = 0.0
    # H-08: When discrete_dividends schedule is explicitly provided (even if empty or all after T),
    # do NOT fall back to continuous dividend_yield (avoids phantom dividends in ex-div-free windows).
    discrete_schedule_supplied = discrete_dividends is not None
    if discrete_dividends is not None:
        for item in discrete_dividends:
            try:
                raw_t, raw_amt = item[0], item[1]
            except (TypeError, IndexError):
                continue
            if isinstance(raw_t, bool) or isinstance(raw_amt, bool):
                return {"status": "unavailable", "reason": "boolean_input_not_allowed"}
            try:
                t_div, amt = float(raw_t), float(raw_amt)
            except (TypeError, ValueError):
                continue
            if math.isfinite(t_div) and math.isfinite(amt) and 0.0 < t_div <= T and amt > 0.0:
                pv_divs += amt * math.exp(-r * t_div)
                fv_divs += amt * math.exp(r * (T - t_div))

    eff_q = 0.0 if discrete_schedule_supplied else q
    if pv_divs >= S:
        return {"status": "unavailable", "reason": "dividends_exceed_spot"}

    forward = K + math.exp(r * T) * (C - P)
    if not math.isfinite(forward) or forward <= 0:
        return {"status": "unavailable", "reason": "non_positive_implied_forward"}

    if discrete_schedule_supplied:
        numerator = forward + fv_divs
        if numerator <= 0:
            return {"status": "unavailable", "reason": "non_positive_adjusted_forward"}
        b_impl = r - (math.log(numerator / S) / T)
    else:
        b_impl = r - eff_q - (math.log(forward / S) / T)

    if not math.isfinite(b_impl):
        return {"status": "unavailable", "reason": "non_finite_implied_borrow"}

    warnings = []
    if b_impl > MAX_PLAUSIBLE_IMPLIED_BORROW_DECIMAL or b_impl < MIN_PLAUSIBLE_IMPLIED_BORROW_DECIMAL:
        warnings.append("implied_borrow_rate_noisy_or_american_eep")

    return {
        "status": "available",
        "implied_forward": round(forward, 6),
        "implied_borrow_rate_decimal": round(b_impl, 6),
        "implied_borrow_rate_percent": round(b_impl * 100.0, 4),
        "effective_dividend_yield": eff_q,
        "pv_discrete_dividends": round(pv_divs, 6),
        "fv_discrete_dividends": round(fv_divs, 6),
        "warnings": warnings,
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
        failure_cooldown_seconds: int = DEFAULT_FTP_FAILURE_COOLDOWN_SECONDS,
    ) -> None:
        self.cache_dir = Path(cache_dir)
        self.cache_file = self.cache_dir / "ibkr_usa_shortstock.json"
        self.cache_ttl_seconds = max(60, int(cache_ttl_seconds))
        self.ftp_host = ftp_host
        self.ftp_file = ftp_file
        self.timeout_seconds = float(timeout_seconds)
        self.failure_cooldown_seconds = max(10, int(failure_cooldown_seconds))
        self._memory_records: Optional[Dict[str, Dict[str, Any]]] = None
        self._memory_loaded_at: float = 0.0
        self._ftp_failed_at: float = 0.0
        self._last_table_stale: bool = False

    def _load_disk_cache(self, *, allow_stale: bool = False) -> Tuple[Optional[Dict[str, Dict[str, Any]]], bool]:
        if not self.cache_file.exists():
            return None, False
        try:
            payload = json.loads(self.cache_file.read_text(encoding="utf-8"))
            fetched_ts = float(payload.get("fetched_epoch") or 0.0)
            is_stale = (time.time() - fetched_ts) > self.cache_ttl_seconds
            if is_stale and not allow_stale:
                return None, True
            records = payload.get("records")
            if isinstance(records, dict) and records:
                return records, is_stale
        except Exception as exc:
            logger.debug("Borrow rate disk cache read skipped: %s", exc)
        return None, False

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
            # L-06: Thread/process-safe unique temp filename before atomic replace
            tmp_path = self.cache_dir / f".{self.cache_file.name}.{os.getpid()}.{threading.get_ident()}.tmp"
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
        self._last_table_stale = False
        if (
            not force_refresh
            and self._memory_records is not None
            and (now - self._memory_loaded_at) <= self.cache_ttl_seconds
        ):
            return self._memory_records

        if not force_refresh:
            disk, _ = self._load_disk_cache(allow_stale=False)
            if disk is not None:
                self._memory_records = disk
                self._memory_loaded_at = now
                return disk

        # H-08 & R2-M09: Negative-cache cooldown prevents repeated 15s FTP stalls when Port 21 is blocked
        if not force_refresh and self._ftp_failed_at > 0 and (now - self._ftp_failed_at) < self.failure_cooldown_seconds:
            stale_disk, _ = self._load_disk_cache(allow_stale=True)
            if stale_disk is not None:
                self._last_table_stale = True
                return stale_disk
            if self._memory_records:
                self._last_table_stale = True
                return self._memory_records
            return {}

        if not allow_network:
            stale_disk, _ = self._load_disk_cache(allow_stale=True)
            if stale_disk is not None:
                self._last_table_stale = True
                return stale_disk
            if self._memory_records:
                self._last_table_stale = True
                return self._memory_records
            return {}

        try:
            text = self._download_ftp_text()
            records = parse_ibkr_shortstock_text(text)
            if records:
                self._memory_records = records
                self._memory_loaded_at = now
                self._ftp_failed_at = 0.0
                self._save_disk_cache(records)
                logger.info("* IBKR FTP 借券費率表已載入: %d 檔美股 (%s)", len(records), self.ftp_file)
                return records
            # R2-M09: Empty FTP response triggers failure cooldown and falls back to stale cache
            self._ftp_failed_at = now
            logger.warning("! IBKR FTP 借券費率表回傳空表 (%s)，啟動冷卻並回退至舊快取", self.ftp_host)
            stale_disk, _ = self._load_disk_cache(allow_stale=True)
            if stale_disk is not None:
                self._last_table_stale = True
                return stale_disk
            if self._memory_records:
                self._last_table_stale = True
                return self._memory_records
            return {}
        except Exception as exc:
            self._ftp_failed_at = now
            logger.warning("! IBKR FTP 借券費率表下載失敗 (%s): %s", self.ftp_host, exc)
            # H-08 & R2-M09: Retain stale disk/memory cache and mark stale
            stale_disk, _ = self._load_disk_cache(allow_stale=True)
            if stale_disk is not None:
                self._last_table_stale = True
                return stale_disk
            if self._memory_records:
                self._last_table_stale = True
                return self._memory_records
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
        ftp_entry = None
        for cand_key in _normalize_ibkr_shortstock_keys(sym):
            if cand_key in table:
                ftp_entry = table[cand_key]
                break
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

        warnings = list(implied_info.get("warnings") or [])
        if self._last_table_stale:
            warnings.append("ftp_borrow_rate_cache_stale")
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
            clamped_impl = max(0.0, min(MAX_PLAUSIBLE_IMPLIED_BORROW_DECIMAL, float(implied_rate)))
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
                "warnings": warnings + ["ftp_borrow_rate_unavailable_using_parity_implied"],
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
            "warnings": warnings + ["borrow_rate_unavailable"],
        }
