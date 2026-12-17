# G-24 Authority chain and superseded-document status

Date: 2026-12-17

## Finding

The root README and documentation index still presented the 2026-09-09 execution plan as the current implementation register. The plan's most recent handoff was dated 2026-11-19. Legacy Kiro specifications also remained under their former active-looking path, and several dated analyses contained direction or OI rules later superseded by V2.

## Changes

- Changed README and docs index authority to the consolidated FIX_LOG and sequential V2 acceptance records.
- Preserved the complete prior `.kiro/specs` tree under `docs/archive/legacy-kiro-specs-2026-12-17/`, with an archive notice and updated references.
- Marked the execution plan, progress handoff, direction analysis, OI/data audits, and validation report as historical. Added the current direction and G-06 OI limits where applicable.
- Added a generated validation-report interpretation notice. The saved 0.944444 precision value is explicitly tied to 36 `auto_underlying` target labels and is not an option P/L win rate.
- Documented that every RTH run must use an explicitly stated `--paper` or `--live` mode. Added repository governance guidance in `tools/SKILL.md`.

Old authority and status → current FIX_LOG/V2 authority with dated evidence labeled historical.

## Verification

Tested commit: `c3e32abc74e5f828ff1ec63320a176c91b5c9e0b`.

`python -m pytest tests/test_validation_report.py -q --tb=short`: 7 passed, 0 failed. `py_compile`, `git diff --check`, and the authority/archive/metric checks passed. The exact evidence is in `output/verify/final-fix-v2/G-24.log`.

No Gateway, market-data request, external API, order, or `placeOrder` call was made.
