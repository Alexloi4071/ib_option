#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Module 22: 最佳行使價分析

功能:
1. 分析 ATM ± 15% 範圍內所有行使價
2. 計算綜合評分：流動性(30%) + Greeks(30%) + IV(20%) + 風險回報(20%)
3. 為 Long Call/Put, Short Call/Put 推薦最佳行使價
4. 整合金曹三不買原則的流動性檢查

來源: 金曹《期權制勝》三不買原則 + 美股期權市場最佳實踐

作者: Kiro
日期: 2025-11-25
版本: 1.0.0
"""

import copy
import json
import logging
import math
import pandas as pd
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any
from datetime import datetime
from functools import lru_cache

from calculation_layer.event_volatility_context import build_event_volatility_context, parse_optional_date
from calculation_layer.expected_value_engine import ExpectedValueEngine
from calculation_layer.ibkr_quote_quality import assess_ibkr_quote
from calculation_layer.module16_greeks import premium_greek_metrics, premium_greek_scores
from calculation_layer.module41_volatility_surface import VolatilitySurface
from calculation_layer.volatility_units import decimal_vol, percent_field_to_decimal
from utils.option_contract_terms import resolve_contract_multiplier

# 導入異動偵測模塊
try:
    from calculation_layer.module30_unusual_activity import UnusualActivityAnalyzer
    from calculation_layer.module31_advanced_metrics import AdvancedMetricsAnalyzer
except ImportError:
    UnusualActivityAnalyzer = None
    AdvancedMetricsAnalyzer = None

# 導入統一的數據標準化工具
try:
    from utils.data_normalization import normalize_numeric_value, is_valid_numeric
except ImportError:
    # 回退實現
    import math
    def normalize_numeric_value(value, default=None):
        if value is None:
            return default
        if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
            return default
        return value
    def is_valid_numeric(value):
        if value is None:
            return False
        if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
            return False
        return True

logger = logging.getLogger(__name__)


def _coerce_optional_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    try:
        numeric_value = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(numeric_value) or math.isinf(numeric_value):
        return None
    return numeric_value


def _coerce_optional_int(value: Any) -> Optional[int]:
    numeric_value = _coerce_optional_float(value)
    if numeric_value is None:
        return None
    return int(numeric_value)


# 模塊級 LRU 緩存函數（支持 @lru_cache 裝飾器）
@lru_cache(maxsize=1000)
def _calculate_greeks_cached(
    ticker: str,
    stock_price: float,
    strike: float,
    rate: float,
    time: float,
    vol: float,
    option_type: str,
    dividend_yield: float = 0.0,
    discrete_dividends: tuple = (),
    borrow_rate: float = 0.0,
    is_american: bool = True,
) -> tuple:
    """
    緩存的 Greeks 計算（模塊級函數，支持 LRU cache）

    使用 @lru_cache 裝飾器實現高效緩存，自動管理緩存大小和淘汰策略。

    參數:
        ticker: 股票代碼（用於區分不同股票的緩存）
        stock_price: 當前股價（保留2位小數）
        strike: 行使價（保留2位小數）
        rate: 無風險利率（保留4位小數）
        time: 到期時間/年（保留4位小數）
        vol: 波動率/小數形式（保留4位小數）
        option_type: 期權類型 ('call' 或 'put')

    返回:
        tuple: (delta, gamma, theta, vega, rho)

    注意:
        - 此函數使用 @lru_cache，參數必須是 hashable 類型
        - ticker 參數確保不同股票的 Greeks 不會發生緩存碰撞
        - 輸入參數會被四捨五入以提高緩存命中率
        - 緩存大小限制為 1000 個條目
    """
    from calculation_layer.module16_greeks import GreeksCalculator

    try:
        greeks_calc = GreeksCalculator()
        result = greeks_calc.calculate_all_greeks(
            stock_price=stock_price,
            strike_price=strike,
            time_to_expiration=time,
            risk_free_rate=rate,
            volatility=vol,
            option_type=option_type,
            dividend_yield=dividend_yield,
            discrete_dividends=list(discrete_dividends) if discrete_dividends else None,
            is_american=bool(is_american),
            borrow_rate=float(borrow_rate or 0.0),
        )

        # 返回 tuple（hashable）
        return (
            result.delta,
            result.gamma,
            result.theta,
            result.vega,
            result.rho
        )

    except Exception as e:
        logger.error(f"計算 Greeks 失敗 (ticker={ticker}): {e}")
        raise



@dataclass
class StrikeAnalysis:
    """單個行使價的分析結果"""
    strike: float
    option_type: str  # 'call' or 'put'
    # Keep the contract expiry attached to every ranked strike. A chain can
    # be replayed or compared across expiries, so a strike without this field
    # is ambiguous in user-facing recommendations.
    expiration: Optional[str] = None
    contract_multiplier: Optional[int] = None
    contract_multiplier_status: str = 'missing'
    contract_identity: Dict[str, Any] = field(default_factory=dict)

    # 價格數據
    bid: float = 0.0
    ask: float = 0.0
    last_price: float = 0.0
    mark_price: float = 0.0  # 🔧 BUG-22-07 Fix: 添加 mark_price 欄位
    theoretical_price: float = 0.0

    # Greeks
    delta: float = 0.0
    gamma: float = 0.0
    theta: float = 0.0
    vega: float = 0.0
    theta_unit: str = 'USD per calendar day'
    theta_day_count_basis: str = '365 calendar days'
    vega_unit: str = 'USD per volatility point'
    theta_source: Optional[str] = None
    greek_unit_warnings: List[str] = field(default_factory=list)
    premium_greeks: Dict[str, Any] = field(default_factory=dict)

    # 流動性指標
    # ``None`` means the provider did not deliver the tick.  It must remain
    # distinguishable from an explicit zero because the latter is a real
    # liquidity observation and can trigger a different gate.
    volume: Optional[int] = None
    open_interest: Optional[int] = None
    bid_ask_spread_pct: float = 0.0

    # IV 指標
    iv: float = 0.0
    iv_rank: Optional[float] = None
    iv_skew: float = 0.0  # 相對於ATM的IV差異
    iv_source: str = 'unknown'  # IV 來源: 'module17', 'yahoo', 'default'
    iv_score_note: str = ''
    skew_context: str = ''
    surface_context: str = ''
    surface_fair_iv: Optional[float] = None
    surface_fair_iv_percent: Optional[float] = None
    surface_dislocation_percent_points: Optional[float] = None
    surface_iv_status: Optional[str] = None
    surface_iv_warnings: List[str] = field(default_factory=list)

    # 評分
    liquidity_score: float = 0.0
    greeks_score: float = 0.0
    iv_score: float = 0.0
    risk_reward_score: Optional[float] = None
    expected_gain_per_share: Optional[float] = None
    expected_loss_per_share: Optional[float] = None
    composite_score: float = 0.0
    delta_band_fit_score: float = 50.0
    expected_move_fit_score: float = 50.0

    # 策略適用性
    strategy_suitability: Dict[str, float] = field(default_factory=dict)

    # 風險回報指標
    max_loss: float = 0.0
    breakeven: float = 0.0
    potential_profit: float = 0.0
    win_probability_method: str = 'unavailable'
    safety_probability_method: str = 'delta_proxy'
    expected_return_method: str = 'single_target_proxy'
    heuristic_notes: List[str] = field(
        default_factory=lambda: [
            'Win probability is unavailable until contract payoff probabilities can be evaluated.',
            'Safety probability is derived from 1 - abs(delta) and should be treated as a rough screen only.',
            'Expected return assumes one target-price path and is intended for ranking, not trade sizing.',
        ]
    )

    # 增強風險回報指標 (Requirements 3.1)
    win_probability: Optional[float] = None  # Model POP only; never use the Delta screen as a win rate.
    delta_probability_proxy: Optional[float] = None
    probability_of_touch_strike: Optional[float] = None
    probability_calibrated: Optional[bool] = None
    probability_entry_basis: Optional[str] = None
    expected_return: Optional[float] = None  # Expected payoff per underlying unit when modeled.
    theta_adjusted_return: Optional[float] = 0.0  # Compatibility alias; terminal payoff already includes premium.
    theta_adjustment_applied: bool = False
    theta_adjustment_note: str = '到期損益已包含權利金，不再重複扣除 Theta。'

    # Put-Call Parity 驗證字段 (Requirements 4.4)
    parity_valid: Optional[bool] = None  # Parity 驗證是否通過
    parity_deviation_pct: Optional[float] = None  # Parity 偏離百分比

    # Short Put 安全概率 (Requirements 2.5)
    safety_probability: float = 0.0  # 安全概率 (1 - |Delta|)

    # 異動偵測字段 (Module 30)
    unusual_activity_score: float = 0.0  # 異動強度 (0-100)
    unusual_activity_signals: List[str] = field(default_factory=list)  # 具體信號描述
    bonus_score: float = 0.0  # 額外加分 (用於綜合評分)

    # Assignment / early exercise risk (Priority A1)
    assignment_risk: Dict[str, Any] = field(default_factory=dict)
    assignment_risk_level: str = ''
    assignment_risk_score: float = 0.0
    assignment_penalty: float = 0.0
    ex_dividend_risk: str = 'not_applicable'
    deep_itm_early_exercise_risk: str = 'not_applicable'
    carry_vs_exercise_note: str = ''
    moneyness_bucket: str = ''
    delta_band_fit: str = ''
    expected_move_fit: str = ''
    event_risk_penalty: float = 0.0
    event_volatility_context: Dict[str, Any] = field(default_factory=dict)
    expected_value_payload: Dict[str, Any] = field(default_factory=dict)
    expected_value_score: float = 0.0
    expected_value_per_contract: float = 0.0
    expected_return_ratio: float = 0.0
    probability_of_profit: Optional[float] = None
    volatility_forecast: Dict[str, Any] = field(default_factory=dict)
    data_missing_fields: List[str] = field(default_factory=list)
    raw_volume: Optional[int] = None
    raw_open_interest: Optional[int] = None
    raw_delta: Optional[float] = None
    raw_gamma: Optional[float] = None
    raw_theta: Optional[float] = None
    raw_vega: Optional[float] = None
    raw_greeks_missing_fields: List[str] = field(default_factory=list)
    greeks_source_raw: Optional[str] = None
    greeks_source_effective: Optional[str] = None
    greeks_were_calculated: bool = False

    def to_dict(self) -> Dict:
        return {
            'strike': self.strike,
            'option_type': self.option_type,
            'expiration': self.expiration,
            'contract_multiplier': self.contract_multiplier,
            'contract_multiplier_status': self.contract_multiplier_status,
            'contract_identity': self.contract_identity,
            'bid': round(self.bid, 2),
            'ask': round(self.ask, 2),
            'last_price': round(self.last_price, 2),
            'mark_price': round(self.mark_price, 2),  # 🔧 BUG-22-07 Fix: 添加 mark_price 到輸出
            'theoretical_price': round(self.theoretical_price, 2),
            'delta': round(self.delta, 4),
            'gamma': round(self.gamma, 4),
            'theta': round(self.theta, 4),
            'vega': round(self.vega, 4),
            'theta_unit': self.theta_unit,
            'theta_day_count_basis': self.theta_day_count_basis,
            'vega_unit': self.vega_unit,
            'theta_source': self.theta_source,
            'greek_unit_warnings': self.greek_unit_warnings,
            'premium_greeks': self.premium_greeks,
            'volume': self.volume,
            'open_interest': self.open_interest,
            'raw_volume': self.raw_volume,
            'raw_open_interest': self.raw_open_interest,
            'raw_delta': self.raw_delta,
            'raw_gamma': self.raw_gamma,
            'raw_theta': self.raw_theta,
            'raw_vega': self.raw_vega,
            'data_missing_fields': self.data_missing_fields,
            'raw_greeks_missing_fields': self.raw_greeks_missing_fields,
            'greeks_source_raw': self.greeks_source_raw,
            'greeks_source_effective': self.greeks_source_effective,
            'greeks_were_calculated': self.greeks_were_calculated,
            'bid_ask_spread_pct': round(self.bid_ask_spread_pct, 2),
            'iv': round(self.iv, 2),
            'iv_rank': round(self.iv_rank, 2) if self.iv_rank is not None else None,
            'iv_rank_available': self.iv_rank is not None,
            'iv_skew': round(self.iv_skew, 2),
            'iv_source': self.iv_source,
            'iv_score_note': self.iv_score_note,
            'skew_context': self.skew_context,
            'surface_context': self.surface_context,
            'surface_fair_iv': round(self.surface_fair_iv, 6) if self.surface_fair_iv is not None else None,
            'surface_fair_iv_percent': round(self.surface_fair_iv_percent, 2) if self.surface_fair_iv_percent is not None else None,
            'surface_dislocation_percent_points': round(self.surface_dislocation_percent_points, 2) if self.surface_dislocation_percent_points is not None else None,
            'surface_iv_status': self.surface_iv_status,
            'surface_iv_warnings': self.surface_iv_warnings,
            'liquidity_score': round(self.liquidity_score, 2),
            'greeks_score': round(self.greeks_score, 2),
            'iv_score': round(self.iv_score, 2),
            'risk_reward_score': round(self.risk_reward_score, 2) if self.risk_reward_score is not None else None,
            'expected_gain_per_share': self.expected_gain_per_share,
            'expected_loss_per_share': self.expected_loss_per_share,
            'composite_score': round(self.composite_score, 2),
            'delta_band_fit_score': round(self.delta_band_fit_score, 2),
            'expected_move_fit_score': round(self.expected_move_fit_score, 2),
            'strategy_suitability': self.strategy_suitability,
            'max_loss': round(self.max_loss, 2) if math.isfinite(self.max_loss) else None,
            'max_loss_is_unlimited': math.isinf(self.max_loss),
            'breakeven': round(self.breakeven, 2),
            'potential_profit': round(self.potential_profit, 2),
            'win_probability': round(self.win_probability, 4) if self.win_probability is not None else None,
            'delta_probability_proxy': round(self.delta_probability_proxy, 4) if self.delta_probability_proxy is not None else None,
            'probability_of_touch_strike': round(self.probability_of_touch_strike, 4) if self.probability_of_touch_strike is not None else None,
            'probability_calibrated': self.probability_calibrated,
            'probability_entry_basis': self.probability_entry_basis,
            'expected_return': round(self.expected_return, 2) if self.expected_return is not None else None,
            'theta_adjusted_return': round(self.theta_adjusted_return, 2) if self.theta_adjusted_return is not None else None,
            'theta_adjustment_applied': self.theta_adjustment_applied,
            'theta_adjustment_note': self.theta_adjustment_note,
            'win_probability_method': self.win_probability_method,
            'safety_probability_method': self.safety_probability_method,
            'expected_return_method': self.expected_return_method,
            'heuristic_notes': self.heuristic_notes,
            'parity_valid': self.parity_valid,
            'parity_deviation_pct': round(self.parity_deviation_pct, 2) if self.parity_deviation_pct is not None else None,
            'safety_probability': round(self.safety_probability, 4),  # Requirements 2.5
            'assignment_risk': self.assignment_risk,
            'assignment_risk_level': self.assignment_risk_level,
            'assignment_risk_score': round(self.assignment_risk_score, 2),
            'assignment_penalty': round(self.assignment_penalty, 2),
            'ex_dividend_risk': self.ex_dividend_risk,
            'deep_itm_early_exercise_risk': self.deep_itm_early_exercise_risk,
            'carry_vs_exercise_note': self.carry_vs_exercise_note,
            'moneyness_bucket': self.moneyness_bucket,
            'delta_band_fit': self.delta_band_fit,
            'expected_move_fit': self.expected_move_fit,
            'event_risk_penalty': round(self.event_risk_penalty, 2),
            'event_volatility_context': self.event_volatility_context,
            'unusual_activity_score': round(self.unusual_activity_score, 2),
            'unusual_activity_signals': list(self.unusual_activity_signals),
            'bonus_score': round(self.bonus_score, 2),
            'expected_value_payload': self.expected_value_payload,
            'expected_value_score': round(self.expected_value_score, 2),
            'expected_value_per_contract': round(self.expected_value_per_contract, 2),
            'expected_return_ratio': round(self.expected_return_ratio, 4),
            'probability_of_profit': round(self.probability_of_profit, 4) if self.probability_of_profit is not None else None,
            'volatility_forecast': self.volatility_forecast,
        }


class OptimalStrikeCalculator:
    """
    最佳行使價計算器

    基於金曹《期權制勝》三不買原則，整合美股期權市場最佳實踐，
    為 Long Call/Put, Short Call/Put 策略推薦最佳行使價。

    評分權重:
    - 流動性分數: 30% (Volume, OI, Bid-Ask Spread)
    - Greeks分數: 30% (Delta, Theta, Vega)
    - IV分數: 20% (IV Rank, IV Percentile, IV Skew)
    - 風險回報分數: 20% (Max Loss, Breakeven, Potential Profit)
    """

    # 評分權重
    WEIGHT_LIQUIDITY = 0.30
    WEIGHT_GREEKS = 0.30
    WEIGHT_IV = 0.20
    WEIGHT_RISK_REWARD = 0.20

    # 流動性閾值（金曹三不買原則）- 修改為 OR 邏輯
    MIN_VOLUME = 10
    MIN_OPEN_INTEREST = 100
    MAX_BID_ASK_SPREAD_PCT = 10.0
    HARD_GATE_MAX_BID_ASK_SPREAD_PCT = 60.0

    # 推薦閾值
    RECOMMENDED_VOLUME = 100
    RECOMMENDED_OPEN_INTEREST = 500
    RECOMMENDED_BID_ASK_SPREAD_PCT = 5.0

    # IV 默認值

    # 行使價數量限制（ATM 上下各取最多 20 個）
    MAX_STRIKES_EACH_SIDE = 20

    def __init__(self):
        logger.info("* 最佳行使價計算器已初始化")
        self._iv_calculator = None
        self._greeks_calculator = None  # 添加 Greeks 計算器
        self._uoa_analyzer = None       # 添加異動偵測器
        self._short_option_analyzer = None
        self._expected_value_engine = ExpectedValueEngine()
        self._chain_work = (None, {})
        self._cache_hits = 0  # 緩存命中計數
        self._cache_misses = 0  # 緩存未命中計數

    def _get_uoa_analyzer(self):
        """延遲初始化異動偵測器"""
        if self._uoa_analyzer is None and UnusualActivityAnalyzer:
            self._uoa_analyzer = UnusualActivityAnalyzer()
        return self._uoa_analyzer

    def _get_advanced_metrics_analyzer(self):
        """延遲初始化高級指標分析器"""
        if not hasattr(self, '_advanced_metrics_analyzer'):
            self._advanced_metrics_analyzer = None

        if self._advanced_metrics_analyzer is None and AdvancedMetricsAnalyzer:
            self._advanced_metrics_analyzer = AdvancedMetricsAnalyzer()
        return self._advanced_metrics_analyzer

    @staticmethod
    def _normalize_direction_bias(direction_bias: Optional[str]) -> str:
        bias = str(direction_bias or 'neutral').strip().lower()
        if bias in {'call', 'bullish', 'bull'}:
            return 'bullish'
        if bias in {'put', 'bearish', 'bear'}:
            return 'bearish'
        return 'neutral'

    @staticmethod
    def _normalize_direction_strength(direction_strength: Optional[float]) -> float:
        try:
            value = float(direction_strength) if direction_strength is not None else 0.0
            if not math.isfinite(value):
                return 0.0
            return max(0.0, min(1.0, value))
        except (TypeError, ValueError):
            return 0.0

    def _apply_expected_value_overlay(
        self,
        analysis: StrikeAnalysis,
        *,
        current_price: float,
        strategy_type: str,
        days_to_expiration: int,
        time_to_expiration_years: Optional[float],
        target_price: Optional[float],
        probability_direction_bias: str = 'neutral',
        probability_direction_strength: Optional[float] = None,
        volatility_forecast: Optional[Dict[str, Any]] = None,
        contract_multiplier: Optional[int] = None,
        risk_free_rate: float = 0.0,
        dividend_yield: float = 0.0,
        borrow_rate: float = 0.0,
    ) -> None:
        is_long = strategy_type.startswith('long')
        entry_quote = analysis.ask if is_long else analysis.bid
        premium = entry_quote if entry_quote > 0 else 0.0
        if premium <= 0:
            return

        option_type = 'call' if strategy_type in ['long_call', 'short_call'] else 'put'
        annualized_volatility = None
        if isinstance(volatility_forecast, dict):
            annualized_volatility = volatility_forecast.get('forecast_volatility')
        if annualized_volatility is None and analysis.iv:
            annualized_volatility = analysis.iv / 100.0
        if annualized_volatility is None or annualized_volatility <= 0:
            return
        if time_to_expiration_years is not None and time_to_expiration_years <= 0:
            return

        ev_result = self._expected_value_engine.evaluate_option_trade(
            current_price=current_price,
            strike=analysis.strike,
            premium=premium,
            option_type=option_type,
            strategy_type=strategy_type,
            days_to_expiration=days_to_expiration,
            time_to_expiration_years=time_to_expiration_years,
            annualized_volatility=float(annualized_volatility),
            direction_bias=self._normalize_direction_bias(probability_direction_bias),
            direction_strength=self._normalize_direction_strength(probability_direction_strength),
            target_price=target_price,
            contract_multiplier=contract_multiplier,
            surface_dislocation_percent_points=analysis.surface_dislocation_percent_points,
            event_volatility_context=analysis.event_volatility_context,
            volatility_forecast=volatility_forecast,
            contractual_only=True,
            risk_free_rate=float(risk_free_rate or 0.0),
            dividend_yield=float(dividend_yield or 0.0),
            borrow_rate=float(borrow_rate or 0.0),
            # H-12: Pass signed option Delta (Put <= 0, Call >= 0), never unsigned abs(delta)
            delta=(-abs(analysis.delta) if option_type == 'put' else abs(analysis.delta)),
        )
        if ev_result.get('status') != 'available':
            return

        if entry_quote > 0:
            gain = _coerce_optional_float(ev_result.get('expected_positive_payoff_per_share'))
            loss = _coerce_optional_float(ev_result.get('expected_loss_per_share'))
            if gain is not None and loss is not None and gain + loss > 0:
                analysis.expected_gain_per_share = gain
                analysis.expected_loss_per_share = loss
                analysis.expected_return = gain - loss
                analysis.theta_adjusted_return = analysis.expected_return
                analysis.expected_return_method = 'scenario_expiry_payoff'
                analysis.risk_reward_score = 100.0 * gain / (gain + loss)

        analysis.expected_value_payload = ev_result
        analysis.expected_value_score = float(ev_result.get('score') or 0.0)
        analysis.expected_value_per_contract = float(ev_result.get('expected_value_per_contract') or 0.0)
        analysis.expected_return_ratio = float(ev_result.get('expected_return_ratio') or 0.0)
        model_pop = ev_result.get('probability_of_profit_at_expiry')
        analysis.probability_of_profit = float(model_pop) if model_pop is not None else None
        analysis.win_probability = analysis.probability_of_profit
        analysis.win_probability_method = (
            'uncalibrated_contractual_model_pop'
            if analysis.win_probability is not None else 'unavailable'
        )
        analysis.probability_of_touch_strike = ev_result.get('probability_of_touch_strike')
        analysis.probability_calibrated = bool(ev_result.get('probability_calibrated', False))
        analysis.probability_entry_basis = (
            'ask_for_long' if is_long and entry_quote > 0
            else 'bid_for_short' if not is_long and entry_quote > 0
            else 'mark_or_last_reference'
        )
        if isinstance(volatility_forecast, dict):
            analysis.volatility_forecast = dict(volatility_forecast)

    @staticmethod
    def _build_surface_from_option_chain(
        option_chain: Dict[str, Any],
        current_price: float,
        days_to_expiration: float,
    ) -> Optional[VolatilitySurface]:
        if current_price <= 0 or days_to_expiration <= 0:
            return None

        rows: List[Dict[str, float]] = []
        for side_key in ('calls', 'puts'):
            for option in option_chain.get(side_key, []) or []:
                strike = normalize_numeric_value(option.get('strike'))
                raw_iv = normalize_numeric_value(
                    option.get('impliedVolatility', option.get('implied_volatility'))
                )
                if strike is None or raw_iv is None:
                    continue
                try:
                    strike = float(strike)
                    raw_iv = float(raw_iv)
                except (TypeError, ValueError):
                    continue
                if strike <= 0 or raw_iv <= 0:
                    continue
                iv_decimal = decimal_vol(raw_iv)
                rows.append(
                    {
                        'strike': strike,
                        'dte': float(days_to_expiration),
                        'implied_volatility': iv_decimal,
                    }
                )

        if len(rows) < 5:
            return None

        surface = VolatilitySurface()
        if not surface.fit_surface(pd.DataFrame(rows), current_price):
            return None
        return surface

    @staticmethod
    def _classify_surface_context(
        dislocation_percent_points: Optional[float],
        strategy_type: str,
    ) -> str:
        if dislocation_percent_points is None:
            return 'surface_unavailable'

        is_long = strategy_type in ['long_call', 'long_put']
        if is_long:
            if dislocation_percent_points <= -4.0:
                return 'surface_discount_strong'
            if dislocation_percent_points <= -1.5:
                return 'surface_discount_mild'
            if dislocation_percent_points >= 4.0:
                return 'surface_rich_headwind'
            if dislocation_percent_points >= 1.5:
                return 'surface_rich_mild'
            return 'surface_fair'

        if dislocation_percent_points >= 4.0:
            return 'surface_rich_tailwind'
        if dislocation_percent_points >= 1.5:
            return 'surface_rich_mild'
        if dislocation_percent_points <= -4.0:
            return 'surface_discount_headwind'
        if dislocation_percent_points <= -1.5:
            return 'surface_discount_mild'
        return 'surface_fair'

    def _apply_surface_context(
        self,
        analysis: StrikeAnalysis,
        *,
        surface: Optional[VolatilitySurface],
        current_price: float,
        days_to_expiration: float,
        strategy_type: str,
    ) -> None:
        if surface is None or current_price <= 0 or days_to_expiration <= 0:
            analysis.surface_context = 'surface_unavailable'
            return

        try:
            quality = surface.get_iv_with_quality(
                analysis.strike, days_to_expiration, current_price
            )
            if quality.get('iv') is None:
                analysis.surface_context = 'surface_unavailable'
                return
            fair_iv = float(quality['iv'])
            analysis.surface_iv_status = quality.get('status')
            analysis.surface_iv_warnings = list(quality.get('warnings') or [])
        except Exception as exc:
            logger.debug("Surface lookup failed for strike %.2f: %s", analysis.strike, exc)
            analysis.surface_context = 'surface_unavailable'
            return

        if fair_iv <= 0:
            analysis.surface_context = 'surface_unavailable'
            return

        fair_iv_percent = fair_iv * 100.0
        dislocation = float(analysis.iv) - fair_iv_percent
        analysis.surface_fair_iv = fair_iv
        analysis.surface_fair_iv_percent = fair_iv_percent
        analysis.surface_dislocation_percent_points = dislocation
        analysis.surface_context = self._classify_surface_context(dislocation, strategy_type)

    def _chain_is_quote_only_snapshot(self, options: List[Dict[str, Any]]) -> bool:
        """Detect chains that only have frozen/snapshot quotes and no live liquidity stats."""
        executable_quotes = []
        for option in options or []:
            if self._has_executable_quote(option):
                executable_quotes.append(option)

        if not executable_quotes:
            return False

        return all(
            (_coerce_optional_int(option.get('volume')) or 0) < self.MIN_VOLUME
            and (_coerce_optional_int(option.get('openInterest', option.get('open_interest'))) or 0) < self.MIN_OPEN_INTEREST
            for option in executable_quotes
        )

    @staticmethod
    def _has_executable_quote(option: Dict[str, Any]) -> bool:
        quality = assess_ibkr_quote(option or {})
        blocking_warnings = {
            'estimated_bid_ask', 'invalid_quote_value', 'stale_quote',
            'invalid_quote_age', 'invalid_quote_timestamp',
            'delayed_or_frozen_market_data', 'outside_rth',
            'non_executable_quote_condition', 'one_sided_or_missing_quote',
            'crossed_market', 'quote_size_unavailable', 'quote_freshness_unknown',
        }
        warnings = set(quality.get('warnings') or [])
        return (
            quality.get('quote_freshness') in {'fresh', 'observed_recent'}
            and quality.get('bid_ask_estimated') is False
            and not warnings.intersection(blocking_warnings)
        )

    def _passes_liquidity_hard_gate(
        self,
        option: Dict[str, Any],
        allow_quote_only_low_liquidity: bool = False,
    ) -> tuple[bool, str]:
        """Reject quotes that are visible but still not practically tradable."""
        volume = _coerce_optional_int(option.get('volume')) or 0
        open_interest = _coerce_optional_int(option.get('openInterest', option.get('open_interest'))) or 0
        bid = _coerce_optional_float(option.get('bid')) or 0.0
        ask = _coerce_optional_float(option.get('ask')) or 0.0
        if not self._has_executable_quote(option):
            return False, 'quote is missing a fresh, sized, uncrossed executable bid/ask'
        has_two_sided_quote = bid > 0 and ask >= bid

        if volume < self.MIN_VOLUME and open_interest < self.MIN_OPEN_INTEREST:
            # Snapshot/frozen chains can still be ranked heuristically when the
            # whole selected chain lacks live liquidity fields but still carries
            # executable quotes.
            if not allow_quote_only_low_liquidity:
                return False, (
                    f'volume {volume} and open interest {open_interest} are both below '
                    f'minimum thresholds ({self.MIN_VOLUME}/{self.MIN_OPEN_INTEREST})'
                )

        if has_two_sided_quote:
            mid_price = (bid + ask) / 2.0
            if mid_price > 0:
                spread_pct = ((ask - bid) / mid_price) * 100.0
                if spread_pct > self.HARD_GATE_MAX_BID_ASK_SPREAD_PCT:
                    return False, (
                        f'bid/ask spread {spread_pct:.2f}% exceeds hard gate '
                        f'{self.HARD_GATE_MAX_BID_ASK_SPREAD_PCT:.2f}%'
                    )

        return True, ''

    def _get_iv_calculator(self):
        """延遲初始化 IV 計算器"""
        if self._iv_calculator is None:
            from calculation_layer.module17_implied_volatility import ImpliedVolatilityCalculator
            self._iv_calculator = ImpliedVolatilityCalculator()
        return self._iv_calculator

    def _get_greeks_calculator(self):
        """延遲初始化 Greeks 計算器"""
        if self._greeks_calculator is None:
            from calculation_layer.module16_greeks import GreeksCalculator
            self._greeks_calculator = GreeksCalculator()
        return self._greeks_calculator

    def _get_short_option_analyzer(self):
        """Lazy-load Module 29 assignment-risk analyzer for short strategies."""
        if self._short_option_analyzer is None:
            from calculation_layer.module29_short_option_analysis import ShortOptionAnalyzer
            self._short_option_analyzer = ShortOptionAnalyzer()
        return self._short_option_analyzer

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

    def _cached_greeks(
        self,
        ticker: str,
        stock_price: float,
        strike: float,
        rate: float,
        time: float,
        vol: float,
        option_type: str,
        dividend_yield: float = 0.0,
        discrete_dividends: Optional[List[tuple]] = None,
        borrow_rate: float = 0.0,
        is_american: bool = True,
    ) -> tuple:
        """
        緩存 Greeks 計算結果（使用 LRU cache，含離散股息、借券費率與美式/歐式旗標）
        """
        # 四捨五入參數以提高緩存命中率
        stock_price_rounded = round(stock_price, 2)
        strike_rounded = round(strike, 2)
        rate_rounded = round(rate, 4)
        time_rounded = round(max(time, 1e-8), 10) if time > 0 else 0.0
        vol_rounded = round(vol, 4)
        dividend_yield_rounded = round(dividend_yield, 4)
        borrow_rate_rounded = round(float(borrow_rate or 0.0), 4)
        divs_key = tuple(
            (round(float(t_d), 6), round(float(amt), 4))
            for t_d, amt in (discrete_dividends or ())
        )

        # 檢查緩存（通過 LRU cache 的 cache_info）
        cache_info_before = _calculate_greeks_cached.cache_info()

        # 調用 LRU 緩存函數（包含 ticker 參數以避免跨股票緩存碰撞）
        result = _calculate_greeks_cached(
            ticker,
            stock_price_rounded,
            strike_rounded,
            rate_rounded,
            time_rounded,
            vol_rounded,
            option_type,
            dividend_yield_rounded,
            divs_key,
            borrow_rate_rounded,
            bool(is_american),
        )

        # 更新緩存統計
        cache_info_after = _calculate_greeks_cached.cache_info()

        if cache_info_after.hits > cache_info_before.hits:
            self._cache_hits += 1
            logger.debug(f"  緩存命中 (命中率: {self._get_cache_hit_rate():.1f}%)")
        else:
            self._cache_misses += 1

        return result

    def _get_cache_hit_rate(self) -> float:
        """計算緩存命中率"""
        total = self._cache_hits + self._cache_misses
        if total == 0:
            return 0.0
        return (self._cache_hits / total) * 100

    def get_cache_stats(self) -> Dict[str, int]:
        """
        獲取緩存統計信息（包含 LRU cache 信息）

        返回:
            {
                'hits': int,  # 本實例的緩存命中次數
                'misses': int,  # 本實例的緩存未命中次數
                'hit_rate': float,  # 本實例的緩存命中率（%）
                'lru_hits': int,  # LRU cache 總命中次數
                'lru_misses': int,  # LRU cache 總未命中次數
                'lru_size': int,  # LRU cache 當前大小
                'lru_maxsize': int  # LRU cache 最大容量
            }
        """
        # 獲取 LRU cache 統計
        cache_info = _calculate_greeks_cached.cache_info()

        return {
            'hits': self._cache_hits,
            'misses': self._cache_misses,
            'hit_rate': self._get_cache_hit_rate(),
            'lru_hits': cache_info.hits,
            'lru_misses': cache_info.misses,
            'lru_size': cache_info.currsize,
            'lru_maxsize': cache_info.maxsize
        }

    def _normalize_iv_decimal(self, raw_iv: Any) -> Optional[float]:
        iv_value = _coerce_optional_float(raw_iv)
        return iv_value if iv_value is not None and 0 < iv_value <= 5.0 else None

    def _normalize_iv_percent(self, raw_iv: Any) -> Optional[float]:
        iv_value = _coerce_optional_float(raw_iv)
        if iv_value is None or iv_value <= 0:
            return None
        return percent_field_to_decimal(iv_value)

    def _normalize_greeks(
        self,
        theta: float,
        vega: float,
        source: str = 'IBKR',
        *,
        theta_day_count_basis: Optional[str] = None,
    ) -> tuple[float, float]:
        """Return calendar-day theta and vega per volatility point.

        IBKR's day basis must be explicitly verified by the caller; the
        provider name alone cannot establish a 252- or 365-day convention.
        ``BS`` accepts analytic annual theta and vega per decimal volatility.
        """
        if source == 'BS':
            return theta / 365.0, vega / 100.0
        if theta_day_count_basis == '365 calendar days':
            return theta, vega
        if theta_day_count_basis == '252 trading days':
            return theta * 252.0 / 365.0, vega
        raise ValueError('Theta day-count basis must be explicitly verified')


    def _get_corrected_iv(
        self,
        option: Dict,
        current_price: float,
        strike: float,
        option_type: str,
        time_to_expiration: float,
        risk_free_rate: float = 0.045,
        dividend_yield: float = 0.0,
        discrete_dividends: Optional[List[tuple]] = None,
        option_style: str = 'european',
        borrow_rate: float = 0.0,
    ) -> tuple:
        """
        獲取校正後的 IV

        策略優先級:
        1. 已標明來源及單位的合約 IV
        2. Module 17 從市場價格反推並驗證收斂
        3. 缺數據或反推未收斂時回傳 None 及原因

        參數:
            option: 期權數據字典
            current_price: 當前股價
            strike: 行使價
            option_type: 期權類型 ('call' 或 'put')
            time_to_expiration: 到期時間（年）
            risk_free_rate: 無風險利率

        返回:
            tuple: (iv: Optional[float], source_or_reason: str)
                - iv: 小數形式的 IV（如 0.35 表示 35%）
                - source_or_reason: IV 來源或缺失原因

        Requirements: 1.1, 1.2, 1.3, 1.6
        """
        # 策略 0: 優先使用 IBKR IV（避免不必要的 module17 計算）
        # Check both 'implied_volatility' (snake_case) and 'impliedVolatility' (camelCase) for compatibility
        def _explicit_iv_source() -> str:
            """Resolve IV provenance without treating every numeric IV as IBKR."""
            raw_source = (
                option.get('iv_source_effective')
                or option.get('iv_source')
                or option.get('iv_source_raw')
                or option.get('greeks_source_effective')
                or option.get('greeks_source')
            )
            source_text = str(raw_source or '').strip().lower()
            if source_text.startswith('ibkr'):
                return 'ibkr'
            if 'yahoo' in source_text or 'yfinance' in source_text:
                return 'yahoo'
            if 'module17' in source_text:
                return 'module17'
            if source_text in {'local_calculator_fallback', 'self_calculated', 'default'}:
                return source_text
            data_source = str(
                option.get('data_source') or option.get('option_chain_source') or ''
            ).lower()
            if 'yahoo' in data_source or 'yfinance' in data_source:
                return 'yahoo'
            if data_source.startswith('ibkr'):
                return 'ibkr'
            return 'unknown'

        direct_iv_source = _explicit_iv_source()
        if direct_iv_source != 'default' and option.get('iv_converged') is not False:
            iv_decimal = self._normalize_iv_decimal(option.get('implied_volatility_decimal'))
            if iv_decimal is None:
                iv_decimal = self._normalize_iv_percent(option.get('implied_volatility_percent'))
            if iv_decimal is None:
                iv_decimal = decimal_vol(option.get('implied_volatility') or option.get('impliedVolatility'))
            if iv_decimal is not None:
                return iv_decimal, direct_iv_source

        # 獲取市場價格 (Fix 11: 優先使用 IBKR markPrice)
        market_price = option.get('lastPrice', 0) or 0
        if market_price <= 0:
            # 優先使用 IBKR Tick 232 Mark Price
            mark_price = option.get('markPrice') or option.get('mark_price')
            if mark_price and mark_price > 0:
                market_price = mark_price
            else:
                bid = option.get('bid', 0) or 0
                ask = option.get('ask', 0) or 0
                market_price = (bid + ask) / 2 if (bid + ask) > 0 else 0

        # 策略 1: 使用 Module 17 從市場價格反推 IV
        missing_reason = 'missing_option_iv'
        if market_price > 0 and time_to_expiration > 0:
            missing_reason = 'iv_inversion_not_converged'
            try:
                iv_calculator = self._get_iv_calculator()
                iv_result = iv_calculator.calculate_implied_volatility(
                    market_price=market_price,
                    stock_price=current_price,
                    strike_price=strike,
                    risk_free_rate=risk_free_rate,
                    time_to_expiration=time_to_expiration,
                    option_type=option_type,
                    dividend_yield=dividend_yield,
                    discrete_dividends=discrete_dividends,
                    option_style=option_style,
                    borrow_rate=float(borrow_rate or 0.0),
                )

                corrected_iv = self._normalize_iv_decimal(iv_result.implied_volatility) if iv_result.converged else None
                if corrected_iv is not None:
                    logger.debug(f"  使用 Module 17 計算 IV: {corrected_iv:.4f} (收斂)")
                    return (corrected_iv, 'module17')
            except Exception as e:
                missing_reason = 'iv_inversion_failed'
                logger.debug("  Module 17 IV inversion failed: %s", e)
        return None, missing_reason
    def _work_for_chain(self, option_chain, current_price, calendar_dte) -> dict:
        # Cache one chain by content, including any in-place quote updates.
        signature = (
            current_price, calendar_dte,
            json.dumps({key: option_chain.get(key, []) for key in ('calls', 'puts')}, sort_keys=True, default=str),
        )
        if self._chain_work[0] != signature:
            self._chain_work = (signature, {})
        return self._chain_work[1]

    def cached_chain_diagnostics(self, option_chain, current_price, time_to_expiration_years) -> dict:
        """Return computed chain diagnostics when the caller has that snapshot."""
        work = self._work_for_chain(option_chain, current_price, float(time_to_expiration_years) * 365.0)
        return {
            key: copy.deepcopy(work[key]) for key in ('unusual_activity_result', 'advanced_metrics')
            if key in work
        }

    def analyze_strikes(
        self,
        ticker: str,
        current_price: float,
        option_chain: Dict[str, Any],
        strategy_type: str,
        days_to_expiration: int = 30,
        iv_rank: Optional[float] = None,
        target_price: Optional[float] = None,
        support_resistance_data: Optional[Dict] = None,
        enable_max_profit_analysis: bool = False,
        risk_free_rate: float = 0.045,
        dividend_yield: float = 0.0,
        discrete_dividends: Optional[List[tuple]] = None,
        option_style: str = 'american',
        underlying_type: str = 'equity',
        ex_dividend_date: Optional[str] = None,
        valuation_date: Optional[str] = None,
        earnings_date: Optional[str] = None,
        volatility_forecast: Optional[Dict[str, Any]] = None,
        volatility_surface: Optional[Dict[str, Any]] = None,
        time_to_expiration_years: Optional[float] = None,
        probability_direction_bias: str = 'neutral',
        probability_direction_strength: Optional[float] = None,
        borrow_rate: float = 0.0,
    ) -> Dict[str, Any]:
        """Analyze strikes and compute composite scores."""
        try:
            if time_to_expiration_years is None:
                time_to_expiration_years = (
                    float(days_to_expiration) / 365.0 if days_to_expiration > 0 else 0.0
                )
            if not math.isfinite(float(time_to_expiration_years)) or time_to_expiration_years <= 0:
                return self._create_empty_result("contract_expired_or_market_closed")

            pricing_days_to_expiration = float(time_to_expiration_years) * 365.0
            logger.info("Starting optimal strike analysis...")
            logger.info(f"  Current price: ${current_price:.2f}")
            logger.info(f"  Strategy type: {strategy_type}")
            logger.info(f"  Days to expiration: {days_to_expiration}")
            if iv_rank is None:
                logger.info("  IV Rank: N/A, using neutral IV score fallback")
            else:
                logger.info(f"  IV Rank: {iv_rank:.1f}")

            # A support/resistance level is a scenario boundary derived from
            # volatility, not an expected terminal-price forecast. Keep it for
            # the strategy's scenario/risk-reward score, but do not feed it to
            # the probability and expected-value engine as directional drift.
            expected_value_target_price = target_price
            if target_price is None and support_resistance_data:
                if strategy_type in ['long_call', 'short_put']:
                    target_price = support_resistance_data.get('resistance_level')
                    if target_price:
                        logger.info(f"  Using resistance as target price: ${target_price:.2f}")
                elif strategy_type in ['long_put', 'short_call']:
                    target_price = support_resistance_data.get('support_level')
                    if target_price:
                        logger.info(f"  Using support as target price: ${target_price:.2f}")

            if strategy_type in ['long_call', 'short_call']:
                option_type = 'call'
                options_data = option_chain.get('calls', [])
            else:
                option_type = 'put'
                options_data = option_chain.get('puts', [])

            if not options_data:
                return self._create_empty_result("期權鏈數據為空")

            chain_work = self._work_for_chain(option_chain, current_price, pricing_days_to_expiration)
            # --- 異動偵測 (Module 30) ---
            # Cache once per option chain so all 4 strategies share one UOA pass.
            if 'unusual_activity' not in chain_work:
                signals = {}
                bonus_allowed = False
                try:
                    uoa_analyzer = self._get_uoa_analyzer()
                    if uoa_analyzer:
                        calls_df = pd.DataFrame(option_chain.get('calls', []))
                        puts_df = pd.DataFrame(option_chain.get('puts', []))
                        uoa_results = uoa_analyzer.analyze_chain(calls_df, puts_df)
                        chain_work['unusual_activity_result'] = uoa_results
                        bonus_allowed = bool(uoa_results.get('oi_signal_bonus_allowed'))
                        for right, side in (('call', 'calls'), ('put', 'puts')):
                            for signal in uoa_results.get(side, []):
                                signals.setdefault((signal.strike, right), []).append(signal)
                except Exception as exc:
                    logger.warning(f"! 異動偵測失敗: {exc}")
                chain_work['unusual_activity'] = signals
                chain_work['uoa_bonus_allowed'] = bonus_allowed
            uoa_signals = chain_work.get('unusual_activity') or {}
            uoa_bonus_allowed = bool(chain_work.get('uoa_bonus_allowed'))

            if 'surface' not in chain_work:
                surface = self._build_surface_from_option_chain(
                    option_chain, current_price, pricing_days_to_expiration,
                )
                summary = (
                    surface.describe(current_stock_price=current_price, dte=pricing_days_to_expiration)
                    if surface is not None else {
                        'status': 'unavailable', 'fit_mode': 'unavailable', 'data_points': 0,
                        'unique_dtes': 0, 'unique_moneyness_points': 0,
                    }
                )
                chain_work['surface'] = surface, summary
            surface_model, surface_summary = chain_work['surface']

            pricing_signature = (
                risk_free_rate,
                dividend_yield,
                round(float(borrow_rate or 0.0), 6),
                tuple(tuple(cash_flow) for cash_flow in (discrete_dividends or ())),
                option_style,
            )
            strike_input_key = (
                ticker, strategy_type, days_to_expiration, iv_rank, target_price,
                pricing_signature, underlying_type, ex_dividend_date, valuation_date or datetime.now().date(),
            )
            strike_work = chain_work.setdefault('strike_analyses', {})
            if strike_input_key in strike_work:
                analyzed_strikes, unavailable_iv, atm_iv, atm_strike, strike_range = copy.deepcopy(strike_work[strike_input_key])
            else:
                iv_by_contract = chain_work.setdefault('implied_volatilities', {}).setdefault(pricing_signature, {})
                # 新邏輯：從 ATM 行使價向上和向下各取最多 20 個行使價
                # 0. 先過濾無效 strike（None / NaN / <= 0）避免排序崩潰
                valid_options_data = [
                    opt for opt in options_data
                    if isinstance(opt, dict) and (_coerce_optional_float(opt.get('strike')) or 0.0) > 0.0
                ]
                # 1. 先按行使價排序所有期權
                sorted_options = sorted(valid_options_data, key=lambda x: float(x['strike']))

                # 2. 找到最接近 ATM 的行使價索引
                atm_index = 0
                min_distance = float('inf')
                for i, opt in enumerate(sorted_options):
                    strike = float(opt['strike'])
                    distance = abs(strike - current_price)
                    if distance < min_distance:
                        min_distance = distance
                        atm_index = i

                # 3. 從 ATM 向下取最多 20 個（價內 for call，價外 for put）
                lower_options = sorted_options[max(0, atm_index - self.MAX_STRIKES_EACH_SIDE):atm_index]

                # 4. 從 ATM 向上取最多 20 個（價外 for call，價內 for put）
                upper_options = sorted_options[atm_index:min(len(sorted_options), atm_index + self.MAX_STRIKES_EACH_SIDE + 1)]

                # 5. 合併選中的行使價
                selected_options = lower_options + upper_options

                # 計算實際選取的範圍
                if selected_options:
                    min_strike = min(float(opt['strike']) for opt in selected_options)
                    max_strike = max(float(opt['strike']) for opt in selected_options)
                else:
                    min_strike = current_price * 0.8
                    max_strike = current_price * 1.2

                logger.info(f"  行使價選取: ATM 上下各最多 {self.MAX_STRIKES_EACH_SIDE} 個")
                logger.info(f"  實際選取範圍: ${min_strike:.2f} - ${max_strike:.2f}")
                logger.info(f"  選取數量: {len(selected_options)} 個")

                # 第一輪：收集所有符合條件的行使價並計算 ATM IV
                quote_only_snapshot_mode = self._chain_is_quote_only_snapshot(selected_options)
                analyzed_strikes = []
                unavailable_iv = []
                atm_iv = None
                atm_strike = None
                min_atm_distance = float('inf')

                # 批處理配置（用於內存優化）
                batch_size = 20  # 每批處理 20 個行使價
                total_options = len(selected_options)

                logger.info(f"  開始批處理分析: 總共 {total_options} 個行使價，每批 {batch_size} 個")

                # W-05 & R2-H04: Build strike -> corresponding Put price lookup safely (supports DataFrame or list)
                _put_mid_by_strike: Dict[float, float] = {}
                _puts_obj = option_chain.get('puts')
                _puts_rows = (
                    _puts_obj.to_dict('records')
                    if isinstance(_puts_obj, pd.DataFrame)
                    else (list(_puts_obj) if _puts_obj else [])
                )
                for _prow in _puts_rows:
                    if not isinstance(_prow, dict):
                        continue
                    _pk = _coerce_optional_float(_prow.get('strike'))
                    _pbid = _coerce_optional_float(_prow.get('bid'))
                    _pask = _coerce_optional_float(_prow.get('ask'))
                    _pmark = _coerce_optional_float(_prow.get('markPrice', _prow.get('mark_price')))
                    _ppx = (
                        ((_pbid + _pask) / 2.0)
                        if (_pbid is not None and _pask is not None and _pask >= _pbid and _pbid > 0)
                        else (_pbid if _pbid and _pbid > 0 else _pmark)
                    )
                    if _pk is not None and _ppx is not None and _ppx > 0:
                        _put_mid_by_strike[round(float(_pk), 4)] = float(_ppx)

                for batch_start in range(0, total_options, batch_size):
                    batch_end = min(batch_start + batch_size, total_options)
                    batch_options = selected_options[batch_start:batch_end]

                    logger.info(f"  處理批次 {batch_start//batch_size + 1}/{(total_options + batch_size - 1)//batch_size}: 行使價 {batch_start+1}-{batch_end}")

                    for option in batch_options:
                        strike = option.get('strike', 0)

                        passes_hard_gate, hard_gate_reason = self._passes_liquidity_hard_gate(
                            option,
                            allow_quote_only_low_liquidity=quote_only_snapshot_mode,
                        )
                        if not passes_hard_gate:
                            logger.debug(
                                "  Skip strike %.2f due to liquidity hard gate: %s",
                                float(strike or 0),
                                hard_gate_reason,
                            )
                            continue

                        # 創建分析對象
                        analysis = self._analyze_single_strike(
                            ticker, option, option_type, current_price, strategy_type,
                            days_to_expiration, iv_rank, target_price,
                            risk_free_rate, dividend_yield, discrete_dividends,
                            uoa_signals.get((strike, option_type), []),  # 傳入對應的異動信號
                            option_style=option_style,
                            underlying_type=underlying_type,
                            ex_dividend_date=ex_dividend_date,
                            valuation_date=valuation_date,
                            time_to_expiration_years=time_to_expiration_years,
                            unavailable_iv=unavailable_iv, iv_by_contract=iv_by_contract,
                            uoa_bonus_allowed=uoa_bonus_allowed,
                            borrow_rate=borrow_rate,
                            corresponding_put_price=_put_mid_by_strike.get(round(float(strike or 0.0), 4)),
                        )

                        if analysis:
                            analyzed_strikes.append(analysis)

                            # 找到最接近 ATM 的行使價
                            distance = abs(strike - current_price)
                            if distance < min_atm_distance:
                                min_atm_distance = distance
                                atm_iv = analysis.iv
                                atm_strike = strike

                strike_range = {
                    'min': round(min_strike, 2), 'max': round(max_strike, 2),
                    'max_strikes_each_side': self.MAX_STRIKES_EACH_SIDE,
                    'total_selected': len(selected_options),
                }
                strike_work[strike_input_key] = copy.deepcopy(
                    (analyzed_strikes, unavailable_iv, atm_iv, atm_strike, strike_range)
                )

            if not analyzed_strikes:
                logger.warning("! 沒有符合條件的行使價")
                result = self._create_empty_result("沒有行使價符合報價、IV 及風險條件")
                result['unavailable_iv'] = unavailable_iv
                return result

            # 第二輪：計算 IV Skew（在評分之前）
            if atm_iv:
                logger.debug(f"  ATM IV: {atm_iv:.2f}% (行使價: ${atm_strike:.2f})")
                for analysis in analyzed_strikes:
                    analysis.iv_skew = analysis.iv - atm_iv

            # 第三輪：補上 Priority A3 結構欄位，並重新計算 IV 評分（現在 IV Skew 已經有值了）
            for analysis in analyzed_strikes:
                self._apply_priority_a3_context(
                    analysis,
                    current_price=current_price,
                    strategy_type=strategy_type,
                    days_to_expiration=days_to_expiration,
                    earnings_date=earnings_date,
                    valuation_date=valuation_date,
                    underlying_type=underlying_type,
                    time_to_expiration_years=time_to_expiration_years,
                    surface=surface_model,
                )
                analysis.iv_score = self._calculate_iv_score(analysis, strategy_type)
                self._apply_expected_value_overlay(
                    analysis,
                    current_price=current_price,
                    strategy_type=strategy_type,
                    days_to_expiration=days_to_expiration,
                    time_to_expiration_years=time_to_expiration_years,
                    target_price=expected_value_target_price,
                    probability_direction_bias=probability_direction_bias,
                    probability_direction_strength=probability_direction_strength,
                    volatility_forecast=volatility_forecast,
                    contract_multiplier=analysis.contract_multiplier,
                    risk_free_rate=float(risk_free_rate or 0.0),
                    dividend_yield=float(dividend_yield or 0.0),
                    borrow_rate=float(borrow_rate or 0.0),
                )

            # 計算綜合評分
            for analysis in analyzed_strikes:
                analysis.composite_score = self.calculate_composite_score(analysis, strategy_type)

            # 排序並獲取推薦
            analyzed_strikes.sort(key=lambda x: x.composite_score, reverse=True)

            top_recommendations = [
                {
                    'rank': i + 1,
                    'strike': s.strike,
                    'expiration': s.expiration,
                    'contract_multiplier': s.contract_multiplier,
                    'contract_multiplier_status': s.contract_multiplier_status,
                    'contract_identity': s.contract_identity,
                    'composite_score': round(s.composite_score, 2),
                    'liquidity_score': round(s.liquidity_score, 2),
                    'greeks_score': round(s.greeks_score, 2),
                    'iv_score': round(s.iv_score, 2),
                    'risk_reward_score': round(s.risk_reward_score, 2) if s.risk_reward_score is not None else None,
                    'expected_gain_per_share': s.expected_gain_per_share,
                    'expected_loss_per_share': s.expected_loss_per_share,
                    'moneyness_bucket': s.moneyness_bucket,
                    'delta_band_fit': s.delta_band_fit,
                    'delta_band_fit_score': round(s.delta_band_fit_score, 2),
                    'expected_move_fit': s.expected_move_fit,
                    'expected_move_fit_score': round(s.expected_move_fit_score, 2),
                    'skew_context': s.skew_context,
                    'surface_context': s.surface_context,
                    'surface_fair_iv_percent': round(s.surface_fair_iv_percent, 2) if s.surface_fair_iv_percent is not None else None,
                    'surface_dislocation_percent_points': round(s.surface_dislocation_percent_points, 2) if s.surface_dislocation_percent_points is not None else None,
                    'assignment_risk_level': s.assignment_risk_level,
                    'assignment_risk_score': round(s.assignment_risk_score, 2),
                    'assignment_penalty': round(s.assignment_penalty, 2),
                    'event_risk_penalty': round(s.event_risk_penalty, 2),
                    'event_volatility_context': s.event_volatility_context,
                    'ex_dividend_risk': s.ex_dividend_risk,
                    'deep_itm_early_exercise_risk': s.deep_itm_early_exercise_risk,
                    'carry_vs_exercise_note': s.carry_vs_exercise_note,
                    'assignment_risk': s.assignment_risk,
                    'delta': round(s.delta, 4),
                    'gamma': round(s.gamma, 4),
                    'theta': round(s.theta, 4),
                    'vega': round(s.vega, 4),
                    'theta_unit': s.theta_unit,
                    'theta_day_count_basis': s.theta_day_count_basis,
                    'vega_unit': s.vega_unit,
                    'theta_source': s.theta_source,
                    'greek_unit_warnings': s.greek_unit_warnings,
                    'premium_greeks': s.premium_greeks,
                    'volume': s.volume,
                    'open_interest': s.open_interest,
                    'unusual_activity_score': round(s.unusual_activity_score, 2),
                    'unusual_activity_signals': list(s.unusual_activity_signals),
                    'bonus_score': round(s.bonus_score, 2),
                    'raw_volume': s.raw_volume,
                    'raw_open_interest': s.raw_open_interest,
                    'raw_delta': s.raw_delta,
                    'raw_gamma': s.raw_gamma,
                    'raw_theta': s.raw_theta,
                    'raw_vega': s.raw_vega,
                    'data_missing_fields': s.data_missing_fields,
                    'iv': round(s.iv, 2),
                    'iv_skew': round(s.iv_skew, 2),
                    'bid_ask_spread_pct': round(s.bid_ask_spread_pct, 2),
                    'win_probability': round(s.win_probability, 4) if s.win_probability is not None else None,
                    'delta_probability_proxy': round(s.delta_probability_proxy, 4) if s.delta_probability_proxy is not None else None,
                    'probability_of_touch_strike': s.probability_of_touch_strike,
                    'probability_calibrated': s.probability_calibrated,
                    'probability_entry_basis': s.probability_entry_basis,
                    'probability_definition': (
                        'uncalibrated model probability of positive contractual P/L at expiry after '
                        'the entry premium; not a historical win rate'
                    ),
                    'touch_probability_definition': (
                        'uncalibrated path estimate that the underlying reaches the strike before expiry; '
                        'not the probability of profit'
                    ),
                    'probability_input_basis': (
                        'Module 22 expected-value overlay using this contract entry quote, the shared market '
                        'direction and confidence input, and forecast volatility when available'
                    ),
                    'probability_direction_bias': self._normalize_direction_bias(probability_direction_bias),
                    'probability_direction_strength': self._normalize_direction_strength(
                        probability_direction_strength
                    ),
                    'expected_return': round(s.expected_return, 2) if s.expected_return is not None else None,
                    'theta_adjusted_return': round(s.theta_adjusted_return, 2) if s.theta_adjusted_return is not None else None,
                    'theta_adjustment_applied': s.theta_adjustment_applied,
                    'theta_adjustment_note': s.theta_adjustment_note,
                    'win_probability_method': s.win_probability_method,
                    'safety_probability_method': s.safety_probability_method,
                    'expected_return_method': s.expected_return_method,
                    'heuristic_notes': s.heuristic_notes,
                    'safety_probability': round(s.safety_probability, 4),  # Requirements 2.5
                    'expected_value_score': round(s.expected_value_score, 2),
                    'expected_value_per_contract': round(s.expected_value_per_contract, 2),
                    'expected_return_ratio': round(s.expected_return_ratio, 4),
                    'probability_of_profit': round(s.probability_of_profit, 4) if s.probability_of_profit is not None else None,
                    'expected_value_model': (
                        s.expected_value_payload.get('model_name') if isinstance(s.expected_value_payload, dict) else None
                    ),
                    'expected_value_model_version': (
                        s.expected_value_payload.get('model_version') if isinstance(s.expected_value_payload, dict) else None
                    ),
                    'breakeven_probability': (
                        s.expected_value_payload.get('breakeven_probability') if isinstance(s.expected_value_payload, dict) else None
                    ),
                    'payoff_p05_per_contract': (
                        s.expected_value_payload.get('payoff_p05_per_contract') if isinstance(s.expected_value_payload, dict) else None
                    ),
                    'payoff_p50_per_contract': (
                        s.expected_value_payload.get('payoff_p50_per_contract') if isinstance(s.expected_value_payload, dict) else None
                    ),
                    'payoff_p95_per_contract': (
                        s.expected_value_payload.get('payoff_p95_per_contract') if isinstance(s.expected_value_payload, dict) else None
                    ),
                    'event_volatility_adjustment_per_contract': (
                        s.expected_value_payload.get('event_volatility_adjustment_per_contract') if isinstance(s.expected_value_payload, dict) else None
                    ),
                    'surface_dislocation_adjustment_per_contract': (
                        s.expected_value_payload.get('surface_dislocation_adjustment_per_contract') if isinstance(s.expected_value_payload, dict) else None
                    ),
                    'variance_premium_adjustment_per_contract': (
                        s.expected_value_payload.get('variance_premium_adjustment_per_contract') if isinstance(s.expected_value_payload, dict) else None
                    ),
                    'expected_value_regime_context': (
                        s.expected_value_payload.get('regime_context') if isinstance(s.expected_value_payload, dict) else {}
                    ),
                    'volatility_forecast': s.volatility_forecast,
                    'reason': self._generate_recommendation_reason(s, strategy_type)
                }
                for i, s in enumerate(analyzed_strikes[:3])
            ]

            best_strike = analyzed_strikes[0].strike if analyzed_strikes else 0
            expiration_values = sorted({
                str(item.get('expiration') or item.get('expiration_date')).strip()
                for item in options_data
                if isinstance(item, dict)
                and (item.get('expiration') or item.get('expiration_date'))
            })
            selected_expiration = expiration_values[0] if len(expiration_values) == 1 else None

            if 'parity' not in chain_work:
                chain_work['parity'] = self._validate_parity_for_atm(
                    option_chain=option_chain, current_price=current_price,
                    time_to_expiration=float(time_to_expiration_years),
                    risk_free_rate=risk_free_rate,
                    dividend_yield=dividend_yield,
                    is_american=(str(option_style or 'american').lower() == 'american'),
                    discrete_dividends=discrete_dividends,
                )
            parity_validation = chain_work['parity']
            if parity_validation is not None:
                for analysis in analyzed_strikes:
                    analysis.parity_valid = parity_validation['valid']
                    analysis.parity_deviation_pct = parity_validation['deviation_pct']

            if 'smile' not in chain_work:
                chain_work['smile'] = self._analyze_volatility_smile(
                    option_chain=option_chain, current_price=current_price,
                    time_to_expiration=float(time_to_expiration_years),
                    risk_free_rate=risk_free_rate,
                )

            if 'advanced_metrics' not in chain_work:
                advanced_metrics = None
                try:
                    analyzer = self._get_advanced_metrics_analyzer()
                    if analyzer:
                        calls = pd.DataFrame(option_chain.get('calls', []))
                        puts = pd.DataFrame(option_chain.get('puts', []))
                        if not calls.empty and not puts.empty:
                            advanced_metrics = analyzer.calculate_metrics(calls, puts, current_price)
                    chain_work['advanced_metrics'] = advanced_metrics.to_dict() if advanced_metrics else None
                except Exception as exc:
                    logger.warning("Advanced metrics calculation failed: %s", exc)

            result = {
                'analyzed_strikes': [
                    {
                        **s.to_dict(),
                        'probability_direction_bias': self._normalize_direction_bias(
                            probability_direction_bias
                        ),
                        'probability_direction_strength': self._normalize_direction_strength(
                            probability_direction_strength
                        ),
                    }
                    for s in analyzed_strikes
                ],
                'top_recommendations': top_recommendations,
                'unavailable_iv': unavailable_iv,
                'best_strike': best_strike,
                'total_analyzed': len(analyzed_strikes),
                'analysis_mode': 'heuristic_ranking',
                'probability_model': 'uncalibrated_contractual_model_pop',
                'probability_direction_bias': self._normalize_direction_bias(probability_direction_bias),
                'probability_direction_strength': self._normalize_direction_strength(
                    probability_direction_strength
                ),
                'probability_definition': (
                    'win_probability/probability_of_profit is the uncalibrated model probability of '
                    'positive contractual P/L at expiration after the entry premium; it is not a calibrated '
                    'historical win rate'
                ),
                'touch_probability_definition': (
                    'probability_of_touch_strike is an uncalibrated path estimate that the underlying reaches '
                    'the strike at any time through expiration; it is not the probability of profit'
                ),
                'probability_input_basis': (
                    'Module 22 uses the contract entry quote, shared market direction/confidence, and '
                    'forecast-volatility inputs; the direction fields are recorded explicitly'
                ),
                'probability_comparison_note': (
                    'Module 22 and option_candidate_comparison use the same market direction in the main '
                    'pipeline. POP may still differ because forecast volatility, contract IV, entry premium, '
                    'and model implementation can differ. Neither value is a calibrated historical win rate.'
                ),
                'expected_return_model': (
                    'scenario_expiry_payoff' if strategy_type.startswith('short') else 'single_target_proxy'
                ),
                'ranking_notes': [
                    'Module 22 ranks strikes heuristically; it is not a canonical pricing proof.',
                    'Win probability is the uncalibrated contractual model POP; delta_probability_proxy is an internal ranking screen, not a win rate.',
                    'The probability overlay uses the shared market direction; option delta does not set forecast direction or confidence.',
                    'Expected return is a single-target scenario used for relative ranking only.',
                    'Expected value overlay uses a small scenario-tree model and is informational unless explicitly promoted in ranking.',
                    'Expected-move fit uses a one-sigma IV heuristic rather than a calibrated path model.',
                    'Event risk penalty uses earnings-date proximity when a forward earnings date is available.',
                ],
                'expected_value_model': 'ensemble_expected_value',
                'volatility_forecast': volatility_forecast,
                'volatility_surface': copy.deepcopy(surface_summary),
                'strategy_type': strategy_type,
                'expiration': selected_expiration,
                'expiration_values': expiration_values,
                'current_price': current_price,
                'strike_range': strike_range,
                'atm_info': {
                    'strike': atm_strike,
                    'iv': atm_iv
                },
                'analysis_summary': self._generate_summary(analyzed_strikes[0], strategy_type) if analyzed_strikes else "無推薦",
                'calculation_date': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                'parity_validation': copy.deepcopy(parity_validation),
                'volatility_smile': copy.deepcopy(chain_work['smile']),
                'advanced_metrics': copy.deepcopy(chain_work.get('advanced_metrics'))  # 新增字段
            }

            logger.info(f"* 最佳行使價分析完成")
            logger.info(f"  分析了 {len(analyzed_strikes)} 個行使價")
            logger.info(f"  最佳行使價: ${best_strike:.2f}")

            # 輸出緩存統計
            cache_stats = self.get_cache_stats()
            logger.info(f"  緩存統計: 命中 {cache_stats['hits']}, 未命中 {cache_stats['misses']}, 命中率 {cache_stats['hit_rate']:.1f}%")

            return result

        except Exception as e:
            logger.error(f"x 最佳行使價分析失敗: {e}")
            return self._create_empty_result(str(e))


    def _filter_short_call(self, strike: float, current_price: float, delta: float) -> tuple:
        """
        Short Call 對稱安全過濾（避免 ITM 或高 Delta 裸賣 Call 進入排名；
        允許 <=0.45 Delta 之 OTM 合約相容既有覆蓋買權診斷測試）
        """
        try:
            if strike <= current_price:
                reason = f"ITM Call: ${strike:.2f} <= ${current_price:.2f}"
                logger.debug(f"  跳過 {reason}")
                return (False, reason)
            abs_delta = abs(delta)
            if abs_delta > 0.45:
                reason = f"高 Delta: |Δ|={abs_delta:.2f} > 0.45"
                logger.debug(f"  跳過 {reason}")
                return (False, reason)
            distance_pct = (strike - current_price) / current_price
            if distance_pct < 0.03:
                reason = f"距離過近: {distance_pct*100:.1f}% < 3%"
                logger.debug(f"  跳過 {reason}")
                return (False, reason)
            return (True, "")
        except Exception as e:
            logger.warning(f"! Short Call 過濾錯誤: {e}")
            return (False, f"過濾錯誤: {e}")

    def _filter_short_put(self, strike: float, current_price: float, delta: float) -> tuple:
        """
        Short Put 安全過濾

        過濾條件:
        1. ITM Put（行使價 >= 當前股價）
        2. 高 Delta Put（|Delta| > 0.35）
        3. 距離過近的 Put（距離 < 3%）

        參數:
            strike: 行使價
            current_price: 當前股價
            delta: Delta 值（Put 的 Delta 是負數）

        返回:
            tuple: (是否通過過濾, 跳過原因)

        Requirements: 2.1, 2.2, 2.3, 2.4
        """
        try:
            # 過濾 ITM Put（行使價 >= 當前股價）
            # Requirements 2.1
            if strike >= current_price:
                reason = f"ITM Put: ${strike:.2f} >= ${current_price:.2f}"
                logger.debug(f"  跳過 {reason}")
                return (False, reason)

            # 過濾高 Delta Put（|Delta| > 0.35）
            # Requirements 2.2
            abs_delta = abs(delta)
            if abs_delta > 0.35:
                reason = f"高 Delta: |Δ|={abs_delta:.2f} > 0.35"
                logger.debug(f"  跳過 {reason}")
                return (False, reason)

            # 確保距離 >= 3%
            # Requirements 2.3
            distance_pct = (current_price - strike) / current_price
            if distance_pct < 0.03:
                reason = f"距離過近: {distance_pct*100:.1f}% < 3%"
                logger.debug(f"  跳過 {reason}")
                return (False, reason)

            return (True, "")
        except Exception as e:
            logger.error(f"Short Put ????: {e}")
            return (False, f"????: {e}")

    def _classify_moneyness_bucket(self, analysis: StrikeAnalysis, current_price: float) -> str:
        if current_price <= 0:
            return 'unknown'

        if analysis.option_type == 'call':
            intrinsic_value = current_price - analysis.strike
        else:
            intrinsic_value = analysis.strike - current_price

        intrinsic_pct = (intrinsic_value / current_price) * 100.0
        if intrinsic_pct >= 5.0:
            return 'deep_itm'
        if intrinsic_pct >= 1.0:
            return 'itm'
        if intrinsic_pct > -1.0:
            return 'atm'
        if intrinsic_pct > -5.0:
            return 'otm'
        return 'deep_otm'

    def _evaluate_delta_band_fit(self, analysis: StrikeAnalysis, strategy_type: str) -> tuple[str, float]:
        delta = abs(analysis.delta)
        if strategy_type in ['long_call', 'long_put']:
            if 0.45 <= delta <= 0.65:
                return ('ideal_band', 100.0)
            if 0.35 <= delta <= 0.75:
                return ('workable_band', 78.0)
            if 0.25 <= delta <= 0.85:
                return ('stretched_band', 50.0)
            return ('outside_band', 20.0)

        if 0.12 <= delta <= 0.28:
            return ('ideal_band', 100.0)
        if 0.08 <= delta <= 0.35:
            return ('workable_band', 76.0)
        if 0.05 <= delta <= 0.45:
            return ('stretched_band', 48.0)
        return ('outside_band', 20.0)

    def _evaluate_expected_move_fit(
        self,
        analysis: StrikeAnalysis,
        current_price: float,
        strategy_type: str,
        days_to_expiration: int,
        time_to_expiration_years: Optional[float] = None,
    ) -> tuple[str, float]:
        if current_price <= 0 or analysis.iv <= 0:
            return ('unknown', 50.0)

        if time_to_expiration_years is None:
            if days_to_expiration <= 0:
                return ('unknown', 50.0)
            time_to_expiration_years = days_to_expiration / 365.0
        if time_to_expiration_years <= 0:
            return ('unknown', 50.0)
        expected_move = current_price * max(analysis.iv / 100.0, 0.01) * math.sqrt(time_to_expiration_years)
        if expected_move <= 0:
            return ('unknown', 50.0)

        if strategy_type == 'long_call':
            required_move = max(0.0, analysis.breakeven - current_price)
            ratio = required_move / expected_move
            if ratio <= 0.60:
                return ('within_expected_move', 96.0)
            if ratio <= 1.00:
                return ('near_expected_move_limit', 82.0)
            if ratio <= 1.25:
                return ('slightly_beyond_expected_move', 62.0)
            if ratio <= 1.50:
                return ('far_beyond_expected_move', 38.0)
            return ('outside_expected_move', 20.0)

        if strategy_type == 'long_put':
            required_move = max(0.0, current_price - analysis.breakeven)
            ratio = required_move / expected_move
            if ratio <= 0.60:
                return ('within_expected_move', 96.0)
            if ratio <= 1.00:
                return ('near_expected_move_limit', 82.0)
            if ratio <= 1.25:
                return ('slightly_beyond_expected_move', 62.0)
            if ratio <= 1.50:
                return ('far_beyond_expected_move', 38.0)
            return ('outside_expected_move', 20.0)

        if strategy_type == 'short_put':
            buffer = max(0.0, current_price - analysis.strike)
        else:
            buffer = max(0.0, analysis.strike - current_price)
        ratio = buffer / expected_move

        if ratio < 0.60:
            return ('inside_expected_move_risk_zone', 20.0)
        if ratio < 0.90:
            return ('near_expected_move_boundary', 56.0)
        if ratio <= 1.40:
            return ('outside_expected_move', 86.0)
        if ratio <= 1.90:
            return ('far_outside_expected_move', 72.0)
        return ('too_far_outside_expected_move', 52.0)

    def _classify_skew_context(self, analysis: StrikeAnalysis, strategy_type: str) -> str:
        skew = analysis.iv_skew
        if strategy_type in ['long_call', 'long_put']:
            if skew <= -5.0:
                return 'favorable_discount_vs_atm'
            if skew <= -1.0:
                return 'mild_discount_vs_atm'
            if skew < 1.0:
                return 'near_atm_fair'
            if skew < 5.0:
                return 'mild_richness_vs_atm'
            return 'rich_vs_atm_headwind'

        if skew >= 5.0:
            return 'rich_premium_vs_atm'
        if skew >= 1.0:
            return 'mildly_rich_vs_atm'
        if skew > -1.0:
            return 'near_atm_fair'
        if skew > -5.0:
            return 'thin_premium_vs_atm'
        return 'discounted_premium_vs_atm'

    def _calculate_event_risk_penalty(
        self,
        analysis: StrikeAnalysis,
        strategy_type: str,
        days_to_expiration: int,
        earnings_date: Optional[str],
        valuation_date: Optional[str],
        underlying_type: str,
    ) -> float:
        event_context = build_event_volatility_context(
            earnings_date=earnings_date,
            valuation_date=valuation_date,
            days_to_expiration=days_to_expiration,
            current_iv=(float(analysis.iv) / 100.0) if analysis.iv is not None else None,
            underlying_type=underlying_type,
        )
        analysis.event_volatility_context = event_context

        if underlying_type != 'equity' or not earnings_date:
            return 0.0

        earnings_dt = parse_optional_date(earnings_date)
        valuation_dt = parse_optional_date(valuation_date) or datetime.now()
        if not earnings_dt:
            return 0.0

        event_days = (earnings_dt.date() - valuation_dt.date()).days
        if event_days < 0 or event_days > max(days_to_expiration, 0):
            return 0.0

        if event_days <= 3:
            base_penalty = 8.0
        elif event_days <= 7:
            base_penalty = 6.0
        elif event_days <= 14:
            base_penalty = 4.0
        else:
            base_penalty = 2.0

        delta = abs(analysis.delta)
        if strategy_type in ['short_call', 'short_put']:
            delta_factor = min(1.0, delta / 0.25) if delta > 0 else 0.4
            penalty = base_penalty * (0.6 + 0.4 * delta_factor)
        else:
            delta_factor = 1.0 - min(1.0, delta / 0.50)
            penalty = base_penalty * (0.2 + 0.3 * delta_factor)

        if event_context.get('passes_through_event'):
            crush_risk = str(event_context.get('vol_crush_risk') or '')
            if strategy_type in ['long_call', 'long_put']:
                if crush_risk == 'extreme':
                    penalty += 6.0
                elif crush_risk == 'high':
                    penalty += 4.0
                elif crush_risk == 'medium':
                    penalty += 2.5
                elif crush_risk == 'moderate':
                    penalty += 1.0
            else:
                if crush_risk == 'extreme':
                    penalty -= 1.0
                elif crush_risk == 'high':
                    penalty -= 0.5

        return round(max(0.0, penalty), 2)

    def _apply_priority_a3_context(
        self,
        analysis: StrikeAnalysis,
        current_price: float,
        strategy_type: str,
        days_to_expiration: int,
        earnings_date: Optional[str],
        valuation_date: Optional[str],
        underlying_type: str,
        time_to_expiration_years: Optional[float] = None,
        surface: Optional[VolatilitySurface] = None,
    ) -> None:
        analysis.moneyness_bucket = self._classify_moneyness_bucket(analysis, current_price)
        analysis.delta_band_fit, analysis.delta_band_fit_score = self._evaluate_delta_band_fit(
            analysis,
            strategy_type,
        )
        analysis.expected_move_fit, analysis.expected_move_fit_score = self._evaluate_expected_move_fit(
            analysis,
            current_price,
            strategy_type,
            days_to_expiration,
            time_to_expiration_years,
        )
        analysis.skew_context = self._classify_skew_context(analysis, strategy_type)
        self._apply_surface_context(
            analysis,
            surface=surface,
            current_price=current_price,
            days_to_expiration=(
                float(time_to_expiration_years) * 365.0
                if time_to_expiration_years is not None else days_to_expiration
            ),
            strategy_type=strategy_type,
        )
        analysis.event_risk_penalty = self._calculate_event_risk_penalty(
            analysis,
            strategy_type,
            days_to_expiration,
            earnings_date,
            valuation_date,
            underlying_type,
        )

    def _analyze_single_strike(
        self,
        ticker: str,
        option: Dict,
        option_type: str,
        current_price: float,
        strategy_type: str,
        days_to_expiration: int,
        iv_rank: Optional[float],
        target_price: Optional[float],
        risk_free_rate: float = 0.045,
        dividend_yield: float = 0.0,
        discrete_dividends: Optional[List[tuple]] = None,
        uoa_signals: List[Any] = None,
        option_style: str = 'american',
        underlying_type: str = 'equity',
        ex_dividend_date: Optional[str] = None,
        valuation_date: Optional[str] = None,
        time_to_expiration_years: Optional[float] = None,
        unavailable_iv: Optional[List[Dict[str, Any]]] = None,
        iv_by_contract: Optional[dict] = None,
        uoa_bonus_allowed: bool = False,
        borrow_rate: float = 0.0,
        corresponding_put_price: Optional[float] = None,
    ) -> Optional[StrikeAnalysis]:
        """Analyze one strike."""
        try:
            strike = option.get('strike', 0)
            raw_bid = _coerce_optional_float(option.get('bid'))
            raw_ask = _coerce_optional_float(option.get('ask'))
            raw_last_price = _coerce_optional_float(option.get('lastPrice', option.get('last_price')))
            raw_mark_price = _coerce_optional_float(option.get('markPrice', option.get('mark_price')))
            raw_volume = _coerce_optional_int(option.get('volume'))
            raw_oi = _coerce_optional_int(option.get('openInterest', option.get('open_interest')))
            bid = raw_bid if raw_bid is not None else 0.0
            ask = raw_ask if raw_ask is not None else 0.0
            last_price = raw_last_price if raw_last_price is not None else 0.0
            mark_price = raw_mark_price if raw_mark_price is not None else 0.0
            volume = raw_volume
            oi = raw_oi
            data_missing_fields = list(option.get('liquidity_missing_fields') or [])
            for field_name, raw_value in (
                ('bid', raw_bid),
                ('ask', raw_ask),
                ('lastPrice', raw_last_price),
                ('markPrice', raw_mark_price),
                ('volume', raw_volume),
                ('openInterest', raw_oi),
            ):
                if raw_value is None and field_name not in data_missing_fields:
                    data_missing_fields.append(field_name)

            is_long_strategy = strategy_type in ['long_call', 'long_put']
            is_short_strategy = strategy_type in ['short_call', 'short_put']
            has_pricing_data = any(value and value > 0 for value in (bid, ask, last_price, mark_price))

            if not has_pricing_data:
                logger.debug(f"  ????? ${strike:.2f}: ??????")
                return None

            if bid == 0 and is_short_strategy and not (mark_price and mark_price > 0):
                logger.debug(f"  ????? ${strike:.2f}: Short ?????? bid/mark ??")
                return None

            if ask == 0 and is_long_strategy and not (mark_price and mark_price > 0):
                logger.debug(f"  ????? ${strike:.2f}: Long ?????? ask/mark ??")
                return None

            # 計算時間（年）
            time_to_expiry = (
                float(time_to_expiration_years)
                if time_to_expiration_years is not None
                else max(float(days_to_expiration), 0.0) / 365.0
            )

            # 獲取無風險利率（默認 4.5%）
            # 使用新的 IV 處理邏輯獲取校正後的 IV
            iv_key = None
            if iv_by_contract is not None:
                iv_key = (option_type, json.dumps(option, sort_keys=True, default=str))
            iv_result = iv_by_contract.get(iv_key) if iv_key is not None else None
            if iv_result is None:
                iv_result = self._get_corrected_iv(
                    option=option,
                    current_price=current_price,
                    strike=strike,
                    option_type=option_type,
                    time_to_expiration=time_to_expiry,
                    risk_free_rate=risk_free_rate,
                    dividend_yield=dividend_yield,
                    discrete_dividends=discrete_dividends,
                    option_style=option_style,
                    borrow_rate=borrow_rate,
                )
                if iv_key is not None:
                    iv_by_contract[iv_key] = iv_result
            corrected_iv, iv_source = iv_result

            if corrected_iv is None:
                if unavailable_iv is not None:
                    unavailable_iv.append({'strike': strike, 'iv': None, 'reason': iv_source})
                return None

            # IV 已經是小數形式，轉換為百分比用於顯示
            iv_display = corrected_iv * 100

            # 嘗試從期權數據獲取 Greeks，如果沒有則自行計算
            delta = option.get('delta')
            gamma = option.get('gamma')
            theta = option.get('theta')
            vega = option.get('vega')
            greeks_source = option.get('greeks_source', '')
            greeks_source_raw = option.get('greeks_source_raw') or greeks_source
            raw_delta = _coerce_optional_float(delta)
            raw_gamma = _coerce_optional_float(gamma)
            raw_theta = _coerce_optional_float(theta)
            raw_vega = _coerce_optional_float(vega)
            raw_greeks_missing_fields = list(option.get('raw_greeks_missing_fields') or [])
            for field_name, raw_value in (
                ('delta', raw_delta),
                ('gamma', raw_gamma),
                ('theta', raw_theta),
                ('vega', raw_vega),
            ):
                if raw_value is None and field_name not in raw_greeks_missing_fields:
                    raw_greeks_missing_fields.append(field_name)
                if raw_value is None and field_name not in data_missing_fields:
                    data_missing_fields.append(field_name)

            # 區分 delta=0.0（有效的深度 OTM）和數據缺失
            # 如果 delta=0.0 且來源是 IBKR，則視為有效的深度 OTM 數據
            # 只有當 delta 真正缺失（None）或來自不可靠來源的 0.0 時，才重新計算
            should_recalculate_greeks = (
                bool(raw_greeks_missing_fields) or
                (delta == 0.0 and greeks_source != 'ibkr_model' and greeks_source != 'ibkr_snapshot')
            )

            # 如果沒有 Greeks 數據或數據不可靠，使用 Black-Scholes 計算（帶緩存）
            greeks_source_effective = option.get('greeks_source_effective') or greeks_source
            greeks_were_calculated = False
            theta_source = greeks_source_effective
            greek_unit_warnings = []
            compatible_gamma_theta = should_recalculate_greeks
            vega_per_point = should_recalculate_greeks or (
                option.get('vega_unit') == 'USD per volatility point'
                or option.get('vega_basis') == '1 volatility point'
            )

            if should_recalculate_greeks:
                greeks_were_calculated = True
                greeks_source_effective = 'self_calculated_black_scholes'
                try:
                    # 使用校正後的 IV（已經是小數形式）計算 Greeks
                    volatility = corrected_iv

                    # 使用緩存的 Greeks 計算（含離散股息與借券費率 H-06）
                    delta_cached, gamma_cached, theta_cached, vega_cached, rho_cached = self._cached_greeks(
                        ticker=ticker,
                        stock_price=current_price,
                        strike=strike,
                        rate=risk_free_rate,
                        time=time_to_expiry,
                        vol=volatility,
                        option_type='call' if option_type == 'call' else 'put',
                        dividend_yield=dividend_yield,
                        discrete_dividends=discrete_dividends,
                        borrow_rate=borrow_rate,
                        is_american=(str(option_style or 'american').strip().lower() == 'american'),
                    )

                    delta = abs(delta_cached)
                    gamma = gamma_cached
                    theta = theta_cached
                    vega = vega_cached
                    theta_source = 'local_calculator_365_calendar_days'
                    logger.debug(f"  計算 Greeks: Δ={delta:.4f}, Γ={gamma:.4f}, Θ={theta:.4f}, ν={vega:.4f}")

                except Exception as e:
                    logger.debug(f"  計算 Greeks 失敗，略過合約: {e}")
                    return None
            else:
                delta = abs(delta)
                gamma = gamma or 0
                theta = theta or 0
                vega = vega or 0
                if not greeks_source_effective:
                    greeks_source_effective = greeks_source_raw

                # Historical IBKR rows carry an old, unverified 252-day
                # label. Do not treat that label itself as provider evidence.
                verified_basis = (
                    option.get('theta_day_count_basis')
                    if option.get('theta_day_count_basis_verified') is True
                    else None
                )
                if verified_basis in {'252 trading days', '365 calendar days'}:
                    compatible_gamma_theta = greeks_source != 'BS'
                    vega_per_point = vega_per_point or greeks_source == 'BS'
                    theta, vega = self._normalize_greeks(
                        theta, vega, source=greeks_source,
                        theta_day_count_basis=verified_basis,
                    )
                else:
                    # Preserve raw theta, and explicitly substitute a local
                    # European continuous-yield model for this one score input.
                    # This is diagnostic and does not verify the broker model.
                    from calculation_layer.module16_greeks import GreeksCalculator
                    theta = self._get_greeks_calculator().calculate_theta(
                        current_price, strike, risk_free_rate, time_to_expiry,
                        corrected_iv, option_type, dividend_yield=dividend_yield,
                        is_american=False, discrete_dividends=discrete_dividends,
                        borrow_rate=borrow_rate,
                    )
                    theta_source = 'local_black_scholes_theta_basis_fallback'
                    greek_unit_warnings.append('來源 Theta 日基準未驗證；評分改用本地歐式模型的日曆日 Theta，原值另存。')

            # Short Put / Short Call 對稱安全過濾
            if strategy_type == 'short_put':
                passed, skip_reason = self._filter_short_put(strike, current_price, delta)
                if not passed:
                    logger.debug(f"  Short Put 過濾: 跳過行使價 ${strike:.2f} - {skip_reason}")
                    return None
            elif strategy_type == 'short_call':
                passed, skip_reason = self._filter_short_call(strike, current_price, delta)
                if not passed:
                    logger.debug(f"  Short Call 過濾: 跳過行使價 ${strike:.2f} - {skip_reason}")
                    return None

            # 計算 Bid-Ask Spread 百分比（統一使用 (bid+ask)/2，另保留 mark_price 參考）
            mark_price = option.get('markPrice')
            if mark_price is None:
                mark_price = option.get('mark_price')
            if bid and ask and bid > 0 and ask >= bid:
                mid_price = (bid + ask) / 2.0
            elif mark_price and mark_price > 0:
                mid_price = mark_price
            else:
                mid_price = (bid + ask) / 2 if (bid > 0 and ask >= bid) else last_price
            if bid > 0 and ask >= bid and mid_price > 0:
                bid_ask_spread_pct = (ask - bid) / mid_price * 100
            elif mid_price > 0:
                bid_ask_spread_pct = self.MAX_BID_ASK_SPREAD_PCT
            else:
                bid_ask_spread_pct = self.MAX_BID_ASK_SPREAD_PCT

            contract_identity_input = (
                dict(option.get('contract_identity'))
                if isinstance(option.get('contract_identity'), dict)
                else {}
            )
            # 創建分析對象
            analysis = StrikeAnalysis(
                strike=strike,
                option_type=option_type,
                expiration=(
                    option.get('expiration')
                    or option.get('expiration_date')
                    or contract_identity_input.get('expiration')
                    or contract_identity_input.get('expiry')
                ),
                contract_multiplier=resolve_contract_multiplier(
                    option, option.get('contract_identity')
                )[0],
                contract_multiplier_status=resolve_contract_multiplier(
                    option, option.get('contract_identity')
                )[1],
                contract_identity=(
                    dict(option.get('contract_identity'))
                    if isinstance(option.get('contract_identity'), dict)
                    else {
                        key: option.get(key)
                        for key in (
                            'conId', 'con_id', 'localSymbol', 'local_symbol',
                            'tradingClass', 'trading_class', 'currency',
                            'multiplier', 'right', 'ticker', 'symbol',
                            'expiration', 'expiry',
                        )
                        if option.get(key) is not None
                    }
                ),
                bid=bid,
                ask=ask,
                last_price=last_price,
                mark_price=mid_price,  # 🔧 BUG-22-07 Fix: 儲存 mark_price
                delta=delta,
                gamma=gamma,
                theta=theta,
                vega=vega,
                volume=volume,
                open_interest=oi,
                bid_ask_spread_pct=bid_ask_spread_pct,
                iv=iv_display,  # 使用百分比形式顯示
                iv_rank=iv_rank,
                iv_source=iv_source  # 記錄 IV 來源
            )
            analysis.data_missing_fields = data_missing_fields
            analysis.raw_volume = raw_volume
            analysis.raw_open_interest = raw_oi
            analysis.raw_delta = raw_delta
            analysis.raw_gamma = raw_gamma
            analysis.raw_theta = raw_theta
            analysis.raw_vega = raw_vega
            analysis.raw_greeks_missing_fields = raw_greeks_missing_fields
            analysis.greeks_source_raw = greeks_source_raw
            analysis.greeks_source_effective = greeks_source_effective
            analysis.greeks_were_calculated = greeks_were_calculated
            analysis.theta_source = theta_source
            analysis.greek_unit_warnings = greek_unit_warnings

            if is_short_strategy:
                _upcoming_div_amt = None
                if discrete_dividends:
                    _t_lim = float(time_to_expiration_years) if time_to_expiration_years is not None else (float(days_to_expiration) / 365.0)
                    _valid_divs = sorted(
                        [(float(t_d), float(amt)) for t_d, amt in discrete_dividends if 0 < float(t_d) <= _t_lim and float(amt) > 0],
                        key=lambda x: x[0],
                    )
                    if _valid_divs:
                        _upcoming_div_amt = _valid_divs[0][1]
                assignment_risk = self._get_short_option_analyzer().assess_assignment_risk(
                    stock_price=current_price,
                    strike_price=strike,
                    premium=mid_price,
                    days_to_expiration=days_to_expiration,
                    option_type=option_type,
                    option_style=option_style,
                    underlying_type=underlying_type,
                    ex_dividend_date=ex_dividend_date,
                    valuation_date=valuation_date,
                    dividend_amount=_upcoming_div_amt,
                    corresponding_put_price=corresponding_put_price if option_type == 'call' else None,
                    risk_free_rate=risk_free_rate,
                )
                analysis.assignment_risk = assignment_risk
                analysis.assignment_risk_level = str(
                    assignment_risk.get('assignment_risk_level') or assignment_risk.get('level') or ''
                )
                analysis.assignment_risk_score = float(assignment_risk.get('assignment_risk_score') or 0.0)
                analysis.assignment_penalty = float(assignment_risk.get('assignment_penalty') or 0.0)
                analysis.ex_dividend_risk = str(assignment_risk.get('ex_dividend_risk') or 'not_applicable')
                analysis.deep_itm_early_exercise_risk = str(
                    assignment_risk.get('deep_itm_early_exercise_risk') or 'not_applicable'
                )
                analysis.carry_vs_exercise_note = str(assignment_risk.get('carry_vs_exercise_note') or '')

            # --- 處理異動信號 ---
            if uoa_signals:
                max_strength = 0.0
                descriptions = []
                for signal in uoa_signals:
                    max_strength = max(max_strength, signal.strength)
                    descriptions.append(f"[{signal.signal_type}] {signal.description}")

                analysis.unusual_activity_score = max_strength
                analysis.unusual_activity_signals = descriptions

                # 計算 Bonus Score (最多 20 分)
                # UOA 無法區分主動買單或賣單，僅對 Long 買方方向加分，避免鼓勵逆勢裸賣。
                analysis.bonus_score = (
                    min(20.0, max_strength * 0.2)
                    if (uoa_bonus_allowed and is_long_strategy) else 0.0
                )

                if analysis.bonus_score > 0:
                    logger.debug(f"  行使價 ${strike:.2f} 獲得異動加分: +{analysis.bonus_score:.1f} (強度: {max_strength:.1f})")

            # 計算各項評分
            analysis.liquidity_score = self._calculate_liquidity_score(analysis)
            analysis.premium_greeks = premium_greek_metrics(
                ask if is_long_strategy else bid,
                theta,
                vega if vega_per_point else None,
                gamma if compatible_gamma_theta else None,
            )
            analysis.premium_greeks['entry_basis'] = 'ask' if is_long_strategy else 'bid'
            analysis.premium_greeks['theta_source'] = theta_source
            analysis.greeks_score = self._calculate_greeks_score(analysis, strategy_type, current_price)
            analysis.iv_score = self._calculate_iv_score(analysis, strategy_type)
            # Establish terminal payoff and the long-only single-target ranking proxy.
            analysis.risk_reward_score = self._calculate_risk_reward_score_v2(
                analysis, current_price, strategy_type, target_price,
                holding_days=days_to_expiration
            )

            # 計算安全概率 (1 - |Delta|)
            # Requirements: 2.5
            analysis.safety_probability = max(0.0, min(1.0, 1.0 - abs(analysis.delta)))

            return analysis

        except Exception as e:
            logger.debug(f"  分析行使價 {option.get('strike', 'N/A')} 失敗: {e}")
            return None

    def _calculate_liquidity_score(self, analysis: StrikeAnalysis) -> float:
        """
        計算流動性評分 (0-100)

        基於金曹三不買原則，增加更細緻的分數區間:
        - Volume: 推薦 ≥ 100, 優秀 ≥ 500, 最低 ≥ 10
        - Open Interest: 推薦 ≥ 500, 優秀 ≥ 2000, 最低 ≥ 100
        - Bid-Ask Spread: 推薦 < 5%, 優秀 < 2%, 最高 < 10%
        """
        score = 0.0

        # Scoring needs numeric inputs, but the public analysis object must
        # preserve missing values as ``None`` for report and gate evidence.
        volume = analysis.volume if analysis.volume is not None else 0
        open_interest = analysis.open_interest if analysis.open_interest is not None else 0

        # Volume 評分 (35%) - 增加更細緻的區間
        EXCELLENT_VOLUME = 500
        if volume >= EXCELLENT_VOLUME:
            volume_score = 35.0
        elif volume >= self.RECOMMENDED_VOLUME:
            # 100-500: 線性插值 25-35
            volume_score = 25.0 + (volume - self.RECOMMENDED_VOLUME) / (EXCELLENT_VOLUME - self.RECOMMENDED_VOLUME) * 10.0
        elif volume >= self.MIN_VOLUME:
            # 10-100: 線性插值 10-25
            volume_score = 10.0 + (volume - self.MIN_VOLUME) / (self.RECOMMENDED_VOLUME - self.MIN_VOLUME) * 15.0
        else:
            volume_score = 0.0
        score += volume_score

        # Open Interest 評分 (35%) - 增加更細緻的區間
        EXCELLENT_OI = 2000
        if open_interest >= EXCELLENT_OI:
            oi_score = 35.0
        elif open_interest >= self.RECOMMENDED_OPEN_INTEREST:
            # 500-2000: 線性插值 25-35
            oi_score = 25.0 + (open_interest - self.RECOMMENDED_OPEN_INTEREST) / (EXCELLENT_OI - self.RECOMMENDED_OPEN_INTEREST) * 10.0
        elif open_interest >= self.MIN_OPEN_INTEREST:
            # 100-500: 線性插值 10-25
            oi_score = 10.0 + (open_interest - self.MIN_OPEN_INTEREST) / (self.RECOMMENDED_OPEN_INTEREST - self.MIN_OPEN_INTEREST) * 15.0
        else:
            oi_score = 0.0
        score += oi_score

        # Bid-Ask Spread 評分 (30%) - 增加更細緻的區間
        EXCELLENT_SPREAD = 2.0
        if analysis.bid_ask_spread_pct <= EXCELLENT_SPREAD:
            spread_score = 30.0
        elif analysis.bid_ask_spread_pct <= self.RECOMMENDED_BID_ASK_SPREAD_PCT:
            # 2-5%: 線性插值 20-30
            spread_score = 20.0 + (self.RECOMMENDED_BID_ASK_SPREAD_PCT - analysis.bid_ask_spread_pct) / (self.RECOMMENDED_BID_ASK_SPREAD_PCT - EXCELLENT_SPREAD) * 10.0
        elif analysis.bid_ask_spread_pct <= self.MAX_BID_ASK_SPREAD_PCT:
            # 5-10%: 線性插值 5-20
            spread_score = 5.0 + (self.MAX_BID_ASK_SPREAD_PCT - analysis.bid_ask_spread_pct) / (self.MAX_BID_ASK_SPREAD_PCT - self.RECOMMENDED_BID_ASK_SPREAD_PCT) * 15.0
        else:
            spread_score = 0.0
        score += spread_score

        return min(100.0, max(0.0, score))

    def _calculate_greeks_score(
        self, analysis: StrikeAnalysis, strategy_type: str, current_price: float,
    ) -> float:
        is_long = strategy_type in {'long_call', 'long_put'}
        delta_center, delta_std = (0.5, 0.15) if is_long else (0.20, 0.08)
        delta_score = 50.0 * math.exp(-0.5 * ((abs(analysis.delta) - delta_center) / delta_std) ** 2)
        daily_move = current_price * (analysis.iv / 100.0) / math.sqrt(365.0)
        scores = premium_greek_scores(analysis.premium_greeks, is_long=is_long, daily_move=daily_move)
        analysis.premium_greeks.update(
            scores=scores, reference_daily_move=daily_move, reference_volatility_source='contract_iv',
        )
        # Keep the Delta/Theta/exposure budgets. Vega and Gamma share the
        # exposure budget when both are measurable.
        exposure_scores = [scores[key] for key in ('vega', 'gamma_theta') if scores[key] is not None]
        exposure_score = sum(exposure_scores) / len(exposure_scores) if exposure_scores else 0.0
        return min(100.0, max(0.0, delta_score + 0.30 * (scores['theta'] or 0.0) + 0.20 * exposure_score))

    def _calculate_iv_score(self, analysis: StrikeAnalysis, strategy_type: str) -> float:
        """Calculate IV score (0-100)."""
        iv_rank = analysis.iv_rank

        if iv_rank is None:
            iv_rank_score = 20.0
            analysis.iv_score_note = 'IV Rank unavailable; used neutral base score with IV skew only'
        elif strategy_type in ['long_call', 'long_put']:
            iv_rank_score = 60.0 - (iv_rank / 100.0) * 50.0
            analysis.iv_score_note = ''
        else:
            iv_rank_score = 10.0 + (iv_rank / 100.0) * 50.0
            analysis.iv_score_note = ''

        skew = analysis.iv_skew
        if strategy_type in ['long_call', 'long_put']:
            if skew <= 0:
                skew_score = 25.0 + min(15.0, abs(skew) * 1.5)
            else:
                skew_score = max(10.0, 25.0 - skew * 1.5)
        else:
            if skew >= 0:
                skew_score = 25.0 + min(15.0, skew * 1.5)
            else:
                skew_score = max(10.0, 25.0 + skew * 1.5)

        surface_adjustment = 0.0
        surface_dislocation = analysis.surface_dislocation_percent_points
        if surface_dislocation is not None:
            if strategy_type in ['long_call', 'long_put']:
                if surface_dislocation <= -4.0:
                    surface_adjustment = 12.0
                elif surface_dislocation <= -1.5:
                    surface_adjustment = 6.0
                elif surface_dislocation >= 4.0:
                    surface_adjustment = -12.0
                elif surface_dislocation >= 1.5:
                    surface_adjustment = -6.0
            else:
                if surface_dislocation >= 4.0:
                    surface_adjustment = 12.0
                elif surface_dislocation >= 1.5:
                    surface_adjustment = 6.0
                elif surface_dislocation <= -4.0:
                    surface_adjustment = -12.0
                elif surface_dislocation <= -1.5:
                    surface_adjustment = -6.0

        event_adjustment = 0.0
        event_context = analysis.event_volatility_context or {}
        if event_context.get('passes_through_event'):
            crush_risk = str(event_context.get('vol_crush_risk') or '')
            if strategy_type in ['long_call', 'long_put']:
                if crush_risk == 'extreme':
                    event_adjustment = -14.0
                elif crush_risk == 'high':
                    event_adjustment = -10.0
                elif crush_risk == 'medium':
                    event_adjustment = -6.0
                elif crush_risk == 'moderate':
                    event_adjustment = -3.0
            else:
                if crush_risk == 'extreme':
                    event_adjustment = 10.0
                elif crush_risk == 'high':
                    event_adjustment = 7.0
                elif crush_risk == 'medium':
                    event_adjustment = 4.0
                elif crush_risk == 'moderate':
                    event_adjustment = 2.0

        score = iv_rank_score + skew_score + surface_adjustment + event_adjustment
        return min(100.0, max(0.0, score))

    def _calculate_risk_reward_score(
        self,
        analysis: StrikeAnalysis,
        current_price: float,
        strategy_type: str,
        target_price: Optional[float]
    ) -> float:
        """Calculate risk/reward score (0-100)."""
        score = 0.0
        is_long = strategy_type.startswith('long')
        entry_quote = analysis.ask if is_long else analysis.bid
        premium = entry_quote if entry_quote > 0 else 0.0
        strike = analysis.strike
        self._populate_heuristic_metadata(analysis)

        if premium <= 0:
            return 0.0

        if target_price is None:
            if strategy_type in ['long_call', 'short_put']:
                target_price = current_price * 1.10
            else:
                target_price = current_price * 0.90

        if strategy_type == 'long_call':
            analysis.max_loss = premium
            analysis.breakeven = strike + premium
            analysis.potential_profit = max(0, target_price - strike - premium)
        elif strategy_type == 'long_put':
            analysis.max_loss = premium
            analysis.breakeven = strike - premium
            analysis.potential_profit = max(0, strike - target_price - premium)
        elif strategy_type == 'short_call':
            analysis.max_loss = float('inf')
            analysis.breakeven = strike + premium
            analysis.potential_profit = premium
        elif strategy_type == 'short_put':
            analysis.max_loss = strike - premium
            analysis.breakeven = strike - premium
            analysis.potential_profit = premium

        if analysis.max_loss > 0 and analysis.max_loss != float('inf'):
            risk_reward_ratio = analysis.potential_profit / analysis.max_loss

            if risk_reward_ratio >= 3:
                score = 100.0
            elif risk_reward_ratio >= 2:
                score = 80.0
            elif risk_reward_ratio >= 1:
                score = 60.0
            elif risk_reward_ratio >= 0.5:
                score = 40.0
            else:
                score = 20.0
        elif strategy_type in ['short_call', 'short_put']:
            if premium > 0:
                score = min(80.0, premium / current_price * 1000)
            else:
                score = 20.0
        else:
            score = 20.0

        return min(100.0, max(0.0, score))

    def _populate_heuristic_metadata(self, analysis: StrikeAnalysis) -> None:
        """Document the non-canonical assumptions used by Module 22 ranking."""
        analysis.win_probability_method = 'unavailable'
        analysis.safety_probability_method = 'delta_proxy'
        analysis.expected_return_method = 'single_target_proxy'
        analysis.heuristic_notes = [
            'Win probability is the model-estimated contractual profit probability at expiration; it is not calibrated against historical outcomes.',
            'Delta probability proxy is retained only as an internal strike-ranking screen.',
            'Safety probability is derived from 1 - abs(delta) and should be treated as a rough screen only.',
            'Expected return assumes one target-price path and is intended for ranking, not trade sizing.',
            'Event risk penalty uses earnings-date proximity and expected pre/post-event volatility compression.',
        ]

    def _delta_probability_proxy(self, analysis: StrikeAnalysis, strategy_type: str) -> float:
        """Map absolute delta to an ITM or OTM screen for the strategy."""
        delta = max(0.0, min(1.0, abs(analysis.delta)))
        if strategy_type in {'short_call', 'short_put'}:
            return max(0.0, min(1.0, 1.0 - delta))
        return delta

    def _calculate_risk_reward_score_v2(
        self,
        analysis: StrikeAnalysis,
        current_price: float,
        strategy_type: str,
        target_price: Optional[float],
        holding_days: int = 30
    ) -> Optional[float]:
        """
        增強的風險回報評分 (0-100)

        單一到期目標的啟發式排序；Delta 僅為內部代理，並非已驗證勝率。
        到期損益已扣權利金，不能再次扣除整段 Theta。
        相容欄位 theta_adjusted_return 保留為 expected_return 的別名。

        返回:
            float: 評分 0-100
        """
        # 首先調用原始方法計算基本的 max_loss, breakeven, potential_profit
        is_long = strategy_type.startswith('long')
        entry_quote = analysis.ask if is_long else analysis.bid
        premium = entry_quote if entry_quote > 0 else 0.0
        if premium <= 0:
            return None
        strike = analysis.strike

        # 設定目標價格（如果未提供，使用 ±10% 作為目標）
        if target_price is None:
            if strategy_type in ['long_call', 'short_put']:
                target_price = current_price * 1.10  # 看漲目標
            else:
                target_price = current_price * 0.90  # 看跌目標

        # 計算基本風險回報指標
        if strategy_type == 'long_call':
            analysis.max_loss = premium
            analysis.breakeven = strike + premium
            analysis.potential_profit = max(0, target_price - strike - premium)

        elif strategy_type == 'long_put':
            analysis.max_loss = premium
            analysis.breakeven = strike - premium
            analysis.potential_profit = max(0, strike - target_price - premium)

        elif strategy_type == 'short_call':
            analysis.max_loss = float('inf')  # 理論上無限
            analysis.breakeven = strike + premium
            analysis.potential_profit = premium

        elif strategy_type == 'short_put':
            analysis.max_loss = strike - premium  # 最大損失是股票跌到0
            analysis.breakeven = strike - premium
            analysis.potential_profit = premium

        # Delta is only a strike-ranking screen; it does not determine model POP.
        delta = abs(analysis.delta)
        analysis.delta_probability_proxy = self._delta_probability_proxy(analysis, strategy_type)
        logger.debug(
            "  %s Delta ranking proxy: abs_delta=%.4f, proxy=%.4f",
            strategy_type, delta, analysis.delta_probability_proxy,
        )

        if not is_long:
            analysis.expected_return = None
            analysis.theta_adjusted_return = None
            analysis.expected_return_method = 'awaiting_expiry_scenarios'
            analysis.heuristic_notes = [
                note for note in analysis.heuristic_notes
                if not note.startswith('Expected return assumes')
            ]
            analysis.heuristic_notes.append(
                'Short risk/reward uses probability-weighted positive payoff and loss '
                'at expiration, before overlays. Maximum loss and assignment exposure are separate.'
            )
            analysis.theta_adjustment_applied = False
            # The expected-value pass supplies the scenario loss with the same Bid and horizon.
            return None

        max_loss_for_calc = analysis.max_loss
        ranking_probability = analysis.delta_probability_proxy
        analysis.expected_return = (
            analysis.potential_profit * ranking_probability -
            max_loss_for_calc * (1 - ranking_probability)
        )

        # 計算 Theta 調整
        # Requirements 3.2, 3.6: Long 策略需要扣除 Theta 損失，Short 策略不扣除
        # This model already uses terminal intrinsic payoff minus the entry
        # premium. Subtracting daily theta for the same period double-counts
        # time value. Keep the old output key as a compatibility alias only.
        analysis.theta_adjusted_return = analysis.expected_return
        analysis.theta_adjustment_applied = False

        # 計算評分
        # Requirements 3.4, 3.5: 根據調整後的預期收益計算評分
        adjusted_return = analysis.theta_adjusted_return

        if adjusted_return <= 0:
            # Requirements 3.5: 調整後預期收益為負，評分為 20.0
            score = 20.0
            logger.debug(f"  調整後預期收益為負 ({adjusted_return:.2f})，評分 20.0")
        else:
            # Requirements 3.4: 調整後預期收益為正，根據收益率評分
            # 收益率 = 調整後預期收益 / 最大損失
            if max_loss_for_calc > 0:
                return_rate = adjusted_return / max_loss_for_calc

                # 評分範圍 [40, 100]，基於收益率
                # 收益率 >= 100% -> 100 分
                # 收益率 0% -> 40 分
                # 線性插值
                score = min(100.0, 40.0 + return_rate * 60.0)
                logger.debug(f"  收益率 {return_rate:.2%}，評分 {score:.1f}")
            else:
                score = 40.0

        return min(100.0, max(0.0, score))

    def calculate_composite_score(self, analysis: StrikeAnalysis, strategy_type: str) -> float:
        """
        計算綜合評分 (0-100)

        權重:
        - 流動性分數: 30%
        - Greeks分數: 30%
        - IV分數: 20%
        - 風險回報分數: 20%
        """
        weighted_score = (
            analysis.liquidity_score * self.WEIGHT_LIQUIDITY +
            analysis.greeks_score * self.WEIGHT_GREEKS +
            analysis.iv_score * self.WEIGHT_IV +
            (analysis.risk_reward_score or 0.0) * self.WEIGHT_RISK_REWARD
        )

        # 添加 Bonus Score (如 UOA 加分)
        composite_score = weighted_score + analysis.bonus_score
        delta_band_adjustment = (analysis.delta_band_fit_score - 50.0) * 0.10
        expected_move_adjustment = (analysis.expected_move_fit_score - 50.0) * 0.08
        composite_score += delta_band_adjustment + expected_move_adjustment
        if strategy_type in ['short_call', 'short_put'] and analysis.assignment_penalty > 0:
            composite_score -= analysis.assignment_penalty
            logger.debug(
                "  Applied assignment penalty %.2f to %s strike %.2f",
                analysis.assignment_penalty,
                strategy_type,
                analysis.strike,
            )
        if analysis.event_risk_penalty > 0:
            composite_score -= analysis.event_risk_penalty
            logger.debug(
                "  Applied event risk penalty %.2f to %s strike %.2f",
                analysis.event_risk_penalty,
                strategy_type,
                analysis.strike,
            )

        # 🔧 BUG-22-05 Fix: 限制總分不超過 100
        capped_score = min(100.0, max(0.0, composite_score))

        if capped_score < composite_score:
            logger.debug(f"  Composite score 被限制: {composite_score:.2f} -> {capped_score:.2f}")

        return round(capped_score, 2)

    def _generate_recommendation_reason(self, analysis: StrikeAnalysis, strategy_type: str) -> str:
        """
        生成推薦理由

        根據評分最高的維度生成推薦理由
        Requirements: 2.5 - 在推薦理由中顯示安全概率
        """
        reasons = []

        # 1. 異動信號 (最高優先級)
        if analysis.unusual_activity_score > 50:
            if analysis.unusual_activity_signals:
                # 取第一個異動信號的關鍵詞 (e.g., "成交量爆炸")
                signal_desc = analysis.unusual_activity_signals[0].split(':')[0]
                reasons.append(f"🔥 {signal_desc}")

        # Short Put 安全概率顯示
        # Requirements: 2.5
        if strategy_type == 'short_put':
            safety_pct = analysis.safety_probability * 100
            reasons.append(f"安全概率 {safety_pct:.1f}%")

        # 流動性評分
        if analysis.liquidity_score >= 80:
            reasons.append("流動性優秀")
        elif analysis.liquidity_score >= 60:
            reasons.append("流動性良好")

        # Delta 評分
        delta = abs(analysis.delta)
        if analysis.delta_band_fit == 'ideal_band':
            reasons.append("Delta band fit 佳")
        elif analysis.delta_band_fit == 'workable_band':
            reasons.append("Delta band 可接受")
        elif strategy_type in ['long_call', 'long_put']:
            if 0.4 <= delta <= 0.6:
                reasons.append("Delta 接近 ATM")
            elif 0.3 <= delta <= 0.7:
                reasons.append("Delta 適中")
        else:
            if 0.1 <= delta <= 0.3:
                reasons.append("Delta 適合 Short 策略")

        if analysis.expected_move_fit == 'within_expected_move':
            reasons.append("打和價在預期波幅內")
        elif analysis.expected_move_fit == 'outside_expected_move':
            reasons.append("行使價在預期波幅外")

        # IV Skew 評分
        if analysis.skew_context in {'favorable_discount_vs_atm', 'rich_premium_vs_atm'}:
            reasons.append("Skew 有利")
        elif analysis.iv_skew < -3:
            reasons.append("IV 低於 ATM")
        elif analysis.iv_skew > 3:
            reasons.append("IV 高於 ATM")

        # Theta 評分
        if strategy_type in ['short_call', 'short_put'] and analysis.theta < -0.5:
            reasons.append("Theta 收益高")

        # 風險回報
        if analysis.risk_reward_score is not None and analysis.risk_reward_score >= 70:
            reasons.append("風險回報比佳")

        if not reasons:
            reasons.append("綜合評分最高")

        return "、".join(reasons[:3])  # 最多顯示 3 個理由

    def _generate_summary(self, best: StrikeAnalysis, strategy_type: str) -> str:
        """生成分析摘要"""
        strategy_names = {
            'long_call': '買入認購期權 (Long Call)',
            'long_put': '買入認沽期權 (Long Put)',
            'short_call': '賣出認購期權 (Short Call)',
            'short_put': '賣出認沽期權 (Short Put)'
        }

        return (
            f"推薦 {strategy_names.get(strategy_type, strategy_type)} 行使價 ${best.strike:.2f}, "
            f"綜合評分 {best.composite_score:.1f}/100, "
            f"Delta {best.delta:.2f}, "
            f"流動性評分 {best.liquidity_score:.1f}"
        )

    def _create_empty_result(self, reason: str) -> Dict[str, Any]:
        """創建空結果"""
        return {
            'analyzed_strikes': [],
            'top_recommendations': [],
            'best_strike': None,
            'total_analyzed': 0,
            'analysis_mode': 'heuristic_ranking',
            'probability_model': 'uncalibrated_contractual_model_pop',
            'probability_definition': (
                'win_probability/probability_of_profit is the uncalibrated model probability of positive '
                'contractual P/L at expiration after the entry premium; not a historical win rate'
            ),
            'touch_probability_definition': (
                'probability_of_touch_strike is an uncalibrated path estimate; it is not the probability of profit'
            ),
            'expected_return_model': 'unavailable',
            'ranking_notes': [
                'Module 22 ranks strikes heuristically; it is not a canonical pricing proof.',
                'Win probability is unavailable until a contract profit model can be evaluated; delta is only an internal screen.',
                'Expected return is a single-target scenario used for relative ranking only.',
            ],
            'strategy_type': '',
            'current_price': 0,
            'strike_range': {
                'min': 0,
                'max': 0,
                'max_strikes_each_side': self.MAX_STRIKES_EACH_SIDE,
                'total_selected': 0
            },
            'analysis_summary': f"分析失敗: {reason}",
            'calculation_date': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'error': reason,
            'parity_validation': None,  # Put-Call Parity 驗證結果
            'volatility_smile': None  # 波動率微笑分析結果 (Requirements 5.6)
        }

    def _validate_parity_for_atm(
        self,
        option_chain: Dict[str, Any],
        current_price: float,
        time_to_expiration: float,
        risk_free_rate: float = 0.045,
        dividend_yield: float = 0.0,
        is_american: bool = True,
        discrete_dividends: Optional[list] = None,
    ) -> Optional[Dict]:
        """
        驗證 ATM 期權的 Put-Call Parity

        參數:
            option_chain: 期權鏈數據 {'calls': [...], 'puts': [...]}
            current_price: 當前股價
            time_to_expiration: 到期時間（年）
            risk_free_rate: 無風險利率

        返回:
            Dict: {
                'valid': bool,
                'deviation_pct': float,
                'arbitrage_opportunity': bool,
                'strategy': str,
                'atm_strike': float,
                'call_price': float,
                'put_price': float
            }
            或 None（如果驗證失敗）

        Requirements: 4.1, 4.5
        """
        try:
            logger.info("開始驗證 ATM 期權的 Put-Call Parity...")

            calls = option_chain.get('calls', [])
            puts = option_chain.get('puts', [])

            if not calls or not puts:
                logger.warning("! 期權鏈數據不完整，跳過 Parity 驗證")
                return None

            # 找到最接近 ATM 的行使價
            atm_strike = None
            min_distance = float('inf')

            # 從 calls 中找到所有行使價
            call_strikes = {opt.get('strike', 0): opt for opt in calls if opt.get('strike', 0) > 0}
            put_strikes = {opt.get('strike', 0): opt for opt in puts if opt.get('strike', 0) > 0}

            # 找到同時存在於 calls 和 puts 的行使價中最接近 ATM 的
            common_strikes = set(call_strikes.keys()) & set(put_strikes.keys())

            if not common_strikes:
                logger.warning("! 沒有找到同時存在 Call 和 Put 的行使價")
                return None

            for strike in common_strikes:
                distance = abs(strike - current_price)
                if distance < min_distance:
                    min_distance = distance
                    atm_strike = strike

            if atm_strike is None:
                logger.warning("! 無法找到 ATM 行使價")
                return None

            logger.info(f"  ATM 行使價: ${atm_strike:.2f} (股價: ${current_price:.2f})")

            # 獲取 ATM Call 和 Put 的價格
            atm_call = call_strikes[atm_strike]
            atm_put = put_strikes[atm_strike]

            # 獲取價格（優先使用即時 markPrice / mid，避免過期 lastPrice 製造假偏離）
            call_price = atm_call.get('markPrice') or atm_call.get('mark_price') or 0
            if call_price <= 0:
                bid = atm_call.get('bid', 0) or 0
                ask = atm_call.get('ask', 0) or 0
                call_price = (bid + ask) / 2 if (bid > 0 and ask >= bid) else 0
            if call_price <= 0:
                call_price = atm_call.get('lastPrice', 0) or 0

            put_price = atm_put.get('markPrice') or atm_put.get('mark_price') or 0
            if put_price <= 0:
                bid = atm_put.get('bid', 0) or 0
                ask = atm_put.get('ask', 0) or 0
                put_price = (bid + ask) / 2 if (bid > 0 and ask >= bid) else 0
            if put_price <= 0:
                put_price = atm_put.get('lastPrice', 0) or 0

            # 驗證價格有效性
            if call_price <= 0 or put_price <= 0:
                logger.warning(f"! ATM 期權價格無效: Call=${call_price}, Put=${put_price}")
                return None

            logger.info(f"  ATM Call 價格: ${call_price:.4f}")
            logger.info(f"  ATM Put 價格: ${put_price:.4f}")

            # 調用 Module 19 進行 Parity 驗證
            from calculation_layer.module19_put_call_parity import PutCallParityValidator

            parity_validator = PutCallParityValidator()
            parity_result = parity_validator.validate_parity(
                call_price=call_price,
                put_price=put_price,
                stock_price=current_price,
                strike_price=atm_strike,
                risk_free_rate=risk_free_rate,
                time_to_expiration=time_to_expiration,
                dividend_yield=dividend_yield,
                is_american=is_american,
                discrete_dividends=discrete_dividends,
            )

            # 判斷是否超過 2% 偏離閾值
            # Requirements 4.2: 偏離超過 2% 時標記為可能定價錯誤
            deviation_pct = abs(parity_result.deviation_percentage)
            is_valid = deviation_pct <= 2.0

            result = {
                'valid': is_valid,
                'deviation_pct': parity_result.deviation_percentage,
                'arbitrage_opportunity': parity_result.arbitrage_opportunity,
                'strategy': parity_result.strategy,
                'atm_strike': atm_strike,
                'call_price': call_price,
                'put_price': put_price,
                'theoretical_difference': parity_result.theoretical_difference,
                'actual_difference': parity_result.actual_difference,
                'theoretical_profit': parity_result.theoretical_profit,
                'is_american': parity_result.is_american,
                'lower_bound': parity_result.lower_bound,
                'upper_bound': parity_result.upper_bound,
            }

            if not is_valid:
                logger.warning(f"! Put-Call Parity 偏離超過 2%: {deviation_pct:.2f}%")
            else:
                logger.info(f"* Put-Call Parity 驗證通過，偏離: {deviation_pct:.2f}%")

            return result

        except Exception as e:
            logger.error(f"x Put-Call Parity 驗證失敗: {e}")
            return None

    def _analyze_volatility_smile(
        self,
        option_chain: Dict[str, Any],
        current_price: float,
        time_to_expiration: float,
        risk_free_rate: float = 0.045
    ) -> Optional[Dict]:
        """
        執行波動率微笑分析

        參數:
            option_chain: 期權鏈數據 {'calls': [...], 'puts': [...]}
            current_price: 當前股價
            time_to_expiration: 到期時間（年）
            risk_free_rate: 無風險利率

        返回:
            Dict: 波動率微笑分析結果（包含可視化數據）
            或 None（如果分析失敗）

        Requirements: 5.6
        """
        try:
            logger.info("開始波動率微笑分析...")

            # 創建 VolatilitySmileAnalyzer 實例
            from calculation_layer.module25_volatility_smile import VolatilitySmileAnalyzer

            smile_analyzer = VolatilitySmileAnalyzer()

            # 調用 analyze_smile 方法
            smile_result = smile_analyzer.analyze_smile(
                option_chain=option_chain,
                current_price=current_price,
                time_to_expiration=time_to_expiration,
                risk_free_rate=risk_free_rate
            )

            # 轉換為字典格式，包含可視化數據
            result_dict = smile_result.to_dict()

            # 添加可視化數據用於圖表繪製
            # Requirements 5.6: 包含可視化數據用於圖表
            result_dict['visualization'] = {
                'chart_type': 'volatility_smile',
                'x_axis': 'strike_price',
                'y_axis': 'implied_volatility',
                'call_data': [
                    {'strike': strike, 'iv': iv}
                    for strike, iv in result_dict['call_ivs']
                ],
                'put_data': [
                    {'strike': strike, 'iv': iv}
                    for strike, iv in result_dict['put_ivs']
                ],
                'atm_marker': {
                    'strike': result_dict['atm_strike'],
                    'iv': result_dict['atm_iv']
                },
                'annotations': {
                    'skew': result_dict['skew'],
                    'shape': result_dict['smile_shape'],
                    'skew_25delta': result_dict['skew_25delta']
                }
            }

            logger.info(f"* 波動率微笑分析完成")
            atm_iv = result_dict.get('atm_iv')
            skew = result_dict.get('skew')
            logger.info(
                f"  ATM IV: {atm_iv:.2f}%"
                if isinstance(atm_iv, (int, float))
                else "  ATM IV: unavailable"
            )
            logger.info(
                f"  Skew: {skew:.2f}%"
                if isinstance(skew, (int, float))
                else "  Skew: unavailable"
            )
            logger.info(f"  形狀: {result_dict['smile_shape']}")

            return result_dict

        except Exception as e:
            logger.error(f"x 波動率微笑分析失敗: {e}")
            return None
