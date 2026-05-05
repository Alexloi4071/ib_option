from calculation_layer.module14_monitoring_posts import MonitoringPostsCalculator


def test_post4_note_matches_non_otm_delta_alert():
    calculator = MonitoringPostsCalculator()

    result = calculator.calculate(
        stock_price=100.0,
        option_premium=5.0,
        iv=35.0,
        delta=0.55,
        open_interest=200,
        volume=50,
        bid_ask_spread=0.1,
        atr=2.0,
        vix=20.0,
        expiration_date='2026-06-18',
        calculation_date='2026-04-09',
    )

    assert result.post4_delta_status == '! 警報'
    assert '深度價外' not in result.post_details['post4']['note']
    assert '建議區間' in result.post_details['post4']['note']
