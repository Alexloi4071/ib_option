from copy import deepcopy

from scripts.audit_rth_repair_batch import audit


def evidence():
    quotes = []
    ranked = []
    for contract_id, right in ((1, 'call'), (2, 'put')):
        quote = {'conId': contract_id, 'bid': 4, 'ask': 5,
                 'stock_quote_context': {'price': 100, 'additional_provider_requests': 0,
                                         'quote_usable_for_execution': True}}
        quotes.append(quote)
        for side in ('long', 'short'):
            premium = 5 if side == 'long' else 4
            ranked.append({'conId': contract_id, 'strategy': f'{side}_{right}',
                           'current_price': 100, 'entry_premium': premium, 'strike': 100,
                           'multiplier': 100, 'breakeven_price': 100+premium if right == 'call' else 100-premium,
                           'entry_cost_per_contract': 500 if side == 'long' else None,
                           'entry_credit_per_contract': 400 if side == 'short' else None,
                           'max_profit_per_contract': (None if right == 'call' else 9500) if side == 'long' else 400,
                           'max_loss_per_contract': 500 if side == 'long' else None if right == 'call' else 9600})
    return {'snapshots': {'AAPL:2026-12-18': {'calls': [quotes[0]], 'puts': [quotes[1]]}},
            'ranked': ranked, 'ibkr_context': {'stock_monitor_requests': {'AAPL': {'requests': 1}}}}


def test_saved_arithmetic_audit_checks_four_contractual_payoffs():
    result = audit(evidence())
    assert result['errors'] == []
    assert result['counts']['ranked_rows_checked'] == 4
    assert result['all_formulas_verified'] is False


def test_saved_arithmetic_audit_detects_wrong_bid_side_and_stock_value():
    payload = deepcopy(evidence())
    payload['ranked'][0]['entry_premium'] = 4
    payload['ranked'][1]['current_price'] = 99
    checks = {item['check'] for item in audit(payload)['errors'] if isinstance(item, dict)}
    assert 'entry_ask_for_long_bid_for_short' in checks
    assert 'ranked_stock_price_matches_contract_observation' in checks
