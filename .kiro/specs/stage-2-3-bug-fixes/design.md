# Stage 2-3 Bug Fixes Design

## Overview

本設計文檔針對 Option System 中 Stage 2（數據來源優先級）和 Stage 3（效能優化）的剩餘問題，定義系統化的修復方案。這些問題涉及數據來源混亂、schema 不一致、以及不必要的重複計算，影響系統的數據準確性和執行效能。

修復策略採用「欄位級優先級合併」、「統一 schema 規範」、「智能數據來源判斷」三大核心原則，確保高優先級數據不被覆蓋、數據結構一致、以及避免重複計算。

## Glossary

- **Bug_Condition (C)**: 觸發 bug 的條件集合，包括數據來源優先級錯誤、schema 不一致、重複計算等
- **Property (P)**: 修復後的期望行為，包括正確的優先級規則、統一的 schema、智能的數據來源判斷
- **Preservation**: 必須保持不變的現有行為，包括單一來源數據獲取、錯誤處理、計算邏輯
- **data_fetcher**: `data_layer/data_fetcher.py` 中的數據獲取模組，負責整合多個數據來源
- **ibkr_client**: `data_layer/ibkr_client.py` 中的 IBKR 客戶端，負責獲取 IBKR 數據
- **module17**: `calculation_layer/module17_implied_volatility.py` 中的 IV 計算模組
- **module22**: `calculation_layer/module22_optimal_strike.py` 中的最佳行使價分析模組
- **欄位級優先級**: 在合併多個數據來源時，已填充的欄位不被後續來源覆蓋的策略
- **snake_case**: Python 命名慣例，使用下劃線分隔單詞（如 `last_price`）
- **camelCase**: JavaScript 命名慣例，首字母小寫，後續單詞首字母大寫（如 `lastPrice`）

## Bug Details

### Bug Condition

系統在處理多數據來源整合、schema 轉換、以及數據來源判斷時存在多個缺陷，導致數據優先級錯誤、結構不一致、以及不必要的重複計算。

**Formal Specification:**
```
FUNCTION isBugCondition(input)
  INPUT: input of type DataProcessingContext
  OUTPUT: boolean
  
  RETURN (
    // P-1: 數據合併時後來源覆蓋前來源
    (input.operation == 'merge_stock_data' AND 
     input.later_source_overwrites_earlier_source) OR
    
    // P-2: ibkr_available flag 未正確更新
    (input.operation == 'get_option_chain' AND 
     input.ibkr_failed AND 
     NOT input.ibkr_available_flag_updated) OR
    
    // P-3: get_stock_full_data 返回主要股價欄位
    (input.operation == 'get_stock_full_data' AND 
     input.returns_main_price_fields) OR
    
    // P-4: IBKR 返回 camelCase 欄位名
    (input.operation == 'get_option_chain_snapshot' AND 
     input.field_naming == 'camelCase') OR
    
    // P-5: option_type 使用 'C'/'P' 而非 'call'/'put'
    (input.operation == 'get_option_chain_snapshot' AND 
     input.option_type_format IN ['C', 'P']) OR
    
    // P-7: Finnhub 未被優先使用
    (input.operation == 'get_historical_data' AND 
     NOT input.finnhub_prioritized) OR
    
    // P-8: 數據結構不一致
    (input.operation IN ['get_option_greeks', 'get_option_quote'] AND 
     NOT input.uses_typed_dict) OR
    
    // REDUP-02: 未檢查 IBKR IV 就調用 module17
    (input.operation == 'calculate_iv' AND 
     input.ibkr_iv_available AND 
     input.calls_module17) OR
    
    // REDUP-03: 誤判 delta=0.0 為數據缺失
    (input.operation == 'process_greeks' AND 
     input.delta == 0.0 AND 
     input.recalculates_greeks) OR
    
    // BUG-16-05: Rho 顯示雙重除法
    (input.operation == 'display_rho' AND 
     input.applies_double_division)
  )
END FUNCTION
```

### Examples

**P-1 欄位覆蓋問題:**
- 輸入: Finnhub 提供 `current_price=150.25`，yfinance 提供 `current_price=150.20`
- 實際行為: 最終 `current_price=150.20`（yfinance 覆蓋了 Finnhub）
- 期望行為: 最終 `current_price=150.25`（保持 Finnhub 的高優先級數據）

**P-2 ibkr_available flag 問題:**
- 輸入: IBKR 連線超時，fallback 到 yfinance
- 實際行為: `ibkr_available` 仍為 True
- 期望行為: `ibkr_available` 應為 False

**REDUP-02 IV 重複計算:**
- 輸入: IBKR 提供 `impliedVolatility=0.35`（35%）
- 實際行為: module17 仍執行 Newton-Raphson 迭代（20-60 次）
- 期望行為: 直接使用 IBKR 的 IV，跳過計算

**REDUP-03 Delta 誤判:**
- 輸入: IBKR 返回深度 OTM 期權的 `delta=0.0`（截斷結果）
- 實際行為: module22 判斷為「無 delta 數據」並重新計算
- 期望行為: 識別為有效的 delta=0.0，不重新計算

## Expected Behavior

### Preservation Requirements

**Unchanged Behaviors:**
- 單一數據來源提供完整數據時的正確返回
- 所有數據來源失敗時的錯誤處理
- IBKR 連線正常時的 advanced 欄位獲取
- 數據來源未提供 IV/Greeks 時的計算邏輯
- module15/16 直接調用時的計算結果
- 輸入數據無效時的 ValueError 拋出
- 數學錯誤的正確處理
- Greeks 值的正確單位
- 多個行使價和到期日的正確處理

**Scope:**
所有不涉及多數據來源合併、schema 轉換、數據來源判斷的輸入應完全不受影響。這包括：
- 單一來源的數據獲取
- 直接的計算模組調用
- 錯誤處理邏輯
- 數據驗證邏輯

## Hypothesized Root Cause

基於代碼分析，最可能的根本原因包括：

1. **P-1 欄位覆蓋**: `get_stock_info()` 使用簡單的字典 `update()` 方法合併數據，後來源無條件覆蓋前來源的同名欄位
   - 位置: `data_layer/data_fetcher.py` 第 3300 行附近
   - 原因: 缺少「已填充欄位不覆蓋」的邏輯

2. **P-2 ibkr_available flag**: `get_option_chain()` 在 IBKR 失敗路徑中未更新 flag
   - 位置: `data_layer/data_fetcher.py` 第 3850 行附近
   - 原因: 異常處理中缺少 flag 更新邏輯

3. **P-3 角色混亂**: `get_stock_full_data()` 返回 `price`、`volume` 等主要欄位
   - 位置: `data_layer/ibkr_client.py` 第 1984-2100 行
   - 原因: 函數設計時未明確區分「主要股價欄位」和「advanced 欄位」

4. **P-4 命名不一致**: `get_option_chain_snapshot()` 使用 IBKR 原生的 camelCase
   - 位置: `data_layer/ibkr_client.py` 第 1844-1950 行
   - 原因: 轉換函數未統一命名規範

5. **P-5 option_type 格式**: `_convert_ticker_to_option_snapshot()` 使用 `right` 欄位的 'C'/'P'
   - 位置: `data_layer/ibkr_client.py` 第 1900 行附近
   - 原因: 未轉換為下游期望的 'call'/'put' 格式

6. **P-7 Finnhub 優先級**: `get_historical_data()` 的來源順序未將 Finnhub 放在首位
   - 位置: `data_layer/data_fetcher.py` 第 3361 行附近
   - 原因: 來源列表順序錯誤

7. **P-8 結構不一致**: `get_option_greeks()` 和 `get_option_quote()` 返回普通字典
   - 位置: `data_layer/ibkr_client.py` 第 1096 和 1408 行
   - 原因: 未使用 TypedDict 或 dataclass

8. **REDUP-02 IV 判斷**: `_get_corrected_iv()` 未檢查 IBKR IV 就調用 module17
   - 位置: `calculation_layer/module22_optimal_strike.py` 第 427 行附近
   - 原因: 缺少「優先使用 IBKR IV」的邏輯

9. **REDUP-03 Delta 判斷**: module22 使用 `if delta is None` 判斷數據缺失
   - 位置: `calculation_layer/module22_optimal_strike.py` 第 900 行附近
   - 原因: 未區分 `delta=0.0`（有效值）和 `delta=None`（缺失）

10. **BUG-16-05 Rho 顯示**: `__main__` 測試代碼使用 `result1.rho / 100`
    - 位置: `calculation_layer/module16_greeks.py` 第 800 行附近
    - 原因: 誤以為 Rho 需要額外除以 100

## Correctness Properties

Property 1: Bug Condition - Data Source Priority and Schema Consistency

_For any_ data processing operation where multiple data sources are merged, schema conversion is required, or data source selection is needed, the fixed system SHALL apply correct field-level priority rules, use consistent snake_case naming with 'call'/'put' option types, and intelligently check for existing data before performing calculations.

**Validates: Requirements 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8, 2.9, 2.10**

Property 2: Preservation - Non-Buggy Data Operations

_For any_ data operation that does NOT involve multi-source merging, schema conversion, or data source selection (single source data fetch, direct calculation calls, error handling), the fixed system SHALL produce exactly the same behavior as the original system, preserving all existing functionality for these operations.

**Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.8, 3.9, 3.10**

## Fix Implementation

### Changes Required

假設根本原因分析正確，以下是具體的修復方案：

**File**: `data_layer/data_fetcher.py`

**Function**: `get_stock_info()`

**Specific Changes**:
1. **實現 `_merge_with_priority()` 輔助函數**:
   - 創建新函數，接受兩個字典和優先級順序
   - 實現「已填充欄位不覆蓋」邏輯
   - 只有當目標字典中欄位為 None 或不存在時，才從來源字典複製

2. **修改數據合併邏輯**:
   - 將 `stock_data.update(ibkr_data)` 改為 `stock_data = _merge_with_priority(stock_data, ibkr_data)`
   - 確保 Finnhub → yfinance → IBKR 的優先級順序

**Function**: `get_option_chain()`

**Specific Changes**:
3. **在所有 IBKR 失敗路徑設置 flag**:
   - 在 IBKR 連線超時的 except 塊中添加 `ibkr_available = False`
   - 在 IBKR 返回空數據時添加 `ibkr_available = False`
   - 在 fallback 到 yfinance 後保持 flag 一致性

**Function**: `get_historical_data()`

**Specific Changes**:
4. **調整來源順序**:
   - 將 Finnhub 移到來源列表的首位
   - 確保 Finnhub → yfinance → IBKR 的順序

---

**File**: `data_layer/ibkr_client.py`

**Function**: `get_stock_full_data()`

**Specific Changes**:
5. **移除主要股價欄位**:
   - 刪除 `result['price']` 的設置
   - 刪除 `result['bid']` 和 `result['ask']` 的設置
   - 刪除 `result['volume']` 的設置
   - 只保留 `historical_volatility_30d`、`implied_volatility_30d`、`dividend_yield`、`mark_price` 等 advanced 欄位

**Function**: `_convert_ticker_to_option_snapshot()`

**Specific Changes**:
6. **統一欄位命名為 snake_case**:
   - 將 `lastPrice` 改為 `last_price`
   - 將 `markPrice` 改為 `mark_price`
   - 將 `openInterest` 改為 `open_interest`
   - 將 `impliedVolatility` 改為 `implied_volatility`

7. **統一 option_type 格式**:
   - 將 `'option_type': contract.right` 改為 `'option_type': 'call' if contract.right == 'C' else 'put'`
   - 確保返回 'call'/'put' 而非 'C'/'P'

8. **定義 TypedDict 結構**:
   - 在文件頂部添加 `OptionGreeksData` 和 `OptionQuoteData` TypedDict
   - 修改 `get_option_greeks()` 和 `get_option_quote()` 的返回類型註解

---

**File**: `calculation_layer/module22_optimal_strike.py`

**Function**: `_get_corrected_iv()`

**Specific Changes**:
9. **在調用 module17 前檢查 IBKR IV**:
   - 在「策略 1: 使用 Module 17」之前添加「策略 0: 使用 IBKR IV」
   - 檢查 `option.get('implied_volatility')` 或 `option.get('impliedVolatility')`
   - 如果 IBKR IV 存在且有效（非 None、非 0），直接返回並標記來源為 'ibkr'
   - 只有當 IBKR IV 不可用時，才調用 module17

**Function**: `_analyze_single_strike()`

**Specific Changes**:
10. **區分 delta=0.0 和數據缺失**:
    - 將 `if delta is None` 改為 `if delta is None or (delta == 0.0 and greeks_source != 'ibkr')`
    - 添加邏輯：如果 `delta == 0.0` 且來源是 IBKR，則視為有效的深度 OTM 數據
    - 只有當 delta 真正缺失（None）或來自不可靠來源的 0.0 時，才重新計算

---

**File**: `calculation_layer/module16_greeks.py`

**Function**: `__main__` 測試代碼

**Specific Changes**:
11. **修正 Rho 顯示邏輯**:
    - 將 `print(f"Rho: {result1.rho / 100:.4f}")` 改為 `print(f"Rho: {result1.rho:.4f}")`
    - 移除不必要的除以 100 操作

## Testing Strategy

### Validation Approach

測試策略採用三階段方法：首先在未修復代碼上進行探索性測試以確認 bug 存在，然後驗證修復後的正確行為，最後確保現有功能未受影響。

### Exploratory Bug Condition Checking

**Goal**: 在實施修復前，在未修復代碼上運行測試以確認 bug 存在，並驗證根本原因假設。

**Test Plan**: 編寫測試模擬各種 bug 場景，在未修復代碼上運行以觀察失敗模式。

**Test Cases**:
1. **P-1 欄位覆蓋測試**: 模擬 Finnhub 和 yfinance 都提供 `current_price`，驗證 yfinance 是否覆蓋 Finnhub（預期失敗）
2. **P-2 Flag 測試**: 模擬 IBKR 連線超時，驗證 `ibkr_available` 是否仍為 True（預期失敗）
3. **REDUP-02 IV 測試**: 提供 IBKR IV，驗證 module17 是否仍被調用（預期失敗）
4. **REDUP-03 Delta 測試**: 提供 IBKR `delta=0.0`，驗證是否被誤判為缺失（預期失敗）
5. **P-4 Schema 測試**: 檢查 IBKR 返回的欄位名是否為 camelCase（預期失敗）

**Expected Counterexamples**:
- 高優先級數據被低優先級數據覆蓋
- Flag 狀態與實際數據來源不一致
- 存在可用數據時仍執行重複計算
- Schema 命名不一致導致下游取值失敗

### Fix Checking

**Goal**: 驗證對於所有觸發 bug 條件的輸入，修復後的系統產生期望的正確行為。

**Pseudocode:**
```
FOR ALL input WHERE isBugCondition(input) DO
  result := fixed_system(input)
  ASSERT expectedBehavior(result)
END FOR
```

**Test Cases**:
1. **P-1 優先級測試**: 驗證 Finnhub 數據不被 yfinance 覆蓋
2. **P-2 Flag 測試**: 驗證 IBKR 失敗後 flag 正確更新
3. **P-3 角色測試**: 驗證 `get_stock_full_data()` 只返回 advanced 欄位
4. **P-4/P-5 Schema 測試**: 驗證 IBKR 數據使用 snake_case 和 'call'/'put'
5. **P-7 順序測試**: 驗證 Finnhub 被優先使用
6. **P-8 結構測試**: 驗證使用 TypedDict
7. **REDUP-02 IV 測試**: 驗證 IBKR IV 可用時不調用 module17
8. **REDUP-03 Delta 測試**: 驗證 `delta=0.0` 不被誤判
9. **BUG-16-05 Rho 測試**: 驗證 Rho 顯示值正確

### Preservation Checking

**Goal**: 驗證對於所有不觸發 bug 條件的輸入，修復後的系統產生與原系統相同的結果。

**Pseudocode:**
```
FOR ALL input WHERE NOT isBugCondition(input) DO
  ASSERT original_system(input) = fixed_system(input)
END FOR
```

**Testing Approach**: 使用 property-based testing 自動生成大量測試案例，確保非 bug 場景的行為保持不變。

**Test Plan**: 先在未修復代碼上觀察正常行為，然後編寫 property-based tests 捕獲該行為，在修復後驗證。

**Test Cases**:
1. **單一來源測試**: 驗證只有 Finnhub 或只有 yfinance 時的行為不變
2. **錯誤處理測試**: 驗證所有來源失敗時的錯誤處理不變
3. **計算邏輯測試**: 驗證無數據來源時的 IV/Greeks 計算不變
4. **直接調用測試**: 驗證 module15/16 直接調用的結果不變
5. **驗證邏輯測試**: 驗證輸入驗證和錯誤處理不變

### Unit Tests

- 測試 `_merge_with_priority()` 函數的各種合併場景
- 測試 `ibkr_available` flag 在各種失敗路徑的更新
- 測試 `get_stock_full_data()` 只返回 advanced 欄位
- 測試 schema 轉換的正確性
- 測試 IV 來源判斷邏輯
- 測試 delta 判斷邏輯
- 測試 Rho 顯示邏輯

### Property-Based Tests

- 生成隨機的多來源數據，驗證優先級規則
- 生成隨機的 IBKR 失敗場景，驗證 flag 一致性
- 生成隨機的期權數據，驗證 schema 一致性
- 生成隨機的 IV/Greeks 數據，驗證來源判斷邏輯
- 生成隨機的 delta 值（包括 0.0），驗證判斷邏輯

### Integration Tests

- 測試完整的數據獲取流程（多來源 → 合併 → 返回）
- 測試完整的期權分析流程（數據獲取 → IV 計算 → Greeks 計算 → 評分）
- 測試 IBKR 失敗後的 fallback 流程
- 測試不同數據來源組合的正確性
- 測試 schema 在整個系統中的一致性
