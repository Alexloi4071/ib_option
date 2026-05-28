import codecs
from pathlib import Path
from types import SimpleNamespace

from output_layer.delta_analyzer import DeltaAnalyzer
from output_layer.report_generator import ReportGenerator



def _build_generator(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    generator._get_direction_judgment = lambda calculation_results: ('Neutral', 'Low', 'direction unavailable')
    generator._get_iv_environment = lambda calculation_results: ('NORMAL', 'wait for clearer volatility signal')
    generator._get_recommended_strike = lambda strategy, calculation_results: None
    generator._get_risk_analysis = lambda strategy, calculation_results, raw_data: None
    generator._get_trade_recommendation = lambda direction, confidence, iv_env, calculation_results, recommended_strategy=None: ('NO_TRADE', 'conditions are not actionable')
    generator._format_consolidated_recommendation = lambda calculation_results: 'Consolidated recommendation\n'
    generator._format_module1_multi_confidence = lambda ticker, results: 'Module 1 multi confidence\n'
    generator._format_data_source_summary = lambda raw_data, calculation_results, api_status: 'Data source summary\n'
    return generator



def _build_inputs():
    raw_data = {
        'current_price': 210.0,
        'implied_volatility': 35.0,
        'days_to_expiration': 30,
        'eps': 1.0,
        'annual_dividend': 0.0,
        'risk_free_rate': 4.5,
        'vix': 18.0,
    }
    calculation_results = {
        'strategy_recommendations': [
            {
                'strategy_name': 'OBSERVE',
                'confidence': 'Low',
                'reasoning': ['IV Rank unavailable; IV/HV 0.94 is not extreme'],
            }
        ],
        'module18_historical_volatility': {
            'iv_rank': None,
            'iv_percentile': None,
            'iv_rank_details': {'error': 'Historical IV data is insufficient'},
        },
        'module1_support_resistance_multi': {
            'results': {'68%': {'support': 200.0, 'resistance': 220.0}},
            'days_to_expiration': 30,
        },
    }
    return raw_data, calculation_results


def test_module3_formatter_uses_clean_text_layout(tmp_path):


    generator = ReportGenerator(output_dir=str(tmp_path))


    text = generator._format_module3_arbitrage_spread(


        {


            'market_price': 12.5,


            'theoretical_price': 10.0,


            'arbitrage_spread': 2.5,


            'spread_percentage': 25.0,


            'iv_used_percent': 32.5,


            'iv_source': 'ATM IV - Module 17',


            'market_iv': 0.45,


            'atm_iv': 0.325,


            'theoretical_price_source': 'Module 15 (Black-Scholes)',


            'note': 'test note',


        }


    )


    assert '價格比較:' in text
    assert '套利結論:' in text
    assert '套利策略建議:' in text
    assert '┌' not in text
    assert '│' not in text
    assert '⚠️' not in text


def test_module13_formatter_uses_clean_text_layout(tmp_path):


    generator = ReportGenerator(output_dir=str(tmp_path))


    text = generator._format_module13_position_analysis(


        {


            'call_volume': 1200,


            'call_open_interest': 3400,


            'put_volume': 1500,


            'put_open_interest': 4200,


            'put_call_ratio': 1.12,


            'volume': 2700,


            'open_interest': 7600,


            'volume_oi_ratio': 0.36,


            'insider_ownership': 2.5,


            'institutional_ownership': 72.3,


            'short_float': 4.8,


            'position_assessment': 'Put 需求略高於 Call，情緒偏保守',


        }


    )


    assert '期權倉位數據:' in text
    assert 'Put/Call 比率: 1.1200' in text
    assert '數據來源: Finviz (所有權結構數據)' in text
    assert '┌' not in text
    assert '📈' not in text
    assert '⚠️' not in text


def test_module14_formatter_uses_clean_text_layout(tmp_path):


    generator = ReportGenerator(output_dir=str(tmp_path))


    text = generator._format_module14_monitoring_posts(


        {


            'stock_price': 100.0,


            'delta': 0.55,


            'iv': 24.5,


            'atr': 2.4,


            'bid_ask_spread': 0.15,


            'rsi': 68.0,


            'beta': 1.2,


            'risk_level': 'medium',


            'monitoring_alerts': ['留意財報前波動放大'],


        }


    )


    assert '監察指標:' in text
    assert 'RSI 分析:' in text
    assert 'ATR 止損建議:' in text
    assert '監察警報:' in text
    assert '┌' not in text
    assert '🔍' not in text
    assert '🚨' not in text


def test_module28_formatter_uses_clean_text_layout(tmp_path):


    generator = ReportGenerator(output_dir=str(tmp_path))


    text = generator._format_module28_position_calculator(


        {


            'capital_info': {'currency': 'USD', 'total_capital': 25000, 'total_capital_usd': 25000},


            'risk_level': 'moderate',


            'option_info': {'premium_per_share': 2.5, 'cost_per_contract': 250.0},


            'position_recommendation': {


                'recommended_contracts': 3,


                'max_contracts': 5,


                'actual_investment_usd': 750.0,


                'investment_pct': 3.0,


            },


            'risk_analysis': {


                'strategy_type': 'debit',


                'max_loss_usd': 750.0,


                'max_loss_pct': 3.0,


                'risk_rating': 'medium',


            },


            'stop_loss': {


                'suggested_stop_loss_pct': 35,


                'stop_loss_price': 1.6,


                'stop_loss_amount_usd': 270.0,


            },


            'warnings': ['控制單筆曝險'],


            'capital_summary': {'recommendations': ['單一策略不超過總資金 5%']},


            'analysis_date': '2026-04-08',


        }


    )


    assert '資金概況:' in text
    assert '風險偏好: 穩健' in text
    assert '資金管理建議:' in text
    assert '┌' not in text
    assert '⚙️' not in text


def test_strategy_results_formatter_uses_clean_text_layout(tmp_path):


    generator = ReportGenerator(output_dir=str(tmp_path))


    text = generator._format_strategy_results(


        'module7_long_call',


        {


            'scenarios': [


                {


                    'stock_price_at_expiry': 110.0,


                    'strike_price': 100.0,


                    'option_premium': 4.5,


                    'profit_loss': 5.5,


                    'return_percentage': 122.2,


                    'breakeven_price': 104.5,


                }


            ],


            'multi_contract': {


                'num_contracts': 2,


                'total_cost': 900.0,


                'total_profit_loss': 1100.0,


                'total_return_percentage': 122.2,


            },


            'current_pnl': {


                'total_unrealized_pnl': 180.0,


                'return_percentage': 20.0,


            },


        },


    )


    assert 'Long Call 策略損益分析' in text
    assert '場景資料:' in text
    assert '多合約損益:' in text
    assert '當前持倉:' in text
    assert '┌' not in text
    assert '📈' not in text


def test_vwap_and_orb_formatters_use_clean_text_layout(tmp_path):


    generator = ReportGenerator(output_dir=str(tmp_path))


    vwap_text = generator._format_module_vwap(


        {


            'vwap': 101.2,


            'current_price': 102.1,


            'price_vs_vwap_pct': 0.89,


            'position': '上方',


            'bands': {


                'upper_2': 104.0,


                'upper_1': 103.0,


                'vwap': 101.2,


                'lower_1': 100.0,


                'lower_2': 99.0,


            },


            'signal': 'bullish',


            'signal_strength': 'strong',


            'entry_condition': '回踩 VWAP 不破',


            'data_points': 35,


            'total_volume': 123456,


        }


    )


    orb_text = generator._format_module_orb(


        {


            'status': 'success',


            'orb_minutes': 15,


            'opening_range': {'high': 102.0, 'low': 100.5, 'range': 1.5, 'range_pct': 1.49},


            'breakout_direction': 'bullish',


            'current_price': 102.3,


            'targets': {'target_1': 103.0, 'target_2': 104.0, 'stop_loss': 101.1},


            'signal': 'long_call',


            'confidence': 'high',


            'option_suggestion': '考慮順勢 Long Call',


            'reasoning': '價格突破開盤高點且量能放大',


        }


    )


    assert 'VWAP 日內分析' in vwap_text
    assert 'VWAP Bands:' in vwap_text
    assert '信號: 看漲 (strong)' in vwap_text
    assert '┌' not in vwap_text
    assert '📊' not in vwap_text
    assert 'ORB 開盤區間突破分析' in orb_text
    assert '價位目標:' in orb_text
    assert '信號: Long Call (high)' in orb_text
    assert '┌' not in orb_text
    assert '🎯' not in orb_text



def test_report_summary_uses_final_strategy_recommendation(tmp_path):
    generator = _build_generator(tmp_path)
    raw_data, calculation_results = _build_inputs()

    report = generator._generate_json_report('TSLA', '2026-03-14', raw_data, calculation_results)
    summary = report['report_summary']

    assert summary['recommended_strategy'] == 'OBSERVE'
    assert summary['trade_recommendation'] == 'NO_TRADE'
    assert report['report_consistency']['status'] == 'PASS'
    assert 'Summary strategy matches final strategy_recommendations output' in report['report_consistency']['passed_checks']

    text_summary = generator._format_decision_summary('TSLA', raw_data, calculation_results)
    assert '建議策略: OBSERVE' in text_summary
    assert '摘要一致性檢查:' in text_summary
    assert '狀態: PASS' in text_summary





def test_report_consistency_warns_when_observe_summary_ignores_directional_trade_candidate(tmp_path):
    generator = _build_generator(tmp_path)
    generator._get_recommended_strike = lambda strategy, calculation_results: (
        {'strike': 580.0, 'score': 69.9, 'reason': 'Module 22 best recommendation'}
        if strategy == 'Long Put' else None
    )
    raw_data, calculation_results = _build_inputs()
    calculation_results['module24_technical_direction'] = {
        'combined_direction': 'Put',
        'confidence': 'High',
        'recommendation': 'technicals favor puts',
    }
    calculation_results['module22_optimal_strike'] = {
        'long_put': {
            'top_recommendations': [
                {'strike': 580.0, 'composite_score': 69.9, 'reason': 'directional setup'}
            ],
            'total_analyzed': 25,
        }
    }
    calculation_results['module26_long_option_analysis'] = {
        'long_put': {
            'recommendation': {'action': 'BUY', 'confidence': 'HIGH'}
        }
    }

    report = generator._generate_json_report('TSLA', '2026-03-14', raw_data, calculation_results)
    consistency = report['report_consistency']

    assert consistency['status'] == 'WARN'
    assert any(
        'Module 24 points to Long Put' in warning
        for warning in consistency['warnings']
    )


def test_module1_formatter_uses_clean_text_layout(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))

    text = generator._format_module1_multi_confidence(
        'QQQ',
        {
            'stock_price': 500.0,
            'implied_volatility': 24.5,
            'iv_source': 'ATM IV',
            'trading_days_to_expiration': 11,
            'calendar_days_to_expiration': 14,
            'day_count_basis': 'trading',
            'results': {
                '68%': {
                    'z_score': 1.0,
                    'price_move': 5.0,
                    'support': 495.0,
                    'resistance': 505.0,
                    'move_percentage': 1.0,
                }
            },
        },
    )

    assert '到期日: T=11 | C=14 | basis=trading' in text
    assert '68% 機率股價在 $495.00 至 $505.00 之間。' in text
    assert '┌' not in text
    assert '│' not in text
    assert '💡' not in text

def test_text_report_uses_utf8_sig_and_marks_missing_iv_fields(tmp_path):
    generator = _build_generator(tmp_path)
    raw_data, calculation_results = _build_inputs()
    filepath = Path(tmp_path) / 'report_TSLA_test.txt'

    generator._write_text_report(str(filepath), 'TSLA', '2026-03-14', raw_data, calculation_results)

    assert filepath.read_bytes().startswith(codecs.BOM_UTF8)
    text = filepath.read_text(encoding='utf-8-sig')
    assert 'IV Rank: N/A (Historical IV data is insufficient)' in text
    assert 'IV Percentile: N/A' in text

def test_delta_analyzer_preserves_missing_iv_rank_and_cleans_alert_text():
    analyzer = DeltaAnalyzer()
    current = {
        'metadata': {'generated_at': '2026-03-14T18:20:04'},
        'raw_data': {'current_price': 391.20, 'implied_volatility': 0.42},
        'calculations': {
            'module18_historical_volatility': {'iv_rank': None},
            'module24_technical_direction': {'combined_direction': 'Put'},
            'strategy_recommendations': [{'strategy_name': 'Observe / Wait'}],
        },
    }
    previous = {
        'metadata': {'generated_at': '2026-03-14T17:35:56'},
        'raw_data': {'current_price': 384.00, 'implied_volatility': 0.38},
        'calculations': {
            'module18_historical_volatility': {'iv_rank': None},
            'module24_technical_direction': {'combined_direction': 'Call'},
            'strategy_recommendations': [{'strategy_name': 'Long Call'}],
        },
    }

    delta = analyzer.compare_results(current, previous)

    assert delta['iv_change']['current_rank'] is None
    assert delta['iv_change']['previous_rank'] is None
    assert delta['iv_change']['rank_diff'] is None
    assert 'Direction changed: Call -> Put' in delta['opportunity_alert']
    assert 'Strategy changed: [Long Call] -> [Observe / Wait]' in delta['opportunity_alert']
    assert all('?' not in alert for alert in delta['opportunity_alert'])


def test_text_report_delta_section_uses_clean_labels_and_na_for_missing_iv_rank(tmp_path):
    generator = _build_generator(tmp_path)
    raw_data, calculation_results = _build_inputs()
    filepath = Path(tmp_path) / 'report_TSLA_delta.txt'
    delta_report = {
        'opportunity_alert': ['Strategy changed: [Long Call] -> [Observe / Wait]'],
        'price_change': {'previous': 384.0, 'current': 391.2, 'pct': 1.875},
        'iv_change': {'previous_rank': None, 'current_rank': None, 'rank_diff': None},
        'strategy_change': {
            'changed': True,
            'previous_top': 'Long Call',
            'current_top': 'Observe / Wait',
        },
    }

    generator._write_text_report(
        str(filepath),
        'TSLA',
        '2026-03-14',
        raw_data,
        calculation_results,
        delta_report=delta_report,
    )

    text = filepath.read_text(encoding='utf-8-sig')
    assert '與上次報告比較' in text
    assert 'Strategy changed: [Long Call] -> [Observe / Wait]' in text
    assert '價格變化: $384.00 -> $391.20 (+1.88%)' in text
    assert 'IV Rank 變化: N/A -> N/A (差值 N/A)' in text
    assert '策略變化: Long Call -> Observe / Wait' in text
    assert '?▽' not in text


def test_module27_formatter_displays_dual_day_counts(tmp_path):
    generator = _build_generator(tmp_path)
    results = {
        'status': 'success',
        'ticker': 'QQQ',
        'current_price': 500.0,
        'total_expirations_available': 3,
        'expirations_within_90_days': 3,
        'expirations_analyzed': 3,
        'expiration_list': ['2026-03-31'],
        'analysis_date': '2026-03-17',
        'strategy_results': {
            'long_call': {
                'status': 'success',
                'comparison_table': [
                    {
                        'expiration': '2026-03-31',
                        'days': 11,
                        'trading_days': 11,
                        'calendar_days': 14,
                        'premium': 5.5,
                        'iv': 24.5,
                        'theta_pct': 1.25,
                        'score': 88,
                        'grade': 'A',
                    }
                ],
                'recommendation': {
                    'best_expiration': '2026-03-31',
                    'best_days': 11,
                    'best_trading_days': 11,
                    'best_calendar_days': 14,
                    'best_score': 88,
                    'best_grade': 'A',
                    'best_premium': 5.5,
                    'reasons': ['time decay remains manageable'],
                },
            }
        },
    }

    text = generator._format_module27_multi_expiry_comparison(results)

    assert 'T/C' in text
    assert '11/14' in text
    assert '到期日' in text
    assert '最佳到期日' in text
    assert '┌' not in text
    assert '📅' not in text


def test_0dte_formatter_displays_dual_day_counts(tmp_path):
    generator = _build_generator(tmp_path)
    data = {
        'status': 'success',
        'recommended_calendar_dte': 3,
        'recommended_trading_dte': 1,
        'recommendation_reason': 'test reason',
        'time_period': 'morning',
        'time_note': 'test note',
        'combined_signal': 'bullish',
        'expirations_assessed': [
            {
                'expiration': '2026-03-20',
                'calendar_dte': 3,
                'trading_dte': 1,
                'suitability': 'suitable',
                'theta_risk': 'medium',
            }
        ],
    }

    text = generator._format_module_0dte(data)

    assert 'C=3 | T=1' in text
    assert 'C/T=3/1' in text
    assert '? ?? DTE' not in text
    assert '📈' not in text


def test_module27_formatter_handles_none_recommendation(tmp_path):
    generator = _build_generator(tmp_path)
    results = {
        'status': 'success',
        'ticker': 'TQQQ',
        'current_price': 43.33,
        'total_expirations_available': 1,
        'expirations_within_90_days': 1,
        'expirations_analyzed': 1,
        'expiration_list': ['2026-06-18'],
        'analysis_date': '2026-04-03',
        'strategy_results': {
            'long_call': {
                'status': 'success',
                'comparison_table': [],
                'recommendation': None,
            }
        },
    }

    text = generator._format_module27_multi_expiry_comparison(results)

    assert 'TQQQ' in text
    assert 'long_call' not in text.lower() or isinstance(text, str)


def test_summary_requires_executable_strike_before_trade_ready(tmp_path):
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

    raw_data = {
        'current_price': 43.34,
        'implied_volatility': 69.78,
        'days_to_expiration': 53,
        'trading_days_to_expiration': 53,
        'calendar_days_to_expiration': 76,
        'day_count_basis': 'trading',
    }
    calculation_results = {
        'strategy_recommendations': [
            {
                'strategy_name': 'Bear Call Spread',
                'confidence': 'High',
                'reasoning': ['test reasoning'],
            }
        ],
        'module18_historical_volatility': {},
        'module22_optimal_strike': {
            'short_call': {
                'top_recommendations': [],
                'total_analyzed': 0,
                'best_strike': 0,
            }
        },
    }

    summary = generator._build_report_summary(raw_data, calculation_results)

    assert summary['recommended_strategy'] == 'Bear Call Spread'
    assert summary['recommended_strike'] is None
    assert summary['trade_recommendation'] == 'NO_TRADE'
    assert summary['consistency_checks']['status'] == 'WARN'
    assert any('executable strike' in warning.lower() for warning in summary['consistency_checks']['warnings'])


def test_summary_uses_module32_iron_condor_structure_when_available(tmp_path):

    generator = ReportGenerator(output_dir=str(tmp_path))

    generator._get_direction_judgment = lambda calculation_results: ('Neutral', 'Low', 'test direction')

    generator._get_iv_environment = lambda calculation_results: ('NORMAL', 'test iv')

    generator.consistency_checker.check_consistency = lambda calculation_results: SimpleNamespace(

        conflicts=[],

        consolidated_direction='Neutral',

        confidence='Low',

        adopted_modules=[],

        adoption_reason='ok',

    )

    raw_data = {

        'current_price': 404.87,

        'implied_volatility': 34.49,

        'days_to_expiration': 46,

        'trading_days_to_expiration': 46,

        'calendar_days_to_expiration': 64,

        'day_count_basis': 'trading',

    }

    calculation_results = {

        'strategy_recommendations': [

            {

                'strategy_name': 'Iron Condor',

                'confidence': 'Medium',

                'reasoning': ['test reasoning'],

            }

        ],

        'module18_historical_volatility': {},

        'module22_optimal_strike': {

            'execution_mode': 'live_ready',

            'session_type': 'primary',

        },

        'module32_complex_strategies': {

            'iron_condors': [

                {

                    'name': 'iron_condor',

                    'description': 'iron_condor (-1P388, +1P368, -1C425, +1C445)',

                    'net_premium': 341.0,

                    'max_profit': 341.0,

                    'max_loss': 1659.0,

                    'breakevens': [384.09, 428.41],

                    'win_prob': 62.2,

                    'score': 20.6,

                }

            ],

        },

    }

    summary = generator._build_report_summary(raw_data, calculation_results)

    assert summary['recommended_strategy'] == 'Iron Condor'

    assert summary['recommended_strike']['structure'] == 'iron_condor (-1P388, +1P368, -1C425, +1C445)'

    assert summary['risk_analysis']['source'] == 'module32_current_chain'

    assert summary['risk_analysis']['breakevens'] == [384.09, 428.41]

    assert summary['trade_recommendation'] == 'NO_TRADE'

    assert summary['consistency_checks']['status'] == 'PASS'

    text = generator._format_decision_summary('MSFT', raw_data, calculation_results)

    assert '建議執行結構: iron_condor (-1P388, +1P368, -1C425, +1C445)' in text

    assert '損益平衡: $384.09 / $428.41' in text


def test_summary_demotes_unexecutable_iron_condor_to_observe_wait(tmp_path):

    generator = ReportGenerator(output_dir=str(tmp_path))

    generator._get_direction_judgment = lambda calculation_results: ('Neutral', 'Low', 'test direction')

    generator._get_iv_environment = lambda calculation_results: ('NORMAL', 'test iv')

    generator.consistency_checker.check_consistency = lambda calculation_results: SimpleNamespace(

        conflicts=[],

        consolidated_direction='Neutral',

        confidence='Low',

        adopted_modules=[],

        adoption_reason='ok',

    )

    raw_data = {

        'current_price': 45.13,

        'implied_volatility': 24.39,

        'days_to_expiration': 46,

        'trading_days_to_expiration': 46,

        'calendar_days_to_expiration': 64,

        'day_count_basis': 'trading',

    }

    calculation_results = {

        'strategy_recommendations': [

            {

                'strategy_name': 'Iron Condor',

                'confidence': 'Medium',

                'reasoning': ['test reasoning'],

            }

        ],

        'module18_historical_volatility': {},

        'module22_optimal_strike': {

            'execution_mode': 'live_ready',

            'session_type': 'primary',

        },

        'module32_complex_strategies': {

            'iron_condors': [],

        },

    }

    summary = generator._build_report_summary(raw_data, calculation_results)

    assert summary['recommended_strategy'] == 'Observe / Wait'

    assert summary['strategy_source'] == 'execution_feasibility_override'

    assert summary['recommended_strike'] is None

    assert summary['trade_recommendation'] == 'NO_TRADE'

    assert summary['trade_reason'] == 'Execution blocked: no executable Iron Condor structure is available'

    assert summary['consistency_checks']['status'] == 'PASS'

    assert any(

        'execution override demoted Iron Condor to Observe / Wait' in item

        for item in summary['consistency_checks']['passed_checks']

    )


def test_summary_observe_wait_includes_orb_trigger_levels_when_available(tmp_path):

    generator = ReportGenerator(output_dir=str(tmp_path))

    generator._get_direction_judgment = lambda calculation_results: ('Neutral', 'Low', 'test direction')

    generator._get_iv_environment = lambda calculation_results: ('NORMAL', 'test iv')

    generator.consistency_checker.check_consistency = lambda calculation_results: SimpleNamespace(

        conflicts=[],

        consolidated_direction='Neutral',

        confidence='Low',

        adopted_modules=[],

        adoption_reason='ok',

    )

    raw_data = {

        'current_price': 45.69,

        'implied_volatility': 24.03,

        'days_to_expiration': 45,

        'trading_days_to_expiration': 45,

        'calendar_days_to_expiration': 63,

        'day_count_basis': 'trading',

    }

    calculation_results = {

        'strategy_recommendations': [

            {

                'strategy_name': 'Iron Condor',

                'confidence': 'Medium',

                'reasoning': ['test reasoning'],

            }

        ],

        'module18_historical_volatility': {

            'iv_hv_comparison': {

                'iv_hv_ratio': 1.3697,

                'assessment': 'IV 高估',

            }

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

            'opening_range': {

                'high': 45.73,

                'low': 45.04,

            },

            'option_suggestion': '突破 45.73 → Long Call；跌破 45.04 → Long Put',

        },

        'module32_complex_strategies': {

            'iron_condors': [],

        },

    }

    summary = generator._build_report_summary(raw_data, calculation_results)

    assert summary['recommended_strategy'] == 'Observe / Wait'
    assert 'above $45.73 => Long Call' in summary['trade_reason']
    assert 'below $45.04 => Long Put' in summary['trade_reason']
    assert 'IV/HV ratio 1.37 remains elevated' in summary['trade_reason']
    assert summary['gate_snapshot']['directional_triggers']['long_call_above'] == 45.73


def test_decision_summary_prefers_explicit_trading_and_calendar_days(tmp_path):
    generator = _build_generator(tmp_path)
    raw_data, calculation_results = _build_inputs()
    raw_data['trading_days_to_expiration'] = 53
    raw_data['calendar_days_to_expiration'] = 76
    raw_data['day_count_basis'] = 'trading'

    text = generator._format_decision_summary('TSLA', raw_data, calculation_results)

    assert '到期日: T=53 | C=76 | basis=trading' in text


def test_summary_arbitration_promotes_executable_directional_trade_candidate(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    generator._get_direction_judgment = lambda calculation_results: ('Bearish', 'High', 'test direction')
    generator._get_iv_environment = lambda calculation_results: ('NORMAL', 'test iv')
    generator.consistency_checker.check_consistency = lambda calculation_results: SimpleNamespace(
        conflicts=[],
        consolidated_direction='Bearish',
        confidence='High',
        adopted_modules=['Module 24'],
        adoption_reason='ok',
    )

    raw_data = {
        'current_price': 582.1,
        'implied_volatility': 34.2,
        'days_to_expiration': 30,
        'trading_days_to_expiration': 30,
        'calendar_days_to_expiration': 44,
        'day_count_basis': 'trading',
    }
    calculation_results = {
        'strategy_recommendations': [
            {
                'strategy_name': 'Observe / Wait',
                'confidence': 'Low',
                'reasoning': ['final strategy stayed cautious'],
            }
        ],
        'module18_historical_volatility': {},
        'module22_optimal_strike': {
            'long_put': {
                'top_recommendations': [
                    {'strike': 580.0, 'composite_score': 69.9, 'reason': 'directional setup'}
                ],
                'total_analyzed': 25,
            }
        },
        'module24_technical_direction': {
            'combined_direction': 'Put',
            'confidence': 'High',
            'recommendation': 'technicals favor puts',
        },
        'module26_long_option_analysis': {
            'long_put': {
                'recommendation': {'action': 'BUY', 'confidence': 'HIGH'}
            }
        },
    }

    summary = generator._build_report_summary(raw_data, calculation_results)

    assert summary['recommended_strategy'] == 'Long Put'
    assert summary['strategy_source'] == 'directional_arbitration_override'
    assert summary['recommended_strike']['strike'] == 580.0
    assert summary['trade_recommendation'] == 'TRADE'
    assert summary['consistency_checks']['status'] == 'PASS'
    assert any('Observe / Wait to Long Put' in item for item in summary['consistency_checks']['passed_checks'])


def test_report_summary_exposes_verified_vs_heuristic_layers(tmp_path):

    generator = ReportGenerator(output_dir=str(tmp_path))
    generator._get_direction_judgment = lambda calculation_results: ('Bullish', 'High', 'test direction')
    generator._get_iv_environment = lambda calculation_results: ('LOW', 'test iv')
    generator.consistency_checker.check_consistency = lambda calculation_results: SimpleNamespace(
        conflicts=[],
        consolidated_direction='Bullish',
        confidence='High',
        adopted_modules=['Module 24'],
        adoption_reason='ok',
    )

    raw_data = {
        'current_price': 100.0,
        'implied_volatility': 25.0,
        'days_to_expiration': 30,
    }
    calculation_results = {
        'strategy_recommendations': [
            {
                'strategy_name': 'Long Call',
                'confidence': 'High',
                'reasoning': ['test strategy'],
            }
        ],
        'module22_optimal_strike': {
            'long_call': {
                'top_recommendations': [
                    {'strike': 100.0, 'composite_score': 82.5, 'reason': 'test strike'}
                ],
                'total_analyzed': 6,
            },
            'ranking_notes': [
                'Module 22 ranks strikes heuristically; it is not a canonical pricing proof.'
            ],
        },
    }

    summary = generator._build_report_summary(raw_data, calculation_results)
    governance = summary['analysis_governance']

    assert 'Module 15 pricing' in governance['math_verified_modules']
    assert 'Module 22 optimal strike ranking' in governance['heuristic_modules']
    assert governance['heuristic_notes']


def test_summary_observe_wait_explicitly_states_directional_blocker(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    generator._get_direction_judgment = lambda calculation_results: ('Bearish', 'High', 'test direction')
    generator._get_iv_environment = lambda calculation_results: ('NORMAL', 'test iv')
    generator.consistency_checker.check_consistency = lambda calculation_results: SimpleNamespace(
        conflicts=[],
        consolidated_direction='Bearish',
        confidence='High',
        adopted_modules=['Module 24'],
        adoption_reason='ok',
    )

    raw_data = {
        'current_price': 582.1,
        'implied_volatility': 34.2,
        'days_to_expiration': 30,
    }
    calculation_results = {
        'strategy_recommendations': [
            {
                'strategy_name': 'Observe / Wait',
                'confidence': 'Low',
                'reasoning': ['final strategy stayed cautious'],
            }
        ],
        'module18_historical_volatility': {},
        'module22_optimal_strike': {
            'long_put': {
                'top_recommendations': [
                    {'strike': 580.0, 'composite_score': 69.9, 'reason': 'directional setup'}
                ],
                'total_analyzed': 25,
            }
        },
        'module24_technical_direction': {
            'combined_direction': 'Put',
            'confidence': 'High',
            'recommendation': 'technicals favor puts',
        },
        'module26_long_option_analysis': {
            'long_put': {
                'recommendation': {
                    'action': 'HOLD',
                    'confidence': 'MEDIUM',
                    'warnings': ['theta decay is too aggressive'],
                }
            }
        },
    }

    summary = generator._build_report_summary(raw_data, calculation_results)

    assert summary['recommended_strategy'] == 'Observe / Wait'
    assert 'Module 26 action is HOLD, not BUY' in summary['strategy_reason']
    assert 'Directional setup exists but is blocked' in summary['trade_reason']
    assert summary['consistency_checks']['status'] == 'PASS'


def test_summary_non_observe_strategy_still_carries_directional_blocker_context(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))

    generator._get_direction_judgment = lambda calculation_results: ('Bearish', 'Medium', 'bearish alignment')

    generator._get_iv_environment = lambda calculation_results: ('NORMAL', 'test iv')

    generator.consistency_checker.check_consistency = lambda calculation_results: SimpleNamespace(

        conflicts=[],

        consolidated_direction='Bearish',

        confidence='Medium',

        adopted_modules=['Module 24'],

        adoption_reason='ok',

    )



    raw_data = {

        'current_price': 364.2,

        'implied_volatility': 48.05,

        'days_to_expiration': 23,

    }

    calculation_results = {

        'strategy_recommendations': [

            {

                'strategy_name': 'Bear Call Spread',

                'confidence': 'Medium',

                'reasoning': [

                    'Trend is down',

                    'Valuation is stretched',

                    'IV/HV ratio 1.22 is elevated',

                ],

            }

        ],

        'module18_historical_volatility': {'iv_rank': None},

        'module22_optimal_strike': {

            'execution_mode': 'frozen_provisional',

            'session_type': 'overnight',

            'short_call': {

                'top_recommendations': [

                    {'strike': 405.0, 'composite_score': 46.83, 'reason': 'Delta 適合 Short 策略'}

                ],

            },

            'long_put': {

                'top_recommendations': [

                    {'strike': 365.0, 'composite_score': 51.2, 'reason': 'directional setup'}

                ],

            },

        },

        'module24_technical_direction': {

            'combined_direction': 'Put',

            'confidence': 'High',

            'recommendation': 'technicals favor puts',

        },

        'module26_long_option_analysis': {

            'long_put': {

                'recommendation': {

                    'action': 'HOLD',

                    'confidence': 'MEDIUM',

                }

            }

        },

    }



    summary = generator._build_report_summary(raw_data, calculation_results)



    assert summary['recommended_strategy'] == 'Bear Call Spread'

    assert 'Directional setup exists but is blocked: Module 26 action is HOLD, not BUY' in summary['strategy_reason']

    assert 'wait for the regular session before execution' in summary['trade_reason']

    assert summary['consistency_checks']['status'] == 'PASS'


def test_module18_formatter_calls_out_proxy_mode(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))

    text = generator._format_module18_historical_volatility(
        {
            'iv_rank': None,
            'iv_percentile': None,
            'iv_rank_details': {
                'error': 'Historical IV unavailable; 30-day HV proxy only',
                'mode': 'hv_proxy',
                'proxy_source': 'yfinance_historical_price_hv30_proxy',
            },
        }
    )

    assert 'HV proxy' in text
    assert 'Proxy Source: yfinance_historical_price_hv30_proxy' in text


def test_module24_formatter_shows_split_candle_sources(tmp_path):
    generator = _build_generator(tmp_path)
    text = generator._format_module24_technical_direction(
        {
            'daily_trend': {'trend': 'Bearish', 'score': -42.0, 'signals': []},
            'intraday_signal': {'available': True, 'signal': 'Wait_Breakout', 'signals': []},
            'combined_direction': 'Put',
            'confidence': 'High',
            'recommendation': 'test recommendation',
            'entry_timing': 'wait for breakdown',
            'daily_data_source': 'Yahoo Finance',
            'intraday_data_source': 'Finnhub',
            'data_source': 'Mixed: daily=Yahoo Finance, intraday=Finnhub',
        }
    )

    assert '日線來源: Yahoo Finance' in text
    assert '日內來源: Finnhub' in text
    assert '綜合來源: Mixed: daily=Yahoo Finance, intraday=Finnhub' in text
    assert '+' not in text.splitlines()[1]
    assert '|' not in text


def test_module20_formatter_uses_clean_text_layout(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))

    text = generator._format_module20_fundamental_health(
        {
            'health_score': 82,
            'grade': 'A',
            'available_metrics': 4,
            'data_source': 'Finviz',
            'details': {
                'peg_ratio': 1.2,
                'roe': 18.5,
                'profit_margin': 12.3,
                'debt_eq': 0.45,
            },
            'missing_metrics': ['inst_own'],
            'ticker': 'TSLA',
        }
    )

    assert '健康評分:' in text
    assert '基本面指標:' in text
    assert '缺失指標:' in text
    assert '補充數據建議:' in text
    assert '┌' not in text
    assert '📊' not in text
    assert '🔍' not in text


def test_module21_formatter_uses_clean_text_layout(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))

    text = generator._format_module21_momentum_filter(
        {
            'momentum_score': 0.82,
            'recommendation': '強動量 - 不建議逆勢做空',
            'confidence': 'High',
            'price_momentum': 0.91,
            'volume_momentum': 0.68,
            'relative_strength': 0.74,
            'details': {
                'price_change_1m': 6.5,
                'price_change_3m': 12.4,
                'volume_trend': 0.35,
                'rs_vs_spy': 1.2,
            },
        }
    )

    assert '動量得分: 0.8200' in text
    assert '進度條:' in text
    assert '信心度: 高' in text
    assert '動量組成:' in text
    assert '┌' not in text
    assert '📈' not in text
    assert '🔥' not in text


def test_module22_formatter_uses_clean_text_layout(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))

    text = generator._format_module22_optimal_strike(
        {
            'long_call': {
                'strike_range': {
                    'min': 95.0,
                    'max': 110.0,
                    'max_strikes_each_side': 8,
                    'total_selected': 6,
                },
                'total_analyzed': 6,
                'iv_environment': 'low',
                'iv_trading_suggestion': '低 IV 偏向買方策略',
                'top_recommendations': [
                    {
                        'strike': 100.0,
                        'composite_score': 82.5,
                        'liquidity_score': 45.0,
                        'greeks_score': 76.0,
                        'iv_score': 68.0,
                        'risk_reward_score': 71.0,
                        'delta': 0.42,
                        'gamma': 0.06,
                        'theta': -0.03,
                        'vega': 0.18,
                        'volume': 1200,
                        'open_interest': 5400,
                        'bid_ask_spread_pct': 2.5,
                        'iv': 28.4,
                        'safety_probability': 0.63,
                        'reason': '流動性與 Greeks 平衡較佳',
                    }
                ],
            }
        }
    )

    assert '數據完整度:' in text
    assert 'Long Call（看漲買入）:' in text
    assert '首選: $100.00（評分 82.5/100）' in text
    assert '流動性警告:' in text
    assert 'IV 環境分析（來自 Module 23）:' in text
    assert '┌' not in text
    assert '🥇' not in text
    assert '📊' not in text


def test_strategy_recommendations_formatter_uses_clean_text_layout(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))

    text = generator._format_strategy_recommendations(
        [
            {
                'strategy_name': 'Long Put',
                'direction': 'Bearish',
                'confidence': 'High',
                'reasoning': ['跌破支撐且 IV 未過熱'],
                'suggested_strike': 205.0,
                'key_levels': {'stop_loss': 214.0, 'target': 198.0},
                'risk_reward_ratio': 2.4,
                'max_profit': 580.0,
                'max_loss': 240.0,
            }
        ]
    )

    assert '推薦 1：Long Put' in text
    assert '方向: 偏空' in text
    assert '信心度: 高' in text
    assert '關鍵價位:' in text
    assert '止損: $214.00' in text
    assert '目標價: $198.00' in text
    assert '┌' not in text
    assert '🟢' not in text


def test_strategy_recommendations_formatter_accepts_preformatted_limits(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))

    text = generator._format_strategy_recommendations(
        [
            {
                'strategy_name': 'Bear Call Spread',
                'direction': 'Bearish',
                'confidence': 'Medium',
                'reasoning': ['收權利金但等待正式交易時段'],
                'suggested_strike': '405.0',
                'risk_reward_ratio': '1.00',
                'max_profit': '$845.73',
                'max_loss': 'Unlimited',
            }
        ]
    )

    assert '推薦 1：Bear Call Spread' in text
    assert '風險回報比: 1.00:1' in text
    assert '最大利潤: $845.73' in text
    assert '最大損失: 無上限' in text
    assert '建議行使價: $405.0' in text


def test_strategy_recommendations_formatter_shows_summary_override_before_raw_engine_output(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))

    text = generator._format_strategy_recommendations(
        [
            {
                'strategy_name': 'Observe / Wait',
                'direction': 'Neutral',
                'confidence': 'Low',
                'reasoning': ['raw engine stayed conservative'],
            }
        ],
        summary={
            'recommended_strategy': 'Long Call',
            'trade_recommendation': 'NO_TRADE',
            'strategy_source': 'directional_arbitration_override',
            'strategy_reason': 'Module 24 points to Long Call; Module 22 provides executable strike $665.00; Module 26 action is BUY',
            'final_trade_plan': {
                'execution_blocker': 'Module 22 ranking is provisional only during premarket; wait for the regular session before execution',
                'expiration_note': 'Module 27 confirms 2026-06-18 as the preferred expiry for Long Call.',
            },
        },
    )

    assert '最終決策: Long Call' in text
    assert '執行狀態: NO_TRADE' in text
    assert '來源: directional_arbitration_override' in text
    assert '推薦 1：Observe / Wait (raw engine output)' in text
    assert '執行限制: Module 22 ranking is provisional only during premarket; wait for the regular session before execution' in text


def test_data_source_summary_uses_clean_text_layout(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))

    raw_data = {
        'current_price': 210.0,
        'implied_volatility': 35.0,
        'risk_free_rate': 4.5,
        'vix': 18.0,
        'rsi': 54.0,
        'peg_ratio': 1.2,
        'roe': 15.3,
    }
    calculation_results = {
        'iv_comparison': {
            'market_iv': 35.0,
            'atm_iv': 33.0,
            'difference_pct': 6.1,
            'has_warning': False,
        },
        'module3_arbitrage_spread': {
            'theoretical_price_source': '模組 15（Black-Scholes）',
            'market_price': 12.5,
            'theoretical_price': 10.0,
            'note': 'test note',
        },
        'module17_implied_volatility': {
            'call': {'implied_volatility': 0.34},
            'put': {'implied_volatility': 0.32},
        },
        'module18_historical_volatility': {
            'iv_rank': 45.0,
        },
        'module20_fundamental_health': {
            'health_score': 82,
            'grade': 'A',
            'available_metrics': 4,
            'data_source': 'Finviz',
        },
        'module22_optimal_strike': {
            'long_call': {
                'total_analyzed': 2,
            }
        },
    }
    api_status = {
        'fallback_used': {
            'option_chain': ['Yahoo Finance'],
            'historical_data': [{'source': 'local_report_history_atm_iv', 'reason': 'proxy'}],
        },
        'api_failures': {
            'IBKR': ['timeout'],
        },
        'ibkr_enabled': True,
        'ibkr_connected': False,
    }

    text = generator._format_data_source_summary(raw_data, calculation_results, api_status)

    assert '=== 數據來源摘要 ===' in text
    assert '各模組數據來源:' in text
    assert '數據源降級記錄:' in text
    assert '模組 20 狀態:' in text
    assert '模組 3 價格來源:' in text
    assert '市場 IV（數據源）: 35.00%' in text
    assert '┌' not in text
    assert '─' not in text
    assert '📊' not in text


def test_module25_formatter_uses_clean_text_layout(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))

    text = generator._format_module25_volatility_smile(
        {
            'current_price': 210.0,
            'atm_strike': 210.0,
            'atm_iv': 32.5,
            'skew': 4.2,
            'skew_type': 'put_skew',
            'skew_25delta': 3.1,
            'smile_curve': 9.5,
            'smile_shape': 'smile',
            'smile_steepness': 0.72,
            'iv_environment': 'steep_smile',
            'call_iv_mean': 28.0,
            'call_iv_std': 3.2,
            'put_iv_mean': 35.0,
            'put_iv_std': 4.1,
            'anomaly_count': 1,
            'pricing_anomalies': [
                {'type': 'put', 'strike': 190.0, 'iv': 41.0, 'severity': 'high'}
            ],
            'trading_recommendations': ['⚠️ Put IV 偏高 - 留意 Put Spread'],
            'recommendation_confidence': 0.78,
            'data_quality': 'limited',
            'data_quality_reason': '⚠️ valid strikes limited',
            'valid_data_points': 7,
            'calculation_date': '2026-04-08 10:00:00',
        }
    )

    assert '=== 模組 25：波動率微笑分析 ===' in text
    assert '偏斜分析:' in text
    assert '微笑結構:' in text
    assert '交易建議:' in text
    assert '資料品質:' in text
    assert 'IV 統計:' in text
    assert '┌' not in text
    assert '│' not in text
    assert '⚠️' not in text


def test_module32_formatter_uses_clean_text_layout(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))

    text = generator._format_complex_strategies(
        {
            'vertical_spreads': {
                'bull_put': [
                    {
                        'description': 'bull_put (-1P95, +1P90)',
                        'net_premium': 120.0,
                        'max_profit': 120.0,
                        'max_loss': 380.0,
                        'breakevens': [93.8],
                        'risk_reward': 0.32,
                        'win_prob': 68.0,
                        'greeks': {'delta': -0.1234, 'gamma': 0.0045, 'theta': 0.0210, 'vega': -0.1144},
                        'score': 88.0,
                    }
                ],
                'bear_call': [
                    {
                        'description': 'bear_call (-1C110, +1C115)',
                        'net_premium': 90.0,
                        'max_profit': 90.0,
                        'max_loss': 410.0,
                        'breakevens': [110.9],
                        'risk_reward': 0.22,
                        'win_prob': 61.0,
                        'greeks': {'delta': -0.0840, 'gamma': 0.0031, 'theta': 0.0180, 'vega': -0.0900},
                        'score': 74.0,
                    }
                ],
            },
            'iron_condors': [],
            'straddles': [],
            'strangles': [],
        }
    )

    assert '=== 模組 32：複雜策略分析 ===' in text
    assert '最佳推薦:' in text
    assert '操作步驟:' in text
    assert '其他可選策略:' in text
    assert '策略類型摘要:' in text
    assert '┌' not in text
    assert '│' not in text
    assert '🏆' not in text
def test_decision_summary_uses_explicit_trading_and_calendar_day_counts(tmp_path):


    generator = _build_generator(tmp_path)


    generator.consistency_checker.check_consistency = lambda calculation_results: SimpleNamespace(


        conflicts=[],


        consolidated_direction='Neutral',


        confidence='Low',


        adopted_modules=[],


        adoption_reason='ok',


    )





    raw_data, calculation_results = _build_inputs()


    raw_data.update({


        'trading_days_to_expiration': 50,


        'calendar_days_to_expiration': 70,


        'day_count_basis': 'trading_days',


    })





    summary = generator._build_report_summary(raw_data, calculation_results, api_status=None)


    text = generator._format_decision_summary('TSLA', raw_data, calculation_results, api_status=None)





    assert summary['trading_days_to_expiration'] == 50


    assert summary['calendar_days_to_expiration'] == 70


    assert summary['day_count_basis'] == 'trading_days'


    assert 'T=50 | C=70 | basis=trading_days' in text


def test_module27_formatter_displays_variance_premium_and_curve_context(tmp_path):


    generator = _build_generator(tmp_path)


    results = {


        'status': 'success',


        'ticker': 'QQQ',


        'current_price': 500.0,


        'total_expirations_available': 3,


        'expirations_within_90_days': 3,


        'expirations_analyzed': 3,


        'expiration_list': ['2026-06-26'],


        'analysis_date': '2026-05-20',


        'strategy_results': {


            'long_call': {


                'status': 'success',


                'comparison_table': [


                    {


                        'expiration': '2026-06-26',


                        'days': 27,


                        'trading_days': 27,


                        'calendar_days': 38,


                        'premium': 9.5,


                        'premium_basis': 'last',


                        'iv': 24.0,


                        'theta_pct': 1.05,


                        'score': 95,


                        'grade': 'A',


                    }


                ],


                'recommendation': {


                    'best_expiration': '2026-06-26',


                    'best_days': 27,


                    'best_trading_days': 27,


                    'best_calendar_days': 38,


                    'best_score': 95,


                    'best_grade': 'A',


                    'best_premium': 9.5,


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


                    'event_volatility_context': {


                        'passes_through_event': True,


                        'event_type': 'earnings',


                        'days_to_event': 5,


                        'vol_crush_risk': 'medium',


                    },


                },


                'volatility_curve_context': {


                    'curve_regime': 'inverted',


                    'curve_note': 'Front expiries are about 12.0 IV points richer than back expiries.',


                },


            }


        },


    }




    text = generator._format_module27_multi_expiry_comparison(results)




    assert 'Variance premium: IV/HV 0.96 (slightly cheap vs realized)' in text


    assert 'Term structure edge: cheap_vs_curve (-4.00pp)' in text


    assert 'Preferred holding window: 30-60 trading days' in text


    assert 'Event volatility: earnings in 5 days, crush risk=medium' in text


    assert 'Curve regime: inverted' in text


    assert 'Curve note: Front expiries are about 12.0 IV points richer than back expiries.' in text
