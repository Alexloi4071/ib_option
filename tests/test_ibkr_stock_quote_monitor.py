from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from data_layer.ibkr_client import IBKRClient


def client_with_stock_quote(**overrides):
    ticker = SimpleNamespace(bid=100.0, ask=100.2, last=100.1, close=99,
                             time=datetime.now(timezone.utc), marketDataType=1)
    ticker.__dict__.update(overrides)
    requests, cancellations = [], []
    client = IBKRClient.__new__(IBKRClient)
    client._current_market_data_type = 1
    client.is_connected = lambda: True
    client.is_rth = lambda: True
    client.refresh_market_data_type = lambda: None
    client.ib = SimpleNamespace(
        qualifyContracts=lambda contract: [contract],
        reqMktData=lambda *args: requests.append(args) or ticker,
        cancelMktData=lambda contract: cancellations.append(contract),
        ticker=lambda contract: ticker,
        sleep=lambda seconds: None,
    )
    return client, ticker, requests, cancellations


def test_one_stock_subscription_serves_initial_snapshot_and_later_reads():
    client, ticker, requests, cancellations = client_with_stock_quote()
    assert client.start_stock_quote_monitor('aapl')['requests'] == 1
    assert client.start_stock_quote_monitor('AAPL')['requests'] == 0
    assert client.get_stock_price_snapshot('AAPL')['price'] == pytest.approx(100.1)
    first = client.read_stock_quote_monitor('AAPL')
    ticker.bid, ticker.ask = 101.0, 101.2
    ticker.time = datetime.now(timezone.utc)
    second = client.read_stock_quote_monitor('AAPL')
    assert first['price'] == pytest.approx(100.1)
    assert second['price'] == pytest.approx(101.1)
    assert second['source'] == 'ibkr_stock_bid_ask_mid'
    assert second['quote_usable_for_execution'] is True
    assert second['additional_provider_requests'] == 0
    assert len(requests) == 1
    assert requests[0][2] is False
    assert requests[0][1] == '456'
    assert cancellations == []
    client.stop_stock_quote_monitors()
    client.stop_stock_quote_monitors()
    assert len(cancellations) == 1
    assert client.read_stock_quote_monitor('AAPL') is None


@pytest.mark.parametrize('overrides', [
    {'time': None},
    {'time': datetime.now(timezone.utc) - timedelta(hours=1)},
    {'time': datetime.now(timezone.utc) + timedelta(hours=1)},
    {'marketDataType': 3},
    {'bid': 101, 'ask': 100},
    {'bid': None, 'ask': None, 'last': None},
])
def test_monitor_cannot_invent_quote_time_or_accept_stale_delayed_missing_quotes(overrides):
    client, _, requests, _ = client_with_stock_quote(**overrides)
    client.start_stock_quote_monitor('AAPL')
    quote = client.read_stock_quote_monitor('AAPL')
    assert quote['quote_usable_for_execution'] is False
    assert quote['source_timestamp'] is None
    assert len(requests) == 1
    if overrides.get('time', 'present') is None:
        assert quote['quote_observed_at'] is None


def test_stock_quote_monitor_does_not_connect_itself():
    client, _, requests, _ = client_with_stock_quote()
    client.is_connected = lambda: False
    assert client.start_stock_quote_monitor('AAPL')['reason'] == 'ibkr_not_connected'
    assert requests == []


@pytest.mark.parametrize('dividends_available', [True, False])
def test_dividends_reuse_stock_monitor_and_never_cancel_or_add_stream(dividends_available):
    client, ticker, requests, cancellations = client_with_stock_quote()
    if dividends_available:
        ticker.dividends = SimpleNamespace(nextDate=(datetime.now()+timedelta(days=30)).date(), nextAmount=.25)
    client.start_stock_quote_monitor('AAPL')
    schedule = client.get_discrete_dividends('AAPL')
    assert len(requests) == 1
    assert cancellations == []
    assert len(schedule) == (1 if dividends_available else 0)
    client.stop_stock_quote_monitors()
    assert len(cancellations) == 1
