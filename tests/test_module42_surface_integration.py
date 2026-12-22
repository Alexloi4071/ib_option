from calculation_layer.module42_volatility_forecast import VolatilityForecastEnsemble


def test_realized_anchor_counts_primary_estimator_only_once():
    result = VolatilityForecastEnsemble().forecast(
        current_iv=.4,
        module18={'historical_volatility': .8, 'primary_estimator': 'close_to_close',
                  'realized_volatility_estimators': {
                      'close_to_close': {'historical_volatility': .8},
                      'parkinson': {'historical_volatility': .2},
                      'garman_klass': {'historical_volatility': .3},
                  }},
    )
    assert result['components']['realized_anchor'] == .3
    assert len(result['components']['realized_estimator_inputs']) == 3
    assert result['components']['realized_anchor_method'] == 'median_of_named_estimators_primary_once'


def test_module42_uses_surface_anchor_in_components():
    engine = VolatilityForecastEnsemble(forecast_horizon_days=30)

    result = engine.forecast(
        current_iv=0.30,
        module18={
            'historical_volatility': 0.22,
            'iv_hv_comparison': {'iv_hv_ratio': 1.18},
        },
        volatility_surface={
            'curve_regime': 'flat',
            'atm_iv_percent': 29.0,
        },
        surface_context={
            'atm_surface_iv': 0.26,
            'fit_mode': 'surface',
        },
        module27={},
        current_price=100.0,
    )

    components = result['components']
    assert components['surface_anchor'] == 0.26
    assert components['surface_fit_mode'] == 'surface'
    assert components['surface_gap'] == 0.04


def test_module42_ignores_nearest_extrapolated_surface_anchor():
    engine = VolatilityForecastEnsemble(forecast_horizon_days=30)
    result = engine.forecast(
        current_iv=0.30,
        module18={'historical_volatility': 0.22},
        volatility_surface={'curve_regime': 'flat', 'atm_iv_percent': 29.0},
        surface_context={
            'atm_surface_iv': 0.18,
            'fit_mode': 'surface',
            'atm_surface_iv_status': 'extrapolated',
            'atm_surface_iv_warnings': ['surface_extrapolation_nearest'],
        },
        module27={}, current_price=100.0,
    )
    assert result['components']['surface_anchor'] is None
    assert result['components']['surface_gap'] is None
    assert result['components']['surface_query_status'] == 'extrapolated'
    assert result['components']['surface_warnings'] == ['surface_extrapolation_nearest']


def test_module42_ignores_single_expiry_smile_for_other_maturities():
    engine = VolatilityForecastEnsemble(forecast_horizon_days=60)
    result = engine.forecast(
        current_iv=0.30,
        module18={'historical_volatility': 0.22},
        volatility_surface={'curve_regime': 'flat', 'atm_iv_percent': 29.0},
        surface_context={
            'atm_surface_iv': 0.18,
            'fit_mode': 'smile_fallback',
            'atm_surface_iv_status': 'smile_only',
            'atm_surface_iv_warnings': ['term_structure_unavailable_single_expiry'],
        },
        module27={}, current_price=100.0,
    )
    assert result['components']['surface_anchor'] is None
    assert result['components']['surface_query_status'] == 'smile_only'


def test_module42_rejects_smile_anchor_when_query_maturity_differs_from_forecast_horizon():
    result = VolatilityForecastEnsemble(forecast_horizon_days=30).forecast(
        current_iv=.30,
        module18={'historical_volatility': .22},
        volatility_surface={'curve_regime': 'flat', 'atm_iv_percent': 29.0},
        surface_context={
            'atm_surface_iv': .18, 'fit_mode': 'smile_fallback',
            'atm_surface_iv_status': 'smile_only', 'atm_surface_iv_dte': 60,
        },
        module27={}, current_price=100,
    )
    assert result['components']['surface_anchor'] is None
    assert 'surface_query_maturity_mismatch' in result['components']['surface_warnings']


def test_module42_preserves_decimal_iv_above_100_percent():
    engine = VolatilityForecastEnsemble(forecast_horizon_days=24)

    result = engine.forecast(
        current_iv=1.055,
        module18={
            'historical_volatility': 1.015,
            'iv_hv_comparison': {'iv_hv_ratio': 1.0394},
        },
        volatility_surface={
            'curve_regime': 'flat',
            'atm_iv_percent': 105.5,
        },
        surface_context={
            'atm_surface_iv': 1.04,
            'fit_mode': 'surface',
        },
        module27={},
        current_price=980.0,
    )

    components = result['components']
    assert components['current_iv'] == 1.055
    assert components['realized_anchor'] == 1.015
    assert components['smile_anchor'] == 1.055
    assert components['surface_anchor'] == 1.04
    assert result['forecast_volatility'] > 1.0


def test_module42_surface_discount_adds_positive_bias_vs_rich_surface():
    engine = VolatilityForecastEnsemble(forecast_horizon_days=30)

    rich_surface = engine.forecast(
        current_iv=0.30,
        module18={'historical_volatility': 0.22},
        volatility_surface={'curve_regime': 'flat', 'atm_iv_percent': 29.0},
        surface_context={'atm_surface_iv': 0.24, 'fit_mode': 'surface'},
        module27={},
        current_price=100.0,
    )
    cheap_surface = engine.forecast(
        current_iv=0.24,
        module18={'historical_volatility': 0.22},
        volatility_surface={'curve_regime': 'flat', 'atm_iv_percent': 25.0},
        surface_context={'atm_surface_iv': 0.30, 'fit_mode': 'surface'},
        module27={},
        current_price=100.0,
    )

    assert rich_surface['components']['expiry_bias'] < 0
    assert cheap_surface['components']['expiry_bias'] > 0


def test_module42_event_volatility_adds_negative_bias_for_pre_earnings_window():
    engine = VolatilityForecastEnsemble(forecast_horizon_days=7)

    result = engine.forecast(
        current_iv=0.42,
        module18={'historical_volatility': 0.25},
        volatility_surface={'curve_regime': 'flat', 'atm_iv_percent': 42.0},
        surface_context={'atm_surface_iv': 0.40, 'fit_mode': 'surface'},
        module27={},
        current_price=100.0,
        earnings_date='2026-05-12',
        valuation_date='2026-05-09',
        underlying_type='equity',
    )

    event_context = result['components']['event_volatility_context']
    assert event_context['passes_through_event'] is True
    assert event_context['vol_crush_risk'] == 'high'
    assert result['components']['event_vol_shift'] < 0
