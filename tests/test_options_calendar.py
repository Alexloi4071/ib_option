from datetime import date, datetime

import pandas as pd
import pytest

from utils.options_calendar import (
    EASTERN,
    remaining_trading_sessions,
    previous_trading_day,
    trading_days_between,
    select_explicit_intraday_expirations,
    select_default_expiration,
    select_listed_expirations,
    time_to_option_expiration_years,
)


def test_previous_trading_day_skips_weekends_and_thanksgiving_holiday():
    assert previous_trading_day("2026-11-25T09:43:00-05:00") == date(2026, 11, 24)
    assert previous_trading_day("2026-11-27T09:00:00-05:00") == date(2026, 11, 25)
    assert previous_trading_day("2026-11-30T09:00:00-05:00") == date(2026, 11, 27)


def test_trading_day_age_counts_sessions_after_asof_through_observation_day():
    assert trading_days_between("2026-11-27", "2026-11-30") == 1
    assert trading_days_between("2026-11-24", "2026-11-30") == 3


class _MarketCalendar:
    def __init__(self, closes):
        self.closes = closes

    def schedule(self, start_date, end_date):
        return pd.DataFrame({'market_close': self.closes})


def test_same_day_expiration_has_positive_horizon_until_regular_close():
    calendar = _MarketCalendar([pd.Timestamp('2026-10-19 20:00:00', tz='UTC')])
    now = datetime(2026, 10, 19, 15, 30, tzinfo=EASTERN)

    assert time_to_option_expiration_years(date(2026, 10, 19), now=now, market_calendar=calendar) == pytest.approx(
        0.5 / (365 * 24)
    )
    assert remaining_trading_sessions(date(2026, 10, 19), now=now, market_calendar=calendar) == 1


def test_same_day_expiration_is_zero_at_close_and_counts_future_sessions():
    calendar = _MarketCalendar([
        pd.Timestamp('2026-10-19 20:00:00', tz='UTC'),
        pd.Timestamp('2026-10-20 20:00:00', tz='UTC'),
    ])
    now = datetime(2026, 10, 19, 16, 0, tzinfo=EASTERN)

    assert time_to_option_expiration_years(date(2026, 10, 19), now=now, market_calendar=calendar) == 0
    assert remaining_trading_sessions(date(2026, 10, 20), now=now, market_calendar=calendar) == 1


def test_early_close_calendar_close_is_used():
    calendar = _MarketCalendar([pd.Timestamp('2026-11-27 18:00:00', tz='UTC')])
    before_close = datetime(2026, 11, 27, 12, 30, tzinfo=EASTERN)
    after_close = datetime(2026, 11, 27, 13, 1, tzinfo=EASTERN)

    assert time_to_option_expiration_years(
        date(2026, 11, 27), now=before_close, market_calendar=calendar
    ) == pytest.approx(0.5 / (365 * 24))
    assert time_to_option_expiration_years(
        date(2026, 11, 27), now=after_close, market_calendar=calendar
    ) == 0


def test_non_session_expiration_is_unavailable():
    calendar = _MarketCalendar([])

    assert time_to_option_expiration_years(
        date(2026, 10, 18),
        now=datetime(2026, 10, 16, 12, 0, tzinfo=EASTERN),
        market_calendar=calendar,
    ) == 0


def test_default_expiration_selection_excludes_expiries_under_30_days():
    now = datetime(2026, 10, 29, 12, 0, tzinfo=EASTERN)

    class ExpiryCalendar:
        closes = {
            "2026-10-30": pd.Timestamp("2026-10-30 20:00:00", tz="UTC"),
            "2026-11-27": pd.Timestamp("2026-11-27 21:00:00", tz="UTC"),
            "2027-01-27": pd.Timestamp("2027-01-27 21:00:00", tz="UTC"),
        }

        def schedule(self, start_date, end_date):
            close = self.closes.get(start_date)
            return pd.DataFrame({'market_close': [close] if close is not None else []})

    selected = select_listed_expirations(
        ["2026-10-30", "2026-11-27", "2027-01-27", "2027-02-26"],
        now=now,
        market_calendar=ExpiryCalendar(),
    )

    assert [expiration for expiration, _ in selected] == ["2027-01-27"]


def test_default_expiration_selection_includes_30_and_90_day_boundaries():
    now = datetime(2026, 10, 31, 12, 0, tzinfo=EASTERN)

    class BoundaryCalendar:
        closes = {
            "2026-11-29": pd.Timestamp("2026-11-29 21:00:00", tz="UTC"),
            "2026-11-30": pd.Timestamp("2026-11-30 21:00:00", tz="UTC"),
            "2027-01-29": pd.Timestamp("2027-01-29 21:00:00", tz="UTC"),
            "2027-01-30": pd.Timestamp("2027-01-30 21:00:00", tz="UTC"),
        }

        def schedule(self, start_date, end_date):
            close = self.closes.get(start_date)
            return pd.DataFrame({'market_close': [close] if close is not None else []})

    selected = select_listed_expirations(
        ["2026-11-29", "2026-11-30", "2027-01-29", "2027-01-30"],
        now=now,
        market_calendar=BoundaryCalendar(),
    )

    assert selected == [("2026-11-30", 30), ("2027-01-29", 90)]


def test_default_expiration_is_nearest_listed_date_within_30_to_90_days():
    now = datetime(2026, 10, 31, 12, 0, tzinfo=EASTERN)
    expiration = select_default_expiration(
        ["2026-11-01", "2026-11-30", "2027-01-29", "2027-01-30"],
        now=now,
    )

    assert expiration == "2026-11-30"


def test_default_expiration_is_unavailable_when_no_listed_date_meets_window():
    now = datetime(2026, 10, 31, 12, 0, tzinfo=EASTERN)

    assert select_default_expiration(["2026-11-01", "2027-02-01"], now=now) is None


def test_explicit_missing_expiration_does_not_fall_back_to_default_scan():
    now = datetime(2026, 10, 29, 12, 0, tzinfo=EASTERN)
    calendar = _MarketCalendar([pd.Timestamp("2026-11-27 21:00:00", tz="UTC")])

    selected = select_listed_expirations(
        ["2026-11-27", "2026-12-18"],
        now=now,
        requested_expirations=["2026-12-04"],
        market_calendar=calendar,
    )

    assert selected == []


def test_explicit_expiration_can_be_outside_default_90_day_window():
    now = datetime(2026, 10, 29, 12, 0, tzinfo=EASTERN)
    expiration = "2027-02-26"
    calendar = _MarketCalendar([pd.Timestamp("2027-02-26 21:00:00", tz="UTC")])

    selected = select_listed_expirations(
        [expiration],
        now=now,
        requested_expirations=[expiration],
        market_calendar=calendar,
    )

    assert selected == [(expiration, 120)]


def test_explicit_same_day_expiration_is_allowed_before_close():
    expiration = "2026-10-30"
    calendar = _MarketCalendar([pd.Timestamp("2026-10-30 20:00:00", tz="UTC")])
    selected = select_listed_expirations(
        [expiration],
        now=datetime(2026, 10, 30, 10, 0, tzinfo=EASTERN),
        requested_expirations=[expiration],
        market_calendar=calendar,
    )

    assert selected == [(expiration, 0)]


def test_explicit_same_day_expiration_is_unavailable_after_close():
    expiration = "2026-10-30"
    calendar = _MarketCalendar([pd.Timestamp("2026-10-30 20:00:00", tz="UTC")])
    selected = select_listed_expirations(
        [expiration],
        now=datetime(2026, 10, 30, 16, 1, tzinfo=EASTERN),
        requested_expirations=[expiration],
        market_calendar=calendar,
    )

    assert selected == []


def test_intraday_expiry_filter_requires_explicit_0_or_1_day_dates():
    now = datetime(2026, 11, 4, 10, 0, tzinfo=EASTERN)

    class IntradayCalendar:
        closes = {
            "2026-11-04": pd.Timestamp("2026-11-04 21:00:00", tz="UTC"),
            "2026-11-05": pd.Timestamp("2026-11-05 21:00:00", tz="UTC"),
        }

        def schedule(self, start_date, end_date):
            close = self.closes.get(start_date)
            return pd.DataFrame({'market_close': [close] if close is not None else []})

    selected = select_explicit_intraday_expirations(
        ["20261104", "2026-11-05", "2026-12-04", "2026-11-05"],
        now=now,
        market_calendar=IntradayCalendar(),
    )

    assert selected == ["2026-11-04", "2026-11-05"]
    assert select_explicit_intraday_expirations(
        ["2026-12-04"], now=now, market_calendar=IntradayCalendar()
    ) == []
    assert select_explicit_intraday_expirations(
        [], now=now, market_calendar=IntradayCalendar()
    ) == []


def test_intraday_expiry_filter_rejects_same_day_expiry_after_close():
    expiration = "2026-11-04"
    calendar = _MarketCalendar([pd.Timestamp("2026-11-04 21:00:00", tz="UTC")])

    assert select_explicit_intraday_expirations(
        [expiration],
        now=datetime(2026, 11, 4, 16, 1, tzinfo=EASTERN),
        market_calendar=calendar,
    ) == []
