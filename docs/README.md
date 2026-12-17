# Documentation Index

Use the following authority order when notes disagree:

1. Current source code, tests, and runtime configuration define implemented behavior.
2. [FIX_LOG_WP0.md](FIX_LOG_WP0.md) is the consolidated implementation and handoff register. The per-task acceptance logs are in `output/verify/final-fix-v2/G-xx.log`, and task-specific `FIX_LOG_Gxx.md` files provide supporting change records where present.
3. The [Data Sources and Freshness Policy](DATA_SOURCES_AND_FRESHNESS.md) defines source roles and data-quality rules, subject to later task-specific records.
4. Progress plans, audits, reconciliation reports, and completion reports are dated evidence. Their claims apply to their recorded date unless a current register explicitly adopts them.

## Current References

| Document | Use |
| --- | --- |
| [FIX_LOG_WP0.md](FIX_LOG_WP0.md) | Consolidated implementation register and current handoff |
| G-01 through G-30 acceptance logs | V2 task scope and command results in `output/verify/final-fix-v2/`; supporting `FIX_LOG_Gxx.md` documents are linked individually where present |
| [Output artifact index](../output/INDEX.md) | Current V2 evidence, dated historical output, large artifact handling, and local-only evidence inventory |
| [Manual read-only probes](../tools/manual_probes/README.md) | Explicit mode, port validation, and timestamped evidence output |
| [Data Sources and Freshness](DATA_SOURCES_AND_FRESHNESS.md) | Provider roles, free-source limits, 15-minute rule, and quote eligibility |
| [報告與驗收資料位置](REPORT_OUTPUT_LAYOUT.md) | 股票 TXT 報告、排名及 RTH 證據資料夾的對應關係 |
| [Option Decision System Execution Plan](OPTION_DECISION_SYSTEM_EXECUTION_PLAN_2026-09-09.md) | Historical status and implementation evidence through 2026-11-19 |
| `OPTION_DECISION_SYSTEM_PROGRESS_2026-09-09.md` | Historical dated engineering handoff |
| [Finnhub Setup](FINNHUB_SETUP.md) | Local Finnhub credential and setup notes |
| `DEPLOYMENT_CHECKLIST.md` | Local deployment and operations checklist |
| `new_modules_guide.md` | Local overview of selected calculation modules |
| [G-27 implementation record](FIX_LOG_G27.md) | Encoding, configuration, and offline schema checks |
| [G-28 implementation record](FIX_LOG_G28.md) | CLI validation, path protection, atomic writes, and known regression findings |
| [G-29 implementation record](FIX_LOG_G29.md) | Web documentation claims and current usage-guide status |
| [G-30 final acceptance record](FIX_LOG_G30.md) | Full-suite result, named failures, tested commit, and output hashes |
| [Output-layer usage guide](../output_layer/USAGE_GUIDE.md) | Current report, session, and quality-gate usage |

## Dated Evidence and Archives

These documents remain useful for their specific audit or capture, but their
status claims apply to the date written in the document:

- Book audit and roadmap: `BOOK_SYSTEM_KNOWLEDGE_AUDIT_2026-05-07.md`, `BOOK_SYSTEM_FOLLOWUP_ROADMAP_2026-05-11.md`, `BOOK_SYSTEM_LANDING_STATUS_2026-05-06.md`, `book_option_knowledge_audit.md`, and `book-knowledge-skill-plan.md`.
- Implementation and rollout checkpoints: `CHANGE_AUDIT_AND_ROLLOUT_2026-04-29.md`, `COMPLETION_REPORT.md`, `implementation_report.md`, and `ROLLOUT_REMAINING_ACTIONS_2026-05-04.md`.
- Reconciliation snapshot: `OPTION_DECISION_SYSTEM_RECONCILIATION_2026-09-26.md`.
- Focused validation evidence: `IBKR_INTRADAY_VALIDATION_FINDINGS_2026-04-15.md`, `VZ_LONG_CALL_RTH_FINDINGS_2026-04-16.md`, and `PROXY_DATA_RISK_AUDIT_2026-06-12.md`.
- Dated handoffs and diagnoses: `CURRENT_WORK_SCOPE_2026-04-18.md`, `WORK_REMAINING_AND_HANDOFF_2026-05-27.md`, `OPTION_MATH_AUDIT_HANDOFF_2026-04-13.md`, and `ISSUE_DIAGNOSIS_2026-04-07.md`.
- Reference material: `ADVANCED_DATA_UTILIZATION.md`, `compliance_report.md`, `greeks_reference.md`, and `book-knowledge-skill-plan.md`. Consult runtime policy for implemented behavior.

Do not change the date or status of a historical report to make it look current.
Add a new dated entry to the authoritative current register and link its
evidence instead.

## Current read-only RTH operation

The runner requires an explicit session mode. Use exactly one of `--paper` or
`--live`, based on the session explicitly stated for that run. With no stated
session, do not connect. The command performs read-only analysis and must not
submit orders.

```text
python scripts/run_rth_option_evidence_session.py --paper --tickers NVDA --expiration 2026-12-31
```

The Paper example connects to the configured Paper Gateway when run. For a
Live session, replace `--paper` with `--live` only after that session has been
explicitly stated. Never infer a session from the Gateway's configured port.

The historical specifications are preserved under
[`archive/legacy-kiro-specs-2026-12-17/`](archive/legacy-kiro-specs-2026-12-17/).
They are archived reference material and do not define current behavior.

## Code Areas

- `data_layer/`: provider adapters, data contracts, freshness, and quote quality.
- `data_layer/finviz_integration_patch.py` is legacy documentation only; it is
  deprecated and delegates to the current `DataFetcher` if called.
- `calculation_layer/`: pricing, Greeks, volatility, strategy, risk, and ranking.
- `output_layer/`: generated report and persisted snapshot interfaces.
- `scripts/`: operational commands, probes, audits, and evidence collection.
- `tests/`: regression coverage organized by subsystem and workflow.
