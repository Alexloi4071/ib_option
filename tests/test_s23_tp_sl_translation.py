import math

from calculation_layer.module28_position_calculator import PositionCalculator
from calculation_layer.module39_position_tracker import PositionTracker


def test_s23_translate_underlying_tp_sl_bs_and_american():
    lc = PositionCalculator.translate_underlying_tp_sl_to_option_premium(
        strike=100.0, option_type="call", strategy_type="long_call",
        entry_premium=4.5, remaining_days_at_exit=20, implied_volatility=0.30,
        underlying_target_price=112.0, underlying_stop_price=94.0,
        risk_free_rate=0.04, iv_shift_decimal=0.0, contract_multiplier=100,
    )
    assert lc["status"] == "available"
    assert lc["pricing_model"] == "black_scholes"
    assert lc["take_profit"]["pnl_per_contract"] > 0
    assert lc["stop_loss"]["pnl_per_contract"] < 0

    # IV crush lowers long call exit mark
    lc_crush = PositionCalculator.translate_underlying_tp_sl_to_option_premium(
        strike=100.0, option_type="call", strategy_type="long_call",
        entry_premium=4.5, remaining_days_at_exit=20, implied_volatility=0.30,
        underlying_target_price=112.0, iv_shift_decimal=-0.10,
    )
    assert lc_crush["take_profit"]["estimated_option_premium"] < lc["take_profit"]["estimated_option_premium"]

    # Short put: stock rising (TP) produces positive P&L, stock dropping (SL) produces negative P&L.
    sp = PositionCalculator.translate_underlying_tp_sl_to_option_premium(
        strike=95.0, option_type="put", strategy_type="short_put",
        entry_premium=2.5, remaining_days_at_exit=15, implied_volatility=0.30,
        underlying_target_price=108.0, underlying_stop_price=86.0,
        use_american=True, american_steps=40,
    )
    assert sp["status"] == "available"
    assert sp["pricing_model"] == "american_crr"
    assert sp["take_profit"]["pnl_per_contract"] > 0
    assert sp["stop_loss"]["pnl_per_contract"] < 0

    # Fail closed on missing/invalid inputs
    bad = PositionCalculator.translate_underlying_tp_sl_to_option_premium(
        strike=100.0, option_type="call", strategy_type="long_call",
        entry_premium=0.0, remaining_days_at_exit=10, implied_volatility=0.30,
        underlying_target_price=110.0,
    )
    assert bad["status"] == "unavailable"


def test_s23_position_tracker_21dte_short_management_and_theta_denominator():
    tracker = PositionTracker()
    res = tracker.evaluate_position(
        ticker="AAPL", current_price=180.0, strike=170.0, option_type="P",
        days_to_expiry=18, premium=4.0,
        greeks={
            "delta": -0.25, "gamma": 0.02, "theta": -0.08, "vega": 0.15,
            "theta_day_count_basis": "365 calendar days",
            "theta_day_count_basis_verified": True,
        },
        contract_quote={"bid": 1.9, "ask": 2.0, "market_data_type": 1, "freshness": "fresh"},
        contract_multiplier=100,
        position_side="short",
        take_profit_pct=50.0,
        roll_dte=21,
    )
    assert res["management"]["time_management_21dte_due"] is True
    assert res["management"]["take_profit_triggered"] is True
    # Short closes at ask (2.0); theta pct uses exit_value (2.0), NOT entry premium (4.0)
    assert math.isclose(
        res["greeks"]["theta_pct_of_current_close_quote_per_day"],
        0.08 / 2.0 * 100.0,
        abs_tol=1e-4,
    )
