from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


@dataclass
class ExpiryAssessment:
    expiration: str
    dte: int
    calendar_dte: int
    trading_dte: int
    is_0dte: bool
    is_1dte: bool
    is_this_week: bool
    is_monthly: bool
    theta_risk: str
    gamma_risk: str
    liquidity_note: str
    suitability: str
    suitability_reason: str
    is_expired: bool = False

    def to_dict(self) -> Dict:
        return {
            'expiration': self.expiration,
            'dte': self.dte,
            'calendar_dte': self.calendar_dte,
            'trading_dte': self.trading_dte,
            'day_count_basis': 'calendar_days',
            'is_expired': self.is_expired,
            'is_0dte': self.is_0dte,
            'is_1dte': self.is_1dte,
            'is_this_week': self.is_this_week,
            'is_monthly': self.is_monthly,
            'theta_risk': self.theta_risk,
            'gamma_risk': self.gamma_risk,
            'liquidity_note': self.liquidity_note,
            'suitability': self.suitability,
            'suitability_reason': self.suitability_reason,
        }


@dataclass
class ZeroDTEResult:
    ticker: str
    current_price: float
    analysis_date: str
    expirations_assessed: List[ExpiryAssessment]
    recommended_expiry: str
    recommended_dte: int
    recommended_calendar_dte: int
    recommended_trading_dte: int
    recommendation_reason: str
    current_hour_et: int
    time_period: str
    time_note: str
    vwap_signal: Optional[str] = None
    orb_signal: Optional[str] = None
    combined_signal: str = 'neutral'
    pin_risk_active: bool = False
    pin_risk_warning: Optional[str] = None

    def to_dict(self) -> Dict:
        expiration_dicts = [e.to_dict() for e in self.expirations_assessed]
        return {
            'ticker': self.ticker,
            'current_price': round(self.current_price, 4),
            'analysis_date': self.analysis_date,
            'recommended_expiry': self.recommended_expiry,
            'recommended_dte': self.recommended_dte,
            'recommended_calendar_dte': self.recommended_calendar_dte,
            'recommended_trading_dte': self.recommended_trading_dte,
            'day_count_basis': 'calendar_days',
            'recommendation_reason': self.recommendation_reason,
            'current_hour_et': self.current_hour_et,
            'time_period': self.time_period,
            'time_note': self.time_note,
            'vwap_signal': self.vwap_signal,
            'orb_signal': self.orb_signal,
            'combined_signal': self.combined_signal,
            'pin_risk_active': self.pin_risk_active,
            'pin_risk_warning': self.pin_risk_warning,
            'time_analysis': {
                'current_hour_et': self.current_hour_et,
                'time_period': self.time_period,
                'note': self.time_note,
            },
            'signals': {
                'vwap': self.vwap_signal,
                'orb': self.orb_signal,
                'combined': self.combined_signal,
            },
            'expirations_assessed': expiration_dicts,
            'expirations': expiration_dicts,
        }


class ZeroDTEFilter:
    MORNING_END = 11
    MIDDAY_END = 14

    def analyze(
        self,
        ticker: str,
        current_price: float,
        available_expirations: List[str],
        vwap_signal: Optional[str] = None,
        orb_signal: Optional[str] = None,
        current_hour_et: Optional[int] = None,
        trading_days_calculator=None,
        target_strike: Optional[float] = None,
    ) -> ZeroDTEResult:
        logger.info(f'Analyzing 0DTE/1DTE expirations for {ticker}')

        import pytz
        et_now = datetime.now(pytz.timezone('America/New_York'))
        today = et_now.date()
        analysis_date = today.strftime('%Y-%m-%d')

        if current_hour_et is None:
            current_hour_et = et_now.hour

        time_period, time_note = self._classify_time_period(current_hour_et)
        assessments = [
            self._assess_expiration(exp_str, today, time_period, trading_days_calculator)
            for exp_str in sorted(available_expirations)
        ]

        recommended_expiry, recommended_dte, recommended_trading_dte, recommendation_reason = (
            self._select_best_expiry(assessments, time_period, vwap_signal, orb_signal)
        )
        combined = self._combine_signals(vwap_signal, orb_signal)

        # M-05: Pin Risk detection strictly during RTH afternoon (14:00-15:59 ET) when 0DTE is recommended/targeted
        is_rth_afternoon = 14 <= int(current_hour_et) < 16
        has_0dte = any(a.is_0dte and not a.is_expired for a in assessments)
        near_atm = (
            target_strike is None
            or (
                current_price > 0
                and abs(float(target_strike) - float(current_price)) / float(current_price) <= 0.01
            )
        )
        pin_risk_active = bool(has_0dte and recommended_dte == 0 and is_rth_afternoon and near_atm)
        pin_risk_warning = 'PIN_RISK_CLOSE_BEFORE_1545_ET' if pin_risk_active else None

        logger.info(
            'Recommended expiry %s (calendar=%s, trading=%s)',
            recommended_expiry,
            recommended_dte,
            recommended_trading_dte,
        )

        return ZeroDTEResult(
            ticker=ticker,
            current_price=current_price,
            analysis_date=analysis_date,
            expirations_assessed=assessments,
            recommended_expiry=recommended_expiry,
            recommended_dte=recommended_dte,
            recommended_calendar_dte=recommended_dte,
            recommended_trading_dte=recommended_trading_dte,
            recommendation_reason=recommendation_reason,
            current_hour_et=current_hour_et,
            time_period=time_period,
            time_note=time_note,
            vwap_signal=vwap_signal,
            orb_signal=orb_signal,
            combined_signal=combined,
            pin_risk_active=pin_risk_active,
            pin_risk_warning=pin_risk_warning,
        )

    def _classify_time_period(self, current_hour_et: int) -> Tuple[str, str]:
        if current_hour_et < 9:
            return (
                'pre_market',
                '盤前時段 (00:00-09:00 ET): 美股尚未開盤，禁止直接開倉 0DTE，優先評估 1DTE 或本週合約。',
            )
        if current_hour_et < self.MORNING_END:
            return (
                'morning',
                '開盤時段 (9:30-11:00): 若 ORB/VWAP 方向明確，可優先觀察 0DTE；若信號不明確，避免追價。',
            )
        if current_hour_et < self.MIDDAY_END:
            return (
                'midday',
                '中午時段 (11:00-14:00): 0DTE Theta 流失加快；若沒有強信號，優先考慮 1DTE。',
            )
        return (
            'afternoon',
            '尾盤時段 (14:00-16:00): 0DTE 具高度 Gamma 與 Pin Risk（建議 15:45 ET 前平倉）；優先選擇 1DTE。',
        )

    def _assess_expiration(
        self,
        exp_str: str,
        today: date,
        time_period: str,
        trading_days_calculator=None,
    ) -> ExpiryAssessment:
        try:
            exp_date = datetime.strptime(exp_str, '%Y-%m-%d').date()
        except ValueError:
            exp_date = today

        raw_calendar_dte = (exp_date - today).days
        if raw_calendar_dte < 0:
            return ExpiryAssessment(
                expiration=exp_str,
                dte=raw_calendar_dte,
                calendar_dte=raw_calendar_dte,
                trading_dte=0,
                is_0dte=False,
                is_1dte=False,
                is_this_week=False,
                is_monthly=self._is_third_friday(exp_date),
                theta_risk='expired',
                gamma_risk='expired',
                liquidity_note='合約已過期',
                suitability='avoid',
                suitability_reason='已過期合約，不可交易',
                is_expired=True,
            )

        calendar_dte = raw_calendar_dte
        trading_dte = calendar_dte
        if trading_days_calculator is not None:
            try:
                trading_dte = int(trading_days_calculator.calculate_trading_days(today, exp_date))
            except Exception:
                trading_dte = calendar_dte

        is_0dte = calendar_dte == 0
        is_1dte = calendar_dte == 1
        week_end = today + timedelta(days=max(0, 4 - today.weekday()))
        is_this_week = today <= exp_date <= week_end
        is_monthly = self._is_third_friday(exp_date)

        theta_risk = self._theta_risk(calendar_dte)
        gamma_risk = self._gamma_risk(calendar_dte)
        liquidity_note = self._liquidity_note(is_monthly, is_this_week)
        suitability, reason = self._suitability(time_period, calendar_dte, trading_dte, is_this_week)

        return ExpiryAssessment(
            expiration=exp_str,
            dte=calendar_dte,
            calendar_dte=calendar_dte,
            trading_dte=trading_dte,
            is_0dte=is_0dte,
            is_1dte=is_1dte,
            is_this_week=is_this_week,
            is_monthly=is_monthly,
            theta_risk=theta_risk,
            gamma_risk=gamma_risk,
            liquidity_note=liquidity_note,
            suitability=suitability,
            suitability_reason=reason,
            is_expired=False,
        )

    def _select_best_expiry(
        self,
        assessments: List[ExpiryAssessment],
        time_period: str,
        vwap_signal: Optional[str],
        orb_signal: Optional[str],
    ) -> Tuple[str, int, int, str]:
        active = [a for a in assessments if not a.is_expired]
        if not active:
            import pytz
            today_str = datetime.now(pytz.timezone('America/New_York')).date().strftime('%Y-%m-%d')
            return today_str, 0, 0, '沒有可評估的未過期到期日，回退到今天'

        has_strong_signal = (
            (vwap_signal == 'bullish' and orb_signal == 'long_call')
            or (vwap_signal == 'bearish' and orb_signal == 'long_put')
        )
        priority_map = {
            'pre_market': ['1dte', 'this_week'],
            'morning': ['0dte', '1dte', 'this_week'],
            'midday': ['1dte', 'this_week', '0dte'],
            'afternoon': ['0dte', '1dte', 'this_week'] if has_strong_signal else ['1dte', 'this_week'],
        }

        for pref in priority_map.get(time_period, ['1dte', 'this_week']):
            for assessment in active:
                if pref == '0dte' and assessment.is_0dte and assessment.suitability != 'avoid':
                    signal_text = '強信號' if has_strong_signal else '一般信號'
                    reason = f'0DTE ({time_period} + {signal_text}): {assessment.suitability_reason}'
                    return assessment.expiration, assessment.calendar_dte, assessment.trading_dte, reason
                if pref == '1dte' and assessment.is_1dte and assessment.suitability != 'avoid':
                    reason = f'1DTE [{time_period}]: {assessment.suitability_reason}'
                    return assessment.expiration, assessment.calendar_dte, assessment.trading_dte, reason
                if pref == 'this_week' and assessment.is_this_week and not assessment.is_0dte and not assessment.is_1dte and assessment.suitability != 'avoid':
                    reason = f'本週到期 ({assessment.calendar_dte} DTE): {assessment.suitability_reason}'
                    return assessment.expiration, assessment.calendar_dte, assessment.trading_dte, reason

        suitable = [a for a in active if a.suitability in ('ideal', 'suitable')]
        if suitable:
            best = min(suitable, key=lambda a: a.calendar_dte)
            return best.expiration, best.calendar_dte, best.trading_dte, f'降級推薦 ({best.calendar_dte} DTE): {best.suitability_reason}'

        nearest = min(active, key=lambda a: a.calendar_dte)
        return nearest.expiration, nearest.calendar_dte, nearest.trading_dte, f'沒有理想到期日，使用最近到期日 ({nearest.calendar_dte} DTE)'

    def _combine_signals(self, vwap_signal: Optional[str], orb_signal: Optional[str]) -> str:
        bullish = 0
        bearish = 0

        if vwap_signal == 'bullish':
            bullish += 1
        elif vwap_signal == 'bearish':
            bearish += 1

        if orb_signal == 'long_call':
            bullish += 1
        elif orb_signal == 'long_put':
            bearish += 1

        if bullish == 2:
            return 'strong_bullish'
        if bullish == 1 and bearish == 0:
            return 'bullish'
        if bearish == 2:
            return 'strong_bearish'
        if bearish == 1 and bullish == 0:
            return 'bearish'
        if bullish and bearish:
            return 'conflicting'
        return 'neutral'

    @staticmethod
    def _theta_risk(calendar_dte: int) -> str:
        if calendar_dte == 0:
            return 'extreme'
        if calendar_dte == 1:
            return 'high'
        if calendar_dte <= 4:
            return 'medium'
        return 'low'

    @staticmethod
    def _gamma_risk(calendar_dte: int) -> str:
        if calendar_dte == 0:
            return 'extreme'
        if calendar_dte <= 1:
            return 'high'
        if calendar_dte <= 4:
            return 'medium'
        return 'low'

    @staticmethod
    def _liquidity_note(is_monthly: bool, is_this_week: bool) -> str:
        if is_monthly:
            return '月度合約通常流動性較佳'
        if is_this_week:
            return '本週合約流動性通常可接受，但需留意價差'
        return '較遠到期日通常較穩定，但未必適合超短線'

    @staticmethod
    def _suitability(
        time_period: str,
        calendar_dte: int,
        trading_dte: int,
        is_this_week: bool,
    ) -> Tuple[str, str]:
        if time_period == 'pre_market':
            if calendar_dte == 0:
                return 'avoid', '盤前時段禁止直接開倉 0DTE'
            if calendar_dte == 1:
                return 'ideal', '盤前時段優先評估 1DTE 合約'
        elif time_period == 'morning':
            if calendar_dte == 0:
                return 'ideal', '開盤時段可利用 0DTE 的方向性與流動性，但必須嚴格控風險'
            if calendar_dte == 1:
                return 'suitable', '1DTE 提供較低 Theta 壓力，適合作為 0DTE 替代'
        elif time_period == 'midday':
            if calendar_dte == 1:
                return 'ideal', '中午時段 1DTE 比 0DTE 更能控制 Theta/Gamma 風險'
            if calendar_dte == 0:
                return 'caution', '中午時段 0DTE Theta 流失快，除非信號非常明確'
        else:
            if calendar_dte == 0:
                return 'caution', '尾盤可做 0DTE，但需接受 Gamma 與流動性風險快速放大'
            if calendar_dte == 1:
                return 'ideal', '尾盤若無強信號，1DTE 是更穩定的選擇'

        if is_this_week:
            return 'suitable', f'本週到期仍可作為候選，calendar={calendar_dte}, trading={trading_dte}'
        return 'avoid', f'距離到期較遠，不適合作為超短線 DTE 選擇，calendar={calendar_dte}, trading={trading_dte}'

    @staticmethod
    def _is_third_friday(exp_date: date) -> bool:
        return exp_date.weekday() == 4 and 15 <= exp_date.day <= 21
