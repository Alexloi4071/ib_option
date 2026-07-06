from calculation_layer.module27_multi_expiry_comparison import MultiExpiryAnalyzer


def test_module27_enriches_expiry_choice_with_volatility_context():
    analyzer = MultiExpiryAnalyzer()

    result = analyzer.analyze_expirations(
        ticker='QQQ',
        current_price=500.0,
        expiration_data=[
            {
                'expiration': '2026-06-05',
                'days': 12,
                'trading_days': 12,
                'calendar_days': 17,
                'atm_call': {
                    'strike': 500.0,
                    'lastPrice': 6.4,
                    'impliedVolatility': 0.40,
                    'delta': 0.51,
                    'theta': -0.22,
                },
            },
            {
                'expiration': '2026-06-26',
                'days': 27,
                'trading_days': 27,
                'calendar_days': 38,
                'atm_call': {
                    'strike': 500.0,
                    'lastPrice': 9.5,
                    'impliedVolatility': 0.24,
                    'delta': 0.53,
                    'theta': -0.10,
                },
            },
            {
                'expiration': '2026-07-24',
                'days': 47,
                'trading_days': 47,
                'calendar_days': 66,
                'atm_call': {
                    'strike': 500.0,
                    'lastPrice': 13.2,
                    'impliedVolatility': 0.28,
                    'delta': 0.55,
                    'theta': -0.08,
                },
            },
        ],
        strategy_type='long_call',
        volatility_context={
            'historical_volatility': 0.25,
            'iv_rank': 42.0,
            'iv_percentile': 48.0,
        },
    )

    assert result['status'] == 'success'
    assert result['volatility_curve_context']['historical_volatility_percent'] == 25.0
    assert result['volatility_curve_context']['curve_regime'] == 'inverted'
    assert result['volatility_curve_context']['median_iv_percent'] == 28.0

    by_expiration = {
        item['expiration']: item for item in result['comparison_table']
    }
    june_26 = by_expiration['2026-06-26']
    assert june_26['iv_hv_ratio'] == 0.96
    assert june_26['variance_premium_label'] == 'slightly_cheap_vs_realized'
    assert june_26['term_structure_label'] == 'cheap_vs_curve'
    assert june_26['term_structure_iv_gap_percent_points'] == -4.0
    assert june_26['score_components']['variance_premium_adjustment'] == 4
    assert june_26['score_components']['term_structure_adjustment'] == 6

    detail = next(
        item for item in result['expiration_details']
        if item['expiration'] == '2026-06-26'
    )
    assert detail['variance_premium_label'] == 'slightly_cheap_vs_realized'
    assert detail['term_structure_label'] == 'cheap_vs_curve'

    recommendation = result['recommendation']
    assert recommendation['best_expiration'] == '2026-06-26'
    assert recommendation['variance_premium_context']['iv_hv_ratio'] == 0.96
    assert recommendation['term_structure_context']['label'] == 'cheap_vs_curve'
    assert recommendation['expiry_choice_context']['preferred_holding_window'] == '30-60 trading days'
    assert any('IV/HV 0.96' in reason for reason in recommendation['reasons'])


def test_module27_event_volatility_context_penalizes_expiry_that_crosses_earnings():
    analyzer = MultiExpiryAnalyzer()

    result = analyzer.analyze_expirations(
        ticker='AAPL',
        current_price=200.0,
        expiration_data=[
            {
                'expiration': '2026-05-12',
                'days': 2,
                'trading_days': 2,
                'calendar_days': 3,
                'atm_call': {
                    'strike': 200.0,
                    'lastPrice': 4.1,
                    'impliedVolatility': 0.48,
                    'delta': 0.51,
                    'theta': -0.35,
                },
            },
            {
                'expiration': '2026-05-23',
                'days': 10,
                'trading_days': 10,
                'calendar_days': 14,
                'atm_call': {
                    'strike': 200.0,
                    'lastPrice': 7.2,
                    'impliedVolatility': 0.34,
                    'delta': 0.52,
                    'theta': -0.15,
                },
            },
        ],
        strategy_type='long_call',
        volatility_context={
            'historical_volatility': 0.27,
            'earnings_date': '2026-05-12',
            'valuation_date': '2026-05-09',
            'underlying_type': 'equity',
        },
    )

    by_expiration = {item['expiration']: item for item in result['comparison_table']}
    event_expiry = by_expiration['2026-05-12']
    post_event_expiry = by_expiration['2026-05-23']

    assert event_expiry['event_volatility_context']['passes_through_event'] is True
    assert event_expiry['event_volatility_score_adjustment'] < 0
    assert post_event_expiry['event_volatility_context']['passes_through_event'] is True
    assert result['recommendation']['event_volatility_context']['passes_through_event'] is True


def test_module27_preserves_missing_greeks_instead_of_fabricating_atm_defaults():
    analyzer = MultiExpiryAnalyzer()

    result = analyzer.analyze_expirations(
        ticker='MU',
        current_price=120.0,
        expiration_data=[
            {
                'expiration': '2026-07-17',
                'days': 25,
                'trading_days': 25,
                'calendar_days': 35,
                'atm_call': {
                    'strike': 120.0,
                    'lastPrice': 6.0,
                    'impliedVolatility': 0.42,
                    'delta': None,
                    'theta': None,
                    'raw_greeks_missing_fields': ['delta', 'theta'],
                },
            },
            {
                'expiration': '2026-08-21',
                'days': 50,
                'trading_days': 50,
                'calendar_days': 70,
                'atm_call': {
                    'strike': 120.0,
                    'lastPrice': 9.0,
                    'impliedVolatility': 0.38,
                    'delta': 0.54,
                    'theta': -0.07,
                },
            },
        ],
        strategy_type='long_call',
    )

    assert result['status'] == 'success'
    first = next(item for item in result['expiration_details'] if item['expiration'] == '2026-07-17')
    assert first['delta'] is None
    assert first['theta'] is None
    assert first['theta_pct'] is None
    assert first['annualized_return'] is None
    assert first['delta_available'] is False
    assert first['theta_available'] is False
    assert set(first['data_missing_fields']) >= {'delta', 'theta'}
    assert any('Delta is unavailable' in item for item in first['data_quality_warnings'])
    assert any('Theta is unavailable' in item for item in first['data_quality_warnings'])

    table_row = next(item for item in result['comparison_table'] if item['expiration'] == '2026-07-17')
    assert table_row['delta_available'] is False
    assert table_row['theta_available'] is False
    assert table_row['theta_pct'] is None
