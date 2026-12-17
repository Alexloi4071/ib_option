# WP0 修復及驗收記錄

WP0-R 舊紀錄最後更新於 2026-12-03（澳門時間）。目前 V2 登記更新於 2026-12-18（澳門時間）。

## 2026-12-17 Final Fix Spec V2 更新

- G-27 編碼、設定與 Supabase schema 的離線驗收記錄見 [G-27 FIX_LOG](FIX_LOG_G27.md) 及 [G-27 證據](../output/verify/final-fix-v2/G-27.log)。遠端 Supabase schema 未套用。
- G-28 CLI、路徑安全及原子寫入已提交。修正後的 checkpoint、saved-RTH audit 及原子寫入回歸為 65 passed、0 failed。最終全套測試的失敗項目見 G-30 證據。
- G-29 將 Web UI 的 production-ready、測試通過率及 WCAG 文件聲明降為未驗證歷史內容。`output_layer/USAGE_GUIDE.md` 已改為目前報告與工作階段規則。
- Web 狀態維持 `web not used — deferred`。M-09 依使用者決定跳過，沒有執行瀏覽器或 WCAG 驗收。
- G-30 final integrated commit `c11b9313ab47ab9d81189b8a80c4fbe2f019e8df` passed the full offline pytest suite: 1,439 passed, 1 skipped, and 6 warnings. The earlier 50-failure diagnostic at `8847dd931b506de4adb300834edfbd1fa9374a82` remains in `G-30-pytest.log` as a superseded baseline. The latest raw output is [G-30-final-pytest.log](../output/verify/final-fix-v2/G-30-final-pytest.log), with details in [G-30 FIX_LOG](FIX_LOG_G30.md). No IBKR Gateway connection was used.
- G-01 through G-30 task records are present, and the latest offline regression passes. This does not establish current provider data validity or out-of-sample win-rate calibration.

**WP0-R 的 24 項均已執行（100% task execution），但驗收並非全數 PASS。** R-24 結果為 PARTIAL：離線全套測試為 1,121 passed、3 failed、1 skipped、5 warnings，NVDA 保存快照重評已提交；T-36 使用者端撤銷／輪替及 Git 歷史清理仍未完成。Live 驗收按使用者要求未執行。請見 [逐項對照及本輪證據](#2026-12-03-wp0-r-驗收)。以下原有 WP0 數字與舊驗收敘述標為歷史紀錄，缺少倉庫內證據的部分列為未驗證。

## 範圍

本批依照 2026-11-28 WP0 handover 執行 T-01 至 T-09，並處理同批明列的 T-02c、T-26、T-28、T-29。此記錄只表示 WP0 範圍的狀態，不表示整個規格或期權系統已完成。WP1、WP2、WP0b 其餘項目及網頁工作尚未驗收。

IBKR 驗收必須唯讀。`IBKRClient.connect()` 保持 `readonly=True`，本批沒有呼叫下單、取消訂單或修改持倉的 API。本輪只做離線驗收，沒有連接 Gateway 或執行 Live RTH 批次。

## 修復狀態

| 項目 | 狀態 | 實作與證據 |
| --- | --- | --- |
| T-01 工作階段來源 | 部分完成，保留已知遺漏 | TXT 與 Markdown 報告輸出模式、連接埠、Client ID、市場資料類型及本機觀察時間已測試；`output_layer/report_generator.py:907` 仍有英文 `IBKR is OFF` 提示，因此「全部提示已統一為繁體中文」的舊聲明不成立。 |
| T-02 報價證據與 OI 推定 | 已實作，單元測試通過 | 缺少交易所來源及 OPRA quote condition 列為 WARNING，不能因此宣稱報價可成交。缺 OI 日期時只按 NYSE 上一交易日 16:00 ET 推定，來源標記 `inferred_previous_trading_day_close`。 |
| T-02b gate 清冊 | 沿用已結案清冊 | **UNVERIFIED** — 規格舊紀錄曾列 1,402 項 gate，但本分支沒有全量清冊 artifact，本批不把該數字當成已驗證結果。 |
| T-02c 使用者例外 | 已實作並記錄 | 推定 OI 日期只供流動性判斷，不供 OI 日變化、Max Pain、GEX 或跨日 OI 比較。供應商矩陣保留原 fail-closed 文字，並註明例外。 |
| T-03 候選 gate trace | 已實作，舊數字未驗證 | 每個候選保存提供者證據、報價執行、流動性、模型 EV、方向、風險與資金六類 gate；「NVDA 256 列」是 **UNVERIFIED** 舊紀錄，本分支沒有相應保存快照。 |
| T-04 sentinel 與行情取消 | 已實作，相關單元測試通過 | 無效價格、成交量及 OI 不再用 `-1` 當成可用數值；一次性行情請求在成功或失敗後取消。成交量／OI 的專項證據見 R-11。 |
| T-05 Short Put K=115 | **UNVERIFIED** 舊 trace，發現方向 gate 範圍不一致 | 下節只保留歷史線索，沒有本分支保存值。方向 audit 的邏輯差異仍列為 WP1，不把舊數字當成驗收證據。 |
| T-06 Module 22 IV 單位 | 已修正，相關回歸測試通過 | 曲面 IV 的小數／百分比輸入以明示欄位判斷，避免百分比再次除以 100 或小數再次縮放。 |
| T-07 tick-tag 設定 | 已修正，相關測試通過 | 預設類別名稱改為 `TICK_TAGS_CONFIG` 實際支援的 `ADVANCED_OPTION_SAFE`。 |
| T-08 兩種 EV 視角 | 已實作並在報告標示口徑 | 排名引擎 EV 與共同分布模型 EV 分開保留，另列 forecast-vol EV 及 market-IV EV。不同模型數值不能直接當成同一結果。 |
| T-09 裸賣 Call | 已實作，相關測試通過 | 裸賣 Call 不參與有限風險的跨策略比較，不會阻止 Long Call、Long Put 或 Short Put 的獨立分析。 |
| T-26 Final Gates | 已實作，報告回歸測試通過 | TXT 輸出逐策略條件與沒有提供的 gate 證據，不把缺失資料視為通過。 |
| T-28 文件驗收腳本 | 部分完成，舊聲明已更正 | 文件 audit 使用相同 NYSE calendar previous-trading-day 定義，不以日曆日減一估算；R-16 已移除沒有證據來源的固定 `phase_gates`，R-17 已停止宣稱未嘗試的 Live refresh。 |
| T-29 同批測試修正 | WP0 涉及部分已更新 | 更新本批觸及的 OI 缺值、行情取消、IV 單位、report gate 等鎖定測試；WP1 計算修復所對應的其餘測試不在此標為完成。 |
| T-36 憑證與 RLS | 部分完成，安全驗收未完成 | `項目初始化.txt` 已移除明文憑證，`.env.example` 使用佔位值，四張 Supabase 表啟用 RLS。尚未確認供應商端 key 已撤銷／輪替，也未清除 Git 歷史中的舊值；不可宣稱 T-36 完成。 |

## NVDA Ground Truth

**狀態：UNVERIFIED。** 規格基準及本分支沒有可核對的 NVDA 原始快照或重評 TXT。下表的日期、到期日及所有數字均保留作歷史線索，不是本批已驗證結果。

| 指標 | 原始報告／修復前 | WP0 保存快照重評 |
| --- | ---: | ---: |
| 候選列 | UNVERIFIED — 256 | UNVERIFIED — 256，四策略各 64 |
| provider evidence | UNVERIFIED — 256 列被當作阻擋原因 | UNVERIFIED — 256 列保留 WARNING，0 列僅因 provider warning 被封鎖 |
| 報價品質覆核 | UNVERIFIED — 0 | UNVERIFIED — 35；診斷封鎖 221 |
| Long Call／Long Put／Short Call／Short Put 可覆核 | UNVERIFIED — 0／0／0／0 | UNVERIFIED — 1／17／1／16 |
| 共同決策合資格候選 | UNVERIFIED — 0 | UNVERIFIED — 0；狀態仍為 `NO_TRADE` |
| 移除 provider-evidence 封鎖後 | 舊摘要未列剩餘阻擋 | UNVERIFIED — 報價品質反事實覆核數 35，不代表推薦；共同模型仍為 0 合資格 |

**UNVERIFIED。** 下列 256 列 gate 計數沒有本分支保存快照，單項即使可以重疊，也不能當成本批驗證結果。

| Gate | 通過 | 未通過 | Severity 統計 |
| --- | ---: | ---: | --- |
| provider evidence | UNVERIFIED — 0 | UNVERIFIED — 256 | UNVERIFIED — WARNING 256 |
| quote execution | UNVERIFIED — 35 | UNVERIFIED — 221 | UNVERIFIED — WARNING 35、BLOCKER 221 |
| liquidity | UNVERIFIED — 256 | UNVERIFIED — 0 | UNVERIFIED — INFO 256 |
| model EV input | UNVERIFIED — 35 | UNVERIFIED — 221 | UNVERIFIED — INFO 35、WARNING 221 |
| direction | UNVERIFIED — 128 | UNVERIFIED — 128 | UNVERIFIED — BLOCKER 256 |
| risk and capital | UNVERIFIED — 128 | UNVERIFIED — 128 | UNVERIFIED — BLOCKER 36、WARNING 92、INFO 128 |

主要報價問題列數 **UNVERIFIED**，舊紀錄曾列 `invalid_quote_value=220`、`invalid_or_missing_entry_quote=88`、`one_sided_or_missing_quote=88`、`entry_price_below_intrinsic=43`，項目互有重疊。

## Short Put K=115 Trace

**狀態：UNVERIFIED。** 舊紀錄曾列合約身份 `conId=944555414`、行使價 115、到期日 2026-12-31，但保存的重評 JSON/TXT 不在本分支。

| 檢查項目 | 結果與實際值 | 判讀 |
| --- | --- | --- |
| 方向 gate | 未通過，BLOCKER；日線 `bearish`，Short Put `bullish` | 方向不對齊。此 gate 在候選 audit 是 BLOCKER，但現行共同決策 `selection_scope=independent_strategies` 沒有將其套入選擇 blockers，兩處邏輯不一致，列入 WP1。 |
| 報價執行 gate | UNVERIFIED — 通過，WARNING；Bid 4.10、Ask 4.20 美元，市場資料類型 1，報價標示最近觀察 | 舊紀錄的本地有效性判讀未有保存 artifact。交易所來源及 quote condition 仍不可由此證明。 |
| OI／流動性 | UNVERIFIED — OI 4,943，成交量 429，價差 2.41%；OI 日期推定為 2026-11-24 16:00 ET，來源 `inferred_previous_trading_day_close`，年齡 1 個交易日 | 即使數字日後核實，推定日期也只作流動性判斷，並非 IBKR 回傳的 OI 日期。 |
| 財報跨期 | 估算事件日 2026-12-18，狀態 `estimated`，未官方確認；在到期日前 | 報告顯示事件跨期。這份單到期日掃描沒有獨立的財報 gate，也沒有證據把它當成 K=115 的硬性阻擋。 |
| Module 22 Short Put filter | 未提供 | 此跨標的單到期日掃描沒有保存 Module 22 短 Put 篩選結果。 |
| Margin／assignment | UNVERIFIED — 未通過，WARNING；最大損失 11,090 美元、接貨資金 11,500 美元；`unknown_without_cash_or_margin_authorization`；無 account context | 需要帳戶資金／保證金證據。此批不讀取或修改持倉。 |
| Module 27 到期範圍 | 未執行 | 使用者指定單一到期日，沒有跨到期日篩選資料。 |
| 最終 wrapper／共同決策 | `action=NO_TRADE`、`eligible_count=0`、`selected_candidate=null`；K=115 的 `execution_gate=review_required` | 最終沒有可選候選。除了帳戶資金覆核外，方向 audit 與獨立策略 selector 的落差仍待 WP1 修正。 |

EV 輸出 **UNVERIFIED**。舊紀錄曾列排名引擎 `ensemble_expected_value` 的 K=115 EV 258.55 美元、共同分布模型 forecast-vol EV 232.46 美元、market-IV EV -11.60 美元、到期獲利機率 87.81%，以及股價下跌 20% 至 113.26 美元時的 +236.00 美元／張。這些數字沒有保存 JSON/TXT artifact，不能宣稱為本批驗證或經驗勝率。

## 驗證

- **UNVERIFIED** — 舊 handover 的 198／203／283 passed 及 warning 數字沒有本分支測試 log。
- **UNVERIFIED** — 舊紀錄列出的 30／33 passed、343 passed、256/256 候選、1,176 公式欄位及 88 列 limitation 沒有可提交的原始 artifact。
- **UNVERIFIED** — 舊紀錄列出的全套 pytest 1,073 passed、1 skipped、5 warnings、176.35 秒沒有完整 log，本批不引用為驗收結果。
- 文件 reconciliation 目前回報 `needs_document_correction`，原因是 7 個 2026-11-24 至 2026-11-25 collection 尚未進入 2026-11-19 canonical merged batch；已列在 `docs/newbug_by_muse.md`。
- live 四標的測試尚未執行。
- **UNVERIFIED** — 舊紀錄引用的 `output/verify/wp0_nvda_final_validation2/NVDA/report_NVDA_20261125_224305_integrated.txt` 不存在於本分支，因此不能宣稱已重評或 OI 日期跨段一致。

## 待續工作

1. WP1 修正並測試 direction audit 與 `independent_strategies` 實際選擇 gate 的一致性，依規格在此批只記錄，不在 T-05 偷改交易邏輯。
2. 完成 T-36 外部 key 撤銷／輪替與 Git 歷史清理前，不宣稱憑證安全驗收完成。清理遠端歷史需要另行安排，不能用普通 commit 取代。
3. 待使用者另行確認 Live 驗收後，才於 RTH 以單一序列、唯讀 client 測試 GOOG、NVDA、KO、META；目標到期日 2026-12-31，缺少時只回退至最近較早的 IBKR 上市日期，並保存請求日與實際日。
4. WP1、WP2、WP0b 其他任務及計算公式全量稽核仍未完成；本批測試不代表全部 option pricing 公式、供應商真值或樣本外勝率已驗證。

## 2026-12-03 WP0-R 驗收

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

### R-03 恢復保證金試算 — PASS

- 提交 `WP0-R: R-03 restore margin preview`。程式及測試共兩檔 +179/−25。實作見 [ibkr_client.py](../data_layer/ibkr_client.py#L3340)，斷言見 [test_ibkr_margin_snapshot.py](../tests/test_ibkr_margin_snapshot.py#L59)。
- 依使用者確認「同意恢復 R-03，更新舊測試，只做離線驗收」。原本一律回傳 `disabled_read_only_policy`，現從 `0282603` 逐字恢復 `get_margin_what_if` 及三個原測試。
- 唯一修改的既有測試原先要求禁止呼叫 `connect()` 並回傳停用政策。新斷言要求呼叫模擬連線一次，連線失敗時回傳 `unavailable`、`ibkr_not_connected`、空結果及 `order_submitted=False`，並確認未呼叫 `qualifyContracts` 或 `whatIfOrder`。
- 三個恢復的測試覆蓋 `whatIf=True`、保證金變動 1,250、資料不全時提前返回及 Error 201 對應 `options_strategy_permission_denied`。原始測試衝突留存於 [R-03-blocker.log](../output/verify/wp0-r/R-03-blocker.log)。
- 測試命令 `python -m pytest tests/test_ibkr_margin_snapshot.py tests/test_portfolio_risk_evaluator.py -q`。結果為 38 passed、1 warning、2.20 秒。證據在 [R-03.log](../output/verify/wp0-r/R-03.log)。
- 此次驗收的 IBKR 物件與連線方法均為模擬。原版及規格基準的正常分析路徑均沒有 `get_margin_what_if` 呼叫點，報告目前仍須由外部提供試算結果。

### R-04 恢復外部報價時間戳預設 — PASS

- 提交 `WP0-R: R-04 restore source timestamp default`。程式差異為 [config/settings.py](../config/settings.py#L100) +1/−1。
- 未設環境變數時由 `False` 恢復為 `True`。T-36 授權的 `False` 覆寫位於 [.env.example](../.env.example#L54)，並附有 IBKR 行情時間戳的說明。
- 以 `python -` 在清除環境變數並模擬 dotenv 的測試程序驗證 `Settings`。預設值、明確設定 `False` 的覆寫及範本註解與值三項檢查通過。既有測試無須更新。證據在 [R-04.log](../output/verify/wp0-r/R-04.log)。

### R-05 修正 IBKR 工作階段標示 — PASS

- 提交 `WP0-R: R-05 require explicit connection evidence`。程式及測試共兩檔 +82/−27。見 [工作階段資料](../output_layer/option_decision_report.py#L221) 與 [離線測試](../tests/test_ibkr_report_metadata.py#L58)。
- 原本從 Live 模式或一般行情欄位推定已啟用。現在只有明確啟用及連線成功證據齊備時才標為已啟用且已連線。連線失敗保存 `connection="failed"`、`ibkr_connected=False`，按規格容許的連線欄位表達失敗。啟用欄保留未確認，以區別使用者設定停用。報告顯示連線失敗及 `NO_TRADE`。
- 成功測試補上明確的啟用及成功連線資料，原有斷言保留。新增失敗和證據不全的測試，並檢查工作階段資料序列化後仍能回報失敗。
- 測試命令 `python -m pytest tests/test_ibkr_report_metadata.py tests/test_option_decision_report.py tests/test_cross_ticker_rank_runner.py tests/test_revalue_saved_option_snapshot.py -q`。結果為 66 passed、1 warning、7.58 秒。見 [R-05.log](../output/verify/wp0-r/R-05.log)。
- 目前排名程式的成功結果缺少明確的啟用及連線欄位，這類結果的工作階段會顯示未提供。保留該入口既有資料格式。見 [離線模擬入口的原始觀察](../output/verify/wp0-r/R-05-baseline.log)。

### R-06 恢復模組 19 買賣權平價訊號 — PASS

- 提交 `WP0-R: R-06 calculate the theoretical parity deviation`。程式及測試共兩檔 +24/−5。見 [模組 19](../calculation_layer/module19_put_call_parity.py#L291) 及 [單位測試](../tests/test_option_calculation_units.py#L165)。
- 原本一律回傳 `arbitrage_opportunity=False`、`theoretical_profit=0.0`。絕對偏差超過原有成本門檻時，現在回傳 `True` 及每股未扣成本的絕對偏差。扣除假設成本後的差額仍由 `estimated_edge_after_assumed_costs` 提供。
- 既有偏離測試的斷言由 `False/0.0` 改成 `True` 和獨立計算的偏差，仍驗證 `execution_verified=False`。新增無偏差及正負容許邊界的測試，三個案例均應回傳 `False/0.0`。規格所引第 130、149 行屬模組 11。
- 測試命令 `python -m pytest tests/test_option_calculation_units.py tests/test_report_summary_consistency.py tests/test_pipeline_audit_fixes.py tests/test_module22_priority_a3.py -q`。結果為 138 passed、1 warning、5.99 秒。見 [R-06.log](../output/verify/wp0-r/R-06.log)。
- 最近成交價篩查的 `execution_verified` 仍為 `False`。指數分析的舊模組 11 路徑會從該旗標產生標為理論的策略示例，該路徑沒有驗證買賣價或成交。如果要限制示例出現的條件，涉及 [main.py](../main.py#L4176) 的報告整合。

### R-07 保留無法估算的事件波動率收縮幅度 — PASS

- 提交 `WP0-R: R-07 preserve unavailable event crush`。程式及測試共兩檔 +12/−5。見 [模組 47](../calculation_layer/module47_event_vol_crush.py#L26) 及 [不可用測試](../tests/test_module47_event_vol_crush.py#L32)。
- 不可用分支原本回傳 `0.0`，現以 `None` 序列化為缺值，並保留 `status="unavailable"` 及原有原因。既有測試由 `== 0.0` 改為 `is None`，同時核對原因及 TXT 不列收縮數字。有效財報案例仍驗證負值。
- 直接使用幅度欄位的兩個 [報表格式器](../output_layer/report_generator.py#L12606) 都有缺值判斷。現行 [TXT 綁定](../output_layer/report_generator.py#L13064) 在此分支省略數值。[模組 42](../calculation_layer/module42_volatility_forecast.py#L160) 使用獨立的跨期事件條件與 `expected_crush_bias`。[快照儲存](../output_layer/option_snapshot_store.py#L227)、[舊資料回填](../scripts/backfill_legacy_feature_records.py#L127) 與 [特徵輸出](../calculation_layer/module63_feature_store.py#L71) 不將此幅度欄位轉為零。
- 測試命令 `python -m pytest tests/test_module47_event_vol_crush.py tests/test_module42_surface_integration.py tests/test_module27_expiry_choice_integration.py tests/test_expected_value_engine_regime.py tests/test_option_snapshot_store.py tests/test_module22_priority_a3.py -q`。結果為 69 passed、1 warning、10.39 秒。見 [R-07.log](../output/verify/wp0-r/R-07.log)。

### R-08 統一 Theta 日數基準 — PASS

- Commit: 本 R-08 證據提交，提交訊息為 `WP0-R: R-08 unify Theta ACT/365 basis`。
- Files changed: `calculation_layer/american_option_pricer.py`、`calculation_layer/cross_ticker_ranker.py`、`calculation_layer/expected_value_engine.py`、`calculation_layer/model_benchmarks.py`、`calculation_layer/module16_greeks.py`、`calculation_layer/module22_optimal_strike.py`、`calculation_layer/module25_volatility_smile.py`、`calculation_layer/module26_long_option_analysis.py`、`calculation_layer/module27_multi_expiry_comparison.py`、`calculation_layer/module29_short_option_analysis.py`、`calculation_layer/module32_complex_strategies.py`、`calculation_layer/module39_position_tracker.py`、`calculation_layer/option_candidate_comparator.py`、`calculation_layer/pipeline_option_diagnostics.py`、`calculation_layer/portfolio_risk_evaluator.py`、`calculation_layer/unified_contract_evaluator.py`、`data_layer/data_fetcher.py`、`data_layer/ibkr_client.py`、`main.py`、`output_layer/option_decision_report.py`、`output_layer/report_generator.py`、`output_layer/web_telegram_formatter.py`、`utils/options_calendar.py`、`tests/test_american_option_pricer.py`、`tests/test_expected_value_engine_regime.py`、`tests/test_ibkr_local_calculation_fallback.py`、`tests/test_module29_probability_terms.py`、`tests/test_option_calculation_units.py`、`docs/FIX_LOG_WP0.md`，以及 `output/verify/wp0-r/R-08-baseline.log`、`R-08-blocker.log`、`R-08.log`。
- 修正前，模組 16 與美式 CRR 本地 Theta 是每 252 交易日，模組 22 及期限 `T` 使用實際秒數／365 日。DataFetcher 把新計算值錯標成已核實的 252 日，模組 22 因而重複轉換。TXT 還會把基準未核實的 −0.5 當成已知值，投射每日 0.5000 美元及每週 2.5000 美元損耗。離線合成重現見 [R-08-blocker.log](../output/verify/wp0-r/R-08-blocker.log)。
- 修正後，模組 16 的解析模型及美式 CRR 以年化 Theta／365 表示每曆日值；期限 `T` 統一為 ACT/365。Expected Value Engine 拒絕只有交易日數、無法確定實際曆日期限的輸入。舊資料只有在 `theta_day_count_basis_verified=True` 且明確標出 252 交易日時，才在單一邊界轉成 365 曆日並保留原值及原基準；只有舊標籤、沒有核實旗標的值視為未核實。IBKR model Theta 仍按供應商時間單位保存作診斷，不用於日損耗投射。模組 22 在模型輸入足夠時改用本地 ACT/365 Theta，不能計算就不產生候選。
- Theta producer／consumer 稽核：生產端及備援為 `calculation_layer/module16_greeks.py`、`calculation_layer/american_option_pricer.py`、`data_layer/data_fetcher.py`、`data_layer/ibkr_client.py`、`calculation_layer/module22_optimal_strike.py` 及 `calculation_layer/module32_complex_strategies.py`。期限與模型消費端為 `calculation_layer/expected_value_engine.py`、`calculation_layer/module27_multi_expiry_comparison.py`、`calculation_layer/module26_long_option_analysis.py`、`calculation_layer/module29_short_option_analysis.py`、`calculation_layer/module39_position_tracker.py`、`calculation_layer/unified_contract_evaluator.py`、`calculation_layer/option_candidate_comparator.py`、`calculation_layer/pipeline_option_diagnostics.py`、`calculation_layer/cross_ticker_ranker.py`、`calculation_layer/portfolio_risk_evaluator.py` 及 `main.py`。報告與序列化為 `output_layer/report_generator.py`、`output_layer/option_decision_report.py`、`output_layer/web_telegram_formatter.py` 及 `calculation_layer/snapshot_model_details.py`。所有可用於每日損耗或組合曝險的 Theta 都要求核實基準；不明基準保留原值及警告，但不計入投射、排序效益或曝險總和。Charm 的 252 交易日基準與歷史波動率的 252 交易日年化是其他指標，沒有當成 Theta／到期 `T`。
- 舊斷言 → 新斷言：`test_self_calculated_greeks_publish_explicit_units` 由 252 交易日及 USD／交易日改驗 365 曆日及 USD／曆日；DataFetcher 本地備援標籤由 252 改 365。Expected Value Engine 原本容許明確 252 交易日 `T`，改為拒絕沒有精確 ACT/365 horizon 的輸入。新增舊值單次轉換、未核實 Theta 不投射、Module 16 報告、持倉追蹤、投資組合及多腿組合基準測試。
- 文件外但為符合 R-08「全路徑一致」驗收而需同步修改的呼叫端已逐一列於上方 producer／consumer 稽核。本項沒有改變 EV、Delta、POP、流動性、IV、分數或交易建議門檻。
- 測試命令在 PowerShell 設定 `IBKR_ENABLED=False`，然後執行 `python -m pytest tests/test_option_calculation_units.py tests/test_ibkr_local_calculation_fallback.py tests/test_model_benchmarks.py tests/test_american_option_pricer.py tests/test_day_count_outputs.py tests/test_expected_value_engine_regime.py tests/test_portfolio_risk_evaluator.py tests/test_unified_contract_evaluator.py tests/test_module26_long_option_analysis.py tests/test_report_model_audit.py tests/test_report_summary_consistency.py tests/test_option_decision_report.py tests/test_module29_probability_terms.py tests/test_book_logic_strategy_upgrade.py tests/test_br03_preservation.py -q`。驗收使用模擬資料及 mock，沒有連線 IBKR。
- 測試結果：258 passed、1 warning、13.93 秒。完整輸出見 [R-08.log](../output/verify/wp0-r/R-08.log)。修改前受影響測試為 36 passed、1 warning、9.49 秒，見 [R-08-baseline.log](../output/verify/wp0-r/R-08-baseline.log)。
- 範圍限制：IBKR 並未提供可核實的 Theta 日數基準，所以其原始 Theta 仍只供診斷。ACT/365 只統一期限及 Theta 日數尺度，不驗證 IV、報價、模型價格或勝率校準。

### R-09 JSON／CSV／TXT 最終狀態一致 — PASS

- Commit: 本 R-09 證據提交，提交訊息為 `WP0-R: R-09 align report final status`。
- Files changed: `output_layer/report_generator.py`、`tests/test_report_summary_consistency.py`、`docs/FIX_LOG_WP0.md`、`output/verify/wp0-r/R-09.log`。
- 修正前，JSON 會按最終摘要正規化並重分類計算資料；同一個 `generate()` 仍把原始計算資料交給 CSV 與 TXT。CSV 沒有明確的整體最終決策狀態。修正後，CSV 與 TXT 都接收 JSON 同一份正規化後的 `calculations`；CSV 另外輸出 `trade_recommendation` 及 `final_status` 兩列，取自同一份 JSON `report_summary`。
- 新增離線回歸透過正式 `ReportGenerator.generate()` 同次寫出 JSON、CSV、TXT。測試以 NO_TRADE／候選買入資料確認 JSON 的 `NO_TRADE` 等於 CSV `trade_recommendation`，JSON 與 CSV 的 Module 26 行動同為 `CANDIDATE_ONLY`，TXT 顯示候選分析及觀望狀態。舊 CSV 相容測試仍通過。
- 測試命令是在 PowerShell 設定 `IBKR_ENABLED=False` 後執行 `python -m pytest tests/test_report_summary_consistency.py -q`。結果為 68 passed、1 warning、2.30 秒。完整日誌見 [R-09.log](../output/verify/wp0-r/R-09.log)。
- 驗收使用合成原始資料，沒有 IBKR 連線。CSV 的一般舊 helper 若被單獨呼叫且未提供摘要，不附加最終狀態列；正式 `generate()` 路徑會傳入 JSON 的摘要。

### R-10 Yahoo 缺值及跨來源合併 — PASS

- 修正 [Yahoo v2 parser](../data_layer/yahoo_finance_v2_client.py#L750) 與 [快速 client](../data_layer/yahoo_finance_quick.py#L143)，缺少或非有限的行情欄位不再以零代替；缺少的 Chart API 基本面欄位回傳 `None`。不合法的零值 underlying 價格視為缺值。`YahooFinanceSimpleClient` 回傳原始 API payload，沒有自行建立零值欄位，因此檢查後沒有需要修改的轉換程式。
- 修正 [DataFetcher](../data_layer/data_fetcher.py#L3233) 的 Yahoo 股票報價、基本面及 EPS 轉換。NaN 成交量及缺少的數值保留 `None`；依規格，Yahoo PE／EPS 的零值也視為不可用。一般欄位合併會讓有效數值補上 volume、PE、EPS 的零值 sentinel，Yahoo 的零值不會覆蓋 IBKR 的有效值。
- 修正 [IBKR／Yahoo 期權鏈合併](../data_layer/data_fetcher.py#L5559)，IBKR 的零 volume、OI、mid 或 mark 不會覆蓋 Yahoo 已有的非零值；IBKR 有效非零值可以取代 Yahoo 的零值。
- 舊斷言由 Yahoo NaN volume、PE／EPS 零值及 IBKR volume 零覆蓋 Yahoo volume 10，改為缺值必須是 `None`，或保留另一來源的有效值。新增 v2／quick parser、EPS 缺值、跨來源欄位合併及期權 volume／OI 合併的離線回歸。
- 測試命令在 PowerShell 設定 `IBKR_ENABLED=False`，執行 `python -m pytest tests/test_yfinance_resilience.py tests/test_data_fetcher_optional_clients.py tests/test_data_fetcher_default_expiry_integration.py tests/test_fundamentals_source_priority.py tests/test_volatility_data_policy.py -q`。結果為 38 passed、1 warning、3.80 秒。完整日誌見 [R-10.log](../output/verify/wp0-r/R-10.log)，修改前基線摘要見 [R-10-baseline.log](../output/verify/wp0-r/R-10-baseline.log)。
- 所有測試使用 mock 或合成資料，沒有連線 IBKR Gateway。唯一 warning 是 eventkit 的「There is no current event loop」DeprecationWarning。

### R-11 IBKR volume／OI 負值 sentinel 及行情取消 — PASS

- 修正 [IBKRClient._optional_int](../data_layer/ibkr_client.py#L2144)，任何負值、NaN、Inf 的 volume／OI 都轉為 `None`；0 保持為已收到的真實零值。`_get_option_open_interest_with_source`、`get_option_quote`、`get_option_greeks`、`_get_option_data`、`_convert_ticker_to_option_snapshot`、`_tick_available` 及兩條期權鏈快照等待路徑均使用這個規則。缺值會列入 `liquidity_missing_fields`，不再產生 `ibkr_ticker_*` 來源或 OI 日期推定。
- `get_bid_ask_spread` 建立的 `Option` 合約明確加入 `currency='USD'`。本項保留 `_is_valid_price` 將 0 視為可用的既有行為，因為規格要求只記錄這個限制，不在 R-11 擅自改變價格驗證。
- 非批次期權鏈的請求追蹤清單會在成功、例外及延遲行情重試前後於 `finally` 取消；批次 helper 原有 `finally` 亦保留。股息 generic tick 456 請求即使 adapter 回傳 `None`，只要請求已送出也會取消。完整行情請求／清理稽核如下：
  - `get_option_greeks`：期權及本地 Greeks fallback 的 underlying stock 在 `finally` 取消。
  - `get_option_quote`、`get_bid_ask_spread`、`_get_option_data`：單一期權請求在 `finally` 取消。
  - `start_stock_quote_monitor`／`stop_stock_quote_monitors`：持續監控由 stop 方法取消，不在讀取途中取消。
  - `get_stock_price_snapshot`、`get_option_quote_conditions`、`get_option_position_greeks`：snapshot／reqTickers 使用 active-request guard 清理。
  - `_snapshot_option_contract_batch`、`get_option_chain_snapshot`：批次及非批次每個合約於 `finally` 取消，延遲重試先取消再重新請求。
  - `get_stock_full_data`、`get_dark_pool_ticks`、`get_discrete_dividends`：各自的 stock／tick 及 generic tick 456 請求於 `finally` 取消；tick-by-tick stream 在 generator 結束時呼叫 `cancelTickByTickData(contract, tick_type)`。
- 新增測試覆蓋 `-1`／負值、0、None、NaN／Inf 的 volume／OI 轉換，side-specific OI 回退、`liquidity_missing_fields`、USD 價差合約、非批次例外清理及無 ticker 的股息請求清理。
- 測試命令在 PowerShell 設定 `IBKR_ENABLED=False`，執行所有 `tests/test_ibkr_*.py` 加上 `tests/test_option_snapshot_store.py tests/test_revalue_saved_option_snapshot.py`。結果為 154 passed、1 warning、21.34 秒。完整日誌見 [R-11.log](../output/verify/wp0-r/R-11.log)。所有測試使用 mock 或合成資料，沒有連線 IBKR Gateway。

### R-12 OI freshness 分級 — PASS

- [OI 品質檢查](../calculation_layer/ibkr_quote_quality.py#L214) 現在回傳兩個可區分的值：交易日年齡 2–5 日為 `stale_2_5_days`，超過 5 日為 `stale_over_5_days`。既有 warning `open_interest_may_be_stale` 與 `stale_open_interest` 保留，供既有報告和 gate 理解；兩者都不是 `fresh`，不會成為可執行建議。
- [Pipeline coverage](../calculation_layer/pipeline_option_diagnostics.py#L508) 同時輸出總 stale 數及兩個分級計數。文件 audit [audit_option_decision_docs.py](../scripts/audit_option_decision_docs.py#L119) 也同時輸出總數、2–5 日數和超過 5 日數，避免新值被舊的 `stale` 等值判斷漏算。
- 已稽核並保留下列 consumer 的既有 fail-closed 行為：`calculation_layer/option_candidate_comparator.py`、`calculation_layer/cross_ticker_ranker.py`、`calculation_layer/paper_snapshot_collector.py`、`calculation_layer/pipeline_option_diagnostics.py`、`scripts/compare_saved_rth_sessions.py` 及 `output_layer/option_decision_report.py`。這些路徑只把 `fresh` 視為新鮮，或只保存／呈現分級值，不會把 stale band 當成 fresh。
- 更新 [test_ibkr_quote_quality.py](../tests/test_ibkr_quote_quality.py) 的 3 日 fixture，並新增 6 日 fixture；新增 pipeline coverage 和文件 audit 的雙 band 計數測試。
- 測試命令在 PowerShell 設定 `IBKR_ENABLED=False`，執行 `tests/test_ibkr_quote_quality.py tests/test_pipeline_option_diagnostics.py tests/test_reconciliation_audit.py tests/test_cross_ticker_ranker.py tests/test_option_candidate_comparator.py tests/test_saved_rth_session_comparison.py tests/test_paper_snapshot_collector.py`。結果為 177 passed、1 warning、69.98 秒。完整日誌見 [R-12.log](../output/verify/wp0-r/R-12.log)。所有測試使用 mock 或合成資料，沒有連線 IBKR Gateway。

### R-13 報告顯示 OI 日期來源 — PASS

- 修正 [option_decision_report.py](../output_layer/option_decision_report.py#L60) 的四個 OI 日期顯示位置。所有日期都經由同一個 helper 加上來源標籤，不再輸出裸日期。
- `inferred_previous_trading_day_close` 顯示為 `推算：上一交易日收市`，`saved_local_oi_history` 顯示為 `本機保存歷史`，明確的 IBKR provider source 才顯示 `IBKR 提供`；其他來源會保留原值並顯示 `來源：...`，沒有 source 時顯示 `來源未提供`。沒有日期時仍顯示 `日期未確認`。
- OI 日期與 source 仍先經 exact contract identity 合併及 provenance conflict 檢查，渲染只增加證據標籤，不改寫 OI 值或 gate。
- 更新 [test_option_decision_report.py](../tests/test_option_decision_report.py) 的 inferred-date fixture，確認報告含 `推算：上一交易日收市`；舊的缺日期 fixture 仍顯示 `日期未確認`，不會產生無來源日期。
- 測試命令在 PowerShell 設定 `IBKR_ENABLED=False`，執行 `tests/test_option_decision_report.py tests/test_report_summary_consistency.py`。結果為 99 passed、1 warning、2.32 秒。完整日誌見 [R-13.log](../output/verify/wp0-r/R-13.log)。所有測試使用 mock 或合成資料，沒有連線 IBKR Gateway。

### R-14 Module 30 OI 歷史可用性 — PASS

- 修正 [report_generator.py](../output_layer/report_generator.py#L9237) 的 Module 30 formatter。`history_timestamp` 單獨存在不再被當成 OI change history。只有上游明確回傳 `oi_change_status=available` 且 `oi_change_source=saved_local_oi_history` 時，報告才顯示歷史 timestamp 和 dOI；其他情況統一顯示 `未計算（no_oi_history）`。
- 收緊 [module30_unusual_activity.py](../calculation_layer/module30_unusual_activity.py#L112) 的比較 guard。current／previous 兩組有 OI 的 rows 都必須有 `saved_local_oi_history` source、各自只有一個非空 as-of 日期，而且 current 日期晚於 previous 日期。推算上一交易日的 OI 不會用於日變化信號。
- 更新 Module 30 formatter fixture，新增 timestamp-only 回歸，確認不會顯示歷史 timestamp 或 dOI；strike-surface 和 Module 31 的既有 no-history guard 同步驗收。
- 測試命令在 PowerShell 設定 `IBKR_ENABLED=False`，執行 `tests/test_module30_unusual_activity.py tests/test_strike_surface_analyzer.py tests/test_module31_advanced_metrics.py`。結果為 20 passed、1 warning、2.16 秒。完整日誌見 [R-14.log](../output/verify/wp0-r/R-14.log)。所有測試使用 mock 或合成資料，沒有連線 IBKR Gateway。

### R-15 Module 22 缺失分數 — PASS

- 修正最後生效的 [Module 22 formatter](../output_layer/report_generator.py#L12881)。缺少 `liquidity_score` 現在顯示 `未提供（不視為通過流動性檢查）`，不會套用 100，也不會錯誤產生低流動性通過／警告判定。
- `data_completeness_score` 明確存在但為 `None` 時顯示 `數據完整度：未提供`，信心度降為低。沒有提供這個欄位時仍使用已計算的 coverage／推薦資料完整度，不以 100 作預設。
- 新增報告 fixture 驗證兩個缺失分數情況，並保留有數值且低於 50 的既有流動性警告行為。
- 測試命令在 PowerShell 設定 `IBKR_ENABLED=False`，執行 `tests/test_report_summary_consistency.py tests/test_strike_selection_report.py`。結果為 70 passed、1 warning、2.35 秒。完整日誌見 [R-15.log](../output/verify/wp0-r/R-15.log)。所有測試使用 mock 或合成資料，沒有連線 IBKR Gateway。
- 額外執行整個 `tests/test_module22_priority_a3.py` 時有一個既有 PositionTracker 測試失敗：`theta_per_contract` 得到 `None` 而測試期待 `-3.259`。該測試不在 R-15 驗收命令內，R-15 只改報告 formatter，未改 PositionTracker。

### R-16 刪除未有證據的 phase gates — PASS

- [audit_option_decision_docs.py](../scripts/audit_option_decision_docs.py#L412) 原本回傳四個固定 phase gate 狀態，沒有從 artifact 或測試證據計算。依規格允許的刪除方案，現已移除整個 `phase_gates` 欄位，不再宣稱未驗證的階段狀態。
- 更新 reconciliation 測試，確認輸出沒有 `phase_gates`，其餘文件一致性和唯讀行為維持不變。
- 測試命令在 PowerShell 設定 `IBKR_ENABLED=False`，執行 `tests/test_reconciliation_audit.py`。結果為 6 passed、無 warning、0.44 秒。完整日誌見 [R-16.log](../output/verify/wp0-r/R-16.log)。測試沒有連線 IBKR Gateway。

### R-17 保存報告不宣稱未執行的 Live refresh — PASS

- 修正 [revalidate_saved_report.py](../scripts/revalidate_saved_report.py#L23)。此工具目前只重渲染保存快照，default 與 `--snapshot-only` 都記錄 `live_refresh_attempted=False`，不再寫入 failed status、target 或 error。
- 保留函式參數和 CLI 參數以維持相容性，但沒有實際 refresh 呼叫時不會使用它們產生 Live 失敗證據。
- 新增 default-path regression，確認沒有 `live_refresh_status` 或 `live refresh failed` 字串；既有 snapshot-only 和資料新鮮度測試仍通過。
- 測試命令在 PowerShell 設定 `IBKR_ENABLED=False`，執行 `tests/test_revalidate_saved_report.py tests/test_report_data_freshness.py`。結果為 11 passed、1 warning、1.96 秒。完整日誌見 [R-17.log](../output/verify/wp0-r/R-17.log)。所有測試使用 mock 或合成資料，沒有連線 IBKR Gateway。

### R-18 Final Gates 與 H1／H2 — PASS

- R-18 確認原有 `option_decision_report.py` 的 Final Gates 不是正常 `ReportGenerator` 摘要的實際綁定。正式 TXT 摘要最後由 `output_layer/report_generator.py:11614` 的本地化 formatter 輸出，現在會使用同一個正規化 `option_candidate_comparison`，並渲染 `交易條件檢查（Final Gates）`。
- `output_layer/report_generator.py:12759` 將比較結果保存到摘要供 JSON/TXT 共用；`output_layer/report_generator.py:12815` 的 Final Gates formatter 只讀取候選已有的 `execution_gate`、覆核原因及阻擋原因，不把缺失資料推定為通過。
- H1/H2 測試位於 `tests/test_report_summary_consistency.py:62`。測試先以 `OptionCandidateComparator.compare` 建立 NVDA 行使價 115、2026-12-31、沒有 `account_context` 的 Short Put。H1 斷言 `execution_gate=review_required` 並含 `short_put_assignment_capital_unknown`，再經 `_build_report_summary` 及正式 formatter 斷言報告列出指派資金未知。H2 斷言 `independent_strategies` 沒有 `selected_candidate` 時，最終閘門標為暫不交易。
- 測試命令 `python -m pytest tests/test_report_summary_consistency.py tests/test_option_decision_report.py -q`。結果 **101 passed、1 warning、3.02 秒**。完整日誌見 [R-18.log](../output/verify/wp0-r/R-18.log)。測試只用本地合成資料，沒有連線 IBKR Gateway。
- 本項沒有改變方向或策略選擇規則。Final Gates 只補回正常報告入口的證據顯示，`independent_strategies` 的共同選擇行為仍按 R-02 的 WP1 記錄保留。

### R-19 FIX_LOG 誠實性修正 — PASS

- **T-01 舊聲明修正。** 舊紀錄曾寫「停用 IBKR 的說明已統一為中文」。`output_layer/report_generator.py:907` 仍輸出英文 `IBKR is OFF — option chain is unavailable...`，所以本項只可記為部分完成；本任務沒有把不在檔案清單內的報告提示翻譯成另一項功能修復。
- **T-04 遺漏補記。** R-11 已把 volume／OI 的負值、NaN、Inf 轉為 `None`，0 保留為真實值，並在 `data_layer/ibkr_client.py:2144` 及 R-11 測試中留下證據。舊紀錄未列 sentinel，現已補回。
- **T-28 遺漏補記。** R-16 已移除 `scripts/audit_option_decision_docs.py:412` 的無證據 `phase_gates`；R-17 已在 `scripts/revalidate_saved_report.py:44` 記錄 `live_refresh_attempted=False`。函式參數及 CLI 預設字串仍保留相容性，但未嘗試刷新時不會寫入失敗證據。
- **R-03 遺漏補記。** 依使用者「同意恢復 R-03，更新舊測試，只做離線驗收」的決定，`data_layer/ibkr_client.py` 的 `get_margin_what_if` 及三個 margin 測試已恢復。`whatIfOrder` 是唯讀保證金試算，沒有下單。
- **R-22 遺漏補記。** `scripts/wp0_live_batch_20261201.ps1` 仍未加入預檢，亦未執行；它會嘗試 GOOG、NVDA、KO、META 的 Live 批次，必須等 R-22 完成且得到使用者明確確認後才能執行。

#### T-02c 使用者 OI 例外原文

> User decision 2026-11-28: OI as-of inference APPROVED, LIMITED TO LIQUIDITY JUDGEMENT ONLY. oi_as_of = previous trading day close (16:00 ET), source labelled inferred_previous_trading_day_close, never ibkr_api; age 0–1 trading days INFO, 2–5 WARNING, >5 WARNING stale, never BLOCKER. FORBIDDEN for OI change (Module 30), Max Pain/GEX (Module 31), or any day-over-day OI comparison — those need saved local OI history.

#### T-29 舊斷言 → 新斷言 → 原因

| 任務 | 舊斷言（修正前） | 新斷言（修正後） | 原因及證據 |
| --- | --- | --- | --- |
| R-06 | 偏離平價時仍固定 `arbitrage_opportunity=False`、`theoretical_profit=0.0`。 | 超過既有成本容許值時回傳 `True` 及實際絕對偏差；沒有偏離時才是 `False`／`0.0`。 | 讓 Module 19 的訊號可由真實偏離觸發，保留成交未驗證。見 `calculation_layer/module19_put_call_parity.py` 及 R-06.log。 |
| R-07 | 事件資料不可用時把 `expected_crush_percent_points` 寫成 `0.0`。 | 不可用時為 `None`，並保留 `status=unavailable` 及原因；有效資料才有數值。 | 未知不可當成無收縮，避免下游錯誤解讀。見 `calculation_layer/module47_event_vol_crush.py` 及 R-07.log。 |
| R-08 | Module 16 Theta 用 252 交易日，主要 T／Module 22 用 ACT/365，消費端可能重複轉換。 | 期權 T、Theta 投射與主要 producer／consumer 採 ACT/365；未核實基準的值標為 `basis unverified`，不投射每日損耗。 | 統一期限基準並停止未核實 Theta 的虛假精度。見 R-08.log 及 R-08-blocker.log。 |
| R-09 | JSON 使用正規化狀態，CSV/TXT 仍可用原始資料，格式間可能出現不同最終狀態。 | JSON、CSV、TXT 由同一份正規化資料產生；CSV 額外保存 `trade_recommendation`／`final_status`。 | 防止同一執行結果跨格式矛盾。見 R-09.log。 |
| R-10 | Yahoo 缺值／NaN 轉成 0，IBKR 0 可覆蓋另一來源有效值。 | Yahoo 缺值維持 `None`；跨來源合併只以有效值補缺，不以 0 覆蓋另一來源有效值。 | 0 是真實觀測值時不能當成缺值，缺值也不能製造數據。見 R-10.log。 |

本項的四項更正均有檔案行號或既有 R-xx 證據。尚未存在於本分支的保存 NVDA TXT，不在本項繼續引用，按 R-20 處理為 `UNVERIFIED`。

### R-20 驗收 artifact — PASS

- 已逐項檢查 FIX_LOG 中的歷史數字及測試統計。R-01 至 R-18 的本輪測試數字均可在 `output/verify/wp0-r/R-01.log` 至 `R-18.log`（以及列出的 baseline/blocker log）核對。
- 規格舊紀錄引用的 NVDA 快照、重評 JSON/TXT、K=115 合約／報價／OI／EV／POP 數字在 R-24 前沒有提交；R-24 現已提交保存快照重評及其 acceptance audit，未以推測數字補回原始缺項。
- 審查清單及提交範圍記錄在 [R-20.log](../output/verify/wp0-r/R-20.log)。該 log 只記離線 artifact 狀態，不含 credentials、`.env`、Live IBKR 資料或交易指令。

### R-21 T-36 repository-side security — PARTIAL

- 工作樹掃描結果為 `.env` 不存在、`.env.example` 存在，沒有找到硬編碼 credential assignment。掃描只輸出路徑和行號，不輸出秘密值。`項目初始化.txt` 只保留欄位名稱和佔位符指引。
- R-21 當時的 `supabase_schema.sql` 僅啟用 RLS，沒有政策或匿名授權。後續 G-27 加入 FORCE RLS、明確撤銷 `PUBLIC`／`anon`／`authenticated` 權限、限制 `service_role` 為應用端寫入角色，並加資料檢查、唯一鍵及 `updated_at` trigger；G-27 驗收是離線檢查，尚未在遠端 Supabase 執行 schema。
- `data_layer/data_logger.py` 只呼叫四個 `insert_*` 方法；本次檢查的資料庫模組沒有匿名讀取路徑。完整離線結果見 [R-21.log](../output/verify/wp0-r/R-21.log)。
- **未完成且不能由本機 clone 證明。** Finnhub、RapidAPI、Yahoo OAuth、NVIDIA、Alpha Vantage、Massive、Supabase 等供應商 key 的撤銷／輪替 proof 尚未提供；Git 歷史清理也未執行。T-36 維持「部分完成，安全驗收未完成」，沒有把 R-21 當成秘密已撤銷或歷史已清理的證明。

### R-22 Live 批次預檢 — PASS（唯讀）

- `scripts/wp0_live_batch_20261201.ps1` 現在會先檢查 repository 路徑、`IBKR_ENABLED`、Gateway 4001 listener 及美股 RTH。任一項失敗會以非零碼停止，並在預檢階段不建立 ranking artifact；每個 ticker 也會寫入 `preflight_ok=true`。
- PowerShell parser 檢查為 0 errors。`IBKR_ENABLED=false` 的受控停止為 exit code 2；以 mocked no-listener probe 驗證 Gateway 分支同樣為 exit code 2、`gateway_port_4001_not_listening`，兩次均沒有 ranking artifact。真實 Gateway 沒有被停止。
- 本輪按使用者要求沒有連接 Gateway 或執行 Live 批次。R-22 只驗收預檢和停止條件，未把任何 Live JSON/TXT 當作本輪驗收證據。
- 完整預檢證據見 [R-22.log](../output/verify/wp0-r/R-22.log)。

### R-23 移除 stray notebook — PASS

- 已刪除規格基準中只含 Colab badge、沒有程式或數據的 `Untitled0.ipynb`。刪除是獨立提交，沒有改動其他 notebook 或 Web layer。

### R-24 全套離線驗收 — PARTIAL

- 受影響測試基線：`python -m pytest tests/test_report_summary_consistency.py tests/test_option_decision_report.py tests/test_cross_ticker_rank_runner.py -q`，結果 **278 passed、2 failed、1 warning、25.57 秒**。兩個失敗是既有報告斷言，完整輸出見 [R-24-baseline.log](../output/verify/wp0-r/R-24-baseline.log)。
- 全套離線測試：`python -m pytest -q`，PowerShell 設定 `IBKR_ENABLED=False`，結果 **1,121 passed、3 failed、1 skipped、5 warnings、175.99 秒**。失敗為 1 個 model benchmark 的 4 項 Theta expected-value check，以及上述 2 個既有報告斷言。`calibrated_probability_claim=false`，沒有宣稱機率已校準。完整 UTF-8 輸出見 [R-24-full-suite.log](../output/verify/wp0-r/R-24-full-suite.log)。
- NVDA 2026-11-25 保存快照只讀重評結果為 256 個候選、35 個可覆核、221 個診斷列，四策略各 64；共同決策為 `NO_TRADE`、合資格 0、沒有選中候選。重播來源 SHA-256 為 `ad26a84d5cd57fdbcebdf3003d0678e612f53ef3001f5a9ce102ce16e6b7ce16`。原始保存資料 acceptance audit 為 `FAIL`，現行重評 audit 為 `PARTIAL`，原因包括 88 列缺 payoff 輸入及資料來源限制。重評與 audit 產物已提交，原始輸入快照未納入 GitHub 發布分支，因此不能只靠該分支重播。這些 audit 的 PASS/PARTIAL 只代表列出的內部一致性和披露檢查，不代表供應商價格真值、OI 日期或樣本外勝率已驗證。證據見 [R-24-nvda.log](../output/verify/wp0-r/R-24-nvda.log)、[原始 audit](../output/verify/wp0-r/R-24-acceptance-NVDA.json) 及 [重評 audit](../output/verify/wp0-r/R-24-acceptance-NVDA-revalued.json)。
- 本項為 PARTIAL，原因是 3 個既有測試失敗、88 列 payoff 輸入不足及資料來源限制。R-24 全程離線，沒有連接 Gateway、下單、取消訂單或修改持倉。

### 規格逐項對照

本輪核對 24 項，24 項均已執行（100% task execution），其中 R-24 驗收結果為 PARTIAL。全套離線測試為 1,121 passed、3 failed、1 skipped、5 warnings；NVDA 保存快照重評已提交，但仍有 88 列 payoff 輸入不足及資料來源限制。T-36 的使用者端撤銷／輪替與 Git 歷史清理仍未完成，Live 驗收按使用者要求未執行。比例按 WP0-R 項目數計算。使用獨立工作樹 `D:/option_trading_system_wp0_r` 的 `codex/wp0-remediation-20261201` 分支，基準為規格列明的 `af9bde57`。主工作區的未提交修改不列入本輪發布。

| 項目 | 對照規格基準的結論 | 本輪完成度 |
| --- | --- | --- |
| R-01 供應商證據 | 屬實。比較器原先略過三個覆核條件，診斷器漏列交易所來源，成本檢查及排名共同決策也可能讓有證據缺項的合約通過。 | **完成，`b238322`**。見本頁證據。 |
| R-02 摘要門檻 | 屬實。原條件只在 `joint_comparison` 啟動。獨立策略即使有合格候選，按設計也不產生共同候選。 | **完成，`3626136`**。見本頁證據。 |
| R-03 保證金試算 | 屬實。原實作及三個原測試已恢復。按使用者確認，舊停用測試改驗連線失敗時停止請求。主分析流程的實際呼叫點仍缺。 | **完成，`10b6973`**。見本頁證據。 |
| R-04 時間戳預設 | 屬實。設定預設已恢復 `True`，範本中的 `False` 覆寫保留。 | **完成，`455859b`**。見本頁證據。 |
| R-05 IBKR 連線中繼資料 | 屬實。明確失敗會顯示連線失敗及 `NO_TRADE`。舊格式缺少明確成功紀錄時顯示未提供。 | **完成，`9c11d6f`**。見本頁證據及入口資料限制。 |
| R-06 買賣權平價 | 屬實。偏離超出門檻時，模組 19 現在回傳理論訊號和差額，保留成交未驗證標示。 | **完成，`f1bdb58`**。見本頁證據。 |
| R-07 事件波動率 | 屬實。模組 47 在無可用事件資料時保留缺值及原因，TXT 會省略未能估算的收縮幅度。 | **完成，`4270f24`**。見本頁證據。 |
| R-08 Theta 日基準 | 模組 16、美式 CRR、期限 `T` 與主要消費端已統一 ACT/365；明確核實的舊 252 日資料只轉換一次；未核實值不參與日損耗及組合 Theta 投射。EV Engine 不再接受沒有精確曆日期限的交易日 DTE。 | **完成，258 項離線測試通過**。IBKR Theta 日數本身仍未核實，僅保存供診斷。見 R-08 證據。 |
| R-09 JSON／CSV／TXT | 屬實。正式生成流程原先只正規化 JSON；CSV／TXT 用原始計算資料，CSV 沒有最終狀態欄位。現由正式入口共用 JSON 正規化計算結果，CSV 寫入摘要 `trade_recommendation` 和 `final_status`。 | **完成，本項 68 項離線測試通過**。見 R-09 證據。 |
| R-10 Yahoo 缺值 | 屬實。Yahoo v2／quick 與 DataFetcher 對缺失欄位的零值預設，以及 IBKR 零量覆蓋 Yahoo 有效成交量的問題均有實際路徑。Simple client 只回傳原始 payload。 | **完成，本項 38 項離線測試通過**。見 R-10 證據。 |
| R-11 IBKR 無效成交量／OI | 屬實。原整數轉換、等待統計、OI 來源和快照 schema 都可接受負值，非批次鏈只在成功路徑取消，價差合約缺 USD。 | **完成，本項 154 項離線測試通過**。見 R-11 證據。 |
| R-12 OI 過期分級 | 屬實。品質檢查原先把 2–5 日及逾 5 日都標為 `stale`，pipeline 與文件 audit 也只計舊值。 | **完成，本項 177 項離線測試通過**。新值為 `stale_2_5_days` 及 `stale_over_5_days`，見 R-12 證據。 |
| R-13 OI 日期來源 | 屬實。OI 日期原先在四個位置裸顯示，source 只用於 conflict detection，沒有給讀者看。 | **完成，本項 99 項離線測試通過**。所有日期顯示已附 source label，見 R-13 證據。 |
| R-14 模組 30 OI 歷史 | 屬實。formatter 原先只要有 `history_timestamp` 就會推定可用，且上游 guard 沒有要求每個有 OI row 都有日期。 | **完成，本項 20 項離線測試通過**。已要求明確本機歷史狀態和完整日期 guard，見 R-14 證據。 |
| R-15 模組 22 缺失分數 | 部分屬實。最後 formatter 的 liquidity score 確實以 100 作缺值 fallback；data completeness 目前由 helper 計算，未見直接 100 fallback。 | **完成，本項 70 項離線測試通過**。缺值顯示未提供且不視為通過，見 R-15 證據。 |
| R-16 驗收階段狀態 | 屬實。audit 輸出原有四個沒有證據來源的固定 phase gate 狀態。 | **完成，6 項離線測試通過**。已刪除 `phase_gates` 欄位，見 R-16 證據。 |
| R-17 保存報告的即時刷新 | 屬實。default path 原先在沒有 refresh 呼叫時仍宣稱 failed。 | **完成，本項 11 項離線測試通過**。未嘗試時只記錄 `live_refresh_attempted=False`，見 R-17 證據。 |
| R-18 Final Gates 與 H1／H2 | 屬實。原有 Final Gates 位於另一個報告層，正常 `ReportGenerator` 綁定沒有輸出；現已把正規化比較結果接入正式摘要並加入 H1/H2 離線測試。 | **完成，見 R-18 證據**。 |
| R-19 修復紀錄 | 屬實。英文停用提示、volume／OI sentinel、T-28 phase gate／Live refresh、R-03 restoration、R-22 批次及 T-29 舊→新斷言均已補記；R-24 再補充保存快照重評限制。 | **完成，見 R-19 證據**。 |
| R-20 驗收證據 | 屬實。規格基準的 Git tree 不含原始 NVDA artifact；R-24 另提交離線重評產物及 acceptance audit，未把它們當作供應商真值。 | **完成，歷史缺證數字仍逐行標示 `UNVERIFIED`，見 R-20.log**。 |
| R-21 金鑰與 RLS | 部分核實。工作樹沒有 `.env`，硬編碼秘密掃描為 0；[SQL](../supabase_schema.sql#L70) 四張表均啟用了 RLS 且沒有匿名政策。[資料庫用戶端](../data_layer/database_manager.py#L19) 只以環境 key 做 REST insert。供應商撤銷／輪替 proof、部署狀態及 Git 歷史清理不能由 clone 證明。 | **部分完成，安全驗收未完成，見 R-21.log**。 |
| R-22 Live 批次 | 屬實。[腳本](../scripts/wp0_live_batch_20261201.ps1) 原本沒有預檢，目標時間過後可直接啟動，個別 ticker 失敗也會繼續下一個。 | **完成預檢修復，見 R-22.log**。本輪只做離線預檢驗收，未執行 Live。 |
| R-23 Colab 檔案 | 屬實。規格基準含 `Untitled0.ipynb`，只有一格 Markdown badge。 | **完成，已獨立刪除。** |
| R-24 全套驗收 | 規格基準缺少原始 NVDA 快照及舊測試日誌。現有本機驗收紀錄不等於重跑證據。 | **PARTIAL，已完成離線重跑並提交完整 logs、NVDA 重評及 audit；全套測試 3 個失敗，仍有 88 列 payoff 輸入不足。** |

### 附錄 A 核對

| 項目 | 程式碼對照 |
| --- | --- |
| A-01 方向 | 屬實。技術方向在候選稽核為 `BLOCKER`，獨立策略的共同決策只作方向評估。詳見 R-02。 |
| A-02 Web | 屬實。Flask 路徑仍有 mock 成功回傳及獨立策略推薦。IV Rank 缺值預設 50，技術門檻用支撐判斷接近阻力、用阻力判斷接近支撐。見 [app.py](../web_layer/app.py#L336)。 |
| A-03 多格式 | 屬實。R-09 是具體狀態不一致；全部輸出欄位的正規化仍為後續項目。 |
| A-04 日基準 | R-08 已統一期限 `T` 及可用於投射的 Theta 為 ACT/365。已核實的舊 252 日 Theta 在單一邊界明示轉換；未核實的 IBKR Theta 不轉換、不投射。Charm 與歷史波動率仍各按其自身定義使用 252 交易日。詳見 R-08。 |
| A-05 0.30 IV | 屬實。[模組 22](../calculation_layer/module22_optimal_strike.py#L1027) 及 [模組 25](../calculation_layer/module25_volatility_smile.py#L792) 均有預設 0.30。模組 22 的部分回傳已有 `default` 標籤。 |
| A-06 50 分 | 部分屬實。[排名器](../calculation_layer/cross_ticker_ranker.py#L2197) 多處使用中間值，有些附 `unavailable` 或來源欄位，缺統一的佔位標記。 |
| A-07 未使用程式片段 | 屬實。[資料擷取器](../data_layer/data_fetcher.py#L8806) 有不可達的 fallback 片段，正式方法另在第 3079 行。 |
| A-08 資料路徑 | 多個 Yahoo client、未接到正式路徑的 StreamManager、16:00 與 16:15 兩個收市口徑均可定位。Module 2／hybrid 每條路徑及重試的實際覆蓋待專項驗證。見 [session_utils.py](../data_layer/session_utils.py#L25)。 |
| A-09 計算公式 | 部分屬實。模組 11 的 `exp(+qT)` 是從平價方程反解現貨，與模組 19 的 `S·exp(-qT)` 方向一致。[模組 6](../calculation_layer/module6_hedge_quantity.py#L196) 拒絕負 Delta，[模組 42](../calculation_layer/module42_volatility_forecast.py#L204) 有 0.20 備援，[模組 17](../calculation_layer/module17_implied_volatility.py#L588) 可回傳未收斂值並附旗標。[Volga](../calculation_layer/module16_greeks.py#L1021) 缺股息折現因子，是否要除以 100 取決於報告選定的導數單位。 |
| A-10 保存證據 | 問題在 `newbug_by_muse.md` 有記載。**UNVERIFIED** — 7 個 collection、88 列及 128 張合約的舊統計在規格基準缺原始佐證，不能當成已驗證數據。 |
| A-11 舊快照 | [hot_options.json](../hot_options.json) 的到期月份確已過期，檔案仍含舊年化報酬數值。文件的各批統計、利率日期及來源需各自核對。 |
| A-12 報告常數 | 部分屬實。指定價格和日期存在於字串替換規則，未見它們被當成計算輸入。[PCR](../output_layer/report_generator.py#L6106) 確實以成交量 PCR 作情緒解讀的備援且沒註明來源。缺流動性給 100 見 R-15。 |
| A-13 設定 | 屬實。設定仍有 `OPTION_MULTIPLIER=100` 及 `IBKR_ENABLED=False` 預設；合約乘數解析另有嚴格檢查。 |
| A-14 OI 統計 | 屬實。現有統計依賴合併的 `stale` 欄位。詳見 R-12。 |
| A-15 OI 歷史驗證 | 部分屬實。Module 30 的內部方法依靠入口檢查。曲面分析以第一個非空來源補頂層欄位，兩側逐列條件另有獨立 guard。未證實可由正常入口繞過。 |

IBKR 原始 OI 值與 OI 日期是獨立欄位。程式在有 OI 值及觀察時間時可推算上一交易日的收市日期。沒有 OI 值時直接標為 `unavailable`。有值但無法確定日期時才可能出現 `open_interest_age_unavailable`。因此本機連線失敗會中斷資料取得，而日期警告本身無法判斷 Gateway 或 OPRA 的狀態。依規格，推定日期只供流動性判斷。

## WP1-min

### M-00 Gateway session explicit live/paper — PASS

- 發布提交 `f5cd69e`，WP1-min: M-00 explicit Gateway session。
- Scope: all current tracked Gateway connection paths were audited, including entries outside the original M-00 file list. No live or paper Gateway connection was made during this task. All verification was offline.
- Files changed (tracked): `config/settings.py`, `data_layer/data_fetcher.py`, `data_layer/ibkr_client.py`, `main.py`, `output_layer/option_decision_report.py`, `output_layer/report_generator.py`, `run_cli_scanner.py`, `run_cli_scanner_tech.py`, `scanner_service.py`, the IBKR/session scripts and batch wrappers listed below, `utils/disconnect_ibkr.py`, the two saved IBKR probe scripts under `output/verify/`, seven focused test files, this FIX_LOG, and the three M-00 verification logs. Local ignored file: `run_batch_resume.ps1` was updated in the working tree and is not tracked.
- 發布提交共 36 檔，新增 1,124 行，刪除 151 行。原載新增 800 行、刪除 140 行係本機初版嘅統計。以 `git show --shortstat f5cd69e` 核對發布差異。
- Old behaviour → New behaviour: CLI and wrapper paths could select Live or Paper at import time, from a silent default, or from a fixed port. Each connecting entry now receives an explicit `live` or `paper` choice and resolves its host/port through `resolve_ibkr_connection_target`; no stated mode produces a dry-run, no-connection result.
- Resolver 要求有效模式。預設 Paper 4002、Live 4001 可由環境覆寫。預檢只探測指定連接埠。 [解析](../data_layer/ibkr_client.py#L257) · [預檢](../data_layer/ibkr_client.py#L335) · [設定](../config/settings.py#L28)
- DataFetcher 取得聲明模式後先建立 IBKR client。CLI 在無聲明時走停用 IBKR 嘅流程。 [DataFetcher](../data_layer/data_fetcher.py#L856) · [CLI](../main.py#L7679)
- Scanner 同 CLI 傳遞聲明模式至共用唯讀連線同深入分析。 [Scanner 連線](../scanner_service.py#L202) · [深入分析](../scanner_service.py#L549) · [Scanner CLI](../run_cli_scanner.py#L33) · [技術分析 CLI](../run_cli_scanner_tech.py#L32) · [Scanner 入口](../scanner_service.py#L1254)
- 排名及時段批次將聲明模式傳入掃描及輸出。 [跨標的模式](../scripts/run_cross_ticker_rank_scan.py#L88) · [預演及解析](../scripts/run_cross_ticker_rank_scan.py#L773) · [Long Call](../scripts/run_long_call_scan.py#L36) · [每小時掃描](../scripts/run_hourly_rth_scan_session.py#L65) · [證據掃描](../scripts/run_rth_option_evidence_session.py#L45) · [排程 Long Call](../scripts/run_long_call_scan_scheduled.bat#L3) · [每小時批次](../scripts/run_hourly_rth_scan_session.bat#L3) · [證據批次](../scripts/run_rth_option_evidence_session.bat#L4) · [PowerShell 預檢](../scripts/wp0_live_batch_20261201.ps1#L1)
- 唯讀探測按聲明模式解析連接埠。保存報告覆核係離線入口。 [供應商](../scripts/probe_provider_connectivity.py#L137) · [FX](../scripts/probe_ibkr_fx_conversion.py#L121) · [期權行情](../scripts/probe_rth_option_quality.py#L320) · [日線](../scripts/validate_price_forecasts.py#L26) · [保存報告](../scripts/revalidate_saved_report.py#L23)
- Gateway 清理工具要求明確聲明及解析指定連接埠。 [解析](../utils/disconnect_ibkr.py#L20) · [入口](../utils/disconnect_ibkr.py#L62)
- 保存嘅驗證探測指令要求聲明模式。舊 2026-11-18 launcher 屬本機歷史材料，發布樹缺檔。現行唯讀手動探測工具已移至 [`tools/manual_probes/`](../tools/manual_probes/README.md)，要求明確 `--paper`／`--live`，並拒絕同聲明模式不符嘅連接埠。
- 本機忽略嘅 `run_batch_resume.ps1` 據歷史記錄曾加入 `-Mode live|paper`，其本機內容屬 UNVERIFIED。
- 報告工作階段記錄聲明、來源同不符欄位。 [報告正規化](../output_layer/option_decision_report.py#L238) · [TXT](../output_layer/report_generator.py#L896) · [跨標的報告](../scripts/run_cross_ticker_rank_scan.py#L302) · [Long Call](../scripts/run_long_call_scan.py#L322) · [每小時報告](../scripts/run_hourly_rth_scan_session.py#L397) · [時段報告](../scripts/run_rth_option_evidence_session.py#L299) · [預測驗證](../scripts/validate_price_forecasts.py#L81)
- 2026-12-08 歷史補驗修正成功掃描及缺少正股報價時遺失工作階段。保存快照重評標明歷史行情，已知連接埠不符時標示 `UNVERIFIED`。 [連線狀態](../scripts/run_cross_ticker_rank_scan.py#L823) · [結果來源](../scripts/run_cross_ticker_rank_scan.py#L1194) · [報告正規化](../output_layer/option_decision_report.py#L238)
- 歷史補驗用 mock 覆蓋已知連接埠不符、Paper 掃描成功、缺少正股報價及離線重評。 [工作階段](../tests/test_ibkr_report_metadata.py#L83) · [掃描](../tests/test_ibkr_report_metadata.py#L137) · [保存快照](../tests/test_ibkr_report_metadata.py#L196)
- 修正前新測試有 4 項失敗、5 項通過。修正後的 8 個測試檔共 77 項通過、1 項警告，11.03 秒。補驗修改了掃描入口、報告的工作階段段落、對應測試、這份紀錄及 `M-00.log`，共 5 個檔案，增加 161 行、減少 24 行。補驗未連接 Gateway，Paper RTH 重驗列入 M-10。 [補驗命令及日誌](../output/verify/wp1-min/M-00.log)
- Web UI decision: `web not used — deferred`. `web_layer/app.py:43` and `web_ui/web_app.py:37` instantiate services without a mode, and the data/scanner services refuse a connection without a stated session. M-09 is skipped as instructed.
- Acceptance scan: `output/verify/wp1-min/M-00-source-scan.log` records all connection call sites and remaining port literals. Remaining `4001/4002` literals are resolver/settings defaults, settings validation, explanatory text, and the M-00 session batch fallback. No `IBKR_USE_PAPER = False` import-time selector remains.
- Test command: `$env:IBKR_ENABLED='False'; python -m pytest tests/test_ibkr_connection_target.py tests/test_ibkr_report_metadata.py tests/test_ibkr_helpers.py tests/test_ibkr_option_model_mapping.py tests/test_ibkr_stock_full_data_mapping.py tests/test_ibkr_option_chain_coverage.py tests/test_data_fetcher_optional_clients.py tests/test_cross_ticker_rank_runner.py tests/test_scanner_phase7_workflow.py tests/test_rth_option_evidence_session.py tests/test_hourly_rth_scan_session.py tests/test_revalidate_saved_report.py tests/test_json_export_stability.py tests/test_option_calculation_units.py -q`
- Test result: `161 passed、1 warning、17.95 秒`; log [M-00.log](../output/verify/wp1-min/M-00.log)。Baseline before WP1 edits was `62 passed、1 warning、15.41 秒`; log [M-00-M-01-baseline.log](../output/verify/wp1-min/M-00-M-01-baseline.log)。Python compile、PowerShell parse and offline `--help` checks also passed.
- IBKR session: stated=none for all tests, mode=unknown/offline, port=none, host=none, market_data_type=unknown, session_mismatch=false. No Gateway was connected and no order path was exercised.
- Known limitation: `run_batch_resume.ps1` is ignored and therefore remains a local working-tree change. The archived 2026-11-18 launcher remains historical evidence only. Web is deferred by the user's decision.

### M-01 Theta basis - PASS

- User approved the M-01 test-scope expansion on 2026-12-07. The stale assertion in `tests/test_ibkr_local_calculation_fallback.py:114` was therefore included in this task and updated from the old producer label.
- Confirmed old behavior: `data_layer/data_fetcher.py:2625-2627` assigned locally calculated Module 16 Theta `USD per trading day`, basis `252 trading days`, and `verified=True`. Module 22 then treated that label as verified and applied the `252/365` conversion again.
- New behavior: DataFetcher now accepts the local value as verified only when Module 16 returns the American Greeks model identity, `theta_unit='USD per calendar day'`, and `theta_day_count_basis='365 calendar days'`. Otherwise it records both fields as `basis unverified` and sets `theta_day_count_basis_verified=False`, so Module 22 does not project the unverified provider value as daily loss. The benchmark reference Theta is now `/365.0` and its detail states `theta is USD/calendar day`.
- Files changed: `data_layer/data_fetcher.py`, `calculation_layer/model_benchmarks.py`, `tests/test_option_calculation_units.py`, `tests/test_ibkr_local_calculation_fallback.py`, and this FIX_LOG. No Module 16, Module 22, Theta threshold, or live Gateway code was changed.
- End-to-end test: `test_data_fetcher_module16_theta_reaches_module22_without_rescaling` builds a contract through DataFetcher local fallback, checks the `365 calendar days` label and unit, compares Theta with the Module 16 result, and verifies Module 22 normalization leaves it unchanged rather than multiplying by `252/365`.
- Both final commands were run with `$env:IBKR_ENABLED='False'`; exact commands and complete output are in [M-01.log](../output/verify/wp1-min/M-01.log).
- Focused result: `35 passed, 1 warning, 11.74s`.
- R-08 regression result: `256 passed, 1 warning, 13.44s`.
- The user then approved the report-test wording and fixture alignment offline. `tests/test_option_decision_report.py:348` now uses the canonical `執行品質` label for the `execution` gate. `:548` now supplies explicit paper-session evidence in its fixture, allowing the existing report safety condition to display a model preference without connecting to Gateway. No report production logic or live connection was changed for this alignment.
- Exact label change: `'252 trading days'`, `verified=True` -> `'365 calendar days'`, `theta_unit='USD per calendar day'`, `verified=True` for the confirmed Module 16 path. Unverified paths now use `'basis unverified'` and `False`.

### M-02 IV 單位 — PASS

- 發布提交 `cbe4969`，發布父提交 `3744c5f`。歷史測試基線 **UNVERIFIED — hash not in repo**，原日誌指本機開發歷史。今輪在發布基準重跑 IV 單位及估值測試。 [離線基線](../output/verify/wp1-reacc/RA-01.log)
- 主流程讀取期權鏈 IV 及寫回 Module 17 計算結果時，均透過 `volatility_units` 處理單位。原先把明確的小數 IV `1.20` 換算成 `0.012`。修正後，Call 及 Put 的 Module 17、Greeks 重算與合約欄位均取得 `1.20`，百分比欄位為 `120.0`。寫回使用 Module 17 未經百分比欄位四捨五入的小數值。[IV 讀取](../main.py#L3387) · [合約寫回](../main.py#L660)
- Module 26 原先以 1.2% 評估 `1.20`。修正後，以 120% 套用原有高 IV 扣 10 分規則。Module 27 識別明確的小數與百分比欄位，模型輸入為 `1.20`，顯示欄位為 120%。在歷史波動率為 40% 的驗收案例，IV/HV 由 `0.03` 修正為 `3.0`。[Module 26](../calculation_layer/module26_long_option_analysis.py#L434) · [Module 27](../calculation_layer/module27_multi_expiry_comparison.py#L654)
- Module 29 原先把 `0.55` 及 `1.20` 當成低於 20%，扣 5 分。修正後，55% 及 120% 按原有高於 50% 的門檻加 10 分。15% 的測試案例仍符合扣 5 分的條件，缺失或無效 IV 跳過 IV 評分。[Module 29](../calculation_layer/module29_short_option_analysis.py#L238)
- 生產差異共 4 個檔案，新增 88 行、刪除 89 行。驗收證據同時提交本紀錄及 `output/verify/wp1-min/M-02.log`。
- 專項 pytest 使用暫存測試檔及模擬報價，基線為 8 失敗、2 通過、1 個警告。修正後 10 通過、1 個警告。既有相關測試 220 通過、1 個警告。現有測試斷言原樣重跑，專項命令及案例可由日誌重現。IBKR 驗收模式為離線。[測試命令及輸出](../output/verify/wp1-min/M-02.log)

### M-03 短倉止損與倉位 — PASS

- 發布提交 `6a835c8`，發布父提交 `cbe4969`。歷史測試基線 **UNVERIFIED — hash not in repo**。今輪在發布基準重跑短倉張數同止損所在嘅報告測試。 [離線基線](../output/verify/wp1-reacc/RA-01.log)
- $2.00 短倉在原有 50% 止損比例下，回補止損價由 $1.00 改為 $3.00。若四捨五入令極低權利金嘅回補價等於入場價，止損價按美分向上取整。
- $16,640 帳戶嘅 5% 預算係 $832。原版會按 $0.50 權利金建議 16 張。修正後，缺少每張保證金或最大虧損時回傳 0 張及 `short_sizing_requires_margin_or_max_loss`。每張需要 $10,000 資金嘅現金擔保 Put 亦回傳 0 張。
- 短倉以每張所需資金與最大虧損中較高嘅可用數值計張數。短 Put 以行使價減權利金再乘合約乘數及張數計最大虧損。單腿短 Call 嘅最大虧損標為 `unlimited`。決策已核實備兌時，使用股票連同期權嘅組合風險欄位。單一及多倉位計算均移除權利金倍數估算。Long 以權利金預算計算，保留原有最低一張規則。[倉位計算](../calculation_layer/module28_position_calculator.py#L73)
- Module 28 讀取既有共同決策選定且符合執行檢查嘅合約，採用該合約嘅權利金、策略、行使價及資金需求。獨立比較四策略而未選定合約時顯示跳過。[主流程](../main.py#L1460)
- 程式及測試差異共 3 個檔案，新增 315 行、刪除 119 行。另附本紀錄及驗收日誌。
- 以 `IBKR_ENABLED=False` 執行離線 pytest，144 個通過、1 個 eventkit 棄用警告，13.58 秒。原有測試斷言保留。新增測試覆蓋指定三個短倉情境、報告、未選定策略、多倉位虧損及 Long 倉位計算。[測試](../tests/test_report_summary_consistency.py#L987) · [指令與日誌](../output/verify/wp1-min/M-03.log)

### M-04 策略方向與指派 EV — PASS

- 發布提交 `0a85117`，發布父提交 `6a835c8`。歷史測試基線 **UNVERIFIED — hash not in repo**。今輪在發布基準重跑入場時機同候選比較測試。 [離線基線](../output/verify/wp1-reacc/RA-01.log)
- 入場時機原先對四種策略一律用損益兩平距離觸發等待。修正後，例子中損益兩平距離 8%、預期波幅 5% 時，Long 回傳 `wait`，Short 可進入人工評估。Short 案例仍會因闊價差回傳 `wait`。[入場時機](../calculation_layer/entry_exit_timing.py#L50)
- 入場時機、跨標的掃描及單腿損益診斷使用同一方向映射。Long Call／Short Put 向上，Long Put／Short Call 向下。測試以股價 105 同觸發價 100 驗證三條路徑四種策略。[方向映射](../calculation_layer/entry_exit_timing.py#L9) · [掃描](../calculation_layer/cross_ticker_ranker.py#L1199) · [損益診斷](../calculation_layer/pipeline_option_diagnostics.py#L681)
- 指派懲罰 20% 下，短倉合約 EV −$500 原先顯示 −$400，修正後為 −$600。正 EV +$500 嘅同一案例為 +$400。[指派 EV](../calculation_layer/option_candidate_comparator.py#L831)
- 生產差異共 4 個檔案，新增 22 行、刪除 9 行。另附本紀錄及離線測試日誌。
- 在乾淨工作樹執行專項與既有測試，232 個通過、1 個 eventkit 棄用警告，70.38 秒。專項採用暫存測試檔，原有斷言保留。[可重現指令與日誌](../output/verify/wp1-min/M-04.log)

### M-05 提早平倉估值與 EV 評分 — PASS

- 發布實作提交 `bf6b24b`，WP1-min: M-05 early-hold EV and risk denominator。歷史測試工作樹 **UNVERIFIED — hash not in repo**。 [發布基準重跑](../output/verify/wp1-reacc/RA-01.log)
- Files changed: `calculation_layer/expected_value_engine.py`; `tests/test_expected_value_engine_regime.py`; this FIX_LOG; `output/verify/wp1-min/M-05.log`.
- Old behaviour → New behaviour: 提早平倉把持有日當到期日並只用內含價值 → 以持有日的標的分布及剩餘 DTE 用 Black–Scholes 評估期權市價。到期案例保留純內含價值。事件 IV 回落只在事件已發生且尚有時間價值時重估市價，並以同一標的分布對 Long／Short 等額反向反映。IV/HV >= 1.25 不再把模擬波動率加 0.08。Short Put 回報分母由權利金改為 `K - premium` 的每股最大虧損，無限風險 Short Call 不報回報比率。EV overlay 只透過 EV 一次加入，分數不再重複加 overlay。
- Old assertion → New assertion: 舊事件測試要求到期仍有 Long premium 扣減 → 驗證到期事件時間價值調整為 `$0`，7 日提早平倉仍有剩餘時間價值，事件後 Long／Short 的市價調整等額反向，並驗證 Short Put 的 `$20 / $9,900 ≈ 0.00202` 回報比率。
- IV/HV choice: rich IV 保留同一 underlying distribution，移除原先 Long 的 `+0.08` volatility multiplier。高 IV 的風險溢價仍按原有 overlay 計算，避免把昂貴 IV 轉成更寬的 Long 損益分布。
- Test command: `$env:IBKR_ENABLED='False'; $env:RUN_IBKR_INTEGRATION_TESTS='0'; python -m pytest tests/test_expected_value_engine_regime.py -q` → `18 passed in 1.71s`; regression command → `242 passed, 1 warning in 50.14s`. 完整輸出見 [M-05.log](../output/verify/wp1-min/M-05.log)。
- IBKR session: stated=none, mode=offline, port=none, host=none, market_data_type=unknown, session_mismatch=false. No Gateway or order path was exercised.
- Artifact: [M-05.log](../output/verify/wp1-min/M-05.log).
- Known limitation: 提早平倉使用無股息、零利率 Black–Scholes 作為目前 EV 引擎的剩餘期限標記估值。M-05 檔案範圍未列利率或股息資料入口，因此未自行新增資料來源。

### M-06 方向只作評估 — PASS

- 發布實作提交 `bc69f63`，WP1-min: M-06 direction assessment only。
- Files changed: `calculation_layer/joint_option_decision.py`; `calculation_layer/cross_ticker_ranker.py`; `output_layer/report_generator.py`; `tests/test_joint_option_decision.py`; `tests/test_option_decision_report.py`; this FIX_LOG; `output/verify/wp1-min/M-06.log`.
- User decision: “direction should only be assessed, and counter-trend (逆勢) options must still be shown and labelled.” This is implemented in the joint candidate metrics, candidate gate audit, and report output.
- Old behaviour → New behaviour: 方向不吻合／中性／缺失可使 joint comparison 失去候選；ranker 將方向標成 BLOCKER；獨立策略沒有 `selected_candidate` 時報告立即回傳觀望 → 方向以 `aligned=1.0`、`neutral/unavailable=0.5`、`against=0.0` 評分並列出警告。此分數只影響候選排序，不是資格閘門。方向不再加入 selection blockers。ranker gate 對不吻合標 WARNING，明確記錄 `selection_gate=false`。獨立 scope 報告會先讀策略結果；沒有可列結果時，明確顯示 `NO_TRADE (no joint candidate)`。備兌短 Call 的方向沿用共同決策之持股加 Call 部位基礎。
- Old assertion → New assertion: 原測試要求逆勢、中性或方向缺失的候選不可合資格 → 改為驗證候選仍合資格並保留 `against`／`neutral`／`unavailable` 標籤及方向警告；報告測試由硬性阻擋改為警告。新增 ranker gate、備兌 Call 方向、獨立 scope 策略結果不被短路，以及無共同候選時報告明確 NO_TRADE 的回歸。
- Evidence: 離線執行 joint decision、ranker、決策報告、候選比較、最終交易計畫、摘要一致性、snapshot model details 及 saved snapshot revaluation 測試，`271 passed, 1 warning, 59.41s`。警告為既有 eventkit asyncio deprecation。完整指令及輸出見 [M-06.log](../output/verify/wp1-min/M-06.log)。
- IBKR session: stated=none, mode=offline, port=none, host=none, market_data_type=unknown, session_mismatch=false. No Gateway or order path was exercised.
- Known limitation: direction score weights are explicit ranking policy values, not statistically calibrated probabilities. The system still exposes confidence as uncalibrated where applicable.

### M-07 Module 32 主到期日鏈配對 — PASS

- 發布實作提交 `873a333`，WP1-min: M-07 restore primary expiry chain。原引用識別本機開發提交。
- Files changed: `main.py`; this FIX_LOG; `output/verify/wp1-min/M-07.log`. The Module 27 expiry loop is unchanged.
- Old behaviour → New behaviour: Module 27 的最後迴圈會把 `calls_df`／`puts_df` 留在最後處理的到期日，第二輪 Module 30、31、32 卻配上主到期日 DTE → 在第二輪模組之前，按 `analysis_data['expiration_date']` 從已保存的 `option_chain_by_expiry` 取回主到期日 Call／Put 鏈。若主鏈不存在，清空兩側資料，讓相關模組略過，避免把其他到期日鏈與主到期日 DTE 混算。
- Old assertion → New assertion: 原有測試沒有覆蓋兩個到期日的第二輪鏈傳遞。兩到期日端到端 fixture 使用主鏈 K=100、最後到期鏈 K=200，確認最後到期日確實有被抓取，並斷言第二輪 Module 32 的垂直價差、Iron Condor、Straddle／Strangle 六次呼叫全部收到 K=100 主鏈。完整 fixture 與呼叫記錄見 [M-07.log](../output/verify/wp1-min/M-07.log)。
- Baseline before edit: `python -m pytest tests/test_module32_contract_terms.py tests/test_module27_expiry_choice_integration.py tests/test_br01_progress_preservation.py -q` → `15 passed, 1 warning, 16.45s`。
- Test command: `$env:IBKR_ENABLED='False'; $env:RUN_IBKR_INTEGRATION_TESTS='0'; python -m pytest tests/test_module32_contract_terms.py tests/test_module27_expiry_choice_integration.py tests/test_br01_progress_preservation.py tests/test_book_logic_strategy_upgrade.py tests/test_report_summary_consistency.py tests/test_module22_priority_a3.py -q` → `139 passed, 1 warning, 15.60s`. Warning is the existing eventkit asyncio deprecation. Exact output is in [M-07.log](../output/verify/wp1-min/M-07.log).
- IBKR session: stated=none, mode=offline, port=none, host=none, market_data_type=unknown, session_mismatch=false. No Gateway or order path was exercised.
- Known limitation: if the primary expiry snapshot was not saved, Module 30/31/32 now skip rather than emit results from a different expiry.

### M-08 Ranker-to-joint provider evidence gate — PASS

- 發布實作提交 `1583c76`，WP1-min: M-08 require provider evidence review。歷史測試工作樹 **UNVERIFIED — hash not in repo**。 [發布基準重跑](../output/verify/wp1-reacc/RA-01.log)
- Files changed: `calculation_layer/cross_ticker_ranker.py`; `calculation_layer/joint_option_decision.py`; `tests/test_cross_ticker_ranker.py`; this FIX_LOG; `output/verify/wp1-min/M-08.log`.
- Old behaviour → New behaviour: the ranker-to-joint conversion could turn provider-evidence-only warnings into `pass` when `execution_blocked` was false, or `blocked` when an older row explicitly listed only those warnings → exchange provenance, OI freshness, and quote-condition gaps now produce `review_required`. Unclassified blocks, non-provider execution reasons, and mismatched underlying prices remain `blocked`; a clean row remains `pass`.
- Old assertion → New assertion: no test covered provider evidence through ranker-to-joint conversion → added a provider-gap-only row test requiring `review_required` and a clean-row test requiring `pass`. The existing comparator provider-evidence test remains unchanged.
- Test command: `$env:IBKR_ENABLED='False'; $env:RUN_IBKR_INTEGRATION_TESTS='0'; python -m pytest tests/test_cross_ticker_ranker.py tests/test_option_candidate_comparator.py -q`.
- Test result: `92 passed, 1 warning in 42.99s`. The warning is the existing eventkit asyncio deprecation. Exact output is in [M-08.log](../output/verify/wp1-min/M-08.log).
- IBKR session: stated=none, mode=offline, port=none, host=none, market_data_type=unknown, session_mismatch=false. No Gateway or order path was exercised.
- 2026-12-08 補驗 WP1-minimal §1 的 OI 規則。`calculation_layer/cross_ticker_ranker.py:28,1518` 和 `calculation_layer/joint_option_decision.py:19` 將 `stale_open_interest` 納入供應商證據警告。原先 8 個交易日的 OI 單獨觸發 `BLOCKER`／`blocked`，現為 `WARNING`／`review_required`，保留人工覆核。相同案例加入過闊價差時，阻擋原因只剩 `wide_spread`。 [測試案例](../tests/test_cross_ticker_ranker.py#L1156)
- 年齡 1、2、5、8 個交易日逐一驗證。原有測試斷言維持，新增 5 個案例，涵蓋 OI 分級和價差阻擋。修正前 2 項失敗、3 項通過，修正後相關 16 個測試檔共 381 項通過、1 項警告，87.34 秒。Module 30／31 對推定 OI 日期回傳 `no_oi_history` 的測試亦在本次執行。 [補驗命令及日誌](../output/verify/wp1-min/M-08.log)
- 推定 OI 日期用於流動性覆核。報價條件、來源、實際可成交性及資金條件仍各自取證。

### M-10 修正後驗收（2026-12-08 美東）— Paper 流程通過，資料稽核 PARTIAL

- 提交訊息為 `WP1-min: M-10 verify read-only Paper acceptance`。本次提交包括 FIX_LOG、測試與稽核日誌、NVDA 歷史快照重評，共 16 個檔案、378,456 行新增。Paper 原始行情、排名報告及逐列稽核留在本機，提交的核對紀錄保留統計及 SHA-256。驗收階段改動的生產程式及測試斷言均為 0。
- 歷史 M-10 日誌由發布提交 `90f5d96` 保存。原日誌嘅測試版本 **UNVERIFIED — hash not in repo**，指本機修訂分支。已核對兩個 M-08 版本嘅 Python 差異只有空白字元。以下測試早於附錄 A，RA-05 將另驗發布基準。M-09 沿用 `web not used — deferred`。
- 受影響測試 661 項通過、1 項警告，121.67 秒。全套測試 1,159 項通過、1 項跳過、5 項警告，209.15 秒，兩次皆為 0 項失敗。日誌載明執行指令及版本。 [受影響測試](../output/verify/wp1-min/M-10-rerun-baseline.log) · [全套測試](../output/verify/wp1-min/M-10-rerun-full.log)
- NVDA 2026-11-25 保存快照重評的來源 SHA-256 前後一致。256 個候選中 35 個可供覆核、221 個只供診斷，四策略最終合資格數均為 0。K=115 賣出認沽在 H1（合約比較）及 H2（四策略決策）均為 `review_required`。報價條件、交易所來源、交割條款及接貨資金待查，逆勢列為提示。報告首段顯示使用保存行情。 [重評日誌](../output/verify/wp1-min/M-10-rerun-nvda.log) · [K=115 判定及核對紀錄](../output/verify/wp1-min/M-10-rerun-nvda/K115-gates.json) · [NVDA 報告](../output/verify/wp1-min/M-10-rerun-nvda/NVDA/report_NVDA_20261125_224305_integrated.txt)
- 稽核結果 `PARTIAL`。逐列核對 256 個候選、1,176 個公式欄位，報告披露 `PASS`，重建差異 0。88 列的入場報價缺失，包括 44 列缺 Ask、44 列缺 Bid。供應商報價真實性、原始報價條件、OI 生效日及實證勝率仍未驗證。 [稽核日誌](../output/verify/wp1-min/M-10-rerun-nvda-audit.log) · [稽核 JSON](../output/verify/wp1-min/M-10-rerun-nvda/acceptance.json)
- 依使用者聲明 `paper`，沿用上次的 NVDA、GOOG 及 2027-01-15 到期日。掃描由美東 10:54:28 至 10:57:44，即澳門 23:54:28 至 23:57:44，歷時 195.86 秒。Gateway 預檢通過，唯讀 Client ID 1646 連到 `127.0.0.1:4002`，一次連線，完成後斷開。`order_submission=disabled`。 [完整掃描命令及預檢](../output/verify/wp1-min/M-10-paper-preflight.log) · [核對紀錄](../output/verify/wp1-min/M-10-rerun-paper-checks.log)
- M-00 實際連線及報告一致。先前的 `ibkr_enabled=false`、`ibkr_connected=false`、`ibkr_mode=unknown`、`market_data_type=null` 已更正為 `true`、`true`、`paper`、`1`。JSON 與 Markdown 均記錄使用者聲明 `paper`、來源 `user_stated`、連接埠 `4002` 及 `session_mismatch=false`。市場資料類型 1 為即時行情。兩個標的的 `NO_TRADE` 與各策略合資格數 0 一致，報告已去除錯誤的 `ibkr_disabled` 理由，並提示模型機率未經樣本外校準。 [報告欄位核對](../output/verify/wp1-min/M-10-rerun-paper-checks.log)
- 每個標的與到期日的期權鏈擷取一次。NVDA 86 個 Call、86 個 Put，GOOG 83 個 Call、83 個 Put，共 338 張期權合約和 676 個策略候選。204 個可供人工覆核，472 個只供診斷。338 張合約中有 306 筆 OI 數值，供應商 OI 生效日與報價條件均為 0 筆。612 個候選以推定的上一交易日收市作流動性覆核，來源記為 `inferred_previous_trading_day_close`。 [快照覆蓋及欄位統計](../output/verify/wp1-min/M-10-rerun-paper-checks.log)
- Paper 快照經 `audit_saved_rth_acceptance.py` 離線稽核為 `PARTIAL`，退出碼 2。676 個候選均完成重建及比對，涉及 4,424 個公式欄位，差異 0。44 個策略列缺入場報價，其中 2 列缺 Ask、42 列缺 Bid。稽核前後快照 SHA-256 一致。腳本的報告檢查欄位是 `not_requested`，本次以獨立核對確認跨標的 Markdown 的決策及校準說明。供應商行情真實性、報價條件、原始 OI 生效日及實證勝率仍待取證。 [稽核命令與結果](../output/verify/wp1-min/M-10-rerun-paper-audit.log) · [欄位核對及雜湊](../output/verify/wp1-min/M-10-rerun-paper-checks.log)

| 條目 | 驗收結果 |
| --- | --- |
| M-00 工作階段 | Paper RTH 連線與報告核對通過。 [核對紀錄](../output/verify/wp1-min/M-10-rerun-paper-checks.log) |
| M-01 Theta | 在文件指定的發布基線 `5d63e06` 重現每日基準標籤錯誤。將已提交的 M-01 生產差異套到同一暫存副本後，DataFetcher 至 Module 22 端到端測試通過，確認每日 Theta 維持 365 日基準且只轉換一次。 [前後驗證](../output/verify/wp1-min/M-10-theta-publish-baseline.log) |
| M-02 IV | 明確小數欄位 `1.20` 保留為 120%。 [測試日誌](../output/verify/wp1-min/M-02.log) |
| M-03 短倉止損與張數 | $2.00 權利金對應 $3.00 回補止損。缺每張風險資金時回傳 0 張。 [測試日誌](../output/verify/wp1-min/M-03.log) |
| M-04／M-06 方向 | 四策略方向映射通過測試。K=115 的逆勢判定為提示，`selection_gate=false`。 [映射測試](../output/verify/wp1-min/M-04.log) · [K=115 判定](../output/verify/wp1-min/M-10-rerun-nvda/K115-gates.json) |
| M-05 EV | 提早平倉保留剩餘時間值，短倉回報採用風險資金分母，調整項計入一次。 [測試日誌](../output/verify/wp1-min/M-05.log) |
| M-07 到期日配對 | 兩輪 Module 32 均收到主到期日的合約鏈。 [測試日誌](../output/verify/wp1-min/M-07.log) |
| M-08 供應商證據 | 僅缺供應商證據時為 `review_required`。八個交易日 OI 為警告，實際寬價差仍阻擋。 [測試日誌](../output/verify/wp1-min/M-08.log) |
| M-09 Web | 使用者決定 `web not used — deferred`。 [M-00 紀錄](#m-00-gateway-session-explicit-livepaper--pass) |
| M-10 驗收 | 離線回歸、歷史重評、Paper 盤中唯讀掃描與保存稽核已執行。兩次資料稽核均為 `PARTIAL`，缺失輸入保留，T-36 仍待使用者處理。 [Paper 稽核](../output/verify/wp1-min/M-10-rerun-paper-checks.log) · [歷史稽核](../output/verify/wp1-min/M-10-rerun-nvda/acceptance.json) |

## WP1-minimal 附錄 A

使用者在歷史 Paper 唯讀驗收後確認接續附錄工作。發布線由保存該輪驗收證據嘅 `90f5d96` 起依序移植附錄 A。歷史修訂分支起點 **UNVERIFIED — hash not in repo**。

### A-1.1 支持／阻力區間 — PASS

- `calculation_layer/module1_support_resistance.py` 與保存快照重評共用對數常態公式，假設預期股價回報為零。以 $100、IV 200%、一年及 Z=1 為例，舊線性區間下界為 −$100，修正後為 $1.83，上界 $100.00。線性幅度欄位保留供參考。
- `main.py` 的八個 Module 1 呼叫都傳入顯式到期期限。ATM IV 的兩個重算呼叫現沿用原有期限，單一及多重區間的預設日曆日年基準均為 365。明確輸入交易日的介面採 252。未有技術方向時保留中性，避免從不對稱的區間中點推導方向。
- 報告的「68% 機率」等舊斷言更新為模型區間及未經樣本外校準的提示。新增四個案例驗證日曆日、交易日、當日尚有期限及高 IV 下的區間。
- 基線 82 項通過。修正後離線回歸 142 項通過、1 項警告，7.26 秒。提交範圍包含 Module 1、保存快照公式、主流程、報告、兩份測試、此紀錄及日誌。 [測試記錄](../output/verify/wp1-min/A-1.1.log)

### A-1.2 Vanna、Volga、Charm — PASS

- `calculation_layer/module16_greeks.py` 的 Vanna 與 Volga 使用股息折現。Volga 現對每波動率百分點的 Vega 求小數波動率導數，平值附近的負值照實返回。Charm 使用 Call／Put 各自的 Delta 股息項，按每個日曆日計。
- 接近到期的輸出由非有限值改為 0，沿用基本 Greeks 的到期處理。新增有限差分測試，對照含股息的獨立 Vega 和 Delta，並驗證零及極短期限。修正前五個新案例失敗。修正後 137 項相關測試通過、1 項警告，30.86 秒。 [測試及命令](../output/verify/wp1-min/A-1.2.log)

### A-1.3 IV 反推的價格下限與收斂 — PASS

- `calculation_layer/module17_implied_volatility.py` 的歐式下限採折現股價與行使價，美式下限採即時行權內含價值。低於下限的報價保留診斷結果及 `converged=False`。移除二分法價差不足 10% 即接受的分支，歐式收斂以最終重估價格殘差判定。
- 歐式 Newton 步長的 Vega 使用該次定價已調整股息的股價及 d1。新增案例驗證離散股息、歐式 Put 低於未折現內含值的合法價格，以及低於下限的美式和歐式報價。修正前 3 項失敗，1 項通過。修正後 90 項相關測試通過、1 項警告，18.01 秒。 [測試及命令](../output/verify/wp1-min/A-1.3.log)

### A-1.4 IBKR 單合約 IV／Greeks — PASS

- `data_layer/ibkr_client.py` 在模型 Greeks 缺失時保留 IBKR 報價。單合約與期權鏈同用 `DataFetcher` 的 CRR 降級計算，採美東到期收市的 ACT/365 年期、配對期限利率及到期前股息資料。移除 broker 內部固定 5% 利率和本機無時區時鐘。
- 缺有效雙邊報價、期限利率或可收斂 IV 時，缺失欄位保持空值。模擬 500% 的非收斂回傳不會生成 Greeks。單合約測試核對 3.7% 利率及 $2.10 中間價，主流程保留本地模型來源。198 項離線測試通過、1 項警告，14.55 秒。 [測試及命令](../output/verify/wp1-min/A-1.4.log)

### A-1.5 Module 19 交易成本單位 — PASS

- 交易成本現在以每標的單位的美元計，與兩邊權利金的價差單位一致。傳入 $0.10 對 $100 和 $6,000 的標的均使用 $0.10 門檻。預設採用主流程現有的 $0.10 診斷估算，輸出保留單位及 `execution_verified=false`。
- 160 項離線回歸通過、1 項警告，8.61 秒。 [測試及命令](../output/verify/wp1-min/A-1.5.log)

### A-1.6 25 Delta 偏斜及缺失 IV — PASS

- Module 25 使用同側的實際 Delta 和 IV 內插 +0.25 Call 及 −0.25 Put，兩側缺少涵蓋目標的觀察值時顯示未提供。另保留明確標記基準的固定價外幅度診斷。測試中 Delta 偏斜為 7 個波動率百分點。
- 平值合約缺 IV 時回傳空值與原因。主流程不再用整體 IV 填補個別合約，Module 22 只保留有來源或收斂的 IV，並留存略過行使價及原因。173 項回歸通過、1 項警告，11.33 秒。 [測試及命令](../output/verify/wp1-min/A-1.6.log)


### A-1.7 歷史波動率取樣 — PASS

- Module 18 以 `window + 1` 個連續收市價計算 `window` 個日回報。Yang–Zhang 的隔夜、日內及 Rogers–Satchell 項目取相同日期，隔夜項目引用該日實際上一筆收市價。
- 跨標的掃描與保存快照模型詳情依可用回報數選擇窗口。測試以 11 個收市價獨立重算 10 日的兩種波動率，並驗證只有 10 個價格時略過 10 日窗口。
- 離線回歸 171 項通過、1 項警告，34.87 秒。 [測試及命令](../output/verify/wp1-min/A-1.7.log)

### A-1.8 Greeks 與相對波動率 — PASS

- Module 22 與跨標的排名以買入 Ask 或賣出 Bid 為分母，顯示 Theta 每日比率、Vega 每波動率百分點比率。可配對同一來源嘅已確認日基準 Theta 與 Gamma 時，計算 `sqrt(2|Theta|/Gamma)` 的局部股價變動。$4 Ask／$2 Bid、Theta −$0.10／日及 Gamma 0.05 的案例分別得 −2.5%／−5%，局部抵銷幅度為 $2。未確認的 IBKR Theta 及混用來源不參與 Gamma 配對。
- Module 22 保留 Delta／Theta／曝險三組總權重，Gamma 與 Vega 共用曝險分。跨標的排名保留原本 16% 的 Delta 曝險權重，曝險資料齊備時抽一半給可計算的 Greeks。匯報列出權利金比率及 Gamma 項目，策略內名次分開。以上為啟發式分數。
- Module 26／29 以合約 IV／近期 HV 判斷相對水平，無 HV 時才參考 IV Rank。缺比較基準保留未提供，Module 26 不會只憑絕對 IV 建議買入。主流程傳入原有 Module 18 的 30 日 HV 與可用 IV Rank。
- 初次測試用平值合約比較，原有 100 分上限令兩組均為 100，改用可分辨分數差異的價外測試合約。重跑 335 項通過、1 項警告，42.36 秒。 [初次測試](../output/verify/wp1-min/A-1.8-initial.log) · [測試及命令](../output/verify/wp1-min/A-1.8.log)

### A-1.9 短倉預期虧損 — PASS

- Module 22 的 Short Call／Put 採用已執行的到期情境分析，逐個情境以概率乘以正損益和負損益。風險回報分為 `100 × 預期盈利 ÷ (預期盈利 + 預期虧損)`，金額用入場 Bid 並以每股計。原先 Short Call 一律為 20，Short Put 用股價跌至零的最大虧損推算一般虧損。既有最大損失及接貨風險另行保留。
- 直接從已輸出的情境表重算 Call 和 Put 的預期盈利與虧損，並核對概率權重和評分。缺 Bid 時風險回報分及預期虧損未提供。預期損益為模型情境值，風險回報分只用合約損益，EV 的事件及曲面調整只在原本 EV 欄位應用。
- 259 項離線回歸通過、1 項警告，48.64 秒。 [測試及命令](../output/verify/wp1-min/A-1.9.log)

### A-1.10 Module 29 短倉分數 — PASS

- Module 29 移除永遠缺值的 PoP 評分。Delta proxy 保留診斷標籤，`pop_pct` 繼續為空。將回報、緩衝及相對波動率的剩餘分數範圍 −25 至 +40 以 50 為中點換算到 0 至 100，再扣原有提前行權風險分一次。保留換算前後的可核對分數及缺值狀態。
- 美式價內 Short Call 案例核對扣分前後差額，並確認沒有將 Delta proxy 當作勝率。110 項離線回歸通過、1 項警告，4.74 秒。 [測試及命令](../output/verify/wp1-min/A-1.10.log)

### A-1.11 到期日 Theta 曲線 — PASS

- Module 27 用相鄰三個到期日同一行使價的每日衰減比例，按真實日曆期限間隔算斜率差。輸出最明顯變陡的期限及方法；資料或同一行使價不足時明示未能評估。平均值及缺值數涵蓋整條曲線。
- 用不等距測試曲線驗證舊答案 4 日，修正後為 12 日，平均每日衰減 3.32%、缺值 0。拒用日基準未確認的 Theta，保留原始值供覆核，TXT 缺值顯示「未提供」。
- 126 項離線回歸通過、1 項警告，9.84 秒。 [測試及命令](../output/verify/wp1-min/A-1.11.log)

### A-1.12 監察崗位的 Delta 與缺資料 — PASS

- 賣方崗位用 `abs(Delta)` 的 0.10 至 0.15 區間，接受負 Put Delta。買方沿用 0.20 作低方向敏感度提示。每個崗位最多一次警報。主流程的 Long Call 才用買方規則，缺 Delta 時保持空值。
- 崗位 1／2 缺同期比較基準，移除兩個假正常明細，保留「未評估」狀態欄位供舊報告讀取。測試覆蓋 −0.15、−0.12、+0.10、買方低 Delta 和缺數據。
- 121 項離線回歸通過、1 項警告，18.71 秒。 [測試及命令](../output/verify/wp1-min/A-1.12.log)

### A-1.13 買方及賣方持倉管理 — PASS

- Module 39 將平倉參考分成 Long 用 Bid、Short 用 Ask。Short 每股損益為入場收取減回補成本。缺實際入場權利金及缺可用平倉報價時，保留相關空值。每日 Theta 使用確認的 ACT/365 基準，分母為目前平倉報價。
- 主程式 `--position-side` 可選 `long`／`short`。沿用舊持倉輸入預設 Long，`--premium` 是實際入場權利金。`--position-take-profit-pct` 和 `--position-roll-dte` 接收使用者的止盈及轉倉覆核規則。兩者同時達標時優先覆核止盈。轉倉提示以剩餘日曆日觸發，需另查替換合約及淨權利金，並無交易指令。
- 保留舊持倉報告讀取。損益平衡標籤改為「到期損益平衡股價」。以 $2 入場、$1 回補、乘數 100 得 $100 短倉損益的 Call／Put 案例驗證，另測延遲行情及現值 Theta。第三次回歸 137 項通過、1 項警告，21.37 秒。 [初次格式檢查](../output/verify/wp1-min/A-1.13-initial.log) · [標籤驗證](../output/verify/wp1-min/A-1.13-legacy-report.log) · [測試及命令](../output/verify/wp1-min/A-1.13.log)

### A-1.14 止盈止蝕價格基準及時間覆核 — PASS

- 報告明示技術止盈及止蝕為標的股價，以美元／股顯示。結構化資料附各欄位基準，人工改價會標示基準未確認。依文件的做法先標記單位，未估算相應的期權平倉價。
- 21 個剩餘日曆日內提示評估平倉或轉倉。以同一報告估值日及實際選中合約的到期日計算。缺期限資料時保留未提供，原有等待流程照常。
- 測試驗證 $198／$214 正股觸發價的文字單位，以及原分析 50 日的資料不能誤用於實際 21 日到期的候選。150 項離線回歸通過、1 項警告，6.05 秒。 [測試及命令](../output/verify/wp1-min/A-1.14.log)

### A-1.15 缺值、模型佔位及 OI 歷史 — PASS

- 排名保留原分數計法的缺值代入值，但放在 `ranking_component_fallbacks` 並標記總分使用了代入值。Delta、曲面、IV/HV、流動性、模型或資金等分項依實際輸入顯示。觀察到的零成交量及可計算的零分保留。TXT 標示代入分及舊報告未知基準。
- Module 47 缺資料或到期前無適用事件時不再輸出預期 IV 收縮 0.0。有估算時標明為基於時間及可用 IV 的啟發式結果。JSON 空值、CSV 空白及 TXT 未提供互相一致，舊報告的零值轉成空值只發生於重新輸出。
- Module 31 保留 `saved_local_oi_history` 閘門，另拒絕無效日期及負數／無限 OI。既有推定 OI 無法生成 Max Pain／GEX 的測試通過。
- 初次回歸發現 CSV 字串化 `None`，已改空白欄位。重跑 224 項通過、1 項警告，20.40 秒。 [初次檢查](../output/verify/wp1-min/A-1.15-initial.log) · [測試及命令](../output/verify/wp1-min/A-1.15.log)

### A-1.16 美式股息期限 — PASS

- 美式樹、歐式價格下限及美式 IV 的可行波動率下限使用同一離散股息期間，只接納估值後、到期前的付款。所有付款都在期限外時，三者保留原有連續股息率。測試包含界線日、到期後及同時有有效與無效付款的 Call／Put。
- 反推 IV 測試改用實際公開入口 `calculate_implied_volatility` 後通過，驗證含連續股息率的到期外股息案例由定價反推 22% IV。86 項離線回歸通過、1 項警告，8.64 秒。 [初次測試](../output/verify/wp1-min/A-1.16-initial.log) · [測試及命令](../output/verify/wp1-min/A-1.16.log)

### A-2 重算、連線及報告效能 — PASS

| 文件檢查 | 處理及結果 |
| --- | --- |
| Module 22 和 Module 19／25／30／31／41 重算 | 同一快照共用期權鏈分析及 IV。兩套不同波動率預測的四策略測試，單合約分析 40→20 次、取 IV 40→10 次，鏈級衍生分析各 8→1 次，排名值 SHA-256 一致。預測有更新時仍重算相應情境，主流程不同平價／曲面基準各保留。 |
| Module 14 | 略過 Greeks／IV 確定前的初步計算，使用已配對合約更新及保留 IV Rank 崗位。同一合約上下文可直接重用。 |
| 一致性與 TXT | 同一次輸出共用最後決策和審核結果。固定測試中 TXT 的一致性審核 18→1 次，寫檔 3→1 次，UTF-8 BOM 及 TXT SHA-256 一致。 |
| 美式 CRR | 每棵樹重用價格節點乘冪，IV 改以保持價格括區的 Brent 法，最後仍用價格殘差判斷收斂。固定案例 21→7 棵樹，IV 回到 34.0000%。500 步精度及 Vega／Rho 的兩種獨立擾動估值保留。 |
| 到期日等待和擷取 | 移除每到期日寫死的 1.5 秒等待。兩到期日驗證只追加擷取第二條鏈，兩輪 Module 32 都收到主到期日鏈。 |
| 執行時快取 | 正常擷取與預載路徑各重置一次。既有 DataFetcher 當次快取繼續承載行情、歷史、利率及期權鏈。 |
| 掃描器 | 共用同一輪每個標的的已核對合約定義。深入分析和暗池擷取順序重用掃描器的唯讀連線。模擬兩次深入分析只連線一次，傳遞 Paper 聲明，結束時關閉連線。 |
| 舊定義與不可達程式 | 刪除 15 個被後續定義覆蓋的報告類別方法、CF-13 fallback 孤兒段、不可到達的期權鏈降級段，以及無其他追蹤程式呼叫的 DataCache、SmartOptionChainFetcher、YahooFinanceSimpleClient。AnalysisController 有既有測試使用，保留。 |
| 設定及 Web 清理 | 市值 $0.5B 至不足 $10B 可選 SMALL_CAP_PROFILE。Web 停止事件等待掃描器釋放連線，M-09 仍按使用者決定延後。 |
| 資料及專案結構 | 保留現有 output 追蹤規則及歷史證據，原有 venv／logs、環境金鑰、Git 歷史同三個主程式檔案架構均保留。 |

- 初次回歸找到快取命中時缺行使價範圍、移除監察重算時誤移定價初始化。修正後全套離線回歸 1,205 項通過、1 項跳過、5 項警告，168.87 秒。最後補驗掃描器工作階段再有 27 項通過。 [初次測試](../output/verify/wp1-min/A-2-focused.log) · [全套測試](../output/verify/wp1-min/A-2.log) · [工作階段](../output/verify/wp1-min/A-2-session.log)
- 效能數字使用固定離線輸入。實際行情供應商及連線速度另外取決於交易時段及回傳狀態。 [基線](../output/verify/wp1-min/A-2-baseline.log) · [修正後](../output/verify/wp1-min/A-2-benchmark.log) · [兩到期日測試](../output/verify/wp1-min/A-2-two-expiry.log)
- 最後重新讀取原版 2026-11-25 NVDA 保存快照。256 列候選核對 1,176 個公式欄位，計算差異 0，報告披露通過。35 列可覆核，221 列只供診斷，最終合資格 0。88 列缺入場價，資料稽核為 `PARTIAL`，來源雜湊前後一致。 [重新運算](../output/verify/wp1-min/final-saved-nvda.log) · [公式及報告核對](../output/verify/wp1-min/final-saved-nvda-audit.log)
- WP1-minimal 的 M-00 至 M-08 和附錄 A-1.1 至 A-1.16 均有獨立測試及提交。M-09 為使用者批准延後。M-10 唯讀 Paper 連線及流程已驗收，資料稽核保留 `PARTIAL`，T-36 由使用者處理。

### 發布前整體覆核

| 規格 | 最終結果 |
| --- | --- |
| M-00–M-08 | 9 項程式修正及驗證已提交。 |
| M-09 | 依使用者決定 `web not used — deferred`。 |
| M-10 | Paper 唯讀流程及報告通過。供應商證據不足，資料驗收維持 `PARTIAL`。 |
| A-1.1–A-1.16 | 16 項已分別修正、測試及提交。 |
| A-2 | 重算、資料擷取、報告輸出、掃描器及清理已按上述表格核對。 |
| T-36 | 供應商金鑰撤銷及 Git 歷史清理由使用者處理。 |

- 由 GitHub `ib_option/main` 的 `5d63e06` 順序套入 WP1 差異。對照修訂分支確認 142 個提交範圍的檔案均已納入，包含三項代碼刪除。兩份先前遠端缺少的驗證腳本隨 M-00 納入。FIX_LOG 合併舊紀錄及本次修訂。出版提交亦移除 Module 29 兩個行末空格，AST 與測試版本相同。
- 發布候選 `f20df1d` 的離線全套測試為 1,205 通過、0 失敗、1 跳過、5 警告，165.41 秒。跳過的是需要 Gateway 的整合測試。 [發布候選測試](../output/verify/wp1-min/publish-full.log)
- 用修訂版離線重評 12 月 8 日 Paper 唯讀保存快照。NVDA 與 GOOG 共 338 張合約、676 列候選、核對 4,424 個公式欄位，差異 0。兩個標的各為 `NO_TRADE`、合資格 0。44 列缺入場價，稽核為 `PARTIAL`。快照 SHA-256 前後一致。 [保存快照回歸](../output/verify/wp1-min/final-saved-paper.log)

## WP1-reacceptance

本輪採用 2026-12-09 Option A，基準 `b6c74b0b8056a9da57c79fe671c10bc48fd8abcc`。證據來源以發布分支歷史核對。`web not used — deferred`。T-36 維持 `PARTIAL`，供應商金鑰撤銷／輪替及 Git 歷史清理由使用者處理。推定 OI 日期只供流動性覆核。

### RA-01 證據來源及編碼 — PASS

- 提交為本段所在嘅 WP1-reacc: RA-01 verify evidence provenance。可用 `git log --format=%H --grep='^WP1-reacc: RA-01 '` 查閱。
- 檔案為本 FIX_LOG 嘅 M-00 至附錄 A 來源紀錄同本段，以及 `output/verify/wp1-reacc/` 內嘅重發及重跑日誌。
- 舊 → 新。歷史提交引用改為發布分支可追溯嘅實作或父提交。只存在本機舊歷史嘅測試版本標明 **UNVERIFIED — hash not in repo**。M-05／M-08 由 UTF-16LE 重發為 UTF-8，保留歷史正文，標頭指向本輪重跑。
- 舊 → 新。M-00 改用發布提交 `f5cd69e` 嘅 36 檔、+1,124/−151 同發布基準行號。`git show --format=fuller --shortstat f5cd69e` 顯示作者日期 2026-12-03，提交日期 2026-12-09。`git log -g --all --grep-reflog='M-00 explicit Gateway session'` 記錄本機修訂分支 amend 加入 12 月 8 日補驗、發布分支再 cherry-pick。舊日誌第 13 行係本機整組基線，第 14 行係補修前嘅原 M-00。兩項均可在本機 Git 物件核對，發布線均列 **UNVERIFIED — hash not in repo**。 [歷史 M-00 日誌](../output/verify/wp1-min/M-00.log#L13)
- 本項無測試斷言改動。IBKR session 為 stated=none、mode=offline、port=none、host=none、market_data_type=unknown、session_mismatch=false。
- 指令使用 `IBKR_ENABLED=False`、`RUN_IBKR_INTEGRATION_TESTS=0`。兩條成功指令如下，首次列入不存在嘅測試檔名喺收集階段停止，已一併保留日誌。
  - 基線 `D:\anaconda3\python.exe -m pytest -q tests/test_option_calculation_units.py tests/test_ibkr_local_calculation_fallback.py tests/test_volatility_units.py tests/test_module26_long_option_analysis.py tests/test_module29_probability_terms.py tests/test_entry_exit_timing.py tests/test_option_candidate_comparator.py tests/test_assignment_risk_priority_a1.py tests/test_module27_expiry_choice_integration.py tests/test_module32_contract_terms.py tests/test_ibkr_connection_target.py tests/test_ibkr_report_metadata.py tests/test_ibkr_option_model_mapping.py tests/test_ibkr_quote_quality.py tests/test_ibkr_helpers.py tests/test_joint_option_decision.py tests/test_option_decision_report.py tests/test_report_summary_consistency.py tests/test_final_trade_plan.py tests/test_cross_ticker_ranker.py tests/test_cross_ticker_rank_runner.py tests/test_pipeline_option_diagnostics.py tests/test_expected_value_engine_regime.py tests/test_module22_priority_a3.py tests/test_provider_degradation_governance.py tests/test_module30_unusual_activity.py tests/test_module31_advanced_metrics.py tests/test_revalue_saved_option_snapshot.py tests/test_saved_rth_acceptance_audit.py`。
  - M-05／M-08 重跑 `D:\anaconda3\python.exe -m pytest -q tests/test_expected_value_engine_regime.py tests/test_module22_priority_a3.py tests/test_option_candidate_comparator.py tests/test_cross_ticker_ranker.py tests/test_option_decision_report.py tests/test_report_summary_consistency.py tests/test_joint_option_decision.py tests/test_ibkr_quote_quality.py tests/test_module30_unusual_activity.py tests/test_module31_advanced_metrics.py tests/test_ibkr_option_model_mapping.py tests/test_pipeline_option_diagnostics.py tests/test_provider_degradation_governance.py tests/test_book_logic_strategy_upgrade.py tests/test_option_snapshot_store.py tests/test_underlying_outcome_labeler.py tests/test_label_recommendation_outcomes_cli.py tests/test_validation_report.py`。
- 修改前基線 564 passed、0 failed、1 warning，132.35 秒。M-05／M-08 相關測試重跑 444 passed、0 failed、1 warning，86.11 秒。 [RA-01.log](../output/verify/wp1-reacc/RA-01.log)
- 證據。 [M-05 UTF-8](../output/verify/wp1-reacc/M-05.log) · [M-08 UTF-8](../output/verify/wp1-reacc/M-08.log)
- 限制。轉碼保留歷史輸出，原測試時工作樹嘅完整內容屬 UNVERIFIED。重跑標頭只證明今次發布基準。M-10 歷史測試未覆蓋發布基準嘅全套驗收。

### RA-02 舊測試入庫 — STOPPED

- 測試基於 `584e913`。`tests/test_option_calculation_units.py`、`tests/test_entry_exit_timing.py` 同 `tests/test_module27_expiry_choice_integration.py` 保留本輪新增嘅未提交測試。已核對既有測試函式同舊日誌斷言原樣保留。M-07 固定估值時間，並將輸出指向 pytest 暫存目錄。
- 原測試只喺歷史日誌 → 暫放入規格指定嘅三份測試檔，供本機重現。依規格第 28、41 行，遇到失敗即停，RA-02 未提交。正式程式維持發布基準行為。
- IBKR session 為 stated=none、mode=offline、port=none、host=none、market_data_type=unknown、session_mismatch=false。
- 指令為 `D:\anaconda3\python.exe -m pytest -q --tb=short tests/test_option_calculation_units.py tests/test_entry_exit_timing.py tests/test_module27_expiry_choice_integration.py`，設定 `IBKR_ENABLED=False`、`RUN_IBKR_INTEGRATION_TESTS=0`。
- 結果為 50 passed、9 failed、1 warning，7.92 秒。主流程 Call／Put 嘅 IV 單位、M-04 入場時機及指派 EV、M-07 兩輪 Module 32 主到期日鏈斷言均通過。 [未提交測試日誌](../output/verify/wp1-reacc/RA-02.log)

| 失敗案例 | 舊斷言 | 發布基準實際行為 |
| --- | --- | --- |
| Module 26 Call／Put，共 2 例 | IV 120% 固定扣 10 分 | IV 顯示 120%。A-1.8 `5c56e81` 改用相對波動率，案例缺 HV 同 IV Rank，該項分數缺值。 [長倉 IV](../calculation_layer/module26_long_option_analysis.py#L437) |
| Module 27 三種 IV 欄位，共 3 例 | 到期日基礎分 80 | 三種欄位均得到小數 IV 1.20、顯示 120%、IV/HV 3.0。A-1.11 `191334c` 要求核實 Theta 日基準，舊輸入缺基準時基礎分為 60。同一個小數 IV 案例補上已核實嘅 365 日日基準，基礎分回到 80。 [Theta 輸入](../calculation_layer/module27_multi_expiry_comparison.py#L665) · [分數](../calculation_layer/module27_multi_expiry_comparison.py#L776) |
| Module 29 四個 IV 輸入，共 4 例 | 用絕對 IV 門檻加 10 或扣 5 分 | `0.55` 正確讀成 55%。A-1.8 以相對波動率取代舊絕對門檻，冇 HV 或 IV Rank 嘅案例顯示該項缺比較基準。 [短倉評分](../calculation_layer/module29_short_option_analysis.py#L242) |

RA-02 按原斷言驗收，同 Option A 已接受嘅附錄 A 評分行為有衝突。續做需要確認可按現行規則核對 IV 單位、相對波動率同 Theta 日基準。RA-03 至 RA-06 待續，整輪重新驗收仍未完成。

### RA-02 按批准條件重驗 — PASS

- 使用者批准只更新 Module 26、Module 27、Module 29 三組斷言，並批准一項限於 `output_layer/report_generator.py:6412-6549` 嘅顯示修正。三個測試檔同該報告格式器變更未推送 GitHub。
- Module 26 已刪除固定「IV 開頭扣 10 分」斷言。`1.20` 仍顯示 120%；有 HV 或 IV Rank 時驗 `relative_iv.score` 及來源；兩者均缺時驗 `relative_iv.score is None`。舊顯示 → 新顯示：`缺合約 IV 或可比較的波動率基準` → `未提供（缺合約 IV 或可比較的波動率基準）`。只新增兩個 Module 26 Long leg 嘅報告文字，冇改計分邏輯或其他報告格式。
- Module 27 已拆成三種 IV 輸入格式各自驗證。缺已核實 Theta 日基準時 `base_score == 60`，補齊 `365 calendar days` 且 `theta_day_count_basis_verified=True` 時 `base_score == 80`，兩組均通過。
- Module 29 已刪除固定 `+10`／`-5` 斷言。`0.55` 同 `55.0` 均顯示 55%，並以相同 HV 50% 驗證相對評分及總分一致，測試通過。
- 指令：`D:\anaconda3\python.exe -m pytest -q --tb=short tests/test_option_calculation_units.py tests/test_entry_exit_timing.py tests/test_module27_expiry_choice_integration.py`，設定 `IBKR_ENABLED=False`、`RUN_IBKR_INTEGRATION_TESTS=0`。
- 結果：67 passed、0 failed、1 warning，8.10 秒。 [批准條件測試日誌](../output/verify/wp1-reacc/RA-02.log)
- RA-02 驗收通過。測試只驗證 IV 單位、相對波動率缺值、Module 27 Theta 基準分支、Module 29 等價輸入，報告格式器只新增指定「未提供」前綴。冇執行 Gateway 或交易指令。

### RA-03 M-00／M-06 殘留修正 — PASS

- Commit: 本段所在提交 `WP1-reacc: RA-03 fix session and direction residuals`。
- Files changed: `main.py`、`output_layer/option_decision_report.py`、`calculation_layer/joint_option_decision.py`、`output_layer/report_generator.py`、`tests/test_ibkr_connection_target.py`、`tests/test_ibkr_report_metadata.py`、`tests/test_option_decision_report.py`、本 FIX_LOG 及 `output/verify/wp1-reacc/RA-03.log`。
- Old behaviour → New behaviour：`main.py` 以兩個獨立 boolean flags 接受同時指定 `--live --paper`，程式先進入 Live 分支。現改為 `argparse` mutually-exclusive group，兩個 flags 立即拒絕，唔建立分析流程或連線。
- Old behaviour → New behaviour：連接埠係非預設值時，工作階段只會比較聲明模式同 4001／4002 嘅解析結果，其他連接埠可能顯示 `False`。現行自訂連接埠顯示 `session_mismatch: unknown (custom port)`，唔將未知關係當成相符。
- Old behaviour → New behaviour：共同決策報告使用「方向篩選」字眼。現改為「方向評估」及「候選排序背景」，並喺共同決策候選列出 `direction: aligned / against / neutral / unavailable` 及中文標籤。方向仍然唔轉成勝率，亦唔會新增選擇阻擋。
- `direction_score` 仍保留作共同範圍排序嘅第一項。佢係透明嘅方向排序背景分，候選行現時會直接顯示 `direction: against（逆勢）`，所以逆勢列唔會被隱藏。獨立策略範圍仍只作策略內排序。
- Test command：`python -m pytest -q --tb=short tests/test_ibkr_connection_target.py tests/test_ibkr_report_metadata.py tests/test_joint_option_decision.py tests/test_option_decision_report.py tests/test_report_summary_consistency.py tests/test_cross_ticker_rank_runner.py tests/test_json_export_stability.py`。
- Test result：`187 passed、0 failed、1 warning、5.89 秒`。Persistent tests 覆蓋兩 flags 拒絕、自訂 4005 顯示 unknown、共同範圍逆勢文字。Focused acceptance probe 亦確認三個生產檔案已無「方向篩選」。 [RA-03.log](../output/verify/wp1-reacc/RA-03.log)
- IBKR session：stated=none、mode=offline、port=none、host=none、market_data_type=unknown、session_mismatch=false。冇連接 Gateway、冇請求行情、冇下單或 `placeOrder`。
- Known limitation：RA-03 未做 Paper RTH 驗收。規格要求嘅 Paper 流程留到 RA-06。自訂連接埠模式只作工作階段證據標示，唔會推測該埠實際係 Live 或 Paper。

### RA-04 附錄 A 部分項目 — PASS（A-1.3／A-1.15 修正；A-1.8／A-1.10 已知限制）

- 測試基準以 `ccf4dca492aed09c45030ecdada5fba8941573d0` 為已存在提交，修正於其後工作樹離線完成。沒有連接 Gateway、請求行情、下單或呼叫 `placeOrder`。
- A-1.3 舊行為 → 新行為：歐式 `calculate_vega(..., is_american=False)` 用未調整正股及連續股息輸入計算 Vega，與同一合約價格的離散股息現值調整不一致 → 先按定價路徑扣除到期前離散股息現值並停用連續股息，再用調整後輸入計算 Vega。新增中央差分測試，確認 Vega 與同一離散股息定價路徑的價格斜率一致。
- A-1.15 舊行為 → 新行為：缺少排名輸入時，內部 50.0 代入值會直接寫入 headline `ranking_score` → headline `ranking_score=None`，缺值改列入 `ranking_component_fallbacks`，內部只保留不可輸出的排序值。輸出報告顯示「未提供（缺少排名輸入；僅供內部排序）」；完整輸入時仍輸出計算分數。候選策略內排序次序保留，暫存排序欄位會在輸出前移除。
- A-1.8 已知限制：Greeks／相對波動率重評分仍未以樣本外資料校準，分數只可作策略內排名，不能比較成跨標的或經驗勝率。沒有新增或虛構校準結果。
- A-1.10 已知限制：PoP 已移除而未接入 Module 29 Short 分數，Short 分數不包含 PoP。沒有把未接入的 PoP 重新硬接入，也沒有改動該分數門檻。
- 測試斷言變更：`tests/test_saved_rth_acceptance_audit.py` 原本以 `ranking_score += 1.0` 製造稽核差異。因缺值 headline 現為 `None`，改為直接寫入錯誤值 `1.0`，仍驗證稽核能識別 `ranking_score` 不一致。
- RA-04 受影響回歸：`python -m pytest -q --tb=short tests/test_option_calculation_units.py tests/test_dividend_aware_iv.py tests/test_american_option_pricer.py tests/test_cross_ticker_ranker.py tests/test_cross_ticker_rank_runner.py tests/test_option_decision_report.py tests/test_saved_rth_acceptance_audit.py tests/test_json_export_stability.py` → **212 passed、0 failed、1 warning、35.28 秒**。新增歐式 Vega 股息回歸、缺值 headline 及內部排序保留測試已包含在內。 [RA-04 日誌](../output/verify/wp1-reacc/RA-04.log)
- 擴展回歸：Module 22、Module 47、EV、資料品質、報告一致性及相關排名測試共 **361 passed、0 failed、1 warning**。完整輸出及指令記錄在同一份 [RA-04 日誌](../output/verify/wp1-reacc/RA-04.log)。
- RA-04 結果：A-1.3、A-1.15 已修正並有測試；A-1.8、A-1.10 按規格保留已知限制。全程離線，未進行 Paper／Live 驗收。

### RA-05 完整離線驗收、NVDA 重評及稽核 — PARTIAL

- 測試基線：`2f460ed3166be846cd8897990a89d4d6758c61aa` 上指定 RA-04 受影響測試為 **212 passed、0 failed、1 warning**。 [RA-05 baseline](../output/verify/wp1-reacc/RA-05-baseline.log)
- 完整套件：同一最終 RA-04 提交執行 `python -m pytest -q`，結果 **1,234 passed、1 failed、1 skipped、5 warnings、190.68 秒**。 [完整套件日誌](../output/verify/wp1-reacc/RA-05-full-suite.log)
- 唯一失敗係既有 `tests/test_data_fetcher_default_expiry_integration.py::test_complete_analysis_data_requests_nearest_listed_expiry_in_default_window`。測試 fixture 將 `options_calendar` 時間固定為 2026-11-06，但生產 DataFetcher 的期權交易時段檢查使用當前 2026-12-15，固定嘅 2026-12-11 已不再是有效交易時段，因此未請求期權鏈。呢個係測試日期固定與現實日期漂移造成嘅既有測試問題，本 RA-05 沒有改生產程式、沒有刪除或放寬斷言。
- NVDA 重評使用保存快照 `D:\option_trading_system\output\cross_ticker_rankings\paper_20261125_224305_NVDA_20261231_rth.json`。來源 SHA-256 `ad26a84d5cd57fdbcebdf3003d0678e612f53ef3001f5a9ce102ce16e6b7ce16`；來源快照及其原始行情未納入本工作樹 Git，故以下重評統計全部 **UNVERIFIED**，只作離線重現。重評輸出、報告及 audit 在 [RA-05-nvda](../output/verify/wp1-reacc/RA-05-nvda/)。
- UNVERIFIED 重評統計：256 列候選、35 列可供複核、221 列僅供診斷、四策略合資格均為 0。RA-05 新排名 headline 分數對缺少必要輸入的列顯示 `None`，內部只保留排序，與 RA-04 新規格一致。
- K=115 Short Put UNVERIFIED trace：H1 合約比較及 H2 四策略決策均為 `review_required`；報價條件、交易所來源、交割條款及接貨資金證據不足，方向 `against` 只作提示，`direction_selection_gate=false`。H2 仍為 `NO_TRADE`，沒有選中合約。
- K=115 EV／PoP 變化解釋：`$258.55`／`91.16%` 屬獨立排名器 `ensemble_expected_value` 欄位；`$232.46`／`87.81%` 屬共同四策略分布模型 `joint_metrics.expected_value_per_contract` 及其 PoP。兩者使用不同模型、波動率輸入及損益組合，唔係同一數值被重算成另一數值，亦唔係經驗勝率。
- 四個正股值均有來源差異：`141.705` 是 IBKR 正股最新成交觀察；`141.575` 是共同模型採用的正股買賣盤中價；`141.545` 是另一個合約觀察時間的正股買賣盤中價及 EV 使用值；`141.85461426` 是 IBKR option model Greeks 內含正股價。保存資料將它們標記為不同來源／觀察時點，沒有把它們當成同一筆行情。
- NVDA audit 結果為 `PARTIAL`、report disclosure `PASS`、比較錯誤 0。128 張合約、256 列候選、1,176 個公式欄位逐列核對；完整候選稽核仍有 88 列缺少數值損益輸入。`provider_price_truth_verified=false`、`empirical_probabilities_verified=false`、`quote_condition_and_oi_asof_verified=false` 均維持未驗證。 [RA-05 acceptance.json](../output/verify/wp1-reacc/RA-05-nvda/acceptance.json)
- 與上一輪保存 NVDA audit 比較：候選數及 128 張合約維持，公式差異維持 0；供應商價格真值、實證機率、報價條件及 OI as-of 維持未驗證。RA-05 沒有把離線重評提升成交易驗收。
- RA-05 結果為 `PARTIAL`。完整套件尚有一個日期漂移測試失敗，保存 NVDA 快照不在 Git，audit 的資料真值及經驗機率項目仍未通過。沒有連接 Gateway 或交易指令。

### RA-06 Paper RTH 唯讀驗收 — PRE-FLIGHT STOPPED

- 檢查提交為 `8acd8fa357a40e9631f19487ffcdd772598e76df`。本次只做 Paper pre-flight，沒有期權行情請求、ranking artifact、下單或 `placeOrder`。
- session 記錄：stated=`paper`、mode=`paper`、host=`127.0.0.1`、port=`4002`、`read_only=true`、`order_submission=disabled`、`placeOrder_called=false`。
- 2026-12-15 01:33:05 美東檢查結果：NYSE calendar 可用，狀態為 `before_open`；TCP 4002 可連接，但 RTH 尚未開始。按 RTH-only 要求停止，沒有把盤外連線當成 RTH 驗收。 [RA-06 pre-flight JSON](../output/verify/wp1-reacc/RA-06-paper-preflight.json) · [RA-06 log](../output/verify/wp1-reacc/RA-06.log)
- 原定標的為 NVDA、GOOG、KO、META，到期日 `2026-12-31`。本次沒有寫入 ranking artifact。RA-06 的新 Paper RTH 掃描仍待 NYSE RTH 時段重新執行。
- RA-06 狀態為 `PARTIAL`，不是 Paper 行情或交易驗收通過。沒有使用 Live session，也沒有以離線保存資料代替新 Paper 掃描。

### RA-06 Paper RTH 唯讀驗收重跑（2026-12-15）— PARTIAL，流程完成、資料稽核保留限制

- 使用者確認已登入 Paper Gateway 後，在紐約 RTH 執行四次單標的唯讀掃描。每次均使用明確 `--paper --ibkr-host 127.0.0.1 --ibkr-port 4002`、指定 `2026-12-31`，並啟用單標的上一個上市到期日回退。程式每次只開一個 client，沒有下單、取消訂單或 `placeOrder`。
- 四次 session 均一致記錄 `ibkr_enabled=true`、`ibkr_connected=true`、`ibkr_mode=paper`、`ibkr_port=4002`、`market_data_type=1 (Live)`、`ibkr_session_stated_by_user=paper`、`session_mismatch=false`、`order_submission=disabled`、RTH=true。
- NVDA：86 Call／86 Put、344 個候選、152 可供複核、192 僅供診斷。 [JSON](../output/verify/wp1-reacc/RA-06-paper-20261215-NVDA.json) · [Markdown](../output/verify/wp1-reacc/RA-06-paper-20261215-NVDA.md) · [TXT](../output/verify/wp1-reacc/RA-06-paper-reports/NVDA/NVDA/report_NVDA_20261215_155743.txt) · [audit](../output/verify/wp1-reacc/RA-06-paper-20261215-NVDA-acceptance.json)
- GOOG：57 Call／57 Put、228 個候選、51 可供複核、177 僅供診斷。 [JSON](../output/verify/wp1-reacc/RA-06-paper-20261215-GOOG.json) · [Markdown](../output/verify/wp1-reacc/RA-06-paper-20261215-GOOG.md) · [TXT](../output/verify/wp1-reacc/RA-06-paper-reports/GOOG/GOOG/report_GOOG_20261215_160232.txt) · [audit](../output/verify/wp1-reacc/RA-06-paper-20261215-GOOG-acceptance.json)
- KO：36 Call／36 Put、144 個候選、10 可供複核、134 僅供診斷。 [JSON](../output/verify/wp1-reacc/RA-06-paper-20261215-KO.json) · [Markdown](../output/verify/wp1-reacc/RA-06-paper-20261215-KO.md) · [TXT](../output/verify/wp1-reacc/RA-06-paper-reports/KO/KO/report_KO_20261215_160505.txt) · [audit](../output/verify/wp1-reacc/RA-06-paper-20261215-KO-acceptance.json)
- META：132 Call／132 Put、528 個候選、124 可供複核、404 僅供診斷。 [JSON](../output/verify/wp1-reacc/RA-06-paper-20261215-META.json) · [Markdown](../output/verify/wp1-reacc/RA-06-paper-20261215-META.md) · [TXT](../output/verify/wp1-reacc/RA-06-paper-reports/META/META/report_META_20261215_160623.txt) · [audit](../output/verify/wp1-reacc/RA-06-paper-20261215-META-acceptance.json)
- 四份 audit 均為 `PARTIAL`、報告披露 `PASS`、公式重建比較錯誤為 0。逐列核對欄位／候選數如下：NVDA 2,254 個公式欄位／344 列；GOOG 1,561／228；KO 875／144；META 3,465／528。缺少數值損益輸入分別為 22、5、19、33 列。
- 四份均未驗證供應商價格真值、實證機率、OPRA quote condition、OI as-of 日期及每張交付股數。因此 `NO_TRADE`／可供複核列只代表本次資料與執行閘門狀態，唔係已校準勝率或交易授權。
- 共同資料限制：四份合約的 `quote_condition` 及 `open_interest_as_of` 仍未提供，Theta 日基準對大量模型 Greeks 仍未核實。各報告保留四策略獨立排名、最低成本不可用時的原因及缺值 headline 分數。
- 原本 01:33 美東的 pre-flight stopped 證據仍保留於 `RA-06.log` 和 `RA-06-paper-preflight.json`，本次 RTH 重跑證明其後 Gateway 已可用，並不覆寫歷史 pre-flight 結果。RA-06 最終狀態為 `PARTIAL`，Paper 流程完成，資料真值驗收未完成。

## Final Fix Spec V2 — 2026-12-16

### G-01 倉位資金及合約乘數 — 已修正

- 核對結果：V2 所列程式問題屬實。Module 28 的單筆與多筆長倉都曾用 `max(1, ...)` 強行至少一張；合約乘數預設 100，長倉多筆計算直接採用 100，未知幣別按 USD 處理，並以固定 HKD/USD 匯率折算。Module 26 曾按假設資金及評分輸出 0.5 張或一至兩張。`main.py` 曾以 130,000 HKD 作預設，註解亦稱其為用戶資金。
- 舊行為 → 新行為：預算不足仍強制輸出至少一張 → 以完整合約乘數計成本並按預算向下取整，建議張數為 0 時返回 `insufficient_budget`，不會扣至負預算。
- 舊行為 → 新行為：無乘數、資金、幣別或非美元折算基準仍產生數值 → 缺少必要資料返回 `unavailable`，Module 28 報告顯示「未提供」和原因；沒有固定匯率或未知幣別美元假設。非美元資金須另提供正值匯率，否則不提供 sizing。
- 舊行為 → 新行為：Module 26 預設標準乘數並依假設資金輸出倉位 → 主分析及掃描器傳入合約乘數；無乘數時不計成本。Module 26 不再假設帳戶資金，倉位建議標為不可用，不輸出分數推算的合約數。
- 驗收指令：`python -m pytest -q --tb=short tests/test_module26_long_option_analysis.py tests/test_report_summary_consistency.py tests/test_option_candidate_comparator.py tests/test_pipeline_option_diagnostics.py tests/test_option_contract_terms.py tests/test_option_calculation_units.py tests/test_scanner_phase7_workflow.py tests/test_option_decision_report.py`。結果記錄於 [G-01 驗收日誌](../output/verify/final-fix-v2/G-01.log)。
- G-01 全程離線，沒有連接 IBKR 或發出交易操作。

### G-02 可執行報價與精確行使價 — 已修正

- 核對結果：規格所列問題屬實。Module 22 曾在缺少買賣盤時改用 mark 或 last 計入場價格。Module 27 曾使用 last、mark 或 mid，缺少乘數時假設 100，缺少行使價時使用現價。Module 22／主流程／報價診斷亦曾以 ATM 或最近行使價代替未找到的選擇行使價。缺少 bid/ask 時，驗證及資料補值路徑會將估算值寫入正式 bid/ask 欄位。
- 舊行為 → 新行為：mark-only、單邊、交叉、估算、過時或無報價大小仍可計入可交易價格 → 可執行入場價格要求有效雙邊報價、正數 bid、ask 不低於 bid、正數兩側報價大小、新鮮報價且非估算。Long 使用 ask，short 使用 bid，其他價位只留作診斷。
- 舊行為 → 新行為：沒有首選行使價時回退至 ATM／最近價 → 僅匹配策略首選的精確行使價。找不到首選價、報價或乘數時回傳不可用，不代填。
- 舊行為 → 新行為：估算 bid/ask 寫入正式報價欄位 → 估算值分開存於 `estimated_bid`、`estimated_ask`、`estimated_spread`，並標記不可執行。
- 舊行為 → 新行為：IBKR 單邊報價覆蓋 Yahoo 完整報價，或以 IBKR 時間戳更新仍保留的 Yahoo 價格 → 只有有效雙邊 IBKR 價格才覆蓋 canonical 報價及其 provenance。單邊報價及其行情資訊留在 `ibkr_*` 診斷欄位。
- 驗收指令及數目記錄於 [G-02 驗收日誌](../output/verify/final-fix-v2/G-02.log)。本項使用離線測試，沒有連接 IBKR 或發出交易操作。

### G-03 報告最終閘門、單一快照及輸出一致性 — 已修正

- 核對結果：規格所列問題屬實。報告摘要原本可以把 Module 22、Module 27、Module 32 或比較器的模型首選帶入最終策略欄位，卻沒有要求完整合約身份、`execution_gate=pass` 和零阻擋。CSV、TXT、結構化輸出與快照亦沒有共用一份帶最終狀態的正規化決策快照。
- 舊行為 → 新行為：缺少或格式錯誤的 joint decision、身份不完整、執行閘門未通過或仍有阻擋 → 最終狀態固定為 `NO_TRADE`，最終策略為觀望／等待，候選保留在 `diagnostic_*`／`candidate_reference_only` 範圍。
- 舊行為 → 新行為：score-only 首選可顯示為最佳／建議行使價 → Module 22、Module 27、Module 32、策略推薦及 comparator 的候選在非交易狀態全部標示為診斷資料，不再成為 final/best 或可執行行使價。
- 舊行為 → 新行為：JSON、CSV、TXT、Web／Telegram 結構化輸出和 snapshot 各自讀取不同狀態 → JSON 的正規化計算結果及 `report_context` 成為同一輪輸出的來源，snapshot 保存 `final_decision`，drift 比較最終狀態。
- 舊行為 → 新行為：人工覆核只套用文字條款 → approved/modified 覆核現在必須綁定 conId、right、strike、expiry、multiplier、currency、策略、Gateway session、數量上限及執行報價，並重新計算權利金、損益平衡、最大損益；pending、失配或未覆核均不能產生 `execution_ready`。
- 新增離線驗收：`tests/test_g03_final_gates.py` 覆蓋阻擋候選、缺 joint、同一行使價不同到期日、pending review、所有報告格式狀態一致及 snapshot drift。
- 驗收指令：`python -m pytest -q --tb=short tests/test_g03_final_gates.py tests/test_report_summary_consistency.py::test_live_report_generator_final_gates_names_h1_and_h2` → **7 passed、0 failed、1 eventkit DeprecationWarning**。
- 另外執行 `python -m pytest -q --tb=short tests/test_option_snapshot_store.py` → **11 passed、0 failed、1 eventkit DeprecationWarning**；changed files `compileall` 及 `git diff --check` 通過。
- G-03 全程離線，沒有連接 IBKR、請求行情、下單、取消訂單或呼叫 `placeOrder`。

### G-04 Order-submission traps and Paper smoke safety

- Commit: `FINAL-V2: G-04 order safety traps and smoke preflight` (`713c51b`).
- Evidence: `output/verify/final-fix-v2/G-04.log`.
- The production tree had no order submission or order mutation call. The existing `whatIfOrder` path remains a read-only margin simulation.
- Added one shared test fake that raises for `placeOrder`, `submitOrder`, `exercise`, liquidation, `transmit`, order `cancel`, and order `modify`. `cancelMktData` remains available for read-only market-data cleanup.
- Added an AST regression test over all production Python files. A future order call fails the suite. Margin, scanner/ranking, evidence, Paper snapshot, and review paths are covered by the same fake.
- Made `IBKRClient.read_only = True` explicit. The smoke test now requires an explicitly stated Paper mode, host, and port before client construction, rejects live and unknown-port targets before analysis, and treats empty, error, blocked, or partial analysis as failure. It never connects unless `RUN_IBKR_INTEGRATION_TESTS=1` is set.
- Updated the stale scanner fixture from `review_candidate` to `diagnostic_only` because G-03 requires a complete execution gate.
- Acceptance: 122 passed, 1 skipped, 1 existing eventkit warning. No IBKR connection or order operation was performed.
### M-10 離線驗收與 NVDA 保存快照重評 — PARTIAL

- M-10 證據已存本地。本階段變更為本紀錄及 `output/verify/wp1-min/` 內的 M-10 驗收證據。單一 M-10 提交待驗收完成。
- 受影響測試基線於主工作樹執行，653 個通過、1 個警告，106.75 秒。當時工作樹含未提交的 ranker 修改。 基線指令及日誌 (artifact missing from available worktrees; SHA-256 unavailable; `output/verify/wp1-min/M-10-affected-baseline.log`)
- 全套 pytest 於隔離工作樹 `af995eb` 執行，該提交與本機 `main` 的 `9b63e78` 只在 FIX_LOG 有差異。設 `IBKR_ENABLED=False` 及 `RUN_IBKR_INTEGRATION_TESTS=0` 後執行 `python -m pytest -q`，1,151 個通過、1 個跳過、0 個失敗、5 個棄用警告，204.43 秒。跳過的是需要真實 Gateway 的整合測試。 全套測試日誌 (local-only; SHA-256 `41c618255b8fd50700e49f2d33c84ccc70562fab17016c7dd6b6cf05096cd283`; `output/verify/wp1-min/M-10-isolated-full.log`)
- 以同一隔離版本透過 `scripts/revalue_saved_option_snapshot.py` 重評 2026-11-25 的 NVDA 快照。重評前後來源 SHA-256 均為 `ad26a84d5cd57fdbcebdf3003d0678e612f53ef3001f5a9ce102ce16e6b7ce16`。256 個候選中有 35 個通過報價初步覆核、221 個僅供診斷。四策略各有 0 個通過最終條件，結果為 `NO_TRADE`。 重評指令與輸出 (local-only; SHA-256 `d94f4d1f71ebf18bd9c1cb8db74f1ebebab35a0a56b979465bf75bb0987cc397`; `output/verify/wp1-min/M-10-nvda-revalue.log`) · 重評報告 (local-only; SHA-256 `e607817d78575e8791ba7740b07736071f05669cd0208e88c4c7d33bbcab84ec`; `output/verify/wp1-min/M-10-nvda/NVDA/report_NVDA_20261125_224305_integrated.txt`)
- K=115 賣出認沽在原快照時間重跑 H1（合約比較），交易所來源、報價條件、合約交割條款及接貨資金有待確認，判定 `review_required`。H2（四策略決策）同樣判定 `review_required`，未選中合約。逆勢是方向提示，選擇條件標記為 `false`。 H1/H2 判定證據 (local-only; SHA-256 `b54a996dce6211e8224b0144c40928bb47d88cbae32125e76ae98d93b0aa520f`; `output/verify/wp1-min/M-10-nvda/K115-gates.json`)
- `scripts/audit_saved_rth_acceptance.py` 使用重評的 `*_analysis.json` 和配對 TXT，結果 `PARTIAL`。256 個候選逐列比較，1,176 個公式欄位經核對，0 個重建差異，88 列缺損益數值輸入。報告披露檢查 `PASS`。供應商價格、報價條件、OI 生效日期及實證勝率仍待驗證。前次誤傳摘要 JSON 時，腳本因缺 `snapshots` 中止。 稽核指令 (local-only; SHA-256 `329798bcfa460c4046a06765e6363010c29c61f70ac39b8cefb49fe35e1ea70d`; `output/verify/wp1-min/M-10-nvda-acceptance.log`) · 稽核 JSON (local-only; SHA-256 `1253651c0157c2c9472952e77578d7c3627570460c8cbf2f3757d4ce048d2d8f`; `output/verify/wp1-min/M-10-nvda/acceptance.json`)
- OI 規則驗收 `FAIL`。報價、合約和估值時間相同的兩個離線案例中，OI 年齡為 1 個交易日得到 `pass`，8 個交易日則因 `stale_open_interest` 得到 `blocked`。WP1-minimal §1 規定超過 5 個交易日應為警告。問題在 ranker 把 `stale_open_interest` 加入硬性執行阻擋。 重現輸入與結果 (local-only; SHA-256 `0d86c6b1894797bca67ca1af0bac468d2913568c2374433c534aa4c8d5f8ef7f`; `output/verify/wp1-min/M-10-oi-rule.log`) · [ranker 原因清單](../calculation_layer/cross_ticker_ranker.py#L1513)
- 報告首段以 `ibkr_disabled` 解釋無法取得期權鏈，下文載明使用保存期權鏈完成重評。本次披露檢查的 `PASS` 確認報告有機率校準提示，來源文字的矛盾另記待修。 重評報告首段 (local-only; SHA-256 `e607817d78575e8791ba7740b07736071f05669cd0208e88c4c7d33bbcab84ec`; `output/verify/wp1-min/M-10-nvda/NVDA/report_NVDA_20261125_224305_integrated.txt`)
- 本輪為離線，`ibkr_session_stated_by_user=null`、`ibkr_mode=unknown`、`host=none`、`port=none`、`market_data_type=unknown`。快照內的原觀察資料類型屬於歷史紀錄。美股正常交易時段的只讀跨標的掃描，尚待使用者依 WP1-minimal §2 及 M-10 指定本次 `paper` 或 `live`。 重評判定證據 (local-only; SHA-256 `b54a996dce6211e8224b0144c40928bb47d88cbae32125e76ae98d93b0aa520f`; `output/verify/wp1-min/M-10-nvda/K115-gates.json`)

| 項目 | 驗收證據 |
| --- | --- |
| M-00 Gateway 模式 | 離線測試驗證明確選擇模式及未聲明時的行為。Paper RTH 已連線，但 M-10 發現報告錯列為停用，session 紀錄驗收失敗。 [M-00 測試](../output/verify/wp1-min/M-00.log) · M-10 Paper 報告 (artifact missing from available worktrees; SHA-256 unavailable; `output/verify/wp1-min/M-10-paper/paper_20261208_223049_NVDA_GOOG_20270115_rth.md`) |
| M-01 Theta | 端到端測試驗證 DataFetcher 到 Module 22 使用 `365 calendar days`，保留每日 Theta 原值。 [M-01 測試](../output/verify/wp1-min/M-01.log) |
| M-02 IV | 測試驗證 IV `1.20` 進入計算時為 120%。 [M-02 測試](../output/verify/wp1-min/M-02.log) |
| M-03 短倉 | 缺少可用的每張風險資金資料時張數為 0。$2.00 權利金的測試止損為 $3.00。 [M-03 測試](../output/verify/wp1-min/M-03.log) |
| M-04／M-06 方向 | 四策略的入場方向映射一致，逆勢有警告並保留候選。 [M-04 測試](../output/verify/wp1-min/M-04.log) · [M-06 測試](../output/verify/wp1-min/M-06.log) |
| M-05 EV | 測試驗證提早平倉仍有時間值、短倉以風險資金作回報分母、調整項只計一次。 [M-05 測試](../output/verify/wp1-min/M-05.log) |
| M-07 到期日 | 兩輪 Module 32 均用主到期日合約鏈。 [M-07 測試](../output/verify/wp1-min/M-07.log) |
| M-08 供應商證據 | 原配對案例通過，逾 5 個交易日的 OI 仍會被硬性阻擋。 [M-08 測試](../output/verify/wp1-min/M-08.log) · 逾期 OI 驗收 (local-only; SHA-256 `0d86c6b1894797bca67ca1af0bac468d2913568c2374433c534aa4c8d5f8ef7f`; `output/verify/wp1-min/M-10-oi-rule.log`) |
| M-09 Web | 依使用者指示 `web not used — deferred`。 [M-00 紀錄](#m-00-gateway-session-explicit-livepaper--pass) |


### M-10 Paper RTH 驗收（2026-12-08）— PARTIAL，未提交

- 2026-12-08 22:30:49 至 22:34:23 澳門時間，在 NYSE RTH 以隔離提交 af995eb3ab9b5a98b1a50e6f8d8c4ca5b823b02a 執行一次 --paper 唯讀掃描。使用者聲明模式為 paper，實際連線目標為 127.0.0.1:4002，Client ID 為 1762。客戶端設定 readonly=True，掃描輸出 order_submission=disabled，沒有呼叫下單流程。 Paper 執行日誌 (artifact missing from available worktrees; SHA-256 unavailable; `output/verify/wp1-min/M-10-paper/paper_20261208_223049_NVDA_GOOG_20270115_rth.log`) · [執行前檢查](../output/verify/wp1-min/M-10-paper-preflight.log)
- 掃描 NVDA 和 GOOG 的 2027-01-15 到期日，兩個快照均完整涵蓋 IBKR 可用行使價。取得 NVDA 86 個 Call 和 86 個 Put、GOOG 83 個 Call 和 83 個 Put；共 676 個策略候選。輸出 20 個排名列，其中 116 個候選可供人工複核，560 個只供診斷。執行狀態為 completed，退出碼為 0。 完整排名 JSON (artifact missing from available worktrees; SHA-256 unavailable; `output/verify/wp1-min/M-10-paper/paper_20261208_223049_NVDA_GOOG_20270115_rth.json`) · Markdown 報告 (artifact missing from available worktrees; SHA-256 unavailable; `output/verify/wp1-min/M-10-paper/paper_20261208_223049_NVDA_GOOG_20270115_rth.md`)
- Gateway context 記錄 mode=paper、port=4002、市場資料類型 code=1（Live）、is_rth=true。但同一份 JSON 的 metadata.ibkr_session 錯誤記錄 ibkr_enabled=false、ibkr_connected=false、ibkr_mode=unknown、market_data_type=null、ibkr_session_stated_by_user=null；Markdown 首段亦錯稱「IBKR 已停用」，並把決策原因列為 ibkr_disabled。此結果確認 M-00 的「報告記錄使用者聲明 session」驗收失敗，且報告與實際連線資料互相矛盾。
- NVDA 和 GOOG 的共同決策 JSON 均為 NO_TRADE、沒有選中合約，四策略各自的最終合資格數均為 0。診斷列顯示 Long Call／Long Put 的示例 EV 為負，裸賣 Call 因無上限風險不能納入有限風險比較，Short Put 則未通過報價或指派條件。這些決策資料與報告所寫的 ibkr_disabled 原因不一致。
- 保存候選稽核為 PARTIAL：676 個候選全部重建並逐列比較，檢查 4,382 個公式欄位，發現 0 個重算差異；50 列缺少部分損益公式輸入，故不能標為完整 PASS。稽核不驗證 IBKR 報價真實性、報價條件、OI 生效日或經驗勝率。 驗收稽核 JSON (artifact missing from available worktrees; SHA-256 unavailable; `output/verify/wp1-min/M-10-paper/paper_20261208_223049_NVDA_GOOG_20270115_rth.acceptance.json`)
- 快照有 338 張期權合約。報價條件可用數為 0，OI as-of 日期可用數為 0；NVDA／GOOG 的 OI 數值來源分別為 163／150 筆，交易所來源為 334/338 筆。候選報價品質為 116 筆可供複核、560 筆僅供診斷，主要硬性原因包括無效報價值、價差過闊、低於內含價值及單邊／缺失報價。供應商價格真實性、報價條件及 OI 日期本次仍未驗證。
- 此結果連同既有離線發現，令 M-10 保持 PARTIAL：八個交易日 OI 仍觸發 stale_open_interest blocker，與 WP1-minimal §1 要求的 WARNING 不一致；Paper 報告 session metadata 又未正確呈現已成功連線。本任務禁止改生產邏輯，故兩個問題均未在 M-10 修復。測試、報告與市場資料證據留在本機，M-10 未提交，亦未宣稱 WP1-minimal 完成。

### 修正後驗收（2026-12-08 美東）

隔離分支 `codex/wp1-min-revision` 已提交 M-00 工作階段修正 `376a6fb`、M-08 OI 警告修正 `032fd18` 和 M-10 驗收 `3322018`。Paper RTH 的 NVDA／GOOG 唯讀掃描及連線資料一致性通過。保存資料稽核為 `PARTIAL`。676 個候選的已核對公式欄位差異為 0，44 個候選缺入場報價。全套離線測試為 1,159 項通過、1 項跳過、0 項失敗。以上結果適用於隔離分支的驗收版本。 [隔離分支的驗收與證據](../../option_trading_system_wp1_revision/docs/FIX_LOG_WP0.md)

### G-06 OI 日期推定及 OI-derived signal 閘門 — PASS（離線）

- 規格來源：`Codex 最終修改規格 V2.md` G-06。推定日期集中由 `infer_open_interest_as_of()` 處理，固定為上一個 NYSE 交易日 16:00 ET，來源標籤為 `inferred_previous_trading_day_close`。不接受 `ibkr_api` 作為 OI 生效日期來源，非法來源會清除日期並回到 `unavailable`。
- 推定日期只作流動性及年齡標籤。0–1 個交易日輸出 `INFO`，2–5 及超過 5 日輸出 `WARNING`，`stale_open_interest` 不再進入 ranker、成本比較或 Paper replay 的硬阻擋清單。真正的報價、跨價、延遲行情、單邊報價及其他執行障礙仍保持阻擋。
- Module 30 的 Vol/OI、零 OI、smart-money、OI change 只在合約列具備完整且已保存的本地 OI 歷史時產生。推定、缺日期、刪除日期或未核實來源均回傳 `no_oi_history` 或不產生 signal。Module 22 仍可保存活動文字作診斷，但 UOA bonus 在非核實 saved history 時固定為 0。
- Module 31 的 OI PCR、Max Pain 及 GEX 要求每個有 OI 的列都具有可解析日期及 `saved_local_oi_history`。Strike Surface 的 OI concentration、Vol/OI ratio 及日對日 OI change 同樣要求 verified saved history。保存的 snapshot、flow 及 Paper ranking observation 會保留 conId、乘數、OI 日期及來源、觀察時間、交易所及 quote condition 欄位。
- 測試命令：`$env:IBKR_ENABLED='False'; $env:RUN_IBKR_INTEGRATION_TESTS='0'; python -m pytest tests/test_ibkr_quote_quality.py tests/test_module30_unusual_activity.py tests/test_module31_advanced_metrics.py tests/test_option_flow_history_store.py tests/test_option_snapshot_store.py tests/test_module22_priority_a3.py tests/test_pipeline_option_diagnostics.py tests/test_cross_ticker_ranker.py tests/test_strike_surface_analyzer.py tests/test_paper_snapshot_collector.py -q --tb=short`。
- 結果：`208 passed、1 warning、43.12 秒`。另加跑 OI quote、Module 30 及 Module 31 回歸為 `40 passed、1 warning、2.99 秒`。`compileall` 通過，沒有連接 Gateway、沒有行情訂閱、沒有 order 或 `placeOrder`。
- 證據：`output/verify/final-fix-v2/G-06.log`。本項只完成離線邏輯與保存欄位驗收，未宣稱供應商實際提供 OI as-of 日期或實證勝率已驗證。

### G-06 整合後重驗（2026-12-17）

- 整合提交為 `8d00907`。保留 G-01 至 G-05 的 Greeks、快取、最終閘門及報告診斷資料行為。
- 修正整合時發現的回歸。OI 年齡、缺少 quote size、推定 OI 日期只作警告或診斷，不能單獨阻擋成本比較。沒有有效 final joint candidate 時，風險資料保存於 `diagnostic_risk_analysis`，最終欄位仍為 `NO_TRADE`／觀望。
- 驗收結果：239 passed、1 個既有 eventkit asyncio deprecation warning、0 failed。沒有連接 Gateway，沒有行情訂閱或交易指令。
