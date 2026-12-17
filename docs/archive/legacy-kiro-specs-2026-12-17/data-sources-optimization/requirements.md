# Requirements Document

## Introduction

本規格文檔定義了期權交易分析系統中三個核心數據源的優化需求：

1. **yfinance 庫更新**：當前版本 0.2.32 需要更新到最新版本，以獲得更好的穩定性和新功能
2. **Yahoo Finance V2 客戶端優化**：增強 Crumb 驗證機制、改進錯誤處理和重試邏輯
3. **Finviz 抓取器優化**：增強反爬蟲對策、改進數據解析穩定性

## Glossary

- **yfinance**：Python 庫，用於從 Yahoo Finance 獲取股票和期權數據
- **Yahoo Finance V2**：自定義的 Yahoo Finance API 客戶端，使用 Crumb 驗證
- **Finviz**：提供股票基本面數據的網站
- **Crumb**：Yahoo Finance 的 CSRF 保護令牌
- **Rate Limiting**：API 請求速率限制
- **User-Agent**：HTTP 請求頭，標識客戶端類型

## Requirements

### Requirement 1: yfinance 庫更新

**User Story:** As a developer, I want to use the latest version of yfinance, so that I can benefit from bug fixes and new features.

#### Acceptance Criteria

1. WHEN the system initializes THEN the Data Fetcher SHALL use yfinance version 0.2.50 or later.
2. WHEN yfinance API changes break existing code THEN the Data Fetcher SHALL adapt to the new API while maintaining backward compatibility.
3. WHEN yfinance returns data in a new format THEN the Data Fetcher SHALL correctly parse the new format.

### Requirement 2: Yahoo Finance V2 Crumb 驗證優化

**User Story:** As a system operator, I want robust Crumb validation, so that API requests succeed consistently.

#### Acceptance Criteria

1. WHEN the initial Crumb request fails THEN the Yahoo Finance V2 Client SHALL attempt at least 3 different methods to obtain a valid Crumb.
2. WHEN a Crumb expires during operation THEN the Yahoo Finance V2 Client SHALL automatically refresh the Crumb without user intervention.
3. WHEN all Crumb methods fail THEN the Yahoo Finance V2 Client SHALL fall back to Crumb-less requests with appropriate rate limiting.
4. WHEN making requests THEN the Yahoo Finance V2 Client SHALL rotate User-Agent strings to avoid detection.

### Requirement 3: Yahoo Finance V2 錯誤處理優化

**User Story:** As a developer, I want comprehensive error handling, so that temporary failures do not crash the system.

#### Acceptance Criteria

1. WHEN a 429 (Rate Limit) error occurs THEN the Yahoo Finance V2 Client SHALL implement exponential backoff starting at 30 seconds.
2. WHEN a 401 (Unauthorized) error occurs THEN the Yahoo Finance V2 Client SHALL refresh the Crumb and retry.
3. WHEN a 5xx (Server Error) occurs THEN the Yahoo Finance V2 Client SHALL retry with linear backoff up to 3 times.
4. WHEN all retries fail THEN the Yahoo Finance V2 Client SHALL log detailed error information and return None gracefully.

### Requirement 4: Finviz 反爬蟲對策

**User Story:** As a system operator, I want Finviz scraping to be resilient, so that data fetching succeeds even with anti-bot measures.

#### Acceptance Criteria

1. WHEN making requests to Finviz THEN the Finviz Scraper SHALL use realistic browser headers including Accept, Accept-Language, and Referer.
2. WHEN Finviz returns a CAPTCHA or block page THEN the Finviz Scraper SHALL detect this and log a warning.
3. WHEN making multiple requests THEN the Finviz Scraper SHALL implement random delays between 1-3 seconds.
4. WHEN a request fails THEN the Finviz Scraper SHALL retry with a different User-Agent up to 3 times.

### Requirement 5: Finviz 數據解析穩定性

**User Story:** As a developer, I want stable data parsing, so that HTML structure changes do not break the scraper.

#### Acceptance Criteria

1. WHEN the HTML structure changes THEN the Finviz Scraper SHALL use multiple fallback selectors to find data.
2. WHEN a field cannot be parsed THEN the Finviz Scraper SHALL return None for that field without failing the entire request.
3. WHEN parsing numeric values THEN the Finviz Scraper SHALL handle all common formats including K, M, B suffixes and percentages.
4. WHEN data quality is poor THEN the Finviz Scraper SHALL return a DataQualityIndicator with detailed information.

### Requirement 6: 連接池和會話管理

**User Story:** As a system operator, I want efficient connection management, so that API requests are fast and reliable.

#### Acceptance Criteria

1. WHEN making multiple requests THEN all clients SHALL reuse HTTP sessions to benefit from connection pooling.
2. WHEN a session becomes stale THEN the client SHALL automatically create a new session.
3. WHEN initializing THEN all clients SHALL configure appropriate timeouts (connect: 5s, read: 15s).
