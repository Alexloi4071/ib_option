# G-08 Fix Log

Date: 2026-12-17
Base commit: `328f9cf`

## Finding

The G-08 finding was valid. The ranking paths could use a caller-supplied
expected value after the execution gate failed, tilt the scenario distribution
from the option strategy and delta, add volatility-surface and variance-premium
overlays to the cash EV used by ranking, and let missing inputs become fallback
scores. Joint ranking also used `direction_score`, and Module 26 applied a
directional score adjustment.

## Changes

- `ExpectedValueEngine.evaluate_option_trade()` now accepts the narrow
  `contractual_only` scope. It uses a common zero-drift distribution, leaves
  volatility unadjusted, and excludes direction, target, event, surface, and
  variance-premium overlays from contractual EV. The normal diagnostic scope
  still exposes the advisory overlays separately.
- Cross-ticker EV evaluation now computes diagnostic and contractual results
  separately. Canonical `expected_value_per_contract` and contractual
  probability fields are populated only after the execution input gate is
  ready. Diagnostic overlay EV is namespaced and cannot feed ranking.
- Caller-supplied EV is retained as
  `diagnostic_expected_value_per_contract` with source
  `caller_supplied_unverified`. It is cleared from canonical EV fields and
  cannot receive a ranking score.
- Ranking no longer fabricates 50, 45, or 30 for missing delta, IV/HV,
  surface, liquidity, spread, capital, or model values. Missing contractual EV,
  Greeks, volatility context, surface, or liquidity produces a diagnostic-only
  row with `ranking_score=None` and explicit `ranking_input_gaps`.
- Strategy Top 3 lists now use reviewable rows only. Diagnostic rows remain in
  the audit output and are never presented as a ranked trade candidate.
- Joint ranking no longer uses `direction_score`. Direction remains an
  assessment and warning field, and does not change contractual EV, ranking,
  or action.
- Module 26 keeps direction metadata but sets its score adjustment to zero, so
  direction cannot change the grade or recommendation score.
- The legacy comparator now evaluates contractual EV with a neutral common
  distribution and does not expose an overall cross-strategy preferred
  candidate. Per-strategy results remain available.
- Missing liquidity is recorded as a blocking ranking gate.

## Old state to new state

| Area | Old state | New state |
| --- | --- | --- |
| Direction in EV | Strategy and `abs(delta)` could tilt the scenario drift | Common zero-drift contractual distribution |
| EV overlays | Surface and variance-premium adjustments could enter ranked cash EV | Diagnostic-only overlays, excluded from contractual ranking EV |
| Supplied EV | Could survive a failed gate and rank | Diagnostic namespace only, canonical EV cleared |
| Missing ranking input | 50/45/30 fallback score | `None`, explicit gap, diagnostic-only |
| Direction score | Ranking key and Module 26 score adjustment | Assessment metadata only |
| Missing liquidity | Warning and fallback feature | Blocking ranking input |
| Overall comparator | Could expose a cross-strategy preferred row | No cross-strategy overall winner |

## Verification

Offline only. No Gateway connection, market-data subscription, order, or
`placeOrder` call was made.

Focused G-08 regression:

```text
python -m pytest tests/test_g08_direction_ev_comparability.py -q
3 passed, 1 warning
```

Affected calculation and comparator collection:

```text
python -m pytest tests/test_cross_ticker_ranker.py tests/test_cross_ticker_rank_runner.py tests/test_joint_option_decision.py tests/test_expected_value_engine_regime.py tests/test_module26_long_option_analysis.py tests/test_option_candidate_comparator.py -q
175 passed, 1 warning
```

The warning is the existing `eventkit` asyncio deprecation warning.

`py_compile` and `git diff --check` passed.
