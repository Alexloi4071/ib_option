# Option Trading System Change Audit and Rollout Plan

Date: 2026-04-29
Branch: main
Status: Repo-local rollout landed on 2026-05-05; the hard live no-rank validation case was captured, the follow-up live rerun bug was fixed, and the historical 5-commit split plan is now audit history only. External NVIDIA key rotation remains an operational follow-up outside repo code.

## 1. Purpose

This document records the current large change set, why it exists, what has already been verified, and how to land it in controlled steps.

## 0. 2026-05-05 Closure Update

This file still contains the original rollout plan and audit trail, but the repo-local landing state changed materially on 2026-05-05.

Closure facts:

- The previously missing hard live paper case for `Module 22 insufficient coverage` was captured formally with `GPRO 2027-01-15 --paper`.
- The formal report confirmed `execution_mode = unavailable` and `ranking_ready = false`.
- The live rerun exposed a real paper-path crash when `stock_info['dividend_rate']` was `None`; that bug was fixed locally and covered with a regression test.
- The full non-exploration pytest gate was re-run after that follow-up fix and passed on 2026-05-05: `187 passed, 1 warning`.
- The current tree no longer hard-codes the NVIDIA key, but git history confirms an older key existed in source history.
- The current local `.env` still uses that same older NVIDIA key, so rotation or revocation is still an external operational requirement.

Interpretation for the rest of this file:

- Treat the original 5-commit split plan below as historical audit context, not as the active landing requirement.
- Treat repo-local engineering rollout work as complete as of 2026-05-05.
- Treat key rotation as an external account-management task, not a repo code blocker.

The current work is not primarily a speed optimization. The main goals are:

- Improve correctness of option analysis outputs.
- Prevent reports from showing false precision when data is missing or degraded.
- Add explicit option-chain coverage diagnostics before using strike rankings.
- Preserve option snapshots and strike-surface context across reports.
- Add assignment / early exercise risk handling for short American option legs.
- Make final trade plans and report summaries consistent with module outputs.
- Remove source-code secrets and move API keys into `.env`.
- Prepare the repository for clean commits and repeatable tests.

Any speed improvement is incidental. The main performance-related benefit is reduced confusion and fewer repeated live reruns caused by bad or incomplete diagnostics.

## 2. Environment Setup

### 2.1 Required `.env` Keys

The local `.env` is ignored by Git and should hold private keys.

Required or useful keys:

```env
FRED_API_KEY=
FINNHUB_API_KEY=
RAPIDAPI_KEY=
ALPHA_VANTAGE_API_KEY=
MASSIVE_API_KEY=
NVIDIA_API_KEY=
SUPABASE_KEY=
SUPABASE_DB_PASSWORD=
WOLFRAM_APP_ID=
```

IBKR defaults now assume `IB Gateway` ports:

```env
IBKR_PORT_PAPER=4002
IBKR_PORT_LIVE=4001
```

If using TWS instead of IB Gateway, override them in `.env` to `7497` / `7496`.

NVIDIA AI report analysis now reads only from:

```env
NVIDIA_API_KEY=your_key_here
```

Do not hard-code this key in Python files.

After adding or changing the key, restart the app or Web UI because `config/settings.py` loads `.env` at process startup.

### 2.2 Current NVIDIA Behavior

Previous behavior:

- A NVIDIA API key existed as a source-code fallback.
- This made AI report generation work even if `.env` was missing the key.
- It also meant the key could leak through Git history or be used by other deployments unintentionally.

Current behavior:

- `config/settings.py` defaults `NVIDIA_API_KEY` to an empty string.
- `services/ai_analysis_service.py` refuses to create an AI client without a configured key.
- `web_ui/web_app.py` no longer crashes on startup if the key is missing.
- If the user requests an AI report without the key, Web UI returns HTTP 503 with a clear configuration message.

Acceptance:

- Add `NVIDIA_API_KEY=` to `.env`.
- Restart Web UI.
- AI report endpoint should use the configured key.

Local 2026-05-04 status:

- Local `.env` has a configured `NVIDIA_API_KEY`.
- The Web UI AI report path was smoke-tested and returned HTTP 200.

## 3. Cleanup Completed

Removed local accidental files:

- `0.125.0\``
- `OI`
- `SVIX\``
- `snapshot`
- `test_curl_cffi.py`
- `test_finviz.py`

Restored as intentional snapshot:

- `help.txt`

Ignored local-only or generated content:

- `book/`
- `.tmp_pytest/`
- `.tmp_pytest_run/`
- `codex_pytest_tmp/`
- `.pytest_codex_tmp/`
- `codex_tmp_pytest_run_*/`

Note: Some pytest scratch directories are still locked by Windows ACL. They are now ignored by Git. If manual cleanup is needed, use an elevated Windows shell and remove only those scratch directories inside the repo.

## 4. Verified Baseline

Latest verified commands re-run on 2026-05-04:

```powershell
$env:PYTHONPATH='.'; pytest -q tests\test_final_trade_plan.py tests\test_report_summary_consistency.py tests\test_module31_advanced_metrics.py tests\test_strike_selection_report.py
$env:PYTHONPATH='.'; pytest -q tests `
  --ignore=tests/test_br01_progress_inconsistency_exploration.py `
  --ignore=tests/test_br02_dataframe_mutation_exploration.py `
  --ignore=tests/test_br03_duplicate_module_numbering_exploration.py
```

Results:

```text
49 passed
186 passed, 1 warning
```

Known warning:

- Third-party `eventkit` deprecation warning: no current event loop.

Other verification:

```powershell
git diff --check
python -m py_compile main.py output_layer\report_generator.py calculation_layer\module31_advanced_metrics.py
python -m py_compile config\settings.py services\ai_analysis_service.py web_ui\web_app.py
```

Status:

- `git diff --check` passes.
- Compile checks passed for the core report / rollout files and the AI configuration path.
- Targeted report-consistency suite passed (`49 passed`).
- Full non-exploration pytest suite passed (`186 passed, 1 warning`).
- Repo grep-based secret check no longer finds the NVIDIA hard-coded key.
- Web UI AI report path smoke test returned HTTP 200 with a configured `NVIDIA_API_KEY`.

## 5. Do Not Treat Exploration Tests As Release Gates

These files are intentionally exploratory and are not part of the current release gate:

- `tests/test_br01_progress_inconsistency_exploration.py`
- `tests/test_br02_dataframe_mutation_exploration.py`
- `tests/test_br03_duplicate_module_numbering_exploration.py`

They contain comments that say they are designed to fail on unfixed historical code. Run them only when actively investigating those historical bug reports.

## 6. Major Change Areas

### 6.1 Repo Hygiene and Configuration

Files:

- `.gitignore`
- `.env.example`
- `config/settings.py`
- `services/ai_analysis_service.py`
- `web_ui/web_app.py`
- `pytest.ini`
- `requirements.txt`
- `requirements-dev.txt`
- `help.txt`
- `tests/test_cli_help_output.py`

Purpose:

- Remove hard-coded NVIDIA key.
- Make `.env` the single source for private keys.
- Avoid noisy Git status from local books and pytest scratch directories.
- Keep CLI help snapshot clean and UTF-8 readable.
- Make test collection ignore scratch directories.

Current status:

- Code implemented.
- Local `.env` now has a configured `NVIDIA_API_KEY`.
- `.env.example` is aligned with IB Gateway defaults (`4002` / `4001`) used by code, tests, and help output.
- Web UI AI report path was smoke-tested on 2026-05-04 and returned HTTP 200.
- Tests pass.

Remaining:

- Fresh environments still need their own `NVIDIA_API_KEY` in `.env`.
- Git history confirms the old NVIDIA key was committed in source history, and the local `.env` still uses it. Rotate or revoke it outside the repo before treating that key as safe.

### 6.2 Provider Degradation and Data Resilience

Files:

- `data_layer/data_fetcher.py`
- `data_layer/data_policy.py`
- `data_layer/finviz_scraper.py`
- `data_layer/ibkr_client.py`
- `data_layer/session_utils.py`
- `controllers/analysis_controller.py`
- related tests:
  - `tests/test_provider_degradation_governance.py`
  - `tests/test_yfinance_resilience.py`
  - `tests/test_ibkr_connection_target.py`
  - `tests/test_ibkr_helpers.py`
  - `tests/test_ibkr_option_model_mapping.py`
  - `tests/test_ibkr_stock_full_data_mapping.py`
  - `tests/test_dividend_aware_iv.py`

Purpose:

- Make provider failures visible instead of silently converting missing values into fake usable data.
- Improve IBKR connection target handling.
- Improve option model / stock data mapping from IBKR.
- Normalize and preserve dividend-aware IV inputs.
- Better fallback governance when Finnhub, yfinance, IBKR, or other providers degrade.

Current status:

- Unit and integration-style tests pass.
- Live paper validation completed against IB Gateway paper on `127.0.0.1:4002`.
- Smoke reruns completed for `QQQ` (ETF), `META` (liquid equity), and `VZ` (lower-liquidity equity).
- Provider status sections rendered correctly, with IBKR as the primary execution source and Finnhub / yfinance fallback usage shown explicitly where applicable.

Remaining:

- Confirm current Finnhub entitlement. Recent logs showed Finnhub `stock_candles` returning HTTP 403, so the system should continue to rely on fallback sources for candles unless entitlement is upgraded.

Acceptance:

- Offline tests pass.
- Live run produces a report with explicit provider status and no fake zero-based metrics.

### 6.3 Pipeline Diagnostics, Snapshots, and Strike Surface

Files:

- `calculation_layer/pipeline_option_diagnostics.py`
- `output_layer/option_snapshot_store.py`
- `output_layer/strike_surface_analyzer.py`
- `scripts/strike_surface_audit.py`
- `main.py`
- `output_layer/report_generator.py`
- related tests:
  - `tests/test_pipeline_option_diagnostics.py`
  - `tests/test_pipeline_audit_fixes.py`
  - `tests/test_option_snapshot_store.py`
  - `tests/test_strike_surface_analyzer.py`
  - `tests/test_strike_selection_report.py`

Purpose:

- Assess whether option chains are usable, quote-only, frozen, or unavailable.
- Save option snapshots in report output.
- Compare strike surface against previous reports.
- Add diagnostics for bid/ask coverage, market price coverage, ATM executability, and ranking readiness.

Current status:

- Tests pass.
- Live reruns saved option snapshots and rendered Module 35 / Module 36 in `QQQ`, `VZ`, and `META`.
- Same-expiration snapshot diffs were validated through previous-snapshot comparisons in the generated reports.
- The previously missing hard `ranking blocked due to insufficient coverage` case was captured formally on 2026-05-05 with `GPRO 2027-01-15 --paper`.

Remaining:

- Confirm output retention policy so snapshot folders do not grow without limit.

Acceptance:

- Report includes option-chain execution mode.
- Snapshot JSON is written.
- Strike surface diagnostics render in text and JSON report.

### 6.4 Strategy Ranking, Assignment Risk, and Book Logic

Files:

- `calculation_layer/module22_optimal_strike.py`
- `calculation_layer/module25_volatility_smile.py`
- `calculation_layer/module26_long_option_analysis.py`
- `calculation_layer/module29_short_option_analysis.py`
- `calculation_layer/module32_complex_strategies.py`
- `calculation_layer/strategy_recommendation.py`
- `output_layer/report_generator.py`
- related tests:
  - `tests/test_assignment_risk_priority_a1.py`
  - `tests/test_book_logic_strategy_upgrade.py`
  - `tests/test_final_trade_plan.py`
  - `tests/test_module22_priority_a3.py`
  - `tests/test_module25_volatility_smile.py`
  - `tests/test_us_option_governance.py`

Purpose:

- Add Priority A1 assignment / early exercise risk fields.
- Add Priority A2 structure comparison: Buy Stock vs Long Call vs Short Put.
- Add Priority A3 strike-ranking context:
  - `moneyness_bucket`
  - `delta_band_fit`
  - `expected_move_fit`
  - `skew_context`
  - `assignment_penalty`
  - `event_risk_penalty`
- Prevent volatility-smile logging from failing when degraded result has `atm_iv=None`.
- Make final trade plan carry assignment risk and strategy structure evidence.

Current status:

- Tests pass.
- Known fix applied: volatility smile insufficient-data result is preserved instead of swallowed by a formatting error.
- Report summary / strike-selection consistency fix is live-validated.
- Final trade plan aligns with the summary strategy payload.
- Strike selection now uses the summary-resolved final strategy instead of raw `strategy_recommendations[0]`.
- The report now labels `strategy source` and `strike source`.
- Raw engine output is preserved for auditability and is marked `(raw engine output)` when arbitration overrides it.
- Assignment-risk and penalty fields render in live reports for short-structure comparisons.

Remaining:

- Review whether assignment penalty weights are conservative enough for live trading.
- Validate a real ex-dividend short-call case if deeper calibration is needed.

Acceptance:

- Short American legs display assignment risk.
- Report explains why the chosen bullish structure is preferred over alternatives.
- Strike selection section displays structure-fit fields.

### 6.5 Volatility, Expiry, Advanced Metrics, and Report Consistency

Files:

- `calculation_layer/module18_historical_volatility.py`
- `calculation_layer/module27_multi_expiry_comparison.py`
- `calculation_layer/module31_advanced_metrics.py`
- `output_layer/json_exporter.py`
- `output_layer/report_generator.py`
- `utils/serialization.py`
- related tests:
  - `tests/test_module18_realized_volatility.py`
  - `tests/test_module27_expiry_choice_integration.py`
  - `tests/test_module31_advanced_metrics.py`
  - `tests/test_report_summary_consistency.py`
  - `tests/test_json_export_stability.py`
  - `tests/test_local_observed_iv_history.py`
  - `tests/test_br02_module27_preservation.py`

Purpose:

- Add realized-volatility estimators beyond close-to-close:
  - close-to-close
  - Parkinson
  - Garman-Klass
  - Rogers-Satchell
  - Yang-Zhang
- Improve module 27 expiry selection with richer volatility and curve context.
- Make module 31 show unavailable or degraded metrics instead of fake zero values.
- Improve final report summary arbitration.
- Stabilize JSON serialization.

Current status:

- Tests pass.
- Live paper validation completed for `QQQ`, `VZ`, and `META`.
- Module 31 now marks `premarket` / `frozen_provisional` runs as `reference-only` and uses `unavailable` instead of fake zero values where data is absent.
- QQQ and VZ reports now show the final summary decision (`Long Call` / `NO_TRADE`) while preserving `Observe / Wait (raw engine output)` as audited raw output.
- Duplicate consistency-pass lines in the decision summary were removed.

Remaining:

- Optional future tightening: in partial-OI cases such as `META`, consider converting some degraded numeric ratios to `unavailable` instead of `0.00`.
- If desired, add one regular-session rerun to contrast with the premarket `reference-only` presentation.

Acceptance:

- Module 18 clearly shows estimator availability.
- Module 27 explains preferred expiry and fallback.
- Module 31 marks unavailable metrics explicitly.
- Report summary aligns with final strategy and execution constraints.

## 7. Files That Need Commit Decisions

### 7.1 Should Commit

Core new files:

- `calculation_layer/pipeline_option_diagnostics.py`
- `calculation_layer/volatility_surface_compat.py`
- `output_layer/option_snapshot_store.py`
- `output_layer/strike_surface_analyzer.py`
- `scripts/strike_surface_audit.py`
- `requirements-dev.txt`
- `help.txt`
- `docs/CHANGE_AUDIT_AND_ROLLOUT_2026-04-29.md`

New tests:

- `tests/test_assignment_risk_priority_a1.py`
- `tests/test_book_logic_strategy_upgrade.py`
- `tests/test_cli_help_output.py`
- `tests/test_final_trade_plan.py`
- `tests/test_ibkr_connection_target.py`
- `tests/test_ibkr_helpers.py`
- `tests/test_ibkr_option_model_mapping.py`
- `tests/test_ibkr_stock_full_data_mapping.py`
- `tests/test_json_export_stability.py`
- `tests/test_local_observed_iv_history.py`
- `tests/test_module14_monitoring_posts.py`
- `tests/test_module18_realized_volatility.py`
- `tests/test_module22_priority_a3.py`
- `tests/test_module25_volatility_smile.py`
- `tests/test_module27_expiry_choice_integration.py`
- `tests/test_module31_advanced_metrics.py`
- `tests/test_option_snapshot_store.py`
- `tests/test_pipeline_audit_fixes.py`
- `tests/test_pipeline_option_diagnostics.py`
- `tests/test_provider_degradation_governance.py`
- `tests/test_strike_selection_report.py`
- `tests/test_strike_surface_analyzer.py`
- `tests/test_us_option_governance.py`
- `tests/test_yfinance_resilience.py`

### 7.2 Optional Helper Script

- `run_batch_resume.ps1`

Current state:

- `run_batch.ps1` is not present in the current repo tree.
- `run_batch_resume.ps1` has been parameterized and no longer hard-codes an expired expiry.
- It now supports `-Expiration`, `-Tickers`, `-Live`, `-DelaySeconds`, and `-PythonExe`.

Recommendation:

- Keep `run_batch_resume.ps1` out of the core five commits unless an in-repo batch helper is explicitly wanted.

### 7.3 Should Not Commit

- `.env`
- `book/`
- pytest scratch directories
- local `output/`, `logs/`, `cache/`

## 8. Recommended Commit Split

### Commit 1: Repo Hygiene and Secret Handling

Suggested message:

```text
chore: clean repo hygiene and externalize AI API key
```

Include:

- `.gitignore`
- `.env.example`
- `config/settings.py`
- `services/ai_analysis_service.py`
- `web_ui/web_app.py`
- `pytest.ini`
- `requirements-dev.txt`
- `help.txt`
- `tests/test_cli_help_output.py`
- this rollout MD

Validation:

```powershell
python -m py_compile config\settings.py services\ai_analysis_service.py web_ui\web_app.py
$env:PYTHONPATH='.'; pytest -q tests\test_cli_help_output.py
```

### Commit 2: Provider and IBKR Resilience

Suggested message:

```text
fix: improve provider degradation and IBKR data mapping
```

Include:

- `data_layer/data_fetcher.py`
- `data_layer/data_policy.py`
- `data_layer/finviz_scraper.py`
- `data_layer/ibkr_client.py`
- `data_layer/session_utils.py`
- `controllers/analysis_controller.py`
- provider / IBKR / yfinance tests

Validation:

```powershell
$env:PYTHONPATH='.'; pytest -q `
  tests\test_provider_degradation_governance.py `
  tests\test_yfinance_resilience.py `
  tests\test_ibkr_connection_target.py `
  tests\test_ibkr_helpers.py `
  tests\test_ibkr_option_model_mapping.py `
  tests\test_ibkr_stock_full_data_mapping.py `
  tests\test_dividend_aware_iv.py
```

### Commit 3: Pipeline Diagnostics and Snapshot Tracking

Suggested message:

```text
feat: add option pipeline diagnostics and snapshot tracking
```

Include:

- `calculation_layer/pipeline_option_diagnostics.py`
- `output_layer/option_snapshot_store.py`
- `output_layer/strike_surface_analyzer.py`
- `scripts/strike_surface_audit.py`
- relevant hunks from `main.py`
- relevant hunks from `output_layer/report_generator.py`
- pipeline / snapshot / strike-surface tests

Validation:

```powershell
$env:PYTHONPATH='.'; pytest -q `
  tests\test_pipeline_option_diagnostics.py `
  tests\test_pipeline_audit_fixes.py `
  tests\test_option_snapshot_store.py `
  tests\test_strike_surface_analyzer.py `
  tests\test_strike_selection_report.py
```

### Commit 4: Strategy Ranking and Assignment Risk

Suggested message:

```text
feat: add assignment risk and structure-aware strike ranking
```

Include:

- `calculation_layer/module22_optimal_strike.py`
- `calculation_layer/module25_volatility_smile.py`
- `calculation_layer/module26_long_option_analysis.py`
- `calculation_layer/module29_short_option_analysis.py`
- `calculation_layer/module32_complex_strategies.py`
- `calculation_layer/strategy_recommendation.py`
- relevant report-generator hunks
- Priority A1/A2/A3 tests

Validation:

```powershell
$env:PYTHONPATH='.'; pytest -q `
  tests\test_assignment_risk_priority_a1.py `
  tests\test_book_logic_strategy_upgrade.py `
  tests\test_final_trade_plan.py `
  tests\test_module22_priority_a3.py `
  tests\test_module25_volatility_smile.py `
  tests\test_us_option_governance.py
```

### Commit 5: Volatility, Expiry, Metrics, and Report Consistency

Suggested message:

```text
feat: enhance volatility estimators and report consistency
```

Include:

- `calculation_layer/module18_historical_volatility.py`
- `calculation_layer/module27_multi_expiry_comparison.py`
- `calculation_layer/module31_advanced_metrics.py`
- `output_layer/json_exporter.py`
- `utils/serialization.py`
- relevant report-generator hunks
- report consistency / module18 / module27 / module31 tests

Validation:

```powershell
$env:PYTHONPATH='.'; pytest -q `
  tests\test_module18_realized_volatility.py `
  tests\test_module27_expiry_choice_integration.py `
  tests\test_module31_advanced_metrics.py `
  tests\test_report_summary_consistency.py `
  tests\test_json_export_stability.py `
  tests\test_local_observed_iv_history.py `
  tests\test_br02_module27_preservation.py
```

## 9. 100% Landing Checklist

### Phase 0: Freeze and Safety

- [x] Remove accidental 0-byte root files.
- [x] Ignore local book corpus and pytest scratch directories.
- [x] Remove hard-coded NVIDIA API key.
- [x] Add `NVIDIA_API_KEY=` placeholder to `.env`.
- [x] Add `NVIDIA_API_KEY` to `.env.example`.
- [x] Add this rollout document.
- [x] Paste real NVIDIA key into local `.env`.
- [ ] Rotate the old NVIDIA key if it was ever committed or shared.

### Phase 1: Offline Test Gate

- [x] `git diff --check` passes.
- [x] Main Python compile checks pass.
- [x] Non-exploration pytest suite passes.
- [x] Re-run the same suite after the 2026-05-05 live-rerun follow-up fix (`187 passed, 1 warning`).

### Phase 2: Commit Preparation

- [x] Decide whether to commit or discard `run_batch.ps1`.
- [x] Decide whether to commit or discard `run_batch_resume.ps1`.
- [x] Retire the original 5-commit split in favor of the consolidated 2026-05-05 packaging already committed locally.

### Phase 3: Live Data Validation

- [x] Start IB Gateway or TWS paper session.
- [x] Confirm port alignment:
  - Paper: `127.0.0.1:4002`
  - Live: `127.0.0.1:4001`
- [x] Run one liquid equity ticker.
- [x] Run one ETF ticker.
- [x] Run one lower-liquidity ticker.
- [x] Confirm provider status section is accurate.
- [x] Confirm Module 22 is not ranking when chain coverage is insufficient.
- [x] Confirm option snapshot is saved.
- [x] Confirm strike surface diagnostics are rendered.
- [x] Confirm final trade plan matches strategy recommendation.

Status after 2026-05-05 closeout:

- Completed with `QQQ`, `VZ`, and `META` using IB Gateway paper `127.0.0.1:4002`.
- Hard no-rank case completed with `GPRO 2027-01-15` using IB Gateway paper `127.0.0.1:4002`.
- Live logs:
  - `codex_live_logs/QQQ_2026-06-18_paper_rerun_fix2.log`
  - `codex_live_logs/VZ_2026-06-18_paper_rerun_fix.log`
  - `codex_live_logs/META_2026-06-18_paper_rerun_fix.log`
  - `codex_live_logs/GPRO_2027-01-15_paper_20260505_rerun.log`
- Generated reports:
  - `output/QQQ/report_QQQ_20260504_173009.txt`
  - `output/VZ/report_VZ_20260504_173233.txt`
  - `output/META/report_META_20260504_173515.txt`
  - `output/GPRO/report_GPRO_20260505_175720.txt`
- This batch validated premarket provisional gating, provider summaries, snapshot persistence, strike-surface diagnostics, and final-summary alignment.
- It now also validates the hard `ranking blocked due to insufficient coverage` live case formally.

Suggested live smoke commands:

```powershell
$env:PYTHONPATH='.'; python main.py --ticker VZ --expiration 2026-06-18 --paper
$env:PYTHONPATH='.'; python main.py --ticker QQQ --expiration 2026-06-18 --paper
$env:PYTHONPATH='.'; python main.py --ticker META --expiration 2026-06-18 --paper
```

### Phase 4: Report Review

- [x] Open latest TXT report.
- [x] Check decision summary.
- [x] Check data source summary.
- [x] Check Module 18 realized-volatility estimators.
- [x] Check Module 22 coverage audit and strike ranking.
- [x] Check Module 27 expiry comparison.
- [x] Check Module 31 degraded or unavailable metrics.
- [x] Check assignment risk for short structures.
- [x] Check AI report endpoint after setting `NVIDIA_API_KEY`.

Status on 2026-05-04:

- Reviewed the latest `QQQ`, `VZ`, and `META` TXT reports.
- Verified Module 18 estimator tables, Module 27 expiry recommendations, Module 31 degraded or reference-only presentation, strike-source labeling, and summary consistency.
- Smoke-tested the Web UI AI report path in-process and received HTTP 200 with a configured `NVIDIA_API_KEY`.

### Phase 5: Release Gate

- [x] Full non-exploration pytest suite passes after the 2026-05-05 follow-up fix.
- [x] `git diff --check` passes.
- [x] Repo grep-based secret check passes.
- [x] No accidental output/log/cache files in `git status`.
- [x] Commit history is understandable after the focused 2026-05-05 closeout commits.
- [x] Live report quality was reviewed locally against the rollout pass conditions.

## 10. Known Risks

### 10.1 Large Cross-Cutting Files

`main.py` and `output_layer/report_generator.py` contain changes for multiple features.

Risk:

- Hard to split perfectly into independent commits.

Mitigation:

- Use `git add -p` when staging.
- If hunk staging becomes too risky, combine Commits 3-5 into one larger feature commit after tests pass.

### 10.2 Finnhub Entitlement

Recent live logs showed Finnhub returning HTTP 403 for candle data.

Risk:

- Live candle path may rely on IBKR or yfinance fallback.

Mitigation:

- Keep provider-degradation status explicit.
- Do not treat Finnhub candle failure as a total pipeline failure unless all fallbacks fail.

### 10.3 NVIDIA Key Configuration

Risk:

- Fresh environments still return HTTP 503 until `NVIDIA_API_KEY` is configured.

Mitigation:

- Local 2026-05-04 status: configured and smoke-tested.
- Add key to `.env` for any fresh environment.
- Restart the app.
- Never hard-code the key in Python files.

### 10.4 Batch Scripts

Only `run_batch_resume.ps1` is currently present, and it has been parameterized.

Risk:

- The ticker list may still become stale over time.
- The helper is convenient for manual smoke runs but is not part of the release gate.

Mitigation:

- Pass `-Expiration` explicitly for each run.
- Keep it outside the core feature commits unless long-term maintenance is intended.

## 11. Current Progress Summary

Overall repo-local landing progress: 100%.

Breakdown:

- Repo hygiene and secret handling: 100% in current tree, with external key rotation still pending
- Offline tests: 100%
- Provider degradation changes: 100% for repo-local rollout scope
- Pipeline diagnostics and snapshots: 100% for repo-local rollout scope
- Strategy ranking and assignment risk: 100% for repo-local rollout scope
- Volatility / expiry / report consistency: 100% for repo-local rollout scope
- Live validation: 100%
- Historical 5-commit split plan: retired
- External operational follow-up: NVIDIA key rotation / revocation

No repo-local code blocker is currently known. The remaining follow-up is operational credential rotation outside the repo.
