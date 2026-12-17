import time

from data_layer.data_fetcher import DataFetcher
from data_layer.freshness import assess_freshness, is_usable_realtime
from services.ai_analysis_service import AIAnalysisService


def test_one_hour_old_provider_quote_is_not_realtime_usable():
    payload = assess_freshness(
        source_timestamp='2026-12-17T08:00:00+00:00',
        now='2026-12-17T09:00:01+00:00',
    )
    assert payload['freshness'] == 'stale'
    assert is_usable_realtime(payload) is False


def test_runtime_cache_expires_and_returns_cloned_payload(monkeypatch):
    fetcher = DataFetcher.__new__(DataFetcher)
    fetcher._runtime_stock_info_cache = {}
    fetcher._runtime_cache_written_at = {}
    fetcher._cache_and_return_runtime_payload('_runtime_stock_info_cache', 'AAPL', {'value': 1})
    cached = fetcher._get_runtime_cache_entry('_runtime_stock_info_cache', 'AAPL')
    cached['value'] = 2
    assert fetcher._get_runtime_cache_entry('_runtime_stock_info_cache', 'AAPL')['value'] == 1
    monkeypatch.setattr(time, 'time', lambda: fetcher._runtime_cache_written_at[('_runtime_stock_info_cache', 'AAPL')] + 301)
    assert fetcher._get_runtime_cache_entry('_runtime_stock_info_cache', 'AAPL') is None


def test_ai_cache_key_separates_expiry_strike_and_gate():
    a = AIAnalysisService('test')
    one = a._cache_key('AAPL', {'expiration': '2027-01-15', 'selected_candidate': {'strike': 100, 'execution_gate': 'pass'}})
    two = a._cache_key('AAPL', {'expiration': '2027-02-19', 'selected_candidate': {'strike': 110, 'execution_gate': 'blocked'}})
    assert one != two
