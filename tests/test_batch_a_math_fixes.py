"""Unit tests covering every Batch A math, carry, schema, and XSP fix."""

from datetime import datetime, timezone
import math
import pytest

import main as main_module
from calculation_layer.cross_ticker_ranker import _apply_expected_value
from calculation_layer.expected_value_engine import ExpectedValueEngine
from calculation_layer.joint_option_decision import _metrics
from calculation_layer.module16_greeks import GreeksCalculator
from calculation_layer.module42_volatility_forecast import VolatilityForecastEnsemble
from calculation_layer.option_candidate_comparator import OptionCandidateComparator


def test_expected_move_uses_act365_and_explicit_percent_field():
    system = main_module.OptionsAnalysisSystem.__new__(main_module.OptionsAnalysisSystem)
    res = system._build_expected_move_context(
        current_price=100.0,
        days_to_expiry=30,
        contract_quote={'implied_volatility_percent': 30.0},
    )
    assert res['status'] == 'available'
    expected_move = 100.0 * 0.30 * math.sqrt(30.0 / 365.0)
    assert res['ranges']['68%']['move'] == pytest.approx(expected_move, abs=1e-3)

    # Explicit implied_volatility_percent <= 5.0 must stay percent (4% -> 0.04, not 4.0).
    low_iv = system._build_expected_move_context(
        current_price=100.0,
        days_to_expiry=30,
        contract_quote={'implied_volatility_percent': 4.0},
    )
    assert low_iv['iv_decimal'] == pytest.approx(0.04, abs=1e-6)
    assert low_iv['ranges']['68%']['move'] == pytest.approx(
        100.0 * 0.04 * math.sqrt(30.0 / 365.0), abs=1e-3
    )


def test_expected_value_engine_holding_horizon_applies_carry():
    engine = ExpectedValueEngine()
    base_kwargs = dict(
        current_price=100.0,
        strike=100.0,
        premium=5.0,
        option_type='call',
        strategy_type='long_call',
        days_to_expiration=60,
        annualized_volatility=0.30,
        direction_bias='neutral',
        contract_multiplier=100,
        contractual_only=True,
        holding_horizons_days=[30],
    )
    with_carry = engine.evaluate_option_trade(
        **base_kwargs, risk_free_rate=0.05, dividend_yield=0.02
    )
    zero_carry = engine.evaluate_option_trade(
        **base_kwargs, risk_free_rate=0.0, dividend_yield=0.0
    )
    h_with = with_carry['holding_horizon_scenarios'][0]
    h_zero = zero_carry['holding_horizon_scenarios'][0]
    assert h_with['valuation_method'] == 'black_scholes_with_carry'
    assert h_zero['valuation_method'] == 'black_scholes_zero_carry'
    assert h_with['expected_value_per_contract'] > h_zero['expected_value_per_contract'] + 5.0


def test_comparator_forwards_carry_and_joint_metrics_reads_iv_key():
    now_iso = datetime.now(timezone.utc).isoformat()
    contract = {
        'strike': 100.0,
        'bid': 4.9,
        'ask': 5.1,
        'mark_price': 5.0,
        'bid_size': 10,
        'ask_size': 10,
        'volume': 100,
        'open_interest': 500,
        'multiplier': 100,
        'implied_volatility_decimal': 0.30,
        'implied_volatility_percent': 30.0,
        'iv_source': 'ibkr_model_greeks',
        'greeks_source': 'ibkr_model_greeks',
        'currency': 'USD',
        'delta': 0.52,
        'gamma': 0.03,
        'theta': -0.05,
        'vega': 0.15,
        'data_source': 'ibkr',
        'market_data_type': 1,
        'outside_rth': False,
        'quote_observed_at': now_iso,
    }
    expiry_data = [{
        'expiration': '2027-02-19',
        'calendar_days': 60,
        'trading_days': 42,
        'time_to_expiration_years': 60.0 / 365.0,
        'calls': [contract],
        'puts': [],
    }]
    comp = OptionCandidateComparator()
    res_carry = comp.compare(
        expiration_data=expiry_data,
        current_price=100.0,
        risk_free_rate=0.05,
        dividend_yield=0.02,
        evaluation_time=datetime.now(timezone.utc),
    )
    res_zero = comp.compare(
        expiration_data=expiry_data,
        current_price=100.0,
        risk_free_rate=0.0,
        dividend_yield=0.0,
        evaluation_time=datetime.now(timezone.utc),
    )
    lc_carry = res_carry['candidates'][0]
    lc_zero = res_zero['candidates'][0]
    assert lc_carry['expected_value_per_contract'] > lc_zero['expected_value_per_contract'] + 5.0

    # joint_option_decision must populate market_iv_decimal & ev_at_market_iv from comparator's 'iv' key
    metrics = _metrics(lc_carry, spot=100.0, sigma=0.25)
    assert metrics['market_iv_decimal'] == pytest.approx(0.30, abs=1e-6)
    assert metrics['ev_at_market_iv'] is not None


def test_cross_ticker_ranker_passes_carry_into_ev():
    base_row = {
        'current_price': 100.0,
        'strike': 100.0,
        'entry_premium': 5.0,
        'days_to_expiration': 60,
        'multiplier': 100,
        'delta': 0.52,
        'implied_volatility_percent': 30.0,
        'realized_volatility_pct': 30.0,
        'volatility_forecast': {'status': 'available', 'forecast_volatility': 0.30, 'model_name': 'volatility_forecast_ensemble'},
        'quote_usable_for_execution': True,
        'bid': 4.9,
        'ask': 5.1,
        'entry_price_basis': 'ask',
        'currency': 'USD',
        'iv_source': 'ibkr_model_greeks',
        'greeks_source': 'ibkr_model_greeks',
        'data_source': 'ibkr',
        'market_data_type': 1,
    }
    row_carry = {**base_row, 'risk_free_rate': 0.05, 'dividend_yield': 0.02}
    row_zero = {**base_row, 'risk_free_rate': 0.0, 'dividend_yield': 0.0}
    fcst = {'status': 'available', 'forecast_volatility': 0.30, 'model_name': 'volatility_forecast_ensemble'}
    res_carry = _apply_expected_value(row_carry, {'risk_free_rate': 0.05, 'dividend_yield': 0.02, 'volatility_forecast': fcst, 'currency': 'USD', 'iv_source': 'ibkr_model_greeks'}, strategy='long_call')
    res_zero = _apply_expected_value(row_zero, {'risk_free_rate': 0.0, 'dividend_yield': 0.0, 'volatility_forecast': fcst, 'currency': 'USD', 'iv_source': 'ibkr_model_greeks'}, strategy='long_call')
    assert res_carry['diagnostic_status'] == 'available'
    assert res_zero['diagnostic_status'] == 'available'
    assert row_carry['contractual_expected_value_per_contract'] > row_zero['contractual_expected_value_per_contract'] + 5.0
    assert row_carry['diagnostic_expected_value_per_contract'] > row_zero['diagnostic_expected_value_per_contract'] + 5.0


def test_module16_all_greeks_discrete_div_rho_and_validation():
    calc = GreeksCalculator()
    divs = [(0.5, 5.0)]
    for opt_type in ('call', 'put'):
        all_g = calc.calculate_all_greeks(
            stock_price=100.0,
            strike_price=100.0,
            risk_free_rate=0.05,
            time_to_expiration=1.0,
            volatility=0.20,
            option_type=opt_type,
            is_american=False,
            discrete_dividends=divs,
        )
        single_rho = calc.calculate_rho(
            stock_price=100.0,
            strike_price=100.0,
            risk_free_rate=0.05,
            time_to_expiration=1.0,
            volatility=0.20,
            option_type=opt_type,
            is_american=False,
            discrete_dividends=divs,
        )
        assert all_g.rho == pytest.approx(single_rho, abs=1e-9)

    with pytest.raises(ValueError):
        calc.calculate_all_greeks(
            stock_price=100.0, strike_price=100.0, risk_free_rate=0.05,
            time_to_expiration=1.0, volatility=0.20, option_type='call',
            is_american=False, discrete_dividends=[(0.5, -5.0)],
        )
    with pytest.raises(ValueError):
        calc.calculate_all_greeks(
            stock_price=100.0, strike_price=100.0, risk_free_rate=0.05,
            time_to_expiration=1.0, volatility=0.20, option_type='call',
            is_american=False, discrete_dividends=[(0.5, 120.0)],
        )
    with pytest.raises(ValueError):
        calc.calculate_vega(
            stock_price=100.0, strike_price=100.0, risk_free_rate=0.05,
            time_to_expiration=1.0, volatility=0.20,
            is_american=False, discrete_dividends=[(0.5, -5.0)],
        )


def test_module42_reads_m25_atm_iv_and_m27_curve_regime():
    res = VolatilityForecastEnsemble(30).forecast(
        current_iv=0.30,
        module18={'historical_volatility': 0.25},
        volatility_surface={'atm_iv': 28.0},  # actual M25.to_dict() key
        module27={'volatility_curve_context': {'curve_regime': 'inverted'}},
    )
    assert res['components']['smile_anchor'] == pytest.approx(0.28, abs=1e-6)
    assert res['components']['curve_regime'] == 'inverted'
    assert res['components']['expiry_bias'] < 0


def test_main_has_no_xsp_missing_index_lists():
    from pathlib import Path
    src = Path(main_module.__file__).read_text(encoding='utf-8')
    assert "['SPX', 'VIX', 'NDX', 'RUT', 'DJX']" not in src
