from calculation_layer.model_benchmarks import (
    reference_black_scholes,
    run_model_benchmarks,
)


def test_reference_black_scholes_has_expected_call_value():
    value = reference_black_scholes(
        stock_price=100.0,
        strike_price=105.0,
        risk_free_rate=0.045,
        time_to_expiration=0.75,
        volatility=0.27,
        option_type="call",
    )
    assert value == 8.639265692360432


def test_model_benchmark_suite_passes_without_probability_claim():
    result = run_model_benchmarks()

    assert result["status"] == "pass"
    assert result["failed_count"] == 0
    assert result["calibrated_probability_claim"] is False
    assert result["passed_count"] >= 30

    checks = {check["name"]: check for check in result["checks"]}
    assert checks["european_iv_round_trip"]["actual"] == 0.31
    assert checks["same_day_expiry_positive_before_close"]["status"] == "pass"
    assert checks["same_day_expiry_zero_after_close"]["status"] == "pass"
