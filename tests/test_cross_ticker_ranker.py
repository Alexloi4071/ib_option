from datetime import datetime, timezone

import numpy as np
import pandas as pd
import pytest

from calculation_layer.cross_ticker_ranker import (
    build_forecast_contexts,
    _entry_price_validation,
    _expected_value_gate,
    rank_candidates,
    summarize_rankings,
    collect_expiry_snapshots,
    candidates_from_snapshots,
    scan_and_rank,
    normalize_screening_results,
    screen_and_rank,
    _underlying_provenance,
    _summarize_underlying_price_lineage,
    _summarize_execution_quality,
    _has_comparable_entry_quote,
)


def test_execution_quality_downgrades_provider_evidence_and_keeps_unknown_blocks():
    summary = _summarize_execution_quality([
        {"strategy": "long_call", "execution_blocked": False, "execution_block_reasons": []},
        {
            "strategy": "long_call",
            "execution_blocked": True,
            "execution_block_reasons": ["open_interest_not_fresh", "quote_condition_unverified"],
        },
        {
            "strategy": "short_call",
            "execution_blocked": True,
            "execution_block_reasons": ["open_interest_not_fresh", "wide_spread"],
        },
        {"strategy": "short_put", "execution_blocked": True, "execution_block_reasons": []},
    ])

    assert summary["candidate_count"] == 4
    assert summary["review_candidate_count"] == 2
    assert summary["diagnostic_only_count"] == 2
    assert summary["provider_evidence_only_blocked_count"] == 1
    assert summary["other_blocked_count"] == 1
    assert summary["unclassified_blocked_count"] == 1
    assert summary["counterfactual_review_candidate_count_after_removing_provider_evidence_gates"] == 3
    assert summary["counterfactual_is_diagnostic_only"] is True
    assert summary["by_strategy"]["long_call"]["provider_warning_counts"] == {
        "open_interest_not_fresh": 1,
        "quote_condition_unverified": 1,
    }
    assert summary["blocker_counts"] == {"wide_spread": 1}
    assert summary["provider_evidence_warning_counts"] == {
        "open_interest_not_fresh": 2,
        "quote_condition_unverified": 1,
    }
    assert summary["unclassified_blocked_count"] == 1


def test_provider_evidence_warnings_fail_comparable_entry_quote_until_resolved():
    row = {
        "strategy": "long_call",
        "bid": 2.0,
        "ask": 2.2,
        "entry_basis": "ask",
        "entry_premium": 2.2,
        "current_price": 100.0,
        "strike": 100.0,
        "comparison_cost_per_contract": 220.0,
        "price_validation_status": "valid",
        "quote_quality_warnings": [
            "exchange_provenance_missing",
            "open_interest_not_fresh",
            "quote_condition_unverified",
        ],
    }
    assert _has_comparable_entry_quote(row) is False
    row["quote_quality_warnings"] = []
    assert _has_comparable_entry_quote(row) is True


def test_underlying_provenance_uses_current_price_observation_time():
    result = _underlying_provenance(
        {
            'underlying_price': 344.0615,
            'underlying_price_source': 'ibkr_option_model_greeks',
            'underlying_price_captured_at': '2026-11-06T15:42:37+00:00',
        },
        {},
        stock_price=344.01,
        stock_source='ibkr_stock_last',
        stock_freshness='observed_recent',
        stock_observed_at='2026-11-06T15:42:14+00:00',
    )
    assert result['underlying_timestamp_delta_seconds'] == 23.0
    assert result['underlying_price_provenance_status'] == 'same_window_small_difference'
    assert result['underlying_price_provenance_warning'] is None
    assert result['model_quote_synchronization_verified'] is False


def test_ranker_does_not_restore_unsupported_ibkr_oi_asof_claim():
    rows = candidates_from_snapshots({
        'snapshots': {
            'AAPL:2026-12-18': {
                'calls': [{
                    'strike': 100.0,
                    'bid': 2.0,
                    'ask': 2.2,
                    'multiplier': 100,
                    'open_interest': 100,
                    'open_interest_as_of': '2026-11-30T16:00:00-05:00',
                    'open_interest_as_of_source': 'ibkr_api',
                }],
                'puts': [],
            }
        }
    }, current_prices={'AAPL': 100.0})

    assert rows
    assert rows[0]['open_interest_as_of'] is None
    assert rows[0]['open_interest_as_of_source'] is None


def test_per_contract_stock_quote_is_used_for_model_and_preserved_for_replay():
    now = datetime.now(timezone.utc).isoformat()
    context = {'ticker': 'AAPL', 'price': 101, 'source': 'ibkr_stock_bid_ask_mid',
               'quote_observed_at': now, 'freshness': 'observed_recent',
               'quote_usable_for_execution': True, 'additional_provider_requests': 0}
    rows = candidates_from_snapshots({
        'snapshots': {'AAPL:2026-12-18': {'calls': [{
            'strike': 100, 'bid': 3, 'ask': 3.1, 'multiplier': 100,
            'stock_quote_context': context,
        }], 'puts': []}},
    }, current_prices={'AAPL': 98}, current_price_observed_at_by_ticker={'AAPL': '2026-11-01T15:00:00Z'})
    assert len(rows) == 2
    for row in rows:
        assert row['current_price'] == 101
        assert row['underlying_price_used_for_ev'] == 101
        assert row['current_price_observed_at'] == now
        assert row['underlying_quote_input_basis'] == 'per_contract_stock_monitor_observation'
        assert row['stock_quote_context'] == context


def test_underlying_price_lineage_separates_calculation_and_model_snapshots():
    lineage = _summarize_underlying_price_lineage([
        {
            'ticker': 'AAPL', 'expiration': '2026-12-18',
            'underlying_price_used_for_ev': 354.69,
            'stock_quote_source': 'ibkr_stock_bid_ask_mid',
            'stock_quote_observed_at': '2026-11-17T15:03:01+00:00',
            'option_model_underlying_price': 354.4829,
            'option_model_underlying_source': 'ibkr_option_model_greeks',
            'option_model_underlying_observed_at': '2026-11-17T15:03:01+00:00',
            'underlying_price_provenance_status': 'same_window_small_difference',
        },
        {
            'ticker': 'AAPL', 'expiration': '2026-12-18',
            'underlying_price_used_for_ev': 354.69,
            'stock_quote_source': 'ibkr_stock_bid_ask_mid',
            'stock_quote_observed_at': '2026-11-17T15:03:01+00:00',
            'underlying_price_provenance_status': 'same_window_small_difference',
        },
    ])

    item = lineage['AAPL:2026-12-18']
    assert item['candidate_row_count'] == 2
    assert item['calculation_prices'][0]['price'] == 354.69
    assert item['calculation_prices'][0]['row_count'] == 2
    assert item['option_model_underlyings'][0]['price'] == 354.4829
    assert item['provenance_status_counts']['same_window_small_difference'] == 2


def test_invalid_per_contract_stock_quote_does_not_fall_back_to_old_scan_price():
    rows = candidates_from_snapshots({
        'snapshots': {'AAPL:2026-12-18': {'calls': [{
            'strike': 100, 'bid': 3, 'ask': 3.1,
            'stock_quote_context': {'price': None, 'quote_usable_for_execution': False},
        }], 'puts': []}},
    }, current_prices={'AAPL': 98})
    assert rows[0]['current_price'] is None
    assert 'underlying_quote_not_fresh' in rows[0]['execution_block_reasons']


def test_naive_capture_time_cannot_establish_underlying_alignment():
    result = _underlying_provenance(
        {'underlying_price': 100, 'underlying_price_captured_at': '2026-11-16T15:00:00'},
        {}, stock_price=100, stock_source='ibkr', stock_freshness='observed_recent',
        stock_observed_at='2026-11-16T15:00:00Z',
    )
    assert result['underlying_timestamp_delta_seconds'] is None
    assert result['underlying_price_provenance_status'] == 'mixed_snapshot_time_unknown'


def test_candidate_quote_quality_uses_explicit_historical_evaluation_time():
    observed_at = '2026-11-07T00:00:00+00:00'
    evaluation_time = '2026-11-07T00:01:00+00:00'
    result = candidates_from_snapshots(
        {'snapshots': {'AAPL:2026-12-18': {
            'data_source': 'ibkr_snapshot',
            'market_data_type': 1,
            'calls': [{
                'strike': 100, 'bid': 1.0, 'ask': 1.1,
                'current_price': 100, 'multiplier': 100,
                'bid_exchange': 'CBOE', 'ask_exchange': 'CBOE',
                'snapshot_source': 'ibkr_snapshot',
                'observed_at': observed_at,
                'outside_rth': False,
            }],
            'puts': [],
        }}}, evaluation_time=evaluation_time
    )

    row = result[0]
    assert row['quote_quality_evaluation_time'] == evaluation_time
    assert row['days_to_expiration'] == 41
    assert row['entry_exit_timing']['status'] == 'ready'
    assert 'short_time_to_expiry' not in row['entry_exit_timing']['reasons']
    assert row['quote_freshness'] == 'observed_recent'
    assert 'stale_quote' not in row['quote_quality_warnings']

def test_collect_expiry_snapshots_fetches_each_key_once():
    class Fetcher:
        def __init__(self): self.calls = []; self.kwargs = []
        def get_option_chain(self, ticker, expiry, **kwargs):
            self.calls.append((ticker, expiry)); self.kwargs.append(kwargs); return {'calls': [], 'puts': []}
    f = Fetcher()
    result = collect_expiry_snapshots(f, ['aapl', 'AAPL'], ['2026-01-01', '20260101', '2026-01-01'])
    assert result['snapshot_count'] == 1
    assert f.calls == [('AAPL', '2026-01-01')]
    assert result['requested_count'] == 1
    assert result['fetch_errors'] == []
    assert f.kwargs[0]['include_all_strikes'] is True
    assert result['strike_scan']['requested_scope'] == 'all_listed'


def test_collect_expiry_snapshots_fetches_multiple_expiries_once_each():
    class Fetcher:
        def __init__(self): self.calls = []
        def get_option_chain(self, ticker, expiry, **kwargs):
            self.calls.append((ticker, expiry))
            return {'calls': [], 'puts': []}
    fetcher = Fetcher()
    result = collect_expiry_snapshots(
        fetcher, ['AAPL', 'MSFT'], ['2026-11-20', '2026-12-18', '20261120']
    )
    assert result['requested_count'] == 4
    assert sorted(fetcher.calls) == [
        ('AAPL', '2026-11-20'), ('AAPL', '2026-12-18'),
        ('MSFT', '2026-11-20'), ('MSFT', '2026-12-18'),
    ]
    assert all(value == 1 for value in result['fetch_counts'].values())


def test_snapshot_checkpoint_survives_interrupted_next_fetch(tmp_path):
    import json
    from scripts.run_cross_ticker_rank_scan import _write_snapshot_checkpoint

    path = tmp_path / 'scan.partial.json'
    calls = []

    class Fetcher:
        def get_option_chain(self, ticker, expiry, **kwargs):
            calls.append((ticker, expiry))
            if len(calls) == 2:
                raise KeyboardInterrupt('simulated interrupted connection')
            return {'calls': pd.DataFrame([{'strike': 100, 'bid': 2.0}]), 'puts': []}

    def checkpoint(payload):
        _write_snapshot_checkpoint(path, payload, {'selected_expirations': ['2026-12-18', '2027-01-15']})

    with pytest.raises(KeyboardInterrupt):
        screen_and_rank(
            Fetcher(), [{'ticker': 'AAPL'}], ['2026-12-18', '2027-01-15'],
            snapshot_checkpoint_callback=checkpoint,
        )
    saved = json.loads(path.read_text(encoding='utf-8'))
    assert saved['status'] == 'partial_snapshot_only'
    assert saved['ranking_completed'] is False
    assert saved['fetch_counts'] == {'AAPL:2026-12-18': 1}
    assert saved['snapshots']['AAPL:2026-12-18']['calls'][0]['strike'] == 100
    assert calls == [('AAPL', '2026-12-18'), ('AAPL', '2027-01-15')]


def test_checkpoint_storage_error_stops_before_another_provider_fetch():
    calls = []

    class Fetcher:
        def get_option_chain(self, ticker, expiry, **kwargs):
            calls.append((ticker, expiry))
            return {'calls': [], 'puts': []}

    def unavailable_storage(payload):
        raise OSError('disk unavailable')

    with pytest.raises(OSError, match='disk unavailable'):
        collect_expiry_snapshots(
            Fetcher(), ['AAPL'], ['2026-12-18', '2027-01-15'],
            snapshot_checkpoint_callback=unavailable_storage,
        )
    assert calls == [('AAPL', '2026-12-18')]


def test_multi_ticker_multi_expiry_workflow_fetches_each_key_once_and_keeps_identity():
    class Fetcher:
        def __init__(self):
            self.calls = []
        def get_option_chain(self, ticker, expiry, **kwargs):
            self.calls.append((ticker, expiry))
            return {'calls': [{'strike': 100, 'bid': 2, 'ask': 2.1, 'delta': .5}], 'puts': []}

    fetcher = Fetcher()
    result = scan_and_rank(fetcher, ['AAPL', 'MSFT'], ['2026-11-20', '2026-12-18'])
    assert len(fetcher.calls) == 4
    assert len(set(fetcher.calls)) == 4
    assert result['snapshot_count'] == 4
    assert result['requested_count'] == 4
    assert all(count == 1 for count in result['fetch_counts'].values())
    assert {(row['ticker'], row['expiration']) for row in result['ranked']} == set(fetcher.calls)
    assert result['summary']['ticker_count'] == 2


def test_collect_expiry_snapshots_preserves_per_key_fetch_errors():
    class Fetcher:
        def get_option_chain(self, ticker, expiry, **kwargs):
            raise RuntimeError('gateway timeout')
    result = collect_expiry_snapshots(Fetcher(), ['AAPL'], ['2026/01/01'])
    assert result['snapshot_count'] == 0
    assert result['fetch_counts']['AAPL:2026-01-01'] == 1
    assert result['fetch_errors'][0]['error'] == 'gateway timeout'


def test_collect_expiry_snapshots_can_explicitly_request_bounded_scope():
    class Fetcher:
        def __init__(self): self.kwargs = []
        def get_option_chain(self, ticker, expiry, **kwargs):
            self.kwargs.append(kwargs)
            return {'calls': [], 'puts': [], 'strike_scope': 'bounded'}

    fetcher = Fetcher()
    result = collect_expiry_snapshots(
        fetcher, ['AAPL'], ['2026-12-18'], include_all_strikes=False,
    )
    assert fetcher.kwargs[0]['include_all_strikes'] is False
    assert result['strike_scan']['requested_scope'] == 'near_spot_or_bounded'

def test_candidates_from_snapshots_flattens_both_sides():
    rows = candidates_from_snapshots({'snapshots': {'AAPL:2026-01-01': {'calls': [{'strike': 100, 'bid': 2, 'ask': 2.2}], 'puts': [{'strike': 100, 'bid': 1, 'ask': 1.2}]}}})
    assert {r['strategy'] for r in rows} == {'long_call', 'long_put', 'short_call', 'short_put'}
    assert len(rows) == 4


def test_candidates_preserve_zero_open_interest_and_volume_as_observed_values():
    rows = candidates_from_snapshots({
        'snapshots': {'AAPL:2026-01-01': {
            'calls': [{'strike': 100, 'bid': 2, 'ask': 2.2, 'open_interest': 0, 'volume': 0}],
            'puts': [],
        }},
    })

    assert rows
    assert all(row['open_interest'] == 0 for row in rows)
    assert all(row['volume'] == 0 for row in rows)


def test_subintrinsic_short_entry_quotes_block_model_ev_for_calls_and_puts():
    cases = [
        ("short_call", "call", 110.0, 100.0, 9.0),
        ("short_put", "put", 110.0, 120.0, 9.0),
    ]
    for strategy, option_type, spot, strike, bid in cases:
        row = {
            "strategy": strategy,
            "current_price": spot,
            "strike": strike,
            "entry_premium": bid,
            "bid": bid,
            "ask": bid + 1.0,
            "days_to_expiration": 30,
            "multiplier": 100,
            "currency": "USD",
            "execution_blocked": False,
            "iv_source": "ibkr_snapshot",
            "greeks_source": "ibkr_snapshot",
        }
        validation = _entry_price_validation(row)
        row.update(validation)
        gate = _expected_value_gate(
            row,
            0.30,
            "forecast",
            include_execution_quality=False,
            require_greeks=False,
        )
        assert validation["intrinsic_value_per_share"] == 10.0
        assert validation["entry_price_below_intrinsic"] is True
        assert validation["price_validation_status"] == "invalid"
        assert gate["status"] == "unavailable"
        assert "entry_price_below_intrinsic" in gate["missing_inputs"]

    valid_long = {
        "strategy": "long_call",
        "current_price": 110.0,
        "strike": 100.0,
        "entry_premium": 10.5,
        "bid": 9.0,
        "ask": 10.5,
        "days_to_expiration": 30,
        "multiplier": 100,
        "currency": "USD",
        "execution_blocked": False,
        "iv_source": "ibkr_snapshot",
        "greeks_source": "ibkr_snapshot",
    }
    assert _expected_value_gate(
        valid_long, 0.30, "forecast", include_execution_quality=False, require_greeks=False,
    )["status"] == "ready"


def test_candidates_preserve_executable_quote_and_provenance_fields():
    rows = candidates_from_snapshots({'snapshots': {'AAPL:2026-01-01': {'calls': [{
        'strike': 100, 'bid': 2, 'ask': 2.2, 'last': 2.1, 'mark': 2.1,
        'volume': 10, 'open_interest': 20, 'bid_exchange': 'CBOE',
        'ask_exchange': 'CBOE', 'quote_condition': 'firm',
        'quote_condition_available': True, 'quote_condition_source': 'tick',
    }], 'puts': []}}})
    row = rows[0]
    assert row['bid'] == 2 and row['ask'] == 2.2
    assert row['bid_exchange'] == 'CBOE'
    assert row['quote_condition_available'] is True


def test_candidates_preserve_exchange_map_and_decoded_venue_evidence():
    rows = candidates_from_snapshots({'snapshots': {'AAPL:2026-01-01': {'calls': [{
        'strike': 100, 'bid': 2, 'ask': 2.2,
        'bbo_exchange_map_id': '17', 'bbo_exchange_map_status': 'available',
        'bid_exchange': 'N', 'bid_exchange_raw': 'N',
        'bid_exchange_decoded': ['NYSE'],
        'bid_exchange_resolution_status': 'decoded',
        'exchange_resolution_status': 'resolved',
    }], 'puts': []}}})
    row = rows[0]
    assert row['bbo_exchange_map_id'] == '17'
    assert row['bid_exchange_raw'] == 'N'
    assert row['bid_exchange_decoded'] == ['NYSE']
    assert row['exchange_resolution_status'] == 'resolved'


def test_candidates_preserve_full_contract_identity_for_replay():
    rows = candidates_from_snapshots({'snapshots': {'AAPL:2026-11-20': {'calls': [{
        'strike': 100, 'bid': 2, 'ask': 2.2, 'conId': 12345,
        'localSymbol': 'AAPL  261120C00100000', 'tradingClass': 'AAPL',
        'currency': 'USD', 'multiplier': 100,
    }], 'puts': []}}})
    row = rows[0]
    assert row['conId'] == 12345
    assert row['con_id'] == 12345
    assert row['localSymbol'] == 'AAPL  261120C00100000'
    assert row['tradingClass'] == 'AAPL'
    assert row['contract_identity']['conId'] == 12345
    assert row['contract_identity']['right'] is None


def test_candidates_use_legacy_open_interest_alias_when_canonical_is_none():
    rows = candidates_from_snapshots({'snapshots': {'AAPL:2026-01-01': {'calls': [{
        'strike': 100, 'bid': 2, 'ask': 2.2,
        'open_interest': None, 'openInterest': 18,
        'open_interest_source': None, 'openInterestSource': 'ibkr_legacy',
        'open_interest_as_of': None, 'openInterestAsOf': '2026-10-13T14:00:00+00:00',
    }], 'puts': []}}})
    row = rows[0]
    assert row['open_interest'] == 18
    assert row['open_interest_source'] == 'ibkr_legacy'
    assert row['open_interest_as_of'] == '2026-10-13T14:00:00+00:00'


def test_candidates_preserve_greek_and_iv_fallback_provenance():
    rows = candidates_from_snapshots({'snapshots': {'AAPL:2026-01-01': {'calls': [{
        'strike': 100, 'bid': 2, 'ask': 2.2, 'delta': 0.5,
        'implied_volatility_percent': 35.0,
        'greeks_source': 'local_calculator_fallback',
        'iv_source': 'self_calculated',
    }], 'puts': []}}})
    assert rows[0]['greeks_source'] == 'local_calculator_fallback'
    assert rows[0]['iv_source'] == 'self_calculated'
    assert 'self_calculated_greeks_fallback' in rows[0]['quote_quality_warnings']


def test_candidates_preserve_ibkr_greeks_for_strike_review():
    rows = candidates_from_snapshots({'snapshots': {'AMZN:2026-10-16': {'calls': [{
        'strike': 275, 'bid': 0.82, 'ask': 0.85,
        'delta': 0.18, 'gamma': 0.02, 'theta': -0.03, 'vega': 0.08,
        'greeks_source': 'ibkr_snapshot', 'iv_source': 'ibkr_snapshot',
        'bid_exchange': 'CBOE', 'ask_exchange': 'CBOE',
    }], 'puts': []}}})
    assert rows[0]['delta'] == 0.18
    assert rows[0]['gamma'] == 0.02
    assert rows[0]['theta'] == -0.03
    assert rows[0]['vega'] == 0.08


def test_candidates_preserve_underlying_price_provenance_separately_from_stock_quote():
    rows = candidates_from_snapshots({
        'snapshots': {'AAPL:2026-11-20': {'calls': [{
            'strike': 100, 'bid': 2, 'ask': 2.2,
            'underlying_price': 101.5,
            'underlying_price_source': 'ibkr_option_model_greeks',
            'underlying_price_timestamp_status': 'local_capture_time_only',
        }], 'puts': []}},
    })
    assert rows[0]['current_price'] is None
    assert rows[0]['underlying_price'] == 101.5
    assert rows[0]['underlying_price_source'] == 'ibkr_option_model_greeks'
    assert rows[0]['underlying_price_timestamp_status'] == 'local_capture_time_only'


def test_candidates_preserve_timing_context_from_available_snapshot_fields():
    rows = candidates_from_snapshots({
        'snapshots': {'AAPL:2026-11-20': {'calls': [{
            'strike': 100, 'bid': 2, 'ask': 2.2,
            'implied_volatility_percent': 48.0,
            'historical_volatility': 30.0,
            'theta': -0.2,
            'trend_confirmation': False,
        }], 'puts': []}},
    }, current_prices={'AAPL': 100.0})
    timing = rows[0]['entry_exit_timing']
    assert timing['manual_review_required'] is True
    assert timing['iv_context']['implied_vs_realized_ratio'] == 1.6
    assert timing['entry_trigger']['status'] == 'not_available'
    assert 'trend_not_confirmed' in timing['reasons']


def test_candidates_block_low_liquidity_rows_as_diagnostic_only():
    rows = candidates_from_snapshots({'snapshots': {'AAPL:2026-01-01': {'calls': [{
        'strike': 100, 'bid': 2, 'ask': 2.2, 'data_quality': 'low_liquidity',
    }], 'puts': []}}})
    assert rows[0]['execution_blocked'] is True
    assert rows[0]['ranking_eligibility'] == 'diagnostic_only'

def test_candidates_block_chain_level_frozen_data_and_wide_spread():
    rows = candidates_from_snapshots({
        'snapshots': {'AAPL:2026-01-01': {
            'market_data_type': 'Frozen',
            'calls': [{'strike': 100, 'bid': 1.0, 'ask': 2.0}],
            'puts': [],
        }},
    })
    assert rows[0]['execution_blocked'] is True
    assert rows[0]['ranking_eligibility'] == 'diagnostic_only'
    assert 'delayed_or_frozen_market_data' in rows[0]['quote_quality_warnings']


def test_candidates_preserve_unknown_rth_state_instead_of_fabricating_false():
    rows = candidates_from_snapshots({
        'snapshots': {'AAPL:2026-01-01': {
            'market_data_type': 1,
            'calls': [{'strike': 100, 'bid': 1.0, 'ask': 1.1}],
            'puts': [],
        }},
    })
    assert rows[0]['outside_rth'] is None
    assert rows[0]['execution_blocked'] is True
    assert 'outside_rth_unverified' in rows[0]['quote_quality_warnings']

def test_scan_and_rank_returns_auditable_workflow():
    class Fetcher:
        def get_option_chain(self, ticker, expiry, **kwargs):
            return {'calls': [{'strike': 100, 'bid': 2, 'ask': 2.2, 'data_quality': 'good'}], 'puts': []}
    result = scan_and_rank(Fetcher(), ['AAPL'], ['2026-01-01'])
    assert result['snapshot_count'] == 1
    assert result['candidate_count'] == 2
    assert result['candidate_audit_schema'] == 'full_ranked_candidate_rows_v1'
    assert result['candidate_audit_row_count'] == result['candidate_count']
    assert len(result['candidate_audit_rows']) == result['candidate_count']
    assert result['scan_algorithm']['full_candidate_rows_persisted'] is True
    assert result['summary']['ticker_count'] == 1
    assert result['scan_algorithm']['full_universe_ranked'] is True
    assert result['strike_scan']['requested_scope'] == 'all_listed'
    assert result['strike_scan']['coverage_status'] == 'unavailable'
    assert result['candidate_execution_quality']['status'] == 'all_blocked'
    assert result['candidate_execution_quality']['candidate_count'] == result['candidate_count']
    assert result['candidate_execution_quality']['review_candidate_count'] == 0
    assert 'quote_condition_unverified' not in result['candidate_execution_quality']['blocker_counts']
    assert result['candidate_execution_quality']['provider_evidence_warning_counts']['quote_condition_unverified'] == result['candidate_count']
    assert all('quote_condition_unverified' in row['quote_quality_warnings'] for row in result['ranked'])


def test_scan_and_rank_reports_full_strike_scope_only_when_provider_confirms_it():
    class Fetcher:
        def get_option_chain(self, ticker, expiry, **kwargs):
            assert kwargs['include_all_strikes'] is True
            return {
                'calls': [{'strike': 95, 'bid': 2, 'ask': 2.2}],
                'puts': [],
                'strike_scope': 'all_available',
                'contract_coverage': {'full_strike_coverage': True},
            }

    result = scan_and_rank(Fetcher(), ['AAPL'], ['2026-12-18'], limit=2)
    assert result['strike_scan']['coverage_status'] == 'full'
    assert result['strike_scan']['full_scope_snapshot_count'] == 1
    assert result['strike_scan']['all_analyzed_expirations_have_full_strike_scope'] is True

def test_scan_and_rank_preserves_refreshed_snapshot_provenance():
    class RefreshedSnapshotFetcher:
        def get_option_chain(self, ticker, expiry, **kwargs):
            return {
                'calls': [{'strike': 100, 'bid': 2, 'ask': 2.2, 'data_quality': 'good'}],
                'puts': [], 'data_source': 'ibkr_snapshot',
                'market_data_type': 'live',
                'option_chain_quality': {'two_sided_quote_count': 1},
            }
    result = scan_and_rank(RefreshedSnapshotFetcher(), ['AAPL'], ['2026-01-01'])
    assert result['ranked'][0]['snapshot_source'] == 'ibkr_snapshot'
    assert result['ranked'][0]['market_data_type'] == 'live'
    assert result['ranked'][0]['option_chain_quality']['two_sided_quote_count'] == 1

def test_candidates_from_snapshots_accepts_dataframe_payload():
    import pandas as pd
    payload = {'calls': pd.DataFrame([{'strike': 100, 'bid': 2, 'ask': 2.2}]), 'puts': pd.DataFrame()}
    rows = candidates_from_snapshots({'snapshots': {'AAPL:2026-01-01': payload}})
    assert len(rows) == 2
    assert rows[0]['snapshot_source'] == 'unknown'

def test_normalize_screening_results_deduplicates_symbols_and_keeps_source():
    result = normalize_screening_results([{'symbol': 'aapl', 'rsi': 55}, {'ticker': 'AAPL'}, 'msft'], source='finviz')
    assert result['tickers'] == ['AAPL', 'MSFT']
    assert result['source'] == 'finviz'
    assert result['rows'][0]['screening_row']['rsi'] == 55

def test_screen_and_rank_preserves_screening_provenance():
    class Fetcher:
        def get_option_chain(self, ticker, expiry, **kwargs):
            return {'calls': [], 'puts': []}
    result = screen_and_rank(Fetcher(), [{'symbol': 'aapl'}], ['2026-01-01'], source='finnhub')
    assert result['screening']['source'] == 'finnhub'
    assert result['screening']['tickers'] == ['AAPL']

def test_rank_candidates_prefers_ev_and_quality():
    result = rank_candidates([
        {"ticker": "AAA", "status": "priced", "expected_value_per_contract": 100, "data_quality": "complete"},
        {"ticker": "BBB", "status": "priced", "expected_value_per_contract": 105, "data_quality": "poor"},
    ])
    assert result[0]["ticker"] == "AAA"
    assert "ranking_components" in result[0]
    summary = summarize_rankings(result)
    assert summary["ticker_count"] == 2


def test_rank_candidates_marks_missing_ev_as_diagnostic_not_zero_profit_score():
    ranked = rank_candidates([{
        'ticker': 'AAPL', 'status': 'priced', 'data_quality': 'good',
        'spread_pct': 2.0,
    }])
    assert ranked[0]['ranking_method'] == 'quality_diagnostic_only'
    assert ranked[0]['ranking_components']['expected_value'] is None
    assert ranked[0]['ranking_score_interpretation'] == 'quality_and_spread_heuristic_not_expected_profit'


def test_rank_candidates_penalizes_missing_spread_as_unavailable_not_zero_cost():
    ranked = rank_candidates([{
        'ticker': 'AAPL', 'status': 'available', 'data_quality': 'low_liquidity',
    }])
    assert ranked[0]['ranking_components']['spread_penalty'] is None
    assert ranked[0]['ranking_component_fallbacks']['spread_penalty'] == 100.0
    assert ranked[0]['ranking_score'] is None
    assert ranked[0]['ranking_score_input_status'] == 'uses_missing_input_fallbacks'


def test_multi_ticker_scan_balances_limited_diagnostic_rows_and_reports_all_candidates():
    class Fetcher:
        def get_option_chain(self, ticker, expiry, **kwargs):
            return {
                'calls': [{'strike': 100, 'bid': 1.0, 'ask': 1.1,
                           'data_quality': 'good', 'bid_exchange': 'CBOE', 'ask_exchange': 'CBOE'}],
                'puts': [{'strike': 100, 'bid': 1.0, 'ask': 1.1,
                          'data_quality': 'good', 'bid_exchange': 'CBOE', 'ask_exchange': 'CBOE'}],
                'data_source': 'ibkr_snapshot', 'market_data_type': 1,
            }

    result = scan_and_rank(
        Fetcher(), ['AAPL', 'MSFT'], ['2026-11-20', '2026-12-18'], limit=8,
    )
    ranked = result['ranked']
    assert len(ranked) == 8
    assert {row['ticker'] for row in ranked} == {'AAPL', 'MSFT'}
    assert {row['expiration'] for row in ranked} == {'2026-11-20', '2026-12-18'}
    assert {row['strategy'] for row in ranked} == {
        'long_call', 'short_call', 'long_put', 'short_put',
    }
    assert result['candidate_coverage']['ticker_count'] == 2
    assert result['candidate_coverage']['candidate_count'] == 16
    assert result['expected_value_coverage'] == {'available_count': 0, 'candidate_count': 16}
    assert result['ranking_method'] == 'quality_diagnostic_only'


def test_scan_reports_expected_value_missing_input_diagnostics():
    class Fetcher:
        def get_option_chain(self, ticker, expiry, **kwargs):
            return {
                'calls': [{'strike': 100, 'bid': 1.0, 'ask': 1.1,
                           'data_quality': 'good', 'bid_exchange': 'CBOE', 'ask_exchange': 'CBOE',
                           'implied_volatility': 0.25}],
                'puts': [], 'data_source': 'ibkr_snapshot', 'market_data_type': 1,
            }

    result = scan_and_rank(Fetcher(), ['AAPL'], ['2026-11-20'], limit=4)
    diagnostics = result['expected_value_diagnostics']
    assert diagnostics['available_count'] == 0
    assert diagnostics['unavailable_count'] == 2
    assert diagnostics['status'] == 'unavailable'
    assert diagnostics['missing_input_counts']['current_price'] == 2
    assert diagnostics['reason_counts']['execution_quality_gate'] == 2
    assert all(row['expected_value_diagnostics']['status'] == 'unavailable' for row in result['ranked'])


def test_scan_keeps_ev_unavailable_when_only_iv_fallback_is_available():
    class Fetcher:
        def get_option_chain(self, ticker, expiry, **kwargs):
            return {
                'calls': [{
                    'strike': 100, 'bid': 2.0, 'ask': 2.2,
                    'data_quality': 'good', 'bid_exchange': 'CBOE', 'ask_exchange': 'CBOE',
                    'implied_volatility_decimal': 0.25, 'iv_source': 'ibkr_snapshot',
                    'greeks_source': 'ibkr_snapshot', 'delta': 0.5,
                    'multiplier': 100, 'outside_rth': False,
                }],
                'puts': [], 'data_source': 'ibkr_snapshot', 'market_data_type': 1,
            }

    result = scan_and_rank(Fetcher(), ['AAPL'], ['2099-11-20'], current_prices={'AAPL': 100.0}, limit=4)
    rows = [row for row in result['ranked'] if row['strategy'] in {'long_call', 'short_call'}]
    assert rows
    assert all(row['expected_value_diagnostics']['status'] == 'unavailable' for row in rows)
    assert all('forecast_volatility' in row['expected_value_diagnostics']['missing_inputs'] for row in rows)
    assert all(row['annualized_volatility_source'] == 'iv_fallback' for row in rows)
    assert result['expected_value_diagnostics']['available_count'] == 0


def test_scan_keeps_ev_unavailable_when_quote_quality_gate_blocks_row():
    class Fetcher:
        def get_option_chain(self, ticker, expiry, **kwargs):
            return {
                'calls': [{
                    'strike': 100, 'bid': 2.0, 'ask': 2.2,
                    'data_quality': 'good', 'bid_exchange': 'CBOE', 'ask_exchange': 'CBOE',
                    'implied_volatility_decimal': 0.25, 'iv_source': 'ibkr_snapshot',
                    'greeks_source': 'ibkr_snapshot', 'delta': 0.5,
                    'multiplier': 100, 'market_data_type': 2, 'outside_rth': False,
                }],
                'puts': [], 'data_source': 'ibkr_snapshot', 'market_data_type': 2,
            }

    result = scan_and_rank(Fetcher(), ['AAPL'], ['2099-11-20'], current_prices={'AAPL': 100.0}, limit=4)
    rows = [row for row in result['ranked'] if row['strategy'] in {'long_call', 'short_call'}]
    assert rows
    assert all(row['execution_blocked'] is True for row in rows)
    assert all(row['expected_value_diagnostics']['status'] == 'unavailable' for row in rows)
    assert all(row['expected_value_diagnostics']['reason'] == 'execution_quality_gate' for row in rows)
    assert result['expected_value_diagnostics']['available_count'] == 0


def test_scan_prefers_forecast_volatility_over_iv_fallback():
    class Fetcher:
        def get_option_chain(self, ticker, expiry, **kwargs):
            return {
                'calls': [{
                    'strike': 100, 'bid': 2.0, 'ask': 2.2,
                    'data_quality': 'good', 'bid_exchange': 'CBOE', 'ask_exchange': 'CBOE',
                    'implied_volatility_decimal': 0.25, 'iv_source': 'ibkr_snapshot',
                    'greeks_source': 'ibkr_snapshot', 'delta': 0.5,
                    'volatility_forecast': {
                        'status': 'available', 'forecast_volatility': 0.30,
                        'model_name': 'test_forecast',
                    },
                    'open_interest': 100,
                    'open_interest_age_days': 1,
                    'quote_condition_available': True,
                    'quote_condition_source': 'test_opra',
                    'outside_rth': False,
                }],
                'puts': [], 'data_source': 'ibkr_snapshot', 'market_data_type': 1,
            }

    result = scan_and_rank(Fetcher(), ['AAPL'], ['2099-11-20'], current_prices={'AAPL': 100.0}, limit=4)
    row = next(item for item in result['ranked'] if item['strategy'] == 'long_call')
    assert row['annualized_volatility'] == 0.30
    assert row['annualized_volatility_source'] == 'forecast'


def test_forecast_context_is_isolated_by_ticker_and_expiry():
    snapshot_result = {
        'snapshots': {
            'AAPL:2099-11-20': {'calls': [{'strike': 100, 'bid': 2, 'ask': 2.2}], 'puts': []},
            'AAPL:2099-12-18': {'calls': [{'strike': 100, 'bid': 2, 'ask': 2.2}], 'puts': []},
            'MSFT:2099-11-20': {'calls': [{'strike': 100, 'bid': 2, 'ask': 2.2}], 'puts': []},
        }
    }
    contexts = {
        'AAPL:2099-11-20': {
            'status': 'available', 'forecast_volatility': 0.20,
            'model_name': 'forecast_aapl_near',
        },
        'AAPL:2099-12-18': {
            'status': 'available', 'forecast_volatility': 0.30,
            'model_name': 'forecast_aapl_far',
        },
        'MSFT:2099-11-20': {
            'status': 'available', 'forecast_volatility': 0.40,
            'model_name': 'forecast_msft_near',
        },
    }

    rows = candidates_from_snapshots(
        snapshot_result, current_prices={'AAPL': 100, 'MSFT': 100},
        forecast_context_by_key=contexts,
    )

    observed = {
        (row['ticker'], row['expiration']): row['volatility_forecast']['forecast_volatility']
        for row in rows if row['strategy'] == 'long_call'
    }
    assert observed == {
        ('AAPL', '2099-11-20'): 0.20,
        ('AAPL', '2099-12-18'): 0.30,
        ('MSFT', '2099-11-20'): 0.40,
    }
    assert all(row['forecast_context_key'] == f"{row['ticker']}:{row['expiration']}" for row in rows)


def test_scan_builds_module42_context_from_daily_ohlcv_without_cross_ticker_fallback():
    expiration = '2099-11-20'
    key = f'AAPL:{expiration}'
    daily = pd.DataFrame({
        'Open': np.linspace(100, 104, 40),
        'High': np.linspace(101, 105, 40),
        'Low': np.linspace(99, 103, 40),
        'Close': np.linspace(100, 104, 40),
        'Volume': np.full(40, 1000),
    }, index=pd.date_range('2026-01-01', periods=40, freq='D'))

    class Fetcher:
        def get_option_chain(self, ticker, expiry, **kwargs):
            return {
                'calls': pd.DataFrame([{
                    'strike': 100, 'bid': 2.0, 'ask': 2.2,
                    'implied_volatility_decimal': 0.25,
                    'iv_source': 'ibkr_snapshot',
                    'quote_observed_at': '2026-11-25T15:00:00+00:00',
                }]),
                'puts': pd.DataFrame(), 'data_source': 'ibkr_snapshot', 'market_data_type': 1,
            }

        def get_daily_candles(self, ticker, days=200):
            return daily

    result = scan_and_rank(
        Fetcher(), ['AAPL'], [expiration],
        current_prices={'AAPL': 100.0}, limit=2,
    )
    context = result['forecast_context']['contexts'][key]
    assert context['status'] == 'available'
    assert context['provenance']['key'] == key
    assert context['provenance']['daily_points'] == 40
    rows = [row for row in result['ranked'] if row['strategy'] == 'long_call']
    assert rows[0]['annualized_volatility_source'] == 'forecast'
    assert rows[0]['forecast_context_key'] == key
    assert result['snapshot_model_details'][key]['option_activity']['totals']['calls']['contracts'] == 1
    assert {row['model'] for row in result['forecast_validation']['records']} == {'market_iv', 'forecast'}


def test_forecast_daily_ohlcv_is_fetched_once_per_ticker_for_multiple_expiries():
    daily = pd.DataFrame({
        'Open': np.linspace(100, 104, 40),
        'High': np.linspace(101, 105, 40),
        'Low': np.linspace(99, 103, 40),
        'Close': np.linspace(100, 104, 40),
    }, index=pd.date_range('2026-01-01', periods=40, freq='D'))

    class Fetcher:
        def __init__(self):
            self.daily_calls = []

        def get_option_chain(self, ticker, expiry, **kwargs):
            return {'calls': [{'strike': 100, 'bid': 2, 'ask': 2.2}], 'puts': []}

        def get_daily_candles(self, ticker, days=200):
            self.daily_calls.append((ticker, days))
            return daily

    fetcher = Fetcher()
    result = scan_and_rank(
        fetcher, ['AAPL'], ['2099-11-20', '2099-12-18'],
        current_prices={'AAPL': 100.0}, limit=1,
    )
    assert result['forecast_context']['available_count'] == 2
    assert fetcher.daily_calls == [('AAPL', 200)]


def test_integrated_trading_context_reuses_daily_and_has_one_intraday_and_event_request(monkeypatch):
    import calculation_layer.cross_ticker_ranker as ranker_module
    from calculation_layer.trading_context import prepare_daily_candles

    evaluation_time = "2026-11-17T15:07:00+00:00"
    monkeypatch.setattr(ranker_module, "evaluation_timestamp",
                        lambda value=None: pd.Timestamp(value or evaluation_time))
    sessions = pd.date_range("2026-08-01", "2026-11-17", freq="B")
    sessions = sessions[~sessions.isin(pd.to_datetime(["2026-09-07", "2026-11-11"]))]
    sessions = sessions[-65:]
    close = np.linspace(90., 100., len(sessions))
    daily = pd.DataFrame({"Open": close, "High": close + 1, "Low": close - 1,
                          "Close": close, "Volume": 1000}, index=sessions)
    daily.attrs["data_source"] = "IBKR"
    filtered, metadata = prepare_daily_candles(daily, evaluation_time=evaluation_time)
    assert metadata["stale"] is False
    intra_index = pd.date_range("2026-11-17 09:30", periods=3, freq="15min", tz="America/New_York")
    intraday = pd.DataFrame({"Open": [100, 101, 102], "High": [101, 103, 104],
                             "Low": [99, 100, 101], "Close": [100, 102, 103],
                             "Volume": [10, 20, 30]}, index=intra_index)

    class Fetcher:
        def __init__(self):
            self.counts = {"daily": 0, "intraday": 0, "earnings": 0}

        def get_option_chain(self, ticker, expiry, **kwargs):
            return {"calls": [{"strike": 100, "bid": 5.0, "ask": 5.2, "multiplier": 100,
                               "implied_volatility_decimal": .30, "iv_source": "ibkr"}],
                    "puts": [], "data_source": "ibkr", "market_data_type": 1}

        def get_daily_candles(self, ticker, days=200):
            self.counts["daily"] += 1
            return daily

        def get_intraday_bars_cached(self, ticker, **kwargs):
            self.counts["intraday"] += 1
            assert kwargs == {"bar_size": "15 mins", "duration": "1 D"}
            return intraday

        def get_earnings_calendar(self, ticker):
            self.counts["earnings"] += 1
            return {"ticker": ticker, "next_earnings_date": "2026-11-25",
                    "earnings_call_time": "amc", "data_source": "finnhub",
                    "is_estimated": False, "observed_at": "2026-11-17T15:06:00+00:00"}

    fetcher = Fetcher()
    result = scan_and_rank(fetcher, ["AAPL"], ["2026-12-31"], current_prices={"AAPL": 104},
        current_price_observed_at_by_ticker={"AAPL": "2026-11-17T15:06:00+00:00"},
        current_price_freshness_by_ticker={"AAPL": "observed_recent"},
        evaluation_time="2026-11-17T15:06:00+00:00")
    context = result["trading_context_by_ticker"]["AAPL"]
    assert fetcher.counts == {"daily": 1, "intraday": 1, "earnings": 1}
    assert context["daily_reused_from_forecast"] is True
    assert context["input_fetch_calls"] == {"daily": 0, "intraday": 1, "earnings": 1}
    assert context["technical"]["status"] == "available"
    assert context["intraday"]["fetch_attempted"] is True
    assert context["earnings"]["status"] == "provider_calendar"
    assert context["entry_exit"]["status"] == "conditional_observation"
    assert result["forecast_context"]["daily_inputs"]["AAPL"]["rows"]
    assert context["affects_option_ranking"] is True
    assert context["affects_option_candidate_scores"] is False
    decision = result["joint_decision_by_ticker_expiry"]["AAPL:2026-12-31"]
    assert decision["status"] == "available"
    assert decision["direction_bias"] == context["technical"]["trend"].lower()
    assert decision["direction_context"]["news_sentiment_included"] is False
    assert result["evaluation_time"] == evaluation_time
    assert decision["underlying_price_basis"]["price"] == 104
    metrics = decision["strategy_summary"]["long_call"]["diagnostic_candidate"]["joint_metrics"]
    expected_seconds = (pd.Timestamp("2026-12-31T21:00:00+00:00") - pd.Timestamp(evaluation_time)).total_seconds()
    assert abs(metrics["horizon_years"] * (365 * 86400) - expected_seconds) < 1


def test_missing_technical_context_preserves_independent_analysis_without_overall_trade():
    from calculation_layer.cross_ticker_ranker import joint_decisions_from_rank_rows

    rows = [{
        'ticker': 'AAPL', 'expiration': '2026-12-31', 'strategy': strategy,
        'strike': 100, 'multiplier': 100, 'current_price': 100,
        'entry_premium': 2, 'entry_basis': 'ask' if strategy.startswith('long') else 'bid',
        'price_validation_status': 'valid', 'execution_blocked': False,
    } for strategy in ('long_call', 'long_put', 'short_call', 'short_put')]
    decisions = joint_decisions_from_rank_rows(
        rows,
        forecast_contexts={'AAPL:2026-12-31': {
            'status': 'available', 'forecast_volatility': .30, 'source': 'test_forecast',
        }},
        evaluation_time='2026-11-17T15:00:00Z',
    )
    decision = decisions['AAPL:2026-12-31']

    assert decision['direction_status'] == 'unavailable'
    assert decision['direction_bias'] == 'unavailable'
    assert decision['action'] == 'INDEPENDENT_REVIEW'
    assert decision['selected_candidate'] is None
    assert decision['strategy_summary']['long_call']['eligible_count'] == 1
    assert decision['strategy_summary']['long_put']['eligible_count'] == 1
    assert decision['strategy_summary']['long_call']['best_candidate']['joint_metrics']['direction_assessment'] == 'unavailable'


def test_scan_wires_all_four_single_leg_directions():
    class Fetcher:
        def get_option_chain(self, ticker, expiry, **kwargs):
            contract = {
                'strike': 100, 'bid': 2.0, 'ask': 2.2,
                'multiplier': 100,
                'data_quality': 'good', 'bid_exchange': 'CBOE', 'ask_exchange': 'CBOE',
                'implied_volatility_decimal': 0.25, 'iv_source': 'ibkr_snapshot',
                'greeks_source': 'ibkr_snapshot', 'delta': 0.5,
                'volatility_forecast': {
                    'status': 'available', 'forecast_volatility': 0.30,
                    'model_name': 'test_forecast',
                },
                'open_interest': 100, 'open_interest_age_days': 1,
                'observed_at': datetime.now(timezone.utc).isoformat(),
                'quote_condition_available': True,
                'quote_condition_source': 'test_opra',
                'outside_rth': False,
            }
            return {
                'calls': [contract], 'puts': [dict(contract)],
                'data_source': 'ibkr_snapshot', 'market_data_type': 1,
            }

    result = scan_and_rank(Fetcher(), ['AAPL'], ['2099-11-20'], current_prices={'AAPL': 100.0}, limit=4)
    by_strategy = {row['strategy']: row for row in result['ranked']}
    assert set(by_strategy) == {'long_call', 'short_call', 'long_put', 'short_put'}
    assert all(row['expected_value_diagnostics']['status'] == 'available' for row in by_strategy.values())
    assert by_strategy['long_call']['entry_basis'] == 'ask'
    assert by_strategy['long_put']['entry_basis'] == 'ask'
    assert by_strategy['short_call']['entry_basis'] == 'bid'
    assert by_strategy['short_put']['entry_basis'] == 'bid'
    assert all(row['probability_of_profit'] is not None for row in by_strategy.values())
    assert by_strategy['long_call']['comparison_cost_per_contract'] == 220.0
    assert by_strategy['long_call']['comparison_cost_label'] == 'premium_debit'
    assert by_strategy['short_put']['comparison_cost_per_contract'] == 10000.0
    assert by_strategy['short_put']['comparison_cost_label'] == 'assignment_capital_required'
    assert by_strategy['short_call']['comparison_cost_per_contract'] == 10000.0
    assert by_strategy['short_call']['comparison_cost_label'] == 'covered_share_or_margin_requirement'


def test_strategy_cost_comparison_excludes_invalid_one_sided_quotes():
    observed_at = datetime.now(timezone.utc).isoformat()

    class Fetcher:
        def get_option_chain(self, ticker, expiry, **kwargs):
            def quote(strike, bid, ask):
                return {
                    'strike': strike, 'bid': bid, 'ask': ask, 'multiplier': 100,
                    'data_quality': 'good', 'bid_exchange': 'CBOE', 'ask_exchange': 'CBOE',
                    'implied_volatility_decimal': 0.25, 'iv_source': 'ibkr_snapshot',
                    'greeks_source': 'ibkr_snapshot', 'delta': 0.30,
                    'open_interest': 100, 'open_interest_age_days': 1,
                    'quote_condition_available': True, 'outside_rth': False,
                    'observed_at': observed_at,
                }

            return {
                'calls': [quote(200, 0.0, 0.01), quote(110, 0.10, 0.11), quote(120, 0.11, 0.12)],
                'puts': [quote(5, 0.0, 0.01), quote(90, 0.10, 0.11)],
                'data_source': 'ibkr_snapshot', 'market_data_type': 1,
            }

    result = scan_and_rank(
        Fetcher(), ['AAPL'], ['2099-11-20'], current_prices={'AAPL': 100.0}, limit=20,
    )
    leaders = result['strategy_rankings']

    assert leaders['long_call']['lowest_cost_candidate']['strike'] == 110
    assert leaders['long_call']['lowest_cost_candidate']['comparison_cost_per_contract'] == 11
    assert leaders['long_put']['lowest_cost_candidate']['strike'] == 90
    assert leaders['short_put']['lowest_cost_candidate']['strike'] == 90
    assert leaders['short_put']['lowest_cost_candidate']['comparison_cost_per_contract'] == 9000
    assert leaders['short_call']['lowest_cost_candidate'] is None
    assert leaders['short_call']['lowest_cost_summary']['status'] == 'same_across_candidates'
    assert leaders['short_call']['lowest_cost_summary']['comparison_cost_per_contract'] == 10000


def test_ranker_preserves_valid_zero_feature_scores():
    row = rank_candidates([{
        'status': 'priced', 'strategy': 'long_call', 'delta': 0.30,
        'surface_dislocation_percent_points': 100.0,
        'expected_return_ratio': -10.0, 'probability_of_profit': 0.0,
    }])[0]

    assert row['ranking_components']['surface_fit'] == 0.0
    assert row['ranking_components']['model_score'] == 0.0


def test_delta_fit_has_no_implicit_user_point_three_preference():
    from calculation_layer.cross_ticker_ranker import _delta_fit
    default = _delta_fit('long_call', .30)
    explicit = _delta_fit('long_call', .30, user_reference_delta=.30)
    assert default['user_reference_delta'] is None
    assert default['user_reference_score'] is None
    assert default['score'] == default['heuristic_band_score']
    assert explicit['user_reference_delta'] == .30
    assert explicit['score'] > default['score']
    assert default['source'] == 'project_heuristic_delta_bands'


def test_explicit_low_percentage_iv_is_not_multiplied_by_one_hundred():
    from calculation_layer.cross_ticker_ranker import _iv_hv_fit
    fit = _iv_hv_fit('long_call', {'implied_volatility_percent': .5, 'realized_volatility_pct': 20})
    assert fit['iv_percent'] == .5
    assert fit['realized_percent'] == 20
    assert fit['iv_hv_ratio'] == .025


def test_common_stock_price_basis_does_not_depend_on_strategy_rank_order():
    from calculation_layer.cross_ticker_ranker import joint_decisions_from_rank_rows
    rows = [
        {'ticker': 'TEST', 'expiration': '2026-12-31', 'strategy': 'long_call',
         'current_price': 100, 'stock_quote_observed_at': '2026-11-24T14:30:55Z',
         'conId': 1, 'strike': 100, 'multiplier': 100, 'entry_premium': 2,
         'price_validation_status': 'valid', 'execution_blocked': True},
        {'ticker': 'TEST', 'expiration': '2026-12-31', 'strategy': 'long_put',
         'current_price': 100.2, 'stock_quote_observed_at': '2026-11-24T14:31:00Z',
         'conId': 2, 'strike': 100, 'multiplier': 100, 'entry_premium': 2,
         'price_validation_status': 'valid', 'execution_blocked': True},
    ]
    kwargs = {'forecast_contexts': {'TEST:2026-12-31': {'status': 'available', 'forecast_volatility': .3}},
              'evaluation_time': '2026-11-24T14:31:23Z'}
    forward = joint_decisions_from_rank_rows(rows, **kwargs)['TEST:2026-12-31']
    reverse = joint_decisions_from_rank_rows(list(reversed(rows)), **kwargs)['TEST:2026-12-31']
    assert forward['underlying_price_basis'] == reverse['underlying_price_basis']
    assert forward['underlying_price_basis']['price'] == 100
    assert forward['strategy_summary']['long_call']['diagnostic_candidate']['joint_metrics'] == reverse['strategy_summary']['long_call']['diagnostic_candidate']['joint_metrics']


def test_joint_ranker_provider_evidence_only_gap_is_review_required():
    from calculation_layer.cross_ticker_ranker import joint_decisions_from_rank_rows

    row = {
        'ticker': 'AAPL', 'expiration': '2099-11-20', 'strategy': 'long_call',
        'strike': 100, 'multiplier': 100, 'current_price': 100,
        'entry_premium': 2, 'entry_basis': 'ask',
        'price_validation_status': 'valid', 'execution_blocked': False,
        'execution_block_reasons': [],
        'quote_quality_warnings': [
            'exchange_provenance_missing',
            'open_interest_not_fresh',
            'quote_condition_unverified',
        ],
    }
    decision = joint_decisions_from_rank_rows(
        [row],
        forecast_contexts={'AAPL:2099-11-20': {
            'status': 'available', 'forecast_volatility': .30,
            'source': 'test_forecast',
        }},
        evaluation_time='2026-12-08T15:00:00Z',
    )['AAPL:2099-11-20']

    candidate = decision['strategy_summary']['long_call']['diagnostic_candidate']
    assert candidate['execution_gate'] == 'review_required'


def test_joint_ranker_clean_row_remains_pass():
    from calculation_layer.cross_ticker_ranker import joint_decisions_from_rank_rows

    row = {
        'ticker': 'AAPL', 'expiration': '2099-11-20', 'strategy': 'long_call',
        'strike': 100, 'multiplier': 100, 'current_price': 100,
        'entry_premium': 2, 'entry_basis': 'ask',
        'price_validation_status': 'valid', 'execution_blocked': False,
        'execution_block_reasons': [], 'quote_quality_warnings': [],
    }
    decision = joint_decisions_from_rank_rows(
        [row],
        forecast_contexts={'AAPL:2099-11-20': {
            'status': 'available', 'forecast_volatility': .30,
            'source': 'test_forecast',
        }},
        evaluation_time='2026-12-08T15:00:00Z',
    )['AAPL:2099-11-20']

    candidate = decision['strategy_summary']['long_call']['best_candidate']
    assert candidate['execution_gate'] == 'pass'


@pytest.mark.parametrize(
    ('as_of', 'age', 'ask', 'severity', 'expected_gate'),
    [
        ('2026-11-24', 1, 2.0, 'INFO', 'pass'),
        ('2026-11-23', 2, 2.0, 'WARNING', 'review_required'),
        ('2026-11-18', 5, 2.0, 'WARNING', 'review_required'),
        ('2026-11-13', 8, 2.0, 'WARNING', 'review_required'),
        ('2026-11-13', 8, 3.0, 'BLOCKER', 'blocked'),
    ],
)
def test_oi_age_warns_without_blocking_valid_quotes(as_of, age, ask, severity, expected_gate):
    from calculation_layer.cross_ticker_ranker import (
        _candidate_gate_audit,
        joint_decisions_from_rank_rows,
    )

    key = 'TEST:2026-12-31'
    evaluation_time = '2026-11-25T14:43:31Z'
    contract = {
        'strike': 100.0, 'bid': 1.9, 'ask': ask, 'multiplier': 100,
        'data_source': 'ibkr_snapshot', 'market_data_type': 1,
        'observed_at': '2026-11-25T14:43:25Z', 'outside_rth': False,
        'bid_exchange': 'CBOE', 'ask_exchange': 'CBOE',
        'quote_condition_available': True,
        'open_interest': 120.0,
        'open_interest_observed_at': '2026-11-25T14:43:25Z',
        'open_interest_as_of': f'{as_of}T16:00:00-05:00',
        'open_interest_as_of_source': 'inferred_previous_trading_day_close',
    }
    forecasts = {key: {'status': 'available', 'forecast_volatility': 0.30}}
    rows = candidates_from_snapshots(
        {'snapshots': {key: {'calls': [contract], 'puts': []}}},
        current_prices={'TEST': 100.0},
        forecast_context_by_key=forecasts,
        evaluation_time=evaluation_time,
    )
    row = next(row for row in rows if row['strategy'] == 'long_call')
    assert row['open_interest_age_trading_days'] == age
    assert row['open_interest_as_of_source'] == 'inferred_previous_trading_day_close'
    if age > 5:
        assert 'stale_open_interest' in row['quote_quality_warnings']
    assert row['execution_block_reasons'] == (['wide_spread'] if ask == 3.0 else [])
    trace = {item['gate']: item for item in _candidate_gate_audit(row, {})}
    assert trace['provider_evidence']['severity'] == ('WARNING' if age > 1 else 'INFO')
    assert trace['quote_execution']['severity'] == severity
    assert row['ranking_eligibility'] == ('diagnostic_only' if severity == 'BLOCKER' else 'review_candidate')

    decision = joint_decisions_from_rank_rows(
        [row], forecast_contexts=forecasts, evaluation_time=evaluation_time,
    )[key]['strategy_summary']['long_call']
    candidate = decision['best_candidate'] or decision['diagnostic_candidate']
    assert candidate['execution_gate'] == expected_gate


def test_candidates_require_quote_condition_and_fresh_open_interest_for_review():
    rows = candidates_from_snapshots({
        'snapshots': {'AAPL:2099-11-20': {
            'market_data_type': 1,
            'calls': [{
                'strike': 100, 'bid': 2.0, 'ask': 2.2,
                'bid_exchange': 'CBOE', 'ask_exchange': 'CBOE',
                'outside_rth': False,
                'open_interest': 100,
                'open_interest_age_days': 1,
                'quote_condition_available': False,
            }],
            'puts': [],
        }},
    })

    assert rows[0]['execution_blocked'] is True
    assert rows[0]['ranking_eligibility'] == 'diagnostic_only'
    assert 'quote_condition_unverified' in rows[0]['quote_quality_warnings']
    assert rows[0]['open_interest_freshness'] == 'fresh'

    missing_oi = candidates_from_snapshots({
        'snapshots': {'AAPL:2099-11-20': {
            'market_data_type': 1,
            'calls': [{
                'strike': 100, 'bid': 2.0, 'ask': 2.2,
                'bid_exchange': 'CBOE', 'ask_exchange': 'CBOE',
                'outside_rth': False,
                'quote_condition_available': True,
            }],
            'puts': [],
        }},
    })
    assert missing_oi[0]['execution_blocked'] is True
    assert 'open_interest_not_fresh' in missing_oi[0]['quote_quality_warnings']


def test_candidates_mark_non_executable_quality_without_dropping_diagnostic_row():
    rows = candidates_from_snapshots({'snapshots': {'AAPL:2026-01-01': {'calls': [{
        'strike': 100, 'bid': 2, 'ask': 2.2,
        'warnings': ['exchange_provenance_missing'],
    }], 'puts': []}}})
    assert rows[0]['execution_blocked'] is True
    assert rows[0]['ranking_eligibility'] == 'diagnostic_only'


def test_candidates_block_nan_quotes_as_diagnostic_only():
    rows = candidates_from_snapshots({'snapshots': {'AAPL:2026-01-01': {'calls': [{
        'strike': 100, 'bid': float('nan'), 'ask': 2.2,
    }], 'puts': []}}})
    assert rows[0]['execution_blocked'] is True
    assert 'invalid_quote_value' in rows[0]['quote_quality_warnings']


def test_candidates_replay_normalized_invalid_quote_provenance():
    rows = candidates_from_snapshots({'snapshots': {'AAPL:2026-01-01': {'calls': [{
        'strike': 100, 'bid': None, 'ask': 2.2,
        'invalid_quote_fields': ['bid'],
    }], 'puts': []}}})
    assert rows[0]['execution_blocked'] is True
    assert 'invalid_quote_value' in rows[0]['quote_quality_warnings']
    assert rows[0]['ranking_eligibility'] == 'diagnostic_only'


def test_greeks_rank_uses_entry_side_and_verified_calendar_theta():
    base = {
        'status': 'priced', 'ticker': 'XYZ', 'strike': 105, 'current_price': 100,
        'bid': 2.0, 'ask': 4.0, 'delta': 0.40, 'gamma': 0.05,
        'theta': -0.1, 'theta_day_count_basis': '365 calendar days',
        'theta_day_count_basis_verified': True, 'vega': 0.2,
        'vega_unit': 'USD per volatility point', 'implied_volatility_percent': 30,
        'realized_volatility_pct': 20,
    }
    long, short = sorted(rank_candidates([
        dict(base, strategy='long_call', entry_premium=4.0, entry_basis='ask'),
        dict(base, strategy='short_call', entry_premium=2.0, entry_basis='bid'),
    ]), key=lambda row: row['strategy'])
    assert long['premium_greeks']['theta_pct_of_entry_premium_per_day'] == -2.5
    assert short['premium_greeks']['theta_pct_of_entry_premium_per_day'] == -5.0
    assert long['premium_greeks']['vega_pct_of_entry_premium_per_vol_point'] == 5.0
    assert short['premium_greeks']['vega_pct_of_entry_premium_per_vol_point'] == 10.0
    assert long['premium_greeks']['gamma_theta_breakeven_move'] == 2.0
    assert long['ranking_components']['gamma_theta_fit'] < short['ranking_components']['gamma_theta_fit']
    assert long['strategy_rank'] == short['strategy_rank'] == 1

    unverified = rank_candidates([dict(
        base, strategy='long_call', entry_premium=4.0, entry_basis='ask',
        theta_day_count_basis_verified=False,
    )])[0]
    assert unverified['premium_greeks']['theta_pct_of_entry_premium_per_day'] is None
    assert unverified['premium_greeks']['gamma_theta_breakeven_move'] is None
    assert unverified['ranking_components']['gamma_theta_fit'] is None


def test_ranker_discloses_defaults_separately_from_computed_scores():
    row = rank_candidates([{
        'status': 'priced', 'strategy': 'short_call',
        'implied_volatility_percent': 30, 'volume': 0, 'spread_pct': 30,
    }])[0]

    assert row['ranking_score_input_status'] == 'uses_missing_input_fallbacks'
    for feature in ('delta_band_fit', 'iv_hv_fit', 'surface_fit', 'model_score', 'liquidity'):
        assert row['ranking_components'][feature] is None
    for feature in ('delta_band_fit', 'iv_hv_fit', 'surface_fit', 'model_pop', 'open_interest'):
        assert row['ranking_component_fallbacks'][feature] == 50.0
    assert row['liquidity_selection']['volume_score'] == 0.0
    assert 'volume' not in row['ranking_component_fallbacks']
    assert row['ranking_score'] is None


def test_ranker_keeps_internal_order_when_headline_score_is_unavailable():
    ranked = rank_candidates([
        {
            'ticker': 'LOW', 'status': 'priced', 'strategy': 'long_call',
            'expected_value_per_contract': 10.0,
        },
        {
            'ticker': 'HIGH', 'status': 'priced', 'strategy': 'long_call',
            'expected_value_per_contract': 20.0,
        },
    ], limit=2)

    assert [row['ticker'] for row in ranked] == ['HIGH', 'LOW']
    assert all(row['ranking_score'] is None for row in ranked)
    assert all('_ranking_sort_score' not in row for row in ranked)
