from types import SimpleNamespace

from output_layer.report_generator import ReportGenerator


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


def test_summary_builds_unified_trade_plan_for_directional_long_put(tmp_path):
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

    text = generator._format_decision_summary('TSLA', raw_data, calculation_results)
    assert 'Final Trade Plan:' in text
    assert 'Action: Long Put' in text
    assert 'Take Profit: $198.00' in text
    assert 'Stop Loss: $214.00' in text


def test_summary_builds_wait_trade_plan_from_orb_triggers(tmp_path):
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

    summary = generator._build_report_summary(raw_data, calculation_results)
    plan = summary['final_trade_plan']

    assert summary['recommended_strategy'] == 'Observe / Wait'
    assert plan['action'] == 'WAIT'
    assert plan['execution_ready'] is False
    assert plan['wait_for_long_call_above'] == 45.73
    assert plan['wait_for_long_put_below'] == 45.04
    assert 'wait_note' in plan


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
    assert plan['strategy'] == 'Long Call'
    assert plan['strike'] == 100.0
    assert plan['take_profit'] == 108.0
    assert plan['stop_loss'] == 95.0
    assert plan['execution_ready'] is False
    assert 'wait for the regular session before execution' in plan['execution_blocker']

    text = generator._format_decision_summary('AAPL', raw_data, calculation_results)
    assert 'Execution blocker:' in text


def test_summary_builds_covered_call_plan_with_shareholder_context(tmp_path):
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
                        'mark_price': 1.5,
                        'assignment_risk_level': 'Low',
                        'assignment_penalty': 1.2,
                    }
                ]
            },
        },
    }

    summary = generator._build_report_summary(raw_data, calculation_results)
    plan = summary['final_trade_plan']

    assert summary['recommended_strategy'] == 'Covered Call'
    assert plan['strategy'] == 'Covered Call'
    assert plan['strike'] == 108.0
    assert plan['covered_call_contracts'] == 1
    assert plan['covered_shares'] == 100
    assert summary['risk_analysis']['credit_or_debit'] == 'credit'
    assert 'covered shares' in summary['risk_analysis']['max_loss']


def test_summary_carries_module27_alternate_expiration_into_final_trade_plan(tmp_path):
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

    summary = generator._build_report_summary(raw_data, calculation_results)
    plan = summary['final_trade_plan']

    assert summary['trade_recommendation'] == 'TRADE'
    assert plan['expiry_choice']['best_expiration'] == '2026-07-17'
    assert plan['expiration_alignment'] == 'alternative_candidate'
    assert plan['alternate_expiration_candidate'] == '2026-07-17'
    assert 'Module 27 favors 2026-07-17 over the currently requested 2026-06-18' in plan['expiration_note']

    text = generator._format_decision_summary('TSLA', raw_data, calculation_results)
    assert 'Alternate expiration candidate: 2026-07-17' in text
    assert 'Expiration note: Module 27 favors 2026-07-17 over the currently requested 2026-06-18' in text
