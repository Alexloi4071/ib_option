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
from zoneinfo import ZoneInfo

_ET_TZ = ZoneInfo("America/New_York")

from calculation_layer.volatility_units import percent_vol, relative_iv_fit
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
        *,
        iv_rank: Optional[float] = None,
        realized_volatility_pct: Optional[float] = None,
        option_style: str = 'american',
        underlying_type: str = 'equity',
        ex_dividend_date: Optional[str] = None,
        valuation_date: Optional[str] = None,
        dividend_amount: Optional[float] = None,
        corresponding_put_price: Optional[float] = None,
        risk_free_rate: float = 0.045,
    ) -> Dict[str, Any]:
        """分析 Short Call (看跌/盤整)"""
        return self._analyze_short(
            stock_price, strike_price, premium, days_to_expiration,
            delta, theta, iv, 'call', margin_requirement, contract_multiplier,
            iv_rank, realized_volatility_pct,
            option_style=option_style,
            underlying_type=underlying_type,
            ex_dividend_date=ex_dividend_date,
            valuation_date=valuation_date,
            dividend_amount=dividend_amount,
            corresponding_put_price=corresponding_put_price,
            risk_free_rate=risk_free_rate,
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
        *,
        iv_rank: Optional[float] = None,
        realized_volatility_pct: Optional[float] = None,
        option_style: str = 'american',
        underlying_type: str = 'equity',
        ex_dividend_date: Optional[str] = None,
        valuation_date: Optional[str] = None,
        dividend_amount: Optional[float] = None,
        corresponding_put_price: Optional[float] = None,
        risk_free_rate: float = 0.045,
    ) -> Dict[str, Any]:
        """分析 Short Put (看漲/盤整)"""
        return self._analyze_short(
            stock_price, strike_price, premium, days_to_expiration,
            delta, theta, iv, 'put', margin_requirement, contract_multiplier,
            iv_rank, realized_volatility_pct,
            option_style=option_style,
            underlying_type=underlying_type,
            ex_dividend_date=ex_dividend_date,
            valuation_date=valuation_date,
            dividend_amount=dividend_amount,
            corresponding_put_price=corresponding_put_price,
            risk_free_rate=risk_free_rate,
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
        dividend_amount: Optional[float] = None,
        corresponding_put_price: Optional[float] = None,
        risk_free_rate: float = 0.045,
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
            dividend_amount=dividend_amount,
            corresponding_put_price=corresponding_put_price,
            risk_free_rate=risk_free_rate,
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
        iv_rank: Optional[float],
        realized_volatility_pct: Optional[float],
        *,
        option_style: str = 'american',
        underlying_type: str = 'equity',
        ex_dividend_date: Optional[str] = None,
        valuation_date: Optional[str] = None,
        dividend_amount: Optional[float] = None,
        corresponding_put_price: Optional[float] = None,
        risk_free_rate: float = 0.045,
    ) -> Dict[str, Any]:
        
        try:
            # 1. 基礎計算
            contract_size, multiplier_status = resolve_contract_multiplier(contract_multiplier)
            max_profit = premium * contract_size if contract_size is not None else None
            
            # 簡單保證金估算 (若未提供): 20% 股價 - OTM + Premium (Reg T Standard)
            if margin_requirement <= 0 and contract_size is not None:
                otm_amount = max(0, strike_price - stock_price) if option_type == 'call' else max(0, stock_price - strike_price)
                margin_requirement = ((0.2 * stock_price) - otm_amount + premium) * contract_size
                # FINRA Rule 4210 / Reg T minimum floor:
                # Short Call: 10% * underlying + premium; Short Put: 10% * strike + premium
                floor_base = stock_price if option_type == 'call' else strike_price
                min_margin = (0.1 * floor_base + premium) * contract_size
                margin_requirement = max(margin_requirement, min_margin)
                if option_type == 'put':
                    # Cash-secured put maximum collateral cap: strike * multiplier
                    margin_requirement = min(margin_requirement, strike_price * contract_size)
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

            # 4. Theta 收益 (每日): short position earns -theta (can be negative for deep ITM puts).
            daily_theta_income = (
                -theta * contract_size
                if contract_size is not None and theta is not None
                else None
            )

            # 4.1 American-style early exercise / assignment risk (H-13: forward style/ex-div/put price)
            assignment_risk = self._assess_assignment_risk(
                stock_price=stock_price,
                strike_price=strike_price,
                premium=premium,
                days_to_expiration=days_to_expiration,
                option_type=option_type,
                option_style=option_style,
                underlying_type=underlying_type,
                ex_dividend_date=ex_dividend_date,
                valuation_date=valuation_date,
                dividend_amount=dividend_amount,
                corresponding_put_price=corresponding_put_price,
                risk_free_rate=risk_free_rate,
            )

            # 5. 評分
            relative_iv = relative_iv_fit(percent_vol(iv), realized_volatility_pct, iv_rank, is_long=False)
            score_result = self._calculate_score(
                annualized_roc, relative_iv, safety_cushion_pct, assignment_risk['assignment_penalty'],
            )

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
                    'assignment_risk': assignment_risk,
                },
                'relative_iv': relative_iv,
                'score': score_result,
                'analysis_time': self.analysis_date
            }

        except Exception as e:
            logger.error(f"Short Option Analysis Error: {e}")
            return {'status': 'error', 'error': str(e)}

    def _calculate_score(
        self, annualized_roc: Optional[float], relative_iv: Dict[str, Any],
        safety_buffer: float, assignment_penalty: float,
    ) -> Dict[str, Any]:
        points = 0
        factors = []

        # 年化回報
        if annualized_roc is not None and annualized_roc > 50:
            points += 15
            factors.append(('ROC', '+15', '回報極高'))
        elif annualized_roc is not None and annualized_roc > 20:
            points += 10
            factors.append(('ROC', '+10', '回報不錯'))
        elif annualized_roc is not None and annualized_roc < 5:
            points -= 10
            factors.append(('ROC', '-10', '回報太低'))

        # 安全邊際
        if safety_buffer > 10:
            points += 15
            factors.append(('Safety', '+15', '緩衝區大'))
        elif safety_buffer > 5:
            points += 5
            factors.append(('Safety', '+5', '緩衝區適中'))
        else:
            points -= 10
            factors.append(('Safety', '-10', '緩衝區太小'))

        iv_fit = relative_iv['score']
        if iv_fit is None:
            factors.append(('相對波動率', '+0', '缺合約 IV 或比較基準'))
        else:
            iv_points = round(-5 + 15 * iv_fit / 100)
            points += iv_points
            basis = '歷史 IV Rank' if relative_iv['source'] == 'historical_iv_rank' else '合約 IV 對歷史波動率'
            factors.append(('相對波動率', f'{iv_points:+d}', basis))

        # The three remaining factors range from -25 to +40. Scale the
        # positive and negative halves around the neutral midpoint of 50.
        base_score = 50.0 + 50.0 * points / (40 if points >= 0 else 25)
        score = round(max(0, min(100, base_score - assignment_penalty)), 2)
        if assignment_penalty > 0:
            factors.append(('提前行權風險', f'-{assignment_penalty:g}', '已從換算後分數扣除'))

        incomplete_inputs = [
            name for name, value in (
                ('annualized_roc', annualized_roc),
                ('relative_iv', iv_fit),
            ) if value is None
        ]
        
        return {
            'status': 'partial' if incomplete_inputs else 'complete',
            'scope': 'short_option_diagnostic',
            'incomplete_inputs': incomplete_inputs,
            'total_score': score,
            'score_before_assignment_penalty': round(base_score, 2),
            'assignment_penalty': assignment_penalty,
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
        dividend_amount: Optional[float] = None,
        corresponding_put_price: Optional[float] = None,
        risk_free_rate: float = 0.045,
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
        critical_exdiv_assignment_risk = False
        exdiv_arbitrage_threshold: Optional[float] = None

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
                valuation_dt = self._parse_optional_date(valuation_date) or datetime.now(_ET_TZ).replace(tzinfo=None)
                ex_dividend_dt = self._parse_optional_date(ex_dividend_date)
                if ex_dividend_dt is not None:
                    ex_dividend_days = (ex_dividend_dt.date() - valuation_dt.date()).days
                    # M-04: On ex-dividend day (ex_dividend_days == 0), stock already trades ex-div;
                    # early exercise to capture dividend is only relevant strictly BEFORE ex-div (1 <= days <= dte).
                    if 1 <= ex_dividend_days <= max(days_to_expiration, 0):
                        risk_points += 1
                        ex_dividend_score = 25.0 if ex_dividend_days <= 2 else 15.0
                        reasons.append('Ex-dividend date occurs before expiration.')
                        if time_value <= 0.25 or (premium > 0 and time_value / premium <= 0.15):
                            risk_points += 1
                            ex_dividend_score += 15.0
                            reasons.append('Low remaining time value into ex-dividend raises early exercise risk.')
                        # Exact Merton/Hull American Call early-exercise test:
                        # D > P_mkt(K, T) + K * (1 - exp(-r * (T - t_ex)))
                        div_amt = float(dividend_amount) if (
                            dividend_amount is not None
                            and not isinstance(dividend_amount, bool)
                            and math.isfinite(float(dividend_amount))
                            and float(dividend_amount) > 0
                        ) else None
                        put_mkt = float(corresponding_put_price) if (
                            corresponding_put_price is not None
                            and not isinstance(corresponding_put_price, bool)
                            and math.isfinite(float(corresponding_put_price))
                            and float(corresponding_put_price) >= 0
                        ) else None
                        if div_amt is not None:
                            rem_years = max(0.0, float(days_to_expiration - ex_dividend_days) / 365.0)
                            r_val = float(risk_free_rate or 0.0)
                            carry_interest = strike_price * (1.0 - math.exp(-r_val * rem_years))
                            if put_mkt is not None:
                                exdiv_arbitrage_threshold = put_mkt + carry_interest
                            else:
                                exdiv_arbitrage_threshold = time_value
                            if div_amt > exdiv_arbitrage_threshold:
                                critical_exdiv_assignment_risk = True
                                risk_points += 3
                                ex_dividend_score = max(ex_dividend_score, 45.0)
                                assignment_risk_score = max(assignment_risk_score, 90.0)
                                warnings.append('CRITICAL_EXDIV_ASSIGNMENT_RISK')
                                reasons.append(
                                    f'CRITICAL_EXDIV_ASSIGNMENT_RISK: dividend (${div_amt:.4f}) exceeds '
                                    f'early-exercise threshold (${exdiv_arbitrage_threshold:.4f}).'
                                )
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
                if critical_exdiv_assignment_risk:
                    ex_dividend_risk = 'Critical'
                elif ex_dividend_score is not None:
                    ex_dividend_risk = self._score_to_level(
                        ex_dividend_score,
                        medium_threshold=15.0,
                        high_threshold=30.0,
                    )
            else:
                ex_dividend_risk = 'not_applicable'

            assignment_risk_score = min(100.0, assignment_risk_score)
            if critical_exdiv_assignment_risk or risk_points >= 4:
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
            'critical_exdiv_assignment_risk': critical_exdiv_assignment_risk,
            'exdiv_arbitrage_threshold': (
                round(exdiv_arbitrage_threshold, 4) if exdiv_arbitrage_threshold is not None else None
            ),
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
            if str(ex_dividend_risk).lower() == 'critical':
                return (
                    'CRITICAL_EXDIV_ASSIGNMENT_RISK: dividend exceeds remaining put/carry protection; '
                    'close or roll the short call before ex-dividend date to avoid immediate assignment.'
                )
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
