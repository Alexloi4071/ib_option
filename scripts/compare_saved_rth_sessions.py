"""Compare saved option quotes for the same contracts across two RTH dates.

This is a read-only market-data comparison. It does not produce PnL labels,
validate fills, calibrate probabilities, or approve recommendations.
"""

from __future__ import annotations

import argparse
from datetime import date, datetime, timezone
import json
import math
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from output_layer.output_manager import write_text_atomic


EASTERN = ZoneInfo("America/New_York")
NUMERIC_FIELDS = (
    "bid", "ask", "last", "last_price", "mark", "mark_price",
    "underlying_price", "delta", "gamma", "theta", "vega", "rho",
    "implied_volatility_percent", "implied_volatility_decimal",
    "volume", "open_interest",
)
PROVENANCE_FIELDS = (
    "market_data_type", "outside_rth", "quote_condition_available",
    "quote_condition", "quote_condition_source", "quote_condition_status",
    "open_interest_source", "open_interest_as_of", "open_interest_as_of_status",
    "open_interest_freshness", "open_interest_observed_at", "greeks_source",
    "iv_source", "source_timestamp", "source_timestamp_status",
    "quote_observed_at", "exchange_resolution_status",
    "underlying_shares_per_contract", "underlying_shares_per_contract_status",
)
IDENTITY_FIELDS = ("ticker", "expiration", "right", "strike", "currency", "multiplier")


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _present(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, str) and value.strip().lower() in {"", "nan", "none", "nat"}:
        return None
    return value


def _first(*values: Any) -> Any:
    return next((value for value in values if _present(value) is not None), None)


def _parse_time(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        result = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if result.tzinfo is None:
        return None
    return result.astimezone(timezone.utc)


def _identity(row: dict[str, Any], quote: dict[str, Any]) -> dict[str, Any]:
    nested = row.get("contract_identity")
    if not isinstance(nested, dict):
        nested = quote.get("contract_identity") if isinstance(quote.get("contract_identity"), dict) else {}
    return {
        "con_id": _first(nested.get("conId"), nested.get("con_id"),
                          row.get("conId"), row.get("con_id"),
                          quote.get("conId"), quote.get("con_id")),
        "ticker": str(_first(nested.get("ticker"), row.get("ticker"), quote.get("ticker"), "") or "").upper(),
        "expiration": str(_first(nested.get("expiration"), row.get("expiration"), quote.get("expiration"), "") or ""),
        "right": str(_first(nested.get("right"), row.get("right"), quote.get("right"), "") or "").upper(),
        "strike": _number(_first(nested.get("strike"), row.get("strike"), quote.get("strike"))),
        "currency": _first(nested.get("currency"), row.get("currency"), quote.get("currency")),
        "multiplier": _number(_first(nested.get("multiplier"), row.get("multiplier"), quote.get("multiplier"))),
        "local_symbol": _first(nested.get("localSymbol"), nested.get("local_symbol"),
                                row.get("localSymbol"), row.get("local_symbol"),
                                quote.get("localSymbol"), quote.get("local_symbol")),
    }


def _normalized_row(row: dict[str, Any], timestamp: datetime) -> dict[str, Any]:
    quote = row.get("quote") if isinstance(row.get("quote"), dict) else row
    identity = _identity(row, quote)
    values = {field: _first(row.get(field), quote.get(field)) for field in NUMERIC_FIELDS}
    values["spread"] = None
    bid, ask = _number(values.get("bid")), _number(values.get("ask"))
    if bid is not None and ask is not None:
        values["spread"] = ask - bid
    provenance = {field: _first(row.get(field), quote.get(field)) for field in PROVENANCE_FIELDS}
    provenance["execution_blocked"] = bool(row.get("execution_blocked", True))
    provenance["ranking_eligibility"] = row.get("ranking_eligibility")
    provenance["two_sided_non_crossed_quote"] = bid is not None and ask is not None and ask >= bid
    provenance["captured_at"] = timestamp.isoformat(timespec="seconds")
    provenance["strategies_observed"] = [str(row.get("strategy") or "unknown")]
    return {"identity": identity, "values": values, "provenance": provenance,
            "_timestamp": timestamp}


def _same_snapshot(left: dict[str, Any], right: dict[str, Any]) -> bool:
    for field in NUMERIC_FIELDS:
        a, b = _number(left["values"].get(field)), _number(right["values"].get(field))
        if a is None or b is None:
            if left["values"].get(field) != right["values"].get(field):
                return False
        elif abs(a - b) > 1e-8:
            return False
    return left["identity"] == right["identity"]


def _day_contracts(
    payload: dict[str, Any], *, ticker: str, expiration: str, session_date: date,
) -> tuple[dict[str, dict[str, Any]], dict[str, int], list[dict[str, Any]]]:
    captured = payload.get("captured")
    if not isinstance(captured, list):
        raise ValueError("source must contain a captured observation list")
    latest: dict[str, dict[str, Any]] = {}
    counts = {"matching_observations": 0, "unkeyed_observations": 0,
              "same_timestamp_conflicts": 0}
    errors: list[dict[str, Any]] = []
    for row in captured:
        if not isinstance(row, dict):
            continue
        row_ticker = str(row.get("ticker") or "").upper()
        row_expiration = str(row.get("expiration") or "")
        if row_ticker != ticker or row_expiration != expiration:
            continue
        timestamp = _parse_time(row.get("captured_at"))
        if timestamp is None or timestamp.astimezone(EASTERN).date() != session_date:
            continue
        quote = row.get("quote") if isinstance(row.get("quote"), dict) else row
        normalized = _normalized_row(row, timestamp)
        identity = normalized["identity"]
        con_id = _present(identity.get("con_id"))
        if con_id is None:
            counts["unkeyed_observations"] += 1
            continue
        con_key = str(con_id)
        if identity["ticker"] != ticker or identity["expiration"] != expiration:
            errors.append({"check": "contract_identity_matches_requested_chain",
                           "con_id": con_key, "identity": identity})
            continue
        counts["matching_observations"] += 1
        existing = latest.get(con_key)
        if existing is None or timestamp > existing["_timestamp"]:
            latest[con_key] = normalized
        elif timestamp == existing["_timestamp"]:
            if not _same_snapshot(existing, normalized):
                counts["same_timestamp_conflicts"] += 1
                errors.append({"check": "same_contract_same_timestamp_is_consistent",
                               "con_id": con_key, "captured_at": timestamp.isoformat()})
            strategies = set(existing["provenance"].get("strategies_observed") or [])
            strategies.add(str(row.get("strategy") or "unknown"))
            existing["provenance"]["strategies_observed"] = sorted(strategies)
    return latest, counts, errors


def _field_changes(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    changes = {}
    for field in (*NUMERIC_FIELDS, "spread"):
        old, new = _number(before.get(field)), _number(after.get(field))
        if old is None and new is None:
            continue
        item: dict[str, Any] = {"before": old, "after": new}
        if old is None or new is None:
            item["status"] = "missing_on_one_date"
        else:
            item.update(status="compared", change=new - old)
            if old != 0:
                item["change_pct"] = (new - old) / abs(old) * 100.0
        changes[field] = item
    return changes


def _identity_errors(before: dict[str, Any], after: dict[str, Any], con_id: str) -> list[dict[str, Any]]:
    errors = []
    for field in IDENTITY_FIELDS:
        old, new = before.get(field), after.get(field)
        if field == "strike":
            equal = old is not None and new is not None and abs(old - new) <= 1e-8
        elif field == "multiplier":
            equal = old is not None and new is not None and abs(old - new) <= 1e-8
        else:
            equal = old is not None and new is not None and old == new
        if not equal:
            errors.append({"check": "stable_contract_terms_across_dates", "con_id": con_id,
                           "field": field, "before": old, "after": new})
    return errors


def _execution_limitations(provenance: dict[str, Any]) -> list[str]:
    reasons = []
    if provenance.get("execution_blocked") is True:
        reasons.append("execution_blocked")
    if provenance.get("market_data_type") not in (1, "1", "Live", "live"):
        reasons.append("market_data_not_verified_live")
    if provenance.get("outside_rth") is not False:
        reasons.append("rth_status_unverified_or_outside_rth")
    if provenance.get("quote_condition_available") is not True:
        reasons.append("quote_condition_unverified")
    if str(provenance.get("open_interest_freshness") or "").lower() != "fresh":
        reasons.append("open_interest_not_fresh")
    if provenance.get("open_interest_as_of") is None:
        reasons.append("open_interest_as_of_unavailable")
    if provenance.get("two_sided_non_crossed_quote") is not True:
        reasons.append("two_sided_quote_unavailable_or_crossed")
    return reasons


def build_comparison(
    payload: dict[str, Any], *, ticker: str, expiration: str,
    baseline_date: str, followup_date: str,
) -> dict[str, Any]:
    """Compare each common broker contract using its latest quote per ET date."""
    if not isinstance(payload, dict):
        raise ValueError("source must be a JSON object")
    base_day, follow_day = date.fromisoformat(baseline_date), date.fromisoformat(followup_date)
    if base_day == follow_day:
        raise ValueError("baseline and follow-up must be different US Eastern dates")
    if follow_day < base_day:
        raise ValueError("follow-up date must be later than baseline date")
    normalized_ticker = ticker.strip().upper()
    base, base_counts, base_errors = _day_contracts(
        payload, ticker=normalized_ticker, expiration=expiration, session_date=base_day,
    )
    follow, follow_counts, follow_errors = _day_contracts(
        payload, ticker=normalized_ticker, expiration=expiration, session_date=follow_day,
    )
    errors = base_errors + follow_errors
    matched = sorted(set(base) & set(follow))
    only_baseline = sorted(set(base) - set(follow))
    only_followup = sorted(set(follow) - set(base))
    pairs = []
    for con_id in matched:
        before, after = base[con_id], follow[con_id]
        errors.extend(_identity_errors(before["identity"], after["identity"], con_id))
        before_time, after_time = before["_timestamp"], after["_timestamp"]
        before_provenance, after_provenance = before["provenance"], after["provenance"]
        pairs.append({
            "con_id": con_id,
            "identity": before["identity"],
            "baseline": {
                "captured_at": before_time.isoformat(timespec="seconds"),
                "market_time_eastern": before_time.astimezone(EASTERN).isoformat(timespec="seconds"),
                "values": before["values"], "provenance": before_provenance,
                "execution_limitations": _execution_limitations(before_provenance),
            },
            "followup": {
                "captured_at": after_time.isoformat(timespec="seconds"),
                "market_time_eastern": after_time.astimezone(EASTERN).isoformat(timespec="seconds"),
                "values": after["values"], "provenance": after_provenance,
                "execution_limitations": _execution_limitations(after_provenance),
            },
            "elapsed_hours": (after_time - before_time).total_seconds() / 3600.0,
            "identity_errors": _identity_errors(before["identity"], after["identity"], con_id),
            "field_changes": _field_changes(before["values"], after["values"]),
        })
    limitations = sorted({
        reason for pair in pairs
        for day_key in ("baseline", "followup")
        for reason in pair[day_key]["execution_limitations"]
    })
    has_blocked_pairs = any(
        pair[day_key]["execution_limitations"]
        for pair in pairs for day_key in ("baseline", "followup")
    )
    contract_identity_errors = [
        error for error in errors if error.get("check") == "stable_contract_terms_across_dates"
    ]
    status = (
        "failed" if errors else "no_matching_contracts" if not matched
        else "comparison_ready_with_limitations" if has_blocked_pairs
        else "comparison_ready"
    )
    return {
        "schema_version": "saved_rth_session_comparison_v1",
        "status": status,
        "ticker": normalized_ticker,
        "expiration": expiration,
        "market_timezone": "America/New_York",
        "baseline_date": base_day.isoformat(),
        "followup_date": follow_day.isoformat(),
        "selection_rule": "latest saved observation per exact IBKR conId on each requested Eastern calendar date",
        "counts": {
            "baseline": {**base_counts, "unique_contracts": len(base)},
            "followup": {**follow_counts, "unique_contracts": len(follow)},
            "matched_contracts": len(matched),
            "baseline_only_contracts": len(only_baseline),
            "followup_only_contracts": len(only_followup),
            "identity_error_count": len(contract_identity_errors),
            "integrity_error_count": len(errors),
            "pairs_with_execution_limitations": sum(
                1 for pair in pairs
                if pair["baseline"]["execution_limitations"] or pair["followup"]["execution_limitations"]
            ),
        },
        "baseline_only_con_ids": only_baseline,
        "followup_only_con_ids": only_followup,
        "coverage_scope": "saved ranked observations only; absence from this artifact does not mean the contract was absent from the full IBKR option chain",
        "limitations": limitations,
        "checks": {
            "exact_con_id_matching": "PASS" if matched else "NO_MATCH",
            "different_eastern_dates": "PASS",
            "same_contract_terms": "FAIL" if contract_identity_errors else "PASS" if matched else "NOT_CHECKED",
            "execution_quality_accepted": False,
            "provider_price_truth_verified": False,
            "empirical_outcome_labels_applied": 0,
            "calibration_status": "not_calibrated",
            "orders_submitted": 0,
        },
        "errors": errors,
        "pairs": pairs,
        "scope": "saved_market_data_change_only; does not validate provider truth, executable fills, PnL, probabilities, or recommendations",
        "read_only": True,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Saved merged Paper collection JSON")
    parser.add_argument("--ticker", required=True)
    parser.add_argument("--expiration", required=True)
    parser.add_argument("--baseline-date", required=True, help="US Eastern calendar date, YYYY-MM-DD")
    parser.add_argument("--followup-date", required=True, help="Later US Eastern calendar date, YYYY-MM-DD")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.resolve() == args.source.resolve():
        parser.error("--output must be separate from the source collection")
    payload = json.loads(args.source.read_text(encoding="utf-8"))
    result = build_comparison(
        payload, ticker=args.ticker, expiration=args.expiration,
        baseline_date=args.baseline_date, followup_date=args.followup_date,
    )
    result["source_file"] = str(args.source.resolve())
    write_text_atomic(args.output, json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + "\n")
    print(json.dumps({"output": str(args.output), "status": result["status"],
                      "counts": result["counts"], "limitations": result["limitations"]},
                     ensure_ascii=True, indent=2))
    return 1 if result["status"] == "failed" else 0


if __name__ == "__main__":
    raise SystemExit(main())
