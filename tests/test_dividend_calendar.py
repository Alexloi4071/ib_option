from datetime import date, datetime, timezone

import pandas as pd

from calculation_layer.intraday_session import EASTERN
from data_layer.data_fetcher import DataFetcher


def _fetcher(info, history, finnhub_events=None):
    fetcher = DataFetcher.__new__(DataFetcher)
    fetcher.fallback_used = {}
    fetcher.finnhub_client = None
    fetcher._get_cached_yfinance_payload = lambda _ticker, key: (
        info if key == 'info' else history
    )
    if finnhub_events is not None:
        fetcher.finnhub_client = type(
            'Finnhub', (), {'stock_dividends': lambda self, *_args, **_kwargs: finnhub_events}
        )()
    return fetcher


def test_historical_yahoo_ex_date_and_payments_do_not_create_a_future_date():
    history = pd.Series(
        [0.25, 0.25, 0.25, 0.25],
        index=pd.to_datetime(['2026-02-01', '2026-05-01', '2026-08-01', '2026-11-01']),
    )
    old_timestamp = datetime(2026, 8, 1, tzinfo=EASTERN).timestamp()
    fetcher = _fetcher(
        {'exDividendDate': old_timestamp, 'dividendRate': 1.0}, history
    )

    result = fetcher.get_dividend_calendar('TEST', as_of=date(2026, 11, 17))

    assert result['ex_dividend_date'] == ''
    assert result['event_status'] == 'historical_only'
    assert result['dividend_amount'] is None
    assert result['annual_dividend_rate'] == 1.0
    assert result['frequency'] == '季度'


def test_finnhub_historical_only_payload_is_never_returned_as_next_dividend():
    history = pd.Series(dtype=float)
    fetcher = _fetcher(
        {'dividendRate': 0.8}, history,
        [{'exDate': '2026-10-01', 'payDate': '2026-10-15', 'amount': 0.2}],
    )

    result = fetcher.get_dividend_calendar('TEST', as_of=date(2026, 11, 17))

    assert result['ex_dividend_date'] == ''
    assert result['event_status'] == 'historical_only'
    assert result['data_source'] == 'Finnhub'
    assert result['dividend_amount'] is None
    assert result['annual_dividend_rate'] == 0.8


def test_finnhub_selects_earliest_nonhistorical_event_and_uses_event_amount():
    history = pd.Series(dtype=float)
    fetcher = _fetcher(
        {'dividendRate': 1.0}, history,
        [
            {'exDate': '2027-02-01', 'payDate': '2027-02-15', 'amount': 0.30},
            {'exDate': '2026-10-01', 'payDate': '2026-10-15', 'amount': 0.25},
            {'exDate': '2026-12-01', 'payDate': '2026-12-15', 'amount': 0.27},
        ],
    )

    result = fetcher.get_dividend_calendar('TEST', as_of=date(2026, 11, 17))

    assert result['ex_dividend_date'] == '2026-12-01'
    assert result['dividend_amount'] == 0.27
    assert result['annual_dividend_rate'] == 1.0
    assert result['event_status'] == 'provider_reported_next'
    assert result['issuer_confirmed'] is False


def test_yahoo_future_ex_date_does_not_mislabel_annual_rate_as_event_amount():
    history = pd.Series(dtype=float)
    event_date = datetime(2026, 12, 1, 0, 0, tzinfo=EASTERN).timestamp()
    fetcher = _fetcher({'exDividendDate': event_date, 'dividendRate': 1.08}, history)

    result = fetcher.get_dividend_calendar('TEST', as_of=date(2026, 11, 17))

    assert result['ex_dividend_date'] == '2026-12-01'
    assert result['dividend_amount'] is None
    assert result['annual_dividend_rate'] == 1.08
    assert result['data_source'] == 'yfinance_info'
    assert result['event_status'] == 'provider_reported_next'
