"""Regression tests for quant_risk_audit_v3.md Batch D (13 LOW items +收尾)."""

from __future__ import annotations

import math
from datetime import datetime, timezone

import pytest

from calculation_layer.entry_exit_timing import evaluate_entry_exit_timing
from calculation_layer.module17_implied_volatility import ImpliedVolatilityCalculator
from calculation_layer.module18_historical_volatility import HistoricalVolatilityCalculator
from calculation_layer.module19_put_call_parity import PutCallParityValidator
from calculation_layer.module25_volatility_smile import VolatilitySmileAnalyzer
from calculation_layer.module28_position_calculator import PositionCalculator
from calculation_layer.module39_position_tracker import PositionTracker
from calculation_layer.module7_long_call import LongCallCalculator
from calculation_layer.strategy_recommendation import StrategyRecommender
from calculation_layer.volatility_units import percent_vol
from utils.options_calendar import time_to_option_expiration_years


def test_a1_13_module25_assess_iv_environment_distinguishes_skew():
    analyzer = VolatilitySmileAnalyzer()
    assert analyzer._assess_iv_environment(10.0, 0.05, "skew") == "put_skew"
    assert analyzer._assess_iv_environment(10.0, -0.05, "skew") == "call_skew"
    assert analyzer._assess_iv_environment(10.0, 0.05, "smile") == "steep_smile"


def test_a1_14_module19_rejects_discrete_div_pv_ge_spot():
    checker = PutCallParityValidator()
    with pytest.raises(ValueError):
        checker.validate_parity(
            stock_price=100.0,
            strike_price=100.0,
            call_price=10.0,
            put_price=10.0,
            risk_free_rate=0.04,
            time_to_expiration=1.0,
            discrete_dividends=[(0.5, 150.0)],
        )


def test_a1_15_module17_rejects_bool_inputs():
    calc = ImpliedVolatilityCalculator()
    assert calc._validate_inputs(True, 100.0, 100.0, 0.04, 0.5) is False  # type: ignore[arg-type]


def test_a1_16_volatility_units_percent_vol_respects_max_decimal():
    assert percent_vol(50.0, explicit_decimal=True) is None
    assert math.isclose(percent_vol(0.35, explicit_decimal=True), 35.0)


def test_a1_17_options_calendar_converts_non_et_datetime():
    # 2026-12-18 02:00 UTC is 2026-12-17 21:00 ET (not yet expiry close of 2026-12-18)
    exp_utc = datetime(2026, 12, 18, 2, 0, tzinfo=timezone.utc)
    now_et_same_day = datetime(2026, 12, 17, 15, 0, tzinfo=timezone.utc)
    years = time_to_option_expiration_years(exp_utc, now=now_et_same_day)
    assert years > 0.0


def test_a1_18_module18_iv_hv_ratio_rejects_nan_and_inf():
    calc = HistoricalVolatilityCalculator()
    with pytest.raises(ValueError):
        calc.calculate_iv_hv_ratio(float("nan"), 0.25)
    with pytest.raises(ValueError):
        calc.calculate_iv_hv_ratio(0.30, float("inf"))


def test_a4_07_entry_exit_timing_ignores_nan():
    res = evaluate_entry_exit_timing(spread_pct=float("nan"), days_to_expiration=None)
    assert res["status"] == "unavailable"


def test_a4_08_misc_boundary_guards():
    assert LongCallCalculator._validate_inputs(100.0, float("nan"), 105.0) is False
    assert LongCallCalculator._validate_inputs(True, 2.0, 105.0) is False  # type: ignore[arg-type]
    assert StrategyRecommender._safe_float(float("nan")) is None
    assert StrategyRecommender._safe_float(True) is None

    tracker = PositionTracker()
    res = tracker.evaluate_position(
        ticker="META",
        current_price=500.0,
        strike=500.0,
        option_type="call",
        days_to_expiry=None,
        premium=5.0,
        greeks={},
        contract_quote={"bid": 4.9, "ask": 5.1, "market_data_type": 1, "freshness": "fresh"},
        position_side="long",
    )
    assert res["days_to_expiry"] is None
    assert res["management"]["roll_review_due"] is None

    calc = PositionCalculator(total_capital=10000.0, currency="USD")
    penny = calc.calculate_position(
        option_premium=0.01,
        risk_level="aggressive",
        strategy_type="long_call",
        contract_multiplier=100,
    )
    assert penny["stop_loss"]["stop_loss_price"] >= 0.01
