"""Audit preserved IBKR contract identity, units and fetch counts offline.

This checks internal lineage and explicit units. It neither authenticates the
provider's prices nor accepts quote execution quality or empirical win rates.
"""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
import shlex
import subprocess
import sys
from typing import Any

from output_layer.output_manager import write_text_atomic


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return result if math.isfinite(result) else None


def _tested_commit() -> str | None:
    try:
        completed = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=Path(__file__).resolve().parents[1],
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    value = completed.stdout.strip()
    return value if len(value) == 40 else None


def _aware_time(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        result = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return result.astimezone(timezone.utc) if result.tzinfo else None


def audit_snapshot(payload: dict[str, Any]) -> dict[str, Any]:
    counts: Counter = Counter()
    errors: Counter = Counter()
    limits: Counter = Counter()
    examples: dict[str, list[dict[str, Any]]] = {}
    seen_ids: set[int] = set()
    gaps = []
    iv_differences = []
    model_stock_differences = []
    chain_observation_ranges = {}

    def issue(kind: str, key: str, row: dict, *, limitation: bool = False) -> None:
        (limits if limitation else errors)[kind] += 1
        examples.setdefault(kind, [])
        if len(examples[kind]) < 3:
            examples[kind].append({"chain": key, "con_id": row.get("conId"),
                                   "strike": row.get("strike"), "right": row.get("right")})

    snapshots = payload.get("snapshots")
    if not isinstance(snapshots, dict) or not snapshots:
        raise ValueError("Non-empty snapshots mapping required")
    generated = payload.get("generated_at")
    if generated and _aware_time(generated) is None:
        issue("generated_at_timezone_unverified", "report", {}, limitation=True)
    fetch_counts = payload.get("fetch_counts") or {}
    context = payload.get("ibkr_context") or {}
    stock_times = context.get("underlying_price_observed_at") or {}
    stock_prices = context.get('underlying_prices') or {}

    for key, chain in snapshots.items():
        ticker, separator, expiry = str(key).partition(":")
        if not separator or not ticker or not expiry or not isinstance(chain, dict):
            issue("invalid_chain_key_or_payload", str(key), {})
            continue
        if key not in fetch_counts:
            issue("fetch_count_unavailable", key, {}, limitation=True)
        elif fetch_counts[key] != 1:
            issue("fetch_count_not_one", key, {})
        counts["chains"] += 1
        chain_times = []
        if chain.get("expiration") != expiry:
            issue("chain_expiration_mismatch", key, {})
        for side, right in (("calls", "C"), ("puts", "P")):
            rows = chain.get(side)
            if not isinstance(rows, list) or not rows:
                issue("side_missing_or_empty", key, {})
                continue
            for row in rows:
                if not isinstance(row, dict):
                    issue("invalid_contract_row", key, {})
                    continue
                counts["contracts"] += 1
                identity = row.get("contract_identity") or {}
                strike = _number(row.get("strike"))
                contract_id = _number(row.get("conId"))
                if contract_id is None or contract_id <= 0 or not contract_id.is_integer():
                    issue("con_id_missing_or_invalid", key, row)
                elif int(contract_id) in seen_ids:
                    issue("duplicate_con_id", key, row)
                else:
                    seen_ids.add(int(contract_id))
                if strike is None or strike <= 0:
                    issue("strike_missing_or_invalid", key, row)
                for source in (row, identity):
                    if (str(source.get("ticker", "")).upper() != ticker.upper()
                            or source.get("expiration") != expiry
                            or source.get("right") != right
                            or _number(source.get("strike")) != strike):
                        issue("contract_identity_mismatch", key, row)
                        break
                if row.get("option_type") != ("call" if right == "C" else "put"):
                    issue("option_type_mismatch", key, row)

                for outer, inner in (("conId", "conId"), ("localSymbol", "localSymbol"),
                                     ("tradingClass", "tradingClass"), ("currency", "currency")):
                    if row.get(outer) != identity.get(inner):
                        issue("nested_identity_alias_mismatch", key, row)
                        break
                for a, b in (("conId", "con_id"), ("localSymbol", "local_symbol"),
                             ("tradingClass", "trading_class")):
                    if a in row and b in row and row[a] != row[b]:
                        issue("identity_alias_mismatch", key, row)
                multipliers = [_number(source.get("multiplier")) for source in (row, identity)]
                if (any(m is None or m <= 0 or not m.is_integer() for m in multipliers)
                        or multipliers[0] != multipliers[1]):
                    issue("multiplier_missing_invalid_or_conflicting", key, row)
                if row.get("currency") != "USD":
                    issue("unexpected_currency", key, row)
                osi = re.fullmatch(r"(.{1,6})\s*(\d{6})([CP])(\d{8})", str(row.get("localSymbol") or ""))
                if not osi:
                    issue("local_symbol_format_unverified", key, row, limitation=True)
                elif (osi[2] != expiry.replace("-", "")[2:] or osi[3] != right
                      or abs(int(osi[4]) / 1000 - (strike or 0)) > 1e-8):
                    issue("local_symbol_identity_mismatch", key, row)

                for field in ("bid", "ask", "mark_price", "markPrice", "last_price", "lastPrice",
                              "delta", "gamma", "theta", "vega", "rho", "volume", "open_interest",
                              "openInterest", "implied_volatility_percent", "implied_volatility_decimal"):
                    if row.get(field) is not None and _number(row[field]) is None:
                        issue("nonfinite_or_invalid_numeric", key, row)
                for a, b in (("open_interest", "openInterest"), ("mark_price", "markPrice"),
                             ("last_price", "lastPrice")):
                    if row.get(a) is not None and row.get(b) is not None:
                        x, y = _number(row[a]), _number(row[b])
                        if x is not None and y is not None and abs(x - y) > 1e-8:
                            issue("numeric_alias_mismatch", key, row)
                percent = _number(row.get("implied_volatility_percent"))
                decimal = _number(row.get("implied_volatility_decimal"))
                if percent is not None and decimal is not None:
                    counts["iv_pairs_checked"] += 1
                    iv_differences.append(abs(percent - decimal * 100))
                    # Existing saved DataFrames downcast each alias to float32.
                    # Allow that bounded representation error, not a unit-scale
                    # discrepancy. The audit still rejects decimal=25 vs 0.25.
                    if not math.isclose(percent, decimal * 100, rel_tol=2e-7, abs_tol=1e-7):
                        issue("iv_percent_decimal_conflict", key, row)
                else:
                    issue("explicit_iv_unit_pair_unavailable", key, row, limitation=True)
                for field in ("volume", "open_interest"):
                    number = _number(row.get(field))
                    counts[field + ("_zero" if number == 0 else "_missing" if number is None else "_positive")] += 1
                    if number is not None and (number < 0 or not number.is_integer()):
                        issue("liquidity_count_invalid", key, row)
                bid, ask = _number(row.get("bid")), _number(row.get("ask"))
                if bid is not None and ask is not None and bid >= 0 and ask > 0 and ask >= bid:
                    counts["two_sided_non_crossed"] += 1
                else:
                    counts["quote_side_incomplete_or_crossed"] += 1

                source = str(row.get("data_source") or chain.get("data_source") or "").lower()
                if not source.startswith("ibkr"):
                    issue("quote_source_not_ibkr", key, row)
                observed = _aware_time(row.get("quote_observed_at") or row.get("observed_at"))
                stock_quote = row.get('stock_quote_context')
                stock_quote = stock_quote if isinstance(stock_quote, dict) else {}
                stock_observed = _aware_time(
                    stock_quote.get('quote_observed_at') or stock_quote.get('observed_at')
                ) if stock_quote else _aware_time(stock_times.get(ticker))
                if observed:
                    chain_times.append(observed)
                if stock_quote:
                    counts['per_contract_stock_quote_context'] += 1
                    if stock_quote.get('additional_provider_requests') != 0:
                        issue('stock_quote_monitor_request_count_unverified', key, row, limitation=True)
                model_price = _number(row.get('underlying_price'))
                stock_price = _number(stock_quote.get('price') if stock_quote else stock_prices.get(ticker))
                if model_price is not None and stock_price is not None and stock_price > 0:
                    model_stock_differences.append(100 * (model_price-stock_price) / stock_price)
                if row.get('underlying_price_timestamp_status') == 'local_capture_time_only':
                    counts['model_computation_timestamp_unavailable'] += 1
                if row.get('theta_day_count_basis_verified') is not True and row.get('theta') is not None:
                    issue('theta_day_basis_unverified', key, row, limitation=True)
                if observed is None:
                    issue("quote_observation_time_unverified", key, row, limitation=True)
                if observed and stock_observed:
                    gap = abs((observed - stock_observed).total_seconds())
                    gaps.append(gap)
                    if gap > 30:
                        counts["stock_option_observation_gap_gt_30s"] += 1
                if not row.get("source_timestamp"):
                    counts["provider_quote_timestamp_unavailable"] += 1
                if row.get("open_interest_as_of") is None:
                    issue("oi_asof_unavailable", key, row, limitation=True)
                if row.get("quote_condition_available") is not True:
                    issue("quote_condition_unavailable", key, row, limitation=True)
                if row.get("underlying_shares_per_contract") is None:
                    issue("share_deliverable_unverified", key, row, limitation=True)

        chain_observation_ranges[key] = {
            'first': min(chain_times).isoformat() if chain_times else None,
            'last': max(chain_times).isoformat() if chain_times else None,
        }

    return {"schema_version": "saved_option_lineage_audit_v1",
            "audited_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "status": "fail" if errors else "numeric_lineage_pass_with_limitations" if limits else "numeric_lineage_pass",
            "counts": dict(counts), "error_counts": dict(errors), "limitation_counts": dict(limits),
            "examples": examples, "fetch_counts": fetch_counts,
            'chain_observation_ranges': chain_observation_ranges,
            'option_model_vs_stock_price_difference_pct': {
                'min': min(model_stock_differences) if model_stock_differences else None,
                'max': max(model_stock_differences) if model_stock_differences else None,
                'count': len(model_stock_differences),
                'interpretation': 'different_observations_not_verified_provider_price_error',
            },
            "stock_option_observation_gap_seconds": {"min": min(gaps) if gaps else None,
                                                       "max": max(gaps) if gaps else None},
            "iv_alias_precision": {"relative_tolerance": 2e-7, "absolute_tolerance_percent_points": 1e-7,
                                   "max_observed_abs_difference_percent_points": max(iv_differences) if iv_differences else None,
                                   "basis": "independent_float32_alias_storage"},
            "scope": "internal_contract_identity_explicit_units_and_saved_fetch_counts",
            "provider_price_truth_verified": False, "execution_quality_accepted": False,
            "empirical_probability_accepted": False, "external_network_requests": 0}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--run-log", type=Path)
    args = parser.parse_args()
    run_log = args.run_log or args.output.with_suffix(".run.log")
    protected_paths = (args.source, args.output, run_log)
    if len({path.resolve() for path in protected_paths}) != len(protected_paths):
        parser.error("source, output, and run-log paths must be separate")
    raw = args.source.read_bytes()
    result = audit_snapshot(json.loads(raw.decode("utf-8")))
    result.update(
        source_file=str(args.source.resolve()),
        source_sha256=hashlib.sha256(raw).hexdigest(),
        provenance={
            "tested_commit": _tested_commit(),
            "command": shlex.join(sys.argv),
            "run_log": str(run_log.resolve()),
            "hash_basis": "raw committed bytes; output/** is marked -text in .gitattributes",
        },
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    write_text_atomic(args.output, json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
    write_text_atomic(
        run_log,
        f"tested_commit={result['provenance']['tested_commit']}\n"
        f"command={result['provenance']['command']}\n"
        f"artifact={args.output.resolve()}\n"
        f"status={result['status']}\n",
    )
    print(json.dumps({key: result[key] for key in ("status", "counts", "error_counts", "limitation_counts",
                                                  "stock_option_observation_gap_seconds")}, ensure_ascii=True, indent=2))
    return 1 if result["error_counts"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
