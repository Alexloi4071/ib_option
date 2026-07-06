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
