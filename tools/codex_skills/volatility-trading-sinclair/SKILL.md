---
name: volatility-trading-sinclair
description: Distilled volatility-trading implementation guidance inspired by Sinclair-style forecasting, pricing, and validation discipline. Use when Codex changes variance-risk-premium logic, forecast versus market IV comparisons, event volatility, term structure, calendars, expected value overlays, or validation warnings.
---

# Volatility Trading Sinclair

Use this skill when a change treats volatility as the traded object rather than only as an option input. Keep forecasting, pricing, and validation separate.

## Core Rules

- Separate forecast volatility from priced implied volatility. A trade needs a difference between forecast and market price after costs and execution risk.
- Treat variance risk premium as regime dependent. Do not assume short volatility is always attractive.
- Use term structure when comparing expiries. Front-month, back-month, event, and calendar effects can point in different directions.
- Treat event volatility as a special regime with expected move, IV crush, and path risk.
- Use expected value overlays cautiously. EV should be an input to ranking, not a license to bypass liquidity or data-quality gates.
- Require validation before interpreting confidence as probability. Unlabeled or weak labels should produce warnings, not stronger claims.
- Keep model limits visible in reports when samples are too small or labels are low confidence.

## Local Module Map

- `calculation_layer/expected_value_engine.py`: EV overlay and regime-conditioned expected value.
- `calculation_layer/event_volatility_context.py`: event context passed across modules.
- `calculation_layer/module27_multi_expiry_comparison.py`: expiry and term-structure comparison.
- `calculation_layer/module42_volatility_forecast.py`: volatility forecast with surface context.
- `calculation_layer/module47_event_vol_crush.py`: event expected move and crush.
- `calculation_layer/module66_probability_calibration.py`: probability calibration.
- `calculation_layer/module67_validation_report.py`: validation status and sample warnings.

## Change Checklist

- Identify whether the change is forecasting volatility, pricing volatility, ranking structures, or validating outcomes.
- Keep event-vol logic separate from ordinary term-structure logic when the event dominates the expiry.
- Preserve explicit warnings for insufficient labeled samples.
- Do not tune calibration thresholds from unlabeled snapshots.
- Add tests for both rich-IV and cheap-IV cases when ranking changes.

## Tests To Run

```text
python -m pytest tests/test_expected_value_engine_regime.py tests/test_module27_expiry_choice_integration.py tests/test_module42_surface_integration.py tests/test_module47_event_vol_crush.py -q
```

For validation or calibration changes:

```text
python -m pytest tests/test_probability_calibration.py tests/test_validation_report.py tests/test_meta_labeler_backtester.py -q
```
