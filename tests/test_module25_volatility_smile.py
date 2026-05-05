from calculation_layer.module25_volatility_smile import VolatilitySmileAnalyzer
from calculation_layer.module22_optimal_strike import OptimalStrikeCalculator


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
