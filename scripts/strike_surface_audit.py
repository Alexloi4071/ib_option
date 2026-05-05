from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from output_layer.strike_surface_analyzer import StrikeSurfaceAnalyzer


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
    parser.add_argument('--nearby-strikes', type=int, default=2, help='ATM-adjacent strikes to keep on each side')
    parser.add_argument('--top-oi', type=int, default=3, help='Extra strikes to include by open interest')
    parser.add_argument('--format', choices=('text', 'json'), default='text', help='Output format')
    parser.add_argument('--output', help='Optional file path to write the rendered result')
    return parser


def main() -> int:
    args = build_parser().parse_args()
    analyzer = StrikeSurfaceAnalyzer()

    current_report_path = Path(args.report).resolve()
    previous_report_path = Path(args.previous_report).resolve() if args.previous_report else None
    if previous_report_path is None and args.auto_previous:
        previous_report_path = analyzer.resolve_previous_report_path(current_report_path)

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
        Path(args.output).write_text(rendered, encoding='utf-8')

    print(rendered)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
