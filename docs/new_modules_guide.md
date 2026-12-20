> **Historical / Superseded (H-16, 2026-12-20)**: This historical guide predates the G-01..G-30 and H-01..H-18 hardening follow-ups. Verify current module contracts in source and `output/verify/followup/`.

# 新模塊使用指南

**版本**: 2.0  
**更新日期**: 2025-11-17

本指南介紹期權交易系統新增的 5 個計算模塊（Module 15-19）的使用方法。

---

## 目錄

1. [概述](#概述)
2. [Module 15: Black-Scholes 期權定價](#module-15-black-scholes-期權定價)
3. [Module 16: Greeks 計算](#module-16-greeks-計算)
4. [Module 17: 隱含波動率計算](#module-17-隱含波動率計算)
5. [Module 18: 歷史波動率計算](#module-18-歷史波動率計算)
6. [Module 19: Put-Call Parity 驗證](#module-19-put-call-parity-驗證)
7. [降級策略說明](#降級策略說明)
8. [常見問題](#常見問題)

---

## 概述

### 新增功能

系統新增了 5 個自主計算模塊，提供以下功能：

- ✅ **期權理論定價**：使用 Black-Scholes 模型計算期權理論價值
- ✅ **風險指標計算**：計算 Delta, Gamma, Theta, Vega, Rho 等 Greeks
- ✅ **隱含波動率反推**：從市場價格反推隱含波動率
- ✅ **歷史波動率分析**：計算歷史波動率並與 IV 比較
- ✅ **套利機會識別**：驗證 Put-Call Parity 並識別套利機會

### 降級策略

系統採用 4 級降級策略，確保數據可用性：

```
1. IBKR API（主要數據源）
   ↓ 失敗
2. Yahoo Finance V2（備用數據源）
   ↓ 失敗
3. 自主計算（Module 15-19）✨ 新增
   ↓ 失敗
4. 默認值（最後手段）
```

---

## Module 15: Black-Scholes 期權定價

### 功能說明

使用 Black-Scholes-Merton 模型計算 Call 和 Put 期權的理論價值。

### 使用方法

```python
from calculation_layer.module15_black_scholes import BlackScholesCalculator

# 創建計算器
bs_calc = BlackScholesCalculator()

# 計算 Call 期權價格
result = bs_calc.calculate_option_price(
    stock_price=100.0,        # 當前股價
    strike_price=100.0,       # 行使價
    risk_free_rate=0.05,      # 無風險利率（5%）
    time_to_expiration=1.0,   # 到期時間（1年）
    volatility=0.25,          # 波動率（25%）
    option_type='call'        # 期權類型：'call' 或 'put'
)

# 查看結果
print(f"期權價格: ${result.option_price:.2f}")
print(f"d1: {result.d1:.4f}")
print(f"d2: {result.d2:.4f}")

# 轉換為字典
result_dict = result.to_dict()
```

### 參數說明

| 參數 | 類型 | 說明 | 範圍 |
|------|------|------|------|
| `stock_price` | float | 當前股價 | > 0 |
| `strike_price` | float | 行使價 | > 0 |
| `risk_free_rate` | float | 無風險利率（年化） | 0-1（小數形式） |
| `time_to_expiration` | float | 到期時間（年） | > 0 |
| `volatility` | float | 波動率（年化） | 0.01-5.0 |
| `option_type` | str | 期權類型 | 'call' 或 'put' |

### 返回值

`BSPricingResult` 對象，包含：
- `option_price`: 期權理論價格
- `d1`, `d2`: BS 模型參數
- 所有輸入參數
- `calculation_date`: 計算日期

### 常見錯誤

```python
# ❌ 錯誤：負數股價
bs_calc.calculate_option_price(stock_price=-100, ...)  # ValueError

# ❌ 錯誤：波動率超出範圍
bs_calc.calculate_option_price(volatility=10.0, ...)   # ValueError

# ✅ 正確：使用小數形式
bs_calc.calculate_option_price(
    risk_free_rate=0.05,  # 5%
    volatility=0.25       # 25%
)
```

---

## Module 16: Greeks 計算

### 功能說明

計算期權的風險指標（Greeks），包括 Delta, Gamma, Theta, Vega, Rho。

### 使用方法

```python
from calculation_layer.module16_greeks import GreeksCalculator

# 創建計算器
greeks_calc = GreeksCalculator()

# 計算所有 Greeks
result = greeks_calc.calculate_all_greeks(
    stock_price=100.0,
    strike_price=100.0,
    risk_free_rate=0.05,
    time_to_expiration=1.0,
    volatility=0.25,
    option_type='call'
)

# 查看結果
print(f"Delta: {result.delta:.4f}")
print(f"Gamma: {result.gamma:.6f}")
print(f"Theta: {result.theta:.4f}")
print(f"Vega: {result.vega:.4f}")
print(f"Rho: {result.rho:.4f}")

# 也可以單獨計算某個 Greek
delta = greeks_calc.calculate_delta(
    stock_price=100.0,
    strike_price=100.0,
    risk_free_rate=0.05,
    time_to_expiration=1.0,
    volatility=0.25,
    option_type='call'
)
```

### Greeks 說明

| Greek | 含義 | Call 範圍 | Put 範圍 |
|-------|------|-----------|----------|
| **Delta** | 股價變化敏感度 | 0 到 1 | -1 到 0 |
| **Gamma** | Delta 變化率 | > 0 | > 0 |
| **Theta** | 時間衰減 | 通常 < 0 | 通常 < 0 |
| **Vega** | 波動率敏感度 | > 0 | > 0 |
| **Rho** | 利率敏感度 | > 0 | < 0 |

### 實際應用

```python
# 對沖比率計算
delta = greeks_calc.calculate_delta(...)
hedge_shares = -delta * 100  # 對沖 100 張期權合約

# 風險評估
gamma = greeks_calc.calculate_gamma(...)
if gamma > 0.05:
    print("高 Gamma 風險，需要頻繁調整對沖")

# 時間價值衰減
theta = greeks_calc.calculate_theta(...)
daily_decay = theta / 365  # 每日時間價值衰減
```

---

## Module 17: 隱含波動率計算

### 功能說明

從期權市場價格反推隱含波動率（IV），使用 Newton-Raphson 迭代法。

### 使用方法

```python
from calculation_layer.module17_implied_volatility import ImpliedVolatilityCalculator

# 創建計算器
iv_calc = ImpliedVolatilityCalculator()

# 從市場價格反推 IV
result = iv_calc.calculate_implied_volatility(
    market_price=10.45,       # 市場期權價格
    stock_price=100.0,
    strike_price=100.0,
    risk_free_rate=0.05,
    time_to_expiration=1.0,
    option_type='call'
)

# 查看結果
print(f"隱含波動率: {result.implied_volatility_percent:.2f}%")
print(f"收斂: {result.converged}")
print(f"迭代次數: {result.iterations}")
print(f"價格差異: ${result.price_difference:.4f}")
```

### 參數說明

| 參數 | 類型 | 說明 |
|------|------|------|
| `market_price` | float | 市場期權價格 |
| `initial_guess` | float | 初始波動率猜測（可選，默認自動計算） |
| 其他參數 | | 與 BS 模型相同 |

### 收斂性

- **正常情況**：4-6 次迭代收斂
- **最大迭代**：100 次
- **容差**：價格差異 < $0.0001

### 常見問題

```python
# 問題：IV 未收斂
if not result.converged:
    print(f"警告：IV 計算未收斂")
    print(f"最終 IV: {result.implied_volatility_percent:.2f}%")
    print(f"價格差異: ${result.price_difference:.4f}")
    # 可能原因：
    # 1. 市場價格異常
    # 2. 期權深度 ITM 或 OTM
    # 3. 到期時間太短

# 解決方案：提供更好的初始猜測
result = iv_calc.calculate_implied_volatility(
    market_price=10.45,
    initial_guess=0.30,  # 提供初始猜測
    ...
)
```

---

## Module 18: 歷史波動率計算

### 功能說明

計算歷史波動率（HV）並與隱含波動率（IV）比較，識別期權是否被高估或低估。

### 使用方法

```python
from calculation_layer.module18_historical_volatility import HistoricalVolatilityCalculator
import pandas as pd

# 創建計算器
hv_calc = HistoricalVolatilityCalculator()

# 準備價格數據（pandas Series）
price_series = pd.Series([100, 102, 101, 103, ...])

# 計算 30 天歷史波動率
hv_result = hv_calc.calculate_hv(price_series, window=30)
print(f"歷史波動率: {hv_result.historical_volatility_percent:.2f}%")

# 計算多個窗口期
results = hv_calc.calculate_multiple_windows(
    price_series,
    windows=[10, 20, 30]
)
for window, result in results.items():
    print(f"{window}天 HV: {result.historical_volatility_percent:.2f}%")

# IV/HV 比率分析
ratio_result = hv_calc.calculate_iv_hv_ratio(
    implied_volatility=0.30,      # 30% IV
    historical_volatility=0.25    # 25% HV
)
print(f"IV/HV 比率: {ratio_result.iv_hv_ratio:.2f}")
print(f"評估: {ratio_result.assessment}")
print(f"建議: {ratio_result.recommendation}")
```

### IV/HV 比率判斷

| 比率 | 評估 | 建議 |
|------|------|------|
| > 1.2 | IV 高估 | 考慮賣出期權策略 |
| 0.8-1.2 | 合理範圍 | 正常交易 |
| < 0.8 | IV 低估 | 考慮買入期權策略 |

### 實際應用

```python
# 完整的 IV/HV 分析流程
# 1. 獲取歷史價格
price_series = get_historical_prices('AAPL', days=60)

# 2. 計算 HV
hv_result = hv_calc.calculate_hv(price_series, window=30)

# 3. 獲取 IV（從市場或計算）
iv = 0.30  # 從期權鏈獲取

# 4. 比較分析
ratio_result = hv_calc.calculate_iv_hv_ratio(iv, hv_result.historical_volatility)

# 5. 交易決策
if ratio_result.assessment == "IV 高估":
    print("策略：賣出跨式或寬跨式")
elif ratio_result.assessment == "IV 低估":
    print("策略：買入跨式或寬跨式")
```

---

## Module 19: Put-Call Parity 驗證

### 功能說明

驗證 Put-Call Parity 關係，識別套利機會。

### 使用方法

```python
from calculation_layer.module19_put_call_parity import PutCallParityValidator

# 創建驗證器
parity_validator = PutCallParityValidator()

# 驗證市場價格
result = parity_validator.validate_parity(
    call_price=10.45,         # Call 市場價格
    put_price=5.57,           # Put 市場價格
    stock_price=100.0,
    strike_price=100.0,
    risk_free_rate=0.05,
    time_to_expiration=1.0,
    transaction_cost=0.10     # 交易成本（可選）
)

# 查看結果
print(f"理論差異: ${result.theoretical_difference:.2f}")
print(f"實際差異: ${result.actual_difference:.2f}")
print(f"偏離: ${result.deviation:.2f}")
print(f"套利機會: {result.arbitrage_opportunity}")

if result.arbitrage_opportunity:
    print(f"理論利潤: ${result.theoretical_profit:.2f}")
    print(f"策略: {result.strategy}")

# 使用 BS 理論價格驗證
result = parity_validator.validate_with_theoretical_prices(
    stock_price=100.0,
    strike_price=100.0,
    risk_free_rate=0.05,
    time_to_expiration=1.0,
    volatility=0.25
)
```

### Put-Call Parity 公式

```
C - P = S - K×e^(-r×T)

其中:
C = Call 價格
P = Put 價格
S = 股價
K = 行使價
r = 無風險利率
T = 到期時間
```

### 套利策略

**當 Call 高估時**（C - P > S - K×e^(-r×T)）：
1. 沽出 Call
2. 買入 Put
3. 買入股票
4. 借入 K×e^(-r×T)

**當 Put 高估時**（C - P < S - K×e^(-r×T)）：
1. 買入 Call
2. 沽出 Put
3. 沽空股票
4. 投資 K×e^(-r×T)

---

## 降級策略說明

### 工作原理

系統採用智能降級策略，確保數據始終可用：

```
┌─────────────────────────────────────────┐
│ 1. 嘗試 IBKR API                        │
│    ↓ 失敗                               │
│ 2. 嘗試 Yahoo Finance V2                │
│    ↓ 失敗                               │
│ 3. 使用自主計算（Module 15-19）✨      │
│    ↓ 失敗                               │
│ 4. 使用默認值                           │
└─────────────────────────────────────────┘
```

### 自主計算觸發條件

當以下情況發生時，系統自動使用自主計算：

1. **IBKR API 不可用**
   - 連接失敗
   - 認證失敗
   - 數據不完整

2. **Yahoo Finance V2 不可用**
   - API 限流
   - 數據缺失
   - 服務中斷

### 查看 API 狀態

```python
from data_layer.data_fetcher import DataFetcher

# 創建 DataFetcher
fetcher = DataFetcher(use_ibkr=False)

# 獲取 API 狀態報告
report = fetcher.get_api_status_report()

print(f"API 失敗次數: {report['api_failures']}")
print(f"降級使用次數: {report['fallback_used']}")
print(f"自主計算次數: {report['statistics']['self_calculated_count']}")
print(f"自主計算百分比: {report['statistics']['self_calculated_percentage']:.2f}%")

# 查看自主計算可用性
self_calc = report['self_calculation_available']
print(f"BS 計算器: {self_calc['bs_calculator']}")
print(f"Greeks 計算器: {self_calc['greeks_calculator']}")
print(f"IV 計算器: {self_calc['iv_calculator']}")
```

### 自主計算準確性

自主計算模塊經過嚴格測試，準確性如下：

| 模塊 | 準確性 | 測試數 |
|------|--------|--------|
| BS 定價 | 100% | 30 |
| Greeks | 100% | 25 |
| IV 計算 | 100% | 14 |
| HV 計算 | 100% | 8 |
| Parity | 100% | 6 |

---

## 常見問題

### Q1: 如何選擇合適的波動率？

**A**: 取決於用途：
- **定價**：使用隱含波動率（IV）
- **風險管理**：使用歷史波動率（HV）
- **交易決策**：比較 IV 和 HV

```python
# 獲取 IV
iv_result = iv_calc.calculate_implied_volatility(market_price, ...)
iv = iv_result.implied_volatility

# 獲取 HV
hv_result = hv_calc.calculate_hv(price_series, window=30)
hv = hv_result.historical_volatility

# 比較
if iv > hv * 1.2:
    print("IV 高估，考慮賣出期權")
```

### Q2: Greeks 如何用於風險管理？

**A**: 不同 Greeks 管理不同風險：

```python
# Delta 對沖（方向性風險）
delta = greeks_calc.calculate_delta(...)
hedge_shares = -delta * contracts * 100

# Gamma 監控（Delta 穩定性）
gamma = greeks_calc.calculate_gamma(...)
if gamma > threshold:
    print("需要頻繁調整對沖")

# Vega 管理（波動率風險）
vega = greeks_calc.calculate_vega(...)
vol_risk = vega * 0.01  # 波動率變化 1% 的影響
```

### Q3: IV 計算不收斂怎麼辦？

**A**: 嘗試以下方法：

1. **提供更好的初始猜測**
```python
result = iv_calc.calculate_implied_volatility(
    market_price=price,
    initial_guess=0.25,  # 基於經驗的猜測
    ...
)
```

2. **檢查輸入數據**
```python
# 確保價格合理
if market_price < intrinsic_value:
    print("警告：市場價格低於內在價值")

# 確保到期時間充足
if time_to_expiration < 0.01:  # < 3.65 天
    print("警告：到期時間太短")
```

3. **使用歷史波動率作為替代**
```python
if not iv_result.converged:
    hv_result = hv_calc.calculate_hv(price_series)
    volatility = hv_result.historical_volatility
```

### Q4: 如何驗證計算結果？

**A**: 使用 Put-Call Parity 驗證：

```python
# 1. 計算 Call 和 Put 價格
call_price = bs_calc.calculate_option_price(..., option_type='call')
put_price = bs_calc.calculate_option_price(..., option_type='put')

# 2. 驗證 Parity
parity_result = parity_validator.validate_parity(
    call_price.option_price,
    put_price.option_price,
    ...
)

# 3. 檢查偏離
if abs(parity_result.deviation) < 0.01:
    print("✓ 計算結果符合理論")
else:
    print("✗ 可能存在計算錯誤")
```

### Q5: 系統性能如何？

**A**: 性能指標：

| 操作 | 平均時間 | 備註 |
|------|----------|------|
| BS 定價 | < 10ms | 含日誌 |
| Greeks 計算 | < 15ms | 含日誌 |
| IV 反推 | < 50ms | 4-6 次迭代 |
| HV 計算 | < 5ms | 30 天窗口 |
| Parity 驗證 | < 5ms | - |

**優化建議**：
- 生產環境設置日誌級別為 WARNING
- 批量計算時重用計算器實例
- 緩存常用參數的計算結果

### Q6: 如何處理極端情況？

**A**: 系統內建驗證：

```python
# 自動處理極端輸入
try:
    result = bs_calc.calculate_option_price(
        volatility=10.0  # 1000% 波動率
    )
except ValueError as e:
    print(f"輸入驗證失敗: {e}")

# 邊界條件自動處理
result = bs_calc.calculate_option_price(
    time_to_expiration=0.0001  # 接近到期
)
# 自動使用數值穩定的計算方法
```

---

## 完整示例

### 示例 1: 完整的期權分析流程

```python
from data_layer.data_fetcher import DataFetcher
from calculation_layer.module15_black_scholes import BlackScholesCalculator
from calculation_layer.module16_greeks import GreeksCalculator
from calculation_layer.module17_implied_volatility import ImpliedVolatilityCalculator
from calculation_layer.module18_historical_volatility import HistoricalVolatilityCalculator

# 初始化
fetcher = DataFetcher(use_ibkr=False)
bs_calc = BlackScholesCalculator()
greeks_calc = GreeksCalculator()
iv_calc = ImpliedVolatilityCalculator()
hv_calc = HistoricalVolatilityCalculator()

# 1. 獲取市場數據
ticker = 'AAPL'
stock_info = fetcher.get_stock_info(ticker)
stock_price = stock_info['current_price']

# 2. 獲取期權鏈
option_chain = fetcher.get_option_chain(ticker, '2025-12-19')
atm_call = option_chain['calls'].iloc[0]

# 3. 計算理論價格
theoretical_price = bs_calc.calculate_option_price(
    stock_price=stock_price,
    strike_price=atm_call['strike'],
    risk_free_rate=0.05,
    time_to_expiration=1.0,
    volatility=0.25,
    option_type='call'
)

# 4. 計算 Greeks
greeks = greeks_calc.calculate_all_greeks(
    stock_price=stock_price,
    strike_price=atm_call['strike'],
    risk_free_rate=0.05,
    time_to_expiration=1.0,
    volatility=0.25,
    option_type='call'
)

# 5. 反推 IV
iv_result = iv_calc.calculate_implied_volatility(
    market_price=atm_call['lastPrice'],
    stock_price=stock_price,
    strike_price=atm_call['strike'],
    risk_free_rate=0.05,
    time_to_expiration=1.0,
    option_type='call'
)

# 6. 計算 HV
historical_data = fetcher.get_historical_data(ticker, days=60)
hv_result = hv_calc.calculate_hv(historical_data['Close'], window=30)

# 7. IV/HV 比較
ratio_result = hv_calc.calculate_iv_hv_ratio(
    iv_result.implied_volatility,
    hv_result.historical_volatility
)

# 8. 生成報告
print(f"""
期權分析報告 - {ticker}
{'='*50}
股價: ${stock_price:.2f}
行使價: ${atm_call['strike']:.2f}

理論價格: ${theoretical_price.option_price:.2f}
市場價格: ${atm_call['lastPrice']:.2f}
價差: ${atm_call['lastPrice'] - theoretical_price.option_price:.2f}

Greeks:
  Delta: {greeks.delta:.4f}
  Gamma: {greeks.gamma:.6f}
  Theta: {greeks.theta:.4f}
  Vega: {greeks.vega:.4f}
  Rho: {greeks.rho:.4f}

波動率分析:
  隱含波動率: {iv_result.implied_volatility_percent:.2f}%
  歷史波動率: {hv_result.historical_volatility_percent:.2f}%
  IV/HV 比率: {ratio_result.iv_hv_ratio:.2f}
  評估: {ratio_result.assessment}
  建議: {ratio_result.recommendation}
""")
```

### 示例 2: 套利機會掃描

```python
from calculation_layer.module19_put_call_parity import PutCallParityValidator

parity_validator = PutCallParityValidator()

# 掃描期權鏈尋找套利機會
option_chain = fetcher.get_option_chain('AAPL', '2025-12-19')
stock_price = fetcher.get_stock_info('AAPL')['current_price']

arbitrage_opportunities = []

for i in range(len(option_chain['calls'])):
    call = option_chain['calls'].iloc[i]
    put = option_chain['puts'].iloc[i]
    
    if call['strike'] != put['strike']:
        continue
    
    result = parity_validator.validate_parity(
        call_price=call['lastPrice'],
        put_price=put['lastPrice'],
        stock_price=stock_price,
        strike_price=call['strike'],
        risk_free_rate=0.05,
        time_to_expiration=1.0,
        transaction_cost=0.10
    )
    
    if result.arbitrage_opportunity:
        arbitrage_opportunities.append({
            'strike': call['strike'],
            'profit': result.theoretical_profit,
            'strategy': result.strategy
        })

# 顯示套利機會
if arbitrage_opportunities:
    print("發現套利機會:")
    for opp in arbitrage_opportunities:
        print(f"  行使價 ${opp['strike']}: 利潤 ${opp['profit']:.2f}")
        print(f"  策略: {opp['strategy']}")
else:
    print("未發現套利機會")
```

---

## 技術支持

如有問題或建議，請聯繫開發團隊或查看：
- 📖 [API 文檔](../README.md)
- 🐛 [問題追蹤](https://github.com/your-repo/issues)
- 📧 [技術支持](mailto:support@example.com)

---

**文檔版本**: 2.0  
**最後更新**: 2025-11-17
