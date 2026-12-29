import math
from statistics import NormalDist

import pytest

from calculation_layer.expected_value_engine import ExpectedValueEngine, ScenarioPoint


def test_regime_conditioned_ev_rewards_cheap_surface_for_long_premium():
    engine = ExpectedValueEngine()

    base = engine.evaluate_option_trade(
        current_price=100.0,
        strike=100.0,
        premium=3.0,
        option_type="call",
        strategy_type="long_call",
        days_to_expiration=35,
        annualized_volatility=0.28,
        direction_bias="bullish",
        direction_strength=0.45,
        contract_multiplier=100,
        iv_hv_ratio=1.0,
    )
    cheap_surface = engine.evaluate_option_trade(
        current_price=100.0,
        strike=100.0,
        premium=3.0,
        option_type="call",
        strategy_type="long_call",
        days_to_expiration=35,
        annualized_volatility=0.28,
        direction_bias="bullish",
        direction_strength=0.45,
        contract_multiplier=100,
        iv_hv_ratio=0.78,
        surface_dislocation_percent_points=-5.0,
    )

    assert base["status"] == "available"
    assert cheap_surface["model_version"] == "regime_conditioned_v4_full_tail_grid"
    assert cheap_surface["surface_dislocation_adjustment_per_contract"] > 0
    assert cheap_surface["variance_premium_adjustment_per_contract"] > 0
    assert cheap_surface["expected_value_per_contract"] > base["expected_value_per_contract"]
    assert cheap_surface["regime_context"]["volatility_regime"] == "cheap_iv"
    assert cheap_surface["payoff_p05_per_contract"] < cheap_surface["payoff_p95_per_contract"]
    assert 0.0 <= cheap_surface["probability_of_touch"] <= 1.0
    assert cheap_surface["probability_sources"]["historical"] is None
    horizons = engine.evaluate_option_trade(current_price=100, strike=100, premium=3, option_type="call", strategy_type="long_call", days_to_expiration=35, annualized_volatility=.28, holding_horizons_days=[7, 14, 35])["holding_horizon_scenarios"]
    assert [item["days"] for item in horizons] == [7, 14, 35]


def test_touch_and_expiry_probabilities_share_the_same_path_scenarios():
    call = ExpectedValueEngine().evaluate_option_trade(
        current_price=100.0,
        strike=105.0,
        premium=3.0,
        option_type="call",
        strategy_type="long_call",
        days_to_expiration=35,
        annualized_volatility=0.35,
        direction_bias="bullish",
        direction_strength=0.6,
    )
    put = ExpectedValueEngine().evaluate_option_trade(
        current_price=100.0,
        strike=95.0,
        premium=3.0,
        option_type="put",
        strategy_type="long_put",
        days_to_expiration=35,
        annualized_volatility=0.35,
        direction_bias="bearish",
        direction_strength=0.6,
    )

    assert call["probability_of_touch_strike"] >= call["probability_of_finishing_itm"]
    assert put["probability_of_touch_strike"] >= put["probability_of_finishing_itm"]
    assert call["probability_of_touch_method"] == "terminal_scenario_weighted_brownian_bridge"
    assert "not empirically calibrated" in " ".join(call["notes"])


def test_direction_moves_scenarios_without_tilting_scenario_weights():
    # FIX-04 / S-02: Baseline carry-only scenario grid must not inflate drift from uncalibrated
    # direction bias or tilt scenario weights.
    engine = ExpectedValueEngine()
    common = {
        "current_price": 100.0,
        "annualized_volatility": 0.30,
        "days_to_expiration": 35,
        "direction_strength": 0.5,
    }
    neutral = engine._scenario_grid(direction_bias="neutral", **common)
    bullish = engine._scenario_grid(direction_bias="bullish", **common)
    bearish = engine._scenario_grid(direction_bias="bearish", **common)

    neutral_weights = [point.probability for point in neutral]
    assert [point.probability for point in bullish] == neutral_weights
    assert [point.probability for point in bearish] == neutral_weights
    expected_neutral = sum(point.probability * point.terminal_price for point in neutral)
    assert sum(point.probability * point.terminal_price for point in bullish) == pytest.approx(expected_neutral, rel=1e-9)
    assert sum(point.probability * point.terminal_price for point in bearish) == pytest.approx(expected_neutral, rel=1e-9)


def test_model_overlays_do_not_change_contractual_pop_or_breakeven():
    engine = ExpectedValueEngine()
    base = engine.evaluate_option_trade(
        current_price=100.0,
        strike=105.0,
        premium=3.0,
        option_type="call",
        strategy_type="long_call",
        days_to_expiration=35,
        annualized_volatility=0.28,
        contract_multiplier=100,
    )
    adjusted = engine.evaluate_option_trade(
        current_price=100.0,
        strike=105.0,
        premium=3.0,
        option_type="call",
        strategy_type="long_call",
        days_to_expiration=35,
        annualized_volatility=0.28,
        contract_multiplier=100,
        surface_dislocation_percent_points=-6.0,
    )

    assert adjusted["expected_value_per_contract"] != base["expected_value_per_contract"]
    assert adjusted["probability_of_profit_at_expiry"] == base["probability_of_profit_at_expiry"]
    assert adjusted["breakeven_price"] == base["breakeven_price"] == 108.0
    assert adjusted["expected_value_per_contract"] == pytest.approx(
        adjusted["expected_value_before_overlays_per_contract"]
        + adjusted["expected_value_overlay_per_contract"]
    )


def test_regime_conditioned_ev_rewards_rich_surface_for_short_premium():
    engine = ExpectedValueEngine()

    base = engine.evaluate_option_trade(
        current_price=100.0,
        strike=105.0,
        premium=2.0,
        option_type="call",
        strategy_type="short_call",
        days_to_expiration=35,
        annualized_volatility=0.25,
        direction_bias="bearish",
        direction_strength=0.35,
        contract_multiplier=100,
        iv_hv_ratio=1.0,
    )
    rich_surface = engine.evaluate_option_trade(
        current_price=100.0,
        strike=105.0,
        premium=2.0,
        option_type="call",
        strategy_type="short_call",
        days_to_expiration=35,
        annualized_volatility=0.25,
        direction_bias="bearish",
        direction_strength=0.35,
        contract_multiplier=100,
        iv_hv_ratio=1.35,
        surface_dislocation_percent_points=6.0,
    )

    assert rich_surface["surface_dislocation_adjustment_per_contract"] > 0
    assert rich_surface["variance_premium_adjustment_per_contract"] > 0
    assert rich_surface["expected_value_per_contract"] > base["expected_value_per_contract"]
    assert rich_surface["regime_context"]["volatility_regime"] == "rich_iv"
    assert rich_surface["regime_context"]["surface_regime"] == "rich_to_surface"


def test_event_crush_reprices_remaining_time_value_symmetrically():
    engine = ExpectedValueEngine()
    trade = dict(
        current_price=100.0,
        strike=100.0,
        premium=4.0,
        option_type="put",
        days_to_expiration=20,
        annualized_volatility=0.42,
        direction_bias="bearish",
        direction_strength=0.45,
        contract_multiplier=100,
        holding_horizons_days=[2, 3, 7, 20],
    )
    event_context = {
        "passes_through_event": True,
        "days_to_event": 3,
        "vol_crush_risk": "high",
        "expected_crush_bias": -0.08,
    }
    long = engine.evaluate_option_trade(
        strategy_type="long_put", event_volatility_context=event_context, **trade
    )
    short = engine.evaluate_option_trade(
        strategy_type="short_put", event_volatility_context=event_context, **trade
    )

    assert long["regime_context"]["event_regime"] == short["regime_context"]["event_regime"] == "high"
    assert long["regime_adjusted_volatility"] == short["regime_adjusted_volatility"]
    assert long["regime_adjusted_volatility"] > long["annualized_volatility"]
    for long_point, short_point in zip(long["scenario_distribution"], short["scenario_distribution"], strict=True):
        assert long_point["terminal_price"] == short_point["terminal_price"]
        assert long_point["probability"] == short_point["probability"]
        assert long_point["payoff_per_share"] == -short_point["payoff_per_share"]
    assert long["event_volatility_adjustment_per_contract"] == short["event_volatility_adjustment_per_contract"] == 0.0
    assert long["expected_value_per_contract"] == -short["expected_value_per_contract"]

    long_holds = {item["days"]: item for item in long["holding_horizon_scenarios"]}
    short_holds = {item["days"]: item for item in short["holding_horizon_scenarios"]}
    for day in (2, 3, 20):
        assert long_holds[day]["event_volatility_adjustment_per_contract"] == 0.0
        assert short_holds[day]["event_volatility_adjustment_per_contract"] == 0.0
    assert long_holds[20]["expected_time_value_per_share"] == 0.0
    assert long_holds[7]["expected_time_value_per_share"] > 0
    assert long_holds[7]["event_volatility_adjustment_per_contract"] < 0
    assert long_holds[7]["event_volatility_adjustment_per_contract"] == -short_holds[7]["event_volatility_adjustment_per_contract"]
    assert long_holds[7]["expected_value_per_contract"] == -short_holds[7]["expected_value_per_contract"]


def test_seven_day_hold_keeps_thirty_eight_days_of_time_value():
    result = ExpectedValueEngine().evaluate_option_trade(
        current_price=100.0,
        strike=100.0,
        premium=2.0,
        option_type="call",
        strategy_type="long_call",
        days_to_expiration=45,
        annualized_volatility=0.30,
        contract_multiplier=100,
        holding_horizons_days=[7, 45],
    )

    early, expiry = result["holding_horizon_scenarios"]
    assert early["remaining_years"] == pytest.approx(38 / 365, abs=1e-8)
    assert early["valuation_method"] == "black_scholes_zero_carry"
    assert early["expected_time_value_per_share"] > 0
    median_stock_price = 100.0 * math.exp(-0.5 * 0.30**2 * 7 / 365)
    sigma_root_time = 0.30 * math.sqrt(38 / 365)
    d1 = math.log(median_stock_price / 100.0) / sigma_root_time + sigma_root_time / 2
    d2 = d1 - sigma_root_time
    normal = NormalDist()
    expected_mark = median_stock_price * normal.cdf(d1) - 100.0 * normal.cdf(d2)
    assert early["payoff_p50_per_contract"] == pytest.approx((expected_mark - 2.0) * 100, abs=0.005)
    assert expiry["expected_time_value_per_share"] == 0.0
    assert expiry["expected_value_per_contract"] == result["expected_value_per_contract"]


def test_short_put_expected_return_uses_max_loss(monkeypatch):
    engine = ExpectedValueEngine()
    monkeypatch.setattr(engine, "_scenario_grid", lambda **kwargs: [ScenarioPoint(0.0, 1.0, 99.2, 0.0, 0.0)])
    result = engine.evaluate_option_trade(
        current_price=100.0,
        strike=100.0,
        premium=1.0,
        option_type="put",
        strategy_type="short_put",
        days_to_expiration=45,
        annualized_volatility=0.30,
        contract_multiplier=100,
    )
    assert result["expected_value_per_contract"] == 20.0
    assert result["expected_return_basis"] == "short_put_max_loss"
    assert result["expected_return_ratio"] == pytest.approx(20 / 9900, abs=0.00005)


def test_unlimited_short_call_does_not_report_return_on_the_entry_premium():
    result = ExpectedValueEngine().evaluate_option_trade(
        current_price=100.0,
        strike=100.0,
        premium=1.0,
        option_type="call",
        strategy_type="short_call",
        days_to_expiration=45,
        annualized_volatility=0.30,
        contract_multiplier=100,
    )
    assert result["expected_return_basis"] == "unlimited_short_call_loss"
    assert result["expected_return_ratio"] is None
    assert result["expected_value_per_contract"] is not None


def test_expected_value_overlay_only_affects_score_through_the_return_ratio(monkeypatch):
    engine = ExpectedValueEngine()
    monkeypatch.setattr(engine, "_scenario_grid", lambda **kwargs: [ScenarioPoint(0.0, 1.0, 103.0, 0.0, 0.0)])
    result = engine.evaluate_option_trade(
        current_price=100.0,
        strike=100.0,
        premium=3.0,
        option_type="call",
        strategy_type="long_call",
        days_to_expiration=45,
        annualized_volatility=0.30,
        iv_hv_ratio=1.25,
        surface_dislocation_percent_points=-3.0,
        contract_multiplier=100,
    )
    assert result["regime_context"]["volatility_regime"] == "rich_iv"
    assert result["regime_context"]["volatility_multiplier"] == 1.0
    assert result["expected_value_before_overlays_per_contract"] == 0.0
    assert result["expected_value_overlay_per_contract"] == 75.0
    assert result["expected_value_per_contract"] == 75.0
    assert result["score_components"]["expected_return_ratio"] == 0.25
    assert result["score_components"]["overlay_adjustment_per_contract"] == 75.0
    assert result["score"] == 50.0 + 0.25 * 32.0 - 0.5 * 32.0


def test_ev_reports_calendar_day_basis_and_allows_explicit_trading_basis():
    engine = ExpectedValueEngine()
    calendar = engine.evaluate_option_trade(
        current_price=100.0,
        strike=105.0,
        premium=3.0,
        option_type="call",
        strategy_type="long_call",
        days_to_expiration=35,
        annualized_volatility=0.28,
    )
    trading = engine.evaluate_option_trade(
        current_price=100.0,
        strike=105.0,
        premium=3.0,
        option_type="call",
        strategy_type="long_call",
        days_to_expiration=35,
        annualized_volatility=0.28,
        time_basis="trading_days",
    )

    assert calendar["time_basis"] == "calendar_days"
    assert calendar["day_count_basis"] == "365 calendar days"
    assert calendar["horizon_years"] == pytest.approx(35 / 365, abs=1e-8)
    assert trading["day_count_basis"] == "252 trading days"
    assert trading["horizon_years"] == pytest.approx(35 / 252, abs=1e-8)
    assert trading["probability_of_touch"] > calendar["probability_of_touch"]


def test_ev_rejects_unknown_time_basis_without_fabricating_output():
    result = ExpectedValueEngine().evaluate_option_trade(
        current_price=100.0,
        strike=100.0,
        premium=3.0,
        option_type="call",
        strategy_type="long_call",
        days_to_expiration=35,
        annualized_volatility=0.28,
        time_basis="unknown",
    )

    assert result["status"] == "unavailable"
    assert result["reason"] == "time_basis must be calendar_days or trading_days"


def test_ev_accepts_same_day_expiration_with_positive_exact_horizon():
    result = ExpectedValueEngine().evaluate_option_trade(
        current_price=100.0,
        strike=100.0,
        premium=1.0,
        option_type='call',
        strategy_type='long_call',
        days_to_expiration=0,
        time_to_expiration_years=0.5 / (365 * 24),
        annualized_volatility=0.35,
    )

    assert result['status'] == 'available'
    assert result['horizon_years'] == pytest.approx(0.5 / (365 * 24), abs=1e-8)
    assert result['time_basis'] == 'actual_365_to_option_expiration_close'
    assert result['day_count_basis'] == 'actual/365 seconds to option expiration close'


def test_ev_rejects_same_day_expiration_after_close():
    result = ExpectedValueEngine().evaluate_option_trade(
        current_price=100.0,
        strike=100.0,
        premium=1.0,
        option_type='call',
        strategy_type='long_call',
        days_to_expiration=0,
        time_to_expiration_years=0.0,
        annualized_volatility=0.35,
    )

    assert result['status'] == 'unavailable'


def test_scenario_grid_covers_both_tails_and_withholds_uncalibrated_confidence():
    engine = ExpectedValueEngine()
    result = engine.evaluate_option_trade(
        current_price=100.0,
        strike=150.0,
        premium=2.0,
        option_type="call",
        strategy_type="short_call",
        days_to_expiration=365,
        annualized_volatility=0.8,
    )

    z_points = [point["z_score"] for point in result["scenario_distribution"]]
    assert len(z_points) == 121
    assert z_points[0] == -6.0
    assert z_points[-1] == 6.0
    assert result["scenario_grid_method"].endswith("z_minus6_to_plus6_step_0.1")
    assert result["confidence"] is None
    assert result["confidence_status"] == "unavailable_without_empirical_calibration"


def test_expected_value_withholds_per_contract_dollars_without_contract_multiplier():
    result = ExpectedValueEngine().evaluate_option_trade(
        current_price=100.0,
        strike=100.0,
        premium=3.0,
        option_type="call",
        strategy_type="long_call",
        days_to_expiration=35,
        annualized_volatility=0.30,
    )
    assert result['status'] == 'available'
    assert result['contract_multiplier'] is None
    assert result['contract_multiplier_status'] == 'missing'
    assert result['expected_value_per_share'] is not None
    assert result['expected_value_per_contract'] is None
    assert result['payoff_p05_per_contract'] is None


def test_neutral_call_expected_payoff_matches_independent_lognormal_integral():
    spot, strike, volatility, horizon = 100.0, 150.0, 0.8, 1.0
    result = ExpectedValueEngine().evaluate_option_trade(
        current_price=spot,
        strike=strike,
        premium=0.0,
        option_type="call",
        strategy_type="short_call",
        days_to_expiration=365,
        annualized_volatility=volatility,
        contract_multiplier=100,
    )

    sigma_t = volatility * math.sqrt(horizon)
    d1 = (math.log(spot / strike) + 0.5 * sigma_t * sigma_t) / sigma_t
    d2 = d1 - sigma_t
    normal = NormalDist()
    expected_call_payoff = spot * normal.cdf(d1) - strike * normal.cdf(d2)

    # The zero-drift scenario expectation should reproduce the independent
    # lognormal integral, including the tail beyond the old +2.5 sigma cap.
    actual_call_payoff = -result["expected_value_before_overlays_per_contract"] / 100.0
    assert actual_call_payoff == pytest.approx(expected_call_payoff, abs=0.03)


def test_ev_rejects_malformed_exact_expiration_horizon_without_raising():
    result = ExpectedValueEngine().evaluate_option_trade(
        current_price=100.0,
        strike=100.0,
        premium=1.0,
        option_type='call',
        strategy_type='long_call',
        days_to_expiration=0,
        time_to_expiration_years='not-a-number',
        annualized_volatility=0.35,
    )

    assert result['status'] == 'unavailable'
