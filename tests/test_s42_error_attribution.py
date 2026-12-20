from calculation_layer.pnl_error_attribution import (
    attribute_trade_outcome,
    summarize_error_attribution,
)


def test_s42_four_way_pnl_error_attribution_cases():
    # 1. Direction miss (Long Call while stock drops)
    dir_miss = attribute_trade_outcome(
        strategy="long_call", entry_underlying=100.0, exit_underlying=92.0,
        entry_option_premium=4.0, exit_option_premium=1.2,
        delta_entry=0.5, gamma_entry=0.04, vega_entry=0.10, theta_daily_entry=-0.05,
        holding_days=5, entry_iv_decimal=0.30, exit_iv_decimal=0.30,
        slippage_per_contract=5.0, commission_per_contract=1.5,
        tags={"iv_regime": "balanced_iv", "dte_bucket": "medium_22_60", "event_flag": "clear"},
    )
    assert dir_miss["primary_cause"] == "direction_miss"
    assert dir_miss["net_pnl_per_contract"] < 0

    # 2. Magnitude / timing miss (Long Call, stock rose slightly, theta ate profit)
    mag_miss = attribute_trade_outcome(
        strategy="long_call", entry_underlying=100.0, exit_underlying=101.0,
        entry_option_premium=4.0, exit_option_premium=2.8,
        delta_entry=0.5, gamma_entry=0.04, vega_entry=0.10, theta_daily_entry=-0.08,
        holding_days=20, entry_iv_decimal=0.30, exit_iv_decimal=0.30,
        tags={"iv_regime": "balanced_iv", "dte_bucket": "medium_22_60", "event_flag": "clear"},
    )
    assert mag_miss["primary_cause"] == "magnitude_or_timing_miss"

    # 3. Volatility crush (Long Call, stock rose slightly, big IV drop post-earnings)
    iv_crush = attribute_trade_outcome(
        strategy="long_call", entry_underlying=100.0, exit_underlying=101.0,
        entry_option_premium=5.0, exit_option_premium=3.1,
        delta_entry=0.5, gamma_entry=0.04, vega_entry=0.15, theta_daily_entry=-0.05,
        holding_days=2, entry_iv_decimal=0.60, exit_iv_decimal=0.35,
        tags={"iv_regime": "rich_iv", "dte_bucket": "short_8_21", "event_flag": "crosses_event"},
    )
    assert iv_crush["primary_cause"] == "volatility_crush_or_overpay"

    # 4. Liquidity / slippage drag (gross positive, net negative after costs)
    slip_drag = attribute_trade_outcome(
        strategy="short_put", entry_underlying=100.0, exit_underlying=102.0,
        entry_option_premium=2.0, exit_option_premium=1.95,
        slippage_per_contract=8.0, commission_per_contract=2.0,
        tags={"iv_regime": "rich_iv", "dte_bucket": "short_8_21", "event_flag": "clear"},
    )
    assert slip_drag["primary_cause"] == "liquidity_slippage_drag"
    assert slip_drag["gross_pnl_per_contract"] == 5.0
    assert slip_drag["net_pnl_per_contract"] == -5.0

    # 5. Profit on thesis & insufficient inputs
    win = attribute_trade_outcome(
        strategy="short_put", entry_underlying=100.0, exit_underlying=105.0,
        entry_option_premium=2.5, exit_option_premium=0.5,
        commission_per_contract=1.5,
    )
    assert win["primary_cause"] == "profit_on_thesis"
    missing = attribute_trade_outcome(
        strategy="long_call", entry_underlying=None, exit_underlying=105.0,
        entry_option_premium=2.0, exit_option_premium=4.0,
    )
    assert missing["primary_cause"] == "insufficient_inputs"

    summary = summarize_error_attribution([dir_miss, mag_miss, iv_crush, slip_drag, win, missing])
    assert summary["attributed_count"] == 5
    assert summary["insufficient_count"] == 1
    assert summary["cause_counts"]["direction_miss"] == 1
    assert summary["breakdowns"]["event_flag"]["crosses_event"]["volatility_crush_or_overpay"] == 1
