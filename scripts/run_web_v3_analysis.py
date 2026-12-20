"""Subprocess worker invoked by web_v3 to run a single read-only Ticker+Expiry analysis.

Isolated in its own process so ib_insync's event loop never collides with FastAPI's
uvicorn loop. Enforces PAPER mode (port 4002), read_only=True, zero orders, and
automatically refreshes output/feature_store/ after saving.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import Any, Dict

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _load_report_summary_from_json(json_file: Any) -> Dict[str, Any]:
    """Read authoritative report_summary from the saved report JSON file."""
    if not json_file:
        return {}
    path = Path(str(json_file))
    if not path.is_absolute():
        path = REPO_ROOT / path
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        summary = payload.get("report_summary")
        return summary if isinstance(summary, dict) else {}
    except Exception:
        return {}


def extract_web_summary(result: Any, *, ticker: str, expiration: str | None, use_ibkr: bool) -> Dict[str, Any]:
    """Extract normalized UI summary from OptionsAnalysisSystem.run_complete_analysis()."""
    if not isinstance(result, dict):
        return {"status": "error", "message": "分析引擎未回傳有效結果", "ticker": ticker}
    if result.get("status") == "error":
        return {
            "status": "error",
            "ticker": ticker,
            "expiration": expiration,
            "message": result.get("message") or "分析執行失敗",
            "error_type": result.get("error_type"),
            "read_only": True,
            "ibkr_mode": "paper" if use_ibkr else "offline_no_ibkr",
        }

    raw_data = result.get("raw_data") if isinstance(result.get("raw_data"), dict) else {}
    calcs = result.get("calculations") if isinstance(result.get("calculations"), dict) else {}
    report = result.get("report") if isinstance(result.get("report"), dict) else {}

    report_summary: Dict[str, Any] = {}
    if isinstance(report.get("report_summary"), dict):
        report_summary = report["report_summary"]
    elif report.get("json_file"):
        report_summary = _load_report_summary_from_json(report.get("json_file"))
    elif isinstance(calcs.get("decision_summary"), dict):
        report_summary = calcs["decision_summary"]
    elif isinstance(result.get("report_summary"), dict):
        report_summary = result["report_summary"]

    m1_multi = (
        calcs.get("module1_support_resistance_multi")
        if isinstance(calcs.get("module1_support_resistance_multi"), dict)
        else {}
    )
    expected_68 = None
    m1_results = m1_multi.get("results") if isinstance(m1_multi.get("results"), dict) else {}
    if isinstance(m1_results.get("68%"), dict):
        expected_68 = m1_results["68%"]
    else:
        m1 = (
            calcs.get("module1_support_resistance")
            if isinstance(calcs.get("module1_support_resistance"), dict)
            else {}
        )
        m1_single_results = m1.get("results") if isinstance(m1.get("results"), dict) else {}
        if isinstance(m1_single_results.get("68%"), dict):
            expected_68 = m1_single_results["68%"]

    report_files = {
        k: str(report[k])
        for k in ("json_file", "csv_file", "text_file")
        if report.get(k)
    } or (report.get("files") or report.get("output_files") or report.get("report_files"))

    final_plan = (
        report_summary.get("final_trade_plan")
        if isinstance(report_summary.get("final_trade_plan"), dict)
        else {}
    )
    return {
        "status": result.get("status", "success"),
        "message": result.get("message"),
        "ticker": ticker,
        "expiration": raw_data.get("expiration_date") or expiration,
        "current_price": report_summary.get("current_price") or raw_data.get("current_price"),
        "option_chain_source": raw_data.get("option_chain_source"),
        "trade_recommendation": report_summary.get("trade_recommendation") or "NO_TRADE",
        "recommended_strategy": report_summary.get("recommended_strategy") or "Observe / Wait",
        "trade_reason": (
            report_summary.get("trade_reason")
            or final_plan.get("reason")
            or report_summary.get("summary_reason")
            or result.get("message")
        ),
        "recommended_strike": report_summary.get("recommended_strike"),
        "final_execution_gate": report_summary.get("final_execution_gate"),
        "expected_range_68": expected_68,
        "report_files": report_files,
        "read_only": True,
        "ibkr_mode": "paper" if use_ibkr else "offline_no_ibkr",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ticker", required=True)
    parser.add_argument("--expiration", default=None)
    parser.add_argument("--ibkr-host", default="127.0.0.1")
    parser.add_argument("--ibkr-port", type=int, default=4002)
    parser.add_argument("--use-ibkr", action="store_true")
    parser.add_argument("--output-json", type=Path, required=True)
    args = parser.parse_args()

    # Suppress ib_insync.wrapper position/portfolio INFO echoes (may include account IDs).
    logging.getLogger("ib_insync.wrapper").setLevel(logging.WARNING)

    ticker = args.ticker.strip().upper()
    expiration = args.expiration.strip() if args.expiration else None
    ibkr_client = None

    try:
        from config.settings import settings

        if args.use_ibkr:
            from data_layer.ibkr_client import IBKRClient, validate_ibkr_session_target
            target = validate_ibkr_session_target(
                mode="paper", host=args.ibkr_host, port=args.ibkr_port
            )
            # Align global session declaration required by DataFetcher.__init__.
            settings.IBKR_SESSION_STATED_BY_USER = "paper"
            settings.IBKR_HOST = target["host"]
            ibkr_client = IBKRClient(
                mode="paper", host=target["host"], port=target["port"], client_id=2810
            )
            if not ibkr_client.connect(timeout=8):
                raise RuntimeError("IBKR Gateway Paper (4002) 連線失敗，請確認已開啟並登入 Paper 帳戶。")
        else:
            settings.IBKR_SESSION_STATED_BY_USER = None

        from main import OptionsAnalysisSystem
        system = OptionsAnalysisSystem(use_ibkr=args.use_ibkr, ibkr_client=ibkr_client)
        result = system.run_complete_analysis(
            ticker=ticker,
            expiration=expiration,
            use_ibkr=args.use_ibkr,
        )
        summary = extract_web_summary(result, ticker=ticker, expiration=expiration, use_ibkr=args.use_ibkr)

        args.output_json.parent.mkdir(parents=True, exist_ok=True)
        args.output_json.write_text(
            json.dumps(summary, ensure_ascii=False, indent=2, default=str) + "\n",
            encoding="utf-8",
        )

        # Best-effort feature store refresh so Archive tab stays up to date
        try:
            from scripts.export_feature_store_index import export_feature_store
            export_feature_store(REPO_ROOT / "output", REPO_ROOT / "output" / "feature_store")
        except Exception:
            pass

        return 0 if summary.get("status") != "error" else 1
    except Exception as exc:
        args.output_json.parent.mkdir(parents=True, exist_ok=True)
        args.output_json.write_text(
            json.dumps({
                "status": "error",
                "ticker": ticker,
                "expiration": expiration,
                "message": f"{type(exc).__name__}: {exc}",
                "read_only": True,
            }, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        return 1
    finally:
        if ibkr_client is not None:
            try:
                ibkr_client.disconnect()
            except Exception:
                pass


if __name__ == "__main__":
    raise SystemExit(main())
