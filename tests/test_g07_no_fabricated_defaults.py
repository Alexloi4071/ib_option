from calculation_layer.module42_volatility_forecast import VolatilityForecastEnsemble
from calculation_layer.module66_probability_calibration import ProbabilityCalibrator
from calculation_layer.module21_momentum_filter import MomentumFilter
from output_layer.report_generator import ReportGenerator


def test_g07_all_provider_inputs_unavailable_remain_unavailable(tmp_path):
    forecast = VolatilityForecastEnsemble().forecast(
        current_iv=None,
        module18={},
        volatility_surface={},
        surface_context={},
        module27={},
    )
    assert forecast['status'] == 'unavailable'
    assert forecast['forecast_volatility'] is None
    assert forecast['forecast_volatility_percent'] is None
    assert forecast['confidence'] is None

    calibration = ProbabilityCalibrator().fit([])
    assert all(bucket['calibrated_probability'] is None for bucket in calibration['buckets'].values())
    recommendation = ProbabilityCalibrator().calibrate_recommendation(
        {'strategy_name': 'Long Call', 'confidence': 'High'}, calibration
    )
    assert recommendation['calibrated_probability'] is None
    assert recommendation['calibration_status'] == 'unavailable'

    momentum = MomentumFilter().calculate('AAPL', historical_data=None)
    momentum_payload = momentum.to_dict()
    assert momentum_payload['momentum_score'] is None
    assert momentum_payload['price_momentum'] is None

    report_generator = ReportGenerator(output_dir=str(tmp_path))
    summary_text = report_generator._format_module21_momentum_filter(
        {'status': 'skipped', 'reason': 'historical data unavailable', 'momentum_score': None}
    )
    assert '動量得分: 未提供' in summary_text
    assert '預設中性' not in summary_text

    missing_score_text = report_generator._format_module21_momentum_filter(
        {'status': 'available', 'momentum_score': None, 'recommendation': 'BUY'}
    )
    assert '動量得分: 未提供' in missing_score_text
    assert '系統建議: BUY' not in missing_score_text

    generator = ReportGenerator(output_dir=str(tmp_path))
    text = generator._format_module20_fundamental_health(
        {'status': 'skipped', 'available_metrics': 0, 'required_metrics': 3,
         'missing_metrics': ['peg_ratio', 'roe', 'profit_margin']}
    )
    assert '健康分數' not in text or '未提供' in text
    assert '25' not in text
    assert '30%' not in text
