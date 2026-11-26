# Requirements Document

## Introduction

本規格文檔定義了期權系統數據集成修復需求，解決三個關鍵問題：
1. Module 13, 14 無法接收 Finviz 額外數據（insider_own, inst_own 等）
2. Module 20 基本面健康檢查因數據不足而跳過執行
3. Module 3 套戥水位使用錯誤的股票遠期價而非期權理論價

## Glossary

- **System**: 《期權制勝》量化交易系統
- **Finviz**: 免費的股票基本面數據源
- **DataFetcher**: 數據獲取層，負責從多個 API 獲取數據
- **Module 13**: 倉位分析模塊
- **Module 14**: 12監察崗位模塊
- **Module 20**: 基本面健康檢查模塊
- **Module 3**: 套戥水位計算模塊
- **Module 2**: 遠期理論價計算模塊（Fair Value）
- **Module 15**: Black-Scholes 期權定價模塊
- **Insider Ownership**: 內部人持股比例
- **Institutional Ownership**: 機構持股比例
- **Forward Price**: 股票遠期理論價格
- **Option Theoretical Price**: 期權理論價值

## Requirements

### Requirement 1: Finviz 數據傳遞到 Module 13, 14

**User Story:** 作為系統用戶，我希望 Module 13 和 Module 14 能夠接收並使用 Finviz 提供的額外基本面數據，以便進行更全面的倉位分析和監察。

#### Acceptance Criteria

1. WHEN DataFetcher 從 Finviz 獲取數據時，THE System SHALL 將 insider_own, inst_own, short_float, avg_volume 等字段保存到 analysis_data
2. WHEN main.py 調用 Module 13 時，THE System SHALL 將 Finviz 數據作為參數傳遞給 calculate() 方法
3. WHEN main.py 調用 Module 14 時，THE System SHALL 將 Finviz 數據作為參數傳遞給 calculate() 方法
4. WHEN Module 13 接收到 Finviz 數據時，THE System SHALL 在分析結果中包含這些數據
5. WHEN Module 14 接收到 Finviz 數據時，THE System SHALL 在監察結果中包含這些數據

### Requirement 2: Module 20 數據來源修復

**User Story:** 作為系統用戶，我希望 Module 20 基本面健康檢查能夠正常執行，使用 Finviz 或其他可用數據源獲取必要的基本面數據。

#### Acceptance Criteria

1. WHEN main.py 執行 Module 20 時，THE System SHALL 優先從 Finviz 獲取基本面數據（peg_ratio, roe, profit_margin, debt_eq, inst_own）
2. IF Finviz 數據不可用，THEN THE System SHALL 嘗試從 Yahoo Finance 獲取相應數據
3. WHEN 獲取到足夠的基本面數據時，THE System SHALL 執行 Module 20 計算
4. WHEN 基本面數據不足時，THE System SHALL 記錄警告但不應跳過整個模塊
5. WHEN Module 20 執行完成時，THE System SHALL 在報告中明確標示數據來源

### Requirement 3: Module 3 使用正確的期權理論價

**User Story:** 作為期權交易者，我希望 Module 3 套戥水位計算使用正確的期權理論價（而非股票遠期價），以便準確識別套利機會。

#### Acceptance Criteria

1. WHEN main.py 執行 Module 3 時，THE System SHALL 使用 Module 15 (Black-Scholes) 計算的期權理論價作為 fair_value
2. WHEN Module 15 計算完成時，THE System SHALL 將期權理論價保存到 analysis_results
3. WHEN Module 3 計算套戥水位時，THE System SHALL 從 analysis_results 獲取期權理論價
4. WHEN Module 3 輸出結果時，THE System SHALL 明確標示使用的是期權理論價而非股票遠期價
5. WHERE Module 2 的股票遠期價仍需保留，THE System SHALL 在報告中區分兩者的用途

### Requirement 4: 數據流完整性驗證

**User Story:** 作為系統維護者，我希望系統能夠驗證數據在各模塊間的傳遞是否完整，以便及時發現數據丟失問題。

#### Acceptance Criteria

1. WHEN DataFetcher 獲取數據後，THE System SHALL 記錄獲取到的所有字段名稱
2. WHEN main.py 傳遞數據給各模塊時，THE System SHALL 驗證必需字段是否存在
3. IF 必需字段缺失，THEN THE System SHALL 記錄警告並嘗試使用默認值或降級方案
4. WHEN 模塊執行完成時，THE System SHALL 在日誌中記錄使用的數據來源
5. WHEN 生成最終報告時，THE System SHALL 包含數據完整性檢查結果

### Requirement 5: 錯誤處理和降級策略

**User Story:** 作為系統用戶，我希望在數據獲取失敗時，系統能夠使用降級方案而不是完全跳過模塊執行。

#### Acceptance Criteria

1. WHEN Finviz 數據獲取失敗時，THE System SHALL 嘗試從 Yahoo Finance 獲取替代數據
2. WHEN 所有外部數據源失敗時，THE System SHALL 使用合理的默認值並在報告中標註
3. WHEN 期權理論價計算失敗時，THE System SHALL 記錄錯誤但不應中斷整個分析流程
4. WHEN 模塊因數據不足無法執行時，THE System SHALL 在報告中明確說明原因
5. WHEN 使用降級方案時，THE System SHALL 在日誌和報告中明確標示

### Requirement 6: 報告輸出優化

**User Story:** 作為系統用戶，我希望最終報告能夠清晰地展示所有數據來源和計算結果，以便理解分析的可靠性。

#### Acceptance Criteria

1. WHEN 生成報告時，THE System SHALL 在 Module 3 部分明確標示使用的是期權理論價
2. WHEN 生成報告時，THE System SHALL 在 Module 13, 14 部分展示 Finviz 額外數據
3. WHEN 生成報告時，THE System SHALL 在 Module 20 部分展示基本面健康分數和數據來源
4. WHEN 使用降級數據時，THE System SHALL 在報告中用特殊標記（如 ⚠）標示
5. WHEN 報告生成完成時，THE System SHALL 包含數據來源摘要部分

### Requirement 7: 測試和驗證

**User Story:** 作為系統維護者，我希望所有修復都經過測試驗證，以便確保問題得到真正解決。

#### Acceptance Criteria

1. WHEN 修復完成後，THE System SHALL 能夠成功執行完整的分析流程
2. WHEN 測試 Module 13, 14 時，THE System SHALL 驗證 Finviz 數據已正確傳遞
3. WHEN 測試 Module 20 時，THE System SHALL 驗證基本面健康檢查正常執行
4. WHEN 測試 Module 3 時，THE System SHALL 驗證使用的是期權理論價而非股票遠期價
5. WHEN 所有測試通過時，THE System SHALL 生成完整的測試報告
