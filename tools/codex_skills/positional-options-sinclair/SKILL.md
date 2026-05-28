---
name: positional-options-sinclair
description: Distilled positional-options implementation guidance. Use when Codex changes position lifecycle, entry and exit quality, liquidity filters, adjustment logic, portfolio exposure checks, recommendation snapshots, outcome labels, or validation requirements for option recommendations.
---

# Positional Options Sinclair

Use this skill when changing the system from one-shot signal generation toward trade lifecycle tracking, execution discipline, and validation.

## Core Rules

- Treat entry quality as part of the strategy. A theoretically attractive option is not actionable when the quote is not executable.
- Track the intended lifecycle: entry, risk trigger, adjustment, exit, expiry, and post-trade label.
- Keep position sizing and exposure visible when adding new recommendation logic.
- Surface liquidity problems before payoff diagrams or theoretical edge.
- Preserve outcome labels as auditable records. Do not overwrite manually labeled data without an explicit apply path.
- Keep label method and confidence explicit, especially for underlying-only labels that do not replay option quotes or fills.
- Avoid claiming strategy improvement until validation has enough labeled records.

## Local Module Map

- `calculation_layer/strategy_recommendation.py`: recommendation gates and structure suitability.
- `calculation_layer/pipeline_option_diagnostics.py`: execution quality and quote diagnostics.
- `output_layer/option_snapshot_store.py`: snapshot and feature record storage.
- `calculation_layer/module63_feature_store.py`: feature record schema and outcome template.
- `calculation_layer/module64_meta_labeler.py`: label creation and metadata.
- `calculation_layer/module68_underlying_outcome_labeler.py`: first-pass underlying-price outcome labels.
- `scripts/label_recommendation_outcomes.py`: manual CSV and auto-underlying label workflow.

## Change Checklist

- Preserve dry-run defaults for any script that mutates snapshots.
- Require explicit `--apply` or equivalent for in-place label updates.
- Keep `strategy_suitable` as the existing binary validation target unless a deliberate migration introduces a separate target field.
- If adding outcome fields, update feature store, meta labeler, validation report, snapshot store, and tests together.
- Keep execution-quality gates ahead of structure recommendation output.

## Tests To Run

```text
python -m pytest tests/test_option_snapshot_store.py tests/test_underlying_outcome_labeler.py tests/test_label_recommendation_outcomes_cli.py tests/test_validation_report.py -q
```

If recommendation gates change too:

```text
python -m pytest tests/test_provider_degradation_governance.py tests/test_book_logic_strategy_upgrade.py -q
```
