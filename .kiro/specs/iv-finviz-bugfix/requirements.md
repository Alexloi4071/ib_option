# Requirements Document

## Introduction

本規格文檔定義了期權交易分析系統中兩個關鍵 bug 的修復需求：

1. **IV（隱含波動率）數據準確性問題**：系統報告的 IV 值（112.26%）與實際市場數據（約 60%）存在顯著差異，原因是 IV 數據在多個位置被重複轉換，以及可能從錯誤的期權合約獲取 IV。

2. **Finviz 數據抓取錯誤處理問題**：當 Finviz 返回部分數據（某些字段為 None）時，日誌格式化失敗導致整個數據獲取被標記為失敗，即使已成功獲取大部分數據。

## Glossary

- **IV (Implied Volatility)**：隱含波動率，從期權市場價格反推的波動率預期
- **ATM (At-The-Money)**：平價期權，行使價最接近當前股價的期權
- **Finviz**：提供股票基本面數據的網站
- **Yahoo Finance**：提供期權鏈數據的數據源
- **Data Fetcher**：系統的數據獲取模塊

## Requirements

### Requirement 1: IV 數據格式標準化

**User Story:** As a trader, I want the system to correctly extract and display IV data, so that I can make accurate trading decisions based on real market volatility.

#### Acceptance Criteria

1. WHEN the system receives IV data from Yahoo Finance THEN the Data Fetcher SHALL detect whether the value is in decimal format (0-1) or percentage format (0-100) and normalize it to percentage format exactly once.
2. WHEN the system extracts ATM option IV THEN the Data Fetcher SHALL select the option with strike price closest to current stock price and log the selected strike price and corresponding IV value.
3. WHEN IV data passes through multiple processing stages THEN the Data Fetcher SHALL maintain a flag indicating whether IV has been converted to percentage format to prevent duplicate conversion.
4. WHEN the final IV value differs from the source IV by more than 5% THEN the Data Fetcher SHALL log a warning with both values for debugging purposes.

### Requirement 2: Finviz 錯誤處理改進

**User Story:** As a system operator, I want Finviz data fetching to handle partial data gracefully, so that available data can still be used even when some fields are missing.

#### Acceptance Criteria

1. WHEN Finviz returns data with None values for optional fields THEN the Finviz Scraper SHALL log available fields without attempting to format None values.
2. WHEN logging numeric values from Finviz THEN the Finviz Scraper SHALL check for None before applying numeric formatting.
3. WHEN Finviz data contains at least the critical fields (price, ticker) THEN the Finviz Scraper SHALL return the partial data with a data quality indicator instead of failing completely.
4. WHEN Finviz data is partially available THEN the Data Fetcher SHALL record which fields are available and which are missing in the API failure summary.

### Requirement 3: IV 數據驗證與日誌

**User Story:** As a developer, I want comprehensive logging of IV data flow, so that I can quickly diagnose IV-related issues.

#### Acceptance Criteria

1. WHEN extracting IV from option chain THEN the Data Fetcher SHALL log the raw IV value, the data source, and the conversion applied (if any).
2. WHEN IV value appears abnormally high (greater than 200%) or low (less than 5%) THEN the Data Fetcher SHALL log a warning and attempt to validate against historical volatility.
3. WHEN multiple IV sources are available (API vs calculated) THEN the Data Fetcher SHALL log both values and the selection rationale.
