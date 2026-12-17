"""Generate fixed-sample validation reports from saved option snapshots."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from calculation_layer.module67_validation_report import RecommendationValidationReport


def positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a whole number") from exc
    if number <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return number


def non_negative_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a whole number") from exc
    if number < 0:
        raise argparse.ArgumentTypeError("must be zero or greater")
    return number


def minimum_two(value: str) -> int:
    number = positive_int(value)
    if number < 2:
        raise argparse.ArgumentTypeError("must be at least two")
    return number


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate recommendation quality from labeled option feature snapshots."
    )
    parser.add_argument("--output-dir", default="output", help="Root output folder containing ticker snapshot indexes.")
    parser.add_argument("--report-dir", default="docs/validation", help="Folder where validation reports are written.")
    parser.add_argument("--sample-id", default="snapshot_feature_records", help="Stable label for the validation sample.")
    parser.add_argument("--min-samples", type=positive_int, default=5, help="Minimum labeled records required for available status.")
    parser.add_argument("--n-splits", type=minimum_two, default=3, help="Purged CV fold count.")
    parser.add_argument("--embargo-days", type=non_negative_int, default=1, help="Purged CV embargo window in days.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    validator = RecommendationValidationReport(
        min_samples=args.min_samples,
        n_splits=args.n_splits,
        embargo_days=args.embargo_days,
    )
    records = validator.load_records_from_output(args.output_dir)
    report = validator.build_report(records, sample_id=args.sample_id)

    report_dir = Path(args.report_dir)
    json_path = report_dir / "book_system_validation_report.json"
    md_path = report_dir / "BOOK_SYSTEM_VALIDATION_REPORT.md"
    validator.write_report(report, json_path)
    validator.write_report(report, md_path)

    print(f"status={report['status']}")
    print(f"records={report['sample']['total_records']} labeled={report['sample']['labeled_records']}")
    print(f"target_labeled={report['sample'].get('target_labeled_records', 0)}")
    print(f"json={json_path}")
    print(f"markdown={md_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
