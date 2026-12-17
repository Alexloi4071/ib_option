"""Run an hourly RTH scan session after IBKR Gateway is already logged in.

This is intentionally a session runner, not a 24-hour daemon. If the machine or
Gateway is offline, the missed scan is simply not run.
"""

from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
import time
from datetime import datetime, time as dt_time, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

from output_layer.output_manager import write_text_atomic

# The scheduled runner is often launched from a Windows cp950 console.  Keep
# child-process output readable when it contains symbols or Chinese diagnostics
# from the analysis pipeline.
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from utils.options_calendar import next_standard_monthly_expiration

try:
    import pandas_market_calendars as market_calendars
except Exception:
    market_calendars = None


DEFAULT_TICKERS = ["MSFT", "META", "QQQ"]
EASTERN = ZoneInfo("America/New_York")
NYSE_CALENDAR = market_calendars.get_calendar("NYSE") if market_calendars is not None else None


def positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a whole number") from exc
    if number <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return number


def non_negative_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a whole number") from exc
    if number < 0:
        raise argparse.ArgumentTypeError("must be zero or greater")
    return number


def positive_finite_float(value: str) -> float:
    try:
        number = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a number") from exc
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError("must be finite and greater than zero")
    return number


def non_negative_finite_float(value: str) -> float:
    try:
        number = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a number") from exc
    if not math.isfinite(number) or number < 0:
        raise argparse.ArgumentTypeError("must be finite and zero or greater")
    return number


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run hourly IBKR paper long-call scans during the current RTH session."
    )
    parser.add_argument("--tickers", nargs="+", default=DEFAULT_TICKERS)
    parser.add_argument("--expiration", default=None,
                        help="Option expiry; defaults to the next standard monthly expiry.")
    parser.add_argument("--interval-minutes", type=positive_finite_float, default=60.0)
    parser.add_argument("--max-runs", type=positive_int, default=None)
    parser.add_argument("--output-dir", default="output/hourly_rth_sessions")
    parser.add_argument("--scan-output-dir", default="output/long_call_scans")
    parser.add_argument("--output-root", default="output")
    parser.add_argument("--collection-batch", nargs="*", default=[], help="Paper collection batch JSON files for empirical report")
    parser.add_argument("--horizon-days", type=positive_int, default=3)
    parser.add_argument("--quote-replay-after-minutes", type=non_negative_finite_float, default=60.0)
    parser.add_argument("--quote-replay-limit", type=positive_int, default=20)
    parser.add_argument("--wait-for-open", action="store_true", help="Wait until today's RTH open instead of exiting.")
    parser.add_argument("--run-outside-rth", action="store_true", help="Allow scans outside RTH; useful for tests.")
    parser.add_argument("--dry-run", action="store_true", help="Print commands and write a session summary without executing.")
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument("--live", action="store_const", const="live", dest="ibkr_mode")
    mode_group.add_argument("--paper", action="store_const", const="paper", dest="ibkr_mode")
    parser.add_argument("--no-ibkr", action="store_true", help="Do not request IBKR data from the scan command.")
    parser.add_argument(
        "--auto-underlying-labels",
        action="store_true",
        help="Run underlying labels in dry-run mode after each scan; normally use the 3-day bat instead.",
    )
    parser.add_argument(
        "--no-post-close-validation",
        action="store_true",
        help="Skip validation report regeneration when the session exits after RTH close.",
    )
    args = parser.parse_args()
    if args.ibkr_mode is None and not args.dry_run and not args.no_ibkr:
        parser.error("a stated --paper or --live mode is required for an IBKR run")
    return args


def main() -> int:
    args = parse_args()
    if not args.expiration:
        args.expiration = next_standard_monthly_expiration(
            reference_date=datetime.now(EASTERN).date(),
            market_calendar=NYSE_CALENDAR,
        )
    tickers = [str(item).upper() for item in args.tickers]
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    session_id = datetime.now().strftime("%Y%m%d_%H%M%S")

    session: Dict[str, Any] = {
        "session_id": session_id,
        "started_at": datetime.now().isoformat(),
        "tickers": tickers,
        "expiration": args.expiration,
        "ibkr_session_stated_by_user": args.ibkr_mode,
        "ibkr_enabled": not args.no_ibkr,
        "session_verification": "disabled_by_user" if args.no_ibkr else "stated_pending_target_check",
        "interval_minutes": args.interval_minutes,
        "dry_run": bool(args.dry_run),
        "events": [],
    }

    first_scan_at: Optional[datetime] = None
    run_count = 0

    while args.max_runs is None or run_count < args.max_runs:
        now_et = datetime.now(EASTERN)
        rth_status = classify_rth(now_et)
        if not args.run_outside_rth and rth_status != "open":
            if rth_status == "before_open" and args.wait_for_open:
                sleep_seconds = min(seconds_until_rth_open(now_et), 300)
                record_event(session, "wait_for_open", {"seconds": sleep_seconds, "now_et": now_et.isoformat()})
                write_session_summary(output_dir, session_id, session)
                time.sleep(max(sleep_seconds, 1))
                continue
            record_event(session, "outside_rth_exit", {"status": rth_status, "now_et": now_et.isoformat()})
            break

        run_count += 1
        run_started_at = datetime.now()
        if first_scan_at is None:
            first_scan_at = run_started_at

        scan_result = run_command(
            build_scan_command(tickers, args.expiration, args.scan_output_dir,
                               ibkr_mode=args.ibkr_mode, use_ibkr=not args.no_ibkr),
            dry_run=args.dry_run,
        )
        record_event(
            session,
            "scan",
            {
                "run": run_count,
                "started_at": run_started_at.isoformat(),
                "returncode": scan_result["returncode"],
                "summary_paths": parse_scan_summary_paths(scan_result["stdout"]),
                "stdout_tail": tail_lines(scan_result["stdout"]),
                "stderr_tail": tail_lines(scan_result["stderr"]),
            },
        )

        elapsed_minutes = (datetime.now() - first_scan_at).total_seconds() / 60.0
        if elapsed_minutes >= args.quote_replay_after_minutes:
            for ticker in tickers:
                replay_result = run_command(
                    build_quote_replay_command(
                        ticker=ticker,
                        output_root=args.output_root,
                        horizon_days=args.horizon_days,
                        limit=args.quote_replay_limit,
                    ),
                    dry_run=args.dry_run,
                )
                record_event(
                    session,
                    "quote_replay_dry_run",
                    {
                        "run": run_count,
                        "ticker": ticker,
                        "returncode": replay_result["returncode"],
                        "stdout_tail": tail_lines(replay_result["stdout"]),
                        "stderr_tail": tail_lines(replay_result["stderr"]),
                    },
                )

        if args.auto_underlying_labels:
            for ticker in tickers:
                label_result = run_command(
                    build_underlying_label_command(
                        ticker=ticker,
                        output_root=args.output_root,
                        horizon_days=args.horizon_days,
                    ),
                    dry_run=args.dry_run,
                )
                record_event(
                    session,
                    "underlying_label_dry_run",
                    {
                        "run": run_count,
                        "ticker": ticker,
                        "returncode": label_result["returncode"],
                        "stdout_tail": tail_lines(label_result["stdout"]),
                        "stderr_tail": tail_lines(label_result["stderr"]),
                    },
                )

        write_session_summary(output_dir, session_id, session)

        if args.max_runs is not None and run_count >= args.max_runs:
            break
        sleep_until = run_started_at + timedelta(minutes=args.interval_minutes)
        sleep_seconds = max((sleep_until - datetime.now()).total_seconds(), 0)
        if not args.run_outside_rth:
            current_et = datetime.now(EASTERN)
            current_window = rth_window(current_et)
            if current_window is None or current_et + timedelta(seconds=sleep_seconds) >= current_window[1]:
                break
        time.sleep(sleep_seconds)

    if not args.no_post_close_validation:
        validation_result = run_command(build_validation_command(args.output_root), dry_run=args.dry_run)
        record_event(
            session,
            "validation_report",
            {
                "returncode": validation_result["returncode"],
                "stdout_tail": tail_lines(validation_result["stdout"]),
                "stderr_tail": tail_lines(validation_result["stderr"]),
            },
        )

    session["finished_at"] = datetime.now().isoformat()
    summary_paths = write_session_summary(output_dir, session_id, session)
    if args.collection_batch:
        from calculation_layer.paper_snapshot_collector import build_report_from_collection_batches, write_empirical_validation_report
        report = build_report_from_collection_batches(args.collection_batch)
        report_base = output_dir / f"paper_empirical_validation_{session_id}"
        summary_paths["empirical_json"] = Path(write_empirical_validation_report(report, report_base.with_suffix(".json")))
        summary_paths["empirical_markdown"] = Path(write_empirical_validation_report(report, report_base.with_suffix(".md")))
    print(f"session_json={summary_paths['json']}")
    print(f"session_md={summary_paths['markdown']}")
    return 0


def classify_rth(now_et: datetime) -> str:
    window = rth_window(now_et)
    if window is None:
        return "closed"
    market_open, market_close = window
    if now_et < market_open:
        return "before_open"
    if now_et >= market_close:
        return "after_close"
    return "open"


def rth_window(now_et: datetime) -> Optional[tuple[datetime, datetime]]:
    if NYSE_CALENDAR is not None:
        schedule = NYSE_CALENDAR.schedule(start_date=now_et.date(), end_date=now_et.date())
        if schedule.empty:
            return None
        market_open = schedule.iloc[0]["market_open"].to_pydatetime().astimezone(EASTERN)
        market_close = schedule.iloc[0]["market_close"].to_pydatetime().astimezone(EASTERN)
        return market_open, market_close
    if now_et.weekday() >= 5:
        return None
    return rth_open(now_et), rth_close(now_et)


def rth_open(now_et: datetime) -> datetime:
    return datetime.combine(now_et.date(), dt_time(9, 30), tzinfo=EASTERN)


def rth_close(now_et: datetime) -> datetime:
    return datetime.combine(now_et.date(), dt_time(16, 0), tzinfo=EASTERN)


def seconds_until_rth_open(now_et: datetime) -> float:
    today_window = rth_window(now_et)
    if today_window is not None and now_et < today_window[0]:
        target = today_window[0]
    else:
        target = None
        for days in range(1, 11):
            candidate = now_et + timedelta(days=days)
            candidate_window = rth_window(candidate)
            if candidate_window is not None:
                target = candidate_window[0]
                break
        if target is None:
            target = rth_open(now_et + timedelta(days=1))
    return max((target - now_et).total_seconds(), 0.0)


def build_scan_command(
    tickers: List[str],
    expiration: str,
    scan_output_dir: str,
    *,
    ibkr_mode: str | None = None,
    use_ibkr: bool = True,
) -> List[str]:
    command = [
        sys.executable,
        "scripts/run_long_call_scan.py",
        "--tickers",
        *tickers,
        "--expiration",
        expiration,
        "--output-dir",
        scan_output_dir,
    ]
    if ibkr_mode in {"live", "paper"}:
        command.append(f"--{ibkr_mode}")
    if use_ibkr:
        command.append("--use-ibkr")
    else:
        command.append("--no-ibkr")
    return command


def build_quote_replay_command(ticker: str, output_root: str, horizon_days: int, limit: int) -> List[str]:
    return [
        sys.executable,
        "scripts/label_recommendation_outcomes.py",
        "--output-dir",
        output_root,
        "--ticker",
        ticker,
        "--auto-option-quote-replay",
        "--horizon-days",
        str(horizon_days),
        "--exit-after-days",
        "0",
        "--limit",
        str(limit),
    ]


def build_underlying_label_command(ticker: str, output_root: str, horizon_days: int) -> List[str]:
    return [
        sys.executable,
        "scripts/label_recommendation_outcomes.py",
        "--output-dir",
        output_root,
        "--ticker",
        ticker,
        "--auto-underlying",
        "--horizon-days",
        str(horizon_days),
    ]


def build_validation_command(output_root: str) -> List[str]:
    return [
        sys.executable,
        "scripts/validate_recommendation_improvement.py",
        "--output-dir",
        output_root,
    ]


def run_command(command: List[str], *, dry_run: bool) -> Dict[str, Any]:
    printable = " ".join(command)
    print(f"[command] {printable}")
    if dry_run:
        return {"returncode": 0, "stdout": printable, "stderr": ""}
    completed = subprocess.run(
        command,
        cwd=REPO_ROOT,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
    )
    if completed.stdout:
        print(completed.stdout, end="")
    if completed.stderr:
        print(completed.stderr, end="", file=sys.stderr)
    return {"returncode": completed.returncode, "stdout": completed.stdout, "stderr": completed.stderr}


def parse_scan_summary_paths(stdout: str) -> Dict[str, str]:
    paths: Dict[str, str] = {}
    for line in (stdout or "").splitlines():
        if line.startswith("json="):
            paths["json"] = line.split("=", 1)[1].strip()
        elif line.startswith("md="):
            paths["markdown"] = line.split("=", 1)[1].strip()
    return paths


def tail_lines(text: str, max_lines: int = 12) -> List[str]:
    lines = [line for line in (text or "").splitlines() if line.strip()]
    return lines[-max_lines:]


def record_event(session: Dict[str, Any], event_type: str, payload: Dict[str, Any]) -> None:
    event = {"type": event_type, "recorded_at": datetime.now().isoformat()}
    event.update(payload)
    session.setdefault("events", []).append(event)


def write_session_summary(output_dir: Path, session_id: str, session: Dict[str, Any]) -> Dict[str, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / f"hourly_rth_session_{session_id}.json"
    md_path = output_dir / f"hourly_rth_session_{session_id}.md"
    write_text_atomic(json_path, json.dumps(session, indent=2, ensure_ascii=False) + "\n")
    write_text_atomic(md_path, render_markdown(session))
    return {"json": json_path, "markdown": md_path}


def render_markdown(session: Dict[str, Any]) -> str:
    lines = [
        f"# Hourly RTH Scan Session - {session.get('session_id')}",
        "",
        f"- Started: {session.get('started_at')}",
        f"- Finished: {session.get('finished_at', 'running')}",
        f"- IBKR session stated by user: {session.get('ibkr_session_stated_by_user') or 'unknown'}",
        f"- Tickers: {', '.join(session.get('tickers') or [])}",
        f"- Expiration: `{session.get('expiration')}`",
        f"- Dry run: {session.get('dry_run')}",
        "",
        "## Events",
        "",
    ]
    for event in session.get("events") or []:
        lines.append(f"- {event.get('recorded_at')} `{event.get('type')}`")
        if event.get("ticker"):
            lines.append(f"  - Ticker: {event.get('ticker')}")
        if event.get("run"):
            lines.append(f"  - Run: {event.get('run')}")
        if event.get("returncode") is not None:
            lines.append(f"  - Return code: {event.get('returncode')}")
        summary_paths = event.get("summary_paths") or {}
        if summary_paths:
            lines.append(f"  - Scan JSON: {summary_paths.get('json', 'n/a')}")
            lines.append(f"  - Scan Markdown: {summary_paths.get('markdown', 'n/a')}")
        stdout_tail = event.get("stdout_tail") or []
        if stdout_tail:
            lines.append(f"  - Last output: `{stdout_tail[-1]}`")
    lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    raise SystemExit(main())
