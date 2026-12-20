from types import SimpleNamespace

import pytest

from calculation_layer.module25_volatility_smile import VolatilitySmileAnalyzer
from calculation_layer.module22_optimal_strike import OptimalStrikeCalculator

FROZEN_TEST_NOW = '2026-01-05T10:00:00-05:00'
pytestmark = pytest.mark.usefixtures('frozen_clock')


def test_volatility_smile_reports_valid_data_points_on_success():
    analyzer = VolatilitySmileAnalyzer()

    option_chain = {
        'calls': [
            {'strike': 90.0, 'impliedVolatility': 32.0},
            {'strike': 100.0, 'impliedVolatility': 30.0},
            {'strike': 110.0, 'impliedVolatility': 31.0},
        ],
        'puts': [
            {'strike': 90.0, 'impliedVolatility': 35.0},
            {'strike': 100.0, 'impliedVolatility': 30.0},
            {'strike': 110.0, 'impliedVolatility': 29.0},
        ],
    }

    result = analyzer.analyze_smile(
        option_chain=option_chain,
        current_price=100.0,
        time_to_expiration=30 / 365,
    )

    assert result.data_quality == 'sufficient'
    assert result.valid_data_points == 6


def test_volatility_smile_skips_quote_only_contracts_instead_of_inventing_iv():
    analyzer = VolatilitySmileAnalyzer()

    options = [
        {'strike': 98.0, 'bid': 16.75, 'ask': 17.15, 'markPrice': 16.95},
        {'strike': 99.0, 'implied_volatility_percent': 5.18},
        {'strike': 100.0, 'implied_volatility_decimal': 0.2888},
        {'strike': 101.0, 'impliedVolatility': 30.0},
    ]

    ivs = analyzer._extract_iv_data(options, 'put')

    assert 98.0 not in ivs
    assert ivs[99.0] == 0.0518
    assert ivs[100.0] == 0.2888
    assert ivs[101.0] == 0.30


def test_module22_preserves_insufficient_volatility_smile_result():
    calc = OptimalStrikeCalculator()

    option_chain = {
        'calls': [
            {'strike': 100.0, 'impliedVolatility': 30.0},
        ],
        'puts': [
            {'strike': 100.0, 'impliedVolatility': None},
        ],
    }

    result = calc._analyze_volatility_smile(
        option_chain=option_chain,
        current_price=100.0,
        time_to_expiration=30 / 365,
    )

    assert result is not None
    assert result['data_quality'] == 'insufficient'
    assert result['atm_iv'] is None
    assert result['valid_data_points'] == 1


def test_smile_interpolates_iv_at_signed_25_delta_without_moneyness_proxy():
    chain = {
        'calls': [
            {'strike': 100, 'delta': .5, 'implied_volatility_decimal': .3},
            {'strike': 102, 'delta': .3, 'implied_volatility_decimal': .24},
            {'strike': 105, 'delta': .2, 'implied_volatility_decimal': .28},
            {'strike': 112, 'delta': .05, 'implied_volatility_decimal': .4},
        ],
        'puts': [
            {'strike': 98, 'delta': -.3, 'implied_volatility_decimal': .32},
            {'strike': 95, 'delta': -.2, 'implied_volatility_decimal': .34},
            {'strike': 88, 'delta': -.05, 'implied_volatility_decimal': .47},
        ],
    }
    analyzer = VolatilitySmileAnalyzer()
    result = analyzer.analyze_smile(chain, 100, 30 / 365).to_dict()
    assert result['skew_25delta'] == pytest.approx(7)
    assert result['skew_25delta_status'] == 'available'

    chain['puts'].pop(0)
    result = analyzer.analyze_smile(chain, 100, 30 / 365).to_dict()
    assert result['skew_25delta'] is None
    assert result['skew_25delta_status'] == 'missing_delta_bracket'


def test_smile_with_empty_chain_has_no_atm_iv_or_skew():
    result = VolatilitySmileAnalyzer().analyze_smile({}, 100, 30 / 365).to_dict()
    assert result['atm_iv'] is None
    assert result['skew'] is None
    assert result['data_quality'] == 'insufficient'
    assert result['data_quality_reason']


def test_unconverged_iv_does_not_create_a_ranked_contract(monkeypatch):
    calc = OptimalStrikeCalculator()
    solver = SimpleNamespace(calculate_implied_volatility=lambda **kwargs: SimpleNamespace(
        converged=False, implied_volatility=5.0,
    ))
    monkeypatch.setattr(calc, '_get_iv_calculator', lambda: solver)
    quote = {'strike': 100, 'bid': 2.0, 'ask': 2.1, 'openInterest': 150, 'volume': 50,
             'bid_size': 2, 'ask_size': 2, 'market_data_type': 1,
             'data_source': 'IBKR option snapshot', 'exchange': 'CBOE',
             'quote_condition': 'firm', 'quote_condition_available': True,
             'quote_observed_at': '2026-01-05T15:00:00+00:00',
             'observed_at': '2026-01-05T15:00:00+00:00',
             'iv_source': 'default', 'implied_volatility_decimal': .30}
    result = calc.analyze_strikes('TEST', 100, {'calls': [quote], 'puts': []}, 'long_call', 30)

    assert result['best_strike'] is None
    assert result['unavailable_iv'] == [{'strike': 100, 'iv': None, 'reason': 'iv_inversion_not_converged'}]
