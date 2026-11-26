# 美股期權系統可靠性審計

**更新日期：2026-11-05**  
**審計範圍：IBKR Paper、RTH 即時快照、期權鏈排名、資料來源及回歸測試**

## 審計結論

系統仍未達到可以把模型結果稱為「已驗證勝率」或自動交易建議的程度。現時可把它視為只讀的研究和候選篩選工具。整體可信交易決策完成度約為 **55–60%**：資料來源、合約識別、單位轉換、品質閘門和報告一致性已有實作，但歷史結果校準、獨立數值基準、提前行使及完整執行品質仍未完成。

## 2026-11-05 IBKR Paper RTH 驗收

### 跨到期日排名

驗收檔案：

- `output/cross_ticker_rankings/paper_20261105_2255_aapl_after_fix.json`
- `output/cross_ticker_rankings/paper_20261105_2255_aapl_after_fix.md`

本次使用 `127.0.0.1:4002`，只讀、不下單，沒有要求 what-if 保證金：

| 項目 | 結果 |
|---|---:|
| IBKR market-data type | 1（Live） |
| RTH gate | 通過 |
| AAPL 現價觀察值 | 348.94 美元 |
| 到期日 | 2026-12-11、12-18、12-24、2027-01-15 |
| 到期日天數 | 36、43、49、71 個日曆日 |
| 成功快照 | 4/4 |
| 候選列 | 512 |
| forecast context | 4/4 |
| expected value 覆蓋率 | 0/512（因此沒有已驗證 EV 建議） |
| 執行狀態 | `execution_blocked=true` |

所有到期日都符合預設的至少 30 日範圍；本次沒有把當天到期日帶入計算。

排名現在按 `long_call`、`long_put`、`short_call`、`short_put` 各自排序。輸出明確寫入 `within_strategy_only` 及 `scores_not_comparable_across_strategies`。因此同一合約在 long 和 short 出現相同品質分數，代表資料品質排序，不代表兩個策略的利潤相同，也不代表其中一個是交易建議。所有 40 個輸出排名列均為 `diagnostic_only`。

### 報價品質探針

驗收檔案：

- `output/rth_evidence_sessions/paper_20261105_2255_aapl_after_fix_quality_v3.json`

結果：

- 連線、Live type 1 及 RTH gate 通過。
- 12/12 抽樣合約使用 `reqMktData(snapshot=True)`，沒有使用 `AllLast` tick-by-tick。
- 12/12 snapshot quote status 為 available。
- 12/12 的 `quote_condition_source` 為 `not_available_from_reqMktData`。這是 IBKR 此 API 表面的欄位限制，不能解讀為「報價條件正常」。
- 沒有再出現探針先前的 IBKR 321（snapshot 不接受 generic ticks）或 300（找不到 ticker）錯誤。
- AAPL 日內 15 分鐘 K 線成功取得 4 根，來源為 IBKR `reqHistoricalData`，並要求 RTH。
- 四個期限的波動率曲面均成功建立；資料點數為 66、68、58、62。

期權鏈的 Greeks/IV 覆蓋率約為 72.6% 至 100%。2027-01-15 有 17 個合約使用本地計算 fallback；這些列會保留 `local_calculator_fallback` 來源，不能當作 IBKR 原始模型值。所有鏈的 OI 數值有觀察值，但 IBKR ticker 沒有提供 provider as-of 時間，因此 OI freshness 仍是未知；這會阻止執行資格。

## 本輪已修正

1. snapshot quote quality probe 固定傳入空的 generic tick 清單。IBKR 不接受 `snapshot=True` 配合 generic ticks。
2. 事件 2104、2106、2107、2119、2158 被正確分類為 market-data farm 狀態通知，不再把有效 snapshot 誤報成請求錯誤；真正的請求錯誤仍會保留。
3. 新增回歸測試，確認 snapshot 只請求一次、沒有 AllLast，並確認 farm 狀態通知不會污染 quote 結果。
4. Module 27 的 NaN `lastPrice` 仍會回退到 bid/ask 中間價；舊格式且完全沒有合約乘數的輸入只作明確標記的 `legacy_standard_assumed` 兼容，會加入警告。正式 IBKR 快照必須有明確 multiplier，缺失時仍不得視為執行合約成本。
5. quote replay labeling 在 CLI 明確提供 `--contract-multiplier` 時，會把該值同時傳給品質閘門和 P/L 標記，避免前置檢查錯誤地把可驗證的測試資料判成 multiplier missing。
6. CLI 說明加入完整的「美股期權分析系統」標題，修復 help 輸出與測試契約不一致。

## 測試結果

完整套件：

```text
723 passed, 1 skipped, 5 warnings in 93.60s
```

與本輪修改直接相關的測試也已通過：IBKR snapshot、quote quality、cross-ticker ranker/runner、Module 27 及 Paper replay labeling。5 個 warning 沒有造成測試失敗；其中 eventkit 的 event-loop deprecation warning 仍屬環境相依事項。

## 仍未完成的可靠性項目

1. `probability_of_profit`、觸及機率和模型信心仍是模型輸出，沒有足夠的歷史 option quote replay、到期結果標籤及校準資料，不能稱為歷史勝率。
2. Cross-ticker ranker 現時是 quality diagnostic heuristic；expected value 覆蓋率為零時不應輸出「最大利潤」或「最高性價比」結論。
3. IBKR snapshot 沒有 quote-condition 和 OI provider as-of 欄位；報告必須維持 unavailable/unknown，而不能補值或重複引用同一時間觀察值。
4. 仍需用可信數值基準獨立驗證 Black-Scholes、American CRR、Greeks、IV inversion、put-call parity、日曆日／交易日基準及單位轉換。
5. 標準合約與 adjusted contract 的 deliverable、提前行使、assignment risk 尚未完整納入候選排名。
6. 仍需建立足夠的 Paper/RTH entry/exit replay，完成 purged CV、embargo、概率校準及報告置信區間。

## 後續處理順序

1. 為所有正式報告加入同一套 `model_result`、`execution_eligible`、`diagnostic_only` 三層輸出，禁止診斷分數被摘要稱為建議。
2. 建立獨立定價和 Greeks benchmark，加入 American exercise、股息、利率及合約 deliverable 測試。
3. 保存同步的 quote、OI、IV、Greeks、underlying timestamp 和來源鏈，修正 OI as-of 可用性不足時的報告提示。
4. 累積多個 RTH entry/exit snapshot，完成 outcome labels、概率校準和 walk-forward 驗證。
5. 驗證 short call、short put、vertical spread 及 assignment/margin 情境後，才重新評估是否可以提高可信決策完成度。


## 2026-11-06 continuation

### Independent numerical validation completed

`calculation_layer/model_benchmarks.py` now provides an independent reference
implementation and acceptance suite. It does not call the production pricing
formulas when generating the reference values. The run
`output/model_benchmarks_20261106.json` reports **33 passed, 0 failed** for:

- European Black--Scholes call/put values with and without continuous
  dividends;
- European delta, gamma, theta, vega and rho, including published units;
- put-call parity;
- IV inversion round-trip from an independently generated 31% call price;
- CRR American call convergence without dividends and American put lower-bound
  / early-exercise sanity;
- standard multiplier and premium-to-contract cost units; and
- calendar time remaining before and after same-day 16:00 ET expiry close.

This is an arithmetic and model-behaviour gate. It does not establish
empirical probability calibration, quote truth, synchronized timestamps,
adjusted deliverables, or assignment outcomes.

### 2026-11-06 IBKR Paper retest

Artifacts:

- `output/cross_ticker_rankings/paper_20261106_followup_aapl.json`
- `output/cross_ticker_rankings/paper_20261106_followup_aapl.md`

One client connected to Paper Gateway `127.0.0.1:4002`. Market-data type 1
(Live) and RTH were available. The AAPL stock snapshot had no positive quote
after the wait, so the scan stopped before requesting option chains. The
artifact records `status=blocked`, zero candidates, zero ranked rows, and four
expiry-specific `underlying_quote_unavailable` errors. This confirms the new
preflight behaviour prevents an invalid zero strike centre from causing a
large, unusable chain fetch.

The farm notifications observed during connection are operational state
messages. They are not market prices, and they are not evidence that the
underlying quote was valid. The run remained read-only and submitted no order.

### Updated completion assessment

The independent deterministic model gate is now complete for the covered
cases. The overall system is still **partially implemented and not fully
validated (approximately 55--60% for a trustworthy trading-decision goal)**.
The remaining percentage is dominated by empirical rather than formula work:
historical outcome collection and calibration, synchronized IBKR quote/OI
provenance, adjusted deliverable and assignment handling, American valuation in
the four-strategy comparator, and full Traditional Chinese localization of
legacy detail sections. Because the current live retest lacked an underlying
quote, it produced no new ranking evidence and does not increase the empirical
validation percentage.

### Assignment and deliverable gate added on 2026-11-06

The four-strategy comparator now invokes the existing Module 29 assignment-risk
logic for every short call and short put. It retains the model row for
inspection, but execution eligibility requires the context needed for the
actual obligation:

- short call: explicit covered-share status or margin authorization;
- short put: explicit cash-secured status or available assignment capital;
- standard or adjusted deliverable status; and
- assignment / early-exercise assessment using moneyness, time value, expiry
  distance and available ex-dividend data.

High assignment or early-exercise risk blocks execution. Medium risk, unknown
coverage or capital, missing deliverable data, and missing ex-dividend evidence
remain `review_required`. Short-leg contractual EV is also reported as
`assignment_adjusted_expected_value_per_contract`; this is a transparent risk
penalty and is not a calibrated probability.

The change has regression tests for unauthorized short legs, an authorized
cash-secured short put with a declared standard deliverable, a covered short
call with high assignment risk, and an adjusted contract with a missing
deliverable. Account-specific IBKR margin what-if data is not fabricated: a
caller must pass `account_context` before a short leg can become execution
eligible.

## 2026-11-06 工作交接更新

### 本輪目的

本輪不是追求一個看似精確的分數，而是把「四種單腿策略的快速掃描」和
「可否相信、可否執行」分開。完整目標是：掃描使用者指定到期日的全部行使價；
未指定到期日時只掃描 30–90 個日曆日；按 long call、long put、short call、
short put 各自排名；顯示 Delta、權利金／收取權利金、資金需求、損益平衡、最大
損益邊界、模型 POP／觸及機率、流動性和資料品質；任何資料閘門未通過時只輸出
`diagnostic_only`，不把它寫成勝率或交易建議。

### 新增修正

1. IV 求根過程的 Black–Scholes 詳細輸入、試探價格和驗證訊息降到 DEBUG。
   最終收斂 IV 和異常最終值仍保留在 INFO/WARNING。測試確認 0.10% 及 500%
   試探值不會再被當成正式市場 IV 顯示。
2. 新增策略專用的 `comparison_cost_per_contract`。Long 使用 ask 權利金支出；
   Short Put 使用行使價乘合約乘數的指派資金代理；Short Call 使用現價乘合約
   乘數的覆蓋股份／保證金代理。`entry_credit_per_contract` 仍獨立表示收到的
   權利金。代理值不是 IBKR margin what-if，也不會解除執行閘門。
3. `DataFetcher` 新增 `initialize_optional_clients=False`。跨到期日只讀掃描和
   scanner service 共用唯一 IBKR 連線，不再於啟動時建立或驗證 Yahoo v2、Finnhub、
   FRED、Finviz、RapidAPI、Alpha Vantage、Massive。只有真的進入歷史資料降級路徑
   才可使用本地 yfinance，並保留降級紀錄。

### 測試與實測證據

| 範圍 | 結果 |
| --- | ---: |
| 獨立定價／Greeks／IV benchmark | 33/33 通過 |
| IV、排名、資源控制回歸組 | 82 通過；後續成本／client 測試組 46 通過 |
| 報告、公式、provider、波動率及資料品質組 | 214 通過 |
| IV 日誌專項測試 | 1 通過 |

完整 repository pytest 隨後為 **732 passed, 1 skipped, 5 warnings**，耗時
91.96 秒。5 個 warning 是 eventkit event-loop 及 FastAPI `on_event` 生命週期
棄用提示，沒有測試失敗或計算／資料斷言錯誤。

上述測試各有一個既有 `eventkit` event-loop deprecation warning，沒有測試失敗。
Benchmark 只證明覆蓋案例的數值運算，不能證明 IBKR 報價真實性、同步時間或歷史
盈利率。

### IBKR Paper 驗收結果

#### 可用的完整快照（v2）

`output/cross_ticker_rankings/paper_20261106_strategy_rank_v2.json/.md` 使用一個
Paper client（`client_id=1624`）連線 `127.0.0.1:4002`，Live type 1，掃描四個期限
（2026-12-11、12-18、12-24、2027-01-15），共 520 候選。診斷 EV 有 496/520，
可執行 EV 為 0/520。原因包括 OI provider as-of 不可用、snapshot API 沒有
quote-condition、股票報價和 option model underlying 不是已知同步時間。所有輸出
均為 `diagnostic_only`，不可稱為「最高勝率」或「最大性價比交易」。

針對成本欄位的離線重算檔為
`output/cross_ticker_rankings/paper_20261106_strategy_rank_v2_cost_rechecked.json/.md`。
它只重算已保存快照的 debit/credit/capital 欄位，沒有重新連 IBKR；檔案內明確標示
為歷史重算，不能當成現時行情。

#### 最新阻擋驗收（v3）

`paper_20261106_strategy_rank_v3.json/.md` 使用另一個單一 client
（`client_id=1646`）。IBKR 沒有在等待期間提供正的 AAPL 股票報價，系統在期權鏈
請求前停止：0 候選、0 排名、4 個 `underlying_quote_unavailable`。沒有用 Yahoo 或
其他外部價格補值，也沒有下單。這是正確的阻擋結果，不能當成行情排名。

#### 連線／資料來源問題

v2 的歷史 AAPL 請求收到 IBKR Error 162，訊息指出另一個 IP 的 TWS session 已連線；
系統記錄 IBKR 失敗後才使用 yfinance 取得 200 日歷史資料。這不代表兩個來源可以
互換。檢查時本機只有一個 `ibgateway` 行程；2104/2106/2107/2158 是 farm 狀態
通知，不是價格，也不是成功的行情值。

### 尚未完成及風險

1. 仍需在 IBKR 有正股票快照的 RTH 時段重新跑無到期日命令，驗證 30–90 日預設和
   全行使價掃描。
2. OI as-of、quote-condition、股票／期權同步時間仍受 IBKR snapshot 表面限制，
   不可用觀察時間自行補造。
3. Short Call/Put 的資金代理仍不是帳戶保證金或 assignment 結果；需 account
   context、deliverable、ex-dividend 和 what-if 證據。
4. 歷史 option quote replay、entry/exit labels、滑價／成交重播、purged/embargo
   out-of-sample calibration 尚未足夠，因此 POP、觸及機率和信心仍不是歷史勝率。
5. 詳細舊模組仍有英文欄位，完整繁體中文化尚未完成。

### 後續順序

1. 解決 Gateway/TWS session/IP 衝突，於 RTH 只用一個 Paper client 重跑。
2. 保存同步 quote、OI、IV、Greeks、underlying timestamp、conId、multiplier 和
   adjusted deliverable，重跑獨立公式審計。
3. 對短倉加入帳戶資金／覆蓋股份及 margin what-if 證據後，才可由診斷轉 review。
4. 累積非重疊 option outcome labels，執行 purged/embargo walk-forward 校準。
5. 完成報告詳細欄位繁體中文化，才重新評估「可信交易決策」完成度。

### 進度判定

數值模型閘門和核心診斷排名已完成覆蓋案例；整個可信交易決策工程仍約 **55–60%**。
主要欠缺是實證校準、供應商時間／OI 證據、adjusted contract／assignment lifecycle、
帳戶執行條件及詳細報告本地化。這一輪保持只讀，沒有提交任何訂單。

## 2026-11-06 final verification and handoff

### Scope

This handoff verifies the default expiry path, artifact metadata, and the distinction between IV solver diagnostics and observed market data. It does not claim that a diagnostic ranking is a historical win rate or an executable trade recommendation.

### Code changes verified

- The cross-ticker runner now writes top-level `status=completed` and the exact `expirations` list after a successful ScannerService result.
- A blocked no-expiry run now records one complete expiry error object per ticker. It never falls back to the nearest expiry or a Yahoo/yfinance expiry list.
- Nested Black?Scholes calls used by American pricing and Greeks no longer emit validation warnings for IV solver-bound trial values. The IV solver labels an unbounded/non-converged result as a bounded diagnostic IV and explicitly says not to use it as market IV.

### Full regression gate

```text
734 passed, 1 skipped, 5 warnings in 91.94s
```

The five warnings are existing eventkit/FastAPI deprecation notices. No test failure or numerical/data assertion failure occurred. Targeted scan/IV tests passed (13), and American pricing/IV/local fallback tests passed (10). Python compilation passed for changed modules.

### IBKR Paper RTH no-expiry acceptance

Artifacts:

- `output/cross_ticker_rankings/paper_20261106_no_expiry_default_recheck2.json`
- `output/cross_ticker_rankings/paper_20261106_no_expiry_default_recheck2.md`
- `output/cross_ticker_rankings/paper_20261106_no_expiry_default_recheck2.log`

One Paper client (`1577`) connected to `127.0.0.1:4002`. Market-data type 1 and RTH passed. IBKR listed and the runner selected exactly these four expiries in the default 30?90 calendar-day window: 2026-12-11 (36 days), 2026-12-18 (43), 2026-12-24 (49), and 2027-01-15 (71). All 4/4 option snapshots completed.

The artifact contains `status=completed`, 512 candidate rows, 5 compact ranked rows, diagnostic EV on 182/512 rows, and execution-eligible EV on 0/512 rows. Every row is `diagnostic_only`; the output must not be described as the best strike, highest probability, or a trade authorization. The live underlying observation was AAPL 343.685 USD.

Quote coverage varied materially by expiry (two-sided quote counts: 0, 64, 13, 14 for the four expiries). This variation is preserved in provenance. IBKR still does not expose quote-condition evidence or OI provider-as-of in this snapshot surface, and synchronized stock/option model timestamps are not established; the execution gate correctly remains blocked.

### Log finding and resolution

The first post-change live capture still printed values such as `0.1252%` and `500.00%`. Source tracing showed that the values were not quoted IV: nested American pricing and Greeks calls re-enabled Module 15's default validation log while processing solver-bound trial volatility. Those calls now suppress the duplicate validation log, while the numerical quality gates remain active. The second capture log contains no low/high trial-volatility warnings of that form.

### Evidence status

The merged Paper evidence remains 21 batches, 2,820 observations and 0 labeled outcomes. Therefore POP, touch probability, model confidence and expected value remain uncalibrated scenario estimates. The new run improves expiry and logging verification only; it does not increase empirical calibration completeness.

### Remaining work order

1. Resolve Gateway/TWS session/IP conflicts and repeat a single-client RTH capture with synchronized underlying, option quote, IV, Greeks and OI timestamps, conId, multiplier and deliverable.
2. Re-run independent formula and contract audits on that synchronized snapshot, including intrinsic/extrinsic, breakeven, payoff bounds, IV unit lineage, American bounds and calendar/trading-day metadata.
3. Collect non-overlapping option quote replay entry/exit labels and run purged, embargoed, out-of-sample calibration before changing probability wording.
4. Add account-specific margin/what-if, covered-call and cash-secured-put evidence, adjusted deliverables, dividend and assignment/early-exercise lifecycle checks.
5. Finish detailed Traditional Chinese report localization and rerun all consistency checks.

## 2026-11-06 contract-universe coverage recheck

The IBKR chain audit found and corrected a provenance distinction. `reqSecDefOptParams`
is a theoretical strike description; `reqContractDetails` is the actual contract
universe for the requested expiry. The previous coverage comparison treated every
sec-def-only strike as a missing tradable contract. The corrected audit records both
sets, reports sec-def-only strikes as a structure diagnostic, and only counts a
missing Call or Put side when the strike exists in the actual contract-details set.
`full_strike_coverage` is true only when both sides are returned for every actual
contract strike.

Regression coverage now includes an actual one-sided contract omission and a strike
present only in sec-def. The targeted coverage/ranking tests passed **56 tests** with
one existing eventkit warning.

The corrected Paper RTH artifact is
`output/cross_ticker_rankings/paper_20261106_coverage_fix_recheck2.json` (Markdown
companion has the same stem). One Paper client (`1867`) connected to
`127.0.0.1:4002`; the AAPL underlying observation was about `$343.48`. The default
path selected 2026-12-11, 2026-12-18, 2026-12-24 and 2027-01-15, all inside the
30–90 calendar-day guardrail. Four snapshots completed with 1,164 candidates.
Actual contract coverage was `all_available` for all four expiries and actual
missing-side count was zero. Sec-def-only strike counts were 68, 29, 102 and 34.

The execution gate remains blocked. OI provider-as-of, quote-condition and proven
stock/option synchronized timestamps remain unavailable in this IBKR snapshot
surface. Ranking rows therefore remain `diagnostic_only`; POP, touch probability,
confidence and EV are not empirical win rates.

The full repository gate after the correction is:

```text
737 passed, 1 skipped, 5 warnings in 89.81 seconds
```

The warnings are existing eventkit/FastAPI lifecycle deprecations. The remaining
work order is unchanged: collect synchronized provenance, rerun independent formula
and contract audits, gather non-overlapping outcome labels for purged/embargoed
out-of-sample calibration, add account-specific short-leg margin and assignment
evidence, and finish detailed Traditional Chinese localization. The trustworthy
trading-decision goal remains approximately **55–60%** complete.

The trustworthy trading-decision target remains approximately **55?60%** complete. Arithmetic and diagnostic ranking are substantially covered; provider provenance, empirical calibration, account execution evidence, lifecycle rules and full localization remain open.


## 2026-11-06 final work-window handoff

Purpose: establish a trustworthy, read-only US equity-options analysis path. When no expiry is supplied, the system must use listed expiries 30 to 90 calendar days away, scan every actual IBKR contract strike, rank long call, long put, short call and short put separately, and preserve quote, contract, timestamp and execution-gate provenance. Model POP, touch probability, confidence and EV remain scenario estimates until outcome labels and out-of-sample calibration support them.

Latest Paper acceptance artifact:

- output/cross_ticker_rankings/paper_20261106_coverage_fix_recheck3.json
- output/cross_ticker_rankings/paper_20261106_coverage_fix_recheck3.md

One IBKR Paper client (1898) connected to 127.0.0.1:4002 with live market-data type 1. The run was read-only and submitted no orders. Four of four snapshots completed, with 1,164 candidates across 2026-12-11, 2026-12-18, 2026-12-24 and 2027-01-15. All are inside the 30-90 day default window. Actual contract coverage was complete for both Call and Put sides; sec-def-only strikes are retained as a provenance diagnostic and are not counted as missing tradable contracts.

Each strategy had 291 candidates. The compact Top 3 output is strategy-scoped and scores are not comparable across strategies. Execution-eligible EV was 0/1,164; diagnostic model EV was 948/1,164; every row was diagnostic_only and execution_blocked was true. Missing OI provider-as-of, quote-condition, synchronized stock/option timestamps, and account-specific short margin/assignment evidence remain the reasons for the block.

Final repository test gate:

```text
737 passed, 1 skipped, 5 warnings in 90.90 seconds
```

Exit code was 0. The five warnings are existing eventkit/FastAPI deprecation notices. Passing tests demonstrate code-path and numerical benchmark coverage; they do not prove provider truth, quote synchronization or historical profitability.

Remaining work order:

1. Resolve Gateway/TWS session or IP conflicts and capture synchronized stock, option, IV, Greeks, OI, quote-condition, conId, multiplier and deliverable timestamps with one client.
2. Independently recompute intrinsic/extrinsic value, breakeven, payoff bounds, IV units, American bounds and calendar/trading-day metadata for each selected contract.
3. Collect non-overlapping option quote-replay entry/exit labels with costs, slippage, expiry and assignment handling; run purged, embargoed out-of-sample calibration.
4. Add account-level margin what-if, covered-call, cash-secured-put, adjusted-deliverable and early-exercise evidence.
5. Complete detailed Traditional Chinese localization and rerun citation and consistency checks.

Completion remains approximately 55-60 percent for the trustworthy trading-decision objective. The system stays diagnostic_only and NO_TRADE until the provider, calibration and account-execution gates pass.

## 2026-11-06 第一批整合修復續驗

入場價格共用解析器已收緊為 long 只用 ask、short 只用 bid；缺少對手價時不計入入場成本、breakeven 或 EV，並拒絕未知方向。主流程傳入 Module 27 的期限項目也帶有 ask/bid 要求，不能再由 mark/last 後備產生期限分數。Module 26 移除了缺值 Greek、固定 IV、共用 Call IV、缺失權利金及缺失天數的後備輸入；合約 Greeks/IV 不完整時比較結論暫停並回傳 REVIEW。報價入口、Module 26/27 與報告管線針對性回歸 52 passed；全套 pytest 754 passed、1 skipped、5 個既有 deprecation warnings（100.00 秒）。

Paper 唯讀連線產物：`output/cross_ticker_rankings/paper_20261106_connectivity_smoke.json`。單一 client 1898 成功連接 `127.0.0.1:4002`，取得 AAPL 快照及 24 個 IBKR 到期日元資料後已斷線；沒有送單。此時不在 RTH，market data type 是 Frozen（2）；快照來源時間未知、`realtime_eligible=false`、`quote_usable_for_execution=false`。這是連線和元資料檢查，不構成盤中報價驗收或交易建議。

後續仍需於 RTH 使用一個 Paper client 取得具來源時間的同步股票/期權行情與合約資料，再獨立核算候選合約公式；累積非重疊期權結果標籤後做 purged/embargoed 樣本外校準；補齊帳戶保證金、覆蓋/擔保資金、交割物與指派證據；完成繁體中文報告檢查。以上通過前，系統仍維持 `diagnostic_only` / `NO_TRADE`；目前工作進度不應上調先前約 55–60% 的整體可信決策目標估計。
