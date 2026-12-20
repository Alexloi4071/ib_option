import math
from types import SimpleNamespace

from calculation_layer.module63_feature_store import RecommendationFeatureStore
from data_layer.ibkr_client import IBKRClient, normalize_ibkr_model_iv_to_percent
from output_layer.option_snapshot_store import OptionSnapshotStore


def test_a1_ibkr_official_decimal_volatility_ticks_and_sentinels():
    # Official IBKR TWS API: Tick 104/106/411 and modelGreeks.impliedVol are ALWAYS decimal.
    assert math.isclose(normalize_ibkr_model_iv_to_percent(0.205), 20.5, abs_tol=1e-9)
    assert math.isclose(normalize_ibkr_model_iv_to_percent(1.08), 108.0, abs_tol=1e-9)
    assert normalize_ibkr_model_iv_to_percent(-1.0) is None
    assert normalize_ibkr_model_iv_to_percent(-2.0) is None
    assert normalize_ibkr_model_iv_to_percent(float("nan")) is None
    assert normalize_ibkr_model_iv_to_percent(1.7976931348623157e308) is None


def test_a1_dividend_yield_respects_explicit_dividend_rate_unit():
    # yfinance $1.00/sh on $100 stock -> 0.01 (NOT 1.0 = 100%!)
    y_ratio = OptionSnapshotStore._resolve_dividend_yield_ratio({
        "dividend_rate": 1.0,
        "dividend_rate_unit": "annual_per_share",
        "current_price": 100.0,
    })
    assert math.isclose(y_ratio, 0.01, abs_tol=1e-9)

    # Finviz 0.85% -> 0.0085 (NOT 0.85 = 85%!)
    f_ratio = OptionSnapshotStore._resolve_dividend_yield_ratio({
        "dividend_rate": 0.85,
        "dividend_rate_unit": "percent",
    })
    assert math.isclose(f_ratio, 0.0085, abs_tol=1e-9)

    # Unknown unit fails closed as None instead of guessing abs > 1.0
    assert OptionSnapshotStore._resolve_dividend_yield_ratio({"dividend_rate": 1.2}) is None


def test_a1_module63_reads_option_chain_source_for_quote_provenance():
    rec = RecommendationFeatureStore().build_record(
        ticker="AAPL",
        raw_data={"ticker": "AAPL", "option_chain_source": "IBKR_OPRA"},
        calculation_results={},
    )
    assert rec["tags"]["quote_provenance"] == "IBKR_OPRA"


def test_a1_mark_price_rejects_negative_sentinel_and_no_fake_quote_observed_at():
    client = object.__new__(IBKRClient)
    client._current_market_data_type = 1
    client._smart_component_maps = {}
    client._option_contract_terms_cache = {}
    client.is_rth = lambda: True
    client._assess_option_data_quality = lambda *_args, **_kwargs: "good"
    client._exchange_provenance_fields = lambda *_args, **_kwargs: {}
    client._option_quote_conditions = lambda *_args, **_kwargs: {}
    ticker = SimpleNamespace(
        bid=2.0, ask=2.2, last=2.1, markPrice=-1.0,
        volume=100, callOpenInterest=500, putOpenInterest=None,
        bidSize=5, askSize=5, time=None,
        modelGreeks=SimpleNamespace(
            impliedVol=1.05, delta=0.5, gamma=0.04, theta=-0.05, vega=0.12,
            optPrice=2.1, undPrice=100.0, pvDividend=0.0,
        ),
    )
    contract = SimpleNamespace(
        symbol="AAPL", strike=100.0, right="C", conId=12345,
        localSymbol="AAPL  270115C00100000", tradingClass="AAPL",
        currency="USD", multiplier="100", lastTradeDateOrContractMonth="20270115",
    )
    client.ib = SimpleNamespace(ticker=lambda _c: ticker)
    snap = client._convert_ticker_to_option_snapshot(contract, "AAPL", "2027-01-15")
    assert snap["mark_price"] is None
    assert snap["quote_observed_at"] is None
    assert snap["quote_timestamp_status"] == "timestamp_unavailable"
    assert math.isclose(snap["implied_volatility_percent"], 105.0, abs_tol=1e-9)
