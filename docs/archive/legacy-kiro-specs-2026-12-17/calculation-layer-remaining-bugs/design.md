# Calculation Layer Remaining Bugs 修復設計

## Overview

本設計文檔針對 option trading system 計算層中發現的 7 個 bugs 提供修復方案。這些 bugs 分為兩類：
- **CRITICAL (5個)**: 會導致系統 crash 或給出錯誤交易建議的嚴重問題
- **MEDIUM (2個)**: 需要驗證和修復的邊緣情況處理問題

修復策略採用防禦性編程原則，在數據進入計算邏輯前進行驗證，對於缺失或無效數據返回明確的錯誤訊息而非使用可能誤導的預設值。

## Glossary

- **Bug_Condition (C)**: 觸發 bug 的輸入條件集合
- **Property (P)**: 修復後應具備的正確行為
- **Preservation**: 修復不應影響的現有正常功能
- **module26**: Long 期權分析模組 (`calculation_layer/module26_long_option_analysis.py`)
- **module6**: 對沖量計算模組 (`calculation_layer/module6_hedge_quantity.py`)
- **module36**: 流動性監控模組 (`calculation_layer/module36_liquidity.py`)
- **module25**: 波動率微笑分析模組 (`calculation_layer/module25_volatility_smile.py`)
- **module27**: 多到期日比較模組 (`calculation_layer/module27_multi_expiry_comparison.py`)
- **IV (Implied Volatility)**: 隱含波動率，可能以小數 (0.55) 或百分比 (55.0) 形式表示
- **Theta**: 期權時間衰減值，通常為負數
- **Delta**: 期權價格對標的資產價格變化的敏感度，範圍 0-1
- **ATM (At The Money)**: 行使價接近當前股價的期權


## Bug Details

### Bug 1: module26 預設值掩蓋數據缺漏

#### Bug Condition

module26 的 `analyze_long_call()` 和 `analyze_long_put()` 函數使用 `iv=0.0` 和 `theta=0.0` 作為預設值，導致當上游未提供這些參數時，系統無法區分「真實的零值」和「數據缺失」。

**Formal Specification:**
```
FUNCTION isBugCondition_Module26(input)
  INPUT: input of type FunctionCall to analyze_long_call/analyze_long_put
  OUTPUT: boolean
  
  RETURN (input.iv is NOT provided OR input.iv == 0.0)
         OR (input.theta is NOT provided OR input.theta == 0.0)
         OR (input.iv is provided AND 0 < input.iv <= 1.0)  # 小數形式 IV
END FUNCTION
```

#### Examples

- **Case 1 - IV 缺失**: 調用 `analyze_long_call(stock_price=100, strike_price=105, premium=3.5, days_to_expiration=30)` 未提供 `iv` 參數
  - 實際行為: 使用 `iv=0.0`，`_analyze_iv_for_long(0, 'call')` 判斷 `if iv < 20:` 為 True，返回「🟢 低 IV，適合買入」
  - 預期行為: 返回「數據不足，無法評估 IV」

- **Case 2 - Theta 缺失**: 調用時未提供 `theta` 參數
  - 實際行為: 使用 `theta=0.0`，計算 `daily_decay = abs(0.0) = 0`，返回「🟢 極低風險」
  - 預期行為: 返回「數據不足，無法評估 Theta 風險」

- **Case 3 - IV 小數形式**: 調用時提供 `iv=0.55` (表示 55%)
  - 實際行為: `_analyze_iv_for_long(0.55, 'call')` 判斷 `if iv < 20:` 為 True，錯誤地判定為「低 IV」
  - 預期行為: 正確識別為 55% IV，判定為「🔴 高 IV」

### Bug 2: module6 delta=0 時除零錯誤

#### Bug Condition

module6 的 `calculate_with_delta()` 函數在 line 155 執行除法運算時未檢查 delta 是否為零或接近零。

**Formal Specification:**
```
FUNCTION isBugCondition_Module6(input)
  INPUT: input of type FunctionCall to calculate_with_delta
  OUTPUT: boolean
  
  RETURN input.option_delta == 0.0
         OR abs(input.option_delta) < 1e-6
END FUNCTION
```

#### Examples

- **Case 1 - Delta 為零**: 調用 `calculate_with_delta(stock_quantity=1000, stock_price=100, option_delta=0.0)`
  - 實際行為: Line 155 執行 `hedge_contracts = int(1000 / (100 * 0.0))` 拋出 ZeroDivisionError
  - 預期行為: 拋出 ValueError("Delta 值過小或為零，無法計算對沖量")

- **Case 2 - 深度 OTM 期權**: IBKR 回傳深度 OTM Call 的 `delta=0.0001`
  - 實際行為: 計算 `hedge_contracts = int(1000 / (100 * 0.0001)) = 100000` 張合約（不合理）
  - 預期行為: 拋出 ValueError 提示 delta 值過小

### Bug 3: module36 volume=0 時除零錯誤

#### Bug Condition

module36 的 `calculate_acceleration_ratio()` 函數在計算加速比率時未處理 `volume_10min=0` 的情況。

**Formal Specification:**
```
FUNCTION isBugCondition_Module36(input)
  INPUT: input of type FunctionCall to calculate_acceleration_ratio
  OUTPUT: boolean
  
  RETURN input.volume_10min == 0
END FUNCTION
```

#### Examples

- **Case 1 - 盤前零成交量**: 調用 `calculate_acceleration_ratio(volume_3min=0, volume_10min=0)`
  - 實際行為: 計算 `rate_10min = 0 / 10.0 = 0`，然後 `acceleration_ratio = rate_3min / 0` 拋出 ZeroDivisionError
  - 預期行為: 早退返回 `0.0` 表示無加速

- **Case 2 - 低流動性期權**: 盤後交易時 `volume_3min=50, volume_10min=0`
  - 實際行為: ZeroDivisionError
  - 預期行為: 返回 `0.0`

**Note**: 檢查代碼發現 module36 在 line 229 已有 `if volume_10min == 0: return 0.0` 保護，此 bug 可能已修復。需驗證。


### Bug 4: module25 curve fitting 數據點不足

#### Bug Condition

module25 的 `analyze_smile()` 函數在處理低流動性期權鏈時，如果有效 IV 點少於 3 個，curve fitting 可能失敗或返回不可靠結果。

**Formal Specification:**
```
FUNCTION isBugCondition_Module25(input)
  INPUT: input of type OptionChain
  OUTPUT: boolean
  
  valid_iv_points = COUNT(option WHERE option.impliedVolatility > 0 AND option.impliedVolatility IS NOT None)
  
  RETURN valid_iv_points < 3
END FUNCTION
```

#### Examples

- **Case 1 - 低流動性期權鏈**: 期權鏈中只有 2 個期權有有效 IV 數據
  - 實際行為: scipy.optimize.curve_fit() 可能拋出異常或返回不可靠的擬合曲線
  - 預期行為: 跳過 curve fitting，返回簡化分析結果並標註「數據不足，無法生成完整波動率微笑曲線」

- **Case 2 - 大部分 IV 為 None**: 期權鏈有 10 個期權，但只有 1 個有 IV 數據
  - 實際行為: 無法生成有效的波動率微笑曲線
  - 預期行為: 返回錯誤訊息說明數據不足

**Note**: 檢查代碼發現 module25 未使用 scipy.optimize.curve_fit()，而是使用自定義的 `_calculate_smile()` 方法。需進一步檢查該方法的實現。

### Bug 5: module27 IV diff 計算缺 None 保護

#### Bug Condition

module27 在比較不同到期日的 IV 時，如果某個到期日的 IV 為 None，執行減法運算會拋出 TypeError。

**Formal Specification:**
```
FUNCTION isBugCondition_Module27(input)
  INPUT: input of type MultiExpirationComparison
  OUTPUT: boolean
  
  RETURN EXISTS expiration IN input.expiration_data WHERE
         (expiration.atm_call.impliedVolatility IS None
          OR expiration.atm_put.impliedVolatility IS None)
END FUNCTION
```

#### Examples

- **Case 1 - 遠期 IV 缺失**: 比較兩個到期日，近期 IV=0.45，遠期 IV=None
  - 實際行為: 計算 `iv_diff = None - 0.45` 拋出 TypeError: unsupported operand type(s) for -: 'NoneType' and 'float'
  - 預期行為: 檢測到 None，跳過該比較或返回 None，並在結果中標註「部分到期日 IV 數據缺失」

- **Case 2 - 兩個到期日都缺失**: 近期 IV=None，遠期 IV=None
  - 實際行為: TypeError
  - 預期行為: 返回 None 並標註數據缺失

**Note**: 檢查代碼發現 module27 的 `_analyze_single_expiration()` 在 line 175 有 `iv = option_data.get('impliedVolatility', 0)`，使用 0 作為預設值。這可能導致類似 module26 的問題。需檢查是否有直接的 IV 減法運算。


## Expected Behavior

### Preservation Requirements

**Unchanged Behaviors:**
- module26 處理完整有效數據時的分析結果必須保持不變
- module6 處理有效 delta 值 (0.1-1.0) 時的對沖量計算必須保持不變
- module36 處理正常成交量數據時的加速比率計算必須保持不變
- module25 處理高流動性期權鏈（10+ 有效 IV 點）時的波動率微笑分析必須保持不變
- module27 處理完整 IV 數據時的多到期日比較必須保持不變

**Scope:**
所有輸入數據完整且有效的正常情況應完全不受影響。修復僅針對邊緣情況和錯誤處理邏輯，不改變核心計算邏輯。

## Hypothesized Root Cause

基於代碼分析，各 bug 的根本原因如下：

### Bug 1 - module26 預設值問題

**Root Cause**: 函數簽名使用 `iv: float = 0.0` 和 `theta: float = 0.0` 作為預設值，這是一個設計缺陷。Python 無法區分「調用者明確傳入 0.0」和「調用者未傳入參數使用預設值」。

**Why it happens**:
1. 原始設計者可能認為 0.0 是「安全」的預設值
2. 未考慮到 0.0 在業務邏輯中有特殊含義（低 IV、無 Theta 衰減）
3. 未使用 `Optional[float] = None` 來明確表示「數據缺失」

**Additional Issue**: IV 可能以小數形式 (0.55) 或百分比形式 (55.0) 傳入，但 `_analyze_iv_for_long()` 未進行標準化。

### Bug 2 - module6 除零錯誤

**Root Cause**: `calculate_with_delta()` 函數在 line 155 執行除法前未驗證 delta 的有效性。

**Why it happens**:
1. 函數有 delta 範圍驗證 (line 148-150)，但只檢查 `delta <= 0 or delta > 1`
2. 未考慮 delta 極接近零的情況（如 0.0001）
3. IBKR 對深度 OTM 期權可能回傳 delta=0.0

### Bug 3 - module36 除零錯誤

**Root Cause**: 原始代碼在 line 200-203 計算加速比率時未檢查 `volume_10min=0`。

**Current Status**: 檢查代碼發現 line 229 已有 `if volume_10min == 0: return 0.0` 保護。此 bug 可能已在之前的修復中解決。

**Verification Needed**: 需要編寫測試確認此保護是否完整覆蓋所有調用路徑。

### Bug 4 - module25 數據點不足

**Root Cause**: `analyze_smile()` 函數未檢查有效 IV 點的數量就進行曲線分析。

**Why it happens**:
1. 代碼假設期權鏈總是有足夠的數據點
2. 未考慮低流動性期權或盤前/盤後時段的情況
3. 檢查代碼發現未使用 scipy curve_fit，而是自定義方法，需進一步分析

**Investigation Needed**: 需要檢查 `_calculate_smile()` 方法的實現，確認是否有數據點不足的問題。

### Bug 5 - module27 None 保護缺失

**Root Cause**: `_analyze_single_expiration()` 在 line 175 使用 `iv = option_data.get('impliedVolatility', 0)` 將 None 轉換為 0。

**Why it happens**:
1. 與 module26 類似，使用 0 作為預設值掩蓋了數據缺失
2. 如果後續有 IV 比較運算，可能會產生誤導性結果
3. 檢查代碼未發現直接的 IV 減法運算，但 0 預設值仍會導致錯誤的評分和建議


## Correctness Properties

Property 1: Bug Condition - Data Validation and Error Handling

_For any_ input where required option Greeks (IV, theta, delta) are missing (None) or invalid (zero/near-zero for delta, zero for volume), the fixed functions SHALL detect the invalid condition, raise a clear error message or return a result indicating insufficient data, rather than using misleading default values or causing division by zero errors.

**Validates: Requirements 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8, 2.9, 2.10, 2.11**

Property 2: Preservation - Valid Data Processing

_For any_ input where all required option Greeks are present and valid (IV > 0, theta != 0, delta in valid range, volume > 0), the fixed functions SHALL produce exactly the same calculation results and recommendations as the original functions, preserving all existing analysis logic and scoring algorithms.

**Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.8, 3.9, 3.10**

## Fix Implementation

### Changes Required

修復策略遵循以下原則：
1. 使用 `Optional[float] = None` 替代數值預設值
2. 在計算邏輯入口處進行數據驗證
3. 對於缺失數據，返回明確的「數據不足」訊息
4. 對於無效數據，拋出清晰的 ValueError
5. 標準化數據格式（如 IV 統一為百分比形式）

### Fix 1: module26 預設值修復

**File**: `calculation_layer/module26_long_option_analysis.py`

**Function**: `analyze_long_call()` (line 27) 和 `analyze_long_put()` (line 125)

**Specific Changes**:

1. **修改函數簽名**:
   ```python
   # 修改前
   def analyze_long_call(
       self,
       stock_price: float,
       strike_price: float,
       premium: float,
       days_to_expiration: int,
       delta: float = 0.5,
       theta: float = 0.0,  # ❌ 錯誤的預設值
       iv: float = 0.0,     # ❌ 錯誤的預設值
       contract_size: int = 100
   ) -> Dict[str, Any]:
   
   # 修改後
   def analyze_long_call(
       self,
       stock_price: float,
       strike_price: float,
       premium: float,
       days_to_expiration: int,
       delta: float = 0.5,
       theta: Optional[float] = None,  # ✅ 使用 None 表示數據缺失
       iv: Optional[float] = None,     # ✅ 使用 None 表示數據缺失
       contract_size: int = 100
   ) -> Dict[str, Any]:
   ```

2. **修改 `_analyze_theta()` 函數** (line 320):
   ```python
   def _analyze_theta(
       self,
       theta: Optional[float],  # 改為 Optional
       premium: float,
       days_to_expiration: int,
       contract_size: int
   ) -> Dict[str, Any]:
       """分析 Theta 時間衰減"""
       
       # 添加 None 檢查
       if theta is None:
           return {
               'theta_per_share': None,
               'daily_decay_dollar': None,
               'weekly_decay_dollar': None,
               'daily_decay_pct': None,
               'days_to_expiration': days_to_expiration,
               'estimated_decay_to_expiry': None,
               'risk_level': '⚪ 數據不足',
               'warning': '無 Theta 數據，無法評估時間衰減風險',
               'suggestion': '建議獲取完整的期權 Greeks 數據'
           }
       
       # 原有邏輯保持不變
       daily_decay = abs(theta) * contract_size
       # ...
   ```

3. **修改 `_analyze_iv_for_long()` 函數** (line 376):
   ```python
   def _analyze_iv_for_long(self, iv: Optional[float], option_type: str) -> Dict[str, Any]:
       """分析 IV 對 Long 期權的影響"""
       
       # 添加 None 檢查
       if iv is None:
           return {
               'current_iv': None,
               'iv_level': '⚪ 數據不足',
               'assessment': '無 IV 數據，無法評估期權價格水平',
               'buy_timing': '⚪ 無法判斷',
               'vega_risk': '無法評估 Vega 風險'
           }
       
       # 標準化 IV 格式（統一為百分比）
       iv_pct = iv * 100 if iv <= 1.0 else iv
       
       # IV 水平評估（使用標準化後的 iv_pct）
       if iv_pct < 20:
           iv_level = "🟢 低 IV"
           # ...
   ```

4. **添加 import**:
   ```python
   from typing import Dict, Any, Optional  # 添加 Optional
   ```


### Fix 2: module6 delta 驗證

**File**: `calculation_layer/module6_hedge_quantity.py`

**Function**: `calculate_with_delta()` (line 127)

**Specific Changes**:

1. **增強 Delta 驗證邏輯** (在 line 148 之後):
   ```python
   # 驗證 Delta
   if not isinstance(option_delta, (int, float)):
       raise ValueError(f"Delta 必須是數字: {option_delta}")
   
   # 修改前：只檢查範圍
   if option_delta <= 0 or option_delta > 1:
       raise ValueError(f"Delta 必須在 0-1 之間: {option_delta}")
   
   # 修改後：增加極小值檢查
   if abs(option_delta) < 1e-6:
       raise ValueError(
           f"Delta 值過小或為零 ({option_delta:.6f})，無法計算對沖量。"
           f"深度 OTM 期權不適合用於對沖計算。"
       )
   
   if option_delta <= 0 or option_delta > 1:
       raise ValueError(f"Delta 必須在 0-1 之間: {option_delta}")
   ```

2. **改進錯誤訊息**:
   - 原有的 ZeroDivisionError 會被 ValueError 取代
   - 錯誤訊息明確說明問題和建議

### Fix 3: module36 驗證除零保護

**File**: `calculation_layer/module36_liquidity.py`

**Function**: `calculate_acceleration_ratio()` (line 210)

**Specific Changes**:

**Current Status**: 代碼檢查顯示 line 229 已有保護：
```python
if volume_10min == 0:
    return 0.0
```

**Action Required**: 
1. 編寫單元測試驗證此保護是否完整
2. 如果測試通過，此 bug 已修復，無需額外變更
3. 如果測試失敗，需要檢查是否有其他調用路徑繞過此保護

**Test Case**:
```python
def test_zero_volume_protection():
    calculator = LiquidityMonitor()
    
    # Case 1: 兩個都為零
    result = calculator.calculate_acceleration_ratio(
        volume_3min=0,
        volume_10min=0
    )
    assert result == 0.0, "應返回 0.0 而非拋出異常"
    
    # Case 2: 10分鐘為零
    result = calculator.calculate_acceleration_ratio(
        volume_3min=100,
        volume_10min=0
    )
    assert result == 0.0, "應返回 0.0 而非拋出異常"
```

### Fix 4: module25 數據點驗證

**File**: `calculation_layer/module25_volatility_smile.py`

**Function**: `analyze_smile()` (line 181)

**Investigation Required**: 需要先檢查 `_calculate_smile()` 和相關方法的實現，確認是否真的存在數據點不足的問題。

**Specific Changes** (假設問題存在):

1. **在 `analyze_smile()` 中添加數據點檢查** (在 line 220 附近，提取 IV 數據後):
   ```python
   # 3. 提取並標準化 IV
   call_ivs = self._extract_iv_data(calls_data, 'call')
   put_ivs = self._extract_iv_data(puts_data, 'put')
   
   # 添加：檢查有效數據點數量
   total_valid_points = len(call_ivs) + len(put_ivs)
   
   if total_valid_points < 3:
       logger.warning(f"! 有效 IV 點不足 ({total_valid_points} < 3)，無法生成完整分析")
       return self._create_insufficient_data_result(
           current_price=current_price,
           atm_strike=atm_strike,
           valid_points=total_valid_points,
           reason="數據點不足，無法生成完整波動率微笑曲線"
       )
   ```

2. **添加新方法 `_create_insufficient_data_result()`**:
   ```python
   def _create_insufficient_data_result(
       self,
       current_price: float,
       atm_strike: Optional[float],
       valid_points: int,
       reason: str
   ) -> VolatilitySmileResult:
       """創建數據不足的結果"""
       result = VolatilitySmileResult(
           atm_strike=atm_strike or current_price,
           atm_iv=None,
           current_price=current_price,
           calculation_date=datetime.now().strftime('%Y-%m-%d %H:%M:%S')
       )
       result.data_quality = 'insufficient'
       result.data_quality_reason = reason
       result.valid_data_points = valid_points
       result.iv_environment = '⚪ 數據不足'
       result.trading_recommendations = [f"⚠️ {reason}"]
       result.recommendation_confidence = 0.0
       return result
   ```

3. **在 `_calculate_smile()` 等方法中添加保護**:
   - 檢查輸入數據點數量
   - 如果不足，返回 None 或簡化結果


### Fix 5: module27 IV None 保護

**File**: `calculation_layer/module27_multi_expiry_comparison.py`

**Function**: `_analyze_single_expiration()` (line 134)

**Specific Changes**:

1. **修改 IV 提取邏輯** (line 175):
   ```python
   # 修改前
   iv = option_data.get('impliedVolatility', 0)
   if iv and iv < 1:  # 如果是小數形式，轉換為百分比
       iv = iv * 100
   
   # 修改後
   iv = option_data.get('impliedVolatility', None)  # 使用 None 而非 0
   
   # 檢查 IV 是否有效
   if iv is None or iv == 0:
       logger.warning(f"到期日 {expiration} 的 IV 數據缺失或為零")
       # 可以選擇：
       # 選項 1: 返回 None，跳過此到期日
       return None
       # 選項 2: 繼續處理但標記 IV 無效
       # iv = None  # 保持為 None
   else:
       # 標準化 IV 格式
       if iv < 1:
           iv = iv * 100
   ```

2. **修改評分邏輯以處理 None** (在 `_calculate_expiry_score()` 中):
   ```python
   def _calculate_expiry_score(
       self,
       days: int,
       premium: float,
       iv: Optional[float],  # 改為 Optional
       theta_pct: float,
       annualized_return: float,
       strategy_type: str
   ) -> tuple:
       """計算到期日評分"""
       score = 50  # 基礎分
       
       # ... 其他評分邏輯 ...
       
       # 3. IV 水平評分（添加 None 檢查）
       if iv is not None:
           if strategy_type.startswith('long'):
               if iv < 25:
                   score += 10
               elif iv < 35:
                   score += 5
               elif iv > 50:
                   score -= 10
           else:
               if iv > 50:
                   score += 10
               elif iv > 35:
                   score += 5
               elif iv < 20:
                   score -= 10
       else:
           # IV 數據缺失，不調整分數但記錄警告
           logger.warning("IV 數據缺失，評分可能不準確")
       
       # ... 其他邏輯 ...
   ```

3. **在結果中標註數據缺失**:
   ```python
   # 在 _analyze_single_expiration() 返回結果中添加
   return {
       'expiration': expiration,
       'days': days,
       'strike': strike,
       'premium': round(premium, 2),
       'iv': round(iv, 2) if iv is not None else None,  # 保留 None
       'iv_available': iv is not None,  # 添加標記
       # ... 其他字段 ...
   }
   ```

4. **在 `_find_best_expiration()` 中添加數據質量警告**:
   ```python
   def _find_best_expiration(
       self,
       comparison_table: List[Dict],
       strategy_type: str
   ) -> Dict[str, Any]:
       """找出最佳到期日"""
       if not comparison_table:
           return {'best': None, 'reason': '無可用數據'}
       
       # 檢查數據完整性
       missing_iv_count = sum(1 for exp in comparison_table if exp.get('iv') is None)
       
       if missing_iv_count > 0:
           logger.warning(f"{missing_iv_count}/{len(comparison_table)} 個到期日缺少 IV 數據")
       
       # ... 原有邏輯 ...
       
       result = {
           'best_expiration': best.get('expiration'),
           # ... 其他字段 ...
           'data_quality_warning': f"{missing_iv_count} 個到期日缺少 IV 數據" if missing_iv_count > 0 else None
       }
       
       return result
   ```


## Testing Strategy

### Validation Approach

測試策略分為三個階段：
1. **Exploratory Bug Condition Checking**: 在未修復的代碼上運行測試，確認 bug 存在並理解其表現
2. **Fix Checking**: 驗證修復後的代碼正確處理所有 bug 條件
3. **Preservation Checking**: 驗證修復不影響正常數據的處理

### Exploratory Bug Condition Checking

**Goal**: 在未修復的代碼上運行測試，確認每個 bug 的存在並收集 counterexamples。

**Test Plan**: 為每個 bug 編寫測試用例，在原始代碼上運行，預期會失敗或產生錯誤結果。

#### Bug 1 - module26 預設值測試

**Test Cases**:
1. **IV 缺失測試**: 調用 `analyze_long_call()` 不提供 `iv` 參數
   - 預期失敗: 返回「🟢 低 IV，適合買入」而非「數據不足」
   
2. **Theta 缺失測試**: 調用 `analyze_long_call()` 不提供 `theta` 參數
   - 預期失敗: 返回「🟢 極低風險」而非「數據不足」
   
3. **IV 小數形式測試**: 調用時提供 `iv=0.55`
   - 預期失敗: 返回「🟢 低 IV」而非「🔴 高 IV」

**Expected Counterexamples**:
```python
# Counterexample 1: IV 缺失被誤判為低 IV
result = analyzer.analyze_long_call(
    stock_price=100, strike_price=105, premium=3.5, 
    days_to_expiration=30
    # iv 未提供，使用預設值 0.0
)
assert result['iv_analysis']['iv_level'] == '🟢 低 IV'  # ❌ 錯誤判斷

# Counterexample 2: 小數 IV 被誤判
result = analyzer.analyze_long_call(
    stock_price=100, strike_price=105, premium=3.5,
    days_to_expiration=30, iv=0.55  # 55% IV
)
assert result['iv_analysis']['iv_level'] == '🟢 低 IV'  # ❌ 應該是高 IV
```

#### Bug 2 - module6 除零測試

**Test Cases**:
1. **Delta 為零測試**: 調用 `calculate_with_delta()` 提供 `option_delta=0.0`
   - 預期失敗: 拋出 ZeroDivisionError
   
2. **Delta 極小測試**: 調用時提供 `option_delta=0.0001`
   - 預期失敗: 返回不合理的大量合約數

**Expected Counterexamples**:
```python
# Counterexample 1: Delta 為零導致 crash
calculator = HedgeQuantityCalculator()
try:
    result = calculator.calculate_with_delta(
        stock_quantity=1000,
        stock_price=100.0,
        option_delta=0.0
    )
    assert False, "應該拋出異常"
except ZeroDivisionError:
    pass  # ✅ 確認 bug 存在

# Counterexample 2: Delta 極小導致不合理結果
result = calculator.calculate_with_delta(
    stock_quantity=1000,
    stock_price=100.0,
    option_delta=0.0001
)
assert result.hedge_contracts > 10000  # ❌ 不合理的大量合約
```

#### Bug 3 - module36 除零測試

**Test Cases**:
1. **Volume 為零測試**: 調用 `calculate_acceleration_ratio()` 提供 `volume_10min=0`
   - 預期結果: 如果已修復，應返回 0.0；如果未修復，應拋出 ZeroDivisionError

**Expected Counterexamples**:
```python
# Counterexample: Volume 為零
monitor = LiquidityMonitor()
result = monitor.calculate_acceleration_ratio(
    volume_3min=100,
    volume_10min=0
)
# 如果已修復: assert result == 0.0
# 如果未修復: 會拋出 ZeroDivisionError
```

#### Bug 4 - module25 數據點不足測試

**Test Cases**:
1. **少於 3 個 IV 點測試**: 構造只有 2 個有效 IV 的期權鏈
   - 預期失敗: 可能拋出異常或返回不可靠結果

**Expected Counterexamples**:
```python
# Counterexample: 數據點不足
analyzer = VolatilitySmileAnalyzer()
option_chain = {
    'calls': [
        {'strike': 100, 'impliedVolatility': 0.45},
        {'strike': 105, 'impliedVolatility': 0.50}
        # 只有 2 個有效點
    ],
    'puts': []
}
result = analyzer.analyze_smile(
    option_chain=option_chain,
    current_price=100,
    time_to_expiration=0.1
)
# 可能拋出異常或返回不可靠的曲線
```

#### Bug 5 - module27 IV None 測試

**Test Cases**:
1. **IV 為 None 測試**: 構造包含 IV=None 的到期日數據
   - 預期失敗: 可能在評分或比較時產生錯誤結果（因為 None 被轉換為 0）

**Expected Counterexamples**:
```python
# Counterexample: IV 為 None 被轉換為 0
analyzer = MultiExpiryAnalyzer()
expiration_data = [
    {
        'expiration': '2026-01-17',
        'days': 5,
        'atm_call': {
            'strike': 100,
            'lastPrice': 3.5,
            'impliedVolatility': None,  # 數據缺失
            'theta': -0.5,
            'delta': 0.5
        }
    }
]
result = analyzer.analyze_expirations(
    ticker='TEST',
    current_price=100,
    expiration_data=expiration_data,
    strategy_type='long_call'
)
# IV=None 被轉換為 0，導致錯誤的評分
```


### Fix Checking

**Goal**: 驗證修復後的代碼正確處理所有 bug 條件，返回適當的錯誤訊息或結果。

**Pseudocode:**
```
FOR ALL input WHERE isBugCondition(input) DO
  result := fixed_function(input)
  ASSERT result indicates data insufficiency OR raises clear ValueError
  ASSERT result does NOT contain misleading default values
  ASSERT result does NOT cause system crash
END FOR
```

**Test Cases by Bug**:

#### Bug 1 - module26 修復驗證

```python
def test_module26_fix_checking():
    analyzer = LongOptionAnalyzer()
    
    # Test 1: IV 缺失應返回數據不足
    result = analyzer.analyze_long_call(
        stock_price=100, strike_price=105, premium=3.5,
        days_to_expiration=30
        # iv 未提供
    )
    assert result['iv_analysis']['iv_level'] == '⚪ 數據不足'
    assert '無 IV 數據' in result['iv_analysis']['assessment']
    
    # Test 2: Theta 缺失應返回數據不足
    result = analyzer.analyze_long_call(
        stock_price=100, strike_price=105, premium=3.5,
        days_to_expiration=30, iv=45.0
        # theta 未提供
    )
    assert result['theta_analysis']['risk_level'] == '⚪ 數據不足'
    assert '無 Theta 數據' in result['theta_analysis']['warning']
    
    # Test 3: IV 小數形式應正確標準化
    result = analyzer.analyze_long_call(
        stock_price=100, strike_price=105, premium=3.5,
        days_to_expiration=30, iv=0.55, theta=-0.5
    )
    assert result['iv_analysis']['current_iv'] == 55.0  # 標準化為百分比
    assert result['iv_analysis']['iv_level'] == '🔴 高 IV'  # 正確判斷
```

#### Bug 2 - module6 修復驗證

```python
def test_module6_fix_checking():
    calculator = HedgeQuantityCalculator()
    
    # Test 1: Delta 為零應拋出 ValueError
    with pytest.raises(ValueError, match="Delta 值過小或為零"):
        calculator.calculate_with_delta(
            stock_quantity=1000,
            stock_price=100.0,
            option_delta=0.0
        )
    
    # Test 2: Delta 極小應拋出 ValueError
    with pytest.raises(ValueError, match="Delta 值過小或為零"):
        calculator.calculate_with_delta(
            stock_quantity=1000,
            stock_price=100.0,
            option_delta=0.00001
        )
    
    # Test 3: 錯誤訊息應包含建議
    try:
        calculator.calculate_with_delta(
            stock_quantity=1000,
            stock_price=100.0,
            option_delta=0.0
        )
    except ValueError as e:
        assert '深度 OTM 期權不適合用於對沖計算' in str(e)
```

#### Bug 3 - module36 修復驗證

```python
def test_module36_fix_checking():
    monitor = LiquidityMonitor()
    
    # Test 1: Volume 為零應返回 0.0
    result = monitor.calculate_acceleration_ratio(
        volume_3min=0,
        volume_10min=0
    )
    assert result == 0.0
    
    # Test 2: 10分鐘 volume 為零應返回 0.0
    result = monitor.calculate_acceleration_ratio(
        volume_3min=100,
        volume_10min=0
    )
    assert result == 0.0
```

#### Bug 4 - module25 修復驗證

```python
def test_module25_fix_checking():
    analyzer = VolatilitySmileAnalyzer()
    
    # Test: 數據點不足應返回數據不足結果
    option_chain = {
        'calls': [
            {'strike': 100, 'impliedVolatility': 0.45},
            {'strike': 105, 'impliedVolatility': 0.50}
        ],
        'puts': []
    }
    result = analyzer.analyze_smile(
        option_chain=option_chain,
        current_price=100,
        time_to_expiration=0.1
    )
    assert result.data_quality == 'insufficient'
    assert '數據不足' in result.data_quality_reason
    assert result.valid_data_points < 3
```

#### Bug 5 - module27 修復驗證

```python
def test_module27_fix_checking():
    analyzer = MultiExpiryAnalyzer()
    
    # Test: IV 為 None 應被正確處理
    expiration_data = [
        {
            'expiration': '2026-01-17',
            'days': 5,
            'atm_call': {
                'strike': 100,
                'lastPrice': 3.5,
                'impliedVolatility': None,
                'theta': -0.5,
                'delta': 0.5
            }
        },
        {
            'expiration': '2026-01-24',
            'days': 12,
            'atm_call': {
                'strike': 100,
                'lastPrice': 5.0,
                'impliedVolatility': 0.45,
                'theta': -0.4,
                'delta': 0.52
            }
        }
    ]
    result = analyzer.analyze_expirations(
        ticker='TEST',
        current_price=100,
        expiration_data=expiration_data,
        strategy_type='long_call'
    )
    
    # 檢查結果中標註了數據缺失
    assert result['status'] == 'success'
    if result.get('recommendation'):
        rec = result['recommendation']
        if rec.get('data_quality_warning'):
            assert 'IV 數據' in rec['data_quality_warning']
```


### Preservation Checking

**Goal**: 驗證修復不影響正常數據的處理，所有有效輸入的計算結果應與原始代碼完全一致。

**Pseudocode:**
```
FOR ALL input WHERE NOT isBugCondition(input) DO
  result_original := original_function(input)
  result_fixed := fixed_function(input)
  ASSERT result_original == result_fixed
END FOR
```

**Testing Approach**: 使用 property-based testing 生成大量有效輸入，驗證修復前後結果一致。

#### Preservation Test Cases

**Test 1 - module26 正常數據處理**:
```python
@given(
    stock_price=st.floats(min_value=10, max_value=1000),
    strike_price=st.floats(min_value=10, max_value=1000),
    premium=st.floats(min_value=0.1, max_value=100),
    days=st.integers(min_value=1, max_value=365),
    iv=st.floats(min_value=20.0, max_value=100.0),  # 有效 IV 範圍
    theta=st.floats(min_value=-5.0, max_value=-0.01)  # 有效 Theta 範圍
)
def test_module26_preservation(stock_price, strike_price, premium, days, iv, theta):
    """驗證有效數據的處理結果不變"""
    analyzer = LongOptionAnalyzer()
    
    result = analyzer.analyze_long_call(
        stock_price=stock_price,
        strike_price=strike_price,
        premium=premium,
        days_to_expiration=days,
        iv=iv,
        theta=theta
    )
    
    # 驗證結果包含所有必要字段
    assert result['status'] == 'success'
    assert result['iv_analysis']['current_iv'] is not None
    assert result['theta_analysis']['daily_decay_dollar'] is not None
    assert result['score']['total_score'] >= 0
    
    # 驗證 IV 分析邏輯正確
    if iv < 20:
        assert '低 IV' in result['iv_analysis']['iv_level']
    elif iv > 50:
        assert '高 IV' in result['iv_analysis']['iv_level']
```

**Test 2 - module6 正常 Delta 處理**:
```python
@given(
    stock_quantity=st.integers(min_value=100, max_value=10000),
    stock_price=st.floats(min_value=10, max_value=1000),
    delta=st.floats(min_value=0.1, max_value=1.0)  # 有效 Delta 範圍
)
def test_module6_preservation(stock_quantity, stock_price, delta):
    """驗證有效 Delta 的對沖量計算不變"""
    calculator = HedgeQuantityCalculator()
    
    result = calculator.calculate_with_delta(
        stock_quantity=stock_quantity,
        stock_price=stock_price,
        option_delta=delta
    )
    
    # 驗證計算結果合理
    assert result.hedge_contracts > 0
    assert result.coverage_percentage > 0
    assert result.hedge_contracts < stock_quantity  # 合約數應小於股數
```

**Test 3 - module36 正常成交量處理**:
```python
@given(
    volume_3min=st.integers(min_value=1000, max_value=1000000),
    volume_10min=st.integers(min_value=1000, max_value=1000000)
)
def test_module36_preservation(volume_3min, volume_10min):
    """驗證正常成交量的加速比率計算不變"""
    monitor = LiquidityMonitor()
    
    result = monitor.calculate_acceleration_ratio(
        volume_3min=volume_3min,
        volume_10min=volume_10min
    )
    
    # 驗證結果合理
    assert result >= 0
    assert isinstance(result, float)
```

**Test 4 - module25 正常期權鏈處理**:
```python
def test_module25_preservation():
    """驗證完整期權鏈的波動率微笑分析不變"""
    analyzer = VolatilitySmileAnalyzer()
    
    # 構造完整的期權鏈（10+ 有效 IV 點）
    option_chain = {
        'calls': [
            {'strike': 90 + i*5, 'impliedVolatility': 0.40 + i*0.02}
            for i in range(6)
        ],
        'puts': [
            {'strike': 90 + i*5, 'impliedVolatility': 0.42 + i*0.02}
            for i in range(6)
        ]
    }
    
    result = analyzer.analyze_smile(
        option_chain=option_chain,
        current_price=100,
        time_to_expiration=0.1
    )
    
    # 驗證分析完整
    assert result.atm_iv is not None
    assert result.skew is not None
    assert len(result.trading_recommendations) > 0
```

**Test 5 - module27 正常多到期日處理**:
```python
def test_module27_preservation():
    """驗證完整 IV 數據的多到期日比較不變"""
    analyzer = MultiExpiryAnalyzer()
    
    # 構造完整的到期日數據
    expiration_data = [
        {
            'expiration': f'2026-{i:02d}-17',
            'days': 5 + i*7,
            'atm_call': {
                'strike': 100,
                'lastPrice': 3.0 + i*0.5,
                'impliedVolatility': 0.40 + i*0.02,
                'theta': -0.5 - i*0.1,
                'delta': 0.5
            }
        }
        for i in range(1, 6)
    ]
    
    result = analyzer.analyze_expirations(
        ticker='TEST',
        current_price=100,
        expiration_data=expiration_data,
        strategy_type='long_call'
    )
    
    # 驗證分析完整
    assert result['status'] == 'success'
    assert result['recommendation'] is not None
    assert result['recommendation']['best_expiration'] is not None
    assert len(result['comparison_table']) == 5
```


### Unit Tests

每個 bug 修復需要對應的單元測試：

#### module26 單元測試

- **test_analyze_long_call_missing_iv**: 驗證 IV 缺失時返回數據不足
- **test_analyze_long_call_missing_theta**: 驗證 Theta 缺失時返回數據不足
- **test_analyze_long_call_decimal_iv**: 驗證小數形式 IV 正確標準化
- **test_analyze_long_call_percentage_iv**: 驗證百分比形式 IV 正確處理
- **test_analyze_long_call_valid_data**: 驗證完整有效數據的處理不變
- **test_analyze_long_put_missing_iv**: 驗證 Long Put 的 IV 缺失處理
- **test_analyze_long_put_missing_theta**: 驗證 Long Put 的 Theta 缺失處理

#### module6 單元測試

- **test_calculate_with_delta_zero**: 驗證 delta=0 拋出 ValueError
- **test_calculate_with_delta_near_zero**: 驗證極小 delta 拋出 ValueError
- **test_calculate_with_delta_negative**: 驗證負 delta 拋出 ValueError
- **test_calculate_with_delta_valid_range**: 驗證有效 delta (0.1-1.0) 正常計算
- **test_calculate_with_delta_atm**: 驗證 ATM 期權 (delta≈0.5) 正常計算
- **test_calculate_with_delta_itm**: 驗證 ITM 期權 (delta≈0.8) 正常計算
- **test_calculate_with_delta_otm**: 驗證 OTM 期權 (delta≈0.2) 正常計算

#### module36 單元測試

- **test_calculate_acceleration_ratio_zero_volume**: 驗證零成交量返回 0.0
- **test_calculate_acceleration_ratio_both_zero**: 驗證兩個都為零返回 0.0
- **test_calculate_acceleration_ratio_normal**: 驗證正常成交量計算正確
- **test_calculate_acceleration_ratio_acceleration**: 驗證加速情況 (ratio > 1)
- **test_calculate_acceleration_ratio_deceleration**: 驗證減速情況 (ratio < 1)

#### module25 單元測試

- **test_analyze_smile_insufficient_data**: 驗證數據點不足返回數據不足結果
- **test_analyze_smile_no_calls**: 驗證無 Call 數據的處理
- **test_analyze_smile_no_puts**: 驗證無 Put 數據的處理
- **test_analyze_smile_valid_chain**: 驗證完整期權鏈的分析不變
- **test_analyze_smile_high_liquidity**: 驗證高流動性期權的分析
- **test_extract_iv_data_with_none**: 驗證 IV 為 None 的過濾
- **test_extract_iv_data_with_zero**: 驗證 IV 為 0 的過濾

#### module27 單元測試

- **test_analyze_expirations_missing_iv**: 驗證 IV 缺失的處理
- **test_analyze_expirations_partial_missing_iv**: 驗證部分到期日 IV 缺失
- **test_analyze_expirations_all_valid**: 驗證所有數據有效時的分析不變
- **test_calculate_expiry_score_with_none_iv**: 驗證評分函數處理 None IV
- **test_find_best_expiration_with_missing_data**: 驗證最佳到期日選擇時的數據質量警告
- **test_analyze_single_expiration_none_iv**: 驗證單個到期日 IV 為 None 的處理

### Property-Based Tests

使用 Hypothesis 進行 property-based testing：

#### Property 1: 數據驗證屬性

```python
from hypothesis import given, strategies as st

@given(
    iv=st.one_of(st.none(), st.floats(min_value=-1, max_value=0)),
    theta=st.one_of(st.none(), st.just(0.0))
)
def test_property_invalid_data_detection(iv, theta):
    """Property: 無效數據應被檢測並返回數據不足訊息"""
    analyzer = LongOptionAnalyzer()
    
    result = analyzer.analyze_long_call(
        stock_price=100,
        strike_price=105,
        premium=3.5,
        days_to_expiration=30,
        iv=iv,
        theta=theta
    )
    
    if iv is None or (iv is not None and iv <= 0):
        assert '數據不足' in result['iv_analysis']['iv_level']
    
    if theta is None or theta == 0.0:
        assert '數據不足' in result['theta_analysis']['risk_level']
```

#### Property 2: 保留屬性

```python
@given(
    stock_price=st.floats(min_value=10, max_value=1000),
    strike_price=st.floats(min_value=10, max_value=1000),
    premium=st.floats(min_value=0.1, max_value=100),
    days=st.integers(min_value=1, max_value=365),
    iv=st.floats(min_value=20.0, max_value=100.0),
    theta=st.floats(min_value=-5.0, max_value=-0.01),
    delta=st.floats(min_value=0.1, max_value=1.0)
)
def test_property_valid_data_preservation(
    stock_price, strike_price, premium, days, iv, theta, delta
):
    """Property: 有效數據的處理結果應保持一致"""
    analyzer = LongOptionAnalyzer()
    
    result = analyzer.analyze_long_call(
        stock_price=stock_price,
        strike_price=strike_price,
        premium=premium,
        days_to_expiration=days,
        iv=iv,
        theta=theta,
        delta=delta
    )
    
    # 驗證結果結構完整
    assert 'status' in result
    assert 'iv_analysis' in result
    assert 'theta_analysis' in result
    assert 'score' in result
    
    # 驗證計算邏輯正確
    assert result['status'] == 'success'
    assert result['iv_analysis']['current_iv'] is not None
    assert result['theta_analysis']['daily_decay_dollar'] is not None
```

#### Property 3: Delta 驗證屬性

```python
@given(
    delta=st.floats(min_value=-1.0, max_value=1e-6)
)
def test_property_invalid_delta_rejection(delta):
    """Property: 無效 delta 應被拒絕"""
    calculator = HedgeQuantityCalculator()
    
    with pytest.raises(ValueError):
        calculator.calculate_with_delta(
            stock_quantity=1000,
            stock_price=100.0,
            option_delta=delta
        )
```

### Integration Tests

整合測試驗證多個模組協同工作：

#### Integration Test 1: 完整 Long Call 分析流程

```python
def test_integration_long_call_analysis_with_missing_data():
    """整合測試：Long Call 分析流程處理缺失數據"""
    from calculation_layer.module26_long_option_analysis import LongOptionAnalyzer
    from calculation_layer.module27_multi_expiry_comparison import MultiExpiryAnalyzer
    
    # 模擬從 IBKR 獲取的不完整數據
    option_data = {
        'strike': 105,
        'lastPrice': 3.5,
        'impliedVolatility': None,  # 數據缺失
        'theta': -0.5,
        'delta': 0.52
    }
    
    # module26 分析
    analyzer = LongOptionAnalyzer()
    result = analyzer.analyze_long_call(
        stock_price=100,
        strike_price=option_data['strike'],
        premium=option_data['lastPrice'],
        days_to_expiration=30,
        iv=option_data['impliedVolatility'],
        theta=option_data['theta'],
        delta=option_data['delta']
    )
    
    # 驗證 IV 缺失被正確處理
    assert '數據不足' in result['iv_analysis']['iv_level']
    
    # 驗證其他分析仍然正常
    assert result['theta_analysis']['daily_decay_dollar'] is not None
    assert result['leverage']['effective_leverage'] is not None
```

#### Integration Test 2: 多到期日比較與對沖量計算

```python
def test_integration_multi_expiry_with_hedge_calculation():
    """整合測試：多到期日比較後計算對沖量"""
    from calculation_layer.module27_multi_expiry_comparison import MultiExpiryAnalyzer
    from calculation_layer.module6_hedge_quantity import HedgeQuantityCalculator
    
    # 多到期日分析
    expiry_analyzer = MultiExpiryAnalyzer()
    expiration_data = [
        {
            'expiration': '2026-02-21',
            'days': 40,
            'atm_call': {
                'strike': 100,
                'lastPrice': 5.0,
                'impliedVolatility': 0.45,
                'theta': -0.3,
                'delta': 0.55
            }
        }
    ]
    
    result = expiry_analyzer.analyze_expirations(
        ticker='TEST',
        current_price=100,
        expiration_data=expiration_data,
        strategy_type='long_call'
    )
    
    # 使用推薦的到期日計算對沖量
    best_exp = result['expiration_details'][0]
    
    hedge_calc = HedgeQuantityCalculator()
    hedge_result = hedge_calc.calculate_with_delta(
        stock_quantity=1000,
        stock_price=100,
        option_delta=best_exp['delta']
    )
    
    # 驗證對沖量計算正確
    assert hedge_result.hedge_contracts > 0
    assert hedge_result.coverage_percentage > 0
```

