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
                'time_to_expiration_years': 17 / 365,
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
                'time_to_expiration_years': 38 / 365,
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
                'time_to_expiration_years': 66 / 365,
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

    selected = by_expiration['2026-06-26']
    assert selected['annualized_return'] is None
    assert selected['delta_leverage_proxy'] is not None


def test_module27_includes_same_day_expiration_only_while_time_remains():
    analyzer = MultiExpiryAnalyzer()
    expiry = {
        'expiration': '2026-10-19',
        'days': 0,
        'trading_days': 0,
        'calendar_days': 0,
        'time_to_expiration_years': 0.5 / (365 * 24),
        'atm_call': {
            'strike': 100.0,
            'lastPrice': 1.0,
            'impliedVolatility': 0.30,
            'delta': 0.35,
            'theta': -0.10,
        },
    }

    result = analyzer.analyze_expirations(
        ticker='TEST', current_price=100.0, expiration_data=[expiry], strategy_type='long_call'
    )

    assert result['comparison_table'][0]['days'] == 0
    assert result['comparison_table'][0]['calendar_days'] == 0
    assert result['comparison_table'][0]['time_to_expiration_years'] == expiry['time_to_expiration_years']


def test_module27_drops_expiration_after_close():
    analyzer = MultiExpiryAnalyzer()
    assert analyzer._analyze_single_expiration(
        {
            'expiration': '2026-10-19',
            'days': 0,
            'trading_days': 0,
            'calendar_days': 0,
            'time_to_expiration_years': 0.0,
            'atm_call': {'strike': 100.0, 'lastPrice': 1.0},
        },
        current_price=100.0,
        strategy_type='long_call',
        time_to_expiration_years=0.0,
    ) is None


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
                'time_to_expiration_years': 3 / 365,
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
                'time_to_expiration_years': 14 / 365,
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
                'time_to_expiration_years': 35 / 365,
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
                'time_to_expiration_years': 70 / 365,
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


def test_module27_pipeline_quote_requirement_blocks_reference_price_fallback():
    reference_only = {
        'entry_quote_requirement': 'ask',
        'bid': None,
        'ask': None,
        'markPrice': 1.00,
        'lastPrice': 1.05,
    }
    assert MultiExpiryAnalyzer._resolve_premium_details(reference_only) == (None, None)

    executable_ask = {
        **reference_only,
        'ask': 1.10,
        'entry_price': 1.00,
        'entry_price_basis': 'mark',
    }
    assert MultiExpiryAnalyzer._resolve_premium_details(executable_ask) == (1.10, 'ask')

    missing_bid = {
        'entry_quote_requirement': 'bid',
        'ask': 1.10,
        'markPrice': 1.00,
        'lastPrice': 1.05,
    }
    assert MultiExpiryAnalyzer._resolve_premium_details(missing_bid) == (None, None)


def test_theta_acceleration_uses_calendar_spacing_and_all_available_observations():
    analyzer = MultiExpiryAnalyzer()
    curve = [
        {'expiration': f'expiry-{days}', 'calendar_days': days, 'days': days,
         'theta_pct': theta, 'strike': 100}
        for days, theta in ((4, 9.0), (12, 4.0), (21, 1.7), (33, 1.1), (48, 0.8))
    ]
    result = analyzer._analyze_theta_curve(list(reversed(curve)))
    assert result['acceleration_calendar_dte'] == 12
    assert result['acceleration_status'] == 'observed'
    assert result['missing_theta_count'] == 0
    assert result['avg_theta_pct'] == 3.32

    insufficient = analyzer._analyze_theta_curve([
        curve[0], dict(curve[1], theta_pct=None), curve[2], dict(curve[3], strike=105), curve[4],
    ])
    assert insufficient['acceleration_point'] is None
    assert insufficient['acceleration_status'] == 'insufficient_comparable_expiries'
    assert insufficient['missing_theta_count'] == 1


def test_comparison_excludes_unverified_theta_from_expiry_decay():
    analyzer = MultiExpiryAnalyzer()
    contract = {'strike': 100, 'lastPrice': 2, 'theta': -0.1, 'delta': 0.5}
    expiry = {'expiration': '2026-12-31', 'days': 30, 'atm_call': contract}
    unverified = analyzer._analyze_single_expiration(expiry, 100, 'long_call')
    assert unverified['theta'] == -0.1
    assert unverified['theta_pct'] is None
    contract.update(theta_day_count_basis='365 calendar days', theta_day_count_basis_verified=True)
    verified = analyzer._analyze_single_expiration(expiry, 100, 'long_call')
    assert verified['theta_pct'] == 5.0
