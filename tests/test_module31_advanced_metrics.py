import pandas as pd

from calculation_layer.module31_advanced_metrics import AdvancedMetricsAnalyzer
from output_layer.report_generator import ReportGenerator


def test_module31_marks_oi_metrics_unavailable_when_chain_has_no_open_interest():
    analyzer = AdvancedMetricsAnalyzer()
    calls = pd.DataFrame(
        [
            {'strike': 100.0, 'volume': 120, 'gamma': 0.020},
            {'strike': 105.0, 'volume': 80, 'gamma': 0.015},
        ]
    )
    puts = pd.DataFrame(
        [
            {'strike': 100.0, 'volume': 90, 'gamma': 0.018},
            {'strike': 105.0, 'volume': 110, 'gamma': 0.017},
        ]
    )

    result = analyzer.calculate_metrics(calls, puts, current_price=102.0).to_dict()

    assert result['status'] == 'degraded'
    assert result['pcr_oi'] is None
    assert result['max_pain'] is None
    assert result['total_gex'] is None
    assert result['oi_history_status'] == 'no_oi_history'
    assert result['max_pain_status'] == 'unavailable'
    assert result['gex_status'] == 'unavailable'
    assert 'no_oi_history' in result['warnings']


def test_module31_does_not_use_inferred_oi_as_of_for_oi_metrics():
    analyzer = AdvancedMetricsAnalyzer()
    inferred_metadata = {
        'open_interest_as_of': '2026-11-27T16:00:00-05:00',
        'open_interest_as_of_source': 'inferred_previous_trading_day_close',
    }
    calls = pd.DataFrame([
        {'strike': 100.0, 'openInterest': 100, 'gamma': 0.020, 'volume': 120,
         'underlying_shares_per_contract': 100, **inferred_metadata},
        {'strike': 105.0, 'openInterest': 60, 'gamma': 0.015, 'volume': 80,
         'underlying_shares_per_contract': 100, **inferred_metadata},
    ])
    puts = pd.DataFrame([
        {'strike': 100.0, 'openInterest': 40, 'gamma': 0.018, 'volume': 90,
         'underlying_shares_per_contract': 100, **inferred_metadata},
        {'strike': 105.0, 'openInterest': 90, 'gamma': 0.017, 'volume': 110,
         'underlying_shares_per_contract': 100, **inferred_metadata},
    ])

    result = analyzer.calculate_metrics(calls, puts, current_price=102.0).to_dict()

    assert result['oi_history_status'] == 'no_oi_history'
    assert result['pcr_oi'] is None
    assert result['pcr_oi_reason'] == 'no_oi_history'
    assert result['max_pain'] is None
    assert result['max_pain_reason'] == 'no_oi_history'
    assert result['total_gex'] is None
    assert result['gex_reason'] == 'no_oi_history'
    # Calls total 200 contracts and puts total 200 contracts.  The inferred
    # OI date is rejected only for OI-derived metrics, while volume PCR stays
    # a direct same-snapshot calculation.
    assert result['pcr_volume'] == 1.0


def test_module31_deleted_oi_asof_stays_unavailable():
    analyzer = AdvancedMetricsAnalyzer()
    calls = pd.DataFrame([{
        'strike': 100.0,
        'openInterest': 100,
        'gamma': 0.020,
        'underlying_shares_per_contract': 100,
        'open_interest_as_of_source': 'saved_local_oi_history',
    }])
    puts = pd.DataFrame([{
        'strike': 100.0,
        'openInterest': 100,
        'gamma': 0.018,
        'underlying_shares_per_contract': 100,
        'open_interest_as_of_source': 'saved_local_oi_history',
    }])

    result = analyzer.calculate_metrics(calls, puts, current_price=102.0).to_dict()

    assert result['oi_history_status'] == 'no_oi_history'
    assert result['max_pain'] is None
    assert result['total_gex'] is None


def test_module31_normalizes_open_interest_alias_and_computes_valid_metrics():
    analyzer = AdvancedMetricsAnalyzer()
    calls = pd.DataFrame(
        [
            {'strike': 100.0, 'open_interest': 100, 'gamma': 0.020, 'volume': 120, 'underlying_shares_per_contract': 100, 'open_interest_as_of': '2026-11-27T16:00:00-05:00', 'open_interest_as_of_source': 'saved_local_oi_history'},
            {'strike': 105.0, 'open_interest': 60, 'gamma': 0.015, 'volume': 80, 'underlying_shares_per_contract': 100, 'open_interest_as_of': '2026-11-27T16:00:00-05:00', 'open_interest_as_of_source': 'saved_local_oi_history'},
        ]
    )
    puts = pd.DataFrame(
        [
            {'strike': 100.0, 'open_interest': 40, 'gamma': 0.018, 'volume': 90, 'underlying_shares_per_contract': 100, 'open_interest_as_of': '2026-11-27T16:00:00-05:00', 'open_interest_as_of_source': 'saved_local_oi_history'},
            {'strike': 105.0, 'open_interest': 90, 'gamma': 0.017, 'volume': 110, 'underlying_shares_per_contract': 100, 'open_interest_as_of': '2026-11-27T16:00:00-05:00', 'open_interest_as_of_source': 'saved_local_oi_history'},
        ]
    )

    result = analyzer.calculate_metrics(calls, puts, current_price=102.0).to_dict()

    assert result['status'] == 'success'
    assert result['pcr_oi_status'] == 'available'
    assert result['max_pain_status'] == 'available'
    assert result['gex_status'] == 'available'
    assert result['max_pain'] == 100.0
    assert result['total_gex'] == 6763.0
    assert result['warnings'] == []


def test_module31_marks_partial_open_interest_as_degraded_but_keeps_real_values():
    analyzer = AdvancedMetricsAnalyzer()
    calls = pd.DataFrame(
        [
            {'strike': 100.0, 'openInterest': 100, 'gamma': 0.020, 'volume': 120, 'underlying_shares_per_contract': 100, 'open_interest_as_of': '2026-11-27T16:00:00-05:00', 'open_interest_as_of_source': 'saved_local_oi_history'},
            {'strike': 105.0, 'openInterest': 60, 'gamma': 0.015, 'volume': 80, 'underlying_shares_per_contract': 100, 'open_interest_as_of': '2026-11-27T16:00:00-05:00', 'open_interest_as_of_source': 'saved_local_oi_history'},
        ]
    )
    puts = pd.DataFrame(
        [
            {'strike': 100.0, 'openInterest': 0, 'gamma': 0.018, 'volume': 90, 'underlying_shares_per_contract': 100, 'open_interest_as_of': '2026-11-27T16:00:00-05:00', 'open_interest_as_of_source': 'saved_local_oi_history'},
            {'strike': 105.0, 'openInterest': 0, 'gamma': 0.017, 'volume': 110, 'underlying_shares_per_contract': 100, 'open_interest_as_of': '2026-11-27T16:00:00-05:00', 'open_interest_as_of_source': 'saved_local_oi_history'},
        ]
    )

    result = analyzer.calculate_metrics(calls, puts, current_price=102.0).to_dict()

    assert result['status'] == 'degraded'
    assert result['max_pain_status'] == 'degraded'
    assert result['gex_status'] == 'degraded'
    assert result['max_pain'] == 100.0
    assert result['total_gex'] == 30172.0
    assert any('partial open interest data' in warning.lower() for warning in result['warnings'])


def test_module31_formatter_shows_unavailable_metrics_without_fake_zero_values(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    text = generator._format_module31_advanced_metrics(
        {
            'status': 'degraded',
            'warnings': [
                'Max Pain unavailable: option chain missing open interest data',
                'Gamma exposure unavailable: option chain missing gamma/open interest data',
            ],
            'put_call_ratio': {
                'oi_ratio': None,
                'oi_ratio_status': 'unavailable',
                'oi_ratio_reason': 'Put/Call OI ratio unavailable: option chain missing open interest data',
                'volume_ratio': 0.85,
                'sentiment': 'Neutral',
                'sentiment_basis': 'volume',
            },
            'max_pain': {
                'status': 'unavailable',
                'reason': 'Max Pain unavailable: option chain missing open interest data',
                'max_pain_strike': None,
                'total_pain': None,
            },
            'gamma_exposure': {
                'status': 'unavailable',
                'reason': 'Gamma exposure unavailable: option chain missing gamma/open interest data',
                'net_gex': None,
                'zero_gamma_point': None,
            },
        }
    )

    assert 'OI 比率: 不可用' in text
    assert 'Max Pain 價位: 不可用' in text
    assert '淨 GEX: 不可用' in text
    assert '風險提醒:' in text
    assert '$0.00' not in text


def test_module31_formatter_marks_non_primary_session_metrics_as_reference_only(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    text = generator._format_module31_advanced_metrics(
        {
            'status': 'degraded',
            'session_type': 'premarket',
            'execution_mode': 'frozen_provisional',
            'put_call_ratio': {
                'oi_ratio': 0.02,
                'oi_ratio_status': 'available',
                'volume_ratio': None,
                'volume_ratio_status': 'unavailable',
                'volume_ratio_reason': 'Put/Call volume ratio unavailable: option chain missing volume data',
                'sentiment': 'Bullish',
                'sentiment_basis': 'open_interest',
            },
            'max_pain': {
                'status': 'available',
                'reason': None,
                'max_pain_strike': 512.0,
                'total_pain': None,
            },
            'gamma_exposure': {
                'status': 'available',
                'reason': None,
                'net_gex': 26911138,
                'zero_gamma_point': None,
            },
            'warnings': [
                'Put/Call volume ratio unavailable: option chain missing volume data',
            ],
        }
    )

    assert 'Session: premarket' in text
    assert 'Execution mode: frozen_provisional' in text
    assert '結構信號等級: 僅供參考' in text
    assert 'PCR 情緒只適合做結構參考' in text
    assert 'Max Pain 可能受凍結 OI/成交量影響' in text
    assert 'GEX 可能無法反映完整當日流動性' in text
    assert '總 Pain 值: 不可用' in text



def test_module31_marks_volume_ratio_unavailable_when_chain_has_no_volume():
    analyzer = AdvancedMetricsAnalyzer()
    calls = pd.DataFrame(
        [
            {'strike': 100.0, 'openInterest': 120, 'gamma': 0.020},
            {'strike': 105.0, 'openInterest': 80, 'gamma': 0.015},
        ]
    )
    puts = pd.DataFrame(
        [
            {'strike': 100.0, 'openInterest': 95, 'gamma': 0.018},
            {'strike': 105.0, 'openInterest': 70, 'gamma': 0.017},
        ]
    )

    result = analyzer.calculate_metrics(calls, puts, current_price=102.0).to_dict()

    assert result['pcr_volume'] is None
    assert result['pcr_volume_status'] == 'unavailable'
    assert 'volume' in (result['pcr_volume_reason'] or '').lower()


def test_module31_does_not_assume_100_share_deliverable_for_gex():
    analyzer = AdvancedMetricsAnalyzer()
    calls = pd.DataFrame([
        {'strike': 100.0, 'openInterest': 100, 'gamma': 0.020, 'multiplier': 100, 'open_interest_as_of': '2026-11-27T16:00:00-05:00', 'open_interest_as_of_source': 'saved_local_oi_history'},
    ])
    puts = pd.DataFrame([
        {'strike': 100.0, 'openInterest': 100, 'gamma': 0.018, 'multiplier': 100, 'open_interest_as_of': '2026-11-27T16:00:00-05:00', 'open_interest_as_of_source': 'saved_local_oi_history'},
    ])

    result = analyzer.calculate_metrics(calls, puts, current_price=102.0).to_dict()

    assert result['total_gex'] is None
    assert result['gex_status'] == 'unavailable'
    assert 'deliverable shares per contract' in result['gex_reason'].lower()


def test_module31_requires_a_valid_date_for_saved_oi_metrics():
    rows = pd.DataFrame([{
        'strike': 100, 'gamma': .03, 'openInterest': 100, 'volume': 10,
        'open_interest_as_of': 'invalid date',
        'open_interest_as_of_source': 'saved_local_oi_history',
    }])
    result = AdvancedMetricsAnalyzer().calculate_metrics(rows, rows, 100).to_dict()
    assert result['oi_history_status'] == 'no_oi_history'
    assert result['max_pain'] is None
    assert result['total_gex'] is None
