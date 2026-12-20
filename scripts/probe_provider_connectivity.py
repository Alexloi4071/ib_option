"""Read-only provider smoke probe; this does not accept trading data or formulas.

Uses existing Finviz cache/cooldown, ordinary Finnhub endpoints, and one Paper
API connection attempt. Outputs omit credentials, raw URLs, and account data.
"""

from __future__ import annotations

import argparse
import json
import logging
import math
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from output_layer.output_manager import write_text_atomic


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def valid_port(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a whole number") from exc
    if not 1 <= number <= 65535:
        raise argparse.ArgumentTypeError("must be between 1 and 65535")
    return number


def probe_finviz() -> dict:
    from config.settings import settings
    from data_layer.finviz_scraper import FinvizScraper
    from data_layer.utils.retry_handler import RetryConfig, RetryHandler

    if not settings.ENABLE_FINVIZ:
        return {"status": "disabled", "network_requests": 0}
    scraper = FinvizScraper(retry_handler=RetryHandler(RetryConfig(max_retries=0)))
    before = scraper.get_stats()
    http_statuses = []
    content_encodings = []
    original_get = scraper.session.get

    def tracked_get(*args, **kwargs):
        kwargs["timeout"] = (4, 8)
        response = original_get(*args, **kwargs)
        http_statuses.append(response.status_code)
        content_encodings.append(response.headers.get('Content-Encoding') or 'identity')
        return response

    scraper.session.get = tracked_get
    try:
        payload = scraper.get_stock_fundamentals("AAPL")
        after = scraper.get_stats()
        fields = [name for name in ("price", "pe", "eps_ttm", "market_cap", "beta")
                  if isinstance(payload, dict) and isinstance(payload.get(name), (int, float))
                  and math.isfinite(payload[name])]
        status = "available" if fields else "unavailable"
        if after["cooldown_remaining_seconds"] > 0:
            status = "access_blocked" if http_statuses else "cooldown_active"
        return {
            "status": status,
            "network_requests": after["request_count"] - before["request_count"],
            "http_statuses": http_statuses,
            "content_encodings": content_encodings,
            "cache_reused": after["request_count"] == before["request_count"] and payload is not None,
            "cooldown_remaining_seconds": after["cooldown_remaining_seconds"],
            "finite_fields": fields,
            "scope": "supplemental_fundamentals_only",
        }
    finally:
        scraper.session.close()


def probe_finnhub() -> dict:
    import requests
    from config.settings import settings

    if not settings.FINNHUB_API_KEY:
        return {"status": "not_configured", "network_requests": 0}
    now = datetime.now(timezone.utc)
    date_from = (now - timedelta(days=30)).strftime("%Y-%m-%d")
    date_to = (now + timedelta(days=30)).strftime("%Y-%m-%d")
    endpoints = [
        ("quote", "quote", {"symbol": "AAPL"}),
        ("candles", "stock/candle", {"symbol": "AAPL", "resolution": "D",
            "from": int((now - timedelta(days=15)).timestamp()), "to": int(now.timestamp())}),
        ("earnings", "calendar/earnings", {"symbol": "AAPL", "from": date_from, "to": date_to}),
        ("dividends", "stock/dividend", {"symbol": "AAPL", "from": date_from, "to": date_to}),
    ]
    results = {}
    with requests.Session() as session:
        session.headers["X-Finnhub-Token"] = settings.FINNHUB_API_KEY
        for name, endpoint, params in endpoints:
            started = time.monotonic()
            entry = {}
            try:
                response = session.get("https://finnhub.io/api/v1/" + endpoint,
                                       params=params, timeout=(4, 8))
                entry["http_status"] = response.status_code
                if response.status_code != 200:
                    entry["status"] = {401: "authentication_failed", 403: "access_denied",
                                       429: "rate_limited"}.get(response.status_code, "http_error")
                else:
                    payload = response.json()
                    if isinstance(payload, dict) and payload.get("error"):
                        entry["status"] = "provider_error"
                    elif name == "quote":
                        valid = (isinstance(payload, dict)
                                 and isinstance(payload.get("c"), (int, float))
                                 and math.isfinite(payload["c"]) and payload["c"] > 0
                                 and isinstance(payload.get("t"), (int, float)) and payload["t"] > 0)
                        entry["status"] = "available" if valid else "schema_unverified"
                        if valid:
                            stamp = datetime.fromtimestamp(payload["t"], timezone.utc)
                            entry["provider_timestamp"] = stamp.isoformat()
                            entry["age_seconds"] = round((now - stamp).total_seconds())
                    elif name == "candles":
                        entry["status"] = "schema_unverified"
                        if isinstance(payload, dict):
                            arrays = [payload.get(key) for key in ("t", "o", "h", "l", "c", "v")]
                            if payload.get("s") == "no_data":
                                entry["status"] = "empty"
                            elif payload.get("s") == "ok" and all(isinstance(a, list) for a in arrays):
                                entry["status"] = "available" if len({len(a) for a in arrays}) == 1 and arrays[0] else "schema_unverified"
                                entry["bar_count"] = len(arrays[0])
                    else:
                        rows = payload.get("earningsCalendar") if name == "earnings" and isinstance(payload, dict) else payload
                        entry["status"] = ("available" if rows else "empty") if isinstance(rows, list) else "schema_unverified"
                        if isinstance(rows, list):
                            entry["row_count"] = len(rows)
            except Exception as exc:
                entry.update(status="request_failed", error_type=type(exc).__name__)
            entry["elapsed_seconds"] = round(time.monotonic() - started, 3)
            results[name] = entry
    return {"configured": True, "network_requests": len(endpoints), "endpoints": results,
            "scope": "direct_api_smoke_not_full_DataFetcher_integration",
            "freshness_accepted": False}


def probe_session(mode: str | None = None, host: str | None = None, port: int | None = None) -> dict:
    from data_layer.ibkr_client import IB, validate_ibkr_session_target

    if mode not in {'live', 'paper'}:
        return {
            "status": "connection_not_attempted",
            "reason": "no_ibkr_mode_stated",
            "read_only": True,
            "order_submitted": False,
        }
    target = validate_ibkr_session_target(mode=mode, host=host, port=port)

    ib = IB()
    ib.RequestTimeout = 6
    result = {"mode": target['mode'], "ibkr_session_stated_by_user": mode,
              "host": target['host'], "port": target['port'],
              "client_id": 2716, "connection_attempts": 1,
              "scope": "api_handshake_and_server_time_only", "market_data_accepted": False}
    try:
        ib.connect(target['host'], target['port'], clientId=2716,
                   timeout=6, readonly=True)
        result.update(status="connected", server_version=ib.client.serverVersion(),
                      server_time=ib.reqCurrentTime().isoformat())
    except Exception as exc:
        result.update(status="connection_failed", error_type=type(exc).__name__)
        if isinstance(exc, OSError):
            result["os_error_code"] = getattr(exc, "winerror", None) or exc.errno
    finally:
        ib.disconnect()
        result["disconnected"] = not ib.isConnected()
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--ibkr-mode", choices=("live", "paper"), default=None)
    parser.add_argument("--ibkr-host", default=None)
    parser.add_argument("--ibkr-port", type=valid_port, default=None)
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)
    started = time.monotonic()
    result = {"schema_version": "provider_connectivity_smoke_v1", "captured_at": utc_now(),
              "read_only": True, "order_submitted": False, "calculation_accepted": False}
    for name, probe in (("finviz", probe_finviz), ("finnhub", probe_finnhub)):
        probe_start = time.monotonic()
        try:
            result[name] = probe()
        except Exception as exc:
            result[name] = {"status": "probe_failed", "error_type": type(exc).__name__}
        result[name]["elapsed_seconds"] = round(time.monotonic() - probe_start, 3)
    probe_start = time.monotonic()
    try:
        result["ibkr"] = probe_session(
            mode=args.ibkr_mode, host=args.ibkr_host, port=args.ibkr_port,
        )
    except Exception as exc:
        result["ibkr"] = {"status": "probe_failed", "error_type": type(exc).__name__}
    result["ibkr"]["elapsed_seconds"] = round(time.monotonic() - probe_start, 3)
    result["elapsed_seconds"] = round(time.monotonic() - started, 3)
    result["completed_at"] = utc_now()
    write_text_atomic(args.output, json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(result, ensure_ascii=True, indent=2))
    failed_statuses = {"probe_failed", "connection_failed"}
    any_failed = any(
        isinstance(result.get(key), dict) and result[key].get("status") in failed_statuses
        for key in ("finviz", "finnhub", "ibkr")
    )
    return 1 if any_failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
