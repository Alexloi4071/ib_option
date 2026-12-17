import pytest

from types import SimpleNamespace

from output_layer.report_generator import ReportGenerator

FROZEN_TEST_NOW = '2026-04-17T10:00:00-04:00'
pytestmark = pytest.mark.usefixtures('frozen_clock')


def _build_generator(tmp_path, direction='Bullish', confidence='High', iv_env='LOW'):
    generator = ReportGenerator(output_dir=str(tmp_path))
    generator._get_direction_judgment = lambda calculation_results: (direction, confidence, 'test direction')
    generator._get_iv_environment = lambda calculation_results: (iv_env, 'test iv')
    generator.consistency_checker.check_consistency = lambda calculation_results: SimpleNamespace(
        conflicts=[],
        consolidated_direction=direction,
        confidence=confidence,
        adopted_modules=['Module 24'],
        adoption_reason='ok',
    )
    return generator


def test_summary_builds_unified_trade_plan_for_directional_long_put(
    tmp_path, attach_valid_joint_candidate
):
    generator = _build_generator(tmp_path, direction='Bearish', confidence='High', iv_env='LOW')

    raw_data = {
        'current_price': 210.0,
        'implied_volatility': 28.0,
        'expiration_date': '2026-06-18',
        'days_to_expiration': 62,
        'trading_days_to_expiration': 44,
        'calendar_days_to_expiration': 62,
        'day_count_basis': 'trading_days',
    }
    calculation_results = {
        'strategy_recommendations': [
            {
                'strategy_name': 'Long Put',
                'confidence': 'High',
                'reasoning': ['trend down', 'low IV'],
                'key_levels': {'stop_loss': 214.0, 'target': 198.0},
            }
        ],
        'module1_support_resistance_multi': {
            'results': {'68%': {'support': 198.0, 'resistance': 214.0}}
        },
        'module22_optimal_strike': {
            'execution_mode': 'live_ready',
            'session_type': 'primary',
            'long_put': {
                'top_recommendations': [
                    {'strike': 205.0, 'composite_score': 83.4, 'reason': 'best strike'}
                ]
            },
        },
    }
    attach_valid_joint_candidate(
        calculation_results, strategy='long_put', expiration='2026-06-18',
        strike=205.0, bid=4.0, ask=4.2,
    )

    summary = generator._build_report_summary(raw_data, calculation_results)
    plan = summary['final_trade_plan']

    assert summary['trade_recommendation'] == 'TRADE'
    assert plan['action'] == 'Long Put'
    assert plan['strategy'] == 'Long Put'
    assert plan['expiration_date'] == '2026-06-18'
    assert plan['strike'] == 205.0
    assert plan['take_profit'] == 198.0
    assert plan['stop_loss'] == 214.0
    assert plan['execution_ready'] is True
    assert plan['level_source'] == 'strategy_recommendations'
    assert summary['analysis_governance']['module22_execution_mode_scope'] == 'candidate_ranking_only'
    assert '僅表示候選排序已可用' in summary['analysis_governance']['summary']

    text = generator._format_decision_summary('TSLA', raw_data, calculation_results)
    assert '最終交易計畫：' in text
    assert '動作：看跌買入' in text
    assert '模組 22 排序模式：候選排序可用' in text
    assert '止盈價：$198.00（標的股價／股）' in text
    assert '止蝕價：$214.00（標的股價／股）' in text
    assert plan['time_stop']['remaining_calendar_days'] == 62
    assert plan['time_stop']['status'] == 'scheduled'


def test_summary_builds_wait_trade_plan_from_orb_triggers(
    tmp_path, attach_valid_joint_candidate
):
    generator = _build_generator(tmp_path, direction='Neutral', confidence='Low', iv_env='NORMAL')

    raw_data = {
        'current_price': 45.69,
        'implied_volatility': 24.03,
        'expiration_date': '2026-06-18',
        'days_to_expiration': 63,
        'trading_days_to_expiration': 45,
        'calendar_days_to_expiration': 63,
        'day_count_basis': 'trading_days',
    }
    calculation_results = {
        'strategy_recommendations': [
            {
                'strategy_name': 'Observe / Wait',
                'confidence': 'Low',
                'reasoning': ['wait for confirmation'],
                'key_levels': {'upper': 45.73, 'lower': 45.04},
            }
        ],
        'module18_historical_volatility': {
            'iv_hv_comparison': {'iv_hv_ratio': 1.37, 'assessment': 'elevated'}
        },
        'module22_optimal_strike': {
            'execution_mode': 'live_ready',
            'session_type': 'primary',
        },
        'module24_technical_direction': {
            'combined_direction': 'Neutral',
            'confidence': 'Low',
            'recommendation': 'wait for confirmation',
        },
        'module_orb': {
            'status': 'inside_orb',
            'signal': 'wait',
            'confidence': 'low',
            'opening_range': {'high': 45.73, 'low': 45.04},
            'option_suggestion': 'wait for breakout',
        },
    }
    attach_valid_joint_candidate(
        calculation_results, strategy='long_call', expiration='2026-07-17',
        strike=210.0, bid=4.0, ask=4.2,
    )

    summary = generator._build_report_summary(raw_data, calculation_results)
    plan = summary['final_trade_plan']

    assert summary['recommended_strategy'] == 'Observe / Wait'
    assert plan['action'] == 'WAIT'
    assert plan['execution_ready'] is False
    assert plan['wait_for_long_call_above'] == 45.73
    assert plan['wait_for_long_put_below'] == 45.04
    assert 'wait_note' in plan


def test_wait_plan_does_not_recommend_0dte_for_default_30_day_expiry(tmp_path):
    generator = _build_generator(tmp_path, direction='Neutral', confidence='Low', iv_env='NORMAL')
    raw_data = {
        'current_price': 100.0,
        'analysis_date': '2026-11-04',
        'expiration_date': '2026-12-04',
        'calendar_days_to_expiration': 30,
        'expiration_selection': {
            'mode': 'default_window',
            'selected_expiration': '2026-12-04',
            'minimum_calendar_days': 30,
            'maximum_calendar_days': 90,
        },
    }
    calculation_results = {
        'strategy_recommendations': [
            {'strategy_name': 'Observe / Wait', 'confidence': 'Low', 'reasoning': ['wait']}
        ],
        'module_orb': {
            'signal': 'long_call',
            'option_suggestion': 'Buy 0DTE/1DTE Call at ATM or slightly OTM',
            'opening_range': {'high': 101.0, 'low': 99.0},
        },
    }

    summary = generator._build_report_summary(raw_data, calculation_results)
    plan = summary['final_trade_plan']

    assert plan['action'] == 'WAIT'
    assert '0DTE' not in plan['wait_note']
    assert '未明確指定 0–1 日到期日' in plan['wait_note']
    assert plan['wait_for_long_call_above'] == 101.0


def test_summary_keeps_trade_plan_levels_when_execution_is_blocked(tmp_path):
    generator = _build_generator(tmp_path, direction='Bullish', confidence='High', iv_env='LOW')

    raw_data = {
        'current_price': 100.0,
        'implied_volatility': 22.0,
        'expiration_date': '2026-06-18',
        'days_to_expiration': 62,
        'trading_days_to_expiration': 44,
        'calendar_days_to_expiration': 62,
        'day_count_basis': 'trading_days',
    }
    calculation_results = {
        'strategy_recommendations': [
            {
                'strategy_name': 'Long Call',
                'confidence': 'High',
                'reasoning': ['trend up', 'low IV'],
                'key_levels': {'stop_loss': 95.0, 'target': 108.0},
            }
        ],
        'module1_support_resistance_multi': {
            'results': {'68%': {'support': 96.0, 'resistance': 108.0}}
        },
        'module22_optimal_strike': {
            'execution_mode': 'frozen_provisional',
            'session_type': 'overnight',
            'long_call': {
                'top_recommendations': [
                    {'strike': 100.0, 'composite_score': 77.2, 'reason': 'best strike'}
                ]
            },
        },
    }

    summary = generator._build_report_summary(raw_data, calculation_results)
    plan = summary['final_trade_plan']

    assert summary['trade_recommendation'] == 'NO_TRADE'
    assert plan['strategy'] == 'Observe / Wait'
    assert 'strike' not in plan
    assert 'take_profit' not in plan
    assert 'stop_loss' not in plan
    assert plan['execution_ready'] is False
    assert summary['diagnostic_strategy_candidate'] == 'Long Call'
    assert summary['recommended_strike'] is None

    text = generator._format_decision_summary('AAPL', raw_data, calculation_results)
    assert isinstance(text, str)


def test_summary_builds_covered_call_plan_with_shareholder_context(
    tmp_path, attach_valid_joint_candidate
):
    generator = _build_generator(tmp_path, direction='Bullish', confidence='High', iv_env='HIGH')

    raw_data = {
        'current_price': 102.0,
        'implied_volatility': 34.0,
        'expiration_date': '2026-06-18',
        'days_to_expiration': 59,
        'trading_days_to_expiration': 42,
        'calendar_days_to_expiration': 59,
        'day_count_basis': 'trading_days',
        'shareholder_context': {
            'shares_owned': 100,
            'share_cost_basis': 96.0,
            'covered_call_contracts': 1,
        },
    }
    calculation_results = {
        'shareholder_context': {
            'shares_owned': 100,
            'share_cost_basis': 96.0,
            'covered_call_contracts': 1,
        },
        'strategy_recommendations': [
            {
                'strategy_name': 'Covered Call',
                'confidence': 'High',
                'reasoning': ['rich IV hold management'],
                'key_levels': {'stop_loss': 98.0, 'target': 108.0},
            }
        ],
        'module1_support_resistance_multi': {
            'results': {'68%': {'support': 98.0, 'resistance': 108.0}}
        },
        'module22_optimal_strike': {
            'execution_mode': 'live_ready',
            'session_type': 'primary',
            'short_call': {
                'top_recommendations': [
                    {
                        'strike': 108.0,
                        'composite_score': 80.2,
                        'reason': 'best covered call strike',
                        'bid': 1.4,
                        'mark_price': 1.5,
                        'assignment_risk_level': 'Low',
                        'assignment_penalty': 1.2,
                    }
                ]
            },
        },
    }
    attach_valid_joint_candidate(
        calculation_results, strategy='short_call', expiration='2026-06-18',
        strike=108.0, bid=1.4, ask=1.5,
    )

    summary = generator._build_report_summary(raw_data, calculation_results)
    plan = summary['final_trade_plan']

    assert summary['recommended_strategy'] == 'Covered Call'
    assert plan['strategy'] == 'Covered Call'
    assert plan['strike'] == 108.0
    assert plan['covered_call_contracts'] == 1
    assert plan['covered_shares'] == 100
    assert summary['risk_analysis']['credit_or_debit'] == 'credit'
    assert summary['risk_analysis']['premium_basis'] == 'bid'
    assert summary['risk_analysis']['breakeven'] == 94.6
    assert summary['risk_analysis']['max_profit'].startswith('$1340.00')
    assert summary['risk_analysis']['max_loss'] == '$9460.00'


def test_covered_call_without_valid_bid_blocks_trade_and_omits_payoff(tmp_path):
    generator = _build_generator(tmp_path, direction='Bullish', confidence='High', iv_env='HIGH')
    raw_data = {
        'current_price': 102.0,
        'expiration_date': '2026-06-18',
        'days_to_expiration': 59,
        'calendar_days_to_expiration': 59,
        'shareholder_context': {
            'shares_owned': 100,
            'share_cost_basis': 96.0,
            'covered_call_contracts': 1,
        },
    }
    calculation_results = {
        'strategy_recommendations': [
            {
                'strategy_name': 'Covered Call',
                'confidence': 'High',
                'reasoning': ['rich IV hold management'],
            }
        ],
        'module22_optimal_strike': {
            'execution_mode': 'live_ready',
            'session_type': 'primary',
            'short_call': {
                'top_recommendations': [
                    {
                        'strike': 108.0,
                        'mark_price': 1.5,
                        'last_price': 1.6,
                        'ask': 1.7,
                    }
                ]
            },
        },
    }

    summary = generator._build_report_summary(raw_data, calculation_results)
    risk = summary['risk_analysis']

    assert summary['trade_recommendation'] == 'NO_TRADE'
    assert summary['final_trade_plan']['execution_ready'] is False
    assert summary['final_trade_plan']['strategy'] == 'Observe / Wait'
    assert summary['recommended_strike'] is None
    assert summary['diagnostic_strategy_candidate'] == 'Covered Call'
    assert risk is None


def test_summary_carries_module27_alternate_expiration_into_final_trade_plan(
    tmp_path, attach_valid_joint_candidate
):
    generator = _build_generator(tmp_path, direction='Bullish', confidence='High', iv_env='LOW')

    raw_data = {
        'current_price': 210.0,
        'implied_volatility': 24.0,
        'expiration_date': '2026-06-18',
        'days_to_expiration': 58,
        'trading_days_to_expiration': 41,
        'calendar_days_to_expiration': 58,
        'day_count_basis': 'trading_days',
    }
    calculation_results = {
        'strategy_recommendations': [
            {
                'strategy_name': 'Long Call',
                'confidence': 'High',
                'reasoning': ['trend up', 'volatility is reasonable'],
                'key_levels': {'stop_loss': 204.0, 'target': 224.0},
            }
        ],
        'module1_support_resistance_multi': {
            'results': {'68%': {'support': 204.0, 'resistance': 224.0}}
        },
        'module22_optimal_strike': {
            'execution_mode': 'live_ready',
            'session_type': 'primary',
            'long_call': {
                'top_recommendations': [
                    {'strike': 210.0, 'composite_score': 84.1, 'reason': 'best strike'}
                ]
            },
        },
        'module27_multi_expiry_comparison': {
            'status': 'success',
            'strategy_results': {
                'long_call': {
                    'recommendation': {
                        'best_expiration': '2026-07-17',
                        'best_trading_days': 42,
                        'best_calendar_days': 59,
                        'best_score': 91,
                        'best_grade': 'A',
                        'reasons': ['preferred long holding window'],
                        'variance_premium_context': {
                            'iv_hv_ratio': 0.96,
                            'label': 'slightly_cheap_vs_realized',
                        },
                        'term_structure_context': {
                            'label': 'cheap_vs_curve',
                            'iv_gap_percent_points': -4.0,
                        },
                        'expiry_choice_context': {
                            'preferred_holding_window': '30-60 trading days',
                        },
                    }
                }
            },
        },
    }

    attach_valid_joint_candidate(
        calculation_results, strategy='long_call', expiration='2026-07-17',
        strike=210.0, bid=4.0, ask=4.2,
    )

    summary = generator._build_report_summary(raw_data, calculation_results)
    plan = summary['final_trade_plan']

    assert summary['trade_recommendation'] == 'TRADE'
    assert plan['expiry_choice']['best_expiration'] == '2026-07-17'
    assert plan['expiration_alignment'] == 'alternative_candidate'
    assert plan['alternate_expiration_candidate'] == '2026-07-17'
    assert 'Module 27 favors 2026-07-17 over the currently requested 2026-06-18' in plan['expiration_note']

    text = generator._format_decision_summary('TSLA', raw_data, calculation_results)
    assert '替代到期日候選：2026-07-17' in text
    assert '到期日說明：模組 27 偏好 2026-07-17，而目前指定到期日為 2026-06-18' in text


def test_approved_review_terms_are_applied_to_final_trade_plan(
    tmp_path, attach_valid_joint_candidate
):
    generator = _build_generator(tmp_path, direction='Bullish', confidence='High', iv_env='LOW')
    raw_data = {
        'current_price': 100.0, 'expiration_date': '2026-06-18', 'days_to_expiration': 30,
        'ibkr_session': {'mode': 'paper', 'host': '127.0.0.1', 'port': 4002,
                         'account': 'DU00000000', 'client_id': 1999},
    }
    calculation_results = {
        'strategy_recommendations': [{'strategy_name': 'Long Call', 'confidence': 'High', 'key_levels': {'stop_loss': 95.0, 'target': 110.0}}],
        'module22_optimal_strike': {'execution_mode': 'live_ready', 'session_type': 'primary', 'long_call': {'top_recommendations': [{'strike': 100.0}] }},
    }
    attach_valid_joint_candidate(
        calculation_results, strategy='long_call', expiration='2026-06-18',
        strike=100.0, bid=2.0, ask=2.2,
    )
    original = dict(calculation_results['option_candidate_comparison']['joint_decision']['selected_candidate'])
    original.update({
        'quantity_cap': 3,
        'session': {'mode': 'paper', 'host': '127.0.0.1', 'port': 4002,
                    'account': 'DU00000000', 'client_id': 1999},
    })
    calculation_results['review_reference'] = {
        'status': 'approved',
        'record': {
            'status': 'approved',
            'reviewer': 'analyst',
            'original_recommendation': original,
            'approved_terms': {'strike': 100.0, 'stop': 97.0, 'target': 112.0, 'quantity': 2},
        },
    }
    plan = generator._build_report_summary(raw_data, calculation_results)['final_trade_plan']
    assert plan['review_status'] == 'approved'
    assert plan['reviewer'] == 'analyst'
    assert plan['strike'] == 100.0
    assert plan['stop_loss'] == 97.0
    assert plan['take_profit'] == 112.0
    assert plan['quantity'] == 2
    assert 'strike' in plan['review_applied']


def test_rejected_review_blocks_final_trade_plan(tmp_path):
    generator = _build_generator(tmp_path, direction='Bullish', confidence='High', iv_env='LOW')
    raw_data = {'current_price': 100.0, 'expiration_date': '2026-06-18', 'days_to_expiration': 30}
    calculation_results = {
        'strategy_recommendations': [{'strategy_name': 'Long Call', 'confidence': 'High'}],
        'module22_optimal_strike': {'execution_mode': 'live_ready', 'session_type': 'primary', 'long_call': {'top_recommendations': [{'strike': 100.0}] }},
        'review_reference': {'status': 'rejected', 'record': {'status': 'rejected', 'reviewer': 'analyst', 'approved_terms': {}}},
    }
    summary = generator._build_report_summary(raw_data, calculation_results)
    plan = summary['final_trade_plan']
    assert summary['trade_recommendation'] == 'NO_TRADE'
    assert plan['review_status'] == 'rejected'
    assert plan['status'] == 'NO_TRADE'
    assert plan['execution_ready'] is False
    assert plan['action'] == 'WAIT'
    assert 'rejected' in plan['review_blocker']


def test_trade_recommendation_is_blocked_by_timing_and_portfolio_risk(
    tmp_path, attach_valid_joint_candidate
):
    generator = _build_generator(tmp_path, direction='Bullish', confidence='High', iv_env='LOW')
    raw_data = {
        'current_price': 100.0,
        'expiration_date': '2026-06-18',
        'days_to_expiration': 30,
    }
    calculation_results = {
        'strategy_recommendations': [
            {
                'strategy_name': 'Long Call',
                'confidence': 'High',
                'entry_exit_timing': {
                    'status': 'wait',
                    'reasons': ['entry_trigger_not_reached'],
                },
            }
        ],
        'module22_optimal_strike': {
            'execution_mode': 'live_ready',
            'session_type': 'primary',
            'long_call': {'top_recommendations': [{'strike': 100.0}]},
        },
        'portfolio_risk': {
            'risk_status': 'blocked',
            'risk_breaches': ['concentration_limit'],
        },
    }
    attach_valid_joint_candidate(
        calculation_results, strategy='long_call', expiration='2026-06-18',
        strike=100.0, bid=2.0, ask=2.2,
    )

    summary = generator._build_report_summary(raw_data, calculation_results)
    plan = summary['final_trade_plan']

    assert summary['trade_recommendation'] == 'NO_TRADE'
    assert plan['status'] == summary['trade_recommendation']
    assert plan['execution_ready'] is False
    assert 'entry_trigger_not_reached' in summary['trade_reason']
    assert 'concentration_limit' in summary['trade_reason']
    assert summary['recommended_strategy'] == 'Observe / Wait'
    assert summary['diagnostic_strategy_candidate'] == 'Long Call'
    assert summary['recommended_strike'] is None
    assert summary['consistency_checks']['status'] == 'WARN'

    text = generator._format_decision_summary('VZ', raw_data, calculation_results)
    assert '模組 22 排序模式：候選排序可用' in text
    assert '執行受阻：投資組合風險：投資集中度超出限制；進場時機：尚未到達進場觸發價' in text
    assert '時機阻擋原因：尚未到達進場觸發價' in text
    assert '投資組合風險阻擋原因：投資集中度超出限制' in text

    broken_summary = dict(summary)
    broken_summary['trade_recommendation'] = 'TRADE'
    broken_summary['final_trade_plan'] = dict(
        plan,
        status='TRADE',
        execution_ready=False,
    )
    consistency = generator._evaluate_report_consistency(broken_summary, calculation_results)
    assert consistency['status'] == 'WARN'
    assert any(
        'TRADE recommendation requires an execution-ready' in item
        for item in consistency['warnings']
    )


def test_final_trade_plan_preserves_ibkr_margin_snapshot(tmp_path):
    generator = _build_generator(tmp_path, direction='Bullish', confidence='High', iv_env='LOW')
    raw_data = {'current_price': 100.0, 'expiration_date': '2026-06-18', 'days_to_expiration': 30}
    calculation_results = {
        'strategy_recommendations': [{'strategy_name': 'Long Call', 'confidence': 'High'}],
        'module22_optimal_strike': {'execution_mode': 'live_ready', 'session_type': 'primary', 'long_call': {'top_recommendations': [{'strike': 100.0}] }},
        'portfolio_risk': {'risk_status': 'within_limits', 'ibkr_margin_snapshot': {'status': 'available', 'values': {'AvailableFunds': {'value': 12000.0}}}},
        'review_reference': {'status': 'approved', 'record': {'status': 'approved', 'reviewer': 'analyst', 'approved_terms': {}}},
    }
    plan = generator._build_report_summary(raw_data, calculation_results)['final_trade_plan']
    assert plan['ibkr_margin_snapshot']['values']['AvailableFunds']['value'] == 12000.0


def test_time_stop_uses_selected_expiration_over_other_expiry_dte(
    tmp_path, attach_valid_joint_candidate
):
    generator = ReportGenerator(output_dir=str(tmp_path))
    data = {
        'analysis_date': '2026-12-10', 'expiration_date': '2027-01-29',
        'calendar_days_to_expiration': 50, 'current_price': 100,
    }
    calculation = {}
    attach_valid_joint_candidate(
        calculation, strategy='long_call', expiration='2026-12-31',
        strike=100.0, bid=2.0, ask=2.2,
    )
    plan = generator._build_final_trade_plan(data, calculation, {
        'recommended_strategy': 'Long Call', 'trade_recommendation': 'TRADE',
        'recommended_strike': {'strike': 100.0, 'expiration': '2026-12-31'},
    })
    assert plan['expiration_date'] == '2026-12-31'
    assert plan['time_stop']['remaining_calendar_days'] == 21
    assert plan['time_stop']['status'] == 'review_due'

    data.pop('analysis_date')
    missing = generator._build_final_trade_plan(data, calculation, {
        'recommended_strategy': 'Long Call', 'trade_recommendation': 'TRADE',
        'recommended_strike': {'strike': 100.0, 'expiration': '2026-12-31'},
    })
    assert missing['time_stop']['remaining_calendar_days'] is None
    assert missing['time_stop']['status'] == 'unavailable'
