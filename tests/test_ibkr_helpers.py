import pytest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from data_layer.ibkr_client import (
    IBKRClient,
    is_ibkr_client_id_conflict,
    normalize_ibkr_expiration,
    normalize_ibkr_percentage_value,
    probe_ibkr_api_ports,
)


def test_historical_request_uses_explicit_timeout_without_another_connection():
    requests = []
    client = IBKRClient.__new__(IBKRClient)
    client.is_connected = lambda: True
    client.ib = SimpleNamespace(
        qualifyContracts=lambda contract: [contract],
        reqHistoricalData=lambda contract, **kwargs: requests.append(kwargs) or [
            SimpleNamespace(date=datetime(2026, 11, 24), open=100., high=103., low=99., close=102., volume=20)],
    )
    frame = client.get_historical_data('TEST', period='1y', interval='1d', request_timeout=20)
    assert len(requests) == 1
    assert requests[0]['timeout'] == 20
    assert requests[0]['useRTH'] is True
    assert requests[0]['whatToShow'] == 'TRADES'
    assert frame.iloc[0]['Close'] == 102


def test_normalize_ibkr_expiration_accepts_slash_format():
    normalized = normalize_ibkr_expiration('2026/6/18')

    assert normalized['canonical'] == '2026-06-18'
    assert normalized['ibkr'] == '20260618'


def test_normalize_ibkr_expiration_accepts_compact_format():
    normalized = normalize_ibkr_expiration('20260618')

    assert normalized['canonical'] == '2026-06-18'
    assert normalized['ibkr'] == '20260618'


def test_normalize_ibkr_expiration_rejects_invalid_format():
    with pytest.raises(ValueError):
        normalize_ibkr_expiration('18-06-2026')


def test_is_ibkr_client_id_conflict_matches_error_code_without_message():
    assert is_ibkr_client_id_conflict('', error_code=326) is True


def test_is_ibkr_client_id_conflict_matches_message_text():
    assert is_ibkr_client_id_conflict(
        'Unable to connect as the client id is already in use. Retry with a unique client id.'
    ) is True


def test_probe_ibkr_api_ports_reports_listeners_without_api_handshake(monkeypatch):
    calls = []

    class FakeSocket:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def fake_create_connection(address, timeout):
        calls.append((address, timeout))
        if address[1] == 4002:
            return FakeSocket()
        raise OSError('connection refused')

    monkeypatch.setattr('data_layer.ibkr_client.socket.create_connection', fake_create_connection)

    assert probe_ibkr_api_ports('127.0.0.1', ports=[4001, 4002], timeout=0.2) == {
        4001: False,
        4002: True,
    }
    assert calls == [(('127.0.0.1', 4001), 0.2), (('127.0.0.1', 4002), 0.2)]


def test_connect_uses_read_only_api_mode_and_disconnects():
    class FakeIB:
        def __init__(self):
            self.errorEvent = None
            self.connected = False
            self.connect_kwargs = None
            self.market_data_types = []

        def isConnected(self):
            return self.connected

        def connect(self, **kwargs):
            self.connect_kwargs = kwargs
            self.connected = True

        def reqMarketDataType(self, data_type):
            self.market_data_types.append(data_type)

        def disconnect(self):
            self.connected = False

    fake = FakeIB()
    client = IBKRClient(mode='paper', ib_instance=fake)

    assert client.connect(timeout=3) is True
    assert fake.connect_kwargs['readonly'] is True
    assert fake.connect_kwargs['timeout'] == 3
    assert fake.market_data_types

    client.disconnect()
    assert fake.connected is False


def test_intraday_historical_bars_request_utc_aware_timestamps():
    class FakeIB:
        errorEvent = None

        def __init__(self):
            self.request = None

        def isConnected(self):
            return True

        def qualifyContracts(self, contract):
            return [contract]

        def reqHistoricalData(self, contract, **kwargs):
            self.request = kwargs
            return [SimpleNamespace(
                date=datetime(2026, 11, 4, 17, 30, tzinfo=timezone.utc),
                open=100.0,
                high=101.0,
                low=99.0,
                close=100.5,
                volume=1000,
            )]

    fake = FakeIB()
    client = IBKRClient(mode='paper', ib_instance=fake)

    bars = client.get_historical_data('AAPL', period='1d', interval='15m')

    assert fake.request['formatDate'] == 2
    assert str(bars.index.tz) == 'UTC'
    assert bars.index.tz_convert('America/New_York')[0].date().isoformat() == '2026-11-04'
    assert datetime.fromisoformat(bars.attrs['requested_at']) <= datetime.fromisoformat(bars.attrs['observed_at'])


def test_connect_error_exposes_available_alternate_listener(monkeypatch):
    class FakeIB:
        def __init__(self):
            self.errorEvent = None

        def isConnected(self):
            return False

        def connect(self, **kwargs):
            raise OSError('[WinError 1225] The remote computer refused the network connection')

        def disconnect(self):
            return None

    monkeypatch.setattr(
        'data_layer.ibkr_client.probe_ibkr_api_ports',
        lambda **kwargs: {4001: False, 4002: True, 7496: False, 7497: False},
    )
    monkeypatch.setattr('data_layer.ibkr_client.time.sleep', lambda *_args: None)

    client = IBKRClient(host='127.0.0.1', port=4001, mode='live', ib_instance=FakeIB())
    client.max_connection_attempts = 1

    assert client.connect(timeout=1) is False
    assert 'listener(s) detected on [4002]' in client.last_error
    assert 'selected 127.0.0.1:4001 is unavailable' in client.last_error


def test_normalize_ibkr_percentage_value_converts_decimal_to_percent():
    assert normalize_ibkr_percentage_value(0.40361412485526327) == pytest.approx(40.36141248552633)


def test_normalize_ibkr_percentage_value_preserves_existing_percent():
    assert normalize_ibkr_percentage_value(40.36) == pytest.approx(40.36)


def test_get_stock_price_uses_empty_generic_ticks_for_snapshot():
    class FakeIB:
        def __init__(self):
            self.calls = []
            self.data = SimpleNamespace(last=123.4, close=122.0, bid=123.3, ask=123.5)
            self.errorEvent = None

        def isConnected(self):
            return True

        def qualifyContracts(self, contract):
            return [contract]

        def reqMktData(self, contract, *args, **kwargs):
            self.calls.append((args, kwargs))
            return self.data

        def sleep(self, seconds):
            return None

        def ticker(self, contract):
            return self.data

    fake = FakeIB()
    client = IBKRClient(mode='paper', ib_instance=fake)
    assert client.get_stock_price('AAPL') == pytest.approx(123.4)
    assert fake.calls[0][0][0] == ''
    assert fake.calls[0][0][1:] == (True, False)


def test_get_stock_price_snapshot_uses_ticker_returned_by_req_mkt_data():
    class FakeIB:
        def __init__(self):
            self.data = SimpleNamespace(last=321.4, close=None, bid=None, ask=None)
            self.errorEvent = None

        def isConnected(self):
            return True

        def qualifyContracts(self, contract):
            return [contract]

        def reqMktData(self, contract, *args, **kwargs):
            return self.data

        def sleep(self, seconds):
            return None

        def ticker(self, contract):
            return None

    snapshot = IBKRClient(mode='paper', ib_instance=FakeIB()).get_stock_price_snapshot('AAPL')
    assert snapshot['status'] == 'available'
    assert snapshot['price'] == pytest.approx(321.4)
    assert snapshot['source'] == 'ibkr_stock_last'
    assert snapshot['read_only'] is True


def test_get_stock_price_uses_market_price_when_last_and_close_are_missing():
    class FakeIB:
        def __init__(self):
            self.data = SimpleNamespace(last=None, close=None, bid=None, ask=None)
            self.errorEvent = None

        def isConnected(self):
            return True

        def qualifyContracts(self, contract):
            return [contract]

        def reqMktData(self, contract, *args, **kwargs):
            return self.data

        def sleep(self, seconds):
            return None

        def ticker(self, contract):
            self.data.marketPrice = lambda: 201.25
            return self.data

    assert IBKRClient(mode='paper', ib_instance=FakeIB()).get_stock_price('AAPL') == pytest.approx(201.25)


def test_get_stock_price_uses_valid_bid_ask_midpoint_as_last_fallback():
    class FakeIB:
        def __init__(self):
            self.data = SimpleNamespace(last=None, close=None, bid=199.5, ask=200.5)
            self.errorEvent = None

        def isConnected(self):
            return True

        def qualifyContracts(self, contract):
            return [contract]

        def reqMktData(self, contract, *args, **kwargs):
            return self.data

        def sleep(self, seconds):
            return None

        def ticker(self, contract):
            self.data.marketPrice = lambda: None
            return self.data

    assert IBKRClient(mode='paper', ib_instance=FakeIB()).get_stock_price('AAPL') == pytest.approx(200.0)


def test_stock_snapshot_marks_live_observation_recent_without_provider_asof():
    class FakeIB:
        def __init__(self):
            self.data = SimpleNamespace(last=321.4, close=None, bid=None, ask=None, time=None)
            self.errorEvent = None

        def isConnected(self):
            return True

        def qualifyContracts(self, contract):
            return [contract]

        def reqMktData(self, contract, *args, **kwargs):
            return self.data

        def sleep(self, seconds):
            return None

        def ticker(self, contract):
            return self.data

    client = IBKRClient(mode='paper', ib_instance=FakeIB(), market_data_type=1)
    snapshot = client.get_stock_price_snapshot('AAPL')

    assert snapshot['freshness'] == 'observed_recent'
    assert snapshot['quote_usable_for_execution'] is True
    assert snapshot['realtime_eligible'] is False
    assert snapshot['source_timestamp'] is None
    assert snapshot['observed_at']


def test_stock_snapshot_keeps_previous_close_out_of_execution_gate():
    class FakeIB:
        def __init__(self):
            self.data = SimpleNamespace(last=None, close=120.0, bid=None, ask=None, time=None)
            self.errorEvent = None

        def isConnected(self):
            return True

        def qualifyContracts(self, contract):
            return [contract]

        def reqMktData(self, contract, *args, **kwargs):
            return self.data

        def sleep(self, seconds):
            return None

        def ticker(self, contract):
            return self.data

    client = IBKRClient(mode='paper', ib_instance=FakeIB(), market_data_type=2)
    snapshot = client.get_stock_price_snapshot('AAPL')

    assert snapshot['source'] == 'ibkr_stock_close'
    assert snapshot['price_is_previous_close'] is True
    assert snapshot['quote_usable_for_execution'] is False
    assert snapshot['price_timestamp_status'] == 'previous_close_not_current_quote'


def test_stock_snapshot_blocks_delayed_quote_even_when_observed_recent():
    class FakeIB:
        def __init__(self):
            self.data = SimpleNamespace(last=321.4, close=None, bid=None, ask=None, time=None)
            self.errorEvent = None

        def isConnected(self):
            return True

        def qualifyContracts(self, contract):
            return [contract]

        def reqMktData(self, contract, *args, **kwargs):
            return self.data

        def sleep(self, seconds):
            return None

        def ticker(self, contract):
            return self.data

    client = IBKRClient(mode='paper', ib_instance=FakeIB(), market_data_type=3)
    snapshot = client.get_stock_price_snapshot('AAPL')

    assert snapshot['freshness'] == 'unknown'
    assert snapshot['quote_usable_for_execution'] is False
    assert snapshot['quote_freshness_warning'] == 'delayed_or_frozen_market_data'


def test_stock_snapshot_blocks_live_quote_with_old_tick_timestamp():
    class FakeIB:
        def __init__(self):
            self.data = SimpleNamespace(
                last=321.4,
                close=None,
                bid=None,
                ask=None,
                time=datetime.now(timezone.utc) - timedelta(minutes=16),
            )
            self.errorEvent = None

        def isConnected(self):
            return True

        def qualifyContracts(self, contract):
            return [contract]

        def reqMktData(self, contract, *args, **kwargs):
            return self.data

        def sleep(self, seconds):
            return None

        def ticker(self, contract):
            return self.data

    client = IBKRClient(mode='paper', ib_instance=FakeIB(), market_data_type=1)
    snapshot = client.get_stock_price_snapshot('AAPL')

    assert snapshot['freshness'] == 'stale'
    assert snapshot['data_age_seconds'] >= 960
    assert snapshot['quote_usable_for_execution'] is False
