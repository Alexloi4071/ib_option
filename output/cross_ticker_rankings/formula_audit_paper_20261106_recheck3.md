# 保存快照公式審計：AAPL Paper 2026-11-06 recheck3

來源快照：`paper_20261106_coverage_fix_recheck3.json`（歷史 Paper 數據；快照市場觀察時間為 2026-11-05 UTC）。本次只用保存數據，沒有連接 Gateway，也沒有把結果當作目前行情。

## 公式重算

對 1,164 個候選逐項獨立重算內含價值、時間價值、損益兩平、每張合約 debit/credit、最大收益與最大損失。7 類公式的計算差異均為 0。

- 114 個候選沒有策略 entry quote，因此時間價值及損益兩平不可計算。
- 114 個 long 候選沒有 ask，debit 不可計算；218 個 short 候選沒有 bid，credit 不可計算。
- 最大收益不可計算的 403 個候選包含 long call 理論上無上限的 291 個，以及缺少 entry quote 的候選。
- 最大損失不可計算的 370 個候選包含 short call 無限風險的 291 個，以及缺少 entry quote 的候選。

## 價格與來源核對

- 178 個 short entry bid 低於以保存現股價計算的內含價值：105 個 short call、73 個 short put。新的進場價格閘門已對 178 個候選全部停算模型 EV，並標記為診斷用途及執行阻擋。
- 可用的 549 組 IV 百分比／小數配對均符合 `percent / 100 == decimal`，差異為 0；另外 33 個合約缺 IV，沒有列作通過。
- 582 個合約中，IBKR source timestamp 有 582 個缺失；quote condition 有 582 個不可用。conId/localSymbol 存在、乘數為 100，但這些身份欄位仍不能證明報價本身正確或同步。
- 原報告 execution-eligible EV 為 0/1,164；模型概率和期望值仍未經歷史樣本外校準。

逐合約輸入、核對值及差異見同目錄下的 `formula_audit_paper_20261106_recheck3.json`。此審計證明保存字段間的確定性算術一致，不證明 IBKR 行情來源、報價同步或未校準機率可信。