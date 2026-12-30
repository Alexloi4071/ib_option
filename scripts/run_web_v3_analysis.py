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


def _extract_four_directions(m22: Dict[str, Any]) -> list[Dict[str, Any]]:
    """Build explicit per-direction summary for Long/Short Call/Put."""
    labels = (
        ("long_call", "Long Call（看漲買權）"),
        ("long_put", "Long Put（看跌賣權）"),
        ("short_call", "Short Call（賣出買權）"),
        ("short_put", "Short Put（賣出賣權）"),
    )
    m22_status = str(m22.get("status") or "unavailable")
    m22_reason = m22.get("reason")
    rows: list[Dict[str, Any]] = []
    for key, label in labels:
        block = m22.get(key) if isinstance(m22.get(key), dict) else {}
        top_recs = block.get("top_recommendations") or block.get("candidate_references")
        top_list = top_recs if isinstance(top_recs, list) else []
        analyzed = block.get("analyzed_strikes")
        analyzed_list = analyzed if isinstance(analyzed, list) else []
        best = None
        if top_list and isinstance(top_list[0], dict):
            best = top_list[0]
        elif isinstance(block.get("best_option"), dict):
            best = block["best_option"]
        elif analyzed_list:
            best = max(
                (item for item in analyzed_list if isinstance(item, dict)),
                key=lambda item: float(
                    item.get("composite_score")
                    if item.get("composite_score") is not None
                    else (
                        item.get("total_score")
                        if item.get("total_score") is not None
                        else (item.get("score") if item.get("score") is not None else -1e9)
                    )
                ),
                default=None,
            )
        strike = (
            (best or {}).get("strike")
            if best is not None and (best or {}).get("strike") is not None
            else (
                block.get("best_strike")
                if block.get("best_strike") is not None
                else block.get("diagnostic_best_strike")
            )
        )
        score = None
        if best is not None:
            for score_key in ("composite_score", "total_score", "score"):
                if best.get(score_key) is not None:
                    score = best[score_key]
                    break
        pop = None
        if best is not None:
            if best.get("win_probability") is not None:
                pop = best.get("win_probability")
            elif best.get("probability_of_profit") is not None:
                pop = best.get("probability_of_profit")
        ev = None
        if best is not None:
            if best.get("expected_value") is not None:
                ev = best.get("expected_value")
            elif best.get("expected_value_per_contract") is not None:
                ev = best.get("expected_value_per_contract")
        count = len(analyzed_list) if analyzed_list else int(block.get("total_analyzed") or len(top_list) or 0)
        if count > 0 and best is not None:
            status = "analyzed"
            reason = None
        elif m22_status == "skipped":
            status = "skipped"
            reason = block.get("reason") or m22_reason or "Module 22 已跳過"
        else:
            status = block.get("status") or "unavailable"
            reason = block.get("reason") or m22_reason or "無符合條件的行使價"
        rows.append({
            "key": key,
            "label": label,
            "status": status,
            "analyzed_count": count,
            "best_strike": strike,
            "score": score,
            "pop": pop,
            "expected_value": ev,
            "expected_value_per_contract": (
                best.get("expected_value_per_contract") if isinstance(best, dict) else None
            ),
            "reason": reason,
        })
    return rows


def _extract_structure_diagnostic(calcs: Dict[str, Any]) -> Dict[str, Any] | None:
    """Return the active bullish/bearish/neutral structure comparator summary."""
    for key in (
        "bullish_structure_comparator",
        "bearish_structure_comparator",
        "neutral_structure_comparator",
    ):
        comp = calcs.get(key)
        if isinstance(comp, dict) and comp.get("status") == "available":
            return {
                "key": key,
                "thesis": comp.get("thesis"),
                "preferred_structure": comp.get("diagnostic_preferred_structure"),
                "reason": comp.get("preferred_reason"),
            }
    return None


def _extract_blocking_reasons(
    report_summary: Dict[str, Any],
    m22: Dict[str, Any],
) -> list[str]:
    """Collect deduplicated human-readable reasons behind NO_TRADE."""
    reasons: list[str] = []
    coverage = m22.get("coverage_audit") if isinstance(m22.get("coverage_audit"), dict) else {}
    for bucket in (
        report_summary.get("core_option_execution_reasons"),
        report_summary.get("data_quality_reasons"),
        coverage.get("reasons"),
    ):
        if isinstance(bucket, list):
            for item in bucket:
                text = str(item or "").strip()
                if text and text not in reasons:
                    reasons.append(text)
    if m22.get("reason"):
        for part in str(m22["reason"]).split(";"):
            text = part.strip()
            if text and text not in reasons:
                reasons.append(text)
    for fallback in (
        report_summary.get("trade_reason"),
        (report_summary.get("final_execution_gate") or {}).get("reason")
        if isinstance(report_summary.get("final_execution_gate"), dict)
        else None,
    ):
        text = str(fallback or "").strip()
        if text and text not in reasons:
            reasons.append(text)
    return reasons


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

    m22 = calcs.get("module22_optimal_strike") if isinstance(calcs.get("module22_optimal_strike"), dict) else {}
    m24 = calcs.get("module24_technical_direction") if isinstance(calcs.get("module24_technical_direction"), dict) else {}
    m24_daily = m24.get("daily_trend") if isinstance(m24.get("daily_trend"), dict) else {}
    m20 = calcs.get("module20_fundamental_health") if isinstance(calcs.get("module20_fundamental_health"), dict) else {}
    m18 = calcs.get("module18_historical_volatility") if isinstance(calcs.get("module18_historical_volatility"), dict) else {}
    iv_hv = m18.get("iv_hv_comparison") if isinstance(m18.get("iv_hv_comparison"), dict) else {}
    pricing_inputs = calcs.get("option_pricing_inputs") if isinstance(calcs.get("option_pricing_inputs"), dict) else {}
    rate_info = pricing_inputs.get("rate") if isinstance(pricing_inputs.get("rate"), dict) else {}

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
    blocking_reasons = _extract_blocking_reasons(report_summary, m22)
    return {
        "status": result.get("status", "success"),
        "message": result.get("message"),
        "ticker": ticker,
        "expiration": raw_data.get("expiration_date") or expiration,
        "current_price": report_summary.get("current_price") or raw_data.get("current_price"),
        "option_chain_source": raw_data.get("option_chain_source"),
        "direction": report_summary.get("direction") or m24_daily.get("trend") or "Unknown",
        "direction_confidence": report_summary.get("direction_confidence"),
        "technical_score": m24_daily.get("score"),
        "fundamental_grade": m20.get("grade"),
        "fundamental_score_pct": m20.get("score_percentage"),
        "iv_environment": report_summary.get("iv_environment"),
        "implied_volatility_pct": report_summary.get("implied_volatility") or raw_data.get("implied_volatility"),
        "historical_volatility_pct": iv_hv.get("historical_volatility_percent"),
        "iv_hv_ratio": iv_hv.get("iv_hv_ratio"),
        "risk_free_rate_pct": rate_info.get("rate_percent"),
        "risk_free_rate_source": rate_info.get("source"),
        "risk_free_rate_status": rate_info.get("status"),
        "trade_recommendation": report_summary.get("trade_recommendation") or "NO_TRADE",
        "recommended_strategy": report_summary.get("recommended_strategy") or "Observe / Wait",
        "trade_reason": (
            report_summary.get("trade_reason")
            or final_plan.get("reason")
            or report_summary.get("summary_reason")
            or result.get("message")
        ),
        "blocking_reasons": blocking_reasons,
        "module22_status": m22.get("status"),
        "module22_execution_mode": m22.get("execution_mode") or report_summary.get("module22_execution_mode"),
        "module22_session_type": m22.get("session_type") or report_summary.get("module22_session_type"),
        "four_directions": _extract_four_directions(m22),
        "structure_diagnostic": _extract_structure_diagnostic(calcs),
        "recommended_strike": report_summary.get("recommended_strike"),
        "final_execution_gate": report_summary.get("final_execution_gate"),
        "expected_range_68": expected_68,
        "report_files": report_files,
        "read_only": True,
        "ibkr_mode": "paper" if use_ibkr else "offline_no_ibkr",
    }


def main() -> int:
    from config.settings import settings

    default_ibkr_host = getattr(settings, "IBKR_HOST", "127.0.0.1") or "127.0.0.1"
    default_ibkr_port = int(getattr(settings, "IBKR_PORT_PAPER", 4002) or 4002)

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ticker", required=True)
    parser.add_argument("--expiration", default=None)
    parser.add_argument("--ibkr-host", default=default_ibkr_host)
    parser.add_argument("--ibkr-port", type=int, default=default_ibkr_port)
    parser.add_argument("--ibkr-client-id", type=int, default=2810)
    parser.add_argument("--use-ibkr", action="store_true")
    parser.add_argument("--output-json", type=Path, required=True)
    args = parser.parse_args()

    # Suppress ib_insync.wrapper position/portfolio INFO echoes (may include account IDs).
    logging.getLogger("ib_insync.wrapper").setLevel(logging.WARNING)

    ticker = args.ticker.strip().upper()
    expiration = args.expiration.strip() if args.expiration else None
    ibkr_client = None

    try:
        if args.use_ibkr:
            from data_layer.ibkr_client import IBKRClient, validate_ibkr_session_target
            target = validate_ibkr_session_target(
                mode="paper", host=args.ibkr_host, port=args.ibkr_port
            )
            # Align global session declaration required by DataFetcher.__init__.
            settings.IBKR_SESSION_STATED_BY_USER = "paper"
            settings.IBKR_HOST = target["host"]
            ibkr_client = IBKRClient(
                mode="paper", host=target["host"], port=target["port"], client_id=args.ibkr_client_id
            )
            if not ibkr_client.connect(timeout=8):
                raise RuntimeError(
                    f"IBKR Paper ({target['port']}) 連線失敗，請確認已開啟並登入 Paper 帳戶。"
                )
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
