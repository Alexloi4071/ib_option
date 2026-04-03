from calculation_layer.module15_black_scholes import BlackScholesCalculator
from calculation_layer.module17_implied_volatility import ImpliedVolatilityCalculator
from calculation_layer.module22_optimal_strike import OptimalStrikeCalculator


def test_module17_recovers_dividend_adjusted_implied_volatility():
    stock_price = 100.0
    strike_price = 100.0
    risk_free_rate = 0.05
    time_to_expiration = 1.0
    volatility = 0.20
    dividend_yield = 0.03

    market_price = BlackScholesCalculator().calculate_option_price(
        stock_price=stock_price,
        strike_price=strike_price,
        risk_free_rate=risk_free_rate,
        time_to_expiration=time_to_expiration,
        volatility=volatility,
        option_type='call',
        dividend_yield=dividend_yield,
    ).option_price

    result = ImpliedVolatilityCalculator().calculate_implied_volatility(
        market_price=market_price,
        stock_price=stock_price,
        strike_price=strike_price,
        risk_free_rate=risk_free_rate,
        time_to_expiration=time_to_expiration,
        option_type='call',
        dividend_yield=dividend_yield,
    )

    assert result.converged
    assert abs(result.implied_volatility - volatility) < 1e-3


def test_module22_corrected_iv_uses_dividend_adjusted_fallback():
    stock_price = 100.0
    strike_price = 100.0
    risk_free_rate = 0.05
    time_to_expiration = 1.0
    volatility = 0.20
    dividend_yield = 0.03

    market_price = BlackScholesCalculator().calculate_option_price(
        stock_price=stock_price,
        strike_price=strike_price,
        risk_free_rate=risk_free_rate,
        time_to_expiration=time_to_expiration,
        volatility=volatility,
        option_type='call',
        dividend_yield=dividend_yield,
    ).option_price

    corrected_iv, source = OptimalStrikeCalculator()._get_corrected_iv(
        option={'markPrice': market_price},
        current_price=stock_price,
        strike=strike_price,
        option_type='call',
        time_to_expiration=time_to_expiration,
        risk_free_rate=risk_free_rate,
        dividend_yield=dividend_yield,
        discrete_dividends=None,
    )

    assert source == 'module17'
    assert abs(corrected_iv - volatility) < 1e-3
