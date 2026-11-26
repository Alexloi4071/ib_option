# Requirements Document

## Introduction

本功能旨在簡化和修復 Yahoo Finance API 客戶端實現。經過分析發現，當前系統遇到的 429 錯誤不是真正的速率限制問題，而是因為缺少必需的 User-Agent header。此外，Yahoo Finance API 不需要 OAuth 認證，這大大簡化了實現。

本次改進將：
1. 移除不必要的 OAuth 認證流程
2. 添加必需的 User-Agent header
3. 使用正確的 API 端點
4. 保留智能的速率限制管理（作為最佳實踐）
5. 優化錯誤處理和重試邏輯

## Glossary

- **YahooFinanceClient**: Yahoo Finance API 客戶端類（簡化版，無需 OAuth）
- **RateLimiter**: 速率限制管理器，控制 API 請求頻率
- **BackoffStrategy**: 退避策略，在遇到錯誤時的等待策略
- **UserAgent**: HTTP 請求頭，標識客戶端身份（必需）
- **APIEndpoint**: API 端點 URL

## Requirements

### Requirement 1

**User Story:** 作為開發者，我希望系統能夠正確配置 HTTP 請求頭，以便 Yahoo Finance API 接受我的請求。

#### Acceptance Criteria

1. WHEN 系統初始化 YahooFinanceClient THEN 系統 SHALL 設置有效的 User-Agent header
2. WHEN 系統發送任何 API 請求 THEN 系統 SHALL 在請求中包含 User-Agent header
3. WHEN User-Agent header 缺失 THEN 系統 SHALL 使用默認的瀏覽器 User-Agent
4. WHEN 系統收到 403 或 429 錯誤 THEN 系統 SHALL 檢查並記錄 User-Agent 配置

### Requirement 2

**User Story:** 作為系統管理員，我希望系統使用正確的 API 端點，以便獲取準確的金融數據。

#### Acceptance Criteria

1. WHEN 系統獲取股票報價 THEN 系統 SHALL 使用 query1.finance.yahoo.com/v8/finance/chart 端點
2. WHEN 系統獲取期權鏈 THEN 系統 SHALL 使用 query1.finance.yahoo.com/v7/finance/options 端點
3. WHEN 系統獲取歷史數據 THEN 系統 SHALL 使用 query1.finance.yahoo.com/v8/finance/chart 端點
4. WHEN API 端點返回錯誤 THEN 系統 SHALL 記錄完整的請求 URL 和響應

### Requirement 3

**User Story:** 作為開發者，我希望系統不需要 OAuth 認證，以便簡化實現和維護。

#### Acceptance Criteria

1. WHEN 系統初始化 YahooFinanceClient THEN 系統 SHALL 不要求 OAuth 憑證
2. WHEN 系統發送 API 請求 THEN 系統 SHALL 不包含 OAuth token
3. WHEN 系統配置中存在 OAuth 憑證 THEN 系統 SHALL 忽略這些憑證
4. WHEN 系統文檔描述認證 THEN 系統 SHALL 明確說明不需要 OAuth

### Requirement 4

**User Story:** 作為系統管理員，我希望系統能夠智能管理請求頻率，以避免觸發真正的速率限制。

#### Acceptance Criteria

1. WHEN 系統初始化 THEN 系統 SHALL 設置合理的默認請求間隔（至少 1 秒）
2. WHEN 系統發送連續請求 THEN 系統 SHALL 在請求之間等待配置的間隔時間
3. WHEN 系統收到 429 錯誤 THEN 系統 SHALL 使用指數退避策略增加等待時間
4. WHEN 請求成功 THEN 系統 SHALL 重置退避計數器

### Requirement 5

**User Story:** 作為開發者，我希望系統能夠實現智能重試機制，在遇到臨時錯誤時自動重試。

#### Acceptance Criteria

1. WHEN API 請求返回 429 錯誤 THEN 系統 SHALL 使用指數退避策略自動重試（初始等待 30 秒）
2. WHEN API 請求返回 5xx 錯誤 THEN 系統 SHALL 使用線性退避策略重試（等待 10 秒）
3. WHEN 重試次數達到上限 THEN 系統 SHALL 拋出異常並記錄詳細錯誤信息
4. WHEN 重試成功 THEN 系統 SHALL 記錄重試次數和總等待時間
5. WHEN 遇到 4xx 錯誤（除 429 外）THEN 系統 SHALL 立即失敗不重試

### Requirement 6

**User Story:** 作為系統管理員，我希望系統能夠提供清晰的錯誤信息和日誌，以便快速診斷問題。

#### Acceptance Criteria

1. WHEN API 請求失敗 THEN 系統 SHALL 記錄完整的錯誤信息（狀態碼、響應體、請求 URL）
2. WHEN 系統遇到網絡錯誤 THEN 系統 SHALL 記錄網絡狀態和連接信息
3. WHEN 系統重試請求 THEN 系統 SHALL 記錄重試次數和等待時間
4. WHEN 系統成功獲取數據 THEN 系統 SHALL 記錄數據來源和響應時間

### Requirement 7

**User Story:** 作為開發者，我希望系統能夠正確解析 Yahoo Finance API 的響應數據。

#### Acceptance Criteria

1. WHEN 系統收到股票報價響應 THEN 系統 SHALL 提取 symbol、price、volume 等基本信息
2. WHEN 系統收到期權鏈響應 THEN 系統 SHALL 提取 strike、expiration、IV、bid、ask 等信息
3. WHEN 響應數據缺失字段 THEN 系統 SHALL 使用合理的默認值（0 或 None）
4. WHEN 響應數據格式錯誤 THEN 系統 SHALL 記錄錯誤並返回 None
