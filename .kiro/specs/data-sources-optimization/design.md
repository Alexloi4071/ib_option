# Design Document: 數據源優化

## Overview

本設計文檔描述了期權交易分析系統中三個核心數據源的優化方案：

1. **yfinance 庫更新**：升級到最新版本並適配 API 變更
2. **Yahoo Finance V2 客戶端優化**：增強 Crumb 驗證、錯誤處理和重試邏輯
3. **Finviz 抓取器優化**：增強反爬蟲對策和數據解析穩定性

## Architecture

```mermaid
flowchart TD
    subgraph DataSources["數據源層"]
        YF[yfinance 0.2.50+]
        YFV2[Yahoo Finance V2]
        FV[Finviz Scraper]
    end
    
    subgraph Enhancements["優化層"]
        CRUMB[Crumb Manager]
        RETRY[Retry Handler]
        UA[User-Agent Rotator]
        RATE[Rate Limiter]
    end
    
    subgraph Session["會話管理"]
        POOL[Connection Pool]
        TIMEOUT[Timeout Config]
    end
    
    YFV2 --> CRUMB
    YFV2 --> RETRY
    YFV2 --> UA
    FV --> UA
    FV --> RATE
    
    CRUMB --> POOL
    RETRY --> POOL
    UA --> POOL
    RATE --> POOL
    POOL --> TIMEOUT
```

## Components and Interfaces

### 1. User-Agent 輪換器 (UserAgentRotator)

**位置**: `data_layer/utils/user_agent_rotator.py`

```python
class UserAgentRotator:
    """User-Agent 輪換器，避免被識別為爬蟲"""
    
    USER_AGENTS = [
        'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0',
        'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/119.0.0.0',
        'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/120.0.0.0',
        'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:121.0) Gecko/20100101 Firefox/121.0',
        'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 Safari/17.2',
    ]
    
    def __init__(self):
        self._index = 0
        self._last_used = None
    
    def get_next(self) -> str:
        """獲取下一個 User-Agent（輪換）"""
        pass
    
    def get_random(self) -> str:
        """獲取隨機 User-Agent"""
        pass
```

### 2. 重試處理器 (RetryHandler)

**位置**: `data_layer/utils/retry_handler.py`

```python
@dataclass
class RetryConfig:
    """重試配置"""
    max_retries: int = 3
    initial_delay: float = 1.0
    max_delay: float = 120.0
    exponential_base: float = 2.0
    jitter: bool = True

class RetryHandler:
    """統一的重試處理器"""
    
    def __init__(self, config: RetryConfig = None):
        self.config = config or RetryConfig()
    
    def calculate_delay(self, attempt: int, strategy: str = 'exponential') -> float:
        """
        計算重試延遲
        
        策略:
        - exponential: 指數退避 (30, 60, 120...)
        - linear: 線性退避 (10, 20, 30...)
        - constant: 固定延遲
        """
        pass
    
    def should_retry(self, status_code: int, attempt: int) -> bool:
        """判斷是否應該重試"""
        pass
```

### 3. Crumb 管理器 (CrumbManager)

**位置**: `data_layer/yahoo_finance_v2_client.py`

```python
class CrumbManager:
    """Yahoo Finance Crumb 管理器"""
    
    CRUMB_METHODS = [
        'api_endpoint',      # /v1/test/getcrumb
        'page_extraction',   # 從頁面提取
        'cookie_based',      # 基於 cookie 的方法
    ]
    
    def __init__(self, session: requests.Session):
        self.session = session
        self.crumb = None
        self.crumb_timestamp = None
        self.crumb_ttl = 3600  # 1 小時
    
    def get_crumb(self, force_refresh: bool = False) -> Optional[str]:
        """獲取有效的 Crumb，自動刷新過期的"""
        pass
    
    def is_expired(self) -> bool:
        """檢查 Crumb 是否過期"""
        pass
    
    def _try_api_endpoint(self) -> Optional[str]:
        """方法1: 從 API 端點獲取"""
        pass
    
    def _try_page_extraction(self) -> Optional[str]:
        """方法2: 從頁面提取"""
        pass
    
    def _try_cookie_based(self) -> Optional[str]:
        """方法3: 基於 cookie 的方法"""
        pass
```

### 4. 增強的 Finviz 抓取器

**位置**: `data_layer/finviz_scraper.py`

```python
class EnhancedFinvizScraper(FinvizScraper):
    """增強的 Finviz 抓取器"""
    
    # 多重選擇器（容錯）
    TABLE_SELECTORS = [
        'table.snapshot-table2',
        'table[class*="snapshot"]',
        'table.screener-body-table-nw',
    ]
    
    def __init__(self, ...):
        super().__init__(...)
        self.ua_rotator = UserAgentRotator()
        self.retry_handler = RetryHandler()
    
    def _detect_block(self, response: requests.Response) -> bool:
        """檢測是否被封鎖（CAPTCHA、403等）"""
        pass
    
    def _get_with_retry(self, url: str) -> Optional[requests.Response]:
        """帶重試的請求"""
        pass
    
    def _find_table(self, soup: BeautifulSoup) -> Optional[Tag]:
        """使用多重選擇器查找表格"""
        pass
```

## Data Models

### 重試結果

```python
@dataclass
class RetryResult:
    """重試結果"""
    success: bool
    attempts: int
    final_response: Optional[requests.Response]
    errors: List[str]
    total_delay: float
```

### Crumb 狀態

```python
@dataclass
class CrumbStatus:
    """Crumb 狀態"""
    crumb: Optional[str]
    method_used: str
    timestamp: datetime
    is_valid: bool
    attempts: int
```

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: User-Agent 輪換正確性

*For any* sequence of N requests (N > 1), the User-Agent strings used should not all be identical, ensuring rotation is working.

**Validates: Requirements 2.4**

### Property 2: 指數退避正確性

*For any* sequence of retry attempts with exponential backoff, the delay for attempt N should be approximately base^N * initial_delay (with optional jitter).

**Validates: Requirements 3.1**

### Property 3: 線性退避正確性

*For any* sequence of retry attempts with linear backoff, the delay should increase linearly with each attempt.

**Validates: Requirements 3.3**

### Property 4: 請求頭完整性

*For any* request to Finviz, the headers should contain User-Agent, Accept, Accept-Language, and Connection fields.

**Validates: Requirements 4.1**

### Property 5: 隨機延遲範圍

*For any* delay generated for Finviz requests, the value should be between 1.0 and 3.0 seconds.

**Validates: Requirements 4.3**

### Property 6: 重試次數限制

*For any* failed request sequence, the total retry attempts should not exceed the configured maximum (default 3).

**Validates: Requirements 4.4**

### Property 7: 數值解析正確性

*For any* valid numeric string (including K, M, B suffixes and percentages), the parser should return the correct numeric value.

**Validates: Requirements 5.3**

### Property 8: 容錯解析

*For any* invalid or None input to the parser, the function should return None without raising an exception.

**Validates: Requirements 5.2**

## Error Handling

### Yahoo Finance V2 錯誤處理

| 錯誤碼 | 處理策略 | 重試次數 | 延遲策略 |
|-------|---------|---------|---------|
| 429 | 刷新 Crumb + 重試 | 3 | 指數 (30, 60, 120s) |
| 401 | 刷新 Crumb + 重試 | 3 | 固定 (2s) |
| 5xx | 直接重試 | 3 | 線性 (10s) |
| 其他 | 不重試 | 0 | - |

### Finviz 錯誤處理

| 情況 | 處理策略 |
|-----|---------|
| CAPTCHA 檢測 | 記錄警告，返回 None |
| 403 Forbidden | 更換 User-Agent 重試 |
| 連接超時 | 重試 3 次 |
| 解析失敗 | 返回部分數據 |

## Testing Strategy

### 單元測試

使用 pytest 進行單元測試：

1. `test_user_agent_rotator.py` - 測試 User-Agent 輪換
2. `test_retry_handler.py` - 測試重試邏輯
3. `test_crumb_manager.py` - 測試 Crumb 管理
4. `test_finviz_parser.py` - 測試數據解析

### 屬性測試

使用 **Hypothesis** 進行屬性測試：

- 每個屬性測試運行至少 100 次迭代
- 測試文件標記格式：`**Feature: data-sources-optimization, Property {number}: {property_text}**`

```python
# 示例：Property 7 測試
from hypothesis import given, strategies as st

@given(st.sampled_from(['1.23K', '45.6M', '7.89B', '12.34%', '100', '-5.5']))
def test_numeric_parsing_correctness(value_str):
    """
    **Feature: data-sources-optimization, Property 7: 數值解析正確性**
    """
    result = SafeFormatter._parse_value(value_str)
    # 驗證解析結果正確
    assert result is not None or value_str in ['-', 'N/A', '']
```

### 集成測試

1. 使用 mock 測試 Crumb 刷新流程
2. 測試完整的降級路徑
3. 測試連接池復用
