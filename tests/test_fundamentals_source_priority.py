from types import SimpleNamespace
import time

from data_layer.data_fetcher import DataFetcher
from data_layer.data_policy import DataSource


def _fetcher_with_sources(monkeypatch, *, finnhub_profile=None, alpha_overview=None):
    import data_layer.data_fetcher as data_fetcher_module

    monkeypatch.setattr(data_fetcher_module.settings, "ENABLE_FINVIZ", True)
    fetcher = object.__new__(DataFetcher)
    fetcher.finnhub_client = SimpleNamespace(
        company_profile2=lambda **_kwargs: finnhub_profile
    )
    fetcher.alpha_vantage_client = SimpleNamespace(
        get_company_overview=lambda _ticker: alpha_overview
    )
    fetcher.finviz_scraper = object()
    fetcher._rate_limit_delay = lambda: None
    fetcher._record_fallback = lambda *_args, **_kwargs: None
    fetcher._record_fallback_failure = lambda *_args, **_kwargs: None
    fetcher._record_api_failure = lambda *_args, **_kwargs: None
    fetcher._get_cached_finviz_fundamentals = lambda _ticker: {
        "market_cap": 123.0,
        "pe": 20.0,
    }
    fetcher._validate_and_supplement_finviz_data = lambda data, _ticker: data
    return fetcher


def test_finviz_precedes_configured_api_clients(monkeypatch):
    fetcher = _fetcher_with_sources(
        monkeypatch,
        finnhub_profile={
            "name": "Alphabet Inc.",
            "marketCapitalization": 200.0,
            "finnhubIndustry": "Technology",
        },
    )
    fetcher._get_cached_yfinance_payload = lambda *_args: (_ for _ in ()).throw(
        AssertionError("yfinance should not run when Finviz has data")
    )

    result = fetcher.get_stock_fundamentals_primary("GOOG")

    assert result["data_source"] == DataSource.FINVIZ
    assert result["market_cap"] == 123.0


def test_finviz_failure_uses_yfinance_before_configured_api_clients(monkeypatch):
    fetcher = _fetcher_with_sources(monkeypatch)
    fetcher._get_cached_finviz_fundamentals = lambda _ticker: None
    fetcher._get_cached_yfinance_payload = lambda _ticker, payload: {
        "marketCap": 456.0,
        "trailingPE": 18.0,
        "trailingEps": 2.5,
        "longName": "Alphabet Inc.",
        "sector": "Technology",
    }
    fetcher.finnhub_client = SimpleNamespace(
        company_profile2=lambda **_kwargs: (_ for _ in ()).throw(
            AssertionError("Finnhub should be later than yfinance")
        )
    )
    fetcher.alpha_vantage_client = SimpleNamespace(
        get_company_overview=lambda _ticker: (_ for _ in ()).throw(
            AssertionError("Alpha Vantage should be later than yfinance")
        )
    )

    result = fetcher.get_stock_fundamentals_primary("GOOG")

    assert result["data_source"] == DataSource.YFINANCE
    assert result["market_cap"] == 456.0
    assert result["pe_ratio"] == 18.0


def test_disabled_or_missing_finviz_still_allows_yfinance_fallback(monkeypatch):
    fetcher = _fetcher_with_sources(monkeypatch)
    fetcher._get_cached_finviz_fundamentals = lambda _ticker: None
    fetcher._get_cached_yfinance_payload = lambda _ticker, payload: {
        "longName": "Alphabet Inc.",
        "marketCap": 789.0,
    }

    result = fetcher.get_stock_fundamentals_primary("GOOG")

    assert result["data_source"] == DataSource.YFINANCE
    assert result["company_name"] == "Alphabet Inc."


def test_stock_info_keeps_finviz_company_fields_when_quote_is_from_finnhub(monkeypatch):
    fetcher = object.__new__(DataFetcher)
    fetcher.finnhub_client = SimpleNamespace(
        quote=lambda _ticker: {
            "c": 100.0,
            "o": 99.0,
            "h": 101.0,
            "l": 98.0,
            "pc": 99.5,
            "d": 0.5,
            "dp": 0.5,
            "t": int(time.time()),
        },
        company_profile2=lambda **_kwargs: {
            "name": "API Profile",
            "marketCapitalization": 999.0,
            "finnhubIndustry": "Wrong Priority",
        },
    )
    fetcher.alpha_vantage_client = None
    fetcher.finviz_scraper = None
    fetcher.massive_api_client = None
    fetcher.use_ibkr = False
    fetcher.ibkr_client = None
    fetcher._runtime_stock_info_cache = {}
    fetcher._rate_limit_delay = lambda: None
    fetcher._record_fallback = lambda *_args, **_kwargs: None
    fetcher._record_fallback_failure = lambda *_args, **_kwargs: None
    fetcher._record_api_failure = lambda *_args, **_kwargs: None
    fetcher.get_stock_fundamentals_primary = lambda _ticker: {
        "ticker": "GOOG",
        "market_cap": 123.0,
        "pe_ratio": 20.0,
        "company_name": "Finviz Company",
        "sector": "Finviz Sector",
        "data_source": DataSource.FINVIZ,
    }

    result = fetcher.get_stock_info("GOOG")

    assert result["data_source"] == "Finnhub"
    assert result["fundamentals_data_source"] == DataSource.FINVIZ
    assert result["company_name"] == "Finviz Company"
    assert result["market_cap"] == 123.0
    assert result["sector"] == "Finviz Sector"
