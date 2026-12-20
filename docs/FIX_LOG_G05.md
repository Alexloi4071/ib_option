# G-05 Fix Log (Recovered Record)

Recovered on: 2026-12-20
Original task commit: `c467b8f59583ce5c72e94ca7bfc26daaaeebe034` (`FINAL-V2: G-05 enforce immutable IBKR session integrity`)
Spec baseline: `68053b888d01d3555526d246232de7d20d5cc154`
Primary evidence log: [G-05.log](../output/verify/final-fix-v2/G-05.log)

> Note: This markdown record was missing from `docs/` at HEAD `b62a7ac2150c4d6cf22a7060f89552abd4fcedb1`. Content below is transcribed directly from `output/verify/final-fix-v2/G-05.log` and `git show --stat c467b8f`. No new claims or test results are invented here.

## Finding

- Legacy `IBKR_USE_PAPER` remained in configuration and `.env.example`.
- Shared `DataFetcher` clients were accepted on connection state without verifying mode, host, port, client ID, account identity, and `readonly` state.
- `IBKRClient` changed client IDs automatically after Error 326.
- Several probes and runners resolved targets without rejecting ports contradicting the stated mode.
- Evidence artifacts were not consistently namespaced by mode.
- API/report session metadata treated an unstated mode as mismatch-free.

## Old behavior -> New behavior

- Unchecked port/mode resolution -> `validate_ibkr_session_target` and immutable session statement helpers (opposite-mode and unknown ports fail before client construction).
- Unchecked shared client reuse -> shared-client validation for mode, host, port, client ID, optional account ID, and `readonly` state.
- Error 326 client-ID reassignment -> connection fails with `client_id_conflict`.
- `IBKR_USE_PAPER` env default -> removed from `config/settings.py` and `.env.example`; missing mode stays offline/zero-connect.
- Implicit/legacy scanner mode -> `--no-ibkr` made explicit for long-call/hourly scans.
- Cross-ticker, quality, FX, provider, forecast, and disconnect paths -> switched to shared target validator; disconnect uses configured client ID and `readonly=True`.
- Mixed evidence paths -> RTH evidence artifacts placed under `paper` or `live` directories.
- Unstated mode reported as `False` mismatch -> reported as `unknown (mode not stated)`.

## Known Follow-up Gaps (Verified at HEAD `b62a7ac`)

Per the 2026-12-18 follow-up audit and 2026-12-20 line-read verification, the following session-sealing gaps remained after G-05 and are scheduled in **H-03**:

- `data_layer/ibkr_client.py` (`env-override` bypass at L312-316; `__init__` calls `resolve` instead of `validate`).
- `scanner_service.py` calls `resolve` instead of `validate`.
- `scripts/run_rth_option_evidence_session.py` and `.bat` still default `--collection-output-dir` to `output/paper_rth` and scan the parent directory in rollups.
- `scripts/wp0_live_batch_20261201.ps1` retains hardcoded ports/dates/paths.
- `run_web_ui.bat` bypasses `OPTION_WEB_ENABLE` via `uvicorn`; `快速開始.bat` omits `--paper`/`--live`.

## Recorded Verification (from `G-05.log`)

- Focused & related acceptance: `109 passed, 5 existing warnings`.
- G-04 regression set: `28 passed, 1 skipped, 1 existing eventkit warning`.
- `compileall` and `git diff --check`: `PASS`.
- Offline only; no IBKR connection, market-data request, review write, what-if, or order operation.
