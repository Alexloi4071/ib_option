"""Module 69: option-quote replay labels for saved recommendation snapshots."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from calculation_layer.module64_meta_labeler import MetaLabeler
from utils.option_contract_terms import resolve_contract_multiplier


class OptionQuoteReplayLabeler:
    """Label a recommendation by replaying saved entry and exit option quotes."""

    SINGLE_LEG_MAP = {
        "long call": ("call", "buy"),
        "long put": ("put", "buy"),
        "short call": ("call", "sell"),
        "short put": ("put", "sell"),
    }
    VERTICAL_MAP = {
        "bull put spread": "put",
        "bear call spread": "call",
    }

    def label_snapshot_pair(
        self,
        entry_snapshot: Dict[str, Any],
        exit_snapshot: Dict[str, Any],
        *,
        horizon_trading_days: Optional[int] = None,
        commission_per_contract: Optional[float] = None,
        slippage_per_contract: Optional[float] = None,
        label_timestamp: Optional[str] = None,
    ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        feature_record = entry_snapshot.get("feature_record")
        if not isinstance(feature_record, dict):
            raise ValueError("entry snapshot must contain a feature_record")

        strategy = str(feature_record.get("selected_strategy") or "").strip()
        if self._is_no_trade_strategy(strategy):
            return feature_record, {"status": "skipped", "reason": "no-trade recommendation has no option legs"}

        if not self._same_expiration(entry_snapshot, exit_snapshot, feature_record):
            return feature_record, {"status": "unavailable", "reason": "entry/exit expirations do not match"}

        strategy_key = strategy.lower()
        if strategy_key in self.SINGLE_LEG_MAP:
            result = self._single_leg_result(entry_snapshot, exit_snapshot, feature_record, strategy_key)
        elif strategy_key in self.VERTICAL_MAP:
            result = self._vertical_result(entry_snapshot, exit_snapshot, feature_record, strategy_key)
        else:
            return feature_record, {"status": "unsupported", "reason": f"unsupported strategy: {strategy}"}

        if result.get("status") != "available":
            return feature_record, result

        multiplier = float(result["contract_multiplier"])
        gross_pnl_per_share = float(result["gross_pnl_per_share"])
        if commission_per_contract is not None or slippage_per_contract is not None:
            costs_per_share = (float(commission_per_contract or 0.0) + float(slippage_per_contract or 0.0)) / multiplier
            realized_pnl = round(gross_pnl_per_share - costs_per_share, 6)
        else:
            # Explicit round-trip costs omitted; keep gross PnL instead of silently calling it net of costs
            realized_pnl = round(gross_pnl_per_share, 6)
        entry_underlying = self._safe_float(
            (entry_snapshot.get("market_context") or {}).get("current_price")
            or feature_record.get("underlying_price")
        )
        exit_underlying = self._safe_float((exit_snapshot.get("market_context") or {}).get("current_price"))

        labeled = MetaLabeler.label_record(
            feature_record,
            entry_price=entry_underlying,
            exit_price=exit_underlying,
            entry_underlying_price=entry_underlying,
            exit_underlying_price=exit_underlying,
            entry_option_price=result.get("entry_option_price"),
            exit_option_price=result.get("exit_option_price"),
            realized_pnl=realized_pnl,
            label_method="option_quote_replay",
            label_confidence=self._label_confidence(entry_snapshot, exit_snapshot),
            horizon_trading_days=horizon_trading_days,
            outcome_end_timestamp=self._snapshot_observed_at(exit_snapshot),
            entry_price_basis=result.get("entry_price_basis"),
            exit_price_basis=result.get("exit_price_basis"),
            slippage_per_contract=slippage_per_contract,
            commission_per_contract=commission_per_contract,
            expiry_quality="unknown",
            strategy_suitable=realized_pnl > 0,
            trade_outcome_quality="profitable" if realized_pnl > 0 else "unprofitable",
            label_timestamp=label_timestamp or datetime.now().isoformat(),
            notes=[
                "Option quote replay uses saved bid/ask snapshots; it does not prove an actual fill.",
                *result.get("notes", []),
                *self._quality_notes(entry_snapshot, exit_snapshot),
            ],
        )
        return labeled, {
            "status": "labeled",
            "strategy": strategy,
            "gross_pnl_per_share": round(float(result["gross_pnl_per_share"]), 6),
            "contract_multiplier": multiplier,
            "realized_pnl_per_share": realized_pnl,
            "entry_snapshot": (entry_snapshot.get("metadata") or {}).get("report_timestamp"),
            "exit_snapshot": (exit_snapshot.get("metadata") or {}).get("report_timestamp"),
        }

    def _single_leg_result(
        self,
        entry_snapshot: Dict[str, Any],
        exit_snapshot: Dict[str, Any],
        feature_record: Dict[str, Any],
        strategy_key: str,
    ) -> Dict[str, Any]:
        option_type, side = self.SINGLE_LEG_MAP[strategy_key]
        strike = self._selected_strike(entry_snapshot, feature_record, strategy_key.replace(" ", "_"))
        if strike is None:
            return {"status": "unavailable", "reason": "selected strike is missing"}

        expiration = self._selected_expiration(entry_snapshot, feature_record)
        entry_contract = self._find_contract(entry_snapshot, expiration, option_type, strike)
        exit_contract = self._find_contract(exit_snapshot, expiration, option_type, strike)
        if not entry_contract or not exit_contract:
            return {"status": "unavailable", "reason": "entry or exit contract is missing"}
        multiplier, multiplier_status = resolve_contract_multiplier(
            entry_contract.get("contract_identity"), entry_contract,
            exit_contract.get("contract_identity"), exit_contract,
        )
        if multiplier_status != "valid" or multiplier is None:
            return {"status": "unavailable", "reason": f"contract_multiplier_{multiplier_status}"}
        if not self._same_contract_identity(entry_contract, exit_contract):
            return {"status": "unavailable", "reason": "entry and exit contract identity differs"}
        if not self._has_two_sided_quote(entry_contract) or not self._has_two_sided_quote(exit_contract):
            return {"status": "unavailable", "reason": "entry or exit two-sided quote is missing"}

        if side == "buy":
            entry_price = float(entry_contract["ask"])
            exit_price = float(exit_contract["bid"])
            gross = exit_price - entry_price
            entry_basis = "ask"
            exit_basis = "bid"
        else:
            entry_price = float(entry_contract["bid"])
            exit_price = float(exit_contract["ask"])
            gross = entry_price - exit_price
            entry_basis = "bid"
            exit_basis = "ask"

        return {
            "status": "available",
            "entry_option_price": round(entry_price, 6),
            "exit_option_price": round(exit_price, 6),
            "gross_pnl_per_share": round(gross, 6),
            "contract_multiplier": multiplier,
            "entry_price_basis": entry_basis,
            "exit_price_basis": exit_basis,
            "notes": [
                f"Single-leg replay: {option_type} {strike:g} entry={entry_basis} exit={exit_basis}.",
            ],
        }

    def _vertical_result(
        self,
        entry_snapshot: Dict[str, Any],
        exit_snapshot: Dict[str, Any],
        feature_record: Dict[str, Any],
        strategy_key: str,
    ) -> Dict[str, Any]:
        option_type = self.VERTICAL_MAP[strategy_key]
        legs = self._vertical_legs(entry_snapshot, feature_record, strategy_key)
        if not legs:
            return {"status": "unavailable", "reason": "vertical spread legs are missing"}

        expiration = self._selected_expiration(entry_snapshot, feature_record)
        entry_short = self._find_contract(entry_snapshot, expiration, option_type, legs["short_strike"])
        entry_long = self._find_contract(entry_snapshot, expiration, option_type, legs["long_strike"])
        exit_short = self._find_contract(exit_snapshot, expiration, option_type, legs["short_strike"])
        exit_long = self._find_contract(exit_snapshot, expiration, option_type, legs["long_strike"])
        required = [entry_short, entry_long, exit_short, exit_long]
        if not all(required):
            return {"status": "unavailable", "reason": "entry or exit spread leg is missing"}
        multipliers = []
        for entry_leg, exit_leg in ((entry_short, exit_short), (entry_long, exit_long)):
            multiplier, multiplier_status = resolve_contract_multiplier(
                entry_leg.get("contract_identity"), entry_leg,
                exit_leg.get("contract_identity"), exit_leg,
            )
            if multiplier_status != "valid" or multiplier is None:
                return {"status": "unavailable", "reason": f"contract_multiplier_{multiplier_status}"}
            if not self._same_contract_identity(entry_leg, exit_leg):
                return {"status": "unavailable", "reason": "entry and exit contract identity differs"}
            multipliers.append(multiplier)
        if len(set(multipliers)) != 1:
            return {"status": "unavailable", "reason": "spread leg multipliers differ"}
        if not all(self._has_two_sided_quote(contract) for contract in required if contract):
            return {"status": "unavailable", "reason": "entry or exit two-sided spread quote is missing"}

        entry_credit = float(entry_short["bid"]) - float(entry_long["ask"])
        exit_close_cost = float(exit_short["ask"]) - float(exit_long["bid"])
        gross = entry_credit - exit_close_cost
        return {
            "status": "available",
            "entry_option_price": round(entry_credit, 6),
            "exit_option_price": round(exit_close_cost, 6),
            "gross_pnl_per_share": round(gross, 6),
            "contract_multiplier": multipliers[0],
            "entry_price_basis": "credit_bid_ask",
            "exit_price_basis": "close_ask_bid",
            "notes": [
                f"Vertical replay: sell {option_type} {legs['short_strike']:g}, buy {option_type} {legs['long_strike']:g}.",
            ],
        }

    def _vertical_legs(
        self,
        snapshot: Dict[str, Any],
        feature_record: Dict[str, Any],
        strategy_key: str,
    ) -> Optional[Dict[str, float]]:
        payoff_key = "bull_put_spread" if strategy_key == "bull put spread" else "bear_call_spread"
        payoff = (((snapshot.get("quote_based_payoff") or {}).get("strategies") or {}).get(payoff_key) or {})
        short_strike = self._safe_float(payoff.get("short_strike"))
        long_strike = self._safe_float(payoff.get("long_strike"))
        if short_strike is not None and long_strike is not None:
            return {"short_strike": short_strike, "long_strike": long_strike}

        selected = self._safe_float(feature_record.get("selected_strike"))
        if selected is None:
            return None
        strikes = self._available_strikes(snapshot, self._selected_expiration(snapshot, feature_record), self.VERTICAL_MAP[strategy_key])
        if strategy_key == "bull put spread":
            candidates = [strike for strike in strikes if strike < selected]
            long_strike = max(candidates) if candidates else None
        else:
            candidates = [strike for strike in strikes if strike > selected]
            long_strike = min(candidates) if candidates else None
        if long_strike is None:
            return None
        return {"short_strike": selected, "long_strike": long_strike}

    def _selected_strike(
        self,
        snapshot: Dict[str, Any],
        feature_record: Dict[str, Any],
        payoff_key: str,
    ) -> Optional[float]:
        for value in (
            feature_record.get("selected_strike"),
            (snapshot.get("top_recommendation") or {}).get("suggested_strike"),
            (((snapshot.get("quote_based_payoff") or {}).get("strategies") or {}).get(payoff_key) or {}).get("strike"),
        ):
            strike = self._safe_float(value)
            if strike is not None:
                return strike
        return None

    def _selected_expiration(self, snapshot: Dict[str, Any], feature_record: Dict[str, Any]) -> Optional[str]:
        return (
            feature_record.get("selected_expiry")
            or (snapshot.get("market_context") or {}).get("expiration_date")
            or (snapshot.get("market_context") or {}).get("requested_expiration")
        )

    def _same_expiration(
        self,
        entry_snapshot: Dict[str, Any],
        exit_snapshot: Dict[str, Any],
        feature_record: Dict[str, Any],
    ) -> bool:
        selected = self._selected_expiration(entry_snapshot, feature_record)
        exit_exp = (exit_snapshot.get("market_context") or {}).get("expiration_date")
        return bool(selected and exit_exp and str(selected) == str(exit_exp))

    @staticmethod
    def _snapshot_observed_at(snapshot: Dict[str, Any]) -> Optional[str]:
        metadata = snapshot.get("metadata") or {}
        context = snapshot.get("market_context") or {}
        return (
            metadata.get("snapshot_timestamp")
            or metadata.get("generated_at")
            or context.get("current_price_observed_at")
            or context.get("observed_at")
            or metadata.get("report_timestamp")
        )

    def _find_contract(
        self,
        snapshot: Dict[str, Any],
        expiration: Optional[str],
        option_type: str,
        strike: float,
    ) -> Optional[Dict[str, Any]]:
        for contract in snapshot.get("contracts") or []:
            if not isinstance(contract, dict):
                continue
            if expiration and str(contract.get("expiration")) != str(expiration):
                continue
            if str(contract.get("option_type") or "").lower() != option_type:
                continue
            if self._safe_float(contract.get("strike")) == float(strike):
                return contract
        return None

    def _available_strikes(self, snapshot: Dict[str, Any], expiration: Optional[str], option_type: str) -> List[float]:
        strikes = []
        for contract in snapshot.get("contracts") or []:
            if not isinstance(contract, dict):
                continue
            if expiration and str(contract.get("expiration")) != str(expiration):
                continue
            if str(contract.get("option_type") or "").lower() != option_type:
                continue
            strike = self._safe_float(contract.get("strike"))
            if strike is not None:
                strikes.append(strike)
        return sorted(set(strikes))

    @staticmethod
    def _has_two_sided_quote(contract: Dict[str, Any]) -> bool:
        bid = OptionQuoteReplayLabeler._safe_float(contract.get("bid"))
        ask = OptionQuoteReplayLabeler._safe_float(contract.get("ask"))
        return bid is not None and ask is not None and bid > 0 and ask >= bid

    @staticmethod
    def _same_contract_identity(entry: Dict[str, Any], exit: Dict[str, Any]) -> bool:
        # Replay requires exact identity on the same listed contract. Reject
        # crossed/missing aliases, one-sided aliases, and missing core terms.
        has_primary_alias_match = False
        for keys in (("conId", "con_id"), ("localSymbol", "local_symbol")):
            entry_value = next((entry.get(key) for key in keys if entry.get(key) not in (None, "")), None)
            exit_value = next((exit.get(key) for key in keys if exit.get(key) not in (None, "")), None)
            if (entry_value is None) != (exit_value is None):
                return False
            if entry_value is not None:
                if str(entry_value) != str(exit_value):
                    return False
                has_primary_alias_match = True
        if not has_primary_alias_match:
            return False
        for key in ("expiration", "strike", "option_type", "right", "multiplier", "currency"):
            entry_value = entry.get(key)
            exit_value = exit.get(key)
            if entry_value in (None, "") or exit_value in (None, ""):
                return False
            if str(entry_value) != str(exit_value):
                return False
        return True

    @staticmethod
    def _is_no_trade_strategy(strategy: Any) -> bool:
        text = str(strategy or "").strip().lower()
        return text in {"", "observe / wait", "observe", "wait", "no_trade", "no trade"}

    def _label_confidence(self, entry_snapshot: Dict[str, Any], exit_snapshot: Dict[str, Any]) -> str:
        notes = self._quality_notes(entry_snapshot, exit_snapshot)
        return "low" if notes else "medium"

    @staticmethod
    def _quality_notes(entry_snapshot: Dict[str, Any], exit_snapshot: Dict[str, Any]) -> List[str]:
        notes = []
        for label, snapshot in (("entry", entry_snapshot), ("exit", exit_snapshot)):
            quality = (((snapshot.get("module22_summary") or {}).get("coverage_audit") or {}).get("ibkr_market_data") or {})
            market_data_type = quality.get("market_data_type")
            session_type = (snapshot.get("market_context") or {}).get("session_type")
            if market_data_type not in (None, 1, "1"):
                notes.append(f"{label} quote market_data_type={market_data_type}; treat as non-live replay.")
            if session_type and str(session_type).lower() not in {"regular", "rth", "market"}:
                notes.append(f"{label} snapshot session_type={session_type}; execution quality may be degraded.")
        return notes

    @staticmethod
    def _safe_float(value: Any) -> Optional[float]:
        if value in (None, "") or isinstance(value, bool):
            return None
        try:
            num = float(value)
        except (TypeError, ValueError):
            return None
        import math
        return num if math.isfinite(num) else None
