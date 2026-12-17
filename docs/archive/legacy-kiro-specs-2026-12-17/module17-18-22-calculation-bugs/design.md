# Module17-18-22 Calculation Bugs 修復設計

## Overview

本設計文檔針對 module17 (隱含波動率計算)、module18 (歷史波動率計算) 和 module22 (最佳行使價分析) 中發現的 11 個計算邏輯錯誤和數據處理問題提供修復方案。這些 bug 影響期權定價、風險評估和策略推薦的準確性，修復策略採用最小化變更原則，確保不影響現有正確的邏輯。

主要修復包括：
- 修正 Short Put 勝率計算（從 delta 改為 1-delta）
- 修復波動率標準化邏輯（正確處理 3.0-5.0 範圍）
- 統一 Greeks 單位（IBKR 與 BS 模型）
- 改進收斂條件（相對誤差 + 絕對誤差混合）
- 增強數據過濾（處理 NaN 中間值）
- 改進錯誤處理（返回 None 而非假中性值）
- 修正邏輯矛盾（IV 信號一致性檢查）
- 修復數據廣播錯誤（per-strike IV rank）
- 添加評分上限（composite_score <= 100）
- 補充缺失欄位（mark_price）
- 避免緩存碰撞（ticker-aware cache key）

## Glossary

- **Bug_Condition (C)**: 觸發 bug 的條件集合，包括特定的輸入參數、策略類型、數據範圍等
- **Property (P)**: 修復後應滿足的正確行為，包括計算公式、數據處理邏輯、錯誤處理方式
- **Preservation**: 現有正確邏輯必須保持不變，包括其他策略類型、正常數據範圍、成功路徑
- **win_probability**: 期權策略的勝率，代表到期時獲利的概率（對 Short Put 應為 1-delta）
- **delta**: 期權 Delta 值，代表期權到期時處於價內的概率（對 Put 為負值）
- **_normalize_iv()**: module22 中的波動率標準化函數，將不同格式的 IV 轉換為統一的小數形式
- **_calculate_risk_reward_score_v2()**: module22 中的增強風險回報評分函數，計算勝率和預期收益
- **calculate_implied_volatility()**: module17 中的 IV 計算函數，使用 Newton-Raphson 迭代法
- **calculate_hv()**: module18 中的歷史波動率計算函數，基於對數收益率
- **IBKR Greeks**: Interactive Brokers 提供的 Greeks 值（theta: $/day, vega: $/1% IV）
- **BS Greeks**: Black-Scholes 模型計算的 Greeks 值（theta: $/year, vega: $/1.0 IV）
- **Newton-Raphson**: 數值迭代法，用於從期權價格反推隱含波動率
- **IV Skew**: 不同行使價的隱含波動率差異，反映市場對不同價位的預期
- **composite_score**: module22 中的綜合評分，由多個子評分加權計算得出


## Bug Details

### Bug Condition

這 11 個 bug 在以下條件下觸發：

**BUG-22-06 (CRITICAL): Short Put win_probability 計算錯誤**
- 當 strategy_type == 'short_put' 且執行 _calculate_risk_reward_score_v2() 時
- 系統使用 `win_probability = delta`，但 Short Put 的勝率應為「不被行使的概率」= 1 - delta
- 導致勝率完全反向，expected_return 計算錯誤

**BUG-22-04 (CRITICAL): _normalize_iv 在 3.0-5.0 範圍返回默認值**
- 當 3.0 < raw_iv < 5.0 時（如 3.5 代表 350% IV）
- 系統走入 else 分支返回 DEFAULT_IV = 0.30
- 導致 300%-500% 的高波動率被靜默替換成 30%

**BUG-22-02 (HIGH): IBKR Greeks 與 BS Greeks 單位不統一**
- 當 _analyze_single_strike() 混用 IBKR Greeks 和 BS Greeks 時
- IBKR theta 是 $/day，vega 是 $/1% IV
- BS theta 可能是 $/year，vega 是 $/1.0 IV
- 導致 Greeks 評分和風險回報評分嚴重失真

**BUG-17-03 (HIGH): Newton-Raphson 收斂條件使用絕對誤差**
- 當 calculate_implied_volatility() 使用固定 tolerance = 0.0001 時
- 對高價期權（如 $50）過嚴導致迭代次數過多
- 對低價期權（如 $0.10）過鬆可能無法收斂

**BUG-18-03 (MEDIUM): calculate_hv 不過濾 NaN 中間值**
- 當 price_series 包含中間 NaN 值時（如 [100, NaN, 102, 103]）
- 系統不過濾這些 NaN，導致 log_returns 包含 NaN/inf
- HV 計算結果不準確或返回 inf

**BUG-18-04 (MEDIUM): iv_rank/iv_percentile 靜默返回 50.0**
- 當 calculate_iv_rank() 或 calculate_iv_percentile() 計算失敗時
- 系統靜默返回 50.0，調用方無法區分真實中性值和錯誤值

**BUG-18-05 (MEDIUM): get_iv_recommendation OR 邏輯產生矛盾信號**
- 當使用 `if iv_rank >= 80 or iv_percentile >= 80` 判斷時
- 在矛盾信號（如 iv_rank=85%, iv_percentile=10%）時仍給出高信心建議

**BUG-22-03 (MEDIUM): iv_rank 對所有行使價廣播同一值**
- 當 analyze_strikes() 計算 iv_rank 時
- 全局 iv_rank 被廣播給所有行使價，忽略每個行使價的 IV Skew
- 導致所有行使價的 IV 評分完全相同

**BUG-22-05 (MEDIUM): composite_score 可能超過 100**
- 當 calculate_composite_score() 添加 bonus_score 時
- 總分可能超過 100，但未設上限
- 導致下游模組的正規化邏輯可能產生 > 1 的值

**BUG-22-07 (MEDIUM): StrikeAnalysis 缺少 mark_price 欄位**
- 當 _analyze_single_strike() 計算 mark_price 時
- mark_price 被計算但未儲存到 StrikeAnalysis 物件
- 導致下游模組需要重新查詢 option dict

**BUG-22-08 (LOW): LRU cache 跨實例共享**
- 當 _calculate_greeks_cached() 使用模組級 LRU cache 時
- 不同 ticker 的 Greeks 可能因為相同的 (stock_price, strike, rate, time, vol, option_type) 參數而碰撞
- 返回錯誤 ticker 的 Greeks

**Formal Specification:**
```
FUNCTION isBugCondition(input)
  INPUT: input of type {strategy_type, raw_iv, greeks_source, market_price, 
                        price_series, iv_rank_result, iv_signals, 
                        composite_score, strike_analysis, cache_params}
  OUTPUT: boolean
  
  RETURN (
    // BUG-22-06: Short Put win_probability
    (input.strategy_type == 'short_put' AND calculating_win_probability) OR
    
    // BUG-22-04: _normalize_iv 3.0-5.0 範圍
    (3.0 < input.raw_iv < 5.0) OR
    
    // BUG-22-02: IBKR Greeks 單位不統一
    (input.greeks_source == 'IBKR' AND mixing_with_BS_greeks) OR
    
    // BUG-17-03: 固定絕對誤差收斂條件
    (input.market_price > 10.0 OR input.market_price < 1.0) OR
    
    // BUG-18-03: price_series 包含中間 NaN
    (input.price_series CONTAINS NaN_in_middle) OR
    
    // BUG-18-04: iv_rank/iv_percentile 計算失敗
    (input.iv_rank_result == CALCULATION_FAILED) OR
    
    // BUG-18-05: IV 信號矛盾
    (input.iv_signals.rank >= 80 AND input.iv_signals.percentile < 20) OR
    (input.iv_signals.rank < 20 AND input.iv_signals.percentile >= 80) OR
    
    // BUG-22-03: 全局 iv_rank 廣播
    (calculating_iv_rank AND using_global_value) OR
    
    // BUG-22-05: composite_score 超過 100
    (input.composite_score > 100.0) OR
    
    // BUG-22-07: mark_price 未儲存
    (input.strike_analysis.mark_price == NOT_SET) OR
    
    // BUG-22-08: cache key 缺少 ticker
    (input.cache_params.ticker1 != input.cache_params.ticker2 AND 
     same_other_params)
  )
END FUNCTION
```

### Examples

**BUG-22-06 範例：**
- 輸入：Short Put, strike=95, current_price=100, delta=0.30
- 錯誤行為：win_probability = 0.30（30% 勝率）
- 預期行為：win_probability = 0.70（70% 勝率，因為股價需跌破 95 才被行使）

**BUG-22-04 範例：**
- 輸入：raw_iv = 3.5（代表 350% IV）
- 錯誤行為：返回 DEFAULT_IV = 0.30（30% IV）
- 預期行為：返回 3.5（350% IV，識別為小數形式）

**BUG-22-02 範例：**
- 輸入：IBKR theta = -0.05 ($/day), BS vega = 0.25 ($/1.0 IV)
- 錯誤行為：直接混用，theta 評分失真
- 預期行為：統一單位後計算（theta = -0.05 * 365 = -18.25 $/year）

**BUG-17-03 範例：**
- 輸入：market_price = $50, tolerance = 0.0001
- 錯誤行為：需要 price_diff < $0.0001，迭代次數過多
- 預期行為：使用相對誤差，price_diff < max(0.0001, 50 * 0.001) = $0.05

**BUG-18-03 範例：**
- 輸入：price_series = [100, 101, NaN, 103, 104]
- 錯誤行為：log_returns 包含 NaN，HV = NaN 或 inf
- 預期行為：過濾 NaN 後計算，price_series = [100, 101, 103, 104]


## Expected Behavior

### Preservation Requirements

**Unchanged Behaviors:**
- Long Call/Put 策略的 win_probability 計算必須保持使用 `delta`（此邏輯對 Long 策略是正確的）
- _normalize_iv() 對 0.05-3.0 和 5.0-300.0 範圍的處理必須保持不變
- calculate_implied_volatility() 在正常情況下的收斂行為必須保持不變
- calculate_hv() 對不包含 NaN 的 price_series 的處理必須保持不變
- calculate_iv_rank/percentile 計算成功時的返回值必須保持不變
- get_iv_recommendation() 對一致 IV 信號的處理必須保持不變
- analyze_strikes() 對其他評分（liquidity_score, greeks_score）的計算必須保持不變
- calculate_composite_score() 在沒有 bonus_score 時的計算必須保持不變
- _analyze_single_strike() 對其他欄位（bid, ask, delta, gamma）的填充必須保持不變
- _calculate_greeks_cached() 在同一 ticker 內的 cache 行為必須保持不變
- 所有現有的單元測試和屬性測試必須繼續通過

**Scope:**
所有不涉及上述 11 個 bug 條件的輸入應完全不受影響。這包括：
- 其他策略類型（Long Call, Long Put, Short Call）的正常計算
- 正常範圍內的波動率值（0.05-3.0, 5.0-300.0）
- 正常價格範圍的期權（$1-$10）
- 不包含 NaN 的價格序列
- 計算成功的 IV rank/percentile
- 一致的 IV 信號（rank 和 percentile 同時高或同時低）
- 單一 ticker 的 Greeks 計算
- 不超過 100 的 composite_score
- 已包含 mark_price 的 StrikeAnalysis

## Hypothesized Root Cause

基於 bug 描述和源代碼分析，最可能的根本原因是：

1. **BUG-22-06: Short Put win_probability 邏輯錯誤**
   - 代碼在 _calculate_risk_reward_score_v2() 中對所有看漲策略（long_call, short_put）統一使用 `win_probability = delta`
   - 但 Short Put 的勝率應為「不被行使的概率」，即股價保持在行使價之上的概率
   - 對 Put 期權，delta 代表「被行使的概率」，因此 Short Put 應使用 `1 - delta`
   - 根本原因：將 Long Call 和 Short Put 歸為同一類「看漲策略」，但兩者的勝率定義不同

2. **BUG-22-04: _normalize_iv 條件判斷順序錯誤**
   - 代碼使用 if-elif-else 結構，條件為：
     - `if 5.0 <= raw_iv <= 300.0`: 百分比形式
     - `elif 0.05 <= raw_iv <= 3.0`: 小數形式
     - `else`: 返回默認值
   - 3.0-5.0 範圍落入 else 分支，被視為無效值
   - 根本原因：條件範圍設計不連續，缺少 3.0-5.0 的處理邏輯

3. **BUG-22-02: Greeks 單位混用**
   - 代碼從 IBKR 獲取 Greeks 後直接使用，未進行單位轉換
   - IBKR theta 是 $/day，但 BS 模型通常使用 $/year
   - IBKR vega 是 $/1% IV，但 BS 模型通常使用 $/1.0 IV
   - 根本原因：缺少 Greeks 標準化層，未統一不同來源的單位

4. **BUG-17-03: 固定絕對誤差不適用於所有價格範圍**
   - 代碼使用固定 tolerance = 0.0001 作為收斂條件
   - 對 $50 期權，0.0001 只是 0.0002%，過於嚴格
   - 對 $0.10 期權，0.0001 是 0.1%，可能過於寬鬆
   - 根本原因：未考慮期權價格的量級差異，應使用相對誤差

5. **BUG-18-03: 數據清洗不完整**
   - 代碼使用 `log_returns.dropna()` 只移除第一個 NaN（由 shift(1) 產生）
   - 但未過濾 price_series 中原本就存在的 NaN
   - 根本原因：假設輸入數據完整，未處理中間缺失值

6. **BUG-18-04: 錯誤處理使用假中性值**
   - 代碼在計算失敗時返回 50.0，試圖提供「中性」值
   - 但調用方無法區分真實的 50% 和錯誤的 50%
   - 根本原因：錯誤的防禦性編程，應使用 None 或拋出異常

7. **BUG-18-05: OR 邏輯無法檢測矛盾**
   - 代碼使用 `if iv_rank >= 80 or iv_percentile >= 80` 判斷高 IV
   - 當 iv_rank=85%, iv_percentile=10% 時，條件仍為 True
   - 根本原因：OR 邏輯只要一個條件滿足即通過，無法檢測兩個指標的一致性

8. **BUG-22-03: 全局 IV rank 忽略 Skew**
   - 代碼計算一個全局 iv_rank，然後廣播給所有行使價
   - 但不同行使價的 IV 可能差異很大（IV Skew）
   - 根本原因：為了簡化計算，使用 ATM IV 代表所有行使價

9. **BUG-22-05: 缺少評分上限檢查**
   - 代碼計算 `composite_score = weighted_score + bonus_score`
   - 但未檢查總分是否超過 100
   - 根本原因：假設 bonus_score 不會太大，未添加防禦性檢查

10. **BUG-22-07: 數據欄位遺漏**
    - 代碼計算 mark_price 但未添加到 StrikeAnalysis dataclass
    - 可能是後來添加的計算，忘記更新 dataclass 定義
    - 根本原因：dataclass 定義與實際計算邏輯不同步

11. **BUG-22-08: Cache key 設計不完整**
    - 代碼使用 `@lru_cache` 裝飾器，cache key 只包含函數參數
    - 但未包含 ticker，導致不同 ticker 可能碰撞
    - 根本原因：cache key 設計時未考慮跨 ticker 使用場景


## Correctness Properties

Property 1: Bug Condition - Short Put Win Probability Calculation

_For any_ Short Put 策略計算中，當執行 _calculate_risk_reward_score_v2() 時，系統 SHALL 使用 `win_probability = 1 - delta` 而非 `delta`，正確計算「不被行使的概率」，使 expected_return 計算準確反映實際風險回報。

**Validates: Requirements 2.1**

Property 2: Bug Condition - IV Normalization for 3.0-5.0 Range

_For any_ 波動率值在 3.0 < raw_iv < 5.0 範圍內時，_normalize_iv() 函數 SHALL 識別為小數形式（300%-500% IV）並直接使用，而非返回默認值 0.30，確保高波動率不被靜默替換。

**Validates: Requirements 2.2**

Property 3: Bug Condition - Greeks Unit Standardization

_For any_ 從 IBKR 獲取的 Greeks 值，系統 SHALL 統一單位：將 theta 從 $/day 轉換為 $/year（乘以 365），將 vega 從 $/1% IV 轉換為 $/1.0 IV（乘以 100），確保與 BS Greeks 單位一致。

**Validates: Requirements 2.3**

Property 4: Bug Condition - Relative Error Convergence

_For any_ 期權價格，calculate_implied_volatility() 的收斂條件 SHALL 使用相對誤差 + 絕對誤差混合：`abs(price_diff) < max(tolerance, market_price * relative_tolerance)`，其中 tolerance=0.0001, relative_tolerance=0.001，確保高價和低價期權都能合理收斂。

**Validates: Requirements 2.4**

Property 5: Bug Condition - NaN Filtering in HV Calculation

_For any_ 包含 NaN 值的 price_series，calculate_hv() SHALL 在計算 log_returns 前過濾所有 NaN 價格（包括中間值），並檢查 log_returns 中的 inf 值，確保 HV 計算結果有效。

**Validates: Requirements 2.5**

Property 6: Bug Condition - None Return for Failed IV Calculations

_For any_ calculate_iv_rank() 或 calculate_iv_percentile() 計算失敗的情況，系統 SHALL 返回 None 而非 50.0，讓調用方能區分錯誤和真實中性值，返回類型更新為 Optional[float]。

**Validates: Requirements 2.6**

Property 7: Bug Condition - IV Signal Consistency Check

_For any_ IV 信號判斷，get_iv_recommendation() SHALL 檢查 iv_rank 和 iv_percentile 的一致性：當兩者差異超過 30 個百分點時，降低信心度或標記為 'Conflicting'，避免矛盾信號產生高信心建議。

**Validates: Requirements 2.7**

Property 8: Bug Condition - Per-Strike IV Rank Calculation

_For any_ 行使價分析，analyze_strikes() SHALL 為每個行使價單獨計算 iv_rank（基於該行使價的 IV 與其 52 週 IV 範圍），反映 IV Skew，而非使用全局 iv_rank 廣播。

**Validates: Requirements 2.8**

Property 9: Bug Condition - Composite Score Upper Limit

_For any_ composite_score 計算，calculate_composite_score() SHALL 設置上限 `min(100.0, weighted_score + bonus_score)`，確保總分不超過 100，避免下游正規化邏輯產生 > 1 的值。

**Validates: Requirements 2.9**

Property 10: Bug Condition - Mark Price Field Storage

_For any_ 行使價分析，_analyze_single_strike() SHALL 將計算的 mark_price 儲存到 StrikeAnalysis.mark_price 欄位，避免下游模組重新查詢 option dict。

**Validates: Requirements 2.10**

Property 11: Bug Condition - Ticker-Aware Cache Key

_For any_ Greeks 計算，_calculate_greeks_cached() SHALL 在 cache key 中包含 ticker 參數，避免不同 ticker 因相同的 (stock_price, strike, rate, time, vol, option_type) 參數而碰撞。

**Validates: Requirements 2.11**

Property 12: Preservation - Long Call/Put Win Probability

_For any_ Long Call 或 Long Put 策略計算，系統 SHALL 繼續使用 `win_probability = delta`（此邏輯對 Long 策略是正確的），確保現有正確邏輯不受影響。

**Validates: Requirements 3.1**

Property 13: Preservation - Normal IV Range Handling

_For any_ 波動率值在 0.05-3.0 或 5.0-300.0 範圍內時，_normalize_iv() SHALL 繼續使用現有邏輯（小數形式或百分比形式），確保正常範圍的處理不變。

**Validates: Requirements 3.2, 3.3**

Property 14: Preservation - Normal Convergence Behavior

_For any_ 正常價格範圍（$1-$10）的期權，calculate_implied_volatility() SHALL 繼續正常收斂並返回正確的 IVResult，確保現有收斂行為不受影響。

**Validates: Requirements 3.4**

Property 15: Preservation - Clean Price Series HV Calculation

_For any_ 不包含 NaN 的 price_series，calculate_hv() SHALL 繼續正確計算歷史波動率，確保正常路徑不受影響。

**Validates: Requirements 3.5**

Property 16: Preservation - Successful IV Rank/Percentile

_For any_ 計算成功的 iv_rank 和 iv_percentile，系統 SHALL 繼續返回正確的百分比值，確保成功路徑不變。

**Validates: Requirements 3.6**

Property 17: Preservation - Consistent IV Signals

_For any_ 一致的 IV 信號（rank 和 percentile 同時高或同時低），get_iv_recommendation() SHALL 繼續給出正確的交易建議，確保正常判斷邏輯不變。

**Validates: Requirements 3.7**

Property 18: Preservation - Other Score Calculations

_For any_ 行使價分析，analyze_strikes() 對 liquidity_score, greeks_score 等其他評分的計算 SHALL 繼續使用現有邏輯，確保其他評分不受影響。

**Validates: Requirements 3.8**

Property 19: Preservation - Composite Score Without Bonus

_For any_ 沒有 bonus_score 的情況，calculate_composite_score() SHALL 繼續正確計算加權評分，確保基本評分邏輯不變。

**Validates: Requirements 3.9**

Property 20: Preservation - Other StrikeAnalysis Fields

_For any_ 行使價分析，_analyze_single_strike() 對其他欄位（bid, ask, delta, gamma 等）的填充 SHALL 繼續使用現有邏輯，確保其他欄位不受影響。

**Validates: Requirements 3.10**

Property 21: Preservation - Same-Ticker Cache Behavior

_For any_ 同一 ticker 內的 Greeks 計算，_calculate_greeks_cached() SHALL 繼續正確返回緩存的 Greeks，確保 cache 性能優化不受影響。

**Validates: Requirements 3.11**


## Fix Implementation

### Changes Required

假設我們的根本原因分析正確，以下是具體的修復方案：

**File**: `calculation_layer/module22_optimal_strike.py`

**Function**: `_calculate_risk_reward_score_v2()`

**Specific Changes**:

1. **BUG-22-06: 修正 Short Put win_probability 計算**
   - 在計算勝率的部分，將 Short Put 從看漲策略中分離出來
   - 修改邏輯：
     ```python
     # 修改前：
     if strategy_type in ['long_call', 'short_put']:
         analysis.win_probability = delta
     
     # 修改後：
     if strategy_type == 'long_call':
         # Long Call: Delta 直接代表勝率（股價上漲超過行使價的概率）
         analysis.win_probability = delta
     elif strategy_type == 'short_put':
         # Short Put: 勝率是「不被行使的概率」= 股價保持在行使價之上
         # 對 Put，delta 是負值，abs(delta) 代表「被行使的概率」
         # 因此勝率 = 1 - abs(delta)
         analysis.win_probability = 1 - delta
     ```
   - 添加日誌記錄以便追蹤：
     ```python
     logger.debug(f"  {strategy_type} 勝率計算: delta={delta:.4f}, win_probability={analysis.win_probability:.4f}")
     ```

2. **BUG-22-05: 添加 composite_score 上限**
   - 在 `calculate_composite_score()` 函數的返回語句添加上限檢查：
     ```python
     # 修改前：
     return weighted_score + bonus_score
     
     # 修改後：
     composite_score = weighted_score + bonus_score
     capped_score = min(100.0, composite_score)
     if capped_score < composite_score:
         logger.debug(f"  Composite score 被限制: {composite_score:.2f} -> {capped_score:.2f}")
     return capped_score
     ```

3. **BUG-22-07: 添加 mark_price 欄位到 StrikeAnalysis**
   - 在 StrikeAnalysis dataclass 定義中添加欄位：
     ```python
     @dataclass
     class StrikeAnalysis:
         # ... 現有欄位 ...
         mark_price: float = 0.0  # 添加此欄位
     ```
   - 在 `_analyze_single_strike()` 中儲存 mark_price：
     ```python
     # 在計算 mark_price 後：
     mark_price = (bid + ask) / 2 if bid > 0 and ask > 0 else last_price
     
     # 在創建 StrikeAnalysis 物件時添加：
     analysis = StrikeAnalysis(
         # ... 現有參數 ...
         mark_price=mark_price,  # 添加此參數
     )
     ```

4. **BUG-22-04: 修正 _normalize_iv 條件判斷**
   - 修改 `_normalize_iv()` 函數的條件順序：
     ```python
     # 修改前：
     if 5.0 <= raw_iv <= 300.0:
         normalized_iv = raw_iv / 100.0
     elif 0.05 <= raw_iv <= 3.0:
         normalized_iv = raw_iv
     else:
         return self.DEFAULT_IV
     
     # 修改後：
     if 0.05 <= raw_iv <= 5.0:
         # 小數形式 (5%-500%)
         normalized_iv = raw_iv
         logger.debug(f"  IV 已是小數形式: {normalized_iv:.4f}")
     elif 5.0 < raw_iv <= 300.0:
         # 百分比形式 (5-300) -> 轉換為小數
         normalized_iv = raw_iv / 100.0
         logger.debug(f"  IV 格式轉換: {original_iv}% -> {normalized_iv:.4f} (百分比->小數)")
     elif raw_iv > 300.0:
         # 異常高的百分比值
         normalized_iv = raw_iv / 100.0
         logger.warning(f"  IV 異常高 ({raw_iv})，轉換為 {normalized_iv:.4f}")
     else:
         # raw_iv < 0.05
         logger.warning(f"  IV 格式無法識別 ({raw_iv})，使用默認值 {self.DEFAULT_IV}")
         return self.DEFAULT_IV
     ```

5. **BUG-22-02: 創建 _normalize_greeks() helper 函數**
   - 添加新函數統一 Greeks 單位：
     ```python
     def _normalize_greeks(
         self,
         theta: float,
         vega: float,
         source: str = 'IBKR'
     ) -> tuple[float, float]:
         """
         統一 Greeks 單位
         
         IBKR Greeks:
         - theta: $/day -> 轉換為 $/year (乘以 365)
         - vega: $/1% IV -> 轉換為 $/1.0 IV (乘以 100)
         
         BS Greeks:
         - theta: $/year (不轉換)
         - vega: $/1.0 IV (不轉換)
         
         返回:
             tuple[float, float]: (normalized_theta, normalized_vega)
         """
         if source == 'IBKR':
             # IBKR theta 是 $/day，轉換為 $/year
             normalized_theta = theta * 365.0
             # IBKR vega 是 $/1% IV，轉換為 $/1.0 IV
             normalized_vega = vega * 100.0
             logger.debug(f"  Greeks 單位轉換 (IBKR): theta {theta:.4f} -> {normalized_theta:.4f}, vega {vega:.4f} -> {normalized_vega:.4f}")
         else:
             # BS Greeks 已經是標準單位
             normalized_theta = theta
             normalized_vega = vega
             logger.debug(f"  Greeks 單位 (BS): theta {theta:.4f}, vega {vega:.4f}")
         
         return normalized_theta, normalized_vega
     ```
   - 在 `_analyze_single_strike()` 中調用此函數：
     ```python
     # 獲取 Greeks 後：
     theta = option_data.get('theta', 0)
     vega = option_data.get('vega', 0)
     
     # 統一單位（假設來自 IBKR）
     normalized_theta, normalized_vega = self._normalize_greeks(theta, vega, source='IBKR')
     
     # 使用 normalized 值填充 StrikeAnalysis
     analysis.theta = normalized_theta
     analysis.vega = normalized_vega
     ```

6. **BUG-22-03: 為每個行使價計算 iv_rank**
   - 修改 `analyze_strikes()` 函數，接受 per-strike historical IV data：
     ```python
     # 添加新參數：
     def analyze_strikes(
         self,
         ticker: str,
         current_price: float,
         option_chain: Dict,
         strategy_type: str = 'long_call',
         target_price: Optional[float] = None,
         holding_days: int = 30,
         iv_history_by_strike: Optional[Dict[float, List[float]]] = None  # 新增參數
     ) -> Dict[str, Any]:
     ```
   - 在分析每個行使價時計算 per-strike iv_rank：
     ```python
     # 在 _analyze_single_strike() 中：
     if iv_history_by_strike and strike in iv_history_by_strike:
         strike_iv_history = iv_history_by_strike[strike]
         current_iv = analysis.implied_volatility
         
         # 計算該行使價的 iv_rank
         hv_calc = HistoricalVolatilityCalculator()
         iv_rank = hv_calc.calculate_iv_rank(
             current_iv=current_iv,
             iv_history=strike_iv_history
         )
         analysis.iv_rank = iv_rank if iv_rank is not None else 50.0
     else:
         # 如果沒有 per-strike 數據，使用全局 iv_rank
         analysis.iv_rank = global_iv_rank
     ```

7. **BUG-22-08: 修改 _calculate_greeks_cached 添加 ticker 參數**
   - 修改函數簽名和 cache key：
     ```python
     # 修改前：
     @lru_cache(maxsize=1000)
     def _calculate_greeks_cached(
         stock_price: float,
         strike: float,
         rate: float,
         time: float,
         vol: float,
         option_type: str
     ) -> Dict:
     
     # 修改後：
     @lru_cache(maxsize=1000)
     def _calculate_greeks_cached(
         ticker: str,  # 添加 ticker 參數
         stock_price: float,
         strike: float,
         rate: float,
         time: float,
         vol: float,
         option_type: str
     ) -> Dict:
     ```
   - 更新所有調用此函數的地方，傳入 ticker 參數

**File**: `calculation_layer/module17_implied_volatility.py`

**Function**: `calculate_implied_volatility()`

**Specific Changes**:

8. **BUG-17-03: 改用相對誤差 + 絕對誤差混合條件**
   - 在 ImpliedVolatilityCalculator 類中添加新參數：
     ```python
     def __init__(
         self,
         max_iterations: int = 100,
         tolerance: float = 0.0001,
         relative_tolerance: float = 0.001,  # 新增：相對誤差容忍度 (0.1%)
         min_volatility: float = 0.01,
         max_volatility: float = 5.0
     ):
         self.relative_tolerance = relative_tolerance
     ```
   - 修改收斂條件：
     ```python
     # 修改前：
     if abs(price_diff) < self.tolerance:
         converged = True
     
     # 修改後：
     # 使用相對誤差 + 絕對誤差混合條件
     adaptive_tolerance = max(self.tolerance, market_price * self.relative_tolerance)
     if abs(price_diff) < adaptive_tolerance:
         converged = True
         logger.info(f"  * 收斂於第 {iteration + 1} 次迭代")
         logger.info(f"    隱含波動率: {volatility*100:.2f}%")
         logger.info(f"    價格差異: ${abs(price_diff):.6f} (容忍度: ${adaptive_tolerance:.6f})")
         break
     ```

**File**: `calculation_layer/module18_historical_volatility.py`

**Function**: `calculate_hv()`

**Specific Changes**:

9. **BUG-18-03: 在計算前過濾 NaN 價格**
   - 修改數據清洗邏輯：
     ```python
     # 修改前：
     log_returns = np.log(price_series / price_series.shift(1))
     log_returns = log_returns.dropna()
     
     # 修改後：
     # 第一步：過濾 price_series 中的 NaN 值
     clean_prices = price_series.dropna()
     
     if len(clean_prices) < 2:
         raise ValueError(f"過濾 NaN 後數據點不足，需要至少 2 個數據點，實際: {len(clean_prices)}")
     
     logger.info(f"  過濾 NaN: {len(price_series)} -> {len(clean_prices)} 數據點")
     
     # 第二步：計算對數收益率
     log_returns = np.log(clean_prices / clean_prices.shift(1))
     log_returns = log_returns.dropna()
     
     # 第三步：檢查 inf 值
     if np.isinf(log_returns).any():
         logger.warning(f"  檢測到 inf 值，過濾中...")
         log_returns = log_returns.replace([np.inf, -np.inf], np.nan).dropna()
     
     if len(log_returns) < 2:
         raise ValueError(f"過濾 NaN/inf 後數據點不足，需要至少 2 個數據點，實際: {len(log_returns)}")
     ```

**Function**: `calculate_iv_rank()` 和 `calculate_iv_percentile()`

**Specific Changes**:

10. **BUG-18-04: 返回 None 而非 50.0**
    - 修改返回類型和錯誤處理：
      ```python
      # 修改函數簽名：
      def calculate_iv_rank(
          self,
          current_iv: float,
          iv_history: List[float],
          calculation_date: Optional[str] = None
      ) -> Optional[float]:  # 修改返回類型
      
      # 修改錯誤處理：
      # 修改前：
      except Exception as e:
          logger.error(f"x IV Rank 計算失敗: {e}")
          return 50.0  # 返回中性值
      
      # 修改後：
      except Exception as e:
          logger.error(f"x IV Rank 計算失敗: {e}")
          return None  # 返回 None 表示計算失敗
      ```
    - 同樣修改 `calculate_iv_percentile()` 函數

**Function**: `get_iv_recommendation()`

**Specific Changes**:

11. **BUG-18-05: 檢查 IV 信號一致性**
    - 修改判斷邏輯：
      ```python
      # 修改前：
      if iv_rank >= 80 or iv_percentile >= 80:
          recommendation = "賣出期權策略"
          confidence = "高"
      
      # 修改後：
      # 檢查一致性
      rank_high = iv_rank >= 80 if iv_rank is not None else False
      rank_low = iv_rank < 20 if iv_rank is not None else False
      percentile_high = iv_percentile >= 80 if iv_percentile is not None else False
      percentile_low = iv_percentile < 20 if iv_percentile is not None else False
      
      # 檢測矛盾信號
      conflicting = (rank_high and percentile_low) or (rank_low and percentile_high)
      
      if conflicting:
          recommendation = "觀望（信號矛盾）"
          confidence = "低"
          logger.warning(f"  ! IV 信號矛盾: rank={iv_rank}, percentile={iv_percentile}")
      elif rank_high and percentile_high:
          recommendation = "賣出期權策略"
          confidence = "高"
      elif rank_low and percentile_low:
          recommendation = "買入期權策略"
          confidence = "高"
      elif rank_high or percentile_high:
          recommendation = "賣出期權策略"
          confidence = "中"  # 降低信心度
      elif rank_low or percentile_low:
          recommendation = "買入期權策略"
          confidence = "中"  # 降低信心度
      else:
          recommendation = "觀望"
          confidence = "中"
      ```


## Testing Strategy

### Validation Approach

測試策略遵循兩階段方法：首先在未修復的代碼上運行探索性測試以確認 bug 存在並理解根本原因，然後驗證修復後的代碼正確處理 bug 條件並保持現有行為不變。

測試分為三個層次：
1. **Exploratory Bug Condition Checking**: 在未修復代碼上運行，確認 bug 存在
2. **Fix Checking**: 驗證修復後的代碼正確處理 bug 條件
3. **Preservation Checking**: 驗證修復不影響現有正確行為

### Exploratory Bug Condition Checking

**Goal**: 在實施修復前，在未修復的代碼上運行測試以確認 bug 存在並理解根本原因。如果測試結果與預期不符，需要重新分析根本原因。

**Test Plan**: 為每個 bug 編寫針對性測試，在未修復代碼上運行，預期測試失敗並觀察失敗模式。

**Test Cases**:

1. **BUG-22-06: Short Put Win Probability Test** (will fail on unfixed code)
   - 創建 Short Put 場景：strike=95, current_price=100, delta=0.30
   - 調用 _calculate_risk_reward_score_v2()
   - 預期失敗：win_probability = 0.30（錯誤），應為 0.70
   - 觀察 expected_return 是否因此計算錯誤

2. **BUG-22-04: IV Normalization 3.0-5.0 Range Test** (will fail on unfixed code)
   - 輸入 raw_iv = 3.5（代表 350% IV）
   - 調用 _normalize_iv()
   - 預期失敗：返回 0.30（DEFAULT_IV），應返回 3.5
   - 測試邊界值：3.0, 3.5, 4.0, 4.5, 5.0

3. **BUG-22-02: Greeks Unit Mismatch Test** (will fail on unfixed code)
   - 模擬 IBKR Greeks：theta=-0.05 ($/day), vega=0.25 ($/1% IV)
   - 調用 _analyze_single_strike()
   - 預期失敗：直接使用原始值，未轉換單位
   - 觀察 greeks_score 和 risk_reward_score 是否失真

4. **BUG-17-03: Fixed Tolerance Convergence Test** (will fail on unfixed code)
   - 測試高價期權：market_price=$50, tolerance=0.0001
   - 調用 calculate_implied_volatility()
   - 預期失敗：迭代次數過多（> 50 次）
   - 測試低價期權：market_price=$0.10
   - 預期失敗：可能無法收斂或精度不足

5. **BUG-18-03: NaN in Price Series Test** (will fail on unfixed code)
   - 輸入 price_series = [100, 101, NaN, 103, 104]
   - 調用 calculate_hv()
   - 預期失敗：返回 NaN 或 inf，或拋出異常
   - 測試多個 NaN：[100, NaN, NaN, 103, 104]

6. **BUG-18-04: IV Rank Failure Returns 50.0 Test** (will fail on unfixed code)
   - 輸入無效數據導致計算失敗
   - 調用 calculate_iv_rank()
   - 預期失敗：返回 50.0 而非 None
   - 調用方無法區分真實 50% 和錯誤

7. **BUG-18-05: Conflicting IV Signals Test** (will fail on unfixed code)
   - 輸入矛盾信號：iv_rank=85%, iv_percentile=10%
   - 調用 get_iv_recommendation()
   - 預期失敗：仍給出高信心建議（因為 OR 邏輯）
   - 應標記為矛盾或降低信心度

8. **BUG-22-03: Global IV Rank Broadcast Test** (will fail on unfixed code)
   - 創建多個行使價，每個有不同的 IV（IV Skew）
   - 調用 analyze_strikes()
   - 預期失敗：所有行使價的 iv_rank 相同（全局廣播）
   - 應為每個行使價計算獨立的 iv_rank

9. **BUG-22-05: Composite Score > 100 Test** (will fail on unfixed code)
   - 創建場景使 weighted_score=90, bonus_score=15
   - 調用 calculate_composite_score()
   - 預期失敗：返回 105（超過 100）
   - 應限制為 100

10. **BUG-22-07: Missing Mark Price Field Test** (will fail on unfixed code)
    - 調用 _analyze_single_strike()
    - 檢查返回的 StrikeAnalysis 物件
    - 預期失敗：mark_price 欄位不存在或為 0
    - 應包含計算的 mark_price

11. **BUG-22-08: Cache Collision Across Tickers Test** (will fail on unfixed code)
    - 為 ticker='AAPL' 計算 Greeks，參數為 (100, 100, 0.05, 1.0, 0.25, 'call')
    - 為 ticker='TSLA' 計算 Greeks，使用相同參數
    - 預期失敗：返回相同的 Greeks（cache 碰撞）
    - 應返回不同的 Greeks（ticker-specific）

**Expected Counterexamples**:
- Short Put win_probability 使用 delta 而非 1-delta
- 3.0-5.0 範圍的 IV 被替換為 0.30
- IBKR Greeks 未轉換單位直接使用
- 高價期權迭代次數過多，低價期權精度不足
- 包含 NaN 的 price_series 導致 HV 計算失敗
- 計算失敗返回 50.0 而非 None
- 矛盾 IV 信號仍給出高信心建議
- 所有行使價使用相同的 iv_rank
- composite_score 超過 100
- mark_price 未儲存到 StrikeAnalysis
- 不同 ticker 的 Greeks cache 碰撞

### Fix Checking

**Goal**: 驗證修復後的代碼對所有 bug 條件都產生正確行為。

**Pseudocode:**
```
FOR ALL input WHERE isBugCondition(input) DO
  result := fixed_function(input)
  ASSERT expectedBehavior(result)
END FOR
```

**Test Cases**:

1. **Short Put Win Probability Fix Verification**
   - 輸入：Short Put, delta=0.30
   - 斷言：win_probability = 0.70 (1 - 0.30)
   - 驗證 expected_return 計算正確

2. **IV Normalization 3.0-5.0 Fix Verification**
   - 輸入：raw_iv in [3.0, 3.5, 4.0, 4.5, 5.0]
   - 斷言：normalized_iv = raw_iv（不被替換為 0.30）

3. **Greeks Unit Standardization Fix Verification**
   - 輸入：IBKR theta=-0.05, vega=0.25
   - 斷言：normalized_theta = -0.05 * 365 = -18.25
   - 斷言：normalized_vega = 0.25 * 100 = 25.0

4. **Relative Error Convergence Fix Verification**
   - 輸入：market_price=$50
   - 斷言：adaptive_tolerance = max(0.0001, 50 * 0.001) = 0.05
   - 斷言：迭代次數合理（< 30 次）

5. **NaN Filtering Fix Verification**
   - 輸入：price_series with NaN
   - 斷言：clean_prices 不包含 NaN
   - 斷言：HV 計算成功，返回有效值

6. **None Return for Failure Fix Verification**
   - 輸入：無效數據導致計算失敗
   - 斷言：calculate_iv_rank() 返回 None
   - 斷言：返回類型為 Optional[float]

7. **IV Signal Consistency Fix Verification**
   - 輸入：矛盾信號 (rank=85%, percentile=10%)
   - 斷言：recommendation = "觀望（信號矛盾）"
   - 斷言：confidence = "低"

8. **Per-Strike IV Rank Fix Verification**
   - 輸入：多個行使價，每個有不同的 IV history
   - 斷言：每個行使價的 iv_rank 不同
   - 斷言：反映 IV Skew

9. **Composite Score Upper Limit Fix Verification**
   - 輸入：weighted_score=90, bonus_score=15
   - 斷言：composite_score = 100（被限制）

10. **Mark Price Field Fix Verification**
    - 調用 _analyze_single_strike()
    - 斷言：StrikeAnalysis.mark_price 存在且 > 0

11. **Ticker-Aware Cache Fix Verification**
    - 為不同 ticker 計算 Greeks，使用相同參數
    - 斷言：返回不同的 Greeks（無碰撞）

### Preservation Checking

**Goal**: 驗證修復不影響現有正確行為，對所有非 bug 條件的輸入，修復後的函數產生與原始函數相同的結果。

**Pseudocode:**
```
FOR ALL input WHERE NOT isBugCondition(input) DO
  ASSERT original_function(input) = fixed_function(input)
END FOR
```

**Testing Approach**: 使用屬性測試（Property-Based Testing）進行保留檢查，因為：
- 自動生成大量測試案例覆蓋輸入域
- 捕獲手動單元測試可能遺漏的邊界情況
- 提供強保證：對所有非 bug 輸入，行為保持不變

**Test Plan**: 在未修復代碼上觀察正常輸入的行為，然後編寫屬性測試捕獲該行為，驗證修復後行為一致。

**Test Cases**:

1. **Long Call/Put Win Probability Preservation**
   - 生成隨機 Long Call/Put 場景
   - 驗證 win_probability = delta（邏輯不變）
   - 屬性測試：對所有 Long 策略，win_probability 計算一致

2. **Normal IV Range Preservation**
   - 生成隨機 IV 在 [0.05, 3.0] 和 [5.0, 300.0] 範圍
   - 驗證 _normalize_iv() 行為不變
   - 屬性測試：對正常範圍，標準化邏輯一致

3. **Normal Price Convergence Preservation**
   - 生成隨機期權價格在 [$1, $10] 範圍
   - 驗證 calculate_implied_volatility() 收斂行為不變
   - 屬性測試：對正常價格，收斂次數和結果一致

4. **Clean Price Series HV Preservation**
   - 生成隨機不包含 NaN 的 price_series
   - 驗證 calculate_hv() 結果不變
   - 屬性測試：對乾淨數據，HV 計算一致

5. **Successful IV Rank Preservation**
   - 生成隨機有效的 IV history
   - 驗證 calculate_iv_rank() 返回值不變
   - 屬性測試：對成功計算，返回值一致

6. **Consistent IV Signals Preservation**
   - 生成隨機一致的 IV 信號（rank 和 percentile 同向）
   - 驗證 get_iv_recommendation() 建議不變
   - 屬性測試：對一致信號，建議邏輯一致

7. **Other Score Calculations Preservation**
   - 生成隨機行使價數據
   - 驗證 liquidity_score, greeks_score 計算不變
   - 屬性測試：對所有行使價，其他評分一致

8. **Composite Score Without Bonus Preservation**
   - 生成隨機場景，bonus_score=0
   - 驗證 calculate_composite_score() 結果不變
   - 屬性測試：對無 bonus 場景，評分一致

9. **Other StrikeAnalysis Fields Preservation**
   - 生成隨機期權數據
   - 驗證 bid, ask, delta, gamma 等欄位填充不變
   - 屬性測試：對所有欄位，填充邏輯一致

10. **Same-Ticker Cache Preservation**
    - 為同一 ticker 多次計算 Greeks
    - 驗證 cache 命中率和結果不變
    - 屬性測試：對同 ticker，cache 行為一致

### Unit Tests

- 為每個 bug 編寫針對性單元測試，覆蓋 bug 條件和邊界情況
- 測試 Short Put win_probability 計算（delta=0.1, 0.3, 0.5, 0.7, 0.9）
- 測試 _normalize_iv 對各種範圍的處理（0.05, 3.0, 3.5, 5.0, 300.0）
- 測試 _normalize_greeks 對 IBKR 和 BS Greeks 的轉換
- 測試 calculate_implied_volatility 對不同價格範圍的收斂（$0.10, $1, $10, $50）
- 測試 calculate_hv 對包含 NaN 的 price_series 的處理
- 測試 calculate_iv_rank 失敗時返回 None
- 測試 get_iv_recommendation 對矛盾信號的處理
- 測試 analyze_strikes 為每個行使價計算獨立 iv_rank
- 測試 calculate_composite_score 上限為 100
- 測試 StrikeAnalysis 包含 mark_price 欄位
- 測試 _calculate_greeks_cached 對不同 ticker 的 cache 隔離

### Property-Based Tests

- 生成隨機策略類型和 delta 值，驗證 win_probability 計算正確性
  - Property: 對 Short Put，win_probability = 1 - delta
  - Property: 對 Long Call/Put，win_probability = delta
- 生成隨機 IV 值，驗證 _normalize_iv 對所有範圍的處理
  - Property: 對 [0.05, 5.0]，返回原值
  - Property: 對 (5.0, 300.0]，返回 value/100
- 生成隨機期權參數，驗證 calculate_implied_volatility 收斂
  - Property: 對所有價格，使用 adaptive_tolerance 能合理收斂
- 生成隨機 price_series（可能包含 NaN），驗證 calculate_hv 魯棒性
  - Property: 過濾 NaN 後，HV 計算成功
- 生成隨機 IV 信號，驗證 get_iv_recommendation 一致性檢查
  - Property: 矛盾信號降低信心度或標記為矛盾
- 生成隨機行使價配置，驗證 composite_score 上限
  - Property: 對所有輸入，composite_score <= 100
- 生成隨機 ticker 和參數，驗證 cache 隔離
  - Property: 不同 ticker 的 Greeks 不碰撞

### Integration Tests

- 測試完整的行使價分析流程，從 option_chain 到最終推薦
- 測試 Short Put 策略的完整計算流程，驗證 win_probability 和 expected_return
- 測試高波動率場景（IV > 300%），驗證 _normalize_iv 和後續計算
- 測試混合 IBKR 和 BS Greeks 的場景，驗證單位統一
- 測試極端價格期權（$0.05, $100）的 IV 計算，驗證收斂
- 測試包含數據缺失的歷史價格，驗證 HV 計算魯棒性
- 測試 IV 信號矛盾的場景，驗證推薦邏輯
- 測試多個 ticker 並行分析，驗證 cache 隔離
- 測試所有 11 個 bug 的組合場景，驗證修復不互相干擾
- 驗證修復後所有現有集成測試繼續通過
