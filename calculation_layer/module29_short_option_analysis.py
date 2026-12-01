"""
Module 28: Short 期權策略分析
專為「賣方收租」策略設計，分析 Short Call/Put 的勝率、回報率和風險

功能：
1. 獲勝機率 (Probability of Profit)
2. 權利金回報率 (ROC)
3. 盈虧平衡點分析
4. Theta 收益分析
5. IV Rank 評估
"""

import logging
from typing import Dict, Any, Optional, List
from datetime import datetime
import math

from utils.options_calendar import (
    CALENDAR_THETA_BASIS,
    theta_basis_metadata,
    theta_per_calendar_day,
)
from utils.option_contract_terms import resolve_contract_multiplier

logger = logging.getLogger(__name__)

class ShortOptionAnalyzer:
    """Short 期權策略分析器"""
    
    def __init__(self):
        self.analysis_date = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    def analyze_short_call(
        self,
        stock_price: float,
        strike_price: float,
        premium: float,
        days_to_expiration: int,
        delta: float,
        theta: float,
        iv: float,
        margin_requirement: float = 0.0, # 預估保證金
        contract_multiplier: Optional[int] = None,
        theta_day_count_basis: Optional[str] = None,
        theta_day_count_basis_verified: bool = False,
    ) -> Dict[str, Any]:
        """分析 Short Call (看跌/盤整)"""
        return self._analyze_short(
            stock_price, strike_price, premium, days_to_expiration,
            delta, theta, iv, 'call', margin_requirement, contract_multiplier,
            theta_day_count_basis, theta_day_count_basis_verified,
        )

    def analyze_short_put(
        self,
        stock_price: float,
        strike_price: float,
        premium: float,
        days_to_expiration: int,
        delta: float,
        theta: float,
        iv: float,
        margin_requirement: float = 0.0,
        contract_multiplier: Optional[int] = None,
        theta_day_count_basis: Optional[str] = None,
        theta_day_count_basis_verified: bool = False,
    ) -> Dict[str, Any]:
        """分析 Short Put (看漲/盤整)"""
        return self._analyze_short(
            stock_price, strike_price, premium, days_to_expiration,
            delta, theta, iv, 'put', margin_requirement, contract_multiplier,
            theta_day_count_basis, theta_day_count_basis_verified,
        )

    def assess_assignment_risk(
        self,
        stock_price: float,
        strike_price: float,
        premium: float,
        days_to_expiration: int,
        option_type: str,
        option_style: str = 'american',
        underlying_type: str = 'equity',
        ex_dividend_date: Optional[str] = None,
        valuation_date: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Public wrapper so downstream report layers can reuse assignment-risk logic."""
        return self._assess_assignment_risk(
            stock_price=stock_price,
            strike_price=strike_price,
            premium=premium,
            days_to_expiration=days_to_expiration,
            option_type=option_type,
            option_style=option_style,
            underlying_type=underlying_type,
            ex_dividend_date=ex_dividend_date,
            valuation_date=valuation_date,
        )

    def _analyze_short(
        self,
        stock_price: float,
        strike_price: float,
        premium: float,
        days_to_expiration: int,
        delta: float,
        theta: float,
        iv: float,
        option_type: str,
        margin_requirement: float,
        contract_multiplier: Optional[int],
        theta_day_count_basis: Optional[str],
        theta_day_count_basis_verified: bool,
    ) -> Dict[str, Any]:
        
        try:
            theta = theta_per_calendar_day({
                'theta': theta,
                'theta_day_count_basis': theta_day_count_basis,
                'theta_day_count_basis_verified': theta_day_count_basis_verified,
            })
            # 1. 基礎計算
            contract_size, multiplier_status = resolve_contract_multiplier(contract_multiplier)
            max_profit = premium * contract_size if contract_size is not None else None
            
            # 簡單保證金估算 (若未提供): 20% 股價 - OTM + Premium (Reg T Standard)
            if margin_requirement <= 0 and contract_size is not None:
                otm_amount = max(0, strike_price - stock_price) if option_type == 'call' else max(0, stock_price - strike_price)
                margin_requirement = ((0.2 * stock_price) - otm_amount + premium) * contract_size
                # 最低要求
                margin_requirement = max(margin_requirement, 0.1 * stock_price * contract_size)
            elif margin_requirement <= 0:
                margin_requirement = None

            # 回報率 (Return on Capital)
            roc = (
                (max_profit / margin_requirement) * 100
                if max_profit is not None and margin_requirement is not None and margin_requirement > 0
                else None
            )
            
            # 年化回報率
            annualized_roc = (
                roc * (365 / days_to_expiration)
                if roc is not None and days_to_expiration > 0
                else None
            )

            # 2. 盈虧平衡點
            if option_type == 'call':
                breakeven = strike_price + premium
                safety_cushion_pct = (breakeven - stock_price) / stock_price * 100
            else:
                breakeven = strike_price - premium
                safety_cushion_pct = (stock_price - breakeven) / stock_price * 100

            # Delta is exposure, not a calibrated probability that the
            # short-option position will make money. Retain it only as a
            # separately named diagnostic proxy.
            delta_pop_proxy = (
                (1 - abs(delta)) * 100
                if delta is not None and math.isfinite(float(delta))
                else None
            )
            pop = None

            # 4. Theta 收益（日曆日；未核實的值由呼叫端傳入 None）
            daily_theta_income = (
                abs(theta) * contract_size
                if contract_size is not None and theta is not None
                else None
            )

            # 4.1 American-style early exercise / assignment risk
            assignment_risk = self._assess_assignment_risk(
                stock_price=stock_price,
                strike_price=strike_price,
                premium=premium,
                days_to_expiration=days_to_expiration,
                option_type=option_type,
            )

            # 5. 評分
            score_result = self._calculate_score(pop, annualized_roc, iv, safety_cushion_pct)

            return {
                'strategy': f"Short {option_type.capitalize()}",
                'status': 'success',
                'input': { 'price': stock_price, 'strike': strike_price, 'iv': iv },
                'financials': {
                    'max_profit': round(max_profit, 2) if max_profit is not None else None,
                    'margin_est': round(margin_requirement, 2) if margin_requirement is not None else None,
                    'roc_pct': round(roc, 2) if roc is not None else None,
                    'annualized_roc_pct': round(annualized_roc, 2) if annualized_roc is not None else None,
                    'contract_multiplier': contract_size,
                    'contract_multiplier_status': multiplier_status,
                },
                'risk_profile': {
                    'breakeven': round(breakeven, 2),
                    'safety_cushion_pct': round(safety_cushion_pct, 2),
                    'pop_pct': None,
                    'pop_status': 'unavailable_not_calibrated',
                    'pop_calibrated': False,
                    'delta_pop_proxy_pct': round(delta_pop_proxy, 1) if delta_pop_proxy is not None else None,
                    'delta': delta,
                    'theta_income_day': round(daily_theta_income, 2) if daily_theta_income is not None else None,
                    **theta_basis_metadata({
                        'theta': theta,
                        'theta_day_count_basis': CALENDAR_THETA_BASIS if theta is not None else 'unverified',
                        'theta_day_count_basis_verified': theta is not None,
                    }),
                    'assignment_risk': assignment_risk,
                },
                'score': score_result,
                'analysis_time': self.analysis_date
            }

        except Exception as e:
            logger.error(f"Short Option Analysis Error: {e}")
            return {'status': 'error', 'error': str(e)}

    def _calculate_score(self, pop, annualized_roc, iv, safety_buffer) -> Dict:
        score = 50
        factors = []

        # 1. 勝率 (PoP) - 權重高
        if pop is not None and pop > 85:
            score += 20
            factors.append(('PoP', '+20', '極高勝率'))
        elif pop is not None and pop > 70:
            score += 15
            factors.append(('PoP', '+15', '高勝率'))
        elif pop is not None and pop < 60:
            score -= 10
            factors.append(('PoP', '-10', '勝率偏低'))

        # 2. 年化回報
        if annualized_roc is not None and annualized_roc > 50:
            score += 15
            factors.append(('ROC', '+15', '回報極高'))
        elif annualized_roc is not None and annualized_roc > 20:
            score += 10
            factors.append(('ROC', '+10', '回報不錯'))
        elif annualized_roc is not None and annualized_roc < 5:
            score -= 10
            factors.append(('ROC', '-10', '回報太低'))

        # 3. 安全邊際
        if safety_buffer > 10:
            score += 15
            factors.append(('Safety', '+15', '緩衝區大'))
        elif safety_buffer > 5:
            score += 5
            factors.append(('Safety', '+5', '緩衝區適中'))
        else:
            score -= 10
            factors.append(('Safety', '-10', '緩衝區太小'))

        # 4. IV (賣方喜歡高 IV)
        if iv > 50:
            score += 10
            factors.append(('IV', '+10', 'IV 高，權利金肥'))
        elif iv < 20:
            score -= 5
            factors.append(('IV', '-5', 'IV 低，肉少'))

        score = max(0, min(100, score))
        
        return {
            'total_score': score,
            'grade': 'A' if score >= 80 else ('B' if score >= 65 else 'C'),
            'factors': factors
        }

    def _assess_assignment_risk(
        self,
        stock_price: float,
        strike_price: float,
        premium: float,
        days_to_expiration: int,
        option_type: str,
        option_style: str = 'american',
        underlying_type: str = 'equity',
        ex_dividend_date: Optional[str] = None,
        valuation_date: Optional[str] = None,
    ) -> Dict[str, Any]:
        option_kind = str(option_type or 'call').strip().lower() or 'call'
        style = str(option_style or 'american').strip().lower()
        underlying = str(underlying_type or 'equity').strip().lower()
        early_exercise_relevant = style == 'american' and underlying != 'index'
        warnings: List[str] = []
        data_confidence = 'high'
        intrinsic_value = (
            max(0.0, stock_price - strike_price)
            if option_kind == 'call'
            else max(0.0, strike_price - stock_price)
        )
        time_value = max(0.0, premium - intrinsic_value)
        moneyness_pct = (
            ((stock_price - strike_price) / stock_price) * 100.0
            if option_kind == 'call'
            else ((strike_price - stock_price) / stock_price) * 100.0
        ) if stock_price > 0 else 0.0
        assignment_risk_score = 0.0
        assignment_penalty = 0.0
        ex_dividend_risk: Any = 'not_applicable'
        deep_itm_score = 0.0
        deep_itm_early_exercise_risk = 'not_applicable'
        carry_vs_exercise_note = self._build_carry_vs_exercise_note(
            option_type=option_kind,
            early_exercise_relevant=early_exercise_relevant,
            intrinsic_value=intrinsic_value,
            time_value=time_value,
            ex_dividend_risk=ex_dividend_risk,
            deep_itm_risk='Low',
        )

        if not early_exercise_relevant:
            return {
                'status': 'not_applicable',
                'level': 'Low',
                'assignment_risk_level': 'Low',
                'assignment_risk_score': round(assignment_risk_score, 2),
                'assignment_penalty': round(assignment_penalty, 2),
                'ex_dividend_risk': ex_dividend_risk,
                'deep_itm_early_exercise_risk': deep_itm_early_exercise_risk,
                'carry_vs_exercise_note': carry_vs_exercise_note,
                'intrinsic_value': round(intrinsic_value, 4),
                'time_value': round(time_value, 4),
                'moneyness_pct': round(moneyness_pct, 2),
                'days_to_expiration': days_to_expiration,
                'early_exercise_relevant': False,
                'option_style': style,
                'underlying_type': underlying,
                'ex_dividend_date': ex_dividend_date or '',
                'ex_dividend_days': None,
                'data_confidence': data_confidence,
                'warnings': warnings,
                'rationale': (
                    'Early exercise is generally not the primary concern for non-American '
                    'or index-style contracts before expiration.'
                ),
            }

        ex_dividend_days = None
        money_abs_pct = abs(moneyness_pct)
        ex_dividend_score: Optional[float] = 0.0 if option_kind == 'call' else None

        if intrinsic_value <= 0:
            level = 'Low'
            rationale = 'Option is out-of-the-money; early exercise risk is usually limited.'
            deep_itm_early_exercise_risk = 'Low'
            if option_kind == 'call':
                ex_dividend_risk = 'Low'
        else:
            risk_points = 0
            reasons: List[str] = ['Option is in-the-money.']

            if days_to_expiration <= 21:
                risk_points += 1
                assignment_risk_score += 10.0
                reasons.append('Expiration is close.')
            if days_to_expiration <= 7:
                risk_points += 1
                assignment_risk_score += 10.0
                reasons.append('Very short-dated contract.')

            if time_value <= 0.10:
                risk_points += 2
                assignment_risk_score += 25.0
                deep_itm_score += 20.0
                reasons.append('Very little remaining time value.')
            elif premium > 0 and time_value / premium <= 0.10:
                risk_points += 1
                assignment_risk_score += 15.0
                deep_itm_score += 10.0
                reasons.append('Time value is a small fraction of premium.')

            if money_abs_pct >= 10.0:
                risk_points += 2
                assignment_risk_score += 25.0
                deep_itm_score += 25.0
                reasons.append('Contract is deep in-the-money.')
            elif money_abs_pct >= 5.0:
                risk_points += 1
                assignment_risk_score += 15.0
                deep_itm_score += 15.0
                reasons.append('Contract is solidly in-the-money.')
            elif money_abs_pct >= 3.0:
                risk_points += 1
                assignment_risk_score += 8.0
                deep_itm_score += 8.0
                reasons.append('Contract is meaningfully in-the-money.')

            deep_itm_early_exercise_risk = self._score_to_level(
                deep_itm_score,
                medium_threshold=20.0,
                high_threshold=40.0,
            )

            if option_kind == 'call':
                valuation_dt = self._parse_optional_date(valuation_date) or datetime.now()
                ex_dividend_dt = self._parse_optional_date(ex_dividend_date)
                if ex_dividend_dt is not None:
                    ex_dividend_days = (ex_dividend_dt.date() - valuation_dt.date()).days
                    if 0 <= ex_dividend_days <= max(days_to_expiration, 0):
                        risk_points += 1
                        ex_dividend_score = 25.0 if ex_dividend_days <= 2 else 15.0
                        reasons.append('Ex-dividend date occurs before expiration.')
                        if time_value <= 0.25 or (premium > 0 and time_value / premium <= 0.15):
                            risk_points += 1
                            ex_dividend_score += 15.0
                            reasons.append('Low remaining time value into ex-dividend raises early exercise risk.')
                        assignment_risk_score += ex_dividend_score
                    else:
                        ex_dividend_score = 0.0
                else:
                    ex_dividend_score = None
                    ex_dividend_risk = 'unknown'
                    data_confidence = 'medium'
                    warnings.append(
                        'Ex-dividend date unavailable; American short call early exercise risk may be understated.'
                    )
                reasons.append('For American short calls, ex-dividend dates can further increase early exercise risk.')
                if ex_dividend_score is not None:
                    ex_dividend_risk = self._score_to_level(
                        ex_dividend_score,
                        medium_threshold=15.0,
                        high_threshold=30.0,
                    )
            else:
                ex_dividend_risk = 'not_applicable'

            assignment_risk_score = min(100.0, assignment_risk_score)
            if risk_points >= 4:
                level = 'High'
            elif risk_points >= 2:
                level = 'Medium'
            else:
                level = self._score_to_level(assignment_risk_score)
            assignment_penalty = min(20.0, assignment_risk_score * 0.20)
            carry_vs_exercise_note = self._build_carry_vs_exercise_note(
                option_type=option_kind,
                early_exercise_relevant=early_exercise_relevant,
                intrinsic_value=intrinsic_value,
                time_value=time_value,
                ex_dividend_risk=ex_dividend_risk,
                deep_itm_risk=deep_itm_early_exercise_risk,
            )
            rationale = ' '.join(reasons)

        return {
            'status': 'ok',
            'level': level,
            'assignment_risk_level': level,
            'assignment_risk_score': round(min(100.0, assignment_risk_score), 2),
            'assignment_penalty': round(assignment_penalty, 2),
            'ex_dividend_risk': ex_dividend_risk,
            'deep_itm_early_exercise_risk': deep_itm_early_exercise_risk,
            'carry_vs_exercise_note': carry_vs_exercise_note,
            'intrinsic_value': round(intrinsic_value, 4),
            'time_value': round(time_value, 4),
            'moneyness_pct': round(moneyness_pct, 2),
            'days_to_expiration': days_to_expiration,
            'early_exercise_relevant': True,
            'option_style': style,
            'underlying_type': underlying,
            'ex_dividend_date': ex_dividend_date or '',
            'ex_dividend_days': ex_dividend_days,
            'data_confidence': data_confidence,
            'warnings': warnings,
            'rationale': rationale,
        }

    @staticmethod
    def _score_to_level(
        score: Optional[float],
        medium_threshold: float = 35.0,
        high_threshold: float = 70.0,
    ) -> str:
        numeric_score = float(score or 0.0)
        if numeric_score >= high_threshold:
            return 'High'
        if numeric_score >= medium_threshold:
            return 'Medium'
        return 'Low'

    @staticmethod
    def _build_carry_vs_exercise_note(
        option_type: str,
        early_exercise_relevant: bool,
        intrinsic_value: float,
        time_value: float,
        ex_dividend_risk: Any,
        deep_itm_risk: str,
    ) -> str:
        if not early_exercise_relevant:
            return (
                'Carry-vs-exercise trade-offs are not the primary pre-expiry risk for '
                'non-American or index-style contracts.'
            )

        if intrinsic_value <= 0:
            return (
                'No intrinsic value is available to harvest, so exercising early would '
                'usually destroy remaining option value.'
            )

        if option_type == 'call':
            if str(ex_dividend_risk).lower() == 'high':
                return (
                    'Dividend capture plus thin remaining time value can make exercise '
                    'more attractive than carrying the call.'
                )
            if deep_itm_risk == 'High' and time_value <= 0.10:
                return (
                    'Deep ITM exposure with very little time value leaves limited carry '
                    'benefit, so early exercise economics become competitive.'
                )
            if time_value >= 0.50:
                return (
                    'Remaining time value still favors carrying the option over immediate '
                    'exercise.'
                )
            return (
                'Carry and exercise economics are close; monitor time value decay and '
                'the ex-dividend calendar.'
            )

        if deep_itm_risk == 'High' and time_value <= 0.10:
            return (
                'Deep ITM put exposure with very little time value can make late-cycle '
                'exercise economically competitive.'
            )
        if time_value >= 0.50:
            return (
                'Remaining time value still provides enough carry value to temper early '
                'exercise incentives.'
            )
        return (
            'Carry value is narrowing; reassess exercise economics as expiry gets closer.'
        )

    @staticmethod
    def _parse_optional_date(value: Optional[str]) -> Optional[datetime]:
        if not value:
            return None

        text = str(value).strip().replace('/', '-')
        if not text:
            return None

        candidates = [text]
        if 'T' in text:
            candidates.append(text.split('T', 1)[0])
        if ' ' in text:
            candidates.append(text.split(' ', 1)[0])
        if len(text) >= 10:
            candidates.append(text[:10])

        seen = set()
        for candidate in candidates:
            candidate = candidate.strip()
            if not candidate or candidate in seen:
                continue
            seen.add(candidate)
            try:
                return datetime.strptime(candidate, '%Y-%m-%d')
            except ValueError:
                continue
        return None
