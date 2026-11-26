# Finviz 失效原因、修復及驗收

更新：2026-11-16 12:20 UTC。範圍是股票基本面抓取及 DataFetcher 對接；不代表期權
行情、財務報表或篩選器所有功能已驗收。以下數值是不同取樣時刻的診斷證據，不是交易建議。

## 結論

本次失效的第一個原因是本專案的傳輸改動：由 `curl_cffi` 改成 Requests，卻保留
`Accept-Encoding: gzip, deflate, br`。目前環境沒有 `brotli` 或 `brotlicffi`，Requests
也只支援 gzip／deflate 解壓。Finviz 正常回傳 HTTP 200 和 Brotli 壓縮內容，程式卻
直接把未解壓的位元組當成 HTML，所以沒有標題及任何表格。這不是用戶 IP 或登入問題。

解壓保存的官方回應後，又確認舊程式對當前頁面的三個相容性／資料邏輯問題：

| 問題 | 證據 | 修復 |
|---|---|---|
| 只讀第一張基本面表 | 官方頁面有 6 張 `table.snapshot-table2`；第一張只有市值等欄位，Price／P/E／EPS 在其他表 | 讀取相同基本面選擇器的全部表格；兼容舊單表 |
| 廣告程式被誤判為封鎖 | 正常 HTML 的 JavaScript 註解含 `A blocked consent script...`，舊邏輯掃描整段原碼的 `blocked` | 封鎖關鍵字只檢查可見文字；HTTP 403／429 和可見的人機驗證仍進入持久冷卻 |
| 同名 EPS 的單位混淆 | 官方頁面同時有 `EPS next Y = 10.51` 和 `EPS next Y = 11.40%`；直接放進同一字典時後者覆蓋前者 | 每股盈利保留 `eps_next_y=10.51`，增長率另存 `eps_next_y_growth_pct=11.4`；只有百分比時美元 EPS 為缺失 |

公司名稱／分類也兼容當前的 `quote-header_category` 與 `f=industry_` 連結。
新基本面快取使用 `fundamentals_v2`，避免重用舊解析器的缺欄／錯誤 EPS 結果；既有
封鎖狀態沒有清除，仍共用同一份 `access_state.json`。新快取命名不會繞過封鎖冷卻。

因此不能把原因全部歸咎 Finviz 官方改版。**HTTP 客戶端切換留下了可確認的回歸錯誤，
舊解析器亦未適配當前頁面。** 現有官方 HTML 證明有六張分表，但未取得舊官方 HTML
或官方改版公告，不能斷言分表或分類連結在甚麼日期改動。廣告誤判、單表假設及 EPS
覆蓋邏輯在 Git HEAD 的舊程式已存在，並非全部由本輪新增。

## 上網核對及重現方法

1. 官方 AAPL 頁面：<https://finviz.com/quote.ashx?t=AAPL>。12:02 UTC 用既有抓取流程
   實際請求一次，回傳 HTTP 200、`Content-Encoding: br`、51,656 個未解壓位元組。
   保存 SHA-256：`ccbff1d7301a0015ee5751065be0b62dabdf19cc416e73deab118ec7563b915c`。
2. 用已安裝的 `curl_cffi` 在本機迴環 HTTP 伺服器解壓同一份保存內容。沒有向 Finviz
   重新請求，也沒有模擬瀏覽器。解壓後為 310,331 個位元組，標題是
   `AAPL - Apple Inc Stock Price and Quote`，有 6 張基本面表。
3. Requests 官方文件明確說明，`br` 解壓依賴額外 Brotli 套件：
   <https://requests.readthedocs.io/en/latest/user/quickstart/#binary-response-content>。
4. 對照目前安裝版本的官方原始碼，其預設壓縮標頭按可用能力建立：
   <https://github.com/psf/requests/blob/v2.32.5/src/requests/utils.py>。
   本機 Requests 2.32.5、urllib3 2.8.0 的實際預設為 `gzip, deflate`。
5. 已用網上搜尋核對相關問題；搜尋結果沒有提供可證明 Finviz 這些版面變更日期的
   官方公告。官方說明頁本次回傳 403，未重試；不將搜尋摘要當成改版時間證據。

## 修復驗收

| 驗收 | 結果 |
|---|---|
| 保存官方回應的離線重播 | 原頁的全部 16 個品質檢查欄位齊全；Price、P/E、EPS、市值及分類可解析；美元 EPS／增長百分比分開 |
| 12:17 UTC 一次實際請求 | HTTP 200、`Content-Encoding: gzip`、5/5 連通探測數值欄位可用；不是快取命中 |
| 12:19 UTC DataFetcher 對接 | 重用剛才實際請求的磁碟快取；主流程呼叫兩次結果一致，額外網路請求 0；沒有 Yahoo／Finnhub 補值 |
| 主流程的單位和來源 | `data_source=finviz`；市值 5,201,130,000,000 美元，EPS TTM 8.97、下一年美元 EPS 10.51；增長 11.4% 沒有覆蓋美元 EPS |
| 相關回歸 | 16 passed、2 個依賴棄用 warning，5.85 秒；包括本機真實 gzip HTTP 解壓、舊單表、六表、負 EPS、零成交量、EPS 單位、快取版本及封鎖冷卻 |

12:02 的保存頁面與 12:17 的重新請求市場價格不同，因為取樣時刻不同；驗收比較均
使用各自輸入，不將兩個時刻的價格混合。Finviz 的股票價格仍只作輔助基本面診斷，
未接受為 IBKR 期權計算的即時標的價；恢復抓取不改變資料來源權限及新鮮度政策。

檔案：

- `data_layer/finviz_scraper.py`
- `tests/test_finviz_scraper_policy.py`
- `scripts/probe_provider_connectivity.py`（額外記錄內容壓縮方式）
- `output/provider_connectivity/finviz_diagnosis_20261116/diagnosis.json`
- `output/provider_connectivity/finviz_diagnosis_20261116/encoding_replay.json`
- `output/provider_connectivity/finviz_diagnosis_20261116/fixed_replay.json`
- `output/provider_connectivity/finviz_diagnosis_20261116/fixed_live_probe.json`
- `output/provider_connectivity/finviz_diagnosis_20261116/datafetcher_integration.json`

## 整體進度及剩餘工作

本次完成 P2 的 Finviz 基本面子項，未提高整體百分比。原工程實作 85–90%、整體可信度
驗收 55–60% 仍只是粗估，不能視為正確率。現行計畫為
[`OPTION_SYSTEM_COMPLETION_PLAN_2026-11-16.md`](OPTION_SYSTEM_COMPLETION_PLAN_2026-11-16.md)。

1. P1：書本規則與所需資料逐項對照、全輸入單位／邊界及美式／股息情境數值審計，
   目前只有已覆蓋的 33 項獨立基準通過，尚未完成全面驗收。
2. P2：Finnhub K 線／派息 403、IBKR OI as-of 及報價條件的資料能力決策；跨模組請求
   帳本、去重、來源時間、欄位轉換的完整稽核。Finviz 財務報表方法仍是回傳空結構的
   舊框架，未實作完整解析，不能因基本面恢復而宣稱財務報表也可用；若決策需要此資料，
   需在 P2 明確排除依賴或接上有依據的報表來源。
3. P3：四策略在同一快照的成本、資金、風險、EV 口徑及前三名解釋；最低成本與最高
   模型性價比分開，ATM／不同 Delta 候選可比較；全繁中報告及跨段一致性最終整合。
4. P4／P5：單一 Paper client 的 2–3 次 RTH 驗收、同合約後續觀察、最終完整回歸及
   交接。目前最新完整鏈仍為 0/1,252 可通過全部交易證據門檻，不能宣稱可執行建議完成。
5. P6：已審核結果標籤、處理重疊資料的樣本外驗證、機率校準及不確定性。

剩餘工程工時暫保留 **28–43 小時／5–8 個工作日** 的保守區間；不是將本輪已用時間
再次計費。條件式目標仍為 **2026-11-20 至 2026-11-25**。Finviz 子項雖已關閉，
其他來源及數值子項尚未完成估量，不因修好一個來源就大幅縮短整體工期。
新 30–90 日策略的首輪實際結果驗收窗口仍約 **6–15 週**，受樣本品質及觀察期限制。
