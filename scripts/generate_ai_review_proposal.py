"""Offline review and human-approved scoring-weight proposal generator (S4-4).

Reads archived module63 feature records, computes 4-way P/L error attribution
and Brier/Murphy calibration diagnostics, and emits:
  1. A Traditional Chinese review report (Markdown)
  2. A candidate versioned weights JSON marked `proposed_pending_human_approval`

Safety invariants:
- Never overwrites an active baseline weights file (`scoring_weights_v1.json`).
- Never connects to IBKR or submits orders.
- Never silently activates proposed weights; human approval + OOS Brier check required.
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from calculation_layer.module66_probability_calibration import ProbabilityCalibrator
from calculation_layer.pnl_error_attribution import (
    attribute_trade_outcome,
    summarize_error_attribution,
)
from output_layer.output_manager import write_text_atomic
from utils.scoring_weights import load_scoring_weights


def _load_records(records_path: Path) -> List[Dict[str, Any]]:
    if records_path.is_file():
        if records_path.suffix.lower() == ".jsonl":
            return [
                json.loads(line)
                for line in records_path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
        payload = json.loads(records_path.read_text(encoding="utf-8"))
        return payload if isinstance(payload, list) else [payload]
    if records_path.is_dir():
        rows: List[Dict[str, Any]] = []
        for path in sorted(records_path.rglob("*.json")):
            obj = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(obj, dict):
                rows.append(obj)
        return rows
    raise FileNotFoundError(f"Records path not found: {records_path}")


def build_review_bundle(
    records: List[Dict[str, Any]],
    *,
    base_weights_path: Path | None = None,
    proposed_version: str = "v2_candidate",
    min_samples_for_adjustment: int = 30,
) -> Dict[str, Any]:
    """Build deterministic attribution + calibration review and candidate weights."""
    base_weights = load_scoring_weights(base_weights_path)
    calibrator = ProbabilityCalibrator()
    calibration = calibrator.fit(records)

    attributions: List[Dict[str, Any]] = []
    for rec in records:
        outcome = rec.get("outcome") or {}
        if outcome.get("status") != "labeled":
            continue
        tags = rec.get("tags") or {}
        features = rec.get("features") or {}
        strategy = tags.get("strategy") or rec.get("selected_strategy") or ""
        _holding_cal_days = outcome.get("horizon_calendar_days")
        if _holding_cal_days is None and outcome.get("horizon_trading_days") is not None:
            try:
                _holding_cal_days = round(float(outcome.get("horizon_trading_days")) * (365.0 / 252.0), 4)
            except (TypeError, ValueError):
                _holding_cal_days = None
        attributions.append(
            attribute_trade_outcome(
                strategy=strategy,
                entry_underlying=outcome.get("entry_underlying_price"),
                exit_underlying=outcome.get("exit_underlying_price"),
                entry_option_premium=outcome.get("entry_option_price"),
                exit_option_premium=outcome.get("exit_option_price"),
                delta_entry=outcome.get("delta_entry") or features.get("delta_entry"),
                gamma_entry=outcome.get("gamma_entry") or features.get("gamma_entry"),
                vega_entry=outcome.get("vega_entry") or features.get("vega_entry"),
                theta_daily_entry=outcome.get("theta_daily_entry") or features.get("theta_daily_entry"),
                holding_days=_holding_cal_days,
                entry_iv_decimal=outcome.get("entry_iv_decimal"),
                exit_iv_decimal=outcome.get("exit_iv_decimal"),
                slippage_per_contract=outcome.get("slippage_per_contract"),
                commission_per_contract=outcome.get("commission_per_contract"),
                tags=tags,
            )
        )
    summary = summarize_error_attribution(attributions)
    proposal = copy.deepcopy(base_weights)
    proposal["weights_version"] = proposed_version
    proposal["parent_version"] = base_weights["weights_version"]
    proposal["status"] = "proposed_pending_human_approval"
    proposal["approved_by"] = None
    proposal["requires_oos_brier_improvement"] = True
    proposal["generated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")

    suggestions: List[str] = []
    n_attr = summary["attributed_count"]
    shares = summary["cause_shares"]
    if n_attr < min_samples_for_adjustment:
        suggestions.append(
            f"已標記可歸因樣本僅 {n_attr} 筆（低於門檻 {min_samples_for_adjustment}），"
            "維持基準權重不變，僅記錄統計觀察。"
        )
    else:
        thr = proposal["environment_thresholds"]
        if (shares.get("volatility_crush_or_overpay") or 0.0) >= 0.30:
            thr["event_proximity_days"] = min(28, int(thr["event_proximity_days"]) + 3)
            suggestions.append("IV 壓縮／買貴佔比 >= 30%，建議將 event_proximity_days 上調 3 天（待樣本外驗證）。")
        if (shares.get("liquidity_slippage_drag") or 0.0) >= 0.20:
            suggestions.append("流動性／滑價拖累佔比 >= 20%，建議人工審視更嚴格的價差上限閘門。")
        if (shares.get("direction_miss") or 0.0) >= 0.40:
            suggestions.append("方向錯誤佔比 >= 40%，建議人工複核技術趨勢／動能門檻。")
        if (shares.get("magnitude_or_timing_miss") or 0.0) >= 0.30:
            suggestions.append("幅度不足／時間衰減佔比 >= 30%，建議檢討短 DTE 選擇與權利金止損條件。")
    proposal["proposal_notes"] = suggestions

    diag = calibration.get("diagnostics") or {}
    murphy = diag.get("murphy_decomposition") or {}
    lines = [
        f"# AI 檢討與權重提案報告（{proposed_version}）",
        "",
        f"- 產生時間：`{proposal['generated_at']}`",
        f"- 基準權重：`{base_weights['weights_version']}`",
        "- 狀態：**待人工核准（絕不自動覆蓋線上權重）**",
        f"- 校準判定：`{diag.get('calibration_verdict', 'not_calibrated')}`",
        f"- 總紀錄 / 已歸因：{len(records)} / {n_attr}",
        f"- Brier Score：`{diag.get('brier_score')}`"
        + (
            f"（REL={murphy.get('reliability')}, RES={murphy.get('resolution')}, UNC={murphy.get('uncertainty')}, BSS={murphy.get('brier_skill_score')}）"
            if murphy else ""
        ),
        "",
        "## 四因損益歸因統計",
    ]
    for cause, count in summary["cause_counts"].items():
        share = summary["cause_shares"].get(cause)
        pct = f"{share * 100:.1f}%" if share is not None else "N/A"
        lines.append(f"- `{cause}`：{count} 筆（{pct}）")
    lines.extend(["", "## 建議與提案說明"])
    for item in suggestions:
        lines.append(f"- {item}")
    report_md = "\n".join(lines) + "\n"

    return {
        "calibration": calibration,
        "attribution_summary": summary,
        "proposal": proposal,
        "report_markdown": report_md,
    }


def _assert_safe_output_path(output_path: Path) -> None:
    if output_path.name == "scoring_weights_v1.json":
        raise ValueError("Refusing to overwrite protected baseline config/scoring_weights_v1.json")
    if output_path.is_file():
        try:
            existing = json.loads(output_path.read_text(encoding="utf-8"))
        except Exception:
            existing = {}
        if isinstance(existing, dict) and existing.get("status") == "active_baseline":
            raise ValueError(f"Refusing to overwrite active_baseline weights file: {output_path}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--records", type=Path, required=True, help="JSON/JSONL file or directory of module63 records.")
    parser.add_argument("--base-weights", type=Path, default=None)
    parser.add_argument("--proposed-version", default="v2_candidate")
    parser.add_argument("--output-weights", type=Path, required=True)
    parser.add_argument("--output-report", type=Path, required=True)
    parser.add_argument("--min-samples", type=int, default=30)
    args = parser.parse_args()

    try:
        _assert_safe_output_path(args.output_weights)
        records = _load_records(args.records)
        bundle = build_review_bundle(
            records,
            base_weights_path=args.base_weights,
            proposed_version=args.proposed_version,
            min_samples_for_adjustment=args.min_samples,
        )
        write_text_atomic(args.output_weights, json.dumps(bundle["proposal"], ensure_ascii=False, indent=2) + "\n")
        write_text_atomic(args.output_report, bundle["report_markdown"])
        print(json.dumps({
            "status": "ok",
            "attributed_count": bundle["attribution_summary"]["attributed_count"],
            "calibration_verdict": (bundle["calibration"].get("diagnostics") or {}).get("calibration_verdict"),
            "output_weights": str(args.output_weights),
            "output_report": str(args.output_report),
        }, ensure_ascii=False))
        return 0
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
