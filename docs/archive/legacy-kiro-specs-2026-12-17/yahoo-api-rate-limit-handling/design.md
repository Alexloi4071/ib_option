# Design Document

## Overview

本設計文檔描述了 Yahoo Finance API 客戶端的簡化實現方案。經過深入分析，我們發現：

### 問題根源
1. **429 錯誤的真正原因**：缺少 User-Agent header，而非速率限制
2. **不需要 OAuth 認證**：Yahoo Finance API 是公開的，不需要 OAuth 2.0
3. **錯誤的 API 端點**：使用了 `query2.finance.yahoo.com/v10`，應該使用 `query1.finance.yahoo.com/v8`

### 解決方案
1. **添加 User-Agent header**：使用標準瀏覽器 User-Agent
2. **移除 OAuth 流程**：簡化客戶端實現
3. **使用正確端點**：`query1.finance.yahoo.com/v8/finance/chart`
4. **保留速率限制管理**：作為最佳實踐，避免真正的限制

### 數據覆蓋率
- **股票數據**：100% 覆蓋（價格、成交量、市值等）
- **期權數據**：67% 覆蓋（strike、IV、bid/ask，但不包括 Greeks）
- **Greeks 處理**：使用 Black-Scholes 模塊計算（已實現）

## Architecture

系統採用簡化的分層架構：

```
┌─────────────────────────────────────────┐
│         Application Layer               │
│  (data_fetcher.py, main.py)            │
│  - 多數據源降級策略                      │
│  - IBKR → Yahoo Finance → yfinance     │
└─────────────────┬───────────────────────┘
                  │
┌─────────────────▼───────────────────────┐
│      Yahoo Finance Client Layer         │
│  (YahooFinanceClient - 簡化版)          │
│  ┌─────────────────────────────────┐   │
│  │  - HTTP 請求（無 OAuth）         │   │
│  │  - User-Agent header            │   │
│  │  - 速率限制管理                  │   │
│  │  - 重試邏輯                      │   │
│  │  - 數據解析                      │   │
│  └─────────────────────────────────┘   │
└─────────────────┬───────────────────────┘
                  │
┌─────────────────▼───────────────────────┐
│      Yahoo Finance API                  │
│  (query1.finance.yahoo.com)             │
│  - /v8/finance/chart (股票、歷史)        │
│  - /v7/finance/options (期權鏈)         │
└─────────────────────────────────────────┘
```

### 數據流

```
用戶請求
  ↓
data_fetcher.py (降級管理)
  ↓
嘗試 IBKR (如果可用)
  ↓ 失敗
YahooFinanceClient (簡化版)
  ↓
添加 User-Agent header
  ↓
發送 HTTP GET 請求
  ↓
Yahoo Finance API
  ↓
解析 JSON 響應
  ↓
提取所需字段
  ↓
返回標準化數據
```

## Components and Interfaces

### 1. YahooFinanceClient (簡化版)

簡化的 Yahoo Finance 客戶端，無需 OAuth 認證。

```python
class YahooFinanceClient:
    """Yahoo Finance API 客戶端（簡化版，無需 OAuth）"""
    
    # API 端點
    API_BASE_URL = 'https://query1.finance.yahoo.com'
    CHART_ENDPOINT = '/v8/finance/chart'
    OPTIONS_ENDPOINT = '/v7/finance/options'
    
    def __init__(
        self, 
        request_delay: float = 1.0,
        max_retries: int = 3,
        user_agent: Optional[str] = None
    ):
        """
        初始化客戶端
        
        Args:
            request_delay: 請求間隔（秒），默認 1.0
            max_retries: 最大重試次數，默認 3
            user_agent: 自定義 User-Agent，默認使用瀏覽器 UA
        """
        self.request_delay = request_delay
        self.max_retries = max_retries
        self.last_request_time = 0
        
        # 設置 User-Agent（關鍵！）
        self.headers = {
            'User-Agent': user_agent or self._get_default_user_agent()
        }
    
    def _get_default_user_agent(self) -> str:
        """獲取默認 User-Agent"""
        return 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
    
    def _rate_limit_delay(self) -> None:
        """請求速率限制"""
        elapsed = time.time() - self.last_request_time
        if elapsed < self.request_delay:
            time.sleep(self.request_delay - elapsed)
        self.last_request_time = time.time()
    
    def _make_request(
        self, 
        endpoint: str, 
        params: Optional[dict] = None,
        retry_count: int = 0
    ) -> dict:
        """
        發送 API 請求（包含重試邏輯）
        
        Args:
            endpoint: API 端點路徑
            params: 查詢參數
            retry_count: 當前重試次數
            
        Returns:
            API 響應（JSON）
            
        Raises:
            APIError: API 錯誤
        """
        pass
    
    def get_quote(self, symbol: str) -> dict:
        """
        獲取股票報價
        
        Args:
            symbol: 股票代碼
            
        Returns:
            股票數據字典
        """
        pass
    
    def get_option_chain(self, symbol: str, expiration: Optional[str] = None) -> dict:
        """
        獲取期權鏈
        
        Args:
            symbol: 股票代碼
            expiration: 到期日（可選）
            
        Returns:
            期權鏈數據
        """
        pass
    
    def get_historical_data(
        self, 
        symbol: str, 
        interval: str = '1d',
        period: str = '1mo'
    ) -> dict:
        """
        獲取歷史數據
        
        Args:
            symbol: 股票代碼
            interval: 時間間隔（1m, 5m, 1d, 1wk, 1mo）
            period: 時間範圍（1d, 5d, 1mo, 3mo, 1y）
            
        Returns:
            歷史數據
        """
        pass
```

### 2. DataParser

數據解析器，將 Yahoo Finance API 響應轉換為標準格式。

```python
class YahooDataParser:
    """Yahoo Finance 數據解析器"""
    
    @staticmethod
    def parse_quote(response: dict) -> dict:
        """
        解析股票報價響應
        
        Args:
            response: API 原始響應
            
        Returns:
            標準化的股票數據
        """
        pass
    
    @staticmethod
    def parse_option_chain(response: dict) -> dict:
        """
        解析期權鏈響應
        
        Args:
            response: API 原始響應
            
        Returns:
            標準化的期權數據（包含 calls 和 puts）
        """
        pass
    
    @staticmethod
    def parse_historical_data(response: dict) -> pd.DataFrame:
        """
        解析歷史數據響應
        
        Args:
            response: API 原始響應
            
        Returns:
            Pandas DataFrame
        """
        pass
```

### 3. RetryStrategy

重試策略類，處理不同類型的錯誤。

```python
class RetryStrategy:
    """重試策略"""
    
    @staticmethod
    def should_retry(status_code: int, retry_count: int, max_retries: int) -> bool:
        """
        判斷是否應該重試
        
        Args:
            status_code: HTTP 狀態碼
            retry_count: 當前重試次數
            max_retries: 最大重試次數
            
        Returns:
            是否應該重試
        """
        pass
    
    @staticmethod
    def get_wait_time(status_code: int, retry_count: int) -> float:
        """
        計算等待時間
        
        Args:
            status_code: HTTP 狀態碼
            retry_count: 當前重試次數
            
        Returns:
            等待時間（秒）
        """
        # 429: 指數退避（30, 60, 120, ...）
        # 5xx: 線性退避（10, 10, 10, ...）
        pass
```

## Data Models

### StockQuote

```python
@dataclass
class StockQuote:
    """股票報價數據"""
    symbol: str
    current_price: float
    open: float
    high: float
    low: float
    volume: int
    market_cap: float
    pe_ratio: float
    data_source: str = 'yahoo_finance'
```

### OptionData

```python
@dataclass
class OptionData:
    """期權數據"""
    strike: float
    expiration: str
    option_type: str  # 'C' or 'P'
    last_price: float
    bid: float
    ask: float
    volume: int
    open_interest: int
    implied_volatility: float  # IV（百分比）
    data_source: str = 'yahoo_finance'
```

### APIError Classes

```python
class APIError(Exception):
    """API 錯誤基類"""
    def __init__(self, message: str, status_code: Optional[int] = None):
        self.message = message
        self.status_code = status_code
        super().__init__(self.message)

class RateLimitError(APIError):
    """速率限制錯誤（429）"""
    pass

class ServerError(APIError):
    """服務器錯誤（5xx）"""
    pass

class ClientError(APIError):
    """客戶端錯誤（4xx，除 429）"""
    pass
```

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: User-Agent header presence

*For any* API request made by the system, the request headers should include a non-empty User-Agent field.

**Validates: Requirements 1.2**

### Property 2: No OAuth tokens in requests

*For any* API request made by the system, the request should not include OAuth authorization headers or tokens.

**Validates: Requirements 3.2**

### Property 3: Minimum request interval enforcement

*For any* two consecutive API requests, the time interval between them should be at least the configured minimum request interval.

**Validates: Requirements 4.2**

### Property 4: Exponential backoff for 429 errors

*For any* sequence of consecutive 429 errors, the wait time before each retry should increase exponentially (30s, 60s, 120s, ...).

**Validates: Requirements 4.3, 5.1**

### Property 5: Linear backoff for 5xx errors

*For any* sequence of 5xx errors, the wait time before each retry should remain constant at 10 seconds.

**Validates: Requirements 5.2**

### Property 6: No retry for 4xx errors (except 429)

*For any* 4xx error response (excluding 429), the system should not attempt any retries and should fail immediately.

**Validates: Requirements 5.5**

### Property 7: Complete error logging

*For any* API request failure, the system should log the status code, response body, and request URL.

**Validates: Requirements 6.1**

### Property 8: Retry logging completeness

*For any* retry attempt, the system should log the retry count and wait time.

**Validates: Requirements 6.3**

### Property 9: Default values for missing fields

*For any* API response with missing optional fields, the system should use appropriate default values (0 for numeric fields, None for optional fields).

**Validates: Requirements 7.3**

### Property 10: Error handling for malformed responses

*For any* API response that cannot be parsed as valid JSON or has incorrect structure, the system should log the error and return None.

**Validates: Requirements 7.4**

## Error Handling

### Error Categories

1. **Missing User-Agent (403/429)**
   - **原因**：請求缺少 User-Agent header
   - **處理**：檢查並記錄 User-Agent 配置
   - **預防**：初始化時自動設置默認 User-Agent

2. **Rate Limit Errors (429)**
   - **原因**：真正的速率限制（罕見，如果有 User-Agent）
   - **策略**：指數退避（30s → 60s → 120s）
   - **重試**：最多 3 次
   - **日誌**：記錄每次重試和等待時間

3. **Server Errors (5xx)**
   - **原因**：Yahoo 服務器問題
   - **策略**：線性退避（固定 10s）
   - **重試**：最多 3 次
   - **日誌**：記錄服務器狀態

4. **Client Errors (4xx, 除 429)**
   - **原因**：請求參數錯誤、無效股票代碼等
   - **策略**：立即失敗，不重試
   - **日誌**：記錄完整錯誤信息
   - **異常**：拋出 ClientError

5. **Network Errors**
   - **原因**：網絡連接問題
   - **策略**：短暫等待（5s）後重試
   - **重試**：最多 3 次
   - **日誌**：記錄網絡狀態

6. **Parse Errors**
   - **原因**：響應格式不符合預期
   - **策略**：記錄原始響應，返回 None
   - **日誌**：記錄完整響應內容
   - **降級**：觸發降級到 yfinance

### Logging Strategy

```python
# User-Agent 檢查日誌
logger.info(f"User-Agent: {self.headers.get('User-Agent')}")

# 請求日誌
logger.info(f"Requesting {url} with params {params}")

# 速率限制日誌
logger.warning(
    f"Rate limit (429) - Retry {retry_count}/{max_retries}. "
    f"Waiting {wait_time}s (exponential backoff)..."
)

# 服務器錯誤日誌
logger.warning(
    f"Server error ({status_code}) - Retry {retry_count}/{max_retries}. "
    f"Waiting {wait_time}s..."
)

# 成功日誌
logger.info(
    f"✓ Request succeeded after {retry_count} retries. "
    f"Total wait: {total_wait_time:.1f}s"
)

# 失敗日誌
logger.error(
    f"✗ Request failed after {max_retries} retries. "
    f"Status: {status_code}, Error: {error_message}"
)

# 解析錯誤日誌
logger.error(
    f"✗ Failed to parse response. "
    f"Raw response: {response_text[:200]}..."
)
```

## Testing Strategy

### Unit Tests

測試各個組件的獨立功能：

1. **YahooFinanceClient Tests**
   - 測試 User-Agent header 設置
   - 測試請求間隔計算
   - 測試重試邏輯
   - 測試錯誤處理

2. **DataParser Tests**
   - 測試股票數據解析
   - 測試期權數據解析
   - 測試缺失字段處理
   - 測試格式錯誤處理

3. **RetryStrategy Tests**
   - 測試不同錯誤類型的重試判斷
   - 測試等待時間計算
   - 測試重試上限

### Property-Based Tests

使用 Hypothesis 庫進行屬性測試：

1. **User-Agent Presence Property**
   - **Property 1**: User-Agent header presence
   - 生成隨機 API 調用
   - 驗證每個請求都包含 User-Agent

2. **No OAuth Property**
   - **Property 2**: No OAuth tokens in requests
   - 生成隨機 API 調用
   - 驗證沒有 OAuth 相關 header

3. **Request Interval Property**
   - **Property 3**: Minimum request interval enforcement
   - 生成隨機請求序列
   - 測量並驗證請求間隔 >= 配置值

4. **Exponential Backoff Property**
   - **Property 4**: Exponential backoff for 429 errors
   - 生成隨機重試次數
   - 驗證等待時間符合指數增長（30, 60, 120, ...）

5. **Linear Backoff Property**
   - **Property 5**: Linear backoff for 5xx errors
   - 生成隨機重試次數
   - 驗證等待時間保持 10 秒

6. **No Retry for 4xx Property**
   - **Property 6**: No retry for 4xx errors (except 429)
   - 生成隨機 4xx 狀態碼（排除 429）
   - 驗證不進行重試

7. **Error Logging Property**
   - **Property 7**: Complete error logging
   - 生成隨機錯誤響應
   - 驗證日誌包含狀態碼、響應體、URL

8. **Default Values Property**
   - **Property 9**: Default values for missing fields
   - 生成隨機不完整響應
   - 驗證使用正確的默認值

### Integration Tests

測試完整的 API 請求流程：

1. **Real API Test**
   - 測試真實的 Yahoo Finance API 調用
   - 驗證數據解析正確性
   - 驗證 User-Agent 有效性

2. **Error Recovery Test**
   - 模擬 429 錯誤
   - 驗證重試和恢復
   - 驗證日誌記錄

3. **Fallback Test**
   - 測試降級到 yfinance
   - 驗證數據一致性
   - 驗證錯誤處理

### Testing Framework

- **Unit Tests**: pytest
- **Property-Based Tests**: Hypothesis (100+ iterations per property)
- **Mocking**: unittest.mock / responses
- **Test Coverage**: pytest-cov (目標 >80%)
- **Integration Tests**: 真實 API 調用（限制頻率）

### Test Data

使用真實的 Yahoo Finance API 響應作為測試數據：
- 保存示例響應到 `tests/fixtures/yahoo_responses.json`
- 包含正常響應、錯誤響應、不完整響應
- 用於離線測試和回歸測試
