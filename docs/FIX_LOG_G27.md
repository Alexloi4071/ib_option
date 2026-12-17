# G-27 Encoding, Help, and Configuration

Date: 2026-12-17

## Changes

- Rewrote the identified mojibake in the data-source freshness notes, Finnhub setup guide, P1-C audit tail, and option-book knowledge audit. The text audit is UTF-8 and matches its Markdown source.
- Regenerated `help.txt` from the current CLI help output and removed the UTF-8 BOM from the requested report, CSV, and saved-analysis writers.
- Completed `.env.example` from the current runtime settings without adding local secrets. The `.env` file remains ignored and untouched.
- Documented local Greek units and the actual/365 basis for locally calculated Theta.
- Added Supabase table constraints, forced RLS, restricted grants, an `updated_at` trigger, and duplicate-safe IV-history identity validation. The IV identity normalizes `C`/`CALL` and `P`/`PUT` to the same key. Existing duplicate rows stop the migration without being removed or merged.
- Updated the earlier WP0 security note to distinguish the repository schema changes from a database migration. The remote Supabase schema was not applied or inspected.

## Verification

`tests/test_option_calculation_units.py` and `tests/test_g27_repo_hygiene.py` passed 58 tests with two third-party deprecation warnings. Python source compilation, UTF-8/BOM checks, CLI help snapshot comparison, `.env.example` coverage, SQL/client column mapping, schema guardrail checks, and `git diff --check` passed.

All checks were offline. No provider API or IBKR Gateway was contacted. Supabase SQL validation was static and did not prove the remote database state.
