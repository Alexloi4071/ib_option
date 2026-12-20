import math

import pytest

from calculation_layer.american_option_pricer import AmericanOptionPricer
from calculation_layer.module16_greeks import GreeksCalculator
from calculation_layer.module17_implied_volatility import ImpliedVolatilityCalculator
from calculation_layer.module2_fair_value import FairValueCalculator


def test_h12_american_theta_matches_crr_act365_no_252_scaling():
    pricer = AmericanOptionPricer()
    greeks_calc = GreeksCalculator()
    kwargs = dict(
        stock_price=100.0, strike_price=100.0, risk_free_rate=0.04,
        time_to_expiration=45.0 / 365.0, volatility=0.30, option_type="put",
        dividend_yield=0.01,
    )
    am_res = pricer.calculate_american_price(**kwargs, steps=500)
    single_theta = greeks_calc.calculate_theta(**kwargs, is_american=True)
    all_greeks = greeks_calc.calculate_all_greeks(**kwargs, is_american=True)

    # Must match CRR ACT/365 daily theta directly (NOT scaled by 252/365 = -31%).
    assert math.isclose(single_theta, am_res.theta, rel_tol=1e-9, abs_tol=1e-12)
    assert math.isclose(all_greeks.theta, am_res.theta, rel_tol=1e-9, abs_tol=1e-12)


def test_h12_fair_value_pv_vs_fv_dividend():
    calc = FairValueCalculator()
    s, r_pct, days, div = 100.0, 5.0, 365, 2.0
    fv_res = calc.calculate(
        stock_price=s, risk_free_rate=r_pct, days_to_expiration=days,
        expected_dividend=div, dividend_is_present_value=False,
    )
    pv_res = calc.calculate(
        stock_price=s, risk_free_rate=r_pct, days_to_expiration=days,
        expected_dividend=div, dividend_is_present_value=True,
    )
    expected_fv = s * math.exp(0.05) - div
    expected_pv = (s - div) * math.exp(0.05)
    assert math.isclose(fv_res.fair_value, expected_fv, abs_tol=1e-6)
    assert math.isclose(pv_res.fair_value, expected_pv, abs_tol=1e-6)
    assert pv_res.fair_value < fv_res.fair_value


def test_h12_extract_atm_iv_requires_explicit_unit():
    calc = ImpliedVolatilityCalculator()
    chain = {"calls": [{"strike": 100.0, "impliedVolatility": 25.0}]}
    # Ambiguous percent value under default decimal unit must return None (never silently / 100).
    assert calc.extract_atm_iv_from_chain(chain, 100.0, "call", iv_unit="decimal") is None
    with pytest.raises(ValueError):
        calc.extract_atm_iv_from_chain(chain, 100.0, "call", iv_unit="unknown")
    pct_res = calc.extract_atm_iv_from_chain(chain, 100.0, "call", iv_unit="percent")
    assert pct_res is not None
    assert math.isclose(pct_res.atm_iv, 0.25, abs_tol=1e-9)
