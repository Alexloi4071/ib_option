"""Module 42: volatility forecast ensemble."""

from __future__ import annotations

import math
from dataclasses import dataclass
from statistics import mean, median
from typing import Any, Dict, Iterable, List, Optional

from calculation_layer.event_volatility_context import build_event_volatility_context
from calculation_layer.volatility_units import decimal_vol, percent_field_to_decimal


def _coerce_float(value: Any) -> Optional[float]:
    try:
        numeric_value = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(numeric_value) or math.isinf(numeric_value):
        return None
    return numeric_value


def _weighted_average(items: Iterable[tuple[float, float]]) -> Optional[float]:
    pairs = [(float(weight), float(value)) for weight, value in items if value is not None and weight > 0]
    if not pairs:
        return None
    total_weight = sum(weight for weight, _ in pairs)
    if total_weight <= 0:
        return None
    return sum(weight * value for weight, value in pairs) / total_weight


@dataclass
class VolatilityForecastResult:
    status: str
    forecast_horizon_days: int
    forecast_volatility: Optional[float]
    forecast_volatility_percent: Optional[float]
    confidence: Optional[str]
    model_name: str
    components: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "status": self.status,
            "forecast_horizon_days": self.forecast_horizon_days,
            "forecast_volatility": (
                round(self.forecast_volatility, 6)
                if self.forecast_volatility is not None else None
            ),
            "forecast_volatility_percent": (
                round(self.forecast_volatility_percent, 2)
                if self.forecast_volatility_percent is not None else None
            ),
            "confidence": self.confidence,
            "model_name": self.model_name,
            "components": self.components,
        }


class VolatilityForecastEnsemble:
    """Combine realized-volatility estimators, IV context, and surface context into one forecast."""

    def __init__(self, forecast_horizon_days: int = 30) -> None:
        self.forecast_horizon_days = forecast_horizon_days

    def forecast(
        self,
        *,
        current_iv: Optional[float] = None,
        module18: Optional[Dict[str, Any]] = None,
        volatility_surface: Optional[Dict[str, Any]] = None,
        surface_context: Optional[Dict[str, Any]] = None,
        module27: Optional[Dict[str, Any]] = None,
        current_price: Optional[float] = None,
        earnings_date: Optional[str] = None,
        valuation_date: Optional[str] = None,
        underlying_type: str = "equity",
        event_volatility: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        module18 = module18 or {}
        estimators = module18.get("realized_volatility_estimators") or module18.get("hv_results") or {}

        realized_inputs: Dict[str, float] = {}
        if isinstance(estimators, dict):
            for estimator_name, payload in estimators.items():
                value = None
                if isinstance(payload, dict):
                    value = decimal_vol(payload.get("historical_volatility"))
                    if value is None:
                        value = percent_field_to_decimal(payload.get("historical_volatility_percent"))
                else:
                    value = decimal_vol(payload)
                if value is not None and value > 0:
                    realized_inputs[str(estimator_name)] = value

        hv_primary = decimal_vol(module18.get("historical_volatility"))
        primary_name = str(module18.get('primary_estimator') or 'close_to_close')
        if hv_primary is not None and hv_primary > 0 and primary_name not in realized_inputs:
            realized_inputs[primary_name] = hv_primary
        realized_values = list(realized_inputs.values())

        realized_anchor = median(realized_values) if realized_values else None
        iv_decimal = decimal_vol(current_iv)

        smile_context = volatility_surface or {}
        curve_regime = str(
            smile_context.get("curve_regime")
            or ((module27 or {}).get("volatility_curve_context") or {}).get("curve_regime")
            or "unavailable"
        ).lower()
        smile_anchor = percent_field_to_decimal(
            smile_context.get("atm_iv_percent")
            if smile_context.get("atm_iv_percent") is not None
            else smile_context.get("atm_iv")
        )

        surface_summary = surface_context or {}
        surface_anchor = decimal_vol(surface_summary.get("atm_surface_iv"))
        if surface_anchor is None:
            surface_anchor = percent_field_to_decimal(surface_summary.get("atm_surface_iv_percent"))
        surface_fit_mode = str(surface_summary.get("fit_mode") or "unavailable").lower()
        surface_warnings = list(surface_summary.get("atm_surface_iv_warnings") or [])
        surface_query_status = str(surface_summary.get("atm_surface_iv_status") or "").lower()
        surface_query_dte = _coerce_float(surface_summary.get("atm_surface_iv_dte"))
        if (
            surface_query_status == "smile_only"
            and surface_query_dte is not None
            and not math.isclose(surface_query_dte, float(self.forecast_horizon_days), abs_tol=1.0)
        ):
            surface_warnings.append("surface_query_maturity_mismatch")
        if surface_query_status in {"unavailable", "extrapolated"} or "term_structure_unavailable_single_expiry" in surface_warnings:
            surface_anchor = None
        if "surface_query_maturity_mismatch" in surface_warnings:
            surface_anchor = None

        module27_context = module27 or {}
        expiry_recommendation = {}
        if isinstance(module27_context.get("strategy_results"), dict):
            strategy_results = module27_context.get("strategy_results") or {}
            for strategy_key in ("long_call", "long_put", "short_call", "short_put"):
                strategy_payload = strategy_results.get(strategy_key) or {}
                rec = strategy_payload.get("recommendation") or {}
                if rec.get("best_expiration"):
                    expiry_recommendation = rec
                    break

        expiry_bias = 0.0
        variance_ratio = _coerce_float((module18.get("iv_hv_comparison") or {}).get("iv_hv_ratio"))
        if variance_ratio is not None:
            if variance_ratio >= 1.2:
                expiry_bias -= 0.01
            elif variance_ratio <= 0.85:
                expiry_bias += 0.01

        # Mean-reversion bias: inverted term structure (near IV > far IV) drifts down.
        if curve_regime == "inverted":
            expiry_bias -= 0.005
        elif curve_regime == "upward_sloping":
            expiry_bias += 0.005

        if surface_anchor is not None and iv_decimal is not None:
            surface_gap = iv_decimal - surface_anchor
            if surface_gap >= 0.04:
                expiry_bias -= 0.006
            elif surface_gap <= -0.04:
                expiry_bias += 0.006
        else:
            surface_gap = None

        event_module = event_volatility or {}
        event_context = event_module.get("event_context") if isinstance(event_module, dict) else None
        if not isinstance(event_context, dict) or not event_context:
            event_context = build_event_volatility_context(
                earnings_date=earnings_date,
                valuation_date=valuation_date,
                days_to_expiration=self.forecast_horizon_days,
                current_iv=iv_decimal,
                atm_iv_percent=smile_context.get("atm_iv_percent"),
                underlying_type=underlying_type,
            )
        event_vol_shift = 0.0
        if event_context.get("passes_through_event"):
            # expected_crush_bias is an additive decimal vol-point shift (e.g. -0.08 = -8 vol pts).
            event_vol_shift = float(event_context.get("expected_crush_bias") or 0.0)

        horizon_weight = max(0.2, min(0.6, self.forecast_horizon_days / 90.0))
        components = {
            'realized_anchor_method': 'median_of_named_estimators_primary_once',
            'realized_estimator_inputs': dict(realized_inputs),
            "realized_anchor": round(realized_anchor, 6) if realized_anchor is not None else None,
            "current_iv": round(iv_decimal, 6) if iv_decimal is not None else None,
            "smile_anchor": round(smile_anchor, 6) if smile_anchor is not None else None,
            "surface_anchor": round(surface_anchor, 6) if surface_anchor is not None else None,
            "surface_fit_mode": surface_fit_mode,
            "surface_query_status": surface_query_status or None,
            "surface_query_dte": surface_query_dte,
            "surface_warnings": surface_warnings,
            "surface_gap": round(surface_gap, 6) if surface_gap is not None else None,
            "variance_ratio": round(variance_ratio, 4) if variance_ratio is not None else None,
            "curve_regime": curve_regime,
            "expiry_bias": round(expiry_bias, 6),
            "event_vol_shift": round(event_vol_shift, 6),
            "expiration_context": expiry_recommendation or None,
            "event_volatility_context": event_context,
            "event_vol_crush_module": event_module if event_module else None,
        }

        # Balance realized anchor (50%) against implied anchors (50% total) to avoid triple-counting IV.
        candidate = _weighted_average(
            [
                (0.50, realized_anchor),
                (0.20, iv_decimal),
                (0.15, smile_anchor),
                (0.15, surface_anchor),
            ]
        )
        if candidate is None:
            return VolatilityForecastResult(
                status="unavailable",
                forecast_horizon_days=self.forecast_horizon_days,
                forecast_volatility=None,
                forecast_volatility_percent=None,
                confidence=None,
                model_name="volatility_forecast_ensemble",
                components=components,
            ).to_dict()

        forecast_vol = max(0.01, float(candidate) * (1.0 + expiry_bias * horizon_weight) + event_vol_shift)

        if realized_values:
            spread = max(realized_values) - min(realized_values)
            confidence_score = max(0.0, 1.0 - min(0.9, spread / max(median(realized_values), 0.0001)))
        else:
            confidence_score = None

        if confidence_score is not None and iv_decimal is not None and realized_anchor is not None:
            blend_gap = abs(iv_decimal - realized_anchor)
            confidence_score = max(0.0, min(1.0, confidence_score - min(0.25, blend_gap * 1.5)))

        if confidence_score is None:
            confidence = None
        elif confidence_score >= 0.75:
            confidence = "High"
        elif confidence_score >= 0.5:
            confidence = "Medium"
        else:
            confidence = "Low"

        result = VolatilityForecastResult(
            status="available",
            forecast_horizon_days=self.forecast_horizon_days,
            forecast_volatility=forecast_vol,
            forecast_volatility_percent=forecast_vol * 100.0,
            confidence=confidence,
            model_name="volatility_forecast_ensemble",
            components=components,
        )
        return result.to_dict()
