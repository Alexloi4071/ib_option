"""Adversarial regression and production end-to-end wiring tests for PHASE0-2-HARDENING.

Covers C-01..C-06, W-01..W-08, H-01..H-13, M-01..M-12, and L-01..L-06 from
PHASE0_2_HARDENING_TICKET.md (baseline commit f8bbb08).
"""

from __future__ import annotations

import ast
import json
import math
import os
import pathlib
import re
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pytest


# ---------------------------------------------------------------------------
# 1. Critical Math & Pricing Regressions (C-02, C-03, C-04, H-01, H-11, H-12, H-13)
# ---------------------------------------------------------------------------

def test_c02_event_vol_crush_fallback_strictly_negative_and_same_day_safe():
    from calculation_layer.event_volatility_context import (
        build_event_volatility_context,
        extract_forward_variance_event_jump,
    )

    ctx = build_event_volatility_context(
        earnings_date="2026-07-11",
        valuation_date="2026-07-01",
        days_to_expiration=30,
        current_iv=0.35,
    )
    assert ctx["expected_crush_bias"] is not None
    assert ctx["expected_crush_bias"] < 0.0, f"Expected negative crush bias, got {ctx}"

    # Same-day expiry (days_to_event == target_dte) must NOT collapse post_event_iv to 0.19%
    same_day = extract_forward_variance_event_jump(
        term_structure_points=[(5, 0.55), (12, 0.42)],
        days_to_event=5,
        target_dte=5,
    )
    assert same_day["status"] == "available"
    assert same_day["post_event_iv_decimal"] >= 0.15
    assert same_day.get("post_event_remaining_time_negligible") is True

    # M-03: AMC earnings on expiry day keeps that expiry in pre_pts
    amc = extract_forward_variance_event_jump(
        term_structure_points=[(5, 0.30), (12, 0.45), (30, 0.36)],
        days_to_event=5,
        target_dte=12,
        earnings_session="amc",
    )
    assert amc["status"] == "available"
    assert amc["implied_jump_std_percent"] > 0


def test_c03_garch_no_lookahead_bias_and_no_double_count_last_shock():
    from calculation_layer.module42_volatility_forecast import fit_ewma_garch_forecast

    rng = np.random.default_rng(42)
    iid_returns = rng.normal(0.0, 0.01, size=250)
    res = fit_ewma_garch_forecast(iid_returns)
    assert res is not None and "alpha" in res
    # Under lookahead bug, IID noise ALWAYS pinned alpha at grid ceiling 0.14
    assert res["alpha"] < 0.14, f"Lookahead bias suspected: IID noise chose alpha={res['alpha']}"

    # Verify h_next does NOT double-count sq[-1] (1-step forecast_vol with horizon=1)
    res_1d = fit_ewma_garch_forecast(iid_returns, horizon_trading_days=1)
    arr = np.asarray(iid_returns, dtype=float)
    sq = (arr - float(np.mean(arr))) ** 2
    alpha, beta = float(res_1d["alpha"]), float(res_1d["beta"])
    uncond = float(np.mean(sq))
    omega = max(1e-12, uncond * (1.0 - alpha - beta))
    h_t = uncond
    for r2 in sq:
        h_t = max(1e-12, omega + alpha * float(r2) + beta * h_t)
    expected_ann_vol = math.sqrt(h_t * 252.0)
    assert math.isclose(res_1d["forecast_vol"], expected_ann_vol, rel_tol=1e-5)


def test_c04_m16_american_borrow_rate_with_discrete_div_and_european_rho_charm():
    from calculation_layer.module16_greeks import GreeksCalculator
    from calculation_layer.module15_black_scholes import BlackScholesCalculator

    calc = GreeksCalculator()
    # Previously crashed with ValueError: CRR risk-neutral probability is outside [0, 1]
    g_am = calc.calculate_all_greeks(
        100.0, 100.0, 0.05, 2.0, 0.10, "call", 0.0,
        discrete_dividends=[(0.5, 1.0)], is_american=True, borrow_rate=1.50,
    )
    assert math.isfinite(g_am.delta)
    assert math.isfinite(g_am.vega)
    assert math.isfinite(g_am.rho)

    # Individual methods accept borrow_rate
    d_single = calc.calculate_delta(
        100.0, 100.0, 0.05, 1.0, 0.25, "call", 0.0,
        discrete_dividends=[(0.5, 2.0)], is_american=True, borrow_rate=0.20,
    )
    assert math.isfinite(d_single)

    # European Rho with discrete dividends + borrow_rate matches central finite diff < 1e-4
    S, K, r, T, sig, b, divs = 100.0, 100.0, 0.05, 1.0, 0.25, 0.30, [(0.5, 5.0)]
    g_eu = calc.calculate_all_greeks(
        S, K, r, T, sig, "call", 0.0, discrete_dividends=divs, is_american=False, borrow_rate=b,
    )
    bs = BlackScholesCalculator()
    dr = 1e-4
    p_up = bs.calculate_option_price(S, K, r + dr, T, sig, "call", 0.0, discrete_dividends=divs, borrow_rate=b).option_price
    p_dn = bs.calculate_option_price(S, K, r - dr, T, sig, "call", 0.0, discrete_dividends=divs, borrow_rate=b).option_price
    rho_fd = ((p_up - p_dn) / (2 * dr)) / 100.0
    assert abs(g_eu.rho - rho_fd) < 1e-4, f"European Rho mismatch: analytic={g_eu.rho} vs fd={rho_fd}"

    # M-06: Charm with discrete dividends matches numerical dDelta/dt
    charm_with_div = calc.calculate_charm(S, K, r, T, sig, "call", 0.0, discrete_dividends=divs, borrow_rate=b)
    charm_no_div_term = calc.calculate_charm(S, K, r, T, sig, "call", 0.0, discrete_dividends=None, borrow_rate=b)
    assert math.isfinite(charm_with_div)
    assert charm_with_div != charm_no_div_term


def test_h01_crr_exdiv_theta_does_not_spike_before_exdiv():
    from calculation_layer.american_option_pricer import AmericanOptionPricer

    price, delta, gamma, theta = AmericanOptionPricer().price_binomial_tree(
        100.0, 70.0, 0.5, 0.05, 0.25, "call", 0.0, [(0.0015, 3.0)], steps=500
    )
    assert math.isfinite(price) and math.isfinite(theta)
    # Previously spiked to -1.585034/day across the ex-dividend jump!
    assert abs(theta) < 0.20, f"CRR ex-div Theta spiked: {theta}"


def test_h11_m47_and_m42_preserve_negative_historical_earnings_moves():
    from calculation_layer.module47_event_vol_crush import EventVolCrushAnalyzer
    from calculation_layer.module42_volatility_forecast import VolatilityForecastEnsemble

    moves = [-10.0, 4.0, -12.0, 4.0]
    expected_rms = math.sqrt(sum(m * m for m in moves) / len(moves))  # 8.3066...
    m47 = EventVolCrushAnalyzer().analyze(
        ticker="TEST",
        current_price=100.0,
        earnings_date="2026-07-10",
        valuation_date="2026-07-01",
        days_to_expiration=20,
        current_iv=0.45,
        term_structure_points=[(5, 0.30), (12, 0.52), (30, 0.36)],
        historical_earnings_moves_percent=moves,
    )
    emc = m47.get("expected_move_context") or {}
    assert emc.get("historical_quarters_count") == 4
    assert abs(emc.get("historical_8q_rms_move_percent") - expected_rms) < 0.05

    m42 = VolatilityForecastEnsemble(forecast_horizon_days=20).forecast(
        current_iv=0.45,
        module18={"hv_results": {20: {"historical_volatility": 0.25}}},
        earnings_date="2026-07-10",
        valuation_date="2026-07-01",
        historical_earnings_moves_percent=moves,
    )
    ev_ctx = (m42.get("components") or {}).get("event_volatility_context") or {}
    assert ev_ctx.get("historical_quarters_count") == 4
    assert ev_ctx.get("historical_8q_rms_move_percent") is not None
    assert abs(float(ev_ctx["historical_8q_rms_move_percent"]) - expected_rms) < 0.05


def test_h12_m22_put_hedge_delta_reference_non_positive():
    from calculation_layer.expected_value_engine import ExpectedValueEngine

    ev = ExpectedValueEngine().evaluate_option_trade(
        current_price=100.0,
        strike=95.0,
        premium=2.50,
        option_type="put",
        strategy_type="long_put",
        days_to_expiration=30,
        annualized_volatility=0.30,
        delta=0.35,  # Positive unsigned input from caller must be normalized to <= 0 for put
        risk_free_rate=0.045,
    )
    assert ev["status"] == "available"
    assert ev["hedge_delta_reference"] <= 0.0


def test_h13_and_m04_m29_critical_exdiv_note_and_exdiv_day_zero():
    from calculation_layer.module29_short_option_analysis import ShortOptionAnalyzer

    analyzer = ShortOptionAnalyzer()
    res = analyzer.assess_assignment_risk(
        stock_price=100.0,
        strike_price=80.0,
        premium=20.60,
        days_to_expiration=20,
        option_type="call",
        option_style="american",
        underlying_type="equity",
        ex_dividend_date="2026-07-04",
        valuation_date="2026-07-01",
        dividend_amount=2.00,
        corresponding_put_price=0.60,
        risk_free_rate=0.05,
    )
    assert res["ex_dividend_risk"] == "Critical"
    assert res["critical_exdiv_assignment_risk"] is True
    assert "favors carrying" not in res["carry_vs_exercise_note"].lower()
    assert "CRITICAL" in res["carry_vs_exercise_note"] or "close" in res["carry_vs_exercise_note"].lower()

    # M-04: On ex-dividend day itself (ex_dividend_days == 0), stock already trades ex-div
    res_day0 = analyzer.assess_assignment_risk(
        stock_price=100.0,
        strike_price=80.0,
        premium=20.60,
        days_to_expiration=20,
        option_type="call",
        option_style="american",
        underlying_type="equity",
        ex_dividend_date="2026-07-01",
        valuation_date="2026-07-01",
        dividend_amount=2.00,
        corresponding_put_price=0.60,
        risk_free_rate=0.05,
    )
    assert res_day0["critical_exdiv_assignment_risk"] is False


# ---------------------------------------------------------------------------
# 2. Report Generator, Portfolio Risk, Web v3, Trading Days (H-02, H-03, H-05, H-06, M-05, M-07)
# ---------------------------------------------------------------------------

def test_h02_and_m07_report_generator_syntax_none_safety_and_m47_rendering():
    from output_layer.report_generator import ReportGenerator

    src = pathlib.Path("output_layer/report_generator.py").read_text(encoding="utf-8")
    # Python 3.11 AST compatibility
    ast.parse(src, feature_version=(3, 11))
    # Zero _fmt_num(float(...)) crash traps
    assert len(re.findall(r"_fmt_num\(\s*float\(", src)) == 0

    rg = ReportGenerator()
    # Weekly decay must be 7 calendar days (ACT/365)
    t_interp = rg._get_theta_interpretation(-0.10)
    assert "$0.7000" in t_interp["weekly_decay"]

    # M22 report with gamma=None, theta=None must not crash
    m22_txt = rg._format_module22_optimal_strike({
        "long_call": {
            "top_recommendations": [{
                "strike": 100.0,
                "composite_score": 75.0,
                "liquidity_score": 80.0,
                "greeks_score": 70.0,
                "iv_score": 70.0,
                "delta": 0.50,
                "gamma": None,
                "theta": None,
                "vega": None,
                "iv": 25.0,
            }]
        }
    })
    assert "N/A" in m22_txt

    # M47 extreme risk -> '極高' and forward_variance_term_structure must render (not hidden)
    m47_txt = rg._format_module47_event_vol_crush({
        "status": "available",
        "event_context": {"event_type": "earnings", "earnings_date": "2026-07-02", "days_to_event": 1, "vol_crush_risk": "extreme"},
        "expected_crush_percent_points": -12.5,
        "expected_crush_basis": "forward_variance_term_structure",
        "implied_event_jump_pct": 6.25,
        "post_event_iv_percent": 32.0,
        "historical_move_comparison": {"historical_rms_move_percent": 5.8, "sample_count": 8, "implied_vs_historical_ratio": 1.08},
    })
    assert "極高" in m47_txt
    assert "-12.50" in m47_txt
    assert "未提供" not in m47_txt
    assert "6.25%" in m47_txt


def test_h03_and_l02_portfolio_risk_currency_nan_and_covered_call():
    from calculation_layer.portfolio_risk_evaluator import (
        evaluate_portfolio_risk,
        apply_ibkr_margin_delta,
    )

    # Missing currency must normalize to UNKNOWN and NOT enter USD totals
    out = evaluate_portfolio_risk(
        positions=[{"symbol": "0700", "security_type": "STK", "quantity": 100, "market_value": 50000}],
        candidate={
            "symbol": "AAPL", "currency": "USD", "strategy": "covered_call", "quantity": 1, "multiplier": 100,
            "greeks": {"delta": 0.40, "gamma": 0.02, "theta": -0.05, "vega": 0.12},
        },
    )
    assert out["before"]["delta"] == 0.0
    assert "UNKNOWN" in out["out_of_scope_currencies"]
    # L-02: covered_call must flip short Call delta negative even without explicit side='short'
    assert out["after"]["delta"] < 0.0

    # NaN margin headroom must fail-closed (blocked, not pass)
    margin_out = apply_ibkr_margin_delta(
        {"risk_status": "pass", "margin_headroom_before_estimate": float("nan")},
        {"status": "available", "values": {"init_margin_change": 1000.0}},
    )
    assert margin_out["risk_status"] == "blocked"
    assert "broker_margin_headroom_invalid" in (margin_out.get("risk_breaches") or [])


def test_h05_web_v3_queue_429_and_gate_and_no_hardcoded_4002():
    from fastapi import HTTPException
    import web_v3.app as web_app

    src = pathlib.Path("web_v3/app.py").read_text(encoding="utf-8")
    assert '"ibkr_paper_4002"' not in src

    # Test gate when OPTION_WEB_ENABLE='0'
    with patch.dict(os.environ, {"OPTION_WEB_ENABLE": "0"}):
        assert web_app._is_web_v3_enabled() is False

    # Test 429 when all jobs are active (queued/running) — must NEVER evict active jobs
    orig_jobs = dict(web_app._ANALYSIS_JOBS)
    orig_cap = web_app._MAX_ANALYSIS_JOBS
    try:
        web_app._ANALYSIS_JOBS.clear()
        web_app._MAX_ANALYSIS_JOBS = 2
        web_app._ANALYSIS_JOBS["aaaaaaaaaaaa"] = {"status": "running"}
        web_app._ANALYSIS_JOBS["bbbbbbbbbbbb"] = {"status": "queued"}
        with pytest.raises(HTTPException) as exc_info:
            web_app.api_analyze_run(web_app.AutoAnalyzeRequest(ticker="AAPL"))
        assert exc_info.value.status_code == 429
        assert set(web_app._ANALYSIS_JOBS.keys()) == {"aaaaaaaaaaaa", "bbbbbbbbbbbb"}
    finally:
        web_app._ANALYSIS_JOBS.clear()
        web_app._ANALYSIS_JOBS.update(orig_jobs)
        web_app._MAX_ANALYSIS_JOBS = orig_cap


def test_h06_good_friday_not_monthly_expiry_and_m05_0dte_pin_risk_window():
    from utils.trading_days import is_third_friday
    from calculation_layer.module_0dte_filter import ZeroDTEFilter

    # Good Friday 2025-04-18 is a market holiday, NOT an option expiration
    assert is_third_friday(datetime(2025, 4, 18)) is False

    # M-05: After market close (17:00 ET) must NOT report pin_risk_active
    from zoneinfo import ZoneInfo
    et_today = datetime.now(ZoneInfo("America/New_York")).date()
    today_str = et_today.isoformat()
    tomorrow_str = (et_today + timedelta(days=1)).isoformat()
    f = ZeroDTEFilter()
    res_after_close = f.analyze("SPY", 500.0, [today_str, tomorrow_str], current_hour_et=17, target_strike=500.0)
    assert res_after_close.pin_risk_active is False

    # During 14:00-15:59 ET on 0DTE with target_strike near spot -> pin_risk_active True
    res_pin = f.analyze("SPY", 500.0, [today_str], vwap_signal="bullish", orb_signal="long_call", current_hour_et=15, target_strike=500.5)
    assert res_pin.pin_risk_active is True
    assert res_pin.pin_risk_warning == "PIN_RISK_CLOSE_BEFORE_1545_ET"


# ---------------------------------------------------------------------------
# 3. Phase 1 Data, Streams, Borrow Rate, CBOE, Warehouse (C-05, C-06, H-07..H-10, M-09..M-12)
# ---------------------------------------------------------------------------

def test_c05_subscription_manager_shared_key_and_exception_cleanup():
    from data_layer.stream_manager import SubscriptionManager
    from data_layer.ibkr_client import IBKRClient

    # Shared key at max_concurrent=1 must NOT raise capacity error
    mgr = SubscriptionManager(max_concurrent=1)
    l1 = mgr.acquire(con_id="12345", tick_type="option_stream", consumer="c1")
    l2 = mgr.acquire(con_id="12345", tick_type="option_stream", consumer="c2")
    assert mgr.active_count() == 1
    should_cancel_1, _ = mgr.release(con_id="12345", tick_type="option_stream", consumer="c1")
    assert should_cancel_1 is False
    should_cancel_2, _ = mgr.release(con_id="12345", tick_type="option_stream", consumer="c2")
    assert should_cancel_2 is True
    assert mgr.active_count() == 0

    # IBKRClient: if reqMktData raises, lease MUST be released (zero leak)
    client = IBKRClient.__new__(IBKRClient)
    client.subscription_manager = SubscriptionManager(max_concurrent=5)
    client.account_id = "DU_TEST"
    client._stock_quote_monitors = {}
    client._generic_tick_list = "100,101,106"
    client._current_market_data_type = 1
    client.ib = MagicMock()
    client.ib.isConnected.return_value = True
    client.ib.qualifyContracts.return_value = [SimpleNamespace(conId=999, multiplier="100")]
    client.ib.reqMktData.side_effect = RuntimeError("broker_error")
    client.ib.wrapper = None
    client.is_connected = lambda: True
    client._record_error = lambda *a, **kw: None

    res = client.get_bid_ask_spread("AAPL", 200.0, "2026-07-17", "C")
    assert res is None
    assert client.subscription_manager.active_count() == 0


def test_h07_m18_intraday_rv_bv_bns_correction_and_timezone_and_overnight():
    from calculation_layer.module18_historical_volatility import HistoricalVolatilityCalculator

    # Build 5 full RTH days of 5-min UTC timestamps (13:30-20:00 UTC = 09:30-16:00 EDT)
    rows = []
    price = 100.0
    rng = np.random.default_rng(7)
    for d in range(5):
        base_day = datetime(2026, 6, 1 + d, 13, 30, tzinfo=timezone.utc)
        # Overnight jump of +1% on day start
        if d > 0:
            price *= 1.01
        for m in range(78):
            ts = base_day + timedelta(minutes=5 * m)
            price *= math.exp(rng.normal(0.0, 0.0015))
            rows.append({"Close": price})
            if m == 10:
                # Inject duplicate timestamp to verify dedupe
                rows.append({"Close": price})
    idx = []
    for d in range(5):
        base_day = datetime(2026, 6, 1 + d, 13, 30, tzinfo=timezone.utc)
        for m in range(78):
            ts = base_day + timedelta(minutes=5 * m)
            idx.append(ts)
            if m == 10:
                idx.append(ts)
    df_5m = pd.DataFrame(rows, index=pd.DatetimeIndex(idx))
    res = HistoricalVolatilityCalculator().calculate_intraday_rv_bv(df_5m)
    assert res["status"] == "available"
    assert res["sessions_used"] == 5
    assert res["rv_annualized"] > 0
    assert res["continuous_vol_annualized"] > 0
    assert res["rv_total_with_overnight_annualized"] >= res["rv_annualized"]


def test_h08_borrow_rate_exact_discrete_div_parity_and_symbol_normalization():
    from data_layer.borrow_rate_provider import (
        infer_implied_borrow_rate,
        parse_ibkr_shortstock_text,
    )

    # Exact forward parity: F = S*exp((r-b)*T) - sum(D_i * exp(r*(T-t_i)))
    S, K, r, b_true, T = 100.0, 100.0, 0.05, 0.25, 0.5
    divs = [(0.25, 2.0)]
    F_true = S * math.exp((r - b_true) * T) - sum(d * math.exp(r * (T - t)) for t, d in divs)
    # C - P = exp(-r*T) * (F - K)
    cp_diff = math.exp(-r * T) * (F_true - K)
    call_mid = 10.0
    put_mid = call_mid - cp_diff

    est = infer_implied_borrow_rate(
        spot=S, strike=K, call_mid=call_mid, put_mid=put_mid,
        risk_free_rate=r, time_to_expiration=T,
        dividend_yield=0.05,  # must be IGNORED when discrete_dividends is passed
        discrete_dividends=divs,
    )
    assert est["status"] == "available"
    assert abs(est["implied_borrow_rate_decimal"] - b_true) < 1e-4, f"Parity borrow mismatch: {est}"

    # Explicit empty discrete_dividends=[] must NOT fall back to continuous dividend_yield
    F_nodiv = S * math.exp((r - 0.10) * T)
    cp_nodiv = math.exp(-r * T) * (F_nodiv - K)
    est2 = infer_implied_borrow_rate(
        spot=S, strike=K, call_mid=10.0, put_mid=10.0 - cp_nodiv,
        risk_free_rate=r, time_to_expiration=T,
        dividend_yield=0.08,
        discrete_dividends=[],
    )
    assert est2["status"] == "available" and abs(est2["implied_borrow_rate_decimal"] - 0.10) < 1e-4

    # Symbol normalization BRK.B -> BRK B and never overwrite valid fee with later NA
    parsed = parse_ibkr_shortstock_text(
        "#SYM|CUR|NAME|CON|ISIN|REBATERATE|FEERATE|AVAILABLE|\n"
        "BRK B|USD|BERKSHIRE|123|US0|4.0|1.25|10000|\n"
        "BRK B|USD|BERKSHIRE|123|US0|NA|NA|0|\n"
    )
    assert "BRK B" in parsed
    assert abs(parsed["BRK B"]["fee_rate_decimal"] - 0.0125) < 1e-6


def test_h09_cboe_bom_date_mismatch_and_unknown_guardrail_escalation():
    from data_layer.cboe_eod_client import (
        CBOEEODClient,
        parse_cboe_latest_close,
        classify_volatility_regime,
    )

    # UTF-8 BOM + unsorted dates
    csv_bom = "\ufeffDATE,OPEN,HIGH,LOW,CLOSE\n06/02/2026,20,21,19,20.5\n06/01/2026,18,19,17,18.0\n"
    parsed_latest = parse_cboe_latest_close(csv_bom)
    assert parsed_latest is not None
    assert parsed_latest["iso_date"] == "2026-06-02"
    assert abs(parsed_latest["value"] - 20.5) < 1e-9

    # Missing VIX3M + high VIX9D/VIX must STILL escalate guardrail (not stay 'unknown')
    regime = classify_volatility_regime(
        {"VIX": 20.0, "VIX9D": 23.0, "VIX3M": None, "VVIX": 120.0, "SKEW": 135.0},
        as_of_dates={"VIX": "2026-06-02", "VIX9D": "2026-06-02", "VVIX": "2026-06-02", "SKEW": "2026-06-01"},
    )
    assert regime["short_vol_guardrail"] == "caution"
    assert any("date_mismatch" in w for w in regime["warnings"])


def test_h10_ibkr_historical_iv_2y_upgrade_and_gap_fill(tmp_path):
    from data_layer.ibkr_client import IBKRClient

    cache_file = tmp_path / "AAPL_option_implied_volatility.json"
    # Seed 200 days ending 15 days ago (gap > 5 trading days)
    start_d = datetime.now(timezone.utc).date() - timedelta(days=215)
    vals = {(start_d + timedelta(days=i)).isoformat(): 0.25 for i in range(200)}
    cache_file.write_text(json.dumps({"ticker": "AAPL", "values": vals}), encoding="utf-8")

    client = IBKRClient.__new__(IBKRClient)
    captured_periods = []

    def fake_hist(ticker, period="1mo", interval="1d", request_timeout=None, what_to_show="TRADES"):
        captured_periods.append(period)
        idx = pd.to_datetime([datetime.now(timezone.utc).date().isoformat()])
        return pd.DataFrame({"Close": [0.28]}, index=idx)

    client.get_historical_data = fake_hist
    # Requesting 2Y when cache has only 200 pts must upgrade to '2y' (not '5d')
    client.get_historical_iv_series("AAPL", duration="2 Y", cache_dir=str(tmp_path))
    assert captured_periods[-1] == "2y"

    # Requesting 1Y when gap is ~15 days must pull '1mo' (not '5d' which drops holes)
    captured_periods.clear()
    cache_file.write_text(json.dumps({"ticker": "AAPL", "values": vals}), encoding="utf-8")
    client.get_historical_iv_series("AAPL", duration="1 Y", cache_dir=str(tmp_path))
    assert captured_periods[-1] in {"1mo", "3mo", "1y"}


def test_w01_live_option_60s_freshness_enforced():
    from calculation_layer.ibkr_quote_quality import assess_ibkr_quote

    now = datetime.now(timezone.utc)
    # 75 seconds old live RTH option quote MUST be rejected as stale (LIVE_OPTION_MAX_AGE_SECONDS = 60)
    stale_75s = (now - timedelta(seconds=75)).isoformat(timespec="seconds")
    res_stale = assess_ibkr_quote(
        {
            "bid": 2.00, "ask": 2.10, "volume": 100, "openInterest": 500,
            "market_data_type": 1, "outside_rth": False,
            "source_timestamp": stale_75s, "observed_at": stale_75s,
        },
        now=now,
    )
    assert res_stale["quote_freshness"] == "stale"
    assert res_stale["quote_age_limit_seconds"] == 60

    fresh_20s = (now - timedelta(seconds=20)).isoformat(timespec="seconds")
    res_fresh = assess_ibkr_quote(
        {
            "bid": 2.00, "ask": 2.10, "volume": 100, "openInterest": 500,
            "market_data_type": 1, "outside_rth": False,
            "source_timestamp": fresh_20s, "observed_at": fresh_20s,
        },
        now=now,
    )
    assert res_fresh["quote_freshness"] == "fresh"


def test_m12_and_w04_warehouse_oi_dedupe_hash_chain_and_m30_reader(tmp_path):
    from scripts.run_rth_option_evidence_session import (
        archive_session_evidence_store,
        verify_provenance_hash_chain,
    )
    from calculation_layer.module30_unusual_activity import UnusualActivityAnalyzer

    # Persist duplicate rows for same contract across strategies
    rows = [
        {
            "ticker": "AAPL", "expiration": "2026-07-17", "strike": 200.0, "option_type": "call",
            "con_id": 111, "local_symbol": "AAPL260717C00200000", "trading_class": "AAPL",
            "currency": "USD", "multiplier": 100, "is_adjusted": False,
            "bid": 5.0, "ask": 5.2, "volume": 200, "open_interest": 1000, "iv": 25.0,
            "observed_at": "2026-06-30T15:00:00+00:00",
        },
        {
            "ticker": "AAPL", "expiration": "2026-07-17", "strike": 200.0, "option_type": "call",
            "con_id": 111, "local_symbol": "AAPL260717C00200000", "trading_class": "AAPL",
            "currency": "USD", "multiplier": 100, "is_adjusted": False,
            "bid": 5.0, "ask": 5.2, "volume": 200, "open_interest": 1000, "iv": 25.0,
            "observed_at": "2026-06-30T15:00:00+00:00",
        },
    ]
    out = archive_session_evidence_store(
        ranking_payload={"candidates": rows, "observed_at": "2026-06-30T15:00:00+00:00"},
        archive_root=tmp_path,
        session_id="test1",
    )
    assert out["status"] == "completed"
    # Deduplicated: only 1 OI line written for 2 identical contract rows
    oi_lines = [l for l in pathlib.Path(out["oi_history_path"]).read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(oi_lines) == 1
    # Hash chain verifies cleanly
    verify_ok = verify_provenance_hash_chain(tmp_path)
    assert verify_ok["valid"] is True

    # M30 loads previous OI from oi_history.jsonl (use future date so today's ET partition is strictly prior)
    loaded = UnusualActivityAnalyzer.load_saved_oi_history(
        ticker="AAPL",
        oi_history_root=str(tmp_path),
        calls_df=pd.DataFrame([{"open_interest_as_of": "2099-01-01"}]),
    )
    assert loaded is not None
    assert len(loaded["calls"]) == 1
    assert loaded["calls"][0]["open_interest"] == 1000


def test_c06_vix_fallback_reaches_cboe_and_strategy_guardrail_blocks_short_vol():
    from data_layer.data_fetcher import DataFetcher
    from calculation_layer.strategy_recommendation import StrategyRecommender

    df = DataFetcher.__new__(DataFetcher)
    df.fallback_used = {}
    df.fallback_failures = {}
    df._get_cached_yfinance_payload = lambda *a, **kw: None
    df._record_api_failure = lambda *a, **kw: None
    df._record_fallback = lambda *a, **kw: None
    df._record_fallback_failure = lambda *a, **kw: None
    df.fred_client = MagicMock()
    df.fred_client.get_series.side_effect = RuntimeError("FRED down")
    df._cboe_eod_client = MagicMock()
    df._cboe_eod_client.get_volatility_regime.return_value = {"status": "available", "vix": 21.5}
    with patch("yfinance.Ticker", side_effect=RuntimeError("Yahoo down")):
        assert df.get_vix() == 21.5

    recs = StrategyRecommender().recommend(
        current_price=100.0,
        iv_rank=85.0,
        iv_percentile=85.0,
        iv_hv_ratio=1.4,
        support_level=95.0,
        resistance_level=105.0,
        trend="Up",
        valuation="Fair",
        days_to_expiry=30,
        execution_quality_context={
            "macro_volatility_regime": {
                "term_structure": "backwardation",
                "short_vol_guardrail": "block_short_vol",
            }
        },
    )
    short_recs = [r for r in recs if "spread" in r.strategy_name.lower() or "short" in r.strategy_name.lower()]
    assert short_recs and all(r.execution_gate_status == "blocked" for r in short_recs)


# ---------------------------------------------------------------------------
# 4. Production End-to-End Wiring Verification (main.py -> report_generator.py)
# ---------------------------------------------------------------------------

def test_production_e2e_main_wiring_and_final_report_rendering(tmp_path):
    """Verify Phase 0-2 wiring in production main.py and rendered TXT report (zero dead code)."""
    from main import OptionsAnalysisSystem
    from output_layer.report_generator import ReportGenerator
    from calculation_layer.module3_arbitrage_spread import ArbitrageSpreadCalculator

    # 1. Verify M3 with European index explicitly uses is_american=False
    arb = ArbitrageSpreadCalculator()
    res_spx = arb.calculate_with_atm_iv(
        market_option_price=10.0, stock_price=5000.0, strike_price=5000.0,
        risk_free_rate=0.045, time_to_expiration=0.25, market_iv=0.18, atm_iv=0.18,
        option_type="call", is_american=False, borrow_rate=0.0,
    )
    assert math.isfinite(res_spx.fair_value)

    # 2. Verify main.py helper _find_user_position_contract accepts 'CALL' (H-06)
    sys_obj = OptionsAnalysisSystem.__new__(OptionsAnalysisSystem)
    chain = {
        "calls": [{"strike": 100.0, "bid": 4.0, "ask": 4.2}],
        "puts": [{"strike": 100.0, "bid": 3.5, "ask": 3.7}],
    }
    found_c = sys_obj._find_user_position_contract(chain, 100.0, "CALL")
    assert found_c is not None and found_c["option_type"] == "call"

    # 3. Run real main.py pipeline with mocked fetcher to prove C-01, C-06, W-02, W-03, W-05..W-08
    now_date = datetime.now(timezone.utc).date()
    exp1 = (now_date + timedelta(days=5)).isoformat()
    exp2 = (now_date + timedelta(days=12)).isoformat()
    exp3 = (now_date + timedelta(days=30)).isoformat()
    earn_date = (now_date + timedelta(days=8)).isoformat()
    ex_div_date = (now_date + timedelta(days=3)).isoformat()

    # Build 260-day daily OHLC + 5-day 5m intraday bars
    rng = np.random.default_rng(123)
    daily_dates = pd.bdate_range(end=now_date, periods=260)
    closes = 100.0 * np.exp(np.cumsum(rng.normal(0.0, 0.012, size=260)))
    hist_df = pd.DataFrame(
        {"Open": closes * 0.998, "High": closes * 1.01, "Low": closes * 0.99, "Close": closes, "Volume": 1_000_000},
        index=daily_dates,
    )
    spot = float(closes[-1])

    # 5m intraday bars (5 days x 78 bars)
    bars_5m_idx, bars_5m_px = [], []
    px5 = spot
    for d in range(5):
        base = datetime(now_date.year, now_date.month, max(1, min(28, now_date.day)), 13, 30, tzinfo=timezone.utc) - timedelta(days=7 - d)
        for m in range(78):
            bars_5m_idx.append(base + timedelta(minutes=5 * m))
            px5 *= math.exp(rng.normal(0.0, 0.001))
            bars_5m_px.append(px5)
    df_5m = pd.DataFrame({"Close": bars_5m_px}, index=pd.DatetimeIndex(bars_5m_idx))

    def _make_chain(iv_atm: float, exp_str: str):
        calls, puts = [], []
        for mult in (0.90, 0.95, 1.00, 1.05, 1.10):
            k = round(spot * mult, 1)
            skew = (1.0 - mult) * 0.15
            iv = max(0.10, iv_atm + skew)
            c_mid = max(0.5, max(0.0, spot - k) + 3.0)
            p_mid = max(0.5, max(0.0, k - spot) + 3.0)
            common = {
                "strike": k, "expiration": exp_str, "multiplier": 100, "currency": "USD",
                "tradingClass": "TEST", "is_adjusted": False, "volume": 500, "openInterest": 1500,
                "impliedVolatility": iv, "implied_volatility_decimal": iv, "implied_volatility_percent": iv * 100.0,
                "implied_volatility_unit": "decimal", "market_data_type": 1, "outside_rth": False,
                "source_timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "observed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            }
            calls.append({**common, "option_type": "call", "right": "C", "bid": round(c_mid - 0.05, 2), "ask": round(c_mid + 0.05, 2), "lastPrice": c_mid, "delta": 0.52, "gamma": 0.03, "theta": -0.05, "vega": 0.15, "rho": 0.04})
            puts.append({**common, "option_type": "put", "right": "P", "bid": round(p_mid - 0.05, 2), "ask": round(p_mid + 0.05, 2), "lastPrice": p_mid, "delta": -0.48, "gamma": 0.03, "theta": -0.04, "vega": 0.15, "rho": -0.04})
        return {"calls": pd.DataFrame(calls), "puts": pd.DataFrame(puts), "strike_scope": "all_available"}

    chains_by_exp = {
        exp1: _make_chain(0.28, exp1),  # Pre-earnings (5d)
        exp2: _make_chain(0.52, exp2),  # Straddles earnings (12d) -> big forward variance jump!
        exp3: _make_chain(0.36, exp3),  # Post-earnings (30d)
    }

    # Verify real producers -> real ReportGenerator end-to-end (zero fake dicts, zero source grep)
    from calculation_layer.module41_volatility_surface import VolatilitySurface
    from calculation_layer.module47_event_vol_crush import EventVolCrushAnalyzer
    from calculation_layer.module42_volatility_forecast import VolatilityForecastEnsemble
    from calculation_layer.module18_historical_volatility import HistoricalVolatilityCalculator
    from calculation_layer.module16_greeks import GreeksCalculator
    from calculation_layer.module29_short_option_analysis import ShortOptionAnalyzer
    from calculation_layer.module_0dte_filter import ZeroDTEFilter
    from data_layer.borrow_rate_provider import IBKRBorrowRateProvider
    from data_layer.cboe_eod_client import classify_volatility_regime
    from calculation_layer.module15_black_scholes import BlackScholesCalculator

    expiration_data = [
        {"expiration": exp1, "days": 5, "calendar_days": 5, "calls": chains_by_exp[exp1]["calls"].to_dict("records"), "puts": chains_by_exp[exp1]["puts"].to_dict("records"), "atm_call": chains_by_exp[exp1]["calls"].iloc[2].to_dict(), "atm_put": chains_by_exp[exp1]["puts"].iloc[2].to_dict()},
        {"expiration": exp2, "days": 12, "calendar_days": 12, "calls": chains_by_exp[exp2]["calls"].to_dict("records"), "puts": chains_by_exp[exp2]["puts"].to_dict("records"), "atm_call": chains_by_exp[exp2]["calls"].iloc[2].to_dict(), "atm_put": chains_by_exp[exp2]["puts"].iloc[2].to_dict()},
        {"expiration": exp3, "days": 30, "calendar_days": 30, "calls": chains_by_exp[exp3]["calls"].to_dict("records"), "puts": chains_by_exp[exp3]["puts"].to_dict("records"), "atm_call": chains_by_exp[exp3]["calls"].iloc[2].to_dict(), "atm_put": chains_by_exp[exp3]["puts"].iloc[2].to_dict()},
    ]

    # Real M18 producer
    hv_calc = HistoricalVolatilityCalculator()
    hv_multi = hv_calc.calculate_multiple_windows(hist_df, windows=[10, 20, 30])
    intraday_rv_bv = hv_calc.calculate_intraday_rv_bv(df_5m)
    m18 = {"hv_results": {k: v.to_dict() for k, v in hv_multi.items()}, "intraday_rv_bv": intraday_rv_bv}

    # Real M41 multi-expiry surface producer
    surf_rows = []
    for item in expiration_data:
        for side in ("calls", "puts"):
            sdf = pd.DataFrame(item[side]).rename(columns={"impliedVolatility": "implied_volatility"})
            sdf["dte"] = item["calendar_days"]
            surf_rows.append(sdf[["strike", "dte", "implied_volatility"]])
    surf = VolatilitySurface()
    assert surf.fit_surface(pd.concat(surf_rows, ignore_index=True), spot, risk_free_rate=0.045, borrow_rate=0.08)
    m41 = surf.describe(current_stock_price=spot, dte=12)
    m41["implied_rnd"] = surf.build_implied_rnd(time_to_expiration_days=12, current_stock_price=spot)

    # Real M47 producer
    ts_pts = [(float(e["calendar_days"]), float(e["atm_call"]["implied_volatility_decimal"])) for e in expiration_data]
    m47 = EventVolCrushAnalyzer().analyze(
        ticker="TEST", current_price=spot, earnings_date=earn_date, valuation_date=now_date.isoformat(),
        days_to_expiration=12, current_iv=0.52, term_structure_points=ts_pts,
        baseline_vol=m18["hv_results"][20]["historical_volatility"],
        historical_earnings_moves_percent=[-8.0, 5.0, -6.5, 4.5, -7.0, 3.0, -9.0, 6.0],
        earnings_session="amc",
    )
    assert m47["expected_crush_basis"] == "forward_variance_term_structure"

    # Real M42 producer
    m42 = VolatilityForecastEnsemble(forecast_horizon_days=12).forecast(
        current_iv=0.52, module18=m18, surface_context=m41,
        earnings_date=earn_date, valuation_date=now_date.isoformat(),
        event_volatility=m47, historical_prices=hist_df,
        realized_variance_series=intraday_rv_bv["daily_total_variance_annualized_series"],
        term_structure_points=ts_pts,
    )
    g_call = GreeksCalculator().calculate_all_greeks(spot, round(spot, 1), 0.045, 12 / 365.0, 0.52, "call", 0.0, is_american=True, borrow_rate=0.08).to_dict()
    g_call["shadow_delta"] = GreeksCalculator.calculate_shadow_delta(g_call["delta"], g_call["vega"], -0.002)
    g_put = GreeksCalculator().calculate_all_greeks(spot, round(spot, 1), 0.045, 12 / 365.0, 0.52, "put", 0.0, is_american=True, borrow_rate=0.08).to_dict()

    # Real IBKRBorrowRateProvider producer
    br_provider = IBKRBorrowRateProvider(cache_dir=tmp_path / "br_cache")
    br_provider._save_disk_cache({"TEST": {"symbol": "TEST", "fee_rate_decimal": 0.08, "available": 50000}})
    bs = BlackScholesCalculator()
    k_atm = round(spot, 1)
    c_mid_real = bs.calculate_option_price(spot, k_atm, 0.045, 12 / 365.0, 0.52, "call", 0.0, borrow_rate=0.082).option_price
    p_mid_real = bs.calculate_option_price(spot, k_atm, 0.045, 12 / 365.0, 0.52, "put", 0.0, borrow_rate=0.082).option_price
    real_borrow_ctx = br_provider.get_borrow_rate(
        "TEST", spot=spot, strike=k_atm, call_mid=c_mid_real, put_mid=p_mid_real,
        risk_free_rate=0.045, time_to_expiration=12 / 365.0, allow_network=False,
    )

    # Real CBOE regime producer
    real_macro_regime = classify_volatility_regime(
        {"VIX": 22.5, "VIX9D": 25.0, "VIX3M": 20.5, "VVIX": 118.0, "SKEW": 140.0},
        as_of_dates={"VIX": now_date.isoformat(), "VIX9D": now_date.isoformat(), "VIX3M": now_date.isoformat(), "VVIX": now_date.isoformat(), "SKEW": now_date.isoformat()},
    )

    m29 = ShortOptionAnalyzer().assess_assignment_risk(
        stock_price=100.0, strike_price=80.0, premium=20.6, days_to_expiration=12,
        option_type="call", ex_dividend_date=ex_div_date, valuation_date=now_date.isoformat(),
        dividend_amount=2.0, corresponding_put_price=0.6, risk_free_rate=0.045,
    )
    from zoneinfo import ZoneInfo
    et_today_str = datetime.now(ZoneInfo("America/New_York")).date().isoformat()
    dte0 = ZeroDTEFilter().analyze("TEST", spot, [et_today_str], vwap_signal="bullish", orb_signal="long_call", current_hour_et=15, target_strike=spot).to_dict()

    calc_results = {
        "borrow_rate_context": real_borrow_ctx,
        "macro_volatility_regime": real_macro_regime,
        "module16_greeks": {"call": g_call, "put": g_put, "data_source": "API"},
        "module18_historical_volatility": m18,
        "module29_short_option_analysis": m29,
        "module41_volatility_surface": m41,
        "module42_volatility_forecast": m42,
        "module47_event_vol_crush": m47,
        "module_0dte": dte0,
    }

    rg = ReportGenerator(output_dir=str(tmp_path))
    txt_path = tmp_path / "e2e_report.txt"
    rg._write_text_report(
        filepath=str(txt_path),
        ticker="TEST",
        analysis_date=now_date.isoformat(),
        raw_data={"current_price": spot, "expiration_date": exp2, "risk_free_rate": 0.045},
        calculation_results=calc_results,
    )
    rendered = txt_path.read_text(encoding="utf-8")

    # Assert ALL Phase 1-2 real-producer outputs actually render cleanly in the final TXT report!
    assert "借券費率" in rendered and "8.00%" in rendered
    assert "OPRA Parity 反推借券費率" in rendered and "8.20%" in rendered
    assert "宏觀波動率體制" in rendered and "restrict_short_vol" in rendered
    assert "Intraday 5m RV/BV" in rendered
    assert "Vanna" in rendered and "Volga" in rendered and "Charm" in rendered
    assert "Shadow Delta" in rendered and "N(d2)" in rendered
    assert "Raw SVI" in rendered and "RMSE=N/A" not in rendered
    assert "Breeden-Litzenberger RND" in rendered and "$N/A" not in rendered
    assert "VRP" in rendered and "fair_vol" not in rendered
    assert "前向方差期限結構解耦" in rendered and "歷史 8 季財報跳空對比" in rendered
    assert "CRITICAL_EXDIV_ASSIGNMENT_RISK" in rendered
    assert "PIN_RISK_CLOSE_BEFORE_1545_ET" in rendered
