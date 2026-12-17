# 資料來源能力矩陣與缺口決策

> 歷史資料盤點。OI 日期推定規則以後續 G-06 為準：previous-trading-day-close 推定值只可用於流動性判斷，須標示 `inferred_previous_trading_day_close`，不可作 OI 變化、Module 30/31 或日對日比較依據。不得把推定值描述為 IBKR API 提供的日期。

更新：2026-11-16，已納入 22:31–22:37 完整盤中掃描及 22:55 單合約補驗。區分實測、文件定義和待確認，
不把 API 連通或訂閱名稱當作完整資料驗收。

## 已有證據及採用方式

| 欄位／用途 | 目前來源及證據 | 可採用範圍／未完成 |
|---|---|---|
| 期權合約、Bid／Ask、IV／Greeks | IBKR；本日完整 RTH 保存 4 個到期日、602 張合約，Live／type 1；身份及明示單位對未見差異 | 650／1204 策略列有診斷 EV，0 列通過推薦品質閘門；並非所有合約都有有效兩邊價或完整 Greeks |
| OPRA、Network A／B／C 訂閱 | 使用者提供訂閱資訊；本日 Paper 盤中觀察為 Live／type 1 | 已有該次即時路徑證據，尚未完整審核所有欄位／股票權限；名稱不證明 OI 日期／OPRA 條件可取 |
| 模型 Greeks | IBKR model computation 與 bid／ask computation 是不同來源；本地計算另標來源 | 不以 model option price 冒充可成交 Bid／Ask；逐路徑尺度和模型來源審計待續 |
| Vega 尺度 | 本地計算合約為每股每波幅百分點；書本章節及數值 bump 對照 | 已修正 evaluator 的小數 IV 變動轉換；原始 IBKR 尺度仍須納入逐欄位核對 |
| IBKR Theta 日基準 | 官方日基準未獲確證；原始 Theta 保留，adapter 已撤銷無根據的 252 標籤 | **日基準未驗證**；Module 22 未知基準改用明示來源的本地歐式曆日 Theta，其他路徑仍需逐一稽核 |
| 正股／期權觀察對齊 | 602／602 合約保存 stock_quote_context；本地觀察間隔 0–2 秒，資料經排名保留 | 補算沿用初始股價的缺陷已於全鏈掃描後修復並單合約補驗；本地接收時間不是提供者模型計算時間 |
| 正股訂閱／股息重用 | 單合約補驗只有一次正股 tick 456 串流及一次期權串流；股息和補算沒有增加行情請求 | 全鏈掃描當時的 monitor 計數未含股息 helper 額外訂閱，該缺陷其後已修；不能宣稱所有底層 API 已全面去重 |
| 期權成交量及 OI 數值 | 舊官方 tick 文件列出成交量 29／30、generic 100，以及 OI 27／28、generic 101；保存樣本有數值 | 可保留原值、缺失及收到時間；數值可取不代表 OI 的計算日期可取 |
| OI as-of 日期 | 最新 RTH 602／602 缺失；舊樣本 626／626 亦缺失；目前讀到的 tickSize 回呼沒有隨附 OI 日期 | 原 fail-closed 規則仍適用於 OI 變化、Max Pain／GEX、日對日比較及 quote condition。原始限制文字保留為歷史規則：「不能用抓取日期、昨日或本地時間推定；新鮮 OI 證據閘門維持未通過」。根據使用者 2026-11-28 的明確窄範圍例外，只可用 NYSE previous-trading-day close 推定日期作流動性判斷，來源必須標記 `inferred_previous_trading_day_close`，不可宣稱為 IBKR API 日期。User decision 2026-11-28: OI as-of inference APPROVED, LIMITED TO LIQUIDITY JUDGEMENT ONLY. |
| Quote-condition／報價 firmness | 最新 RTH 602／602 缺失；普通 reqMktData 和專用探測仍無可用證據 | 沒有提供者證據就維持不可驗證；AllLast.specialConditions 是成交條件，不可代替 |
| 提供者報價時間 | 最新 RTH 602／602 無提供者 quote timestamp；有本地 observation time | 收到時間與來源時間分開；tick 45 是最後成交時間，不可填成 bid／ask 或 OI 的 as-of |
| 合約乘數及股份交付 | 保存身份可核對乘數；最新 602 張缺少明確股份交付內容 | 乘數 100 不能單獨證明合約未經公司行動調整；調整合約的資金／交付需另驗 |
| 日線／盤中 K 線 | 本日 RTH 取得 IBKR 200 根日線及開盤後一根 15 分鐘線 | 已有替代部分股票歷史資料的現場證據；不是完整 session／多股票／拆股及股息調整驗收 |
| 模型無風險利率 | 單合約補算實用 FRED 本地快取 4.95%；最後來源標記修復已離線驗證，模型值 0.0495 | 快取寫入為 11 月 6 日，無時區及已核對 provider as-of；10 年期代理未匹配期權期限，需補新鮮度／期限治理 |
| 本地離散股息 | 股息讀取重用 monitor；新計算保存完整四筆季度投射及來源 | 投射並非四次已確認派息；缺資料不是已確認零股息；已確認除息日／金額適配仍待驗 |
| Finviz 基本面 | 12:17 UTC 單次 HTTP 200／gzip，5／5 探測欄位；12:19 DataFetcher 重用快取兩次 | 基本面子項已恢復；美元 EPS 與增長率分開。`get_financial_statements` 舊空報表介面仍未完成 |
| Finnhub 報價／財報日曆 | 09:52 UTC HTTP 200；報價時間為前一交易日，事件 1 筆 | 連通／基本格式可用；不當作目前即時股價或已核對的事件資料 |
| Finnhub K 線／派息 | 09:52 UTC 各 HTTP 403，轉 IP 後仍拒絕 | 待核對錯誤類別和方案能力，不自動重試；股票 K 線／股息需有實測合格的替代來源 |
| Yahoo、其他免費股票資料 | 僅可作非期權的互補候選；本批沒有新增連通／權限驗收 | 不替代即時期權 Bid／Ask、Greeks、OPRA 條件或 OI as-of，逐端點另驗時區、拆股及股息調整 |

以上不是目前訂閱的完整 entitlement 審核，也不能由舊文件斷言所有新版 IBKR API 永遠
不提供某欄位；沒有確證的能力列為待確認，不列為可用。

## 已落實的工程決策

1. 期權主資料維持 IBKR；同一保存快照供各計算模組重用。後續新時點觀察另記錄，不與
   同次分析的重複提取混淆。
2. quote-condition 探測只使用單次 reqMktData 路徑。缺少快照 API 直接回傳能力不足；
   不再為找 quote condition 建立 AllLast 成交串流。成交標記另存，不提升報價驗收狀態。
3. 無 OI 日期／quote condition 的資料仍可顯示清楚標示的診斷模型比較，不能宣稱完整
   可執行推薦已驗收；現有必要證據閘門未放寬。
4. 下一次 RTH 前先核對提供者文件及已保存探測結果；盤中只抽查未知能力。若原生回呼
   的 schema 確定不帶欄位，停止相同探測，不以增加掃鏈次數作為補救。

## 仍需決策的外部依賴

OI as-of／quote condition 尚無已驗收的新來源。後續按順序：核對目前安裝的 API／回呼及
官方現行說明 → 有明確目標的單次 RTH 抽樣 → 記錄現有訂閱是否滿足 → 若不滿足，列出
有授權的新資料來源及其費用／授權要求，或維持受限的模型診斷版本。

這項來源決策最遲應在第二個可用交易日記錄，不能一直重跑 IBKR 等欄位出現。需要新
付費來源時先提供具體方案；本批未購買服務，也未將免費股票資料當作期權補洞。

股票財報、K 線和派息的替代來源在下一批 P2 處理，逐端點記錄原始值、幣別／單位、
時間戳、調整方式、快取鍵和失敗降級；Finviz 空報表不可偽裝成已取得正式財報。

## 官方資料與保存證據

以下 GitHub TWS API 文件頁均標示為舊版／deprecated，2026-11-16 取得 HTTP 200：

- [Available Tick Types](https://interactivebrokers.github.io/tws-api/tick_types.html)
- [Option computations](https://interactivebrokers.github.io/tws-api/option_computations.html)
- [Tick data／tick-by-tick 回呼](https://interactivebrokers.github.io/tws-api/tick_data.html)
- [EWrapper 回呼簽名](https://interactivebrokers.github.io/tws-api/interfaceIBApi_1_1EWrapper.html)

IBKR Campus 的 Theta 詞條本次 HTTP 403，沒有重試；沒有藉此證明 Theta 的 252／365
日基準。文件文字、狀態和節錄保存於
`output/verify/provider_capability_sources_20261116/` 的 `sources.json`、
`quote_vs_trade_sources.json` 及對應文字檔。線上回呼定義仍需與目前使用版本核對。

本地證據：

- `output/verify/p2_saved_option_lineage_20261116.json`
- `output/verify/p1b_p2b_saved_lineage_20261116.json`
- `output/verify/p1b_p2b_rth_lineage_20261116.json`
- `output/verify/p2b_targeted_monitor_local_live_20261116.json`
- `output/verify/p2b_rate_source_offline_20261116.json`
- `output/provider_connectivity/provider_connectivity_20261116.json`
- `output/provider_connectivity/finviz_diagnosis_20261116/`

本批詳解及後續順序見
[`P1A_P2A_OFFLINE_AUDIT_2026-11-16.md`](P1A_P2A_OFFLINE_AUDIT_2026-11-16.md)。
後續修正及盤中檢查範圍見
[`P1B_P2B_THETA_AND_SAMPLING_AUDIT_2026-11-16.md`](P1B_P2B_THETA_AND_SAMPLING_AUDIT_2026-11-16.md)。
最新實測結果及修復先後限制見
[`P1B_P2B_RTH_RESULTS_2026-11-16.md`](P1B_P2B_RTH_RESULTS_2026-11-16.md)。
