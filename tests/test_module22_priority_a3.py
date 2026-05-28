from calculation_layer.module22_optimal_strike import OptimalStrikeCalculator
from output_layer.report_generator import ReportGenerator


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
    return {'calls': calls, 'puts': puts}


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
    assert atm_call['expected_move_fit'] == 'within_expected_move'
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

    assert 'Structure fit: moneyness=atm, delta_band=ideal_band, expected_move=within_expected_move, skew=near_atm_fair, surface=surface_discount_mild' in text
    assert 'Ranking penalties: assignment=0.0, event=2.4' in text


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

    assert 'Volatility forecast overlay:' in text
    assert 'Module 42 forecast: 24.00% over 30d (confidence=Medium)' in text
    assert 'Context: curve=upward_sloping, iv/hv=1.12' in text
    assert 'Surface anchor: 23.00%' in text
    assert 'Surface gap: 1.00%' in text
    assert 'Expected value overlay:' in text
    assert 'Long Call: score=63.5/100, EV/contract=$132.00, return=31.43%, POP=58.21%, model=ensemble_expected_value' in text
    assert 'Regime: version=regime_conditioned_v2, vol_regime=balanced_iv, surface=cheap_to_surface, event=moderate' in text
    assert 'Tail range: p05=$-265.00, p95=$690.00' in text
    assert 'EV overlays: event=$-12.00, surface=$18.00, variance=$7.00' in text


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

    assert 'Volatility Forecast' in text
    assert 'Forecast volatility: 28.75%' in text
    assert 'Annualized volatility: 0.2875' in text
    assert 'Realized anchor: 24.00%' in text
    assert 'Current IV: 31.00%' in text
    assert 'Surface anchor: 27.00%' in text
    assert 'Surface fit mode: surface' in text
    assert 'Surface gap: 4.00%' in text
    assert 'Event volatility: earnings in 3 days, crush risk=high' in text
    assert 'Best expiration: 2026-07-17' in text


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
            },
            'dark_pool_ratio': 47.5,
            'recommendation': 'Hold',
            'reasoning': ['trend remains intact', 'theta decay is manageable'],
        }
    )

    assert 'Recommendation: Hold' in text
    assert 'Contract: P $40.00' in text
    assert 'Breakeven: $38.65' in text
    assert 'Dark pool ratio: 47.50%' in text
    assert 'Reasoning:' in text
