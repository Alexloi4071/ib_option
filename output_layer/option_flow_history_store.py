from __future__ import annotations

import json
import logging
import math
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

from output_layer.output_manager import OutputPathManager, write_text_atomic
from calculation_layer.ibkr_quote_quality import assess_ibkr_quote, is_verified_saved_open_interest
from utils.option_contract_terms import resolve_contract_multiplier

logger = logging.getLogger(__name__)
_EASTERN = ZoneInfo("America/New_York")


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
        previous_snapshot_status = 'unavailable'
        if isinstance(previous_snapshot, dict):
            if (
                self._snapshot_is_strictly_earlier(timestamp, previous_snapshot)
                and self._snapshot_ticker_matches(ticker, snapshot, previous_snapshot)
            ):
                previous_snapshot_status = 'verified_earlier'
            else:
                previous_snapshot = None
                previous_snapshot_status = 'not_comparable_or_timestamp_unavailable'
        metadata = snapshot.get("metadata", {}) or {}
        if not isinstance(metadata, dict):
            metadata = {}
        market_context = snapshot.get("market_context", {}) or {}
        if not isinstance(market_context, dict):
            market_context = {}
        contracts = snapshot.get("contracts") or []
        current_contracts: List[Dict[str, Any]] = []
        current_key_counts: Dict[str, int] = {}
        for contract in contracts:
            if not isinstance(contract, dict):
                continue
            normalized_contract = dict(contract)
            if not normalized_contract.get("ticker"):
                normalized_contract["ticker"] = market_context.get("ticker") or ticker
            if not normalized_contract.get("expiration"):
                normalized_contract["expiration"] = (
                    market_context.get("expiration_date") or market_context.get("requested_expiration")
                )
            current_contracts.append(normalized_contract)
            key = self._contract_lookup_key(normalized_contract)
            if key is not None:
                current_key_counts[key] = current_key_counts.get(key, 0) + 1
        previous_lookup = self._build_contract_lookup(previous_snapshot)

        records = []
        for normalized_contract in current_contracts:
            key = self._contract_lookup_key(normalized_contract)
            previous = (
                previous_lookup.get(key)
                if key is not None and current_key_counts.get(key) == 1
                else None
            )
            record = self._build_contract_record(normalized_contract, previous)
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
                "previous_snapshot_status": previous_snapshot_status,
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

        current_identity = current.get('contract_identity') if isinstance(current.get('contract_identity'), dict) else {}
        def first_identity_value(*names: str):
            for source in (current, current_identity):
                for name in names:
                    value = source.get(name)
                    if value is not None and str(value).strip():
                        return value
            return None

        multiplier, multiplier_status = resolve_contract_multiplier(current, current_identity)
        is_adjusted = current.get('is_adjusted', current.get('adjusted', current_identity.get('is_adjusted')))
        deliverable = current.get(
            'deliverable', current.get('deliverables', current_identity.get('deliverable'))
        )
        underlying_shares = self._safe_float(
            current.get('underlying_shares_per_contract', current_identity.get('underlying_shares_per_contract'))
        )
        deliverable_status = current.get('deliverable_status', current_identity.get('deliverable_status'))
        if deliverable_status is None:
            if is_adjusted is True and deliverable is None and underlying_shares is None:
                deliverable_status = 'missing_for_adjusted'
            elif deliverable is not None or underlying_shares is not None:
                deliverable_status = 'present'
            elif is_adjusted is False:
                deliverable_status = 'standard_declared'
            else:
                deliverable_status = 'unknown'
        bid = self._positive_price(current.get('bid'))
        ask = self._positive_price(current.get('ask'))
        bid_size = self._safe_float(current.get('bid_size', current.get('bidSize')))
        ask_size = self._safe_float(current.get('ask_size', current.get('askSize')))
        quote_quality = assess_ibkr_quote(current)
        quote_freshness = quote_quality.get('quote_freshness')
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
            and ask >= bid
            and current.get('bid_ask_estimated') is False
            and str(quote_freshness or '').strip().lower() in {'fresh', 'observed_recent'}
            and str(current.get('quote_freshness') or current.get('freshness') or '').strip().lower()
            in {'fresh', 'observed_recent'}
            and current.get('market_data_type') in (1, '1', 'Live', 'live')
            and not executable_warnings.intersection(quote_quality.get('warnings') or [])
            and bid_size is not None
            and bid_size > 0
            and ask_size is not None
            and ask_size > 0
        )

        record = {
            "contract_key": self._contract_lookup_key(current),
            "contract_symbol": current.get("contract_symbol"),
            "contract_identity": current.get("contract_identity"),
            "identity_status": current.get("identity_status"),
            "conId": first_identity_value("conId", "con_id"),
            "localSymbol": first_identity_value("localSymbol", "local_symbol"),
            "tradingClass": first_identity_value("tradingClass", "trading_class"),
            "currency": first_identity_value("currency"),
            "multiplier": multiplier,
            "multiplier_status": multiplier_status,
            "deliverable": deliverable,
            "deliverable_status": deliverable_status,
            "underlying_shares_per_contract": underlying_shares,
            "is_adjusted": is_adjusted,
            "right": current.get("right") or ("C" if option_type == "call" else "P"),
            "expiration": expiration,
            "option_type": option_type,
            "strike": strike,
            "bid": bid,
            "ask": ask,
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
            "delta_source": current.get("delta_source"),
            "delta_observed_at": current.get("delta_observed_at"),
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
            "long_entry_premium": ask if quote_is_executable else None,
            "long_entry_premium_source": "ask" if quote_is_executable else None,
            "short_entry_premium": bid if quote_is_executable else None,
            "short_entry_premium_source": "bid" if quote_is_executable else None,
            "bid_size": quote_quality.get('bid_size', bid_size),
            "ask_size": quote_quality.get('ask_size', ask_size),
            "quote_freshness": quote_freshness,
            "quote_freshness_reason": quote_quality.get('quote_freshness_reason'),
            "quote_execution_status": current.get('quote_execution_status'),
            "bid_ask_estimated": current.get('bid_ask_estimated'),
            "bid_ask_source": current.get('bid_ask_source'),
            "data_quality": current.get("data_quality"),
            "greeks_source": current.get("greeks_source"),
            "warnings": list(current.get("warnings") or []),
        }

        allow_oi_comparison = (
            self._oi_comparison_allowed(current, previous)
            and self._contract_terms_compatible(current, previous)
        )
        self._attach_change_fields(record, previous, allow_oi_comparison=allow_oi_comparison)
        record["volume_oi_ratio"] = self._ratio(record.get("volume"), record.get("open_interest"))
        record["flow_score"] = self._flow_score(record)
        record["flow_classification"] = self._classify_flow(
            record,
            previous is not None,
        )
        record["flow_notes"] = self._build_flow_notes(
            record,
            previous is not None,
        )
        if not allow_oi_comparison and previous is not None:
            record["flow_notes"].append(
                "OI comparison withheld because contract identity, terms, or verified saved OI history did not match."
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
            notes.append("Delta missing; flow score is unavailable and excluded from directional scoring.")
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

        bullish_score = self._combine_flow_scores(
            self._sum_flow_score(call_opening),
            self._sum_flow_score(put_closing),
            secondary_weight=0.5,
        )
        bearish_score = self._combine_flow_scores(
            self._sum_flow_score(put_opening),
            self._sum_flow_score(call_closing),
            secondary_weight=0.5,
        )
        unscored_material_flow = [record for record in material_flow if record.get("flow_score") is None]
        directional = self._directional_bias(
            bullish_score,
            bearish_score,
            comparable,
            volume_supported_flow=volume_supported_flow,
            material_flow=material_flow,
            unscored_material_flow=unscored_material_flow,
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
            "bullish_flow_score": self._round_or_none(bullish_score, 4),
            "bearish_flow_score": self._round_or_none(bearish_score, 4),
            "net_flow_score": self._round_or_none(
                bullish_score - bearish_score
                if bullish_score is not None and bearish_score is not None
                else None,
                4,
            ),
            "directional_status": "unavailable" if directional["bias"] is None else "available",
            "unscored_material_flow_count": len(unscored_material_flow),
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
        unscored_material_flow: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        if not comparable:
            return {
                "bias": "insufficient_history",
                "confidence": "none",
                "reason": "No previous matching contract OI is available.",
            }

        if unscored_material_flow:
            return {
                "bias": None,
                "confidence": None,
                "reason": "Delta is unavailable for one or more material OI flows; directional assessment is unavailable.",
            }

        if bullish_score is None or bearish_score is None:
            return {
                "bias": None,
                "confidence": None,
                "reason": "No contract has a complete OI-change and Delta score.",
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

    def _flow_score(self, record: Dict[str, Any]) -> Optional[float]:
        oi_change = record.get("oi_change")
        delta = record.get("delta")
        if oi_change is None or delta is None:
            return None
        delta = abs(delta)
        market_price = record.get("market_price")
        price_weight = max(float(market_price), 1.0) if market_price is not None else 1.0
        return round(abs(float(oi_change)) * delta * price_weight, 4)

    @staticmethod
    def _sum_flow_score(records: List[Dict[str, Any]]) -> Optional[float]:
        if not records:
            return 0.0
        scores = [
            float(record["flow_score"])
            for record in records
            if record.get("flow_score") is not None
        ]
        return sum(scores) if scores else None

    @staticmethod
    def _combine_flow_scores(
        primary: Optional[float],
        secondary: Optional[float],
        *,
        secondary_weight: float,
    ) -> Optional[float]:
        if primary is None and secondary is None:
            return None
        return (primary or 0.0) + (secondary or 0.0) * secondary_weight

    def _build_contract_lookup(self, snapshot: Dict[str, Any] | None) -> Dict[str, Dict[str, Any]]:
        lookup: Dict[str, Dict[str, Any]] = {}
        duplicates: set[str] = set()
        if not isinstance(snapshot, dict):
            return lookup
        metadata = snapshot.get("metadata") or {}
        market_context = snapshot.get("market_context") or {}
        if not isinstance(metadata, dict):
            metadata = {}
        if not isinstance(market_context, dict):
            market_context = {}
        ticker = market_context.get("ticker") or metadata.get("ticker")
        expiration = market_context.get("expiration_date") or market_context.get("requested_expiration")
        for contract in snapshot.get("contracts") or []:
            if not isinstance(contract, dict):
                continue
            normalized_contract = dict(contract)
            if not normalized_contract.get("ticker"):
                normalized_contract["ticker"] = ticker
            if not normalized_contract.get("expiration"):
                normalized_contract["expiration"] = expiration
            key = self._contract_lookup_key(normalized_contract)
            if key is not None:
                if key in lookup:
                    duplicates.add(key)
                lookup[key] = normalized_contract
        return {key: contract for key, contract in lookup.items() if key not in duplicates}

    @staticmethod
    def _contract_lookup_key(contract: Dict[str, Any]) -> str | None:
        """Build an identity-aware key without merging adjusted contracts."""
        nested = contract.get("contract_identity")
        nested = nested if isinstance(nested, dict) else {}

        def first(*names):
            for source in (contract, nested):
                for name in names:
                    value = source.get(name)
                    if value is not None and str(value).strip():
                        return value
            return None

        expiration = first("expiration", "expiry") or "unknown"
        option_type = str(first("option_type", "right") or "unknown").lower()
        strike = OptionFlowHistoryStore._safe_float(first("strike"))
        multiplier, multiplier_status = resolve_contract_multiplier(contract, nested)
        is_adjusted = first("is_adjusted", "adjusted")
        deliverable = first("deliverable", "deliverables", "underlying_deliverable")
        underlying_shares = first("underlying_shares_per_contract")
        if (
            multiplier_status != "valid"
            or not isinstance(is_adjusted, bool)
            or (is_adjusted is True and deliverable is None and underlying_shares is None)
            or expiration == "unknown"
            or option_type not in {"call", "put", "c", "p"}
            or strike is None
        ):
            return None

        con_id = first("conId", "con_id")
        local_symbol = first("localSymbol", "local_symbol", "contract_symbol")
        if con_id is not None:
            return f"conId::{con_id}"
        if local_symbol is not None:
            return f"localSymbol::{local_symbol}"

        trading_class = first("tradingClass", "trading_class")
        currency = first("currency")
        ticker = first("ticker", "symbol")
        legacy_key = contract.get("contract_key")
        if (
            not all((ticker, trading_class, currency, multiplier is not None, is_adjusted is not None))
            or (is_adjusted is True and deliverable is None and underlying_shares is None)
        ):
            return str(legacy_key) if legacy_key and contract.get('identity_status') == 'legacy_verified' else None
        if expiration == "unknown" or option_type not in {"call", "put", "c", "p"} or strike is None:
            return None
        strike_text = f"{strike:.4f}" if strike is not None else "unknown"
        terms = (
            expiration,
            ticker,
            option_type,
            strike_text,
            trading_class,
            currency,
            multiplier,
            is_adjusted,
            first("deliverable_status") or "unknown",
            deliverable or underlying_shares or "unknown",
        )
        return "terms::" + "::".join(str(item) for item in terms)

    @staticmethod
    def _contract_terms_compatible(current: Dict[str, Any], previous: Dict[str, Any] | None) -> bool:
        if not isinstance(previous, dict):
            return False
        current_key = OptionFlowHistoryStore._contract_lookup_key(current)
        previous_key = OptionFlowHistoryStore._contract_lookup_key(previous)
        if current_key is None or current_key != previous_key:
            return False
        current_identity = current.get('contract_identity') if isinstance(current.get('contract_identity'), dict) else {}
        previous_identity = previous.get('contract_identity') if isinstance(previous.get('contract_identity'), dict) else {}
        aliases = (
            ('expiration', 'expiry'), ('right', 'option_type'), ('strike',),
            ('ticker', 'symbol'),
            ('multiplier', 'contract_multiplier'), ('currency',),
            ('tradingClass', 'trading_class'), ('is_adjusted', 'adjusted'),
            ('deliverable_status',),
            ('deliverable', 'deliverables', 'underlying_deliverable'),
            ('underlying_shares_per_contract',),
        )
        for names in aliases:
            left = next((source.get(name) for source in (current, current_identity) for name in names if source.get(name) is not None), None)
            right = next((source.get(name) for source in (previous, previous_identity) for name in names if source.get(name) is not None), None)
            if left is not None and right is not None and str(left) != str(right):
                return False
        return True

    @staticmethod
    def _timestamp_order_key(value: Any) -> datetime | None:
        if value is None:
            return None
        text = str(value).strip()
        try:
            parsed = datetime.strptime(text, '%Y%m%d_%H%M%S')
        except ValueError:
            try:
                parsed = datetime.fromisoformat(text.replace('Z', '+00:00'))
            except ValueError:
                return None
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=_EASTERN)
        return parsed.astimezone(ZoneInfo('UTC'))

    @staticmethod
    def _snapshot_ticker_matches(
        ticker: str,
        current_snapshot: Dict[str, Any],
        previous_snapshot: Dict[str, Any],
    ) -> bool:
        def snapshot_ticker(snapshot: Dict[str, Any]) -> str:
            metadata = snapshot.get("metadata") or {}
            market_context = snapshot.get("market_context") or {}
            if not isinstance(metadata, dict):
                metadata = {}
            if not isinstance(market_context, dict):
                market_context = {}
            values = {
                str(value).strip().upper()
                for value in (market_context.get("ticker"), metadata.get("ticker"))
                if value is not None and str(value).strip()
            }
            return next(iter(values)) if len(values) == 1 else ""

        expected = str(ticker or "").strip().upper()
        current_ticker = snapshot_ticker(current_snapshot)
        previous_ticker = snapshot_ticker(previous_snapshot)
        current_context = current_snapshot.get("market_context") or {}
        previous_context = previous_snapshot.get("market_context") or {}
        if not isinstance(current_context, dict):
            current_context = {}
        if not isinstance(previous_context, dict):
            previous_context = {}
        def snapshot_expiry(context: Dict[str, Any]) -> str:
            values = {
                str(value).strip()
                for value in (
                    context.get("expiration_date"),
                    context.get("requested_expiration"),
                )
                if value is not None and str(value).strip()
            }
            return next(iter(values)) if len(values) == 1 else ""

        current_expiry = snapshot_expiry(current_context)
        previous_expiry = snapshot_expiry(previous_context)
        return bool(
            expected
            and current_ticker == expected
            and previous_ticker == expected
            and current_expiry
            and current_expiry == previous_expiry
        )

    @classmethod
    def _positive_price(cls, value: Any) -> Optional[float]:
        number = cls._safe_float(value)
        return number if number is not None and number > 0 else None

    @classmethod
    def _snapshot_is_strictly_earlier(cls, current_timestamp: Any, previous_snapshot: Dict[str, Any]) -> bool:
        previous_metadata = previous_snapshot.get('metadata') or {}
        if not isinstance(previous_metadata, dict):
            return False
        previous_timestamp = (
            previous_metadata.get('snapshot_timestamp')
            or previous_metadata.get('report_timestamp')
            or previous_metadata.get('generated_at')
        )
        current_key = cls._timestamp_order_key(current_timestamp)
        previous_key = cls._timestamp_order_key(previous_timestamp)
        return current_key is not None and previous_key is not None and previous_key < current_key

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
    def _round_or_none(value: Any, digits: int) -> Optional[float]:
        number = OptionFlowHistoryStore._safe_float(value)
        return round(number, digits) if number is not None else None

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
