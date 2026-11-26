# Design Document: 數據 API 優化

## Overview

本設計文檔描述了期權交易分析系統中三個核心數據源的優化方案：

1. **yfinance 庫更新**：升級到最新版本，確保兼容性
2. **Yahoo Finance V2 客戶端優化**：增強可靠性和錯誤處理
3. **Finviz 抓取器優化**：改進反爬蟲策略和數據緩存

## Architecture

```mermaid
flowchart TD
    subgraph DataLayer["數據層"]
        YF2[Yahoo Finance V2 Client]
        YFLib[yfinance Library]
        FV[Finviz Scraper]
    end
    
    subgraph Cache["緩存層"]
        QC[Quote Cache<br/>TTL: 1min]
        OC[Option Chain Cache<br/>TTL: 5min]
        FC[Fundamental Cache<br/>TTL: 1hr]
    end
    
    subgraph Resilience["彈性層"]
        UA[User-Agent Rotator]
        RR[Retry with Backoff]
        FB[Fallback Chain]
    end
    
    YF2 --> QC
    YF2 --> OC
    YFLib --> QC
    YFLib --> OC
    FV --> FC
    
    YF2 --> UA
    YF2 --> RR
    FV --> UA
    FV --> RR
    
    YF2 --> FB
    YFLib --> FB
    FV --> FB
```

## Components and Interfaces

### 1. User-Agent 輪換器

**位置**: `data_layer/user_agent_rotator.py`

```python
class UserAgentRotator:
    """User-Agent 輪換器"""
    
    # 有效的瀏覽器 User-Agent 池
    USER_AGENTS = [
        'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36',
        'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/119.0.0.0 Safari/537.36',
        'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36',
        'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:121.0) Gecko/20100101 Firefox/121.0',
        'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 Safari/17.2',
    ]
    
    def __init__(self):
        self._index = 0
    
    def get_next(self) -> str:
        """獲取下一個 User-Agent"""
        pass
    
    def get_random(self) -> str:
        """獲取隨機 User-Agent"""
        pass
```

### 2. 數據緩存管理器

**位置**: `data_layer/cache_manager.py`

```python
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Optional

@dataclass
class CacheEntry:
    """緩存條目"""
    data: Any
    created_at: datetime
    ttl_seconds: int
    size_bytes: int

class CacheManager:
    """數據緩存管理器（LRU 策略）"""
    
    # 緩存 TTL 配置
    QUOTE_TTL = 60          # 1 分鐘
    OPTION_CHAIN_TTL = 300  # 5 分鐘
    FUNDAMENTAL_TTL = 3600  # 1 小時
    MAX_CACHE_SIZE = 100 * 1024 * 1024  # 100MB
    
    def __init__(self):
        self._cache: Dict[str, CacheEntry] = {}
        self._access_order: List[str] = []
        self._current_size = 0
    
    def get(self, key: str) -> Optional[Any]:
        """獲取緩存數據"""
        pass
    
    def set(self, key: str, data: Any, ttl_seconds: int) -> None:
        """設置緩存數據"""
        pass
    
    def _evict_lru(self) -> None:
        """驅逐最少使用的條目"""
        pass
    
    def is_expired(self, key: str) -> bool:
        """檢查緩存是否過期"""
        pass
```

### 3. 指數退避重試器

**位置**: `data_layer/retry_handler.py`

```python
import random
import time

class ExponentialBackoffRetry:
    """指數退避重試處理器"""
    
    def __init__(
        self,
        base_delay: float = 30.0,
        max_delay: float = 300.0,
        max_retries: int = 3,
        jitter: float = 0.1
    ):
        self.base_delay = base_delay
        self.max_delay = max_delay
        self.max_retries = max_retries
        self.jitter = jitter
    
    def calculate_delay(self, retry_count: int) -> float:
        """計算下次重試的延遲時間（含抖動）"""
        delay = min(self.base_delay * (2 ** retry_count), self.max_delay)
        jitter_amount = delay * self.jitter * random.random()
        return delay + jitter_amount
    
    def should_retry(self, retry_count: int, status_code: int) -> bool:
        """判斷是否應該重試"""
        pass
```

### 4. Yahoo Finance V2 客戶端增強

**位置**: `data_layer/yahoo_finance_v2_client.py`

```python
class YahooFinanceV2ClientEnhanced(YahooFinanceV2Client):
    """增強版 Yahoo Finance V2 客戶端"""
    
    ENDPOINTS = [
        'https://query1.finance.yahoo.com',
        'https://query2.finance.yahoo.com',
    ]
    
    def __init__(self, ...):
        super().__init__(...)
        self.ua_rotator = UserAgentRotator()
        self.retry_handler = ExponentialBackoffRetry()
        self.cache = CacheManager()
        self._current_endpoint_index = 0
    
    def _refresh_crumb(self) -> bool:
        """刷新 Crumb 令牌"""
        pass
    
    def _switch_endpoint(self) -> str:
        """切換到備用端點"""
        pass
    
    def _pre_warm_session(self) -> None:
        """預熱會話"""
        pass
```

### 5. Finviz 抓取器增強

**位置**: `data_layer/finviz_scraper.py`

```python
class FinvizScraperEnhanced(FinvizScraper):
    """增強版 Finviz 抓取器"""
    
    # 多個 CSS 選擇器用於解析
    TABLE_SELECTORS = [
        'table.snapshot-table2',
        'table[class*="snapshot"]',
        'table.screener-body-table-nw',
    ]
    
    def __init__(self, ...):
        super().__init__(...)
        self.ua_rotator = UserAgentRotator()
        self.cache = CacheManager()
    
    def _detect_captcha(self, html: str) -> bool:
        """檢測 CAPTCHA 頁面"""
        pass
    
    def _get_with_fallback_selectors(self, soup, selectors: List[str]):
        """使用多個選擇器嘗試解析"""
        pass
    
    def _add_realistic_headers(self) -> Dict[str, str]:
        """添加真實的瀏覽器請求頭"""
        pass
```

## Data Models

### 緩存鍵格式

```python
# 報價緩存鍵
quote_key = f"quote:{ticker}"

# 期權鏈緩存鍵
option_chain_key = f"option_chain:{ticker}:{expiration}"

# 基本面緩存鍵
fundamental_key = f"fundamental:{ticker}"
```

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: 指數退避延遲計算正確性

*For any* retry count n (0 to max_retries), the calculated delay should be:
- Base formula: delay = base_delay * (2^n)
- Bounded by max_delay
- Jitter adds 0-10% random variation

**Validates: Requirements 2.2**

### Property 2: User-Agent 輪換有效性

*For any* sequence of N requests, the User-Agent rotator should produce at least 2 different User-Agent strings when N >= 2

**Validates: Requirements 2.4, 3.1**

### Property 3: 緩存 TTL 正確性

*For any* cached data entry, the cache should return the data if current_time - created_time < TTL, and return None (cache miss) otherwise

**Validates: Requirements 4.1, 4.2, 4.3**

### Property 4: LRU 緩存驅逐正確性

*For any* cache state where total_size > MAX_SIZE, after eviction the total_size should be <= MAX_SIZE, and the evicted entries should be the least recently accessed

**Validates: Requirements 4.5**

### Property 5: 部分解析成功

*For any* Finviz HTML with some valid and some invalid fields, the parser should successfully extract all valid fields and return None for invalid fields

**Validates: Requirements 3.4**

### Property 6: 降級鏈正確性

*For any* sequence of data source failures, the system should try sources in order and return data from the first successful source

**Validates: Requirements 5.2**

### Property 7: 請求頭完整性

*For any* HTTP request made by Finviz scraper, the headers should contain: User-Agent, Accept, Accept-Language, and Referer

**Validates: Requirements 3.6**

## Error Handling

### Crumb 過期處理

1. 檢測 401 Unauthorized 響應
2. 自動調用 `_refresh_crumb()`
3. 使用新 Crumb 重試請求
4. 如果刷新失敗，切換到備用端點

### CAPTCHA 檢測處理

1. 檢查響應 HTML 是否包含 CAPTCHA 標記
2. 記錄警告日誌
3. 增加請求延遲
4. 建議用戶稍後重試

### 緩存溢出處理

1. 監控緩存大小
2. 當超過 100MB 時觸發 LRU 驅逐
3. 驅逐最少使用的條目直到大小 < 80MB

## Testing Strategy

### 單元測試

使用 pytest 進行單元測試：

1. `test_user_agent_rotator.py` - 測試 User-Agent 輪換
2. `test_cache_manager.py` - 測試緩存管理
3. `test_retry_handler.py` - 測試重試邏輯
4. `test_finviz_parser.py` - 測試 Finviz 解析

### 屬性測試

使用 **Hypothesis** 進行屬性測試：

- 每個屬性測試運行至少 100 次迭代
- 測試文件標記格式：`**Feature: data-api-optimization, Property {number}: {property_text}**`

```python
from hypothesis import given, strategies as st

@given(st.integers(min_value=0, max_value=5))
def test_exponential_backoff_calculation(retry_count):
    """
    **Feature: data-api-optimization, Property 1: 指數退避延遲計算正確性**
    """
    handler = ExponentialBackoffRetry(base_delay=30.0, max_delay=300.0)
    delay = handler.calculate_delay(retry_count)
    
    expected_base = min(30.0 * (2 ** retry_count), 300.0)
    assert expected_base <= delay <= expected_base * 1.1
```

### 集成測試

1. 測試完整的數據獲取流程
2. 測試降級鏈在各種失敗場景下的行為
3. 測試緩存在高負載下的性能

