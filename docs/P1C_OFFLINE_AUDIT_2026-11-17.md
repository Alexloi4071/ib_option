# P1-C 盤外資料與策略排序稽核

> Historical audit captured 2026-11-17. Its OI and quote-condition counts describe
> that saved dataset and its then-current gates. Apply the later G-06 OI provenance
> policy for current behavior. This audit does not establish current market-data
> coverage or an empirical option win rate.

更新：2026-11-17（香港時間）。本批只重播已保存的 IBKR 快照，沒有連接 Gateway、沒有發送訂單，也沒有修改來源快照。

## 核心結論

「0 個候選通過推薦品質閘門」不是模型算出 0% 勝率，也不是 EV 為零。它表示 1,204 列策略候選都沒有通過報價／資料證據閘門；因此報告不能把診斷模型機率稱為已驗證勝率，也不能把診斷 Top 3 稱為可執行建議。

保存來源為 `paper_20261116_223156_rth_evidence.json` (local-only; SHA-256 `c75f13bd4d483a8e95b2dfd0e67770a8cbc9a69cc3e5007d570f5cd7250830a2`; `output/cross_ticker_rankings/paper_20261116_223156_rth_evidence.json`)，SHA-256：`c75f13bd4d483a8e95b2dfd0e67770a8cbc9a69cc3e5007d570f5cd7250830a2`。本次離線重評輸出在 `p1c_offline_audit_20261117` (local-only directory; tree SHA-256 `1dff7d97637d90789b03376e821ded7fcf6c79771951dc24af3e2f00524eee29`; 2 files; `output/verify/p1c_offline_audit_20261117`)。

| 指標 | 重播結果 | 解讀 |
|---|---:|---|
| IBKR 期權合約 | 602 | 301 Calls、301 Puts；每張合約展開為 Long／Short 兩列 |
| 策略候選列 | 1,204 | 四策略各 301 列 |
| 通過品質閘門 | 0 | 四策略都沒有可供複核候選 |
| 只被 OI／quote-condition 證據阻擋 | 375 | 若移除這兩項閘門，這些列沒有其他已記錄阻擋；此反事實不是放行 |
| 另有其他阻擋 | 829 | 有報價、交易所、內在價或正股／模型觀察差異等其他問題 |
| 無分類封鎖 | 0 | 每一列封鎖都有可追蹤原因 |
| 診斷 EV 有值 | 650／1,204 | 其餘 554 列模型輸入不足；可用 EV 未經歷史標籤校準 |
| 已保存結果標籤 | 0 | 2,852 筆觀察不等於 2,852 筆已驗證交易結果 |

其他阻擋原因是重疊計數：無效／單邊入場報價 370、價差過闊 196、入場價格低於估算內在價 184、交易所來源缺失 148、正股與期權模型標的觀察不一致 126。不能把這些數字相加當成互斥候選數。

## 資料來源判斷

| 證據 | 快照觀察 | 原因分類 |
|---|---|---|
| IBKR market data type | 602／602 為 Live type 1 | Live 狀態本身不補上缺少的 OI 日期或 quote condition |
| Open Interest | 470 張有數值、132 張缺值；470 個有值中 91 張為數值 0 | 602／602 都沒有 OI as-of 日期或日期狀態，不能證明這些數值是哪一天的 OI；數值 0 與缺值分開統計 |
| Quote condition | 602／602 沒有可用欄位 | 普通 IBKR 報價快照沒有提供本系統需要的 quote-condition 證據；成交 `AllLast.specialConditions` 是成交條件，不能當成報價條件 |

因此，OI 日期和 quote condition 是資料供應／整合能力缺口，不是程式可以由接收時間推算出來的欄位。可解路徑是取得明確授權且能按合約提供 OI as-of 日期和 OPRA 報價條件的來源，再以合約 ID、來源時間、交易時段、權限及原始欄位逐一驗收。重掃 IBKR 或把本地接收時間改名為 as-of 都不能補足證據。未找到合格互補源前，兩項閘門維持封鎖。

其餘 829 列不是單靠增加 OI 日期即可解決；需逐類驗查雙邊報價、價差、交易所、內在價與正股／模型觀察一致性。即使某些差異最後證明是行情異步，也只能在來源時間和公式重播證明後修正，不能以平均或替代價格自動放行。

## 四策略與排序

跨股票掃描會對 `long_call`、`long_put`、`short_call`、`short_put` 分別使用策略 Delta 範圍和策略內排名；四組分數明確不可跨策略比較。此次每策略 301 列，均為 0 可供複核。最低權利金／指派資金是報價成本欄，不代表候選通過品質閘門。

`OptionCandidateComparator` 也輸出各策略獨立摘要；其 `overall_preferred_candidate` 排除所有 Short Call，因裸買權最大損失無上限。這不是完整的四策略統一勝出者。備兌買權仍需持股、出售股份意願、上行封頂和股息／指派評估。後續應把四策略的方向適配、風險上限、資金需求、期望值依據及執行品質放在同一份決策摘要中，但不能直接拿不同策略的 0–100 啟發式分數互相比大小。

## 本批修正

- `cross_ticker_ranker` 增加全候選及按策略的封鎖原因／原因組合統計，並明確標示「移除供應端證據閘門」只是診斷反事實，不會改變通過數。
- Module 22 對 Short Call 的 Delta screen 改用 `1 - abs(delta)`，與 Short Put 的 OTM screen 保持一致；這仍是未校準的內部篩選代理，不是獲利機率。
- Module 22 不再以 `2 × 股價` 假定裸 Short Call 最大損失，避免產生偽單點期望報酬；無上限損失以明確欄位輸出，期望報酬標為 unavailable。
- `DataFetcher` 五組同名方法已逐一核對並去除被覆蓋的重複定義。兩組定義完全相同；三組舊版與生效版行為不同，保留生效版本，刪掉無法被呼叫的舊版。來源選擇、Finviz 欄位補充政策沒有改動。
- 歷史重評工具現在由 `generated_at` 實際內容判斷時區狀態；本來源時間含 `+00:00`，正確標為 `timezone_encoded`。
- 歷史重評 Markdown 新增閘門總數與策略分項，並把最低成本說明為報價比較、不是通過品質閘門的建議。

## 驗證結果

聚焦測試分組通過 82 及 174 個測試。第一次完整測試發現一個測試樣本把 2027-01-01 元旦休市日當成可列到期日；測試已改用共用交易所日曆選擇開市日期，沒有更改到期日篩選邏輯。最終完整套件 `871 passed, 1 skipped`，102.48 秒，5 個既有依賴棄用警告。另執行 `py_compile`、`git diff --check`，並以 AST 確認 `DataFetcher` 類別沒有同名方法覆蓋。保存快照 SHA-256 重播一致；重評未連 Gateway、未變更原始快照。

證據產物：

- `paper_20261116_223156_rth_evidence_historical_revaluation.json` (local-only; SHA-256 `55fddb4bf904577edae16c456068994f096f397e85dedf602e0270e3fdf3bde0`; `output/verify/p1c_offline_audit_20261117/paper_20261116_223156_rth_evidence_historical_revaluation.json`)
- `paper_20261116_223156_rth_evidence_historical_revaluation.md` (local-only; SHA-256 `0fe544466b812fa846fbf133c41994a8b4175a49967385c3a1836c2a3b4888f0`; `output/verify/p1c_offline_audit_20261117/paper_20261116_223156_rth_evidence_historical_revaluation.md`)

## 仍未完成與後續次序

1. 先決定 OI 日期及 quote-condition 的合規資料來源與實際授權；取得樣本後建立欄位／時間／合約 ID 對照驗收。若沒有來源，將系統限制正式記為不可用，不放寬閘門。
2. 對 829 列其他阻擋逐原因抽樣，重播 bid／ask、spread、intrinsic、exchange、stock／model-underlying 引用與時間差，判斷是提供者數據、轉換／引用錯誤還是合理封鎖。
3. 審查利率期限與股息來源適用性：目前快照使用 FRED 10 年期作為 30–90 日選擇權的利率 proxy，as-of／期限配對未完整；投射季度股息也不能當作已確認的離散派息日期。
4. 完成四策略同份摘要與比較治理，明確處理裸／備兌 Short Call、Short Put 資金與指派風險；策略分數只在策略內使用。
5. 上述離線修復及資料來源決策完成後，再進行多日 RTH Paper 驗收，確認不同市場日、到期日、合約和行情狀態下均保留來源證據；累積足量、明確入場／退出基準的標籤後才評估經驗勝率。

本批只完成盤外稽核及局部修正，不代表全系統已放行、四策略已有共同最佳選擇，或模型預測已可信校準。

## ?? P1-D ????

?????? P1-C ?????????????????????????????????????????????????????P1-C ??????????? Short Call???????????????????????????????????????

??????????Paper ??????????? [P1-D BUG ??](BUG_TERM_DIVIDEND_JOINT_DECISION_2026-11-17.md)???????????? OI ???quote condition ????????????????????
