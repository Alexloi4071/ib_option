"""Helpers for standard US equity-option expiration dates."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime, time, timedelta, timezone
from math import isfinite
from typing import Any
from zoneinfo import ZoneInfo


EASTERN = ZoneInfo("America/New_York")
CALENDAR_DAYS_PER_YEAR = 365.0
CALENDAR_THETA_BASIS = "365 calendar days"
LEGACY_THETA_BASIS = "252 trading days"


def verified_theta_basis(record: Mapping[str, Any]) -> str:
    basis = record.get("theta_day_count_basis")
    if record.get("theta_day_count_basis_verified") is True:
        if basis in (CALENDAR_THETA_BASIS, LEGACY_THETA_BASIS):
            return basis
    return "unverified"


def theta_per_calendar_day(record: Mapping[str, Any]) -> float | None:
    """Read verified daily Theta, converting explicitly labelled legacy data."""
    basis = verified_theta_basis(record)
    if basis == "unverified":
        return None
    try:
        value = float(record.get("theta"))
    except (TypeError, ValueError, OverflowError):
        return None
    if not isfinite(value):
        return None
    if basis == LEGACY_THETA_BASIS:
        return value * 252.0 / CALENDAR_DAYS_PER_YEAR
    return value


def theta_basis_metadata(record: Mapping[str, Any]) -> dict:
    """Label the original value without assuming a basis for provider data."""
    basis = verified_theta_basis(record)
    units = {
        CALENDAR_THETA_BASIS: "USD per calendar day",
        LEGACY_THETA_BASIS: "USD per trading day",
    }
    return {
        "theta_day_count_basis": basis,
        "theta_day_count_basis_verified": basis in units,
        "theta_unit": units.get(basis, "basis unverified"),
    }


def theta_basis_label(record: Mapping[str, Any]) -> str:
    basis = verified_theta_basis(record)
    return "basis unverified" if basis == "unverified" else basis



def _get_nyse_calendar(market_calendar: Any = None) -> Any:
    """Return the NYSE calendar used for all trading-day calculations."""
    if market_calendar is not None:
        return market_calendar
    try:
        import pandas_market_calendars as calendars

        return calendars.get_calendar("NYSE")
    except Exception as exc:  # pragma: no cover - dependency is required in production
        raise RuntimeError("pandas_market_calendars with the NYSE calendar is required") from exc


def _as_eastern_date(value: date | datetime | str) -> date:
    if isinstance(value, datetime):
        parsed = value
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=EASTERN)
        return parsed.astimezone(EASTERN).date()
    if isinstance(value, date):
        return value
    text = str(value).strip().replace("Z", "+00:00")
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=EASTERN)
    return parsed.astimezone(EASTERN).date()


def previous_trading_day(
    observed_date: date | datetime | str,
    *,
    market_calendar: Any = None,
) -> date:
    """Return the NYSE session immediately before ``observed_date``.

    The calculation deliberately uses the exchange calendar so weekends and
    holidays, including Thanksgiving, cannot be mistaken for an OI session.
    """
    observed = _as_eastern_date(observed_date)
    calendar = _get_nyse_calendar(market_calendar)
    start = observed - timedelta(days=14)
    end = observed - timedelta(days=1)
    valid_days = calendar.valid_days(start_date=start.isoformat(), end_date=end.isoformat())
    if len(valid_days) == 0:
        raise ValueError(f"No NYSE trading day before {observed.isoformat()}")
    last = valid_days[-1]
    return last.date() if hasattr(last, "date") else date.fromisoformat(str(last)[:10])


def trading_days_between(
    earlier: date | datetime | str,
    later: date | datetime | str,
    *,
    market_calendar: Any = None,
) -> int:
    """Count NYSE sessions strictly after ``earlier`` through ``later``."""
    start = _as_eastern_date(earlier)
    end = _as_eastern_date(later)
    if end <= start:
        return 0
    calendar = _get_nyse_calendar(market_calendar)
    valid_days = calendar.valid_days(
        start_date=(start + timedelta(days=1)).isoformat(),
        end_date=end.isoformat(),
    )
    return int(len(valid_days))


def time_to_option_expiration_years(
    expiration_date: str | date | datetime,
    *,
    now: datetime | None = None,
    market_calendar: Any = None,
) -> float:
    """Return actual/365 years remaining until the expiry session close.

    Equity options stop trading at the regular session close (including early
    closes). Same-day expiry therefore has a positive fractional horizon
    before that close and exactly zero afterwards.
    """
    if isinstance(expiration_date, datetime):
        expiry_day = expiration_date.date()
    elif isinstance(expiration_date, date):
        expiry_day = expiration_date
    else:
        expiry_day = date.fromisoformat(str(expiration_date)[:10])

    valuation_time = now or datetime.now(EASTERN)
    if valuation_time.tzinfo is None:
        valuation_time = valuation_time.replace(tzinfo=EASTERN)
    valuation_time = valuation_time.astimezone(EASTERN)

    if market_calendar is None:
        try:
            import pandas_market_calendars as calendars

            market_calendar = calendars.get_calendar("NYSE")
        except Exception:
            market_calendar = None

    expiry_close = None
    if market_calendar is not None:
        try:
            schedule = market_calendar.schedule(
                start_date=expiry_day.isoformat(),
                end_date=expiry_day.isoformat(),
            )
            if not len(schedule):
                return 0.0
            close_value = schedule.iloc[0]["market_close"]
            expiry_close = close_value.to_pydatetime() if hasattr(close_value, "to_pydatetime") else close_value
        except Exception:
            expiry_close = None

    if expiry_close is None:
        # A valid option expiration is a session date. The fallback keeps this
        # utility usable where the exchange-calendar dependency is unavailable.
        expiry_close = datetime.combine(expiry_day, time(16, 0), tzinfo=EASTERN)
    elif expiry_close.tzinfo is None:
        expiry_close = expiry_close.replace(tzinfo=EASTERN)
    else:
        expiry_close = expiry_close.astimezone(EASTERN)

    remaining_seconds = max(0.0, (
        expiry_close.astimezone(timezone.utc) - valuation_time.astimezone(timezone.utc)
    ).total_seconds())
    return remaining_seconds / (CALENDAR_DAYS_PER_YEAR * 24.0 * 60.0 * 60.0)


def remaining_trading_sessions(
    expiration_date: str | date | datetime,
    *,
    now: datetime | None = None,
    market_calendar: Any = None,
) -> int:
    """Count sessions whose close is still ahead, through the expiry close."""
    if isinstance(expiration_date, datetime):
        expiry_day = expiration_date.date()
    elif isinstance(expiration_date, date):
        expiry_day = expiration_date
    else:
        expiry_day = date.fromisoformat(str(expiration_date)[:10])

    valuation_time = now or datetime.now(EASTERN)
    if valuation_time.tzinfo is None:
        valuation_time = valuation_time.replace(tzinfo=EASTERN)
    valuation_time = valuation_time.astimezone(EASTERN)
    if expiry_day < valuation_time.date():
        return 0

    if market_calendar is None:
        try:
            import pandas_market_calendars as calendars

            market_calendar = calendars.get_calendar("NYSE")
        except Exception:
            market_calendar = None

    if market_calendar is not None:
        try:
            schedule = market_calendar.schedule(
                start_date=valuation_time.date().isoformat(),
                end_date=expiry_day.isoformat(),
            )
            count = 0
            for close_value in schedule["market_close"]:
                close = close_value.to_pydatetime() if hasattr(close_value, "to_pydatetime") else close_value
                if close.tzinfo is None:
                    close = close.replace(tzinfo=EASTERN)
                else:
                    close = close.astimezone(EASTERN)
                count += close > valuation_time
            return int(count)
        except Exception:
            pass

    # Dependency-free approximation; holidays cannot be excluded here.
    count = 0
    current_day = valuation_time.date()
    while current_day <= expiry_day:
        if current_day.weekday() < 5:
            session_close = datetime.combine(current_day, time(16, 0), tzinfo=EASTERN)
            count += session_close > valuation_time
        current_day += timedelta(days=1)
    return count


def select_listed_expirations(
    expirations: Any,
    *,
    now: datetime | None = None,
    min_days: int = 30,
    max_days: int = 90,
    requested_expirations: Any = None,
    market_calendar: Any = None,
) -> list[tuple[str, int]]:
    """Select listed expirations in the default ``min_days`` to ``max_days`` window.

    Explicit requests are matched only against the listed expirations and are
    not silently replaced by the default horizon when the requested date is
    missing or expired.
    """
    valuation_time = now or datetime.now(EASTERN)
    if valuation_time.tzinfo is None:
        valuation_time = valuation_time.replace(tzinfo=EASTERN)
    valuation_time = valuation_time.astimezone(EASTERN)

    requested = {
        str(value or "")[:10]
        for value in requested_expirations or []
        if str(value or "")[:10]
    }
    selected: list[tuple[str, int]] = []
    seen: set[str] = set()
    for value in expirations or []:
        expiration = str(value or "")[:10]
        if not expiration or expiration in seen:
            continue
        seen.add(expiration)
        if requested and expiration not in requested:
            continue
        try:
            expiry_day = date.fromisoformat(expiration)
        except ValueError:
            continue

        calendar_days = (expiry_day - valuation_time.date()).days
        if not requested and (calendar_days < min_days or calendar_days > max_days):
            continue
        remaining = time_to_option_expiration_years(
            expiry_day,
            now=valuation_time,
            market_calendar=market_calendar,
        )
        if remaining > 0:
            selected.append((expiration, calendar_days))

    return sorted(selected, key=lambda item: (item[1], item[0]))


def select_default_expiration(
    expirations: Any,
    *,
    now: datetime | None = None,
    min_days: int = 30,
    max_days: int = 90,
    market_calendar: Any = None,
) -> str | None:
    """Return the nearest listed expiry in the default 30–90 calendar-day window."""
    selected = select_listed_expirations(
        expirations,
        now=now,
        min_days=min_days,
        max_days=max_days,
        market_calendar=market_calendar,
    )
    return selected[0][0] if selected else None


def select_explicit_intraday_expirations(
    expirations: Any,
    *,
    now: datetime | None = None,
    max_calendar_days: int = 1,
    market_calendar: Any = None,
) -> list[str]:
    """Return explicitly supplied expiries that are 0–1 calendar days away.

    Intraday option filters are a separate, very short-horizon workflow. They
    must not infer permission to recommend 0DTE/1DTE contracts from the mere
    fact that the market is open or that those expiries are listed.
    """
    valuation_time = now or datetime.now(EASTERN)
    if valuation_time.tzinfo is None:
        valuation_time = valuation_time.replace(tzinfo=EASTERN)
    valuation_time = valuation_time.astimezone(EASTERN)

    selected: list[tuple[str, int]] = []
    seen: set[str] = set()
    for value in expirations or []:
        text = str(value or "").strip()
        if len(text) >= 8 and text[:8].isdigit() and (len(text) == 8 or text[8] != "-"):
            expiration = f"{text[:4]}-{text[4:6]}-{text[6:8]}"
        else:
            expiration = text[:10]
        if not expiration or expiration in seen:
            continue
        seen.add(expiration)
        try:
            expiry_day = date.fromisoformat(expiration)
        except ValueError:
            continue

        calendar_days = (expiry_day - valuation_time.date()).days
        if calendar_days < 0 or calendar_days > max(0, int(max_calendar_days)):
            continue
        if time_to_option_expiration_years(
            expiry_day,
            now=valuation_time,
            market_calendar=market_calendar,
        ) <= 0:
            continue
        selected.append((expiration, calendar_days))

    return [expiration for expiration, _ in sorted(selected, key=lambda item: (item[1], item[0]))]


def next_standard_monthly_expiration(
    reference_date: date | datetime | None = None,
    market_calendar: Any = None,
) -> str:
    """Return the next future third-Friday option expiry, adjusted for holidays."""
    if isinstance(reference_date, datetime):
        today = reference_date.date()
    elif isinstance(reference_date, date):
        today = reference_date
    else:
        today = datetime.now(EASTERN).date()

    if market_calendar is None:
        try:
            import pandas_market_calendars as calendars

            market_calendar = calendars.get_calendar("NYSE")
        except Exception:
            market_calendar = None

    year, month = today.year, today.month
    for _ in range(24):
        fifteenth = date(year, month, 15)
        third_friday = fifteenth + timedelta(days=(4 - fifteenth.weekday()) % 7)
        expiration = third_friday

        if market_calendar is not None:
            try:
                valid_days = market_calendar.valid_days(
                    start_date=(third_friday - timedelta(days=3)).isoformat(),
                    end_date=third_friday.isoformat(),
                )
                if len(valid_days) == 0:
                    year, month = _next_month(year, month)
                    continue
                last_session = valid_days[-1]
                expiration = last_session.date() if hasattr(last_session, "date") else last_session
            except Exception:
                expiration = third_friday

        if expiration > today:
            return expiration.isoformat()
        year, month = _next_month(year, month)

    raise RuntimeError("Could not determine a future standard monthly expiration")


def _next_month(year: int, month: int) -> tuple[int, int]:
    return (year + 1, 1) if month == 12 else (year, month + 1)
