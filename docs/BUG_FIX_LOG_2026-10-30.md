# Option report bug fix log — 2026-10-30

**最新狀態：2026-11-16 P1-B／P2-B 已交付盤中證據及後續修復，整體工程尚未完成。**
修正 Module 22 Theta／Vega 尺度、到期損益重扣 Theta、缺失 Greeks 預設值；逐合約正股
觀察和逐到期日中斷保存已加入。本地 22:31:56–22:37:16 完整掃描 AAPL，4 個到期日、
602 張合約／1204 列策略；650 列有診斷 EV，但 **0 列通過推薦品質閘門**。其後再修復
本地補算沿用初始股價、股息額外訂閱及利率來源標記；單合約補驗已通過，未重跑完整鏈。
最新完整回歸 **865 通過、1 跳過、6 個依賴警告，101.17 秒**；最後利率來源修復的
聚焦回歸 **24 通過、2 個依賴警告，8.17 秒**。本批所有行情連線已結束。
另確認 Natenberg 命名 PDF 實為 Jay Kaeppel，已撤銷來源覆蓋宣稱及加警告；未完成全書
重讀。OI 日期、報價條件、Theta 基準、交付內容、P3 排序代理及跨日驗收仍待完成。
最新交接：[`P1B_P2B_RTH_RESULTS_2026-11-16.md`](P1B_P2B_RTH_RESULTS_2026-11-16.md)。
以下 P1-A／P2-A 是較早批次：
已修復 IV 敏感度 100 倍單位差異、成交條件冒充報價條件及無效 AllLast 備援；最新數值
基準 109 通過、0 失敗；全套回歸 835 通過、1 跳過、6 個依賴棄用 warning，102.38 秒。
OI 日期／報價條件、Theta 日基準等在該階段仍待驗收；該較早盤外批次沒有連接 Gateway。
接續工作請讀
[`P1A_P2A_OFFLINE_AUDIT_2026-11-16.md`](P1A_P2A_OFFLINE_AUDIT_2026-11-16.md) 及
[`OPTION_SYSTEM_COMPLETION_PLAN_2026-11-16.md`](OPTION_SYSTEM_COMPLETION_PLAN_2026-11-16.md)。
以下各日期的運行記錄保留為歷史；舊段落的 Latest／Fixed 不代表現時整體已驗收。

This file records the fixes and remaining follow-up from the IBKR Paper run for
AAPL `2026-12-18`. It is intentionally kept with `bug` in the filename so a
later run can find the handoff quickly.

## Verification run

Command:

```text
python main.py --ticker AAPL --expiration 2026-12-18 --use-ibkr --paper --monthly-only
```

Latest artifacts:

- `output/AAPL/json/report_AAPL_20261030_025204.json`
- `output/AAPL/report_AAPL_20261030_025204.txt`

IBKR Gateway Paper connected at `127.0.0.1:4002` with live market-data type
1. The run completed in about 93 seconds. The requested expiry had 50 calendar
days and 36 trading days at the run timestamp.

## Fixed

1. Module 26 now evaluates long call and long put independently. A missing put
   quote no longer erases a valid call strike/premium, and a missing side is
   reported as `unavailable` without fabricated cost, score, probability or EV.
2. Module 26 canonical rebuild now accepts partial canonical contexts and keeps
   each available side tied to the Module 22 contract.
3. The initial Module 26 pipeline path now permits a one-sided option chain and
   avoids dereferencing missing contracts or Greeks.
4. Directional score overlays skip unavailable legs and only regenerate a
   recommendation for a successfully priced leg.
5. Report normalization now reconciles each available Module 26 leg even when
   the other side is absent. Candidate-scope output also states why a side is
   unavailable.
6. Module 26 regression coverage now includes both call-present/put-missing and
   call-missing/put-present cases.
7. Earlier fixes retained in this worktree include NaN/NaT freshness handling,
   observed-recent fallback timestamps, canonical Module 22 pricing in Modules
   26/27, intrinsic-value quote validation, explicit probability definitions,
   zero maximum-profit-probability handling, day-count metadata/audit, and
   negative caching for invalid historical responses.

## Verified after the fixes

- Latest report Module 26: long call strike `$350.00`, premium `$14.15`; long
  put strike `$350.00`, premium `$12.45`.
- Latest report Module 26 and Module 27 canonical reconciliation: `PASS` for
  long call, long put, short call and short put.
- Module 26 report status: `success`; comparison scores are call `100`, put
  `85`, with the directional overlay shown separately.
- Intrinsic-invalid candidates expose no model POP, touch probability or EV.
- Model probabilities remain labelled uncalibrated estimates and are not shown
  as historical win rates.
- Focused tests passed: 50 data/Greeks gates, 78 strategy/report tests, 24
  persistence/validation tests, 26 volatility/expiry tests, 13 calibration
  tests, plus the Module 26 and partial-report regressions.

## Remaining limitations / incomplete work

1. The earlier 02:52 chain contained 72 intrinsic-invalid candidates; the
   latest 03:26 chain contains 67 invalid entry bids plus one raw bid inside
   tolerance. They are correctly blocked or flagged for review, but the
   upstream IBKR rows need investigation to determine whether they are stale,
   crossed, or incorrectly mapped quotes.
2. IBKR does not supply quote-condition evidence or provider OI-as-of freshness
   in this path. The execution gate therefore leaves candidates as
   `review_required`/blocked even when prices, IV and Greeks are present.
3. Historical labels and calibrated probabilities are still insufficient for a
   production win-rate claim. Module 22 and the candidate comparator remain
   uncalibrated model estimates; a rule citation cannot increase confidence.
4. The report can compare all four strategies only for expiries and strikes
   with valid, executable-quality quotes. Missing sides/expiries remain
   explicit unavailable states.
5. The full repository suite has now completed: **608 passed, 5 existing
   dependency/framework deprecation warnings** in 18 minutes 38 seconds.

## Newly observed issues from the latest run

- The first chain snapshot had only partial option model coverage, while the
  full-chain Module 27 refresh reached 99.5% quote coverage. The report now
  reconciles the final canonical snapshot, but the difference should remain
  visible in provenance rather than being treated as a single synchronized
  quote.
- External FRED/Finnhub/Finviz/Yahoo requests were unavailable in this sandbox;
  IBKR supplied the stock, option and intraday data used for the run. This is a
  provider-environment limitation, not a reason to substitute stale values.
- The report remains `NO_TRADE`/wait when execution-quality gates are not met,
  even when an uncalibrated model candidate has positive EV.

## Follow-up order

1. Run the full `pytest` suite and resolve any regression caused by the partial
   Module 26 status.
2. Audit the 67 invalid entry bids and one tolerance-only raw bid by contract identity and timestamp;
   confirm whether IBKR returned stale/crossed quotes or the normalizer mapped
   bid/ask to the wrong contract.
3. Repeat an IBKR RTH paper capture and compare quote coverage, OI source,
   freshness and quote-condition availability across the initial and full-chain
   requests.
4. Add reviewed, non-overlapping outcome labels and rerun purged/embargoed
   validation before changing any probability or confidence wording.
5. Only after those gates pass, consider changing execution thresholds or
   adding further expiry/strike ranking inputs. TradingView MCP remains outside
   this implementation and is not required for these fixes.

## Addendum after the 03:26 live rerun

The requested command was rerun successfully against IBKR Paper (`127.0.0.1:4002`,
market-data type 1, RTH) for AAPL expiry `2026-12-18`. It took about 98 seconds.
The current artifacts are:

- `output/AAPL/json/report_AAPL_20261030_032619.json`
- `output/AAPL/report_AAPL_20261030_032619.txt`
- `output/AAPL/json/option_snapshot_AAPL_20261030_032619.json`

The final capture had 405 candidate rows, 96.57% option quote coverage, and
`NO_TRADE / Observe / Wait`. Module 26 and Module 27 canonical reconciliation
were both `PASS`; no candidate passed the execution-quality gate. The report's
positive model EV rows are explicitly diagnostic and do not authorize a trade.

The intrinsic-value warning was also corrected in
`output_layer/report_generator.py`. It now says that 67 candidates have an
entry-side quote below intrinsic value (39 short-call bids and 28 short-put
bids). It no longer claims that bid, ask and reference mark are all below
intrinsic. Model POP, touch probability and EV remain withheld for these rows.
The re-rendered wording check is:

- `output/AAPL/json/report_AAPL_20261030_032619_rechecked4.json`
- `output/AAPL/report_AAPL_20261030_032619_rechecked4.txt`

The focused regression suite after this change passed **70 tests** with one
existing event-loop deprecation warning. The latest full suite passed **608
tests** with five existing dependency/framework warnings; pipeline health,
Python compilation and diff checks also passed.

The remaining new finding is that invalid entry bids are systematically below
intrinsic while ask/mark are generally above it. This is still unresolved at
the provider/quote provenance level and must be audited by contract identity,
exchange and timestamps before any quote normalization is relaxed. The separate
03:15 output artifact is a different 0DTE (`2026-10-30`) run, not the requested
`2026-12-18` run. One additional raw bid was below intrinsic but inside the
configured numeric tolerance; the report now surfaces that row as
`review before execution` instead of hiding it.

Updated follow-up order:

1. Audit the 67 invalid entry bids against contract identity, exchange,
   bid/ask/mark and underlying timestamps.
2. Repeat an RTH capture and compare quote coverage, quote-condition evidence,
   exchange provenance and OI freshness.
3. Add reviewed, non-overlapping entry/exit outcome labels and rerun
   purged/embargoed probability validation.
4. Only then revisit execution thresholds or ranking inputs. Keep TradingView
   MCP outside this implementation.

## Addendum after the 2026-10-30 03:52 report review

The earlier log is a handoff of known issues from the requested IBKR Paper
run; it is not a complete audit of every report, formula, provider row, or
contract mapping. This review added the following findings and checks.

Reviewed source artifacts:

- output/AAPL/json/report_AAPL_20261030_035242.json
- output/AAPL/report_AAPL_20261030_035242.txt

Re-rendered historical review artifacts:

- output/AAPL/json/report_AAPL_20261103_detailed_review.json
- output/AAPL/report_AAPL_20261103_detailed_review.txt

The re-render uses the saved 2026-10-30 snapshot only. It did not query IBKR or
any fallback market-data provider and must not be used as current trading
guidance.

### Confirmed report issues

1. The saved decision summary mixed English and Traditional Chinese because
   some legacy candidate-comparison and execution-gate phrases bypassed the
   translation mapping. The summary formatter now translates those phrases,
   including comparator wording and strategy/quote labels. An English-token
   regression check covers the user-facing decision summary.
2. The old summary called blocked quotes the lowest cost or highest credit
   without carrying the execution status beside those figures. It now labels
   them as observed quotes unless the execution gate passes, and prints the
   quote status. Maximum-profit probability is explicitly described as an
   uncalibrated model estimate.
3. The original saved payload used next_90_calendar_days and contained 12
   expiries, including eight less than 30 calendar days away. The primary
   expiry was 2026-10-30, one calendar day after the underlying observation
   at 2026-10-29T19:49:16+00:00 (New York time: 2026-10-29). The snapshot has
   no expiration_selection provenance, so it cannot establish whether that
   expiry was explicitly requested or chosen by the old default path.
4. The old report's cross-model audit status was PASS despite material
   differences in three rows. Re-rendering with the current audit code reports
   WARN: for example, long-put expiry-profit estimates are 82.3% versus
   16.9%, and short-call touch estimates are 13.2% versus 58.8%. These are
   uncalibrated model outputs, not observed win rates.
5. The report's overall consistency status is WARN. Module 26/27 contract
   reconciliation can pass while other checks warn. A PASS means only that
   the listed internal fields agree; it does not independently prove the
   formulas, assumptions, provider data, timestamps, or contract identity.
6. The saved comparison has 3,023 candidate rows. It reports 555 entry prices
   below intrinsic value (553 bids and 2 mark/reference entries), 50 reference
   prices below intrinsic value (26 overlapping entry-price anomalies), and
   56 raw quotes below intrinsic value but within configured tolerance. These
   remain provider-data or quote-provenance issues, not completed fixes.

The current default expiry path in main.py selects the nearest listed expiry
from 30 through 90 calendar days. An explicitly supplied date or list remains
an intentional exception. The candidate comparison also uses the 30-to-90-day
window when no expiry is specified. These rules are covered by expiry
selection and report-audit tests. The saved 2026-10-30 report predates that
behavior and should continue to show an expiry-window warning.

The Module 27 recommendations in the saved payload select 2026-12-11 for all
four strategies. The re-render preserves those multi-expiry results; its
Module 27 contract reconciliation passes against the matching expiry rather
than incorrectly comparing them with the one-day primary expiry.

The saved-report utility now supports --snapshot-only, which records that a
historical report was re-rendered without claiming a live refresh failed. A
focused regression test covers this status.

### Verification for this addendum

- Focused report, expiry, candidate-comparison, and snapshot-revalidation tests:
  93 passed, with one existing event-loop deprecation warning.
- Python compilation and git diff --check: passed.
- Re-rendered decision-summary audit: overall WARN, expiry-window WARN,
  cross-model probability WARN, Module 26/27 reconciliation PASS.
- No new IBKR capture or full repository test suite was run as part of this
  historical-report review.

### Follow-up order

1. Repeat an IBKR Paper run with no expiry argument and verify the selected
   primary expiry is at least 30 calendar days out and the comparison scans
   all listed 30-to-90-day expiries and their strikes.
2. Audit the 579 invalid-price rows by contract identity, bid/ask/mark,
   exchange, underlying observation time, and option quote observation time.
   Resolve the 56 tolerance-only rows separately; do not relax validation
   based on these counts alone.
3. Independently recompute selected contract premiums, intrinsic/extrinsic
   values, breakevens, payoff bounds, day counts, and probability inputs from
   their recorded source data. Record which items were actually recomputed;
   internal report reconciliation is not a substitute.
4. Collect reviewed, non-overlapping option outcome labels with explicit entry
   and exit bases, then run purged and embargoed calibration validation before
   presenting any probability as a historical win rate or calibrated
   confidence.
5. Compare initial-chain and full-chain quote freshness, quote-condition
   evidence, open-interest freshness, and contract coverage during RTH. Keep
   NO_TRADE when execution gates remain unmet.

## Addendum after the 2026-11-04 book and validation review

### Re-rendered historical snapshot

The saved AAPL snapshot was re-rendered again with the current summary and
formula-audit code:

- `output/AAPL/json/report_AAPL_20261104_detailed_review.json`
- `output/AAPL/report_AAPL_20261104_detailed_review.txt`

This is still a historical 2026-10-29/30 snapshot. No new IBKR request was made
and it must not be described as current intraday data.

Independent deterministic arithmetic was recomputed for all 3,023 saved
candidates. The audit reports WARN with 747 persisted-field mismatches, 90 IV
source conflicts, no `conId` or complete contract identity on all 3,023 rows,
and only 57 bid/ask matches among 175 candidates that could be compared with a
saved chain. The remaining 2,848 candidates have no saved source chain. All
3,023 candidates use an assumed standard 100-share multiplier because their
contract deliverables were not persisted. The old report has 2,444 rows with a
model probability; those values are not empirically calibrated.

The old snapshot's primary expiry is 2026-10-30, one calendar day after its
2026-10-29 underlying observation. The snapshot has no caller-expiry provenance
and its old scan mode does not enforce the current 30–90 calendar-day default.
The regenerated report now shows the out-of-window dates and a WARN. The
current default code and regression tests use all listed expiries from 30 to
90 calendar days, unless the user explicitly asks for a date or list.

### Changes completed in this review

1. The decision summary now uses the exact compatibility label
   `摘要一致性檢查：`, includes its scope warning, and states that an internal
   PASS does not prove all formulas, assumptions, provider data, timestamps or
   contract identities. The strategy label keeps its established ASCII colon.
2. The summary translates the previously mixed IV/HV phrase, provider-quality
   warning and US-option guardrail. Regression checks assert the source English
   phrases no longer appear in the decision summary. Technical abbreviations
   such as IV and conId remain where they identify standard fields.
3. `calculation_layer/report_formula_audit.py` independently recomputes
   candidate payoff and cost fields and checks IV source, contract identity,
   saved-chain quote reconciliation and invalid-price model outputs. It
   explicitly does not validate provider truth, quote timestamps or empirical
   probability skill.
4. Manual label parsing is now shared by label creation, calibration and
   validation. String values such as `false` no longer become positive labels
   through Python truthiness.
5. The calibration output labels its Brier score and curve as in-sample
   descriptive diagnostics. The purged-CV utility now purges overlapping
   outcome intervals, applies the embargo around the full test outcome window,
   normalizes timezone-aware timestamps and excludes training records whose
   outcome interval is unknown. Its output states that it measures held-out
   recommendation outcomes; it does not itself train or validate a predictive
   probability model.
6. Outcome records can now persist an explicit outcome-end timestamp. Option
   quote replay and underlying-price labeling populate it when source data
   provides an exit timestamp. Otherwise, the purger uses the recorded holding
   horizon conservatively; missing intervals are excluded from training.
7. IBKR's current TWS API market-data, delayed-data and market-data-limitations
   documentation is recorded in `calculation_layer/book_rule_metadata.py`.
   The official documentation notes delayed data may be 15–20 minutes old, so
   feed type and observation time remain required provenance.
8. `docs/BOOK_SYSTEM_REVIEW_2026-11-04.md` records the readable books, what has
   been transferred, where the system remains partial, and the McMillan OCR
   limitation. McMillan is not claimed to have been read page by page.

### Remaining limits

- The historical report's 747 arithmetic-field differences, quote-source
  conflicts and missing contract identity remain unresolved historical data
  defects; this re-render identifies them but cannot repair the source snapshot.
- The report decision summary is translated, but some detailed legacy module
  sections still contain English labels and variable names. Whole-report
  localization remains open.
- No current RTH IBKR Paper capture has yet verified the default expiry scan,
  live/frozen/delayed data tags, quote timestamps or `conId` persistence.
- The book metadata remains partial and does not load books at runtime. The
  McMillan PDF has no OCR/text extraction in the local corpus. The Chinese
  Hong Kong-market material remains reference-only under US equity-option
  conventions.
- Probability performance remains unproven until reviewed non-overlapping
  option outcome labels and out-of-sample validation are available.

### Verification in this review

- Report, formula-audit, label, calibration, outcome-labeler and validation
  focused suites passed: 102 tests before the last validation refinements.
- Additional validation refinements then passed their focused suite: 32 tests.
- Full repository tests and final `git diff --check` are still required before
  declaring the current working tree fully verified.

### Follow-up order

1. Run a read-only IBKR Paper RTH capture with no expiry argument. Check the
   actual primary expiry and full 30–90-day scan, and persist contract IDs,
   deliverables, quote times and market-data types.
2. Reconcile the 579 historical sub-intrinsic or tolerance-only quotes using
   contract identity, exchange, and synchronized underlying/option times.
3. Recompute selected candidate inputs independently and keep recommendations
   blocked wherever source or formula audits remain WARN.
4. Collect and review option-quote replay labels with explicit interval ends,
   transaction costs, assignment/expiry treatment and non-overlapping
   horizons; then validate forecasts out of sample.
5. Complete Chinese localization for detailed legacy report sections.
6. OCR and sample-check the McMillan PDF before adding further strategy rules.

## Addendum after the live IBKR Paper run on 2026-11-04

### Direct live run

The user authorized a direct read-only connection to the logged-in IBKR Gateway
Paper account during RTH. The run used:

```text
python main.py --ticker AAPL --use-ibkr --paper
```

Gateway `127.0.0.1:4002` connected successfully with market-data type 1 (Live)
and RTH enabled. IBKR returned 24 listed expirations. With no explicit expiry,
the system selected 2026-12-04 (30 calendar days) and scanned all four listed
expirations from 30 through 90 calendar days: 2026-12-04, 2026-12-11,
2026-12-18, and 2027-01-15. The comparator evaluated 1,268 single-leg
contract/strategy rows across long call, long put, short call, and short put.

Report artifacts:

- `output/AAPL/json/report_AAPL_20261104_225217.json`
- `output/AAPL/report_AAPL_20261104_225217.txt`
- `output/AAPL/json/option_snapshot_AAPL_20261104_225217.json`

The saved underlying reference was $350.34 from an IBKR live tick observed at
2026-11-04 14:50:28 UTC. The report explicitly recommends `NO_TRADE`: no
candidate passed execution gates because quote-condition evidence and open
interest freshness were unavailable, and many contracts also failed spread or
liquidity thresholds. The 0DTE signal is in the separate intraday diagnostic
section; it did not replace the 30-to-90-day decision expiry.

### Defects found and fixes made

1. Report generation crashed when the formula audit evaluated a pandas DataFrame
as a boolean. The audit now normalizes DataFrames, mappings, and iterable rows
without truth-value checks. A DataFrame regression test covers the IBKR chain
shape. The original run stopped before report generation; the second run
completed and generated the artifacts above.
2. IBKR rows with `iv_source_effective=NaN` masked a valid `iv_source` value,
causing 453 false IV-source mismatch warnings. The comparator now skips null,
NaN, and empty source labels and falls back to the next available provenance
field.
3. The report previously persisted only the primary-expiry chain, preventing
source-quote reconciliation for the other scanned expirations. The live scan
now retains the exact normalized calls and puts used by the comparator for all
analyzed expirations so the report audit can compare candidate quotes against
their saved source rows.
4. The decision summary had English quality/confidence fragments. Exact
phrase translations were added for the degraded IBKR option-quality notice
and the Module 24 confidence blocker; no global replacements of internal
identifiers were introduced.

### Live-run audit findings

- Independent arithmetic audit: 1,268 / 1,268 candidate rows recomputed with
  zero deterministic payoff-field mismatches.
- All 1,268 candidates carried `conId`, local symbol, trading class, and a
  multiplier. This is stronger than the historical snapshot audit.
- Before retaining all expiry chains, only 124 candidates could be compared
  with a saved primary chain; 84 matched and 40 differed. The report must be
  regenerated after this fix to verify full-chain reconciliation and the
  corrected IV-source mismatch count.
- Before the IV-source fix, 453 rows had a valid IBKR source hidden by a NaN
  effective-source field. These are provenance-normalization defects, not
  evidence that the provider's IV values themselves were wrong.
- The run detected 218 entry quotes and 112 reference prices below intrinsic
  value. Their model probabilities/EV were suppressed. These asynchronous
  quotes remain an upstream timing/quality issue requiring review.
- The live report's cross-model probabilities differ materially for the
  selected strategies. Both are uncalibrated model estimates; neither is a
  historical win rate. The system correctly ended at `NO_TRADE`.
- The current report still contains some English terms in detailed legacy
  sections. Decision-summary translations were patched, but full-report
  Chinese localization remains open.

### Next verification order

1. Rerun the direct IBKR Paper analysis to confirm the new report persists all
   four full chains, quote reconciliation covers all candidate rows, and IV
   source mismatches fall to zero or are individually explained.
2. Independently inspect any remaining intrinsic-value quote violations using
   synchronized underlying/option observation times and contract `conId`.
3. Inspect the selected per-strategy model candidates, cost/credit leaders,
   maximum-profit definitions, and execution blockers in the regenerated
   report. Keep `NO_TRADE` while execution evidence is incomplete.
4. Finish Chinese localization of detailed legacy modules and add exact
   phrase tests for any English remnants found in the final report.
5. Run report/comparator focused tests, compile checks, diff checks, and then
   the full repository suite before calling the working tree fully verified.

## Final live verification after the audit and summary fixes

The direct Paper run was repeated after the DataFrame, IV-source, chain
persistence, and summary wording fixes. The final captured artifacts are:

- `output/AAPL/json/report_AAPL_20261104_232040.json`
- `output/AAPL/report_AAPL_20261104_232040.txt`

IBKR connected at `127.0.0.1:4002` with market-data type 1 (Live), RTH enabled,
and read-only mode. It returned 24 listed expirations. With no expiry supplied,
the system selected 2026-12-04 (30 calendar days) and analyzed all four dates
inside 30 to 90 calendar days. The underlying reference was $352.88 from an
IBKR live tick observed at 2026-11-04 15:18:58 UTC. The report generated
1,214 contract/strategy candidate rows and retained all four normalized source
chains.

Final formula/source audit:

- Status: `PASS`.
- Deterministic candidate arithmetic: 1,214 / 1,214 recomputed, zero field
  mismatches.
- IV-source mismatches: zero.
- Saved chain quote reconciliation: 1,214 / 1,214 matched; zero missing source
  rows or unmatched candidate quotes.
- Contract identity: all 1,214 candidates have `conId`, local symbol, trading
  class, and multiplier; no assumed multipliers.
- Probability values remain uncalibrated. The audit checks their ranges and
  calibration labels, not predictive performance.

The latest report still has `NO_TRADE` and zero executable candidates. Two of
the four scanned expirations reported 86.89% option quote coverage; the other
two reported 100%. The audit's 100% match rate means each candidate with a
usable quote matches its retained source row; it does not mean every listed
contract has a usable quote. The final report also flags 212 entry-side quotes
and 114 reference prices below intrinsic value, and material probability
differences between uncalibrated models for all four strategies. These warnings
are retained and require source-time review and model-input reconciliation.

The summary now displays all four expiration quote-coverage rows and
distinguishes executable, review-required, and otherwise blocked contracts.
The directional confidence and ORB breakout blocker are translated. One
remaining localization defect was found after this capture: the data-quality
reason can render `reference mark ... is below intrinsic value` partly in
English. Add an exact phrase translation and regenerate the report output.
Other detailed legacy sections still contain English terms; full report
localization remains open.

Focused verification after these changes passed: 79 report, comparator, and
formula-audit tests; `compileall` and `git diff --check` passed. The full
repository test suite was started after the final live run and is still
pending. Do not declare the working tree fully verified until it finishes and
any failures are resolved.

## Addendum after the direct IBKR Paper RTH run on 2026-11-05

### Live capture and expiry scope

The user authorized a direct, read-only run against the logged-in IBKR Paper
Gateway during US regular trading hours. The command was:

```text
python -u main.py --ticker AAPL --paper
```

IBKR Paper connected at `127.0.0.1:4002`, market-data type 1 (Live), RTH
enabled. No expiry was supplied. The primary expiry was 2026-12-04, 30
calendar days out, and the run scanned all four listed expirations in the
30-to-90-day window: 2026-12-04, 2026-12-11, 2026-12-18, and 2027-01-15.
The report evaluated 1,225 strategy/contract candidate rows.

Artifacts:

- `output/AAPL/json/report_AAPL_20261105_001603.json`
- `output/AAPL/report_AAPL_20261105_001603.txt`
- Snapshot-only re-render after the fix:
  `output/AAPL/review_20261105/AAPL/json/report_AAPL_report_AAPL_20261105_scopefix.json`
- Snapshot-only text re-render:
  `output/AAPL/review_20261105/AAPL/report_AAPL_report_AAPL_20261105_scopefix.txt`

The current underlying reference was $352.445 from an IBKR live tick. The
`$331.90` field in this capture is `previous_close`, also present in the IBKR
snapshot; it is not the spot price used by the report. The saved current quote
was observed around 16:14 UTC while the report run was around 16:16 UTC, and
IBKR did not provide a provider timestamp. The spot therefore remains an
observation-only input, not independently time-confirmed execution evidence.
Finnhub historical candles returned 403 and the run used IBKR historical
bars. This report does not contain an Alpha Vantage spot input.

### Audit results and known data limits

- Independent deterministic payoff audit: 1,225/1,225 rows recomputed, zero
  persisted arithmetic mismatches.
- IV-source mismatches: zero. Contract identity and multiplier fields were
  present on all 1,225 candidate rows; saved source-chain reconciliation
  matched all 1,225 rows.
- These checks establish consistency of persisted fields with the saved
  inputs. They do not establish that provider quotes were correct or fresh,
  validate contract mapping at the provider, or measure probability accuracy.
- 192 entry-side quotes were below intrinsic value and 72 reference prices
  were below intrinsic value. The report withheld model probability and EV on
  the 228 affected candidates. No candidate passed the execution-quality gate;
  the recommendation remained `NO_TRADE` / observe and wait.
- The summary consistency status is `WARN`, including four material
  cross-model probability differences. The candidate probabilities are
  uncalibrated model estimates, not observed or historical win rates.
- The saved stock observation is tagged `observed_recent` with no provider
  timestamp. Option quote-condition evidence and open-interest as-of
  freshness are unavailable, and the candidate execution gates remain closed.

### Fix from this run

The live JSON retained an actionable `intraday_option_suggestion` for buying a
0DTE/1DTE call even though no short-dated expiry had been requested and the
report text correctly said that the 0DTE module was skipped. The main pipeline
and report normalization now remove this legacy/actionable field and retain
only `intraday_option_suggestion_status=suppressed_without_explicit_expiry`.
The saved report was re-rendered using `--snapshot-only`; the original file was
not overwritten and no market-data request was made by the re-render. Both
`calculations` and `structured_output` no longer expose the suppressed
recommendation.

Focused verification passed: all 61 tests in
`tests/test_report_summary_consistency.py`, Python compilation, and
`git diff --check` (only repository line-ending notices). The full repository
suite was started after the patch and remains pending until its result is
recorded below.

### Remaining work, in order

1. Finish the full repository suite and resolve any failures.
2. Audit the 192 entry quotes and 72 reference prices below intrinsic value by
   `conId`, exchange, bid/ask/mark, and synchronized stock/option observation
   times. Do not relax quote validation based on this run.
3. Repeat an RTH Paper capture after quote-provenance changes and verify
   timestamp, quote-condition, and open-interest freshness fields. Keep
   `NO_TRADE` while all execution gates fail.
4. Review cross-model probability differences and collect reviewed,
   non-overlapping option outcomes before making calibrated confidence or
   win-rate claims.
5. Complete Traditional Chinese localization of detailed legacy report
   sections; the decision summary is more localized than the detailed module
   output, which still contains English headings and explanations.

## Correction: intrinsic-value quote classification and final live rerun

### Classification correction

The 2026-11-05 capture above was initially interpreted as showing 192 invalid
entry bids below intrinsic value. A direction-specific review found that this
was a logic error in the classifier: the immediate-exercise lower bound must
be enforced on a buy-side ask. A sell-side bid below intrinsic is an
uncompetitive price a seller can decline; by itself it is not an arbitrage
violation. A mark or last below intrinsic is a non-executable reference and
does not invalidate a separate ask/bid used for the entry model.

The earlier report counts are retained as a record of what that old
classifier emitted; they must not be interpreted as 192 confirmed bad
provider quotes. Quote timestamps, quote-condition evidence, and open-interest
freshness remain insufficient for execution, so all entries still require the
existing execution gates.

The comparator now validates only a buy-side ask below intrinsic as an entry
price-floor failure. It retains bid, ask, and reference comparisons as separate
diagnostics, allows model estimates to use a valid entry-side bid/ask, and
moves a below-intrinsic non-executable reference to review reasons. The
independent formula audit recomputes the same directional rule. Report
warnings now distinguish buy-side ask violations, sell-side bids below
intrinsic, and non-executable marks/lasts.

### Final direct IBKR Paper capture

After the classifier and summary localization changes, the analysis was run
again directly against the logged-in IBKR Paper Gateway during RTH. It was
read-only, used Live market data type 1, and did not submit orders. With no
expiry argument it scanned all four listed dates in the 30-to-90-calendar-day
window: 2026-12-04, 2026-12-11, 2026-12-18, and 2027-01-15.

Artifacts:

- `output/AAPL/json/report_AAPL_20261105_010507.json`
- `output/AAPL/report_AAPL_20261105_010507.txt`

The report used an IBKR live tick of $353.87 as the stock reference. Its
provider timestamp was unavailable; the locally observed tick was about two
minutes before report time, and `current_price_realtime_eligible` was false.
The report's $331.90 is `previous_close`, not the current spot. During this
run Alpha Vantage also returned $331.90 for its quote endpoint, while the
data-fetcher retained the primary source and the report still used the IBKR
tick. The Alpha Vantage value was not persisted as the current price in the
report JSON. Finnhub candle requests returned 403 and historical/intraday bars
fell back to IBKR.

### Final run audit

- 1,268 candidate rows were independently recomputed: zero deterministic
  payoff-field mismatches, zero IV-source mismatches, complete contract
  identity on all rows, and 1,268/1,268 quote matches to the saved IBKR chains.
- No buy-side ask was below intrinsic value. 229 sell-side bid entries and 74
  mark/last references were below intrinsic; these were reported as quote
  diagnostics, not as no-arbitrage violations.
- 834 candidates were blocked and 434 required review. None passed the
  execution-quality gate, so the final recommendation remained
  `NO_TRADE` / observe and wait.
- The summary consistency status remained `WARN` due to reference/bid review
  items and four material cross-model probability differences. All displayed
  probabilities remain uncalibrated estimates. A formula-audit `PASS` here
  covers deterministic arithmetic and saved-source matching only; it does not
  validate quote truth, timestamp synchronization, or forecast skill.
- The ORB payload no longer contains the suppressed 0DTE/1DTE call suggestion;
  `module_0dte` is skipped and the suppression status is present in both
  `calculations` and `structured_output`.
- The decision summary's quote-review reason is now translated to Traditional
  Chinese. Detailed legacy report sections still contain English and remain
  open work.

The focused regression set passed **150 tests** with one existing event-loop
deprecation warning. `compileall` passed. `git diff --check` found no whitespace
errors; it printed the repository's existing LF/CRLF conversion notices. The
later full-suite results and the current remaining-work order are recorded in
the 2026-11-05 continuation audit below; this earlier pending note is superseded.

### Remaining work, in order

1. Finish the full test suite and resolve any failures.
2. Add or retain source timestamps, quote-condition evidence, and
   open-interest as-of provenance so the live execution gates can be reviewed
   with synchronized stock/option observations. Keep `NO_TRADE` until a
   candidate passes.
3. Persist rejected-provider quote values and reasons in the data ledger so
   stale Alpha Vantage values cannot be mistaken for the IBKR current price.
4. Complete Traditional Chinese localization of the detailed legacy modules.
5. Review the four cross-model probability differences and gather reviewed,
   non-overlapping option outcomes before making calibrated win-rate claims.

## Continuation audit and fixes on 2026-11-05

### Verified results

- The full repository suite was first run in **104.12 seconds**: **672 passed,
  1 skipped**. After adding strict contract-identity audit coverage, it passed
  again in **96.09 seconds**: **674 passed, 1 skipped**, with five existing
  dependency/framework deprecation warnings. The earlier multi-hour pytest
  concern was not reproduced; the test suite is not taking hours to process
  market data.
- The 2026-11-05 saved AAPL snapshot contains 1,272 option candidates across
  four expirations. Its formula audit recomputes deterministic contract payoff
  fields and matches candidate bid/ask values to the saved source chains. This
  validates saved arithmetic and source-row consistency only. It does not
  validate the provider's original quote truth, timestamp synchronization,
  American early-exercise valuation, or probability skill.
- The saved fetch ledger records one actual option-chain fetch per expiry plus
  cache reuse. The 2026-12-04 chain appears under two cache keys because the
  primary analysis requests a 30% strike range while the cross-expiry scan
  requests all listed strikes. These are different scopes, not duplicate
  identical requests. Consolidating them would require changing fetch order and
  benchmarking the larger first response.
- The live report has six consistency warnings: two quote diagnostics and four
  material differences between Module 22 and the option comparator. `WARN` is
  not a failed formula audit and is not a declaration that the report has no
  bugs. It surfaces data/model differences for review. `PASS` on arithmetic
  does not certify source data or forecast accuracy.
- The four probability differences have shared direction bias/strength but can
  use different volatility and model inputs. The values are uncalibrated
  estimates, not historical win rates. There are not enough reviewed,
  non-overlapping same-contract outcomes to claim calibrated accuracy.

### Fixed in this continuation

1. Removed the second directional weighting channel from
   `ExpectedValueEngine`. Direction now affects scenario terminal prices
   through the drift input; normal scenario weights are not tilted again by the
   same signal. A regression test fixes this behavior. Recomputing the saved
   AAPL chains in memory with the current comparator changed the 2026-12-04
   $415 call contractual expected value from $6.67 to $2.36 per contract, model
   POP from 1.28% to 0.94%, and touch estimate from 2.67% to 2.03%. This was a
   local recomputation from the saved snapshot, not a new live IBKR capture;
   the original report remains unchanged.
2. Fixed Traditional Chinese translation for the current cross-model warning
   format, including `direction inputs match=True` and the volatility/premium
   review clause, and translated the full explanatory note. The saved TXT
   summary now renders all four warnings and the note in Traditional Chinese.
   Machine-readable JSON audit strings remain English. Detailed legacy report
   modules still contain English and are not fully localized.
3. Removed the duplicate 1,272-row candidate list from saved JSON
   `structured_output` and `report_summary`. The canonical complete table stays
   at `calculations.option_candidate_comparison.candidates`; both compact
   sections include its count and exact location. The live `get_structured_output`
   Web/Telegram method keeps its existing full-output contract. Rebuilding the
   saved report reduced pretty JSON size from 34,692,157 bytes to 19,437,298
   bytes (about 44%). The source report was not overwritten.
4. Strengthened the formula audit to match candidates against saved source
   chains by IBKR `conId` first and `localSymbol` second before comparing quotes.
   The historical snapshot-only re-render
   `output/AAPL/json/report_AAPL_AAPL_20261105_identity-audit.json` reports
   1,272/1,272 source identities and bid/ask quotes matched, with zero
   deterministic arithmetic mismatches. Missing or mismatched source identities
   now keep formula audit at `WARN`.

Focused regression tests passed **87 tests** after the contract-identity audit.
`compileall` passed. The complete suite passed as stated above.
`git diff --check` reports existing trailing
whitespace in untouched `main.py` lines 4925, 4954, 4966, 4969, and 4987, plus
repository LF/CRLF conversion notices; no whitespace issue was introduced by
the four files changed in this continuation.

### Remaining substantive work, in priority order

1. Integrate American-style valuation and early-exercise/assignment risk into
   per-contract comparison and short-option ranking. `AmericanOptionPricer`
   exists and Modules 16/17 call it, but the four-strategy candidate comparator
   currently ranks expiration payoff scenarios and does not price early
   exercise or apply per-candidate dividend/assignment penalties. Keep short
   option recommendations gated until the relevant contract and account risks
   are represented.
2. Define and run an independent numerical validation suite against trusted
   option-pricing benchmarks for Black-Scholes, CRR American calls/puts,
   discrete dividends, Greeks, day-count, bounds, parity, and limiting cases.
   Existing unit tests and formula audit do not amount to this full model
   validation.
3. Preserve synchronized IBKR contract identity, stock/option quote timestamps,
   quote-condition evidence, and provider OI-as-of provenance. These remain
   incomplete in the captured run and keep execution gates closed.
4. Collect reviewed, non-overlapping option outcomes with explicit entry/exit
   basis, then evaluate out of sample with purging/embargo before enabling
   calibrated probability or confidence claims.
5. Complete Traditional Chinese localization of detailed legacy report
   sections; do not translate source/provider names or machine keys in a way
   that removes traceability.
6. Audit the two-scope 2026-12-04 chain request and benchmark a fetch-once,
   all-strikes-first approach before changing request behavior.
7. Ensure future callers that explicitly pass both `target_price` and
   direction fields document whether those inputs are independent. The main
   report path in this AAPL run passed no explicit target into the EV model;
   support/resistance remained in the separate heuristic risk/reward layer.

### Contract-identity audit correction

The independent formula audit now matches saved candidates to source-chain
rows by IBKR `conId` first and `localSymbol` second, then compares bid/ask.
An expiry/strike/right match without a comparable contract identity is now
reported as unverified and keeps the audit at `WARN`. On the saved AAPL
snapshot, the stricter audit still found **1,272/1,272 contract identities
matched**, **1,272/1,272 source quotes matched**, and **zero arithmetic
mismatches**. This strengthens the saved-snapshot conclusion; it still cannot
prove that IBKR itself supplied a correct or synchronized quote at capture
time.

### Scope and completion statement

The current status is **partially implemented, not fully validated**. Core
reporting, four-strategy payoff arithmetic, expiry coverage, source-chain
reconciliation, and execution gating are present. The system does not yet
support a defensible empirical win-rate claim, complete American early-exercise
ranking, provider-truth verification for every quote, or fully Chinese detailed
reports. Book content is not loaded at runtime; the book-to-system audit remains
a partial manual transfer and is not evidence that every book rule has been
implemented or numerically validated.

## IV unit lineage audit, 2026-11-05

### Finding and correction

The four-strategy comparator used a magnitude heuristic on `impliedVolatility`
instead of the explicit IV units already present in the normalized IBKR chain.
Because the schema stores `impliedVolatility` / `implied_volatility_percent` as
percentage points and `implied_volatility_decimal` as a ratio, values at or
below 2 percentage points could be read as decimal volatility. Separately, the
comparator's historical-volatility fallback could read a decimal HV above 2.0
(above 200%) as a percentage and divide it by 100 again. These cases could
distort the option scenario probabilities and ranking.

The comparator now consumes explicit decimal IV first, verifies it against
the percentage aliases when both exist, and suppresses model probabilities
when those representations conflict. Historical-volatility fallback inputs
now declare their unit; the main report converts percent-point stock fields to
decimal once and passes Module 18 decimal HV unchanged. The deterministic
report audit independently checks candidate IV against the saved source-chain
IV fields and warns on conflicting aliases or conversion mismatches. The option
snapshot schema now documents these units.

### Verification and saved-snapshot impact

- Focused comparator, formula-audit, option-candidate report, and report
  consistency tests: **99 passed**, one existing event-loop deprecation
  warning. Changed Python modules compile.
- Read-only re-audit of the saved AAPL report found **1,268/1,268** candidate
  arithmetic checks, source quotes, and contract identities matched; zero IV
  unit conflicts, zero candidate IV conversion mismatches, and zero assumed
  multipliers. The two saved 1,272-candidate audit artifacts also passed these
  added IV checks.
- That AAPL snapshot's 605 rows containing both IV encodings agreed; its source
  IVs ranged from 21.11% to 220.75%, so the low-IV conversion defect was not
  present in that snapshot. The report was read only and not regenerated.
- These checks establish transformation consistency for those saved rows.
  They do not establish the original IBKR quote truth, synchronized timestamps,
  American exercise value, or probability calibration.

### Remaining work

The current project remains partially implemented and not fully validated.
The next reliability items are recorded in
`docs/OPTION_SYSTEM_RELIABILITY_AUDIT_2026-11-05.md`: standard/adjusted
deliverable verification, independent numerical pricing benchmarks, American
exercise and assignment risk in the candidate ranking, synchronized quote/OI
provenance, and empirical outcome calibration.

## 2026-11-06 continuation: numerical benchmark and single-client retest

### Independent model benchmark

The new deterministic benchmark is implemented in
`calculation_layer/model_benchmarks.py`, with a command wrapper at
`scripts/run_model_benchmarks.py` and regression coverage in
`tests/test_model_benchmarks.py`.

Artifacts:

- `output/model_benchmarks_20261106.json`
- `output/model_benchmarks_20261106.md`

Result: **33/33 checks passed**. The suite independently checks European
Black--Scholes prices, European Greeks (including units), put-call parity,
European IV round-trip, CRR convergence, American-versus-European value
bounds, contract multiplier/cost units, and same-day expiry time remaining
before and after the 16:00 ET close. The IV round-trip correctly generates the
market price with the known 31% volatility before inversion.

This benchmark validates deterministic implementation arithmetic only. It is
not a historical win-rate or probability calibration test, and it does not
prove that provider quotes, dividends, adjusted deliverables, or execution
conditions are correct.

### IBKR Paper single-client retest

Command:

```text
python scripts/run_cross_ticker_rank_scan.py --tickers AAPL --expiration 2026-12-11 2026-12-18 2026-12-24 2027-01-15 --limit 5 --output output/cross_ticker_rankings/paper_20261106_followup_aapl.json
```

Artifacts:

- `output/cross_ticker_rankings/paper_20261106_followup_aapl.json`
- `output/cross_ticker_rankings/paper_20261106_followup_aapl.md`

The process used one Paper Gateway client at `127.0.0.1:4002`, connected
successfully, received market-data type 1 (Live), and passed the RTH gate. The
AAPL stock snapshot remained unavailable after the configured wait (about
4.2 seconds). The runner returned `status=blocked`, `candidate_count=0`, and
`ranked=0`, and it did not request an option chain. The four expiry-specific
errors preserve `underlying_quote_unavailable` and the provider reason.

The 2104/2106/2107/2158 messages in this run are farm-state notifications, not
quote values and not request failures. No order or what-if request was made.

### Current decision

The preflight gate is behaving as designed. Do not substitute an external
underlying quote into this IBKR-only acceptance run, because that would make
the option-chain snapshot and underlying timestamp non-synchronous. A future
retest can proceed when IBKR returns a positive, timestamp-eligible AAPL quote;
until then the blocked artifact is the correct result.

## 2026-11-06 assignment and deliverable gate

The four-strategy comparator now calls the existing Module 29 assignment-risk
logic for every short call and short put. It preserves the diagnostic model
candidate, but an executable short leg must now provide the relevant risk
context:

- short call: explicit covered-share status or margin authorization;
- short put: explicit cash-secured status or available assignment capital;
- standard or adjusted deliverable status; and
- assignment / early-exercise risk assessment from moneyness, time value,
  expiry distance and available ex-dividend data.

High assignment or early-exercise risk blocks execution. Medium risk, unknown
coverage/capital, missing deliverable data, or missing ex-dividend evidence
remain `review_required`. Short-leg contractual expected value is also exposed
as `assignment_adjusted_expected_value_per_contract`; the adjustment is a
transparent risk penalty, not a calibrated probability.

Regression coverage now includes unauthorized short legs, an authorized
cash-secured short put with an explicitly standard deliverable, a covered
short call with high assignment risk, and an adjusted contract with missing
deliverable data. This does not yet implement account-specific IBKR margin
what-if calculations; callers must provide `account_context` when they want an
execution-eligible short-leg assessment.

## 2026-11-06 handoff: live read-only ranking, logging and resource controls

### Purpose of this work

The engineering target remains a trustworthy, read-only US equity-option
decision aid. For a requested symbol and expiry it must scan the listed strikes
and compare long call, long put, short call and short put independently. The
result must show the delta band, premium or credit, capital requirement,
breakeven, maximum payoff bounds, model POP/touch estimates, liquidity and
execution status. When no expiry is supplied, the default universe is listed
expiries from 30 through 90 calendar days; same-day and sub-30-day expiries are
excluded unless the caller explicitly requests them. A model probability is an
uncalibrated scenario estimate until reviewed, non-overlapping option outcome
labels and out-of-sample calibration exist; it is not a historical win rate.

### Completed in this continuation

1. **IV root-solver log correction.** Black--Scholes trial inputs, trial
   prices and validation messages are now DEBUG. The IV solver suppresses
   per-trial low/high-volatility warnings and emits the converged final IV and
   final abnormal-value warning once. Regression coverage confirms that 0.10%
   and 500% trial values are not emitted as INFO market values.
2. **Short-strategy cost semantics.** The comparator now keeps debit cost and
   credit received separate and adds `comparison_cost_per_contract` with an
   explicit basis. Long legs use observed ask premium; short puts use the
   strike-times-multiplier assignment-capital proxy; short calls use the
   spot-times-multiplier covered-share/margin proxy. The report no longer shows
   `cost=None` for every short leg and never calls received credit a cost.
   These proxies do not authorize a short trade or replace an IBKR margin
   what-if result.
3. **Optional-client resource control.** `DataFetcher` accepts
   `initialize_optional_clients=False`. The read-only cross-ticker runner and
   scanner service now reuse the one connected IBKR client and do not initialize
   or credential-validate Yahoo v2, Finnhub, FRED, Finviz, RapidAPI, Alpha
   Vantage or Massive clients at startup. The local yfinance reader remains
   available only if a historical fallback is actually reached, and that path
   is recorded. This removes unnecessary startup requests and avoids the
   appearance of several simultaneous market-data clients.

### Verification results

- Independent numerical model benchmark: **33/33 passed** in
  `output/model_benchmarks_20261106_followup.json` (the prior benchmark also
  remains at `output/model_benchmarks_20261106.json`). It covers European
  Black--Scholes and Greeks, IV round-trip, put-call parity, CRR bounds,
  multiplier/cost units and same-day expiry time handling. It is not a
  probability-calibration test.
- IV/ranking/resource focused tests: **82 passed**, then **46 passed** after
  the optional-client and cost-field additions; the IV logging regression is
  **1 passed**. The report/data/volatility/provider focused group passed
  **214 tests**. Each run had one existing `eventkit` event-loop deprecation
  warning and no test failure.
- The complete repository suite then passed **732 tests**, skipped 1, with 5
  existing deprecation warnings in 91.96 seconds. The warnings are the
  `eventkit` event-loop notice and FastAPI `on_event` lifecycle notices; none
  indicates a calculation or data assertion failure.
- The latest live Paper attempt used one client only (`client_id=1646`,
  `127.0.0.1:4002`, market-data type 1). IBKR returned no positive AAPL stock
  quote after the wait, so the runner wrote
  `output/cross_ticker_rankings/paper_20261106_strategy_rank_v3.json` and
  `.md` with `status=blocked`, zero candidates, and four
  `underlying_quote_unavailable` errors. It did not request an option chain and
  did not substitute Yahoo or another provider.
- The preceding successful live capture used one client (`client_id=1624`)
  and produced `paper_20261106_strategy_rank_v2.json/.md`: four requested
  expiries, 520 candidates and 16 compact ranked rows. Diagnostic model EV was
  available for 496/520 rows, while execution-eligible EV was 0/520. All rows
  were correctly marked `diagnostic_only` because IBKR did not provide OI
  provider-as-of or quote-condition evidence and the stock quote and option
  model underlying were not a synchronized timestamp pair.
- A read-only cost-field recheck of that saved snapshot is available as
  `output/cross_ticker_rankings/paper_20261106_strategy_rank_v2_cost_rechecked.json/.md`.
  It recomputed the new debit/credit/capital fields without refreshing IBKR;
  its header explicitly says it is historical and not current market guidance.

### Provider and connection findings

During the successful capture, the IBKR historical AAPL request returned Error
162 stating that a TWS session was connected from a different IP. The data
fetcher recorded the failed IBKR historical attempt and used yfinance for the
200-day daily fallback. This is a provider/session issue, not evidence that
yfinance and IBKR values are interchangeable. The current single-client
preflight also confirmed that only one `ibgateway` process was running when
checked; farm messages 2104/2106/2107/2158 are connection-state notices, not
prices.

### Still incomplete

1. A fresh RTH scan with a positive IBKR underlying quote is still needed after
   the latest blocked attempt. Until then the v2 ranking is the latest usable
   capture, not current market guidance.
2. OI as-of timestamps and quote-condition fields remain unavailable through
   this IBKR snapshot surface. Execution eligibility must stay blocked or
   review-required; no value may be invented from the observation timestamp.
3. Stock quote and option model underlying timestamps remain mixed or unknown
   in the v2 capture. The price difference is surfaced, but synchronization is
   not repaired by copying one value over the other.
4. Short-strategy capital figures are explicit proxies. Account-specific
   margin, covered-share state, cash-secured state and adjusted deliverables
   still require caller/account evidence.
5. Probability calibration, option quote replay labels, slippage/fill replay,
   complete American early-exercise/assignment lifecycle and full detailed
   Traditional Chinese localization remain open. Arithmetic benchmarks do not
   prove provider truth or empirical profitability.

### Next work order

1. Run one RTH Paper capture with a positive IBKR stock quote, the default
   no-expiry path, and verify that only 30--90-day expiries are scanned.
2. Resolve the Gateway/TWS session/IP conflict and persist synchronized stock,
   option, IV, Greeks and OI observations with contract IDs and deliverables.
3. Re-run the formula audit on the new snapshot, including multiplier,
   intrinsic/extrinsic value, breakeven, payoff bounds and IV unit lineage.
4. Collect non-overlapping entry/exit option-quote labels, run purged and
   embargoed out-of-sample calibration, and only then revise probability or
   confidence wording.
5. Add account-specific margin/assignment evidence and finish the remaining
   report localization before any execution recommendation is allowed.

### Completion assessment at this handoff

The deterministic arithmetic and core diagnostic ranking path are substantially
implemented, but the complete trustworthy trading-decision goal remains about
**55--60%** complete. The remaining work is mainly empirical validation and
provider/contract provenance, rather than another unverified score tweak. The
system remains read-only and no order was submitted in this continuation.

## 2026-11-06 final handoff update
### 本次目的

在關機前留下可直接接續的工程狀態：確認未指定到期日的預設規則、修正
JSON 生命週期欄位、處理 IV 求根器的診斷值日誌，並用一個 Paper Gateway
client 做一次 RTH 讀取驗收。這次仍然只讀取市場資料，沒有下單。

### 本輪已完成

1. `scripts/run_cross_ticker_rank_scan.py` 現在在成功結果頂層明確寫入
   `status=completed` 和 `expirations`；不需要從 Markdown 或巢狀欄位推斷。
2. 沒有任何 IBKR 到期日在預設 30–90 日範圍時，錯誤列表現在會為每一個
   ticker 建立完整的 `key/ticker/error/reason` 記錄，不會產生錯誤的字典清單
   結構或遺失股票代號。
3. Black–Scholes IV 求根器、Greeks 和美式定價器的內部試算不再把求根邊界
   值當成市場 IV 日誌。未收斂結果會標示為
   `bounded diagnostic IV (do not use as market IV)`；0.1% 或 500% 只代表
   求根器邊界，不能作為報價、勝率或分析輸入。新增的回歸測試確認這項語意。

### 最新完整測試

```text
734 passed, 1 skipped, 5 warnings in 91.94s
```

5 個 warning 是既有的 eventkit/FastAPI deprecation 提示，沒有測試失敗，
也沒有計算或資料斷言錯誤。針對性 IV、排名、American pricing 測試為
10 passed，掃描器和 IV logging 測試為 13 passed。Python 編譯通過；本輪
修改檔案的 `git diff --check` 通過。整個 worktree 仍有其他先前修改，未在本輪
重寫或清理。

### 最新 IBKR Paper RTH 驗收

驗收檔案：

- `output/cross_ticker_rankings/paper_20261106_no_expiry_default_recheck2.json`
- `output/cross_ticker_rankings/paper_20261106_no_expiry_default_recheck2.md`
- `output/cross_ticker_rankings/paper_20261106_no_expiry_default_recheck2.log`

使用一個 client（`client_id=1577`，`127.0.0.1:4002`，Paper，market-data
type 1，RTH 通過）。IBKR 成功列出到期日並取得 4/4 快照：

- 2026-12-11（36 日）
- 2026-12-18（43 日）
- 2026-12-24（49 日）
- 2027-01-15（71 日）

結果明確為 `status=completed`、512 候選列（每一個到期日 128 列，四種
策略各自排名）、5 個輸出排名列。診斷模型 EV 在本次快照為 182/512，
execution-eligible EV 為 0/512；所有列仍是 `diagnostic_only`，因此不能把
任何一個行使價稱為最高勝率、最高性價比或可執行建議。當時 AAPL 底層觀察價
為 343.685 美元。

本次鏈的流動性和模型資料覆蓋會隨 snapshot 改變：12-11 的 two-sided quote
數為 0，12-18 為 64，12-24 為 13，01-15 為 14。這些差異會保留在報告，
不會用舊快照補值。IBKR snapshot 仍沒有 quote-condition 和 OI provider-as-of；
股票與期權 model underlying 的同步時間也不足，所以 execution gate 維持阻擋。

### 本次重新發現並已處理的問題

第一次 recheck 的原始日誌仍出現 `0.1252%`、`500.00%` 及其他 250% 試算值。
追查後確認不是市場 IV 被轉換成這些數字，而是 Greeks/美式定價器內部再次呼叫
Black–Scholes 時使用預設 validation logging，繞過了 IV 求根器的抑制。已在
美式基準計算和 Greeks 輸入檢查中關閉這種重複日誌；第二次 recheck 的 log 已找不到
這些字串。數值品質閘門仍保留，並沒有把異常 IV 當成有效資料。

### 尚未完成（不可在後續報告中省略）

1. `diagnostic_only` 仍不是歷史勝率。需要非重疊 entry/exit option quote labels、
   實際成交/滑價或明確 replay、purged CV、embargo 和 out-of-sample calibration。
   目前合併的 21 批 Paper 資料有 2,820 observations，但 0 個已標籤樣本。
2. OI 的 provider as-of、quote-condition、同步 underlying/option timestamp 和
   Gateway/TWS session/IP provenance 尚未完整。不能以同一 observation timestamp
   假裝 OI 或報價條件已確認。
3. Short call/short put 的 capital 仍是透明代理值，不是 IBKR account-specific
   margin what-if；covered shares、cash-secured 資金、deliverable、股息和
   assignment/early-exercise 生命周期仍需帳戶證據。
4. 完整報告的舊詳細欄位尚未全部繁體中文化；這與數學測試通過是不同問題。
5. 目前整個「可信交易決策」工程仍約 **55–60%**。本輪提高了驗收和日誌可信度，
   沒有因為一次成功 snapshot 就提高實證校準完成度。

### 後續接續順序

1. 下一個 RTH 時段仍只用一個 Paper client，先解決 Gateway/TWS session/IP
   衝突，再重跑無 `--expiration` 的命令；保存 stock、option、IV、Greeks、OI、
   conId、multiplier、deliverable 的同一批時間證據。
2. 對新快照做獨立公式審計：intrinsic/extrinsic、breakeven、最大損益、乘數、
   IV 百分比/小數單位、日曆日/交易日和 American value bounds。
3. 先累積非重疊 option quote replay 與 entry/exit labels，再執行 purged/embargo
   walk-forward calibration；在此之前維持模型估計字眼。
4. 加入 IBKR account margin/what-if、covered call、cash-secured put、adjusted
   contract 和 assignment evidence；未通過就保持 `NO_TRADE`/`diagnostic_only`。
5. 完成使用者報告詳細欄位繁體中文化及一致性檢查，最後才重新評估完成度。

## 2026-11-06 行使價覆蓋定義修正及最終交接

### 新發現及已修正：sec-def 與實際合約覆蓋分離

IBKR 的 `reqSecDefOptParams` 會列出理論可用的行使價，但不保證指定到期日
每一個行使價都有可建立的實際合約。舊流程把這個理論集合直接與
`reqContractDetails` 回傳列比較，會把不存在的行使價誤報為遺失，並錯誤地
把有效鏈標成 `incomplete_all_requested`。

現在覆蓋欄位分開記錄：

- `listed_strike_count`、`secdef_contract_count`：sec-def 理論集合；
- `contract_detail_strike_count`、`contract_detail_pair_count`：實際
  `reqContractDetails` 合約集合；
- `secdef_only_strike_count`、`missing_secdef_contract_count`：只在理論
  集合出現、但沒有實際合約的結構診斷；
- `missing_contract_count`：實際合約行使價缺少 Call 或 Put 一邊，這才會令
  實際全行使價掃描不完整；
- 只有所有實際合約行使價的兩邊都回傳，才會標示
  `full_strike_coverage=true`、`strike_scope=all_available`。

測試已覆蓋「實際合約單邊缺失」和「只在 sec-def 出現的行使價」兩種情況。

### 修正後 Paper RTH 驗收

驗收檔案：

- `output/cross_ticker_rankings/paper_20261106_coverage_fix_recheck2.json`
- `output/cross_ticker_rankings/paper_20261106_coverage_fix_recheck2.md`

本次只使用一個 Paper Gateway client（`1867`，`127.0.0.1:4002`），market
data type 1，RTH 通過。AAPL 股票正價觀察值約 `$343.48`。未指定到期日時，
系統只選取 30–90 個日曆日內的四個到期日：2026-12-11（36 日）、
2026-12-18（43 日）、2026-12-24（49 日）及 2027-01-15（71 日）。

4/4 快照完成，共 1,164 候選列。四個快照的實際合約覆蓋均為
`all_available`，`missing_contract_count=0`。sec-def-only 行使價數量依次為
68、29、102、34；這些現在只是結構診斷，不再被當成遺失的可交易合約。
整個流程只讀取資料，沒有下單。

執行閘門仍阻擋所有候選：IBKR snapshot 沒有 OI provider-as-of 和
quote-condition 證據，股票報價與期權 model underlying 也沒有證明是同步時間。
因此所有排名仍是 `diagnostic_only`；排名分數、POP、觸及機率和 EV 是模型／
情境估計，不是歷史勝率或交易授權。

### 驗證結果

```text
56 targeted tests passed, 1 existing eventkit warning
737 passed, 1 skipped, 5 warnings in 89.81 seconds
```

完整測試的 5 個 warning 是既有 eventkit/FastAPI 生命週期棄用提示，沒有計算或
資料斷言失敗。工作區還有之前工程修改；本次交接新增的是覆蓋修正、回歸測試、
Paper 驗收檔和本節記錄。

### 後續處理順序

1. 每次 RTH 驗收只保留一個 Paper client；先處理 Gateway/TWS session/IP 衝突，
   再保存同步的 stock、option、IV、Greeks、OI、conId、multiplier、deliverable
   證據。
2. 對新快照重跑獨立公式／合約審計：intrinsic、extrinsic、breakeven、最大損益、
   乘數、IV 單位、日曆／交易日及 American value bounds。
3. 累積非重疊 option quote entry/exit labels、成交／滑價證據，再做 purged、
   embargoed、out-of-sample 概率校準。
4. 加入帳戶級 IBKR margin/what-if、covered-share、cash-secured、adjusted
   deliverable 和 assignment/early-exercise 證據；未通過就保持
   `NO_TRADE`/`diagnostic_only`。
5. 完成詳細報告繁體中文化並重跑一致性檢查。

目前「可信交易決策」工程仍約 **55–60%**；本次改善合約來源追溯，沒有新增
實證概率證據。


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

### 修復

- `main.py` 的共用期權入場報價解析器現在只接受買方 ask 或賣方 bid。若缺少正值的對手價，回傳不可用，不再以 mark、mid、last 或反方向報價代替入場價。這避免用不可成交參考價計算成本、損益平衡點及預期值。
- 非 `buy` / `sell` 的入場方向會明確拒絕。
- 新增測試覆蓋買賣方向、缺少對手價時 fail-closed，以及非法方向。
- Module 27 主流程到期比較項目現在也要求 ask/bid；缺少該側報價時不採用 mark/last 產生到期分數。
- Module 26 不再把缺少的 Delta/Theta 補成 ATM Delta/零 Theta，不再用固定 30% 或底層波動率代替所選期權 IV，也不再把缺少權利金補成 1 美元。Call/Put 分別使用各自合約 IV；IV 單位不明時保留缺值。指標缺失時分數標示 partial、比較結論暫停、動作為 REVIEW，不提供倉位建議。

### 測試

```text
報價入口、Module 26/27 與報告管線針對性回歸：52 passed，1 warning
完整 pytest（包含 Module 27/26 fail-closed 修正及缺項報告防護）：754 passed，1 skipped，5 warnings，100.00 秒
```

五個 warning 是現存 eventkit/FastAPI event-loop 和 lifespan deprecation 提示。修改檔的 `git diff --check` 通過；Git 對部分既有 LF/CRLF 行尾差異仍有提示，不構成測試失敗。

### IBKR Paper 唯讀連線檢查

產物：`output/cross_ticker_rankings/paper_20261106_connectivity_smoke.json`

使用一個 client（1898）連接 `127.0.0.1:4002`，取得 AAPL 快照及 IBKR 到期日元資料後立即斷線，沒有送單。連線成功，到期日元資料回傳 24 個日期。執行時為美股常規交易時段以外，IBKR 回報 market data type 2（Frozen）；AAPL 報價標記 `freshness=unknown`、`realtime_eligible=false`、`quote_usable_for_execution=false`，所以這次只驗證 Paper 連線與元資料讀取，不是盤中報價驗收，也沒有用快照數值做推薦。

快照的 tick 接收時間是本機觀察時間，IBKR source timestamp 未提供；系統正確保留未知新鮮度並阻止執行資格。下次盤中驗收仍須記錄同步股票/期權行情來源時間、合約身份及報價品質。

### 接續工作順序

1. 美股 RTH 時段以單一 Paper client 重跑無指定到期日流程，核對 30–90 日到期日、所有實際合約行使價、四種策略排序、報價來源與 execution gate；不得將 Frozen 或時間戳未知數據列為可執行。
2. 對排名候選獨立重算 intrinsic/extrinsic、breakeven、到期損益、乘數/交割物、IV 單位、Greeks 合約映射與日期基準。
3. 收集非重疊 option quote replay 的進出場標籤，再做 purged/embargoed 樣本外校準；在驗證前，POP、touch probability、confidence 與 EV 仍屬模型情境估計。
4. 補齊帳戶層級 margin/what-if、short call 覆蓋、short put 資金、調整合約與提前指派證據。
5. 完成繁體中文報告與一致性/引用檢查；執行決策仍維持 `diagnostic_only` / `NO_TRADE`，直到行情、校準與帳戶執行閘門通過。

## 2026-11-06 第一批整合修復：到期日與期限一致性

### 本輪完成

- 將 DataFetcher 的到期期限計算集中到 `_get_option_expiration_context`。期限以美東交易時區及期權到期交易時段收市時間計算 ACT/365，不再依賴執行機器的本地日期，也不再把剩餘期限四捨五入成整數日。
- IBKR 缺少 IV 或 Greeks 時的美式 CRR 反推、`get_option_greeks`、IV 驗證、理論價格及完整分析資料中的 ATM IV 反推，都改用相同的到期期限來源。當日到期只在收市前保留實際剩餘小數期限；到期收市後或非交易日則停止計算。
- DataFetcher 在請求期權鏈前也會驗證明確指定的到期日仍在有效交易時段；收市後或非交易日不會先下載鏈資料再由下游拒絕。
- Module 27 的跨到期日掃描改用同一個 `select_listed_expirations`；未指定到期日掃描所有符合 30–90 日的上市日期，明確指定的到期日仍可超出預設區間。
- 計算 provenance 保留日曆日、ACT/365 期限及美東計算時刻，避免報告把本地時區時間誤作市場觀察時間。
- 新增 DataFetcher 完整分析路徑測試：到期清單含 30 日以下、30–90 日內及 90 日以上日期時，確認鏈請求使用最近的合資格上市日期；沒有合資格日期時不發出期權鏈請求。
- 修正 BR-01 進度測試的合成資料：固定其評估時鐘、移除假交易日曆 mock，並 mock DataFetcher 建構，避免測試啟動 Yahoo/Finnhub 等外部客戶端。這是測試環境修正；產品流程仍會拒絕過期合約。

### 驗證

- 全套 `pytest -q`（涵蓋期限入口驗證及 Module 27 共用選擇器的最後一輪）：762 passed、1 skipped、5 個既有 deprecation warnings，76.86 秒。
- DataFetcher、期限日曆、Module 22/27/32、報告一致性及 progress 測試組：127 passed、1 個既有 warning。
- 期限日曆、Module 27 期限選擇及 progress 測試組：33 passed、1 個既有 warning。
- 到期日/DataFetcher/IBKR 本地反推整合測試（含指定到期日收市後拒絕）：24 passed、1 個既有 warning。
- `py_compile` 及 `git diff --check` 通過。Git 顯示的是既有檔案換行格式警告，沒有 whitespace error。

### Paper 與尚未驗收項目

本輪執行 pytest 時已是美股盤後，因此沒有另開 IBKR client 或把 Frozen 行情當即時驗收。最近一次可用的 RTH Paper 證據仍是 `output/cross_ticker_rankings/paper_20261106_coverage_fix_recheck3.json` 和對應 Markdown；該次是單一 Paper client、唯讀、1,164 個候選，execution-eligible EV 為 0，所有結果維持 `diagnostic_only`。

下一步按順序：

1. 下一個 RTH 時段用單一 Paper client 重新記錄股票與期權報價、IV、Greeks、OI、conId、乘數、交付標的及來源時間，確認時間同步與報價狀態。
2. 以該次快照逐合約獨立重算內含/時間價值、損益兩平、到期損益、IV 單位及美式價格界限，將錯價與映射問題分類處理。
3. 收集含進出場價格、滑價及費用的非重疊期權結果標籤，完成 purged/embargoed 樣本外校準後，才把模型機率稱為勝率或信心值。
4. 補入帳戶層級 margin、covered call、cash-secured put、調整合約與提前行權/指派證據；通過前維持 `diagnostic_only` / `NO_TRADE`。

### 下一批分批執行方案（先盤外，RTH 集中驗收）

原則：不要在 RTH 時段修改程式或跑全套 pytest。RTH 是有限的 live-data 驗收窗口；進入前要先完成程式、回歸測試、腳本 preflight 和停止條件。

#### 第 1 批：盤外公式與舊快照重算

- 使用已保存的 Paper 快照，獨立重算候選合約的 Call/Put 內含價值、時間價值、買入/賣出 breakeven、到期損益與最大損失/最大收益，逐項核對 multiplier、right、strike、expiration、conId 及 IV 單位。
- 擴充或修正 formula audit，使「欄位互相一致」與「公式獨立重算通過」分開顯示；缺失字段不得視為通過。
- 對已知 579 條低於 intrinsic 的報價按 bid/ask/mark、quote status、合約身份及時間戳分類。舊快照只作靜態診斷，不推斷現時行情。
- 驗收：手算基準案例與 property/regression tests 通過；保存的歷史快照產生逐行差異清單，不能只回報單一 PASS/WARN。

#### 第 2 批：盤外資料 lineage 與報告校驗

- 逐項追查 stock/option/IV/Greeks/OI/利率/股息輸入來自哪個 provider、原始值和單位、轉換值、抓取時間、cache hit/fetch 次數及合約鍵。
- 查出相同數據被重複請求或同一報告重複計算的路徑，補請求 ledger 與測試；確認 cache key 含 ticker、expiration、contract identity 和需要的 refresh context。
- 用保存報告驗證中英文摘要、主要到期日、30–90 日規則、比較表與摘要是否同一批候選，以及 warning 是否清楚說明檢查範圍。
- 驗收：歷史快照重跑不需要 Gateway；source/unit/contract mismatch 必須能指出欄位和值，資料不足時 fail closed。

#### 第 3 批：RTH 前 preflight（盤外完成）

- 準備單一 Paper client 的唯讀驗收命令、固定輸出路徑及 run-id；檢查 Gateway 連線、port、client-id 衝突、market-data type、系統時間和 30–90 日到期清單。
- 腳本先做小型 connectivity/freshness probe，再按同一 run 收集股票與期權的 bid/ask/last/model IV/Greeks/OI、quote condition、source timestamp、conId、multiplier、deliverable 及 contract coverage。每階段即時落盤記錄進度。
- 預先定義停止條件：非 RTH、Frozen/delayed、時間戳缺失、underlying/option 不同步、contract identity 不完整、coverage 不全或 broker request timeout 時，不擴大掃描、不重複開 client，記錄原因後結束。
- 驗收：使用 mock/saved data 測試完整輸出和 abort paths；完成 py_compile、聚焦測試及全套 pytest。所有程式碼凍結後才排 RTH。

#### 第 4 批：單次 RTH Paper 集中驗收

- 只開一個 Paper client，不送單。先取得一個流動性高的代表合約做 freshness/identity probe；通過後，再一次掃描預先定義的 ticker、30–90 日到期日和全鏈候選。
- 同一 run 產生原始 payload、標準化 snapshot、formula-audit 結果和簡明 Markdown，不分別重複連線或多次重抓同一數據。
- RTH 時段只處理 live-data 特有失敗；若需改程式，記錄證據後停止該次驗收，盤外修正並重跑測試，下一 RTH 再驗，不在當場反覆試跑消耗市場時段。
- 驗收：完整記錄成功/失敗 ticker、合約覆蓋、報價新鮮度/同步、source lineage、formula-audit 差異及每步耗時。未通過的 gate 保持 `diagnostic_only` / `NO_TRADE`。

#### 第 5 批：歷史結果與帳戶風險（不依賴單次 RTH）

- 盤外建置非重疊 option quote replay entry/exit labels、費用與滑價欄位、expiry/assignment outcome 和 purged/embargoed out-of-sample calibration；樣本數不足時只報模型情境估計。
- 加入帳戶特定 margin what-if、covered shares、cash-secured 資金與 adjusted deliverable 證據。這些需使用者帳戶資料或 IBKR paper what-if，不可以名義資金 proxy 宣稱可交易。
- 驗收：先用合成和保存樣本測流程；只有資料來源與標籤審核通過後才計算校準結果，否則明確標成不可校準。

#### 下一個 RTH 開始前的硬性就緒條件

1. 盤外 formula audit 和 source-lineage 測試完成，至少有一份保存快照的逐項驗算結果。
2. 單一 client 驗收腳本已在 mock/saved data 下通過成功、timeout、Frozen、timestamp 缺失及 contract mismatch 路徑。
3. 全套 pytest 綠燈，記下耗時和 warning；RTH 時不再跑全套測試。
4. 先列好 ticker/expiry/候選數上限和停止條件；一次掃描達到門檻後落盤並停止，不用多個 client 並行來追求表面速度。

## 2026-11-06 盤外公式審計第一輪：保存快照

本輪只讀取既有產物，沒有連接 Gateway，也沒有把歷史數值當作目前行情：
`output/cross_ticker_rankings/paper_20261106_coverage_fix_recheck3.json`。

### 核對結果

- 快照含 582 個合約報價（291 Call、291 Put），四策略各評估 291 個候選，共 1,164 個候選。該次報告的 execution-eligible EV 為 0/1,164，所有候選均為 `diagnostic_only`。
- 以報告使用的 AAPL 現股價格 343.93（本機觀察時間 2026-11-05 19:37:00 UTC）重算內含價值：Call 有 289 個 ask、Put 有 287 個 ask；可用買入 ask 中沒有低於內含價值者。Short Call 有 256 個 bid、Short Put 有 218 個 bid；其中 105 個 Call bid 與 73 個 Put bid 低於內含價值，合計 178/474 個可用 short entry bid。
- 這 178 個低價 bid 是賣方可以拒絕的不具競爭力報價，單憑此項不能判定 IBKR 原始數據錯誤。盤外追蹤已確認舊掃描可把它們用於診斷 EV；第 1 批已修正為 entry 價格 invalid、停止模型 EV 並阻止執行。逐合約核對結果見 `output/cross_ticker_rankings/formula_audit_paper_20261106_recheck3.json`。
- IBKR 回報的 source timestamp 在 582/582 合約中都不可用；本機 tick observation time 大多有保存。quote condition 在 582/582 合約中不可用。乘數皆為 100，conId/localSymbol 均存在。
- 55 個快照缺少 option-model underlying price；33 個快照缺少 Greeks 與 IV；bid 缺失 108 個、ask 缺失 6 個、mark 缺失 33 個。缺失值不得當成通過，也不應用來計算內含價值。
- 對同時具有百分比及小數 IV 的 549 個合約，核對 `percent / 100 == decimal` 全部一致；其餘 33 個是 IV 缺值，未納入轉換通過數。

### 接續的盤外工序

1. 已完成：從保存鏈重建 1,164 個四策略候選，逐合約獨立核對內含價值、時間價值、損益兩平、每張合約 debit/credit、最大收益/損失及 IV 單位。七類算術欄位都是 0 差異；不可計算欄位另外計數，沒有當成通過。審計摘要與逐合約明細見 `output/cross_ticker_rankings/formula_audit_paper_20261106_recheck3.md` 和 `.json`。
2. 已完成：追蹤並阻止 178 個低於內含價值的 short bid 產生模型 EV，增加 short call/put、長倉和報告一致性回歸測試。
3. 接續：完成保存報告與來源 lineage 的比對；RTH 腳本 preflight 和測試全部通過後，再安排一次單一 Paper client 的唯讀驗收。
### 第 1 批修復結果：short bid 低於內含價值

依保存快照確認，報告使用現股價格 343.93 時有 105 個 Short Call bid 和 73 個 Short Put bid 低於內含價值（共 178/474 個可用 short bid）。該快照的 execution-eligible EV 原本為 0/1,164，沒有產生可執行建議；但跨策略掃描的模型輸入閘門仍可能把此類 bid 用於診斷 EV，品質資料日後補齊時也沒有獨立的價格阻擋規則。

已完成的盤外修正：

- 比較器與跨策略掃描都對策略實際 entry side 驗證內含價值：long 使用 ask，short 使用 bid。entry 報價低於內含價值時設為 invalid、阻止 execution eligibility，並且不產生模型機率或 EV。
- 低價 bid 只代表它不適合當作本策略的模型 entry，不能單憑此事說 IBKR 原始數據錯誤；報告已分開說明這兩件事。mark/last 仍保留為非執行參考值，不會替代有效 entry quote。
- 公式審計會把舊報告中「entry quote 低於內含價值但仍有 EV/機率」列為警告；增加 short call、short put、長倉、跨策略 EV 閘門和報告一致性測試。
- 為避免測試夾帶不合理數據，把資料來源追蹤測試的合成行使價調至與現股價格一致；測試仍驗證 IBKR 來源和篩選資訊的保留。

驗收結果：

```text
聚焦回歸：166 passed，1 個既有 eventkit warning
全套 pytest：763 passed，1 skipped，5 個既有 deprecation warnings，70.45 秒
```

本輪沒有連接 Gateway；以上只驗證程式規則和保存快照的數值。下一步仍是在盤外補完逐行公式/來源 lineage 對照及 RTH preflight；完成後才用一個 Paper client 做一次唯讀即時行情驗收。

## 2026-11-06 盤外分批修復：快取命中計數與單一 RTH client

### 發現與修正

上一版本的 `_cache_and_return_runtime_payload` 在寫入資料後又經由
`_get_runtime_cache_entry` 返回。後者會記錄一次 `cache_hit`，所以每次真正
擷取都被重複算成一次命中。保存的 AAPL 報告記錄 10 次實際擷取及 14 次命中；
其中 10 次命中是這個記錄路徑造成的假命中，不能用來判斷重複向 provider 請求。

已改為在寫入後直接返回隔離副本；只有後續讀取同一 cache key 才會記作命中。
這不會改變資料內容或模型公式，但會讓新的報告正確反映 fetch/cache activity。
舊保存報告不會被改寫，需在之後重跑才會得到新的計數。

### RTH client 流程修正

原本的 `run_rth_option_evidence_session.py` 會依次啟動 ranking、account/FX
和 quote-quality 三個子程序；每個子程序都可能開自己的 IBKR client。這不會
讓同一份鏈資料變快，反而增加 client-id 衝突、重複訂閱和判讀不同快照的機會。

現在 ranking runner 可在同一個已連線的 Paper client 內完成：

- 跨 ticker、到期日和行使價的唯讀掃描；
- RTH、Live market-data gate、K 線和抽樣 quote-condition probe；
- 帳戶持倉、margin、Greeks 和 FX conversion 的唯讀證據。

RTH evidence session 已改為使用這個單一 client 路徑（`--with-rth-quality`
及 `--with-account-evidence`）。獨立 probe 腳本仍保留給單獨診斷，但不再由
整合驗收流程重複開連線。全程不送單、不請求 what-if、不自動套用 outcome label。

### 本輪驗證

- `tests/test_data_fetch_ledger.py`、RTH scheduler/session 測試：18 passed。
- 全套 `pytest -q`：765 passed、1 skipped、5 個既有 deprecation warnings，
  72.21 秒（包含同一 Paper client 身分驗收測試）。
- `py_compile` 及 `git diff --check` 通過；Git 顯示的 LF/CRLF 是既有換行格式
  警告，沒有 whitespace error。
- dry-run preflight 確認整合 session 仍標記 read-only、order submission disabled，
  而且 quality/account 證據都標示為同一 ranking client 內嵌步驟。
- 另修正整合 session 的到期日參數為可選；省略 `--expiration` 時會沿用
  IBKR 上市清單的預設 30--90 日選擇規則。相關 RTH session 測試通過。
- 在後續加入單一 client 與嵌入 probe 的停止路徑測試後，再跑全套
  `pytest -q`：765 passed、1 skipped、5 個既有 deprecation warnings，
  72.21 秒。

### 之後的分批順序

1. **盤外（現在可做）**：保存快照公式重算、資料來源/單位/合約鍵 lineage、
   cache ledger 和所有 mock stop paths；所有測試先完成。
2. **RTH 前**：固定 ticker、到期日及候選上限，先做腳本 dry-run；確認只會
   建立一個 Paper client，並預先設定非 RTH、Frozen/Delayed、時間戳缺失、
   contract identity 不完整和 timeout 的停止條件。
3. **下一個 RTH**：只執行一次整合 session，使用單一 Paper client、唯讀、
   不送單。先做連線、Live/RTH、代表合約 probe，通過後才掃描預定的 30--90
   日到期日及全行使價；任何 gate 失敗立即落盤並停止。
4. **RTH 後盤外**：逐合約獨立重算並分類異常，重跑報告審計；需要改程式時
   回到盤外，不在 RTH 反覆修改和重連。
5. **長期盤外**：收集含進出場價、滑價、費用和指派處理的非重疊結果標籤，
   完成 purged/embargoed 樣本外校準前，機率只可稱為模型情境估計，不能稱
   為已驗證勝率。

## 2026-11-06 22:24 HKT 工作狀態與 covered call 修正

### 執行狀態

- 檢查時沒有 `pytest`、Python 測試程序或本次工作建立的 IBKR client；只有使用者已開啟的 Gateway（PID 12880），程序有回應。
- 因此工作不是被一個運行近 7 小時的測試卡住；目前是上一輪工具工作已結束，但沒有清楚交代停在哪裡。多小時是多輪盤外檢查、修正和測試的總跨度，不是單一測試耗時。
- 本次 `pytest -q` 用時 98.46 秒，結果為 755 passed、1 skipped、24 failed。舊紀錄中的 737 passed 是更早版本的結果，不能代表目前工作目錄已通過全套測試。
- 24 項失敗分布於 final trade plan 接線、報告本地化及數個模組格式器。它們是一般 assertion／欄位接線失敗，沒有測試超時或持續運行。詳細清單可由本次 pytest 摘要重現；修復前不得把目前版本標示為全套通過。

### 本批修正：備兌認購權利金

- `output_layer/report_generator.py` 不再以 mark、last 或 bid/ask 中間值代替賣方 bid 計算備兌認購收入。
- 欠缺有效正數 bid、有效行使價、正股價格或已確認足額持股時，回傳資料不足與 execution blockers，不輸出 entry credit、損益平衡、最大利潤或最大損失；摘要交易建議改為 `NO_TRADE`。
- 有可用 bid 時，權利金基準固定標示為 `bid`；盈虧以已提供持股成本為基礎，缺少持股成本時明確標記以現價代入。
- 更新 `tests/test_final_trade_plan.py`，覆蓋只有 mark/last、沒有 bid 的阻擋案例，以及有效 bid 的計算。

### 驗證與下一步

- 備兌認購的兩項針對性測試：2 passed。
- `py_compile` 與本次修改檔案的 `git diff --check` 通過。
- 本批測試也包含在全套測試的 755 個通過項目中；全套仍因另外 24 項報告測試失敗而未通過。
- 下一批先處理 final trade plan 的 governance scope、非明確到期日下殘留的 0DTE 提示、review/margin/timing/portfolio gate 接線；再按失敗清單修復格式器和繁體中文輸出。所有盤外測試通過後，再用單一 Paper client 做 RTH 唯讀驗收。

### 第 2 批盤外接線與機率治理

- 直接呼叫摘要生成時也會套用非明確到期日的 30--90 日規則；殘留的 0DTE/1DTE 建議會被改為「未明確指定 0--1 日到期日」的正股方向提示。
- 摘要明確加入 `module22_execution_mode_scope=candidate_ranking_only`，並在最終計畫中保留 Module 22 只是候選排序、不是下單授權的說明。
- `review_reference` 的 approved/rejected 狀態、approved strike/stop/target/quantity、entry timing 阻擋、portfolio risk breaches 和 IBKR margin snapshot 現在會帶入 `final_trade_plan`；拒絕、時機未到或投資組合風險阻擋時強制 `NO_TRADE`。
- 摘要一致性檢查新增：`TRADE` 必須對應 `execution_ready=true`，否則列為 `WARN`。
- 機率校準改為 fail-closed：沒有至少 30 個標籤且沒有樣本外驗證時，報告清除 `calibrated_probability` 聲稱，保留獨立的診斷樣本數，並只顯示啟發式信心代理值。書籍規則和未標籤快照不會提高信心度。

### 第 2 批驗證

```text
final trade plan、機率校準／驗證及 meta-label focused tests：31 passed，1 個既有 eventkit warning
py_compile：通過
git diff --check（本批檔案）：通過；只有 LF/CRLF 換行提示
```

全套測試的最新完整結果仍是 755 passed、1 skipped、24 failed（98.46 秒）；第 2 批已修正其中的 final trade plan 及校準治理缺口，尚未重跑全套。其餘失敗主要是舊格式器的英文字串斷言和未完成的報告本地化，不能當作全套通過。



## 2026-11-07 盤中 Paper 驗收與修正

### 工作狀態

本輪沒有卡住的 pytest 或長時間 Python 測試程序。完整測試在 69.59 秒完成：784 passed、1 skipped、5 warnings。RTH 驗收使用單一 IBKR Paper client，唯讀、不送單、不執行 what-if。

### 修正與驗收

- 修正 underlying provenance 未讀取 `current_price_observed_at` 的問題。新驗收代表列的正股與期權模型時間差為 6–58 秒，均標記 `same_window_small_difference`，不再錯報時間未知。
- `reqMktData(snapshot=True)` 完成後不再盲目呼叫 `cancelMktData`；只清理仍在 wrapper request map 中的訂閱。新 session 沒有 IBKR Error 300。
- FX 先確認合約 qualify；HKD/JPY 優先使用 IBKR 可用的 `HKDJPY` 反向報價。新 session 沒有 `Unknown contract: JPYHKD`，JPY 與 USD 換算均成功。
- 整合 RTH quality probe 改為重用排名階段同一份 quote snapshot，不再對相同合約重覆訂閱。
- 新增每列 `execution_block_reasons` 和全鏈 `candidate_execution_quality` 統計，報告分開顯示唯讀下單封鎖與候選行情品質封鎖。
- reconciliation 新增本次 session source 範圍；已核對本輪 collection、merged batch、empirical report：3 筆觀察、0 重複、0 mismatch。

Paper 驗收產物：

- `output/rth_evidence_20261107/rth_option_evidence_session_20261107_001639.json`
- `output/cross_ticker_rankings/paper_20261107_001639_rth_evidence.json`
- `output/cross_ticker_rankings/paper_20261107_001639_rth_evidence.md`
- `output/rth_evidence_20261107/collection/reconciliation_20261107_001639_rth_evidence.json`

行情驗收為 Live/RTH；未指定到期日時選到 2026-12-11、12-18、12-24、2027-01-15，全部在 30–90 日。4 個到期日各抓取一次，沒有 fetch error，合計 626 個期權合約、1,252 個策略候選。模型 diagnostic EV 有 897/1,252；execution-eligible EV 為 0/1,252，所有候選保持 `diagnostic_only`。

代表排名列：Short put 2026-12-18 K=315、Long put 2027-01-15 K=345、Short call 2026-12-11 K=360。其 EV/PoP 都是未校準模型情境估計，不能當成已驗證勝率。當前所有候選仍被 `quote_condition_unverified` 和 `open_interest_not_fresh` 阻擋：IBKR 未提供 OI as-of 日期，`reqMktData` 亦未提供 OPRA quote condition。部分 0 volume/OI 被保留為實際數值 0，與缺失值 `None` 分開處理；不能只憑 0 判定 API 錯誤。

### 後續工作

1. 查證可補足 OI as-of 與 quote condition 的資料來源和授權，未能驗證前維持 fail-closed。
2. 以保存快照繼續公式和資料 lineage 審計；累積足夠非重疊且已標籤的進出場樣本後，再做勝率校準。
3. 下一次 RTH 只用單一 Paper client 做一次唯讀驗收。

最終驗證：`pytest -q` 784 passed、1 skipped、5 warnings，69.59 秒；`py_compile` 通過；`git diff --check` 通過，僅有既有 LF/CRLF 換行提醒。

## 2026-11-07 報告繁體中文輸出與停滯檢查

### 執行狀態

- 開始檢查時沒有本次建立的 Python、pytest 或 IBKR client 程序；使用者已開啟的 IB Gateway Paper 程序仍在執行。
- 本次為 Markdown 輸出與標示修正，使用 2026-11-07 保存的 RTH JSON 快照重生報告，沒有再次向 IBKR 訂閱行情，避免重覆擷取同一批資料。
- 全套 pytest 曾在前段約 30 秒停留於 9% 進度；程序仍持續消耗 CPU，之後繼續輸出並於 71.12 秒完成，屬於某些測試耗時與輸出間隔較長，不是卡死。

### 修正與檢查結果

- 跨標的排名 Markdown 的欄位、策略名稱、到期日選擇狀態、資料品質原因、模型來源及候選摘要改為繁體中文；保留 AAPL、IBKR、RTH、Delta、EV、IV、HV、OI 等常用代號或業界縮寫。
- RTH session Markdown 改為繁體中文摘要；同一連線內完成的帳戶與報價品質步驟不再顯示內部英文狀態字串。
- 排名快照有 1,252 列候選，報價品質閘門通過數為 0；增加明確提示所有排名僅供診斷，不代表可執行交易或盈利預測。
- 「最低成本」按實際成本基準分別標為最低買入權利金成本、最低指派資金需求、最低備兌持股或保證金需求，並對診斷列明示「僅供診斷」。這避免把 K=5 的名義指派資金或缺少有效權利金的遠價合約誤讀為可交易建議。
- 以保存 JSON 重生：
  - `output/cross_ticker_rankings/paper_20261107_001639_rth_evidence.md`
  - `output/rth_evidence_20261107/rth_option_evidence_session_20261107_001639.md`

### 驗證

- 相關測試：19 passed、1 個既有 eventkit deprecation warning。
- `py_compile`：通過。
- 全套 `pytest -q`：786 passed、1 skipped、5 warnings，71.12 秒。警告為 eventkit 與 FastAPI 舊式事件生命週期 API 的棄用提示，沒有測試失敗。
- `git diff --check`：通過；輸出只有既有 LF/CRLF 換行提示。
- 本次修改只涉及 Markdown 格式與解讀標示，沒有改動行情或計算公式；因此沒有另開 IBKR Paper 連線。保存快照的行情時點仍以原始 JSON 的產生時間為準。

### 仍待處理

1. IBKR 本次沒有提供 OI as-of 日期與 OPRA quote condition，所有候選維持診斷狀態；先確認合規且可用的補充數據源，再考慮放行品質閘門。
2. 逐合約審計最低成本和策略排名的計算定義，特別是價外遠端行使價與無效／單邊報價；目前報告已明確標記診斷限制，但該排序邏輯仍需獨立驗證。
3. 保持保存行情快照和新標籤的非重疊收集；樣本外校準完成前不得把 EV/PoP 稱為已驗證勝率。

## 2026-11-16 盤前歷史快照重評與成本排名修正

### 目的與當前整體狀態

整個工程目標是讓使用者可用一份唯讀報告快速比較 Long Call、Long Put、
Short Call、Short Put 的價值、成本／權利金、最大盈虧和模型機率。沒有指定
到期日時，按 IBKR 已上市的 30--90 日到期日及全部可用行使價計算；期權資料
維持 IBKR 單一來源，不加入 TradingView MCP。PoP／觸及機率沒有經審核的非重疊
結果和樣本外校準以前，不得稱為實證勝率。

目前估算工程實作完成約 85--90%，整體可信度驗收約 55--60%。後者才是判斷
「結果是否可信」的主要比例。這是按功能與證據閘門粗估，不是精確工時或線性
計分。主要差距是完整候選鏈沒有任何可複核列、OI as-of 與 OPRA quote condition
缺少來源證據、沒有足夠已審核的同合約結果標籤供樣本外校準。

### 本輪發現與修正

- 以今天的系統時間重評 11 月 7 日舊快照，會將當時的報價全部錯判為過期；排名
  還會把舊到期日天數和當下 DTE 混用。報價品質、DTE、預測期限及進出場時機
  現在共用明確的 `evaluation_time`。即時掃描仍預設使用當下時間；歷史重評需明確
  傳入原行情時間。
- 新增 `scripts/revalue_saved_option_snapshot.py`。此工具以 IBKR 快照及已保存的
  預測脈絡重評，不連接 Gateway、不覆寫來源，保存原始 JSON 的 SHA-256，並在產物
  清楚標示歷史診斷而非目前行情。
- 重評 2026-11-07 AAPL 快照的 1,252 列候選。歷史有效雙邊入場報價中的最低成本為：
  Long Call $34／張（2026-12-18 K=400）、Long Put $32／張（2027-01-15 K=230）、
  Short Put 指派資金 $23,000（2027-01-15 K=230）。Short Call 的備兌持股資金代理值
  是 $34,426，對所有行使價相同，因此不選出任意行使價。這些只表示歷史成本比較，
  不等於最佳性價比。
- 12 個原報告 Top-3 同合約的 EV、PoP、DTE 均與重評完全相同。原始 JSON 未改動。
- 原始報告 `generated_at` 沒有 timezone，現有資料不能證明其與最後一筆行情時間的
  精確先後關係；重評產物記錄此限制，只用 IBKR 行情觀察時間作重評時點。後續需查
  正常生成路徑是否能一律輸出帶 timezone 的 UTC 時間。
- 新重評仍有 0/1,252 可供複核列、0/1,252 execution-eligible EV；897/1,252
  diagnostic EV 不是已驗證盈利結果。所有候選繼續被 OI as-of 與 quote condition
  缺失等品質閘門阻擋。
- 全套測試最初發現兩項日期依賴失敗：測試生成的到期日是週日，期權期限 helper
  正確返回 0，導致 IV／Greeks fallback 沒執行。測試改用有效月度到期日，期限由
  production helper 產生；這修正測試假設，不放寬行情品質政策。

### 產物與驗證

- 歷史重評 JSON：
  `output/cross_ticker_rankings/paper_20261107_001639_rth_evidence_historical_revaluation.json`
- 歷史重評繁中摘要：
  `output/cross_ticker_rankings/paper_20261107_001639_rth_evidence_historical_revaluation.md`
- 聚焦測試：79 passed。
- 保存快照重評相關測試：72 passed。
- 完整 Python 測試：792 passed、1 skipped、6 個依賴棄用 warning，70.24 秒。
- `py_compile` 與本次檔案 `git diff --check` 通過。
- 此次盤前沒有連接 IBKR Gateway；沒有新行情請求、委託或 Paper client。

### 後續順序

1. 盤外繼續審計合約身份／乘數、bid／ask 方向、內含價值、盈虧平衡點、最大損益、
   IV 百分比與小數轉換、Greeks 單位、同一 key 重覆提取、0 與缺失值區分；與獨立
   公式基準比對後再修正。
2. 分開呈現低權利金／低指派資金與性價比，不可用最低成本代表最高 EV。結果需並列
   delta、IV／skew、流動性、EV 和最大風險。
3. 下次 RTH 只用一個 Paper client，對 30--90 日到期日和全行使價做一次唯讀掃描，
   驗證市場資料類型、RTH、報價時間、合約 ID 和每 key 一次提取，不下單。
4. 查找有授權且提供 as-of 的 OI 與 quote-condition 來源；拿不到前維持封鎖。
5. 收集同一合約較晚時點報價，先 preview replay，再人工覆核標籤，最後做 purged／
   embargoed 樣本外校準；之前不宣稱已驗證勝率。

## 2026-11-16 工期與來源連通補充

現行剩餘工期及完整驗收條件已建立於
[`OPTION_SYSTEM_COMPLETION_PLAN_2026-11-16.md`](OPTION_SYSTEM_COMPLETION_PLAN_2026-11-16.md)。
P1–P5 預估 28–43 小時、2–3 次 RTH；按每天約 6 小時，目標 5–8 個工作日，暫定
2026-11-20 至 2026-11-25。前提是必要數據可取得、沒有重大新缺陷；否則必須修訂。
結果標籤／校準另需約 8–16 小時主動工作及觀察時間；新 30–90 日策略的首輪可評估窗口
約 6–15 週，樣本或校準未達標仍不得宣布整體 100%。舊完成百分比不是正確率。

本次新增 `scripts/probe_provider_connectivity.py`，在 09:52 UTC 盤前執行一次：

- Paper 4002：單次 API 握手／伺服器時間成功，已斷線；沒有期權鏈請求或委託。
- Finnhub：報價及財報日曆 HTTP 200；報價為 11 月 13 日收市時間，未接受為目前即時價。
- **仍未解決：Finnhub K 線及派息 HTTP 403**。轉換 IP 後仍被拒；未憑狀態碼推斷原因，
  未重試。P2 應核對方案／存取能力及實際錯誤類別，再使用合適的股票資料替代來源。
- **新觀察：Finviz HTTP 200 但解析無可用欄位**；冷卻已到期，實際請求一次，沒有沿用
  快取資料。尚未判定頁面／選擇器／內容檢查的具體原因，不能稱為已修好。P2 先診斷，
  尊重既有失敗快取和封鎖冷卻，不換身份反覆請求。
- 產物：`output/provider_connectivity/provider_connectivity_20261116.json`，約 6.984 秒。
  只記錄去敏感的狀態及時間，不包含 API key、帳戶識別或含 token 的 URL。

另以現有獨立數值工具取得 **33 passed、0 failed**，產物為
`output/verify/model_benchmarks_20261116.json` 及 `.md`。只覆蓋既有基準案例；全輸入數值
審計、資料對接和實證校準仍有 P1–P6 工作。今早 792 passed／1 skipped 的完整測試
沿用，不因新增連通探測工具再次重跑全部測試。

後續按 P1 數值／書本適用性、P2 對接／來源能力、P3 排序／繁中報告、P4 單連線 RTH、
P5 回歸交接、P6 結果證據順序進行。OI as-of 和報價條件來源缺口需於兩個可用交易日
內記錄來源決策；不再透過重跑相同鏈等待不存在的 API 欄位。P6 可在具備合格快照後
開始收集，觀察時間與其他工程並行。

## 2026-11-16 Finviz 根因追查與修復（12:20 UTC）

上節的 Finviz 未解決狀態已由本節取代；完整證據及網上來源見
[`FINVIZ_ROOT_CAUSE_AND_FIX_2026-11-16.md`](FINVIZ_ROOT_CAUSE_AND_FIX_2026-11-16.md)。

### 已確認及修復

1. **本專案的 HTTP 傳輸回歸**：由 curl_cffi 改 Requests 後，仍硬寫接受 `br`，但目前
   環境沒有 Brotli 解壓套件。官方正常回傳 200／br 的 51,656 個位元組被當成 HTML。
   改用 Requests 根據環境能力建立的壓縮標頭；不新增依賴或模擬瀏覽器。
2. **舊單表假設不適配當前官方頁面**：保存回應解壓後為 6 張基本面表；改讀全部分表，
   同時兼容舊單表。新增公司分類 class 和 industry 連結格式支援。
3. **舊封鎖檢查誤判**：正常廣告 JavaScript 註解有 `blocked`，舊程式以全文字串判為封鎖。
   改查可見文字；HTTP 403／429 和可見人機驗證仍保留跨程序冷卻。
4. **新發現的 EPS 單位風險**：官方 `EPS next Y` 同時有 10.51 美元及 11.40% 增長，
   舊字典最後值會覆蓋前值。現在美元 EPS 和百分比各自存放；只有增長率時不產生美元 EPS。
   版本化基本面快取為 `fundamentals_v2`，避免舊結果污染；既有封鎖狀態沒有清除。

不能將原因全部歸咎官方。單表、EPS 覆蓋及全文封鎖檢查在 Git HEAD 已存在；有證據
確認本次 HTTP 客戶端切換的相容性缺口。沒有舊官方 HTML 或改版公告可證明版面變更日。

### 驗收

- 官方回應離線重播：16/16 品質欄位可用，EPS 美元／增長率分開。
- 12:17 UTC：單次實際 HTTP 200／gzip，5/5 探測欄位可用，非快取命中。
- 12:19 UTC：DataFetcher 連續兩次使用剛取得的真實磁碟快取，來源 finviz，沒有其他
  provider 補值；沒有額外網路請求，美元 EPS 10.51 未被 11.4% 覆蓋。
- 聚焦回歸：16 passed、2 個依賴棄用 warning，5.85 秒。
- 證據：`output/provider_connectivity/finviz_diagnosis_20261116/` 內的 diagnosis、
  encoding_replay、fixed_replay、fixed_live_probe 及 datafetcher_integration JSON。

### 仍未完成

- Finnhub K 線／派息 403、IBKR OI as-of 和報價條件來源、全面單位／數值／去重審計、
  四策略排名和繁中報告整合、RTH 集中驗收及實證標籤／校準。
- 新發現範圍限制：Finviz `get_financial_statements` 的舊實作仍回傳空報表結構，不能
  因基本面恢復而稱財務報表功能完成；P2 需明確處理資料依賴或其他報表來源。
- 工程區間暫維持 28–43 小時／5–8 個工作日，原粗估完成度不因單一來源修復而提高。
  新 30–90 日策略的結果驗收仍須等待相應觀察期及足夠獨立樣本。

## 2026-11-16 P1-A／P2-A：盤外數值與數據引用修正

### 分配及已完成工作

- 開始本批時的 28–43 主動工時分為盤外 **24–37 小時**，盤中 **4–6 小時**，後者分
  2–3 個交易日。先盤外完成審計／整合，再用單一唯讀 Paper client 集中盤中驗收。
- **B-20261116-01，已修復：** `unified_contract_evaluator.py` 直接以每百分點 Vega
  乘小數 IV 變動，導致敏感度低估 100 倍；現在先轉百分點，再換每張及總倉位尺度。
  補齊非有限／布林／負報價防護，交叉報價不能被 complete 標記掩蓋。
- 該 `iv_sensitivity` 欄位目前未被主 EV／排序／報告使用，修正不等於舊主報告排名已
  改善；影響範圍和獨立差分數值均已記錄。
- **B-20261116-02，已修復：** IBKR 專用探測將 `specialConditions` 成交標記當作
  quote condition。現在分開保存，缺失報價條件仍屬不可驗證；無快照 API 時直接記錄
  能力不足，不再建立無助於此目的的 AllLast 串流。
- 已交付 `audit_saved_option_data.py`：保存的 4 個到期日／626 張合約未發現所檢查的
  合約身份及數值引用差異；帳本的 4 個 ticker／expiry key 各取 1 次。這不證明全工程
  每個底層 API 都沒有重取，也不是提供者價格真值驗收。
- float32 別名儲存造成的微小 IV 差異已與真正 100 倍單位錯配區分；調整的是稽核容差，
  沒有宣稱 284 張精度差異為生產 bug。

### 證據及驗收範圍

- 獨立數值基準：**109 通過、0 失敗**；含固定現金流表、四策略買賣方向、乘數／張數，
  以及對獨立價格 bump 的 IV 敏感度對照。
- 報價語義修正聚焦回歸：**83 通過**。加入共用 adapter 修正後的完整回歸：**835 通過、
  1 跳過、6 個依賴棄用 warning，102.38 秒**，已結束；觸及檔案編譯及 diff 檢查通過。
- 文件／保存證據核對：`consistent`、2820 筆觀察、**0 筆結果標籤**，沒有核對差異。
  觀察數不是獨立已驗證交易數，不能據此宣稱勝率。
- 本批沒有 Gateway 連線、新期權行情請求或委託。全套回歸不是持續背景行情作業。
- 主要產物：`output/verify/p1a_model_benchmarks_20261116.json`、
  `p2_saved_option_lineage_20261116.json`、`p1a_p2a_full_pytest_20261116.txt`、
  `p1a_p2a_document_reconciliation_20261116.json`；完整路徑及來源 SHA-256 見批次文件。

### 未完成、新發現及後續順序

1. **P1-B：** IBKR Theta 的 252／365 日基準未經提供者確證；原程式的 252 宣告不能
   自己證明正確。先核對官方及保存值，再審查全路徑單位、股息、美式行使和書本規則
   所需資料。本批只覆讀相關 Greeks 章節，未宣稱全部書本重讀完成。
2. **P2-B：** 標的／期權觀察間隔 5–58 秒，296 張超過 30 秒，待核對取樣對齊及模型
   標的價格。該分組不是新交易閘門。626 張均缺 OI 日期、報價條件、明確股份交付內容
   及提供者 quote timestamp；報告產生時間的時區亦未確認。缺失仍保留，不偽造來源。
3. 第一版來源能力矩陣已完成；在第二個可用交易日前記錄 OI 日期／quote condition 的
   來源決策。不重複掃鏈等不存在的欄位；Finnhub 403 和 Finviz 空財務報表仍未結案。
4. **P3 → P4 → P5／P6：** 同快照的四策略／Top 3／繁中整合，之後一次完整 RTH 掃描
   及另一交易日同合約觀察，再做工程放行及結果標籤／樣本外校準。未達必要證據前不
   宣稱整體已完成或已驗證勝率；原粗估百分比不提高。

詳細交接：[`P1A_P2A_OFFLINE_AUDIT_2026-11-16.md`](P1A_P2A_OFFLINE_AUDIT_2026-11-16.md)。
來源矩陣：[`PROVIDER_CAPABILITY_MATRIX_2026-11-16.md`](PROVIDER_CAPABILITY_MATRIX_2026-11-16.md)。

## 2026-11-16 P1-B／P2-B：盤前尺度、成本及取樣修正（較早階段）

- **B-20261116-03，已修復：** Module 22 的來源 Theta／Vega 轉換與消費尺度不一致；
  統一評分為每股每曆日 Theta、每股每波幅百分點 Vega。IBKR Theta 原值不改且日基準
  未驗證；未知基準只替代該評分輸入為明示本地歐式模型，不能當提供者日基準驗收。
- **B-20261116-04，已修復：** 到期損益已扣入場權利金，又重扣整段 Theta；移除第二次
  扣減。缺失 Greeks 不再補零／預設 Delta 偽裝成功。
- **B-20261116-05，已交付待盤中驗收：** 單股票一個訂閱、初始快照及每張期權重用；
  逐合約保存正股觀察，缺價不退回開頭價格，缺時區不假定 UTC；模型計算時間未知仍未知。
- **B-20261116-06，已修復中斷保存：** 每個到期日完成即寫原子 `.partial.json`，明示
  未完成排名；中斷仍可檢查已取資料。沒有增加行情請求。
- **B-20261116-07，已修正宣稱／原書仍缺：** Natenberg 命名 PDF 第 2 頁實為 Jay
  Kaeppel；撤銷已涵蓋宣稱及加入來源警告。相關靜態規則歸屬待對正確來源覆核；
  不因一般邏輯合理便宣稱已完整轉移原書。Hull 本地缺，McMillan 仍未 OCR／逐頁覆讀。
- 全套 858 通過、1 跳過、6 依賴警告，103.39 秒；其後書目更正聚焦 146 通過。
  舊 626 張合約所檢查數值引用未見錯配，但 614 張 Theta 基準、596 張模型時間仍未知。
- 未完成：提供者 Theta、OI 日期／quote condition／交付內容；Finnhub 403、Finviz 空
  財務報表；P3 四策略／繁中整合，舊 Delta 機率及裸 Call 損失代理需追查；正式跨日 RTH
  驗收及人工標籤／校準。完整證據、盤中範圍及順序見
  [`P1B_P2B_THETA_AND_SAMPLING_AUDIT_2026-11-16.md`](P1B_P2B_THETA_AND_SAMPLING_AUDIT_2026-11-16.md)。

## 2026-11-16 盤中及後續修復：最新續接

工作目的維持不變：用相同、可追溯的行情比較四種買賣策略、成本、資金、價值及模型
機率，預設 30–90 日所有列出到期日／行使價；不把 ATM、Delta 0.3 或低權利金固定當
最佳答案。本次完整掃描不是整體工程放行。

| 編號 | 狀態 | 修復／發現及證據 |
|---|---|---|
| B-20261116-05 補驗 | 部分驗收完成 | 全鏈 602／602 保存逐合約股價觀察，與期權本地觀察差 0–2 秒；提供者模型時間仍未知。不能擴大為全面時間同步驗收 |
| B-20261116-08 | 已修復，聚焦盤中補驗通過 | 26 張本地補算沿用初始股價；改用各合約可用的 stock_quote_context，無效即停止；單合約刻意傳入 1.0 仍使用 355.145，IV 回代價差約 0.00007638 美元 |
| B-20261116-09 | 已修復，聚焦盤中補驗通過 | 股息 helper 隱藏額外正股訂閱；改重用 monitor tick 456。補驗實際僅一次正股、一次期權串流，股息／補算沒有新增行情請求，結束均取消 |
| B-20261116-10 | 已修復記錄，輸入適用性未結案 | 新補算保存完整估算股息表、來源、利率期限限制及逐欄位 Greeks 來源；原掃描缺完整股息表，26 張不能宣稱均可精確重播 |
| B-20261116-11 | 已修復，離線實際快取及回歸通過 | `_record_fallback` 前段定義被後段覆蓋，利率來源 setter 未生效；改正實際生效方法，FRED／持久快取及 4.95%→0.0495 轉換測試通過 |
| B-20261116-12 | 新發現，待逐項審查 | DataFetcher 有五組同名方法；本批只處理利率來源。其他合併、Finviz 驗證、重試和錯誤記錄的有效語義未全部審計，不能一律當作已確認運算 bug |

最新完整回歸為 **865 通過、1 跳過、6 警告，101.17 秒**；最後 B-11 修復後聚焦
**24 通過、2 警告，8.17 秒**，未再重跑完整套件。原全鏈掃描的最後三項修復未回填；
19 列排名／前三名的 114 個算術及引用檢查通過，不代表全部公式或提供者真值已驗收。
原始報告及失敗 probe 保留，本批沒有委託或並行行情 client。

**未完成／後續順序：** 盤外先核對五組重複方法及實際呼叫路徑，再處理期限匹配利率、
股息、美式 Greeks 和正確書目來源；完成 OI 日期／quote condition／交付內容的來源能力
決策，以及 Finnhub 403、Finviz 空財務報表和免費股票互補端點。之後修查 P3 的 short call
Delta 補數、無限損失代理和負目標損益截斷；另核對 EV 格點解析度和舊重估工具的時區
metadata。P1–P3 達門檻後才做正式跨日 R1／R2，再做繁中報告／工程放行及結果校準。
2852 筆合併觀察仍為 0 筆已標籤結果；沒有經驗勝率或 100% 正確性宣稱。

完整路徑、修復先後、外部限制及逐項續接：
[`P1B_P2B_RTH_RESULTS_2026-11-16.md`](P1B_P2B_RTH_RESULTS_2026-11-16.md)。

## 2026-11-17 P1-C 盤外稽核與修復

本批以 2026-11-16 RTH 保存快照離線重播，未連 IBKR、未下單。來源 SHA-256 維持
`c75f13bd4d483a8e95b2dfd0e67770a8cbc9a69cc3e5007d570f5cd7250830a2`。

- **B-20261117-01，原因已分類，資料源缺口未解：** 1,204 列中 0 列通過；375 列只因
  `open_interest_not_fresh`／`quote_condition_unverified` 封鎖，829 列另有報價／來源／
  內在價／正股與模型觀察不一致等阻擋。新摘要按策略和原因組合輸出；反事實計數不放寬閘門。
- **B-20261117-02，資料能力已再次核對：** 602 張均為 Live type 1；602 張都沒有 OI
  as-of 日期及 quote condition。OI 有值 470、缺值 132；470 個有值中 91 個是數值 0。
  IBKR 接收時間不等於
  OI 日期；AllLast 成交 `specialConditions` 不等於報價條件。需授權且具合約級日期／條件欄位的來源。
- **B-20261117-03，已修復：** Module 22 Short Call Delta screen 改為 `1 - abs(delta)`；
  裸 Short Call 無限最大損失不再以 2 倍股價估算期望報酬，標記 unavailable。
- **B-20261117-04，已清理：** DataFetcher 五組覆蓋方法完成呼叫路徑核對，移除重名死定義；
  無同名類別方法殘留，並加入 AST 回歸檢查。生效版 Finviz／fallback 行為未改。
- **B-20261117-05，已修復：** 歷史重評依時間戳解析時區；本次來源 `generated_at` 含 UTC offset，
  不再錯標為未編碼。重評報告加入每策略閘門分類和成本僅供比較的說明。
- 模型診斷 EV 650／1,204，結果標籤 0；不代表勝率為 0，也不構成已驗證勝率。
  最終完整 pytest 871 通過、1 跳過、5 個依賴棄用警告，102.48 秒；`py_compile`、
  `git diff --check` 通過。修正一個把元旦休市日當成到期日的測試樣本後，完整套件全通過。

未完成：取得 OI 日期／quote condition 授權來源；逐類核對其餘 829 列阻擋；期限配對利率及
已確認離散股息適用性；四策略共同決策摘要與備兌／裸賣治理；多日 RTH Paper 驗收及足量結果標籤。
細節及可重跑證據見 [`P1C_OFFLINE_AUDIT_2026-11-17.md`](P1C_OFFLINE_AUDIT_2026-11-17.md)。

## 2026-11-19 NVDA 保存 RTH 證據稽核續辦

本次只重用已保存的 NVDA `2026-12-31` IBKR Paper/RTH 快照，沒有重新連線、沒有重抓行情，也沒有提交訂單。修正並驗證以下問題：

- `tests/test_saved_rth_acceptance_audit.py` 改為從正確的 `internal_consistency.ranked_rows` 讀取交易所來源語義，並兼容 Windows 的 CRLF 尾端換行；新增從倉庫外直接執行稽核腳本的回歸測試。
- `scripts/audit_saved_rth_acceptance.py` 啟動時加入專案根目錄，直接以 `python scripts/...` 執行時不再因找不到 `scripts.*` 模組而失敗。
- `output_layer/option_decision_report.py` 在有來源欄位時明確說明：交易所欄位是可能提供買賣報價的來源清單，不是保證未來成交的單一場所。
- 決策報告補上「一致性檢查 PASS 的範圍有限」說明，明確區分保存欄位／合約身份／已選排名列算式一致，與供應商價格、未保存候選及樣本外機率驗證。
- 已用原始保存快照重新產生 `output/NVDA/report_NVDA_20261119_001906.txt`，沒有改變分析輸入或品質閘門。

### 驗證結果與界線

保存稽核 `output/verify/nvda_saved_acceptance_20261119_001906.json`：`status=PASS`、內部一致性 `PASS`、TXT 披露 `PASS`。它從 86 張保存期權報價重建四策略 172 列，檢查 1,204 個確定性損益欄位，並比對 15 個保存排名唯一列及 39 個顯示副本。另有 157 列歷史候選沒有保存逐列排名輸出，因此不能逐列核對原始掃描產物。此 PASS 不代表供應商價格真值、報價條件、OI 生效日期或樣本外勝率已驗證。

NVDA 快照有 86 張原始合約、172 個四策略候選，每策略 43 個；品質閘門通過 0 個。阻擋計數為 OI 生效日期未知 172、報價條件未核實 172、低於內含價值 25、價差過闊 38；帳戶集中度限制也仍然阻擋。稽核的數值行列沒有保存算術錯誤，但仍記錄 OI 日期、報價條件、Theta 日數基準及可交付股數等資料限制；因此不能把模型機率稱為已驗證勝率，也不能宣稱可成交或最大盈利機會。

本次指定整合回歸：203 passed、1 個第三方 `eventkit` 事件迴圈棄用警告，涵蓋保存稽核、報告、模型審計、摘要一致性、排名器、IBKR 映射及 RTH 工作階段；新增的公式漂移負向測試確認 payoff 算式被破壞時稽核會失敗。沒有開啟多個 Gateway client；本次未新增 IBKR 網絡請求。

稽核來源快照 SHA-256 為 `a20711b2ff113b756d2165d91909e696811b0ed815651c180f97114cc0a4bef3`；重建 TXT SHA-256 為 `4254b8d617a35e79e7cf9261f8f4c18f6eaf1470cc37549e585babcdb8c4d4fc`，與稽核 JSON 記錄相符。此保存資料檢查沒有新增 IBKR 連線，也沒有重跑全套 pytest。

### 後續順序

1. 新掃描保存完整 172 個候選並做逐列稽核。舊格式的 157 列歷史輸出沒有保存，不能事後重建成歷史事實；原始舊快照維持 `PARTIAL`。
2. 下一個美東 RTH 以相同合約身份收集跨日雙邊報價，先做只讀 replay 預覽並逐項檢查跳過原因。
3. 從具明確生效日的資料源取得 OI，並確認可保存 OPRA 報價條件；缺資料時維持封鎖。
4. 核對供應商價格真值、合約乘數／交付股數、Greeks 與 IV 來源，再處理期限結構和事件股息適用性。
5. 取得足量且經覆核的結果標籤後，才評估校準和勝率；目前不套用標籤、不自動下單。

## 2026-11-17 P1-D 交接摘要（歷史）

原段落曾因文字編碼損壞而無法閱讀，現依詳細紀錄恢復摘要；修復和逐項證據見 [`BUG_TERM_DIVIDEND_JOINT_DECISION_2026-11-17.md`](BUG_TERM_DIVIDEND_JOINT_DECISION_2026-11-17.md)。本批處理期限配對利率、股息事件適用性、四策略共同決策、各到期日獨立期限、DST 時間換算，以及資金需求和交收風險呈現。

當時的 AAPL Paper/RTH 樣本為 204 張合約、408 個四策略候選，Live type 1、RTH=true。OI 生效日期、報價條件及交付股數證據仍缺，故可執行候選為 0，沒有結果標籤；這是資料證據及品質閘門限制，不能解讀為模型勝率 0，也不代表只需增加 OPRA／Network A/B/C 訂閱即可解決。該批詳列的測試數字只適用於當時的範圍，不取代本文件 2026-11-19 的最新回歸結果。

## 2026-11-19 完整候選保存與稽核修復

本批修復上一批 NVDA 證據的主要缺口：掃描器原本只保存精簡排名列，雖然可以從 86 張報價重建 172 個候選並重算損益，卻不能逐列核對當時未顯示的 157 列歷史輸出。現行 `scan_and_rank` 會在 `candidate_audit_rows` 保存完整四策略候選宇宙，並以 `candidate_audit_row_count` 和 `full_ranked_candidate_rows_v1` 固定格式。

保存稽核現在會：

- 檢查格式版本、列數、四策略身份、缺列和重複 `(conId, strategy)`；
- 對完整保存列逐欄比較重建結果，包含巢狀欄位與排名特徵；
- 另外以獨立公式核對現價、權利金、損益兩平價、每張成本／收入、最大損益；
- 對舊格式回報 `PARTIAL`，不再把「可重算但未保存歷史列」回報為完整 `PASS`；
- 決策 TXT 依產物格式說明是否保存完整候選，且不把報告披露檢查當成數據真值或勝率驗證。

回歸結果：保存稽核、完整候選保存和決策報告測試共 **81 passed**，只有第三方 `eventkit` 事件迴圈棄用警告；`py_compile` 和 `git diff --check` 通過。以 NVDA 已保存行情建立驗證副本後，172/172 列逐欄比較通過，1,204 個確定性損益欄位通過；這是格式／重建驗證，不是重新取得行情，也不改寫原始報告。

原始 `output/cross_ticker_rankings/paper_20261119_012058_rth_evidence.json` 仍是舊格式，重新稽核結果為 `PARTIAL`：86 張合約、172 列可重算，只有當時保存的精簡列可歷史比對。驗證副本及結果在 `output/verify/nvda_full_candidate_rows_rebuilt_20261119_012058.json` 和 `output/verify/nvda_full_candidate_rows_audit_20261119_012058.json`。本次沒有重新連接 IBKR；該批行情仍是美東 2026-11-18，不能算 2026-11-19 的跨日驗收。

仍未解決的資料限制：OI 生效日期、OPRA 報價條件、交付股數證據、未校準機率／勝率和可成交性。下一次美東 RTH 使用新格式擷取後，才可對同一 `conId` 在不同交易日做完整 replay；在品質閘門通過及結果標籤足夠前，不套用標籤、不宣稱已驗證勝率、不下單。

## 2026-11-19 跨日行情證據稽核

### 已完成

- 新增 `scripts/compare_saved_rth_sessions.py`，只讀比較同一 IBKR `conId` 在兩個美東交易日的最後保存觀察。
- 工具明確標示來源只包含保存的排名觀察列，不是完整期權鏈；某日未出現在排名列不表示該合約不在鏈中。
- 比較欄位包含合約身份、bid／ask／spread、Greeks、IV、成交量、OI、OI 生效日期、quote condition、
  market-data type、RTH、來源時間、交易所解析狀態及交付股數欄位。
- 新增 `tests/test_saved_rth_session_comparison.py`，覆蓋同日最新列選擇、跨日身份配對、資料閘門限制、
  同一 `conId` 條款變更失敗、完整身份欄位要求、空配對不回報成功及同一美東日期拒絕；5 tests passed。

### 實際驗收結果

使用 `output/paper_rth/collection_20261119_all_replay_merged.json` 比較 NVDA `2026-12-31` 的美東
2026-11-17 與 2026-11-18：12／12 個相同 `conId` 合約條款一致，0 個身份衝突，0 個同時間戳衝突。
結果為 `comparison_ready_with_limitations`，不是交易驗收 PASS。這 12 張是兩日排名觀察的交集，不代表完整鏈覆蓋；12／12 仍被以下資料限制阻擋：
`execution_blocked`、`open_interest_as_of_unavailable`、`open_interest_not_fresh`、
`quote_condition_unverified`。因此沒有可接受的 option quote replay、沒有套用結果標籤、沒有勝率校準，
也沒有下單。跨日比較加既有報價重播回歸共 **35 passed**，只有第三方 `eventkit` 棄用警告。
完整比對檔為 `output/verify/nvda_cross_session_comparison_20261117_20261118.json`。

### 新增限制與後續

跨日價格／Greeks／IV 變化只代表保存行情之間可比較，不能代替提供者真值或成交證據；報價條件及 OI
生效日不能由接收時間推算。下一批在另一個美東 RTH 使用新格式收集同一 `conId`，先重跑本工具、
再做只讀 replay 和逐項品質稽核；在 OI、quote condition、交付資料和足量覆核標籤補足前，維持
`NO_TRADE`、`not_calibrated`，不宣稱模型機率為已驗證勝率。

## 2026-11-19 RTH NVDA 續驗結果

使用單一 Paper Gateway `127.0.0.1:4002` 在美東 2026-11-18 13:23 執行 NVDA `2026-12-31` 唯讀掃描。
連線正常完成並斷開，沒有第二個 Python 掃描程序、沒有下單。IBKR 狀態為 Live、RTH，抓取錯誤為 0。

結果：86 張合約、172 個完整四策略候選列，格式 `full_ranked_candidate_rows_v1`；保存接受稽核
`output/verify/nvda_saved_acceptance_20261119_022344.json` 為 `PASS`，內部一致性及 TXT 披露為 `PASS`。
這個 PASS 的範圍是保存資料和確定性算式，不包含供應商價格真值、可成交性或樣本外機率。

品質閘門仍為 `all_blocked`：`open_interest_not_fresh=172`、`quote_condition_unverified=172`、
`wide_spread=38`、`entry_price_below_intrinsic=26`；共同決策為 `NO_TRADE`。本次 quote replay 預覽
為 0 個配對、40 個未標籤；合併彙總為 3,040 筆觀察、0 個結果標籤，校準狀態 `not_calibrated`。

更新後跨日比對（美東 11/17 至 11/18）仍有 12 個共同 `conId`，0 個身份錯誤、0 個同時間衝突；
同日 11/18 的額外觀察只增加重複快照，不構成另一個交易日。該工具的結果為
`comparison_ready_with_limitations`，不是可交易驗收通過。證據檔：
`output/verify/nvda_cross_session_comparison_20261117_20261118.json`。

本批工作階段、跨日工具及報價重播相關回歸共 **60 passed**，只有第三方 `eventkit` 棄用警告；
`py_compile` 和 `git diff --check` 通過。下一步仍是下一個不同美東交易日 RTH、OI 生效日／OPRA 條件來源、
人工複核和非重疊結果標籤；在完成前維持 `NO_TRADE`、不自動下單、不宣稱模型勝率。

## 2026-11-19 RTH 保存範圍修復與續驗

2026-11-18 美東 13:31（香港 2026-11-19 02:31）使用單一 Paper Gateway
`127.0.0.1:4002` 完成 NVDA `2026-12-31` 唯讀 RTH 擷取。連線約 22 秒後正常斷開，
IBKR 為 Live type 1、`outside_rth=false`，86 張合約、172 個四策略候選、0 個抓取錯誤，
沒有第二個掃描程序或訂單。

本批發現並修復一個證據保存缺口：排名 JSON 已有完整 `candidate_audit_rows`，但
`collect_ranking_observations` 只把精簡 `ranked` 視圖寫進 replay collection，令後續跨日
比較丟失未入排名視圖的合約。現在當來源格式為 `full_ranked_candidate_rows_v1` 時，collection
會保存完整候選宇宙，並記錄 `observation_scope`、`source_candidate_count`、`source_row_count`、
`captured_count` 和來源格式；舊格式仍保存精簡列但標記 `compact_ranked_view`，不會假裝是完整鏈。

現行批次 `output/paper_rth/collection_20261119_023119_rth_evidence.json` 已保存 172 列；
只讀 replay 預覽為 172 個未標籤，原因是 `execution_blocked`，沒有套用任何標籤。重新合併後
`output/paper_rth/collection_20261119_all_replay_merged.json` 有 3,212 筆觀察及 0 個重複
analysis id，經文件一致性檢查通過；這不代表有可用成交或結果標籤。

新批次保存稽核 `output/verify/nvda_saved_acceptance_20261119_023119.json` 為 `PASS`，
資料稽核 `output/verify/nvda_saved_data_audit_20261119_023119.json` 沒有合約／單位／算術
錯誤，但仍列出 86 個 OI 生效日未知、86 個 quote condition 未提供、86 個交付股數未核實、
85 個 Theta 日基準未驗證及 86 個提供者報價時間未知。品質閘門仍是 `all_blocked`，共同決策
維持 `NO_TRADE`；模型機率仍然只是未校準的情境估計，不能稱為勝率。

跨日比對檔 `output/verify/nvda_cross_session_comparison_20261117_20261118_latest.json` 顯示：
11/18 新格式有 86 個唯一合約，11/17 舊格式只有 12 個，交集 12 個、身份錯誤 0、同時間
衝突 0。這是保存覆蓋改善，不是完整兩日鏈驗收；下一個不同美東交易日仍要用新格式收集，
並維持 OI、quote condition、交付資料、可成交性和結果標籤的阻擋。

新增保存範圍回歸後，相關測試為 **68 passed**；另完成新批次保存接受稽核、資料稽核、文件
一致性和跨日比較。其後完整 pytest 為 **1002 passed、1 skipped、5 個依賴棄用警告**，
`py_compile` 和 `git diff --check` 均通過。後續順序：下一個不同 RTH 收集同一合約、抽樣核對
來源數值及交付條款、尋找具明確生效日的 OI／OPRA quote condition 來源，再在人工覆核和足量
非重疊標籤後評估校準。

## 2026-11-19 文件／來源清單對帳修正

本輪重新執行 `scripts/audit_option_decision_docs.py`，以全部已保存的 Paper collection
來源及最新合併檔作為範圍；沒有重新連線 IBKR、沒有重抓行情、沒有下單。初次結果發現
`docs/OPTION_DECISION_SYSTEM_PROGRESS_2026-09-09.md` 權威段仍寫有舊的 **2852 observations**，
而最新合併檔 `output/paper_rth/collection_20261119_all_replay_merged.json` 實際為 **3212**。
這是文件同步錯誤，不是觀察數據被重複計算或報價重新轉換。

已將權威段改為 3212，並重新寫入 `output/paper_rth/reconciliation_current.json`。修正後
對帳狀態為 `consistent`，來源清單與合併檔一致，重複 analysis ID 為 0，標籤結果為 0。
該 `consistent` 只涵蓋保存範圍、來源清單、觀察數量和標籤數量；不涵蓋 IBKR 價格真值、
OI 生效日期、OPRA quote condition、交付股數、模型算式的市場適用性或樣本外勝率。

本輪回歸／靜態檢查：對帳命令通過；下一步仍是下一個不同美東 RTH 以相同 `conId` 收集
完整候選，然後只讀 replay、逐列來源抽查及人工覆核。品質證據未補足前維持 `NO_TRADE`、
`not_calibrated`，不套用結果標籤、不自動下單。

## 2026-11-19 RTH NVDA 批次與對帳更新

在美東 2026-11-18 14:03（香港 2026-11-19 03:03）使用單一 Paper Gateway
`127.0.0.1:4002` 唯讀擷取 NVDA `2026-12-31`。批次使用 Live type 1、RTH，0 個抓取錯誤；
連線約 18 秒後正常斷開，沒有第二個 client、沒有訂單或 what-if 請求。完整候選保存為
`full_ranked_candidate_rows_v1`，86 張合約、172 個四策略候選，報告為
`output/NVDA/report_NVDA_20261119_030350.txt`。

只讀 replay 預覽配對為 0、172 列未標籤；合併資料更新為 36 個來源批次、3384 個唯一觀察、
0 個標籤、0 個重複 analysis ID。首次批次對帳因權威進度文件仍為 3212 而回報
`needs_document_correction`；已把權威數字更新為 3384，重跑後新的
`output/paper_rth/reconciliation_20261119_030350_rth_evidence.json` 和
`output/paper_rth/reconciliation_current.json` 均為 `consistent`。

品質閘門仍封鎖所有候選：本次報告沒有可執行推薦，OI 生效日期及 OPRA quote condition 仍未提供，
並有帳戶集中度及部分報價品質限制。模型機率仍是未校準的情境估計；0 個 replay 配對不等於
勝率為 0。這批 RTH 行情可用於保存及跨日比較，但不構成價格真值、實際成交或歷史勝率證據。
本批保存接受稽核為 `PASS`：完整候選 172/172 逐列重算，1,204 個確定性算式欄位通過；
資料稽核沒有數值／身份錯誤，但 86/86 缺 OI 生效日、86/86 缺 quote condition、86/86
交付股數未核實、78/86 Theta 日基準未核實。結果檔為
`output/verify/nvda_saved_acceptance_20261119_030350.json` 和
`output/verify/nvda_saved_data_audit_20261119_030350.json`。
跨日比較更新為 11/17 對 11/18，交集 12 個、身份錯誤 0；460 筆後日保存觀察按 86 個
唯一合約選最後一筆，仍受可成交限制，檔案為
`output/verify/nvda_cross_session_comparison_20261117_20261118_latest.json`。

## 2026-11-24 報告格式合併修正

新跨策略掃描原先將精簡決策摘要輸出至既有 `output/TICKER/report_*.txt` 命名位置，
但沒有附上同次掃描的模型輸入與逐策略診斷明細，造成它看起來像完整舊報告被縮短。
舊版 `ReportGenerator` 和歷史詳細報告沒有刪除；新掃描則是另一條只產生四策略共同決策、
技術方向、波動率預測及候選品質資料的執行路徑。

已更新 `output_layer/option_decision_report.py`：新 TXT 保留決策摘要，並追加同一保存快照的
技術方向、波動率預測、四策略各自前三個診斷行使價、買賣價、Delta、IV、成交量、OI 日期、
報價來源／觀察時間、診斷 EV／機率、共同模型損益與 Greeks、品質閘門和簡短判讀；不重抓 IBKR
數據。沒有在此掃描執行的舊版基本面及其他模組會明確列為「本次未執行」，不引用 4 月舊數值。
全量候選與稽核欄位仍以同次 JSON 為準。此次實際報告抽查另發現 `spread_pct` 已是百分點，
卻被再次乘 100 顯示；已改為按百分點輸出，避免 3.87% 顯示成 387%。

已使用保存的 2026-11-19 NVDA JSON 離線重產同名 TXT，檔案約 17 KB；沒有連接 IBKR。
重新保存驗收為 `PASS`，內部一致性及報告披露均 `PASS`；供應商價格真值、OI 日期／報價條件、
成交品質和實證概率仍未驗證。聚焦測試 `tests/test_option_decision_report.py` 及
`tests/test_cross_ticker_rank_runner.py` 為 40 passed、2 個既有相依套件棄用警告。

此修正恢復了新掃描實際執行之模型的可讀詳情，並未讓新掃描自動執行舊 `main.py` 的全部
基本面模組；若需要那些模組的同日結果，仍須把它們整合到共享保存行情輸入，不能貼上不同日期
的舊報告，也不能為了排版重複提取同一批行情。

## 2026-11-24 方向閘門接線修正

最新 NVDA 保存報告同時出現「日線偏空」及 Short Put 的共同模型觀察合約。稽核確認不是
合約本身沒有 Call／Put 類型，而是跨標的掃描建立共同決策時沒有傳入已建立的
`trading_context_by_ticker`；`build_joint_decision()` 因而使用中性／未指定方向的預設，
技術方向只在報告層事後提示，沒有實際篩選策略。

已修正 `calculation_layer/cross_ticker_ranker.py`、`calculation_layer/joint_option_decision.py`
及 `calculation_layer/trading_context.py`：

- 可用日線技術方向會傳入共同決策；偏多篩選 Long Call／Short Put，偏空篩選 Long Put／Short Call。
  目前共同模型不包含 Bear Call Spread；裸 Short Call 仍因無上限損失而阻擋，備兌 Call 仍按持股管理處理。
- 技術方向只作策略方向閘門，不改寫共同波動率分布、股價漂移、模型機率或勝率。
- 日線資料不足、過期或無法完成方向判讀時，方向狀態為 `unavailable`，四種單腿候選全部
  只能作診斷，決策為 `NO_TRADE`；技術中性也不再假裝是有方向的交易訊號。
- 決策 JSON／TXT 現在披露方向閘門、來源及是否納入新聞情緒。公司新聞／消息面尚未接入
  共同決策，不能把技術方向當作完整基本面方向。

本次回歸：方向／掃描／報告／書本規則測試共 **114 passed**，只有既有第三方依賴棄用警告。
這是離線接線修正；尚未重新連接 IBKR，下一個 RTH 批次仍需驗證實際方向資料、報價證據、
OI 生效日期和策略閘門是否同時保存。

## 2026-11-24 方向標籤接口補修及交易邏輯落差記錄

核對使用者提出的交易順序後，確認 `OptionCandidateComparator.compare()` 仍可能直接收到
Module 24 的 `Call`／`Put` 字串，而 `joint_option_decision` 只認
`bullish`／`bearish`／`neutral`。這會令直接比較流程把有效方向錯誤降級為
`unavailable`。現已在 `calculation_layer/joint_option_decision.py` 增加共用的
`normalize_direction_bias()`，比較器及共同模型入口都使用同一個轉換；未知值仍然失敗關閉，
不會默認成中性。新增舊標籤回歸測試，相關測試 **210 passed**。

本次也建立 [`DIRECTION_AND_STRATEGY_LOGIC_GAP_2026-11-24.md`](DIRECTION_AND_STRATEGY_LOGIC_GAP_2026-11-24.md)，
逐項記錄「合約權利方向」和「交易部位方向」的差別、現行方向可用／Neutral／不可用條件、
四策略的實際流程、書本規則轉移狀態，以及尚未完成的新聞／基本面方向共識、交易意圖、
中性多腿結構和樣本外勝率校準。這份記錄不把已有的 `StrategyRecommender` 結構比較誤稱為
已經和逐合約共同模型完全統一。

## 2026-11-24 22:30 RTH NVDA 重評及保存稽核修正

澳門時間 22:30（美東 09:30、UTC 14:30）已用 IBKR Paper Gateway
`127.0.0.1:4002`、Live/RTH、唯讀模式完成 NVDA `2026-12-31` 掃描；沒有提交訂單。
本次保存 128 張合約（64 Call、64 Put），建立 256 個策略列。日線技術方向為偏空，
共同決策維持 `NO_TRADE`，所有候選均因成交證據或正股/期權模型價差閘門受阻。

方向閘門重評後，總體模型觀察合約由方向相反的 Long Call K=220 改為方向相符的
Long Put K=150；這只是診斷列，不是推薦。原始盤中 TXT 保留在
`output/NVDA/report_NVDA_20261124_223002.txt`，離線重評另存於
`output/NVDA/report_NVDA_20261124_223002_revalued.txt`，並標示沿用歷史快照，沒有重新提取行情。

保存驗收最初把 `invalid_quote_fields=null` 與重建後的空清單 `[]` 誤判為 256 個欄位錯誤。
已在 `scripts/audit_saved_rth_acceptance.py` 將兩者按「沒有無效欄位證據」處理，並加入回歸測試。
修正後 14 項稽核測試通過，256/256 候選重建，1701 個公式欄位核對沒有錯誤；
`output/verify/nvda_saved_acceptance_20261124_223002_revalued.json` 狀態為 `PARTIAL`，
不是公式 FAIL。仍有 13 列缺少數值輸入，26 列舊 JSON 已不能還原原始 NaN 無效報價來源。
另外 128/128 合約仍缺 OI 生效日期、quote condition、Theta 日基準及核實交割股數，
正股與期權模型價差約 0.49%--0.57%；所以不能宣稱供應商價格真值或已驗證勝率。

TradingView MCP：目前工具清單沒有可用 TradingView MCP。現有 IBKR 已提供日線 K 線、
RTH 行情、期權鏈、OI、IV、Greeks，可完成基本方向和期權計算；會員本身不等於本系統可呼叫
TradingView API。只有要復現 Pine Script、TradingView 專屬指標或自訂版面時才值得另接，
不能用來補足本次 IBKR 缺少的 OI 日期、quote condition 或成交真值。

## 2026-11-25 報告整合與四策略獨立分析

使用者要求四個單腿各自分析；此要求取代11/24預設以日線方向跨策略挑一個優勝者的做法。
核心現在預設`independent_strategies`，各策略獨立列候選／前三名／方向適合度及成交限制，
沒有整體優勝者。新整合報告是`output/NVDA/report_NVDA_20261124_223002_integrated.txt`，
沿用11/24行情及原評價時點，沒有把5月市場數值貼進11月。

已恢復價格覆蓋率表、情境損益、Greeks、不同窗口及方法的HV、IV偏斜和逐模型缺項說明。
另修正：(1)主收市HV重複放入預測中位數；(2)默認Delta0.3經驗偏好；
(3)正股共同基準隨候選排名順序改變；(4)已有HV未重用於策略特徵；
(5)小於3的明確百分比被按小數比例誤轉換；(6)離線重評改用較晚監察時鐘；
(7)摘要及明細引用不同EV引擎但沒有說明。

同批行情的修正後預測56.1101%，原保存預測71.8117%；相關EV與機率已一併重算。
370項聚焦回歸通過，保存稽核重建256列，沒有身份或損益算式不一致；
整體仍為`PARTIAL`，13列缺計算數值，OI日期／報價條件／Theta日基準／交割股數仍待核實。
原來源SHA-256未變，完整重評證據另存`output/cross_ticker_rankings/integrated_20261125/`。

完整來源、書本相關章節、Delta與68%含義、已恢復／缺項模型及後續次序，見
[`REPORT_STRATEGY_CONFIDENCE_AUDIT_2026-11-25.md`](REPORT_STRATEGY_CONFIDENCE_AUDIT_2026-11-25.md)。
沒有宣稱所有舊模型已完成重算，也沒有把名義68%區間冒稱已驗證68%勝率。

## 2026-11-25 盤前：校準的參照價與後續結果接線

確認並非沒有參照價：原NVDA正股159.885美元、入場權利金、行使價及到期日均有保存。
缺口是價格區間、原排名與之後的實際價格尚未完整配對；品質受阻的推薦也不能累積原交易標籤。
已新增價格預測驗證流程。即使結論是 `NO_TRADE`，也會保存 68%／80%／90%／95%／99% 的預測區間，供到期後驗證價格分布。
區間覆蓋、期間觸價、到期合約損益代理及實際交易勝率使用不同欄位，不互相代替。

一個Paper client於盤前連線39.3秒，AAPL／MSFT／NVDA／SKYH各一次歷史日線、每股251根，
已斷開，無下單。六個來源共40個價格預測記錄，其中14個已到期可核對、26個未到期；
排除同股重疊持有期間後，各模型只有3個成熟樣本，仍不具完成校準的證據。
舊區間屬事後重建診斷；正式期權交易樣本與`strategy_suitable`沒有改寫。

新驗證報告在`output/validation/forecast_outcomes_20261125_premarket.txt`；
JSON保存全部結果與來源hash，`_history.json`保存同次IBKR日線及單次請求計數。
新掃描／Paper採集會保存`forecast_validation`，批次合併會去重，避免把相同股價結果按每個行使價重複算樣本。
候選原排名與事後同策略／同期限最佳保存候選可作診斷比較，缺成本不產生淨勝率，無效價格不產生假盈利標籤。

175項流程回歸及52項校準／標籤回歸通過；另有無效入場價格專門測試。
本次沒有完成機率校準擬合或證明實際交易勝率。
詳細定義、來源限制、結果及一次RTH重播採集次序，見
[`REPORT_STRATEGY_CONFIDENCE_AUDIT_2026-11-25.md`](REPORT_STRATEGY_CONFIDENCE_AUDIT_2026-11-25.md)末段。

## 未完成及後續順序（11/24記錄；策略選取以11/25更新為準）

1. 把 `trade_intent`（爆發力、收權利金、願意接貨、持股收入、只接受有限風險）加入請求，
   先選策略結構，再排名行使價；沒有意圖時顯示情境比較，不把最高 EV 當作個人化建議。
2. 把技術、財報/事件、新聞/基本面與市場證據做成有時間戳的方向共識層；目前只使用日線價格技術資料。
3. 將 Covered Call、Bull Put/Bear Call 等定義風險多腿結構接入同一比較器；裸 Short Call 不作有限風險排名。
4. 補存並驗證 OI 日期、quote condition、Theta 基準、交割股數與同一時間的正股/期權價格，
   再以跨日 Paper 標籤做樣本外校準。完成前，報告中的機率仍只能稱為模型機率，不能稱為勝率。

## 2026-11-25 區間更正及整體完成度

使用者更正後，預設到期價格區間確定為 68%、80%、90%、95%、99%。已從程式預設、預測建立、
NVDA TXT／JSON、盤前驗證產物與測試中移除 70%，並以相同來源、歷史時點和日線重產及重跑驗收。
盤前覆蓋統計依然是舊模型與市場 IV 各 3 個非重疊樣本，38 個結果狀態不變。

按四策略決策報告可供覆核、行情有足夠證據、機率有樣本外結果的交付範圍，工程實作粗估約 85–90%，
整體驗收約 60–65%，尚差約 35–40%。NVDA 保存稽核已核對 1,701 個損益欄位，算式比對無錯誤，
仍有 13 列缺數值輸入。最近盤中批次的 256 個候選均受報價品質條件阻擋，正式合併檔 3,384 筆觀察中
有 0 筆已標註的期權結果。價格覆蓋率驗證已有到期收市資料，每個模型只有 3 個非重疊樣本。

- 盤外可完成公式與資料來源複核、報告修訂、歷史回播、驗收測試，以及能否取得 OI 生效日、報價條件與交割資料的核對。
- RTH 用於一次取得盤中雙邊報價、核對股票與期權的時間及合約身份，並在後續交易日採集同張期權的報價。
- 交易機率驗證需累積足夠可核對的損益結果。提前平倉按原定規則核對，持有至到期要等實際到期結果。

## 2026-11-25 盤外回歸及保存行情再驗

本次未連接 Gateway，使用保存的 NVDA `2026-12-31` 快照完成盤外驗收。聚焦公式、量綱、
預測結果、四策略共同決策、候選排序、報告和資料血緣測試共 **238 項通過**；剩餘 1 個
第三方 `eventkit` 事件迴圈棄用警告。另修正一個過時測試斷言，讓模型版本分組按目前的
68%／80%／90%／95%／99% 區間集合計算，不再假設只有四個區間。

新增保存稽核副本：

- `output/verify/nvda_integrated_acceptance_20261125_offline_recheck.json`
- `output/verify/nvda_integrated_data_audit_20261125_offline_recheck.json`

結果為 `PARTIAL` 而不是公式失敗。256 個完整策略列、1,701 個公式欄位和四種策略身份
均可重建及比對，沒有算術錯誤。資料稽核顯示 128 張合約的 OI 生效日、quote condition、
Theta 日基準及交割股數仍未核實；13 列缺少重算數值。所有 256 列仍被執行閘門阻擋，
主要原因是上述提供者證據缺失、價差／報價問題，以及股票報價與期權模型參照價相差
約 0.49%--0.57%。這個差異在新 RTH 批次前維持為資料一致性阻擋，不會透過放寬門檻
把診斷列升格為推薦。

報告原本把此阻擋概括成「不是一致的報價快照」，容易被理解為兩個時間戳已證明不同。
已改成「正股與期權模型參照價未能通過時間及價格一致性檢查」。新增回歸案例確認即使
本機捕捉時間相同，只要價格差仍超過 0.25% 且供應商模型時間未驗證，就繼續阻擋。
方向／報告／排名測試 **99 項通過**，只有同一個第三方棄用警告。

下一次 RTH 只需用一個 Paper client 重新取得同一批合約的股票報價、期權模型正股價、
來源時間和 bid／ask，先確認這個差異是否仍然存在，再處理 OI 生效日及 quote condition
的提供能力。盤外可以繼續進行其餘報告、公式和資料重用審查，不必等待 RTH。

## 2026-11-25 盤前多標的測試及到期日回退

使用者要求逐一測試 NVDA、PLTR、QQQ、GOOG、SKHY 及 META。
目標到期日為 `2026-12-31`。掃描器原本對明確到期日不作靜默替換，未上市或空鏈時只會
留下擷取錯誤。已新增明確的 `--fallback-to-previous-expiry` 選項，只接受一個標的和一個
明確到期日，並保存請求日期、實際採用日期、IBKR 到期日清單及回退原因。若目標日期已列出
但期權鏈為空，會在同一個 IBKR client 內只補試最近較早的已上市日期；預設流程仍不會
自動替換用戶指定日期。

新增兩個回退測試，相關掃描器、排名、共同決策、報告和候選測試共 **131 項通過**，只有
第三方 `eventkit` 棄用警告。盤前 NVDA 測試連線 `127.0.0.1:4002` 成功、server version 176，
但 Gateway 回報 `market_data_type=2 (Frozen)` 及 `RTH=False`，因此只取得正股快照，沒有
取得期權鏈，產物為診斷用途：

- `output/cross_ticker_rankings/paper_20261125_212000_nvda_premarket.json`
- `output/NVDA/report_NVDA_20261125_212000.txt`

22:30 RTH 後按 NVDA、PLTR、QQQ、GOOG、SKHY、META 的順序各跑一次。每次只用一個 Paper
client，完成後斷線才進入下一個；各次會分開保存 ranking、Markdown、每標的 TXT 及 collection
batch。盤前資料不會當成可成交證據，若標的在 12/31 沒有鏈，報告會明確記錄實際回退日期。

盤前補充檢查結果：`python -m pytest -q --maxfail=1` 完成 **1045 passed、1 skipped、5 warnings**，沒有測試失敗。
六個輸入代號的 IBKR `reqSecDefOptParams` 都包含 `2026-12-31`，因此目前沒有日期回退；
`SKHY` 已由 IBKR 合約資料確認為 `SK HYNIX INC-ADR`（NASDAQ，conId `899700992`），
IBKR 另列 `SKYH` 為 Sky Harbour Group。單一 Paper client 的盤前正股預檢全部取得 `ibkr_stock_last`，
但行情類型仍為 `Frozen`，六個價格均標記為不可執行。預檢保存於
`output/provider_connectivity/paper_20261125_215500_equity_quote_preflight.json`。

## 2026-11-25 盤中六標的 Paper 驗收

澳門時間 22:43 至 22:47，NVDA、PLTR、QQQ、GOOG、SKHY、META 依序完成。每檔由同一個
Paper client 完成正股訂閱、期權鏈、模型及盤中品質檢查，斷線後才啟動下一檔。六檔都用
`2026-12-31`，實際行情類型均為 `Live`，各取一次期權報價鏈。JSON、Markdown、TXT 及
候選批次均已保存，報告維持 `output/TICKER/` 的位置。

| 標的 | 正股參照價（美元） | 期權合約 | 雙邊報價 | 四策略候選列 | 通過報價品質 | 報告 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| NVDA | 141.705 | 128 | 84 | 256 | 0 | TXT (local-only; SHA-256 `2b83f2f7f1cae1798ee29b1514533e3d032b124336a504e1c7bec5ed0907d783`; `output/NVDA/report_NVDA_20261125_224305.txt`) |
| PLTR | 152.59 | 70 | 68 | 140 | 0 | TXT (local-only; SHA-256 `f19b0875bcb2a29d911bcaac512b410f0654e9b992d9d87a4429c6cc2e5874fd`; `output/PLTR/report_PLTR_20261125_224305.txt`) |
| QQQ | 608.82 | 566 | 472 | 1,132 | 0 | TXT (local-only; SHA-256 `6cefce03a5926c2f69a924d06f1160103e90d17483340cb8cf5a78ac4c96317b`; `output/QQQ/report_QQQ_20261125_224305.txt`) |
| GOOG | 261.965 | 92 | 86 | 184 | 0 | TXT (local-only; SHA-256 `c062e5a323adcbe869d7e07a3b48d3e592ab5ba792c0b27136b2b96478e571ff`; `output/GOOG/report_GOOG_20261125_224305.txt`) |
| SKHY | 102.4998 | 124 | 121 | 248 | 0 | TXT (local-only; SHA-256 `6daf6f3f9c27962ec7499e43e0e1109a0f5e2edd55a3f4600f1b4e0338907bf8`; `output/SKHY/report_SKHY_20261125_224305.txt`) |
| META | 574.92 | 212 | 192 | 424 | 0 | TXT (local-only; SHA-256 `88dcb547df15aa374768af52a22cdeefa2ae734072ac1eac067c73a37624eebf`; `output/META/report_META_20261125_224305.txt`) |
| 合計 |  | 1,192 | 1,023 | 2,384 | 0 |  |

### 已修復並驗證

- 開盤後兩輪掃描都成功保存行情。第一輪在組裝模型明細時中斷，第二輪在保存預測區間時中斷。
  兩處都把即時的 pandas DataFrame 當作存檔後的列清單。排名、模型明細、預測紀錄和品質探測
  現在共用期權鏈轉換。先以保存的 NVDA 行情離線重放，確認四種輸出可用，再重跑六檔驗收。
- 回退紀錄保存請求日、改查日和原因，TXT、Markdown 會顯示。若指定日取不到鏈，JSON 保留該次
  擷取紀錄。到期日清單未能取得時會保留原因。若所選日期仍取不到鏈，掃描狀態為阻擋。
  回退情境以測試驗證，這批盤中六檔均直接取得指定日期的期權鏈。
- 買賣盤同時缺失時，pandas 版候選曾重複記錄一次相同警告，造成保存前後的稽核誤報。
  已讓即時檢查只產生一項警告，保存稽核可辨識歷史輸出中的重複項及保留真正的欄位差異。
- 到期日查詢與合約鏈查詢在同一連線內重用有效的 `reqSecDefOptParams` 結果。
  盤中以 PLTR 核實，列出到期日並取得 35 Call、35 Put，合約定義請求只有一次。
  PLTR 合約定義重用驗證 (local-only; SHA-256 `877459bc53861adbb39e886c5a1a2792d956b2348c394489bc6cbec86e5329f1`; `output/verify/paper_20261125_pltr_secdef_reuse.json`)
- 修改完成後的全套 pytest 為 **1050 passed、1 skipped**，有 5 項相依套件棄用警告。

### 稽核結果與待跟進

六檔的 TXT 揭露檢查通過。保存稽核逐列比對了全部 2,384 列，合約身份、數值來源及 14,700
項可重算的公式欄位沒有發現差異。284 列缺必要報價輸入，判為 `PARTIAL`。稽核範圍包含每張
合約損益兩平、權利金及最大損益等確定性計算。供應商報價真值與樣本外勝率仍待驗證。
NVDA (local-only; SHA-256 `ecfdc398ff3b145ff85364ce3bd91ad4791b39172e0952f2a83f461b02032232`; `output/verify/paper_20261125_224305_NVDA_rth_acceptance_recheck.json`)、
PLTR (local-only; SHA-256 `80d56ef5ad1dbadd32bc45f2ffa7786af2f10979cc3f2df68f324bd09fd3f7ce`; `output/verify/paper_20261125_224305_PLTR_rth_acceptance_recheck.json`)、
QQQ (local-only; SHA-256 `f08353a43b04c1ad3cd5e8149f8e87311b554a99aafd436d3814bed06b29a6de`; `output/verify/paper_20261125_224305_QQQ_rth_acceptance_recheck.json`)、
GOOG (local-only; SHA-256 `d083692f96d4eea5952c482fd5a6b9886de245e5e5bfc9dd97932b4c08dfcb01`; `output/verify/paper_20261125_224305_GOOG_rth_acceptance_recheck.json`)、
SKHY (local-only; SHA-256 `d7d51fa508259af106835a60ea6a40ddc69815954ea6a2aa27125455db663996`; `output/verify/paper_20261125_224305_SKHY_rth_acceptance_recheck.json`)、
META (local-only; SHA-256 `8afc7501f7177f392469bcc312c19fa65cb710aa1d1ff83306dddd67a0941f34`; `output/verify/paper_20261125_224305_META_rth_acceptance_recheck.json`)

1. 先追查交易所來源欄位的供應差異。這三輪的原始買賣盤交易所欄位均為空，11/24 NVDA 保存批次
   曾取得來源。另在本次盤中抽查 NVDA、PLTR 各兩張合約，8 秒內四張均收到即時買賣盤，IBKR 的
   32、33、84 回調沒有收到非空交易所代碼。後續可核對不同交易時段和 IBKR 資料權限下的行為。
   原始回調抽查 (local-only; SHA-256 `2694f9d03e15b50f8cbd96a11504fe2f8818986061fe6668f1033eb9eeb4e48e`; `output/verify/paper_20261125_option_exchange_callback_sample.json`)
2. 核實 OI 生效日與報價條件的供應方式。此次 1,050 張合約有 OI 數值，全部缺 OI 生效日期，
   1,192 張均缺可驗證的報價條件及交易所來源。三項缺失已足以阻擋本批所有候選。
3. 核對正股與期權模型使用的參照價和快照時間。本批另有 244 列在 PLTR、QQQ、SKHY 觸發一致
   性閘門。338 列缺雙邊可用報價，原因可與其他閘門同時出現。
4. 本批保存了 12 組價格區間預測，可在對應期限後與實際股價比較覆蓋率。策略勝率校準仍需要
   期權進出場或結算結果及樣本外驗證。

## 2026-11-26 六份報告的 NO_TRADE 及 TXT 排版修正

使用者查看 2026-11-25 盤中批次時發現 NVDA、PLTR、QQQ、GOOG、SKHY、META 六份報告都顯示
`NO_TRADE`，而且原本的 TXT 詳細資料過於密集。已用六份已保存的 ranking JSON 離線重渲染，
沒有重新向 IBKR 提取數據，報告路徑和檔名保持不變。

### NO_TRADE 的實際原因

六檔合計 2,384 個策略候選，全部已完成四策略計算和各策略內排名，但可供覆核為 0，全部
屬於僅供診斷。這不是沒有行使價，也不是四個方向沒有模型輸出。每檔報告現在在決策摘要
先列候選總數、可供覆核數、診斷數、四策略各自的診斷首選行使價及主要阻擋原因。

共同阻擋條件為未能確認 OI 生效日期、報價條件和報價交易所來源。部分列另有報價數值無效、
買賣盤單邊或缺失、價差過闊、入場價低於內含價值，以及正股與期權模型參照價一致性問題。
這些是推薦品質和可執行性證據不足，不能解讀成公式已證明市場沒有交易機會。診斷候選仍會
保留 EV、到期獲利機率、Delta、IV、OI 和流動性數據，但不能升格為建倉建議。

### TXT 格式修正

`output_layer/option_decision_report.py` 新增候選與品質閘門摘要，將候選計數與阻擋原因分段
列出，並在策略行情、權利金、損益、希臘值、排名候選之間增加空行及獨立資料行。原始模型
詳解、數字、檔案位置和保存 JSON 沒有刪除或改寫。新增回歸測試確認四策略獨立計算、NO_TRADE
原因、排名文字和舊版模型詳解仍可讀取。

本次聚焦回歸測試為 **199 passed**，有 1 項第三方 `eventkit` 事件迴圈棄用警告。專門的文件排版 skill 不在目前技能清單內。報告排版沿用
本系統既有輸出器，策略段落的內容規則參考 `strategic-option-structures-mcmillan`，希臘值、
波動率和機率仍按各自模型規則輸出。Delta、IV、OI、Greeks、IBKR 等業界欄位名稱保留，旁邊
已補中文說明，避免把標準欄位名稱誤當成未翻譯的分析結論。

### 後續順序

1. 在 IBKR RTH 重新核對 OI 生效日、quote condition、交易所來源和正股／期權參照價，確認
   是供應商欄位限制還是本地映射問題。
2. 對能取得完整證據的候選逐策略重新跑品質閘門，仍保持 Long Call、Long Put、Short Call、
   Short Put 獨立排序，不因同方向而合併。
3. 收集跨日進出場或到期結果後，才校準模型機率和勝率，並更新報告的驗證狀態。
