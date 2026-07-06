import pytest

from calculation_layer.volatility_units import (
    decimal_field_to_percent,
    decimal_vol,
    percent_field_to_decimal,
    percent_vol,
)


def test_generic_decimal_vol_preserves_high_iv_decimal_values():
    assert decimal_vol(0.30) == pytest.approx(0.30)
    assert decimal_vol(1.05) == pytest.approx(1.05)


def test_generic_decimal_vol_converts_large_percent_style_values():
    assert decimal_vol(30.0) == pytest.approx(0.30)
    assert decimal_vol(105.0) == pytest.approx(1.05)


def test_explicit_percent_field_always_converts_to_decimal():
    assert percent_field_to_decimal(30.0) == pytest.approx(0.30)
    assert percent_field_to_decimal(105.0) == pytest.approx(1.05)


def test_percent_vol_from_generic_and_explicit_decimal_inputs():
    assert percent_vol(0.30) == pytest.approx(30.0)
    assert percent_vol(1.05) == pytest.approx(105.0)
    assert percent_vol(30.0) == pytest.approx(30.0)
    assert decimal_field_to_percent(1.05) == pytest.approx(105.0)
