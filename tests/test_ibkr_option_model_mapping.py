from types import SimpleNamespace

import pytest

from data_layer.ibkr_client import IBKRClient, MARKET_DATA_TYPE_DELAYED


class _FakeIB:
    def __init__(self, ticker_data):
        self._ticker_data = ticker_data
        self.errorEvent = None

    def isConnected(self):
        return True

    def qualifyContracts(self, contract):
        contract.localSymbol = getattr(contract, 'localSymbol', None) or 'META  260618C00640000'
        contract.conId = getattr(contract, 'conId', None) or 675911313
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
        return None


def _build_client(ticker_data):
    return IBKRClient(mode='paper', ib_instance=_FakeIB(ticker_data))


def test_get_option_quote_exposes_pv_dividend():
    ticker_data = SimpleNamespace(
        bid=31.65,
        ask=32.15,
        last=None,
        volume=0,
        openInterest=None,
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
        ),
    )
    client = _build_client(ticker_data)
    client._current_market_data_type = MARKET_DATA_TYPE_DELAYED
    client.is_rth = lambda: False
    contract = SimpleNamespace(strike=640, right='C')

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
    assert result['pvDividend'] == pytest.approx(0.5208445310253463)
    assert result['pv_dividend'] == pytest.approx(0.5208445310253463)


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
    assert result['open_interest'] == 0
    assert result['openInterest'] == 0
