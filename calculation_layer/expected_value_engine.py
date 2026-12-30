"""Unified expected value engine for option trade evaluation."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from calculation_layer.module15_black_scholes import BlackScholesCalculator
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
        crush_magnitude = 0.0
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

        event_move_multiplier = min(crush_magnitude * 0.55, 0.08)
        return {
            "side": side,
            "volatility_regime": volatility_regime,
            "iv_hv_ratio": round(iv_hv, 4) if iv_hv is not None else None,
            "surface_regime": surface_regime,
            "surface_dislocation_percent_points": round(surface_dislocation, 4)
            if surface_dislocation is not None else None,
            "event_regime": event_regime,
            "curve_regime": curve_regime,
            "volatility_multiplier": round(self._clamp(vol_multiplier + event_move_multiplier, 0.60, 1.60), 6),
            "volatility_multiplier_before_event": round(self._clamp(vol_multiplier, 0.60, 1.60), 6),
            "event_iv_crush": crush_magnitude,
            "surface_dislocation_adjustment_per_share": surface_adjustment,
            "event_volatility_adjustment_per_share": 0.0,
            "variance_premium_adjustment_per_share": variance_premium_adjustment,
            "total_overlay_adjustment_per_share": surface_adjustment + variance_premium_adjustment,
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
        risk_free_rate: float = 0.0,
        dividend_yield: float = 0.0,
        borrow_rate: float = 0.0,
    ) -> List[ScenarioPoint]:
        horizon_years = self._resolve_horizon_years(
            days_to_expiration, time_basis, time_to_expiration_years
        )
        sigma_t = (
            max(0.0001, float(annualized_volatility))
            * max(0.60, min(1.60, float(volatility_multiplier)))
            * math.sqrt(horizon_years)
        )

        # Baseline/contractual EV strictly uses carry drift only: r - q - b (FIX-04 / S-02 / Phase 2).
        # Uncalibrated technical bias and target prices must not inflate baseline EV.
        carry_drift = (
            float(risk_free_rate or 0.0)
            - float(dividend_yield or 0.0)
            - float(borrow_rate or 0.0)
        ) * horizon_years
        drift = carry_drift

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

    def _probability_of_touch(
        self,
        scenarios: List[ScenarioPoint],
        current_price: float,
        strike: float,
        option_kind: str,
        effective_volatility: float,
        horizon_years: float,
    ) -> float:
        # Brownian bridge conditional on the same endpoints used for P&L.
        direction = 1.0 if option_kind == "call" else -1.0
        barrier = direction * math.log(strike / current_price)
        if barrier <= 0.0:
            return 1.0

        variance_time = max(effective_volatility * effective_volatility * horizon_years, 1e-15)
        probability = 0.0
        for point in scenarios:
            endpoint = direction * math.log(point.terminal_price / current_price)
            distance_to_barrier = barrier - endpoint
            crossing_probability = (
                math.exp(max(-745.0, -2.0 * barrier * distance_to_barrier / variance_time))
                if distance_to_barrier > 0 else 1.0
            )
            probability += point.probability * crossing_probability
        return self._clamp(probability, 0.0, 1.0)

    def _value_holding_scenarios(
        self,
        scenarios: List[ScenarioPoint],
        *,
        strike: float,
        premium: float,
        option_kind: str,
        side: str,
        remaining_years: float,
        annualized_volatility: float,
        event_iv_crush: float,
        overlay_adjustment: float,
        contract_multiplier: Optional[int],
        risk_free_rate: float = 0.0,
        dividend_yield: float = 0.0,
        borrow_rate: float = 0.0,
        elapsed_years: float = 0.0,
    ) -> Dict[str, Any]:
        pricer = BlackScholesCalculator()
        option_sign = 1.0 if option_kind == "call" else -1.0
        position_sign = 1.0 if side == "long" else -1.0
        post_event_volatility = max(0.0001, annualized_volatility - event_iv_crush)
        r_rate = float(risk_free_rate or 0.0)
        elapsed_t = max(0.0, float(elapsed_years or 0.0))
        pv_discount = math.exp(-r_rate * elapsed_t) if elapsed_t > 0.0 else 1.0
        expected_payoff = 0.0
        expected_time_value = 0.0
        event_adjustment = 0.0
        profit_probability = 0.0
        for point in scenarios:
            pricing_inputs = dict(
                stock_price=point.terminal_price,
                strike_price=strike,
                time_to_expiration=remaining_years,
                risk_free_rate=r_rate,
                dividend_yield=float(dividend_yield or 0.0),
                borrow_rate=float(borrow_rate or 0.0),
                option_type=option_kind,
                log_validation_warnings=False,
            )
            mark = pricer.calculate_option_price(
                volatility=annualized_volatility, **pricing_inputs
            ).option_price
            exit_mark = (
                pricer.calculate_option_price(volatility=post_event_volatility, **pricing_inputs).option_price
                if post_event_volatility < annualized_volatility else mark
            )
            intrinsic = max(option_sign * (point.terminal_price - strike), 0.0)
            pv_exit_mark = exit_mark * pv_discount
            pv_mark = mark * pv_discount
            point.payoff_per_share = position_sign * (pv_exit_mark - premium)
            weight = point.probability
            expected_payoff += weight * point.payoff_per_share
            expected_time_value += weight * (exit_mark - intrinsic)
            event_adjustment += weight * position_sign * (pv_exit_mark - pv_mark)
            if position_sign * (exit_mark - premium) > 0:
                profit_probability += weight

        p50 = self._weighted_percentile(
            [point.payoff_per_share for point in scenarios],
            [point.probability for point in scenarios],
            0.50,
        )
        return {
            "expected_value_per_contract": (
                round((expected_payoff + overlay_adjustment) * contract_multiplier, 2)
                if contract_multiplier is not None else None
            ),
            "probability_of_profit": round(profit_probability, 4),
            "payoff_p50_per_contract": round(p50 * contract_multiplier, 2) if contract_multiplier is not None else None,
            "valuation_method": (
                "black_scholes_with_carry"
                if (
                    float(risk_free_rate or 0.0) != 0.0
                    or float(dividend_yield or 0.0) != 0.0
                    or float(borrow_rate or 0.0) != 0.0
                )
                else "black_scholes_zero_carry"
            ),
            "remaining_years": round(remaining_years, 8),
            "expected_time_value_per_share": round(expected_time_value, 6),
            "event_volatility_adjustment_per_contract": (
                round(event_adjustment * contract_multiplier, 2)
                if contract_multiplier is not None else None
            ),
        }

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

    @staticmethod
    def compute_greek_breakeven_metrics(
        *,
        theta_daily: Optional[float],
        gamma: Optional[float],
        vega: Optional[float],
        premium: Optional[float],
        spot: Optional[float] = None,
        iv_rank: Optional[float] = None,
        days_to_event: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Compute daily Gamma/Theta breakeven move, Theta burn %, and Vega sensitivity."""
        theta_v = ExpectedValueEngine._coerce_optional_float(theta_daily)
        gamma_v = ExpectedValueEngine._coerce_optional_float(gamma)
        vega_v = ExpectedValueEngine._coerce_optional_float(vega)
        prem_v = ExpectedValueEngine._coerce_optional_float(premium)
        spot_v = ExpectedValueEngine._coerce_optional_float(spot)
        iv_rank_v = ExpectedValueEngine._coerce_optional_float(iv_rank)
        dte_event_v = ExpectedValueEngine._coerce_optional_float(days_to_event)

        breakeven_move = None
        breakeven_move_pct = None
        if theta_v is not None and gamma_v is not None and gamma_v > 0:
            breakeven_move = math.sqrt(2.0 * abs(theta_v) / gamma_v)
            if spot_v is not None and spot_v > 0:
                breakeven_move_pct = breakeven_move / spot_v * 100.0

        theta_pct = (
            abs(theta_v) / prem_v * 100.0
            if theta_v is not None and prem_v is not None and prem_v > 0 else None
        )
        vega_pct = (
            abs(vega_v) / prem_v * 100.0
            if vega_v is not None and prem_v is not None and prem_v > 0 else None
        )
        event_crush_flag = bool(
            (iv_rank_v is not None and iv_rank_v >= 70.0)
            and (dte_event_v is not None and 0 <= dte_event_v <= 14)
        )
        return {
            "daily_gamma_theta_breakeven_move": round(breakeven_move, 4) if breakeven_move is not None else None,
            "daily_gamma_theta_breakeven_pct": round(breakeven_move_pct, 4) if breakeven_move_pct is not None else None,
            "theta_daily_pct_of_premium": round(theta_pct, 4) if theta_pct is not None else None,
            "vega_pct_of_premium": round(vega_pct, 4) if vega_pct is not None else None,
            "iv_rank": round(iv_rank_v, 2) if iv_rank_v is not None else None,
            "days_to_event": round(dte_event_v, 2) if dte_event_v is not None else None,
            "elevated_event_iv_crush_risk": event_crush_flag if (iv_rank_v is not None or dte_event_v is not None) else None,
        }

    @staticmethod
    def build_butterfly_rnd(
        strikes_and_prices: List[tuple[float, float]],
        *,
        option_type: str = "call",
        risk_free_rate: float = 0.0,
        horizon_years: Optional[float] = None,
        min_strikes: int = 5,
    ) -> Dict[str, Any]:
        """Estimate discrete risk-neutral probability mass via Breeden-Litzenberger butterflies."""
        opt = str(option_type or "call").strip().lower()
        if opt not in {"call", "put"}:
            return {"status": "unavailable", "reason": "option_type must be call or put"}
        cleaned: Dict[float, float] = {}
        for item in strikes_and_prices or []:
            if not item or len(item) < 2:
                continue
            k = ExpectedValueEngine._coerce_optional_float(item[0])
            p = ExpectedValueEngine._coerce_optional_float(item[1])
            if k is not None and p is not None and k > 0 and p >= 0:
                cleaned[k] = p
        ordered = sorted(cleaned.items(), key=lambda kv: kv[0])
        if len(ordered) < max(3, int(min_strikes)):
            return {
                "status": "unavailable",
                "reason": "insufficient_liquid_strikes",
                "strike_count": len(ordered),
            }
        discount = 1.0
        if horizon_years is not None and math.isfinite(horizon_years) and horizon_years > 0:
            discount = math.exp(float(risk_free_rate) * float(horizon_years))

        raw_points: List[tuple[float, float]] = []
        negative_butterfly_count = 0
        for idx in range(1, len(ordered) - 1):
            k_prev, p_prev = ordered[idx - 1]
            k_curr, p_curr = ordered[idx]
            k_next, p_next = ordered[idx + 1]
            d_left = k_curr - k_prev
            d_right = k_next - k_curr
            if d_left <= 0 or d_right <= 0:
                continue
            # Divided difference approximation of d^2 C / dK^2 * (avg width) = probability mass at k_curr.
            slope_right = (p_next - p_curr) / d_right
            slope_left = (p_curr - p_prev) / d_left
            mass = discount * (slope_right - slope_left)
            if mass < -1e-9:
                negative_butterfly_count += 1
                raw_points.append((k_curr, 0.0))
            else:
                raw_points.append((k_curr, max(0.0, mass)))

        total_mass = sum(m for _, m in raw_points)
        if total_mass <= 0 or not math.isfinite(total_mass):
            return {
                "status": "unavailable",
                "reason": "non_convex_or_degenerate_chain",
                "negative_butterfly_count": negative_butterfly_count,
            }
        negative_ratio = negative_butterfly_count / max(len(raw_points), 1)
        if negative_ratio > 0.5:
            return {
                "status": "unavailable",
                "reason": "excessive_butterfly_arbitrage_noise",
                "negative_butterfly_count": negative_butterfly_count,
                "negative_butterfly_ratio": round(negative_ratio, 4),
            }
        points = [
            {"strike": k, "probability": round(m / total_mass, 8)}
            for k, m in raw_points
            if m > 0
        ]
        # Renormalize strictly after rounding
        norm = sum(pt["probability"] for pt in points) or 1.0
        for pt in points:
            pt["probability"] = pt["probability"] / norm
        expected_spot = sum(pt["strike"] * pt["probability"] for pt in points)
        # R2-H03: Compute real central moments (mean, std, skewness, excess_kurtosis) for reporting & diagnostics
        variance = sum(((pt["strike"] - expected_spot) ** 2) * pt["probability"] for pt in points)
        std_val = math.sqrt(max(0.0, variance))
        if std_val > 1e-9:
            m3 = sum(((pt["strike"] - expected_spot) ** 3) * pt["probability"] for pt in points)
            m4 = sum(((pt["strike"] - expected_spot) ** 4) * pt["probability"] for pt in points)
            skewness_val = m3 / (std_val ** 3)
            excess_kurtosis_val = (m4 / (std_val ** 4)) - 3.0
        else:
            skewness_val = 0.0
            excess_kurtosis_val = 0.0
        return {
            "status": "available",
            "method": "breeden_litzenberger_butterfly",
            "option_type": opt,
            "strike_count": len(ordered),
            "interior_point_count": len(raw_points),
            "negative_butterfly_count": negative_butterfly_count,
            "negative_butterfly_ratio": round(negative_ratio, 4),
            "expected_terminal_price": round(expected_spot, 4),
            "mean": round(expected_spot, 4),
            "std": round(std_val, 4),
            "skewness": round(skewness_val, 4),
            "excess_kurtosis": round(excess_kurtosis_val, 4),
            "risk_free_rate": float(risk_free_rate or 0.0),
            "horizon_years": float(horizon_years) if (horizon_years is not None and math.isfinite(horizon_years) and horizon_years > 0) else 0.0,
            "points": points,
        }

    @staticmethod
    def evaluate_ev_from_rnd(
        rnd: Dict[str, Any],
        *,
        strike: float,
        premium: float,
        option_type: str,
        strategy_type: str,
        contract_multiplier: Optional[int] = None,
        risk_free_rate: Optional[float] = None,
        horizon_years: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Compute contractual option EV under a precomputed discrete risk-neutral density."""
        if not isinstance(rnd, dict) or rnd.get("status") != "available":
            return {"status": "unavailable", "reason": (rnd or {}).get("reason", "rnd_unavailable")}
        points = rnd.get("points") or []
        if not points:
            return {"status": "unavailable", "reason": "empty_rnd_points"}
        opt = str(option_type or "").lower()
        side = "long" if str(strategy_type or "").lower().startswith("long") else "short"
        r_val = float(risk_free_rate if risk_free_rate is not None else (rnd.get("risk_free_rate") or 0.0))
        t_val = float(horizon_years if horizon_years is not None else (rnd.get("horizon_years") or 0.0))
        df_pv = math.exp(-r_val * t_val) if (math.isfinite(r_val) and math.isfinite(t_val) and t_val > 0.0) else 1.0
        exp_intrinsic = 0.0
        pop = 0.0
        for pt in points:
            s_t = float(pt["strike"])
            prob = float(pt["probability"])
            intrinsic = max(s_t - strike, 0.0) if opt == "call" else max(strike - s_t, 0.0)
            exp_intrinsic += prob * intrinsic
            contractual_expiry_payoff = (intrinsic - premium) if side == "long" else (premium - intrinsic)
            if contractual_expiry_payoff > 0:
                pop += prob
        pv_intrinsic = df_pv * exp_intrinsic
        exp_payoff = (pv_intrinsic - premium) if side == "long" else (premium - pv_intrinsic)
        mult = contract_multiplier if (isinstance(contract_multiplier, int) and contract_multiplier > 0) else None
        return {
            "status": "available",
            "method": rnd.get("method", "breeden_litzenberger_butterfly"),
            "expected_value_per_share": round(exp_payoff, 6),
            "expected_value_per_contract": round(exp_payoff * mult, 2) if mult is not None else None,
            "probability_of_profit_at_expiry": round(pop, 4),
            "expected_terminal_price": rnd.get("expected_terminal_price"),
            "negative_butterfly_ratio": rnd.get("negative_butterfly_ratio"),
        }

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
        contractual_only: bool = False,
        risk_free_rate: float = 0.0,
        dividend_yield: float = 0.0,
        borrow_rate: float = 0.0,
        slippage_per_contract: Optional[float] = None,
        commission_per_contract: Optional[float] = None,
        theta_daily: Optional[float] = None,
        gamma: Optional[float] = None,
        vega: Optional[float] = None,
        delta: Optional[float] = None,
        iv_rank: Optional[float] = None,
        implied_rnd: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Return expected value, probability, and scenario detail for a trade.

        A contractual valuation uses one zero-drift, unadjusted volatility
        distribution.  Ranking callers use that scope so direction and
        advisory volatility overlays cannot make otherwise different
        contracts incomparable.
        """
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
        def _is_finite_real(val: Any) -> bool:
            if isinstance(val, bool) or val is None:
                return False
            try:
                return math.isfinite(float(val))
            except (TypeError, ValueError):
                return False

        if (
            not _is_finite_real(current_price)
            or not _is_finite_real(strike)
            or not _is_finite_real(premium)
            or not _is_finite_real(annualized_volatility)
            or float(current_price) <= 0
            or float(strike) <= 0
            or float(premium) < 0
            or (days_to_expiration <= 0 and not has_exact_positive_horizon)
            or float(annualized_volatility) <= 0
            or float(annualized_volatility) > 5.0
        ):
            return {
                "status": "unavailable",
                "reason": "insufficient or non-positive inputs for expected value evaluation",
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

        underlying_volatility = max(0.0001, float(annualized_volatility))
        volatility_multiplier = regime_context["volatility_multiplier"]
        valuation_direction_bias = "neutral" if contractual_only else direction_bias
        valuation_direction_strength = 0.0 if contractual_only else direction_strength
        valuation_target_price = None if contractual_only else target_price
        valuation_volatility_multiplier = 1.0 if contractual_only else volatility_multiplier
        r_val = self._coerce_optional_float(risk_free_rate) or 0.0
        q_val = self._coerce_optional_float(dividend_yield) or 0.0
        b_val = self._coerce_optional_float(borrow_rate) or 0.0
        if b_val < 0.0:
            b_val = 0.0
        scenarios = self._scenario_grid(
            current_price=current_price,
            annualized_volatility=underlying_volatility,
            days_to_expiration=days_to_expiration,
            direction_bias=valuation_direction_bias,
            direction_strength=valuation_direction_strength,
            target_price=valuation_target_price,
            volatility_multiplier=valuation_volatility_multiplier,
            time_basis=time_basis,
            time_to_expiration_years=horizon_years,
            risk_free_rate=r_val,
            dividend_yield=q_val,
            borrow_rate=b_val,
        )

        discount_factor = math.exp(-r_val * horizon_years) if r_val != 0.0 else 1.0
        side = "long" if str(strategy_type).lower().startswith("long") else "short"
        overlay_adjustment = float(regime_context.get("total_overlay_adjustment_per_share") or 0.0)
        applied_overlay_adjustment = 0.0 if contractual_only else overlay_adjustment
        total_expected_terminal_value = 0.0
        total_expected_payoff = 0.0
        expected_positive_payoff = 0.0
        expected_loss = 0.0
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
            # overlays. Discount terminal intrinsic by exp(-rT) so EV is
            # carry-consistent with market option quotes at t=0.
            pv_intrinsic = intrinsic * discount_factor
            if side == "long":
                payoff = pv_intrinsic - premium
                cash_payoff_at_expiry = intrinsic - premium
            else:
                payoff = premium - pv_intrinsic
                cash_payoff_at_expiry = premium - intrinsic

            point.intrinsic_value_per_share = intrinsic
            point.payoff_per_share = payoff
            total_expected_terminal_value += point.probability * intrinsic
            total_expected_payoff += point.probability * payoff
            expected_positive_payoff += point.probability * max(payoff, 0.0)
            expected_loss += point.probability * max(-payoff, 0.0)
            total_expected_terminal_price += point.probability * point.terminal_price
            total_profit_probability += point.probability if cash_payoff_at_expiry > 0 else 0.0
            total_itm_probability += point.probability if itm else 0.0
            if side == "short":
                max_profit_condition = (
                    point.terminal_price <= strike if option_kind == "call"
                    else point.terminal_price >= strike
                )
                total_max_profit_probability += point.probability if max_profit_condition else 0.0

        probability_of_touch = self._probability_of_touch(
            scenarios, current_price, strike, option_kind,
            underlying_volatility * valuation_volatility_multiplier, horizon_years,
        )

        expected_value_before_overlays = total_expected_payoff
        total_expected_payoff += applied_overlay_adjustment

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
        if side == "long":
            return_capital_per_share = float(premium)
            return_basis = "entry_premium"
        elif option_kind == "put":
            return_capital_per_share = float(strike) - float(premium)
            return_basis = "short_put_max_loss"
        else:
            return_capital_per_share = 0.0
            return_basis = "unlimited_short_call_loss"
        if return_capital_per_share > 0:
            expected_return_ratio = expected_value_per_share / return_capital_per_share
        else:
            expected_return_ratio = 0.0 if side == "long" else None
        reported_return_ratio = round(expected_return_ratio, 4) if expected_return_ratio is not None else None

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
            + ((expected_return_ratio or 0.0) * 32.0)
            + ((total_profit_probability - 0.5) * 32.0)
            - min(18.0, tail_penalty_ratio * 4.0)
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

        # Natenberg explicit separation (ADD-04):
        # 1) Hedge Delta (~ e^{-(q+b)T} N(d1))
        # 2) Risk-neutral ITM probability under Q (N(d2) for call, N(-d2) for put)
        # 3) Real-world/model POP (uncalibrated until OOS calibration gate passes)
        bs_calc_nd2 = BlackScholesCalculator()
        try:
            d1_q, d2_q = bs_calc_nd2.calculate_d1_d2(
                float(current_price),
                float(strike),
                r_val,
                horizon_years,
                underlying_volatility * valuation_volatility_multiplier,
                dividend_yield=q_val,
                borrow_rate=b_val,
            )
            risk_neutral_itm_prob = float(
                bs_calc_nd2.normal_cdf(d2_q)
                if option_kind == "call" else bs_calc_nd2.normal_cdf(-d2_q)
            )
            eff_q_carry = q_val + b_val
            bs_delta_ref = (
                math.exp(-eff_q_carry * horizon_years) * float(bs_calc_nd2.normal_cdf(d1_q))
                if option_kind == "call"
                else math.exp(-eff_q_carry * horizon_years) * (float(bs_calc_nd2.normal_cdf(d1_q)) - 1.0)
            )
        except Exception:
            risk_neutral_itm_prob = None
            bs_delta_ref = None
        hedge_delta_ref = self._coerce_optional_float(delta)
        if hedge_delta_ref is None:
            hedge_delta_ref = bs_delta_ref
        else:
            # H-12: Enforce canonical option Delta sign (Put <= 0, Call >= 0) so abs(delta) cannot pollute Put Delta.
            if option_kind == "put" and hedge_delta_ref > 0:
                hedge_delta_ref = -abs(hedge_delta_ref)
            elif option_kind == "call" and hedge_delta_ref < 0:
                hedge_delta_ref = abs(hedge_delta_ref)

        result = {
            "status": "available",
            "model_name": "ensemble_expected_value",
            "model_version": "regime_conditioned_v4_full_tail_grid",
            "borrow_rate": round(b_val, 6),
            "carry_rate_effective": round(r_val - q_val - b_val, 6),
            "risk_neutral_itm_probability": (
                round(risk_neutral_itm_prob, 4) if risk_neutral_itm_prob is not None else None
            ),
            "hedge_delta_reference": (
                round(hedge_delta_ref, 4) if hedge_delta_ref is not None else None
            ),
            "probability_semantics": {
                "hedge_delta": round(hedge_delta_ref, 4) if hedge_delta_ref is not None else None,
                "risk_neutral_itm_prob_nd2": (
                    round(risk_neutral_itm_prob, 4) if risk_neutral_itm_prob is not None else None
                ),
                "model_pop_uncalibrated": round(total_profit_probability, 4),
                "pop_status": "uncalibrated_model_estimate",
                "note": "Hedge Delta, Q-measure N(d2), and model POP are distinct quantities; never equate Delta with win rate.",
            },
            "direction_bias": direction_bias,
            "valuation_scope": "contractual" if contractual_only else "diagnostic",
            "valuation_direction_bias": valuation_direction_bias,
            "valuation_direction_strength": valuation_direction_strength,
            "valuation_volatility_multiplier": round(valuation_volatility_multiplier, 6),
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
                float(annualized_volatility) * valuation_volatility_multiplier,
                6,
            ),
            "expected_terminal_value_per_share": round(expected_terminal_value_per_share, 6),
            "expected_terminal_value_per_contract": round(expected_terminal_value_per_contract, 2) if has_contract_multiplier else None,
            "expected_terminal_price": round(expected_terminal_price, 4),
            "expected_value_per_share": round(expected_value_per_share, 6),
            "expected_positive_payoff_per_share": expected_positive_payoff,
            "expected_loss_per_share": expected_loss,
            "expected_value_per_contract": round(expected_value_per_contract, 2) if has_contract_multiplier else None,
            "contractual_expected_value_per_contract": (
                round(expected_value_per_contract, 2)
                if has_contract_multiplier and contractual_only else None
            ),
            "diagnostic_expected_value_per_contract": (
                round(expected_value_per_contract, 2)
                if has_contract_multiplier and not contractual_only else None
            ),
            "expected_value_before_overlays_per_contract": round(
                expected_value_before_overlays * calculation_multiplier, 2
            ) if has_contract_multiplier else None,
            "expected_value_overlay_per_contract": round(
                applied_overlay_adjustment * calculation_multiplier, 2
            ) if has_contract_multiplier else None,
            "premium_per_share": round(float(premium), 6),
            "premium_per_contract": round(premium_per_contract, 2) if has_contract_multiplier else None,
            "expected_return_ratio": reported_return_ratio,
            "expected_return_basis": return_basis,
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
                (0.0 if contractual_only else float(regime_context.get("surface_dislocation_adjustment_per_share") or 0.0)) * calculation_multiplier,
                2,
            ) if has_contract_multiplier else None,
            "event_volatility_adjustment_per_contract": round(
                (0.0 if contractual_only else float(regime_context.get("event_volatility_adjustment_per_share") or 0.0)) * calculation_multiplier,
                2,
            ) if has_contract_multiplier else None,
            "variance_premium_adjustment_per_contract": round(
                (0.0 if contractual_only else float(regime_context.get("variance_premium_adjustment_per_share") or 0.0)) * calculation_multiplier,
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
                "expected_return_ratio": reported_return_ratio,
                "probability_of_profit": round(total_profit_probability, 4),
                "tail_penalty_ratio": round(tail_penalty_ratio, 4),
                "overlay_adjustment_per_contract": round(applied_overlay_adjustment * calculation_multiplier, 2) if has_contract_multiplier else None,
                "final_score": round(score, 2),
            },
            "scenario_distribution": [point.to_dict() for point in scenarios],
            "notes": [
                "Touch, finishing-ITM, and profit probabilities use one common carry-drift contractual scenario distribution.",
                "Touch probability uses a Brownian-bridge estimate between the same simulated endpoints.",
                "Profit probability is contractual P&L at expiration after the stated entry premium and excludes model overlays.",
                (
                    "Contractual expiry expected value excludes direction and advisory volatility overlays."
                    if contractual_only else
                    "Expiry expected value includes advisory surface and variance-premium overlays. Event IV crush affects the option mark only after the event and before expiry."
                ),
                "All probabilities are model estimates, are not empirically calibrated, and are not a win-rate guarantee.",
                "The scenario grid spans six standard deviations in both tails; confidence grades require empirical calibration and are withheld.",
            ],
        }
        # Executable Net EV after explicit slippage and commission (never fabricate 0.0).
        slippage_val = self._coerce_optional_float(slippage_per_contract)
        commission_val = self._coerce_optional_float(commission_per_contract)
        if (
            has_contract_multiplier
            and slippage_val is not None and commission_val is not None
            and slippage_val >= 0 and commission_val >= 0
        ):
            total_cost = slippage_val + commission_val
            net_ev = expected_value_per_contract - total_cost
            capital_contract = return_capital_per_share * calculation_multiplier if return_capital_per_share > 0 else None
            result["net_ev_after_costs_per_contract"] = round(net_ev, 2)
            result["net_expected_return_ratio"] = (
                round(net_ev / capital_contract, 4) if capital_contract and capital_contract > 0 else None
            )
            result["explicit_costs_per_contract"] = round(total_cost, 2)
            result["cost_basis_status"] = "complete"
        else:
            result["net_ev_after_costs_per_contract"] = None
            result["net_expected_return_ratio"] = None
            result["explicit_costs_per_contract"] = None
            result["cost_basis_status"] = "excluded_missing_cost_inputs"

        # Greek diagnostics (daily Gamma/Theta breakeven move, Theta %, Vega sensitivity).
        days_to_event_val = self._coerce_optional_float((event_volatility_context or {}).get("days_to_event"))
        result["greek_diagnostics"] = self.compute_greek_breakeven_metrics(
            theta_daily=theta_daily,
            gamma=gamma,
            vega=vega,
            premium=premium,
            spot=current_price,
            iv_rank=iv_rank,
            days_to_event=days_to_event_val,
        )

        # Optional market-implied butterfly RND comparison (M-08: forward risk_free_rate & horizon_years).
        if isinstance(implied_rnd, dict):
            result["implied_rnd_comparison"] = self.evaluate_ev_from_rnd(
                implied_rnd,
                strike=strike,
                premium=premium,
                option_type=option_kind,
                strategy_type=strategy_type,
                contract_multiplier=resolved_multiplier if has_contract_multiplier else None,
                risk_free_rate=r_val,
                horizon_years=horizon_years,
            )
        else:
            result["implied_rnd_comparison"] = {"status": "unavailable", "reason": "no_implied_rnd_supplied"}
        if holding_horizons_days:
            horizons = []
            days_to_event = self._coerce_optional_float((event_volatility_context or {}).get("days_to_event"))
            for horizon in sorted({
                int(value)
                for value in holding_horizons_days
                if int(value) > 0 and int(value) <= max(int(days_to_expiration), 0)
            }):
                if horizon == days_to_expiration:
                    item = {
                        "expected_value_per_contract": result["expected_value_per_contract"],
                        "probability_of_profit": result["probability_of_profit"],
                        "probability_of_touch": result["probability_of_touch"],
                        "payoff_p50_per_contract": result["payoff_p50_per_contract"],
                        "valuation_method": "expiry_intrinsic",
                        "remaining_years": 0.0,
                        "expected_time_value_per_share": 0.0,
                        "event_volatility_adjustment_per_contract": result["event_volatility_adjustment_per_contract"],
                    }
                else:
                    elapsed_years = horizon_years * horizon / days_to_expiration
                    # A date without an event time cannot prove an event-day exit is post-event.
                    after_event = days_to_event is not None and 0 <= days_to_event < horizon
                    holding_multiplier = (
                        1.0 if contractual_only else
                        volatility_multiplier if after_event else
                        regime_context["volatility_multiplier_before_event"]
                    )
                    holding_scenarios = self._scenario_grid(
                        current_price=current_price,
                        annualized_volatility=underlying_volatility,
                        days_to_expiration=horizon,
                        direction_bias=valuation_direction_bias,
                        direction_strength=valuation_direction_strength,
                        target_price=valuation_target_price,
                        volatility_multiplier=holding_multiplier,
                        time_basis=time_basis,
                        time_to_expiration_years=elapsed_years,
                        risk_free_rate=r_val,
                        dividend_yield=q_val,
                        borrow_rate=b_val,
                    )
                    item = self._value_holding_scenarios(
                        holding_scenarios,
                        strike=strike,
                        premium=premium,
                        option_kind=option_kind,
                        side=side,
                        remaining_years=horizon_years - elapsed_years,
                        annualized_volatility=underlying_volatility,
                        event_iv_crush=0.0 if contractual_only else (regime_context["event_iv_crush"] if after_event else 0.0),
                        overlay_adjustment=0.0 if contractual_only else overlay_adjustment,
                        contract_multiplier=resolved_multiplier if has_contract_multiplier else None,
                        risk_free_rate=r_val,
                        dividend_yield=q_val,
                        borrow_rate=b_val,
                        elapsed_years=elapsed_years,
                    )
                    item["probability_of_touch"] = round(
                        self._probability_of_touch(
                            holding_scenarios, current_price, strike, option_kind,
                            underlying_volatility * holding_multiplier, elapsed_years,
                        ),
                        4,
                    )
                horizons.append({"days": horizon, **item})
            result["holding_horizon_scenarios"] = horizons
        return result
