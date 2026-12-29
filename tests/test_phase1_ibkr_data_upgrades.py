"""Phase 1 ($0 IBKR OPRA + Network A/B/C data upgrades) test suite."""

from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np
import pandas as pd
import pytest

from calculation_layer.module18_historical_volatility import HistoricalVolatilityCalculator
from calculation_layer.volatility_data_policy import is_observed_option_iv_history, supports_iv_rank
from data_layer.borrow_rate_provider import (
    IBKRBorrowRateProvider,
    infer_implied_borrow_rate,
    parse_ibkr_shortstock_text,
)
from data_layer.cboe_eod_client import (
    CBOEEODClient,
    classify_volatility_regime,
    parse_cboe_latest_close,
)
from data_layer.data_fetcher import DataFetcher
from data_layer.ibkr_client import IBKRClient
from data_layer.stream_manager import SubscriptionManager
from scripts.run_rth_option_evidence_session import archive_session_evidence_store


# ---------------------------------------------------------------------------
# 1. IBKR Historical IV30 / HV30 + volatility_data_policy
# ---------------------------------------------------------------------------
def test_ibkr_historical_what_to_show_whitelist_and_iv_series_cache(tmp_path):
    client = IBKRClient.__new__(IBKRClient)
    client.is_connected = lambda: True
    client.connect = lambda: True

    with pytest.raises(ValueError, match="Unsupported what_to_show"):
        client.get_historical_data("AAPL", period="1y", interval="1d", what_to_show="BAD_MODE")

    # Mock IB bars for 220 daily OPTION_IMPLIED_VOLATILITY observations
    dates = pd.bdate_range("2025-12-01", periods=220)
    fake_bars = [
        SimpleNamespace(
            date=d.strftime("%Y-%m-%d"),
            open=0.22 + 0.0002 * i,
            high=0.23 + 0.0002 * i,
            low=0.21 + 0.0002 * i,
            close=0.225 + 0.0002 * i,
            volume=-1,
        )
        for i, d in enumerate(dates)
    ]
    calls = []

    class FakeIB:
        def qualifyContracts(self, *contracts):
            return list(contracts)

        def reqHistoricalData(self, contract, **kwargs):
            calls.append(kwargs.get("whatToShow"))
            return fake_bars

    client.ib = FakeIB()
    cache_dir = tmp_path / "iv_cache"
    client._iv_history_cache_dir = str(cache_dir)
    series = client.get_historical_iv_series("VZ", duration="1 Y", cache_dir=str(cache_dir))
    assert series is not None
    assert len(series) == 220
    assert calls == ["OPTION_IMPLIED_VOLATILITY"]
    details = series.attrs["historical_iv_details"]
    assert details["mode"] == "ibkr_observed_iv"
    assert is_observed_option_iv_history(details) is True
    assert supports_iv_rank(series, details) is True

    # DataFetcher.get_historical_iv prefers connected IBKR observed IV30 over HV proxy
    fetcher = DataFetcher.__new__(DataFetcher)
    fetcher.use_ibkr = True
    fetcher.ibkr_client = client
    fetcher.enable_local_observed_iv_history = False
    fetcher._runtime_fetch_ledger = []
    fetcher._runtime_historical_iv_cache = {}
    fetcher._runtime_cache_written_at = {}
    fetcher.fallback_used = {}
    fetcher.fallback_failures = {}
    fetcher._record_fallback = lambda *a, **k: None
    fetcher._record_runtime_fetch = lambda *a, **k: None
    got = fetcher.get_historical_iv("VZ", days=252)
    assert got is not None and len(got) == 220
    assert fetcher.last_historical_iv_details["mode"] == "ibkr_observed_iv"
    assert fetcher.last_historical_iv_details["supports_iv_rank"] is True


# ---------------------------------------------------------------------------
# 2. SubscriptionManager Production Wiring (S-01 + H-02)
# ---------------------------------------------------------------------------
def test_subscription_manager_prevents_get_stock_full_data_from_cancelling_shared_monitor():
    client = IBKRClient.__new__(IBKRClient)
    client.subscription_manager = SubscriptionManager(max_concurrent=45)
    client.account_id = "DU_TEST"
    client._stock_tick_list = "104,106,232,456"
    client._stock_quote_monitors = {}
    client._current_market_data_type = 1
    client.is_connected = lambda: True
    client.refresh_market_data_type = lambda: None
    cancelled_contracts = []

    class FakeIB:
        wrapper = None

        def qualifyContracts(self, *contracts):
            for c in contracts:
                c.conId = 9999
            return list(contracts)

        def reqMktData(self, contract, tick_list, snapshot, regulatory):
            return SimpleNamespace(contract=contract, last=50.5, close=50.0, bid=50.4, ask=50.6, time=None)

        def cancelMktData(self, contract):
            cancelled_contracts.append(contract.conId)

    client.ib = FakeIB()

    # 1. Monitor acquires lease
    res = client.start_stock_quote_monitor("VZ")
    assert res["status"] == "subscribed"
    assert client.subscription_manager.active_count() == 1

    # 2. Another consumer acquires and releases same conId -> MUST NOT cancel broker stream
    contract = client._stock_quote_monitors["VZ"][0]
    client._acquire_mkt_data_lease(contract, "stock_mkt_data", "stock_full_data")
    did_cancel = client._release_mkt_data_lease(contract, "stock_mkt_data", "stock_full_data")
    assert did_cancel is False
    assert cancelled_contracts == []

    # 3. Final owner (monitor) stops -> NOW broker stream cancels cleanly
    client.stop_stock_quote_monitors()
    assert cancelled_contracts == [9999]
    assert client.subscription_manager.active_count() == 0


# ---------------------------------------------------------------------------
# 3. Borrow Rate Provider (FTP usa.txt + OPRA Parity Implied Cross-Check)
# ---------------------------------------------------------------------------
def test_borrow_rate_ftp_parsing_and_parity_cross_check(tmp_path):
    sample_txt = """#BOF|2026.12.29|09:00:00
#SYM|CUR|NAME|CON|ISIN|REBATERATE|FEERATE|AVAILABLE|
VZ|USD|VERIZON COMMUNICATIONS INC|4036818|US92343V1044|4.12|0.42|>10000000|
HTB|USD|HARD TO BORROW CORP|12345|US0000000001|-20.5|25.00|15000|
EURX|EUR|EURO STOCK|99999|EU0000000001|1.0|0.50|50000|
"""
    parsed = parse_ibkr_shortstock_text(sample_txt)
    assert "VZ" in parsed and "HTB" in parsed and "EURX" not in parsed
    assert parsed["VZ"]["fee_rate_decimal"] == pytest.approx(0.0042)
    assert parsed["VZ"]["available_shares"] == 10_000_000
    assert parsed["HTB"]["fee_rate_decimal"] == pytest.approx(0.25)

    # Exact parity test: S=100, K=100, r=0.05, q=0.0, b=0.25, T=0.5 => F = 100 * exp(-0.20*0.5)
    S, K, r, T, b_true = 100.0, 100.0, 0.05, 0.5, 0.25
    F_true = S * math.exp((r - b_true) * T)
    # C - P = exp(-rT)*(F - K)
    c_minus_p = math.exp(-r * T) * (F_true - K)
    put_mid = 12.0
    call_mid = put_mid + c_minus_p
    inferred = infer_implied_borrow_rate(
        spot=S, strike=K, call_mid=call_mid, put_mid=put_mid, risk_free_rate=r, time_to_expiration=T
    )
    assert inferred["status"] == "available"
    assert inferred["implied_borrow_rate_decimal"] == pytest.approx(b_true, abs=1e-5)

    # Provider with mocked FTP download + divergence check
    provider = IBKRBorrowRateProvider(cache_dir=tmp_path / "br")
    provider._download_ftp_text = lambda: sample_txt
    res_htb = provider.get_borrow_rate(
        "HTB", spot=S, strike=K, call_mid=call_mid, put_mid=put_mid, risk_free_rate=r, time_to_expiration=T
    )
    assert res_htb["status"] == "available"
    assert res_htb["source"] == "ibkr_ftp_usa_txt"
    assert res_htb["borrow_rate_decimal"] == pytest.approx(0.25)
    assert "borrow_rate_divergence_warning" not in res_htb["warnings"]

    # Force divergence warning when implied borrow differs > 1.5 vol pts from FTP
    res_div = provider.get_borrow_rate(
        "VZ", spot=S, strike=K, call_mid=call_mid, put_mid=put_mid, risk_free_rate=r, time_to_expiration=T
    )
    assert "borrow_rate_divergence_warning" in res_div["warnings"]


# ---------------------------------------------------------------------------
# 4. CBOE Free EOD Volatility Regime Client
# ---------------------------------------------------------------------------
def test_cboe_eod_csv_parsing_and_regime_classification(tmp_path):
    csv_vix = "DATE,OPEN,HIGH,LOW,CLOSE\n12/22/2026,15.1,16.0,14.8,15.5\n12/23/2026,15.6,17.2,15.2,24.0\n"
    latest = parse_cboe_latest_close(csv_vix)
    assert latest["date"] == "12/23/2026"
    assert latest["iso_date"] == "2026-12-23"
    assert latest["value"] == 24.0

    contango = classify_volatility_regime({"VIX": 14.0, "VIX9D": 13.0, "VIX3M": 17.0, "VVIX": 88.0, "SKEW": 135.0})
    assert contango["term_structure"] == "contango"
    assert contango["short_vol_guardrail"] == "normal"

    backwardation = classify_volatility_regime({"VIX": 26.0, "VIX9D": 29.0, "VIX3M": 23.0, "VVIX": 120.0, "SKEW": 140.0})
    assert backwardation["term_structure"] == "backwardation"
    assert backwardation["short_vol_guardrail"] == "restrict_short_vol"
    assert "vix_term_structure_backwardation" in backwardation["warnings"]


# ---------------------------------------------------------------------------
# 5. M18 Intraday 5-min RV / Bipower Variation + H-22 Guards
# ---------------------------------------------------------------------------
def test_m18_intraday_rv_bv_and_h22_iv_rank_guards():
    calc = HistoricalVolatilityCalculator()
    assert calc.calculate_iv_rank(float("nan"), pd.Series([0.2, 0.3, 0.4])) is None
    assert calc.calculate_iv_rank(True, pd.Series([0.2, 0.3, 0.4])) is None
    assert calc.calculate_iv_percentile(float("inf"), pd.Series([0.2, 0.3, 0.4])) is None

    # Build 3 days of 5-min bars with a deliberate jump on day 2
    rng = np.random.default_rng(42)
    rows = []
    idx = []
    price = 100.0
    for day_str in ("2026-12-21", "2026-12-22", "2026-12-23"):
        ts = pd.date_range(f"{day_str} 09:30", periods=40, freq="5min")
        for j, t in enumerate(ts):
            step = rng.normal(0.0, 0.0015)
            if day_str == "2026-12-22" and j == 20:
                step += -0.04  # sharp intraday jump
            price *= math.exp(step)
            rows.append({"Close": price})
            idx.append(t)
    bars = pd.DataFrame(rows, index=pd.DatetimeIndex(idx))
    res = calc.calculate_intraday_rv_bv(bars)
    assert res["status"] == "available"
    assert res["sessions_used"] == 3
    assert res["daily_realized_variance"] > res["daily_continuous_variance"]
    assert res["daily_jump_variance"] > 0.0
    assert 0.0 < res["jump_share"] < 1.0


# ---------------------------------------------------------------------------
# 6. EOD Parquet / OI History / SHA-256 Provenance Hash Chain
# ---------------------------------------------------------------------------
def test_eod_archive_parquet_oi_history_and_sha256_chain(tmp_path):
    payload = {
        "ranked": [
            {
                "ticker": "VZ",
                "expiration": "2027-02-19",
                "strike": 49.0,
                "right": "P",
                "bid": 1.20,
                "ask": 1.22,
                "implied_volatility_decimal": 0.2333,
                "delta": -0.363,
                "open_interest": 397,
                "volume": 23,
                "underlying_price": 50.855,
                "is_adjusted": False,
            }
        ]
    }
    ev1 = archive_session_evidence_store(payload, tmp_path / "wh", "20261229_155000")
    assert ev1["status"] == "completed"
    assert ev1["previous_chain_sha256"] == "GENESIS"
    assert len(ev1["chain_sha256"]) == 64
    assert Path(ev1["artifact_path"]).exists()
    assert (tmp_path / "wh" / "oi_history.jsonl").exists()

    ev2 = archive_session_evidence_store(payload, tmp_path / "wh", "20261230_155000")
    assert ev2["previous_chain_sha256"] == ev1["chain_sha256"]
    assert ev2["chain_sha256"] != ev1["chain_sha256"]
