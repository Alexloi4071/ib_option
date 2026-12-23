from __future__ import annotations

import copy
import json
import logging
import math
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from output_layer.output_manager import OutputPathManager, write_text_atomic
from calculation_layer.module63_feature_store import RecommendationFeatureStore
from utils.option_contract_terms import resolve_contract_multiplier
from calculation_layer.ibkr_quote_quality import assess_ibkr_quote
from output_layer.option_flow_history_store import OptionFlowHistoryStore

logger = logging.getLogger(__name__)


class OptionSnapshotStore:
    """Persist normalized option snapshots and compare recommendation drift."""

    SNAPSHOT_VERSION = 1
    INDEX_FILENAME = "option_snapshot_index.json"

    STRATEGY_KEY_MAPPING = {
        "Long Call": "long_call",
        "Long Put": "long_put",
        "Covered Call": "short_call",
        "Short Call": "short_call",
        "Short Put": "short_put",
        "Bull Put Spread": "bull_put_spread",
        "Bear Call Spread": "bear_call_spread",
        "Iron Condor": "iron_condor",
        "Calendar Spread": "calendar_spread",
    }

    def __init__(self, output_manager: OutputPathManager):
        self.output_manager = output_manager
        self.flow_history_store = OptionFlowHistoryStore(output_manager)

    def get_index_path(self, ticker: str) -> str:
        return self.output_manager.get_output_path(ticker, "json", self.INDEX_FILENAME)

    def get_snapshot_path(self, ticker: str, timestamp: str) -> str:
        safe_ticker = self.output_manager.sanitize_ticker(ticker)
        filename = f"option_snapshot_{safe_ticker}_{timestamp}.json"
        return self.output_manager.get_output_path(ticker, "json", filename)

    def load_index(self, ticker: str) -> List[Dict[str, Any]]:
        path = Path(self.get_index_path(ticker))
        if not path.exists():
            return []

        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            logger.warning("Failed to load option snapshot index for %s: %s", ticker, exc)
            return []

        return payload if isinstance(payload, list) else []

    def load_snapshot(self, file_path: str | Path) -> Optional[Dict[str, Any]]:
        if not file_path:
            return None

        path = Path(file_path)
        if not path.exists():
            return None

        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            logger.warning("Failed to load option snapshot from %s: %s", path, exc)
            return None

        return payload if isinstance(payload, dict) else None

    def get_last_snapshot(
        self,
        ticker: str,
        expiration: str | None = None,
        before_timestamp: str | None = None,
    ) -> Optional[Dict[str, Any]]:
        expected_expiration = self._normalize_expiration_text(expiration)
        expected_before = str(before_timestamp or "").strip()

        candidates = []
        for record in self.load_index(ticker):
            record_timestamp = str(record.get("timestamp") or "")
            if expected_before and record_timestamp >= expected_before:
                continue

            if expected_expiration:
                record_expiration = self._normalize_expiration_text(record.get("expiration"))
                if record_expiration != expected_expiration:
                    continue

            candidates.append(record)

        candidates.sort(key=lambda item: str(item.get("timestamp") or ""))
        for record in reversed(candidates):
            snapshot = self.load_snapshot(record.get("file_path"))
            if snapshot:
                metadata = snapshot.get("metadata")
                if isinstance(metadata, dict):
                    metadata.setdefault("snapshot_timestamp", record.get("timestamp"))
                return snapshot
        return None

    def save_snapshot(
        self,
        ticker: str,
        timestamp: str,
        payload: Dict[str, Any],
        *,
        previous_snapshot: Dict[str, Any] | None = None,
    ) -> str:
        if previous_snapshot is None:
            expiration = (payload.get("market_context", {}) or {}).get("expiration_date")
            previous_snapshot = self.get_last_snapshot(
                ticker=ticker,
                expiration=expiration,
                before_timestamp=timestamp,
            )

        snapshot_payload = copy.deepcopy(payload)
        metadata = snapshot_payload.setdefault("metadata", {})
        if isinstance(metadata, dict):
            metadata["snapshot_timestamp"] = timestamp

        snapshot_path = self.get_snapshot_path(ticker, timestamp)
        self._write_json(snapshot_path, snapshot_payload)

        market_context = snapshot_payload.get("market_context", {}) or {}
        metadata = snapshot_payload.get("metadata", {}) or {}
        report_reference = snapshot_payload.get("report_reference", {}) or {}

        index = [
            item
            for item in self.load_index(ticker)
            if str(item.get("timestamp") or "") != str(timestamp)
        ]
        index.append(
            {
                "timestamp": timestamp,
                "generated_at": metadata.get("generated_at"),
                "expiration": self._normalize_expiration_text(
                    market_context.get("expiration_date") or market_context.get("requested_expiration")
                ),
                "file_path": snapshot_path,
                "report_json_file": report_reference.get("json_file"),
            }
        )
        index.sort(key=lambda item: str(item.get("timestamp") or ""))
        self._write_json(self.get_index_path(ticker), index)

        try:
            self.flow_history_store.save_observation(
                ticker=ticker,
                timestamp=timestamp,
                snapshot=snapshot_payload,
                previous_snapshot=previous_snapshot,
                source_snapshot_file=snapshot_path,
            )
        except Exception as exc:
            logger.warning("Failed to save option flow history for %s: %s", ticker, exc)

        return snapshot_path

    def build_snapshot_payload(
        self,
        ticker: str,
        raw_data: Dict[str, Any] | None,
        calculation_results: Dict[str, Any] | None,
        *,
        report_timestamp: str | None = None,
        report_reference: Dict[str, Any] | None = None,
        generated_at: str | None = None,
    ) -> Dict[str, Any]:
        raw_data = copy.deepcopy(raw_data or {})
        calculation_results = calculation_results or {}
        from output_layer.report_generator import ReportGenerator

        final_candidate = ReportGenerator._validate_final_joint_candidate(calculation_results)
        final_decision = {
            'status': 'NO_TRADE',
            'strategy': None,
            'execution_ready': False,
            'contract_identity': None,
            'strike': None,
            'expiration': None,
            'reason': final_candidate.get('reason'),
        }
        if final_candidate.get('valid'):
            final_decision.update({
                'strategy': final_candidate['strategy'],
                'contract_identity': copy.deepcopy(final_candidate['identity']),
                'strike': final_candidate['identity']['strike'],
                'expiration': final_candidate['identity']['expiration'],
            })
        module18 = calculation_results.get("module18_historical_volatility", {}) or {}
        module22 = calculation_results.get("module22_optimal_strike", {}) or {}
        surface = calculation_results.get("strike_surface_diagnostics", {}) or {}

        payload = {
            "metadata": {
                "ticker": raw_data.get("ticker") or ticker,
                "generated_at": generated_at or datetime.now().isoformat(),
                "report_timestamp": report_timestamp,
                "snapshot_version": self.SNAPSHOT_VERSION,
            },
            "market_context": {
                "ticker": raw_data.get("ticker") or ticker,
                "expiration_date": self._normalize_expiration_text(
                    raw_data.get("expiration_date") or raw_data.get("requested_expiration")
                ),
                "requested_expiration": self._normalize_expiration_text(raw_data.get("requested_expiration")),
                "current_price": self._safe_float(raw_data.get("current_price")),
                "session_type": module22.get("session_type") or raw_data.get("session_type"),
                "option_chain_source": raw_data.get("option_chain_source") or raw_data.get("data_source"),
                "day_count_basis": raw_data.get("day_count_basis"),
                "days_to_expiration": self._safe_float(raw_data.get("days_to_expiration")),
                "trading_days_to_expiration": self._safe_float(raw_data.get("trading_days_to_expiration")),
                "calendar_days_to_expiration": self._safe_float(raw_data.get("calendar_days_to_expiration")),
                "time_to_expiration_years": self._safe_float(raw_data.get("time_to_expiration_years")),
                "implied_volatility": (
                    self._safe_float(raw_data.get("implied_volatility_decimal"))
                    if raw_data.get("implied_volatility_decimal") is not None
                    else self._normalize_ratio(raw_data.get("implied_volatility"))
                ),
                "historical_iv_mode": module18.get("historical_iv_mode"),
                "historical_iv_source": module18.get("historical_iv_source"),
                "dividend_yield": self._resolve_dividend_yield_ratio(raw_data),
                "annual_dividend": self._safe_float(raw_data.get("annual_dividend")),
                "ex_dividend_date": raw_data.get("ex_dividend_date") or raw_data.get("next_dividend_date"),
            },
            "top_recommendation": self._extract_top_recommendation(calculation_results),
            "final_decision": final_decision,
            "strategy_recommendations": self._summarize_recommendations(
                calculation_results.get("strategy_recommendations")
            ),
            "module22_summary": {
                "status": module22.get("status"),
                "reason": module22.get("reason"),
                "execution_mode": module22.get("execution_mode"),
                "session_type": module22.get("session_type"),
                "coverage_audit": copy.deepcopy(module22.get("coverage_audit", {})),
                "best_strikes": self._extract_module22_best_strikes(module22),
            },
            "canonical_option_context": copy.deepcopy(
                calculation_results.get("canonical_option_context", {}) or {}
            ),
            "quote_based_payoff": copy.deepcopy(
                (calculation_results.get("quote_based_payoff", {}) or {}).get("strategies", {}) or {}
            ),
            "entry_exit_timing": self._extract_entry_exit_timing(calculation_results),
            "module41_surface": copy.deepcopy(calculation_results.get("module41_volatility_surface", {}) or {}),
            "module42_forecast": copy.deepcopy(calculation_results.get("module42_volatility_forecast", {}) or {}),
            "module47_event_vol": copy.deepcopy(calculation_results.get("module47_event_vol_crush", {}) or {}),
            "execution_quality_context": copy.deepcopy(
                calculation_results.get("execution_quality_context", {}) or {}
            ),
            "portfolio_risk": copy.deepcopy(calculation_results.get("portfolio_risk", {}) or {}),
            "outcome_placeholder": RecommendationFeatureStore.empty_outcome_template(),
            "strike_surface_summary": self._summarize_surface(surface),
            "contracts": self._flatten_option_chain(
                raw_data.get("option_chain", {}) or {},
                default_expiration=self._normalize_expiration_text(raw_data.get("expiration_date")),
            ),
            "report_reference": copy.deepcopy(report_reference or {}),
        }
        payload["feature_record"] = RecommendationFeatureStore().build_record(
            ticker=ticker,
            raw_data=raw_data,
            calculation_results=calculation_results,
            analysis_timestamp=generated_at or payload["metadata"]["generated_at"],
        )
        return payload

    def _extract_entry_exit_timing(self, calculation_results: Dict[str, Any]) -> Dict[str, Any] | None:
        """Return the preferred timing gate without exposing mutable runtime objects."""
        recommendations = calculation_results.get("strategy_recommendations") or []
        for item in recommendations:
            if isinstance(item, dict) and isinstance(item.get("entry_exit_timing"), dict):
                return copy.deepcopy(item["entry_exit_timing"])
        strategies = (calculation_results.get("quote_based_payoff") or {}).get("strategies") or {}
        for item in strategies.values():
            if isinstance(item, dict) and isinstance(item.get("entry_exit_timing"), dict):
                return copy.deepcopy(item["entry_exit_timing"])
        return None

    def build_recommendation_drift(
        self,
        current_snapshot: Dict[str, Any],
        previous_snapshot: Dict[str, Any] | None,
    ) -> Dict[str, Any]:
        current_state = self._extract_primary_state(current_snapshot)
        current_final = current_snapshot.get('final_decision') or {}
        current_final = current_final if isinstance(current_final, dict) else {}

        if not isinstance(previous_snapshot, dict):
            return {
                "status": "no_prior_snapshot",
                "comparison_available": False,
                "current_generated_at": (current_snapshot.get("metadata", {}) or {}).get("generated_at"),
                "previous_generated_at": None,
                "current_strategy_name": current_state.get("strategy_name"),
                "current_final_status": current_final.get('status'),
                "previous_final_status": None,
                "previous_strategy_name": None,
                "strategy_changed": False,
                "current_selected_reference": current_state.get("selected_reference"),
                "previous_selected_reference": None,
                "selected_reference_changed": False,
                "current_execution_mode": current_state.get("execution_mode"),
                "previous_execution_mode": None,
                "execution_mode_changed": False,
                "current_premium_per_share": current_state.get("premium_per_share"),
                "previous_premium_per_share": None,
                "premium_change": None,
                "current_breakeven": current_state.get("breakeven"),
                "previous_breakeven": None,
                "breakeven_change": None,
                "notes": ["No previous option snapshot is available for the same expiration."],
            }

        previous_state = self._extract_primary_state(previous_snapshot)
        previous_final = previous_snapshot.get('final_decision') or {}
        previous_final = previous_final if isinstance(previous_final, dict) else {}
        final_status_changed = (
            current_final.get('status') is not None
            and previous_final.get('status') is not None
            and current_final.get('status') != previous_final.get('status')
        )
        strategy_changed = (
            bool(current_state.get("strategy_name"))
            and bool(previous_state.get("strategy_name"))
            and current_state.get("strategy_name") != previous_state.get("strategy_name")
        )
        selected_reference_changed = (
            bool(current_state.get("selected_reference"))
            and bool(previous_state.get("selected_reference"))
            and current_state.get("selected_reference") != previous_state.get("selected_reference")
        )
        execution_mode_changed = (
            bool(current_state.get("execution_mode"))
            and bool(previous_state.get("execution_mode"))
            and current_state.get("execution_mode") != previous_state.get("execution_mode")
        )

        premium_change = self._compute_change(
            current_state.get("premium_per_share"),
            previous_state.get("premium_per_share"),
        )
        breakeven_change = self._compute_change(
            current_state.get("breakeven"),
            previous_state.get("breakeven"),
        )

        notes: List[str] = []
        if strategy_changed:
            notes.append(
                f"Primary recommendation changed from {previous_state.get('strategy_name')} "
                f"to {current_state.get('strategy_name')}."
            )
        if selected_reference_changed:
            notes.append(
                f"Selected contract reference moved from {previous_state.get('selected_reference')} "
                f"to {current_state.get('selected_reference')}."
            )
        if premium_change is not None and abs(premium_change) >= 0.01:
            notes.append(
                f"Entry premium changed by {premium_change:+.2f} per share "
                f"({previous_state.get('premium_per_share'):.2f} -> {current_state.get('premium_per_share'):.2f})."
            )
        if breakeven_change is not None and abs(breakeven_change) >= 0.01:
            notes.append(
                f"Breakeven changed by {breakeven_change:+.2f} "
                f"({previous_state.get('breakeven'):.2f} -> {current_state.get('breakeven'):.2f})."
            )
        if execution_mode_changed:
            notes.append(
                f"Execution mode changed from {previous_state.get('execution_mode')} "
                f"to {current_state.get('execution_mode')}."
            )
        if not notes:
            notes.append(
                "Primary strategy, contract reference, and execution mode are unchanged versus the previous snapshot."
            )
        if final_status_changed:
            notes.append(
                f"Final decision status changed from {previous_final.get('status')} "
                f"to {current_final.get('status')}."
            )

        return {
            "status": "available",
            "comparison_available": True,
            "current_generated_at": (current_snapshot.get("metadata", {}) or {}).get("generated_at"),
            "previous_generated_at": (previous_snapshot.get("metadata", {}) or {}).get("generated_at"),
            "current_strategy_name": current_state.get("strategy_name"),
            "previous_strategy_name": previous_state.get("strategy_name"),
            "current_final_status": current_final.get('status'),
            "previous_final_status": previous_final.get('status'),
            "final_status_changed": final_status_changed,
            "strategy_changed": strategy_changed,
            "current_selected_reference": current_state.get("selected_reference"),
            "previous_selected_reference": previous_state.get("selected_reference"),
            "selected_reference_changed": selected_reference_changed,
            "current_execution_mode": current_state.get("execution_mode"),
            "previous_execution_mode": previous_state.get("execution_mode"),
            "execution_mode_changed": execution_mode_changed,
            "current_premium_per_share": current_state.get("premium_per_share"),
            "previous_premium_per_share": previous_state.get("premium_per_share"),
            "premium_change": premium_change,
            "current_breakeven": current_state.get("breakeven"),
            "previous_breakeven": previous_state.get("breakeven"),
            "breakeven_change": breakeven_change,
            "notes": notes,
        }

    def _write_json(self, path_text: str, payload: Any) -> None:
        path = Path(path_text)
        self.output_manager.ensure_directory_exists(str(path.parent))
        # Pandas/IBKR snapshots can carry non-finite numeric sentinels for
        # missing quote fields.  JSON has no NaN/Infinity values, so preserve
        # those fields as null before publishing a strict artifact.
        safe_payload = self._json_safe(payload)
        serialized = json.dumps(
            safe_payload,
            indent=2,
            ensure_ascii=False,
            allow_nan=False,
        )
        write_text_atomic(path, serialized)

    @classmethod
    def _json_safe(cls, value: Any) -> Any:
        if isinstance(value, dict):
            return {key: cls._json_safe(item) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [cls._json_safe(item) for item in value]
        if isinstance(value, float):
            return value if math.isfinite(value) else None
        if hasattr(value, "item") and not isinstance(value, (str, bytes)):
            try:
                return cls._json_safe(value.item())
            except (TypeError, ValueError):
                pass
        return value

    def _extract_top_recommendation(self, calculation_results: Dict[str, Any]) -> Dict[str, Any]:
        recommendations = calculation_results.get("strategy_recommendations") or []
        if not isinstance(recommendations, list) or not recommendations:
            return {}

        first = recommendations[0] if isinstance(recommendations[0], dict) else {}
        strategy_name = first.get("strategy_name")
        strategy_key = self._strategy_key_from_name(strategy_name)
        quote_payload = {}
        canonical_payload = {}
        if strategy_key:
            quote_payload = (
                ((calculation_results.get("quote_based_payoff") or {}).get("strategies") or {}).get(strategy_key)
                or {}
            )
            canonical_payload = (
                (calculation_results.get("canonical_option_context") or {}).get(strategy_key)
                or {}
            )

        return {
            "strategy_name": strategy_name,
            "strategy_key": strategy_key,
            "confidence": first.get("confidence"),
            "heuristic_confidence": first.get("heuristic_confidence") or first.get("confidence"),
            "raw_confidence_probability": self._safe_float(first.get("raw_confidence_probability")),
            "calibrated_probability": self._safe_float(first.get("calibrated_probability")),
            "calibration_status": first.get("calibration_status"),
            "calibration_source": first.get("calibration_source"),
            "calibration_sample_count": first.get("calibration_sample_count"),
            "calibration_confidence_interval": copy.deepcopy(
                first.get("calibration_confidence_interval")
            ),
            "suggested_strike": self._safe_float(
                first.get("suggested_strike", first.get("strike"))
            ),
            "thesis_type": first.get("thesis_type"),
            "trade_intent": first.get("trade_intent"),
            "rule_source_ids": copy.deepcopy(first.get("rule_source_ids") or []),
            "rule_source_metadata": copy.deepcopy(first.get("rule_source_metadata") or []),
            "selected_reference": self._build_selected_reference(first, canonical_payload, quote_payload),
            "premium_per_share": self._safe_float(
                canonical_payload.get("premium_per_share", quote_payload.get("premium_per_share"))
            ),
            "premium_basis": canonical_payload.get("premium_basis") or quote_payload.get("quote_source"),
            "breakeven": self._safe_float(quote_payload.get("breakeven")),
        }

    def _summarize_recommendations(self, recommendations: Any) -> List[Dict[str, Any]]:
        if not isinstance(recommendations, list):
            return []

        summary = []
        for item in recommendations[:5]:
            if not isinstance(item, dict):
                continue
            reasoning = item.get("reasoning")
            if isinstance(reasoning, list):
                reasoning_summary = reasoning[:5]
            elif reasoning:
                reasoning_summary = [str(reasoning)]
            else:
                reasoning_summary = []

            summary.append(
                {
                    "strategy_name": item.get("strategy_name"),
                    "confidence": item.get("confidence"),
                    "heuristic_confidence": item.get("heuristic_confidence") or item.get("confidence"),
                    "raw_confidence_probability": self._safe_float(
                        item.get("raw_confidence_probability")
                    ),
                    "calibrated_probability": self._safe_float(item.get("calibrated_probability")),
                    "calibration_status": item.get("calibration_status"),
                    "calibration_source": item.get("calibration_source"),
                    "calibration_sample_count": item.get("calibration_sample_count"),
                    "calibration_confidence_interval": copy.deepcopy(
                        item.get("calibration_confidence_interval")
                    ),
                    "suggested_strike": self._safe_float(
                        item.get("suggested_strike", item.get("strike"))
                    ),
                    "risk_model": item.get("risk_model"),
                    "pricing_requirements": item.get("pricing_requirements"),
                    "thesis_type": item.get("thesis_type"),
                    "trade_intent": item.get("trade_intent"),
                    "rule_source_ids": copy.deepcopy(item.get("rule_source_ids") or []),
                    "rule_source_metadata": copy.deepcopy(item.get("rule_source_metadata") or []),
                    "max_profit": item.get("max_profit"),
                    "max_loss": item.get("max_loss"),
                    "execution_gate_status": item.get("execution_gate_status"),
                    "execution_gate_reasons": item.get("execution_gate_reasons"),
                    "reasoning": reasoning_summary,
                }
            )
        return summary

    def _extract_module22_best_strikes(self, module22: Dict[str, Any]) -> Dict[str, Any]:
        best_strikes: Dict[str, Any] = {}
        for key, payload in module22.items():
            if not isinstance(payload, dict):
                continue
            if key in {"coverage_audit"}:
                continue

            top_recommendations = payload.get("top_recommendations") or []
            top = top_recommendations[0] if top_recommendations and isinstance(top_recommendations[0], dict) else {}
            strike = self._safe_float(top.get("strike", payload.get("best_strike")))
            if strike is None:
                continue

            best_strikes[key] = {
                "strike": strike,
                "score": self._safe_float(top.get("composite_score")),
                "reason": top.get("reason"),
            }
        return best_strikes

    def _summarize_surface(self, surface: Dict[str, Any]) -> Dict[str, Any]:
        if not isinstance(surface, dict):
            return {}

        sides = surface.get("sides", {}) or {}
        return {
            "comparison_available": bool(surface.get("comparison_available")),
            "current_report_generated_at": surface.get("current_report_generated_at"),
            "previous_report_generated_at": surface.get("previous_report_generated_at"),
            "call_top_changes": list((sides.get("call", {}) or {}).get("top_changes") or [])[:3],
            "put_top_changes": list((sides.get("put", {}) or {}).get("top_changes") or [])[:3],
            "unusual_activity_signals": copy.deepcopy(surface.get("unusual_activity_signals", {}) or {}),
        }

    def _flatten_option_chain(
        self,
        option_chain: Dict[str, Any],
        *,
        default_expiration: str | None = None,
    ) -> List[Dict[str, Any]]:
        flattened: List[Dict[str, Any]] = []
        for side_key, option_type in (("calls", "call"), ("puts", "put")):
            rows = option_chain.get(side_key)
            if rows is None:
                continue
            if hasattr(rows, "to_dict") and hasattr(rows, "empty"):
                if rows.empty:
                    continue
                rows = rows.to_dict("records")
            if not isinstance(rows, list):
                continue
            for row in rows:
                normalized = self._normalize_contract(
                    row,
                    option_type=option_type,
                    default_expiration=default_expiration,
                )
                if normalized:
                    flattened.append(normalized)

        flattened.sort(
            key=lambda item: (
                item.get("expiration") or "",
                item.get("option_type") or "",
                float(item.get("strike") or 0.0),
            )
        )
        return flattened

    def _normalize_contract(
        self,
        row: Dict[str, Any],
        *,
        option_type: str,
        default_expiration: str | None = None,
    ) -> Optional[Dict[str, Any]]:
        if not isinstance(row, dict):
            return None

        strike = self._safe_float(row.get("strike"))
        if strike is None:
            return None

        bid = self._safe_float(row.get("bid"))
        ask = self._safe_float(row.get("ask"))
        mark_price = self._safe_float(row.get("markPrice", row.get("mark_price")))
        last_price = self._safe_float(row.get("lastPrice", row.get("last_price", row.get("last"))))
        mid_price = self._compute_mid_price(bid, ask)
        market_price = self._pick_market_price(mark_price, mid_price, last_price)

        expiration = self._normalize_expiration_text(row.get("expiration")) or default_expiration
        contract_identity = (
            copy.deepcopy(row.get("contract_identity"))
            if isinstance(row.get("contract_identity"), dict)
            else {
                key: row.get(key)
                for key in (
                    "conId", "con_id", "localSymbol", "local_symbol",
                    "tradingClass", "trading_class", "currency", "multiplier",
                    "contract_multiplier", "right", "ticker", "symbol", "expiration",
                    "expiry", "strike", "is_adjusted", "adjusted", "deliverable",
                    "deliverables", "deliverable_status", "underlying_shares_per_contract",
                )
                if row.get(key) is not None
            }
        )
        multiplier, multiplier_status = resolve_contract_multiplier(row, contract_identity)
        bid_size = self._safe_float(row.get('bid_size', row.get('bidSize')))
        ask_size = self._safe_float(row.get('ask_size', row.get('askSize')))
        quote_quality = assess_ibkr_quote(row)
        quote_freshness = quote_quality.get('quote_freshness')
        reported_freshness = str(row.get('quote_freshness') or row.get('freshness') or '').strip().lower()
        executable_warnings = {
            'invalid_quote_value', 'invalid_quote_age', 'stale_quote',
            'invalid_quote_timestamp', 'quote_freshness_unknown',
            'delayed_or_frozen_market_data', 'outside_rth',
            'non_executable_quote_condition', 'one_sided_or_missing_quote',
            'crossed_market', 'quote_size_unavailable', 'estimated_bid_ask',
        }
        quote_is_executable = bool(
            bid is not None
            and ask is not None
            and bid > 0
            and ask >= bid
            and row.get('bid_ask_estimated') is False
            and str(quote_freshness or '').strip().lower() in {'fresh', 'observed_recent'}
            and reported_freshness in {'fresh', 'observed_recent'}
            and row.get('market_data_type') in (1, '1', 'Live', 'live')
            and not executable_warnings.intersection(quote_quality.get('warnings') or [])
            and bid_size is not None
            and bid_size > 0
            and ask_size is not None
            and ask_size > 0
        )
        is_adjusted = row.get(
            'is_adjusted', row.get('adjusted', contract_identity.get('is_adjusted', contract_identity.get('adjusted')))
        )
        deliverable = row.get(
            'deliverable',
            row.get(
                'deliverables',
                row.get('underlying_deliverable', contract_identity.get('deliverable', contract_identity.get('deliverables'))),
            ),
        )
        underlying_shares = self._safe_float(
            row.get('underlying_shares_per_contract', contract_identity.get('underlying_shares_per_contract'))
        )
        deliverable_status = row.get('deliverable_status', contract_identity.get('deliverable_status'))
        if deliverable_status is None:
            if is_adjusted is True and deliverable is None and underlying_shares is None:
                deliverable_status = 'missing_for_adjusted'
            elif deliverable is not None or underlying_shares is not None:
                deliverable_status = 'present'
            elif is_adjusted is False:
                deliverable_status = 'standard_declared'
            else:
                deliverable_status = 'unknown'

        def first_value(*names: str):
            for source in (row, contract_identity):
                for name in names:
                    value = source.get(name)
                    if value is not None and str(value).strip():
                        return value
            return None

        con_id = first_value('conId', 'con_id')
        local_symbol = first_value('localSymbol', 'local_symbol')
        trading_class = first_value('tradingClass', 'trading_class')
        currency = first_value('currency')
        identity_status = row.get('identity_status')
        if identity_status is None:
            if con_id is not None:
                identity_status = 'con_id'
            elif local_symbol is not None:
                identity_status = 'local_symbol'
            elif trading_class and currency and multiplier is not None and isinstance(is_adjusted, bool):
                identity_status = 'terms'
            else:
                identity_status = 'unavailable'

        return {
            "contract_key": f"{expiration or 'unknown'}::{option_type}::{strike:.4f}",
            "contract_symbol": row.get("contractSymbol", row.get("contract_symbol")),
            "contract_identity": contract_identity,
            "identity_status": identity_status,
            "conId": con_id,
            "localSymbol": local_symbol,
            "tradingClass": trading_class,
            "currency": currency,
            "multiplier": multiplier,
            "multiplier_status": multiplier_status,
            "is_adjusted": is_adjusted,
            "deliverable": copy.deepcopy(deliverable),
            "deliverable_status": deliverable_status,
            "underlying_shares_per_contract": underlying_shares,
            "right": row.get("right", contract_identity.get("right")) or ("C" if option_type == "call" else "P"),
            "expiration": expiration,
            "option_type": option_type,
            "strike": strike,
            "bid": bid,
            "ask": ask,
            "long_entry_premium": ask if quote_is_executable else None,
            "long_entry_premium_source": 'ask' if quote_is_executable else None,
            "short_entry_premium": bid if quote_is_executable else None,
            "short_entry_premium_source": 'bid' if quote_is_executable else None,
            "mid_price": mid_price,
            "mark_price": mark_price,
            "last_price": last_price,
            "market_price": market_price,
            "open_interest": self._safe_int(row.get("openInterest", row.get("open_interest"))),
            "open_interest_source": row.get("open_interest_source") or row.get("openInterestSource"),
            "open_interest_as_of": row.get("open_interest_as_of") or row.get("openInterestAsOf"),
            "open_interest_as_of_status": row.get("open_interest_as_of_status"),
            "open_interest_as_of_source": row.get("open_interest_as_of_source"),
            "open_interest_observed_at": row.get("open_interest_observed_at"),
            "open_interest_age_days": self._safe_float(row.get("open_interest_age_days")),
            "open_interest_age_trading_days": self._safe_int(row.get("open_interest_age_trading_days")),
            "open_interest_age_severity": row.get("open_interest_age_severity"),
            "volume": self._safe_int(row.get("volume")),
            "implied_volatility": (
                self._safe_float(row.get("implied_volatility_decimal"))
                if row.get("implied_volatility_decimal") is not None
                else self._normalize_ratio(row.get("impliedVolatility", row.get("implied_volatility")))
            ),
            "delta": self._safe_float(row.get("delta")),
            "gamma": self._safe_float(row.get("gamma")),
            "theta": self._safe_float(row.get("theta")),
            "vega": self._safe_float(row.get("vega")),
            "rho": self._safe_float(row.get("rho")),
            "greeks_source": row.get("greeks_source"),
            "data_source": row.get("data_source") or row.get("option_chain_source"),
            "option_chain_source": row.get("option_chain_source"),
            "source_timestamp": row.get("source_timestamp") or row.get("quote_source_timestamp"),
            "observed_at": row.get("observed_at") or row.get("quote_observed_at"),
            "quote_observed_at": row.get("quote_observed_at") or row.get("observed_at"),
            "quote_age_seconds": self._safe_float(row.get("quote_age_seconds")),
            "quote_freshness": quote_quality.get('quote_freshness'),
            "quote_freshness_reason": quote_quality.get('quote_freshness_reason'),
            "quote_execution_status": row.get('quote_execution_status'),
            "bid_ask_estimated": row.get('bid_ask_estimated'),
            "bid_ask_source": row.get('bid_ask_source'),
            "bid_size": quote_quality.get('bid_size'),
            "ask_size": quote_quality.get('ask_size'),
            "market_data_type": row.get("market_data_type"),
            "outside_rth": row.get("outside_rth"),
            "exchange": row.get("exchange") or row.get("primaryExchange"),
            "primaryExchange": row.get("primaryExchange"),
            "bid_exchange": row.get("bid_exchange"),
            "ask_exchange": row.get("ask_exchange"),
            "last_exchange": row.get("last_exchange"),
            "quote_condition": row.get("quote_condition") or row.get("quote_conditions"),
            "quote_condition_source": row.get("quote_condition_source"),
            "quote_condition_available": row.get("quote_condition_available"),
            "quote_condition_status": row.get("quote_condition_status"),
            "quote_provenance": copy.deepcopy(row.get("quote_provenance"))
            if isinstance(row.get("quote_provenance"), dict) else None,
            "quote_quality_warnings": list(row.get("quote_quality_warnings") or []),
            "data_quality": row.get("data_quality"),
            "warnings": list(row.get("warnings") or []),
        }

    def _extract_primary_state(self, snapshot: Dict[str, Any]) -> Dict[str, Any]:
        top_recommendation = snapshot.get("top_recommendation", {}) or {}
        strategy_name = top_recommendation.get("strategy_name")
        strategy_key = top_recommendation.get("strategy_key") or self._strategy_key_from_name(strategy_name)
        canonical_context = (
            (snapshot.get("canonical_option_context", {}) or {}).get(strategy_key, {})
            if strategy_key
            else {}
        )
        quote_payload = (
            (snapshot.get("quote_based_payoff", {}) or {}).get(strategy_key, {})
            if strategy_key
            else {}
        )
        premium_per_share = self._safe_float(top_recommendation.get("premium_per_share"))
        if premium_per_share is None:
            premium_per_share = self._safe_float(canonical_context.get("premium_per_share"))
        if premium_per_share is None:
            premium_per_share = self._safe_float(quote_payload.get("premium_per_share"))

        breakeven = self._safe_float(top_recommendation.get("breakeven"))
        if breakeven is None:
            breakeven = self._safe_float(quote_payload.get("breakeven"))

        return {
            "strategy_name": strategy_name,
            "strategy_key": strategy_key,
            "selected_reference": self._build_selected_reference(
                top_recommendation,
                canonical_context,
                quote_payload,
            ),
            "premium_per_share": premium_per_share,
            "breakeven": breakeven,
            "execution_mode": ((snapshot.get("module22_summary", {}) or {}).get("execution_mode")),
        }

    def _build_selected_reference(
        self,
        recommendation: Dict[str, Any],
        canonical_payload: Dict[str, Any],
        quote_payload: Dict[str, Any],
    ) -> Optional[str]:
        short_strike = self._safe_float(quote_payload.get("short_strike"))
        long_strike = self._safe_float(quote_payload.get("long_strike"))
        if short_strike is not None and long_strike is not None:
            return f"short ${short_strike:.2f} / long ${long_strike:.2f}"

        strike = self._safe_float(canonical_payload.get("strike"))
        if strike is None:
            strike = self._safe_float(recommendation.get("suggested_strike", recommendation.get("strike")))
        if strike is None:
            strike = self._safe_float(quote_payload.get("strike"))
        if strike is not None:
            return f"${strike:.2f}"
        return None

    def _strategy_key_from_name(self, strategy_name: Any) -> Optional[str]:
        if not strategy_name:
            return None

        text = str(strategy_name)
        for label, key in self.STRATEGY_KEY_MAPPING.items():
            if label.lower() in text.lower():
                return key

        normalized = text.strip().lower().replace(" ", "_")
        if normalized in self.STRATEGY_KEY_MAPPING.values():
            return normalized
        return None

    @staticmethod
    def _normalize_expiration_text(value: Any) -> Optional[str]:
        if value in (None, ""):
            return None

        text = str(value).strip()
        if not text:
            return None

        text = text.replace("/", "-")
        if len(text) == 8 and text.isdigit():
            return f"{text[0:4]}-{text[4:6]}-{text[6:8]}"
        return text

    @staticmethod
    def _compute_mid_price(bid: Optional[float], ask: Optional[float]) -> Optional[float]:
        if bid is None or ask is None:
            return None
        if bid <= 0 or ask <= 0 or ask < bid:
            return None
        return (bid + ask) / 2.0

    @staticmethod
    def _pick_market_price(
        mark_price: Optional[float],
        mid_price: Optional[float],
        last_price: Optional[float],
    ) -> Optional[float]:
        for value in (mark_price, mid_price, last_price):
            if value is not None and value > 0:
                return value
        return None

    @staticmethod
    def _safe_float(value: Any) -> Optional[float]:
        if value is None:
            return None
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        if math.isnan(number) or math.isinf(number):
            return None
        return number

    @staticmethod
    def _safe_int(value: Any) -> Optional[int]:
        numeric = OptionSnapshotStore._safe_float(value)
        if numeric is None:
            return None
        return int(numeric)

    @staticmethod
    def _resolve_dividend_yield_ratio(raw_data: Dict[str, Any]) -> Optional[float]:
        """Resolve dividend yield as decimal ratio using explicit unit metadata."""
        dy = OptionSnapshotStore._safe_float(raw_data.get("dividend_yield"))
        if dy is not None:
            return OptionSnapshotStore._normalize_ratio(dy)
        rate = OptionSnapshotStore._safe_float(raw_data.get("dividend_rate"))
        if rate is None:
            return None
        unit = str(raw_data.get("dividend_rate_unit") or "").strip().lower()
        if unit == "decimal_ratio":
            return rate if 0 <= rate <= 1.0 else None
        if unit == "percent":
            return (rate / 100.0) if 0 <= rate <= 100.0 else None
        if unit == "annual_per_share":
            spot = OptionSnapshotStore._safe_float(raw_data.get("current_price"))
            if spot is not None and spot > 0 and rate >= 0:
                return rate / spot
            return None
        return None

    @staticmethod
    def _normalize_ratio(value: Any, *, explicit_unit: Optional[str] = None) -> Optional[float]:
        """Normalize a volatility/yield ratio to decimal without corrupting IV in [1.0, 5.0]."""
        numeric = OptionSnapshotStore._safe_float(value)
        if numeric is None:
            return None
        if explicit_unit == "percent":
            return numeric / 100.0
        if explicit_unit == "decimal":
            return numeric
        if abs(numeric) > 5.0:
            return numeric / 100.0
        return numeric

    @staticmethod
    def _compute_change(current_value: Any, previous_value: Any) -> Optional[float]:
        current_number = OptionSnapshotStore._safe_float(current_value)
        previous_number = OptionSnapshotStore._safe_float(previous_value)
        if current_number is None or previous_number is None:
            return None
        return round(current_number - previous_number, 4)
