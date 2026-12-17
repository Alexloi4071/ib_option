# G-30 Final Acceptance — PARTIAL

Date: 2026-12-17

## Tested scope

The full offline pytest suite was run against code commit `8847dd931b506de4adb300834edfbd1fa9374a82` after G-28 corrections and G-29 documentation verification.

## Result

**PARTIAL — 50 failed, 1388 passed, 1 skipped, 6 warnings in 256.66s (0:04:16).** The console capture, including every traceback and failed test identifier, is preserved in [G-30-pytest.log](../output/verify/final-fix-v2/G-30-pytest.log). Line endings are normalized to LF and only trailing spaces and tabs are stripped. Its SHA-256 is `76b7d2123f973243aebc00bfb62485ced6ce16ef4287b37fb0f9540caeeaaf3f`.

The failures are grouped by module:

- `tests/test_assignment_risk_priority_a1.py` — 2 failures
- `tests/test_dividend_aware_iv.py` — 3 failures
- `tests/test_entry_exit_timing.py` — 6 failures
- `tests/test_final_trade_plan.py` — 8 failures
- `tests/test_g07_no_fabricated_defaults.py` — 1 failure
- `tests/test_joint_option_decision.py` — 5 failures
- `tests/test_module25_volatility_smile.py` — 1 failure
- `tests/test_option_candidate_comparator.py` — 6 failures
- `tests/test_report_summary_consistency.py` — 14 failures
- `tests/test_scanner_phase7_workflow.py` — 1 failure
- `tests/test_strike_selection_report.py` — 1 failure
- `tests/test_us_option_governance.py` — 2 failures

The failed test identifiers are:

- `tests/test_assignment_risk_priority_a1.py::test_module22_short_call_outputs_assignment_penalty_fields`
- `tests/test_assignment_risk_priority_a1.py::test_report_summary_exposes_assignment_score_and_carry_note`
- `tests/test_dividend_aware_iv.py::test_module22_analyzes_markprice_only_snapshot_chain`
- `tests/test_dividend_aware_iv.py::test_module22_marks_ranking_outputs_as_heuristic_proxies`
- `tests/test_dividend_aware_iv.py::test_module22_analyzes_bid_ask_only_frozen_chain`
- `tests/test_entry_exit_timing.py::test_entry_triggers_use_strategy_direction[long_call-above-triggered]`
- `tests/test_entry_exit_timing.py::test_entry_triggers_use_strategy_direction[long_put-below-waiting]`
- `tests/test_entry_exit_timing.py::test_entry_triggers_use_strategy_direction[short_put-above-triggered]`
- `tests/test_entry_exit_timing.py::test_entry_triggers_use_strategy_direction[short_call-below-waiting]`
- `tests/test_entry_exit_timing.py::test_short_assignment_penalty_reduces_ev_for_both_signs[-500.0--600.0-1.2]`
- `tests/test_entry_exit_timing.py::test_short_assignment_penalty_reduces_ev_for_both_signs[500.0-400.0-0.8]`
- `tests/test_final_trade_plan.py::test_summary_builds_unified_trade_plan_for_directional_long_put`
- `tests/test_final_trade_plan.py::test_summary_keeps_trade_plan_levels_when_execution_is_blocked`
- `tests/test_final_trade_plan.py::test_summary_builds_covered_call_plan_with_shareholder_context`
- `tests/test_final_trade_plan.py::test_covered_call_without_valid_bid_blocks_trade_and_omits_payoff`
- `tests/test_final_trade_plan.py::test_summary_carries_module27_alternate_expiration_into_final_trade_plan`
- `tests/test_final_trade_plan.py::test_approved_review_terms_are_applied_to_final_trade_plan`
- `tests/test_final_trade_plan.py::test_trade_recommendation_is_blocked_by_timing_and_portfolio_risk`
- `tests/test_final_trade_plan.py::test_time_stop_uses_selected_expiration_over_other_expiry_dte`
- `tests/test_g07_no_fabricated_defaults.py::test_g07_all_provider_inputs_unavailable_remain_unavailable`
- `tests/test_joint_option_decision.py::test_joint_report_and_summary_keep_the_same_contract_and_covered_risk`
- `tests/test_joint_option_decision.py::test_independent_no_joint_candidate_uses_report_strategy_results_without_short_circuit`
- `tests/test_joint_option_decision.py::test_independent_no_joint_candidate_without_strategy_results_is_explicit_no_trade`
- `tests/test_joint_option_decision.py::test_report_summary_keeps_independent_no_candidate_as_no_trade`
- `tests/test_joint_option_decision.py::test_complete_report_summary_uses_joint_contract_when_legacy_strategy_disagrees`
- `tests/test_module25_volatility_smile.py::test_unconverged_iv_does_not_create_a_ranked_contract`
- `tests/test_option_candidate_comparator.py::test_short_legs_require_explicit_assignment_authorization_and_deliverable`
- `tests/test_option_candidate_comparator.py::test_authorized_short_put_can_pass_only_with_standard_deliverable`
- `tests/test_option_candidate_comparator.py::test_quote_without_live_or_freshness_evidence_is_review_required_not_actionable`
- `tests/test_option_candidate_comparator.py::test_recent_live_ibkr_observation_without_provider_asof_can_pass_freshness_gate`
- `tests/test_option_candidate_comparator.py::test_provider_evidence_defects_are_review_required_until_all_three_resolve`
- `tests/test_option_candidate_comparator.py::test_comparator_keeps_reference_below_intrinsic_as_review_diagnostic`
- `tests/test_report_summary_consistency.py::test_live_report_generator_final_gates_names_h1_and_h2`
- `tests/test_report_summary_consistency.py::test_non_trade_json_reclassifies_internal_actions_as_diagnostic_only`
- `tests/test_report_summary_consistency.py::test_module28_sizing_is_unavailable_when_user_capital_was_not_supplied`
- `tests/test_report_summary_consistency.py::test_report_summary_uses_final_strategy_recommendation`
- `tests/test_report_summary_consistency.py::test_report_consistency_warns_when_observe_summary_ignores_directional_trade_candidate`
- `tests/test_report_summary_consistency.py::test_report_consistency_accepts_blocked_candidate_with_critical_option_data`
- `tests/test_report_summary_consistency.py::test_summary_requires_executable_strike_before_trade_ready`
- `tests/test_report_summary_consistency.py::test_summary_uses_module32_iron_condor_structure_when_available`
- `tests/test_report_summary_consistency.py::test_summary_demotes_unexecutable_iron_condor_to_observe_wait`
- `tests/test_report_summary_consistency.py::test_summary_arbitration_promotes_executable_directional_trade_candidate`
- `tests/test_report_summary_consistency.py::test_summary_observe_wait_explicitly_states_directional_blocker`
- `tests/test_report_summary_consistency.py::test_summary_non_observe_strategy_still_carries_directional_blocker_context`
- `tests/test_report_summary_consistency.py::test_module22_formatter_uses_clean_text_layout`
- `tests/test_report_summary_consistency.py::test_module22_formatter_does_not_default_missing_scores_to_pass`
- `tests/test_scanner_phase7_workflow.py::test_phase7_workflow_preserves_screening_and_ibkr_provenance`
- `tests/test_strike_selection_report.py::test_strike_selection_report_separates_reference_decision_and_market_context`
- `tests/test_us_option_governance.py::test_summary_downgrades_trade_when_short_american_leg_has_high_assignment_risk`
- `tests/test_us_option_governance.py::test_decision_summary_text_shows_us_option_convention_and_assignment_sections`

The failures span legacy Module 22/ranking fixtures, assignment-risk expectations, entry timing, final trade-plan summaries, report consistency, candidate execution gates, one scanner provenance check, and report formatting. They were not suppressed or removed. The suite therefore does not establish an overall PASS or validated empirical win rates.

## Paper and web acceptance

The only skipped test is the opt-in Paper Gateway smoke test in `tests/test_full_analysis_smoke_test.py`. This run had no explicit Paper-session statement, so it did not connect to IBKR. M-09 remains `web not used — deferred`, and no browser or WCAG acceptance was performed.

## Related checks

- G-28 atomic-write, checkpoint, and saved-RTH audit regression: 65 passed, 0 failed, 2 third-party deprecation warnings.
- `compileall` over `data_layer`, `output_layer`, `calculation_layer`, `scripts`, and `tests`: passed.
- G-29 claim search, usage-guide link checks, CLI `--help`, and `git diff --check`: passed.
- The initial full-suite diagnostic at `71884f9` exposed two G-28 regressions. Both were corrected, and the final full run is at corrected code commit `8847dd9`.
- G-01 through G-29 acceptance logs are present. Their commit/base references resolve in the Git object database and no task log contains a `pending commit` placeholder.

## Artifact hashes

- `G-28.log`: `f9581f121ebf90ba337f1d69bd437bb76b170e70e069f6b08b07d5d2b631231f`
- `G-29.log`: `8a928cf0c241716cb3fbe09a4ccbfe746ba1552aa8409fde4c9f227b488a30c7`
- `G-30-pytest.log`: `76b7d2123f973243aebc00bfb62485ced6ce16ef4287b37fb0f9540caeeaaf3f`
