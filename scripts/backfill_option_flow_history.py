"""Backfill option-flow history files from saved option snapshots."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from output_layer.option_snapshot_store import OptionSnapshotStore
from output_layer.output_manager import OutputPathManager
from output_layer.output_manager import write_bytes_atomic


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
        description="Create option_flow_*.json history from existing option_snapshot_*.json files."
    )
    parser.add_argument("--output-dir", default="output", help="Root output folder containing ticker snapshot indexes.")
    parser.add_argument("--ticker", default=None, help="Optional ticker filter, e.g. NVDA or QQQ.")
    parser.add_argument("--apply", action="store_true", help="Write flow-history files. Default is dry-run.")
    parser.add_argument("--overwrite", action="store_true", help="Overwrite existing option_flow_*.json files.")
    parser.add_argument("--limit", type=non_negative_int, default=None, help="Maximum snapshots to process after filtering.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    output_manager = OutputPathManager(args.output_dir)
    store = OptionSnapshotStore(output_manager)

    summary = backfill_option_flow_history(
        store=store,
        output_dir=args.output_dir,
        ticker=args.ticker,
        apply=args.apply,
        overwrite=args.overwrite,
        limit=args.limit,
    )

    mode = "apply" if args.apply else "dry-run"
    print(f"mode={mode}")
    print(f"tickers={summary['tickers']}")
    print(f"snapshots_seen={summary['snapshots_seen']}")
    print(f"eligible={summary['eligible']}")
    print(f"would_write={summary['would_write']}")
    print(f"written={summary['written']}")
    print(f"skipped_existing={summary['skipped_existing']}")
    print(f"skipped_missing_snapshot={summary['skipped_missing_snapshot']}")
    print(f"errors={summary['errors']}")
    if summary["examples"]:
        print("examples:")
        for example in summary["examples"][:10]:
            print(
                "  - "
                f"{example['ticker']} {example['timestamp']} "
                f"expiration={example.get('expiration') or 'n/a'} "
                f"comparison={example['comparison_available']} "
                f"path={example['flow_path']}"
            )
    return 1 if summary["errors"] else 0


def backfill_option_flow_history(
    *,
    store: OptionSnapshotStore,
    output_dir: str,
    ticker: Optional[str] = None,
    apply: bool = False,
    overwrite: bool = False,
    limit: Optional[int] = None,
) -> Dict[str, Any]:
    summary: Dict[str, Any] = {
        "tickers": 0,
        "snapshots_seen": 0,
        "eligible": 0,
        "would_write": 0,
        "written": 0,
        "skipped_existing": 0,
        "skipped_missing_snapshot": 0,
        "errors": 0,
        "examples": [],
    }

    processed = 0
    for ticker_symbol in iter_snapshot_tickers(output_dir, ticker=ticker):
        summary["tickers"] += 1
        previous_by_expiration: Dict[str, Dict[str, Any]] = {}

        for record in sorted(store.load_index(ticker_symbol), key=lambda item: str(item.get("timestamp") or "")):
            if limit is not None and processed >= limit:
                return summary
            processed += 1
            summary["snapshots_seen"] += 1

            timestamp = str(record.get("timestamp") or "").strip()
            if not timestamp:
                continue

            snapshot = store.load_snapshot(record.get("file_path"))
            if not isinstance(snapshot, dict):
                summary["skipped_missing_snapshot"] += 1
                continue

            expiration = _snapshot_expiration(snapshot, record)
            previous_snapshot = previous_by_expiration.get(expiration or "")
            flow_path = store.flow_history_store.get_observation_path(ticker_symbol, timestamp)
            exists = Path(flow_path).exists()
            if exists and not overwrite:
                summary["skipped_existing"] += 1
            else:
                summary["eligible"] += 1
                summary["would_write"] += 1
                try:
                    if apply:
                        flow_file = Path(flow_path)
                        if exists:
                            write_bytes_atomic(
                                str(flow_file) + ".bak",
                                flow_file.read_bytes(),
                            )
                        index_file = Path(store.flow_history_store.get_index_path(ticker_symbol))
                        if index_file.exists():
                            write_bytes_atomic(
                                str(index_file) + ".bak",
                                index_file.read_bytes(),
                            )
                        store.flow_history_store.save_observation(
                            ticker=ticker_symbol,
                            timestamp=timestamp,
                            snapshot=snapshot,
                            previous_snapshot=previous_snapshot,
                            source_snapshot_file=record.get("file_path"),
                        )
                        summary["written"] += 1
                except Exception:
                    summary["errors"] += 1

            if len(summary["examples"]) < 10:
                summary["examples"].append(
                    {
                        "ticker": ticker_symbol,
                        "timestamp": timestamp,
                        "expiration": expiration,
                        "comparison_available": previous_snapshot is not None,
                        "flow_path": flow_path,
                    }
                )
            previous_by_expiration[expiration or ""] = snapshot

    return summary


def iter_snapshot_tickers(output_dir: str, ticker: Optional[str] = None) -> Iterable[str]:
    if ticker:
        yield ticker.upper()
        return

    root = Path(output_dir)
    for index_path in sorted(root.rglob(OptionSnapshotStore.INDEX_FILENAME)):
        try:
            relative = index_path.relative_to(root)
        except ValueError:
            continue
        parts = relative.parts
        if len(parts) < 3 or parts[1].lower() != "json":
            continue
        ticker_symbol = parts[0].upper()
        if ticker_symbol in {"CSV", "JSON", "TEST", "VERIFY"}:
            continue
        yield ticker_symbol


def _snapshot_expiration(snapshot: Dict[str, Any], record: Dict[str, Any]) -> Optional[str]:
    market_context = snapshot.get("market_context", {}) or {}
    return (
        market_context.get("expiration_date")
        or market_context.get("requested_expiration")
        or record.get("expiration")
    )


if __name__ == "__main__":
    raise SystemExit(main())
