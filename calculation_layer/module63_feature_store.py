"""Module 63: recommendation feature-store foundation."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional


FEATURE_SCHEMA_VERSION = "recommendation_feature_v1"


def _copy_dict(value: Any) -> Dict[str, Any]:
    return dict(value) if isinstance(value, dict) else {}


@dataclass
class RecommendationFeatureRecord:
    """Versioned feature record for later outcome labeling and calibration."""

    schema_version: str
    ticker: str
    analysis_timestamp: str
    selected_strategy: Optional[str]
    selected_expiry: Optional[str]
    selected_strike: Optional[float]
    underlying_price: Optional[float]
    features: Dict[str, Any]
    outcome: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "ticker": self.ticker,
            "analysis_timestamp": self.analysis_timestamp,
            "selected_strategy": self.selected_strategy,
            "selected_expiry": self.selected_expiry,
            "selected_strike": self.selected_strike,
            "underlying_price": self.underlying_price,
            "features": self.features,
            "outcome": self.outcome,
        }


class RecommendationFeatureStore:
    """Build and persist versioned recommendation feature records."""

    def build_record(
        self,
        *,
        ticker: str,
        raw_data: Optional[Dict[str, Any]],
        calculation_results: Optional[Dict[str, Any]],
        analysis_timestamp: Optional[str] = None,
    ) -> Dict[str, Any]:
        raw_data = raw_data or {}
        calculation_results = calculation_results or {}
        recommendations = calculation_results.get("strategy_recommendations") or []
        top_recommendation = recommendations[0] if recommendations and isinstance(recommendations[0], dict) else {}
        final_plan = (
            (calculation_results.get("decision_summary") or {}).get("final_trade_plan")
            or calculation_results.get("final_trade_plan")
            or {}
        )
        module22 = calculation_results.get("module22_optimal_strike") or {}
        module27 = calculation_results.get("module27_multi_expiry_comparison") or {}
        module41 = calculation_results.get("module41_volatility_surface") or {}
        module42 = calculation_results.get("module42_volatility_forecast") or {}
        module47 = calculation_results.get("module47_event_vol_crush") or {}

        selected_strategy = top_recommendation.get("strategy_name") or final_plan.get("strategy")
        selected_expiry = final_plan.get("expiration_date") or raw_data.get("expiration_date")
        selected_strike = self._safe_float(
            final_plan.get("strike", top_recommendation.get("suggested_strike"))
        )
        underlying_price = self._safe_float(raw_data.get("current_price"))

        record = RecommendationFeatureRecord(
            schema_version=FEATURE_SCHEMA_VERSION,
            ticker=str(raw_data.get("ticker") or ticker),
            analysis_timestamp=analysis_timestamp or datetime.now().isoformat(),
            selected_strategy=selected_strategy,
            selected_expiry=selected_expiry,
            selected_strike=selected_strike,
            underlying_price=underlying_price,
            features={
                "market_context": {
                    "current_price": underlying_price,
                    "expiration_date": raw_data.get("expiration_date"),
                    "days_to_expiration": self._safe_float(raw_data.get("days_to_expiration")),
                    "implied_volatility": self._safe_float(raw_data.get("implied_volatility")),
                    "session_type": raw_data.get("session_type") or module22.get("session_type"),
                },
                "final_recommendation": {
                    "strategy": selected_strategy,
                    "confidence": top_recommendation.get("confidence"),
                    "heuristic_confidence": (
                        top_recommendation.get("heuristic_confidence")
                        or top_recommendation.get("confidence")
                    ),
                    "raw_confidence_probability": self._safe_float(
                        top_recommendation.get("raw_confidence_probability")
                    ),
                    "calibrated_probability": self._safe_float(
                        top_recommendation.get("calibrated_probability")
                    ),
                    "calibration_status": top_recommendation.get("calibration_status"),
                    "calibration_source": top_recommendation.get("calibration_source"),
                    "calibration_sample_count": top_recommendation.get("calibration_sample_count"),
                    "calibration_confidence_interval": top_recommendation.get(
                        "calibration_confidence_interval"
                    ),
                    "direction": top_recommendation.get("direction"),
                    "thesis_type": top_recommendation.get("thesis_type"),
                    "rule_source_ids": list(top_recommendation.get("rule_source_ids") or []),
                    "rule_source_metadata": list(top_recommendation.get("rule_source_metadata") or [])[:6],
                    "execution_gate_status": top_recommendation.get("execution_gate_status"),
                    "reasoning": list(top_recommendation.get("reasoning") or [])[:8],
                },
                "module22": self._summarize_module22(module22),
                "module27": self._summarize_module27(module27),
                "module41_surface": _copy_dict(module41),
                "module42_forecast": _copy_dict(module42),
                "module47_event_vol": _copy_dict(module47),
                "execution_quality_context": _copy_dict(
                    calculation_results.get("execution_quality_context")
                    or top_recommendation.get("execution_quality_context")
                ),
            },
            outcome=self.empty_outcome_template(),
        )
        return record.to_dict()

    @staticmethod
    def empty_outcome_template() -> Dict[str, Any]:
        return {
            "status": "unlabeled",
            "label_timestamp": None,
            "label_method": None,
            "label_confidence": None,
            "horizon_trading_days": None,
            "outcome_end_timestamp": None,
            "entry_price": None,
            "exit_price": None,
            "entry_underlying_price": None,
            "exit_underlying_price": None,
            "entry_option_price": None,
            "exit_option_price": None,
            "entry_price_basis": None,
            "exit_price_basis": None,
            "slippage_per_contract": None,
            "commission_per_contract": None,
            "realized_pnl": None,
            "realized_pnl_percent": None,
            "max_adverse_excursion": None,
            "max_favorable_excursion": None,
            "direction_correct": None,
            "strategy_suitable": None,
            "expiry_quality": None,
            "stop_hit": None,
            "target_hit": None,
            "trade_outcome_quality": None,
            "event_window_outcome": {},
            "notes": [],
        }

    def save_record(self, path: str | Path, record: Dict[str, Any]) -> str:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
        return str(target)

    def load_record(self, path: str | Path) -> Dict[str, Any]:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("feature record must be a JSON object")
        if payload.get("schema_version") != FEATURE_SCHEMA_VERSION:
            raise ValueError(f"unsupported feature schema: {payload.get('schema_version')}")
        return payload

    def _summarize_module22(self, module22: Dict[str, Any]) -> Dict[str, Any]:
        summary = {
            "status": module22.get("status"),
            "execution_mode": module22.get("execution_mode"),
            "strategy_scores": {},
        }
        for strategy_key in ("long_call", "long_put", "short_call", "short_put"):
            payload = module22.get(strategy_key) or {}
            top = (payload.get("top_recommendations") or [{}])[0]
            if isinstance(top, dict) and top:
                summary["strategy_scores"][strategy_key] = {
                    "strike": self._safe_float(top.get("strike")),
                    "composite_score": self._safe_float(top.get("composite_score")),
                    "liquidity_score": self._safe_float(top.get("liquidity_score")),
                    "expected_value_score": self._safe_float(top.get("expected_value_score")),
                    "expected_value_per_contract": self._safe_float(top.get("expected_value_per_contract")),
                    "surface_context": top.get("surface_context"),
                    "event_volatility_context": _copy_dict(top.get("event_volatility_context")),
                    "expected_value_regime_context": _copy_dict(top.get("expected_value_regime_context")),
                }
        return summary

    @staticmethod
    def _summarize_module27(module27: Dict[str, Any]) -> Dict[str, Any]:
        strategy_results = module27.get("strategy_results") or {}
        summary = {
            "status": module27.get("status"),
            "recommendations": {},
        }
        if isinstance(strategy_results, dict):
            for strategy_key, payload in strategy_results.items():
                if not isinstance(payload, dict):
                    continue
                rec = payload.get("recommendation") or {}
                if isinstance(rec, dict):
                    summary["recommendations"][strategy_key] = {
                        "best_expiration": rec.get("best_expiration"),
                        "score": rec.get("score"),
                        "curve_regime": rec.get("curve_regime"),
                        "event_volatility_context": _copy_dict(rec.get("event_volatility_context")),
                    }
        return summary

    @staticmethod
    def _safe_float(value: Any) -> Optional[float]:
        if value in (None, ""):
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None
