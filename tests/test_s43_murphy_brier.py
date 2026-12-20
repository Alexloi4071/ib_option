import math

from calculation_layer.module66_probability_calibration import ProbabilityCalibrator


def test_s43_murphy_decomposition_and_not_calibrated_verdict():
    records = []
    # High confidence: 8/10 wins; Low confidence: 2/10 wins (total 20 < 30 isotonic threshold)
    for idx in range(10):
        records.append({
            "features": {"final_recommendation": {"confidence": "High"}},
            "outcome": {"strategy_suitable": idx < 8},
        })
        records.append({
            "features": {"final_recommendation": {"confidence": "Low"}},
            "outcome": {"strategy_suitable": idx < 2},
        })
    cal = ProbabilityCalibrator(min_bucket_samples=5, isotonic_min_samples=30)
    model = cal.fit(records)
    diag = model["diagnostics"]
    assert diag["status"] == "available"
    assert diag["calibration_verdict"] == "not_calibrated"
    murphy = diag["murphy_decomposition"]
    # Verify identity: Brier = REL - RES + UNC
    assert math.isclose(diag["brier_score"], murphy["brier_check"], abs_tol=1e-5)
    assert math.isclose(murphy["uncertainty"], 0.25, abs_tol=1e-6)
    assert murphy["resolution"] > 0
    assert murphy["brier_skill_score"] is not None and murphy["brier_skill_score"] > 0
