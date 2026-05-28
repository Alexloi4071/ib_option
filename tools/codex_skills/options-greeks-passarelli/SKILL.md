---
name: options-greeks-passarelli
description: Distilled option Greeks implementation guidance. Use when Codex changes delta band selection, gamma/theta/vega scoring, Greek reliability checks, stale model-Greek handling, long versus short premium tradeoffs, or execution-quality gates in this option trading system.
---

# Options Greeks Passarelli

Use this skill when a change depends on option Greeks or the reliability of Greek inputs. Greeks are decision inputs, not a substitute for quote quality, event context, or validation.

## Core Rules

- Use delta as both exposure proxy and strike-selection input, but keep strategy-specific delta bands explicit.
- Treat gamma as path-risk and acceleration exposure. Short gamma needs stronger liquidity, event, and risk controls.
- Treat theta as earned or paid decay depending on structure. High theta is not automatically good if gap or assignment risk dominates.
- Treat vega as volatility exposure. Long premium needs a reason to own vega; short premium needs a reason to sell it with controlled tail risk.
- Degrade or block recommendations when Greeks come from stale, model-only, delayed, frozen, or mark-only quotes.
- Avoid combining Greeks from inconsistent timestamps or different market data types without surfacing a warning.
- Keep Greek scoring explainable in reports so the user can see whether the structure is directional, decay-driven, volatility-driven, or mixed.

## Local Module Map

- `calculation_layer/module16_greeks.py`: base Greek calculations.
- `calculation_layer/module22_optimal_strike.py`: Greek-aware strike ranking.
- `calculation_layer/strategy_recommendation.py`: structure selection and execution-quality gates.
- `calculation_layer/pipeline_option_diagnostics.py`: quote and model-data diagnostics.
- `data_layer/ibkr_client.py`: IBKR model Greeks, quote fields, and market data type.
- `calculation_layer/book_rule_metadata.py`: `OPT_VOL_001`, `OPT_EXEC_001`, and strategy-specific rule metadata.

## Change Checklist

- Confirm each Greek input has a source and timestamp quality path.
- Preserve separate treatment for calls and puts when sign conventions matter.
- Do not rank high theta ahead of unacceptable bid/ask spread, low open interest, or delayed quotes.
- Add tests where stale or degraded Greeks reduce recommendation quality.
- Update report wording if the Greek score becomes more or less important in structure comparison.

## Tests To Run

```text
python -m pytest tests/test_ibkr_option_model_mapping.py tests/test_pipeline_option_diagnostics.py tests/test_provider_degradation_governance.py tests/test_module22_priority_a3.py -q
```

When recommendations or report sections change:

```text
python -m pytest tests/test_book_logic_strategy_upgrade.py tests/test_report_summary_consistency.py -q
```
