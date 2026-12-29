"""Property-based mathematical & dimensional invariant tests for option pricing modules.

Uses Hypothesis to hammer M1, M2, M15, AmericanOptionPricer, M16, M17, M19, M28,
M41, volatility_units, and ExpectedValueEngine across the full valid input domain.
"""

from __future__ import annotations

import math
import pandas as pd
import pytest
from hypothesis import HealthCheck, given, settings, strategies as st

from calculation_layer.american_option_pricer import AmericanOptionPricer
from calculation_layer.expected_value_engine import ExpectedValueEngine
from calculation_layer.module1_support_resistance import SupportResistanceCalculator
from calculation_layer.module2_fair_value import FairValueCalculator
from calculation_layer.module15_black_scholes import BlackScholesCalculator
from calculation_layer.module16_greeks import GreeksCalculator
from calculation_layer.module17_implied_volatility import ImpliedVolatilityCalculator
from calculation_layer.module19_put_call_parity import PutCallParityValidator
from calculation_layer.module28_position_calculator import PositionCalculator
from calculation_layer.module41_volatility_surface import VolatilitySurface
from calculation_layer.volatility_units import decimal_vol, strict_decimal_vol


BS = BlackScholesCalculator()
AM = AmericanOptionPricer()
GREEKS = GreeksCalculator()
IV_CALC = ImpliedVolatilityCalculator()
PARITY = PutCallParityValidator()
SR = SupportResistanceCalculator()
FV = FairValueCalculator()
EV = ExpectedValueEngine()

_SETTINGS = settings(
    max_examples=80,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)

spots = st.floats(min_value=5.0, max_value=1000.0, allow_nan=False, allow_infinity=False)
moneyness = st.floats(min_value=0.6, max_value=1.5, allow_nan=False, allow_infinity=False)
maturities = st.floats(min_value=0.05, max_value=2.0, allow_nan=False, allow_infinity=False)
rates = st.floats(min_value=0.0, max_value=0.12, allow_nan=False, allow_infinity=False)
div_yields = st.floats(min_value=0.0, max_value=0.08, allow_nan=False, allow_infinity=False)
vols = st.floats(min_value=0.08, max_value=1.80, allow_nan=False, allow_infinity=False)


def _strike_from(s: float, m: float) -> float:
    return round(max(1.0, s * m), 4)


@_SETTINGS
@given(s=spots, m=moneyness, t=maturities, r=rates, q=div_yields, sig=vols)
def test_bs_european_parity_and_no_arbitrage_bounds(s, m, t, r, q, sig):
    k = _strike_from(s, m)
    c = BS.calculate_option_price(s, k, r, t, sig, 'call', q, log_validation_warnings=False).option_price
    p = BS.calculate_option_price(s, k, r, t, sig, 'put', q, log_validation_warnings=False).option_price

    # Put-Call Parity identity
    expected = s * math.exp(-q * t) - k * math.exp(-r * t)
    assert math.isclose(c - p, expected, rel_tol=1e-7, abs_tol=1e-6)

    # No-arbitrage price bounds
    assert c >= max(0.0, expected) - 1e-6
    assert c <= s * math.exp(-q * t) + 1e-6
    assert p >= max(0.0, -expected) - 1e-6
    assert p <= k * math.exp(-r * t) + 1e-6


@_SETTINGS
@given(s=spots, m=moneyness, t=maturities, r=rates, q=div_yields, sig=vols)
def test_bs_monotonicity_in_vol_and_strike_convexity(s, m, t, r, q, sig):
    k = _strike_from(s, m)
    dk = max(0.5, k * 0.05)
    sig_hi = min(2.5, sig + 0.05)

    # Positive Vega: option value strictly non-decreasing in volatility
    c_lo = BS.calculate_option_price(s, k, r, t, sig, 'call', q, log_validation_warnings=False).option_price
    c_hi = BS.calculate_option_price(s, k, r, t, sig_hi, 'call', q, log_validation_warnings=False).option_price
    p_lo = BS.calculate_option_price(s, k, r, t, sig, 'put', q, log_validation_warnings=False).option_price
    p_hi = BS.calculate_option_price(s, k, r, t, sig_hi, 'put', q, log_validation_warnings=False).option_price
    assert c_hi >= c_lo - 1e-8
    assert p_hi >= p_lo - 1e-8

    # Butterfly convexity in strike: C(K-dk) - 2*C(K) + C(K+dk) >= 0
    if k - dk > 0.5:
        c_m = BS.calculate_option_price(s, k - dk, r, t, sig, 'call', q, log_validation_warnings=False).option_price
        c_p = BS.calculate_option_price(s, k + dk, r, t, sig, 'call', q, log_validation_warnings=False).option_price
        assert (c_m - 2.0 * c_lo + c_p) >= -1e-6


@_SETTINGS
@given(
    s=spots, m=moneyness, t=st.floats(min_value=0.15, max_value=1.5, allow_nan=False, allow_infinity=False),
    r=rates, sig=vols, div_frac=st.floats(min_value=0.001, max_value=0.06, allow_nan=False, allow_infinity=False),
    t_frac=st.floats(min_value=0.1, max_value=0.9, allow_nan=False, allow_infinity=False),
)
def test_bs_discrete_dividend_parity_and_greeks_fd(s, m, t, r, sig, div_frac, t_frac):
    k = _strike_from(s, m)
    div_amt = round(s * div_frac, 4)
    divs = [(t * t_frac, div_amt)]
    pv_d = div_amt * math.exp(-r * t * t_frac)

    c = BS.calculate_option_price(s, k, r, t, sig, 'call', 0.0, discrete_dividends=divs, log_validation_warnings=False).option_price
    p = BS.calculate_option_price(s, k, r, t, sig, 'put', 0.0, discrete_dividends=divs, log_validation_warnings=False).option_price
    assert math.isclose(c - p, s - pv_d - k * math.exp(-r * t), rel_tol=1e-7, abs_tol=1e-6)

    # Check calculate_all_greeks Rho matches central finite difference WITH discrete dividend d(PV(D))/dr
    dr = 1e-4
    for opt_type in ('call', 'put'):
        g_all = GREEKS.calculate_all_greeks(s, k, r, t, sig, opt_type, 0.0, discrete_dividends=divs, is_american=False)
        r_lo = max(0.0, r - dr)
        r_hi = r + dr
        p_lo = BS.calculate_option_price(s, k, r_lo, t, sig, opt_type, 0.0, discrete_dividends=divs, log_validation_warnings=False).option_price
        p_hi = BS.calculate_option_price(s, k, r_hi, t, sig, opt_type, 0.0, discrete_dividends=divs, log_validation_warnings=False).option_price
        rho_fd = ((p_hi - p_lo) / (r_hi - r_lo)) / 100.0
        assert math.isclose(g_all.rho, rho_fd, rel_tol=2e-3, abs_tol=1e-3), (
            f"opt={opt_type} S={s} K={k} T={t} r={r} sig={sig} divs={divs}: all_rho={g_all.rho} vs fd={rho_fd}"
        )


@_SETTINGS
@given(s=spots, m=moneyness, t=maturities, r=rates, q=div_yields, sig=vols)
def test_bs_greeks_identities_and_finite_differences(s, m, t, r, q, sig):
    k = _strike_from(s, m)
    gc = GREEKS.calculate_all_greeks(s, k, r, t, sig, 'call', q, is_american=False)
    gp = GREEKS.calculate_all_greeks(s, k, r, t, sig, 'put', q, is_american=False)
    eq = math.exp(-q * t)

    # Bounds & parity identities
    assert -1e-7 <= gc.delta <= eq + 1e-7
    assert -eq - 1e-7 <= gp.delta <= 1e-7
    assert math.isclose(gc.delta - gp.delta, eq, rel_tol=1e-6, abs_tol=1e-6)
    assert gc.gamma >= -1e-9 and math.isclose(gc.gamma, gp.gamma, rel_tol=1e-6, abs_tol=1e-7)
    assert gc.vega >= -1e-9 and math.isclose(gc.vega, gp.vega, rel_tol=1e-6, abs_tol=1e-6)

    # Finite-difference checks for Delta, Gamma, Vega, Theta (per calendar day)
    ds = max(1e-3, s * 1e-3)
    dv = 1e-3
    dt = min(1e-4, t * 0.1)

    c_up = BS.calculate_option_price(s + ds, k, r, t, sig, 'call', q, log_validation_warnings=False).option_price
    c_dn = BS.calculate_option_price(s - ds, k, r, t, sig, 'call', q, log_validation_warnings=False).option_price
    c_0 = BS.calculate_option_price(s, k, r, t, sig, 'call', q, log_validation_warnings=False).option_price
    assert math.isclose(gc.delta, (c_up - c_dn) / (2 * ds), rel_tol=2e-3, abs_tol=2e-3)
    assert math.isclose(gc.gamma, (c_up - 2 * c_0 + c_dn) / (ds * ds), rel_tol=1e-2, abs_tol=2e-3)

    cv_up = BS.calculate_option_price(s, k, r, t, sig + dv, 'call', q, log_validation_warnings=False).option_price
    cv_dn = BS.calculate_option_price(s, k, r, t, sig - dv, 'call', q, log_validation_warnings=False).option_price
    assert math.isclose(gc.vega, (cv_up - cv_dn) / (2 * dv) / 100.0, rel_tol=2e-3, abs_tol=2e-3)

    ct_shorter = BS.calculate_option_price(s, k, r, t - dt, sig, 'call', q, log_validation_warnings=False).option_price
    ct_longer = BS.calculate_option_price(s, k, r, t + dt, sig, 'call', q, log_validation_warnings=False).option_price
    theta_fd_per_cal_day = ((ct_shorter - ct_longer) / (2 * dt)) / 365.0
    assert math.isclose(gc.theta, theta_fd_per_cal_day, rel_tol=5e-3, abs_tol=2e-3)


@settings(max_examples=35, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(s=spots, m=moneyness, t=st.floats(min_value=0.1, max_value=1.5, allow_nan=False, allow_infinity=False), r=rates, q=div_yields, sig=vols)
def test_american_dominates_european_and_satisfies_hull_parity_bounds(s, m, t, r, q, sig):
    k = _strike_from(s, m)
    ec = BS.calculate_option_price(s, k, r, t, sig, 'call', q, log_validation_warnings=False).option_price
    ep = BS.calculate_option_price(s, k, r, t, sig, 'put', q, log_validation_warnings=False).option_price
    ac = AM.calculate_american_price(s, k, r, t, sig, 'call', q, steps=200).american_price
    ap = AM.calculate_american_price(s, k, r, t, sig, 'put', q, steps=200).american_price

    # Early exercise premium cannot be negative (allow tiny CRR discretization tol)
    tol = max(0.05, s * 0.003)
    assert ac >= ec - tol
    assert ap >= ep - tol

    # Hull American parity inequality: S*e^{-qT} - K <= C_A - P_A <= S - K*e^{-rT}
    res = PARITY.validate_parity(
        call_price=ac, put_price=ap, stock_price=s, strike_price=k,
        risk_free_rate=r, time_to_expiration=t, dividend_yield=q,
        transaction_cost=tol, is_american=True,
    )
    assert not res.parity_deviation_detected, f"Hull American parity failed: {res}"


@settings(max_examples=50, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    s=spots, m=st.floats(min_value=0.75, max_value=1.30, allow_nan=False, allow_infinity=False),
    t=st.floats(min_value=0.1, max_value=1.5, allow_nan=False, allow_infinity=False),
    r=rates, q=div_yields, sig=st.floats(min_value=0.10, max_value=1.50, allow_nan=False, allow_infinity=False),
    opt_type=st.sampled_from(['call', 'put']),
)
def test_iv_solver_roundtrip_european(s, m, t, r, q, sig, opt_type):
    k = _strike_from(s, m)
    px = BS.calculate_option_price(s, k, r, t, sig, opt_type, q, log_validation_warnings=False).option_price
    # Skip deep-near-intrinsic quotes where Vega is negligible (< 1e-4)
    if px <= max(0.05, abs(s * math.exp(-q * t) - k * math.exp(-r * t)) + 0.02):
        return
    iv_res = IV_CALC.calculate_implied_volatility(
        market_price=px, stock_price=s, strike_price=k, risk_free_rate=r,
        time_to_expiration=t, option_type=opt_type, dividend_yield=q, option_style='european',
    )
    assert iv_res.converged and iv_res.implied_volatility is not None
    reprice = BS.calculate_option_price(
        s, k, r, t, iv_res.implied_volatility, opt_type, q, log_validation_warnings=False
    ).option_price
    assert math.isclose(reprice, px, rel_tol=1e-3, abs_tol=1e-2)


@_SETTINGS
@given(
    s=spots, m=st.floats(min_value=0.80, max_value=1.25, allow_nan=False, allow_infinity=False),
    dte=st.integers(min_value=14, max_value=180), r=rates, q=div_yields,
    sig=st.floats(min_value=0.15, max_value=1.00, allow_nan=False, allow_infinity=False),
    opt_type=st.sampled_from(['call', 'put']),
)
def test_ev_engine_long_short_zero_sum_at_same_mid_price(s, m, dte, r, q, sig, opt_type):
    k = _strike_from(s, m)
    t = dte / 365.0
    prem = max(0.25, BS.calculate_option_price(s, k, r, t, sig, opt_type, q, log_validation_warnings=False).option_price)
    long_strat = 'long_call' if opt_type == 'call' else 'long_put'
    short_strat = 'short_call' if opt_type == 'call' else 'short_put'
    common = dict(
        current_price=s, strike=k, premium=prem, option_type=opt_type,
        days_to_expiration=dte, annualized_volatility=sig, direction_bias='neutral',
        contract_multiplier=100, contractual_only=True, risk_free_rate=r, dividend_yield=q,
        time_to_expiration_years=t,
    )
    el = EV.evaluate_option_trade(strategy_type=long_strat, **common)
    es = EV.evaluate_option_trade(strategy_type=short_strat, **common)
    assert el['status'] == 'available' and es['status'] == 'available'
    assert 0.0 <= el['probability_of_profit'] <= 1.0
    assert 0.0 <= es['probability_of_profit'] <= 1.0
    # Zero-sum identity: EV(long) + EV(short) == 0 at identical entry premium
    assert abs(el['expected_value_per_contract'] + es['expected_value_per_contract']) <= 0.05


@_SETTINGS
@given(s=spots, iv_pct=st.floats(min_value=5.0, max_value=450.0, allow_nan=False, allow_infinity=False), days=st.integers(min_value=1, max_value=365))
def test_m1_support_resistance_invariants(s, iv_pct, days):
    r1 = SR.calculate(s, iv_pct, days, z_score=1.0, is_calendar_days=True)
    rm = SR.calculate_multi_confidence(s, iv_pct, days, is_calendar_days=True)
    assert r1.support_level < s
    assert r1.support_level < r1.resistance_level
    # Under zero-drift lognormal, S*exp(-0.5*sigma^2*T + sigma*sqrt(T)) > S iff sigma*sqrt(T) < 2.0
    sigma_sqrt_t = (iv_pct / 100.0) * math.sqrt(days / 365.0)
    if sigma_sqrt_t < 1.99:
        assert s < r1.resistance_level
    assert math.isclose(r1.support_level, rm['results']['68%']['support'], rel_tol=1e-3, abs_tol=0.02)
    assert math.isclose(r1.resistance_level, rm['results']['68%']['resistance'], rel_tol=1e-3, abs_tol=0.02)
    assert rm['results']['95%']['support'] <= rm['results']['68%']['support']
    assert rm['results']['95%']['resistance'] >= rm['results']['68%']['resistance']


@_SETTINGS
@given(
    s=spots, r_pct=st.floats(min_value=0.0, max_value=12.0, allow_nan=False, allow_infinity=False),
    dte=st.integers(min_value=1, max_value=365),
    div=st.floats(min_value=0.0, max_value=5.0, allow_nan=False, allow_infinity=False),
)
def test_m2_forward_price_matches_cost_of_carry(s, r_pct, dte, div):
    t = dte / 365.0
    res = FV.calculate(
        stock_price=s, risk_free_rate=r_pct, days_to_expiration=dte,
        expected_dividend=div, time_to_expiration_years=t,
    )
    expected = s * math.exp((r_pct / 100.0) * t) - div
    assert math.isclose(res.fair_value, expected, rel_tol=1e-4, abs_tol=0.02)


@_SETTINGS
@given(
    s=spots, sig=st.floats(min_value=0.10, max_value=1.20, allow_nan=False, allow_infinity=False),
    slip=st.floats(min_value=0.01, max_value=0.25, allow_nan=False, allow_infinity=False),
    strat=st.sampled_from(['long_call', 'long_put', 'short_call', 'short_put']),
)
def test_m28_tp_sl_slippage_strictly_reduces_pnl(s, sig, slip, strat):
    opt = 'call' if strat.endswith('call') else 'put'
    target = s * 1.1
    base = PositionCalculator.translate_underlying_tp_sl_to_option_premium(
        strike=s, option_type=opt, strategy_type=strat, entry_premium=max(0.5, s * 0.05),
        remaining_days_at_exit=20.0, implied_volatility=sig, underlying_target_price=target,
        exit_slippage_pct=0.0,
    )
    slipped = PositionCalculator.translate_underlying_tp_sl_to_option_premium(
        strike=s, option_type=opt, strategy_type=strat, entry_premium=max(0.5, s * 0.05),
        remaining_days_at_exit=20.0, implied_volatility=sig, underlying_target_price=target,
        exit_slippage_pct=slip,
    )
    assert base['status'] == 'available' and slipped['status'] == 'available'
    est = base['take_profit']['estimated_option_premium']
    assert slipped['take_profit']['pnl_per_share'] <= base['take_profit']['pnl_per_share']
    if est >= 0.01:
        assert slipped['take_profit']['pnl_per_share'] < base['take_profit']['pnl_per_share']


def test_m41_total_variance_node_exactness_and_calendar_arbitrage_detection():
    df = pd.DataFrame({
        'strike': [90, 100, 110, 90, 100, 110],
        'dte': [30, 30, 30, 60, 60, 60],
        'implied_volatility': [0.25, 0.22, 0.24, 0.24, 0.21, 0.23],
    })
    surf = VolatilitySurface()
    assert surf.fit_surface(df, 100.0)
    assert math.isclose(surf.get_iv(100.0, 30.0, 100.0), 0.22, abs_tol=1e-4)
    assert math.isclose(surf.get_iv(100.0, 60.0, 100.0), 0.21, abs_tol=1e-4)
    assert surf.check_no_arbitrage()['calendar_violations'] == 0

    # Force a true calendar arbitrage (total variance DROPS from 30d to 60d)
    df_arb = pd.DataFrame({
        'strike': [90, 100, 110, 90, 100, 110],
        'dte': [30, 30, 30, 60, 60, 60],
        'implied_volatility': [0.40, 0.40, 0.40, 0.15, 0.15, 0.15],
    })
    assert surf.fit_surface(df_arb, 100.0)
    assert surf.check_no_arbitrage()['calendar_violations'] >= 1


def test_dimensional_unit_guards_reject_booleans_and_enforce_explicit_unit():
    assert decimal_vol(True) is None
    assert decimal_vol(False) is None
    assert strict_decimal_vol(1.25, unit='decimal') == pytest.approx(1.25)
    assert strict_decimal_vol(1.25, unit='percent') == pytest.approx(0.0125)
    with pytest.raises(ValueError):
        strict_decimal_vol(0.30, unit='unknown')


# ---------------------------------------------------------------------------
# Phase 0 Audit-V4 Hypothesis Invariants (Parity r<0, Short Sign, BP<=0, Theta)
# ---------------------------------------------------------------------------
@given(
    s=st.floats(min_value=25.0, max_value=300.0),
    k=st.floats(min_value=25.0, max_value=300.0),
    t=st.floats(min_value=0.05, max_value=2.0),
    r=st.floats(min_value=-0.05, max_value=0.08),
    sig=st.floats(min_value=0.10, max_value=0.80),
)
@settings(max_examples=40, deadline=None)
def test_american_parity_bounds_never_invert_across_positive_and_negative_rates(s, k, t, r, sig):
    pricer = AmericanOptionPricer()
    validator = PutCallParityValidator()
    c = pricer.price_binomial_tree(s, k, t, r, sig, option_type='call', steps=120)[0]
    p = pricer.price_binomial_tree(s, k, t, r, sig, option_type='put', steps=120)[0]
    res = validator.validate_parity(
        call_price=c, put_price=p, stock_price=s, strike_price=k,
        risk_free_rate=r, time_to_expiration=t, is_american=True,
    )
    assert res.lower_bound <= res.upper_bound + 1e-12
    assert abs(res.deviation) <= 0.05


@given(
    delta=st.floats(min_value=-0.95, max_value=0.95),
    qty=st.integers(min_value=1, max_value=10),
)
@settings(max_examples=40, deadline=None)
def test_portfolio_short_vs_long_candidate_delta_sign_symmetry(delta, qty):
    from calculation_layer.portfolio_risk_evaluator import evaluate_portfolio_risk
    long_res = evaluate_portfolio_risk(
        [],
        {'strategy': 'long_put', 'strike': 100.0, 'quantity': qty, 'multiplier': 100, 'currency': 'USD', 'greeks': {'delta': delta}},
    )
    short_res = evaluate_portfolio_risk(
        [],
        {'strategy': 'short_put', 'strike': 100.0, 'quantity': qty, 'multiplier': 100, 'currency': 'USD', 'greeks': {'delta': delta}},
    )
    assert short_res['after']['delta'] == pytest.approx(-long_res['after']['delta'], abs=1e-9)


@given(
    bp=st.floats(min_value=-50000.0, max_value=0.0),
    prem=st.floats(min_value=0.10, max_value=20.0),
)
@settings(max_examples=40, deadline=None)
def test_m28_non_positive_buying_power_always_fail_closed(bp, prem):
    calc = PositionCalculator(total_capital=100000.0, currency='USD')
    res = calc.calculate_position(option_premium=prem, available_buying_power=bp, contract_multiplier=100)
    assert res['position_recommendation']['recommended_contracts'] == 0
    assert res['position_recommendation']['max_contracts'] == 0
    assert res['reason'] == 'insufficient_buying_power'


# ---------------------------------------------------------------------------
# Phase 2 Hypothesis Invariants (Borrow-Rate Parity & Gatheral SVI g(k) >= 0)
# ---------------------------------------------------------------------------
@given(
    s=st.floats(min_value=20.0, max_value=400.0),
    k=st.floats(min_value=20.0, max_value=400.0),
    t=st.floats(min_value=0.05, max_value=2.0),
    r=st.floats(min_value=-0.03, max_value=0.08),
    q=st.floats(min_value=0.0, max_value=0.06),
    b=st.floats(min_value=0.0, max_value=0.40),
    sig=st.floats(min_value=0.10, max_value=0.90),
)
@settings(max_examples=50, deadline=None)
def test_phase2_european_put_call_parity_with_borrow_rate(s, k, t, r, q, b, sig):
    c = BS.calculate_option_price(s, k, r, t, sig, 'call', dividend_yield=q, borrow_rate=b, log_validation_warnings=False)
    p = BS.calculate_option_price(s, k, r, t, sig, 'put', dividend_yield=q, borrow_rate=b, log_validation_warnings=False)
    res = PutCallParityValidator().validate_parity(
        call_price=c.option_price, put_price=p.option_price,
        stock_price=s, strike_price=k, risk_free_rate=r, time_to_expiration=t,
        dividend_yield=q, borrow_rate=b, is_american=False,
    )
    assert abs(res.deviation) <= 1e-3


@given(
    a=st.floats(min_value=0.005, max_value=0.12),
    b=st.floats(min_value=0.01, max_value=0.25),
    rho=st.floats(min_value=-0.75, max_value=0.75),
    sigma=st.floats(min_value=0.10, max_value=0.60),
)
@settings(max_examples=50, deadline=None)
def test_phase2_svi_gatheral_g_non_negative_and_positive_total_variance(a, b, rho, sigma):
    import numpy as np
    params = {"a": a, "b": b, "rho": rho, "m": 0.0, "sigma": sigma}
    ks = np.linspace(-0.35, 0.35, 41)
    ws = VolatilitySurface.evaluate_svi_total_variance(ks, params)
    gs = VolatilitySurface.gatheral_g_function(ks, params)
    assert np.all(ws > 0.0)
    # Valid moderate SVI slices with Roger Lee slope b*(1+|rho|) < 0.5 satisfy g(k) >= 0
    if b * (1.0 + abs(rho)) <= 0.5:
        assert float(np.min(gs)) >= -1e-4


