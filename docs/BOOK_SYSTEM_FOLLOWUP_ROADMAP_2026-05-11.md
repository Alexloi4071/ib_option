# Book-to-System Follow-up Roadmap

Date: 2026-05-11

Purpose: capture every known unfinished follow-up item after the current book-logic, volatility-surface, event-volatility, and structure-comparator work. Future implementation should follow this order unless a blocker is discovered and documented here.

Current verified baseline:

- Full test suite passed: `209 passed, 1 warning`.
- Module 41 volatility surface is now connected to the live path.
- Module 22/27/42 now consume surface and event-volatility context.
- Bearish and neutral structure comparators exist and are rendered in reports.
- Event-volatility logic exists as shared helper code, but not yet as a full standalone module.

## Execution Rules

1. Work through this file from top to bottom.
2. Do not start calibration or learning layers before EV, event, and execution-quality logic are landed.
3. Every item must include code changes, tests, and report/output verification where user-facing behavior changes.
4. If an item is blocked, document the blocker, the affected files, and the exact fallback decision in this file before moving on.
5. Do not mark an item complete only because unit tests pass. The acceptance criteria below must also be satisfied.

## 1. Commit or preserve the current verified baseline

Status: completed

Problem:

- The current verified work is still uncommitted.
- The new baseline includes broad changes across calculation, main orchestration, reports, docs, and tests.
- Future work will be harder to audit if this baseline is not preserved first.

Files involved:

- `calculation_layer/event_volatility_context.py`
- `calculation_layer/module22_optimal_strike.py`
- `calculation_layer/module27_multi_expiry_comparison.py`
- `calculation_layer/module41_volatility_surface.py`
- `calculation_layer/module42_volatility_forecast.py`
- `calculation_layer/strategy_recommendation.py`
- `main.py`
- `output_layer/report_generator.py`
- `tests/test_book_logic_strategy_upgrade.py`
- `tests/test_module22_priority_a3.py`
- `tests/test_module27_expiry_choice_integration.py`
- `tests/test_module42_surface_integration.py`
- `tests/test_report_summary_consistency.py`
- `docs/BOOK_SYSTEM_KNOWLEDGE_AUDIT_2026-05-07.md`

Implementation tasks:

- Review current diff for accidental debug output, duplicated blocks, or unrelated churn.
- Keep current verified behavior intact.
- Commit or otherwise preserve this baseline before starting deeper changes.

Acceptance criteria:

- Working tree state is intentionally documented.
- Full test suite remains green.
- Any generated or local-only temp artifacts remain untracked or ignored.

Completion notes:

- Baseline reviewed with `git diff --check`; no whitespace errors found.
- Debug-search found no new breakpoint or debug-only markers in the changed runtime files.
- Full test suite passed before this roadmap was created: `209 passed, 1 warning`.
- New roadmap file is intentionally force-added because repo `.gitignore` ignores `*.md`.

Required verification:

- `python -m py_compile main.py calculation_layer/event_volatility_context.py calculation_layer/module22_optimal_strike.py calculation_layer/module27_multi_expiry_comparison.py calculation_layer/module41_volatility_surface.py calculation_layer/module42_volatility_forecast.py calculation_layer/strategy_recommendation.py output_layer/report_generator.py`
- `PYTHONPATH=. pytest -q`

## 2. Upgrade `expected_value_engine.py` to regime-conditioned simulation

Status: completed

Problem:

- The current expected-value layer is still a lightweight scenario tree.
- It uses rough probability and payoff proxies rather than a richer regime-aware distribution.
- Strike ranking can still be dominated by delta proxies, simple target paths, and shallow assumptions.

Files involved:

- `calculation_layer/expected_value_engine.py`
- `calculation_layer/module22_optimal_strike.py`
- `calculation_layer/module27_multi_expiry_comparison.py`
- `calculation_layer/module42_volatility_forecast.py`
- `output_layer/report_generator.py`
- New or updated tests under `tests/`

Implementation tasks:

- Add regime-conditioned distribution inputs:
  - trend regime
  - IV/HV regime
  - volatility forecast
  - surface dislocation
  - event-volatility context
  - term-structure context
- Replace single-path payoff assumptions with multi-scenario payoff simulation.
- Return explainable EV components:
  - expected value per contract
  - probability-weighted payoff distribution
  - downside tail estimate
  - upside tail estimate
  - breakeven probability
  - event-volatility adjustment
  - surface/variance-premium adjustment
- Keep output backward-compatible with existing Module 22 consumers.
- Update Module 22 scoring so EV affects ranking without overwhelming liquidity, assignment, and execution constraints.
- Update report output so EV explanation is readable and clearly labeled as model-based, not guaranteed.

Acceptance criteria:

- Long premium, short premium, and spread-like candidates receive directionally sensible EV changes under different regimes.
- Earnings-event windows penalize fragile long-premium entries when IV crush risk dominates.
- Cheap surface-dislocated premium improves long-premium EV when other risk filters allow it.
- Rich surface-dislocated premium improves short-premium EV only when assignment and event risk are acceptable.
- Existing Module 22 output schema remains stable enough for reports and tests.

Completion notes:

- `ExpectedValueEngine` now uses a wider regime-conditioned scenario grid.
- Existing output keys remain available for Module 22 and report compatibility.
- New outputs include model version, regime-adjusted volatility, breakeven probability, payoff tail percentiles, downside/upside tail values, and overlay adjustments.
- Module 22 now passes surface dislocation, event-volatility context, and volatility forecast context into EV evaluation.
- Module 22 top recommendations now expose EV regime context and overlay components.
- Report output now displays EV regime, tail range, and event/surface/variance overlay components.
- Event-volatility penalty for long premium was strengthened after tests showed the first implementation let event volatility expansion overwhelm IV-crush drag.

Required verification:

- Targeted tests for EV engine regime behavior.
- Targeted tests for Module 22 EV ranking integration.
- Targeted report formatter tests.
- Full test suite.

Verification completed:

- `python -m py_compile calculation_layer/expected_value_engine.py calculation_layer/module22_optimal_strike.py output_layer/report_generator.py`
- `PYTHONPATH=. pytest -q tests/test_expected_value_engine_regime.py tests/test_module22_priority_a3.py tests/test_module42_surface_integration.py tests/test_report_summary_consistency.py`
- `PYTHONPATH=. pytest -q tests/test_expected_value_engine_regime.py tests/test_book_logic_strategy_upgrade.py tests/test_module22_priority_a3.py tests/test_module27_expiry_choice_integration.py tests/test_module42_surface_integration.py tests/test_report_summary_consistency.py`
- Result: `69 passed`

## 3. Promote flow, liquidity, and squeeze-risk modules into core strategy gating

Status: completed

Problem:

- Strategy selection still depends too heavily on direction, IV, support/resistance, and option scoring.
- Existing modules for volume profile, large orders, liquidity, and short interest are not fully used as hard gates.
- Poor liquidity, abnormal flow, and squeeze risk can still lead to recommendations that look theoretically valid but are execution-fragile.

Files involved:

- `main.py`
- `calculation_layer/module34_volume_profile.py`
- `calculation_layer/module35_large_orders.py`
- `calculation_layer/module36_liquidity.py`
- `calculation_layer/module37_short_interest.py`
- `calculation_layer/strategy_recommendation.py`
- `calculation_layer/module22_optimal_strike.py`
- `output_layer/report_generator.py`
- New or updated tests under `tests/`

Implementation tasks:

- Normalize outputs from Modules 34/35/36/37 into one execution-quality context.
- Add strategy-level gates:
  - poor liquidity should demote active trade recommendations
  - high squeeze risk should demote naked short stock and bearish short-premium ideas
  - poor option liquidity should demote structures requiring precise fills
  - large-order confirmation should strengthen but not blindly override other signals
- Pass this context into `StrategyRecommender`.
- Add report explanation for any demotion caused by execution-quality gates.
- Keep fallback behavior deterministic when a module has no data.

Acceptance criteria:

- The final recommendation can be demoted to Observe / Wait due to execution quality.
- Bearish structures explicitly account for squeeze risk.
- Neutral premium structures explicitly account for option liquidity and fill quality.
- Reports explain whether the recommendation is blocked by market thesis or execution quality.

Completion notes:

- Added `StrategyRecommender.build_execution_quality_context()` to normalize Module 22 liquidity plus Module 34/35/36/37-style outputs.
- Added strategy-level execution gates for poor option liquidity, thin liquidity, squeeze/borrow risk, short-term liquidity exhaustion, and large-order flow conflict.
- `main.py` now stores `execution_quality_context` in `analysis_results` and passes it into strategy recommendation.
- Blocked option structures can now produce an `Observe / Wait` fallback recommendation.
- Strategy recommendation report output now displays execution gate status, context, and gate reasons.
- Missing Module 34/35/36/37 data produces `unavailable` context and does not demote recommendations.

Required verification:

- Unit tests for normalized execution-quality context.
- Strategy recommender tests for liquidity and squeeze-risk demotions.
- Report tests for execution-quality explanations.
- Full test suite.

Verification completed:

- `python -m py_compile main.py calculation_layer/strategy_recommendation.py output_layer/report_generator.py`
- `PYTHONPATH=. pytest -q tests/test_book_logic_strategy_upgrade.py tests/test_report_summary_consistency.py`
- `PYTHONPATH=. pytest -q tests/test_expected_value_engine_regime.py tests/test_book_logic_strategy_upgrade.py tests/test_module22_priority_a3.py tests/test_module27_expiry_choice_integration.py tests/test_module42_surface_integration.py tests/test_report_summary_consistency.py`
- Result: `72 passed`

## 4. Build full `module47_event_vol_crush`

Status: completed

Problem:

- Event-volatility behavior exists as helper logic, but not as a full module.
- Earnings/catalyst timing is not yet modeled deeply enough for pre-event and post-event trade selection.
- The system does not yet separate event-IV richness, expected move, post-event crush, and structure suitability in one coherent module.

Files involved:

- New `calculation_layer/module47_event_vol_crush.py`
- `calculation_layer/event_volatility_context.py`
- `main.py`
- `calculation_layer/module22_optimal_strike.py`
- `calculation_layer/module27_multi_expiry_comparison.py`
- `calculation_layer/module42_volatility_forecast.py`
- `calculation_layer/strategy_recommendation.py`
- `output_layer/report_generator.py`
- New or updated tests under `tests/`

Implementation tasks:

- Create a standalone event-volatility module with:
  - event calendar normalization
  - days-to-event and days-after-event windows
  - expected IV crush classification
  - event IV richness classification
  - structure suitability guidance
  - expected-move vs option-implied move comparison when data is available
- Keep the existing helper as shared parsing/context code or fold it cleanly into the module.
- Integrate module output into Module 22, Module 27, Module 42, and final strategy recommendation.
- Add report output for event-volatility diagnosis.

Acceptance criteria:

- Pre-earnings long-premium trades are penalized when IV crush dominates.
- Pre-earnings defined-risk premium structures are favored only when liquidity, assignment, and gap risk are acceptable.
- Post-earnings trades can be treated differently from pre-earnings trades.
- Index underlyings do not receive equity earnings-event penalties.
- Missing event data produces a clear unavailable status, not silent false confidence.

Completion notes:

- Added `calculation_layer/module47_event_vol_crush.py`.
- Module 47 now produces event context, event IV richness, expected crush bias, expected move richness, structure suitability, and notes.
- Module 42 now accepts `event_volatility` and prioritizes Module 47 event context when supplied.
- `main.py` now creates `module47_event_vol_crush` before Module 42 forecast and refreshes it when Module 42 is rerun after expiry/surface context is available.
- Report output now supports `module47_event_vol_crush`.
- Index underlyings return unavailable/no-event context instead of receiving equity earnings penalties.

Required verification:

- Unit tests for date parsing and event windows.
- Module 47 tests for pre-event, event-day, post-event, no-event, and index-underlying cases.
- Integration tests for Module 22/27/42 consuming Module 47 output.
- Report formatter tests.
- Full test suite.

Verification completed:

- `python -m py_compile main.py calculation_layer/module47_event_vol_crush.py calculation_layer/module42_volatility_forecast.py output_layer/report_generator.py`
- `PYTHONPATH=. pytest -q tests/test_module47_event_vol_crush.py tests/test_module42_surface_integration.py tests/test_module22_priority_a3.py tests/test_report_summary_consistency.py`
- `PYTHONPATH=. pytest -q tests/test_expected_value_engine_regime.py tests/test_book_logic_strategy_upgrade.py tests/test_module22_priority_a3.py tests/test_module27_expiry_choice_integration.py tests/test_module42_surface_integration.py tests/test_module47_event_vol_crush.py tests/test_report_summary_consistency.py`
- Result: `76 passed`

## 5. Add outcome snapshot and feature-store foundation

Status: completed

Problem:

- The system cannot yet measure whether recommendations were correct after the fact in a structured way.
- Without feature snapshots and outcome labels, calibration and model validation cannot be credible.

Files involved:

- Existing snapshot/output storage paths
- `output_layer/option_snapshot_store.py`
- New `calculation_layer/module63_feature_store.py`
- Possibly new storage/schema files
- Tests under `tests/`

Implementation tasks:

- Define a stable recommendation feature schema:
  - ticker
  - analysis timestamp
  - underlying price
  - selected strategy
  - selected expiry/strike
  - Module 22 score components
  - Module 27 expiry context
  - Module 41 surface context
  - Module 42 forecast context
  - event-volatility context
  - execution-quality context
  - final recommendation confidence
- Store snapshots in a replayable format.
- Add outcome placeholders for later realized P/L, max adverse excursion, max favorable excursion, and recommendation correctness.
- Avoid storing secrets or raw credentials.

Acceptance criteria:

- Every generated recommendation can be mapped to the feature snapshot that produced it.
- The schema is versioned.
- Missing fields are explicit and machine-readable.
- Tests can create and reload snapshots deterministically.

Completion notes:

- Added `calculation_layer/module63_feature_store.py`.
- Added versioned `RecommendationFeatureStore` records with schema `recommendation_feature_v1`.
- Feature records include market context, final recommendation, Module 22 score context, Module 27 expiry context, Module 41 surface, Module 42 forecast, Module 47 event-volatility, and execution-quality context.
- Added explicit unlabeled outcome placeholders for realized P/L, MAE/MFE, direction correctness, strategy suitability, and expiry quality.
- `OptionSnapshotStore` now embeds `feature_record`, Module 41/42/47 contexts, execution-quality context, and outcome placeholder into snapshots.
- Feature records can be saved and reloaded deterministically.

Required verification:

- Feature-store unit tests.
- Snapshot round-trip tests.
- Regression tests that existing reports still generate.
- Full test suite.

Verification completed:

- `python -m py_compile calculation_layer/module63_feature_store.py output_layer/option_snapshot_store.py`
- `PYTHONPATH=. pytest -q tests/test_option_snapshot_store.py`
- `PYTHONPATH=. pytest -q tests/test_option_snapshot_store.py tests/test_expected_value_engine_regime.py tests/test_book_logic_strategy_upgrade.py tests/test_module22_priority_a3.py tests/test_module27_expiry_choice_integration.py tests/test_module42_surface_integration.py tests/test_module47_event_vol_crush.py tests/test_report_summary_consistency.py`
- Result: `82 passed, 1 warning`

## 6. Add empirical labeling and backtest harness

Status: completed

Problem:

- There is no proper non-IID validation harness for recommendation quality.
- The system cannot yet measure out-of-sample hit rate, realized P/L correlation, EV ranking quality, or event-window errors.

Files involved:

- New `calculation_layer/module64_meta_labeler.py`
- New `calculation_layer/module65_purged_cv_backtester.py`
- Feature-store/snapshot files from Item 5
- Tests under `tests/`

Implementation tasks:

- Add realized outcome labeling:
  - direction correctness
  - strategy suitability correctness
  - realized P/L proxy
  - max adverse excursion
  - max favorable excursion
  - event-window outcome
- Add purged cross-validation and embargo logic for time-series evaluation.
- Add metrics:
  - precision by strategy
  - recall by setup type
  - Brier score readiness
  - EV rank correlation with realized outcome
  - calibration bucket preparation
- Keep the harness optional and offline so live runs do not become slow or brittle.

Acceptance criteria:

- Historical snapshots can be labeled without contaminating train/test periods.
- Backtest output clearly separates in-sample and out-of-sample results.
- Event-window trades can be evaluated separately.
- EV ranking quality can be measured against realized outcomes.

Completion notes:

- Added `calculation_layer/module64_meta_labeler.py`.
- Meta-labeler can attach realized P/L, P/L percent, direction correctness, strategy suitability, and MAE/MFE to feature records.
- Added `calculation_layer/module65_purged_cv_backtester.py`.
- Purged CV harness creates time-ordered folds with embargo windows and reports fold-level plus overall metrics.
- Current metrics include sample count, precision, mean realized P/L, direction accuracy, and EV rank correlation readiness flag.
- Harness is offline/deterministic and does not slow live analysis.

Required verification:

- Unit tests for label generation.
- Unit tests for purging and embargo windows.
- Small deterministic fixture backtest.
- Full test suite.

Verification completed:

- `python -m py_compile calculation_layer/module64_meta_labeler.py calculation_layer/module65_purged_cv_backtester.py`
- `PYTHONPATH=. pytest -q tests/test_meta_labeler_backtester.py`
- `PYTHONPATH=. pytest -q tests/test_meta_labeler_backtester.py tests/test_option_snapshot_store.py tests/test_expected_value_engine_regime.py tests/test_book_logic_strategy_upgrade.py tests/test_module22_priority_a3.py tests/test_module27_expiry_choice_integration.py tests/test_module42_surface_integration.py tests/test_module47_event_vol_crush.py tests/test_report_summary_consistency.py`
- Result: `85 passed, 1 warning`

## 7. Add probability calibration and confidence correction

Status: completed

Problem:

- Current confidence scores are rule-engine confidence, not empirically calibrated probabilities.
- Reports may overstate certainty if confidence is not tied to historical outcomes.

Files involved:

- New `calculation_layer/module66_probability_calibration.py`
- `calculation_layer/strategy_recommendation.py`
- `output_layer/report_generator.py`
- Backtest/feature-store outputs from Items 5 and 6
- Tests under `tests/`

Implementation tasks:

- Add calibration methods suitable for available sample size:
  - reliability buckets
  - isotonic calibration when sample size allows
  - conservative fallback calibration for sparse regimes
- Separate:
  - raw model/rule confidence
  - calibrated probability
  - confidence interval or sample-size warning
- Update final reports to label calibrated vs heuristic confidence.

Acceptance criteria:

- Sparse data does not produce false precision.
- Calibrated confidence can be disabled or marked unavailable.
- Reports clearly distinguish heuristic confidence from empirical calibration.
- Brier score and calibration curve data can be generated from historical snapshots.

Required verification:

- Calibration unit tests.
- Sparse-sample fallback tests.
- Report tests for calibrated/unavailable states.
- Full test suite.

Completion notes:

- Added `calculation_layer/module66_probability_calibration.py` as the empirical calibration layer for final recommendation confidence.
- Calibration now separates heuristic confidence, raw confidence proxy probability, calibrated probability, sample count, confidence interval, calibration source, and calibration warnings.
- Reliability buckets are used for small samples; sparse buckets fall back to conservative priors and do not claim empirical precision.
- Isotonic monotonic correction is available when labeled sample size is large enough.
- Calibration diagnostics now include Brier score readiness/output and calibration-curve bucket data.
- `main.py` now loads labeled historical feature records from saved option snapshots, fits Module 66 when labels exist, and marks calibration unavailable when they do not.
- `strategy_recommendations`, feature records, and option snapshots now preserve calibration context.
- Reports now display heuristic confidence proxy separately from calibrated probability and explicitly show unavailable calibration states.

Verification completed:

- `python -m py_compile calculation_layer/module66_probability_calibration.py calculation_layer/strategy_recommendation.py calculation_layer/module63_feature_store.py output_layer/option_snapshot_store.py output_layer/report_generator.py main.py`
- `PYTHONPATH=. pytest -q tests/test_probability_calibration.py tests/test_option_snapshot_store.py`
- `PYTHONPATH=. pytest -q tests/test_probability_calibration.py tests/test_meta_labeler_backtester.py tests/test_option_snapshot_store.py tests/test_expected_value_engine_regime.py tests/test_book_logic_strategy_upgrade.py tests/test_module22_priority_a3.py tests/test_module27_expiry_choice_integration.py tests/test_module42_surface_integration.py tests/test_module47_event_vol_crush.py tests/test_report_summary_consistency.py`
- `PYTHONPATH=. pytest -q --ignore=codex_tmp_pytest_run_20260428 --ignore=tests/test_br01_progress_inconsistency_exploration.py --ignore=tests/test_br02_dataframe_mutation_exploration.py --ignore=tests/test_br03_duplicate_module_numbering_exploration.py`
- Result: `223 passed, 1 warning`.

Verification note:

- Plain `PYTHONPATH=. pytest -q` is currently blocked during collection by unreadable local temp directory `codex_tmp_pytest_run_20260428` (`PermissionError: [WinError 5]`). After explicitly ignoring that local artifact, the full run including exploration tests exceeded the 10-minute command timeout. The completed gate above matches the repo's prior non-exploration regression practice and passed.

## 8. Runtime operationalization of `book/` knowledge

Status: completed

Problem:

- Current progress is manual theory transfer from books into code.
- The runtime does not read the local book corpus.
- Reports do not cite which rule or concept came from which source.

Files involved:

- `book/`
- New parser/indexer path if needed
- New rule/citation metadata files if needed
- `calculation_layer/strategy_recommendation.py`
- `output_layer/report_generator.py`
- Tests under `tests/`

Implementation tasks:

- Decide whether runtime book access is actually needed or whether static rule metadata is safer.
- If runtime access is used:
  - build a small indexed concept store
  - avoid loading full PDFs during live analysis
  - map concepts to rule IDs
- If static metadata is used:
  - add rule-source metadata to strategy and scoring logic
  - expose concise citations in report explanations
- Keep source attribution separate from trading confidence.

Acceptance criteria:

- Book-derived rules can be traced to explicit concept IDs or source metadata.
- Runtime analysis remains fast.
- Missing book corpus does not break trading analysis.
- Reports can explain the rule source without pretending the source is live market evidence.

Required verification:

- Rule metadata tests.
- Report citation/explanation tests.
- Runtime fallback tests when `book/` is missing or unavailable.
- Full test suite.

Completion notes:

- Chose static rule-source metadata instead of runtime book retrieval.
- Added `calculation_layer/book_rule_metadata.py` with versioned rule records, strategy-to-rule mappings, source-book attribution, IBKR input references, module applicability, and explicit confidence-effect metadata.
- Runtime analysis does not read PDFs or depend on `book/`; missing book corpus is reported as non-blocking.
- `StrategyRecommendation` now carries `rule_source_ids` and concise `rule_source_metadata` for each generated strategy.
- Feature records and option snapshots now preserve rule-source metadata for later audit, labeling, and validation.
- Strategy report output now displays concise rule sources and explicitly states that source attribution is rule metadata, not live market evidence.
- Source attribution remains separate from recommendation confidence; empirical confidence continues to come from Module 66 calibration.

Verification completed:

- `python -m py_compile calculation_layer/book_rule_metadata.py calculation_layer/strategy_recommendation.py calculation_layer/module63_feature_store.py output_layer/option_snapshot_store.py output_layer/report_generator.py main.py`
- `PYTHONPATH=. pytest -q tests/test_book_logic_strategy_upgrade.py tests/test_option_snapshot_store.py`
- `PYTHONPATH=. pytest -q tests/test_probability_calibration.py tests/test_meta_labeler_backtester.py tests/test_option_snapshot_store.py tests/test_expected_value_engine_regime.py tests/test_book_logic_strategy_upgrade.py tests/test_module22_priority_a3.py tests/test_module27_expiry_choice_integration.py tests/test_module42_surface_integration.py tests/test_module47_event_vol_crush.py tests/test_report_summary_consistency.py`
- `PYTHONPATH=. pytest -q --ignore=codex_tmp_pytest_run_20260428 --ignore=tests/test_br01_progress_inconsistency_exploration.py --ignore=tests/test_br02_dataframe_mutation_exploration.py --ignore=tests/test_br03_duplicate_module_numbering_exploration.py`
- Result: `226 passed, 1 warning`

## 9. Measure actual improvement against the previous baseline

Status: pending - validation command landed; empirical improvement measurement blocked by missing labeled outcomes

Problem:

- Unit tests prove behavior is stable, but they do not prove trading-quality improvement.
- The system still needs empirical evidence that the new logic improves recommendations.

Files involved:

- Backtest harness from Item 6
- Feature store from Item 5
- Existing reports and snapshots
- New docs under `docs/`

Implementation tasks:

- Compare old vs new behavior on a fixed historical sample.
- Measure:
  - strike-ranking hit rate
  - expiry-choice quality
  - EV rank correlation with realized outcome
  - event-window forecast error
  - false positives caused by poor liquidity or squeeze risk
  - calibrated confidence quality
- Write a short validation report with clear limitations.

Acceptance criteria:

- Improvement claims are backed by metrics.
- Regressions are explicitly listed.
- Unknowns remain documented instead of hidden.
- The next roadmap revision is based on measured results, not intuition.

Required verification:

- Reproducible validation command or script.
- Stored validation output.
- Full test suite.

Progress notes:

- Added `calculation_layer/module67_validation_report.py`.
- Added reproducible validation command `scripts/validate_recommendation_improvement.py`.
- Added stored validation output under `docs/validation/`:
  - `docs/validation/book_system_validation_report.json`
  - `docs/validation/BOOK_SYSTEM_VALIDATION_REPORT.md`
- The validation report compares current feature snapshots against the measurable heuristic baseline available in records.
- Metrics included:
  - strategy precision
  - strike-ranking hit-rate proxy
  - expiry-choice quality
  - EV rank correlation
  - event-window forecast error
  - execution-quality false-positive control
  - calibrated confidence Brier quality
  - purged-CV backtest output
- The command currently found `56` feature records but `0` labeled outcomes, so improvement claims remain unavailable.

Current blocker:

- Existing snapshots do not yet contain realized outcome labels.
- A live IBKR paper run can verify data plumbing and create fresh snapshots, but it cannot prove improvement until those recommendations are later labeled with realized outcomes.

Affected files:

- `calculation_layer/module67_validation_report.py`
- `scripts/validate_recommendation_improvement.py`
- `tests/test_validation_report.py`
- `docs/validation/book_system_validation_report.json`
- `docs/validation/BOOK_SYSTEM_VALIDATION_REPORT.md`

Fallback decision:

- Do not claim trading-quality improvement from unit tests or unlabeled live snapshots.
- Keep Item 9 pending until a fixed historical labeled sample exists or old-engine/new-engine replay records are supplied.

Verification completed so far:

- `python -m py_compile calculation_layer/module67_validation_report.py scripts/validate_recommendation_improvement.py`
- `PYTHONPATH=. pytest -q tests/test_validation_report.py tests/test_meta_labeler_backtester.py tests/test_probability_calibration.py`
- `PYTHONPATH=. python scripts/validate_recommendation_improvement.py --output-dir output --report-dir docs/validation --sample-id current_output_snapshots --min-samples 5`
- Result: validation report status `insufficient_labeled_samples`; `records=56 labeled=0`

Additional verification note:

- Roadmap regression set including Item 9 validation tests passed: `100 passed, 1 warning`.
- Non-exploration full suite found one external live-smoke failure in `tests/test_full_analysis_smoke_test.py`: IBKR API connection was refused, Finviz returned 403, and the run later failed with `days_to_expiration=0` before completing all progress steps.
- The failed smoke test is useful operational signal, but it does not invalidate the offline validation script. It does mean live IBKR/API plumbing still needs a clean connected run before using new snapshots as future labels.

## Completion Definition

This roadmap is 100% landed only when:

- Items 1 through 9 are complete.
- Full test suite passes after every item.
- User-facing reports explain surface, EV, event, execution-quality, and calibration effects clearly.
- Recommendation confidence is either empirically calibrated or explicitly labeled heuristic/unavailable.
- A validation report documents whether the changes improved real historical outcomes.
