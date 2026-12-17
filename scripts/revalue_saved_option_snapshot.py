"""Re-rank a saved IBKR option-chain snapshot at its original observation time."""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from calculation_layer.cross_ticker_ranker import joint_decisions_from_rank_rows, scan_and_rank
from data_layer.freshness import parse_timestamp
from calculation_layer.snapshot_model_details import build_snapshot_model_details
from output_layer.output_manager import write_text_atomic


_REPORT_FIELDS = (
    "ticker", "expiration", "strike", "conId", "localSymbol", "delta", "bid", "ask", "entry_basis",
    "days_to_expiration", "entry_price_below_intrinsic",
    "entry_premium", "comparison_cost_per_contract", "comparison_cost_label",
    "max_profit_per_contract", "max_loss_per_contract", "diagnostic_expected_value_per_contract",
    "diagnostic_probability_of_profit", "diagnostic_probability_of_touch", "ranking_score",
    "ranking_eligibility", "execution_blocked", "execution_block_reasons",
)


def _evaluation_time(payload: dict[str, Any]) -> str:
    # Preserve the valuation clock used by the original calculation. A later
    # stock-monitor diagnostic timestamp must not change expiry time/freshness.
    original = parse_timestamp(payload.get('evaluation_time'))
    if original is not None:
        return original.isoformat()
    timestamps = []
    parsed = parse_timestamp(payload.get("evaluation_time"))
    if parsed is not None:
        timestamps.append(parsed)
    market_data = (payload.get("ibkr_context") or {}).get("market_data") or {}
    parsed = parse_timestamp(market_data.get("timestamp"))
    if parsed is not None:
        timestamps.append(parsed)
    for chain in (payload.get("snapshots") or {}).values():
        if not isinstance(chain, dict):
            continue
        for side in ("calls", "puts"):
            for contract in chain.get(side) or []:
                if not isinstance(contract, dict):
                    continue
                observed = (
                    contract.get("quote_observed_at")
                    or contract.get("observed_at")
                    or contract.get("captured_at")
                )
                parsed = parse_timestamp(observed)
                if parsed is not None:
                    timestamps.append(parsed)
    if not timestamps:
        raise ValueError("Snapshot has no usable IBKR or option quote observation timestamp")
    return max(timestamps).isoformat()


def _timestamp_timezone_status(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        return "missing"
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return "invalid"
    return "timezone_encoded" if parsed.tzinfo is not None and parsed.utcoffset() is not None else "timezone_not_encoded"


def _report_row(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(row, dict):
        return None
    return {field: row.get(field) for field in _REPORT_FIELDS}


def revalue_snapshot(source: str | Path, output_dir: str | Path, *, report_root: str | Path | None = None) -> dict[str, Any]:
    source_path = Path(source).resolve()
    source_bytes = source_path.read_bytes()
    payload = json.loads(source_bytes.decode("utf-8"))
    snapshots = payload.get("snapshots")
    if not isinstance(snapshots, dict) or not snapshots:
        raise ValueError("Source JSON must contain non-empty IBKR snapshots")

    expirations_by_ticker: dict[str, list[str]] = {}
    for key in snapshots:
        ticker, separator, expiry = str(key).partition(":")
        if not separator or not ticker or not expiry:
            raise ValueError(f"Invalid ticker/expiry snapshot key: {key}")
        expirations_by_ticker.setdefault(ticker.upper(), []).append(expiry)
    expiry_scopes = {tuple(sorted(set(values))) for values in expirations_by_ticker.values()}
    if len(expiry_scopes) > 1:
        raise ValueError("A single cross-ticker snapshot must use the same expiry scope for every ticker")

    class SavedSnapshotFetcher:
        def get_option_chain(self, ticker: str, expiry: str, **_kwargs: Any) -> dict[str, Any]:
            key = f"{ticker.upper()}:{expiry}"
            if key not in snapshots:
                raise KeyError(f"No saved snapshot for {key}")
            return copy.deepcopy(snapshots[key])

        def get_daily_candles(self, ticker: str, **_kwargs: Any):
            from calculation_layer.trading_context import frame_from_evidence
            evidence = ((payload.get('forecast_context') or {}).get('daily_inputs') or {}).get(ticker.upper())
            if not evidence:
                raise ValueError(f'No saved daily input for {ticker}')
            return frame_from_evidence(copy.deepcopy(evidence))

    context = payload.get("ibkr_context") or {}
    can_recompute_forecast = all(
        (((payload.get('forecast_context') or {}).get('daily_inputs') or {}).get(ticker) or {}).get('rows')
        for ticker in expirations_by_ticker
    )
    ranked = scan_and_rank(
        SavedSnapshotFetcher(),
        sorted(expirations_by_ticker),
        sorted({expiry for values in expirations_by_ticker.values() for expiry in values}),
        current_prices=context.get("underlying_prices") or {},
        current_price_sources=context.get("underlying_price_sources") or {},
        current_price_freshness_by_ticker=context.get("underlying_price_freshness") or {},
        current_price_observed_at_by_ticker=context.get("underlying_price_observed_at") or {},
        forecast_context_by_key=None if can_recompute_forecast else (payload.get("forecast_context") or {}).get("contexts") or {},
        evaluation_time=_evaluation_time(payload),
        limit=max(20, int(payload.get("candidate_count") or 20)),
        include_all_strikes=True,
    )
    saved_trading_contexts = payload.get("trading_context_by_ticker") or {}
    if saved_trading_contexts:
        # Reuse the historical direction result; the offline fetcher has no
        # daily-bar provider and must not silently downgrade it to unavailable.
        ranked["joint_decision_by_ticker_expiry"] = joint_decisions_from_rank_rows(
            ranked.get("candidate_audit_rows") or [],
            forecast_contexts=(ranked.get('forecast_context') or {}).get('contexts') or {},
            evaluation_time=_evaluation_time(payload),
            trading_contexts=saved_trading_contexts,
        )
    if not can_recompute_forecast:
        ranked['forecast_context'] = copy.deepcopy(payload.get('forecast_context') or {})
    ranked['source_forecast_context'] = copy.deepcopy(payload.get('forecast_context') or {})
    ranked['trading_context_by_ticker'] = copy.deepcopy(saved_trading_contexts)
    ranked['ibkr_context'] = copy.deepcopy(context)
    ranked['generated_at'] = payload.get('generated_at')
    ranked['tickers'] = sorted(expirations_by_ticker)
    ranked['current_market_data'] = False
    ranked['revaluation_context'] = {
        'source_file': str(source_path), 'source_sha256': hashlib.sha256(source_bytes).hexdigest(),
        'original_evaluation_time_preserved': True, 'ibkr_connection_attempted': False,
        'forecast_recomputed_from_saved_daily_inputs': can_recompute_forecast,
        'source_invalid_quote_marker_unreplayable_rows': sum(
            'invalid_quote_value' in (row.get('quote_quality_warnings') or [])
            and not row.get('invalid_quote_fields')
            for row in payload.get('candidate_audit_rows') or [] if isinstance(row, dict)
        ),
    }
    ranked['snapshot_model_details'] = build_snapshot_model_details(ranked)
    from calculation_layer.forecast_outcome_validation import build_forecast_validation_records
    ranked['forecast_validation'] = build_forecast_validation_records(ranked, origin='offline_recalculation')

    strategies = {}
    for name, board in (ranked.get("strategy_rankings") or {}).items():
        strategies[name] = {
            "candidate_count": board.get("row_count", 0),
            "review_candidate_count": board.get("review_candidate_count", 0),
            "top_3": [_report_row(row) for row in board.get("top_3", [])],
            "lowest_cost_candidate": _report_row(board.get("lowest_cost_candidate")),
            "lowest_cost_summary": board.get("lowest_cost_summary"),
        }

    result = {
        "status": "historical_diagnostic_only",
        "purpose": "offline_revaluation_of_saved_ibkr_snapshot",
        "source_file": str(source_path),
        "source_sha256": hashlib.sha256(source_bytes).hexdigest(),
        "source_generated_at": payload.get("generated_at"),
        "source_generated_at_timezone_status": _timestamp_timezone_status(payload.get("generated_at")),
        "source_market_data_context": context.get("market_data"),
        "evaluation_time": _evaluation_time(payload),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "current_market_data": False,
        "ibkr_connection_attempted": False,
        "order_submission": "disabled",
        "source_snapshot_count": len(snapshots),
        "candidate_count": ranked.get("candidate_count", 0),
        "candidate_execution_quality": ranked.get("candidate_execution_quality"),
        "diagnostic_expected_value_coverage": ranked.get("diagnostic_expected_value_coverage"),
        "strategy_rankings": strategies,
        "joint_decision_by_ticker_expiry": ranked.get('joint_decision_by_ticker_expiry') or {},
        "trading_context_by_ticker": saved_trading_contexts,
        'snapshot_model_details': ranked['snapshot_model_details'],
    }

    stem = source_path.stem + "_historical_revaluation"
    destination = Path(output_dir)
    destination.mkdir(parents=True, exist_ok=True)
    json_path = destination / f"{stem}.json"
    markdown_path = destination / f"{stem}.md"
    if source_path.resolve() in {json_path.resolve(), markdown_path.resolve()}:
        raise ValueError("revaluation output must be separate from the source snapshot")
    write_text_atomic(json_path, json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n")

    lines = [
        "# 歷史 IBKR 期權快照重評",
        "",
        f"- 原始快照：`{source_path}`",
        f"- 原始 SHA-256：`{result['source_sha256']}`",
        f"- 行情觀察時點：{result['evaluation_time']}",
        f"- 原始產生時間：{result['source_generated_at']}",
        f"- 原始產生時間時區狀態：{result['source_generated_at_timezone_status']}；重評時點只採用 IBKR 行情觀察時間。",
        "- 本次未連接 IBKR；不是目前行情，不是交易建議。",
        f"- 候選合約策略列：{result['candidate_count']}；可供複核：{(result['candidate_execution_quality'] or {}).get('review_candidate_count', 0)}。",
        f"- 診斷模型 EV 覆蓋：{(result['diagnostic_expected_value_coverage'] or {}).get('available_count', 0)}/{result['candidate_count']}；未經歷史結果校準，不是經驗勝率。",
        "",
        "## 各策略排名與最低成本",
        "",
    ]
    labels = {
        "long_call": "買權長倉", "long_put": "認沽長倉",
        "short_call": "買權短倉", "short_put": "認沽短倉",
    }
    gate = result.get("candidate_execution_quality") or {}
    gate_lines = [
        "## 推薦品質閘門",
        "",
        f"- 閘門狀態：{gate.get('status', 'unavailable')}；通過 {gate.get('review_candidate_count', 0)}，診斷封鎖 {gate.get('diagnostic_only_count', 0)}。",
        f"- 只被 OI 新鮮度或 quote condition 證據阻擋：{gate.get('provider_evidence_only_blocked_count', 0)}；另有其他阻擋：{gate.get('other_blocked_count', 0)}。",
        "- 單項阻擋數可重疊；反事實數字是診斷，不代表放行或建議。",
    ]
    for strategy, values in (gate.get("by_strategy") or {}).items():
        gate_lines.append(
            f"- {labels.get(strategy, strategy)}：候選 {values.get('candidate_count', 0)}，"
            f"可供複核 {values.get('review_candidate_count', 0)}，"
            f"僅缺證據阻擋 {values.get('provider_evidence_only_blocked_count', 0)}，"
            f"其他阻擋 {values.get('other_blocked_count', 0)}。"
        )
    gate_lines.append("")
    section_index = lines.index("## 各策略排名與最低成本")
    lines[section_index:section_index] = gate_lines
    cost_labels = {
        "premium_debit": "買入權利金成本",
        "assignment_capital_required": "指派所需資金",
        "covered_share_or_margin_requirement": "備兌持股或保證金需求",
    }
    reason_labels = {
        "covered_share_capital_proxy_does_not_rank_strikes": "備兌持股資金代理值不隨行使價改變，不能按行使價排名",
        "no_candidate_with_valid_two_sided_entry_quote": "沒有有效雙邊入場報價",
    }
    for strategy, board in strategies.items():
        lines.extend([f"### {labels.get(strategy, strategy)}", ""])
        for position, row in enumerate(board["top_3"], 1):
            if row is None:
                continue
            lines.append(
                f"{position}. {row.get('ticker')} 到期日 {row.get('expiration')}，行使價 {row.get('strike')}；"
                f"排名分數={row.get('ranking_score')}；模型 EV={row.get('diagnostic_expected_value_per_contract')}；"
                f"比較成本={row.get('comparison_cost_per_contract')}；"
                f"狀態={'僅供診斷' if row.get('ranking_eligibility') == 'diagnostic_only' else '可供複核'}。"
            )
        cheapest = board.get("lowest_cost_candidate")
        summary = board.get("lowest_cost_summary") or {}
        if cheapest:
            lines.append(
                f"- 有效雙邊報價中的最低比較成本：{cheapest.get('ticker')} "
                f"到期日 {cheapest.get('expiration')}，行使價 {cheapest.get('strike')}，"
                f"{cheapest.get('comparison_cost_per_contract')} "
                f"({cost_labels.get(cheapest.get('comparison_cost_label'), '成本代理值')})；"
                "此為報價成本比較，仍須先通過推薦品質閘門。"
            )
        else:
            reason = summary.get("reason") or summary.get("status")
            lines.append(f"- 最低成本候選：不可用（{reason_labels.get(reason, reason)}）。")
        lines.append("")
    lines.extend(['## 四策略獨立分析', '',
                  '沿用原始快照及預測輸入，各策略分別排名，不產生跨策略優勝者；模型未經歷史校準，沒有通過閘門的候選仍不推薦。', ''])
    names = {'long_call': '看漲買入', 'long_put': '看跌買入', 'short_call': '賣出看漲', 'short_put': '賣出看跌'}
    for key, decision in result['joint_decision_by_ticker_expiry'].items():
        lines.append(f"- {key}：各策略獨立列示，共 {decision.get('eligible_count', 0)} 個條件覆核候選。")
        if decision.get('reason'):
            lines.append(f"  共同輸入問題：{decision['reason']}")
        for strategy, details in (decision.get('strategy_summary') or {}).items():
            lines.append(f"  - {names.get(strategy, strategy)}：{details.get('eligible_count', 0)}／{details.get('candidate_count', 0)} 通過。")
            for reason, count in (details.get('selection_blocker_counts') or {}).items():
                lines.append(f"    {reason}：{count}。")
    write_text_atomic(markdown_path, "\n".join(lines).rstrip() + "\n")
    # Persist the full recalculated evidence beside the compact summary so the
    # TXT can be audited against its actual inputs, not a different source run.
    from scripts.run_cross_ticker_rank_scan import _json_safe, render_markdown
    from output_layer.option_decision_report import render_option_decision_report
    analysis_path = destination / f'{stem}_analysis.json'
    write_text_atomic(analysis_path, json.dumps(_json_safe(ranked), ensure_ascii=False, indent=2, allow_nan=False) + '\n')
    write_text_atomic(analysis_path.with_suffix('.md'), render_markdown(ranked))
    report_files = []
    for ticker in ranked['tickers']:
        match = re.search(r'(\d{8}_\d{6})', source_path.stem)
        stamp = match.group(1) if match else source_path.stem
        report_path = Path(report_root or destination) / ticker / f'report_{ticker}_{stamp}_integrated.txt'
        write_text_atomic(report_path, render_option_decision_report(ranked, ticker=ticker, source_path=analysis_path))
        report_files.append(str(report_path))
    return {"json_file": str(json_path), "markdown_file": str(markdown_path),
            'analysis_file': str(analysis_path), 'report_files': report_files, "result": result}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", help="Saved JSON artifact containing an IBKR option snapshot")
    parser.add_argument("--output-dir", default="output/cross_ticker_rankings")
    parser.add_argument('--user-report-dir', default=None, help='Root for per-ticker integrated TXT reports')
    args = parser.parse_args()
    source_path = Path(args.source).resolve()
    output_json = Path(args.output_dir) / f"{Path(args.source).stem}_historical_revaluation.json"
    output_markdown = output_json.with_suffix(".md")
    if source_path in {output_json.resolve(), output_markdown.resolve()}:
        parser.error("revaluation outputs must be separate from the source snapshot")
    result = revalue_snapshot(args.source, args.output_dir, report_root=args.user_report_dir)
    print(json.dumps({key: value for key, value in result.items() if key != "result"}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
