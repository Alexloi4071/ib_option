# Design Document

## Overview

本設計文檔描述了數據源增強功能的技術實現方案。系統將通過以下方式提高數據可靠性：

1. **多層降級策略**: 為關鍵數據（業績日曆）添加完整的降級鏈
2. **修復現有集成**: 完善 Yahoo Finance V2 的實現
3. **擴展數據源**: 實現 RapidAPI 作為最終備用方案
4. **增強錯誤處理**: 提高 Finviz 的容錯能力

## Architecture

### 系統架構圖

```
┌─────────────────────────────────────────────────────────────┐
│                        DataFetcher                          │
│  (data_layer/data_fetcher.py)                              │
└─────────────────────────────────────────────────────────────┘
                            │
        ┌───────────────────┼───────────────────┐
        │                   │                   │
        ▼                   ▼                   ▼
┌──────────────┐   ┌──────────────┐   ┌──────────────┐
│   Primary    │   │   Secondary  │   │   Tertiary   │
│ Data Sources │   │ Data Sources │   │ Data Sources │
├──────────────┤   ├──────────────┤   ├──────────────┤
│ • Finviz     │   │ • Yahoo V2   │   │ • RapidAPI   │
│ • yfinance   │   │ • Finnhub    │   │ • Self-Calc  │
│ • FRED       │   │ • IBKR       │   │              │
└──────────────┘   └──────────────┘   └──────────────┘
        │                   │                   │
        └───────────────────┼───────────────────┘
                            ▼
                ┌───────────────────────┐
                │  Fallback Manager     │
                │  • _record_fallback() │
                │  • _record_api_failure│
                └───────────────────────┘
                            │
                            ▼
                ┌───────────────────────┐
                │  API Status Report    │
                │  • Failure tracking   │
                │  • Usage statistics   │
                └───────────────────────┘
```

## Components and Interfaces

### 1. YahooDataParser 類（新增）

**位置**: `data_layer/yahoo_finance_v2_client.py`

**職責**: 解析 Yahoo Finance V2 API 的響應數據

**接口**:
```python
class YahooDataParser:
    @staticmethod
    def parse_quote(response: Dict) -> Dict:
        """解析股票報價數據"""
        
    @staticmethod
    def parse_option_chain(response: Dict) -> Dict:
        """解析期權鏈數據"""
        
    @staticmethod
    def parse_historical_data(response: Dict) -> pd.DataFrame:
        """解析歷史數據"""
```


### 2. RapidAPIClient 類（新增）

**位置**: `data_layer/rapidapi_client.py`

**職責**: 封裝 RapidAPI 的調用邏輯

**接口**:
```python
class RapidAPIClient:
    def __init__(self, api_key: str, host: str, request_delay: float = 1.0):
        """初始化 RapidAPI 客戶端"""
        
    def get_quote(self, ticker: str) -> Dict:
        """獲取股票報價"""
        
    def get_historical_data(self, ticker: str, period: str = '1mo') -> pd.DataFrame:
        """獲取歷史數據"""
        
    def _make_request(self, endpoint: str, params: Dict) -> Dict:
        """發送 API 請求（包含速率限制）"""
```

### 3. DataFetcher 增強方法

#### 3.1 get_earnings_calendar() 增強

**現有實現**: 僅使用 Finnhub  
**新實現**: Finnhub → yfinance → 歷史推測

```python
def get_earnings_calendar(self, ticker: str) -> Optional[Dict]:
    """
    獲取業績日曆（多層降級）
    
    降級順序:
    1. Finnhub API
    2. yfinance calendar
    3. 歷史業績日期推測（+90天）
    
    Returns:
        {
            'next_earnings_date': str,
            'earnings_call_time': str,
            'eps_estimate': float,
            'revenue_estimate': float,
            'data_source': str,  # 'finnhub', 'yfinance', 'estimated'
            'is_estimated': bool
        }
    """
```

#### 3.2 get_stock_info() Finviz 錯誤處理增強

**增強點**:
- 部分數據可用時的優雅處理
- 關鍵字段缺失時從 yfinance 補充
- 詳細的字段可用性日誌

```python
def get_stock_info(self, ticker: str) -> Optional[Dict]:
    """
    獲取股票基本信息（增強版）
    
    Finviz 錯誤處理:
    - 部分數據可用: 記錄缺失字段，繼續使用可用數據
    - 關鍵字段缺失: 從 yfinance 補充 (price, eps, pe)
    - 完全失敗: 降級到 IBKR → Yahoo V2 → yfinance
    """
```

#### 3.3 _initialize_clients() 增強

**新增**: RapidAPI 客戶端初始化

```python
def _initialize_clients(self):
    """初始化所有 API 客戶端（增強版）"""
    
    # ... 現有代碼 ...
    
    # RapidAPI 客戶端（新增）
    if settings.RAPIDAPI_KEY and settings.RAPIDAPI_HOST:
        try:
            from data_layer.rapidapi_client import RapidAPIClient
            self.rapidapi_client = RapidAPIClient(
                api_key=settings.RAPIDAPI_KEY,
                host=settings.RAPIDAPI_HOST,
                request_delay=self.request_delay
            )
            logger.info("✓ RapidAPI 客戶端已初始化")
        except Exception as e:
            logger.warning(f"⚠ RapidAPI 初始化失敗: {e}")
            self._record_api_failure('RapidAPI', str(e))
            self.rapidapi_client = None
```

## Data Models

### API 響應數據模型

#### 1. Earnings Calendar Response

```python
{
    'next_earnings_date': str,      # 'YYYY-MM-DD'
    'earnings_call_time': str,      # 'bmo', 'amc', 'dmh'
    'eps_estimate': float,          # 預估 EPS
    'revenue_estimate': float,      # 預估收入
    'data_source': str,             # 'finnhub', 'yfinance', 'estimated'
    'is_estimated': bool,           # 是否為推測值
    'confidence': str               # 'high', 'medium', 'low'
}
```

#### 2. Stock Info Response (Finviz Enhanced)

```python
{
    # 基本信息
    'ticker': str,
    'current_price': float,
    'company_name': str,
    
    # 財務指標
    'eps': float,
    'pe_ratio': float,
    'forward_pe': float,
    'peg_ratio': float,
    
    # 數據質量標記
    'data_source': str,             # 'Finviz', 'yfinance', 'mixed'
    'missing_fields': List[str],    # 缺失的字段列表
    'supplemented_fields': List[str], # 從其他源補充的字段
    'data_quality': str             # 'complete', 'partial', 'minimal'
}
```


#### 3. RapidAPI Response Models

```python
# Quote Response
{
    'symbol': str,
    'regularMarketPrice': float,
    'regularMarketChange': float,
    'regularMarketChangePercent': float,
    'regularMarketVolume': int,
    'marketCap': float,
    'trailingPE': float,
    'trailingEps': float
}

# Historical Data Response
{
    'timestamp': List[int],
    'indicators': {
        'quote': [{
            'open': List[float],
            'high': List[float],
            'low': List[float],
            'close': List[float],
            'volume': List[int]
        }]
    }
}
```

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Earnings Calendar Fallback Chain Completeness

*For any* ticker symbol, when Finnhub fails to provide earnings calendar data, the system should attempt yfinance and then historical estimation, ensuring at least one method returns a result or None (never throwing an unhandled exception).

**Validates: Requirements 1.1, 1.3, 1.5**

### Property 2: Yahoo V2 Parser Data Integrity

*For any* valid Yahoo Finance V2 API response, the YahooDataParser should extract all required fields (currentPrice, marketCap, pe_ratio, eps) without data loss or type errors.

**Validates: Requirements 2.2, 2.3, 2.4**

### Property 3: RapidAPI Rate Limit Compliance

*For any* sequence of RapidAPI calls within a month, the total number of requests should not exceed 500 (the free tier limit), and the system should track usage to prevent overages.

**Validates: Requirements 3.4**

### Property 4: Finviz Partial Data Handling

*For any* Finviz response with missing non-critical fields, the system should continue processing with available data and return a valid stock_info dict with None values for missing fields (rather than failing completely).

**Validates: Requirements 4.1, 4.3**

### Property 5: Fallback Recording Consistency

*For any* data fetching operation that uses a fallback source, the system should record both the failure of the primary source and the success of the fallback source in the API status tracking.

**Validates: Requirements 5.2, 5.3**

### Property 6: Critical Field Supplementation

*For any* Finviz response missing critical fields (price, eps, pe), the system should attempt to supplement these fields from yfinance before returning the data.

**Validates: Requirements 4.2**

### Property 7: Error Logging Completeness

*For any* API failure, the error log should contain the API name, error message, timestamp, and request context (URL, parameters) to enable debugging.

**Validates: Requirements 7.2, 7.3, 7.4**

### Property 8: Backward Compatibility Preservation

*For any* existing DataFetcher method call with original parameters, the method should return data in the same format as before the enhancement, ensuring no breaking changes.

**Validates: Requirements 10.1, 10.3**

### Property 9: Data Source Attribution

*For any* data returned by DataFetcher, the response should include a 'data_source' field indicating which API provided the data (or 'mixed' if multiple sources were used).

**Validates: Requirements 6.5**

### Property 10: Earnings Date Estimation Accuracy

*For any* ticker with historical earnings dates, when estimation is used, the estimated date should be within 7 days of the actual quarterly earnings cycle (approximately 90 days from the last earnings date).

**Validates: Requirements 1.4**

## Error Handling

### 1. API Failure Handling

**Strategy**: Graceful degradation with detailed logging

```python
def _handle_api_failure(self, api_name: str, operation: str, error: Exception) -> None:
    """
    統一的 API 失敗處理
    
    Args:
        api_name: API 名稱 ('Finnhub', 'Yahoo V2', etc.)
        operation: 操作名稱 ('get_earnings_calendar', etc.)
        error: 異常對象
    """
    error_details = {
        'api_name': api_name,
        'operation': operation,
        'error_type': type(error).__name__,
        'error_message': str(error),
        'timestamp': datetime.now().isoformat(),
        'stack_trace': traceback.format_exc()
    }
    
    self._record_api_failure(api_name, f"{operation}: {error}")
    logger.error(f"✗ {api_name} {operation} failed: {error}")
    logger.debug(f"Stack trace: {error_details['stack_trace']}")
```

### 2. Partial Data Handling

**Strategy**: Use available data with quality indicators

```python
def _validate_and_supplement_finviz_data(
    self, 
    finviz_data: Dict, 
    ticker: str
) -> Dict:
    """
    驗證 Finviz 數據並補充缺失的關鍵字段
    
    Returns:
        Enhanced data dict with quality indicators:
        - 'missing_fields': List of missing field names
        - 'supplemented_fields': List of fields filled from yfinance
        - 'data_quality': 'complete' | 'partial' | 'minimal'
    """
    critical_fields = ['price', 'eps', 'pe']
    missing_critical = [f for f in critical_fields if not finviz_data.get(f)]
    
    if missing_critical:
        logger.warning(f"⚠ Finviz missing critical fields: {missing_critical}")
        # Attempt to supplement from yfinance
        yf_data = self._get_yfinance_supplement(ticker, missing_critical)
        finviz_data.update(yf_data)
        finviz_data['supplemented_fields'] = list(yf_data.keys())
    
    # Calculate data quality
    total_fields = len(EXPECTED_FINVIZ_FIELDS)
    available_fields = sum(1 for f in EXPECTED_FINVIZ_FIELDS if finviz_data.get(f))
    quality_ratio = available_fields / total_fields
    
    if quality_ratio >= 0.9:
        finviz_data['data_quality'] = 'complete'
    elif quality_ratio >= 0.6:
        finviz_data['data_quality'] = 'partial'
    else:
        finviz_data['data_quality'] = 'minimal'
    
    return finviz_data
```

### 3. Rate Limit Handling

**Strategy**: Track usage and prevent overages

```python
class RateLimitTracker:
    """追蹤 API 使用量以避免超限"""
    
    def __init__(self, limit: int, period: str = 'month'):
        self.limit = limit
        self.period = period
        self.usage_count = 0
        self.reset_date = self._calculate_reset_date()
    
    def can_make_request(self) -> bool:
        """檢查是否可以發送請求"""
        if datetime.now() > self.reset_date:
            self._reset()
        return self.usage_count < self.limit
    
    def record_request(self) -> None:
        """記錄一次請求"""
        self.usage_count += 1
        logger.debug(f"API usage: {self.usage_count}/{self.limit}")
```

## Testing Strategy

### Unit Tests

**測試範圍**:
1. YahooDataParser 的所有解析方法
2. RapidAPIClient 的請求構建和響應處理
3. Finviz 數據驗證和補充邏輯
4. 降級策略的執行順序

**測試工具**: pytest

**示例測試**:
```python
def test_yahoo_parser_quote():
    """測試 Yahoo V2 quote 解析"""
    mock_response = {
        'quoteResponse': {
            'result': [{
                'regularMarketPrice': 150.25,
                'marketCap': 2500000000000,
                'trailingPE': 28.5,
                'trailingEps': 5.27
            }]
        }
    }
    
    result = YahooDataParser.parse_quote(mock_response)
    
    assert result['current_price'] == 150.25
    assert result['market_cap'] == 2500000000000
    assert result['pe_ratio'] == 28.5
    assert result['eps'] == 5.27
```

### Property-Based Tests

**測試框架**: Hypothesis

**測試屬性**:
1. **Property 1 測試**: 模擬 Finnhub 失敗，驗證降級鏈
2. **Property 4 測試**: 生成隨機缺失字段的 Finviz 數據，驗證優雅處理
3. **Property 6 測試**: 驗證關鍵字段補充邏輯

**示例測試**:
```python
from hypothesis import given, strategies as st

@given(
    ticker=st.text(min_size=1, max_size=5, alphabet=st.characters(whitelist_categories=('Lu',))),
    missing_fields=st.lists(st.sampled_from(['price', 'eps', 'pe']), min_size=1, max_size=3)
)
def test_finviz_critical_field_supplementation(ticker, missing_fields):
    """
    Property 6: 關鍵字段補充
    
    **Feature: data-sources-enhancement, Property 6: Critical Field Supplementation**
    """
    # 創建缺失關鍵字段的 Finviz 數據
    finviz_data = create_finviz_data_with_missing_fields(missing_fields)
    
    # 執行補充
    result = fetcher._validate_and_supplement_finviz_data(finviz_data, ticker)
    
    # 驗證: 所有關鍵字段都應該有值（從 yfinance 補充）
    for field in missing_fields:
        assert result.get(field) is not None, f"Critical field {field} should be supplemented"
    
    # 驗證: supplemented_fields 應該記錄補充的字段
    assert set(missing_fields).issubset(set(result.get('supplemented_fields', [])))
```

### Integration Tests

**測試場景**:
1. 完整的數據獲取流程（包含所有降級）
2. API 故障恢復測試
3. 多數據源協同工作測試

**測試方法**:
```python
def test_earnings_calendar_full_fallback_chain():
    """測試業績日曆完整降級鏈"""
    # 模擬 Finnhub 失敗
    with mock.patch.object(fetcher.finnhub_client, 'earnings_calendar', side_effect=Exception("API Error")):
        # 模擬 yfinance 也失敗
        with mock.patch.object(yf.Ticker, 'calendar', return_value=None):
            # 應該使用歷史推測
            result = fetcher.get_earnings_calendar('AAPL')
            
            assert result is not None
            assert result['data_source'] == 'estimated'
            assert result['is_estimated'] is True
```

## Performance Considerations

### 1. 請求速率優化

**問題**: 多個降級嘗試可能導致請求延遲累積

**解決方案**:
- 使用異步請求（可選，未來優化）
- 智能緩存機制
- 並行請求多個數據源（取最快響應）

```python
def _parallel_fetch_with_priority(self, sources: List[str], fetch_func: Callable) -> Any:
    """
    並行請求多個數據源，使用第一個成功的響應
    
    Args:
        sources: 數據源列表（按優先級排序）
        fetch_func: 獲取函數
    
    Returns:
        第一個成功的響應
    """
    # 未來優化: 使用 asyncio 或 concurrent.futures
    pass
```

### 2. 緩存策略

**現有**: 基於時間的簡單緩存  
**增強**: 添加緩存失效策略

```python
def _is_cache_valid(self, cache_key: str, duration: int = None) -> bool:
    """
    檢查緩存是否有效（增強版）
    
    新增:
    - 支持不同數據類型的不同緩存時長
    - 支持手動失效緩存
    """
    if cache_key not in self._cache:
        return False
    
    cache_entry = self._cache[cache_key]
    age = time.time() - cache_entry['timestamp']
    
    # 使用數據類型特定的緩存時長
    if duration is None:
        duration = self._get_cache_duration_for_key(cache_key)
    
    return age < duration
```

### 3. 內存管理

**問題**: API 故障記錄可能無限增長

**解決方案**: 限制記錄數量和時間範圍

```python
def _record_api_failure(self, api_name: str, error_message: str):
    """記錄 API 故障（帶限制）"""
    if api_name not in self.api_failures:
        self.api_failures[api_name] = []
    
    self.api_failures[api_name].append({
        'timestamp': datetime.now().isoformat(),
        'error': error_message
    })
    
    # 限制: 每個 API 最多保留 100 條記錄
    if len(self.api_failures[api_name]) > 100:
        self.api_failures[api_name] = self.api_failures[api_name][-100:]
    
    # 清理超過 24 小時的記錄
    cutoff_time = datetime.now() - timedelta(hours=24)
    self.api_failures[api_name] = [
        record for record in self.api_failures[api_name]
        if datetime.fromisoformat(record['timestamp']) > cutoff_time
    ]
```

## Security Considerations

### 1. API Key 保護

**措施**:
- 所有 API Keys 存儲在 .env 文件
- .env 文件已添加到 .gitignore
- 日誌中不記錄完整的 API Keys

```python
def _sanitize_log_message(self, message: str) -> str:
    """清理日誌消息中的敏感信息"""
    # 替換 API Keys
    for key_name in ['FRED_API_KEY', 'FINNHUB_API_KEY', 'RAPIDAPI_KEY']:
        if key_name in os.environ:
            key_value = os.environ[key_name]
            if key_value in message:
                # 只顯示前4位和後4位
                masked = f"{key_value[:4]}...{key_value[-4:]}"
                message = message.replace(key_value, masked)
    return message
```

### 2. 請求驗證

**措施**:
- 驗證 ticker 符號格式
- 防止 SQL 注入（雖然不使用數據庫）
- 限制請求頻率

```python
def _validate_ticker(self, ticker: str) -> bool:
    """驗證 ticker 格式"""
    # 只允許字母、數字和少數特殊字符
    import re
    pattern = r'^[A-Z0-9\.\-]{1,10}$'
    return bool(re.match(pattern, ticker.upper()))
```

## Deployment Considerations

### 1. 配置管理

**新增配置項** (.env):
```bash
# RapidAPI 配置
RAPIDAPI_ENABLED=True
RAPIDAPI_MONTHLY_LIMIT=500

# 緩存配置
CACHE_DURATION_STOCK_INFO=300  # 5分鐘
CACHE_DURATION_EARNINGS=3600   # 1小時
CACHE_DURATION_VIX=60          # 1分鐘

# 錯誤處理配置
MAX_API_FAILURE_RECORDS=100
API_FAILURE_RETENTION_HOURS=24
```

### 2. 監控和告警

**建議**:
- 定期檢查 API 使用量
- 監控降級使用頻率
- 設置告警閾值

```python
def get_health_check(self) -> Dict:
    """系統健康檢查"""
    status_report = self.get_api_status_report()
    
    health = {
        'status': 'healthy',
        'warnings': [],
        'errors': []
    }
    
    # 檢查 API 故障率
    for api_name, failures in status_report['api_failures'].items():
        if len(failures) > 10:  # 超過 10 次失敗
            health['warnings'].append(f"{api_name} has {len(failures)} failures")
    
    # 檢查 RapidAPI 使用量
    if hasattr(self, 'rapidapi_client') and self.rapidapi_client:
        usage = self.rapidapi_client.rate_limiter.usage_count
        if usage > 450:  # 接近限制
            health['warnings'].append(f"RapidAPI usage at {usage}/500")
    
    if health['warnings'] or health['errors']:
        health['status'] = 'degraded' if not health['errors'] else 'unhealthy'
    
    return health
```

### 3. 版本兼容性

**策略**:
- 使用語義化版本號
- 提供遷移指南
- 保留舊方法至少一個版本

```python
# 棄用警告示例
import warnings

def old_method(self):
    """已棄用: 使用 new_method() 代替"""
    warnings.warn(
        "old_method() is deprecated and will be removed in v2.0. "
        "Use new_method() instead.",
        DeprecationWarning,
        stacklevel=2
    )
    return self.new_method()
```

## Documentation Requirements

### 1. 代碼文檔

**要求**:
- 所有新類和方法都需要 docstring
- 使用 Google 風格的 docstring
- 包含參數類型和返回值說明

### 2. 用戶文檔

**需要更新的文檔**:
- `DATA_SOURCES_COMPLETE_ANALYSIS.md` - 更新數據源列表和降級策略
- `README.md` - 添加新功能說明
- `.env` - 更新配置說明

### 3. API 文檔

**生成方式**: 使用 Sphinx 或 pdoc

```bash
# 生成 API 文檔
pdoc --html data_layer/data_fetcher.py -o docs/
```

## Migration Path

### 從現有系統遷移

**步驟**:
1. 部署新代碼（向後兼容）
2. 監控新功能運行情況
3. 逐步啟用新數據源
4. 收集反饋並優化

**回滾計劃**:
- 保留舊版本代碼分支
- 提供配置開關禁用新功能
- 準備快速回滾腳本

```python
# 功能開關示例
ENABLE_RAPIDAPI = os.getenv('ENABLE_RAPIDAPI', 'False').lower() == 'true'
ENABLE_ENHANCED_FINVIZ = os.getenv('ENABLE_ENHANCED_FINVIZ', 'True').lower() == 'true'
```

---

**設計文檔完成**

本設計涵蓋了所有需求，並提供了詳細的實現方案、錯誤處理策略、測試計劃和部署考慮。
