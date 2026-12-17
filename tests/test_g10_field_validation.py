import math

import pandas as pd

from data_layer.data_validator import DataValidator
from data_layer.field_validation import explicit_volatility, finite_number, validate_quote_fields
from data_layer.data_fetcher import DataFetcher


def test_sentinel_values_are_unavailable_and_crossed_quote_rejected():
    for value in (-1, float('nan'), float('inf'), True):
        assert finite_number(value, minimum=0) is None
    assert validate_quote_fields({'strike': 100, 'bid': 0, 'ask': 1.5})[0] is False
    valid, errors = validate_quote_fields({'strike': 100, 'bid': 2.0, 'ask': 1.5})
    assert valid is False
    assert 'crossed_or_non_positive_quote' in errors


def test_volatility_requires_explicit_units_at_strict_boundary():
    assert explicit_volatility(0.30, 'decimal') == 0.30
    assert explicit_volatility(30.0, 'percent') == 0.30
    assert explicit_volatility(4.5, None) is None
    assert explicit_volatility(6.0, None) is None


def test_data_validator_rejects_non_ibkr_option_chain():
    calls = pd.DataFrame([{'strike': 100, 'bid': 1, 'ask': 1.2}])
    puts = pd.DataFrame([{'strike': 100, 'bid': 1, 'ask': 1.2}])
    assert DataValidator.validate_option_chain({
        'calls': calls, 'puts': puts, 'expiration': '2027-01-15', 'data_source': 'yfinance'
    }) is False


def test_fetcher_finalizer_rejects_external_chain_even_when_flagged_fallback():
    fetcher = DataFetcher.__new__(DataFetcher)
    result, error = fetcher._finalize_option_chain_result(
        {'calls': [], 'puts': [], 'expiration': '2027-01-15', 'data_source': 'RapidAPI'},
        '2027-01-15', 'RapidAPI'
    )
    assert result is None
    assert 'option_chain_source_must_be_ibkr' in error
