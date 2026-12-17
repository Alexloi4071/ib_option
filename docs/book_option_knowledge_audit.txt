# Book 期權知識審計與系統升級對照

## 1. 目的

這份文件的用途有三個：

1. 把 `D:\option_trading_system\book` 內現有書籍與 OCR/Markdown 資料整理成可用的知識資產。
2. 把書本中的期權教學內容、核心計算方法、交易邏輯，對照到目前系統的實作位置。
3. 找出現時系統仍未吸收、但對美股期權分析有實際價值的邏輯，形成升級清單。

---

## 2. 先講結論

### 2.1 現時系統哪些地方已經站得住

- 美式 / 歐式期權並不是完全沒處理。`main.py`、`american_option_pricer.py`、`module16_greeks.py` 已經有美式期權支持。
- `module19_put_call_parity` / `main.py` 已經知道美式期權不能硬套歐式 parity 等式。
- `module22_optimal_strike.py` 和 `strategy_recommendation.py` 有明確 heuristic 痕跡，沒有假裝自己是嚴格封閉解。
- 報告目前最大的問題，更多是「解釋與呈現層混淆」，不是底層每條公式都不可信。

### 2.2 現時系統最值得優先補強的位置

- `module18_historical_volatility.py` 之前主要是單一 close-to-close HV。
- 這對一般看方向可以用，但對期權定價與 IV/HV 相對估值仍然偏粗。
- 參考 Sinclair、Passarelli、Cox-Ross-Rubinstein、Hilpisch 這批書，第一個最穩妥的升級就是加入多種 realized volatility estimator。

### 2.3 這次已落地的升級

- `module18_historical_volatility.py`
  - 新增多估算器 realized volatility:
    - `close_to_close`
    - `parkinson`
    - `garman_klass`
    - `rogers_satchell`
    - `yang_zhang`
- `main.py`
  - Module 18 改為直接吃 OHLC 歷史資料，不再只傳 `Close`。
- `output_layer/report_generator.py`
  - 報告與 structured output 新增多估算器輸出。
- `tests/test_module18_realized_volatility.py`
  - 新增最小測試覆蓋。

這代表系統已由「單一 HV」升級到「同時保留原本 HV 主流程，又能平行顯示多種 realized vol」。

---

## 3. 香港書本到美股系統的映射原則

這個專案原基礎來自金曹兩期書，但金曹偏香港市場，系統目標是美國市場，兩者不能直接照搬。

### 3.1 必須明確分開的市場結構差異

- 香港指數期權：
  - 多為歐式
  - 現金結算
  - 只能到期行使
- 香港股票期權：
  - 美式
  - 可提前行使
  - 實物交收
- 美國股票期權：
  - 大多為美式
  - 提前行使與 assignment 風險真實存在
  - 除息前深價內 Call 的提前行使風險特別重要
- 美國指數期權：
  - 很多是歐式 / 現金結算
  - 與美股單名股票期權不能混為一談

### 3.2 這代表系統設計上要做的事

- 書本的「方向判斷、倉位管理、IV/HV、Delta/Theta/Vega、Short Put/Long Call 邏輯」可以吸收。
- 書本的「行使方式、結算方式、流動性習慣、交易時間、保證金習慣」必須美股化。
- 報告裡必須把以下三件事拆開，不可混寫：
  - 方向 thesis
  - strike selection 邏輯
  - 期權結構 / 風險管理邏輯

---

## 4. 資料品質審計

## 4.1 可直接利用的來源

- `book/Qi Quan Zhi Sheng(1).md`
- `book/Qi Quan Zhi Sheng(2).md`
- `book/Qi Quan Zhi Sheng2(1).md`
- `book/Qi Quan Zhi Sheng2(2).md`
- `book/Volatility_Trading_Website-Wiley_2013/text.md`
- `book/Trading_Options_Greeks_-_Dan_Passarelli/text.md`
- `book/Positional_Option_Trading_An_Advanced_Guide_-_Euan_Sinclair/text.md`
- `book/Option_Pricing_-_A_Simplified_Approach/text.md`
- `book/Python_for_Finance_Mastering_Data-Driven_Finance_-_Yves_Hilpisch/text.md`
- `book/Advances_in_Financial_Machine_Learning_-_Marcos_Lopez_de_Prado/text.md`

## 4.2 有明顯資料品質問題的來源

### `book/Options_as_a_Strategic_Investment_-_Lawrence_G_McMillan`

- `manifest.json` 正常。
- `text.md` 幾乎是空白分隔，無法作內容級審計。
- 結論：
  - 這個資料夾目前只能作「書名級別」參考。
  - 如果要真吸收 McMillan 的 assignment / strategy taxonomy，必須重新抽取 PDF。

### `book/Option_Volatility_n_Pricing_-_Sheldon_Natenberg`

- `manifest.json` 顯示來源 PDF 是 Natenberg。
- 但 `text.md` 內容實際讀到的是 Jay Kaeppel《The Option Trader's Guide to Probability, Volatility, and Timing》。
- 結論：
  - 這個資料夾存在「資料夾名 / manifest / 內文」錯配。
  - 之後做 skill 或知識庫前，必須先修正來源映射。

### 金曹 OCR Markdown

- 可用，但有 OCR 噪音、亂碼、頁面結構不整齊。
- 優點：
  - 關鍵策略段落仍然可辨識。
  - Black-Scholes、Delta、Long Call、Short Put、roll/repair 等核心內容可抓到。
- 缺點：
  - 不能直接拿來當機械化規則來源。
  - 適合先人工整理成二級知識文件，再做 skill。

---

## 5. 每本書 / 每個資料來源的知識整理

## 5.1 金曹第一期

### 對應來源

- `book/Qi Quan Zhi Sheng(1).md`
- `book/Qi Quan Zhi Sheng(2).md`

### 核心教學內容

- 期權四個基本方向：
  - Long Call
  - Short Call
  - Long Put
  - Short Put
- 打和價計算
- 價內 / 平價 / 價外的基本分類
- 時間值與內在值
- Black-Scholes 基礎
- Delta / Theta / Vega 的直觀用途
- 以 IV / 預期波幅推估合理波動範圍
- 香港指數期權 vs 股票期權的行使差異

### 核心公式 / 方法

- Long Call 打和價 = 行使價 + 期權金 + 成本
- Long Put 打和價 = 行使價 - 期權金 - 成本
- Short Call 打和價 = 行使價 + 收到期權金 - 成本
- Short Put 打和價 = 行使價 - 收到期權金 + 成本調整
- Black-Scholes `d1/d2`
- Delta 作為期權對標的價格變動的敏感度
- 時間值接近到期快速流失

### 對系統最有用的交易邏輯

- 新手邏輯是先理解 Long Call，再理解 Short Put。
- 不要把方向判斷和 strike 選擇混為一談。
- Long Call 適合在趨勢剛確認、但風險溢價未完全擴張時切入。
- 短期內大升大跌與 IV 拉升 / 收縮要一起看。

### 現時系統已覆蓋的部分

- `module15_black_scholes.py`
- `module16_greeks.py`
- `module19_put_call_parity.py`
- `module26_long_option_analysis.py`
- `strategy_recommendation.py`

### 仍未充分吸收的部分

- 報告層未把「方向」「strike」「策略結構」清楚分開。
- Long Call / Short Put 在不同預期與不同 moneyness 下的解釋仍不夠清楚。
- 期權教學語義與系統數值輸出之間缺少一層「可解釋映射」。

---

## 5.2 金曹第二期

### 對應來源

- `book/Qi Quan Zhi Sheng2(1).md`
- `book/Qi Quan Zhi Sheng2(2).md`

### 核心教學內容

- 股票期權 case study
- Short Put 作為低位收貨工具
- Long Call 作為高彈性補倉 / 低資本槓桿工具
- 合成正股長倉：
  - `Short Put + Long Call`
- repair / adjustment
- roll down / roll up / roll out
- 監察式交易框架
- 利用 IV、歷史波幅、持倉異動、大戶部署判斷入場時機

### 核心公式 / 方法

- 以合理估值區間決定 Short Put 接貨價
- 以 IV 約等於一季標準差區間，推算可能回調幅度
- 以 Delta 約 0.5 的貼價 Long Call 模擬正股彈性
- adjustment 邏輯：
  - Short Put 壓力大時可 roll down / roll out
  - Short Call 壓力大時可 roll up / roll out

### 對系統最有用的交易邏輯

- 股票長線看好時，不一定直接買股，亦可：
  - 價外 Short Put 等接貨
  - 貼價 / 微價內 Long Call 博較高資本效率
- Short Put 不是純收息工具，而是「條件式接貨」。
- Long Call 不是單純看方向，還要看時間值與回升速度是否匹配。
- 調整與 repair 不是事後補救，而是建倉前就應有預案。

### 現時系統已覆蓋的部分

- `module22_optimal_strike.py`
- `module26_long_option_analysis.py`
- `module29_short_option_analysis.py`
- `module30_unusual_activity.py`
- `module31_advanced_metrics.py`
- `module32_complex_strategies.py`

### 仍未充分吸收的部分

- 尚未把「repair / roll 決策」做成明確模組。
- 尚未把 assignment 風險納入 Short Call / Short Put 評分。
- 尚未建立 Long Call vs Short Put vs Buy Stock 的三分法比較器。

---

## 5.3 Volatility Trading

### 對應來源

- `book/Volatility_Trading_Website-Wiley_2013/text.md`

### 核心教學內容

- Option pricing
- Volatility measurement
- Alternative volatility estimators
- Volatility forecasting
- Implied volatility dynamics
- Hedging
- Distribution of hedged option positions
- Money management / Kelly

### 核心公式 / 方法

- 多 realized volatility estimator
- volatility forecasting 不是只看單一歷史標準差
- IV smile / skew / term structure 動態
- hedged P/L 分布與 path dependency

### 對系統最有用的交易邏輯

- HV 不應只是一條 close-to-close。
- 應把 realized vol 與 implied vol 拆成不同層級來看：
  - 測量
  - 預測
  - 定價偏差
- 波動率交易的勝率，往往來自估值差和分布理解，不只是方向。

### 現時系統已覆蓋的部分

- `module17_implied_volatility.py`
- `module18_historical_volatility.py`
- `module23_dynamic_iv_threshold.py`
- `module25_volatility_smile.py`

### 仍未充分吸收的部分

- realized vol estimator 原本太單一，這次已先補上。
- 尚未做 vol forecast ensemble。
- 尚未把 skew / term structure 真正納入 strike ranking 主評分。

---

## 5.4 Trading Option Greeks

### 對應來源

- `book/Trading_Options_Greeks_-_Dan_Passarelli/text.md`

### 核心教學內容

- Delta, Gamma, Theta, Vega, Rho
- Greeks 如何影響 P/L
- Long ATM / OTM / ITM Call 的風險差異
- Put-call parity
- American exercise
- dividends and early exercise

### 核心公式 / 方法

- Greeks 不只是數值展示，而是 strategy selection framework
- Delta 可作概率代理，但不能單獨代表期望值
- 美式 Call 在除息前的提前行使要納入判斷

### 對系統最有用的交易邏輯

- strike selection 不可只看方向與 liquidity，還要看 Greeks profile 是否符合策略目的。
- Long ITM / ATM / OTM Call 是三種不同倉位，不是同一招不同價格。
- 美股單名股票 Short Call 應加入 early exercise / ex-dividend 提示。

### 現時系統已覆蓋的部分

- `module16_greeks.py`
- `american_option_pricer.py`
- `main.py` 對美式期權的處理

### 仍未充分吸收的部分

- `module22_optimal_strike.py` 對 Greeks 的使用仍偏 heuristic。
- 尚未把除息前 assignment 風險顯式輸出到報告。
- 尚未把 Long Call 的 Delta 區間與 moneyness 類型分開展示。

---

## 5.5 Positional Option Trading

### 對應來源

- `book/Positional_Option_Trading_An_Advanced_Guide_-_Euan_Sinclair/text.md`

### 核心教學內容

- Positive expected value
- Variance premium
- Volatility positions
- Directional option trading
- Strategy selection
- Strike choice
- Expiration choice
- Kelly sizing

### 核心公式 / 方法

- options trade selection 應以期望值為核心
- 不同結構的優勢來自：
  - variance premium
  - skew
  - strike choice
  - expiry choice
- 方向正確不等於期權交易有優勢

### 對系統最有用的交易邏輯

- `module22` 應該從純 heuristic ranking，逐步提升為：
  - expected value proxy
  - volatility edge
  - skew edge
  - execution quality
- Long Call / Short Put 的比較，不應只看 Delta，而要看資本效率、時間值損耗、接貨意願。

### 現時系統已覆蓋的部分

- `module22_optimal_strike.py`
- `module26_long_option_analysis.py`
- `module29_short_option_analysis.py`
- `module32_complex_strategies.py`

### 仍未充分吸收的部分

- 缺少明確的 expected value 層。
- 缺少 expiration selection 的系統化評分。
- 缺少 variance premium 與 skew premium 的獨立打分。

---

## 5.6 Option Pricing: A Simplified Approach

### 對應來源

- `book/Option_Pricing_-_A_Simplified_Approach/text.md`

### 核心教學內容

- 二項樹 / CRR
- 無套利定價
- 複製組合
- 風險中性定價
- 對提前行使期權的數值處理

### 核心公式 / 方法

- binomial tree
- risk-neutral probability
- replicating portfolio
- American option 可用離散時間數值法而非硬套 Black-Scholes

### 對系統最有用的交易邏輯

- 對美式股票期權，理論價與 Greeks 不應完全倚賴歐式閉式解。
- 對 dividends / early exercise / deep ITM 合約，數值法更合適。

### 現時系統已覆蓋的部分

- `american_option_pricer.py`
- `module16_greeks.py` 的美式支持

### 仍未充分吸收的部分

- 報告仍未把「這是美式定價 / 這是歐式近似」明確寫出。
- deep ITM short option 的 assignment 風險仍未具體量化。

---

## 5.7 Options as a Strategic Investment

### 對應來源

- `book/Options_as_a_Strategic_Investment_-_Lawrence_G_McMillan`

### 目前資料狀態

- `text.md` 幾乎不可用。
- 只能依書名與作者定位，判斷它對專案的價值方向。

### 估計最 relevant 的價值

- 廣泛策略庫
- assignment / exercise 細節
- 備兌、價差、組合倉管理
- 美國市場實務語境

### 對系統的意義

- 如果之後重抽成功，最值得吸收的是：
  - American exercise 實務
  - short option 風險控制
  - strategy taxonomy 對報告層的標準化描述

### 目前結論

- 先不把這個資料夾做規則來源。
- 先標記為「待重抽」。

---

## 5.8 Option Volatility and Pricing / 實際內容錯配

### 對應來源

- `book/Option_Volatility_n_Pricing_-_Sheldon_Natenberg/text.md`

### 實際讀到的內容

- 目前 `text.md` 前段讀到的是 Jay Kaeppel《The Option Trader's Guide to Probability, Volatility, and Timing》。
- 內容重點包括：
  - theoretical value
  - time decay
  - historic volatility
  - implied volatility
  - relative volatility ranking
  - probability and delta

### 對系統的意義

- 即使來源錯配，內容本身仍然有實用價值：
  - relative volatility ranking
  - delta vs probability
  - strategy selection by volatility regime

### 目前結論

- 這個資料夾不能標記成「Natenberg 已完全吸收」。
- 應標記為：
  - 內容可部分利用
  - 來源映射必須修正

---

## 5.9 Python for Finance

### 對應來源

- `book/Python_for_Finance_Mastering_Data-Driven_Finance_-_Yves_Hilpisch/text.md`

### 核心教學內容

- pandas / NumPy / SciPy
- time series
- optimization
- Monte Carlo
- VaR / CVaR
- performance engineering

### 對系統最有用的價值

- 工程能力，不是期權邏輯本身。
- 適合用於：
  - data pipeline
  - vectorization
  - Monte Carlo extension
  - persistence format
  - performance and profiling

### 目前結論

- 這本書不是用來決定 Long Call 用哪個 strike。
- 它更像「如何把整個系統做得更穩、更快、更可回測」。

---

## 5.10 Advances in Financial Machine Learning

### 對應來源

- `book/Advances_in_Financial_Machine_Learning_-_Marcos_Lopez_de_Prado/text.md`

### 核心教學內容

- data analysis
- modelling
- backtesting
- feature engineering
- leakage control
- research process

### 對系統最有用的價值

- 用在研究框架，不用在直接定價公式。
- 最有價值的不是「拿 ML 直接預測股價」，而是：
  - 事件標記
  - feature 標準化
  - sample quality
  - walk-forward 驗證
  - 避免 overfit

### 目前結論

- 這本書適合下一階段用來建立：
  - 期權策略回測框架
  - signal persistence 與 performance attribution

---

## 6. 與現有系統模組的對照

## 6.1 已有能力

### 定價 / Greeks / exercise

- `calculation_layer/module15_black_scholes.py`
- `calculation_layer/module16_greeks.py`
- `calculation_layer/american_option_pricer.py`

已覆蓋：

- Black-Scholes 基礎
- 基本 Greeks
- 美式定價支持

### 波動率

- `calculation_layer/module17_implied_volatility.py`
- `calculation_layer/module18_historical_volatility.py`
- `calculation_layer/module23_dynamic_iv_threshold.py`
- `calculation_layer/module25_volatility_smile.py`

已覆蓋：

- IV
- HV
- IV Rank / Percentile
- smile / skew 初步能力

### 策略與 strike

- `calculation_layer/module22_optimal_strike.py`
- `calculation_layer/module26_long_option_analysis.py`
- `calculation_layer/module29_short_option_analysis.py`
- `calculation_layer/module32_complex_strategies.py`
- `calculation_layer/strategy_recommendation.py`

已覆蓋：

- Long / Short 單腿
- 多腿結構
- strike ranking
- 報告推薦

## 6.2 仍然偏弱的地方

### 報告解釋層

- 沒有穩定分開：
  - thesis
  - strike
  - moneyness
  - delta band
  - risk management

### 短倉風險層

- 缺少美式提前行使 / assignment risk score。
- 除息前 short call 風險未成系統層輸出。

### strike ranking 理論層

- 仍偏 heuristic。
- 尚未正式引入：
  - expected move consistency
  - delta target bands by strategy
  - skew edge
  - realized vs implied regime consistency

### 資料層

- 缺少 option chain snapshot 持久化。
- 無法方便追蹤：
  - option price 變化
  - IV 變化
  - OI / volume 變化
  - unusual activity 的持續性

---

## 7. 這次升級的內容

## 7.1 Module 18 升級

### 升級前

- 主要是 close-to-close HV。
- 用於 IV/HV 比較可用，但過於單薄。

### 升級後

- 保留原本主欄位 `historical_volatility` 以維持相容。
- 同時新增：
  - `realized_volatility_estimators.close_to_close`
  - `realized_volatility_estimators.parkinson`
  - `realized_volatility_estimators.garman_klass`
  - `realized_volatility_estimators.rogers_satchell`
  - `realized_volatility_estimators.yang_zhang`
- 讓主流程仍然穩定，但報告可以看到更完整的 realized vol 視角。

### 設計取捨

- `historical_volatility` 仍保留 close-to-close 作 primary。
- 原因不是它最好，而是這樣對現有 IV/HV 主邏輯最安全。
- 更合理的下一步是：
  - 在資料品質足夠時，用 Yang-Zhang 作 secondary preferred estimator
  - 再評估是否把 module18 的 primary HV 切換為 OHLC-aware 模型

## 7.2 報告層升級

- 報告新增 multi-estimator realized volatility section。
- structured output 新增 estimator windows 與 primary estimator。

## 7.3 測試層升級

- 已補：
  - OHLC 多估算器輸出
  - close-only 相容模式
  - 報告格式追加內容

---

## 8. 後續最高價值升級清單

## 8.1 優先級 A

### A1. 美式 assignment / early exercise risk

應新增模組或在以下模組加分層：

- `module22_optimal_strike.py`
- `module29_short_option_analysis.py`
- `module32_complex_strategies.py`

建議輸出：

- `assignment_risk_level`
- `ex_dividend_risk`
- `deep_itm_early_exercise_risk`
- `carry_vs_exercise_note`

### A2. Long Call / Short Put / Buy Stock 三分法比較器

這是金曹第二期最值得落地的部分。

輸出應分開：

- thesis:
  - bullish rebound
  - bullish accumulation
  - capital-efficient upside
- preferred structure:
  - Buy Stock
  - Long Call
  - Short Put
- why not the other two

### A3. `module22` strike ranking 升級

應加入更明確欄位：

- `moneyness_bucket`
- `delta_band_fit`
- `expected_move_fit`
- `skew_context`
- `assignment_penalty`
- `event_risk_penalty`

---

## 8.2 優先級 B

### B1. option snapshot 持久化

為了回看期權價格變化與倉位異動，建議新增資料保存系統。

建議目錄：

- `data/option_snapshots/{ticker}/{date}/chain.parquet`
- `data/option_snapshots/{ticker}/{date}/summary.json`
- `data/option_snapshots/{ticker}/{date}/signals.json`

最少保存欄位：

- timestamp
- expiration
- strike
- option_type
- bid / ask / mid / last
- IV
- delta / gamma / theta / vega
- volume
- open_interest
- unusual_activity flags
- module22 ranking score
- final recommendation snapshot

這個能力一旦建好，就可以做：

- 期權價格變化追蹤
- OI 變化追蹤
- 異動持續性分析
- 報告後驗證
- 策略回測

### B2. 報告語義重構

報告內每個推薦至少應分四段：

- Market thesis
- Volatility context
- Strike logic
- Execution / risk logic

這正好對應你之前指出的混淆問題。

---

## 8.3 優先級 C

### C1. 把 books 做成 skill

建議不是直接把 OCR 原文做 skill，而是：

1. 先以這份審計文件作索引層。
2. 再把每本書整理成：
   - `book summary`
   - `core formulas`
   - `strategy logic`
   - `US-market adaptation rules`
3. 最後才產出 skill。

原因：

- 原始 OCR 噪音太高。
- 有資料夾錯配問題。
- 直接 skill 化，之後很容易把錯誤內容機械化。

---

## 9. 我對目前系統可信度的判斷

### 9.1 可以視為相對可信的部分

- Black-Scholes / Greeks / American pricing 這類數學核心
- IV / IV Rank / IV Percentile 主流程
- Module 22 明確標成 heuristic 的部分

### 9.2 不能直接當成「完全自動下單」的部分

- 報告解釋文字
- strike recommendation 的 narrative
- Long Call / Short Put / 結構策略的語義整理

### 9.3 最精確的說法

- 系統底層數學不是最大的風險點。
- 現時最大的風險點是：
  - heuristic ranking 的透明度
  - 報告文字把不同層級混在一起
  - 尚未持久化 option snapshot，無法做後驗驗證

---

## 10. 下一步建議

如果按價值排序，下一個最應做的是：

1. 建 `option snapshot` 保存系統
2. 加 `assignment / early exercise risk`
3. 重構報告，把 thesis / strike / moneyness / delta / risk 分開
4. 再把 books 整理成果做成 skill

這樣順序最穩。

