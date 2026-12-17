# G-28 Exit Codes, Arguments, Paths, and Atomic Writes

Date: 2026-12-17

## Changes

- IBKR-dependent CLI entry points reject an unstated mode with exit code 2, except for explicit `--dry-run` paths. Invalid/non-finite numeric values now fail during argument parsing. This covers scan limits, timeouts, day ranges, fee/slippage amounts, market-data ports, and other CLI ranges reviewed in the script sweep.
- Offline audit/revaluation commands refuse an output path that resolves to a supplied source path. Ranking, collection, report, history, and status outputs are checked for collisions before writing.
- Added atomic UTF-8/byte replacement helpers to the existing output manager. Exporters, reports, snapshots, validation artifacts, history indexes, scanner results, and local cache writers now replace completed files atomically.
- `--apply` workflows that overwrite saved snapshots or artifacts preserve the previous bytes in a sibling `.bak` file. Backup files are ignored by Git.
- Batch launchers use paths relative to their own location, prefer the project virtual environment, accept ticker/expiry or report-path parameters where applicable, and quote the quick-start ticker. Scheduled option scans resolve their default expiry at run time. Deleted the obsolete `fix_and_run.bat`, which uninstalled and reinstalled global packages before launching the deferred Web UI.
- Updated the existing report-writer regression to observe atomic writes and assert UTF-8 without a BOM, matching G-27.
- Full-suite verification exposed two G-28 regressions. The saved RTH audit now adds the repository root to `sys.path` before importing the output manager, so its CLI works when launched outside the project directory. The checkpoint failure-injection test now patches the `os.replace` boundary used by the atomic writer instead of the replaced `Path.replace` implementation. It still asserts that an injected replacement failure preserves the prior checkpoint.

## Verification

- Final G-28 tested commit: `89814877032d4b5f2751c1fec94615de6d5ea8db`.
- The checkpoint, saved-RTH-audit, and G-28 atomic-write regressions passed: 65 passed, 0 failed, 2 third-party deprecation warnings. This includes launching the saved-RTH audit from outside the repository and confirming replacement failure preserves the previous checkpoint.
- `compileall` passed for `data_layer`, `output_layer`, `calculation_layer`, `scripts`, and `tests`. `git diff --check` passed.
- No Gateway, provider API, or web service was contacted.

## Remaining Regression Findings

- The final full-suite result and remaining failures are recorded in the G-30 evidence log. Strategy/report gate failures were not changed as part of G-28's CLI and persistence scope.
- Web launchers remain unchanged. This work did not run or connect them.
