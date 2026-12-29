"""Phase 2 (Pricing with Borrow Rate, SVI/PCHIP Surface + RND, M47 Forward Variance, M42 HAR-RV/GARCH VRP) tests."""

from __future__ import annotations

import math
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from calculation_layer.american_option_pricer import AmericanOptionPricer
from calculation_layer.event_volatility_context import (
    build_event_volatility_context,
    extract_forward_variance_event_jump,
)
from calculation_layer.expected_value_engine import ExpectedValueEngine
from calculation_layer.module15_black_scholes import BlackScholesCalculator
from calculation_layer.module16_greeks import GreeksCalculator
from calculation_layer.module19_put_call_parity import PutCallParityValidator
from calculation_layer.module22_optimal_strike import OptimalStrikeCalculator
from calculation_layer.module25_volatility_smile import VolatilitySmileAnalyzer
from calculation_layer.module29_short_option_analysis import ShortOptionAnalyzer
from calculation_layer.module2_fair_value import FairValueCalculator
from calculation_layer.module3_arbitrage_spread import ArbitrageSpreadCalculator
from calculation_layer.module41_volatility_surface import VolatilitySurface
from calculation_layer.module42_volatility_forecast import VolatilityForecastEnsemble
from calculation_layer.module47_event_vol_crush import EventVolCrushAnalyzer
from calculation_layer.module_0dte_filter import ZeroDTEFilter


# ---------------------------------------------------------------------------
# 1. Borrow Rate Propagation, Cross Greeks, Shadow Delta & Natenberg Separation
# ---------------------------------------------------------------------------
def test_borrow_rate_propagates_across_bs_crr_parity_and_ev():
    bs = BlackScholesCalculator()
    am = AmericanOptionPricer()
    parity = PutCallParityValidator()
    greeks = GreeksCalculator()

    S, K, r, q, b, T, sigma = 100.0, 100.0, 0.05, 0.01, 0.15, 0.5, 0.30
    c0 = bs.calculate_option_price(S, K, r, T, sigma, "call", dividend_yield=q, borrow_rate=0.0)
    cb = bs.calculate_option_price(S, K, r, T, sigma, "call", dividend_yield=q, borrow_rate=b)
    pb = bs.calculate_option_price(S, K, r, T, sigma, "put", dividend_yield=q, borrow_rate=b)

    # Higher borrow rate lowers forward -> lowers call, raises put
    assert cb.option_price < c0.option_price
    assert pb.option_price > cb.option_price

    # European parity with borrow rate holds to machine precision
    p_res = parity.validate_parity(
        call_price=cb.option_price,
        put_price=pb.option_price,
        stock_price=S,
        strike_price=K,
        risk_free_rate=r,
        time_to_expiration=T,
        dividend_yield=q,
        borrow_rate=b,
        is_american=False,
    )
    assert math.isclose(p_res.deviation, 0.0, abs_tol=1e-4)

    # American CRR with borrow rate >= European BS with borrow rate
    am_call = am.calculate_american_price(S, K, r, T, sigma, "call", dividend_yield=q, borrow_rate=b)
    am_put = am.calculate_american_price(S, K, r, T, sigma, "put", dividend_yield=q, borrow_rate=b)
    assert am_call.american_price >= cb.option_price - 1e-6
    assert am_put.american_price >= pb.option_price - 1e-6
    assert am_call.borrow_rate == pytest.approx(b)

    # Natenberg explicit separation (ADD-04): Delta != N(d2) != POP
    g_res = greeks.calculate_all_greeks(
        S, K, r, T, sigma, option_type="call", dividend_yield=q, borrow_rate=0.0, is_american=False
    )
    assert g_res.risk_neutral_itm_probability is not None
    assert g_res.vanna is not None and g_res.volga is not None and g_res.charm is not None
    assert g_res.delta != pytest.approx(g_res.risk_neutral_itm_probability, abs=1e-3)

    # Shadow Delta dimensional accuracy: Delta + (Vega * 100) * (d_sigma_dec / dS)
    shadow = GreeksCalculator.calculate_shadow_delta(delta=0.50, vega=0.20, d_iv_decimal_per_dollar=-0.005)
    assert shadow == pytest.approx(0.40, abs=1e-9)

    # Cross-Greek validation rejects NaN / bool
    with pytest.raises(ValueError):
        greeks.calculate_vanna(float("nan"), K, r, T, sigma)
    with pytest.raises(ValueError):
        greeks.calculate_charm(S, K, r, T, sigma, option_type="call", borrow_rate=True)

    # EV engine carries borrow_rate and exposes Natenberg probability_semantics
    ev = ExpectedValueEngine(contract_multiplier=100).evaluate_option_trade(
        current_price=S,
        strike=K,
        premium=cb.option_price,
        option_type="call",
        strategy_type="long_call",
        days_to_expiration=182,
        time_to_expiration_years=T,
        annualized_volatility=sigma,
        contractual_only=True,
        risk_free_rate=r,
        dividend_yield=q,
        borrow_rate=b,
    )
    assert ev["status"] == "available"
    assert ev["borrow_rate"] == pytest.approx(b)
    assert ev["probability_semantics"]["pop_status"] == "uncalibrated_model_estimate"
    assert ev["probability_semantics"]["risk_neutral_itm_prob_nd2"] is not None
    assert ev["probability_semantics"]["hedge_delta"] is not None


def test_m22_cached_greeks_forwards_discrete_dividends_and_borrow_rate():
    calc = OptimalStrikeCalculator()
    g_no_div = calc._cached_greeks("VZ", 50.0, 50.0, 0.045, 0.5, 0.25, "call", 0.0, None, 0.0, True)
    g_with_div = calc._cached_greeks("VZ", 50.0, 50.0, 0.045, 0.5, 0.25, "call", 0.0, [(0.2, 2.0)], 0.10, True)
    # Discrete dividend + borrow rate must materially reduce call Delta (not hit stale no-div cache!)
    assert g_with_div[0] < g_no_div[0] - 0.03


# ---------------------------------------------------------------------------
# 2. M29 Ex-Dividend Early-Exercise Arbitrage (H-13) & 0DTE Pin Risk (H-15)
# ---------------------------------------------------------------------------
def test_m29_triggers_critical_exdiv_assignment_risk_on_arbitrage_condition():
    analyzer = ShortOptionAnalyzer()
    # Deep ITM Call K=90, S=100, D=$1.50 tomorrow, put_price=$0.10, r=5%, T=10d
    # Threshold = 0.10 + 90*(1 - exp(-0.05 * 9/365)) ≈ 0.211 < 1.50 -> CRITICAL
    res_crit = analyzer.analyze_short_call(
        stock_price=100.0,
        strike_price=90.0,
        premium=10.15,
        days_to_expiration=10,
        delta=0.95,
        theta=-0.02,
        iv=0.25,
        contract_multiplier=100,
        option_style="american",
        underlying_type="equity",
        ex_dividend_date="2026-06-11",
        valuation_date="2026-06-10",
        dividend_amount=1.50,
        corresponding_put_price=0.10,
        risk_free_rate=0.05,
    )
    ar = res_crit["risk_profile"]["assignment_risk"]
    assert ar["critical_exdiv_assignment_risk"] is True
    assert "CRITICAL_EXDIV_ASSIGNMENT_RISK" in ar["warnings"]
    assert ar["ex_dividend_risk"] == "Critical"

    # Small dividend D=$0.05 < threshold -> NOT critical
    res_safe = analyzer.analyze_short_call(
        stock_price=100.0,
        strike_price=90.0,
        premium=10.50,
        days_to_expiration=10,
        delta=0.92,
        theta=-0.02,
        iv=0.25,
        contract_multiplier=100,
        option_style="american",
        underlying_type="equity",
        ex_dividend_date="2026-06-11",
        valuation_date="2026-06-10",
        dividend_amount=0.05,
        corresponding_put_price=0.50,
        risk_free_rate=0.05,
    )
    assert res_safe["risk_profile"]["assignment_risk"]["critical_exdiv_assignment_risk"] is False


def test_0dte_filter_expired_premarket_conflict_and_pin_risk():
    f = ZeroDTEFilter()
    import pytz
    from datetime import datetime
    today_et = datetime.now(pytz.timezone("America/New_York")).date()
    expired_str = (today_et - timedelta(days=3)).strftime("%Y-%m-%d")
    today_str = today_et.strftime("%Y-%m-%d")
    next_str = (today_et + timedelta(days=1)).strftime("%Y-%m-%d")

    # Pre-market hour=7 should NOT recommend 0DTE and should mark expired contract as avoid
    res_pre = f.analyze("SPY", 500.0, [expired_str, today_str, next_str], current_hour_et=7)
    assert res_pre.time_period == "pre_market"
    exp_map = {e.expiration: e for e in res_pre.expirations_assessed}
    assert exp_map[expired_str].is_expired is True
    assert exp_map[expired_str].suitability == "avoid"
    assert res_pre.recommended_expiry == next_str

    # Afternoon 15:00 ET with conflicting signals must NOT treat as strong signal (recommends 1DTE -> no 0DTE pin risk)
    res_conflict = f.analyze(
        "SPY",
        500.0,
        [today_str, next_str],
        vwap_signal="bullish",
        orb_signal="long_put",
        current_hour_et=15,
        target_strike=501.0,
    )
    assert res_conflict.combined_signal == "conflicting"
    assert res_conflict.recommended_expiry == next_str
    assert res_conflict.pin_risk_active is False

    # Afternoon 15:00 ET with aligned strong signal selecting 0DTE near ATM -> triggers Pin Risk
    res_pin = f.analyze(
        "SPY",
        500.0,
        [today_str, next_str],
        vwap_signal="bullish",
        orb_signal="long_call",
        current_hour_et=15,
        target_strike=501.0,
    )
    assert res_pin.recommended_dte == 0
    assert res_pin.pin_risk_active is True
    assert res_pin.pin_risk_warning == "PIN_RISK_CLOSE_BEFORE_1545_ET"


# ---------------------------------------------------------------------------
# 3. M41 PCHIP + SVI Surface + Gatheral g(k) >= 0 + RND + M25/M2/M3 Fixes
# ---------------------------------------------------------------------------
def test_m41_svi_surface_gatheral_no_arbitrage_and_implied_rnd():
    spot = 100.0
    rows = []
    # Build two arbitrage-free equity skew slices from known clean SVI params
    true_slices = [
        (30, {"a": 0.004, "b": 0.08, "rho": -0.55, "m": 0.0, "sigma": 0.15}),
        (90, {"a": 0.013, "b": 0.12, "rho": -0.50, "m": 0.0, "sigma": 0.18}),
    ]
    for dte, p in true_slices:
        t_yr = dte / 365.0
        for moneyness in np.linspace(0.80, 1.20, 11):
            k = math.log(moneyness)
            w = VolatilitySurface.evaluate_svi_total_variance(k, p)
            iv = math.sqrt(w / t_yr)
            rows.append({"strike": spot * moneyness, "dte": dte, "implied_volatility": iv})

    surf = VolatilitySurface()
    assert surf.fit_surface(pd.DataFrame(rows), spot, risk_free_rate=0.04, dividend_yield=0.01, borrow_rate=0.0)
    desc = surf.describe(current_stock_price=spot, dte=60)
    assert desc["status"] == "available"
    assert desc["svi_arbitrage_free_slices"] == 2
    assert desc["svi_min_g_k"] >= -1e-4
    # Put skew (rho < 0) means IV drops as K rises -> d(sigma)/dK < 0 -> sticky-delta d(sigma)/dS > 0?
    # Wait: under sticky-delta, d(sigma)/dS = -(K/S) * d(sigma)/dK; with rho=-0.55 (d(sigma)/dK < 0), slope is finite
    assert desc["atm_local_iv_slope_per_dollar"] is not None

    rnd = surf.build_implied_rnd(time_to_expiration_days=60, current_stock_price=spot)
    assert rnd["status"] == "available"
    assert rnd["negative_butterfly_ratio"] <= 0.05
    total_prob = sum(pt["probability"] for pt in rnd["points"])
    assert math.isclose(total_prob, 1.0, abs_tol=1e-3)


def test_m25_h19_no_false_positive_on_normal_put_skew_and_catches_outlier():
    analyzer = VolatilitySmileAnalyzer()
    spot = 100.0
    strikes = [85, 90, 95, 100, 105, 110, 115]
    # Smooth realistic equity put skew: higher IV at lower strikes, smooth curve
    clean_ivs = [0.36, 0.33, 0.30, 0.275, 0.255, 0.24, 0.23]
    clean_calls = [{"strike": k, "impliedVolatility": iv, "volume": 100} for k, iv in zip(strikes, clean_ivs)]
    clean_puts = [{"strike": k, "impliedVolatility": iv, "volume": 100} for k, iv in zip(strikes, clean_ivs)]
    res_clean = analyzer.analyze_smile({"calls": clean_calls, "puts": clean_puts}, spot, 30.0 / 365.0)
    assert res_clean.anomaly_count == 0

    # Inject a genuine +15 vol pt data glitch at strike 105
    dirty_calls = [dict(c) for c in clean_calls]
    dirty_calls[4]["impliedVolatility"] = 0.42
    res_dirty = analyzer.analyze_smile({"calls": dirty_calls, "puts": clean_puts}, spot, 30.0 / 365.0)
    assert any(a["strike"] == 105 and a["type"] == "call" for a in res_dirty.pricing_anomalies)


def test_m2_h21_and_m3_h20_borrow_rate_and_american_pricing():
    fv = FairValueCalculator()
    f0 = fv.calculate(stock_price=100.0, risk_free_rate=5.0, days_to_expiration=182, borrow_rate=0.0)
    fb = fv.calculate(stock_price=100.0, risk_free_rate=5.0, days_to_expiration=182, borrow_rate=0.10)
    assert fb.fair_value < f0.fair_value
    with pytest.raises(ValueError):
        fv.calculate(stock_price=100.0, risk_free_rate=5.0, days_to_expiration=30, borrow_rate=float("nan"))

    arb = ArbitrageSpreadCalculator()
    res_am = arb.calculate_with_atm_iv(
        market_option_price=12.0,
        stock_price=100.0,
        strike_price=100.0,
        risk_free_rate=0.05,
        time_to_expiration=0.5,
        market_iv=0.30,
        option_type="put",
        dividend_yield=0.0,
        borrow_rate=0.05,
        is_american=True,
    )
    assert res_am.fair_value > 0
    with pytest.raises(ValueError):
        arb.calculate(market_option_price=float("nan"), fair_value=5.0)


# ---------------------------------------------------------------------------
# 4. M47 Forward-Variance Event Jump Extraction (H-17)
# ---------------------------------------------------------------------------
def test_m47_forward_variance_extracts_exact_jump_and_leaps_decay():
    # Construct exact term structure: base diffusive vol = 25%, single-day earnings jump std = 6%
    sigma_base = 0.25
    jump_var = 0.06 ** 2
    t7 = 7.0 / 365.0
    t35 = 35.0 / 365.0
    t365 = 365.0 / 365.0
    iv7 = math.sqrt((sigma_base ** 2 * t7 + jump_var) / t7)
    iv35 = math.sqrt((sigma_base ** 2 * t35 + jump_var) / t35)
    iv365 = math.sqrt((sigma_base ** 2 * t365 + jump_var) / t365)

    ts = [(7, iv7), (35, iv35), (365, iv365)]
    decomp_7 = extract_forward_variance_event_jump(
        term_structure_points=ts, days_to_event=1, target_dte=7, target_iv_decimal=iv7
    )
    decomp_365 = extract_forward_variance_event_jump(
        term_structure_points=ts, days_to_event=1, target_dte=365, target_iv_decimal=iv365
    )

    assert decomp_7["status"] == "available"
    assert decomp_7["implied_jump_std_percent"] == pytest.approx(6.0, abs=0.05)
    assert decomp_7["post_event_iv_decimal"] == pytest.approx(0.25, abs=0.005)
    # 7d option crushes ~25 vol pts; 365d LEAPS crushes < 1 vol pt!
    assert decomp_7["expected_crush_bias"] < -0.20
    assert -0.015 < decomp_365["expected_crush_bias"] < 0.0

    # BMO/AMC on 0DTE, dte=None, and NaN atm_iv guards (H-17)
    ctx_bmo = build_event_volatility_context(
        earnings_date="2026-07-20", valuation_date="2026-07-20", days_to_expiration=0, earnings_session="bmo"
    )
    assert ctx_bmo["passes_through_event"] is False
    ctx_none_dte = build_event_volatility_context(
        earnings_date="2026-07-20", valuation_date="2026-07-18", days_to_expiration=None
    )
    assert ctx_none_dte["passes_through_event"] is False
    ctx_nan_iv = build_event_volatility_context(
        earnings_date="2026-07-20",
        valuation_date="2026-07-18",
        days_to_expiration=10,
        atm_iv_percent=float("nan"),
    )
    assert ctx_nan_iv["event_iv_richness"] is None

    # M47 8-quarter historical earnings move RMS comparison
    m47 = EventVolCrushAnalyzer().analyze(
        ticker="META",
        current_price=500.0,
        earnings_date="2026-07-20",
        valuation_date="2026-07-19",
        days_to_expiration=7,
        current_iv=iv7,
        term_structure_points=ts,
        historical_earnings_moves_percent=[3.5, 4.0, 2.8, 3.2, 4.1, 3.9, 3.0, 3.6],
    )
    assert m47["expected_crush_basis"] == "forward_variance_term_structure"
    assert m47["expected_move_context"]["move_richness"] == "rich"
    assert m47["expected_move_context"]["historical_quarters_count"] == 8


# ---------------------------------------------------------------------------
# 5. M42 HAR-RV + EWMA/GARCH(1,1) + Variance-Additive VRP (H-18)
# ---------------------------------------------------------------------------
def test_m42_har_rv_garch_measures_genuine_vrp_without_iv_contamination():
    rng = np.random.default_rng(42)
    # 260 daily closes with true 20% annualized vol
    daily_sigma = 0.20 / math.sqrt(252.0)
    rets = rng.normal(0.0, daily_sigma, size=260)
    prices = 100.0 * np.exp(np.cumsum(rets))
    df_hist = pd.DataFrame({"Close": prices})

    engine = VolatilityForecastEnsemble(forecast_horizon_days=30)
    res = engine.forecast(
        current_iv=0.35,  # Market IV is 35% vs ~20% true realized -> +15 vol pts rich VRP!
        module18={"historical_volatility": 0.20},
        historical_prices=df_hist,
    )
    assert res["status"] == "available"
    assert res["components"]["continuous_forecast_source"] == "har_rv_garch11_variance_ensemble"
    assert res["components"]["har_rv"] is not None
    assert res["components"]["garch_ewma"] is not None
    # Forecast stays near true realized ~20%, NOT contaminated upward toward 35% IV!
    assert 0.14 <= res["forecast_volatility"] <= 0.26
    assert res["vrp_edge_vol_pts"] > 8.0
    assert res["vrp_regime"] == "rich_iv_sell_vol_edge"

    # Variance-additive event jump: adding earnings moves INCREASES total forecast vol (never subtracts from HV)
    res_ev = engine.forecast(
        current_iv=0.35,
        module18={"historical_volatility": 0.20},
        historical_prices=df_hist,
        earnings_date="2026-07-25",
        valuation_date="2026-07-15",
        historical_earnings_moves_percent=[6.0, 5.5, 7.0, 6.2],
    )
    assert res_ev["forecast_volatility"] > res["forecast_volatility"]
    assert res_ev["components"]["event_jump_source"] == "historical_earnings_rms_variance"
