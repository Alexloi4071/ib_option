from types import SimpleNamespace

import pandas as pd
import pytest

from output_layer.report_generator import ReportGenerator

FROZEN_TEST_NOW = '2026-04-18T10:00:00-04:00'
pytestmark = pytest.mark.usefixtures('frozen_clock')


def _build_generator(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    generator._get_direction_judgment = lambda calculation_results: ('Bearish', 'High', 'test direction')
    generator._get_iv_environment = lambda calculation_results: ('HIGH', 'test iv')
    generator.consistency_checker.check_consistency = lambda calculation_results: SimpleNamespace(
        conflicts=[],
        consolidated_direction='Bearish',
        confidence='High',
        adopted_modules=[],
        adoption_reason='ok',
    )
    return generator


def test_summary_adds_us_option_market_convention_and_hv_proxy_warning(tmp_path):
    generator = _build_generator(tmp_path)
    generator._get_trade_recommendation = lambda direction, confidence, iv_env, calculation_results, recommended_strategy=None: (
        'TRADE',
        'base trade ok',
    )

    historical_iv = pd.Series([0.24, 0.25, 0.26], dtype=float)
    historical_iv.attrs['historical_iv_details'] = {
        'mode': 'hv_proxy',
        'source': 'yfinance_historical_price_hv30_proxy',
        'supports_iv_rank': False,
        'message': 'Do not compute IV Rank/Percentile from a 30-day HV proxy.',
    }

    raw_data = {
        'ticker': 'META',
        'analysis_date': '2026-04-18',
        'current_price': 600.0,
        'implied_volatility': 35.0,
        'days_to_expiration': 30,
        'calendar_days_to_expiration': 61,
        'dividend_yield': 0.003,
        'discrete_dividends': [{'amount': 0.53, 'ex_date': '2026-05-15'}],
        'ex_dividend_date': '2026-05-15',
    }
    calculation_results = {
        'strategy_recommendations': [
            {
                'strategy_name': 'Long Call',
                'confidence': 'High',
                'reasoning': ['test reasoning'],
            }
        ],
        'module18_historical_volatility': {
            'historical_iv': historical_iv,
        },
        'module1_support_resistance_multi': {
            'results': {'68%': {'support': 580.0, 'resistance': 620.0}},
            'days_to_expiration': 30,
        },
        'module22_optimal_strike': {
            'execution_mode': 'live',
            'session_type': 'regular',
            'long_call': {
                'top_recommendations': [
                    {'strike': 600.0, 'composite_score': 88.0, 'reason': 'test strike'}
                ]
            },
        },
    }

    summary = generator._build_report_summary(raw_data, calculation_results)
    market = summary['analysis_governance']['market_convention']

    assert market['underlying_type'] == 'equity'
    assert market['option_style'] == 'american'
    assert market['historical_iv_mode'] == 'hv_proxy'
    assert market['supports_iv_rank'] is False
    assert any('proxy' in warning.lower() for warning in market['warnings'])


def test_summary_downgrades_trade_when_short_american_leg_has_high_assignment_risk(
    tmp_path, attach_valid_joint_candidate
):
    generator = _build_generator(tmp_path)
    generator._get_trade_recommendation = lambda direction, confidence, iv_env, calculation_results, recommended_strategy=None: (
        'TRADE',
        'base trade ok',
    )

    raw_data = {
        'ticker': 'META',
        'analysis_date': '2026-04-18',
        'current_price': 110.0,
        'implied_volatility': 32.0,
        'days_to_expiration': 5,
        'calendar_days_to_expiration': 5,
        'ex_dividend_date': '2026-04-20',
    }
    calculation_results = {
        'strategy_recommendations': [
            {
                'strategy_name': 'Short Call',
                'confidence': 'High',
                'reasoning': ['test reasoning'],
            }
        ],
        'module18_historical_volatility': {},
        'module1_support_resistance_multi': {
            'results': {'68%': {'support': 100.0, 'resistance': 120.0}},
            'days_to_expiration': 5,
        },
        'module22_optimal_strike': {
            'execution_mode': 'live',
            'session_type': 'regular',
            'short_call': {
                'top_recommendations': [
                    {
                        'strike': 100.0,
                        'mark_price': 10.05,
                        'last_price': 10.05,
                        'bid': 10.0,
                        'ask': 10.1,
                        'composite_score': 84.0,
                        'reason': 'test strike',
                    }
                ]
            },
        },
    }
    attach_valid_joint_candidate(
        calculation_results, strategy='short_call', expiration='2026-04-23',
        strike=100.0, bid=10.0, ask=10.1,
    )

    summary = generator._build_report_summary(raw_data, calculation_results)
    assignment_risk = summary['diagnostic_risk_analysis']['assignment_risk']

    assert assignment_risk['level'] == 'High'
    assert assignment_risk['early_exercise_relevant'] is True
    assert summary['trade_recommendation'] == 'CAUTION'
    assert 'assignment' in summary['trade_reason'].lower()
    assert summary['final_trade_plan']['execution_ready'] is False


def test_decision_summary_text_shows_us_option_convention_and_assignment_sections(
    tmp_path, attach_valid_joint_candidate
):
    generator = _build_generator(tmp_path)
    generator._get_trade_recommendation = lambda direction, confidence, iv_env, calculation_results, recommended_strategy=None: (
        'TRADE',
        'base trade ok',
    )

    raw_data = {
        'ticker': 'META',
        'analysis_date': '2026-04-18',
        'current_price': 110.0,
        'implied_volatility': 32.0,
        'days_to_expiration': 5,
        'calendar_days_to_expiration': 5,
        'ex_dividend_date': '2026-04-20',
    }
    calculation_results = {
        'strategy_recommendations': [
            {
                'strategy_name': 'Short Call',
                'confidence': 'High',
                'reasoning': ['test reasoning'],
            }
        ],
        'module18_historical_volatility': {},
        'module1_support_resistance_multi': {
            'results': {'68%': {'support': 100.0, 'resistance': 120.0}},
            'days_to_expiration': 5,
        },
        'module22_optimal_strike': {
            'execution_mode': 'live',
            'session_type': 'regular',
            'short_call': {
                'top_recommendations': [
                    {
                        'strike': 100.0,
                        'mark_price': 10.05,
                        'last_price': 10.05,
                        'bid': 10.0,
                        'ask': 10.1,
                        'composite_score': 84.0,
                        'reason': 'test strike',
                    }
                ]
            },
        },
    }
    attach_valid_joint_candidate(
        calculation_results, strategy='short_call', expiration='2026-04-23',
        strike=100.0, bid=10.0, ask=10.1,
    )

    text = generator._format_decision_summary('META', raw_data, calculation_results)

    assert '美股期權慣例：' in text
    assert '期權形式：美式' in text
    assert 'H2' in text
