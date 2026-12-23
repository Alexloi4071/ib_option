"""Unit tests covering every Batch B data-ingestion, cache TTL, sentinel, and unit fix."""

from datetime import datetime, timedelta, timezone
import json
import math
from types import SimpleNamespace
from unittest.mock import Mock
import pandas as pd
import pytest

from calculation_layer.option_candidate_comparator import OptionCandidateComparator
from calculation_layer.volatility_units import decimal_vol
from data_layer.data_fetcher import DataFetcher
from data_layer.ibkr_client import IBKRClient
from output_layer.option_snapshot_store import OptionSnapshotStore


def test_volatility_units_rejects_bool():
    assert decimal_vol(True) is None
    assert decimal_vol(False) is None
    assert decimal_vol(0.35) == pytest.approx(0.35)


def test_ibkr_finite_number_and_valid_price_sentinels():
    client = IBKRClient.__new__(IBKRClient)
    for bad in (None, True, False, float('nan'), float('inf'), float('-inf'), 1.7976931348623157e308, -1.797e308):
        assert client._finite_ibkr_number(bad) is None
    assert client._is_valid_price(0.0) is False
    assert client._is_valid_price(-1.0) is False
    assert client._is_valid_price(float('nan')) is False
    assert client._is_valid_price(1.7976931348623157e308) is False
    assert client._is_valid_price(1.25) is True

    # _greeks_are_stable rejects DBL_MAX
    assert client._greeks_are_stable(
        {'delta': 1e308, 'gamma': 0.01, 'theta': -0.02, 'vega': 0.1},
        {'delta': 1e308, 'gamma': 0.01, 'theta': -0.02, 'vega': 0.1},
    ) is False
    # _validate_underlying_price rejects NaN
    assert client._validate_underlying_price(float('nan'), 100.0)['valid'] is False
    assert client._validate_underlying_price(1.797e308, 100.0)['valid'] is False


def test_option_snapshot_store_mid_and_normalize_ratio():
    assert OptionSnapshotStore._compute_mid_price(0.0, 2.0) is None
    assert OptionSnapshotStore._compute_mid_price(5.0, 2.0) is None
    assert OptionSnapshotStore._compute_mid_price(2.0, 4.0) == pytest.approx(3.0)

    # Decimal IV > 100% (1.25) must NOT be divided by 100 into 0.0125
    assert OptionSnapshotStore._normalize_ratio(1.25) == pytest.approx(1.25)
    assert OptionSnapshotStore._normalize_ratio(1.25, explicit_unit='decimal') == pytest.approx(1.25)
    assert OptionSnapshotStore._normalize_ratio(42.0) == pytest.approx(0.42)
    # Explicit percent handles yields < 1%
    assert OptionSnapshotStore._normalize_ratio(0.42, explicit_unit='percent') == pytest.approx(0.0042)


def test_comparator_percent_iv_cap_matches_500_percent():
    iv, status, _ = OptionCandidateComparator._resolve_contract_volatility(
        {'implied_volatility_percent': 420.0}
    )
    assert status == 'explicit_percent'
    assert iv == pytest.approx(4.2)


def test_merge_with_priority_keeps_dividend_rate_and_unit_atomic():
    fetcher = DataFetcher.__new__(DataFetcher)
    # Stale target orphan unit must NOT stick to source rate lacking unit
    merged = fetcher._merge_with_priority(
        {'dividend_rate': None, 'dividend_rate_unit': 'percent'},
        {'dividend_rate': 0.50, 'dividend_rate_unit': None},
    )
    assert merged['dividend_rate'] == 0.50
    assert merged['dividend_rate_unit'] is None

    # Key order in source (unit before rate=None) must NOT leave orphan unit
    merged2 = fetcher._merge_with_priority(
        {'ticker': 'AAPL'},
        {'dividend_rate_unit': 'percent', 'dividend_rate': None},
    )
    assert merged2.get('dividend_rate') is None
    assert merged2.get('dividend_rate_unit') is None

    # Valid pair copies atomically
    merged3 = fetcher._merge_with_priority(
        {'ticker': 'KO'},
        {'dividend_rate_unit': 'annual_per_share', 'dividend_rate': 2.04},
    )
    assert merged3['dividend_rate'] == 2.04
    assert merged3['dividend_rate_unit'] == 'annual_per_share'


def test_fred_disk_cache_rejects_unparseable_and_expired_timestamps(tmp_path):
    fetcher = DataFetcher.__new__(DataFetcher)
    cache_file = tmp_path / 'risk_free_rate_fred.json'
    fetcher._risk_free_rate_cache_file = cache_file

    # Unparseable timestamp must be rejected (return None)
    cache_file.write_text(json.dumps({'rate': 4.25, 'timestamp': 'not-a-date'}), encoding='utf-8')
    assert fetcher._load_cached_risk_free_rate() is None

    # Expired UTC timestamp (>24h) must be rejected
    old_ts = (datetime.now(timezone.utc) - timedelta(hours=30)).isoformat()
    cache_file.write_text(json.dumps({'rate': 4.25, 'timestamp': old_ts}), encoding='utf-8')
    assert fetcher._load_cached_risk_free_rate() is None

    # Fresh UTC timestamp succeeds
    fresh_ts = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
    cache_file.write_text(json.dumps({'rate': 4.35, 'timestamp': fresh_ts}), encoding='utf-8')
    assert fetcher._load_cached_risk_free_rate() == pytest.approx(4.35)


def test_iv_validation_handles_empty_calls_for_puts_and_non_converged_iv():
    fetcher = DataFetcher.__new__(DataFetcher)
    fetcher.iv_calculator = Mock()
    fetcher.iv_calculator.calculate_implied_volatility.return_value = SimpleNamespace(
        implied_volatility=None, converged=False, iterations=50
    )
    fetcher.get_option_chain = Mock(return_value={
        'calls': pd.DataFrame(),
        'puts': pd.DataFrame([{'strike': 100.0, 'impliedVolatility': 32.5, 'bid': 4.9, 'ask': 5.1}]),
    })
    fetcher.get_stock_info = Mock(return_value={'current_price': 100.0})
    fetcher.get_option_pricing_rate = Mock(return_value={'rate_decimal': 0.04})
    fetcher._get_option_expiration_context = Mock(return_value={
        'calendar_days_to_expiration': 30, 'time_to_expiration_years': 30.0 / 365.0
    })
    fetcher.get_dividend_yield = Mock(return_value=0.02)
    fetcher._record_fallback = Mock()
    fetcher._record_api_failure = Mock()

    res = fetcher.get_implied_volatility_with_validation(
        ticker='TEST', strike=100.0, option_type='P', expiration='2027-02-19'
    )
    assert res is not None
    assert res['api_iv'] == pytest.approx(32.5)
    assert res['recommended_iv'] == pytest.approx(32.5)
    assert res['converged'] is False
    # Verify dividend_yield was passed into the IV solver
    _, kwargs = fetcher.iv_calculator.calculate_implied_volatility.call_args
    assert kwargs['dividend_yield'] == pytest.approx(0.02)
