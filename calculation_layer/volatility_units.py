"""Volatility unit normalization helpers.

The system receives volatility in two common encodings:

- decimal annualized volatility: 0.30 means 30%, 1.05 means 105%
- percent annualized volatility: 30 means 30%, 105 means 105%

For generic fields, values up to 5.0 are treated as decimal volatility because
high-IV options can legitimately exceed 100%. Use the explicit percent helpers
for fields whose schema already says percent.
"""

from __future__ import annotations

import math
from typing import Any, Optional


MAX_DECIMAL_VOL = 5.0


def _safe_float(value: Any) -> Optional[float]:
    if value in (None, ""):
        return None
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(numeric) or math.isinf(numeric) or numeric <= 0:
        return None
    return numeric


def decimal_vol(value: Any, *, explicit_percent: bool = False, max_decimal: float = MAX_DECIMAL_VOL) -> Optional[float]:
    """Return annualized volatility as decimal, e.g. 0.30 or 1.05."""
    numeric = _safe_float(value)
    if numeric is None:
        return None
    if explicit_percent:
        numeric = numeric / 100.0
    elif numeric > max_decimal:
        numeric = numeric / 100.0
    if numeric <= 0:
        return None
    return max(0.0001, min(max_decimal, numeric))


def percent_vol(value: Any, *, explicit_decimal: bool = False, max_decimal: float = MAX_DECIMAL_VOL) -> Optional[float]:
    """Return annualized volatility as percent, e.g. 30.0 or 105.0."""
    numeric = _safe_float(value)
    if numeric is None:
        return None
    if explicit_decimal:
        decimal = numeric
    else:
        decimal = decimal_vol(numeric, max_decimal=max_decimal)
        if decimal is None:
            return None
    return decimal * 100.0


def percent_field_to_decimal(value: Any, *, max_decimal: float = MAX_DECIMAL_VOL) -> Optional[float]:
    """Return decimal vol from a field explicitly documented as percent."""
    return decimal_vol(value, explicit_percent=True, max_decimal=max_decimal)


def decimal_field_to_percent(value: Any, *, max_decimal: float = MAX_DECIMAL_VOL) -> Optional[float]:
    """Return percent vol from a field explicitly documented as decimal."""
    return percent_vol(value, explicit_decimal=True, max_decimal=max_decimal)
