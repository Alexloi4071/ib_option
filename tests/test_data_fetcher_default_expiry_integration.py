from datetime import datetime

from data_layer.data_fetcher import DataFetcher
from utils import options_calendar


DEFAULT_TEST_NOW = datetime(2026, 11, 6, 10, 0, tzinfo=options_calendar.EASTERN)


class _FixedDateTime(datetime):
    @classmethod
    def now(cls, tz=None):
        if tz is None:
            return DEFAULT_TEST_NOW.replace(tzinfo=None)
        return DEFAULT_TEST_NOW.astimezone(tz)


def _minimal_fetcher(monkeypatch, expirations):
    monkeypatch.setattr(options_calendar, "datetime", _FixedDateTime)
    fetcher = DataFetcher.__new__(DataFetcher)
    fetcher.use_ibkr = False
    fetcher.reset_runtime_caches = lambda: None
    fetcher.get_stock_info = lambda _ticker, include_dark_pool=False: {
        "ticker": "TEST",
        "current_price": 100.0,
    }
    fetcher.get_option_expirations = lambda _ticker: list(expirations)
    return fetcher


def test_complete_analysis_data_requests_nearest_listed_expiry_in_default_window(monkeypatch):
    fetcher = _minimal_fetcher(
        monkeypatch,
        [
            "2026-11-20",  # 14 days: excluded
            "2026-12-04",  # 28 days: excluded
            "2026-12-11",  # 35 days: selected
            "2027-01-15",  # 70 days: eligible, but not the primary expiry
            "2027-02-04",  # 90 days: eligible boundary
            "2027-02-05",  # 91 days: excluded
        ],
    )
    requested_expirations = []

    def stop_after_chain_request(_ticker, expiration, **_kwargs):
        requested_expirations.append(expiration)
        raise RuntimeError("stop after observing selected expiry")

    fetcher.get_option_chain = stop_after_chain_request

    # The provider call is deliberately stopped here; the assertion covers the
    # production selection and request path without downloading market data.
    fetcher.get_complete_analysis_data("TEST")

    assert requested_expirations == ["2026-12-11"]


def test_complete_analysis_data_does_not_request_an_expiry_outside_default_window(monkeypatch):
    fetcher = _minimal_fetcher(monkeypatch, ["2026-11-20", "2027-02-19"])
    requested_expirations = []
    fetcher.get_option_chain = lambda _ticker, expiration, **_kwargs: requested_expirations.append(expiration)

    result = fetcher.get_complete_analysis_data("TEST")

    assert result is None
    assert requested_expirations == []


def test_complete_analysis_data_rejects_expiry_after_close_before_chain_request(monkeypatch):
    import data_layer.data_fetcher as data_fetcher_module

    valuation_time = datetime(2026, 11, 27, 13, 1, tzinfo=options_calendar.EASTERN)

    class _AfterCloseDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            if tz is None:
                return valuation_time.replace(tzinfo=None)
            return valuation_time.astimezone(tz)

    monkeypatch.setattr(data_fetcher_module, "datetime", _AfterCloseDateTime)
    monkeypatch.setattr(
        options_calendar,
        "time_to_option_expiration_years",
        lambda *_args, **_kwargs: 0.0,
    )
    fetcher = _minimal_fetcher(monkeypatch, [])
    requested_expirations = []
    fetcher.get_option_chain = lambda _ticker, expiration, **_kwargs: requested_expirations.append(expiration)

    result = fetcher.get_complete_analysis_data("TEST", expiration="2026-11-27")

    assert result is None
    assert requested_expirations == []
