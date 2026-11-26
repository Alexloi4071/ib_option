import math

import pytest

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
