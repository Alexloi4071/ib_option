from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from output_layer.strike_surface_analyzer import StrikeSurfaceAnalyzer
from output_layer.output_manager import write_text_atomic


def non_negative_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a whole number") from exc
    if number < 0:
        raise argparse.ArgumentTypeError("must be zero or greater")
    return number


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description='Audit option strike surfaces with open-interest concentration and snapshot deltas.',
    )
    parser.add_argument('--report', required=True, help='Current report JSON path')
    parser.add_argument('--previous-report', help='Previous report JSON path')
    parser.add_argument(
        '--auto-previous',
        action='store_true',
        help='Resolve the previous report from output/<ticker>/json/history_index.json',
    )
    parser.add_argument('--nearby-strikes', type=non_negative_int, default=2, help='ATM-adjacent strikes to keep on each side')
    parser.add_argument('--top-oi', type=non_negative_int, default=3, help='Extra strikes to include by open interest')
    parser.add_argument('--format', choices=('text', 'json'), default='text', help='Output format')
    parser.add_argument('--output', help='Optional file path to write the rendered result')
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    analyzer = StrikeSurfaceAnalyzer()

    current_report_path = Path(args.report).resolve()
    previous_report_path = Path(args.previous_report).resolve() if args.previous_report else None
    if previous_report_path is None and args.auto_previous:
        previous_report_path = analyzer.resolve_previous_report_path(current_report_path)
    if args.output:
        protected_paths = [current_report_path]
        if previous_report_path is not None:
            protected_paths.append(Path(previous_report_path))
        output_path = Path(args.output).resolve()
        if output_path in protected_paths:
            parser.error("--output must be separate from report inputs")

    current_report = analyzer.load_report(current_report_path)
    previous_report = analyzer.load_report(previous_report_path) if previous_report_path else None

    audit = analyzer.analyze_report(
        current_report=current_report,
        previous_report=previous_report,
        nearby_strikes=args.nearby_strikes,
        top_oi=args.top_oi,
    )
    audit['current_report_path'] = str(current_report_path)
    audit['previous_report_path'] = str(previous_report_path) if previous_report_path else None

    rendered = (
        json.dumps(audit, indent=2, ensure_ascii=False)
        if args.format == 'json'
        else analyzer.render_text(audit)
    )

    if args.output:
        write_text_atomic(args.output, rendered)

    print(rendered)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
