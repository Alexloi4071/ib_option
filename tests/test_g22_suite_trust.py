from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import pytest

from calculation_layer.american_option_pricer import AmericanOptionPricer
from calculation_layer.model_benchmarks import run_model_benchmarks
from data_layer.data_fetcher import DataFetcher
from main import OptionsAnalysisSystem
from test_full_analysis_smoke_test import _assert_complete_smoke_result


def test_ticker_validation_calls_production_validator_without_a_stub():
    fetcher = DataFetcher.__new__(DataFetcher)

    for ticker in ('AAPL', 'BRK.B', 'BRK-A', 'GOOGL'):
        assert fetcher._validate_ticker(ticker) is True
    for ticker in ('', '.AAPL', '-AAPL', 'AAPL.', 'AAPL-', 'AAPL;DROP', 'A' * 11):
        assert fetcher._validate_ticker(ticker) is False


def test_preferred_non_atm_strike_is_kept_and_not_replaced_by_atm():
    from datetime import datetime, timezone

    observed_at = datetime.now(timezone.utc).isoformat()
    quote = {
        'bid': 1.0,
        'ask': 1.2,
        'bid_size': 10,
        'ask_size': 10,
        'market_data_type': 1,
        'quote_observed_at': observed_at,
    }
    system = object.__new__(OptionsAnalysisSystem)
    result = system._build_strategy_expiration_entry(
        expiration_payload={
            'expiration': '2027-01-15',
            'days': 30,
            'calls': [
                {'strike': 100.0, **quote},
                {'strike': 105.0, **quote},
            ],
            'puts': [],
        },
        strategy_key='long_call',
        preferred_strike=105.0,
        current_price=100.0,
    )

    assert result['atm_call']['strike'] == 105.0
    assert result['atm_call']['selection_source'] == 'preferred_strike'
    assert result['atm_call']['entry_price'] == 1.2
    assert result['atm_call']['entry_price_basis'] == 'ask'


def test_smoke_validator_rejects_missing_or_unreached_required_module27():
    with pytest.raises(AssertionError, match='analysis_results'):
        _assert_complete_smoke_result({'status': 'success', 'analysis_results': {}})

    modules = {
        name: {} for name in (
            'module1_support_resistance', 'module2_fair_value',
            'module15_black_scholes', 'module16_greeks',
        )
    }
    modules['module27_multi_expiry_comparison'] = {'status': 'skipped'}
    with pytest.raises(AssertionError):
        _assert_complete_smoke_result({'status': 'success', 'analysis_results': modules})

    modules['module27_multi_expiry_comparison'] = {
        'status': 'success', 'expirations_analyzed': 1,
    }
    _assert_complete_smoke_result({'status': 'success', 'analysis_results': modules})


def test_order_safety_source_scan_excludes_installed_vendor_trees():
    from test_g04_order_safety import _production_python_files

    for path in _production_python_files():
        parts = path.parts
        assert not any(part == 'option' or part.startswith('.venv') or part.startswith('venv') for part in parts)


def test_independent_benchmark_detects_a_perturbed_production_option_pricer(monkeypatch):
    monkeypatch.setattr(
        AmericanOptionPricer,
        'calculate_american_price',
        lambda *args, **kwargs: SimpleNamespace(
            american_price=0.0,
            european_price=0.0,
            early_exercise_premium=0.0,
        ),
    )

    result = run_model_benchmarks()
    failed_names = {check['name'] for check in result['checks'] if check['status'] == 'fail'}

    assert result['status'] == 'fail'
    assert 'american_call_no_dividend_crr_convergence' in failed_names


def test_independent_benchmark_detects_a_perturbed_production_european_pricer(monkeypatch):
    from calculation_layer.module15_black_scholes import BlackScholesCalculator

    original = BlackScholesCalculator.calculate_option_price
    def perturbed(self, *args, **kwargs):
        return replace(
            original(self, *args, **kwargs),
            option_price=original(self, *args, **kwargs).option_price + 1.0,
        )
    monkeypatch.setattr(
        BlackScholesCalculator,
        'calculate_option_price',
        perturbed,
    )

    result = run_model_benchmarks()
    failed_names = {check['name'] for check in result['checks'] if check['status'] == 'fail'}

    assert result['status'] == 'fail'
    assert 'european_call_no_dividend' in failed_names
    assert 'european_put_no_dividend' in failed_names


def test_explicit_percent_iv_flows_into_pricer_with_the_expected_scale():
    from calculation_layer.model_benchmarks import reference_black_scholes
    from calculation_layer.module15_black_scholes import BlackScholesCalculator

    contract = {'implied_volatility_percent': 30.0}
    volatility = OptionsAnalysisSystem._option_iv_decimal(contract)
    assert volatility == pytest.approx(0.30)
    expected = reference_black_scholes(
        stock_price=100, strike_price=105, risk_free_rate=0.04,
        time_to_expiration=0.5, volatility=0.30, option_type='call',
    )
    observed = BlackScholesCalculator().calculate_option_price(
        stock_price=100, strike_price=105, risk_free_rate=0.04,
        time_to_expiration=0.5, volatility=volatility, option_type='call',
    ).option_price
    assert observed == pytest.approx(expected, abs=1e-10)


def test_report_account_fixture_is_synthetic_and_consistent(synthetic_account_id):
    assert synthetic_account_id.startswith('DU')
    assert synthetic_account_id == 'DU00000000'
