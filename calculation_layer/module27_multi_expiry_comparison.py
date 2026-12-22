"""
Module 27: multi-expiry comparison and expiry selection.
"""

from __future__ import annotations

import logging
import math
import statistics
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple

from calculation_layer.event_volatility_context import build_event_volatility_context
from calculation_layer.ibkr_quote_quality import assess_ibkr_quote
from calculation_layer.module16_greeks import calendar_day_theta
from calculation_layer.volatility_units import (
    MAX_DECIMAL_VOL,
    decimal_field_to_percent,
    decimal_vol,
    percent_field_to_decimal,
)
from utils.option_contract_terms import resolve_contract_multiplier

logger = logging.getLogger(__name__)


class MultiExpiryAnalyzer:
    """Compare expirations for long and short option strategies."""

    def __init__(self) -> None:
        self.analysis_date = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    @staticmethod
    def _coerce_optional_float(value: Any) -> Optional[float]:
        try:
            numeric_value = float(value)
        except (TypeError, ValueError):
            return None
        if math.isnan(numeric_value) or math.isinf(numeric_value):
            return None
        return numeric_value

    @classmethod
    def _has_valid_number(cls, value: Any, allow_zero: bool = True) -> bool:
        numeric_value = cls._coerce_optional_float(value)
        if numeric_value is None:
            return False
        return allow_zero or numeric_value != 0.0

    @staticmethod
    def _clamp_score(value: float) -> int:
        return int(max(0, min(100, round(value))))

    @staticmethod
    def _grade_from_score(score: float) -> str:
        if score >= 80:
            return "A"
        if score >= 65:
            return "B"
        if score >= 50:
            return "C"
        if score >= 35:
            return "D"
        return "F"

    def _normalize_volatility_context(
        self,
        volatility_context: Optional[Dict[str, Any]],
    ) -> Dict[str, Any]:
        volatility_context = volatility_context or {}
        historical_volatility = self._coerce_optional_float(
            volatility_context.get("historical_volatility")
        )
        if historical_volatility is None:
            historical_volatility_percent = self._coerce_optional_float(
                volatility_context.get("historical_volatility_percent")
            )
            if historical_volatility_percent is not None:
                historical_volatility = historical_volatility_percent / 100.0
        else:
            from calculation_layer.volatility_units import decimal_vol
            historical_volatility = decimal_vol(historical_volatility)

        return {
            "historical_volatility": (
                historical_volatility
                if historical_volatility is not None and historical_volatility > 0
                else None
            ),
            "iv_hv_ratio": self._coerce_optional_float(volatility_context.get("iv_hv_ratio")),
            "iv_rank": self._coerce_optional_float(volatility_context.get("iv_rank")),
            "iv_percentile": self._coerce_optional_float(volatility_context.get("iv_percentile")),
        }

    def _classify_variance_premium(
        self,
        ratio: Optional[float],
        strategy_type: str,
    ) -> Tuple[str, int, str]:
        if ratio is None or ratio <= 0:
            return (
                "unavailable",
                0,
                "Historical volatility context is unavailable for this expiry.",
            )

        is_long = strategy_type.startswith("long")
        if is_long:
            if ratio <= 0.85:
                return (
                    "cheap_vs_realized",
                    8,
                    f"IV/HV {ratio:.2f} keeps implied volatility cheap versus realized volatility.",
                )
            if ratio <= 1.00:
                return (
                    "slightly_cheap_vs_realized",
                    4,
                    f"IV/HV {ratio:.2f} is near or slightly below realized volatility.",
                )
            if ratio >= 1.35:
                return (
                    "very_rich_vs_realized",
                    -10,
                    f"IV/HV {ratio:.2f} makes long premium materially rich versus realized volatility.",
                )
            if ratio >= 1.15:
                return (
                    "rich_vs_realized",
                    -6,
                    f"IV/HV {ratio:.2f} makes long premium expensive versus realized volatility.",
                )
            return (
                "near_realized",
                0,
                f"IV/HV {ratio:.2f} is near fair value versus realized volatility.",
            )

        if ratio >= 1.35:
            return (
                "very_rich_vs_realized",
                10,
                f"IV/HV {ratio:.2f} keeps variance premium strongly in favor of short premium.",
            )
        if ratio >= 1.15:
            return (
                "rich_vs_realized",
                6,
                f"IV/HV {ratio:.2f} keeps variance premium supportive for short premium.",
            )
        if ratio <= 0.85:
            return (
                "cheap_vs_realized",
                -10,
                f"IV/HV {ratio:.2f} leaves little realized-volatility cushion for selling premium.",
            )
        if ratio <= 1.00:
            return (
                "slightly_cheap_vs_realized",
                -4,
                f"IV/HV {ratio:.2f} is only near realized volatility for a short-premium trade.",
            )
        return (
            "near_realized",
            0,
            f"IV/HV {ratio:.2f} is near fair value versus realized volatility.",
        )

    def _classify_term_structure_edge(
        self,
        gap_percent_points: Optional[float],
        strategy_type: str,
    ) -> Tuple[str, int, str]:
        if gap_percent_points is None:
            return (
                "unavailable",
                0,
                "Term-structure comparison is unavailable for this expiry.",
            )

        is_long = strategy_type.startswith("long")
        if is_long:
            if gap_percent_points <= -4.0:
                return (
                    "cheap_vs_curve",
                    6,
                    f"This expiry screens {abs(gap_percent_points):.1f} IV points cheaper than the curve median.",
                )
            if gap_percent_points <= -2.0:
                return (
                    "slightly_cheap_vs_curve",
                    3,
                    "This expiry screens modestly cheaper than the curve median.",
                )
            if gap_percent_points >= 4.0:
                return (
                    "rich_vs_curve",
                    -6,
                    f"This expiry screens {abs(gap_percent_points):.1f} IV points richer than the curve median.",
                )
            if gap_percent_points >= 2.0:
                return (
                    "slightly_rich_vs_curve",
                    -3,
                    "This expiry screens modestly richer than the curve median.",
                )
            return ("neutral_vs_curve", 0, "This expiry is near the curve median.")

        if gap_percent_points >= 4.0:
            return (
                "rich_vs_curve",
                6,
                f"This expiry screens {abs(gap_percent_points):.1f} IV points richer than the curve median.",
            )
        if gap_percent_points >= 2.0:
            return (
                "slightly_rich_vs_curve",
                3,
                "This expiry screens modestly richer than the curve median.",
            )
        if gap_percent_points <= -4.0:
            return (
                "cheap_vs_curve",
                -6,
                f"This expiry screens {abs(gap_percent_points):.1f} IV points cheaper than the curve median.",
            )
        if gap_percent_points <= -2.0:
            return (
                "slightly_cheap_vs_curve",
                -3,
                "This expiry screens modestly cheaper than the curve median.",
            )
        return ("neutral_vs_curve", 0, "This expiry is near the curve median.")

    @staticmethod
    def _curve_regime_from_slope(slope_percent_points: Optional[float]) -> str:
        if slope_percent_points is None:
            return "unavailable"
        if slope_percent_points >= 3.0:
            return "upward_sloping"
        if slope_percent_points <= -3.0:
            return "inverted"
        return "flat"

    def _build_curve_note(
        self,
        regime: str,
        slope_percent_points: Optional[float],
    ) -> str:
        magnitude = abs(slope_percent_points or 0.0)
        if regime == "upward_sloping":
            return f"Back expiries are about {magnitude:.1f} IV points richer than front expiries."
        if regime == "inverted":
            return f"Front expiries are about {magnitude:.1f} IV points richer than back expiries."
        if regime == "flat":
            return "The IV term structure is relatively flat across analyzed expiries."
        return "The IV term structure could not be estimated from the analyzed expiries."

    def _enrich_volatility_context(
        self,
        comparison_table: List[Dict[str, Any]],
        strategy_type: str,
        volatility_context: Optional[Dict[str, Any]],
    ) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
        normalized_context = self._normalize_volatility_context(volatility_context)
        earnings_date = (volatility_context or {}).get("earnings_date")
        valuation_date = (volatility_context or {}).get("valuation_date")
        underlying_type = str((volatility_context or {}).get("underlying_type") or "equity")
        iv_points = [
            self._coerce_optional_float(item.get("iv"))
            for item in comparison_table
            if self._has_valid_number(item.get("iv"), allow_zero=False)
        ]
        iv_points = [value for value in iv_points if value is not None and value > 0]
        median_iv = statistics.median(iv_points) if iv_points else None

        rows_with_iv = [
            item for item in comparison_table
            if self._has_valid_number(item.get("iv"), allow_zero=False)
        ]
        rows_with_iv = sorted(rows_with_iv, key=lambda item: item.get("days", 0) or 0)
        front_iv = self._coerce_optional_float(rows_with_iv[0].get("iv")) if rows_with_iv else None
        back_iv = self._coerce_optional_float(rows_with_iv[-1].get("iv")) if rows_with_iv else None
        slope_percent_points = None
        if front_iv is not None and back_iv is not None:
            slope_percent_points = back_iv - front_iv
        curve_regime = self._curve_regime_from_slope(slope_percent_points)

        enriched_table: List[Dict[str, Any]] = []
        historical_volatility = normalized_context.get("historical_volatility")
        for item in comparison_table:
            row = dict(item)
            base_score = float(row.get("score", 0) or 0)
            row_iv = self._coerce_optional_float(row.get("iv"))
            iv_decimal = percent_field_to_decimal(row_iv)

            iv_hv_ratio = None
            variance_gap = None
            variance_label = "unavailable"
            variance_adjustment = 0
            variance_note = "Historical volatility context is unavailable for this expiry."
            if historical_volatility is not None and historical_volatility > 0 and iv_decimal is not None:
                iv_hv_ratio = iv_decimal / historical_volatility
                variance_gap = row_iv - decimal_field_to_percent(historical_volatility)
                (
                    variance_label,
                    variance_adjustment,
                    variance_note,
                ) = self._classify_variance_premium(iv_hv_ratio, strategy_type)

            curve_gap = None
            curve_label = "unavailable"
            curve_adjustment = 0
            curve_note = "Term-structure comparison is unavailable for this expiry."
            if median_iv is not None and row_iv is not None:
                curve_gap = row_iv - median_iv
                (
                    curve_label,
                    curve_adjustment,
                    curve_note,
                ) = self._classify_term_structure_edge(curve_gap, strategy_type)

            event_context = build_event_volatility_context(
                earnings_date=earnings_date,
                valuation_date=valuation_date,
                days_to_expiration=row.get("calendar_days", row.get("days")),
                current_iv=iv_decimal,
                atm_iv_percent=row_iv,
                underlying_type=underlying_type,
            )
            event_adjustment = 0
            if event_context.get("passes_through_event"):
                crush_risk = str(event_context.get("vol_crush_risk") or "")
                if strategy_type.startswith("long"):
                    if crush_risk == "extreme":
                        event_adjustment = -12
                    elif crush_risk == "high":
                        event_adjustment = -8
                    elif crush_risk == "medium":
                        event_adjustment = -5
                    elif crush_risk == "moderate":
                        event_adjustment = -2
                else:
                    if crush_risk == "extreme":
                        event_adjustment = 8
                    elif crush_risk == "high":
                        event_adjustment = 5
                    elif crush_risk == "medium":
                        event_adjustment = 3
                    elif crush_risk == "moderate":
                        event_adjustment = 1

            final_score = self._clamp_score(base_score + variance_adjustment + curve_adjustment + event_adjustment)
            row["base_score"] = round(base_score, 2)
            row["score"] = final_score
            row["grade"] = self._grade_from_score(final_score)
            row["iv_hv_ratio"] = round(iv_hv_ratio, 4) if iv_hv_ratio is not None else None
            row["variance_premium_percent_points"] = (
                round(variance_gap, 2) if variance_gap is not None else None
            )
            row["variance_premium_label"] = variance_label
            row["variance_premium_note"] = variance_note
            row["variance_premium_score_adjustment"] = variance_adjustment
            row["term_structure_iv_gap_percent_points"] = (
                round(curve_gap, 2) if curve_gap is not None else None
            )
            row["term_structure_label"] = curve_label
            row["term_structure_note"] = curve_note
            row["term_structure_score_adjustment"] = curve_adjustment
            row["event_volatility_context"] = event_context
            row["event_volatility_score_adjustment"] = event_adjustment
            row["score_components"] = {
                "base_score": round(base_score, 2),
                "variance_premium_adjustment": variance_adjustment,
                "term_structure_adjustment": curve_adjustment,
                "event_volatility_adjustment": event_adjustment,
                "final_score": final_score,
            }
            enriched_table.append(row)

        curve_context = {
            "historical_volatility": round(historical_volatility, 6)
            if historical_volatility is not None
            else None,
            "historical_volatility_percent": round(historical_volatility * 100.0, 2)
            if historical_volatility is not None
            else None,
            "iv_rank": normalized_context.get("iv_rank"),
            "iv_percentile": normalized_context.get("iv_percentile"),
            "median_iv_percent": round(median_iv, 2) if median_iv is not None else None,
            "front_iv_percent": round(front_iv, 2) if front_iv is not None else None,
            "back_iv_percent": round(back_iv, 2) if back_iv is not None else None,
            "slope_percent_points": round(slope_percent_points, 2)
            if slope_percent_points is not None
            else None,
            "curve_regime": curve_regime,
            "curve_note": self._build_curve_note(curve_regime, slope_percent_points),
            "available_iv_points": len(iv_points),
            "earnings_date": earnings_date,
        }

        return enriched_table, curve_context

    @classmethod
    def _resolve_premium_details(
        cls,
        option_data: Dict[str, Any],
        entry_side: Optional[str] = None,
    ) -> Tuple[Optional[float], Optional[str]]:
        if entry_side not in {'ask', 'bid'}:
            entry_side = str(option_data.get('entry_quote_requirement') or 'ask').strip().lower()
        if entry_side not in {'ask', 'bid'}:
            entry_side = 'ask'
        quote_quality = assess_ibkr_quote(option_data)
        quote_warnings = set(quote_quality.get('warnings') or [])
        if (
            quote_quality.get('quote_freshness') not in {'fresh', 'observed_recent'}
            or quote_quality.get('bid_ask_estimated')
            or quote_warnings.intersection({
                'one_sided_or_missing_quote', 'crossed_market', 'quote_size_unavailable',
                'delayed_or_frozen_market_data', 'outside_rth',
                'non_executable_quote_condition', 'quote_freshness_unknown',
                'invalid_quote_timestamp', 'stale_quote',
            })
        ):
            return None, None

        required_quote_side = str(
            option_data.get("entry_quote_requirement") or ""
        ).strip().lower()
        if required_quote_side in {'ask', 'bid'} and required_quote_side != entry_side:
            return None, None
        if required_quote_side in {"ask", "bid"} and required_quote_side == entry_side:
            explicit_entry_price = cls._coerce_optional_float(
                option_data.get("entry_price", option_data.get("entryPrice"))
            )
            explicit_basis = str(
                option_data.get("entry_price_basis")
                or option_data.get("premium_basis")
                or ""
            ).strip().lower()
            executable_quote = cls._coerce_optional_float(
                option_data.get(required_quote_side)
            )
            if executable_quote is not None and executable_quote > 0:
                if (
                    explicit_entry_price is not None
                    and explicit_basis == required_quote_side
                    and abs(explicit_entry_price - executable_quote) <= 1e-6
                ):
                    return explicit_entry_price, required_quote_side
                return executable_quote, required_quote_side
            # Pipeline entries carry an explicit quote-side requirement.
            # Do not fall through to last/mark/mid when that quote is absent.
            return None, None

        executable_quote = cls._coerce_optional_float(option_data.get(entry_side))
        if executable_quote is not None and executable_quote > 0:
            return executable_quote, entry_side
        return None, None

    @classmethod
    def _extract_premium(cls, option_data: Dict[str, Any], entry_side: str = 'ask') -> Optional[float]:
        premium, _ = cls._resolve_premium_details(option_data, entry_side=entry_side)
        return premium

    def analyze_expirations(
        self,
        ticker: str,
        current_price: float,
        expiration_data: List[Dict[str, Any]],
        strategy_type: str = "long_call",
        max_expirations: int = 10,
        volatility_context: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Analyze expirations and rank the best candidate for the strategy."""
        try:
            if not expiration_data:
                return {
                    "status": "error",
                    "reason": "No expiration data provided.",
                }

            if len(expiration_data) > max_expirations:
                expiration_data = sorted(
                    expiration_data,
                    key=lambda item: item.get("days", 999),
                )[:max_expirations]

            result = {
                "status": "success",
                "ticker": ticker,
                "current_price": current_price,
                "strategy_type": strategy_type,
                "analysis_date": self.analysis_date,
                "expirations_analyzed": len(expiration_data),
                "expiration_details": [],
                "comparison_table": [],
                "recommendation": None,
                "volatility_curve_context": self._normalize_volatility_context(volatility_context),
            }

            batch_size = 5
            total_expirations = len(expiration_data)
            for batch_start in range(0, total_expirations, batch_size):
                batch_end = min(batch_start + batch_size, total_expirations)
                batch_data = expiration_data[batch_start:batch_end]

                for exp_data in batch_data:
                    exp_analysis = self._analyze_single_expiration(
                        exp_data,
                        current_price,
                        strategy_type,
                        time_to_expiration_years=exp_data.get("time_to_expiration_years"),
                    )
                    if not exp_analysis:
                        continue

                    result["expiration_details"].append(exp_analysis)
                    result["comparison_table"].append(
                        {
                            "expiration": exp_data.get("expiration"),
                            "days": exp_analysis.get("days"),
                            "trading_days": exp_analysis.get("trading_days"),
                            "calendar_days": exp_analysis.get("calendar_days"),
                            "time_to_expiration_years": exp_analysis.get("time_to_expiration_years"),
                            "strike": exp_analysis.get("strike"),
                            "premium": exp_analysis.get("premium"),
                            "premium_basis": exp_analysis.get("premium_basis"),
                            "iv": exp_analysis.get("iv"),
                            "theta_daily": exp_analysis.get("theta_daily"),
                            "theta_pct": exp_analysis.get("theta_pct"),
                            "annualized_return": exp_analysis.get("annualized_return"),
                            "delta_leverage_proxy": exp_analysis.get("delta_leverage_proxy"),
                            "delta_available": exp_analysis.get("delta_available"),
                            "theta_available": exp_analysis.get("theta_available"),
                            "data_missing_fields": list(exp_analysis.get("data_missing_fields") or []),
                            "data_quality_warnings": list(exp_analysis.get("data_quality_warnings") or []),
                            "score": exp_analysis.get("score"),
                            "grade": exp_analysis.get("grade"),
                            "selection_source": exp_analysis.get("selection_source"),
                            "contract_multiplier": exp_analysis.get("contract_multiplier"),
                            "status": exp_analysis.get("status", "available"),
                            "reason": exp_analysis.get("reason"),
                        }
                    )

            if result["comparison_table"]:
                enriched_table, curve_context = self._enrich_volatility_context(
                    result["comparison_table"],
                    strategy_type,
                    volatility_context,
                )
                result["comparison_table"] = enriched_table
                result["volatility_curve_context"] = curve_context

                by_expiration = {
                    str(item.get("expiration") or ""): item for item in enriched_table
                }
                for detail in result["expiration_details"]:
                    match = by_expiration.get(str(detail.get("expiration") or ""))
                    if not match:
                        continue
                    for key in (
                        "base_score",
                        "score",
                        "grade",
                        "iv_hv_ratio",
                        "variance_premium_percent_points",
                        "variance_premium_label",
                        "variance_premium_note",
                        "variance_premium_score_adjustment",
                        "term_structure_iv_gap_percent_points",
                        "term_structure_label",
                        "term_structure_note",
                        "term_structure_score_adjustment",
                        "event_volatility_context",
                        "event_volatility_score_adjustment",
                        "score_components",
                    ):
                        detail[key] = match.get(key)

                result["recommendation"] = self._find_best_expiration(
                    result["comparison_table"],
                    strategy_type,
                    curve_context=result.get("volatility_curve_context"),
                )

            result["theta_analysis"] = self._analyze_theta_curve(result["comparison_table"])
            return result
        except Exception as exc:
            logger.error("Expiration analysis failed: %s", exc)
            return {
                "status": "error",
                "reason": str(exc),
            }

    def _analyze_single_expiration(
        self,
        exp_data: Dict[str, Any],
        current_price: float,
        strategy_type: str,
        time_to_expiration_years: Optional[float] = None,
    ) -> Optional[Dict[str, Any]]:
        try:
            expiration = exp_data.get("expiration")
            trading_days = exp_data.get("trading_days", exp_data.get("days", 0))
            calendar_days = exp_data.get("calendar_days", exp_data.get("days", trading_days))
            days = trading_days

            if time_to_expiration_years is None:
                time_to_expiration_years = exp_data.get("time_to_expiration_years")
            if time_to_expiration_years is None and calendar_days is not None:
                # Compatibility path for standalone callers; the primary
                # pipeline passes exact seconds to the option close.
                time_to_expiration_years = max(float(calendar_days), 0.0) / 365.0
            if (
                days < 0 or time_to_expiration_years is None
                or not math.isfinite(float(time_to_expiration_years))
                or time_to_expiration_years <= 0
            ):
                return None

            if strategy_type in ("long_call", "short_call"):
                option_data = exp_data.get("atm_call", {}) or {}
            else:
                option_data = exp_data.get("atm_put", {}) or {}

            if not option_data:
                return None

            premium, premium_basis = self._resolve_premium_details(
                option_data,
                entry_side='ask' if strategy_type.startswith('long') else 'bid',
            )
            if premium is None or premium <= 0:
                return None

            multiplier, multiplier_status = resolve_contract_multiplier(
                option_data, option_data.get('contract_identity')
            )
            if multiplier is None:
                return {
                    'expiration': expiration,
                    'days': days,
                    'trading_days': trading_days,
                    'calendar_days': calendar_days,
                    'strike': self._coerce_optional_float(option_data.get('strike')),
                    'premium': premium,
                    'premium_basis': premium_basis,
                    'status': 'unavailable',
                    'reason': f'Contract multiplier is {multiplier_status}',
                    'data_missing_fields': ['contract_multiplier'],
                }

            strike = self._coerce_optional_float(option_data.get("strike"))
            if strike is None:
                return {
                    'expiration': expiration,
                    'days': days,
                    'trading_days': trading_days,
                    'calendar_days': calendar_days,
                    'strike': None,
                    'premium': premium,
                    'premium_basis': premium_basis,
                    'status': 'unavailable',
                    'reason': 'Selected strike is unavailable',
                    'data_missing_fields': ['strike'],
                }

            iv_decimal = self._coerce_optional_float(option_data.get("implied_volatility_decimal"))
            if iv_decimal is None or not 0 < iv_decimal <= MAX_DECIMAL_VOL:
                iv_decimal = percent_field_to_decimal(option_data.get("implied_volatility_percent"))
            if iv_decimal is None:
                iv_decimal = decimal_vol(option_data.get("impliedVolatility"))
            if iv_decimal is None:
                iv_decimal = decimal_vol(option_data.get("implied_volatility"))
            iv_pct = decimal_field_to_percent(iv_decimal)

            raw_theta = self._coerce_optional_float(option_data.get("theta"))
            theta_daily = calendar_day_theta(
                raw_theta, option_data.get("theta_day_count_basis"),
                verified=option_data.get("theta_day_count_basis_verified") is True,
            )
            theta_available = theta_daily is not None

            delta = self._coerce_optional_float(option_data.get("delta"))
            delta_available = delta is not None

            data_missing_fields = list(option_data.get("raw_greeks_missing_fields") or [])
            if not theta_available and "theta" not in data_missing_fields:
                data_missing_fields.append("theta")
            if not delta_available and "delta" not in data_missing_fields:
                data_missing_fields.append("delta")

            data_quality_warnings = []
            if not theta_available:
                data_quality_warnings.append(
                    "Theta is unavailable or its daily basis is unverified; expiry score excludes theta decay."
                )
            if not delta_available:
                data_quality_warnings.append(
                    "Delta is unavailable; long-option delta leverage proxy is not computed."
                )

            theta_daily = max(-theta_daily, 0.0) if theta_available else None
            theta_pct = (theta_daily / premium) * 100 if theta_daily is not None and premium > 0 else None
            annualized_return_basis = None
            if strategy_type.startswith("short"):
                if strategy_type == "short_call" and current_price and current_price > 0:
                    collateral_denom = current_price
                    annualized_return_basis = "covered_call_spot"
                else:
                    collateral_denom = strike
                    annualized_return_basis = "cash_secured_strike"
                annualized_return = (
                    (premium / collateral_denom) / time_to_expiration_years * 100
                    if collateral_denom > 0 else 0.0
                )
                delta_leverage_proxy = None
            else:
                # Delta × underlying / premium is a current leverage proxy. It
                # is not a time-normalized return, so keep it in its own field.
                delta_leverage_proxy = (
                    (abs(delta) * current_price / premium) * 100
                    if delta_available and premium > 0
                    else None
                )
                annualized_return = None

            score, grade = self._calculate_expiry_score(
                days,
                premium,
                iv_decimal,
                theta_pct,
                annualized_return,
                strategy_type,
            )

            return {
                "expiration": expiration,
                "days": days,
                "trading_days": trading_days,
                "calendar_days": calendar_days,
                "time_to_expiration_years": time_to_expiration_years,
                "strike": strike,
                "premium": round(premium, 2),
                "premium_basis": premium_basis,
                "iv": round(iv_pct, 2) if iv_pct is not None else None,
                "iv_available": iv_decimal is not None,
                "delta": round(abs(delta), 4) if delta_available else None,
                "delta_available": delta_available,
                "theta": round(raw_theta, 4) if raw_theta is not None else None,
                "theta_available": theta_available,
                "theta_daily": round(theta_daily, 4) if theta_daily is not None else None,
                "theta_pct": round(theta_pct, 2) if theta_pct is not None else None,
                "annualized_return": round(annualized_return, 2) if annualized_return is not None else None,
                "annualized_return_basis": annualized_return_basis,
                "delta_leverage_proxy": (
                    round(delta_leverage_proxy, 2)
                    if delta_leverage_proxy is not None else None
                ),
                "data_missing_fields": data_missing_fields,
                "data_quality_warnings": data_quality_warnings,
                "total_cost": round(premium * multiplier, 2) if multiplier is not None else None,
                "contract_multiplier": multiplier,
                "multiplier_status": multiplier_status,
                "score": score,
                "grade": grade,
                "category": self._categorize_expiry(days),
                "selection_source": option_data.get("selection_source") or exp_data.get("selection_source"),
            }
        except Exception as exc:
            logger.warning("Failed to analyze expiration %s: %s", exp_data.get("expiration"), exc)
            return None

    def _categorize_expiry(self, days: int) -> str:
        if days <= 7:
            return "very_short"
        if days <= 14:
            return "short"
        if days <= 30:
            return "swing"
        if days <= 60:
            return "optimal"
        if days <= 90:
            return "extended"
        return "long_dated"

    def _calculate_expiry_score(
        self,
        days: int,
        premium: float,
        iv_decimal: Optional[float],
        theta_pct: Optional[float],
        annualized_return: Optional[float],
        strategy_type: str,
    ) -> Tuple[int, str]:
        score = 50.0
        iv_pct = decimal_field_to_percent(iv_decimal)

        if strategy_type.startswith("long"):
            if 30 <= days <= 60:
                score += 25
            elif 14 <= days < 30 or 60 < days <= 90:
                score += 15
            elif 7 <= days < 14:
                score += 5
            elif days < 7:
                score -= 15
            else:
                score += 10

            if theta_pct is None:
                score -= 5
            elif theta_pct < 1:
                score += 15
            elif theta_pct < 2:
                score += 10
            elif theta_pct < 3:
                score += 5
            elif theta_pct > 5:
                score -= 10

            if iv_pct is not None:
                if iv_pct < 25:
                    score += 10
                elif iv_pct < 35:
                    score += 5
                elif iv_pct > 50:
                    score -= 10
        else:
            if 30 <= days <= 45:
                score += 25
            elif 21 <= days < 30 or 45 < days <= 60:
                score += 15
            elif 14 <= days < 21:
                score += 10
            elif days < 14:
                score -= 5
            else:
                score += 5

            if annualized_return is None:
                score -= 5
            elif annualized_return > 50:
                score += 15
            elif annualized_return > 30:
                score += 10
            elif annualized_return > 20:
                score += 5

            if iv_pct is not None:
                if iv_pct > 50:
                    score += 10
                elif iv_pct > 35:
                    score += 5
                elif iv_pct < 20:
                    score -= 10

        final_score = self._clamp_score(score)
        return final_score, self._grade_from_score(final_score)

    def _find_best_expiration(
        self,
        comparison_table: List[Dict[str, Any]],
        strategy_type: str,
        curve_context: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        eligible_expirations = [
            item for item in comparison_table
            if item.get('status', 'available') == 'available'
            and item.get('premium') is not None
            and item.get('strike') is not None
            and item.get('contract_multiplier') is not None
        ]
        if not eligible_expirations:
            return {
                "best": None,
                "reason": "No expiration has a verified strike, multiplier, and executable entry quote.",
                "best_expiration": None,
                "best_days": None,
                "best_trading_days": None,
                "best_calendar_days": None,
                "best_score": None,
                "best_grade": None,
                "best_premium": None,
                "best_category": None,
                "reasons": ["No expiry is eligible for cost or strategy comparison because required contract or quote evidence is missing."],
                "alternatives": [],
                "strategy_type": strategy_type,
                "best_selection_source": None,
                "variance_premium_context": {"iv_hv_ratio": None, "label": "unavailable", "score_adjustment": None, "note": None},
                "term_structure_context": {"label": "unavailable", "iv_gap_percent_points": None,
                                           "score_adjustment": None, "note": None, "curve_regime": None, "curve_note": None},
                "event_volatility_context": {},
                "expiry_choice_context": {"preferred_holding_window": None, "premium_basis": None,
                                          "delta_available": None, "delta_leverage_proxy": None,
                                          "annualized_return": None, "theta_available": None,
                                          "data_missing_fields": ["strike", "contract_multiplier", "executable_quote"],
                                          "data_quality_warnings": ["Required verified contract and quote evidence is unavailable."]},
            }

        missing_iv_count = sum(
            1
            for exp in eligible_expirations
            if not self._has_valid_number(exp.get("iv"), allow_zero=False)
        )
        if missing_iv_count > 0:
            logger.warning(
                "%s/%s expiration candidates are missing IV data.",
                missing_iv_count,
                len(eligible_expirations),
            )

        sorted_exps = sorted(
            eligible_expirations,
            key=lambda item: item.get("score", 0),
            reverse=True,
        )
        best = sorted_exps[0]
        reasons: List[str] = []

        if best.get("grade") in ("A", "B"):
            reasons.append(
                f"Score {best.get('score')} ({best.get('grade')}) is the strongest expiry candidate."
            )

        days = best.get("days", 0) or 0
        if strategy_type.startswith("long"):
            if 30 <= days <= 60:
                reasons.append(
                    f"{days} trading days keeps the contract in the core long-option holding window."
                )
            elif days < 14:
                reasons.append(
                    f"{days} trading days is short-dated and will accelerate theta risk."
                )
        elif 30 <= days <= 45:
            reasons.append(
                f"{days} trading days sits in the preferred short-premium harvest window."
            )

        theta_pct = self._coerce_optional_float(best.get("theta_pct"))
        if theta_pct is None:
            reasons.append("Theta data is unavailable for the selected expiry; theta-decay quality is not scored as a benefit.")
        elif theta_pct < 2:
            reasons.append(
                f"Theta drag stays contained at about {theta_pct:.1f}% of premium per day."
            )

        variance_ratio = self._coerce_optional_float(best.get("iv_hv_ratio"))
        variance_note = str(best.get("variance_premium_note") or "").strip()
        if variance_ratio is not None:
            if strategy_type.startswith("short") and variance_ratio >= 1.15:
                reasons.append(
                    f"IV/HV {variance_ratio:.2f} keeps variance premium favorable for short premium."
                )
            elif strategy_type.startswith("long") and variance_ratio <= 1.00:
                reasons.append(
                    f"IV/HV {variance_ratio:.2f} keeps implied volatility near or below realized volatility."
                )
            elif variance_note:
                reasons.append(variance_note)

        curve_gap = self._coerce_optional_float(best.get("term_structure_iv_gap_percent_points"))
        curve_label = str(best.get("term_structure_label") or "")
        curve_note = str(best.get("term_structure_note") or "").strip()
        if curve_gap is not None and curve_label not in ("neutral_vs_curve", "unavailable", ""):
            if "cheap" in curve_label:
                reasons.append(
                    f"This expiry screens {abs(curve_gap):.1f} IV points cheaper than the curve median."
                )
            elif "rich" in curve_label:
                reasons.append(
                    f"This expiry screens {abs(curve_gap):.1f} IV points richer than the curve median."
                )
        elif curve_note and curve_note not in reasons:
            reasons.append(curve_note)

        curve_regime = None
        curve_regime_note = None
        if isinstance(curve_context, dict):
            curve_regime = curve_context.get("curve_regime")
            curve_regime_note = str(curve_context.get("curve_note") or "").strip()
        if curve_regime not in (None, "unavailable") and curve_regime_note:
            reasons.append(curve_regime_note)

        if not reasons:
            reasons.append("The highest composite score came from the best balance of time, theta, and volatility.")

        alternatives = []
        for exp in sorted_exps[1:3]:
            if exp.get("score", 0) >= 50:
                alternatives.append(
                    {
                        "expiration": exp.get("expiration"),
                        "days": exp.get("days"),
                        "score": exp.get("score"),
                        "grade": exp.get("grade"),
                    }
                )

        result = {
            "best_expiration": best.get("expiration"),
            "best_days": best.get("days"),
            "best_trading_days": best.get("trading_days", best.get("days")),
            "best_calendar_days": best.get("calendar_days", best.get("days")),
            "best_score": best.get("score"),
            "best_grade": best.get("grade"),
            "best_premium": best.get("premium"),
            "best_category": self._categorize_expiry(days),
            "reasons": reasons,
            "alternatives": alternatives,
            "strategy_type": strategy_type,
            "best_selection_source": best.get("selection_source"),
            "variance_premium_context": {
                "iv_hv_ratio": round(float(variance_ratio), 4) if variance_ratio is not None else None,
                "label": best.get("variance_premium_label"),
                "score_adjustment": best.get("variance_premium_score_adjustment"),
                "note": best.get("variance_premium_note"),
            },
            "term_structure_context": {
                "label": best.get("term_structure_label"),
                "iv_gap_percent_points": round(float(curve_gap), 2) if curve_gap is not None else None,
                "score_adjustment": best.get("term_structure_score_adjustment"),
                "note": best.get("term_structure_note"),
                "curve_regime": curve_regime,
                "curve_note": curve_regime_note,
            },
            "event_volatility_context": best.get("event_volatility_context") or {},
            "expiry_choice_context": {
                "preferred_holding_window": (
                    "30-60 trading days"
                    if strategy_type.startswith("long")
                    else "30-45 trading days"
                ),
                "premium_basis": best.get("premium_basis"),
                "delta_available": best.get("delta_available"),
                "delta_leverage_proxy": best.get("delta_leverage_proxy"),
                "annualized_return": best.get("annualized_return"),
                "theta_available": best.get("theta_available"),
                "data_missing_fields": list(best.get("data_missing_fields") or []),
                "data_quality_warnings": list(best.get("data_quality_warnings") or []),
            },
        }

        if missing_iv_count > 0:
            result["data_quality_warning"] = (
                f"{missing_iv_count} expiration candidates are missing IV data."
            )
        if best.get("data_quality_warnings"):
            result["data_quality_warning"] = " ".join(str(item) for item in best.get("data_quality_warnings") or [])

        return result

    def _analyze_theta_curve(self, comparison_table: List[Dict[str, Any]]) -> Dict[str, Any]:
        theta_curve = []
        for expiry in comparison_table:
            years = self._coerce_optional_float(expiry.get("time_to_expiration_years"))
            calendar_dte = years * 365.0 if years is not None else self._coerce_optional_float(expiry.get("calendar_days"))
            theta_curve.append({
                "expiration": expiry.get("expiration"),
                "days": expiry.get("days"),
                "calendar_dte": calendar_dte,
                "strike": expiry.get("strike"),
                "theta_pct": self._coerce_optional_float(expiry.get("theta_pct")),
                "premium": expiry.get("premium"),
            })
        theta_curve.sort(key=lambda row: row["calendar_dte"] if row["calendar_dte"] is not None else math.inf)
        known_theta = [row["theta_pct"] for row in theta_curve if row["theta_pct"] is not None]
        missing_count = len(theta_curve) - len(known_theta)

        acceleration = None
        highest_curvature = 0.0
        evaluated_triplets = 0
        for near, center, far in zip(theta_curve, theta_curve[1:], theta_curve[2:]):
            if any(row["calendar_dte"] is None or row["theta_pct"] is None for row in (near, center, far)):
                continue
            # Hold strike constant. Different contracts can otherwise look
            # like a steepening expiry curve solely due to moneyness.
            if center["strike"] is None or near["strike"] != center["strike"] or center["strike"] != far["strike"]:
                continue
            near_gap = center["calendar_dte"] - near["calendar_dte"]
            far_gap = far["calendar_dte"] - center["calendar_dte"]
            if near_gap <= 0 or far_gap <= 0:
                continue
            evaluated_triplets += 1
            near_slope = (center["theta_pct"] - near["theta_pct"]) / near_gap
            far_slope = (far["theta_pct"] - center["theta_pct"]) / far_gap
            if near_slope >= 0 or math.isclose(near_slope, far_slope, abs_tol=1e-12):
                continue
            curvature = 2.0 * (far_slope - near_slope) / (near_gap + far_gap)
            if curvature > highest_curvature:
                acceleration = center
                highest_curvature = curvature

        return {
            "theta_curve": theta_curve,
            "acceleration_point": acceleration["days"] if acceleration is not None else None,
            "acceleration_calendar_dte": acceleration["calendar_dte"] if acceleration is not None else None,
            "acceleration_expiration": acceleration["expiration"] if acceleration is not None else None,
            "acceleration_status": (
                "observed" if acceleration is not None
                else "no_acceleration_observed" if evaluated_triplets else "insufficient_comparable_expiries"
            ),
            "acceleration_method": "largest_positive_local_curvature_of_daily_decay_pct",
            "avg_theta_pct": round(sum(known_theta) / len(known_theta), 2) if known_theta else None,
            "missing_theta_count": missing_count,
            "suggestion": (
                "可比較加速點前後嘅到期日及每日權利金衰減。"
                if acceleration is not None else None
            ),
            "warning": (
                f"同一行使價的衰減曲線在約 {acceleration['calendar_dte']:.1f} 個日曆日最明顯變陡。"
                if acceleration is not None
                else "需至少三個相鄰到期日的同一行使價及已確認日基準 Theta，才能評估加速。"
                if not evaluated_triplets else None
            ),
        }

    def compare_for_long_strategy(
        self,
        ticker: str,
        current_price: float,
        expiration_data: List[Dict[str, Any]],
        direction: str = "bullish",
    ) -> Dict[str, Any]:
        strategy_type = "long_call" if direction == "bullish" else "long_put"
        result = self.analyze_expirations(
            ticker=ticker,
            current_price=current_price,
            expiration_data=expiration_data,
            strategy_type=strategy_type,
        )

        if result.get("status") == "success":
            result["long_strategy_advice"] = self._generate_long_advice(
                result.get("recommendation", {}) or {},
                result.get("theta_analysis", {}) or {},
                direction,
            )

        return result

    def _generate_long_advice(
        self,
        recommendation: Dict[str, Any],
        theta_analysis: Dict[str, Any],
        direction: str,
    ) -> Dict[str, Any]:
        advice = {
            "direction": direction,
            "recommended_expiry_range": "30-60 trading days",
            "avoid_expiry_range": "<14 trading days",
            "key_points": [],
        }

        best_days = recommendation.get("best_days", 0) or 0
        if best_days:
            if best_days < 14:
                advice["key_points"].append("Current best expiry is short-dated and carries fast theta decay.")
            elif 14 <= best_days < 30:
                advice["key_points"].append("Current best expiry is workable, but still shorter than the core long window.")
            elif 30 <= best_days <= 60:
                advice["key_points"].append("Best expiry sits in the preferred long-option holding window.")
            else:
                advice["key_points"].append("Best expiry gives more time, but premium outlay may be higher.")

        if theta_analysis.get("warning"):
            advice["key_points"].append(theta_analysis["warning"])

        advice["key_points"].append(
            f"Directional expression: {'Long Call' if direction == 'bullish' else 'Long Put'}."
        )
        return advice


if __name__ == "__main__":
    analyzer = MultiExpiryAnalyzer()
    sample = [
        {
            "expiration": "2026-01-17",
            "days": 5,
            "atm_call": {
                "strike": 200,
                "lastPrice": 3.5,
                "impliedVolatility": 0.55,
                "theta": -0.8,
                "delta": 0.5,
            },
        },
        {
            "expiration": "2026-02-21",
            "days": 40,
            "atm_call": {
                "strike": 200,
                "lastPrice": 9.8,
                "impliedVolatility": 0.48,
                "theta": -0.25,
                "delta": 0.55,
            },
        },
    ]
    print(
        analyzer.analyze_expirations(
            ticker="TEST",
            current_price=200,
            expiration_data=sample,
            strategy_type="long_call",
        )
    )
