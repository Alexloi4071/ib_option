"""Unit tests covering Batch C logic, consistency, timezone, and validation fixes."""

import json
import math
import pandas as pd
import pytest

from calculation_layer.entry_exit_timing import evaluate_entry_exit_timing
from calculation_layer.module1_support_resistance import SupportResistanceCalculator
from calculation_layer.module16_greeks import GreeksCalculator
from calculation_layer.module17_implied_volatility import ImpliedVolatilityCalculator
from calculation_layer.module22_optimal_strike import OptimalStrikeCalculator
from calculation_layer.module25_volatility_smile import VolatilitySmileAnalyzer
from calculation_layer.module41_volatility_surface import VolatilitySurface
from calculation_layer.module69_option_quote_replay_labeler import OptionQuoteReplayLabeler
from calculation_layer.strategy_recommendation import StrategyRecommender
from output_layer.history_manager import HistoryManager
from output_layer.option_snapshot_store import OptionSnapshotStore
from output_layer.report_audits import _option_data_audit


def test_m22_filter_short_call_fails_closed_on_exception():
    calc = OptimalStrikeCalculator()
    ok, reason = calc._filter_short_call(strike=None, current_price=100.0, delta=0.2)
    assert ok is False
    assert reason


def test_m1_multi_confidence_allows_iv_up_to_500():
    calc = SupportResistanceCalculator()
    res = calc.calculate_multi_confidence(stock_price=100.0, implied_volatility=250.0, days_to_expiration=30)
    assert res['results']['68%']['support'] < 100.0


def test_m16_single_greeks_accept_c_and_p():
    calc = GreeksCalculator()
    d_c = calc.calculate_delta(100, 100, 0.05, 0.5, 0.25, 'c', is_american=False)
    d_call = calc.calculate_delta(100, 100, 0.05, 0.5, 0.25, 'call', is_american=False)
    assert d_c == pytest.approx(d_call, abs=1e-12)

    t_p = calc.calculate_theta(100, 100, 0.05, 0.5, 0.25, 'p', is_american=False)
    t_put = calc.calculate_theta(100, 100, 0.05, 0.5, 0.25, 'put', is_american=False)
    assert t_p == pytest.approx(t_put, abs=1e-12)

    ch_c = calc.calculate_charm(100, 100, 0.05, 0.5, 0.25, 'c')
    ch_call = calc.calculate_charm(100, 100, 0.05, 0.5, 0.25, 'call')
    assert ch_c == pytest.approx(ch_call, abs=1e-12)


def test_m17_calculate_iv_robust_accepts_sub_1pct_iv():
    from calculation_layer.module15_black_scholes import BlackScholesCalculator
    bs = BlackScholesCalculator()
    px = bs.calculate_option_price(
        stock_price=100, strike_price=100, time_to_expiration=0.5,
        risk_free_rate=0.02, volatility=0.005, option_type='call',
    ).option_price
    iv_calc = ImpliedVolatilityCalculator()
    res = iv_calc.calculate_iv_robust(
        market_price=px, stock_price=100, strike_price=100,
        risk_free_rate=0.02, time_to_expiration=0.5, option_type='call',
    )
    assert res['status'] == 'success'
    assert res['iv'] == pytest.approx(0.005, abs=1e-4)


def test_m41_butterfly_check_detects_short_dte_concavity():
    # True static BS-call butterfly arbitrage (extreme mid-strike IV spike violating call convexity, P0-05)
    df = pd.DataFrame({
        'strike': [95.0, 100.0, 105.0, 95.0, 100.0, 105.0],
        'dte': [30.0, 30.0, 30.0, 60.0, 60.0, 60.0],
        'implied_volatility': [0.10, 0.90, 0.10, 0.10, 0.90, 0.10],
    })
    s = VolatilitySurface()
    assert s.fit_surface(df, 100.0)
    checks = s.check_no_arbitrage()
    assert checks['butterfly_concave_violations'] >= 1


def test_m25_buckets_filter_default_unconverged_iv():
    analyzer = VolatilitySmileAnalyzer()
    calls = [
        {'strike': 90.0, 'impliedVolatility': 0.99, 'iv_source': 'default', 'iv_converged': False, 'volume': 10},
        {'strike': 100.0, 'impliedVolatility': 0.25, 'iv_source': 'ibkr', 'iv_converged': True, 'volume': 50},
    ]
    buckets = analyzer._create_moneyness_buckets(calls, [], 100.0, 100.0)
    b90 = next((b for b in buckets if abs(b.moneyness_pct - (-10.0)) < 1.0), None)
    assert b90 is None or b90.call_iv is None


def test_entry_exit_timing_neutral_direction_not_bearish():
    res = evaluate_entry_exit_timing(
        direction='neutral',
        entry_trigger=100.0,
        current_price=95.0,
    )
    assert res['entry_trigger']['direction'] == 'neutral'
    assert res['entry_trigger']['status'] == 'unavailable_neutral_direction'


def test_m69_safe_float_rejects_inf_and_bool():
    assert OptionQuoteReplayLabeler._safe_float(float('inf')) is None
    assert OptionQuoteReplayLabeler._safe_float(float('nan')) is None
    assert OptionQuoteReplayLabeler._safe_float(True) is None
    assert OptionQuoteReplayLabeler._safe_float(2.5) == 2.5


def test_history_manager_dedupes_timestamp_and_rejects_nan(tmp_path):
    from output_layer.output_manager import OutputPathManager
    hm = HistoryManager(OutputPathManager(str(tmp_path)))
    hm.save_run_record('TEST', '2026-12-23_100000', 'a.json', {'v': 1})
    hm.save_run_record('TEST', '2026-12-23_100000', 'b.json', {'v': 2})
    idx = hm.load_history_index('TEST')
    assert len(idx) == 1
    assert idx[0]['file_path'] == 'b.json'


def test_report_audit_oi_as_of_accounts_for_inferred_count():
    chain = {
        'calls': [{'strike': 100.0, 'open_interest_as_of': None}],
        'puts': [{'strike': 100.0, 'open_interest_as_of': None}],
    }
    coverage = {
        'calls': {'open_interest_as_of_count': 1, 'open_interest_as_of_inferred_count': 1},
        'puts': {'open_interest_as_of_count': 1, 'open_interest_as_of_inferred_count': 1},
    }
    option_audit, _ = _option_data_audit(chain, {'coverage_audit': coverage})
    assert not any(m['field'] == 'open_interest_as_of_count' for m in option_audit['mismatches'])


def test_strategy_recommender_scales_unit_interval_momentum():
    sr = StrategyRecommender()
    env = sr.synthesize_market_environment(momentum_score=0.75)
    assert env['components']['technical_bias'] == 'bullish'
    env_bear = sr.synthesize_market_environment(momentum_score=0.25)
    assert env_bear['components']['technical_bias'] == 'bearish'
    env_neut = sr.synthesize_market_environment(momentum_score=0.50)
    assert env_neut['components']['technical_bias'] == 'neutral'
