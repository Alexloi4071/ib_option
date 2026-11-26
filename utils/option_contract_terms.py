"""Strict parsing helpers for normalized listed-option contract terms."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any


_MULTIPLIER_FIELDS = ("contract_multiplier", "multiplier")


def resolve_contract_multiplier(*sources: Any) -> tuple[int | None, str]:
    """Resolve an explicitly supplied multiplier without assuming 100.

    Sources may be normalized contract mappings or scalar values. Conflicting,
    malformed, non-finite, non-positive, or fractional values are rejected.
    The returned status is one of ``valid``, ``missing``, ``invalid``, or
    ``conflict`` so callers can explain why a candidate was withheld.
    """
    parsed: list[int] = []
    supplied = False
    for source in sources:
        values = (
            [source.get(name) for name in _MULTIPLIER_FIELDS]
            if isinstance(source, Mapping)
            else [source]
        )
        for value in values:
            if value is None or (isinstance(value, str) and not value.strip()):
                continue
            supplied = True
            if isinstance(value, bool):
                return None, "invalid"
            try:
                numeric = float(value)
            except (TypeError, ValueError, OverflowError):
                return None, "invalid"
            if not math.isfinite(numeric) or numeric <= 0 or not numeric.is_integer():
                return None, "invalid"
            parsed.append(int(numeric))

    if not supplied:
        return None, "missing"
    if len(set(parsed)) != 1:
        return None, "conflict"
    return parsed[0], "valid"
