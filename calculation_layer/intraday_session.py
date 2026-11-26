"""Session-date helpers for US equity intraday bars.

IBKR intraday bars requested with ``formatDate=1`` may arrive with naive
timestamps. Those timestamps represent exchange-local wall time, so interpret
naive values as America/New_York and normalize aware values to the same zone.
"""

from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

import pandas as pd


EASTERN = ZoneInfo("America/New_York")


def eastern_session_date(now: datetime | None = None) -> date:
    """Return the current date in the US Eastern timezone."""
    current = now or datetime.now(EASTERN)
    if current.tzinfo is None:
        current = current.replace(tzinfo=EASTERN)
    else:
        current = current.astimezone(EASTERN)
    return current.date()


def normalize_session_date(session_date: date | datetime | str | None = None) -> date:
    """Normalize an optional session date, defaulting to today's Eastern date."""
    if session_date is None:
        return eastern_session_date()
    if isinstance(session_date, datetime):
        return session_date.astimezone(EASTERN).date() if session_date.tzinfo else session_date.date()
    if isinstance(session_date, date):
        return session_date
    return date.fromisoformat(str(session_date).strip()[:10])


def filter_intraday_bars_for_session(
    intraday_df: pd.DataFrame | None,
    session_date: date | datetime | str | None = None,
) -> tuple[pd.DataFrame | None, date]:
    """Return only bars belonging to one Eastern session, with ET timestamps.

    Empty results stay empty. Callers must not fall back to another session's
    bars because that would produce stale VWAP or opening-range signals.
    """
    target_date = normalize_session_date(session_date)
    if intraday_df is None or not hasattr(intraday_df, "index"):
        return None, target_date

    empty = intraday_df.iloc[0:0].copy()
    try:
        index = pd.DatetimeIndex(pd.to_datetime(intraday_df.index, errors="coerce"))
        if index.tz is None:
            index = index.tz_localize(EASTERN, ambiguous="NaT", nonexistent="NaT")
        else:
            index = index.tz_convert(EASTERN)

        mask = [not pd.isna(stamp) and stamp.date() == target_date for stamp in index]
        positions = [position for position, keep in enumerate(mask) if keep]
        if not positions:
            return empty, target_date

        filtered = intraday_df.iloc[positions].copy()
        filtered.index = index[positions]
        return filtered, target_date
    except (TypeError, ValueError, AttributeError):
        return empty, target_date
