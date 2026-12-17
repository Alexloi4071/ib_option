# G-29 Documentation Claims and Usage Guide

Date: 2026-12-17

## Changes

- Rewrote `output_layer/USAGE_GUIDE.md` around the current TXT/JSON/Markdown outputs, explicit Paper/Live session declaration, read-only behavior, `NO_TRADE` and final-gate interpretation, missing-data handling, and current report paths. Removed the obsolete Web/Telegram examples.
- Updated the Web UI documentation that reported 158/159 tests or 99.4%. These are now identified as historical, unverified test pass-rate claims, not code coverage and not current-HEAD results. The historical 42/42 frontend test report is also explicitly marked unverified.
- Marked WCAG contrast ratios, accessibility, browser support, and production-readiness statements as historical design claims or unverified status. The browser checklist now leaves browser targets unchecked.
- Updated the consolidated FIX_LOG date while preserving the 2026-12-03 WP0-R record as dated history. Recorded `web not used — deferred` and M-09 skipped.
- Updated `docs/README.md` to index G-27 through G-29 records and the current output usage guide.

## Verification

- Searched Web documentation for `production-ready`, `99.4%`, `158/159`, and WCAG claims and reviewed each match in context.
- Confirmed each remaining 99.4%/158-of-159 result is explicitly historical and unverified. The docs state that it is a test pass rate, not code coverage.
- Confirmed production-readiness statements in the implementation, keyboard-shortcut, and frontend-validation summaries are marked as unverified historical claims. WCAG and contrast phrases are explicitly design targets or unverified historical claims. The browser target checklist is unchecked.
- Confirmed `output_layer/USAGE_GUIDE.md`, `docs/FIX_LOG_WP0.md`, and `docs/README.md` contain the current session/gate and M-09 status.
- `git diff --check` passed. No Web UI, browser, or accessibility test was run because web use remains deferred.
