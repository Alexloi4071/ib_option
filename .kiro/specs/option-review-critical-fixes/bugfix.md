# Bugfix Requirements Document

## Introduction

本文檔針對 option-review.md 中識別的四個關鍵問題進行修復。這些問題影響 main.py 中的 IV（隱含波動率）處理、初始化邏輯和數據完整性。主要影響範圍包括 Module 15-26 的波動率計算、定價模型和數據流。

核心問題：
- IV 單位污染導致波動率計算錯誤（28% → 2800%）
- 重複初始化造成代碼混亂
- DataFrame 原地修改污染上游數據
- Module 26 IV 單位不一致

## Bug Analysis

### Current Behavior (Defect)

1.1 WHEN Module 18 檢測到 ATM IV 與 Market IV 差異顯著時 THEN 系統將百分比值（28.0）寫回 `volatility_estimate` 變量（應為小數 0.28）

1.2 WHEN 後續模組（Module 19, 23, 25, 26）使用被污染的 `volatility_estimate` 時 THEN 系統將百分比值當作小數使用，導致波動率放大 100 倍（0.28 → 28 → 2800%）

1.3 WHEN `OptionsAnalysisSystem.__init__()` 執行時 THEN 系統初始化 OutputPathManager 和 ReportGenerator 兩次（lines 147-152），第二組覆蓋第一組

1.4 WHEN Module 26 處理 option_chain 數據時 THEN 系統直接在原始 DataFrame 上添加 `distance` 欄位（line 2919: `calls_df['distance'] = ...`）

1.5 WHEN Module 26 獲取 IV 數據時 THEN 系統直接使用 `analysis_data['implied_volatility']`（百分比格式）傳遞給 LongOptionAnalyzer，未轉換為小數格式

### Expected Behavior (Correct)

2.1 WHEN Module 18 需要更新全局 IV 時 THEN 系統 SHALL 保持 `volatility_estimate` 為小數格式（例如：atm_iv_for_rank = 0.28），並僅在 log/報表顯示時轉換為百分比

2.2 WHEN 任何模組使用 `volatility_estimate` 進行計算時 THEN 系統 SHALL 確保該值始終為小數格式（0.28 表示 28%），所有 pricing/Greeks/parity/smile 分析器接收一致的小數單位

2.3 WHEN `OptionsAnalysisSystem.__init__()` 執行時 THEN 系統 SHALL 只保留一組初始化邏輯：`OutputPathManager(settings.OUTPUT_DIR)` 和 `ReportGenerator(settings.OUTPUT_DIR, self.output_manager)`

2.4 WHEN Module 26 需要計算 strike distance 時 THEN 系統 SHALL 使用 `.copy()` 創建 DataFrame 副本後再添加 `distance` 欄位，避免污染上游 option_chain

2.5 WHEN Module 26 傳遞 IV 給 LongOptionAnalyzer 時 THEN 系統 SHALL 將 `analysis_data['implied_volatility']` 從百分比轉換為小數格式（iv_decimal = iv_pct / 100.0）

### Unchanged Behavior (Regression Prevention)

3.1 WHEN Module 17 初始化 `volatility_estimate` 時 THEN 系統 SHALL CONTINUE TO 使用 `volatility_raw / 100.0` 將百分比轉換為小數

3.2 WHEN `analysis_data['implied_volatility']` 用於 log 或報表輸出時 THEN 系統 SHALL CONTINUE TO 保持百分比格式（例如 28.0 表示 28%）

3.3 WHEN Module 15/16 使用 AmericanOptionPricer 計算美式期權理論價時 THEN 系統 SHALL CONTINUE TO 接收小數格式的波動率參數

3.4 WHEN Module 22/25 使用 option_chain 數據時 THEN 系統 SHALL CONTINUE TO 接收未被修改的原始 DataFrame

3.5 WHEN 其他模組（非 Module 26）使用 `analysis_data['implied_volatility']` 時 THEN 系統 SHALL CONTINUE TO 正確處理百分比到小數的轉換

3.6 WHEN ReportGenerator 和 OutputPathManager 執行其核心功能時 THEN 系統 SHALL CONTINUE TO 正常生成報告和管理輸出路徑
