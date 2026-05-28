---
name: option-volatility-natenberg
description: Distilled option-volatility implementation guidance inspired by Natenberg-style volatility analysis. Use when Codex changes option strike ranking, IV versus realized-vol logic, smile/skew handling, event expected-move treatment, long-premium versus short-premium decisions, or related tests in this option trading system.
---

# Option Volatility Natenberg

Use this skill when changing option-selection logic that depends on volatility, skew, surface shape, or event premium. Keep the runtime implementation based on compact system metadata and market inputs; do not make runtime analysis depend on reading book text.

## Core Rules

- Compare implied volatility with realized volatility, surface context, event risk, and term structure before treating long premium as attractive.
- Treat low-dollar premium as different from cheap volatility. A contract can be inexpensive in price while still expensive in IV.
- Prefer long calls or puts when directional edge is strong, IV cost is acceptable, and convexity is worth theta decay.
- Prefer short-premium or credit structures only when IV richness is large enough to compensate gap, assignment, liquidity, and tail risk.
- Use smile and skew dislocation when ranking strikes. Delta alone is not enough when relative IV differs materially across strikes.
- Separate expected move from IV crush around events. A large expected move does not automatically make long premium attractive if post-event vol collapse dominates.
- Treat wide bid/ask spreads, stale model Greeks, mark-only quotes, and delayed or frozen quotes as data-quality problems before interpreting volatility edge.

## Local Module Map

- `calculation_layer/module22_optimal_strike.py`: strike scoring, surface dislocation, EV overlay, event context.
- `calculation_layer/module41_volatility_surface.py`: smile/skew and surface context.
- `calculation_layer/module42_volatility_forecast.py`: volatility forecast and surface integration.
- `calculation_layer/module47_event_vol_crush.py`: event expected move and IV-crush context.
- `calculation_layer/expected_value_engine.py`: regime-conditioned expected value overlay.
- `calculation_layer/book_rule_metadata.py`: compact source metadata such as `OPT_VOL_001`, `OPT_VOL_002`, `OPT_EVENT_001`, and `OPT_SURFACE_001`.

## Change Checklist

Before editing volatility logic:

- Identify whether the change affects long premium, short premium, strike ranking, expiry ranking, or event handling.
- Preserve the distinction between explanatory rule metadata and empirical confidence. Source attribution must not raise confidence by itself.
- Require executable quote quality before recommending a tradeable option structure.
- Keep label quality explicit when validation uses bootstrap labels such as underlying-only outcomes.
- Add or update tests that cover both the favorable and unfavorable volatility regimes.

## Tests To Run

Run the narrow set first:

```text
python -m pytest tests/test_module22_priority_a3.py tests/test_module42_surface_integration.py tests/test_module47_event_vol_crush.py tests/test_expected_value_engine_regime.py -q
```

When the change touches recommendation gating or reports, also run:

```text
python -m pytest tests/test_book_logic_strategy_upgrade.py tests/test_provider_degradation_governance.py tests/test_report_summary_consistency.py -q
```
