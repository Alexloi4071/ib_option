#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Module 32: 高級組合策略分析 (Complex Strategies)

功能:
1. 支援多腿策略 (Multi-Leg Strategies) 的數據結構
2. 計算組合策略的 Greeks 與 P&L
3. 實現 Vertical Spreads, Iron Condor 等高級策略邏輯

作者: Antigravity
日期: 2026-01-24
版本: 1.0.0
"""

import logging
import math
from dataclasses import dataclass, field
from typing import List, Dict, Optional, Tuple
import pandas as pd

from calculation_layer.volatility_units import decimal_vol
from utils.option_contract_terms import resolve_contract_multiplier

try:
    from calculation_layer.module16_greeks import GreeksCalculator
except ImportError:
    GreeksCalculator = None

logger = logging.getLogger(__name__)

@dataclass
class OptionLeg:
    """單個期權腿"""
    strike: float
    option_type: str  # 'call' or 'put'
    action: str       # 'buy' or 'sell'
    quantity: int = 1

    # 市場數據
    premium: float = 0.0  # 單價
    delta: float = 0.0
    gamma: float = 0.0
    theta: float = 0.0
    vega: float = 0.0
    iv: float = 0.0
    multiplier: Optional[int] = None

    def __post_init__(self):
        # 統一 action 格式
        self.action = self.action.lower()
        if self.action not in ['buy', 'sell']:
            raise ValueError(f"無效的 action: {self.action}")

@dataclass
class StrategyResult:
    """策略分析結果"""
    name: str
    legs: List[OptionLeg]
    net_premium: float      # 淨權利金 (+收入, -支出)
    max_profit: float
    max_loss: float
    breakevens: List[float]
    priority_score: float = 0.0  # 推薦分數
    risk_reward_ratio: float = 0.0
    win_probability: Optional[float] = None
    win_probability_method: str = 'unavailable'
    win_probability_calibrated: bool = False
    contract_multiplier: Optional[int] = None

    # 組合 Greeks
    net_delta: float = 0.0
    net_gamma: float = 0.0
    net_theta: float = 0.0
    net_vega: float = 0.0

    # Assignment / early exercise risk (Priority A1)
    assignment_risk_level: str = ''
    assignment_risk_summary: Dict[str, object] = field(default_factory=dict)

    def to_dict(self) -> Dict:
        return {
            'name': self.name,
            'description': self._get_description(),
            'net_premium': float(round(self.net_premium, 2)),
            'max_profit': float(round(self.max_profit, 2)) if self.max_profit != float('inf') else 'Unlimited',
            'max_loss': float(round(self.max_loss, 2)) if self.max_loss != float('inf') else 'Unlimited',
            'breakevens': [float(round(b, 2)) for b in self.breakevens],
            'risk_reward': float(round(self.risk_reward_ratio, 2)),
            'win_prob': (
                float(round(self.win_probability * 100, 1))
                if self.win_probability is not None else None
            ),
            'win_probability_method': self.win_probability_method,
            'win_probability_calibrated': self.win_probability_calibrated,
            'contract_multiplier': self.contract_multiplier,
            'greeks': {
                'delta': float(round(self.net_delta, 4)),
                'gamma': float(round(self.net_gamma, 4)),
                'theta': float(round(self.net_theta, 4)),
                'vega': float(round(self.net_vega, 4))
            },
            'score': float(round(self.priority_score, 1)),
            'assignment_risk_level': self.assignment_risk_level,
            'assignment_risk_summary': self.assignment_risk_summary,
        }

    def _get_description(self) -> str:
        legs_desc = []
        for leg in self.legs:
            action_symbol = "+" if leg.action == 'buy' else "-"
            type_symbol = "C" if leg.option_type == 'call' else "P"
            legs_desc.append(f"{action_symbol}{leg.quantity}{type_symbol}{leg.strike:.0f}")
        return f"{self.name} ({', '.join(legs_desc)})"

class ComplexStrategyAnalyzer:
    """
    高級組合策略分析器
    """

    def __init__(self):
        self.greeks_calculator = GreeksCalculator() if GreeksCalculator else None
        self._short_option_analyzer = None
        logger.info("* 高級組合策略分析器 (Complex Strategy) 已初始化")

    @staticmethod
    def _safe_numeric(value) -> Optional[float]:
        try:
            if value is None or pd.isna(value):
                return None
            numeric_value = float(value)
            if math.isnan(numeric_value) or math.isinf(numeric_value):
                return None
            return numeric_value
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _has_positive_horizon(days_to_expiration, time_to_expiration_years) -> bool:
        if time_to_expiration_years is None:
            return days_to_expiration > 0
        try:
            horizon = float(time_to_expiration_years)
        except (TypeError, ValueError):
            return False
        return math.isfinite(horizon) and horizon > 0

    def _get_short_option_analyzer(self):
        if self._short_option_analyzer is None:
            from calculation_layer.module29_short_option_analysis import ShortOptionAnalyzer
            self._short_option_analyzer = ShortOptionAnalyzer()
        return self._short_option_analyzer

    @staticmethod
    def _assignment_level_rank(level: Optional[str]) -> int:
        ranks = {
            'high': 3,
            'medium': 2,
            'low': 1,
            'unknown': 0,
            'not_applicable': 0,
        }
        return ranks.get(str(level or '').strip().lower(), 0)

    def _attach_strategy_assignment_risk(
        self,
        strategy: StrategyResult,
        current_price: float,
        days_to_expiration: int,
        option_style: str = 'american',
        underlying_type: str = 'equity',
        ex_dividend_date: Optional[str] = None,
        valuation_date: Optional[str] = None,
        dividend_amount: Optional[float] = None,
        corresponding_put_prices: Optional[Dict[float, float]] = None,
        risk_free_rate: float = 0.045,
    ) -> None:
        short_legs = []
        analyzer = self._get_short_option_analyzer()

        for leg_index, leg in enumerate(strategy.legs, start=1):
            if leg.action != 'sell':
                continue

            corr_put = None
            if isinstance(corresponding_put_prices, dict) and leg.option_type == 'call':
                corr_put = corresponding_put_prices.get(float(leg.strike))
            risk = analyzer.assess_assignment_risk(
                stock_price=current_price,
                strike_price=leg.strike,
                premium=abs(float(leg.premium or 0.0)),
                days_to_expiration=days_to_expiration,
                option_type=leg.option_type,
                option_style=option_style,
                underlying_type=underlying_type,
                ex_dividend_date=ex_dividend_date,
                valuation_date=valuation_date,
                dividend_amount=dividend_amount,
                corresponding_put_price=corr_put,
                risk_free_rate=risk_free_rate,
            )
            short_legs.append({
                'leg_index': leg_index,
                'action': leg.action,
                'option_type': leg.option_type,
                'strike': float(round(leg.strike, 2)),
                'premium': float(round(abs(float(leg.premium or 0.0)), 2)),
                **risk,
            })

        if not short_legs:
            strategy.assignment_risk_level = 'not_applicable'
            strategy.assignment_risk_summary = {
                'status': 'not_applicable',
                'short_legs': [],
            }
            return

        highest_risk = max(
            short_legs,
            key=lambda item: (
                self._assignment_level_rank(item.get('assignment_risk_level') or item.get('level')),
                float(item.get('assignment_risk_score') or 0.0),
            ),
        )
        carry_notes = []
        for item in short_legs:
            note = str(item.get('carry_vs_exercise_note') or '').strip()
            if note and note not in carry_notes:
                carry_notes.append(note)

        strategy.assignment_risk_level = str(
            highest_risk.get('assignment_risk_level') or highest_risk.get('level') or ''
        )
        strategy.assignment_risk_summary = {
            'status': 'ok',
            'short_legs': short_legs,
            'highest_risk_level': strategy.assignment_risk_level,
            'highest_risk_score': float(round(float(highest_risk.get('assignment_risk_score') or 0.0), 2)),
            'carry_vs_exercise_notes': carry_notes,
        }

    def _resolve_leg_iv(self, leg: pd.Series, fallback_iv: Optional[float] = None) -> Optional[float]:
        for field in ('impliedVolatility', 'implied_volatility', 'iv'):
            iv_value = self._safe_numeric(leg.get(field))
            if iv_value is None or iv_value <= 0:
                continue
            return decimal_vol(iv_value)

        if fallback_iv is not None and fallback_iv > 0:
            return fallback_iv

        return None

    def _resolve_chain_fallback_iv(self, *dfs: pd.DataFrame) -> Optional[float]:
        iv_values: List[float] = []

        for df in dfs:
            if df is None or df.empty:
                continue

            for field in ('impliedVolatility', 'implied_volatility', 'iv'):
                if field not in df.columns:
                    continue

                for raw_value in df[field].tolist():
                    iv_value = self._safe_numeric(raw_value)
                    if iv_value is None or iv_value <= 0:
                        continue
                    norm_iv = decimal_vol(iv_value)
                    if norm_iv is not None:
                        iv_values.append(norm_iv)

        if not iv_values:
            return None

        iv_values.sort()
        return iv_values[len(iv_values) // 2]

    @staticmethod
    def _prepare_numeric_chain(df: pd.DataFrame) -> pd.DataFrame:
        """Normalize mixed provider chain fields before vectorized filtering."""
        if df is None or df.empty:
            return pd.DataFrame()

        df_work = df.copy()
        numeric_columns = [
            'strike', 'delta', 'gamma', 'theta', 'vega',
            'bid', 'ask', 'lastPrice', 'last_price', 'last',
            'markPrice', 'mark_price', 'mark', 'mid', 'close', 'price',
            'impliedVolatility', 'implied_volatility', 'iv',
        ]
        for column in numeric_columns:
            if column in df_work.columns:
                df_work[column] = pd.to_numeric(df_work[column], errors='coerce')

        if 'strike' in df_work.columns:
            df_work = df_work.dropna(subset=['strike'])

        return df_work

    def _resolve_leg_greeks(
        self,
        leg: pd.Series,
        option_type: str,
        current_price: float,
        days_to_expiration: int,
        risk_free_rate: float,
        dividend_yield: float = 0.0,
        fallback_iv: Optional[float] = None,
        time_to_expiration_years: Optional[float] = None,
    ) -> Dict[str, float]:
        greek_values = {
            'delta': self._safe_numeric(leg.get('delta')),
            'gamma': self._safe_numeric(leg.get('gamma')),
            'theta': self._safe_numeric(leg.get('theta')),
            'vega': self._safe_numeric(leg.get('vega')),
        }

        missing_fields = [name for name, value in greek_values.items() if value is None]
        if not missing_fields:
            return {name: float(value) for name, value in greek_values.items()}

        strike_price = self._safe_numeric(leg.get('strike'))
        implied_volatility = self._resolve_leg_iv(leg, fallback_iv=fallback_iv)
        time_to_expiration = (
            float(time_to_expiration_years)
            if time_to_expiration_years is not None
            else max(float(days_to_expiration), 0.0) / 365.0
        )

        if (
            missing_fields and self.greeks_calculator and
            strike_price is not None and strike_price > 0 and
            current_price > 0 and
            implied_volatility is not None and implied_volatility > 0 and
            time_to_expiration > 0
        ):
            try:
                estimated = self.greeks_calculator.calculate_all_greeks(
                    stock_price=current_price,
                    strike_price=strike_price,
                    risk_free_rate=risk_free_rate,
                    time_to_expiration=time_to_expiration,
                    volatility=implied_volatility,
                    option_type=option_type,
                    dividend_yield=dividend_yield,
                    is_american=True,
                )
                for greek_name in missing_fields:
                    greek_values[greek_name] = float(getattr(estimated, greek_name))
            except Exception as exc:
                logger.debug("Greeks fallback failed for %s %.2f: %s", option_type, strike_price, exc)

        return {
            name: float(value) if value is not None else 0.0
            for name, value in greek_values.items()
        }

    def _build_option_leg(
        self,
        leg: pd.Series,
        option_type: str,
        action: str,
        current_price: float,
        days_to_expiration: int,
        risk_free_rate: float,
        dividend_yield: float = 0.0,
        fallback_iv: Optional[float] = None,
        time_to_expiration_years: Optional[float] = None,
        multiplier: Optional[int] = None,
    ) -> OptionLeg:
        greeks = self._resolve_leg_greeks(
            leg=leg,
            option_type=option_type,
            current_price=current_price,
            days_to_expiration=days_to_expiration,
            risk_free_rate=risk_free_rate,
            dividend_yield=dividend_yield,
            fallback_iv=fallback_iv,
            time_to_expiration_years=time_to_expiration_years,
        )
        resolved_iv = self._resolve_leg_iv(leg, fallback_iv=fallback_iv)

        return OptionLeg(
            strike=float(leg['strike']),
            option_type=option_type,
            action=action,
            quantity=1,
            premium=self._resolve_option_price(leg, action=action) or 0.0,
            delta=greeks['delta'],
            gamma=greeks['gamma'],
            theta=greeks['theta'],
            vega=greeks['vega'],
            iv=(resolved_iv * 100.0) if resolved_iv is not None else 0.0,
            multiplier=multiplier,
        )

    @staticmethod
    def _resolve_option_price(leg: pd.Series, action: str) -> Optional[float]:
        """Return the executable side for the requested action, in per-share dollars."""
        execution_eligible = leg.get('quote_usable_for_execution')
        if execution_eligible is not None and not bool(execution_eligible):
            return None
        freshness = str(leg.get('freshness') or leg.get('quote_freshness') or '').lower()
        if freshness in {'stale', 'unknown', 'invalid', 'delayed', 'frozen'}:
            return None
        market_data_type = str(leg.get('market_data_type') or '').lower()
        if market_data_type in {'2', '3', '4', 'delayed', 'frozen', 'delayed_frozen'}:
            return None

        field = 'ask' if str(action).lower() == 'buy' else 'bid'
        value = leg.get(field)
        try:
            price = float(value)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(price) or price <= 0:
            return None

        bid = ComplexStrategyAnalyzer._safe_numeric(leg.get('bid'))
        ask = ComplexStrategyAnalyzer._safe_numeric(leg.get('ask'))
        if bid is None or ask is None or bid <= 0 or ask < bid or ask <= 0:
            return None
        return price

    @staticmethod
    def _resolve_multiplier(*legs: pd.Series) -> Optional[int]:
        """Require explicit, consistent contract multipliers across all legs."""
        resolved = [
            resolve_contract_multiplier(leg.to_dict() if hasattr(leg, 'to_dict') else leg)
            for leg in legs
        ]
        if any(status != 'valid' for _, status in resolved):
            return None
        multipliers = {multiplier for multiplier, _ in resolved}
        return next(iter(multipliers)) if len(multipliers) == 1 else None

    @staticmethod
    def _build_put_price_map(puts_df: Optional[pd.DataFrame]) -> Dict[float, float]:
        """Build strike -> bid/mid put price map for M29 exact D > P ex-div check (R2-H04)."""
        put_map: Dict[float, float] = {}
        if puts_df is None or (isinstance(puts_df, pd.DataFrame) and puts_df.empty):
            return put_map
        rows = puts_df.to_dict('records') if isinstance(puts_df, pd.DataFrame) else list(puts_df)
        for row in rows:
            if not isinstance(row, dict):
                continue
            try:
                k = float(row.get('strike'))
            except (TypeError, ValueError):
                continue
            if not math.isfinite(k) or k <= 0:
                continue
            px = None
            try:
                b = float(row.get('bid')) if row.get('bid') is not None else None
                a = float(row.get('ask')) if row.get('ask') is not None else None
                if b is not None and math.isfinite(b) and b > 0:
                    px = (b + a) / 2.0 if (a is not None and math.isfinite(a) and a >= b) else b
                else:
                    m = float(row.get('markPrice', row.get('mark_price'))) if row.get('markPrice', row.get('mark_price')) is not None else None
                    if m is not None and math.isfinite(m) and m > 0:
                        px = m
            except (TypeError, ValueError):
                px = None
            if px is not None:
                put_map[k] = px
        return put_map

    def analyze_vertical_spreads(self,
                               calls_df: pd.DataFrame,
                               puts_df: pd.DataFrame,
                               current_price: float,
                               days_to_expiration: int = 30,
                               risk_free_rate: float = 0.05,
                               dividend_yield: float = 0.0,
                               option_style: str = 'american',
                               underlying_type: str = 'equity',
                               ex_dividend_date: Optional[str] = None,
                               valuation_date: Optional[str] = None,
                               time_to_expiration_years: Optional[float] = None,
                               dividend_amount: Optional[float] = None,
                               corresponding_put_prices: Optional[Dict[float, float]] = None) -> Dict[str, List[StrategyResult]]:
        """
        分析垂直價差策略 (Credit Spreads)

        策略:
        1. Bull Put Spread (賣出 OTM Put Credit Spread) - 看漲/中性
        2. Bear Call Spread (賣出 OTM Call Credit Spread) - 看跌/中性
        """
        results = {'bull_put': [], 'bear_call': []}
        if not self._has_positive_horizon(days_to_expiration, time_to_expiration_years):
            return results

        put_prices_map = corresponding_put_prices if corresponding_put_prices is not None else self._build_put_price_map(puts_df)
        # 簡單篩選邏輯 (示例)
        # 尋找 Delta ~0.20 (Short) 和 Delta ~0.10 (Long) 的組合
        try:
            # 1. Bull Put Spread Logic
            # Short Put (Strike A, 高 Delta) + Long Put (Strike B, 低 Delta), A > B
            results['bull_put'] = self._find_spreads(
                puts_df, 'put', 'bull_put', current_price,
                short_delta_target=0.20, width_pct=0.05,
                days_to_expiration=days_to_expiration,
                risk_free_rate=risk_free_rate,
                dividend_yield=dividend_yield,
                option_style=option_style,
                underlying_type=underlying_type,
                ex_dividend_date=ex_dividend_date,
                valuation_date=valuation_date,
                time_to_expiration_years=time_to_expiration_years,
                dividend_amount=dividend_amount,
                corresponding_put_prices=put_prices_map,
            )

            # 2. Bear Call Spread Logic
            # Short Call (Strike A, 高 Delta) + Long Call (Strike B, 低 Delta), A < B
            results['bear_call'] = self._find_spreads(
                calls_df, 'call', 'bear_call', current_price,
                short_delta_target=0.20, width_pct=0.05,
                days_to_expiration=days_to_expiration,
                risk_free_rate=risk_free_rate,
                dividend_yield=dividend_yield,
                option_style=option_style,
                underlying_type=underlying_type,
                ex_dividend_date=ex_dividend_date,
                valuation_date=valuation_date,
                time_to_expiration_years=time_to_expiration_years,
                dividend_amount=dividend_amount,
                corresponding_put_prices=put_prices_map,
            )

            return results

        except Exception as e:
            logger.error(f"垂直價差分析失敗: {e}")
            return results

    def _find_spreads(self, df: pd.DataFrame, option_type: str, strategy_name: str,
                     current_price: float, short_delta_target: float, width_pct: float,
                     days_to_expiration: int = 30,
                     risk_free_rate: float = 0.05,
                     dividend_yield: float = 0.0,
                     option_style: str = 'american',
                     underlying_type: str = 'equity',
                     ex_dividend_date: Optional[str] = None,
                     valuation_date: Optional[str] = None,
                     time_to_expiration_years: Optional[float] = None,
                     dividend_amount: Optional[float] = None,
                     corresponding_put_prices: Optional[Dict[float, float]] = None) -> List[StrategyResult]:
        """通用價差搜尋邏輯"""
        strategies = []
        if not self._has_positive_horizon(days_to_expiration, time_to_expiration_years):
            return strategies

        if df.empty:
            return strategies

        # 確保有 delta
        if 'delta' not in df.columns:
            return strategies

        # Create working copy to avoid mutating shared DataFrame
        df_work = df.copy()
        numeric_columns = ['strike', 'delta', 'bid', 'ask', 'lastPrice', 'last_price', 'markPrice', 'mark_price']
        for column in numeric_columns:
            if column in df_work.columns:
                df_work[column] = pd.to_numeric(df_work[column], errors='coerce')
        df_work = df_work.dropna(subset=['strike', 'delta'])
        if df_work.empty:
            return strategies

        chain_fallback_iv = self._resolve_chain_fallback_iv(df_work)

        # 1. 尋找 Short Leg 候選者 (Delta 接近 target)
        # 對於 Put, delta 是負數，取絕對值比較
        df_work['abs_delta'] = df_work['delta'].abs()
        short_candidates = df_work[
            (df_work['abs_delta'] >= short_delta_target - 0.05) &
            (df_work['abs_delta'] <= short_delta_target + 0.05)
        ]

        for _, short_leg in short_candidates.iterrows():
            short_strike = short_leg['strike']
            short_price = self._resolve_option_price(short_leg, action='sell')
            if short_price is None:
                continue

            # 2. 尋找 Long Leg (Strike 距離約 5%)
            # Bull Put: Long Strike < Short Strike
            # Bear Call: Long Strike > Short Strike

            target_long_strike = short_strike * (1 - width_pct) if option_type == 'put' else short_strike * (1 + width_pct)

            # 在 DataFrame 中找最接近的 strike
            # 簡單起見，這裡只找一個
            if option_type == 'put':
                eligible_long_candidates = df_work[df_work['strike'] < short_strike]
            else:
                eligible_long_candidates = df_work[df_work['strike'] > short_strike]
            if eligible_long_candidates.empty:
                continue
            long_candidates = eligible_long_candidates.iloc[
                (eligible_long_candidates['strike'] - target_long_strike).abs().argsort()[:1]
            ]

            if not long_candidates.empty:
                long_leg = long_candidates.iloc[0]
                long_strike = long_leg['strike']
                long_price = self._resolve_option_price(long_leg, action='buy')
                multiplier = self._resolve_multiplier(short_leg, long_leg)
                if long_price is None or multiplier is None:
                    continue

                # 構建策略對象
                leg1 = self._build_option_leg(
                    leg=short_leg,
                    option_type=option_type,
                    action='sell',
                    current_price=current_price,
                    days_to_expiration=days_to_expiration,
                    risk_free_rate=risk_free_rate,
                    dividend_yield=dividend_yield,
                    fallback_iv=chain_fallback_iv,
                    time_to_expiration_years=time_to_expiration_years,
                    multiplier=multiplier,
                )

                leg2 = self._build_option_leg(
                    leg=long_leg,
                    option_type=option_type,
                    action='buy',
                    current_price=current_price,
                    days_to_expiration=days_to_expiration,
                    risk_free_rate=risk_free_rate,
                    dividend_yield=dividend_yield,
                    fallback_iv=chain_fallback_iv,
                    time_to_expiration_years=time_to_expiration_years,
                    multiplier=multiplier,
                )

                # 計算策略指標
                net_premium = (short_price - long_price) * multiplier
                width = abs(short_strike - long_strike)
                max_loss = (width * multiplier) - net_premium
                if net_premium <= 0 or max_loss <= 0:
                    continue

                # 簡單評分: 權利金 / 最大損失 (回報率)
                roi = net_premium / max_loss if max_loss > 0 else 0

                strat = StrategyResult(
                    name=strategy_name,
                    legs=[leg1, leg2],
                    net_premium=net_premium,
                    max_profit=net_premium,
                    max_loss=max_loss,
                    breakevens=[short_strike - (net_premium / multiplier)] if option_type == 'put' else [short_strike + (net_premium / multiplier)],
                    contract_multiplier=multiplier,
                    risk_reward_ratio=roi,
                    win_probability=None,
                    win_probability_method='unavailable_unvalidated_strategy_probability',
                    priority_score=roi * 100,
                    net_delta=leg1.delta - (leg2.delta if option_type == 'call' else -leg2.delta), # 簡化計算
                    net_gamma=leg1.gamma - leg2.gamma, # Sell position is short gamma? No, leg1 is sell, leg delta/gamma are per unit.
                    # 修正: Sell leg contributes negative Greeks (for Long Gamma/Vega assets)
                    # Sell delta = -1 * leg.delta
                    # Sell gamma = -1 * leg.gamma
                    net_theta= (-1 * leg1.theta * 1) + (leg2.theta * 1)
                )

                # 重新精確計算 Greeks
                # Sell action: quantity = -1
                strat.net_delta = ((-1 * leg1.delta) + (1 * leg2.delta)) * multiplier
                strat.net_gamma = ((-1 * leg1.gamma) + (1 * leg2.gamma)) * multiplier
                strat.net_theta = ((-1 * leg1.theta) + (1 * leg2.theta)) * multiplier
                strat.net_vega  = ((-1 * leg1.vega)  + (1 * leg2.vega)) * multiplier
                self._attach_strategy_assignment_risk(
                    strategy=strat,
                    current_price=current_price,
                    days_to_expiration=days_to_expiration,
                    option_style=option_style,
                    underlying_type=underlying_type,
                    ex_dividend_date=ex_dividend_date,
                    valuation_date=valuation_date,
                    dividend_amount=dividend_amount,
                    corresponding_put_prices=corresponding_put_prices,
                    risk_free_rate=risk_free_rate,
                )

                strategies.append(strat)

        # 按分數排序
        strategies.sort(key=lambda x: x.priority_score, reverse=True)
        return strategies[:3] # 返回前3名

    def analyze_iron_condor(self,
                          calls_df: pd.DataFrame,
                          puts_df: pd.DataFrame,
                          current_price: float,
                          days_to_expiration: int = 30,
                          risk_free_rate: float = 0.05,
                          dividend_yield: float = 0.0,
                          option_style: str = 'american',
                          underlying_type: str = 'equity',
                          ex_dividend_date: Optional[str] = None,
                          valuation_date: Optional[str] = None,
                          time_to_expiration_years: Optional[float] = None,
                          dividend_amount: Optional[float] = None,
                          corresponding_put_prices: Optional[Dict[float, float]] = None) -> List[StrategyResult]:
        """
        分析鐵兀鷹策略 (Iron Condor)

        結構:
        - Bull Put Spread (賣 OTM Put Spread)
        - Bear Call Spread (賣 OTM Call Spread)

        適用:
        - 高 IV 環境
        - 預期橫盤震盪 (Range Bound)
        """
        strategies = []
        if not self._has_positive_horizon(days_to_expiration, time_to_expiration_years):
            return strategies

        put_prices_map = corresponding_put_prices if corresponding_put_prices is not None else self._build_put_price_map(puts_df)
        # 1. 獲取單邊 Spread 候選
        # 寬一點的 Condor: Short Delta ~0.15 - 0.20
        put_spreads = self._find_spreads(
            puts_df, 'put', 'bull_put', current_price,
            short_delta_target=0.15, width_pct=0.05,
            days_to_expiration=days_to_expiration,
            risk_free_rate=risk_free_rate,
            dividend_yield=dividend_yield,
            option_style=option_style,
            underlying_type=underlying_type,
            ex_dividend_date=ex_dividend_date,
            valuation_date=valuation_date,
            time_to_expiration_years=time_to_expiration_years,
            dividend_amount=dividend_amount,
            corresponding_put_prices=put_prices_map,
        )
        call_spreads = self._find_spreads(
            calls_df, 'call', 'bear_call', current_price,
            short_delta_target=0.15, width_pct=0.05,
            days_to_expiration=days_to_expiration,
            risk_free_rate=risk_free_rate,
            dividend_yield=dividend_yield,
            option_style=option_style,
            underlying_type=underlying_type,
            ex_dividend_date=ex_dividend_date,
            valuation_date=valuation_date,
            time_to_expiration_years=time_to_expiration_years,
            dividend_amount=dividend_amount,
            corresponding_put_prices=put_prices_map,
        )

        if not put_spreads or not call_spreads:
            return strategies

        # 2. 組合 Condor (取最佳 Put Spread 和最佳 Call Spread)
        best_put_spread = put_spreads[0]
        best_call_spread = call_spreads[0]

        # 檢查 Strike 是否衝突 (Short Call Stirke 必須 > Short Put Strike)
        # Put Spread Legs: [Short Put, Long Put] -> Short Put Strike is Leg1
        short_put_strike = best_put_spread.legs[0].strike
        short_call_strike = best_call_spread.legs[0].strike

        if short_call_strike > short_put_strike:
            condor_multipliers = {
                leg.multiplier
                for leg in best_put_spread.legs + best_call_spread.legs
            }
            if len(condor_multipliers) != 1 or None in condor_multipliers:
                return strategies
            condor_multiplier = next(iter(condor_multipliers))
            # 合併數據
            net_premium = best_put_spread.net_premium + best_call_spread.net_premium

            # Iron Condor 最大損失 = 較寬一邊的 Spread Width * 100 - Net Premium
            put_width = best_put_spread.max_loss + best_put_spread.net_premium
            call_width = best_call_spread.max_loss + best_call_spread.net_premium
            max_risk_width = max(put_width, call_width)

            max_loss = max_risk_width - net_premium
            if net_premium <= 0 or max_loss <= 0:
                return []

            condor = StrategyResult(
                name='iron_condor',
                legs=best_put_spread.legs + best_call_spread.legs,
                net_premium=net_premium,
                max_profit=net_premium,
                max_loss=max_loss,
                contract_multiplier=condor_multiplier,
                breakevens=[
                    short_put_strike - (net_premium / condor_multiplier),
                    short_call_strike + (net_premium / condor_multiplier)
                ],
                risk_reward_ratio=net_premium / max_loss if max_loss > 0 else 0,
                # Short-leg delta is not a calibrated probability of profit.
                win_probability=None,
                win_probability_method='unavailable_unvalidated_strategy_probability',
                priority_score=(net_premium / max_loss * 100) if max_loss > 0 else 0,
                net_delta=best_put_spread.net_delta + best_call_spread.net_delta,
                net_gamma=best_put_spread.net_gamma + best_call_spread.net_gamma,
                net_theta=best_put_spread.net_theta + best_call_spread.net_theta,
                net_vega=best_put_spread.net_vega + best_call_spread.net_vega
            )
            self._attach_strategy_assignment_risk(
                strategy=condor,
                current_price=current_price,
                days_to_expiration=days_to_expiration,
                option_style=option_style,
                underlying_type=underlying_type,
                ex_dividend_date=ex_dividend_date,
                valuation_date=valuation_date,
                dividend_amount=dividend_amount,
                corresponding_put_prices=put_prices_map,
                risk_free_rate=risk_free_rate,
            )
            strategies.append(condor)

        return strategies

    def analyze_straddle_strangle(self,
                                calls_df: pd.DataFrame,
                                puts_df: pd.DataFrame,
                                current_price: float,
                                days_to_expiration: int = 30,
                                risk_free_rate: float = 0.05,
                                dividend_yield: float = 0.0,
                                option_style: str = 'american',
                                underlying_type: str = 'equity',
                                ex_dividend_date: Optional[str] = None,
                                valuation_date: Optional[str] = None,
                                time_to_expiration_years: Optional[float] = None) -> Dict[str, List[StrategyResult]]:
        """
        分析跨式 (Straddle) 與寬跨式 (Strangle) 策略

        策略:
        1. Long Straddle: 買入 ATM Call + Put (波動率爆發)
        2. Long Strangle: 買入 OTM Call + Put (波動率爆發，成本較低)
        3. Short Straddle/Strangle: 賣出 (高 IV 收斂)
        """
        results = {'straddle': [], 'strangle': []}
        if not self._has_positive_horizon(days_to_expiration, time_to_expiration_years):
            return results

        try:
            calls_df = self._prepare_numeric_chain(calls_df)
            puts_df = self._prepare_numeric_chain(puts_df)
            current_price_value = self._safe_numeric(current_price)
            if (
                calls_df.empty or puts_df.empty or
                'strike' not in calls_df.columns or 'strike' not in puts_df.columns or
                current_price_value is None or current_price_value <= 0
            ):
                return results

            chain_fallback_iv = self._resolve_chain_fallback_iv(calls_df, puts_df)
            # 1. Long Straddle (尋找 ATM)
            # 找最接近 ATM 的 Call 和 Put
            atm_call = calls_df.iloc[(calls_df['strike'] - current_price_value).abs().argsort()[:1]]
            atm_put = puts_df.iloc[(puts_df['strike'] - current_price_value).abs().argsort()[:1]]

            if not atm_call.empty and not atm_put.empty:
                call_leg = atm_call.iloc[0]
                put_leg = atm_put.iloc[0]

                # 行使價必須相同
                if (
                    call_leg['strike'] == put_leg['strike']
                    and self._resolve_option_price(call_leg, action='buy') is not None
                    and self._resolve_option_price(put_leg, action='buy') is not None
                    and self._resolve_multiplier(call_leg, put_leg) is not None
                ):
                    call_price = self._resolve_option_price(call_leg, action='buy')
                    put_price = self._resolve_option_price(put_leg, action='buy')
                    multiplier = self._resolve_multiplier(call_leg, put_leg)
                    total_premium = (call_price + put_price) * multiplier

                    leg1 = self._build_option_leg(
                        leg=call_leg,
                        option_type='call',
                        action='buy',
                        current_price=current_price,
                        days_to_expiration=days_to_expiration,
                        risk_free_rate=risk_free_rate,
                        dividend_yield=dividend_yield,
                        fallback_iv=chain_fallback_iv,
                        time_to_expiration_years=time_to_expiration_years,
                        multiplier=multiplier,
                    )
                    leg2 = self._build_option_leg(
                        leg=put_leg,
                        option_type='put',
                        action='buy',
                        current_price=current_price,
                        days_to_expiration=days_to_expiration,
                        risk_free_rate=risk_free_rate,
                        dividend_yield=dividend_yield,
                        fallback_iv=chain_fallback_iv,
                        time_to_expiration_years=time_to_expiration_years,
                        multiplier=multiplier,
                    )

                    straddle = StrategyResult(
                        name='long_straddle',
                        legs=[leg1, leg2],
                        net_premium=-total_premium, # 支出
                        max_profit=float('inf'),
                        max_loss=total_premium,
                        contract_multiplier=multiplier,
                        breakevens=[
                            call_leg['strike'] - (total_premium / multiplier),
                            call_leg['strike'] + (total_premium / multiplier)
                        ],
                        risk_reward_ratio=0, # 無限
                        win_probability=None,
                        win_probability_method='unavailable_unvalidated_heuristic_removed',
                        priority_score=50, # 基礎分
                        net_delta=(leg1.delta + leg2.delta) * multiplier,
                        net_gamma=(leg1.gamma + leg2.gamma) * multiplier,
                        net_theta=(leg1.theta + leg2.theta) * multiplier,
                        net_vega=(leg1.vega + leg2.vega) * multiplier
                    )
                    results['straddle'].append(straddle)

            # 2. Long Strangle (尋找 OTM, Delta ~0.25)
            # Call Strike > Price, Put Strike < Price
            # 檢查 delta 列是否存在
            if (
                'delta' in calls_df.columns and 'delta' in puts_df.columns and
                calls_df['delta'].notna().any() and puts_df['delta'].notna().any()
            ):
                put_abs_delta = puts_df['delta'].abs()
                otm_calls = calls_df[
                    (calls_df['strike'] > current_price_value) &
                    calls_df['delta'].notna() &
                    (calls_df['delta'] >= 0.20) & (calls_df['delta'] <= 0.30)
                ].sort_values('delta', key=lambda x: (x - 0.25).abs())

                otm_puts = puts_df[
                    (puts_df['strike'] < current_price_value) &
                    puts_df['delta'].notna() &
                    (put_abs_delta >= 0.20) & (put_abs_delta <= 0.30)
                ].sort_values('delta', key=lambda x: (x.abs() - 0.25).abs())
            else:
                # 如果沒有 delta 列，使用價外程度作為替代篩選
                otm_calls = calls_df[
                    (calls_df['strike'] > current_price) &
                    (calls_df['strike'] <= current_price * 1.1)  # OTM 10% 以內
                ].head(3)
                otm_puts = puts_df[
                    (puts_df['strike'] < current_price) &
                    (puts_df['strike'] >= current_price * 0.9)  # OTM 10% 以內
                ].assign(_dist=lambda d: (d['strike'] - current_price).abs()).sort_values('_dist').head(3)

            if (
                not otm_calls.empty and not otm_puts.empty
                and self._resolve_option_price(otm_calls.iloc[0], action='buy') is not None
                and self._resolve_option_price(otm_puts.iloc[0], action='buy') is not None
                and self._resolve_multiplier(otm_calls.iloc[0], otm_puts.iloc[0]) is not None
            ):
                call_leg = otm_calls.iloc[0]
                put_leg = otm_puts.iloc[0]

                call_price = self._resolve_option_price(call_leg, action='buy')
                put_price = self._resolve_option_price(put_leg, action='buy')
                multiplier = self._resolve_multiplier(call_leg, put_leg)
                total_premium = (call_price + put_price) * multiplier

                leg1 = self._build_option_leg(
                    leg=call_leg,
                    option_type='call',
                    action='buy',
                    current_price=current_price,
                    days_to_expiration=days_to_expiration,
                    risk_free_rate=risk_free_rate,
                    dividend_yield=dividend_yield,
                    fallback_iv=chain_fallback_iv,
                    time_to_expiration_years=time_to_expiration_years,
                    multiplier=multiplier,
                )
                leg2 = self._build_option_leg(
                    leg=put_leg,
                    option_type='put',
                    action='buy',
                    current_price=current_price,
                    days_to_expiration=days_to_expiration,
                    risk_free_rate=risk_free_rate,
                    dividend_yield=dividend_yield,
                    fallback_iv=chain_fallback_iv,
                    time_to_expiration_years=time_to_expiration_years,
                    multiplier=multiplier,
                )

                strangle = StrategyResult(
                    name='long_strangle',
                    legs=[leg1, leg2],
                    net_premium=-total_premium,
                    max_profit=float('inf'),
                    max_loss=total_premium,
                    contract_multiplier=multiplier,
                    breakevens=[
                        put_leg['strike'] - (total_premium / multiplier),
                        call_leg['strike'] + (total_premium / multiplier)
                    ],
                    risk_reward_ratio=0,
                    win_probability=None,
                    win_probability_method='unavailable_unvalidated_heuristic_removed',
                    priority_score=50,
                    net_delta=(leg1.delta + leg2.delta) * multiplier,
                    net_gamma=(leg1.gamma + leg2.gamma) * multiplier,
                    net_theta=(leg1.theta + leg2.theta) * multiplier,
                    net_vega=(leg1.vega + leg2.vega) * multiplier
                )
                results['strangle'].append(strangle)

            return results

        except Exception as e:
            logger.error(f"Straddle/Strangle 分析失敗: {e}")
            return results
