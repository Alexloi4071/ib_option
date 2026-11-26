"""Re-render a saved report after a failed live refresh.

This utility is deliberately read-only with respect to the source report.  It
copies the saved payload, records the live-refresh failure as provenance, and
publishes a new JSON/CSV/text report through the normal ReportGenerator.
"""

from __future__ import annotations

import argparse
import copy
import json
import math
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from output_layer.report_generator import ReportGenerator


def _repair_open_interest(value: Any) -> None:
    """Align candidate OI with its quote-quality OI when aliases are null/NaN."""
    if not isinstance(value, dict):
        return
    quality = value.get("quote_quality")
    quality_oi = quality.get("open_interest") if isinstance(quality, dict) else None
    try:
        quality_oi = float(quality_oi)
    except (TypeError, ValueError):
        quality_oi = None
    current_oi = value.get("open_interest")
    try:
        current_oi = float(current_oi)
    except (TypeError, ValueError):
        current_oi = None
    if quality_oi is not None and math.isfinite(quality_oi) and quality_oi > 0:
        if current_oi is None or not math.isfinite(current_oi) or current_oi == 0:
            value["open_interest"] = int(quality_oi) if quality_oi.is_integer() else quality_oi
    for child in value.values():
        if isinstance(child, dict):
            _repair_open_interest(child)
        elif isinstance(child, list):
            for item in child:
                if isinstance(item, dict):
                    _repair_open_interest(item)


def revalidate_saved_report(
    source: str | Path,
    *,
    output_dir: str | Path = "output",
    ticker: str | None = None,
    timestamp: str | None = None,
    live_refresh_target: str = "IBKR 127.0.0.1:4002",
    live_refresh_error: str = "live refresh failed",
    fallback_status: str = "fallback providers unavailable",
    snapshot_only: bool = False,
) -> dict:
    source_path = Path(source)
    document = json.loads(source_path.read_text(encoding="utf-8"))
    raw_data = copy.deepcopy(document.get("raw_data") or {})
    calculations = copy.deepcopy(document.get("calculations") or {})
    _repair_open_interest(calculations.get("option_candidate_comparison") or {})

    metadata = document.get("metadata") or {}
    resolved_ticker = str(ticker or raw_data.get("ticker") or metadata.get("ticker") or "UNKNOWN").upper()
    snapshot_timestamp = raw_data.get("timestamp") or raw_data.get("current_price_observed_at")
    if snapshot_only:
        raw_data["revalidation_context"] = {
            "status": "historical_snapshot",
            "live_refresh_attempted": False,
            "snapshot_generated_at": snapshot_timestamp or metadata.get("generated_at"),
            "snapshot_analysis_timestamp": raw_data.get("current_price_observed_at") or snapshot_timestamp,
            "current_intraday": False,
            "note": "\u6b64\u5831\u544a\u7531\u5df2\u4fdd\u5b58\u7684\u6b77\u53f2\u5feb\u7167\u96e2\u7dda\u91cd\u65b0\u7522\u751f\uff0c\u672a\u9023\u7dda\u66f4\u65b0\u5e02\u5834\u8cc7\u6599\uff0c\u4e0d\u80fd\u8996\u70ba\u5373\u6642\u76e4\u4e2d\u8cc7\u6599\u3002",
        }
    else:
        raw_data["revalidation_context"] = {
            "status": "historical_snapshot",
            "live_refresh_attempted": True,
            "live_refresh_status": "failed",
            "live_refresh_target": live_refresh_target,
            "live_refresh_error": live_refresh_error,
            "fallback_status": fallback_status,
            "snapshot_generated_at": snapshot_timestamp,
            "snapshot_analysis_timestamp": raw_data.get("current_price_observed_at") or snapshot_timestamp,
            "current_intraday": False,
            "note": "This report reuses the latest available snapshot and must not be treated as current intraday data.",
        }
    report_timestamp = timestamp or f"{resolved_ticker}_revalidated"
    generator = ReportGenerator(output_dir=str(output_dir))
    return generator.generate(
        ticker=resolved_ticker,
        analysis_date=str(raw_data.get("analysis_date") or metadata.get("analysis_date") or ""),
        raw_data=raw_data,
        calculation_results=calculations,
        timestamp=report_timestamp,
        review_reference=copy.deepcopy(metadata.get("review_reference") or {}),
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", help="Existing report JSON to revalidate")
    parser.add_argument("--output-dir", default="output")
    parser.add_argument("--ticker")
    parser.add_argument("--timestamp", required=True)
    parser.add_argument("--live-refresh-target", default="IBKR 127.0.0.1:4002")
    parser.add_argument("--live-refresh-error", default="live refresh failed")
    parser.add_argument("--fallback-status", default="fallback providers unavailable")
    parser.add_argument(
        "--snapshot-only",
        action="store_true",
        help="Re-render the saved snapshot without claiming a live refresh was attempted",
    )
    args = parser.parse_args()
    result = revalidate_saved_report(
        args.source,
        output_dir=args.output_dir,
        ticker=args.ticker,
        timestamp=args.timestamp,
        live_refresh_target=args.live_refresh_target,
        live_refresh_error=args.live_refresh_error,
        fallback_status=args.fallback_status,
        snapshot_only=args.snapshot_only,
    )
    artifact_summary = {
        key: result.get(key)
        for key in ("timestamp", "json_file", "csv_file", "text_file")
        if isinstance(result, dict) and result.get(key) is not None
    }
    print(json.dumps(artifact_summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
