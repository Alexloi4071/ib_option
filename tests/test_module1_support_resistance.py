import math

import pytest
from scipy.stats import lognorm

from calculation_layer.module1_support_resistance import SupportResistanceCalculator


def test_explicit_year_fraction_uses_sqrt_t_without_252_scaling():
    calculator = SupportResistanceCalculator()
    time_years = 10 / 365

    result = calculator.calculate_multi_confidence(
        stock_price=100.0,
        implied_volatility=20.0,
        days_to_expiration=9,
        time_to_expiration_years=time_years,
        confidence_levels=['68%'],
    )

    expected_factor = math.sqrt(time_years)
    expected_move = 100.0 * 0.20 * expected_factor

    assert result['time_factor'] == pytest.approx(expected_factor, abs=0.0001)
    assert result['results']['68%']['price_move'] == pytest.approx(expected_move, abs=0.01)
    assert result['results']['68%']['move_percentage'] == pytest.approx(expected_move, abs=0.01)


def test_explicit_year_fraction_matches_single_and_multi_confidence_paths():
    calculator = SupportResistanceCalculator()
    explicit = calculator.calculate_multi_confidence(
        stock_price=100.0,
        implied_volatility=20.0,
        days_to_expiration=9,
        time_to_expiration_years=10 / 365,
        confidence_levels=['68%', '90%'],
    )
    single = calculator.calculate(
        stock_price=100.0,
        implied_volatility=20.0,
        days_to_expiration=9,
        z_score=1.0,
        time_to_expiration_years=10 / 365,
        is_calendar_days=False,
    )

    assert explicit['time_factor'] == pytest.approx(math.sqrt(10 / 365), abs=0.0001)
    assert explicit['results']['68%']['price_move'] == pytest.approx(single.price_move, abs=0.01)


def test_single_confidence_uses_explicit_year_fraction():
    calculator = SupportResistanceCalculator()
    result = calculator.calculate(
        stock_price=100.0,
        implied_volatility=20.0,
        days_to_expiration=9,
        z_score=1.0,
        time_to_expiration_years=10 / 365,
        is_calendar_days=False,
    )

    expected_move = 100.0 * 0.20 * math.sqrt(10 / 365)
    assert result.price_move == pytest.approx(expected_move, abs=0.0001)


@pytest.mark.parametrize('calendar_days,year_days', [(True, 365), (False, 252)])
def test_default_horizon_uses_the_same_basis_for_single_and_multi(calendar_days, year_days):
    calculator = SupportResistanceCalculator()
    single = calculator.calculate(100.0, 30.0, 37, is_calendar_days=calendar_days)
    multi = calculator.calculate_multi_confidence(
        100.0, 30.0, 37, confidence_levels=['68%'], is_calendar_days=calendar_days,
    )

    assert single.time_to_expiration_years == multi['time_to_expiration_years'] == 37 / year_days
    assert multi['results']['68%']['support'] == single.to_dict()['support_level']
    assert multi['results']['68%']['resistance'] == single.to_dict()['resistance_level']


def test_high_iv_bounds_match_lognormal_quantiles_and_keep_positive_support():
    calculator = SupportResistanceCalculator()
    result = calculator.calculate(100.0, 200.0, 365)
    distribution = lognorm(s=2, scale=100 * math.exp(-2))
    lower, upper = distribution.interval(math.erf(1 / math.sqrt(2)))
    multi = calculator.calculate_multi_confidence(100.0, 200.0, 365, confidence_levels=['68%'])

    assert result.support_level == pytest.approx(lower)
    assert result.resistance_level == pytest.approx(upper)
    assert 0 < result.support_level < result.resistance_level
    assert multi['results']['68%']['support'] == round(lower, 2)
    assert multi['results']['68%']['resistance'] == round(upper, 2)


def test_intraday_expiration_uses_positive_fraction_of_a_day_in_both_paths():
    calculator = SupportResistanceCalculator()
    years = 2 / (24 * 365)
    single = calculator.calculate(100.0, 30.0, 0, time_to_expiration_years=years)
    multi = calculator.calculate_multi_confidence(
        100.0, 30.0, 0, time_to_expiration_years=years, confidence_levels=['68%'],
    )

    assert multi['time_to_expiration_years'] == single.time_to_expiration_years == years
    assert multi['results']['68%']['support'] == single.to_dict()['support_level']
