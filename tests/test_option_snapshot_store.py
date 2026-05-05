from __future__ import annotations

from pathlib import Path

import pandas as pd

from main import OptionsAnalysisSystem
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
            'comparison_available': True,
            'recommendation_drift': {
                'current_strategy_name': 'Long Call',
                'previous_strategy_name': 'Long Call',
                'current_selected_reference': '$105.00',
                'previous_selected_reference': '$100.00',
                'notes': ['Selected contract reference moved from $100.00 to $105.00.'],
            },
        }
    )

    assert 'Option Snapshot Tracking' in text
    assert 'Status: saved' in text
    assert 'Current Contract Reference: $105.00' in text
    assert 'Drift Notes:' in text
