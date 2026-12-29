"""Module 47: event-volatility and forward-variance IV-crush analysis (Phase 2)."""

from __future__ import annotations

from dataclasses import dataclass
import math
from statistics import mean, median
from typing import Any, Dict, Iterable, List, Optional, Tuple

from calculation_layer.event_volatility_context import build_event_volatility_context


def _coerce_float(value: Any) -> Optional[float]:
    if value in (None, "") or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


@dataclass
class EventVolCrushResult:
    status: str
    model_name: str
    event_context: Dict[str, Any]
    event_iv_richness: str
    expected_crush_percent_points: Optional[float]
    structure_suitability: Dict[str, Any]
    expected_move_context: Dict[str, Any]
    notes: list[str]

    def to_dict(self) -> Dict[str, Any]:
        fwd = self.event_context.get("forward_variance_decomposition")
        return {
            "status": self.status,
            "model_name": self.model_name,
            "event_context": self.event_context,
            "event_iv_richness": self.event_iv_richness,
            "expected_crush_percent_points": (
                round(self.expected_crush_percent_points, 2)
                if self.expected_crush_percent_points is not None else None
            ),
            "expected_crush_basis": self.event_context.get("expected_crush_basis", "unavailable"),
            "forward_variance_decomposition": fwd,
            "structure_suitability": self.structure_suitability,
            "expected_move_context": self.expected_move_context,
            "notes": self.notes,
        }


class EventVolCrushAnalyzer:
    """Analyze earnings/catalyst timing, forward-variance jump extraction, and structure suitability."""

    model_name = "event_vol_crush_forward_variance_v2"

    def analyze(
        self,
        *,
        ticker: Optional[str] = None,
        current_price: Optional[float] = None,
        earnings_date: Optional[str] = None,
        valuation_date: Optional[str] = None,
        days_to_expiration: Optional[int] = None,
        current_iv: Optional[float] = None,
        atm_iv_percent: Optional[float] = None,
        option_implied_move_percent: Optional[float] = None,
        historical_event_move_percent: Optional[float] = None,
        historical_earnings_moves_percent: Optional[Iterable[float]] = None,
        underlying_type: str = "equity",
        earnings_session: Optional[str] = None,
        term_structure_points: Optional[Iterable[Tuple[float, float]]] = None,
        baseline_vol: Optional[float] = None,
    ) -> Dict[str, Any]:
        event_context = build_event_volatility_context(
            earnings_date=earnings_date,
            valuation_date=valuation_date,
            days_to_expiration=days_to_expiration,
            current_iv=current_iv,
            atm_iv_percent=atm_iv_percent,
            underlying_type=underlying_type,
            earnings_session=earnings_session,
            term_structure_points=term_structure_points,
            baseline_vol=baseline_vol,
        )

        if event_context.get("status") != "available":
            return EventVolCrushResult(
                status="unavailable",
                model_name=self.model_name,
                event_context=event_context,
                event_iv_richness="unavailable",
                expected_crush_percent_points=None,
                structure_suitability={},
                expected_move_context={},
                notes=["No usable equity event date is available for event-volatility analysis."],
            ).to_dict()

        event_iv_richness = str(event_context.get("event_iv_richness") or "unknown")
        expected_crush_bias = _coerce_float(event_context.get("expected_crush_bias"))
        expected_crush_percent_points = (
            expected_crush_bias * 100.0 if expected_crush_bias is not None else None
        )

        fwd = event_context.get("forward_variance_decomposition") or {}
        fwd_jump_std_pct = _coerce_float(fwd.get("implied_jump_std_percent"))
        fwd_straddle_pct = _coerce_float(fwd.get("implied_straddle_move_percent"))

        # Summarize last up-to-8 quarters realized earnings absolute moves (H-11: keep negative moves!)
        cleaned_hist_moves: List[float] = []
        for raw_m in (historical_earnings_moves_percent or ()):
            m_val = _coerce_float(raw_m)
            if m_val is not None:
                cleaned_hist_moves.append(abs(m_val))
        recent_8q = cleaned_hist_moves[-8:] if cleaned_hist_moves else []
        hist_rms_pct = (
            math.sqrt(mean(m * m for m in recent_8q))
            if recent_8q else None
        )
        hist_median_pct = median(recent_8q) if recent_8q else None

        option_move = _coerce_float(option_implied_move_percent)
        if option_move is None and fwd_jump_std_pct is not None:
            option_move = fwd_jump_std_pct

        historical_move = _coerce_float(historical_event_move_percent)
        if historical_move is None and hist_rms_pct is not None:
            historical_move = hist_rms_pct

        expected_move_context: Dict[str, Any] = {
            "current_price": round(float(current_price), 4) if current_price else None,
            "option_implied_move_percent": round(option_move, 2) if option_move is not None else None,
            "forward_variance_implied_jump_std_percent": (
                round(fwd_jump_std_pct, 2) if fwd_jump_std_pct is not None else None
            ),
            "forward_variance_implied_straddle_percent": (
                round(fwd_straddle_pct, 2) if fwd_straddle_pct is not None else None
            ),
            "historical_event_move_percent": round(historical_move, 2) if historical_move is not None else None,
            "historical_8q_rms_move_percent": round(hist_rms_pct, 2) if hist_rms_pct is not None else None,
            "historical_8q_median_move_percent": round(hist_median_pct, 2) if hist_median_pct is not None else None,
            "historical_quarters_count": len(recent_8q),
            "move_richness": "unavailable",
        }
        if option_move is not None and historical_move is not None and historical_move > 0:
            ratio = option_move / historical_move
            if ratio >= 1.25:
                move_richness = "rich"
            elif ratio <= 0.85:
                move_richness = "cheap"
            else:
                move_richness = "fair"
            expected_move_context.update(
                {
                    "move_richness": move_richness,
                    "option_to_historical_move_ratio": round(ratio, 4),
                }
            )

        crush_risk = str(event_context.get("vol_crush_risk") or "none")
        passes_event = bool(event_context.get("passes_through_event"))
        pre_event = bool(event_context.get("pre_event_window"))
        suitability = self._build_structure_suitability(
            crush_risk=crush_risk,
            passes_event=passes_event,
            pre_event=pre_event,
            event_iv_richness=event_iv_richness,
            move_richness=str(expected_move_context.get("move_richness") or "unavailable"),
        )

        notes = []
        if passes_event:
            notes.append("Selected expiry passes through the event window.")
        if event_context.get("expected_crush_basis") == "forward_variance_term_structure":
            notes.append(
                f"Forward-variance implied single-event jump std: {fwd_jump_std_pct:.2f}% "
                f"(post-event crush {expected_crush_percent_points:+.2f} vol pts)."
                if fwd_jump_std_pct is not None and expected_crush_percent_points is not None
                else "Event crush derived via forward-variance decomposition."
            )
        elif expected_crush_percent_points is not None and expected_crush_percent_points < 0:
            notes.append("Expected post-event IV compression is a headwind for long premium.")
        if event_iv_richness in {"rich", "very_rich"}:
            notes.append("Event IV appears elevated versus reference thresholds.")
        if ticker:
            notes.append(f"Event-volatility analysis generated for {ticker}.")

        return EventVolCrushResult(
            status="available",
            model_name=self.model_name,
            event_context=event_context,
            event_iv_richness=event_iv_richness,
            expected_crush_percent_points=expected_crush_percent_points,
            structure_suitability=suitability,
            expected_move_context=expected_move_context,
            notes=notes,
        ).to_dict()

    @staticmethod
    def _build_structure_suitability(
        *,
        crush_risk: str,
        passes_event: bool,
        pre_event: bool,
        event_iv_richness: str,
        move_richness: str,
    ) -> Dict[str, Any]:
        suitability = {
            "long_premium": "neutral",
            "short_premium": "neutral",
            "defined_risk_spread": "neutral",
            "calendar_spread": "neutral",
            "preferred_bias": "neutral",
            "rationale": [],
        }

        if not passes_event:
            suitability["rationale"].append("Expiry does not pass through the event.")
            return suitability

        high_crush = crush_risk in {"high", "extreme"} or event_iv_richness in {"rich", "very_rich"}
        if high_crush:
            suitability["long_premium"] = "unfavorable"
            suitability["short_premium"] = "conditional"
            suitability["defined_risk_spread"] = "favorable"
            suitability["calendar_spread"] = "conditional"
            suitability["preferred_bias"] = "defined_risk_premium_or_wait"
            suitability["rationale"].append("High event IV crush risk penalizes naked long premium.")
        elif pre_event:
            suitability["long_premium"] = "conditional"
            suitability["short_premium"] = "conditional"
            suitability["defined_risk_spread"] = "favorable"
            suitability["preferred_bias"] = "defined_risk"
            suitability["rationale"].append("Event is near enough that structure risk should remain defined.")

        if move_richness == "cheap":
            suitability["long_premium"] = "conditional"
            suitability["rationale"].append("Option-implied event move is cheap versus historical event moves.")
        elif move_richness == "rich":
            suitability["short_premium"] = "conditional"
            suitability["rationale"].append("Option-implied event move is rich versus historical event moves.")

        return suitability
