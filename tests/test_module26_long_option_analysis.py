from calculation_layer.module26_long_option_analysis import LongOptionAnalyzer


def test_directional_score_adjustment_refreshes_per_leg_recommendation():
    result = LongOptionAnalyzer().analyze_both(
        stock_price=100.0,
        call_strike=100.0,
        call_premium=5.0,
        put_strike=100.0,
        put_premium=5.0,
        days_to_expiration=30,
        call_delta=0.5,
        put_delta=-0.5,
        call_theta=-0.02,
        put_theta=-0.02,
        iv=0.25,
        realized_volatility_pct=25.0,
        direction_bias='bearish',
        direction_confidence='High',
        call_contract_size=100,
        put_contract_size=100,
    )

    for key in ('long_call', 'long_put'):
        leg = result[key]
        score = leg['score']
        recommendation = leg['recommendation']
        assert str(score['total_score']) in ' '.join(recommendation['recommendations'])
        expected_action = 'BUY' if score['grade'] in {'A', 'B'} else 'HOLD' if score['grade'] == 'C' else 'AVOID'
        assert recommendation['action'] == expected_action

    assert result['long_call']['score']['directional_adjustment'] == -15
    assert result['long_put']['score']['directional_adjustment'] == 15


def test_missing_premiums_are_unavailable_instead_of_using_one_dollar_fallback():
    result = LongOptionAnalyzer().analyze_both(
        stock_price=100.0,
        call_strike=100.0,
        call_premium=None,
        put_strike=100.0,
        put_premium=5.0,
        days_to_expiration=30,
        call_contract_size=100,
        put_contract_size=100,
    )

    assert result['status'] == 'partial'
    assert result['long_call']['status'] == 'unavailable'
    assert result['long_put']['status'] == 'success'
    assert 'call_premium' in result['missing_inputs']
    assert result['comparison']['better_choice'] is None


def test_valid_call_is_preserved_when_put_quote_is_missing():
    result = LongOptionAnalyzer().analyze_both(
        stock_price=100.0,
        call_strike=105.0,
        call_premium=2.5,
        put_strike=95.0,
        put_premium=None,
        days_to_expiration=30,
        call_contract_size=100,
        put_contract_size=100,
    )

    assert result['status'] == 'partial'
    assert result['long_call']['status'] == 'success'
    assert result['long_call']['input']['strike_price'] == 105.0
    assert result['long_call']['input']['premium'] == 2.5
    assert result['long_put']['status'] == 'unavailable'
    assert 'put_premium' in result['missing_inputs']
    assert result['comparison']['better_choice'] is None


def test_missing_greeks_or_contract_iv_do_not_create_a_buy_recommendation():
    result = LongOptionAnalyzer().analyze_both(
        stock_price=100.0,
        call_strike=100.0,
        call_premium=5.0,
        put_strike=100.0,
        put_premium=5.0,
        days_to_expiration=30,
        call_delta=None,
        put_delta=None,
        call_theta=None,
        put_theta=None,
        call_iv=None,
        put_iv=None,
        call_contract_size=100,
        put_contract_size=100,
    )

    assert result['status'] == 'partial'
    assert result['comparison']['better_choice'] is None
    for key in ('long_call', 'long_put'):
        leg = result[key]
        assert leg['status'] == 'success'
        assert leg['leverage']['effective_leverage'] is None
        assert leg['theta_analysis']['daily_decay_pct'] is None
        assert leg['iv_analysis']['current_iv'] is None
        assert leg['score']['status'] == 'partial'
        assert leg['recommendation']['action'] == 'REVIEW'
        assert leg['recommendation']['confidence'] == 'LOW'
        assert leg['recommendation']['position_suggestion'].startswith('暫不提供')


def test_call_and_put_use_their_own_contract_iv():
    result = LongOptionAnalyzer().analyze_both(
        stock_price=100.0,
        call_strike=100.0,
        call_premium=5.0,
        put_strike=100.0,
        put_premium=5.0,
        days_to_expiration=30,
        call_delta=0.5,
        put_delta=-0.5,
        call_theta=-0.02,
        put_theta=-0.02,
        call_iv=0.25,
        put_iv=0.55,
        call_contract_size=100,
        put_contract_size=100,
        realized_volatility_pct=30.0,
    )

    assert result['long_call']['iv_analysis']['current_iv'] == 25.0
    assert abs(result['long_put']['iv_analysis']['current_iv'] - 55.0) < 1e-9
    assert result['long_call']['iv_analysis']['relative_iv']['context'] == 'cheap_iv'
    assert result['long_put']['iv_analysis']['relative_iv']['context'] == 'rich_iv'


def test_long_score_requires_relative_iv_evidence():
    analyzer = LongOptionAnalyzer()
    base = dict(stock_price=100, strike_price=115, premium=4, days_to_expiration=30,
                delta=0.5, theta=-0.02, iv=1.2, contract_size=100)
    missing = analyzer.analyze_long_call(**base)
    assert missing['iv_analysis']['current_iv'] == 120.0
    assert missing['iv_analysis']['relative_iv']['score'] is None
    assert missing['recommendation']['action'] == 'REVIEW'

    cheap = analyzer.analyze_long_call(**base, realized_volatility_pct=150)
    rich = analyzer.analyze_long_call(**base, realized_volatility_pct=60)
    assert cheap['score']['total_score'] > rich['score']['total_score']
    assert cheap['iv_analysis']['relative_iv']['iv_hv_ratio'] == 0.8


def test_missing_contract_multiplier_withholds_module26_calculation():
    result = LongOptionAnalyzer().analyze_long_call(
        stock_price=100,
        strike_price=105,
        premium=2,
        days_to_expiration=30,
    )

    assert result['status'] == 'unavailable'
    assert result['missing_inputs'] == ['contract_multiplier']
    assert 'cost_analysis' not in result


def test_module26_never_reports_fractional_contract_or_assumed_account_size():
    result = LongOptionAnalyzer().analyze_long_call(
        stock_price=100,
        strike_price=100,
        premium=2,
        days_to_expiration=30,
        delta=0.5,
        theta=-0.02,
        iv=0.25,
        contract_size=100,
        realized_volatility_pct=25,
    )

    recommendation = result['recommendation']
    assert recommendation['position_suggestion_status'] == 'unavailable'
    assert '已核實資金與幣別' in recommendation['position_suggestion']
    assert '0.5' not in recommendation['position_suggestion']
