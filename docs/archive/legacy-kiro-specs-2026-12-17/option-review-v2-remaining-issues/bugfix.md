# Bugfix Requirements Document

## Introduction

本文檔定義 option-review-v2 所識別之三項高優先級殘留問題的正式修復需求，作為後續 issue 拆分、patch 實作、code review、回歸驗收與 PR 說明的統一依據。

這三項問題雖然分別表現在進度顯示、共享資料處理與模組命名上，但本質上都屬於 orchestration layer 缺少集中式規則的問題：
- workflow 常數沒有單一權威來源
- 共享資料物件缺少不可污染保護
- 模組身份命名缺少唯一性與可追蹤性

本文件的目標不是修改分析模型本身，而是提升系統在可維護性、可測試性、可觀測性與 runtime 一致性上的工程品質。

## Scope Statement

本輪 bugfix scope 僅涵蓋以下三類 orchestration / structure-level 問題：

1. Progress total definition inconsistency
2. Module 27 ATM-selection path 的共享 DataFrame 原地污染風險
3. calculation layer duplicated module numbering

除非實作過程中發現強耦合依賴，否則本輪不改動核心定價公式、策略演算法、上游資料來源 schema 或報表視覺呈現。

## Bug Analysis

### Current Behavior (Defect)

1.1 WHEN Module 32 報告進度 THEN 系統使用與其他模組不同的 `report_progress(..., total, ...)` 分母，造成進度總步數定義不一致

1.2 WHEN Module 27 處理多到期日 ATM 選擇 THEN 系統直接在共享的 `calls_df` / `puts_df` 上添加 `strike_diff` 等暫時欄位，未先建立隔離副本

1.3 WHEN 系統引用 American pricing 模組 THEN calculation layer 內存在兩個共享 `module32` 身份的檔案，形成 duplicated module numbering

**Note**: After BR-03 fix, `module32_american_pricing.py` has been renamed to `american_option_pricer.py`. Module 32 now unambiguously refers to `module32_complex_strategies.py` (Complex Strategies Analysis) only.

### Defect Consequences (Impact)

2.1 WHEN progress callback 的 `total` 定義不一致 THEN UI、CLI、logs 或其他外部進度觀察者可能顯示錯誤百分比或出現非單調進度跳動

2.2 WHEN 共享 option-chain DataFrame 被原地修改 THEN 暫時欄位可能洩漏到下游模組、重試流程、序列化輸出或 debug/validation 邏輯中，造成 schema 污染與行為不一致

2.3 WHEN 兩個檔案共享同一個模組編號 THEN code review、bug report、requirements traceability、log interpretation 與後續維護都更容易混淆

2.4 WHEN orchestration 規則沒有集中化 THEN 後續新增模組或重構流程時，工程師更容易引入新的 duplicated literals、隱式 side effects 與命名衝突

### Expected Behavior (Correct)

3.1 WHEN 任何模組報告進度 THEN 系統 SHALL 統一使用同一個 authoritative progress-total definition

3.2 WHEN Module 27 進行 ATM 選擇 THEN 系統 SHALL 僅在 working copy 或等價的 ephemeral structure 上建立暫時欄位

3.3 WHEN 系統引用 American pricing 元件 THEN 系統 SHALL 使用唯一、可追蹤、無歧義的命名身份，不與報表型 module 編號衝突

3.4 WHEN 完整分析運行 THEN 系統 SHALL 產生單調遞增的進度輸出，百分比不會向後跳躍或中途改變分母

3.5 WHEN ATM 選擇流程完成 THEN 原始 option-chain DataFrame SHALL 保持 schema 穩定，不包含暫時分析欄位

3.6 WHEN 重複運行完整分析 THEN 系統 SHALL 不累積暫時欄位、不發生 schema drift，也不因共享資料污染而改變結果

3.7 WHEN repo 內的 calculation-layer 元件採用編號命名 THEN 系統 SHALL 維持 one-module-one-number 原則

3.8 WHEN 未來新增模組 THEN 系統 SHALL 只需修改 authoritative workflow definition，而非多處 scattered literals 或曖昧命名

### Unchanged Behavior (Regression Prevention)

4.1 WHEN 其他模組報告進度 THEN 系統 SHALL CONTINUE TO 正確顯示進度描述與完成比例

4.2 WHEN Module 27 計算 ATM 期權 THEN 系統 SHALL CONTINUE TO 正確找到最接近當前股價的行使價

4.3 WHEN Module 27 返回多到期日比較結果 THEN 系統 SHALL CONTINUE TO 包含所有必要的到期日分析資料

4.4 WHEN 系統使用 American pricing 功能 THEN 系統 SHALL CONTINUE TO 正確計算美式期權價格

4.5 WHEN Module 32 執行組合策略分析 THEN 系統 SHALL CONTINUE TO 正確分析高級組合策略

4.6 WHEN 修正 progress contract 後運行完整分析 THEN 系統 SHALL CONTINUE TO 執行所有現有模組，不遺漏任何分析步驟

4.7 WHEN ATM-selection path 改為 non-mutating 實作後 THEN Module 27 的功能性結果 SHALL CONTINUE TO 與修正前等效

4.8 WHEN American pricing 元件重命名或搬移後 THEN 所有依賴其功能的 imports、logs、requirements、comments 與測試 SHALL CONTINUE TO 正確解析與執行

4.9 WHEN 下游模組接收 option-chain 輸入 THEN 系統 SHALL CONTINUE TO 只提供規範的業務 schema，不包含暫時分析欄位

4.10 WHEN Black-Scholes、American pricing 或其他既有定價公式執行 THEN 系統 SHALL CONTINUE TO 保持現有準確性，不受 orchestration-level bugfix 影響



## Requirement Details

### BR-01: Unify progress total definition in main analysis workflow

**Problem**
The analysis workflow currently uses inconsistent `total` values when reporting progress through `report_progress()`. This means the workflow does not have a single authoritative progress contract.

**Fix Goal**
Standardize progress reporting so that the complete analysis flow uses one shared and authoritative total-step definition.

**Acceptance Criteria**
- All `report_progress()` calls in the full analysis path use the same `total` definition
- No module-specific progress call may introduce a different denominator
- The total-step definition is declared in one authoritative location only
- A full analysis run produces monotonic progress output without denominator switching
- Adding a future module requires updating only the authoritative definition, not many scattered literals

**Patch Boundary**
This patch fixes progress orchestration only.

This patch SHALL NOT:
- modify calculation logic
- reorder business modules for analytical reasons
- change report content or pricing output

**Suggested Implementation**
- Introduce a constant such as `TOTAL_ANALYSIS_STEPS`, or a dynamic total builder if optional modules are enabled conditionally
- Replace all hard-coded totals in `report_progress(step, total, ...)` with the shared authoritative source
- Add a simple validation helper or review checklist to prevent future denominator drift

**Test Focus**
- Run one standard full analysis and verify the denominator stays constant from start to finish
- Verify percentage progression is monotonic
- Verify logs, callbacks and UI consumers all render the same denominator

---

### BR-02: Prevent in-place DataFrame mutation in Module 27 ATM-selection path

**Problem**
The Module 27 ATM-selection workflow currently introduces temporary strike-distance processing on option-chain DataFrames in a way that may mutate shared data objects in place.

**Fix Goal**
Ensure that all temporary fields used for ATM selection are applied only to isolated working copies or equivalent ephemeral structures, while the original option-chain DataFrames remain schema-stable.

**Acceptance Criteria**
- The original `calls_df` and `puts_df` are never modified in place by Module 27 preparation logic
- Temporary fields such as `strike_diff` exist only on copied working frames or non-persistent intermediate structures
- Downstream modules receive only canonical option-chain business schema
- Repeated analysis runs do not accumulate temporary columns or exhibit schema drift
- Code review can clearly identify where safe working copies are created

**Patch Boundary**
This patch fixes data immutability and schema hygiene only.

This patch SHALL NOT:
- change the ATM-selection algorithm itself unless required for non-mutating implementation
- change strike ranking semantics
- change Module 27 recommendation logic or expiry scoring model

**Suggested Implementation**
- Create working copies before adding helper columns: `calls_work = calls_df.copy()` and `puts_work = puts_df.copy()`
- Prefer temporary Series / pure expressions over column mutation where practical
- If the same ATM-selection logic appears in multiple paths, extract a helper that guarantees non-mutating behavior by design
- Add before/after schema assertions in tests

**Test Focus**
- Record original column names before ATM-selection logic runs
- Assert original schemas remain unchanged afterward
- Run the same analysis twice in one process and confirm no helper columns leak downstream
- Confirm Module 27 results remain functionally equivalent after refactor

---

### BR-03: Remove duplicated module32 numbering from calculation layer

**Problem**
The calculation layer currently contains two different implementation files that share the same `module32` identity, creating ambiguity between numbered analysis modules and internal pricing logic.

**Fix Goal**
Restore a unique and unambiguous identity model so that no two calculation-layer files share the same authoritative module identity.

**Acceptance Criteria**
- No two numbered calculation-layer files share the same module number
- All imports, logs, comments, requirements references and documentation use the corrected authoritative identity
- Existing American pricing functionality continues to work after rename/refactor
- Existing complex strategy functionality continues to work after rename/refactor
- The selected naming scheme is documented for future contributors

**Patch Boundary**
This patch fixes naming / structural identity only.

This patch SHALL NOT:
- alter pricing formulas
- alter complex-strategy business logic
- silently mix architectural cleanup with unrelated feature work

**Recommended Resolution Options**

**Option A: Renumber the pricing helper**
Use the next available module number if the American pricing component is intended to remain a user-facing numbered analysis module.

**Option B: Adopt semantic internal naming**
Rename the pricing helper to a semantic internal name such as `american_option_pricer.py` or equivalent, if it is an internal engine rather than a numbered report-facing module.

**Option C: Split namespaces**
Reserve `moduleXX_*` naming only for report-facing analysis modules and move reusable pricing engines into a separate namespace such as `pricing_engines/` or `core_pricing/`.

**Preferred Direction**
Option B or Option C is preferred if American pricing is primarily an internal dependency rather than a standalone end-user analysis module.

**Test Focus**
- Confirm all imports resolve correctly after rename/refactor
- Run pricing paths that depend on the American pricing engine and verify no import errors occur
- Run the complex-strategies path and verify logs, labels and report sections remain correct
- Perform repo-wide search to confirm each numbered module identifier has one authoritative owner only

---

## Bug Condition Analysis

### BR-01: Progress Total Inconsistency

**Bug Condition Function:**
```pascal
FUNCTION isBugCondition_BR01(progress_call)
  INPUT: progress_call of type ProgressReportCall
  OUTPUT: boolean

  RETURN progress_call.total != TOTAL_ANALYSIS_STEPS
END FUNCTION
```

**Property Specification:**
```pascal
FOR ALL progress_call IN analysis_workflow DO
  ASSERT progress_call.total = TOTAL_ANALYSIS_STEPS
END FOR

ASSERT TOTAL_ANALYSIS_STEPS is defined in one authoritative location
```

**Preservation Goal:**
```pascal
FOR ALL progress_event IN existing_workflow DO
  ASSERT F'(progress_event).description = F(progress_event).description
  ASSERT F'(progress_event).step_order = F(progress_event).step_order
END FOR
```

### BR-02: Module 27 DataFrame Mutation

**Bug Condition Function:**
```pascal
FUNCTION isBugCondition_BR02(dataframe_operation)
  INPUT: dataframe_operation of type DataFrameOperation
  OUTPUT: boolean

  RETURN (dataframe_operation.target IN [calls_df, puts_df]) AND
         (dataframe_operation.adds_temporary_column = TRUE) AND
         (dataframe_operation.uses_copy = FALSE)
END FUNCTION
```

**Property Specification:**
```pascal
FOR ALL atm_selection IN module27_workflow DO
  original_calls_schema <- calls_df.columns
  original_puts_schema <- puts_df.columns

  result <- perform_atm_selection'(calls_df, puts_df)

  ASSERT calls_df.columns = original_calls_schema
  ASSERT puts_df.columns = original_puts_schema
  ASSERT 'strike_diff' NOT IN calls_df.columns
  ASSERT 'strike_diff' NOT IN puts_df.columns
END FOR
```

**Preservation Goal:**
```pascal
FOR ALL input_case IN valid_module27_inputs DO
  ASSERT F'(input_case).atm_call_strike = F(input_case).atm_call_strike
  ASSERT F'(input_case).atm_put_strike = F(input_case).atm_put_strike
  ASSERT F'(input_case).expiry_comparison = F(input_case).expiry_comparison
END FOR
```

### BR-03: Duplicated Module Numbering

**Bug Condition Function:**
```pascal
FUNCTION isBugCondition_BR03(module_file)
  INPUT: module_file of type CalculationLayerFile
  OUTPUT: boolean

  module_number <- extract_module_number(module_file.name)
  other_files <- calculation_layer_files WHERE file != module_file

  RETURN EXISTS other_file IN other_files WHERE
    extract_module_number(other_file.name) = module_number
END FUNCTION
```

**Property Specification:**
```pascal
FOR ALL module_file IN calculation_layer DO
  module_number <- extract_module_number(module_file.name)
  IF module_number IS NOT NULL THEN
    ASSERT NOT EXISTS other IN calculation_layer WHERE
      other != module_file AND
      extract_module_number(other.name) = module_number
  END IF
END FOR
```

**Preservation Goal:**
```pascal
FOR ALL pricing_request WHERE uses_american_pricing(pricing_request) DO
  ASSERT F'(pricing_request).price = F(pricing_request).price
END FOR

FOR ALL strategy_request WHERE uses_complex_strategies(strategy_request) DO
  ASSERT F'(strategy_request).analysis = F(strategy_request).analysis
END FOR
```

## Design Principles

後續實作與驗收應遵守以下共通原則：

- 所有 workflow-level 常數必須只有一個 authoritative definition
- 所有共享 market-data objects 在進入 module-specific preprocessing 時，必須避免 in-place mutation
- 所有編號型模組必須維持 one-module-one-number 原則
- requirement、log、import、file name、report 名稱之間的 module identity 必須可一一對照
- bugfix 應優先修正 orchestration consistency，不應在第一輪 patch 中擴大改動核心計價公式或策略邏輯

## Priority and Dependencies

| Priority | Requirement ID | Title | Reason |
|---|---|---|---|
| P0 | BR-01 | Unify progress total definition | 影響所有進度呈現與流程觀測，修復成本低、收益高 |
| P0 | BR-02 | Prevent DataFrame mutation in Module 27 | 直接涉及共享資料污染與 schema 漂移風險 |
| P1 | BR-03 | Remove duplicated module32 numbering | 主要是結構治理與命名一致性，但對長期維護非常重要 |

**Recommended Patch Order**
1. Patch 1: Progress consistency patch
2. Patch 2: Non-mutating ATM-selection patch
3. Patch 3: Module identity cleanup patch

**Dependency Note**
- BR-01 幾乎可獨立修正，優先處理
- BR-02 應在進一步擴大 Module 27 功能前修正
- BR-03 適合在 BR-01、BR-02 完成後處理，以降低 rename 與邏輯修補混雜造成的 review 複雜度

## Definition of Done

本文件所列 bugfix 僅在以下條件全部滿足時才視為完成：

- 對應 patch 已合併到目標分支
- Acceptance Criteria 已逐條驗證
- 相關 imports、logs、註解、requirements references、文件與命名已同步更新
- Full analysis smoke test 通過
- 未引入新的 progress inconsistency
- 未引入 schema leakage 或 temporary-column drift
- Repo-wide search 可證明不存在 duplicated numbered module identity
- 變更範圍符合各 patch boundary，未混入無關 feature work

## Out of Scope

以下內容不在本輪 bugfix scope 內：

- Black-Scholes / American pricing 公式本身的準確性調整
- Module 27 推薦邏輯與多到期日策略評分模型改寫
- 前端報表版面或視覺設計調整
- option-chain 上游抓取來源的 schema 重設計
- calculation layer 的大規模重分層或全面架構重寫

若後續需要處理上述主題，應獨立建立新需求，不應混入本輪 bugfix patch。

## Review and Validation Checklist

正式驗收時，至少應執行以下檢查：

1. Full analysis smoke test
2. Progress log consistency check
3. Option-chain schema immutability check
4. Repo-wide duplicate module identity scan
5. Import resolution check after rename/refactor
6. One logical patch boundary check per requirement
