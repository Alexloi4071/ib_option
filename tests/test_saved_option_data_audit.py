from copy import deepcopy

import pytest

from scripts.audit_saved_option_data import audit_snapshot


def snapshot():
    def contract(right, number):
        identity = dict(ticker='AAPL', expiration='2026-12-18', strike=100.0,
                        right=right, conId=number, localSymbol=f'AAPL  261218{right}00100000',
                        tradingClass='AAPL', currency='USD', multiplier=100)
        return {**identity, 'contract_identity': deepcopy(identity),
                'con_id': number, 'option_type': 'call' if right == 'C' else 'put',
                'bid': 2.0, 'ask': 2.1, 'data_source': 'ibkr_snapshot',
                'volume': 0, 'open_interest': 0, 'openInterest': 0,
                'implied_volatility_percent': 25.0, 'implied_volatility_decimal': 0.25,
                'quote_observed_at': '2026-11-16T15:00:15+00:00'}
    return {'snapshots': {'AAPL:2026-12-18': {'expiration': '2026-12-18',
                 'calls': [contract('C', 101)], 'puts': [contract('P', 102)]}},
            'fetch_counts': {'AAPL:2026-12-18': 1},
            'ibkr_context': {'underlying_price_observed_at': {'AAPL': '2026-11-16T15:00:00Z'}}}


def test_consistent_rows_pass_numeric_lineage_but_do_not_accept_missing_execution_evidence():
    result = audit_snapshot(snapshot())
    assert result['error_counts'] == {}
    assert result['counts']['iv_pairs_checked'] == 2
    assert result['counts']['volume_zero'] == 2
    assert result['counts']['open_interest_zero'] == 2
    assert result['limitation_counts']['oi_asof_unavailable'] == 2
    assert result['execution_quality_accepted'] is False
    assert result['empirical_probability_accepted'] is False


@pytest.mark.parametrize('mutation,expected_error', [
    (lambda d: d['snapshots']['AAPL:2026-12-18']['puts'][0].update(conId=101), 'duplicate_con_id'),
    (lambda d: d['snapshots']['AAPL:2026-12-18']['calls'][0].update(implied_volatility_decimal=25.0), 'iv_percent_decimal_conflict'),
    (lambda d: d['snapshots']['AAPL:2026-12-18']['calls'][0]['contract_identity'].update(multiplier=10), 'multiplier_missing_invalid_or_conflicting'),
    (lambda d: d['snapshots']['AAPL:2026-12-18']['calls'][0].update(localSymbol='AAPL  261218P00100000'), 'local_symbol_identity_mismatch'),
    (lambda d: d['snapshots']['AAPL:2026-12-18']['calls'][0].update(openInterest=99), 'numeric_alias_mismatch'),
    (lambda d: d['fetch_counts'].update({'AAPL:2026-12-18': 2}), 'fetch_count_not_one'),
])
def test_corrupted_contract_units_identity_or_duplicate_fetches_fail_audit(mutation, expected_error):
    data = snapshot()
    mutation(data)
    result = audit_snapshot(data)
    assert result['status'] == 'fail'
    assert result['error_counts'][expected_error] >= 1


def test_naive_timestamp_is_not_assumed_to_be_provider_utc():
    data = snapshot()
    data['snapshots']['AAPL:2026-12-18']['calls'][0]['quote_observed_at'] = '2026-11-16T15:00:15'
    result = audit_snapshot(data)
    assert result['limitation_counts']['quote_observation_time_unverified'] == 1


def test_known_float32_alias_rounding_is_not_a_percent_decimal_conversion_error():
    data = snapshot()
    data['snapshots']['AAPL:2026-12-18']['calls'][0].update(
        implied_volatility_percent=224.98544311523438,
        implied_volatility_decimal=2.249854564666748,
    )
    result = audit_snapshot(data)
    assert result['error_counts'] == {}
    assert result['iv_alias_precision']['max_observed_abs_difference_percent_points'] < 0.00002


def test_monitor_stock_time_supersedes_scan_initial_time_without_hiding_theta_limit():
    data = snapshot()
    row = data['snapshots']['AAPL:2026-12-18']['calls'][0]
    row.update(theta=-.1, theta_day_count_basis='252 trading days', underlying_price=100.1,
               underlying_price_timestamp_status='local_capture_time_only',
               stock_quote_context={'price': 100, 'quote_observed_at': '2026-11-16T15:00:14Z',
                                    'additional_provider_requests': 0})
    result = audit_snapshot(data)
    assert result['counts']['per_contract_stock_quote_context'] == 1
    assert result['counts']['model_computation_timestamp_unavailable'] == 1
    assert result['limitation_counts']['theta_day_basis_unverified'] == 1
    assert result['option_model_vs_stock_price_difference_pct']['max'] == pytest.approx(.1)
    assert result['chain_observation_ranges']['AAPL:2026-12-18']['first'].endswith('15:00:15+00:00')
