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


def test_post4_checks_short_and_long_delta_separately_and_leaves_shell_posts_unassessed():
    calculator = MonitoringPostsCalculator()
    base = dict(stock_price=100, option_premium=5, iv=20, open_interest=1000,
                volume=200, bid_ask_spread=.1, atr=2, vix=20)
    for delta in (-.15, -.12, .10):
        short = calculator.calculate(**base, delta=delta)
        assert short.post4_delta_status == 'OK 正常'
        assert short.post_details['post4']['value'] == delta
        assert short.post_details['post4']['absolute_delta'] == abs(delta)

    long = calculator.calculate(**base, delta=-.50, position_side='long')
    low_delta = calculator.calculate(**base, delta=-.12, position_side='long')
    missing = calculator.calculate(**base, delta=None, position_side='long')
    assert long.post4_delta_status == 'OK 正常'
    assert low_delta.post4_delta_status == '! 警報'
    assert low_delta.total_alerts == long.total_alerts + 1
    assert missing.to_dict()['delta'] is None
    assert missing.post4_delta_status == '未評估'
    assert '缺比較基準' in missing.post1_stock_price_status
    assert '缺比較基準' in missing.post2_option_premium_status
    assert 'post1' not in missing.post_details
    assert 'post2' not in missing.post_details
