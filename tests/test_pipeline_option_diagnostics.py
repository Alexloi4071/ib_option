from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from calculation_layer.pipeline_option_diagnostics import OptionPipelineDiagnostics
from main import OptionsAnalysisSystem
from output_layer.report_generator import ReportGenerator
from output_layer.strike_surface_analyzer import StrikeSurfaceAnalyzer


def _option_row(
    strike: float,
    *,
    bid: float,
    ask: float,
    mark: float,
    last: float | None = None,
    open_interest: int = 100,
    volume: int = 25,
    iv: float = 0.25,
) -> dict:
    return {
        'strike': strike,
        'multiplier': 100,
        'bid': bid,
        'ask': ask,
        'bid_size': 10,
        'ask_size': 10,
        'markPrice': mark,
        'lastPrice': mark if last is None else last,
        'openInterest': open_interest,
        'volume': volume,
        'impliedVolatility': iv,
        'quote_observed_at': datetime.now(timezone.utc).isoformat(),
        'market_data_type': 1,
        'outside_rth': False,
        'data_source': 'ibkr_snapshot',
    }


def _well_quoted_chain() -> dict:
    calls = [
        _option_row(95.0, bid=6.8, ask=7.2, mark=7.0, open_interest=320, volume=65),
        _option_row(100.0, bid=3.8, ask=4.2, mark=4.0, open_interest=480, volume=85),
        _option_row(105.0, bid=1.8, ask=2.2, mark=2.0, open_interest=290, volume=55),
    ]
    puts = [
        _option_row(95.0, bid=1.7, ask=2.1, mark=1.9, open_interest=305, volume=52),
        _option_row(100.0, bid=3.6, ask=4.0, mark=3.8, open_interest=510, volume=88),
        _option_row(105.0, bid=6.4, ask=6.8, mark=6.6, open_interest=330, volume=60),
    ]
    return {'calls': calls, 'puts': puts}


def test_chain_completeness_allows_frozen_provisional_ranking_when_quotes_are_complete():
    diagnostics = OptionPipelineDiagnostics()
    option_chain = _well_quoted_chain()
    for side in ('calls', 'puts'):
        for row in option_chain[side]:
            row['data_source'] = 'ibkr_snapshot'
            row['market_data_type'] = 1

    audit = diagnostics.assess_chain_completeness(
        option_chain=option_chain,
        current_price=100.0,
        session_type='premarket',
        nearby_count=3,
    )

    assert audit['status'] == 'usable'
    assert audit['execution_mode'] == 'frozen_provisional'
    assert audit['overall']['quote_only_diagnostic_ready'] is True
    assert audit['overall']['ranking_ready'] is True
    assert audit['overall']['avg_bid_ask_coverage_pct'] == 100.0
    assert audit['overall']['atm_executable_count'] >= 2


def test_chain_coverage_keeps_open_interest_stale_bands_distinct():
    diagnostics = OptionPipelineDiagnostics()
    coverage = diagnostics._build_side_coverage(
        [
            {
                'strike': 100.0,
                'bid': 1.0,
                'ask': 1.1,
                'open_interest': 100,
                'volume': 10,
                'open_interest_freshness': 'stale_2_5_days',
            },
            {
                'strike': 105.0,
                'bid': 1.0,
                'ask': 1.1,
                'open_interest': 100,
                'volume': 10,
                'open_interest_freshness': 'stale_over_5_days',
            },
            {
                'strike': 110.0,
                'bid': 1.0,
                'ask': 1.1,
                'open_interest': 100,
                'volume': 10,
                'open_interest_freshness': 'stale',
            },
        ],
        current_price=100.0,
        nearby_count=2,
    )

    assert coverage['open_interest_stale_count'] == 3
    assert coverage['open_interest_stale_2_5_days_count'] == 1
    assert coverage['open_interest_stale_over_5_days_count'] == 1


def test_normalize_option_chain_preserves_ibkr_greeks_metadata():
    diagnostics = OptionPipelineDiagnostics()
    normalized = diagnostics.normalize_option_chain(
        {
            'calls': [
                {
                    'strike': 100.0,
                    'bid': 3.8,
                    'ask': 4.2,
                    'markPrice': 4.0,
                    'lastPrice': 4.1,
                    'openInterest': 480,
                    'volume': 85,
                    'impliedVolatility': 0.32,
                    'delta': 0.5688,
                    'gamma': 0.0808,
                    'theta': -0.0289,
                    'vega': 0.0626,
                    'greeks_source': 'ibkr_snapshot',
                    'raw_greeks_missing_fields': [],
                }
            ],
            'puts': [],
        }
    )

    row = normalized['calls'][0]
    assert row['delta'] == pytest.approx(0.5688)
    assert row['gamma'] == pytest.approx(0.0808)
    assert row['theta'] == pytest.approx(-0.0289)
    assert row['vega'] == pytest.approx(0.0626)
    assert row['greeks_source'] == 'ibkr_snapshot'
    assert row['raw_greeks_missing_fields'] == []


def test_normalize_option_chain_does_not_relabel_effective_fallback_as_raw_source():
    diagnostics = OptionPipelineDiagnostics()
    row = diagnostics.normalize_option_chain({
        'data_source': 'ibkr_snapshot',
        'calls': [{
            **_option_row(100.0, bid=2.0, ask=2.2, mark=2.1),
            'iv_source': 'local_calculator_fallback',
            'iv_source_raw': None,
            'iv_source_raw_status': 'unavailable_from_provider',
            'iv_source_effective': 'local_calculator_fallback',
            'greeks_source': 'local_calculator_fallback',
            'greeks_source_raw': 'ibkr_snapshot',
            'greeks_source_raw_status': 'provider_fields_missing',
            'greeks_source_effective': 'local_calculator_fallback',
            'greeks_were_calculated': True,
            'raw_greeks_missing_fields': ['delta'],
        }],
        'puts': [],
    })['calls'][0]

    assert row['iv_source_raw'] is None
    assert row['iv_source_raw_status'] == 'unavailable_from_provider'
    assert row['iv_source_effective'] == 'local_calculator_fallback'
    assert row['greeks_source_raw'] == 'ibkr_snapshot'
    assert row['greeks_source_raw_status'] == 'provider_fields_missing'
    assert row['greeks_source_effective'] == 'local_calculator_fallback'


def test_chain_coverage_infers_oi_asof_from_previous_trading_day():
    diagnostics = OptionPipelineDiagnostics()
    chain = {
        'calls': [{
            **_option_row(100.0, bid=1.0, ask=1.2, mark=1.1),
            'open_interest_as_of': None,
            'open_interest_as_of_status': 'unavailable',
            'open_interest_observed_at': '2026-11-05T14:00:00+00:00',
        }],
        'puts': [{
            **_option_row(100.0, bid=1.5, ask=1.7, mark=1.6),
            'openInterestAsOf': '2026-11-05T00:00:00Z',
            'open_interest_observed_at': '2026-11-05T14:00:00+00:00',
        }],
    }

    audit = diagnostics.assess_chain_completeness(chain, current_price=100.0)

    assert audit['calls']['open_interest_as_of_count'] == 1
    assert audit['puts']['open_interest_as_of_count'] == 1


def test_mark_only_counter_has_explicit_non_executable_quote_definition():
    diagnostics = OptionPipelineDiagnostics()
    chain = {
        'data_source': 'ibkr_snapshot',
        'calls': [{
            **_option_row(100.0, bid=0.0, ask=0.2, mark=0.1),
            'data_source': 'ibkr_snapshot',
        }],
        'puts': [],
    }

    quality = diagnostics._extract_ibkr_market_data_context(
        chain,
        diagnostics.normalize_option_chain(chain),
    )

    assert quality['mark_only_count'] == 1
    assert quality['mark_without_two_sided_quote_count'] == 1


@pytest.mark.parametrize(
    'row',
    [
        {'bid': 0.0, 'ask': 0.0, 'markPrice': 1.0},
        {'bid': 1.0, 'ask': 0.0},
        {'bid': 0.0, 'ask': 1.1},
        {'bid': 1.2, 'ask': 1.1},
        {'bid': 1.0, 'ask': 1.1, 'ask_size': 0},
        {'bid': 1.0, 'ask': 1.1, 'bid_ask_estimated': True},
        {'bid': 1.0, 'ask': 1.1, 'quote_observed_at': '2020-01-01T00:00:00Z'},
    ],
)
def test_payoff_entry_resolver_rejects_non_executable_quotes(row):
    diagnostics = OptionPipelineDiagnostics()
    normalized = {
        **_option_row(100, bid=1.0, ask=1.1, mark=1.05),
        **row,
    }

    assert diagnostics._resolve_entry_quote(normalized, 'buy') == (None, 'unavailable')
    assert diagnostics._resolve_entry_quote(normalized, 'sell') == (None, 'unavailable')


def test_module27_payoff_does_not_select_atm_when_module22_has_no_strike():
    result = OptionPipelineDiagnostics().build_quote_based_payoffs(
        _well_quoted_chain(),
        current_price=100.0,
        module22_results={},
    )

    assert result['strategies']['long_call']['status'] == 'unavailable'
    assert 'preferred strike' in result['strategies']['long_call']['reason'].lower()


def test_normalize_option_chain_preserves_contract_terms_and_identity():
    diagnostics = OptionPipelineDiagnostics()
    row = diagnostics.normalize_option_chain({
        'calls': [{
            **_option_row(100.0, bid=3.8, ask=4.2, mark=4.0),
            'multiplier': 10,
            'conId': 12345,
            'localSymbol': 'ABC   261218C00100000',
            'contract_identity': {'conId': 12345, 'multiplier': 10, 'right': 'C'},
        }],
        'puts': [],
    })['calls'][0]

    assert row['multiplier'] == 10
    assert row['contract_identity'] == {'conId': 12345, 'multiplier': 10, 'right': 'C'}
    assert row['conId'] == 12345
    assert row['localSymbol'] == 'ABC   261218C00100000'


def test_quote_based_payoff_uses_explicit_nonstandard_contract_multiplier():
    diagnostics = OptionPipelineDiagnostics()
    row = {
        **_option_row(100.0, bid=3.8, ask=4.2, mark=4.0),
        'multiplier': 10,
        'contract_identity': {'conId': 12345, 'multiplier': 10, 'right': 'C'},
    }
    result = diagnostics.build_quote_based_payoffs(
        {'calls': [row], 'puts': []},
        current_price=100.0,
        module22_results={'long_call': {'top_recommendations': [{'strike': 100.0}]}},
    )['strategies']['long_call']

    assert result['status'] == 'priced'
    assert result['contract_multiplier'] == 10
    assert result['premium_per_contract'] == 42.0
    assert result['max_loss'] == 42.0


@pytest.mark.parametrize(
    ('terms', 'reason'),
    [
        ({'multiplier': None}, 'missing'),
        ({'multiplier': 100, 'contract_multiplier': 10}, 'conflict'),
        ({'multiplier': 100, 'contract_identity': {'multiplier': 10}}, 'conflict'),
    ],
)
def test_quote_based_payoff_fails_closed_on_missing_or_conflicting_multiplier(terms, reason):
    diagnostics = OptionPipelineDiagnostics()
    row = {
        **_option_row(100.0, bid=3.8, ask=4.2, mark=4.0),
        **terms,
    }
    result = diagnostics.build_quote_based_payoffs(
        {'calls': [row], 'puts': []},
        current_price=100.0,
        module22_results={'long_call': {'top_recommendations': [{'strike': 100.0}]}},
    )['strategies']['long_call']

    assert result['status'] == 'unavailable'
    assert f'is {reason}' in result['reason']


def test_normalize_chain_preserves_source_and_does_not_count_yahoo_iv_as_ibkr_model():
    diagnostics = OptionPipelineDiagnostics()
    chain = {
        'data_source': 'yfinance',
        'calls': [{
            'strike': 100.0, 'bid': 3.8, 'ask': 4.2, 'markPrice': 4.0,
            'impliedVolatility': 0.32, 'delta': 0.5, 'gamma': 0.05,
            'theta': -0.08, 'vega': 0.16,
        }],
        'puts': [],
    }
    normalized = diagnostics.normalize_option_chain(chain)
    row = normalized['calls'][0]
    assert normalized['data_source'] == 'yfinance'
    assert row['data_source'] == 'yfinance'
    assert row['iv_source'] == 'yahoo'
    audit = diagnostics.assess_chain_completeness(chain, current_price=100.0)
    assert audit['ibkr_market_data']['model_iv_count'] == 0
    assert audit['ibkr_market_data']['model_greeks_count'] == 0


def test_estimated_quotes_are_not_counted_as_executable_atm_quotes():
    diagnostics = OptionPipelineDiagnostics()
    chain = {
        'calls': [{
            'strike': 100.0, 'bid': 3.8, 'ask': 4.2, 'markPrice': 4.0,
            'bid_ask_estimated': True, 'bid_ask_source': 'estimated_from_last',
        }],
        'puts': [],
    }
    audit = diagnostics.assess_chain_completeness(chain, current_price=100.0)
    assert audit['overall']['atm_executable_count'] == 0
    assert audit['ibkr_market_data']['estimated_quote_count'] == 1
    assert 'estimated_bid_ask' in diagnostics.normalize_option_chain(chain)['calls'][0]['quote_quality_warnings']


def test_one_sided_crossed_or_mark_only_quotes_are_not_executable_atm_quotes():
    diagnostics = OptionPipelineDiagnostics()
    observed_at = datetime.now(timezone.utc).isoformat()
    chain = {
        'market_data_type': 1,
        'calls': [
            {'strike': 99.0, 'bid': 1.0, 'ask': 0.0, 'markPrice': 1.0,
             'quote_observed_at': observed_at},
            {'strike': 100.0, 'bid': 2.1, 'ask': 2.0, 'markPrice': 2.05,
             'quote_observed_at': observed_at},
        ],
        'puts': [
            {'strike': 101.0, 'bid': 0.0, 'ask': 1.5, 'markPrice': 1.5,
             'quote_observed_at': observed_at},
            {'strike': 102.0, 'bid': 0.0, 'ask': 0.0, 'markPrice': 1.8,
             'quote_observed_at': observed_at},
        ],
    }

    audit = diagnostics.assess_chain_completeness(
        option_chain=chain,
        current_price=100.0,
        nearby_count=4,
    )

    assert audit['overall']['atm_executable_count'] == 0
    assert all(
        item['is_executable'] is False
        for side in ('calls', 'puts')
        for item in audit[side]['atm_nearby_contracts']
    )


def test_stale_two_sided_quotes_are_not_counted_as_executable_atm_quotes():
    diagnostics = OptionPipelineDiagnostics()
    stale_timestamp = '2000-01-01T00:00:00+00:00'
    chain = _well_quoted_chain()
    for side in ('calls', 'puts'):
        for row in chain[side]:
            row['source_timestamp'] = stale_timestamp

    audit = diagnostics.assess_chain_completeness(
        option_chain=chain,
        current_price=100.0,
        nearby_count=3,
    )

    assert audit['overall']['atm_executable_count'] == 0
    assert all(
        item['is_executable'] is False
        for side in ('calls', 'puts')
        for item in audit[side]['atm_nearby_contracts']
    )


def test_chain_completeness_downgrades_to_quote_only_when_only_mark_prices_exist():
    diagnostics = OptionPipelineDiagnostics()
    option_chain = {
        'calls': [
            _option_row(95.0, bid=0.0, ask=0.0, mark=7.0, open_interest=320, volume=0),
            _option_row(100.0, bid=0.0, ask=0.0, mark=4.0, open_interest=480, volume=0),
            _option_row(105.0, bid=0.0, ask=0.0, mark=2.0, open_interest=290, volume=0),
        ],
        'puts': [
            _option_row(95.0, bid=0.0, ask=0.0, mark=1.9, open_interest=305, volume=0),
            _option_row(100.0, bid=0.0, ask=0.0, mark=3.8, open_interest=510, volume=0),
            _option_row(105.0, bid=0.0, ask=0.0, mark=6.6, open_interest=330, volume=0),
        ],
    }

    audit = diagnostics.assess_chain_completeness(
        option_chain=option_chain,
        current_price=100.0,
        session_type='overnight',
        nearby_count=3,
    )

    assert audit['status'] == 'diagnostic_only'
    assert audit['execution_mode'] == 'quote_only'
    assert audit['overall']['quote_only_diagnostic_ready'] is True
    assert audit['overall']['ranking_ready'] is False
    assert audit['overall']['avg_market_price_coverage_pct'] == 100.0
    assert audit['overall']['avg_bid_ask_coverage_pct'] == 0.0


def test_chain_completeness_reports_low_ibkr_model_coverage_separately():
    diagnostics = OptionPipelineDiagnostics()
    option_chain = _well_quoted_chain()
    option_chain['option_chain_quality'] = {
        'source': 'ibkr_snapshot',
        'market_data_type': 1,
        'model_greeks_count': 0,
        'model_iv_count': 0,
        'wait_seconds': 12.0,
    }

    audit = diagnostics.assess_chain_completeness(
        option_chain=option_chain,
        current_price=100.0,
        session_type='primary',
        nearby_count=3,
    )

    ibkr_context = audit['ibkr_market_data']
    assert ibkr_context['model_greeks_rate_pct'] == 0.0
    assert ibkr_context['model_iv_rate_pct'] == 0.0
    assert 'IBKR model Greeks coverage is only 0.0%' in audit['reasons']
    assert 'IBKR model IV coverage is only 0.0%' in audit['reasons']


def test_quote_based_payoff_prices_single_legs_and_verticals_from_current_chain():
    diagnostics = OptionPipelineDiagnostics()
    option_chain = _well_quoted_chain()
    module22_results = {
        'long_call': {'top_recommendations': [{'strike': 100.0}]},
        'long_put': {'top_recommendations': [{'strike': 100.0}]},
        'short_put': {'top_recommendations': [{'strike': 100.0}]},
        'short_call': {'top_recommendations': [{'strike': 100.0}]},
    }
    vertical_results = {
        'bull_put': [
            SimpleNamespace(
                legs=[
                    SimpleNamespace(action='sell', strike=100.0, premium=2.4),
                    SimpleNamespace(action='buy', strike=95.0, premium=1.0),
                ],
                net_premium=140.0,
                max_profit=140.0,
                max_loss=360.0,
                breakevens=[98.6],
            )
        ],
        'bear_call': [
            SimpleNamespace(
                legs=[
                    SimpleNamespace(action='sell', strike=100.0, premium=2.5),
                    SimpleNamespace(action='buy', strike=105.0, premium=1.1),
                ],
                net_premium=140.0,
                max_profit=140.0,
                max_loss=360.0,
                breakevens=[101.4],
            )
        ],
    }

    payoff = diagnostics.build_quote_based_payoffs(
        option_chain=option_chain,
        current_price=100.0,
        module22_results=module22_results,
        vertical_results=vertical_results,
    )

    long_call = payoff['strategies']['long_call']
    bull_put = payoff['strategies']['bull_put_spread']
    bear_call = payoff['strategies']['bear_call_spread']

    assert long_call['status'] == 'priced'
    assert long_call['strike'] == 100.0
    assert long_call['quote_source'] == 'ask'
    assert long_call['premium_per_contract'] == 420.0
    assert long_call['breakeven'] == 104.2

    assert bull_put['status'] == 'priced'
    assert bull_put['selection_source'] == 'matched_module22_short_strike'
    assert bull_put['max_profit'] == 140.0
    assert bull_put['max_loss'] == 360.0
    assert bull_put['breakeven'] == 98.6

    assert bear_call['status'] == 'priced'
    assert bear_call['credit_or_debit'] == 'credit'
    assert bear_call['breakeven'] == 101.4


def test_quote_based_payoff_enriches_timing_from_final_trend_and_orb_context():
    diagnostics = OptionPipelineDiagnostics()
    payoff = diagnostics.build_quote_based_payoffs(
        option_chain=_well_quoted_chain(),
        current_price=100.0,
        module22_results={'long_call': {'top_recommendations': [{'strike': 100.0}]}},
        timing_context={
            'iv_percentile': 85.0,
            'implied_vol_pct': 45.0,
            'realized_vol_pct': 25.0,
            'days_to_expiration': 30,
            'trend_confirmation': {'bullish': True, 'bearish': False},
            'entry_trigger': {'bullish': 102.0, 'bearish': 98.0},
            'stop_loss': 97.0,
            'target_price': 108.0,
        },
    )
    timing = payoff['strategies']['long_call']['entry_exit_timing']
    assert timing['trend_confirmation'] is True
    assert timing['entry_trigger']['status'] == 'waiting'
    assert timing['exit_rules']['stop_loss'] == 97.0
    assert timing['exit_rules']['target_price'] == 108.0
    assert 'iv_rich_vs_realized' in timing['reasons']


def test_quote_based_payoff_blocks_missing_provider_evidence_for_review():
    diagnostics = OptionPipelineDiagnostics()
    option = {
        **_option_row(100.0, bid=3.8, ask=4.2, mark=4.0),
        'market_data_type': 1,
        'quote_quality_status': 'degraded',
        'quote_quality_warnings': [
            'exchange_provenance_missing',
            'open_interest_not_fresh',
            'quote_condition_unverified',
        ],
        'open_interest_as_of': '2020-01-01T16:00:00-05:00',
        'open_interest_as_of_source': 'saved_local_oi_history',
    }
    result = diagnostics.build_quote_based_payoffs(
        {'calls': [option], 'puts': []},
        current_price=100.0,
        module22_results={'long_call': {'top_recommendations': [{'strike': 100.0}]}},
    )
    payoff = result['strategies']['long_call']
    assert payoff['execution_blocked'] is True
    assert set(payoff['execution_block_reasons']) == {
        'exchange_provenance_missing',
        'quote_condition_unverified',
    }
    assert 'open_interest_not_fresh' in payoff['quote_quality_warnings']
    assert 'exchange_provenance_missing' in payoff['quote_quality_warnings']

    option.update({
        'exchange': 'CBOE',
        'quote_condition': 'firm',
        'quote_condition_available': True,
    })
    option.pop('open_interest_as_of')
    option.pop('open_interest_as_of_source')
    resolved_result = diagnostics.build_quote_based_payoffs(
        {'calls': [option], 'puts': []},
        current_price=100.0,
        module22_results={'long_call': {'top_recommendations': [{'strike': 100.0}]}},
    )
    resolved = resolved_result['strategies']['long_call']
    assert resolved['execution_blocked'] is False
    assert not {
        'exchange_provenance_missing',
        'open_interest_not_fresh',
        'quote_condition_unverified',
    } & set(resolved['execution_block_reasons'])


def test_ranking_stability_flags_liquidity_dominance_and_tight_rankings():
    diagnostics = OptionPipelineDiagnostics()
    module22_results = {
        'long_call': {
            'top_recommendations': [
                {
                    'strike': 100.0,
                    'composite_score': 82.0,
                    'liquidity_score': 90.0,
                    'greeks_score': 60.0,
                    'iv_score': 52.0,
                    'risk_reward_score': 54.0,
                },
                {'strike': 105.0, 'composite_score': 80.5},
            ]
        },
        'long_put': {
            'top_recommendations': [
                {
                    'strike': 100.0,
                    'composite_score': 79.0,
                    'liquidity_score': 88.0,
                    'greeks_score': 63.0,
                    'iv_score': 55.0,
                    'risk_reward_score': 57.0,
                },
                {'strike': 95.0, 'composite_score': 77.5},
            ]
        },
    }

    ranking = diagnostics.build_ranking_stability(module22_results)

    assert ranking['status'] == 'success'
    assert ranking['dominant_factor_counts']['liquidity'] == 2
    assert 'liquidity_overweights_multiple_strategies' in ranking['overall_flags']
    assert 'multiple_rankings_are_tight' in ranking['overall_flags']
    assert 'liquidity_dominant' in ranking['strategies']['long_call']['flags']
    assert ranking['strategies']['long_call']['score_gap_to_second'] == 1.5


def test_report_summary_prefers_quote_based_payoff_for_risk_analysis(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    generator._get_direction_judgment = lambda calculation_results: (
        'Bullish',
        'High',
        'trend and momentum align',
    )
    generator._get_iv_environment = lambda calculation_results: (
        'LOW',
        'volatility is supportive for debit structures',
    )
    generator._get_recommended_strategy = lambda direction, confidence, iv_env, calculation_results: (
        'Long Call',
        'directional setup remains valid',
    )
    generator._get_recommended_strike = lambda strategy, calculation_results: {
        'strike': 100.0,
        'score': 87.0,
        'reason': 'best live contract',
    }
    generator.consistency_checker.check_consistency = lambda calculation_results: SimpleNamespace(
        conflicts=[],
        consolidated_direction='Bullish',
        confidence='High',
        adopted_modules=[],
        adoption_reason='ok',
    )

    summary = generator._build_report_summary(
        raw_data={
            'current_price': 100.0,
            'implied_volatility': 25.0,
            'days_to_expiration': 30,
        },
        calculation_results={
            'quote_based_payoff': {
                'strategies': {
                    'long_call': {
                        'status': 'priced',
                        'quote_source': 'ask',
                        'selection_source': 'module22_best_strike',
                        'credit_or_debit': 'debit',
                        'premium_per_contract': 420.0,
                        'max_profit': 'Unlimited',
                        'max_loss': 420.0,
                        'breakeven': 104.2,
                    }
                }
            },
            'module22_optimal_strike': {
                'execution_mode': 'live_ready',
                'long_call': {
                    'top_recommendations': [
                        {'strike': 100.0, 'safety_probability': 0.58}
                    ]
                },
            },
        },
    )

    assert summary['risk_analysis'] is None
    diagnostic = summary['diagnostic_risk_analysis']
    assert diagnostic['source'] == 'quote_based_current_chain'
    assert diagnostic['quote_source'] == 'ask'
    assert diagnostic['entry_cost'] == '$420.00'
    assert diagnostic['max_loss'] == '$420.00'
    assert diagnostic['probability'] == '58.0% delta-proxy screen (not a win rate)'


def test_main_helpers_attach_quote_based_payoff_and_build_surface_payload():
    system = OptionsAnalysisSystem.__new__(OptionsAnalysisSystem)

    recommendations = [
        {
            'strategy_name': 'Bull Put Spread',
            'reasoning': ['base recommendation'],
        }
    ]
    enriched = system._attach_quote_based_payoff_to_recommendations(
        recommendations,
        {
            'strategies': {
                'bull_put_spread': {
                    'status': 'priced',
                    'quote_source': 'module32_vertical',
                    'selection_source': 'matched_module22_short_strike',
                    'max_profit': 140.0,
                    'max_loss': 360.0,
                    'breakeven': 98.6,
                }
            }
        },
    )

    assert enriched[0]['risk_model'] == 'quote_based_live_contracts'
    assert enriched[0]['pricing_requirements'] == 'satisfied_from_current_option_chain'
    assert enriched[0]['risk_reward_ratio'] == pytest.approx(140.0 / 360.0, rel=1e-4)
    assert any('Quote-based payoff verified' in item for item in enriched[0]['reasoning'])

    payload = system._build_surface_report_payload(
        ticker='AAPL',
        analysis_data={
            'current_price': 100.0,
            'expiration_date': '2026-06-18',
            'trading_days_to_expiration': 48,
            'calendar_days_to_expiration': 66,
            'day_count_basis': 'trading',
            'implied_volatility': 25.0,
            'risk_free_rate': 4.3,
        },
        option_chain_converted=_well_quoted_chain(),
    )

    audit = StrikeSurfaceAnalyzer().analyze_report(payload, nearby_strikes=1, top_oi=1)

    assert audit['ticker'] == 'AAPL'
    assert audit['expiration_date'] == '2026-06-18'
    assert audit['sides']['call']['total_rows'] == 3
    assert audit['sides']['put']['total_rows'] == 3


def test_position_contract_live_refresh_detection_and_merge():
    incomplete_chain_row = {
        'strike': 40.0,
        'option_type': 'call',
        'bid': None,
        'ask': None,
        'delta': None,
        'implied_volatility_percent': None,
        'openInterest': 6611,
    }
    live_row = {
        'strike': 40.0,
        'option_type': 'C',
        'bid': 0.60,
        'ask': 0.65,
        'lastPrice': 0.64,
        'markPrice': 0.65,
        'delta': 0.1917,
        'gamma': 0.03955,
        'theta': -0.03259,
        'vega': 0.02821,
        'implied_volatility_percent': 73.18,
        'market_data_type': 1,
        'position_quote_source': 'ibkr_exact_contract',
    }

    assert OptionsAnalysisSystem._position_contract_needs_live_refresh(incomplete_chain_row) is True

    merged = OptionsAnalysisSystem._merge_position_contract_refresh(incomplete_chain_row, live_row)

    assert merged['bid'] == pytest.approx(0.60)
    assert merged['ask'] == pytest.approx(0.65)
    assert merged['delta'] == pytest.approx(0.1917)
    assert merged['openInterest'] == 6611
    assert merged['position_quote_source'] == 'ibkr_exact_contract'
    assert OptionsAnalysisSystem._position_contract_needs_live_refresh(merged) is False


def test_main_builds_canonical_contract_context_from_module22_best_strike():
    system = OptionsAnalysisSystem.__new__(OptionsAnalysisSystem)
    system.analysis_results = {
        'module22_optimal_strike': {
            'long_call': {
                'top_recommendations': [
                    {
                        'strike': 45.0,
                        'delta': 0.5688,
                        'theta': -0.0289,
                        'gamma': 0.0808,
                        'vega': 0.0626,
                        'iv': 30.5,
                        'composite_score': 56.37,
                        'reason': 'best-ranked contract',
                    }
                ]
            }
        }
    }

    context = system._build_canonical_contract_context(
        {
            'calls': [
                {
                    'strike': 45.0,
                    'bid': 2.16,
                    'ask': 2.47,
                    'bid_size': 10,
                    'ask_size': 10,
                    'market_data_type': 1,
                    'quote_observed_at': datetime.now(timezone.utc).isoformat(),
                    'lastPrice': 2.23,
                    'openInterest': 13287,
                    'volume': 9,
                },
                {
                    'strike': 46.0,
                    'bid': 1.55,
                    'ask': 1.81,
                    'lastPrice': 1.68,
                    'openInterest': 0,
                    'volume': 0,
                },
            ],
            'puts': [],
        }
    )

    long_call = context['long_call']
    assert long_call['strike'] == 45.0
    assert long_call['premium_per_share'] == 2.47
    assert long_call['premium_basis'] == 'ask'
    assert long_call['open_interest'] == 13287
    assert long_call['volume'] == 9
    assert long_call['contract']['delta'] == pytest.approx(0.5688, rel=1e-4)
    assert long_call['contract']['impliedVolatility'] == pytest.approx(30.5, rel=1e-4)


def test_comparator_canonical_context_overrides_only_its_own_strategy():
    system = OptionsAnalysisSystem.__new__(OptionsAnalysisSystem)
    system.analysis_results = {
        'comparator_canonical_context': {
            'long_call': {
                'strategy_key': 'long_call',
                'selection_source': 'comparator_best_risk_adjusted',
                'strike': 46.0,
                'expiration': '2026-12-18',
                'premium_per_share': 1.25,
                'premium_basis': 'ask',
                'contract': {
                    'strike': 46.0,
                    'bid': 1.15,
                    'ask': 1.25,
                    'bid_size': 10,
                    'ask_size': 10,
                    'market_data_type': 1,
                    'quote_observed_at': datetime.now(timezone.utc).isoformat(),
                },
            }
        },
        'module22_optimal_strike': {
            'long_call': {'top_recommendations': [{'strike': 45.0}]},
            'long_put': {'top_recommendations': [{'strike': 44.0}]},
            'short_call': {'top_recommendations': [{'strike': 48.0}]},
            'short_put': {'top_recommendations': [{'strike': 42.0}]},
        },
    }

    context = system._build_canonical_contract_context({
        'calls': [
            {'strike': 45.0, 'bid': 1.8, 'ask': 2.0, 'bid_size': 10, 'ask_size': 10,
             'market_data_type': 1, 'quote_observed_at': datetime.now(timezone.utc).isoformat()},
            {'strike': 48.0, 'bid': 0.8, 'ask': 1.0, 'bid_size': 10, 'ask_size': 10,
             'market_data_type': 1, 'quote_observed_at': datetime.now(timezone.utc).isoformat()},
        ],
        'puts': [
            {'strike': 44.0, 'bid': 1.7, 'ask': 1.9, 'bid_size': 10, 'ask_size': 10,
             'market_data_type': 1, 'quote_observed_at': datetime.now(timezone.utc).isoformat()},
            {'strike': 42.0, 'bid': 0.7, 'ask': 0.9, 'bid_size': 10, 'ask_size': 10,
             'market_data_type': 1, 'quote_observed_at': datetime.now(timezone.utc).isoformat()},
        ],
    })

    assert context['long_call']['selection_source'] == 'comparator_best_risk_adjusted'
    assert context['long_call']['strike'] == 46.0
    assert context['long_put']['selection_source'] == 'module22_best_strike'
    assert context['long_put']['strike'] == 44.0
    assert context['short_call']['strike'] == 48.0
    assert context['short_put']['strike'] == 42.0


def test_canonical_context_preserves_provider_greeks_when_module22_values_are_ranked_units():
    system = OptionsAnalysisSystem.__new__(OptionsAnalysisSystem)
    system.analysis_results = {
        'module22_optimal_strike': {
            'long_call': {
                'top_recommendations': [
                    {'strike': 45.0, 'delta': 0.55, 'theta': -37.8, 'vega': 42.0, 'iv': 31.0}
                ]
            }
        }
    }
    context = system._build_canonical_contract_context({
        'calls': [{
            'strike': 45.0, 'bid': 2.16, 'ask': 2.47, 'bid_size': 10, 'ask_size': 10,
            'market_data_type': 1, 'quote_observed_at': datetime.now(timezone.utc).isoformat(),
            'delta': 0.548, 'theta': -0.15, 'vega': 0.42,
            'impliedVolatility': 30.8,
        }],
        'puts': [],
    })
    contract = context['long_call']['contract']
    assert contract['theta'] == pytest.approx(-0.15)
    assert contract['vega'] == pytest.approx(0.42)
    assert contract['impliedVolatility'] == pytest.approx(30.8)
    assert contract['module22_theta'] == pytest.approx(-37.8)
    assert contract['module22_iv'] == pytest.approx(31.0)


def test_main_syncs_canonical_dependents_from_latest_module22_results():
    system = OptionsAnalysisSystem.__new__(OptionsAnalysisSystem)
    system.analysis_results = {
        'module22_optimal_strike': {
            'long_call': {
                'top_recommendations': [
                    {
                        'strike': 47.0,
                        'delta': 0.4899,
                        'theta': -0.0199,
                        'gamma': 0.0738,
                        'vega': 0.0644,
                        'iv': 24.34,
                        'composite_score': 48.35,
                        'reason': 'best-ranked frozen-session contract',
                    }
                ]
            }
        }
    }

    system._sync_canonical_context_dependents(
        option_chain={
            'calls': [
                {
                    'strike': 47.0,
                    'expiration': '2026-06-18',
                    'bid': 1.95,
                    'ask': 2.05,
                    'bid_size': 10,
                    'ask_size': 10,
                    'market_data_type': 1,
                    'quote_observed_at': datetime.now(timezone.utc).isoformat(),
                    'lastPrice': 0.0,
                    'markPrice': 0.0,
                    'openInterest': 0,
                    'volume': 0,
                }
            ],
            'puts': [],
        },
        analysis_data={
            'expiration_date': '2026-06-18',
            'implied_volatility': 24.34,
            'atr': 1.06,
            'vix': 18.18,
        },
        current_price=46.78,
        analysis_date_str='2026-04-17',
        default_num_contracts=1,
    )

    long_call_context = system.analysis_results['canonical_option_context']['long_call']
    assert long_call_context['selection_source'] == 'module22_best_strike'
    assert long_call_context['strike'] == 47.0
    assert long_call_context['expiration'] == '2026-06-18'
    assert long_call_context['contract']['expiration'] == '2026-06-18'
    assert long_call_context['premium_per_share'] == pytest.approx(2.05, rel=1e-6)
    assert long_call_context['premium_basis'] == 'ask'

    module7_context = system.analysis_results['module7_long_call']['contract_context']
    assert module7_context['strike'] == 47.0
    assert module7_context['premium_basis'] == 'ask'

    module14_context = system.analysis_results['module14_monitoring_posts']['contract_context']
    assert module14_context['selection_source'] == 'module22_best_strike'
    assert module14_context['strike'] == 47.0
    assert module14_context['premium_basis'] == 'ask'
    assert module14_context['bid'] == pytest.approx(1.95, rel=1e-6)
    assert module14_context['ask'] == pytest.approx(2.05, rel=1e-6)


def test_module27_expiry_entry_reuses_canonical_quote_for_same_contract():
    system = OptionsAnalysisSystem.__new__(OptionsAnalysisSystem)

    entry = system._build_strategy_expiration_entry(
        expiration_payload={
            'expiration': '2026-12-18',
            'days': 36,
            'trading_days': 36,
            'calendar_days': 50,
            'calls': [{
                'strike': 355.0,
                'bid': 10.95,
                'ask': 11.15,
                'bid_size': 10,
                'ask_size': 10,
                'market_data_type': 1,
                'quote_observed_at': datetime.now(timezone.utc).isoformat(),
                'lastPrice': 11.10,
            }],
            'puts': [],
        },
        strategy_key='long_call',
        preferred_strike=355.0,
        current_price=349.60,
        canonical_contract={
            'strike': 355.0,
            'expiration': '2026-12-18',
            'bid': 11.0,
            'ask': 11.20,
            'bid_size': 10,
            'ask_size': 10,
            'market_data_type': 1,
            'quote_observed_at': datetime.now(timezone.utc).isoformat(),
            'lastPrice': 11.15,
        },
        canonical_entry_price=11.20,
        canonical_entry_basis='ask',
    )

    contract = entry['atm_call']
    assert contract['ask'] == pytest.approx(11.20)
    assert contract['entry_price'] == pytest.approx(11.20)
    assert contract['entry_price_basis'] == 'ask'


def test_merge_option_contract_metrics_skips_strike_mismatches():
    payload = {'strike': 45.0}

    merged = OptionsAnalysisSystem._merge_option_contract_metrics(
        payload,
        greeks_payload={'strike_price': 46.0, 'delta': 0.41},
        iv_payload={'strike_price': 46.0, 'implied_volatility': 0.32},
    )

    assert 'delta' not in merged
    assert 'impliedVolatility' not in merged
    assert any('Skipped Greeks merge' in note for note in merged['metric_alignment_notes'])
    assert any('Skipped IV merge' in note for note in merged['metric_alignment_notes'])
