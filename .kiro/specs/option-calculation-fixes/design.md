# Design Document: Option Calculation Fixes

## Overview

本設計文檔描述了期權交易分析系統中 5 個關鍵計算問題的修復方案。這些修復將提高系統的計算準確性和推薦安全性。

### 問題摘要

| 問題 | 影響模組 | 嚴重程度 |
|------|----------|----------|
| Theta 單位錯誤 | Module 16 | 🔴 高 |
| Short Put ITM 推薦 | Module 22 | 🔴 高 |
| Black-Scholes 使用錯誤 IV | Module 15 | 🟡 中 |
| 套戥水位使用錯誤 IV | Module 3 | 🟡 中 |
| IV Rank 數據驗證 | Module 23 | 🟡 中 |

## Architecture

修復將遵循現有的模組化架構，主要涉及以下模組：

```
calculation_layer/
├── module15_black_scholes.py  ← 修改：支持 ATM IV 輸入
├── module16_greeks.py         ← 修改：Theta 單位轉換
├── module17_implied_volatility.py  ← 現有：提供 ATM IV
├── module22_optimal_strike.py ← 修改：Short Put 過濾
├── module23_dynamic_iv_threshold.py ← 修改：數據驗證
└── module3_arbitrage_level.py ← 修改：使用 ATM IV
```

## Components and Interfaces

### 1. Module 16: Greeks Calculator 修改

**修改內容**: `calculate_theta()` 方法返回每日 Theta

```python
def calculate_theta(self, ...) -> float:
    """
    計算 Theta（每日時間衰減）
    
    返回:
        float: 每日 Theta 值（$/天）
    """
    # 計算年化 Theta
    theta_annual = self._calculate_theta_annual(...)
    
    # 轉換為每日 Theta
    theta_daily = theta_annual / 365.0
    
    logger.debug(f"Theta: 年化={theta_annual:.4f}, 每日={theta_daily:.4f}")
    
    return theta_daily
```

### 2. Module 22: Optimal Strike Calculator 修改

**修改內容**: 添加 Short Put 過濾邏輯

```python
def _analyze_single_strike(self, option, option_type, current_price, 
                           strategy_type, ...) -> Optional[StrikeAnalysis]:
    """
    分析單個行使價，包含 Short Put 安全過濾
    """
    strike = option.get('strike', 0)
    
    # Short Put 特殊過濾
    if strategy_type == 'short_put':
        # 過濾 ITM Put
        if strike >= current_price:
            logger.debug(f"跳過 ITM Short Put: ${strike} >= ${current_price}")
            return None
        
        # 過濾高 Delta Put
        if abs(delta) > 0.35:
            logger.debug(f"跳過高 Delta Short Put: Δ={abs(delta):.2f} > 0.35")
            return None
        
        # 確保距離 >= 3%
        distance_pct = (current_price - strike) / current_price
        if distance_pct < 0.03:
            logger.debug(f"跳過過近 Short Put: 距離 {distance_pct*100:.1f}% < 3%")
            return None
    
    # ... 繼續現有邏輯 ...
```

**新增字段**: `safety_probability` 在 `StrikeAnalysis` 中

```python
@dataclass
class StrikeAnalysis:
    # ... 現有字段 ...
    safety_probability: float = 0.0  # 安全概率 (1 - |Delta|)
```

### 3. Module 15: Black-Scholes Calculator 修改

**修改內容**: 支持 ATM IV 優先使用

```python
def calculate_option_price_with_atm_iv(
    self,
    stock_price: float,
    strike_price: float,
    risk_free_rate: float,
    time_to_expiration: float,
    market_iv: float,
    atm_iv: Optional[float] = None,
    option_type: str = 'call'
) -> BSPricingResult:
    """
    計算期權理論價格，優先使用 ATM IV
    
    參數:
        atm_iv: ATM 隱含波動率（來自 Module 17）
        market_iv: 整體市場 IV（回退選項）
    """
    # 選擇 IV
    if atm_iv is not None and atm_iv > 0:
        volatility = atm_iv
        iv_source = 'ATM IV (Module 17)'
    else:
        volatility = market_iv
        iv_source = 'Market IV (fallback)'
    
    # 計算理論價格
    result = self.calculate_option_price(
        stock_price, strike_price, risk_free_rate,
        time_to_expiration, volatility, option_type
    )
    
    # 記錄 IV 來源
    result.iv_source = iv_source
    
    return result
```

### 4. Module 3: Arbitrage Level 修改

**修改內容**: 使用 ATM IV 計算理論價格

```python
def calculate_arbitrage_level(
    self,
    market_price: float,
    stock_price: float,
    strike_price: float,
    risk_free_rate: float,
    time_to_expiration: float,
    market_iv: float,
    atm_iv: Optional[float] = None
) -> ArbitrageLevelResult:
    """
    計算套戥水位，使用 ATM IV
    """
    # 使用 ATM IV 計算理論價格
    bs_calc = BlackScholesCalculator()
    theoretical_result = bs_calc.calculate_option_price_with_atm_iv(
        stock_price, strike_price, risk_free_rate,
        time_to_expiration, market_iv, atm_iv
    )
    
    # 計算價差
    price_diff = market_price - theoretical_result.option_price
    diff_pct = (price_diff / theoretical_result.option_price) * 100
    
    # 檢查 IV 不一致警告
    iv_warning = None
    if atm_iv and market_iv:
        iv_diff = abs(atm_iv - market_iv) / market_iv
        if iv_diff > 0.3:  # 30% 差異
            iv_warning = f"ATM IV ({atm_iv*100:.1f}%) 與市場 IV ({market_iv*100:.1f}%) 差異較大"
    
    return ArbitrageLevelResult(
        market_price=market_price,
        theoretical_price=theoretical_result.option_price,
        price_difference=price_diff,
        difference_percentage=diff_pct,
        iv_used=theoretical_result.volatility,
        iv_source=theoretical_result.iv_source,
        iv_warning=iv_warning
    )
```

### 5. Module 23: IV Rank 數據驗證

**修改內容**: 添加歷史數據長度驗證

```python
def calculate_iv_rank(
    self,
    current_iv: float,
    historical_iv_data: List[float]
) -> IVRankResult:
    """
    計算 IV Rank，包含數據驗證
    """
    data_days = len(historical_iv_data)
    
    # 數據質量評估
    if data_days >= 252:
        data_quality = 'sufficient'
        reliability = 'reliable'
    elif data_days >= 60:
        data_quality = 'limited'
        reliability = 'moderate'
    else:
        data_quality = 'insufficient'
        reliability = 'unreliable'
    
    # 計算 IV Rank
    iv_min = min(historical_iv_data)
    iv_max = max(historical_iv_data)
    iv_rank = (current_iv - iv_min) / (iv_max - iv_min) * 100 if iv_max > iv_min else 50
    
    return IVRankResult(
        iv_rank=iv_rank,
        data_days=data_days,
        data_quality=data_quality,
        reliability=reliability,
        warning=f"歷史數據僅 {data_days} 天，建議謹慎使用" if data_days < 252 else None
    )
```

## Data Models

### BSPricingResult 擴展

```python
@dataclass
class BSPricingResult:
    # ... 現有字段 ...
    iv_source: str = 'unknown'  # IV 來源標識
```

### ArbitrageLevelResult 擴展

```python
@dataclass
class ArbitrageLevelResult:
    market_price: float
    theoretical_price: float
    price_difference: float
    difference_percentage: float
    iv_used: float
    iv_source: str
    iv_warning: Optional[str] = None
```

### IVRankResult 擴展

```python
@dataclass
class IVRankResult:
    iv_rank: float
    data_days: int
    data_quality: str  # 'sufficient', 'limited', 'insufficient'
    reliability: str   # 'reliable', 'moderate', 'unreliable'
    warning: Optional[str] = None
```

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property Reflection

經過分析，以下屬性可以合併或簡化：
- 1.1 和 1.3 可以合併為一個 Theta 計算正確性屬性
- 2.1, 2.2, 2.3 可以合併為一個 Short Put 過濾屬性
- 3.4 是唯一可測試的 Black-Scholes 準確性屬性

### Property 1: Theta 每日轉換正確性

*For any* 有效的期權參數組合（股價、行使價、利率、時間、波動率），Module 16 返回的 Theta 值應該等於年化 Theta 除以 365。

**Validates: Requirements 1.1, 1.3**

### Property 2: Short Put 過濾完整性

*For any* Short Put 策略分析結果，所有推薦的行使價都應該滿足：
1. 行使價 < 當前股價
2. |Delta| <= 0.35
3. (當前股價 - 行使價) / 當前股價 >= 0.03

**Validates: Requirements 2.1, 2.2, 2.3**

### Property 3: ATM IV 理論價格準確性

*For any* 使用 ATM IV 計算的期權理論價格，與市場價格的偏差應該小於 15%。

**Validates: Requirements 3.4**

### Property 4: IV Rank 數據質量標記

*For any* IV Rank 計算結果，當歷史數據少於 252 天時，結果應該包含數據不足警告。

**Validates: Requirements 5.2, 5.4**

## Error Handling

### Theta 計算錯誤處理

```python
def calculate_theta(self, ...) -> float:
    try:
        theta_annual = self._calculate_theta_annual(...)
        if theta_annual is None or math.isnan(theta_annual):
            logger.warning("Theta 計算返回無效值，使用默認值 0")
            return 0.0
        return theta_annual / 365.0
    except Exception as e:
        logger.error(f"Theta 計算失敗: {e}")
        return 0.0
```

### Short Put 過濾錯誤處理

```python
def _filter_short_put(self, strike, current_price, delta) -> tuple[bool, str]:
    """
    返回: (是否通過過濾, 跳過原因)
    """
    try:
        if strike >= current_price:
            return (False, f"ITM Put: ${strike} >= ${current_price}")
        if abs(delta) > 0.35:
            return (False, f"高 Delta: {abs(delta):.2f} > 0.35")
        distance_pct = (current_price - strike) / current_price
        if distance_pct < 0.03:
            return (False, f"距離過近: {distance_pct*100:.1f}% < 3%")
        return (True, "")
    except Exception as e:
        logger.error(f"Short Put 過濾失敗: {e}")
        return (False, f"過濾錯誤: {e}")
```

## Implementation Notes

### 1. Module 17 必要變更

需要在 Module 17 中確認或新增以下方法：

```python
def extract_atm_iv_from_chain(self, option_chain: Dict, strike_price: float, 
                               option_type: str = 'call') -> Optional[float]:
    """
    從期權鏈中提取最接近 strike_price 的 IV
    
    這是 Module 15 和 Module 3 的依賴。
    如果 Module 17 已有類似方法，確認其返回格式。
    如果沒有，需要新增此方法。
    
    參數:
        option_chain: 期權鏈數據 {'calls': [...], 'puts': [...]}
        strike_price: 目標行使價
        option_type: 期權類型 ('call' 或 'put')
    
    返回:
        float: ATM IV（小數形式，如 0.30 表示 30%）
        None: 如果無法提取
    """
    pass
```

### 2. 向後兼容性保證

- Module 15 的 `atm_iv` 參數必須可選（默認 `None`）
- 如果不提供 `atm_iv`，自動回退到 `market_iv`
- 確保現有代碼無需修改即可運行
- 新增方法不應影響現有方法的簽名

```python
# ✅ 正確：保持向後兼容
def calculate_option_price_with_atm_iv(
    self,
    stock_price: float,
    strike_price: float,
    risk_free_rate: float,
    time_to_expiration: float,
    market_iv: float,
    atm_iv: Optional[float] = None,  # ← 可選參數確保向後兼容
    option_type: str = 'call'
) -> BSPricingResult:
    """
    atm_iv 是可選的，確保向後兼容性
    如果不提供 atm_iv，會自動回退到 market_iv
    """
```

### 3. Delta 符號說明

```python
# ⚠️ 重要：Put Delta 是負數！
# 例如：Put Delta = -0.22，abs(Delta) = 0.22
# 所以 abs(delta) > 0.35 意味著 Delta 絕對值 > 0.35
# 
# Short Put 過濾邏輯中使用 abs(delta) 是正確的，
# 因為我們關心的是 Delta 的絕對值大小，而非符號
```

### 4. 模組依賴關係

```
Module 16 (Greeks)     ← 獨立，無依賴
Module 22 (Optimal Strike) ← 獨立，無依賴
Module 23 (IV Rank)    ← 獨立，無依賴
Module 17 (IV Calc)    ← 需要新增 extract_atm_iv_from_chain 方法
Module 15 (BS Pricing) ← 依賴 Module 17 提供 ATM IV
Module 3 (Arbitrage)   ← 依賴 Module 15 和 Module 17
```

### 5. 推薦部署順序

```
1. Module 16 (Theta 修復) - 獨立，可先部署
2. Module 22 (Short Put 過濾) - 獨立，可先部署
3. Module 23 (IV Rank 驗證) - 獨立，可先部署
4. Module 17 (新增 ATM IV 提取方法) - 為後續模組準備
5. Module 15 (使用 ATM IV) - 依賴 Module 17
6. Module 3 (套戥水位修復) - 依賴 Module 15 和 17
```

理由：先修復獨立模組，再修復有依賴的模組，降低風險。

### 6. 集成測試場景

需要測試以下多模組協作場景：

1. **Module 17 → Module 15 集成**
   - 測試 ATM IV 正確傳遞到 BS 計算
   - 測試 ATM IV 不可用時的回退邏輯

2. **Module 17 → Module 15 → Module 3 集成**
   - 測試套戥水位使用正確的 IV 來源
   - 測試 IV 不一致警告的觸發

3. **完整報告生成**
   - 測試所有修復後的報告輸出格式
   - 驗證 IV 來源標註正確顯示

## Testing Strategy

### 雙重測試方法

本修復將採用單元測試和屬性測試相結合的方法：

- **單元測試**: 驗證特定邊界情況和錯誤處理
- **屬性測試**: 驗證計算正確性在所有有效輸入上成立

### 屬性測試框架

使用 **Hypothesis** 作為 Python 屬性測試庫。

### 測試配置

- 每個屬性測試運行最少 100 次迭代
- 每個屬性測試必須標註對應的設計文檔屬性編號

### 測試文件結構

```
tests/
├── test_module16_theta_fix.py      # Theta 單位修復測試
├── test_module22_short_put_filter.py  # Short Put 過濾測試
├── test_module15_atm_iv.py         # ATM IV 使用測試
├── test_module3_arbitrage_iv.py    # 套戥水位 IV 測試
└── test_module23_iv_rank_validation.py  # IV Rank 驗證測試
```

### 屬性測試示例

```python
from hypothesis import given, strategies as st, settings

@settings(max_examples=100)
@given(
    stock_price=st.floats(min_value=10, max_value=1000),
    strike_price=st.floats(min_value=10, max_value=1000),
    volatility=st.floats(min_value=0.05, max_value=1.0),
    time_to_expiration=st.floats(min_value=0.01, max_value=2.0),
    risk_free_rate=st.floats(min_value=0.0, max_value=0.1)
)
def test_theta_daily_conversion(stock_price, strike_price, volatility, 
                                 time_to_expiration, risk_free_rate):
    """
    **Feature: option-calculation-fixes, Property 1: Theta 每日轉換正確性**
    **Validates: Requirements 1.1, 1.3**
    """
    calc = GreeksCalculator()
    
    # 計算每日 Theta
    theta_daily = calc.calculate_theta(
        stock_price, strike_price, risk_free_rate,
        time_to_expiration, volatility
    )
    
    # 計算年化 Theta（用於驗證）
    theta_annual = calc._calculate_theta_annual(
        stock_price, strike_price, risk_free_rate,
        time_to_expiration, volatility
    )
    
    # 驗證轉換正確性
    assert abs(theta_daily - theta_annual / 365.0) < 1e-10
```
