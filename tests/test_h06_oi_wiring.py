"""H-06 regression tests: OI missing/provenance gating and uoa_bonus_allowed."""

from types import SimpleNamespace

from calculation_layer.module14_monitoring_posts import MonitoringPostsCalculator
from calculation_layer.module22_optimal_strike import OptimalStrikeCalculator


def test_h06_module22_uoa_bonus_allowed_no_name_error():
    calc = OptimalStrikeCalculator()
    signal = SimpleNamespace(strength=80.0, signal_type="unusual_volume", description="test spike")
    option = {
        "strike": 100.0,
        "bid": 2.0,
        "ask": 2.1,
        "lastPrice": 2.05,
        "volume": 500,
        "openInterest": 1000,
        "delta": 0.5,
        "gamma": 0.05,
        "theta": -0.05,
        "vega": 0.10,
        "implied_volatility_decimal": 0.30,
        "contract_multiplier": 100,
    }
    blocked = calc._analyze_single_strike(
        ticker="AAPL",
        option=option,
        option_type="call",
        current_price=100.0,
        strategy_type="long_call",
        days_to_expiration=30,
        iv_rank=None,
        target_price=None,
        uoa_signals=[signal],
        uoa_bonus_allowed=False,
    )
    assert blocked is not None
    assert blocked.bonus_score == 0.0

    allowed = calc._analyze_single_strike(
        ticker="AAPL",
        option=option,
        option_type="call",
        current_price=100.0,
        strategy_type="long_call",
        days_to_expiration=30,
        iv_rank=None,
        target_price=None,
        uoa_signals=[signal],
        uoa_bonus_allowed=True,
    )
    assert allowed is not None
    assert allowed.bonus_score == 16.0


def test_h06_module14_missing_oi_is_unassessed():
    res = MonitoringPostsCalculator().calculate(
        stock_price=100.0, option_premium=2.0, iv=25.0, delta=-0.12,
        open_interest=None, volume=100, bid_ask_spread=0.05, atr=2.0, vix=20.0,
    )
    assert "未評估" in res.post5_open_interest_status
