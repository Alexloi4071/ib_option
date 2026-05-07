"""Unified expected value engine for option trade evaluation."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, List, Optional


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
    """Evaluate option value using a small subjective scenario tree."""

    def __init__(self, contract_multiplier: int = 100) -> None:
        self.contract_multiplier = contract_multiplier

    @staticmethod
    def _clamp(value: float, low: float, high: float) -> float:
        return max(low, min(high, value))

    @staticmethod
    def _normal_pdf(x: float) -> float:
        return math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)

    def _build_z_points(self) -> List[float]:
        return [-2.0, -1.0, -0.5, 0.0, 0.5, 1.0, 2.0]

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

    def _scenario_grid(
        self,
        *,
        current_price: float,
        annualized_volatility: float,
        days_to_expiration: int,
        direction_bias: str,
        direction_strength: Optional[float],
        target_price: Optional[float] = None,
    ) -> List[ScenarioPoint]:
        horizon_years = max(1, int(days_to_expiration)) / 252.0
        sigma_t = max(0.0001, float(annualized_volatility)) * math.sqrt(horizon_years)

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
    ) -> Dict[str, Any]:
        """Return expected value, probability, and scenario detail for a trade."""
        option_kind = str(option_type or "").lower()
        if option_kind not in {"call", "put"}:
            return {
                "status": "unavailable",
                "reason": "option_type must be call or put",
                "model_name": "ensemble_expected_value",
            }

        if current_price <= 0 or strike <= 0 or premium < 0 or days_to_expiration <= 0:
            return {
                "status": "unavailable",
                "reason": "insufficient inputs for expected value evaluation",
                "model_name": "ensemble_expected_value",
            }

        scenarios = self._scenario_grid(
            current_price=current_price,
            annualized_volatility=max(0.0001, float(annualized_volatility)),
            days_to_expiration=days_to_expiration,
            direction_bias=direction_bias,
            direction_strength=direction_strength,
            target_price=target_price,
        )

        side = "long" if str(strategy_type).lower().startswith("long") else "short"
        total_expected_terminal_value = 0.0
        total_expected_payoff = 0.0
        total_profit_probability = 0.0
        total_itm_probability = 0.0

        for point in scenarios:
            if option_kind == "call":
                intrinsic = max(point.terminal_price - strike, 0.0)
                itm = point.terminal_price > strike
            else:
                intrinsic = max(strike - point.terminal_price, 0.0)
                itm = point.terminal_price < strike

            if side == "long":
                payoff = intrinsic - premium
            else:
                payoff = premium - intrinsic

            point.intrinsic_value_per_share = intrinsic
            point.payoff_per_share = payoff
            total_expected_terminal_value += point.probability * intrinsic
            total_expected_payoff += point.probability * payoff
            total_profit_probability += point.probability if payoff > 0 else 0.0
            total_itm_probability += point.probability if itm else 0.0

        contract_multiplier = int(contract_multiplier or self.contract_multiplier)
        expected_value_per_share = total_expected_payoff
        expected_value_per_contract = expected_value_per_share * contract_multiplier
        expected_terminal_value_per_share = total_expected_terminal_value
        expected_terminal_value_per_contract = expected_terminal_value_per_share * contract_multiplier

        premium_per_contract = premium * contract_multiplier
        if premium_per_contract > 0:
            expected_return_ratio = expected_value_per_contract / premium_per_contract
        else:
            expected_return_ratio = 0.0

        score = 50.0 + (expected_return_ratio * 35.0) + ((total_profit_probability - 0.5) * 35.0)
        score = self._clamp(score, 0.0, 100.0)

        if expected_value_per_contract > 0:
            thesis = "positive expected value"
        elif expected_value_per_contract < 0:
            thesis = "negative expected value"
        else:
            thesis = "flat expected value"

        if total_profit_probability >= 0.7:
            confidence = "High"
        elif total_profit_probability >= 0.55:
            confidence = "Medium"
        else:
            confidence = "Low"

        return {
            "status": "available",
            "model_name": "ensemble_expected_value",
            "direction_bias": direction_bias,
            "days_to_expiration": days_to_expiration,
            "annualized_volatility": round(float(annualized_volatility), 6),
            "expected_terminal_value_per_share": round(expected_terminal_value_per_share, 6),
            "expected_terminal_value_per_contract": round(expected_terminal_value_per_contract, 2),
            "expected_value_per_share": round(expected_value_per_share, 6),
            "expected_value_per_contract": round(expected_value_per_contract, 2),
            "premium_per_share": round(float(premium), 6),
            "premium_per_contract": round(premium_per_contract, 2),
            "expected_return_ratio": round(expected_return_ratio, 4),
            "probability_of_profit": round(total_profit_probability, 4),
            "probability_of_finishing_itm": round(total_itm_probability, 4),
            "expected_move_pct": round(
                ((expected_terminal_value_per_share / current_price) - 1.0) * 100.0 if current_price > 0 else 0.0,
                2,
            ),
            "score": round(score, 2),
            "confidence": confidence,
            "thesis": thesis,
            "scenario_distribution": [point.to_dict() for point in scenarios],
            "notes": [
                "Scenario tree uses a lognormal terminal-price approximation.",
                "Premium is treated as the current trade entry/exit quote.",
                "Directional bias is inferred from the trade structure and target price.",
            ],
        }
