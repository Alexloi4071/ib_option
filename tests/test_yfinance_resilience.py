from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

import data_layer.data_fetcher as data_fetcher_module
from calculation_layer.strategy_recommendation import StrategyRecommender
from data_layer.data_fetcher import DataFetcher
from data_layer.yahoo_finance_quick import YahooFinanceQuickClient
from data_layer.yahoo_finance_v2_client import YahooDataParser
from output_layer.report_generator import ReportGenerator


def _build_fetcher():
    fetcher = DataFetcher.__new__(DataFetcher)
    fetcher.finnhub_client = None
    fetcher.alpha_vantage_client = None
    fetcher.finviz_scraper = None
    fetcher.use_ibkr = False
    fetcher.ibkr_client = None
    fetcher.rapidapi_client = None
    fetcher._rate_limit_delay = lambda: None
    fetcher._record_fallback = lambda *args, **kwargs: None
    fetcher._record_api_failure = lambda *args, **kwargs: None
    fetcher._record_fallback_failure = lambda *args, **kwargs: None
    fetcher._log_attempt_path = lambda *args, **kwargs: None
    fetcher._yfinance_cache_ttl_seconds = 300
    fetcher._yfinance_ticker_cache = {}
    fetcher._yfinance_payload_cache = {}
    return fetcher


def _build_fetcher_with_attempt_tracking():
    fetcher = DataFetcher.__new__(DataFetcher)
    fetcher.fallback_used = {}
    fetcher._attempt_paths = {}
    fetcher._record_api_failure = lambda *args, **kwargs: None
    fetcher.finnhub_client = None
    return fetcher


def test_historical_ohlcv_normalizer_handles_yfinance_multiindex_and_bad_rows():
    fetcher = _build_fetcher()
    dates = pd.to_datetime([
        '2026-10-27', '2026-10-26', '2026-10-27', '2026-10-25',
    ])
    columns = pd.MultiIndex.from_product(
        [['Open', 'High', 'Low', 'Close', 'Volume'], ['AAPL']]
    )
    frame = pd.DataFrame(
        [
            [100, 102, 99, 101, 1000],
            [98, 100, 97, 99, 900],
            [100, 103, 98, 102, 1100],
            [10, 9, 8, 10, 500],
        ],
        index=dates,
        columns=columns,
    )

    normalized = fetcher._normalize_historical_ohlcv(frame, ticker='AAPL')

    assert normalized is not None
    assert normalized.columns.tolist() == ['Open', 'High', 'Low', 'Close', 'Volume']
    assert normalized.index.is_monotonic_increasing
    assert normalized.index.tolist() == [pd.Timestamp('2026-10-26'), pd.Timestamp('2026-10-27')]
    assert normalized.iloc[-1]['Close'] == 102
    assert normalized.attrs['ohlcv_validation']['status'] == 'valid'


def test_invalid_yfinance_ohlcv_uses_yahoo_v2_fallback(monkeypatch):
    fetcher = _build_fetcher()
    fetcher.yahoo_v2_client = SimpleNamespace(
        get_historical_data=lambda *_args, **_kwargs: {
            'chart': {
                'result': [{
                    'timestamp': [1793404800, 1793491200],
                    'indicators': {
                        'quote': [{
                            'open': [100, 101],
                            'high': [102, 103],
                            'low': [99, 100],
                            'close': [101, 102],
                            'volume': [1000, 1200],
                        }]
                    },
                }]
            }
        }
    )
    malformed = pd.DataFrame(
        {'Open': [100], 'High': [99], 'Low': [98], 'Close': [100], 'Volume': [10]},
        index=pd.to_datetime(['2026-10-29']),
    )
    history_kwargs = {}

    def fake_history(**kwargs):
        history_kwargs.update(kwargs)
        return malformed

    monkeypatch.setattr(
        data_fetcher_module.yf,
        'Ticker',
        lambda _ticker: SimpleNamespace(history=fake_history),
    )

    result = fetcher._get_historical_data_uncached('AAPL', period='5d', interval='1d')

    assert result is not None
    assert history_kwargs['auto_adjust'] is False
    assert result.attrs['data_source'] == 'Yahoo Finance V2'
    assert result.columns.tolist() == ['Open', 'High', 'Low', 'Close', 'Volume']
    assert result.attrs['ohlcv_validation']['status'] == 'valid'


def test_get_stock_quote_primary_uses_nonzero_yfinance_price(monkeypatch):
    fetcher = _build_fetcher()

    quote_payload = {
        'currentPrice': 0,
        'regularMarketPrice': 67.25,
        'open': np.nan,
        'dayHigh': 68.10,
        'dayLow': 0,
        'previousClose': 66.80,
        'volume': np.nan,
    }

    monkeypatch.setattr(
        data_fetcher_module.yf,
        'Ticker',
        lambda ticker: SimpleNamespace(info=quote_payload),
    )

    result = DataFetcher.get_stock_quote_primary(fetcher, 'TQQQ')

    assert result is not None
    assert result['current_price'] == 67.25
    assert result['intraday_high'] == 68.10
    assert result['previous_close'] == 66.80
    assert result['volume'] == 0


def test_yahoo_v2_parser_keeps_missing_quote_fields_none():
    parsed = YahooDataParser.parse_quote({
        'chart': {
            'result': [{
                'meta': {
                    'symbol': 'TQQQ',
                    'regularMarketPrice': 67.25,
                    'regularMarketVolume': np.nan,
                }
            }]
        }
    })

    assert parsed is not None
    assert parsed['current_price'] == 67.25
    assert parsed['volume'] is None
    assert parsed['open'] is None
    assert parsed['previous_close'] is None
    assert parsed['market_cap'] is None
    assert parsed['pe_ratio'] is None
    assert parsed['eps'] is None


@pytest.mark.parametrize('raw_price', [np.nan, 0])
def test_yahoo_quick_quote_keeps_missing_prices_none(monkeypatch, raw_price):
    class FakeResponse:
        status_code = 200

        def raise_for_status(self):
            return None

        def json(self):
            return {'chart': {'result': [{'meta': {'regularMarketPrice': raw_price}}]}}

    client = YahooFinanceQuickClient.__new__(YahooFinanceQuickClient)
    client._rate_limit = lambda: None
    client._clear_session_if_needed = lambda: None
    client.API_BASE_URL_V2 = 'https://query2.finance.yahoo.com'
    client.CHART_ENDPOINT = '/v8/finance/chart'
    client.session = SimpleNamespace(get=lambda *_args, **_kwargs: FakeResponse())

    result = client.get_quote_data('TQQQ')

    assert result is not None
    assert result['current_price'] is None
    assert result['previous_close'] is None


def test_yahoo_v2_parser_maps_zero_price_to_missing():
    parsed = YahooDataParser.parse_quote({
        'chart': {'result': [{'meta': {'symbol': 'TQQQ', 'regularMarketPrice': 0}}]}
    })

    assert parsed is not None
    assert parsed['current_price'] is None


def test_get_stock_quote_primary_uses_ibkr_before_yfinance(monkeypatch):
    fetcher = _build_fetcher()
    fetcher.use_ibkr = True
    fetcher.ibkr_client = SimpleNamespace(
        is_connected=lambda: True,
        get_stock_full_data=lambda ticker: {
            'price': 66.2,
            'open': 65.8,
            'high': 67.1,
            'low': 65.4,
            'previous_close': 64.9,
            'volume': 123456,
            'market_data_type': 1,
            'observed_at': datetime.now(timezone.utc).isoformat(),
        },
    )

    monkeypatch.setattr(
        data_fetcher_module.yf,
        'Ticker',
        lambda ticker: (_ for _ in ()).throw(AssertionError('yfinance should not be called')),
    )

    result = DataFetcher.get_stock_quote_primary(fetcher, 'TQQQ')

    assert result is not None
    assert result['current_price'] == 66.2
    assert result['data_source'] == 'ibkr_tick'
    assert result['volume'] == 123456


def test_get_stock_info_prefers_regular_market_price_when_current_price_is_nan(monkeypatch):
    fetcher = _build_fetcher()

    info_payload = {
        'currentPrice': np.nan,
        'regularMarketPrice': 66.50,
        'open': np.nan,
        'dayHigh': 67.20,
        'dayLow': 65.90,
        'volume': 1250000,
        'marketCap': '123456789',
        'trailingPE': np.nan,
        'dividendRate': np.nan,
        'trailingEps': 0,
        'fiftyTwoWeekHigh': 91.12,
        'fiftyTwoWeekLow': 35.22,
        'beta': np.nan,
        'longName': 'ProShares UltraPro QQQ',
        'sector': 'ETF',
        'industry': 'Leveraged Equity',
    }

    monkeypatch.setattr(
        data_fetcher_module.yf,
        'Ticker',
        lambda ticker: SimpleNamespace(info=info_payload),
    )

    result = DataFetcher.get_stock_info(fetcher, 'TQQQ')

    assert result is not None
    assert result['current_price'] == 66.50
    assert result['market_cap'] == 123456789.0
    assert result['pe_ratio'] == 0
    assert result['eps'] == 0
    assert result['company_name'] == 'ProShares UltraPro QQQ'


def test_validate_and_supplement_finviz_data_accepts_missing_eps_and_pe_without_yfinance(monkeypatch):
    fetcher = _build_fetcher()

    monkeypatch.setattr(
        data_fetcher_module.yf,
        'Ticker',
        lambda ticker: (_ for _ in ()).throw(AssertionError('yfinance should not be called')),
    )

    result = fetcher._validate_and_supplement_finviz_data(
        {
            'price': 66.5,
            'company_name': 'ProShares UltraPro QQQ',
            'sector': 'ETF',
            'industry': 'Leveraged Equity',
        },
        'TQQQ',
    )

    assert result is not None
    assert result['price'] == 66.5
    assert result['data_source'] == 'Finviz'
    assert 'eps_ttm' in result['missing_fields']
    assert 'pe' in result['missing_fields']
    assert result['supplemented_fields'] == []


def test_get_earnings_calendar_handles_yfinance_calendar_dict(monkeypatch):
    fetcher = _build_fetcher()

    future_date = pd.Timestamp(datetime.now() + timedelta(days=12))
    stale_date = pd.Timestamp(datetime.now() - timedelta(days=25))
    calendar_payload = {
        'Earnings Date': [future_date, stale_date],
    }

    monkeypatch.setattr(
        data_fetcher_module.yf,
        'Ticker',
        lambda ticker: SimpleNamespace(calendar=calendar_payload),
    )

    result = DataFetcher.get_earnings_calendar(fetcher, 'TQQQ')

    assert result is not None
    assert result['data_source'] == 'yfinance'
    assert result['next_earnings_date'] == future_date.strftime('%Y-%m-%d')


def test_finnhub_earnings_rows_are_symbol_filtered_and_sorted(monkeypatch):
    fetcher = _build_fetcher()
    today = datetime.now(data_fetcher_module.EASTERN).date()
    dates = [today + timedelta(days=days) for days in (9, 3, 1, -1)]
    payload = {"earningsCalendar": [
        {"symbol": "AAPL", "date": dates[0].isoformat(), "hour": "amc"},
        {"symbol": "MSFT", "date": dates[2].isoformat(), "hour": "bmo"},
        {"symbol": "AAPL", "date": dates[1].isoformat(), "hour": ""},
        {"symbol": "AAPL", "date": dates[3].isoformat(), "hour": "bmo"},
    ]}
    fetcher.finnhub_client = SimpleNamespace(earnings_calendar=lambda **_kwargs: payload)

    result = DataFetcher._get_earnings_calendar_uncached(fetcher, "AAPL")

    assert result["next_earnings_date"] == dates[1].isoformat()
    assert result["earnings_call_time"] == "unknown"
    assert result["data_source"] == "finnhub" and result["is_estimated"] is False


def test_estimate_earnings_date_handles_yfinance_earnings_dates_dict(monkeypatch):
    fetcher = _build_fetcher()

    last_cycle = datetime.now() - timedelta(days=48)
    prior_cycle = datetime.now() - timedelta(days=138)
    earnings_dates_payload = {
        'Earnings Date': [last_cycle, prior_cycle],
    }

    monkeypatch.setattr(
        data_fetcher_module.yf,
        'Ticker',
        lambda ticker: SimpleNamespace(earnings_dates=earnings_dates_payload),
    )

    result = fetcher._estimate_earnings_date_from_history('TQQQ')

    assert result is not None
    assert result['data_source'] == 'estimated'
    assert 'Last earnings:' in result['estimation_basis']

    estimated_date = datetime.strptime(result['next_earnings_date'], '%Y-%m-%d')
    assert estimated_date >= datetime.now() - timedelta(days=1)


def test_yfinance_info_cache_reuses_same_payload_across_quote_and_stock_info(monkeypatch):
    fetcher = _build_fetcher()
    info_access_count = {'value': 0}

    class FakeTicker:
        @property
        def info(self):
            info_access_count['value'] += 1
            return {
                'regularMarketPrice': 67.25,
                'currentPrice': 67.25,
                'previousClose': 66.8,
                'dayHigh': 68.1,
                'dayLow': 66.1,
                'volume': 250000,
                'marketCap': 123456789,
                'trailingEps': 1.23,
                'trailingPE': 22.5,
                'longName': 'ProShares UltraPro QQQ',
                'sector': 'ETF',
                'industry': 'Leveraged Equity',
            }

    monkeypatch.setattr(
        data_fetcher_module.yf,
        'Ticker',
        lambda ticker: FakeTicker(),
    )

    quote = DataFetcher.get_stock_quote_primary(fetcher, 'TQQQ')
    stock_info = DataFetcher.get_stock_info(fetcher, 'TQQQ')

    assert quote is not None
    assert stock_info is not None
    assert info_access_count['value'] == 1


def test_get_daily_candles_skips_failed_primary_sources_and_records_fallback(monkeypatch):
    fetcher = _build_fetcher_with_attempt_tracking()
    fetcher.use_ibkr = True
    calls = []

    def failed_ibkr(ticker, **kwargs):
        calls.append(('IBKR', ticker))
        return None

    def failed_finnhub(ticker, resolution, days):
        calls.append(('Finnhub', ticker))
        return None

    def yahoo_history(**kwargs):
        calls.append(('yfinance', kwargs['period']))
        return pd.DataFrame({
            'Open': [1.0] * 60,
            'High': [1.1] * 60,
            'Low': [0.9] * 60,
            'Close': [1.0] * 60,
            'Volume': [100] * 60,
        }, index=pd.date_range('2026-02-01', periods=60, freq='B'))

    fetcher.ibkr_client = SimpleNamespace(is_connected=lambda: True, get_historical_data=failed_ibkr)
    fetcher.finnhub_client = object()
    fetcher.get_finnhub_candles = failed_finnhub
    monkeypatch.setattr(fetcher, '_get_cached_yfinance_ticker',
                        lambda ticker: SimpleNamespace(history=yahoo_history))

    result = fetcher.get_daily_candles('VZ', days=90)
    fetcher.get_daily_candles('VZ', days=90)

    assert calls == [('IBKR', 'VZ'), ('Finnhub', 'VZ'), ('yfinance', '90d')]
    assert result.attrs['data_source'] == 'yfinance'
    assert fetcher.fallback_used['candles_D'] == ['yfinance']


def test_get_daily_candles_prefers_ibkr_rth_before_external_candles():
    fetcher = _build_fetcher()
    fetcher.use_ibkr = True
    calls = {'ibkr': 0, 'finnhub': 0}

    class IBKR:
        def is_connected(self):
            return True

        def get_historical_data(self, ticker, period='1mo', interval='1d'):
            calls['ibkr'] += 1
            return pd.DataFrame({
                'Open': [100.0] * 60,
                'High': [101.0] * 60,
                'Low': [99.0] * 60,
                'Close': [100.0] * 60,
                'Volume': [1000] * 60,
            }, index=pd.date_range('2026-01-01', periods=60, freq='D'))

    fetcher.ibkr_client = IBKR()

    def unexpected_finnhub(*_args, **_kwargs):
        calls['finnhub'] += 1
        raise AssertionError('Finnhub must not be queried when IBKR RTH bars are usable')

    fetcher.get_finnhub_candles = unexpected_finnhub
    result = DataFetcher.get_daily_candles(fetcher, 'AAPL', days=60)

    assert result is not None
    assert calls == {'ibkr': 1, 'finnhub': 0}
    assert result.attrs['data_source'] == 'IBKR'
    assert result.attrs['source_priority'] == 'ibkr_rth_primary'
    assert result.attrs['rth_requested'] is True


def test_get_intraday_candles_records_actual_historical_source():
    fetcher = _build_fetcher_with_attempt_tracking()
    fetcher.get_finnhub_candles = lambda ticker, resolution, days: None

    def fake_get_historical_data(ticker, period='1mo', interval='15m'):
        fetcher._record_fallback('historical_data', 'IBKR')
        return pd.DataFrame({
            'Open': [1.0] * 30,
            'High': [1.1] * 30,
            'Low': [0.9] * 30,
            'Close': [1.0] * 30,
            'Volume': [100] * 30,
        })

    fetcher.get_historical_data = fake_get_historical_data

    result = DataFetcher.get_intraday_candles(fetcher, ticker='VZ', resolution='15', days=5)

    assert result is not None
    assert fetcher.fallback_used['candles_15'] == ['IBKR']


def test_sanitize_yfinance_option_chain_frame_drops_dead_rows():
    fetcher = _build_fetcher()

    frame = pd.DataFrame(
        [
            {
                'strike': 60.0,
                'lastPrice': 0.0,
                'bid': 1.20,
                'ask': 1.40,
                'impliedVolatility': 0.45,
                'volume': 10,
                'openInterest': 50,
            },
            {
                'strike': 61.0,
                'lastPrice': 0.0,
                'bid': 0.0,
                'ask': 0.0,
                'impliedVolatility': 0.0,
                'volume': 0,
                'openInterest': 0,
            },
            {
                'strike': 0.0,
                'lastPrice': 2.0,
                'bid': 1.9,
                'ask': 2.1,
                'impliedVolatility': 0.35,
                'volume': 5,
                'openInterest': 12,
            },
        ]
    )

    cleaned = fetcher._sanitize_yfinance_option_chain_frame(frame)

    assert cleaned['strike'].tolist() == [60.0]
    assert pd.isna(cleaned.iloc[0]['lastPrice'])
    assert cleaned.iloc[0]['bid'] == 1.20


def test_merge_ibkr_opra_with_yahoo_preserves_quote_aliases_and_oi():
    fetcher = _build_fetcher()
    fetcher.ibkr_client = SimpleNamespace(
        is_connected=lambda: True,
        get_option_quote=lambda ticker, strike, expiration, option_type: {
            'bid': 1.25,
            'ask': 1.45,
            'bid_size': 10,
            'ask_size': 10,
            'market_data_type': 1,
            'outside_rth': False,
            'quote_observed_at': '2026-06-18T14:00:00Z',
            'volume': 0,
            'openInterest': 321,
            'open_interest': 321,
            'markPrice': 1.35,
        },
    )

    yahoo_df = pd.DataFrame(
        [
            {
                'strike': 40.0,
                'bid': 0.0,
                'ask': 0.0,
                'volume': 10,
                'openInterest': 50,
            }
        ]
    )

    merged = fetcher._merge_ibkr_opra_with_yahoo(
        yahoo_df,
        ticker='VZ',
        expiration='2026-06-18',
        option_type='call',
    )

    row = merged.iloc[0]
    assert row['bid'] == pytest.approx(1.25)
    assert row['ask'] == pytest.approx(1.45)
    assert row['volume'] == 10
    assert row['openInterest'] == 321
    assert row['open_interest'] == 321
    assert row['markPrice'] == pytest.approx(1.35)
    assert row['mark_price'] == pytest.approx(1.35)
    assert row['bid_ask_source'] == 'ibkr_opra'


def test_merge_ibkr_zero_does_not_replace_real_yahoo_volume():
    fetcher = _build_fetcher()
    fetcher.ibkr_client = SimpleNamespace(
        is_connected=lambda: True,
        get_option_quote=lambda *_args, **_kwargs: {
            'bid': 1.25,
            'ask': 1.45,
            'bid_size': 10,
            'ask_size': 10,
            'market_data_type': 1,
            'outside_rth': False,
            'quote_observed_at': '2026-06-18T14:00:00Z',
            'volume': 0,
            'openInterest': 0,
        },
    )
    yahoo_df = pd.DataFrame([{
        'strike': 40.0,
        'bid': 0.0,
        'ask': 0.0,
        'volume': 10,
        'openInterest': 50,
    }])

    merged = fetcher._merge_ibkr_opra_with_yahoo(
        yahoo_df,
        ticker='VZ',
        expiration='2026-06-18',
        option_type='call',
    )

    assert merged.iloc[0]['volume'] == 10
    assert merged.iloc[0]['openInterest'] == 50


def test_merge_ibkr_real_volume_replaces_yahoo_zero():
    fetcher = _build_fetcher()
    fetcher.ibkr_client = SimpleNamespace(
        is_connected=lambda: True,
        get_option_quote=lambda *_args, **_kwargs: {
            'bid': 1.25,
            'ask': 1.45,
            'bid_size': 10,
            'ask_size': 10,
            'market_data_type': 1,
            'outside_rth': False,
            'quote_observed_at': '2026-06-18T14:00:00Z',
            'volume': 12,
            'openInterest': 321,
        },
    )
    yahoo_df = pd.DataFrame([{
        'strike': 40.0,
        'bid': 0.0,
        'ask': 0.0,
        'volume': 0,
        'openInterest': 0,
    }])

    merged = fetcher._merge_ibkr_opra_with_yahoo(
        yahoo_df,
        ticker='VZ',
        expiration='2026-06-18',
        option_type='call',
    )

    assert merged.iloc[0]['volume'] == 12
    assert merged.iloc[0]['openInterest'] == 321


def test_estimated_bid_ask_is_stored_separately_from_executable_quote_fields():
    fetcher = _build_fetcher()
    source = pd.DataFrame([{
        'strike': 40.0,
        'bid': 0.0,
        'ask': 0.0,
        'lastPrice': 1.0,
        'volume': 100,
        'openInterest': 500,
    }])

    result = fetcher._fill_missing_bid_ask(source, 'call')

    assert result.iloc[0]['bid'] == 0.0
    assert result.iloc[0]['ask'] == 0.0
    assert result.iloc[0]['estimated_bid'] > 0
    assert result.iloc[0]['estimated_ask'] > result.iloc[0]['estimated_bid']
    assert bool(result.iloc[0]['bid_ask_estimated']) is True
    assert result.iloc[0]['quote_execution_status'] == 'non_executable'


def test_one_sided_ibkr_quote_does_not_overwrite_yahoo_market_pair():
    fetcher = _build_fetcher()
    fetcher.ibkr_client = SimpleNamespace(
        is_connected=lambda: True,
        get_option_quote=lambda *_args, **_kwargs: {
            'bid': 1.40,
            'ask': 0.0,
            'bid_size': 10,
            'market_data_type': 1,
            'quote_observed_at': '2026-06-18T14:00:00Z',
            'quote_condition': 'IBKR fresh snapshot',
        },
    )
    yahoo_df = pd.DataFrame([{
        'strike': 40.0,
        'bid': 1.00,
        'ask': 1.20,
        'bid_size': 5,
        'ask_size': 7,
        'market_data_type': 3,
        'quote_observed_at': '2026-06-18T13:00:00Z',
        'bid_ask_source': 'yfinance',
    }])

    merged = fetcher._merge_ibkr_opra_with_yahoo(
        yahoo_df, ticker='VZ', expiration='2026-06-18', option_type='call',
    )

    assert merged.iloc[0]['bid'] == pytest.approx(1.00)
    assert merged.iloc[0]['ask'] == pytest.approx(1.20)
    assert merged.iloc[0]['bid_size'] == 5
    assert merged.iloc[0]['ask_size'] == 7
    assert merged.iloc[0]['market_data_type'] == 3
    assert merged.iloc[0]['quote_observed_at'] == '2026-06-18T13:00:00Z'
    assert merged.iloc[0]['bid_ask_source'] == 'yfinance'
    assert merged.iloc[0]['ibkr_bid'] == pytest.approx(1.40)
    assert merged.iloc[0]['ibkr_quote_observed_at'] == '2026-06-18T14:00:00Z'
    assert merged.iloc[0]['ibkr_market_data_type'] == 1
    assert merged.iloc[0]['ibkr_quote_condition'] == 'IBKR fresh snapshot'
    assert merged.iloc[0]['ibkr_quote_execution_status'] == 'non_executable'


def test_report_generator_explains_module22_skip_reason(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))

    trade_recommendation, reason = generator._get_trade_recommendation(
        direction='Bearish',
        confidence='High',
        iv_env='NORMAL',
        calculation_results={
            'module22_optimal_strike': {
                'status': 'skipped',
                'reason': '非交易時段 (premarket): Volume/OI 數據不可靠，請在交易時段運行',
                'session_type': 'premarket',
            }
        },
        recommended_strategy='Long Put',
    )

    assert trade_recommendation == 'NO_TRADE'
    assert 'Module 22 skipped during premarket' in reason


def test_strategy_recommender_long_put_strike_stays_near_spot_for_long_dated_trade():
    recommender = StrategyRecommender()

    recommendations = recommender.recommend(
        current_price=67.4,
        iv_rank=10.0,
        iv_percentile=14.0,
        iv_hv_ratio=0.72,
        support_level=20.75,
        resistance_level=70.0,
        trend='Down',
        valuation='Fair',
        days_to_expiry=73,
    )

    long_put = next(rec for rec in recommendations if rec.strategy_name == 'Long Put')
    assert long_put.suggested_strike == recommender._round_to_strike(67.4)


def test_finalize_option_chain_result_ignores_yfinance_last_trade_date_as_expiration():
    fetcher = _build_fetcher()

    option_chain = {
        'expiration': '2026-04-13',
        'calls': pd.DataFrame(
            [
                {
                    'lastTradeDate': '2026-04-06 19:59:59+00:00',
                    'contractSymbol': 'AAPL260413C00190000',
                },
                {
                    'lastTradeDate': '2026-04-09 14:30:00+00:00',
                    'contractSymbol': 'AAPL260413C00200000',
                },
            ]
        ),
        'puts': pd.DataFrame(
            [
                {
                    'lastTradeDate': '2026-04-10 15:45:00+00:00',
                    'contractSymbol': 'AAPL260413P00190000',
                }
            ]
        ),
        'data_source': 'yfinance',
    }

    actual_expirations = fetcher._collect_option_chain_expirations(option_chain)
    assert actual_expirations == {'2026-04-13'}

    result, error = fetcher._finalize_option_chain_result(
        option_chain,
        '2026-04-13',
        'yfinance',
    )

    assert error is None
    assert result['expiration'] == '2026-04-13'
