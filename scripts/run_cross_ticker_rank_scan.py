"""Run the Phase 7 cross-ticker ranking workflow in read-only mode.

This command is deliberately separate from the legacy opportunity scanner. It
uses the configured DataFetcher (IBKR-first in Paper/live mode), writes an
auditable ranking artifact, and has no order submission path.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from config.settings import settings
from data_layer.data_fetcher import DataFetcher
from data_layer.ibkr_client import (
    IBKRClient,
    normalize_ibkr_expiration,
    resolve_ibkr_connection_target,
    validate_ibkr_session_target,
)
from output_layer.output_manager import OutputPathManager, write_text_atomic
from output_layer.option_decision_report import (
    build_ibkr_session_metadata,
    render_expiry_fallback_note,
    render_option_decision_report,
)
from scanner_service import ScannerService
from utils.options_calendar import EASTERN, select_listed_expirations


def positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a whole number") from exc
    if number <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return number


def valid_port(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a whole number") from exc
    if not 1 <= number <= 65535:
        raise argparse.ArgumentTypeError("must be between 1 and 65535")
    return number


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run read-only Phase 7 cross-ticker option ranking.")
    parser.add_argument("--tickers", nargs="+", required=True)
    parser.add_argument(
        "--expiration", nargs="+", required=False, default=None,
        help=(
            "Explicit expiry values; aliases are canonicalized before fetch. "
            "When omitted, IBKR listed expiries from 30 to 90 calendar days "
            "are selected for the read-only comparison."
        ),
    )
    parser.add_argument(
        "--fallback-to-previous-expiry", action="store_true",
        help=(
            "For one ticker and one explicit expiry, use the nearest earlier "
            "IBKR-listed expiry if the requested expiry is unlisted or its option chain is empty."
        ),
    )
    parser.add_argument("--screening-json", help="Optional JSON list/object containing screening rows.")
    parser.add_argument("--limit", type=positive_int, default=20)
    parser.add_argument("--output", default="output/cross_ticker_rankings/latest.json")
    parser.add_argument(
        "--user-report-dir", default=None,
        help=(
            "Optional root for per-ticker user reports. Defaults to output/ "
            "when the ranking artifact is under output/, preserving "
            "output/TICKER/report_TICKER_YYYYMMDD_HHMMSS.txt."
        ),
    )
    parser.add_argument("--collection-batch-output", default=None,
                        help="Optional Paper collection batch path; full candidate rows are saved when available.")
    parser.add_argument(
        "--with-rth-quality", action="store_true",
        help="Collect read-only RTH quality evidence through the ranking run's existing IBKR session.",
    )
    parser.add_argument(
        "--with-account-evidence", action="store_true",
        help="Collect read-only account/margin/FX evidence through the existing IBKR session.",
    )
    parser.add_argument("--dry-run", action="store_true", help="Write the plan without connecting to IBKR.")
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument("--live", action="store_const", const="live", dest="ibkr_mode")
    mode_group.add_argument("--paper", action="store_const", const="paper", dest="ibkr_mode")
    parser.add_argument("--ibkr-host", default=None)
    parser.add_argument("--ibkr-port", type=valid_port, default=None)
    args = parser.parse_args()
    if not args.dry_run and args.ibkr_mode is None:
        parser.error("a stated --paper or --live mode is required unless --dry-run is explicit")
    output_path = Path(args.output).resolve()
    protected_paths = [output_path, output_path.with_suffix(".md")]
    if args.collection_batch_output:
        protected_paths.append(Path(args.collection_batch_output).resolve())
    if args.screening_json:
        protected_paths.append(Path(args.screening_json).resolve())
    if len(set(protected_paths)) != len(protected_paths):
        parser.error("ranking, Markdown, collection, and screening paths must be separate")
    return args


def load_screening(path: str | None) -> List[Any] | None:
    if not path:
        return None
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(payload, dict):
        payload = payload.get("rows") or payload.get("screening") or []
    if not isinstance(payload, list):
        raise ValueError("screening JSON must be a list or an object containing rows")
    return payload


def _canonical_expiry_values(values: Any) -> List[str]:
    canonical = set()
    for value in values or []:
        item = value[0] if isinstance(value, (tuple, list)) and value else value
        try:
            canonical.add(normalize_ibkr_expiration(item)["canonical"])
        except (TypeError, ValueError):
            continue
    return sorted(canonical)


def _snapshot_has_option_rows(snapshot: Any) -> bool:
    if not isinstance(snapshot, dict):
        return False
    for side in ("calls", "puts"):
        rows = snapshot.get(side)
        if rows is None:
            continue
        if hasattr(rows, "empty"):
            if not rows.empty:
                return True
        else:
            try:
                if len(rows) > 0:
                    return True
            except TypeError:
                continue
    return False


def _json_safe(value: Any) -> Any:
    """Convert pandas/numpy values into structured, standards-safe JSON data."""
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if hasattr(value, "to_dict"):
        try:
            records = value.to_dict("records")
        except (TypeError, ValueError):
            try:
                records = value.to_dict(orient="records")
            except (TypeError, ValueError):
                records = None
        if records is not None:
            return _json_safe(records)
    if hasattr(value, "item") and not isinstance(value, (str, bytes)):
        try:
            return _json_safe(value.item())
        except (TypeError, ValueError):
            pass
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if hasattr(value, "isoformat") and callable(value.isoformat):
        try:
            return value.isoformat()
        except (TypeError, ValueError):
            pass
    return value


def _write_snapshot_checkpoint(
    output: Path, payload: Dict[str, Any], context: Dict[str, Any],
) -> None:
    """Atomically preserve partial quotes without marking a scan complete."""
    checkpoint = {
        **context, **payload,
        'schema_version': 'option_scan_partial_snapshot_v1',
        'checkpoint_at': datetime.now(timezone.utc).isoformat(),
        'status': 'partial_snapshot_only',
        'ranking_completed': False,
        'read_only': True,
        'execution_blocked': True,
        'order_submission': 'disabled',
    }
    write_text_atomic(
        output,
        json.dumps(_json_safe(checkpoint), indent=2, ensure_ascii=False,
                   allow_nan=False, default=str) + "\n",
    )


def render_markdown(result: Dict[str, Any]) -> str:
    screening = result.get("screening") or {}
    status = result.get("status", "completed")
    candidate_quality = result.get("candidate_execution_quality") or {}
    blocker_counts = candidate_quality.get("blocker_counts") or {}
    strategy_labels = {
        "long_call": "買權長倉", "long_put": "認沽長倉",
        "short_call": "買權短倉", "short_put": "認沽短倉",
    }
    value_labels = {
        "completed": "完成", "blocked": "被阻擋", "partial": "部分完成",
        "all_blocked": "所有候選均受阻", "eligible_for_review": "可供複核",
        "unavailable": "不可用", "diagnostic_only": "僅供診斷",
        "available": "可用", "unspecified": "未指定", "unknown": "未知",
        "n/a": "未提供", "none": "無", "None": "未提供",
        "True": "是", "False": "否", "1": "即時", "2": "凍結",
        "3": "延遲", "4": "延遲凍結",
        "review_candidate": "可供複核", "ibkr_snapshot": "IBKR 快照",
        "not_available_from_reqMktData": "IBKR reqMktData 未提供",
        "not_available_from_ticker": "IBKR Ticker 未提供",
        "unavailable_from_ticker": "IBKR Ticker 未提供",
        "diagnostic_only_do_not_treat_as_trade_recommendation": "僅供診斷，不應視為交易建議",
        "premium_debit": "買入權利金成本", "assignment_capital_required": "指派所需資金",
        "covered_share_or_margin_requirement": "備兌持股或保證金需求",
        "strategy_scoped_diagnostic_ev_feature_rank": "各策略內期望值（EV）與品質特徵診斷排名",
        "quality_diagnostic_only": "僅依報價品質作診斷排序",
        "within_strategy_only": "只在各自策略內比較",
        "all_listed": "全部已上市行使價",
        "near_spot_or_bounded": "接近現價或指定範圍",
        "ibkr_listed_default": "依 IBKR 上市到期日清單選擇",
        "ibkr_secdef_opt_params": "IBKR 期權合約參數資料",
        "ibkr_stock_last": "IBKR 正股最新成交價",
        "ibkr_stock_market_price": "IBKR 正股市場價",
        "ibkr_stock_bid_ask_mid": "IBKR 正股買賣盤中價",
        "ibkr_stock_quote": "IBKR 正股報價",
        "ibkr_option_model_greeks": "IBKR 期權模型希臘值內含正股價",
        "observed_recent": "最近觀察",
        "unknown": "未知",
        "user_explicit_input": "使用者指定到期日",
        "MODEL_PREFERENCE": "模型偏好",
        "INDEPENDENT_REVIEW": "四策略分別覆核",
        "NO_TRADE": "不交易",
        "shared_forecast_EV_divided_by_finite_max_loss_before_costs": "共同預測 EV／有限最大損失（未扣成本）",
        "within_strategy_feature_rank_with_shared_forecast_payoffs_before_costs": "各策略特徵排名與共用分布損益（未扣成本）",
        "us_equity_options_usd": "美元美股期權範圍",
        "within_limits": "在風險限制內",
        "informational_currency_mismatch": "貨幣不一致（僅供資訊）",
        "broker_margin_delta_not_requested": "尚未請求 IBKR what-if 保證金變化",
        "stock_quote_only": "只有正股報價",
        "option_model_only": "只有期權模型正股價",
        "same_window_small_difference": "同一觀察時段內的小幅差異",
        "mixed_snapshot_time_unknown": "兩個快照時間未能核實",
        "mixed_snapshot_time_over_60s": "兩個快照相隔超過 60 秒",
        "price_mismatch_over_0.25pct": "兩個快照價格差異超過 0.25%",
        "provider_timestamp_unavailable": "供應商時間戳未提供",
        "unavailable": "不可用",
        "explicit": "使用者明確指定",
        "explicit_with_previous_expiry_fallback": "使用者指定日期，可回退至最近較早到期日",
        "do_not_treat_as_trade_recommendation": "不可視為交易建議",
        "daily_ohlcv_plus_option_chain_iv": "日線成交資料與期權鏈隱含波幅",
        "ibkr_option_chain": "IBKR 期權鏈",
    }
    reason_labels = {
        "entry_price_below_intrinsic": "入場報價低於內含價值",
        "exchange_provenance_missing": "缺少交易所來源資訊",
        "invalid_or_missing_entry_quote": "入場報價無效或缺失",
        "invalid_quote_value": "報價數值無效",
        "one_sided_or_missing_quote": "單邊報價或報價缺失",
        "open_interest_not_fresh": "未能確認未平倉合約數據的新鮮度",
        "quote_condition_unverified": "無法驗證報價條件",
        "wide_spread": "買賣價差過闊",
        "stale_quote": "報價過時",
        "crossed_market": "買賣盤交叉",
        "outside_rth_unverified": "無法確認報價來自正常交易時段",
    }
    def display(value: Any) -> str:
        return value_labels.get(str(value), str(value))

    blocker_text = ", ".join(
        f"{reason_labels.get(name, name)}：{count} 列" for name, count in sorted(blocker_counts.items())
    ) or "無"
    fallback_notes = [
        f"- {ticker} {note}"
        for ticker in (result.get("expiry_selection") or {}).get("fallback_by_ticker") or {}
        if (note := render_expiry_fallback_note(result, ticker))
    ]
    session = build_ibkr_session_metadata(result)
    if session.get("uses_saved_snapshot"):
        session_lines = ["本次使用已保存的 IBKR 期權鏈進行離線重評。"]
    elif session.get("ibkr_enabled") is False:
        session_lines = [
            "IBKR 已停用，因此本次無法取得期權鏈；這是系統設定狀態，並非市場數據訂閱問題。",
            "決策狀態：NO_TRADE；原因：ibkr_disabled。",
        ]
    else:
        opra = session.get("opra_subscribed") or "未知，請於 Client Portal 核實"
        enabled = session.get("ibkr_enabled")
        connected = session.get("ibkr_connected")
        session_lines = [
            f"啟用={display(enabled) if enabled is not None else '未提供'}；"
            f"連線={display(connected) if connected is not None else '未提供'}；"
            f"模式={session.get('ibkr_mode') or '未提供'}；連接埠={session.get('ibkr_port') or '未提供'}；"
            f"Client ID={session.get('client_id') or '未提供'}。",
            f"市場資料類型={session.get('market_data_type') if session.get('market_data_type') is not None else '未提供'}"
            f"（{session.get('market_data_type_label') or '未提供'}）；"
            f"來源={session.get('market_data_type_source') or '未提供'}；OPRA={opra}。",
            f"觀察時間：美東={session.get('observed_at_et') or '未提供'}；"
            f"澳門={session.get('observed_at_local') or '未提供'}；"
            f"供應商時間戳={session.get('provider_timestamp') or '未提供'}。",
        ]
    session_lines.append(
        f"用戶聲明工作階段：{session.get('ibkr_session_stated_by_user') or '未提供'}；"
        f"來源={session['ibkr_session_source']}；工作階段不符={session['session_mismatch']}。"
    )
    if session.get("session_mismatch"):
        session_lines.append("此工作階段的結果標記為 UNVERIFIED（未核實）。")
    market_data_label = "原快照的市場資料" if session.get("uses_saved_snapshot") else "市場資料"
    lines = [
        "# 跨標的期權排名（唯讀）",
        "",
        "## IBKR 唯讀工作階段",
        "",
        *[f"- {line}" for line in session_lines],
        "",
        f"- 產生時間：{result.get('generated_at', 'n/a')}",
        f"- 狀態：{display(status)}",
        f"- 股票代號：{', '.join(screening.get('tickers') or []) or 'n/a'}",
        f"- 到期日請求數：{result.get('requested_count', 0)}",
        f"- 快照成功數：{result.get('snapshot_count', 0)}",
        f"- 候選列數：{result.get('candidate_count', 0)}",
        f"- 顯示排名列數：{len(result.get('ranked') or [])}",
        f"- 排名方法：{display(result.get('ranking_method', 'unspecified'))}",
        f"- 排名範圍：{display(result.get('ranking_scope', 'within_strategy_only'))}",
        f"- 行使價掃描範圍：{display((result.get('strike_scan') or {}).get('requested_scope', 'unknown'))}",
        f"- 完整行使價覆蓋：{(result.get('strike_scan') or {}).get('full_scope_snapshot_count', 0)}/{(result.get('strike_scan') or {}).get('snapshot_count', 0)} 個快照",
        "- 策略比較：共同決策使用同一預測分布、共同 EV 及有限最大損失；各策略內診斷分數仍只在策略內比較。",
        f"- 可執行期望值（EV）覆蓋：{(result.get('expected_value_coverage') or {}).get('available_count', 0)}/{(result.get('expected_value_coverage') or {}).get('candidate_count', 0)}",
        f"- 診斷模型期望值（EV）覆蓋：{(result.get('diagnostic_expected_value_coverage') or {}).get('available_count', 0)}/{(result.get('diagnostic_expected_value_coverage') or {}).get('candidate_count', 0)}",
        f"- 第 42 模組波動率預測覆蓋：{(result.get('forecast_coverage') or {}).get('available_count', 0)}/{(result.get('forecast_coverage') or {}).get('candidate_count', 0)} 個候選列",
        "- 下單提交：已停用（唯讀掃描）",
        f"- 候選報價品質閘門：{display(candidate_quality.get('status', 'unavailable'))} "
        f"（可供複核={candidate_quality.get('review_candidate_count', 0)}，"
        f"僅供診斷={candidate_quality.get('diagnostic_only_count', 0)}）",
        f"- 全候選宇宙的品質阻擋原因：{blocker_text}",
        "",
        "## 到期日選擇",
        "",
        f"- 模式：{display((result.get('expiry_selection') or {}).get('mode', 'unknown'))}",
        f"- 日曆日範圍：{(result.get('expiry_selection') or {}).get('minimum_calendar_days', 'n/a')} 至 {(result.get('expiry_selection') or {}).get('maximum_calendar_days', 'n/a')}",
        f"- 已選到期日：{', '.join(result.get('selected_expirations') or (result.get('expiry_selection') or {}).get('selected') or []) or 'none'}",
        f"- 到期日來源：{display((result.get('expiry_selection') or {}).get('provider', 'n/a'))}",
        *fallback_notes,
        "",
        "## 掃描算法",
        "",
        "- 第 1 階段：每個股票與到期日只向 IBKR 請求一次完整行使價宇宙。",
        "- 第 2 階段：對每個合約計算策略特徵，包括方向敏感度（Delta）、隱含波動率（IV）、歷史波動率（HV）、波動率曲面、未平倉合約（OI）、成交量、價差及資金條件。",
        "- 第 3 階段：對買權長倉、認沽長倉、買權短倉、認沽短倉分開排名；顯示列數限制不會改變各策略前三名。",
        f"- 是否使用完整候選宇宙排名：{display((result.get('scan_algorithm') or {}).get('full_universe_ranked', False))}",
        "",
        "## IBKR 資料環境",
        "",
        f"- {market_data_label}：{('即時' if ((result.get('ibkr_context') or {}).get('market_data') or {}).get('code') == 1 else display(((result.get('ibkr_context') or {}).get('market_data') or {}).get('data_type', '不可用')))}；正常交易時段={'是' if ((result.get('ibkr_context') or {}).get('market_data') or {}).get('is_rth') is True else '否'}",
        "- 正股掃描前快照（向 IBKR 請求期權鏈前）：",
    ]
    ibkr_context = result.get("ibkr_context") or {}
    underlying_prices = ibkr_context.get("underlying_prices") or {}
    underlying_context = ibkr_context.get("underlying_price_context") or {}
    for ticker in sorted(set(underlying_prices) | set(underlying_context)):
        context = underlying_context.get(ticker) or {}
        price = context.get("price", underlying_prices.get(ticker))
        source = display(context.get("source", (ibkr_context.get("underlying_price_sources") or {}).get(ticker, "n/a")))
        observed_at = context.get("observed_at") or context.get("quote_observed_at") or (
            ibkr_context.get("underlying_price_observed_at") or {}
        ).get(ticker) or "未提供"
        freshness = display(context.get("freshness", (ibkr_context.get("underlying_price_freshness") or {}).get(ticker, "unknown")))
        lines.append(
            f"- `{ticker}`：價格={display(price if price is not None else 'n/a')}；"
            f"來源={source}；本地觀察時間={observed_at}；時效={freshness}"
        )
    if not underlying_prices and not underlying_context:
        lines.append("- 未提供正股掃描前快照")
    lineage = result.get("underlying_price_lineage") or {}
    if lineage:
        lines.extend(["", "## 候選計算的正股價格來源", ""])
        lines.append(
            "- 以下是完整候選宇宙實際採用的正股價格；它可能晚於掃描前快照，"
            "兩者不可直接視為同一時間點。"
        )
        for key, item in lineage.items():
            if not isinstance(item, dict):
                continue
            lines.append(
                f"- `{key}`：候選列={item.get('candidate_row_count', 0)}；"
                f"正股與期權模型快照狀態={', '.join(f'{display(name)} {count} 列' for name, count in (item.get('provenance_status_counts') or {}).items()) or '未提供'}"
            )
            for calculation in item.get("calculation_prices") or []:
                lines.append(
                    f"  - 計算採用價格={display(calculation.get('price') if calculation.get('price') is not None else 'n/a')}；"
                    f"來源={display(calculation.get('source'))}；觀察時間={calculation.get('observed_at') or '未提供'}；"
                    f"使用列數={calculation.get('row_count', 0)}"
                )
            for model in item.get("option_model_underlyings") or []:
                lines.append(
                    f"  - 期權模型內含正股價={display(model.get('price') if model.get('price') is not None else 'n/a')}；"
                    f"來源={display(model.get('source'))}；觀察時間={model.get('observed_at') or '未提供'}；"
                    f"使用列數={model.get('row_count', 0)}"
                )
    lines.extend(["", "## 排名列", ""])
    if candidate_quality.get("review_candidate_count", 0) == 0 and candidate_quality.get("diagnostic_only_count", 0):
        expiry_heading = lines.index("## 到期日選擇")
        lines[expiry_heading:expiry_heading] = [
            "- 判讀限制：本次沒有候選通過報價品質閘門；所有排名只供診斷，不能視為可執行交易或預期盈利。",
            "",
        ]
    revalidation = result.get("revalidation")
    if isinstance(revalidation, dict):
        lines.extend([
            "## 重驗範圍",
            "",
            f"- 來源檔案：{revalidation.get('source_artifact', 'n/a')}",
            f"- 是否重新抓取即時資料：{display(revalidation.get('live_refresh', False))}",
            f"- 目的：{revalidation.get('purpose', 'n/a')}",
            f"- 注意：{revalidation.get('warning', '歷史重驗，不代表目前市場建議')}",
            "",
        ])
    for index, row in enumerate(result.get("ranked") or [], 1):
        disposition = row.get("ranking_disposition") or (
            "diagnostic_only_do_not_treat_as_trade_recommendation"
            if row.get("ranking_eligibility") == "diagnostic_only"
            else "review_candidate"
        )
        lines.append(
            f"{index}. `{row.get('ticker')}` `{row.get('expiration')}` "
            f"`{strategy_labels.get(row.get('strategy'), row.get('strategy'))}` 策略排名="
            f"{row.get('strategy_rank', 'n/a')}/{row.get('strategy_candidate_count', 'n/a')} "
            f"分數={display(row.get('ranking_score', 'n/a'))} 資料來源={display(row.get('snapshot_source', 'n/a'))} "
            f"資格={display(row.get('ranking_eligibility', 'n/a'))} "
            f"說明={display(disposition)} "
            f"執行阻擋原因={','.join(reason_labels.get(x, x) for x in (row.get('execution_block_reasons') or [])) or '無'}"
        )
    strategy_rankings = result.get("strategy_rankings") or (result.get("summary") or {}).get("by_strategy") or {}
    if strategy_rankings:
        lines.extend(["", "## 各策略排行榜（分開計分）", ""])
        for strategy, details in sorted(strategy_rankings.items()):
            if not isinstance(details, dict):
                continue
            lines.append(
                f"- `{strategy_labels.get(strategy, strategy)}`：候選列={details.get('row_count', 0)}；可複核={details.get('review_candidate_count', 0)}；"
                f"僅供診斷={details.get('diagnostic_only_count', 0)}；最高分={details.get('top_score', 'n/a')}；"
                f"最高分標的={details.get('top_ticker', 'n/a')} {details.get('top_expiration', '')}"
            )
            for top_index, top in enumerate(details.get('top_3') or [], 1):
                comparison_cost = top.get('comparison_cost_per_contract')
                comparison_cost_label = top.get('comparison_cost_label') or 'unavailable'
                lines.append(
                    f"  - 第 {top_index} 名：`{top.get('ticker')}` `{top.get('expiration')}` "
                    f"行使價={top.get('strike', 'n/a')} 方向敏感度（Delta）={display(top.get('delta', 'n/a'))} "
                    f"分數={display(top.get('ranking_score', 'n/a'))} "
                    f"預期值（EV）={display(top.get('diagnostic_expected_value_per_contract', top.get('expected_value_per_contract', 'n/a')))} "
                    f"成本={display(comparison_cost if comparison_cost is not None else 'n/a')} "
                    f"成本基準={display(comparison_cost_label)} "
                    f"權利金收入={display(top.get('entry_credit_per_contract', 'n/a'))} "
                    f"資格={display(top.get('ranking_eligibility', 'n/a'))}"
                )
            lowest = details.get('lowest_cost_candidate')
            lowest_summary = details.get("lowest_cost_summary") or {}
            if lowest_summary.get("status") == "same_across_candidates":
                lines.append(
                    f"  - 備兌持股資金估算={display(lowest_summary.get('comparison_cost_per_contract', 'n/a'))}；"
                    f"按現價乘合約乘數估算，{lowest_summary.get('comparable_candidate_count', 0)} 個有效報價合約的估算相同，"
                    "不能用來挑行使價，也不是 IBKR 保證金數字。"
                )
            elif isinstance(lowest, dict):
                lowest_basis = lowest.get('comparison_cost_label', 'unavailable')
                lowest_title = {
                    "premium_debit": "最低買入權利金成本",
                    "assignment_capital_required": "最低指派資金需求",
                    "covered_share_or_margin_requirement": "最低備兌持股或保證金需求",
                }.get(lowest_basis, "最低比較成本")
                if lowest.get("ranking_eligibility") == "diagnostic_only":
                    lowest_title += "（僅供診斷）"
                lines.append(
                    f"  - {lowest_title}：`{lowest.get('ticker')}` `"
                    f"{lowest.get('expiration')}` 行使價={lowest.get('strike', 'n/a')} "
                    f"數值={display(lowest.get('comparison_cost_per_contract', 'n/a'))} "
                    f"成本基準={display(lowest.get('comparison_cost_label', 'unavailable'))} "
                    f"權利金收入={display(lowest.get('entry_credit_per_contract', 'n/a'))} "
                    f"資格={display(lowest.get('ranking_eligibility', 'n/a'))}"
                )
            else:
                unavailable_reason = lowest_summary.get("reason")
                reason_text = {
                    "no_candidate_with_valid_two_sided_entry_quote": "沒有候選具備有效雙邊入場報價及有效價格檢查",
                }.get(unavailable_reason, "缺少合約乘數或資金基準")
                lines.append(f"  - 最低成本：不可用（{reason_text}）")
    joint_decisions = result.get("joint_decision_by_ticker_expiry") or {}
    if joint_decisions:
        independent_scope = any(isinstance(item, dict) and item.get('selection_scope') == 'independent_strategies'
                                for item in joint_decisions.values())
        lines.extend(["", '## 四策略獨立分析' if independent_scope else '## 四策略共同決策', ""])

        def metric_text(value: Any) -> str:
            try:
                number = float(value)
            except (TypeError, ValueError):
                return display(value if value is not None else "n/a")
            if not math.isfinite(number):
                return "未提供"
            return f"{number:.2f}"

        def probability_text(value: Any) -> str:
            try:
                number = float(value)
            except (TypeError, ValueError):
                return display(value if value is not None else "n/a")
            if not math.isfinite(number):
                return "未提供"
            return f"{number * 100.0:.2f}%" if 0.0 <= number <= 1.0 else f"{number:.2f}"

        def volatility_text(value: Any) -> str:
            try:
                number = float(value)
            except (TypeError, ValueError):
                return display(value if value is not None else "n/a")
            if not math.isfinite(number) or number < 0:
                return "未提供"
            return f"{number * 100.0:.2f}%"

        def ev_comparison_text(metrics: Dict[str, Any]) -> str:
            forecast_ev = metrics.get("ev_forecast", metrics.get("expected_value_per_contract"))
            return (
                f"預測波動率 EV/張={metric_text(forecast_ev)}；"
                f"市場 IV={volatility_text(metrics.get('market_iv_decimal'))}；"
                f"市場 IV EV/張={metric_text(metrics.get('ev_at_market_iv'))}"
            )

        for key, decision in sorted(joint_decisions.items()):
            if not isinstance(decision, dict):
                continue
            action = display(decision.get("action", "NO_TRADE"))
            status_value = display(decision.get("status", "unavailable"))
            eligible_count = decision.get("eligible_count", 0)
            ranking_basis = display(decision.get("ranking_basis", "n/a"))
            independent = decision.get('selection_scope') == 'independent_strategies'
            lines.append(
                f"- `{key}`：共同狀態={status_value}；共同動作={action}；"
                f"可執行候選={eligible_count}；共同排序依據={ranking_basis}；"
                f"機率已校準={'是' if decision.get('probability_calibrated') is True else '否'}"
            )
            selected = decision.get("selected_candidate")
            if independent:
                lines.append('  - 四策略各自排名，沒有跨策略優勝者；技術方向只作各策略適合度背景。')
            elif isinstance(selected, dict):
                metrics = selected.get("joint_metrics") or {}
                lines.append(
                        f"  - 可執行 winner：`{strategy_labels.get(selected.get('strategy'), selected.get('strategy', 'n/a'))}` "
                    f"行使價={selected.get('strike', 'n/a')}；"
                    f"{ev_comparison_text(metrics)}；"
                    f"最大損失/張={metric_text(metrics.get('max_loss_per_contract'))}；"
                    f"到期獲利機率={probability_text(metrics.get('probability_of_profit_at_expiry'))}；"
                    f"觸及行使價機率={probability_text(metrics.get('probability_of_touch_strike'))}"
                )
            else:
                diagnostic = decision.get("diagnostic_candidate")
                diagnostic_text = ""
                if isinstance(diagnostic, dict):
                    diagnostic_metrics = diagnostic.get("joint_metrics") or {}
                    diagnostic_text = (
                        f"；最高診斷候選={strategy_labels.get(diagnostic.get('strategy'), diagnostic.get('strategy', 'n/a'))} "
                        f"行使價={diagnostic.get('strike', 'n/a')}；"
                        f"{ev_comparison_text(diagnostic_metrics)}"
                    )
                lines.append(f"  - 可執行 winner：無（不能視為交易建議）{diagnostic_text}")
            for strategy, summary in sorted((decision.get("strategy_summary") or {}).items()):
                if not isinstance(summary, dict):
                    continue
                blockers = summary.get("selection_blocker_counts") or {}
                blocker_text = ", ".join(
                    f"{reason}：{count}"
                    for reason, count in sorted(blockers.items())
                ) or "無"
                diagnostic = summary.get("diagnostic_candidate")
                diagnostic_text = "無"
                if isinstance(diagnostic, dict):
                    diagnostic_metrics = diagnostic.get("joint_metrics") or {}
                    diagnostic_text = (
                        f"行使價={diagnostic.get('strike', 'n/a')}；"
                        f"{ev_comparison_text(diagnostic_metrics)}；"
                        f"到期獲利機率={probability_text(diagnostic_metrics.get('probability_of_profit_at_expiry'))}"
                    )
                lines.append(
                    f"  - {strategy_labels.get(strategy, strategy)}："
                    f"可執行={summary.get('eligible_count', 0)}；診斷候選={diagnostic_text}；"
                    f"阻擋={blocker_text}"
                )
            for limitation in decision.get("limitations") or []:
                lines.append(f"  - 限制：{limitation}")
    account_evidence = result.get("account_evidence") or {}
    if account_evidence:
        lines.extend(["", "## 帳戶風險與適用性", ""])
        account_fx = account_evidence.get("fx_conversion") or {}
        account_risk = account_evidence.get("portfolio_risk") or {}
        margin_snapshot = account_evidence.get("margin_snapshot") or {}
        margin_delta = account_risk.get("broker_margin_delta") or {}
        risk_breaches = account_risk.get("risk_breaches") or []
        breach_labels = {
            "concentration_limit": "集中度超過限制",
            "delta_limit": "Delta 超過限制",
            "margin_headroom_limit": "保證金餘額不足",
            "margin_currency_unresolved": "保證金貨幣未能配對",
            "candidate_currency_out_of_scope": "候選貨幣超出分析範圍",
        }
        risk_warnings = account_risk.get("risk_warnings") or account_evidence.get("warnings") or []
        warning_labels = {
            "out_of_scope_positions_informational_only": "範圍外持倉只作資訊用途",
            "fx_conversion_ignored_us_options_scope": "美元期權範圍不使用範圍外匯率",
            "broker_margin_delta_not_requested": "尚未請求 IBKR what-if 保證金變化",
        }

        def account_warning_text(value: Any) -> str:
            text = str(value)
            if text.startswith("out_of_scope_positions:"):
                return f"範圍外持倉貨幣：{text.split(':', 1)[1]}"
            if text.startswith("option_greeks_missing:"):
                return f"持倉 Greeks 缺失：{text.split(':', 1)[1]}"
            return warning_labels.get(text, text)

        missing_currencies = account_fx.get("missing_currencies") or []
        lines.append(
            f"- 帳戶證據狀態={display(account_evidence.get('status', 'unavailable'))}；"
            f"分析範圍={display(account_risk.get('risk_scope', 'n/a'))}；"
            f"範圍內風險狀態={display(account_risk.get('risk_status', 'unavailable'))}；"
            f"範圍內貨幣={account_risk.get('scope_currency', 'USD')}"
        )
        lines.append(
            f"- 全帳戶 FX 狀態={display(account_fx.get('status', 'unavailable'))}；"
            f"基準貨幣={account_fx.get('base_currency') or '未提供'}；"
            f"缺少貨幣={', '.join(missing_currencies) if missing_currencies else '無'}"
        )
        lines.append(
            f"- 保證金快照={display(margin_snapshot.get('status', 'unavailable'))}；"
            f"what-if 保證金變化={display(margin_delta.get('status', 'unavailable'))}"
        )
        if risk_breaches:
            lines.append(
                "- 風險阻擋：" + ", ".join(
                    breach_labels.get(str(item), str(item)) for item in risk_breaches
                )
            )
        out_of_scope = account_risk.get("out_of_scope_currencies") or []
        if out_of_scope:
            lines.append(f"- 範圍外持倉貨幣：{', '.join(str(item) for item in out_of_scope)}")
        if risk_warnings:
            lines.append(
                "- 風險提示：" + ", ".join(
                    account_warning_text(item) for item in risk_warnings
                )
            )
        lines.append(
            "- 判讀：帳戶風險或資金證據受阻只會阻止帳戶適用性／交易放行；"
            "不把它改寫成期權價格、Greeks 或共同模型計算成功。"
        )
    coverage = result.get("candidate_coverage") or {}
    if coverage:
        lines.extend(["", "## 候選覆蓋範圍", ""])
        lines.append(f"- 涵蓋股票數：{coverage.get('ticker_count', 0)}")
        for item in coverage.get("by_ticker") or []:
            strategies = item.get('strategies', {})
            strategy_counts = ", ".join(
                f"{strategy_labels.get(name, name)}：{count} 列"
                for name, count in strategies.items()
            )
            lines.append(
                f"- `{item.get('ticker')}`：{item.get('candidate_count', 0)} 個候選；"
                f"到期日={', '.join(item.get('expirations') or [])}；"
                f"策略分布={strategy_counts}"
            )
    quality_by_key = result.get("market_data_quality_by_ticker_expiry") or {}
    if quality_by_key:
        lines.extend(["", "## 各股票與到期日的行情資料品質", ""])
        for key, quality in quality_by_key.items():
            total_contracts = quality.get("total_contracts") or quality.get("requested_contract_count") or 0

            def coverage(field: str) -> str:
                value = quality.get(field)
                if value is not None and total_contracts:
                    return f"{value}/{total_contracts}"
                return display(value if value is not None else "n/a")

            lines.append(
                f"- `{key}`：行情類型={display(quality.get('market_data_type', 'unavailable'))}；"
                f"希臘值覆蓋率={quality.get('model_greeks_rate_pct')}%；"
                f"隱含波動率（IV）覆蓋率={quality.get('model_iv_rate_pct')}%；"
                f"雙邊報價={quality.get('two_sided_quote_count')}；"
                f"流動性資料={quality.get('liquidity_tick_count')}"
            )
            lines.append(
                f"  - 證據覆蓋：未平倉合約數值={coverage('open_interest_source_count')}；"
                f"未平倉合約日期={coverage('open_interest_as_of_count')}；"
                f"報價條件={coverage('quote_condition_available_count')}；"
                f"交易所來源={coverage('exchange_provenance_count')}"
            )
            lines.append(
                f"  - 本地降級計算：IV={quality.get('local_iv_fallback_count', 0)}；"
                f"Greeks={quality.get('local_greeks_fallback_count', 0)}；"
                f"失敗={quality.get('local_calculation_failed_count', 0)}"
            )
    forecast_context = result.get("forecast_context") or {}
    contexts = forecast_context.get("contexts") or {}
    if contexts:
        lines.extend(["", "## 第 42 模組波動率預測（各股票與到期日）", ""])
        for key, context in contexts.items():
            if not isinstance(context, dict):
                continue
            value = context.get("forecast_volatility_percent")
            if value is None and context.get("forecast_volatility") is not None:
                value = float(context["forecast_volatility"]) * 100.0
            value_text = f"{value:.2f}%" if isinstance(value, (int, float)) else "不可用"
            provenance = context.get("provenance") or {}
            source = provenance.get("source") or context.get("model_name") or "n/a"
            reason = context.get("reason")
            suffix = f"；原因={reason}" if reason else ""
            lines.append(
                f"- `{key}`：狀態={display(context.get('status', 'unavailable'))}；"
                f"預測波動率={value_text}；資料來源={display(source)}{suffix}"
            )
        for error in forecast_context.get("errors") or []:
            lines.append(f"- 預測資料錯誤 `{error.get('key')}`：{error.get('error')}")
    if result.get("fetch_errors"):
        lines.extend(["", "## 資料擷取錯誤", ""])
        for error in result["fetch_errors"]:
            lines.append(f"- `{error.get('key')}`：{error.get('error')}")
    if result.get("governance_warnings"):
        lines.extend(["", "## 風險與治理提示", ""])
        lines.extend(f"- {warning}" for warning in result["governance_warnings"])
    return "\n".join(lines) + "\n"


def run(args: argparse.Namespace) -> Dict[str, Any]:
    tickers = list(dict.fromkeys(str(item).upper() for item in args.tickers if item))
    explicit_expirations = list(dict.fromkeys(str(item) for item in (getattr(args, "expiration", None) or []) if item))
    expirations = list(explicit_expirations)
    screening = load_screening(args.screening_json)
    if screening is None:
        screening = [{"ticker": ticker, "screening_source": "cli"} for ticker in tickers]
    plan: Dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "tickers": tickers,
        "expirations": expirations,
        "mode": getattr(args, "ibkr_mode", None) or "unknown",
        "ibkr_session_stated_by_user": getattr(args, "ibkr_mode", None),
        "dry_run": bool(args.dry_run or not getattr(args, "ibkr_mode", None)),
        "read_only": True,
        "execution_blocked": True,
        "execution_blocked_reason": "order_submission_disabled_read_only",
        "order_submission": "disabled",
        "expiry_selection": {
            "mode": "explicit" if explicit_expirations else "ibkr_listed_default",
            "minimum_calendar_days": None if explicit_expirations else 30,
            "maximum_calendar_days": None if explicit_expirations else 90,
            "requested": explicit_expirations,
            "selected": [],
            "provider": "user_explicit_input" if explicit_expirations else None,
        },
        "strike_scan": {
            "requested_scope": "all_listed",
            "include_all_strikes": True,
            "provider": "IBKR option chain",
        },
    }
    fallback_to_previous_expiry = bool(getattr(args, "fallback_to_previous_expiry", False))
    if fallback_to_previous_expiry and (len(tickers) != 1 or len(explicit_expirations) != 1):
        return {
            **plan,
            "status": "blocked",
            "fetch_errors": [{
                "key": "expiry_fallback_scope",
                "error": "previous_expiry_fallback_requires_one_ticker_and_one_explicit_expiry",
            }],
            "governance_warnings": ["expiry_fallback_scope_is_single_ticker_single_expiry"],
        }
    if plan["dry_run"]:
        plan["screening"] = {"tickers": tickers, "source": "cli", "read_only": True}
        plan["governance_warnings"] = ["dry_run_no_ibkr_connection"]
        if not getattr(args, "ibkr_mode", None):
            plan["governance_warnings"].append("no_ibkr_mode_stated")
        return plan

    target = validate_ibkr_session_target(
        mode=args.ibkr_mode,
        host=getattr(args, "ibkr_host", None),
        port=getattr(args, "ibkr_port", None),
    )
    client = IBKRClient(
        client_id=random.randint(1300, 1899),
        mode=target["mode"],
        host=target["host"],
        port=target["port"],
    )
    client.account_id = getattr(settings, "IBKR_ACCOUNT_ID", None) or None
    client.session_statement = {
        **getattr(client, "session_statement", {}),
        "account_id": client.account_id,
    }
    try:
        connection_error = None
        try:
            connected = client.connect(timeout=10)
        except Exception as exc:
            connected = False
            connection_error = f"{type(exc).__name__}: {exc}"
        if not connected:
            error_message = connection_error or "IBKR connection failed"
            return {
                **plan,
                "status": "blocked",
                "screening": {"tickers": tickers, "source": "cli", "read_only": True},
                "ibkr_context": {
                    "mode": target["mode"],
                    "host": client.host,
                    "port": client.port,
                    "client_id": client.client_id,
                    "read_only": True,
                    "connection": "failed",
                },
                "requested_count": len(tickers) * len(expirations),
                "snapshot_count": 0,
                "candidate_count": 0,
                "ranked": [],
                "fetch_errors": [{"key": "ibkr_connection", "error": error_message}],
                "governance_warnings": [
                    "ibkr_connection_failed_no_market_data_collected",
                    "ranking_artifact_is_blocked_and_contains_no_candidates",
                ],
            }

        plan["ibkr_enabled"] = True
        connected_context = {
            "mode": target["mode"],
            "host": client.host,
            "port": client.port,
            "client_id": client.client_id,
            "read_only": True,
            "connection": "connected",
        }

        # An omitted expiry is a real workflow mode, not an instruction to
        # use the nearest/previous expiry.  Resolve the complete listed
        # universe in the 30--90 calendar-day guardrail from the same IBKR
        # session that will fetch the option chains.  This keeps contract
        # metadata on one provider and prevents a Yahoo/yfinance expiry list
        # from being mixed with IBKR quotes.
        fallback_context: Dict[str, Any] = {}
        listed_expirations_for_fallback: List[str] = []
        requested_expiration_for_fallback: str | None = None
        if fallback_to_previous_expiry:
            ticker = tickers[0]
            requested_expiration_for_fallback = normalize_ibkr_expiration(explicit_expirations[0])["canonical"]
            metadata_error = None
            try:
                listed_expirations_for_fallback = _canonical_expiry_values(
                    client.get_option_expirations(ticker)
                )
            except Exception as exc:
                metadata_error = f"{type(exc).__name__}: {exc}"
            if not listed_expirations_for_fallback and metadata_error is None:
                metadata_error = "ibkr_option_expiration_metadata_unavailable"
            earlier_expirations = [
                expiry for expiry in listed_expirations_for_fallback
                if expiry < requested_expiration_for_fallback
            ]
            requested_is_listed = requested_expiration_for_fallback in listed_expirations_for_fallback
            selected_expiration = (
                requested_expiration_for_fallback if requested_is_listed
                else earlier_expirations[-1] if earlier_expirations
                else requested_expiration_for_fallback
            )
            fallback_reason = (
                "expiry_metadata_unavailable" if metadata_error
                else "requested_expiration_not_listed" if not requested_is_listed and earlier_expirations
                else "no_earlier_listed_expiration" if not requested_is_listed
                else None
            )
            fallback_context = {
                "ticker": ticker,
                "requested": requested_expiration_for_fallback,
                "selected": selected_expiration,
                "fallback_applied": selected_expiration != requested_expiration_for_fallback,
                "fallback_reason": fallback_reason,
                "listed_expirations_checked": listed_expirations_for_fallback,
                "metadata_error": metadata_error,
            }
            expirations = [selected_expiration]
            plan["expirations"] = list(expirations)
            plan["expiry_selection"] = {
                "mode": "explicit_with_previous_expiry_fallback",
                "minimum_calendar_days": None,
                "maximum_calendar_days": None,
                "requested": [requested_expiration_for_fallback],
                "selected": list(expirations),
                "provider": "ibkr_secdef_opt_params",
                "fallback_by_ticker": {ticker: dict(fallback_context)},
            }
        if not expirations:
            expiry_by_ticker: Dict[str, List[str]] = {}
            expiry_errors: List[Dict[str, Any]] = []
            for ticker in tickers:
                try:
                    listed = client.get_option_expirations(ticker) or []
                    selected = [
                        expiry for expiry, _days in select_listed_expirations(
                            listed,
                            now=datetime.now(EASTERN),
                            min_days=30,
                            max_days=90,
                        )
                    ]
                    expiry_by_ticker[ticker] = selected
                    expirations.extend(selected)
                except Exception as exc:
                    expiry_by_ticker[ticker] = []
                    expiry_errors.append({
                        "key": f"{ticker}:expiration_metadata",
                        "ticker": ticker,
                        "error": "ibkr_expiration_metadata_failed",
                        "reason": f"{type(exc).__name__}: {exc}",
                    })
            expirations = sorted(set(expirations))
            plan["expirations"] = list(expirations)
            plan["expiry_selection"].update({
                "selected": expirations,
                "by_ticker": expiry_by_ticker,
                "provider": "ibkr_secdef_opt_params",
            })
            if expiry_errors:
                plan["expiry_selection"]["errors"] = expiry_errors
            if not expirations:
                # Without a listed expiry there is no bounded chain universe
                # to request.  Return a blocked artifact instead of silently
                # falling back to an arbitrary expiry or another provider.
                # Keep one well-formed error record per ticker.  The former
                # fallback accidentally built a dictionary comprehension as a
                # single list item, which made blocked artifacts harder to
                # consume and could omit the ticker-specific reason.
                fetch_errors = expiry_errors or [
                    {
                        "key": f"{ticker}:expiration_metadata",
                        "ticker": ticker,
                        "error": "no_listed_expiration_in_default_window",
                        "reason": "IBKR returned no listed expiry between 30 and 90 calendar days",
                    }
                    for ticker in tickers
                ]
                for item in fetch_errors:
                    item.setdefault("error", "no_listed_expiration_in_default_window")
                    item.setdefault("reason", "IBKR returned no listed expiry between 30 and 90 calendar days")
                return {
                    **plan,
                    "status": "blocked",
                    "screening": {"tickers": tickers, "source": "cli", "read_only": True},
                    "ibkr_context": {
                        **connected_context,
                        "market_data": client.get_market_data_type(),
                    },
                    "requested_count": 0,
                    "snapshot_count": 0,
                    "candidate_count": 0,
                    "ranked": [],
                    "fetch_errors": fetch_errors,
                    "governance_warnings": [
                        "no_listed_expiration_in_default_30_to_90_day_window",
                        "option_chain_not_requested_without_bounded_expiry_universe",
                    ],
                }
        else:
            plan["expiry_selection"]["selected"] = list(expirations)

        current_prices: Dict[str, float] = {}
        current_price_sources: Dict[str, str] = {}
        current_price_freshness: Dict[str, str] = {}
        current_price_observed_at: Dict[str, str] = {}
        underlying_price_context: Dict[str, Any] = {}
        stock_monitor_requests: Dict[str, Any] = {}
        unavailable_tickers: List[str] = []
        for ticker in tickers:
            try:
                snapshot = None
                start_monitor = getattr(client, 'start_stock_quote_monitor', None)
                if callable(start_monitor):
                    stock_monitor_requests[ticker] = start_monitor(ticker)
                if hasattr(client, "get_stock_price_snapshot"):
                    snapshot = client.get_stock_price_snapshot(ticker)
                    if isinstance(snapshot, dict):
                        underlying_price_context[ticker] = snapshot
                        price = snapshot.get("price")
                        source = snapshot.get("source")
                        freshness = snapshot.get("freshness") or "unknown"
                        current_price_freshness[ticker] = str(freshness)
                        observed_at = snapshot.get("quote_observed_at") or snapshot.get("observed_at")
                        if observed_at:
                            current_price_observed_at[ticker] = str(observed_at)
                    else:
                        price, source = None, None
                        current_price_freshness[ticker] = "unknown"
                else:
                    # A numeric legacy helper has no provenance/freshness
                    # contract, so it cannot supply an execution price here.
                    price, source = None, None
                    current_price_freshness[ticker] = "unknown"
                    underlying_price_context[ticker] = {
                        "ticker": ticker,
                        "status": "unavailable",
                        "reason": "stock_price_snapshot_method_unavailable",
                        "read_only": True,
                    }
                current_quote_sources = {
                    "ibkr_stock_last",
                    "ibkr_stock_market_price",
                    "ibkr_stock_bid_ask_mid",
                    "ibkr_stock_quote",
                }
                if (
                    price is not None
                    and float(price) > 0
                    and source in current_quote_sources
                    and isinstance(snapshot, dict)
                    and snapshot.get("quote_usable_for_execution") is True
                ):
                    current_prices[ticker] = float(price)
                    if source:
                        current_price_sources[ticker] = str(source)
                else:
                    unavailable_tickers.append(ticker)
            except Exception:
                # A missing underlying price is retained as a quality issue;
                # the preflight below prevents an unbounded option-chain
                # request when the strike centre is unknown.
                underlying_price_context[ticker] = {
                    "ticker": ticker,
                    "status": "unavailable",
                    "reason": "stock_snapshot_exception",
                    "read_only": True,
                }
                unavailable_tickers.append(ticker)

        # A strike chain without a current underlying price cannot be priced
        # or ranked reliably.  In particular, passing ``0`` to the IBKR
        # adapter disables its strike-centre filter and can request hundreds
        # of contracts whose quotes are unusable without an underlying.  Stop
        # before that expensive request and preserve the provider reason in
        # the artifact.  If only some tickers failed, retain the healthy ones
        # for a partial read-only scan.
        unavailable_tickers = list(dict.fromkeys(unavailable_tickers))
        if unavailable_tickers and not current_prices:
            requested_count = len(tickers) * len(expirations)
            fetch_errors = [
                {
                    "key": f"{ticker}:{expiry}",
                    "ticker": ticker,
                    "expiration": expiry,
                    "error": "underlying_quote_unavailable",
                    "reason": (underlying_price_context.get(ticker) or {}).get("reason")
                    or "no_execution_eligible_underlying_snapshot",
                }
                for ticker in unavailable_tickers
                for expiry in expirations
            ]
            return {
                **plan,
                "status": "blocked",
                "screening": {"tickers": tickers, "source": "cli", "read_only": True},
                "ibkr_context": {
                    **connected_context,
                    "market_data": client.get_market_data_type(),
                    "underlying_prices": current_prices,
                    "underlying_price_sources": current_price_sources,
                    "underlying_price_freshness": current_price_freshness,
                    "underlying_price_context": underlying_price_context,
                },
                "requested_count": requested_count,
                "snapshot_count": 0,
                "candidate_count": 0,
                "ranked": [],
                "fetch_errors": fetch_errors,
                "governance_warnings": [
                    "underlying_quote_unavailable_option_chain_not_requested",
                    "no_diagnostic_ranking_generated_without_underlying_price",
                ],
                "unavailable_tickers": unavailable_tickers,
            }

        if unavailable_tickers:
            # Avoid mixing rows from a failed ticker into a partial scan.  The
            # warning remains in the result so a caller can distinguish a
            # complete universe from a partial one.
            def screening_ticker(row: Any) -> str:
                if isinstance(row, dict):
                    return str(row.get("ticker") or row.get("symbol") or "").upper().strip()
                return str(row or "").upper().strip()

            screening = [
                row for row in screening
                if screening_ticker(row) not in unavailable_tickers
            ]
        # The runner already owns the single IBKR connection.  Do not start
        # optional Yahoo/Finnhub/FRED/Finviz clients for this read-only scan;
        # historical fallback remains available through the local yfinance
        # reader and is recorded if it is actually used.
        fetcher = DataFetcher(
            use_ibkr=True,
            ibkr_client=client,
            initialize_optional_clients=False,
        )
        try:
            service = ScannerService(ibkr_mode=target["mode"])
        except TypeError as exc:
            # Test doubles and legacy adapters may still expose a no-argument
            # constructor. Keep the production constructor mode-bound while
            # allowing those adapters to receive the immutable mode below.
            if "argument" not in str(exc).lower() and "keyword" not in str(exc).lower():
                raise
            service = ScannerService()
            try:
                service.ibkr_mode = target["mode"]
            except Exception:
                pass
        checkpoint_output = Path(args.output).with_suffix('.partial.json')
        checkpoint_context = {
            **plan,
            'expirations': list(expirations),
            'selected_expirations': list(expirations),
            'ibkr_context': {
                **connected_context,
                'stock_monitor_requests': stock_monitor_requests,
                'underlying_prices': current_prices,
                'underlying_price_sources': current_price_sources,
                'underlying_price_observed_at': current_price_observed_at,
            },
        }
        checkpoint_state: Dict[str, Any] = {}

        def save_checkpoint(payload: Dict[str, Any]) -> None:
            _write_snapshot_checkpoint(checkpoint_output, payload, checkpoint_context)
            checkpoint_state['path'] = str(checkpoint_output)
            checkpoint_state['last_completed_key'] = payload['last_completed_key']
            print(
                f"snapshot_checkpoint={checkpoint_output} "
                f"completed_keys={payload['requested_count']} "
                f"last_key={payload['last_completed_key']}", flush=True,
            )

        scan_kwargs = {
            "limit": args.limit,
            "current_prices": current_prices,
            "current_price_sources": current_price_sources,
            "current_price_freshness_by_ticker": current_price_freshness,
            "current_price_observed_at_by_ticker": current_price_observed_at,
            "include_all_strikes": True,
            "snapshot_checkpoint_callback": save_checkpoint,
        }
        result = service.run_cross_ticker_rank_scan(
            fetcher, screening_results=screening, expirations=expirations, **scan_kwargs,
        )
        if fallback_to_previous_expiry and not fallback_context.get("fallback_applied"):
            requested_key = f"{tickers[0]}:{requested_expiration_for_fallback}"
            requested_snapshot = (result.get("snapshots") or {}).get(requested_key)
            if not _snapshot_has_option_rows(requested_snapshot):
                earlier_expirations = [
                    expiry for expiry in listed_expirations_for_fallback
                    if expiry < requested_expiration_for_fallback
                ]
                if earlier_expirations:
                    selected_expiration = earlier_expirations[-1]
                    expirations = [selected_expiration]
                    fallback_context.update({
                        "selected": selected_expiration,
                        "fallback_applied": True,
                        "fallback_reason": "requested_expiration_chain_empty",
                        "requested_chain_attempt": {
                            "key": requested_key,
                            "fetch_count": (result.get("fetch_counts") or {}).get(requested_key),
                            "fetch_errors": list(result.get("fetch_errors") or []),
                        },
                    })
                    plan["expirations"] = list(expirations)
                    plan["expiry_selection"]["selected"] = list(expirations)
                    plan["expiry_selection"]["fallback_by_ticker"][tickers[0]] = dict(fallback_context)
                    checkpoint_context.update({
                        "expirations": list(expirations),
                        "selected_expirations": list(expirations),
                        "expiry_selection": plan["expiry_selection"],
                    })
                    result = service.run_cross_ticker_rank_scan(
                        fetcher, screening_results=screening, expirations=expirations, **scan_kwargs,
                    )
        if fallback_to_previous_expiry:
            ticker, selected_expiration = tickers[0], expirations[0]
            selected_key = f"{ticker}:{selected_expiration}"
            selected_snapshot = (result.get("snapshots") or {}).get(selected_key)
            if not _snapshot_has_option_rows(selected_snapshot):
                result["status"] = "blocked"
                result["snapshot_count"] = 0
                fetch_errors = result.setdefault("fetch_errors", [])
                if not any(error.get("key") == selected_key for error in fetch_errors):
                    fetch_errors.append({
                        "key": selected_key, "ticker": ticker, "expiration": selected_expiration,
                        "error": "ibkr_option_chain_unavailable",
                    })
        if checkpoint_state:
            result['snapshot_checkpoint'] = checkpoint_state
        # ScannerService returns the ranking payload and intentionally does not
        # own runner-level lifecycle metadata.  Persist an explicit status and
        # the exact expiry universe at the artifact top level so JSON consumers
        # do not have to infer them from Markdown or nested fields.
        result.setdefault("status", "completed")
        result["generated_at"] = plan["generated_at"]
        result.setdefault("evaluation_time", datetime.now(timezone.utc).isoformat(timespec="seconds"))
        result["tickers"] = tickers
        result["mode"] = plan["mode"]
        result["ibkr_session_stated_by_user"] = plan["ibkr_session_stated_by_user"]
        result["ibkr_enabled"] = plan["ibkr_enabled"]
        result["expirations"] = list(expirations)
        result["expiry_selection"] = plan["expiry_selection"]
        result["requested_expirations"] = list(explicit_expirations)
        result["selected_expirations"] = list(expirations)
        result["order_submission"] = "disabled"
        result["unavailable_tickers"] = unavailable_tickers
        if unavailable_tickers:
            result.setdefault("governance_warnings", []).extend([
                "partial_ticker_universe_underlying_quote_unavailable",
                *[f"underlying_quote_unavailable:{ticker}" for ticker in unavailable_tickers],
            ])
        market_context = client.get_market_data_type()
        fetch_ledger = getattr(fetcher, "get_runtime_fetch_ledger", None)
        if callable(fetch_ledger):
            result["fetch_ledger"] = fetch_ledger()
        result["ibkr_context"] = {
            **connected_context,
            "market_data": market_context,
            "underlying_prices": current_prices,
            "underlying_price_sources": current_price_sources,
            "underlying_price_freshness": current_price_freshness,
            "underlying_price_observed_at": current_price_observed_at,
            "underlying_price_context": underlying_price_context,
            "stock_monitor_requests": stock_monitor_requests,
        }
        if getattr(args, "with_rth_quality", False):
            from scripts.probe_rth_option_quality import collect_connected_quality

            try:
                result["rth_option_quality"] = collect_connected_quality(
                    client,
                    result,
                    tickers=tickers,
                )
            except Exception as exc:
                result["rth_option_quality"] = {
                    "status": "blocked",
                    "reason": f"embedded_quality_probe_error:{type(exc).__name__}:{exc}",
                    "read_only": True,
                    "order_submitted": False,
                }
                result.setdefault("governance_warnings", []).append(
                    "embedded_rth_quality_probe_failed; ranking remains diagnostic_only"
                )
        if getattr(args, "with_account_evidence", False):
            from scripts.probe_ibkr_fx_conversion import collect_connected_account_evidence

            try:
                result["account_evidence"] = collect_connected_account_evidence(client)
            except Exception as exc:
                result["account_evidence"] = {
                    "status": "blocked",
                    "reason": f"embedded_account_probe_error:{type(exc).__name__}:{exc}",
                    "read_only": True,
                    "order_submitted": False,
                }
                result.setdefault("governance_warnings", []).append(
                    "embedded_account_probe_failed; account risk evidence unavailable"
                )
        embedded_failures = [
            name for name in ("rth_option_quality", "account_evidence")
            if isinstance(result.get(name), dict)
            and result[name].get("status") in {"blocked", "diagnostic_outside_rth_or_non_live"}
        ]
        if embedded_failures:
            result["embedded_evidence_status"] = "blocked"
            result["embedded_evidence_failures"] = embedded_failures
        return result
    finally:
        client.disconnect()


def publish_user_report(
    result: Dict[str, Any],
    ranking_path: Path,
    *,
    report_root: str | Path | None = None,
) -> str | None:
    """Publish a single-ticker view of this result without fetching or pricing.

    Keep the legacy per-ticker TXT location while retaining the shared evidence
    artifact as the source. Multi-ticker scans keep their combined Markdown;
    dry-run plans must never appear as completed stock analyses.
    """
    if result.get("dry_run"):
        return None
    tickers = result.get("tickers") or (result.get("screening") or {}).get("tickers") or []
    tickers = list(dict.fromkeys(str(item).strip().upper() for item in tickers if str(item).strip()))
    if len(tickers) != 1:
        return None
    ranking_path = Path(ranking_path)
    if report_root is None:
        # A custom evidence location outside output/ stays self-contained.
        report_root = next(
            (parent for parent in ranking_path.parents if parent.name.lower() == "output"),
            ranking_path.parent,
        )
    stamp_match = re.search(r"(?<!\d)(\d{8}_\d{6})(?!\d)", ranking_path.stem)
    if stamp_match:
        stamp = stamp_match.group(1)
    else:
        # Use the observation's date rather than today's date on offline replay.
        generated_at = result.get("generated_at")
        if not generated_at:
            raise ValueError("A user report requires the source scan timestamp")
        stamp = datetime.fromisoformat(str(generated_at).replace("Z", "+00:00")).strftime("%Y%m%d_%H%M%S")
    manager = OutputPathManager(str(report_root))
    ticker = manager.sanitize_ticker(tickers[0])
    path = Path(manager.get_output_path(ticker, "txt", f"report_{ticker}_{stamp}.txt"))
    text = render_option_decision_report(_json_safe(result), ticker=tickers[0], source_path=ranking_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    write_text_atomic(path, text)
    return str(path)


def main() -> int:
    args = parse_args()
    result = run(args)
    if args.collection_batch_output:
        from calculation_layer.paper_rth_scheduler import save_collection_batch
        from calculation_layer.paper_snapshot_collector import collect_ranking_observations
        batch = collect_ranking_observations(result)
        if result.get("status") == "blocked":
            batch["status"] = "blocked"
            batch["errors"] = list(batch.get("errors") or []) + list(result.get("fetch_errors") or [])
            batch["governance_warnings"] = list(result.get("governance_warnings") or [])
        result["collection_batch"] = {
            "path": save_collection_batch(batch, args.collection_batch_output),
            "captured_count": len(batch.get("captured") or []),
            "schema_version": batch.get("schema_version"),
        }
    output = Path(args.output)
    result.setdefault("generated_at", datetime.now(timezone.utc).isoformat())
    result.setdefault("tickers", list(dict.fromkeys(str(item).strip().upper() for item in args.tickers)))
    result.setdefault(
        "dry_run", bool(args.dry_run or not getattr(args, "ibkr_mode", None))
    )
    session_metadata = build_ibkr_session_metadata(result)
    if not isinstance(result.get("metadata"), dict):
        result["metadata"] = {}
    result.setdefault("metadata", {})
    result["metadata"].setdefault("schema_version", "option_scan_report_v1")
    result["metadata"]["ibkr_session"] = session_metadata
    result["artifacts"] = {"ranking": str(output), "ranking_markdown": str(output.with_suffix('.md'))}
    write_text_atomic(output, json.dumps(_json_safe(result), indent=2, ensure_ascii=False, allow_nan=False, default=str) + "\n")
    markdown = output.with_suffix(".md")
    write_text_atomic(markdown, render_markdown(result))
    user_report = publish_user_report(result, output, report_root=args.user_report_dir)
    if user_report:
        result["user_report"] = user_report
        result["artifacts"]["user_report"] = user_report
        write_text_atomic(output, json.dumps(_json_safe(result), indent=2, ensure_ascii=False, allow_nan=False, default=str) + "\n")
        print(f"user_report={user_report}")
    print(f"json={output}")
    print(f"markdown={markdown}")
    print(f"ranked={len(result.get('ranked') or [])} execution_blocked={result.get('execution_blocked', True)}")
    return 2 if (
        result.get("status") == "blocked"
        or result.get("embedded_evidence_status") == "blocked"
    ) else 0


if __name__ == "__main__":
    raise SystemExit(main())
