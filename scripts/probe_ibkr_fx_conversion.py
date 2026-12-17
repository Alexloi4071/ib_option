"""Read-only IBKR FX conversion probe for portfolio-risk evidence."""

from __future__ import annotations

import argparse
import json
import math
import random
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from calculation_layer.portfolio_risk_evaluator import (
    apply_ibkr_margin_snapshot,
    evaluate_portfolio_risk,
    normalize_ibkr_positions,
)
from data_layer.ibkr_client import IBKRClient, validate_ibkr_session_target
from output_layer.output_manager import write_text_atomic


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
    parser = argparse.ArgumentParser(description="Probe read-only IBKR FX conversion rates.")
    parser.add_argument("--base-currency", default=None)
    parser.add_argument("--currencies", nargs="*", default=None)
    parser.add_argument("--output", default="output/paper_rth/ibkr_fx_conversion_probe.json")
    parser.add_argument("--timeout", type=positive_finite_float, default=4.0)
    parser.add_argument("--ibkr-mode", choices=("live", "paper"), default=None)
    parser.add_argument("--ibkr-host", default=None)
    parser.add_argument("--ibkr-port", type=valid_port, default=None)
    return parser.parse_args()


def _json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if hasattr(value, "item") and not isinstance(value, (str, bytes)):
        try:
            return _json_safe(value.item())
        except (TypeError, ValueError):
            pass
    if isinstance(value, float):
        return value if value == value and abs(value) != float("inf") else None
    if hasattr(value, "isoformat") and callable(value.isoformat):
        try:
            return value.isoformat()
        except (TypeError, ValueError):
            pass
    return value


def _position_identity(row: dict[str, Any]) -> dict[str, Any]:
    """Keep only contract identity and signed quantity in the inventory."""
    return {
        key: row.get(key)
        for key in (
            "symbol", "security_type", "quantity", "expiration", "strike",
            "option_type", "currency", "multiplier", "con_id",
        )
    }


def collect_connected_account_evidence(
    client: IBKRClient,
    *,
    base_currency: str | None = None,
    currencies: list[str] | None = None,
    timeout: float = 4.0,
) -> dict[str, Any]:
    """Collect read-only account/risk evidence on an existing IBKR session."""
    margin_snapshot = client.get_margin_snapshot()
    selected_base = str(
        base_currency or margin_snapshot.get("base_currency") or ""
    ).upper() or None
    positions_raw = client.ib.positions() or []
    portfolio_raw = client.ib.portfolio() or []
    option_greeks = client.get_option_position_greeks(positions_raw)
    positions = normalize_ibkr_positions(
        positions_raw,
        portfolio_items=portfolio_raw,
        option_greeks_by_con_id=option_greeks,
    )
    currency_set = {
        str(row.get("currency") or "").upper()
        for row in positions
        if row.get("currency")
    }
    currency_set.update(str(item).upper() for item in (currencies or []) if item)
    fx_context = client.get_fx_conversion_context(
        selected_base or "", sorted(currency_set), timeout=timeout
    )
    risk = evaluate_portfolio_risk(positions, fx_conversion=fx_context)
    risk = apply_ibkr_margin_snapshot(risk, margin_snapshot)
    option_positions = [
        row for row in positions
        if str(row.get("security_type") or "").upper() == "OPT"
    ]
    return {
        "status": "available" if fx_context.get("status") in {"available", "not_required"} else "blocked",
        "market_data": client.get_market_data_type(),
        "base_currency": selected_base,
        "currencies": sorted(currency_set),
        "fx_conversion": fx_context,
        "margin_snapshot": margin_snapshot,
        "position_count": len(positions),
        "option_position_count": len(option_positions),
        "positions": [_position_identity(row) for row in positions],
        "option_positions": [_position_identity(row) for row in option_positions],
        "portfolio_risk": risk,
        "warnings": list(fx_context.get("warnings") or []),
        "read_only": True,
        "order_submitted": False,
    }


def run(args: argparse.Namespace) -> dict[str, Any]:
    if args.ibkr_mode not in {"live", "paper"}:
        return {
            "schema_version": "ibkr_fx_conversion_probe_v1",
            "captured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "read_only": True, "order_submitted": False,
            "status": "connection_not_attempted",
            "reason": "no_ibkr_mode_stated",
        }
    target = validate_ibkr_session_target(
        mode=args.ibkr_mode, host=args.ibkr_host, port=args.ibkr_port,
    )
    client = IBKRClient(
        client_id=random.randint(2200, 2899),
        mode=target["mode"], host=target["host"], port=target["port"],
    )
    result: dict[str, Any] = {
        "schema_version": "ibkr_fx_conversion_probe_v1",
        "captured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "read_only": True,
        "order_submitted": False,
        "mode": target["mode"],
        "ibkr_session_stated_by_user": args.ibkr_mode,
        "host": client.host,
        "port": client.port,
        "client_id": client.client_id,
    }
    try:
        connected = bool(client.connect(timeout=10))
        result["connected"] = connected
        if not connected:
            result["status"] = "blocked"
            result["warnings"] = ["ibkr_connection_failed"]
            return result
        result.update(collect_connected_account_evidence(
            client,
            base_currency=args.base_currency,
            currencies=args.currencies,
            timeout=args.timeout,
        ))
    except Exception as exc:
        result["status"] = "blocked"
        result["warnings"] = [f"probe_error:{type(exc).__name__}:{exc}"]
    finally:
        client.disconnect()
    return result


def main() -> int:
    args = parse_args()
    result = _json_safe(run(args))
    output = Path(args.output)
    write_text_atomic(output, json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + "\n")
    print(f"output={output}")
    print(f"status={result.get('status')} fx_status={(result.get('fx_conversion') or {}).get('status')}")
    return 0 if result.get("status") == "available" else 2


if __name__ == "__main__":
    raise SystemExit(main())
