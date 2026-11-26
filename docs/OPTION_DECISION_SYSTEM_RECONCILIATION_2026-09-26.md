# Option Decision System Reconciliation

Date: 2026-09-26

## Evidence Basis

The read-only audit command is `python scripts/audit_option_decision_docs.py`. Its output is `output/paper_rth/reconciliation_20260926.json`; it selects the latest persisted merged collection as the canonical evidence set instead of summing raw, replay, timing, and merged files together.

## Reconciled State

- Canonical collection: `output/paper_rth/collection_20260924_three_session_merged.json`.
- Observations: 704 ranking observations; 704 unlabeled; zero duplicate analysis IDs.
- Latest empirical report: 704 observations, zero labeled samples, `not_calibrated`.
- Seven source batches are marked Live/RTH. Their timestamps are within the same 2026-09-23 capture window, so they do not satisfy the required later-session one-day exit horizon.
- Provenance coverage in the canonical artifact is 704/704 for exchange and open interest, 0/704 for quote conditions (explicitly unavailable), and 0/704 for persisted Greek/IV source labels. The last item is a schema coverage gap in the historical artifact, not evidence that the values were IBKR authoritative; new ranking output now preserves `greeks_source`, `iv_source`, and reliability fields.
- Quote replay therefore has no accepted same-contract outcome. No calibration or win-rate claim is permitted.
- Automatic order submission remains disabled.

## Corrections

1. Phase 8 report synchronization was previously represented as complete without an end-to-end persistence test. Review decisions now keep `decision_history`, link pending records to the generated report, and atomically update the saved report's `final_trade_plan` after approval, modification, or rejection.
2. The full test run exposed a real initialization defect: `OptionsAnalysisSystem` used `self.settings` without assigning it. The attribute is now initialized from the configured settings object.
3. Multi-expiry scanner coverage now explicitly tests two tickers and two expiries, with one fetch per canonical ticker/expiry key.
4. Quote-quality normalization now distinguishes IBKR authoritative Greeks/IV from self-calculated fallback or unknown provenance and carries the distinction into cross-ticker ranking rows.
5. The Web review workflow now lists pending records through `GET /api/reviews` and the UI can select them without manually pasting a filesystem path. The endpoint is restricted to JSON files below `*/reviews/`.

## Verification

- Full suite before the smoke fix: 398 passed, one failed on the missing `self.settings` attribute.
- The corrected smoke test: 1 passed in 7m 01s with external providers unavailable and fallback paths exercised.
- Review, report persistence, and reconciliation tests: 19 passed.
- Scanner/ranker/runner tests, including multi-expiry fetch governance: 21 passed.
- Combined review, scanner, quote provenance, and pipeline verification after the continuation: 74 passed.
- Compilation and `git diff --check`: passed.

## Next Gate

At the next US RTH session, collect a new multi-ticker batch at least one day after the canonical entry observations. Preserve ticker, expiry, strike, and strategy identity; run preview-only replay; require executable exit bid/ask; apply labels only to reviewed output. Then continue live evidence for option-position Greeks, margin breadth, OPRA condition availability, OI freshness, and the manual-review workflow.
