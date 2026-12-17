"""Label recommendation outcome fields in saved option snapshots.

This first version is intentionally conservative:
- dry-run is the default
- snapshots are modified only with --apply
- manual CSV rows are matched by snapshot path, ticker/timestamp, or ticker
  plus selected strategy
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import pandas as pd
import yfinance as yf

from calculation_layer.module68_underlying_outcome_labeler import UnderlyingOutcomeLabeler
from calculation_layer.module69_option_quote_replay_labeler import OptionQuoteReplayLabeler
from calculation_layer.module64_meta_labeler import MetaLabeler, parse_optional_bool as _parse_optional_bool
from output_layer.output_manager import write_text_atomic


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


def non_negative_float(value: str) -> float:
    try:
        number = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a number") from exc
    if not math.isfinite(number) or number < 0:
        raise argparse.ArgumentTypeError("must be finite and zero or greater")
    return number


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Apply manual outcome labels to saved option recommendation snapshots."
    )
    parser.add_argument("--output-dir", default="output", help="Root output folder containing snapshot indexes.")
    parser.add_argument("--ticker", default=None, help="Optional ticker filter.")
    parser.add_argument("--manual-csv", default=None, help="CSV containing outcome labels to apply.")
    parser.add_argument("--auto-underlying", action="store_true", help="Auto-label using underlying daily prices.")
    parser.add_argument(
        "--auto-option-quote-replay",
        action="store_true",
        help="Auto-label by replaying saved entry and later exit option quotes.",
    )
    parser.add_argument("--horizon-days", type=positive_int, default=None, help="Default label horizon in trading days.")
    parser.add_argument("--exit-after-days", type=non_negative_int, default=None, help="Minimum calendar days after entry for quote replay exit snapshot.")
    parser.add_argument("--commission-per-contract", type=non_negative_float, default=0.0, help="Commission cost deducted per contract.")
    parser.add_argument("--slippage-per-contract", type=non_negative_float, default=0.0, help="Slippage cost deducted per contract.")
    parser.add_argument("--apply", action="store_true", help="Write labels back to snapshot JSON files.")
    parser.add_argument("--limit", type=non_negative_int, default=None, help="Maximum matching snapshots to process.")
    args = parser.parse_args()
    if not args.manual_csv and not args.auto_underlying and not args.auto_option_quote_replay:
        parser.error("--manual-csv, --auto-underlying, or --auto-option-quote-replay is required")
    return args


def main() -> int:
    args = parse_args()
    labels = load_manual_labels(args.manual_csv) if args.manual_csv else []
    auto_labeler = (
        UnderlyingOutcomeLabeler(price_provider=yfinance_underlying_price_provider)
        if args.auto_underlying
        else None
    )
    quote_replay_labeler = OptionQuoteReplayLabeler() if args.auto_option_quote_replay else None
    snapshots = list(iter_snapshot_paths(args.output_dir, ticker=args.ticker))
    snapshot_cache = {path: load_json(path) for path in snapshots}

    matched = 0
    changed = 0
    for snapshot_path in snapshots:
        if args.limit is not None and matched >= args.limit:
            break

        snapshot = snapshot_cache.get(snapshot_path)
        if not isinstance(snapshot, dict):
            continue
        feature_record = snapshot.get("feature_record")
        if not isinstance(feature_record, dict):
            continue

        label = find_label_for_record(labels, snapshot_path, snapshot, feature_record) if labels else None
        if not label and auto_labeler is None and quote_replay_labeler is None:
            continue
        matched += 1

        before = deepcopy(feature_record.get("outcome") or {})
        if label:
            labeled_record = build_labeled_record(
                feature_record,
                label,
                default_horizon_days=args.horizon_days,
            )
        elif auto_labeler is not None:
            labeled_record, auto_status = auto_labeler.label_record(
                feature_record,
                horizon_trading_days=args.horizon_days or 3,
            )
            if auto_status.get("status") != "labeled":
                print(f"SKIP {snapshot_path} reason={auto_status.get('reason')}")
                continue
        elif quote_replay_labeler is not None:
            exit_path, exit_snapshot = find_exit_snapshot_for_quote_replay(
                snapshot_path,
                snapshot,
                snapshots,
                snapshot_cache,
                min_calendar_days=args.exit_after_days,
            )
            if exit_snapshot is None:
                print(f"SKIP {snapshot_path} reason=no later same-expiry snapshot")
                continue
            labeled_record, replay_status = quote_replay_labeler.label_snapshot_pair(
                snapshot,
                exit_snapshot,
                horizon_trading_days=args.horizon_days,
                commission_per_contract=args.commission_per_contract,
                slippage_per_contract=args.slippage_per_contract,
            )
            if replay_status.get("status") != "labeled":
                print(f"SKIP {snapshot_path} reason={replay_status.get('reason')}")
                continue
            print(f"REPLAY_EXIT {snapshot_path} exit={exit_path}")
        else:
            continue
        snapshot["feature_record"] = labeled_record
        snapshot["outcome_placeholder"] = deepcopy(labeled_record.get("outcome") or {})
        after = labeled_record.get("outcome") or {}

        if before != after:
            changed += 1
            if args.apply:
                _atomic_write_json_with_backup(snapshot_path, snapshot)

        print(
            f"{'APPLY' if args.apply else 'DRY'} {snapshot_path} "
            f"strategy={feature_record.get('selected_strategy')} "
            f"status={after.get('status')} pnl={after.get('realized_pnl')}"
        )

    print(f"matched={matched} changed={changed} applied={bool(args.apply)}")
    if not args.apply:
        print("dry_run=true; rerun with --apply to write labels")
    return 0


def load_manual_labels(path_text: str | Path) -> List[Dict[str, Any]]:
    path = Path(path_text)
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        return [normalize_label_row(row) for row in reader if any((value or "").strip() for value in row.values())]


def normalize_label_row(row: Dict[str, Any]) -> Dict[str, Any]:
    normalized = {str(key or "").strip(): value for key, value in (row or {}).items()}
    aliases = {
        "snapshot": "snapshot_path",
        "file_path": "snapshot_path",
        "timestamp": "analysis_timestamp",
        "strategy": "selected_strategy",
        "entry": "entry_price",
        "exit": "exit_price",
        "pnl": "realized_pnl",
        "suitable": "strategy_suitable",
        "direction": "direction_correct",
    }
    for source, target in aliases.items():
        if source in normalized and target not in normalized:
            normalized[target] = normalized[source]
    return normalized


def iter_snapshot_paths(output_dir: str | Path, ticker: Optional[str] = None) -> Iterable[Path]:
    base = Path(output_dir)
    ticker_filter = str(ticker or "").strip().upper()
    if not base.exists():
        return

    for index_path in sorted(base.rglob("option_snapshot_index.json")):
        try:
            payload = json.loads(index_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(payload, list):
            continue
        for item in payload:
            if not isinstance(item, dict):
                continue
            snapshot_path = item.get("file_path")
            if not snapshot_path:
                continue
            path = Path(str(snapshot_path))
            if not path.exists():
                continue
            if ticker_filter:
                inferred_ticker = infer_ticker_from_snapshot_path(path)
                if inferred_ticker and inferred_ticker.upper() != ticker_filter:
                    continue
            yield path


def find_label_for_record(
    labels: List[Dict[str, Any]],
    snapshot_path: Path,
    snapshot: Dict[str, Any],
    record: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    record_ticker = str(record.get("ticker") or "").upper()
    record_timestamp = str(record.get("analysis_timestamp") or "")
    record_strategy = str(record.get("selected_strategy") or "").lower()
    snapshot_text = str(snapshot_path)

    for label in labels:
        label_path = str(label.get("snapshot_path") or "")
        if label_path and Path(label_path) == snapshot_path:
            return label
        if label_path and label_path in snapshot_text:
            return label

        label_ticker = str(label.get("ticker") or "").upper()
        label_timestamp = str(label.get("analysis_timestamp") or "")
        label_strategy = str(label.get("selected_strategy") or "").lower()
        # A blank CSV row has no identity and must never match every snapshot.
        if not (label_path or label_ticker or label_timestamp or label_strategy):
            continue
        ticker_matches = not label_ticker or label_ticker == record_ticker
        timestamp_matches = not label_timestamp or label_timestamp == record_timestamp
        strategy_matches = not label_strategy or label_strategy == record_strategy
        if ticker_matches and timestamp_matches and strategy_matches:
            return label
    return None


def _atomic_write_json_with_backup(path: Path, payload: Dict[str, Any]) -> None:
    """Write a labelled snapshot atomically and retain the previous bytes."""
    data = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    write_text_atomic(path, data, backup_existing=True)


def find_exit_snapshot_for_quote_replay(
    entry_path: Path,
    entry_snapshot: Dict[str, Any],
    ordered_paths: List[Path],
    snapshot_cache: Dict[Path, Optional[Dict[str, Any]]],
    *,
    min_calendar_days: Optional[int],
) -> tuple[Optional[Path], Optional[Dict[str, Any]]]:
    entry_record = entry_snapshot.get("feature_record") or {}
    entry_ticker = str(entry_record.get("ticker") or "").upper()
    entry_expiry = str(
        entry_record.get("selected_expiry")
        or (entry_snapshot.get("market_context") or {}).get("expiration_date")
        or ""
    )
    entry_time = pd.Timestamp(entry_record.get("analysis_timestamp") or (entry_snapshot.get("metadata") or {}).get("generated_at"))
    min_delta = pd.Timedelta(days=max(0, int(min_calendar_days or 0)))

    candidates = []
    for path in ordered_paths:
        if path == entry_path:
            continue
        snapshot = snapshot_cache.get(path)
        if not isinstance(snapshot, dict):
            continue
        record = snapshot.get("feature_record") or {}
        ticker = str(record.get("ticker") or "").upper()
        expiry = str(record.get("selected_expiry") or (snapshot.get("market_context") or {}).get("expiration_date") or "")
        if ticker != entry_ticker or expiry != entry_expiry:
            continue
        try:
            timestamp = pd.Timestamp(record.get("analysis_timestamp") or (snapshot.get("metadata") or {}).get("generated_at"))
        except Exception:
            continue
        if timestamp <= entry_time or timestamp - entry_time < min_delta:
            continue
        candidates.append((timestamp, path, snapshot))

    if not candidates:
        return None, None
    candidates.sort(key=lambda item: item[0])
    _, path, snapshot = candidates[0]
    return path, snapshot


def build_labeled_record(
    feature_record: Dict[str, Any],
    label: Dict[str, Any],
    *,
    default_horizon_days: Optional[int],
) -> Dict[str, Any]:
    explicit_strategy_suitable = parse_optional_bool(label.get("strategy_suitable"))
    explicit_direction_correct = parse_optional_bool(label.get("direction_correct"))
    labeled = MetaLabeler.label_record(
        feature_record,
        entry_price=parse_optional_float(label.get("entry_price")),
        exit_price=parse_optional_float(label.get("exit_price")),
        entry_underlying_price=parse_optional_float(label.get("entry_underlying_price")),
        exit_underlying_price=parse_optional_float(label.get("exit_underlying_price")),
        entry_option_price=parse_optional_float(label.get("entry_option_price")),
        exit_option_price=parse_optional_float(label.get("exit_option_price")),
        max_price=parse_optional_float(label.get("max_price")),
        min_price=parse_optional_float(label.get("min_price")),
        realized_pnl=parse_optional_float(label.get("realized_pnl")),
        label_method=str(label.get("label_method") or "manual"),
        label_confidence=str(label.get("label_confidence") or "medium"),
        horizon_trading_days=parse_optional_int(label.get("horizon_trading_days")) or default_horizon_days,
        outcome_end_timestamp=empty_to_none(
            label.get("outcome_end_timestamp") or label.get("exit_timestamp")
        ),
        entry_price_basis=empty_to_none(label.get("entry_price_basis")),
        exit_price_basis=empty_to_none(label.get("exit_price_basis")),
        slippage_per_contract=parse_optional_float(label.get("slippage_per_contract")),
        commission_per_contract=parse_optional_float(label.get("commission_per_contract")),
        stop_hit=parse_optional_bool(label.get("stop_hit")),
        target_hit=parse_optional_bool(label.get("target_hit")),
        expiry_quality=str(label.get("expiry_quality") or "unknown"),
        strategy_suitable=explicit_strategy_suitable,
        trade_outcome_quality=empty_to_none(label.get("trade_outcome_quality")),
        label_timestamp=str(label.get("label_timestamp") or datetime.now().isoformat()),
        notes=split_notes(label.get("notes")),
    )
    if explicit_direction_correct is not None:
        labeled["outcome"]["direction_correct"] = explicit_direction_correct
    return labeled


def load_json(path: Path) -> Optional[Dict[str, Any]]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    return payload if isinstance(payload, dict) else None


def infer_ticker_from_snapshot_path(path: Path) -> Optional[str]:
    parts = path.parts
    for index, part in enumerate(parts):
        if part.lower() == "output" and index + 1 < len(parts):
            return parts[index + 1]
    return None


def parse_optional_float(value: Any) -> Optional[float]:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def parse_optional_int(value: Any) -> Optional[int]:
    number = parse_optional_float(value)
    return int(number) if number is not None else None


def parse_optional_bool(value: Any) -> Optional[bool]:
    return _parse_optional_bool(value)


def empty_to_none(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    return text or None


def split_notes(value: Any) -> List[str]:
    text = str(value or "").strip()
    if not text:
        return []
    return [item.strip() for item in text.replace("|", ";").split(";") if item.strip()]


def yfinance_underlying_price_provider(
    ticker: str,
    analysis_timestamp: str,
    horizon_trading_days: int,
) -> Optional[Dict[str, Any]]:
    analysis_date = pd.Timestamp(analysis_timestamp).normalize()
    start = analysis_date - pd.Timedelta(days=3)
    end = analysis_date + pd.Timedelta(days=max(10, int(horizon_trading_days) * 3 + 7))
    try:
        history = yf.Ticker(ticker).history(start=start.date().isoformat(), end=end.date().isoformat(), interval="1d")
    except Exception:
        return None
    if history is None or history.empty or "Close" not in history:
        return None

    frame = history.copy()
    frame.index = pd.to_datetime(frame.index).tz_localize(None).normalize()
    frame = frame.sort_index()
    eligible = frame[frame.index >= analysis_date]
    if eligible.empty:
        return None
    entry_row = eligible.iloc[0]
    exit_index = min(len(eligible) - 1, max(0, int(horizon_trading_days)))
    exit_window = eligible.iloc[: exit_index + 1]
    exit_row = eligible.iloc[exit_index]
    return {
        "entry_price": float(entry_row["Close"]),
        "exit_price": float(exit_row["Close"]),
        "max_price": float(exit_window["High"].max()) if "High" in exit_window else float(exit_window["Close"].max()),
        "min_price": float(exit_window["Low"].min()) if "Low" in exit_window else float(exit_window["Close"].min()),
        "entry_price_basis": "underlying_close",
        "exit_price_basis": "underlying_close",
        "outcome_end_timestamp": pd.Timestamp(exit_row.name).isoformat(),
    }


if __name__ == "__main__":
    raise SystemExit(main())
