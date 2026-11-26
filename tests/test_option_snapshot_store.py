from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from main import OptionsAnalysisSystem
from calculation_layer.module63_feature_store import FEATURE_SCHEMA_VERSION, RecommendationFeatureStore
from output_layer.option_snapshot_store import OptionSnapshotStore
from output_layer.output_manager import OutputPathManager
from output_layer.report_generator import ReportGenerator


def _build_option_chain(call_strike: float = 100.0) -> dict:
    return {
        'calls': [
            {
                'strike': call_strike,
                'expiration': '2026-06-18',
                'bid': 3.9,
                'ask': 4.2,
                'markPrice': 4.05,
                'lastPrice': 4.0,
                'openInterest': 480,
                'volume': 85,
                'impliedVolatility': 0.25,
                'delta': 0.55,
            }
        ],
        'puts': [
            {
                'strike': 100.0,
                'expiration': '2026-06-18',
                'bid': 3.6,
                'ask': 3.9,
                'markPrice': 3.75,
                'lastPrice': 3.7,
                'openInterest': 510,
                'volume': 88,
                'impliedVolatility': 0.24,
                'delta': -0.45,
            }
        ],
    }


def _build_analysis_data(expiration: str = '2026-06-18', current_price: float = 100.0) -> dict:
    option_chain = _build_option_chain()
    option_chain['calls'][0]['expiration'] = expiration
    option_chain['puts'][0]['expiration'] = expiration
    return {
        'ticker': 'AAPL',
        'current_price': current_price,
        'expiration_date': expiration,
        'analysis_date': '2026-04-19',
        'days_to_expiration': 60,
        'trading_days_to_expiration': 43,
        'calendar_days_to_expiration': 60,
        'day_count_basis': 'trading',
        'implied_volatility': 25.0,
        'dividend_yield': 0.0045,
        'option_chain_source': 'ibkr_snapshot',
        'option_chain': option_chain,
    }


def _build_calculation_results(
    *,
    strike: float,
    premium_per_share: float,
    breakeven: float,
    execution_mode: str = 'live_ready',
) -> dict:
    return {
        'strategy_recommendations': [
            {
                'strategy_name': 'Long Call',
                'confidence': 'High',
                'suggested_strike': strike,
                'reasoning': ['directional setup confirmed'],
                'thesis_type': 'directional_upside_breakout',
                'trade_intent': 'limited-risk upside',
            }
        ],
        'canonical_option_context': {
            'long_call': {
                'strategy_key': 'long_call',
                'selection_source': 'module22_best_strike',
                'strike': strike,
                'premium_per_share': premium_per_share,
                'premium_basis': 'ask',
                'open_interest': 480,
                'volume': 85,
            }
        },
        'quote_based_payoff': {
            'strategies': {
                'long_call': {
                    'status': 'priced',
                    'strike': strike,
                    'quote_source': 'ask',
                    'premium_per_share': premium_per_share,
                    'premium_per_contract': premium_per_share * 100.0,
                    'max_profit': 'Unlimited',
                    'max_loss': premium_per_share * 100.0,
                    'breakeven': breakeven,
                }
            }
        },
        'module22_optimal_strike': {
            'execution_mode': execution_mode,
            'session_type': 'primary',
            'coverage_audit': {'status': 'usable'},
            'long_call': {
                'top_recommendations': [
                    {
                        'strike': strike,
                        'composite_score': 82.0,
                        'reason': 'best-ranked contract',
                    }
                ]
            },
        },
        'module18_historical_volatility': {
            'historical_iv_mode': 'local_observed_iv',
            'historical_iv_source': 'local_report_history_atm_iv',
        },
        'module41_volatility_surface': {
            'status': 'available',
            'fit_mode': 'smile',
            'atm_surface_iv': 0.25,
        },
        'module42_volatility_forecast': {
            'status': 'available',
            'forecast_volatility': 0.24,
            'forecast_volatility_percent': 24.0,
            'components': {'variance_ratio': 1.1},
        },
        'module47_event_vol_crush': {
            'status': 'available',
            'model_name': 'event_vol_crush_v1',
            'event_context': {'passes_through_event': True, 'vol_crush_risk': 'medium'},
        },
        'execution_quality_context': {
            'status': 'healthy',
            'option_liquidity_status': 'healthy',
            'squeeze_risk': 'low',
        },
        'strike_surface_diagnostics': {
            'comparison_available': False,
            'current_report_generated_at': '2026-04-19T10:00:00',
            'previous_report_generated_at': None,
            'sides': {
                'call': {'top_changes': []},
                'put': {'top_changes': []},
            },
            'unusual_activity_signals': {
                'calls': [],
                'puts': [],
            },
        },
    }


def test_option_snapshot_store_saves_and_filters_by_expiration(tmp_path: Path):
    output_manager = OutputPathManager(str(tmp_path / 'output'))
    store = OptionSnapshotStore(output_manager)

    june_payload = store.build_snapshot_payload(
        ticker='AAPL',
        raw_data=_build_analysis_data('2026-06-18'),
        calculation_results=_build_calculation_results(
            strike=100.0,
            premium_per_share=4.2,
            breakeven=104.2,
        ),
        report_timestamp='20260419_100000',
    )
    july_payload = store.build_snapshot_payload(
        ticker='AAPL',
        raw_data=_build_analysis_data('2026-07-17'),
        calculation_results=_build_calculation_results(
            strike=105.0,
            premium_per_share=4.6,
            breakeven=109.6,
        ),
        report_timestamp='20260419_101000',
    )

    store.save_snapshot('AAPL', '20260419_100000', june_payload)
    store.save_snapshot('AAPL', '20260419_101000', july_payload)

    index = store.load_index('AAPL')
    june_snapshot = store.get_last_snapshot('AAPL', expiration='2026-06-18')

    assert len(index) == 2
    assert june_snapshot is not None
    assert june_snapshot['market_context']['expiration_date'] == '2026-06-18'
    assert june_snapshot['top_recommendation']['selected_reference'] == '$100.00'
    assert len(june_snapshot['contracts']) == 2
    assert june_snapshot['feature_record']['schema_version'] == FEATURE_SCHEMA_VERSION
    assert june_snapshot['feature_record']['outcome']['status'] == 'unlabeled'
    assert june_snapshot['feature_record']['features']['module47_event_vol']['model_name'] == 'event_vol_crush_v1'
    assert june_snapshot['execution_quality_context']['option_liquidity_status'] == 'healthy'


def test_option_snapshot_store_writes_non_finite_values_as_null(tmp_path: Path):
    output_manager = OutputPathManager(str(tmp_path / 'output'))
    store = OptionSnapshotStore(output_manager)
    path = tmp_path / 'output' / 'snapshot.json'

    store._write_json(str(path), {'missing': float('nan'), 'nested': [float('inf'), -float('inf')]})

    payload = json.loads(path.read_text(encoding='utf-8'), parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))
    assert payload == {'missing': None, 'nested': [None, None]}


def test_option_snapshot_store_preserves_calibration_context(tmp_path: Path):
    output_manager = OutputPathManager(str(tmp_path / 'output'))
    store = OptionSnapshotStore(output_manager)
    calculation_results = _build_calculation_results(
        strike=100.0,
        premium_per_share=4.2,
        breakeven=104.2,
    )
    calculation_results['strategy_recommendations'][0].update(
        {
            'heuristic_confidence': 'Medium',
            'raw_confidence_probability': 0.52,
            'calibrated_probability': 0.57,
            'calibration_status': 'calibrated',
            'calibration_source': 'empirical_bucket',
            'calibration_sample_count': 18,
            'calibration_confidence_interval': {'lower': 0.34, 'upper': 0.76},
        }
    )

    snapshot = store.build_snapshot_payload(
        ticker='AAPL',
        raw_data=_build_analysis_data('2026-06-18'),
        calculation_results=calculation_results,
        report_timestamp='20260419_100000',
    )

    assert snapshot['top_recommendation']['calibrated_probability'] == 0.57
    assert snapshot['strategy_recommendations'][0]['calibration_source'] == 'empirical_bucket'
    final_rec = snapshot['feature_record']['features']['final_recommendation']
    assert final_rec['heuristic_confidence'] == 'Medium'
    assert final_rec['calibrated_probability'] == 0.57
    assert final_rec['calibration_sample_count'] == 18


def test_option_snapshot_store_preserves_rule_source_metadata(tmp_path: Path):
    output_manager = OutputPathManager(str(tmp_path / 'output'))
    store = OptionSnapshotStore(output_manager)
    calculation_results = _build_calculation_results(
        strike=100.0,
        premium_per_share=4.2,
        breakeven=104.2,
    )
    calculation_results['strategy_recommendations'][0].update(
        {
            'rule_source_ids': ['OPT_VOL_001', 'OPT_EXEC_001'],
            'rule_source_metadata': [
                {
                    'rule_id': 'OPT_VOL_001',
                    'concept_id': 'long-premium-cheap-vol-convexity',
                    'title': 'Long premium needs acceptable implied-volatility cost',
                    'source_books': ['Option Volatility and Pricing - Sheldon Natenberg'],
                }
            ],
        }
    )

    snapshot = store.build_snapshot_payload(
        ticker='AAPL',
        raw_data=_build_analysis_data('2026-06-18'),
        calculation_results=calculation_results,
        report_timestamp='20260419_100000',
    )

    assert snapshot['top_recommendation']['rule_source_ids'] == ['OPT_VOL_001', 'OPT_EXEC_001']
    assert snapshot['strategy_recommendations'][0]['rule_source_metadata'][0]['rule_id'] == 'OPT_VOL_001'
    final_rec = snapshot['feature_record']['features']['final_recommendation']
    assert final_rec['rule_source_ids'] == ['OPT_VOL_001', 'OPT_EXEC_001']
    assert final_rec['rule_source_metadata'][0]['concept_id'] == 'long-premium-cheap-vol-convexity'


def test_analysis_system_keeps_calibration_disabled_with_labeled_snapshot_history(tmp_path: Path):
    output_manager = OutputPathManager(str(tmp_path / 'output'))
    store = OptionSnapshotStore(output_manager)

    for day in range(1, 6):
        calculation_results = _build_calculation_results(
            strike=100.0 + day,
            premium_per_share=4.0,
            breakeven=104.0 + day,
        )
        snapshot = store.build_snapshot_payload(
            ticker='AAPL',
            raw_data=_build_analysis_data('2026-06-18', current_price=100.0 + day),
            calculation_results=calculation_results,
            report_timestamp=f'202604{day:02d}_100000',
            generated_at=f'2026-04-{day:02d}T10:00:00',
        )
        snapshot['feature_record']['outcome'].update(
            {
                'status': 'labeled',
                'strategy_suitable': day != 5,
            }
        )
        store.save_snapshot('AAPL', f'202604{day:02d}_100000', snapshot)

    system = OptionsAnalysisSystem(use_ibkr=False)
    system.output_manager = output_manager
    system.option_snapshot_store = store
    calibrated, model = system._calibrate_strategy_recommendations(
        'AAPL',
        [{'strategy_name': 'Long Call', 'confidence': 'High'}],
    )

    assert model['status'] == 'disabled'
    assert model['buckets'] == {}
    assert calibrated[0]['calibration_status'] == 'disabled'
    assert calibrated[0]['calibrated_probability'] is None


def test_analysis_system_marks_calibration_disabled_without_labels(tmp_path: Path):
    output_manager = OutputPathManager(str(tmp_path / 'output'))
    system = OptionsAnalysisSystem(use_ibkr=False)
    system.output_manager = output_manager
    system.option_snapshot_store = OptionSnapshotStore(output_manager)

    calibrated, model = system._calibrate_strategy_recommendations(
        'AAPL',
        [{'strategy_name': 'Long Call', 'confidence': 'High'}],
    )

    assert model['status'] == 'disabled'
    assert calibrated[0]['calibrated_probability'] is None
    assert calibrated[0]['calibration_status'] == 'disabled'


def test_option_snapshot_store_builds_recommendation_drift_from_previous_snapshot(tmp_path: Path):
    output_manager = OutputPathManager(str(tmp_path / 'output'))
    store = OptionSnapshotStore(output_manager)

    previous_snapshot = store.build_snapshot_payload(
        ticker='AAPL',
        raw_data=_build_analysis_data('2026-06-18'),
        calculation_results=_build_calculation_results(
            strike=100.0,
            premium_per_share=4.2,
            breakeven=104.2,
        ),
        report_timestamp='20260419_100000',
        generated_at='2026-04-19T10:00:00',
    )
    current_snapshot = store.build_snapshot_payload(
        ticker='AAPL',
        raw_data=_build_analysis_data('2026-06-18'),
        calculation_results=_build_calculation_results(
            strike=105.0,
            premium_per_share=2.1,
            breakeven=107.1,
        ),
        report_timestamp='20260419_110000',
        generated_at='2026-04-19T11:00:00',
    )

    drift = store.build_recommendation_drift(current_snapshot, previous_snapshot)

    assert drift['status'] == 'available'
    assert drift['comparison_available'] is True
    assert drift['strategy_changed'] is False
    assert drift['selected_reference_changed'] is True
    assert drift['current_selected_reference'] == '$105.00'
    assert drift['previous_selected_reference'] == '$100.00'
    assert drift['premium_change'] == -2.1
    assert drift['breakeven_change'] == 2.9
    assert any('Selected contract reference moved' in note for note in drift['notes'])


def test_option_snapshot_store_accepts_dataframe_option_chain(tmp_path: Path):
    output_manager = OutputPathManager(str(tmp_path / 'output'))
    store = OptionSnapshotStore(output_manager)
    analysis_data = _build_analysis_data('2026-06-18')
    analysis_data['option_chain'] = {
        'calls': pd.DataFrame(analysis_data['option_chain']['calls']),
        'puts': pd.DataFrame(analysis_data['option_chain']['puts']),
    }

    payload = store.build_snapshot_payload(
        ticker='AAPL',
        raw_data=analysis_data,
        calculation_results=_build_calculation_results(
            strike=100.0,
            premium_per_share=4.2,
            breakeven=104.2,
        ),
        report_timestamp='20260419_100000',
    )

    assert len(payload['contracts']) == 2
    assert payload['contracts'][0]['option_type'] in {'call', 'put'}


def test_recommendation_feature_store_round_trip(tmp_path: Path):
    store = RecommendationFeatureStore()
    record = store.build_record(
        ticker='AAPL',
        raw_data=_build_analysis_data('2026-06-18'),
        calculation_results=_build_calculation_results(
            strike=100.0,
            premium_per_share=4.2,
            breakeven=104.2,
        ),
        analysis_timestamp='2026-04-19T10:00:00',
    )

    path = tmp_path / 'features' / 'aapl_feature.json'
    store.save_record(path, record)
    loaded = store.load_record(path)

    assert loaded['schema_version'] == FEATURE_SCHEMA_VERSION
    assert loaded['selected_strategy'] == 'Long Call'
    assert loaded['selected_strike'] == 100.0
    assert loaded['features']['module42_forecast']['forecast_volatility_percent'] == 24.0
    assert loaded['features']['module47_event_vol']['event_context']['vol_crush_risk'] == 'medium'
    assert loaded['outcome']['status'] == 'unlabeled'


def test_main_prepares_option_snapshot_tracking_with_previous_same_expiration(tmp_path: Path):
    system = OptionsAnalysisSystem.__new__(OptionsAnalysisSystem)
    system.output_manager = OutputPathManager(str(tmp_path / 'output'))
    system.option_snapshot_store = OptionSnapshotStore(system.output_manager)
    system.analysis_results = _build_calculation_results(
        strike=105.0,
        premium_per_share=2.1,
        breakeven=107.1,
    )

    previous_payload = system.option_snapshot_store.build_snapshot_payload(
        ticker='AAPL',
        raw_data=_build_analysis_data('2026-06-18'),
        calculation_results=_build_calculation_results(
            strike=100.0,
            premium_per_share=4.2,
            breakeven=104.2,
        ),
        report_timestamp='20260419_100000',
        generated_at='2026-04-19T10:00:00',
    )
    system.option_snapshot_store.save_snapshot('AAPL', '20260419_100000', previous_payload)

    current_payload, tracking = system._prepare_option_snapshot_tracking(
        ticker='AAPL',
        analysis_data=_build_analysis_data('2026-06-18'),
        report_timestamp='20260419_110000',
        report_paths={
            'json_file': str(tmp_path / 'output' / 'AAPL' / 'json' / 'report_AAPL_20260419_110000.json'),
        },
    )

    assert current_payload['report_reference']['json_file'].endswith('report_AAPL_20260419_110000.json')
    assert tracking['comparison_available'] is True
    assert tracking['snapshot_file'].endswith('option_snapshot_AAPL_20260419_110000.json')
    assert tracking['recommendation_drift']['previous_selected_reference'] == '$100.00'
    assert tracking['recommendation_drift']['current_selected_reference'] == '$105.00'


def test_report_generator_formats_option_snapshot_tracking(tmp_path: Path):
    generator = ReportGenerator(output_dir=str(tmp_path))

    text = generator._format_option_snapshot_tracking(
        {
            'status': 'saved',
            'ticker': 'AAPL',
            'expiration_date': '2026-06-18',
            'snapshot_file': 'output/AAPL/json/option_snapshot_AAPL_20260419_110000.json',
            'flow_history_file': 'output/AAPL/json/option_flow_AAPL_20260419_110000.json',
            'comparison_available': True,
            'recommendation_drift': {
                'current_strategy_name': 'Long Call',
                'previous_strategy_name': 'Long Call',
                'current_selected_reference': '$105.00',
                'previous_selected_reference': '$100.00',
                'notes': ['Selected contract reference moved from $100.00 to $105.00.'],
            },
            'option_flow_history': {
                'total_contracts': 4,
                'comparable_contracts': 2,
                'expirations': ['2026-06-18'],
                'directional_bias': 'bullish',
                'confidence': 'medium',
                'confidence_reason': 'Call builds and/or put unwinds dominate.',
                'call_opening_build_count': 1,
                'put_opening_build_count': 0,
                'call_closing_flow_count': 0,
                'put_closing_flow_count': 1,
                'top_call_builds': [
                    {
                        'expiration': '2026-06-18',
                        'option_type': 'call',
                        'strike': 105.0,
                        'classification': 'opening_build',
                        'oi_change': 120,
                        'volume': 140,
                    }
                ],
                'warnings': ['Open interest updates are not real-time.'],
            },
        }
    )

    assert '期權快照追蹤' in text
    assert '狀態：已保存' in text
    assert '資金流向記錄檔：output/AAPL/json/option_flow_AAPL_20260419_110000.json' in text
    assert '目前合約參考：$105.00' in text
    assert '建議變化：' in text
    assert '期權資金流向記錄：' in text
    assert '方向傾向：偏多' in text
    assert '2026-06-18 看漲期權 $105.00：新增買入' in text
