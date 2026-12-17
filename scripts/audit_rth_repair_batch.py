"""Read-only arithmetic and ingestion checks for the 2026-11-16 repair batch.

This audits saved evidence only. It does not authenticate provider prices,
validate probability forecasts, or authorize execution.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import shlex
import subprocess
import sys

from output_layer.output_manager import write_text_atomic


def audit(payload: dict, *, ranking_rows: list[dict] | None = None) -> dict:
    errors = []
    counts = {'contracts': 0, 'stock_contexts': 0, 'ranked_rows_checked': 0,
              'arithmetic_fields_checked': 0}
    quotes = {}
    for chain in payload.get('snapshots', {}).values():
        for side in ('calls', 'puts'):
            for quote in chain.get(side, []):
                counts['contracts'] += 1
                quotes[str(quote.get('conId') or quote.get('con_id'))] = quote
                context = quote.get('stock_quote_context')
                if isinstance(context, dict):
                    counts['stock_contexts'] += 1
                    if context.get('additional_provider_requests') != 0:
                        errors.append('monitor_read_reported_new_request')
                else:
                    errors.append('contract_stock_context_missing')

    def same(label, actual, expected):
        counts['arithmetic_fields_checked'] += 1
        if expected is None:
            valid = actual is None
        else:
            valid = isinstance(actual, (int, float)) and math.isfinite(actual) and abs(actual - expected) < .011
        if not valid:
            errors.append({'check': label, 'actual': actual, 'expected': expected})

    rows = ranking_rows
    if rows is None:
        rows = list(payload.get('ranked') or [])
        for items in (payload.get('top_3_by_strategy') or {}).values():
            rows.extend(items)
    seen = set()
    for row in rows:
        con_id = str(row.get('conId') or row.get('con_id'))
        identity = (con_id, row.get('strategy'))
        if identity in seen:
            continue
        seen.add(identity)
        quote = quotes.get(con_id)
        if quote is None:
            errors.append('ranked_contract_not_found_in_snapshot')
            continue
        context = quote.get('stock_quote_context') or {}
        same('ranked_stock_price_matches_contract_observation', row.get('current_price'), context.get('price'))
        strategy = row.get('strategy')
        premium = row.get('entry_premium')
        strike = row.get('strike')
        multiplier = row.get('multiplier')
        if not all(isinstance(value, (int, float)) and math.isfinite(value)
                   for value in (premium, strike, multiplier)):
            continue
        counts['ranked_rows_checked'] += 1
        is_long = strategy.startswith('long')
        is_call = strategy.endswith('call')
        same('entry_ask_for_long_bid_for_short', premium, quote.get('ask' if is_long else 'bid'))
        same('breakeven', row.get('breakeven_price'), strike + premium if is_call else strike - premium)
        if is_long:
            same('entry_cost', row.get('entry_cost_per_contract'), premium * multiplier)
            same('max_loss', row.get('max_loss_per_contract'), premium * multiplier)
            same('max_profit', row.get('max_profit_per_contract'), None if is_call else max(0, strike-premium)*multiplier)
        else:
            same('entry_credit', row.get('entry_credit_per_contract'), premium * multiplier)
            same('max_profit', row.get('max_profit_per_contract'), premium * multiplier)
            same('max_loss', row.get('max_loss_per_contract'), None if is_call else max(0, strike-premium)*multiplier)
        if context.get('quote_usable_for_execution') is not True and not row.get('execution_blocked'):
            errors.append('unusable_underlying_did_not_block_row')

    monitor_requests = (payload.get('ibkr_context') or {}).get('stock_monitor_requests') or {}
    for ticker, item in monitor_requests.items():
        if item.get('requests') != 1:
            errors.append({'check': 'one_stock_subscription', 'ticker': ticker, 'actual': item})
    if not monitor_requests:
        errors.append('stock_monitor_request_evidence_missing')
    if not counts['contracts'] or not counts['ranked_rows_checked']:
        errors.append('insufficient_contract_or_ranked_arithmetic_evidence')
    return {'audited_at': datetime.now(timezone.utc).isoformat(),
            'status': 'fail' if errors else 'repair_batch_checks_pass',
            'counts': counts, 'errors': errors, 'stock_monitor_requests': monitor_requests,
            'scope': 'saved_ingestion_and_selected_row_payoff_arithmetic',
            'provider_price_truth_verified': False, 'all_formulas_verified': False,
            'empirical_probability_verified': False, 'external_requests': 0}


def _tested_commit() -> str | None:
    try:
        completed = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=Path(__file__).resolve().parents[1],
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    value = completed.stdout.strip()
    return value if len(value) == 40 else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--run-log', type=Path)
    args = parser.parse_args()
    run_log = args.run_log or args.output.with_suffix('.run.log')
    protected_paths = (args.source, args.output, run_log)
    if len({path.resolve() for path in protected_paths}) != len(protected_paths):
        parser.error('source, output, and run-log paths must be separate')
    raw = args.source.read_bytes()
    result = audit(json.loads(raw.decode('utf-8')))
    result.update(
        source_file=str(args.source.resolve()),
        source_sha256=hashlib.sha256(raw).hexdigest(),
        provenance={
            'tested_commit': _tested_commit(),
            'command': shlex.join(sys.argv),
            'run_log': str(run_log.resolve()),
            'hash_basis': 'raw committed bytes; output/** is marked -text in .gitattributes',
        },
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    write_text_atomic(args.output, json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + '\n')
    write_text_atomic(
        run_log,
        f"tested_commit={result['provenance']['tested_commit']}\n"
        f"command={result['provenance']['command']}\n"
        f"artifact={args.output.resolve()}\n"
        f"status={result['status']}\n",
    )
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return 1 if result['errors'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
