# Option System Remaining Work And Handoff - 2026-05-27

This document is the handoff checklist for continuing the current US equity option / IBKR accuracy upgrade.

Current working tree status after 2026-05-28 updates: committed baseline plus focused option-flow history work in progress. Do not reset the tree. Treat the current state as in-progress work that passed the focused option-flow tests below.

Latest focused verification:

```text
python -m pytest tests/test_ibkr_helpers.py tests/test_ibkr_option_model_mapping.py tests/test_ibkr_stock_full_data_mapping.py tests/test_provider_degradation_governance.py tests/test_pipeline_option_diagnostics.py tests/test_module22_priority_a3.py tests/test_module27_expiry_choice_integration.py tests/test_module42_surface_integration.py tests/test_expected_value_engine_regime.py tests/test_module47_event_vol_crush.py tests/test_book_logic_strategy_upgrade.py tests/test_option_snapshot_store.py tests/test_report_summary_consistency.py -q

114 passed, 1 warning
```

Latest 2026-05-28 focused verification:

```text
python -m pytest tests/test_option_flow_history_store.py tests/test_option_snapshot_store.py tests/test_module30_unusual_activity.py tests/test_strike_surface_analyzer.py -q

19 passed, 1 warning
```

Latest 2026-06-16 delivery verification:

```text
python -m py_compile calculation_layer\module39_position_tracker.py main.py output_layer\report_generator.py
python -m pytest tests/test_module22_priority_a3.py tests/test_report_summary_consistency.py tests/test_ibkr_option_model_mapping.py tests/test_pipeline_option_diagnostics.py tests/test_module25_volatility_smile.py -q
python -m pytest tests/test_meta_labeler_backtester.py tests/test_probability_calibration.py tests/test_validation_report.py tests/test_label_recommendation_outcomes_cli.py -q

76 passed, 1 warning
21 passed
```

Latest 2026-06-16 IBKR PAPER smoke:

```text
python main.py --ticker NASA --expiration 2026-07-17 --type C --strike 40 --premium 1.5 --position "NASA 2026-07-17 40 C" --paper

Report: output/NASA/report_NASA_20260616_223332.txt
JSON: output/NASA/json/report_NASA_20260616_223332.json
Module 39 recommendation: Close
Position quote: bid 0.45, ask 0.50, mark 0.50
P/L: -70.0% using bid exit value
Greeks: delta 0.1553, gamma 0.0354, theta -0.0274
Expected move: 68% range 24.49-38.13, 80% reference 22.58-40.04, 90% reference 20.09-42.53
Strike/68% move ratio: 1.27x
Breakeven/68% move ratio: 1.49x
```

## 0. 2026-06-16 Delivery Schedule Items 1-6

This section tracks the current delivery request: make sure option data enters position decisions correctly, make expected move realistic, and define when validation/reporting can be finalized.

### 0.1 Data Enters Existing-Position Decisions

Status: implemented and focused-tested.

- `main.py` now resolves the exact user-position contract from the live option chain by strike and option type before calling Module 39.
- Module 39 receives the actual contract quote, live contract Greeks, expected-move context, technical-direction context, and volume context.
- If exact contract Greeks are unavailable, the pipeline falls back to the older `module16_greeks` payload rather than failing the run.
- If the option-chain row for the held strike is incomplete, `main.py` now refreshes the exact held contract through IBKR `get_option_quote()` and merges the live quote/Greeks back into Module 39.
- This fixes the previous risk where an existing position such as `NASA 2026-07-17 40C` could be evaluated with generic or ATM Greeks instead of the held contract row.

### 0.2 Expected Move Policy

Status: implemented for position decisions.

- Primary trading range is `68% / 1 sigma`.
- `80%` is retained as a risk-control reference.
- `90%` is retained only as a tail/risk reference, not the main range for normal option decision framing.
- Module 39 receives all three ranges, but its main strike and breakeven ratios are measured against the `68%` range.

### 0.3 Position Lifecycle Decision Upgrade

Status: implemented and focused-tested.

- `calculation_layer/module39_position_tracker.py` now evaluates existing long options with quote, P/L, Greeks, expected move, technical conflict, liquidity, and time-decay context.
- Recommendations now include `Hold`, `Hold only with trigger`, `Trim / Close into strength`, and `Close`.
- A NASA-like long call regression was added: spot around 32.36, long 40C entry 1.50, current bid/ask 0.60/0.65, IV 73.18%, delta about 0.19, and 40 strike outside the 68% expected move. Expected recommendation: `Close`.

### 0.4 Report Output

Status: implemented and focused-tested.

- Module 39 report output now displays:
  - position quote: bid, ask, mid, mark, exit-value basis, spread
  - liquidity and IV: volume, open interest, IV, market data type, Greek source
  - P/L: per-share, percent, per-contract
  - Greeks and theta drag
  - expected move: 68% primary range plus 80% and 90% references
  - strike and breakeven ratios versus the 68% expected move
  - technical direction/confidence and volume trend when available

### 0.5 Validation And Labeling

Status: infrastructure available, empirical conclusion not final.

- Validation tests pass for meta-labeling, purged CV, probability calibration, validation report, and labeling CLI.
- Current validation can be used as a workflow/bootstrap check only when labels are auto-underlying or quote-replay based.
- Do not claim strategy edge, fill-quality edge, or calibrated win-rate improvement until enough target-labeled and quote/fill-quality records exist.
- Practical bootstrap threshold: at least 50 target-labeled trade recommendations.
- Stronger calibration threshold: 200+ target-labeled records.
- Fill-quality claims require actual paper/live fills, not only snapshots.

### 0.6 Finalization Criteria

Code/report policy can be stabilized after the current focused tests and one successful IBKR PAPER smoke run for an existing position. Decision logic can be considered release-candidate after repeated PAPER runs across both liquid and thinner symbols without data-path regressions.

Recommended PAPER smoke set:

```text
python main.py --ticker NFLX --expiration 2026-07-10 --paper
python main.py --ticker NASA --expiration 2026-07-17 --type C --strike 40 --premium 1.5 --position "NASA 2026-07-17 40 C" --paper
```

Recommended validation gate:

```text
python scripts/label_recommendation_outcomes.py --output-dir output --auto-option-quote-replay --horizon-days 3
python scripts/validate_recommendation_improvement.py --output-dir output --report-dir docs/validation --sample-id current_output_snapshots
```

## 1. Current Completed Work Not Yet Committed

These changes appear implemented and tested, but still need final review and commits.

### 1.1 IBKR Option Data Quality Governance

Primary files:

- `data_layer/ibkr_client.py`
- `calculation_layer/pipeline_option_diagnostics.py`
- `calculation_layer/strategy_recommendation.py`
- `output_layer/report_generator.py`
- `tests/test_ibkr_option_model_mapping.py`
- `tests/test_provider_degradation_governance.py`
- `tests/test_book_logic_strategy_upgrade.py`

Implemented behavior:

- IBKR option snapshot rows now expose `market_data_type`, `outside_rth`, and `warnings`.
- Option-chain diagnostics now summarize:
  - delayed/frozen IBKR market data
  - bad quote rate
  - wide bid/ask spread rate
  - mark-only quote rate
- Strategy recommendation gates now block option structures when IBKR data quality is not executable.
- Report summary now downgrades critical IBKR quote quality to `NO_TRADE`.

Commit suggestion:

```text
commit: gate option recommendations on IBKR quote quality
```

Include:

- `data_layer/ibkr_client.py`
- `calculation_layer/pipeline_option_diagnostics.py`
- `calculation_layer/strategy_recommendation.py`
- `output_layer/report_generator.py`
- related tests listed above

### 1.2 Surface, Event, EV, And Expiry Upgrade

Primary files:

- `calculation_layer/expected_value_engine.py`
- `calculation_layer/event_volatility_context.py`
- `calculation_layer/module22_optimal_strike.py`
- `calculation_layer/module27_multi_expiry_comparison.py`
- `calculation_layer/module41_volatility_surface.py`
- `calculation_layer/module42_volatility_forecast.py`
- `calculation_layer/module47_event_vol_crush.py`
- `tests/test_expected_value_engine_regime.py`
- `tests/test_module27_expiry_choice_integration.py`
- `tests/test_module42_surface_integration.py`
- `tests/test_module47_event_vol_crush.py`
- `tests/test_module22_priority_a3.py`

Implemented behavior:

- Module 22 strike ranking consumes surface dislocation, event volatility context, and regime-conditioned EV overlay.
- Module 27 expiry comparison receives event/surface/term-structure context.
- Module 42 volatility forecast integrates surface context.
- Module 47 event volatility crush exists and is tested.

Commit suggestion:

```text
commit: integrate surface event and EV context into option ranking
```

### 1.3 Book-Derived Rule Metadata And Strategy Structure Comparators

Primary files:

- `calculation_layer/book_rule_metadata.py`
- `calculation_layer/strategy_recommendation.py`
- `output_layer/report_generator.py`
- `main.py`
- `tests/test_book_logic_strategy_upgrade.py`
- `tests/test_report_summary_consistency.py`

Implemented behavior:

- Static book-derived rule metadata exists in code.
- Strategy recommendations can attach rule source metadata.
- Structure comparators exist for:
  - bullish: Buy Stock / Long Call / Short Put
  - bearish: Short Stock / Long Put / Bear Call Spread
  - neutral: Observe / Wait / Iron Condor / Calendar Spread
  - shareholder: Buy & Hold / Covered Call
- Report generator renders comparator and rule-source sections.

Important limitation:

- This is not a Codex skill.
- The runtime uses compact static rule metadata; it does not read full book text during analysis.
- Source attribution is explanatory only and must not raise confidence by itself.

Commit suggestion:

```text
commit: add book-derived strategy rules and structure comparators
```

### 1.4 Snapshot, Feature Store, Calibration, And Validation Foundation

Primary files:

- `output_layer/option_snapshot_store.py`
- `calculation_layer/module63_feature_store.py`
- `calculation_layer/module64_meta_labeler.py`
- `calculation_layer/module65_purged_cv_backtester.py`
- `calculation_layer/module66_probability_calibration.py`
- `calculation_layer/module67_validation_report.py`
- `scripts/validate_recommendation_improvement.py`
- `docs/validation/book_system_validation_report.json`
- `tests/test_option_snapshot_store.py`
- `tests/test_meta_labeler_backtester.py`
- `tests/test_probability_calibration.py`
- `tests/test_validation_report.py`

Implemented behavior:

- Snapshots now include a `feature_record`.
- Feature records include market context, final recommendation, module 22/27/41/42/47 context, execution quality context, and an outcome placeholder.
- Validation report infrastructure exists.
- Current validation report has 795 records, 795 labeled records, and 36 target-labeled records.
- Report status is now `available`, but label quality is `bootstrap` because target labels use underlying-price movement only.

Commit suggestion:

```text
commit: add recommendation feature records and validation report pipeline
```

## 2. Work Still Not Done

### 2.0 Daily Option Flow History

Status update 2026-05-28:

- Implemented focused option-flow recording in `output_layer/option_flow_history_store.py`.
- `OptionSnapshotStore.save_snapshot()` now writes a sibling flow observation for each snapshot:
  - per-run file: `output/<TICKER>/json/option_flow_<TICKER>_<timestamp>.json`
  - index file: `output/<TICKER>/json/option_flow_history_index.json`
- Each contract-level flow record preserves:
  - expiration, call/put, strike
  - bid, ask, mid, mark, last, market price
  - open interest, volume, volume/OI
  - IV and Greeks: delta, gamma, theta, vega, rho
  - previous OI/price/IV/Greek values and deltas
  - inferred flow classification such as `opening_build`, `oi_build`, `closing_flow`, `oi_unwind`
- Report Module 36 now displays flow-history file paths, comparable contract counts, top call/put builds/unwinds, warnings, and tentative directional bias.
- `scripts/analyze_option_flow_history.py` can inspect the latest saved flow summary without fetching new market data.
- `scripts/backfill_option_flow_history.py` can derive flow-history files from existing saved snapshots. It defaults to dry-run and writes only with `--apply`.

Important interpretation rules:

- A single snapshot starts the baseline only; it cannot prove new opening.
- OI is not real-time. Treat same-day volume as supporting context, not proof.
- Call OI build is not automatically bullish and put OI build is not automatically bearish, because the system cannot always know whether premium was bought or sold.
- Frozen/delayed IBKR data remains planning-only and must not override execution gates.

Next useful live/paper test:

```text
python main.py --ticker NVDA --paper
python main.py --ticker QQQ --expiration 2026-06-18 --paper
```

Run during US regular trading hours, then rerun later or next session so OI deltas become comparable.

Inspect the latest saved flow summary:

```text
python scripts/analyze_option_flow_history.py --ticker NVDA --expirations 5
python scripts/analyze_option_flow_history.py --ticker QQQ --expirations 5 --json
```

Backfill existing snapshots into flow history without touching the snapshots:

```text
python scripts/backfill_option_flow_history.py --output-dir output
python scripts/backfill_option_flow_history.py --output-dir output --apply
```

### 2.1 Labeled Outcome Samples

Status update 2026-06-09:

- `docs/validation/book_system_validation_report.json`
  - `total_records`: 795
  - `labeled_records`: 795
  - `target_labeled_records`: 36
  - `status`: `available`
  - `label_quality.status`: `bootstrap`
- `scripts/backfill_legacy_feature_records.py` was added to backfill Module 63 feature records into legacy snapshots before labeling.
- `scripts/label_recommendation_outcomes.py --auto-underlying --horizon-days 3 --apply` was run against current `output`.
- `Observe / Wait` / no-trade recommendations are labeled as `auto_underlying_no_trade` and excluded from `strategy_suitable` validation targets.
- Directional/option-structure recommendations are labeled as `auto_underlying` and remain the only current calibration/validation targets.
- `scripts/label_recommendation_outcomes.py` now also supports saved option quote replay with `--auto-option-quote-replay`.
- VZ paper test was run for `--expiration 2026-07-02`; it saved `output/VZ/json/option_snapshot_VZ_20260609_141158.json`.
- The VZ 2026-07-02 run was an overnight/frozen snapshot (`market_data_type=2`) and recommended `Observe / Wait`, so it is a quote-history baseline only, not an executable/fill label.

Minimum required to unlock current report status:

- 5 target-labeled records, based on current validator default. This is now met.

Practical minimum for useful conclusions:

- 50 to 100 target-labeled records before interpreting metrics seriously. Current target-labeled count is 36, so treat metrics as workflow/bootstrap checks.
- 200+ target-labeled records before trusting calibration buckets beyond rough guidance.

Current outcome template:

```json
{
  "status": "unlabeled",
  "label_timestamp": null,
  "realized_pnl": null,
  "realized_pnl_percent": null,
  "max_adverse_excursion": null,
  "max_favorable_excursion": null,
  "direction_correct": null,
  "strategy_suitable": null,
  "expiry_quality": null,
  "notes": []
}
```

Current reproducible label workflow:

1. Backfill legacy snapshots into feature-record schema:

```text
python scripts/backfill_legacy_feature_records.py --output-dir output --apply
```

2. Apply 3-trading-day underlying-price labels:

```text
python scripts/label_recommendation_outcomes.py --output-dir output --auto-underlying --horizon-days 3 --apply
```

3. When at least two same-ticker, same-expiry snapshots exist for a trade recommendation, replay saved option quotes:

```text
python scripts/label_recommendation_outcomes.py --output-dir output --auto-option-quote-replay --horizon-days 3
python scripts/label_recommendation_outcomes.py --output-dir output --auto-option-quote-replay --horizon-days 3 --commission-per-contract 0.65 --slippage-per-contract 1.35 --apply
```

4. Regenerate validation report with:

```text
python scripts/validate_recommendation_improvement.py --output-dir output --report-dir docs/validation --sample-id current_output_snapshots
```

Remaining empirical-validation gap:

- Add 14+ more target-labeled trade recommendations to reach the practical 50-record bootstrap threshold.
- Add successful `option_quote_replay` labels from same-expiry entry/exit snapshots before making quote-based option strategy claims.
- Add actual paper/live fill labels before making fill-quality or realized broker-execution claims.
- Add event outcome fields before interpreting event-window forecast error.
- Add labeled execution-gated recommendations before interpreting execution-quality false-positive control.

### 2.2 Labeled Outcome Field Synchronization Risks

Status update:

- Done in current working tree for the first-pass schema expansion.
- `module63_feature_store.empty_outcome_template()` now includes the expanded label fields.
- `module64_meta_labeler.MetaLabeler.label_record()` now writes expanded label metadata while preserving existing validation targets.
- Validation and calibration still use `strategy_suitable` as the binary target.

If adding new outcome fields, synchronize these files:

- `calculation_layer/module63_feature_store.py`
  - update `empty_outcome_template()`
  - ensure new fields are written into every new feature record
- `calculation_layer/module64_meta_labeler.py`
  - update automatic label creation if the field can be derived from prices
- `calculation_layer/module65_purged_cv_backtester.py`
  - update training/evaluation target extraction if the new field affects success labels
- `calculation_layer/module66_probability_calibration.py`
  - update `strategy_suitable` / confidence target logic only if success definition changes
- `calculation_layer/module67_validation_report.py`
  - add or update metrics consuming the new outcome field
- `output_layer/option_snapshot_store.py`
  - ensure saved snapshots include updated outcome template
- `tests/test_option_snapshot_store.py`
  - update expected snapshot structure
- `tests/test_validation_report.py`
  - add expected metric behavior
- `scripts/validate_recommendation_improvement.py`
  - usually no change unless CLI options are added

Recommended additional outcome fields:

```json
{
  "label_method": "manual|auto_underlying|auto_option_quote|actual_fill",
  "horizon_trading_days": 3,
  "entry_underlying_price": null,
  "exit_underlying_price": null,
  "entry_option_price": null,
  "exit_option_price": null,
  "entry_price_basis": "actual_fill|ask|bid|mid|mark",
  "exit_price_basis": "actual_fill|bid|ask|mid|mark|intrinsic",
  "slippage_per_contract": null,
  "commission_per_contract": null,
  "stop_hit": null,
  "target_hit": null,
  "label_confidence": "high|medium|low"
}
```

Important design rule:

- Do not redefine `strategy_suitable` casually. It is currently the main binary success target for validation and calibration.
- If a richer success target is needed, add a new field such as `trade_outcome_quality` instead of replacing `strategy_suitable`.

### 2.3 Auto Labeling Script

Status update:

- Manual CSV and first-pass auto-underlying labeling CLI is implemented:

```text
scripts/label_recommendation_outcomes.py
```

Recommended script:

```text
scripts/label_recommendation_outcomes.py
```

First version should support:

- dry-run mode: implemented as default
- one ticker or all tickers: implemented via optional `--ticker`
- fixed horizon, e.g. `--horizon-days 3`: implemented
- manual CSV import mode: implemented via required `--manual-csv`
- underlying-price auto label mode: implemented via `--auto-underlying`
- saved option quote replay mode: implemented via `--auto-option-quote-replay`
- update snapshot JSON in place only with explicit flag: implemented via `--apply`

Example:

```text
python scripts/label_recommendation_outcomes.py --output-dir output --manual-csv labels.csv --ticker AAPL --horizon-days 3
python scripts/label_recommendation_outcomes.py --output-dir output --manual-csv labels.csv --ticker AAPL --horizon-days 3 --apply
python scripts/label_recommendation_outcomes.py --output-dir output --auto-underlying --horizon-days 3
python scripts/label_recommendation_outcomes.py --output-dir output --auto-underlying --horizon-days 3 --apply
python scripts/label_recommendation_outcomes.py --output-dir output --auto-option-quote-replay --horizon-days 3
python scripts/label_recommendation_outcomes.py --output-dir output --auto-option-quote-replay --horizon-days 3 --apply
```

Current limitation:

- Auto labels use underlying daily OHLC only.
- `option_quote_replay` uses saved snapshot bid/ask only; it does not prove actual fills.
- Actual paper/live fill labeling is still not implemented.
- CSV matching supports snapshot path, ticker/timestamp, or ticker/strategy matching.
- `Observe / Wait` no-trade labels are recorded for audit but excluded from `strategy_suitable` calibration targets.

Commit suggestion:

```text
commit: add outcome labeling CLI for recommendation snapshots
```

### 2.4 Real Data Backfill

Status update:

- First-pass underlying-price backfill is implemented.
- `calculation_layer/module68_underlying_outcome_labeler.py` can label a feature record from injected underlying entry/exit prices.
- `scripts/label_recommendation_outcomes.py` now supports `--auto-underlying` using yfinance daily OHLC data.
- `calculation_layer/module69_option_quote_replay_labeler.py` can replay saved entry/exit option quotes for supported single-leg and vertical-spread recommendations.
- Quote replay requires a later same-ticker, same-expiry snapshot with matching contracts and two-sided bid/ask quotes.
- `scripts/backfill_legacy_feature_records.py` can add Module 63 feature records to legacy snapshots so they can enter the same labeling/reporting pipeline.
- The CLI still defaults to dry-run and writes only with `--apply`.

Example:

```text
python scripts/label_recommendation_outcomes.py --output-dir output --ticker AAPL --horizon-days 3 --auto-underlying
python scripts/label_recommendation_outcomes.py --output-dir output --ticker AAPL --horizon-days 3 --auto-underlying --apply
python scripts/label_recommendation_outcomes.py --output-dir output --ticker VZ --horizon-days 3 --auto-option-quote-replay
```

Verification added:

- `tests/test_underlying_outcome_labeler.py`
- `tests/test_option_quote_replay_labeler.py`
- `tests/test_label_recommendation_outcomes_cli.py`
- `tests/test_backfill_legacy_feature_records.py`

Choices:

- low complexity: use underlying price change to label direction and suitability: implemented as first pass
- medium complexity: use saved option quote snapshots from IBKR if available: implemented for same-expiry snapshot replay
- high complexity: replay option legs, spreads, slippage, assignment, and expiry payoff

Recommendation:

- Start with underlying-based labels for 50 to 100 samples.
- Add option-price labels later.
- Keep `label_method` explicit so validation knows label quality.

Important limitation:

- `label_method=auto_underlying` uses underlying prices only.
- `label_method=option_quote_replay` uses saved bid/ask snapshots and can deduct configured commission/slippage, but still does not prove actual broker fills, assignment, early exercise, or expiry exercise outcome.
- Treat these labels as medium-confidence workflow/bootstrap samples, not final empirical proof of option strategy profitability.

### 2.5 Book Corpus To Codex Skills

Status update:

- Done in current working tree / local Codex skill directory.
- Six personal Codex skills were created from distilled, non-verbatim book principles.
- Each skill contains implementation guidance, local module mapping, change checklists, and focused tests to run.
- Runtime analysis still uses repo code and static rule metadata; it does not depend on reading the book skills.

Current local skill directory:

```text
C:\Users\jy032\.codex\skills
```

Current contents:

```text
.system
financial-ml-validation-lopez-de-prado
option-volatility-natenberg
options-greeks-passarelli
positional-options-sinclair
strategic-option-structures-mcmillan
volatility-trading-sinclair
```

Validation:

```text
python C:\Users\jy032\.codex\skills\.system\skill-creator\scripts\quick_validate.py C:\Users\jy032\.codex\skills\<skill-name>
```

All six skills passed `quick_validate.py`.

## 3. Book-To-Skill Progress Plan

The current system has static rule metadata, and each major book/methodology group now has a local Codex skill for future developer guidance. Runtime decisions should still come from repo code and market data, not from reading skill files during analysis.

Recommended approach:

- Use repo code for runtime decisions.
- Use Codex skills for developer guidance, future implementation, and consistency when modifying the system.
- Do not make runtime analysis depend on reading copyrighted book text.
- Skills should contain distilled non-verbatim principles, module mapping, implementation checklists, and tests to run.

### 3.1 Option Volatility And Pricing - Sheldon Natenberg

Current status:

- Partially represented in `book_rule_metadata.py`:
  - `OPT_VOL_001`
  - `OPT_VOL_002`
  - `OPT_EVENT_001`
  - `OPT_SURFACE_001`
- Partially implemented in:
  - `module22_optimal_strike`
  - `module41_volatility_surface`
  - `module42_volatility_forecast`
  - `module47_event_vol_crush`

Skill status:

- Created and validated at:

```text
C:\Users\jy032\.codex\skills\option-volatility-natenberg
```

Skill should include:

- IV versus realized volatility rules
- smile/skew dislocation handling
- event expected move versus IV crush
- long premium versus short premium decision rules
- tests to run for surface/event/EV changes

Suggested skill name:

```text
option-volatility-natenberg
```

### 3.2 Options As A Strategic Investment - Lawrence G. McMillan

Current status:

- Partially represented in:
  - `OPT_STRAT_001`
  - `OPT_STRAT_002`
  - `OPT_STRAT_003`
  - `OPT_STRAT_004`
- Partially implemented in:
  - bullish/bearish/neutral/shareholder structure comparators
  - covered-call and short-put logic
  - assignment-risk governance

Skill status:

- Created and validated at:

```text
C:\Users\jy032\.codex\skills\strategic-option-structures-mcmillan
```

Skill should include:

- short put as assignment/accumulation trade
- covered call as stock-management trade
- vertical spread risk-control framing
- iron condor range requirements
- assignment and early-exercise checklist

Suggested skill name:

```text
strategic-option-structures-mcmillan
```

### 3.3 Trading Options Greeks - Dan Passarelli

Current status:

- Partially represented in:
  - `OPT_VOL_001`
  - `OPT_EXEC_001`
  - `OPT_STRAT_001`
- Partially implemented in:
  - Greeks scoring
  - theta/vega treatment
  - execution quality gate
  - assignment/carry checks

Skill status:

- Created and validated at:

```text
C:\Users\jy032\.codex\skills\options-greeks-passarelli
```

Skill should include:

- delta band selection
- gamma/theta/vega tradeoff
- theta decay by structure
- volatility sensitivity by structure
- when Greeks are stale or unreliable

Suggested skill name:

```text
options-greeks-passarelli
```

### 3.4 Volatility Trading - Euan Sinclair

Current status:

- Partially represented in:
  - `OPT_STRAT_005`
  - `OPT_EVENT_001`
  - `OPT_SURFACE_001`
- Partially implemented in:
  - EV overlay
  - term-structure context
  - surface context
  - validation/calibration foundation

Skill status:

- Created and validated at:

```text
C:\Users\jy032\.codex\skills\volatility-trading-sinclair
```

Skill should include:

- variance risk premium concepts
- forecasting versus pricing distinction
- event-volatility treatment
- term-structure and calendar spread checks
- model validation warnings

Suggested skill name:

```text
volatility-trading-sinclair
```

### 3.5 Positional Option Trading - Euan Sinclair

Current status:

- Partially represented in:
  - `OPT_EXEC_001`
  - `ML_VALIDATION_001`
- Partially implemented in:
  - execution quality gates
  - recommendation snapshot tracking
  - validation report foundation

Skill status:

- Created and validated at:

```text
C:\Users\jy032\.codex\skills\positional-options-sinclair
```

Skill should include:

- position lifecycle
- entry quality and liquidity
- adjustment/exit thinking
- portfolio-level exposure concerns
- validation requirements

Suggested skill name:

```text
positional-options-sinclair
```

### 3.6 Advances In Financial Machine Learning - Marcos Lopez de Prado

Current status:

- Partially represented in:
  - `ML_VALIDATION_001`
- Partially implemented in:
  - `module64_meta_labeler`
  - `module65_purged_cv_backtester`
  - `module66_probability_calibration`
  - `module67_validation_report`

Skill status:

- Created and validated at:

```text
C:\Users\jy032\.codex\skills\financial-ml-validation-lopez-de-prado
```

Skill should include:

- meta-labeling
- purged cross-validation
- embargo
- leakage avoidance
- probability calibration
- minimum sample warnings

Suggested skill name:

```text
financial-ml-validation-lopez-de-prado
```

## 4. Recommended Commit Order

Use separate commits so the next worker can revert or audit by topic.

### Commit 1

```text
add book rule metadata and structure comparators
```

Include:

- `calculation_layer/book_rule_metadata.py`
- `calculation_layer/strategy_recommendation.py`
- report formatter changes related to rule metadata and structure comparators
- `tests/test_book_logic_strategy_upgrade.py`
- related report summary tests

### Commit 2

```text
integrate surface event and EV option ranking context
```

Include:

- `calculation_layer/expected_value_engine.py`
- `calculation_layer/event_volatility_context.py`
- `calculation_layer/module22_optimal_strike.py`
- `calculation_layer/module27_multi_expiry_comparison.py`
- `calculation_layer/module41_volatility_surface.py`
- `calculation_layer/module42_volatility_forecast.py`
- `calculation_layer/module47_event_vol_crush.py`
- related tests

### Commit 3

```text
gate recommendations on IBKR option data quality
```

Include:

- `data_layer/ibkr_client.py`
- `calculation_layer/pipeline_option_diagnostics.py`
- strategy/report quality gate changes if not already included
- `tests/test_ibkr_option_model_mapping.py`
- `tests/test_provider_degradation_governance.py`

### Commit 4

```text
add recommendation feature store and validation report pipeline
```

Include:

- `output_layer/option_snapshot_store.py`
- `calculation_layer/module63_feature_store.py`
- `calculation_layer/module64_meta_labeler.py`
- `calculation_layer/module65_purged_cv_backtester.py`
- `calculation_layer/module66_probability_calibration.py`
- `calculation_layer/module67_validation_report.py`
- `scripts/validate_recommendation_improvement.py`
- `docs/validation/*`
- validation/snapshot tests

### Commit 5

```text
document book-system audit and remaining validation work
```

Include:

- `docs/BOOK_SYSTEM_KNOWLEDGE_AUDIT_2026-05-07.md`
- this handoff document

## 5. Next Work Sequence

Recommended next steps:

1. Review and commit the current tested changes in topic-sized commits.
2. Build a simple labeling CLI for existing snapshots.
3. Manually label 20 to 50 snapshots to test workflow.
4. Regenerate validation report and verify metrics become available.
5. Expand to 100+ labels.
6. Only then tune calibration thresholds.
7. Create Codex skills for each book group.
8. Add tests that confirm future recommendation changes still cite relevant rule metadata and do not claim empirical confidence without labels.

## 6. Warnings For Future Work

- Do not claim strategy win-rate improvement until labeled records exist.
- Do not use book source metadata to raise confidence.
- Do not let delayed/frozen IBKR option quotes produce executable trade recommendations.
- Do not treat mark-only quotes as live executable quotes.
- Do not train calibration on unlabeled or look-ahead data.
- Do not add outcome fields without updating feature store, validation, snapshot tests, and calibration target logic.
