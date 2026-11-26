from calculation_layer.module29_short_option_analysis import ShortOptionAnalyzer


def test_short_option_delta_is_not_reported_as_probability_of_profit():
    result = ShortOptionAnalyzer().analyze_short_put(
        stock_price=100.0,
        strike_price=95.0,
        premium=2.0,
        days_to_expiration=45,
        delta=-0.25,
        theta=-0.04,
        iv=32.0,
        contract_multiplier=100,
    )

    assert result['risk_profile']['pop_pct'] is None
    assert result['risk_profile']['pop_calibrated'] is False
    assert result['risk_profile']['delta_pop_proxy_pct'] == 75.0
    assert result['financials']['max_profit'] == 200.0


def test_short_option_dollar_values_require_explicit_multiplier():
    result = ShortOptionAnalyzer().analyze_short_call(
        stock_price=100.0,
        strike_price=105.0,
        premium=2.0,
        days_to_expiration=45,
        delta=0.25,
        theta=-0.04,
        iv=32.0,
    )

    assert result['financials']['max_profit'] is None
    assert result['financials']['contract_multiplier'] is None
    assert result['financials']['contract_multiplier_status'] == 'missing'
    assert result['risk_profile']['theta_income_day'] is None
