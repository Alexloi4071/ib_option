# IBKR System Integration Audit Bugfix Design

## Overview

本設計文檔針對期權交易分析系統從 IBKR TWS 遷移到 IBKR Gateway 後出現的 14 個集成缺陷提供修復方案。系統涉及多個數據源（IBKR、Finnhub、Yahoo Finance、Finviz、Alpha Vantage）和 30 多個計算模塊，主要問題包括：

1. **連接問題**：IBKR Gateway 端口配置不一致（代碼默認 7497 vs 實際 4002）
2. **降級鏈失效**：API 降級機制未正常工作，導致數據獲取失敗
3. **數據格式不一致**：多數據源的 IV 格式混亂（小數 vs 百分比）
4. **診斷不足**：缺乏清晰的錯誤診斷和日誌記錄
5. **性能問題**：重複運算和速率限制導致效率低下
6. **安全風險**：API Keys 可能洩漏到日誌文件

修復策略採用分層方法：
- **Layer 1**：修復 IBKR Gateway 連接和配置問題
- **Layer 2**：優化 API 降級鏈和重試機制
- **Layer 3**：統一數據格式和驗證流程
- **Layer 4**：增強診斷、日誌和安全性
- **Layer 5**：優化性能和緩存機制

## Glossary

- **Bug_Condition (C)**: 觸發缺陷的條件集合，包括 IBKR 連接失敗、API 降級失敗、數據格式錯誤等 14 種場景
- **Property (P)**: 修復後的期望行為，包括成功連接、正確降級、統一格式、完整診斷等
- **Preservation**: 必須保持不變的現有行為，包括優先使用 IBKR 數據、自主計算模塊、緩存機制等
- **IBKR Gateway**: Interactive Brokers Gateway，用於 API 連接的輕量級客戶端（端口 4002 for paper trading）
- **API Degradation Chain**: API 降級鏈，按優先級順序嘗試多個數據源（IBKR → Finnhub → Yahoo Finance → Alpha Vantage）
- **Greeks Convergence**: 期權 Greeks 收斂，IBKR 計算 Greeks 需要時間，未收斂前數據不可靠
- **Market Data Type**: 市場數據類型，1=Live（實時），2=Frozen（凍結/盤外），3=Delayed（延遲）
- **IV Normalization**: 隱含波動率標準化，將不同格式（0.25 vs 25%）統一為百分比格式
- **Rate Limiting**: 速率限制，API 提供商限制請求頻率（如 Yahoo Finance 429 錯誤）
- **Exponential Backoff**: 指數退避，重試延遲按 2^n 增長的策略
- **Sanitization**: 敏感信息清理，從日誌中移除或遮蔽 API Keys
- **RTH**: Regular Trading Hours，常規交易時段（美股 9:30-16:00 ET）
- **OPRA**: Options Price Reporting Authority，期權價格報告機構，提供實時期權報價

## Bug Details

### Bug Condition

系統存在 14 個相互關聯的缺陷，可歸類為 5 大類別：

**類別 1：連接和配置問題（Bugs 1.9, 1.6）**
- IBKR 客戶端端口配置不一致
- API 客戶端初始化失敗未被檢測

**類別 2：API 降級鏈問題（Bugs 1.3, 1.4, 1.8）**
- 降級過程靜默失敗
- IBKR 失敗後未降級到備用數據源
- Yahoo Finance 429 錯誤未正確重試

**類別 3：數據質量和格式問題（Bugs 1.2, 1.10, 1.11, 1.12）**
- Finviz 數據全部缺失（0/11 字段）
- IBKR 凍結數據未標註
- Greeks 收斂超時
- 多數據源格式不一致

**類別 4：診斷和日誌問題（Bugs 1.1, 1.5, 1.7, 1.14）**
- 報告中大量 N/A 數據
- 缺乏清晰的錯誤診斷
- 模塊跳過原因未標註
- API Keys 洩漏到日誌

**類別 5：性能和速率限制問題（Bugs 1.13）**
- Yahoo Finance REQUEST_DELAY 過短觸發 429 錯誤

**Formal Specification:**
```
FUNCTION isBugCondition(context)
  INPUT: context of type SystemExecutionContext
  OUTPUT: boolean
  
  RETURN (
    // 連接問題
    (context.ibkr_port != context.env_configured_port) OR
    (context.api_client_initialized == false AND context.api_client_error == null) OR
    
    // 降級鏈問題
    (context.primary_api_failed AND context.fallback_api_not_attempted) OR
    (context.api_error_code == 429 AND context.retry_count == 0) OR
    
    // 數據質量問題
    (context.finviz_fields_available < 9 AND context.finviz_error == null) OR
    (context.ibkr_data_type == "Frozen" AND context.data_type_label == null) OR
    (context.greeks_converged == false AND context.greeks_fallback_not_used) OR
    (context.iv_format_inconsistent == true) OR
    
    // 診斷問題
    (context.report_na_count > 5 AND context.na_reason_missing) OR
    (context.api_failures_count > 0 AND context.failure_summary == null) OR
    (context.module_skipped AND context.skip_reason == null) OR
    (context.log_contains_api_key == true) OR
    
    // 性能問題
    (context.yahoo_request_delay < 5 AND context.rate_limit_errors > 0)
  )
END FUNCTION
```

### Examples

**Example 1: IBKR 端口配置錯誤（Bug 1.9）**
- 輸入：系統啟動，.env 配置 IBKR_PORT_PAPER=4002，但代碼使用默認端口 7497
- 當前行為：IBKR 連接失敗，報告顯示所有 IBKR 數據為 N/A
- 期望行為：系統讀取 .env 配置，成功連接到端口 4002

**Example 2: API 降級鏈失效（Bug 1.4）**
- 輸入：IBKR 獲取 EPS 數據失敗（連接超時）
- 當前行為：系統返回 N/A，未嘗試 Finnhub 或 Yahoo Finance
- 期望行為：系統自動降級到 Finnhub，成功獲取 EPS 數據，報告標註數據來源為 "Finnhub"

**Example 3: Finviz 數據全部缺失（Bug 1.2）**
- 輸入：系統請求 Finviz 基本面數據（11 個字段）
- 當前行為：所有字段返回 None，無錯誤日誌
- 期望行為：成功獲取至少 9/11 字段，或記錄詳細錯誤（如 "Finviz anti-scraping detected: 403 Forbidden"）

**Example 4: IV 格式不一致（Bug 1.12）**
- 輸入：IBKR 返回 IV=0.25（小數格式），Yahoo Finance 返回 IV=25（百分比格式）
- 當前行為：計算模塊使用混合格式，導致結果錯誤（如 Black-Scholes 計算錯誤 100 倍）
- 期望行為：IVNormalizer 統一轉換為百分比格式（25%），記錄轉換過程

**Example 5: API Keys 洩漏（Bug 1.14）**
- 輸入：Finnhub API 請求失敗，錯誤日誌包含完整 URL
- 當前行為：日誌記錄 "Failed: https://finnhub.io/api/v1/quote?token=abc123xyz789..."
- 期望行為：日誌記錄 "Failed: https://finnhub.io/api/v1/quote?token=abc1...x789"

**Edge Case 1: 盤外時段凍結數據（Bug 1.10）**
- 輸入：週六上午請求 IBKR 期權數據
- 當前行為：返回週五收盤數據，但未標註數據類型和時效性
- 期望行為：報告標註 "Data Type: Frozen (Last Updated: 2024-01-05 16:00 ET, Age: 18 hours)"

**Edge Case 2: Greeks 未收斂（Bug 1.11）**
- 輸入：請求深度虛值期權的 Greeks，IBKR 計算超時（10 秒）
- 當前行為：Greeks 返回 None，計算模塊跳過
- 期望行為：系統使用本地 Black-Scholes 計算器計算 Greeks，報告標註 "Greeks Source: Local Calculator (IBKR timeout)"

## Expected Behavior

### Preservation Requirements

**Unchanged Behaviors:**
- IBKR 數據優先級：當 IBKR 成功返回數據時，系統必須繼續優先使用 IBKR 數據（用戶已訂閱 OPRA 實時報價）
- 自主計算模塊：Black-Scholes、Greeks Calculator、IV Calculator 等本地計算模塊必須繼續正常工作，不受 API 故障影響
- 手動輸入模式：manual_input 模式必須繼續支持，允許用戶手動輸入期權參數而不依賴外部 API
- 緩存機制：歷史數據分析（如歷史波動率計算）必須繼續使用緩存，避免重複請求相同數據
- 速率限制遵守：批量分析多個股票代碼時，必須繼續遵守各 API 的速率限制，避免被封禁
- Generic Tick Tags：IBKR 客戶端必須繼續使用完整的 tick tags 配置（CORE、RECOMMENDED、ADVANCED_OPTION_SAFE），不包含僅適用於股票的 Tag 292（新聞）
- Market Data Type 切換：RTH 期間使用 Type=1（Live），盤外時段使用 Type=2（Frozen）的邏輯必須保持
- IVNormalizer 轉換邏輯：檢測小數格式（0-1）並轉換為百分比格式（0-100）的邏輯必須保持
- 指數退避公式：重試機制使用 base_delay * 2^(attempt-1) 公式，最大延遲 60 秒的邏輯必須保持
- API 故障記錄限制：self.api_failures 字典保留最近 100 條記錄，清理超過 24 小時舊記錄的邏輯必須保持
- 股票代碼驗證：_validate_ticker 方法只允許 1-10 個字符的字母、數字、點號和連字符組合的邏輯必須保持
- 完整報告生成：當數據完整時，系統必須繼續生成包含所有 30 多個計算模塊結果的完整分析報告
- 數據來源摘要：報告中的數據來源摘要必須繼續準確標註每個模塊使用的數據源和時間戳
- 有效 API Keys：已配置的有效 API Keys（FRED、Finnhub、Alpha Vantage 等）必須繼續正常工作

**Scope:**
所有不涉及以下修復範圍的輸入和場景應完全不受影響：
- IBKR 連接配置修復（僅影響端口讀取邏輯）
- API 降級鏈優化（僅影響失敗時的降級行為）
- 數據格式統一（僅影響 IV 和其他格式不一致的字段）
- 診斷和日誌增強（僅添加新的日誌和診斷信息，不改變現有功能）
- 性能優化（僅優化重複運算和速率限制處理，不改變計算結果）

## Hypothesized Root Cause

基於 14 個缺陷的分析，推測的根本原因如下：

### 1. 配置管理問題（Bugs 1.9, 1.6）

**根本原因**：硬編碼默認值覆蓋環境變量配置

- IBKR 客戶端初始化時可能使用硬編碼的默認端口（7497 for TWS），而非讀取 .env 中的 IBKR_PORT_PAPER=4002
- API 客戶端初始化失敗時，異常被捕獲但未記錄，導致靜默失敗
- 可能的代碼位置：`IBKRClient.__init__()` 或 `DataManager.__init__()`

**證據**：
- 用戶報告從 TWS 遷移到 Gateway 後系統不工作
- Gateway 使用端口 4002，TWS 使用端口 7497
- 報告中所有 IBKR 數據為 N/A，但無連接錯誤日誌

### 2. API 降級鏈實現不完整（Bugs 1.3, 1.4, 1.8）

**根本原因**：降級邏輯缺少錯誤處理和狀態追蹤

- DATA_PRIORITY 配置存在，但降級邏輯可能只在特定錯誤類型（如 ConnectionError）觸發，未覆蓋所有失敗場景（如超時、數據為空、格式錯誤）
- 降級過程中的失敗未被記錄到 self.api_failures，導致無法診斷
- Yahoo Finance 429 錯誤被視為永久失敗，未實現重試機制
- 可能的代碼位置：`DataManager._fetch_with_fallback()` 或各數據源的 `get_*()` 方法

**證據**：
- 報告中大量 N/A 數據，但系統配置了多個備用數據源
- 用戶報告 API 降級鏈可能未正常工作
- 無詳細的 API 故障日誌

### 3. Finviz 爬蟲失效（Bug 1.2）

**根本原因**：反爬蟲機制或網絡問題導致爬蟲失敗

- Finviz 可能更新了反爬蟲機制（如 Cloudflare、User-Agent 檢測、速率限制）
- 爬蟲代碼可能缺少必要的 headers（User-Agent、Referer）或 cookies
- 網絡超時設置可能過短
- 異常處理可能過於寬泛（如 `except Exception: return None`），導致錯誤被吞沒
- 可能的代碼位置：`FinvizScraper.get_fundamentals()` 或 `FinvizScraper._parse_html()`

**證據**：
- 所有 11 個 Finviz 字段全部缺失（0/11 可用）
- 無錯誤日誌或異常記錄

### 4. IBKR 數據質量檢查不足（Bugs 1.10, 1.11）

**根本原因**：缺少數據類型檢測和收斂等待機制

- IBKR 返回的 Market Data Type（Live/Frozen/Delayed）未被檢查和記錄
- Greeks 計算是異步的，需要等待收斂，但代碼可能立即讀取數據而不等待
- 未實現 Greeks 收斂超時後的降級方案（本地 Black-Scholes 計算）
- 可能的代碼位置：`IBKRClient.get_option_greeks()` 或 `IBKRClient._wait_for_greeks_convergence()`

**證據**：
- 用戶報告盤外時段數據未標註時效性
- Greeks 數據可能為空或不可靠

### 5. 數據格式標準化缺失（Bug 1.12）

**根本原因**：IVNormalizer 未應用於所有數據源

- IVNormalizer 可能只應用於部分數據源（如 IBKR），未應用於 Yahoo Finance、Finnhub
- 或者 IVNormalizer 的檢測邏輯不完整，未能識別所有格式變體
- 可能的代碼位置：`IVNormalizer.normalize()` 或各數據源的 `get_option_chain()` 方法

**證據**：
- 用戶報告數據格式不一致問題
- 計算結果可能出現 100 倍誤差（小數 vs 百分比）

### 6. 診斷和日誌不足（Bugs 1.1, 1.5, 1.7）

**根本原因**：缺少結構化的錯誤追蹤和報告機制

- 報告生成器未檢查數據完整性，直接顯示 N/A 而不標註原因
- self.api_failures 字典可能未被充分利用，或未在報告中展示
- 計算模塊跳過時未記錄原因到結構化日誌
- 可能的代碼位置：`ReportGenerator.generate()` 或 `DataManager.get_api_failure_summary()`

**證據**：
- 報告中大量 N/A 數據，但無失敗原因說明
- 用戶無法判斷是配置問題、網絡問題還是 API 限制問題

### 7. 安全性問題（Bug 1.14）

**根本原因**：日誌記錄未清理敏感信息

- 錯誤日誌可能直接記錄完整的 API 請求 URL（包含 API Key）
- 或者記錄完整的配置對象（包含 API Key）
- _sanitize_log_message 方法可能存在但未被一致應用
- 可能的代碼位置：各 API 客戶端的錯誤處理代碼

**證據**：
- 安全最佳實踐要求清理日誌中的敏感信息
- 系統使用多個 API Keys（FRED、Finnhub、Alpha Vantage 等）

### 8. 速率限制處理不當（Bug 1.13）

**根本原因**：固定延遲無法適應 API 速率限制

- Yahoo Finance REQUEST_DELAY 設置為固定 3 秒，但 API 可能要求更長延遲
- 未實現動態延遲調整機制（根據 429 錯誤響應調整）
- 未實現智能重試（指數退避）
- 可能的代碼位置：`YahooFinanceClient.get_option_chain()` 或 `YahooFinanceClient._rate_limit_wait()`

**證據**：
- 用戶報告 Yahoo Finance 429 錯誤
- REQUEST_DELAY 當前設置為 3 秒

## Correctness Properties

Property 1: Bug Condition - IBKR Gateway 連接成功

_For any_ 系統啟動場景，當 .env 配置了 IBKR_PORT_PAPER=4002 且 IBKR Gateway 正在運行時，修復後的系統 SHALL 成功連接到 Gateway，並能夠獲取期權數據，報告中不應出現因連接失敗導致的 N/A 數據。

**Validates: Requirements 2.9, 2.6**

Property 2: Bug Condition - API 降級鏈正確執行

_For any_ 數據獲取請求，當主要數據源（IBKR）失敗時，修復後的系統 SHALL 按照 DATA_PRIORITY 順序自動嘗試備用數據源（Finnhub → Yahoo Finance → Alpha Vantage），記錄每次嘗試的結果，並在報告中標註實際使用的數據源。

**Validates: Requirements 2.3, 2.4, 2.8**

Property 3: Bug Condition - Finviz 數據獲取成功或詳細錯誤記錄

_For any_ Finviz 基本面數據請求，修復後的系統 SHALL 成功獲取至少 80% 的可用字段（9/11），或在失敗時記錄詳細的錯誤信息（HTTP 狀態碼、錯誤類型、失敗時間），並在報告中展示。

**Validates: Requirements 2.2**

Property 4: Bug Condition - 數據格式統一

_For any_ 從多個數據源獲取的 IV 數據，修復後的系統 SHALL 通過 IVNormalizer 統一轉換為百分比格式（0-100），記錄轉換過程和來源，確保計算模塊使用一致的格式。

**Validates: Requirements 2.12**

Property 5: Bug Condition - IBKR 數據類型標註

_For any_ 從 IBKR 獲取的數據，修復後的系統 SHALL 檢測 Market Data Type（Live/Frozen/Delayed），並在報告中明確標註數據類型、獲取時間和時效性警告（如盤外時段的凍結數據）。

**Validates: Requirements 2.10**

Property 6: Bug Condition - Greeks 收斂或降級

_For any_ IBKR Greeks 數據請求，修復後的系統 SHALL 實現收斂等待機制（默認 10 秒超時），在 Greeks 未收斂時自動使用本地 Black-Scholes 計算器作為降級方案，並在報告中標註 Greeks 來源。

**Validates: Requirements 2.11**

Property 7: Bug Condition - API 客戶端初始化驗證

_For any_ 系統啟動場景，修復後的系統 SHALL 驗證每個 API 客戶端的可用性（測試連接、驗證 API Key），並在初始化報告中明確列出可用和不可用的客戶端，記錄失敗原因。

**Validates: Requirements 2.6**

Property 8: Bug Condition - 完整的錯誤診斷

_For any_ API 故障場景，修復後的系統 SHALL 生成詳細的 API 故障摘要報告，包括失敗次數、錯誤類型、HTTP 狀態碼、失敗時間，並在報告中展示，幫助用戶診斷問題。

**Validates: Requirements 2.5**

Property 9: Bug Condition - 模塊執行狀態標註

_For any_ 計算模塊執行，修復後的系統 SHALL 在報告中明確標註每個模塊的執行狀態（成功/跳過/失敗）和原因（如 "缺少 EPS 數據"、"IBKR 連接失敗"），提供完整的執行追蹤。

**Validates: Requirements 2.7**

Property 10: Bug Condition - 報告數據完整性

_For any_ 生成的分析報告，修復後的系統 SHALL 包含完整的關鍵數據（EPS、派息、無風險利率、VIX 等），或明確標註數據來源和獲取失敗原因，減少 N/A 數據的出現。

**Validates: Requirements 2.1**

Property 11: Bug Condition - 速率限制智能處理

_For any_ Yahoo Finance API 請求，修復後的系統 SHALL 根據 API 響應動態調整 REQUEST_DELAY（429 錯誤時增加延遲），實現指數退避重試機制，並記錄速率限制事件。

**Validates: Requirements 2.13**

Property 12: Bug Condition - 日誌安全性

_For any_ API 故障日誌記錄，修復後的系統 SHALL 使用 _sanitize_log_message 清理敏感信息（API Keys 只顯示前 4 位和後 4 位），確保日誌文件不洩漏完整的 API Keys。

**Validates: Requirements 2.14**

Property 13: Preservation - IBKR 數據優先級

_For any_ 數據獲取請求，當 IBKR 成功返回數據時，修復後的系統 SHALL 繼續優先使用 IBKR 數據（因為用戶已訂閱 OPRA 實時報價），不改變現有的數據源優先級邏輯。

**Validates: Requirements 3.1**

Property 14: Preservation - 自主計算模塊

_For any_ 本地計算需求，修復後的系統 SHALL 保持 Black-Scholes、Greeks Calculator、IV Calculator 等自主計算模塊的正常工作，不受 API 故障影響，確保這些模塊的計算結果與修復前一致。

**Validates: Requirements 3.3**

Property 15: Preservation - 緩存機制

_For any_ 歷史數據分析請求（如歷史波動率計算），修復後的系統 SHALL 繼續使用緩存機制，避免重複請求相同數據，保持與修復前相同的緩存行為和性能特性。

**Validates: Requirements 3.7**

Property 16: Preservation - 速率限制遵守

_For any_ 批量分析多個股票代碼的場景，修復後的系統 SHALL 繼續遵守各 API 的速率限制，使用與修復前相同的延遲和重試策略（除了針對 Bug 1.13 的優化），避免被封禁。

**Validates: Requirements 3.8**

Property 17: Preservation - 完整報告生成

_For any_ 數據完整的場景，修復後的系統 SHALL 繼續生成包含所有 30 多個計算模塊結果的完整分析報告，報告格式和內容與修復前保持一致。

**Validates: Requirements 3.2**

## Fix Implementation

### Changes Required

假設我們的根本原因分析正確，以下是具體的修復方案：

### Layer 1: IBKR Gateway 連接修復（Bugs 1.9, 1.6）

**File**: `src/data/ibkr_client.py` 或 `src/data/data_manager.py`

**Function**: `IBKRClient.__init__()` 或 `DataManager.__init__()`

**Specific Changes**:

1. **修復端口配置讀取**：
   - 確保從環境變量讀取端口配置：`port = int(os.getenv('IBKR_PORT_PAPER', 4002))`
   - 移除硬編碼的默認端口 7497
   - 添加日誌記錄：`logger.info(f"Connecting to IBKR Gateway on port {port}")`

2. **添加連接驗證**：
   - 在初始化後測試連接：`self._test_connection()`
   - 記錄連接狀態：`self.is_connected = True/False`
   - 連接失敗時記錄詳細錯誤：`logger.error(f"IBKR connection failed: {error_type} - {error_message}")`

3. **API 客戶端初始化驗證**：
   - 為每個 API 客戶端添加 `_validate_client()` 方法
   - 測試連接或驗證 API Key：`self._validate_api_key()`
   - 記錄初始化結果到 `self.client_status` 字典：
     ```python
     self.client_status = {
         'ibkr': {'available': True, 'error': None},
         'finnhub': {'available': False, 'error': 'Invalid API Key'},
         'yahoo': {'available': True, 'error': None},
         ...
     }
     ```
   - 在系統啟動時打印初始化摘要：
     ```
     API Client Initialization Summary:
     ✓ IBKR Gateway (port 4002)
     ✓ Yahoo Finance
     ✗ Finnhub (Invalid API Key)
     ✓ Alpha Vantage
     ```

### Layer 2: API 降級鏈優化（Bugs 1.3, 1.4, 1.8）

**File**: `src/data/data_manager.py`

**Function**: `_fetch_with_fallback()` 或各數據源的 `get_*()` 方法

**Specific Changes**:

1. **增強降級邏輯**：
   - 擴展觸發降級的錯誤類型：
     ```python
     FALLBACK_TRIGGERS = [
         ConnectionError,
         TimeoutError,
         HTTPError,  # 包括 429, 500, 503
         DataValidationError,  # 數據為空或格式錯誤
     ]
     ```
   - 為每個數據源嘗試記錄日誌：
     ```python
     logger.info(f"Attempting {source} for {data_type}...")
     logger.warning(f"{source} failed: {error_type} - {error_message}, trying next source...")
     ```

2. **實現智能重試機制**：
   - 為 429 錯誤實現指數退避：
     ```python
     def _retry_with_backoff(self, func, max_retries=3):
         for attempt in range(1, max_retries + 1):
             try:
                 return func()
             except HTTPError as e:
                 if e.status_code == 429:
                     delay = min(self.base_delay * (2 ** (attempt - 1)), 60)
                     logger.warning(f"Rate limit hit, retrying in {delay}s...")
                     time.sleep(delay)
                 else:
                     raise
         raise MaxRetriesExceeded()
     ```

3. **記錄降級過程**：
   - 將每次嘗試記錄到 `self.api_failures`：
     ```python
     self.api_failures[source].append({
         'timestamp': datetime.now(),
         'data_type': data_type,
         'error_type': type(error).__name__,
         'error_message': str(error),
         'http_status': getattr(error, 'status_code', None),
     })
     ```
   - 在報告中展示降級路徑：
     ```
     Data Source: Finnhub (fallback from IBKR)
     IBKR failed: ConnectionTimeout after 10s
     Finnhub succeeded in 2.3s
     ```

### Layer 3: Finviz 爬蟲修復（Bug 1.2）

**File**: `src/data/finviz_scraper.py`

**Function**: `FinvizScraper.get_fundamentals()`

**Specific Changes**:

1. **增強 HTTP 請求配置**：
   - 添加完整的 headers：
     ```python
     headers = {
         'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
         'Referer': 'https://finviz.com/',
         'Accept': 'text/html,application/xhtml+xml',
         'Accept-Language': 'en-US,en;q=0.9',
     }
     ```
   - 增加超時設置：`timeout=15`
   - 添加重試機制：`max_retries=3`

2. **改進錯誤處理**：
   - 捕獲並記錄具體錯誤：
     ```python
     try:
         response = requests.get(url, headers=headers, timeout=15)
         response.raise_for_status()
     except requests.HTTPError as e:
         logger.error(f"Finviz HTTP error: {e.status_code} - {e.reason}")
         self._record_api_failure('finviz', 'fundamentals', e)
         return None
     except requests.Timeout:
         logger.error(f"Finviz timeout after 15s")
         return None
     ```

3. **驗證解析結果**：
   - 檢查解析的字段數量：
     ```python
     parsed_data = self._parse_html(html)
     available_fields = sum(1 for v in parsed_data.values() if v is not None)
     logger.info(f"Finviz data: {available_fields}/11 fields available")
     if available_fields < 9:
         logger.warning(f"Finviz data incomplete: only {available_fields}/11 fields")
     ```

### Layer 4: IBKR 數據質量增強（Bugs 1.10, 1.11）

**File**: `src/data/ibkr_client.py`

**Function**: `IBKRClient.get_option_greeks()`, `IBKRClient.get_market_data()`

**Specific Changes**:

1. **檢測和標註 Market Data Type**：
   - 讀取 IBKR 返回的 Market Data Type：
     ```python
     def get_market_data_type(self):
         # 1=Live, 2=Frozen, 3=Delayed
         return self.ib.reqMarketDataType()
     ```
   - 在數據對象中添加元數據：
     ```python
     data['metadata'] = {
         'data_type': 'Live' if data_type == 1 else 'Frozen' if data_type == 2 else 'Delayed',
         'timestamp': datetime.now(),
         'age_hours': (datetime.now() - last_update).total_seconds() / 3600,
     }
     ```
   - 在報告中展示：
     ```
     Data Type: Frozen (Last Updated: 2024-01-05 16:00 ET, Age: 18 hours)
     ⚠️ Warning: Data is from previous trading session
     ```

2. **實現 Greeks 收斂等待**：
   - 添加收斂檢查：
     ```python
     def _wait_for_greeks_convergence(self, contract, timeout=10):
         start_time = time.time()
         while time.time() - start_time < timeout:
             greeks = self.ib.reqMktData(contract, genericTickList='106')
             if self._greeks_converged(greeks):
                 logger.info(f"Greeks converged in {time.time() - start_time:.2f}s")
                 return greeks
             time.sleep(0.5)
         logger.warning(f"Greeks convergence timeout after {timeout}s")
         return None
     ```

3. **實現 Greeks 降級方案**：
   - 在 Greeks 未收斂時使用本地計算器：
     ```python
     def get_option_greeks(self, contract, market_data):
         ibkr_greeks = self._wait_for_greeks_convergence(contract)
         if ibkr_greeks:
             return {'source': 'IBKR', 'greeks': ibkr_greeks}
         else:
             logger.info("Using local Black-Scholes calculator for Greeks")
             local_greeks = self.bs_calculator.calculate_greeks(
                 S=market_data['underlying_price'],
                 K=contract.strike,
                 T=market_data['time_to_expiry'],
                 r=market_data['risk_free_rate'],
                 sigma=market_data['iv'],
             )
             return {'source': 'Local Calculator (IBKR timeout)', 'greeks': local_greeks}
     ```

### Layer 5: 數據格式統一（Bug 1.12）

**File**: `src/utils/iv_normalizer.py` 或各數據源的 `get_option_chain()` 方法

**Function**: `IVNormalizer.normalize()`

**Specific Changes**:

1. **擴展 IVNormalizer 應用範圍**：
   - 確保所有數據源的 IV 數據都經過 IVNormalizer：
     ```python
     # 在 YahooFinanceClient.get_option_chain() 中
     for option in option_chain:
         option['iv'] = IVNormalizer.normalize(
             option['impliedVolatility'],
             source='yahoo',
             ticker=ticker,
         )
     ```

2. **增強格式檢測邏輯**：
   - 檢測更多格式變體：
     ```python
     def normalize(self, iv_value, source, ticker):
         if iv_value is None:
             return None
         
         # 檢測小數格式 (0-1)
         if 0 <= iv_value <= 1:
             normalized = iv_value * 100
             logger.debug(f"IV normalized: {iv_value} -> {normalized}% (source: {source})")
             return normalized
         
         # 檢測百分比格式 (0-100)
         elif 0 <= iv_value <= 100:
             return iv_value
         
         # 異常值
         else:
             logger.warning(f"Unusual IV value: {iv_value} for {ticker} from {source}")
             return None
     ```

3. **記錄轉換過程**：
   - 在數據對象中添加轉換元數據：
     ```python
     option['iv_metadata'] = {
         'original_value': original_iv,
         'normalized_value': normalized_iv,
         'source': source,
         'format_detected': 'decimal' if original_iv < 1 else 'percentage',
     }
     ```

### Layer 6: 診斷和日誌增強（Bugs 1.1, 1.5, 1.7）

**File**: `src/report/report_generator.py`, `src/data/data_manager.py`

**Function**: `ReportGenerator.generate()`, `DataManager.get_api_failure_summary()`

**Specific Changes**:

1. **添加數據完整性檢查**：
   - 在報告生成前檢查關鍵數據：
     ```python
     def _check_data_completeness(self, data):
         required_fields = ['eps', 'dividend', 'risk_free_rate', 'vix', 'iv', 'greeks']
         missing_fields = []
         for field in required_fields:
             if data.get(field) is None or data.get(field) == 'N/A':
                 missing_fields.append(field)
                 reason = self._get_missing_reason(field)
                 logger.warning(f"Missing {field}: {reason}")
         return missing_fields
     ```

2. **在報告中標註缺失原因**：
   - 為每個 N/A 數據添加註釋：
     ```
     EPS: N/A (IBKR connection failed, Finnhub API key invalid)
     Dividend: $2.50 (Source: Yahoo Finance)
     Risk-Free Rate: 4.5% (Source: FRED)
     VIX: N/A (All sources failed: IBKR timeout, Yahoo 429 error)
     ```

3. **生成 API 故障摘要報告**：
   - 添加專門的故障摘要部分：
     ```python
     def get_api_failure_summary(self):
         summary = {
             'total_failures': sum(len(failures) for failures in self.api_failures.values()),
             'by_source': {},
             'by_error_type': {},
             'recent_failures': [],
         }
         
         for source, failures in self.api_failures.items():
             summary['by_source'][source] = len(failures)
             for failure in failures[-5:]:  # 最近 5 次
                 summary['recent_failures'].append({
                     'source': source,
                     'timestamp': failure['timestamp'],
                     'error': f"{failure['error_type']}: {failure['error_message']}",
                     'http_status': failure.get('http_status'),
                 })
         
         return summary
     ```
   - 在報告中展示：
     ```
     API Failure Summary (Last 24 Hours):
     ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
     Total Failures: 15
     
     By Source:
     - IBKR: 8 failures (ConnectionTimeout: 5, DataIncomplete: 3)
     - Yahoo Finance: 5 failures (RateLimitError 429: 5)
     - Finviz: 2 failures (HTTPError 403: 2)
     
     Recent Failures:
     [2024-01-06 10:30:15] IBKR - ConnectionTimeout: Connection timeout after 10s
     [2024-01-06 10:28:42] Yahoo - RateLimitError 429: Rate limit exceeded
     [2024-01-06 10:25:33] IBKR - DataIncomplete: Greeks not converged
     ```

4. **標註模塊執行狀態**：
   - 為每個計算模塊添加狀態追蹤：
     ```python
     self.module_status = {}
     
     def execute_module(self, module_name, module_func, required_data):
         try:
             # 檢查必要數據
             missing_data = [field for field in required_data if not self.data.get(field)]
             if missing_data:
                 reason = f"Missing required data: {', '.join(missing_data)}"
                 self.module_status[module_name] = {'status': 'skipped', 'reason': reason}
                 logger.warning(f"Module {module_name} skipped: {reason}")
                 return None
             
             # 執行模塊
             result = module_func(self.data)
             self.module_status[module_name] = {'status': 'success', 'reason': None}
             return result
         
         except Exception as e:
             reason = f"{type(e).__name__}: {str(e)}"
             self.module_status[module_name] = {'status': 'failed', 'reason': reason}
             logger.error(f"Module {module_name} failed: {reason}")
             return None
     ```
   - 在報告中展示模塊執行摘要：
     ```
     Module Execution Summary:
     ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
     ✓ Black-Scholes Pricing (Success)
     ✓ Greeks Calculation (Success)
     ⊘ Dividend Discount Model (Skipped: Missing EPS data)
     ✗ Historical Volatility (Failed: InsufficientDataError: Need 30 days of data)
     ✓ Implied Volatility Surface (Success)
     ...
     
     Total: 25 success, 3 skipped, 2 failed
     ```

### Layer 7: 安全性增強（Bug 1.14）

**File**: `src/utils/logger.py` 或各 API 客戶端

**Function**: `_sanitize_log_message()`

**Specific Changes**:

1. **實現敏感信息清理**：
   - 創建統一的清理函數：
     ```python
     import re
     
     def _sanitize_log_message(message):
         # 清理 API Keys (保留前4位和後4位)
         api_key_pattern = r'([?&](?:token|apikey|api_key|key)=)([a-zA-Z0-9]{4})[a-zA-Z0-9]+([a-zA-Z0-9]{4})'
         message = re.sub(api_key_pattern, r'\1\2...\3', message)
         
         # 清理完整的 API Keys (獨立出現)
         standalone_key_pattern = r'\b([a-zA-Z0-9]{4})[a-zA-Z0-9]{12,}([a-zA-Z0-9]{4})\b'
         message = re.sub(standalone_key_pattern, r'\1...\2', message)
         
         # 清理密碼
         password_pattern = r'([?&](?:password|passwd|pwd)=)[^&\s]+'
         message = re.sub(password_pattern, r'\1***', message)
         
         return message
     ```

2. **應用到所有日誌記錄**：
   - 在 logger 配置中添加過濾器：
     ```python
     class SensitiveDataFilter(logging.Filter):
         def filter(self, record):
             record.msg = _sanitize_log_message(str(record.msg))
             return True
     
     # 添加到所有 handlers
     for handler in logger.handlers:
         handler.addFilter(SensitiveDataFilter())
     ```

3. **驗證清理效果**：
   - 添加單元測試：
     ```python
     def test_sanitize_api_key():
         message = "Failed: https://finnhub.io/api/v1/quote?token=abc123xyz789def456"
         sanitized = _sanitize_log_message(message)
         assert "abc1...f456" in sanitized
         assert "abc123xyz789def456" not in sanitized
     ```

### Layer 8: 速率限制優化（Bug 1.13）

**File**: `src/data/yahoo_finance_client.py`

**Function**: `YahooFinanceClient.get_option_chain()`, `YahooFinanceClient._rate_limit_wait()`

**Specific Changes**:

1. **實現動態延遲調整**：
   - 根據 429 錯誤動態增加延遲：
     ```python
     class YahooFinanceClient:
         def __init__(self):
             self.base_delay = 3  # 基礎延遲 3 秒
             self.current_delay = self.base_delay
             self.rate_limit_events = []
         
         def _adjust_delay_on_rate_limit(self):
             self.current_delay = min(self.current_delay * 2, 30)  # 最大 30 秒
             self.rate_limit_events.append({
                 'timestamp': datetime.now(),
                 'new_delay': self.current_delay,
             })
             logger.warning(f"Rate limit hit, increasing delay to {self.current_delay}s")
         
         def _reset_delay_on_success(self):
             if self.current_delay > self.base_delay:
                 self.current_delay = max(self.current_delay * 0.8, self.base_delay)
                 logger.info(f"Request successful, decreasing delay to {self.current_delay}s")
     ```

2. **記錄速率限制事件**：
   - 追蹤速率限制歷史：
     ```python
     def get_rate_limit_summary(self):
         if not self.rate_limit_events:
             return "No rate limit events"
         
         return f"Rate limit events: {len(self.rate_limit_events)} in last 24h, " \
                f"Current delay: {self.current_delay}s"
     ```

3. **在報告中展示速率限制狀態**：
   - 添加到 API 狀態摘要：
     ```
     Yahoo Finance Status:
     - Current delay: 12s (increased from 3s due to rate limiting)
     - Rate limit events: 5 in last 24 hours
     - Last event: 2024-01-06 10:28:42
     ```

### 修復優先級

基於影響範圍和依賴關係，建議按以下順序實施修復：

**Priority 1 (Critical - 阻塞性問題)**:
1. Bug 1.9: IBKR Gateway 端口配置（無此修復系統無法連接 IBKR）
2. Bug 1.6: API 客戶端初始化驗證（確保系統知道哪些 API 可用）

**Priority 2 (High - 核心功能)**:
3. Bug 1.3, 1.4: API 降級鏈優化（確保數據獲取的可靠性）
4. Bug 1.2: Finviz 爬蟲修復（恢復基本面數據）
5. Bug 1.12: 數據格式統一（避免計算錯誤）

**Priority 3 (Medium - 數據質量)**:
6. Bug 1.10: IBKR 數據類型標註（提高數據透明度）
7. Bug 1.11: Greeks 收斂和降級（提高 Greeks 數據可靠性）
8. Bug 1.8: Yahoo Finance 重試機制（減少 429 錯誤）

**Priority 4 (Low - 診斷和優化)**:
9. Bug 1.1, 1.5, 1.7: 診斷和日誌增強（提高可調試性）
10. Bug 1.13: 速率限制優化（提高效率）
11. Bug 1.14: 日誌安全性（消除安全風險）

## Testing Strategy

### Validation Approach

測試策略採用三階段方法：

1. **Exploratory Bug Condition Checking**：在未修復的代碼上運行測試，確認缺陷存在並理解根本原因
2. **Fix Checking**：在修復後的代碼上驗證所有缺陷條件都已修復
3. **Preservation Checking**：驗證修復未破壞現有功能，所有非缺陷場景的行為保持不變

由於系統涉及 14 個相互關聯的缺陷和 30 多個計算模塊，測試將採用分層方法：
- **Layer 1 Tests**：連接和配置測試（隔離測試，不依賴真實 API）
- **Layer 2 Tests**：API 降級鏈測試（使用 mock 模擬 API 失敗）
- **Layer 3 Tests**：數據格式和質量測試（使用真實和模擬數據）
- **Layer 4 Tests**：診斷和日誌測試（驗證日誌輸出和報告內容）
- **Layer 5 Tests**：集成測試（端到端測試完整流程）

### Exploratory Bug Condition Checking

**Goal**: 在未修復的代碼上表面反例，確認 14 個缺陷的存在，驗證或反駁根本原因假設。

**Test Plan**: 為每個缺陷類別編寫探索性測試，在未修復的代碼上運行，觀察失敗模式和錯誤信息。

**Test Cases**:

1. **IBKR 端口配置測試（Bug 1.9）**：
   - 設置：.env 配置 IBKR_PORT_PAPER=4002，IBKR Gateway 運行在端口 4002
   - 測試：初始化 IBKRClient，嘗試連接
   - 預期失敗（未修復代碼）：連接失敗，因為代碼使用默認端口 7497
   - 觀察：檢查日誌中的連接端口，確認是否使用了錯誤的端口

2. **API 客戶端初始化測試（Bug 1.6）**：
   - 設置：故意使用無效的 Finnhub API Key
   - 測試：初始化所有 API 客戶端，檢查 client_status
   - 預期失敗（未修復代碼）：Finnhub 初始化失敗但未被記錄，client_status 為空或不準確
   - 觀察：檢查是否有初始化錯誤日誌，client_status 是否反映真實狀態

3. **API 降級鏈測試（Bug 1.3, 1.4）**：
   - 設置：Mock IBKR 返回 ConnectionTimeout，Finnhub 配置正常
   - 測試：請求 EPS 數據
   - 預期失敗（未修復代碼）：返回 N/A，未嘗試 Finnhub
   - 觀察：檢查日誌中是否有降級嘗試記錄，Finnhub 是否被調用

4. **Finviz 爬蟲測試（Bug 1.2）**：
   - 設置：真實網絡環境，請求 AAPL 基本面數據
   - 測試：調用 FinvizScraper.get_fundamentals('AAPL')
   - 預期失敗（未修復代碼）：返回 11 個 None 值，無錯誤日誌
   - 觀察：檢查 HTTP 響應狀態碼，HTML 解析是否成功，是否有反爬蟲攔截

5. **Yahoo Finance 429 錯誤測試（Bug 1.8, 1.13）**：
   - 設置：快速連續請求 Yahoo Finance API（REQUEST_DELAY=3s）
   - 測試：請求 5 個不同股票的期權鏈數據
   - 預期失敗（未修復代碼）：第 3-4 個請求觸發 429 錯誤，未重試，返回 N/A
   - 觀察：檢查是否有 429 錯誤日誌，是否嘗試重試或降級

6. **IV 格式不一致測試（Bug 1.12）**：
   - 設置：Mock IBKR 返回 IV=0.25（小數），Yahoo 返回 IV=25（百分比）
   - 測試：獲取兩個數據源的 IV，傳入 Black-Scholes 計算器
   - 預期失敗（未修復代碼）：計算結果相差 100 倍，或其中一個計算錯誤
   - 觀察：檢查 IVNormalizer 是否被調用，是否正確轉換格式

7. **IBKR 凍結數據測試（Bug 1.10）**：
   - 設置：盤外時段（週六或晚上 8 點）請求 IBKR 數據
   - 測試：獲取期權數據，檢查 Market Data Type
   - 預期失敗（未修復代碼）：返回凍結數據但未標註數據類型和時效性
   - 觀察：檢查數據對象中是否有 metadata 字段，報告中是否有時效性警告

8. **Greeks 收斂超時測試（Bug 1.11）**：
   - 設置：請求深度虛值期權（如 strike 遠離現價 50%）的 Greeks
   - 測試：調用 get_option_greeks()，設置 10 秒超時
   - 預期失敗（未修復代碼）：Greeks 未收斂，返回 None，計算模塊跳過
   - 觀察：檢查是否有收斂等待邏輯，是否嘗試本地計算器降級

9. **報告 N/A 數據測試（Bug 1.1）**：
   - 設置：Mock 多個 API 失敗（IBKR、Finnhub、Yahoo 都返回錯誤）
   - 測試：生成完整報告
   - 預期失敗（未修復代碼）：報告中顯示大量 N/A，但無失敗原因說明
   - 觀察：檢查報告中是否有數據來源標註，是否有失敗原因註釋

10. **API 故障診斷測試（Bug 1.5）**：
    - 設置：Mock 多種 API 失敗（連接超時、429 錯誤、403 錯誤）
    - 測試：調用 get_api_failure_summary()
    - 預期失敗（未修復代碼）：返回空或不完整的摘要
    - 觀察：檢查 self.api_failures 是否被正確填充，摘要是否包含所有必要信息

11. **模塊執行狀態測試（Bug 1.7）**：
    - 設置：Mock 缺少 EPS 數據
    - 測試：執行 Dividend Discount Model 模塊（需要 EPS）
    - 預期失敗（未修復代碼）：模塊跳過但未記錄原因
    - 觀察：檢查 self.module_status 是否存在，是否記錄跳過原因

12. **API Key 洩漏測試（Bug 1.14）**：
    - 設置：Mock Finnhub API 失敗，觸發錯誤日誌
    - 測試：檢查日誌文件內容
    - 預期失敗（未修復代碼）：日誌包含完整 API Key
    - 觀察：檢查日誌中是否有完整的 URL 或 API Key，_sanitize_log_message 是否被調用

**Expected Counterexamples**:
- IBKR 連接失敗：使用端口 7497 而非 4002
- API 降級未觸發：主要 API 失敗後直接返回 N/A
- Finviz 數據全部缺失：HTTP 403 或解析失敗，無錯誤日誌
- IV 格式混亂：計算結果相差 100 倍
- 凍結數據未標註：盤外數據無時效性警告
- Greeks 未收斂：返回 None，無降級方案
- 報告缺乏診斷：大量 N/A 無原因說明
- API Key 洩漏：日誌包含完整 token

### Fix Checking

**Goal**: 驗證修復後的代碼對所有 14 個缺陷條件都產生期望的正確行為。

**Pseudocode:**
```
FOR ALL bug_condition IN [bug_1_9, bug_1_6, ..., bug_1_14] DO
  context := setup_bug_condition(bug_condition)
  result := execute_fixed_system(context)
  ASSERT expected_behavior(result, bug_condition)
END FOR
```

**Test Cases**:

1. **IBKR 端口配置修復驗證**：
   - 輸入：.env 配置 IBKR_PORT_PAPER=4002
   - 期望：系統讀取環境變量，連接到端口 4002，連接成功
   - 驗證：檢查日誌 "Connecting to IBKR Gateway on port 4002"，self.is_connected == True

2. **API 客戶端初始化驗證**：
   - 輸入：有效的 IBKR、Yahoo 配置，無效的 Finnhub API Key
   - 期望：client_status 正確反映每個客戶端的狀態
   - 驗證：
     ```python
     assert client_status['ibkr']['available'] == True
     assert client_status['finnhub']['available'] == False
     assert 'Invalid API Key' in client_status['finnhub']['error']
     ```

3. **API 降級鏈驗證**：
   - 輸入：Mock IBKR 失敗，Finnhub 成功
   - 期望：系統自動降級到 Finnhub，返回數據，標註來源
   - 驗證：
     ```python
     assert result['eps'] is not None
     assert result['eps_source'] == 'Finnhub'
     assert 'IBKR failed: ConnectionTimeout' in logs
     assert 'Finnhub succeeded' in logs
     ```

4. **Finviz 爬蟲修復驗證**：
   - 輸入：請求 AAPL 基本面數據
   - 期望：成功獲取至少 9/11 字段，或記錄詳細錯誤
   - 驗證：
     ```python
     data = finviz.get_fundamentals('AAPL')
     available = sum(1 for v in data.values() if v is not None)
     assert available >= 9 or 'Finviz error' in logs
     ```

5. **Yahoo Finance 重試驗證**：
   - 輸入：Mock 第 1 次請求返回 429，第 2 次成功
   - 期望：系統自動重試，使用指數退避，最終成功
   - 驗證：
     ```python
     assert result is not None
     assert 'Rate limit hit, retrying in' in logs
     assert retry_count == 2
     ```

6. **IV 格式統一驗證**：
   - 輸入：IBKR 返回 IV=0.25，Yahoo 返回 IV=25
   - 期望：兩者都被標準化為 25%
   - 驗證：
     ```python
     ibkr_iv = normalize_iv(0.25, 'ibkr')
     yahoo_iv = normalize_iv(25, 'yahoo')
     assert ibkr_iv == 25.0
     assert yahoo_iv == 25.0
     ```

7. **IBKR 數據類型標註驗證**：
   - 輸入：盤外時段請求數據
   - 期望：數據標註為 Frozen，包含時間戳和時效性警告
   - 驗證：
     ```python
     assert data['metadata']['data_type'] == 'Frozen'
     assert data['metadata']['age_hours'] > 0
     assert 'Data is from previous trading session' in report
     ```

8. **Greeks 降級驗證**：
   - 輸入：Mock IBKR Greeks 收斂超時
   - 期望：系統使用本地 Black-Scholes 計算器，標註來源
   - 驗證：
     ```python
     assert greeks is not None
     assert greeks['source'] == 'Local Calculator (IBKR timeout)'
     assert greeks['delta'] is not None
     ```

9. **報告數據完整性驗證**：
   - 輸入：Mock 部分 API 失敗
   - 期望：報告中每個 N/A 都有失敗原因註釋
   - 驗證：
     ```python
     assert 'EPS: N/A (IBKR connection failed, Finnhub API key invalid)' in report
     assert 'Dividend: $2.50 (Source: Yahoo Finance)' in report
     ```

10. **API 故障摘要驗證**：
    - 輸入：Mock 多種 API 失敗
    - 期望：生成詳細的故障摘要報告
    - 驗證：
      ```python
      summary = get_api_failure_summary()
      assert summary['total_failures'] > 0
      assert 'IBKR' in summary['by_source']
      assert len(summary['recent_failures']) > 0
      ```

11. **模塊執行狀態驗證**：
    - 輸入：Mock 缺少 EPS 數據
    - 期望：模塊跳過，記錄原因，報告中展示
    - 驗證：
      ```python
      assert module_status['dividend_discount_model']['status'] == 'skipped'
      assert 'Missing required data: eps' in module_status['dividend_discount_model']['reason']
      assert '⊘ Dividend Discount Model (Skipped: Missing EPS data)' in report
      ```

12. **日誌安全性驗證**：
    - 輸入：Mock API 失敗，觸發日誌記錄
    - 期望：日誌中 API Key 被清理（只顯示前 4 位和後 4 位）
    - 驗證：
      ```python
      assert 'abc1...x789' in logs
      assert 'abc123xyz789def456' not in logs
      ```

### Preservation Checking

**Goal**: 驗證修復未破壞現有功能，所有非缺陷場景的行為與修復前保持一致。

**Pseudocode:**
```
FOR ALL input WHERE NOT isBugCondition(input) DO
  result_original := execute_original_system(input)
  result_fixed := execute_fixed_system(input)
  ASSERT result_original == result_fixed
END FOR
```

**Testing Approach**: 
由於系統涉及 30 多個計算模塊和多個數據源，手動測試所有場景不現實。建議使用以下方法：

1. **Snapshot Testing**：在修復前捕獲多個典型場景的完整輸出（報告、日誌、計算結果），修復後驗證輸出一致
2. **Property-Based Testing**：生成隨機輸入（股票代碼、期權參數、市場條件），驗證計算結果一致
3. **Regression Test Suite**：使用現有的測試套件（如果存在），確保所有測試通過

**Test Plan**: 

**Phase 1: 觀察未修復代碼的正常行為**
在修復前，對以下場景運行系統並記錄完整輸出：

1. **IBKR 成功場景**：
   - 輸入：RTH 期間，IBKR 連接正常，請求 AAPL 期權數據
   - 觀察：記錄完整報告、所有計算模塊結果、數據來源標註
   - 保存為：`snapshots/ibkr_success_aapl.json`

2. **手動輸入模式**：
   - 輸入：使用 manual_input 模式，手動提供期權參數
   - 觀察：記錄所有自主計算模塊（Black-Scholes、Greeks、IV Calculator）的結果
   - 保存為：`snapshots/manual_input_mode.json`

3. **緩存命中場景**：
   - 輸入：第 2 次請求相同股票的歷史波動率數據
   - 觀察：記錄緩存命中日誌、響應時間、計算結果
   - 保存為：`snapshots/cache_hit_scenario.json`

4. **批量分析場景**：
   - 輸入：批量分析 5 個股票代碼（AAPL, MSFT, GOOGL, TSLA, NVDA）
   - 觀察：記錄速率限制遵守情況、總執行時間、每個股票的報告
   - 保存為：`snapshots/batch_analysis_5_tickers.json`

5. **完整報告生成**：
   - 輸入：所有數據源正常，請求 SPY 期權分析
   - 觀察：記錄完整報告（30 多個模塊），數據來源摘要
   - 保存為：`snapshots/full_report_spy.json`

**Phase 2: 修復後驗證行為一致性**

1. **Snapshot 比對測試**：
   ```python
   def test_preservation_ibkr_success():
       # 運行修復後的系統
       result_fixed = run_analysis('AAPL', mode='ibkr')
       
       # 加載修復前的 snapshot
       with open('snapshots/ibkr_success_aapl.json') as f:
           result_original = json.load(f)
       
       # 比對關鍵字段（排除時間戳、日誌等動態字段）
       assert result_fixed['option_price'] == result_original['option_price']
       assert result_fixed['greeks'] == result_original['greeks']
       assert result_fixed['iv'] == result_original['iv']
       assert result_fixed['data_source'] == result_original['data_source']
       
       # 比對模塊執行結果
       for module in result_original['modules']:
           assert module in result_fixed['modules']
           assert result_fixed['modules'][module] == result_original['modules'][module]
   ```

2. **自主計算模塊測試**：
   ```python
   def test_preservation_black_scholes():
       # 測試 Black-Scholes 計算器
       params = {'S': 100, 'K': 105, 'T': 0.5, 'r': 0.05, 'sigma': 0.25}
       
       # 修復前的結果（從 snapshot 或重新計算）
       expected_price = 6.040088129724314
       
       # 修復後的結果
       result = black_scholes_calculator.calculate(**params)
       
       # 驗證結果一致（允許浮點誤差）
       assert abs(result - expected_price) < 1e-10
   ```

3. **Property-Based 測試**：
   ```python
   from hypothesis import given, strategies as st
   
   @given(
       ticker=st.sampled_from(['AAPL', 'MSFT', 'GOOGL', 'SPY', 'QQQ']),
       strike=st.floats(min_value=50, max_value=500),
       expiry_days=st.integers(min_value=1, max_value=365),
   )
   def test_preservation_option_pricing(ticker, strike, expiry_days):
       # 使用手動輸入模式（不依賴 API）
       params = {
           'ticker': ticker,
           'strike': strike,
           'expiry_days': expiry_days,
           'underlying_price': 100,
           'iv': 0.25,
           'risk_free_rate': 0.05,
       }
       
       # 修復前後的計算結果應該一致
       result_original = original_system.calculate_option_price(**params)
       result_fixed = fixed_system.calculate_option_price(**params)
       
       assert abs(result_original - result_fixed) < 1e-6
   ```

**Test Cases**:

1. **IBKR 數據優先級保持**：
   - 輸入：IBKR 和 Yahoo Finance 都返回數據
   - 期望：系統優先使用 IBKR 數據（與修復前一致）
   - 驗證：`assert result['data_source'] == 'IBKR'`

2. **自主計算模塊保持**：
   - 輸入：手動輸入模式，提供所有必要參數
   - 期望：Black-Scholes、Greeks、IV Calculator 結果與修復前一致
   - 驗證：比對計算結果（允許 1e-10 浮點誤差）

3. **緩存機制保持**：
   - 輸入：第 2 次請求相同的歷史數據
   - 期望：緩存命中，不發起新的 API 請求，響應時間 < 100ms
   - 驗證：檢查日誌 "Cache hit for historical_volatility"，驗證響應時間

4. **速率限制遵守保持**：
   - 輸入：批量分析 10 個股票代碼
   - 期望：每個 API 請求之間的延遲與修復前一致（除了 Bug 1.13 的優化）
   - 驗證：測量總執行時間，確保在合理範圍內（如 30-60 秒）

5. **Generic Tick Tags 保持**：
   - 輸入：請求 IBKR 期權數據
   - 期望：使用相同的 tick tags（CORE、RECOMMENDED、ADVANCED_OPTION_SAFE），不包含 Tag 292
   - 驗證：檢查 IBKR 請求參數 `genericTickList`

6. **Market Data Type 切換保持**：
   - 輸入：RTH 期間請求數據
   - 期望：使用 Market Data Type = 1（Live）
   - 驗證：`assert data['metadata']['data_type'] == 'Live'`

7. **IVNormalizer 轉換邏輯保持**：
   - 輸入：小數格式 IV（0.25）
   - 期望：轉換為百分比格式（25%），轉換邏輯與修復前一致
   - 驗證：`assert normalize_iv(0.25) == 25.0`

8. **指數退避公式保持**：
   - 輸入：API 請求失敗，觸發重試
   - 期望：使用相同的退避公式（base_delay * 2^(attempt-1)），最大延遲 60 秒
   - 驗證：測量重試延遲時間，驗證公式正確

9. **API 故障記錄限制保持**：
   - 輸入：記錄 150 個 API 故障
   - 期望：只保留最近 100 條，清理超過 24 小時的舊記錄
   - 驗證：`assert len(api_failures) <= 100`

10. **股票代碼驗證保持**：
    - 輸入：無效的股票代碼（如 "AAPL123456789"、"AA$PL"）
    - 期望：驗證失敗，返回錯誤信息（與修復前一致）
    - 驗證：`assert validate_ticker("AAPL123456789") == False`

11. **完整報告生成保持**：
    - 輸入：所有數據完整的場景
    - 期望：生成包含所有 30 多個模塊的完整報告，格式與修復前一致
    - 驗證：比對報告結構、模塊數量、數據來源摘要

12. **數據來源摘要保持**：
    - 輸入：混合使用多個數據源
    - 期望：報告中的數據來源摘要格式與修復前一致
    - 驗證：檢查摘要包含所有必要信息（數據源、時間戳、字段映射）

### Unit Tests

**連接和配置測試**：
- 測試 IBKR 端口配置讀取（從 .env 讀取 IBKR_PORT_PAPER）
- 測試 API 客戶端初始化驗證（有效和無效的 API Keys）
- 測試連接狀態追蹤（is_connected 標誌）
- 測試 client_status 字典的正確性

**API 降級鏈測試**：
- 測試單一數據源失敗時的降級行為
- 測試多個數據源連續失敗的降級鏈
- 測試不同錯誤類型的降級觸發（ConnectionError, TimeoutError, HTTPError, DataValidationError）
- 測試降級過程的日誌記錄
- 測試 api_failures 字典的填充

**數據格式測試**：
- 測試 IVNormalizer 對小數格式（0-1）的轉換
- 測試 IVNormalizer 對百分比格式（0-100）的識別
- 測試 IVNormalizer 對異常值的處理
- 測試多數據源 IV 格式的統一

**IBKR 數據質量測試**：
- 測試 Market Data Type 檢測（Live/Frozen/Delayed）
- 測試數據時效性計算（age_hours）
- 測試 Greeks 收斂等待機制
- 測試 Greeks 降級到本地計算器
- 測試凍結數據的標註和警告

**重試和速率限制測試**：
- 測試指數退避重試機制（base_delay * 2^(attempt-1)）
- 測試 429 錯誤的重試行為
- 測試動態延遲調整（rate_limit_events）
- 測試最大重試次數限制
- 測試最大延遲限制（60 秒）

**日誌安全性測試**：
- 測試 _sanitize_log_message 對 API Keys 的清理
- 測試 URL 中 token 參數的清理
- 測試獨立出現的 API Keys 的清理
- 測試密碼字段的清理
- 測試清理後的日誌格式（abc1...x789）

**診斷和報告測試**：
- 測試數據完整性檢查（_check_data_completeness）
- 測試 API 故障摘要生成（get_api_failure_summary）
- 測試模塊執行狀態追蹤（module_status）
- 測試報告中的數據來源標註
- 測試報告中的失敗原因註釋

**Finviz 爬蟲測試**：
- 測試 HTTP 請求配置（headers, timeout）
- 測試 HTML 解析邏輯
- 測試字段可用性檢查（available_fields/11）
- 測試錯誤處理和日誌記錄
- 測試反爬蟲檢測（403, 503 錯誤）

### Property-Based Tests

**數據格式一致性屬性**：
- 生成隨機 IV 值（0-1 和 0-100 範圍），驗證 IVNormalizer 總是輸出百分比格式（0-100）
- 生成隨機數據源組合，驗證所有數據源的 IV 格式統一
- 屬性：`∀ iv ∈ [0, 1] ∪ [0, 100], normalize(iv) ∈ [0, 100]`

**API 降級鏈完整性屬性**：
- 生成隨機 API 失敗組合，驗證降級鏈總是嘗試所有配置的數據源
- 生成隨機錯誤類型，驗證所有錯誤都觸發降級
- 屬性：`∀ error ∈ FALLBACK_TRIGGERS, fallback_attempted == True`

**計算結果一致性屬性**：
- 生成隨機期權參數（S, K, T, r, sigma），驗證 Black-Scholes 計算結果與修復前一致
- 生成隨機市場數據，驗證 Greeks 計算結果與修復前一致
- 屬性：`∀ params, |calculate_original(params) - calculate_fixed(params)| < ε`

**緩存行為一致性屬性**：
- 生成隨機股票代碼和日期範圍，驗證第 2 次請求總是命中緩存
- 驗證緩存命中時不發起新的 API 請求
- 屬性：`∀ request, cache_hit(request_2) == True AND api_calls(request_2) == 0`

**速率限制遵守屬性**：
- 生成隨機批量請求（1-20 個股票代碼），驗證請求間隔符合速率限制
- 驗證總執行時間在合理範圍內
- 屬性：`∀ batch, min_delay ≤ interval(request_i, request_i+1) ≤ max_delay`

**日誌安全性屬性**：
- 生成隨機 API Keys（16-64 字符），驗證日誌中總是被清理
- 驗證清理後的格式總是 "前4位...後4位"
- 屬性：`∀ api_key, sanitize(log_with_key) NOT contains api_key`

**數據來源優先級屬性**：
- 生成隨機數據源可用性組合，驗證總是優先使用 IBKR（如果可用）
- 屬性：`∀ sources, ibkr_available == True ⟹ data_source == 'IBKR'`

**模塊執行狀態完整性屬性**：
- 生成隨機數據缺失組合，驗證所有模塊的執行狀態都被記錄
- 驗證跳過的模塊總是有原因說明
- 屬性：`∀ module, module_status[module] exists AND (status != 'skipped' OR reason != null)`

### Integration Tests

**端到端完整流程測試**：
- 測試從系統啟動到報告生成的完整流程
- 場景 1：IBKR 連接成功，所有數據源正常，生成完整報告
- 場景 2：IBKR 連接失敗，降級到 Finnhub 和 Yahoo Finance，生成部分報告
- 場景 3：所有外部 API 失敗，使用手動輸入模式和自主計算模塊
- 驗證：報告完整性、數據來源標註、模塊執行狀態、API 故障摘要

**多股票批量分析測試**：
- 測試批量分析 10 個股票代碼的完整流程
- 驗證速率限制遵守、緩存機制、錯誤處理
- 驗證每個股票的報告獨立性和一致性
- 測量總執行時間和性能指標

**API 故障恢復測試**：
- 模擬 API 間歇性故障（50% 失敗率）
- 驗證系統能夠通過重試和降級完成分析
- 驗證 API 故障摘要的準確性
- 驗證報告中的數據來源標註反映實際使用的數據源

**盤外時段數據測試**：
- 在盤外時段（週末或晚上）運行完整流程
- 驗證 IBKR 凍結數據的檢測和標註
- 驗證報告中的時效性警告
- 驗證系統能夠正常完成分析（使用凍結數據）

**Greeks 計算降級測試**：
- 測試深度虛值期權的完整分析流程
- 驗證 IBKR Greeks 收斂超時時自動降級到本地計算器
- 驗證報告中的 Greeks 來源標註
- 驗證計算結果的合理性（與理論值比對）

**數據格式混合測試**：
- 模擬從多個數據源獲取數據（IBKR、Yahoo、Finnhub）
- 驗證 IVNormalizer 正確統一所有數據源的格式
- 驗證計算模塊使用統一格式的數據
- 驗證計算結果的一致性（無 100 倍誤差）

**日誌安全性集成測試**：
- 運行完整流程，觸發多種 API 錯誤
- 檢查所有日誌文件（應用日誌、錯誤日誌、調試日誌）
- 驗證所有日誌中的 API Keys 都被清理
- 驗證日誌仍然包含足夠的診斷信息

**性能和資源使用測試**：
- 測試長時間運行（分析 50 個股票代碼）
- 監控內存使用、CPU 使用、網絡請求數量
- 驗證緩存機制有效減少重複請求
- 驗證 api_failures 字典的大小限制（最多 100 條）
- 驗證系統穩定性（無內存洩漏、無資源耗盡）

### 測試執行順序

建議按以下順序執行測試：

1. **Phase 1: Exploratory Testing（未修復代碼）**
   - 運行探索性測試，確認所有 14 個缺陷存在
   - 記錄失敗模式和錯誤信息
   - 驗證或反駁根本原因假設
   - 如果假設被反駁，重新分析並更新設計

2. **Phase 2: Unit Testing（修復後代碼）**
   - 運行所有單元測試，驗證每個修復點
   - 確保所有單元測試通過（100% 通過率）
   - 修復任何失敗的測試

3. **Phase 3: Fix Checking（修復後代碼）**
   - 運行所有 Fix Checking 測試，驗證 14 個缺陷都已修復
   - 確保所有 Fix Checking 測試通過（100% 通過率）
   - 如果有測試失敗，分析原因並調整修復方案

4. **Phase 4: Preservation Checking（修復後代碼）**
   - 運行 Snapshot 比對測試，驗證關鍵場景的行為一致性
   - 運行 Property-Based 測試，驗證計算結果一致性
   - 運行 Regression Test Suite（如果存在）
   - 確保所有 Preservation 測試通過（100% 通過率）
   - 如果有測試失敗，分析是否為預期的行為變化（如 Bug 1.13 的優化）

5. **Phase 5: Integration Testing（修復後代碼）**
   - 運行所有集成測試，驗證端到端流程
   - 測試真實環境（連接真實的 IBKR Gateway、API）
   - 驗證性能和資源使用
   - 確保所有集成測試通過

6. **Phase 6: User Acceptance Testing**
   - 在用戶環境中運行完整流程
   - 生成真實的期權分析報告
   - 驗證報告質量和數據完整性
   - 收集用戶反饋

### 測試覆蓋率目標

- **單元測試覆蓋率**：≥ 90%（所有修復的代碼路徑）
- **Fix Checking 覆蓋率**：100%（所有 14 個缺陷條件）
- **Preservation Checking 覆蓋率**：≥ 80%（關鍵場景和計算模塊）
- **集成測試覆蓋率**：100%（所有主要用戶流程）

### 測試工具和框架

- **單元測試**：pytest
- **Mock 框架**：unittest.mock 或 pytest-mock
- **Property-Based 測試**：Hypothesis
- **Snapshot 測試**：pytest-snapshot 或自定義 JSON 比對
- **集成測試**：pytest + 真實 API 連接（使用測試環境）
- **性能測試**：pytest-benchmark 或 memory_profiler
- **日誌分析**：自定義日誌解析器（檢查敏感信息洩漏）
