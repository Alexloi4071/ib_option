#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Module 25: 波動率微笑分析

功能:
1. 分析 Call/Put 隱含波動率曲線（波動率微笑）
2. 計算 IV Skew（波動率偏斜）和 IV Smile（波動率微笑）
3. 識別定價異常和套利機會
4. 為交易決策提供波動率環境洞察

IV Smile 模式:
- Smile: U 形曲線，ATM 較低，兩邊較高（股票期權典型）
- Skew: 向下傾斜，OTM Put IV 高於 OTM Call（股票期權典型）
- Smirk: 微笑 + 傾斜的組合

來源: Options Industry Council (OIC) + 芝加哥期權交易所 (CBOE)

作者: Kiro
日期: 2025-12-22
版本: 1.0.0
"""

import logging
import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any, Tuple
from datetime import datetime
from enum import Enum

from calculation_layer.volatility_units import decimal_vol

logger = logging.getLogger(__name__)


class IVSmileShape(Enum):
    """IV 微笑形狀"""
    SMILE = "smile"        # U 形，ATM 較低
    SKEW = "skew"          # 向下傾斜，左邊較高
    REVERSE_SKEW = "reverse_skew"  # 向上傾斜，右邊較高
    FLAT = "flat"          # 平坦
    UNKNOWN = "unknown"    # 無法識別


class IVEnvironment(Enum):
    """IV 環境分類"""
    STEEP_SMILE = "steep_smile"        # 陡峭微笑
    GENTLE_SMILE = "gentle_smile"      # 溫和微笑
    CALL_SKEW = "call_skew"            # Call Skew（看漲傾斜）
    PUT_SKEW = "put_skew"              # Put Skew（看跌傾斜）
    FLAT_IV = "flat_iv"                # 平坦


@dataclass
class MoneynessBucket:
    """按 Moneyness 分類的期權組"""
    moneyness_pct: float  # Moneyness 百分比 (e.g., 0.90 = 90% of ATM)
    strikes: List[float]  # 該組的行使價列表
    call_iv: Optional[float] = None  # Call IV
    put_iv: Optional[float] = None   # Put IV
    avg_iv: Optional[float] = None   # 平均 IV
    call_bid_ask_spread: Optional[float] = None  # Call Bid-Ask Spread %
    put_bid_ask_spread: Optional[float] = None   # Put Bid-Ask Spread %
    call_volume: int = 0  # Call 成交量
    put_volume: int = 0   # Put 成交量
    
    def to_dict(self) -> Dict:
        return {
            'moneyness_pct': round(self.moneyness_pct * 100, 1),
            'strikes': [round(s, 2) for s in self.strikes],
            'call_iv': round(self.call_iv * 100, 2) if self.call_iv is not None else None,
            'put_iv': round(self.put_iv * 100, 2) if self.put_iv is not None else None,
            'avg_iv': round(self.avg_iv * 100, 2) if self.avg_iv is not None else None,
            'call_bid_ask_spread': round(self.call_bid_ask_spread, 2) if self.call_bid_ask_spread is not None else None,
            'put_bid_ask_spread': round(self.put_bid_ask_spread, 2) if self.put_bid_ask_spread is not None else None,
            'call_volume': self.call_volume,
            'put_volume': self.put_volume
        }


@dataclass
class VolatilitySmileResult:
    """波動率微笑分析結果"""
    # ATM 信息
    atm_strike: float
    atm_iv: Optional[float]
    current_price: float
    
    # IV Skew 指標
    skew: Optional[float] = None
    skew_type: str = "neutral"  # "put_skew", "call_skew", "neutral"
    skew_25delta: Optional[float] = None
    skew_25delta_status: str = 'missing_delta_bracket'
    
    # IV Smile 指標
    smile_curve: float = 0.0
    smile_shape: str = "neutral"  # "smile", "smirk", "skew", "flat"
    smile_steepness: float = 0.0  # 微笑陡峭度 (0-1)
    
    # 分層 IV 數據（用於可視化）
    call_ivs: List[Tuple[float, float]] = field(default_factory=list)  # [(strike, iv), ...]
    put_ivs: List[Tuple[float, float]] = field(default_factory=list)   # [(strike, iv), ...]
    
    # 按 Moneyness 分類
    moneyness_buckets: List[MoneynessBucket] = field(default_factory=list)
    
    # IV 分布統計
    call_iv_mean: float = 0.0
    call_iv_std: float = 0.0
    put_iv_mean: float = 0.0
    put_iv_std: float = 0.0
    
    # 環境評估
    iv_environment: str = "neutral"  # "steep_smile", "gentle_smile", "call_skew", "put_skew", "flat"
    mean_reversion_signal: str = "neutral"  # "revert_to_mean", "widen", "hold"
    
    # 定價異常檢測
    pricing_anomalies: List[Dict] = field(default_factory=list)  # 異常行使價
    anomaly_count: int = 0
    
    # 交易建議
    trading_recommendations: List[str] = field(default_factory=list)
    recommendation_confidence: float = 0.0  # 0-1
    
    # 數據質量標記
    data_quality: str = "sufficient"  # "sufficient", "insufficient"
    data_quality_reason: str = ""
    valid_data_points: int = 0
    
    # 計算時間戳
    calculation_date: str = ""
    
    def to_dict(self) -> Dict:
        return {
            'atm_strike': round(self.atm_strike, 2),
            'atm_iv': round(self.atm_iv * 100, 2) if self.atm_iv is not None else None,
            'current_price': round(self.current_price, 2),
            'skew': round(self.skew * 100, 2) if self.skew is not None else None,
            'skew_type': self.skew_type,
            'skew_25delta': round(self.skew_25delta * 100, 2) if self.skew_25delta is not None else None,
            'skew_25delta_status': self.skew_25delta_status,
            'skew_basis': '10_percent_otm_price_distance',
            'smile_curve': round(self.smile_curve * 100, 2),
            'smile_shape': self.smile_shape,
            'smile_steepness': round(self.smile_steepness, 3),
            'call_ivs': [(round(s, 2), round(iv * 100, 2)) for s, iv in self.call_ivs],
            'put_ivs': [(round(s, 2), round(iv * 100, 2)) for s, iv in self.put_ivs],
            'moneyness_buckets': [b.to_dict() for b in self.moneyness_buckets],
            'call_iv_mean': round(self.call_iv_mean * 100, 2),
            'call_iv_std': round(self.call_iv_std * 100, 2),
            'put_iv_mean': round(self.put_iv_mean * 100, 2),
            'put_iv_std': round(self.put_iv_std * 100, 2),
            'iv_environment': self.iv_environment,
            'mean_reversion_signal': self.mean_reversion_signal,
            'pricing_anomalies': self.pricing_anomalies,
            'anomaly_count': self.anomaly_count,
            'trading_recommendations': self.trading_recommendations,
            'recommendation_confidence': round(self.recommendation_confidence, 2),
            'data_quality': self.data_quality,
            'data_quality_reason': self.data_quality_reason,
            'valid_data_points': self.valid_data_points,
            'calculation_date': self.calculation_date
        }


class VolatilitySmileAnalyzer:
    """
    波動率微笑分析器
    
    分析期權鏈中的隱含波動率分布，識別定價模式和異常
    """
    
    # 定價異常閾值
    ANOMALY_THRESHOLD = 0.05  # 偏離標準差超過 5%
    
    # Moneyness 分組
    MONEYNESS_GROUPS = [
        (0.80, "Deep OTM"),      # 深度 OTM
        (0.90, "OTM"),           # OTM
        (0.95, "Near ATM"),      # 接近 ATM
        (1.00, "ATM"),           # ATM
        (1.05, "Near ATM"),      # 接近 ATM
        (1.10, "OTM"),           # OTM（Call）
        (1.20, "Deep OTM")       # 深度 OTM（Call）
    ]
    
    # IV 環境閾值
    STEEP_SMILE_THRESHOLD = 0.10  # 超過 10% 的微笑為陡峭
    FLAT_IV_THRESHOLD = 0.02      # 低於 2% 的傾斜為平坦
    
    def __init__(self):
        logger.info("* 波動率微笑分析器已初始化")
    
    def analyze_smile(
        self,
        option_chain: Dict[str, Any],
        current_price: float,
        time_to_expiration: float,
        risk_free_rate: float = 0.045
    ) -> VolatilitySmileResult:
        """
        分析期權鏈的波動率微笑
        
        參數:
            option_chain: 期權鏈數據 {'calls': [...], 'puts': [...]}
            current_price: 當前股價
            time_to_expiration: 到期時間（年）
            risk_free_rate: 無風險利率
        
        返回:
            VolatilitySmileResult: 分析結果
        """
        try:
            logger.info(f"開始波動率微笑分析...")
            logger.info(f"  當前股價: ${current_price:.2f}")
            logger.info(f"  到期時間: {time_to_expiration*365:.0f} 個日曆日")
            
            # 1. 提取 IV 數據
            calls_data = option_chain.get('calls', [])
            puts_data = option_chain.get('puts', [])
            
            if not calls_data or not puts_data:
                logger.warning("! 期權鏈數據不完整")
                return self._create_empty_result(current_price)
            
            # 2. 找到 ATM 行使價
            atm_strike = self._find_atm_strike(calls_data, current_price)
            if atm_strike is None:
                logger.warning("! 無法找到 ATM 行使價")
                return self._create_empty_result(current_price)
            
            # 3. 提取並標準化 IV
            call_ivs = self._extract_iv_data(calls_data, 'call')
            put_ivs = self._extract_iv_data(puts_data, 'put')
            
            # 檢查有效數據點數量
            total_valid_points = len(call_ivs) + len(put_ivs)
            
            if total_valid_points < 3 or not call_ivs or not put_ivs:
                logger.warning(f"! 有效 IV 點不足 ({total_valid_points} < 3)，無法生成完整分析")
                return self._create_insufficient_data_result(
                    current_price=current_price,
                    atm_strike=atm_strike,
                    valid_points=total_valid_points,
                    reason="雙側有效 IV 數據不足，無法生成完整波動率微笑曲線"
                )
            
            atm_iv = call_ivs.get(atm_strike, put_ivs.get(atm_strike))
            
            if atm_iv is None:
                logger.warning("! 無法獲取 ATM IV")
                return self._create_insufficient_data_result(
                    current_price, atm_strike, total_valid_points, '平值合約缺少有效 IV',
                )
            
            logger.info(f"  ATM 行使價: ${atm_strike:.2f}")
            logger.info(f"  ATM IV: {atm_iv*100:.2f}%")
            
            # 4. 創建結果對象
            result = VolatilitySmileResult(
                atm_strike=atm_strike,
                atm_iv=atm_iv,
                current_price=current_price,
                calculation_date=datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            )
            result.valid_data_points = total_valid_points
            
            # 5. 計算 IV Skew
            logger.info("  計算 IV Skew...")
            result.skew = self._calculate_skew(call_ivs, put_ivs, atm_strike, current_price)
            result.skew_type = self._classify_skew(result.skew)
            call_25_iv = self._interpolate_25_delta_iv(calls_data, sign=1)
            put_25_iv = self._interpolate_25_delta_iv(puts_data, sign=-1)
            if call_25_iv is not None and put_25_iv is not None:
                result.skew_25delta = put_25_iv - call_25_iv
                result.skew_25delta_status = 'available'
            
            logger.info(f"    Skew: {result.skew*100:.2f}% ({result.skew_type})")
            logger.info("    25 Delta Skew: %s", result.skew_25delta_status)
            
            # 6. 計算 IV Smile
            logger.info("  計算 IV Smile...")
            result.smile_curve = self._calculate_smile(call_ivs, put_ivs, atm_iv, current_price)
            result.smile_shape = self._classify_smile_shape(result.skew, result.smile_curve)
            result.smile_steepness = self._calculate_smile_steepness(call_ivs, put_ivs, atm_iv)
            
            logger.info(f"    Smile 曲線: {result.smile_curve*100:.2f}%")
            logger.info(f"    形狀: {result.smile_shape}")
            logger.info(f"    陡峭度: {result.smile_steepness:.3f}")
            
            # 7. 分層 IV 數據
            logger.info("  分層 IV 數據...")
            result.call_ivs = sorted(call_ivs.items())
            result.put_ivs = sorted(put_ivs.items())
            result.moneyness_buckets = self._create_moneyness_buckets(
                calls_data, puts_data, current_price, atm_strike
            )
            
            # 8. 計算 IV 統計
            logger.info("  計算 IV 統計...")
            call_iv_values = list(call_ivs.values())
            put_iv_values = list(put_ivs.values())
            
            result.call_iv_mean = sum(call_iv_values) / len(call_iv_values) if call_iv_values else 0
            result.call_iv_std = self._calculate_std(call_iv_values, result.call_iv_mean)
            result.put_iv_mean = sum(put_iv_values) / len(put_iv_values) if put_iv_values else 0
            result.put_iv_std = self._calculate_std(put_iv_values, result.put_iv_mean)
            
            logger.info(f"    Call IV: {result.call_iv_mean*100:.2f}% ± {result.call_iv_std*100:.2f}%")
            logger.info(f"    Put IV: {result.put_iv_mean*100:.2f}% ± {result.put_iv_std*100:.2f}%")
            
            # 9. 評估 IV 環境
            logger.info("  評估 IV 環境...")
            result.iv_environment = self._assess_iv_environment(
                result.smile_steepness, result.skew, result.smile_shape
            )
            logger.info(f"    環境: {result.iv_environment}")
            
            # 10. 檢測定價異常
            logger.info("  檢測定價異常...")
            result.pricing_anomalies = self._detect_pricing_anomalies(
                call_ivs, put_ivs, atm_iv, result.call_iv_std, result.put_iv_std
            )
            result.anomaly_count = len(result.pricing_anomalies)
            
            if result.anomaly_count > 0:
                logger.warning(f"    發現 {result.anomaly_count} 個定價異常")
            
            # 11. 生成交易建議
            logger.info("  生成交易建議...")
            result.trading_recommendations, result.recommendation_confidence = \
                self._generate_recommendations(result)
            
            logger.info(f"* 波動率微笑分析完成")
            return result
            
        except Exception as e:
            logger.error(f"x 波動率微笑分析失敗: {e}")
            import traceback
            traceback.print_exc()
            return self._create_empty_result(current_price)
    
    def _find_atm_strike(self, options: List[Dict], current_price: float) -> Optional[float]:
        """
        找到最接近當前股價的 ATM 行使價
        """
        try:
            min_distance = float('inf')
            atm_strike = None
            
            for opt in options:
                strike = opt.get('strike', 0)
                distance = abs(strike - current_price)
                
                if distance < min_distance:
                    min_distance = distance
                    atm_strike = strike
            
            return atm_strike if atm_strike is not None else None
        except Exception as e:
            logger.error(f"找到 ATM 行使價失敗: {e}")
            return None
    
    def _extract_iv_data(self, options: List[Dict], option_type: str) -> Dict[float, float]:
        """
        提取期權鏈的 IV 數據
        
        返回: {strike: iv, ...}
        """
        iv_data = {}
        
        for opt in options:
            strike = opt.get('strike', 0)
            
            # 過濾異常 IV
            iv_normalized = self._option_iv_decimal(opt)
            if iv_normalized is not None and 0.01 <= iv_normalized <= 5.0:
                iv_data[strike] = iv_normalized
        
        return iv_data
    
    def _calculate_skew(
        self,
        call_ivs: Dict[float, float],
        put_ivs: Dict[float, float],
        atm_strike: float,
        current_price: float
    ) -> float:
        """
        計算 IV Skew
        
        Skew = IV(OTM Put) - IV(OTM Call)
        正值: Put IV > Call IV（看跌傾斜，股票典型）
        負值: Call IV > Put IV（看漲傾斜）
        """
        try:
            # 找到 10% OTM Put 和 Call 的行使價
            otm_put_strike = current_price * 0.90
            otm_call_strike = current_price * 1.10
            
            # 找最接近的行使價
            closest_put_iv = self._find_closest_iv(put_ivs, otm_put_strike)
            closest_call_iv = self._find_closest_iv(call_ivs, otm_call_strike)
            
            if closest_put_iv is not None and closest_call_iv is not None:
                skew = closest_put_iv - closest_call_iv
                return skew
            
            return 0.0
        except Exception as e:
            logger.debug(f"計算 Skew 失敗: {e}")
            return 0.0
    
    def _interpolate_25_delta_iv(self, options: List[Dict], *, sign: int) -> Optional[float]:
        """Interpolate IV between observed deltas on the same side."""
        target = 0.25
        points = []
        for row in options:
            iv = self._option_iv_decimal(row)
            try:
                delta = sign * float(row.get('delta'))
            except (TypeError, ValueError):
                continue
            if iv is not None and 0.01 <= iv <= 5.0 and 0 < delta < 1:
                points.append((delta, iv))

        lower = max((point for point in points if point[0] <= target), default=None)
        upper = min((point for point in points if point[0] >= target), default=None)
        if lower is None or upper is None:
            return None
        if lower[0] == upper[0]:
            return (lower[1] + upper[1]) / 2
        weight = (target - lower[0]) / (upper[0] - lower[0])
        return lower[1] + weight * (upper[1] - lower[1])
    
    def _calculate_smile(
        self,
        call_ivs: Dict[float, float],
        put_ivs: Dict[float, float],
        atm_iv: float,
        current_price: float
    ) -> float:
        """
        計算 IV Smile
        
        Smile = (IV(OTM Put) + IV(OTM Call)) / 2 - IV(ATM)
        正值: 兩邊 IV > ATM IV（微笑形狀）
        負值: 兩邊 IV < ATM IV（反向微笑，罕見）
        """
        try:
            # 找 10% OTM 的 IV
            otm_put_iv = self._find_closest_iv(put_ivs, current_price * 0.90)
            otm_call_iv = self._find_closest_iv(call_ivs, current_price * 1.10)
            
            if otm_put_iv is not None and otm_call_iv is not None:
                smile = (otm_put_iv + otm_call_iv) / 2 - atm_iv
                return smile
            
            return 0.0
        except Exception as e:
            logger.debug(f"計算 Smile 失敗: {e}")
            return 0.0
    
    def _classify_skew(self, skew: float) -> str:
        """
        分類 IV Skew
        """
        if skew > 0.03:  # 超過 3%
            return "put_skew"
        elif skew < -0.03:
            return "call_skew"
        else:
            return "neutral"
    
    def _classify_smile_shape(self, skew: float, smile_curve: float) -> str:
        """
        分類微笑形狀
        """
        # 如果 Smile > 0 且 |Skew| 較小 -> Smile
        # 如果 Smile > 0 且 |Skew| 較大 -> Smirk (Smile + Skew)
        # 如果 Smile ≈ 0 -> Skew
        # 如果都接近 0 -> Flat
        
        if abs(smile_curve) < 0.01 and abs(skew) < 0.02:
            return "flat"
        elif abs(skew) > 0.05:
            return "skew"
        elif smile_curve > 0.05:
            if abs(skew) > 0.02:
                return "smirk"
            else:
                return "smile"
        else:
            return "neutral"
    
    def _calculate_smile_steepness(self, call_ivs: Dict, put_ivs: Dict, atm_iv: float) -> float:
        """
        計算微笑陡峭度 (0-1)
        
        陡峭度 = max(|IV - ATM_IV| / ATM_IV)
        """
        try:
            if atm_iv == 0:
                return 0.0
            
            all_ivs = list(call_ivs.values()) + list(put_ivs.values())
            
            # 計算最大偏離
            max_dev = max(abs(iv - atm_iv) / atm_iv for iv in all_ivs) if all_ivs else 0
            
            # 標準化到 0-1
            steepness = min(1.0, max_dev)
            return steepness
        except Exception as e:
            logger.debug(f"計算陡峭度失敗: {e}")
            return 0.0
    
    def _create_moneyness_buckets(
        self,
        calls_data: List[Dict],
        puts_data: List[Dict],
        current_price: float,
        atm_strike: float
    ) -> List[MoneynessBucket]:
        """
        按 Moneyness 分組期權數據
        """
        buckets = []
        
        try:
            # 構建 strike -> option 的映射
            call_map = {opt.get('strike'): opt for opt in calls_data}
            put_map = {opt.get('strike'): opt for opt in puts_data}
            
            # 為每個 Moneyness 層級創建 bucket
            for moneyness_pct, label in self.MONEYNESS_GROUPS:
                target_strike = current_price * moneyness_pct
                
                # 找最接近的 Call 和 Put
                closest_call = self._find_closest_option(call_map, target_strike)
                closest_put = self._find_closest_option(put_map, target_strike)
                
                if closest_call is not None or closest_put is not None:
                    strikes = []
                    call_iv = None
                    put_iv = None
                    call_volume = 0
                    put_volume = 0
                    
                    if closest_call:
                        c_iv_dec = self._option_iv_decimal(closest_call)
                        call_iv = c_iv_dec
                        call_volume = closest_call.get('volume', 0) or 0
                        strikes.append(closest_call.get('strike'))
                    
                    if closest_put:
                        p_iv_dec = self._option_iv_decimal(closest_put)
                        put_iv = p_iv_dec
                        put_volume = closest_put.get('volume', 0) or 0
                        strikes.append(closest_put.get('strike'))
                    
                    # 計算平均 IV
                    iv_values = [iv for iv in [call_iv, put_iv] if iv is not None]
                    avg_iv = sum(iv_values) / len(iv_values) if iv_values else None
                    
                    bucket = MoneynessBucket(
                        moneyness_pct=moneyness_pct,
                        strikes=strikes,
                        call_iv=call_iv,
                        put_iv=put_iv,
                        avg_iv=avg_iv,
                        call_volume=call_volume,
                        put_volume=put_volume
                    )
                    buckets.append(bucket)
            
            return buckets
        except Exception as e:
            logger.debug(f"創建 Moneyness Buckets 失敗: {e}")
            return []
    
    def _find_closest_iv(
        self,
        iv_data: Dict[float, float],
        target_strike: float,
        max_distance_pct: float = 0.05,
    ) -> Optional[float]:
        """
        找到最接近目標行使價的 IV（H-19: 強制最大相對距離上限，避免稀疏鏈把 ATM 錯當 10% OTM）
        """
        if not iv_data or target_strike <= 0:
            return None
        
        min_distance = float('inf')
        closest_iv = None
        max_abs_dist = abs(target_strike) * max(0.0, float(max_distance_pct))
        
        for strike, iv in iv_data.items():
            distance = abs(strike - target_strike)
            if distance < min_distance and (max_distance_pct <= 0 or distance <= max_abs_dist):
                min_distance = distance
                closest_iv = iv
        
        return closest_iv
    
    def _find_closest_option(
        self,
        option_map: Dict,
        target_strike: float,
        max_distance_pct: float = 0.05,
    ) -> Optional[Dict]:
        """
        找到最接近目標行使價的期權（H-19: 強制相對距離上限）
        """
        if not option_map or target_strike <= 0:
            return None
        
        min_distance = float('inf')
        closest_option = None
        max_abs_dist = abs(target_strike) * max(0.0, float(max_distance_pct))
        
        for strike, opt in option_map.items():
            if strike is None:
                continue
            distance = abs(strike - target_strike)
            if distance < min_distance and (max_distance_pct <= 0 or distance <= max_abs_dist):
                min_distance = distance
                closest_option = opt
        
        return closest_option
    
    def _normalize_iv(self, iv_raw: float) -> Optional[float]:
        """
        標準化 IV 為小數形式
        """
        if iv_raw is None or iv_raw == 0:
            return None
        
        return decimal_vol(iv_raw)

    def _option_iv_decimal(self, option: Dict[str, Any]) -> Optional[float]:
        """Return explicit option IV in decimal units, or None if no IV field exists."""
        source = option.get('iv_source_effective') or option.get('iv_source')
        if str(source).lower() == 'default' or option.get('iv_converged') is False:
            return None
        iv_decimal = option.get('implied_volatility_decimal')
        if iv_decimal is not None:
            try:
                value = float(iv_decimal)
            except (TypeError, ValueError):
                return None
            return value if 0 < value <= 5.0 else None

        iv_percent = option.get('implied_volatility_percent')
        if iv_percent is not None:
            return decimal_vol(iv_percent, explicit_percent=True)

        iv_raw = option.get('impliedVolatility', option.get('implied_volatility'))
        if iv_raw is None:
            return None

        return decimal_vol(iv_raw)
    
    def _calculate_std(self, values: List[float], mean: float) -> float:
        """
        計算標準差
        """
        if len(values) <= 1:
            return 0.0
        
        variance = sum((v - mean) ** 2 for v in values) / (len(values) - 1)
        return math.sqrt(variance)
    
    def _assess_iv_environment(self, steepness: float, skew: float, smile_shape: str) -> str:
        """
        評估 IV 環境類型
        """
        if steepness > self.STEEP_SMILE_THRESHOLD:
            if smile_shape == "smile":
                return "steep_smile"
            return "put_skew" if skew > 0 else "call_skew"
        elif abs(skew) < self.FLAT_IV_THRESHOLD:
            return "flat_iv"
        elif skew > 0:
            return "put_skew"
        else:
            return "call_skew"
    
    def _detect_pricing_anomalies(
        self,
        call_ivs: Dict[float, float],
        put_ivs: Dict[float, float],
        atm_iv: float,
        call_std: float,
        put_std: float
    ) -> List[Dict]:
        """
        檢測定價異常（H-19 修復）：
        先對同側微笑曲線以平滑多項式（線性/二次）擬合正常偏斜，再檢查殘差尖峰，
        避免把正常的美股 Put Skew 誤報為高嚴重度套利異常。
        """
        import numpy as np
        anomalies = []

        def _scan_side(side_ivs: Dict[float, float], side_name: str) -> None:
            if len(side_ivs) < 4:
                return
            items = sorted((float(k), float(v)) for k, v in side_ivs.items() if k > 0 and v > 0)
            if len(items) < 4:
                return
            strikes = np.array([k for k, _ in items], dtype=float)
            ivs = np.array([v for _, v in items], dtype=float)
            deg = 2 if len(items) >= 5 else 1
            x_log = np.log(strikes / float(np.median(strikes)))
            # Leave-one-out residual check so a single genuine outlier doesn't pull the fit
            for i in range(len(items)):
                mask = np.ones(len(items), dtype=bool)
                mask[i] = False
                if np.sum(mask) <= deg:
                    continue
                coeffs = np.polyfit(x_log[mask], ivs[mask], deg=min(deg, int(np.sum(mask)) - 1))
                expected_iv = float(np.polyval(coeffs, x_log[i]))
                other_fit = np.polyval(coeffs, x_log[mask])
                other_res = ivs[mask] - other_fit
                res_std = float(np.std(other_res, ddof=1)) if len(other_res) > 1 else 0.0
                residual = abs(float(ivs[i]) - expected_iv)
                # Require both absolute (>3 vol pts) and relative (>2.5 sigma of curve noise) dislocation
                cutoff = max(0.03, 2.5 * res_std)
                if residual > cutoff:
                    z_dev = residual / max(res_std, 0.01)
                    anomalies.append({
                        'strike': round(float(strikes[i]), 2),
                        'type': side_name,
                        'iv': round(float(ivs[i]) * 100, 2),
                        'expected_smile_iv': round(expected_iv * 100, 2),
                        'residual_vol_pts': round(residual * 100, 2),
                        'deviation_std': round(z_dev, 2),
                        'severity': 'high' if residual > max(0.06, 4.0 * res_std) else 'medium',
                    })

        try:
            _scan_side(call_ivs, 'call')
            _scan_side(put_ivs, 'put')
            return anomalies
        except Exception as e:
            logger.debug(f"檢測定價異常失敗: {e}")
            return []
    
    def _generate_recommendations(self, result: VolatilitySmileResult) -> Tuple[List[str], float]:
        """
        生成交易建議
        
        返回: (建議列表, 信心度 0-1)
        """
        recommendations = []
        confidence = 0.5
        
        try:
            # 基於 IV 環境的建議
            if result.iv_environment == "steep_smile":
                recommendations.append("IV 微笑陡峭 - 考慮 Strangle/Straddle 策略")
                confidence = 0.7
            elif result.iv_environment == "put_skew":
                recommendations.append("看跌傾斜（股票典型）- Put 定價相對較高")
                recommendations.append("考慮 Call Spread 或 Call Ratio Spread")
                confidence = 0.75
            elif result.iv_environment == "call_skew":
                recommendations.append("看漲傾斜（Call IV 相對高於 Put IV，常見於商品/逼空股）")
                recommendations.append("考慮 Put Spread 或 Put Ratio Spread")
                confidence = 0.75
            elif result.iv_environment == "flat_iv":
                recommendations.append("IV 環境平坦 - 方向性策略可行")
                confidence = 0.65
            
            # 基於定價異常的建議
            if result.anomaly_count > 0:
                high_severity = sum(1 for a in result.pricing_anomalies if a.get('severity') == 'high')
                if high_severity > 0:
                    recommendations.append(f"檢測到 {high_severity} 個定價異常 - 尋找套利機會")
                    confidence = min(0.9, confidence + 0.15)
            
            # 基於 Skew 的建議
            if abs(result.skew) > 0.10:
                if result.skew > 0:
                    recommendations.append("Put IV 遠高於 Call IV - 考慮買入 Call / 賣出 Put")
                else:
                    recommendations.append("Call IV 遠高於 Put IV - 考慮買入 Put / 賣出 Call")
                confidence = min(0.9, confidence + 0.1)
            
            # 基於 Smile 的建議
            if result.smile_curve > 0.08:
                recommendations.append("IV 微笑明顯 - 雙邊期權溢價較高，適合 Iron Butterfly")
                confidence = 0.75
            
            if not recommendations:
                recommendations.append("IV 環境普通 - 根據技術分析進行交易")
                confidence = 0.5
            
            return recommendations, min(1.0, confidence)
        except Exception as e:
            logger.debug(f"生成建議失敗: {e}")
            return ["無法生成建議"], 0.3
    
    def _create_empty_result(self, current_price: float) -> VolatilitySmileResult:
        """
        創建空結果
        """
        return self._create_insufficient_data_result(
            current_price, None, 0, '缺少可用期權鏈或有效 IV',
        )
    
    def _create_insufficient_data_result(
        self,
        current_price: float,
        atm_strike: Optional[float],
        valid_points: int,
        reason: str
    ) -> VolatilitySmileResult:
        """
        創建數據不足的結果
        
        參數:
            current_price: 當前股價
            atm_strike: ATM 行使價（如果可用）
            valid_points: 有效數據點數量
            reason: 數據不足的原因
        
        返回:
            VolatilitySmileResult: 標註數據不足的結果
        """
        result = VolatilitySmileResult(
            atm_strike=atm_strike or current_price,
            atm_iv=None,
            current_price=current_price,
            calculation_date=datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        )
        result.iv_environment = '⚪ 數據不足'
        result.trading_recommendations = [f"⚠️ {reason}"]
        result.recommendation_confidence = 0.0
        
        # 添加數據質量標記
        result.data_quality = 'insufficient'
        result.data_quality_reason = reason
        result.valid_data_points = valid_points
        
        return result
