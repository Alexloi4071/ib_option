# Follow-up Fix Log (Stage 0–5: H-01～H-18 + Stage 2 + Stage 4)

- **Branch**: `v2-complete-20261217`
- **Base HEAD before follow-up**: `b62a7ac`
- **IBKR mode during dev/verification**: **PAPER** (`--paper`, `127.0.0.1:4002`, `read_only=True`, zero orders)
- **Date**: `2026-12-20` (Sunday — US options RTH closed)

## Commit Ledger

| Stage / Item | Commit | Summary |
| --- | --- | --- |
| Stage-0 | `2f755bd` | Recover G-05 record (`docs/FIX_LOG_G05.md`) and baseline |
| H-01 | `a901cdf` | Purge fabricated defaults across data/calculation/output layers |
| H-02 | `452982f` | Hard-disable non-IBKR option chains and remove Yahoo merge |
| H-03 | `608e74b` | Seal IBKR session targets, ports, and launchers |
| H-04 | `636bf3f` | Enforce report every-path gates and `UNAVAILABLE` empty audits |
| H-05 | `c377210` | Inject order-safety traps and smoke validator |
| H-06 | `f853389` | Fix `uoa_bonus_allowed` `NameError` and OI missing guards |
| H-07 | `f5d4d07` | Contractual EV, ranker provenance, strict volatility units |
| H-08 | `9bfbc0b` | Exact label matching, reject crossed quotes, unknown session |
| H-09 | `211504e` | Fix manual Call/Put, refuse normal-mode `user_overrides`, M15 path, stubs |
| H-10 | `f493cbd` | Account-aware pacing (`45` + reserve `5`), `SubscriptionManager`, cancel pairing |
| S2-1 | `36335fd` | Lognormal 68% sigma anchor, butterfly RND, explicit Net EV, Greek diagnostics |
| S2-2 | `b30ddd8` | Externalized `config/scoring_weights_v1.json`, 7 `abs()` S/R fixes, Layer-2 env synthesis |
| S2-3 | `ec33c85` | BS/American CRR TP/SL option-premium translation, short 21-DTE flags |
| S2-4 | `4095232` | Reuse `GreeksCalculator`, precompute CRR dividend PV0, tight-bracket American IV |
| S2-5 | `0037e8b` | Stage 2 + Phase A integration regression pass (141 passed) |
| H-11 | `34e0a6e` | Seal legacy Flask/FastAPI Web UI at module top-level, remove mock/demo hooks |
| H-12 | `1f1f4bd` | Fix `-30.96%` American Theta bug (`252/365` removed), PV/FV dividend forward, explicit ATM IV unit |
| H-13 | `cffdab2` | Scope runtime caches by `(mode, account_id, market_data_type)`, complete TTL map, SHA-256 provenance |
| H-14 | `8dc5d0e` | Controller fail-closed defaults, AI redaction & no-redirect, Supabase allowlist, drop `crumb[:10]` logs |
| H-15 | `6cbcef6` | Replace `best_strike=0` with `None`, align pre-H-04 assertions, guard `cmd.exe` test |
| S4-1 | `1836a7b` | Standardized multi-dimensional archive `tags` + `query_records()` in `module63` |
| S4-2 | `fea3b27` | 4-way Greeks Taylor PnL error attribution (`pnl_error_attribution.py`) |
| S4-3 | `42f1213` | Murphy decomposition & honest `not_calibrated` verdict in `module66` |
| S4-4 | `1a22e28` | Offline review report & protected weight proposal CLI (`generate_ai_review_proposal.py`) |
| H-16 | `79943de` | Superseding banners on 5 legacy docs, deduplicate `.env.example` |
| H-17 | `1654a38` | Fix `probe_provider_connectivity.py` `sys.path`/exit code, timestamped `.bak` history, expired probe guard |
| H-18 | (this commit) | Full offline pytest audit, align final 5 stale test expectations, Paper smoke record |

## Final Full-Suite Status (H-18)

- Full single-process offline run at `1654a38`: **1,474 passed, 1 skipped, 8 failed** (`347.42s`).
- Root-cause breakdown of the 8 failures:
  - 5 stale pre-H-03/H-04/H-10/H-17 assertions — **fixed in H-18 & re-verified PASS**:
    - `test_book_logic_strategy_upgrade.py:340` (diagnostic label under `NO_TRADE`)
    - `test_g26_manual_probe_governance.py:54` (required `--expiration`/`--strike`)
    - `test_ibkr_option_model_mapping.py:487` (H-10 batch size `45` vs old `80`)
    - `test_ibkr_report_metadata.py:164,189,208` (standard Paper port `4002` vs fake `4006`)
  - 3 async exchange-resolution tests in `test_ibkr_option_model_mapping.py` (`384`, `416`, `456`) — **PASS 4/4 in isolation & 80/80 in the 4-file batch**; triggered event-loop order sensitivity only inside the full single-process run (noted honestly as partial follow-up).

## Honest Remaining Follow-ups (Before Live Trading / Stage 7)

1. **Live RTH Paper evidence**: `2026-12-20` was Sunday (US market closed). Run `scripts/run_rth_option_evidence_session.py --paper` during US RTH to verify live OPRA + Network A/B/C ticks, Greeks, and quote coverage.
2. **Finnhub tier**: Paper smoke probe showed `quote` 200 and `earnings` 200, while `candles` and `dividends` returned HTTP 403 (`access_denied`).
3. **Remaining cleanups**:
   - 9 remaining `scripts/*.py` always-exit-0 return paths (documented in `H-17.log`).
   - 18 legacy `????` mojibake comment/log lines (documented in `H-16.log`).
   - Remaining `2026-` date literals in broader test fixtures & `+1y` faketime audit (`H-15.log`).
   - Full `reqMktData` migration to `self.subscription_manager` leases inside `IBKRClient` (`H-10.log`).
   - Event-loop isolation for the 3 async exchange tests in `test_ibkr_option_model_mapping.py`.
   - `output_layer/report_generator.py` still carries a pre-existing unstaged UTF-8 BOM removal diff (intentionally left out).
   - Stage 6: 6–15 weeks empirical outcome collection & OOS Brier calibration.
   - Stage 7: Rebuild ONE clean modern Web UI from scratch after core RTH validation.
