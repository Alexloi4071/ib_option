# Documentation Index

Use the following authority order when notes disagree:

1. Current source code, tests, and runtime configuration define implemented behavior.
2. The current-status block at the top of the [Option Decision System Execution Plan](OPTION_DECISION_SYSTEM_EXECUTION_PLAN_2026-09-09.md) is the project's current implementation register.
3. The [Data Sources and Freshness Policy](DATA_SOURCES_AND_FRESHNESS.md) defines source and quote-age gates.
4. Progress, reconciliation, audit, and completion reports are dated evidence. They describe their capture date and are not automatically current.

## Current References

| Document | Use |
| --- | --- |
| [Data Sources and Freshness](DATA_SOURCES_AND_FRESHNESS.md) | Provider roles, free-source limits, 15-minute rule, and quote eligibility |
| [報告與驗收資料位置](REPORT_OUTPUT_LAYOUT.md) | 股票 TXT 報告、排名及 RTH 證據資料夾的對應關係 |
| [Option Decision System Execution Plan](OPTION_DECISION_SYSTEM_EXECUTION_PLAN_2026-09-09.md) | Current status block plus detailed dated implementation and acceptance register |
| `OPTION_DECISION_SYSTEM_PROGRESS_2026-09-09.md` | Local dated engineering handoff; verify date before treating as current |
| [Finnhub Setup](FINNHUB_SETUP.md) | Local Finnhub credential and setup notes |
| `DEPLOYMENT_CHECKLIST.md` | Local deployment and operations checklist |
| `new_modules_guide.md` | Local overview of selected calculation modules |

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

## Code Areas

- `data_layer/`: provider adapters, data contracts, freshness, and quote quality.
- `data_layer/finviz_integration_patch.py` is legacy documentation only; it is
  deprecated and delegates to the current `DataFetcher` if called.
- `calculation_layer/`: pricing, Greeks, volatility, strategy, risk, and ranking.
- `output_layer/`: generated report and persisted snapshot interfaces.
- `scripts/`: operational commands, probes, audits, and evidence collection.
- `tests/`: regression coverage organized by subsystem and workflow.
