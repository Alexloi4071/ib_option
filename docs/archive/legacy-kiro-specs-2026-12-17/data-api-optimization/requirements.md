# Requirements Document

## Introduction

本規格文檔定義了期權交易分析系統中三個核心數據源的優化需求：

1. **yfinance 庫更新**：當前版本 0.2.32 需要更新到最新版本，以獲得更好的穩定性和新功能
2. **Yahoo Finance V2 客戶端優化**：增強 Crumb 驗證機制、改進錯誤處理和重試邏輯
3. **Finviz 抓取器優化**：改進反爬蟲策略、增加數據緩存、優化解析邏輯

## Glossary

- **yfinance**：Python 庫，用於從 Yahoo Finance 獲取股票和期權數據
- **Crumb**：Yahoo Finance 的 CSRF 保護令牌，用於 API 驗證
- **Finviz**：提供股票基本面數據的網站
- **Rate Limiting**：API 請求速率限制
- **User-Agent**：HTTP 請求頭，標識客戶端類型
- **Exponential Backoff**：指數退避重試策略

## Requirements

### Requirement 1: yfinance 庫更新

**User Story:** As a developer, I want to use the latest yfinance version, so that I can benefit from bug fixes and new features.

#### Acceptance Criteria

1. WHEN the system initializes THEN the Data Fetcher SHALL use yfinance version 0.2.50 or later.
2. WHEN yfinance API changes break existing code THEN the Data Fetcher SHALL adapt to the new API while maintaining backward compatibility.
3. WHEN yfinance returns data in a new format THEN the Data Fetcher SHALL correctly parse and normalize the data.
4. WHEN updating yfinance THEN the system SHALL verify all existing functionality continues to work through automated tests.

### Requirement 2: Yahoo Finance V2 客戶端優化

**User Story:** As a system operator, I want Yahoo Finance V2 client to be more reliable, so that data fetching failures are minimized.

#### Acceptance Criteria

1. WHEN Crumb expires or becomes invalid THEN the Yahoo Finance V2 Client SHALL automatically refresh the Crumb without user intervention.
2. WHEN the system receives HTTP 429 (Rate Limit) THEN the Yahoo Finance V2 Client SHALL implement exponential backoff with jitter starting at 30 seconds.
3. WHEN the primary API endpoint fails THEN the Yahoo Finance V2 Client SHALL automatically switch to the backup endpoint (query2.finance.yahoo.com).
4. WHEN making requests THEN the Yahoo Finance V2 Client SHALL rotate User-Agent strings from a pool of valid browser signatures.
5. WHEN a request fails after all retries THEN the Yahoo Finance V2 Client SHALL log detailed error information including URL, status code, and response body.
6. WHEN the system starts THEN the Yahoo Finance V2 Client SHALL pre-warm the session by fetching a test quote to establish cookies.

### Requirement 3: Finviz 抓取器優化

**User Story:** As a trader, I want Finviz data to be fetched reliably, so that I can access accurate fundamental data.

#### Acceptance Criteria

1. WHEN Finviz blocks requests THEN the Finviz Scraper SHALL rotate User-Agent strings and add random delays between requests.
2. WHEN the same ticker is requested within 5 minutes THEN the Finviz Scraper SHALL return cached data instead of making a new request.
3. WHEN Finviz HTML structure changes THEN the Finviz Scraper SHALL use multiple fallback selectors to extract data.
4. WHEN parsing fails for a specific field THEN the Finviz Scraper SHALL continue parsing other fields and log the failure.
5. WHEN Finviz returns a CAPTCHA page THEN the Finviz Scraper SHALL detect this and log a warning with retry suggestion.
6. WHEN making requests THEN the Finviz Scraper SHALL add realistic browser headers including Referer and Accept-Language.

### Requirement 4: 數據緩存機制

**User Story:** As a system operator, I want data to be cached appropriately, so that API rate limits are not exceeded.

#### Acceptance Criteria

1. WHEN stock quote data is requested THEN the Data Fetcher SHALL cache the result for 1 minute during market hours.
2. WHEN option chain data is requested THEN the Data Fetcher SHALL cache the result for 5 minutes.
3. WHEN fundamental data is requested THEN the Data Fetcher SHALL cache the result for 1 hour.
4. WHEN cached data expires THEN the Data Fetcher SHALL automatically refresh the data on next request.
5. WHEN cache size exceeds 100MB THEN the Data Fetcher SHALL evict least recently used entries.

### Requirement 5: 錯誤恢復與日誌

**User Story:** As a developer, I want comprehensive error logging, so that I can diagnose and fix data fetching issues.

#### Acceptance Criteria

1. WHEN any API request fails THEN the system SHALL log the request URL, parameters, status code, and error message.
2. WHEN a data source is unavailable THEN the system SHALL automatically try the next source in the fallback chain.
3. WHEN all data sources fail THEN the system SHALL provide a clear error message indicating which sources were tried and why they failed.
4. WHEN the system recovers from an error THEN the system SHALL log the recovery action and the successful data source.

