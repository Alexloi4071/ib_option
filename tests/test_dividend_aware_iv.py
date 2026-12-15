import pytest

from calculation_layer.module15_black_scholes import BlackScholesCalculator
from calculation_layer.module16_greeks import GreeksCalculator
from calculation_layer.module17_implied_volatility import ImpliedVolatilityCalculator
from calculation_layer.american_option_pricer import AmericanOptionPricer
from calculation_layer.module22_optimal_strike import OptimalStrikeCalculator


@pytest.mark.parametrize('style,kind,spot,strike,quote', [
    ('european', 'call', 150.0, 100.0, 48.0),
    ('american', 'put', 80.0, 100.0, 19.99999),
])
def test_iv_rejects_quote_below_style_specific_floor(style, kind, spot, strike, quote):
    result = ImpliedVolatilityCalculator().calculate_implied_volatility(
        quote, spot, strike, 0.04, 0.5, kind, option_style=style,
    )

    assert result.converged is False
    assert result.iterations == 0


def test_european_put_can_trade_below_undiscounted_intrinsic():
    args = dict(stock_price=70.0, strike_price=100.0, risk_free_rate=0.05,
                time_to_expiration=1.0, option_type='put')
    market = BlackScholesCalculator().calculate_option_price(**args, volatility=0.23).option_price
    assert market < 30.0

    result = ImpliedVolatilityCalculator().calculate_implied_volatility(market_price=market, **args)

    assert result.converged
    assert result.implied_volatility == pytest.approx(0.23, abs=1e-5)


def test_european_vega_uses_same_discrete_dividend_adjustment_as_price():
    calculator = GreeksCalculator()
    pricing = BlackScholesCalculator()
    args = dict(
        stock_price=100.0,
        strike_price=105.0,
        risk_free_rate=0.04,
        time_to_expiration=0.75,
        volatility=0.31,
        option_type='call',
        dividend_yield=0.03,
        discrete_dividends=[(0.25, 2.0), (1.25, 5.0)],
    )

    vega = calculator.calculate_vega(**args, is_american=False)
    bump = 1e-5
    high = pricing.calculate_option_price(
        **{**args, 'volatility': args['volatility'] + bump},
    ).option_price
    low = pricing.calculate_option_price(
        **{**args, 'volatility': args['volatility'] - bump},
    ).option_price
    expected = (high - low) / (2 * bump) / 100.0

    assert vega == pytest.approx(expected, rel=1e-6, abs=1e-8)


def test_european_iv_uses_same_discrete_dividend_inputs_for_price_and_slope():
    args = dict(stock_price=100.0, strike_price=90.0, risk_free_rate=0.03,
                time_to_expiration=0.75, option_type='call', dividend_yield=0.04,
                discrete_dividends=[(0.25, 16.0), (1.25, 5.0)])
    market = BlackScholesCalculator().calculate_option_price(**args, volatility=0.31).option_price

    result = ImpliedVolatilityCalculator(max_iterations=4).calculate_implied_volatility(
        market_price=market, initial_guess=0.10, **args,
    )

    assert result.converged
    assert abs(result.price_difference) <= 0.0001
    assert result.implied_volatility == pytest.approx(0.31, abs=1e-5)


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


def test_module17_recovers_american_crr_iv_for_dividend_put():
    stock_price = 80.0
    strike_price = 100.0
    risk_free_rate = 0.05
    time_to_expiration = 45 / 365
    volatility = 0.34
    dividend_yield = 0.025

    market_price = AmericanOptionPricer().calculate_american_price(
        stock_price=stock_price,
        strike_price=strike_price,
        risk_free_rate=risk_free_rate,
        time_to_expiration=time_to_expiration,
        volatility=volatility,
        option_type='put',
        dividend_yield=dividend_yield,
        steps=400,
    ).american_price

    result = ImpliedVolatilityCalculator().calculate_implied_volatility(
        market_price=market_price,
        stock_price=stock_price,
        strike_price=strike_price,
        risk_free_rate=risk_free_rate,
        time_to_expiration=time_to_expiration,
        option_type='put',
        dividend_yield=dividend_yield,
        option_style='american',
        american_steps=400,
    )

    assert result.converged
    assert result.option_style == 'american'
    assert result.pricing_model == 'american_crr'
    assert abs(result.implied_volatility - volatility) < 0.01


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


def test_module22_analyzes_markprice_only_snapshot_chain():
    calc = OptimalStrikeCalculator()
    option_chain = {
        'calls': [
            {'strike': 95.0, 'markPrice': 7.6, 'bid': 0.0, 'ask': 0.0, 'volume': 0, 'openInterest': 0},
            {'strike': 100.0, 'markPrice': 4.2, 'bid': 0.0, 'ask': 0.0, 'volume': 0, 'openInterest': 0},
            {'strike': 105.0, 'markPrice': 2.1, 'bid': 0.0, 'ask': 0.0, 'volume': 0, 'openInterest': 0},
        ],
        'puts': [
            {'strike': 95.0, 'markPrice': 1.9, 'bid': 0.0, 'ask': 0.0, 'volume': 0, 'openInterest': 0},
            {'strike': 100.0, 'markPrice': 3.8, 'bid': 0.0, 'ask': 0.0, 'volume': 0, 'openInterest': 0},
            {'strike': 105.0, 'markPrice': 6.7, 'bid': 0.0, 'ask': 0.0, 'volume': 0, 'openInterest': 0},
        ],
    }

    result = calc.analyze_strikes(
        ticker='TQQQ',
        current_price=100.0,
        option_chain=option_chain,
        strategy_type='long_call',
        days_to_expiration=30,
        iv_rank=35.0,
        risk_free_rate=0.04,
        dividend_yield=0.0,
        discrete_dividends=None,
    )

    assert result['total_analyzed'] > 0
    assert result['best_strike'] > 0
    assert result['top_recommendations']


def test_module22_marks_ranking_outputs_as_heuristic_proxies():
    calc = OptimalStrikeCalculator()
    option_chain = {
        'calls': [
            {'strike': 95.0, 'markPrice': 7.6, 'bid': 0.0, 'ask': 0.0, 'volume': 0, 'openInterest': 0},
            {'strike': 100.0, 'markPrice': 4.2, 'bid': 0.0, 'ask': 0.0, 'volume': 0, 'openInterest': 0},
            {'strike': 105.0, 'markPrice': 2.1, 'bid': 0.0, 'ask': 0.0, 'volume': 0, 'openInterest': 0},
        ],
        'puts': [
            {'strike': 95.0, 'markPrice': 1.9, 'bid': 0.0, 'ask': 0.0, 'volume': 0, 'openInterest': 0},
            {'strike': 100.0, 'markPrice': 3.8, 'bid': 0.0, 'ask': 0.0, 'volume': 0, 'openInterest': 0},
            {'strike': 105.0, 'markPrice': 6.7, 'bid': 0.0, 'ask': 0.0, 'volume': 0, 'openInterest': 0},
        ],
    }

    result = calc.analyze_strikes(
        ticker='TQQQ',
        current_price=100.0,
        option_chain=option_chain,
        strategy_type='long_call',
        days_to_expiration=30,
        iv_rank=35.0,
        risk_free_rate=0.04,
        dividend_yield=0.0,
        discrete_dividends=None,
    )

    best = result['top_recommendations'][0]

    assert result['analysis_mode'] == 'heuristic_ranking'
    assert result['probability_model'] == 'uncalibrated_contractual_model_pop'
    assert result['expected_return_model'] == 'single_target_proxy'
    assert best['win_probability_method'] == 'uncalibrated_contractual_model_pop'
    assert 0.0 <= best['win_probability'] <= 1.0
    assert best['probability_calibrated'] is False
    assert best['delta_probability_proxy'] is not None
    assert best['expected_return_method'] == 'single_target_proxy'
    assert best['heuristic_notes']


def test_module22_analyzes_bid_ask_only_frozen_chain():
    calc = OptimalStrikeCalculator()
    option_chain = {
        'calls': [
            {'strike': 95.0, 'bid': 7.4, 'ask': 7.8, 'markPrice': 0.0, 'volume': 0, 'openInterest': 0},
            {'strike': 100.0, 'bid': 4.0, 'ask': 4.4, 'markPrice': 0.0, 'volume': 0, 'openInterest': 0},
            {'strike': 105.0, 'bid': 2.0, 'ask': 2.3, 'markPrice': 0.0, 'volume': 0, 'openInterest': 0},
        ],
        'puts': [
            {'strike': 95.0, 'bid': 1.7, 'ask': 2.0, 'markPrice': 0.0, 'volume': 0, 'openInterest': 0},
            {'strike': 100.0, 'bid': 3.6, 'ask': 4.0, 'markPrice': 0.0, 'volume': 0, 'openInterest': 0},
            {'strike': 105.0, 'bid': 6.4, 'ask': 6.8, 'markPrice': 0.0, 'volume': 0, 'openInterest': 0},
        ],
    }

    result = calc.analyze_strikes(
        ticker='TQQQ',
        current_price=100.0,
        option_chain=option_chain,
        strategy_type='short_put',
        days_to_expiration=30,
        iv_rank=35.0,
        risk_free_rate=0.04,
        dividend_yield=0.0,
        discrete_dividends=None,
    )

    assert result['total_analyzed'] > 0
    assert result['top_recommendations']
    assert result['top_recommendations'][0]['bid_ask_spread_pct'] > 0
