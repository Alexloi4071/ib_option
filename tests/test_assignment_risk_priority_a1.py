from datetime import datetime, timezone
from types import SimpleNamespace

import pandas as pd
import pytest

from calculation_layer.module22_optimal_strike import OptimalStrikeCalculator
from calculation_layer.module29_short_option_analysis import ShortOptionAnalyzer
from calculation_layer.module32_complex_strategies import ComplexStrategyAnalyzer
from output_layer.report_generator import ReportGenerator

FROZEN_TEST_NOW = '2026-04-18T10:00:00-04:00'
pytestmark = pytest.mark.usefixtures('frozen_clock')


def _build_report_generator(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    generator._get_direction_judgment = lambda calculation_results: ('Bearish', 'High', 'test direction')
    generator._get_iv_environment = lambda calculation_results: ('HIGH', 'test iv')
    generator._get_trade_recommendation = lambda direction, confidence, iv_env, calculation_results, recommended_strategy=None: (
        'TRADE',
        'base trade ok',
    )
    generator.consistency_checker.check_consistency = lambda calculation_results: SimpleNamespace(
        conflicts=[],
        consolidated_direction='Bearish',
        confidence='High',
        adopted_modules=[],
        adoption_reason='ok',
    )
    return generator


def _build_priority_a1_call_chain():
    calls = [
        {
            'strike': 100.0,
            'markPrice': 10.05,
            'bid': 10.0,
            'ask': 10.1,
            'volume': 250,
            'openInterest': 900,
            'delta': 0.20,
            'gamma': 0.02,
            'theta': -0.08,
            'vega': 0.12,
            'impliedVolatility': 35.0,
        },
        {
            'strike': 105.0,
            'markPrice': 7.2,
            'bid': 7.1,
            'ask': 7.3,
            'volume': 250,
            'openInterest': 900,
            'delta': 0.10,
            'gamma': 0.015,
            'theta': -0.05,
            'vega': 0.10,
            'impliedVolatility': 35.0,
        },
        {
            'strike': 115.0,
            'markPrice': 1.5,
            'bid': 1.4,
            'ask': 1.6,
            'volume': 250,
            'openInterest': 900,
            'delta': 0.20,
            'gamma': 0.011,
            'theta': -0.04,
            'vega': 0.09,
            'impliedVolatility': 35.0,
        },
        {
            'strike': 120.0,
            'markPrice': 0.8,
            'bid': 0.7,
            'ask': 0.9,
            'volume': 250,
            'openInterest': 900,
            'delta': 0.10,
            'gamma': 0.008,
            'theta': -0.03,
            'vega': 0.08,
            'impliedVolatility': 35.0,
        },
    ]
    puts = [
        {
            'strike': 100.0,
            'markPrice': 0.8,
            'bid': 0.7,
            'ask': 0.9,
            'volume': 250,
            'openInterest': 900,
            'delta': -0.20,
            'gamma': 0.01,
            'theta': -0.03,
            'vega': 0.08,
            'impliedVolatility': 35.0,
        },
        {
            'strike': 95.0,
            'markPrice': 0.4,
            'bid': 0.3,
            'ask': 0.5,
            'volume': 250,
            'openInterest': 900,
            'delta': -0.10,
            'gamma': 0.008,
            'theta': -0.02,
            'vega': 0.07,
            'impliedVolatility': 35.0,
        },
    ]
    for contract in calls + puts:
        contract['multiplier'] = 100
        contract['bid_size'] = 10
        contract['ask_size'] = 10
        contract['market_data_type'] = 1
        contract['data_source'] = 'IBKR option snapshot'
        contract['exchange'] = 'CBOE'
        contract['quote_condition'] = 'firm'
        contract['quote_condition_available'] = True
        contract['quote_condition_source'] = 'ibkr_ticker'
        contract['quote_observed_at'] = datetime.now(timezone.utc).isoformat()
        contract['observed_at'] = contract['quote_observed_at']
    return {'calls': calls, 'puts': puts}


def test_module29_structures_assignment_risk_with_ex_dividend_context():
    analyzer = ShortOptionAnalyzer()

    risk = analyzer.assess_assignment_risk(
        stock_price=110.0,
        strike_price=100.0,
        premium=10.05,
        days_to_expiration=5,
        option_type='call',
        option_style='american',
        underlying_type='equity',
        ex_dividend_date='2026-04-20',
        valuation_date='2026-04-18',
    )

    assert risk['level'] == 'High'
    assert risk['assignment_risk_level'] == 'High'
    assert risk['assignment_risk_score'] > 0
    assert risk['assignment_penalty'] > 0
    assert risk['ex_dividend_risk'] == 'High'
    assert risk['deep_itm_early_exercise_risk'] in {'Medium', 'High'}
    assert 'exercise' in risk['carry_vs_exercise_note'].lower()


def test_module22_short_call_outputs_assignment_penalty_fields():
    calc = OptimalStrikeCalculator()
    option_chain = _build_priority_a1_call_chain()

    result = calc.analyze_strikes(
        ticker='META',
        current_price=110.0,
        option_chain=option_chain,
        strategy_type='short_call',
        days_to_expiration=5,
        iv_rank=62.0,
        risk_free_rate=0.04,
        dividend_yield=0.0,
        option_style='american',
        underlying_type='equity',
        ex_dividend_date='2026-04-20',
        valuation_date='2026-04-18',
    )

    analyzed_by_strike = {item['strike']: item for item in result['analyzed_strikes']}
    # Symmetric _filter_short_call excludes ITM short calls (strike <= spot) from ranking.
    assert 100.0 not in analyzed_by_strike
    assert 105.0 not in analyzed_by_strike
    otm_call = analyzed_by_strike[115.0]

    assert 'assignment_risk_level' in otm_call
    assert 'assignment_risk_score' in otm_call
    assert 'assignment_penalty' in otm_call
    assert isinstance(otm_call.get('assignment_risk'), dict)
    assert 'assignment_penalty' in result['top_recommendations'][0]


def test_module32_bear_call_spread_includes_short_leg_assignment_summary():
    analyzer = ComplexStrategyAnalyzer()
    option_chain = _build_priority_a1_call_chain()
    calls_df = pd.DataFrame(option_chain['calls'])
    puts_df = pd.DataFrame(option_chain['puts'])

    results = analyzer.analyze_vertical_spreads(
        calls_df,
        puts_df,
        current_price=110.0,
        days_to_expiration=5,
        risk_free_rate=0.04,
        dividend_yield=0.0,
        option_style='american',
        underlying_type='equity',
        ex_dividend_date='2026-04-20',
        valuation_date='2026-04-18',
    )

    bear_call = results['bear_call'][0].to_dict()

    assert bear_call['assignment_risk_level'] in {'Medium', 'High'}
    assert bear_call['assignment_risk_summary']['highest_risk_level'] == bear_call['assignment_risk_level']
    assert bear_call['assignment_risk_summary']['short_legs']
    assert bear_call['assignment_risk_summary']['short_legs'][0]['assignment_risk_score'] > 0


def test_report_summary_exposes_assignment_score_and_carry_note(
    tmp_path, attach_valid_joint_candidate
):
    generator = _build_report_generator(tmp_path)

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
    text = generator._format_decision_summary('META', raw_data, calculation_results)

    assert assignment_risk['assignment_risk_score'] > 0
    assert assignment_risk['carry_vs_exercise_note']
    assert summary['final_trade_plan']['execution_ready'] is False
    assert 'assignment_risk_score' not in summary['final_trade_plan']
    assert 'H2' in text
