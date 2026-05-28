---
name: financial-ml-validation-lopez-de-prado
description: Distilled financial-ML validation guidance for this system. Use when Codex changes meta-labeling, purged cross-validation, embargo logic, leakage controls, probability calibration, validation reports, outcome labels, or confidence claims for option recommendations.
---

# Financial ML Validation Lopez De Prado

Use this skill when changing validation, labeling, calibration, or confidence logic. The priority is avoiding leakage and false confidence.

## Core Rules

- Use labels only when the outcome horizon and entry/exit basis are explicit.
- Keep meta-labeling separate from primary signal generation. Validation evaluates whether a recommendation was suitable; it should not silently rewrite the original thesis.
- Use purged cross-validation when samples overlap in time or share outcome horizons.
- Apply embargo logic when nearby observations can leak future information through overlapping labels or market state.
- Do not train or calibrate on unlabeled snapshots.
- Treat sample-size warnings as first-class output. Metrics from 5 labels are workflow checks, not evidence of robust edge.
- Preserve probability calibration as empirical calibration only. Rule-source metadata and book citations are not calibration evidence.

## Local Module Map

- `calculation_layer/module63_feature_store.py`: feature records and outcome template.
- `calculation_layer/module64_meta_labeler.py`: labeling workflow and validation target.
- `calculation_layer/module65_purged_cv_backtester.py`: purged CV and embargo behavior.
- `calculation_layer/module66_probability_calibration.py`: calibration buckets and confidence mapping.
- `calculation_layer/module67_validation_report.py`: report status, metrics, and insufficient-sample warnings.
- `scripts/validate_recommendation_improvement.py`: validation report CLI.
- `scripts/label_recommendation_outcomes.py`: manual and auto-underlying labeling CLI.

## Change Checklist

- Define the target before changing training or calibration logic. Current binary target is `strategy_suitable`.
- Add a new target field instead of redefining `strategy_suitable` casually.
- Verify unlabeled records are excluded from metrics and training.
- Verify records with overlapping horizons are purged or embargoed in evaluation.
- Keep label quality fields such as `label_method`, `label_confidence`, entry basis, and exit basis intact.
- Report insufficient labels instead of producing overconfident metrics.

## Tests To Run

```text
python -m pytest tests/test_meta_labeler_backtester.py tests/test_probability_calibration.py tests/test_validation_report.py tests/test_label_recommendation_outcomes_cli.py -q
```

If snapshot schema changes:

```text
python -m pytest tests/test_option_snapshot_store.py tests/test_underlying_outcome_labeler.py -q
```
