"""Policies for distinguishing observed option IV history from HV proxies."""

from __future__ import annotations

from typing import Any


def historical_iv_metadata(series: Any, explicit: Any = None) -> dict[str, Any]:
    if isinstance(explicit, dict) and explicit:
        return dict(explicit)
    attrs = getattr(series, "attrs", {})
    if isinstance(attrs, dict):
        details = attrs.get("historical_iv_details")
        if isinstance(details, dict):
            return dict(details)
    return {}


def is_observed_option_iv_history(details: dict[str, Any]) -> bool:
    return details.get("mode") in {"local_observed_iv", "ibkr_observed_iv"}


def supports_iv_rank(series: Any, details: dict[str, Any]) -> bool:
    try:
        point_count = len(series)
    except TypeError:
        point_count = 0
    return (
        is_observed_option_iv_history(details)
        and details.get("supports_iv_rank") is True
        and point_count >= 200
    )


def history_for_dynamic_iv_thresholds(series: Any, details: dict[str, Any]) -> Any:
    return series if is_observed_option_iv_history(details) else None
