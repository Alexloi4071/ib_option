"""Helpers for standard US equity-option expiration dates."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache
from typing import Any
from zoneinfo import ZoneInfo


EASTERN = ZoneInfo("America/New_York")


@lru_cache(maxsize=1)
def _cached_nyse_calendar() -> Any:
    """Cache the NYSE exchange calendar instance across calls."""
    import pandas_market_calendars as calendars

    return calendars.get_calendar("NYSE")


def _get_nyse_calendar(market_calendar: Any = None) -> Any:
    """Return the NYSE calendar used for all trading-day calculations."""
    if market_calendar is not None:
        return market_calendar
    try:
        return _cached_nyse_calendar()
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


@lru_cache(maxsize=4096)
def _previous_trading_day_cached(observed: date) -> date:
    calendar = _cached_nyse_calendar()
    start = observed - timedelta(days=14)
    end = observed - timedelta(days=1)
    valid_days = calendar.valid_days(start_date=start.isoformat(), end_date=end.isoformat())
    if len(valid_days) == 0:
        raise ValueError(f"No NYSE trading day before {observed.isoformat()}")
    last = valid_days[-1]
    return last.date() if hasattr(last, "date") else date.fromisoformat(str(last)[:10])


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
    if market_calendar is None:
        return _previous_trading_day_cached(observed)
    calendar = _get_nyse_calendar(market_calendar)
    start = observed - timedelta(days=14)
    end = observed - timedelta(days=1)
    valid_days = calendar.valid_days(start_date=start.isoformat(), end_date=end.isoformat())
    if len(valid_days) == 0:
        raise ValueError(f"No NYSE trading day before {observed.isoformat()}")
    last = valid_days[-1]
    return last.date() if hasattr(last, "date") else date.fromisoformat(str(last)[:10])


@lru_cache(maxsize=4096)
def _trading_days_between_cached(start: date, end: date) -> int:
    calendar = _cached_nyse_calendar()
    valid_days = calendar.valid_days(
        start_date=(start + timedelta(days=1)).isoformat(),
        end_date=end.isoformat(),
    )
    return int(len(valid_days))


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
    if market_calendar is None:
        return _trading_days_between_cached(start, end)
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
        market_calendar = _get_nyse_calendar()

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
        raise RuntimeError("NYSE calendar could not provide an expiration close")
    elif expiry_close.tzinfo is None:
        expiry_close = expiry_close.replace(tzinfo=EASTERN)
    else:
        expiry_close = expiry_close.astimezone(EASTERN)

    remaining_seconds = max(0.0, (
        expiry_close.astimezone(timezone.utc) - valuation_time.astimezone(timezone.utc)
    ).total_seconds())
    return remaining_seconds / (365.0 * 24.0 * 60.0 * 60.0)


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
        market_calendar = _get_nyse_calendar()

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
        except Exception as exc:
            raise RuntimeError("NYSE calendar could not provide trading sessions") from exc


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
        market_calendar = _get_nyse_calendar()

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
            except Exception as exc:
                raise RuntimeError("NYSE calendar could not validate monthly expiration") from exc

        if expiration > today:
            return expiration.isoformat()
        year, month = _next_month(year, month)

    raise RuntimeError("Could not determine a future standard monthly expiration")


def _next_month(year: int, month: int) -> tuple[int, int]:
    return (year + 1, 1) if month == 12 else (year, month + 1)
