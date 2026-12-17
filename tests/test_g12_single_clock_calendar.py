from datetime import datetime, date

import pytest

import utils.options_calendar as calendar
from data_layer.data_fetcher import DataFetcher


def test_calendar_unavailable_fails_closed(monkeypatch):
    monkeypatch.setattr(calendar, '_get_nyse_calendar', lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError('calendar unavailable')))
    with pytest.raises(RuntimeError):
        calendar.time_to_option_expiration_years(
            date(2027, 1, 15), now=datetime(2026, 12, 17, 10, 0, tzinfo=calendar.EASTERN)
        )


def test_fetcher_expiration_context_uses_shared_calendar_clock(monkeypatch):
    class FixedClock(datetime):
        @classmethod
        def now(cls, tz=None):
            value = datetime(2026, 12, 17, 10, 0, tzinfo=calendar.EASTERN)
            return value if tz else value.replace(tzinfo=None)

    monkeypatch.setattr(calendar, 'datetime', FixedClock)
    context = DataFetcher._get_option_expiration_context('2027-01-15')
    assert context['calendar_days_to_expiration'] == 29
