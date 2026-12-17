"""Preview or apply quote-replay labels to a Paper ranking collection batch."""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from calculation_layer.paper_rth_scheduler import load_collection_batch, save_collection_batch
from calculation_layer.paper_snapshot_collector import label_ranking_collection_batch
from output_layer.output_manager import write_bytes_atomic, write_text_atomic


def non_negative_float(value: str) -> float:
    try:
        number = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a number") from exc
    if not math.isfinite(number) or number < 0:
        raise argparse.ArgumentTypeError("must be finite and zero or greater")
    return number


def positive_float(value: str) -> float:
    try:
        number = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a number") from exc
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError("must be finite and greater than zero")
    return number


def _same_file(first: str | Path, second: str | Path) -> bool:
    first_path = Path(first).resolve()
    second_path = Path(second).resolve()
    if first_path == second_path:
        return True
    return first_path.exists() and second_path.exists() and os.path.samefile(first_path, second_path)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Preview/apply Paper ranking quote-replay labels.")
    parser.add_argument("input", help="Input collection batch JSON")
    parser.add_argument("--output", default=None, help="Output JSON path; required with --apply")
    parser.add_argument("--minimum-elapsed-days", type=non_negative_float, default=1.0,
                        help="Minimum elapsed time between entry and exit observations (default: 1 day).")
    parser.add_argument("--contract-multiplier", type=positive_float, default=100.0)
    parser.add_argument("--fees", type=non_negative_float, default=None)
    parser.add_argument("--slippage", type=non_negative_float, default=None)
    parser.add_argument("--apply", action="store_true", help="Write labeled batch to --output")
    parser.add_argument("--verbose", action="store_true",
                        help="Print every row status; default output is an aggregate summary.")
    parser.add_argument("--status-output", default=None,
                        help="Optional JSON path for the complete per-row status list.")
    args = parser.parse_args()
    if args.apply and not args.output:
        parser.error("--output is required with --apply")
    source_path = Path(args.input)
    output_path = Path(args.output) if args.output else None
    status_path = Path(args.status_output) if args.status_output else None
    if args.apply and output_path is not None and _same_file(source_path, output_path):
        parser.error("--output must be separate from the input collection")
    if status_path is not None:
        protected = [source_path]
        if args.apply and output_path is not None:
            protected.append(output_path)
        if any(_same_file(status_path, path) for path in protected):
            parser.error("--status-output must be separate from input and labeled output")
    return args


def main() -> int:
    args = parse_args()
    output_path = Path(args.output) if args.output else None
    status_path = Path(args.status_output) if args.status_output else None
    batch = load_collection_batch(args.input)
    labeled = label_ranking_collection_batch(
        batch, minimum_elapsed_days=args.minimum_elapsed_days,
        contract_multiplier=args.contract_multiplier, fees=args.fees, slippage=args.slippage,
    )
    if args.apply:
        if output_path is not None and output_path.exists():
            write_bytes_atomic(str(output_path) + ".bak", output_path.read_bytes())
        path = save_collection_batch(labeled, args.output)
        print(f"output={path}")
    else:
        labeling = labeled.get("labeling") or {}
        if args.verbose:
            printable = labeling
        else:
            printable = {key: value for key, value in labeling.items() if key != "statuses"}
        print(json.dumps(printable, indent=2, ensure_ascii=False))
    if args.status_output:
        if args.apply and status_path is not None and status_path.exists():
            write_bytes_atomic(str(status_path) + ".bak", status_path.read_bytes())
        write_text_atomic(
            status_path,
            json.dumps((labeled.get("labeling") or {}).get("statuses") or [],
                       indent=2, ensure_ascii=False) + "\n",
        )
        print(f"status_output={status_path}")
    if args.apply:
        print("dry_run=false; labels_written=true")
    else:
        print("dry_run=true; rerun with --apply --output <path> to write labels")
    print(f"matched={labeled.get('labeling', {}).get('matched_count', 0)} unlabeled={labeled.get('labeling', {}).get('unlabeled_count', 0)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
