"""Position lifecycle checks for existing single-leg option positions."""

from __future__ import annotations

import logging
import math
from typing import Any, Dict, Optional
from calculation_layer.module16_greeks import calendar_day_theta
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
        *,
        position_side: str = "long",
        take_profit_pct: float | None = None,
        roll_dte: int | None = None,
    ) -> Dict[str, Any]:
        """Review an existing long or short position using its closing quote."""
        option_type = {"CALL": "C", "PUT": "P"}.get(str(option_type).upper(), str(option_type).upper())
        position_side = str(position_side).lower()
        if position_side not in {"long", "short"} or option_type not in {"C", "P"}:
            raise ValueError("Specify long or short and C or P for the position.")
        is_short = position_side == "short"
        position_sign = -1 if is_short else 1
        take_profit_pct = self._safe_float(take_profit_pct)
        if take_profit_pct is not None and take_profit_pct <= 0:
            raise ValueError("take_profit_pct must be positive")
        if roll_dte is not None and roll_dte <= 0:
            raise ValueError("roll_dte must be positive")
        current_price = self._safe_float(current_price) or 0.0
        strike = self._safe_float(strike) or 0.0
        premium = self._safe_float(premium)
        premium_known = premium is not None and premium > 0
        dte_raw = self._safe_float(days_to_expiry)
        dte_known = dte_raw is not None
        days_to_expiry = int(dte_raw) if dte_known else None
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
        valid_pair = bid is not None and ask is not None and 0 <= bid <= ask and ask > 0
        mid = (bid + ask) / 2.0 if valid_pair else None
        exit_quote_side = "ask" if is_short else "bid"
        closing_quote = ask if is_short else bid
        quote_type = self._safe_int(contract_quote.get("market_data_type"))
        quote_freshness = str(contract_quote.get("freshness") or "").lower()
        crosses = bid is not None and ask is not None and ask < bid
        fresh_unknown = quote_freshness == "unknown"
        wide_spread = self._spread_pct(bid, ask)
        spread_too_wide = wide_spread is not None and wide_spread > 60.0
        degraded = (
            quote_type in {2, 3, 4}
            or quote_freshness in {"stale", "expired"}
            or fresh_unknown
            or contract_quote.get("bid_ask_estimated") is True
            or spread_too_wide
        )
        exit_value = (
            closing_quote
            if valid_pair and closing_quote is not None and closing_quote > 0 and not crosses and not degraded
            else None
        )

        unrealized_pnl = None
        unrealized_pnl_pct = None
        if exit_value is not None and premium_known:
            unrealized_pnl = position_sign * (exit_value - premium)
            unrealized_pnl_pct = unrealized_pnl / premium * 100.0

        delta = self._first_number(greeks.get("delta"), contract_quote.get("delta"))
        gamma = self._first_number(greeks.get("gamma"), contract_quote.get("gamma"))
        theta_inputs = greeks if greeks.get("theta") is not None else contract_quote
        raw_theta = self._safe_float(theta_inputs.get("theta"))
        theta = calendar_day_theta(
            raw_theta, theta_inputs.get("theta_day_count_basis"),
            verified=theta_inputs.get("theta_day_count_basis_verified") is True,
        )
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

        action_score = 0
        reasoning = []

        if days_to_expiry is None:
            reasoning.append("Days to expiry is unavailable; expiry-risk scoring is withheld.")
        elif days_to_expiry < 7:
            action_score += 3
            reasoning.append(f"Only {days_to_expiry} days remain; gamma/theta risk is high.")
        elif days_to_expiry < 30:
            action_score += 1
            reasoning.append(f"{days_to_expiry} days remain; time decay is now material.")

        if not is_short:
            if is_otm and strike_move_ratio is not None and strike_move_ratio > 1.0:
                action_score += 2
                reasoning.append(f"Strike is {strike_move_ratio:.2f}x the modeled 68% move from spot.")
            if is_otm and breakeven_move_ratio is not None and breakeven_move_ratio > 1.15:
                action_score += 2
                reasoning.append(f"Breakeven is {breakeven_move_ratio:.2f}x the modeled 68% move from spot.")
        elif not is_otm:
            action_score += 2
            reasoning.append("The short option is at or in the money. Review possible exercise and assignment.")

        if delta is not None:
            abs_delta = abs(delta)
            if not is_short and is_otm and abs_delta < 0.25:
                action_score += 1
                reasoning.append(f"The long option has low directional sensitivity (Delta {delta:.3f}).")
            elif abs_delta >= 0.45:
                action_score += 1 if is_short else -1
                reasoning.append(f"Delta {delta:.3f} represents material directional exposure.")

        position_theta = position_sign * theta if theta is not None else None
        theta_per_contract = (
            position_theta * multiplier if position_theta is not None and multiplier is not None
            else None
        )
        theta_pct_per_day = (
            position_theta / exit_value * 100.0
            if exit_value is not None and position_theta is not None else None
        )
        if theta_pct_per_day is not None and theta_pct_per_day <= -3.0:
            action_score += 1
            reasoning.append(f"Theta drag is {abs(theta_pct_per_day):.1f}% of the current closing quote per day.")

        if unrealized_pnl_pct is not None:
            if unrealized_pnl_pct <= -55.0:
                action_score += 2
                reasoning.append(f"Position is down {abs(unrealized_pnl_pct):.1f}% of entry premium using the closing quote.")
            elif unrealized_pnl_pct <= -30.0:
                action_score += 1
                reasoning.append(f"Position is down {abs(unrealized_pnl_pct):.1f}% of entry premium.")

        if spread_pct is not None and spread_pct >= 12.0:
            action_score += 1
            reasoning.append(f"Bid/ask spread is wide at {spread_pct:.1f}%; exits may be costly.")
        elif spread_pct is not None and spread_pct <= 8.0:
            reasoning.append(f"Bid/ask spread is tradable at {spread_pct:.1f}%.")

        technical_direction = str(technical_context.get("combined_direction") or "").lower()
        technical_confidence = str(technical_context.get("confidence") or "").lower()
        favors_upside = (option_type == "C") != is_short
        adverse_direction = {"put", "bearish"} if favors_upside else {"call", "bullish"}
        if technical_direction in adverse_direction and technical_confidence == "high":
            action_score += 2
            reasoning.append(f"The technical direction conflicts with this {position_side} position.")

        volume_trend = self._safe_float(volume_context.get("volume_trend"))
        if volume_trend is not None and volume_trend > 50:
            reasoning.append(f"Underlying volume trend is elevated ({volume_trend:.1f}%), so reversal risk is path-dependent.")

        take_profit_hit = (
            unrealized_pnl_pct >= take_profit_pct
            if unrealized_pnl_pct is not None and take_profit_pct is not None else None
        )
        roll_due = (
            (0 < days_to_expiry <= roll_dte)
            if (roll_dte is not None and days_to_expiry is not None)
            else None
        )
        if days_to_expiry is not None and days_to_expiry < 0:
            recommendation = "Review expiry settlement"
        elif take_profit_hit:
            recommendation = "Review take profit"
            reasoning.append(f"The estimated P/L meets the {take_profit_pct:g}% take-profit target.")
        elif roll_due:
            recommendation = "Review close or roll" if action_score >= 4 else "Review roll"
            reasoning.append("The roll window is open. Assess the replacement contract and net premium before deciding.")
        elif action_score >= 6:
            recommendation = "Close"
        elif action_score >= 4:
            recommendation = "Trim / Close into strength" if not is_short else "Review reducing short exposure"
        elif action_score <= 0:
            recommendation = "Hold"
        else:
            recommendation = "Hold only with trigger"

        if exit_value is None:
            reasoning.append(f"A usable closing {exit_quote_side.upper()} is unavailable; quote-based P/L is withheld.")
        if raw_theta is not None and theta is None:
            reasoning.append("The daily Theta basis is unverified.")

        if not reasoning:
            reasoning.append("No major position-management trigger was detected.")
        if not premium_known:
            reasoning.append("Entry premium was not supplied; breakeven and entry-based P/L are unavailable.")

        return {
            "ticker": ticker,
            "strike": strike,
            "option_type": option_type,
            "position_side": position_side,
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
                "exit_quote_side": exit_quote_side,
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
                "theta": position_theta,
                "raw_option_theta": raw_theta,
                "theta_day_count_basis": "365 calendar days" if theta is not None else None,
                "theta_per_contract": theta_per_contract,
                "theta_pct_of_current_close_quote_per_day": theta_pct_per_day,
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
            "management": {
                "take_profit_pct_of_entry_premium": take_profit_pct,
                "take_profit_triggered": take_profit_hit,
                "roll_calendar_dte": roll_dte,
                "roll_review_due": roll_due,
                "time_management_21dte_due": bool(is_short and days_to_expiry is not None and 0 < days_to_expiry <= 21),
                "suggested_management_notes": [
                    note for note in (
                        "短倉進入 21 DTE 時間管理窗口，建議評估止盈或 Roll。" if (is_short and days_to_expiry is not None and 0 < days_to_expiry <= 21) else None,
                        "短倉參考：可留意 50% 權利金獲利止盈紀律（須視流動性與事件風險調整）。" if is_short else "買方參考：可評估分批止盈與 Theta 衰減管理。",
                    ) if note
                ],
            },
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
