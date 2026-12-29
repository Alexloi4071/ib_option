"""Phase 0 Audit-V4 comprehensive regression tests covering P0-01..P0-28, FIX-01..05, ADD-01..03, S-02..S-04."""

from __future__ import annotations

import math
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

import pandas as pd
import pytest

from calculation_layer.american_option_pricer import AmericanOptionPricer
from calculation_layer.expected_value_engine import ExpectedValueEngine
from calculation_layer.joint_option_decision import build_joint_decision
from calculation_layer.module15_black_scholes import BlackScholesCalculator
from calculation_layer.module16_greeks import GreeksCalculator
from calculation_layer.module17_implied_volatility import ImpliedVolatilityCalculator
from calculation_layer.module19_put_call_parity import PutCallParityValidator
from calculation_layer.module21_momentum_filter import MomentumFilter
from calculation_layer.module22_optimal_strike import OptimalStrikeCalculator
from calculation_layer.module26_long_option_analysis import LongOptionAnalyzer
from calculation_layer.module28_position_calculator import PositionCalculator
from calculation_layer.module41_volatility_surface import VolatilitySurface
from calculation_layer.module67_validation_report import RecommendationValidationReport
from calculation_layer.option_candidate_comparator import OptionCandidateComparator
from calculation_layer.portfolio_risk_evaluator import (
    apply_ibkr_margin_snapshot,
    evaluate_portfolio_risk,
    normalize_ibkr_positions,
)
from data_layer.data_validator import DataValidator
from data_layer.freshness import DEFAULT_DIAGNOSTIC_MAX_AGE_SECONDS, LIVE_OPTION_MAX_AGE_SECONDS
from data_layer.ibkr_client import IBKRClient
from data_layer.session_utils import quote_passes_liquidity_check
from output_layer.report_audits import build_report_audits
from output_layer.report_generator import _fmt_num
from utils.options_calendar import next_standard_monthly_expiration
from utils.trading_days import is_third_friday


# ---------------------------------------------------------------------------
# P0-01, P0-02 (FIX-01), P0-03, P0-06, P0-07: Pricing & Greeks
# ---------------------------------------------------------------------------
def test_p0_01_american_vega_with_discrete_dividends_and_matching_q():
    calc = GreeksCalculator()
    # r == q == 0.05 with discrete dividend: CRR zeros q -> effective carry = 0.05
    vega = calc.calculate_vega(
        stock_price=100.0,
        strike_price=100.0,
        risk_free_rate=0.05,
        time_to_expiration=0.5,
        volatility=0.012,
        option_type="call",
        dividend_yield=0.05,
        is_american=True,
        discrete_dividends=[(0.25, 1.0)],
    )
    assert math.isfinite(vega) and vega >= 0.0


def test_p0_02_fix01_american_rho_clamped_no_inversion_or_div_zero():
    calc = GreeksCalculator()
    # Low vol + long maturity + high discrete dividend close to spot: must not crash or invert
    rho = calc.calculate_rho(
        stock_price=100.0,
        strike_price=100.0,
        risk_free_rate=0.08,
        time_to_expiration=2.0,
        volatility=0.015,
        option_type="call",
        dividend_yield=0.0,
        is_american=True,
        discrete_dividends=[(1.0, 2.0)],
    )
    assert math.isfinite(rho)


def test_p0_03_american_pricer_accepts_c_p_shorthand():
    pricer = AmericanOptionPricer()
    c_full = pricer.price_binomial_tree(100.0, 100.0, 0.5, 0.05, 0.25, option_type="call", steps=100)
    c_short = pricer.price_binomial_tree(100.0, 100.0, 0.5, 0.05, 0.25, option_type="c", steps=100)
    p_full = pricer.price_binomial_tree(100.0, 100.0, 0.5, 0.05, 0.25, option_type="put", steps=100)
    p_short = pricer.price_binomial_tree(100.0, 100.0, 0.5, 0.05, 0.25, option_type="p", steps=100)
    assert c_full[0] == pytest.approx(c_short[0])
    assert p_full[0] == pytest.approx(p_short[0])


def test_p0_04_american_parity_bounds_valid_under_negative_rate():
    validator = PutCallParityValidator()
    pricer = AmericanOptionPricer()
    c = pricer.price_binomial_tree(100.0, 100.0, 1.0, -0.02, 0.25, option_type="call", steps=200)[0]
    p = pricer.price_binomial_tree(100.0, 100.0, 1.0, -0.02, 0.25, option_type="put", steps=200)[0]
    res = validator.validate_parity(
        call_price=c,
        put_price=p,
        stock_price=100.0,
        strike_price=100.0,
        risk_free_rate=-0.02,
        time_to_expiration=1.0,
        is_american=True,
    )
    assert res.lower_bound <= res.upper_bound
    assert abs(res.deviation) < 1e-3
    assert not res.arbitrage_opportunity


def test_p0_05_add01_surface_single_strike_and_bs_butterfly_and_median_consistency():
    # Single unique moneyness across 2 DTEs -> unavailable (no QhullError)
    df_single_k = pd.DataFrame(
        {"strike": [100.0] * 6, "dte": [30, 30, 30, 60, 60, 60], "implied_volatility": [0.25] * 6}
    )
    surf_single = VolatilitySurface()
    assert surf_single.fit_surface(df_single_k, current_stock_price=100.0) is False

    # Even-count duplicate point: total_variance must equal median(iv)^2 * T (ADD-01)
    rows = []
    for dte in (30, 60):
        for k, iv in [(90, 0.28), (95, 0.26), (100, 0.24), (105, 0.23), (110, 0.22)]:
            rows.append({"strike": k, "dte": dte, "implied_volatility": iv})
    rows.append({"strike": 100, "dte": 30, "implied_volatility": 0.30})
    surf = VolatilitySurface()
    assert surf.fit_surface(pd.DataFrame(rows), current_stock_price=100.0) is True
    atm_row = surf.surface_data[(surf.surface_data["dte"] == 30) & (surf.surface_data["moneyness"] == 1.0)].iloc[0]
    assert atm_row["total_variance"] == pytest.approx((atm_row["implied_volatility"] ** 2) * (30.0 / 365.0))
    # Smooth equity skew must NOT trigger false butterfly arbitrage
    checks = surf.check_no_arbitrage()
    assert checks["butterfly_concave_violations"] == 0
    assert checks["calendar_violations"] == 0


def test_p0_06_american_iv_deep_itm_uses_intrinsic_tolerance():
    iv_calc = ImpliedVolatilityCalculator()
    pricer = AmericanOptionPricer()
    fair = pricer.price_binomial_tree(100.0, 60.0, 0.5, 0.05, 0.25, option_type="call", steps=200)[0]
    res = iv_calc.calculate_implied_volatility(
        market_price=fair,
        stock_price=100.0,
        strike_price=60.0,
        risk_free_rate=0.05,
        time_to_expiration=0.5,
        option_type="call",
        option_style="american",
    )
    assert bool(res.converged) is True
    assert res.implied_volatility == pytest.approx(0.25, abs=0.01)


def test_p0_07_european_discrete_div_theta_and_crr_pre_exdiv_theta():
    # European discrete-div Theta matches finite-difference dV/dt (including -r*PV(D)*Delta)
    bs = BlackScholesCalculator()
    g_calc = GreeksCalculator()
    S, K, r, T, sig = 100.0, 90.0, 0.05, 0.5, 0.25
    divs = [(0.25, 3.0)]
    th_calc = g_calc.calculate_theta(S, K, r, T, sig, "call", is_american=False, discrete_dividends=divs)
    th_all = g_calc.calculate_all_greeks(S, K, r, T, sig, "call", is_american=False, discrete_dividends=divs).theta
    dt = 1.0 / 3650.0
    v0 = bs.calculate_option_price(S, K, r, T, sig, "call", discrete_dividends=divs).option_price
    v1 = bs.calculate_option_price(S, K, r, T - dt, sig, "call", discrete_dividends=[(0.25 - dt, 3.0)]).option_price
    th_fd = ((v1 - v0) / dt) / 365.0
    assert th_calc == pytest.approx(th_fd, abs=2e-4)
    assert th_all == pytest.approx(th_fd, abs=2e-4)

    # CRR deep-ITM Call 1 step before ex-div must not blow up to -$1.58/day
    pricer = AmericanOptionPricer()
    _, _, _, th_pre = pricer.price_binomial_tree(100.0, 70.0, 0.5, 0.05, 0.25, "call", 0.0, [(0.001, 3.0)], steps=500)
    assert math.isfinite(th_pre) and abs(th_pre) < 0.1


# ---------------------------------------------------------------------------
# P0-08..P0-12, S-02 (FIX-04): EV, Joint Decision & Comparator
# ---------------------------------------------------------------------------
def test_p0_08_p0_10_p0_11_fix04_ev_carry_discount_and_no_bias_drift():
    bs = BlackScholesCalculator()
    S, K, r, q, T, sig = 100.0, 100.0, 0.05, 0.01, 0.5, 0.25
    fair_put = bs.calculate_option_price(S, K, r, T, sig, "put", dividend_yield=q).option_price
    fair_call = bs.calculate_option_price(S, K, r, T, sig, "call", dividend_yield=q).option_price

    # P0-08: joint_option_decision with (r, q) gives ~0 EV at fair BS quotes
    res = build_joint_decision(
        [
            {
                "strategy": "long_put", "strike": K, "expiration": "2027-06-18",
                "time_to_expiration_years": T, "entry_premium_per_share": fair_put,
                "contract_multiplier": 100, "price_validation_status": "valid",
                "execution_gate": "pass", "risk_free_rate": r, "dividend_yield": q,
            },
            {
                "strategy": "long_call", "strike": K, "expiration": "2027-06-18",
                "time_to_expiration_years": T, "entry_premium_per_share": fair_call,
                "contract_multiplier": 100, "price_validation_status": "valid",
                "execution_gate": "pass", "risk_free_rate": r, "dividend_yield": q,
            },
        ],
        current_price=S,
        forecast_volatility=sig,
        forecast_source="test",
    )
    put_ev = res["strategy_summary"]["long_put"]["diagnostic_candidate"]["joint_metrics"]["expected_value_per_contract"]
    call_ev = res["strategy_summary"]["long_call"]["diagnostic_candidate"]["joint_metrics"]["expected_value_per_contract"]
    assert abs(put_ev) < 1e-2
    assert abs(call_ev) < 1e-2

    # S-02 / FIX-04: direction_bias and target_price must not inflate baseline EV
    ev_engine = ExpectedValueEngine()
    ev_neutral = ev_engine.evaluate_option_trade(
        current_price=S, strike=K, premium=fair_call, option_type="call", strategy_type="long_call",
        days_to_expiration=182, annualized_volatility=sig, risk_free_rate=r, dividend_yield=q,
        contract_multiplier=100, contractual_only=False, direction_bias="neutral",
    )
    ev_biased = ev_engine.evaluate_option_trade(
        current_price=S, strike=K, premium=fair_call, option_type="call", strategy_type="long_call",
        days_to_expiration=182, annualized_volatility=sig, risk_free_rate=r, dividend_yield=q,
        contract_multiplier=100, contractual_only=False, direction_bias="bullish",
        direction_strength="strong", target_price=140.0,
    )
    assert ev_biased["expected_value_per_contract"] == pytest.approx(ev_neutral["expected_value_per_contract"], abs=0.05)

    # P0-11: evaluate_ev_from_rnd applies exp(-r*T) discount
    rnd_no_r = {"status": "available", "risk_free_rate": 0.0, "horizon_years": 1.0, "points": [{"strike": 120.0, "probability": 1.0}]}
    rnd_with_r = {"status": "available", "risk_free_rate": 0.10, "horizon_years": 1.0, "points": [{"strike": 120.0, "probability": 1.0}]}
    ev0 = ExpectedValueEngine.evaluate_ev_from_rnd(rnd_no_r, strike=100.0, premium=15.0, option_type="call", strategy_type="long_call", contract_multiplier=100)
    evr = ExpectedValueEngine.evaluate_ev_from_rnd(rnd_with_r, strike=100.0, premium=15.0, option_type="call", strategy_type="long_call", contract_multiplier=100)
    assert evr["expected_value_per_share"] == pytest.approx(20.0 * math.exp(-0.10) - 15.0, abs=1e-5)
    assert evr["expected_value_per_share"] < ev0["expected_value_per_share"]


def test_p0_12_comparator_vol_cap_allows_up_to_500_pct():
    assert OptionCandidateComparator._normalize_volatility(4.2, unit="decimal") == pytest.approx(4.2)
    assert OptionCandidateComparator._normalize_volatility(420.0, unit="percent") == pytest.approx(4.2)
    assert OptionCandidateComparator._normalize_volatility(5.5, unit="decimal") is None


# ---------------------------------------------------------------------------
# P0-14..P0-18, P0-24, FIX-02, FIX-03, ADD-03: Risk, Sizing, Momentum, M22, M26
# ---------------------------------------------------------------------------
def test_p0_14_p0_15_fix02_portfolio_short_sign_stk_delta_and_nan_guards():
    # STK linear delta = 1.0 inside evaluate_portfolio_risk without touching normalize_ibkr_positions
    stock = SimpleNamespace(conId=1, secType="STK", currency="USD", symbol="AAPL")
    normalized = normalize_ibkr_positions([SimpleNamespace(contract=stock, position=100)])
    assert normalized[0]["greeks_source"] == "unavailable"
    res = evaluate_portfolio_risk(
        normalized,
        {"strategy": "short_put", "strike": 100, "quantity": 1, "multiplier": 100, "currency": "USD", "greeks": {"delta": -0.30}},
    )
    assert res["before"]["delta"] == 100.0
    assert res["after"]["delta"] == 130.0  # short put adds +30 delta

    # NaN headroom blocks margin
    enriched = apply_ibkr_margin_snapshot(
        res,
        {"status": "available", "source": "ibkr_account_summary", "read_only": True, "values": {"ExcessLiquidity": {"value": float("nan"), "currency": "USD"}}},
    )
    assert enriched["margin_headroom_status"] in {"blocked", "unavailable"}


def test_p0_16_fix03_m28_zero_buying_power_and_csp_and_naked_short_call():
    calc = PositionCalculator(total_capital=100000, currency="USD")
    # Zero / negative buying power -> standard nested schema with 0 contracts (not custom 'blocked')
    res_zero = calc.calculate_position(option_premium=2.0, available_buying_power=0.0, contract_multiplier=100)
    assert res_zero["status"] == "skipped"
    assert res_zero["reason"] == "insufficient_buying_power"
    assert res_zero["position_recommendation"]["recommended_contracts"] == 0

    res_nan = calc.calculate_position(option_premium=2.0, available_buying_power=float("nan"), contract_multiplier=100)
    assert res_nan["status"] == "unavailable"

    # Cash-secured put can size from (strike - premium) * multiplier without separate margin
    res_csp = calc.calculate_position(
        option_premium=1.0, strategy_type="short_put", strike_price=20.0, contract_multiplier=100, risk_level="moderate"
    )
    assert res_csp["status"] == "success"
    assert res_csp["position_recommendation"]["recommended_contracts"] >= 1

    # Naked short call must remain blocked even when margin_per_contract is supplied
    res_naked = calc.calculate_position(
        option_premium=2.0, strategy_type="short_call", strike_price=100.0,
        margin_per_contract=2000.0, contract_multiplier=100,
    )
    assert res_naked["position_recommendation"]["recommended_contracts"] == 0
    assert res_naked["reason"] == "naked_short_call_unlimited_risk"


def test_p0_17_momentum_declining_volume_selloff_not_bullish():
    mf = MomentumFilter()
    # 30 days: first 20 flat high vol, last 10 falling price + shrinking volume
    closes = [100.0] * 20 + [100.0 - i * 1.5 for i in range(1, 11)]
    vols = [2_000_000] * 20 + [500_000] * 10
    df = pd.DataFrame({"Close": closes, "Volume": vols})
    out = mf._calculate_volume_momentum(df)
    assert out["score"] <= 0.5001


def test_p0_18_add03_m26_string_multiplier_and_calendar_weekly_theta():
    m26 = LongOptionAnalyzer()
    res = m26.analyze_long_put(
        stock_price=50.0, strike_price=49.0, premium=1.22,
        days_to_expiration=58, delta=-0.36, theta=-0.013, iv=23.3, contract_size="100",
    )
    assert res["status"] == "success"
    assert res["cost_analysis"]["total_cost"] == pytest.approx(122.0)
    assert res["theta_analysis"]["weekly_decay_dollar"] == pytest.approx(0.013 * 100 * 7, abs=0.02)


def test_p0_24_m22_nan_volume_does_not_crash_liquidity_gate():
    opt = {
        "bid": 1.0, "ask": 1.05, "bid_size": 10, "ask_size": 10,
        "market_data_type": 1, "outside_rth": False,
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "volume": float("nan"), "openInterest": float("nan"),
    }
    passed, _reason = OptimalStrikeCalculator()._passes_liquidity_hard_gate(opt, allow_quote_only_low_liquidity=True)
    assert passed is True


# ---------------------------------------------------------------------------
# P0-25, H-05, H-23, H-25, H-26 (FIX-05), S-03: Data, Calendar, Audits & Report
# ---------------------------------------------------------------------------
def test_p0_25_ibkr_optional_int_and_nan_greeks_quality():
    assert IBKRClient._optional_int(True) is None
    assert IBKRClient._optional_int(1.7976931348623157e308) is None
    assert IBKRClient._optional_int(42) == 42

    client = IBKRClient.__new__(IBKRClient)
    nan_greeks = SimpleNamespace(impliedVol=0.25, delta=float("nan"), gamma=0.02, theta=-0.01, vega=0.1)
    ticker = SimpleNamespace(bid=1.0, ask=1.05, modelGreeks=nan_greeks, volume=10, callOpenInterest=100)
    contract = SimpleNamespace(right="C")
    assert client._assess_option_data_quality(ticker, contract) == "partial"


def test_h05_validator_allows_far_otm_zero_bid_and_session_rejects_nan():
    calls = pd.DataFrame([
        {"strike": 100.0, "bid": 2.0, "ask": 2.1},
        {"strike": 150.0, "bid": 0.0, "ask": 0.05},  # legitimate far-OTM zero bid
    ])
    puts = pd.DataFrame([{"strike": 100.0, "bid": 1.9, "ask": 2.0}])
    assert DataValidator.validate_option_chain(
        {"calls": calls, "puts": puts, "expiration": "2027-02-19", "data_source": "ibkr"}
    ) is True

    ok, _ = quote_passes_liquidity_check(float("nan"), 1.0)
    assert ok is False


def test_h23_s03_timezone_good_friday_and_live_freshness_constants():
    assert LIVE_OPTION_MAX_AGE_SECONDS == 60
    assert DEFAULT_DIAGNOSTIC_MAX_AGE_SECONDS == 900
    # 2027-03-26 is Good Friday? Check 2025-04-18 Good Friday -> 2025-04-17 Thursday monthly OPEX
    assert is_third_friday("2025-04-17") is True
    # Late UTC Friday evening (2026-04-18 01:00 UTC) is still 2026-04-17 21:00 ET
    exp = next_standard_monthly_expiration(datetime(2026, 4, 18, 1, 0, tzinfo=timezone.utc))
    assert exp >= "2026-04-17"


def test_h26_fix05_report_audits_and_fmt_num():
    assert _fmt_num(None, ".2f") == "N/A"
    assert _fmt_num(float("nan"), ".2f") == "N/A"
    assert _fmt_num(True, ".2f") == "N/A"
    assert _fmt_num(12.345, ".2f") == "12.35"

    audits, _warnings, _passed = build_report_audits(
        summary={"recommended_strategy": "covered call", "direction": "bullish"},
        calculations={},
        raw_data={
            "option_chain": {
                "calls": [
                    {"strike": 100.0, "impliedVolatility": 0.35, "implied_volatility_decimal": 0.35},
                ],
                "puts": [],
            }
        },
    )
    assert audits["option_data_consistency_audit"]["contract_value_audit"]["counts"]["iv_conversion_mismatches"] == 0
    assert audits["strategy_alignment_audit"]["strategy_direction"] == "bullish"
    assert audits["strategy_alignment_audit"]["mismatches"] == []


def test_h25_module67_verdict_uses_oos_calibration_gate():
    report_in_sample_only = {
        "status": "available",
        "metrics": {
            "calibrated_confidence_quality": {"brier_improvement": 0.15},
            "out_of_sample_calibration": {"status": "unavailable"},
        },
    }
    summary = RecommendationValidationReport._build_improvement_summary(report_in_sample_only)
    assert summary["calibration"] == "CALIBRATION_GATE_NOT_MET"
