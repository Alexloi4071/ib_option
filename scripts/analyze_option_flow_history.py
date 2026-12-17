"""Print the latest saved option-flow history summary for a ticker."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from output_layer.option_flow_history_store import OptionFlowHistoryStore
from output_layer.output_manager import OutputPathManager


def positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a whole number") from exc
    if number <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return number


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Inspect saved contract-level option flow history without fetching new market data."
    )
    parser.add_argument("--output-dir", default="output", help="Root output folder containing ticker reports.")
    parser.add_argument("--ticker", required=True, help="Ticker to inspect, e.g. NVDA or QQQ.")
    parser.add_argument("--timestamp", default=None, help="Optional flow observation timestamp.")
    parser.add_argument("--expirations", type=positive_int, default=5, help="Limit summary to the first N expirations.")
    parser.add_argument("--json", action="store_true", help="Print JSON instead of text.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    store = OptionFlowHistoryStore(OutputPathManager(args.output_dir))
    observation = _load_observation(store, args.ticker, args.timestamp)
    if not observation:
        print(f"No option flow history found for {args.ticker}.")
        return 1

    summary = store.summarize_observation(observation, max_expirations=args.expirations)
    payload = {
        "metadata": observation.get("metadata", {}),
        "market_context": observation.get("market_context", {}),
        "summary": summary,
    }

    if args.json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        _print_text(payload)
    return 0


def _load_observation(
    store: OptionFlowHistoryStore,
    ticker: str,
    timestamp: str | None,
) -> Dict[str, Any] | None:
    if timestamp:
        path = store.get_observation_path(ticker, timestamp)
        return store.load_observation(path)
    return store.get_last_observation(ticker)


def _print_text(payload: Dict[str, Any]) -> None:
    metadata = payload.get("metadata", {}) or {}
    market = payload.get("market_context", {}) or {}
    summary = payload.get("summary", {}) or {}

    print(f"Ticker: {market.get('ticker') or metadata.get('ticker')}")
    print(f"Timestamp: {metadata.get('timestamp')}")
    print(f"Generated At: {metadata.get('generated_at')}")
    print(f"Source Snapshot: {metadata.get('source_snapshot_file')}")
    print(f"Expirations: {', '.join(summary.get('expirations') or []) or 'n/a'}")
    print(f"Contracts: {summary.get('total_contracts', 0)} total, {summary.get('comparable_contracts', 0)} comparable")
    print(
        "Flow Bias: "
        f"{summary.get('directional_bias')} "
        f"(confidence={summary.get('confidence')}, net_score={summary.get('net_flow_score')})"
    )
    if summary.get("confidence_reason"):
        print(f"Reason: {summary.get('confidence_reason')}")

    for label, key in (
        ("Top Call Builds", "top_call_builds"),
        ("Top Put Builds", "top_put_builds"),
        ("Top Call Unwinds", "top_call_unwinds"),
        ("Top Put Unwinds", "top_put_unwinds"),
    ):
        _print_rows(label, summary.get(key) or [])

    warnings = summary.get("warnings") or []
    if warnings:
        print("Warnings:")
        for warning in warnings:
            print(f"  - {warning}")


def _print_rows(label: str, rows: List[Dict[str, Any]]) -> None:
    if not rows:
        return
    print(f"{label}:")
    for row in rows:
        print(
            "  - "
            f"{row.get('expiration')} {row.get('option_type')} "
            f"{_money(row.get('strike'))}: "
            f"{row.get('classification')}, "
            f"dOI={_number(row.get('oi_change'))}, "
            f"vol={_number(row.get('volume'))}, "
            f"delta={_number(row.get('delta'), 3)}, "
            f"score={_number(row.get('flow_score'))}"
        )


def _money(value: Any) -> str:
    try:
        return f"${float(value):.2f}"
    except (TypeError, ValueError):
        return "n/a"


def _number(value: Any, digits: int = 2) -> str:
    try:
        return f"{float(value):.{digits}f}"
    except (TypeError, ValueError):
        return "n/a"


if __name__ == "__main__":
    raise SystemExit(main())
