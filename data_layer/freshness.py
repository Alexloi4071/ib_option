"""Shared freshness and provenance helpers for market data.

The system must keep the provider's timestamp separate from the local time at
which a response was observed.  A local timestamp alone cannot prove that an
external quote was current, but it is still useful for IBKR snapshots where
the API exposes an observation rather than a provider as-of timestamp.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any, Dict, Optional


DEFAULT_MAX_AGE_SECONDS = 900
DEFAULT_DIAGNOSTIC_MAX_AGE_SECONDS = 900
LIVE_OPTION_MAX_AGE_SECONDS = 60


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def parse_timestamp(value: Any) -> Optional[datetime]:
    """Parse ISO-8601 or Unix-second timestamps without guessing a source time."""
    if value is None or value == "":
        return None
    # Pandas/NumPy missing datetime values can arrive from a DataFrame as
    # ``NaT`` (or as a NaN-like scalar).  Treat them as missing provider
    # metadata rather than attempting ``astimezone`` on NaT or labelling the
    # observation as an invalid timestamp.
    try:
        if value != value:  # NaN, NaT and other self-unequal sentinels
            return None
    except (TypeError, ValueError):
        pass
    if str(value).strip().lower() in {"", "nan", "nat", "none", "null"}:
        return None
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, (int, float)) and math.isfinite(float(value)):
        try:
            parsed = datetime.fromtimestamp(float(value), tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    else:
        text = str(value).strip()
        if not text:
            return None
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except (TypeError, ValueError):
            return None
    if parsed.tzinfo is None:
        # Provider APIs used by this project either return Unix seconds or
        # UTC ISO strings.  Treat a naive ISO value as UTC deterministically;
        # callers must not pass a local wall-clock value as source time.
        parsed = parsed.replace(tzinfo=timezone.utc)
    try:
        return parsed.astimezone(timezone.utc)
    except (AttributeError, TypeError, ValueError, OverflowError):
        # Provider adapters should not be able to turn a missing/unsupported
        # timestamp scalar into a pipeline exception.  The caller will then
        # apply the normal missing-timestamp policy.
        return None


def _iso(value: Optional[datetime]) -> Optional[str]:
    return value.isoformat(timespec="seconds") if value else None


def assess_freshness(
    source_timestamp: Any = None,
    observed_at: Any = None,
    *,
    now: Any = None,
    max_age_seconds: int = DEFAULT_MAX_AGE_SECONDS,
    allow_observation_only: bool = False,
) -> Dict[str, Any]:
    """Return an explicit freshness assessment.

    ``fresh`` requires a parseable provider timestamp.  ``observed_recent`` is
    reserved for snapshot APIs such as IBKR that provide a current observation
    but no provider as-of timestamp.  ``stale`` is always unusable for the
    realtime policy, while ``unknown`` must be surfaced to the report.
    """
    now_dt = parse_timestamp(now) or utc_now()
    source_present = parse_timestamp(source_timestamp) is not None or (
        source_timestamp not in (None, "")
        and str(source_timestamp).strip().lower() not in {"nan", "nat", "none", "null"}
    )
    observed_present = parse_timestamp(observed_at) is not None or (
        observed_at not in (None, "")
        and str(observed_at).strip().lower() not in {"nan", "nat", "none", "null"}
    )
    source_dt = parse_timestamp(source_timestamp)
    observed_value_dt = parse_timestamp(observed_at)
    observed_output_dt = observed_value_dt or now_dt
    reference_dt = source_dt or observed_value_dt
    age = (now_dt - reference_dt).total_seconds() if reference_dt else None
    try:
        limit = max(0, int(max_age_seconds))
    except (TypeError, ValueError):
        limit = DEFAULT_MAX_AGE_SECONDS

    if source_present and source_dt is None:
        status = "invalid"
        reason = "provider_timestamp_invalid"
    elif source_dt is not None and age is not None and age < 0:
        # A future as-of value cannot prove a quote is current.  Clamping it to
        # zero would silently turn a clock/provider error into a live signal.
        status = "invalid"
        reason = "provider_timestamp_in_future"
    elif observed_present and observed_value_dt is None:
        status = "invalid"
        reason = "observation_timestamp_invalid"
    elif source_dt is not None:
        status = "fresh" if age is not None and age <= limit else "stale"
        reason = "provider_timestamp" if status == "fresh" else "provider_timestamp_exceeds_limit"
    elif observed_value_dt is not None and age is not None and age < 0:
        status = "invalid"
        reason = "observation_timestamp_in_future"
    elif allow_observation_only and observed_value_dt is not None:
        status = "observed_recent" if age is not None and age <= limit else "stale"
        reason = "provider_timestamp_unavailable" if status == "observed_recent" else "observation_exceeds_limit"
    else:
        status = "unknown"
        reason = "provider_timestamp_unavailable"

    return {
        "freshness": status,
        "freshness_reason": reason,
        "source_timestamp": _iso(source_dt),
        "observed_at": _iso(observed_output_dt),
        "data_age_seconds": round(age, 3) if age is not None and math.isfinite(age) else None,
        "freshness_max_age_seconds": limit,
    }


def stamp_payload(
    payload: Dict[str, Any],
    *,
    source_timestamp: Any = None,
    observed_at: Any = None,
    max_age_seconds: int = DEFAULT_MAX_AGE_SECONDS,
    allow_observation_only: bool = False,
) -> Dict[str, Any]:
    """Attach provenance/freshness fields to a copied payload."""
    result = dict(payload or {})
    assessment = assess_freshness(
        source_timestamp,
        observed_at,
        max_age_seconds=max_age_seconds,
        allow_observation_only=allow_observation_only,
    )
    result.update(assessment)
    # Keep the legacy field for report consumers, but make it the local
    # observation time rather than silently claiming it is provider time.
    result.setdefault("data_timestamp", assessment["observed_at"])
    return result


def is_usable_realtime(payload: Dict[str, Any], *, allow_observation_only: bool = False) -> bool:
    """Whether a stamped payload meets the configured realtime freshness rule."""
    status = str((payload or {}).get("freshness") or "unknown").lower()
    return status == "fresh" or (allow_observation_only and status == "observed_recent")
