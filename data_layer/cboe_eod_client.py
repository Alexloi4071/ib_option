"""Free CBOE EOD volatility regime client (VIX, VIX9D, VIX3M, VVIX, SKEW).

Phase 1 ($0 macro volatility regime source):
- Pulls official public CBOE daily history CSVs with local disk caching.
- Computes VIX9D/VIX and VIX/VIX3M term-structure ratios (contango vs backwardation)
  and outputs a global short-vol guardrail signal.
"""

from __future__ import annotations

import csv
import io
import json
import logging
import math
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

CBOE_EOD_URLS: Dict[str, str] = {
    "VIX": "https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv",
    "VIX9D": "https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX9D_History.csv",
    "VIX3M": "https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX3M_History.csv",
    "VVIX": "https://cdn.cboe.com/api/global/us_indices/daily_prices/VVIX_History.csv",
    "SKEW": "https://cdn.cboe.com/api/global/us_indices/daily_prices/SKEW_History.csv",
}

DEFAULT_CACHE_TTL_SECONDS = 6 * 3600


def parse_cboe_latest_close(csv_text: str) -> Optional[Dict[str, Any]]:
    """Extract the most recent finite positive close value and date from a CBOE EOD CSV."""
    if not csv_text:
        return None
    reader = csv.DictReader(io.StringIO(csv_text.strip()))
    if not reader.fieldnames:
        return None
    fields = {f.strip().upper(): f for f in reader.fieldnames if f}
    date_col = fields.get("DATE")
    value_col = fields.get("CLOSE") or fields.get("VVIX") or fields.get("SKEW")
    if value_col is None:
        # Fallback to last non-date column
        non_date = [f for f in reader.fieldnames if f and f.strip().upper() != "DATE"]
        value_col = non_date[-1] if non_date else None
    if not date_col or not value_col:
        return None

    latest: Optional[Dict[str, Any]] = None
    for row in reader:
        raw_val = (row.get(value_col) or "").strip()
        raw_date = (row.get(date_col) or "").strip()
        if not raw_val or not raw_date:
            continue
        try:
            val = float(raw_val)
        except ValueError:
            continue
        if math.isfinite(val) and val > 0:
            latest = {"date": raw_date, "value": val}
    return latest


def classify_volatility_regime(metrics: Dict[str, Optional[float]]) -> Dict[str, Any]:
    """Classify global volatility term structure and short-vol guardrail from CBOE series."""
    vix = metrics.get("VIX")
    vix9d = metrics.get("VIX9D")
    vix3m = metrics.get("VIX3M")
    vvix = metrics.get("VVIX")
    skew = metrics.get("SKEW")

    vix9d_vix_ratio = (vix9d / vix) if (vix9d and vix and vix > 0) else None
    vix_vix3m_ratio = (vix / vix3m) if (vix and vix3m and vix3m > 0) else None

    term_structure = "unavailable"
    short_vol_guardrail = "unknown"
    warnings = []

    if vix_vix3m_ratio is not None:
        if vix_vix3m_ratio > 1.02:
            term_structure = "backwardation"
            short_vol_guardrail = "restrict_short_vol"
            warnings.append("vix_term_structure_backwardation")
        elif vix_vix3m_ratio < 0.95:
            term_structure = "contango"
            short_vol_guardrail = "normal"
        else:
            term_structure = "flat"
            short_vol_guardrail = "caution"

    if vix9d_vix_ratio is not None and vix9d_vix_ratio > 1.08:
        warnings.append("near_term_event_stress_vix9d_gt_vix")
        if short_vol_guardrail == "normal":
            short_vol_guardrail = "caution"

    if vvix is not None and vvix >= 115.0:
        warnings.append("elevated_vol_of_vol_vvix")
        if short_vol_guardrail == "normal":
            short_vol_guardrail = "caution"

    status = "available" if vix is not None else "unavailable"
    return {
        "status": status,
        "vix": round(vix, 4) if vix is not None else None,
        "vix9d": round(vix9d, 4) if vix9d is not None else None,
        "vix3m": round(vix3m, 4) if vix3m is not None else None,
        "vvix": round(vvix, 4) if vvix is not None else None,
        "skew": round(skew, 4) if skew is not None else None,
        "vix9d_vix_ratio": round(vix9d_vix_ratio, 4) if vix9d_vix_ratio is not None else None,
        "vix_vix3m_ratio": round(vix_vix3m_ratio, 4) if vix_vix3m_ratio is not None else None,
        "term_structure": term_structure,
        "short_vol_guardrail": short_vol_guardrail,
        "warnings": warnings,
    }


class CBOEEODClient:
    """Download and cache free public CBOE EOD volatility regime indices."""

    def __init__(
        self,
        cache_dir: str | Path = "cache/cboe_eod",
        cache_ttl_seconds: int = DEFAULT_CACHE_TTL_SECONDS,
        timeout_seconds: float = 12.0,
    ) -> None:
        self.cache_dir = Path(cache_dir)
        self.cache_file = self.cache_dir / "cboe_eod_regime.json"
        self.cache_ttl_seconds = max(300, int(cache_ttl_seconds))
        self.timeout_seconds = float(timeout_seconds)

    def _load_cache(self) -> Optional[Dict[str, Any]]:
        if not self.cache_file.exists():
            return None
        try:
            payload = json.loads(self.cache_file.read_text(encoding="utf-8"))
            if (time.time() - float(payload.get("fetched_epoch") or 0.0)) <= self.cache_ttl_seconds:
                return payload
        except Exception as exc:
            logger.debug("CBOE EOD cache read skipped: %s", exc)
        return None

    def _save_cache(self, payload: Dict[str, Any]) -> None:
        try:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            tmp_path = self.cache_file.with_suffix(".json.tmp")
            tmp_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            tmp_path.replace(self.cache_file)
        except Exception as exc:
            logger.debug("CBOE EOD cache write failed: %s", exc)

    def _fetch_csv(self, url: str) -> str:
        req = urllib.request.Request(url, headers={"User-Agent": "ib_option/l3-eod"})
        with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
            return resp.read().decode("utf-8", errors="replace")

    def get_volatility_regime(
        self,
        *,
        force_refresh: bool = False,
        allow_network: bool = True,
    ) -> Dict[str, Any]:
        if not force_refresh:
            cached = self._load_cache()
            if cached is not None:
                return cached

        if not allow_network:
            return {
                **classify_volatility_regime({}),
                "source": "cboe_eod_csv",
                "as_of_dates": {},
            }

        metrics: Dict[str, Optional[float]] = {}
        as_of_dates: Dict[str, Optional[str]] = {}
        for name, url in CBOE_EOD_URLS.items():
            try:
                text = self._fetch_csv(url)
                latest = parse_cboe_latest_close(text)
                if latest is not None:
                    metrics[name] = latest["value"]
                    as_of_dates[name] = latest["date"]
            except Exception as exc:
                logger.debug("CBOE EOD fetch failed for %s: %s", name, exc)

        result = {
            **classify_volatility_regime(metrics),
            "source": "cboe_eod_csv",
            "as_of_dates": as_of_dates,
            "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "fetched_epoch": time.time(),
        }
        if result["status"] == "available":
            self._save_cache(result)
        return result
