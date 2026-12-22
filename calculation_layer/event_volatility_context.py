"""Event-volatility helpers for earnings and catalyst-aware option decisions."""

from __future__ import annotations

import math
from datetime import datetime
from typing import Any, Dict, Optional

from calculation_layer.volatility_units import percent_vol


def parse_optional_date(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None

    text = str(value).strip().replace("/", "-")
    if not text:
        return None

    candidates = [text]
    if "T" in text:
        candidates.append(text.split("T", 1)[0])
    if " " in text:
        candidates.append(text.split(" ", 1)[0])
    if len(text) >= 10:
        candidates.append(text[:10])

    seen = set()
    for candidate in candidates:
        candidate = candidate.strip()
        if not candidate or candidate in seen:
            continue
        seen.add(candidate)
        try:
            return datetime.strptime(candidate, "%Y-%m-%d")
        except ValueError:
            continue
    return None


def build_event_volatility_context(
    *,
    earnings_date: Optional[str],
    valuation_date: Optional[str],
    days_to_expiration: Optional[int],
    current_iv: Optional[float] = None,
    atm_iv_percent: Optional[float] = None,
    underlying_type: str = "equity",
) -> Dict[str, Any]:
    context: Dict[str, Any] = {
        "status": "unavailable",
        "has_event": False,
        "event_type": None,
        "earnings_date": earnings_date,
        "valuation_date": valuation_date,
        "days_to_event": None,
        "event_within_expiry": False,
        "passes_through_event": False,
        "pre_event_window": False,
        "event_window_severity": "none",
        "vol_crush_risk": "none",
        "event_iv_richness": None,
        "expected_crush_bias": None,
        "expected_crush_basis": "unavailable",
    }

    if underlying_type != "equity" or not earnings_date:
        return context

    earnings_dt = parse_optional_date(earnings_date)
    valuation_dt = parse_optional_date(valuation_date) or datetime.now()
    if not earnings_dt:
        return context

    days_to_event = (earnings_dt.date() - valuation_dt.date()).days
    dte = max(int(days_to_expiration or 0), 0)
    event_within_expiry = days_to_event >= 0 and (dte == 0 or days_to_event <= dte)
    passes_through_event = event_within_expiry and dte > 0

    if days_to_event < 0:
        severity = "past"
        crush_risk = "none"
    elif days_to_event <= 1:
        severity = "imminent"
        crush_risk = "extreme"
    elif days_to_event <= 3:
        severity = "near_term"
        crush_risk = "high"
    elif days_to_event <= 7:
        severity = "front_week"
        crush_risk = "medium"
    elif days_to_event <= 14:
        severity = "front_cycle"
        crush_risk = "moderate"
    else:
        severity = "distant"
        crush_risk = "low" if event_within_expiry else "none"

    iv_anchor = None
    if atm_iv_percent is not None:
        try:
            parsed_iv = float(atm_iv_percent)
            iv_anchor = parsed_iv if math.isfinite(parsed_iv) and parsed_iv > 0 else None
        except (TypeError, ValueError):
            iv_anchor = None
    if iv_anchor is None and current_iv is not None:
        # ``current_iv`` is the model's decimal annualized IV input. Percent
        # points have their separate explicit ``atm_iv_percent`` field.
        iv_anchor = percent_vol(current_iv, explicit_decimal=True)

    event_iv_richness = None
    expected_crush_bias = None
    if passes_through_event:
        if crush_risk == "extreme":
            expected_crush_bias = -0.08
        elif crush_risk == "high":
            expected_crush_bias = -0.06
        elif crush_risk == "medium":
            expected_crush_bias = -0.04
        elif crush_risk == "moderate":
            expected_crush_bias = -0.02
        else:
            expected_crush_bias = -0.01

        if iv_anchor is not None:
            if iv_anchor >= 55:
                event_iv_richness = "very_rich"
                expected_crush_bias -= 0.02
            elif iv_anchor >= 40:
                event_iv_richness = "rich"
                expected_crush_bias -= 0.01
            elif iv_anchor >= 28:
                event_iv_richness = "moderate"
            else:
                event_iv_richness = "contained"
                expected_crush_bias += 0.005

        # Variance-time decay for long-dated options: a 365d LEAPS should not receive
        # the same term-IV crush as a <=30d front-month option crossing earnings.
        if dte > 30:
            expected_crush_bias *= min(1.0, math.sqrt(30.0 / float(dte)))

    context.update(
        {
            "status": "available",
            "has_event": True,
            "event_type": "earnings",
            "days_to_event": days_to_event,
            "event_within_expiry": event_within_expiry,
            "passes_through_event": passes_through_event,
            "pre_event_window": days_to_event >= 0 and days_to_event <= 14,
            "event_window_severity": severity,
            "vol_crush_risk": crush_risk,
            "event_iv_richness": event_iv_richness,
            "expected_crush_bias": round(expected_crush_bias, 6) if expected_crush_bias is not None else None,
            "expected_crush_basis": (
                "event_timing_and_iv_heuristic" if expected_crush_bias is not None and iv_anchor is not None
                else "event_timing_heuristic" if expected_crush_bias is not None
                else "not_applicable" if days_to_expiration is not None else "unavailable"
            ),
        }
    )
    return context
