import pandas as pd

from calculation_layer.module32_complex_strategies import ComplexStrategyAnalyzer


def _call_chain(multiplier=50):
    return pd.DataFrame(
        {
            'strike': [100.0, 105.0, 110.0, 115.0],
            'bid': [5.0, 2.8, 1.0, 0.3],
            'ask': [5.2, 3.0, 1.2, 0.5],
            'lastPrice': [4.0, 2.4, 2.5, 1.0],
            'markPrice': [4.5, 2.5, 2.0, 0.8],
            'delta': [0.55, 0.40, 0.20, 0.10],
            'gamma': [0.02, 0.02, 0.015, 0.01],
            'theta': [-0.05, -0.05, -0.04, -0.03],
            'vega': [0.12, 0.12, 0.10, 0.08],
            'impliedVolatility': [0.30] * 4,
            'multiplier': [multiplier] * 4,
        }
    )


def test_vertical_uses_executable_sides_actual_multiplier_and_no_delta_win_rate():
    calls = _call_chain()
    result = ComplexStrategyAnalyzer().analyze_vertical_spreads(
        calls,
        pd.DataFrame(),
        current_price=100.0,
    )['bear_call'][0]

    # Short 110 call sells at bid 1.00; long 115 call buys at ask 0.50.
    assert result.net_premium == 25.0
    assert result.max_loss == 225.0
    assert result.breakevens == [110.5]
    assert result.contract_multiplier == 50
    assert result.win_probability is None
    assert result.to_dict()['win_probability_method'] == 'unavailable_unvalidated_strategy_probability'


def test_vertical_is_withheld_when_multiplier_is_missing_or_conflicting():
    analyzer = ComplexStrategyAnalyzer()
    calls = _call_chain()
    calls.loc[calls['strike'] == 110.0, 'multiplier'] = None
    assert analyzer.analyze_vertical_spreads(calls, pd.DataFrame(), 100.0)['bear_call'] == []

    calls = _call_chain()
    calls.loc[calls['strike'] == 115.0, 'multiplier'] = 100
    assert analyzer.analyze_vertical_spreads(calls, pd.DataFrame(), 100.0)['bear_call'] == []


def test_vertical_is_withheld_for_stale_or_one_sided_quote():
    analyzer = ComplexStrategyAnalyzer()
    calls = _call_chain()
    calls.loc[calls['strike'] == 110.0, 'freshness'] = 'stale'
    assert analyzer.analyze_vertical_spreads(calls, pd.DataFrame(), 100.0)['bear_call'] == []

    calls = _call_chain()
    calls.loc[calls['strike'] == 115.0, 'ask'] = None
    assert analyzer.analyze_vertical_spreads(calls, pd.DataFrame(), 100.0)['bear_call'] == []


def test_short_leg_delta_proxy_is_not_serialized_as_iron_condor_win_probability():
    calls = _call_chain()
    puts = _call_chain()
    puts['strike'] = [85.0, 90.0, 95.0, 100.0]
    puts['delta'] = [-0.10, -0.20, -0.30, -0.40]
    result = ComplexStrategyAnalyzer().analyze_iron_condor(
        calls,
        puts,
        current_price=100.0,
    )

    if result:
        assert result[0].win_probability is None
        assert result[0].to_dict()['win_prob'] is None

