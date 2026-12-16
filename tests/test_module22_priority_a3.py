import pytest
from datetime import datetime, timezone

from calculation_layer.module22_optimal_strike import OptimalStrikeCalculator, StrikeAnalysis
from calculation_layer.module39_position_tracker import PositionTracker
from calculation_layer.pipeline_option_diagnostics import OptionPipelineDiagnostics
from output_layer.report_generator import ReportGenerator


def _with_quote_evidence(row):
    return {
        **row,
        'bid_size': row.get('bid_size', 10),
        'ask_size': row.get('ask_size', 10),
        'market_data_type': row.get('market_data_type', 1),
        'outside_rth': row.get('outside_rth', False),
        'quote_observed_at': row.get('quote_observed_at') or datetime.now(timezone.utc).isoformat(),
        'data_source': row.get('data_source') or 'ibkr_snapshot',
    }


def _with_executable_evidence_chain(chain):
    return {
        **chain,
        'calls': [_with_quote_evidence(row) for row in chain.get('calls', [])],
        'puts': [_with_quote_evidence(row) for row in chain.get('puts', [])],
    }


def _build_priority_a3_option_chain():
    calls = [
        {
            'strike': 90.0,
            'bid': 10.8,
            'ask': 11.2,
            'lastPrice': 11.0,
            'markPrice': 11.0,
            'volume': 620,
            'openInterest': 1800,
            'impliedVolatility': 0.29,
            'delta': 0.72,
            'gamma': 0.03,
            'theta': -0.08,
            'vega': 0.14,
            'greeks_source': 'ibkr_snapshot',
        },
        {
            'strike': 100.0,
            'bid': 4.0,
            'ask': 4.4,
            'lastPrice': 4.2,
            'markPrice': 4.2,
            'volume': 900,
            'openInterest': 2500,
            'impliedVolatility': 0.25,
            'delta': 0.52,
            'gamma': 0.06,
            'theta': -0.11,
            'vega': 0.19,
            'greeks_source': 'ibkr_snapshot',
        },
        {
            'strike': 110.0,
            'bid': 1.4,
            'ask': 1.6,
            'lastPrice': 1.5,
            'markPrice': 1.5,
            'volume': 760,
            'openInterest': 2100,
            'impliedVolatility': 0.22,
            'delta': 0.32,
            'gamma': 0.05,
            'theta': -0.07,
            'vega': 0.16,
            'greeks_source': 'ibkr_snapshot',
        },
        {
            'strike': 120.0,
            'bid': 0.3,
            'ask': 0.5,
            'lastPrice': 0.4,
            'markPrice': 0.4,
            'volume': 710,
            'openInterest': 1900,
            'impliedVolatility': 0.18,
            'delta': 0.12,
            'gamma': 0.02,
            'theta': -0.03,
            'vega': 0.09,
            'greeks_source': 'ibkr_snapshot',
        },
    ]
    puts = [
        {
            'strike': 90.0,
            'bid': 0.7,
            'ask': 0.9,
            'lastPrice': 0.8,
            'markPrice': 0.8,
            'volume': 550,
            'openInterest': 1700,
            'impliedVolatility': 0.30,
            'delta': -0.18,
            'gamma': 0.03,
            'theta': -0.04,
            'vega': 0.12,
            'greeks_source': 'ibkr_snapshot',
        },
        {
            'strike': 100.0,
            'bid': 3.8,
            'ask': 4.2,
            'lastPrice': 4.0,
            'markPrice': 4.0,
            'volume': 640,
            'openInterest': 2200,
            'impliedVolatility': 0.25,
            'delta': -0.48,
            'gamma': 0.06,
            'theta': -0.10,
            'vega': 0.18,
            'greeks_source': 'ibkr_snapshot',
        },
        {
            'strike': 110.0,
            'bid': 10.9,
            'ask': 11.3,
            'lastPrice': 11.1,
            'markPrice': 11.1,
            'volume': 510,
            'openInterest': 1850,
            'impliedVolatility': 0.24,
            'delta': -0.69,
            'gamma': 0.04,
            'theta': -0.08,
            'vega': 0.15,
            'greeks_source': 'ibkr_snapshot',
        },
        {
            'strike': 120.0,
            'bid': 20.4,
            'ask': 20.8,
            'lastPrice': 20.6,
            'markPrice': 20.6,
            'volume': 480,
            'openInterest': 1600,
            'impliedVolatility': 0.26,
            'delta': -0.84,
            'gamma': 0.03,
            'theta': -0.06,
            'vega': 0.11,
            'greeks_source': 'ibkr_snapshot',
        },
    ]
    return {
        'calls': [_with_quote_evidence(row) for row in calls],
        'puts': [_with_quote_evidence(row) for row in puts],
    }


def test_delta_proxy_and_short_call_unbounded_risk_are_strategy_specific():
    import json
    import math

    calc = OptimalStrikeCalculator()
    call = StrikeAnalysis(strike=110.0, option_type='call', delta=0.30, bid=1.0)
    put = StrikeAnalysis(strike=90.0, option_type='put', delta=-0.30, bid=1.0)

    assert calc._delta_probability_proxy(call, 'long_call') == pytest.approx(0.30)
    assert calc._delta_probability_proxy(call, 'short_call') == pytest.approx(0.70)
    assert calc._delta_probability_proxy(put, 'long_put') == pytest.approx(0.30)
    assert calc._delta_probability_proxy(put, 'short_put') == pytest.approx(0.70)

    score = calc._calculate_risk_reward_score_v2(
        call, current_price=100.0, strategy_type='short_call', target_price=90.0,
    )
    assert score is None
    assert math.isinf(call.max_loss)
    assert call.expected_return is None
    assert call.theta_adjusted_return is None
    assert call.expected_return_method == 'awaiting_expiry_scenarios'
    serialized = call.to_dict()
    assert serialized['max_loss'] is None
    assert serialized['max_loss_is_unlimited'] is True
    assert serialized['expected_return'] is None
    json.dumps(serialized, allow_nan=False)


def test_module22_priority_a3_outputs_structure_fit_fields():
    calc = OptimalStrikeCalculator()

    result = calc.analyze_strikes(
        ticker='AAPL',
        current_price=100.0,
        option_chain=_build_priority_a3_option_chain(),
        strategy_type='long_call',
        days_to_expiration=30,
        iv_rank=24.0,
        risk_free_rate=0.04,
        dividend_yield=0.0,
        option_style='american',
        underlying_type='equity',
        valuation_date='2026-04-18',
    )

    by_strike = {item['strike']: item for item in result['analyzed_strikes']}
    atm_call = by_strike[100.0]
    deep_otm_call = by_strike[120.0]

    assert atm_call['moneyness_bucket'] == 'atm'
    assert atm_call['delta_band_fit'] == 'ideal_band'
    assert atm_call['expected_move_fit'] == 'near_expected_move_limit'
    assert atm_call['skew_context'] == 'near_atm_fair'
    assert 'moneyness_bucket' in result['top_recommendations'][0]
    assert 'event_risk_penalty' in result['top_recommendations'][0]
    assert deep_otm_call['moneyness_bucket'] == 'deep_otm'
    assert deep_otm_call['delta_band_fit_score'] < atm_call['delta_band_fit_score']
    assert deep_otm_call['expected_move_fit_score'] < atm_call['expected_move_fit_score']
    assert deep_otm_call['skew_context'] == 'favorable_discount_vs_atm'
    assert atm_call['surface_context'] in {'surface_fair', 'surface_rich_mild', 'surface_discount_mild'}
    assert 'surface_fair_iv_percent' in atm_call
    assert 'surface_dislocation_percent_points' in atm_call
    top = result['top_recommendations'][0]
    assert top['probability_definition'].startswith('uncalibrated model probability')
    assert top['touch_probability_definition'].startswith('uncalibrated path estimate')
    assert result['probability_comparison_note'].startswith('Module 22 and option_candidate_comparison')
    assert not any(
        'Win/safety probability fields are delta-based proxies.' in note
        for note in result['ranking_notes']
    )


def test_module22_pop_uses_shared_market_direction_instead_of_strategy_bias():
    result = OptimalStrikeCalculator().analyze_strikes(
        ticker='AAPL',
        current_price=100.0,
        option_chain=_build_priority_a3_option_chain(),
        strategy_type='long_put',
        days_to_expiration=30,
        probability_direction_bias='bullish',
        probability_direction_strength=0.4,
    )

    assert result['probability_direction_bias'] == 'bullish'
    assert result['probability_direction_strength'] == 0.4
    assert result['analyzed_strikes']
    assert all(
        row['probability_direction_bias'] == 'bullish'
        and row['probability_direction_strength'] == 0.4
        and row['expected_value_payload']['direction_bias'] == 'bullish'
        for row in result['analyzed_strikes']
    )


def test_module22_keeps_expiration_with_ranked_strike():
    chain = _build_priority_a3_option_chain()
    for side in ('calls', 'puts'):
        for contract in chain[side]:
            contract['expiration'] = '2026-12-18'

    result = OptimalStrikeCalculator().analyze_strikes(
        ticker='AAPL',
        current_price=100.0,
        option_chain=chain,
        strategy_type='long_call',
        days_to_expiration=30,
    )

    assert result['expiration'] == '2026-12-18'
    assert result['top_recommendations'][0]['expiration'] == '2026-12-18'
    assert result['analyzed_strikes'][0]['expiration'] == '2026-12-18'


def test_support_resistance_band_is_not_used_as_expected_value_forecast(monkeypatch):
    calc = OptimalStrikeCalculator()
    seen_targets = []
    apply_overlay = calc._apply_expected_value_overlay

    def capture_overlay(analysis, **kwargs):
        seen_targets.append(kwargs.get('target_price'))
        return apply_overlay(analysis, **kwargs)

    monkeypatch.setattr(calc, '_apply_expected_value_overlay', capture_overlay)
    calc.analyze_strikes(
        ticker='AAPL',
        current_price=100.0,
        option_chain=_build_priority_a3_option_chain(),
        strategy_type='long_call',
        days_to_expiration=30,
        support_resistance_data={'support_level': 90.0, 'resistance_level': 115.0},
    )

    assert seen_targets
    assert all(target is None for target in seen_targets)


@pytest.mark.parametrize(
    ('raw_iv', 'expected_decimal'),
    [(1.05, 1.05), (72.87, 0.7287), (0.7287, 0.7287)],
)
def test_module22_surface_iv_uses_shared_volatility_units(raw_iv, expected_decimal):
    surface = OptimalStrikeCalculator._build_surface_from_option_chain(
        {
            'calls': [
                {'strike': strike, 'impliedVolatility': raw_iv}
                for strike in (90, 95, 100, 105, 110)
            ],
            'puts': [],
        },
        current_price=100,
        days_to_expiration=30,
    )

    assert surface is not None
    assert surface.get_iv(100, 30, 100) == pytest.approx(expected_decimal)


def test_explicit_horizon_target_is_forwarded_to_expected_value_model(monkeypatch):
    calc = OptimalStrikeCalculator()
    seen_targets = []
    apply_overlay = calc._apply_expected_value_overlay

    def capture_overlay(analysis, **kwargs):
        seen_targets.append(kwargs.get('target_price'))
        return apply_overlay(analysis, **kwargs)

    monkeypatch.setattr(calc, '_apply_expected_value_overlay', capture_overlay)
    calc.analyze_strikes(
        ticker='AAPL',
        current_price=100.0,
        option_chain=_build_priority_a3_option_chain(),
        strategy_type='long_call',
        days_to_expiration=30,
        target_price=104.0,
        support_resistance_data={'support_level': 90.0, 'resistance_level': 115.0},
    )

    assert seen_targets
    assert all(target == 104.0 for target in seen_targets)


def test_module22_preserves_ibkr_missing_liquidity_metadata_in_ranking_output():
    calc = OptimalStrikeCalculator()
    option_chain = _with_executable_evidence_chain({
        'calls': [
            {
                'strike': 100.0,
                'bid': 3.8,
                'ask': 4.2,
                'markPrice': 4.0,
                'volume': None,
                'openInterest': None,
                'impliedVolatility': 25.0,
                'delta': None,
                'gamma': None,
                'theta': None,
                'vega': None,
                'greeks_source': 'ibkr_snapshot',
                'liquidity_missing_fields': ['volume', 'openInterest'],
            }
        ],
        'puts': [],
    })

    result = calc.analyze_strikes(
        ticker='AAPL',
        current_price=100.0,
        option_chain=option_chain,
        strategy_type='long_call',
        days_to_expiration=30,
    )

    assert result['top_recommendations']
    top = result['top_recommendations'][0]
    assert top['volume'] is None
    assert top['open_interest'] is None
    assert top['raw_volume'] is None
    assert top['raw_open_interest'] is None
    assert top['raw_delta'] is None
    assert top['data_missing_fields'] == [
        'volume',
        'openInterest',
        'lastPrice',
        'delta',
        'gamma',
        'theta',
        'vega',
    ]
    assert top['liquidity_score'] == 0.0


def test_module22_priority_a3_event_penalty_reduces_short_call_score():
    calc = OptimalStrikeCalculator()
    option_chain = _build_priority_a3_option_chain()

    base_result = calc.analyze_strikes(
        ticker='AAPL',
        current_price=100.0,
        option_chain=option_chain,
        strategy_type='short_call',
        days_to_expiration=5,
        iv_rank=58.0,
        risk_free_rate=0.04,
        dividend_yield=0.0,
        option_style='american',
        underlying_type='equity',
        valuation_date='2026-04-18',
    )
    event_result = calc.analyze_strikes(
        ticker='AAPL',
        current_price=100.0,
        option_chain=option_chain,
        strategy_type='short_call',
        days_to_expiration=5,
        iv_rank=58.0,
        risk_free_rate=0.04,
        dividend_yield=0.0,
        option_style='american',
        underlying_type='equity',
        valuation_date='2026-04-18',
        earnings_date='2026-04-20',
    )

    base_by_strike = {item['strike']: item for item in base_result['analyzed_strikes']}
    event_by_strike = {item['strike']: item for item in event_result['analyzed_strikes']}

    assert event_by_strike[110.0]['event_risk_penalty'] > 0
    assert event_by_strike[110.0]['composite_score'] < base_by_strike[110.0]['composite_score']


def test_module22_event_vol_crush_penalizes_pre_earnings_long_call_iv_score():
    calc = OptimalStrikeCalculator()
    option_chain = _build_priority_a3_option_chain()

    base_result = calc.analyze_strikes(
        ticker='AAPL',
        current_price=100.0,
        option_chain=option_chain,
        strategy_type='long_call',
        days_to_expiration=5,
        iv_rank=52.0,
        risk_free_rate=0.04,
        dividend_yield=0.0,
        option_style='american',
        underlying_type='equity',
        valuation_date='2026-05-09',
    )
    event_result = calc.analyze_strikes(
        ticker='AAPL',
        current_price=100.0,
        option_chain=option_chain,
        strategy_type='long_call',
        days_to_expiration=5,
        iv_rank=52.0,
        risk_free_rate=0.04,
        dividend_yield=0.0,
        option_style='american',
        underlying_type='equity',
        valuation_date='2026-05-09',
        earnings_date='2026-05-12',
    )

    base_by_strike = {item['strike']: item for item in base_result['analyzed_strikes']}
    event_by_strike = {item['strike']: item for item in event_result['analyzed_strikes']}

    assert event_by_strike[100.0]['event_volatility_context']['passes_through_event'] is True
    assert event_by_strike[100.0]['event_volatility_context']['vol_crush_risk'] == 'high'
    assert event_by_strike[100.0]['iv_score'] < base_by_strike[100.0]['iv_score']


def test_module22_priority_a3_report_formatter_displays_new_structure_fields(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))

    text = generator._format_module22_optimal_strike(
        {
            'execution_mode': 'full_chain',
            'session_type': 'primary',
            'coverage_audit': {'overall': {}},
            'long_call': {
                'strike_range': {'min': 90.0, 'max': 120.0, 'total_selected': 4},
                'total_analyzed': 4,
                'top_recommendations': [
                    {
                        'strike': 100.0,
                        'composite_score': 84.2,
                        'liquidity_score': 88.0,
                        'greeks_score': 83.0,
                        'iv_score': 76.0,
                        'risk_reward_score': 72.0,
                        'delta': 0.52,
                        'gamma': 0.06,
                        'theta': -0.11,
                        'vega': 0.19,
                        'volume': 900,
                        'open_interest': 2500,
                        'bid_ask_spread_pct': 9.5,
                        'moneyness_bucket': 'atm',
                        'delta_band_fit': 'ideal_band',
                        'expected_move_fit': 'within_expected_move',
                        'skew_context': 'near_atm_fair',
                        'surface_context': 'surface_discount_mild',
                        'assignment_penalty': 0.0,
                        'event_risk_penalty': 2.4,
                        'reason': 'Delta band fit 佳、打和價在預期波幅內',
                    }
                ],
            },
            'long_put': {'top_recommendations': []},
            'short_call': {'top_recommendations': []},
            'short_put': {'top_recommendations': []},
        }
    )

    assert '結構適配：價內狀態=平值, Delta 區間=理想區間, 預期波幅=位於預期波幅內, 偏斜=接近平值合理水平, 曲面=曲面略低估' in text
    assert '排序扣分：指派=0.0, 事件=2.4' in text


def test_module22_liquidity_hard_gate_rejects_zero_volume_zero_oi_even_with_mark_price():
    calc = OptimalStrikeCalculator()
    option_chain = _build_priority_a3_option_chain()
    option_chain['calls'].append(
        {
            'strike': 105.0,
            'bid': 0.0,
            'ask': 0.0,
            'lastPrice': 2.2,
            'markPrice': 2.2,
            'volume': 0,
            'openInterest': 0,
            'impliedVolatility': 0.24,
            'delta': 0.44,
            'gamma': 0.05,
            'theta': -0.09,
            'vega': 0.17,
            'greeks_source': 'ibkr_snapshot',
        }
    )

    result = calc.analyze_strikes(
        ticker='AAPL',
        current_price=100.0,
        option_chain=option_chain,
        strategy_type='long_call',
        days_to_expiration=30,
        iv_rank=24.0,
        risk_free_rate=0.04,
        dividend_yield=0.0,
        option_style='american',
        underlying_type='equity',
        valuation_date='2026-04-18',
    )

    assert 105.0 not in {item['strike'] for item in result['analyzed_strikes']}


def test_module22_labels_self_calculated_greeks_without_losing_raw_missing_fields():
    calc = OptimalStrikeCalculator()
    option_chain = _with_executable_evidence_chain({
        'calls': [
            {
                'strike': 101.0,
                'bid': 2.0,
                'ask': 2.2,
                'lastPrice': 2.1,
                'markPrice': 2.1,
                'volume': 500,
                'openInterest': 1200,
                'impliedVolatility': 24.0,
                'delta': None,
                'gamma': None,
                'theta': None,
                'vega': None,
                'greeks_source': 'ibkr_snapshot',
                'greeks_source_raw': 'ibkr_snapshot',
                'raw_greeks_missing_fields': ['delta', 'gamma', 'theta', 'vega'],
            }
        ],
        'puts': [],
    })

    result = calc.analyze_strikes(
        ticker='AAPL',
        current_price=100.0,
        option_chain=option_chain,
        strategy_type='long_call',
        days_to_expiration=30,
        iv_rank=24.0,
        risk_free_rate=0.04,
        dividend_yield=0.0,
        option_style='american',
        underlying_type='equity',
        valuation_date='2026-04-18',
    )

    analyzed = result['analyzed_strikes'][0]
    assert analyzed['raw_greeks_missing_fields'] == ['delta', 'gamma', 'theta', 'vega']
    assert analyzed['greeks_source_raw'] == 'ibkr_snapshot'
    assert analyzed['greeks_source_effective'] == 'self_calculated_black_scholes'
    assert analyzed['greeks_were_calculated'] is True
    assert analyzed['delta'] > 0


def test_module22_keeps_ibkr_greeks_after_pipeline_normalization():
    normalized_chain = OptionPipelineDiagnostics().normalize_option_chain(
        {
            'calls': [
                {
                    'strike': 101.0,
                    'bid': 2.0,
                    'ask': 2.2,
                    'bid_size': 10,
                    'ask_size': 10,
                    'market_data_type': 1,
                    'quote_observed_at': datetime.now(timezone.utc).isoformat(),
                    'lastPrice': 2.1,
                    'markPrice': 2.1,
                    'volume': 500,
                    'openInterest': 1200,
                    'impliedVolatility': 24.0,
                    'delta': 0.48,
                    'gamma': 0.05,
                    'theta': -0.08,
                    'vega': 0.16,
                    'greeks_source': 'ibkr_snapshot',
                    'raw_greeks_missing_fields': [],
                }
            ],
            'puts': [],
        }
    )

    result = OptimalStrikeCalculator().analyze_strikes(
        ticker='AAPL',
        current_price=100.0,
        option_chain=normalized_chain,
        strategy_type='long_call',
        days_to_expiration=30,
        iv_rank=24.0,
        risk_free_rate=0.04,
        dividend_yield=0.0,
        option_style='american',
        underlying_type='equity',
        valuation_date='2026-04-18',
    )

    analyzed = result['analyzed_strikes'][0]
    assert analyzed['raw_delta'] == pytest.approx(0.48)
    assert analyzed['raw_greeks_missing_fields'] == []
    assert analyzed['greeks_source_effective'] == 'ibkr_snapshot'
    assert analyzed['greeks_were_calculated'] is False
    assert 'delta' not in analyzed['data_missing_fields']
    assert 'gamma' not in analyzed['data_missing_fields']
    assert 'theta' not in analyzed['data_missing_fields']
    assert 'vega' not in analyzed['data_missing_fields']


def test_module22_uses_explicit_decimal_iv_without_legacy_unit_guessing():
    chain = _with_executable_evidence_chain({
        'calls': [
            {
                'strike': 101.0,
                'bid': 2.0,
                'ask': 2.2,
                'lastPrice': 2.1,
                'markPrice': 2.1,
                'volume': 500,
                'openInterest': 1200,
                'implied_volatility_decimal': 1.0873204469680786,
                'implied_volatility_percent': 108.73204469680786,
                'impliedVolatility': 108.73204469680786,
                'delta': 0.48,
                'gamma': 0.05,
                'theta': -0.08,
                'vega': 0.16,
                'greeks_source': 'ibkr_snapshot',
            }
        ],
        'puts': [],
    })

    result = OptimalStrikeCalculator().analyze_strikes(
        ticker='MU',
        current_price=100.0,
        option_chain=chain,
        strategy_type='long_call',
        days_to_expiration=30,
        iv_rank=24.0,
        risk_free_rate=0.04,
        dividend_yield=0.0,
        option_style='american',
        underlying_type='equity',
        valuation_date='2026-04-18',
    )

    analyzed = result['analyzed_strikes'][0]
    assert analyzed['iv'] == pytest.approx(108.73, abs=0.01)
    assert analyzed['iv_source'] == 'ibkr'


def test_module22_reports_yahoo_source_for_explicit_yahoo_iv():
    chain = _with_executable_evidence_chain({
        'data_source': 'yfinance',
        'calls': [{
            'strike': 101.0, 'bid': 2.0, 'ask': 2.2, 'lastPrice': 2.1,
            'markPrice': 2.1, 'volume': 500, 'openInterest': 1200,
            'implied_volatility_decimal': 0.30,
            'implied_volatility_percent': 30.0,
            'impliedVolatility': 30.0,
            'iv_source': 'yahoo', 'delta': 0.48, 'gamma': 0.05,
            'theta': -0.08, 'vega': 0.16,
        }],
        'puts': [],
    })
    result = OptimalStrikeCalculator().analyze_strikes(
        ticker='MU', current_price=100.0, option_chain=chain,
        strategy_type='long_call', days_to_expiration=30,
        iv_rank=24.0, risk_free_rate=0.04, option_style='american',
        underlying_type='equity', valuation_date='2026-04-18',
    )
    assert result['analyzed_strikes'][0]['iv_source'] == 'yahoo'


def test_module22_liquidity_hard_gate_rejects_excessive_spread_quotes():
    calc = OptimalStrikeCalculator()
    option_chain = _build_priority_a3_option_chain()
    option_chain['calls'].append(
        {
            'strike': 106.0,
            'bid': 1.0,
            'ask': 3.0,
            'lastPrice': 2.0,
            'markPrice': 2.0,
            'volume': 250,
            'openInterest': 1400,
            'impliedVolatility': 0.23,
            'delta': 0.41,
            'gamma': 0.05,
            'theta': -0.08,
            'vega': 0.16,
            'greeks_source': 'ibkr_snapshot',
        }
    )

    result = calc.analyze_strikes(
        ticker='AAPL',
        current_price=100.0,
        option_chain=option_chain,
        strategy_type='long_call',
        days_to_expiration=30,
        iv_rank=24.0,
        risk_free_rate=0.04,
        dividend_yield=0.0,
        option_style='american',
        underlying_type='equity',
        valuation_date='2026-04-18',
    )

    assert 106.0 not in {item['strike'] for item in result['analyzed_strikes']}


@pytest.mark.parametrize(
    'quote,reason',
    [
        ({'bid': 0.0, 'ask': 0.0, 'markPrice': 1.0}, 'quote'),
        ({'bid': 1.0, 'ask': 0.0}, 'quote'),
        ({'bid': 0.0, 'ask': 1.1}, 'quote'),
        ({'bid': 1.2, 'ask': 1.1, 'bid_size': 10, 'ask_size': 10}, 'quote'),
        ({'bid': 1.0, 'ask': 1.1, 'bid_size': 10, 'ask_size': 0}, 'quote'),
    ],
)
def test_module22_hard_gate_requires_fresh_sized_two_sided_uncrossed_quote(quote, reason):
    option = _with_quote_evidence({
        'strike': 100.0,
        'volume': 100,
        'openInterest': 1000,
        **quote,
    })
    calculator = OptimalStrikeCalculator()

    passed, message = calculator._passes_liquidity_hard_gate(option)

    assert passed is False
    assert reason in message


def test_module22_never_uses_mark_or_last_as_expected_value_entry():
    calculator = OptimalStrikeCalculator()
    row = StrikeAnalysis(strike=105, option_type='call', mark_price=2.0, last_price=2.1, iv=30)
    calculator._apply_expected_value_overlay(
        row,
        current_price=100,
        strategy_type='long_call',
        days_to_expiration=30,
        time_to_expiration_years=30 / 365,
        target_price=110,
        contract_multiplier=100,
    )

    assert row.expected_value_payload == {}
    assert row.probability_of_profit is None
    assert row.expected_loss_per_share is None


def test_module22_report_formatter_displays_expected_value_overlay_and_vol_forecast(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))

    text = generator._format_module22_optimal_strike(
        {
            'execution_mode': 'full_chain',
            'session_type': 'primary',
            'coverage_audit': {'overall': {}},
            'volatility_forecast': {
                'forecast_horizon_days': 30,
                'forecast_volatility': 0.24,
                'forecast_volatility_percent': 24.0,
                'confidence': 'Medium',
                'model_name': 'volatility_forecast_ensemble',
                'components': {
                    'curve_regime': 'upward_sloping',
                    'variance_ratio': 1.12,
                    'surface_anchor': 0.23,
                    'surface_gap': 0.01,
                },
            },
            'long_call': {
                'top_recommendations': [
                    {
                        'strike': 100.0,
                        'composite_score': 84.2,
                        'expected_value_score': 63.5,
                        'expected_value_per_contract': 132.0,
                        'expected_return_ratio': 0.3143,
                        'probability_of_profit': 0.5821,
                        'expected_value_model': 'ensemble_expected_value',
                        'expected_value_model_version': 'regime_conditioned_v2',
                        'payoff_p05_per_contract': -265.0,
                        'payoff_p95_per_contract': 690.0,
                        'event_volatility_adjustment_per_contract': -12.0,
                        'surface_dislocation_adjustment_per_contract': 18.0,
                        'variance_premium_adjustment_per_contract': 7.0,
                        'expected_value_regime_context': {
                            'volatility_regime': 'balanced_iv',
                            'surface_regime': 'cheap_to_surface',
                            'event_regime': 'moderate',
                        },
                    }
                ],
            },
            'long_put': {'top_recommendations': []},
            'short_call': {'top_recommendations': []},
            'short_put': {'top_recommendations': []},
        }
    )

    assert '波動率預測疊加：' in text
    assert '模組 42 預測波動率：24.00%，預測期 30 日（信心度=中）' in text
    assert '背景：期限曲線=期限曲線上升、隱含波動率／歷史波動率=1.12' in text
    assert '波動率曲面基準：23.00%' in text
    assert '波動率曲面差距：1.00%' in text
    assert '預期值疊加：' in text
    assert '看漲買入：分數=63.5/100、每張預期值=$132.00、回報=31.43%、模型到期獲利機率（未校準）=58.21%、模型=ensemble_expected_value' in text
    assert '市場環境：版本=波動環境條件模型 v2、波動率環境=IV 相對平衡、曲面=相對波動率曲面偏低、事件=中等' in text
    assert '尾部範圍：p05=$-265.00、p95=$690.00' in text
    assert '預期值疊加：事件=$-12.00、曲面=$18.00、方差=$7.00' in text


def test_module22_surface_overlay_rewards_surface_discounted_long_calls():
    calc = OptimalStrikeCalculator()
    option_chain = _build_priority_a3_option_chain()

    option_chain['calls'] = [
        dict(item) for item in option_chain['calls']
    ]
    for item in option_chain['calls']:
        if item['strike'] == 120.0:
            item['impliedVolatility'] = 0.10
        elif item['strike'] == 90.0:
            item['impliedVolatility'] = 0.31

    result = calc.analyze_strikes(
        ticker='AAPL',
        current_price=100.0,
        option_chain=option_chain,
        strategy_type='long_call',
        days_to_expiration=30,
        iv_rank=24.0,
        risk_free_rate=0.04,
        dividend_yield=0.0,
        option_style='american',
        underlying_type='equity',
        valuation_date='2026-04-18',
    )

    by_strike = {item['strike']: item for item in result['analyzed_strikes']}
    discounted = by_strike[120.0]
    atm_call = by_strike[100.0]

    assert discounted['surface_context'] == 'surface_discount_strong'
    assert discounted['surface_dislocation_percent_points'] < 0
    assert discounted['iv_score'] > atm_call['iv_score']


def test_report_generator_formats_module42_volatility_forecast(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))

    text = generator._format_module42_volatility_forecast(
        {
            'status': 'available',
            'forecast_horizon_days': 45,
            'forecast_volatility': 0.2875,
            'forecast_volatility_percent': 28.75,
            'confidence': 'High',
            'model_name': 'volatility_forecast_ensemble',
            'components': {
                'realized_anchor': 0.24,
                'current_iv': 0.31,
                'smile_anchor': 0.29,
                'surface_anchor': 0.27,
                'surface_fit_mode': 'surface',
                'surface_gap': 0.04,
                'variance_ratio': 1.18,
                'curve_regime': 'inverted',
                'expiry_bias': 0.005,
                'event_volatility_context': {
                    'passes_through_event': True,
                    'event_type': 'earnings',
                    'days_to_event': 3,
                    'vol_crush_risk': 'high',
                },
                'expiration_context': {
                    'best_expiration': '2026-07-17',
                    'reason': 'front expiry retains higher premium',
                },
            },
        }
    )

    assert '波動率預測' in text
    assert '預測波動率：28.75%' in text
    assert '年化波動率：0.2875' in text
    assert '已實現波動率基準：24.00%' in text
    assert '目前 IV：31.00%' in text
    assert '波動率曲面基準：27.00%' in text
    assert '曲面擬合模式：曲面' in text
    assert '波動率曲面差距：4.00%' in text
    assert '事件波動率：業績公布，距事件 3 日；波動收縮風險=高' in text
    assert '較佳到期日：2026-07-17' in text


def test_report_generator_formats_module39_position_tracker(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))

    text = generator._format_module39_position_tracker(
        {
            'ticker': 'VZ',
            'strike': 40.0,
            'option_type': 'P',
            'days_to_expiry': 18,
            'current_price': 41.25,
            'premium': 1.35,
            'breakeven': 38.65,
            'distance_to_strike_pct': 3.03,
            'greeks': {
                'delta': -0.42,
                'gamma': 0.06,
                'theta': -0.04,
                'theta_pct_of_entry_per_day': 2.96,
            },
            'contract_quote': {
                'bid': 1.20,
                'ask': 1.30,
                'mid': 1.25,
                'mark': 1.24,
                'exit_value': 1.20,
                'spread_pct': 8.0,
                'volume': 120,
                'open_interest': 1800,
                'iv_percent': 55.5,
                'market_data_type': 1,
                'greeks_source_effective': 'ibkr_snapshot',
            },
            'pnl': {
                'unrealized_pnl_per_share': -0.15,
                'unrealized_pnl_pct': -11.11,
                'unrealized_pnl_per_contract': -15.0,
            },
            'expected_move_context': {
                'primary_range': '68%',
                'ranges': {
                    '68%': {'lower': 38.0, 'upper': 44.5, 'move': 3.25},
                    '80%': {'lower': 37.09, 'upper': 45.41},
                    '90%': {'lower': 35.9, 'upper': 46.6},
                },
                'strike_move_ratio': 0.38,
                'breakeven_move_ratio': 0.80,
                'inside_68_range': True,
            },
            'dark_pool_ratio': 47.5,
            'recommendation': 'Hold',
            'reasoning': ['trend remains intact', 'theta decay is manageable'],
        }
    )

    assert '持倉建議：持有' in text
    assert '合約：P $40.00' in text
    assert '到期損益平衡股價：$38.65' in text
    assert '持倉報價：' in text
    assert '持倉損益：' in text
    assert '預期波幅：' in text
    assert '68% 區間：$38.00 - $44.50' in text
    assert '行使價位於 68% 區間內：是' in text
    assert '暗池比例：47.50%' in text
    assert '分析理由：' in text


def test_position_tracker_uses_live_contract_expected_move_for_nasa_like_long_call():
    tracker = PositionTracker()

    result = tracker.evaluate_position(
        ticker='NASA',
        current_price=32.36,
        strike=40.0,
        option_type='C',
        days_to_expiry=22,
        premium=1.50,
        greeks={
            'delta': 0.1917,
            'gamma': 0.03955,
            'theta': -0.03259,
            'theta_day_count_basis': '365 calendar days',
            'theta_day_count_basis_verified': True,
            'vega': 0.02821,
        },
        contract_quote={
            'bid': 0.60,
            'ask': 0.65,
            'lastPrice': 0.64,
            'markPrice': 0.65,
            'implied_volatility_percent': 73.18,
            'delta': 0.1917,
            'gamma': 0.03955,
            'theta': -0.03259,
            'vega': 0.02821,
            'volume': 177,
            'openInterest': 6611,
            'market_data_type': 1,
            'greeks_source_effective': 'ibkr_snapshot',
            'multiplier': '100',
        },
        expected_move_context={
            'status': 'available',
            'primary_range': '68%',
            'source': 'position_contract_iv',
            'iv_percent': 73.18,
            'one_sigma_move': 6.06,
            'lower_68': 26.30,
            'upper_68': 38.42,
            'ranges': {
                '68%': {'lower': 26.30, 'upper': 38.42, 'move': 6.06},
                '80%': {'lower': 24.60, 'upper': 40.12, 'move': 7.76},
                '90%': {'lower': 22.39, 'upper': 42.33, 'move': 9.97},
            },
        },
        technical_context={'combined_direction': 'put', 'confidence': 'high'},
        volume_context={'volume_trend': 65.0},
    )

    assert result['contract_quote']['exit_value'] == pytest.approx(0.60)
    assert result['contract_quote']['iv_percent'] == pytest.approx(73.18)
    assert result['pnl']['unrealized_pnl_pct'] == pytest.approx(-60.0)
    assert result['pnl']['unrealized_pnl_per_contract'] == pytest.approx(-90.0)
    assert result['greeks']['theta_per_contract'] == pytest.approx(-3.259)
    assert result['greeks']['theta_pct_of_current_close_quote_per_day'] == pytest.approx(-0.03259 / 0.60 * 100)
    assert result['contract_terms']['multiplier_status'] == 'valid'
    assert result['expected_move_context']['primary_range'] == '68%'
    assert result['expected_move_context']['inside_68_range'] is False
    assert result['expected_move_context']['strike_move_ratio'] > 1.0
    assert result['expected_move_context']['breakeven_move_ratio'] > 1.15
    assert result['recommendation'] == 'Close'


def test_position_tracker_withholds_per_contract_amount_when_multiplier_missing():
    result = PositionTracker().evaluate_position(
        ticker='NASA',
        current_price=32.36,
        strike=40.0,
        option_type='C',
        days_to_expiry=22,
        premium=1.50,
        greeks={'theta': -0.03259},
        contract_quote={'bid': 0.60, 'ask': 0.65, 'theta': -0.03259},
    )
    assert result['pnl']['unrealized_pnl_per_share'] == pytest.approx(-0.90)
    assert result['pnl']['unrealized_pnl_per_contract'] is None
    assert result['greeks']['theta_per_contract'] is None
    assert result['contract_terms']['multiplier_status'] == 'missing'


def test_position_tracker_does_not_treat_current_atm_or_exit_quote_as_entry_premium():
    result = PositionTracker().evaluate_position(
        ticker='NASA',
        current_price=32.36,
        strike=40.0,
        option_type='C',
        days_to_expiry=22,
        premium=None,
        greeks={'delta': 0.19, 'theta': -0.03},
        contract_quote={
            'bid': 0.60,
            'ask': 0.65,
            'lastPrice': 0.64,
            'multiplier': '100',
        },
    )

    assert result['premium'] is None
    assert result['breakeven'] is None
    assert result['pnl']['unrealized_pnl_per_share'] is None
    assert result['pnl']['unrealized_pnl_per_contract'] is None
    assert any('Entry premium was not supplied' in reason for reason in result['reasoning'])


def test_module22_exposes_side_relative_greeks_and_gamma_theta_move():
    calculator = OptimalStrikeCalculator()
    contract = {
        'strike': 105.0, 'bid': 2.0, 'ask': 4.0, 'implied_volatility_decimal': 0.3,
        'delta': 0.4, 'gamma': 0.05, 'theta': -0.10, 'vega': 0.20,
        'greeks_source': 'ibkr_model', 'vega_unit': 'USD per volatility point',
        'theta_day_count_basis': '365 calendar days', 'theta_day_count_basis_verified': True,
    }
    long = calculator._analyze_single_strike('XYZ', contract, 'call', 100, 'long_call', 30, None, None)
    short = calculator._analyze_single_strike('XYZ', contract, 'call', 100, 'short_call', 30, None, None)
    assert long.premium_greeks['entry_basis'] == 'ask'
    assert short.premium_greeks['entry_basis'] == 'bid'
    assert long.premium_greeks['theta_pct_of_entry_premium_per_day'] == -2.5
    assert short.premium_greeks['vega_pct_of_entry_premium_per_vol_point'] == 10.0
    assert long.premium_greeks['gamma_theta_breakeven_move'] == 2.0

    unverified = dict(contract, theta_day_count_basis_verified=False)
    fallback = calculator._analyze_single_strike('XYZ', unverified, 'call', 100, 'long_call', 30, None, None)
    assert fallback.premium_greeks['theta_source'] == 'local_black_scholes_theta_basis_fallback'
    assert fallback.premium_greeks['gamma_theta_breakeven_move'] is None


@pytest.mark.parametrize('option_type,strike', [('call', 110.0), ('put', 90.0)])
def test_short_risk_reward_uses_weighted_contractual_loss(option_type, strike):
    calc = OptimalStrikeCalculator()
    strategy = f'short_{option_type}'
    row = StrikeAnalysis(strike=strike, option_type=option_type, iv=25.0, bid=1.8, delta=0.2)
    calc._calculate_risk_reward_score_v2(row, 100.0, strategy, None)
    calc._apply_expected_value_overlay(
        row, current_price=100.0, strategy_type=strategy, days_to_expiration=45,
        time_to_expiration_years=45 / 365, target_price=None, contract_multiplier=100,
    )

    scenarios = row.expected_value_payload['scenario_distribution']
    loss = sum(item['probability'] * max(-item['payoff_per_share'], 0.0) for item in scenarios)
    gain = sum(item['probability'] * max(item['payoff_per_share'], 0.0) for item in scenarios)
    assert row.expected_loss_per_share == pytest.approx(loss, abs=0.00015)
    assert row.expected_gain_per_share == pytest.approx(gain, abs=0.00015)
    assert row.expected_return == pytest.approx(gain - loss, abs=0.0003)
    assert row.risk_reward_score == pytest.approx(100.0 * gain / (gain + loss), abs=0.02)
    assert row.expected_return_method == 'scenario_expiry_payoff'
    assert row.theta_adjustment_applied is False
    assert row.to_dict()['max_loss_is_unlimited'] is (option_type == 'call')


def test_short_expected_loss_requires_an_entry_bid():
    calc = OptimalStrikeCalculator()
    row = StrikeAnalysis(strike=110, option_type='call', iv=25.0, mark_price=1.8)
    calc._calculate_risk_reward_score_v2(row, 100.0, 'short_call', None)
    calc._apply_expected_value_overlay(
        row, current_price=100.0, strategy_type='short_call', days_to_expiration=45,
        time_to_expiration_years=45 / 365, target_price=None, contract_multiplier=100,
    )
    assert row.risk_reward_score is None
    assert row.expected_loss_per_share is None
    assert row.probability_entry_basis is None
    assert row.probability_of_profit is None


@pytest.mark.parametrize('option_type,strike,breakeven', [('C', 110, 112), ('P', 90, 88)])
def test_position_tracker_short_uses_ask_and_supports_take_profit_and_roll(option_type, strike, breakeven):
    tracker = PositionTracker()
    position = dict(ticker='XYZ', current_price=100, strike=strike, option_type=option_type,
                    days_to_expiry=18, premium=2.0, position_side='short', greeks={})
    quote = {
        'bid': .90, 'ask': 1.00, 'market_data_type': 1, 'multiplier': 100,
        'theta': -.05, 'theta_day_count_basis': '365 calendar days', 'theta_day_count_basis_verified': True,
    }
    profit = tracker.evaluate_position(**position, contract_quote=quote, take_profit_pct=45, roll_dte=21)
    assert profit['breakeven'] == breakeven
    assert profit['contract_quote']['exit_quote_side'] == 'ask'
    assert profit['pnl']['unrealized_pnl_per_contract'] == 100.0
    assert profit['greeks']['theta_pct_of_current_close_quote_per_day'] == 5.0
    assert profit['management']['take_profit_triggered'] is True
    assert profit['management']['roll_review_due'] is True
    assert profit['recommendation'] == 'Review take profit'

    roll = tracker.evaluate_position(**position, contract_quote=quote, take_profit_pct=55, roll_dte=21)
    assert roll['recommendation'] == 'Review roll'
    delayed = tracker.evaluate_position(**position, contract_quote=dict(quote, market_data_type=3), take_profit_pct=45)
    assert delayed['pnl']['unrealized_pnl_per_share'] is None
    assert delayed['management']['take_profit_triggered'] is None


def test_shared_strike_work_is_refreshed_after_in_place_quote_change(monkeypatch):
    from unittest.mock import Mock

    calculator = OptimalStrikeCalculator()
    analyze = Mock(wraps=calculator._analyze_single_strike)
    monkeypatch.setattr(calculator, '_analyze_single_strike', analyze)
    option = {
        'strike': 100.0, 'bid': 3.0, 'ask': 3.15, 'implied_volatility_decimal': 0.34,
        'delta': 0.5, 'gamma': 0.05, 'theta': -0.07, 'vega': 0.14,
        'volume': 320, 'openInterest': 1050, 'multiplier': 100,
        'theta_day_count_basis': '365 calendar days', 'theta_day_count_basis_verified': True,
        'vega_unit': 'USD per volatility point',
    }
    chain = _with_executable_evidence_chain({'calls': [option], 'puts': [dict(option, delta=-0.5)]})

    def analyze_chain(forecast):
        return calculator.analyze_strikes(
            'XYZ', 100, chain, 'long_call', days_to_expiration=45,
            volatility_forecast={'forecast_volatility': forecast},
        )

    initial = analyze_chain(0.30)
    refreshed = analyze_chain(0.40)
    assert analyze.call_count == 1
    assert initial['analyzed_strikes'][0]['ask'] == refreshed['analyzed_strikes'][0]['ask']
    assert initial['analyzed_strikes'][0]['expected_value_payload'] != refreshed['analyzed_strikes'][0]['expected_value_payload']

    chain['calls'][0]['ask'] = 3.30
    latest = analyze_chain(0.40)
    assert analyze.call_count == 2
    assert latest['analyzed_strikes'][0]['ask'] == 3.30
def test_module22_inferred_oi_activity_is_diagnostic_without_score_bonus():
    chain = {
        'calls': [{
            'strike': 100.0,
            'bid': 3.0,
            'ask': 3.2,
            'bid_size': 10,
            'ask_size': 10,
            'market_data_type': 1,
            'quote_observed_at': datetime.now(timezone.utc).isoformat(),
            'lastPrice': 3.1,
            'markPrice': 3.1,
            'volume': 200,
            'openInterest': 200,
            'open_interest_as_of': '2026-11-27T16:00:00-05:00',
            'open_interest_as_of_source': 'inferred_previous_trading_day_close',
            'impliedVolatility': 0.25,
            'delta': 0.5,
            'gamma': 0.02,
            'theta': -0.08,
            'vega': 0.15,
        }],
        'puts': [],
    }

    result = OptimalStrikeCalculator().analyze_strikes(
        ticker='AAPL',
        current_price=100.0,
        option_chain=chain,
        strategy_type='long_call',
        days_to_expiration=30,
    )

    assert result['top_recommendations']
    top = result['top_recommendations'][0]
    assert top.get('unusual_activity_score', 0.0) == 0.0
    assert top.get('bonus_score', 0.0) == 0.0
