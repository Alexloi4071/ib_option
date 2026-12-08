import pytest

from calculation_layer.american_option_pricer import AmericanOptionPricer


def test_american_put_has_early_exercise_value_when_deep_in_the_money():
    result = AmericanOptionPricer().calculate_american_price(
        stock_price=80, strike_price=100, risk_free_rate=.05,
        time_to_expiration=.5, volatility=.30, option_type='put', steps=250,
    )
    assert result.american_price >= result.european_price
    assert result.early_exercise_premium > 0


def test_american_call_without_dividends_matches_european_value():
    result = AmericanOptionPricer().calculate_american_price(
        stock_price=100, strike_price=100, risk_free_rate=.05,
        time_to_expiration=.5, volatility=.30, option_type='call', steps=300,
    )
    assert result.american_price == pytest.approx(result.european_price, abs=.03)
    assert result.early_exercise_premium == pytest.approx(0, abs=.03)


def test_american_call_with_high_continuous_dividend_can_have_exercise_premium():
    result = AmericanOptionPricer().calculate_american_price(
        stock_price=100, strike_price=100, risk_free_rate=.05,
        time_to_expiration=.5, volatility=.30, option_type='call',
        dividend_yield=.08, steps=300,
    )
    assert result.american_price >= result.european_price
    assert result.early_exercise_premium > 0


def test_binomial_tree_rejects_invalid_option_inputs():
    with pytest.raises(ValueError, match='option_type'):
        AmericanOptionPricer().price_binomial_tree(100, 100, .5, .05, .3, 'stock')
    with pytest.raises(ValueError, match='S/K'):
        AmericanOptionPricer().price_binomial_tree(100, 100, .5, .05, 0, 'call')


@pytest.mark.parametrize('option_type', ['call', 'put'])
def test_pricer_preserves_yield_when_dividends_are_outside_expiry(option_type):
    pricer = AmericanOptionPricer()
    inputs = dict(stock_price=100, strike_price=100, time_to_expiration=.5,
                  risk_free_rate=.04, volatility=.25, dividend_yield=.08,
                  option_type=option_type, steps=300)
    continuous = pricer.calculate_american_price(**inputs)
    excluded = [(-.1, 2), (0, 2), (.5, 3), (.6, 3)]
    outside = pricer.calculate_american_price(**inputs, discrete_dividends=excluded)
    assert outside.american_price == continuous.american_price
    assert outside.european_price == continuous.european_price
    inside = pricer.calculate_american_price(**inputs, discrete_dividends=[(.25, 1)])
    mixed = pricer.calculate_american_price(**inputs, discrete_dividends=[(.25, 1), *excluded])
    assert mixed.american_price == inside.american_price
    assert mixed.european_price == inside.european_price
    assert inside.european_price != continuous.european_price


def test_american_iv_uses_yield_in_tree_floor_when_dividends_are_outside_expiry():
    from calculation_layer.module17_implied_volatility import ImpliedVolatilityCalculator

    inputs = dict(stock_price=100, strike_price=100, time_to_expiration=.5,
                  risk_free_rate=.01, dividend_yield=.12, option_type='put',
                  discrete_dividends=[(.6, 2)])
    price = AmericanOptionPricer().calculate_american_price(**inputs, volatility=.22).american_price
    result = ImpliedVolatilityCalculator().calculate_implied_volatility(
        **inputs, market_price=price, option_style='american',
    )
    assert result.converged
    assert result.implied_volatility == pytest.approx(.22, abs=.0001)
