import ast
import inspect
from pathlib import Path
from collections import Counter

from data_layer.data_fetcher import DataFetcher
import time


def test_data_fetcher_has_no_shadowed_duplicate_methods():
    source_path = Path(inspect.getsourcefile(DataFetcher))
    module = ast.parse(source_path.read_text(encoding='utf-8'))
    data_fetcher = next(
        node for node in module.body
        if isinstance(node, ast.ClassDef) and node.name == 'DataFetcher'
    )
    method_names = [
        node.name for node in data_fetcher.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]
    duplicates = {name: count for name, count in Counter(method_names).items() if count > 1}
    assert duplicates == {}


def test_runtime_fetch_ledger_distinguishes_fetch_and_cache_hit():
    fetcher = DataFetcher.__new__(DataFetcher)
    fetcher.reset_runtime_caches()
    fetcher.fallback_used = {}
    fetcher.fallback_failures = {}

    payload = {'data_source': 'IBKR', 'value': 123}
    fetcher._cache_and_return_runtime_payload(
        '_runtime_stock_info_cache', ('AAPL', False, 30, 10000), payload
    )
    fetcher._get_runtime_cache_entry(
        '_runtime_stock_info_cache', ('AAPL', False, 30, 10000)
    )

    ledger = fetcher.get_runtime_fetch_ledger()
    entry = ledger["_runtime_stock_info_cache:('AAPL', False, 30, 10000)"]
    assert entry['fetch_count'] == 1
    assert entry['cache_hit_count'] == 1


def test_runtime_fetch_ledger_is_reset_between_analysis_runs():
    fetcher = DataFetcher.__new__(DataFetcher)
    fetcher.reset_runtime_caches()
    fetcher._record_runtime_fetch('stock_info:AAPL', event='fetch', source='IBKR')
    assert fetcher.get_runtime_fetch_ledger()['stock_info:AAPL']['fetch_count'] == 1

    fetcher.reset_runtime_caches()
    assert fetcher.get_runtime_fetch_ledger() == {}


def test_shared_market_inputs_fetch_once_per_logical_key(monkeypatch):
    fetcher = DataFetcher.__new__(DataFetcher)
    fetcher.reset_runtime_caches()
    calls = {'history': 0, 'expirations': 0, 'rate': 0, 'daily': 0, 'intraday': 0}

    monkeypatch.setattr(fetcher, '_get_historical_data_uncached',
                        lambda *args: calls.__setitem__('history', calls['history'] + 1) or {'rows': 3})
    monkeypatch.setattr(fetcher, '_get_option_expirations_uncached',
                        lambda *args: calls.__setitem__('expirations', calls['expirations'] + 1) or ['2026-10-16'])
    monkeypatch.setattr(fetcher, '_get_risk_free_rate_uncached',
                        lambda *args: calls.__setitem__('rate', calls['rate'] + 1) or 4.25)
    monkeypatch.setattr(fetcher, '_get_daily_candles_uncached',
                        lambda *args: calls.__setitem__('daily', calls['daily'] + 1) or {'rows': 200})
    monkeypatch.setattr(fetcher, '_get_intraday_candles_uncached',
                        lambda *args: calls.__setitem__('intraday', calls['intraday'] + 1) or {'rows': 20})

    fetcher.get_historical_data('AAPL', period='1y', interval='1d')
    fetcher.get_historical_data('AAPL', period='1y', interval='1d')
    fetcher.get_option_expirations('AAPL')
    fetcher.get_option_expirations('AAPL')
    fetcher.get_risk_free_rate()
    fetcher.get_risk_free_rate()
    fetcher.get_daily_candles('AAPL', days=200)
    fetcher.get_daily_candles('AAPL', days=200)
    fetcher.get_intraday_candles('AAPL', resolution='15', days=5)
    fetcher.get_intraday_candles('AAPL', resolution='15', days=5)

    assert calls == {'history': 1, 'expirations': 1, 'rate': 1, 'daily': 1, 'intraday': 1}


def test_ibkr_intraday_bars_fetch_once_per_logical_key(monkeypatch):
    fetcher = DataFetcher.__new__(DataFetcher)
    fetcher.reset_runtime_caches()
    calls = {'bars': 0}

    class FakeClient:
        def is_connected(self):
            return True

        def get_intraday_bars(self, *args, **kwargs):
            calls['bars'] += 1
            return {'bars': [{'close': 100.0}]}

    fetcher.ibkr_client = FakeClient()
    first = fetcher.get_intraday_bars_cached('AAPL', bar_size='1 min', duration='1 D')
    second = fetcher.get_intraday_bars_cached('AAPL', bar_size='1 min', duration='1 D')

    assert calls['bars'] == 1
    assert first == second
    ledger = fetcher.get_runtime_fetch_ledger()
    entry = ledger[' _runtime_candles_cache:ibkr_bars:AAPL:1 min:1 D'.strip()]
    assert entry['fetch_count'] == 1
    assert entry['cache_hit_count'] == 1


def test_earnings_calendar_success_and_missing_results_are_cached_once_per_ticker():
    fetcher = DataFetcher.__new__(DataFetcher)
    fetcher.reset_runtime_caches()
    calls = []
    fetcher._get_earnings_calendar_uncached = lambda ticker: calls.append(ticker) or None
    assert DataFetcher.get_earnings_calendar(fetcher, 'nvda') is None
    assert DataFetcher.get_earnings_calendar(fetcher, 'NVDA') is None
    assert calls == ['NVDA']
    entry = fetcher.get_runtime_fetch_ledger()['_runtime_earnings_calendar_cache:NVDA']
    assert entry['fetch_count'] == 1 and entry['cache_hit_count'] == 1


def test_daily_candle_response_time_is_stamped_and_cached_with_the_same_observation():
    import pandas as pd

    fetcher = DataFetcher.__new__(DataFetcher)
    fetcher.reset_runtime_caches()
    calls = []
    daily = pd.DataFrame({"Open": [100], "High": [101], "Low": [99], "Close": [100]},
                         index=pd.to_datetime(["2026-11-17"]))
    fetcher._get_daily_candles_uncached = lambda ticker, days: calls.append((ticker, days)) or daily
    first = fetcher.get_daily_candles("AAPL", days=200)
    second = fetcher.get_daily_candles("AAPL", days=200)
    assert first.attrs["observed_at"] == second.attrs["observed_at"]
    assert calls == [("AAPL", 200)]
    entry = fetcher.get_runtime_fetch_ledger()["_runtime_candles_cache:candles:daily:AAPL:200"]
    assert entry["fetch_count"] == 1 and entry["cache_hit_count"] == 1


def test_dividend_and_historical_iv_inputs_fetch_once(monkeypatch):
    import pandas as pd

    fetcher = DataFetcher.__new__(DataFetcher)
    fetcher.reset_runtime_caches()
    fetcher.fallback_used = {}
    fetcher.fallback_failures = {}
    calls = {'yield': 0, 'discrete': 0, 'iv': 0}

    monkeypatch.setattr(fetcher, '_get_dividend_yield_uncached', lambda *args: None, raising=False)
    monkeypatch.setattr(fetcher, 'get_stock_info', lambda *args, **kwargs: {'current_price': 100.0})
    monkeypatch.setattr(fetcher, 'get_dividends', lambda *args, **kwargs: {'annual_dividend': 0.0})

    class FakeClient:
        def is_connected(self):
            return True

        def get_discrete_dividends(self, ticker):
            calls['discrete'] += 1
            return [(0.1, 0.5)]

    fetcher.ibkr_client = FakeClient()
    fetcher.get_dividend_yield = lambda ticker: calls.__setitem__('yield', calls['yield'] + 1) or 0.02
    # Exercise the real discrete-dividend cache path.
    fetcher.get_discrete_dividends('AAPL')
    fetcher.get_discrete_dividends('AAPL')

    monkeypatch.setattr(fetcher, '_load_local_observed_iv_history', lambda *args: pd.Series([0.2, 0.21]))
    fetcher.enable_local_observed_iv_history = True
    fetcher.get_historical_iv('AAPL', days=2)
    fetcher.get_historical_iv('AAPL', days=2)

    assert calls['discrete'] == 1
    ledger = fetcher.get_runtime_fetch_ledger()
    assert ledger['_runtime_discrete_dividends_cache:AAPL']['fetch_count'] == 1
    fetcher._last_discrete_dividends_source = 'different_ticker_source'
    fetcher.get_discrete_dividends('AAPL')
    assert fetcher._last_discrete_dividends_source == 'IBKR_provider_reported_next_event_only'
    assert ledger["_runtime_historical_iv_cache:('AAPL', 2)"]['fetch_count'] == 1


def test_yfinance_info_and_dividend_payloads_are_reused_across_analysis_helpers(monkeypatch):
    import pandas as pd
    from types import SimpleNamespace
    import data_layer.data_fetcher as data_fetcher_module

    fetcher = DataFetcher.__new__(DataFetcher)
    fetcher.reset_runtime_caches()
    fetcher.fallback_used = {}
    fetcher.fallback_failures = {}
    fetcher.finnhub_client = None
    fetcher.finviz_scraper = None
    calls = {'ticker': 0}
    dividends = pd.Series(
        [0.25, 0.25, 0.25, 0.25],
        index=pd.date_range(end=pd.Timestamp.now(), periods=4, freq='90D'),
    )

    def fake_ticker(ticker):
        calls['ticker'] += 1
        return SimpleNamespace(
            info={'trailingEps': 2.0, 'dividendYield': 1.0, 'dividendRate': 1.0, 'currentPrice': 100.0},
            dividends=dividends,
        )

    monkeypatch.setattr(data_fetcher_module.yf, 'Ticker', fake_ticker)

    assert fetcher.get_eps('AAPL') == 2.0
    assert fetcher.get_dividends('AAPL')['annual_dividend'] > 0
    assert fetcher.get_dividend_yield('AAPL') == 0.01
    fetcher.get_dividend_calendar('AAPL')

    assert calls['ticker'] == 1
    assert fetcher._yfinance_payload_cache[('AAPL', 'info')]['value']['trailingEps'] == 2.0


def test_stock_info_keeps_unselected_alpha_vantage_price_and_timestamp_rejection(monkeypatch):
    fetcher = DataFetcher.__new__(DataFetcher)
    fetcher.reset_runtime_caches()
    fetcher.fallback_used = {}
    fetcher.fallback_failures = {}
    fetcher.use_ibkr = False
    fetcher.finviz_scraper = None
    fetcher.massive_api_client = None
    fetcher._rate_limit_delay = lambda: None
    fetcher.get_stock_fundamentals_primary = lambda ticker: None

    class Finnhub:
        def quote(self, ticker):
            return {'c': 352.90, 't': time.time()}

        def company_profile2(self, symbol):
            return {'name': 'Apple Inc.'}

    class AlphaVantage:
        def get_quote(self, ticker):
            return {'current_price': 331.90, 'previous_close': 331.90}

        def get_company_overview(self, ticker):
            return None

    fetcher.finnhub_client = Finnhub()
    fetcher.alpha_vantage_client = AlphaVantage()

    stock_info = fetcher.get_stock_info('AAPL')
    observations = stock_info['quote_source_observations']
    by_provider = {item['provider']: item for item in observations}

    assert stock_info['current_price'] == 352.90
    assert by_provider['Finnhub']['selected_by_stock_info_policy'] is True
    assert by_provider['Alpha Vantage']['price'] == 331.90
    assert by_provider['Alpha Vantage']['source_timestamp_status'] == 'unavailable'
    assert by_provider['Alpha Vantage']['realtime_eligible'] is False
    assert '未採用作即時股價' in by_provider['Alpha Vantage']['rejection_reason']
