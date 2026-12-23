"""Four-way option P/L error attribution via Greeks Taylor decomposition (S4-2)."""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from typing import Any, Dict, Iterable, List, Optional


ERROR_CAUSES = (
    "direction_miss",
    "magnitude_or_timing_miss",
    "volatility_crush_or_overpay",
    "liquidity_slippage_drag",
    "profit_on_thesis",
    "insufficient_inputs",
)


def _num(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        out = float(value)
        return out if math.isfinite(out) else None
    except (TypeError, ValueError):
        return None


def attribute_trade_outcome(
    *,
    strategy: str,
    entry_underlying: Optional[float],
    exit_underlying: Optional[float],
    entry_option_premium: Optional[float],
    exit_option_premium: Optional[float],
    delta_entry: Optional[float] = None,
    gamma_entry: Optional[float] = None,
    vega_entry: Optional[float] = None,
    theta_daily_entry: Optional[float] = None,
    holding_days: Optional[float] = None,
    entry_iv_decimal: Optional[float] = None,
    exit_iv_decimal: Optional[float] = None,
    slippage_per_contract: Optional[float] = None,
    commission_per_contract: Optional[float] = None,
    contract_multiplier: Optional[int] = 100,
    tags: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Decompose realized option P/L into Delta/Gamma/Vega/Theta/Cost components."""
    strat = str(strategy or "").strip().lower().replace(" ", "_")
    if strat not in {"long_call", "long_put", "short_call", "short_put"}:
        return {"status": "unavailable", "primary_cause": "insufficient_inputs", "reason": "unknown_strategy"}
    if contract_multiplier is None or isinstance(contract_multiplier, bool) or int(contract_multiplier) <= 0:
        return {"status": "unavailable", "primary_cause": "insufficient_inputs", "reason": "missing_contract_multiplier"}

    s0 = _num(entry_underlying)
    s1 = _num(exit_underlying)
    p0 = _num(entry_option_premium)
    p1 = _num(exit_option_premium)
    if s0 is None or s1 is None or p0 is None or p1 is None or s0 <= 0 or p0 <= 0:
        return {"status": "unavailable", "primary_cause": "insufficient_inputs", "reason": "missing_entry_or_exit_prices"}

    side_sign = 1.0 if strat.startswith("long") else -1.0
    gross_pnl_per_contract = side_sign * (p1 - p0) * int(contract_multiplier)
    slip = _num(slippage_per_contract) or 0.0
    comm = _num(commission_per_contract) or 0.0
    cost_known = _num(slippage_per_contract) is not None or _num(commission_per_contract) is not None
    total_cost = slip + comm
    net_pnl_per_contract = gross_pnl_per_contract - total_cost

    ds = s1 - s0
    days = max(0.0, _num(holding_days) or 0.0)
    d_iv_pts = None
    if _num(entry_iv_decimal) is not None and _num(exit_iv_decimal) is not None:
        d_iv_pts = (float(exit_iv_decimal) - float(entry_iv_decimal)) * 100.0

    # Position-signed Greeks contribution per contract
    delta_pnl = (
        side_sign * float(delta_entry) * ds * contract_multiplier
        if _num(delta_entry) is not None else None
    )
    gamma_pnl = (
        0.5 * side_sign * float(gamma_entry) * ds * ds * contract_multiplier
        if _num(gamma_entry) is not None else None
    )
    vega_pnl = (
        side_sign * float(vega_entry) * d_iv_pts * contract_multiplier
        if _num(vega_entry) is not None and d_iv_pts is not None else None
    )
    theta_pnl = (
        side_sign * float(theta_daily_entry) * days * contract_multiplier
        if _num(theta_daily_entry) is not None else None
    )

    bullish_strategy = strat in {"long_call", "short_put"}
    direction_aligned = (ds >= 0) if bullish_strategy else (ds <= 0)

    if net_pnl_per_contract > 0:
        primary_cause = "profit_on_thesis"
        explanation = "扣除已知交易成本後實現正損益"
    elif gross_pnl_per_contract > 0 and net_pnl_per_contract <= 0:
        primary_cause = "liquidity_slippage_drag"
        explanation = "理論／毛損益為正，但價差、滑價或佣金吃光利潤"
    elif not direction_aligned and (delta_pnl is None or delta_pnl < 0):
        # Check if IV crush dominated even when direction was slightly wrong
        if vega_pnl is not None and delta_pnl is not None and vega_pnl < delta_pnl:
            primary_cause = "volatility_crush_or_overpay"
            explanation = "IV 變化或權利金過貴造成的主要虧損大於方向損失"
        else:
            primary_cause = "direction_miss"
            explanation = "標的價格移動方向與策略預期相反"
    else:
        # Direction aligned (or flat), yet option lost money -> compare Vega vs Theta/magnitude
        if vega_pnl is not None and vega_pnl < 0 and (theta_pnl is None or abs(vega_pnl) >= abs(theta_pnl)):
            primary_cause = "volatility_crush_or_overpay"
            explanation = "方向未明顯出錯，但 IV 壓縮／波動率不利變化拖累損益"
        else:
            primary_cause = "magnitude_or_timing_miss"
            explanation = "方向正確或接近預期，但幅度不足以覆蓋時間衰減（Theta）與持有成本"

    return {
        "status": "available",
        "strategy": strat,
        "primary_cause": primary_cause,
        "explanation": explanation,
        "direction_aligned": direction_aligned,
        "gross_pnl_per_contract": round(gross_pnl_per_contract, 2),
        "costs_per_contract": round(total_cost, 2) if cost_known else None,
        "net_pnl_per_contract": round(net_pnl_per_contract, 2),
        "components_per_contract": {
            "delta_pnl": round(delta_pnl, 2) if delta_pnl is not None else None,
            "gamma_pnl": round(gamma_pnl, 2) if gamma_pnl is not None else None,
            "vega_pnl": round(vega_pnl, 2) if vega_pnl is not None else None,
            "theta_pnl": round(theta_pnl, 2) if theta_pnl is not None else None,
            "cost_drag": round(-total_cost, 2) if cost_known else None,
        },
        "tags": dict(tags or {}),
    }


def summarize_error_attribution(
    attributions: Iterable[Dict[str, Any]],
    *,
    group_by: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Aggregate 4-way error attribution counts, shares, and tag breakdowns."""
    items = [a for a in (attributions or []) if isinstance(a, dict)]
    available = [a for a in items if a.get("status") == "available"]
    counts = Counter(a.get("primary_cause", "insufficient_inputs") for a in available)
    total = len(available)
    summary: Dict[str, Any] = {
        "total_records": len(items),
        "attributed_count": total,
        "insufficient_count": len(items) - total,
        "cause_counts": {cause: counts.get(cause, 0) for cause in ERROR_CAUSES},
        "cause_shares": {
            cause: round(counts.get(cause, 0) / total, 4) if total else None
            for cause in ERROR_CAUSES
        },
        "total_net_pnl": round(sum(float(a.get("net_pnl_per_contract") or 0.0) for a in available), 2) if total else None,
        "breakdowns": {},
    }
    for dim in (group_by or ["strategy", "iv_regime", "dte_bucket", "event_flag"]):
        grouped: Dict[str, Counter] = defaultdict(Counter)
        for a in available:
            tags = a.get("tags") or {}
            key = str(a.get(dim) if dim == "strategy" else (tags.get(dim) or "unknown"))
            grouped[key][a.get("primary_cause", "insufficient_inputs")] += 1
        summary["breakdowns"][dim] = {
            k: dict(v) for k, v in sorted(grouped.items())
        }
    return summary
