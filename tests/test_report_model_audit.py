from output_layer.report_generator import ReportGenerator


def _summary():
    return {
        "reference_price": 100.0,
        "current_price": 100.0,
        "recommended_strategy": "Observe / Wait",
        "trade_recommendation": "NO_TRADE",
        "data_quality_status": "sufficient",
        "strategy_reason": "",
        "trade_reason": "",
        "gate_snapshot": {},
        "final_trade_plan": {"status": "NO_TRADE", "action": "WAIT"},
    }


def _canonical_context():
    return {
        "long_call": {
            "strike": 100.0,
            "expiration": "2026-12-18",
            "premium_per_share": 5.0,
            "premium_basis": "ask",
        },
        "long_put": {
            "strike": 95.0,
            "expiration": "2026-12-18",
            "premium_per_share": 3.0,
            "premium_basis": "ask",
        },
    }


def test_report_consistency_reconciles_module26_and_module27_contract_identity(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    calculations = {
        "canonical_option_context": _canonical_context(),
        "module26_long_option_analysis": {
            "long_call": {
                "status": "success",
                "input": {
                    "strike_price": 100.0,
                    "premium": 5.0,
                    "contract_expiration": "2026-12-18",
                },
            },
            "long_put": {
                "status": "success",
                "input": {
                    "strike_price": 95.0,
                    "premium": 3.0,
                    "contract_expiration": "2026-12-18",
                },
            },
        },
        "module27_multi_expiry_comparison": {
            "strategy_results": {
                "long_call": {
                    "recommendation": {"best_expiration": "2026-12-18"},
                    "expiration_details": [
                        {"expiration": "2026-12-18", "strike": 100.0, "premium": 5.0}
                    ],
                },
                "long_put": {
                    "recommendation": {"best_expiration": "2026-12-18"},
                    "expiration_details": [
                        {"expiration": "2026-12-18", "strike": 95.0, "premium": 3.0}
                    ],
                },
            }
        },
    }

    consistency = generator._evaluate_report_consistency(_summary(), calculations)

    assert consistency["reconciliation_audit"]["status"] == "PASS"
    assert consistency["reconciliation_audit"]["module26"]["status"] == "PASS"
    assert consistency["reconciliation_audit"]["module27"]["status"] == "PASS"
    assert not any("differs from canonical contract" in warning for warning in consistency["warnings"])


def test_empty_formula_and_option_evidence_is_unavailable_not_pass(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))

    consistency = generator._evaluate_report_consistency(_summary(), {}, {})

    assert consistency["formula_arithmetic_audit"]["status"] == "UNAVAILABLE"
    assert consistency["option_data_consistency_audit"]["status"] == "UNAVAILABLE"
    assert consistency["option_data_consistency_audit"]["contract_value_audit"]["status"] == "UNAVAILABLE"


def test_report_consistency_flags_stale_module26_contract_after_normalization(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    calculations = {
        "canonical_option_context": {"long_call": {
            "strike": 100.0,
            "expiration": "2026-12-18",
            "premium_per_share": 5.0,
        }},
        "module26_long_option_analysis": {"long_call": {
            "status": "success",
            "input": {
                "strike_price": 99.0,
                "premium": 5.0,
                "contract_expiration": "2026-12-18",
            },
        }},
    }

    consistency = generator._evaluate_report_consistency(_summary(), calculations)

    row = consistency["reconciliation_audit"]["module26"]["rows"][0]
    assert consistency["reconciliation_audit"]["status"] == "WARN"
    assert row["mismatches"] == ["strike"]
    assert any("Module 26 long_call differs" in warning for warning in consistency["warnings"])


def test_report_consistency_reconciles_quote_quality_counts_to_saved_option_rows(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    calls = [
        {
            "strike": 100.0, "bid": 1.0, "ask": 1.2, "mark_price": 1.1,
            "open_interest": 10, "open_interest_source": "ibkr_callOpenInterest",
            "open_interest_as_of": None, "open_interest_as_of_status": "unavailable",
            "quote_condition_available": False, "bid_exchange": "SMART",
        },
        {
            "strike": 105.0, "bid": 0.0, "ask": 0.0, "mark_price": 0.4,
            "open_interest": None, "open_interest_source": None,
            "open_interest_as_of": None, "open_interest_as_of_status": "unavailable",
            "quote_condition_available": False,
        },
    ]
    puts = [{
        "strike": 100.0, "bid": 1.5, "ask": 1.7, "mark_price": 1.6,
        "open_interest": 20, "open_interest_source": "ibkr_putOpenInterest",
        "open_interest_as_of": "2026-11-05T00:00:00Z",
        "open_interest_as_of_status": "available",
        "quote_condition_available": True, "ask_exchange": "SMART",
    }]
    raw_data = {
        "option_chain": {
            "expiration": "2026-12-18",
            "calls": calls,
            "puts": puts,
            "option_chain_quality": {
                "total_contracts": 3,
                "quote_data_count": 3,
                "two_sided_quote_count": 2,
                "mark_only_count": 1,
                "open_interest_source_count": 2,
                "open_interest_as_of_count": 1,
                "open_interest_as_of_unavailable_count": 1,
                "quote_condition_available_count": 1,
                "quote_condition_unavailable_count": 2,
                "exchange_provenance_count": 2,
                "quote_coverage_pct": 100.0,
            },
        },
    }
    calculations = {
        "module22_optimal_strike": {
            "expiration_date": "2026-12-18",
            "coverage_audit": {
                "calls": {
                    "total_contracts": 2,
                    "open_interest_as_of_count": 0,
                    "open_interest_missing_rate_pct": 50.0,
                    "open_interest_positive_rate_pct": 50.0,
                },
                "puts": {
                    "total_contracts": 1,
                    "open_interest_as_of_count": 1,
                    "open_interest_missing_rate_pct": 0.0,
                    "open_interest_positive_rate_pct": 100.0,
                },
            },
        },
    }

    consistency = generator._evaluate_report_consistency(_summary(), calculations, raw_data)

    audit = consistency["option_data_consistency_audit"]
    assert audit["status"] == "PASS"
    assert audit["source_contract_counts"]["selected_expiration"] == 3
    assert audit["checks"]
    assert not audit["mismatches"]


def test_report_consistency_warns_when_oi_as_of_summary_disagrees_with_contract_rows(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    rows = [
        {
            "strike": 100.0, "open_interest": 10,
            "open_interest_source": "ibkr_callOpenInterest",
            "open_interest_as_of": None, "open_interest_as_of_status": "unavailable",
        }
    ]
    raw_data = {"option_chain": {"calls": rows, "puts": []}}
    calculations = {
        "module22_optimal_strike": {
            "coverage_audit": {
                "calls": {"total_contracts": 1, "open_interest_as_of_count": 1},
            },
        },
    }

    consistency = generator._evaluate_report_consistency(_summary(), calculations, raw_data)

    audit = consistency["option_data_consistency_audit"]
    assert audit["status"] == "WARN"
    assert len(audit["mismatches"]) == 1
    assert audit["mismatches"][0]["field"] == "open_interest_as_of_count"
    assert audit["mismatches"][0]["expected_from_contract_rows"] == 0
    assert consistency["status"] == "WARN"
    assert any("coverage_audit.calls.open_interest_as_of_count" in item for item in consistency["warnings"])


def test_contract_value_audit_checks_iv_units_greek_lineage_and_timestamps(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    row = {
        "strike": 100.0,
        "bid": 2.0,
        "ask": 2.2,
        "mark_price": 2.1,
        "markPrice": 2.1,
        "implied_volatility_percent": 25.0,
        "implied_volatility_decimal": 0.25,
        "delta": 0.5,
        "gamma": 0.01,
        "theta": -0.1,
        "vega": 0.2,
        "theta_unit": "USD per trading day",
        "vega_unit": "USD per volatility point",
        "greeks_source_raw": "ibkr_snapshot",
        "greeks_source_raw_status": "provider_fields_missing",
        "greeks_source_effective": "local_calculator_fallback",
        "greeks_were_calculated": True,
        "raw_greeks_missing_fields": ["gamma"],
        "iv_source_effective": "local_calculator_fallback",
        "iv_source_raw": None,
        "iv_source_raw_status": "unavailable_from_provider",
        "greeks_missing_fields": [],
        "calculation_metadata": {"model": "american_crr"},
        "source_timestamp": None,
        "source_timestamp_status": "unavailable_from_ticker",
        "quote_observed_at": "2026-11-05T14:39:23+00:00",
    }
    raw_data = {
        "option_chain": {
            "expiration": "2026-12-18",
            "calls": [row],
            "puts": [],
            "option_chain_quality": {
                "total_contracts": 1,
                "quote_data_count": 1,
                "two_sided_quote_count": 1,
                "mark_only_count": 0,
                "mark_without_two_sided_quote_count": 0,
                "quote_coverage_pct": 100.0,
            },
        },
    }

    consistency = generator._evaluate_report_consistency(_summary(), {}, raw_data)

    audit = consistency["option_data_consistency_audit"]["contract_value_audit"]
    assert audit["status"] == "PASS"
    assert audit["counts"]["iv_percent_decimal_pairs"] == 1
    assert audit["counts"]["iv_conversion_mismatches"] == 0
    assert audit["counts"]["greeks_source_lineage_issues"] == 0
    assert audit["counts"]["source_timestamp_count"] == 0
    assert audit["counts"]["observation_timestamp_count"] == 1


def test_contract_value_audit_warns_on_iv_conversion_and_greek_lineage_errors(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    row = {
        "strike": 100.0,
        "bid": 2.0,
        "ask": 2.2,
        "implied_volatility_percent": 25.0,
        "implied_volatility_decimal": 0.55,
        "delta": 0.5,
        "gamma": 0.01,
        "theta": -0.1,
        "vega": 0.2,
        "theta_unit": "USD per week",
        "greeks_source_raw": "ibkr_snapshot",
        "greeks_source_raw_status": "provider_values_available",
        "greeks_source_effective": "ibkr_snapshot",
        "greeks_were_calculated": True,
        "raw_greeks_missing_fields": [],
        "calculation_metadata": {"model": "american_crr"},
    }
    raw_data = {
        "option_chain": {
            "calls": [row],
            "puts": [],
            "option_chain_quality": {"total_contracts": 1},
        },
    }

    consistency = generator._evaluate_report_consistency(_summary(), {}, raw_data)

    audit = consistency["option_data_consistency_audit"]["contract_value_audit"]
    assert audit["status"] == "WARN"
    assert audit["counts"]["iv_conversion_mismatches"] == 1
    assert audit["counts"]["greek_unit_mismatches"] == 1
    assert audit["counts"]["greeks_source_lineage_issues"] == 1
    assert consistency["status"] == "WARN"


def test_cross_model_probability_audit_labels_different_models(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    calculations = {
        "module22_optimal_strike": {
            "long_call": {
                "probability_comparison_note": "separate models",
                "top_recommendations": [{
                    "strike": 100.0,
                    "expiration": "2026-12-18",
                    "win_probability": 0.70,
                    "probability_of_touch_strike": 0.80,
                    "probability_direction_bias": "bullish",
                    "probability_direction_strength": 0.40,
                    "probability_definition": "Module 22 model POP",
                    "touch_probability_definition": "Module 22 path touch estimate",
                }],
            }
        },
        "option_candidate_comparison": {
            "current_price": 100.0,
            "scope": {
                "probability_field_definitions": {
                    "probability_of_profit_at_expiry": "contractual POP after premium",
                    "probability_of_touch_strike": "contractual path touch estimate",
                }
            },
            "candidates": [{
                "strategy": "long_call",
                "expiration": "2026-12-18",
                "strike": 100.0,
                "probability_of_profit_at_expiry": 0.40,
                "probability_of_touch_strike": 0.60,
                "model_assumptions": {"direction_bias": "bullish", "direction_strength": 0.40},
                "execution_gate": "review_required",
            }],
        },
    }

    consistency = generator._evaluate_report_consistency(_summary(), calculations)

    audit = consistency["cross_model_probability_audit"]
    assert audit["status"] == "WARN"
    assert audit["rows"][0]["status"] == "model_difference"
    assert audit["rows"][0]["probability_difference_absolute"] == 0.3
    assert audit["rows"][0]["direction_inputs_match"] is True
    assert "historical win-rate" in audit["note"]
    assert any("materially differ" in item for item in consistency["warnings"])


def test_module27_reconciles_selected_expiry_to_its_own_comparator_contract(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    calculations = {
        "canonical_option_context": {"long_call": {
            "strike": 100.0,
            "expiration": "2026-12-18",
            "premium_per_share": 5.0,
        }},
        "option_candidate_comparison": {
            "candidates": [{
                "strategy": "long_call",
                "expiration": "2027-01-15",
                "strike": 105.0,
                "entry_premium_per_share": 3.25,
                "entry_price_source": "ask",
            }]
        },
        "module27_multi_expiry_comparison": {
            "strategy_results": {
                "long_call": {
                    "recommendation": {"best_expiration": "2027-01-15"},
                    "expiration_details": [{
                        "expiration": "2027-01-15",
                        "strike": 105.0,
                        "premium": 3.25,
                    }],
                }
            }
        },
    }

    consistency = generator._evaluate_report_consistency(_summary(), calculations)

    row = consistency["reconciliation_audit"]["module27"]["rows"][0]
    assert row["status"] == "PASS"
    assert row["reconciliation_basis"] == "same_expiry_comparator_candidate"
    assert not any("Module 27 long_call differs" in warning for warning in consistency["warnings"])


def test_report_normalization_preserves_module27_multi_expiry_choice(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    calculations = {
        "canonical_option_context": {"long_call": {
            "strike": 100.0,
            "expiration": "2026-12-18",
            "premium_per_share": 5.0,
        }},
        "module27_multi_expiry_comparison": {
            "strategy_results": {
                "long_call": {
                    "recommendation": {"best_expiration": "2027-01-15", "best_premium": 3.25},
                    "expiration_details": [
                        {"expiration": "2026-12-18", "strike": 100.0, "premium": 5.0},
                        {"expiration": "2027-01-15", "strike": 105.0, "premium": 3.25},
                    ],
                }
            }
        },
    }
    raw_data = {
        "expiration_date": "2026-12-18",
        "current_price": 100.0,
        "option_chain": {"calls": [{"strike": 100.0, "ask": 5.0}]},
    }

    normalized = generator._normalize_report_calibration(calculations, raw_data=raw_data)

    module27 = normalized["module27_multi_expiry_comparison"]["strategy_results"]["long_call"]
    assert module27["recommendation"]["best_expiration"] == "2027-01-15"
    assert len(module27["expiration_details"]) == 2


def test_default_expiration_window_is_checked_and_explicit_expiry_is_exempt(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    calculations = {
        "option_candidate_comparison": {
            "scope": {"scan_mode": "explicit_expirations"},
            "coverage": {"requested_expirations": ["2026-10-30"]},
            "candidates": [],
        }
    }
    default_summary = {
        **_summary(),
        "analysis_date": "2026-10-30",
        "calendar_days_to_expiration": 0,
        "expiration_selection": {
            "mode": "default_window",
            "selected_expiration": "2026-10-30",
        },
    }

    default_audit = generator._evaluate_report_consistency(default_summary, calculations)
    assert default_audit["expiration_window_audit"]["status"] == "WARN"
    assert any("outside the required 30-to-90" in item for item in default_audit["warnings"])

    explicit_summary = {
        **default_summary,
        "expiration_selection": {"mode": "explicit_date", "selected_expiration": "2026-10-30"},
    }
    explicit_audit = generator._evaluate_report_consistency(explicit_summary, calculations)
    assert explicit_audit["expiration_window_audit"]["status"] == "PASS"
    assert not any("outside the required 30-to-90" in item for item in explicit_audit["warnings"])


def test_legacy_90_day_scan_warns_for_short_expiries_and_unknown_request_provenance(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    summary = {
        **_summary(),
        "analysis_date": "2026-10-30",
        "current_price_observed_at": "2026-10-29T19:52:43.991719+00:00",
        "calendar_days_to_expiration": 1,
        "expiration_selection": {},
    }
    calculations = {
        "option_candidate_comparison": {
            "scope": {"scan_mode": "next_90_calendar_days"},
            "coverage": {
                "requested_expirations": ["2026-10-30", "2026-11-27", "2027-01-15"]
            },
            "candidates": [],
        }
    }

    consistency = generator._evaluate_report_consistency(summary, calculations)

    audit = consistency["expiration_window_audit"]
    assert audit["status"] == "WARN"
    assert audit["caller_selection_provenance"] == "unknown"
    assert audit["out_of_window_expirations"] == [
        {"expiration": "2026-10-30", "calendar_days": 1},
        {"expiration": "2026-11-27", "calendar_days": 29},
    ]


def test_expiration_audit_lists_all_default_comparison_expiries_and_candidate_counts(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    expiries = ["2026-12-04", "2026-12-11", "2026-12-18", "2027-01-15"]
    calculations = {
        "option_candidate_comparison": {
            "scope": {
                "scan_mode": "next_30_to_90_calendar_days",
                "expiration_dates": expiries,
            },
            "coverage": {"requested_expirations": expiries},
            "candidates": [
                {"expiration": "2026-12-04"},
                {"expiration": "2026-12-04"},
                {"expiration": "2026-12-18"},
            ],
        }
    }
    summary = {
        **_summary(),
        "analysis_date": "2026-11-04",
        "calendar_days_to_expiration": 30,
        "expiration_selection": {
            "mode": "default_window",
            "selected_expiration": "2026-12-04",
        },
    }

    audit = generator._evaluate_report_consistency(summary, calculations)
    expiry_audit = audit["expiration_window_audit"]

    assert expiry_audit["selected_expiration"] == "2026-12-04"
    assert expiry_audit["comparison_expirations"] == expiries
    assert expiry_audit["candidate_counts_by_expiration"] == {
        "2026-12-04": 2,
        "2026-12-18": 1,
    }

    text = generator._format_decision_summary(
        "AAPL",
        {
            "analysis_date": "2026-11-04",
            "expiration_date": "2026-12-04",
            "calendar_days_to_expiration": 30,
            "expiration_selection": summary["expiration_selection"],
        },
        calculations,
    )
    assert "比較到期日（4 個）" in text
    assert all(expiry in text for expiry in expiries)
