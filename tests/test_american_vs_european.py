"""Assert American-versus-European option valuation invariants."""

import pytest

from calculation_layer.american_option_pricer import AmericanOptionPricer
from calculation_layer.model_benchmarks import reference_black_scholes


def test_deep_in_the_money_american_put_includes_early_exercise_value():
    result = AmericanOptionPricer().calculate_american_price(
        stock_price=80,
        strike_price=100,
        risk_free_rate=0.05,
        time_to_expiration=0.5,
        volatility=0.30,
        option_type='put',
        steps=600,
    )
    independent_european = reference_black_scholes(
        stock_price=80,
        strike_price=100,
        risk_free_rate=0.05,
        time_to_expiration=0.5,
        volatility=0.30,
        option_type='put',
    )
    assert result.european_price == pytest.approx(independent_european, abs=1e-10)
    assert result.american_price >= result.european_price
    assert result.early_exercise_premium > 0


def test_american_call_without_dividends_matches_independent_european_value():
    result = AmericanOptionPricer().calculate_american_price(
        stock_price=100,
        strike_price=100,
        risk_free_rate=0.05,
        time_to_expiration=0.5,
        volatility=0.30,
        option_type='call',
        dividend_yield=0.0,
        steps=600,
    )
    independent_european = reference_black_scholes(
        stock_price=100,
        strike_price=100,
        risk_free_rate=0.05,
        time_to_expiration=0.5,
        volatility=0.30,
        option_type='call',
        dividend_yield=0.0,
    )
    assert result.european_price == pytest.approx(independent_european, abs=1e-10)
    assert result.american_price == pytest.approx(independent_european, abs=0.03)
    assert result.early_exercise_premium == pytest.approx(0.0, abs=0.03)


def test_dividend_aware_american_call_and_discrete_dividend_value():
    pricer = AmericanOptionPricer()
    common = {
        'stock_price': 100,
        'strike_price': 100,
        'risk_free_rate': 0.05,
        'time_to_expiration': 0.5,
        'volatility': 0.30,
        'option_type': 'call',
        'steps': 600,
    }
    continuous = pricer.calculate_american_price(**common, dividend_yield=0.08)
    discrete = pricer.calculate_american_price(
        **common,
        dividend_yield=0.0,
        discrete_dividends=[(0.25, 2.0)],
    )
    no_dividend = pricer.calculate_american_price(**common, dividend_yield=0.0)

    assert continuous.american_price >= continuous.european_price
    assert continuous.early_exercise_premium > 0
    assert discrete.american_price >= discrete.european_price
    assert discrete.american_price != pytest.approx(no_dividend.american_price, abs=1e-4)
