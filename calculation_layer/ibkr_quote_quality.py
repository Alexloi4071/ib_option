"""Quality and provenance checks for IBKR/OPRA option quotes."""
import math
from datetime import datetime, time, timezone
from typing import Any, Dict
from zoneinfo import ZoneInfo

from data_layer.freshness import (
    DEFAULT_MAX_AGE_SECONDS,
    LIVE_OPTION_MAX_AGE_SECONDS,
    assess_freshness,
)
from utils.options_calendar import previous_trading_day, trading_days_between


_NON_EXECUTABLE_CONDITIONS = {
    "invalid", "non_firm", "nonfirm", "indicative", "unreliable",
    "not firm", "not_firm", "closed", "halted", "suspended",
}
_EASTERN = ZoneInfo("America/New_York")
INFERRED_OPEN_INTEREST_AS_OF_SOURCE = "inferred_previous_trading_day_close"
SAVED_OPEN_INTEREST_AS_OF_SOURCE = "saved_local_oi_history"


def is_degraded_market_data(value: Any) -> bool:
    """Return whether an IBKR market-data code or name is delayed/frozen."""
    if isinstance(value, bool):
        return False
    try:
        if int(value) in {2, 3, 4}:
            return True
    except (TypeError, ValueError):
        pass
    normalized = str(value or "").strip().lower().replace("-", "_").replace(" ", "_")
    return normalized in {
        "2", "3", "4", "frozen", "delayed", "delayed_frozen",
        "delayed_data", "delayed_frozen_data", "frozen_data",
    }


def _condition_tokens(value: Any) -> set[str]:
    if value is None:
        return set()
    if isinstance(value, (list, tuple, set)):
        values = value
    else:
        values = str(value).replace(";", ",").split(",")
    return {str(item).strip().lower() for item in values if str(item).strip()}


def _is_missing(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        try:
            numeric = float(value)
            return not math.isfinite(numeric) or abs(numeric) >= 1e100
        except (TypeError, ValueError):
            return True
    return str(value).strip().lower() in {"", "nan", "none", "nat"}


def _finite_number(value: Any) -> float | None:
    if isinstance(value, bool) or _is_missing(value):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if (math.isfinite(number) and abs(number) < 1e100) else None


def _text_or_none(value: Any) -> str | None:
    return None if _is_missing(value) else str(value).strip()


def _parse_timestamp(value: Any) -> datetime | None:
    """Parse ISO timestamps, treating legacy naive values as Eastern time."""
    text = _text_or_none(value)
    if text is None:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return parsed.replace(tzinfo=_EASTERN) if parsed.tzinfo is None else parsed


def _eastern_date(value: Any):
    parsed = _parse_timestamp(value)
    return parsed.astimezone(_EASTERN).date() if parsed is not None else None


def _open_interest_timestamps(row: Dict[str, Any]) -> tuple[str | None, str | None]:
    as_of = _text_or_none(
        row.get("open_interest_as_of") or row.get("openInterestAsOf")
    )
    observed_at = _text_or_none(
        row.get("open_interest_observed_at")
        or row.get("observed_at_et")
        or row.get("quote_observed_at_et")
        or row.get("quote_observed_at")
        or row.get("observed_at")
        or row.get("captured_at")
        or row.get("fetched_at")
        or row.get("quote_timestamp")
    )
    return as_of, observed_at


def infer_open_interest_as_of(
    observed_at: Any,
) -> tuple[str | None, str | None]:
    """Infer the preceding NYSE close for liquidity labels only.

    IBKR's option OI tick does not carry an effective date.  This helper keeps
    the approved inference in one place and returns an explicit provenance
    label so downstream calculations can reject it for OI changes or other
    OI-derived signals.
    """
    parsed = _parse_timestamp(observed_at)
    if parsed is None:
        return None, None
    try:
        as_of_date = previous_trading_day(parsed)
    except (TypeError, ValueError, RuntimeError):
        return None, None
    return (
        datetime.combine(as_of_date, time(16, 0), tzinfo=_EASTERN).isoformat(),
        INFERRED_OPEN_INTEREST_AS_OF_SOURCE,
    )


def is_verified_saved_open_interest(row: Dict[str, Any]) -> bool:
    """Return whether a row has explicit saved-history OI provenance."""
    source = _text_or_none(row.get("open_interest_as_of_source"))
    if source != SAVED_OPEN_INTEREST_AS_OF_SOURCE:
        return False
    as_of = row.get("open_interest_as_of") or row.get("openInterestAsOf")
    return _parse_timestamp(as_of) is not None


def is_inferred_open_interest(row: Dict[str, Any]) -> bool:
    """Return whether a row carries the liquidity-only inferred OI label."""
    return _text_or_none(row.get("open_interest_as_of_source")) == INFERRED_OPEN_INTEREST_AS_OF_SOURCE


def normalize_open_interest_provenance(row: Dict[str, Any]) -> Dict[str, Any]:
    """Remove unsupported provider-as-of claims from a copied row."""
    normalized = dict(row or {})
    source = _text_or_none(normalized.get("open_interest_as_of_source"))
    if source == "ibkr_api":
        normalized["open_interest_as_of"] = None
        normalized["openInterestAsOf"] = None
        normalized["open_interest_as_of_source"] = None
        normalized["open_interest_as_of_status"] = "unavailable"
    return normalized

def assess_ibkr_quote(
    row: Dict[str, Any], *, max_age_seconds: int | None = None, now: Any = None
) -> Dict[str, Any]:
    explicit_max_age = max_age_seconds is not None
    if max_age_seconds is None:
        try:
            from config.settings import settings
            max_age_seconds = int(getattr(settings, "MAX_REALTIME_AGE_SECONDS", DEFAULT_MAX_AGE_SECONDS))
        except (ImportError, TypeError, ValueError):
            max_age_seconds = DEFAULT_MAX_AGE_SECONDS
    bid, ask = row.get("bid"), row.get("ask")
    warnings = []
    # A bid/ask synthesized from last/mark is useful for diagnostics but is
    # never an executable market quote.  Keep this provenance explicit all the
    # way through the payoff and ranking gates.
    estimated_value = row.get("bid_ask_estimated")
    bid_ask_estimated = (
        estimated_value is True
        or str(estimated_value).strip().lower() in {"1", "true", "yes", "y"}
    )
    bid_ask_source = _text_or_none(row.get("bid_ask_source"))
    if bid_ask_source and bid_ask_source.lower() in {
        "estimated", "estimated_from_last", "estimated_from_mark",
        "bid_ask_estimator",
    }:
        bid_ask_estimated = True
    if bid_ask_estimated:
        warnings.append("estimated_bid_ask")
    bid_number = _finite_number(bid)
    ask_number = _finite_number(ask)
    bid_size = _finite_number(row.get("bid_size", row.get("bidSize")))
    ask_size = _finite_number(row.get("ask_size", row.get("askSize")))
    finite_bid = bid_number is not None
    finite_ask = ask_number is not None
    invalid_quote_fields = row.get("invalid_quote_fields")
    if isinstance(invalid_quote_fields, (str, bytes)):
        invalid_quote_fields = [invalid_quote_fields]
    if not isinstance(invalid_quote_fields, (list, tuple, set)):
        invalid_quote_fields = []
    invalid_quote_fields = {str(item) for item in invalid_quote_fields}
    # Missing lastPrice/markPrice is normal for illiquid/off-hours options and
    # must not flag a valid two-sided bid/ask quote as invalid_quote_value.
    if (
        (bid is not None and not finite_bid)
        or (ask is not None and not finite_ask)
        or invalid_quote_fields & {"bid", "ask"}
    ):
        warnings.append("invalid_quote_value")
    quote_age = row.get("quote_age_seconds")
    market_data_type = row.get("market_data_type")
    # IBKR's Ticker does not carry a provider timestamp.  A live market-data
    # type plus a local observation is therefore sufficient for the
    # observation-only freshness state even when an older row omitted its
    # ``data_source`` label.  The provider timestamp remains unavailable and
    # is reported separately by ``assess_freshness``.
    live_market_data = (
        not isinstance(market_data_type, bool)
        and not is_degraded_market_data(market_data_type)
        and market_data_type in (1, "1", "Live", "live")
    )
    is_live_ibkr = live_market_data and bool(
        row.get("quote_observed_at")
        or row.get("observed_at")
        or row.get("captured_at")
    )
    # W-01 / S-03: Enforce strict 60-second freshness gate for live RTH executable option quotes
    effective_max_age = (
        min(int(max_age_seconds), LIVE_OPTION_MAX_AGE_SECONDS)
        if (live_market_data and not explicit_max_age)
        else int(max_age_seconds)
    )
    quote_freshness = assess_freshness(
        row.get("source_timestamp") or row.get("quote_source_timestamp"),
        row.get("quote_observed_at") or row.get("observed_at") or row.get("captured_at"),
        now=now,
        max_age_seconds=effective_max_age,
        allow_observation_only=is_live_ibkr,
    )
    oi_age = row.get("open_interest_age_days")
    oi_as_of, oi_observed_at = _open_interest_timestamps(row)
    oi_as_of_source = _text_or_none(row.get("open_interest_as_of_source"))
    # Historical artifacts sometimes called the effective date an IBKR API
    # value.  The provider does not supply that date, so never preserve that
    # claim in normalized provenance.
    if oi_as_of_source == "ibkr_api":
        oi_as_of = None
        oi_as_of_source = None
    oi_source = _text_or_none(
        row.get("open_interest_source") or row.get("openInterestSource")
    )
    oi_value = row.get("open_interest")
    if _is_missing(oi_value):
        oi_value = row.get("openInterest")
    has_oi_value = not _is_missing(oi_value)
    if not oi_as_of and has_oi_value and oi_observed_at:
        oi_as_of, inferred_source = infer_open_interest_as_of(oi_observed_at)
        if oi_as_of and inferred_source:
            oi_as_of_source = inferred_source
        else:
            warnings.append("open_interest_as_of_inference_unavailable")
    oi_as_of_status = "available" if oi_as_of else "unavailable"
    if oi_as_of and _parse_timestamp(oi_as_of) is None:
        oi_as_of_status = "invalid"
    oi_freshness = "unknown"
    oi_age_trading_days = None
    oi_age_calendar_days = _finite_number(oi_age)
    try:
        quote_age_number = _finite_number(quote_age)
        if quote_age_number is not None and quote_age_number > effective_max_age:
            warnings.append("stale_quote")
            quote_freshness.update({
                "freshness": "stale",
                "freshness_reason": "quote_age_exceeds_limit",
                "data_age_seconds": quote_age_number,
            })
        elif not _is_missing(quote_age) and quote_age_number is None:
            warnings.append("invalid_quote_age")
    except (TypeError, ValueError):
        warnings.append("invalid_quote_age")
    try:
        if oi_as_of and oi_observed_at:
            oi_age_trading_days = trading_days_between(oi_as_of, oi_observed_at)
            as_of_date = _eastern_date(oi_as_of)
            observed_date = _eastern_date(oi_observed_at)
            if as_of_date is not None and observed_date is not None:
                oi_age_calendar_days = max((observed_date - as_of_date).days, 0)
        elif oi_age_calendar_days is not None:
            oi_age_trading_days = int(math.ceil(oi_age_calendar_days))

        if oi_age_trading_days is not None and oi_age_trading_days > 5:
            warnings.append("stale_open_interest")
            oi_freshness = "stale_over_5_days"
        elif oi_age_trading_days is not None and oi_age_trading_days > 1:
            warnings.append("open_interest_may_be_stale")
            oi_freshness = "stale_2_5_days"
        elif oi_age_trading_days is not None and oi_age_trading_days >= 0:
            oi_freshness = "fresh"
        elif not _is_missing(oi_age):
            warnings.append("invalid_open_interest_age")
            oi_freshness = "unknown"
        else:
            oi_freshness = "unknown" if has_oi_value else "unavailable"
            if oi_freshness == "unknown":
                warnings.append("open_interest_age_unavailable")
    except (TypeError, ValueError):
        warnings.append("invalid_open_interest_age")
        oi_freshness = "unknown"
    if quote_freshness["freshness"] == "stale" and "stale_quote" not in warnings:
        warnings.append("stale_quote")
    elif quote_freshness["freshness"] == "invalid":
        warnings.append("invalid_quote_timestamp")
    elif quote_freshness["freshness"] == "unknown":
        warnings.append("quote_freshness_unknown")
    if is_degraded_market_data(market_data_type):
        warnings.append("delayed_or_frozen_market_data")
    if row.get("outside_rth"): warnings.append("outside_rth")
    exchange = _text_or_none(row.get("exchange")) or _text_or_none(row.get("primaryExchange"))
    exchanges = [
        _text_or_none(row.get(key))
        for key in ("bid_exchange", "ask_exchange", "last_exchange")
        if _text_or_none(row.get(key))
    ]
    condition = row.get("quote_condition")
    if _is_missing(condition):
        condition = row.get("quote_conditions")
    if _is_missing(condition):
        condition = None
    condition_available = row.get("quote_condition_available")
    if _is_missing(condition_available):
        condition_available = None
    condition_source = row.get("quote_condition_source")
    if condition_available is True:
        condition_status = "available"
    elif condition_available is False:
        condition_status = "unavailable"
    elif _condition_tokens(condition):
        condition_status = "present_without_availability_flag"
    else:
        condition_status = "unverified"
    exchange_status = "present" if exchange or exchanges else "missing"
    if not exchange and not exchanges: warnings.append("exchange_provenance_missing")
    if _condition_tokens(condition) & _NON_EXECUTABLE_CONDITIONS:
        warnings.append("non_executable_quote_condition")
    if not finite_bid or not finite_ask or bid_number <= 0 or ask_number <= 0: warnings.append("one_sided_or_missing_quote")
    if finite_bid and finite_ask and ask_number < bid_number: warnings.append("crossed_market")
    if bid_size is None or ask_size is None or bid_size <= 0 or ask_size <= 0:
        warnings.append("quote_size_unavailable")
    spread_pct = None
    if finite_bid and finite_ask and bid_number and ask_number and ask_number >= bid_number:
        mid = (bid_number + ask_number) / 2
        spread_pct = (ask_number - bid_number) / mid * 100 if mid else None
        if spread_pct is not None and spread_pct > 20: warnings.append("wide_spread")
    greek_source = _text_or_none(row.get("greeks_source_effective")) or _text_or_none(row.get("greeks_source"))
    iv_source = _text_or_none(row.get("iv_source"))
    greek_values_present = any(
        _finite_number(row.get(key)) is not None
        for key in ("delta", "gamma", "theta", "vega")
    )
    iv_present = any(
        _finite_number(row.get(key)) is not None
        for key in ("impliedVolatility", "implied_volatility", "implied_volatility_percent", "implied_volatility_decimal")
    )
    if not greek_source:
        greek_source = "unknown" if greek_values_present else "unavailable"
    if not iv_source:
        iv_source = "unknown" if iv_present else "unavailable"
    if str(greek_source).lower() in {"local_calculator_fallback", "self_calculated", "default"}:
        warnings.append("self_calculated_greeks_fallback")
    if str(iv_source).lower() in {"local_calculator_fallback", "self_calculated", "default"}:
        warnings.append("self_calculated_iv_fallback")
    oi_age_severity = (
        "INFO" if oi_freshness == "fresh"
        else "WARNING" if oi_freshness in {"stale_2_5_days", "stale_over_5_days", "stale"}
        else "WARNING" if oi_freshness in {"unknown", "unavailable"} and has_oi_value
        else "INFO"
    )
    return {"source_priority": "ibkr", "greeks_priority": "ibkr_then_self_calculated",
            "bid_ask_estimated": bid_ask_estimated,
            "bid_ask_source": bid_ask_source,
            "quote_execution_status": "non_executable" if bid_ask_estimated else "unverified",
            "exchange": exchange, "exchange_provenance_status": exchange_status,
            "bid_exchange": row.get("bid_exchange"),
            "ask_exchange": row.get("ask_exchange"), "last_exchange": row.get("last_exchange"),
            "quote_condition": condition, "quote_condition_available": condition_available,
            "quote_condition_source": condition_source, "quote_condition_status": condition_status,
            "quote_age_seconds": quote_age,
            "bid_size": int(bid_size) if bid_size is not None and bid_size.is_integer() else bid_size,
            "ask_size": int(ask_size) if ask_size is not None and ask_size.is_integer() else ask_size,
            "source_timestamp": quote_freshness["source_timestamp"],
            "quote_observed_at": quote_freshness["observed_at"],
            "quote_freshness": quote_freshness["freshness"],
            "quote_freshness_reason": quote_freshness["freshness_reason"],
            "quote_age_limit_seconds": quote_freshness["freshness_max_age_seconds"],
            "data_age_seconds": quote_freshness["data_age_seconds"],
            "open_interest": (
                row.get("open_interest")
                if not _is_missing(row.get("open_interest"))
                else row.get("openInterest")
            ),
            "open_interest_source": oi_source,
            "open_interest_as_of": oi_as_of,
            "open_interest_as_of_status": oi_as_of_status,
            "open_interest_as_of_source": oi_as_of_source,
            "open_interest_observed_at": oi_observed_at,
            "open_interest_age_days": round(oi_age_calendar_days, 6) if oi_age_calendar_days is not None else None,
            "open_interest_age_trading_days": oi_age_trading_days,
            "open_interest_freshness": oi_freshness,
            "open_interest_age_severity": oi_age_severity,
            "spread_pct": round(spread_pct, 4) if spread_pct is not None else None,
            "warnings": warnings, "status": "degraded" if warnings else "good",
            "iv_source": iv_source, "greeks_source": greek_source,
            "greeks_reliability": "ibkr_authoritative" if str(greek_source).lower().startswith("ibkr") else "fallback_or_unknown",
            "iv_reliability": "ibkr_authoritative" if str(iv_source).lower().startswith("ibkr") else "fallback_or_unknown"}
