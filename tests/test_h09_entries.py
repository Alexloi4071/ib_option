"""H-09 regression tests: manual call/put, finviz statements shell, dark-pool ratio window."""

from data_layer.dark_pool_analyzer import DarkPoolAnalyzer
from data_layer.finviz_scraper import FinvizScraper
from main import OptionsAnalysisSystem


def test_h09_manual_analysis_call_prices_as_call_not_put():
    system = OptionsAnalysisSystem(use_ibkr=False)
    manual_data = {
        "stock_price": 120.0,
        "strike": 100.0,
        "expiration": "2027-07-16",
        "option_type": "C",
        "premium": 22.0,
        "iv": 30.0,
    }
    res = system.run_manual_analysis("AAPL", manual_data)
    assert res is not None
    bs = system.analysis_results["module15_black_scholes"]
    # Deep ITM Call (S=120, K=100) must have intrinsic value ~20, never Put intrinsic 0.
    assert bs["intrinsic_value"] == 20.0
    assert bs["option_price"] >= 20.0


def test_h09_finviz_statements_shell_reports_unavailable():
    from types import SimpleNamespace

    scraper = object.__new__(FinvizScraper)
    scraper._rate_limit = lambda: None
    scraper._is_in_block_cooldown = lambda: False
    scraper._detect_block = lambda _resp: False
    scraper.headers = {}
    scraper.connection_config = SimpleNamespace(timeout=1)
    scraper.session = SimpleNamespace(
        get=lambda *_a, **_kw: SimpleNamespace(
            content=b"<html><body></body></html>",
            raise_for_status=lambda: None,
        )
    )
    result = scraper._fetch_financial_statements_uncached("AAPL")
    assert result["status"] == "unavailable"
    assert result["income_statement"] is None
    assert result["balance_sheet"] is None
    assert result["cash_flow"] is None


def test_h09_dark_pool_validates_ratio_bounds_and_warns_missing_window():
    analyzer = DarkPoolAnalyzer()
    bad = analyzer.analyze({"ticker": "AAPL", "dp_ratio": 150.0, "data_quality": "complete"})
    assert bad.signal_type == "unavailable"
    assert bad.confidence is None

    no_window = analyzer.analyze({"ticker": "AAPL", "dp_ratio": 40.0, "data_quality": "complete"})
    assert any("window_seconds" in w for w in no_window.warnings)
