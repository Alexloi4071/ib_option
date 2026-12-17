# G-30 Final Acceptance - PASS

Date: 2026-12-18

## Tested scope

The full offline pytest suite was run on final integrated commit `c11b9313ab47ab9d81189b8a80c4fbe2f019e8df`. The raw UTF-8 console capture is preserved in [G-30-final-pytest.log](../output/verify/final-fix-v2/G-30-final-pytest.log).

## Result

**PASS - 1439 passed, 1 skipped, 6 warnings in 325.71s (0:05:25).** The warnings are third-party deprecation warnings from `pytz`, `eventkit`, and FastAPI. The one skipped test is the explicitly opt-in Paper Gateway smoke test. No IBKR Gateway, provider API, browser, web service, or order operation was used.

The prior G-30 run at commit `8847dd931b506de4adb300834edfbd1fa9374a82` reported 50 failures. Its complete output remains in `G-30-pytest.log` as a superseded diagnostic baseline. The final run above was performed after the residual fail-closed contract-identity, historical evaluation-time, report-gate, and regression-fixture corrections. No tests were deleted or skipped to force a pass.

## Acceptance boundaries

- `M-09` remains `web not used - deferred`. No browser or WCAG acceptance was performed.
- The run was offline. It does not prove current IBKR provider data, live/paper connectivity, empirical win-rate calibration, or market execution quality.
- No live or paper order operation was attempted. The suite's order-safety tests remain part of the passing result.

## Related checks

- `compileall` over `data_layer`, `output_layer`, `calculation_layer`, `scripts`, and `tests`: passed.
- `git diff --check`: passed before this evidence update.
- G-01 through G-29 acceptance logs are present and their recorded commit/base references resolve in the Git object database.

## Artifact hashes

- `G-30.log`: generated with tested commit `c11b9313ab47ab9d81189b8a80c4fbe2f019e8df`; see [G-30 evidence](../output/verify/final-fix-v2/G-30.log).
- `G-30-final-pytest.log`: `be9a1138a84fc0ce547572891a48e13008ed9c7f3cac9ef34c837b8c3f1b8855`.
