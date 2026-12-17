"""Run long-call strike scans for a fixed ticker set and expiration.

This script is intended for scheduled market-hours IBKR paper runs. It calls the
main analysis pipeline, then writes a compact JSON and Markdown summary focused
on long-call suitability and unusual strike-level positioning.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from config.settings import settings
from main import OptionsAnalysisSystem
from output_layer.output_manager import write_text_atomic
from utils.options_calendar import next_standard_monthly_expiration


DEFAULT_TICKERS = ["MU", "VZ", "NFLX", "MSFT"]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run IBKR long-call strike scan.")
    parser.add_argument("--tickers", nargs="+", default=DEFAULT_TICKERS)
    parser.add_argument("--expiration", default=None,
                        help="Option expiry; defaults to the next standard monthly expiry.")
    parser.add_argument("--output-dir", default="output/long_call_scans")
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument("--live", action="store_const", const="live", dest="ibkr_mode")
    mode_group.add_argument("--paper", action="store_const", const="paper", dest="ibkr_mode")
    ibkr_group = parser.add_mutually_exclusive_group()
    ibkr_group.add_argument("--use-ibkr", action="store_true", dest="use_ibkr")
    ibkr_group.add_argument("--no-ibkr", action="store_false", dest="use_ibkr")
    parser.set_defaults(use_ibkr=True)
    parser.add_argument("--dry-run", action="store_true", help="Only print the planned run.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if not args.expiration:
        args.expiration = next_standard_monthly_expiration()
    tickers = [str(item).upper() for item in args.tickers]
    output_dir = Path(args.output_dir)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    if args.dry_run:
        print(f"tickers={tickers} expiration={args.expiration} output_dir={output_dir}")
        return 0

    if args.ibkr_mode is None and args.use_ibkr:
        print("no IBKR mode stated — use --live or --paper")
        return 2
    settings.IBKR_SESSION_STATED_BY_USER = args.ibkr_mode
    results = []

    for ticker in tickers:
        print(f"[scan] {ticker} {args.expiration}")
        system = OptionsAnalysisSystem(use_ibkr=bool(args.use_ibkr))
        try:
            analysis = system.run_complete_analysis(
                ticker=ticker,
                expiration=args.expiration,
                use_ibkr=bool(args.use_ibkr),
                option_type="C",
            )
        finally:
            try:
                fetcher = getattr(system, "fetcher", None)
                ibkr_client = getattr(fetcher, "ibkr_client", None)
                if ibkr_client and getattr(ibkr_client, "is_connected", lambda: False)():
                    ibkr_client.disconnect()
            except Exception:
                pass

        results.append(summarize_analysis(ticker, args.expiration, analysis))

    payload = {
        "generated_at": datetime.now().isoformat(),
        "ibkr_session_stated_by_user": args.ibkr_mode,
        "expiration": args.expiration,
        "tickers": tickers,
        "results": results,
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / f"long_call_scan_{timestamp}.json"
    md_path = output_dir / f"long_call_scan_{timestamp}.md"
    write_text_atomic(json_path, json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
    write_text_atomic(md_path, render_markdown(payload))
    print(f"json={json_path}")
    print(f"md={md_path}")
    return 0


def summarize_analysis(ticker: str, expiration: str, analysis: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if not isinstance(analysis, dict) or analysis.get("status") != "success":
        return {
            "ticker": ticker,
            "expiration": expiration,
            "status": "error",
            "reason": (analysis or {}).get("message") if isinstance(analysis, dict) else "analysis did not return a result",
        }

    raw_data = analysis.get("raw_data") or {}
    calculations = analysis.get("calculations") or {}
    module22 = calculations.get("module22_optimal_strike") or {}
    strategy_recommendations = calculations.get("strategy_recommendations") or []
    final_plan = (calculations.get("decision_summary") or {}).get("final_trade_plan") or calculations.get("final_trade_plan") or {}

    long_call = module22.get("long_call") or {}
    top_recommendations = [
        compact_recommendation(item)
        for item in (long_call.get("top_recommendations") or [])[:5]
        if isinstance(item, dict)
    ]
    best = top_recommendations[0] if top_recommendations else {}
    long_call_assessment = assess_long_call(best, strategy_recommendations, final_plan)

    calls = extract_option_side(raw_data.get("option_chain"), "calls")
    strike_anomalies = find_strike_anomalies(calls)

    return {
        "ticker": ticker,
        "expiration": expiration,
        "status": "success",
        "current_price": safe_float(raw_data.get("current_price")),
        "current_price_source": raw_data.get("current_price_source"),
        "analysis_report": (analysis.get("report") or {}).get("json_file"),
        "module22_status": module22.get("status"),
        "module22_reason": module22.get("reason"),
        "coverage_audit": module22.get("coverage_audit"),
        "long_call_assessment": long_call_assessment,
        "top_long_call_strikes": top_recommendations,
        "strike_anomalies": strike_anomalies,
    }


def compact_recommendation(item: Dict[str, Any]) -> Dict[str, Any]:
    fields = [
        "strike",
        "composite_score",
        "liquidity_score",
        "greeks_score",
        "iv_score",
        "risk_reward_score",
        "expected_value_score",
        "expected_value_per_contract",
        "expected_return_ratio",
        "probability_of_profit",
        "delta",
        "theta",
        "iv",
        "bid",
        "ask",
        "last_price",
        "mark_price",
        "volume",
        "open_interest",
        "bid_ask_spread_pct",
        "surface_context",
        "event_risk_penalty",
        "reason",
    ]
    return {field: item.get(field) for field in fields if field in item}


def assess_long_call(
    best: Dict[str, Any],
    strategy_recommendations: List[Any],
    final_plan: Dict[str, Any],
) -> Dict[str, Any]:
    if not best:
        return {"suitable": False, "status": "no_candidate", "reasons": ["No long-call candidate was produced."]}

    score = safe_float(best.get("composite_score")) or 0.0
    ev = safe_float(best.get("expected_value_per_contract"))
    spread = safe_float(best.get("bid_ask_spread_pct"))
    event_penalty = safe_float(best.get("event_risk_penalty")) or 0.0
    reasons = []
    suitable = True

    if score < 60:
        suitable = False
        reasons.append(f"Composite score is below 60 ({score:.1f}).")
    if ev is not None and ev < 0:
        suitable = False
        reasons.append(f"Expected value is negative (${ev:.2f} per contract).")
    if spread is not None and spread > 15:
        suitable = False
        reasons.append(f"Bid/ask spread is wide ({spread:.1f}%).")
    if event_penalty >= 5:
        suitable = False
        reasons.append(f"Event volatility penalty is elevated ({event_penalty:.1f}).")

    selected_strategy = str(final_plan.get("strategy") or "").lower()
    if selected_strategy and "long call" not in selected_strategy:
        reasons.append(f"Final plan selected {final_plan.get('strategy')}, not Long Call.")

    if not reasons:
        reasons.append("Long-call candidate passes the basic score, EV, spread, and event-risk checks.")

    return {
        "suitable": suitable,
        "status": "candidate" if suitable else "not_preferred",
        "best_strike": best.get("strike"),
        "best_score": best.get("composite_score"),
        "reasons": reasons,
    }


def find_strike_anomalies(calls: Iterable[Any]) -> List[Dict[str, Any]]:
    rows = [normalize_call_row(item) for item in calls if isinstance(item, dict)]
    rows = [row for row in rows if row.get("strike") is not None]
    if not rows:
        return []

    anomalies: List[Dict[str, Any]] = []
    for metric in ("open_interest", "volume"):
        positive_values = [row[metric] for row in rows if row.get(metric) is not None and row[metric] > 0]
        median = median_value(positive_values)
        if not median or median <= 0:
            continue
        for row in rows:
            value = row.get(metric)
            if value is None or value <= 0:
                continue
            ratio = value / median
            if ratio >= 5 and value >= 100:
                anomalies.append({
                    "strike": row.get("strike"),
                    "metric": metric,
                    "value": value,
                    "median": round(median, 4),
                    "ratio_to_median": round(ratio, 2),
                    "bid": row.get("bid"),
                    "ask": row.get("ask"),
                    "delta": row.get("delta"),
                    "iv_percent": row.get("iv_percent"),
                    "note": f"{metric} is {ratio:.1f}x the positive-strike median.",
                })

    for row in rows:
        bid = row.get("bid")
        ask = row.get("ask")
        mark = row.get("mark_price")
        last = row.get("last_price")
        if bid and ask and ask > bid:
            mid = (bid + ask) / 2.0
            spread_pct = ((ask - bid) / mid) * 100.0 if mid > 0 else None
            if spread_pct is not None and spread_pct >= 25:
                anomalies.append({
                    "strike": row.get("strike"),
                    "metric": "wide_spread",
                    "value": round(spread_pct, 2),
                    "bid": bid,
                    "ask": ask,
                    "delta": row.get("delta"),
                    "iv_percent": row.get("iv_percent"),
                    "note": f"Bid/ask spread is {spread_pct:.1f}%.",
                })
        if mark and last and mark > 0:
            diff_pct = abs(last - mark) / mark * 100.0
            if diff_pct >= 20:
                anomalies.append({
                    "strike": row.get("strike"),
                    "metric": "last_vs_mark_gap",
                    "value": round(diff_pct, 2),
                    "last_price": last,
                    "mark_price": mark,
                    "delta": row.get("delta"),
                    "iv_percent": row.get("iv_percent"),
                    "note": f"Last price differs from mark by {diff_pct:.1f}%.",
                })

    anomalies.sort(key=lambda item: safe_float(item.get("ratio_to_median")) or safe_float(item.get("value")) or 0.0, reverse=True)
    return anomalies[:12]


def extract_option_side(option_chain: Any, side: str) -> List[Dict[str, Any]]:
    if option_chain is None:
        return []

    if isinstance(option_chain, dict):
        values = option_chain.get(side)
    else:
        values = getattr(option_chain, side, None)

    if values is None:
        return []
    if hasattr(values, "to_dict"):
        try:
            return values.to_dict("records")
        except TypeError:
            return []
    if isinstance(values, list):
        return [item for item in values if isinstance(item, dict)]
    if isinstance(values, tuple):
        return [item for item in values if isinstance(item, dict)]
    return []


def normalize_call_row(item: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "strike": safe_float(item.get("strike")),
        "bid": safe_float(item.get("bid")),
        "ask": safe_float(item.get("ask")),
        "last_price": safe_float(item.get("lastPrice", item.get("last_price"))),
        "mark_price": safe_float(item.get("markPrice", item.get("mark_price"))),
        "volume": safe_float(item.get("volume")),
        "open_interest": safe_float(item.get("openInterest", item.get("open_interest"))),
        "delta": safe_float(item.get("delta")),
        "iv_percent": safe_float(item.get("implied_volatility_percent", item.get("impliedVolatility"))),
    }


def render_markdown(payload: Dict[str, Any]) -> str:
    lines = [
        f"# Long Call Scan - {payload.get('generated_at')}",
        "",
        f"IBKR session stated by user: {payload.get('ibkr_session_stated_by_user') or 'unknown'}",
        "",
        f"Expiration: `{payload.get('expiration')}`",
        "",
    ]
    for item in payload.get("results") or []:
        lines.append(f"## {item.get('ticker')}")
        if item.get("status") != "success":
            lines.append(f"- Status: error - {item.get('reason')}")
            lines.append("")
            continue
        assessment = item.get("long_call_assessment") or {}
        lines.append(f"- Current price: {format_value(item.get('current_price'))} ({item.get('current_price_source') or 'unknown source'})")
        lines.append(f"- Long call: {assessment.get('status')} at strike {format_value(assessment.get('best_strike'))}, score {format_value(assessment.get('best_score'))}")
        for reason in assessment.get("reasons") or []:
            lines.append(f"- Reason: {reason}")
        lines.append("- Top strikes:")
        for rec in item.get("top_long_call_strikes") or []:
            lines.append(
                f"  - {format_value(rec.get('strike'))}: score {format_value(rec.get('composite_score'))}, "
                f"EV {format_value(rec.get('expected_value_per_contract'))}, "
                f"delta {format_value(rec.get('delta'))}, spread {format_value(rec.get('bid_ask_spread_pct'))}%"
            )
        anomalies = item.get("strike_anomalies") or []
        if anomalies:
            lines.append("- Strike anomalies:")
            for anomaly in anomalies:
                lines.append(f"  - {format_value(anomaly.get('strike'))}: {anomaly.get('note')}")
        else:
            lines.append("- Strike anomalies: none detected by the configured thresholds.")
        lines.append(f"- Full report: {item.get('analysis_report') or 'n/a'}")
        lines.append("")
    return "\n".join(lines)


def median_value(values: List[float]) -> Optional[float]:
    if not values:
        return None
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2.0


def safe_float(value: Any) -> Optional[float]:
    if value in (None, ""):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(number) or math.isinf(number):
        return None
    return number


def format_value(value: Any) -> str:
    number = safe_float(value)
    if number is None:
        return "n/a"
    if abs(number) >= 100:
        return f"{number:.2f}"
    return f"{number:.4g}"


if __name__ == "__main__":
    raise SystemExit(main())
