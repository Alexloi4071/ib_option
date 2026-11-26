from copy import deepcopy
import math

import pandas as pd
import pytest
from scipy.stats import lognorm

from calculation_layer.snapshot_model_details import build_snapshot_model_details, price_coverage_intervals
from calculation_layer.joint_option_decision import build_joint_decision


def candidate(strategy, **extra):
    return {'strategy': strategy, 'expiration': '2026-12-18', 'strike': 100,
            'time_to_expiration_years': .25, 'entry_premium_per_share': 3,
            'contract_multiplier': 100, 'price_validation_status': 'valid',
            'execution_gate': 'pass', **extra}


def test_nominal_coverage_matches_independent_lognormal_quantiles_and_stays_positive():
    rows = price_coverage_intervals(100, .30, .25)
    for row in rows:
        expected = lognorm.interval(row['nominal_coverage'], s=.15, scale=100 * math.exp(-.01125))
        assert row['lower'] == pytest.approx(expected[0])
        assert row['upper'] == pytest.approx(expected[1])
    volatile = price_coverage_intervals(100, 2, 1)[-1]
    assert volatile['lower'] > 0
    assert volatile['linear_approximation_lower'] < 0
    assert not price_coverage_intervals(100, float('inf'), .25)
    assert not price_coverage_intervals(None, .3, .25)


@pytest.mark.parametrize("use_dataframe", [False, True])
def test_same_snapshot_inputs_preserve_history_quotes_and_position_greek_signs(use_dataframe):
    candidates = [candidate(strategy, contract_identity={'conId': index + 1})
                  for index, strategy in enumerate(('long_call', 'long_put', 'short_call', 'short_put'))]
    decision = build_joint_decision(candidates, current_price=100, forecast_volatility=.3,
                                    forecast_source='test', direction_bias='bearish')
    decision['underlying_price_basis'] = {'price': 100}
    calls, puts = [], []
    for index, strategy in enumerate(('long_call', 'long_put', 'short_call', 'short_put')):
        quote = {'conId': index + 1, 'strike': 100, 'expiration': '2026-12-18',
                 'bid': 2.8, 'ask': 3, 'open_interest': 10, 'volume': None,
                 'delta': .5 if strategy.endswith('call') else -.5,
                 'gamma': .02, 'theta': -.1, 'vega': .2,
                 'implied_volatility_decimal': .25}
        (calls if strategy.endswith('call') else puts).append(quote)
    chain = {'calls': calls, 'puts': puts}
    if use_dataframe:
        chain = {side: pd.DataFrame(quotes) for side, quotes in chain.items()}
    result = {'joint_decision_by_ticker_expiry': {'TEST:2026-12-18': decision},
              'snapshots': {'TEST:2026-12-18': chain},
              'evaluation_time': '2026-11-24T14:31:23+00:00',
              'forecast_context': {'contexts': {'TEST:2026-12-18': {'components': {'current_iv': .25}}}}}
    original = deepcopy(result)

    detail = build_snapshot_model_details(result)['TEST:2026-12-18']

    for side in ('calls', 'puts'):
        original_quotes = original['snapshots']['TEST:2026-12-18'][side]
        if use_dataframe:
            pd.testing.assert_frame_equal(chain[side], original_quotes)
        else:
            assert chain[side] == original_quotes
    assert detail['additional_provider_requests'] == 0
    assert detail['price_intervals']['market_iv']['horizon_years'] == .25
    assert detail['price_intervals']['market_iv']['volatility_decimal'] == .25
    assert detail['price_intervals']['forecast']['volatility_decimal'] == .3
    lc, sc = detail['strategies']['long_call'], detail['strategies']['short_call']
    assert lc['scenarios'][-1]['payoff_per_contract'] == 1700
    assert sc['scenarios'][-1]['payoff_per_contract'] == -1700
    assert lc['greeks']['delta']['position_per_contract'] == 50
    assert sc['greeks']['delta']['position_per_contract'] == -50
    assert sc['greeks']['theta']['position_per_contract'] == 10
    assert detail['option_activity']['totals']['calls']['volume'] is None
    assert detail['option_activity']['totals']['calls']['volume_missing_count'] == 2


def test_greek_join_rejects_a_different_contract_identity():
    row = candidate('long_call', contract_identity={'conId': 99})
    decision = build_joint_decision([row], current_price=100, forecast_volatility=.3, forecast_source='test')
    decision['underlying_price_basis'] = {'price': 100}
    detail = build_snapshot_model_details({
        'joint_decision_by_ticker_expiry': {'TEST:2026-12-18': decision},
        'snapshots': {'TEST:2026-12-18': {'calls': [{'conId': 12, 'strike': 100, 'delta': .5}]}},
    })['TEST:2026-12-18']
    assert detail['strategies']['long_call']['greeks']['delta']['option_quote_value'] is None
    assert detail['strategies']['long_call']['elasticity_absolute'] is None
