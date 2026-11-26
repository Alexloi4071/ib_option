"""Preview or apply quote-replay labels to a Paper ranking collection batch."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from calculation_layer.paper_rth_scheduler import load_collection_batch, save_collection_batch
from calculation_layer.paper_snapshot_collector import label_ranking_collection_batch


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Preview/apply Paper ranking quote-replay labels.")
    parser.add_argument("input", help="Input collection batch JSON")
    parser.add_argument("--output", default=None, help="Output JSON path; required with --apply")
    parser.add_argument("--minimum-elapsed-days", type=float, default=1.0,
                        help="Minimum elapsed time between entry and exit observations (default: 1 day).")
    parser.add_argument("--contract-multiplier", type=float, default=100.0)
    parser.add_argument("--fees", type=float, default=None)
    parser.add_argument("--slippage", type=float, default=None)
    parser.add_argument("--apply", action="store_true", help="Write labeled batch to --output")
    parser.add_argument("--verbose", action="store_true",
                        help="Print every row status; default output is an aggregate summary.")
    parser.add_argument("--status-output", default=None,
                        help="Optional JSON path for the complete per-row status list.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.apply and not args.output:
        raise SystemExit("--output is required with --apply")
    batch = load_collection_batch(args.input)
    labeled = label_ranking_collection_batch(
        batch, minimum_elapsed_days=args.minimum_elapsed_days,
        contract_multiplier=args.contract_multiplier, fees=args.fees, slippage=args.slippage,
    )
    if args.apply:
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
        status_path = Path(args.status_output)
        status_path.parent.mkdir(parents=True, exist_ok=True)
        status_path.write_text(
            json.dumps((labeled.get("labeling") or {}).get("statuses") or [],
                       indent=2, ensure_ascii=False),
            encoding="utf-8",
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
