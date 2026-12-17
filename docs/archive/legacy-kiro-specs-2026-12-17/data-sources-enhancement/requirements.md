# Requirements Document

## Introduction

本規格文檔定義了數據源增強需求，基於完整的數據源分析報告，解決以下關鍵問題：
1. **P0**: 為 Finnhub 業績日曆添加降級方案
2. **P0**: 修復 Yahoo Finance V2 集成問題
3. **P1**: 實現 RapidAPI 作為備用數據源
4. **P1**: 增強 Finviz 錯誤處理

這些改進將提高系統的數據可靠性和容錯能力。

## Glossary

- **System**: 《期權制勝》量化交易系統
- **DataFetcher**: 數據獲取層，負責從多個 API 獲取數據並實現降級策略
- **Finnhub**: 提供業績日曆和派息日曆的數據源（岗位9和岗位10）
- **Yahoo Finance V2**: Yahoo 官方 API，提供股票和期權數據
- **YahooDataParser**: 解析 Yahoo Finance V2 API 響應的工具類
- **RapidAPI**: 第三方 API 市場，提供 Yahoo Finance 數據的備用訪問
- **Finviz**: 免費的股票基本面數據抓取器
- **Earnings Calendar**: 業績發布日期（岗位10監察）
- **Dividend Calendar**: 派息日期（岗位9監察）
- **Fallback Strategy**: 降級策略，當主要數據源失敗時使用備用方案
- **API Failure**: API 故障，記錄數據源失敗的情況

## Requirements

### Requirement 1: Finnhub 業績日曆降級方案

**User Story:** 作為系統用戶，我希望當 Finnhub 業績日曆 API 失敗時，系統能夠使用備用方案獲取業績日期，以便岗位10監察功能持續可用。

#### Acceptance Criteria

1. WHEN Finnhub earnings_calendar API 失敗時，THEN THE System SHALL 嘗試從 yfinance 獲取業績日期
2. WHEN yfinance 提供 calendar 數據時，THE System SHALL 解析並轉換為標準格式
3. IF yfinance calendar 數據不可用，THEN THE System SHALL 使用歷史業績日期推測下次日期
4. WHEN 使用推測日期時，THE System SHALL 在結果中標註 "estimated" 標記
5. WHEN 所有方案都失敗時，THE System SHALL 返回 None 並記錄詳細錯誤信息

### Requirement 2: Yahoo Finance V2 集成修復

**User Story:** 作為系統維護者，我希望 Yahoo Finance V2 客戶端能夠正常工作並被系統充分利用，以便提供更可靠的數據獲取能力。

#### Acceptance Criteria

1. WHEN YahooFinanceV2Client 初始化時，THE System SHALL 驗證所有必需的依賴項已正確導入
2. WHEN YahooDataParser 類不存在時，THE System SHALL 創建該類並實現所有必需的解析方法
3. WHEN 解析 quote 數據時，THE System SHALL 正確提取 currentPrice, marketCap, pe_ratio, eps 等字段
4. WHEN 解析 option_chain 數據時，THE System SHALL 正確提取 calls 和 puts 數據並轉換為 DataFrame
5. WHEN Yahoo V2 API 調用成功時，THE System SHALL 記錄使用 Yahoo V2 作為數據源

### Requirement 3: RapidAPI 實現

**User Story:** 作為系統用戶，我希望系統能夠使用 RapidAPI 作為最終降級方案，以便在其他數據源都失敗時仍能獲取基本數據。

#### Acceptance Criteria

1. WHEN DataFetcher 初始化時，THE System SHALL 創建 RapidAPI 客戶端（如果 API Key 已配置）
2. WHEN 實現 RapidAPI 客戶端時，THE System SHALL 支持獲取股票報價（quote）
3. WHEN 實現 RapidAPI 客戶端時，THE System SHALL 支持獲取歷史數據（historical_data）
4. WHEN RapidAPI 被調用時，THE System SHALL 遵守速率限制（500次/月）
5. WHEN RapidAPI 作為降級方案使用時，THE System SHALL 在日誌中記錄使用情況

### Requirement 4: Finviz 錯誤處理增強

**User Story:** 作為系統用戶，我希望當 Finviz 部分數據缺失時，系統能夠優雅地處理並使用可用數據，而不是完全失敗。

#### Acceptance Criteria

1. WHEN Finviz 返回部分數據時，THE System SHALL 記錄哪些字段可用、哪些字段缺失
2. WHEN 關鍵字段（price, eps, pe）缺失時，THE System SHALL 嘗試從 yfinance 補充這些字段
3. WHEN 非關鍵字段缺失時，THE System SHALL 使用 None 值並繼續處理
4. WHEN Finviz 網頁結構變化導致解析失敗時，THE System SHALL 記錄詳細錯誤並降級到 yfinance
5. WHEN Finviz 數據質量驗證失敗時，THE System SHALL 在日誌中記錄警告並標註數據來源


### Requirement 5: 降級策略統一和優化

**User Story:** 作為系統維護者，我希望所有數據獲取方法都遵循統一的降級策略模式，以便提高代碼可維護性和一致性。

#### Acceptance Criteria

1. WHEN 任何數據獲取方法失敗時，THE System SHALL 按照預定義的優先級順序嘗試降級方案
2. WHEN 使用降級方案時，THE System SHALL 調用 _record_fallback() 記錄使用的數據源
3. WHEN API 調用失敗時，THE System SHALL 調用 _record_api_failure() 記錄失敗詳情
4. WHEN 所有降級方案都失敗時，THE System SHALL 返回 None 或空數據結構（而非拋出異常）
5. WHEN 降級策略執行完成時，THE System SHALL 在日誌中輸出完整的嘗試路徑

### Requirement 6: 數據源狀態監控

**User Story:** 作為系統用戶，我希望能夠查看所有數據源的健康狀態和使用統計，以便了解系統的數據獲取情況。

#### Acceptance Criteria

1. WHEN 調用 get_api_status_report() 時，THE System SHALL 返回所有數據源的故障記錄
2. WHEN 生成狀態報告時，THE System SHALL 包含每個數據源的調用次數和成功率
3. WHEN 生成狀態報告時，THE System SHALL 包含降級方案的使用統計
4. WHEN 生成狀態報告時，THE System SHALL 包含自主計算模塊的使用統計
5. WHEN 狀態報告生成完成時，THE System SHALL 提供數據源健康度評分

### Requirement 7: 錯誤日誌增強

**User Story:** 作為系統維護者，我希望錯誤日誌能夠提供足夠的上下文信息，以便快速定位和解決數據獲取問題。

#### Acceptance Criteria

1. WHEN API 調用失敗時，THE System SHALL 記錄完整的錯誤堆棧
2. WHEN 記錄 API 失敗時，THE System SHALL 包含請求 URL、參數和響應狀態碼
3. WHEN 記錄降級使用時，THE System SHALL 包含原始數據源失敗原因
4. WHEN 數據解析失敗時，THE System SHALL 記錄原始響應數據（截斷到合理長度）
5. WHEN 生成日誌時，THE System SHALL 使用結構化格式便於後續分析

### Requirement 8: 測試和驗證

**User Story:** 作為系統維護者，我希望所有數據源改進都經過充分測試，以便確保功能正常且不引入新問題。

#### Acceptance Criteria

1. WHEN 測試 Finnhub 降級時，THE System SHALL 模擬 Finnhub 失敗並驗證降級到 yfinance
2. WHEN 測試 Yahoo V2 時，THE System SHALL 驗證 YahooDataParser 能正確解析所有數據類型
3. WHEN 測試 RapidAPI 時，THE System SHALL 驗證 API 調用格式和響應解析正確
4. WHEN 測試 Finviz 錯誤處理時，THE System SHALL 驗證部分數據可用時的優雅降級
5. WHEN 所有測試通過時，THE System SHALL 生成測試覆蓋率報告

### Requirement 9: 文檔更新

**User Story:** 作為系統用戶，我希望文檔能夠反映最新的數據源配置和使用方法，以便正確配置和使用系統。

#### Acceptance Criteria

1. WHEN 實現新的降級方案時，THE System SHALL 更新 DATA_SOURCES_COMPLETE_ANALYSIS.md
2. WHEN 添加新的數據源時，THE System SHALL 更新 .env 文件的註釋說明
3. WHEN 修改 API 配置時，THE System SHALL 更新 config/api_config.py 的文檔字符串
4. WHEN 實現完成時，THE System SHALL 創建或更新使用示例文檔
5. WHEN 文檔更新完成時，THE System SHALL 確保所有示例代碼可以正常運行

### Requirement 10: 向後兼容性

**User Story:** 作為系統用戶，我希望數據源改進不會破壞現有功能，以便平滑升級系統。

#### Acceptance Criteria

1. WHEN 修改 DataFetcher 接口時，THE System SHALL 保持現有方法簽名不變
2. WHEN 添加新參數時，THE System SHALL 提供默認值以保持向後兼容
3. WHEN 修改返回數據格式時，THE System SHALL 確保現有代碼仍能正常工作
4. WHEN 棄用舊方法時，THE System SHALL 提供至少一個版本的過渡期和警告
5. WHEN 運行現有測試時，THE System SHALL 確保所有測試仍然通過

