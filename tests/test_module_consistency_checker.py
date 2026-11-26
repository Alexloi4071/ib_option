from output_layer.module_consistency_checker import ModuleConsistencyChecker


def test_missing_iv_recommendation_does_not_break_or_dilute_directional_check():
    result = ModuleConsistencyChecker().check_consistency(
        {
            "module18_historical_volatility": {
                "iv_rank": None,
                "iv_percentile": None,
                "iv_recommendation": None,
            },
            "module21_momentum_filter": {"momentum_score": 0.56},
            "module24_technical_direction": {
                "combined_direction": "Call",
                "confidence": "High",
                "recommendation": "technical call signal",
            },
        }
    )

    assert result.consolidated_direction == "Bullish"
    assert result.confidence == "Medium"
    assert "module18_historical_volatility" not in result.module_signals


def test_non_mapping_calculation_results_are_reported_as_neutral():
    result = ModuleConsistencyChecker().check_consistency(None)

    assert result.consolidated_direction == "Neutral"
    assert result.confidence == "Low"
    assert result.module_signals == {}
