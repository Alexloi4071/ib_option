# META Pipeline Audit 2026-04-05

## Why issues still remained after previous fixes
- Previous fixes were regression-driven and local, not a full live-data semantic audit.
- The existing tests mostly validated isolated modules and formatting behavior.
- The pipeline still lacks fail-fast invariants for expiration alignment, summary consistency, and prepass/final-pass data reuse.
- The repository was already in a large dirty state, and the original handoff note was empty, so the first recovery step focused on restoring runnable state.

## What had already been fixed before this audit
- `calculation_layer/module16_greeks.py`
  - Added explicit `model` field so the report can distinguish Black-Scholes Greeks vs American/binomial Greeks.
- `calculation_layer/module22_optimal_strike.py`
  - Added support for `markPrice` / `mark_price`-only snapshots.
  - Accepted snake_case aliases like `open_interest` and `last_price`.
  - Avoided dropping contracts that only have mark price but no bid/ask.
- `data_layer/data_fetcher.py`
  - Added `trading_days_to_expiration`, `calendar_days_to_expiration`, and `day_count_basis` into output payloads.
- `output_layer/report_generator.py`
  - Added consistency checks for report summary and executable strike.
  - Improved Module 27 / Module 30 / DTE formatting.
- Tests added/updated:
  - `tests/test_dividend_aware_iv.py`
  - `tests/test_module30_unusual_activity.py`
  - `tests/test_report_summary_consistency.py`
- This session also repaired a blocking syntax error in `main.py` so the regression suite could run again.

## Confirmed live-run issues from META / 2026-06-18
1. Critical: requested expiration is not enforced.
   - Requested `2026-06-18`, but RapidAPI result stored `2026-04-06` contracts.
   - This invalidates option-sensitive modules that depend on DTE and premium.
2. Critical: summary still injects fake IV Rank 50 when IV Rank is missing.
   - Module 18 correctly returns missing IV Rank, but main flow still defaults to 50.
3. High: prepass + final pass rerun the full data fetch.
   - The same analysis runs twice, so live/degraded data can diverge between passes.
4. High: report summary conflicts with downstream modules.
   - Summary says `Observe / Wait`, while Module 24 / Module 27 lean bearish / Long Put.
5. High: pricing comparisons are not trustworthy when contract expiration mismatches.
   - Module 3 arbitrage conclusions can compare the wrong market contract against the wrong theoretical horizon.
6. High: Theta consistency is broken across modules.
   - Module 16 shows non-zero Theta, but Module 26 reports `0.00/day`.
7. High: Module 32 Greeks are zeroed out.
   - Complex strategy Greeks are being emitted as `0.0000`, which is not believable for the generated structures.
8. Medium: fallback/source accounting is incomplete.
   - The report source summary does not clearly reflect that RapidAPI supplied the option chain in this run.
9. Medium: degraded-source mode does not sufficiently lower confidence or block trade-facing conclusions.
10. Medium: there is no end-to-end invariant test asserting summary/body/data agreement for a live-like degraded run.

## One-pass repair task list
### Phase 1: Data integrity guards
- Enforce `option_chain.expiration == requested expiration` for all providers.
- Reject, refetch, or hard-fail mismatched chains instead of silently accepting them.
- Add provider-level expiration validation tests for RapidAPI and other fallback paths.

### Phase 2: Remove fake defaults
- Remove `IV Rank = 50.0` and `IV Percentile = 50.0` fallback injection from `main.py`.
- Preserve `None` all the way into strategy recommendation and report summary.
- Make summary logic explicitly say `IV Rank unavailable` instead of fabricating neutrality.

### Phase 3: Freeze data across prepass/final pass
- Stop refetching live data in the formal pass when prepass already has the dataset.
- Reuse the exact same raw option chain and stock snapshot when resolving final strike.
- Add a regression test that asserts only one data acquisition cycle for explicit-expiration analysis.

### Phase 4: Summary-body consistency
- Make final summary derive from the same validated trade context used by Modules 22/24/27.
- If direction is bearish but recommendation is `Observe / Wait`, the reason must be based on real blockers, not fake IV defaults.
- Add a report-level invariant check for summary vs Module 24 / Module 27 / strategy recommendations.

### Phase 5: Option-sensitive module validation
- Audit Modules 3, 15, 16, 18, 22, 26, 27, 32 under expiration-sensitive scenarios.
- Ensure theoretical price, DTE basis, premium, Greeks, and scoring all refer to the same contract set.
- Add contract identity fields into intermediate payloads where missing.

### Phase 6: Theta and complex-strategy Greeks
- Trace why Module 26 displays Theta as zero while Module 16 is non-zero.
- Trace why Module 32 emits zero Greeks for generated combinations.
- Add explicit regression tests for non-zero Theta / Greeks propagation into report formatting.

### Phase 7: Degraded-mode governance
- Make the report clearly downgrade trust when IBKR is down and fallback providers return partial or stale data.
- Option-sensitive conclusions should be blocked or labeled `degraded confidence` when contract identity cannot be guaranteed.
- Expand the source-status section so the actual option-chain provider is always visible.

### Phase 8: End-to-end audit coverage
- Add a new smoke/integration test that simulates:
  - missing IV Rank
  - fallback option chain provider
  - explicit expiration request
  - summary/report consistency assertions
- Add a post-run validator that checks:
  - requested expiration == analyzed contract expiration
  - summary strategy aligns with module outputs or explicitly states why not
  - no fabricated IV Rank values
  - no zeroed Greeks where inputs are valid

## Recommended execution order
1. Expiration enforcement
2. Remove fake IV defaults
3. Freeze prepass/final-pass data
4. Repair summary-body consistency
5. Repair Theta / complex-strategy Greek propagation
6. Add end-to-end degraded-run audit tests