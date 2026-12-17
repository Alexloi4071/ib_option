"""Re-run a bounded acceptance audit from saved Paper/RTH evidence.

The audit intentionally separates deterministic internal consistency from
provider truth, executable quote acceptance, and empirical probability
calibration.  It never connects to IBKR and never changes saved artifacts.
"""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import shlex
import subprocess
import sys
from typing import Any, Iterable

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from output_layer.output_manager import write_text_atomic
from calculation_layer.cross_ticker_ranker import (
    _candidate_gate_audit,
    candidates_from_snapshots,
    rank_candidates,
)
from scripts.audit_rth_repair_batch import audit as audit_selected_rows
from scripts.audit_saved_option_data import audit_snapshot


STRATEGIES = ("long_call", "long_put", "short_call", "short_put")
PROBABILITY_FIELDS = ("probability_of_profit", "probability_of_touch",
                      "probability_of_finishing_itm", "probability_of_max_profit_at_expiry")
PAYOFF_FIELDS = ("current_price", "breakeven_price", "entry_cost_per_contract",
                 "entry_credit_per_contract", "max_profit_per_contract", "max_loss_per_contract")
VENUE_FIELDS = (
    "bbo_exchange_map_id", "bbo_exchange_map_status", "bbo_exchange_map_semantics",
    "exchange_provenance_semantics", "exchange_provenance_is_single_execution_venue",
    "exchange_resolution_status",
    *(f"{side}_exchange{suffix}" for side in ("bid", "ask", "last")
      for suffix in ("", "_raw", "_decoded", "_venues", "_resolution_status")),
)
COPY_FIELDS = (
    "ticker", "expiration", "strike", "right", "currency", "multiplier",
    "bid", "ask", "entry_premium", *PAYOFF_FIELDS, *PROBABILITY_FIELDS,
    "execution_blocked", "ranking_eligibility", "quality_gate_status",
    *VENUE_FIELDS,
)


def _tested_commit() -> str | None:
    """Return the actual repository commit used for an audit, if available."""
    try:
        completed = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=PROJECT_ROOT,
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    value = completed.stdout.strip()
    return value if len(value) == 40 else None


def _provenance(*, command: str | None = None, run_log: Path | None = None) -> dict[str, Any]:
    """Describe the code and invocation that produced a saved audit artifact."""
    return {
        "tested_commit": _tested_commit(),
        "command": command or shlex.join(sys.argv),
        "run_log": str(run_log.resolve()) if run_log else None,
        "hash_basis": "raw committed bytes; output/** is marked -text in .gitattributes",
    }


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return result if math.isfinite(result) else None


def _close(actual: Any, expected: Any) -> bool:
    if expected is None:
        return actual is None
    x, y = _number(actual), _number(expected)
    return x is not None and y is not None and abs(x - y) <= 1e-8


def _close_payoff_field(field: str, actual: Any, expected: Any) -> bool:
    if expected is None:
        return actual is None
    x, y = _number(actual), _number(expected)
    if x is None or y is None:
        return False
    tolerance = 0.0051 if field.endswith("_per_contract") else 0.000001 if field == "breakeven_price" else 1e-8
    return abs(x - y) <= tolerance


def _same_value(actual: Any, expected: Any) -> bool:
    """Compare copied display fields without hiding ordinary value changes."""
    if actual is None or expected is None:
        return actual is expected
    x, y = _number(actual), _number(expected)
    if x is not None and y is not None:
        return abs(x - y) <= 1e-8
    return actual == expected


def _same_tree(actual: Any, expected: Any) -> bool:
    """Compare persisted JSON values recursively, allowing float serialization noise."""
    if isinstance(actual, dict) and isinstance(expected, dict):
        return set(actual) == set(expected) and all(
            _same_tree(actual[key], expected[key]) for key in actual
        )
    if isinstance(actual, list) and isinstance(expected, list):
        return len(actual) == len(expected) and all(
            _same_tree(left, right) for left, right in zip(actual, expected)
        )
    if actual is None or expected is None:
        return actual is expected
    actual_number, expected_number = _number(actual), _number(expected)
    if actual_number is not None and expected_number is not None:
        return abs(actual_number - expected_number) <= 1e-8
    return type(actual) is type(expected) and actual == expected


def _normalize_quote_quality_warnings(quality: Any) -> Any:
    warnings = quality.get("warnings") if isinstance(quality, dict) else None
    if isinstance(warnings, list) and all(isinstance(warning, str) for warning in warnings):
        return {**quality, "warnings": list(dict.fromkeys(warnings))}
    return quality


def _same_candidate_field(field: str, actual: Any, expected: Any) -> bool:
    """Compare candidate fields while treating absent deliverable evidence consistently."""
    if field == "quote_quality":
        # Older live frames could append the same warning once per quote side.
        actual = _normalize_quote_quality_warnings(actual)
        expected = _normalize_quote_quality_warnings(expected)
    if field == "invalid_quote_fields":
        # Older snapshots persisted a missing marker as null, while current
        # candidate normalization represents the same empty set as [].
        actual_empty = actual is None or actual == []
        expected_empty = expected is None or expected == []
        if actual_empty or expected_empty:
            return actual_empty and expected_empty
    if field == "assignment_context":
        # Null values mean unavailable here; the source snapshot audit reports
        # missing deliverable evidence separately and keeps it as a limitation.
        if isinstance(actual, dict):
            actual = {key: value for key, value in actual.items() if value is not None}
        if isinstance(expected, dict):
            expected = {key: value for key, value in expected.items() if value is not None}
    return _same_tree(actual, expected)


def _remove_invalid_quote_marker(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _remove_invalid_quote_marker(item) for key, item in value.items()}
    if isinstance(value, list):
        return [item for item in value if item != "invalid_quote_value"]
    return value


def _is_unreplayable_normalized_quote_marker(
    field: str, persisted: dict[str, Any], rebuilt: dict[str, Any], quote: dict[str, Any],
) -> bool:
    """Recognize legacy NaN/sentinel evidence lost when JSON normalized it to null."""
    if field not in {"quote_quality", "quote_quality_warnings", "execution_block_reasons"}:
        return False
    if quote.get("invalid_quote_fields") is not None:
        return False
    if not (quote.get("quote_missing_fields") or []):
        return False
    quality = persisted.get("quote_quality") or {}
    warnings = set(persisted.get("quote_quality_warnings") or [])
    warnings.update(quality.get("warnings") or [])
    if "invalid_quote_value" not in warnings:
        return False
    return _same_tree(
        _remove_invalid_quote_marker(persisted.get(field)),
        _remove_invalid_quote_marker(rebuilt.get(field)),
    )


def _snapshot_index(payload: dict[str, Any]) -> dict[str, tuple[str, str, dict[str, Any]]]:
    result = {}
    for key, chain in (payload.get("snapshots") or {}).items():
        if not isinstance(chain, dict):
            continue
        for side, right in (("calls", "call"), ("puts", "put")):
            for row in chain.get(side) or []:
                if isinstance(row, dict):
                    con_id = row.get("conId") or row.get("con_id")
                    if con_id is not None:
                        result[str(con_id)] = (key, right, row)
    return result


def _ranking_views(payload: dict[str, Any]) -> Iterable[tuple[str, str | None, Any]]:
    yield "ranked", None, payload.get("ranked")
    for strategy, rows in (payload.get("top_3_by_strategy") or {}).items():
        yield f"top_3_by_strategy.{strategy}", strategy, rows
    for strategy, board in (payload.get("strategy_rankings") or {}).items():
        if not isinstance(board, dict):
            continue
        for name in ("top_3", "reviewable_top_3"):
            yield f"strategy_rankings.{strategy}.{name}", strategy, board.get(name)
        if board.get("lowest_cost_candidate") is not None:
            yield f"strategy_rankings.{strategy}.lowest_cost_candidate", strategy, [board["lowest_cost_candidate"]]


def _audit_rankings(payload: dict[str, Any]) -> tuple[dict[str, Any], list[dict]]:
    """Check each displayed copy, then return distinct rows for payoff checks."""
    source = _snapshot_index(payload)
    errors: list[dict[str, Any]] = []
    views: Counter = Counter()
    unique: dict[tuple[str, str], dict] = {}
    strategy_counts = {strategy: 0 for strategy in STRATEGIES}
    for view, strategy_hint, rows in _ranking_views(payload):
        if rows is None:
            continue
        if not isinstance(rows, list):
            errors.append({"check": "invalid_ranking_view", "view": view})
            continue
        for row in rows:
            views[view] += 1
            if not isinstance(row, dict):
                errors.append({"check": "invalid_ranking_row", "view": view})
                continue
            strategy = row.get("strategy")
            con_id = str(row.get("conId") or row.get("con_id"))
            context = {"view": view, "con_id": con_id, "strategy": strategy}
            if strategy not in STRATEGIES or (strategy_hint and strategy != strategy_hint):
                errors.append({"check": "strategy_mismatch", **context})
                continue
            snapshot = source.get(con_id)
            if snapshot is None:
                errors.append({"check": "ranked_contract_in_snapshot", **context})
                continue
            chain, right, quote = snapshot
            if (chain != f"{row.get('ticker')}:{row.get('expiration')}"
                    or not strategy.endswith(right)
                    or not _close(row.get("strike"), quote.get("strike"))
                    or not _close(row.get("multiplier"), quote.get("multiplier"))
                    or row.get("currency") != quote.get("currency")
                    or ("con_id" in row and str(row["con_id"]) != con_id)):
                errors.append({"check": "ranked_contract_identity_matches_snapshot", **context})
            entry_side = "ask" if strategy.startswith("long_") else "bid"
            for field, source_field in (("bid", "bid"), ("ask", "ask"), ("entry_premium", entry_side)):
                if not _close(row.get(field), quote.get(source_field)):
                    errors.append({"check": "ranked_input_matches_snapshot", "field": field, **context,
                                   "actual": row.get(field), "expected": quote.get(source_field)})
            for field in VENUE_FIELDS:
                if row.get(field) != quote.get(field):
                    errors.append({"check": "ranked_exchange_matches_snapshot", "field": field, **context})
            for field in PROBABILITY_FIELDS:
                value = row.get(field)
                if value is not None and (_number(value) is None or not 0 <= _number(value) <= 1):
                    errors.append({"check": "probability_range", "field": field, "actual": value, **context})
            identity = (con_id, strategy)
            if identity in unique:
                for field in COPY_FIELDS:
                    if not _same_value(row.get(field), unique[identity].get(field)):
                        errors.append({"check": "ranked_views_disagree", "field": field, **context})
            else:
                unique[identity] = row
                strategy_counts[strategy] += 1
    return {
        "status": "PASS" if not errors else "FAIL",
        "displayed_copies_checked": sum(views.values()),
        "unique_ranked_rows": len(unique),
        "copies_by_view": dict(views),
        "strategy_counts": strategy_counts,
        "errors": errors,
        "exchange_resolution_by_snapshot": dict(Counter(
            row.get("exchange_resolution_status") or "not_captured"
            for _, _, row in source.values()
        )),
        "exchange_resolution_semantics": (
            "Resolved exchange lists identify the exchange(s) posting the quoted bid/ask/last. "
            "They do not identify or guarantee the venue of a future execution."
        ),
        "scope": "persisted_rankings_only_not_the_full_candidate_universe",
    }, list(unique.values())


def _expected_payoff_fields(quote: dict[str, Any], strategy: str) -> dict[str, float | None] | None:
    """Rebuild deterministic entry/payoff fields from one saved quote."""
    right = str(quote.get("right") or "").upper()
    is_call = right == "C" or str(quote.get("option_type") or "").lower() == "call"
    is_long = strategy.startswith("long_")
    entry_side = "ask" if is_long else "bid"
    premium = _number(quote.get(entry_side))
    strike = _number(quote.get("strike"))
    multiplier = _number(quote.get("multiplier"))
    spot = _number((quote.get("stock_quote_context") or {}).get("price"))
    if premium is None or strike is None or multiplier is None or spot is None:
        return None
    contract_premium = premium * multiplier
    if is_long:
        entry_cost = contract_premium
        entry_credit = None
        max_profit = None if is_call else max(0.0, strike - premium) * multiplier
        max_loss = contract_premium
    else:
        entry_cost = None
        entry_credit = contract_premium
        max_profit = contract_premium
        max_loss = None if is_call else max(0.0, strike - premium) * multiplier
    return {
        "current_price": spot,
        "entry_premium": premium,
        "breakeven_price": strike + premium if is_call else strike - premium,
        "entry_cost_per_contract": entry_cost,
        "entry_credit_per_contract": entry_credit,
        "max_profit_per_contract": max_profit,
        "max_loss_per_contract": max_loss,
    }


def _audit_full_candidate_arithmetic(
    payload: dict[str, Any], persisted_rows: Iterable[dict[str, Any]],
) -> dict[str, Any]:
    """Rebuild the full candidate set and cross-check deterministic payoffs.

    Full candidate rows are compared field-by-field when the artifact carries
    them. Legacy artifacts still get a current-pipeline rebuild and independent
    payoff check, but are marked partial because their historical full rows are
    unavailable.
    """
    compact_persisted = {
        (str(row.get("conId") or row.get("con_id")), row.get("strategy")): row
        for row in persisted_rows if isinstance(row, dict)
    }
    source = _snapshot_index(payload)
    errors: list[dict[str, Any]] = []
    limitations: Counter = Counter()
    context = payload.get("ibkr_context") or {}
    forecast = payload.get("forecast_context") or {}
    candidate_inputs = candidates_from_snapshots(
        payload,
        current_prices=context.get("underlying_prices") or {},
        current_price_sources=context.get("underlying_price_sources") or {},
        current_price_freshness_by_ticker=context.get("underlying_price_freshness") or {},
        current_price_observed_at_by_ticker=context.get("underlying_price_observed_at") or {},
        forecast_context_by_key=forecast.get("contexts") or {},
        evaluation_time=payload.get("evaluation_time"),
    )
    generated_rows = rank_candidates(
        candidate_inputs,
        limit=max(len(candidate_inputs), 1),
        balance_coverage=False,
    )
    generated: dict[tuple[str, str], dict[str, Any]] = {}
    field_checks = 0
    strategy_counts = {strategy: 0 for strategy in STRATEGIES}
    for row in generated_rows:
        con_id = str(row.get("conId") or row.get("con_id"))
        strategy = row.get("strategy")
        identity = (con_id, strategy)
        if identity in generated:
            errors.append({"check": "duplicate_rebuilt_candidate", "con_id": con_id, "strategy": strategy})
            continue
        generated[identity] = row
        if strategy not in STRATEGIES:
            errors.append({"check": "invalid_rebuilt_strategy", "con_id": con_id, "strategy": strategy})
            continue
        strategy_counts[strategy] += 1
        quote_entry = source.get(con_id)
        if quote_entry is None:
            errors.append({"check": "rebuilt_contract_in_snapshot", "con_id": con_id, "strategy": strategy})
            continue
        _chain, _right, quote = quote_entry
        expected = _expected_payoff_fields(quote, strategy)
        if expected is None:
            limitations["missing_numeric_payoff_input"] += 1
            continue
        for field, value in expected.items():
            field_checks += 1
            if not _close_payoff_field(field, row.get(field), value):
                errors.append({
                    "check": "rebuilt_candidate_payoff_matches_independent_formula",
                    "field": field,
                    "con_id": con_id,
                    "strategy": strategy,
                    "actual": row.get(field),
                    "expected": value,
                })
    expected_keys = {
        (con_id, strategy)
        for con_id, (_chain, right, _quote) in source.items()
        for strategy in STRATEGIES if strategy.endswith(right)
    }
    generated_keys = set(generated)
    if generated_keys != expected_keys:
        errors.append({
            "check": "rebuilt_full_candidate_identity_coverage",
            "missing_count": len(expected_keys - generated_keys),
            "unexpected_count": len(generated_keys - expected_keys),
        })

    has_full_rows = "candidate_audit_rows" in payload
    persisted_candidate_rows = payload.get("candidate_audit_rows")
    persisted: dict[tuple[str, str], dict[str, Any]] = {}
    if has_full_rows:
        if payload.get("candidate_audit_schema") != "full_ranked_candidate_rows_v1":
            errors.append({
                "check": "persisted_candidate_schema_version",
                "actual": payload.get("candidate_audit_schema"),
                "expected": "full_ranked_candidate_rows_v1",
            })
        if not isinstance(persisted_candidate_rows, list):
            errors.append({"check": "persisted_candidate_rows_are_list"})
            persisted_candidate_rows = []
        for index, row in enumerate(persisted_candidate_rows):
            if not isinstance(row, dict):
                errors.append({"check": "invalid_persisted_candidate_row", "index": index})
                continue
            con_id = str(row.get("conId") or row.get("con_id") or "")
            strategy = row.get("strategy")
            identity = (con_id, strategy)
            if not con_id or strategy not in STRATEGIES:
                errors.append({
                    "check": "persisted_candidate_identity_valid",
                    "index": index,
                    "con_id": con_id or None,
                    "strategy": strategy,
                })
                continue
            if identity in persisted:
                errors.append({
                    "check": "duplicate_persisted_candidate",
                    "con_id": con_id,
                    "strategy": strategy,
                })
                continue
            persisted[identity] = row
        declared_count = payload.get("candidate_audit_row_count")
        if not isinstance(declared_count, int) or isinstance(declared_count, bool):
            errors.append({
                "check": "persisted_candidate_row_count_metadata_valid",
                "actual": declared_count,
            })
        elif len(persisted_candidate_rows) != declared_count:
            errors.append({
                "check": "persisted_candidate_row_count_matches_metadata",
                "actual": len(persisted_candidate_rows),
                "expected": declared_count,
            })
        persisted_keys = set(persisted)
        if persisted_keys != expected_keys:
            errors.append({
                "check": "persisted_full_candidate_identity_coverage",
                "missing_count": len(expected_keys - persisted_keys),
                "unexpected_count": len(persisted_keys - expected_keys),
            })
    else:
        persisted = compact_persisted
        if payload.get("candidate_audit_schema") == "full_ranked_candidate_rows_v1":
            errors.append({"check": "persisted_candidate_rows_required_by_schema"})

    persisted_compared = 0
    unreplayable_quote_rows: set[tuple[str, str]] = set()
    trading_contexts = payload.get("trading_context_by_ticker") or {}
    for identity, row in persisted.items():
        rebuilt = generated.get(identity)
        if rebuilt is None:
            errors.append({"check": "persisted_row_in_rebuilt_candidates", "con_id": identity[0], "strategy": identity[1]})
            continue
        quote_entry = source.get(identity[0])
        quote = quote_entry[2] if quote_entry is not None else {}
        persisted_compared += 1
        fields_to_compare = set(row) | set(rebuilt) if has_full_rows else set(PAYOFF_FIELDS)
        for field in sorted(fields_to_compare):
            if has_full_rows and field == "gates" and field in row and field not in rebuilt:
                # Full WP0 rows persist layered gates. Rebuild the gates from
                # the same candidate and technical context before comparing,
                # instead of treating the audit tool's omitted derived field
                # as a data corruption.
                ticker = str(rebuilt.get("ticker") or row.get("ticker") or "").upper()
                rebuilt_value = _candidate_gate_audit(
                    rebuilt, trading_contexts.get(ticker, {})
                )
                equal = _same_candidate_field(field, row.get(field), rebuilt_value)
            elif has_full_rows and (field not in row or field not in rebuilt):
                equal = (
                    _same_candidate_field(field, row.get(field), rebuilt.get(field))
                    if field == "invalid_quote_fields" else False
                )
                rebuilt_value = rebuilt.get(field)
            elif field in row and not has_full_rows:
                equal = _same_value(row.get(field), rebuilt.get(field))
                rebuilt_value = rebuilt.get(field)
            else:
                equal = _same_candidate_field(field, row.get(field), rebuilt.get(field))
                rebuilt_value = rebuilt.get(field)
            if not equal:
                if _is_unreplayable_normalized_quote_marker(field, row, rebuilt, quote):
                    unreplayable_quote_rows.add(identity)
                    continue
                errors.append({
                    "check": (
                        "persisted_candidate_row_matches_rebuild"
                        if has_full_rows else "persisted_row_matches_rebuilt_candidate"
                    ),
                    "field": field,
                    "con_id": identity[0],
                    "strategy": identity[1],
                    "actual": row.get(field),
                    "rebuilt": rebuilt_value,
                })
    if not has_full_rows:
        limitations["historical_candidate_rows_not_persisted"] = max(0, len(expected_keys) - persisted_compared)
    if unreplayable_quote_rows:
        limitations["normalized_invalid_quote_provenance_not_replayable"] = len(unreplayable_quote_rows)
    elif errors:
        limitations["persisted_full_candidate_rows_with_errors"] = len(errors)
    elif has_full_rows:
        limitations["persisted_full_candidate_rows"] = persisted_compared
    has_unverified_replay_inputs = any(
        key != "persisted_full_candidate_rows" for key in limitations
    )
    status = (
        "FAIL" if errors
        else "PARTIAL" if has_unverified_replay_inputs or not has_full_rows or persisted_compared != len(expected_keys)
        else "PASS"
    )
    return {
        "status": status,
        "source_contracts": len(source),
        "expected_candidate_count": len(expected_keys),
        "recomputed_candidate_count": len(generated_rows),
        "compared_persisted_rows": persisted_compared,
        "persisted_full_candidate_rows": len(persisted),
        "full_candidate_rows_available": has_full_rows,
        "formula_fields_checked": field_checks,
        "strategy_counts_reconstructed": strategy_counts,
        "limitations": dict(limitations),
        "errors": errors,
        "scope": (
            "full_saved_candidate_rows_compared_field_by_field_and_payoffs_cross_checked_against_independent_formulas"
            if has_full_rows else
            "current_candidate_pipeline_recomputed_from_saved_quotes_and_payoffs_cross_checked_against_independent_formulas;_legacy_historical_full_rows_unavailable"
        ),
    }


def _report_flags(report_path: Path, payload: dict[str, Any]) -> dict[str, Any]:
    try:
        raw = report_path.read_bytes()
        text = raw.decode("utf-8-sig")
    except (OSError, UnicodeError) as exc:
        return {"status": "unavailable", "errors": [str(exc)]}
    errors = []
    all_blocked = bool(payload.get("execution_blocked")) or (
        (payload.get("candidate_execution_quality") or {}).get("status") == "all_blocked"
    )
    if all_blocked and "NO_TRADE" not in text and "暫不建倉" not in text:
        errors.append("report_does_not_surface_no_trade_block")
    if "未經樣本外校準" not in text and "uncalibrated" not in text.lower():
        errors.append("report_does_not_label_probability_calibration")
    return {
        "status": "PASS" if not errors else "FAIL",
        "errors": errors,
        "report_sha256": hashlib.sha256(raw).hexdigest(),
        "no_trade_surfaces_block": all_blocked and not any("no_trade" in item for item in errors),
        "probability_calibration_labeled": not any("calibration" in item for item in errors),
        "scope": "saved_txt_decision_disclosure_only",
    }


def audit(source: Path, *, report: Path | None = None) -> dict[str, Any]:
    raw = source.read_bytes()
    payload = json.loads(raw.decode("utf-8"))
    lineage = audit_snapshot(payload)
    rows, unique = _audit_rankings(payload)
    full_candidate = _audit_full_candidate_arithmetic(payload, unique)
    selected = audit_selected_rows(payload, ranking_rows=unique)
    report_audit = _report_flags(report, payload) if report else {
        "status": "not_requested", "scope": "saved_txt_decision_disclosure_only"
    }
    strategy_presence = {strategy: count > 0 for strategy, count in rows["strategy_counts"].items()}
    internal_errors = []
    if lineage.get("status") == "fail":
        internal_errors.append("saved_lineage_audit_failed")
    if selected.get("errors"):
        internal_errors.append("selected_payoff_audit_failed")
    if rows.get("errors"):
        internal_errors.append("ranked_row_audit_failed")
    if full_candidate.get("errors"):
        internal_errors.append("full_candidate_payoff_audit_failed")
    if not all(strategy_presence.values()):
        internal_errors.append("four_strategies_missing_from_saved_rankings")
    internal_status = (
        "FAIL" if internal_errors
        else "PARTIAL" if full_candidate.get("status") == "PARTIAL"
        else "PASS"
    )
    deterministic_status = (
        "FAIL" if internal_errors or report_audit["status"] not in {"PASS", "not_requested"}
        else "PARTIAL" if internal_status == "PARTIAL"
        else "PASS"
    )
    # Deterministic replay does not establish provider truth, executable quote
    # freshness, OI effective dates, or empirical win rates.  Keep that gap in
    # the top-level status so a successful arithmetic replay cannot be read as
    # a complete market-data acceptance.
    evidence_complete = all(
        result is True
        for result in (
            payload.get("provider_price_truth_verified"),
            payload.get("empirical_probabilities_verified"),
            payload.get("quote_condition_and_oi_asof_verified"),
        )
    )
    overall_status = (
        deterministic_status
        if deterministic_status == "FAIL"
        else deterministic_status
        if deterministic_status == "PARTIAL"
        else "PASS" if evidence_complete else "PARTIAL"
    )
    if full_candidate["status"] == "FAIL":
        full_row_interpretation = "Full candidate-row comparison found discrepancies."
    elif not full_candidate["full_candidate_rows_available"]:
        full_row_interpretation = (
            "The legacy artifact did not persist full candidate rows. "
            "The audit rebuilt the available inputs and compared the saved subset."
        )
    elif full_candidate["status"] == "PARTIAL":
        full_row_interpretation = (
            "Full candidate rows were persisted and compared field by field. "
            "The listed limitations identify which inputs or payoffs could not be verified."
        )
    else:
        full_row_interpretation = "Full candidate rows were persisted and compared field by field."
    return {
        "schema_version": "saved_rth_acceptance_audit_v1",
        "status": overall_status,
        "deterministic_status": deterministic_status,
        "audited_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": str(source.resolve()),
        "source_sha256": hashlib.sha256(raw).hexdigest(),
        "report": str(report.resolve()) if report else None,
        "internal_consistency": {
            "status": internal_status,
            "errors": internal_errors,
            "lineage": lineage,
            "selected_payoff": selected,
            "full_candidate_arithmetic": full_candidate,
            "ranked_rows": rows,
            "four_strategies_in_saved_rankings": strategy_presence,
        },
        "execution_quality": payload.get("candidate_execution_quality") or {},
        "decision": payload.get("joint_decision_by_ticker_expiry") or {},
        "provider_price_truth_verified": False,
        "empirical_probabilities_verified": False,
        "quote_condition_and_oi_asof_verified": False,
        "report_disclosure": report_audit,
        "interpretation": (
            f"{full_row_interpretation} The audit recomputes the full candidate set from saved quotes, "
            "cross-checks deterministic payoffs against independent formulas, checks saved identifiers and "
            "inputs, and checks TXT disclosures when requested. It does not authenticate provider prices or "
            "validate quote conditions, OI effective dates, or empirical win rates."
        ),
        "evidence_status": (
            "complete"
            if evidence_complete
            else "unavailable_or_unverified_provider_and_empirical_evidence"
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--run-log", type=Path)
    args = parser.parse_args()
    run_log = args.run_log or args.output.with_suffix(".run.log")
    protected_paths = [args.source, args.output, run_log]
    if args.report is not None:
        protected_paths.append(args.report)
    if len({path.resolve() for path in protected_paths}) != len(protected_paths):
        parser.error("source, report, output, and run-log paths must be separate")
    result = audit(args.source, report=args.report)
    result["provenance"] = _provenance(run_log=run_log)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    write_text_atomic(args.output, json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
    write_text_atomic(
        run_log,
        "tested_commit=" + str(result["provenance"]["tested_commit"]) + "\n"
        + "command=" + result["provenance"]["command"] + "\n"
        + "artifact=" + str(args.output.resolve()) + "\n"
        + "status=" + str(result["status"]) + "\n",
    )
    print(json.dumps({
        "status": result["status"],
        "deterministic_status": result["deterministic_status"],
        "internal_consistency": result["internal_consistency"]["status"],
        "report_disclosure": result["report_disclosure"]["status"],
        "unique_ranked_rows": result["internal_consistency"]["ranked_rows"]["unique_ranked_rows"],
        "provider_price_truth_verified": result["provider_price_truth_verified"],
        "empirical_probabilities_verified": result["empirical_probabilities_verified"],
        "quote_condition_and_oi_asof_verified": result["quote_condition_and_oi_asof_verified"],
        "output": str(args.output),
        "run_log": str(run_log),
    }, ensure_ascii=False, indent=2))
    return {"PASS": 0, "PARTIAL": 2, "FAIL": 1}[result["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
