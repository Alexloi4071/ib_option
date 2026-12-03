from data_layer.data_fetcher import DataFetcher
import data_layer.data_fetcher as data_fetcher_module


def test_ibkr_read_only_profile_does_not_initialize_optional_api_clients():
    fetcher = DataFetcher(use_ibkr=False, initialize_optional_clients=False)

    assert fetcher.yahoo_v2_client is None
    assert fetcher.fred_client is None
    assert fetcher.finnhub_client is None
    assert fetcher.finviz_scraper is None
    assert fetcher.rapidapi_client is None
    assert fetcher.alpha_vantage_client is None
    assert fetcher.massive_api_client is None
    assert fetcher.client_status["finnhub"]["error"] == "disabled_for_ibkr_read_only_scan"


def test_ibkr_enabled_without_stated_mode_does_not_construct_client(monkeypatch):
    monkeypatch.setattr(data_fetcher_module.settings, "IBKR_ENABLED", True)
    monkeypatch.setattr(data_fetcher_module.settings, "IBKR_SESSION_STATED_BY_USER", None)

    class UnexpectedClient:
        def __init__(self, **_kwargs):
            raise AssertionError("IBKRClient must not be constructed without a stated mode")

    monkeypatch.setattr(data_fetcher_module, "IBKRClient", UnexpectedClient)
    fetcher = DataFetcher(use_ibkr=True, initialize_optional_clients=False)

    assert fetcher.ibkr_client is None
    assert fetcher.client_status["ibkr"]["error"] == "no_ibkr_mode_stated"
