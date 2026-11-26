from calculation_layer.entry_exit_timing import evaluate_entry_exit_timing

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
