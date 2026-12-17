# 期權 Greeks 參考與單位

本文列出本系統本地計算器的 Greeks 含義、每股單位和換算方式。數值是指定定價模型及輸入假設下的敏感度，不是獲利機率或勝率。

## 本地計算器的單位

`GreeksCalculator.calculate_all_greeks()` 的數值以一股標的和一股期權權利金為基準。用於實際合約曝險時，只有在合約乘數及交割股數已核實後，才可換算為每張合約。

| Greek | 定義 | 本地輸出單位 | 解讀 |
| --- | --- | --- | --- |
| Delta (Δ) | 期權價對正股價格的一階敏感度 | 無單位，表示每 $1 正股變動造成的每股期權價估算變化 | Call 通常為正，Put 通常為負。Delta 可作曝險描述或粗略到期 ITM 代理，不是扣除權利金後的勝率。 |
| Gamma (Γ) | Delta 對正股價格的敏感度 | 每 $1 正股變動的 Delta 變化，等價寫作 1/$ | Long vanilla options 通常為正。數值依模型、到期時間、波動率與股息而變。 |
| Theta (Θ) | 期權價對時間流逝的敏感度 | 每股期權美元／日曆日，實際/365 | 本地計算結果以 365 日基準表示。IBKR 或其他供應商的 Theta 基準若未核實，必須標成基準未確認，不能自行換算。 |
| Vega (ν) | 期權價對隱含波動率變化的敏感度 | 每股期權美元／IV 百分點 | IV 由 20% 升至 21% 是 1 個百分點。若 IV 由 0.20 表示，傳入 Vega 轉換前要將小數差乘以 100。 |
| Rho (ρ) | 期權價對無風險利率變化的敏感度 | 每股期權美元／利率百分點 | 本地模型以利率變動 0.01 計算一個百分點敏感度。 |

Delta、Gamma、Theta、Vega 和 Rho 都是每股理論價格的敏感度。乘上合約張數或合約乘數會改變部位總曝險。調整合約的交割條款不可只按標準 100 股處理。

## Black–Scholes 參考式

以下是連續股息殖利率為零的歐式 Black–Scholes 參考式。美式期權、離散現金股息、提早行使權及樹模型輸出的數值可能不同。

令 \(S\) 為正股價、\(K\) 為行使價、\(r\) 為年化連續複利利率、\(\sigma\) 為年化波動率、\(T\) 為年數，

```text
d1 = [ln(S/K) + (r + σ²/2)T] / (σ√T)
d2 = d1 - σ√T
```

並令 \(N(x)\) 為標準常態累積分佈、\(N'(x)\) 為其機率密度。

```text
Call Delta = N(d1)
Put Delta  = N(d1) - 1
Gamma      = N'(d1) / (S σ √T)
```

年化 Theta 的參考式為：

```text
Call Θannual = -S N'(d1)σ/(2√T) - rK e^(-rT) N(d2)
Put  Θannual = -S N'(d1)σ/(2√T) + rK e^(-rT) N(-d2)
```

本系統的本地日曆日 Theta 以年化值除以 365。美式樹模型的輸出另按實作中的 252 交易日年化尺度轉成 365 日曆日尺度；兩者應依 `theta_day_count_basis` 等來源欄位判讀。

```text
Vega per volatility point = S N'(d1)√T / 100

Call Rho per rate point =  K T e^(-rT)N(d2) / 100
Put  Rho per rate point = -K T e^(-rT)N(-d2) / 100
```

含連續股息殖利率 \(q\) 時，Call/Put Delta 會包含 \(e^{-qT}\)，Gamma 與 Vega 也按模型的股息調整處理。程式亦支援美式樹及離散股息輸入，該等輸出以程式實作和相應測試為準，不可只套用上面的歐式封閉式公式。

## 換算例子

假設本地 Vega 是 `0.25 USD / volatility point / share`：

- IV 由 20% 升至 21%，一股期權的局部 Vega 估算約變動 `0.25 美元`。
- IV 由 20% 升至 25%，線性估算約變動 `0.25 × 5 = 1.25 美元`，大幅變動時實際價格有非線性差異。
- 100 股標準合約的整張曝險估算需乘以已核實的合約乘數。此例不代表調整合約亦是 100 股。

若程式輸入的 IV 以小數表示，20% 是 `0.20`，21% 是 `0.21`。Vega per point 的換算是 `(0.21 - 0.20) × 100 = 1` 個波動率百分點。不得重複除以 100。

## 報告解讀

- Delta、模型 POP、觸及機率和預期損益不能互相替代。Delta 不是個人化的勝率。
- Theta 的正負方向與時間經過及部位方向有關。要比較日衰減，先確認資料來源及日數基準。
- Vega 的單位依供應商定義而異。未核實是每波動率點或每完整單位時，不可和本地 per-point 值直接比較。
- 模型輸出需連同合約身份、波動率、利率、股息、到期時間及行情品質一起解讀。

## 相關實作

- [Module 16 Greeks 計算器](../calculation_layer/module16_greeks.py)
- [Module 15 Black–Scholes 定價模型](../calculation_layer/module15_black_scholes.py)
- [Module 17 隱含波動率計算](../calculation_layer/module17_implied_volatility.py)
- [Greek 單位回歸測試](../tests/test_option_calculation_units.py)
