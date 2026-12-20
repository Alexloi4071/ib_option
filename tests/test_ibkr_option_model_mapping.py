from types import SimpleNamespace

import pytest

import data_layer.ibkr_client as ibkr_client_module
from data_layer.ibkr_client import IBKRClient, MARKET_DATA_TYPE_DELAYED, MARKET_DATA_TYPE_LIVE


class _FakeIB:
    def __init__(self, ticker_data):
        self._ticker_data = ticker_data
        self.errorEvent = None
        self.market_data_type_requests = []

    def isConnected(self):
        return True

    def qualifyContracts(self, contract):
        contract.localSymbol = getattr(contract, 'localSymbol', None) or 'META  260618C00640000'
        contract.conId = getattr(contract, 'conId', None) or 675911313
        contract.multiplier = getattr(contract, 'multiplier', None) or '100'
        return [contract]

    def reqMktData(self, contract, *args, **kwargs):
        return self._ticker_data

    def ticker(self, contract):
        return self._ticker_data

    def sleep(self, seconds):
        return None

    def cancelMktData(self, contract):
        return None

    def reqMarketDataType(self, data_type):
        self.market_data_type_requests.append(data_type)
        return None


def _build_client(ticker_data):
    return IBKRClient(mode='paper', ib_instance=_FakeIB(ticker_data))


@pytest.mark.parametrize(
    ('value', 'expected'),
    [(-1, None), (-100, None), (0, 0), (12, 12), (None, None), (float('nan'), None), (float('inf'), None)],
)
def test_optional_int_rejects_negative_ibkr_liquidity_ticks(value, expected):
    assert IBKRClient._optional_int(value) == expected


@pytest.mark.parametrize(
    ('value', 'expected'),
    [(-1, False), (0, True), (15, True), (None, False), (float('nan'), False)],
)
def test_tick_available_treats_negative_liquidity_as_missing(value, expected):
    assert IBKRClient._tick_available(value) is expected


def test_live_market_data_conflict_falls_back_to_delayed_and_stays_delayed():
    ticker_data = SimpleNamespace()
    client = _build_client(ticker_data)
    client.is_rth = lambda: True
    client._current_market_data_type = MARKET_DATA_TYPE_LIVE

    client._handle_ib_error(
        4,
        10197,
        "No market data during competing live session",
    )
    client.refresh_market_data_type()

    assert client.market_data_type == MARKET_DATA_TYPE_DELAYED
    assert client._live_market_data_conflict_detected is True
    assert client.ib.market_data_type_requests[-1] == MARKET_DATA_TYPE_DELAYED


def test_get_option_quote_exposes_pv_dividend():
    ticker_data = SimpleNamespace(
        bid=31.65,
        ask=32.15,
        last=None,
        volume=0,
        openInterest=None,
        bidExchange='CBOE',
        askExchange='ISE',
        lastExchange='CBOE',
        modelGreeks=SimpleNamespace(
            impliedVol=0.3851941740663478,
            delta=0.4494917383652419,
            gamma=0.003822889471179788,
            theta=-0.31607724239497514,
            vega=1.059273000377189,
            undPrice=612.3900146484375,
            optPrice=31.95735000051305,
            pvDividend=0.5208445310253463,
        ),
    )

    result = _build_client(ticker_data).get_option_quote('META', 640, '2026/6/18', 'C')

    assert result is not None
    assert result['pvDividend'] == pytest.approx(0.5208445310253463)
    assert result['impliedVolatility'] == pytest.approx(38.51941740663478)
    assert result['bid_exchange'] == 'CBOE'
    assert result['ask_exchange'] == 'ISE'
    assert result['last_exchange'] == 'CBOE'
    assert result['exchange'] == 'CBOE'
    assert result['data_quality'] == 'complete'


def test_get_option_quote_uses_side_specific_open_interest_and_keeps_zero_volume():
    ticker_data = SimpleNamespace(
        bid=1.2,
        ask=1.4,
        last=None,
        volume=0,
        callOpenInterest=321,
        putOpenInterest=None,
        openInterest=None,
        modelGreeks=None,
    )

    result = _build_client(ticker_data).get_option_quote('VZ', 40, '2026/6/18', 'C')

    assert result is not None
    assert result['volume'] == 0
    assert result['openInterest'] == 321
    assert result['open_interest'] == 321


def test_get_option_quote_marks_negative_volume_and_oi_as_missing():
    ticker_data = SimpleNamespace(
        bid=1.2,
        ask=1.4,
        last=None,
        volume=-1,
        callOpenInterest=-1,
        putOpenInterest=None,
        openInterest=-1,
        modelGreeks=None,
    )

    result = _build_client(ticker_data).get_option_quote('VZ', 40, '2026/6/18', 'C')

    assert result is not None
    assert result.get('volume') is None
    assert result.get('openInterest') is None
    assert result.get('open_interest') is None
    assert result['liquidity_missing_fields'] == ['volume', 'openInterest']
    assert result['open_interest_source'] is None


@pytest.mark.parametrize(
    ('raw_value', 'expected_value'),
    [(-1, None), (None, None), (0, 0)],
)
def test_get_option_data_normalizes_negative_volume_and_oi(
    raw_value,
    expected_value,
):
    ticker_data = SimpleNamespace(
        bid=1.2,
        ask=1.4,
        last=1.3,
        impliedVolatility=0.25,
        volume=raw_value,
        callOpenInterest=raw_value,
        putOpenInterest=None,
        openInterest=None,
        modelGreeks=None,
    )
    client = _build_client(ticker_data)
    contract = SimpleNamespace(
        right='C',
        strike=40,
        lastTradeDateOrContractMonth='20260618',
    )

    result = client._get_option_data(contract)

    assert result['volume'] == expected_value
    assert result['openInterest'] == expected_value
    assert result['liquidity_missing_fields'] == (
        ['volume', 'openInterest'] if expected_value is None else []
    )


def test_open_interest_tick_skips_negative_side_value_and_uses_valid_generic_value():
    client = _build_client(SimpleNamespace(callOpenInterest=-1, openInterest=321))

    value, source = client._get_option_open_interest_with_source(
        client.ib._ticker_data,
        'C',
    )

    assert value == 321
    assert source == 'ibkr_ticker_openInterest'


def test_get_bid_ask_spread_uses_usd_option_contract_and_cancels_request():
    ticker_data = SimpleNamespace(bid=1.2, ask=1.5)
    client = _build_client(ticker_data)
    cancelled = []
    client.ib.cancelMktData = cancelled.append

    spread = client.get_bid_ask_spread('VZ', 40, '2026/6/18', 'C')

    assert spread == pytest.approx(0.3)
    assert len(cancelled) == 1
    assert cancelled[0].currency == 'USD'


def test_get_option_greeks_exposes_pv_dividend():
    ticker_data = SimpleNamespace(
        bid=31.65,
        ask=32.15,
        last=31.9,
        markPrice=31.95,
        volume=0,
    )
    client = _build_client(ticker_data)
    client._wait_for_greeks_convergence = lambda option, timeout: {
        'greeks': {
            'delta': 0.4494917383652419,
            'gamma': 0.003822889471179788,
            'theta': -0.31607724239497514,
            'vega': 1.059273000377189,
            'rho': None,
            'impliedVol': 0.3851941740663478,
            'undPrice': 612.3900146484375,
            'optPrice': 31.95735000051305,
            'pvDividend': 0.5208445310253463,
        },
        'converged': True,
        'convergence_time': 1.2,
    }

    result = client.get_option_greeks('META', 640, '2026/6/18', 'C')

    assert result is not None
    assert result['pvDividend'] == pytest.approx(0.5208445310253463)
    assert result['impliedVol'] == pytest.approx(38.51941740663478)
    assert result['volume'] == 0


def test_get_option_greeks_uses_side_specific_open_interest():
    ticker_data = SimpleNamespace(
        bid=1.2,
        ask=1.4,
        last=1.3,
        markPrice=1.3,
        volume=0,
        callOpenInterest=222,
        putOpenInterest=None,
        openInterest=None,
    )
    client = _build_client(ticker_data)
    client._wait_for_greeks_convergence = lambda option, timeout: {
        'greeks': {
            'delta': 0.25,
            'gamma': 0.01,
            'theta': -0.02,
            'vega': 0.05,
            'rho': None,
            'impliedVol': 0.22,
            'undPrice': 39.0,
            'optPrice': 1.3,
            'pvDividend': None,
        },
        'converged': True,
        'convergence_time': 1.0,
    }

    result = client.get_option_greeks('VZ', 40, '2026/6/18', 'C')

    assert result is not None
    assert result['volume'] == 0
    assert result['openInterest'] == 222
    assert result['open_interest'] == 222


def test_missing_broker_greeks_preserve_quote_without_unverified_model(monkeypatch):
    from calculation_layer.module17_implied_volatility import ImpliedVolatilityCalculator

    client = _build_client(SimpleNamespace(bid=2.0, ask=2.2, last=2.1, volume=0))
    client._wait_for_greeks_convergence = lambda *_args: {'greeks': None, 'converged': False}
    solver_calls = []
    monkeypatch.setattr(ImpliedVolatilityCalculator, 'calculate_implied_volatility',
                        lambda *args, **kwargs: solver_calls.append(kwargs))

    result = client.get_option_greeks('TEST', 100, '2027-01-15', known_stock_price=100)

    assert solver_calls == []
    assert result['bid'] == 2.0 and result['ask'] == 2.2
    assert result['greeks_source'] == 'unavailable'
    assert not result['greeks_converged']
    assert 'impliedVol' not in result


def test_option_snapshot_includes_ibkr_market_data_quality_metadata():
    ticker_data = SimpleNamespace(
        bid=31.65,
        ask=32.15,
        last=31.9,
        markPrice=31.95,
        volume=42,
        callOpenInterest=120,
        putOpenInterest=None,
        openInterest=None,
        modelGreeks=SimpleNamespace(
            impliedVol=0.3851941740663478,
            delta=0.4494917383652419,
            gamma=0.003822889471179788,
            theta=-0.31607724239497514,
            vega=1.059273000377189,
            rho=None,
            pvDividend=0.5208445310253463,
            undPrice=612.39,
        ),
    )
    client = _build_client(ticker_data)
    client._current_market_data_type = MARKET_DATA_TYPE_DELAYED
    client.is_rth = lambda: False
    contract = SimpleNamespace(strike=640, right='C', exchange='SMART', primaryExchange='CBOE', multiplier='100')

    client.ib.ticker = lambda requested_contract: ticker_data

    result = client._convert_ticker_to_option_snapshot(contract, 'META', '20260618')

    assert result['market_data_type'] == MARKET_DATA_TYPE_DELAYED
    assert result['outside_rth'] is True
    assert 'IBKR market data is delayed' in result['warnings']
    assert result['volume'] == 42
    assert result['open_interest'] == 120
    assert result['openInterest'] == 120
    assert result['lastPrice'] == pytest.approx(31.9)
    assert result['markPrice'] == pytest.approx(31.95)
    assert result['impliedVolatility'] == pytest.approx(38.51941740663478)
    assert result['implied_volatility'] == pytest.approx(38.51941740663478)
    assert result['implied_volatility_percent'] == pytest.approx(38.51941740663478)
    assert result['implied_volatility_decimal'] == pytest.approx(0.3851941740663478)
    assert result['pvDividend'] == pytest.approx(0.5208445310253463)
    assert result['pv_dividend'] == pytest.approx(0.5208445310253463)
    assert result['raw_greeks_missing_fields'] == []
    assert result['greeks_source_effective'] == 'ibkr_snapshot'
    assert result['currency'] == 'USD'
    assert result['multiplier'] == 100
    assert result['contract_identity']['strike'] == 640.0
    assert result['underlying_price'] == pytest.approx(612.39)
    assert result['underlying_price_source'] == 'ibkr_option_model_greeks'
    assert result['underlying_price_captured_at']
    assert result['theta_day_count_basis'] == 'unverified'
    assert result['theta_day_count_basis_verified'] is False
    assert result['theta'] == pytest.approx(-0.31607724239497514)
    assert result['underlying_price_timestamp_status'] == 'local_capture_time_only'
    assert result['contract_exchange'] == 'SMART'
    assert result['contract_primary_exchange'] == 'CBOE'


def test_snapshot_exchange_resolution_preserves_wire_codes_and_decodes_once_in_rth():
    ticker = SimpleNamespace(
        bidExchange='N', askExchange='NAC', lastExchange='Q',
        bboExchange='NASDAQ_CBOE_ARCA',
    )
    client = _build_client(ticker)
    client.is_rth = lambda: True
    calls = []

    class _Component:
        def __init__(self, letter, exchange):
            self.exchangeLetter, self.exchange = letter, exchange

    async def resolve(mapping_id):
        calls.append(mapping_id)
        return [_Component('N', 'NYSE'), _Component('A', 'NYSE Arca'),
                _Component('C', 'NYSE Chicago'), _Component('Q', 'NASDAQ')]

    client.ib.reqSmartComponentsAsync = resolve
    maps = client._smart_component_maps_for_tickers([ticker, ticker])
    fields = client._exchange_provenance_fields(ticker, maps, outside_rth=False)

    assert calls == ['NASDAQ_CBOE_ARCA']
    assert fields['bbo_exchange_map_id'] == 'NASDAQ_CBOE_ARCA'
    assert fields['bid_exchange'] == 'N'
    assert fields['bid_exchange_raw'] == 'N'
    assert fields['bid_exchange_decoded'] == ['NYSE']
    assert fields['bid_exchange_venues'] == ['NYSE']
    assert fields['exchange_provenance_semantics'] == 'quote_posting_venue_set'
    assert fields['exchange_provenance_is_single_execution_venue'] is False
    assert fields['ask_exchange_decoded'] == ['NYSE', 'NYSE Arca', 'NYSE Chicago']
    assert fields['ask_exchange_resolution_status'] == 'decoded'
    assert fields['exchange_resolution_status'] == 'resolved'


def test_snapshot_exchange_resolution_is_partial_when_one_quote_side_is_missing():
    ticker = SimpleNamespace(
        bidExchange='N', askExchange=None, lastExchange=None,
        bboExchange='NASDAQ_CBOE_ARCA',
    )
    client = _build_client(ticker)
    client.is_rth = lambda: True

    class _Component:
        def __init__(self, letter, exchange):
            self.exchangeLetter, self.exchange = letter, exchange

    async def resolve(mapping_id):
        return [_Component('N', 'NYSE')]

    client.ib.reqSmartComponentsAsync = resolve
    maps = client._smart_component_maps_for_tickers([ticker])
    fields = client._exchange_provenance_fields(ticker, maps, outside_rth=False)

    assert fields['bid_exchange_venues'] == ['NYSE']
    assert fields['ask_exchange_venues'] is None
    assert fields['exchange_resolution_status'] == 'partial'


def test_snapshot_exchange_resolution_never_requests_mapping_outside_rth():
    ticker = SimpleNamespace(
        bidExchange='N', askExchange='Q', lastExchange=None, bboExchange='map-1'
    )
    client = _build_client(ticker)
    client.is_rth = lambda: False
    client.ib.reqSmartComponentsAsync = lambda mapping_id: pytest.fail('mapping lookup outside RTH')

    maps = client._smart_component_maps_for_tickers([ticker])
    fields = client._exchange_provenance_fields(ticker, maps, outside_rth=True)

    assert maps == {}
    assert fields['bid_exchange'] == 'N'
    assert fields['bid_exchange_raw'] == 'N'
    assert fields['bid_exchange_decoded'] is None
    assert fields['bid_exchange_resolution_status'] == 'unresolved_mapping_outside_rth'


def test_snapshot_empty_component_map_retries_after_cooldown():
    ticker = SimpleNamespace(
        bidExchange='N', askExchange=None, lastExchange=None, bboExchange='map-2'
    )
    client = _build_client(ticker)
    client.is_rth = lambda: True
    calls = []
    async def resolve(mapping_id):
        calls.append(mapping_id)
        return []
    client.ib.reqSmartComponentsAsync = resolve
    client.SMART_COMPONENT_MAPPING_RETRY_SECONDS = 10
    client._smart_component_maps_for_tickers([ticker])
    client._smart_component_maps['map-2']['retry_after'] = 0

    client._smart_component_maps_for_tickers([ticker])

    assert calls == ['map-2', 'map-2']


def test_option_snapshot_wait_stats_exposes_oi_and_quote_provenance_coverage():
    ticker_data = SimpleNamespace(
        bid=1.0, ask=1.2, last=1.1, markPrice=1.1, volume=10,
        callOpenInterest=100, putOpenInterest=None, openInterest=None,
        bidExchange='CBOE', askExchange='CBOE', lastExchange='CBOE',
        quoteCondition=None,
        modelGreeks=SimpleNamespace(impliedVol=.25, delta=.4, gamma=.01, theta=-.02, vega=.05),
    )
    client = _build_client(ticker_data)
    stats = client._option_snapshot_wait_stats([SimpleNamespace(right='C')])
    assert stats['open_interest_source_count'] == 1
    assert stats['open_interest_as_of_count'] == 0
    assert stats['open_interest_as_of_unavailable_count'] == 1
    assert stats['quote_condition_available_count'] == 0
    assert stats['quote_condition_unavailable_count'] == 1
    assert stats['exchange_provenance_count'] == 1


def test_option_snapshot_batches_never_exceed_configured_market_data_lines():
    contracts = [SimpleNamespace(index=index) for index in range(181)]

    batches = list(
        IBKRClient._iter_option_snapshot_batches(
            contracts,
            IBKRClient.OPTION_SNAPSHOT_BATCH_SIZE,
        )
    )

    # H-10 lowered default OPTION_SNAPSHOT_BATCH_SIZE from 80 to 45 (reserving underlying headroom).
    assert [len(batch) for batch in batches] == [45, 45, 45, 45, 1]
    assert [item.index for batch in batches for item in batch] == list(range(181))


def test_option_snapshot_treats_ibkr_model_iv_above_one_as_decimal_not_percent():
    ticker_data = SimpleNamespace(
        bid=250.1,
        ask=254.15,
        last=252.05,
        markPrice=252.36,
        volume=1,
        callOpenInterest=5086,
        putOpenInterest=None,
        openInterest=None,
        modelGreeks=SimpleNamespace(
            impliedVol=1.0873204469680786,
            delta=0.8351673483848572,
            gamma=0.0007979016518220305,
            theta=-1.1493332386016846,
            vega=0.7720727324485779,
            rho=None,
            pvDividend=0.14958693087100983,
        ),
    )
    client = _build_client(ticker_data)
    client.is_rth = lambda: True
    contract = SimpleNamespace(strike=700, right='C')
    client.ib.ticker = lambda requested_contract: ticker_data

    result = client._convert_ticker_to_option_snapshot(contract, 'MU', '20260717')

    assert result['impliedVolatility'] == pytest.approx(108.73204469680786)
    assert result['implied_volatility_percent'] == pytest.approx(108.73204469680786)
    assert result['implied_volatility_decimal'] == pytest.approx(1.0873204469680786)
    assert result['greeks_source'] == 'ibkr_snapshot'


def test_option_snapshot_preserves_missing_volume_and_oi_ticks_as_none():
    ticker_data = SimpleNamespace(
        bid=31.65,
        ask=32.15,
        last=31.9,
        markPrice=31.95,
        volume=None,
        callOpenInterest=None,
        putOpenInterest=None,
        openInterest=None,
        modelGreeks=SimpleNamespace(
            impliedVol=0.3851941740663478,
            delta=0.4494917383652419,
            gamma=0.003822889471179788,
            theta=-0.31607724239497514,
            vega=1.059273000377189,
            rho=None,
            pvDividend=0.5208445310253463,
        ),
    )
    client = _build_client(ticker_data)
    client.is_rth = lambda: True
    contract = SimpleNamespace(strike=640, right='C')

    client.ib.ticker = lambda requested_contract: ticker_data

    result = client._convert_ticker_to_option_snapshot(contract, 'META', '20260618')

    assert result['volume'] is None
    assert result['open_interest'] is None
    assert result['openInterest'] is None
    assert 'IBKR option volume tick was not dispatched' in result['warnings']
    assert 'IBKR option open-interest tick was not dispatched' in result['warnings']
    assert result['volume_missing'] is True
    assert result['open_interest_missing'] is True
    assert result['liquidity_missing_fields'] == ['volume', 'openInterest']


def test_option_snapshot_treats_negative_volume_and_oi_as_missing():
    ticker_data = SimpleNamespace(
        bid=1.2,
        ask=1.4,
        last=1.3,
        markPrice=1.3,
        volume=-1,
        callOpenInterest=-1,
        putOpenInterest=None,
        openInterest=-1,
        modelGreeks=SimpleNamespace(
            impliedVol=0.22,
            delta=0.4,
            gamma=0.01,
            theta=-0.02,
            vega=0.05,
            rho=None,
            pvDividend=None,
        ),
    )
    client = _build_client(ticker_data)
    client.is_rth = lambda: True
    contract = SimpleNamespace(strike=40, right='C')
    client.ib.ticker = lambda requested_contract: ticker_data

    result = client._convert_ticker_to_option_snapshot(contract, 'VZ', '20260618')

    assert result['volume'] is None
    assert result['open_interest'] is None
    assert result['openInterest'] is None
    assert result['open_interest_source'] is None
    assert result['liquidity_missing_fields'] == ['volume', 'openInterest']
    assert result['volume_missing'] is True
    assert result['open_interest_missing'] is True


def test_option_snapshot_preserves_invalid_quote_field_provenance():
    ticker_data = SimpleNamespace(
        bid=float('nan'), ask=1.2, last=-1.0, markPrice=1.1,
        volume=1, callOpenInterest=10, putOpenInterest=None, openInterest=None,
        modelGreeks=SimpleNamespace(impliedVol=.25, delta=.4, gamma=.01, theta=-.02, vega=.05),
    )
    client = _build_client(ticker_data)
    contract = SimpleNamespace(strike=100, right='C')
    client.ib.ticker = lambda requested_contract: ticker_data

    result = client._convert_ticker_to_option_snapshot(contract, 'AAPL', '20260618')

    assert result['bid'] is None
    assert result['lastPrice'] is None
    assert result['invalid_quote_fields'] == ['bid', 'lastPrice']


def test_option_snapshot_preserves_missing_quote_ticks_as_none_not_zero():
    ticker_data = SimpleNamespace(
        bid=None,
        ask=None,
        last=None,
        markPrice=None,
        volume=0,
        callOpenInterest=0,
        putOpenInterest=None,
        openInterest=None,
        modelGreeks=SimpleNamespace(
            impliedVol=0.22,
            delta=0.0,
            gamma=0.0,
            theta=0.0,
            vega=0.0,
            rho=None,
            pvDividend=None,
        ),
    )
    client = _build_client(ticker_data)
    client.is_rth = lambda: True
    contract = SimpleNamespace(strike=40, right='C')
    client.ib.ticker = lambda requested_contract: ticker_data

    result = client._convert_ticker_to_option_snapshot(contract, 'VZ', '20260618')

    assert result['bid'] is None
    assert result['ask'] is None
    assert result['lastPrice'] is None
    assert result['markPrice'] is None
    assert result['volume'] == 0
    assert result['openInterest'] == 0
    assert result['quote_missing_fields'] == ['bid', 'ask', 'lastPrice', 'markPrice']
    assert result['liquidity_missing_fields'] == []


def test_option_snapshot_preserves_missing_greeks_as_none_not_zero():
    ticker_data = SimpleNamespace(
        bid=1.2,
        ask=1.4,
        last=None,
        markPrice=1.3,
        volume=0,
        callOpenInterest=0,
        putOpenInterest=None,
        openInterest=None,
        modelGreeks=SimpleNamespace(
            impliedVol=0.22,
            delta=None,
            gamma=None,
            theta=None,
            vega=None,
            rho=None,
            pvDividend=None,
        ),
    )
    client = _build_client(ticker_data)
    client.is_rth = lambda: True
    contract = SimpleNamespace(strike=100, right='C')
    client.ib.ticker = lambda requested_contract: ticker_data

    result = client._convert_ticker_to_option_snapshot(contract, 'VZ', '20260618')

    assert result['delta'] is None
    assert result['gamma'] is None
    assert result['theta'] is None
    assert result['vega'] is None
    assert result['raw_greeks_missing_fields'] == ['delta', 'gamma', 'theta', 'vega']
    assert result['greeks_source'] is None
    assert result['greeks_source_raw'] == 'ibkr_snapshot'
    assert result['greeks_source_effective'] is None
    assert result['greeks_were_calculated'] is False
    assert result['open_interest'] == 0
    assert result['openInterest'] == 0


class _SnapshotIB(_FakeIB):
    def __init__(self, ticker_data, contracts):
        super().__init__(ticker_data)
        self.contracts = contracts
        self.requested = []
        self.cancelled = []

    def qualifyContracts(self, contract):
        contract.conId = getattr(contract, 'conId', None) or len(self.requested) + 1
        return [contract]

    def reqMktData(self, contract, *args, **kwargs):
        self.requested.append(contract)
        return self._ticker_data

    def ticker(self, contract):
        return self._ticker_data

    def cancelMktData(self, contract):
        self.cancelled.append(contract)


def test_non_batched_option_chain_cancels_all_requests_when_snapshot_conversion_raises(monkeypatch):
    ticker_data = SimpleNamespace(
        bid=1.2,
        ask=1.4,
        last=1.3,
        markPrice=1.3,
        volume=-1,
        callOpenInterest=-1,
        putOpenInterest=None,
        openInterest=-1,
        modelGreeks=None,
    )
    contracts = [
        {'strike': 40.0, 'conId': 1},
        {'strike': 41.0, 'conId': 2},
    ]
    client = _build_client(ticker_data)
    fake_ib = _SnapshotIB(ticker_data, contracts)
    client.ib = fake_ib
    client.is_rth = lambda: True
    client.get_option_chain = lambda *_args, **_kwargs: {
        'calls': contracts,
        'puts': [],
    }
    client._option_snapshot_wait_stats = lambda _contracts: {
        'total_contracts': 2,
        'quote_liquidity_pending': 2,
        'quote_data_count': 0,
        'liquidity_tick_count': 0,
        'model_greeks_count': 0,
        'model_iv_count': 0,
        'two_sided_quote_count': 0,
        'wide_spread_count': 0,
        'mark_only_count': 0,
        'mark_without_two_sided_quote_count': 0,
        'open_interest_source_count': 0,
        'open_interest_as_of_count': 0,
        'open_interest_as_of_unavailable_count': 0,
        'quote_condition_available_count': 0,
        'quote_condition_unavailable_count': 2,
        'exchange_provenance_count': 0,
    }
    client._smart_component_maps_for_tickers = lambda _tickers: {}
    client._convert_ticker_to_option_snapshot = lambda *_args, **_kwargs: (
        (_ for _ in ()).throw(RuntimeError('conversion failure'))
    )

    fake_clock = {'now': 0.0}
    monkeypatch.setattr(
        ibkr_client_module.time,
        'time',
        lambda: fake_clock['now'],
    )
    fake_ib.sleep = lambda seconds: fake_clock.__setitem__(
        'now', fake_clock['now'] + seconds
    )
    result = client.get_option_chain_snapshot('VZ', '2026-06-18', center_strike=40)

    assert result is None
    assert len(fake_ib.requested) == 2
    assert {item.conId for item in fake_ib.cancelled} == {
        item.conId for item in fake_ib.requested
    }


def test_discrete_dividend_request_is_cancelled_when_adapter_returns_no_ticker():
    client = _build_client(None)
    cancelled = []
    client.ib.cancelMktData = cancelled.append

    assert client.get_discrete_dividends('VZ') == []
    assert len(cancelled) == 1
