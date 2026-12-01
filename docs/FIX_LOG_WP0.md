# WP0 修復及驗收記錄

更新於 2026-12-01（澳門時間）

## 範圍

本批依照 2026-11-28 WP0 handover 執行 T-01 至 T-09，並處理同批明列的 T-02c、T-26、T-28、T-29。此記錄只表示 WP0 範圍的狀態，不表示整個規格或期權系統已完成。WP1、WP2、WP0b 其餘項目及網頁工作尚未驗收。

IBKR 驗收必須唯讀。`IBKRClient.connect()` 保持 `readonly=True`，本批沒有呼叫下單、取消訂單或修改持倉的 API。四檔 Live RTH 驗收尚未執行，待 2026-12-01 澳門時間 22:30 之後進行。

## 修復狀態

| 項目 | 狀態 | 實作與證據 |
| --- | --- | --- |
| T-01 工作階段來源 | 已實作，離線測試通過 | TXT 與 Markdown 報告輸出模式、連接埠、Client ID、市場資料類型及本機觀察時間；停用 IBKR 的說明已統一為中文。 |
| T-02 報價證據與 OI 推定 | 已實作，單元測試通過 | 缺少交易所來源及 OPRA quote condition 列為 WARNING，不能因此宣稱報價可成交。缺 OI 日期時只按 NYSE 上一交易日 16:00 ET 推定，來源標記 `inferred_previous_trading_day_close`。 |
| T-02b gate 清冊 | 沿用已結案清冊 | 按規格不重做 1,402 項 gate 的全量盤點。 |
| T-02c 使用者例外 | 已實作並記錄 | 推定 OI 日期只供流動性判斷，不供 OI 日變化、Max Pain、GEX 或跨日 OI 比較。供應商矩陣保留原 fail-closed 文字，並註明例外。 |
| T-03 候選 gate trace | 已實作，保存 NVDA 256 列 | 每個候選保存提供者證據、報價執行、流動性、模型 EV、方向、風險與資金六類 gate；報告列出逐策略阻擋和移除 provider-evidence gate 後的候選數。 |
| T-04 sentinel 與行情取消 | 已實作，相關單元測試通過 | 無效價格不再用 `-1` 當成可用數值；一次性行情請求在成功或失敗後取消。 |
| T-05 Short Put K=115 | Trace 完成，發現方向 gate 範圍不一致 | 下節列出保存值。方向 audit 標為 BLOCKER，但 `independent_strategies` 的共同決策程式未把方向不符放進選擇 blockers；依 handover 指示不在 T-05 改交易邏輯，列為 WP1 必修問題。 |
| T-06 Module 22 IV 單位 | 已修正，相關回歸測試通過 | 曲面 IV 的小數／百分比輸入以明示欄位判斷，避免百分比再次除以 100 或小數再次縮放。 |
| T-07 tick-tag 設定 | 已修正，相關測試通過 | 預設類別名稱改為 `TICK_TAGS_CONFIG` 實際支援的 `ADVANCED_OPTION_SAFE`。 |
| T-08 兩種 EV 視角 | 已實作並在報告標示口徑 | 排名引擎 EV 與共同分布模型 EV 分開保留，另列 forecast-vol EV 及 market-IV EV。不同模型數值不能直接當成同一結果。 |
| T-09 裸賣 Call | 已實作，相關測試通過 | 裸賣 Call 不參與有限風險的跨策略比較，不會阻止 Long Call、Long Put 或 Short Put 的獨立分析。 |
| T-26 Final Gates | 已實作，報告回歸測試通過 | TXT 輸出逐策略條件與沒有提供的 gate 證據，不把缺失資料視為通過。 |
| T-28 文件驗收腳本 | 已對齊上一交易日定義 | 文件 audit 使用相同 NYSE calendar previous-trading-day 定義，不以日曆日減一估算。 |
| T-29 同批測試修正 | WP0 涉及部分已更新 | 更新本批觸及的 OI 缺值、行情取消、IV 單位、report gate 等鎖定測試；WP1 計算修復所對應的其餘測試不在此標為完成。 |
| T-36 憑證與 RLS | 部分完成，安全驗收未完成 | `項目初始化.txt` 已移除明文憑證，`.env.example` 使用佔位值，四張 Supabase 表啟用 RLS。尚未確認供應商端 key 已撤銷／輪替，也未清除 Git 歷史中的舊值；不可宣稱 T-36 完成。 |

## NVDA Ground Truth

來源為保存的 NVDA `2026-11-25 09:43 ET`、到期日 `2026-12-31` 快照。重評使用原始已保存資料，不連接 IBKR，亦不改寫來源快照。

| 指標 | 原始報告／修復前 | WP0 保存快照重評 |
| --- | ---: | ---: |
| 候選列 | 256 | 256，四策略各 64 |
| provider evidence | 256 列被當作阻擋原因 | 256 列保留 WARNING，0 列僅因 provider warning 被封鎖 |
| 報價品質覆核 | 0 | 35；診斷封鎖 221 |
| Long Call／Long Put／Short Call／Short Put 可覆核 | 0／0／0／0 | 1／17／1／16 |
| 共同決策合資格候選 | 0 | 0；狀態仍為 `NO_TRADE` |
| 移除 provider-evidence 封鎖後 | 舊摘要未列剩餘阻擋 | 報價品質反事實覆核數 35，不代表推薦；共同模型仍為 0 合資格 |

修復後 256 列 gate 計數如下。單項可以重疊，不能相加當成候選總數。

| Gate | 通過 | 未通過 | Severity 統計 |
| --- | ---: | ---: | --- |
| provider evidence | 0 | 256 | WARNING 256 |
| quote execution | 35 | 221 | WARNING 35、BLOCKER 221 |
| liquidity | 256 | 0 | INFO 256 |
| model EV input | 35 | 221 | INFO 35、WARNING 221 |
| direction | 128 | 128 | BLOCKER 256 |
| risk and capital | 128 | 128 | BLOCKER 36、WARNING 92、INFO 128 |

主要報價問題列數為 `invalid_quote_value=220`、`invalid_or_missing_entry_quote=88`、`one_sided_or_missing_quote=88`、`entry_price_below_intrinsic=43`，項目互有重疊。

## Short Put K=115 Trace

合約身份 `conId=944555414`，行使價 115，到期日 2026-12-31。此段數字來自保存的重評 JSON 和相同批次 TXT。

| 檢查項目 | 結果與實際值 | 判讀 |
| --- | --- | --- |
| 方向 gate | 未通過，BLOCKER；日線 `bearish`，Short Put `bullish` | 方向不對齊。此 gate 在候選 audit 是 BLOCKER，但現行共同決策 `selection_scope=independent_strategies` 沒有將其套入選擇 blockers，兩處邏輯不一致，列入 WP1。 |
| 報價執行 gate | 通過，WARNING；Bid 4.10、Ask 4.20 美元，市場資料類型 1，報價標示最近觀察 | 報價本身通過本地有效性檢查。交易所來源及 quote condition 仍缺，WARNING 不能解讀成已證明可成交。 |
| OI／流動性 | OI 4,943，成交量 429，價差 2.41%；OI 日期推定為 2026-11-24 16:00 ET，來源 `inferred_previous_trading_day_close`，年齡 1 個交易日 | 只作流動性判斷。並非 IBKR 回傳的 OI 日期。修復後 TXT 各段的日期一致。 |
| 財報跨期 | 估算事件日 2026-12-18，狀態 `estimated`，未官方確認；在到期日前 | 報告顯示事件跨期。這份單到期日掃描沒有獨立的財報 gate，也沒有證據把它當成 K=115 的硬性阻擋。 |
| Module 22 Short Put filter | 未提供 | 此跨標的單到期日掃描沒有保存 Module 22 短 Put 篩選結果。 |
| Margin／assignment | 未通過，WARNING；最大損失 11,090 美元、接貨資金 11,500 美元；`unknown_without_cash_or_margin_authorization`；無 account context | 需要帳戶資金／保證金證據。共同模型將合約標為 `review_required`。本批只分析，不讀取或修改持倉。 |
| Module 27 到期範圍 | 未執行 | 使用者指定單一到期日，沒有跨到期日篩選資料。 |
| 最終 wrapper／共同決策 | `action=NO_TRADE`、`eligible_count=0`、`selected_candidate=null`；K=115 的 `execution_gate=review_required` | 最終沒有可選候選。除了帳戶資金覆核外，方向 audit 與獨立策略 selector 的落差仍待 WP1 修正。 |

EV 輸出有兩個口徑。排名引擎 `ensemble_expected_value` 的 K=115 EV 為 258.55 美元；共同分布模型 forecast-vol EV 為 232.46 美元，market-IV EV 為 -11.60 美元。共同分布模型的到期獲利機率為 87.81%，未校準為經驗勝率。兩個正 EV 數值來自不同模型，不可互相替代。共同分布模型在股價下跌 20% 至 113.26 美元時，K=115 Short Put 損益為 +236.00 美元／張，符合權利金 4.10 美元的到期損益公式。

## 驗證

- 既有 handover 記錄的乾淨 HEAD 基線：198 passed、1 warning。先前 WP0 修改後的原測試集：203 passed、1 warning；擴展集：283 passed、1 warning。
- 本批再加 OI provenance 合併、衝突警告及缺值顯示測試。專項 `test_option_decision_report.py` 為 30 passed、1 warning；`test_ibkr_report_metadata.py` 與 report 合併為 33 passed、1 warning。
- WP0 擴展回歸為 **343 passed、1 warning**。保存快照 acceptance audit 為 `PARTIAL`：256/256 候選列及 1,176 個公式欄位完成比較，0 個保存列差異；88 列因缺少 payoff 數值輸入只可標記 limitation。報告揭露檢查為 PASS。
- 全套 pytest 為 **1,073 passed、1 skipped、5 warnings，176.35 秒**。警告來自 eventkit 與 FastAPI `on_event` 棄用提示。
- 文件 reconciliation 目前回報 `needs_document_correction`，原因是 7 個 2026-11-24 至 2026-11-25 collection 尚未進入 2026-11-19 canonical merged batch；已列在 `docs/newbug_by_muse.md`。
- live 四標的測試尚未執行。
- 已重評保存 NVDA 快照，新的 TXT 在 `output/verify/wp0_nvda_final_validation2/NVDA/report_NVDA_20261125_224305_integrated.txt`。OI 日期跨段一致；報告仍揭露沒有 quote condition、交易所來源與帳戶資金證據。

## 待續工作

1. WP1 修正並測試 direction audit 與 `independent_strategies` 實際選擇 gate 的一致性，依規格在此批只記錄，不在 T-05 偷改交易邏輯。
2. 完成 T-36 外部 key 撤銷／輪替與 Git 歷史清理前，不宣稱憑證安全驗收完成。清理遠端歷史需要另行安排，不能用普通 commit 取代。
3. 於 RTH 以單一序列、唯讀 Live client 測試 GOOG、NVDA、KO、META；目標到期日 2026-12-31，缺少時只回退至最近較早的 IBKR 上市日期，並保存請求日與實際日。
4. WP1、WP2、WP0b 其他任務及計算公式全量稽核仍未完成；本批測試不代表全部 option pricing 公式、供應商真值或樣本外勝率已驗證。

## 2026-12-01 WP0-R 驗收

本節以規格指定的 `af9bde57` 為基準。規格所列的舊版測試統計與 NVDA 報告在該提交缺少佐證，現列為未驗證。本節的測試結果可在各任務提交的日誌核對。

### R-01 恢復供應商證據覆核 — PASS

- 提交 `WP0-R: R-01 restore provider evidence review`。含本段及檔案清單的同一筆提交。
- 程式差異為六檔 +176/−22。比較器 `calculation_layer/option_candidate_comparator.py:696`，診斷器 `calculation_layer/pipeline_option_diagnostics.py:678`，排名及共同決策轉接 `calculation_layer/cross_ticker_ranker.py:1513`、`:1642`、`:2417`。回歸測試在 `tests/test_option_candidate_comparator.py:508`、`tests/test_pipeline_option_diagnostics.py:478`、`tests/test_cross_ticker_ranker.py:62`。
- 修正前，僅缺少交易所來源、OI 新鮮度或報價條件的候選可通過執行或成本比較。修正後，缺項保留警告，比較器與排名共同決策回傳 `review_required`，診斷回傳 `execution_blocked=True`，成本比較無法通過。補齊三項後可通過原有檢查。OI 過期列入覆核，供應商證據缺項在共同決策不算硬性阻擋。
- 診斷測試原本斷言交易所來源缺失時 `execution_blocked is False`，現在斷言 `is True` 且證據理由完整。新增比較器及排名測試，確認缺項候選無法成為可執行或優先候選，並覆蓋補齊證據的情況。
- 測試命令 `python -m pytest tests/test_option_candidate_comparator.py tests/test_pipeline_option_diagnostics.py tests/test_cross_ticker_ranker.py tests/test_joint_option_decision.py tests/test_ibkr_option_model_mapping.py tests/test_provider_degradation_governance.py tests/test_module22_priority_a3.py -q`。
- 測試結果為 191 passed、1 warning、81.54 秒。日誌與證據在 [R-01.log](../output/verify/wp0-r/R-01.log)。
- 驗收範圍為本地測試資料。實盤行情、訂閱與校準另行驗收。

### R-02 恢復最終摘要的候選門檻 — PASS

- 提交 `WP0-R: R-02 restore final gates scope`。含本段及檔案清單的同一筆提交。
- 程式差異為兩檔 +42/−1。最終摘要門檻在 `output_layer/report_generator.py:12707`，測試在 `tests/test_report_summary_consistency.py:1577`。
- 修正前，沒有共同候選時只在 `joint_comparison` 觸發阻擋。修正後，只要有共同決策資料且 `selected_candidate` 為空，最終摘要即為 `NO_TRADE`。
- 新測試輸入一個合格的獨立策略候選及空白的共同候選欄位。測試斷言原始建議 `TRADE` 在最終摘要變為 `NO_TRADE`，交易計劃的 `execution_ready` 為 `False`，獨立策略的合格候選數仍為 1。
- 測試命令 `python -m pytest tests/test_report_summary_consistency.py tests/test_final_trade_plan.py tests/test_joint_option_decision.py tests/test_book_logic_strategy_upgrade.py -q`。
- 測試結果為 127 passed、1 warning、5.25 秒。日誌與證據在 [R-02.log](../output/verify/wp0-r/R-02.log)。
- WP1 決策項目。候選稽核將技術方向列為 `BLOCKER`，共同決策在 `independent_strategies` 模式只保存方向評估，方向不符不會進入 `selection_blockers`。這會令頂層 `NO_TRADE` 與策略層的可覆核候選同時出現。見 `calculation_layer/cross_ticker_ranker.py:1813` 及 `calculation_layer/joint_option_decision.py:277`。
