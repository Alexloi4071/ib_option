"""Run one scheduled, read-only Paper RTH option evidence session."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List
from output_layer.output_manager import write_text_atomic

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from calculation_layer.paper_rth_scheduler import (
    load_collection_batch,
    merge_collection_batches,
    save_collection_batch,
)
from calculation_layer.paper_snapshot_collector import (
    build_empirical_validation_report,
    label_ranking_collection_batch,
    write_empirical_validation_report,
)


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


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run a read-only Paper/RTH option evidence session.")
    parser.add_argument("--tickers", nargs="+", default=["AAPL", "MSFT", "SKYH"])
    parser.add_argument(
        "--expiration", nargs="+", required=False, default=None,
        help="Optional explicit expirations; when omitted, select IBKR-listed expirations 30–90 calendar days out.",
    )
    parser.add_argument("--limit", type=positive_int, default=40)
    parser.add_argument("--output-dir", default="output/rth_evidence_sessions")
    parser.add_argument("--ranking-output-dir", default="output/cross_ticker_rankings")
    parser.add_argument("--collection-output-dir", default=None,
                        help="Optional root for collection archives; defaults to output/paper_rth for --paper or output/live_rth for --live.")
    parser.add_argument("--user-report-dir", default=None,
                        help="Optional root for the single-ticker TXT report; normally output/.")
    parser.add_argument("--child-timeout", type=positive_finite_float, default=1800.0)
    parser.add_argument("--dry-run", action="store_true")
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument("--live", action="store_const", const="live", dest="ibkr_mode")
    mode_group.add_argument("--paper", action="store_const", const="paper", dest="ibkr_mode")
    args = parser.parse_args()
    if args.ibkr_mode is None and not args.dry_run:
        parser.error("a stated --paper or --live mode is required unless --dry-run is explicit")
    return args


def _tail(text: str | bytes | None, limit: int = 20) -> List[str]:
    # TimeoutExpired may carry bytes even when subprocess.run uses text mode.
    if isinstance(text, bytes):
        text = text.decode("utf-8", errors="replace")
    return [line for line in (text or "").splitlines() if line.strip()][-limit:]


def _load_json_object(path: Path) -> Dict[str, Any] | None:
    """Load a child artifact for lifecycle classification without changing it."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return None
    return payload if isinstance(payload, dict) else None


def _classify_ranking_event(event: Dict[str, Any], ranking_path: Path) -> Dict[str, Any]:
    """Separate ranking completion from embedded evidence/risk blockers.

    The ranking CLI deliberately returns code 2 when an embedded account or
    quality probe is blocked.  That is a governance outcome, not proof that
    the option-chain scan failed.  Read the JSON artifact before deciding
    whether the wrapper may continue with its read-only follow-up stages.
    """
    payload = _load_json_object(ranking_path)
    if payload is None:
        event["ranking_completed"] = False
        event["failure_class"] = "ranking_artifact_unavailable"
        return event

    artifact_status = str(payload.get("status") or "").lower()
    ranking_completed = artifact_status == "completed"
    event.update({
        "ranking_artifact": str(ranking_path),
        "ranking_artifact_status": artifact_status or None,
        "ranking_completed": ranking_completed,
        "execution_blocked": bool(payload.get("execution_blocked", True)),
        "embedded_evidence_status": payload.get("embedded_evidence_status"),
        "embedded_evidence_failures": list(payload.get("embedded_evidence_failures") or []),
        "candidate_count": payload.get("candidate_count", 0),
        "ranked_count": len(payload.get("ranked") or []),
    })

    if ranking_completed:
        if payload.get("embedded_evidence_status") == "blocked":
            event["status"] = "completed_with_evidence_block"
            event["failure_class"] = "embedded_evidence_or_account_risk_block"
        elif int(event.get("returncode") or 0) != 0:
            event["status"] = "completed_with_nonzero_exit"
            event["failure_class"] = "ranking_lifecycle_warning"
        else:
            event["status"] = "completed"
        return event

    if artifact_status == "blocked":
        event["status"] = "blocked"
        event["failure_class"] = "connection_or_data_governance_block"
    else:
        event["status"] = "failed"
        event["failure_class"] = "ranking_program_failure"
    return event


def _embedded_probe_event(
    label: str,
    payload: Dict[str, Any] | None,
    *,
    dry_run: bool,
) -> Dict[str, Any]:
    """Represent a probe embedded in the already completed ranking session."""
    event: Dict[str, Any] = {
        "label": label,
        "read_only": True,
        "order_submitted": False,
        "embedded_in_ranking": True,
    }
    if dry_run:
        event["status"] = "planned_embedded_in_cross_ticker_ranking_single_client"
        return event
    nested_status = str((payload or {}).get("status") or "unavailable").lower()
    portfolio_risk = (payload or {}).get("portfolio_risk")
    risk_gate_status = str((portfolio_risk or {}).get("risk_status") or "").lower()
    risk_breaches = list((portfolio_risk or {}).get("risk_breaches") or [])
    event["embedded_status"] = nested_status
    event["embedded_reason"] = (payload or {}).get("reason")
    event["warnings"] = list((payload or {}).get("warnings") or [])
    if label == "account_margin_greeks_fx":
        event["risk_gate_status"] = risk_gate_status or "unavailable"
        event["risk_breaches"] = risk_breaches
        if risk_gate_status == "blocked" or risk_breaches:
            event["status"] = "embedded_with_risk_or_data_block"
            event["blocked"] = True
            return event
    if nested_status in {"blocked", "diagnostic_outside_rth_or_non_live"}:
        event["status"] = "embedded_with_risk_or_data_block"
        event["blocked"] = True
    elif nested_status in {"completed", "available"}:
        event["status"] = "embedded_in_cross_ticker_ranking_single_client"
        event["blocked"] = False
    else:
        event["status"] = "embedded_status_unavailable"
        event["blocked"] = True
    return event


def _run_child(label: str, command: List[str], *, timeout: float, dry_run: bool) -> Dict[str, Any]:
    event: Dict[str, Any] = {
        "label": label, "command": command, "read_only": True,
        "order_submitted": False, "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    if dry_run:
        event.update({"status": "planned", "returncode": 0, "stdout_tail": [], "stderr_tail": []})
        return event
    try:
        with subprocess.Popen(
            command, cwd=REPO_ROOT, text=True, encoding="utf-8", errors="replace",
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        ) as child:
            try:
                stdout, stderr = child.communicate(timeout=max(float(timeout), 1.0))
                event.update(status="completed" if child.returncode == 0 else "failed", returncode=child.returncode)
            except subprocess.TimeoutExpired as exc:
                if sys.platform == "win32" and child.poll() is None:
                    # The venv executable is a redirector on Windows. Stop its
                    # process tree while the owning PID is still available.
                    taskkill = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "taskkill.exe"
                    try:
                        stopped = subprocess.run(
                            [str(taskkill), "/PID", str(child.pid), "/T", "/F"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            creationflags=subprocess.CREATE_NO_WINDOW, timeout=5,
                        )
                        event["process_tree_stop_returncode"] = stopped.returncode
                    except (OSError, subprocess.TimeoutExpired) as stop_error:
                        event["process_tree_stop_error"] = type(stop_error).__name__
                if child.poll() is None:
                    child.kill()
                try:
                    stdout, stderr = child.communicate(timeout=5)
                except subprocess.TimeoutExpired:
                    stdout, stderr = exc.stdout, exc.stderr
                event.update(status="timeout", returncode=124)
            event.update(stdout_tail=_tail(stdout), stderr_tail=_tail(stderr))
    except Exception as exc:
        event.update({"status": "error", "returncode": 1,
                      "stderr_tail": [f"{type(exc).__name__}: {exc}"]})
    event["finished_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return event


def _preview_labels(collection_path: Path, output_path: Path, *, dry_run: bool) -> Dict[str, Any]:
    event = {"label": "quote_replay_preview", "read_only": True,
             "automatic_label_apply": False, "input": str(collection_path), "output": str(output_path)}
    if dry_run:
        event["status"] = "planned"
        return event
    try:
        batch = load_collection_batch(collection_path)
        preview = label_ranking_collection_batch(batch, minimum_elapsed_days=1.0)
        save_collection_batch(preview, output_path)
        event.update({"status": "completed", "matched_count": (preview.get("labeling") or {}).get("matched_count", 0),
                      "unlabeled_count": (preview.get("labeling") or {}).get("unlabeled_count", 0)})
    except Exception as exc:
        event.update({"status": "error", "error": f"{type(exc).__name__}: {exc}"})
    return event


def _refresh_collection_rollups(
    collection_dir: Path,
    merged_path: Path,
    report_path: Path,
    *,
    dry_run: bool,
) -> Dict[str, Any]:
    event: Dict[str, Any] = {
        "label": "refresh_read_only_collection_rollups",
        "read_only": True,
        "automatic_label_apply": False,
        "merged_output": str(merged_path),
        "empirical_report_output": str(report_path),
    }
    if dry_run:
        event["status"] = "planned"
        return event
    try:
        source_paths: List[Path] = []
        for path in sorted(collection_dir.glob("collection_*.json")):
            try:
                batch = load_collection_batch(path)
            except (OSError, ValueError):
                continue
            if batch.get("schema_version") == "paper_ranking_collection_v1" and batch.get("status") == "collected":
                source_paths.append(path)

        batches = [load_collection_batch(path) for path in source_paths]
        merged = merge_collection_batches(batches)
        merged["source_collection_files"] = [str(path) for path in source_paths]
        merged["generated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        save_collection_batch(merged, merged_path)

        report = build_empirical_validation_report(merged.get("captured", []), minimum_samples=100)
        report["batch_count"] = merged.get("batch_count", 0)
        report["duplicate_analysis_ids"] = merged.get("duplicate_analysis_ids", [])
        report["collection_errors"] = merged.get("errors", [])
        write_empirical_validation_report(report, report_path)
        event.update({
            "status": "completed",
            "source_batch_count": len(source_paths),
            "observation_count": len(merged.get("captured", [])),
            "duplicate_analysis_id_count": len(merged.get("duplicate_analysis_ids", [])),
            "labeled_count": report.get("collection", {}).get("labeled_observation_count", 0),
            "calibration_status": report.get("calibration_status", "not_calibrated"),
        })
    except Exception as exc:
        event.update({"status": "error", "error": f"{type(exc).__name__}: {exc}"})
    return event


def render_session_markdown(session: Dict[str, Any]) -> str:
    status_labels = {
        "completed": "完成", "partial_or_blocked": "部分完成或受阻",
        "completed_with_evidence_block": "排名完成，但證據或帳戶風險受阻",
        "completed_with_nonzero_exit": "排名完成，但返回碼有治理提示",
        "embedded_with_risk_or_data_block": "已完成，但內部證據或風險受阻",
        "embedded_status_unavailable": "內部狀態不可用",
        "embedded_in_cross_ticker_ranking_single_client": "已包含於同一排名連線",
        "planned_embedded_in_cross_ticker_ranking_single_client": "已規劃於同一排名連線執行",
        "available": "資料可用", "error": "發生錯誤", "failed": "失敗",
        "timeout": "逾時", "planned": "已規劃", "skipped_ranking_failed": "排名失敗，已略過",
        "skipped_ranking_unavailable": "排名產物不可用，已略過",
        "not_applicable": "不適用", "n/a": "不適用",
        "embedded_in_ranking_single_client_session": "已由同一排名連線取得",
    }
    failure_labels = {
        "embedded_evidence_or_account_risk_block": "內部證據或帳戶風險阻擋",
        "ranking_lifecycle_warning": "排名完成但有非零返回碼",
        "connection_or_data_governance_block": "連線或資料治理阻擋",
        "ranking_program_failure": "排名程式失敗",
        "ranking_artifact_unavailable": "排名產物不可讀",
    }
    event_labels = {
        "cross_ticker_ranking": "跨標的期權排名",
        "rth_option_quality": "正常交易時段（RTH）期權報價品質",
        "account_margin_greeks_fx": "帳戶、保證金、希臘值與匯率資料",
        "quote_replay_preview": "報價重播結果預覽",
        "refresh_read_only_collection_rollups": "唯讀資料彙總更新",
        "document_reconciliation": "本次工作階段文件對帳",
    }
    mode = {
        "paper": "模擬帳戶", "live": "真實帳戶", "unknown": "未指定工作階段",
    }.get(session.get("mode"), "未指定工作階段")
    lines = [
        f"# 正常交易時段（RTH）期權驗收紀錄 {session.get('session_id')}", "",
        f"- 狀態：{status_labels.get(session.get('status'), session.get('status'))}",
        f"- 環境：{mode}",
        f"- 用戶聲明工作階段：{session.get('ibkr_session_stated_by_user') or '未提供'}",
        f"- 股票代號：{', '.join(session.get('tickers') or [])}",
        f"- 到期日：{', '.join(session.get('expirations') or []) or '依 30–90 日規則選取'}",
        "- 唯讀：是", "- 下單提交：已停用", "- 下單前保證金試算：未執行",
        "- 自動套用結果標籤：未執行", "", "## 執行階段", "",
    ]
    for event in session.get("events") or []:
        label = event_labels.get(event.get("label"), event.get("label"))
        status = status_labels.get(event.get("status"), event.get("status"))
        returncode = event.get("returncode", "不適用")
        returncode = status_labels.get(returncode, returncode)
        details = []
        if event.get("ranking_completed") is True:
            details.append("排名產物已完成")
        if event.get("embedded_status"):
            details.append(
                f"內部探測狀態={status_labels.get(event.get('embedded_status'), event.get('embedded_status'))}"
            )
        if event.get("failure_class"):
            details.append(f"分類={failure_labels.get(event.get('failure_class'), event.get('failure_class'))}")
        if event.get("risk_gate_status") == "blocked":
            details.append("帳戶風險閘門=受阻")
        if event.get("risk_breaches"):
            breach_labels = {"concentration_limit": "持倉集中度超限"}
            details.append("風險原因=" + ", ".join(
                breach_labels.get(str(item), str(item)) for item in event["risk_breaches"]
            ))
        suffix = f"；{'；'.join(details)}" if details else ""
        lines.append(f"- {label}：{status}；返回碼={returncode}{suffix}")
    artifact_labels = {
        "user_report": "使用者分析報告",
        "ranking": "排名結果", "collection": "本次原始觀察資料",
        "account": "帳戶資料", "quality": "報價品質資料",
        "label_preview": "結果標籤預覽", "merged_collection": "合併觀察資料",
        "empirical_report": "樣本統計報告", "reconciliation": "本次工作階段對帳結果",
    }
    lines.extend(["", "## 產物檔案", ""])
    lines.extend(
        f"- {artifact_labels.get(key, key)}：`{status_labels.get(value, value)}`"
        for key, value in (session.get("artifacts") or {}).items()
    )
    return "\n".join(lines) + "\n"


def run(args: argparse.Namespace) -> Dict[str, Any]:
    if getattr(args, "ibkr_mode", None) not in {"live", "paper"} and not args.dry_run:
        return {
            "schema_version": "rth_option_evidence_session_v1",
            "status": "connection_not_attempted",
            "reason": "no_ibkr_mode_stated",
            "read_only": True,
            "order_submission": "disabled",
        }
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_dir = Path(args.output_dir)
    ranking_dir = Path(args.ranking_output_dir)
    collection_dir = Path(args.collection_output_dir)
    for directory in (output_dir, ranking_dir, collection_dir):
        directory.mkdir(parents=True, exist_ok=True)
    ranking_path = ranking_dir / f"paper_{stamp}_rth_evidence.json"
    collection_path = collection_dir / f"collection_{stamp}_rth_evidence.json"
    preview_path = collection_dir / f"label_preview_{stamp}_rth_evidence.json"
    date_stamp = datetime.now().strftime("%Y%m%d")
    merged_path = collection_dir / f"collection_{date_stamp}_all_replay_merged.json"
    mode = getattr(args, "ibkr_mode", None)
    raw_collection_dir = getattr(args, "collection_output_dir", None)
    if raw_collection_dir:
        collection_dir = Path(raw_collection_dir)
        # Never allow --live to write into a paper_rth directory even if passed implicitly.
        if mode == "live" and collection_dir.name.lower() == "paper_rth":
            collection_dir = collection_dir.parent / "live_rth"
    else:
        collection_dir = Path("output/live_rth" if mode == "live" else "output/paper_rth" if mode == "paper" else "output/unknown_rth")
    collection_dir.mkdir(parents=True, exist_ok=True)
    python = sys.executable
    session_root = ranking_dir / (mode or "unknown")
    collection_root = collection_dir / (mode or "unknown")
    session_root.mkdir(parents=True, exist_ok=True)
    collection_root.mkdir(parents=True, exist_ok=True)
    ranking_path = session_root / f"{mode or 'unknown'}_{stamp}_rth_evidence.json"
    collection_path = collection_root / f"collection_{stamp}_rth_evidence.json"
    preview_path = collection_root / f"label_preview_{stamp}_rth_evidence.json"
    merged_path = collection_root / f"collection_{date_stamp}_all_replay_merged.json"
    empirical_path = collection_root / f"empirical_{date_stamp}_all_replay.json"
    reconciliation_path = session_root / f"reconciliation_{stamp}_rth_evidence.json"
    ranking_command = [python, "scripts/run_cross_ticker_rank_scan.py", "--tickers", *args.tickers,
                       "--limit", str(args.limit), "--output", str(ranking_path),
                       "--collection-batch-output", str(collection_path),
                       "--with-rth-quality", "--with-account-evidence"]
    if getattr(args, "user_report_dir", None):
        report_root = Path(args.user_report_dir)
        if mode in {"live", "paper"}:
            report_root = report_root / mode
        ranking_command.extend(["--user-report-dir", str(report_root)])
    if args.expiration:
        ranking_command.extend(["--expiration", *args.expiration])
    if mode in {"live", "paper"}:
        ranking_command.append(f"--{mode}")
    # The merged and empirical artifacts are an all-session replay archive.
    # Let the reconciliation audit discover the same complete source inventory
    # instead of passing only the newest batch.  Passing only ``collection_path``
    # made the report claim a one-batch scope while its observation count came
    # from every historical batch in ``*_all_replay_merged.json``.
    audit_command = [python, "scripts/audit_option_decision_docs.py", "--output", str(reconciliation_path),
                     "--canonical-merged", str(merged_path),
                     "--empirical-report", str(empirical_path)]
    session: Dict[str, Any] = {
        "schema_version": "rth_option_evidence_session_v1",
        "session_id": stamp, "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "mode": getattr(args, "ibkr_mode", None) or "unknown",
        "ibkr_session_stated_by_user": getattr(args, "ibkr_mode", None),
        "tickers": [str(item).upper() for item in args.tickers],
        "expirations": list(args.expiration or []), "dry_run": bool(args.dry_run), "read_only": True,
        "order_submission": "disabled", "what_if_requested": False, "automatic_label_apply": False,
        "artifacts": {"ranking": str(ranking_path), "collection": str(collection_path),
                      "account": "embedded_in_ranking_single_client_session",
                      "quality": "embedded_in_ranking_single_client_session",
                      "label_preview": str(preview_path), "merged_collection": str(merged_path),
                      "empirical_report": str(empirical_path),
                      "reconciliation": str(reconciliation_path)},
        "events": [],
    }
    session["events"].append(_run_child("cross_ticker_ranking", ranking_command, timeout=args.child_timeout, dry_run=args.dry_run))
    ranking_event = session["events"][0]
    ranking_payload = None
    if not args.dry_run:
        ranking_event = _classify_ranking_event(ranking_event, ranking_path)
        session["events"][0] = ranking_event
        ranking_payload = _load_json_object(ranking_path)
        if ranking_payload and ranking_payload.get("user_report"):
            session["artifacts"]["user_report"] = ranking_payload["user_report"]
    ranking_completed = args.dry_run or ranking_event.get("ranking_completed") is True
    if ranking_completed:
        session["events"].append(_embedded_probe_event(
            "rth_option_quality",
            (ranking_payload or {}).get("rth_option_quality"),
            dry_run=args.dry_run,
        ))
        session["events"].append(_embedded_probe_event(
            "account_margin_greeks_fx",
            (ranking_payload or {}).get("account_evidence"),
            dry_run=args.dry_run,
        ))
        session["events"].append(_preview_labels(collection_path, preview_path, dry_run=args.dry_run))
    else:
        session["events"].append({"label": "rth_option_quality", "status": "skipped_ranking_unavailable", "read_only": True})
        session["events"].append({"label": "account_margin_greeks_fx", "status": "skipped_ranking_unavailable", "read_only": True})
        session["events"].append({"label": "quote_replay_preview", "status": "skipped_ranking_failed", "read_only": True,
                                  "automatic_label_apply": False})
    session["events"].append(_refresh_collection_rollups(
        collection_root, merged_path, empirical_path, dry_run=args.dry_run,
    ))
    if ranking_completed and not args.dry_run:
        archive_event = archive_session_evidence_store(
            ranking_payload,
            collection_root / "parquet_warehouse",
            stamp,
        )
        session["events"].append(archive_event)
        if archive_event.get("chain_sha256"):
            session["provenance_chain_sha256"] = archive_event["chain_sha256"]
            session["artifacts"]["parquet_warehouse"] = archive_event.get("artifact_path")
    session["events"].append(_run_child("document_reconciliation", audit_command, timeout=300, dry_run=args.dry_run))
    failed = [event for event in session["events"] if event.get("status") in {"failed", "timeout", "error"}]
    blocked = [event for event in session["events"] if event.get("status") in {
        "blocked", "completed_with_evidence_block", "completed_with_nonzero_exit",
        "embedded_with_risk_or_data_block", "embedded_status_unavailable",
        "skipped_ranking_unavailable",
    }]
    session["status"] = "completed" if not failed and not blocked else "partial_or_blocked"
    session["finished_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return session


def _compute_file_sha256(path: Path) -> Optional[str]:
    if not path.exists():
        return None
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def load_previous_oi_map(
    archive_root: Path,
    ticker: str,
    *,
    before_date: Optional[str] = None,
    include_metadata: bool = False,
) -> Dict[tuple[str, float, str], Any]:
    """Read independent oi_history.jsonl for M30 genuine daily OI change comparison (W-04, R2-H01)."""
    oi_path = Path(archive_root) / "oi_history.jsonl"
    if not oi_path.exists():
        return {}
    sym = str(ticker or "").strip().upper()
    latest_by_contract: Dict[tuple[str, float, str], tuple[str, Dict[str, Any]]] = {}
    try:
        for line in oi_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            if str(row.get("ticker") or "").upper() != sym:
                continue
            row_date = str(row.get("date") or "")[:10]
            if not row_date:
                continue
            if before_date and row_date >= str(before_date)[:10]:
                continue
            exp = str(row.get("expiration") or "")
            strike = row.get("strike")
            right = str(row.get("right") or row.get("option_type") or "").upper()[:1]
            oi_val = row.get("open_interest")
            if not exp or strike is None or right not in {"C", "P"} or oi_val is None:
                continue
            key = (exp, round(float(strike), 4), right)
            prev = latest_by_contract.get(key)
            if prev is None or row_date >= prev[0]:
                meta = {
                    "date": row_date,
                    "ticker": sym,
                    "expiration": exp,
                    "strike": float(strike),
                    "right": right,
                    "option_type": "call" if right == "C" else "put",
                    "open_interest": int(oi_val),
                    "volume": row.get("volume"),
                    "conId": row.get("conId") if row.get("conId") is not None else row.get("con_id"),
                    "localSymbol": row.get("localSymbol") or row.get("local_symbol"),
                }
                latest_by_contract[key] = (row_date, meta)
    except Exception:
        return {}
    if include_metadata:
        return {k: v[1] for k, v in latest_by_contract.items()}
    return {k: int(v[1]["open_interest"]) for k, v in latest_by_contract.items()}


def verify_provenance_hash_chain(archive_root: Path) -> Dict[str, Any]:
    """Verify unbroken SHA-256 chain integrity across provenance_hash_chain.jsonl (W-04 / M-12)."""
    chain_file = Path(archive_root) / "provenance_hash_chain.jsonl"
    if not chain_file.exists():
        return {"status": "empty", "valid": True, "entries": 0}
    expected_prev = "GENESIS"
    count = 0
    for idx, raw in enumerate(chain_file.read_text(encoding="utf-8").splitlines(), start=1):
        if not raw.strip():
            continue
        try:
            entry = json.loads(raw)
        except Exception as exc:
            return {"status": "corrupted", "valid": False, "line": idx, "error": str(exc)}
        if str(entry.get("previous_chain_sha256") or "") != expected_prev:
            return {"status": "broken_link", "valid": False, "line": idx, "expected_prev": expected_prev}
        oi_sha = str(entry.get("oi_history_sha256") or "")
        payload_str = (
            f"{expected_prev}:{entry.get('session_id')}:{entry.get('artifact_sha256')}:{oi_sha}"
            if "oi_history_sha256" in entry
            else f"{expected_prev}:{entry.get('session_id')}:{entry.get('artifact_sha256')}"
        )
        recomputed = hashlib.sha256(payload_str.encode("utf-8")).hexdigest()
        if recomputed != str(entry.get("chain_sha256") or ""):
            return {"status": "hash_mismatch", "valid": False, "line": idx}
        expected_prev = recomputed
        count += 1
    return {"status": "verified", "valid": True, "entries": count, "head_sha256": expected_prev}


def archive_session_evidence_store(
    ranking_payload: Dict[str, Any] | None,
    archive_root: Path,
    session_id: str,
) -> Dict[str, Any]:
    """Persist daily ET-partitioned OPRA chain Parquet/JSONL + deduplicated OI history + atomic SHA-256 chain (M-12)."""
    if not isinstance(ranking_payload, dict):
        return {"label": "eod_parquet_oi_archive", "status": "skipped_no_payload"}
    rows = ranking_payload.get("ranked") or ranking_payload.get("candidates") or []
    if not isinstance(rows, list) or not rows:
        return {"label": "eod_parquet_oi_archive", "status": "skipped_empty_candidates"}

    from zoneinfo import ZoneInfo
    import threading
    from calculation_layer.volatility_units import decimal_vol

    # R2-M02: Verify existing provenance hash chain BEFORE creating directories or writing any artifacts
    chain_file = archive_root / "provenance_hash_chain.jsonl"
    prev_hash = "GENESIS"
    existing_chain_lines: List[str] = []
    if chain_file.exists():
        verification = verify_provenance_hash_chain(archive_root)
        if not verification.get("valid"):
            raise ValueError(f"provenance_hash_chain_corrupted: {verification}")
        existing_chain_lines = [
            ln for ln in chain_file.read_text(encoding="utf-8").splitlines() if ln.strip()
        ]
        if existing_chain_lines:
            prev_hash = str(verification.get("head_sha256") or "GENESIS")

    archive_root.mkdir(parents=True, exist_ok=True)
    # M-12: Partition by America/New_York trading date instead of UTC
    session_day = datetime.now(ZoneInfo("America/New_York")).strftime("%Y-%m-%d")
    normalized_rows: List[Dict[str, Any]] = []
    oi_rows: List[Dict[str, Any]] = []
    seen_oi_keys: set[tuple] = set()
    for item in rows:
        if not isinstance(item, dict):
            continue
        identity = item.get("contract_identity") or {}
        assignment = item.get("assignment_context") or {}
        is_adjusted = bool(item.get("is_adjusted") or assignment.get("is_adjusted"))
        # R2-M02: Explicit IV unit handling — never guess percent vs decimal on fallback keys
        raw_iv_dec = item.get("implied_volatility_decimal")
        if raw_iv_dec is not None:
            iv_dec = decimal_vol(raw_iv_dec)
        elif item.get("implied_volatility_percent") is not None:
            iv_dec = decimal_vol(item.get("implied_volatility_percent"), explicit_percent=True)
        elif item.get("implied_volatility") is not None:
            iv_dec = decimal_vol(item.get("implied_volatility"), explicit_percent=True)
        else:
            iv_dec = None
        right_norm = (
            str(item.get("right") or identity.get("right") or item.get("option_type") or "").strip().upper()[:1]
            or None
        )
        rec = {
            "session_id": session_id,
            "session_date": session_day,
            "ticker": str(item.get("ticker") or identity.get("symbol") or "").upper(),
            "expiration": str(item.get("expiration") or identity.get("expiration") or ""),
            "strike": item.get("strike"),
            "right": right_norm,
            "bid": item.get("bid"),
            "ask": item.get("ask"),
            "iv": round(float(iv_dec), 6) if iv_dec is not None else None,
            "delta": item.get("delta"),
            "oi": item.get("open_interest"),
            "volume": item.get("volume"),
            "und_price": item.get("underlying_price") or item.get("current_price"),
            "borrow_rate": item.get("borrow_rate_decimal"),
            "corporate_action_flag": is_adjusted,
        }
        normalized_rows.append(rec)
        # M-12 & R2-H01: Deduplicate OI history per (ticker, expiration, strike, right) and preserve conId/localSymbol
        oi_key = (rec["ticker"], rec["expiration"], rec["strike"], rec["right"])
        if rec["oi"] is not None and oi_key not in seen_oi_keys:
            seen_oi_keys.add(oi_key)
            con_id_val = item.get("conId") if item.get("conId") is not None else (
                item.get("con_id") if item.get("con_id") is not None else identity.get("conId", identity.get("con_id"))
            )
            local_sym_val = item.get("localSymbol") or item.get("local_symbol") or identity.get("localSymbol") or identity.get("local_symbol")
            oi_rows.append({
                "date": session_day,
                "ticker": rec["ticker"],
                "expiration": rec["expiration"],
                "strike": rec["strike"],
                "right": rec["right"],
                "open_interest": rec["oi"],
                "volume": rec["volume"],
                "conId": con_id_val,
                "localSymbol": local_sym_val,
                "session_id": session_id,
            })

    part_dir = archive_root / f"date={session_day}"
    part_dir.mkdir(parents=True, exist_ok=True)
    parquet_path = part_dir / f"opra_chain_{session_id}.parquet"
    storage_format = "parquet"
    tmp_parquet = part_dir / f".{parquet_path.name}.tmp.{os.getpid()}.{threading.get_ident()}"
    try:
        import pandas as pd
        pd.DataFrame(normalized_rows).to_parquet(tmp_parquet, index=False)
        os.replace(tmp_parquet, parquet_path)
        data_file = parquet_path
    except Exception:
        try:
            if tmp_parquet.exists():
                tmp_parquet.unlink()
        except Exception:
            pass
        storage_format = "jsonl_fallback"
        data_file = part_dir / f"opra_chain_{session_id}.jsonl"
        write_text_atomic(
            data_file,
            "\n".join(json.dumps(r, ensure_ascii=False) for r in normalized_rows) + "\n",
        )

    oi_history_path = archive_root / "oi_history.jsonl"
    if oi_rows:
        existing_oi = oi_history_path.read_text(encoding="utf-8") if oi_history_path.exists() else ""
        appended_oi = "".join(json.dumps(oi_rec, ensure_ascii=False) + "\n" for oi_rec in oi_rows)
        write_text_atomic(oi_history_path, existing_oi + appended_oi)

    artifact_sha256 = _compute_file_sha256(data_file) or ""
    oi_history_sha256 = _compute_file_sha256(oi_history_path) or "" if oi_history_path.exists() else ""
    chain_sha256 = hashlib.sha256(
        f"{prev_hash}:{session_id}:{artifact_sha256}:{oi_history_sha256}".encode("utf-8")
    ).hexdigest()
    chain_entry = {
        "session_id": session_id,
        "session_date": session_day,
        "artifact_path": str(data_file),
        "storage_format": storage_format,
        "row_count": len(normalized_rows),
        "oi_row_count": len(oi_rows),
        "artifact_sha256": artifact_sha256,
        "oi_history_sha256": oi_history_sha256,
        "previous_chain_sha256": prev_hash,
        "chain_sha256": chain_sha256,
    }
    existing_chain_lines.append(json.dumps(chain_entry, ensure_ascii=False))
    write_text_atomic(chain_file, "\n".join(existing_chain_lines) + "\n")

    return {
        "label": "eod_parquet_oi_archive",
        "status": "completed",
        "oi_history_path": str(oi_history_path),
        **chain_entry,
    }


def main() -> int:
    args = parse_args()
    session = run(args)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / f"rth_option_evidence_session_{session['session_id']}.json"
    md_path = json_path.with_suffix(".md")
    write_text_atomic(json_path, json.dumps(session, indent=2, ensure_ascii=False, allow_nan=False) + "\n")
    write_text_atomic(md_path, render_session_markdown(session))
    print(f"session_json={json_path}")
    print(f"session_md={md_path}")
    if session["artifacts"].get("user_report"):
        print(f"user_report={session['artifacts']['user_report']}")
    return 0 if session["status"] == "completed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
