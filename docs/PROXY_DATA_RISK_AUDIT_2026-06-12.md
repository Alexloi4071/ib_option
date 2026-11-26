# Proxy Data Risk Audit - 2026-06-12

Scope: review for places where missing, inferred, fallback, or proxy data can be treated as real market data or empirical outcome data outside `module22_optimal_strike`.

## High Risk

1. `calculation_layer/module27_multi_expiry_comparison.py`
   - Pattern: missing `theta` is converted to `0.0`, and missing `delta` is converted to `0.5`.
   - Impact: expiry scoring can treat absent Greeks as genuine ATM-like data. This affects `theta_pct`, long-option annualized return, score, grade, and recommendation text.
   - Fix direction: preserve raw missing state, expose `delta_available` / `theta_available`, avoid delta-based annualized-return scoring when delta is absent, and degrade score or annotate reasons.
   - Status: fixed. Missing delta/theta now remain `None`, carry availability flags and warnings, and no longer receive proxy scoring benefits.

2. `calculation_layer/module64_meta_labeler.py`
   - Pattern: when option entry/exit prices are absent, underlying entry/exit prices can be converted into `realized_pnl`; `strategy_suitable` is then inferred from that proxy P/L.
   - Impact: validation and probability calibration can treat underlying-direction labels as option-strategy outcome labels.
   - Fix direction: only infer `strategy_suitable` from true option P/L or explicit `realized_pnl`; for underlying-only labels, keep `strategy_suitable=None` unless explicitly provided and record the target as proxy-only.
   - Status: fixed. `auto_underlying` labels now preserve direction checks but do not create `realized_pnl` or `strategy_suitable` targets.

## Medium Risk

1. `calculation_layer/module68_underlying_outcome_labeler.py`
   - Pattern: `auto_underlying` labels use stock entry/exit prices only.
   - Impact: suitable for directional checks, not full option payoff validation. Current validation report warns, but calibration can still consume records with `strategy_suitable`.
   - Fix direction: keep underlying labels out of `strategy_suitable` by default; use `direction_correct` and label-quality fields for directional evaluation.
   - Status: fixed for default auto-underlying flow. Manual CSV labels can still explicitly supply `strategy_suitable`.

2. `main.py`
   - Pattern: selected paths still replace missing delta with `0.5` / `-0.5` and missing theta with `0.0`.
   - Impact: monitoring posts and complex-strategy execution may present proxy Greeks as if they were live/model Greeks.
   - Fix direction: pass explicit missing flags where possible, and avoid using proxy Greeks for decision quality without annotation.
   - Status: pending. Lower priority than `module27` because the identified defaults feed monitoring/secondary construction paths rather than the primary module22 strike ranking.

3. `calculation_layer/module32_complex_strategies.py`
   - Pattern: fallback IV can be used to self-calculate missing Greeks; remaining missing values are converted to `0.0`.
   - Impact: lower than module27 because delta-based filtering usually requires delta, but net Greeks can hide missing fields.
   - Fix direction: add leg-level Greek source/missing metadata or degrade strategy output when any leg Greeks are estimated/defaulted.
   - Status: pending. Delta-filtered entry paths already require usable delta; remaining work is mostly leg-level metadata for estimated/defaulted Greeks.

## Low Risk / Already Partially Governed

1. `calculation_layer/module69_option_quote_replay_labeler.py`
   - Pattern: saved bid/ask quote replay labels generate option P/L.
   - Impact: better than underlying-only labels, but still not broker fill or assignment truth.
   - Current control: notes and lower confidence for non-live/degraded replay conditions.
   - Status: monitor. Covered by targeted replay tests.

2. `calculation_layer/module67_validation_report.py`
   - Pattern: validation report now separates target-labeled records and warns on bootstrap / underlying-only samples.
   - Impact: risk is mostly presentation/calibration interpretation, not direct data fabrication.
   - Status: monitor after labeler fix.

## Other Observations

- `module31_advanced_metrics` already preserves missing volume/open-interest availability better than the old module22 pattern and returns unavailable/degraded statuses.
- `pipeline_option_diagnostics` already reports model Greeks and model IV coverage; keep using these diagnostics as the gate for downstream scoring confidence.
- Report formatting contains many `or 0` conversions. These are lower risk when display-only, but should not feed scoring, validation, or calibration.

## Additional Finding During MU Live Scan Review

### High Risk: Module42 IV Unit Ambiguity Can Distort EV Overlay

- Location: `calculation_layer/module42_volatility_forecast.py`
- Pattern: volatility values such as `1.055` can legitimately mean 105.5% annualized IV, but the old normalization treated any value above `1.0` as percentage input and divided by 100. In the MU live report this turned about 105.6% IV into about 1.06% inside the volatility forecast component.
- Impact: the Module22 expected-value overlay can be materially distorted for high-IV names. In the MU 2026-07-17 1000 call review, the reported EV near `-$5,856/contract` was too negative because the forecast volatility input was too low after unit conversion.
- Fix: added explicit volatility normalization in Module42. Generic volatility fields now keep decimal values up to `5.0` as decimal annualized volatility, while fields explicitly named as percent are divided by 100. This preserves both `0.30` and `1.055` as valid decimal volatility, while still converting `30` and `105.5` percent-style inputs.
- Status: fixed.
- Verification:

```text
python -m pytest tests/test_module42_surface_integration.py tests/test_expected_value_engine_regime.py tests/test_module22_priority_a3.py -q
21 passed
```

## Fix Order

1. Fixed `module27` expiry scoring so missing Greeks remain explicit and do not silently become real inputs.
2. Fixed `MetaLabeler` / `UnderlyingOutcomeLabeler` so underlying-only labels do not create option-strategy `strategy_suitable` targets by default.
3. Added/adjusted tests for module27 missing Greeks and validation label target separation.
4. Review `main.py` and `module32` proxy Greek propagation after high-risk fixes pass.
5. Run targeted test suite and update this audit status.

## Verification Targets

```text
python -m pytest tests/test_module27_expiry_choice_integration.py tests/test_validation_report.py tests/test_label_recommendation_outcomes_cli.py tests/test_underlying_outcome_labeler.py -q
```

Latest run:

```text
python -m pytest tests/test_module27_expiry_choice_integration.py tests/test_underlying_outcome_labeler.py tests/test_label_recommendation_outcomes_cli.py tests/test_meta_labeler_backtester.py tests/test_validation_report.py -q
21 passed
```

Expanded run after IBKR/Greeks diagnostic checks:

```text
python -m pytest tests/test_module27_expiry_choice_integration.py tests/test_underlying_outcome_labeler.py tests/test_label_recommendation_outcomes_cli.py tests/test_meta_labeler_backtester.py tests/test_validation_report.py tests/test_ibkr_option_model_mapping.py tests/test_pipeline_option_diagnostics.py tests/test_module22_priority_a3.py -q
55 passed, 1 warning
```

If Greeks or IBKR mapping behavior is touched:

```text
python -m pytest tests/test_ibkr_option_model_mapping.py tests/test_pipeline_option_diagnostics.py tests/test_module22_priority_a3.py -q
```

## Scheduled IBKR Paper Scan

Created helper:

```text
python scripts/run_long_call_scan.py --tickers MU VZ NFLX MSFT --expiration 2026-07-17 --paper --use-ibkr
```

Outputs:

```text
output/long_call_scans/long_call_scan_*.json
output/long_call_scans/long_call_scan_*.md
output/long_call_scans/scheduled_20260612_2130.log
```

Windows scheduled task:

```text
TaskName: OptionLongCallScan_20260612_2130
Next Run Time: 2026/6/12 21:30:00
Task: D:\option_trading_system\scripts\run_long_call_scan_scheduled.bat
```
