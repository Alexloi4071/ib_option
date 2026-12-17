from datetime import datetime, timezone
from unittest.mock import Mock

import pytest

from calculation_layer.cross_ticker_ranker import _candidate_timing
from calculation_layer.entry_exit_timing import evaluate_entry_exit_timing
from calculation_layer.module29_short_option_analysis import ShortOptionAnalyzer
from calculation_layer.option_candidate_comparator import OptionCandidateComparator
from calculation_layer.pipeline_option_diagnostics import OptionPipelineDiagnostics

FROZEN_TEST_NOW = '2026-12-07T10:00:00-05:00'
pytestmark = pytest.mark.usefixtures('frozen_clock')

def test_timing_waits_for_event_and_wide_spread():
    result = evaluate_entry_exit_timing(spread_pct=12, event_days=1, iv_crush_risk="high")
    assert result["status"] == "wait"
    assert "wide_bid_ask_spread" in result["reasons"]
    assert result["manual_review_required"] is True

def test_timing_ready_for_clean_setup():
    result = evaluate_entry_exit_timing(spread_pct=4, days_to_expiration=30)
    assert result["status"] == "ready"


def test_timing_reports_iv_realized_trend_trigger_and_roll_rules():
    result = evaluate_entry_exit_timing(
        iv_percentile=88,
        implied_vol_pct=48,
        realized_vol_pct=30,
        trend_confirmation=False,
        direction="bullish",
        current_price=100,
        entry_trigger=105,
        days_to_expiration=10,
        is_short_premium=True,
        iv_crush_risk="high",
    )
    assert result["status"] == "wait"
    assert "iv_rich_vs_realized" in result["reasons"]
    assert "trend_not_confirmed" in result["reasons"]
    assert result["entry_trigger"]["status"] == "waiting"
    assert "near_expiry_review" in result["roll_conditions"]


def test_breakeven_outside_expected_move_only_waits_for_longs():
    inputs = {"expected_move_pct": 5, "breakeven_move_pct": -8}
    long = evaluate_entry_exit_timing(**inputs)
    short = evaluate_entry_exit_timing(is_short_premium=True, **inputs)
    assert long["status"] == "wait"
    assert "breakeven_beyond_expected_move" in long["reasons"]
    assert short["status"] == "ready"
    assert "breakeven_beyond_expected_move" not in short["reasons"]
    assert evaluate_entry_exit_timing(is_short_premium=True, spread_pct=15, **inputs)["status"] == "wait"


@pytest.mark.parametrize("strategy, direction, status", [
    ("long_call", "above", "triggered"), ("long_put", "below", "waiting"),
    ("short_put", "above", "triggered"), ("short_call", "below", "waiting"),
])
def test_entry_triggers_use_strategy_direction(strategy, direction, status):
    option_type = strategy.split("_")[1]
    strike = 110 if option_type == "call" else 100
    right = "C" if option_type == "call" else "P"
    observed_at = datetime(2026, 12, 7, 15, 0, tzinfo=timezone.utc).isoformat()
    identity = {
        "conId": 12345, "right": right, "strike": strike,
        "expiration": "2026-12-31", "multiplier": 100, "currency": "USD",
    }
    contract = {
        **identity,
        "contract_identity": dict(identity),
        "entry_trigger": 100,
        "bid": 2.0, "bid_size": 10, "ask": 2.05, "ask_size": 10,
        "multiplier": 100, "market_data_type": 1,
        "quote_freshness": "observed_recent", "quote_quality_warnings": [],
        "data_source": "IBKR option snapshot", "exchange": "CBOE",
        "quote_condition": "firm", "quote_condition_available": True,
        "quote_condition_source": "ibkr_ticker", "outside_rth": False,
        "quote_observed_at": observed_at, "observed_at": observed_at,
        "open_interest": 1000, "open_interest_as_of": "2026-12-04T16:00:00-05:00",
        "open_interest_as_of_source": "saved_local_oi_history",
        "open_interest_age_days": 1,
    }
    direct = evaluate_entry_exit_timing(direction=strategy, current_price=105, entry_trigger=100)
    ranker = _candidate_timing(contract, strategy, "2026-12-31", current_price=105,
                               spread_pct=2.5, evaluation_time=datetime(2026, 12, 7, tzinfo=timezone.utc))
    payoff = OptionPipelineDiagnostics()._build_single_leg_payoff(
        strategy, option_type, [contract], 105,
        {strategy: {"top_recommendations": [{"strike": strike}]}},
    )
    for timing in (direct, ranker, payoff["entry_exit_timing"]):
        assert timing["entry_trigger"]["direction"] == direction
        assert timing["entry_trigger"]["status"] == status


@pytest.mark.parametrize("contractual_ev, adjusted_ev, factor", [
    (-500.0, -600.0, 1.2), (500.0, 400.0, 0.8),
])
def test_short_assignment_penalty_reduces_ev_for_both_signs(monkeypatch, contractual_ev, adjusted_ev, factor):
    monkeypatch.setattr(ShortOptionAnalyzer, "assess_assignment_risk",
                        lambda self, **kwargs: {"assignment_penalty": 20.0, "assignment_risk_level": "Low"})
    engine = Mock()
    engine.evaluate_option_trade.return_value = {
        "status": "available",
        "expected_value_per_contract": contractual_ev,
        "contractual_expected_value_per_contract": contractual_ev,
        "expected_value_before_overlays_per_contract": contractual_ev,
    }
    observed_at = datetime.now(timezone.utc).isoformat()
    comparison = OptionCandidateComparator(expected_value_engine=engine).compare(
        expiration_data=[{"expiration": "2026-12-31", "calendar_days": 31,
                          "time_to_expiration_years": 31/365,
                          "puts": [{"strike": 95, "bid": 2, "ask": 2.1, "multiplier": 100,
                                    "conId": 12345, "currency": "USD", "is_adjusted": False,
                                    "bid_size": 10, "ask_size": 10,
                                    "market_data_type": 1, "data_source": "IBKR option snapshot",
                                    "exchange": "CBOE", "quote_condition": "firm",
                                    "quote_condition_available": True,
                                    "quote_condition_source": "ibkr_ticker",
                                    "quote_observed_at": observed_at,
                                    "observed_at": observed_at,
                                    "openInterest": 1000,
                                    "open_interest_as_of": "2026-12-04T16:00:00-05:00",
                                    "open_interest_as_of_source": "saved_local_oi_history",
                                    "open_interest_age_days": 1,
                                    "implied_volatility_decimal": .30}], "calls": []}],
        current_price=100,
        fallback_volatility=.30,
        account_context={"cash_secured": True, "assignment_capital_available": 10000},
    )
    candidate = next(row for row in comparison["candidates"] if row["strategy"] == "short_put")
    assert candidate["assignment_adjusted_expected_value_per_contract"] == pytest.approx(adjusted_ev)
    assert candidate["assignment_adjustment_factor"] == pytest.approx(factor)
