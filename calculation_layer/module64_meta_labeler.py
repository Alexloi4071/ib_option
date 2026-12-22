"""Module 64: empirical outcome labeling for recommendation feature records."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Optional


def parse_optional_bool(value: Any) -> Optional[bool]:
    """Parse common manual label encodings without treating ``"false"`` as true."""
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "y", "good", "correct", "suitable", "positive"}:
        return True
    if text in {"0", "false", "no", "n", "bad", "wrong", "unsuitable", "negative"}:
        return False
    return None


class MetaLabeler:
    """Attach realized outcome labels to Module 63 feature records."""

    @staticmethod
    def label_record(
        feature_record: Dict[str, Any],
        *,
        exit_price: Optional[float] = None,
        entry_price: Optional[float] = None,
        entry_underlying_price: Optional[float] = None,
        exit_underlying_price: Optional[float] = None,
        entry_option_price: Optional[float] = None,
        exit_option_price: Optional[float] = None,
        max_price: Optional[float] = None,
        min_price: Optional[float] = None,
        realized_pnl: Optional[float] = None,
        label_method: str = "manual",
        label_confidence: str = "medium",
        horizon_trading_days: Optional[int] = None,
        outcome_end_timestamp: Optional[str] = None,
        entry_price_basis: Optional[str] = None,
        exit_price_basis: Optional[str] = None,
        slippage_per_contract: Optional[float] = None,
        commission_per_contract: Optional[float] = None,
        stop_hit: Optional[bool] = None,
        target_hit: Optional[bool] = None,
        expiry_quality: str = "unknown",
        strategy_suitable: Optional[bool] = None,
        trade_outcome_quality: Optional[str] = None,
        event_window_outcome: Optional[Dict[str, Any]] = None,
        label_timestamp: Optional[str] = None,
        notes: Optional[list[str]] = None,
    ) -> Dict[str, Any]:
        if not isinstance(feature_record, dict):
            raise ValueError("feature_record must be a dictionary")

        record = dict(feature_record)
        selected_strategy = str(record.get("selected_strategy") or "")
        underlying_price = MetaLabeler._safe_float(record.get("underlying_price"))
        entry = MetaLabeler._safe_float(entry_price)
        if entry is None:
            entry = underlying_price
        exit_px = MetaLabeler._safe_float(exit_price)
        entry_underlying = MetaLabeler._safe_float(entry_underlying_price)
        exit_underlying = MetaLabeler._safe_float(exit_underlying_price)
        entry_option = MetaLabeler._safe_float(entry_option_price)
        exit_option = MetaLabeler._safe_float(exit_option_price)
        if entry_underlying is None:
            entry_underlying = entry
        if exit_underlying is None:
            exit_underlying = exit_px
        max_px = MetaLabeler._safe_float(max_price)
        min_px = MetaLabeler._safe_float(min_price)
        notes_list = list(notes or [])
        strategy_suitable = parse_optional_bool(strategy_suitable)
        label_method_text = str(label_method or "").strip().lower()
        underlying_proxy_label = label_method_text in {"auto_underlying", "auto_underlying_no_trade"}

        direction = MetaLabeler._strategy_direction(selected_strategy)
        pnl_basis = None
        if realized_pnl is None and entry_option is not None and exit_option is not None:
            is_short = str(selected_strategy).strip().lower().startswith("short")
            realized_pnl = (entry_option - exit_option) if is_short else (exit_option - entry_option)
            pnl_basis = "option_price_short" if is_short else "option_price_long"
        elif realized_pnl is not None:
            pnl_basis = "explicit"
        elif (
            not underlying_proxy_label
            and realized_pnl is None
            and entry is not None
            and exit_px is not None
        ):
            if direction == "bearish":
                realized_pnl = entry - exit_px
            elif direction == "bullish":
                realized_pnl = exit_px - entry
            else:
                realized_pnl = -abs(exit_px - entry)
            pnl_basis = "underlying_proxy"

        realized_pnl_float = MetaLabeler._safe_float(realized_pnl)
        direction_correct = None
        direction_entry = entry_underlying if entry_underlying is not None else entry
        direction_exit = exit_underlying if exit_underlying is not None else exit_px
        if direction_entry is not None and direction_exit is not None and direction in {"bullish", "bearish"}:
            direction_correct = direction_exit > direction_entry if direction == "bullish" else direction_exit < direction_entry

        max_adverse = None
        max_favorable = None
        if direction_entry is not None:
            if direction == "bearish":
                if max_px is not None:
                    max_adverse = max_px - direction_entry
                if min_px is not None:
                    max_favorable = direction_entry - min_px
            else:
                if min_px is not None:
                    max_adverse = direction_entry - min_px
                if max_px is not None:
                    max_favorable = max_px - direction_entry

        if strategy_suitable is None and not underlying_proxy_label:
            strategy_suitable = (
                realized_pnl_float > 0 if realized_pnl_float is not None else None
            )
        elif strategy_suitable is None and underlying_proxy_label:
            strategy_suitable = None
            if "Underlying-only label is not used as an option-strategy suitability target." not in notes_list:
                notes_list.append(
                    "Underlying-only label is not used as an option-strategy suitability target."
                )

        pnl_percent_denom = (
            entry_option
            if (entry_option is not None and entry_option > 0 and pnl_basis in {"option_price_short", "option_price_long", "explicit"})
            else entry
        )
        outcome = {
            "status": "labeled",
            "label_timestamp": label_timestamp or datetime.now(timezone.utc).isoformat(),
            "label_method": label_method,
            "label_confidence": label_confidence,
            "horizon_trading_days": int(horizon_trading_days) if horizon_trading_days is not None else None,
            "outcome_end_timestamp": outcome_end_timestamp,
            "horizon_complete": bool(
                outcome_end_timestamp and horizon_trading_days is not None
            ),
            "entry_price": entry,
            "exit_price": exit_px,
            "entry_underlying_price": entry_underlying,
            "exit_underlying_price": exit_underlying,
            "entry_option_price": entry_option,
            "exit_option_price": exit_option,
            "entry_price_basis": entry_price_basis,
            "exit_price_basis": exit_price_basis,
            "slippage_per_contract": MetaLabeler._safe_float(slippage_per_contract),
            "commission_per_contract": MetaLabeler._safe_float(commission_per_contract),
            "realized_pnl_basis": pnl_basis,
            "realized_pnl": round(realized_pnl_float, 6) if realized_pnl_float is not None else None,
            "realized_pnl_percent": (
                round((realized_pnl_float / pnl_percent_denom) * 100.0, 6)
                if realized_pnl_float is not None and pnl_percent_denom not in (None, 0)
                else None
            ),
            "realized_pnl_percent_basis": (
                "option_entry_price"
                if pnl_percent_denom is entry_option and entry_option not in (None, 0)
                else "underlying_entry_price"
            ),
            "max_adverse_excursion": round(max_adverse, 6) if max_adverse is not None else None,
            "max_favorable_excursion": round(max_favorable, 6) if max_favorable is not None else None,
            "direction_correct": direction_correct,
            "strategy_suitable": strategy_suitable,
            "expiry_quality": expiry_quality,
            "stop_hit": stop_hit,
            "target_hit": target_hit,
            "trade_outcome_quality": trade_outcome_quality,
            "event_window_outcome": dict(event_window_outcome or {}),
            "notes": notes_list,
        }
        if outcome["horizon_complete"] is False:
            outcome["trade_outcome_quality"] = trade_outcome_quality or "incomplete_horizon"
        record["outcome"] = outcome
        return record

    @staticmethod
    def _strategy_direction(strategy: str) -> str:
        text = strategy.lower()
        if any(token in text for token in ("long call", "short put", "bull", "covered call")):
            return "bullish"
        if any(token in text for token in ("long put", "short call", "bear", "short stock")):
            return "bearish"
        return "neutral"

    @staticmethod
    def _safe_float(value: Any) -> Optional[float]:
        if value in (None, ""):
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None
