"""Regression tests for quant_risk_audit_v3.md Batch C (24 MEDIUM items)."""

from __future__ import annotations

import math
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from calculation_layer.american_option_pricer import (
    AmericanOptionPricer,
    dividends_before_expiration,
)
from calculation_layer.expected_value_engine import ExpectedValueEngine
from calculation_layer.ibkr_quote_quality import _finite_number, _is_missing
from calculation_layer.module15_black_scholes import BlackScholesCalculator
from calculation_layer.module16_greeks import GreeksCalculator
from calculation_layer.module17_implied_volatility import ImpliedVolatilityCalculator
from calculation_layer.module22_optimal_strike import OptimalStrikeCalculator
from calculation_layer.module28_position_calculator import PositionCalculator
from calculation_layer.module2_fair_value import FairValueCalculator
from calculation_layer.module39_position_tracker import PositionTracker
from calculation_layer.module40_overnight_monitor import OvernightMonitor
from calculation_layer.pnl_error_attribution import attribute_trade_outcome
from calculation_layer.portfolio_risk_evaluator import (
    apply_ibkr_margin_delta,
    evaluate_portfolio_risk,
)
from data_layer.data_validator import DataValidator
from data_layer.field_validation import finite_number


def test_a1_06_standalone_american_vega_rho_clamped():
    calc = GreeksCalculator()
    v = calc.calculate_vega(
        stock_price=100.0,
        strike_price=100.0,
        risk_free_rate=0.05,
        time_to_expiration=0.5,
        volatility=4.995,
        option_type="call",
        is_american=True,
    )
    r = calc.calculate_rho(
        stock_price=100.0,
        strike_price=100.0,
        risk_free_rate=0.495,
        time_to_expiration=0.5,
        volatility=0.30,
        option_type="put",
        is_american=True,
    )
    assert math.isfinite(v)
    assert math.isfinite(r)


def test_a1_07_zero_discrete_dividend_does_not_suppress_q():
    assert dividends_before_expiration([(0.25, 0.0)], 1.0) == []
    calc = GreeksCalculator()
    adj_s, adj_q = calc._adjust_european_dividend_inputs(100.0, 0.04, 1.0, 0.03, [(0.5, 0.0)])
    assert adj_s == 100.0
    assert adj_q == 0.03


def test_a1_08_find_atm_option_skips_nan_iv():
    iv_calc = ImpliedVolatilityCalculator()
    options = [
        {"strike": 100.0, "impliedVolatility": float("nan")},
        {"strike": 101.0, "impliedVolatility": 0.25, "implied_volatility_unit": "decimal"},
    ]
    res = iv_calc._find_atm_option(options, 100.0, "call")
    assert res is not None
    assert math.isclose(res.strike_price, 101.0)


def test_a1_09_cross_greeks_tiny_vol_return_zero():
    calc = GreeksCalculator()
    assert calc.calculate_vanna(100, 100, 0.04, 0.5, 1e-11) == 0.0
    assert calc.calculate_volga(100, 100, 0.04, 0.5, 1e-11) == 0.0
    assert calc.calculate_charm(100, 100, 0.04, 0.5, 1e-11, "call") == 0.0


def test_a1_10_bs_d1_d2_exact_atm_expiry_symmetric():
    bs = BlackScholesCalculator()
    assert bs.calculate_d1_d2(100.0, 100.0, 0.04, 0.0, 0.25) == (0.0, 0.0)
    assert bs.calculate_d1_d2(100.0, 100.0, 0.0, 0.5, 0.0) == (0.0, 0.0)


def test_a1_11_crr_direct_validation():
    pricer = AmericanOptionPricer()
    with pytest.raises(ValueError):
        pricer.price_binomial_tree(100.0, 100.0, 0.5, 0.04, 0.25, "call", q=-0.05)
    with pytest.raises(ValueError):
        pricer.price_binomial_tree(100.0, 100.0, 0.5, 0.04, 0.25, "call", q=True)  # type: ignore[arg-type]


def test_a1_12_module2_validation_allows_neg_rate_blocks_nan_bool():
    calc = FairValueCalculator()
    assert calc._validate_inputs(100.0, -1.0, days_to_expiration=30) is True
    assert calc._validate_inputs(100.0, float("nan"), days_to_expiration=30) is False
    assert calc._validate_inputs(True, 4.0, days_to_expiration=30) is False  # type: ignore[arg-type]


def test_a2_07_field_validation_and_quote_quality_reject_dblmax_bool():
    dbl_max = 1.7976931348623157e308
    assert finite_number(dbl_max) is None
    assert _is_missing(False) is False
    assert _finite_number(True) is None
    assert _finite_number(dbl_max) is None


def test_a2_09_validate_expiration_date_uses_et_today():
    today_et = datetime.now(ZoneInfo("America/New_York")).date().isoformat()
    assert DataValidator.validate_expiration_date(today_et) is True


def test_a2_12_pnl_error_attribution_rejects_invalid_multiplier():
    for bad in (None, 0, -10, True):
        res = attribute_trade_outcome(
            strategy="long_call",
            entry_underlying=100.0,
            exit_underlying=105.0,
            entry_option_premium=2.0,
            exit_option_premium=4.0,
            contract_multiplier=bad,  # type: ignore[arg-type]
        )
        assert res["status"] == "unavailable"
        assert res["reason"] == "missing_contract_multiplier"


def test_a3_04_position_tracker_suppresses_wide_spread_and_unknown_freshness():
    tracker = PositionTracker()
    wide = tracker.evaluate_position(
        ticker="META",
        current_price=500.0,
        strike=500.0,
        option_type="call",
        days_to_expiry=30,
        premium=5.0,
        greeks={},
        contract_quote={
            "bid": 0.05,
            "ask": 5.00,
            "market_data_type": 1,
            "freshness": "fresh",
        },
        position_side="long",
    )
    assert wide["contract_quote"]["exit_value"] is None

    unknown = tracker.evaluate_position(
        ticker="META",
        current_price=500.0,
        strike=500.0,
        option_type="call",
        days_to_expiry=30,
        premium=5.0,
        greeks={},
        contract_quote={
            "bid": 2.0,
            "ask": 2.1,
            "market_data_type": 1,
            "freshness": "unknown",
        },
        position_side="long",
    )
    assert unknown["contract_quote"]["exit_value"] is None


def test_a3_05_06_07_module28_case_commission_buying_power_and_cap():
    calc = PositionCalculator(total_capital=10000.0, currency="USD")
    res_long = calc.calculate_position(
        option_premium=2.0,
        risk_level="moderate",
        strategy_type="Long Call",
        contract_multiplier=100,
        commission_per_contract=1.50,
    )
    assert res_long["status"] in {"success", "skipped"}
    assert res_long["option_info"]["sizing_basis"] == "premium_debit"
    assert math.isclose(res_long["option_info"]["cost_per_contract"], 201.50, abs_tol=0.01)

    res_bp = calc.calculate_position(
        option_premium=2.0,
        risk_level="aggressive",
        strategy_type="long_call",
        contract_multiplier=100,
        available_buying_power=400.0,
    )
    assert res_bp["position_recommendation"]["max_contracts"] == 2

    res_short = calc.calculate_position(
        option_premium=2.0,
        risk_level="moderate",
        strategy_type="Short Call",
        strike_price=100.0,
        margin_per_contract=2000.0,
        contract_multiplier=100,
    )
    assert res_short["risk_analysis"]["max_loss_status"] == "unlimited"

    multi = calc.calculate_multiple_positions(
        [{"ticker": "SPY", "strategy": "long_call", "premium": 1.0, "contract_multiplier": 100}],
        risk_level="aggressive",
    )
    # 15% of 10,000 = $1,500 cap (not 50%/3 = $1,666.67)
    assert multi["positions"][0]["contracts"] <= 15


def test_a3_08_09_portfolio_risk_case_qty_and_nan_guards():
    res = evaluate_portfolio_risk(
        [],
        candidate={
            "strategy": "Short Call",
            "strike": 100.0,
            "multiplier": 100,
            "quantity": -2,
            "currency": "USD",
            "greeks": {"delta": float("nan")},
        },
        limits={"max_abs_delta": 10.0},
    )
    assert res["assignment_capital_required"] == 20000.0
    assert "delta_limit" in res["risk_breaches"]
    assert "short_call_unlimited_upside_risk" in res["risk_warnings"]

    res_margin = apply_ibkr_margin_delta(
        {"margin_headroom_before_estimate": 5000.0, "risk_status": "ok"},
        {"status": "available", "values": {"init_margin_change": float("nan")}},
    )
    assert res_margin["broker_margin_delta_status"] == "unavailable"


def test_a4_01_02_module22_handles_nan_volume_and_none_strike():
    analyzer = OptimalStrikeCalculator()
    assert (
        analyzer._chain_is_quote_only_snapshot(
            [{"strike": 100.0, "volume": float("nan"), "openInterest": float("nan")}]
        )
        is False
    )


def test_a4_03_expected_value_rejects_none_and_extreme_vol():
    engine = ExpectedValueEngine()
    for vol in (None, float("nan"), 0.0, 10.0):
        res = engine.evaluate_option_trade(
            strategy_type="long_call",
            option_type="call",
            current_price=100.0,
            strike=100.0,
            premium=5.0,
            days_to_expiration=30,
            annualized_volatility=vol,
        )
        assert res["status"] == "unavailable"


def test_a4_04_module40_extract_atm_ivs_sorts_by_spot_and_handles_gt_1():
    mon = OvernightMonitor()
    chain = {
        "underlying_price": 100.0,
        "calls": [
            {"strike": 50.0, "impliedVolatility": 0.90},
            {"strike": 55.0, "impliedVolatility": 0.85},
            {"strike": 60.0, "impliedVolatility": 0.80},
            {"strike": 65.0, "impliedVolatility": 0.75},
            {"strike": 70.0, "impliedVolatility": 0.70},
            {"strike": 99.0, "impliedVolatility": 1.05},
            {"strike": 100.0, "impliedVolatility": 1.05},
            {"strike": 101.0, "impliedVolatility": 1.05},
        ],
        "puts": [],
    }
    call_iv, put_iv = mon._extract_atm_ivs(chain)
    assert call_iv is not None and math.isclose(call_iv, 105.0, abs_tol=1.0)
    assert put_iv is None
