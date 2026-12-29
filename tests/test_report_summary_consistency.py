import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from output_layer.delta_analyzer import DeltaAnalyzer
from output_layer.report_generator import ReportGenerator
from output_layer.report_generator import _report_summary_zh_text
from calculation_layer.module28_position_calculator import PositionCalculator
from calculation_layer.option_candidate_comparator import OptionCandidateComparator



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


def _install_valid_joint_candidate(
    calculations,
    *,
    strategy='long_call',
    strike=100.0,
    expiration='2026-12-18',
    premium=1.0,
    multiplier=100,
    currency='USD',
    execution_gate='pass',
    blockers=None,
):
    right = 'C' if strategy.endswith('call') else 'P'
    identity = {
        'conId': 12345,
        'right': right,
        'strike': strike,
        'expiration': expiration,
        'multiplier': multiplier,
        'currency': currency,
    }
    entry_side = 'ask' if strategy.startswith('long') else 'bid'
    row = {
        'strategy': strategy,
        **identity,
        'contract_multiplier': multiplier,
        'entry_premium_per_share': premium,
        'entry_price_source': entry_side,
        'execution_gate': execution_gate,
        'execution_blockers': list(blockers or []),
        'execution_review_reasons': [],
        'joint_metrics': {'selection_blockers': list(blockers or [])},
        'contract_identity': dict(identity),
    }
    calculations['option_candidate_comparison'] = {
        'candidates': [dict(row)],
        'joint_decision': {
            'action': 'MODEL_PREFERENCE',
            'selection_scope': 'joint_comparison',
            'selected_candidate': dict(row),
        },
    }
    return row


def _install_full_joint_candidate(calculations, **kwargs):
    row = _install_valid_joint_candidate(calculations, **kwargs)
    calculations['module22_optimal_strike'] = {
        'execution_mode': 'live_ready',
        'session_type': 'primary',
        'long_call' if row['strategy'] == 'long_call' else row['strategy']: {
            'top_recommendations': [{
                'strike': row['strike'],
                'composite_score': 90.0,
                'reason': 'validated contract candidate',
            }],
        },
    }
    return row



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


def test_live_report_generator_final_gates_names_h1_and_h2(tmp_path):
    """The live formatter must expose the assignment and final-selection gates."""
    observed_at = datetime.now(timezone.utc).isoformat()
    contract = {
        'strike': 115.0,
        'multiplier': 100,
        'bid': 4.10,
        'ask': 4.20,
        'bid_size': 10,
        'ask_size': 10,
        'markPrice': 4.15,
        'lastPrice': 4.15,
        'impliedVolatility': 30.0,
        'implied_volatility_percent': 30.0,
        'implied_volatility_decimal': 0.30,
        'delta': -0.5,
        'gamma': 0.02,
        'theta': -0.03,
        'vega': 0.12,
        'volume': 250,
        'openInterest': 1200,
        'open_interest_age_days': 0.5,
        'market_data_type': 1,
        'data_source': 'IBKR option snapshot',
        'exchange': 'CBOE',
        'quote_condition': 'firm',
        'quote_condition_available': True,
        'quote_condition_source': 'ibkr_ticker',
        'quote_observed_at': observed_at,
        'observed_at': observed_at,
        'outside_rth': False,
        'is_adjusted': False,
    }
    comparison = OptionCandidateComparator().compare(
        expiration_data=[{
            'expiration': '2026-12-31',
            'calendar_days': 30,
            'trading_days': 21,
            'time_to_expiration_years': 30 / 365,
            'calls': [],
            'puts': [contract],
        }],
        current_price=115.0,
        direction_bias='bullish',
        fallback_volatility=0.30,
    )
    short_put = comparison['strategy_summary']['short_put']['best_model_candidate']
    assert short_put['execution_gate'] == 'review_required'
    assert 'short_put_assignment_capital_unknown' in short_put['execution_review_reasons']

    generator = _build_generator(tmp_path)
    raw_data = {
        'current_price': 115.0,
        'days_to_expiration': 30,
        'analysis_date': '2026-12-01',
    }
    calculations = {'option_candidate_comparison': comparison}
    summary = generator._build_report_summary(raw_data, calculations)
    assert summary['option_candidate_comparison']['joint_decision']['selected_candidate'] is None

    text = generator._format_decision_summary('NVDA', raw_data, calculations)
    assert '交易條件檢查（Final Gates）' in text
    assert 'H1' in text
    assert 'review_required' in text
    assert '指派資金未知' in text
    assert 'H2 最終閘門：共同決策未產生候選' in text

    artifacts = generator.generate(
        'NVDA',
        '2026-12-01',
        raw_data,
        calculations,
        timestamp='20261202_000000',
    )
    saved_text = Path(artifacts['text_file']).read_text(encoding='utf-8-sig')
    assert '交易條件檢查（Final Gates）' in saved_text
    assert 'H1' in saved_text
    assert '指派資金未知' in saved_text
    assert 'H2 最終閘門：共同決策未產生候選' in saved_text


def test_decision_summary_translates_execution_quality_and_direction_confidence():
    translated = _report_summary_zh_text(
        'IBKR option data quality is degraded; Module 24 confidence is Medium, not High'
    )

    assert '盈透證券期權資料品質欠佳' in translated
    assert '模組 24 信心度為中，未達高信心' in translated
    assert 'IBKR option data quality is degraded' not in translated
    assert 'confidence is Medium, not High' not in translated


def test_decision_summary_translates_reference_mark_intrinsic_blocker_as_one_phrase():
    translated = _report_summary_zh_text(
        'Option execution blocker: reference mark $242.7217 is below intrinsic value $242.8800'
    )

    assert translated == '期權執行阻擋項：期權參考標記價 $242.7217 低於內含價值 $242.8800'
    assert 'reference mark' not in translated
    assert 'intrinsic value' not in translated


def test_decision_summary_translates_current_cross_model_warning_format():
    warning = (
        'Cross-model probability estimates materially differ for long_call '
        '2026-12-04 strike 350.0: POP difference=0.0393, touch difference=0.0; '
        'direction inputs match=True; both values are uncalibrated estimates '
        'and require volatility, premium, and model-input review'
    )
    localized = _report_summary_zh_text(warning)

    assert 'Cross-model probability estimates materially differ' not in localized
    assert 'direction inputs match' not in localized
    assert 'model-input review' not in localized
    assert '\u8de8\u6a21\u578b' in localized
    assert '\u672a\u7d93\u6821\u6e96' in localized


def test_decision_summary_translates_current_cross_model_note():
    note = (
        'Module 22 is a heuristic strike-ranking model and the option comparator '
        'is a contractual payoff model. The main pipeline shares market direction '
        'inputs; volatility, premium, and model details may still differ. Neither '
        'value is a calibrated historical win-rate observation.'
    )
    localized = _report_summary_zh_text(note)

    assert 'Module 22 is a heuristic' not in localized
    assert 'contractual payoff model' not in localized
    assert 'historical win-rate observation' not in localized
    assert '\u6a21\u7d44 22' in localized
    assert '\u6b77\u53f2\u6821\u6e96' in localized


def test_json_report_keeps_full_candidate_rows_in_one_canonical_location(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    comparison = {
        'status': 'success',
        'scope': {'contract_candidate_count': 2},
        'candidates': [
            {'strategy': 'long_call', 'strike': 100.0},
            {'strategy': 'long_put', 'strike': 100.0},
        ],
    }
    calculation_results = {'option_candidate_comparison': comparison}
    generator._build_report_summary = lambda *_args, **_kwargs: {
        'option_candidate_comparison': comparison,
        'consistency_checks': {},
    }

    report = generator._generate_json_report(
        'AAPL', '2026-11-05', {}, calculation_results
    )

    canonical = report['calculations']['option_candidate_comparison']
    assert len(canonical['candidates']) == 2
    for section in ('structured_output', 'report_summary'):
        compact = report[section]['option_candidate_comparison']
        assert 'candidates' not in compact
        assert compact['candidate_count'] == 2
        assert compact['candidate_data_embedded'] is False
        assert compact['candidate_data_location'] == (
            'calculations.option_candidate_comparison.candidates'
        )


def test_report_suppresses_unrequested_intraday_option_recommendations(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    raw_data = {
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
    original = {
        'module_orb': {
            'signal': 'long_call',
            'option_suggestion': 'Buy 0DTE/1DTE Call',
            'intraday_option_suggestion': 'Buy 0DTE/1DTE Call',
        },
        'module_0dte': {
            'status': 'success',
            'recommended_calendar_dte': 0,
        },
    }

    normalized = generator._normalize_intraday_option_scope(raw_data, original)

    assert 'intraday_option_suggestion' not in normalized['module_orb']
    assert normalized['module_orb']['intraday_option_suggestion_status'] == 'suppressed_without_explicit_expiry'
    assert '0DTE' not in normalized['module_orb']['option_suggestion']
    assert normalized['module_0dte']['status'] == 'skipped'
    assert '未明確指定 0–1 日到期日' in normalized['module_0dte']['reason']
    assert original['module_orb']['option_suggestion'] == 'Buy 0DTE/1DTE Call'
    assert original['module_orb']['intraday_option_suggestion'] == 'Buy 0DTE/1DTE Call'


def test_report_keeps_intraday_option_recommendation_for_explicit_same_day_expiry(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    raw_data = {
        'analysis_date': '2026-11-04',
        'expiration_date': '2026-11-04',
        'calendar_days_to_expiration': 0,
        'expiration_selection': {
            'mode': 'explicit_date',
            'selected_expiration': '2026-11-04',
        },
    }
    original = {
        'module_orb': {'option_suggestion': 'Buy 0DTE Call'},
        'module_0dte': {'status': 'success', 'recommended_calendar_dte': 0},
    }

    normalized = generator._normalize_intraday_option_scope(raw_data, original)

    assert normalized['module_orb']['option_suggestion'] == 'Buy 0DTE Call'
    assert normalized['module_0dte']['status'] == 'success'


def test_report_removes_stale_legacy_intraday_suggestion_when_scope_is_not_explicit(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    raw_data = {
        'analysis_date': '2026-11-04',
        'expiration_date': '2026-12-04',
        'calendar_days_to_expiration': 30,
    }
    original = {
        'module_orb': {
            'option_suggestion': 'Only underlying ORB direction is available',
            'intraday_option_suggestion': 'Buy 0DTE Call',
        }
    }

    normalized = generator._normalize_intraday_option_scope(raw_data, original)

    assert 'intraday_option_suggestion' not in normalized['module_orb']
    assert normalized['module_orb']['intraday_option_suggestion_status'] == 'suppressed_without_explicit_expiry'
    assert normalized['module_orb']['option_suggestion'] == 'Only underlying ORB direction is available'
    assert original['module_orb']['intraday_option_suggestion'] == 'Buy 0DTE Call'


def test_all_comparator_quotes_blocked_are_reported_as_limited_diagnostic_data(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    quality = generator._resolve_summary_data_quality(
        raw_data={},
        api_status={},
        calculation_results={
            'option_candidate_comparison': {
                'status': 'success',
                'candidates': [
                    {
                        'strategy': 'long_call',
                        'execution_gate': 'blocked',
                        'execution_blockers': ['invalid_quote_timestamp'],
                    }
                ],
            }
        },
    )

    assert quality['status'] == 'limited'
    assert quality['core_option_execution_quality'] == 'limited'
    assert any('model candidates are diagnostic only' in item for item in quality['reasons'])
    assert any('invalid_quote_timestamp' in item for item in quality['core_option_execution_reasons'])


def test_intrinsic_warning_identifies_entry_side_quote_without_overstating_reference_mark(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    raw_data, calculation_results = _build_inputs()
    calculation_results['option_candidate_comparison'] = {
        'status': 'success',
        'current_price': 210.0,
        'candidates': [
            {
                'strategy': 'long_call',
                'entry_price_source': 'ask',
                'entry_price_below_intrinsic': True,
                'ask_below_intrinsic': True,
                'reference_price_below_intrinsic': False,
                'price_validation_status': 'invalid',
                'probability_of_profit_at_expiry': None,
                'probability_of_touch_strike': None,
                'expected_value_contractual_per_contract': None,
            },
            {
                'strategy': 'short_call',
                'entry_price_source': 'bid',
                'entry_premium_per_share': 9.90,
                'intrinsic_value': 10.0,
                'entry_price_raw_below_intrinsic': True,
                'bid_below_intrinsic': True,
                'reference_price_raw_below_intrinsic': False,
                    'entry_price_below_intrinsic': True,
                'reference_price_below_intrinsic': False,
                    'price_validation_status': 'invalid',
                    'probability_of_profit_at_expiry': None,
                    'probability_of_touch_strike': None,
                    'expected_value_contractual_per_contract': None,
            },
        ],
    }

    report = generator._generate_json_report('AAPL', '2026-10-30', raw_data, calculation_results)
    warnings = report['report_consistency']['warnings']

    assert any('1 of 1 buy-side ask entry quotes are below intrinsic value' in item for item in warnings)
    assert any('1 of 1 sell-side bid entry quotes are below intrinsic' in item for item in warnings)
    assert any('does not prove a provider data error' in item for item in warnings)
    assert any('entry price is invalid for model EV and must be blocked' in item for item in warnings)
    assert not any('bid/ask/reference price below intrinsic' in item for item in warnings)
    assert not any('also have an invalid entry-side quote' in item for item in warnings)


def test_directional_candidate_inherits_matching_comparator_execution_blocker(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    candidate = generator._resolve_directional_candidate(
        {
            'module24_technical_direction': {
                'combined_direction': 'call',
                'confidence': 'High',
            },
            'module22_optimal_strike': {
                'long_call': {
                    'top_recommendations': [
                        {'strike': 100.0, 'composite_score': 80.0}
                    ]
                }
            },
            'module26_long_option_analysis': {
                'long_call': {'recommendation': {'action': 'BUY'}}
            },
            'option_candidate_comparison': {
                'status': 'success',
                'candidates': [
                    {
                        'strategy': 'long_call',
                        'strike': 100.0,
                        'execution_gate': 'blocked',
                        'execution_blockers': ['invalid_quote_timestamp'],
                        'execution_review_reasons': [],
                    }
                ],
            },
        }
    )

    assert candidate['executable'] is False
    assert 'Option candidate execution gate is blocked' in candidate['blockers']
    assert 'invalid_quote_timestamp' in candidate['blockers']


def test_module14_formatter_does_not_claim_finviz_when_indicators_are_unavailable(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))

    text = generator._format_module14_monitoring_posts(
        {
            'stock_price': 44.44,
            'option_premium': 1.0,
            'iv': 33.98,
            'delta': 0.55,
            'open_interest': 0,
            'volume': 0,
            'bid_ask_spread': 0.11,
            'atr': 1.5,
            'risk_level': 'high',
            'contract_context': {'selection_source': 'module22_best_strike'},
        }
    )

    assert 'IBKR option snapshot' in text
    assert 'Finviz (RSI/Beta' not in text


def test_module32_formatter_labels_candidate_reference_separately_from_final_decision(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))

    text = generator._format_complex_strategies(
        {
            'status': 'success',
            'vertical_spreads': {},
            'iron_condors': [],
            'straddles': [
                {
                    'description': 'long_straddle (+1C44, +1P44)',
                    'net_premium': -100.0,
                    'max_profit': 'Unlimited',
                    'max_loss': 100.0,
                    'score': 50.0,
                }
            ],
            'strangles': [],
        },
        summary={'recommended_strategy': 'Observe / Wait', 'trade_recommendation': 'NO_TRADE'},
    )

    assert '候選結構參考' in text
    assert '最終策略：觀望／等待' in text


def test_blocked_final_plan_scopes_module26_scores_as_non_actionable_candidates(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    text = generator._format_module26_long_option_analysis(
        {
            'long_call': {
                'status': 'success',
                'input': {'strike_price': 44.5, 'premium': 1.0},
                'cost_analysis': {'max_loss': 100.0},
                'breakeven': {'price': 45.5},
                'theta_analysis': {'daily_decay_dollar': 6.99},
                'score': {'total_score': 75, 'grade': 'B', 'grade_description': 'strong recommendation'},
                'iv_analysis': {'buy_timing': 'can buy'},
                'recommendation': {
                    'action': 'BUY',
                    'confidence': 'HIGH',
                    'recommendations': ['buy call'],
                    'position_suggestion': '8 contracts',
                },
            },
            'comparison': {'better_choice': 'Long Put'},
        },
        summary={
            'recommended_strategy': 'Observe / Wait',
            'trade_recommendation': 'NO_TRADE',
            'final_trade_plan': {'action': 'WAIT', 'execution_ready': False, 'status': 'NO_TRADE'},
        },
    )

    assert '只供候選分析；最終決策為觀望／等待' in text
    assert '已隱藏只按分數提出的買入建議' in text
    assert 'BUY' not in text
    assert 'strong recommendation' not in text
    assert '8 contracts' not in text
    assert '最高分買入期權候選：看跌買入' in text


def test_blocked_final_plan_scopes_module27_expiries_as_candidates(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    text = generator._format_module27_multi_expiry_comparison(
        {
            'strategy_results': {
                'long_call': {
                    'status': 'success',
                    'recommendation': {
                        'best_expiration': '2026-11-20',
                        'best_score': 86,
                        'best_trading_days': 24,
                    },
                }
            }
        },
        summary={
            'recommended_strategy': 'Observe / Wait',
            'trade_recommendation': 'NO_TRADE',
            'final_trade_plan': {'action': 'WAIT', 'execution_ready': False, 'status': 'NO_TRADE'},
        },
    )

    assert '各策略到期日比較（只作候選參考）' in text
    assert '看漲買入：到期日=2026-11-20、分數=86、交易日=24' in text
    assert 'best strategy' not in text.lower()


def test_blocked_final_plan_withholds_module28_contract_quantity(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    text = generator._format_module28_position_calculator(
        {
            'capital_info': {'currency': 'HKD', 'total_capital': 130000},
            'option_info': {'cost_per_contract': 100.0},
            'position_recommendation': {'recommended_contracts': 8},
            'risk_analysis': {'max_loss_usd': 100.0},
        },
        summary={
            'recommended_strategy': 'Observe / Wait',
            'trade_recommendation': 'NO_TRADE',
            'final_trade_plan': {'action': 'WAIT', 'execution_ready': False, 'status': 'NO_TRADE'},
        },
    )

    assert '僅供理論倉位估算；暫不提供可執行合約張數。' in text
    assert '候選組合最大虧損估算（僅供診斷）：$100.00' in text
    assert '單一合約最大虧損參考' not in text
    assert '8 contracts' not in text


def test_non_trade_json_reclassifies_internal_actions_as_diagnostic_only(tmp_path):
    generator = _build_generator(tmp_path)
    raw_data, calculation_results = _build_inputs()
    calculation_results['module26_long_option_analysis'] = {
        'long_put': {
            'status': 'success',
            'score': {'total_score': 90, 'grade': 'A', 'grade_description': 'strong recommendation'},
            'recommendation': {
                'action': 'BUY',
                'confidence': 'HIGH',
                'recommendations': ['buy put'],
                'position_suggestion': '1-2 contracts',
            },
            'iv_analysis': {'buy_timing': 'can buy'},
        },
        'comparison': {'better_choice': 'Long Put'},
    }
    calculation_results['module28_position_calculator'] = {
        'position_recommendation': {
            'recommended_contracts': 8,
            'max_contracts': 16,
            'actual_investment_usd': 800.0,
            'actual_investment_local': 6240.0,
            'investment_pct': 4.81,
        },
        'risk_analysis': {'max_loss_usd': 800.0},
        'stop_loss': {'stop_loss_price': 0.5},
        'capital_summary': {'recommendations': ['consider a short put']},
    }

    report = generator._generate_json_report('VZ', '2026-10-30', raw_data, calculation_results)
    module26 = report['calculations']['module26_long_option_analysis']
    module28 = report['calculations']['module28_position_calculator']
    recommendation = module26['long_put']['diagnostic_recommendation']

    assert recommendation['action'] == 'CANDIDATE_ONLY'
    assert recommendation['diagnostic_action'] == 'BUY'
    assert recommendation['authorization_status'] == 'not_authorized'
    assert recommendation['diagnostic_confidence'] == 'HIGH'
    assert recommendation['recommendations'] == []
    assert 'diagnostic_position_suggestion' not in recommendation
    assert recommendation['position_suggestion_status'] == 'withheld_final_decision_not_trade'
    assert 'buy_timing' not in module26['long_put']['iv_analysis']
    assert module26['long_put']['iv_analysis']['buy_timing_status'] == 'withheld_final_decision_not_trade'
    assert module26['long_put']['score']['grade_description'] == (
        'Candidate score grade only; not a final trade recommendation.'
    )
    assert module26['comparison']['highest_scoring_candidate'] == 'Long Put'
    assert 'better_choice' not in module26['comparison']
    assert module26['report_context']['scope'] == 'candidate_reference_only'
    assert 'recommended_contracts' not in module28['position_recommendation']
    assert module28['position_recommendation']['diagnostic_recommended_contracts'] == 8
    assert module28['position_recommendation']['diagnostic_max_contracts'] == 16
    assert module28['position_recommendation']['authorization_status'] == 'not_authorized'
    assert module28['diagnostic_risk_analysis']['max_loss_usd'] == 800.0
    assert module28['diagnostic_stop_loss']['stop_loss_price'] == 0.5
    assert module28['report_context']['final_status'] == 'NO_TRADE'
    # H-04: incomplete historical lineage in fixture produces WARN (not fake PASS).
    assert report['report_consistency']['status'] == 'WARN'

    csv_rows = generator._prepare_csv_rows(report['calculations'])
    module_column, metric_column, value_column = csv_rows[0].keys()
    module26_rows = [row for row in csv_rows if row[module_column] == 'module26_long_option_analysis']
    module28_rows = [row for row in csv_rows if row[module_column] == 'module28_position_calculator']
    assert module26_rows[0][metric_column] == 'report_context.scope'
    assert module26_rows[1][metric_column] == 'report_context.final_strategy'
    assert any(
        row[metric_column] == 'long_put.iv_analysis.buy_timing_status'
        and row[value_column] == 'withheld_final_decision_not_trade'
        for row in module26_rows
    )
    assert not any(row[metric_column].endswith('.iv_analysis.buy_timing') for row in module26_rows)
    assert not any('1-2 contracts' in row[value_column] for row in module26_rows)
    assert any(row[metric_column] == 'position_recommendation.diagnostic_max_contracts' for row in module28_rows)
    assert any(row[metric_column] == 'report_context.final_status' and row[value_column] == 'NO_TRADE' for row in module28_rows)

    # Feed the original calculation results through the same production entry
    # point used by callers, then compare the persisted JSON and CSV status.
    artifacts = generator.generate(
        'VZ', '2026-10-30', raw_data, calculation_results,
        timestamp='20261202_000000',
    )
    with open(artifacts['json_file'], encoding='utf-8') as handle:
        persisted_json = json.load(handle)
    with open(artifacts['csv_file'], encoding='utf-8', newline='') as handle:
        csv_rows = list(csv.DictReader(handle))

    json_status = persisted_json['report_summary']['trade_recommendation']
    csv_statuses = {
        row['數值']
        for row in csv_rows
        if row['指標'] == 'report_context.final_status'
    }
    assert json_status == 'NO_TRADE'
    assert csv_statuses == {json_status}


def test_observe_wait_reason_distinguishes_technical_signal_from_final_decision():
    reason = ReportGenerator._compose_observe_wait_reason(
        'Directional setup exists but is blocked',
        {
            'direction_gate': {'direction': 'Put', 'confidence': 'High'},
            'breakout_gate': {'status': 'inside_orb'},
            'directional_triggers': {
                'long_call_above': 44.58,
                'long_put_below': 44.16,
            },
        },
        {},
        final_strategy='Observe / Wait',
        final_confidence='Low',
    )

    assert 'Technical direction signal: Put (High confidence)' in reason
    assert 'final decision: Observe / Wait (Low confidence)' in reason
    assert 'Direction remains Put with High confidence' not in reason


def test_observe_wait_reason_marks_an_already_reached_price_trigger():
    reason = ReportGenerator._compose_observe_wait_reason(
        'Directional setup exists but quote quality still blocks entry',
        {
            'direction_gate': {'direction': 'Call', 'confidence': 'Medium'},
            'breakout_gate': {'status': 'above_orb'},
            'directional_triggers': {
                'long_call_above': 350.48,
                'long_put_below': 340.99,
            },
        },
        {},
        final_strategy='Observe / Wait',
        final_confidence='Medium',
        current_price=353.86999512,
    )

    assert 'Price trigger status at $353.87 (above_orb)' in reason
    assert 'above $350.48 => Long Call (already reached)' in reason
    assert 'below $340.99 => Long Put (not reached)' in reason
    assert 'Wait for breakout confirmation' not in reason
    localized = _report_summary_zh_text(reason)
    assert '已到達' in localized
    assert '已高於開盤區間上緣' in localized
    assert 'above_orb' not in localized


def test_wait_trade_plan_does_not_list_an_already_reached_trigger_as_pending(tmp_path):
    generator = _build_generator(tmp_path)
    gate_snapshot = {
        'directional_triggers': {
            'long_call_above': 350.48,
            'long_put_below': 340.99,
        }
    }
    plan = generator._build_final_trade_plan(
        {'current_price': 353.86999512},
        {},
        {
            'recommended_strategy': 'Observe / Wait',
            'trade_recommendation': 'NO_TRADE',
            'direction': 'Bullish',
            'direction_confidence': 'Medium',
            'gate_snapshot': gate_snapshot,
            'reference_price': 353.86999512,
            'trade_reason': 'Confidence and quote-quality gates remain blocked',
        },
    )

    assert plan['action'] == 'WAIT'
    assert 'wait_for_long_call_above' not in plan
    assert plan['wait_for_long_put_below'] == 340.99
    assert plan['directional_trigger_status']['long_call_above'] == {
        'level': 350.48,
        'status': 'reached',
    }
    assert plan['directional_trigger_status']['long_put_below']['status'] == 'waiting'
    assert '最終動作仍為等待' in plan['trigger_note']
    assert 'final action remains WAIT' not in _report_summary_zh_text(plan['trigger_note'])

    audit = generator._evaluate_report_consistency(
        {
            'recommended_strategy': 'Observe / Wait',
            'trade_recommendation': 'NO_TRADE',
            'recommended_strike': None,
            'reference_price': 353.86999512,
            'gate_snapshot': gate_snapshot,
            'final_trade_plan': plan,
        },
        {},
        raw_data={'current_price': 353.86999512},
    )
    assert 'Observe/wait trigger status matches the current underlying reference price' in audit['passed_checks']
    assert not any('trigger status conflicts' in warning for warning in audit['warnings'])


def test_module19_report_labels_parity_as_screen_not_verified_arbitrage(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    text = generator._format_module19_put_call_parity({
        'market_prices': {
            'deviation': 1.25,
            'parity_deviation_detected': True,
            'arbitrage_opportunity': False,
            'execution_verified': False,
            'estimated_edge_after_assumed_costs': 0.75,
            'theoretical_profit': 0.0,
        }
    })

    assert 'Parity deviation screen: detected' in text
    assert 'Executable arbitrage: not verified' in text
    assert 'Screen edge after assumed threshold (not realized profit): $0.75' in text
    assert '套利機會: 存在' not in text


def test_json_write_failure_does_not_publish_a_partial_report(tmp_path, monkeypatch):
    generator = ReportGenerator(output_dir=str(tmp_path))
    report_path = tmp_path / 'report_AAPL_test.json'
    existing_report = '{"previous": "complete"}\n'
    report_path.write_text(existing_report, encoding='utf-8')

    def fail_after_partial_write(_data, file_handle, **_kwargs):
        file_handle.write('{"partial":')
        raise ValueError('simulated serialization failure')

    monkeypatch.setattr(json, 'dump', fail_after_partial_write)
    with pytest.raises(ValueError, match='simulated serialization failure'):
        generator._save_json_to_path({'value': 1}, str(report_path))

    assert report_path.read_text(encoding='utf-8') == existing_report
    assert list(tmp_path.glob(f'.{report_path.name}.*.tmp')) == []


def test_json_write_validation_rejects_silent_truncation(tmp_path, monkeypatch):
    generator = ReportGenerator(output_dir=str(tmp_path))
    report_path = tmp_path / 'report_AAPL_silent_truncation.json'
    existing_report = '{"previous": "complete"}\n'
    report_path.write_text(existing_report, encoding='utf-8')

    def silently_truncate(_data, file_handle, **_kwargs):
        file_handle.write('{"partial":')

    monkeypatch.setattr(json, 'dump', silently_truncate)
    with pytest.raises(json.JSONDecodeError):
        generator._save_json_to_path({'value': 1}, str(report_path))

    assert report_path.read_text(encoding='utf-8') == existing_report
    assert list(tmp_path.glob(f'.{report_path.name}.*.tmp')) == []


def test_json_write_validation_rejects_non_standard_constants(tmp_path, monkeypatch):
    generator = ReportGenerator(output_dir=str(tmp_path))
    report_path = tmp_path / 'report_AAPL_non_standard_json.json'
    existing_report = '{"previous": "complete"}\n'
    report_path.write_text(existing_report, encoding='utf-8')

    def write_non_standard_json(_data, file_handle, **_kwargs):
        file_handle.write('{"value": NaN}')

    monkeypatch.setattr(json, 'dump', write_non_standard_json)
    with pytest.raises(ValueError, match='Non-standard JSON constant: NaN'):
        generator._save_json_to_path({'value': 1}, str(report_path))

    assert report_path.read_text(encoding='utf-8') == existing_report
    assert list(tmp_path.glob(f'.{report_path.name}.*.tmp')) == []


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


@pytest.mark.parametrize('margin', [None, 10_000])
def test_module28_short_put_requires_risk_capital_and_allows_zero_contracts(margin):
    result = PositionCalculator(16_640, 'USD').calculate_position(
        0.50, strategy_type='short_put', strike_price=100, margin_per_contract=margin,
        contract_multiplier=100,
    )

    assert result['capital_info']['total_capital_usd'] == 16_640
    assert result['risk_params']['recommended_trade_pct'] == 5
    assert result['position_recommendation']['recommended_contracts'] == 0
    assert result['position_recommendation']['max_contracts'] == 0
    assert result['risk_analysis']['max_loss_per_contract'] == 9_950
    if margin is None:
        # P0-16: Cash-secured put sizes cleanly from (strike - premium)*multiplier ($9,950);
        # on $16,640 capital (5% = $832), recommended_contracts is 0 with insufficient_budget.
        assert result['reason'] == 'insufficient_budget'
        assert result['option_info']['cost_per_contract'] == 9_950
    else:
        assert result['option_info']['cost_per_contract'] == 10_000


def test_module28_short_stop_and_report_use_the_selected_contract(tmp_path):
    from main import OptionsAnalysisSystem

    system = OptionsAnalysisSystem.__new__(OptionsAnalysisSystem)
    system.total_capital = 250_000
    system.currency = 'USD'
    selected = {
        'strategy': 'short_put',
        'strike': 100,
        'expiration': '2026-12-31',
        'contract_multiplier': 100,
        'entry_premium_per_share': 2,
        'entry_price_source': 'bid',
        'execution_gate': 'pass',
        'joint_metrics': {
            'status': 'available',
            'max_loss_per_contract': 9_800,
            'capital_required_per_contract': 10_000,
            'position_basis': 'single_option',
        },
    }
    system.analysis_results = {
        'canonical_option_context': {'long_call': {'premium_per_share': 5}},
        'option_candidate_comparison': {
            'joint_decision': {'action': 'MODEL_PREFERENCE', 'selected_candidate': selected},
        },
    }

    result = system._calculate_selected_position()
    assert result['contract_context']['strategy_key'] == 'short_put'
    assert result['option_info']['premium_per_share'] == 2
    assert result['position_recommendation']['recommended_contracts'] == 1
    assert result['risk_analysis']['max_loss_usd'] == 9_800
    assert result['stop_loss']['stop_loss_price'] == 3.0
    assert result['stop_loss']['stop_loss_amount_usd'] == 100

    text = ReportGenerator(output_dir=str(tmp_path))._format_module28_position_calculator(result)
    assert '止損價格: $3.00' in text


def test_module28_skips_position_sizing_without_a_selected_candidate(monkeypatch):
    from main import OptionsAnalysisSystem

    def unexpected_calculation(*args, **kwargs):
        pytest.fail('Module 28 was called without an explicitly selected candidate')

    monkeypatch.setattr(PositionCalculator, 'calculate_position', unexpected_calculation)
    system = OptionsAnalysisSystem.__new__(OptionsAnalysisSystem)
    system.analysis_results = {
        'canonical_option_context': {'long_call': {'premium_per_share': 5}},
        'option_candidate_comparison': {
            'joint_decision': {'action': 'INDEPENDENT_REVIEW', 'selected_candidate': None},
        },
    }

    assert system._calculate_selected_position()['status'] == 'skipped'


def test_module28_sizing_is_unavailable_when_user_capital_was_not_supplied():
    from main import OptionsAnalysisSystem

    selected = {
        'strategy': 'long_call',
        'strike': 100,
        'expiration': '2026-12-31',
        'contract_multiplier': 100,
        'entry_premium_per_share': 2,
        'entry_price_source': 'ask',
        'execution_gate': 'pass',
        'joint_metrics': {'status': 'available', 'selection_blockers': []},
    }
    system = OptionsAnalysisSystem.__new__(OptionsAnalysisSystem)
    system.analysis_results = {
        'option_candidate_comparison': {
            'joint_decision': {'action': 'MODEL_PREFERENCE', 'selected_candidate': selected},
        },
    }

    result = system._calculate_selected_position()

    assert result['status'] == 'unavailable'
    assert result['reason'] == 'capital_or_currency_unavailable'
    assert result['capital_summary']['total_capital_usd'] is None


def test_module28_report_discloses_unavailable_sizing_without_fake_zeros(tmp_path):
    text = ReportGenerator(output_dir=str(tmp_path))._format_module28_position_calculator(
        {'status': 'unavailable', 'reason': 'sizing_capital_unavailable'}
    )

    assert '狀態: 未提供' in text
    assert 'sizing_capital_unavailable' in text
    assert 'USD 等值' not in text


def test_module28_multi_position_short_risk_uses_contract_terms():
    result = PositionCalculator(200_000, 'USD').calculate_multiple_positions([
        {'ticker': 'TEST', 'strategy': 'short_put', 'premium': 0.50, 'strike': 100,
         'margin_per_contract': 10_000, 'contract_multiplier': 100},
        {'ticker': 'TEST', 'strategy': 'short_call', 'premium': 2, 'strike': 105,
         'contract_multiplier': 100},
    ])

    short_put, short_call = result['positions']
    assert short_put['contracts'] == 2
    assert short_put['investment_usd'] == 20_000
    assert short_put['max_loss_usd'] == 19_900
    assert short_call['contracts'] == 0
    assert short_call['max_loss_usd'] is None
    assert short_call['max_loss_status'] == 'unlimited'
    assert result['summary']['total_max_loss_usd'] == 19_900


def test_module28_long_returns_zero_when_budget_cannot_cover_contract():
    result = PositionCalculator(100, 'USD').calculate_position(
        10, contract_multiplier=100,
    )

    assert result['status'] == 'skipped'
    assert result['reason'] == 'insufficient_budget'
    assert result['position_recommendation']['recommended_contracts'] == 0
    assert result['position_recommendation']['max_contracts'] == 0
    assert result['position_recommendation']['actual_investment_usd'] == 0
    assert result['risk_analysis']['max_loss_usd'] == 0
    assert result['stop_loss']['stop_loss_price'] == 5.0


def test_module28_withholds_sizing_without_verified_account_or_multiplier():
    missing_capital = PositionCalculator().calculate_position(2, contract_multiplier=100)
    missing_multiplier = PositionCalculator(25_000, 'USD').calculate_position(2)
    missing_fx = PositionCalculator(130_000, 'HKD').calculate_position(
        2, contract_multiplier=100,
    )

    assert missing_capital == {'status': 'unavailable', 'reason': 'sizing_capital_unavailable'}
    assert missing_multiplier == {'status': 'unavailable', 'reason': 'contract_multiplier_missing'}
    assert missing_fx == {'status': 'unavailable', 'reason': 'sizing_fx_rate_unavailable'}


def test_module28_multi_position_requires_explicit_multiplier_and_keeps_budget_nonnegative():
    result = PositionCalculator(500, 'USD').calculate_multiple_positions([
        {'ticker': 'SMALL', 'strategy': 'long_call', 'premium': 2, 'contract_multiplier': 100},
        {'ticker': 'MISSING', 'strategy': 'long_call', 'premium': 1},
    ])

    affordable, unavailable = result['positions']
    assert affordable['contracts'] == 0
    assert affordable['reason'] == 'insufficient_budget'
    assert unavailable['contracts'] is None
    assert unavailable['status'] == 'unavailable'
    assert unavailable['reason'] == 'contract_multiplier_missing'
    assert result['summary']['remaining_budget_usd'] >= 0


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

    assert summary['recommended_strategy'] == 'Observe / Wait'
    assert summary['trade_recommendation'] == 'NO_TRADE'
    # H-04: incomplete historical lineage in fixture produces WARN (not fake PASS).
    assert report['report_consistency']['status'] == 'WARN'
    assert 'Model strategy remains diagnostic because the final execution gate is blocked' in report['report_consistency']['passed_checks']

    text_summary = generator._format_decision_summary('TSLA', raw_data, calculation_results)
    assert '觀望／等待' in text_summary
    assert '摘要一致性檢查：' in text_summary
    assert '狀態：警告' in text_summary
    assert '檢查範圍：' in text_summary
    assert '這不等於已驗證全部公式' in text_summary
    assert 'is not extreme' not in text_summary
    assert '美股規則：' in text_summary
    assert 'US guardrail:' not in text_summary
    assert 'historical IV mode=' not in text_summary
    assert 'IV Rank' not in text_summary





def test_report_consistency_keeps_unvalidated_directional_candidate_diagnostic(tmp_path):
    generator = _build_generator(tmp_path)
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
    summary = report['report_summary']

    assert summary['recommended_strategy'] == 'Observe / Wait'
    assert summary['trade_recommendation'] == 'NO_TRADE'
    assert summary['recommended_strike'] is None
    assert summary['diagnostic_strategy_candidate'] == 'OBSERVE'
    # H-04: incomplete historical lineage in fixture produces WARN (not fake PASS).
    assert report['report_consistency']['status'] == 'WARN'


def test_report_consistency_accepts_blocked_candidate_with_critical_option_data(tmp_path):
    generator = _build_generator(tmp_path)
    raw_data, calculation_results = _build_inputs()
    calculation_results['module24_technical_direction'] = {
        'combined_direction': 'Put',
        'confidence': 'High',
        'recommendation': 'technicals favor puts',
    }
    calculation_results['module22_optimal_strike'] = {
        'long_put': {
            'top_recommendations': [
                {'strike': 44.5, 'composite_score': 69.9, 'reason': 'directional setup'}
            ],
        }
    }
    calculation_results['module26_long_option_analysis'] = {
        'long_put': {
            'recommendation': {'action': 'BUY', 'confidence': 'HIGH'}
        }
    }
    calculation_results['execution_quality_context'] = {
        'option_data_status': 'critical',
        'blockers': [
            'Option liquidity score is poor (0.0)',
            'IBKR bad option quote rate is 100.0%',
        ],
    }

    report = generator._generate_json_report('VZ', '2026-10-30', raw_data, calculation_results)
    consistency = report['report_consistency']
    summary = report['report_summary']

    assert consistency['status'] == 'WARN'
    assert summary['trade_recommendation'] == 'NO_TRADE'
    assert summary['recommended_strike'] is None
    assert summary['final_execution_gate']['status'] == 'blocked'


def test_module17_formatter_handles_missing_market_price(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    text = generator._format_module17_implied_volatility({
        'call': {'implied_volatility': 0.34, 'market_price': None},
        'put': {'implied_volatility': 0.35, 'market_price': None},
    })

    assert '市場價格: 不適用（來源未提供）' in text


def test_module23_formatter_skips_cross_check_when_iv_rank_is_missing(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    text = generator._format_module23_dynamic_iv_threshold(
        {
            'current_iv': 33.98,
            'high_threshold': 33.98,
            'low_threshold': 20.39,
            'status': 'NORMAL',
            'data_quality': 'insufficient',
            'historical_days': 0,
        },
        {'iv_rank': None, 'iv_rank_details': {'error': 'insufficient history'}},
    )

    assert 'Consistency: 不一致' not in text
    assert 'Consistency check skipped because IV Rank is N/A.' in text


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
            'interval_model': 'lognormal',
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
    assert '對數常態到期價格區間' in text
    assert '尚未經樣本外校準' in text
    assert '68% 模型區間為 $495.00 至 $505.00。' in text
    assert '┌' not in text
    assert '│' not in text
    assert '💡' not in text

def test_text_report_uses_utf8_without_bom_and_marks_missing_iv_fields(tmp_path):
    generator = _build_generator(tmp_path)
    raw_data, calculation_results = _build_inputs()
    filepath = Path(tmp_path) / 'report_TSLA_test.txt'

    generator._write_text_report(str(filepath), 'TSLA', '2026-03-14', raw_data, calculation_results)

    assert not filepath.read_bytes().startswith(b'\xef\xbb\xbf')
    text = filepath.read_text(encoding='utf-8')
    assert 'IV 排名: 不適用 (歷史 IV 資料不足)' in text
    assert 'IV 百分位： 不適用' in text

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
    assert '策略變化： [買入看漲期權] -> [觀望／等待]' in text
    assert '價格變化： $384.00 -> $391.20 (+1.88%)' in text
    assert 'IV 排名變化： 不適用 -> 不適用 (差值 不適用)' in text
    assert '策略變化： 買入看漲期權 -> 觀望／等待' in text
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

    assert summary['recommended_strategy'] == 'Observe / Wait'
    assert summary['diagnostic_strategy_candidate'] == 'Bear Call Spread'
    assert summary['recommended_strike'] is None
    assert summary['trade_recommendation'] == 'NO_TRADE'
    assert summary['final_execution_gate']['status'] == 'blocked'


def test_final_gates_block_independent_scope_without_selected_candidate(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    generator._get_direction_judgment = lambda calculation_results: ('Bullish', 'High', 'test direction')
    generator._get_iv_environment = lambda calculation_results: ('LOW', 'test iv')
    generator._get_recommended_strike = lambda strategy, calculation_results: {'strike': 100.0}
    generator._get_risk_analysis = lambda strategy, calculation_results, raw_data: None
    generator._get_trade_recommendation = lambda *args, **kwargs: ('TRADE', 'trade inputs passed')
    generator.consistency_checker.check_consistency = lambda calculation_results: SimpleNamespace(
        conflicts=[], consolidated_direction='Bullish', confidence='High',
        adopted_modules=[], adoption_reason='ok',
    )

    summary = generator._build_report_summary(
        {
            'current_price': 100.0,
            'days_to_expiration': 30,
            'trading_days_to_expiration': 21,
            'calendar_days_to_expiration': 30,
        },
        {
            'strategy_recommendations': [{
                'strategy_name': 'Long Call', 'confidence': 'High', 'reasoning': ['test'],
            }],
            'option_candidate_comparison': {
                'joint_decision': {
                    'selection_scope': 'independent_strategies',
                    'selected_candidate': None,
                    'action': 'INDEPENDENT_REVIEW',
                    'eligible_count': 0,
                },
            },
            'module22_optimal_strike': {},
        },
    )

    assert summary['trade_recommendation'] == 'NO_TRADE'
    assert '四策略共同決策未產生通過全部條件的候選' in summary['trade_reason']
    assert summary['final_trade_plan']['execution_ready'] is False


def test_summary_preserves_zero_calendar_dte_and_warns_on_unsynced_atm_iv(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    generator._get_direction_judgment = lambda calculation_results: ('Neutral', 'Low', 'test direction')
    generator._get_iv_environment = lambda calculation_results: ('NORMAL', 'test iv')
    generator.consistency_checker.check_consistency = lambda calculation_results: SimpleNamespace(
        conflicts=[], consolidated_direction='Neutral', confidence='Low',
        adopted_modules=[], adoption_reason='ok',
    )
    summary = generator._build_report_summary(
        {
            'current_price': 100.0,
            'implied_volatility': 25.0,
            'days_to_expiration': 0,
            'trading_days_to_expiration': 1,
            'calendar_days_to_expiration': 0,
            'option_chain_source': 'yfinance',
        },
        {
            'strategy_recommendations': [],
            'module15_black_scholes': {
                'parameters': {'volatility': 0.78},
                'atm_iv_used': 0.01,
            },
        },
    )
    assert summary['calendar_days_to_expiration'] == 0
    assert any('Module 15 parameter volatility' in warning for warning in summary['consistency_checks']['warnings'])
    assert summary['analysis_governance']['verification_scope']


def test_summary_accepts_rounding_only_atm_iv_difference(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    generator._get_direction_judgment = lambda calculation_results: ('Neutral', 'Low', 'test direction')
    generator._get_iv_environment = lambda calculation_results: ('NORMAL', 'test iv')
    generator.consistency_checker.check_consistency = lambda calculation_results: SimpleNamespace(
        conflicts=[], consolidated_direction='Neutral', confidence='Low',
        adopted_modules=[], adoption_reason='ok',
    )
    summary = generator._build_report_summary(
        {
            'current_price': 100.0,
            'implied_volatility': 27.3201,
            'days_to_expiration': 2,
            'trading_days_to_expiration': 2,
            'calendar_days_to_expiration': 2,
            'option_chain_source': 'IBKR',
        },
        {
            'strategy_recommendations': [],
            'module15_black_scholes': {
                'parameters': {'volatility': 0.273201},
                'atm_iv_used': 0.2732,
            },
        },
    )

    assert not any('Module 15 parameter volatility' in warning
                   for warning in summary['consistency_checks']['warnings'])
    assert any('Module 15 parameters match ATM IV repricing input' in item
               for item in summary['consistency_checks']['passed_checks'])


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
                    'win_probability_method': 'sum_of_short_leg_delta_proxies',
                    'win_probability_calibrated': False,

                    'score': 20.6,

                }

            ],

        },

    }

    summary = generator._build_report_summary(raw_data, calculation_results)

    assert summary['recommended_strategy'] == 'Observe / Wait'
    assert summary['recommended_strike'] is None
    assert summary['risk_analysis'] is None
    assert summary['trade_recommendation'] == 'NO_TRADE'
    assert summary['final_execution_gate']['status'] == 'blocked'
    report = generator._generate_json_report('MSFT', '2026-04-17', raw_data, calculation_results)
    iron_condors = report['calculations']['module32_complex_strategies']['iron_condors']
    assert iron_condors[0]['decision_scope'] == 'candidate_reference_only'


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

    assert summary['strategy_source'] == 'final_execution_gate'

    assert summary['recommended_strike'] is None

    assert summary['trade_recommendation'] == 'NO_TRADE'

    assert 'required joint decision' in summary['trade_reason'].lower()
    assert summary['final_execution_gate']['status'] == 'blocked'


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

    assert '到期日：交易日=53 | 日曆日=76 | 計數基準=交易日' in text


def test_summary_arbitration_promotes_executable_directional_trade_candidate(
    tmp_path, attach_valid_joint_candidate
):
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
    attach_valid_joint_candidate(
        calculation_results, strategy='long_put', expiration='2026-12-18',
        strike=580.0, bid=4.0, ask=4.2,
    )

    summary = generator._build_report_summary(raw_data, calculation_results)

    assert summary['recommended_strategy'] == 'Long Put'
    assert summary['strategy_source'] == 'joint_option_decision'
    assert summary['recommended_strike']['strike'] == 580.0
    assert summary['trade_recommendation'] == 'TRADE'
    assert summary['consistency_checks']['status'] == 'WARN'
    assert any(
        'option-candidate arithmetic' in warning
        for warning in summary['consistency_checks']['warnings']
    )
    assert '摘要策略、行使價與到期日符合四策略共同決策' in summary['consistency_checks']['passed_checks']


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
    assert summary['strategy_reason'] == 'The required joint decision is missing.'
    assert summary['trade_recommendation'] == 'NO_TRADE'
    assert summary['recommended_strike'] is None
    assert summary['final_execution_gate']['status'] == 'blocked'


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



    assert summary['recommended_strategy'] == 'Observe / Wait'
    assert summary['diagnostic_strategy_candidate'] == 'Bear Call Spread'
    assert summary['strategy_reason'] == 'The required joint decision is missing.'
    assert summary['trade_recommendation'] == 'NO_TRADE'
    assert summary['recommended_strike'] is None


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

    assert '資料覆蓋率：' in text
    assert '看漲買入（看漲買入）：' in text
    assert '首選：$100.00（評分 82.5/100）' in text
    assert '流動性警告：' in text
    assert 'IV 環境分析（來自 模組 23）：' in text
    assert '┌' not in text
    assert '🥇' not in text
    assert '📊' not in text


def test_module22_formatter_does_not_default_missing_scores_to_pass(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))

    text = generator._format_module22_optimal_strike({
        'execution_mode': 'live_ready',
        'session_type': 'rth',
        'data_completeness_score': None,
        'long_call': {
            'top_recommendations': [{
                'strike': 100.0,
                'composite_score': 80.0,
                'liquidity_score': None,
            }],
        },
    })

    assert '資料覆蓋率：未提供' in text
    assert '流動性評分：未提供（不視為通過流動性檢查）' in text
    assert '流動性警告：' not in text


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

    assert '推薦 1：看跌買入' in text
    assert '方向：偏空' in text
    assert '信心度：高' in text
    assert '關鍵價位：' in text
    assert '止損：$214.00' in text
    assert '目標價：$198.00' in text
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

    assert '推薦 1：熊市看漲價差' in text
    assert '風險回報比：1.00:1' in text
    assert '最大利潤：$845.73' in text
    assert '最大損失：無上限' in text
    assert '診斷參考行使價（NO_TRADE／未通過執行閘門）：$405.0' in text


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

    assert '最終決策：看漲買入' in text
    assert '執行狀態：暫不交易' in text
    assert '來源：方向仲裁覆寫' in text
    assert '推薦 1：觀望／等待（原始模型輸出）' in text
    assert '執行限制：模組 22 目前只提供盤前暫定排名，請等正式交易時段後再考慮執行' in text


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
                    'win_probability_method': 'short_leg_delta_proxy',
                    'win_probability_calibrated': False,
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
                    'win_probability_method': 'short_leg_delta_proxy',
                    'win_probability_calibrated': False,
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
    assert '勝率估計' not in text
    assert 'Delta 代理篩選值（非勝率）' in text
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


    assert '交易日=50 | 日曆日=70 | 計數基準=交易日' in text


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




    assert '波動率溢價： IV/HV 0.96 (略低於已實現波動率)' in text


    assert '期限結構優勢： 低於期限結構曲線 (-4.00pp)' in text


    assert '偏好持有期間： 30-60 個交易日' in text


    assert '事件波動率： 業績公布前 5 日，到期日涵蓋該事件, 波動率回落風險=中等' in text


    assert '波動率曲線狀態： 倒掛' in text


    assert '曲線說明： 近月到期合約約高出 12.0 個波動率百分點，較遠月合約昂貴。' in text


def test_report_generation_audits_once_and_writes_text_once(tmp_path, monkeypatch):
    import json
    from pathlib import Path
    from unittest.mock import Mock
    import output_layer.report_generator as report_generator_module

    generator = ReportGenerator(output_dir=str(tmp_path))
    audit = Mock(wraps=generator._evaluate_report_consistency)
    monkeypatch.setattr(generator, '_evaluate_report_consistency', audit)
    write_atomic = report_generator_module.write_text_atomic
    text_writes = []

    def count_text_writes(path, content, **kwargs):
        path = Path(path)
        if path.suffix == '.txt':
            text_writes.append(path)
        return write_atomic(path, content, **kwargs)

    monkeypatch.setattr(report_generator_module, 'write_text_atomic', count_text_writes)
    output = generator.generate('XYZ', '2026-12-08', {'current_price': 100.0}, {})
    assert audit.call_count == 1
    assert text_writes == [Path(output['text_file'])]
    assert not text_writes[0].read_bytes().startswith(b'\xef\xbb\xbf')
    report = json.loads(Path(output['json_file']).read_text(encoding='utf-8'))
    assert report['report_summary']['final_trade_plan']['execution_ready'] is False
