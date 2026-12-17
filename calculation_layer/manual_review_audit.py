"""Manual-review record builder; preserves model output separately from edits."""
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any, Dict, Optional
from pathlib import Path
import json
import os
import tempfile

REVIEW_STATES = {"pending_review", "approved", "rejected", "modified"}

def create_review_record(recommendation: Dict[str, Any], *, decision: str = "pending_review", reviewer: Optional[str] = None, modifications: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    if decision not in REVIEW_STATES:
        raise ValueError(f"unsupported review decision: {decision}")
    if decision in {"approved", "rejected", "modified"} and not reviewer:
        raise ValueError("reviewer is required for a final review decision")
    original = deepcopy(recommendation or {})
    edits = deepcopy(modifications or {})
    reviewed_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return {"status": decision, "reviewer": reviewer, "reviewed_at": reviewed_at,
            "original_recommendation": original, "approved_terms": edits,
            "decision_history": [{"status": decision, "reviewer": reviewer,
                                  "reviewed_at": reviewed_at, "approved_terms": deepcopy(edits)}],
            "audit_version": "manual_review_v2"}

def save_review_record(record: Dict[str, Any], path: str | Path) -> str:
    """Persist an immutable review record as UTF-8 JSON."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(deepcopy(record), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return str(target)

def load_review_record(path: str | Path) -> Dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def list_review_records(root: str | Path, *, ticker: str | None = None,
                        status: str | None = None) -> list[Dict[str, Any]]:
    """List persisted review records for the read-only review UI.

    Only JSON files below a ``reviews`` directory are considered.  This keeps
    the endpoint from exposing arbitrary output files while retaining the
    report path needed to complete a reviewer workflow.
    """
    root_path = Path(root)
    ticker_filter = str(ticker).upper() if ticker else None
    status_filter = str(status).lower() if status else None
    records: list[Dict[str, Any]] = []
    if not root_path.exists():
        return records
    for path in sorted(root_path.glob("*/reviews/*.json"), key=lambda item: item.stat().st_mtime, reverse=True):
        try:
            record = load_review_record(path)
        except (OSError, ValueError, TypeError):
            continue
        if not isinstance(record, dict):
            continue
        record_ticker = str(record.get("ticker") or path.parent.parent.name).upper()
        record_status = str(record.get("status") or "pending_review").lower()
        if ticker_filter and record_ticker != ticker_filter:
            continue
        if status_filter and record_status != status_filter:
            continue
        records.append({
            "path": str(path),
            "ticker": record_ticker,
            "status": record_status,
            "reviewer": record.get("reviewer"),
            "reviewed_at": record.get("reviewed_at"),
            "report_path": record.get("report_path"),
            "original_recommendation": deepcopy(record.get("original_recommendation") or {}),
        })
    return records


def resolve_review_path(root: str | Path, path: str | Path) -> Path:
    """Resolve a review JSON path and reject files outside ticker review folders."""
    root_path = Path(root).resolve()
    target = Path(path).resolve()
    try:
        relative = target.relative_to(root_path)
    except ValueError as exc:
        raise ValueError("review path is outside the output directory") from exc
    if len(relative.parts) != 3 or relative.parts[1].lower() != "reviews" or target.suffix.lower() != ".json":
        raise ValueError("review path must be <ticker>/reviews/<record>.json")
    return target

def default_review_path(root: str | Path, ticker: str, *, timestamp: Optional[str] = None) -> Path:
    stamp = timestamp or datetime.now().strftime("%Y%m%d_%H%M%S")
    return Path(root) / str(ticker).upper() / "reviews" / f"review_{str(ticker).upper()}_{stamp}.json"

def create_pending_review_reference(recommendation: Dict[str, Any], *, root: str | Path, ticker: str, timestamp: Optional[str] = None) -> Dict[str, Any]:
    """Persist a pending record and return metadata suitable for report output."""
    path = default_review_path(root, ticker, timestamp=timestamp)
    record = create_review_record(recommendation, decision="pending_review")
    save_review_record(record, path)
    return {"status": record["status"], "path": str(path), "audit_version": record["audit_version"]}

def decide_review_record(path: str | Path, *, decision: str, reviewer: str, modifications: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Append a decision while preserving the original recommendation and history."""
    existing = load_review_record(path)
    if not isinstance(existing, dict) or "original_recommendation" not in existing:
        raise ValueError("invalid review record")
    updated = create_review_record(existing["original_recommendation"], decision=decision, reviewer=reviewer, modifications=modifications)
    history = existing.get("decision_history") or []
    if not isinstance(history, list):
        history = []
    updated["decision_history"] = deepcopy(history) + deepcopy(updated["decision_history"])
    for key in ("report_path", "ticker", "analysis_date"):
        if key in existing:
            updated[key] = existing[key]
    updated["supersedes"] = str(path)
    save_review_record(updated, path)
    report_path = updated.get("report_path")
    if report_path:
        updated["report_update"] = apply_review_to_saved_report(
            report_path, updated, review_path=str(path)
        )
    return updated


def attach_review_report(review_path: str | Path, report_path: str | Path, *, ticker: str | None = None,
                         analysis_date: str | None = None) -> Dict[str, Any]:
    """Link a generated report to its pending review record."""
    record = load_review_record(review_path)
    record["report_path"] = str(report_path)
    if ticker:
        record["ticker"] = str(ticker).upper()
    if analysis_date:
        record["analysis_date"] = str(analysis_date)
    save_review_record(record, review_path)
    return record


def _apply_review_terms_to_plan(plan: Dict[str, Any], record: Dict[str, Any]) -> Dict[str, Any]:
    result = deepcopy(plan or {})
    status = str(record.get("status") or "pending_review").strip().lower()
    terms = record.get("approved_terms") or {}
    result["review_status"] = status
    if record.get("reviewer"):
        result["reviewer"] = record["reviewer"]
    aliases = {"expiration": "expiration_date", "expiry": "expiration_date",
               "stop": "stop_loss", "target": "take_profit", "entry_price": "entry_cost"}
    if status in {"approved", "modified"}:
        applied = []
        for source_key, target_key in aliases.items():
            if source_key in terms and terms[source_key] is not None:
                result[target_key] = terms[source_key]
                applied.append(target_key)
        for key in ("action", "strategy", "strike", "quantity", "take_profit",
                    "take_profit_secondary", "stop_loss", "entry_cost", "entry_basis"):
            if key in terms and terms[key] is not None:
                result[key] = terms[key]
                applied.append(key)
        result["review_applied"] = list(dict.fromkeys(applied))
        for field in ("take_profit", "take_profit_secondary", "stop_loss"):
            if field in applied:
                result.setdefault("level_basis_by_field", {})[field] = "unverified_review_input"
        if "expiration_date" in applied and result.get("time_stop") and result["expiration_date"] != plan.get("expiration_date"):
            result["time_stop"].update(remaining_calendar_days=None, status="unavailable")
    elif status == "rejected":
        result["execution_ready"] = False
        result["action"] = "WAIT"
        result["review_blocker"] = "manual review rejected this recommendation"
    return result


def apply_review_to_saved_report(report_path: str | Path, record: Dict[str, Any], *, review_path: str | None = None) -> Dict[str, Any]:
    """Persist the review decision into an existing JSON report atomically."""
    target = Path(report_path)
    report = json.loads(target.read_text(encoding="utf-8"))
    reference = {"status": record.get("status", "pending_review"), "path": review_path,
                 "record": deepcopy(record)}
    report.setdefault("metadata", {})["review_reference"] = reference
    calculations = report.setdefault("calculations", {})
    calculations["review_reference"] = reference
    summary = report.setdefault("report_summary", {})
    if isinstance(summary.get("final_trade_plan"), dict):
        summary["final_trade_plan"] = _apply_review_terms_to_plan(summary["final_trade_plan"], record)
    fd, temp_name = tempfile.mkstemp(prefix=f"{target.stem}_", suffix=".tmp", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(report, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
        os.replace(temp_name, target)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)
    return {"status": "updated", "report_path": str(target), "review_status": record.get("status")}
