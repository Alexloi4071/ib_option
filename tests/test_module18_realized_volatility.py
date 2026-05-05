import pandas as pd

from calculation_layer.module18_historical_volatility import HistoricalVolatilityCalculator
from output_layer.report_generator import ReportGenerator


def _build_sample_ohlc_frame() -> pd.DataFrame:
    dates = pd.date_range("2026-01-02", periods=40, freq="B")
    close_prices = pd.Series(
        [
            100.0,
            101.2,
            100.8,
            102.0,
            103.4,
            102.9,
            104.1,
            105.0,
            104.6,
            106.3,
            107.1,
            106.4,
            107.8,
            108.6,
            109.9,
            109.1,
            110.4,
            111.2,
            110.7,
            112.6,
            113.0,
            112.2,
            113.9,
            114.8,
            115.6,
            114.9,
            116.3,
            117.5,
            116.8,
            118.7,
            119.3,
            118.4,
            120.1,
            121.4,
            120.9,
            122.5,
            123.4,
            122.8,
            124.6,
            125.2,
        ],
        index=dates,
    )
    open_prices = close_prices.shift(1).fillna(close_prices.iloc[0] * 0.995)
    high_prices = pd.concat([open_prices, close_prices], axis=1).max(axis=1) * 1.012
    low_prices = pd.concat([open_prices, close_prices], axis=1).min(axis=1) * 0.988
    return pd.DataFrame(
        {
            "Open": open_prices,
            "High": high_prices,
            "Low": low_prices,
            "Close": close_prices,
        },
        index=dates,
    )


def test_calculate_hv_includes_multiple_realized_volatility_estimators_for_ohlc():
    calculator = HistoricalVolatilityCalculator()

    result = calculator.calculate_hv(_build_sample_ohlc_frame(), window=30).to_dict()
    estimators = result["realized_volatility_estimators"]

    assert result["input_type"] == "ohlc"
    assert result["primary_estimator"] == "close_to_close"
    for estimator_name in [
        "close_to_close",
        "parkinson",
        "garman_klass",
        "rogers_satchell",
        "yang_zhang",
    ]:
        assert estimator_name in estimators
        assert estimators[estimator_name]["historical_volatility"] > 0


def test_calculate_hv_keeps_close_only_mode_backward_compatible():
    calculator = HistoricalVolatilityCalculator()
    close_series = _build_sample_ohlc_frame()["Close"]

    result = calculator.calculate_hv(close_series, window=30).to_dict()

    assert result["input_type"] == "close_only"
    assert result["historical_volatility"] > 0
    assert "close_to_close" in result["realized_volatility_estimators"]
    assert "parkinson" not in result["realized_volatility_estimators"]


def test_report_generator_appends_realized_volatility_estimator_section(tmp_path):
    calculator = HistoricalVolatilityCalculator()
    hv_result = calculator.calculate_hv(_build_sample_ohlc_frame(), window=30).to_dict()
    generator = ReportGenerator(output_dir=str(tmp_path))

    text = generator._format_module18_historical_volatility(
        {
            "hv_results": {30: hv_result},
            "iv_hv_comparison": {
                "iv_hv_ratio": 1.05,
                "assessment": "neutral",
                "recommendation": "hold",
            },
        }
    )

    assert "Realized volatility estimators (30d):" in text
    assert "Yang-Zhang" in text
