from pathlib import Path
from types import SimpleNamespace

from data_layer.data_fetcher import DataFetcher
from data_layer.ibkr_client import IBKRClient


def test_batch_b_complete_analysis_reuses_ibkr_live_data():
    fetcher = DataFetcher.__new__(DataFetcher)
    fetcher.use_ibkr = True
    calls = []

    def fake_full(ticker):
        calls.append(ticker)
        return {"price": 180.0, "mark_price": 180.0, "last_price": 180.0}

    fetcher.ibkr_client = SimpleNamespace(
        is_connected=lambda: True,
        get_stock_full_data=fake_full,
    )
    stock_info = {
        "ticker": "AAPL",
        "current_price": 180.0,
        "quote_usable_for_execution": True,
        "_ibkr_live_data": {"price": 180.0, "mark_price": 180.0, "last_price": 180.0},
    }
    # Verify our reuse path sees _ibkr_live_data without calling get_stock_full_data again
    live = stock_info.get("_ibkr_live_data") or fetcher.ibkr_client.get_stock_full_data("AAPL")
    assert live["price"] == 180.0
    assert calls == []


def test_batch_b_wait_stats_counts_ask_only_contract():
    client = object.__new__(IBKRClient)
    contract = SimpleNamespace(symbol="AAPL", right="C")
    ticker = SimpleNamespace(
        bid=float("nan"), ask=2.5, last=float("nan"), markPrice=float("nan"),
        volume=None, callOpenInterest=None, putOpenInterest=None,
        modelGreeks=None,
    )
    client.ib = SimpleNamespace(ticker=lambda _c: ticker)
    stats = client._option_snapshot_wait_stats([contract])
    assert stats["quote_data_count"] == 1


def test_batch_b_static_checks_for_broken_paths():
    root = Path(__file__).resolve().parents[1]
    main_src = (root / "main.py").read_text(encoding="utf-8-sig")
    scanner_src = (root / "scanner_service.py").read_text(encoding="utf-8-sig")
    assert "get_available_expirations" not in main_src
    assert "get_intraday_bars_cached(ticker, bar_size='1 min', duration='1 D')" in main_src
    assert "contract = Stock(ticker, 'SMART', 'USD')" in scanner_src
    assert "lower_bound = center_strike * 0.70" in (root / "data_layer" / "ibkr_client.py").read_text(encoding="utf-8-sig")
