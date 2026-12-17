import json
from pathlib import Path

from output_layer.report_generator import ReportGenerator
from output_layer.report_audits import build_report_audits


def _module22_coverage(score=96.0, **overrides):
    side = {
        "total_contracts": 2,
        "market_price_coverage_pct": 100.0,
        "bid_ask_coverage_pct": 100.0,
        "open_interest_positive_rate_pct": 100.0,
        "volume_positive_rate_pct": 100.0,
        "atm_executable_count": 2,
    }
    calls = dict(side)
    puts = dict(side)
    overall = {
        "avg_market_price_coverage_pct": 100.0,
        "avg_bid_ask_coverage_pct": 100.0,
        "avg_open_interest_positive_rate_pct": 100.0,
        "avg_volume_positive_rate_pct": 100.0,
        "atm_executable_count": 4,
        "completeness_score_pct": score,
    }
    overall.update(overrides)
    return {"coverage_audit": {"calls": calls, "puts": puts, "overall": overall}}


def test_csv_keeps_final_status_and_missing_module22_values_unavailable(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    rows = generator._prepare_csv_rows({
        "report_context": {
            "final_status": "NO_TRADE",
            "execution_ready": False,
            "final_strategy": "Observe / Wait",
        },
        "module22_optimal_strike": {
            "long_call": {},
            "long_put": {"total_analyzed": None},
        },
    })

    values = {tuple(row.values())[:2]: tuple(row.values())[2] for row in rows}
    assert values[("report_context", "final_status")] == "NO_TRADE"
    assert values[("report_context", "execution_ready")] == "False"
    assert values[("module22_optimal_strike_long_call", "total_analyzed")] is None
    assert values[("module22_optimal_strike_long_call", "analysis_summary")] is None


def test_csv_percentages_include_explicit_units():
    generator = ReportGenerator(output_dir="output/test-g18")
    rows = generator._prepare_csv_rows({"metrics": {
        "probability_of_profit": 0.55,
        "volatility_percent": 55.0,
    }})

    values = {tuple(row.values())[:2]: tuple(row.values())[2] for row in rows}
    assert values[("metrics", "probability_of_profit.unit")] == "decimal probability (0 to 1)"
    assert values[("metrics", "volatility_percent.unit")] == "percentage points (100 means 100%)"


def test_module22_unknown_execution_mode_cannot_be_high_confidence(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    result = {**_module22_coverage(), "execution_mode": "unknown", "session_type": "primary"}

    completeness = generator._calculate_module22_data_completeness(result)

    assert completeness == 96.0
    assert generator._get_module22_confidence_level(completeness, result) == "Low"


def test_module22_completeness_requires_reconciled_coverage_evidence(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))

    assert generator._calculate_module22_data_completeness({"long_call": {}}) is None
    assert generator._calculate_module22_data_completeness(
        {"coverage_audit": {"overall": {"completeness_score_pct": 95.0}}}
    ) is None
    assert generator._calculate_module22_data_completeness(
        _module22_coverage(99.0)
    ) is None

    observed_zero = _module22_coverage(
        0.0,
        avg_market_price_coverage_pct=0.0,
        avg_bid_ask_coverage_pct=0.0,
        avg_open_interest_positive_rate_pct=0.0,
        avg_volume_positive_rate_pct=0.0,
        atm_executable_count=0,
    )
    for side in ("calls", "puts"):
        observed_zero["coverage_audit"][side].update({
            "market_price_coverage_pct": 0.0,
            "bid_ask_coverage_pct": 0.0,
            "open_interest_positive_rate_pct": 0.0,
            "volume_positive_rate_pct": 0.0,
            "atm_executable_count": 0,
        })
    assert generator._calculate_module22_data_completeness(observed_zero) == 0.0


def test_module22_high_confidence_requires_known_primary_session(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    result = {**_module22_coverage(), "execution_mode": "live_ready", "session_type": "unknown"}

    assert generator._get_module22_confidence_level(96.0, result) == "Low"

    result["session_type"] = "primary"
    assert generator._get_module22_confidence_level(96.0, result) == "High"


def test_final_gate_matrix_preserves_provider_evidence_as_separate_gate(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    candidate = {
        "ticker": "AAPL", "expiration": "2026-12-18", "strike": 100.0,
        "right": "C", "conId": 123, "execution_gate": "review_required",
        "execution_review_reasons": ["quote condition unavailable"],
        "gates": [{
            "gate": "provider_evidence", "passed": False, "severity": "WARNING",
        }],
    }
    matrix = generator._build_final_gate_matrix(
        {"trade_recommendation": "NO_TRADE", "final_execution_gate": {"status": "blocked"}},
        {"option_candidate_comparison": {
            "strategy_summary": {"long_call": {"best_model_candidate": candidate}}
        }},
    )

    assert matrix["strategies"]["long_call"]["execution_gate"] == "review_required"
    assert matrix["strategies"]["long_call"]["provider_evidence"] == "WARN"
    assert matrix["strategies"]["long_put"]["status"] == "UNAVAILABLE"
    assert matrix["provider_evidence_is_separate_from_execution"] is True


def test_account_identifiers_are_redacted_before_report_surfaces(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    payload = {
        "api_status": {"account": "DU1234567", "account_id": "U7654321"},
        "reason": "account DU1234567 was unavailable",
    }

    redacted = generator._redact_account_identifiers(payload)

    rendered = json.dumps(redacted, ensure_ascii=False)
    assert "DU1234567" not in rendered
    assert "U7654321" not in rendered
    assert "***REDACTED***" in rendered


def test_generated_json_csv_and_text_reports_do_not_leak_account_identifiers(tmp_path):
    class DataFetcherStub:
        @staticmethod
        def get_api_status_report():
            return {"ibkr_enabled": True, "ibkr_connected": True, "account": "DU12345678"}

    generator = ReportGenerator(output_dir=str(tmp_path))
    artifacts = generator.generate(
        "AAPL",
        "2026-12-17",
        {"current_price": 100.0, "account_evidence": {"account_id": "U87654321"}},
        {"portfolio_risk": {"ibkr_margin_snapshot": {
            "account": "DU12345678", "base_currency": "USD",
        }}},
        data_fetcher=DataFetcherStub(),
        timestamp="20261217_120000",
    )

    contents = [
        json.loads(Path(artifacts["json_file"]).read_text(encoding="utf-8")),
        Path(artifacts["csv_file"]).read_text(encoding="utf-8-sig"),
        Path(artifacts["text_file"]).read_text(encoding="utf-8-sig"),
    ]
    rendered = json.dumps(contents, ensure_ascii=False)
    assert "DU12345678" not in rendered
    assert "U87654321" not in rendered
    assert "***REDACTED***" in rendered
    assert "\u56db\u7b56\u7565\u57f7\u884c\u689d\u4ef6\u77e9\u9663" in contents[2]
    assert "\u4f9b\u61c9\u5546\u8b49\u64da" in contents[2]


def test_consistency_audit_labels_direction_and_iv_alignment_without_changing_trade_action():
    summary = {
        "recommended_strategy": "Long Call",
        "trade_recommendation": "TRADE",
        "direction": "Bearish",
        "iv_environment": "HIGH",
    }

    audits, warnings, _ = build_report_audits(summary, {}, {})

    alignment = audits["strategy_alignment_audit"]
    assert alignment["status"] == "WARN"
    assert alignment["direction_is_a_gate"] is False
    assert len(warnings) >= 2
    assert summary["trade_recommendation"] == "TRADE"
