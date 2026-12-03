"""Unified expected value engine for option trade evaluation."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, List, Optional
from utils.option_contract_terms import resolve_contract_multiplier


@dataclass
class ScenarioPoint:
    z_score: float
    probability: float
    terminal_price: float
    intrinsic_value_per_share: float
    payoff_per_share: float

    def to_dict(self) -> Dict[str, float]:
        return {
            "z_score": round(self.z_score, 4),
            "probability": round(self.probability, 6),
            "terminal_price": round(self.terminal_price, 4),
            "intrinsic_value_per_share": round(self.intrinsic_value_per_share, 4),
            "payoff_per_share": round(self.payoff_per_share, 4),
        }


class ExpectedValueEngine:
    """Evaluate option value using a regime-conditioned scenario simulation."""

    # ``days_to_expiration`` in the option workflows is derived from the
    # expiration date, so it is a calendar-day count.  Keep the EV horizon on
    # the same basis as the option pricing inputs instead of treating calendar
    # days as trading days.
    CALENDAR_DAYS_PER_YEAR = 365.0
    TRADING_DAYS_PER_YEAR = 252.0
    SCENARIO_Z_LIMIT = 6.0
    SCENARIO_Z_STEP = 0.1

    def __init__(self, contract_multiplier: int | None = None) -> None:
        self.contract_multiplier = contract_multiplier

    @staticmethod
    def _clamp(value: float, low: float, high: float) -> float:
        return max(low, min(high, value))

    @staticmethod
    def _normal_pdf(x: float) -> float:
        return math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)

    def _build_z_points(self) -> List[float]:
        count = int(round(self.SCENARIO_Z_LIMIT / self.SCENARIO_Z_STEP))
        return [
            round(index * self.SCENARIO_Z_STEP, 10)
            for index in range(-count, count + 1)
        ]

    def _direction_sign(self, direction_bias: str) -> int:
        bias = str(direction_bias or "neutral").lower()
        if bias == "bullish":
            return 1
        if bias == "bearish":
            return -1
        return 0

    def _direction_strength(self, direction_strength: Optional[float]) -> float:
        if direction_strength is None:
            return 0.35
        try:
            return self._clamp(float(direction_strength), 0.0, 1.0)
        except (TypeError, ValueError):
            return 0.35

    @staticmethod
    def _coerce_optional_float(value: Any) -> Optional[float]:
        if value is None:
            return None
        try:
            result = float(value)
        except (TypeError, ValueError):
            return None
        if math.isnan(result) or math.isinf(result):
            return None
        return result

    def _weighted_percentile(self, values: List[float], probabilities: List[float], percentile: float) -> float:
        if not values or not probabilities:
            return 0.0
        ordered = sorted(zip(values, probabilities), key=lambda item: item[0])
        threshold = self._clamp(percentile, 0.0, 1.0)
        cumulative = 0.0
        for value, probability in ordered:
            cumulative += max(0.0, probability)
            if cumulative >= threshold:
                return value
        return ordered[-1][0]

    def _build_regime_context(
        self,
        *,
        strategy_type: str,
        premium: float,
        iv_hv_ratio: Optional[float],
        surface_dislocation_percent_points: Optional[float],
        event_volatility_context: Optional[Dict[str, Any]],
        volatility_forecast: Optional[Dict[str, Any]],
        term_structure_context: Optional[Dict[str, Any]],
    ) -> Dict[str, Any]:
        side = "long" if str(strategy_type).lower().startswith("long") else "short"
        iv_hv = self._coerce_optional_float(iv_hv_ratio)

        if iv_hv is None and isinstance(volatility_forecast, dict):
            components = volatility_forecast.get("components") or {}
            iv_hv = self._coerce_optional_float(components.get("variance_ratio"))

        volatility_regime = "unknown"
        variance_premium_adjustment = 0.0
        vol_multiplier = 1.0
        if iv_hv is not None:
            if iv_hv >= 1.25:
                volatility_regime = "rich_iv"
                vol_multiplier += 0.08
                variance_premium_adjustment = premium * (0.06 if side == "short" else -0.05)
            elif iv_hv <= 0.85:
                volatility_regime = "cheap_iv"
                vol_multiplier -= 0.06
                variance_premium_adjustment = premium * (0.06 if side == "long" else -0.05)
            else:
                volatility_regime = "balanced_iv"

        surface_dislocation = self._coerce_optional_float(surface_dislocation_percent_points)
        surface_adjustment = 0.0
        surface_regime = "unavailable"
        if surface_dislocation is not None:
            magnitude = min(abs(surface_dislocation) / 10.0, 0.40)
            surface_is_rich = surface_dislocation > 0
            surface_regime = "rich_to_surface" if surface_is_rich else "cheap_to_surface"
            if side == "long":
                surface_adjustment = premium * magnitude * (-1.0 if surface_is_rich else 1.0)
            else:
                surface_adjustment = premium * magnitude * (1.0 if surface_is_rich else -1.0)

        event_context = event_volatility_context or {}
        event_adjustment = 0.0
        event_regime = "none"
        event_expected_crush_bias = self._coerce_optional_float(event_context.get("expected_crush_bias")) or 0.0
        if event_context.get("passes_through_event"):
            event_regime = str(event_context.get("vol_crush_risk") or "event")
            crush_magnitude = abs(event_expected_crush_bias)
            if event_regime == "extreme":
                crush_magnitude = max(crush_magnitude, 0.10)
            elif event_regime == "high":
                crush_magnitude = max(crush_magnitude, 0.07)
            elif event_regime == "medium":
                crush_magnitude = max(crush_magnitude, 0.045)
            elif event_regime == "moderate":
                crush_magnitude = max(crush_magnitude, 0.025)

            if side == "long":
                event_adjustment = -premium * min(crush_magnitude * 3.00, 0.45)
            else:
                event_adjustment = premium * min(crush_magnitude * 0.70, 0.12)
            if side == "long":
                vol_multiplier += min(crush_magnitude * 0.55, 0.08)
            else:
                vol_multiplier += min(crush_magnitude * 1.20, 0.14)

        curve_regime = "unknown"
        if isinstance(term_structure_context, dict):
            curve_regime = str(
                term_structure_context.get("curve_regime")
                or term_structure_context.get("term_structure_label")
                or "unknown"
            )
            curve_lower = curve_regime.lower()
            if "backward" in curve_lower:
                vol_multiplier += 0.05
            elif "contango" in curve_lower:
                vol_multiplier -= 0.03
        elif isinstance(volatility_forecast, dict):
            components = volatility_forecast.get("components") or {}
            curve_regime = str(components.get("curve_regime") or "unknown")

        total_overlay = surface_adjustment + event_adjustment + variance_premium_adjustment
        return {
            "side": side,
            "volatility_regime": volatility_regime,
            "iv_hv_ratio": round(iv_hv, 4) if iv_hv is not None else None,
            "surface_regime": surface_regime,
            "surface_dislocation_percent_points": round(surface_dislocation, 4)
            if surface_dislocation is not None else None,
            "event_regime": event_regime,
            "curve_regime": curve_regime,
            "volatility_multiplier": round(max(0.60, min(1.60, vol_multiplier)), 6),
            "surface_dislocation_adjustment_per_share": surface_adjustment,
            "event_volatility_adjustment_per_share": event_adjustment,
            "variance_premium_adjustment_per_share": variance_premium_adjustment,
            "total_overlay_adjustment_per_share": total_overlay,
        }

    def _scenario_grid(
        self,
        *,
        current_price: float,
        annualized_volatility: float,
        days_to_expiration: int,
        direction_bias: str,
        direction_strength: Optional[float],
        target_price: Optional[float] = None,
        volatility_multiplier: float = 1.0,
        time_basis: str = "calendar_days",
        time_to_expiration_years: Optional[float] = None,
    ) -> List[ScenarioPoint]:
        horizon_years = self._resolve_horizon_years(
            days_to_expiration, time_basis, time_to_expiration_years
        )
        sigma_t = (
            max(0.0001, float(annualized_volatility))
            * max(0.60, min(1.60, float(volatility_multiplier)))
            * math.sqrt(horizon_years)
        )

        drift_from_target = 0.0
        if target_price and current_price > 0 and target_price > 0:
            drift_from_target = math.log(float(target_price) / float(current_price))

        bias_sign = self._direction_sign(direction_bias)
        bias_strength = self._direction_strength(direction_strength)
        drift_from_bias = bias_sign * bias_strength * sigma_t * 0.55
        drift = 0.5 * drift_from_bias + 0.5 * drift_from_target

        raw_weights = [self._normal_pdf(z) for z in self._build_z_points()]
        weight_total = sum(raw_weights) or 1.0
        probabilities = [weight / weight_total for weight in raw_weights]

        scenarios: List[ScenarioPoint] = []
        for z_score, probability in zip(self._build_z_points(), probabilities):
            terminal_price = float(current_price) * math.exp((drift - 0.5 * sigma_t * sigma_t) + sigma_t * z_score)
            scenarios.append(
                ScenarioPoint(
                    z_score=z_score,
                    probability=probability,
                    terminal_price=terminal_price,
                    intrinsic_value_per_share=0.0,
                    payoff_per_share=0.0,
                )
            )

        return scenarios

    @classmethod
    def _horizon_years(cls, days_to_expiration: int, time_basis: str = "calendar_days") -> float:
        """Convert the supplied DTE to years using an explicit day basis."""
        normalized_basis = str(time_basis or "calendar_days").strip().lower()
        if normalized_basis in {"trading_days", "trading", "252"}:
            denominator = cls.TRADING_DAYS_PER_YEAR
        elif normalized_basis in {"calendar_days", "calendar", "365"}:
            denominator = cls.CALENDAR_DAYS_PER_YEAR
        else:
            raise ValueError("time_basis must be calendar_days or trading_days")
        return max(1, int(days_to_expiration)) / denominator

    @classmethod
    def _resolve_horizon_years(
        cls,
        days_to_expiration: int,
        time_basis: str,
        time_to_expiration_years: Optional[float],
    ) -> float:
        if time_to_expiration_years is not None:
            horizon = float(time_to_expiration_years)
            if not math.isfinite(horizon) or horizon <= 0:
                raise ValueError("time_to_expiration_years must be finite and positive")
            return horizon
        return cls._horizon_years(days_to_expiration, time_basis)

    def evaluate_option_trade(
        self,
        *,
        current_price: float,
        strike: float,
        premium: float,
        option_type: str,
        strategy_type: str,
        days_to_expiration: int,
        annualized_volatility: float,
        direction_bias: str = "neutral",
        direction_strength: Optional[float] = None,
        target_price: Optional[float] = None,
        contract_multiplier: Optional[int] = None,
        iv_hv_ratio: Optional[float] = None,
        surface_dislocation_percent_points: Optional[float] = None,
        event_volatility_context: Optional[Dict[str, Any]] = None,
        volatility_forecast: Optional[Dict[str, Any]] = None,
        term_structure_context: Optional[Dict[str, Any]] = None,
        holding_horizons_days: Optional[List[int]] = None,
        time_basis: str = "calendar_days",
        time_to_expiration_years: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Return expected value, probability, and scenario detail for a trade."""
        option_kind = str(option_type or "").lower()
        if option_kind not in {"call", "put"}:
            return {
                "status": "unavailable",
                "reason": "option_type must be call or put",
                "model_name": "ensemble_expected_value",
            }

        try:
            exact_horizon = (
                float(time_to_expiration_years)
                if time_to_expiration_years is not None else None
            )
        except (TypeError, ValueError):
            exact_horizon = None
        has_exact_positive_horizon = (
            exact_horizon is not None
            and math.isfinite(exact_horizon)
            and exact_horizon > 0
        )
        if (
            current_price <= 0 or strike <= 0 or premium < 0
            or (days_to_expiration <= 0 and not has_exact_positive_horizon)
        ):
            return {
                "status": "unavailable",
                "reason": "insufficient inputs for expected value evaluation",
                "model_name": "ensemble_expected_value",
            }

        try:
            horizon_years = self._resolve_horizon_years(
                days_to_expiration, time_basis, time_to_expiration_years
            )
        except ValueError as exc:
            return {
                "status": "unavailable",
                "reason": str(exc),
                "model_name": "ensemble_expected_value",
            }

        regime_context = self._build_regime_context(
            strategy_type=strategy_type,
            premium=float(premium),
            iv_hv_ratio=iv_hv_ratio,
            surface_dislocation_percent_points=surface_dislocation_percent_points,
            event_volatility_context=event_volatility_context,
            volatility_forecast=volatility_forecast,
            term_structure_context=term_structure_context,
        )

        scenarios = self._scenario_grid(
            current_price=current_price,
            annualized_volatility=max(0.0001, float(annualized_volatility)),
            days_to_expiration=days_to_expiration,
            direction_bias=direction_bias,
            direction_strength=direction_strength,
            target_price=target_price,
            volatility_multiplier=float(regime_context.get("volatility_multiplier") or 1.0),
            time_basis=time_basis,
            time_to_expiration_years=horizon_years,
        )

        side = "long" if str(strategy_type).lower().startswith("long") else "short"
        overlay_adjustment = float(regime_context.get("total_overlay_adjustment_per_share") or 0.0)
        total_expected_terminal_value = 0.0
        total_expected_payoff = 0.0
        total_profit_probability = 0.0
        total_itm_probability = 0.0
        total_max_profit_probability = 0.0
        total_expected_terminal_price = 0.0

        for point in scenarios:
            if option_kind == "call":
                intrinsic = max(point.terminal_price - strike, 0.0)
                itm = point.terminal_price > strike
            else:
                intrinsic = max(strike - point.terminal_price, 0.0)
                itm = point.terminal_price < strike

            # Keep contractual P&L separate from volatility/surface/event
            # overlays. Those overlays may adjust expected value for ranking,
            # but they do not change the cash breakeven or the chance that the
            # option trade itself finishes profitable.
            if side == "long":
                payoff = intrinsic - premium
            else:
                payoff = premium - intrinsic

            point.intrinsic_value_per_share = intrinsic
            point.payoff_per_share = payoff
            total_expected_terminal_value += point.probability * intrinsic
            total_expected_payoff += point.probability * payoff
            total_expected_terminal_price += point.probability * point.terminal_price
            total_profit_probability += point.probability if payoff > 0 else 0.0
            total_itm_probability += point.probability if itm else 0.0
            if side == "short":
                max_profit_condition = (
                    point.terminal_price <= strike if option_kind == "call"
                    else point.terminal_price >= strike
                )
                total_max_profit_probability += point.probability if max_profit_condition else 0.0

        # Estimate first-passage probability from the same terminal-price
        # scenarios used for ITM, P&L, and POP. Conditional on each terminal
        # endpoint, the Brownian-bridge crossing probability accounts for
        # paths that touch the strike and then finish back on the other side.
        # This keeps touch probability path-consistent with the model's
        # direction/target tilt and regime-adjusted volatility.
        effective_volatility = (
            max(0.0001, float(annualized_volatility))
            * float(regime_context.get("volatility_multiplier") or 1.0)
        )
        variance_time = max(effective_volatility * effective_volatility * horizon_years, 1e-15)
        if option_kind == "call":
            if current_price >= strike:
                probability_of_touch = 1.0
            else:
                barrier = math.log(float(strike) / float(current_price))
                probability_of_touch = sum(
                    point.probability * (
                        1.0 if point.terminal_price >= strike else math.exp(
                            max(-745.0, -2.0 * barrier * (barrier - math.log(point.terminal_price / current_price)) / variance_time)
                        )
                    )
                    for point in scenarios
                )
        else:
            if current_price <= strike:
                probability_of_touch = 1.0
            else:
                barrier = math.log(float(current_price) / float(strike))
                probability_of_touch = sum(
                    point.probability * (
                        1.0 if point.terminal_price <= strike else math.exp(
                            max(-745.0, -2.0 * barrier * (barrier + math.log(point.terminal_price / current_price)) / variance_time)
                        )
                    )
                    for point in scenarios
                )
        probability_of_touch = self._clamp(probability_of_touch, 0.0, 1.0)

        expected_value_before_overlays = total_expected_payoff
        total_expected_payoff += overlay_adjustment

        explicit_multiplier = (
            contract_multiplier
            if contract_multiplier is not None
            else self.contract_multiplier
        )
        resolved_multiplier, multiplier_status = resolve_contract_multiplier(
            explicit_multiplier
        )
        has_contract_multiplier = multiplier_status == "valid" and resolved_multiplier is not None
        # Scenario probabilities and return ratios are scale independent. Use
        # a per-share scale for their internal arithmetic when contract terms
        # are absent, then withhold every per-contract dollar amount below.
        calculation_multiplier = resolved_multiplier if has_contract_multiplier else 1
        expected_value_per_share = total_expected_payoff
        expected_value_per_contract = expected_value_per_share * calculation_multiplier
        expected_terminal_value_per_share = total_expected_terminal_value
        expected_terminal_value_per_contract = expected_terminal_value_per_share * calculation_multiplier
        expected_terminal_price = total_expected_terminal_price

        premium_per_contract = premium * calculation_multiplier
        if premium_per_contract > 0:
            expected_return_ratio = expected_value_per_contract / premium_per_contract
        else:
            expected_return_ratio = 0.0

        payoff_values = [point.payoff_per_share for point in scenarios]
        payoff_probabilities = [point.probability for point in scenarios]
        p05 = self._weighted_percentile(payoff_values, payoff_probabilities, 0.05)
        p50 = self._weighted_percentile(payoff_values, payoff_probabilities, 0.50)
        p95 = self._weighted_percentile(payoff_values, payoff_probabilities, 0.95)
        downside_tail = sum(
            point.probability * point.payoff_per_share
            for point in scenarios
            if point.payoff_per_share <= p05
        )
        upside_tail = sum(
            point.probability * point.payoff_per_share
            for point in scenarios
            if point.payoff_per_share >= p95
        )

        tail_penalty_ratio = abs(min(0.0, p05 * calculation_multiplier)) / max(premium_per_contract, 1.0)
        score = (
            50.0
            + (expected_return_ratio * 32.0)
            + ((total_profit_probability - 0.5) * 32.0)
            - min(18.0, tail_penalty_ratio * 4.0)
            + max(-8.0, min(8.0, overlay_adjustment / max(float(premium), 0.01) * 8.0))
        )
        score = self._clamp(score, 0.0, 100.0)

        if expected_value_per_share > 0:
            thesis = "positive expected value"
        elif expected_value_per_share < 0:
            thesis = "negative expected value"
        else:
            thesis = "flat expected value"

        if option_kind == "call":
            breakeven_price = strike + premium
        else:
            breakeven_price = strike - premium

        result = {
            "status": "available",
            "model_name": "ensemble_expected_value",
            "model_version": "regime_conditioned_v4_full_tail_grid",
            "direction_bias": direction_bias,
            "days_to_expiration": days_to_expiration,
            "time_basis": (
                "actual_365_to_option_expiration_close"
                if time_to_expiration_years is not None else str(time_basis)
            ),
            "horizon_years": round(horizon_years, 8),
            "day_count_basis": (
                "actual/365 seconds to option expiration close"
                if time_to_expiration_years is not None
                else (
                    "252 trading days" if str(time_basis).strip().lower() in {"trading_days", "trading", "252"}
                    else "365 calendar days"
                )
            ),
            "annualized_volatility": round(float(annualized_volatility), 6),
            "contract_multiplier": resolved_multiplier,
            "contract_multiplier_status": multiplier_status,
            "regime_adjusted_volatility": round(
                float(annualized_volatility) * float(regime_context.get("volatility_multiplier") or 1.0),
                6,
            ),
            "expected_terminal_value_per_share": round(expected_terminal_value_per_share, 6),
            "expected_terminal_value_per_contract": round(expected_terminal_value_per_contract, 2) if has_contract_multiplier else None,
            "expected_terminal_price": round(expected_terminal_price, 4),
            "expected_value_per_share": round(expected_value_per_share, 6),
            "expected_value_per_contract": round(expected_value_per_contract, 2) if has_contract_multiplier else None,
            "expected_value_before_overlays_per_contract": round(
                expected_value_before_overlays * calculation_multiplier, 2
            ) if has_contract_multiplier else None,
            "expected_value_overlay_per_contract": round(
                overlay_adjustment * calculation_multiplier, 2
            ) if has_contract_multiplier else None,
            "premium_per_share": round(float(premium), 6),
            "premium_per_contract": round(premium_per_contract, 2) if has_contract_multiplier else None,
            "expected_return_ratio": round(expected_return_ratio, 4),
            "probability_of_profit": round(total_profit_probability, 4),
            "probability_of_profit_at_expiry": round(total_profit_probability, 4),
            "probability_interpretation": "uncalibrated_model_estimate_of_contractual_profit_at_expiry",
            "probability_calibrated": False,
            "confidence": None,
            "confidence_status": "unavailable_without_empirical_calibration",
            "scenario_grid_method": "normal_density_riemann_grid_z_minus6_to_plus6_step_0.1",
            "probability_of_touch": round(probability_of_touch, 4),
            "probability_of_touch_strike": round(probability_of_touch, 4),
            "probability_of_touch_method": "terminal_scenario_weighted_brownian_bridge",
            "probability_sources": {
                "model": round(total_profit_probability, 4),
                "historical": None,
                "scenario": round(total_profit_probability, 4),
                "touch_model": round(probability_of_touch, 4),
            },
            "breakeven_price": round(breakeven_price, 4),
            "breakeven_probability": round(total_profit_probability, 4),
            "probability_of_finishing_itm": round(total_itm_probability, 4),
            "probability_of_max_profit_at_expiry": (
                round(total_max_profit_probability, 4) if side == "short"
                else (None if option_kind == "call" else 0.0)
            ),
            "expected_move_pct": round(
                ((expected_terminal_price / current_price) - 1.0) * 100.0 if current_price > 0 else 0.0,
                2,
            ),
            "payoff_p05_per_contract": round(p05 * calculation_multiplier, 2) if has_contract_multiplier else None,
            "payoff_p50_per_contract": round(p50 * calculation_multiplier, 2) if has_contract_multiplier else None,
            "payoff_p95_per_contract": round(p95 * calculation_multiplier, 2) if has_contract_multiplier else None,
            "downside_tail_value_per_contract": round(downside_tail * calculation_multiplier, 2) if has_contract_multiplier else None,
            "upside_tail_value_per_contract": round(upside_tail * calculation_multiplier, 2) if has_contract_multiplier else None,
            "surface_dislocation_adjustment_per_contract": round(
                float(regime_context.get("surface_dislocation_adjustment_per_share") or 0.0) * calculation_multiplier,
                2,
            ) if has_contract_multiplier else None,
            "event_volatility_adjustment_per_contract": round(
                float(regime_context.get("event_volatility_adjustment_per_share") or 0.0) * calculation_multiplier,
                2,
            ) if has_contract_multiplier else None,
            "variance_premium_adjustment_per_contract": round(
                float(regime_context.get("variance_premium_adjustment_per_share") or 0.0) * calculation_multiplier,
                2,
            ) if has_contract_multiplier else None,
            "score": round(score, 2),
            "thesis": thesis,
            "regime_context": {
                key: (
                    round(value, 6)
                    if isinstance(value, float)
                    else value
                )
                for key, value in regime_context.items()
            },
            "score_components": {
                "expected_return_ratio": round(expected_return_ratio, 4),
                "probability_of_profit": round(total_profit_probability, 4),
                "tail_penalty_ratio": round(tail_penalty_ratio, 4),
                "overlay_adjustment_per_contract": round(overlay_adjustment * calculation_multiplier, 2) if has_contract_multiplier else None,
                "final_score": round(score, 2),
            },
            "scenario_distribution": [point.to_dict() for point in scenarios],
            "notes": [
                "Touch, finishing-ITM, and profit probabilities use one direction-tilted terminal-price scenario distribution.",
                "Touch probability uses a Brownian-bridge estimate between the same simulated endpoints.",
                "Profit probability is contractual P&L at expiration after the stated entry premium and excludes model overlays.",
                "Expected value includes advisory surface, variance-premium, and event-volatility overlays, which are reported separately.",
                "All probabilities are model estimates, are not empirically calibrated, and are not a win-rate guarantee.",
                "The scenario grid spans six standard deviations in both tails; confidence grades require empirical calibration and are withheld.",
            ],
        }
        if holding_horizons_days:
            horizons = []
            for horizon in sorted({
                int(value)
                for value in holding_horizons_days
                if int(value) > 0 and int(value) <= max(int(days_to_expiration), 0)
            }):
                if horizon == days_to_expiration:
                    item = result
                else:
                    item = self.evaluate_option_trade(
                        current_price=current_price, strike=strike, premium=premium,
                        option_type=option_type, strategy_type=strategy_type,
                        days_to_expiration=horizon, annualized_volatility=annualized_volatility,
                        direction_bias=direction_bias, direction_strength=direction_strength,
                        target_price=target_price, contract_multiplier=resolved_multiplier,
                        iv_hv_ratio=iv_hv_ratio, surface_dislocation_percent_points=surface_dislocation_percent_points,
                        event_volatility_context=event_volatility_context, volatility_forecast=volatility_forecast,
                        term_structure_context=term_structure_context,
                        time_basis=time_basis,
                        time_to_expiration_years=(
                            horizon_years * horizon / days_to_expiration
                            if time_to_expiration_years is not None else None
                        ),
                    )
                horizons.append({"days": horizon, "expected_value_per_contract": item.get("expected_value_per_contract"), "probability_of_profit": item.get("probability_of_profit"), "probability_of_touch": item.get("probability_of_touch"), "payoff_p50_per_contract": item.get("payoff_p50_per_contract")})
            result["holding_horizon_scenarios"] = horizons
        return result
