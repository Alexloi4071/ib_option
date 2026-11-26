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
