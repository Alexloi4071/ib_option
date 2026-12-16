from __future__ import annotations

import json
import logging
import math
from pathlib import Path
from typing import Any, Dict, List, Optional

from output_layer.output_manager import OutputPathManager
from calculation_layer.ibkr_quote_quality import is_verified_saved_open_interest

logger = logging.getLogger(__name__)


class OptionFlowHistoryStore:
    """Persist contract-level option flow observations derived from snapshots."""

    FLOW_VERSION = 1
    INDEX_FILENAME = "option_flow_history_index.json"

    MIN_OI_CHANGE = 50.0
    MIN_OI_CHANGE_RATIO = 0.30
    MIN_VOLUME = 10.0
    OPENING_VOLUME_CONFIRMATION = 0.50
    HIGH_VOLUME_OI_RATIO = 1.50

    def __init__(self, output_manager: OutputPathManager):
        self.output_manager = output_manager

    def get_index_path(self, ticker: str) -> str:
        return self.output_manager.get_output_path(ticker, "json", self.INDEX_FILENAME)

    def get_observation_path(self, ticker: str, timestamp: str) -> str:
        safe_ticker = self.output_manager.sanitize_ticker(ticker)
        filename = f"option_flow_{safe_ticker}_{timestamp}.json"
        return self.output_manager.get_output_path(ticker, "json", filename)

    def load_index(self, ticker: str) -> List[Dict[str, Any]]:
        path = Path(self.get_index_path(ticker))
        if not path.exists():
            return []
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            logger.warning("Failed to load option flow index for %s: %s", ticker, exc)
            return []
        return payload if isinstance(payload, list) else []

    def load_observation(self, file_path: str | Path) -> Optional[Dict[str, Any]]:
        if not file_path:
            return None
        path = Path(file_path)
        if not path.exists():
            return None
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            logger.warning("Failed to load option flow observation from %s: %s", path, exc)
            return None
        return payload if isinstance(payload, dict) else None

    def get_last_observation(
        self,
        ticker: str,
        before_timestamp: str | None = None,
    ) -> Optional[Dict[str, Any]]:
        expected_before = str(before_timestamp or "").strip()
        candidates = []
        for record in self.load_index(ticker):
            record_timestamp = str(record.get("timestamp") or "")
            if expected_before and record_timestamp >= expected_before:
                continue
            candidates.append(record)

        candidates.sort(key=lambda item: str(item.get("timestamp") or ""))
        for record in reversed(candidates):
            observation = self.load_observation(record.get("file_path"))
            if observation:
                return observation
        return None

    def save_observation(
        self,
        ticker: str,
        timestamp: str,
        snapshot: Dict[str, Any],
        *,
        previous_snapshot: Dict[str, Any] | None = None,
        source_snapshot_file: str | None = None,
    ) -> str:
        observation = self.build_observation(
            ticker=ticker,
            timestamp=timestamp,
            snapshot=snapshot,
            previous_snapshot=previous_snapshot,
            source_snapshot_file=source_snapshot_file,
        )
        path = self.get_observation_path(ticker, timestamp)
        self._write_json(path, observation)

        index = [
            item
            for item in self.load_index(ticker)
            if str(item.get("timestamp") or "") != str(timestamp)
        ]
        summary = observation.get("summary", {}) or {}
        metadata = observation.get("metadata", {}) or {}
        index.append(
            {
                "timestamp": timestamp,
                "generated_at": metadata.get("generated_at"),
                "file_path": path,
                "source_snapshot_file": source_snapshot_file,
                "comparison_available": summary.get("comparison_available"),
                "directional_bias": summary.get("directional_bias"),
                "confidence": summary.get("confidence"),
                "expirations": list(summary.get("expirations") or []),
            }
        )
        index.sort(key=lambda item: str(item.get("timestamp") or ""))
        self._write_json(self.get_index_path(ticker), index)
        return path

    def build_observation(
        self,
        ticker: str,
        timestamp: str,
        snapshot: Dict[str, Any],
        *,
        previous_snapshot: Dict[str, Any] | None = None,
        source_snapshot_file: str | None = None,
    ) -> Dict[str, Any]:
        metadata = snapshot.get("metadata", {}) or {}
        market_context = snapshot.get("market_context", {}) or {}
        contracts = snapshot.get("contracts") or []
        previous_lookup = self._build_contract_lookup(previous_snapshot)

        records = []
        for contract in contracts:
            if not isinstance(contract, dict):
                continue
            previous = previous_lookup.get(self._contract_lookup_key(contract))
            record = self._build_contract_record(contract, previous)
            if record:
                records.append(record)

        summary = self._build_summary(
            records=records,
            market_context=market_context,
            execution_quality=snapshot.get("execution_quality_context", {}) or {},
            previous_snapshot=previous_snapshot,
        )

        return {
            "metadata": {
                "ticker": (metadata.get("ticker") or ticker),
                "timestamp": timestamp,
                "generated_at": metadata.get("generated_at"),
                "flow_history_version": self.FLOW_VERSION,
                "source_snapshot_file": source_snapshot_file,
                "previous_snapshot_generated_at": (
                    (previous_snapshot.get("metadata", {}) or {}).get("generated_at")
                    if isinstance(previous_snapshot, dict)
                    else None
                ),
            },
            "market_context": {
                "ticker": market_context.get("ticker") or ticker,
                "current_price": self._safe_float(market_context.get("current_price")),
                "session_type": market_context.get("session_type"),
                "option_chain_source": market_context.get("option_chain_source"),
                "expiration_date": market_context.get("expiration_date"),
                "requested_expiration": market_context.get("requested_expiration"),
            },
            "summary": summary,
            "contracts": records,
        }

    def summarize_observation(
        self,
        observation: Dict[str, Any],
        *,
        max_expirations: int | None = None,
    ) -> Dict[str, Any]:
        records = observation.get("contracts") or []
        if max_expirations is not None and max_expirations > 0:
            expirations = []
            for record in records:
                expiration = record.get("expiration")
                if expiration and expiration not in expirations:
                    expirations.append(expiration)
            allowed = set(sorted(expirations)[:max_expirations])
            records = [record for record in records if record.get("expiration") in allowed]

        return self._build_summary(
            records=records,
            market_context=observation.get("market_context", {}) or {},
            execution_quality={},
            previous_snapshot={} if (observation.get("summary") or {}).get("comparison_available") else None,
        )

    def _build_contract_record(
        self,
        current: Dict[str, Any],
        previous: Dict[str, Any] | None,
    ) -> Optional[Dict[str, Any]]:
        strike = self._safe_float(current.get("strike"))
        option_type = str(current.get("option_type") or "").lower()
        expiration = current.get("expiration")
        if strike is None or option_type not in {"call", "put"}:
            return None

        record = {
            "contract_key": self._contract_lookup_key(current),
            "contract_symbol": current.get("contract_symbol"),
            "contract_identity": current.get("contract_identity"),
            "conId": current.get("conId", current.get("con_id")),
            "localSymbol": current.get("localSymbol", current.get("local_symbol")),
            "tradingClass": current.get("tradingClass", current.get("trading_class")),
            "currency": current.get("currency"),
            "multiplier": current.get("multiplier", current.get("contract_multiplier")),
            "right": current.get("right") or ("C" if option_type == "call" else "P"),
            "expiration": expiration,
            "option_type": option_type,
            "strike": strike,
            "bid": self._safe_float(current.get("bid")),
            "ask": self._safe_float(current.get("ask")),
            "mid_price": self._safe_float(current.get("mid_price")),
            "mark_price": self._safe_float(current.get("mark_price")),
            "last_price": self._safe_float(current.get("last_price")),
            "market_price": self._safe_float(current.get("market_price")),
            "open_interest": self._safe_float(current.get("open_interest")),
            "open_interest_source": current.get("open_interest_source"),
            "open_interest_as_of": current.get("open_interest_as_of"),
            "open_interest_as_of_status": current.get("open_interest_as_of_status"),
            "open_interest_as_of_source": current.get("open_interest_as_of_source"),
            "open_interest_observed_at": current.get("open_interest_observed_at"),
            "open_interest_age_days": self._safe_float(current.get("open_interest_age_days")),
            "open_interest_age_trading_days": self._safe_float(current.get("open_interest_age_trading_days")),
            "open_interest_age_severity": current.get("open_interest_age_severity"),
            "volume": self._safe_float(current.get("volume")),
            "implied_volatility": self._safe_float(current.get("implied_volatility")),
            "delta": self._safe_float(current.get("delta")),
            "gamma": self._safe_float(current.get("gamma")),
            "theta": self._safe_float(current.get("theta")),
            "vega": self._safe_float(current.get("vega")),
            "rho": self._safe_float(current.get("rho")),
            "market_data_type": current.get("market_data_type"),
            "outside_rth": current.get("outside_rth"),
            "data_source": current.get("data_source") or current.get("option_chain_source"),
            "option_chain_source": current.get("option_chain_source"),
            "source_timestamp": current.get("source_timestamp"),
            "observed_at": current.get("observed_at") or current.get("quote_observed_at"),
            "quote_observed_at": current.get("quote_observed_at") or current.get("observed_at"),
            "exchange": current.get("exchange") or current.get("primaryExchange"),
            "primaryExchange": current.get("primaryExchange"),
            "bid_exchange": current.get("bid_exchange"),
            "ask_exchange": current.get("ask_exchange"),
            "last_exchange": current.get("last_exchange"),
            "quote_condition": current.get("quote_condition"),
            "quote_condition_source": current.get("quote_condition_source"),
            "quote_condition_available": current.get("quote_condition_available"),
            "quote_condition_status": current.get("quote_condition_status"),
            "quote_provenance": current.get("quote_provenance"),
            "quote_quality_warnings": list(current.get("quote_quality_warnings") or []),
            "data_quality": current.get("data_quality"),
            "greeks_source": current.get("greeks_source"),
            "warnings": list(current.get("warnings") or []),
        }

        allow_oi_comparison = self._oi_comparison_allowed(current, previous)
        self._attach_change_fields(record, previous, allow_oi_comparison=allow_oi_comparison)
        record["volume_oi_ratio"] = self._ratio(record.get("volume"), record.get("open_interest"))
        record["flow_score"] = self._flow_score(record)
        record["flow_classification"] = self._classify_flow(
            record,
            previous is not None and allow_oi_comparison,
        )
        record["flow_notes"] = self._build_flow_notes(
            record,
            previous is not None and allow_oi_comparison,
        )
        if not allow_oi_comparison and previous is not None:
            record["flow_notes"].append(
                "OI comparison withheld because both observations lack verified saved OI history."
            )
        return record

    @staticmethod
    def _oi_comparison_allowed(
        current: Dict[str, Any],
        previous: Dict[str, Any] | None,
    ) -> bool:
        """Require verified saved OI dates on both sides of a comparison."""
        if not isinstance(previous, dict):
            return False
        if not is_verified_saved_open_interest(current):
            return False
        if not is_verified_saved_open_interest(previous):
            return False
        current_date = str(current.get("open_interest_as_of") or "")[:10]
        previous_date = str(previous.get("open_interest_as_of") or "")[:10]
        return bool(current_date and previous_date and current_date > previous_date)

    def _attach_change_fields(
        self,
        record: Dict[str, Any],
        previous: Dict[str, Any] | None,
        *,
        allow_oi_comparison: bool = True,
    ) -> None:
        previous = previous or {}
        previous_oi = (
            self._safe_float(previous.get("open_interest"))
            if allow_oi_comparison else None
        )
        previous_market_price = self._safe_float(previous.get("market_price"))
        previous_iv = self._safe_float(previous.get("implied_volatility"))
        previous_delta = self._safe_float(previous.get("delta"))
        previous_gamma = self._safe_float(previous.get("gamma"))
        previous_theta = self._safe_float(previous.get("theta"))
        previous_vega = self._safe_float(previous.get("vega"))

        record["previous_open_interest"] = previous_oi
        record["oi_change"] = self._change(record.get("open_interest"), previous_oi)
        record["oi_change_ratio"] = self._ratio(record.get("oi_change"), previous_oi)
        if previous_oi == 0 and (record.get("open_interest") or 0) > 0:
            record["oi_change_ratio"] = 1.0

        record["previous_market_price"] = previous_market_price
        record["market_price_change"] = self._change(record.get("market_price"), previous_market_price)
        record["previous_implied_volatility"] = previous_iv
        record["iv_change"] = self._change(record.get("implied_volatility"), previous_iv)
        record["previous_delta"] = previous_delta
        record["delta_change"] = self._change(record.get("delta"), previous_delta)
        record["previous_gamma"] = previous_gamma
        record["gamma_change"] = self._change(record.get("gamma"), previous_gamma)
        record["previous_theta"] = previous_theta
        record["theta_change"] = self._change(record.get("theta"), previous_theta)
        record["previous_vega"] = previous_vega
        record["vega_change"] = self._change(record.get("vega"), previous_vega)

        volume = record.get("volume")
        oi_change = record.get("oi_change")
        record["opening_ratio_estimate"] = (
            round(oi_change / volume, 4)
            if volume is not None and volume > 0 and oi_change is not None
            else None
        )

    def _classify_flow(self, record: Dict[str, Any], has_previous: bool) -> str:
        if not has_previous:
            return "no_prior_contract"

        oi_change = record.get("oi_change")
        oi_change_ratio = record.get("oi_change_ratio")
        volume = record.get("volume") or 0.0
        if oi_change is None or oi_change_ratio is None:
            return "unavailable"

        opening_ratio = record.get("opening_ratio_estimate")
        if oi_change >= self.MIN_OI_CHANGE and oi_change_ratio >= self.MIN_OI_CHANGE_RATIO:
            if (
                volume >= self.MIN_VOLUME
                and opening_ratio is not None
                and opening_ratio >= self.OPENING_VOLUME_CONFIRMATION
            ):
                return "opening_build"
            return "oi_build"

        if oi_change <= -self.MIN_OI_CHANGE and abs(oi_change_ratio) >= self.MIN_OI_CHANGE_RATIO:
            return "closing_flow" if volume >= self.MIN_VOLUME else "oi_unwind"

        volume_oi_ratio = record.get("volume_oi_ratio")
        if volume >= self.MIN_VOLUME and volume_oi_ratio is not None and volume_oi_ratio >= self.HIGH_VOLUME_OI_RATIO:
            return "high_volume_existing_oi"

        return "unchanged"

    def _build_flow_notes(self, record: Dict[str, Any], has_previous: bool) -> List[str]:
        notes: List[str] = []
        if not has_previous:
            notes.append("No previous matching contract; OI delta unavailable.")
        if record.get("market_data_type") in (2, 3, 4):
            notes.append("IBKR market data is frozen or delayed; use for planning, not live execution.")
        if record.get("outside_rth"):
            notes.append("Contract was observed outside regular trading hours.")
        if record.get("open_interest") is None:
            notes.append("Current open interest missing.")
        if record.get("delta") is None:
            notes.append("Delta missing; directional score uses a conservative fallback.")
        return notes

    def _build_summary(
        self,
        *,
        records: List[Dict[str, Any]],
        market_context: Dict[str, Any],
        execution_quality: Dict[str, Any],
        previous_snapshot: Dict[str, Any] | None,
    ) -> Dict[str, Any]:
        comparable = [record for record in records if record.get("previous_open_interest") is not None]
        opening = [r for r in records if r.get("flow_classification") in {"opening_build", "oi_build"}]
        closing = [r for r in records if r.get("flow_classification") in {"closing_flow", "oi_unwind"}]
        material_flow = opening + closing
        volume_supported_flow = [
            r for r in material_flow if (r.get("volume") is not None and float(r.get("volume") or 0.0) > 0.0)
        ]

        call_opening = [r for r in opening if r.get("option_type") == "call"]
        put_opening = [r for r in opening if r.get("option_type") == "put"]
        call_closing = [r for r in closing if r.get("option_type") == "call"]
        put_closing = [r for r in closing if r.get("option_type") == "put"]

        bullish_score = self._sum_flow_score(call_opening) + self._sum_flow_score(put_closing) * 0.5
        bearish_score = self._sum_flow_score(put_opening) + self._sum_flow_score(call_closing) * 0.5
        directional = self._directional_bias(
            bullish_score,
            bearish_score,
            comparable,
            volume_supported_flow=volume_supported_flow,
            material_flow=material_flow,
            market_context=market_context,
        )
        warnings = self._summary_warnings(records, market_context, execution_quality, previous_snapshot)

        return {
            "status": "available" if records else "empty",
            "comparison_available": bool(comparable),
            "total_contracts": len(records),
            "comparable_contracts": len(comparable),
            "expirations": sorted({r.get("expiration") for r in records if r.get("expiration")}),
            "call_opening_build_count": len(call_opening),
            "put_opening_build_count": len(put_opening),
            "call_closing_flow_count": len(call_closing),
            "put_closing_flow_count": len(put_closing),
            "volume_supported_flow_count": len(volume_supported_flow),
            "bullish_flow_score": round(bullish_score, 4),
            "bearish_flow_score": round(bearish_score, 4),
            "net_flow_score": round(bullish_score - bearish_score, 4),
            "directional_bias": directional["bias"],
            "confidence": directional["confidence"],
            "confidence_reason": directional["reason"],
            "top_call_builds": self._top_records(call_opening),
            "top_put_builds": self._top_records(put_opening),
            "top_call_unwinds": self._top_records(call_closing),
            "top_put_unwinds": self._top_records(put_closing),
            "warnings": warnings,
            "interpretation_notes": [
                "Open-interest changes are confirmed only after OI refreshes; same-day volume alone is not proof of new opening.",
                "A call or put OI build can be bought or sold premium, so directional bias is tentative unless price, IV, and broader setup agree.",
            ],
        }

    def _directional_bias(
        self,
        bullish_score: float,
        bearish_score: float,
        comparable: List[Dict[str, Any]],
        *,
        volume_supported_flow: List[Dict[str, Any]],
        material_flow: List[Dict[str, Any]],
        market_context: Dict[str, Any],
    ) -> Dict[str, str]:
        if not comparable:
            return {
                "bias": "insufficient_history",
                "confidence": "none",
                "reason": "No previous matching contract OI is available.",
            }

        total = bullish_score + bearish_score
        if total <= 0:
            return {
                "bias": "neutral",
                "confidence": "low",
                "reason": "No material OI build or unwind was detected.",
            }

        net = bullish_score - bearish_score
        threshold = max(50.0, total * 0.20)
        if abs(net) < threshold:
            return {
                "bias": "neutral",
                "confidence": "low",
                "reason": "Bullish and bearish option-flow scores are close.",
            }

        ratio = max(bullish_score, bearish_score) / max(min(bullish_score, bearish_score), 1.0)
        confidence = "medium" if ratio >= 2.0 else "low"
        session_type = str(market_context.get("session_type") or "").lower()
        if material_flow and not volume_supported_flow:
            confidence = "low"
            reason = (
                "Material OI changes lack same-snapshot volume support; directional bias is tentative."
            )
        elif session_type and session_type not in {"primary", "regular", "rth", "live_ready"}:
            confidence = "low"
            reason = "Flow was observed outside regular trading hours; directional bias is planning-only."
        else:
            reason = (
                "Call builds and/or put unwinds dominate."
                if net > 0
                else "Put builds and/or call unwinds dominate."
            )
        return {
            "bias": "bullish" if net > 0 else "bearish",
            "confidence": confidence,
            "reason": reason,
        }

    def _summary_warnings(
        self,
        records: List[Dict[str, Any]],
        market_context: Dict[str, Any],
        execution_quality: Dict[str, Any],
        previous_snapshot: Dict[str, Any] | None,
    ) -> List[str]:
        warnings: List[str] = []
        if previous_snapshot is None:
            warnings.append("No previous snapshot was available; this run starts the flow history baseline.")

        session_type = str(market_context.get("session_type") or "").lower()
        if session_type and session_type not in {"primary", "regular", "rth", "live_ready"}:
            warnings.append(f"Session type is {market_context.get('session_type')}; treat flow as planning-only.")

        option_status = str(execution_quality.get("option_data_status") or "").lower()
        if option_status in {"delayed", "critical", "quote_only", "unavailable", "mark_only", "wide_spread"}:
            warnings.append(f"Option data status is {option_status}; do not use flow history as an execution trigger.")

        market_data_types = {record.get("market_data_type") for record in records if record.get("market_data_type") is not None}
        if market_data_types.intersection({2, 3, 4, "2", "3", "4"}):
            warnings.append("Some contracts use frozen or delayed IBKR market data.")
        if any(record.get("outside_rth") for record in records):
            warnings.append("Some contracts were observed outside regular trading hours.")

        if records and not any(record.get("open_interest") is not None for record in records):
            warnings.append("All contracts are missing open interest.")
        material_flow = [
            record
            for record in records
            if record.get("flow_classification") in {"opening_build", "oi_build", "closing_flow", "oi_unwind"}
        ]
        if material_flow and not any((record.get("volume") or 0.0) > 0 for record in material_flow):
            warnings.append("Material OI changes have no same-snapshot volume support.")
        return warnings

    def _top_records(self, records: List[Dict[str, Any]], limit: int = 5) -> List[Dict[str, Any]]:
        ranked = sorted(records, key=lambda item: abs(item.get("flow_score") or 0.0), reverse=True)
        summary = []
        for record in ranked[:limit]:
            summary.append(
                {
                    "expiration": record.get("expiration"),
                    "option_type": record.get("option_type"),
                    "strike": record.get("strike"),
                    "classification": record.get("flow_classification"),
                    "open_interest": record.get("open_interest"),
                    "previous_open_interest": record.get("previous_open_interest"),
                    "oi_change": record.get("oi_change"),
                    "oi_change_ratio": record.get("oi_change_ratio"),
                    "volume": record.get("volume"),
                    "opening_ratio_estimate": record.get("opening_ratio_estimate"),
                    "market_price": record.get("market_price"),
                    "implied_volatility": record.get("implied_volatility"),
                    "delta": record.get("delta"),
                    "flow_score": record.get("flow_score"),
                }
            )
        return summary

    def _flow_score(self, record: Dict[str, Any]) -> float:
        oi_change = record.get("oi_change")
        if oi_change is None:
            return 0.0
        delta = abs(record.get("delta") if record.get("delta") is not None else 0.5)
        market_price = record.get("market_price")
        price_weight = max(float(market_price), 1.0) if market_price is not None else 1.0
        return round(abs(float(oi_change)) * delta * price_weight, 4)

    @staticmethod
    def _sum_flow_score(records: List[Dict[str, Any]]) -> float:
        return sum(float(record.get("flow_score") or 0.0) for record in records)

    def _build_contract_lookup(self, snapshot: Dict[str, Any] | None) -> Dict[str, Dict[str, Any]]:
        lookup: Dict[str, Dict[str, Any]] = {}
        if not isinstance(snapshot, dict):
            return lookup
        for contract in snapshot.get("contracts") or []:
            if not isinstance(contract, dict):
                continue
            lookup[self._contract_lookup_key(contract)] = contract
        return lookup

    def _contract_lookup_key(self, contract: Dict[str, Any]) -> str:
        expiration = contract.get("expiration") or "unknown"
        option_type = str(contract.get("option_type") or "").lower() or "unknown"
        strike = self._safe_float(contract.get("strike"))
        strike_text = f"{strike:.4f}" if strike is not None else "unknown"
        return f"{expiration}::{option_type}::{strike_text}"

    def _write_json(self, path_text: str, payload: Any) -> None:
        path = Path(path_text)
        self.output_manager.ensure_directory_exists(str(path.parent))
        safe_payload = self._json_safe(payload)
        serialized = json.dumps(
            safe_payload,
            indent=2,
            ensure_ascii=False,
            allow_nan=False,
        )
        path.write_text(serialized, encoding="utf-8")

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
    def _change(current_value: Any, previous_value: Any) -> Optional[float]:
        current = OptionFlowHistoryStore._safe_float(current_value)
        previous = OptionFlowHistoryStore._safe_float(previous_value)
        if current is None or previous is None:
            return None
        return round(current - previous, 6)

    @staticmethod
    def _ratio(numerator: Any, denominator: Any) -> Optional[float]:
        top = OptionFlowHistoryStore._safe_float(numerator)
        bottom = OptionFlowHistoryStore._safe_float(denominator)
        if top is None or bottom is None or bottom == 0:
            return None
        return round(top / bottom, 6)
