from types import SimpleNamespace

from data_layer.data_fetcher import DataFetcher
from utils.provenance import build_artifact_provenance, verify_artifact_sha256


def test_h13_runtime_cache_isolates_session_account_and_market_data_type():
    fetcher = DataFetcher.__new__(DataFetcher)
    fetcher._runtime_stock_info_cache = {}
    fetcher._runtime_option_chain_cache = {}
    fetcher._runtime_cache_written_at = {}

    # Paper delayed
    fetcher.ibkr_client = SimpleNamespace(mode="paper", account_id="DU1", market_data_type=3)
    fetcher._set_runtime_cache_entry("_runtime_option_chain_cache", ("AAPL", "2027-01-15"), {"src": "paper_delayed"})
    assert fetcher._get_runtime_cache_entry("_runtime_option_chain_cache", ("AAPL", "2027-01-15"))["src"] == "paper_delayed"

    # Switching market_data_type must NOT reuse delayed cache
    fetcher.ibkr_client = SimpleNamespace(mode="paper", account_id="DU1", market_data_type=1)
    assert fetcher._get_runtime_cache_entry("_runtime_option_chain_cache", ("AAPL", "2027-01-15")) is None

    # Switching mode (paper -> live) must NOT reuse paper cache
    fetcher.ibkr_client = SimpleNamespace(mode="live", account_id="DU1", market_data_type=3)
    assert fetcher._get_runtime_cache_entry("_runtime_option_chain_cache", ("AAPL", "2027-01-15")) is None

    # Switching account_id must NOT reuse DU1 cache
    fetcher.ibkr_client = SimpleNamespace(mode="paper", account_id="DU2", market_data_type=3)
    assert fetcher._get_runtime_cache_entry("_runtime_option_chain_cache", ("AAPL", "2027-01-15")) is None

    # Returning to original scope hits cache
    fetcher.ibkr_client = SimpleNamespace(mode="paper", account_id="DU1", market_data_type=3)
    assert fetcher._get_runtime_cache_entry("_runtime_option_chain_cache", ("AAPL", "2027-01-15"))["src"] == "paper_delayed"


def test_h13_all_runtime_caches_have_explicit_ttl():
    for cache_name in DataFetcher._SESSION_SCOPED_CACHES:
        assert cache_name in DataFetcher._RUNTIME_CACHE_TTL_DEFAULTS


def test_h13_artifact_provenance_sha256_verification(tmp_path):
    sample = tmp_path / "sample.json"
    sample.write_text('{"ok": true}\n', encoding="utf-8")
    prov = build_artifact_provenance(sample, command="pytest", run_log="H-13.log", tested_commit="abc123")
    assert prov["tested_commit"] == "abc123"
    assert len(prov["sha256"]) == 64
    assert verify_artifact_sha256(sample, prov["sha256"]) is True
    sample.write_text('{"ok": false}\n', encoding="utf-8")
    assert verify_artifact_sha256(sample, prov["sha256"]) is False
