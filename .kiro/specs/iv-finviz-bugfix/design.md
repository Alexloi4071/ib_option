# Design Document: IV 數據準確性與 Finviz 錯誤處理修復

## Overview

本設計文檔描述了修復期權交易分析系統中兩個關鍵 bug 的技術方案：

1. **IV 數據準確性問題**：Yahoo Finance 返回的 IV 是小數格式（如 0.6 表示 60%），但代碼在多個位置進行轉換，導致重複轉換或遺漏轉換。
2. **Finviz 錯誤處理問題**：當某些字段為 None 時，日誌格式化失敗導致整個數據獲取被標記為失敗。

## Architecture

```mermaid
flowchart TD
    subgraph DataSources["數據源"]
        YF[Yahoo Finance API]
        FV[Finviz Scraper]
    end
    
    subgraph DataFetcher["Data Fetcher"]
        OC[get_option_chain]
        ATM[get_atm_option]
        IV[extract_implied_volatility]
        NORM[normalize_iv]
    end
    
    subgraph Validation["驗證層"]
        VAL[IV Validator]
        LOG[Enhanced Logger]
    end
    
    YF --> OC
    OC --> ATM
    ATM --> IV
    IV --> NORM
    NORM --> VAL
    VAL --> LOG
    
    FV --> |safe_format| LOG
```

## Components and Interfaces

### 1. IV 標準化模塊 (IVNormalizer)

**位置**: `data_layer/data_fetcher.py`

```python
class IVNormalizer:
    """IV 數據標準化工具"""
    
    @staticmethod
    def normalize_iv(iv_value: float, source: str = 'unknown') -> dict:
        """
        將 IV 標準化為百分比格式
        
        參數:
            iv_value: 原始 IV 值
            source: 數據來源標識
        
        返回:
            {
                'normalized_iv': float,  # 百分比格式 (0-100+)
                'original_iv': float,    # 原始值
                'was_decimal': bool,     # 是否從小數轉換
                'source': str            # 數據來源
            }
        """
        pass
    
    @staticmethod
    def is_decimal_format(iv_value: float) -> bool:
        """判斷 IV 是否為小數格式 (0-1)"""
        pass
```

### 2. 安全格式化工具 (SafeFormatter)

**位置**: `data_layer/finviz_scraper.py`

```python
class SafeFormatter:
    """安全的數值格式化工具"""
    
    @staticmethod
    def format_number(value: any, format_spec: str = '.2f', 
                      default: str = 'N/A') -> str:
        """
        安全格式化數值，處理 None 和無效值
        
        參數:
            value: 要格式化的值
            format_spec: 格式規格
            default: 當值為 None 時的默認顯示
        
        返回:
            格式化後的字符串
        """
        pass
    
    @staticmethod
    def format_currency(value: any, default: str = 'N/A') -> str:
        """安全格式化貨幣值"""
        pass
    
    @staticmethod
    def format_percent(value: any, default: str = 'N/A') -> str:
        """安全格式化百分比值"""
        pass
```

### 3. 數據質量指示器

**位置**: `data_layer/data_fetcher.py`

```python
@dataclass
class DataQualityIndicator:
    """數據質量指示器"""
    quality_level: str  # 'complete', 'partial', 'minimal'
    available_fields: List[str]
    missing_fields: List[str]
    critical_fields_present: bool
    data_source: str
```

## Data Models

### IV 數據結構

```python
@dataclass
class IVData:
    """標準化的 IV 數據結構"""
    value: float              # 百分比格式的 IV 值
    raw_value: float          # 原始值
    source: str               # 數據來源 ('yahoo_finance', 'calculated', etc.)
    strike_price: float       # 對應的行使價
    option_type: str          # 'call' or 'put'
    is_atm: bool              # 是否為 ATM 期權
    conversion_applied: bool  # 是否進行了格式轉換
    timestamp: datetime       # 獲取時間
```

### Finviz 數據結構

```python
@dataclass
class FinvizData:
    """Finviz 數據結構（支持部分數據）"""
    ticker: str
    price: Optional[float]
    eps_ttm: Optional[float]
    pe: Optional[float]
    forward_pe: Optional[float]
    # ... 其他字段
    
    data_quality: DataQualityIndicator
```

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: IV 標準化正確性

*For any* IV value received from Yahoo Finance (in range 0-5), the normalize_iv function should return a value in percentage format where:
- If input is in decimal format (0 < iv < 1), output should be input * 100
- If input is already in percentage format (iv >= 1), output should be unchanged

**Validates: Requirements 1.1**

### Property 2: ATM 行使價選擇正確性

*For any* option chain with multiple strike prices and a given current stock price, the get_atm_option function should select the strike price that minimizes |strike - current_price|

**Validates: Requirements 1.2**

### Property 3: IV 轉換冪等性

*For any* IV value, applying normalize_iv multiple times should produce the same result as applying it once (idempotence)

**Validates: Requirements 1.3**

### Property 4: 安全格式化處理 None

*For any* input value (including None, NaN, and invalid types), the safe_format function should return a valid string without raising exceptions

**Validates: Requirements 2.1, 2.2**

### Property 5: 部分數據成功返回

*For any* Finviz response containing at least ticker and price fields, the scraper should return a valid data structure with appropriate quality indicator instead of raising an exception

**Validates: Requirements 2.3**

### Property 6: 字段可用性追蹤

*For any* Finviz data with missing fields, the returned data structure should correctly list all available fields and all missing fields, with no overlap between the two lists

**Validates: Requirements 2.4**

### Property 7: 異常 IV 警告觸發

*For any* IV value greater than 200% or less than 5%, the system should trigger a validation warning

**Validates: Requirements 3.2**

## Error Handling

### IV 數據錯誤處理

1. **無效 IV 值**：如果 IV 為負數或 NaN，記錄錯誤並返回 None
2. **異常高 IV**：如果 IV > 500%，記錄警告並嘗試從其他來源驗證
3. **數據源不可用**：降級到計算 IV（使用 Black-Scholes 反推）

### Finviz 錯誤處理

1. **網絡錯誤**：記錄錯誤，返回 None
2. **解析錯誤**：記錄具體失敗的字段，返回可用的部分數據
3. **格式化錯誤**：使用 SafeFormatter 避免異常

## Testing Strategy

### 單元測試

使用 pytest 進行單元測試：

1. `test_iv_normalizer.py` - 測試 IV 標準化邏輯
2. `test_safe_formatter.py` - 測試安全格式化工具
3. `test_atm_selection.py` - 測試 ATM 期權選擇邏輯

### 屬性測試

使用 **Hypothesis** 進行屬性測試：

- 每個屬性測試運行至少 100 次迭代
- 測試文件標記格式：`**Feature: iv-finviz-bugfix, Property {number}: {property_text}**`

```python
# 示例：Property 1 測試
from hypothesis import given, strategies as st

@given(st.floats(min_value=0.001, max_value=5.0))
def test_iv_normalization_correctness(iv_value):
    """
    **Feature: iv-finviz-bugfix, Property 1: IV 標準化正確性**
    """
    result = IVNormalizer.normalize_iv(iv_value)
    
    if 0 < iv_value < 1:
        assert abs(result['normalized_iv'] - iv_value * 100) < 0.001
    else:
        assert abs(result['normalized_iv'] - iv_value) < 0.001
```

### 集成測試

1. 使用真實的 ZIM 期權數據驗證 IV 提取
2. 使用模擬的 Finviz 響應測試部分數據處理
