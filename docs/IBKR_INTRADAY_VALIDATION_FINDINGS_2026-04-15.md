# IBKR Intraday Validation Findings 2026-04-15

Date: 2026-04-15
Timezone: Asia/Hong_Kong
Session validated: US regular session (`primary`)

## Scope

Today focused on live-paper validation for intraday-sensitive modules using IBKR Gateway Paper during the regular session.

Validated symbols:

- `TSLA`
- `META`
- `QQQ`
- `AMZN`
- `VZ`
- `MSFT`
- `GOOG`

Requested expiration for all live runs:

- `2026-06-18`

Key live artifacts:

- `output/TSLA/json/report_TSLA_20260415_214539.json`
- `output/META/json/report_META_20260415_215148.json`
- `output/QQQ/json/report_QQQ_20260415_215844.json`
- `output/AMZN/json/report_AMZN_20260415_220414.json`
- `output/VZ/json/report_VZ_20260415_224647.json`
- `output/MSFT/json/report_MSFT_20260415_224915.json`
- `output/GOOG/json/report_GOOG_20260415_221909.json`

Regression status after today's fixes:

- `pytest -q`
- Result: `143 passed, 1 warning`

## What Was Resolved Today

### 1. Report summary could show a strategy/report mismatch for neutral multi-leg setups

Problem:

- Earlier live reports could recommend `Iron Condor` in the summary layer but still end with `NO_TRADE` because the summary only knew how to surface single-leg executable strikes.

What was changed:

- The summary layer now accepts `Module 32` iron-condor structures as executable recommendations.
- If a neutral multi-leg strategy is recommended but no executable structure exists, the summary can explicitly demote to `Observe / Wait` instead of leaving an ambiguous strategy/trade mismatch.

Files touched:

- `output_layer/report_generator.py`
- `tests/test_report_summary_consistency.py`

Result:

- `VZ` and `MSFT` now both produce `report_consistency = PASS`.
- Their reports now show explicit iron-condor structures and breakevens instead of a misleading "strategy exists but no executable strike" warning.

## Confirmed Findings That Still Deserve Improvement

These are not current contradictions or calculation failures.
They are the most important quality and explainability gaps discovered during today's live validation.

### P1. Module 22 "completeness" is easy to misread

Current behavior:

- `Module 22` completeness is a data-field completeness metric, not a trade-readiness metric.
- A report can be fully executable during RTH while still showing `93%` to `98%` completeness.

Why this matters:

- Users can mistakenly interpret `<100%` as "module still unreliable".
- In practice, today's live runs had `execution_mode = live_ready`, `session_type = primary`, `ATM executable = 12`, and `ranking_ready = true`, even when completeness was not `100%`.

Observed evidence:

- `TSLA`: `95.14%`
  - `avg_mark_price_coverage_pct = 86.11`
  - `avg_open_interest_positive_rate_pct = 86.11`
  - `avg_volume_positive_rate_pct = 65.28`
- `META`: `93.64%`
  - `avg_open_interest_positive_rate_pct = 78.03`
  - `avg_volume_positive_rate_pct = 58.34`
- `MSFT`: `98.05%`
  - still not `100%`, despite very strong live-chain quality

Root cause:

- The completeness metric mixes:
  - recommendation coverage
  - Greeks presence
  - liquidity-field presence
- It does not cleanly separate "can I rank executable strikes now?" from "how complete is the wider chain dataset?"

Recommended improvement:

1. Split the current number into two explicit metrics:
   - `execution_readiness_score`
   - `chain_field_completeness_score`
2. Add a short missing-data breakdown:
   - missing or zero `markPrice`
   - missing or zero `openInterest`
   - zero `volume`
3. Treat `ATM executable readiness` as the primary trust signal in the top summary, not the raw completeness percentage.
4. Add per-side notes:
   - calls coverage summary
   - puts coverage summary

### P1. Module 30 `total_signals` is a raw event count, not a normalized score

Current behavior:

- `Module 30` counts signal events, not "confidence".
- A single strike can contribute more than one event:
  - `smart_money`
  - `high_vol_oi`
  - `opening_build`
  - `closing_flow`

Why this matters:

- A user can easily misread `0`, `12`, `29`, or `53` as a calibrated severity score.
- It is not calibrated that way.

Observed evidence:

- `VZ`: `0`
- `TSLA`: `12`
- `QQQ`: `29`
- `MSFT`: `53`

Why `0-53` is currently normal:

- Thresholds are event-based:
  - `MIN_VOLUME = 10`
  - `MIN_PREMIUM = 20,000`
  - `HIGH_VOL_OI_RATIO = 1.5`
- Busy tickers with many strikes crossing the same thresholds will naturally produce large counts.

Additional ambiguity:

- The field name `total_signals` sounds more standardized than it really is.
- The current report does not clearly tell the reader whether the count includes:
  - duplicate strikes with different event types
  - OI-change-based events
  - spot-only premium-flow events

Recommended improvement:

1. Rename the displayed concept from `total_signals` to `total_signal_events`.
2. Add a normalized summary section:
   - `unique_strikes_flagged`
   - `signal_type_breakdown`
   - `call_premium_flagged`
   - `put_premium_flagged`
   - `net_premium_bias`
3. Add an analysis coverage flag:
   - `spot_only`
   - `spot_plus_oi_change`
4. Add a simple severity band:
   - `quiet`
   - `active`
   - `crowded`

### P1. TSLA `Observe / Wait / NO_TRADE` is correct, but the reasoning is spread across too many modules

Current behavior:

- The final conclusion is internally consistent and correct for the current snapshot.
- The problem is not wrong logic.
- The problem is that the "why no trade" explanation is distributed across several modules and takes too much manual cross-reading.

Observed TSLA snapshot:

- Spot: `367.21`
- IV: `44.64%`
- `Module 21` momentum score: `0.3962`
- `Module 24` combined direction: `Neutral`, confidence `Low`
- `VWAP`: `bullish`
- `ORB`: `wait`
- `ORB` range:
  - high `367.96`
  - low `362.50`
- `PCR OI`: `0.62`
- `max pain`: `365.0`
- `net GEX`: `685,704`
- `Module 30` flagged call premium flow was much larger than put premium flow, but price still remained inside ORB

Interpretation:

- There was bullish intraday flow and price was above VWAP.
- But price had not yet broken out above the ORB high.
- Daily structure still sat below `SMA50`, `SMA99`, and `SMA200`.
- IV edge was not strong enough to compensate because `IV/HV = 1.17` was close to fair value and IV Rank was unavailable.

Result:

- `Observe / Wait / NO_TRADE` is not a contradiction.
- It is a real "not enough edge yet" conclusion.

Recommended improvement:

1. Add a compact "final gate snapshot" near the top of the report:
   - direction gate
   - breakout gate
   - volatility gate
   - data-quality gate
2. Surface exact trigger levels directly in the summary:
   - `above 367.96 => directional long-call trigger candidate`
   - `below 362.50 => directional long-put trigger candidate`
3. Add one summary sentence that explicitly says which signals were supportive and which blocker kept the system out.

### P2. Data-quality status is still too coarse

Current behavior:

- Reports can show `data_quality_status = limited` even when the primary requested option chain is from IBKR and the core option execution logic is usable.

Why this matters:

- "limited" is technically true, but too blunt.
- It does not tell the user whether the limitation affects:
  - option-chain execution quality
  - only context data like VIX or candles
  - only secondary modules

Observed evidence from TSLA:

- `option_chain_source = ibkr_snapshot`
- But ancillary fallbacks were still used for:
  - `candles_D = Yahoo Finance`
  - `candles_15 = Yahoo Finance`
  - `vix = Yahoo Finance`
  - `risk_free_rate = FRED`
  - `stock_info = Finnhub`

Recommended improvement:

1. Split data quality into:
   - `core_option_chain_quality`
   - `ancillary_context_quality`
2. Add a module-impact map:
   - which modules are affected by fallback
   - which modules remain purely IBKR-backed
3. Reserve the strongest warnings for core contract-identity or quote-quality problems, not for harmless contextual fallbacks.

### P2. IV Rank / IV Percentile history is still missing too often

Current behavior:

- `Module 18` frequently has no usable IV Rank / IV Percentile.
- `Module 23` then falls back to static VIX-based thresholds and explicitly marks reliability as low.

Why this matters:

- This does not break pricing.
- It does weaken strategy timing, volatility-regime classification, and user trust in "high IV / low IV" language.

Observed evidence from TSLA:

- `hv_windows.10/20/30 = null`
- `IV Rank = N/A`
- `Module 23 reliability = unreliable`
- `trading_suggestion.confidence = Low`

Recommended improvement:

1. Persist local ATM IV history for each ticker and expiration family.
2. Compute rolling IV Rank / Percentile from stored observations.
3. Distinguish clearly between:
   - missing historical IV regime
   - still-valid current option pricing
4. Add a minimum-history threshold before strategy layers are allowed to use IV-regime language strongly.

### P2. Module 26 can be misread as a live trade approval engine

Current behavior:

- `Module 26` evaluates long-option structure quality once a direction-specific structure is chosen.
- It does not decide whether the market has already given a valid directional trigger.

Why this matters:

- On `TSLA`, both `Long Call` and `Long Put` analyses looked tradable at the structure level.
- A user could incorrectly ask why the system still says `Observe / Wait`.

Observed evidence:

- `TSLA` `Long Call`: grade `A`, action `BUY`
- `TSLA` `Long Put`: grade `A`, action `BUY`
- Final system output: `Observe / Wait / NO_TRADE`

Recommended improvement:

1. Add an explicit label in Module 26 output:
   - `structure viability only`
2. Add a hard note when final direction confidence is low:
   - `module26 result does not override direction/timing gates`
3. Include the final arbitration source in a more obvious place in the report header.

### P2. Intraday modules still rely on Yahoo candles in some cases

Current behavior:

- In today's validated TSLA run, the option chain and Greeks were IBKR-backed, but `candles_D` and `candles_15` still came from Yahoo Finance fallback.

Why this matters:

- VWAP and ORB are the exact modules that matter most for intraday timing.
- If the system is already connected to IBKR during RTH, these should ideally prefer IBKR intraday bars first.

Recommended improvement:

1. Make regular-session intraday bars prefer IBKR before Yahoo for:
   - VWAP
   - ORB
   - intraday technical direction
2. Preserve source provenance per intraday module in the report.
3. Add a test that fails if IBKR-connected RTH analysis silently downgrades intraday bars without recording the reason.

## Suggested Priority Order

1. Clarify `Module 22` readiness vs completeness.
2. Normalize and explain `Module 30` signal counting.
3. Add a top-level "why no trade" gate snapshot.
4. Split core vs ancillary data quality.
5. Build local IV history for IV Rank / Percentile.
6. Make intraday bars prefer IBKR during RTH where available.
7. Clarify `Module 26` as structure-quality analysis, not trade authorization.

## Bottom Line

As of the 2026-04-15 regular-session live-paper validation:

- the system is not showing known report contradictions on the validated symbol set
- intraday-only modules are now running with real market-session data
- the biggest remaining gaps are explainability, metric semantics, and fallback granularity

The next round of work should focus less on "is it broken?" and more on "can the operator understand exactly why the engine trusted or rejected a setup?"
