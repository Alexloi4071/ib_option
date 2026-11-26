"""Trading context from explicit candle/event inputs, with no provider calls.

Daily indices are exchange session labels. Intraday indices denote bar starts
and must have a known timezone. Only completed NYSE regular-session bars enter
the indicators; context is advisory and never changes option probabilities.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from calculation_layer.module24_technical_direction import TechnicalDirectionAnalyzer
from data_layer.freshness import parse_timestamp

EASTERN = ZoneInfo("America/New_York")
OHLC = ["Open", "High", "Low", "Close"]


def evaluation_timestamp(value: Any = None) -> pd.Timestamp:
    parsed = parse_timestamp(value) if value is not None else datetime.now(timezone.utc)
    if parsed is None:
        raise ValueError("invalid_evaluation_time")
    return pd.Timestamp(parsed)


@lru_cache(maxsize=32)
def _schedule(start: str, end: str) -> pd.DataFrame:
    import pandas_market_calendars as calendars

    return calendars.get_calendar("NYSE").schedule(start_date=start, end_date=end)


def _numeric_candles(data: Any) -> tuple[pd.DataFrame, dict]:
    meta = {"source": str(getattr(data, "attrs", {}).get("data_source") or "Unknown"),
            "requested_at": getattr(data, "attrs", {}).get("requested_at"),
            "observed_at": getattr(data, "attrs", {}).get("observed_at"),
            "input_rows": len(data) if isinstance(data, pd.DataFrame) else 0,
            "invalid_rows": 0, "identical_duplicate_rows": 0, "conflicting_duplicate_rows": 0}
    if not isinstance(data, pd.DataFrame) or data.empty:
        return pd.DataFrame(), {**meta, "status": "unavailable", "reason": "candles_unavailable"}
    if not isinstance(data.index, pd.DatetimeIndex) or data.index.hasnans:
        return pd.DataFrame(), {**meta, "status": "unavailable", "reason": "candle_timestamps_invalid"}
    frame = data.copy(deep=True)
    frame.columns = [str(col).capitalize() for col in frame.columns]
    if not frame.columns.is_unique or any(col not in frame for col in OHLC):
        return pd.DataFrame(), {**meta, "status": "unavailable", "reason": "ohlc_columns_invalid"}
    columns = OHLC + (["Volume"] if "Volume" in frame else [])
    frame = frame[columns].apply(pd.to_numeric, errors="coerce")
    # Resolve duplicate identities before rejecting invalid values: conflicting
    # bars must never be silently reconciled by choosing a convenient row.
    duplicate_times = frame.index[frame.index.duplicated(keep=False)].unique()
    for stamp in duplicate_times:
        rows = frame.loc[[stamp]]
        if len(rows.drop_duplicates()) > 1:
            meta["conflicting_duplicate_rows"] += len(rows)
            frame = frame.drop(index=stamp)
        else:
            meta["identical_duplicate_rows"] += len(rows) - 1
    frame = frame.loc[~frame.index.duplicated(keep="first")].sort_index()
    valid = (np.isfinite(frame[columns]).all(axis=1)
             & (frame[OHLC] > 0).all(axis=1)
             & (frame["High"] >= frame[["Open", "Low", "Close"]].max(axis=1))
             & (frame["Low"] <= frame[["Open", "High", "Close"]].min(axis=1)))
    if "Volume" in frame:
        valid &= frame["Volume"] >= 0
    meta["invalid_rows"] = int((~valid).sum())
    frame = frame.loc[valid].copy()
    frame.attrs = dict(data.attrs)
    return frame, meta


def _candle_cutoff(as_of: pd.Timestamp, metadata: dict) -> pd.Timestamp:
    # If a request straddles a bar close, the bar may have been captured before
    # it was complete. Only keep bars closed when the request started.
    times = [parse_timestamp(metadata.get(key)) for key in ("requested_at", "observed_at")]
    return min([as_of, *(pd.Timestamp(value) for value in times if value is not None)])


def prepare_daily_candles(data: Any, *, evaluation_time: Any = None) -> tuple[pd.DataFrame, dict]:
    as_of = evaluation_timestamp(evaluation_time)
    frame, meta = _numeric_candles(data)
    meta.update({"evaluation_time": as_of.isoformat(), "index_semantics": "exchange_session_date",
                 "excluded_unclosed_or_non_session_rows": 0})
    if frame.empty:
        return frame, {**meta, "status": "unavailable"}
    # Daily midnight labels identify dates, even when a provider attaches UTC.
    frame.index = pd.DatetimeIndex([stamp.date() for stamp in frame.index])
    if not frame.index.is_unique:
        return frame.iloc[:0], {**meta, "status": "unavailable", "reason": "duplicate_session_dates"}
    local_day = as_of.tz_convert(EASTERN).date()
    calendar_cutoff = _candle_cutoff(as_of, meta)
    meta["calendar_data_cutoff"] = calendar_cutoff.isoformat()
    start = min(frame.index.min().date(), local_day - timedelta(days=14))
    try:
        schedule = _schedule(str(start), str(local_day))
        closed = schedule.loc[schedule["market_close"] <= calendar_cutoff]
    except Exception as exc:
        return frame.iloc[:0], {**meta, "status": "unavailable", "reason": "exchange_calendar_unavailable",
                               "error": type(exc).__name__}
    allowed = set(closed.index.date)
    mask = np.array([stamp.date() in allowed for stamp in frame.index])
    meta["excluded_unclosed_or_non_session_rows"] = int((~mask).sum())
    frame = frame.loc[mask].copy()
    latest_expected = str(closed.index[-1].date()) if len(closed) else None
    last_session = str(frame.index[-1].date()) if len(frame) else None
    meta.update({"status": "available" if len(frame) else "unavailable", "row_count": len(frame),
                 "last_session": last_session, "latest_expected_session": latest_expected,
                 "stale": bool(last_session != latest_expected), "calendar": "NYSE"})
    if not len(frame):
        meta["reason"] = "no_completed_daily_sessions"
    return frame, meta


def prepare_intraday_candles(data: Any, *, evaluation_time: Any = None,
                             bar_minutes: int = 15) -> tuple[pd.DataFrame, dict]:
    as_of = evaluation_timestamp(evaluation_time)
    frame, meta = _numeric_candles(data)
    day = as_of.tz_convert(EASTERN).date()
    meta.update({"evaluation_time": as_of.isoformat(), "session_date": str(day),
                 "bar_minutes": bar_minutes, "rth_requested": True, "calendar": "NYSE"})
    if frame.empty:
        return frame, {**meta, "status": "unavailable"}
    if frame.index.tz is None:
        declared = getattr(data, "attrs", {}).get("timezone")
        if not declared:
            return frame.iloc[:0], {**meta, "status": "unavailable", "reason": "intraday_timezone_unknown"}
        try:
            frame.index = frame.index.tz_localize(declared, ambiguous="raise", nonexistent="raise")
        except (ValueError, TypeError, KeyError):
            return frame.iloc[:0], {**meta, "status": "unavailable", "reason": "intraday_timezone_invalid"}
    frame.index = frame.index.tz_convert(EASTERN)
    try:
        schedule = _schedule(str(day), str(day))
    except Exception as exc:
        return frame.iloc[:0], {**meta, "status": "unavailable", "reason": "exchange_calendar_unavailable",
                               "error": type(exc).__name__}
    if schedule.empty:
        return frame.iloc[:0], {**meta, "status": "unavailable", "reason": "not_exchange_session"}
    opening, closing = schedule.iloc[0][["market_open", "market_close"]]
    step = pd.Timedelta(minutes=bar_minutes)
    if bar_minutes <= 0:
        raise ValueError("invalid_bar_minutes")
    bar_ends = frame.index + step
    calendar_cutoff = _candle_cutoff(as_of, meta)
    meta["calendar_data_cutoff"] = calendar_cutoff.isoformat()
    valid = ((frame.index >= opening) & (bar_ends <= closing) & (bar_ends <= calendar_cutoff)
             & ((frame.index - opening) % step == pd.Timedelta(0)))
    meta["excluded_unclosed_or_outside_session_rows"] = int((~valid).sum())
    frame = frame.loc[valid].copy()
    expected = pd.date_range(opening, min(as_of, closing) - step, freq=step).tz_convert(EASTERN)
    complete = bool(len(expected) and frame.index.equals(expected))
    meta.update({"status": "available" if len(frame) else "unavailable", "row_count": len(frame),
                 "first_bar": frame.index[0].isoformat() if len(frame) else None,
                 "last_bar": frame.index[-1].isoformat() if len(frame) else None,
                 "last_bar_closed_at": (frame.index[-1] + step).isoformat() if len(frame) else None,
                 "expected_closed_bars": len(expected), "complete_from_open": complete,
                 "is_rth": bool(opening <= as_of < closing)})
    if not len(frame):
        meta["reason"] = "no_completed_current_session_bars"
    return frame, meta


def candle_evidence(frame: pd.DataFrame, metadata: dict) -> dict:
    return {"metadata": dict(metadata), "rows": [
        {"timestamp": stamp.isoformat(), **{key: float(value) for key, value in row.items()}}
        for stamp, row in frame.iterrows()
    ]}


def frame_from_evidence(evidence: dict | None) -> pd.DataFrame:
    rows = (evidence or {}).get("rows") or []
    if not rows:
        return pd.DataFrame()
    frame = pd.DataFrame(rows).set_index("timestamp")
    # DST offsets can differ within persisted intraday inputs. Daily labels
    # have no timezone; aware rows are normalized through UTC explicitly.
    parsed = [pd.Timestamp(value) for value in frame.index]
    timezone_flags = [stamp.tzinfo is not None for stamp in parsed]
    if any(timezone_flags) and not all(timezone_flags):
        return pd.DataFrame()
    frame.index = pd.DatetimeIndex(parsed)
    if all(timezone_flags):
        frame.index = frame.index.tz_convert("UTC")
    metadata = (evidence or {}).get("metadata") or {}
    frame.attrs["data_source"] = metadata.get("source", "Unknown")
    if metadata.get("requested_at"):
        frame.attrs["requested_at"] = metadata["requested_at"]
    if metadata.get("observed_at"):
        frame.attrs["observed_at"] = metadata["observed_at"]
    return frame


def _event_context(payload: Any, ticker: str, as_of: pd.Timestamp) -> dict:
    missing = {"status": "unavailable", "reason": "earnings_calendar_unavailable",
               "other_events_complete": False}
    if not isinstance(payload, dict) or not payload.get("next_earnings_date"):
        return missing
    if str(payload.get("ticker", "")).upper() != ticker:
        return {**missing, "reason": "earnings_ticker_unverified"}
    observed = parse_timestamp(payload.get("observed_at"))
    if observed is None or pd.Timestamp(observed) > as_of:
        return {**missing, "reason": "earnings_observation_unavailable_or_after_evaluation"}
    if (as_of - pd.Timestamp(observed)).total_seconds() > 24 * 3600:
        return {**missing, "reason": "earnings_calendar_stale"}
    try:
        event_day = datetime.strptime(str(payload["next_earnings_date"]), "%Y-%m-%d").date()
    except (ValueError, TypeError):
        return {**missing, "reason": "earnings_date_invalid"}
    days = (event_day - as_of.tz_convert(EASTERN).date()).days
    if days < 0:
        return {**missing, "reason": "earnings_date_elapsed"}
    estimated = payload.get("is_estimated") is True
    return {"status": "estimated" if estimated else "provider_calendar", "date": str(event_day),
            "days_until": days, "time": str(payload.get("earnings_call_time") or "unknown"),
            "source": str(payload.get("data_source") or "Unknown"), "observed_at": observed.isoformat(),
            "officially_confirmed": payload.get("officially_confirmed") is True,
            "other_events_complete": False}


def build_trading_context(ticker: str, *, daily_data: Any = None, intraday_data: Any = None,
                          earnings: dict | None = None, current_price: Any = None,
                          current_price_observed_at: Any = None, current_price_freshness: str | None = None,
                          evaluation_time: Any = None) -> dict:
    """Return explainable direction/levels; never infer calibrated confidence."""
    ticker = ticker.upper().strip()
    as_of = evaluation_timestamp(evaluation_time)
    daily, daily_meta = prepare_daily_candles(daily_data, evaluation_time=as_of)
    intraday, intra_meta = prepare_intraday_candles(intraday_data, evaluation_time=as_of)
    try:
        spot = float(current_price)
        if not np.isfinite(spot) or spot <= 0 or isinstance(current_price, bool):
            spot = None
    except (TypeError, ValueError):
        spot = None
    observed = parse_timestamp(current_price_observed_at)
    age = (as_of - pd.Timestamp(observed)).total_seconds() if observed else None
    fresh_spot = bool(spot and age is not None and 0 <= age <= 120
                      and current_price_freshness in {"fresh", "observed_recent"})
    trend = {"status": "unavailable", "reason": "daily_candles_insufficient_or_stale"}
    levels = {"status": "unavailable"}
    if len(daily) >= 50 and not daily_meta.get("stale"):
        analysis_price = spot if fresh_spot else float(daily["Close"].iloc[-1])
        analysis = TechnicalDirectionAnalyzer().analyze_daily_trend(daily, current_price=analysis_price)
        trend = {"status": "available", **analysis.to_dict(),
                 "price_basis": "observed_quote" if fresh_spot else "last_completed_close",
                 "missing_sma_periods": [period for period in (20, 50, 99, 200)
                                         if analysis.sma.get(f"sma{period}") is None]}
        lookback = daily.tail(20)
        low, high = float(lookback["Low"].min()), float(lookback["High"].max())
        averages = [value for value in analysis.sma.values() if value is not None]
        supports = [value for value in [low, high, *averages] if value < analysis_price]
        resistances = [value for value in [low, high, *averages] if value > analysis_price]
        levels = {"status": "available", "basis": "observed_20_session_range_and_sma",
                  "sessions": len(lookback), "range_low": low, "range_high": high,
                  "nearest_support": max(supports) if supports else None,
                  "nearest_resistance": min(resistances) if resistances else None,
                  "first_session": str(lookback.index[0].date()),
                  "last_session": str(lookback.index[-1].date())}
    intraday_summary = {**intra_meta, "vwap": None, "opening_high": None, "opening_low": None}
    if len(intraday) and intra_meta.get("complete_from_open"):
        first = intraday.iloc[0]
        intraday_summary.update({"opening_high": float(first["High"]), "opening_low": float(first["Low"])})
        if "Volume" in intraday and float(intraday["Volume"].sum()) > 0:
            typical = (intraday["High"] + intraday["Low"] + intraday["Close"]) / 3
            intraday_summary["vwap"] = float((typical * intraday["Volume"]).sum() / intraday["Volume"].sum())
    entry = {"status": "unavailable", "reason": "direction_or_fresh_intraday_evidence_missing",
             "price_instrument": "underlying", "option_exit_price_available": False}
    last_bar_closed_at = parse_timestamp(intra_meta.get("last_bar_closed_at"))
    quote_after_bars = fresh_spot and last_bar_closed_at is not None and observed >= last_bar_closed_at
    if trend.get("status") == "available" and intraday_summary.get("vwap") and quote_after_bars and intra_meta.get("is_rth"):
        bullish = spot > intraday_summary["opening_high"] and spot > intraday_summary["vwap"]
        bearish = spot < intraday_summary["opening_low"] and spot < intraday_summary["vwap"]
        confirmed = (trend["trend"] == "Bullish" and bullish) or (trend["trend"] == "Bearish" and bearish)
        entry.update({"status": "conditional_observation", "direction": trend["trend"],
                      "intraday_alignment": confirmed,
                      "bullish_trigger": max(intraday_summary["opening_high"], intraday_summary["vwap"]),
                      "bearish_trigger": min(intraday_summary["opening_low"], intraday_summary["vwap"]),
                      "bullish_invalidation": intraday_summary["opening_low"],
                      "bearish_invalidation": intraday_summary["opening_high"]})
    return {"schema_version": "trading_context_v1", "ticker": ticker, "evaluation_time": as_of.isoformat(),
            "status": "available" if trend.get("status") == "available" else "partial" if len(intraday) else "unavailable",
            "advisory_only": True, "affects_option_ranking": True,
            "affects_option_candidate_scores": False, "probability_adjustment_applied": False,
            "daily": daily_meta, "technical": trend, "levels": levels, "intraday": intraday_summary,
            "entry_exit": entry, "earnings": _event_context(earnings, ticker, as_of),
            "price_context": {"price": spot, "observed_at": observed.isoformat() if observed else None,
                              "age_seconds": age, "fresh_for_entry": fresh_spot},
            "intraday_input": candle_evidence(intraday, intra_meta), "earnings_input": earnings}
