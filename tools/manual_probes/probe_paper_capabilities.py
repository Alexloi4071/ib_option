"""Collect read-only IBKR quote-condition and dividend capability evidence."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import math
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from data_layer.ibkr_client import IBKRClient, validate_ibkr_session_target
from ib_insync import Contract, IB, Stock


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Collect read-only Gateway quote and data-capability evidence."
    )
    mode_group = parser.add_mutually_exclusive_group(required=True)
    mode_group.add_argument("--live", action="store_const", const="live", dest="mode")
    mode_group.add_argument("--paper", action="store_const", const="paper", dest="mode")
    parser.add_argument("--ibkr-host", default=None)
    parser.add_argument("--ibkr-port", type=int, default=None)
    parser.add_argument("--output-dir", default="output/manual_probes")
    return parser.parse_args()


def _output_path(output_dir: str, mode: str) -> Path:
    directory = Path(output_dir)
    if not directory.is_absolute():
        directory = REPOSITORY_ROOT / directory
    directory.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    return directory / f"paper_capabilities_{mode}_{timestamp}.json"


def _number(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


async def _collect_probe(
    ib: IB,
    target: dict[str, Any],
    result: dict[str, Any],
    streams: list[Any],
) -> None:
    await ib.connectAsync(
        target["host"], target["port"], clientId=1917, timeout=5, readonly=True
    )
    result["connected"] = True
    ib.reqMarketDataType(1)

    stock = Stock("AAPL", "SMART", "USD")
    qualified = await asyncio.wait_for(ib.qualifyContractsAsync(stock), timeout=4)
    if not qualified:
        result["reason"] = "stock_contract_unavailable"
        return

    stock_ticker = ib.reqMktData(stock, "456", False, False)
    streams.append(stock)
    option_tickers = []
    for con_id in (927346994, 927347053):
        details = await asyncio.wait_for(
            ib.reqContractDetailsAsync(Contract(conId=con_id, exchange="SMART")),
            timeout=4,
        )
        if not details:
            continue
        contract = details[0].contract
        ticker = ib.reqMktData(contract, "100,101,106", False, False)
        streams.append(contract)
        option_tickers.append((contract, ticker))

    await asyncio.sleep(3)
    client = IBKRClient(
        mode=target["mode"],
        host=target["host"],
        port=target["port"],
        client_id=1917,
        ib_instance=ib,
        market_data_type=1,
    )
    client._stock_quote_monitors = {"AAPL": (stock, stock_ticker)}
    request_ids_before = ib.client._reqIdSeq
    first_schedule = client.get_discrete_dividends("AAPL")
    second_schedule = client.get_discrete_dividends("AAPL")
    result["dividend_read_additional_request_ids"] = (
        ib.client._reqIdSeq - request_ids_before
    )
    result["dividend_event_count"] = len(first_schedule)
    result["dividend_repeated_read_event_count"] = len(second_schedule)
    result["dividend_events"] = client._dividend_events_by_ticker.get("AAPL", [])

    for contract, ticker in [(stock, stock_ticker), *option_tickers]:
        result["quotes"].append({
            "symbol": contract.symbol,
            "sec_type": contract.secType,
            "con_id": contract.conId,
            "expiration": contract.lastTradeDateOrContractMonth,
            "strike": contract.strike,
            "right": contract.right,
            "market_data_type": ticker.marketDataType,
            "bid": _number(ticker.bid),
            "ask": _number(ticker.ask),
            "call_open_interest": _number(ticker.callOpenInterest),
            "put_open_interest": _number(ticker.putOpenInterest),
            "open_interest_as_of": None,
            "open_interest_as_of_status": "not_exposed_by_standard_ticker",
            "quote_condition": None,
            "quote_condition_status": "not_exposed_by_standard_ticker",
            "iv_decimal": (
                _number(ticker.modelGreeks.impliedVol)
                if ticker.modelGreeks
                else None
            ),
        })
    result["stream_count"] = len(streams)


def main() -> int:
    args = parse_args()
    target = validate_ibkr_session_target(
        mode=args.mode,
        host=args.ibkr_host,
        port=args.ibkr_port,
    )

    logging.disable(logging.CRITICAL)
    ib = IB()
    result: dict[str, Any] = {
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "purpose": "market_data_capability_only",
        "ibkr_session_stated_by_user": args.mode,
        "ibkr_mode": target["mode"],
        "ibkr_host": target["host"],
        "ibkr_port": target["port"],
        "client_count": 1,
        "connection_attempts": 1,
        "order_submission": "disabled",
        "read_only": True,
        "rth_acceptance": False,
        "connected": False,
        "error_codes": [],
        "quotes": [],
    }
    streams: list[Any] = []
    ib.errorEvent += lambda req_id, code, message, *rest: result["error_codes"].append(code)

    try:
        ib.run(asyncio.wait_for(_collect_probe(ib, target, result, streams), timeout=25))
    except Exception as exc:
        result["error_type"] = type(exc).__name__
        result["connected"] = result.get("connected", False)
    finally:
        if ib.isConnected():
            for contract in streams:
                ib.cancelMktData(contract)
            ib.disconnect()
        result["disconnected"] = not ib.isConnected()
        result["error_codes"] = sorted(set(result["error_codes"]))
        output_path = _output_path(args.output_dir, target["mode"])
        output_path.write_text(
            json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False),
            encoding="utf-8",
        )
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
        print(f"evidence_path={output_path}")

    return 0 if result["connected"] and result.get("disconnected") else 2


if __name__ == "__main__":
    raise SystemExit(main())
