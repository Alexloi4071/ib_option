"""Reconcile the execution/progress documents with persisted Paper evidence.

The audit is intentionally read-only.  It merges source collection batches,
checks duplicate identities and label counts, and compares the newest
empirical report with the merged evidence so stale or overstated checkpoints
are visible before the next work item is started.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, time
from pathlib import Path
from typing import Any, Dict, Iterable
from zoneinfo import ZoneInfo

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from calculation_layer.paper_rth_scheduler import load_collection_batch, merge_collection_batches
from output_layer.output_manager import write_text_atomic
from utils.options_calendar import previous_trading_day

_EASTERN = ZoneInfo("America/New_York")


def _json(path: Path) -> Dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _source_batches(root: Path) -> list[Path]:
    paths = []
    for path in sorted(root.glob("collection_*.json")):
        payload = _json(path)
        if payload.get("schema_version") == "paper_ranking_collection_v1" and payload.get("status") == "collected":
            paths.append(path)
    return paths


def _time_range(rows: Iterable[Dict[str, Any]]) -> Dict[str, str | None]:
    values = []
    for row in rows:
        value = row.get("captured_at")
        if not value:
            continue
        try:
            values.append(datetime.fromisoformat(str(value).replace("Z", "+00:00")))
        except ValueError:
            continue
    return {
        "first": min(values).isoformat() if values else None,
        "last": max(values).isoformat() if values else None,
    }


def _provenance_coverage(rows: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    rows = list(rows)
    quotes = [row.get("quote") for row in rows if isinstance(row.get("quote"), dict)]
    def count(predicate):
        return sum(1 for quote in quotes if predicate(quote))
    def quality(quote: Dict[str, Any]) -> Dict[str, Any]:
        nested = quote.get("quote_quality")
        return nested if isinstance(nested, dict) else quote
    def field(quote: Dict[str, Any], key: str, *aliases: str):
        for source in (quote, quality(quote)):
            for name in (key, *aliases):
                if source.get(name) is not None:
                    return source.get(name)
        return None
    def has_oi_as_of(quote: Dict[str, Any]) -> bool:
        return bool(field(quote, "open_interest_as_of", "openInterestAsOf"))
    def oi_present(quote: Dict[str, Any]) -> bool:
        return field(quote, "open_interest", "openInterest") is not None
    def oi_freshness(quote: Dict[str, Any]) -> str | None:
        value = field(quote, "open_interest_freshness")
        if value is not None:
            return str(value).strip().lower()
        as_of = field(quote, "open_interest_as_of", "openInterestAsOf")
        observed = field(
            quote,
            "open_interest_observed_at", "observed_at_et", "quote_observed_at",
            "captured_at", "observed_at",
        )
        if oi_present(quote) and as_of and observed:
            try:
                observed_dt = datetime.fromisoformat(str(observed).replace("Z", "+00:00"))
                if observed_dt.tzinfo is None:
                    observed_dt = observed_dt.replace(tzinfo=_EASTERN)
                as_of_dt = datetime.fromisoformat(str(as_of).replace("Z", "+00:00"))
                if as_of_dt.tzinfo is None:
                    as_of_dt = as_of_dt.replace(tzinfo=_EASTERN)
                expected_date = previous_trading_day(observed_dt)
                expected = datetime.combine(expected_date, time(16, 0), tzinfo=_EASTERN)
                if as_of_dt.astimezone(_EASTERN) == expected:
                    return "fresh"
            except (TypeError, ValueError, RuntimeError):
                pass
        return "unknown" if oi_present(quote) and not has_oi_as_of(quote) else None
    total = len(quotes)
    return {
        "quote_rows": total,
        "exchange_present": count(lambda item: any(item.get(key) for key in ("exchange", "primaryExchange", "bid_exchange", "ask_exchange", "last_exchange"))),
        "quote_condition_available": count(lambda item: item.get("quote_condition_available") is True),
        "quote_condition_unavailable": count(lambda item: item.get("quote_condition_available") is False),
        "ibkr_greeks_source": count(lambda item: str(item.get("greeks_source") or item.get("greeks_source_effective") or "").lower().startswith("ibkr")),
        "fallback_greeks_source": count(lambda item: str(item.get("greeks_source") or item.get("greeks_source_effective") or "").lower() in {"local_calculator_fallback", "self_calculated", "default"}),
        "ibkr_iv_source": count(lambda item: str(item.get("iv_source") or "").lower().startswith("ibkr")),
        "open_interest_present": count(lambda item: item.get("open_interest") is not None or item.get("openInterest") is not None),
        "open_interest_source_present": count(lambda item: bool(field(item, "open_interest_source", "openInterestSource"))),
        "open_interest_as_of_present": count(has_oi_as_of),
        "open_interest_fresh": count(lambda item: oi_freshness(item) == "fresh"),
        "open_interest_stale": count(
            lambda item: oi_freshness(item) in {"stale", "stale_2_5_days", "stale_over_5_days"}
        ),
        "open_interest_stale_2_5_days": count(
            lambda item: oi_freshness(item) == "stale_2_5_days"
        ),
        "open_interest_stale_over_5_days": count(
            lambda item: oi_freshness(item) == "stale_over_5_days"
        ),
        "open_interest_freshness_unknown": count(lambda item: oi_freshness(item) == "unknown"),
        "open_interest_freshness_unavailable": count(lambda item: oi_freshness(item) == "unavailable"),
        "exchange_provenance_missing": count(lambda item: (
            field(item, "exchange", "primaryExchange", "bid_exchange", "ask_exchange", "last_exchange") is None
        )),
        "quote_condition_limitation": count(lambda item: (
            field(item, "quote_condition_limitation") == "condition_unavailable_from_provider"
            or field(item, "quote_condition_available") is False
        )),
    }


def _source_key(value: str | Path, repo: Path) -> str:
    """Return a comparable absolute source path for Windows/Unix artifacts."""
    path = Path(str(value).replace("\\", "/"))
    if not path.is_absolute():
        path = repo / path
    try:
        return str(path.resolve()).lower()
    except OSError:
        return str(path).lower()


def _diagnostic_only_source(path: Path) -> bool:
    """Accuracy-audit captures remain evidence inventory, not canonical rows."""
    return "accuracy_audit" in path.name.lower()


def _latest_live_market_artifact(root: Path) -> tuple[Path | None, Dict[str, Any]]:
    """Load the newest parseable Live ranking artifact without changing it."""
    candidates = sorted(
        root.glob("live_*.json"),
        key=lambda item: item.stat().st_mtime if item.exists() else 0,
    )
    for path in reversed(candidates):
        payload = _json(path)
        if payload:
            return path, payload
    return None, {}


def _live_row_acceptance(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Separate row-level execution state from document reconciliation."""
    rows = payload.get("ranked")
    if not isinstance(rows, list):
        rows = payload.get("captured")
    rows = [row for row in rows or [] if isinstance(row, dict)]

    def normalized(row: Dict[str, Any]) -> Dict[str, Any]:
        quote = row.get("quote") if isinstance(row.get("quote"), dict) else {}
        # Collection rows keep session fields beside a nested quote; ranking
        # rows keep them flat.  Flat row fields take precedence when present.
        return {**quote, **row}

    normalized_rows = [normalized(row) for row in rows]
    quote_condition_available = sum(
        1 for row in normalized_rows if row.get("quote_condition_available") is True
    )
    oi_fresh = sum(
        1 for row in normalized_rows
        if str(row.get("open_interest_freshness") or "").strip().lower() == "fresh"
    )
    execution_blocked = sum(1 for row in normalized_rows if row.get("execution_blocked") is True)
    diagnostic_only = sum(
        1 for row in normalized_rows
        if str(row.get("ranking_eligibility") or "").lower() == "diagnostic_only"
    )
    forecast = sum(
        1 for row in normalized_rows
        if str(row.get("annualized_volatility_source") or row.get("forecast_volatility_source") or "").lower() == "forecast"
    )
    live_rows = sum(1 for row in normalized_rows if row.get("market_data_type") in (1, "1", "Live", "live"))
    rth_rows = sum(1 for row in normalized_rows if row.get("outside_rth") is False)
    blockers = []
    if not normalized_rows:
        blockers.append("no_ranked_or_captured_rows")
    if execution_blocked:
        blockers.append("row_execution_blocked")
    if forecast != len(normalized_rows):
        blockers.append("forecast_volatility_not_fully_available")
    evidence_warnings = []
    if quote_condition_available != len(normalized_rows):
        evidence_warnings.append("quote_condition_not_fully_verified")
    if oi_fresh != len(normalized_rows):
        evidence_warnings.append("open_interest_freshness_not_fully_verified")
    return {
        "row_count": len(normalized_rows),
        "execution_blocked_count": execution_blocked,
        "diagnostic_only_count": diagnostic_only,
        "quote_condition_available_count": quote_condition_available,
        "open_interest_fresh_count": oi_fresh,
        "forecast_volatility_count": forecast,
        "live_market_data_type_count": live_rows,
        "rth_row_count": rth_rows,
        "evidence_warnings": evidence_warnings,
        "blockers": blockers,
        "status": "accepted" if not blockers else "not_accepted",
    }


def _live_market_data_acceptance(root: Path) -> Dict[str, Any]:
    path, payload = _latest_live_market_artifact(root)
    if not path:
        return {
            "status": "unavailable",
            "artifact": None,
            "market_data": None,
            "row_level_execution": _live_row_acceptance({}),
        }
    context = payload.get("ibkr_context") if isinstance(payload.get("ibkr_context"), dict) else {}
    market = context.get("market_data") if isinstance(context.get("market_data"), dict) else {}
    row_level = _live_row_acceptance(payload)
    context_blockers = []
    if market.get("data_type") != "Live" or market.get("code") != 1:
        context_blockers.append("market_data_not_live")
    if market.get("is_rth") is not True:
        context_blockers.append("market_data_not_rth")
    blockers = list(dict.fromkeys(context_blockers + row_level.get("blockers", [])))
    return {
        "status": "accepted" if not blockers else "not_accepted",
        "artifact": str(path),
        "generated_at": payload.get("generated_at"),
        "mode": payload.get("mode"),
        "market_data": market,
        "row_level_execution": row_level,
        "blockers": blockers,
        "read_only": payload.get("read_only", True),
        "order_submission": payload.get("order_submission", "disabled"),
    }


def build_reconciliation(
    repo_root: str | Path = ".",
    *,
    source_collection_paths: Iterable[str | Path] | None = None,
    canonical_merged_path: str | Path | None = None,
    empirical_report_path: str | Path | None = None,
) -> Dict[str, Any]:
    repo = Path(repo_root)
    paper_root = repo / "output" / "paper_rth"
    scoped_audit = source_collection_paths is not None
    if scoped_audit:
        source_paths = []
        for value in source_collection_paths or []:
            path = Path(str(value))
            if not path.is_absolute():
                path = repo / path
            payload = _json(path)
            if payload.get("schema_version") == "paper_ranking_collection_v1" and payload.get("status") == "collected":
                source_paths.append(path)
    else:
        source_paths = _source_batches(paper_root) if paper_root.exists() else []
    batches = [load_collection_batch(path) for path in source_paths]
    scoped_observation_count = sum(
        len(batch.get("captured") or [])
        for batch in batches
        if isinstance(batch, dict)
    )
    merged_paths = []
    if canonical_merged_path is not None:
        canonical_path = Path(str(canonical_merged_path))
        if not canonical_path.is_absolute():
            canonical_path = repo / canonical_path
        if not canonical_path.exists():
            canonical_path = None
    elif scoped_audit:
        canonical_path = None
    elif paper_root.exists():
        for path in sorted(paper_root.glob("collection_*merged.json"), key=lambda item: item.stat().st_mtime if item.exists() else 0):
            payload = _json(path)
            if payload.get("status") == "merged" and isinstance(payload.get("captured"), list):
                merged_paths.append(path)
        canonical_path = merged_paths[-1] if merged_paths else None
    else:
        canonical_path = None
    merged = load_collection_batch(canonical_path) if canonical_path else merge_collection_batches(batches)
    observations = [row for row in merged.get("captured", []) if isinstance(row, dict)]
    latest_report_path = None
    latest_report = None
    if empirical_report_path is not None:
        path = Path(str(empirical_report_path))
        if not path.is_absolute():
            path = repo / path
        payload = _json(path)
        if payload:
            latest_report_path, latest_report = path, payload
    elif paper_root.exists():
        report_paths = sorted(paper_root.glob("empirical_*.json"), key=lambda item: item.stat().st_mtime if item.exists() else 0)
    else:
        report_paths = []
    for path in (report_paths if empirical_report_path is None else []):
        payload = _json(path)
        if payload:
            latest_report_path, latest_report = path, payload

    observed_count = len(observations)
    labeled_count = sum(1 for row in observations if row.get("label_status") == "labeled")
    live_rth_batches = []
    for path, batch in zip(source_paths, batches):
        market = ((batch.get("ibkr_context") or {}).get("market_data") or {})
        if market.get("data_type") == "Live" and market.get("is_rth") is True:
            live_rth_batches.append(path.name)

    report_count = ((latest_report or {}).get("collection") or {}).get("observation_count")
    mismatches = []
    if report_count is not None and int(report_count) != observed_count:
        mismatches.append({"type": "empirical_report_count_mismatch", "report": report_count, "merged": observed_count})
    progress_text = ""
    progress_path = repo / "docs" / "OPTION_DECISION_SYSTEM_PROGRESS_2026-09-09.md"
    if not scoped_audit and progress_path.exists():
        progress_text = progress_path.read_text(encoding="utf-8")
    # Historical checkpoints intentionally retain their original evidence
    # counts.  Reconcile only the authoritative handoff block, otherwise an
    # accurate archive would make every later merge appear stale.
    current_block = progress_text.split("## Historical Archive (Reference Only)", 1)[0]
    claimed_counts = sorted({int(value) for value in re.findall(r"\b(\d{2,5})\s+observations\b", current_block)})
    if claimed_counts and max(claimed_counts) != observed_count:
        mismatches.append({"type": "progress_observation_claim_mismatch", "claims": claimed_counts, "merged": observed_count})

    # A previous audit only compared counts, so a newly collected batch could
    # be silently absent from the canonical merge while the old report still
    # appeared "consistent".  Compare the persisted source inventory too.
    canonical_sources = {
        _source_key(value, repo)
        for value in (merged.get("source_collection_files") or [])
        if value
    }
    inventory_sources = {_source_key(path, repo) for path in source_paths}
    diagnostic_sources = {
        _source_key(path, repo)
        for path in source_paths
        if _diagnostic_only_source(path)
    }
    unmerged_sources = sorted(inventory_sources - canonical_sources - diagnostic_sources)
    canonical_extra_sources = sorted(canonical_sources - inventory_sources) if scoped_audit else []
    if canonical_path and unmerged_sources:
        mismatches.append({
            "type": "source_batch_not_in_canonical",
            "source_files": [str(path) for path in source_paths
                             if _source_key(path, repo) in unmerged_sources],
            "canonical_merged_file": str(canonical_path),
        })
    if scoped_audit and canonical_path and canonical_extra_sources:
        mismatches.append({
            "type": "canonical_contains_unscoped_sources",
            "source_files": canonical_extra_sources,
            "canonical_merged_file": str(canonical_path),
            "scope": "current_session_sources",
        })

    if not canonical_path:
        scope_status = "no_canonical_merge"
    elif not scoped_audit or not canonical_extra_sources:
        scope_status = "exact_source_inventory"
    else:
        scope_status = "canonical_contains_unscoped_sources"

    return {
        "schema_version": "option_decision_reconciliation_v1",
        "scope": "current_session_sources" if scoped_audit else "canonical_paper_archive",
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "source_collection_files": [str(path) for path in source_paths],
        "canonical_merged_file": str(canonical_path) if canonical_path else None,
        "batch_count": len(batches),
        "scoped_observation_count": scoped_observation_count,
        "observation_count": observed_count,
        "labeled_count": labeled_count,
        "unlabeled_count": observed_count - labeled_count,
        "duplicate_analysis_ids": merged.get("duplicate_analysis_ids", []),
        "captured_at": _time_range(observations),
        "provenance_coverage": _provenance_coverage(observations),
        "live_rth_batch_count": len(live_rth_batches),
        "live_rth_batches": live_rth_batches,
        "latest_empirical_report": str(latest_report_path) if latest_report_path else None,
        "latest_empirical_report_count": report_count,
        "source_inventory_count": len(source_paths),
        "canonical_source_count": len(canonical_sources),
        "canonical_extra_source_files": canonical_extra_sources,
        "scope_status": scope_status,
        "diagnostic_only_source_files": [str(path) for path in source_paths
                                         if _source_key(path, repo) in diagnostic_sources],
        "unmerged_source_files": [str(path) for path in source_paths
                                  if _source_key(path, repo) in unmerged_sources],
        "mismatches": mismatches,
        "document_reconciliation": {
            "status": "consistent" if not mismatches else "needs_document_correction",
            "observation_count": observed_count,
            "labeled_count": labeled_count,
            "source_inventory_count": len(source_paths),
            "canonical_source_count": len(canonical_sources),
            "scoped_observation_count": scoped_observation_count,
            "scope_status": scope_status,
            "mismatches": mismatches,
        },
        "live_market_data_acceptance": _live_market_data_acceptance(repo / "output" / "live_rth"),
        "status": "consistent" if not mismatches else "needs_document_correction",
        "read_only": True,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Reconcile option decision documents with Paper artifacts.")
    parser.add_argument("--repo-root", default=".")
    parser.add_argument("--output", default="output/paper_rth/reconciliation_current.json")
    parser.add_argument("--source-collection", action="append", default=None,
                        help="Limit reconciliation to the specified collection source batch; may be repeated.")
    parser.add_argument("--canonical-merged", default=None,
                        help="Merged batch to compare with the supplied source collection(s).")
    parser.add_argument("--empirical-report", default=None,
                        help="Empirical report whose observation count is checked against the merged batch.")
    args = parser.parse_args()
    protected_paths = [Path(args.output)]
    protected_paths.extend(Path(path) for path in (args.source_collection or []))
    protected_paths.extend(
        Path(path) for path in (args.canonical_merged, args.empirical_report) if path
    )
    resolved_paths = [path.resolve() for path in protected_paths]
    if len(set(resolved_paths)) != len(resolved_paths):
        parser.error("--output must be separate from every source artifact")
    result = build_reconciliation(
        args.repo_root,
        source_collection_paths=args.source_collection,
        canonical_merged_path=args.canonical_merged,
        empirical_report_path=args.empirical_report,
    )
    target = Path(args.output)
    write_text_atomic(target, json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({"output": str(target), "status": result["status"], "observations": result["observation_count"], "labeled": result["labeled_count"], "mismatches": result["mismatches"]}, ensure_ascii=False))
    return 0 if result["status"] == "consistent" else 2


if __name__ == "__main__":
    raise SystemExit(main())
