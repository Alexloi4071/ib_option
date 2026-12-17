# Option Decision System Execution Plan

> Historical project record through 2026-11-19. The status register and operational
> instructions in this document are superseded. Use [docs/README.md](README.md),
> [FIX_LOG_WP0.md](FIX_LOG_WP0.md), and the sequential G-task records for current
> implementation status and policy.

## Historical US Options Status 2026-11-19

The dated observations below record the state and acceptance evidence captured
at that time. They do not state current system status.

### Historical Handoff 2026-11-19 (RTH Collection Preservation Follow-up)

2026-11-18 美東 13:31（香港 2026-11-19 02:31）已用單一 Paper Gateway
`127.0.0.1:4002` 完成 NVDA `2026-12-31` 唯讀 RTH 擷取；連線約 22 秒後正常斷開，
沒有第二個掃描 client、沒有下單。IBKR 為 Live type 1、`outside_rth=false`，86 張合約、
172 個四策略候選、0 個抓取錯誤。完整排名欄位保存為 `full_ranked_candidate_rows_v1`，
排名 JSON 的 172 列通過保存接受稽核；稽核只代表保存欄位、身份和確定性公式一致。

本批修正 replay 保存範圍：排名 JSON 原已保存 172 列，但 collection 之前只寫入 40 列精簡
排名觀察。`collect_ranking_observations` 現在在有完整候選稽核欄位時保存全量候選，並寫入
`observation_scope=full_candidate_universe`、來源列數及候選數；舊格式仍明確標記
`compact_ranked_view`。目前批次 `output/paper_rth/collection_20261119_023119_rth_evidence.json`
已保存 172 列，合併資料為 3,212 筆、0 個重複 analysis id。

最新產物：保存稽核 `output/verify/nvda_saved_acceptance_20261119_023119.json` 為 `PASS`；
資料稽核沒有發現合約或算術錯誤，但 86 張仍缺 OI 生效日、OPRA quote condition、交付股數
證據及提供者報價時間戳。品質閘門仍為 `all_blocked`，共同決策 `NO_TRADE`；replay 預覽
172/172 未標籤，校準狀態 `not_calibrated`。

本批相關測試 68 項通過；完整 pytest 為 **1002 passed、1 skipped、5 個依賴棄用警告**，
`py_compile` 和 `git diff --check` 均通過。

跨日比對 11/17 至 11/18 現在能看到 11/18 的 86 個合約，但 11/17 舊格式只有 12 個保存
排名合約，兩日交集仍只有 12 個；這不是完整鏈覆蓋，不能作為 86 個合約的跨日驗收。下一個
不同美東交易日必須使用新格式收集，並繼續保留 OI、quote condition 和交付資料閘門。

#### Earlier offline follow-up (historical, no new IBKR request)

較早的盤外批次只重用已保存的 NVDA `2026-12-31` Paper/RTH 快照，沒有新增 IBKR 連線、行情請求或訂單。掃描器現會保存完整候選列 `candidate_audit_rows`，並標記 `full_ranked_candidate_rows_v1`；保存稽核會檢查格式、列數、四策略身份、重複／缺少候選、完整欄位及獨立損益公式。TXT 亦會區分候選保存檢查與供應商行情真值／勝率驗證。

該盤外批次續接回歸測試共 **93 passed**，只有第三方 `eventkit` 事件迴圈棄用警告；`py_compile` 和 `git diff --check` 通過。以舊 NVDA 快照重建的驗證副本有 172/172 列逐欄一致、1,204 個確定性損益欄位通過，重新稽核為 `PASS`，產物為 `output/verify/nvda_full_candidate_rows_audit_20261119_0149_recheck.json`。這只驗證目前算法對保存輸入的可重現性，不是原始掃描的歷史逐列結果。

原始 `output/cross_ticker_rankings/paper_20261119_012058_rth_evidence.json` 使用舊格式，重新稽核仍是 `PARTIAL`：86 張合約、172 列可重算，但原掃描只保存精簡排名列，157 列當時未顯示的候選無法事後還原為歷史事實。配對同一時間戳的 `output/NVDA/report_NVDA_20261119_012058.txt` 後，報告披露為 `PASS`，但這不會提升候選歷史比對狀態。較早的 `nvda_saved_acceptance_20261119_001906.json` 也不代表缺口已消失。該行情時間是美東 2026-11-18，不是 11-19 跨日樣本。

這批仍有 86 張原始合約、172 個四策略候選（每策略 43 個），推薦品質閘門通過 0 個；共同決策維持 `NO_TRADE`。OI 生效日期、OPRA 報價條件、交付股數、供應商價格真值及帳戶集中度等限制仍在；模型機率和診斷 EV 未經樣本外校準，不能稱為已驗證勝率或可成交報價。

### Next Execution Order

1. 當時的下一個不同美東交易日 RTH 以一個 Paper client 執行 NVDA `2026-12-31` 只讀擷取；命令為 `python scripts/run_rth_option_evidence_session.py --paper --tickers NVDA --expiration 2026-12-31 --limit 40`。此命令是歷史記錄，不是現行工作安排。
2. 確認新產物使用 `full_ranked_candidate_rows_v1` 且 collection 保存完整候選；對照同一 `conId` 的兩個不同美東交易日，檢查欄位、身份、公式及跳過原因。保留舊格式只有 12 個 11/17 排名觀察的限制，不把重建副本當成歷史原始結果。
3. 取得具明確生效日期的 OI、可保存的 OPRA 報價條件及合約交付內容證據；缺少時維持品質閘門封鎖。
4. 核對供應商價格真值、Greeks／IV 來源、期限利率及離散股息適用性。
5. 累積並覆核足量結果標籤後才評估校準及勝率；不套用未審查標籤、不自動下單。

### Current Handoff 2026-11-18 (Report Output Follow-up)

交易報告呈現續修：先前直接轉寫驗收 Markdown 的 TXT 已改由專用交易渲染器輸出，
保留共同模型的行使價、成本、盈虧、機率和建倉限制，把工程紀錄留在驗收檔。
本次 NVDA 同路徑報告已離線重建，來源雜湊及 `NO_TRADE` 未變，沒有新增行情請求。
原報告修復聚焦回歸 149 項通過；本次再把技術方向、歷史參考位、日內條件及財報狀態
整合到新掃描 TXT，離線合併回歸 301 項通過。原 NVDA 證據未保存 K 線，不能為舊行情
補造技術結果；同一路徑報告已從原始 JSON 更新並保留 `NO_TRADE`。尚待新的 Paper 盤中
整合驗收。詳見
[BUG_REPORT_TRADING_CONTENT_2026-11-18.md](BUG_REPORT_TRADING_CONTENT_2026-11-18.md)。

NVDA／2026-12-31 的盤中唯讀掃描已完成：172 個候選、四策略各 43 個、0 個
通過推薦品質閘門，共同決策 `NO_TRADE`。此前 RTH 流程只保存共用 JSON／Markdown，
漏接既有股票資料夾 TXT，導致使用者找不到報告。本次已補上單股票相容輸出及
工作階段 `artifacts.user_report`，並從保存資料補產
`output/NVDA/report_NVDA_20261118_004745.txt`；未重新連線 IBKR，原排名 JSON 雜湊未變。

本次報告／路徑／策略呈現回歸 **138 passed、2 個依賴警告，6.28 秒**。
這次修改沒有解除 OI 日期、報價條件、交易所來源或帳戶風險阻擋，亦未建立
勝率校準。輸出規則見 [REPORT_OUTPUT_LAYOUT.md](REPORT_OUTPUT_LAYOUT.md)，
近期計算與 NVDA 驗收細節見
[BUG_TERM_DIVIDEND_JOINT_DECISION_2026-11-17.md](BUG_TERM_DIVIDEND_JOINT_DECISION_2026-11-17.md)。

### Current Handoff 2026-11-18 (Technical Context Follow-up)

已把保存的日線、單次日內 15 分鐘 K 線、技術方向、歷史區間／均線參考位、VWAP／開盤區間
及事件狀態接入交易 TXT；上下文是 advisory，沒有調高共同模型機率或改變四策略排序。
日線輸入按股票保存一次並由波動率與技術模組重用，品質探針重用同一日內結果。Module 24
修正 Wilder RSI 種子、合法零值、缺少長期均線的假偏空及零 MACD／ADX 呈現。續修詳見
[`BUG_REPORT_TRADING_CONTENT_2026-11-18.md`](BUG_REPORT_TRADING_CONTENT_2026-11-18.md)。

本批聚焦測試 121 項及掃描器／策略回歸 176 項均通過，只有依賴棄用警告。仍欠同一 IBKR
Paper session 的盤中整合驗收、OI 生效日期、quote condition、交易所來源、交收／帳戶適用性
及跨日樣本校準；因此不能把目前機率寫成已驗證勝率，也不能把無證據的最低成本寫成推薦。

### Prior Handoff 2026-11-16 (Retained Context)

最新交付 P1-B／P2-B 已包含盤中證據。Module 22 統一每日 Theta／每波幅百分點 Vega，
移除到期損益重扣 Theta，保留原始 IBKR Theta 及未驗證日基準，並加入有標示的本地
歐式 Theta、逐合約正股觀察和逐到期日原子中斷保存。Natenberg 命名 PDF 實為 Jay
Kaeppel，已撤銷該書覆蓋宣稱並加入來源警告；全書覆讀和規則來源審計尚未完成。

本地 22:31:56–22:37:16，以一個唯讀 Paper client 完整掃描 AAPL，4 個到期日、602 張
合約／1204 列策略候選；650 列有診斷 EV，0 列通過推薦品質閘門。602 張均保留正股
觀察，間隔 0–2 秒，但提供者模型時間未知仍未知。其後修復本地補算沿用初始股價、
股息 helper 額外正股串流及利率來源標記；22:55 單合約補驗證實只用一次正股及一次
期權串流，股息／補算不增加行情請求，全部已取消及斷線。原完整掃描保留為較後修復前
證據，未將補驗擴大宣稱為修正後全鏈驗收。

最新完整回歸 **865 通過、1 跳過、6 個依賴警告，101.17 秒**；最後利率來源修復的
聚焦回歸 **24 通過、2 個依賴警告，8.17 秒**，未再跑完整套件。P1／P2／P3 尚未結案。
最新證據與續接順序：
[`P1B_P2B_RTH_RESULTS_2026-11-16.md`](P1B_P2B_RTH_RESULTS_2026-11-16.md)。

Earlier P1-A/P2-A fixed a 100x evaluator IV-sensitivity error and removed
trade-condition/quote-condition conflation and the ineffective AllLast
fallback. The sensitivity field is not used by the main EV/ranking/report
consumers; no improved ranking is claimed from that fix. Independent numeric
checks passed 109/109. Offline lineage checks found no checked identity/numeric
mismatch in 626 saved contracts, but 614 Theta bases remain unverified and
596 model computation timestamps unavailable. OI dates, quote conditions,
deliverables and timezone/source-time evidence still limit acceptance.
Earlier batch details:
[`P1A_P2A_OFFLINE_AUDIT_2026-11-16.md`](P1A_P2A_OFFLINE_AUDIT_2026-11-16.md).
The capability matrix, updated with the November 16 RTH observations, is in
[`PROVIDER_CAPABILITY_MATRIX_2026-11-16.md`](PROVIDER_CAPABILITY_MATRIX_2026-11-16.md).
The IBKR Theta day-count basis still requires provider confirmation. Live
ingestion retained every per-contract underlying observation; the later local
calculation repair has a targeted live check, not a repaired full-chain rerun.

Completion schedule and acceptance checklist are now maintained in
[`OPTION_SYSTEM_COMPLETION_PLAN_2026-11-16.md`](OPTION_SYSTEM_COMPLETION_PLAN_2026-11-16.md).
The engineering estimate at the start of this batch was 28--43 active hours:
24--37 outside RTH, and 4--6 during 2--3 RTH sessions. This is a baseline, not
a renewed full remaining estimate after the partial deliveries above. The
original schedule spans 5--8 working days at roughly six hours/day; a provisional target
is 2026-11-20 through 2026-11-25 if the necessary data is available and no major
new defect is found. Outcome review/calibration adds approximately 8--16 active
hours, with a first 6--15 week evaluation window for new 30--90 day cohorts.
Neither date nor snapshot count guarantees empirical calibration. No fixed
date for overall 100% acceptance is justified while source and outcome gates
remain open. The earlier percentages are rough estimates, not correctness
probabilities or a weighted schedule.

At 2026-11-16 09:52 UTC a bounded read-only connectivity smoke test took 6.984
seconds. One Paper API connection on 4002 succeeded and was disconnected.
Finnhub quote and earnings endpoints returned usable basic schemas; candles
and dividends returned HTTP 403. The quote timestamp was the prior trading
day and was not accepted as current live data. Finviz returned HTTP 200 but
the scraper produced no usable fields. That Finviz failure was subsequently
resolved at 12:17 UTC; Finnhub candles/dividends remain open. VPN/IP change
alone did not establish full provider recovery. Initial evidence is in
`output/provider_connectivity/provider_connectivity_20261116.json`.
The Finviz root-cause/fix report is
[`FINVIZ_ROOT_CAUSE_AND_FIX_2026-11-16.md`](FINVIZ_ROOT_CAUSE_AND_FIX_2026-11-16.md).
Confirmed issues were unsupported Brotli advertised after the Requests
transport switch, first-table-only parsing of the six-table official page,
an advertising-script false block, and duplicate EPS labels with different
units. A fresh ordinary HTTP request succeeded with gzip; DataFetcher reused
the resulting cache twice without another external request. Related tests:
16 passed. This closes only the Finviz fundamentals subtask of P2.
The connectivity batch's original numeric benchmark passed 33/33 checks;
the later 109-check result above supersedes it as current numeric evidence.
Neither establishes empirical win rates or full formula/input coverage.

The end goal is a trustworthy, read-only US equity options decision report. A
user should be able to compare Long Call, Long Put, Short Call, and Short Put
for value, entry cost/credit, maximum profit/loss, and model probability of
profit or reaching a specified underlying level. With no expiry specified,
the scanner uses IBKR-listed expirations 30--90 calendar days away and fetches
the complete available strike chain once per ticker/expiry. A model probability
is not an empirical win rate until reviewed, non-overlapping outcomes support
out-of-sample calibration. TradingView MCP remains excluded; IBKR supplies
option contracts, quotes, IV, Greeks, volume, and OI.

Completion is assessed on two separate tracks because passing code tests does
not prove live trading evidence:

- Engineering implementation: approximately **85--90%**. Core data governance,
  contract/payoff calculation, four-strategy scanning, expiry selection,
  ranking, report checks, and review/label tooling exist and have regression
  coverage.
- End-to-end trust acceptance: approximately **55--60%**. This is the more
  relevant measure for the user's goal; it remains low while the latest full
  candidate universe has no execution-eligible row and the persisted outcomes
  have no reviewed labels for empirical calibration. These are engineering
  estimates, not a weighted project metric. Earlier percentages in dated
  checkpoints used different implementation-only scopes.

最新完整盤中保存為
`output/cross_ticker_rankings/paper_20261116_223156_rth_evidence.json`：4 個到期日、602 張
合約／1204 列策略，650 列有診斷 EV，0 列可覆核／執行推薦。OI 日期、報價條件、明確
交付內容及提供者報價時間仍缺。2852 筆合併觀察沒有已標籤結果，不能支持經驗勝率。
較早的 11 月 7 日 626 張／1252 列及 897 列診斷 EV 保留為歷史資料，以下重估成本例子
均屬該舊快照；不是本日行情或已驗收交易建議。

The 2026-11-16 premarket continuation added explicit evaluation-time handling
to quote freshness, days-to-expiration, forecast horizon, and entry/exit timing.
The new read-only tool
`scripts/revalue_saved_option_snapshot.py` re-ranks that preserved snapshot at
its original market observation time and records the source SHA-256. It does
not connect to IBKR or overwrite the source. Its JSON/Markdown outputs are
`output/cross_ticker_rankings/paper_20261107_001639_rth_evidence_historical_revaluation.json`
and `.md`. The 12 saved Top-3 contract rows match the original EV, PoP, and DTE
after time-consistent replay. Lowest cost now excludes one-sided, invalid,
wide, stale, or intrinsic-inconsistent quotes. The historical lowest valid
quote costs are $34/contract for Long Call (2026-12-18 K=400), $32 for Long Put
(2027-01-15 K=230), and $23,000 assignment capital for Short Put (2027-01-15
K=230). Short Call's $34,426 covered-share capital proxy is the same across
eligible strikes and therefore does not select a strike. Every value remains
diagnostic because the full quality gate still has 0 reviewable candidates.
The source report's `generated_at` is a naive timestamp with no timezone, so it
cannot be exactly aligned to the final quote observation. Revaluation records
this limitation and uses the IBKR market-data observation time as its reference.

Earlier verification on 2026-11-16, before P1-A/P2-A: focused scanner/data-quality suite **79 passed**;
saved-snapshot revaluation suite **72 passed**; complete Python suite **792
passed, 1 skipped, 6 deprecation warnings** in 70.24 seconds. Touched Python
files compile, and `git diff --check` passes. The
first full-suite attempt exposed two date-dependent fixtures that selected a
Sunday as expiration and consequently got a zero model horizon. The fixtures
now choose a valid listed monthly expiry and derive their model horizon from
the same expiry-time helper as production. No Paper Gateway client was started
in that initial offline verification window. The later connectivity probe
described above opened and closed one read-only Paper session.

Next work order:

1. Continue offline audit after the bounded P1-B/P2-B RTH scan and targeted
   repair check. Review the five duplicate DataFetcher method definitions and
   their effective call paths, rate/dividend suitability, provider-confirmed Theta units,
   then complete numeric and lineage audits against preserved IBKR data:
   contract identity/multiplier, bid/ask side, intrinsic value, breakeven,
   payoff bounds, IV percent/decimal, Greek units, duplicate provider fetches,
   source timestamp/timezone consistency, and zero-versus-missing handling.
   Compare independent formulas with the existing benchmark module and record
   disagreements before changing logic.
   Reconcile the mislabeled Natenberg source and rule attribution before
   claiming local-book coverage; do not relabel Kaeppel excerpts as Natenberg.
2. Review cost ranking separately from value ranking. Low premium and low
   assignment capital do not imply high expected return; show the cost basis,
   delta, IV/skew, liquidity, EV, and risk side by side.
3. After P1--P3 reach their gates, use one Paper client for formal R1 and a
   later trading day's same-contract R2. Verify type 1,
   `outside_rth=false`, current underlying/option observation times, contract
   IDs, and one fetch per key. Do not open additional clients or submit orders.
4. Find a licensed, provider-confirmed OI as-of and quote-condition source or
   keep these gates blocked. Do not infer OPRA conditions or OI freshness from
   an observation timestamp.
5. Collect later observations for the same contract IDs, preview replay,
   manually review labels, then build purged/embargoed out-of-sample
   calibration. Until that evidence exists, retain diagnostic-only wording and
   do not call PoP or touch estimates verified win rates.

The replacement Web UI remains deferred. Automatic order submission remains
disabled.

### User-Facing Option Report Follow-Up 2026-10-29

Ordered issue register and resolution:

1. **Win-rate wording did not answer the strike question.** The report now
   separates uncalibrated model probability of profit at expiration from the
   path estimate of reaching the strike before expiration. Calls use an
   underlying level at or above the strike; puts use a level at or below it.
   These values are not historical win rates until labeled outcomes support
   calibration.
2. **The four single-leg strategies lacked a useful price/value comparison.**
   The comparison evaluates Long Call, Long Put, Short Call, and Short Put
   across the selected chains using Ask for long entries and Bid for short
   entries. It reports expected value relative to defined maximum loss, lowest
   debit, highest credit, maximum profit, and model probability of reaching
   maximum profit. Naked Short Call has no finite risk-adjusted ranking because
   its maximum loss is unlimited. Long Call has no finite maximum profit.
3. **Unspecified expiration did not have a clear complete scope.** The default
   scan covers every listed expiration through 90 calendar days and requests
   all available strikes for each date. The report records requested,
   analyzed, and missing expirations plus strike-scope and quote coverage. A
   missing explicit expiration stays unavailable instead of switching to the
   default scan. Same-expiration time-to-expiry is recalculated from the
   valuation timestamp.
4. **A price could look actionable without complete quote evidence.** Delayed,
   frozen, stale, estimated, crossed, outside-RTH, or non-firm quotes are
   blocked. Missing live-source, quote-condition, exchange, quote-freshness, or
   open-interest-freshness evidence is marked `review_required`; model results
   remain visible as comparisons but are not execution-ready.
5. **Yahoo OHLCV output could be malformed or multi-level.** Historical bars
   are normalized to canonical OHLCV columns, sorted and deduplicated, and
   invalid price/volume rows are removed. An invalid yfinance frame falls
   through to Yahoo Finance V2. The existing Finnhub/IBKR-first provider order
   remains in place. TradingView MCP is not integrated.
6. **Expected value omitted trading costs.** The report now states that broker
   commissions, taxes, and additional slippage are excluded; those inputs need
   an explicit account/broker fee schedule before they can be modeled.

Focused cross-module verification for this follow-up: 218 tests passed,
including candidate comparison, full-strike scan coverage, report rendering,
expiration selection, expiry-choice integration, probability/calibration,
quote-quality, Yahoo OHLCV resilience, and report consistency suites. The
repository-wide run was interrupted at about 24% after one failure marker and
did not emit the failing test name, so that run is inconclusive. Remaining
limits are model probabilities without empirical calibration and execution
readiness when provider evidence is unavailable.

### Implementation Follow-Up 2026-10-28

The option-data boundary is now explicit: option expirations, contracts,
quotes, IV, Greeks, volume, and open interest are IBKR-only. yfinance,
Yahoo-V2, and RapidAPI are not allowed to populate an option chain or option
expiration list. If IBKR is disconnected, unauthorized, delayed, or returns
an empty snapshot, the option result is unavailable and the report records the
gap. Local IV/Greek values remain derived values only when their market inputs
came from an IBKR snapshot.

Finviz is enabled by default as the preferred fundamentals/screening source.
Successful fundamentals are cached locally for six hours, screener results for
15 minutes, and block/challenge responses persist a 24-hour cooldown shared by
local processes. A missing, blocked, or invalid Finviz response falls back to
yfinance company info before Finnhub/Alpha Vantage. The report path reuses one
Finviz cache entry per ticker, so a blocked page cannot be retried by every
fundamentals helper in the same run. Finviz is never a quote or option source.

### Implementation Follow-Up 2026-10-26

The one-minute intraday assumption has been removed from the analysis path.
Technical direction uses a configurable default of 15-minute bars, while Phase
8 tries the configured timeframe and then 30-minute/one-hour fallbacks. Daily
bars remain the structural trend layer. ORB now converts its opening-range
minutes into the required number of actual bars and records the selected bar
interval in the result. One-minute data remains an optional execution-timing
precision source, not a correctness requirement.

Modules 34-37 are executed before strategy recommendation and feed the
execution-quality context. Volume profile uses daily OHLCV; large-order
detection requires actual trade/tick rows; liquidity uses intraday OHLCV
windows; short-interest uses IBKR shortable fields. A missing external field is
reported as `unavailable` with a reason and never fabricated.

The book audit is now reportable for all nine declared references, including
Hull, Hilpisch, and *Option Pricing: A Simplified Approach*. Reports show each
book's implementation status, runtime modules, validation status, and missing
work. This is an honest transfer register: the local `book/` files are not
loaded by runtime, and the current statuses remain partial or externally
blocked where live evidence is missing.

### Implementation Follow-Up 2026-10-27

Module 42 forecast context is now connected to cross-ticker ranking. The join
key is the canonical `TICKER:EXPIRY`, and every candidate records that key,
forecast status, and provenance. When the configured fetcher exposes daily
OHLCV, the read-only ranking path builds a per-key Module 18/42 context from a
30-day realized-volatility window plus that expiry's nearest available option
IV. Missing candles, IV, or horizon data remain explicitly unavailable; no
forecast is copied between tickers or expiries. The existing
`live_20261026_2226_aapl_msft_skyh.json` artifact predates this change and its
0/444 forecast coverage is retained as historical evidence, not rewritten.

The seven issue groups are now handled in one ordered register: (1) document
and runtime reconciliation, (2) historical-IV provenance, (3) ranking/EV and
forecast provenance, (4) paper replay and timing/session gates, (5) VWAP/ORB
timeframe and RTH guards, (6) strict persistence/reconciliation, and (7)
read-only IBKR/account/SKYH/VZ evidence. Remaining items are acceptance or
external-data blockers, not omitted code paths. The report's book register is
also explicit: all nine books have mapped runtime rule groups, but only the
listed portions are implemented and validated; source PDFs/Markdown are not
silently treated as executable rules.

The register now includes explicit pricing/numerical/early-exercise rule IDs
for Hull, Hilpisch, and *Option Pricing: A Simplified Approach* (`OPT_PRICING_001`,
`OPT_NUMERIC_001`, `OPT_EARLY_EXERCISE_001`). Their remaining chapter-level and
empirical gaps stay visible as `partial`; this is a real rule mapping, not a
claim that the source books were fully reproduced.

Remaining acceptance blockers are unchanged where they depend on external
evidence: provider quote-condition/OPRA provenance, provider OI-as-of
timestamps, restored Live RTH intraday bars, and reviewed same-contract outcome
labels. The ranking-level forecast context is now implemented, but a given run
can still report it unavailable when its daily/option inputs are absent. These are
explicitly external/data-acceptance blockers, not missing technical-analysis
code.

### IBKR Subscription And API-Surface Assessment 2026-10-27

The official IBKR market-data pricing page
(`https://www.interactivebrokers.com/en/pricing/market-data-pricing.php`)
maps the user's four subscriptions as follows: OPRA is US option-exchange
top-of-book data; Network A/CTA is NYSE;
Network B covers NYSE American, BATS, ARCA, IEX and regional exchanges; and
Network C/UTP is NASDAQ. This is the correct base entitlement set for US
equity/ETF option analysis when the underlying is listed on the corresponding
network. It supplies the option quote surface and the underlying L1 surface; it
does not guarantee a firm market in every contract.

A narrow read-only Live/RTH probe on 2026-10-27 confirmed the subscription path:
the Live Gateway reported market-data type 1 and RTH, and AAPL 2026-11-20 340C
returned bid/ask 12.75/13.10, venue provenance, IV 28.66%, model Greeks, volume
1,064 and call open interest 14,820. The same response had no provider
`open_interest_as_of` timestamp. No order, what-if, cancellation or scanner was
run.

The remaining quote-condition issue is an IBKR API/data-surface limitation, not
evidence that OPRA is unsubscribed. The correctly qualified contract's
read-only `AllLast` tick-by-tick request returned IBKR Error 10189 (unsupported
tick-by-tick request), zero conditions and the explicit
`ibkr_reqMktData_snapshot` fallback. IBKR's API tick-type documentation also
states that not every tick type is available for every instrument and that the
API can only deliver data exposed by TWS (`https://interactivebrokers.github.io/tws-api/tick_types.html`). Therefore the four subscriptions
resolve entitlement coverage, but do not resolve these independent gates:

- quote-condition/OPRA-condition availability through the tested API path;
- provider-supplied OI `as_of` and freshness evidence;
- wide or mark-only markets caused by the instrument's actual liquidity (SKYH
  remains an example);
- HMDS/current-session intraday bars when the `ushmds` farm is unavailable;
- depth/order-book or index-specific data that is outside these L1 packages.

The execution gate must continue to treat missing conditions and unknown OI age
as unknown/blocking evidence. Numeric OI remains usable as an observed value,
but the local observation time must not be mislabeled as provider OI age.

### TradingView MCP Feasibility Assessment 2026-10-27

The official documentation at
`https://www.tradingview.com/mcp/docs` identifies the MCP endpoint as
`https://mcp.tradingview.com/mcp`, authenticated with OAuth 2.1 and no API key.
MCP access is included in Essential and above and excluded from trial plans, so
the user's Premium account meets the plan-level requirement. The documented
toolset is Beta, rate-limited to approximately 100 calls/minute/user, and
includes read-only `get_ohlcv` (1m through monthly, up to 5,000 bars),
`get_technicals_rating` (single-timeframe indicators), symbol/screener data,
news, fundamentals, documents, calendars and watchlists. It also exposes write
operations for watchlists and simple price alerts.

The current tool reference contains no option-chain/OPRA bid-ask tool and no
documented IV, option OI, option Greeks, exchange-condition or broker-order
tool. It therefore cannot replace IBKR for contract identity, executable option
quotes, Greeks, OI, quote-quality gates, margin or execution.

More importantly, TradingView's current Terms of Use, section 3
(`https://www.tradingview.com/policies/#terms-of-use`), licenses content and
market data for display-only use and explicitly prohibits non-display use such
as automated trading, algorithmic decision-making, algorithmic trading, risk
management programs, machine-driven processing and building products/services
from the data. It also restricts redistribution and commercial API use absent a
separate written agreement. Premium is an access tier, not a non-display or
redistribution license.

Decision: do not connect TradingView MCP output to ranking, EV, Module 42,
labels, persistence, portfolio risk or execution gates. It may be used manually
as a display-only research aid, with any human note kept separate from market
data provenance. A future written entitlement could justify an isolated,
read-only technical-context adapter, but it must remain secondary and never
override IBKR quality gates. This keeps the current system compliant and avoids
using TradingView data to manufacture missing OPRA/OI evidence.

### Current Evidence

The latest read-only SKYH RTH ranking and collection are
`output/live_rth/live_20261026_133100_skyh_rth_followup.json` and
`output/live_rth/collection_20261026_133100_skyh_rth_followup.json`. The Live
Gateway at `127.0.0.1:4001` reported market-data type 1 (`Live`) and
`is_rth=true` at `2026-10-26T13:31:18Z`; the same `SKYH 2026-11-20` contract
identity was used for 4 calls and 4 puts. The batch contained 16 candidates
and 16 ranked/captured rows, with 0/16 expected-value coverage; all 16 remain
`execution_blocked`/`diagnostic_only`. Greeks and IV covered 8/8 contracts and
exchange provenance covered 8/8, but quote condition was 0/8, provider OI-as-of
was 0/8, fresh OI was 0/16, and forecast volatility was 0/16. No order API was
called. The earlier `*_premarket_diagnostic` batch remains a historical Frozen
diagnostic and is not promoted to RTH evidence.

Preview-only quote replay on the RTH collection returned `matched=0` and left
all 16 rows unlabeled; each entry was rejected by the execution-quality gate.
No label was applied or written.

The complete RTH SKYH report is
`output/SKYH/json/report_SKYH_20261026_214352.json`, with snapshot, flow, and
review artifacts sharing the same timestamp. All four new artifacts are
strict-JSON parseable with no non-finite literals. The report is
`NO_TRADE` / `WAIT`, `execution_ready=false`, `data_quality_status=critical`,
`review_status=pending_review`, and Live/type 1/RTH/read-only provenance. It
records 30-day HV 26.51%, ATM IV 49.72%, and IV/HV 1.876. Local observed-IV
history now has 2 points (still below the 200-point gate), so IV Rank and IV
Percentile remain correctly `null`; the HV proxy is not used as IV history.
Execution quality is blocked by a 62.5% wide-spread rate and 37.5% mark-only
rate, with poor option liquidity. The older
`output/SKYH/json/report_SKYH_20261026_185242.json` remains an untouched
historical artifact that incorrectly contains `IV Rank=100%` despite its own
HV-proxy policy warning; it must not be used for a decision.

The latest RTH account/position probe is
`output/live_rth/ibkr_fx_conversion_probe_20261026_133100_skyh_vz_status_rth.json`.
It is read-only, connected, `Live/type 1`, `is_rth=true`, and has no order
submission. It reports 15 total positions and exactly one option position:
short `SKUU 2026-11-20 20C` (one contract), with 100% delta/gamma/vega/theta
coverage and available FX context. It reports no VZ option position, so VZ is
treated as closed for current portfolio analysis. Historical VZ
reports/reviews remain preserved as history; no reviewer decision is
fabricated or carried forward.

The additional short read-only Live/RTH ranking
`output/cross_ticker_rankings/live_20261026_2226_aapl_msft_skyh.json` covered
AAPL, MSFT, and SKYH for `2026-11-20`. It collected 444 candidates and 20
diagnostic ranked rows with 0/444 expected-value coverage. AAPL supplied 90/90
two-sided quotes and MSFT 119/124; SKYH supplied 5/8 and remained materially
wide/mark-only. Quote-condition and provider OI-as-of were unavailable across
all three chains, so all rows were correctly kept `execution_blocked`. This
was read-only; no order, modification, cancellation, or what-if request was
made. The associated collection is
`output/live_rth/collection_20261026_2226_aapl_msft_skyh.json`.

`NO_TRADE` is a final execution decision, not evidence that technical analysis
did not run. The latest AAPL technical output was Bullish/Medium and SKYH was
Neutral/Low; both were still blocked by execution/data-quality gates. SKYH's
full Module 42 forecast was available at 40.09%/Medium, but the ranking path
did not yet receive a per-ticker/expiry forecast context when this historical
artifact was captured and therefore reported forecast coverage as zero instead
of fabricating it. New ranking runs use the keyed context path described above.

A direct Live/RTH intraday probe timed out for AAPL, MSFT, and SKYH on IBKR
1-minute historical requests (including Error 162/`ushmds` farm unavailable),
and a 12-second AAPL realtime-bar probe returned zero bars. VWAP/ORB therefore
remain skipped for current-session execution; Module 24's daily/15-minute
yfinance output is diagnostic context only until a timestamped Live/RTH
intraday source is restored.

Paper evidence reconciliation is
`output/paper_rth/reconciliation_current.json`: `consistent`, 2,700 canonical
observations, 0 labels, 0 duplicate IDs, 19 inventory files, 18 canonical
source batches, one diagnostic-only source, and no mismatches. This is document
reconciliation only, not market-data quality acceptance. Its separate Live
acceptance block is now `not_accepted` despite valid Live/RTH session context:
all 16 rows are execution-blocked, quote condition and fresh OI are unverified,
and forecast volatility is not supplied to the ranking EV gate.

The strict inventory now contains 6,281 JSON files, of which 2,488 fail strict
parsing; 2,336 of 2,797 `report_*.json` files are invalid historical or test
artifacts. The new RTH SKYH report/snapshot/flow/review files are strict-valid
and contain no `NaN`/`Infinity`; the two older SKYH option snapshots and one
AAPL option-flow file generated before the writer fixes still contain `NaN`.
Those historical artifacts remain unchanged and excluded from evidence.
`OptionSnapshotStore` and `OptionFlowHistoryStore` convert non-finite values to
JSON `null` and use `allow_nan=false`; the post-fix snapshot/flow regression
set passed 19 tests.

### Implementation And Acceptance

Verification update 2026-10-27: the complete Python suite passed **544 tests**
with 6 existing dependency/framework deprecation warnings before the final
UTF-8 regression test was added; the current suite collects **545 tests**. The
new keyed forecast isolation, daily-ohlcv-to-Module-42 build, report formatter, book
coverage, and intraday/ORB regression set passed; `compileall` and
`git diff --check` also pass. The hourly session runner now decodes child
process output as UTF-8 with replacement fallback, and its focused regression
set passes 8 tests. No Gateway connection, order API, or long-running scanner
was used for this verification.

- Modules 18/23 now distinguish observed option-IV history from HV proxies;
  HV proxies cannot produce IV Rank/Percentile or dynamic historical-IV gates.
- Cross-ticker ranking, expected-value gates, Paper replay gates, VWAP/ORB
  session guards, portfolio-risk/IBKR read-only probes, and reconciliation
  auditing are implemented and regression-tested.
- Report writing is guarded by strict JSON validation. The new SKYH report and
  snapshot/flow/review artifacts are parseable; Live/RTH inputs still keep the
  final plan at `NO_TRADE` because execution quality is blocked.
- Runtime dependencies are installed in `.venv3135` (Python 3.13.5) with
  `requirements.txt` plus `requirements-dev.txt`; `.venv` is an additional
  3.13.7 verification environment. The old Python 3.9 `option` environment
  was left untouched and is not a supported launcher.
- Verification on 2026-10-26: ranking/replay/snapshot/reconciliation tests
  passed 87 tests in `.venv3135`; volatility/Greeks/EV/report/validation tests
  passed 146 tests. The post-fix SKYH capture completed 30/30 analysis steps,
  and its new artifacts passed strict parsing. The default full suite passed
  535 tests and had one environment-dependent failure because its default Paper
  port 4002 was unavailable while
  Live port 4001 was open. Re-running the full-analysis smoke explicitly with
  `IBKR_USE_PAPER=False` passed 1 test in 10m20s, reaching 30/30 steps.
  `compileall`, `git diff --check`, and `pip check` passed (only existing
  line-ending/deprecation warnings remain).
- Web UI work remains deferred by scope. Automatic order submission,
  modification, cancellation, and what-if requests remain disabled.
- No long-running scanner/daemon was started. A future long-running scan must
  be announced with mode, tickers, expiry, interval, run limit, and stop method
  before launch.

### Remaining Work In Order

1. The confirmed RTH SKYH same-contract batch is collected and archived. It is
   still diagnostic-only until the unresolved execution-quality fields are
   supplied; do not promote it to executable evidence.
2. Resolve provider `open_interest_as_of` and quote-condition/OPRA provenance,
   and exercise the new keyed forecast context in a fresh RTH batch. Exchange
   provenance is complete for this 8-contract batch. Unknown fields must remain
   unknown.
3. Restore or replace the IBKR RTH intraday-bar path and verify source,
   timestamp, and session guards before using VWAP/ORB for execution timing.
4. Exercise the new Module 42 keyed forecast path in a later Live/RTH ranking
   batch and verify the saved report shows per-key coverage without relaxing
   quote/OI/execution gates.
5. Capture a later same-contract exit, run preview-only replay, and obtain
   reviewed executable labels. The canonical Paper evidence has 0 labels, so
   empirical validation and calibration remain blocked.
6. Complete the human review for SKYH only if a current decision is desired;
   leave its review pending until the user supplies the decision. VZ is closed
   and is not a current review obligation.
7. Verify Paper held-option Greeks when a Paper option position exists, and
   separately decide whether a broker margin-delta/what-if evidence requirement
   is needed; no what-if request has been made.
8. The post-fix SKYH report, snapshot, flow, review, ranking, and collection
   artifacts are captured and strict-parse clean. Keep the existing invalid
   historical inventory unchanged.

## Historical Checkpoint 2026-10-22 (Archive/Reference Only)

The following block was authoritative only on 2026-10-22. Its Live/RTH and VZ
position statements are historical and are superseded by the 2026-10-26 block
above.

The latest Live/RTH ranking and collection are
`output/live_rth/live_20261022_rth_acceptance_followup.json` and
`output/live_rth/collection_20261022_rth_acceptance_followup.json`. IBKR Live
Gateway at `127.0.0.1:4001` (client id 1889, API server 176) reported Live/type
1 and `is_rth=true`; AAPL/MSFT x `2026-11-20`/`2026-12-18` were each fetched
once with no fetch errors. Underlying snapshots were AAPL `$344.44` and MSFT
`$533.01`. The run produced 792 candidates, 20 ranked rows, 756/792 model EV
coverage, and 20 captured observations. It remains read-only and execution-
blocked; this is diagnostic evidence, not a calibrated or performance result.
The market-data timestamp is 2026-10-21 17:16 UTC / 13:16 US Eastern.

This Live/RTH batch is not quality-accepted. Across 396 quote rows, two-sided
quotes and exchange provenance are both 396/396; IBKR model Greeks/IV cover
324/396 and local IV/Greeks fallback covers 72/396, with zero local calculation
failures. Quote-condition availability and provider `open_interest_as_of` are
both 0/396. Ranking forecast volatility is absent and ranked rows use IV
fallback volatility. The AAPL quote-condition probe reproduced IBKR Error 10189
(`AllLast` tick-by-tick unsupported), retained the reqMktData snapshot fallback,
and left condition unknown. The prior Paper RTH baseline remains
`output/paper_rth/collection_20261019_rth_followup.json`: 2,700 observations,
zero labels, and calibration disabled.

The two Live collections are merged in
`output/live_rth/collection_20261022_rth_acceptance_pair.json`: 40 observations,
zero duplicate IDs. Default one-day preview matched 0 and left all 40 unlabeled;
no labels were applied. The captures are only 15 minutes apart, so the next
qualifying RTH observation is no earlier than 2026-10-22 17:16 UTC / 13:16 US
Eastern.

The latest Live account/FX probe is
`output/live_rth/ibkr_fx_conversion_probe_20261022_acceptance_followup.json`:
15 positions, HKD base, USD/HKD 7.84683, available margin, and complete IBKR
Greeks for both held options (100% delta/gamma/vega/theta coverage); no order
was submitted. Read-only reconciliation
`output/live_rth/reconciliation_20261022_acceptance_followup.json` remains
consistent with 2,700 canonical Paper observations, zero labels, and no
mismatches. The VZ report is `NO_TRADE`/`WAIT`, `execution_ready=false`, and
`pending_review`; its sampled option chain has critical execution quality due
to 51.7% wide-spread rows. Strict Python JSON parsing passed for the new Live,
account, replay, reconciliation, and VZ artifacts.

The scan's Windows logging noise was traced to the `DataFetcher` FileHandler
using the system CP950 default for Unicode `checkmark`/warning messages. Its
encoding is now explicit UTF-8; a fresh handler smoke test passed and the
related 31-test regression subset passed. This fixes the apparent hang/noise,
not the independent market-data quality gates.

Scope is limited to US equities and US equity options in USD. FX, USD/JPY,
HKD/JPY conversion, and non-US holdings are outside the product scope. The Web
UI redesign is deferred while option calculation accuracy is being improved.

Runtime entry points: `main.py --ticker <SYMBOL> --paper` is the primary
single-ticker complete-analysis CLI. Cross-ticker option ranking uses
`scripts/run_cross_ticker_rank_scan.py`. The hourly session wrapper
`scripts/run_hourly_rth_scan_session.py` currently invokes the legacy
`scripts/run_long_call_scan.py` and its quote-replay workflow. Both scan CLIs
now resolve the next future standard monthly expiry when `--expiration` is
omitted, adjusted by the NYSE calendar on holidays. The expired 2026-07-31 and
2026-07-17 defaults were removed from both batch launchers. The scheduled
long-call batch now uses a timestamped log filename and preserves historical
logs; the current dry run resolves to `2026-11-20`. Runtime dependencies target Python 3.13.5 in
`requirements.txt`; the checked-in Python 3.9 `option` virtualenv is incomplete
and should not be used to launch the current system.

Latest full local suite: **506 passed**, 0 failed, with 5 deprecation warnings
in 19m03s, including the report blocker/calibration regressions. The focused
report-summary and reconciliation-audit set passed **41 tests** in 1.60s; both
scan CLI help commands and the long-call dry run selected `2026-11-20`.
`compileall` passed. On 2026-10-20, the focused report-summary,
reconciliation, and review-reference set passed **44 tests** in 1.74s;
`py_compile` and `git diff --check` passed (with existing LF/CRLF notices).
The reconciliation CLI default now uses the stable, non-dated
`reconciliation_current.json` path. The follow-up report/IBKR/ranking
regression set passed **103 tests** with one existing event-loop deprecation
warning. An early 2026-10-20 read-only IBKR probe could not connect to
`127.0.0.1:4002` (WinError 1225) while the Gateway listener was unavailable.
After the Gateway process was running, a direct TCP check found `4002` open
and `4001` closed; the read-only `IBKRClient` connected on `4002` with API
server version 176, synchronized the managed account, and disconnected
cleanly outside RTH with market-data type 2 (`Frozen`). No order API was
called. A 2026-10-20 rerun of the report, ranking, IBKR helper, and
quote-quality regressions passed **118 tests**, with the same single event-loop
deprecation warning. `git diff --check` passed with existing LF/CRLF notices.
The report-contradiction/calibration regression set then passed **72 tests**
with one existing event-loop deprecation warning. Synthetic VZ/AAPL report
checks confirm blocked trades are downgraded and disabled calibration fields
are removed from generated output.
The 2026-10-22 report-provenance, summary/final-plan, Paper replay/ranking, and
IBKR quote/Greek/margin focused set passed **190 tests**, with one existing
event-loop deprecation warning; `py_compile` and `git diff --check` passed. The
follow-up Live capture, quote-condition, account/FX, strict-JSON, reconciliation,
and focused regression check passed **216 tests** in 6.03s, with four existing
FastAPI deprecation warnings; no order API was called. The latest read-only
Live/RTH follow-up and account/replay regression set passed **207 tests** in
45.58s with five existing event-loop/FastAPI deprecation warnings; strict JSON
and reconciliation checks passed, and no order API was called.

The 2026-10-19 Paper Gateway smoke test connected to `127.0.0.1:4002`, reported
IBKR API server version 176 and one managed account, then disconnected. It was
outside RTH (`is_rth=false`, type 2/Frozen). API Read-Only mode rejected the
default open/completed-orders synchronization with Error 321, without any order
submission. `IBKRClient.connect()` now requests `readonly=True`; a follow-up
connected with server version 176 and no order-query errors, then disconnected
cleanly. The focused connection suite passed 11 tests.
Gateway connection compatibility is verified; RTH market-data acceptance
was separately exercised by the 2026-10-19 collection below, but its ranking
inputs fail quality gates.

The connection failure was a Paper/Live port mismatch rather than an RTH
restriction: the running Gateway was in Paper mode and listened on `4002`,
while the local `.env` did not define `IBKR_USE_PAPER` and the old default
selected Live port `4001`. The local configuration now explicitly selects
Paper (`IBKR_USE_PAPER=True`), the code default is also Paper when no mode is
configured, and Live remains opt-in through `IBKR_USE_PAPER=False` or `--live`.
Socket-level failures now report any alternate standard API listener without
switching modes automatically.
The final Paper-only data smoke test also returned an available AAPL stock
snapshot and 23 option expirations, with four positions synchronized. The
snapshot was outside RTH/Frozen and has local-capture-time provenance only; it
is not counted as live quote or RTH acceptance evidence. No order was submitted
or modified.

The subsequent Live Gateway smoke test (2026-10-20 09:17 UTC) explicitly used
`127.0.0.1:4001`, `mode=live`, and `readonly=True`. TCP/API handshake succeeded
with server version 176; one managed account synchronized 14 positions,
including one VZ option. AAPL returned an IBKR last of `339.80`, and 23 option expirations
were returned. The capture was outside RTH with market-data type 2 (`Frozen`),
so it confirms the Live socket/account/data path but is not RTH acceptance
evidence. It disconnected cleanly; no order submission, modification,
cancellation, or what-if request occurred. The local `.env` remains explicitly
Paper; `main.py --live` or the ranking runner's `--live` flag is required for a
Live report, while `--paper` selects the Paper Gateway.

Live and Paper share the same read-only analysis and report calculations. The
observable report differences are the selected account's portfolio, balance,
margin and permission context plus market-data entitlement and session state.
Quotes, Greeks, IV and option chains can match when entitlements and capture
time match, but they can also differ because of delayed or frozen data,
account permissions, snapshot timing and liquidity. Every report must retain
mode, account, market-data type and RTH status; Paper is not Live execution
evidence, and a Frozen/Delayed capture is not a live quote.

The 2026-10-19 report-integrity audit found a real provenance mismatch in the
latest AAPL artifact: a `yfinance` option chain was recorded with 100% IBKR
model-IV coverage, and Module 15 retained a pre-repricing volatility parameter
different from the ATM-IV input used for its repriced output. The report path
now carries chain/IV source and estimated bid/ask metadata, excludes fallback or
non-IBKR fields from IBKR coverage, treats estimated quotes as non-executable,
preserves zero calendar DTE, and warns on unsynchronized Module 15 inputs. The
stored artifact therefore remains `WARN`/diagnostic-only; this change does not
turn stale or fallback data into live evidence.
The same audit also found
`output/AAPL/json/report_AAPL_20261019_231947.json` truncated at the unfinished
`discrete_dividends` field and invalid as JSON. The cause is unknown. Report JSON
is now written to a same-directory temporary file, strictly parsed (rejecting
`NaN`/`Infinity`), and atomically published. A regression verifies a failed write preserves the previous valid
artifact and removes the temporary file; this guard does not repair or explain
the already malformed report. A recursive inventory check
found 2,336 strict-JSON-invalid files among 2,781 `report_*.json` outputs:
1,810 are under `output/test` and 526 are in ticker output folders. The latest invalid files
are dated 2026-10-19, before this guard; historical outputs were left untouched.
The count is an archive inventory, not a failure rate for reports generated by
the guarded writer.

The 2026-10-20 contradiction audit found two historical VZ reports where
`TRADE` coexisted with `final_trade_plan.execution_ready=false` and timing or
portfolio blockers, plus 29 historical reports that still carry calibrated
probability fields. The latest VZ artifact is one of those pre-fix reports;
historical outputs were not rewritten. New report generation now arbitrates
the final plan before publishing the summary, forces `NO_TRADE` when a timing,
risk, review, or execution blocker remains, and keeps plan status synchronized
with the top-level recommendation. Runtime calibration is explicitly disabled
until the documented labeled-sample validation gate is approved; stale or
fallback calibration fields are cleared from JSON and text output. `live_ready`
is displayed as Module 22 ranking mode and is not treated as final execution
readiness.

Live account and report checks completed on 2026-10-21/22:

- Live read-only account synchronization returned 15 positions, including the
  held VZ `2026-10-30 45C` and short SKUU `2026-11-20 20C`. IBKR model Greeks
  for both option positions were complete (delta/gamma/vega/theta coverage
  100%, source `ibkr_snapshot`). The account margin snapshot was available in
  HKD; the USD-only option-risk scope has zero out-of-scope currencies. No
  order, cancellation, modification, or what-if request was made.
- The isolated Live VZ report is
  `output/VZ/json/report_VZ_20261022_000801.json` with review record
  `output/VZ/reviews/review_VZ_20261022_000801.json`. Strict JSON parsing passes.
  It is `NO_TRADE`, `WAIT`, `execution_ready=false`, `pending_review`, and
  calibration `disabled`. The option chain has 100% IBKR model Greek/IV
  coverage, but 31/60 wide-spread rows and 9/60 mark-only rows make execution
  quality `critical`; OI as-of is 0/60, quote-condition availability is 0/60,
  and `candidate_greeks_incomplete` remains a portfolio warning. The report
  contains nested quote/account provenance; the report writer now also persists
  report-level mode/account/market-data/RTH provenance for future reports. The
  current artifact predates that writer guard.
- Provider limitations remain explicit: Finviz was blocked after bounded retry,
  the direct FRED endpoint failed and the report used the local-cache fallback
  (5.09%), Alpha Vantage company-overview is a premium endpoint, and Finnhub
  returned 403 for one candle request. These are ancillary-provider limits;
  they do not upgrade IBKR option data to executable evidence.

Completed or verified in the latest work:

- American-CRR fallback IV/Greek plumbing, 252-day theta, 1-vol-point vega,
  source/timestamp provenance, USD-only option-risk scope, EV input gates, and
  broker contract identity persistence are implemented and regression-tested.
- The latest Live/RTH batch is recorded above. Underlying price quality is
  available, but quote/OI/exchange/forecast-volatility gates remain open.
- The canonical Paper merge remains
  `output/paper_rth/collection_20261019_all_replay_merged.json`: **2700 unique
  observations**, 0 duplicate analysis IDs, 0 labels, and 18 canonical source
  batches. The inventory has 19 collected files; the standalone
  `collection_20261014_rth_accuracy_audit.json` remains diagnostic-only and is
  not merged. The descriptive report is
  `output/paper_rth/empirical_20261019_all_replay.json` / `.md`: 2700
  observations, 0 labeled samples, `insufficient_labeled_samples`, and
  `not_calibrated`.
- Preview-only replay is
  `output/paper_rth/label_preview_20261019_all_replay.json`. The copy-only dry
  run reports 28 preview matches and leaves 2672 observations unlabeled; no
  labels were applied to the canonical merge. Skip diagnostics are 2234 entry
  quote blockers, 10 exit quote blockers, and 428 missing later exits. The 28
  matches use older 2026-10-05 to 2026-10-13/14 and 2026-10-13 to 2026-10-14
  pairs; none uses the 2026-10-19 batch as an executable exit. These are
  workflow diagnostics, not win-rate or profitability results.
- The latest two-expiry surface artifact is
  `output/paper_rth/term_structure_surface_quality_20261015.json`. AAPL and
  MSFT fit surfaces, but quote conditions and provider OI as-of timestamps are
  unavailable and ranking has no forecast-volatility source. A surface fit or
  `iv_fallback` is not forecast-volatility evidence.
- The latest Paper account artifact still has zero option positions, so Paper
  held-option Greek coverage remains unverified. Live held-option Greek
  coverage is now verified separately as described above.
- The prior 2026-10-16 VZ report remains historical. The current VZ review is
  `pending_review` with no reviewer or approved terms; user-supplied cost basis
  and held-position assumptions remain non-authoritative until matched to the
  Live contract identity.

Current acceptance status:

- Report formula/provenance path: regression-tested and guarded. This is not a
  claim that every possible market-data or model defect is impossible. The
  latest parseable AAPL report still has `WARN` conditions because it is a
  premarket/yfinance fallback snapshot with estimated quotes and no authoritative
  IBKR model coverage. Only a new Live/RTH IBKR capture can clear that input
  gate.

- `output/paper_rth/reconciliation_current.json` is the latest
  read-only audit. After the current document update it reports `consistent`:
  2700 observations, 0 labels, 0 duplicates, no unmerged sources, 19 inventory
  files (18 canonical plus one diagnostic audit), and no mismatches. A
  consistent artifact count is not a market-data quality acceptance.
- The 2026-10-22 Live/RTH same-contract batch has valid underlying prices and
  complete exchange provenance in this capture, but it is not yet a qualifying
  replay exit because quote conditions, OI as-of, fallback reliability, and
  forecast-volatility gates are incomplete. Keep it diagnostic-only.
- OI / OPRA quote-condition quality remains unresolved: OI values exist, but
  `open_interest_as_of` is unavailable and freshness is `unknown`; tested IBKR
  `reqMktData` did not provide a usable quote condition.
- Live held-option Greeks are verified for two option positions; Paper held-option
  Greeks remain unverified because the Paper account has none. Surface/term-
  structure validation is partial because ranking forecast volatility is absent.
  Human manual review remains pending.

Phase implementation versus acceptance:

- **Phases 0-4:** Implemented for audited calculation paths. Model probabilities
  remain distinct from empirical outcomes; calibration is intentionally off.
- **Phase 5:** Timing and lifecycle fields are integrated into diagnostics,
  reports, final plans, and Paper snapshots. Multi-session trigger/exit evidence
  is still pending.
- **Phase 6:** Read-only portfolio risk, broker margin context, and Live held-
  option Greeks are verified. Paper held-option coverage remains unverified;
  currency risk is limited to USD by scope.
- **Phase 7:** Cross-ticker ranking and one-fetch-per-expiry collection are
  implemented and exercised during Live RTH. The 2026-10-22 batch is
  diagnostic-only because quote/OI/forecast-volatility gates remain open.
- **Phase 8:** Review persistence, API/UI, decision history, and final-plan
  synchronization are implemented and tested. The VZ human review is pending.
- **Phase 9:** Paper collection, merge, quote-replay preview, and descriptive
  reporting are implemented. The canonical evidence has 0 labels, so empirical
  validation and calibration readiness remain blocked.
- **Post-Phase 9:** American-CRR fallback and provenance/execution gates are
  implemented. Provider OI as-of and OPRA condition data remain unavailable;
  ranking forecast volatility is not supplied.

Core analysis, ranking, review, Paper collection, and reporting paths are
implemented, while operational acceptance remains open on later same-contract
market evidence, human review, and provider/account evidence. The prior
percentage estimates had no defined weighting method and are not used as
completion criteria. Calibration, win-rate claims, and automatic order
submission remain disabled until reviewed, executable outcome labels satisfy
the validation gate.

Remaining work, in order:

1. On or after 2026-10-22 17:16 UTC / 13:16 US Eastern, during US RTH and at
   least one elapsed day after the latest capture, repeat an AAPL/MSFT quality
   capture and confirm current-price source, quote-condition availability, OI
   as-of status, exchange provenance, and fallback counts remain explicit.
2. Collect a later same-contract batch only after quote and underlying quality
   gates pass; then run preview-only replay and inspect every skip reason.
3. Validate every new report and collection artifact with strict JSON parsing;
   retain the historical invalid-output inventory as-is and do not consume it.
4. Determine whether IBKR or another entitled feed can supply provider OI as-of
   and OPRA quote-condition provenance. Keep unknown fields unknown if not.
5. Keep ranking forecast volatility separate from IV fallback and do not enable
   EV/calibration claims until its provenance and labeled validation pass.
6. Complete one human VZ review and verify persisted report/final-plan
   synchronization. Do not apply labels without explicit reviewed approval.
7. Keep automatic order submission disabled. A broker margin-delta test is a
   separate, explicitly approved read-only experiment and is not required for
   the current diagnostic run.

No FX conversion path, USD/JPY comparison, automatic order submission, or Web
UI redesign is a current acceptance requirement.

Acceptance timing: the next one-day replay observation cannot be captured
before 2026-10-22 17:16 UTC / 13:16 US Eastern and must still be during US RTH.
After that session is available, collection, preview, and reconciliation should
take roughly 10-20 minutes. This is only the next operational checkpoint, not a
full acceptance ETA. Provider OI-as-of/OPRA access and a ranker forecast-
volatility source remain unresolved, the VZ review requires a human decision,
and empirical/calibration acceptance needs enough reviewed executable outcomes
across sessions. There is no defensible full-completion date yet.

## Execution Plan And Product Boundary

Original phase definitions follow. Dated sections later in this document are
archive/reference checkpoints; update this current block on every work session.

### Product Boundary

This project is a US equity options analysis and manual-review system connected to IBKR.

- Paper mode is for testing and validation.
- Live mode reads real account and market data but does not place orders.
- Every recommendation remains `pending_review` until a human approves it.
- The two primary workflows are:
  1. User-specified ticker, expiration, strike, option type, and premium analysis.
  2. External stock screening followed by IBKR option-chain expiry and strike ranking.
- Core single-leg strategies are Long Call, Long Put, Short Call, and Short Put.
- Book knowledge is transferred through explicit rule metadata and implementation guidance. Runtime analysis must use code and market data, not load book text.

## Non-Negotiable Data Rule

Within one analysis run, a data key may be fetched from an external provider at most once unless an explicit refresh reason is recorded.

Calculation modules must consume the shared analysis data context. They must not independently call IBKR, Yahoo, Finviz, Finnhub, Alpha Vantage, or other external providers for data already present in the context.

Every fetched item must retain:

- logical key and request parameters
- source and fallback path
- fetched timestamp
- market-data type and RTH/session status when applicable
- fetch count and cache-hit count
- explicit refresh reason when a second fetch is necessary

## Work Order

### Phase 0: Freeze Product Definitions

- Define ITM, touch, and profit probability separately.
- Define entry/exit price basis, holding horizon, fees, slippage, assignment treatment, and expiry versus mark-to-market outcomes.
- Define manual-review states and the meaning of Paper versus Live.

### Phase 1: Shared Data Context And Fetch Governance

- Build or extend a per-analysis `AnalysisDataContext` / fetch ledger.
- Reuse stock info, historical data, intraday bars, expirations, risk-free rate, dividend data, event data, portfolio positions, and option chains by stable keys.
- Pass shared payloads into modules and prevent hidden provider calls.
- Record fetch statistics in reports and snapshots.
- Preserve isolated copies so modules cannot mutate shared data.

### Phase 2: Data-Flow Audit And Tests

- Inventory all external data call sites.
- Add spy/mock tests proving one fetch per logical key per run.
- Verify Module 21, VWAP, and ORB reuse historical/intraday data.
- Verify Module 27 fetches each required expiry once and reuses it.
- Verify Module 39 reuses the held contract and refreshes only when quote quality requires it.
- Verify fallback and refresh behavior is explicit.

Audit checkpoint 2026-09-09:

- Shared runtime caching is active for stock info, option chains, historical data, expirations, risk-free rate, daily/intraday candles, and IBKR intraday bars.
- The Phase 8 direct IBKR intraday-bars call was routed through `DataFetcher.get_intraday_bars_cached()` so later consumers can observe cache/fetch provenance.
- Historical requests with different period/interval parameters remain separate logical keys until a range-aware superset cache is designed; this avoids returning an insufficiently long series.
- Module 27 now keeps a per-analysis option-chain context keyed by expiry. The initial expiry chain is reused, and each additional expiry is fetched at most once before being passed to all four strategy comparisons and downstream refreshes.
- Module 39 exact held-contract refreshes are now scoped to the analysis run, cached by ticker/expiry/strike/type, and logged with refresh reason `position_chain_quote_incomplete`.
- Module 21 consumes the prepared historical dataframe directly; VWAP and ORB consume the single cached IBKR intraday-bars payload. Added regression coverage for the intraday logical key (one provider fetch, subsequent cache hits).
- Final call-site audit covered the complete-analysis paths for EPS, dividends, dividend yield, discrete dividends, dividend calendar, earnings calendar, ATM option selection, historical IV, option expirations, option chains, and IBKR exact-contract refresh. EPS/dividend helpers were updated to reuse the shared yfinance ticker/payload cache, so `info` and `dividends` are each provider-read once per ticker within an analysis run.
- Additional audit of Modules 15/16/39 found no duplicate same-key calls in the complete-analysis path: theoretical pricing and Greeks receive the shared price/IV/rate inputs, while Call and Put remain separate logical keys. Module 39 is the only intentional exact-contract refresh and is now cached and reason-logged.
- Dividend yield, discrete-dividend schedules, and historical-IV series now use per-analysis runtime caches keyed by ticker (and requested IV history length), preserving existing IBKR/Yahoo fallback order. Regression coverage confirms one fetch per key.
- Focused verification: 46 existing tests passed, plus the shared-input fetch-once regression test.
- Module 27/data-flow regression verification: 33 focused tests passed (including expiry comparison and provider-governance suites).
- Updated Phase 2 regression verification: 36 focused tests passed, including the yfinance payload reuse spy test; `py_compile` and `git diff --check` also pass.
- Phase 2 checkpoint: **complete for the audited complete-analysis provider paths**. The next authorized work item is Phase 3 Unified Contract Evaluator.

### Phase 3: Unified Contract Evaluator

- Normalize Long Call, Long Put, Short Call, and Short Put inputs and outputs.
- Calculate breakeven, max profit/loss, payoff, mark-to-market P/L, Greeks, IV sensitivity, spread cost, liquidity, and data quality.

Phase 3 implementation checkpoint 2026-09-10:

- Added `calculation_layer/unified_contract_evaluator.py` with a normalized `ContractInput` contract and deterministic evaluator for all four single-leg strategies.
- Integrated the evaluator into quote-based pipeline diagnostics; all four single-leg outputs now share the same contract fields and side-adjusted Greeks.
- Added focused regression coverage for payoff direction, breakeven, max-profit/loss totals, MTM, IV sensitivity, spread cost, data quality, and invalid inputs.
- Focused verification: 18 tests passed across the unified evaluator and pipeline diagnostics; module compilation passed.

### Phase 4: Probability, Scenario, And P/L Engine

- Separate model, historical, and scenario probabilities.
- Report probability ITM, probability of touch, probability of profit/loss, expected value, median P/L, and tail outcomes.
- Model time decay and IV changes at multiple holding horizons.

Phase 4 implementation checkpoint 2026-09-14:

- Existing ExpectedValueEngine now reports probability of touch separately from finishing ITM/profit probability.
- Outputs identify model/scenario probability sources and reserve a historical source field until empirical snapshots are collected.
- Focused verification: 9 tests passed; module compilation and diff checks passed.
- Added optional multi-horizon outputs for expected value, profit/touch probability, and median payoff through expiration.

### Phase 5: Entry And Exit Timing

- Add IV rank/percentile, IV versus realized volatility, spread quality, trend confirmation, event timing, expected-move versus breakeven, entry triggers, wait conditions, stops, targets, theta exits, IV-crush exits, and roll conditions.

### Phase 6: Portfolio Risk

- Read Paper/Live positions without placing orders.
- Report delta, gamma, vega, theta, concentration, assignment capital, margin estimate, and post-trade portfolio impact.

### Phase 7: Four-Strategy Cross-Ticker Scanner

- Screen candidates with external APIs.
- Fetch each required IBKR expiry chain once.
- Rank all four strategies across tickers, expiries, strikes, expected value, timing, liquidity, and data quality.

### Phase 8: Manual Review And Audit Workflow

- Store original recommendation, reviewer decision, modifications, entry price, quantity, stop, target, notes, and timestamps.
- Preserve model output separately from human-approved terms.

### Phase 9: Paper RTH Collection And Empirical Validation

- Collect repeated live Paper snapshots, quote replay, Paper fills, timing outcomes, and exits.
- Only then calibrate probability and evaluate strategy improvement.

## Post-Phase 9 IBKR/OPRA Data Quality Work Order

System rule: IBKR API data is always the primary source. Self-calculated IV/Greeks are fallback values only when the corresponding IBKR field is missing, and provenance must be retained.

After Phase 9, address: OPRA quote-condition and exchange provenance, open-interest freshness, IBKR-vs-self-calculated Greek labeling, American-option model coverage, execution quote gates, quote-condition quality gates, IV surface/term-structure reliability, and IBKR margin API integration.

## Historical Checkpoints (Archive/Reference Only)

The following dated notes preserve the work history. They do not override the
current status at the top of this document.

## Remaining Backlog Status 2026-09-14

Progress update 2026-09-15:

- Phase 5 timing gates are integrated into quote-based diagnostics, report summaries, final trade plans, and Paper snapshots. Inputs include expiry distance, expected move versus breakeven, IV rank, event/IV-crush risk, spread, and theta.
- Phase 6 portfolio risk is integrated into complete analysis after IBKR synchronization. Existing Paper positions and the highest-ranked candidate are evaluated read-only; delta, Greeks impact, assignment capital, estimated margin, concentration, and configured risk breaches flow into final trade-plan execution gating.
- Phase 7 scanner foundation now provides single-fetch-per-ticker/expiry snapshot collection, four-strategy candidate flattening, provider-agnostic ranking, and per-ticker/expiry summaries. End-to-end external stock screening remains pending.
- Phase 7 screening adapter is now available through `normalize_screening_results` and `screen_and_rank`, preserving source and raw screening rows before the read-only ranking workflow.
- Phase 8 review records now support ticker-scoped JSON persistence and reload while keeping original recommendations separate from approved terms.
- Phase 9 now includes deterministic RTH scheduling, persisted/labeled Paper snapshots, and labeled-dataset extraction for empirical validation; scheduled production orchestration and calibration remain.

End-of-day checkpoint 2026-09-15: Phase 5-6 integrations, Phase 7 screening/ranking foundation, Phase 8 JSON review persistence, and Phase 9 Paper RTH scheduling/data contracts are implemented and regression-tested. Next authorized work is production-safe Paper runner integration, multi-day batch/outcome tests, empirical validation reporting, and controlled Paper scanner execution. Automatic order submission remains disabled. Calibration work may proceed only with explicit before/after comparison and validation evidence. Win-rate output is permitted only as a clearly labeled predicted/estimated probability with source, horizon, sample size, and uncertainty; it is not a guarantee.
- Focused regression verification after these integrations: 81 tests passed; compilation and diff checks passed.

- Phase 5: partial; timing gate exists, full main-flow/report integration remains.
- Phase 6: partial; read-only aggregation exists, live IBKR option Greeks and margin API integration remain.
- Phase 7: partial; provider-agnostic ranking exists, end-to-end screening and expiry-chain workflow remain.
- Phase 8: partial; immutable audit record exists, persistence and Web UI workflow remain.
- Phase 9: partial; Paper snapshot and connection smoke test exist, scheduled RTH collection and outcome labels remain.
- Overall implementation estimate: approximately 60%; no automatic order submission is enabled.

## Paper/OPRA Findings 2026-09-14

- AAPL Paper RTH connection succeeded on `127.0.0.1:4002` with live market-data type and RTH active.
- IBKR returned 25 expirations; the selected near-term expiry returned 47 calls and 47 puts.
- The lightweight `get_option_chain()` path returns metadata and can lack executable quotes; quality gating correctly marks those rows degraded.
- The existing `get_option_chain_snapshot()` streaming path refreshes quotes and captures bid/ask, last/mark, volume, OI, IV, and Greeks.
- Next action: route strategy ranking through the refreshed snapshot path, then run an AAPL 90-day end-to-end ranking test.

## Change Discipline

- Do not tune recommendation scores before Phase 1 and Phase 2 pass.
- Do not claim empirical win-rate improvement from underlying-only labels.
- Do not add a module that performs hidden external fetches.
- Any refresh must include a reason in the fetch ledger and report.

Progress checkpoint 2026-09-16: Paper RTH daily batch persistence, cross-day merge with duplicate analysis_id detection, and empirical JSON/Markdown reporting are implemented. Hourly runner accepts --collection-batch. Calibration remains blocked until readiness criteria are met.

End-of-day checkpoint 2026-09-16: Phase 8 now includes report review references, pending-record creation in all primary analysis report paths, immutable decision persistence, and Web UI review endpoints. Phase 9 includes daily batch persistence, cross-day deduplication, and empirical report output. Overall implementation estimate is approximately 86%. Next authorized work is the Web UI review panel, controlled Paper RTH scanner validation, and approved-review integration into final trade-plan display. Automatic order submission remains disabled.

Checkpoint 2026-09-17: Added the Web UI manual-review panel consuming `GET/POST /api/review`. The panel loads a persisted review record, displays original recommendations and approved terms, and submits approved, modified, or rejected decisions with reviewer attribution. Focused Phase 7-9 and review verification passed (32 tests); Python compilation and `git diff --check` passed. Remaining authorized work is controlled Paper RTH scanner validation and connecting approved review records to final trade-plan display/persistence. OPRA quote-condition/exchange provenance and IBKR margin API remain post-validation work. Automatic order submission remains disabled.

Scanner checkpoint 2026-09-17: Cross-ticker ranking now preserves `data_source`, market-data type, and option-chain quality from the normalized chain. It accepts both list and DataFrame payloads returned by the DataFetcher; the DataFetcher IBKR path uses `get_option_chain_snapshot()`. A controlled runner dry-run generated a Paper/IBKR command and session JSON with no order events. 23 focused scanner/review/Paper tests passed. A live Paper RTH evidence run still requires an available IBKR Gateway and RTH market data.

IBKR snapshot validation 2026-09-17: Connected to Paper Gateway `127.0.0.1:4002` and fetched AAPL `2026-11-20` through `get_option_chain_snapshot()` using client id 17. Returned 34 calls and 34 puts; IBKR snapshot provenance was present; model Greeks and IV coverage were 94.12% (64/68), with 64 two-sided quotes and no wide-spread rows. The session was outside RTH with market-data type 2 (frozen) and zero liquidity ticks, so execution quality remained degraded as designed. No order API was called.

RTH scanner validation 2026-09-17: During market hours, Paper Gateway connection client id 18 reported RTH `True` and market-data type 1. AAPL `2026-11-20` refreshed snapshot produced 68 calls and puts, 100% model Greeks/IV coverage, 68 two-sided quotes, 68 liquidity ticks, and 3 wide-spread rows. The cross-ticker four-strategy ranking produced 136 candidates and returned 8 ranked rows, all retaining IBKR snapshot provenance. No order API was called.

Multi-ticker RTH validation 2026-09-17: A Paper client id 19 fetched AAPL and MSFT `2026-11-20` once each and ranked both through the four-strategy layer. The workflow produced 724 candidates and 12 ranked rows, all with IBKR snapshot provenance. AAPL Greeks/IV coverage was 100% with 168 liquidity ticks; MSFT coverage was 83.51% with 165 liquidity ticks and 57 wide-spread rows. Underlying stock-price snapshots returned `None`, so no center-strike filter was applied; this run validates fetch/ranking governance and must not be treated as executable trade evidence.

Checkpoint 2026-09-22: Approved-review integration is complete for final trade-plan reporting. Report generation now carries the review reference into summary construction; approved and modified terms are applied to `final_trade_plan`, while rejected decisions force `WAIT` and retain a review blocker. Reviewer and applied-field provenance are preserved. Focused review/final-plan verification: 14 tests passed. The controlled RTH scanner validation and multi-ticker governance evidence remain valid; no order API is called.

Next authorized work is OPRA quote-condition/exchange provenance and IBKR margin API integration, followed by evidence-driven execution-gate tests. Probability calibration and automatic order submission remain disabled.

Checkpoint 2026-09-22 continuation: Option snapshots now preserve bid/ask/last exchange provenance and quote-condition metadata through normalization and quote-quality assessment. Read-only `IBKRClient.get_margin_snapshot()` captures account-summary margin fields with source/currency metadata and is attached to portfolio-risk output when available. Focused verification: 16 tests passed plus compilation. Remaining work is broader live Paper evidence and execution-gate coverage for missing/non-firm quote conditions.

Execution-gate continuation: contracts with missing exchange provenance or non-executable quote conditions are now blocked by quote-based payoff diagnostics. Focused verification: 17 tests passed.

Progress assessment 2026-09-22: Based on implemented code and regression evidence, weighted implementation is approximately **82%**. Phases 0-4 are complete for audited paths (Phase 4 remains uncalibrated); Phase 5 is approximately 90%, Phase 6 85%, Phase 7 85%, Phase 8 95%, Phase 9 75%, and post-Phase 9 data-quality work 45%. Remaining work is live multi-day Paper evidence, actual IBKR margin/provenance coverage validation, broader OPRA condition mapping, and calibration readiness reporting.

Continuation checkpoint: IBKR margin snapshots are now preserved in final trade plans and Paper option snapshots, with an explicit warning when unavailable. Focused final-plan/provenance verification is next.

Paper validation continuation 2026-09-22: Paper snapshot outcomes now retain strategy, entry/exit price basis, holding horizon, fees, slippage, gross P/L availability, and net P/L labels. Empirical summaries report horizon and cost coverage without enabling calibration. Focused Paper scheduler/collector verification: 14 tests passed.

Live Paper evidence 2026-09-22: Connected to `127.0.0.1:4002` with client id 27 in Paper mode, RTH active and market-data type 1. Read-only account summary returned AvailableFunds, BuyingPower, ExcessLiquidity, InitMarginReq, MaintMarginReq, and NetLiquidation in HKD. AAPL `2026-11-20` snapshot returned 84 calls and 84 puts; model Greeks/IV coverage was 86.31%, two-sided quotes 144/168, wide spreads 33, and liquidity ticks 146. Exchange provenance was present on sampled rows; quote-condition fields were absent, so condition-level execution evidence remains pending. No order API was called.

Quote-condition diagnosis 2026-09-22: `ib_insync.Ticker` for `reqMktData` exposes bid/ask/last exchange but no OPRA quote-condition attributes (`tickAttribBidAsk`/`tickAttribLast` are not Ticker fields). The empty condition is therefore an upstream API/data-surface limitation, not a field-name mapping bug. Snapshots now record `quote_condition_available=False` and `quote_condition_source=not_available_from_reqMktData`; non-executable conditions remain blockable when a future tick source supplies them.

Engineering continuation 2026-09-22: Fixed `get_option_quote_conditions()` to call IBKR tick-by-tick adapters with explicit keywords, preserving `specialConditions` and exchange provenance across ib_insync and lightweight test/gateway adapters. Quote-quality assessment now handles condition lists and common non-firm/indicative synonyms, and reports malformed quote/OI ages instead of raising. The CRR American pricer now validates finite inputs, option type, positive stock/strike/volatility, discrete-dividend PV, and risk-neutral probability bounds before building the tree. Focused IBKR/quality/evaluator/portfolio/Paper/volatility verification: **84 passed**; CRR preservation verification: **12 passed**; compilation passed. Full 357-test collection was confirmed; the unbounded full run was stopped after reaching 20% because several slow integration/property groups require extended runtime. No order API was called.

Phase 5 continuation 2026-09-22: Expanded the deterministic timing contract with IV rank/percentile, implied-versus-realized volatility ratio, trend confirmation, explicit entry-trigger status, stop/target fields, theta and IV-crush exit rules, and short-premium roll-review conditions. Quote diagnostics now pass available contract Greeks into the evaluator, so theta-based rules use the actual normalized inputs. Focused timing/diagnostics/report verification: **26 passed**. Phase 5 implementation is **100% complete**; remaining work is operational validation of richer trend/trigger fields over Paper RTH observations.

Phase 5 live-flow continuation 2026-09-22: After Module 24 and Phase 8 ORB complete, the main analysis flow now enriches quote-based payoff timing from the final technical direction/confidence, ORB high/low/target/stop levels, Module 18 realized volatility, and Module 47 event/crush context. The enriched timing is reattached to strategy recommendations before snapshot and report persistence, with no additional provider fetch or repricing. Focused verification: **34 passed**; compilation and diff checks passed. Remaining Phase 5 work is Paper RTH evidence across multiple sessions and validation of trigger/exit outcomes.

Phase 5 Paper evidence contract 2026-09-22: Paper snapshots now preserve the full `entry_exit_timing` payload, including trigger state, exit rules, and roll conditions. Labeled datasets retain this immutable timing context, and descriptive empirical summaries report timing observation count, ready/wait counts, trigger coverage, and roll-rule coverage without making performance or calibration claims. Paper/timing/pipeline verification: **32 passed**. Phase 5 implementation is complete; operational validation remains dependent on multi-session Paper RTH observations and labeled trigger/exit outcomes.

Phase 6 continuation 2026-09-22: IBKR position normalization now preserves contract identity, option type/strike/expiry, market price/cost, and any model or position Greeks exposed by the API. Portfolio concentration now includes a candidate notional when supplied and reports before/after notional totals, while remaining read-only. Portfolio/margin/final-plan verification: **15 passed**; compilation and diff checks passed. Remaining Phase 6 work is live validation of position Greek availability and replacement of the conservative estimated margin fallback with broker margin deltas when reliable account data is present.

Phase 6 margin enrichment 2026-09-22: Broker account-summary values are now applied to both initial and post-candidate portfolio risk. Output preserves AvailableFunds/ExcessLiquidity/BuyingPower/InitMarginReq context, calculates read-only margin headroom before/after the conservative candidate estimate, and adds `margin_headroom_limit` when the estimate exceeds available headroom. Missing broker values produce an explicit warning and do not fabricate a margin result. Portfolio/margin/final-plan verification: **17 passed**.

Phase 6 Greek coverage continuation 2026-09-23: Portfolio risk now distinguishes option positions from stock positions and reports per-Greek availability percentages for delta/gamma/vega/theta. Missing option Greeks and incomplete candidate Greeks are explicit risk warnings instead of silently behaving as zero exposure. Portfolio/margin/final-plan verification: **18 passed**; compilation and diff checks passed. Remaining Phase 6 work is live Paper evidence for position Greek coverage and broker-provided margin deltas.

Live Paper Phase 6 evidence 2026-09-23: Read-only connection to `127.0.0.1:4002` with client id 92 succeeded. RTH was `True`, market-data type was `1`, four IBKR positions were returned, and the corrected `secType` mapping classified all four stock positions as non-options. Option position count was 0 with no false Greek-missing warning; account-summary margin was available in HKD and margin headroom status was `within_limits`. No order API was called. The evidence exposed and fixed the prior Stock `right='0'`/strike-shape misclassification.

Post-fix verification: **19 portfolio/margin/final-plan tests passed**; compilation and diff checks passed.

Phase 6 portfolio market-value continuation 2026-09-23: IBKR position normalization now merges `ib.positions()` quantity/cost with matching `ib.portfolio()` market value/market price by `conId`. A second read-only Paper validation (client id 93) returned four stock positions with total notional about HKD 2.926M and zero option positions; concentration inputs are no longer silently zero when `positions()` omits market value. Focused portfolio/margin/final-plan/pipeline verification: **34 passed**; compilation and diff checks passed. No order API was called.

Phase 7 scanner governance continuation 2026-09-23: Cross-ticker expiry collection now canonicalizes `YYYY-MM-DD`, `YYYY/MM/DD`, and `YYYYMMDD` to one logical key, records per-key fetch errors and requested counts, and preserves diagnostic rows when quote warnings indicate missing exchange provenance or non-executable conditions. Such rows are marked `ranking_eligibility=diagnostic_only` for manual review. Scanner/session verification: **14 passed**; compilation and diff checks passed.

Updated remaining risks: live multi-day Paper evidence, broader OPRA condition coverage (the `reqMktData` surface still does not expose conditions), margin-field coverage across account currencies, and calibration readiness. Automatic order submission and probability calibration remain disabled.

Phase 7 main-flow continuation 2026-09-23: `ScannerService.run_cross_ticker_rank_scan()` now provides the controlled read-only integration point for Finviz screening plus IBKR-first cross-ticker ranking. Raw screening rows and source are retained, explicit expirations are required, partial ticker/expiry failures remain auditable, and output is marked `execution_blocked` with `diagnostic_review_only` governance. Scanner workflow and ranker verification: **13 passed**; no order API is reachable from this path.

Phase 7 controlled runner continuation 2026-09-23: Added `scripts/run_cross_ticker_rank_scan.py` for Paper-default, read-only execution with explicit expiry arguments, optional screening JSON, dry-run support, and JSON/Markdown audit output. The runner creates only a `DataFetcher`/IBKR read path and disconnects after ranking; order submission is disabled by contract. Runner/workflow/ranker verification: **15 passed**; live Paper RTH execution remains pending operational validation.

Phase 7 IBKR runner diagnosis 2026-09-23: A Paper Gateway connection was established with RTH active and market-data type 1, but the stock-price helper produced IBKR Error 321 because the adapter combined generic ticks with snapshot mode. This triggered an unwanted basic-info fallback during the first live attempt. The ranker now supplies explicit `stock_info`/current-price context to prevent hidden external refreshes; missing underlying price remains a visible quality limitation. The interrupted attempt produced no ranking evidence and submitted no orders. Focused regression remains **15 passed**.

IBKR stock-price fix 2026-09-23: `IBKRClient.get_stock_price()` now requests stock snapshots with an empty generic-tick list, removing the Error 321 request incompatibility. Cross-ticker collection passes explicit stock-info context even when the underlying price is unavailable, preventing hidden external basic-info calls. IBKR helper plus Phase 7 runner/workflow/ranker verification: **23 passed**; compilation and diff checks passed. No order API was called.

Live Paper Phase 7 runner evidence 2026-09-23: The controlled runner connected to `127.0.0.1:4002` (client id 1840), confirmed RTH and market-data type 1, fetched AAPL `2026-11-20` once through the IBKR snapshot path, and produced 34 calls/34 puts, 136 flattened candidates, and 3 ranked rows. Ranked rows retained `ibkr_snapshot` provenance with zero fetch errors. The saved artifact remains `execution_blocked=true` and manual-review only; no order API was called.

Runner audit continuation 2026-09-23: Ranking JSON/Markdown artifacts now include IBKR host/port/client id, market-data context, and underlying-price inputs in addition to screening, expiry-fetch, and quote provenance.

Phase 9 ranking-batch continuation 2026-09-23: Added `paper_ranking_observation_v1` plus optional runner batch persistence. Ranking rows retain stable analysis ids, strategy/expiry/score, quote-quality warnings, IBKR provenance, and execution blockers while remaining `label_status=unlabeled`; the empirical dataset builder continues to accept labeled rows only. Focused Paper collector/runner/ranker/IBKR verification: **34 passed**; calibration and order submission remain disabled.

Phase 9 collection coverage continuation 2026-09-23: Empirical reports now expose observation count, labeled/unlabeled coverage, ranking-observation count, and option-snapshot count separately from the labeled dataset. This preserves visibility into collection progress without treating diagnostic ranking rows as outcomes. Focused Paper/scheduler/runner/ranker verification: **33 passed**; calibration and order submission remain disabled.

Phase 9 quote-replay continuation 2026-09-23: Ranking observations now support deterministic later-observation matching by ticker/expiry/strategy and conservative quote replay labels. Long premium uses ask-to-bid, short premium uses bid-to-ask, costs and contract multiplier are explicit, and missing executable quotes remain unlabeled. Focused Paper collector/ranker/IBKR verification: **43 passed**; calibration and order submission remain disabled.

Phase 9 batch-label continuation 2026-09-23: Added `scripts/label_ranking_collection.py`; it previews by default and only writes a labeled batch with explicit `--apply --output`. Label summaries preserve matched/unlabeled counts, skip reasons, and exit observation ids without mutating the source collection. Collector/CLI/scheduler/ranker verification: **46 passed**; calibration and order submission remain disabled.

Current completion assessment 2026-09-23: weighted **project acceptance** is approximately **84%**. Phase 0-4 audited paths are complete; Phase 5 implementation is 100% but acceptance remains approximately 95% pending multi-session Paper evidence; Phase 6 approximately 90%; Phase 7 approximately 92% with controlled IBKR Paper evidence; Phase 8 approximately 95%; Phase 9 acceptance approximately 78% because labeled multi-day outcomes are not yet sufficient. Post-Phase 9 data-quality acceptance is approximately 55%. These percentages include validation gates rather than code-only completion. Automatic orders and calibration remain disabled.

Phase 5 status clarification 2026-09-23: Entry/exit timing implementation, final-flow/report/Paper persistence, timing coverage summaries, and focused regression checks are complete. Phase 5 is **100% implementation complete but 95% project acceptance complete**. Multi-session Paper observations and labels for trigger/stop/target/theta/IV-crush/roll behavior remain required before declaring the phase fully accepted.

## Latest Full Project Handoff 2026-09-23

Use this checkpoint as the authoritative current status when work resumes. The implementation column measures code/contracts/tests; acceptance also requires live Paper evidence and validation gates.

| Phase | Implementation | Acceptance | Status |
|---|---:|---:|---|
| Phase 0-4 | 100% | 100% audited paths | Core analysis, data ledger, EV/probability separation and validation controls are complete; calibration is disabled. |
| Phase 5 | 100% | 95% | Timing implementation is wired through diagnostics, final plans, reports and Paper persistence. Multi-session trigger/exit evidence remains. |
| Phase 6 | 90% | 85% | Read-only portfolio risk, Greek coverage, market-value merge and margin headroom are implemented; broker margin deltas and wider live Greek coverage remain. |
| Phase 7 | 92% | 90% | Controlled IBKR-first cross-ticker scanner and AAPL Paper evidence are complete; repeated multi-ticker Paper validation remains. |
| Phase 8 | 95% | 90% | Manual review storage, Web UI endpoints and approved-term final-plan integration are implemented; broader operational workflow validation remains. |
| Phase 9 | 82% | 78% | RTH scheduler, collection batches, ranking observations, quote replay, batch labeling and descriptive reporting exist; multi-day labeled evidence remains. |
| Post-Phase 9 | 55% | 45% | Quote-condition, OPRA, freshness, Greek provenance and margin breadth work remains. |

Overall weighted project acceptance is approximately **84%**. This is not a trading-performance estimate. Automatic orders, calibration and win-rate claims remain disabled. The next work order is repeated Paper RTH collection, preview/apply batch labeling, descriptive coverage reporting, then broader IBKR/OPRA validation.

Progress audit and report continuation 2026-09-23: Source and focused tests confirm the documented scanner, Paper observation, quote-replay labeling, and descriptive report paths are present. The current workspace has historical single-ticker Paper output but no persisted multi-day `output/paper_rth` batches, and the current Paper Gateway connection was refused; these limits do not satisfy the pending RTH acceptance gates. The audit found that multi-day timing coverage was summarized only from labeled dataset rows, while ranking observations could omit timing payloads. Ranking observations now preserve optional timing context, and empirical reports expose timing/trigger/stop/target/theta/IV-crush/roll coverage over all observations, including unlabeled rows. This is coverage reporting only; unlabeled rows remain excluded from outcome samples and calibration. Verification: 39 focused Paper/scanner/label/report tests passed, touched modules compile, and `git diff --check` passed. Acceptance estimates remain unchanged pending repeated Paper RTH evidence.

Paper collection continuation 2026-09-23: With the Paper Gateway available, the controlled runner fetched AAPL and MSFT `2026-11-20` once each through the IBKR snapshot path and persisted `output/paper_rth/collection_20260923_paper_quotes.json` plus the ranking artifact. The run returned 2 snapshots, 336 flattened candidates, and 12 ranked observations with IBKR provenance. Gateway context reported market-data type 2 (Frozen) and `RTH=false` because the run was before the US session; all ranked rows were `low_liquidity`, `execution_blocked=true`, and `diagnostic_only`. This is successful Paper data-path evidence but not RTH acceptance evidence. Preview labeling matched 0 rows and kept all 12 unlabeled with `no_matching_exit_observation`; the descriptive report records 12 observations, 0 labeled samples, and `not_calibrated`. Quote replay prerequisites were tightened: ranking rows now retain bid/ask, mark/last, volume/OI, exchange, and quote-condition provenance; low-liquidity rows cannot be treated as review candidates. Focused scanner/Paper/label/report verification: **41 passed**; compilation and `git diff --check` passed. Acceptance estimates remain unchanged.

Paper RTH continuation 2026-09-23: After the US session opened, a second controlled run fetched AAPL and MSFT `2026-11-20` once each with IBKR market-data type 1 (`Live`) and `RTH=true`. It produced 2 snapshots, 336 candidates, and 12 ranked rows; none were low-liquidity or diagnostic-only, and the rows retained executable bid/ask plus IBKR provenance. Preview labeling correctly kept all 12 unlabeled because no later matching exit observation existed. Merging the premarket and RTH batches produced 24 unlabeled ranking observations, 0 labeled samples, `insufficient_labeled_samples`, and `not_calibrated`. This completes one RTH multi-ticker collection session; repeated sessions and later quote-replay observations remain required for Phase 5/9 acceptance.

Phase 9 replay identity continuation 2026-09-23: Audit found that quote-replay matching by ticker/expiry/strategy could cross different strikes when multiple contracts for the same strategy were ranked. Ranking observations now preserve top-level strike, and replay matching uses ticker/expiry/strike/strategy with numeric strike normalization. A regression test covers the cross-strike case. A second RTH session was collected after the fix (`output/paper_rth/collection_20260923_rth_2.json`); two RTH batches merge to 24 observations with no duplicate analysis ids. Preview labeling matched 0 rows because no same-contract follow-up was available, and the two-session descriptive report remains 0 labeled samples and `not_calibrated`. Focused verification: **43 passed** before the new live collection; compilation and diff checks passed.

Phase 9 full-chain replay continuation 2026-09-23: A third RTH run collected the full 336 ranked candidates for AAPL/MSFT `2026-11-20` (`output/paper_rth/collection_20260923_rth_full.json`) to increase same-contract follow-up coverage. The run reported `Live/RTH=true`, two IBKR snapshots fetched once each, and no execution-blocked rows. Merging it with the prior post-fix RTH batch produced 348 observations. Strike-aware preview labeling applied 0 rows: 336 had no same-contract later observation and 12 had a matching contract whose exit bid/ask was NaN, reported as `missing_executable_quote`. The replay report remains 0 labeled samples and `not_calibrated`; no output was applied. This is collection/quality evidence, not a performance result.

Post-Phase 9 Paper quality continuation 2026-09-23: A read-only IBKR validation artifact (`output/paper_rth/ibkr_quality_20260923.json`) connected with `Live/RTH=true`. Account summary margin values were available in HKD (AvailableFunds, BuyingPower, ExcessLiquidity, InitMarginReq, MaintMarginReq, NetLiquidation); calculated headroom status was `within_limits`. Four held positions were merged with portfolio market values by `conId`, all were stocks, option position count was 0, and option Greek coverage was therefore vacuously 100%; configured concentration limits still made overall portfolio risk `blocked`. An AAPL `2026-11-20` snapshot returned 34 calls and 34 puts; all 68 rows had numeric two-sided quotes, exchange provenance, and open interest. Quote-condition availability was 0/68; the tick-by-tick AllLast request for the sampled contract returned IBKR Error 10189 (unsupported), so the system retained `quote_condition_source=ibkr_tick_stream_no_condition` without fabricating a condition. This confirms margin, exchange, OI and quote-condition coverage boundaries; broader OPRA condition support remains pending.

Quote-condition error provenance continuation 2026-09-23: `get_option_quote_conditions()` now isolates request-level IBKR errors and retains `error_code`/`error` in its read-only result. A live probe (`output/paper_rth/quote_condition_probe_20260923.json`) reproduced IBKR Error 10189 for AAPL `2026-11-20` and returned `quote_condition_source=ibkr_tick_stream_error`, `quote_condition_available=false`, and no fabricated condition. Clean streams without conditions continue to report `ibkr_tick_stream_no_condition`; non-firm conditions remain blockable when supplied. Focused IBKR/quality/portfolio/pipeline verification: **40 passed**; compilation and diff checks passed.

Quote-quality continuation 2026-09-23: Full-chain replay exposed NaN bid/ask values in 12 matched-contract rows. `assess_ibkr_quote()` now marks non-finite bid/ask as `invalid_quote_value` plus `one_sided_or_missing_quote`, and the cross-ticker ranker forces those rows to `execution_blocked=true`/`diagnostic_only`. Focused quote/ranker/Paper replay verification: **44 passed**; compilation and `git diff --check` passed. This preserves the existing conservative `missing_executable_quote` labeling behavior while making malformed rows visible before ranking.

IBKR 10189 handling continuation 2026-09-23: Based on the TWS API message behavior, Error 10189 is treated as an unsupported tick-by-tick request for the option contract/data surface. The quote-condition result now records `fallback_source=ibkr_reqMktData_snapshot`, `fallback_applied=true`, and `fallback_reason=tick_by_tick_unsupported`; standard IBKR snapshot data remains the authoritative quote/Greek/exchange source, while quote condition remains unavailable. Live probe confirmed `Live/RTH=true`, Error 10189, and the fallback metadata in `output/paper_rth/quote_condition_probe_20260923.json`. Focused verification: **54 passed**; compilation and diff checks passed. The system does not retry the unsupported stream or fabricate OPRA conditions.

Phase 9 horizon-gated replay continuation 2026-09-23: Quote-replay labeling now defaults to a minimum one-day elapsed horizon in both the collector and `scripts/label_ranking_collection.py`. Explicit shorter horizons remain available with `--minimum-elapsed-days 0`, but labels require parseable, ordered entry/exit observation timestamps and persist `holding_horizon_days`, `entry_captured_at`, and `exit_captured_at` in the outcome. Same-day observations therefore remain unlabeled under the default command, preventing implicit zero-horizon outcomes. Focused Paper/runner/ranker/scheduler/scanner verification: **47 passed**; compilation and `git diff --check` passed. Existing RTH artifacts were not relabeled and acceptance remains unchanged at approximately 84% because valid multi-day same-contract outcomes are still insufficient.

Phase 5/7 Paper timing continuation 2026-09-24: The cross-ticker ranker now creates an `entry_exit_timing` payload from fields already present in each IBKR snapshot (spread, expiry distance, IV/realized-volatility fields, theta, and any explicit trigger/stop/target fields). Missing technical/event inputs remain `not_available`; no provider refresh or inferred trigger is performed. A live Paper RTH run (`output/paper_rth/collection_20260924_rth_timing.json`) connected to `127.0.0.1:4002` with `Live/RTH=true`, fetched AAPL/MSFT `2026-11-20` once each, and persisted 336 observations with timing coverage 336/336 (306 ready, 30 wait). The batch remains read-only and execution-blocked; no outcome labels exist yet.

Phase 6 broker margin continuation 2026-09-24: Added a read-only IBKR `whatIfOrder` adapter and risk enrichment for broker initial-margin deltas. It defaults to a market what-if to avoid invalid option tick increments, retains limit-mode errors such as IBKR Error 110, and never calls `placeOrder`. A live Paper probe (`output/paper_rth/margin_whatif_20260924.json`) returned `status=available` for an MSFT `2026-11-20` long call with `init_margin_change=-16450.53`, `read_only=true`, and `order_submitted=false`. Margin delta is now auditable, but broader option-position Greek coverage and multi-currency/multi-contract validation remain pending.

Phase 9 replay continuation 2026-09-24: The new RTH timing batch was merged with the prior 348-observation batch (684 observations total). The default one-day horizon preview matched 0 rows because the new session was only a few hours after the prior UTC observation; timing coverage is 336, but labeled sample count remains 0 and calibration remains disabled. A later RTH session is required before any same-contract outcome can be accepted.

Focused verification after these changes: **72 passed** across Paper collection/replay, cross-ticker ranking/runner, scanner workflow, margin, portfolio and final-plan tests; touched modules compile and `git diff --check` passes. Project acceptance remains approximately 84%; automatic orders, calibration and win-rate claims remain disabled.

IBKR OPRA subscription probe continuation 2026-09-24: With the Paper Gateway connected at `127.0.0.1:4002`, `Live/RTH=true`, and the account subscribed to OPRA plus Network A, Network B, and Network C, a direct read-only probe tested AAPL `2026-11-20` 340 C. `AllLast`, `BidAsk`, and `MidPoint` tick-by-tick requests each returned IBKR Error **10189** (`tick-by-tick ... requests are not supported`), with zero tick samples. The normal `reqMktData` snapshot remains available and authoritative for bid/ask, exchange provenance, IV/Greeks, volume and open interest. The system records `quote_condition_available=false`, preserves the broker error and fallback provenance, and does not fabricate OPRA conditions or retry unsupported streams. Artifacts: `output/paper_rth/quote_condition_probe_20260924.json` and `output/paper_rth/quote_tick_probe_20260924.json`. A cleanup call also emitted Error 300 for a missing ticker id after the unsupported request; this is retained as request cleanup noise and is not treated as a market-data failure. OPRA condition breadth remains an external IBKR data-surface limitation pending a supported tick source.

Phase 6 multi-contract margin continuation 2026-09-24: Four read-only IBKR `whatIfOrder` requests were run against AAPL `2026-11-20` strike 250 using long call, short call, long put, and short put candidates. All returned broker margin fields and were persisted in `output/paper_rth/margin_whatif_20260924_multi.json`; the short-call request also returned IBKR Error 201 with the broker message that the account lacks trading permission for that options strategy. Official IBKR message codes define 201 as an order rejection; the result now classifies this as `options_strategy_permission_denied` while retaining the margin response and never submitting an order. The four candidates were then evaluated against the live read-only account positions and margin snapshot in `output/paper_rth/portfolio_margin_whatif_20260924.json`. The account had four stock positions and zero option positions; all candidate risk rows remained `blocked` by the configured concentration gate, while broker margin headroom remained positive. This completes broader direction and portfolio-risk evidence but does not grant missing broker permissions or satisfy multi-currency/option-position Greek coverage.

Phase 7/9 Paper follow-up continuation 2026-09-24: A second RTH scanner run (`output/paper_rth/collection_20260924_rth_followup.json`) fetched AAPL and MSFT `2026-11-20` once each with `Live/RTH=true`, returned 20 ranking observations, and retained IBKR snapshot provenance, quote-quality fields and entry/exit timing. Merging this batch with the prior 348-observation replay batch and the timing batch produced 704 observations with no duplicate analysis ids (`output/paper_rth/collection_20260924_three_session_merged.json`). The default one-day replay preview matched 0 rows and left all 704 unlabeled because the new observations are only minutes apart from the prior session; no labels were applied. This strengthens repeated multi-ticker scanner evidence while the required later-session same-contract exit remains pending.

End-of-day project checkpoint 2026-09-24: The implementation and live Paper evidence remain consistent with the codebase. Phase 0-4 audited paths are complete. Phase 5 timing implementation is complete, but trigger/exit outcome acceptance still requires multi-session Paper observations. Phase 6 read-only portfolio risk, account-summary margin, broker `whatIfOrder`, and four-direction margin evidence are implemented; live option-position Greeks, multi-currency normalization, and the account's missing short-call permission remain pending. Phase 7 controlled IBKR-first ranking is operational for repeated AAPL/MSFT single-expiry runs; repeated multi-expiry/multi-ticker sessions remain pending. Phase 8 review persistence/API/UI and approved-term integration are implemented; a full reviewer workflow run remains pending. Phase 9 has 704 ranking observations, 0 labels, 0 valid one-day same-contract exits, and `not_calibrated`; no labels were applied.

Problems and follow-up: IBKR Error 10189 affects the sampled option tick-by-tick AllLast/BidAsk/MidPoint streams; the official `reqMktData` snapshot remains the authoritative fallback and quote conditions must stay unavailable. IBKR Error 201 on the short-call what-if is an account-level options-strategy permission rejection; code records `options_strategy_permission_denied` but cannot grant the permission. IBKR Error 110 remains limited to non-conforming limit prices; market what-if is the default and no order is submitted. Warning 2107 is the documented inactive-but-on-demand HMDS state. Error 300 appeared only during unsupported-stream cleanup and is retained as cleanup noise. The Windows `cp950` console emitted non-fatal `UnicodeEncodeError` messages for existing Unicode log symbols during the scanner run; output files and exit status were successful, but console encoding should be normalized in a later maintenance pass.

Next work order for the next session: (1) run another RTH Paper collection at least one day after the latest capture, retaining the same ticker/expiry/strike identity; (2) merge and preview replay, checking executable exit bid/ask and one-day horizon before any apply; (3) expand Phase 6 with additional contracts/currencies and option-position Greek evidence if an option position is available; (4) run repeated Phase 7 multi-expiry validation; (5) execute the Phase 8 manual-review workflow end to end; and (6) continue post-Phase 9 OPRA-condition, OI freshness, Greek provenance, American early-exercise, and IV-surface/term-structure validation. Automatic orders, calibration, and win-rate claims remain disabled until their evidence gates pass.

Final verification checkpoint: **53 focused tests passed** after the latest margin-permission classification; touched modules compile and `git diff --check` passes. Project acceptance remains approximately **84%**.

## Reconciliation Checkpoint 2026-09-26

- A read-only reconciliation audit is now available at `scripts/audit_option_decision_docs.py` and writes `output/paper_rth/reconciliation_20260926.json`.
- The canonical merged artifact is `collection_20260924_three_session_merged.json`: 704 ranking observations, 704 unlabeled, zero duplicate analysis IDs, and zero accepted one-day same-contract quote-replay outcomes. The latest empirical report also reports 704 observations, so the document and artifact counts are consistent.
- The nine source collection files include seven Live/RTH batches, but they are repeated observations from the same capture window. They do not satisfy the required later-session one-day horizon gate.
- Phase 8 report synchronization was previously overstated: API decision tests covered record updates, but not persistence into an already-written report. Review records now retain append-only decision history and a linked report is updated atomically after an approved, modified, or rejected decision. New regression coverage verifies the saved `final_trade_plan` update.
- Calibration, win-rate claims, and automatic order submission remain disabled. The next operational gate is still a later RTH session with executable bid/ask for the same ticker/expiry/strike/strategy, followed by preview-first labeling.
- Offline provenance work now normalizes `greeks_source`, `iv_source`, and reliability in quote quality and cross-ticker ranking. The canonical 704-row historical artifact has exchange/OI coverage but no persisted Greek/IV source labels, so it remains unsuitable for provenance-complete evidence until a new batch is collected.

## Offline Work Checkpoint 2026-09-27

The no-RTH work from the continuation order is complete at the code and offline-test level. Phase 8 review API coverage now exercises the pending selector through a modified decision and persisted-report update; review file operations are restricted to ticker review directories. Phase 7 has integrated two-ticker/two-expiry fetch-once and identity coverage. Phase 6 preserves IBKR account margin by currency, avoids cross-currency arithmetic without a base/explicit match, and can fetch held-option model Greeks read-only by `conId` with market-data/session/source/time provenance. OI freshness is explicit when age is present or unknown when the provider omits an as-of age. Surface query quality flags extrapolation/single-expiry limitations and the forecast ignores those surface anchors; American pricer has deterministic early-exercise and boundary tests.

Verification: full suite **424 passed** in 14m52s before the final provenance and surface-maturity refinements; after all refinements, combined focused integration tests **140 passed**; touched-module compilation and `git diff --check` passed.

Acceptance status remains separate from implementation: no live RTH data was collected in this checkpoint. A Paper account with an option position is still needed to verify held-option Greek coverage; multi-currency conversion is intentionally unresolved and blocks risk totals when units cannot be aligned; IBKR option OI does not expose a confirmed as-of age in the tested snapshot; live multi-expiry validation and same-contract one-day replay remain outstanding. OPRA quote-condition support remains constrained by IBKR Error 10189. Keep calibration, win-rate claims, and automatic orders disabled.

## Current Reconciliation 2026-10-05

The documented state was checked against the current code, tests, and persisted artifacts. The read-only reconciliation audit remains `consistent`: the canonical merged batch has 704 ranking observations, 704 unlabeled observations, zero duplicate analysis IDs, zero accepted one-day same-contract outcomes, and no document/artifact count mismatches. A fresh default replay preview still matched 0 rows and left all 704 rows unlabeled.

The complete Python suite now passes **427 tests**. The Phase 7 scanner/runner, scanner workflow, and Paper collector focused suite passes **31 tests** after the runner was hardened for unavailable IBKR and connection exceptions. `py_compile` and `git diff --check` pass. The runner now writes a `status=blocked` JSON/Markdown artifact and an empty blocked collection batch with connection provenance and governance warnings when the Gateway cannot be reached; it exits with code 2 and never treats the attempt as market-data collection.

The 2026-10-05 operational attempt confirmed that both `127.0.0.1:4002` (Paper) and `127.0.0.1:4001` (Live) were unreachable (`WinError 1225`). The blocked artifacts are `output/cross_ticker_rankings/validation_20261005_blocked.json` and `output/paper_rth/collection_20261005_blocked.json`; they contain zero candidates and zero captures. No RTH, option-chain, position-Greek, OI-age, or same-contract exit evidence was created.

The Web UI server smoke check passed at `127.0.0.1:8000`: `/` returned 200 and contained the Manual Review panel, `/api/status` returned normally, and `/api/reviews?status=pending_review` returned 42 records. This is HTTP/server evidence; browser click-through remains outstanding. The separate `web_layer` npm suite currently reports 304 tests with 272 passing and 32 failing across design tokens, full-page initialization, lazy loading, module rendering, notification cleanup, and performance-monitor JSDOM fixtures. It remains a frontend test-harness/application cleanup item and is separate from the 427 passing Python tests.

The next executable order is unchanged: run a later Paper RTH multi-ticker/multi-expiry batch when Gateway is available, preview replay with the one-day same-contract and executable bid/ask gates, apply only reviewed labels, then validate held-option Greeks, currency/base-currency handling, OI as-of freshness, term structure, and browser review flow. Calibration, win-rate claims, and automatic order submission remain disabled.

## Core-Data Continuation 2026-10-05

Operational clarification 2026-10-05: The only long-running Python process observed before this checkpoint was a leftover repository-wide `python -m pytest -q` process, not an IBKR runner waiting for RTH. It was stopped after inspection; no Python process remains in the background. Local time was 07:42 ET, before the 09:30 ET regular session, so no new RTH collection was started. `IBKRClient.get_stock_price()` now requests stock snapshots with an empty generic-tick list to avoid IBKR Error 321, then falls back through `marketPrice()` and a valid bid/ask midpoint. The focused IBKR/scanner suite passed 40 tests, including all three price paths.

The current priority has been narrowed to the option-data and calculation layers. The existing Web UI is explicitly deferred for a later redesign; browser click-through and the separate `web_layer` frontend test failures are not acceptance gates for this continuation.

The fresh read-only Paper quality audit is `output/cross_ticker_rankings/paper_20261005_premarket_quality_audit.json` with collection batch `output/paper_rth/collection_20261005_premarket_quality_audit.json`. Gateway `127.0.0.1:4002` connected with client id 1872, but the session was premarket (`RTH=false`, market-data type 2/Frozen). AAPL and MSFT across `2026-11-20` and `2026-12-18` were each fetched exactly once (`fetch_errors=[]`): 4 snapshots, 688 flattened candidates, and 20 balanced diagnostic rows. Candidate coverage is complete for both tickers, both expiries, and all four strategies; all 20 ranked rows remain `execution_blocked=true`/`diagnostic_only` because the session was frozen/outside RTH and quote quality was not executable. Model Greeks/IV coverage by key was AAPL Nov 67.65%, AAPL Dec 0%, MSFT Nov 63.46%, and MSFT Dec 100%; quote-condition data remains unavailable from the tested IBKR surface. Expected-value coverage was 0/688, so ranking is explicitly `quality_diagnostic_only` and `quality_and_spread_heuristic_not_expected_profit`, not a strategy-performance result.

The read-only account artifact `output/paper_rth/ibkr_paper_readonly_account_20261005.json` confirms 4 stock positions (GOOG, BX, WMT in USD; 9984 in JPY), zero option positions, and HKD account-summary margin values. Portfolio risk correctly remains blocked for unresolved USD/JPY conversion; held-option Greek coverage is still untested because no option position exists.

Core-data safeguards now require both replay entry and exit to have valid two-sided quotes, market-data type 1, explicit `outside_rth=false`, exchange provenance, and no execution-quality blocker. Missing RTH state and placeholder exchange values such as `NaN` are rejected. Ranking JSON serializes DataFrame option chains as structured records and converts non-finite numbers to JSON `null`, preserving auditability. Diagnostic ranking retains candidate/EV coverage and per-key quality; the premarket batch preview matched 0/20 and applied no labels. Focused scanner, runner, replay, quote-quality, portfolio, volatility-surface, American-pricer, and validation verification: **115 passed** before the serialization edge test; focused scanner/ranker/runner/replay tests: **53 passed** after it. Full-suite verification is in progress. Automatic orders, calibration, and win-rate claims remain disabled.

Next core-data order (operational work deferred until explicitly resumed during RTH): run the same four-key scan and verify type 1, `outside_rth=false`, executable two-sided quotes, exchange provenance, and per-contract IBKR Greek/IV provenance; then collect a same-contract follow-up at least one day later and inspect a preview-only replay. Afterwards validate held-option Greeks if a Paper option position is available, IBKR OI as-of freshness, multi-currency/base-currency handling, and live term-structure/surface quality. No Paper requests are sent by this offline continuation; the existing Gateway process remains untouched. The Web UI redesign remains deferred until core option data and calculations pass their evidence gates.

## RTH Core-Data Checkpoint 2026-10-05 13:32 UTC

The first post-open Paper validation completed read-only against `127.0.0.1:4002` (client id 1513). IBKR reported market-data type 1 (`Live`) and `is_rth=true`; the client disconnected normally and no order API was called. Artifacts: `output/cross_ticker_rankings/paper_20261005_rth_core_audit.json` and `output/paper_rth/collection_20261005_rth_core_audit.json`.

AAPL/MSFT across `2026-11-20` and `2026-12-18` produced four canonical keys, each fetched once, with zero fetch errors. The run returned 344 raw option contracts (688 four-strategy candidates) and 20 balanced ranking observations. All 20 observations remain `unlabeled`; expected-value coverage is 0/688, so ranking remains a quality/spread diagnostic rather than a profit or win-rate result. The 20-row sample recorded market-data type 1 and `outside_rth=false`; 18 rows were not execution-blocked and 2 were blocked by missing exchange provenance.

Across the 344 raw contracts, two-sided non-crossed quotes covered 323, exchange provenance covered 278, model Greeks covered 315, and IV covered 315. IBKR did not provide an open-interest as-of age (`0/344`), so OI freshness remains unknown. These gaps prevent treating the batch as fully executable or provenance-complete evidence. The next acceptance gate is a later RTH batch at least one day after this capture with the same contract identities, followed by preview-only quote replay; no labels, calibration, win-rate claim, or order submission is permitted yet. Held-option Greeks, multi-currency risk, OI freshness, term-structure/surface quality, and EV integration remain open. The Web UI redesign stays deferred.

## Engineering Reconciliation Checkpoint 2026-10-05 14:58 UTC

The earlier temporary full-suite note is superseded. Two stale fixtures exposed by the stricter replay/ranking gates were upgraded to include executable two-sided quotes, venue provenance, live market-data type, and explicit `outside_rth=false`; production gates were not relaxed. The complete Python suite now passes **443 tests** with 5 dependency/framework deprecation warnings. The focused scanner/replay regression set passes **7 tests**; compilation and `git diff --check` pass.

The read-only reconciliation artifact `output/paper_rth/reconciliation_20261005_current.json` reports `status=consistent`: canonical merged evidence remains 704 observations, all unlabeled, zero duplicate analysis IDs, zero accepted one-day same-contract outcomes, and no document/artifact count mismatch. No Python test or scanner process remains in the background; the user-owned Paper Gateway listener remains untouched.

Offline core-data safeguards and tests are complete for this pass. Remaining live gates are a later RTH batch at least one day apart with matching contract identity and executable exit quotes, per-contract Greek/IV and exchange provenance review, provider OI as-of freshness, held-option Greeks when an option position exists, multi-currency/base-currency risk confirmation, live multi-expiry term-structure/surface quality, and EV-input coverage. The latest RTH batch has 344 raw contracts / 688 candidates; two-sided quotes cover 323/344, exchange provenance 278/344, model Greeks 315/344, IV 315/344, and OI as-of age 0/344. Do not apply labels until the later-session preview is inspected and reviewed. Calibration, win-rate claims, automatic orders, and the replacement Web UI remain disabled/deferred.

## IBKR Single-Contract Provenance Checkpoint 2026-10-05 15:53 UTC

A read-only Paper probe at `127.0.0.1:4002` during RTH (market-data type 1) sampled AAPL `2026-11-20` 255 C and MSFT `2026-12-18` 555 P. Both returned live two-sided quotes, IBKR model Greeks/IV, and OI, but `get_option_quote()` omitted `bidExchange`/`askExchange`/`lastExchange`, causing false `data_quality=partial`. The adapter now preserves those actual venue fields (it does not infer a quote venue from SMART routing) and `_assess_data_quality()` accepts the normalized IV aliases already emitted by the quote path. A repeated AAPL 255 C Paper read returned bid/ask, bid/ask venue, model IV/Greeks and OI with `data_quality=complete`, `Live/RTH=true`; the connection was disconnected normally and no order API was called.

Regression coverage for the quote mapping and quality contract is included in `tests/test_ibkr_option_model_mapping.py`. Focused IBKR/quote-quality/ranker/diagnostics verification passed **67 tests**. The post-fix complete Python suite passed **443 tests**, 0 failures, 5 deprecation warnings (14m28s); compilation and `git diff --check` pass. This fixes the single-contract quote adapter gap, not the remaining chain-level exchange/Greek coverage gaps.

Next session: collect a matching multi-ticker/multi-expiry Paper RTH batch at least one day after 2026-10-05, preview the one-day same-contract replay and inspect all skip reasons before any reviewed labels. Continue with OI as-of freshness, held-option Greeks when available, currency conversion/base-currency risk, live term-structure/surface validation, and EV input coverage. No calibration, win-rate claim, automatic order, or Web UI redesign is authorized by this evidence.

## RTH Core-Data Continuation 2026-10-13

During US RTH, the read-only Paper runner connected to `127.0.0.1:4002` (client id 1424), confirmed IBKR market-data type 1 (`Live`) and `is_rth=true`, and fetched AAPL/MSFT across `2026-11-20` and `2026-12-18` once per canonical ticker/expiry key. The run produced 357 raw chain rows, 716 four-strategy candidates, and 500 persisted ranked observations under the explicit diagnostic limit. No order API was called. Artifacts: `output/cross_ticker_rankings/paper_20261013_rth_followup.json` and `output/paper_rth/collection_20261013_rth_followup.json`.

Expected-value coverage was 0/716; ranking therefore remains `quality_diagnostic_only` with the interpretation `quality_and_spread_heuristic_not_expected_profit`. Of the 500 persisted observations, 466 were complete and 34 partial; 478 retained IBKR-authoritative IV/Greek provenance and 22 had fallback/unknown reliability. All rows were Live/RTH with explicit `outside_rth=false`. Quote-condition availability was false for all rows, 488 rows warned that OI as-of age was unavailable, and 76 lacked exchange provenance. Per-key raw quote/Greek-IV coverage was AAPL Nov 70/69, AAPL Dec 69/68, MSFT Nov 108/106, and MSFT Dec 110/89. Timing records had no available entry trigger, stop, or target references.

The read-only account artifact `output/paper_rth/ibkr_paper_readonly_account_20261013.json` found four stock positions and no option positions, so held-option Greek coverage remains unverified. Margin fields were available with HKD base context; portfolio risk remains blocked because USD/JPY exposure cannot be converted safely without a confirmed base-rate path. The live surface artifact `output/paper_rth/term_structure_surface_quality_20261013.json` fitted AAPL and MSFT two-DTE surfaces at 38 and 66 days with `fit_mode=surface` and interpolated ATM queries. ATM IV medians were AAPL 25.81%/24.47% and MSFT 30.07%/28.41%. Surface evidence does not enable EV or ranking claims while quote conditions and OI freshness are unresolved.

The 13 source collection batches were merged into `output/paper_rth/collection_20261013_all_replay_merged.json`: 1640 observations, zero duplicate analysis IDs, and nine Live/RTH batches. The source-only report `output/paper_rth/empirical_20261013_all_replay.json` remains 1640 unlabeled observations with calibration blocked. The preview artifact `output/paper_rth/label_preview_20261013_all_replay.json` found 14 executable same-contract pairs across the one-day horizon gate and left 1,626 rows unlabeled. These 14 are 2026-10-05 entries paired with 2026-10-13 exits at approximately 8.004 days; the 7/7 positive-negative quote-replay split is preview-only and no label was applied. Skip reasons are retained for audit, led by 1,232 entry execution blockers, 392 missing later exits, and two missing-exchange exit blocks.

Focused regression verification passed **156 tests** across IBKR mapping/quality, Greeks, margin, portfolio risk, scanner/ranker, Paper collection/replay, reconciliation, EV, surface, and diagnostics. The active work order is reviewer inspection before any explicit `--apply` labeling, broader later-session same-contract observations, OI as-of/provider confirmation, OPRA condition coverage, held-option Greeks, and currency/base-currency risk. Calibration, win-rate claims, automatic order submission, and the replacement Web UI remain disabled/deferred.

## Offline Data-Quality Contract Continuation 2026-10-13

The post-RTH engineering pass completed the offline contracts that do not require another Paper day. IBKR option rows now preserve OI field source, explicit provider as-of status, observed-at time, and freshness without treating observation time as an OI as-of timestamp. Chain quality summaries expose OI source/as-of coverage, exchange provenance, and quote-condition availability. Ranking and Paper observations retain these fields for later audit; the tested `reqMktData` surface still reports quote conditions as unavailable rather than inventing OPRA conditions.

Expected-value diagnostics now report candidate count, available/unavailable count, coverage percentage, missing-input counts, and reason counts. Missing EV remains unavailable and never becomes a zero-profit value; ranking continues to identify itself as `quality_diagnostic_only` when the EV overlay is absent.

Portfolio risk now accepts an explicit, caller-supplied FX conversion context containing base currency, currency-to-base rates, source, and as-of/reference metadata. Complete rates produce base-currency Greek/notional views while retaining per-currency exposure; missing rates continue to block cross-currency totals. No FX provider lookup was added. Held-option risk output now distinguishes `no_option_positions`, `available`, `partial`, and `delayed_or_frozen` Greek states instead of treating an empty option book as live Greek evidence.

Focused regression verification after this pass: **88 tests passed** across IBKR mapping/quality, chain provenance, EV diagnostics, portfolio FX/Greek status, scanner/ranker, Paper collection, and reconciliation; `compileall` and `git diff --check` pass. The live reconciliation remains `output/paper_rth/reconciliation_20261013_current.json` with `status=consistent`, 1,640 observations, zero labels, and zero duplicate analysis IDs.

The current non-UI assessment is approximately **91-92% implementation complete** and **85-86% acceptance complete**. The remaining 14-15% is mostly evidence-gated: repeated later-session Paper observations and reviewed same-contract labels, provider-confirmed OI as-of freshness, held-option Greeks when an option position exists, an approved FX-rate evidence path for the account's USD/JPY exposure, supported OPRA quote-condition coverage, and one complete manual-review operational run. Calibration, win-rate claims, automatic orders, and the replacement Web UI remain disabled/deferred.

## RTH Follow-up and FX Continuation 2026-10-14

Archive note: the FX probe below was exploratory work from the prior handoff.
It is superseded by the current USD-only product boundary at the top; FX is no
longer a required feature or acceptance gate.

The offline continuation added a read-only `IBKRClient.get_fx_conversion_context()` adapter and `scripts/probe_ibkr_fx_conversion.py`. It accepts only valid two-sided `Forex` quotes, records quote bounds, midpoint, pair direction, market-data context, and observation time, and leaves provider as-of status unavailable unless IBKR supplies one. Missing or one-sided quotes keep the conversion blocked. Canonical OI provenance fields now also fall back to legacy aliases when the canonical value is `None`.

The Paper FX probe connected to `127.0.0.1:4002` during RTH with market-data type 1 and base currency HKD. USD and JPY stock exposure remains present and option-position count is zero. The tested account produced no usable two-sided `USDHKD`/`JPYHKD` quotes; `JPYHKD` returned IBKR Error 200 for an unsupported security definition. Artifact: `output/paper_rth/ibkr_fx_conversion_probe_20261014.json`, with `status=blocked`, `fx_conversion.status=unavailable`, `order_submitted=false`, and no fabricated cross-currency total.

The 2026-10-14 same-universe follow-up used AAPL/MSFT and expiries `2026-11-20`/`2026-12-18`, one day after the accepted 2026-10-13 batch. The client was RTH-clock true, but IBKR Error 10197 forced market-data type 3 (`Delayed`) for this connection. All four keys were fetched once; the run produced 1,568 candidates and 500 persisted diagnostic rows, all execution-blocked. This is not accepted Live/RTH evidence. Artifacts: `output/cross_ticker_rankings/paper_20261014_rth_followup.json` and `output/paper_rth/collection_20261014_rth_followup.json`.

The source merge `output/paper_rth/collection_20261014_all_replay_merged.json` now contains **2140 observations**, zero duplicate analysis IDs, and zero labels. The source-only empirical report is `output/paper_rth/empirical_20261014_all_replay.json`. Preview-only replay is `output/paper_rth/label_preview_20261014_all_replay.json`: the 14 executable pairs are still the earlier 2026-10-05 to 2026-10-13 pairs; today's delayed rows added no accepted outcome. The preview leaves 2,126 rows unlabeled and no label was applied.

Focused verification passed **106 tests** after the FX and alias changes; compilation and `git diff --check` pass. Current non-UI completion is approximately **92% implementation** and **85-86% acceptance**. The remaining 14-15% is evidence-gated: later Live/RTH same-contract collection, reviewer inspection before any explicit label apply, provider OI as-of freshness, held-option Greeks, an evidence-backed USD/JPY FX path, supported OPRA condition data, and one human end-to-end manual-review decision. Calibration, win-rate claims, automatic order submission, and the replacement Web UI remain disabled/deferred.

### Superseded 2026-10-14 Checkpoint (Archive)

- **Completion:** approximately 92% implementation and 85-86% acceptance, excluding the deferred full Web UI redesign. The remaining 14-15% is primarily multi-day evidence and reviewer-gated acceptance, not an unimplemented core calculation path.
- **Evidence baseline:** `output/paper_rth/reconciliation_20261014_current.json` is `consistent` with 2,140 observations, 0 labels, 0 duplicate analysis IDs, and 9 accepted Live/RTH source batches. The 2026-10-14 batch used delayed market data (type 3) after IBKR Error 10197, so it is retained for audit but does not count as accepted Live/RTH evidence.
- **Replay state:** preview-only replay still has 14 executable same-contract pairs from the 2026-10-05 to 2026-10-13 Live/RTH observations and 2,126 unlabeled rows. No label was applied; the preview split is not a performance result.
- **Execution order:** (1) collect a later AAPL/MSFT four-key batch during RTH with market-data type 1, `outside_rth=false`, same contract identities, and executable two-sided quotes; (2) run preview-only replay, inspect every skip and missing-quote reason, and obtain reviewer approval before any explicit `--apply`; (3) confirm provider-supplied OI as-of freshness and determine whether a supported OPRA quote-condition source is available; (4) capture real held-option Greeks when a Paper option position exists; (5) establish an evidence-backed USD/JPY-to-HKD FX path and keep cross-currency totals blocked until then; (6) complete one human end-to-end manual-review decision and verify persisted report/final-plan synchronization; (7) only after sufficient reviewed labels, evaluate outcome reports and calibration readiness.
- **Controls:** automatic order submission remains disabled. Calibration and win-rate claims remain disabled until the labeled-sample and validation gates are met. The replacement Web UI redesign remains deferred and is excluded from the percentages above.

## 2026-11-17 P1-D 整合交接（歷史）

此歷史批次完成期限配對利率、股息事件來源狀態、四策略共同模型、合約到期時間及帳戶風險欄位修正。AAPL Paper/RTH 樣本為 Live type 1、204 張合約、408 個候選；OI 生效日期、報價條件和交付股數證據仍未提供，因此可執行候選為 0，沒有已標籤結果。完整問題、實作及測試範圍見 [`BUG_TERM_DIVIDEND_JOINT_DECISION_2026-11-17.md`](BUG_TERM_DIVIDEND_JOINT_DECISION_2026-11-17.md)。這些未完成資料限制不會因額外購買相同 Level 1 訂閱而自動解除。
## 2026-11-19 接續進度：完整候選列保存

上一批 NVDA `2026-12-31` RTH 證據在保存行情中有 86 張合約、172 個四策略候選，但只保存精簡排名列。這造成「可由保存行情重算」和「當時的全量排名輸出已逐列保存」兩種證據被混在同一個 `PASS` 中。現已修正：

1. `scan_and_rank` 保存完整 `candidate_audit_rows`，以 `full_ranked_candidate_rows_v1` 及列數欄位固定格式；`ranked` 仍只作報告的精簡視圖。
2. `audit_saved_rth_acceptance.py` 先檢查格式、列數和 `(conId, strategy)` 的完整性，再逐欄比較保存列與重建列，並獨立核對確定性損益公式。
3. 舊格式檔案現在是 `PARTIAL`，並清楚列出未保存的歷史候選列；格式正確的新檔案在所有列一致時才是 `PASS`。
4. 決策報告會根據是否存在完整候選列改寫一致性說明，不會把稽核披露檢查寫成供應商價格真值或勝率驗證。

本批離線回歸 **81 passed**、1 個第三方 `eventkit` 棄用警告；完整 NVDA 驗證副本為 172/172 列、1,204 個損益欄位通過。原始 2026-11-18 美東快照重新稽核為 `PARTIAL`，不是算式失敗，而是舊檔本身沒有保存全量候選。下一步是在美東下一個 RTH 以新格式做同一合約身份的跨日擷取，再進行只讀 replay 和資料品質逐項審核。

## 2026-11-19 跨美東交易日比對工具

盤外先完成跨日證據比對，不重抓行情、不連接第二個 Gateway client、不下單。新增
`scripts/compare_saved_rth_sessions.py`，以美東日期分組，對每個 `conId` 選該日最後一筆保存觀察，
再逐欄比較合約身份、bid／ask、Greeks、IV、成交量、OI、quote condition、OI 生效日、來源及 RTH 狀態。
同一合約只用完全相同的 `conId` 配對，不會因相同行使價而錯配不同合約；同一時間戳若內容衝突會報錯。

已對 `output/paper_rth/collection_20261119_all_replay_merged.json` 的排名觀察執行 NVDA `2026-12-31` 比對；
此來源不是完整期權鏈，某合約未出現在某日排名列不代表該合約當日未上市或未被 IBKR 提供：

- 美東 2026-11-17：12 個唯一合約；美東 2026-11-18：35 個唯一合約；
- 兩日共有 12 個相同 `conId`，合約條款 0 個身份衝突、0 個同時間保存衝突；
- 12／12 對照仍有 `execution_blocked`、`open_interest_as_of_unavailable`、
  `open_interest_not_fresh`、`quote_condition_unverified`；可成交回放配對為 0；
- 證據檔：`output/verify/nvda_cross_session_comparison_20261117_20261118.json`。

這證明保存資料可以進行跨美東交易日的同合約行情變化審查，但不證明 IBKR 價格真值、實際成交、損益、
模型機率或勝率。結果標籤仍為 0，校準仍為 `not_calibrated`，自動下單仍關閉。下一個美東 RTH 仍需用
新格式收集同一合約，並在來源補足 OI 生效日及 quote condition 後，才可重新評估可成交回放。

本批新增回歸 **5 passed**；跨日比較連同既有重播測試 **35 passed**，只有第三方 `eventkit` 棄用警告。
`py_compile` 及 `git diff --check` 通過。

## 2026-11-19 文件／來源清單對帳修正

盤外重新執行完整來源範圍的 `scripts/audit_option_decision_docs.py`。審查發現權威進度段
仍保留 2852 的舊觀察數字；最新保存合併檔和 empirical report 的觀察數量是 3212。已修正
進度文件並重新產生 `output/paper_rth/reconciliation_current.json`。

修正後對帳為 `consistent`：35 個來源批次、3212 個唯一 observation ID、0 個標籤、0 個
重複 analysis ID，且來源清單與 canonical merge 一致。這個結果只代表文件／保存產物的範圍
一致，不能當作供應商行情真值、算法正確率、可成交性或已驗證勝率。OI 生效日期、OPRA
quote condition、交付股數證據和非重疊結果標籤仍是開放驗收門檻。

本批沒有啟動額外 Gateway client、沒有重抓行情、沒有訂單 API 呼叫。下一個工作順序保持：
下一個不同美東 RTH 用新格式收集同一 `conId` 的完整候選、做只讀 replay 和逐列來源抽查，
再由人工覆核後才考慮套用標籤；在此之前維持 `NO_TRADE`、`not_calibrated` 和自動下單關閉。

## 2026-11-19 03:04 RTH NVDA 批次

單一 Paper client 在 Live type 1、RTH 狀態完成 NVDA `2026-12-31` 唯讀擷取，保存 86 張合約、
172 個完整四策略候選，沒有訂單或 what-if 呼叫。報告為
`output/NVDA/report_NVDA_20261119_030350.txt`；品質閘門仍使 0 列成為可執行推薦，
只讀 replay 為 0 個配對、172 列未標籤。

本批來源合併後為 36 個批次、3384 個唯一 observation ID、0 個標籤、0 個重複。首次執行
文件對帳只因進度文件仍寫 3212 而失敗；文件已更新為 3384，重跑後本批和 current
reconciliation 均為 `consistent`。對帳一致只表示來源清單與保存數量相符，不能提升 OI 生效日、OPRA quote
condition、交付條款、價格真值或校準勝率的證據等級。

本批保存接受稽核為 `PASS`：完整候選 172/172 逐列重算，1,204 個確定性算式欄位通過；資料稽核
沒有數值／身份錯誤，但 OI 生效日、quote condition、交付股數及部分 Theta 日基準仍缺證據。接受和
資料稽核分別保存於 `output/verify/nvda_saved_acceptance_20261119_030350.json` 和
`output/verify/nvda_saved_data_audit_20261119_030350.json`。跨日比較仍是有局限的行情變化檢查，
不產生結果標籤或勝率校準。

下一步仍是下一個不同美東交易日以相同 `conId` 收集完整候選，做只讀 replay 及逐列來源抽查；
在人工覆核、可靠 OI／quote condition 和足量非重疊標籤完成前，維持 `NO_TRADE`、
`not_calibrated`，不自動下單。

## 2026-11-19 RTH NVDA 續驗

在美東 2026-11-18 13:23（香港 2026-11-19 02:23）使用單一 Paper Gateway `127.0.0.1:4002`
完成 NVDA `2026-12-31` 唯讀擷取；連線約 20 秒後正常斷開，沒有第二個掃描 client，沒有下單。
IBKR 回報 `Live`、`RTH=true`、0 個抓取錯誤。此次保存 86 張合約、172 個完整四策略候選列，
格式為 `full_ranked_candidate_rows_v1`；排名報告保留 40 列精簡視圖。

保存接受稽核 `output/verify/nvda_saved_acceptance_20261119_022344.json` 為 `PASS`，內部一致性和
TXT 披露均為 `PASS`，但它只驗證保存身份、欄位、候選逐列重建和確定性損益公式。行情品質閘門仍為
`all_blocked`：OI 生效日未知 172、quote condition 未核實 172、價差過闊 38、入場價低於內含價 26。
共同決策仍是 `NO_TRADE`；模型機率未校準，不能稱為已驗證勝率或可成交建議。

本次工作階段的 quote replay 預覽為 0 個配對、40 個未標籤；合併彙總為 3,040 筆觀察、0 筆結果標籤、
`not_calibrated`。更新後的 NVDA 跨日比對仍是 11/17 對 11/18 的 12 個共同 `conId`，同日新增快照
不會被錯當成新交易日；完整比較檔為 `output/verify/nvda_cross_session_comparison_20261117_20261118.json`。

目前執行次序：

1. 下一個不同美東交易日 RTH，以同一 `conId` 和新格式再收集一次，做只讀 replay 預覽；
2. 取得具明確生效日的 OI 和可保存的 OPRA quote condition，否則維持品質閘門；
3. 抽樣核對 172 列的 bid／ask、內含價、Greeks／IV 來源、交付股數及報告引用；
4. 完成人工複核後才可套用結果標籤，累積足量非重疊標籤後才做校準；
5. 在上述證據完成前維持 `NO_TRADE`、不自動下單、不宣稱勝率。

本批新增及相關回歸共 **60 passed**，只有第三方 `eventkit` 事件迴圈棄用警告；`py_compile` 和
`git diff --check` 通過。
