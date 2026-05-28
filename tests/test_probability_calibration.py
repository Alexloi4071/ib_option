from calculation_layer.module63_feature_store import RecommendationFeatureStore
from calculation_layer.module64_meta_labeler import MetaLabeler
from calculation_layer.module66_probability_calibration import ProbabilityCalibrator
from output_layer.report_generator import ReportGenerator


def _labeled_record(confidence: str, suitable: bool, idx: int):
    record = RecommendationFeatureStore().build_record(
        ticker="AAPL",
        raw_data={"ticker": "AAPL", "current_price": 100.0, "expiration_date": "2026-06-18"},
        calculation_results={
            "strategy_recommendations": [
                {
                    "strategy_name": "Long Call",
                    "confidence": confidence,
                    "direction": "Bullish",
                    "suggested_strike": 100.0,
                }
            ]
        },
        analysis_timestamp=f"2026-04-{idx:02d}T10:00:00",
    )
    labeled = MetaLabeler.label_record(
        record,
        entry_price=100.0,
        exit_price=104.0 if suitable else 96.0,
    )
    labeled["outcome"]["strategy_suitable"] = suitable
    return labeled


def test_probability_calibrator_uses_empirical_bucket_when_sample_sufficient():
    records = [
        _labeled_record("High", True, 1),
        _labeled_record("High", True, 2),
        _labeled_record("High", False, 3),
        _labeled_record("High", True, 4),
        _labeled_record("High", False, 5),
    ]

    model = ProbabilityCalibrator(min_bucket_samples=5).fit(records)

    high_bucket = model["buckets"]["High"]
    assert high_bucket["sample_count"] == 5
    assert high_bucket["source"] == "empirical_bucket"
    assert high_bucket["calibrated_probability"] == 0.6


def test_probability_calibrator_sparse_bucket_uses_conservative_prior():
    records = [_labeled_record("Medium", True, 1)]

    model = ProbabilityCalibrator(min_bucket_samples=5).fit(records)
    recommendation = ProbabilityCalibrator().calibrate_recommendation(
        {"strategy_name": "Long Call", "confidence": "Medium"},
        model,
    )

    assert model["buckets"]["Medium"]["source"] == "conservative_prior"
    assert recommendation["calibration_status"] == "sparse_fallback"
    assert recommendation["calibrated_probability"] == ProbabilityCalibrator.DEFAULT_PRIORS["Medium"]


def test_probability_calibrator_reports_brier_and_curve_data():
    records = [
        _labeled_record("High", True, 1),
        _labeled_record("High", False, 2),
        _labeled_record("Medium", True, 3),
        _labeled_record("Medium", True, 4),
    ]

    model = ProbabilityCalibrator(min_bucket_samples=2).fit(records)

    diagnostics = model["diagnostics"]
    assert diagnostics["status"] == "available"
    assert diagnostics["sample_count"] == 4
    assert diagnostics["brier_score"] is not None
    assert {item["confidence"] for item in diagnostics["calibration_curve"]} == {"Medium", "High"}
    assert model["buckets"]["High"]["confidence_interval"]["lower"] >= 0.0
    assert model["buckets"]["High"]["confidence_interval"]["upper"] <= 1.0


def test_probability_calibrator_unavailable_does_not_create_false_precision():
    recommendation = ProbabilityCalibrator().calibrate_recommendation(
        {"strategy_name": "Long Call", "confidence": "High"},
        {"status": "unavailable", "buckets": {}},
    )

    assert recommendation["heuristic_confidence"] == "High"
    assert recommendation["raw_confidence_probability"] == ProbabilityCalibrator.DEFAULT_PRIORS["High"]
    assert recommendation["calibrated_probability"] is None
    assert recommendation["calibration_status"] == "unavailable"
    assert "heuristic" in recommendation["calibration_warning"]


def test_strategy_report_displays_calibrated_probability(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))

    text = generator._format_strategy_recommendations(
        [
            {
                "strategy_name": "Long Call",
                "direction": "Bullish",
                "confidence": "Medium",
                "raw_confidence_probability": 0.52,
                "calibrated_probability": 0.56,
                "calibration_status": "calibrated",
                "calibration_source": "empirical_bucket",
                "calibration_sample_count": 12,
                "calibration_confidence_interval": {"lower": 0.31, "upper": 0.77},
                "reasoning": ["Calibrated historical bucket is available"],
            }
        ]
    )

    assert "Heuristic confidence proxy: 52.00%" in text
    assert "Calibrated probability: 56.00%" in text
    assert "source=empirical_bucket" in text
    assert "n=12" in text
    assert "interval=31.00%-77.00%" in text


def test_strategy_report_displays_unavailable_calibration(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))

    text = generator._format_strategy_recommendations(
        [
            {
                "strategy_name": "Long Call",
                "direction": "Bullish",
                "confidence": "High",
                "raw_confidence_probability": 0.62,
                "calibration_status": "unavailable",
                "calibration_warning": "No labeled historical records available; confidence remains heuristic.",
            }
        ]
    )

    assert "Calibrated probability: unavailable" in text
    assert "confidence remains heuristic" in text
