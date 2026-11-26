import pandas as pd

from calculation_layer.volatility_data_policy import (
    historical_iv_metadata,
    history_for_dynamic_iv_thresholds,
    is_observed_option_iv_history,
    supports_iv_rank,
)


def test_hv_proxy_cannot_support_iv_rank_or_dynamic_historical_thresholds():
    series = pd.Series([0.20] * 252)
    details = {
        "mode": "hv_proxy",
        "source": "yfinance_historical_price_hv30_proxy",
        "supports_iv_rank": False,
    }
    series.attrs["historical_iv_details"] = details

    resolved = historical_iv_metadata(series)

    assert resolved == details
    assert not is_observed_option_iv_history(resolved)
    assert not supports_iv_rank(series, resolved)
    assert history_for_dynamic_iv_thresholds(series, resolved) is None


def test_observed_option_iv_history_requires_explicit_rank_support_and_200_points():
    series = pd.Series([0.20] * 252)
    details = {
        "mode": "local_observed_iv",
        "source": "local_report_history_atm_iv",
        "supports_iv_rank": True,
    }
    series.attrs["historical_iv_details"] = details

    assert is_observed_option_iv_history(historical_iv_metadata(series))
    assert supports_iv_rank(series, details)
    assert history_for_dynamic_iv_thresholds(series, details) is series
    assert not supports_iv_rank(series.iloc[:199], details)
    assert not supports_iv_rank(series, {**details, "supports_iv_rank": False})


def test_explicit_history_metadata_takes_precedence_over_series_attributes():
    series = pd.Series([0.20] * 252)
    series.attrs["historical_iv_details"] = {"mode": "hv_proxy"}

    assert historical_iv_metadata(series, {"mode": "local_observed_iv"}) == {
        "mode": "local_observed_iv"
    }
