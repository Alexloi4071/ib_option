# Option Decision System Progress Handoff

> Historical engineering handoff. The status in this document is dated and
> superseded. Use `docs/README.md`, `docs/FIX_LOG_WP0.md`, and the current G-task
> records for present policy and implementation status.

## Prior Handoff 2026-11-16 (Historical checkpoint)

本文件記錄 2026-11-16 的工作快照。下方連結和結果是當時證據，不代表現行狀態；
現行登記見 `FIX_LOG_WP0.md` 與當前 G 任務紀錄。下方歷史數目和「已完成」宣稱不可當作本日驗收。

- 本地 22:31:56–22:37:16，以一個唯讀 Paper client 掃描 AAPL：4 個 30–90 日內列出的
  到期日、602 張合約／1204 列策略，650 列有診斷 EV，0 列可覆核／執行推薦。
- 合併保存資料 **2852 observations**，**0** 筆已標籤結果；沒有經驗勝率或校準放行。
- 已修復 Theta／Vega 尺度、損益重扣 Theta、逐合約觀察／中斷保存；全鏈後另修本地
  補算股價、股息重複訂閱和利率來源，單合約補驗及來源離線驗證通過，原完整掃描未回填。
- 最新完整回歸 865 通過、1 跳過、6 個依賴警告，101.17 秒；其後利率來源修復的聚焦
  回歸 24 通過、2 個依賴警告，8.17 秒。原始 109／109 獨立數值基準範圍未擴大。
- Natenberg 命名 PDF 實為 Jay Kaeppel；已撤銷該書覆蓋宣稱並加來源警告，未完成全書
  重讀。五組同名 DataFetcher 方法待審查；利率來源的實際生效路徑已修正。
- P1／P2／P3 尚未結案；OI 日期、quote condition、交付內容、Theta 提供者日基準、
  輸入適用性及正式跨日驗收仍待處理。Finviz 基本面恢復不等於正式財報介面完成。
- 所有本批行情訂閱／連線均已結束。先接續盤外數值、來源和四策略整合，正式 RTH
  僅驗收具體缺口；不以多 client 或重跑同一快照代替進度。

## Current Handoff 2026-11-19 (Authoritative)

At Hong Kong 2026-11-19 03:03 (US Eastern 2026-11-18 14:03), one read-only
Paper client completed a Live/RTH NVDA `2026-12-31` capture. The batch saved
86 contracts and 172 complete four-strategy candidates; no order or what-if
request was sent. The user report is
`output/NVDA/report_NVDA_20261119_030350.txt` and all candidates remain
diagnostic-only because the execution-quality gates are not satisfied.

The canonical Paper replay archive now contains 36 source batches and **3384 observations**
(3384 unique observation IDs), with 0 labeled outcomes. The earlier authoritative
counts of 2852 and 3212 were stale checkpoints and have been superseded by
the saved archive and empirical report. This count is collection coverage
only; it does not provide calibrated win rates, provider price truth, OI
effective dates, or OPRA quote conditions. The corrected reconciliation
`output/paper_rth/reconciliation_current.json` is `consistent`: the source
inventory matches the merged artifact and there are 0 duplicate analysis IDs.
All candidates remain execution blocked by the stated evidence gates.

## Historical Archive (Reference Only)

Updated: 2026-10-27

## Implementation Follow-Up 2026-10-27

The previously open ranking forecast gap is now implemented. Cross-ticker
ranking accepts a `TICKER:EXPIRY` forecast context and the default read-only
path builds one per key from daily OHLCV (Module 18) plus the nearest available
option IV, then runs Module 42 for that expiry horizon. Candidate rows retain
the key, status, source, and provenance. A missing provider or insufficient
series is recorded as `unavailable`; no cross-ticker or cross-expiry forecast
fallback is allowed. The older 2026-10-26 ranking artifact remains unchanged
and is correctly labelled historical pre-fix evidence.

The complete seven-issue work register is now: document/runtime reconciliation;
historical-IV policy; ranking/EV/forecast provenance; Paper replay and timing
gates; configurable intraday/VWAP/ORB and RTH guards; strict persistence and
reconciliation; and read-only IBKR/account/SKYH/VZ evidence. Code paths and
focused tests cover each group. Remaining work is explicitly acceptance-gated
(provider OI-as-of and quote condition, Live RTH intraday feed, reviewed
same-contract labels, and any human review), not hidden as completed.

Book transfer remains an auditable nine-book register. The mapped rules are
called by runtime modules and their status appears in every report, but this
does not mean every chapter is implemented: each entry lists `partial` or
`external_blocked`, runtime modules, validation state, and remaining work. The
runtime does not parse the PDF/Markdown corpus directly, and book attribution
cannot increase confidence or override market-data gates.

Hull, Hilpisch, and *Option Pricing: A Simplified Approach* now also have
explicit runtime rule IDs (`OPT_PRICING_001`, `OPT_NUMERIC_001`, and
`OPT_EARLY_EXERCISE_001`) in the report register. They remain `partial` because
chapter-level coverage and empirical acceptance are not complete.

Verification on 2026-10-27: the complete Python suite passed **543 tests** with
5 existing dependency/framework deprecation warnings. The keyed forecast,
book-coverage, intraday/ORB, report, and ranking regressions pass; no Gateway
connection, order API, or long-running scanner was used in this verification.

## IBKR And TradingView Data Assessment 2026-10-27

The user's OPRA + Network A/Network B/Network C subscriptions are the correct
base entitlement set for US equity/ETF options: OPRA covers US option-exchange
top-of-book, Network A covers NYSE, Network B covers NYSE American/BATS/ARCA/IEX
and regional venues, and Network C covers NASDAQ. The official IBKR market-data
pricing page
(`https://www.interactivebrokers.com/en/pricing/market-data-pricing.php`)
confirms those exchange mappings. The four subscriptions are
therefore not missing from the current data path.

A fresh narrow read-only Live/RTH probe on `127.0.0.1:4001` (type 1, RTH=true)
returned AAPL `2026-11-20 340C` bid/ask `12.75/13.10`, exchange provenance,
IV/IBKR model Greeks, volume `1064`, and call OI `14820` from
`ibkr_ticker_callOpenInterest`. `open_interest_as_of` was absent. A correctly
qualified `AllLast` tick-by-tick quote-condition request returned IBKR Error
`10189` and zero conditions, with the adapter retaining the normal
`ibkr_reqMktData_snapshot` fallback. This reproduces the prior probe and
separates entitlement coverage from an unsupported API field surface. No order,
what-if, cancellation or scanner was used.

The current blockers are consequently: unsupported/unexposed quote conditions,
missing provider OI-as-of/freshness, real wide/mark-only liquidity in names such
as SKYH, and intermittent HMDS intraday bars. Numeric OI, IV and Greeks remain
usable only with their source and freshness limitations preserved. The IBKR API
documentation warns that not all tick types are available for all instruments
and that the API only delivers fields exposed by TWS
(`https://interactivebrokers.github.io/tws-api/tick_types.html`).

TradingView's official MCP documentation
(`https://www.tradingview.com/mcp/docs`) documents the OAuth 2.1 endpoint
`https://mcp.tradingview.com/mcp`; access is included in Essential and above, so
Premium qualifies. The Beta toolset provides historical OHLCV (1m-1M, up to
5,000 bars), single-timeframe technical ratings, screener/symbol data, news,
fundamentals, documents, calendars and watchlists, with approximately 100 calls
per minute per user. It does not document an option-chain/OPRA quote, option IV,
OI, Greeks, quote-condition or broker-order tool, so it cannot replace IBKR's
option execution-quality path.

TradingView Terms of Use section 3
(`https://www.tradingview.com/policies/#terms-of-use`) further limits market
data to display-only use and explicitly prohibits automated trading,
algorithmic decision-making, risk-management programs, machine-driven
processing, derived products and unapproved redistribution/commercial API use.
Premium alone does not grant a non-display license. MCP is therefore not wired
into ranking, EV/forecast, labels, persistence, portfolio risk or execution. It
can only be a separate manual/display-only research aid unless TradingView and
the relevant data providers give written permission for non-display use.

## Implementation Follow-Up 2026-10-26

The analysis pipeline now treats intraday timeframe as configuration rather
than a hard-coded one-minute requirement. The default technical context is
15-minute bars, with 30-minute and one-hour Phase 8 fallbacks; daily bars remain
the structural trend context. ORB coverage is calculated from the actual bar
interval, and reports retain the selected bar size/source. One-minute bars are
therefore optional execution-timing data, not a prerequisite for technical
analysis.

Modules 34-37 are now executed before strategy recommendation. Module 34 uses
daily OHLCV volume profile; Module 35 accepts only real trade/tick rows;
Module 36 uses the selected intraday OHLCV windows; Module 37 uses IBKR
shortable fields. Missing provider fields remain `unavailable` and are shown
as such in reports, rather than being represented as zero or `unknown` after
the fact.

Book transfer reporting now covers all nine declared references. Each book is
classified as `partial`, `external_blocked`, or another explicit status with
runtime modules, validation state, and remaining work. The local `book/`
corpus is still not read at runtime; source attribution remains explanatory
metadata and cannot raise confidence. Lopez de Prado calibration remains
disabled in user-facing reports until reviewed, non-overlapping labels and the
validation gate are present.

## Current Position 2026-10-26

Document control: this block is the authoritative current handoff. The
2026-10-22 position block below is retained as historical reference only.

### Evidence Reconciliation

`output/paper_rth/reconciliation_current.json` is `consistent`: 2,700
canonical observations, 0 labels, 0 duplicates, 19 inventory files, 18
canonical source batches, one diagnostic-only source, and no mismatches. The
separate `live_market_data_acceptance` result is `not_accepted`; reconciliation
success does not imply executable market-data quality. The latest Live/RTH
artifact is valid session evidence but remains execution-blocked.

### Live Gateway And SKYH

The latest read-only SKYH RTH capture is
`output/live_rth/live_20261026_133100_skyh_rth_followup.json`, with collection
`output/live_rth/collection_20261026_133100_skyh_rth_followup.json`. IBKR
reported `Live/type 1` and `is_rth=true`; the run used the same
`SKYH 2026-11-20` contract identity and fetched 8 contracts. It produced 16
ranked/captured rows, all `execution_blocked`/`diagnostic_only`, with 0/16 EV
coverage. Greeks/IV and exchange provenance were complete, but quote condition
was 0/8, fresh OI was 0/16, and ranking forecast volatility was 0/16. The
earlier premarket Frozen capture remains diagnostic-only and no order API was
called. Preview-only quote replay returned `matched=0` and left all 16 rows
unlabeled because every entry was execution-blocked; no label was applied.

The current SKYH report is
`output/SKYH/json/report_SKYH_20261026_214352.json`, with matching post-fix
snapshot, flow, and pending-review artifacts. All four are strict-JSON
parseable with no non-finite literals. It is `NO_TRADE`/`WAIT`,
`execution_ready=false`, critical option-data quality, and Live/type 1/RTH.
ATM IV is 49.72% versus 30-day HV 26.51% (IV/HV 1.876). Local observed-IV
history has 2 points, still below the 200-point gate; IV Rank/Percentile remain
`null`, and the HV proxy is not used as IV history. The earlier
`report_SKYH_20261026_185242.json` is retained as a historical false-positive
example (`IV Rank=100%` from an HV proxy) and is not evidence for a trade.

The 2026-10-26 RTH account probe
(`output/live_rth/ibkr_fx_conversion_probe_20261026_133100_skyh_vz_status_rth.json`)
shows 15 positions and one option: short `SKUU 2026-11-20 20C`. It reports
Live/type 1/RTH, available FX context, and 100% held-option Greeks coverage.
There is no VZ option position; VZ is closed for current portfolio purposes.
Older VZ reports and pending review records remain archival and were not
altered or approved.

### Intraday And Cross-Ticker Follow-Up 2026-10-26

The short read-only Live/RTH ranking at
`output/cross_ticker_rankings/live_20261026_2226_aapl_msft_skyh.json` covered
AAPL, MSFT, and SKYH for `2026-11-20`. IBKR reported Live/type 1/RTH and all
three underlying snapshots were available. It collected 444 candidates and
ranked 20 diagnostic rows; expected-value coverage was 0/444 and every row
remained execution-blocked. AAPL had 90/90 two-sided option quotes and MSFT
119/124; SKYH had 5/8, with 5 wide-spread rows and 3 mark-only rows. Quote
condition and provider OI-as-of were unavailable for every chain, so the
execution gate correctly kept even the liquid AAPL/MSFT candidates out of an
executable set. The run was read-only and did not submit, modify, cancel, or
what-if any order. Its collection batch is
`output/live_rth/collection_20261026_2226_aapl_msft_skyh.json`.

Technical analysis is present in the complete reports and is not the sole
reason for `NO_TRADE`: the latest AAPL report was directionally Bullish with
Medium confidence, while SKYH had daily Neutral/intraday Hold with Low
confidence. The latest SKYH Module 42 forecast was available (40.09%, Medium)
in the full analysis, but the cross-ticker ranker has no ranking-level forecast
context and therefore correctly reports 0/444 forecast inputs rather than
reusing an unrelated snapshot or inventing one.

The Live Gateway 1-minute historical-bar probe timed out for AAPL, MSFT, and
SKYH (IBKR historical request timeout/162; the `ushmds` farm was reported
broken). A 12-second AAPL real-time-bar probe also returned 0 bars. Phase 8
therefore skipped current-session VWAP/ORB; Module 24 still used its available
daily/15-minute yfinance fallback as diagnostic technical context. No
current-session VWAP/ORB signal is execution evidence until the IBKR intraday
feed or a separately timestamped, approved source is restored.

### Artifact Integrity And Runtime

The strict inventory contains 6,281 JSON files; 2,488 are invalid under strict
parsing, including 2,336 of 2,797 historical/test `report_*.json` files. The
new RTH SKYH report/snapshot/flow/review artifacts are strict-valid with no
non-finite literals. The two older SKYH snapshots and one AAPL flow file still
contain `NaN` by design; historical artifacts are untouched and excluded.
`OptionSnapshotStore` and `OptionFlowHistoryStore` convert non-finite values to
`null` and write with `allow_nan=false`; the combined snapshot/flow regression
set passed 19 tests.

The exact `.venv3135` uses Python 3.13.5 with runtime requirements and the
test-only dependencies from `requirements-dev.txt`; `pip check` passes. An
additional `.venv` (Python 3.13.7) is used for the long full-suite run. The
checked-in Python 3.9 `option` venv was not changed. Web UI remains deferred.
All IBKR activity was read-only; automatic order submission, modification,
cancellation, and what-if requests remain disabled.

### Work-Item Status

1. Document/code reconciliation: completed; stale 2026-10-22 claims are now
   explicitly historical, and the new RTH artifacts are reflected here.
2. Historical-IV policy (Modules 18/23): implemented and tested; old reports
   may still contain the prior false IV Rank and are not rewritten.
3. Ranking and expected-value quality gates: implemented and exercised across
   AAPL/MSFT/SKYH; all 444 candidates remain diagnostic-only because quote
   condition, provider OI-as-of, and ranking-level forecast inputs remain
   unavailable despite Live/RTH market data.
4. Paper replay and timing/session gates: implemented; outcome labeling remains
   preview-only until a later executable same-contract exit exists.
5. VWAP/ORB and RTH guards: implemented; no prior-session bars are used to
   create current-session acceptance. The IBKR 1-minute historical/realtime
   feed currently returns timeout/zero bars and needs a Gateway entitlement or
   adapter follow-up.
6. Reconciliation, strict parsing, and snapshot/flow persistence: reconciliation
   is consistent; historical invalid inventory is documented; future snapshots
   and flow artifacts are guarded against non-finite JSON values.
7. IBKR Live/account evidence: read-only Live/RTH socket and position identity
   are verified; VZ is absent and SKUU is the only option position. Held-option
   Greeks are complete in Live; Paper held-option Greeks remain unverified.
8. SKYH analysis and environment: the post-fix Live/RTH run completed 30/30
   steps and produced strict-valid `NO_TRADE` artifacts. Runtime environments
   are Python 3.13.5 (`.venv3135`) and supplemental 3.13.7 (`.venv`).
   Ranking/replay/snapshot/reconciliation tests passed 87; volatility/Greeks/
   EV/report/validation tests passed 146.
   The default full suite passed 535 tests and had one environment-dependent
   failure because Paper port 4002 was unavailable; the same full-analysis
   smoke explicitly using Live port 4001 passed 1 test and reached 30/30.

### Verification Result 2026-10-26

`compileall`, `git diff --check`, and `pip check` passed. The only full-suite
failure is `test_full_analysis_smoke_test` under the default Paper setting when
no Paper Gateway is listening on 4002; it is not a calculation assertion. The
explicit Live 4001 rerun passed without order submission. Existing strict-JSON
inventory failures and deprecation/line-ending warnings remain documented and
were not hidden. The additional short Live/RTH ranking completed successfully;
the direct intraday feed probes were read-only and returned timeout/zero-bar
diagnostics as recorded above.

### Next Work In Order

1. RTH same-contract recapture is complete and archived; keep it diagnostic-
   only until execution-quality gates pass.
2. Obtain provider OI-as-of and quote-condition/OPRA evidence without inferring
   unavailable fields, then exercise the new keyed forecast context in a fresh
   RTH batch. Exchange provenance is complete for the current 8-contract batch.
3. Restore or replace the IBKR RTH intraday-bar path, with explicit source,
   timestamp, and session validation before enabling VWAP/ORB execution use.
4. Review the new per-ticker/expiry Module 42 coverage in a fresh ranking
   artifact; do not copy a forecast into unrelated candidates.
5. Capture a later executable same-contract exit and inspect every replay skip;
   do not apply labels without reviewed approval. Calibration remains disabled.
6. Complete SKYH human review only when the user makes a current decision;
   VZ needs no current-position review because it is closed.
7. Verify Paper held-option Greeks once a Paper option exists and decide whether
   any broker margin-delta evidence is required; no what-if call was made.

No long-running scanner/daemon was started in this follow-up. Any future
long-running scan must be announced with its mode, tickers, expiry, interval,
run limit, and stop method before launch.

## Historical Archive (Reference Only)

## Historical Position Checkpoint 2026-10-22 (Reference Only)

Historical document control: this block was authoritative only on 2026-10-22.
It is retained for evidence history and does not override the 2026-10-26
current handoff above.

Latest Live/RTH ranking and collection:
`output/live_rth/live_20261022_rth_acceptance_followup.json` and
`output/live_rth/collection_20261022_rth_acceptance_followup.json`. IBKR Live
Gateway `127.0.0.1:4001` (client id 1889, API server 176) reported Live/type 1
and `is_rth=true`; all four AAPL/MSFT x `2026-11-20`/`2026-12-18` keys were
fetched once with no errors. Underlying prices were AAPL `$344.44` and MSFT
`$533.01`. The run returned 792 candidates, 20 ranked rows, 756/792 EV
coverage, and 20 captured observations. It remains read-only and execution-
blocked; this is diagnostic evidence, not calibrated or performance evidence.
Its market-data timestamp is 2026-10-21 17:16 UTC / 13:16 US Eastern.

Across 396 quote rows, two-sided quotes and exchange provenance are each
396/396. IBKR model Greeks/IV cover 324/396; local IV/Greeks fallback covers
72/396, with no local calculation failures. Quote-condition availability and
provider `open_interest_as_of` are both 0/396. Ranking forecast volatility is
absent and all ranked rows retain IV fallback provenance. The quote-condition
probe at `output/live_rth/quote_condition_probe_20261022.json` reproduced IBKR
Error 10189 for unsupported AllLast tick-by-tick data. It retains the normal
reqMktData snapshot fallback without fabricating quote conditions.

The latest Live account/FX probe is
`output/live_rth/ibkr_fx_conversion_probe_20261022_acceptance_followup.json`:
15 positions, HKD base, USD/HKD 7.84683, available margin, and complete
IBKR Greeks for both held options (100% delta/gamma/vega/theta coverage).
No order was submitted. The latest read-only reconciliation is
`output/live_rth/reconciliation_20261022_acceptance_followup.json`, consistent
with the canonical 2,700-observation Paper baseline, 0 labels, and 0 mismatches.
Python strict JSON parsing passed for the new artifacts and the VZ report/review.
The current VZ report is `NO_TRADE`/`WAIT` with `execution_ready=false`,
critical option execution quality (51.7% wide-spread rows), and a
`pending_review` record. Human disposition remains open; no trade approval is
implied by the Live account connection or ranking output.

The previous and current Live collections are merged in
`output/live_rth/collection_20261022_rth_acceptance_pair.json`: 40 observations,
0 duplicate IDs. Preview-only one-day replay matched 0 and left all 40
unlabeled, as the captures are only 15 minutes apart. No labels were applied.
The related regression set passed 207 tests in 45.58s with five existing
deprecation warnings. `git diff --check` passed with existing line-ending
notices. No order, modify, cancel, or what-if API was called.

The apparent scan hang was also isolated to Windows logging: the DataFetcher
FileHandler inherited CP950 while the calculation modules emit Unicode status
markers. The handler now uses explicit UTF-8; a fresh handler smoke test passed
and the related 31-test subset passed. This removes traceback noise and does not
change the remaining data-quality gates.

Timing: the latest Live/RTH timestamp is 2026-10-21 17:16 UTC / 13:16 US
Eastern. The next one-day replay observation cannot be captured before
2026-10-22 17:16 UTC / 13:16 US Eastern and must still be during US RTH. After
that session is available, collection and preview/reconciliation should take
roughly 10-20 minutes. This is not a full acceptance ETA: provider OI-as-of/OPRA
access and a ranking forecast-volatility source remain unresolved, the VZ review
needs a human decision, and empirical/calibration acceptance requires enough
reviewed executable outcomes across sessions.

The 2026-10-19 ranking artifact stores `underlying_prices={}` but predates the
runner's per-ticker `underlying_price_context` fields, so it does not preserve
why each stock snapshot was unavailable. The current runner records its status,
source, and reason. Only last, market price, or a valid two-sided midpoint can
be used as current underlying price; prior close and option-model `undPrice`
remain diagnostic-only. An early 2026-10-20 read-only probe ran while the
Gateway listener was unavailable and returned WinError 1225. A follow-up check
found the Paper Gateway process listening on `127.0.0.1:4002` (the Live port
`4001` was closed). The system's read-only `IBKRClient` then connected
successfully on `4002`, reported API server version 176, synchronized the
managed account, and disconnected cleanly outside RTH with market-data type 2
(`Frozen`). This confirms the API socket path; it does not create new RTH
acceptance evidence. The local `.env` now explicitly selects
`IBKR_USE_PAPER=True`, and the default setting is Paper when no mode is
configured. Live remains opt-in through `IBKR_USE_PAPER=False` or `--live`.
The subsequent Paper-only data smoke test (2026-10-20 09:14 UTC) read the
managed account and four positions, returned an available AAPL stock snapshot
(`339.87`, IBKR last) and 23 AAPL option expirations, then disconnected. The
snapshot was captured outside RTH under Frozen market-data type 2; its timestamp
is local capture time, not a provider quote timestamp. The session was read-only:
no orders were submitted or modified.

Live Gateway smoke test (2026-10-20 09:17 UTC) was then run explicitly against
`127.0.0.1:4001` with `mode=live` and `readonly=True`. The TCP listener and API
handshake succeeded with server version 176; one managed account synchronized
14 positions, including one VZ option position. AAPL returned an available IBKR
last of `339.80`, and 23 option expirations were returned. This capture was
also outside RTH with market-data type 2 (`Frozen`), so it verifies the Live
socket/account/data path but is not RTH acceptance evidence. The session was
disconnected cleanly, with no order submission, modification, cancellation, or
what-if request. The checked-in local `.env` remains explicitly Paper; use the
CLI `--live` flag for Live reports and `--paper` for Paper reports.

Live and Paper use the same read-only calculation/report pipeline. Differences
come from the selected Gateway/account and the data entitlement/session state:
Live exposes the real account's positions, balances, margin and permissions;
Paper exposes the paper account's simulated portfolio and buying-power context.
Market quotes, Greeks, IV, option chains and expirations can be the same when
both sessions have the same subscriptions and are captured at the same time,
but they can differ by entitlement, delayed/frozen status, account permissions,
snapshot timing and liquidity. Reports must retain the mode, account context,
market-data type and RTH flag; a Paper report must not be presented as Live
execution evidence, and a Frozen/Delayed capture must not be presented as a
live quote even when the Gateway is Live.

Live account verification on 2026-10-21/22 returned 15 positions, including VZ
`2026-10-30 45C` and short SKUU `2026-11-20 20C`. Held-option IBKR model Greeks
were complete for both positions (delta/gamma/vega/theta coverage 100%, source
`ibkr_snapshot`). Account-summary margin was available in HKD; the USD-only
option-risk scope had no out-of-scope currencies. No order, cancellation,
modification, or what-if request was made. The Paper account still has no option
positions, so Paper held-option Greek coverage remains unverified.

The product scope is US equities and US equity options in USD. FX, USD/JPY,
HKD/JPY conversion, and non-US holdings are out of scope. Web UI work remains
deferred while formulas and calculation accuracy are prioritized.

Runtime entry points: `main.py --ticker <SYMBOL> --paper` remains the primary
single-ticker complete-analysis CLI. Cross-ticker option ranking runs through
`scripts/run_cross_ticker_rank_scan.py`. The hourly session wrapper
`scripts/run_hourly_rth_scan_session.py` currently calls the legacy
`scripts/run_long_call_scan.py` and then its quote-replay workflow. Both scan
CLIs now choose the next future standard monthly expiry when `--expiration` is
omitted; the NYSE calendar adjusts holiday expirations. The old 2026-07-31 and
2026-07-17 defaults were removed from both launchers. The scheduled long-call
batch now uses a timestamped log filename and preserves historical logs. A
current dry run resolves to `2026-11-20`. Runtime dependencies are declared in
`requirements.txt` for Python 3.13.5. The checked-in `option` virtualenv is
Python 3.9 and lacks required runtime packages, so it is not a valid launch
environment; the system Python used for validation has the declared IBKR
packages available.

Gateway upgrade smoke test on 2026-10-19: Paper Gateway `127.0.0.1:4002`
connected successfully with API server version 176 and one managed account.
The capture was outside RTH (`is_rth=false`, market-data type 2/Frozen), and
the client disconnected. The first probe exposed Error 321 from default
open/completed-orders synchronization in Gateway API Read-Only mode; no order
was submitted. `IBKRClient.connect()` now requests the library's `readonly`
connection mode. The follow-up connected with API server version 176 without
those order-query errors, returned one managed account, and
disconnected cleanly. Unit verification passed 11 tests. Gateway connection
compatibility is verified; market-data/RTH collection remains a separate gate.
The connection failure was a mode/port mismatch, not an RTH restriction. The
running Gateway was Paper (`tradingMode=p`) with a listener on `4002`, while
the local `.env` omitted `IBKR_USE_PAPER`; the previous default therefore
selected Live port `4001`. `DataFetcher` now resolves the explicit Paper mode
to `4002`. Socket-level failures also probe the standard API ports and include
any alternate listener in `IBKRClient.last_error`; no automatic Live-to-Paper
switch is performed.

Report-integrity audit on 2026-10-19: the latest AAPL report
(`output/AAPL/json/report_AAPL_20261019_161541.json`) parses as valid JSON but
is not evidence of clean live inputs. Its option chain source is `yfinance`,
while the stored coverage summary claimed 100% IBKR model-IV coverage; the
stored Module 15 volatility parameter (`0.786742...`) also differed from the
ATM-IV repricing input (`0.01`). The report path now preserves chain/IV and
estimated-quote provenance, excludes non-IBKR/fallback values from IBKR model
coverage, blocks estimated bid/ask from execution diagnostics, preserves zero
calendar DTE, and checks Module 15 input synchronization. Rebuilding the
summary from that artifact now emits `WARN` for the stale stored provenance and
parameter mismatch; it must not be treated as a trade-ready report.
An additional AAPL artifact, `output/AAPL/json/report_AAPL_20261019_231947.json`,
is truncated and fails JSON parsing at the unfinished `discrete_dividends`
field. Its cause is unknown; it is not a valid report and must not be consumed.
`output_layer/report_generator.py` now writes report JSON atomically, with a
regression test that verifies a failed write preserves an existing report and
cleans its temporary file; it also strictly parses the completed temporary JSON
before publishing it, rejecting non-standard `NaN`/`Infinity` values. A strict-
JSON inventory scan found 2,336 invalid files among
2,781 `report_*.json` outputs (1,810 under `output/test`, 526 in ticker
folders). The default parser would accept 67 non-standard `NaN`/`Infinity`
values, so they are counted as invalid here.
The newest invalid outputs are dated 2026-10-19, before the guard was added.
These historical files remain untouched; the inventory count does not measure
the guarded writer's failure rate.

Latest operational checkpoint:

- American-CRR fallback IV/Greeks, 252-day theta, 1-vol-point vega, USD-only
  risk scope, EV gates, and broker contract identity persistence are implemented
  and regression-tested.
- The 2026-10-22 Live/RTH follow-up used AAPL/MSFT and expiries
  `2026-11-20`/`2026-12-18`; each of four ticker-expiry keys was fetched once.
  It produced 792 candidates, 20 ranked rows, 750/792 EV coverage, and 20
  captured observations. Underlying snapshots are available from
  `ibkr_stock_last` (AAPL `$344.08`, MSFT `$532.695`). All rows remain
  execution-blocked/diagnostic-only: quote condition 0/396, OI as-of 0/396,
  fallback IV/Greeks 81/396, exchange provenance present 396/396, and forecast
  volatility absent. Six rows had local calculation failures. No order was
  submitted.
- A current Live quote-condition probe at
  `output/live_rth/quote_condition_probe_20261022.json` reproduced IBKR Error
  10189 (`AllLast` tick-by-tick unsupported); the reqMktData fallback was kept
  and quote condition remains unknown. The timestamp in the ranking artifact is
  2026-10-21 17:01 UTC (13:01 US Eastern), despite the workstation-date filename.
  The next replay observation must be at least 24 hours later and in RTH.
- The read-only Live account/FX probe at
  `output/live_rth/ibkr_fx_conversion_probe_20261022.json` returned 15 positions,
  available HKD base-currency margin and USD/HKD conversion, and complete IBKR
  Greeks for both held option positions. FX expansion is diagnostic only; the
  product risk scope remains US options in USD. No order was submitted.
- Read-only reconciliation at
  `output/live_rth/reconciliation_20261022.json` is `consistent`: 2700 Paper
  observations, zero labels, zero duplicates, and no mismatches. New Live,
  collection, probe, and reconciliation JSON artifacts pass strict parsing.
- The canonical merge remains
  `output/paper_rth/collection_20261019_all_replay_merged.json` with **2700
  observations**, zero duplicate IDs, and zero labels. It contains 18 canonical
  source batches; the inventory has 19 files because
  `collection_20261014_rth_accuracy_audit.json` is diagnostic-only. The
  empirical report is `output/paper_rth/empirical_20261019_all_replay.json` /
  `.md`: 2700 observations, 0 labeled samples, `insufficient_labeled_samples`,
  and `not_calibrated`.
- Preview-only replay is
  `output/paper_rth/label_preview_20261019_all_replay.json`: 28 preview matches,
  2672 unlabeled, and no applied labels. There are 2234 entry quote blockers,
  10 exit quote blockers, and 428 rows without a matching exit. The 28 preview
  matches are older pairs (2026-10-05 to 2026-10-13/14 and 2026-10-13 to
  2026-10-14); none uses the 2026-10-19 batch as an executable exit. These are
  workflow diagnostics, not performance results.
- The latest surface artifact remains
  `output/paper_rth/term_structure_surface_quality_20261015.json`; AAPL and
  MSFT fit two expiries, but quote conditions, provider OI as-of, and ranking
  forecast-volatility provenance remain unavailable.
- Live account synchronization returned 15 positions, including VZ
  `2026-10-30 45C` and short SKUU `2026-11-20 20C`. Held-option IBKR model
  Greeks were complete for both positions (delta/gamma/vega/theta coverage
  100%, source `ibkr_snapshot`). Account-summary margin was available in HKD;
  USD-only risk had no out-of-scope currencies. The Paper account still has no
  option positions, so Paper held-option coverage remains unverified.
- The current Live VZ report is
  `output/VZ/json/report_VZ_20261022_000801.json` with review record
  `output/VZ/reviews/review_VZ_20261022_000801.json`. Strict JSON parsing passes.
  It is `NO_TRADE`, `WAIT`, `execution_ready=false`, `pending_review`, and
  calibration `disabled`. Option-chain model Greek/IV coverage is 100%, but
  31/60 rows are wide-spread and 9/60 are mark-only; OI as-of and quote
  condition are both 0/60. `candidate_greeks_incomplete` remains a portfolio
  warning and broker margin delta was not requested. Report-level session
  provenance is now guarded for future reports; this artifact predates that
  writer change.
- Provider limitations are recorded: Finviz was blocked after bounded retry,
  direct FRED failed and used the local cache (5.09%), Alpha Vantage company
  overview is premium-only, and one Finnhub candle request returned 403.
- Latest full local suite: **506 passed**, 0 failed, with 5 deprecation
  warnings in 19m03s, including the report blocker/calibration regressions. The focused
  report-summary and reconciliation-audit set passed **41 tests** in 1.60s.
  Both scan CLI help commands and the long-call dry run passed; the Paper
  Gateway connection smoke test passed 11 focused tests. `compileall` passed.
  On 2026-10-20, the reconciliation CLI default was changed to a non-dated
  `reconciliation_current.json` path to avoid writing fresh results under an
  obsolete dated filename. The 2026-10-20 focused report-summary,
  reconciliation, and review-reference set passed **44 tests** in 1.74s;
  `py_compile` and `git diff --check` passed (with existing LF/CRLF notices).
  The 2026-10-20 follow-up report, ranking, IBKR helper, and quote-quality set
  passed **118 tests** with one existing event-loop deprecation warning;
  `git diff --check` passed with the same line-ending notices.
  The 2026-10-22 report-provenance, summary/final-plan, Paper replay/ranking,
  and IBKR quote/Greek/margin focused set passed **190 tests**, with one
  existing event-loop deprecation warning. `py_compile` and `git diff --check`
  passed. The follow-up Live capture, quote-condition, account/FX,
  strict-JSON, reconciliation, and focused regression check passed **216 tests**
  in 6.03s, with four existing FastAPI deprecation warnings. These checks
  validate data paths and governance, not calibrated probabilities or
  profitability evidence.

Report contradiction audit on 2026-10-20: among 2,781 historical
`report_*.json` files, 445 pass strict JSON parsing. Two historical VZ reports
contain `TRADE` with a non-ready final plan and timing/portfolio blockers; 29
historical reports contain active calibration fields even though the canonical
Paper merge has zero labels and calibration is disabled. The affected files
remain untouched. New JSON/TXT generation now clears stale calibration claims,
labels Module 22 `live_ready` as ranking mode, and reconciles blockers into a
single `NO_TRADE` result with synchronized final-plan status. Focused regression
verification passed **72 tests** with one existing event-loop deprecation
warning; synthetic VZ/AAPL contradiction checks passed.

Current audit and work items:

0. **Report calculation integrity - guarded, not issue-free.** Formula and
   provenance regression checks pass. The new Live VZ report parses as strict
   JSON and is correctly `NO_TRADE`/`execution_ready=false`, while the older
   AAPL report remains a degraded premarket/yfinance snapshot and a separate
   2026-10-19 artifact remains malformed. The atomic writer now parses its
   temporary output before publishing and future reports include report-level
   IBKR/session provenance. A strict-JSON inventory found 2,336 invalid
   historical/test files; none was modified.

1. **Evidence reconciliation - consistent.** The refreshed read-only audit
   `output/paper_rth/reconciliation_current.json` reports 2700
   observations, 0 labels, 0 duplicates, 19 inventory files, 18 canonical
   batches, one diagnostic-only file, no unmerged sources, and no mismatches.
   This validates artifact/document counts, not market-data quality.
2. **Live/RTH same-contract batch - collected, quality-gated.** The 2026-10-22
   AAPL/MSFT four-key collection is Live/RTH and has valid underlying prices
   plus exchange provenance for all 396 quote rows. It remains diagnostic-only
   because quote conditions, OI as-of, fallback reliability, and
   forecast-volatility gates are incomplete. Collect a later same-contract
   observation no earlier than 2026-10-22 17:01 UTC (at least 24 hours after the
   current capture) and only in RTH; replay remains preview-only.
3. **Replay - preview only.** The current preview has 28 older quote-replay
   matches and 2672 unlabeled rows; the canonical merge has zero labels. Skip
   reasons are 2234 entry quote blockers, 10 exit blockers, and 428 missing
   later exits. No match uses the 2026-10-19 batch as a valid exit; do not apply
   labels without row-level review and explicit approval.
4. **OI / OPRA quote-condition quality - unresolved.** OI values are present,
   but `open_interest_as_of` is unavailable and freshness is `unknown`; the
   current IBKR AllLast probe returns Error 10189 and `reqMktData` does not
   expose quote conditions. No OPRA condition was inferred.
5. **Held-option Greeks - Live verified, Paper unverified.** The Live account
   returned two option positions and complete IBKR Greeks for both. The Paper
   account still has zero option positions, so its held-option Greek path remains
   unverified.
6. **Term structure / surface / forecast volatility - partially complete.**
   The two-expiry AAPL/MSFT fit succeeded, but ranking has no forecast-
   volatility source and uses `iv_fallback` where usable. These provenance
   fields remain separate.
7. **Human manual review - pending.** The VZ review record remains
   `pending_review` with no reviewer or approved terms.

Phase implementation versus acceptance:

- **Phases 0-4:** Implemented for audited calculation paths. Model probabilities
  remain distinct from empirical outcomes; calibration is intentionally off.
- **Phase 5:** Timing and lifecycle fields are integrated into diagnostics,
  reports, final plans, and Paper snapshots. Multi-session trigger/exit evidence
  is still pending.
- **Phase 6:** Read-only portfolio risk, broker margin context, and Live
  held-option Greeks are verified. Paper held-option coverage remains
  unverified; currency risk is limited to USD by scope.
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

The core analysis, ranking, review, Paper collection, and reporting paths are
implemented, but operational acceptance is incomplete while the later
same-contract capture, human review, and provider/account evidence gates remain
open. The former percentage estimates had no defined weighting method and are
not used as completion criteria. Calibration, win-rate claims, and automatic
order submission remain disabled until reviewed, executable outcome labels
satisfy the validation gate. No order was submitted.

Next work, in order:

1. After 2026-10-22 17:01 UTC and during US RTH, capture a later AAPL/MSFT
   four-key batch to satisfy the one-day same-contract replay horizon; inspect
   current-price source, quote-condition availability, OI as-of status, exchange
   provenance, and fallback counts.
2. Collect a later same-contract Live/RTH batch only after quote and underlying
   gates pass; run preview-only replay and inspect every skip reason.
3. Validate every new report and collection artifact with strict JSON parsing;
   retain the malformed historical inventory as-is and do not consume it.
4. Determine whether IBKR or another entitled feed can supply provider OI as-of
   and OPRA quote-condition provenance. Keep unavailable fields unknown.
5. Keep ranking forecast volatility separate from IV fallback and do not enable
   EV/calibration claims until provenance and labeled validation pass.
6. Complete one human VZ review and verify persisted report/final-plan
   synchronization. Do not apply labels without explicit reviewed approval.

## Historical Archive (Reference Only)


## End-of-Day Handoff 2026-09-16

Today's completed work:

- Added daily Paper batch persistence, cross-day merge, duplicate `analysis_id` detection, and error preservation.
- Added descriptive empirical validation reports from labeled Paper snapshots, with JSON/Markdown output and calibration readiness gating.
- Connected hourly RTH runner support through `--collection-batch` so session close can emit empirical reports.
- Added pending review reference creation and integrated it into the three main report-generation paths.
- Added report metadata support for review status/path/audit version.
- Added review decision persistence for approved, modified, and rejected decisions while preserving original recommendations.
- Added Web UI endpoints `GET/POST /api/review` for review loading and decision submission.

Verification completed today:

- Focused scheduler/snapshot/report/runner/manual-review regression sets passed.
- Latest combined review and report checks: 43 passed.
- Web UI review API checks: 2 passed.
- Main/report/manual-review Python compilation passed.

Current implementation estimate: approximately 86%.

Next session priority:

1. Add a small Web UI review panel consuming `/api/review`.
2. Run a controlled Paper RTH scanner end-to-end test using refreshed option-chain snapshots.
3. Connect approved review records to final trade-plan display and persistence.
4. Add OPRA quote-condition/exchange provenance and IBKR margin API work after Paper validation evidence is collected.

Automatic order submission remains disabled. Calibration remains blocked until sufficient labeled Paper observations include both profit and loss outcomes.

## Checkpoint 2026-09-17

Added the Web UI manual-review panel in `web_ui/templates/index.html`. It consumes `GET/POST /api/review`, loads persisted records, shows the original recommendation separately from approved terms, and submits approved, modified, or rejected decisions with reviewer attribution. The API request model now uses a safe per-request default for modifications.

Verification: 32 focused Phase 7-9/review tests passed; Python compilation and `git diff --check` passed.

Next implementation priorities are a controlled Paper RTH scanner end-to-end run using refreshed option-chain snapshots and approved-review integration into final trade-plan display and persistence. OPRA quote-condition/exchange provenance and IBKR margin API work remain after Paper validation evidence. Automatic order submission and probability calibration remain disabled.

## Scanner Checkpoint 2026-09-17

Cross-ticker ranking now carries `snapshot_source`, `market_data_type`, and option-chain quality into each ranked candidate. It handles the DataFrame payload produced by `DataFetcher.get_option_chain()` as well as normalized list payloads. The DataFetcher IBKR branch calls `get_option_chain_snapshot()` before ranking. A controlled dry-run of `run_hourly_rth_scan_session.py` produced a Paper/IBKR scan command and session JSON with no order events; it is orchestration verification, not live market evidence. 23 focused scanner/review/Paper tests passed.

The remaining scanner validation requires IBKR Gateway connectivity during RTH. Approved review terms are still not merged into the final trade-plan display/persistence.

Paper Gateway validation completed 2026-09-17: direct IBKR snapshot retrieval succeeded on `127.0.0.1:4002` for AAPL `2026-11-20` (34 calls, 34 puts, 94.12% model Greeks/IV coverage, 64 two-sided quotes). The connection was outside RTH and frozen market-data type 2 with no liquidity ticks, so the result is a successful data-path smoke test rather than executable RTH evidence. No orders were submitted. A full analysis attempt was stopped after Finviz entered its blocked-source retry loop; this does not invalidate the isolated IBKR snapshot path.

RTH evidence completed later the same day: Paper Gateway client id 18 reported RTH `True` and market-data type 1. The refreshed AAPL `2026-11-20` snapshot returned 68 calls and 68 puts with 100% model Greeks/IV coverage, 68 two-sided quotes, 68 liquidity ticks, and 3 wide-spread rows. Four-strategy ranking produced 136 candidates and 8 ranked rows with IBKR snapshot provenance. No orders were submitted. This completes the controlled RTH scanner validation for one ticker/expiry; multi-ticker and approved-review trade-plan integration remain.

Multi-ticker extension also completed: client id 19 fetched AAPL and MSFT once each for `2026-11-20`, producing 724 candidates and 12 ranked rows with IBKR snapshot provenance. AAPL coverage was 100%; MSFT was 83.51% with 57 wide-spread rows. Underlying price snapshots were unavailable, so the chains were not center-filtered. This is governance/data-path evidence only; execution gating remains required. Approved-review trade-plan integration was completed in the 2026-09-22 checkpoint below.

## Checkpoint 2026-09-22

Approved-review trade-plan integration is now complete. Report generation carries the review reference into the summary input. Approved and modified records apply reviewer terms such as strike, expiration, quantity, entry, target, and stop to `final_trade_plan`; rejected records force `WAIT` and add `review_blocker`. The plan preserves `review_status`, reviewer attribution, and applied fields. Focused verification passed: 14 tests across final-plan, report-reference, and manual-review persistence suites.

The next work item is post-validation data quality: OPRA quote-condition/exchange provenance and IBKR margin API integration, with focused execution-gate tests. Calibration remains blocked pending sufficient labeled Paper outcomes, and automatic order submission remains disabled.

Continuation 2026-09-22: Added exchange provenance (`bid_exchange`, `ask_exchange`, `last_exchange`) and quote-condition retention to IBKR option snapshots and normalized diagnostics. Added read-only IBKR account-summary margin capture and attached it to portfolio risk when the client is connected. Focused quote/diagnostic/margin tests passed: 16; compilation passed. Next step is live Paper validation of provenance coverage and execution blocking for non-firm quotes.

Execution-gate continuation: contracts with missing exchange provenance or non-executable quote conditions are now blocked by quote-based payoff diagnostics. Focused verification passed: 17 tests.

Paper outcome schema continuation: labeled snapshots now preserve entry/exit basis, holding horizon, fees, slippage, gross P/L availability, and outcome cost coverage. Multi-day empirical reports can describe these fields while remaining `not_calibrated`. Focused scheduler/collector tests passed: 14.

Live Paper validation 2026-09-22: client id 27 connected successfully to `127.0.0.1:4002` with RTH=True and market-data type 1. Margin account summary was available in HKD. AAPL `2026-11-20` returned 84 calls/84 puts, 86.31% model Greeks/IV coverage, 144 two-sided quotes, 33 wide spreads, and 146 liquidity ticks. Exchange provenance was captured; quote-condition values were not populated, so condition-level evidence remains outstanding. No orders were submitted.

Quote-condition root cause: ib_insync `Ticker` does not expose OPRA condition fields for the current `reqMktData` snapshot path. This is a data-surface limitation rather than an incorrect field mapping. The system now records condition availability/source explicitly and does not label an unavailable condition as non-executable.

Current completion assessment 2026-09-22: approximately **82%** on a weighted implementation basis. Phase 0-4 audited paths are complete, Phase 5-8 are substantially integrated, and Phase 9 has collection, persistence, labeling, and reporting contracts but still lacks enough live multi-day observations for calibration. Post-Phase 9 provenance and margin work is partially implemented and still needs live coverage evidence.

Continuation: IBKR margin snapshots are now retained in final trade plans and option snapshots, with unavailable-data warnings. Calibration and automatic order submission remain disabled.

## End-of-Day Handoff 2026-09-15

Completed today:

- Verified IBKR Paper connectivity and AAPL option snapshots. IBKR returned 25 expirations; the snapshot path returned model IV/Greeks coverage, while non-RTH/frozen sessions correctly left liquidity quality degraded when volume/OI ticks were unavailable.
- Integrated entry/exit timing into quote diagnostics, report summaries, final trade plans, and Paper snapshots. Timing uses spread, IV rank, event/IV-crush risk, expiry distance, expected move versus breakeven, and theta.
- Integrated read-only portfolio risk after IBKR synchronization. Existing positions and the highest-ranked candidate feed Greeks impact, assignment capital, estimated margin, concentration, and risk blockers.
- Added Phase 7 cross-ticker workflow: screening normalization, single-fetch ticker/expiry snapshots, four-strategy candidate flattening, ranking, summaries, and `screen_and_rank` provenance.
- Added Phase 8 manual-review JSON persistence and ticker-scoped review paths.
- Added Phase 9 Paper RTH scheduler, snapshot persistence, outcome labeling, labeled-dataset extraction, descriptive outcome summaries, calibration readiness gating, batch persistence, and daily batch paths.

Verification completed today:

- Phase 5-8 regression set: 91 passed.
- Phase 9 snapshot/scheduler set: 8 passed.
- Compilation and `git diff --check` passed for touched modules.

Next session priority:

1. Connect the RTH scheduler to the existing hourly Paper runner output and write daily collection batches. The runner now accepts `--collection-batch` and emits empirical JSON/Markdown reports at session close.
2. Add batch loading and outcome-label workflow tests across multiple days, including duplicate analysis IDs and partial failures.
3. Add empirical validation reports using only `build_labeled_dataset()` output; keep calibration blocked until readiness criteria are met.
4. Complete Phase 8 review workflow integration with report references and reviewer decision persistence.
5. Run a controlled Paper RTH end-to-end scanner test for pre-screened tickers and selected expiries.

Governance and interpretation:

- Automatic order submission is the only execution capability intentionally disabled; Live/Paper analysis and manual-review workflows remain available.
- Calibration may be implemented when labeled data meets the readiness gate, but every report must show pre-calibration versus post-calibration metrics, sample counts, validation period, and uncertainty. It must not silently replace the prior model.
- Win-rate output may be shown as a predicted/estimated probability with its source, horizon, sample size, and confidence interval. It must not be presented as a guaranteed result or as empirically proven improvement without the required comparison.
- OPRA quote-condition/exchange provenance, open-interest freshness, self-calculated Greek labeling, and IBKR margin API integration remain post-Phase 9 work.

## Completed

- Created and maintained the execution plan in `OPTION_DECISION_SYSTEM_EXECUTION_PLAN_2026-09-09.md`.
- Added per-analysis runtime caches and fetch ledger in `data_layer/data_fetcher.py`.
- Cached stock info, option chains, historical data, expirations, risk-free rate, daily candles, intraday candles, IBKR intraday bars, dividend yield, discrete dividends, and historical IV.
- Added final fetch ledger to analysis raw data and calculation results.
- Routed Phase 8 direct IBKR intraday bars through `get_intraday_bars_cached()`.
- Module 24 reuses prepared historical data before requesting daily candles.
- Module 27 uses an expiry-keyed shared option-chain context. Initial expiry is reused; each additional expiry is fetched at most once.
- Module 39 exact held-contract refresh is cached per analysis and records refresh reason `position_chain_quote_incomplete`.
- Module 21 reuses prepared historical data. VWAP and ORB reuse one cached intraday payload.
- Confirmed Module 15/16 complete-analysis path does not repeat the same provider key when shared inputs are present.
- Added `tests/test_data_fetch_ledger.py` covering fetch/cache counts, reset behavior, market inputs, IBKR intraday bars, dividends, and historical IV.
- Completed the final complete-analysis provider call-site audit. EPS, dividends, dividend yield, discrete dividends, and dividend calendar now reuse the shared yfinance ticker/payload cache; no uncovered same-key provider read remains in the audited path.
- Added `calculation_layer/unified_contract_evaluator.py` and integrated it into quote-based payoff diagnostics for Long Call, Long Put, Short Call, and Short Put.
- Added `tests/test_unified_contract_evaluator.py` covering normalized payoff, breakeven, max profit/loss, MTM, Greeks sign, IV sensitivity, spread cost, data quality, and input validation.
- Extended `ExpectedValueEngine` with separate probability-of-touch and model/scenario probability-source fields; historical probability remains explicitly unavailable pending empirical collection.
- Added `holding_horizons_days` support to evaluate expected value and P/L at multiple pre-expiry horizons.
- Completed Phase 4 verification across expected value, calibration, purged validation, and report tests: 20 passed.
- Added initial Phase 5 timing gate with spread, IV rank, event IV-crush, expiry, and expected-move checks; all outputs retain manual-review requirement.
- Integrated timing results into quote-based single-leg pipeline diagnostics under `entry_exit_timing`.
- Started Phase 6 with read-only portfolio exposure aggregation (`portfolio_risk_evaluator.py`) and assignment-capital impact output.
- Extended Phase 6 output with estimated margin requirement and largest-position concentration.
- Added configurable risk-limit checks for absolute delta, concentration, and assignment capital; breaches block the review status.
- Started Phase 7 with provider-agnostic cross-ticker candidate ranking using expected value, data quality, and spread penalty.
- Added per-ticker ranking summaries with strategy counts and expiry coverage.
- Started Phase 8 with immutable manual-review audit records preserving original recommendations separately from approved terms.
- Added review-state validation; final decisions require an identified reviewer.
- Started Phase 9 with a read-only Paper RTH snapshot collector; snapshots remain explicitly unlabeled until entry/exit outcomes are recorded.
- Added IBKR position normalization into portfolio risk evaluation; Paper connection smoke test returned 4 positions and no orders were submitted.
- Established source-priority rule: IBKR API values take precedence; self-calculated values are fallback only with provenance.
- Added initial `ibkr_quote_quality.py` checks for delayed/frozen data, RTH state, crossed/one-sided quotes, spread width, and IV/Greeks provenance.
- Integrated quote quality into option-chain normalization; each contract now carries quality status, warnings, and spread percentage.
- Added quote age, open-interest age, and exchange provenance checks with stale-data warnings.
- Connected degraded quote warnings to single-leg execution gating; stale, crossed, and one-sided quotes are explicitly blocked.
- Paper RTH AAPL smoke test succeeded during market hours: IBKR returned 25 expirations, and the selected near-term expiry returned 47 calls and 47 puts with live RTH market-data type.
- AAPL chain normalization audit found 94/94 rows marked degraded because the chain snapshot did not include two-sided executable quotes; this confirms execution gating is working and that live quote subscription/refresh must run before ranking.
- Root cause confirmed: the audit used lightweight `get_option_chain()` metadata. `get_option_chain_snapshot()` is the existing streaming refresh path and should be the ranking input. This is the first task for the next session.
- Updated backlog: overall implementation is approximately 60%; Phase 5-9 and post-Phase 9 quality work remain partially complete as detailed in the execution plan.
- IBKR Paper connectivity verified successfully on `127.0.0.1:4002`; account positions and portfolio updates were received. No orders were submitted.

## Latest Verification

Paper snapshot follow-up (2026-09-15): AAPL connected successfully on
`127.0.0.1:4002` (client id 87). IBKR returned 25 expirations; the nearest
snapshot returned 13 calls and 13 puts with 100% model IV/Greeks coverage.
The session was frozen/outside RTH and no volume/OI liquidity ticks arrived,
so executable two-sided quote gating correctly remained degraded. The latest
expiration within the strict 90-calendar-day filter is `2026-11-20`;
`2026-12-18` is outside the boundary.

```text
36 passed, 1 warning
python -m py_compile main.py data_layer\\data_fetcher.py passed
git diff --check passed
Phase 3 focused verification: 18 passed
Phase 4 focused verification: 9 passed
Multi-horizon regression verification: 3 passed
```

Focused command:

```text
pytest -q tests/test_data_fetch_ledger.py tests/test_module27_expiry_choice_integration.py tests/test_pipeline_audit_fixes.py tests/test_provider_degradation_governance.py
```

## Files Touched

- `data_layer/data_fetcher.py`
- `main.py`
- `tests/test_data_fetch_ledger.py` (new)
- `docs/OPTION_DECISION_SYSTEM_EXECUTION_PLAN_2026-09-09.md`

Do not revert unrelated working-tree changes.

## Exact Next Work Order After Restart

1. Re-read this handoff and the execution plan.
2. Inspect `git diff` and confirm no unexpected changes.
3. Build the final provider call-site inventory for `main.py`, `data_layer/data_fetcher.py`, and calculation modules.
4. Check that every provider call in the complete-analysis path is either:
   - backed by a per-analysis logical-key cache, or
   - an explicit refresh with a recorded reason.
5. Add only focused spy/mock tests for any uncovered call path.
6. Run py_compile and the focused Phase 2 regression suite.
7. Update the execution-plan checkpoint.
8. Only after Phase 2 is explicitly marked complete, begin Phase 3 Unified Contract Evaluator.

## Do Not Do Yet

- Do not implement win-rate claims or probability calibration.
- Do not implement entry/exit timing expansion.
- Do not implement external stock scanner expansion.
- Do not add automatic order submission.
- Do not merge different expiry/period/interval logical keys merely to reduce calls.
- Do not perform provider refresh without a reason in the ledger.

## Phase 5 Continuation 2026-09-22

- Timing evaluation now reports IV rank/percentile, IV versus realized-volatility context, trend confirmation, entry-trigger state, stop/target references, theta and IV-crush exits, and short-premium roll-review conditions.
- Quote-based diagnostics now pass normalized contract Greeks into timing evaluation, restoring theta-aware gating when IBKR/model Greeks are available.
- Focused timing, diagnostics, final-plan, and report verification: 26 tests passed.
- Phase 5 estimated completion is approximately 95%; remaining work is populating richer trend/trigger fields from all live analysis sources and validating them with Paper RTH observations.

Phase 5 live-flow continuation 2026-09-22: Final analysis execution now enriches quote payoff timing after Module 24/ORB with technical direction and confidence, ORB trigger/stop/target levels, realized volatility, and event/crush context. The result is reattached to recommendations before Paper snapshot and report persistence. Focused verification: 34 tests passed; compilation and diff checks passed. Remaining work is multi-session Paper RTH evidence and outcome validation for triggers and exits.

Phase 5 Paper evidence contract 2026-09-22: Paper snapshots and labeled datasets now preserve timing context and summarize timing coverage (ready/wait, trigger availability, and roll rules) without calibration claims. Paper/timing/pipeline verification: 32 tests passed. Phase 5 implementation is complete; multi-session Paper RTH observations remain required for operational validation.

Phase 6 continuation 2026-09-22: IBKR positions now retain contract identity, market price/cost, and exposed model/position Greeks. Candidate notional is included in post-trade concentration when supplied, with before/after notional totals. Portfolio/margin/final-plan verification: 15 tests passed. Remaining work is live Greek coverage evidence and broker margin-delta integration where account data is reliable.

Phase 6 margin enrichment 2026-09-22: Account-summary margin values now flow through initial and candidate portfolio risk. The system reports read-only margin headroom before/after the conservative estimate, blocks negative headroom, and warns explicitly when broker margin values are unavailable. Portfolio/margin/final-plan verification: 17 tests passed.

Phase 6 Greek coverage continuation 2026-09-23: Portfolio risk now reports per-Greek coverage for option positions and warns when held or candidate option Greeks are incomplete. Missing Greeks no longer remain invisible as zero exposure. Portfolio/margin/final-plan verification: 18 tests passed; compilation and diff checks passed.

Live Paper Phase 6 evidence 2026-09-23: Paper Gateway read-only validation succeeded on `127.0.0.1:4002` (RTH true, market-data type 1). Four stock positions were correctly excluded from option Greek coverage after fixing IBKR `secType` mapping; margin account summary was available in HKD and headroom was within limits. No order API was called.

Post-fix verification: 19 portfolio/margin/final-plan tests passed; compilation and diff checks passed.

Phase 6 portfolio market-value continuation 2026-09-23: Position normalization now combines `ib.positions()` with `ib.portfolio()` by `conId`, preserving live market value and price for concentration/notional calculations. Paper validation returned four stock positions and approximately HKD 2.926M total notional, with no option positions. Focused portfolio/margin/final-plan/pipeline verification: 34 tests passed; no order API was called.

Phase 7 scanner governance continuation 2026-09-23: Expiry inputs are canonicalized before fetch deduplication, per-key fetch failures are retained, and quote-quality-blocked candidates remain visible as diagnostic-only rows with explicit ranking eligibility. Scanner/session verification: 14 tests passed; compilation and diff checks passed.

## Continuation Checkpoint 2026-09-22

- IBKR tick-by-tick quote-condition collection now uses explicit keyword arguments for adapter compatibility and retains `specialConditions` plus exchange provenance.
- Quote-quality checks now recognize list-valued conditions and common non-firm/indicative synonyms, while malformed quote-age and open-interest-age fields become explicit warnings.
- American CRR pricing now rejects invalid option inputs, discrete-dividend present value above spot, and risk-neutral probabilities outside `[0, 1]` instead of returning unreliable tree outputs.
- Verification: 84 focused integration/data-quality/option-engine tests passed; 12 CRR preservation tests passed; touched modules compile successfully.
- Full suite inventory contains 357 tests. A complete run was intentionally stopped after 20% because slow integration/property tests require an extended run; no failure was observed in the completed portion. Automatic orders and calibration remain disabled.

Phase 7 main-flow continuation 2026-09-23: `ScannerService` now exposes a read-only cross-ticker workflow that retains raw Finviz screening rows, accepts explicit canonical expiry inputs, routes snapshots through the existing IBKR-first `DataFetcher`, and stores ranked output plus per-key fetch errors/provenance. Missing expirations are blocked with an explicit governance warning rather than inferred provider calls. Ranking output is marked diagnostic/manual-review only and cannot submit orders. Focused Phase 7 workflow/ranker verification: **13 passed**; compilation and diff checks passed.

Phase 7 controlled runner continuation 2026-09-23: Added `scripts/run_cross_ticker_rank_scan.py` as a separate Paper-default entry point. It requires explicit expirations, supports `--dry-run`, writes JSON/Markdown audit artifacts, uses the existing IBKR-first `DataFetcher` when executed, and hard-codes read-only/order-disabled governance. Dry-run command execution succeeded; runner/workflow/ranker verification: **15 passed**. A live Paper snapshot run remains an operational validation step and was not claimed from dry-run output.

Phase 7 IBKR runner diagnosis 2026-09-23: Paper Gateway connection succeeded with RTH active and market-data type 1. The first live runner attempt exposed an adapter limitation: the stock-price helper requested generic ticks with snapshot mode and returned IBKR Error 321, after which `DataFetcher` attempted external basic-info providers. The ranker now always passes an explicit `stock_info` object and current-price context, preventing hidden Finnhub/Alpha Vantage/Finviz refreshes when the underlying price is unavailable. The run was stopped before ranking output and is not treated as live ranking evidence. Focused regression remains **15 passed**; no order API was called.

IBKR stock-price fix 2026-09-23: `IBKRClient.get_stock_price()` now uses an empty generic-tick list for stock snapshots, eliminating the Error 321 request shape. The ranker also passes explicit empty stock-info context when no price is available, so missing underlying prices remain auditable without provider fallback. IBKR helper plus Phase 7 runner/workflow/ranker verification: **23 passed**; compilation and diff checks passed. No order API was called.

Live Paper Phase 7 runner evidence 2026-09-23: The controlled runner connected to `127.0.0.1:4002` (client id 1840), confirmed RTH and market-data type 1, fetched AAPL `2026-11-20` once through IBKR snapshot, and returned 34 calls plus 34 puts (136 flattened four-strategy candidates). Three ranked rows retained `ibkr_snapshot` provenance and market-data type 1; no fetch errors occurred. The artifact is explicitly `execution_blocked=true` and remains manual-review evidence only. No order API was called.

Runner audit continuation 2026-09-23: Ranking artifacts now retain IBKR host/port/client id, market-data context, and underlying prices alongside screening and fetch provenance, making each Paper run independently auditable.

Phase 9 ranking-batch continuation 2026-09-23: Added `paper_ranking_observation_v1` and optional `--collection-batch-output` support to the controlled runner. Ranked rows are persisted as explicitly unlabeled, read-only observations with stable analysis ids, quote-quality/provenance fields, and execution blockers; they remain excluded from labeled empirical datasets until a separate outcome label is applied. Paper collector/runner/ranker/IBKR focused verification: **34 passed**; no order API was called.

Phase 9 collection coverage continuation 2026-09-23: Empirical validation reports now separate total observations, unlabeled observations, ranking observations, option snapshots, and labeled sample count. Ranking rows therefore remain visible in collection coverage while contributing zero performance/calibration samples until outcome labels exist. Paper/scheduler/runner/ranker verification: **33 passed**; calibration remains disabled.

Phase 9 quote-replay continuation 2026-09-23: Added deterministic matching of later ranking observations by ticker/expiry/strategy and conservative quote replay labeling. Long-premium rows use ask-to-bid, short-premium rows use bid-to-ask, contract multiplier and costs are explicit, and missing executable quotes return `not_labeled`. The original entry remains immutable. Paper collector/ranker/IBKR verification: **43 passed**; no calibration claim or order API was added.

Phase 9 batch-label continuation 2026-09-23: Added `scripts/label_ranking_collection.py` with preview-by-default behavior and explicit `--apply --output` write control. Batch labeling reports matched rows, skipped rows, exit analysis ids, and missing-quote reasons while preserving the source batch. Collector/CLI/scheduler/ranker verification: **46 passed**; labeled rows remain descriptive outcomes only.

Current completion assessment 2026-09-23: weighted **project acceptance** is approximately **84%**. Phase 0-4 audited paths are complete; Phase 5 implementation is 100% but Phase 5 acceptance remains approximately 95% pending multi-session Paper evidence; Phase 6 approximately 90%; Phase 7 approximately 92% with controlled IBKR Paper evidence; Phase 8 approximately 95%; Phase 9 acceptance approximately 78% because labeled multi-day outcomes are not yet sufficient; Post-Phase 9 data-quality acceptance is approximately 55%. These percentages include validation gates and are not code-only estimates. Automatic orders and calibration remain disabled.

Phase 5 status clarification 2026-09-23: Entry/exit timing code, live-flow wiring, Paper snapshot persistence, timing coverage summaries, and focused regression coverage are complete. Phase 5 is **100% implementation complete but 95% project acceptance complete**. The remaining 5% requires multi-session Paper observations and labels covering trigger/stop/target/theta/IV-crush/roll behavior. Later engineering work may proceed, but Phase 5 is not declared fully accepted until that evidence exists.

## Latest Full Project Handoff 2026-09-23

This is the current status to use when work resumes. Percentages below distinguish implementation from project acceptance; acceptance includes live/Paper evidence and explicit validation gates.

| Phase | Implementation | Acceptance | Current evidence / remaining gate |
|---|---:|---:|---|
| Phase 0-4 core analysis, data ledger, EV/probability, validation controls | 100% | 100% audited paths | Focused regression and provenance checks exist; empirical calibration remains intentionally disabled. |
| Phase 5 entry/exit timing | 100% | 95% | Timing contract, final-flow wiring, reports, Paper persistence and tests are complete. Need multi-session Paper trigger/exit labels. |
| Phase 6 portfolio risk / IBKR margin / Greeks | 90% | 85% | Paper evidence confirms stock/option classification, market value merge, HKD margin context and headroom. Broker margin delta and broader live option-Greek coverage remain. |
| Phase 7 cross-ticker scanner | 92% | 90% | Finviz provenance, canonical expiry deduplication, IBKR-first runner, AAPL Paper chain evidence and diagnostic ranking are working. Multi-ticker repeated Paper sessions and broader screening validation remain. |
| Phase 8 manual review / audit | 95% | 90% | JSON persistence, Web UI review, approved/modified/rejected trade-plan integration are implemented. End-to-end reviewer workflow coverage and operational use remain. |
| Phase 9 Paper RTH / empirical validation | 82% | 78% | Scheduler, collection batches, ranking observations, quote replay, batch labeling and descriptive reports exist. Need repeated multi-day observations, labeled outcomes and sufficient sample coverage. |
| Post-Phase 9 IBKR/OPRA quality | 55% | 45% | Exchange provenance, quote conditions, stale data and American pricer safeguards exist. OPRA condition coverage, OI freshness, Greek provenance and margin-delta breadth remain. |

Overall weighted project acceptance is approximately **84%**. This is an engineering estimate, not a performance claim. The system remains read-only for order governance: automatic orders are disabled, ranking rows are diagnostic/manual-review only, and calibration/win-rate claims are disabled until labeled multi-day Paper evidence meets the documented readiness criteria.

### Verified Evidence

- Paper Gateway `127.0.0.1:4002` connected successfully in RTH with market-data type 1 on multiple read-only checks.
- Portfolio validation correctly classified stock positions using `secType`, merged market values by `conId`, and reported HKD margin headroom without order calls.
- AAPL `2026-11-20` Paper ranking fetched one IBKR snapshot, returned 34 calls and 34 puts, flattened 136 four-strategy candidates, and retained `ibkr_snapshot` provenance in ranked rows.
- The controlled runner supports explicit expirations, dry-run mode, JSON/Markdown artifacts, IBKR context, and optional ranking collection batches.
- Ranking batch observations are explicitly unlabeled until later quote replay; long replay uses ask-to-bid and short replay uses bid-to-ask with explicit costs/multiplier.
- Latest focused Paper/runner/ranker/IBKR verification: **46 passed**; compilation and `git diff --check` passed. The full suite has not been used as a completion claim.

### Next Work When Resuming

1. Run repeated Paper RTH ranking sessions with at least two tickers and one or more explicit expiries; save collection batches with IBKR context.
2. Use preview-first ranking batch labeling, then apply only reviewed output batches; record missing-quote and skipped-row reasons.
3. Build descriptive multi-day coverage reports and verify trigger/exit/roll fields before any calibration discussion.
4. Expand live validation for broker margin deltas, position Greeks, OPRA quote conditions, exchange provenance and OI freshness.
5. Reassess acceptance percentages from evidence, keeping implementation and acceptance separate.

Continuation attempt 2026-09-23: Started the first resumption item with a Paper read-only scan for AAPL and MSFT, expiry `2026-11-20`. The IBKR Gateway at `127.0.0.1:4002` refused all three connection attempts, so no chain was fetched and no collection batch was written. This is an environment block, not RTH evidence; do not label it or count it toward acceptance. The workspace contains no persisted `output/paper_rth` collection batches to use for quote replay. Focused scanner/collection/label/report regression verification: **38 passed**. Next action remains repeated multi-ticker Paper RTH collection after the Paper Gateway is available; then preview and review labels before applying them.

Progress audit and report continuation 2026-09-23: Code/test inspection confirms the documented scanner, ranking observations, quote-replay labeling, and report paths are present. The available Paper artifact is a historical single-ticker run; no persisted multi-day `output/paper_rth` batches were found, and the current Paper Gateway connection was refused, so RTH acceptance remains pending. Fixed a reporting gap: ranking observations now preserve optional `entry_exit_timing`, and reports summarize timing, trigger, stop/target, theta, IV-crush, and roll coverage over all observations, including unlabeled ones. This does not add unlabeled rows to P/L samples or calibration. Verification: **39 focused tests passed**, compilation and `git diff --check` passed. Project acceptance estimates are unchanged. Next action remains repeated multi-ticker Paper RTH collection, followed by preview/review of quote-replay labels and multi-day reporting.

Paper collection continuation 2026-09-23: After the Paper Gateway became available, the controlled runner fetched AAPL and MSFT `2026-11-20` once each through IBKR snapshots and saved `output/paper_rth/collection_20260923_paper_quotes.json` plus the ranking artifact. The run produced 2 snapshots, 336 candidates, and 12 ranked observations with IBKR provenance. IBKR reported market-data type 2 (Frozen) and `RTH=false` because this was before the US session; all 12 ranked rows were `low_liquidity`, `execution_blocked=true`, and `diagnostic_only`, so this is data-path evidence only. Preview labeling matched 0 rows and retained 12 unlabeled rows with `no_matching_exit_observation`. The descriptive report records 12 observations, 0 labeled samples, and `not_calibrated`. Ranking rows now retain bid/ask and quote provenance needed for later replay, while low-liquidity rows are blocked from review eligibility. Focused scanner/Paper/label/report verification: **41 passed**; compilation and `git diff --check` passed. Acceptance estimates remain unchanged; next run should occur during RTH and later be paired with a subsequent observation for quote replay.

Paper RTH continuation 2026-09-23: A second controlled run during the US session fetched AAPL and MSFT `2026-11-20` once each with IBKR market-data type 1 (`Live`) and `RTH=true`. It produced 2 snapshots, 336 candidates, and 12 ranked rows; none were low-liquidity or diagnostic-only, and executable bid/ask plus IBKR provenance were retained. Preview labeling left all 12 rows unlabeled because no later matching exit observation existed. Merging the premarket and RTH batches yielded 24 unlabeled ranking observations, 0 labeled samples, `insufficient_labeled_samples`, and `not_calibrated`. This is one completed RTH multi-ticker collection session; repeated sessions and later quote replay remain required for Phase 5/9 acceptance.

Phase 9 replay identity continuation 2026-09-23: Quote-replay matching was tightened from ticker/expiry/strategy to ticker/expiry/strike/strategy so multiple contracts under one strategy cannot cross-label. New ranking observations preserve top-level strike, with numeric normalization; a regression test covers the cross-strike case. A second post-fix RTH batch was collected at `output/paper_rth/collection_20260923_rth_2.json`; the two RTH batches merge to 24 observations without duplicate ids. Preview labeling matched 0 rows because no same-contract follow-up existed. The two-session report remains 0 labeled samples and `not_calibrated`. Focused verification: **43 passed** before the live collection; compilation and `git diff --check` passed. Further RTH sessions are required to obtain same-contract exits and labeled outcomes.

Phase 9 full-chain replay continuation 2026-09-23: A third RTH run captured all 336 ranked AAPL/MSFT `2026-11-20` candidates in `output/paper_rth/collection_20260923_rth_full.json`; IBKR reported `Live/RTH=true`, each expiry key was fetched once, and no rows were execution-blocked. The post-fix RTH merge contains 348 observations. Strike-aware preview labeling applied 0 rows: 336 lacked a same-contract later observation and 12 had matching rows with NaN exit bid/ask, producing `missing_executable_quote`. The replay report remains 0 labeled samples and `not_calibrated`, with no apply write. This validates the data-quality gate; repeated sessions with valid same-contract quotes remain required.

Post-Phase 9 Paper quality continuation 2026-09-23: Read-only artifact `output/paper_rth/ibkr_quality_20260923.json` connected with `Live/RTH=true`. HKD account summary margin fields were available and headroom was `within_limits`; four stock positions merged with portfolio market values by `conId`, option count was 0, and option Greek coverage was vacuously 100%. The configured concentration limit still made overall portfolio risk `blocked`. AAPL `2026-11-20` returned 34 calls/34 puts; all 68 rows had numeric bid/ask, exchange provenance and open interest. Quote conditions were unavailable on all rows; the sampled tick-by-tick AllLast request returned IBKR Error 10189 (unsupported), and the system retained explicit unavailable provenance instead of inventing a condition. Margin, exchange and OI evidence is now captured; OPRA condition breadth remains an outstanding post-Phase 9 item.

Quote-condition error provenance continuation 2026-09-23: `get_option_quote_conditions()` now captures request-level IBKR error code/message in its read-only result. Live probe `output/paper_rth/quote_condition_probe_20260923.json` reproduced Error 10189 for AAPL `2026-11-20`, returning `quote_condition_source=ibkr_tick_stream_error` and `quote_condition_available=false` without fabricating a condition. Clean no-condition streams retain `ibkr_tick_stream_no_condition`; supplied non-firm conditions remain execution-blocking. Focused IBKR/quality/portfolio/pipeline verification: **40 passed**; compilation and `git diff --check` passed. OPRA condition availability remains an external IBKR/data-surface limitation.

Quote-quality continuation 2026-09-23: Full-chain replay exposed NaN bid/ask values in 12 matched rows. Quote assessment now marks non-finite values as `invalid_quote_value` and `one_sided_or_missing_quote`; ranker output forces those rows to `execution_blocked=true`/`diagnostic_only`. Focused quote/ranker/Paper replay verification: **44 passed**; compilation and `git diff --check` passed. The conservative missing-executable-quote label path remains unchanged, with malformed rows now visible before ranking.

IBKR 10189 handling continuation 2026-09-23: Error 10189 is treated as an unsupported tick-by-tick request for the option contract/data surface. Results now preserve `fallback_source=ibkr_reqMktData_snapshot`, `fallback_applied=true`, and `fallback_reason=tick_by_tick_unsupported`; normal IBKR snapshot data remains authoritative, while condition availability stays false. Live probe confirmed `Live/RTH=true`, Error 10189 and fallback metadata in `output/paper_rth/quote_condition_probe_20260923.json`. Focused verification: **54 passed**; compilation and `git diff --check` passed. Unsupported streams are not retried and no OPRA condition is fabricated.

Phase 9 horizon-gated replay continuation 2026-09-23: Batch quote-replay labeling now uses a one-day minimum elapsed horizon by default. The CLI remains preview-only unless `--apply --output` is supplied, and explicit `--minimum-elapsed-days 0` is still supported for a documented short-horizon run. A replay label is rejected when entry/exit timestamps are missing or unordered; accepted outcomes preserve both observation timestamps and the calculated `holding_horizon_days`. Same-day observations are not labeled by default. Focused Paper/runner/ranker/scheduler/scanner verification: **47 passed**; compilation and `git diff --check` passed. Current artifacts were not relabeled, and the project acceptance estimate remains approximately **84%** pending repeated RTH sessions with valid same-contract exits.

Phase 5/7 Paper timing continuation 2026-09-24: Cross-ticker ranking now persists `entry_exit_timing` built only from existing IBKR snapshot fields: spread, expiry distance, IV/realized-volatility context, theta, and explicit trigger/stop/target values when available. Missing trend/event/trigger data stays `not_available`, with no hidden provider call or inferred signal. Live Paper RTH artifact `output/paper_rth/collection_20260924_rth_timing.json` connected to `127.0.0.1:4002` with Live/RTH true, fetched AAPL and MSFT `2026-11-20` once each, and stored 336 observations: 306 ready, 30 wait, timing coverage 336/336. Rows remain read-only and execution-blocked; this is timing coverage evidence, not an outcome result.

Phase 6 broker margin continuation 2026-09-24: Implemented read-only IBKR `whatIfOrder` margin-delta support and portfolio-risk enrichment. Market what-if is the default because a live limit probe exposed IBKR Error 110 for a non-conforming option price; limit requests preserve the explicit error path. No `placeOrder` call is made. Live Paper artifact `output/paper_rth/margin_whatif_20260924.json` returned an available MSFT long-call result with `init_margin_change=-16450.53`, `read_only=true`, and `order_submitted=false`. This improves broker-margin evidence; option-position Greek coverage and broader currencies/contracts remain outstanding.

Phase 9 replay continuation 2026-09-24: Merging the new timing batch with the prior 348 observations produced 684 observations. Default one-day replay matched 0 because the new RTH session was only a few hours after the prior UTC capture; timing coverage is now 336, but labeled sample count remains 0 and calibration remains `not_calibrated`. No labels were applied. A later RTH session with a valid same-contract quote remains required.

Focused Paper/ranker/runner/scanner/margin/portfolio/final-plan verification after these changes: **72 passed**; touched modules compile and `git diff --check` passes. Acceptance remains approximately **84%**; automatic orders, calibration and win-rate claims remain disabled.

IBKR OPRA subscription probe continuation 2026-09-24: Paper Gateway `127.0.0.1:4002` was connected with `Live/RTH=true`; the account subscriptions reported by the user are OPRA, Network A, Network B, and Network C. A direct read-only probe of AAPL `2026-11-20` 340 C tested `AllLast`, `BidAsk`, and `MidPoint` tick-by-tick streams. Each returned Error **10189** (the sampled option contract does not support that tick-by-tick request) and zero ticks. `reqMktData` continues to provide the usable IBKR snapshot fields: bid/ask, exchange, IV/Greeks, volume and OI. Quote conditions therefore remain explicitly unavailable with `fallback_source=ibkr_reqMktData_snapshot`; no OPRA condition is inferred and unsupported streams are not retried. Artifacts: `output/paper_rth/quote_condition_probe_20260924.json`, `output/paper_rth/quote_tick_probe_20260924.json`. Error 300 observed during cleanup for a missing ticker id is recorded as request cleanup noise. Acceptance remains approximately 84%; next operational gate is a later RTH session at least one day apart for same-contract exit replay, followed by broader Phase 6 and Phase 7 Paper validation.

Phase 6 multi-contract margin continuation 2026-09-24: Four read-only `whatIfOrder` probes for AAPL `2026-11-20` strike 250 covered long/short calls and puts. All returned broker margin fields; the short-call probe also returned IBKR 201 because this Paper account lacks permission for that options strategy. The margin adapter now preserves the broker rejection and adds `options_strategy_permission_denied` without attempting an order. The four results are in `output/paper_rth/margin_whatif_20260924_multi.json`. A second read-only artifact, `output/paper_rth/portfolio_margin_whatif_20260924.json`, applied each broker delta to the live account positions and account-summary margin. The account had four stocks and zero options; every candidate remained blocked by the configured concentration limit, while broker margin headroom stayed positive. Broader direction coverage is complete for this session; multi-currency and live option-position Greek evidence remain pending.

Phase 7/9 Paper follow-up continuation 2026-09-24: A second RTH scan fetched AAPL and MSFT `2026-11-20` once each with `Live/RTH=true` and saved 20 IBKR-provenanced ranking observations to `output/paper_rth/collection_20260924_rth_followup.json`. The three available batches now merge to 704 observations with no duplicate analysis ids in `output/paper_rth/collection_20260924_three_session_merged.json`. Default one-day replay preview matched 0 and kept all rows unlabeled because the follow-up session was only minutes after the earlier capture. The descriptive report is `output/paper_rth/empirical_20260924_three_session.json`; calibration remains `not_calibrated` and no labels were applied. A later RTH session at least one day apart is still required for valid same-contract exits.

End-of-day project checkpoint 2026-09-24: Current implementation and live Paper artifacts agree. Phase 0-4 audited paths are complete. Phase 5 implementation is complete, with multi-session trigger/exit observations still required for acceptance. Phase 6 now has read-only account margin, broker `whatIfOrder`, four-direction margin probes, and portfolio-risk integration; option-position Greeks, multi-currency coverage, and the account-level short-call permission issue remain open. Phase 7's controlled IBKR-first runner is operational for AAPL/MSFT single-expiry sessions; repeated multi-expiry validation remains open. Phase 8 persistence/API/UI integration is present; full manual-review workflow validation remains open. Phase 9 contains 704 ranking observations, 0 labeled samples, no accepted one-day same-contract exit, and `not_calibrated`; no labels were applied.

Open problems: Error 10189 means the sampled option tick-by-tick streams are unsupported despite OPRA and Network A/B/C subscriptions; `reqMktData` snapshot data remains authoritative and quote conditions stay unavailable. Error 201 is an account permission rejection for the short-call strategy and is now recorded as `options_strategy_permission_denied`. Error 110 is a limit-price minimum-increment issue and is avoided by the default market what-if. Warning 2107 is a normal on-demand HMDS state; Error 300 was cleanup noise after an unsupported tick request. The scanner also produced non-fatal Windows `cp950` Unicode logging errors while writing existing check-mark log messages; the JSON/Markdown artifacts and process result were successful, but console encoding should be cleaned up later.

Tomorrow's order: collect a later RTH batch at least one day apart; preview replay and require same-contract executable exit quotes before applying labels; then broaden Phase 6 contract/currency/Greek evidence, run Phase 7 multi-expiry validation, complete a Phase 8 reviewer workflow pass, and continue post-Phase 9 OPRA/OI/Greek provenance/American exercise/IV-surface checks. Automatic orders, calibration, and win-rate claims remain disabled. Latest focused verification is **53 passed**, with compilation and `git diff --check` successful; acceptance remains approximately **84%**.

## Reconciliation And Continuation 2026-09-26

The documentation and persisted artifacts were reconciled with a read-only audit (`scripts/audit_option_decision_docs.py`). The canonical artifact is `output/paper_rth/collection_20260924_three_session_merged.json`, containing 704 ranking observations, zero labels, zero duplicate analysis IDs, and no accepted one-day same-contract quote-replay outcome. The latest empirical report agrees with those counts. Seven source batches are marked Live/RTH, but they are repeated captures in the same 2026-09-23 window; they do not establish the required later-session horizon.

The audit also found a Phase 8 verification gap: existing tests proved that approved terms can be applied while generating a new report, but did not prove that submitting a Web review decision updates an already-persisted report. Review records now preserve decision history, link to the generated report, and update its `final_trade_plan` atomically on approval, modification, or rejection. Regression coverage was added for this persisted-report path. This closes the implementation gap without changing the read-only/order-disabled governance.

Current gates remain explicit: Phase 9 outcome labeling is blocked until a later RTH session provides an executable same-contract exit quote at least one day after entry; calibration and win-rate claims remain disabled; automatic order submission remains disabled. When IBKR RTH is available, resume in this order: collect a later multi-ticker batch, run preview-only replay and inspect skipped/missing-quote reasons, apply only reviewed labels, then run the broader Phase 6/7/8 evidence passes.

Offline post-Phase 9 continuation 2026-09-26: Quote-quality and cross-ticker normalization now preserve IBKR versus self-calculated/unknown IV and Greeks provenance with reliability labels and fallback warnings. The reconciliation artifact reports 704/704 exchange and open-interest coverage, 0/704 quote-condition availability, and 0/704 persisted Greek/IV source labels in the historical canonical batch. The latter is a historical schema gap; future ranking batches will carry the fields. Focused quote/ranker/reconciliation verification: **24 passed**.

Phase 8 UI continuation 2026-09-26: Added `GET /api/reviews` with ticker/status filters and a UI selector for pending review records, removing the manual path-paste step. The endpoint only enumerates JSON files under review directories. Combined review, scanner, quote-provenance and pipeline verification: **74 passed**; compilation and `git diff --check` passed.

## Offline Continuation 2026-09-27

Completed the no-RTH engineering work identified in the next work order:

- Phase 8 review flow now has an API-level end-to-end regression covering pending-list selection, record load, linked-report update after a modified decision, decision history, and saved `final_trade_plan`. Review GET/POST paths are constrained to JSON records under `OUTPUT_DIR/<ticker>/reviews/`; requests outside that boundary are rejected. Browser/manual click-through remains an operational check.
- Phase 7 now has an integrated offline test for two tickers across two expiries. It asserts one fetch per canonical ticker/expiry key and preserves all ticker/expiry identities through ranking. Live multi-expiry Paper evidence remains pending.
- Phase 6 margin snapshots now retain per-currency account-summary values and prefer IBKR `BASE` rows. When multiple currencies are present without a base value, the ambiguous field is omitted instead of selecting whichever row arrived last. Assignment-margin estimates are subtracted only when estimate and headroom currencies explicitly match; unresolved currency risk is blocked. Exposure and notional totals are reported by currency, without fabricating a cross-currency total.
- Read-only held-option Greeks collection now requests IBKR model Greeks for option positions and joins results by `conId`, preserving source, reliability, market-data type, RTH state, and capture timestamp. Unstamped position Greeks are marked `timestamp_unverified`; delayed/frozen model data is warned. The current Paper account previously had no option positions, so live position coverage still needs an account with an option holding.
- OI quality now distinguishes `fresh`, `stale`, `unknown`, and `unavailable`. OI age over two days is stale; a populated OI value without provider as-of age is unknown and emits `open_interest_age_unavailable`. IBKR snapshot age semantics still need live/provider confirmation.
- American pricing has deterministic regression coverage for deep ITM put early-exercise value, no-dividend call parity with European pricing, dividend-call premium, and invalid inputs. This validates existing model behavior; it is not an independent benchmark against exchange exercise decisions.
- Volatility-surface fitting now clears stale fit state on a failed refit and rejects invalid spot/strike/DTE inputs. Queries return interpolation quality; nearest-point extrapolation and single-expiry smile use are marked explicitly. Module 42 excludes extrapolated or cross-maturity single-expiry anchors from its surface adjustment.

Verification on 2026-09-27: full test suite **424 passed** in 14m52s before the final provenance and surface-maturity refinements. After all refinements, the combined focused integration suite passed **140/140**. Touched modules compile and `git diff --check` passes. No RTH collection or order API was run for this offline work.

Remaining live/evidence gates: Paper RTH multi-expiry collection; same-contract executable exit observation at least one day after entry and preview-first replay; held-option Greeks with actual Paper option positions; multi-currency account/base-currency confirmation; provider OI as-of freshness; term-structure quality against live chains; Web UI browser click-through. OPRA quote conditions remain unavailable from the tested IBKR tick-by-tick surface (Error 10189). Calibration, win-rate claims, and automatic orders remain disabled.

## Reconciliation Checkpoint 2026-10-05

Operational clarification 2026-10-05: The two Python processes reported earlier were not two active IBKR scans. One had already exited; the remaining PID was a leftover repository-wide `python -m pytest -q` run that was still exercising network-backed tests and writing test artifacts. It was stopped after inspection, and no Python process remains in the background. Local time was 07:42 ET, before RTH open, so no market collection was pending. The stock snapshot request was corrected to use no option generic ticks (avoiding IBKR Error 321) with `marketPrice()` and bid/ask midpoint fallbacks. Focused IBKR/scanner verification passed 40 tests. The next live action remains the four-key RTH scan after 09:30 ET, followed by later-session same-contract replay evidence.

The two planning documents were checked against the current implementation and output artifacts. `scripts/audit_option_decision_docs.py` reports `status=consistent` for the canonical 704-observation merge: 704 unlabeled, zero duplicates, zero accepted one-day same-contract replay outcomes, and no count mismatches. A new default replay preview also returned `matched=0` and `unlabeled=704`, so no historical rows were relabeled.

The full Python regression run completed with **427 passed** and 5 deprecation warnings. After the latest runner change, the focused Phase 7/Paper suite completed with **31 passed**; touched runner files compile and `git diff --check` passes. The Phase 7 runner now records an unavailable Gateway as `status=blocked` with an explicit `ibkr_connection` error, IBKR host/port context, zero candidates, zero captures, and exit code 2. This makes today's failed collection auditable without fabricating data.

Operational checks on 2026-10-05 found both Paper port 4002 and Live port 4001 closed (`WinError 1225`). The resulting blocked artifacts are `output/cross_ticker_rankings/validation_20261005_blocked.json` and `output/paper_rth/collection_20261005_blocked.json`; neither is an RTH collection. A live later-session batch, same-contract executable exit quote at least one day after entry, held-option Greeks, provider OI as-of age, and multi-currency account evidence therefore remain open.

The Web UI HTTP smoke check passed: the root page returned 200 with the Manual Review panel, `/api/status` returned normally, and `/api/reviews?status=pending_review` listed 42 records. Browser/manual click-through is still not evidenced. The separate `web_layer` npm suite reports 304 tests with 272 passing and 32 failing across design tokens, full-page initialization, lazy loading, module rendering, notification cleanup, and performance-monitor JSDOM fixtures. These failures are outside the Python review API and remain a frontend test-harness/application task.

Next work order when IBKR RTH is available: collect a later multi-ticker/multi-expiry batch, run preview-only replay and inspect every skip/missing-quote reason, apply only reviewed labels, then repeat Phase 6 held-option/currency/OI checks and Phase 7 live multi-expiry validation. The Web UI redesign and browser click-through are deferred until the option-data and calculation gates are complete. Keep calibration, win-rate claims, and order submission disabled.

## Core-Data Continuation 2026-10-05

User direction: stop investing in the existing Web UI; defer the full UI redesign until the underlying option data and calculations are complete. Browser click-through and the separate `web_layer` npm failures are not current acceptance gates.

Latest premarket multi-expiry Paper evidence:

- Ranking artifact: `output/cross_ticker_rankings/paper_20261005_premarket_quality_audit.json`; collection: `output/paper_rth/collection_20261005_premarket_quality_audit.json`.
- Paper Gateway `127.0.0.1:4002`, client 1872, connected successfully. Market data was Frozen/type 2 and `RTH=false`; this is not RTH acceptance evidence.
- AAPL/MSFT and expiries `2026-11-20`/`2026-12-18`: four canonical ticker/expiry keys, each fetched exactly once; zero fetch errors; 688 candidates; 20 top diagnostic rows.
- Candidate coverage: AAPL 272 rows, MSFT 416 rows; both expiries and all four strategies are present for each ticker. The limited 20-row audit sample is balanced across both tickers, both expiries, and four strategies.
- Greek/IV model coverage by key: AAPL Nov 67.65%, AAPL Dec 0%, MSFT Nov 63.46%, MSFT Dec 100%. All selected rows remain blocked/diagnostic-only under frozen non-RTH data. Quote conditions remain unavailable. Expected-value coverage is 0/688; ranker output now states `quality_diagnostic_only` and `quality_and_spread_heuristic_not_expected_profit` rather than implying a profit ranking.
- Preview command against the new batch, with minimum horizon set to zero solely to exercise quality gates, returned 0 matched / 20 unlabeled. No labels were written.

Read-only Paper account artifact: `output/paper_rth/ibkr_paper_readonly_account_20261005.json`. It records 4 stock positions (GOOG, BX, WMT in USD and 9984 in JPY), no option positions, HKD account-summary margin, and portfolio risk blocked due to unresolved USD/JPY conversion. Held-option Greek live coverage remains unverified because the account has no option positions.

Code continuation: ranking artifacts now distinguish quality-only scores from expected value, report complete candidate and per-ticker/expiry data-quality coverage, normalize NaN quote/provenance fields to unavailable, and prevent unavailable spreads from receiving a zero-spread ranking benefit. Limited diagnostic samples are balanced over ticker, expiry, and strategy. Quote replay now requires two-sided non-crossed quotes, market-data type 1, RTH status, exchange provenance, and no explicit execution-quality blocker for both entry and exit. This closes the previous gap where a positive one-sided price could be labeled from frozen/non-RTH data.

Verification after the strict replay gates initially passed 59 focused scanner, Paper replay, quote-quality and runner tests. The next offline continuation tightened replay acceptance to require explicit `outside_rth=false` (unknown stays unknown), rejects placeholder exchange values, preserves absent RTH status as `None` rather than fabricating `False`, and serializes ranking DataFrame snapshots as structured JSON records with non-finite values converted to `null`. After these changes, the focused core-data/ranker/replay/runner suite passed **115 tests**, and the focused scanner/ranker/runner/replay rerun passed **53 tests** (1 dependency deprecation warning); compilation and `git diff --check` pass. A full-suite rerun is in progress. No IBKR request or order API was called; the existing user-owned Gateway listener was left untouched.

Remaining core-data work, in order: (1) collect a later RTH batch at least one day after this one with matching contract identities, then run preview-only same-contract replay; (2) inspect and improve quote/Greek/IV/exchange quality and determine IBKR OI as-of freshness; (3) validate held-option Greeks if an option position becomes available and establish multi-currency/base-currency risk treatment; (4) validate live multi-expiry term structure/surface quality and add EV coverage only when its required inputs are available. Do not apply labels unless reviewed. Keep calibration, win-rate claims, and order submission disabled. Web UI work remains deferred.

## RTH Core-Data Checkpoint 2026-10-05 13:32 UTC

The first post-open Paper validation completed read-only on `127.0.0.1:4002` with client id 1513. IBKR reported market-data type 1 (`Live`) and `is_rth=true`; the client disconnected normally and no order API was called. Artifacts: `output/cross_ticker_rankings/paper_20261005_rth_core_audit.json` and `output/paper_rth/collection_20261005_rth_core_audit.json`.

The AAPL/MSFT x `2026-11-20`/`2026-12-18` run fetched all four canonical ticker/expiry keys exactly once with zero fetch errors, returned 344 raw option contracts (688 four-strategy candidates), and persisted 20 balanced observations. All 20 remain unlabeled and expected-value coverage is 0/688; this is quality diagnostic evidence only. The sample recorded type 1 and `outside_rth=false`; 18 ranked rows were not execution-blocked and 2 were blocked by missing exchange provenance. Raw-contract coverage was: two-sided non-crossed quote 323/344, exchange provenance 278/344, model Greeks 315/344, and IV 315/344. OI as-of age was absent for 344/344 contracts, so freshness remains unknown.

The first RTH collection gate is satisfied, but the batch is not provenance-complete or a performance result. Remaining order: collect a later RTH batch at least one day apart with same-contract identity, preview replay only, inspect quote/Greek/provenance/OI gaps, then validate held-option Greeks, multi-currency/base-currency risk, live term-structure/surface quality, and EV inputs. Full pytest was stopped during the RTH wait and reported one failure before cancellation; a complete suite result is unknown. Focused offline suites passed (115 core-data tests and 53 scanner/ranker/replay/runner tests). The Web UI redesign remains deferred; labels, calibration, win-rate claims, and order submission remain disabled.

## Engineering Reconciliation Checkpoint 2026-10-05 14:58 UTC

The earlier temporary note that full pytest was unknown is superseded. Two stale fixtures exposed by the stricter replay/ranking gates were corrected to model executable two-sided quotes, venue provenance, live market-data type, and explicit `outside_rth=false`; no production quality gate was loosened. The complete Python suite now passes **443 tests** with 5 dependency/framework deprecation warnings. The focused scanner/replay regression set passes **7 tests**; compilation and `git diff --check` pass.

The fresh read-only audit is `output/paper_rth/reconciliation_20261005_current.json` and reports `status=consistent`: canonical merged evidence remains 704 observations, all unlabeled, zero duplicate analysis IDs, zero accepted one-day same-contract replay outcomes, and no document/artifact count mismatches. No Python test or scanner process remains in the background, and the existing user-owned Paper Gateway listener was not stopped or modified.

This pass completes the offline core-data engineering work. The first post-open RTH batch remains quality diagnostic evidence rather than performance evidence: 344 raw contracts / 688 candidates, with two-sided quotes 323/344, exchange provenance 278/344, model Greeks 315/344, IV 315/344, and OI as-of age 0/344. Remaining work, in order, is live-only or requires a later session: collect a same-contract multi-ticker/multi-expiry batch at least one day later; run preview-only replay and inspect every skipped/missing-quote reason; apply only reviewed labels; then validate held-option Greeks when a Paper option position exists, multi-currency/base-currency risk, provider OI freshness, live term structure/surface quality, and EV inputs. Keep labels, calibration, win-rate claims, and order submission disabled until their evidence gates pass. The replacement Web UI remains deferred.

## IBKR Single-Contract Provenance Checkpoint 2026-10-05 15:53 UTC

A read-only Paper probe on `127.0.0.1:4002` during RTH (market-data type 1) sampled AAPL `2026-11-20` 255 C and MSFT `2026-12-18` 555 P. Both returned live two-sided quotes, IBKR model Greeks/IV, and OI, while the `get_option_quote()` adapter omitted `bidExchange`/`askExchange`/`lastExchange`, falsely reporting `data_quality=partial`. The adapter now preserves actual quote-venue fields without treating SMART routing as venue provenance, and `_assess_data_quality()` recognizes the normalized IV aliases emitted by the quote path. A repeated AAPL 255 C Paper read returned bid/ask, bid/ask venue, model IV/Greeks and OI with `data_quality=complete`, `Live/RTH=true`; it disconnected normally, with no order API call.

Regression coverage was added in `tests/test_ibkr_option_model_mapping.py`. Focused IBKR/quote-quality/ranker/diagnostics tests: **67 passed**. Complete post-fix Python suite: **443 passed, 0 failed, 5 deprecation warnings** in 14m28s. Compilation and `git diff --check` pass. The single-contract adapter gap is fixed; chain-level exchange/Greek coverage gaps remain.

Next session work remains evidence-gated: collect a matching multi-ticker/multi-expiry Paper RTH batch at least one day after 2026-10-05, run preview-only one-day same-contract replay, inspect all skip reasons, and apply only reviewed labels. Then continue provider OI as-of freshness, held-option Greeks if a position exists, multi-currency/base-currency risk, live term-structure/surface validation, and EV inputs. Calibration, win-rate claims, automatic orders, and the replacement Web UI remain disabled/deferred.

## RTH Core-Data Continuation 2026-10-13

The user resumed live Paper validation during US RTH. A read-only scan connected to Paper Gateway `127.0.0.1:4002` with client id 1424 and IBKR market-data type 1 (`Live`), `is_rth=true`. It fetched AAPL and MSFT for `2026-11-20` and `2026-12-18`; each of the four canonical ticker/expiry keys was fetched once, with no fetch errors and no order API calls. Artifacts: `output/cross_ticker_rankings/paper_20261013_rth_followup.json` and `output/paper_rth/collection_20261013_rth_followup.json`.

The run returned 357 raw chain rows and 716 flattened four-strategy candidates. The runner persisted 500 ranked observations under the explicit diagnostic limit. Expected-value coverage was 0/716, so the result remains `quality_diagnostic_only` and `quality_and_spread_heuristic_not_expected_profit`. Of the 500 persisted observations, 466 were `complete`, 34 were `partial`, 478 retained IBKR-authoritative IV/Greek provenance, and 22 had fallback/unknown reliability. All 500 observations were Live/RTH with `outside_rth=false`; 488 carried `open_interest_age_unavailable`, all 500 had quote-condition availability false, and 76 lacked exchange provenance. Entry triggers, stop references, and target references were unavailable in all 500 timing records.

Per-key raw snapshot coverage was: AAPL Nov 70 quotes / 69 model Greeks and IV; AAPL Dec 69 / 68; MSFT Nov 108 / 106; and MSFT Dec 110 / 89. Wide-spread rows were retained as quality diagnostics and execution gates were not relaxed. The scan remains read-only with `execution_blocked=true` at the artifact level.

The read-only account probe is `output/paper_rth/ibkr_paper_readonly_account_20261013.json`. It found four stock positions, zero option positions, and zero held-option Greek captures. Account-summary margin values were available with HKD base context. Risk remains blocked by unresolved USD/JPY conversion (`multi_currency_conversion_unavailable`); no cross-currency total was fabricated.

The live two-expiry surface probe is `output/paper_rth/term_structure_surface_quality_20261013.json`. AAPL and MSFT each fitted a two-DTE surface at 38 and 66 days, with `fit_mode=surface` and interpolated ATM queries without extrapolation warnings. AAPL ATM IV medians were 25.81% and 24.47%; MSFT medians were 30.07% and 28.41%. This is term-structure quality evidence only: quote conditions remain unavailable from `reqMktData`, OI as-of freshness remains unknown, and EV inputs remain unavailable.

All 13 collected source batches were merged into `output/paper_rth/collection_20261013_all_replay_merged.json` (1640 observations, zero duplicate analysis IDs). The source-only empirical report is `output/paper_rth/empirical_20261013_all_replay.json` and remains 1640 unlabeled observations with `insufficient_labeled_samples` / `not_calibrated`. Preview-only replay is preserved in `output/paper_rth/label_preview_20261013_all_replay.json`: 14 same-contract pairs were executable after the one-day gate and 1,626 rows stayed unlabeled. All 14 pairs use 2026-10-05 RTH entries and the 2026-10-13 RTH observation as an approximately 8.004-day exit; the preview split is 7 positive and 7 negative quote-replay outcomes. This split is not an empirical performance result and no labels were applied. The dominant skip reasons were entry execution blockers (1,232), no later matching exit (392), and two exits rejected for missing exchange provenance.

Focused verification after the live artifacts passed **156 tests** (107 core-data/scanner/Paper/replay/account tests plus 49 EV/surface/diagnostics tests); only the existing event-loop deprecation warning appeared. The next gates remain reviewer inspection before any explicit label apply, broader later-session same-contract coverage, provider OI as-of freshness, OPRA condition availability, held-option Greeks when an option position exists, and multi-currency/base-currency treatment. Calibration, win-rate claims, automatic orders, and the deferred Web UI redesign remain disabled.

## Offline Contract Completion 2026-10-13

The immediately actionable offline portion of the remaining work is complete. IBKR option provenance now keeps the OI source field, provider as-of status, observed-at time, and freshness classification; chain quality reports OI as-of/source counts, exchange provenance, and quote-condition availability. Ranking and Paper rows preserve those fields for reconciliation. Since IBKR `reqMktData` does not expose a confirmed OI as-of timestamp or OPRA condition in this account/data surface, missing values remain explicit and execution evidence is not upgraded.

The scanner now reports EV coverage diagnostics with missing-input and reason counts. A missing EV remains unavailable and the score remains a quality diagnostic, not an expected-profit estimate. Portfolio risk now has an explicit FX conversion contract for caller-supplied currency-to-base rates with source/as-of metadata. It computes base-currency Greek/notional totals only when all required rates are present and keeps the conservative block when rates are missing. Greek status now distinguishes no option positions from partial, delayed/frozen, and complete option Greek coverage.

The new and affected regression set passed **88 tests**; `compileall`, `git diff --check`, and the read-only reconciliation passed. The reconciliation artifact remains `output/paper_rth/reconciliation_20261013_current.json` (`consistent`, 1,640 observations, 0 labeled, 0 duplicates). No Paper labels were applied and no order API was called.

Current completion excluding the deferred full Web UI redesign: approximately **91-92% implementation** and **85-86% acceptance**. The remaining 14-15% is not blocked by code development: it is mainly multi-day Paper collection and reviewer-approved replay labels, provider OI as-of confirmation, a real held-option Greek observation, an evidence-backed FX-rate path for USD/JPY, supported OPRA quote-condition data, and one end-to-end manual-review workflow run. Calibration and win-rate claims remain blocked until the labeled-sample gate is met; automatic order submission remains permanently disabled.

## RTH Follow-up and FX Continuation 2026-10-14

Archive note: the FX probe below was exploratory work from the prior handoff.
It is superseded by the current USD-only product boundary at the top; FX is no
longer a required feature or acceptance gate.

The offline continuation added a read-only `IBKRClient.get_fx_conversion_context()` adapter and `scripts/probe_ibkr_fx_conversion.py`. The adapter requests two-sided `Forex` quotes only, records pair direction, bid/ask, midpoint, market-data type, RTH state, and observation time, and never treats an observation time as provider as-of metadata. Missing or one-sided quotes leave the conversion unavailable and keep portfolio totals blocked. Legacy OI source/as-of aliases now continue to work when canonical fields are present but `None`.

The Paper FX probe connected to `127.0.0.1:4002` during RTH with market-data type 1 and account base currency HKD. The account still has USD and JPY stock exposure and no option positions. `USDHKD`/`JPYHKD` did not produce usable two-sided quotes; `JPYHKD` also returned IBKR Error 200 for an unsupported security definition. The saved artifact is `output/paper_rth/ibkr_fx_conversion_probe_20261014.json`; it records `status=blocked`, `fx_conversion.status=unavailable`, `order_submitted=false`, and no fabricated cross-currency total.

A same-universe Paper follow-up was attempted on 2026-10-14 for AAPL/MSFT and `2026-11-20`/`2026-12-18`, one day after the accepted 2026-10-13 Live/RTH batch. The runner connected with RTH clock state true but IBKR Error 10197 caused market-data type 3 (`Delayed`) for this client. It fetched all four keys once, produced 1,568 candidates and 500 persisted rows, and retained every row as `execution_blocked=true`/`diagnostic_only`; this batch is not accepted RTH evidence. Artifacts: `output/cross_ticker_rankings/paper_20261014_rth_followup.json` and `output/paper_rth/collection_20261014_rth_followup.json`.

The source-only merge is now `output/paper_rth/collection_20261014_all_replay_merged.json` with **2140 observations**, zero duplicate analysis IDs, and zero labels. The descriptive report is `output/paper_rth/empirical_20261014_all_replay.json`. Preview-only replay is `output/paper_rth/label_preview_20261014_all_replay.json`: 14 executable same-contract pairs remain the prior 2026-10-05 to 2026-10-13 pairs, while today's delayed rows add no accepted outcomes. The preview found 2,126 unlabeled rows; no labels were applied.

Focused verification after the adapter and alias fixes passed **106 tests**; `compileall` and `git diff --check` pass. The read-only reconciliation is `output/paper_rth/reconciliation_20261014_current.json`; after this checkpoint's document count update it should remain `consistent`, with calibration, win-rate claims, automatic orders, and the replacement Web UI still disabled/deferred.

The current non-UI assessment remains approximately **92% implementation complete** and **85-86% acceptance complete**. The remaining 14-15% is evidence-gated: a later Live/RTH same-contract batch, reviewer inspection before any explicit label apply, provider-confirmed OI as-of freshness, held-option Greeks, usable evidence-backed FX rates for USD/JPY, supported OPRA quote-condition data, and one human end-to-end manual-review decision. No performance or calibration claim is made from the preview split.

### Superseded 2026-10-14 Checkpoint (Archive)

- **Completion:** approximately 92% implementation and 85-86% acceptance, excluding the deferred full Web UI redesign. The remaining 14-15% is primarily multi-day evidence and reviewer-gated acceptance, not an unimplemented core calculation path.
- **Evidence baseline:** `output/paper_rth/reconciliation_20261014_current.json` is `consistent` with 2,140 observations, 0 labels, 0 duplicate analysis IDs, and 9 accepted Live/RTH source batches. The 2026-10-14 batch used delayed market data (type 3) after IBKR Error 10197, so it is retained for audit but does not count as accepted Live/RTH evidence.
- **Replay state:** preview-only replay still has 14 executable same-contract pairs from the 2026-10-05 to 2026-10-13 Live/RTH observations and 2,126 unlabeled rows. No label was applied; the preview split is not a performance result.
- **Remaining work, in order:** (1) collect a later AAPL/MSFT four-key batch during RTH with market-data type 1, `outside_rth=false`, same contract identities, and executable two-sided quotes; (2) run preview-only replay, inspect every skip and missing-quote reason, and obtain reviewer approval before any explicit `--apply`; (3) confirm provider-supplied OI as-of freshness and determine whether a supported OPRA quote-condition source is available; (4) capture real held-option Greeks when a Paper option position exists; (5) establish an evidence-backed USD/JPY-to-HKD FX path and keep cross-currency totals blocked until then; (6) complete one human end-to-end manual-review decision and verify persisted report/final-plan synchronization; (7) only after sufficient reviewed labels, evaluate outcome reports and calibration readiness.
- **Controls:** automatic order submission remains disabled. Calibration and win-rate claims remain disabled until the labeled-sample and validation gates are met. The replacement Web UI redesign remains deferred and is excluded from the percentages above.
