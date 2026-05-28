---
name: strategic-option-structures-mcmillan
description: Distilled strategic option-structure guidance for this system. Use when Codex changes strategy recommendation, covered-call or short-put logic, vertical spreads, iron condors, assignment-risk governance, structure comparators, report sections, or tests tied to McMillan-style option structure selection.
---

# Strategic Option Structures McMillan

Use this skill when changing how the system chooses among option structures. The goal is practical suitability, not merely highest theoretical score.

## Core Rules

- Treat a short put as an accumulation and assignment-risk trade. Recommend it only when assignment is acceptable, strike ownership level is defensible, and account/risk constraints are satisfied.
- Treat a covered call as stock management with capped upside. The call strike should be a level where selling the shares is acceptable.
- Use vertical spreads to control risk or reduce premium outlay. Strike width, credit or debit, liquidity, and max loss matter as much as direction.
- Require range stability and rich enough premium before favoring iron-condor style neutral trades.
- Check assignment and early-exercise risk when short options are near the money, around dividends, or close to expiry.
- Prefer defined-risk structures when tail risk, event risk, borrow pressure, or account constraints make naked short options unsuitable.
- Do not let book-derived rules increase recommendation confidence unless validation/calibration supports the confidence value.

## Local Module Map

- `calculation_layer/strategy_recommendation.py`: structure comparators and suitability gates.
- `calculation_layer/book_rule_metadata.py`: `OPT_STRAT_001` through `OPT_STRAT_005` and `OPT_EXEC_001`.
- `calculation_layer/module22_optimal_strike.py`: strike candidates used by structures.
- `calculation_layer/module27_multi_expiry_comparison.py`: expiry selection for spreads and calendars.
- `output_layer/report_generator.py`: comparator and rule-source rendering.
- `main.py`: integration of recommendation metadata into pipeline output.

## Structure Checks

For bullish comparisons:

- Compare stock, long call, short put, and defined-risk bullish spreads by payoff, required capital, IV cost, and assignment exposure.

For bearish comparisons:

- Compare short stock, long put, and bear call spread by borrow risk, premium cost, capped risk, and liquidity.

For neutral comparisons:

- Compare observe/wait, iron condor, and calendar spread by range thesis, term structure, event risk, and all-leg quote quality.

For shareholder comparisons:

- Compare buy-and-hold and covered call by upside cap, dividend timing, assignment acceptability, and income goal.

## Tests To Run

```text
python -m pytest tests/test_book_logic_strategy_upgrade.py tests/test_report_summary_consistency.py -q
```

If strike or expiry selection changes too:

```text
python -m pytest tests/test_module22_priority_a3.py tests/test_module27_expiry_choice_integration.py -q
```
