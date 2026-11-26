import numpy as np
import pandas as pd
import pytest

from calculation_layer.module24_technical_direction import (
    DailyTrendResult, IntradaySignalResult, TechnicalDirectionAnalyzer, TechnicalIndicators,
)


def test_rsi_matches_wilder_seed_and_recursive_hand_calculation():
    # Wilder's common worked example: first RSI uses 14 actual transitions.
    closes = pd.Series([44.34, 44.09, 44.15, 43.61, 44.33, 44.83, 45.10,
                        45.42, 45.84, 46.08, 45.89, 46.03, 45.61, 46.28, 46.28, 46.00])
    assert TechnicalIndicators.calculate_rsi(closes.iloc[:15]) == pytest.approx(70.4641350211)
    assert TechnicalIndicators.calculate_rsi(closes) == pytest.approx(66.2496185536)
    # Two-period seed gains/losses .5/.5, then .75/.25, then .875/.125.
    assert TechnicalIndicators.calculate_rsi(pd.Series([10, 11, 10, 11, 12]), 2) == 87.5


@pytest.mark.parametrize("values, expected", [
    (range(20, 40), 100.0), (range(40, 20, -1), 0.0), ([20] * 20, 50.0),
])
def test_rsi_one_way_and_flat_markets(values, expected):
    assert TechnicalIndicators.calculate_rsi(pd.Series(values)) == expected


def test_rsi_does_not_smooth_across_missing_prices():
    values = pd.Series(range(30), dtype=float)
    values.iloc[20] = np.nan
    assert TechnicalIndicators.calculate_rsi(values) is None


def test_adx_uses_wilder_smoothing_instead_of_a_rolling_average():
    # Period 2: DX = 0, 60, 100/9, 700/17. Seed ADX=30, then
    # (30+100/9)/2, then the mean of that result and 700/17.
    result = TechnicalIndicators.calculate_adx(
        pd.Series([10, 12, 11, 14, 13, 15]),
        pd.Series([8, 9, 7, 10, 8, 11]),
        pd.Series([9, 11, 8, 13, 9, 14]), period=2,
    )
    assert result == pytest.approx(30.8660130719)


def test_missing_long_averages_and_zero_momentum_do_not_invent_a_downtrend():
    frame = pd.DataFrame({"Open": [100.] * 60, "High": [101.] * 60,
                          "Low": [99.] * 60, "Close": [100.] * 60})
    result = TechnicalDirectionAnalyzer().analyze_daily_trend(frame)
    assert result.score == 0 and result.trend == "Neutral"
    assert result.rsi == 50 and result.macd["histogram"] == 0 and result.adx == 0
    assert "above_sma200" not in result.price_vs_sma
    assert not any("之下" in signal for signal in result.signals)
    assert result.to_dict()["adx"] == 0


def test_zero_indicators_remain_visible_in_daily_and_intraday_results():
    daily = DailyTrendResult("Neutral", rsi=0, adx=0, macd={"histogram": 0}).to_dict()
    intraday = IntradaySignalResult("Hold", rsi=0, stochastic={"k": 0, "d": 0}).to_dict()
    assert daily["rsi"] == 0 and daily["macd"]["histogram"] == 0
    assert intraday["rsi"] == 0 and intraday["stochastic"] == {"k": 0, "d": 0}


def test_zero_rsi_is_scored_as_oversold_instead_of_ignored():
    frame = pd.DataFrame({"Open": [100.] * 60, "High": [101.] * 60,
                          "Low": [99.] * 60, "Close": [100.] * 60})
    result = TechnicalDirectionAnalyzer().analyze_daily_trend(frame, finviz_rsi=0)
    assert result.score == 15
    assert any("超賣" in signal for signal in result.signals)
