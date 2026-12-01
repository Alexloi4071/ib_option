import math

import pytest

from calculation_layer.module16_greeks import GreeksCalculator
from calculation_layer.module11_synthetic_stock import SyntheticStockCalculator
from calculation_layer.module19_put_call_parity import PutCallParityValidator
from calculation_layer.module22_optimal_strike import OptimalStrikeCalculator, StrikeAnalysis
from calculation_layer.model_benchmarks import reference_black_scholes


def test_self_calculated_greeks_publish_explicit_units():
    result = GreeksCalculator().calculate_all_greeks(
        stock_price=100,
        strike_price=100,
        risk_free_rate=0.05,
        time_to_expiration=30 / 365,
        volatility=0.25,
        option_type='call',
        is_american=False,
    ).to_dict()

    assert result['theta_unit'] == 'USD per trading day'
    assert result['theta_day_count_basis'] == '252 trading days'
    assert result['vega_unit'] == 'USD per volatility point'
    assert result['vega_basis'] == '1 volatility point'


def test_ibkr_theta_normalization_requires_verified_basis():
    with pytest.raises(ValueError, match='explicitly verified'):
        OptimalStrikeCalculator()._normalize_greeks(-0.10, 0.20, source='IBKR')


@pytest.mark.parametrize('basis,expected_theta', [
    ('252 trading days', -0.10 * 252 / 365),
    ('365 calendar days', -0.10),
])
def test_theta_normalization_keeps_daily_units_and_vega_points(basis, expected_theta):
    theta, vega = OptimalStrikeCalculator()._normalize_greeks(
        -0.10, 0.20, source='IBKR', theta_day_count_basis=basis,
    )
    assert theta == pytest.approx(expected_theta)
    assert vega == pytest.approx(0.20)


def test_analytic_greeks_convert_to_same_daily_point_units():
    theta, vega = OptimalStrikeCalculator()._normalize_greeks(-36.5, 20, source='BS')
    assert theta == pytest.approx(-0.10)
    assert vega == pytest.approx(0.20)


@pytest.mark.parametrize('kind', ['call', 'put'])
def test_module22_unverified_broker_theta_uses_independent_daily_model(kind):
    option = {
        'strike': 100, 'bid': 5, 'ask': 5.1, 'delta': .5 if kind == 'call' else -.5,
        'gamma': .01, 'theta': -999, 'vega': .2, 'implied_volatility_decimal': .25,
        'greeks_source': 'ibkr_snapshot',
        # Old saved rows included this label without provider evidence.
        'theta_day_count_basis': '252 trading days',
    }
    row = OptimalStrikeCalculator()._analyze_single_strike(
        'AAPL', option, kind, 100, 'long_' + kind, 60, None, None,
        risk_free_rate=.04, dividend_yield=.01, time_to_expiration_years=60/365,
    )
    assert row is not None
    step = 1e-5
    args = dict(stock_price=100, strike_price=100, risk_free_rate=.04,
                volatility=.25, dividend_yield=.01, option_type=kind)
    shorter = reference_black_scholes(**args, time_to_expiration=60/365-step)
    longer = reference_black_scholes(**args, time_to_expiration=60/365+step)
    expected_daily = (shorter-longer)/(2*step*365)
    assert row.theta == pytest.approx(expected_daily, rel=2e-6)
    assert row.raw_theta == -999
    assert row.vega == .2
    assert row.theta_source == 'local_black_scholes_theta_basis_fallback'
    assert row.greek_unit_warnings
    assert row.to_dict()['theta_unit'] == 'USD per calendar day'


def test_local_recalculated_greeks_share_same_daily_point_scale(monkeypatch):
    calc = OptimalStrikeCalculator()
    monkeypatch.setattr(calc, '_cached_greeks', lambda **kwargs: (.5, .01, -.10, .2, .03))
    row = calc._analyze_single_strike(
        'AAPL', {'strike': 100, 'bid': 5, 'ask': 5.1, 'implied_volatility_decimal': .25},
        'call', 100, 'long_call', 60, None, None,
    )
    assert row is not None
    assert row.theta == -.10
    assert row.vega == .2
    assert row.greeks_were_calculated is True
    assert row.theta_source == 'local_calculator_365_calendar_days'


@pytest.mark.parametrize('strategy', ['long_call', 'long_put'])
def test_terminal_payoff_proxy_does_not_charge_theta_again(strategy):
    kind = strategy.split('_')[1]
    score_inputs = []
    for theta in (-.1, -10):
        row = StrikeAnalysis(strike=100, option_type=kind, bid=4.9, ask=5,
                             delta=.5, theta=theta, vega=.2)
        score = OptimalStrikeCalculator()._calculate_risk_reward_score_v2(
            row, 100, strategy, 120 if kind == 'call' else 80, holding_days=30,
        )
        # Terminal intrinsic $20 minus $5 premium, or a loss of $5.
        assert row.expected_return == pytest.approx(.5*15-.5*5)
        assert row.theta_adjusted_return == row.expected_return
        assert row.theta_adjustment_applied is False
        score_inputs.append(score)
    assert score_inputs[0] == score_inputs[1]


def test_synthetic_stock_parity_uses_continuous_dividend_yield_exactly():
    calculator = SyntheticStockCalculator()
    result = calculator.calculate_with_dividend_yield(
        strike_price=100.0,
        call_premium=8.0,
        put_premium=5.0,
        current_stock_price=104.0,
        risk_free_rate=0.04,
        time_to_expiration=0.5,
        dividend_yield=0.02,
        calculation_date='2026-01-01',
    )

    expected = (8.0 - 5.0 + 100.0 * math.exp(-0.04 * 0.5)) * math.exp(0.02 * 0.5)
    assert result.synthetic_price == pytest.approx(expected)
    assert result.dividend_yield == pytest.approx(0.02)
    assert result.dividend_model == 'continuous_yield'
    assert result.parity_deviation_detected is True
    assert result.arbitrage_opportunity is False
    assert result.to_dict()['dividend_model'] == 'continuous_yield'


def test_synthetic_stock_parity_adds_present_value_of_cash_dividends():
    result = SyntheticStockCalculator().calculate(
        strike_price=100.0,
        call_premium=8.0,
        put_premium=5.0,
        current_stock_price=103.0,
        risk_free_rate=0.04,
        time_to_expiration=0.5,
        expected_dividend=1.0,
        dividend_time=0.25,
        calculation_date='2026-01-01',
    )

    expected = 8.0 - 5.0 + 100.0 * math.exp(-0.04 * 0.5) + math.exp(-0.04 * 0.25)
    assert result.synthetic_price == pytest.approx(expected)
    assert result.arbitrage_opportunity is False


def test_synthetic_stock_rejects_percentage_scale_dividend_yield():
    with pytest.raises(ValueError, match='decimal ratio'):
        SyntheticStockCalculator().calculate_with_dividend_yield(
            strike_price=100.0,
            call_premium=8.0,
            put_premium=5.0,
            current_stock_price=103.0,
            risk_free_rate=0.04,
            time_to_expiration=0.5,
            dividend_yield=2.0,
        )


def test_put_call_parity_deviation_is_not_reported_as_executable_arbitrage():
    result = PutCallParityValidator().validate_parity(
        call_price=8.0,
        put_price=5.0,
        stock_price=100.0,
        strike_price=100.0,
        risk_free_rate=0.04,
        time_to_expiration=0.5,
        transaction_cost=0.005,
        calculation_date='2026-01-01',
    ).to_dict()

    expected_deviation = 8.0 - 5.0 - (100.0 - 100.0 * math.exp(-0.04 * 0.5))
    assert result['parity_deviation_detected'] is True
    assert result['arbitrage_opportunity'] is True
    assert result['execution_verified'] is False
    assert result['price_basis'] == 'last_price_parity_screen'
    assert result['theoretical_profit'] == pytest.approx(round(abs(expected_deviation), 4))
    assert result['estimated_edge_after_assumed_costs'] == pytest.approx(round(abs(expected_deviation) - 0.5, 4))


@pytest.mark.parametrize("call_price", [5.0, 5.5, 4.5])
def test_put_call_parity_within_cost_tolerance_has_no_theoretical_profit(call_price):
    result = PutCallParityValidator().validate_parity(
        call_price=call_price,
        put_price=5.0,
        stock_price=100.0,
        strike_price=100.0,
        risk_free_rate=0.0,
        time_to_expiration=0.5,
        transaction_cost=0.005,
    ).to_dict()

    assert result['parity_deviation_detected'] is False
    assert result['arbitrage_opportunity'] is False
    assert result['theoretical_profit'] == 0.0
    assert result['estimated_edge_after_assumed_costs'] == 0.0


def test_put_call_parity_rejects_negative_cost_threshold():
    with pytest.raises(ValueError, match='transaction_cost'):
        PutCallParityValidator().validate_parity(
            call_price=8.0,
            put_price=5.0,
            stock_price=100.0,
            strike_price=100.0,
            risk_free_rate=0.04,
            time_to_expiration=0.5,
            transaction_cost=-0.01,
        )
