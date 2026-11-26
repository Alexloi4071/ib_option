from copy import deepcopy

import numpy as np
import pandas as pd
import pandas_market_calendars as calendars
import pytest

from calculation_layer.trading_context import (
    build_trading_context, candle_evidence, frame_from_evidence,
    prepare_daily_candles, prepare_intraday_candles,
)


AS_OF = "2026-11-17T15:07:00+00:00"


def daily_frame(end="2026-11-16", count=200):
    index = calendars.get_calendar("NYSE").schedule(start_date="2025-08-01", end_date=end).index[-count:]
    close = np.linspace(80., 105., len(index))
    frame = pd.DataFrame({"Open": close, "High": close + 1, "Low": close - 1,
                          "Close": close, "Volume": 1000.}, index=index)
    frame.attrs["data_source"] = "IBKR"
    return frame


def intraday_frame():
    index = pd.date_range("2026-11-17 09:15", periods=6, freq="15min", tz="America/New_York")
    return pd.DataFrame({"Open": [99, 100, 102, 500, 600, 700],
                         "High": [101, 102, 104, 501, 601, 701],
                         "Low": [98, 98, 100, 499, 599, 699],
                         "Close": [100, 100, 102, 500, 600, 700],
                         "Volume": [50, 10, 30, 9000, 9000, 9000]}, index=index)


def test_incomplete_daily_and_holiday_bars_cannot_change_technical_or_volatility_inputs():
    baseline = daily_frame()
    contaminated = pd.concat([baseline, pd.DataFrame({"Open": [500, 600, 700],
        "High": [501, 601, 701], "Low": [499, 599, 699], "Close": [500, 600, 700], "Volume": 1},
        index=pd.to_datetime(["2026-11-17", "2026-11-18", "2026-11-15"]))])
    frame, meta = prepare_daily_candles(contaminated, evaluation_time=AS_OF)
    pd.testing.assert_frame_equal(frame, baseline, check_freq=False)
    assert meta["excluded_unclosed_or_non_session_rows"] == 3
    assert meta["last_session"] == "2026-11-16" and meta["stale"] is False


def test_daily_session_labels_keep_their_dates_even_when_provider_attaches_utc():
    daily = daily_frame()
    daily.index = daily.index.tz_localize("UTC")
    frame, meta = prepare_daily_candles(daily, evaluation_time=AS_OF)
    assert len(frame) == 200 and meta["last_session"] == "2026-11-16"


def test_partial_daily_bar_fetched_before_close_stays_excluded_after_close():
    daily = daily_frame(end="2026-11-17")
    daily.attrs["observed_at"] = "2026-11-17T20:00:00+00:00"  # 15:00 ET, before the close.
    frame, meta = prepare_daily_candles(daily, evaluation_time="2026-11-17T22:00:00+00:00")
    assert meta["calendar_data_cutoff"] == "2026-11-17T20:00:00+00:00"
    assert meta["last_session"] == "2026-11-16"
    assert "2026-11-17" not in {str(stamp.date()) for stamp in frame.index}


def test_conflicting_duplicates_and_invalid_ohlc_are_excluded_without_mutation():
    daily = daily_frame(count=60)
    conflict = daily.iloc[[-1]].copy()
    conflict["High"] += 2
    daily = pd.concat([daily, daily.iloc[[0]], conflict])
    daily.iloc[5, daily.columns.get_loc("High")] = 1
    before = daily.copy(deep=True)
    frame, meta = prepare_daily_candles(daily, evaluation_time=AS_OF)
    pd.testing.assert_frame_equal(daily, before)
    assert meta["conflicting_duplicate_rows"] == 2
    assert meta["identical_duplicate_rows"] == 1 and meta["invalid_rows"] == 1
    assert meta["stale"] is True and len(frame) == 58


def test_vwap_uses_only_closed_rth_bars_with_independent_weighted_price():
    context = build_trading_context("NVDA", daily_data=daily_frame(), intraday_data=intraday_frame(),
        current_price=108, current_price_observed_at="2026-11-17T15:06:00+00:00",
        current_price_freshness="observed_recent", evaluation_time=AS_OF)
    assert context["technical"]["trend"] == "Bullish"
    # Typical prices 100 and 102 weighted by volume 10 and 30.
    assert context["intraday"]["vwap"] == pytest.approx(101.5)
    assert context["intraday"]["row_count"] == 2
    assert context["intraday"]["opening_high"] == 102
    assert context["intraday"]["opening_low"] == 98
    assert context["entry_exit"]["intraday_alignment"] is True
    assert context["entry_exit"]["bullish_trigger"] == 102
    assert context["entry_exit"]["bullish_invalidation"] == 98
    assert context["entry_exit"]["option_exit_price_available"] is False
    assert context["affects_option_ranking"] is True and context["probability_adjustment_applied"] is False


def test_no_opening_bars_means_no_session_vwap_or_complete_opening_range():
    context = build_trading_context("NVDA", daily_data=daily_frame(),
        intraday_data=intraday_frame().iloc[2:], evaluation_time=AS_OF)
    assert context["intraday"]["row_count"] == 1
    assert context["intraday"]["complete_from_open"] is False
    assert context["intraday"]["vwap"] is None and context["intraday"]["opening_high"] is None
    assert context["entry_exit"]["status"] == "unavailable"


def test_intraday_request_crossing_bar_close_does_not_publish_the_partial_bar():
    intraday = intraday_frame()
    intraday.attrs.update({"requested_at": "2026-11-17T14:59:58+00:00",
                           "observed_at": "2026-11-17T15:00:01+00:00"})
    output, meta = prepare_intraday_candles(intraday, evaluation_time=AS_OF)
    assert list(output.index) == [pd.Timestamp("2026-11-17T09:30:00-05:00")]
    assert meta["last_bar_closed_at"] == "2026-11-17T09:45:00-05:00"
    assert meta["calendar_data_cutoff"] == "2026-11-17T14:59:58+00:00"
    assert meta["complete_from_open"] is False


def test_quote_before_bar_close_cannot_confirm_entry_even_if_recent():
    context = build_trading_context("NVDA", daily_data=daily_frame(), intraday_data=intraday_frame(),
        current_price=108, current_price_observed_at="2026-11-17T14:59:59+00:00",
        current_price_freshness="observed_recent", evaluation_time="2026-11-17T15:00:15+00:00")
    assert context["intraday"]["complete_from_open"] is True
    assert context["entry_exit"]["status"] == "unavailable"


def test_timezone_unknown_is_not_assumed_to_be_eastern():
    frame = intraday_frame()
    frame.index = frame.index.tz_localize(None)
    output, meta = prepare_intraday_candles(frame, evaluation_time=AS_OF)
    assert output.empty and meta["reason"] == "intraday_timezone_unknown"


def test_exchange_early_close_and_holiday_are_respected():
    frame = intraday_frame().iloc[:2].copy()
    frame.index = pd.DatetimeIndex(["2026-11-27T12:45:00-05:00", "2026-11-27T13:00:00-05:00"])
    output, meta = prepare_intraday_candles(frame, evaluation_time="2026-11-27T18:01:00+00:00")
    assert len(output) == 1 and output.index[0].hour == 12
    assert meta["is_rth"] is False
    output, meta = prepare_intraday_candles(frame, evaluation_time="2026-11-26T18:01:00+00:00")
    assert output.empty and meta["reason"] == "not_exchange_session"


@pytest.mark.parametrize("price_time, freshness", [
    ("2026-11-17T15:08:00+00:00", "observed_recent"),
    ("2026-11-17T14:58:00+00:00", "observed_recent"),
    ("2026-11-17T15:06:00+00:00", "unknown"),
])
def test_unknown_stale_and_future_quotes_never_produce_entry_confirmation(price_time, freshness):
    context = build_trading_context("NVDA", daily_data=daily_frame(), intraday_data=intraday_frame(),
        current_price=108, current_price_observed_at=price_time,
        current_price_freshness=freshness, evaluation_time=AS_OF)
    assert context["entry_exit"]["status"] == "unavailable"
    assert context["technical"]["price_basis"] == "last_completed_close"


def test_old_daily_inputs_do_not_become_current_direction():
    context = build_trading_context("NVDA", daily_data=daily_frame(end="2026-11-13"), evaluation_time=AS_OF)
    assert context["technical"]["status"] == "unavailable" and context["daily"]["stale"] is True


def test_saved_inputs_replay_identically_without_provider_calls():
    original = daily_frame()
    frame, meta = prepare_daily_candles(original, evaluation_time=AS_OF)
    saved = candle_evidence(frame, meta)
    replayed = frame_from_evidence(saved)
    context = build_trading_context("NVDA", daily_data=original, evaluation_time=AS_OF)
    assert build_trading_context("NVDA", daily_data=replayed, evaluation_time=AS_OF) == context
    assert len(saved["rows"]) == 200


def test_events_keep_estimates_and_missing_provenance_separate():
    event = {"ticker": "NVDA", "next_earnings_date": "2026-11-18", "earnings_call_time": "amc",
             "data_source": "estimated", "is_estimated": True, "observed_at": "2026-11-17T15:00:00+00:00"}
    context = build_trading_context("NVDA", earnings=event, evaluation_time=AS_OF)
    assert context["earnings"]["status"] == "estimated"
    assert context["earnings"]["officially_confirmed"] is False
    for changes in ({"ticker": "AAPL"}, {"observed_at": "2026-11-18T00:00:00+00:00"},
                    {"observed_at": None}, {"next_earnings_date": "2026-11-16"}):
        assert build_trading_context("NVDA", earnings={**event, **changes},
                                     evaluation_time=AS_OF)["earnings"]["status"] == "unavailable"
