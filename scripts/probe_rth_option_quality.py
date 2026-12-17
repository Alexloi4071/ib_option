"""Collect read-only Paper/RTH option quality evidence from one ranking run.

The probe deliberately records unavailable fields instead of filling them from
local observation time.  It samples quote-condition support, requests direct
IBKR RTH bars, and rebuilds volatility-surface summaries from the ranking
artifact without submitting orders or requesting what-if margin.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from data_layer.data_policy import option_chain_rows
from data_layer.ibkr_client import IBKRClient, normalize_ibkr_expiration, validate_ibkr_session_target
from calculation_layer.module41_volatility_surface import VolatilitySurface
from calculation_layer.volatility_units import decimal_vol, percent_field_to_decimal
from output_layer.output_manager import write_text_atomic


def positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a whole number") from exc
    if number <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return number


def positive_finite_float(value: str) -> float:
    try:
        number = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a number") from exc
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError("must be finite and greater than zero")
    return number


def valid_port(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a whole number") from exc
    if not 1 <= number <= 65535:
        raise argparse.ArgumentTypeError("must be between 1 and 65535")
    return number


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Collect read-only IBKR Paper/RTH option quality evidence.")
    parser.add_argument("--ranking", required=True, help="Ranking artifact produced by run_cross_ticker_rank_scan.py")
    parser.add_argument("--output", required=True, help="Output JSON path")
    parser.add_argument("--tickers", nargs="+", default=[])
    parser.add_argument("--top-contracts", type=positive_int, default=12)
    parser.add_argument("--condition-timeout", type=positive_finite_float, default=1.0)
    parser.add_argument("--ibkr-mode", choices=("live", "paper"), default=None)
    parser.add_argument("--ibkr-host", default=None)
    parser.add_argument("--ibkr-port", type=valid_port, default=None)
    args = parser.parse_args()
    if Path(args.ranking).resolve() == Path(args.output).resolve():
        parser.error("--output must be separate from the ranking input")
    return args


def _json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if hasattr(value, "to_dict"):
        try:
            return _json_safe(value.to_dict("records"))
        except (TypeError, ValueError):
            pass
    if hasattr(value, "item") and not isinstance(value, (str, bytes)):
        try:
            return _json_safe(value.item())
        except (TypeError, ValueError):
            pass
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if hasattr(value, "isoformat") and callable(value.isoformat):
        try:
            return value.isoformat()
        except (TypeError, ValueError):
            pass
    return value


def _number(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _compact_expiry(value: Any) -> str:
    return normalize_ibkr_expiration(str(value)).get("ibkr", str(value).replace("-", ""))


def _sample_ranked_rows(rows: Iterable[Dict[str, Any]], limit: int) -> List[Dict[str, Any]]:
    """Take at most one contract per ticker/expiry/strategy before filling the sample."""
    selected: List[Dict[str, Any]] = []
    seen: set[str] = set()
    remaining: List[Dict[str, Any]] = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        identity = row.get("contract_identity") if isinstance(row.get("contract_identity"), dict) else {}
        con_id = identity.get("conId", row.get("conId", row.get("con_id")))
        key = f"{row.get('ticker')}:{row.get('expiration')}:{row.get('strategy')}:{con_id}"
        if key in seen:
            continue
        seen.add(key)
        remaining.append(row)
    for row in remaining:
        if len(selected) >= max(0, int(limit)):
            break
        selected.append(row)
    return selected


def _surface_summary(payload: Dict[str, Any], key: str, current_price: Any) -> Dict[str, Any]:
    ticker, _, expiry = str(key).partition(":")
    price = _number(current_price)
    if price is None or price <= 0:
        return {"key": key, "ticker": ticker, "expiration": expiry, "status": "unavailable",
                "reason": "underlying_price_unavailable", "source": "ranking_artifact"}
    rows: List[Dict[str, float]] = []
    fallback_dte = None
    try:
        expiry_date = datetime.strptime(expiry, "%Y-%m-%d").date()
        fallback_dte = max((expiry_date - datetime.now(timezone.utc).date()).days, 1)
    except ValueError:
        pass
    for side in ("calls", "puts"):
        contracts = payload.get(side) if isinstance(payload, dict) else None
        for contract in option_chain_rows(contracts):
            if not isinstance(contract, dict):
                continue
            strike = _number(contract.get("strike"))
            iv = decimal_vol(contract.get("implied_volatility_decimal"))
            if iv is None:
                iv = percent_field_to_decimal(contract.get("implied_volatility_percent"))
            if iv is None:
                iv = decimal_vol(contract.get("implied_volatility", contract.get("impliedVolatility")))
            dte = _number(contract.get("days_to_expiration")) or fallback_dte
            if strike is None or strike <= 0 or iv is None or iv <= 0 or dte is None or dte <= 0:
                continue
            rows.append({"strike": strike, "dte": dte, "implied_volatility": iv})
    if len(rows) < 5:
        return {"key": key, "ticker": ticker, "expiration": expiry, "status": "unavailable",
                "reason": "insufficient_valid_surface_points", "data_points": len(rows),
                "source": "ranking_artifact"}
    model = VolatilitySurface()
    fitted = bool(model.fit_surface(pd.DataFrame(rows), price))
    summary = model.describe(current_stock_price=price, dte=fallback_dte) if fitted else {}
    return {
        "key": key,
        "ticker": ticker,
        "expiration": expiry,
        "status": "available" if fitted else "unavailable",
        "source": "ranking_artifact_snapshot",
        "data_points": len(rows),
        "current_price": price,
        "query_dte": fallback_dte,
        "surface": summary,
        "reason": None if fitted else "surface_fit_failed",
    }


def _build_option_contract(row: Dict[str, Any]):
    from ib_insync import Option

    identity = row.get("contract_identity") if isinstance(row.get("contract_identity"), dict) else {}
    ticker = str(row.get("ticker") or identity.get("ticker") or "").upper()
    expiry = row.get("expiration") or identity.get("expiration")
    strike = _number(row.get("strike", identity.get("strike")))
    right = str(row.get("right") or identity.get("right") or "").upper()
    if not ticker or not expiry or strike is None or right not in {"C", "P"}:
        raise ValueError("incomplete_option_identity")
    multiplier = str(identity.get("multiplier") or row.get("multiplier") or "100")
    currency = str(identity.get("currency") or row.get("currency") or "USD")
    trading_class = identity.get("tradingClass") or row.get("tradingClass")
    contract = Option(ticker, _compact_expiry(expiry), strike, right, "SMART",
                      multiplier=multiplier, currency=currency)
    if trading_class:
        contract.tradingClass = str(trading_class)
    con_id = identity.get("conId", row.get("conId", row.get("con_id")))
    if _number(con_id) is not None:
        contract.conId = int(float(con_id))
    local_symbol = identity.get("localSymbol") or row.get("localSymbol") or row.get("local_symbol")
    if local_symbol:
        contract.localSymbol = str(local_symbol)
    return contract


def _intraday_probe(client: IBKRClient, ticker: str) -> Dict[str, Any]:
    attempts: List[Dict[str, Any]] = []
    for bar_size in ("15 mins", "30 mins", "1 hour"):
        try:
            frame = client.get_intraday_bars(ticker, bar_size=bar_size, duration="1 D")
        except Exception as exc:
            attempts.append({"bar_size": bar_size, "status": "error", "error": f"{type(exc).__name__}: {exc}"})
            continue
        if frame is None or frame.empty:
            attempts.append({"bar_size": bar_size, "status": "unavailable", "reason": "no_bars"})
            continue
        index = list(frame.index)
        return {
            "ticker": ticker,
            "status": "available",
            "source": "ibkr_reqHistoricalData",
            "rth_requested": True,
            "market_data": client.get_market_data_type(),
            "selected_bar_size": bar_size,
            "row_count": int(len(frame)),
            "first_bar": str(index[0]) if index else None,
            "last_bar": str(index[-1]) if index else None,
            "attempts": attempts,
        }
    return {"ticker": ticker, "status": "unavailable", "source": "ibkr_reqHistoricalData",
            "rth_requested": True, "market_data": client.get_market_data_type(), "attempts": attempts}


def collect_connected_quality(
    client: IBKRClient,
    ranking: Dict[str, Any],
    *,
    tickers: Iterable[str] | None = None,
    top_contracts: int = 12,
    condition_timeout: float = 1.0,
) -> Dict[str, Any]:
    """Collect RTH evidence through an already-connected IBKR client.

    Keeping this helper connection-free lets the RTH acceptance workflow use
    the exact same Paper session as the chain scan instead of reconnecting for
    quote-condition and intraday-bar probes.
    """
    market_data = client.get_market_data_type()
    result: Dict[str, Any] = {
        "schema_version": "rth_option_quality_probe_v1",
        "captured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "status": "blocked",
        "mode": "paper",
        "connected": True,
        "market_data": market_data,
        "read_only": True,
        "order_submitted": False,
        "governance": {
            "order_submission": "disabled", "what_if_requested": False,
            "label_apply": False, "outside_rth_data_is_blocking": True,
        },
    }
    is_rth = bool(client.is_rth())
    result["rth_gate"] = {
        "is_rth": is_rth,
        "market_data_type_code": (market_data or {}).get("code"),
        "accepted": bool(is_rth and (market_data or {}).get("code") == 1),
    }
    ticker_list = [str(item).upper() for item in (tickers or []) if item]
    if not ticker_list:
        ticker_list = sorted({
            str(item.get("ticker") or "").upper()
            for item in ranking.get("ranked") or []
            if isinstance(item, dict) and item.get("ticker")
        })
    ticker_list = list(dict.fromkeys(ticker_list))
    result["intraday"] = {}
    for ticker in ticker_list:
        context = (ranking.get("trading_context_by_ticker") or {}).get(ticker) or {}
        saved = context.get("intraday") or {}
        if saved.get("fetch_attempted") or context.get("historical_provider_requests_skipped"):
            result["intraday"][ticker] = {
                **saved, "ticker": ticker, "market_data": market_data,
                "request_mode": "reused_trading_context",
                "reuse_reference": f"trading_context_by_ticker.{ticker}.intraday_input",
            }
        else:
            result["intraday"][ticker] = _intraday_probe(client, ticker)

    ranked_rows = _sample_ranked_rows(ranking.get("ranked") or [], top_contracts)
    condition_results = []
    for row in ranked_rows:
        identity = row.get("contract_identity") if isinstance(row.get("contract_identity"), dict) else {}
        exchanges = list(dict.fromkeys(
            str(row[key]) for key in ("bid_exchange", "ask_exchange", "last_exchange")
            if row.get(key)
        ))
        quote_values = {
            "bid": row.get("bid"),
            "ask": row.get("ask"),
            "last": row.get("last"),
            "mark": row.get("mark"),
            "volume": row.get("volume"),
        }
        has_quote = any(value is not None for value in quote_values.values())
        item = {
            "ticker": row.get("ticker"), "expiration": row.get("expiration"),
            "strike": row.get("strike"), "right": identity.get("right") or row.get("right"),
            "strategy": row.get("strategy"), "con_id": identity.get("conId", row.get("conId", row.get("con_id"))),
            "quote_conditions": row.get("quote_condition") or [],
            "quote_condition_available": row.get("quote_condition_available") is True,
            "quote_condition_source": row.get("quote_condition_source") or "not_available_from_reqMktData",
            "exchange_provenance": exchanges,
            "quote_provenance": row.get("quote_provenance") or {},
            "read_only": True,
            "fallback_source": "ranking_artifact_option_chain_snapshot",
            "fallback_applied": True,
            "fallback_reason": "reuse_existing_chain_snapshot_without_duplicate_subscription",
            "request_mode": "reused_ranking_snapshot",
            "snapshot_quote": quote_values,
            "snapshot_quote_status": "available" if has_quote else "unavailable",
        }
        condition_results.append(item)
    result["quote_condition_probes"] = condition_results

    prices = ((ranking.get("ibkr_context") or {}).get("underlying_prices") or {})
    result["surface_term_structure"] = [
        _surface_summary(payload if isinstance(payload, dict) else {}, str(key), prices.get(str(key).split(":", 1)[0].upper()))
        for key, payload in (ranking.get("snapshots") or {}).items()
    ]
    result["ranking_coverage"] = {
        "generated_at": ranking.get("generated_at"),
        "requested_count": ranking.get("requested_count"),
        "snapshot_count": ranking.get("snapshot_count"),
        "candidate_count": ranking.get("candidate_count"),
        "forecast_coverage": ranking.get("forecast_coverage"),
        "expected_value_coverage": ranking.get("expected_value_coverage"),
        "market_data_quality_by_ticker_expiry": ranking.get("market_data_quality_by_ticker_expiry"),
        "ranked_rows_sampled": len(ranked_rows),
    }
    result["status"] = "completed" if result["rth_gate"]["accepted"] else "diagnostic_outside_rth_or_non_live"
    if not result["rth_gate"]["accepted"]:
        result["warnings"] = ["rth_live_gate_not_accepted; evidence remains diagnostic_only"]
    return result


def run(args: argparse.Namespace) -> Dict[str, Any]:
    ranking_path = Path(args.ranking)
    ranking: Dict[str, Any] = {}
    try:
        ranking = json.loads(ranking_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {
            "schema_version": "rth_option_quality_probe_v1", "status": "blocked",
            "reason": f"ranking_artifact_unreadable:{type(exc).__name__}:{exc}",
            "ranking": str(ranking_path), "read_only": True, "order_submitted": False,
        }
    mode = args.ibkr_mode
    if mode not in {"live", "paper"}:
        return {
            "schema_version": "rth_option_quality_probe_v1", "status": "connection_not_attempted",
            "reason": "no_ibkr_mode_stated", "ranking": str(ranking_path),
            "read_only": True, "order_submitted": False,
        }
    target = validate_ibkr_session_target(
        mode=mode, host=args.ibkr_host, port=args.ibkr_port,
    )
    client = IBKRClient(
        client_id=random.randint(3100, 3899), mode=target["mode"],
        host=target["host"], port=target["port"],
    )
    result: Dict[str, Any] = {
        "schema_version": "rth_option_quality_probe_v1",
        "captured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "status": "blocked", "mode": mode, "ibkr_session_stated_by_user": mode,
        "ranking": str(ranking_path),
        "read_only": True, "order_submitted": False,
        "governance": {
            "order_submission": "disabled", "what_if_requested": False,
            "label_apply": False, "outside_rth_data_is_blocking": True,
        },
    }
    try:
        try:
            connected = bool(client.connect(timeout=10))
        except Exception as exc:
            connected = False
            result["connection_error"] = f"{type(exc).__name__}: {exc}"
        result["connected"] = connected
        result["market_data"] = client.get_market_data_type() if connected else None
        if not connected:
            result["reason"] = "ibkr_connection_failed"
            return result
        result["rth_gate"] = {
            "is_rth": bool(client.is_rth()),
            "market_data_type_code": (result.get("market_data") or {}).get("code"),
            "accepted": bool(client.is_rth() and (result.get("market_data") or {}).get("code") == 1),
        }
        tickers = [str(item).upper() for item in (args.tickers or []) if item]
        if not tickers:
            tickers = sorted({str(item.get("ticker") or "").upper() for item in ranking.get("ranked") or [] if isinstance(item, dict) and item.get("ticker")})
        result["intraday"] = {ticker: _intraday_probe(client, ticker) for ticker in dict.fromkeys(tickers)}

        ranked_rows = _sample_ranked_rows(ranking.get("ranked") or [], args.top_contracts)
        condition_results = []
        for row in ranked_rows:
            identity = row.get("contract_identity") if isinstance(row.get("contract_identity"), dict) else {}
            item = {
                "ticker": row.get("ticker"), "expiration": row.get("expiration"),
                "strike": row.get("strike"), "right": identity.get("right") or row.get("right"),
                "strategy": row.get("strategy"), "con_id": identity.get("conId", row.get("conId", row.get("con_id"))),
            }
            try:
                probe = client.get_option_quote_conditions(
                    _build_option_contract(row), timeout=float(args.condition_timeout)
                )
                item.update(probe)
            except Exception as exc:
                item.update({"quote_condition_available": False, "quote_condition_source": "probe_error",
                             "error": f"{type(exc).__name__}: {exc}", "read_only": True})
            condition_results.append(item)
        result["quote_condition_probes"] = condition_results

        prices = ((ranking.get("ibkr_context") or {}).get("underlying_prices") or {})
        surfaces = []
        for key, payload in (ranking.get("snapshots") or {}).items():
            ticker = str(key).split(":", 1)[0].upper()
            surfaces.append(_surface_summary(payload if isinstance(payload, dict) else {}, str(key), prices.get(ticker)))
        result["surface_term_structure"] = surfaces
        result["ranking_coverage"] = {
            "generated_at": ranking.get("generated_at"),
            "requested_count": ranking.get("requested_count"),
            "snapshot_count": ranking.get("snapshot_count"),
            "candidate_count": ranking.get("candidate_count"),
            "forecast_coverage": ranking.get("forecast_coverage"),
            "expected_value_coverage": ranking.get("expected_value_coverage"),
            "market_data_quality_by_ticker_expiry": ranking.get("market_data_quality_by_ticker_expiry"),
            "ranked_rows_sampled": len(ranked_rows),
        }
        result["status"] = "completed" if result["rth_gate"]["accepted"] else "diagnostic_outside_rth_or_non_live"
        if not result["rth_gate"]["accepted"]:
            result["warnings"] = ["rth_live_gate_not_accepted; evidence remains diagnostic_only"]
    finally:
        client.disconnect()
    return result


def main() -> int:
    args = parse_args()
    result = _json_safe(run(args))
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    write_text_atomic(output, json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + "\n")
    print(f"output={output}")
    print(f"status={result.get('status')} rth={(result.get('rth_gate') or {}).get('accepted')}")
    return 0 if result.get("status") == "completed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
