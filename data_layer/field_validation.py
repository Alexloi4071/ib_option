"""Strict finite, range, unit, and option-chain validation at data boundaries."""

from __future__ import annotations

import math
from typing import Any, Mapping


def finite_number(value: Any, *, minimum: float | None = None, maximum: float | None = None) -> float | None:
    if isinstance(value, bool) or value in (None, ""):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number) or abs(number) >= 1e100:
        return None
    if minimum is not None and number < minimum:
        return None
    if maximum is not None and number > maximum:
        return None
    return number


def validate_quote_fields(row: Mapping[str, Any]) -> tuple[bool, list[str]]:
    errors: list[str] = []
    bid = finite_number(row.get("bid"), minimum=0)
    ask = finite_number(row.get("ask"), minimum=0)
    if bid is None:
        errors.append("bid")
    if ask is None:
        errors.append("ask")
    if bid is not None and ask is not None and (bid <= 0 or ask <= 0 or ask < bid):
        errors.append("crossed_or_non_positive_quote")
    strike = finite_number(row.get("strike"), minimum=0)
    if strike is None or strike <= 0:
        errors.append("strike")
    return not errors, errors


def explicit_volatility(value: Any, unit: Any) -> float | None:
    """Convert only when the caller states decimal or percentage units."""
    number = finite_number(value, minimum=0)
    normalized = str(unit or "").strip().lower()
    if number is None or number <= 0:
        return None
    if normalized in {"decimal", "ratio", "decimal_ratio"} and number <= 5.0:
        return number
    if normalized in {"percent", "percentage", "%"} and number <= 500.0:
        return number / 100.0
    return None


def validate_option_chain_source(source: Any) -> tuple[bool, str | None]:
    normalized = str(source or "").strip().lower()
    if normalized.startswith("ibkr"):
        return True, None
    if normalized:
        return False, "option_chain_source_must_be_ibkr"
    return False, "option_chain_source_unavailable"
