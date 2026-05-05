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
    assert result['probability_model'] == 'delta_proxy'
    assert result['expected_return_model'] == 'single_target_proxy'
    assert best['win_probability_method'] == 'delta_proxy'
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
