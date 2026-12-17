# G-22 test-suite trust batch

G-22 changes only the test suite and pytest configuration. No product source changed. Validation was offline. The Paper integration smoke was not enabled, so it was reported skipped and did not connect to IBKR.

The American-versus-European check is now an assertion-based test backed by the independent reference formula. Mutation checks confirm that perturbing the production American or European pricer causes benchmark failures. The test suite also checks explicit percent-IV conversion through pricing and preservation of a preferred non-ATM strike.

The Paper smoke contract is extracted into a deterministic result validator, which fails on missing or skipped Module 27 expiry analysis and on empty/malformed result collections. The G-04 source scan is limited to production source, tests, artifacts, and vendored environments are excluded, and module-file discovery is repository-root-relative. Pytest collection is rooted at `tests/`. A former current-working-directory-relative test file path now uses `tmp_path`.

Added a shared synthetic Paper account fixture. The report-provenance test verifies the account is redacted as required by G-18.

Existing web API tests exercise the actual FastAPI app, while G-13 tests verify disabled-by-default startup. Repository search found no test importing a nonexistent web-renderer API and no color-hard-coded renderer test. The spec's corresponding obsolete examples are absent from this branch, so no replacement renderer/test was added.

Evidence command

    python -m pytest tests/test_american_vs_european.py tests/test_american_option_pricer.py tests/test_model_benchmarks.py tests/test_option_entry_price_policy.py tests/test_module22_priority_a3.py tests/test_pipeline_option_diagnostics.py tests/test_g04_order_safety.py tests/test_g22_suite_trust.py tests/test_full_analysis_smoke_test.py tests/test_g09_meta_labeling.py tests/test_report_review_reference.py tests/test_g13_web_killswitch.py tests/test_web_review_api.py -q --tb=short
    python -m py_compile tests/test_american_vs_european.py tests/test_full_analysis_smoke_test.py tests/test_g04_order_safety.py tests/test_g22_suite_trust.py tests/conftest.py
    git diff --check

Result: 155 passed, 0 failed, 1 skipped, 6 third-party deprecation warnings. The skip is the explicit opt-in Paper Gateway smoke.
