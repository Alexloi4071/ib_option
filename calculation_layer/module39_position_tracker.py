"""Position lifecycle checks for existing single-leg option positions."""

from __future__ import annotations

import logging
import math
from typing import Any, Dict, Optional
from utils.options_calendar import theta_basis_metadata, theta_per_calendar_day
from utils.option_contract_terms import resolve_contract_multiplier

logger = logging.getLogger(__name__)


class PositionTracker:
    """Evaluate an existing option position using live quote, Greeks, and expected move."""

    def evaluate_position(
        self,
        ticker: str,
        current_price: float,
        strike: float,
        option_type: str,
        days_to_expiry: int,
        premium: float | None,
        greeks: Dict[str, float],
        dark_pool_data: Dict[str, Any] = None,
        contract_quote: Dict[str, Any] | None = None,
        contract_multiplier: int | float | str | None = None,
        expected_move_context: Dict[str, Any] | None = None,
        technical_context: Dict[str, Any] | None = None,
        volume_context: Dict[str, Any] | None = None,
    ) -> Dict[str, Any]:
        """Return Hold/Trim/Close/Roll guidance for an existing long option."""
        option_type = str(option_type or "C").upper()
        current_price = self._safe_float(current_price) or 0.0
        strike = self._safe_float(strike) or 0.0
        premium = self._safe_float(premium)
        premium_known = premium is not None and premium > 0
        days_to_expiry = int(self._safe_float(days_to_expiry) or 0)
        greeks = greeks or {}
        contract_quote = contract_quote or {}
        multiplier, multiplier_status = resolve_contract_multiplier(
            contract_multiplier,
            contract_quote,
        )
        expected_move_context = expected_move_context or {}
        technical_context = technical_context or {}
        volume_context = volume_context or {}

        logger.info("[Phase 5] Evaluating existing position: %s %.2f %s", ticker, strike, option_type)

        if option_type == "C":
            breakeven = strike + premium if premium_known else None
            distance_to_strike = self._pct_distance(strike, current_price)
            distance_to_breakeven = self._pct_distance(breakeven, current_price) if breakeven is not None else None
            is_otm = current_price < strike
        else:
            breakeven = strike - premium if premium_known else None
            distance_to_strike = self._pct_distance(current_price, strike)
            distance_to_breakeven = self._pct_distance(current_price, breakeven) if breakeven is not None else None
            is_otm = current_price > strike

        bid = self._safe_float(contract_quote.get("bid"))
        ask = self._safe_float(contract_quote.get("ask"))
        mark = self._first_number(
            contract_quote.get("markPrice"),
            contract_quote.get("mark_price"),
            contract_quote.get("lastPrice"),
            contract_quote.get("last_price"),
        )
        mid = (bid + ask) / 2.0 if bid is not None and ask is not None else mark
        exit_value = bid if bid is not None and bid >= 0 else mid

        unrealized_pnl = None
        unrealized_pnl_pct = None
        if exit_value is not None and premium_known:
            unrealized_pnl = exit_value - premium
            unrealized_pnl_pct = unrealized_pnl / premium * 100.0

        delta = self._first_number(greeks.get("delta"), contract_quote.get("delta")) or 0.0
        gamma = self._first_number(greeks.get("gamma"), contract_quote.get("gamma")) or 0.0
        if theta_per_calendar_day(greeks) is not None:
            theta_quote = greeks
        elif theta_per_calendar_day(contract_quote) is not None:
            theta_quote = contract_quote
        elif self._first_number(greeks.get("theta")) is not None:
            theta_quote = greeks
        else:
            theta_quote = contract_quote
        raw_theta = self._first_number(theta_quote.get("theta"))
        theta = theta_per_calendar_day(theta_quote)
        vega = self._first_number(greeks.get("vega"), contract_quote.get("vega"))
        iv_percent = self._first_number(
            contract_quote.get("implied_volatility_percent"),
            contract_quote.get("impliedVolatility"),
            contract_quote.get("implied_volatility"),
        )
        open_interest = self._safe_int(
            contract_quote.get("openInterest", contract_quote.get("open_interest"))
        )
        volume = self._safe_int(contract_quote.get("volume"))
        spread_pct = self._spread_pct(bid, ask)

        expected_move = self._safe_float(expected_move_context.get("one_sigma_move"))
        upper_68 = self._safe_float(expected_move_context.get("upper_68"))
        lower_68 = self._safe_float(expected_move_context.get("lower_68"))
        strike_move_ratio = self._move_ratio(strike, current_price, expected_move)
        breakeven_move_ratio = (
            self._move_ratio(breakeven, current_price, expected_move)
            if breakeven is not None else None
        )

        dp_ratio = 0.0
        if dark_pool_data:
            dp_ratio = self._safe_float(dark_pool_data.get("dp_ratio")) or 0.0

        recommendation = "Hold"
        action_score = 0
        reasoning = []

        if days_to_expiry < 7:
            action_score += 3
            reasoning.append(f"Only {days_to_expiry} days remain; gamma/theta risk is high.")
        elif days_to_expiry < 30:
            action_score += 1
            reasoning.append(f"{days_to_expiry} days remain; time decay is now material.")

        if is_otm and strike_move_ratio is not None and strike_move_ratio > 1.0:
            action_score += 2
            reasoning.append(
                f"Strike is {strike_move_ratio:.2f}x the 68% expected move from spot."
            )
        if is_otm and breakeven_move_ratio is not None and breakeven_move_ratio > 1.15:
            action_score += 2
            reasoning.append(
                f"Breakeven is {breakeven_move_ratio:.2f}x the 68% expected move from spot."
            )

        abs_delta = abs(delta)
        if is_otm and abs_delta < 0.25:
            action_score += 1
            reasoning.append(f"Delta is low ({delta:.3f}); position is now a low-probability convexity ticket.")
        elif abs_delta >= 0.45:
            action_score -= 1
            reasoning.append(f"Delta is still meaningful ({delta:.3f}); directional exposure remains alive.")

        theta_per_contract = (
            theta * multiplier
            if theta is not None and multiplier_status == 'valid' and multiplier is not None
            else None
        )
        if premium_known and premium > 0 and theta is not None and theta < 0:
            theta_pct_per_day = abs(theta) / premium * 100.0
            if theta_pct_per_day >= 3.0:
                action_score += 1
                reasoning.append(f"Theta drag is high at about {theta_pct_per_day:.1f}% of entry premium per calendar day.")
        else:
            theta_pct_per_day = None

        if unrealized_pnl_pct is not None:
            if unrealized_pnl_pct <= -55.0:
                action_score += 2
                reasoning.append(f"Position is down {abs(unrealized_pnl_pct):.1f}% using executable exit value.")
            elif unrealized_pnl_pct <= -30.0:
                action_score += 1
                reasoning.append(f"Position is down {abs(unrealized_pnl_pct):.1f}%; define a recovery trigger.")

        if spread_pct is not None and spread_pct >= 12.0:
            action_score += 1
            reasoning.append(f"Bid/ask spread is wide at {spread_pct:.1f}%; exits may be costly.")
        elif spread_pct is not None and spread_pct <= 8.0:
            reasoning.append(f"Bid/ask spread is tradable at {spread_pct:.1f}%.")

        technical_direction = str(technical_context.get("combined_direction") or "").lower()
        technical_confidence = str(technical_context.get("confidence") or "").lower()
        if option_type == "C" and technical_direction == "put" and technical_confidence == "high":
            action_score += 2
            reasoning.append("Technical model is high-confidence bearish, which conflicts with a long call.")
        elif option_type == "P" and technical_direction == "call" and technical_confidence == "high":
            action_score += 2
            reasoning.append("Technical model is high-confidence bullish, which conflicts with a long put.")

        volume_trend = self._safe_float(volume_context.get("volume_trend"))
        if volume_trend is not None and volume_trend > 50:
            reasoning.append(f"Underlying volume trend is elevated ({volume_trend:.1f}%), so reversal risk is path-dependent.")

        if action_score >= 6:
            recommendation = "Close"
        elif action_score >= 4:
            recommendation = "Trim / Close into strength"
        elif action_score <= 0:
            recommendation = "Hold"
        else:
            recommendation = "Hold only with trigger"

        if not reasoning:
            reasoning.append("No major position-management trigger was detected.")
        if not premium_known:
            reasoning.append("Entry premium was not supplied; breakeven and entry-based P/L are unavailable.")

        return {
            "ticker": ticker,
            "strike": strike,
            "option_type": option_type,
            "days_to_expiry": days_to_expiry,
            "current_price": current_price,
            "premium": premium if premium_known else None,
            "breakeven": breakeven,
            "distance_to_strike_pct": distance_to_strike,
            "distance_to_breakeven_pct": distance_to_breakeven,
            "is_otm": is_otm,
            "contract_quote": {
                "bid": bid,
                "ask": ask,
                "mid": mid,
                "mark": mark,
                "exit_value": exit_value,
                "spread_pct": spread_pct,
                "volume": volume,
                "open_interest": open_interest,
                "iv_percent": iv_percent,
                "market_data_type": contract_quote.get("market_data_type"),
                "data_quality": contract_quote.get("data_quality"),
                "greeks_source_effective": contract_quote.get("greeks_source_effective") or contract_quote.get("greeks_source"),
            },
            "pnl": {
                "unrealized_pnl_per_share": unrealized_pnl,
                "unrealized_pnl_pct": unrealized_pnl_pct,
                "unrealized_pnl_per_contract": (
                    unrealized_pnl * multiplier
                    if unrealized_pnl is not None
                    and multiplier_status == 'valid'
                    and multiplier is not None
                    else None
                ),
            },
            "greeks": {
                "delta": delta,
                "gamma": gamma,
                "theta": raw_theta,
                **theta_basis_metadata(theta_quote),
                "theta_per_calendar_day": theta,
                "theta_per_contract": theta_per_contract,
                "theta_pct_of_entry_per_day": theta_pct_per_day,
                "vega": vega,
            },
            "contract_terms": {
                "multiplier": multiplier if multiplier_status == 'valid' else None,
                "multiplier_status": multiplier_status,
            },
            "expected_move_context": {
                **expected_move_context,
                "strike_move_ratio": strike_move_ratio,
                "breakeven_move_ratio": breakeven_move_ratio,
                "inside_68_range": (
                    lower_68 is not None
                    and upper_68 is not None
                    and lower_68 <= strike <= upper_68
                ),
            },
            "technical_context": technical_context,
            "volume_context": volume_context,
            "dark_pool_ratio": dp_ratio,
            "action_score": action_score,
            "recommendation": recommendation,
            "reasoning": reasoning,
        }

    @staticmethod
    def _safe_float(value: Any) -> Optional[float]:
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        if math.isnan(number) or math.isinf(number):
            return None
        return number

    @classmethod
    def _first_number(cls, *values: Any) -> Optional[float]:
        for value in values:
            number = cls._safe_float(value)
            if number is not None:
                return number
        return None

    @classmethod
    def _safe_int(cls, value: Any) -> Optional[int]:
        number = cls._safe_float(value)
        if number is None:
            return None
        return int(number)

    @staticmethod
    def _pct_distance(target: float, current_price: float) -> Optional[float]:
        if current_price <= 0:
            return None
        return max(0.0, (target - current_price) / current_price * 100.0)

    @staticmethod
    def _spread_pct(bid: Optional[float], ask: Optional[float]) -> Optional[float]:
        if bid is None or ask is None or bid < 0 or ask <= 0:
            return None
        mid = (bid + ask) / 2.0
        if mid <= 0:
            return None
        return (ask - bid) / mid * 100.0

    @staticmethod
    def _move_ratio(target: float, current_price: float, expected_move: Optional[float]) -> Optional[float]:
        if expected_move is None or expected_move <= 0:
            return None
        return abs(target - current_price) / expected_move
