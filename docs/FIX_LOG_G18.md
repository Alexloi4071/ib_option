# G-18 report consistency and evidence surface

G-18 was implemented on the V2 branch with no Gateway connection and no trading operation. The focused report, gate, export, formula, and saved-audit regression set passed **103 tests, 0 failed, 4 warnings across the two focused runs** after the implementation was committed. The 11 pre-existing failures in `tests/test_report_summary_consistency.py` were reproduced unchanged on the G-17 baseline and remain outside this task.

Changes include the following.

- CSV rows preserve `None` for missing Module 22 values and add explicit units for decimal probabilities and percentage-point metrics.
- JSON, CSV, and TXT continue to use the normalized report snapshot and share the final status. The TXT decision summary includes a four-strategy gate matrix with execution status and provider-evidence status kept separate.
- Module 22 coverage is calculated only when both call and put coverage records, component percentages, ATM executable counts, and the reported score reconcile. Unknown or non-primary execution sessions cannot receive a high computability label. The label is explicitly a data-coverage/computability level, not a trading confidence or win rate.
- Direction and IV-versus-premium-style differences are reported as consistency warnings. Direction remains assessment-only and does not become a selection gate.
- Account identifiers are redacted before JSON, CSV, or TXT output. Account values are never used as a visible report identifier.
- Technical reference-range take-profit and stop-loss levels are labeled as heuristic references when they are used.

Evidence command:

```text
python -m pytest tests/test_g18_report_consistency.py tests/test_g03_final_gates.py tests/test_report_model_audit.py tests/test_option_decision_report.py tests/test_option_candidate_report.py -q --tb=short
python -m pytest tests/test_report_formula_audit.py tests/test_saved_rth_acceptance_audit.py tests/test_saved_option_data_audit.py tests/test_rth_repair_batch_audit.py -q --tb=short
```

The focused runs were offline. The full repository suite remains a G-30 activity.
