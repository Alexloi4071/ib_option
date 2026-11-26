# 書籍、公式資料與系統邏輯覆核（2026-11-04）

## 覆核範圍

本次依使用者授權檢查 `book/` 的可抽取文字、現有靜態規則、期權計算模組、報告輸出和測試。另核對了 IBKR 官方 TWS API 文件，以及先前已核對的 OIC Assignment FAQ 和 FINRA Options 資料。系統仍只使用 IBKR／已配置的資料來源；本次沒有加入 TradingView MCP，也沒有送出訂單。

## 書籍抽取狀態

| 來源 | 本地狀態 | 已可轉成規則的範圍 | 限制 |
|---|---|---|---|
| Hull《Options, Futures, and Other Derivatives》 | 有文字層 Markdown | Black-Scholes、Greeks、無套利、American exercise、parity | 目前是部分轉移，不代表逐頁自動驗證 |
| Natenberg《Option Volatility and Pricing》 | 有文字層及頁面圖片 | IV 與 HV、smile/skew、事件波動率、交易執行 | 尚未完成完整 surface calibration |
| McMillan《Options as a Strategic Investment》 | PDF 存在，約 1,070 頁 | 規則登記涵蓋 covered call、short put、vertical、iron condor | 沒有可用文字層或 OCR；**未完成逐頁核對**，相關結論只來自既有靜態規則和其他可讀來源 |
| Sinclair《Positional Option Trading》 | 有文字層 | EV、入場品質、流動性、持倉週期、標籤要求 | 尚缺足夠跨時段結果 |
| Passarelli《Trading Options Greeks》 | 有文字層 | Delta、Gamma、Theta、Vega、Greeks 來源可靠性 | 尚缺經驗驗證的 sizing |
| Sinclair《Volatility Trading》 | 有文字層 | IV/HV、forecast、variance premium、term/event context | VRP 和 forecast 尚未完成校準 |
| Hilpisch《Python for Finance》 | 有文字層 | 可重現數值計算、單位、快照持久化 | 尚缺完整 Monte Carlo benchmark |
| Lopez de Prado《Advances in Financial Machine Learning》 | 有文字層 | label、purged CV、embargo、calibration | 目前有效 option outcome 標籤不足，不能宣稱實證優勢 |
| 《Option Pricing: A Simplified Approach》 | 有文字層及 34 頁頁面圖 | binomial、replication、American exercise 直覺 | 仍需更多 strategy-specific acceptance tests |
| 中文《期權制勝》系列 | Markdown／OCR 文字 | 四種單腿策略、IV、Delta、short put 指派、OI 限制 | 香港市場內容不能直接當成美股規則；只作參考並套用美股慣例護欄 |

書籍來源標註是解釋性 metadata，不能提高推薦信心，也不能取代行情、合約身分或歷史結果。McMillan PDF 沒有完成 OCR，不能寫成「已讀完整本書」。

## 已落地的系統規則

1. **期限**：未指定到期日時，`utils/options_calendar.py` 只選上市且尚有交易時間的未來 30–90 個日曆日；比較器掃描該範圍內所有到期日和行使價。明確指定日期或日期清單時，按用戶指定範圍，即使少於 30 日；報告會標明例外。
2. **四種單腿比較**：Long Call／Long Put 用賣價計算成本；Short Call／Short Put 用買價計算權利金。報告分開列最低成本、最高權利金、最大盈利、最大虧損、損益平衡、到期獲利機率和期間觸及機率。
3. **風險**：裸賣看漲最大虧損無上限，不列入整體首選；賣出看跌同時列出每張指派資金；美股股票期權按美式處理並提示股息、提早行使和指派風險。
4. **報價**：進場價缺失時只能保留 reference-only 診斷；任何進場或參考報價低於內含價值都不得產生 POP、EV 或性價比排序。寬差價、低成交量／OI、延遲／凍結／mark-only 行情會阻擋或降級。
5. **概率**：模型 POP、觸及機率和最大盈利機率是未校準情景估計，不是歷史勝率或保證。書本規則、Delta、IV Rank 或模型分數不能單獨變成信心值。
6. **校準**：只接收明確的 strategy_suitable 標籤；`false` 不會被誤當成真。現有校準診斷標記為樣本內描述，只有通過有明確入場／出場基礎、非重疊標籤、purged CV 和 embargo 的驗證，才可報告實證機率。

## 官方資料來源

- IBKR TWS API — Requesting Market Data: <https://www.interactivebrokers.com/docs/tws-api/doc/quick-start/requesting-market-data>
- IBKR TWS API — Delayed Market Data: <https://www.interactivebrokers.com/docs/tws-api/doc/md/delayed-data>
- IBKR TWS API — Market Data Limitations: <https://www.interactivebrokers.com/docs/tws-api/doc/md/market-data-limitations>
- OIC — Options Assignment: <https://www.optionseducation.org/referencelibrary/faq/options-assignment>
- FINRA — Options: <https://www.finra.org/investors/investing/investment-products/options>

IBKR 官方文件指出延遲行情可有 15–20 分鐘延遲，並區分 live、frozen、delayed、delayed frozen 類型；因此報告必須保存 market data type、觀測時間和供應商，不能把延遲資料寫成盤中即時資料。

## 尚未完成及後續順序

1. 在 IBKR Paper 正常交易時段重跑，確認未指定期限時實際只產生 30–90 日結果，並保存每個合約的 `conId`、local symbol、trading class、乘數、quote timestamp 和 market data type。
2. 對 579 個歷史價格異常候選按合約身分、交易所、bid/ask/mark 和正股／期權時間戳重新對帳；未完成前維持阻擋，不放寬容差。
3. 逐一重算被選候選的權利金、內含價值、損益平衡、payoff、最大盈虧、日數和機率輸入；獨立公式審計 WARN 時不能輸出可執行首選。
4. 收集有明確 entry/exit basis、成本、指派和到期狀態的非重疊 option quote replay 標籤，再執行 purged/embargo validation 和概率校準。
5. McMillan PDF 若要納入更多規則，先完成 OCR／人工抽查，再加測試和來源版本；在此之前不要把它描述為完整已讀。
6. 決策摘要的自然語句已加中文翻譯覆蓋；全份詳解仍有部分歷史模組欄名、程式變數和英語技術輸出，尚未完成全篇中文化，不能宣稱所有報告文字都已翻譯。
