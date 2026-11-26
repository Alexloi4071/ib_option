# Greeks 參考文檔

## 概述

Greeks 是期權價格對各種市場參數的敏感度指標，用於風險管理和對沖策略。本文檔詳細說明每個 Greek 的定義、計算公式、單位和使用方法。

## Vega (ν)

### 定義

Vega 衡量期權價格對隱含波動率(IV)變化的敏感度。Vega 對 Call 和 Put 期權都是相同的，且總是正數。

### 單位

**美元/百分點** ($/%) 或 **美元/波動率百分點**

### 重要說明

Vega 的單位是「美元/百分點」，表示隱含波動率變化 **1 個百分點** 時，期權價格的變化金額。

**關鍵理解**：
- 「1 個百分點」是指從 20% 到 21%，或從 30% 到 31%
- **不是** 從 20% 變化 1%（即 20% × 1.01 = 20.2%）

### 解釋示例

假設 Vega = 0.25：

| 場景 | IV 變化 | 期權價格變化 | 計算 |
|------|---------|-------------|------|
| 場景 1 | 20% → 21% | +$0.25 | 0.25 × 1 = $0.25 |
| 場景 2 | 20% → 25% | +$1.25 | 0.25 × 5 = $1.25 |
| 場景 3 | 30% → 31% | +$0.25 | 0.25 × 1 = $0.25 |
| 場景 4 | 30% → 25% | -$1.25 | 0.25 × (-5) = -$1.25 |

### 計算公式

```
Vega = S × N'(d1) × √T / 100
```

其中：
- S = 股價
- N'(d1) = 標準正態分佈密度函數
- T = 到期時間（年）
- d1 = [ln(S/K) + (r + σ²/2)×T] / (σ×√T)

**注意**：公式中除以 100 是為了將結果轉換為「每百分點」的單位。

### Python 使用示例

#### 基本計算

```python
from calculation_layer.module16_greeks import GreeksCalculator

# 初始化計算器
calc = GreeksCalculator()

# 計算 Vega
vega = calc.calculate_vega(
    stock_price=100,
    strike_price=100,
    risk_free_rate=0.05,
    time_to_expiration=1.0,
    volatility=0.20  # 20% IV
)

print(f"Vega: {vega:.4f}")  # 輸出: Vega: 0.3989
```

#### 計算 IV 變化對期權價格的影響

```python
# 場景：IV 從 20% 升至 25%
current_iv = 0.20  # 20%
new_iv = 0.25      # 25%
iv_change = (new_iv - current_iv) * 100  # 5 個百分點

# 計算價格變化
price_change = vega * iv_change

print(f"IV 變化: {iv_change} 個百分點")
print(f"期權價格變化: ${price_change:.2f}")
# 輸出:
# IV 變化: 5.0 個百分點
# 期權價格變化: $1.99
```

#### 完整示例：比較不同 IV 下的期權價格

```python
from calculation_layer.module15_black_scholes import BlackScholesCalculator

bs_calc = BlackScholesCalculator()
greeks_calc = GreeksCalculator()

# 基準參數
stock_price = 100
strike_price = 100
risk_free_rate = 0.05
time_to_expiration = 1.0
base_iv = 0.20

# 計算基準價格和 Vega
base_price = bs_calc.calculate_option_price(
    stock_price=stock_price,
    strike_price=strike_price,
    risk_free_rate=risk_free_rate,
    time_to_expiration=time_to_expiration,
    volatility=base_iv,
    option_type='call'
).option_price

vega = greeks_calc.calculate_vega(
    stock_price=stock_price,
    strike_price=strike_price,
    risk_free_rate=risk_free_rate,
    time_to_expiration=time_to_expiration,
    volatility=base_iv
)

print(f"基準 IV: {base_iv*100:.0f}%")
print(f"基準期權價格: ${base_price:.2f}")
print(f"Vega: {vega:.4f}\n")

# 測試不同 IV 下的價格
test_ivs = [0.15, 0.20, 0.25, 0.30]

print("IV 變化對期權價格的影響:")
print("-" * 60)
print(f"{'IV':<8} {'實際價格':<12} {'Vega 預測':<12} {'誤差':<10}")
print("-" * 60)

for test_iv in test_ivs:
    # 實際價格
    actual_price = bs_calc.calculate_option_price(
        stock_price=stock_price,
        strike_price=strike_price,
        risk_free_rate=risk_free_rate,
        time_to_expiration=time_to_expiration,
        volatility=test_iv,
        option_type='call'
    ).option_price
    
    # Vega 預測
    iv_change = (test_iv - base_iv) * 100  # 百分點
    predicted_price = base_price + vega * iv_change
    
    # 誤差
    error = abs(actual_price - predicted_price)
    
    print(f"{test_iv*100:>5.0f}%   ${actual_price:>8.2f}    ${predicted_price:>8.2f}    ${error:>6.2f}")

print("-" * 60)
print("注意：Vega 是線性近似，對於大的 IV 變化會有誤差")
```

### 常見錯誤

#### ❌ 錯誤 1：重複除以 100

```python
# 錯誤！
iv_change = 5  # 5 個百分點
price_change = vega * iv_change / 100  # 不要再除以 100！
```

**原因**：Vega 已經是「每百分點」的值，無需再除以 100。

#### ✅ 正確方式

```python
# 正確！
iv_change = 5  # 5 個百分點
price_change = vega * iv_change
```

#### ❌ 錯誤 2：混淆百分點和百分比

```python
# 錯誤！
current_iv = 0.20  # 20%
new_iv = 0.21      # 21%
iv_change = (new_iv - current_iv)  # 0.01，這是小數形式
price_change = vega * iv_change    # 錯誤：應該乘以 1，不是 0.01
```

**原因**：Vega 的單位是「每百分點」，IV 從 20% 到 21% 是變化 1 個百分點，不是 0.01。

#### ✅ 正確方式

```python
# 正確！
current_iv = 0.20  # 20%
new_iv = 0.21      # 21%
iv_change = (new_iv - current_iv) * 100  # 1 個百分點
price_change = vega * iv_change
```

或者：

```python
# 也正確！
current_iv_pct = 20  # 20%
new_iv_pct = 21      # 21%
iv_change = new_iv_pct - current_iv_pct  # 1 個百分點
price_change = vega * iv_change
```

### Vega 的特性

1. **總是正數**：買入期權（Long Call 或 Long Put）總是做多波動率
2. **Call 和 Put 相同**：相同行使價和到期日的 Call 和 Put 有相同的 Vega
3. **ATM 最大**：平價期權（股價 = 行使價）的 Vega 最大
4. **時間效應**：長期期權的 Vega 更大（√T 項）
5. **非線性**：Vega 本身也會隨 IV 變化而變化（Vomma/Volga）

### Vega 在風險管理中的應用

#### 1. 波動率風險評估

```python
# 評估投資組合的波動率風險
portfolio_vega = sum([position.quantity * position.vega for position in portfolio])

print(f"投資組合 Vega: {portfolio_vega:.2f}")
print(f"如果 IV 上升 1 個百分點，投資組合價值變化: ${portfolio_vega:.2f}")
```

#### 2. Vega 中性對沖

```python
# 構建 Vega 中性投資組合
long_call_vega = 0.40   # Long 1 Call
short_put_vega = 0.25   # Short 1 Put

# 計算對沖比率
hedge_ratio = long_call_vega / short_put_vega
print(f"需要 Short {hedge_ratio:.2f} 個 Put 來對沖 1 個 Long Call 的 Vega")
```

#### 3. 波動率交易策略

```python
# Straddle 策略的 Vega
call_vega = 0.35
put_vega = 0.35
straddle_vega = call_vega + put_vega

print(f"Straddle Vega: {straddle_vega:.2f}")
print(f"這是一個做多波動率的策略")
```

### 單元測試示例

```python
import pytest
from calculation_layer.module16_greeks import GreeksCalculator
from calculation_layer.module15_black_scholes import BlackScholesCalculator

def test_vega_unit():
    """測試 Vega 單位正確性"""
    greeks_calc = GreeksCalculator()
    bs_calc = BlackScholesCalculator()
    
    # 基準參數
    stock_price = 100
    strike_price = 100
    risk_free_rate = 0.05
    time_to_expiration = 1.0
    base_iv = 0.20
    
    # 計算 Vega
    vega = greeks_calc.calculate_vega(
        stock_price=stock_price,
        strike_price=strike_price,
        risk_free_rate=risk_free_rate,
        time_to_expiration=time_to_expiration,
        volatility=base_iv
    )
    
    # 計算基準價格
    base_price = bs_calc.calculate_option_price(
        stock_price=stock_price,
        strike_price=strike_price,
        risk_free_rate=risk_free_rate,
        time_to_expiration=time_to_expiration,
        volatility=base_iv,
        option_type='call'
    ).option_price
    
    # 計算 IV 變化 1 個百分點後的價格
    new_iv = 0.21  # 21%
    new_price = bs_calc.calculate_option_price(
        stock_price=stock_price,
        strike_price=strike_price,
        risk_free_rate=risk_free_rate,
        time_to_expiration=time_to_expiration,
        volatility=new_iv,
        option_type='call'
    ).option_price
    
    # 實際價格變化
    actual_change = new_price - base_price
    
    # Vega 預測的價格變化（IV 變化 1 個百分點）
    expected_change = vega * 1
    
    # 驗證誤差在 1% 以內
    error_pct = abs(actual_change - expected_change) / abs(expected_change)
    assert error_pct < 0.01, f"Vega 計算誤差過大: {error_pct*100:.2f}%"
    
    print(f"✓ Vega 單位測試通過")
    print(f"  Vega: {vega:.4f}")
    print(f"  實際價格變化: ${actual_change:.4f}")
    print(f"  Vega 預測: ${expected_change:.4f}")
    print(f"  誤差: {error_pct*100:.4f}%")

def test_vega_symmetry():
    """測試 Call 和 Put 的 Vega 相同"""
    calc = GreeksCalculator()
    
    # 計算 Call Vega
    call_result = calc.calculate_all_greeks(
        stock_price=100,
        strike_price=100,
        risk_free_rate=0.05,
        time_to_expiration=1.0,
        volatility=0.20,
        option_type='call'
    )
    
    # 計算 Put Vega
    put_result = calc.calculate_all_greeks(
        stock_price=100,
        strike_price=100,
        risk_free_rate=0.05,
        time_to_expiration=1.0,
        volatility=0.20,
        option_type='put'
    )
    
    # 驗證 Vega 相同
    assert abs(call_result.vega - put_result.vega) < 1e-6, \
        f"Call 和 Put 的 Vega 應該相同"
    
    print(f"✓ Vega 對稱性測試通過")
    print(f"  Call Vega: {call_result.vega:.6f}")
    print(f"  Put Vega: {put_result.vega:.6f}")
```

---

## Delta (Δ)

### 定義

Delta 衡量期權價格對股價變化的敏感度。

### 單位

**無單位** 或 **美元/美元**

### 公式

```
Call Delta: Δ = N(d1)
Put Delta:  Δ = N(d1) - 1
```

### 範圍

- Call Delta: 0 到 1
- Put Delta: -1 到 0

### 解釋

- Delta = 0.5 表示股價上漲 $1，期權價格上漲 $0.50
- ATM 期權的 Delta 約為 ±0.5
- ITM 期權的 Delta 接近 ±1
- OTM 期權的 Delta 接近 0

---

## Gamma (Γ)

### 定義

Gamma 衡量 Delta 對股價變化的敏感度（Delta 的變化率）。

### 單位

**1/美元**

### 公式

```
Γ = N'(d1) / (S × σ × √T)
```

### 特性

- Gamma 總是正數
- ATM 期權的 Gamma 最大
- Gamma 衡量對沖組合的穩定性

---

## Theta (Θ)

### 定義

Theta 衡量期權價格對時間流逝的敏感度（時間衰減）。

### 單位

**美元/天**

### 公式

```
Call: Θ = -[S×N'(d1)×σ / (2×√T)] - r×K×e^(-r×T)×N(d2)
Put:  Θ = -[S×N'(d1)×σ / (2×√T)] + r×K×e^(-r×T)×N(-d2)
```

### 特性

- Theta 通常為負（時間衰減）
- ATM 期權的 Theta 最大（絕對值）
- 接近到期時，Theta 加速

---

## Rho (ρ)

### 定義

Rho 衡量期權價格對利率變化的敏感度。

### 單位

**美元/百分點**

### 公式

```
Call: ρ = K×T×e^(-r×T)×N(d2)
Put:  ρ = -K×T×e^(-r×T)×N(-d2)
```

### 特性

- Call Rho 為正，Put Rho 為負
- 長期期權的 Rho 更大
- 在低利率環境下，Rho 的影響較小

---

## 參考文獻

1. Hull, J. C. (2018). *Options, Futures, and Other Derivatives* (10th ed.). Pearson.
2. Natenberg, S. (1994). *Option Volatility and Pricing*. McGraw-Hill.
3. Black, F., & Scholes, M. (1973). The Pricing of Options and Corporate Liabilities. *Journal of Political Economy*, 81(3), 637-654.

---

## 相關文檔

- [Module 16: Greeks 計算器源代碼](../calculation_layer/module16_greeks.py)
- [Module 15: Black-Scholes 定價模型](../calculation_layer/module15_black_scholes.py)
- [Module 17: 隱含波動率計算](../calculation_layer/module17_implied_volatility.py)

---

**文檔版本**: 1.0  
**創建日期**: 2026-01-21  
**最後更新**: 2026-01-21  
**作者**: Kiro AI
