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
    if value in (None, "") or isinstance(value, bool):
        return None
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(numeric) or math.isinf(numeric) or numeric <= 0:
        return None
    return numeric


def decimal_vol(value: Any, *, explicit_percent: bool = False, max_decimal: float = MAX_DECIMAL_VOL) -> Optional[float]:
    """Return annualized volatility as decimal, e.g. 0.30 or 1.05.

    Out-of-range values return None instead of being silently clamped (H-07).
    """
    numeric = _safe_float(value)
    if numeric is None:
        return None
    if explicit_percent:
        numeric = numeric / 100.0
    elif numeric > max_decimal:
        numeric = numeric / 100.0
    if numeric <= 0 or numeric > max_decimal:
        return None
    return numeric


def strict_decimal_vol(value: Any, *, unit: str, max_decimal: float = MAX_DECIMAL_VOL) -> Optional[float]:
    """Explicit-unit-only conversion: rejects unitless inputs and never clamps (H-07)."""
    if unit not in {"decimal", "percent"}:
        raise ValueError(f"explicit volatility unit required ('decimal' or 'percent'), got {unit!r}")
    numeric = _safe_float(value)
    if numeric is None:
        return None
    if unit == "percent":
        numeric = numeric / 100.0
    if numeric <= 0 or numeric > max_decimal:
        return None
    return numeric


def percent_vol(value: Any, *, explicit_decimal: bool = False, max_decimal: float = MAX_DECIMAL_VOL) -> Optional[float]:
    """Return annualized volatility as percent, e.g. 30.0 or 105.0."""
    numeric = _safe_float(value)
    if numeric is None:
        return None
    if explicit_decimal:
        if numeric <= 0 or numeric > max_decimal:
            return None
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


def relative_iv_fit(
    iv_percent: Any,
    realized_volatility_pct: Any,
    iv_rank: Any,
    *,
    is_long: bool,
) -> dict:
    """Score relative volatility with explicit percentage inputs and provenance."""
    iv = _safe_float(iv_percent)
    hv = _safe_float(realized_volatility_pct)
    result = {
        'score': None, 'iv_percent': iv, 'realized_percent': hv,
        'iv_hv_ratio': None, 'iv_rank': None, 'context': 'unavailable',
        'source': None,
    }
    if iv is None:
        return result
    if hv is None:
        try:
            rank = float(iv_rank)
        except (TypeError, ValueError):
            return result
        if 0.0 <= rank <= 100.0:
            result.update(
                score=100.0 - rank if is_long else rank, iv_rank=rank,
                context='historical_iv_rank', source='historical_iv_rank',
            )
        return result

    ratio = iv / hv
    if is_long:
        if ratio <= .85:
            score = 100.0
        elif ratio <= 1.0:
            score = 80.0
        elif ratio <= 1.25:
            score = 55.0
        elif ratio <= 1.50:
            score = 30.0
        else:
            score = 10.0
        context = 'cheap_iv' if ratio <= .85 else 'fair_iv' if ratio <= 1.10 else 'rich_iv'
    else:
        if ratio < .85:
            score = 10.0
        elif ratio < 1.0:
            score = 30.0
        elif ratio < 1.15:
            score = 55.0
        elif ratio < 1.35:
            score = 80.0
        else:
            score = 100.0
        context = 'cheap_iv' if ratio < .85 else 'fair_iv' if ratio < 1.15 else 'rich_iv'

    result.update(
        score=score, iv_hv_ratio=round(ratio, 6), context=context,
        source='option_quote_and_historical_volatility',
    )
    return result
