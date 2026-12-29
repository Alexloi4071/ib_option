"""Rank precomputed strategy candidates across tickers without provider calls."""
import math
from collections import Counter
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Iterable, List

from calculation_layer.entry_exit_timing import STRATEGY_DIRECTIONS, evaluate_entry_exit_timing
from utils.option_contract_terms import resolve_contract_multiplier
from calculation_layer.expected_value_engine import ExpectedValueEngine
from calculation_layer.ibkr_quote_quality import assess_ibkr_quote, normalize_open_interest_provenance
from calculation_layer.module18_historical_volatility import HistoricalVolatilityCalculator
from calculation_layer.module42_volatility_forecast import VolatilityForecastEnsemble
from calculation_layer.volatility_units import decimal_vol, percent_field_to_decimal
from data_layer.freshness import parse_timestamp
from data_layer.data_policy import option_chain_rows
from calculation_layer.trading_context import (
    build_trading_context, candle_evidence, evaluation_timestamp,
    frame_from_evidence, prepare_daily_candles,
)


_EXPECTED_VALUE_ENGINE = ExpectedValueEngine()

_PROVIDER_EVIDENCE_WARNINGS = {
    "exchange_provenance_missing",
    "open_interest_not_fresh",
    "quote_condition_unverified",
}

# These are project heuristics shared with Module 22, not universal numeric
# rules prescribed by the books. User references are applied only when an
# explicit preference is provided; a prior example at .30 is not a default.
from utils.scoring_weights import load_scoring_weights as _load_scoring_weights

_STRATEGY_DELTA_PROFILES: Dict[str, Dict[str, float]] = {
    k: {fk: float(fv) for fk, fv in v.items()}
    for k, v in _load_scoring_weights()["delta_profiles"].items()
}


def _strategy_delta_profile(strategy: Any) -> Dict[str, float]:
    normalized = str(strategy or "").strip().lower()
    return dict(_STRATEGY_DELTA_PROFILES.get(normalized, {
        "ideal_min": 0.30, "ideal_max": 0.60,
        "workable_min": 0.20, "workable_max": 0.75,
    }))


def _canonical_expiry(value: Any) -> str:
    text = str(value or '').strip()
    for fmt in ('%Y-%m-%d', '%Y/%m/%d', '%Y%m%d'):
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return text


def _forecast_key(ticker: Any, expiry: Any) -> str:
    """Return the only key used to join a forecast to an option chain."""
    return f"{str(ticker or '').upper().strip()}:{_canonical_expiry(expiry)}"


def _extract_chain_iv(payload: Dict[str, Any], current_price: Any = None) -> tuple[float | None, Dict[str, Any]]:
    """Select an explicitly sourced ATM IV from one expiry snapshot.

    The ranker may use realized volatility when no option IV is present, but it
    never turns an arbitrary strike or a quote midpoint into an IV anchor.
    """
    target = _safe_float(current_price)
    if target is None or target <= 0:
        return None, {
            "status": "unavailable",
            "reason": "underlying_price_unavailable_for_atm_selection",
        }
    candidates: List[tuple[float, float, str, Any]] = []
    for side in ("calls", "puts"):
        for contract in option_chain_rows(payload.get(side)):
            if not isinstance(contract, dict):
                continue
            iv = decimal_vol(contract.get("implied_volatility_decimal"))
            if iv is None:
                iv = decimal_vol(contract.get("implied_volatility", contract.get("impliedVolatility")))
            if iv is None:
                iv = percent_field_to_decimal(contract.get("implied_volatility_percent"))
            if iv is None:
                continue
            strike = _safe_float(contract.get("strike"))
            if strike is None:
                continue
            distance = abs(strike - target)
            source = _safe_text(
                contract.get("iv_source_effective")
                or contract.get("iv_source")
                or payload.get("data_source")
                or payload.get("source")
            )
            candidates.append((distance, iv, source or "option_chain_iv", strike))
    if not candidates:
        return None, {"status": "unavailable", "reason": "option_iv_unavailable"}
    candidates.sort(key=lambda item: (item[0], item[1]))
    distance, iv, source, strike = candidates[0]
    return iv, {
        "status": "available",
        "source": source,
        "field": "implied_volatility",
        "strike": strike,
        "distance_to_underlying": round(distance, 8),
    }


def build_forecast_contexts(
    fetcher: Any,
    snapshot_result: Dict[str, Any],
    tickers: Iterable[str],
    expirations: Iterable[str],
    *,
    current_prices: Dict[str, float] | None = None,
    daily_days: int = 200,
    evaluation_time: Any = None,
) -> Dict[str, Any]:
    """Build Module 42 contexts with ticker/expiry provenance.

    Cross-ticker ranking is deliberately provider-agnostic, so this helper is
    the one place where daily OHLCV is converted into Module 18/42 input. A
    missing daily series or option IV is reported as unavailable; no value is
    copied from another ticker or expiry.
    """
    snapshots = (snapshot_result or {}).get("snapshots") or {}
    contexts: Dict[str, Dict[str, Any]] = {}
    errors: List[Dict[str, Any]] = []
    daily_by_ticker: Dict[str, Any] = {}
    daily_inputs: Dict[str, Any] = {}
    daily_errors: Dict[str, str] = {}
    valuation_time = evaluation_timestamp(evaluation_time)
    requested_keys = [
        _forecast_key(ticker, expiry)
        for ticker in dict.fromkeys(str(item).upper() for item in (tickers or []) if item)
        for expiry in dict.fromkeys(_canonical_expiry(item) for item in (expirations or []) if item)
    ]
    hv_calculator = HistoricalVolatilityCalculator()
    for key in requested_keys:
        ticker, _, expiry = key.partition(":")
        payload = snapshots.get(key)
        if not isinstance(payload, dict):
            contexts[key] = {
                "status": "unavailable",
                "ticker": ticker,
                "expiration": expiry,
                "forecast_horizon_days": _days_to_expiration(expiry, now=evaluation_time),
                "model_name": "volatility_forecast_ensemble",
                "reason": "option_snapshot_unavailable",
                "provenance": {"key": key, "source": "cross_ticker_ranker"},
            }
            continue
        horizon = _days_to_expiration(expiry, now=evaluation_time)
        if horizon is None or horizon <= 0:
            contexts[key] = {
                "status": "unavailable",
                "ticker": ticker,
                "expiration": expiry,
                "forecast_horizon_days": horizon,
                "model_name": "volatility_forecast_ensemble",
                "reason": "invalid_forecast_horizon",
                "provenance": {"key": key, "source": "cross_ticker_ranker"},
            }
            continue

        get_daily_candles = getattr(fetcher, "get_daily_candles", None)
        if not callable(get_daily_candles):
            contexts[key] = {
                "status": "unavailable",
                "ticker": ticker,
                "expiration": expiry,
                "forecast_horizon_days": horizon,
                "model_name": "volatility_forecast_ensemble",
                "reason": "daily_candles_provider_unavailable",
                "provenance": {"key": key, "source": "cross_ticker_ranker"},
            }
            continue

        try:
            if ticker in daily_errors:
                raise ValueError(daily_errors[ticker])
            if ticker not in daily_by_ticker:
                raw_daily = get_daily_candles(ticker, days=int(daily_days))
                # Older callers/tests omit an evaluation clock and provide a
                # synthetic series. Preserve the provider series for the
                # volatility helper in that case; production runners pass an
                # explicit clock and receive the completed-session filter.
                if evaluation_time is None:
                    daily = raw_daily.copy(deep=True) if hasattr(raw_daily, "copy") else raw_daily
                    daily_meta = {
                        "source": str(getattr(raw_daily, "attrs", {}).get("data_source") or "Unknown"),
                        "status": "available" if daily is not None and len(daily) else "unavailable",
                        "row_count": len(daily) if daily is not None else 0,
                        "stale": False,
                        "evaluation_time": None,
                    }
                else:
                    daily, daily_meta = prepare_daily_candles(raw_daily, evaluation_time=valuation_time)
                daily_by_ticker[ticker] = daily
                daily_inputs[ticker] = candle_evidence(daily, daily_meta)
            daily = daily_by_ticker[ticker]
            if (daily_inputs[ticker].get("metadata") or {}).get("stale"):
                daily_errors[ticker] = "daily_candles_stale"
                raise ValueError(daily_errors[ticker])
            if daily is None or getattr(daily, "empty", False) or len(daily) < 3:
                daily_errors[ticker] = "daily_candles_insufficient"
                raise ValueError(daily_errors[ticker])
            hv_window = min(30, len(daily))
            module18 = hv_calculator.calculate_hv(daily, window=hv_window).to_dict()
            current_iv, iv_provenance = _extract_chain_iv(
                payload, (current_prices or {}).get(ticker)
            )
            forecast = VolatilityForecastEnsemble(forecast_horizon_days=horizon).forecast(
                current_iv=current_iv,
                module18=module18,
            )
            forecast.update({
                "ticker": ticker,
                "expiration": expiry,
                "provenance": {
                    "key": key,
                    "source": (
                        "daily_ohlcv_plus_option_chain_iv"
                        if iv_provenance.get("status") == "available"
                        else "daily_ohlcv"
                    ),
                    "daily_candles": "fetcher.get_daily_candles",
                    "daily_points": len(daily),
                    "daily_input_reference": f"forecast_context.daily_inputs.{ticker}",
                    "module18_window_days": hv_window,
                    "option_iv": iv_provenance,
                },
            })
            contexts[key] = forecast
        except Exception as exc:
            errors.append({"key": key, "error": f"{type(exc).__name__}: {exc}"})
            if ticker not in daily_by_ticker and ticker not in daily_errors:
                daily_errors[ticker] = str(exc)
            contexts[key] = {
                "status": "unavailable",
                "ticker": ticker,
                "expiration": expiry,
                "forecast_horizon_days": horizon,
                "model_name": "volatility_forecast_ensemble",
                "reason": "forecast_build_failed",
                "error": f"{type(exc).__name__}: {exc}",
                "provenance": {"key": key, "source": "cross_ticker_ranker"},
            }
    available = sum(1 for item in contexts.values() if item.get("status") == "available")
    return {
        "contexts": contexts,
        "requested_count": len(requested_keys),
        "available_count": available,
        "unavailable_count": len(requested_keys) - available,
        "coverage_pct": round((available / len(requested_keys) * 100.0) if requested_keys else 0.0, 2),
        "status": "available" if available == len(requested_keys) and requested_keys else "partial" if available else "unavailable",
        "errors": errors,
        "evaluation_time": valuation_time.isoformat(),
        "daily_inputs": daily_inputs,
        "read_only": True,
    }


def collect_trading_context_inputs(
    fetcher: Any, tickers: Iterable[str], *, evaluation_time: Any = None,
) -> Dict[str, Any]:
    """Collect intraday/event evidence once before fixing the scan clock."""
    historical = evaluation_time is not None and abs((
        evaluation_timestamp() - evaluation_timestamp(evaluation_time)
    ).total_seconds()) > 300
    inputs = {}
    for ticker in dict.fromkeys(str(item).upper() for item in tickers if item):
        counts = {"daily": 0, "intraday": 0, "earnings": 0}
        errors = []
        intraday = earnings = None
        if not historical:
            for name, method, kwargs in (
                ("intraday", "get_intraday_bars_cached", {"bar_size": "15 mins", "duration": "1 D"}),
                ("earnings", "get_earnings_calendar", {}),
            ):
                provider = getattr(fetcher, method, None)
                if not callable(provider):
                    continue
                counts[name] += 1
                try:
                    payload = provider(ticker, **kwargs)
                    if name == "intraday":
                        intraday = payload
                        if hasattr(intraday, "attrs"):
                            intraday = intraday.copy(deep=True)
                            intraday.attrs.setdefault("data_source", "IBKR")
                    else:
                        earnings = payload
                except Exception as exc:
                    errors.append({"input": name, "error": f"{type(exc).__name__}: {exc}"})
        inputs[ticker] = {"intraday": intraday, "earnings": earnings, "input_fetch_calls": counts,
                          "fetch_errors": errors, "historical_provider_requests_skipped": historical}
    any_provider_request = any(
        bool((payload.get("input_fetch_calls") or {}).get("intraday")
             or (payload.get("input_fetch_calls") or {}).get("earnings"))
        for payload in inputs.values()
    )
    resolved_evaluation_time = (
        evaluation_timestamp(evaluation_time).isoformat()
        if historical else evaluation_timestamp().isoformat() if any_provider_request else None
    )
    return {"inputs": inputs, "evaluation_time": resolved_evaluation_time,
            "historical_provider_requests_skipped": historical}


def build_trading_contexts(
    tickers: Iterable[str], forecast_result: Dict[str, Any], input_result: Dict[str, Any], *,
    current_prices: Dict[str, float] | None = None,
    current_price_observed_at_by_ticker: Dict[str, str] | None = None,
    current_price_freshness_by_ticker: Dict[str, str] | None = None,
) -> Dict[str, Any]:
    """Build advisory contexts from saved shared daily and one-shot inputs."""
    contexts = {}
    evaluation_time = input_result.get("evaluation_time")
    ticker_inputs = input_result.get("inputs") or {}
    for ticker in dict.fromkeys(str(item).upper() for item in tickers if item):
        daily_input = (forecast_result.get("daily_inputs") or {}).get(ticker) or {}
        captured = ticker_inputs.get(ticker) or {}
        intraday = captured.get("intraday")
        earnings = captured.get("earnings")
        context = build_trading_context(
            ticker, daily_data=frame_from_evidence(daily_input), intraday_data=intraday,
            earnings=earnings, current_price=(current_prices or {}).get(ticker),
            current_price_observed_at=(current_price_observed_at_by_ticker or {}).get(ticker),
            current_price_freshness=(current_price_freshness_by_ticker or {}).get(ticker),
            evaluation_time=evaluation_time,
        )
        context.update({"daily_input_reference": f"forecast_context.daily_inputs.{ticker}",
                        "input_fetch_calls": captured.get("input_fetch_calls") or {"daily": 0, "intraday": 0, "earnings": 0},
                        "daily_reused_from_forecast": bool(daily_input),
                        "historical_provider_requests_skipped": captured.get("historical_provider_requests_skipped", False),
                        "fetch_errors": captured.get("fetch_errors") or []})
        # Unavailable/empty results are evidence too. Integrated quality probes
        # reuse the attempted result instead of retrying at other bar sizes.
        context["intraday"]["fetch_attempted"] = bool((captured.get("input_fetch_calls") or {}).get("intraday"))
        context["intraday"]["selected_bar_size"] = "15 mins"
        contexts[ticker] = context
    return contexts


def _normalize_forecast_contexts(value: Any) -> Dict[str, Dict[str, Any]]:
    """Accept either the context map or the auditable helper payload."""
    if not isinstance(value, dict):
        return {}
    contexts = value.get("contexts") if isinstance(value.get("contexts"), dict) else value
    normalized: Dict[str, Dict[str, Any]] = {}
    for key, context in contexts.items():
        if not isinstance(context, dict):
            continue
        normalized[_forecast_key(*str(key).split(":", 1)) if ":" in str(key) else str(key)] = context
    return normalized

def normalize_screening_results(results: Iterable[Any], *, source: str = "external") -> Dict[str, Any]:
    """Normalize provider screening rows into unique symbols with provenance."""
    tickers: List[str] = []
    rows: List[Dict[str, Any]] = []
    for item in results or []:
        symbol = item if isinstance(item, str) else (item.get("ticker") or item.get("symbol")) if isinstance(item, dict) else None
        if not symbol:
            continue
        ticker = str(symbol).upper().strip()
        if not ticker or ticker in tickers:
            continue
        tickers.append(ticker)
        rows.append({"ticker": ticker, "screening_source": source, "screening_row": item if isinstance(item, dict) else {"symbol": ticker}})
    return {"tickers": tickers, "rows": rows, "source": source, "count": len(tickers), "read_only": True}

def collect_expiry_snapshots(
    fetcher: Any,
    tickers: Iterable[str],
    expirations: Iterable[str],
    *,
    current_prices: Dict[str, float] | None = None,
    include_all_strikes: bool = True,
    snapshot_checkpoint_callback: Callable[[Dict[str, Any]], None] | None = None,
) -> Dict[str, Any]:
    """Fetch each ticker/expiry snapshot once and return an auditable payload.

    The ranking workflow is a strike-selection workflow, so its default scope
    is the complete strike list reported by IBKR.  The flag remains explicit
    for callers that intentionally want a bounded research scan.  The chosen
    scope is returned in the artifact; consumers must not infer full-chain
    coverage merely because a snapshot was successful.
    """
    snapshots: Dict[str, Any] = {}
    fetch_counts: Dict[str, int] = {}
    errors: List[Dict[str, Any]] = []
    for ticker in dict.fromkeys(str(t).upper() for t in (tickers or []) if t):
        for expiry in dict.fromkeys(_canonical_expiry(e) for e in (expirations or []) if e):
            key = f"{ticker}:{expiry}"
            if key in snapshots:
                continue
            try:
                current_price = (current_prices or {}).get(ticker)
                # Passing an explicit stock_info object prevents DataFetcher
                # from silently starting Finnhub/Alpha Vantage/Finviz basic
                # info lookups when IBKR has no underlying snapshot price.
                payload = fetcher.get_option_chain(
                    ticker, expiry, current_price=current_price,
                    stock_info={'current_price': current_price or 0},
                    allow_fallback_to_secondary=False,
                    include_all_strikes=bool(include_all_strikes),
                )
                snapshots[key] = payload
            except Exception as exc:
                errors.append({'key': key, 'ticker': ticker, 'expiration': expiry, 'error': str(exc)})
            fetch_counts[key] = 1
            # Persist already received evidence before the next provider call.
            # A storage failure must stop the workflow, not masquerade as a
            # provider failure or trigger another fetch for the same key.
            if snapshot_checkpoint_callback is not None:
                snapshot_checkpoint_callback({
                    'snapshots': dict(snapshots),
                    'fetch_counts': dict(fetch_counts),
                    'fetch_errors': list(errors),
                    'snapshot_count': len(snapshots),
                    'requested_count': len(fetch_counts),
                    'last_completed_key': key,
                })
    return {
        "snapshots": snapshots,
        "fetch_counts": fetch_counts,
        "fetch_errors": errors,
        "snapshot_count": len(snapshots),
        "requested_count": len(fetch_counts),
        "read_only": True,
        "strike_scan": {
            "requested_scope": "all_listed" if include_all_strikes else "near_spot_or_bounded",
            "include_all_strikes": bool(include_all_strikes),
            "provider": "fetcher.get_option_chain",
        },
    }

def _safe_float(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _safe_text(value: Any, default: str | None = None) -> str | None:
    if value is None:
        return default
    if isinstance(value, (int, float)):
        try:
            if not math.isfinite(float(value)):
                return default
        except (TypeError, ValueError):
            return default
    text = str(value).strip()
    return default if text.lower() in {"", "nan", "none", "nat"} else text


def _safe_bool(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    item = getattr(value, "item", None)
    if callable(item):
        try:
            normalized = item()
        except (TypeError, ValueError):
            return None
        return normalized if isinstance(normalized, bool) else None
    return None


def _has_scalar_value(value: Any) -> bool:
    """Return whether a provider scalar is present and finite."""
    if value is None:
        return False
    if isinstance(value, str):
        return _safe_text(value) is not None
    if isinstance(value, bool):
        return True
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError, OverflowError):
        # Non-numeric contract metadata (for example a deliverable string) is
        # still meaningful; pandas-style missing scalars are not.
        return not str(value).strip().lower() in {"", "nan", "none", "nat", "<na>"}


def _parse_timestamp(value: Any) -> datetime | None:
    text = _safe_text(value)
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def _underlying_provenance(
    contract: Dict[str, Any],
    payload: Dict[str, Any],
    *,
    stock_price: float | None,
    stock_source: str | None,
    stock_freshness: str | None,
    stock_observed_at: str | None = None,
) -> Dict[str, Any]:
    """Keep stock quote and option-model underlyings auditable and separate."""
    model_price = _safe_float(contract.get("underlying_price", contract.get("undPrice")))
    model_source = _safe_text(contract.get("underlying_price_source"))
    model_captured = _safe_text(contract.get("underlying_price_captured_at"))
    stock_observed = _safe_text(
        stock_observed_at
        or contract.get("current_price_observed_at")
        or contract.get("stock_quote_observed_at")
        or payload.get("stock_quote_observed_at")
        or payload.get("underlying_quote_observed_at")
    )
    model_observed = _safe_text(
        contract.get('greeks_observed_at') or model_captured
        or contract.get("quote_observed_at")
        or contract.get("observed_at")
    )
    if stock_price is not None and model_price is not None and stock_price > 0:
        absolute_difference = model_price - stock_price
        difference_pct = absolute_difference / stock_price * 100.0
    else:
        absolute_difference = None
        difference_pct = None
    stock_dt = _parse_timestamp(stock_observed)
    model_dt = _parse_timestamp(model_observed)
    timestamp_delta = abs((model_dt - stock_dt).total_seconds()) if stock_dt and model_dt else None
    if model_price is None:
        status = "stock_quote_only" if stock_price is not None else "unavailable"
    elif stock_price is None:
        status = "option_model_only"
    elif timestamp_delta is None:
        status = "mixed_snapshot_time_unknown"
    elif timestamp_delta > 60:
        status = "mixed_snapshot_time_over_60s"
    elif difference_pct is not None and abs(difference_pct) > 0.25:
        status = "price_mismatch_over_0.25pct"
    else:
        status = "same_window_small_difference"
    return {
        "stock_quote_price": stock_price,
        "stock_quote_source": stock_source,
        "stock_quote_freshness": stock_freshness,
        "stock_quote_observed_at": stock_observed,
        "option_model_underlying_price": model_price,
        "option_model_underlying_source": model_source,
        "option_model_underlying_captured_at": model_captured,
        "option_model_underlying_observed_at": model_observed,
        "option_model_underlying_timestamp_status": (
            _safe_text(contract.get('underlying_price_timestamp_status'))
            or 'provider_computation_time_unverified'
        ),
        "model_quote_synchronization_verified": False,
        "underlying_price_used_for_ev": stock_price,
        "underlying_price_difference": round(absolute_difference, 8) if absolute_difference is not None else None,
        "underlying_price_difference_pct": round(difference_pct, 8) if difference_pct is not None else None,
        "underlying_timestamp_delta_seconds": round(timestamp_delta, 3) if timestamp_delta is not None else None,
        "underlying_price_provenance_status": status,
        "underlying_price_provenance_warning": (
            "stock_and_option_model_underlying_are_different_snapshots"
            if status in {"mixed_snapshot_time_unknown", "mixed_snapshot_time_over_60s", "price_mismatch_over_0.25pct"}
            else None
        ),
    }


def _summarize_underlying_price_lineage(candidates: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    """Summarize the stock prices actually used by candidate calculations.

    The pre-chain stock snapshot and the per-contract stock monitor can be
    observed at different moments.  Keep both lineages explicit so a report
    cannot make a small, valid intraminute refresh look like a calculation
    contradiction.
    """
    grouped: Dict[str, Dict[str, Any]] = {}
    for row in candidates or []:
        if not isinstance(row, dict):
            continue
        ticker = _safe_text(row.get("ticker"), "") or ""
        expiration = _canonical_expiry(row.get("expiration"))
        if not ticker or not expiration:
            continue
        key = f"{ticker.upper()}:{expiration}"
        item = grouped.setdefault(key, {
            "ticker": ticker.upper(),
            "expiration": expiration,
            "candidate_row_count": 0,
            "calculation_prices": {},
            "option_model_underlyings": {},
            "provenance_status_counts": {},
        })
        item["candidate_row_count"] += 1

        price = _safe_float(row.get("underlying_price_used_for_ev"))
        if price is None:
            price = _safe_float(row.get("stock_quote_price"))
        if price is None:
            price = _safe_float(row.get("current_price"))
        source = _safe_text(row.get("stock_quote_source") or row.get("current_price_source"), "unknown")
        observed_at = _safe_text(row.get("stock_quote_observed_at") or row.get("current_price_observed_at"), "unavailable")
        signature = f"{price!r}|{source}|{observed_at}"
        entry = item["calculation_prices"].setdefault(signature, {
            "price": round(price, 8) if price is not None else None,
            "source": source or "unknown",
            "observed_at": observed_at or "unavailable",
            "row_count": 0,
        })
        entry["row_count"] += 1

        model_price = _safe_float(row.get("option_model_underlying_price"))
        if model_price is not None:
            model_source = _safe_text(row.get("option_model_underlying_source"), "unknown")
            model_observed = _safe_text(
                row.get("option_model_underlying_observed_at")
                or row.get("option_model_underlying_captured_at"),
                "unavailable",
            )
            model_signature = f"{model_price!r}|{model_source}|{model_observed}"
            model_entry = item["option_model_underlyings"].setdefault(model_signature, {
                "price": round(model_price, 8),
                "source": model_source or "unknown",
                "observed_at": model_observed or "unavailable",
                "row_count": 0,
            })
            model_entry["row_count"] += 1

        provenance = _safe_text(row.get("underlying_price_provenance_status"), "unknown") or "unknown"
        item["provenance_status_counts"][provenance] = (
            item["provenance_status_counts"].get(provenance, 0) + 1
        )

    for item in grouped.values():
        item["calculation_prices"] = sorted(
            item["calculation_prices"].values(),
            key=lambda value: (-int(value.get("row_count", 0)), str(value.get("observed_at") or "")),
        )
        item["option_model_underlyings"] = sorted(
            item["option_model_underlyings"].values(),
            key=lambda value: (-int(value.get("row_count", 0)), str(value.get("observed_at") or "")),
        )
    return dict(sorted(grouped.items()))


def _contract_identity(
    contract: Dict[str, Any], *, ticker: str, expiry: str, right: str
) -> Dict[str, Any]:
    """Return stable broker identity fields for replay and reconciliation."""
    existing = contract.get("contract_identity")
    identity = dict(existing) if isinstance(existing, dict) else {}
    for name, value in (
        ("conId", contract.get("conId", contract.get("con_id"))),
        ("localSymbol", contract.get("localSymbol", contract.get("local_symbol"))),
        ("tradingClass", contract.get("tradingClass", contract.get("trading_class"))),
        ("currency", contract.get("currency")),
    ):
        if identity.get(name) in (None, "") and value not in (None, ""):
            identity[name] = value
    multiplier, multiplier_status = resolve_contract_multiplier(contract)
    identity["multiplier"] = multiplier if multiplier_status == "valid" else None
    identity["multiplier_status"] = multiplier_status
    for name, value in (
        ("ticker", ticker),
        ("expiration", expiry),
        ("strike", contract.get("strike")),
        ("right", contract.get("right") or right),
    ):
        if identity.get(name) in (None, "") and value not in (None, ""):
            identity[name] = value
    return identity


def _contract_identity_gaps(identity: Dict[str, Any], *, expected_right: str) -> List[str]:
    """List missing or inconsistent fields required for a selected contract."""
    gaps = []
    con_id = _safe_float(identity.get("conId"))
    strike = _safe_float(identity.get("strike"))
    multiplier = _safe_float(identity.get("multiplier"))
    if con_id is None or con_id <= 0:
        gaps.append("contract_identity_missing_con_id")
    if str(identity.get("right") or "").upper() != expected_right:
        gaps.append("contract_identity_missing_or_mismatched_right")
    if strike is None or strike <= 0:
        gaps.append("contract_identity_missing_strike")
    if not str(identity.get("expiration") or "").strip():
        gaps.append("contract_identity_missing_expiration")
    if multiplier is None or multiplier <= 0:
        gaps.append("contract_identity_missing_multiplier")
    if not str(identity.get("currency") or "").strip():
        gaps.append("contract_identity_missing_currency")
    return gaps


def _expected_value_diagnostics(row: Dict[str, Any]) -> Dict[str, Any]:
    """Explain why a ranking row does or does not have an EV overlay.

    The scanner never fabricates an expected value from incomplete chain data.
    This diagnostic keeps missing inputs visible so a quality score cannot be
    mistaken for expected profit.
    """
    # The scanner's canonical EV is contractual. Diagnostic overlay EV is
    # intentionally excluded from this execution-coverage view.
    execution_gate = row.get("expected_value_execution_gate")
    if isinstance(execution_gate, dict) and str(execution_gate.get("status") or "").lower() != "ready":
        return {
            "status": "unavailable",
            "missing_inputs": list(execution_gate.get("missing_inputs") or []),
            "reason": execution_gate.get("reason") or "execution_quality_gate",
            "scope": "execution_eligible_only",
        }
    if row.get("execution_blocked") is True:
        return {
            "status": "unavailable",
            "missing_inputs": ["execution_quality_gate"],
            "reason": "execution_quality_gate",
            "scope": "execution_eligible_only",
        }
    raw_ev = row.get("contractual_expected_value_per_contract")
    if raw_ev is None:
        raw_ev = row.get("expected_value_per_contract")
    if raw_ev is None:
        raw_ev = row.get("expected_value")
    if _safe_float(raw_ev) is not None:
        return {"status": "available", "missing_inputs": [], "reason": None}

    existing = row.get("expected_value_diagnostics")
    if isinstance(existing, dict) and str(existing.get("status") or "").lower() == "unavailable":
        return {
            "status": "unavailable",
            "missing_inputs": list(existing.get("missing_inputs") or []),
            "reason": existing.get("reason") or "missing_required_inputs",
        }

    missing: List[str] = []
    current_price = row.get("current_price", row.get("underlying_price"))
    if _safe_float(current_price) is None or _safe_float(current_price) <= 0:
        missing.append("current_price")
    if _safe_float(row.get("strike")) is None:
        missing.append("strike")
    premium = row.get("entry_premium")
    if _safe_float(premium) is None:
        bid, ask = _safe_float(row.get("bid")), _safe_float(row.get("ask"))
        if bid is None and ask is None:
            missing.append("entry_premium")
    expiry = row.get("expiration")
    if _days_to_expiration(expiry) is None:
        if _safe_float(row.get("days_to_expiration")) is None:
            missing.append("days_to_expiration")
    volatility = row.get("annualized_volatility")
    if _safe_float(volatility) is None:
        volatility = row.get("implied_volatility_decimal")
    if _safe_float(volatility) is None:
        volatility = row.get("implied_volatility")
    if _safe_float(volatility) is None:
        missing.append("annualized_volatility")
    if not missing:
        missing.append("expected_value_model_output")
    reason = "missing_required_inputs" if "expected_value_model_output" not in missing else "model_not_run"
    return {"status": "unavailable", "missing_inputs": missing, "reason": reason}


def _expected_value_coverage(candidates: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    rows = [row for row in candidates or [] if isinstance(row, dict)]
    diagnostics = [_expected_value_diagnostics(row) for row in rows]
    missing_counts: Counter[str] = Counter(
        item for diagnostic in diagnostics
        for item in diagnostic.get("missing_inputs", [])
    )
    reason_counts: Counter[str] = Counter(
        str(diagnostic.get("reason") or "unknown")
        for diagnostic in diagnostics
        if diagnostic.get("status") != "available"
    )
    available = sum(1 for item in diagnostics if item.get("status") == "available")
    return {
        "candidate_count": len(rows),
        "available_count": available,
        "unavailable_count": len(rows) - available,
        "coverage_pct": round((available / len(rows) * 100.0) if rows else 0.0, 2),
        "missing_input_counts": dict(sorted(missing_counts.items())),
        "reason_counts": dict(sorted(reason_counts.items())),
        "status": "available" if available == len(rows) and rows else "partial" if available else "unavailable",
    }


def _summarize_execution_quality(candidates: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    """Summarize execution blockers and provider-evidence warnings separately."""
    rows = [row for row in candidates or [] if isinstance(row, dict)]
    blocked_count = 0
    eligible_count = 0
    provider_evidence_only_count = 0
    other_blocked_count = 0
    unclassified_blocked_count = 0
    blocker_counts: Counter[str] = Counter()
    provider_warning_counts: Counter[str] = Counter()
    blocker_combinations: Counter[str] = Counter()
    by_strategy: Dict[str, Dict[str, Any]] = {}

    for row in rows:
        strategy = str(row.get("strategy") or "unknown").strip().lower()
        reasons = {
            str(reason).strip()
            for reason in row.get("execution_block_reasons") or []
            if str(reason).strip()
        }
        # Older saved rows may have been produced before the provider-evidence
        # downgrade.  Normalize those rows for reporting without changing the
        # source snapshot values.
        effective_reasons = reasons - _PROVIDER_EVIDENCE_WARNINGS
        execution_blocked = bool(row.get("execution_blocked", False))
        # A legacy provider-only block becomes reviewable. An unexplained block
        # stays blocked because missing reasons do not prove execution quality.
        blocked = execution_blocked and (not reasons or bool(effective_reasons))
        bucket = by_strategy.setdefault(strategy, {
            "candidate_count": 0,
            "review_candidate_count": 0,
            "diagnostic_only_count": 0,
            "provider_evidence_only_blocked_count": 0,
            "other_blocked_count": 0,
            "unclassified_blocked_count": 0,
            "blocker_counts": Counter(),
            "provider_warning_counts": Counter(),
        })
        bucket["candidate_count"] += 1
        raw_warnings = row.get("quote_quality_warnings") or []
        if isinstance(raw_warnings, str):
            raw_warnings = [raw_warnings]
        provider_warnings = (reasons | {str(item).strip() for item in raw_warnings if str(item).strip()}) & _PROVIDER_EVIDENCE_WARNINGS
        for warning in provider_warnings:
            provider_warning_counts[warning] += 1
            bucket["provider_warning_counts"][warning] += 1
        if execution_blocked and reasons and not effective_reasons:
            provider_evidence_only_count += 1
            bucket["provider_evidence_only_blocked_count"] += 1

        if not blocked:
            eligible_count += 1
            bucket["review_candidate_count"] += 1
            continue

        blocked_count += 1
        bucket["diagnostic_only_count"] += 1
        if not effective_reasons:
            unclassified_blocked_count += 1
            bucket["unclassified_blocked_count"] += 1
            blocker_combinations["unclassified_execution_block"] += 1
            continue

        for reason in effective_reasons:
            blocker_counts[reason] += 1
            bucket["blocker_counts"][reason] += 1
        combination = "|".join(sorted(effective_reasons))
        blocker_combinations[combination] += 1
        other_blocked_count += 1
        bucket["other_blocked_count"] += 1

    normalized_by_strategy = {
        strategy: {
            **values,
            "blocker_counts": dict(sorted(values["blocker_counts"].items())),
            "provider_warning_counts": dict(sorted(values["provider_warning_counts"].items())),
        }
        for strategy, values in sorted(by_strategy.items())
    }
    return {
        "candidate_count": len(rows),
        "review_candidate_count": eligible_count,
        "diagnostic_only_count": blocked_count,
        "blocker_counts": dict(sorted(blocker_counts.items())),
        "provider_evidence_warning_counts": dict(sorted(provider_warning_counts.items())),
        "blocker_counts_by_strategy": {
            strategy: values["blocker_counts"]
            for strategy, values in normalized_by_strategy.items()
        },
        "blocker_combinations": dict(sorted(blocker_combinations.items())),
        "provider_evidence_only_blocked_count": provider_evidence_only_count,
        "other_blocked_count": other_blocked_count,
        "unclassified_blocked_count": unclassified_blocked_count,
        "counterfactual_review_candidate_count_after_removing_provider_evidence_gates": (
            eligible_count + provider_evidence_only_count
        ),
        "counterfactual_is_diagnostic_only": True,
        "by_strategy": normalized_by_strategy,
    }


def _days_to_expiration(expiry: str, *, now: Any = None) -> int | None:
    try:
        expiry_date = datetime.strptime(str(expiry), "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None
    reference_time = parse_timestamp(now) or datetime.now(timezone.utc)
    return (expiry_date - reference_time.date()).days


def _has_provenance(value: Any) -> bool:
    normalized = str(value or '').strip().lower()
    return normalized not in {'', 'none', 'unknown', 'unavailable', 'default', 'nan'}


def _volatility_input(contract: Dict[str, Any], row: Dict[str, Any]) -> tuple[float | None, str | None, Dict[str, Any] | None]:
    """Select forecast volatility first, then an explicitly sourced IV.

    An option-chain row must never receive the EV engine's internal fallback
    volatility.  The selected value and its source are retained on the row so
    a later audit can distinguish forecast input from IV fallback.
    """
    forecast = contract.get('volatility_forecast')
    if not isinstance(forecast, dict):
        forecast = row.get('volatility_forecast')
    if isinstance(forecast, dict):
        forecast_status = str(forecast.get('status') or 'available').lower()
        forecast_value = decimal_vol(forecast.get('forecast_volatility'))
        forecast_source = forecast.get('model_name') or forecast.get('source')
        if forecast_status == 'available' and forecast_value is not None and _has_provenance(forecast_source):
            return forecast_value, 'forecast', forecast

    forecast_value = decimal_vol(contract.get('forecast_volatility') or row.get('forecast_volatility'))
    forecast_source = contract.get('forecast_volatility_source') or row.get('forecast_volatility_source')
    if forecast_value is not None and _has_provenance(forecast_source):
        return forecast_value, 'forecast', {
            'status': 'available',
            'forecast_volatility': forecast_value,
            'model_name': str(forecast_source),
        }

    iv_source = row.get('iv_source') or contract.get('iv_source')
    if _has_provenance(iv_source):
        iv_decimal = decimal_vol(contract.get('implied_volatility_decimal'))
        if iv_decimal is None:
            iv_decimal = decimal_vol(contract.get('implied_volatility', contract.get('impliedVolatility')))
        if iv_decimal is None:
            iv_decimal = percent_field_to_decimal(contract.get('implied_volatility_percent'))
        if iv_decimal is not None:
            return iv_decimal, 'iv_fallback', None

    return None, None, None


def _entry_price_validation(row: Dict[str, Any], *, strategy: str | None = None) -> Dict[str, Any]:
    """Validate the strategy's actual entry quote against immediate intrinsic value."""
    normalized_strategy = str(strategy or row.get('strategy') or '').strip().lower()
    current_price = _safe_float(row.get('current_price', row.get('underlying_price')))
    strike = _safe_float(row.get('strike'))
    premium = _safe_float(row.get('entry_premium'))
    if (
        normalized_strategy not in {'long_call', 'long_put', 'short_call', 'short_put'}
        or current_price is None or current_price <= 0
        or strike is None or strike <= 0
        or premium is None or premium < 0
    ):
        return {
            'intrinsic_value_per_share': None,
            'entry_price_below_intrinsic': None,
            'price_validation_status': 'unavailable',
            'price_validation_reason': 'missing strategy, spot, strike, or entry premium',
        }

    is_call = normalized_strategy.endswith('call')
    intrinsic = max(current_price - strike, 0.0) if is_call else max(strike - current_price, 0.0)
    below_intrinsic = premium + 0.0002 < intrinsic
    if below_intrinsic:
        side = 'ask' if normalized_strategy.startswith('long_') else 'bid'
        reason = (
            f'entry-side {side} {premium:.4f} is below current intrinsic value '
            f'{intrinsic:.4f}; model EV withheld'
        )
    else:
        reason = 'entry quote is at or above current intrinsic value'
    return {
        'intrinsic_value_per_share': round(intrinsic, 6),
        'entry_price_below_intrinsic': below_intrinsic,
        'price_validation_status': 'invalid' if below_intrinsic else 'valid',
        'price_validation_reason': reason,
    }


def _expected_value_gate(
    row: Dict[str, Any],
    volatility: float | None,
    volatility_source: str | None,
    *,
    include_execution_quality: bool = True,
    require_greeks: bool = True,
) -> Dict[str, Any]:
    """Return explicit input/gate diagnostics before invoking the EV model."""
    missing: List[str] = []
    current_price = _safe_float(row.get('current_price', row.get('underlying_price')))
    strike = _safe_float(row.get('strike'))
    premium = _safe_float(row.get('entry_premium'))
    dte = _safe_float(row.get('days_to_expiration'))
    multiplier = _safe_float(row.get('multiplier'))
    if current_price is None or current_price <= 0:
        missing.append('current_price')
    if strike is None or strike <= 0:
        missing.append('strike')
    if premium is None or premium < 0:
        missing.append('entry_premium')
    price_validation = _entry_price_validation(row)
    if (
        row.get('entry_price_below_intrinsic') is True
        or price_validation.get('entry_price_below_intrinsic') is True
    ):
        missing.append('entry_price_below_intrinsic')
    if dte is None or dte <= 0:
        missing.append('days_to_expiration')
    if volatility is None or volatility <= 0:
        missing.append('annualized_volatility')
    if multiplier is None or multiplier <= 0:
        missing.append('contract_multiplier')
    if str(row.get('currency') or '').upper() != 'USD':
        missing.append('usd_contract')
    bid = _safe_float(row.get('bid'))
    ask = _safe_float(row.get('ask'))
    if bid is None or ask is None or bid <= 0 or ask <= 0 or ask < bid:
        missing.append('executable_two_sided_quote')
    if include_execution_quality and row.get('execution_blocked') is True:
        missing.append('execution_quality_gate')
    if not _has_provenance(row.get('iv_source')) and volatility_source != 'forecast':
        missing.append('iv_provenance')
    if require_greeks and not _has_provenance(row.get('greeks_source')):
        missing.append('greeks_provenance')
    # EV is a forecast overlay, not an IV fallback calculation.  Retaining an
    # IV-derived volatility on the row is useful for diagnostics, but it must
    # not become expected-profit evidence when no forecast model supplied it.
    if volatility_source != 'forecast':
        missing.append('forecast_volatility')
    missing_required = [item for item in missing if item != 'execution_quality_gate']
    return {
        'status': 'ready' if not missing else 'unavailable',
        'missing_inputs': sorted(dict.fromkeys(missing)),
        'reason': None if not missing else (
            'execution_quality_gate'
            if 'execution_quality_gate' in missing
            else 'missing_required_inputs'
        ),
        'volatility_source': volatility_source,
    }


def _apply_expected_value(row: Dict[str, Any], contract: Dict[str, Any], *, strategy: str) -> Dict[str, Any]:
    """Run EV in two explicit scopes: diagnostic model and execution eligible.

    Quote-condition/OI freshness can block an order while the numerical inputs
    are still useful for an auditable model estimate.  The diagnostic result is
    never promoted to an execution recommendation; callers can use
    ``expected_value_execution_gate`` and ``expected_value_scope`` to keep the
    two claims separate.
    """
    volatility, volatility_source, volatility_forecast = _volatility_input(contract, row)
    execution_gate = _expected_value_gate(
        row, volatility, volatility_source,
        include_execution_quality=True,
        require_greeks=True,
    )
    diagnostic_gate = _expected_value_gate(
        row, volatility, volatility_source,
        include_execution_quality=False,
        # Delta/Greeks improve the directional tilt but are not required for
        # the deterministic contractual payoff calculation.  Missing Greeks
        # remain visible in ranking components and execution diagnostics.
        require_greeks=False,
    )
    row['annualized_volatility'] = volatility
    row['annualized_volatility_source'] = volatility_source
    row['volatility_input_source'] = volatility_source
    row['expected_value_input_gate'] = execution_gate
    row['expected_value_execution_gate'] = execution_gate
    row['diagnostic_expected_value_input_gate'] = diagnostic_gate
    if diagnostic_gate['status'] != 'ready':
        return {
            'status': 'unavailable',
            'missing_inputs': execution_gate['missing_inputs'],
            'reason': execution_gate['reason'],
            'scope': 'execution_eligible_only',
            'diagnostic_status': 'unavailable',
            'diagnostic_missing_inputs': diagnostic_gate['missing_inputs'],
            'diagnostic_reason': diagnostic_gate['reason'],
        }

    current_price = float(row['current_price'])
    strike = float(row['strike'])
    premium = float(row['entry_premium'])
    dte = int(row['days_to_expiration'])
    option_type = 'call' if str(strategy).lower().endswith('call') else 'put'
    # A strategy's call/put side does not establish a market-direction view.
    # Direction is assessed once at the shared ticker/expiry level.  The
    # diagnostic EV below therefore uses the neutral baseline as well.
    direction_bias = 'neutral'
    delta = _safe_float(row.get('delta'))
    realized_pct = _safe_float(row.get('realized_volatility_pct'))
    implied_pct = _safe_float(row.get('implied_volatility_percent'))
    if implied_pct is None and volatility is not None:
        implied_pct = volatility * 100.0
    iv_hv_ratio = (
        implied_pct / realized_pct
        if implied_pct is not None and realized_pct is not None and realized_pct > 0
        else None
    )
    common_kwargs = dict(
        current_price=current_price,
        strike=strike,
        premium=premium,
        option_type=option_type,
        strategy_type=strategy,
        days_to_expiration=dte,
        annualized_volatility=float(volatility),
        direction_bias=direction_bias,
        direction_strength=None,
        target_price=None,
        contract_multiplier=int(float(row['multiplier'])),
        iv_hv_ratio=iv_hv_ratio,
        surface_dislocation_percent_points=_safe_float(
            contract.get('surface_dislocation_percent_points')
            or row.get('surface_dislocation_percent_points')
        ),
        event_volatility_context=(
            contract.get('event_volatility_context')
            if isinstance(contract.get('event_volatility_context'), dict)
            else row.get('event_volatility_context')
        ),
        volatility_forecast=volatility_forecast,
        term_structure_context=(
            contract.get('term_structure_context')
            if isinstance(contract.get('term_structure_context'), dict)
            else row.get('term_structure_context')
        ),
        time_basis='calendar_days',
        risk_free_rate=float(
            contract.get('risk_free_rate')
            if contract.get('risk_free_rate') is not None
            else (row.get('risk_free_rate') if row.get('risk_free_rate') is not None else 0.0)
        ),
        dividend_yield=float(
            contract.get('dividend_yield')
            if contract.get('dividend_yield') is not None
            else (row.get('dividend_yield') if row.get('dividend_yield') is not None else 0.0)
        ),
        borrow_rate=float(
            contract.get('borrow_rate')
            if contract.get('borrow_rate') is not None
            else (
                contract.get('borrow_rate_decimal')
                if contract.get('borrow_rate_decimal') is not None
                else (
                    row.get('borrow_rate')
                    if row.get('borrow_rate') is not None
                    else (row.get('borrow_rate_decimal') or 0.0)
                )
            )
        ),
        implied_rnd=(
            contract.get('implied_rnd')
            if isinstance(contract.get('implied_rnd'), dict)
            else row.get('implied_rnd')
        ),
    )
    diagnostic_result = _EXPECTED_VALUE_ENGINE.evaluate_option_trade(**common_kwargs)
    contractual_result = _EXPECTED_VALUE_ENGINE.evaluate_option_trade(
        **common_kwargs,
        contractual_only=True,
    )
    if diagnostic_result.get('status') != 'available' or contractual_result.get('status') != 'available':
        model_reason = (
            contractual_result.get('reason') or diagnostic_result.get('reason')
            or 'expected_value_model_unavailable'
        )
        return {
            'status': 'unavailable',
            'missing_inputs': [],
            'reason': execution_gate.get('reason') or model_reason,
            'scope': 'execution_eligible_only',
            'diagnostic_status': 'unavailable',
            'diagnostic_missing_inputs': [],
            'diagnostic_reason': model_reason,
        }

    diagnostic_ev = _safe_float(diagnostic_result.get('expected_value_per_contract'))
    contractual_ev = _safe_float(contractual_result.get('contractual_expected_value_per_contract'))
    if contractual_ev is None:
        contractual_ev = _safe_float(contractual_result.get('expected_value_per_contract'))
    execution_ready = execution_gate.get('status') == 'ready'
    row.update({
        # Canonical ranking fields contain only the shared contractual EV.
        'expected_value': contractual_ev if execution_ready else None,
        'expected_value_per_contract': contractual_ev if execution_ready else None,
        'contractual_expected_value_per_contract': contractual_ev if execution_ready else None,
        'contractual_ev_verified': bool(execution_ready and contractual_ev is not None),
        'expected_value_score': _safe_float(contractual_result.get('score')),
        'expected_value_model': _safe_text(contractual_result.get('model_name')),
        'expected_value_model_version': _safe_text(contractual_result.get('model_version')),
        'probability_of_profit': _safe_float(contractual_result.get('probability_of_profit')),
        'probability_of_touch': _safe_float(contractual_result.get('probability_of_touch')),
        'probability_of_finishing_itm': _safe_float(contractual_result.get('probability_of_finishing_itm')),
        'expected_return_ratio': _safe_float(contractual_result.get('expected_return_ratio')),
        'expected_move_pct': _safe_float(contractual_result.get('expected_move_pct')),
        'expected_value_regime_context': contractual_result.get('regime_context') or {},
        'expected_value_time_basis': contractual_result.get('time_basis'),
        'expected_value_day_count_basis': contractual_result.get('day_count_basis'),
        # Diagnostic EV is deliberately namespaced and cannot feed ranking.
        'diagnostic_expected_value': diagnostic_ev,
        'diagnostic_expected_value_per_contract': diagnostic_ev,
        'diagnostic_expected_value_with_overlays_per_contract': diagnostic_ev,
        'diagnostic_probability_of_profit': _safe_float(diagnostic_result.get('probability_of_profit')),
        'diagnostic_probability_of_touch': _safe_float(diagnostic_result.get('probability_of_touch')),
        'diagnostic_expected_return_ratio': _safe_float(diagnostic_result.get('expected_return_ratio')),
        'contractual_probability_of_profit': _safe_float(contractual_result.get('probability_of_profit')),
        'contractual_expected_return_ratio': _safe_float(contractual_result.get('expected_return_ratio')),
    })
    row['expected_value_scope'] = 'execution_eligible' if execution_ready else 'diagnostic_only'
    row['diagnostic_expected_value_diagnostics'] = {
        'status': 'available',
        'missing_inputs': [],
        'reason': None,
        'scope': 'diagnostic_only' if not execution_ready else 'execution_eligible',
        'execution_gate_status': execution_gate.get('status'),
        'execution_gate_missing_inputs': execution_gate.get('missing_inputs', []),
        'model_name': contractual_result.get('model_name'),
        'diagnostic_model_name': diagnostic_result.get('model_name'),
    }
    return {
        'status': 'available' if execution_ready else 'unavailable',
        'missing_inputs': [] if execution_ready else execution_gate.get('missing_inputs', []),
        'reason': None if execution_ready else execution_gate.get('reason'),
        'scope': 'execution_eligible' if execution_ready else 'execution_eligible_only',
        'diagnostic_status': 'available',
        'diagnostic_missing_inputs': [],
        'diagnostic_reason': None,
        'volatility_source': volatility_source,
        'model_name': contractual_result.get('model_name'),
        'diagnostic_model_name': diagnostic_result.get('model_name'),
    }


def _candidate_timing(contract: Dict[str, Any], strategy: str, expiry: str,
                      *, current_price: float | None, spread_pct: float | None,
                      evaluation_time: Any = None) -> Dict[str, Any]:
    """Build timing context only from fields already present in the snapshot.

    Cross-ticker ranking does not run technical or event providers. Missing
    trend, trigger, stop, and target inputs therefore remain explicitly
    unavailable instead of being inferred.
    """
    current = _safe_float(current_price)
    breakeven = _safe_float(contract.get("breakeven"))
    breakeven_move_pct = None
    if current and current > 0 and breakeven is not None:
        breakeven_move_pct = (breakeven - current) / current * 100.0
    iv_pct = contract.get("implied_volatility_percent")
    if iv_pct is None:
        iv_pct = contract.get("impliedVolatility", contract.get("implied_volatility"))
    realized_pct = contract.get("realized_volatility_pct", contract.get("historical_volatility"))
    expected_move_pct = contract.get("expected_move_pct")
    if expected_move_pct is None:
        expected_move = _safe_float(contract.get("expected_move"))
        if expected_move is not None and current and current > 0:
            expected_move_pct = expected_move / current * 100.0
    normalized_strategy = str(strategy or "").lower()
    direction = STRATEGY_DIRECTIONS.get(normalized_strategy)
    return evaluate_entry_exit_timing(
        iv_rank=contract.get("iv_rank"),
        iv_percentile=contract.get("iv_percentile"),
        implied_vol_pct=iv_pct,
        realized_vol_pct=realized_pct,
        spread_pct=spread_pct,
        days_to_expiration=_days_to_expiration(expiry, now=evaluation_time),
        event_days=contract.get("event_days"),
        expected_move_pct=expected_move_pct,
        breakeven_move_pct=breakeven_move_pct,
        theta_daily=contract.get("theta_daily", contract.get("theta")),
        iv_crush_risk=contract.get("iv_crush_risk"),
        trend_confirmation=contract.get("trend_confirmation"),
        direction=direction,
        current_price=current,
        entry_trigger=contract.get("entry_trigger"),
        stop_loss=contract.get("stop_loss"),
        target_price=contract.get("target_price"),
        is_short_premium=normalized_strategy.startswith("short_"),
    )


def candidates_from_snapshots(snapshot_result: Dict[str, Any], *,
                              current_prices: Dict[str, float] | None = None,
                              current_price_sources: Dict[str, str] | None = None,
                              current_price_freshness_by_ticker: Dict[str, str] | None = None,
                              current_price_observed_at_by_ticker: Dict[str, str] | None = None,
                              forecast_context_by_key: Dict[str, Any] | None = None,
                              evaluation_time: Any = None) -> List[Dict[str, Any]]:
    """Flatten priced snapshot rows for the provider-agnostic ranking layer."""
    rows: List[Dict[str, Any]] = []
    normalized_forecasts = _normalize_forecast_contexts(forecast_context_by_key)
    for key, payload in (snapshot_result or {}).get("snapshots", {}).items():
        ticker, _, expiry = str(key).partition(":")
        normalized_key = _forecast_key(ticker, expiry)
        forecast_context = normalized_forecasts.get(normalized_key)
        if not isinstance(payload, dict):
            continue
        for side, strategies in (("calls", ("long_call", "short_call")), ("puts", ("long_put", "short_put"))):
            contract_right = "C" if side == "calls" else "P"
            for contract in option_chain_rows(payload.get(side)):
                if not isinstance(contract, dict):
                    continue
                bid, ask = _safe_float(contract.get("bid")), _safe_float(contract.get("ask"))
                mid = (bid + ask) / 2 if bid is not None and ask is not None else None
                exchange_evidence = {
                    name: contract[name]
                    for name in (
                        "bbo_exchange_map_id", "bbo_exchange_map_status",
                        "bbo_exchange_map_semantics", "exchange_provenance_semantics",
                        "exchange_provenance_is_single_execution_venue",
                        "exchange_resolution_status",
                        *(f"{side}_exchange_{suffix}" for side in ("bid", "ask", "last")
                          for suffix in ("raw", "decoded", "venues", "resolution_status")),
                    )
                    if name in contract
                }
                nested_assignment = contract.get("assignment_context")
                nested_assignment = nested_assignment if isinstance(nested_assignment, dict) else {}
                assignment_context = {
                    key: value for key, value in nested_assignment.items()
                    if _has_scalar_value(value)
                }
                assignment_context.update({
                    key: contract[key] for key in (
                        'is_adjusted', 'deliverable', 'deliverable_status', 'underlying_shares_per_contract',
                        'covered_position', 'shares_available', 'cash_secured', 'assignment_capital_available',
                        'ex_dividend_date', 'valuation_date', 'underlying_type', 'option_style',
                    ) if key in contract and _has_scalar_value(contract.get(key))
                })
                supplied_ev = _safe_float(
                    contract.get("expected_value_per_contract")
                    if contract.get("expected_value_per_contract") is not None
                    else contract.get("expected_value")
                )
                contract_identity = _contract_identity(
                    contract, ticker=ticker, expiry=expiry, right=contract_right
                )
                identity_gaps = _contract_identity_gaps(
                    contract_identity, expected_right=contract_right
                )
                base = {"ticker": ticker, "expiration": expiry,
                         "strike": contract.get("strike"), "status": "priced" if mid is not None and mid > 0 else "available",
                         "conId": contract.get("conId", contract.get("con_id")),
                         "con_id": contract.get("con_id", contract.get("conId")),
                         "localSymbol": contract.get("localSymbol", contract.get("local_symbol")),
                         "local_symbol": contract.get("local_symbol", contract.get("localSymbol")),
                         "tradingClass": contract.get("tradingClass", contract.get("trading_class")),
                         "trading_class": contract.get("trading_class", contract.get("tradingClass")),
                         "contract_identity": contract_identity,
                         "contract_identity_gaps": identity_gaps,
                         "currency": _safe_text(contract.get("currency")),
                         "assignment_context": assignment_context,
                         "multiplier": (
                             resolve_contract_multiplier(contract)[0]
                             if resolve_contract_multiplier(contract)[1] == "valid"
                             else None
                         ),
                         # Preserve executable quote inputs so later Paper
                         # observations can replay entry/exit using the
                         # correct bid/ask basis without refetching history.
                         "bid": bid, "ask": ask,
                         "last": _safe_float(
                             contract.get("last_price")
                             if contract.get("last_price") is not None
                             else (contract.get("lastPrice") if contract.get("lastPrice") is not None else contract.get("last"))
                         ),
                         "mark": _safe_float(
                             contract.get("mark_price")
                             if contract.get("mark_price") is not None
                             else (contract.get("markPrice") if contract.get("markPrice") is not None else contract.get("mark"))
                         ),
                          "invalid_quote_fields": list(contract.get("invalid_quote_fields") or []),
                          "volume": _safe_float(contract.get("volume")), "open_interest": _safe_float(
                              contract.get("open_interest")
                              if contract.get("open_interest") is not None
                              else contract.get("openInterest")
                          ),
                          "open_interest_source": _safe_text(contract.get("open_interest_source") or contract.get("openInterestSource")),
                          "open_interest_as_of": _safe_text(contract.get("open_interest_as_of") or contract.get("openInterestAsOf")),
                         "open_interest_as_of_status": _safe_text(contract.get("open_interest_as_of_status")),
                          "open_interest_as_of_source": _safe_text(contract.get("open_interest_as_of_source")),
                         "open_interest_observed_at": _safe_text(contract.get("open_interest_observed_at")),
                         "open_interest_age_days": _safe_float(contract.get("open_interest_age_days")),
                          "open_interest_age_trading_days": _safe_float(contract.get("open_interest_age_trading_days")),
                         "open_interest_freshness": _safe_text(contract.get("open_interest_freshness")),
                         "open_interest_age_severity": _safe_text(contract.get("open_interest_age_severity")),
                         "bid_exchange": _safe_text(contract.get("bid_exchange")),
                         "ask_exchange": _safe_text(contract.get("ask_exchange")),
                         "last_exchange": _safe_text(contract.get("last_exchange")),
                         **exchange_evidence,
                         "quote_condition": _safe_text(contract.get("quote_condition")),
                         "quote_condition_available": (
                             contract.get("quote_condition_available")
                             if isinstance(contract.get("quote_condition_available"), bool)
                             else None
                         ),
                         "quote_condition_source": _safe_text(contract.get("quote_condition_source")),
                           "expected_value": None,
                           "expected_value_per_contract": None,
                           "contractual_expected_value_per_contract": None,
                           "diagnostic_expected_value_per_contract": supplied_ev,
                           "diagnostic_supplied_expected_value_per_contract": supplied_ev,
                           "diagnostic_expected_value_source": (
                               "caller_supplied_unverified" if supplied_ev is not None else None
                           ),
                           "expected_value_score": None,
                          "expected_value_model": None,
                          "expected_value_model_version": None,
                          "probability_of_profit": None,
                          "probability_of_touch": None,
                          "probability_of_finishing_itm": None,
                          "expected_return_ratio": None,
                          "expected_value_regime_context": {},
                          "expected_value_time_basis": None,
                          "expected_value_day_count_basis": None,
                           "days_to_expiration": _safe_float(contract.get("days_to_expiration")),
                          "annualized_volatility": _safe_float(contract.get("annualized_volatility")),
                         "annualized_volatility_source": _safe_text(contract.get("annualized_volatility_source")),
                         "volatility_forecast": contract.get("volatility_forecast") if isinstance(contract.get("volatility_forecast"), dict) else None,
                         "forecast_volatility": _safe_float(contract.get("forecast_volatility")),
                         "forecast_volatility_source": _safe_text(contract.get("forecast_volatility_source")),
                         "forecast_context_key": normalized_key,
                         "forecast_context_status": (
                             _safe_text(forecast_context.get("status"))
                             if isinstance(forecast_context, dict) else "unavailable"
                         ),
                         "forecast_context_reason": (
                             _safe_text(forecast_context.get("reason"))
                             if isinstance(forecast_context, dict) else "forecast_context_not_supplied"
                         ),
                          "implied_volatility": _safe_float(contract.get("implied_volatility", contract.get("impliedVolatility"))),
                          "implied_volatility_percent": _safe_float(contract.get("implied_volatility_percent")),
                          "implied_volatility_decimal": _safe_float(contract.get("implied_volatility_decimal")),
                          "current_price": _safe_float((current_prices or {}).get(ticker) or contract.get("current_price")),
                          "current_price_source": _safe_text((current_price_sources or {}).get(ticker)) or _safe_text(contract.get("current_price_source")),
                          "current_price_freshness": _safe_text(
                              (current_price_freshness_by_ticker or {}).get(ticker)
                              or contract.get("current_price_freshness")
                          ),
                          "underlying_price": _safe_float(contract.get("underlying_price", contract.get("undPrice"))),
                          "underlying_price_source": _safe_text(contract.get("underlying_price_source")),
                          "underlying_price_captured_at": _safe_text(contract.get("underlying_price_captured_at")),
                          "underlying_price_timestamp_status": _safe_text(contract.get("underlying_price_timestamp_status")),
                          "delta": _safe_float(contract.get("delta")),
                          "gamma": _safe_float(contract.get("gamma")),
                          "theta": _safe_float(contract.get("theta")),
                          "vega": _safe_float(contract.get("vega")),
                          "rho": _safe_float(contract.get("rho")),
                          "theta_unit": _safe_text(contract.get("theta_unit")),
                          "vega_unit": _safe_text(contract.get("vega_unit")),
                          "theta_day_count_basis": _safe_text(contract.get("theta_day_count_basis")),
                          "vega_basis": _safe_text(contract.get("vega_basis")),
                          "greeks_source_effective": _safe_text(contract.get("greeks_source_effective")),
                          "iv_source_effective": _safe_text(contract.get("iv_source_effective")),
                          "greeks_were_calculated": bool(contract.get("greeks_were_calculated", False)),
                          "raw_greeks_missing_fields": list(contract.get("raw_greeks_missing_fields") or []),
                          "greeks_missing_fields": list(contract.get("greeks_missing_fields") or []),
                          "calculation_metadata": contract.get("calculation_metadata") if isinstance(contract.get("calculation_metadata"), dict) else None,
                          "pv_dividend": _safe_float(contract.get("pv_dividend", contract.get("pvDividend"))),
                          "risk_free_rate": _safe_float(
                              contract.get("risk_free_rate")
                              if contract.get("risk_free_rate") is not None
                              else payload.get("risk_free_rate")
                          ),
                          "dividend_yield": _safe_float(
                              contract.get("dividend_yield")
                              if contract.get("dividend_yield") is not None
                              else payload.get("dividend_yield")
                          ),
                          "surface_dislocation_percent_points": _safe_float(
                              contract.get("surface_dislocation_percent_points")
                              if contract.get("surface_dislocation_percent_points") is not None
                              else contract.get("surface_dislocation_pct_pts")
                          ),
                         "realized_volatility_pct": _safe_float(contract.get("realized_volatility_pct", contract.get("historical_volatility"))),
                         "expected_move_pct": _safe_float(contract.get("expected_move_pct")),
                         "spread_pct": ((ask-bid)/mid*100) if mid and ask is not None and bid is not None and ask >= bid else None,
                         "data_quality": _safe_text(contract.get("data_quality")) or _safe_text(contract.get("quote_quality_status")) or "partial",
                         "snapshot_source": _safe_text(payload.get("data_source")) or _safe_text(payload.get("source")) or "unknown",
                         "market_data_type": contract.get("market_data_type", payload.get("market_data_type")),
                         "source_timestamp": _safe_text(contract.get("source_timestamp") or contract.get("quote_source_timestamp")),
                         "observed_at": _safe_text(contract.get("observed_at") or contract.get("quote_observed_at")),
                         "quote_observed_at": _safe_text(contract.get("quote_observed_at") or contract.get("observed_at")),
                         "quote_age_seconds": _safe_float(contract.get("quote_age_seconds")),
                         "data_age_seconds": _safe_float(contract.get("data_age_seconds")),
                         "freshness": _safe_text(contract.get("freshness")),
                         "freshness_reason": _safe_text(contract.get("freshness_reason")),
                         "outside_rth": _safe_bool(contract.get("outside_rth", payload.get("outside_rth"))),
                          "option_chain_quality": payload.get("option_chain_quality") or payload.get("ibkr_market_data_quality") or {}}
                stock_price = _safe_float((current_prices or {}).get(ticker) or contract.get("current_price"))
                stock_source = _safe_text((current_price_sources or {}).get(ticker)) or _safe_text(contract.get("current_price_source"))
                stock_freshness = _safe_text(
                    (current_price_freshness_by_ticker or {}).get(ticker)
                    or contract.get("current_price_freshness")
                )
                base["current_price_observed_at"] = _safe_text(
                    (current_price_observed_at_by_ticker or {}).get(ticker)
                    or contract.get("stock_quote_observed_at")
                    or payload.get("stock_quote_observed_at")
                )
                stock_context = contract.get('stock_quote_context')
                if isinstance(stock_context, dict):
                    # One live stock subscription is read when each option
                    # row is captured; do not reuse the scan's initial price
                    # or substitute the option model's undPrice as a quote.
                    stock_price = _safe_float(stock_context.get('price'))
                    stock_source = _safe_text(stock_context.get('source'))
                    stock_freshness = _safe_text(stock_context.get('freshness')) or 'unknown'
                    base['current_price'] = stock_price
                    base['current_price_source'] = stock_source
                    base['current_price_freshness'] = stock_freshness
                    base['current_price_observed_at'] = _safe_text(
                        stock_context.get('quote_observed_at') or stock_context.get('observed_at')
                    )
                    base['stock_quote_context'] = dict(stock_context)
                    base['underlying_quote_input_basis'] = 'per_contract_stock_monitor_observation'
                    base['underlying_quote_usable_for_execution'] = stock_context.get('quote_usable_for_execution') is True
                else:
                    base['underlying_quote_input_basis'] = 'scan_reference_stock_snapshot'
                base["underlying_price_provenance"] = _underlying_provenance(
                    contract,
                    payload,
                    stock_price=stock_price,
                    stock_source=stock_source,
                    stock_freshness=stock_freshness,
                    stock_observed_at=base.get("current_price_observed_at"),
                )
                base.update(base["underlying_price_provenance"])
                contract_forecast = base.get("volatility_forecast")
                if (
                    isinstance(contract_forecast, dict)
                    and str(contract_forecast.get("status") or "available").lower() == "available"
                ):
                    base["forecast_context_status"] = "available"
                    base["forecast_context_reason"] = None
                # A supplied contract-level forecast is more granular and is
                # preserved. Otherwise join the exact ticker/expiry context;
                # never fall back to another key.
                if base.get("volatility_forecast") is None and isinstance(forecast_context, dict):
                    base["volatility_forecast"] = forecast_context
                if isinstance(forecast_context, dict):
                    base["forecast_context_provenance"] = forecast_context.get("provenance")
                    primary_hv = decimal_vol(((forecast_context.get('components') or {}).get('realized_estimator_inputs') or {}).get('close_to_close'))
                    if base.get('realized_volatility_pct') is None and primary_hv is not None and forecast_context.get('status') == 'available':
                        base['realized_volatility_pct'] = primary_hv * 100
                        base['realized_volatility_source'] = 'shared_module18_close_to_close'
                # IBKR adapters may keep session metadata at chain level.
                # Include it in quality assessment so frozen/out-of-RTH data
                # cannot appear executable through field omission.
                quality_input = normalize_open_interest_provenance({
                    **contract,
                    'market_data_type': base.get('market_data_type'),
                    'outside_rth': base.get('outside_rth'),
                    'source_timestamp': base.get('source_timestamp'),
                    'observed_at': base.get('observed_at'),
                    'data_source': base.get('snapshot_source'),
                })
                base.update({
                    'open_interest_as_of': quality_input.get('open_interest_as_of'),
                    'open_interest_as_of_source': quality_input.get('open_interest_as_of_source'),
                    'open_interest_as_of_status': quality_input.get('open_interest_as_of_status'),
                })
                quote_quality = assess_ibkr_quote(quality_input, now=evaluation_time)
                base['quote_quality_evaluation_time'] = (
                    str(evaluation_time) if evaluation_time is not None else None
                )
                base['iv_source'] = quote_quality.get('iv_source')
                base['greeks_source'] = quote_quality.get('greeks_source')
                base['greeks_reliability'] = quote_quality.get('greeks_reliability')
                base['iv_reliability'] = quote_quality.get('iv_reliability')
                base['quote_quality_status'] = quote_quality.get('status')
                base['quote_quality'] = quote_quality
                base['source_timestamp'] = quote_quality.get('source_timestamp') or base.get('source_timestamp')
                base['quote_observed_at'] = quote_quality.get('quote_observed_at') or base.get('quote_observed_at')
                base['quote_freshness'] = quote_quality.get('quote_freshness')
                base['quote_freshness_reason'] = quote_quality.get('quote_freshness_reason')
                base['data_age_seconds'] = quote_quality.get('data_age_seconds') or base.get('data_age_seconds')
                # Quote-quality normalization is authoritative here.  In
                # particular, an unsupported ``ibkr_api`` as-of claim is
                # deliberately converted to None and must not be restored by
                # an ``or`` fallback to the raw contract row.
                base['open_interest_source'] = quote_quality.get('open_interest_source')
                base['open_interest_as_of'] = quote_quality.get('open_interest_as_of')
                base['open_interest_as_of_status'] = quote_quality.get('open_interest_as_of_status')
                base['open_interest_as_of_source'] = quote_quality.get('open_interest_as_of_source')
                base['open_interest_observed_at'] = quote_quality.get('open_interest_observed_at')
                base['open_interest_age_days'] = quote_quality.get('open_interest_age_days')
                base['open_interest_age_trading_days'] = quote_quality.get('open_interest_age_trading_days')
                base['open_interest_freshness'] = quote_quality.get('open_interest_freshness')
                base['exchange_provenance_status'] = quote_quality.get('exchange_provenance_status')
                base['quote_condition_status'] = quote_quality.get('quote_condition_status')
                base['quote_condition_limitation'] = (
                    'condition_unavailable_from_provider'
                    if quote_quality.get('quote_condition_available') is False else None
                )
                base['quote_provenance'] = {
                    'exchange': quote_quality.get('exchange'),
                    'bid_exchange': quote_quality.get('bid_exchange'),
                    'ask_exchange': quote_quality.get('ask_exchange'),
                    'last_exchange': quote_quality.get('last_exchange'),
                    **exchange_evidence,
                    'quote_condition': quote_quality.get('quote_condition'),
                    'quote_condition_available': quote_quality.get('quote_condition_available'),
                    'quote_condition_source': quote_quality.get('quote_condition_source'),
                    'quote_condition_status': quote_quality.get('quote_condition_status'),
                }
                raw_warnings = contract.get('quote_quality_warnings')
                if not isinstance(raw_warnings, (list, tuple, set)):
                    raw_warnings = contract.get('warnings')
                quality_warnings = list(raw_warnings) if isinstance(raw_warnings, (list, tuple, set)) else []
                quality_warnings.extend(item for item in quote_quality.get('warnings', []) if item not in quality_warnings)
                if base.get('outside_rth') is not False and 'outside_rth_unverified' not in quality_warnings:
                    quality_warnings.append('outside_rth_unverified')
                if quote_quality.get('quote_condition_available') is not True:
                    quality_warnings.append('quote_condition_unverified')
                if quote_quality.get('open_interest_freshness') != 'fresh':
                    quality_warnings.append('open_interest_not_fresh')
                underlying_freshness = str(base.get('current_price_freshness') or '').lower()
                if underlying_freshness in {'stale', 'unknown', 'invalid'}:
                    quality_warnings.append('underlying_quote_not_fresh')
                if base.get('underlying_quote_usable_for_execution') is False:
                    quality_warnings.append('underlying_quote_not_fresh')
                if base.get('underlying_price_provenance_warning') and base['underlying_price_provenance_warning'] not in quality_warnings:
                    quality_warnings.append(base['underlying_price_provenance_warning'])
                base['quote_quality_warnings'] = list(quality_warnings) if isinstance(quality_warnings, list) else [str(quality_warnings)]
                execution_gate_warnings = (
                    'stale_quote', 'crossed_market', 'one_sided_or_missing_quote',
                    'non_executable_quote_condition',
                    'invalid_quote_value', 'delayed_or_frozen_market_data', 'outside_rth',
                    'outside_rth_unverified', 'wide_spread',
                    'quote_freshness_unknown', 'invalid_quote_timestamp',
                    'underlying_quote_not_fresh',
                    'stock_and_option_model_underlying_are_different_snapshots',
                )
                execution_block_reasons = [
                    item for item in quality_warnings if item in execution_gate_warnings
                ]
                execution_block_reasons.extend(identity_gaps)
                if str(base.get('data_quality') or '').lower() in {'poor', 'low_liquidity'}:
                    execution_block_reasons.append('data_quality_degraded')
                if base.get('market_data_type') in (2, 3, 4, '2', '3', '4'):
                    execution_block_reasons.append('delayed_or_frozen_market_data')
                if bid is None or ask is None or bid <= 0 or ask <= 0 or ask < bid:
                    execution_block_reasons.append('invalid_or_missing_entry_quote')
                base['execution_block_reasons'] = list(dict.fromkeys(execution_block_reasons))
                base['execution_blocked'] = (
                    str(base.get('data_quality') or '').lower() in {'poor', 'low_liquidity'}
                    or base.get('market_data_type') in (2, 3, 4, '2', '3', '4')
                    or bool(identity_gaps)
                    or bool(execution_block_reasons)
                    or bid is None or ask is None or bid <= 0 or ask <= 0 or ask < bid
                )
                base['ranking_eligibility'] = 'diagnostic_only' if base['execution_blocked'] else 'review_candidate'
                for strategy in strategies:
                    row = {**base, "strategy": strategy}
                    premium = ask if strategy.startswith('long_') else bid
                    row['entry_basis'] = 'ask' if strategy.startswith('long_') else 'bid'
                    row['entry_premium'] = premium
                    row.update(_entry_price_validation(row, strategy=strategy))
                    if row.get('entry_price_below_intrinsic') is True:
                        row['execution_blocked'] = True
                        row['ranking_eligibility'] = 'diagnostic_only'
                        row['execution_block_reasons'] = list(dict.fromkeys([
                            *(row.get('execution_block_reasons') or []),
                            'entry_price_below_intrinsic',
                        ]))
                    # DTE is derived from the canonical expiration date when
                    # the provider does not supply one.  It remains a
                    # calendar-day value and the EV result records that basis.
                    if _safe_float(row.get('days_to_expiration')) is None:
                        row['days_to_expiration'] = _days_to_expiration(
                            expiry, now=evaluation_time
                        )
                    row['calendar_days_to_expiration'] = row.get('days_to_expiration')
                    row["entry_exit_timing"] = _candidate_timing(
                        contract, strategy, expiry,
                        current_price=stock_price,
                        spread_pct=base.get("spread_pct"),
                        evaluation_time=evaluation_time,
                    )
                    ev_diagnostics = _apply_expected_value(row, contract, strategy=strategy)
                    row['expected_value_diagnostics'] = ev_diagnostics
                    rows.append(row)
    return rows

def joint_decisions_from_rank_rows(candidates: List[Dict[str, Any]], *,
                                  forecast_contexts=None, evaluation_time=None,
                                  account_context_by_ticker=None,
                                  trading_contexts=None) -> Dict[str, Any]:
    """Use existing snapshots and quality results; no second market-data scan."""
    from calculation_layer.joint_option_decision import build_joint_decision
    from calculation_layer.option_candidate_comparator import OptionCandidateComparator
    from utils.options_calendar import time_to_option_expiration_years
    grouped = {}
    for row in candidates:
        key = _forecast_key(row.get('ticker'), row.get('expiration'))
        grouped.setdefault(key, []).append(row)
    decisions = {}
    for key, rows in grouped.items():
        # Candidate rank order must never select the shared stock-price basis.
        # Use a deterministic saved observation, then preserve each row's own
        # stock observation for the synchronization/execution checks.
        basis_row = min(rows, key=lambda row: (
            parse_timestamp(row.get('stock_quote_observed_at')) or datetime.max.replace(tzinfo=timezone.utc),
            str(row.get('conId') or row.get('con_id') or ''),
            _safe_float(row.get('current_price')) or math.inf,
        ))
        ticker = key.partition(':')[0]
        trading_context = (trading_contexts or {}).get(ticker) or {}
        technical = trading_context.get('technical') or {}
        trend = str(technical.get('trend') or '').strip().lower()
        direction_available = (
            technical.get('status') == 'available'
            and trend in {'bullish', 'bearish', 'neutral'}
        )
        direction_bias = trend if direction_available else 'unavailable'
        direction_context = {
            'source': 'daily_price_technical_only' if direction_available else 'unavailable',
            'technical_status': technical.get('status') or 'unavailable',
            'trend': technical.get('trend'),
            'score': technical.get('score'),
            'daily_data_source': (trading_context.get('daily') or {}).get('source'),
            'last_completed_session': (trading_context.get('daily') or {}).get('last_session'),
            'news_sentiment_included': False,
        }
        context = (forecast_contexts or {}).get(key) or {}
        sigma = decimal_vol(context.get('forecast_volatility')) if context.get('status') == 'available' else None
        source = str(context.get('model_name') or context.get('source') or 'unavailable')
        if sigma is None:
            # Only a common, consistent realized-volatility observation is
            # acceptable here. Never use one option's IV as a stock forecast.
            realized = [percent_field_to_decimal(row.get('realized_volatility_pct')) for row in rows]
            known = [value for value in realized if value is not None]
            if known and max(known) - min(known) <= 1e-10:
                sigma, source = known[0], 'historical_volatility_common_snapshot'
        spot = _safe_float(basis_row.get('current_price'))
        converted = []
        # One expiry clock per group. Building an exchange calendar for each
        # strategy row turns a 602-contract replay into 1,204 calendar builds.
        try:
            horizon = time_to_option_expiration_years(rows[0].get('expiration'), now=parse_timestamp(evaluation_time))
        except (TypeError, ValueError, RuntimeError):
            horizon = None
        for row in rows:
            premium = _safe_float(row.get('entry_premium'))
            multiplier = _safe_float(row.get('multiplier'))
            contract_spot = _safe_float(row.get('current_price'))
            strike = _safe_float(row.get('strike'))
            valid_inputs = all(value is not None for value in (premium, multiplier, contract_spot, strike))
            assignment = OptionCandidateComparator._assess_assignment_context(
                contract=row, strategy=row['strategy'], stock_price=contract_spot,
                strike_price=strike, premium=premium,
                days_to_expiration=int(row.get('calendar_days_to_expiration') or 0), multiplier=multiplier,
                account_context=(account_context_by_ticker or {}).get(row.get('ticker')),
            ) if valid_inputs else {}
            same_stock = spot is not None and contract_spot is not None and abs(contract_spot-spot) <= max(.01, spot*.0025)
            warning_values = row.get('quote_quality_warnings') or []
            if isinstance(warning_values, str):
                warning_values = [warning_values]
            elif not isinstance(warning_values, (list, tuple, set)):
                warning_values = []
            execution_values = row.get('execution_block_reasons') or []
            if isinstance(execution_values, str):
                execution_values = [execution_values]
            elif not isinstance(execution_values, (list, tuple, set)):
                execution_values = []
            provider_warnings = {
                str(value).strip()
                for value in (*warning_values, *execution_values)
                if str(value).strip()
            } & _PROVIDER_EVIDENCE_WARNINGS
            hard_execution_reasons = {
                str(value).strip()
                for value in execution_values
                if str(value).strip()
            } - _PROVIDER_EVIDENCE_WARNINGS
            provider_only_quality_gap = (
                bool(provider_warnings)
                and not hard_execution_reasons
                and (not row.get('execution_blocked') or bool(execution_values))
            )
            gate = (
                'blocked'
                if not same_stock or hard_execution_reasons or (
                    row.get('execution_blocked') and not provider_only_quality_gap
                )
                else 'review_required'
                if provider_only_quality_gap or assignment.get('assignment_gate') not in {'pass', 'not_applicable'}
                else 'pass'
            )
            converted.append({
                'strategy': row['strategy'], 'expiration': row.get('expiration'), 'strike': row.get('strike'),
                'time_to_expiration_years': horizon, 'entry_premium_per_share': premium,
                'entry_price_source': row.get('entry_basis'), 'contract_multiplier': multiplier,
                'price_validation_status': row.get('price_validation_status'),
                'contract_identity': row.get('contract_identity'), 'execution_gate': gate,
                'strategy_rank': row.get('strategy_rank'), 'ranking_score': row.get('ranking_score'),
                'ranking_eligibility': row.get('ranking_eligibility'),
                'ranking_input_gaps': row.get('ranking_input_gaps') or [],
                'delta': row.get('delta'),
                'implied_volatility_decimal': row.get('implied_volatility_decimal'),
                'implied_volatility_percent': row.get('implied_volatility_percent'),
                'implied_volatility': row.get('implied_volatility'),
                'iv_source': row.get('iv_source'),
                'open_interest': row.get('open_interest'),
                'open_interest_source': row.get('open_interest_source'),
                'open_interest_as_of': row.get('open_interest_as_of'),
                'open_interest_as_of_source': row.get('open_interest_as_of_source'),
                'open_interest_age_trading_days': row.get('open_interest_age_trading_days'),
                'open_interest_freshness': row.get('open_interest_freshness'),
                'open_interest_age_severity': row.get('open_interest_age_severity'),
                'quote_quality': row.get('quote_quality'),
                'quote_quality_warnings': row.get('quote_quality_warnings'),
                'execution_block_reasons': row.get('execution_block_reasons'),
                'assignment_capital_required': row.get('assignment_capital_required'),
                'assignment_capital_status': row.get('assignment_capital_status'),
                'cash_secured': (
                    row.get('cash_secured')
                    if row.get('cash_secured') is not None
                    else (row.get('assignment_context') or {}).get('cash_secured')
                ),
                'covered_position': (
                    row.get('covered_position')
                    if row.get('covered_position') is not None
                    else (row.get('assignment_context') or {}).get('covered_position')
                ),
                'shares_available': (
                    row.get('shares_available')
                    if row.get('shares_available') is not None
                    else (row.get('assignment_context') or {}).get('shares_available')
                ),
                'underlying_price': contract_spot,
                'risk_free_rate': row.get('risk_free_rate'),
                'dividend_yield': row.get('dividend_yield'),
                'borrow_rate': row.get('borrow_rate', row.get('borrow_rate_decimal')),
                'borrow_rate_decimal': row.get('borrow_rate_decimal', row.get('borrow_rate')),
                'implied_rnd': row.get('implied_rnd'),
                'covered_status': assignment.get('covered_status'), 'deliverable': assignment.get('deliverable'),
                'deliverable_status': assignment.get('deliverable_status'),
                'underlying_shares_per_contract': (
                    row.get('underlying_shares_per_contract')
                    if row.get('underlying_shares_per_contract') is not None
                    else (row.get('assignment_context') or {}).get('underlying_shares_per_contract')
                ),
                'assignment_gate': assignment.get('assignment_gate'),
                'assignment_gate_reason': (
                    assignment.get('assignment_gate_reason')
                    if assignment.get('assignment_gate_reason') is not None
                    else (
                        "; ".join(str(x) for x in assignment.get('assignment_gate_reasons'))
                        if isinstance(assignment.get('assignment_gate_reasons'), (list, tuple)) and assignment.get('assignment_gate_reasons')
                        else assignment.get('assignment_gate_reasons')
                    )
                ),
            })
        _borrow_val = _safe_float(basis_row.get('borrow_rate', basis_row.get('borrow_rate_decimal'))) or 0.0
        decisions[key] = build_joint_decision(
            converted, current_price=spot, forecast_volatility=sigma, forecast_source=source,
            direction_bias=direction_bias,
            direction_status='available' if direction_available else 'unavailable',
            direction_context=direction_context,
            risk_free_rate=float(_safe_float(basis_row.get('risk_free_rate')) or 0.0),
            dividend_yield=float(_safe_float(basis_row.get('dividend_yield')) or 0.0),
            borrow_rate=_borrow_val,
            implied_rnd=basis_row.get('implied_rnd') if isinstance(basis_row.get('implied_rnd'), dict) else None,
        )
        decisions[key]['underlying_price_basis'] = {
            'price': spot,
            'source': basis_row.get('stock_quote_source'),
            'observed_at': basis_row.get('stock_quote_observed_at'),
            'selection_rule': 'earliest_saved_stock_observation_then_contract_id',
        }
    return decisions


def _candidate_gate_audit(
    row: Dict[str, Any],
    trading_context: Dict[str, Any],
    *,
    selection_scope: str = 'independent_strategies',
) -> List[Dict[str, Any]]:
    """Persist the evidence and selection gates for one full-universe row."""
    def _reason_values(value: Any) -> set[str]:
        if value is None:
            return set()
        if isinstance(value, str):
            values = [value]
        elif isinstance(value, (list, tuple, set)):
            values = value
        else:
            values = [value]
        return {
            str(item).strip()
            for item in values
            if str(item).strip()
        }

    raw_provider_warnings = _reason_values(row.get('quote_quality_warnings'))
    raw_execution_reasons = _reason_values(row.get('execution_block_reasons'))
    provider_warnings = sorted(
        (raw_provider_warnings | raw_execution_reasons) & _PROVIDER_EVIDENCE_WARNINGS
    )
    execution_reasons = sorted(
        raw_execution_reasons - _PROVIDER_EVIDENCE_WARNINGS
    )
    execution_blocked = bool(row.get('execution_blocked'))
    hard_execution_blocked = bool(execution_reasons) or (execution_blocked and not raw_execution_reasons)
    bid, ask = _safe_float(row.get('bid')), _safe_float(row.get('ask'))
    quote_valid = (
        bid is not None and ask is not None and bid > 0 and ask > 0 and ask >= bid
        and row.get('price_validation_status') == 'valid'
    )
    technical = (trading_context or {}).get('technical') or {}
    trend = str(technical.get('trend') or '').strip().lower()
    strategy = str(row.get('strategy') or '').lower()
    joint_metrics = row.get('joint_metrics') if isinstance(row.get('joint_metrics'), dict) else {}
    covered_call = strategy == 'short_call' and joint_metrics.get('position_basis') == 'covered_stock_plus_call'
    expected_direction = (
        'bullish' if strategy in {'long_call', 'short_put'} or covered_call
        else 'bearish' if strategy in {'long_put', 'short_call'}
        else None
    )
    observed_direction = trend if trend in {'bullish', 'bearish', 'neutral'} else None
    direction_assessment = (
        'aligned' if observed_direction == expected_direction
        else 'neutral' if observed_direction == 'neutral'
        else 'unavailable' if observed_direction is None
        else 'against'
    )
    direction_passed = direction_assessment == 'aligned'
    normalized_scope = str(selection_scope or '').strip().lower()
    if direction_passed:
        direction_severity = 'INFO'
        direction_reason = 'direction_aligned'
    elif observed_direction in {'bullish', 'bearish'}:
        direction_severity = 'WARNING'
    else:
        direction_severity = 'WARNING'
    direction_reason = (
        'direction_aligned'
        if direction_passed else 'direction_assessment_only_not_a_selection_gate'
    )
    ev = _safe_float(row.get('contractual_expected_value_per_contract'))
    if ev is None:
        ev = _safe_float(row.get('expected_value_per_contract'))
    ev_input_gate = row.get('expected_value_execution_gate') or {}
    ev_inputs_ready = str(ev_input_gate.get('status') or '').lower() == 'ready'
    max_loss_label = str(row.get('max_loss_label') or '')
    naked_short_call = strategy == 'short_call' and max_loss_label == 'unlimited_without_coverage'
    capital_status = str(row.get('assignment_capital_status') or '').lower()

    gates = [
        {
            'gate': 'provider_evidence',
            'severity': 'WARNING' if provider_warnings else 'INFO',
            'passed': not provider_warnings,
            'reason': ','.join(provider_warnings) if provider_warnings else 'provider_evidence_available_or_not_required',
            'value': {
                'open_interest_as_of': row.get('open_interest_as_of'),
                'open_interest_as_of_source': row.get('open_interest_as_of_source'),
                'open_interest_age_trading_days': row.get('open_interest_age_trading_days'),
                'exchange_provenance_status': row.get('exchange_provenance_status'),
                'quote_condition_status': row.get('quote_condition_status'),
            },
            'threshold': 'provider metadata gaps are warnings and cannot prove quote execution quality',
        },
        {
            'gate': 'quote',
            'severity': 'INFO' if quote_valid else 'BLOCKER',
            'passed': quote_valid,
            'reason': (
                'valid_two_sided_entry_quote'
                if quote_valid else 'invalid_or_missing_entry_quote'
            ),
            'value': {
                'bid': row.get('bid'), 'ask': row.get('ask'),
                'price_validation_status': row.get('price_validation_status'),
                'invalid_quote_fields': row.get('invalid_quote_fields'),
            },
            'threshold': 'positive, non-crossed entry-side bid/ask and valid intrinsic-price check',
        },
        {
            'gate': 'execution',
            'severity': 'BLOCKER' if hard_execution_blocked else 'WARNING' if provider_warnings else 'INFO',
            'passed': not hard_execution_blocked,
            'reason': (
                ','.join(execution_reasons)
                if execution_reasons else
                'provider_evidence_warnings_do_not_block_execution_review'
                if provider_warnings else
                'unclassified_execution_block'
                if execution_blocked else
                'no_execution_blocker_recorded'
            ),
            'value': {
                'market_data_type': row.get('market_data_type'),
                'quote_freshness': row.get('quote_freshness'),
                'outside_rth': row.get('outside_rth'),
                'execution_block_reasons': execution_reasons,
                'execution_blocked': hard_execution_blocked,
            },
            'threshold': 'current live RTH quote with no execution-quality blockers',
        },
        {
            'gate': 'liquidity',
            'severity': 'INFO' if row.get('liquidity_score') is not None else 'BLOCKER',
            'passed': row.get('liquidity_score') is not None,
            'reason': 'liquidity_inputs_available' if row.get('liquidity_score') is not None else 'liquidity_inputs_incomplete_blocks_ranking',
            'value': {
                'score': row.get('liquidity_score'), 'open_interest': row.get('open_interest'),
                'volume': row.get('volume'), 'spread_pct': row.get('spread_pct'),
                'open_interest_freshness': row.get('open_interest_freshness'),
                'open_interest_age_severity': row.get('open_interest_age_severity'),
            },
            'threshold': 'open interest, volume, and spread are required before ranking',
        },
        {
            'gate': 'model_ev',
            'severity': 'INFO' if ev_inputs_ready and ev is not None else 'WARNING',
            'passed': ev_inputs_ready and ev is not None,
            'reason': 'contractual_expected_value_available' if ev_inputs_ready and ev is not None else str(ev_input_gate.get('reason') or 'expected_value_inputs_incomplete'),
            'value': {
                'expected_value_per_contract': ev,
                'model': row.get('expected_value_model'),
                'scope': row.get('expected_value_scope'),
            },
            'threshold': 'input completeness only; expected value is a model estimate, not calibrated win rate or trade approval',
        },
        {
            'gate': 'direction',
            'severity': direction_severity,
            'passed': direction_passed,
            'reason': direction_reason,
            'value': {
                'technical_status': technical.get('status'),
                'observed_direction': observed_direction,
                'strategy_direction': expected_direction,
                'direction_assessment': direction_assessment,
                'selection_scope': normalized_scope or 'independent_strategies',
                'selection_gate': False,
            },
            'threshold': 'direction assessment only; mismatch is reported and never blocks selection',
        },
        {
            'gate': 'risk_and_capital',
            'severity': 'BLOCKER' if naked_short_call else 'WARNING' if capital_status.startswith('unknown') else 'INFO',
            'passed': not naked_short_call and not capital_status.startswith('unknown'),
            'reason': 'naked_short_call_unlimited_loss' if naked_short_call else 'assignment_capital_unverified' if capital_status.startswith('unknown') else 'finite_loss_or_risk_context_available',
            'value': {
                'max_loss_label': max_loss_label,
                'max_loss_per_contract': row.get('max_loss_per_contract'),
                'assignment_capital_required': row.get('assignment_capital_required'),
                'assignment_capital_status': row.get('assignment_capital_status'),
                'covered_position': row.get('covered_position'),
                'shares_available': row.get('shares_available'),
            },
            'threshold': 'finite-risk structure and verified required capital/coverage for short positions',
        },
    ]
    return gates


def scan_and_rank(
    fetcher: Any,
    tickers: Iterable[str],
    expirations: Iterable[str],
    *,
    current_prices: Dict[str, float] | None = None,
    current_price_sources: Dict[str, str] | None = None,
    current_price_freshness_by_ticker: Dict[str, str] | None = None,
    current_price_observed_at_by_ticker: Dict[str, str] | None = None,
    forecast_context_by_key: Dict[str, Any] | None = None,
    evaluation_time: Any = None,
    limit: int = 20,
    include_all_strikes: bool = True,
    snapshot_checkpoint_callback: Callable[[Dict[str, Any]], None] | None = None,
    account_context_by_ticker: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    """Run the read-only cross-ticker workflow from pre-screened symbols.

    Stage 1 obtains one complete (or explicitly bounded) chain per
    ticker/expiry. Stage 2 expands each returned contract into the four
    strategy rows and applies the fast delta/IV/HV/liquidity/capital quality
    features. Stage 3 ranks the full candidate universe and exposes separate
    Top-3 leaderboards. ``limit`` only controls the compact audit view; it
    never limits the universe used for the strategy leaderboards.
    """
    snapshots = collect_expiry_snapshots(
        fetcher,
        tickers,
        expirations,
        current_prices=current_prices,
        include_all_strikes=include_all_strikes,
        snapshot_checkpoint_callback=snapshot_checkpoint_callback,
    )
    # Collect the one-shot technical/event inputs before fixing the evaluation
    # clock. This prevents a slow chain scan from making later evidence appear
    # to have existed at an earlier time.
    trading_input_result = collect_trading_context_inputs(
        fetcher, tickers, evaluation_time=evaluation_time,
    )
    resolved_evaluation_time = trading_input_result["evaluation_time"]
    forecast_result = (
        build_forecast_contexts(
            fetcher, snapshots, tickers, expirations, current_prices=current_prices,
            evaluation_time=resolved_evaluation_time,
        )
        if forecast_context_by_key is None
        else {
            "contexts": _normalize_forecast_contexts(forecast_context_by_key),
            "requested_count": len(_normalize_forecast_contexts(forecast_context_by_key)),
            "available_count": sum(
                1 for item in _normalize_forecast_contexts(forecast_context_by_key).values()
                if item.get("status") == "available"
            ),
            "read_only": True,
            "source": "caller_supplied",
        }
    )
    forecast_contexts = forecast_result.get("contexts") or {}
    trading_contexts = build_trading_contexts(
        tickers, forecast_result, trading_input_result, current_prices=current_prices,
        current_price_observed_at_by_ticker=current_price_observed_at_by_ticker,
        current_price_freshness_by_ticker=current_price_freshness_by_ticker,
    )
    candidates = candidates_from_snapshots(
        snapshots, current_prices=current_prices,
        current_price_sources=current_price_sources,
        current_price_freshness_by_ticker=current_price_freshness_by_ticker,
        current_price_observed_at_by_ticker=current_price_observed_at_by_ticker,
        forecast_context_by_key=forecast_contexts,
        evaluation_time=resolved_evaluation_time,
    )
    underlying_price_lineage = _summarize_underlying_price_lineage(candidates)
    # Rank the full candidate universe once so each strategy can expose its
    # own Top 3.  ``ranked`` remains the compact balanced audit view used by
    # existing callers; it must not be mistaken for the complete scan.
    all_ranked = rank_candidates(candidates, limit=max(len(candidates), 1), balance_coverage=False)
    ranked = rank_candidates(candidates, limit=limit, balance_coverage=True)
    all_summary = summarize_rankings(all_ranked)
    strategy_leaderboards: Dict[str, Any] = {}
    for strategy, strategy_rows in (all_summary.get("by_strategy") or {}).items():
        rows_for_strategy = [row for row in all_ranked if row.get("strategy") == strategy]
        reviewable = [row for row in rows_for_strategy if row.get("ranking_eligibility") == "review_candidate"]
        top_rows = reviewable[:3]
        diagnostic_rows = [row for row in rows_for_strategy if row.get("ranking_eligibility") == "diagnostic_only"]
        comparable_cost_rows = [row for row in rows_for_strategy if _has_comparable_entry_quote(row)]
        comparable_costs = [
            (row, float(row["comparison_cost_per_contract"]))
            for row in comparable_cost_rows
        ]
        lowest_cost_summary: Dict[str, Any]
        lowest_cost = None
        if not comparable_costs:
            lowest_cost_summary = {
                "status": "unavailable",
                "reason": "no_candidate_with_valid_two_sided_entry_quote",
                "comparable_candidate_count": 0,
            }
        elif (
            strategy == "short_call"
            and len(comparable_costs) > 1
            and max(cost for _, cost in comparable_costs) - min(cost for _, cost in comparable_costs) < 0.01
        ):
            lowest_cost_summary = {
                "status": "same_across_candidates",
                "reason": "covered_share_capital_proxy_does_not_rank_strikes",
                "comparison_cost_per_contract": comparable_costs[0][1],
                "comparison_cost_label": comparable_cost_rows[0].get("comparison_cost_label"),
                "comparison_cost_basis": comparable_cost_rows[0].get("comparison_cost_basis"),
                "comparable_candidate_count": len(comparable_cost_rows),
            }
        else:
            minimum_cost = min(cost for _, cost in comparable_costs)
            minimum_rows = [row for row, cost in comparable_costs if cost == minimum_cost]
            lowest_cost = minimum_rows[0]
            lowest_cost_summary = {
                "status": "available",
                "comparable_candidate_count": len(comparable_cost_rows),
                "minimum_candidate_count": len(minimum_rows),
            }
        strategy_leaderboards[strategy] = {
            **strategy_rows,
            "top_3": top_rows,
            "reviewable_top_3": reviewable[:3],
            "diagnostic_top_3": diagnostic_rows[:3],
            "lowest_cost_candidate": lowest_cost,
            "lowest_cost_summary": lowest_cost_summary,
            "top_3_scope": "full_candidate_universe_strategy_scoped",
        }
    execution_ev_coverage = _expected_value_coverage(candidates)
    diagnostic_available = sum(
        1 for row in candidates
        if _safe_float(row.get("diagnostic_expected_value_per_contract")) is not None
    )
    execution_quality = _summarize_execution_quality(candidates)
    execution_eligible_candidate_count = execution_quality['review_candidate_count']
    candidate_execution_quality = {
        'status': (
            'unavailable' if not candidates
            else 'all_blocked' if execution_eligible_candidate_count == 0
            else 'partial' if execution_eligible_candidate_count < len(candidates)
            else 'eligible_for_review'
        ),
        'scope': 'full_candidate_universe_quote_quality_gate',
        **execution_quality,
        'meaning': 'Quote-quality review status only; it does not authorize order submission or establish account suitability.',
        'counterfactual_meaning': (
            'Sensitivity count only. Provider evidence fields unavailable from IBKR are reported as warnings '
            'and do not establish that a candidate is suitable or executable.'
        ),
    }
    snapshot_payloads = [
        payload for payload in (snapshots.get("snapshots") or {}).values()
        if isinstance(payload, dict)
    ]
    scope_counts = Counter(
        str(payload.get("strike_scope") or "unknown")
        for payload in snapshot_payloads
    )
    full_scope_count = sum(
        1 for payload in snapshot_payloads
        if payload.get("strike_scope") == "all_available"
    )
    requested_snapshot_count = int(snapshots.get("snapshot_count") or 0)
    strike_scan = {
        **(snapshots.get("strike_scan") or {}),
        "requested_scope": "all_listed" if include_all_strikes else "near_spot_or_bounded",
        "include_all_strikes": bool(include_all_strikes),
        "snapshot_scope_counts": dict(sorted(scope_counts.items())),
        "full_scope_snapshot_count": full_scope_count,
        "snapshot_count": requested_snapshot_count,
        "all_analyzed_expirations_have_full_strike_scope": (
            bool(requested_snapshot_count) and full_scope_count == requested_snapshot_count
        ),
        "coverage_status": (
            "full" if requested_snapshot_count and full_scope_count == requested_snapshot_count
            else "partial" if full_scope_count
            else "unavailable"
        ),
    }
    joint_decisions = joint_decisions_from_rank_rows(
        all_ranked, forecast_contexts=forecast_contexts, evaluation_time=resolved_evaluation_time,
        account_context_by_ticker=account_context_by_ticker,
        trading_contexts=trading_contexts,
    )
    for row in all_ranked:
        ticker = str(row.get('ticker') or '').upper()
        expiry = str(row.get('expiration') or '')
        decision = joint_decisions.get(f'{ticker}:{expiry}') or {}
        row['gates'] = _candidate_gate_audit(
            row,
            trading_contexts.get(ticker, {}),
            selection_scope=decision.get('selection_scope', 'independent_strategies'),
        )
    scan_result = {
        **snapshots,
        "joint_decision_by_ticker_expiry": joint_decisions,
        "strike_scan": strike_scan,
        "candidate_count": len(candidates),
        "underlying_price_lineage": underlying_price_lineage,
        "candidate_execution_quality": candidate_execution_quality,
        "ranked": ranked,
        "candidate_audit_schema": "full_ranked_candidate_rows_v1",
        "candidate_audit_gate_schema": "layered_decision_gates_v1",
        "candidate_audit_rows": all_ranked,
        "candidate_audit_row_count": len(all_ranked),
        "summary": summarize_rankings(ranked),
        "candidate_coverage": summarize_rankings(candidates),
        "ranking_method": (
            "strategy_scoped_contractual_ev_feature_rank" if any(
                row.get("ranking_eligibility") == "review_candidate"
                and row.get("ranking_score") is not None
                for row in all_ranked
            ) else "contractual_ev_diagnostic_only"
        ),
        "ranking_score_interpretation": (
            "strategy_scoped_contractual_ev_plus_delta_iv_hv_surface_liquidity_cost_and_risk; execution_gate_separate"
            if any(
                row.get("ranking_eligibility") == "review_candidate"
                and row.get("ranking_score") is not None
                for row in all_ranked
            ) else "incomplete_contractual_ev_or_feature_inputs; diagnostic_only"
        ),
        "ranking_scope": "within_strategy_only",
        "strategy_comparison_policy": "scores_not_comparable_across_strategies",
        "strategy_rankings": strategy_leaderboards,
        "top_3_by_strategy": {
            strategy: details.get("top_3", [])
            for strategy, details in strategy_leaderboards.items()
        },
        "market_data_quality_by_ticker_expiry": {
            key: payload.get("option_chain_quality") or payload.get("ibkr_market_data_quality") or {}
            for key, payload in snapshots.get("snapshots", {}).items()
            if isinstance(payload, dict)
        },
        "forecast_context": forecast_result,
        "trading_context_by_ticker": trading_contexts,
        "evaluation_time": resolved_evaluation_time,
        "forecast_coverage": {
            "available_count": sum(
                1 for row in candidates
                if row.get("annualized_volatility_source") == "forecast"
            ),
            "candidate_count": len(candidates),
            "ticker_expiry_count": len(forecast_contexts),
        },
         # Backward-compatible coverage remains execution-eligible coverage.
         # Diagnostic model coverage is reported separately and can be nonzero
         # while every row is correctly blocked for trading.
         "expected_value_coverage": {
             "available_count": execution_ev_coverage.get("available_count", 0),
             "candidate_count": len(candidates),
         },
         "expected_value_diagnostics": execution_ev_coverage,
        "diagnostic_expected_value_coverage": {
             "available_count": diagnostic_available,
             "candidate_count": len(candidates),
             "coverage_pct": round(diagnostic_available / len(candidates) * 100.0, 2) if candidates else 0.0,
             "status": "available" if diagnostic_available == len(candidates) and candidates else "partial" if diagnostic_available else "unavailable",
             "scope": "model_diagnostic_only",
        },
        "scan_algorithm": {
            "stage_1": "IBKR listed strike universe per ticker and expiration",
            "stage_2": "fast strategy feature screen using delta, IV/HV, surface, OI, volume, spread and capital terms",
            "stage_3": "full-universe strategy-scoped ranking with separate Top 3 per strategy",
            "compact_limit": int(limit),
            "compact_limit_applies_to": "ranked audit rows only",
            "full_universe_ranked": True,
            "full_candidate_rows_persisted": True,
            "read_only": True,
        },
     }
    from calculation_layer.snapshot_model_details import build_snapshot_model_details
    scan_result['snapshot_model_details'] = build_snapshot_model_details(scan_result)
    from calculation_layer.forecast_outcome_validation import build_forecast_validation_records
    scan_result['forecast_validation'] = build_forecast_validation_records(scan_result)
    return scan_result

def screen_and_rank(
    fetcher: Any,
    screening_results: Iterable[Any],
    expirations: Iterable[str],
    *,
    source: str = "external",
    current_prices: Dict[str, float] | None = None,
    current_price_sources: Dict[str, str] | None = None,
    current_price_freshness_by_ticker: Dict[str, str] | None = None,
    current_price_observed_at_by_ticker: Dict[str, str] | None = None,
    forecast_context_by_key: Dict[str, Any] | None = None,
    evaluation_time: Any = None,
    limit: int = 20,
    include_all_strikes: bool = True,
    snapshot_checkpoint_callback: Callable[[Dict[str, Any]], None] | None = None,
) -> Dict[str, Any]:
    """Normalize external screening rows, then run the read-only scanner."""
    screening = normalize_screening_results(screening_results, source=source)
    result = scan_and_rank(
        fetcher, screening["tickers"], expirations,
        current_prices=current_prices, current_price_sources=current_price_sources,
        current_price_freshness_by_ticker=current_price_freshness_by_ticker,
        current_price_observed_at_by_ticker=current_price_observed_at_by_ticker,
        forecast_context_by_key=forecast_context_by_key,
        evaluation_time=evaluation_time,
        limit=limit,
        include_all_strikes=include_all_strikes,
        snapshot_checkpoint_callback=snapshot_checkpoint_callback,
    )
    result["screening"] = screening
    return result


def _clamp_score(value: Any, low: float = 0.0, high: float = 100.0) -> float:
    number = _safe_float(value)
    if number is None:
        return (low + high) / 2.0
    return max(low, min(high, number))


def _percent_value(value: Any) -> float | None:
    number = _safe_float(value)
    if number is None:
        return None
    # IV/HV fields in IBKR snapshots are percentages, while a few normalized
    # payloads carry decimal volatility.  Normalize once at the ranking edge.
    return number * 100.0 if 0 < number <= 5.0 else number


def _delta_fit(strategy: str, delta: Any, user_reference_delta: Any = None) -> Dict[str, Any]:
    profile = _strategy_delta_profile(strategy)
    reference = _safe_float(user_reference_delta)
    if reference is not None and not 0 < reference <= 1:
        reference = None
    absolute_delta = _safe_float(delta)
    if absolute_delta is None:
        return {
            "score": None,
            "band": "unavailable",
            "absolute_delta": None,
            "ideal_band": [profile["ideal_min"], profile["ideal_max"]],
            "workable_band": [profile["workable_min"], profile["workable_max"]],
            "user_reference_delta": reference,
            "distance_to_user_reference": None,
            "source": "project_heuristic_delta_bands",
        }
    absolute_delta = abs(absolute_delta)
    if profile["ideal_min"] <= absolute_delta <= profile["ideal_max"]:
        band, book_score = "ideal_band", 100.0
    elif profile["workable_min"] <= absolute_delta <= profile["workable_max"]:
        band, book_score = "workable_band", 78.0
    elif profile["workable_min"] * 0.625 <= absolute_delta <= min(1.0, profile["workable_max"] * 1.2):
        band, book_score = "stretched_band", 50.0
    else:
        band, book_score = "outside_band", 20.0
    user_distance = abs(absolute_delta - reference) if reference is not None else None
    user_score = _clamp_score(100.0 - user_distance / 0.30 * 100.0) if user_distance is not None else None
    score = book_score if user_score is None else 0.70 * book_score + 0.30 * user_score
    return {
        "score": round(score, 4),
        "band": band,
        "absolute_delta": round(absolute_delta, 6),
        "ideal_band": [profile["ideal_min"], profile["ideal_max"]],
        "workable_band": [profile["workable_min"], profile["workable_max"]],
        "user_reference_delta": reference,
        "distance_to_user_reference": round(user_distance, 6) if user_distance is not None else None,
        "heuristic_band_score": round(book_score, 4),
        "user_reference_score": round(user_score, 4) if user_score is not None else None,
        "source": "project_heuristic_delta_bands",
    }


def _iv_hv_fit(strategy: str, row: Dict[str, Any]) -> Dict[str, Any]:
    # Explicit percentage fields stay percentages even when below 3%. Value
    # magnitude is not evidence that a declared percentage is a decimal IV.
    iv_pct = _safe_float(row.get('implied_volatility_percent'))
    if iv_pct is None:
        iv_decimal = decimal_vol(row.get('implied_volatility_decimal'))
        iv_pct = iv_decimal * 100 if iv_decimal is not None else _percent_value(row.get('implied_volatility'))
    hv_pct = _safe_float(row.get('realized_volatility_pct', row.get('historical_volatility')))
    ratio = iv_pct / hv_pct if iv_pct is not None and hv_pct and hv_pct > 0 else None
    if ratio is None:
        return {"score": None, "iv_percent": iv_pct, "realized_percent": hv_pct,
                "iv_hv_ratio": None, "context": "unavailable", "source": "option_quote_and_historical_volatility"}
    normalized = str(strategy or "").lower()
    if normalized.startswith("long_"):
        # Long premium prefers IV that is not rich relative to realized vol.
        score = 100.0 if ratio <= 0.85 else 80.0 if ratio <= 1.0 else 55.0 if ratio <= 1.25 else 30.0 if ratio <= 1.50 else 10.0
        context = "cheap_iv" if ratio <= 0.85 else "fair_iv" if ratio <= 1.10 else "rich_iv"
    else:
        # Short premium needs enough richness to compensate assignment and gap risk.
        score = 10.0 if ratio < 0.85 else 30.0 if ratio < 1.0 else 55.0 if ratio < 1.15 else 80.0 if ratio < 1.35 else 100.0
        context = "cheap_iv" if ratio < 0.85 else "fair_iv" if ratio < 1.15 else "rich_iv"
    return {"score": score, "iv_percent": round(iv_pct, 6), "realized_percent": round(hv_pct, 6),
            "iv_hv_ratio": round(ratio, 6), "context": context,
            "source": "option_quote_and_historical_volatility"}


def _surface_fit(strategy: str, row: Dict[str, Any]) -> Dict[str, Any]:
    dislocation = _safe_float(row.get("surface_dislocation_percent_points"))
    if dislocation is None:
        return {"score": None, "dislocation_percent_points": None, "context": "unavailable",
                "source": "volatility_surface"}
    normalized = str(strategy or "").lower()
    # Positive dislocation means rich versus the local surface anchor.
    if normalized.startswith("long_"):
        score = _clamp_score(50.0 - dislocation * 5.0)
        context = "cheap_to_surface" if dislocation < 0 else "rich_to_surface" if dislocation > 0 else "near_surface"
    else:
        score = _clamp_score(50.0 + dislocation * 5.0)
        context = "rich_to_surface" if dislocation > 0 else "cheap_to_surface" if dislocation < 0 else "near_surface"
    return {"score": round(score, 4), "dislocation_percent_points": round(dislocation, 6),
            "context": context, "source": "volatility_surface"}


def _liquidity_fit(row: Dict[str, Any]) -> Dict[str, Any]:
    oi = _safe_float(row.get("open_interest"))
    volume = _safe_float(row.get("volume"))
    spread = _safe_float(row.get("spread_pct"))
    oi_score = _clamp_score(math.log1p(max(0.0, oi)) / math.log1p(5000.0) * 100.0) if oi is not None else None
    volume_score = _clamp_score(math.log1p(max(0.0, volume)) / math.log1p(2500.0) * 100.0) if volume is not None else None
    if spread is None:
        spread_score = None
    elif spread <= 3:
        spread_score = 100.0
    elif spread <= 8:
        spread_score = 80.0
    elif spread <= 15:
        spread_score = 55.0
    elif spread <= 25:
        spread_score = 30.0
    else:
        spread_score = 10.0
    score = (
        0.35 * oi_score + 0.25 * volume_score + 0.40 * spread_score
        if oi_score is not None and volume_score is not None and spread_score is not None
        else None
    )
    return {
        "score": round(score, 4) if score is not None else None, "open_interest": oi, "volume": volume,
        "open_interest_score": round(oi_score, 4) if oi_score is not None else None,
        "volume_score": round(volume_score, 4) if volume_score is not None else None,
        "spread_score": round(spread_score, 4) if spread_score is not None else None,
        "missing_inputs": [
            name for name, value in (("open_interest", oi), ("volume", volume), ("spread_pct", spread))
            if value is None
        ],
        "open_interest_freshness": row.get("open_interest_freshness") or "unknown",
        "source": "ibkr_quote_open_interest_volume_spread",
    }


def _payoff_and_capital_terms(row: Dict[str, Any]) -> Dict[str, Any]:
    strategy = str(row.get("strategy") or "").lower()
    spot = _safe_float(row.get("current_price", row.get("underlying_price")))
    strike = _safe_float(row.get("strike"))
    premium = _safe_float(row.get("entry_premium"))
    multiplier = _safe_float(row.get("multiplier"))
    if multiplier is None or multiplier <= 0:
        multiplier = None
    contract_premium = premium * multiplier if premium is not None and multiplier else None
    if strike is not None and premium is not None:
        breakeven = strike + premium if strategy.endswith("call") else strike - premium
    else:
        breakeven = None
    if spot and spot > 0 and breakeven is not None:
        breakeven_move_pct = (breakeven - spot) / spot * 100.0
    else:
        breakeven_move_pct = None
    if strike is not None and spot and spot > 0:
        moneyness_pct = (strike - spot) / spot * 100.0
    else:
        moneyness_pct = None
    intrinsic = None
    if strike is not None and spot is not None:
        intrinsic = max(spot - strike, 0.0) if strategy.endswith("call") else max(strike - spot, 0.0)
    time_value = premium - intrinsic if premium is not None and intrinsic is not None else None
    max_profit = None
    max_loss = None
    max_profit_label = "unavailable"
    max_loss_label = "unavailable"
    if multiplier and strike is not None and premium is not None:
        if strategy == "long_call":
            max_loss, max_loss_label = contract_premium, "premium_paid"
            max_profit_label = "unlimited"
        elif strategy == "long_put":
            max_loss, max_loss_label = contract_premium, "premium_paid"
            max_profit = max(0.0, strike - premium) * multiplier
            max_profit_label = "strike_minus_premium_at_zero"
        elif strategy == "short_call":
            max_profit, max_profit_label = contract_premium, "premium_received"
            max_loss_label = "unlimited_without_coverage"
        elif strategy == "short_put":
            max_profit, max_profit_label = contract_premium, "premium_received"
            max_loss = max(0.0, strike - premium) * multiplier
            max_loss_label = "assignment_to_zero_before_costs"
    if strategy == "short_put" and strike is not None and multiplier:
        capital_required = strike * multiplier
        capital_status = "unknown_without_cash_or_margin_authorization"
    elif strategy == "short_call":
        capital_required = spot * multiplier if spot and multiplier else None
        capital_status = "unknown_without_covered_shares_or_margin_authorization"
    else:
        capital_required = contract_premium
        capital_status = "premium_debit" if strategy.startswith("long_") else "not_applicable"
    if capital_required and capital_required > 0 and contract_premium is not None:
        capital_efficiency = contract_premium / capital_required
    else:
        capital_efficiency = None
    # Debit and credit strategies do not share the same meaning of "cost".
    # Preserve premium/credit fields and expose an explicit capital figure for
    # the lowest-cost view instead of returning ``None`` for every short leg.
    if strategy.startswith("long_"):
        comparison_cost = contract_premium
        comparison_cost_label = "premium_debit"
        comparison_cost_basis = "observed_ask_premium"
    elif strategy == "short_put":
        comparison_cost = capital_required
        comparison_cost_label = "assignment_capital_required"
        comparison_cost_basis = "strike_times_multiplier_proxy"
    elif strategy == "short_call":
        comparison_cost = capital_required
        comparison_cost_label = "covered_share_or_margin_requirement"
        comparison_cost_basis = "spot_times_multiplier_proxy"
    else:
        comparison_cost = None
        comparison_cost_label = "unavailable"
        comparison_cost_basis = "unavailable"
    return {
        "entry_cost_per_contract": contract_premium if strategy.startswith("long_") else None,
        "entry_credit_per_contract": contract_premium if strategy.startswith("short_") else None,
        "comparison_cost_per_contract": round(comparison_cost, 2) if comparison_cost is not None else None,
        "comparison_cost_label": comparison_cost_label,
        "comparison_cost_basis": comparison_cost_basis,
        "breakeven_price": round(breakeven, 6) if breakeven is not None else None,
        "breakeven_move_pct": round(breakeven_move_pct, 6) if breakeven_move_pct is not None else None,
        "moneyness_pct": round(moneyness_pct, 6) if moneyness_pct is not None else None,
        "intrinsic_value_per_share": round(intrinsic, 6) if intrinsic is not None else None,
        "time_value_per_share": round(time_value, 6) if time_value is not None else None,
        "assignment_capital_required": round(capital_required, 2) if capital_required is not None else None,
        "assignment_capital_status": capital_status,
        "capital_efficiency": round(capital_efficiency, 8) if capital_efficiency is not None else None,
        "max_profit_per_contract": round(max_profit, 2) if max_profit is not None else None,
        "max_loss_per_contract": round(max_loss, 2) if max_loss is not None else None,
        "max_profit_label": max_profit_label,
        "max_loss_label": max_loss_label,
    }


def _model_fit(row: Dict[str, Any]) -> Dict[str, Any]:
    ev = _safe_float(row.get("contractual_expected_value_per_contract"))
    if ev is None:
        ev = _safe_float(row.get("expected_value_per_contract", row.get("expected_value")))
    ratio = _safe_float(row.get("contractual_expected_return_ratio"))
    if ratio is None:
        ratio = _safe_float(row.get("expected_return_ratio"))
    pop = _safe_float(row.get("contractual_probability_of_profit"))
    if pop is None:
        pop = _safe_float(row.get("probability_of_profit"))
    if ev is None or ratio is None or pop is None:
        return {
            "score": None, "expected_value_per_contract": ev,
            "expected_return_ratio": ratio, "probability_of_profit": pop,
            "source": row.get("expected_value_model") or "unavailable",
            "scope": "incomplete_inputs",
        }
    if ratio is not None:
        return_ratio_score = _clamp_score(50.0 + ratio * 50.0)
    elif ev is not None:
        return_ratio_score = _clamp_score(50.0 + ev / max(abs(ev), 1.0) * 20.0)
    else:
        return_ratio_score = 50.0
    pop_score = pop * 100.0 if pop is not None else 50.0
    score = 0.65 * return_ratio_score + 0.35 * pop_score
    return {
        "score": round(score, 4), "expected_value_per_contract": ev,
        "expected_return_ratio": ratio, "probability_of_profit": pop,
        "source": row.get("expected_value_model") or "unavailable",
        "scope": row.get("expected_value_scope") or "unavailable",
    }


def _enrich_ranking_features(item: Dict[str, Any]) -> Dict[str, Any]:
    row = dict(item)
    strategy = str(row.get("strategy") or row.get("strategy_name") or "unknown").strip().lower()
    row["strategy"] = strategy
    delta = _delta_fit(strategy, row.get("delta"))
    iv_hv = _iv_hv_fit(strategy, row)
    surface = _surface_fit(strategy, row)
    liquidity = _liquidity_fit(row)
    payoff = _payoff_and_capital_terms(row)
    model = _model_fit(row)
    row.update(payoff)
    row["delta_band"] = delta.get("band")
    row["delta_band_fit_score"] = delta.get("score")
    row["delta_selection"] = delta
    row["iv_hv_ratio"] = iv_hv.get("iv_hv_ratio")
    row["iv_hv_context"] = iv_hv.get("context")
    row["iv_hv_score"] = iv_hv.get("score")
    row["iv_hv_selection"] = iv_hv
    row["surface_score"] = surface.get("score")
    row["surface_selection"] = surface
    row["liquidity_score"] = liquidity.get("score")
    row["liquidity_selection"] = liquidity
    row["model_selection"] = model
    return row


def _ranking_input_gaps(row: Dict[str, Any]) -> List[str]:
    """Return fields required before a row can enter a strategy Top 3."""
    gaps: List[str] = []
    if _safe_float(row.get("contractual_expected_value_per_contract")) is None:
        if _safe_float(row.get("expected_value_per_contract")) is None:
            gaps.append("contractual_expected_value")
    if any(_safe_float(row.get(field)) is None for field in ("delta", "gamma", "theta", "vega")):
        gaps.append("greeks")
    if _safe_float(row.get("iv_hv_ratio")) is None:
        gaps.append("iv_hv")
    if _safe_float(row.get("surface_dislocation_percent_points")) is None:
        gaps.append("surface")
    liquidity = row.get("liquidity_selection") or {}
    for field in ("open_interest", "volume", "spread_pct"):
        if _safe_float(row.get(field)) is None:
            gaps.append("liquidity")
            break
    if not _has_provenance(row.get("greeks_source")):
        gaps.append("greeks_provenance")
    return list(dict.fromkeys(gaps))


_COST_QUOTE_BLOCKERS = {
    "stale_quote", "crossed_market", "one_sided_or_missing_quote",
    "exchange_provenance_missing", "quote_condition_unverified",
    "non_executable_quote_condition",
    "invalid_quote_value", "delayed_or_frozen_market_data", "outside_rth",
    "outside_rth_unverified", "wide_spread", "quote_freshness_unknown",
    "invalid_quote_timestamp", "invalid_quote_age", "underlying_quote_not_fresh",
    "stock_and_option_model_underlying_are_different_snapshots",
    "invalid_or_missing_entry_quote", "entry_price_below_intrinsic",
    "estimated_bid_ask", "data_quality_degraded",
}


def _has_comparable_entry_quote(row: Dict[str, Any]) -> bool:
    """Require a usable two-sided quote before comparing contract costs."""
    strategy = str(row.get("strategy") or "").lower()
    if strategy not in {"long_call", "long_put", "short_call", "short_put"}:
        return False
    bid, ask = _safe_float(row.get("bid")), _safe_float(row.get("ask"))
    if bid is None or ask is None or bid <= 0 or ask <= 0 or ask < bid:
        return False
    expected_basis = "ask" if strategy.startswith("long_") else "bid"
    entry_price = ask if expected_basis == "ask" else bid
    if row.get("entry_basis") != expected_basis:
        return False
    if _safe_float(row.get("entry_premium")) != entry_price:
        return False
    validation = _entry_price_validation(row, strategy=strategy)
    if validation.get("price_validation_status") != "valid":
        return False
    blockers = set(row.get("execution_block_reasons") or [])
    warnings = row.get("quote_quality_warnings") or []
    if isinstance(warnings, str):
        warnings = [warnings]
    blockers.update(warnings)
    quote_quality = row.get("quote_quality") or {}
    if isinstance(quote_quality, dict) and quote_quality.get("bid_ask_estimated") is True:
        blockers.add("estimated_bid_ask")
    if blockers & _COST_QUOTE_BLOCKERS:
        return False
    return _safe_float(row.get("comparison_cost_per_contract")) is not None

def rank_candidates(candidates: Iterable[Dict[str, Any]], limit: int = 20,
                    *, balance_coverage: bool = False) -> List[Dict[str, Any]]:
    rows = []
    for item in candidates or []:
        if not isinstance(item, dict) or item.get("status") not in {"priced", "available"}: continue
        row = _enrich_ranking_features(item)
        explicit_contractual_ev = _safe_float(row.get("contractual_expected_value_per_contract"))
        supplied_ev = _safe_float(row.get("expected_value_per_contract"))
        ev_verified = row.get("contractual_ev_verified") is True
        if not ev_verified and (explicit_contractual_ev is not None or supplied_ev is not None):
            # Refuse to trust caller-supplied EV (even contractual field names)
            # without ranker engine provenance (H-07).
            unverified_value = explicit_contractual_ev if explicit_contractual_ev is not None else supplied_ev
            row["diagnostic_expected_value_per_contract"] = unverified_value
            row["diagnostic_supplied_expected_value_per_contract"] = unverified_value
            row["diagnostic_expected_value_source"] = "caller_supplied_unverified"
            row["contractual_expected_value_per_contract"] = None
            row["expected_value_per_contract"] = None
            row["expected_value"] = None
        raw_ev = row.get("contractual_expected_value_per_contract") if ev_verified else None
        ev = _safe_float(raw_ev)
        quality = str(row.get("data_quality") or "partial").lower()
        quality_score = {
            "complete": 1.0, "good": .8, "partial": .5,
            "poor": .2, "low_liquidity": .2, "invalid": .0,
        }.get(quality, .3)
        spread = _safe_float(row.get("spread_pct"))
        spread_value = spread if spread is not None else 100.0
        # Sparse rows remain visible as diagnostics, but no fallback score may
        # make them eligible for a strategy Top 3.
        feature_ready = ev is not None
        legacy_score = (ev or 0.0) + quality_score * 10.0 - spread_value
        model = row.get("model_selection") or _model_fit(row)
        delta_score_value = _safe_float(row.get("delta_band_fit_score"))
        iv_score_value = _safe_float(row.get("iv_hv_score"))
        surface_score_value = _safe_float(row.get("surface_score"))
        liquidity_score_value = _safe_float(row.get("liquidity_score"))
        spread_score_value = _safe_float((row.get("liquidity_selection") or {}).get("spread_score"))
        delta_score = delta_score_value
        iv_score = iv_score_value
        surface_score = surface_score_value
        liquidity_score = liquidity_score_value
        spread_score = spread_score_value
        capital_efficiency = _safe_float(row.get("capital_efficiency"))
        capital_score = _clamp_score(50.0 + capital_efficiency * 500.0) if capital_efficiency is not None else None
        model_score_value = _safe_float(model.get("score"))
        model_score = model_score_value
        risk_penalty = 0.0
        strategy = str(row.get("strategy") or row.get("strategy_name") or "unknown").strip().lower()
        if strategy == "short_put" and row.get("assignment_capital_status", "").startswith("unknown"):
            risk_penalty += 5.0
        if strategy == "short_call" and row.get("assignment_capital_status", "").startswith("unknown"):
            risk_penalty += 5.0
        if quality in {"poor", "low_liquidity", "invalid"}:
            risk_penalty += 10.0
        ranking_gaps = _ranking_input_gaps(row)
        score = None
        if feature_ready and not ranking_gaps and all(
            value is not None
            for value in (model_score, delta_score, iv_score, surface_score,
                          liquidity_score, spread_score, capital_score)
        ):
            score = (
                0.38 * model_score
                + 0.16 * delta_score
                + 0.13 * iv_score
                + 0.07 * surface_score
                + 0.12 * liquidity_score
                + 0.08 * spread_score
                + 0.06 * capital_score
                - risk_penalty
            )
        # A score is meaningful only inside the same strategy.  A long call
        # spends the ask and a short call receives the bid, so putting their
        # dollar EV/quality scores in one undifferentiated leaderboard makes
        # two different payoffs look like equivalent trades.  Keep the legacy
        # score for compatibility, but attach an explicit strategy scope and
        # disposition to every row.
        execution_blocked = bool(row.get("execution_blocked", False))
        eligibility = str(row.get("ranking_eligibility") or "").strip().lower()
        if eligibility not in {"review_candidate", "diagnostic_only"}:
            eligibility = "diagnostic_only" if execution_blocked or ranking_gaps else "review_candidate"
        if ranking_gaps or score is None:
            eligibility = "diagnostic_only"
        row.update({
            "ranking_score": round(score, 4) if score is not None else None,
            "ranking_components": {
                "expected_value": ev,
                "data_quality": quality_score,
                "spread_penalty": spread_value,
                "model_score": round(model_score, 4) if model_score is not None else None,
                "delta_band_fit": round(delta_score, 4) if delta_score is not None else None,
                "iv_hv_fit": round(iv_score, 4) if iv_score is not None else None,
                "surface_fit": round(surface_score, 4) if surface_score is not None else None,
                "liquidity": round(liquidity_score, 4) if liquidity_score is not None else None,
                "spread_quality": round(spread_score, 4) if spread_score is not None else None,
                "capital_efficiency": round(capital_score, 4) if capital_score is not None else None,
                "risk_penalty": round(risk_penalty, 4),
            },
            "ranking_input_gaps": ranking_gaps,
            "ranking_method": (
                "execution_contractual_ev_feature_rank" if score is not None and eligibility == "review_candidate"
                else "diagnostic_contractual_ev_incomplete" if ev is not None
                else "quality_diagnostic_only"
            ),
            "ranking_score_interpretation": (
                "strategy_scoped_contractual_ev_plus_delta_iv_hv_surface_liquidity_cost_and_risk"
                if score is not None and ev is not None
                else "quality_and_spread_heuristic_not_expected_profit"
            ),
            "strategy_rank_group": strategy,
            "ranking_scope": f"within_strategy:{strategy}",
            "strategy_comparison_policy": "scores_not_comparable_across_strategies",
            "ranking_eligibility": eligibility,
            "ranking_bucket": (
                "diagnostic_only" if eligibility == "diagnostic_only"
                else "actionable_review"
            ),
            "ranking_disposition": (
                "do_not_treat_as_trade_recommendation"
                if eligibility == "diagnostic_only"
                else "review_candidate_requires_final_execution_checks"
            ),
        })
        row["diagnostic_supplied_expected_value_per_contract"] = row.get(
            "diagnostic_supplied_expected_value_per_contract"
        )
        rows.append(row)

    # Assign ranks independently for each strategy.  The returned list is
    # still a flat list for existing callers, but the fields below make it
    # impossible to mistake the first long row for the first short row.
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for row in rows:
        grouped.setdefault(str(row.get("strategy_rank_group") or "unknown"), []).append(row)
    for strategy, strategy_rows in grouped.items():
        reviewable_rows = [
            r for r in strategy_rows if r.get("ranking_eligibility") != "diagnostic_only"
        ]
        diagnostic_rows = [
            r for r in strategy_rows if r.get("ranking_eligibility") == "diagnostic_only"
        ]
        reviewable_rows.sort(
            key=lambda row: row.get("ranking_score")
            if row.get("ranking_score") is not None else -math.inf,
            reverse=True,
        )
        for rank, row in enumerate(reviewable_rows, 1):
            row["strategy_rank"] = rank
            row["strategy_candidate_count"] = len(reviewable_rows)
            row["strategy_top_flag"] = rank == 1
        for row in diagnostic_rows:
            row["strategy_rank"] = None
            row["strategy_candidate_count"] = len(reviewable_rows)
            row["strategy_top_flag"] = False

    def _eligibility_priority(row: Dict[str, Any]) -> int:
        # Reviewable rows are shown before diagnostic rows.  Diagnostic rows
        # remain in the artifact for auditability and are never discarded.
        return 1 if row.get("ranking_eligibility") == "diagnostic_only" else 0

    ordered = sorted(
        rows,
        key=lambda row: (
            _eligibility_priority(row),
            -float(row["ranking_score"] if row.get("ranking_score") is not None else -math.inf),
            str(row.get("strategy_rank_group") or ""),
            str(row.get("ticker") or ""),
            str(row.get("expiration") or ""),
            float(row.get("strike") or 0),
        ),
    )
    max_rows = max(1, int(limit))
    if not balance_coverage:
        return ordered[:max_rows]

    target_tickers = {
        str(row.get("ticker") or "").upper()
        for row in rows if row.get("ticker")
    }
    target_expiries = {
        str(row.get("expiration") or "")
        for row in rows if row.get("expiration")
    }
    target_strategies = {
        str(row.get("strategy") or "")
        for row in rows if row.get("strategy")
    }

    # Select equal strata quotas first so one symbol or strategy cannot consume
    # the entire limited audit sample; fill remaining slots by overall score.
    strata: Dict[tuple[str, str, str], List[Dict[str, Any]]] = {}
    for row in ordered:
        key = (
            str(row.get('ticker') or '').upper(),
            str(row.get('expiration') or ''),
            str(row.get('strategy') or ''),
        )
        strata.setdefault(key, []).append(row)
    selected: List[Dict[str, Any]] = []
    selected_ids: set[int] = set()
    stratum_counts: Counter[tuple[str, str, str]] = Counter()
    ticker_counts: Counter[str] = Counter()
    expiry_counts: Counter[str] = Counter()
    strategy_counts: Counter[str] = Counter()
    while len(selected) < max_rows:
        available = [
            (key, stratum_rows[stratum_counts[key]])
            for key, stratum_rows in strata.items()
            if stratum_counts[key] < len(stratum_rows)
        ]
        if not available:
            break
        key, candidate = min(
            available,
            key=lambda item: (
                ticker_counts[item[0][0]] >= math.ceil(max_rows / max(1, len(target_tickers))),
                strategy_counts[item[0][2]] >= math.ceil(max_rows / max(1, len(target_strategies))),
                expiry_counts[item[0][1]] >= math.ceil(max_rows / max(1, len(target_expiries))),
                ticker_counts[item[0][0]],
                strategy_counts[item[0][2]],
                expiry_counts[item[0][1]],
                stratum_counts[item[0]],
            -float(item[1].get("ranking_score") if item[1].get("ranking_score") is not None else -math.inf),
                item[0],
            ),
        )
        selected.append(candidate)
        selected_ids.add(id(candidate))
        stratum_counts[key] += 1
        ticker_counts[key[0]] += 1
        expiry_counts[key[1]] += 1
        strategy_counts[key[2]] += 1
    return sorted(
        selected,
        key=lambda row: row.get("ranking_score")
        if row.get("ranking_score") is not None else -math.inf,
        reverse=True,
    )

def summarize_rankings(ranked: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    groups: Dict[str, Dict[str, Any]] = {}
    strategy_groups: Dict[str, Dict[str, Any]] = {}
    for row in ranked or []:
        ticker = str(row.get("ticker") or "UNKNOWN")
        item = groups.setdefault(ticker, {"ticker": ticker, "row_count": 0, "candidate_count": 0, "strategies": {}, "expirations": set()})
        item["row_count"] += 1
        item["candidate_count"] += 1
        strategy = str(row.get("strategy") or row.get("strategy_name") or "unknown")
        item["strategies"][strategy] = item["strategies"].get(strategy, 0) + 1
        if row.get("expiration"): item["expirations"].add(str(row["expiration"]))
        strategy_item = strategy_groups.setdefault(strategy, {
            "strategy": strategy,
            "row_count": 0,
            "review_candidate_count": 0,
            "diagnostic_only_count": 0,
            "top_score": None,
            "top_ticker": None,
            "top_expiration": None,
        })
        strategy_item["row_count"] += 1
        if str(row.get("ranking_eligibility") or "").lower() == "diagnostic_only":
            strategy_item["diagnostic_only_count"] += 1
        else:
            strategy_item["review_candidate_count"] += 1
        score_value = _safe_float(row.get("ranking_score"))
        if score_value is not None and (
            strategy_item["top_score"] is None or score_value > strategy_item["top_score"]
        ):
            strategy_item["top_score"] = score_value
            strategy_item["top_ticker"] = row.get("ticker")
            strategy_item["top_expiration"] = row.get("expiration")
    for item in groups.values(): item["expirations"] = sorted(item["expirations"])
    return {"ticker_count": len(groups), "row_count": sum(item['row_count'] for item in groups.values()),
            "candidate_count": sum(item['candidate_count'] for item in groups.values()),
            "by_ticker": sorted(groups.values(), key=lambda x: x["ticker"]),
            # This is deliberately keyed by strategy rather than merged into
            # the ticker list.  Consumers can show four separate leaderboards
            # for long call/put and short call/put.
            "by_strategy": {
                key: value for key, value in sorted(strategy_groups.items())
            },
            "strategy_comparison_policy": "scores_not_comparable_across_strategies",
        }
