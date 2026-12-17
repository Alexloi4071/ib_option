# Output artifact index

Updated: 2026-12-18.

This directory contains generated reports and verification artifacts. A checked-in
artifact documents the specific run that created it. It does not establish that
its market data, provider source, or probability estimate is valid today.

## Current V2 acceptance records

`verify/final-fix-v2/G-01.log` through `G-30.log` are the sequential V2 task
acceptance records. The final integrated offline suite passed with 1,439 passed,
1 skipped, and 6 warnings on tested commit `c11b9313ab47ab9d81189b8a80c4fbe2f019e8df`. The raw output is in
`verify/final-fix-v2/G-30-final-pytest.log`; the prior 50-failure diagnostic is
retained in `verify/final-fix-v2/G-30-pytest.log` as a superseded baseline. See
`docs/FIX_LOG_G30.md` for the result and artifact hashes. The G-25 local evidence
hash inventory is `verify/final-fix-v2/G-25-local-artifacts.json`.

## Historical and superseded records

| Path | Status |
| --- | --- |
| `verify/wp0-r/` | Historical WP0-R remediation and saved-snapshot audit evidence |
| `verify/wp1-min/` | Historical WP1-minimal offline and Paper acceptance records |
| `verify/wp1-reacc/` | Historical WP1 reacceptance records, including saved Paper snapshots |
| `verify/p1c_offline_audit_20261117/` and other dated P1 folders | Historical audits of the named saved dataset and code state |
| `../tools/manual_probes/probe_targeted_monitor.py` | Manual read-only probe. It requires a stated session mode and validates any supplied port |
| `../tools/manual_probes/probe_paper_capabilities.py` | Manual read-only probe. It requires a stated session mode and validates any supplied port |

The WP0/WP1 files retain the test and evidence snapshots from their recorded
dates. Current policy and V2 acceptance status are maintained in `docs/README.md`,
`docs/FIX_LOG_WP0.md`, and the G-task records. Some source snapshots cited by
older logs were held only in local working folders. Missing and local-only paths,
with available SHA-256 values, are listed in
`verify/final-fix-v2/G-25-local-artifacts.json`.

## Large artifacts

JSON files larger than 1 MB are historical snapshots or revaluation analyses,
not current market feeds. G-26 tracks those eight files with Git LFS and records
their sizes and SHA-256 values in
`verify/final-fix-v2/G-26-large-json-manifest.json`. Do not treat a checked-in
snapshot as a new market-data observation.

## Excluded stale runtime output

The repository no longer tracks the expired root `hot_options.json`. Its local
copy remains on the operator's machine and is ignored by Git. It contains 14
records dated 2026-03-11 with expirations from 2026-03-27 through 2026-07-17,
including assumed IV/Delta/PoP and an overstated annualized-return field. Local
file SHA-256 at G-25 review: `49a87598e69ab9bc52f8138587ddb2920d3298146ed402472858e8f528799076`.
