from datetime import date
from types import SimpleNamespace

import pytest

from controllers.analysis_controller import AnalysisController
from data_layer.ibkr_client import IBKRClient


class _FakeIB:
    def __init__(self, ticker_data):
        self._ticker_data = ticker_data
        self.errorEvent = None

    def isConnected(self):
        return True

    def qualifyContracts(self, contract):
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


def test_get_stock_full_data_maps_object_dividends_and_price_aliases():
    ticker_data = SimpleNamespace(
        last=615.47,
        close=612.42,
        bid=615.01,
        ask=616.00,
        volume=1668,
        markPrice=615.77001953,
        histVolatility=0.40361412485526327,
        impliedVolatility=0.4525166538485023,
        tradeCount=579,
        tradeRate=2,
        volumeRate=275,
        avOptionVolume=752588,
        shortableShares=6875717,
        bidExchange='Q',
        askExchange='Q',
        lastExchange='D',
        rtTradeVolume=1451,
        vwap=615.77724452,
        dividends=SimpleNamespace(
            past12Months=2.1,
            next12Months=2.1,
            nextDate=date(2026, 6, 15),
            nextAmount=0.525,
        ),
    )

    result = _build_client(ticker_data).get_stock_full_data('META')

    assert result is not None
    assert result['last_price'] == pytest.approx(615.47)
    assert result['price'] == pytest.approx(615.47)
    assert result['previous_close'] == pytest.approx(612.42)
    assert result['bid'] == pytest.approx(615.01)
    assert result['ask'] == pytest.approx(616.00)
    assert result['volume'] == 1668
    assert result['historical_volatility_30d'] == pytest.approx(40.36141248552633)
    assert result['historical_volatility'] == pytest.approx(40.36141248552633)
    assert result['implied_volatility_30d'] == pytest.approx(45.25166538485023)
    assert result['implied_volatility'] == pytest.approx(45.25166538485023)
    assert result['trade_count'] == 579
    assert result['trade_rate'] == pytest.approx(2.0)
    assert result['volume_rate'] == pytest.approx(275.0)
    assert result['average_option_volume'] == 752588
    assert result['shortable_shares'] == 6875717
    assert result['bid_exchange'] == 'Q'
    assert result['ask_exchange'] == 'Q'
    assert result['last_exchange'] == 'D'
    assert result['real_time_trade_volume'] == 1451
    assert result['vwap'] == pytest.approx(615.77724452)
    assert result['annual_dividend'] == pytest.approx(2.1)
    assert result['next_annual_dividend'] == pytest.approx(2.1)
    assert result['next_dividend_amount'] == pytest.approx(0.525)
    assert result['next_dividend_date'] == '2026-06-15'
    assert result['dividend_yield'] == pytest.approx(2.1 / 615.47)


def test_get_stock_full_data_supports_legacy_dividend_strings_and_price_fallbacks():
    ticker_data = SimpleNamespace(
        last=float('nan'),
        close=612.42,
        bid=float('nan'),
        ask=float('nan'),
        volume=0,
        markPrice=615.77001953,
        histVolatility=None,
        impliedVolatility=None,
        dividends='2.1000,2.1000,20260615,0.5250',
    )

    result = _build_client(ticker_data).get_stock_full_data('META')

    assert result is not None
    assert 'last_price' not in result
    assert result['price'] == pytest.approx(615.77001953)
    assert result['annual_dividend'] == pytest.approx(2.1)
    assert result['next_dividend_amount'] == pytest.approx(0.525)
    assert result['next_dividend_date'] == '2026-06-15'
    assert result['dividend_yield'] == pytest.approx(2.1 / 615.77001953)


class _CaptureController(AnalysisController):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.captured_calc_data = None

    def _run_lightweight_modules_parallel(self, ticker, price, expiry, strike, option_type, calc_data):
        self.captured_calc_data = dict(calc_data)
        return {}

    def _run_heavy_modules(self, ticker, price, expiry, strike, option_type, calc_data):
        return {}


def test_analysis_controller_preserves_ibkr_hv_in_calc_data():
    fake_ibkr = SimpleNamespace(
        is_connected=lambda: True,
        get_stock_full_data=lambda ticker: {
            'historical_volatility_30d': 12.3,
            'dividend_yield': 0.01,
            'mark_price': 99.5,
        },
    )

    controller = _CaptureController(ibkr_client=fake_ibkr)
    controller.run_full_analysis(
        ticker='META',
        expiry='2026-06-18',
        current_price=615.0,
        strike=None,
        calculation_data={},
    )

    assert controller.captured_calc_data is not None
    assert controller.captured_calc_data['hv_from_ibkr'] == 12.3
    assert controller.captured_calc_data['dividend_yield'] == 0.01
    assert controller.captured_calc_data['mark_price'] == 99.5
