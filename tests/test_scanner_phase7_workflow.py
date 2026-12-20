import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from scanner_service import ScannerService, _scanner_calendar_days, _select_scanner_expiration
from config.strategy_profiles import StrategyCriteria, StrategyProfile

FROZEN_TEST_NOW = '2026-11-16T10:00:00-05:00'
pytestmark = pytest.mark.usefixtures('frozen_clock')


class _Finviz:
    def get_screener_results(self, filters, limit=10):
        return [{"symbol": "aapl", "rsi": 55}]


class _Fetcher:
    def __init__(self):
        self.calls = []
        self.kwargs = []

    def get_option_chain(self, ticker, expiry, **kwargs):
        self.calls.append((ticker, expiry))
        self.kwargs.append(kwargs)
        if ticker == "MSFT":
            raise RuntimeError("IBKR snapshot timeout")
        return {
            "calls": [{"strike": 200, "bid": 2, "ask": 2.2,
                       "bid_exchange": "CBOE", "ask_exchange": "CBOE",
                       "quote_condition_available": True,
                       "open_interest": 100, "open_interest_age_days": 0,
                       "observed_at": datetime.now(timezone.utc).isoformat(),
                       "data_quality": "good", "outside_rth": False}],
            "puts": [],
            "data_source": "ibkr_snapshot",
            "market_data_type": "live",
        }


def _service():
    service = ScannerService.__new__(ScannerService)
    service.finviz = _Finviz()
    service.latest_cross_ticker_rankings = None
    return service


def test_legacy_scanner_expiry_selection_uses_30_to_90_calendar_days():
    now = datetime(2026, 10, 29, 12, 0, tzinfo=__import__('zoneinfo').ZoneInfo('America/New_York'))

    assert _select_scanner_expiration(
        ['20261030', '20261127', '20261128', '20261218', '20270128'], now=now
    ) == ('20261128', 30)


def test_legacy_scanner_returns_unavailable_when_only_short_or_long_expiries_exist():
    now = datetime(2026, 10, 29, 12, 0, tzinfo=__import__('zoneinfo').ZoneInfo('America/New_York'))

    assert _select_scanner_expiration(['20261120', '20270226'], now=now) is None


def test_scanner_calendar_days_uses_new_york_date_with_aware_time():
    now = datetime(2026, 10, 29, 23, 30, tzinfo=timezone.utc)

    assert _scanner_calendar_days('20261128', now=now) == 30


from _g04_order_safety import ReadOnlyFakeIB


class _ScannerIB(ReadOnlyFakeIB):
    def __init__(self, ticker_data):
        super().__init__()
        self.ticker_data = ticker_data
        self.requested_market_data_types = []

    async def qualifyContractsAsync(self, contract):
        return [contract]

    def reqMarketDataType(self, market_data_type):
        self.requested_market_data_types.append(market_data_type)

    def reqMktData(self, contract, *args):
        return self.ticker_data


def _scanner_profile():
    return StrategyProfile(
        name='test',
        description='scanner test',
        criteria=StrategyCriteria(
            min_market_cap=0,
            min_volume=0,
            min_relative_volume=0,
            gap_min_pct=0.5,
            gap_max_pct=None,
            iv_rank_max=None,
            preferred_strategies=['LONG_CALL', 'LONG_PUT'],
            finviz_filters='',
        ),
    )


def _scanner_service_with_quote(market_data_type, *, last=101.0, close=100.0):
    service = ScannerService.__new__(ScannerService)
    service.running = True
    service.ib = _ScannerIB(SimpleNamespace(
        marketDataType=market_data_type,
        last=last,
        close=close,
        volume=1000.0,
    ))
    service.latest_scan_diagnostics = {}
    service.analyze_options = lambda *args, **kwargs: asyncio.sleep(0, result={'unexpected': True})
    return service


def test_scanner_rejects_delayed_or_frozen_underlying_quote():
    for market_data_type in (2, 3, 4):
        service = _scanner_service_with_quote(market_data_type)

        result = asyncio.run(service._scan_ticker_impl('AAPL', _scanner_profile()))

        assert result == []
        assert service.ib.requested_market_data_types == [1]
        assert service.latest_scan_diagnostics['AAPL']['execution_blocked'] is True


def test_scanner_does_not_turn_close_only_snapshot_into_zero_gap_call_signal():
    service = _scanner_service_with_quote(1, last=float('nan'), close=100.0)

    result = asyncio.run(service._scan_ticker_impl('AAPL', _scanner_profile()))

    assert result == []
    assert service.latest_scan_diagnostics['AAPL']['reason'] == 'live_stock_trade_price_unavailable'


def test_phase7_workflow_preserves_screening_and_ibkr_provenance():
    service = _service()
    fetcher = _Fetcher()
    expiration = (datetime.now(timezone.utc).date() + timedelta(days=45)).isoformat()
    result = service.run_cross_ticker_rank_scan(
        fetcher,
        screening_results=[{"symbol": "aapl"}, {"ticker": "AAPL"}, {"symbol": "MSFT"}],
        expirations=[expiration.replace("-", "/"), expiration.replace("-", "")],
        current_prices={"AAPL": 200.0},
    )

    assert result["screening"]["tickers"] == ["AAPL", "MSFT"]
    assert result["screening"]["rows"][0]["screening_row"]["symbol"] == "aapl"
    assert result["requested_count"] == 2
    assert result["fetch_counts"][f"AAPL:{expiration}"] == 1
    assert fetcher.kwargs[0]["current_price"] == 200.0
    assert fetcher.kwargs[0]["stock_info"] == {"current_price": 200.0}
    assert result["fetch_errors"][0]["ticker"] == "MSFT"
    assert result["ranked"][0]["snapshot_source"] == "ibkr_snapshot"
    # G-03 requires a complete contract identity and execution gate before a
    # row can be a review candidate.  This fixture intentionally omits those
    # fields, so the row remains diagnostic-only.
    assert result["ranked"][0]["ranking_eligibility"] == "diagnostic_only"
    assert result["ranked"][0]["execution_blocked"] is True
    assert result["read_only"] is True
    assert result["execution_blocked"] is True
    assert result["governance"]["order_submission"] == "disabled"


def test_phase7_requires_explicit_expirations_and_does_not_fetch():
    service = _service()
    fetcher = _Fetcher()
    result = service.run_cross_ticker_rank_scan(
        fetcher, screening_results=[{"symbol": "AAPL"}], expirations=[]
    )

    assert result["governance_warnings"] == ["explicit_expirations_required"]
    assert result["ranked"] == []
    assert fetcher.calls == []


def test_phase7_collects_raw_finviz_rows_when_screening_is_omitted():
    service = _service()
    result = service.run_cross_ticker_rank_scan(
        _Fetcher(), expirations=["2026-01-02"]
    )

    assert result["screening_collection"]["provider"] == "finviz"
    assert result["screening"]["rows"][0]["screening_row"]["rsi"] == 55


def test_scanner_reuses_the_qualified_option_chain_and_readonly_session(monkeypatch):
    import scanner_service as scanner_module

    class FakeIB:
        def __init__(self):
            self.connected = False
            self.connect_calls = []
            self.definition_calls = []

        async def connectAsync(self, host, port, **kwargs):
            self.connect_calls.append((host, port, kwargs))
            self.connected = True

        def isConnected(self):
            return self.connected

        def disconnect(self):
            self.connected = False

        async def qualifyContractsAsync(self, contract):
            return [contract]

        async def reqSecDefOptParamsAsync(self, symbol, *args):
            self.definition_calls.append(symbol)
            return [SimpleNamespace(exchange='SMART', expirations=['20270115'], strikes=[100])]

    service = _service()
    service.ib = FakeIB()
    service.ibkr_mode = 'paper'
    service.is_connected = False
    service.running = True
    service._loop_task = None
    service._analysis_lock = asyncio.Lock()
    service._connection_lock = asyncio.Lock()
    service._shared_ibkr_client = None
    service._option_chain_definitions = {}
    service.analysis_system = None

    wrappers = []

    def make_wrapper(**kwargs):
        assert kwargs['mode'] == 'paper'
        assert kwargs['ib_instance'] is service.ib
        wrapper = SimpleNamespace(set_market_data_type=lambda _: None)
        wrappers.append(wrapper)
        return wrapper

    monkeypatch.setattr(scanner_module, 'IBKRClient', make_wrapper)
    monkeypatch.setattr(scanner_module.nest_asyncio, 'apply', lambda loop: None)
    calls = []

    def make_analysis(**kwargs):
        assert kwargs['ibkr_client'] is wrappers[0]

        def analyze(**request):
            calls.append(request)
            return {'status': 'success'}

        return SimpleNamespace(run_complete_analysis=analyze, fetcher=SimpleNamespace())

    monkeypatch.setattr(scanner_module, 'OptionsAnalysisSystem', make_analysis)

    async def run():
        assert await service.connect()
        first = await service._get_option_chain_definition('xyz')
        assert await service._get_option_chain_definition('XYZ') is first
        await service.run_deep_analysis('XYZ', {'strategy': 'SHORT_PUT'})
        await service.run_deep_analysis('XYZ', {'strategy': 'LONG_CALL'})
        await service.stop()

    asyncio.run(run())
    assert len(service.ib.connect_calls) == 1
    assert service.ib.connect_calls[0][2]['readonly'] is True
    assert service.ib.definition_calls == ['XYZ']
    assert [call['option_type'] for call in calls] == ['P', 'C']
    assert service.analysis_system.fetcher.ibkr_session_stated_by_user == 'paper'
    assert service.is_connected is False


def test_market_cap_classifier_uses_the_existing_small_cap_profile():
    from config.strategy_profiles import MOMENTUM_PROFILE, SMALL_CAP_PROFILE, TITANS_PROFILE, get_profile_by_ticker

    assert get_profile_by_ticker('XYZ', 2.0) is SMALL_CAP_PROFILE
    assert get_profile_by_ticker('XYZ', 10.0) is MOMENTUM_PROFILE
    assert get_profile_by_ticker('XYZ', 200.0) is TITANS_PROFILE
