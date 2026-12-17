# G-26 Repository bloat and probe governance

Date: 2026-12-17

## Finding

The tracked tree contained 150 Hypothesis cache files, 10 files from a local Python virtual environment under `option/`, two executable Paper probes under `output/`, and eight historical JSON files larger than 1 MB. A root-level `fix_report.py` was a one-off mutator with a hard-coded workstation path.

## Changes

- Removed `.hypothesis/` and `option/` from the Git index while preserving both local directories. Added `option/` to `.gitignore`.
- Moved the two manual probes to `tools/manual_probes/`, anchored repository lookup to each script's location, added main guards, required explicit `--paper` or `--live`, validated configured mode/port compatibility, and wrote timestamped mode-labelled evidence under `output/manual_probes/`.
- Added a probe usage note and removed the one-off `fix_report.py` mutator.
- Tracked all eight JSON files larger than 1 MB with Git LFS and added a byte-size/SHA-256 manifest.
- Updated `output/INDEX.md` to classify the relocated probes and historical LFS snapshots.

Old tracked environments/probes and ordinary large-JSON blobs → ignored local environments, governed manual tools, and LFS-managed historical snapshots with a checksum manifest.

## Verification

Offline probe governance tests, LFS pointer checks, cache-index checks, and source compilation are recorded in `output/verify/final-fix-v2/G-26.log`. No probe was executed against IBKR.
