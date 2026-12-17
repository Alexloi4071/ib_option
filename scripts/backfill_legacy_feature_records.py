"""Backfill Module 63 feature records into legacy option snapshots.

The script is intentionally conservative:
- dry-run is the default
- snapshots are modified only with --apply
- only existing snapshot fields are used; no market data is fetched
"""

from __future__ import annotations

import argparse
import json
import sys
from copy import deepcopy
from pathlib import Path
from typing import Any, Dict, Iterable, Optional

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from calculation_layer.module63_feature_store import RecommendationFeatureStore
from output_layer.output_manager import write_text_atomic


def non_negative_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a whole number") from exc
    if number < 0:
        raise argparse.ArgumentTypeError("must be zero or greater")
    return number


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Backfill recommendation feature records into legacy option snapshots."
    )
    parser.add_argument("--output-dir", default="output", help="Root output folder containing snapshot indexes.")
    parser.add_argument("--ticker", default=None, help="Optional ticker filter.")
    parser.add_argument("--apply", action="store_true", help="Write feature records back to snapshot JSON files.")
    parser.add_argument("--limit", type=non_negative_int, default=None, help="Maximum snapshots to backfill.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    matched = 0
    changed = 0
    skipped_existing = 0

    for snapshot_path in iter_snapshot_paths(args.output_dir, ticker=args.ticker):
        if args.limit is not None and matched >= args.limit:
            break
        snapshot = load_json(snapshot_path)
        if not isinstance(snapshot, dict):
            continue
        if isinstance(snapshot.get("feature_record"), dict):
            skipped_existing += 1
            continue

        record = build_feature_record(snapshot)
        if not record:
            continue

        matched += 1
        snapshot["feature_record"] = record
        snapshot["outcome_placeholder"] = deepcopy(record.get("outcome") or {})
        changed += 1
        if args.apply:
            write_text_atomic(
                snapshot_path,
                json.dumps(snapshot, indent=2, ensure_ascii=False) + "\n",
                backup_existing=True,
            )

        print(
            f"{'APPLY' if args.apply else 'DRY'} {snapshot_path} "
            f"strategy={record.get('selected_strategy')} ticker={record.get('ticker')}"
        )

    print(
        f"matched={matched} changed={changed} skipped_existing={skipped_existing} "
        f"applied={bool(args.apply)}"
    )
    if not args.apply:
        print("dry_run=true; rerun with --apply to write feature records")
    return 0


def iter_snapshot_paths(output_dir: str | Path, ticker: Optional[str] = None) -> Iterable[Path]:
    base = Path(output_dir)
    ticker_filter = str(ticker or "").strip().upper()
    if not base.exists():
        return

    for index_path in sorted(base.rglob("option_snapshot_index.json")):
        index_ticker = index_path.parents[1].name.upper() if len(index_path.parents) >= 2 else ""
        if ticker_filter and index_ticker != ticker_filter:
            continue
        try:
            payload = json.loads(index_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(payload, list):
            continue
        for item in payload:
            if not isinstance(item, dict):
                continue
            snapshot_path = item.get("file_path")
            if not snapshot_path:
                continue
            path = Path(str(snapshot_path))
            if path.exists():
                yield path


def build_feature_record(snapshot: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    market_context = deepcopy(snapshot.get("market_context") or {})
    metadata = snapshot.get("metadata") or {}
    ticker = str(market_context.get("ticker") or metadata.get("ticker") or "").upper()
    if not ticker:
        return None

    generated_at = metadata.get("generated_at")
    top = deepcopy(snapshot.get("top_recommendation") or {})
    recommendations = deepcopy(snapshot.get("strategy_recommendations") or [])
    if not recommendations and top:
        recommendations = [top]
    if not recommendations:
        return None

    calculation_results = {
        "strategy_recommendations": recommendations,
        "module22_optimal_strike": _legacy_module22(snapshot),
        "module27_multi_expiry_comparison": deepcopy(
            snapshot.get("module27_multi_expiry_comparison") or {}
        ),
        "module41_volatility_surface": deepcopy(snapshot.get("module41_surface") or {}),
        "module42_volatility_forecast": deepcopy(snapshot.get("module42_forecast") or {}),
        "module47_event_vol_crush": deepcopy(snapshot.get("module47_event_vol") or {}),
        "execution_quality_context": deepcopy(snapshot.get("execution_quality_context") or {}),
    }
    raw_data = {
        "ticker": ticker,
        "current_price": market_context.get("current_price"),
        "expiration_date": market_context.get("expiration_date"),
        "requested_expiration": market_context.get("requested_expiration"),
        "days_to_expiration": market_context.get("days_to_expiration"),
        "trading_days_to_expiration": market_context.get("trading_days_to_expiration"),
        "calendar_days_to_expiration": market_context.get("calendar_days_to_expiration"),
        "implied_volatility": market_context.get("implied_volatility"),
        "session_type": market_context.get("session_type"),
    }
    return RecommendationFeatureStore().build_record(
        ticker=ticker,
        raw_data=raw_data,
        calculation_results=calculation_results,
        analysis_timestamp=generated_at,
    )


def _legacy_module22(snapshot: Dict[str, Any]) -> Dict[str, Any]:
    summary = deepcopy(snapshot.get("module22_summary") or {})
    best = summary.get("best_strikes") or {}
    for key, payload in list(best.items()):
        if not isinstance(payload, dict):
            continue
        summary[key] = {
            "top_recommendations": [
                {
                    "strike": payload.get("strike"),
                    "composite_score": payload.get("score"),
                    "expected_value_per_contract": payload.get("expected_value_per_contract"),
                    "reason": payload.get("reason"),
                }
            ]
        }
    return summary


def load_json(path: Path) -> Optional[Dict[str, Any]]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    return payload if isinstance(payload, dict) else None


if __name__ == "__main__":
    raise SystemExit(main())
