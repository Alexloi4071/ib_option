# Option Review V2 Remaining Issues - Bugfix Design

## Overview

本設計文檔針對 option-review-v2 識別的三項 orchestration-level 問題提供修復方案。這些問題雖然表現在不同層面（進度顯示、資料處理、模組命名），但本質上都源於缺少集中式規則與一致性保護機制。

修復策略採用最小侵入原則：
- BR-01: 建立單一權威的進度步數定義
- BR-02: 確保 Module 27 使用隔離副本進行暫時欄位處理
- BR-03: 消除重複的 module32 編號，採用語義化命名

所有修復均不改動核心定價公式、策略演算法或報表內容，僅提升系統的可維護性、可測試性與 runtime 一致性。

## Glossary

- **Bug_Condition (C)**: 觸發缺陷的條件 - 進度分母不一致、DataFrame 原地污染、模組編號重複
- **Property (P)**: 期望行為 - 統一進度定義、schema 穩定性、唯一模組身份
- **Preservation**: 必須保持不變的現有行為 - 所有模組的功能性結果、定價準確性、分析完整性
- **TOTAL_ANALYSIS_STEPS**: 完整分析流程的權威步數定義常數
- **report_progress()**: 進度報告函數，接受 `(step, total, description)` 參數
- **calls_df / puts_df**: 共享的 option-chain DataFrame 物件
- **strike_diff**: Module 27 用於 ATM 選擇的暫時欄位
- **module32**: 目前被兩個不同檔案共用的模組編號
- **american_option_pricer**: 美式期權定價引擎（建議的語義化命名）

**Note**: After implementing BR-03 fix, Module 32 unambiguously refers to `module32_complex_strategies.py` (Complex Strategies Analysis). The American pricing functionality is now in `american_option_pricer.py` with no module number.

## Bug Details

### BR-01: Bug Condition - Progress Total Inconsistency

進度報告不一致的問題發生在 Module 32 或其他模組使用與主流程不同的 `total` 參數值時。這導致進度百分比計算基準不統一，可能造成進度條倒退或跳躍。

**Formal Specification:**
```
FUNCTION isBugCondition_BR01(progress_call)
  INPUT: progress_call of type ProgressReportCall
  OUTPUT: boolean
  
  RETURN progress_call.total != TOTAL_ANALYSIS_STEPS
         AND progress_call is part of main_analysis_workflow
END FUNCTION
```

### BR-02: Bug Condition - DataFrame In-Place Mutation

DataFrame 污染問題發生在 Module 27 執行 ATM 選擇時，直接在共享的 `calls_df` 或 `puts_df` 上添加 `strike_diff` 等暫時欄位，而非使用隔離副本。

**Formal Specification:**
```
FUNCTION isBugCondition_BR02(dataframe_operation)
  INPUT: dataframe_operation of type DataFrameOperation
  OUTPUT: boolean
  
  RETURN (dataframe_operation.target IN [calls_df, puts_df])
         AND (dataframe_operation.adds_column = TRUE)
         AND (dataframe_operation.column_name IN temporary_analysis_fields)
         AND (dataframe_operation.uses_copy = FALSE)
END FUNCTION
```

### BR-03: Bug Condition - Duplicated Module Numbering

模組編號重複問題發生在 calculation layer 中存在兩個檔案共享 `module32` 身份時，造成 imports、logs、requirements traceability 的混淆。

**Formal Specification:**
```
FUNCTION isBugCondition_BR03(module_file)
  INPUT: module_file of type CalculationLayerFile
  OUTPUT: boolean
  
  module_number <- extract_module_number(module_file.name)
  other_files <- calculation_layer_files WHERE file != module_file
  
  RETURN module_number IS NOT NULL
         AND EXISTS other_file IN other_files WHERE
             extract_module_number(other_file.name) = module_number
END FUNCTION
```

### Examples

**BR-01 範例:**
- 當前行為: Module 1-31 使用 `report_progress(step, 32, ...)`, Module 32 使用 `report_progress(step, 5, ...)`
- 結果: 進度從 96.8% (31/32) 跳到 20% (1/5)
- 預期: 所有模組統一使用 `report_progress(step, 32, ...)`

**BR-02 範例:**
- 當前行為: `calls_df['strike_diff'] = abs(calls_df['strike'] - current_price)`
- 結果: 原始 DataFrame 被污染，下游模組看到非預期欄位
- 預期: `calls_work = calls_df.copy(); calls_work['strike_diff'] = ...`

**BR-03 範例:**
- 當前行為: `module32_american_pricing.py` 和 `module32_complex_strategies.py` 共存
- 結果: `import module32` 產生歧義，log 中 "Module 32" 無法區分
- 預期: 重命名為 `american_option_pricer.py` 或使用下一個可用編號

## Expected Behavior

### Preservation Requirements

**Unchanged Behaviors:**
- 所有模組的功能性輸出必須保持不變（定價結果、策略分析、推薦內容）
- Black-Scholes 與 American pricing 的計算準確性必須保持不變
- Module 27 的 ATM 選擇邏輯與到期日比較結果必須保持不變
- 完整分析流程必須執行所有現有模組，不遺漏任何步驟
- 所有 imports 必須正確解析，不因重命名而中斷

**Scope:**
所有不涉及進度報告機制、DataFrame 暫時欄位處理、模組命名的輸入與流程，都應完全不受此次修復影響。這包括:
- 核心定價公式的數學計算
- 策略評分與推薦演算法
- 上游資料來源與 schema
- 報表格式與視覺呈現
- 其他模組的內部邏輯

## Hypothesized Root Cause

基於 bugfix requirements 分析，最可能的根本原因是:

1. **缺少集中式 Workflow 定義**: 進度步數、模組順序等 orchestration 常數散落在各處，沒有單一權威來源
   - Module 32 可能在獨立開發時使用了自己的步數定義
   - 沒有機制強制所有模組使用統一的進度契約

2. **缺少資料不可變性保護**: DataFrame 操作缺少明確的 copy-on-write 或 immutability 規範
   - Module 27 開發時可能未意識到 DataFrame 是共享引用
   - 沒有 schema validation 機制檢測非預期欄位洩漏

3. **缺少模組身份管理**: 編號型命名沒有唯一性檢查或命名空間隔離
   - American pricing 元件可能最初作為 Module 32 開發，後來 Module 32 被複用於組合策略
   - 沒有清晰的內部引擎 vs 面向用戶模組的命名規範

4. **增量開發的技術債**: 系統在快速迭代中累積了 orchestration-level 的不一致性
   - 每次新增模組時都可能引入新的 hard-coded literals
   - 缺少 code review checklist 防止這類結構性問題

## Correctness Properties

Property 1: Bug Condition - Unified Progress Total

_For any_ progress report call in the main analysis workflow, the fixed system SHALL use the same authoritative `TOTAL_ANALYSIS_STEPS` constant, ensuring monotonic and consistent progress percentage calculation across all modules.

**Validates: Requirements 3.1, 3.4, 3.8**

Property 2: Bug Condition - DataFrame Schema Immutability

_For any_ ATM selection operation in Module 27, the fixed system SHALL operate only on isolated working copies of option-chain DataFrames, ensuring the original `calls_df` and `puts_df` schemas remain unchanged and free from temporary analysis fields.

**Validates: Requirements 3.2, 3.5, 3.6**

Property 3: Bug Condition - Unique Module Identity

_For any_ numbered calculation-layer module file, the fixed system SHALL maintain a one-to-one mapping between module numbers and implementation files, ensuring unambiguous imports, logs, and requirements traceability.

**Validates: Requirements 3.3, 3.7**

Property 4: Preservation - Functional Equivalence

_For any_ analysis input that does not involve progress reporting mechanisms, DataFrame temporary field handling, or module naming resolution, the fixed system SHALL produce exactly the same functional results as the original system, preserving all pricing accuracy, strategy recommendations, and analysis completeness.

**Validates: Requirements 4.2, 4.3, 4.4, 4.5, 4.6, 4.7, 4.8, 4.9, 4.10**

## Fix Implementation

### BR-01: Unify Progress Total Definition

假設我們的根本原因分析正確，需要進行以下修改:

**File**: `calculation_layer/workflow_config.py` (新建或使用現有 config 檔案)

**Changes**:
1. **建立權威常數定義**:
   ```python
   # Authoritative progress contract for main analysis workflow
   TOTAL_ANALYSIS_STEPS = 32  # or dynamic calculation if conditional modules exist
   ```

2. **更新所有 report_progress 呼叫**:
   - 搜尋所有 `report_progress(` 呼叫
   - 將 hard-coded total 參數替換為 `TOTAL_ANALYSIS_STEPS`
   - 特別檢查 Module 32 的進度報告邏輯

3. **添加驗證機制** (optional but recommended):
   ```python
   def report_progress_validated(step, description):
       """Wrapper ensuring consistent total usage"""
       report_progress(step, TOTAL_ANALYSIS_STEPS, description)
   ```

4. **文檔更新**:
   - 在 workflow 文檔中說明 `TOTAL_ANALYSIS_STEPS` 的維護規則
   - 添加 code review checklist 項目: "Does this PR update TOTAL_ANALYSIS_STEPS if adding/removing modules?"

### BR-02: Prevent DataFrame Mutation in Module 27

**File**: `calculation_layer/module27_atm_selection.py` (或實際檔案名稱)

**Function**: ATM selection logic (可能在 `select_atm_options` 或類似函數中)

**Specific Changes**:
1. **建立隔離副本**:
   ```python
   # Before: calls_df['strike_diff'] = abs(calls_df['strike'] - current_price)
   # After:
   calls_work = calls_df.copy()
   calls_work['strike_diff'] = abs(calls_work['strike'] - current_price)
   
   puts_work = puts_df.copy()
   puts_work['strike_diff'] = abs(puts_work['strike'] - current_price)
   ```

2. **使用 working copy 進行所有暫時欄位操作**:
   - 所有 `strike_diff`、排序、篩選操作都在 `calls_work` / `puts_work` 上進行
   - 僅從 working copy 中提取最終需要的資料（如 ATM strike 值）

3. **確保原始 DataFrame 不被修改**:
   - 函數返回時，`calls_df` 和 `puts_df` 應保持原始 schema
   - 如果需要返回處理後的資料，返回 working copy 或提取的結果，不返回原始引用

4. **添加 schema 驗證** (optional but recommended):
   ```python
   # At function entry
   original_calls_columns = set(calls_df.columns)
   original_puts_columns = set(puts_df.columns)
   
   # ... ATM selection logic ...
   
   # At function exit
   assert set(calls_df.columns) == original_calls_columns, "calls_df schema污染"
   assert set(puts_df.columns) == original_puts_columns, "puts_df schema污染"
   ```

### BR-03: Remove Duplicated Module32 Numbering

**Recommended Approach**: Option B - Semantic Internal Naming

假設 American pricing 是內部定價引擎而非面向用戶的分析模組，建議採用語義化命名。

**Changes Required**:

1. **重命名檔案**:
   - `module32_american_pricing.py` → `american_option_pricer.py`
   - 保留 `module32_complex_strategies.py` 作為唯一的 Module 32

2. **更新所有 imports**:
   ```python
   # Before: from calculation_layer.module32_american_pricing import price_american_option
   # After: from calculation_layer.american_option_pricer import price_american_option
   ```

3. **更新 logs 與 comments**:
   - 搜尋所有提及 "module32" 且指向 American pricing 的地方
   - 更新為 "American option pricer" 或類似描述

4. **更新 requirements traceability**:
   - 如果 bugfix requirements 或其他文檔中有 module32 的引用，確保清楚區分
   - 建議在文檔中明確說明: "Module 32 = Complex Strategies Analysis"

5. **建立命名規範文檔** (optional but recommended):
   ```markdown
   ## Calculation Layer Naming Convention
   
   - `moduleXX_*.py`: User-facing analysis modules (XX = 01-32)
   - `*_pricer.py` / `*_engine.py`: Internal pricing/calculation engines
   - `pricing_engines/`: Directory for reusable pricing components (future)
   ```

**Alternative: Option C - Split Namespaces**

如果未來預期有更多內部引擎，可考慮:
```
calculation_layer/
  ├── modules/          # User-facing analysis modules
  │   ├── module01_*.py
  │   └── module32_complex_strategies.py
  └── pricing_engines/  # Internal engines
      └── american_option_pricer.py
```

## Testing Strategy

### Validation Approach

測試策略採用兩階段方法: 首先在未修復的程式碼上執行探索性測試以確認問題存在，然後驗證修復後的程式碼滿足所有 correctness properties 並保持功能等效性。

### Exploratory Bug Condition Checking

**Goal**: 在實作修復前，先在未修復的程式碼上執行測試，確認三個 bug conditions 確實存在，並理解其表現形式。

**Test Plan**: 撰寫測試模擬完整分析流程、Module 27 ATM 選擇、以及模組身份解析，在未修復的程式碼上執行以觀察失敗模式。

**Test Cases**:
1. **Progress Inconsistency Test**: 執行完整分析並記錄所有 `report_progress` 呼叫的 `total` 參數 (will fail on unfixed code - 預期看到不同的 total 值)
2. **DataFrame Mutation Test**: 在 Module 27 執行前後比較 `calls_df.columns` (will fail on unfixed code - 預期看到新增的 `strike_diff` 欄位)
3. **Duplicate Module Identity Test**: 掃描 calculation_layer 目錄尋找重複的模組編號 (will fail on unfixed code - 預期找到兩個 module32)
4. **Progress Monotonicity Test**: 驗證進度百分比是否單調遞增 (may fail on unfixed code - 預期看到進度跳躍)

**Expected Counterexamples**:
- Progress total 在 Module 32 處從 32 變為 5 或其他值
- `calls_df` 在 Module 27 執行後包含 `strike_diff` 欄位
- `module32` 編號被兩個不同檔案使用
- 進度百分比出現非單調變化（如從 96% 跳到 20%）

### Fix Checking

**Goal**: 驗證修復後的程式碼對所有觸發 bug condition 的輸入都產生預期的正確行為。

**BR-01 Fix Checking:**
```
FOR ALL progress_call IN main_analysis_workflow DO
  ASSERT progress_call.total = TOTAL_ANALYSIS_STEPS
END FOR

ASSERT TOTAL_ANALYSIS_STEPS is defined in exactly one location
ASSERT all modules import from authoritative source
```

**BR-02 Fix Checking:**
```
FOR ALL atm_selection_operation IN module27_workflow DO
  original_calls_schema <- calls_df.columns BEFORE operation
  original_puts_schema <- puts_df.columns BEFORE operation
  
  result <- perform_atm_selection(calls_df, puts_df, current_price)
  
  ASSERT calls_df.columns = original_calls_schema
  ASSERT puts_df.columns = original_puts_schema
  ASSERT 'strike_diff' NOT IN calls_df.columns
  ASSERT 'strike_diff' NOT IN puts_df.columns
END FOR
```

**BR-03 Fix Checking:**
```
FOR ALL module_file IN calculation_layer DO
  module_number <- extract_module_number(module_file.name)
  IF module_number IS NOT NULL THEN
    other_files <- calculation_layer WHERE file != module_file
    ASSERT NOT EXISTS other IN other_files WHERE
      extract_module_number(other.name) = module_number
  END IF
END FOR

ASSERT all imports resolve correctly
ASSERT no "module32" ambiguity in logs or documentation
```

### Preservation Checking

**Goal**: 驗證修復後的程式碼對所有不觸發 bug condition 的輸入都產生與原始程式碼相同的結果。

**Pseudocode:**
```
FOR ALL analysis_input WHERE NOT involves_progress_reporting_mechanism(analysis_input)
                         AND NOT involves_module27_atm_selection(analysis_input)
                         AND NOT involves_module_identity_resolution(analysis_input) DO
  ASSERT F'(analysis_input) = F(analysis_input)
END FOR
```

**Testing Approach**: Property-based testing 對 preservation checking 特別有價值，因為:
- 自動生成大量測試案例覆蓋輸入域
- 捕捉手動單元測試可能遺漏的邊界情況
- 提供強保證: 所有非 buggy 輸入的行為保持不變

**Test Plan**: 先在未修復的程式碼上觀察現有行為，然後撰寫 property-based tests 捕捉該行為，確保修復後保持一致。

**Test Cases**:
1. **Pricing Accuracy Preservation**: 對相同的 option parameters，驗證 Black-Scholes 和 American pricing 結果不變
2. **Module 27 Functional Equivalence**: 對相同的 option chains 和 current price，驗證 ATM strike 選擇結果不變
3. **Strategy Analysis Preservation**: 對相同的 market data，驗證 Module 32 組合策略分析結果不變
4. **Full Workflow Completeness**: 驗證完整分析流程執行所有 32 個模組，不遺漏任何步驟

### Unit Tests

- 測試 `TOTAL_ANALYSIS_STEPS` 常數在所有 `report_progress` 呼叫中被正確使用
- 測試 Module 27 的 working copy 建立邏輯，確保原始 DataFrame 不被修改
- 測試重命名後的 American pricing 模組可正確 import 並執行
- 測試進度百分比計算的單調性
- 測試 schema validation assertions (如果實作)

### Property-Based Tests

- 生成隨機的分析流程狀態，驗證進度報告始終使用統一的 total
- 生成隨機的 option chain 配置，驗證 Module 27 不污染原始 DataFrame
- 生成隨機的 pricing 參數，驗證重命名後的 American pricer 結果與原始版本一致
- 測試多次重複執行相同分析，確認無 schema drift 或累積污染

### Integration Tests

- 執行完整的 32 模組分析流程，驗證進度從 1/32 到 32/32 單調遞增
- 執行包含 Module 27 的完整流程，驗證最終報表不包含 `strike_diff` 等暫時欄位
- 執行依賴 American pricing 的完整流程，驗證所有 imports 正確解析且結果準確
- 執行兩次相同的完整分析，驗證結果完全一致（無狀態洩漏）
