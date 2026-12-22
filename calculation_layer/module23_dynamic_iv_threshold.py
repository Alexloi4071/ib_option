#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Module 23: 動態IV閾值計算

功能:
1. 基於股票52週IV範圍動態調整閾值
2. 計算75th percentile為高閾值，25th percentile為低閾值
3. 數據不足時降級到靜態閾值（VIX ± 10%）
4. 增強金曹12監察崗位的IV判斷能力

來源: 金曹《期權制勝》崗位3 IV監察 + 美股期權市場最佳實踐

作者: Kiro
日期: 2025-11-25
版本: 1.0.0
"""

import logging
import numpy as np
import pandas as pd
from dataclasses import dataclass
from typing import Dict, Optional, Union, List
from datetime import datetime

# 導入統一的數據標準化工具
try:
    from utils.data_normalization import normalize_numeric_value, is_valid_numeric
except ImportError:
    # 回退實現
    def normalize_numeric_value(value, default=None):
        if value is None:
            return default
        if isinstance(value, float) and (np.isnan(value) or np.isinf(value)):
            return default
        return value
    def is_valid_numeric(value):
        if value is None:
            return False
        if isinstance(value, float) and (np.isnan(value) or np.isinf(value)):
            return False
        return True

logger = logging.getLogger(__name__)


@dataclass
class IVThresholdResult:
    """IV閾值計算結果"""
    current_iv: Optional[float]
    high_threshold: Optional[float]
    low_threshold: Optional[float]
    median_iv: Optional[float]
    status: str  # '高於歷史水平', '低於歷史水平', '正常範圍', 'unavailable'
    data_quality: str  # 'sufficient', 'limited', 'insufficient'
    historical_days: int
    calculation_date: str
    
    # 額外信息
    percentile_75: Optional[float] = None
    percentile_25: Optional[float] = None
    iv_min: Optional[float] = None
    iv_max: Optional[float] = None
    
    # 新增: 可靠性標記和警告 (Requirements 5.1, 5.4)
    reliability: str = 'unknown'  # 'reliable', 'moderate', 'unreliable', 'unavailable'
    warning: Optional[str] = None  # 數據不足警告
    
    def to_dict(self) -> Dict:
        result = {
            'current_iv': round(self.current_iv, 2) if self.current_iv is not None else None,
            'high_threshold': round(self.high_threshold, 2) if self.high_threshold is not None else None,
            'low_threshold': round(self.low_threshold, 2) if self.low_threshold is not None else None,
            'median_iv': round(self.median_iv, 2) if self.median_iv is not None else None,
            'status': self.status,
            'data_quality': self.data_quality,
            'historical_days': self.historical_days,
            'calculation_date': self.calculation_date,
            'percentile_75': round(self.percentile_75, 2) if self.percentile_75 is not None else None,
            'percentile_25': round(self.percentile_25, 2) if self.percentile_25 is not None else None,
            'iv_min': round(self.iv_min, 2) if self.iv_min is not None else None,
            'iv_max': round(self.iv_max, 2) if self.iv_max is not None else None,
            'reliability': self.reliability
        }
        if self.warning:
            result['warning'] = self.warning
        return result


class DynamicIVThresholdCalculator:
    """
    動態IV閾值計算器
    
    基於金曹《期權制勝》崗位3 IV監察，整合美股期權市場最佳實踐，
    使用歷史IV數據動態計算閾值，而非使用固定閾值。
    
    判斷標準:
    - 高閾值: 75th percentile of historical IV
    - 低閾值: 25th percentile of historical IV
    - 數據不足時: 使用 VIX ± 10% 作為靜態閾值
    
    最低數據要求: 200個交易日（約10個月）
    推薦數據量: 252個交易日（1年）
    
    數據質量評估 (Requirements 5.1, 5.4):
    - sufficient: >= 252 天 (1年完整數據)
    - limited: 60-251 天 (部分數據)
    - insufficient: < 60 天 (數據不足)
    
    可靠性標記:
    - reliable: 數據充足，結果可靠
    - moderate: 數據有限，結果需謹慎參考
    - unreliable: 數據不足，建議謹慎使用
    """
    
    # 最低數據要求
    MIN_DATA_POINTS = 200
    RECOMMENDED_DATA_POINTS = 252
    
    # 數據質量閾值 (Requirements 5.1, 5.4)
    SUFFICIENT_DATA_DAYS = 252  # 1年完整數據
    LIMITED_DATA_DAYS = 60      # 最低可用數據
    
    # 靜態閾值偏移量
    STATIC_THRESHOLD_OFFSET = 10.0  # VIX ± 10%
    
    def __init__(self):
        logger.info("* 動態IV閾值計算器已初始化")
    
    def _assess_data_quality(self, data_days: int) -> tuple:
        """
        評估歷史數據質量 (Requirements 5.1, 5.4)
        
        參數:
            data_days: 歷史數據天數
        
        返回:
            tuple: (data_quality, reliability, warning)
            - data_quality: 'sufficient', 'limited', 'insufficient'
            - reliability: 'reliable', 'moderate', 'unreliable'
            - warning: 警告信息或 None
        """
        if data_days >= self.SUFFICIENT_DATA_DAYS:
            # 數據充足 (>= 252 天)
            return ('sufficient', 'reliable', None)
        elif data_days >= self.LIMITED_DATA_DAYS:
            # 數據有限 (60-251 天)
            warning = f"歷史數據僅 {data_days} 天（建議 252 天），IV Rank 結果需謹慎參考"
            return ('limited', 'moderate', warning)
        else:
            # 數據不足 (< 60 天)
            warning = f"歷史數據僅 {data_days} 天（少於 60 天），IV Rank 標記為「不可靠」，建議謹慎使用"
            return ('insufficient', 'unreliable', warning)
    
    def calculate_thresholds(
        self,
        current_iv: Optional[float],
        historical_iv: Optional[Union[pd.Series, List[float], np.ndarray]] = None,
        vix: Optional[float] = None
    ) -> IVThresholdResult:
        """
        計算動態IV閾值
        
        參數:
            current_iv: 當前IV（百分比形式，如 25.5 表示 25.5%）；缺值則回傳 unavailable
            historical_iv: 歷史IV數據（過去252天）
            vix: VIX指數（用於靜態閾值降級；缺值不預設 20.0 — H-01）
        
        返回:
            IVThresholdResult: 閾值計算結果
        """
        calculation_date = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        try:
            logger.info(f"開始動態IV閾值計算...")
            if current_iv is None or not is_valid_numeric(current_iv) or float(current_iv) <= 0:
                return IVThresholdResult(
                    current_iv=None,
                    high_threshold=None,
                    low_threshold=None,
                    median_iv=None,
                    status='unavailable',
                    data_quality='insufficient',
                    historical_days=0,
                    calculation_date=calculation_date,
                    reliability='unavailable',
                    warning='缺少有效 current_iv，無法計算 IV 閾值',
                )
            
            # 優先使用顯式單位參數；僅在未提供單位時回退至舊有 < 1.0 小數推斷並記錄警告
            explicit_unit = None
            if hasattr(self, '_explicit_iv_unit'):
                explicit_unit = self._explicit_iv_unit
            if explicit_unit == 'decimal':
                current_iv = float(current_iv) * 100.0
            elif explicit_unit == 'percent':
                current_iv = float(current_iv)
            elif current_iv < 1.0:
                current_iv = current_iv * 100.0
                logger.info("  當前IV格式轉換: 小數 -> 百分比（建議改傳顯式 unit='decimal'/'percent'）")
            elif current_iv <= 5.0:
                logger.warning(
                    "  當前IV %.4f 處於歧義區間 (1.0–5.0)：無顯式單位時按百分比處理，若原值為高IV小數請改用 strict_decimal_vol(unit='decimal')",
                    float(current_iv),
                )
            
            logger.info(f"  當前IV: {current_iv:.2f}%")
            
            # 檢查歷史數據是否存在
            if historical_iv is None or len(historical_iv) == 0:
                logger.info(f"  無歷史數據，使用靜態閾值")
                return self._calculate_static_thresholds(current_iv, vix, calculation_date)
            
            # 轉換為 numpy array
            if isinstance(historical_iv, pd.Series):
                iv_data = historical_iv.dropna().values
            elif isinstance(historical_iv, list):
                iv_data = np.array([x for x in historical_iv if x is not None and not np.isnan(x)])
            else:
                iv_data = historical_iv[~np.isnan(historical_iv)]
            
            # 檢查有效數據量 (Requirements 5.1, 5.4)
            # 少於 60 天使用靜態閾值，60-251 天使用動態閾值但標記為 limited
            if len(iv_data) < self.LIMITED_DATA_DAYS:
                logger.info(f"  有效數據不足 ({len(iv_data)} < {self.LIMITED_DATA_DAYS})，使用靜態閾值")
                return self._calculate_static_thresholds(current_iv, vix, calculation_date)
            
            # 計算動態閾值
            return self._calculate_dynamic_thresholds(current_iv, iv_data, calculation_date)
            
        except Exception as e:
            logger.error(f"x 動態IV閾值計算失敗: {e}")
            # 降級到靜態閾值
            return self._calculate_static_thresholds(current_iv, vix, datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
    
    def _calculate_dynamic_thresholds(
        self,
        current_iv: float,
        iv_data: np.ndarray,
        calculation_date: str
    ) -> IVThresholdResult:
        """計算動態閾值（基於歷史數據）"""
        
        # 修復：檢測並轉換歷史 IV 數據格式
        # 如果數據是小數形式（如 0.25 表示 25%），轉換為百分比形式
        # 判斷標準：如果中位數 < 1.0，則認為是小數形式
        median_check = float(np.median(iv_data))
        if median_check < 1.0:
            # 小數形式，轉換為百分比
            iv_data = iv_data * 100.0
            logger.info(f"  歷史IV數據格式轉換: 小數 -> 百分比 (中位數: {median_check:.4f} -> {median_check*100:.2f}%)")
        
        # 計算百分位數
        percentile_75 = float(np.percentile(iv_data, 75))
        percentile_25 = float(np.percentile(iv_data, 25))
        median_iv = float(np.median(iv_data))
        iv_min = float(np.min(iv_data))
        iv_max = float(np.max(iv_data))
        
        # 設定閾值
        high_threshold = percentile_75
        low_threshold = percentile_25
        
        # 判斷當前IV狀態
        if current_iv > high_threshold:
            status = "高於歷史水平"
            logger.info(f"  狀態: {status} (IV {current_iv:.2f}% > 75th {high_threshold:.2f}%)")
        elif current_iv < low_threshold:
            status = "低於歷史水平"
            logger.info(f"  狀態: {status} (IV {current_iv:.2f}% < 25th {low_threshold:.2f}%)")
        else:
            status = "正常範圍"
            logger.info(f"  狀態: {status} (IV {current_iv:.2f}% 在 {low_threshold:.2f}%-{high_threshold:.2f}% 範圍內)")
        
        # 評估數據質量 (Requirements 5.1, 5.4)
        data_days = len(iv_data)
        data_quality, reliability, warning = self._assess_data_quality(data_days)
        
        result = IVThresholdResult(
            current_iv=current_iv,
            high_threshold=high_threshold,
            low_threshold=low_threshold,
            median_iv=median_iv,
            status=status,
            data_quality=data_quality,
            historical_days=data_days,
            calculation_date=calculation_date,
            percentile_75=percentile_75,
            percentile_25=percentile_25,
            iv_min=iv_min,
            iv_max=iv_max,
            reliability=reliability,
            warning=warning
        )
        
        logger.info(f"* 動態IV閾值計算完成")
        logger.info(f"  高閾值 (75th): {high_threshold:.2f}%")
        logger.info(f"  低閾值 (25th): {low_threshold:.2f}%")
        logger.info(f"  歷史數據: {data_days} 天")
        logger.info(f"  數據質量: {data_quality}, 可靠性: {reliability}")
        if warning:
            logger.warning(f"  ⚠️ {warning}")
        
        return result
    
    def _calculate_static_thresholds(
        self,
        current_iv: Optional[float],
        vix: Optional[float],
        calculation_date: str
    ) -> IVThresholdResult:
        """
        計算靜態閾值（基於VIX）；缺少有效 VIX 時不偽造預設 20.0 (H-01)。
        """
        if vix is None or not is_valid_numeric(vix) or float(vix) <= 0:
            warning = "歷史數據不足且缺少有效 VIX，無法計算靜態 IV 閾值"
            logger.warning(f"  ! {warning}")
            return IVThresholdResult(
                current_iv=current_iv,
                high_threshold=None,
                low_threshold=None,
                median_iv=None,
                status='unavailable',
                data_quality='insufficient',
                historical_days=0,
                calculation_date=calculation_date,
                reliability='unavailable',
                warning=warning,
            )
        if current_iv is None or not is_valid_numeric(current_iv) or float(current_iv) <= 0:
            return IVThresholdResult(
                current_iv=None,
                high_threshold=None,
                low_threshold=None,
                median_iv=None,
                status='unavailable',
                data_quality='insufficient',
                historical_days=0,
                calculation_date=calculation_date,
                reliability='unavailable',
                warning='缺少有效 current_iv，無法計算靜態 IV 閾值',
            )
        
        # 歷史數據不足時，不以 current_iv 自身反推 high_threshold（避免 high_threshold == current_iv 塌陷）
        if vix is None or not is_valid_numeric(vix) or float(vix) <= 0:
            return IVThresholdResult(
                current_iv=float(current_iv),
                high_threshold=None,
                low_threshold=None,
                median_iv=None,
                status='unavailable',
                data_quality='insufficient',
                historical_days=0,
                calculation_date=calculation_date,
                reliability='unavailable',
                warning='歷史 IV 數據與有效 VIX 皆不足，無法計算靜態閾值',
            )
        base_iv = float(vix)
        high_threshold = base_iv * 1.25
        low_threshold = max(5.0, base_iv * 0.75)
        median_iv = base_iv
        
        # 判斷當前IV狀態
        if current_iv > high_threshold:
            status = "HIGH (高於VIX基準)"
        elif current_iv < low_threshold:
            status = "LOW (低於VIX基準)"
        else:
            status = "NORMAL (VIX基準範圍內)"
        
        # 靜態閾值時，數據質量為 insufficient，可靠性為 unreliable (Requirements 5.4)
        warning = "歷史數據不足，VIX 僅為大盤指數參考（不可直接等同個股 IV 基準），IV Rank 標記為「不可靠」；建議改以個股 IV/HV 評估"
        
        result = IVThresholdResult(
            current_iv=current_iv,
            high_threshold=high_threshold,
            low_threshold=low_threshold,
            median_iv=median_iv,
            status=status,
            data_quality='insufficient',
            historical_days=0,
            calculation_date=calculation_date,
            percentile_75=high_threshold,
            percentile_25=low_threshold,
            iv_min=low_threshold,
            iv_max=high_threshold,
            reliability='unreliable',
            warning=warning
        )
        
        logger.info(f"* 靜態IV閾值計算完成 (基於VIX {vix:.2f}%, 當前IV {current_iv:.2f}%)")
        logger.info(f"  基準IV: {base_iv:.2f}%")
        logger.info(f"  高閾值: {high_threshold:.2f}% (基準 × 1.25)")
        logger.info(f"  低閾值: {low_threshold:.2f}% (基準 × 0.75)")
        logger.info(f"  狀態: {status}")
        logger.info(f"  數據質量: insufficient, 可靠性: unreliable")
        logger.warning(f"  ⚠️ {warning}")
        
        return result
    
    def get_trading_suggestion(self, result: IVThresholdResult) -> Dict:
        """
        根據IV閾值結果獲取交易建議
        
        參數:
            result: IVThresholdResult 閾值計算結果
        
        返回:
            Dict: 交易建議
        
        修復說明 (2025-12-07):
        - 統一處理動態閾值和靜態閾值的狀態判斷
        - 確保狀態和建議一致
        """
        if result.current_iv is None or result.high_threshold is None or result.low_threshold is None:
            return {
                'action': 'Unavailable',
                'reason': result.warning or '缺少有效 IV 或閾值基準',
                'strategies': [],
                'confidence': 'Unavailable',
            }
        # 統一判斷: 檢查是否高於高閾值或低於低閾值
        is_high = result.current_iv > result.high_threshold
        is_low = result.current_iv < result.low_threshold
        
        # 也檢查 status 字段（兼容動態閾值的狀態）
        status_is_high = "高於" in result.status or "HIGH" in result.status
        status_is_low = "低於" in result.status or "LOW" in result.status
        
        if is_high or status_is_high:
            return {
                'action': 'Short',
                'reason': f'當前IV {result.current_iv:.1f}% 高於閾值 {result.high_threshold:.1f}%',
                'strategies': ['Iron Condor', 'Short Straddle', 'Credit Spread'],
                'confidence': 'High' if result.data_quality == 'sufficient' else 'Medium'
            }
        elif is_low or status_is_low:
            return {
                'action': 'Long',
                'reason': f'當前IV {result.current_iv:.1f}% 低於閾值 {result.low_threshold:.1f}%',
                'strategies': ['Long Straddle', 'Debit Spread', 'Long Options'],
                'confidence': 'High' if result.data_quality == 'sufficient' else 'Medium'
            }
        else:
            return {
                'action': 'Neutral',
                'reason': f'當前IV {result.current_iv:.1f}% 在正常範圍 {result.low_threshold:.1f}%-{result.high_threshold:.1f}%',
                'strategies': ['Calendar Spread', 'Butterfly', '觀望'],
                'confidence': 'Low'
            }
