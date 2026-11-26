from types import SimpleNamespace

import pandas as pd

from data_layer.data_fetcher import DataFetcher


def _minimal_fetcher(*, use_ibkr=False, ibkr_client=None):
    fetcher = object.__new__(DataFetcher)
    fetcher.use_ibkr = use_ibkr
    fetcher.ibkr_client = ibkr_client
    fetcher.yahoo_v2_client = SimpleNamespace(
        get_available_expirations=lambda _ticker: (_ for _ in ()).throw(
            AssertionError('Yahoo expiration fallback must not run')
        )
    )
    fetcher.rapidapi_client = SimpleNamespace(
        get_option_chain_enhanced=lambda *_args: (_ for _ in ()).throw(
            AssertionError('RapidAPI option fallback must not run')
        )
    )
    fetcher._runtime_option_chain_cache = {}
    fetcher._runtime_expiration_cache = {}
    fetcher._runtime_fetch_ledger = {}
    fetcher.request_delay = 0
    fetcher.last_request_time = 0
    fetcher._rate_limit_delay = lambda: None
    fetcher._normalize_ticker = lambda ticker: ticker
    fetcher._record_fallback = lambda *_args, **_kwargs: None
    fetcher._record_fallback_failure = lambda *_args, **_kwargs: None
    fetcher._record_api_failure = lambda *_args, **_kwargs: None
    return fetcher


def test_option_chain_returns_unavailable_without_ibkr_and_never_uses_external_provider():
    fetcher = _minimal_fetcher()

    result = fetcher.get_option_chain(
        'GOOG',
        '2026-12-18',
        current_price=250.0,
        allow_fallback_to_secondary=True,
    )

    assert result is None


def test_option_expirations_returns_empty_when_ibkr_has_no_expirations():
    client = SimpleNamespace(
        is_connected=lambda: True,
        get_option_expirations=lambda _ticker: [],
    )
    fetcher = _minimal_fetcher(use_ibkr=True, ibkr_client=client)

    assert fetcher.get_option_expirations('GOOG') == []


def test_option_chain_result_from_ibkr_remains_authoritative(monkeypatch):
    import data_layer.data_fetcher as data_fetcher_module

    monkeypatch.setattr(data_fetcher_module, 'get_session_type', lambda: 'regular')
    chain = {
        'calls': [{'strike': 250.0, 'bid': 3.0, 'ask': 3.2}],
        'puts': [],
        'expiration': '2026-12-18',
        'market_data_type': 'live',
    }
    client = SimpleNamespace(
        is_connected=lambda: True,
        get_option_chain_snapshot=lambda *_args, **_kwargs: chain,
    )
    fetcher = _minimal_fetcher(use_ibkr=True, ibkr_client=client)
    fetcher.iv_calculator = None
    fetcher.greeks_calculator = None
    fetcher._enrich_ibkr_snapshot_calculations = lambda *_args, **_kwargs: {}
    fetcher._optimize_dataframe_memory = lambda frame: frame
    fetcher._add_option_column_aliases = lambda frame: frame
    fetcher._finalize_option_chain_result = lambda result, *_args: (result, None)
    fetcher._cache_and_return_runtime_payload = lambda _cache, _key, payload: payload

    result = fetcher.get_option_chain('GOOG', '2026-12-18', current_price=250.0)

    assert result['data_source'] == 'ibkr_snapshot'
    assert isinstance(result['calls'], pd.DataFrame)


def test_full_strike_request_is_forwarded_and_actual_coverage_is_preserved(monkeypatch):
    import data_layer.data_fetcher as data_fetcher_module

    monkeypatch.setattr(data_fetcher_module, 'get_session_type', lambda: 'regular')
    requested = {}
    chain = {
        'calls': [{'strike': 250.0, 'bid': 3.0, 'ask': 3.2}],
        'puts': [],
        'expiration': '2026-12-18',
        'market_data_type': 'live',
        'strike_scope': 'incomplete_all_requested',
        'contract_coverage': {
            'full_strike_coverage': False,
            'listed_contract_count': 4,
            'returned_contract_count': 1,
            'missing_contract_count': 3,
        },
    }

    def get_option_chain_snapshot(ticker, expiration, center_strike=None, include_all_strikes=False):
        requested.update({
            'ticker': ticker,
            'expiration': expiration,
            'center_strike': center_strike,
            'include_all_strikes': include_all_strikes,
        })
        return chain

    client = SimpleNamespace(is_connected=lambda: True, get_option_chain_snapshot=get_option_chain_snapshot)
    fetcher = _minimal_fetcher(use_ibkr=True, ibkr_client=client)
    fetcher.iv_calculator = None
    fetcher.greeks_calculator = None
    fetcher._enrich_ibkr_snapshot_calculations = lambda *_args, **_kwargs: {}
    fetcher._optimize_dataframe_memory = lambda frame: frame
    fetcher._add_option_column_aliases = lambda frame: frame
    fetcher._finalize_option_chain_result = lambda result, *_args: (result, None)
    fetcher._cache_and_return_runtime_payload = lambda _cache, _key, payload: payload

    result = fetcher.get_option_chain(
        'GOOG', '2026-12-18', current_price=250.0, include_all_strikes=True
    )

    assert requested['include_all_strikes'] is True
    assert requested['center_strike'] is None
    assert result['strike_scope'] == 'incomplete_all_requested'
    assert result['contract_coverage']['full_strike_coverage'] is False


def test_full_strike_request_without_provider_coverage_is_unknown(monkeypatch):
    import data_layer.data_fetcher as data_fetcher_module

    monkeypatch.setattr(data_fetcher_module, 'get_session_type', lambda: 'regular')
    chain = {
        'calls': [{'strike': 250.0, 'bid': 3.0, 'ask': 3.2}],
        'puts': [],
        'expiration': '2026-12-18',
        'market_data_type': 'live',
    }
    client = SimpleNamespace(
        is_connected=lambda: True,
        get_option_chain_snapshot=lambda *_args, **_kwargs: chain,
    )
    fetcher = _minimal_fetcher(use_ibkr=True, ibkr_client=client)
    fetcher.iv_calculator = None
    fetcher.greeks_calculator = None
    fetcher._enrich_ibkr_snapshot_calculations = lambda *_args, **_kwargs: {}
    fetcher._optimize_dataframe_memory = lambda frame: frame
    fetcher._add_option_column_aliases = lambda frame: frame
    fetcher._finalize_option_chain_result = lambda result, *_args: (result, None)
    fetcher._cache_and_return_runtime_payload = lambda _cache, _key, payload: payload

    result = fetcher.get_option_chain(
        'GOOG', '2026-12-18', current_price=250.0, include_all_strikes=True
    )

    assert result['strike_scope'] == 'unknown'
