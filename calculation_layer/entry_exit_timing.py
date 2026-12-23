"""Deterministic entry and exit timing gates for manual review.

The function only consumes values already present in an analysis payload.  It
does not fetch market data and every output is a review aid, not an order.
"""
from typing import Any, Dict, Optional


STRATEGY_DIRECTIONS = {
    'long_call': 'bullish',
    'short_put': 'bullish',
    'long_put': 'bearish',
    'short_call': 'bearish',
}


def evaluate_entry_exit_timing(
    *, iv_rank: Optional[float] = None, iv_percentile: Optional[float] = None,
    implied_vol_pct: Optional[float] = None, realized_vol_pct: Optional[float] = None,
    spread_pct: Optional[float] = None, days_to_expiration: Optional[int] = None,
    event_days: Optional[int] = None, expected_move_pct: Optional[float] = None,
    breakeven_move_pct: Optional[float] = None, theta_daily: Optional[float] = None,
    iv_crush_risk: Optional[str] = None, trend_confirmation: Optional[Any] = None,
    direction: Optional[str] = None, current_price: Optional[float] = None,
    entry_trigger: Optional[float] = None, stop_loss: Optional[float] = None,
    target_price: Optional[float] = None, is_short_premium: bool = False,
) -> Dict[str, Any]:
    import math

    def _finite(val: Optional[float]) -> Optional[float]:
        if val is None or isinstance(val, bool):
            return None
        try:
            f = float(val)
        except (TypeError, ValueError):
            return None
        return f if math.isfinite(f) else None

    iv_rank = _finite(iv_rank)
    iv_percentile = _finite(iv_percentile)
    implied_vol_pct = _finite(implied_vol_pct)
    realized_vol_pct = _finite(realized_vol_pct)
    spread_pct = _finite(spread_pct)
    expected_move_pct = _finite(expected_move_pct)
    breakeven_move_pct = _finite(breakeven_move_pct)
    theta_daily = _finite(theta_daily)
    current_price = _finite(current_price)
    entry_trigger = _finite(entry_trigger)

    reasons = []
    wait = False
    rank = iv_percentile if iv_percentile is not None else iv_rank
    if spread_pct is not None and spread_pct > 10:
        wait = True
        reasons.append("wide_bid_ask_spread")
    if rank is not None and rank > 80:
        reasons.append("rich_iv")
    if implied_vol_pct is not None and realized_vol_pct is not None and realized_vol_pct > 0:
        iv_rv_ratio = float(implied_vol_pct) / float(realized_vol_pct)
        if iv_rv_ratio >= 1.2:
            reasons.append("iv_rich_vs_realized")
        elif iv_rv_ratio <= 0.8:
            reasons.append("iv_cheap_vs_realized")
    else:
        iv_rv_ratio = None
    if event_days is not None and 0 <= event_days <= 2 and str(iv_crush_risk).lower() in {"high", "extreme"}:
        wait = True
        reasons.append("event_iv_crush_risk")
    if days_to_expiration is not None and days_to_expiration < 7:
        wait = True
        reasons.append("short_time_to_expiry")
    if (
        not is_short_premium and expected_move_pct is not None and breakeven_move_pct is not None
        and abs(breakeven_move_pct) > abs(expected_move_pct)
    ):
        wait = True
        reasons.append("breakeven_beyond_expected_move")
    trend_ok = None
    if trend_confirmation is not None:
        direction_key_for_trend = str(direction or '').strip().lower()
        resolved_dir = STRATEGY_DIRECTIONS.get(direction_key_for_trend, direction_key_for_trend)
        if isinstance(trend_confirmation, bool):
            trend_ok = trend_confirmation
        else:
            tc = str(trend_confirmation).strip().lower()
            if tc in {"true", "confirmed", "aligned"}:
                trend_ok = True
            elif tc in {"bullish", "call"}:
                trend_ok = resolved_dir in {"bullish", "call"}
            elif tc in {"bearish", "put"}:
                trend_ok = resolved_dir in {"bearish", "put"}
            else:
                trend_ok = False
        if not trend_ok:
            wait = True
            reasons.append("trend_not_confirmed")

    trigger = {"status": "not_available", "value": entry_trigger}
    if entry_trigger is not None and current_price is not None:
        direction_key = str(direction or '').strip().lower()
        resolved_dir = STRATEGY_DIRECTIONS.get(direction_key, direction_key)
        if resolved_dir in {'bullish', 'call'}:
            triggered = float(current_price) >= float(entry_trigger)
            trigger_dir = "above"
        elif resolved_dir in {'bearish', 'put'}:
            triggered = float(current_price) <= float(entry_trigger)
            trigger_dir = "below"
        else:
            triggered = False
            trigger_dir = "neutral"
        trigger = {"status": "triggered" if triggered else ("unavailable_neutral_direction" if trigger_dir == "neutral" else "waiting"), "value": float(entry_trigger), "current_price": float(current_price), "direction": trigger_dir}
        if not triggered:
            wait = True
            reasons.append("entry_trigger_not_reached")

    crush = str(iv_crush_risk).lower() in {"high", "extreme"}
    theta_exit = (not is_short_premium) and theta_daily is not None and abs(float(theta_daily)) > 0.1
    roll = []
    if days_to_expiration is not None and days_to_expiration <= 14:
        roll.append("near_expiry_review")
    if is_short_premium and crush:
        roll.append("event_iv_crush_or_assignment_review")
    has_any_input = any(
        value is not None for value in (
            spread_pct, days_to_expiration, event_days, expected_move_pct,
            breakeven_move_pct, trend_confirmation, entry_trigger, rank, iv_rv_ratio,
            iv_crush_risk,
        )
    )
    if not has_any_input:
        reasons.append("insufficient_timing_inputs")
        status = "unavailable"
        entry_action = "unavailable"
    else:
        status = "wait" if wait else "ready"
        entry_action = "wait" if wait else "consider_entry"

    return {
        "status": status,
        "entry_action": entry_action,
        "entry_trigger": trigger,
        "trend_confirmation": trend_ok,
        "iv_context": {"rank_or_percentile": rank, "implied_vs_realized_ratio": iv_rv_ratio},
        "exit_rules": {
            "theta_exit": theta_exit,
            "iv_crush_exit": crush,
            "stop_loss": stop_loss,
            "target_price": target_price,
        },
        "roll_conditions": roll,
        "reasons": reasons,
        "manual_review_required": True,
    }
