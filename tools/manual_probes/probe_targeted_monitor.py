"""Read-only AAPL quote and local-model fallback capability probe."""

from __future__ import annotations

import argparse
import copy
import json
import logging
import math
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from calculation_layer.american_option_pricer import AmericanOptionPricer
from data_layer.data_fetcher import DataFetcher
from data_layer.ibkr_client import IBKRClient, validate_ibkr_session_target
from ib_insync import Option


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Collect read-only AAPL option and stock-monitor evidence."
    )
    mode_group = parser.add_mutually_exclusive_group(required=True)
    mode_group.add_argument("--live", action="store_const", const="live", dest="mode")
    mode_group.add_argument("--paper", action="store_const", const="paper", dest="mode")
    parser.add_argument("--ibkr-host", default=None)
    parser.add_argument("--ibkr-port", type=int, default=None)
    parser.add_argument("--expiration", required=True, help="Option expiration YYYY-MM-DD (must not be expired)")
    parser.add_argument("--strike", type=float, required=True, help="Option strike price")
    parser.add_argument("--output-dir", default="output/manual_probes")
    return parser.parse_args()


def _output_path(output_dir: str, mode: str) -> Path:
    directory = Path(output_dir)
    if not directory.is_absolute():
        directory = REPOSITORY_ROOT / directory
    directory.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    return directory / f"targeted_monitor_{mode}_{timestamp}.json"


def _is_valid_quote_number(value: Any) -> bool:
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def main() -> int:
    args = parse_args()
    exp_date = datetime.strptime(args.expiration, "%Y-%m-%d").date()
    if exp_date < datetime.now(timezone.utc).date():
        print(f"ERROR: expiration {args.expiration} is already expired (H-17).", file=sys.stderr)
        return 2
    exp_compact = exp_date.strftime("%Y%m%d")
    exp_iso = exp_date.isoformat()
    target = validate_ibkr_session_target(
        mode=args.mode,
        host=args.ibkr_host,
        port=args.ibkr_port,
    )

    logging.getLogger("ib_insync").setLevel(logging.WARNING)
    result: dict[str, Any] = {
        "started_at": datetime.now(timezone.utc).isoformat(),
        "ibkr_session_stated_by_user": args.mode,
        "ibkr_mode": target["mode"],
        "ibkr_host": target["host"],
        "ibkr_port": target["port"],
        "read_only": True,
        "order_submission": "disabled",
        "scope": "single_contract_monitor_and_local_model_integration",
        "errors": [],
        "requests": [],
        "cancellations": [],
    }
    client = IBKRClient(
        mode=target["mode"],
        client_id=1541,
        host=target["host"],
        port=target["port"],
    )
    option = None
    option_active = False

    try:
        if not client.connect(timeout=10):
            raise RuntimeError(f"{target['mode']}_connection_failed")

        original_request = client.ib.reqMktData
        original_cancel = client.ib.cancelMktData

        def traced_request(contract: Any, *args: Any, **kwargs: Any) -> Any:
            result["requests"].append({
                "secType": contract.secType,
                "conId": contract.conId,
                "generic_ticks": args[0] if args else kwargs.get("genericTickList"),
            })
            return original_request(contract, *args, **kwargs)

        def traced_cancel(contract: Any, *args: Any, **kwargs: Any) -> Any:
            result["cancellations"].append({
                "secType": contract.secType,
                "conId": contract.conId,
            })
            return original_cancel(contract, *args, **kwargs)

        client.ib.reqMktData = traced_request
        client.ib.cancelMktData = traced_cancel
        result["stock_subscription"] = client.start_stock_quote_monitor("AAPL")

        option = Option(
            "AAPL", exp_compact, float(args.strike), "C", "SMART", currency="USD", multiplier="100"
        )
        client.ib.qualifyContracts(option)
        ticker = client.ib.reqMktData(option, "100,101,106", False, False)
        option_active = True

        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            client.ib.sleep(0.2)
            if (
                _is_valid_quote_number(ticker.bid)
                and ticker.bid > 0
                and _is_valid_quote_number(ticker.ask)
                and ticker.ask >= ticker.bid
            ):
                break

        raw_snapshot = client._convert_ticker_to_option_snapshot(
            option, "AAPL", exp_iso
        )
        result["raw_snapshot"] = raw_snapshot
        result["market_data"] = client.get_market_data_type()
        schedule = client.get_discrete_dividends("AAPL")
        result["dividend_schedule"] = schedule
        result["requests_after_dividend_read"] = copy.deepcopy(result["requests"])
        result["cancellations_after_dividend_read"] = copy.deepcopy(result["cancellations"])

        if result["cancellations"]:
            result["errors"].append("dividend_reader_cancelled_active_stream")
        stock_requests = [item for item in result["requests"] if item["secType"] == "STK"]
        if len(stock_requests) != 1:
            result["errors"].append("stock_stream_request_count_not_one")
        if not schedule:
            result["errors"].append("dividend_schedule_missing_not_assumed_zero")

        shadow = copy.deepcopy(raw_snapshot)
        result["shadow_reason"] = (
            "Remove model IV/Greeks from a copy of the quote to exercise local "
            "fallback; raw provider values remain unchanged."
        )
        for field in (
            "delta", "gamma", "theta", "vega", "implied_volatility",
            "impliedVolatility", "implied_volatility_percent",
            "implied_volatility_decimal",
        ):
            shadow[field] = None
        shadow["iv_source"] = None
        shadow["iv_source_raw"] = None
        shadow["iv_source_effective"] = None

        if not result["errors"]:
            fetcher = DataFetcher(
                use_ibkr=True,
                ibkr_client=client,
                initialize_optional_clients=False,
            )
            fetcher.get_discrete_dividends = lambda symbol: schedule
            fetcher._last_discrete_dividends_source = (
                "IBKR_monitor_next_dividend_with_projected_quarters"
            )
            request_count_before_model = len(result["requests"])
            result["local_counts"] = fetcher._enrich_ibkr_snapshot_calculations(
                {"calls": [shadow], "puts": [], "data_source": "ibkr_snapshot"},
                ticker="AAPL",
                expiration=exp_iso,
                current_price=1.0,
            )
            result["local_calculation_additional_market_requests"] = (
                len(result["requests"]) - request_count_before_model
            )
            result["shadow_local_snapshot"] = shadow
            metadata = shadow.get("calculation_metadata") or {}
            stock_context = raw_snapshot.get("stock_quote_context") or {}
            if metadata.get("stock_price") != stock_context.get("price"):
                result["errors"].append(
                    "local_model_did_not_use_contract_stock_observation"
                )
            if not metadata or shadow.get("iv_source") != "local_calculator_fallback":
                result["errors"].append("local_iv_not_calculated")
            else:
                repriced = AmericanOptionPricer().calculate_american_price(
                    stock_price=metadata["stock_price"],
                    strike_price=shadow["strike"],
                    risk_free_rate=metadata["risk_free_rate"],
                    time_to_expiration=metadata["time_to_expiration_years"],
                    volatility=shadow["implied_volatility_decimal"],
                    option_type="call",
                    discrete_dividends=metadata["discrete_dividend_schedule"],
                    steps=150,
                ).american_price
                result["midpoint_reprice_absolute_error"] = abs(
                    repriced - metadata["midpoint_price"]
                )
                if result["midpoint_reprice_absolute_error"] > 0.02:
                    result["errors"].append("local_iv_reprice_error_exceeds_2_cents")
    except Exception as exc:
        result["errors"].append(f"{type(exc).__name__}:{exc}")
    finally:
        if option_active:
            client.ib.cancelMktData(option)
        client.disconnect()

    result["status"] = "pass" if not result["errors"] else "blocked_or_fail"
    result["finished_at"] = datetime.now(timezone.utc).isoformat()
    output_path = _output_path(args.output_dir, target["mode"])
    output_path.write_text(
        json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False, default=str),
        encoding="utf-8",
    )
    print(json.dumps({
        key: result.get(key)
        for key in (
            "status", "errors", "requests", "cancellations", "local_counts",
            "midpoint_reprice_absolute_error", "local_calculation_additional_market_requests",
        )
    }, indent=2))
    print(f"evidence_path={output_path}")
    return 0 if result["status"] == "pass" else 2


if __name__ == "__main__":
    raise SystemExit(main())
