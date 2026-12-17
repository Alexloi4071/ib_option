from calculation_layer.module63_feature_store import RecommendationFeatureStore
from calculation_layer.module64_meta_labeler import MetaLabeler
from calculation_layer.module67_validation_report import (
    VALIDATION_SCHEMA_VERSION,
    RecommendationValidationReport,
)


def _record(day: int, confidence: str, suitable: bool, ev: float, gate_status=None):
    store = RecommendationFeatureStore()
    record = store.build_record(
        ticker="AAPL",
        raw_data={
            "ticker": "AAPL",
            "current_price": 100.0 + day,
            "expiration_date": "2026-06-18",
            "days_to_expiration": 30,
        },
        calculation_results={
            "strategy_recommendations": [
                {
                    "strategy_name": "Long Call",
                    "confidence": confidence,
                    "direction": "Bullish",
                    "suggested_strike": 100.0 + day,
                    "execution_gate_status": gate_status,
                    "calibrated_probability": {"High": 0.8, "Medium": 0.5, "Low": 0.2}[confidence],
                }
            ],
            "module22_optimal_strike": {
                "long_call": {
                    "top_recommendations": [
                        {
                            "strike": 100.0 + day,
                            "expected_value_per_contract": ev,
                        }
                    ]
                }
            },
        },
        analysis_timestamp=f"2026-04-{day:02d}T10:00:00",
    )
    labeled = MetaLabeler.label_record(
        record,
        entry_price=100.0,
        exit_price=104.0 if suitable else 96.0,
        max_price=106.0 if suitable else 101.0,
        min_price=99.0 if suitable else 94.0,
        label_timestamp=f"2026-04-{day + 1:02d}T10:00:00",
    )
    labeled["outcome"]["strategy_suitable"] = suitable
    labeled["outcome"]["expiry_quality"] = "good" if suitable else "poor"
    return labeled


def test_validation_report_builds_metrics_and_unknowns():
    records = [
        _record(1, "High", True, 20.0),
        _record(2, "High", True, 18.0),
        _record(3, "Medium", False, -5.0, gate_status="blocked"),
        _record(4, "Low", False, -8.0),
        _record(5, "Medium", True, 12.0),
    ]

    report = RecommendationValidationReport(min_samples=3).build_report(records, sample_id="unit_fixture")

    assert report["schema_version"] == VALIDATION_SCHEMA_VERSION
    assert report["status"] == "available"
    assert report["sample"]["labeled_records"] == 5
    assert report["sample"]["target_labeled_records"] == 5
    assert report["metrics"]["strategy_precision"]["value"] == 0.6
    assert report["metrics"]["expiry_choice_quality"]["sample_count"] == 5
    assert report["metrics"]["ev_rank_correlation"]["status"] == "available"
    assert report["metrics"]["calibrated_confidence_quality"]["raw_heuristic_brier"] is not None
    assert report["purged_cv_backtest"]["status"] == "available"
    assert report["purged_cv_backtest"]["predictive_model_evaluated"] is False
    assert report["calibration_model"]["diagnostic_scope"] == "in_sample_descriptive"
    assert report["metrics"]["calibrated_confidence_quality"]["out_of_sample_validated"] is False
    assert "overall" in report["improvement_summary"]


def test_validation_report_marks_insufficient_labeled_sample():
    report = RecommendationValidationReport(min_samples=3).build_report(
        [_record(1, "High", True, 20.0)],
        sample_id="too_small",
    )

    assert report["status"] == "insufficient_labeled_samples"
    assert any("below" in item for item in report["unknowns"])


def test_validation_report_requires_target_labeled_records_for_available_status():
    no_target = _record(1, "High", True, 20.0)
    no_target["outcome"]["strategy_suitable"] = None

    report = RecommendationValidationReport(min_samples=1).build_report(
        [no_target],
        sample_id="no_target",
    )

    assert report["sample"]["labeled_records"] == 1
    assert report["sample"]["target_labeled_records"] == 0
    assert report["status"] == "insufficient_labeled_samples"
    assert report["calibration_model"]["status"] == "unavailable"
    assert report["purged_cv_backtest"]["status"] == "unavailable"


def test_validation_precision_parses_false_string_as_negative():
    record = _record(1, "High", True, 20.0)
    record["outcome"]["strategy_suitable"] = "false"

    metric = RecommendationValidationReport._strategy_precision([record])

    assert metric["status"] == "available"
    assert metric["sample_count"] == 1
    assert metric["value"] == 0.0


def test_validation_report_excludes_not_applicable_expiry_quality_and_flags_bootstrap_labels():
    record = _record(1, "High", True, 20.0)
    record["outcome"]["label_method"] = "auto_underlying"
    record["outcome"]["expiry_quality"] = "not_applicable"

    report = RecommendationValidationReport(min_samples=1).build_report(
        [record],
        sample_id="bootstrap",
    )

    assert report["status"] == "available"
    assert report["label_quality"]["status"] == "bootstrap"
    assert report["sample"]["target_label_methods"] == {"auto_underlying": 1}
    assert report["metrics"]["expiry_choice_quality"]["status"] == "unavailable"
    assert any("underlying-price labels only" in item for item in report["unknowns"])


def test_validation_report_flags_option_quote_replay_as_not_actual_fill():
    record = _record(1, "High", True, 20.0)
    record["outcome"]["label_method"] = "option_quote_replay"

    report = RecommendationValidationReport(min_samples=1).build_report(
        [record],
        sample_id="quote_replay",
    )

    assert report["sample"]["target_label_methods"] == {"option_quote_replay": 1}
    assert any("do not prove actual broker fills" in item for item in report["unknowns"])


def test_validation_report_writes_markdown_and_json(tmp_path):
    validator = RecommendationValidationReport(min_samples=1)
    report = validator.build_report([_record(1, "High", True, 20.0)], sample_id="write_fixture")

    json_path = validator.write_report(report, tmp_path / "report.json")
    md_path = validator.write_report(report, tmp_path / "report.md")

    assert "report.json" in json_path
    assert "report.md" in md_path
    markdown = (tmp_path / "report.md").read_text(encoding="utf-8")
    written_json = (tmp_path / "report.json").read_text(encoding="utf-8")
    assert "Book-System Validation Report" in markdown
    assert "do not measure option-contract P/L" in markdown
    assert '"interpretation_notice"' in written_json
