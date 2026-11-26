# VZ Long Call RTH Findings 2026-04-16

Date: 2026-04-16
Timezone: Asia/Hong_Kong
Session validated: US regular session (`primary`)

## Scope

This note records the live-paper findings for:

- Symbol: `VZ`
- Strategy under review: `Long Call`
- Requested expiration: `2026-06-18`
- Validation target: `IBKR Gateway Paper`

Primary live artifacts used for this review:

- `output/VZ/json/report_VZ_20260416_213458.json`
  - generated at `2026-04-16 21:34:58 HKT`
  - approximately `2026-04-16 09:34 ET`
- `output/VZ/json/report_VZ_20260416_214932.json`
  - generated at `2026-04-16 21:49:32 HKT`
  - approximately `2026-04-16 09:49 ET`

Baseline reference:

- `docs/IBKR_INTRADAY_VALIDATION_FINDINGS_2026-04-15.md`

## Executive Conclusion

This is **not** an IBKR connectivity failure.

As of the `2026-04-16 09:49 ET` snapshot:

- `ibkr_connected = true`
- `option_chain_source = ibkr_snapshot`
- `candles_D = IBKR`
- `candles_15 = IBKR`
- `module22_execution_mode = live_ready`
- `module22_session_type = primary`

The main problem is now **system integration / explainability**, not `IBKR cannot connect`.

There is still one real provider-side limitation:

- IBKR snapshot option-chain rows for `VZ` often do **not** include usable Greeks / IV on the raw contract row.
- The system therefore depends on `Module 16` / `Module 17` derived values for ranking and analysis.

However, the biggest user-facing inconsistency is internal:

- different modules are no longer talking about the same `Long Call` contract
- different modules are also using different premium conventions (`ask`, `mid`, `mark`)
- the summary layer can therefore say `Observe / Wait / NO_TRADE` while structure-specific modules still show `BUY / A`

## What Was Confirmed Working

- IBKR paper session is connected and healthy enough for live regular-session runs.
- The requested `2026-06-18` option chain for `VZ` is coming from `ibkr_snapshot`.
- Daily and `15m` candles are now correctly recorded as IBKR-backed in the report.
- `Module 22` is running in `live_ready` mode during the regular session.
- The summary override is internally consistent in a narrow sense:
  - it correctly demotes a blocked neutral multi-leg strategy to `Observe / Wait`
  - it does not falsely mark that neutral setup as executable

## Current Trading Snapshot (Most Relevant Run: 2026-04-16 09:49 ET)

This is the market-state picture from `report_VZ_20260416_214932.json`:

- Spot: `45.69`
- `module24_technical_direction.combined_direction = Neutral`
- `module24_technical_direction.confidence = Low`
- `module_vwap.signal = bullish`
- `module_vwap.position = above_vwap`
- `module_orb.status = inside_orb`
- `module_orb.signal = wait`
- ORB high: `45.73`
- ORB low: `45.04`
- ORB suggestion:
  - above `45.73` => `Long Call`
  - below `45.04` => `Long Put`
- `module18_historical_volatility.iv_hv_ratio = 1.3697`
- `module18_historical_volatility.assessment = IV 高估`
- `module30_unusual_activity.total_signals = 0`

Practical meaning:

- `VZ` was **not** a clean long-call entry yet at `09:49 ET`
- bullish intraday context existed, but the breakout gate had not confirmed
- volatility context still leaned against buying premium aggressively

## Confirmed Issues

### P1. Cross-module contract identity and premium source drift

This is the most important issue found today.

At `09:49 ET`, the report contains **multiple incompatible versions** of the supposed `Long Call` setup:

| Layer | Contract / Premium | Interpretation |
| --- | --- | --- |
| `Module 22` top long-call recommendation | `45C`, `bid 2.16 / ask 2.47 / last 2.23` | best-ranked strike |
| `quote_based_payoff` | `45C`, premium `2.47` | executable `ask` on best-ranked strike |
| `Module 26` long-call analysis | `46C`, premium `1.68` | midpoint-style calculation on a different strike |
| `Module 27` 45-day `long_call` | `46C`, premium `1.82` | mark-style pricing on a different strike |
| `Module 28` position calculator | premium `1.8150177` | mark-style sizing input |
| `Module 14` monitoring posts | premium `1.68`, `OI=0`, `volume=0`, spread `28.57%` | legacy ATM-style contract path |

Why this matters:

- the report no longer has one canonical answer to `which call are we talking about?`
- breakeven, cost, liquidity, and sizing all move depending on which layer the user reads
- this directly blocks any trustworthy `expected win rate`, `entry cost`, or `can I buy this now?` answer

Evidence:

- `Module 22` top recommendation is `45C` with `composite_score = 56.37` and `safety_probability = 0.4312`
- raw `45C` chain row in the same report shows:
  - `bid = 2.16`
  - `ask = 2.47`
  - `lastPrice = 2.23`
  - `openInterest = 13287`
  - `volume = 9`
- `quote_based_payoff.long_call` prices the same best strike at `2.47`
- `module26_long_option_analysis.long_call.input` uses:
  - `strike_price = 46.0`
  - `premium = 1.68`

Likely root cause:

- legacy modules are still anchored to the earlier ATM selection path
- `Module 22` later ranks `45C` as the best long-call contract
- downstream report layers do not all re-bind to that same contract

Most relevant code paths:

- `main.py`
  - early ATM contract path around `atm_option` / `call_last_price` / `call_open_interest`
  - Module 14 call around `MonitoringPostsCalculator().calculate(...)`
  - Module 26 block around:
    - `target_strike = strike if strike and strike > 0 else atm_strike`
    - `call_premium = target_call.get('lastPrice') ... or ((bid + ask) / 2)`
- `calculation_layer/pipeline_option_diagnostics.py`
  - quote-based payoff path tied to `module22_best_strike`

Required follow-up:

1. Pick one canonical contract identity after `Module 22` ranking.
2. Force `Module 7 / 14 / 26 / 27 / 28 / quote_based_payoff / summary` to either:
   - all use that exact contract
   - or explicitly label why they intentionally use a different one.
3. Surface the quote basis explicitly:
   - `ask`
   - `bid`
   - `last`
   - `mid`
   - `mark`

### P1. Summary-layer message is technically consistent but misleading for the long-call question

At `09:49 ET`, the summary says:

- `recommended_strategy = Observe / Wait`
- `trade_recommendation = NO_TRADE`
- `trade_reason = Execution blocked: no executable Iron Condor structure is available`

At the same time:

- `Module 26` still shows `Long Call` as `BUY`
- `ORB` explicitly says:
  - above `45.73` => `Long Call`
  - below `45.04` => `Long Put`

This is not a pure calculation contradiction.
It is a **message-arbitration / explainability** problem.

Actual meaning of the report:

- neutral strategy layer preferred a range structure
- that neutral structure was not executable
- directional long-call timing was also **not yet confirmed**
- but the summary text only surfaces the blocked neutral structure, not the directional context

Impact:

- a user can incorrectly read the report as `long call is impossible`
- the report really means `no trade yet; wait for directional confirmation and stop treating the blocked Iron Condor as the whole story`

Most relevant code path:

- `output_layer/report_generator.py`
  - execution-feasibility override around the `Execution blocked: no executable ... structure is available` path
  - `_get_trade_recommendation(...)`

Recommended improvement:

1. Add a top-level final gate snapshot:
   - direction gate
   - breakout gate
   - volatility gate
   - execution gate
2. If a neutral structure is blocked but a directional alternative still exists, say so explicitly.
3. Surface trigger levels in the summary:
   - above `45.73` => long-call candidate
   - below `45.04` => long-put candidate

### P1. `safety_probability` is not a real win rate

This matters directly because the user question was effectively asking for long-call `expected win rate`.

Current behavior:

- `Module 22` exposes `safety_probability`
- current top `VZ` long-call recommendation shows `safety_probability = 0.4312`

But the implementation is explicitly:

- `safety_probability_method = delta_proxy`
- `analysis.safety_probability = 1 - abs(delta)`

So this number is **not**:

- a calibrated probability of profit
- a backtested win rate
- a scenario-weighted forecast

It is only a rough screening proxy.

Most relevant code path:

- `calculation_layer/module22_optimal_strike.py`

Required follow-up:

1. Stop presenting `safety_probability` as if it were a trade win rate.
2. Rename user-facing wording to something like:
   - `delta_proxy_probability`
   - or `screening_probability_proxy`
3. If a true expected win rate is needed later, build it separately from:
   - contract identity
   - entry price convention
   - scenario model
   - historical validation

### P2. IBKR snapshot chain is partial; this is a provider limitation, not a connection failure

For the raw `45C` contract in the latest run:

- `data_source = ibkr_snapshot`
- `data_quality = partial`
- `impliedVolatility = null`
- `delta = 0`
- `gamma = 0`
- `theta = 0`
- `vega = 0`
- `rho = 0`

But other fields are present:

- `bid = 2.16`
- `ask = 2.47`
- `lastPrice = 2.23`
- `openInterest = 13287`
- `volume = 9`

Meaning:

- IBKR is delivering usable quote and liquidity fields
- IBKR snapshot alone is **not** delivering a complete greeks/IV row for this contract
- downstream modules therefore need derived values

This is why the system falls back to:

- `Module 16` for Greeks
- `Module 17` for IV

This limitation is real, but it is **not** the main reason the report feels inconsistent.
The main inconsistency is still contract/price drift across modules.

### P2. Summary data-quality status is too coarse

Latest summary shows:

- `data_quality_status = limited`
- `data_quality_reasons = ["Some data inputs used fallback sources"]`

At the same time:

- core option chain is from IBKR
- daily candles are from IBKR
- `15m` candles are from IBKR
- provider health score is `92`
- `ibkr_connected = true`

So the current summary status is technically defensible but too blunt.

What it hides:

- core execution-critical option data is available
- the fallback usage is mostly in supporting/contextual inputs
- the user cannot tell whether the limitation affects:
  - contract identity
  - executable quote quality
  - only context data

Most relevant code path:

- `output_layer/report_generator.py`
  - `_resolve_summary_data_quality(...)`

Recommended improvement:

1. Split summary quality into:
   - `core_option_execution_quality`
   - `ancillary_context_quality`
2. Reserve stronger warnings for:
   - missing executable contract data
   - cross-module contract mismatch
   - broken quote identity
3. Do not let harmless contextual fallback dominate the headline data-quality label.

## Additional Observations

### 1. The earliest `09:34 ET` run was already live-ready, but still not sufficient for a long-call decision

From `report_VZ_20260416_213458.json`:

- summary already said `Observe / Wait / NO_TRADE`
- `module22_execution_mode = live_ready`
- `module22_session_type = primary`
- `trade_reason = Execution blocked: no executable Iron Condor structure is available`
- `IV/HV ratio = 1.54`

That earlier snapshot is still useful as evidence that:

- the issue was not caused by a temporary IBKR disconnect
- the no-trade conclusion persisted across multiple live regular-session runs

### 2. The market-state blocker at `09:49 ET` was real, not only a software artifact

Even after removing the message problems, the live snapshot still did **not** justify an immediate long call:

- direction was still `Neutral / Low`
- price was still `inside_orb`
- unusual activity had `total_signals = 0`
- `IV/HV > 1.2` still argued against buying premium blindly

So the correct operational conclusion for that moment was:

- not `buy now`
- but also not `IBKR failed`
- rather: `wait for trigger confirmation, then reassess using one canonical contract and one executable quote basis`

## Suggested Priority Order

1. Fix the cross-module contract identity drift first.
2. Standardize premium conventions across report layers.
3. Rebind `Module 14` to the canonical selected contract instead of legacy ATM variables.
4. Make the summary say why the system is waiting without implying the long-call idea itself is impossible.
5. Rename `safety_probability` so it is no longer mistaken for a real win rate.
6. Split headline data quality into core-option quality vs ancillary fallback quality.

## Bottom Line

For `VZ` `2026-06-18` long-call analysis during the `2026-04-16` US regular session:

- **IBKR connection was working**
- **IBKR data was partially incomplete on Greeks / IV, but still usable on quotes and liquidity**
- **the main issue is internal contract / premium / summary alignment**
- **the live market snapshot at `09:49 ET` still did not confirm an immediate long-call entry**
- **the current displayed `safety probability` should not be treated as expected win rate**

This note is intended as the handoff point for the next follow-up pass.
