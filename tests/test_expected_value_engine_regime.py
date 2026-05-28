from calculation_layer.expected_value_engine import ExpectedValueEngine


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
        iv_hv_ratio=0.78,
        surface_dislocation_percent_points=-5.0,
    )

    assert base["status"] == "available"
    assert cheap_surface["model_version"] == "regime_conditioned_v2"
    assert cheap_surface["surface_dislocation_adjustment_per_contract"] > 0
    assert cheap_surface["variance_premium_adjustment_per_contract"] > 0
    assert cheap_surface["expected_value_per_contract"] > base["expected_value_per_contract"]
    assert cheap_surface["regime_context"]["volatility_regime"] == "cheap_iv"
    assert cheap_surface["payoff_p05_per_contract"] < cheap_surface["payoff_p95_per_contract"]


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
        iv_hv_ratio=1.35,
        surface_dislocation_percent_points=6.0,
    )

    assert rich_surface["surface_dislocation_adjustment_per_contract"] > 0
    assert rich_surface["variance_premium_adjustment_per_contract"] > 0
    assert rich_surface["expected_value_per_contract"] > base["expected_value_per_contract"]
    assert rich_surface["regime_context"]["volatility_regime"] == "rich_iv"
    assert rich_surface["regime_context"]["surface_regime"] == "rich_to_surface"


def test_event_volatility_penalizes_long_premium_ev():
    engine = ExpectedValueEngine()

    no_event = engine.evaluate_option_trade(
        current_price=100.0,
        strike=100.0,
        premium=4.0,
        option_type="put",
        strategy_type="long_put",
        days_to_expiration=20,
        annualized_volatility=0.42,
        direction_bias="bearish",
        direction_strength=0.45,
    )
    event = engine.evaluate_option_trade(
        current_price=100.0,
        strike=100.0,
        premium=4.0,
        option_type="put",
        strategy_type="long_put",
        days_to_expiration=20,
        annualized_volatility=0.42,
        direction_bias="bearish",
        direction_strength=0.45,
        event_volatility_context={
            "passes_through_event": True,
            "vol_crush_risk": "high",
            "expected_crush_bias": -0.08,
        },
    )

    assert event["event_volatility_adjustment_per_contract"] < 0
    assert event["expected_value_per_contract"] < no_event["expected_value_per_contract"]
    assert event["regime_context"]["event_regime"] == "high"
    assert event["regime_adjusted_volatility"] > event["annualized_volatility"]
