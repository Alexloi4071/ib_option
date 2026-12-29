from calculation_layer.module42_volatility_forecast import VolatilityForecastEnsemble
from calculation_layer.module47_event_vol_crush import EventVolCrushAnalyzer
from output_layer.report_generator import ReportGenerator


def test_module47_pre_earnings_high_iv_penalizes_long_premium():
    analyzer = EventVolCrushAnalyzer()

    result = analyzer.analyze(
        ticker="META",
        current_price=500.0,
        earnings_date="2026-05-12",
        valuation_date="2026-05-10",
        days_to_expiration=10,
        current_iv=0.58,
        atm_iv_percent=58.0,
        option_implied_move_percent=8.0,
        historical_event_move_percent=5.0,
        underlying_type="equity",
    )

    assert result["status"] == "available"
    assert result["event_context"]["passes_through_event"] is True
    assert result["event_context"]["vol_crush_risk"] == "high"
    assert result["event_iv_richness"] == "very_rich"
    assert result["expected_crush_percent_points"] < 0
    assert result["expected_crush_basis"] == "event_timing_and_iv_heuristic"
    assert result["expected_move_context"]["move_richness"] == "rich"
    assert result["structure_suitability"]["long_premium"] == "unfavorable"
    assert result["structure_suitability"]["preferred_bias"] == "defined_risk_premium_or_wait"


def test_module47_index_underlying_has_no_equity_earnings_penalty():
    analyzer = EventVolCrushAnalyzer()

    result = analyzer.analyze(
        ticker="SPX",
        current_price=5200.0,
        earnings_date="2026-05-12",
        valuation_date="2026-05-10",
        days_to_expiration=10,
        current_iv=0.22,
        underlying_type="index",
    )

    assert result["status"] == "unavailable"
    assert result["event_context"]["has_event"] is False
    assert result["expected_crush_percent_points"] is None


def test_module42_uses_module47_event_context_when_supplied():
    event_module = EventVolCrushAnalyzer().analyze(
        ticker="META",
        current_price=500.0,
        earnings_date="2026-05-12",
        valuation_date="2026-05-10",
        days_to_expiration=10,
        current_iv=0.58,
        atm_iv_percent=58.0,
        underlying_type="equity",
    )

    result = VolatilityForecastEnsemble(forecast_horizon_days=10).forecast(
        current_iv=0.58,
        module18={"historical_volatility": 0.30},
        volatility_surface={"curve_regime": "flat", "atm_iv_percent": 58.0},
        surface_context={"atm_surface_iv": 0.55, "fit_mode": "surface"},
        current_price=500.0,
        event_volatility=event_module,
    )

    components = result["components"]
    assert components["event_volatility_context"]["vol_crush_risk"] == "high"
    assert components["event_vol_crush_module"]["model_name"] == "event_vol_crush_forward_variance_v2"
    assert components["event_vol_shift"] < 0


def test_module47_report_formatter_renders_event_sections(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))

    text = generator._format_module47_event_vol_crush(
        {
            "status": "available",
            "model_name": "event_vol_crush_v1",
            "event_context": {
                "event_type": "earnings",
                "earnings_date": "2026-05-12",
                "days_to_event": 2,
                "passes_through_event": True,
                "vol_crush_risk": "high",
            },
            "event_iv_richness": "rich",
            "expected_crush_percent_points": -8.0,
            "expected_move_context": {
                "option_implied_move_percent": 7.5,
                "historical_event_move_percent": 5.5,
                "move_richness": "rich",
            },
            "structure_suitability": {
                "long_premium": "unfavorable",
                "short_premium": "conditional",
                "defined_risk_spread": "favorable",
                "calendar_spread": "conditional",
                "preferred_bias": "defined_risk_premium_or_wait",
                "rationale": ["High event IV crush risk penalizes naked long premium."],
            },
            "notes": ["Selected expiry passes through the event window."],
        }
    )

    assert "事件波動收縮" in text
    assert "波動率收縮風險：高" in text
    assert "事件 IV 溢價：偏高" in text
    assert "買入權利金策略：不利" in text
    assert "事件 IV 偏高且預期收縮，會不利於裸買期權。" in text


def test_module47_preserves_missing_estimate_in_json_csv_and_txt(tmp_path):
    result = EventVolCrushAnalyzer().analyze(
        ticker="XYZ", earnings_date="2026-12-20", valuation_date="2026-12-10",
        days_to_expiration=5, current_iv=0.30,
    )
    assert result["expected_crush_percent_points"] is None
    assert result["expected_crush_basis"] == "not_applicable"
    assert result["event_context"]["expected_crush_bias"] is None

    generator = ReportGenerator(output_dir=str(tmp_path))
    payload = {"module47_event_vol_crush": result}
    report = generator._generate_json_report('XYZ', '2026-12-10', {}, payload)
    assert report['calculations']['module47_event_vol_crush']['expected_crush_percent_points'] is None
    csv_rows = generator._prepare_csv_rows(report['calculations'])
    assert any(row['指標'] == 'expected_crush_percent_points' and row['數值'] is None for row in csv_rows)
    text = generator._format_module47_event_vol_crush(result)
    assert '預期收縮幅度：未提供（到期前無適用事件）' in text

    legacy_payload = {"module47_event_vol_crush": {
        "status": "available", "expected_crush_percent_points": 0.0,
        "event_context": {"expected_crush_bias": 0.0},
    }}
    legacy = generator._generate_json_report('XYZ', '2026-12-10', {}, legacy_payload)
    normalized = legacy['calculations']['module47_event_vol_crush']
    assert normalized['expected_crush_percent_points'] is None
    assert normalized['expected_crush_basis'] == 'unverified_legacy'
    assert legacy_payload['module47_event_vol_crush']['expected_crush_percent_points'] == 0.0
