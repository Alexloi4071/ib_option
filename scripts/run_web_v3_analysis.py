"""Subprocess worker invoked by web_v3 to run a single read-only Ticker+Expiry analysis.

Isolated in its own process so ib_insync's event loop never collides with FastAPI's
uvicorn loop. Enforces PAPER mode (port 4002), read_only=True, zero orders, and
automatically refreshes output/feature_store/ after saving.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ticker", required=True)
    parser.add_argument("--expiration", default=None)
    parser.add_argument("--ibkr-host", default="127.0.0.1")
    parser.add_argument("--ibkr-port", type=int, default=4002)
    parser.add_argument("--use-ibkr", action="store_true")
    parser.add_argument("--output-json", type=Path, required=True)
    args = parser.parse_args()

    ticker = args.ticker.strip().upper()
    expiration = args.expiration.strip() if args.expiration else None
    ibkr_client = None

    try:
        if args.use_ibkr:
            from data_layer.ibkr_client import IBKRClient, validate_ibkr_session_target
            target = validate_ibkr_session_target(
                mode="paper", host=args.ibkr_host, port=args.ibkr_port
            )
            ibkr_client = IBKRClient(
                mode="paper", host=target["host"], port=target["port"], client_id=2810
            )
            if not ibkr_client.connect(timeout=8):
                raise RuntimeError("IBKR Gateway Paper (4002) 連線失敗，請確認已開啟並登入 Paper 帳戶。")

        from main import OptionsAnalysisSystem
        system = OptionsAnalysisSystem(use_ibkr=args.use_ibkr, ibkr_client=ibkr_client)
        result = system.run_complete_analysis(
            ticker=ticker,
            expiration=expiration,
            use_ibkr=args.use_ibkr,
            interactive=False,
        )

        # Normalize compact JSON summary for web_v3 display
        summary = {}
        if isinstance(result, dict):
            report_summary = result.get("report_summary") or result.get("summary") or {}
            summary = {
                "status": result.get("status", "ok"),
                "message": result.get("message"),
                "ticker": ticker,
                "expiration": result.get("expiration") or expiration,
                "current_price": report_summary.get("current_price") or result.get("current_price"),
                "trade_recommendation": report_summary.get("trade_recommendation") or "NO_TRADE",
                "recommended_strategy": report_summary.get("recommended_strategy") or "Observe / Wait",
                "trade_reason": report_summary.get("trade_reason") or result.get("message"),
                "recommended_strike": report_summary.get("recommended_strike"),
                "final_execution_gate": report_summary.get("final_execution_gate"),
                "expected_range_68": report_summary.get("expected_range_68"),
                "report_files": result.get("report_files") or result.get("output_files"),
                "read_only": True,
                "ibkr_mode": "paper" if args.use_ibkr else "offline_no_ibkr",
            }
        else:
            summary = {"status": "error", "message": "分析引擎未回傳有效結果", "ticker": ticker}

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
