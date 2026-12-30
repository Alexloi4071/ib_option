# calculation_layer/strategy_recommendation.py
"""
High-level strategy recommendation layer.

This module works at the market-regime level. It should not fabricate
precise payoff math when live contract pricing is not available.
"""

import logging
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from calculation_layer.book_rule_metadata import rules_for_strategy, summarize_rule_sources

logger = logging.getLogger(__name__)


@dataclass
class StrategyRecommendation:
    """Structured strategy recommendation."""

    strategy_name: str
    direction: str  # 'Bullish', 'Bearish', 'Neutral'
    confidence: str  # 'High', 'Medium', 'Low'
    reasoning: List[str]
    key_levels: Dict[str, float]
    suggested_strike: Optional[float] = None
    suggested_expiry: Optional[str] = None
    risk_reward_ratio: Optional[float] = None
    max_profit: Optional[float] = None
    max_loss: Optional[float] = None
    risk_model: Optional[str] = None
    pricing_requirements: Optional[str] = None
    thesis_type: Optional[str] = None
    trade_intent: Optional[str] = None
    book_principles: Optional[List[str]] = None
    rule_source_ids: Optional[List[str]] = None
    rule_source_metadata: Optional[List[Dict[str, Any]]] = None
    structure_comparison: Optional[Dict[str, str]] = None
    execution_quality_context: Optional[Dict[str, Any]] = None
    execution_gate_status: Optional[str] = None
    execution_gate_reasons: Optional[List[str]] = None
    heuristic_confidence: Optional[str] = None
    raw_confidence_probability: Optional[float] = None
    calibrated_probability: Optional[float] = None
    calibration_status: Optional[str] = None
    calibration_source: Optional[str] = None
    calibration_sample_count: Optional[int] = None
    calibration_confidence_interval: Optional[Dict[str, float]] = None
    calibration_warning: Optional[str] = None

    def to_dict(self) -> Dict:
        return {
            'strategy_name': self.strategy_name,
            'direction': self.direction,
            'confidence': self.confidence,
            'reasoning': self.reasoning,
            'key_levels': self.key_levels,
            'suggested_strike': self.suggested_strike,
            'suggested_expiry': self.suggested_expiry,
            'risk_reward_ratio': self.risk_reward_ratio,
            'max_profit': self.max_profit,
            'max_loss': self.max_loss,
            'risk_model': self.risk_model,
            'pricing_requirements': self.pricing_requirements,
            'thesis_type': self.thesis_type,
            'trade_intent': self.trade_intent,
            'book_principles': self.book_principles,
            'rule_source_ids': self.rule_source_ids,
            'rule_source_metadata': self.rule_source_metadata,
            'structure_comparison': self.structure_comparison,
            'execution_quality_context': self.execution_quality_context,
            'execution_gate_status': self.execution_gate_status,
            'execution_gate_reasons': self.execution_gate_reasons,
            'heuristic_confidence': self.heuristic_confidence,
            'raw_confidence_probability': self.raw_confidence_probability,
            'calibrated_probability': self.calibrated_probability,
            'calibration_status': self.calibration_status,
            'calibration_source': self.calibration_source,
            'calibration_sample_count': self.calibration_sample_count,
            'calibration_confidence_interval': self.calibration_confidence_interval,
            'calibration_warning': self.calibration_warning,
        }


class StrategyRecommender:
    """
    Recommend strategies from trend, IV regime, and support/resistance.

    This layer is intentionally heuristic. Final executable payoff math
    should come from the option-chain-aware modules after a strike is chosen.
    """

    def __init__(self):
        pass

    @staticmethod
    def _attach_rule_sources(rec: StrategyRecommendation) -> None:
        rules = rules_for_strategy(rec.strategy_name)
        rec.rule_source_ids = [str(rule.get('rule_id')) for rule in rules if rule.get('rule_id')]
        rec.rule_source_metadata = summarize_rule_sources(rules)

    @staticmethod
    def _safe_float(value: Any) -> Optional[float]:
        import math
        if isinstance(value, bool) or value in (None, ''):
            return None
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        return number if math.isfinite(number) else None

    def _classify_iv_context(
        self,
        iv_rank: Optional[float],
        iv_percentile: Optional[float],
        iv_hv_ratio: float,
    ) -> Dict[str, Any]:
        iv_rank_high = iv_rank is not None and iv_rank > 50
        iv_rank_low = iv_rank is not None and iv_rank < 30
        iv_percentile_high = iv_percentile is not None and iv_percentile > 70
        iv_percentile_low = iv_percentile is not None and iv_percentile < 30

        # Do not let a noisy IV/HV ratio override an explicit historical IV Rank/Percentile regime.
        has_explicit_iv_history = (iv_rank is not None) or (iv_percentile is not None)
        if has_explicit_iv_history:
            is_high_iv = iv_rank_high or iv_percentile_high
            is_low_iv = iv_rank_low or iv_percentile_low
            if is_high_iv and is_low_iv:
                is_high_iv = iv_hv_ratio > 1.2
                is_low_iv = not is_high_iv
        else:
            is_high_iv = iv_hv_ratio > 1.2
            is_low_iv = iv_hv_ratio < 0.8
        is_neutral_iv = not is_high_iv and not is_low_iv

        if is_high_iv:
            regime = 'high'
            if iv_rank_high:
                reason = f"IV Rank {iv_rank:.0f}% is elevated"
            elif iv_percentile_high:
                reason = f"IV Percentile {iv_percentile:.0f}% is elevated"
            else:
                reason = f"IV/HV ratio {iv_hv_ratio:.2f} is elevated"
        elif is_low_iv:
            regime = 'low'
            if iv_rank_low:
                reason = f"IV Rank {iv_rank:.0f}% is depressed"
            elif iv_percentile_low:
                reason = f"IV Percentile {iv_percentile:.0f}% is depressed"
            else:
                reason = f"IV/HV ratio {iv_hv_ratio:.2f} is depressed"
        else:
            regime = 'neutral'
            if iv_rank is not None:
                reason = f"IV Rank {iv_rank:.0f}% is neutral"
            elif iv_percentile is not None:
                reason = f"IV Percentile {iv_percentile:.0f}% is neutral"
            else:
                reason = f"IV Rank/Percentile unavailable; IV/HV ratio {iv_hv_ratio:.2f} is near fair value"

        return {
            'iv_regime': regime,
            'iv_reason': reason,
            'is_high_iv': is_high_iv,
            'is_low_iv': is_low_iv,
            'is_neutral_iv': is_neutral_iv,
            'missing_iv_rank': iv_rank is None and iv_percentile is None,
        }

    def _extract_module22_candidate(
        self,
        module22_results: Optional[Dict[str, Any]],
        strategy_key: str,
    ) -> Dict[str, Any]:
        module22_results = module22_results or {}
        strategy_data = module22_results.get(strategy_key, {}) or {}
        top_recommendations = strategy_data.get('top_recommendations') or []
        best = top_recommendations[0] if top_recommendations else {}
        if not isinstance(best, dict):
            best = {}

        strike = best.get('strike', strategy_data.get('best_strike'))
        return {
            'available': bool(best or strike not in (None, '', 0)),
            'strike': self._safe_float(strike),
            'module22_score': self._safe_float(best.get('composite_score')),
            'delta': self._safe_float(best.get('delta')),
            'reason': best.get('reason'),
            'assignment_risk_level': str(best.get('assignment_risk_level') or '').strip(),
            'assignment_penalty': self._safe_float(best.get('assignment_penalty')) or 0.0,
        }

    def compare_bullish_structures(
        self,
        *,
        current_price: float,
        iv_rank: Optional[float],
        iv_percentile: Optional[float],
        iv_hv_ratio: float,
        support_level: float,
        resistance_level: float,
        trend: str,
        valuation: str,
        days_to_expiry: int,
        module22_results: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Priority A2: compare Buy Stock vs Long Call vs Short Put for bullish setups."""
        iv_context = self._classify_iv_context(iv_rank, iv_percentile, iv_hv_ratio)
        has_valid_levels = support_level > 0 and resistance_level > 0 and resistance_level > support_level
        is_near_support = (
            has_valid_levels
            and current_price > 0
            and abs(current_price - support_level) / current_price < 0.03
        )
        upside_room_pct = None
        if has_valid_levels and current_price > 0:
            upside_room_pct = max(0.0, (resistance_level - current_price) / current_price)

        bullish_context = (
            trend != 'Down'
            and (trend == 'Up' or (trend == 'Sideways' and is_near_support) or valuation == 'Undervalued')
        )
        market_context = {
            'trend': trend,
            'valuation': valuation,
            'iv_regime': iv_context['iv_regime'],
            'iv_reason': iv_context['iv_reason'],
            'near_support': is_near_support,
            'support_level': support_level if support_level > 0 else None,
            'resistance_level': resistance_level if resistance_level > 0 else None,
            'days_to_expiry': days_to_expiry,
            'upside_room_pct': round(upside_room_pct * 100, 2) if upside_room_pct is not None else None,
        }

        if not bullish_context:
            return {
                'status': 'not_applicable',
                'reason': 'Comparator applies only when the setup is directionally bullish or accumulation-biased.',
                'market_context': market_context,
            }

        long_call_candidate = self._extract_module22_candidate(module22_results, 'long_call')
        short_put_candidate = self._extract_module22_candidate(module22_results, 'short_put')

        thesis = 'bullish rebound'
        preferred_structure = 'Buy Stock'
        preferred_reason = (
            'Bullish bias is present, but IV is not skewed enough to strongly favor paying up for convexity '
            'or selling premium to wait. Direct stock keeps the thesis simple and avoids option-specific drag.'
        )

        if (
            iv_context['iv_regime'] == 'high'
            and (is_near_support or valuation == 'Undervalued')
        ):
            thesis = 'bullish accumulation'
            preferred_structure = 'Short Put'
            preferred_reason = (
                'High IV plus a support / valuation cushion fits the book logic of being paid to wait for a lower net '
                'entry, instead of committing full stock capital immediately.'
            )
        elif (
            iv_context['iv_regime'] == 'low'
            and (trend == 'Up' or (upside_room_pct is not None and upside_room_pct >= 0.05))
        ):
            thesis = 'capital-efficient upside'
            preferred_structure = 'Long Call'
            preferred_reason = (
                'Low IV makes long premium more tolerable, and the setup is directional enough that convex upside is '
                'worth more than owning one-for-one stock exposure.'
            )

        short_put_assignment_level = short_put_candidate['assignment_risk_level'].lower()
        if preferred_structure == 'Short Put':
            if not short_put_candidate['available']:
                preferred_structure = 'Buy Stock'
                preferred_reason = (
                    'The thesis is still accumulation, but Module 22 did not surface an executable short-put candidate, '
                    'so direct stock is the cleaner implementation.'
                )
            elif short_put_assignment_level == 'high' or short_put_candidate['assignment_penalty'] >= 8.0:
                preferred_structure = 'Buy Stock'
                preferred_reason = (
                    'The thesis is still accumulation, but the current short-put candidate carries elevated '
                    'assignment / early-exercise drag, so direct stock is cleaner than forcing premium sale.'
                )

        if preferred_structure == 'Long Call':
            if not long_call_candidate['available']:
                preferred_structure = 'Buy Stock'
                preferred_reason = (
                    'The upside thesis remains valid, but Module 22 did not surface an executable long-call strike, '
                    'so stock is preferable to paying theta into a non-specific option.'
                )
            elif (long_call_candidate['module22_score'] or 0.0) < 55.0:
                preferred_structure = 'Buy Stock'
                preferred_reason = (
                    'Long Call is directionally consistent, but the current strike quality is not strong enough to '
                    'justify theta exposure; stock is the cleaner rebound expression.'
                )

        why_not: Dict[str, str] = {}
        if preferred_structure != 'Buy Stock':
            if thesis == 'bullish accumulation':
                why_not['Buy Stock'] = (
                    'Buying stock now uses full capital immediately, while the current setup is better expressed by '
                    'getting paid to wait around the accumulation zone.'
                )
            elif thesis == 'capital-efficient upside':
                why_not['Buy Stock'] = (
                    'Stock captures the direction, but it gives up the capital efficiency and convex upside that this '
                    'setup is trying to exploit.'
                )
            else:
                why_not['Buy Stock'] = (
                    'Stock is valid, but the selected option structure better matches the current volatility and '
                    'execution intent.'
                )

        if preferred_structure != 'Long Call':
            long_call_parts: List[str] = []
            if iv_context['iv_regime'] == 'high':
                long_call_parts.append('IV is elevated, so paying long premium is comparatively expensive')
            elif preferred_structure == 'Buy Stock':
                long_call_parts.append('the rebound path is not explosive enough to require theta-paying convexity')
            else:
                long_call_parts.append('the thesis is accumulation / stock-like participation, not pure upside convexity')
            if long_call_candidate['module22_score'] is not None and long_call_candidate['module22_score'] < 55.0:
                long_call_parts.append(f"Module 22 long-call score is only {long_call_candidate['module22_score']:.1f}")
            why_not['Long Call'] = '; '.join(long_call_parts) + '.'

        if preferred_structure != 'Short Put':
            short_put_parts: List[str] = []
            if short_put_assignment_level == 'high' or short_put_candidate['assignment_penalty'] >= 8.0:
                short_put_parts.append(
                    'the current short-put candidate carries elevated assignment / early-exercise penalty'
                )
            elif iv_context['iv_regime'] == 'low':
                short_put_parts.append('IV is not rich enough to justify waiting through a short premium structure')
            elif thesis == 'capital-efficient upside':
                short_put_parts.append('the goal is immediate upside convexity, not a conditional stock entry')
            else:
                short_put_parts.append('stock ownership is cleaner here than waiting for assignment')
            why_not['Short Put'] = '; '.join(short_put_parts) + '.'

        structure_evidence = {
            'Buy Stock': {
                'entry_reference': round(current_price, 2),
                'capital_profile': 'full_notional',
            },
            'Long Call': {
                'available': long_call_candidate['available'],
                'strike': round(long_call_candidate['strike'], 2) if long_call_candidate['strike'] is not None else None,
                'module22_score': round(long_call_candidate['module22_score'], 2)
                if long_call_candidate['module22_score'] is not None else None,
                'delta': round(long_call_candidate['delta'], 3) if long_call_candidate['delta'] is not None else None,
            },
            'Short Put': {
                'available': short_put_candidate['available'],
                'strike': round(short_put_candidate['strike'], 2) if short_put_candidate['strike'] is not None else None,
                'module22_score': round(short_put_candidate['module22_score'], 2)
                if short_put_candidate['module22_score'] is not None else None,
                'assignment_risk_level': short_put_candidate['assignment_risk_level'] or None,
                'assignment_penalty': round(short_put_candidate['assignment_penalty'], 2),
            },
        }

        return {
            'status': 'available',
            'thesis': thesis,
            'preferred_structure': preferred_structure,
            'preferred_reason': preferred_reason,
            'why_not_other_structures': why_not,
            'market_context': market_context,
            'structure_evidence': structure_evidence,
        }

    def compare_shareholder_structures(
        self,
        *,
        current_price: float,
        iv_rank: Optional[float],
        iv_percentile: Optional[float],
        iv_hv_ratio: float,
        support_level: float,
        resistance_level: float,
        trend: str,
        valuation: str,
        days_to_expiry: int,
        shares_owned: int,
        share_cost_basis: Optional[float] = None,
        module22_results: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Compare Buy & Hold vs Covered Call for shareholders with at least one covered lot."""
        iv_context = self._classify_iv_context(iv_rank, iv_percentile, iv_hv_ratio)
        has_valid_levels = support_level > 0 and resistance_level > 0 and resistance_level > support_level
        is_near_resistance = (
            has_valid_levels
            and current_price > 0
            and abs(resistance_level - current_price) / current_price < 0.03
        )
        upside_room_pct = None
        if has_valid_levels and current_price > 0:
            upside_room_pct = max(0.0, (resistance_level - current_price) / current_price)

        covered_contracts = max(0, int(shares_owned // 100))
        covered_shares = covered_contracts * 100
        uncovered_shares = max(0, int(shares_owned - covered_shares))
        market_context = {
            'trend': trend,
            'valuation': valuation,
            'iv_regime': iv_context['iv_regime'],
            'iv_reason': iv_context['iv_reason'],
            'support_level': support_level if support_level > 0 else None,
            'resistance_level': resistance_level if resistance_level > 0 else None,
            'near_resistance': is_near_resistance,
            'upside_room_pct': round(upside_room_pct * 100, 2) if upside_room_pct is not None else None,
            'days_to_expiry': days_to_expiry,
            'shares_owned': int(shares_owned),
            'covered_contracts': covered_contracts,
            'covered_shares': covered_shares,
            'uncovered_shares': uncovered_shares,
            'share_cost_basis': round(float(share_cost_basis), 2) if share_cost_basis is not None else None,
        }

        if covered_contracts < 1:
            return {
                'status': 'not_applicable',
                'reason': 'Comparator requires at least 100 owned shares to cover one short call.',
                'market_context': market_context,
            }

        if trend == 'Down' and valuation == 'Overvalued':
            return {
                'status': 'not_applicable',
                'reason': 'Comparator applies when the shareholder thesis is hold-to-bullish, not outright exit-driven.',
                'market_context': market_context,
            }

        short_call_candidate = self._extract_module22_candidate(module22_results, 'short_call')
        assignment_level = short_call_candidate['assignment_risk_level'].lower()
        moderate_upside = upside_room_pct is not None and upside_room_pct <= 0.08
        large_upside = upside_room_pct is not None and upside_room_pct >= 0.12

        thesis = 'shareholder upside retention'
        preferred_structure = 'Buy & Hold'
        preferred_reason = (
            'You already own the shares, and the remaining upside is still worth preserving rather than capping with a short call.'
        )

        if (
            short_call_candidate['available']
            and (
                (iv_context['iv_regime'] == 'high' and (is_near_resistance or moderate_upside or valuation != 'Undervalued'))
                or (iv_context['iv_regime'] == 'neutral' and is_near_resistance)
            )
        ):
            thesis = 'yield-enhanced hold'
            preferred_structure = 'Covered Call'
            preferred_reason = (
                'You already own coverable shares, IV is rich enough to monetize call premium, and the near-term upside is defined enough '
                'that capping the covered lot is a reasonable trade-off.'
            )

        if preferred_structure == 'Covered Call':
            if assignment_level == 'high' or short_call_candidate['assignment_penalty'] >= 8.0:
                preferred_structure = 'Buy & Hold'
                preferred_reason = (
                    'Covered-call premium is available, but the current short-call candidate carries elevated call-away / early-assignment drag.'
                )
            elif large_upside and trend == 'Up':
                preferred_structure = 'Buy & Hold'
                preferred_reason = (
                    'The setup still has enough upside runway that capping the shares now would give away too much of the bullish thesis.'
                )

        why_not: Dict[str, str] = {}
        if preferred_structure != 'Buy & Hold':
            why_not['Buy & Hold'] = (
                'Holding the shares outright keeps full upside, but it leaves rich call premium unmonetized on a position that is already funded.'
            )

        if preferred_structure != 'Covered Call':
            covered_call_parts: List[str] = []
            if not short_call_candidate['available']:
                covered_call_parts.append('Module 22 did not surface an executable short-call strike')
            elif iv_context['iv_regime'] == 'low':
                covered_call_parts.append('IV is not rich enough to justify capping upside cheaply')
            elif assignment_level == 'high' or short_call_candidate['assignment_penalty'] >= 8.0:
                covered_call_parts.append('the current short-call candidate carries elevated assignment / call-away drag')
            elif large_upside and trend == 'Up':
                covered_call_parts.append('the remaining upside is still large enough that leaving the shares uncapped is cleaner')
            else:
                covered_call_parts.append('buy-and-hold preserves the shareholder upside better than selling a call here')
            why_not['Covered Call'] = '; '.join(covered_call_parts) + '.'

        call_away_pct = None
        if short_call_candidate['strike'] is not None and current_price > 0:
            call_away_pct = max(0.0, (short_call_candidate['strike'] - current_price) / current_price) * 100.0

        structure_evidence = {
            'Buy & Hold': {
                'entry_reference': round(current_price, 2),
                'shares_owned': int(shares_owned),
                'share_cost_basis': round(float(share_cost_basis), 2) if share_cost_basis is not None else None,
            },
            'Covered Call': {
                'available': short_call_candidate['available'],
                'strike': round(short_call_candidate['strike'], 2) if short_call_candidate['strike'] is not None else None,
                'module22_score': round(short_call_candidate['module22_score'], 2)
                if short_call_candidate['module22_score'] is not None else None,
                'delta': round(short_call_candidate['delta'], 3) if short_call_candidate['delta'] is not None else None,
                'assignment_risk_level': short_call_candidate['assignment_risk_level'] or None,
                'assignment_penalty': round(short_call_candidate['assignment_penalty'], 2),
                'covered_contracts': covered_contracts,
                'covered_shares': covered_shares,
                'uncovered_shares': uncovered_shares,
                'call_away_pct': round(call_away_pct, 2) if call_away_pct is not None else None,
            },
        }

        return {
            'status': 'available',
            'thesis': thesis,
            'preferred_structure': preferred_structure,
            'preferred_reason': preferred_reason,
            'why_not_other_structures': why_not,
            'market_context': market_context,
            'structure_evidence': structure_evidence,
        }

    @staticmethod
    def _confidence_down(confidence: str) -> str:
        if confidence == 'High':
            return 'Medium'
        if confidence == 'Medium':
            return 'Low'
        return 'Low'

    def build_execution_quality_context(
        self,
        *,
        module22_results: Optional[Dict[str, Any]] = None,
        volume_profile: Optional[Dict[str, Any]] = None,
        large_orders: Optional[Any] = None,
        liquidity_metrics: Optional[Dict[str, Any]] = None,
        short_interest: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Normalize flow, liquidity, and squeeze-risk outputs into strategy gates."""
        reasons: List[str] = []
        warnings: List[str] = []
        blockers: List[str] = []

        module22_results = module22_results or {}
        strategy_liquidity_scores: List[float] = []
        if isinstance(module22_results, dict):
            for strategy_key in ('long_call', 'long_put', 'short_call', 'short_put'):
                top = ((module22_results.get(strategy_key) or {}).get('top_recommendations') or [])
                if top and isinstance(top[0], dict):
                    score = self._safe_float(top[0].get('liquidity_score'))
                    if score is not None:
                        strategy_liquidity_scores.append(score)

        option_liquidity_score = (
            min(strategy_liquidity_scores) if strategy_liquidity_scores else None
        )
        option_liquidity_status = 'unknown'
        if option_liquidity_score is not None:
            if option_liquidity_score < 35:
                option_liquidity_status = 'poor'
                blockers.append(f'Option liquidity score is poor ({option_liquidity_score:.1f})')
            elif option_liquidity_score < 55:
                option_liquidity_status = 'thin'
                warnings.append(f'Option liquidity score is thin ({option_liquidity_score:.1f})')
            else:
                option_liquidity_status = 'healthy'

        coverage_audit = module22_results.get('coverage_audit') if isinstance(module22_results, dict) else {}
        coverage_audit = coverage_audit or {}
        ibkr_market_data = (
            coverage_audit.get('ibkr_market_data')
            or module22_results.get('ibkr_market_data_quality')
            if isinstance(module22_results, dict)
            else {}
        ) or {}
        execution_mode = str(
            (module22_results or {}).get('execution_mode')
            or coverage_audit.get('execution_mode')
            or ''
        ).strip().lower()
        option_data_status = 'healthy'
        market_data_type = self._safe_float(ibkr_market_data.get('market_data_type'))
        bad_quote_rate = self._safe_float(ibkr_market_data.get('bad_quote_rate_pct')) or 0.0
        wide_spread_rate = self._safe_float(ibkr_market_data.get('wide_spread_rate_pct')) or 0.0
        mark_only_rate = self._safe_float(ibkr_market_data.get('mark_only_rate_pct')) or 0.0

        if execution_mode in ('unavailable', 'quote_only'):
            option_data_status = execution_mode
            blockers.append(f'Option-chain execution mode is {execution_mode}')
        elif market_data_type in (3.0, 4.0) or ibkr_market_data.get('is_delayed'):
            option_data_status = 'delayed'
            blockers.append('IBKR option quotes are delayed/frozen, not suitable for live execution')
        elif bad_quote_rate >= 20.0:
            option_data_status = 'critical'
            blockers.append(f'IBKR bad option quote rate is {bad_quote_rate:.1f}%')
        elif mark_only_rate >= 50.0:
            option_data_status = 'mark_only'
            blockers.append(f'IBKR mark-only quote rate is {mark_only_rate:.1f}%')
        elif wide_spread_rate >= 35.0:
            option_data_status = 'wide_spread'
            blockers.append(f'Wide option spread rate is {wide_spread_rate:.1f}%')
        elif wide_spread_rate >= 20.0:
            option_data_status = 'degraded'
            warnings.append(f'Wide option spread rate is {wide_spread_rate:.1f}%')

        liquidity_status = 'unknown'
        acceleration_ratio = None
        if isinstance(liquidity_metrics, dict):
            acceleration_ratio = self._safe_float(liquidity_metrics.get('acceleration_ratio'))
            if liquidity_metrics.get('exhaustion_signal'):
                liquidity_status = 'exhaustion'
                warnings.append('Short-term liquidity shows exhaustion')
            elif liquidity_metrics.get('breakout_confirmed'):
                liquidity_status = 'breakout_confirmed'
                reasons.append('Short-term liquidity confirms breakout participation')
            elif liquidity_metrics.get('volume_monotonic') is False:
                liquidity_status = 'unreliable'
                warnings.append('Short-term volume windows are non-monotonic')
            elif acceleration_ratio is not None:
                liquidity_status = 'healthy' if acceleration_ratio >= 0.8 else 'thin'
                if acceleration_ratio < 0.8:
                    warnings.append(f'Short-term liquidity is thin (acceleration {acceleration_ratio:.2f}x)')

        squeeze_score = None
        squeeze_risk = 'unknown'
        shortable_difficulty = None
        if isinstance(short_interest, dict):
            squeeze_score = self._safe_float(short_interest.get('squeeze_score'))
            shortable_difficulty = str(short_interest.get('shortable_difficulty') or '').lower() or None
            has_squeeze = bool(short_interest.get('short_squeeze_potential'))
            if has_squeeze or (squeeze_score is not None and squeeze_score >= 75):
                squeeze_risk = 'high'
                blockers.append('Short squeeze risk is high')
            elif squeeze_score is not None and squeeze_score >= 50:
                squeeze_risk = 'medium'
                warnings.append('Short squeeze risk is elevated')
            elif squeeze_score is not None:
                squeeze_risk = 'low'
            if shortable_difficulty in ('hard', 'unavailable'):
                squeeze_risk = 'high'
                blockers.append(f'Short borrow is {shortable_difficulty}')

        order_bias = 'unknown'
        significant_orders = 0
        order_values: List[float] = []
        if isinstance(large_orders, dict):
            raw_orders = large_orders.get('signals') or large_orders.get('large_orders') or large_orders.get('orders') or []
        else:
            raw_orders = large_orders or []
        if isinstance(raw_orders, list):
            for order in raw_orders:
                if not isinstance(order, dict):
                    continue
                is_significant = bool(order.get('institutional_footprint')) or int(order.get('consecutive_count') or 0) >= 3
                value = self._safe_float(order.get('order_value'))
                deviation = self._safe_float(order.get('vwap_deviation'))
                if is_significant:
                    significant_orders += 1
                if value is not None:
                    order_values.append(value)
                if deviation is not None and abs(deviation) >= 0.5:
                    order_bias = 'bullish' if deviation > 0 else 'bearish'
        if significant_orders:
            reasons.append(f'{significant_orders} significant large-order signal(s) detected')

        volume_profile_status = 'unknown'
        if isinstance(volume_profile, dict):
            poc = self._safe_float(volume_profile.get('poc'))
            current_price = self._safe_float(volume_profile.get('current_price'))
            if poc is not None and current_price is not None and current_price > 0:
                distance_pct = abs(current_price - poc) / current_price
                volume_profile_status = 'near_poc' if distance_pct <= 0.02 else 'away_from_poc'
                if volume_profile_status == 'near_poc':
                    reasons.append('Price is near volume-profile POC')

        status = 'healthy'
        if blockers:
            status = 'blocked'
        elif warnings:
            status = 'degraded'
        elif not any(
            item is not None
            for item in (option_liquidity_score, acceleration_ratio, squeeze_score)
        ) and not significant_orders and volume_profile_status == 'unknown':
            status = 'unavailable'

        return {
            'status': status,
            'option_data_status': option_data_status,
            'option_chain_execution_mode': execution_mode or None,
            'ibkr_market_data_type': int(market_data_type) if market_data_type is not None else None,
            'ibkr_bad_quote_rate_pct': round(bad_quote_rate, 2),
            'ibkr_wide_spread_rate_pct': round(wide_spread_rate, 2),
            'ibkr_mark_only_rate_pct': round(mark_only_rate, 2),
            'option_liquidity_status': option_liquidity_status,
            'option_liquidity_score': round(option_liquidity_score, 2) if option_liquidity_score is not None else None,
            'short_term_liquidity_status': liquidity_status,
            'acceleration_ratio': round(acceleration_ratio, 4) if acceleration_ratio is not None else None,
            'squeeze_risk': squeeze_risk,
            'squeeze_score': round(squeeze_score, 2) if squeeze_score is not None else None,
            'shortable_difficulty': shortable_difficulty,
            'large_order_bias': order_bias,
            'significant_large_orders': significant_orders,
            'large_order_value_total': round(sum(order_values), 2) if order_values else None,
            'volume_profile_status': volume_profile_status,
            'reasons': reasons,
            'warnings': warnings,
            'blockers': blockers,
        }

    def _apply_execution_quality_gates(
        self,
        recommendations: List[StrategyRecommendation],
        execution_quality_context: Optional[Dict[str, Any]],
    ) -> List[StrategyRecommendation]:
        context = execution_quality_context or {}
        if not context or context.get('status') == 'unavailable':
            return recommendations

        option_liquidity_status = context.get('option_liquidity_status')
        option_data_status = context.get('option_data_status')
        squeeze_risk = context.get('squeeze_risk')
        short_term_liquidity_status = context.get('short_term_liquidity_status')
        large_order_bias = context.get('large_order_bias')

        for rec in recommendations:
            gate_reasons: List[str] = []
            strategy = rec.strategy_name
            lower_strategy = strategy.lower()

            # Observe / Wait is a decision to withhold execution.  It does
            # not pass the execution gate because there is no tradeable
            # structure to validate.
            if strategy == 'Observe / Wait':
                rec.execution_quality_context = context
                rec.execution_gate_status = 'not_applicable'
                rec.execution_gate_reasons = [
                    'Observe / Wait is a non-trade waiting plan; no order execution is authorized'
                ]
                continue

            if (
                option_data_status in {'critical', 'quote_only', 'unavailable', 'delayed', 'mark_only', 'wide_spread'}
                and strategy not in ('Buy Stock', 'Observe / Wait')
            ):
                gate_reasons.append(
                    f'IBKR option data quality is {option_data_status}; blocks option structures that require reliable live quotes'
                )

            if option_liquidity_status == 'poor' and strategy not in ('Buy Stock', 'Observe / Wait'):
                gate_reasons.append('Poor option liquidity blocks option structures that require reliable fills')
            elif option_liquidity_status == 'thin' and strategy not in ('Buy Stock', 'Observe / Wait'):
                gate_reasons.append('Thin option liquidity lowers execution quality')

            if squeeze_risk == 'high' and (
                rec.direction == 'Bearish'
                or lower_strategy in ('short stock', 'bear call spread', 'short call', 'iron condor')
            ):
                gate_reasons.append('High squeeze / borrow risk weakens bearish or short-call structures')
            elif squeeze_risk == 'medium' and rec.direction == 'Bearish':
                gate_reasons.append('Elevated squeeze risk lowers bearish execution quality')

            if short_term_liquidity_status == 'exhaustion' and rec.direction == 'Bullish':
                gate_reasons.append('Liquidity exhaustion weakens bullish follow-through')

            if large_order_bias == 'bearish' and rec.direction == 'Bullish':
                gate_reasons.append('Large-order flow leans bearish against the bullish thesis')
            elif large_order_bias == 'bullish' and rec.direction == 'Bearish':
                gate_reasons.append('Large-order flow leans bullish against the bearish thesis')

            if gate_reasons:
                rec.execution_quality_context = context
                rec.execution_gate_reasons = gate_reasons
                if any('blocks option structures' in reason for reason in gate_reasons):
                    rec.execution_gate_status = 'blocked'
                    rec.confidence = 'Low'
                else:
                    rec.execution_gate_status = 'degraded'
                    rec.confidence = self._confidence_down(rec.confidence)
                for reason in gate_reasons:
                    if reason not in rec.reasoning:
                        rec.reasoning.append(reason)
            else:
                rec.execution_quality_context = context
                rec.execution_gate_status = 'passed'
                rec.execution_gate_reasons = []

        if any(rec.execution_gate_status == 'blocked' for rec in recommendations):
            blockers = context.get('blockers') or ['Execution quality blocks active option structures']
            recommendations.append(
                StrategyRecommendation(
                    strategy_name='Observe / Wait',
                    direction='Neutral',
                    confidence='High',
                    reasoning=[
                        'Execution-quality gate blocks active structures',
                        *blockers,
                    ],
                    key_levels={},
                    execution_quality_context=context,
                    execution_gate_status='fallback',
                    execution_gate_reasons=blockers,
                )
            )

        return recommendations

    @staticmethod
    def _assignment_level_rank(level: Optional[str]) -> int:
        normalized = str(level or '').strip().lower()
        if normalized == 'high':
            return 3
        if normalized == 'medium':
            return 2
        if normalized == 'low':
            return 1
        return 0

    def compare_bearish_structures(
        self,
        *,
        current_price: float,
        iv_rank: Optional[float],
        iv_percentile: Optional[float],
        iv_hv_ratio: float,
        support_level: float,
        resistance_level: float,
        trend: str,
        valuation: str,
        days_to_expiry: int,
        module22_results: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Compare Short Stock vs Long Put vs Bear Call Spread for bearish setups."""
        iv_context = self._classify_iv_context(iv_rank, iv_percentile, iv_hv_ratio)
        has_valid_levels = support_level > 0 and resistance_level > 0 and resistance_level > support_level
        is_near_resistance = (
            has_valid_levels
            and current_price > 0
            and abs(resistance_level - current_price) / current_price < 0.03
        )
        downside_room_pct = None
        if has_valid_levels and current_price > 0:
            downside_room_pct = max(0.0, (current_price - support_level) / current_price)

        bearish_context = (
            trend != 'Up'
            and (trend == 'Down' or (trend == 'Sideways' and is_near_resistance) or valuation == 'Overvalued')
        )
        market_context = {
            'trend': trend,
            'valuation': valuation,
            'iv_regime': iv_context['iv_regime'],
            'iv_reason': iv_context['iv_reason'],
            'near_resistance': is_near_resistance,
            'support_level': support_level if support_level > 0 else None,
            'resistance_level': resistance_level if resistance_level > 0 else None,
            'days_to_expiry': days_to_expiry,
            'downside_room_pct': round(downside_room_pct * 100, 2) if downside_room_pct is not None else None,
        }

        if not bearish_context:
            return {
                'status': 'not_applicable',
                'reason': 'Comparator applies only when the setup is directionally bearish or fade-biased.',
                'market_context': market_context,
            }

        long_put_candidate = self._extract_module22_candidate(module22_results, 'long_put')
        short_call_candidate = self._extract_module22_candidate(module22_results, 'short_call')
        short_call_assignment_level = short_call_candidate['assignment_risk_level'].lower()

        thesis = 'bearish drift'
        preferred_structure = 'Short Stock'
        preferred_reason = (
            'Bearish bias is present, but IV is not skewed enough to strongly favor paying for convexity or '
            'selling rich call premium. Direct short exposure keeps the view simple.'
        )

        if (
            iv_context['iv_regime'] == 'low'
            and (trend == 'Down' or (downside_room_pct is not None and downside_room_pct >= 0.05))
        ):
            thesis = 'convex downside'
            preferred_structure = 'Long Put'
            preferred_reason = (
                'Low IV makes downside convexity more affordable, so a long put can express bearish follow-through '
                'without open-ended short-stock squeeze risk.'
            )
        elif (
            iv_context['iv_regime'] == 'high'
            and (is_near_resistance or valuation == 'Overvalued')
        ):
            thesis = 'premium-funded bearish fade'
            preferred_structure = 'Bear Call Spread'
            preferred_reason = (
                'High IV plus resistance / valuation stretch fits a defined-risk bearish premium sale better than '
                'paying up for long premium or carrying naked short exposure.'
            )

        if preferred_structure == 'Bear Call Spread':
            if not short_call_candidate['available']:
                preferred_structure = 'Short Stock'
                preferred_reason = (
                    'The fade thesis still holds, but Module 22 did not surface an executable short-call reference, '
                    'so direct short exposure is the cleaner implementation.'
                )
            elif short_call_assignment_level == 'high' or short_call_candidate['assignment_penalty'] >= 8.0:
                preferred_structure = 'Short Stock'
                preferred_reason = (
                    'The fade thesis still holds, but the current short-call reference carries elevated assignment / '
                    'early-exercise drag, so forcing a call-credit structure is unnecessary.'
                )

        if preferred_structure == 'Long Put':
            if not long_put_candidate['available']:
                preferred_structure = 'Short Stock'
                preferred_reason = (
                    'The downside thesis remains valid, but Module 22 did not surface an executable long-put strike, '
                    'so direct short exposure is cleaner than paying theta into a vague option.'
                )
            elif (long_put_candidate['module22_score'] or 0.0) < 55.0:
                preferred_structure = 'Short Stock'
                preferred_reason = (
                    'Long Put is directionally consistent, but the current strike quality is not strong enough to '
                    'justify theta exposure; short stock is the cleaner bearish expression.'
                )

        why_not: Dict[str, str] = {}
        if preferred_structure != 'Short Stock':
            if thesis == 'convex downside':
                why_not['Short Stock'] = (
                    'Short stock captures downside one-for-one, but it gives up put convexity and still carries '
                    'borrow / squeeze risk.'
                )
            elif thesis == 'premium-funded bearish fade':
                why_not['Short Stock'] = (
                    'Short stock expresses the fade, but it leaves risk open-ended while the selected spread keeps '
                    'risk defined and monetizes rich IV.'
                )
            else:
                why_not['Short Stock'] = (
                    'Short stock is valid, but the selected option structure better matches the current volatility '
                    'and execution intent.'
                )

        if preferred_structure != 'Long Put':
            long_put_parts: List[str] = []
            if iv_context['iv_regime'] == 'high':
                long_put_parts.append('IV is elevated, so paying long premium is comparatively expensive')
            elif preferred_structure == 'Short Stock':
                long_put_parts.append('the bearish path is not explosive enough to require theta-paying convexity')
            else:
                long_put_parts.append('the thesis is premium sale / fade execution, not paid downside convexity')
            if long_put_candidate['module22_score'] is not None and long_put_candidate['module22_score'] < 55.0:
                long_put_parts.append(f"Module 22 long-put score is only {long_put_candidate['module22_score']:.1f}")
            why_not['Long Put'] = '; '.join(long_put_parts) + '.'

        if preferred_structure != 'Bear Call Spread':
            bear_call_parts: List[str] = []
            if short_call_assignment_level == 'high' or short_call_candidate['assignment_penalty'] >= 8.0:
                bear_call_parts.append(
                    'the current short-call reference carries elevated assignment / early-exercise penalty'
                )
            elif iv_context['iv_regime'] == 'low':
                bear_call_parts.append('IV is not rich enough to justify bearish premium selling')
            elif thesis == 'convex downside':
                bear_call_parts.append('the goal is immediate downside convexity, not a capped credit spread')
            else:
                bear_call_parts.append('direct short exposure is cleaner here than layering in a call-credit spread')
            why_not['Bear Call Spread'] = '; '.join(bear_call_parts) + '.'

        structure_evidence = {
            'Short Stock': {
                'entry_reference': round(current_price, 2),
                'borrow_profile': 'requires_margin_and_borrow',
            },
            'Long Put': {
                'available': long_put_candidate['available'],
                'strike': round(long_put_candidate['strike'], 2) if long_put_candidate['strike'] is not None else None,
                'module22_score': round(long_put_candidate['module22_score'], 2)
                if long_put_candidate['module22_score'] is not None else None,
                'delta': round(long_put_candidate['delta'], 3) if long_put_candidate['delta'] is not None else None,
            },
            'Bear Call Spread': {
                'available': short_call_candidate['available'],
                'short_call_strike': round(short_call_candidate['strike'], 2)
                if short_call_candidate['strike'] is not None else None,
                'module22_score': round(short_call_candidate['module22_score'], 2)
                if short_call_candidate['module22_score'] is not None else None,
                'delta': round(short_call_candidate['delta'], 3) if short_call_candidate['delta'] is not None else None,
                'assignment_risk_level': short_call_candidate['assignment_risk_level'] or None,
                'assignment_penalty': round(short_call_candidate['assignment_penalty'], 2),
            },
        }

        return {
            'status': 'available',
            'thesis': thesis,
            'preferred_structure': preferred_structure,
            'preferred_reason': preferred_reason,
            'why_not_other_structures': why_not,
            'market_context': market_context,
            'structure_evidence': structure_evidence,
        }

    def compare_neutral_structures(
        self,
        *,
        current_price: float,
        iv_rank: Optional[float],
        iv_percentile: Optional[float],
        iv_hv_ratio: float,
        support_level: float,
        resistance_level: float,
        trend: str,
        valuation: str,
        days_to_expiry: int,
        module22_results: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Compare Observe / Wait vs Iron Condor vs Calendar Spread for neutral setups."""
        iv_context = self._classify_iv_context(iv_rank, iv_percentile, iv_hv_ratio)
        has_valid_levels = support_level > 0 and resistance_level > 0 and resistance_level > support_level
        is_near_support = (
            has_valid_levels
            and current_price > 0
            and abs(current_price - support_level) / current_price < 0.03
        )
        is_near_resistance = (
            has_valid_levels
            and current_price > 0
            and abs(resistance_level - current_price) / current_price < 0.03
        )
        midpoint = (support_level + resistance_level) / 2.0 if has_valid_levels else None
        midpoint_distance_pct = None
        range_width_pct = None
        if has_valid_levels and current_price > 0:
            midpoint_distance_pct = abs(current_price - midpoint) / current_price
            range_width_pct = max(0.0, (resistance_level - support_level) / current_price)

        neutral_context = trend == 'Sideways' and not is_near_support and not is_near_resistance
        market_context = {
            'trend': trend,
            'valuation': valuation,
            'iv_regime': iv_context['iv_regime'],
            'iv_reason': iv_context['iv_reason'],
            'support_level': support_level if support_level > 0 else None,
            'resistance_level': resistance_level if resistance_level > 0 else None,
            'near_support': is_near_support,
            'near_resistance': is_near_resistance,
            'days_to_expiry': days_to_expiry,
            'midpoint': round(midpoint, 2) if midpoint is not None else None,
            'distance_to_midpoint_pct': round(midpoint_distance_pct * 100, 2)
            if midpoint_distance_pct is not None else None,
            'range_width_pct': round(range_width_pct * 100, 2) if range_width_pct is not None else None,
        }

        if not neutral_context:
            return {
                'status': 'not_applicable',
                'reason': 'Comparator applies only when the setup is range-bound and not pressing either boundary.',
                'market_context': market_context,
            }

        long_call_candidate = self._extract_module22_candidate(module22_results, 'long_call')
        long_put_candidate = self._extract_module22_candidate(module22_results, 'long_put')
        short_call_candidate = self._extract_module22_candidate(module22_results, 'short_call')
        short_put_candidate = self._extract_module22_candidate(module22_results, 'short_put')

        iron_condor_available = short_call_candidate['available'] and short_put_candidate['available']
        condor_risk_source = short_call_candidate
        if (
            self._assignment_level_rank(short_put_candidate['assignment_risk_level'])
            > self._assignment_level_rank(short_call_candidate['assignment_risk_level'])
        ) or (
            self._assignment_level_rank(short_put_candidate['assignment_risk_level'])
            == self._assignment_level_rank(short_call_candidate['assignment_risk_level'])
            and short_put_candidate['assignment_penalty'] > short_call_candidate['assignment_penalty']
        ):
            condor_risk_source = short_put_candidate
        condor_assignment_penalty = max(
            short_call_candidate['assignment_penalty'],
            short_put_candidate['assignment_penalty'],
        )

        calendar_candidate = {
            'available': False,
            'strike': None,
            'module22_score': None,
            'reference_leg': None,
        }
        long_call_score = long_call_candidate['module22_score'] or float('-inf')
        long_put_score = long_put_candidate['module22_score'] or float('-inf')
        if long_call_candidate['available'] or long_put_candidate['available']:
            preferred_long_candidate = long_call_candidate
            reference_leg = 'call'
            if long_put_score > long_call_score:
                preferred_long_candidate = long_put_candidate
                reference_leg = 'put'
            elif (
                long_put_candidate['available']
                and not long_call_candidate['available']
            ):
                preferred_long_candidate = long_put_candidate
                reference_leg = 'put'

            calendar_candidate = {
                'available': True,
                'strike': preferred_long_candidate['strike'],
                'module22_score': preferred_long_candidate['module22_score'],
                'reference_leg': reference_leg,
            }

        thesis = 'no clear neutral edge'
        preferred_structure = 'Observe / Wait'
        preferred_reason = (
            'The setup is range-bound, but the volatility backdrop does not create enough asymmetry to justify '
            'deploying neutral premium or time-spread exposure yet.'
        )

        if iv_context['iv_regime'] == 'high':
            thesis = 'range premium harvesting'
            preferred_structure = 'Iron Condor'
            preferred_reason = (
                'Sideways price action plus elevated IV favors harvesting premium with defined risk rather than '
                'buying expensive optionality.'
            )
        elif iv_context['iv_regime'] == 'low':
            thesis = 'neutral time-volatility spread'
            preferred_structure = 'Calendar Spread'
            preferred_reason = (
                'Depressed IV and a contained range make a calendar spread more attractive than selling cheap premium '
                'or sitting idle without a volatility plan.'
            )

        condor_assignment_level = str(condor_risk_source.get('assignment_risk_level') or '').strip().lower()
        if preferred_structure == 'Iron Condor':
            if not iron_condor_available:
                preferred_structure = 'Observe / Wait'
                preferred_reason = (
                    'The range thesis still holds, but Module 22 did not surface balanced short-call and short-put '
                    'references, so it is cleaner to wait than force a condor.'
                )
            elif condor_assignment_level == 'high' or condor_assignment_penalty >= 8.0:
                preferred_structure = 'Observe / Wait'
                preferred_reason = (
                    'The range thesis still holds, but the short-premium legs carry elevated assignment / '
                    'early-exercise drag, so a neutral premium structure is not clean enough.'
                )

        if preferred_structure == 'Calendar Spread':
            if not calendar_candidate['available']:
                preferred_structure = 'Observe / Wait'
                preferred_reason = (
                    'The range thesis still holds, but Module 22 did not surface a usable long-premium reference near '
                    'the pivot, so waiting is cleaner than forcing a calendar.'
                )
            elif (calendar_candidate['module22_score'] or 0.0) < 55.0:
                preferred_structure = 'Observe / Wait'
                preferred_reason = (
                    'Calendar Spread fits the volatility idea, but the current strike quality is not strong enough to '
                    'justify paying carry into the position.'
                )

        why_not: Dict[str, str] = {}
        if preferred_structure != 'Observe / Wait':
            if thesis == 'range premium harvesting':
                why_not['Observe / Wait'] = (
                    'Waiting avoids risk, but it also leaves elevated range premium unmonetized despite a clean '
                    'sideways backdrop.'
                )
            elif thesis == 'neutral time-volatility spread':
                why_not['Observe / Wait'] = (
                    'Waiting is defensible, but it also passes on a relatively cheap time / volatility spread in a '
                    'contained range.'
                )
            else:
                why_not['Observe / Wait'] = (
                    'Waiting is valid, but the selected neutral structure better matches the current volatility setup.'
                )

        if preferred_structure != 'Iron Condor':
            iron_condor_parts: List[str] = []
            if not iron_condor_available:
                iron_condor_parts.append('Module 22 did not surface balanced short-call and short-put references')
            elif condor_assignment_level == 'high' or condor_assignment_penalty >= 8.0:
                iron_condor_parts.append(
                    'the short-premium legs carry elevated assignment / early-exercise penalty'
                )
            elif iv_context['iv_regime'] == 'low':
                iron_condor_parts.append('IV is not rich enough to justify selling both sides of the range')
            elif preferred_structure == 'Observe / Wait':
                iron_condor_parts.append('the range signal is not clean enough to justify two-sided short premium')
            else:
                iron_condor_parts.append('the thesis is time/volatility spread exposure, not range premium harvesting')
            why_not['Iron Condor'] = '; '.join(iron_condor_parts) + '.'

        if preferred_structure != 'Calendar Spread':
            calendar_parts: List[str] = []
            if not calendar_candidate['available']:
                calendar_parts.append('Module 22 did not surface a usable long-premium reference near the pivot')
            elif iv_context['iv_regime'] == 'high':
                calendar_parts.append('IV is already rich, so owning deferred premium is less attractive here')
            elif preferred_structure == 'Observe / Wait':
                calendar_parts.append('paying calendar carry is premature without a stronger volatility re-expansion angle')
            else:
                calendar_parts.append('rich IV is better monetized via range premium sale than through a calendar')
            why_not['Calendar Spread'] = '; '.join(calendar_parts) + '.'

        structure_evidence = {
            'Observe / Wait': {
                'entry_reference': round(current_price, 2),
                'midpoint': round(midpoint, 2) if midpoint is not None else None,
            },
            'Iron Condor': {
                'available': iron_condor_available,
                'short_put_strike': round(short_put_candidate['strike'], 2)
                if short_put_candidate['strike'] is not None else None,
                'short_call_strike': round(short_call_candidate['strike'], 2)
                if short_call_candidate['strike'] is not None else None,
                'short_put_score': round(short_put_candidate['module22_score'], 2)
                if short_put_candidate['module22_score'] is not None else None,
                'short_call_score': round(short_call_candidate['module22_score'], 2)
                if short_call_candidate['module22_score'] is not None else None,
                'assignment_risk_level': condor_risk_source['assignment_risk_level'] or None,
                'assignment_penalty': round(condor_assignment_penalty, 2),
            },
            'Calendar Spread': {
                'available': calendar_candidate['available'],
                'pivot_strike': round(calendar_candidate['strike'], 2)
                if calendar_candidate['strike'] is not None else None,
                'module22_score': round(calendar_candidate['module22_score'], 2)
                if calendar_candidate['module22_score'] is not None else None,
                'reference_leg': calendar_candidate['reference_leg'],
            },
        }

        return {
            'status': 'available',
            'thesis': thesis,
            'preferred_structure': preferred_structure,
            'preferred_reason': preferred_reason,
            'why_not_other_structures': why_not,
            'market_context': market_context,
            'structure_evidence': structure_evidence,
        }

    def _round_to_strike(self, price: float) -> float:
        """
        Round to a practical strike interval.

        Rules:
        - price < 25: 0.5
        - 25 <= price < 200: 1.0
        - price >= 200: 5.0
        """
        if price < 25:
            interval = 0.5
        elif price < 200:
            interval = 1.0
        else:
            interval = 5.0

        return round(price / interval) * interval

    def _calculate_risk_reward_ratio(
        self,
        strategy_name: str,
        current_price: float,
        strike: float,
        premium: Optional[float],
        target_price: Optional[float] = None,
        stop_loss: Optional[float] = None,
        spread_width: Optional[float] = None,
    ) -> Dict:
        """
        Calculate payoff metrics only when live contract pricing is available.

        Without an observed premium, and for spreads without an observed width,
        this function intentionally withholds R/R instead of fabricating values.
        """
        if premium is None or premium <= 0:
            return {
                'risk_reward_ratio': None,
                'max_profit': None,
                'max_loss': None,
                'break_even': None,
                'pricing_status': 'requires_live_option_pricing',
            }

        if 'Long Call' in strategy_name:
            max_loss = premium
            if target_price and target_price > strike:
                potential_profit = max(0, target_price - strike - premium)
            else:
                potential_profit = max(0, current_price * 1.10 - strike - premium)
            break_even = strike + premium

        elif 'Long Put' in strategy_name:
            max_loss = premium
            if target_price and target_price < strike:
                potential_profit = max(0, strike - target_price - premium)
            else:
                potential_profit = max(0, strike - current_price * 0.90 - premium)
            break_even = strike - premium

        elif 'Short Put' in strategy_name:
            max_loss = strike - premium
            potential_profit = premium
            break_even = strike - premium

        elif 'Covered Call' in strategy_name:
            stock_basis = current_price
            cap_price = strike
            if target_price is not None:
                cap_price = min(strike, target_price)
            max_loss = max(0.0, stock_basis - premium)
            potential_profit = max(0.0, cap_price - stock_basis) + premium
            break_even = stock_basis - premium

        elif 'Short Call' in strategy_name:
            max_loss = float('inf')
            potential_profit = premium
            break_even = strike + premium

        elif 'Spread' in strategy_name or 'Iron Condor' in strategy_name:
            if spread_width is None or spread_width <= 0:
                return {
                    'risk_reward_ratio': None,
                    'max_profit': None,
                    'max_loss': None,
                    'break_even': None,
                    'pricing_status': 'requires_live_spread_width',
                }
            if 'Bull' in strategy_name or 'Bear' in strategy_name:
                max_loss = spread_width - premium
                potential_profit = premium
            else:
                max_loss = spread_width * 0.5
                potential_profit = premium
            break_even = current_price

        elif 'Straddle' in strategy_name:
            if 'Long' in strategy_name:
                max_loss = 2 * premium
                potential_profit = current_price * 0.15 - 2 * premium
            else:
                max_loss = float('inf')
                potential_profit = 2 * premium
            break_even = current_price

        else:
            if target_price and stop_loss:
                max_loss = abs(stop_loss - current_price)
                potential_profit = abs(target_price - current_price)
            else:
                max_loss = current_price * 0.05
                potential_profit = current_price * 0.10
            break_even = current_price

        if max_loss > 0 and max_loss != float('inf'):
            risk_reward_ratio = potential_profit / max_loss
        else:
            risk_reward_ratio = None

        return {
            'risk_reward_ratio': risk_reward_ratio,
            'max_profit': potential_profit,
            'max_loss': max_loss,
            'break_even': break_even,
            'pricing_status': 'priced_from_live_contracts',
        }

    def _build_structure_context(
        self,
        strategy_name: str,
        iv_state: str,
        days_to_expiry: int,
        valuation: str,
        is_near_support: bool,
        is_near_resistance: bool,
    ) -> Dict[str, object]:
        if strategy_name == 'Long Call':
            return {
                'thesis_type': 'directional_upside_breakout',
                'trade_intent': '用有限風險換取上行凸性，不以接貨為目標',
                'book_principles': [
                    '低 IV 時優先考慮 Long premium',
                    'Long Call 適合方向已明確且希望保留凸性',
                ],
                'structure_comparison': {
                    'why_this': '這裡重點是抓上行加速，而不是在回調時被動接貨。',
                    'why_not_buy_stock': '直接買股雖然沒有 Theta，但會佔用更多資本，且失去用有限風險換取凸性的優勢。',
                    'why_not_short_put': 'Short Put 更適合願意接貨、重視收權利金的人。',
                    'why_not_synthetic': '合成正股更接近持股，通常需要更多保證金，且下行暴露更接近正股。',
                },
            }

        if strategy_name == 'Bull Call Spread':
            return {
                'thesis_type': 'directional_upside_with_cost_control',
                'trade_intent': '看漲，但先控制權利金與 Theta 壓力',
                'book_principles': [
                    '低 IV 仍可買方結構，但要管理成本',
                    '若目標價有限，價差比裸 Long Call 更有效率',
                ],
                'structure_comparison': {
                    'why_this': '你看漲，但不需要無限上行敞口，先用價差壓低成本。',
                    'why_not_long_call': 'Long Call 保留更多凸性，但會付出更高時間值成本。',
                    'why_not_short_put': 'Short Put 不是買突破，而是收權利金等回調。',
                },
            }

        if strategy_name == 'Bull Put Spread':
            return {
                'thesis_type': 'bullish_premium_selling_defined_risk',
                'trade_intent': '高 IV 環境下收權利金，但先把裸賣風險封頂',
                'book_principles': [
                    '高 IV 時優先考慮賣方結構',
                    '若不想裸賣 Put，可先用定義風險價差',
                ],
                'structure_comparison': {
                    'why_this': '高 IV 配合支撐位時，收權利金合理，但定義風險比裸賣 Put 更穩健。',
                    'why_not_long_call': '高 IV 時 Long Call 容易為昂貴時間值買單。',
                    'book_alternative': '如果你的真正目標是低位接貨，而且願意承擔 assignment，書本思路更接近 Short Put。',
                },
            }

        if strategy_name == 'Short Put':
            intent = '在高 IV 或估值有吸引力時，以收權利金方式等待接貨'
            if days_to_expiry >= 45:
                intent += '，偏向中期條件式建倉'
            return {
                'thesis_type': 'bullish_accumulation_via_put_sale',
                'trade_intent': intent,
                'book_principles': [
                    'Short Put 的核心不是單純看漲，而是願意用折讓成本接貨',
                    '越接近支撐或估值區，Short Put 越符合累積倉位邏輯',
                ],
                'structure_comparison': {
                    'why_this': '這不是追突破，而是用期權金降低未來持股成本。',
                    'why_not_buy_stock': '直接買股會立即動用完整資本，無法像 Short Put 那樣先收時間值再決定是否接貨。',
                    'why_not_long_call': 'Long Call 更適合抓快速上衝；若股價只是慢升，Short Put 通常更符合書中思路。',
                    'why_not_synthetic': '合成正股更接近直接持股，不如 Short Put 那樣先收時間值再決定是否接貨。',
                },
            }

        if strategy_name == 'Long Put':
            return {
                'thesis_type': 'directional_downside_convexity',
                'trade_intent': '用有限風險換取下行凸性',
                'book_principles': [
                    '低 IV 時優先考慮買方保護或方向性下行倉位',
                    'Long Put 適合跌破支撐或下跌加速',
                ],
                'structure_comparison': {
                    'why_this': '你要的是下行加速的收益凸性。',
                    'why_not_bear_call_spread': 'Bear Call Spread 更偏向高 IV 收權利金，不是主動買跌。',
                },
            }

        if strategy_name == 'Bear Call Spread':
            return {
                'thesis_type': 'bearish_premium_selling_defined_risk',
                'trade_intent': '高 IV 偏空時收權利金，並限制裸空 Call 風險',
                'book_principles': [
                    '高 IV 偏空時，優先考慮賣方價差而不是裸 Short Call',
                    '定義風險比無上限風險更適合系統默認推薦',
                ],
                'structure_comparison': {
                    'why_this': '這裡重點是高 IV 收權利金，不是承擔裸 Short Call 的無上限風險。',
                    'why_not_long_put': '若 IV 很高，Long Put 容易為貴波動率付費。',
                },
            }

        if strategy_name == 'Iron Condor':
            return {
                'thesis_type': 'neutral_range_premium_selling',
                'trade_intent': '市場區間震盪時收雙邊時間值',
                'book_principles': [
                    '區間市配合高 IV 時，賣方中性結構更有優勢',
                ],
                'structure_comparison': {
                    'why_this': '方向 edge 不強，但波動率偏高且預期維持區間。',
                },
            }

        if strategy_name == 'Calendar Spread':
            return {
                'thesis_type': 'neutral_time_and_volatility_spread',
                'trade_intent': '在低 IV 或預期近端時間值加速流失時做期限錯配',
                'book_principles': [
                    '低 IV 中性時，不一定只能觀望，也可做期限結構',
                ],
                'structure_comparison': {
                    'why_this': '你不是押大方向，而是在押時間結構與波動率回歸。',
                },
            }

        if strategy_name == 'Covered Call':
            return {
                'thesis_type': 'shareholder_income_with_capped_upside',
                'trade_intent': 'Harvest call premium against owned shares while accepting capped upside on the covered lot.',
                'book_principles': [
                    'Covered Call is a stock-management trade, not a naked short call.',
                    'Sell the call only at a strike where you are willing to let the covered shares be called away.',
                ],
                'structure_comparison': {
                    'why_this': 'You keep the stock exposure but monetize time value on shares you already own.',
                    'why_not_buy_stock': 'Buy-and-hold keeps all upside, but it gives up premium income that may be attractive in richer IV.',
                },
            }

        return {
            'thesis_type': None,
            'trade_intent': None,
            'book_principles': None,
            'structure_comparison': None,
        }

    def synthesize_market_environment(
        self,
        *,
        fundamental_health_score: Optional[float] = None,
        trend: Optional[str] = None,
        momentum_score: Optional[float] = None,
        iv_hv_ratio: Optional[float] = None,
        iv_rank: Optional[float] = None,
        days_to_event: Optional[float] = None,
        weights_config: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Layer-2 environment synthesis fusing fundamentals, technicals, VRP, and events."""
        from utils.scoring_weights import load_scoring_weights

        cfg = weights_config if isinstance(weights_config, dict) else load_scoring_weights()
        thr = cfg["environment_thresholds"]
        weights_version = str(cfg.get("weights_version") or "unknown")

        reasons: List[str] = []
        components: Dict[str, str] = {}

        fund_val = self._safe_float(fundamental_health_score)
        if fund_val is None:
            components["fundamental_health"] = "unavailable"
        elif fund_val >= float(thr["fundamental_healthy_score"]):
            components["fundamental_health"] = "healthy"
            reasons.append(f"基本面健康度偏強 ({fund_val:.1f})")
        elif fund_val <= float(thr["fundamental_weak_score"]):
            components["fundamental_health"] = "weak"
            reasons.append(f"基本面健康度偏弱 ({fund_val:.1f})")
        else:
            components["fundamental_health"] = "neutral"

        trend_norm = str(trend or "").strip().lower()
        mom_val = self._safe_float(momentum_score)
        if trend_norm in {"up", "bullish", "uptrend"}:
            tech_bias = "bullish"
        elif trend_norm in {"down", "bearish", "downtrend"}:
            tech_bias = "bearish"
        elif trend_norm in {"sideways", "neutral", "range"}:
            tech_bias = "neutral"
        else:
            tech_bias = "unavailable"
        if tech_bias == "unavailable" and mom_val is not None:
            # Align Module 21 [0, 1] output scale to [0, 100] config thresholds.
            mom_scaled = mom_val * 100.0 if 0.0 <= mom_val <= 1.0 else mom_val
            if mom_scaled >= float(thr["momentum_bullish_score"]):
                tech_bias = "bullish"
            elif mom_scaled <= float(thr["momentum_bearish_score"]):
                tech_bias = "bearish"
            else:
                tech_bias = "neutral"
        components["technical_bias"] = tech_bias
        if tech_bias == "bullish":
            reasons.append("技術趨勢/動能偏多")
        elif tech_bias == "bearish":
            reasons.append("技術趨勢/動能偏空")
        elif tech_bias == "neutral":
            reasons.append("技術趨勢偏盤整")

        vrp_val = self._safe_float(iv_hv_ratio)
        ivr_val = self._safe_float(iv_rank)
        if (vrp_val is not None and vrp_val >= float(thr["vrp_rich_iv_hv_ratio"])) or (
            ivr_val is not None and ivr_val >= float(thr["iv_rank_high"])
        ):
            vol_bias = "short_premium"
            reasons.append("波動率溢價偏高（IV 相對 HV / Rank 偏貴），較有利賣方策略")
        elif (vrp_val is not None and vrp_val <= float(thr["vrp_cheap_iv_hv_ratio"])) or (
            ivr_val is not None and ivr_val <= float(thr["iv_rank_low"])
        ):
            vol_bias = "long_premium"
            reasons.append("波動率偏低（IV 相對 HV / Rank 偏便宜），較有利買方策略")
        elif vrp_val is None and ivr_val is None:
            vol_bias = "unavailable"
        else:
            vol_bias = "balanced"
        components["volatility_bias"] = vol_bias

        dte_ev = self._safe_float(days_to_event)
        event_near = dte_ev is not None and 0 <= dte_ev <= float(thr["event_proximity_days"])
        components["event_risk"] = "elevated" if event_near else ("clear" if dte_ev is not None else "unavailable")
        if event_near:
            reasons.append(f"距離事件僅 {dte_ev:.0f} 天，需留意 IV crush 與跳空風險")

        favored_strategies: List[str] = []
        if tech_bias == "bullish":
            if vol_bias == "short_premium":
                posture = "bullish_short_premium"
                favored_strategies = ["short_put", "long_call"]
            elif vol_bias == "long_premium":
                posture = "bullish_long_premium"
                favored_strategies = ["long_call", "short_put"]
            else:
                posture = "bullish_balanced"
                favored_strategies = ["long_call", "short_put"]
        elif tech_bias == "bearish":
            if vol_bias == "short_premium":
                posture = "bearish_short_premium"
                favored_strategies = ["short_call", "long_put"]
            elif vol_bias == "long_premium":
                posture = "bearish_long_premium"
                favored_strategies = ["long_put", "short_call"]
            else:
                posture = "bearish_balanced"
                favored_strategies = ["long_put", "short_call"]
        elif tech_bias == "neutral" and vol_bias == "short_premium":
            posture = "neutral_short_premium"
            favored_strategies = ["short_put", "short_call"]
        elif tech_bias == "unavailable" and vol_bias == "unavailable":
            posture = "unavailable"
            favored_strategies = []
            reasons.append("缺少技術與波動率環境資料，暫不產生跨策略偏向")
        else:
            posture = "wait_or_balanced"
            favored_strategies = []

        return {
            "weights_version": weights_version,
            "posture": posture,
            "favored_strategies": favored_strategies,
            "components": components,
            "inputs": {
                "fundamental_health_score": fund_val,
                "trend": trend,
                "momentum_score": mom_val,
                "iv_hv_ratio": vrp_val,
                "iv_rank": ivr_val,
                "days_to_event": dte_ev,
            },
            "reasons": reasons,
        }

    def recommend(
        self,
        current_price: float,
        iv_rank: Optional[float],
        iv_percentile: Optional[float],
        iv_hv_ratio: float,
        support_level: float,
        resistance_level: float,
        trend: str,
        valuation: str,
        days_to_expiry: int,
        module22_results: Optional[Dict[str, Any]] = None,
        shareholder_context: Optional[Dict[str, Any]] = None,
        execution_quality_context: Optional[Dict[str, Any]] = None,
    ) -> List[StrategyRecommendation]:
        recommendations = []
        shareholder_context = shareholder_context or {}
        shares_owned = max(0, int(float(shareholder_context.get('shares_owned') or 0)))
        share_cost_basis = self._safe_float(shareholder_context.get('share_cost_basis'))
        iv_rank_text = f"{iv_rank:.1f}%" if iv_rank is not None else "N/A"
        iv_percentile_text = f"{iv_percentile:.1f}%" if iv_percentile is not None else "N/A"
        logger.info(
            f"* Strategy recommendation analysis: Price=${current_price}, IV Rank={iv_rank_text}, "
            f"IV Percentile={iv_percentile_text}, IV/HV={iv_hv_ratio:.2f}, Trend={trend}"
        )

        iv_context = self._classify_iv_context(iv_rank, iv_percentile, iv_hv_ratio)
        is_high_iv = iv_context['is_high_iv']
        is_low_iv = iv_context['is_low_iv']
        is_neutral_iv = iv_context['is_neutral_iv']
        missing_iv_rank = iv_context['missing_iv_rank']

        logger.info(f"  IV regime: High={is_high_iv}, Low={is_low_iv}, Neutral={is_neutral_iv}")
        if missing_iv_rank:
            logger.info("  IV Rank/Percentile unavailable, using IV/HV ratio as fallback")

        def iv_reason(level: str) -> str:
            if level == iv_context['iv_regime']:
                return iv_context['iv_reason']
            if level == 'neutral':
                return iv_context['iv_reason'] if iv_context['iv_regime'] == 'neutral' else (
                    f"IV Rank {iv_rank:.0f}% is neutral" if iv_rank is not None else (
                        f"IV Percentile {iv_percentile:.0f}% is neutral" if iv_percentile is not None
                        else f"IV Rank missing; IV/HV ratio {iv_hv_ratio:.2f} is near fair value"
                    )
                )
            return iv_context['iv_reason']

        fallback_vol_reasons = []
        if missing_iv_rank:
            fallback_vol_reasons.append("IV Rank/Percentile unavailable; decision falls back to IV/HV ratio")

        has_valid_levels = support_level > 0 and resistance_level > 0 and resistance_level > support_level
        if has_valid_levels:
            is_near_support = current_price > 0 and abs(current_price - support_level) / current_price < 0.03
            is_near_resistance = current_price > 0 and abs(resistance_level - current_price) / current_price < 0.03
        else:
            is_near_support = False
            is_near_resistance = False
            logger.warning(
                f"  ! Invalid support/resistance levels: support={support_level}, resistance={resistance_level}"
            )

        bullish_stop = support_level * 0.98 if support_level > 0 else current_price * 0.95
        bullish_target = resistance_level if resistance_level > current_price else current_price * 1.08
        bearish_stop = resistance_level * 1.02 if resistance_level > 0 else current_price * 1.05
        bearish_target = support_level if 0 < support_level < current_price else current_price * 0.92

        bullish_setup = (
            trend == 'Up'
            or (trend == 'Sideways' and is_near_support)
            or (trend != 'Down' and valuation == 'Undervalued')
        )
        bearish_setup = (
            trend == 'Down'
            or (trend == 'Sideways' and is_near_resistance)
            or (trend != 'Up' and valuation == 'Overvalued')
        )
        if bullish_setup and not bearish_setup:
            reasoning = []
            if trend == 'Up':
                reasoning.append('Trend is up')
            if is_near_support:
                reasoning.append(f'Price is near support ${support_level:.2f}')
            if valuation == 'Undervalued':
                reasoning.append('Valuation is attractive')

            if is_low_iv:
                long_call_context = self._build_structure_context(
                    'Long Call',
                    'low',
                    days_to_expiry,
                    valuation,
                    is_near_support,
                    is_near_resistance,
                )
                recommendations.append(
                    StrategyRecommendation(
                        strategy_name='Long Call',
                        direction='Bullish',
                        confidence='High' if len(reasoning) >= 2 else 'Medium',
                        reasoning=reasoning + [iv_reason('low'), 'Low IV favors long premium exposure'] + fallback_vol_reasons,
                        key_levels={'stop_loss': bullish_stop, 'target': bullish_target},
                        suggested_strike=self._round_to_strike(current_price),
                        thesis_type=long_call_context['thesis_type'],
                        trade_intent=long_call_context['trade_intent'],
                        book_principles=long_call_context['book_principles'],
                        structure_comparison=long_call_context['structure_comparison'],
                    )
                )
                bull_call_context = self._build_structure_context(
                    'Bull Call Spread',
                    'low',
                    days_to_expiry,
                    valuation,
                    is_near_support,
                    is_near_resistance,
                )
                recommendations.append(
                    StrategyRecommendation(
                        strategy_name='Bull Call Spread',
                        direction='Bullish',
                        confidence='Medium',
                        reasoning=reasoning + [iv_reason('low'), 'Use a spread to control cost and theta'] + fallback_vol_reasons,
                        key_levels={'stop_loss': support_level if support_level > 0 else bullish_stop, 'target': bullish_target},
                        suggested_strike=self._round_to_strike(current_price),
                        thesis_type=bull_call_context['thesis_type'],
                        trade_intent=bull_call_context['trade_intent'],
                        book_principles=bull_call_context['book_principles'],
                        structure_comparison=bull_call_context['structure_comparison'],
                    )
                )
            elif is_high_iv:
                bull_put_context = self._build_structure_context(
                    'Bull Put Spread',
                    'high',
                    days_to_expiry,
                    valuation,
                    is_near_support,
                    is_near_resistance,
                )
                recommendations.append(
                    StrategyRecommendation(
                        strategy_name='Bull Put Spread',
                        direction='Bullish',
                        confidence='High' if is_near_support else 'Medium',
                        reasoning=reasoning + [iv_reason('high'), 'Prefer defined-risk premium selling in high IV'] + fallback_vol_reasons,
                        key_levels={'break_even': support_level if support_level > 0 else current_price * 0.97, 'target': bullish_target},
                        suggested_strike=self._round_to_strike(support_level if support_level > 0 else current_price * 0.97),
                        thesis_type=bull_put_context['thesis_type'],
                        trade_intent=bull_put_context['trade_intent'],
                        book_principles=bull_put_context['book_principles'],
                        structure_comparison=bull_put_context['structure_comparison'],
                    )
                )
                if is_near_support or valuation == 'Undervalued':
                    short_put_context = self._build_structure_context(
                        'Short Put',
                        'high',
                        days_to_expiry,
                        valuation,
                        is_near_support,
                        is_near_resistance,
                    )
                    recommendations.append(
                        StrategyRecommendation(
                            strategy_name='Short Put',
                            direction='Bullish',
                            confidence='Medium',
                            reasoning=reasoning + [
                                iv_reason('high'),
                                'Use Short Put only if you are willing to take assignment and accumulate shares',
                            ] + fallback_vol_reasons,
                            key_levels={
                                'assignment_reference': support_level if support_level > 0 else current_price * 0.97,
                                'target': bullish_target,
                            },
                            suggested_strike=self._round_to_strike(
                                support_level if support_level > 0 else current_price * 0.97
                            ),
                            thesis_type=short_put_context['thesis_type'],
                            trade_intent=short_put_context['trade_intent'],
                            book_principles=short_put_context['book_principles'],
                            structure_comparison=short_put_context['structure_comparison'],
                        )
                    )
            elif is_neutral_iv and trend == 'Up':
                bull_call_context = self._build_structure_context(
                    'Bull Call Spread',
                    'neutral',
                    days_to_expiry,
                    valuation,
                    is_near_support,
                    is_near_resistance,
                )
                recommendations.append(
                    StrategyRecommendation(
                        strategy_name='Bull Call Spread',
                        direction='Bullish',
                        confidence='Medium',
                        reasoning=reasoning + [iv_reason('neutral'), 'Normal IV favors defined-risk directional debit spreads'] + fallback_vol_reasons,
                        key_levels={'stop_loss': support_level if support_level > 0 else bullish_stop, 'target': bullish_target},
                        suggested_strike=self._round_to_strike(current_price),
                        thesis_type=bull_call_context['thesis_type'],
                        trade_intent=bull_call_context['trade_intent'],
                        book_principles=bull_call_context['book_principles'],
                        structure_comparison=bull_call_context['structure_comparison'],
                    )
                )

        if bearish_setup and not bullish_setup:
            reasoning = []
            if trend == 'Down':
                reasoning.append('Trend is down')
            if is_near_resistance:
                reasoning.append(f'Price is near resistance ${resistance_level:.2f}')
            if valuation == 'Overvalued':
                reasoning.append('Valuation is stretched')

            if is_low_iv:
                long_put_context = self._build_structure_context(
                    'Long Put',
                    'low',
                    days_to_expiry,
                    valuation,
                    is_near_support,
                    is_near_resistance,
                )
                recommendations.append(
                    StrategyRecommendation(
                        strategy_name='Long Put',
                        direction='Bearish',
                        confidence='High' if len(reasoning) >= 2 else 'Medium',
                        reasoning=reasoning + [iv_reason('low'), 'Low IV favors buying downside protection'] + fallback_vol_reasons,
                        key_levels={'stop_loss': bearish_stop, 'target': bearish_target},
                        suggested_strike=self._round_to_strike(current_price),
                        thesis_type=long_put_context['thesis_type'],
                        trade_intent=long_put_context['trade_intent'],
                        book_principles=long_put_context['book_principles'],
                        structure_comparison=long_put_context['structure_comparison'],
                    )
                )
            elif is_high_iv:
                bear_call_context = self._build_structure_context(
                    'Bear Call Spread',
                    'high',
                    days_to_expiry,
                    valuation,
                    is_near_support,
                    is_near_resistance,
                )
                recommendations.append(
                    StrategyRecommendation(
                        strategy_name='Bear Call Spread',
                        direction='Bearish',
                        confidence='High' if is_near_resistance else 'Medium',
                        reasoning=reasoning + [iv_reason('high'), 'Prefer defined-risk bearish premium selling in high IV'] + fallback_vol_reasons,
                        key_levels={'break_even': resistance_level if resistance_level > 0 else current_price * 1.03, 'target': bearish_target},
                        suggested_strike=self._round_to_strike(resistance_level if resistance_level > 0 else current_price * 1.03),
                        thesis_type=bear_call_context['thesis_type'],
                        trade_intent=bear_call_context['trade_intent'],
                        book_principles=bear_call_context['book_principles'],
                        structure_comparison=bear_call_context['structure_comparison'],
                    )
                )
            elif is_neutral_iv and trend == 'Down':
                bear_put_context = self._build_structure_context(
                    'Bear Put Spread',
                    'neutral',
                    days_to_expiry,
                    valuation,
                    is_near_support,
                    is_near_resistance,
                )
                recommendations.append(
                    StrategyRecommendation(
                        strategy_name='Bear Put Spread',
                        direction='Bearish',
                        confidence='Medium',
                        reasoning=reasoning + [iv_reason('neutral'), 'Normal IV favors defined-risk directional debit spreads'] + fallback_vol_reasons,
                        key_levels={'stop_loss': bearish_stop, 'target': bearish_target},
                        suggested_strike=self._round_to_strike(current_price),
                        thesis_type=bear_put_context['thesis_type'],
                        trade_intent=bear_put_context['trade_intent'],
                        book_principles=bear_put_context['book_principles'],
                        structure_comparison=bear_put_context['structure_comparison'],
                    )
                )

        if trend == 'Sideways' and not is_near_support and not is_near_resistance:
            reasoning = ['Price is range-bound', 'No clear breakout or breakdown signal']

            if is_high_iv:
                iron_condor_context = self._build_structure_context(
                    'Iron Condor',
                    'high',
                    days_to_expiry,
                    valuation,
                    is_near_support,
                    is_near_resistance,
                )
                recommendations.append(
                    StrategyRecommendation(
                        strategy_name='Iron Condor',
                        direction='Neutral',
                        confidence='High',
                        reasoning=reasoning + [iv_reason('high'), 'Range plus high IV favors premium-selling range structures'] + fallback_vol_reasons,
                        key_levels={'upper': resistance_level if resistance_level > 0 else current_price * 1.05, 'lower': support_level if support_level > 0 else current_price * 0.95},
                        suggested_strike=self._round_to_strike(current_price),
                        thesis_type=iron_condor_context['thesis_type'],
                        trade_intent=iron_condor_context['trade_intent'],
                        book_principles=iron_condor_context['book_principles'],
                        structure_comparison=iron_condor_context['structure_comparison'],
                    )
                )
                recommendations.append(
                    StrategyRecommendation(
                        strategy_name='Butterfly Spread',
                        direction='Neutral',
                        confidence='Medium',
                        reasoning=reasoning + [iv_reason('high'), 'Butterfly keeps risk defined while targeting a range'] + fallback_vol_reasons,
                        key_levels={'pivot': current_price},
                        suggested_strike=self._round_to_strike(current_price),
                    )
                )
            elif is_low_iv:
                calendar_context = self._build_structure_context(
                    'Calendar Spread',
                    'low',
                    days_to_expiry,
                    valuation,
                    is_near_support,
                    is_near_resistance,
                )
                recommendations.append(
                    StrategyRecommendation(
                        strategy_name='Calendar Spread',
                        direction='Neutral',
                        confidence='Medium',
                        reasoning=reasoning + [iv_reason('low'), 'Calendar spread benefits if IV normalizes higher'] + fallback_vol_reasons,
                        key_levels={'pivot': current_price},
                        suggested_strike=self._round_to_strike(current_price),
                        thesis_type=calendar_context['thesis_type'],
                        trade_intent=calendar_context['trade_intent'],
                        book_principles=calendar_context['book_principles'],
                        structure_comparison=calendar_context['structure_comparison'],
                    )
                )
                recommendations.append(
                    StrategyRecommendation(
                        strategy_name='Long Straddle',
                        direction='Neutral',
                        confidence='Low',
                        reasoning=reasoning + [iv_reason('low'), 'Only valid if a large move is expected soon'] + fallback_vol_reasons,
                        key_levels={'pivot': current_price},
                        suggested_strike=self._round_to_strike(current_price),
                    )
                )
            else:
                recommendations.append(
                    StrategyRecommendation(
                        strategy_name='Observe / Wait',
                        direction='Neutral',
                        confidence='Low',
                        reasoning=reasoning + [iv_reason('neutral'), 'No clear edge in direction or volatility right now'] + fallback_vol_reasons,
                        key_levels={'upper': resistance_level if resistance_level > 0 else current_price * 1.03, 'lower': support_level if support_level > 0 else current_price * 0.97},
                        suggested_strike=None,
                    )
                )

        if not recommendations:
            logger.info('  No strong setup matched; generating conservative fallback recommendation')
            if is_low_iv:
                recommendations.append(
                    StrategyRecommendation(
                        strategy_name='Long Call/Put',
                        direction='Neutral',
                        confidence='Low',
                        reasoning=[iv_reason('low'), 'Low IV favors long premium strategies', 'Choose Call or Put only after direction is clearer'] + fallback_vol_reasons,
                        key_levels={'current': current_price},
                        suggested_strike=self._round_to_strike(current_price),
                    )
                )
            else:
                recommendations.append(
                    StrategyRecommendation(
                        strategy_name='Observe / Wait',
                        direction='Neutral',
                        confidence='Low',
                        reasoning=[iv_reason('neutral' if is_neutral_iv else 'high'), 'Conditions are not strong enough for a high-quality trade setup'] + fallback_vol_reasons,
                        key_levels={'current': current_price},
                        suggested_strike=None,
                    )
                )

        if shares_owned >= 100:
            shareholder_comparison = self.compare_shareholder_structures(
                current_price=current_price,
                iv_rank=iv_rank,
                iv_percentile=iv_percentile,
                iv_hv_ratio=iv_hv_ratio,
                support_level=support_level,
                resistance_level=resistance_level,
                trend=trend,
                valuation=valuation,
                days_to_expiry=days_to_expiry,
                shares_owned=shares_owned,
                share_cost_basis=share_cost_basis,
                module22_results=module22_results,
            )
            if shareholder_comparison.get('status') == 'available' and shareholder_comparison.get('preferred_structure') == 'Covered Call':
                covered_call_context = self._build_structure_context(
                    'Covered Call',
                    iv_context['iv_regime'],
                    days_to_expiry,
                    valuation,
                    is_near_support,
                    is_near_resistance,
                )
                covered_evidence = (shareholder_comparison.get('structure_evidence') or {}).get('Covered Call', {}) or {}
                covered_market = shareholder_comparison.get('market_context', {}) or {}
                covered_reasoning = [
                    f"{covered_market.get('covered_contracts', shares_owned // 100)} covered contract(s) can be sold against {shares_owned} owned shares",
                    shareholder_comparison.get('preferred_reason') or 'Covered call fits the shareholder context',
                    'Covered call keeps the stock position but caps upside above the call strike on the covered shares',
                ]
                if iv_context['iv_reason'] not in covered_reasoning:
                    covered_reasoning.append(iv_context['iv_reason'])
                if covered_market.get('uncovered_shares'):
                    covered_reasoning.append(f"{covered_market['uncovered_shares']} share(s) would remain uncovered")

                covered_call_rec = StrategyRecommendation(
                    strategy_name='Covered Call',
                    direction='Bullish',
                    confidence='High' if iv_context['iv_regime'] == 'high' else 'Medium',
                    reasoning=covered_reasoning + fallback_vol_reasons,
                    key_levels={
                        'stop_loss': bullish_stop,
                        'target': resistance_level if resistance_level > 0 else current_price * 1.03,
                        'call_away': covered_evidence.get('strike') or resistance_level or None,
                    },
                    suggested_strike=covered_evidence.get('strike') or self._round_to_strike(
                        resistance_level if resistance_level > 0 else current_price * 1.03
                    ),
                    thesis_type=covered_call_context['thesis_type'],
                    trade_intent=covered_call_context['trade_intent'],
                    book_principles=covered_call_context['book_principles'],
                    structure_comparison=covered_call_context['structure_comparison'],
                )
                recommendations.insert(0, covered_call_rec)

        confidence_map = {'High': 3, 'Medium': 2, 'Low': 1}
        pricing_note = (
            'Risk/reward is withheld here until live option premium and spread width are available'
        )
        pricing_requirements = (
            'Resolve final strike, premium, and defined-risk width from live option quotes before sizing'
        )

        for rec in recommendations:
            self._attach_rule_sources(rec)
            target_price = rec.key_levels.get('target')
            stop_loss = rec.key_levels.get('stop_loss')

            if rec.suggested_strike:
                rr_result = self._calculate_risk_reward_ratio(
                    strategy_name=rec.strategy_name,
                    current_price=current_price,
                    strike=rec.suggested_strike,
                    premium=None,
                    target_price=target_price,
                    stop_loss=stop_loss,
                )

                rec.risk_reward_ratio = rr_result['risk_reward_ratio']
                rec.max_profit = rr_result['max_profit']
                rec.max_loss = rr_result['max_loss']
                rec.risk_model = rr_result.get('pricing_status')
                rec.pricing_requirements = pricing_requirements

                if rec.risk_reward_ratio is None:
                    if pricing_note not in rec.reasoning:
                        rec.reasoning.append(pricing_note)
                else:
                    if rec.risk_reward_ratio > 2.0 and rec.confidence == 'Medium':
                        rec.confidence = 'High'
                        rec.reasoning.append(f'Risk/reward improved to {rec.risk_reward_ratio:.2f}:1')
                        logger.info(f"  Confidence upgraded: {rec.strategy_name} R/R={rec.risk_reward_ratio:.2f}")
                    elif rec.risk_reward_ratio < 1.0 and rec.confidence == 'High':
                        rec.confidence = 'Medium'
                        rec.reasoning.append(f'Risk/reward weakened to {rec.risk_reward_ratio:.2f}:1')
                        logger.info(f"  Confidence downgraded: {rec.strategy_name} R/R={rec.risk_reward_ratio:.2f}")
                    elif rec.risk_reward_ratio >= 1.0:
                        rec.reasoning.append(f'Risk/reward ratio {rec.risk_reward_ratio:.2f}:1')

        recommendations = self._apply_execution_quality_gates(recommendations, execution_quality_context)
        # C-06 & R2-M04: Apply CBOE EOD macro volatility regime guardrail to short-vol strategies
        macro_vol = (execution_quality_context or {}).get('macro_volatility_regime') if isinstance(execution_quality_context, dict) else None
        if isinstance(macro_vol, dict):
            guardrail = str(macro_vol.get('short_vol_guardrail') or '').strip().lower()
            term_struct = str(macro_vol.get('term_structure') or 'unknown')
            if guardrail in {'restrict_short_vol', 'block_short_vol', 'caution', 'caution_short_vol'}:
                short_vol_tokens = (
                    'short',
                    'iron condor',
                    'iron butterfly',
                    'butterfly spread',
                    'credit',
                    'bear call spread',
                    'bull put spread',
                    'covered call',
                )
                guardrail_reason = f"cboe_macro_guardrail:{guardrail}"
                for rec in recommendations:
                    name_low = str(rec.strategy_name or '').lower()
                    if any(tok in name_low for tok in short_vol_tokens):
                        if guardrail in {'restrict_short_vol', 'block_short_vol'}:
                            rec.confidence = 'Low'
                            rec.execution_gate_status = 'blocked'
                            if guardrail_reason not in rec.execution_gate_reasons:
                                rec.execution_gate_reasons.append(guardrail_reason)
                            rec.reasoning.append(
                                f"Macro volatility guardrail ({guardrail}, VIX term_structure={term_struct}): blocks short-volatility structures"
                            )
                        else:
                            if rec.confidence == 'High':
                                rec.confidence = 'Medium'
                            rec.reasoning.append(
                                f"Macro volatility guardrail ({guardrail}, VIX term_structure={term_struct}): exercise caution on short-volatility structures"
                            )
                if (
                    guardrail in {'restrict_short_vol', 'block_short_vol'}
                    and recommendations
                    and all(rec.execution_gate_status == 'blocked' for rec in recommendations)
                    and not any(rec.strategy_name == 'Observe / Wait' for rec in recommendations)
                ):
                    recommendations.append(
                        StrategyRecommendation(
                            strategy_name='Observe / Wait',
                            direction='Neutral',
                            confidence='High',
                            reasoning=[
                                'Macro volatility guardrail blocks all candidate short-volatility structures',
                                f"Macro volatility guardrail ({guardrail}, VIX term_structure={term_struct})",
                            ],
                            key_levels={},
                            execution_quality_context=(
                                execution_quality_context if isinstance(execution_quality_context, dict) else {}
                            ),
                            execution_gate_status='fallback',
                            execution_gate_reasons=[guardrail_reason],
                        )
                    )
        recommendations.sort(
            key=lambda x: (
                4 if x.execution_gate_status == 'fallback' else confidence_map.get(x.confidence, 0)
            ),
            reverse=True,
        )
        logger.info(f"* Strategy recommendation complete: {len(recommendations)} recommendations")
        return recommendations
