import pandas as pd

from calculation_layer.module30_unusual_activity import UnusualActivityAnalyzer
from output_layer.report_generator import ReportGenerator


def _contract_identity(strike: float, right: str, con_id: int) -> dict:
    return {
        'ticker': 'TEST',
        'expiration': '2026-12-18',
        'right': right,
        'strike': strike,
        'tradingClass': 'TEST',
        'currency': 'USD',
        'multiplier': '100',
        'is_adjusted': False,
        'conId': con_id,
    }


def test_module30_detects_opening_build_from_oi_change():
    analyzer = UnusualActivityAnalyzer()
    calls = pd.DataFrame([
        {
            'strike': 100.0, 'volume': 200, 'openInterest': 260, 'lastPrice': 3.5,
            **_contract_identity(100.0, 'C', 100),
            'open_interest_as_of': '2026-11-27T16:00:00-05:00',
            'open_interest_as_of_source': 'saved_local_oi_history',
        },
    ])
    puts = pd.DataFrame(columns=['strike', 'volume', 'openInterest', 'lastPrice'])
    history = {
        'calls': [
            {
                'strike': 100.0, 'volume': 20, 'openInterest': 100,
                **_contract_identity(100.0, 'C', 100),
                'open_interest_as_of': '2026-11-26T16:00:00-05:00',
                'open_interest_as_of_source': 'saved_local_oi_history',
            },
        ],
        'puts': [],
    }

    result = analyzer.analyze_chain(calls, puts, historical_data=history)

    opening = [s for s in result['calls'] if s.signal_type == 'opening_build']
    assert opening, 'expected opening_build signal'
    signal = opening[0].to_dict()
    assert signal['metrics']['oi_change'] == 160.0
    assert signal['metrics']['previous_open_interest'] == 100.0
    assert result['oi_change_status'] == 'available'
    assert result['oi_change_source'] == 'saved_local_oi_history'


def test_module30_detects_closing_flow_from_oi_drop():
    analyzer = UnusualActivityAnalyzer()
    calls = pd.DataFrame(columns=['strike', 'volume', 'openInterest', 'lastPrice'])
    puts = pd.DataFrame([
        {
            'strike': 95.0, 'volume': 150, 'openInterest': 120, 'lastPrice': 4.0,
            **_contract_identity(95.0, 'P', 200),
            'open_interest_as_of': '2026-11-27T16:00:00-05:00',
            'open_interest_as_of_source': 'saved_local_oi_history',
        },
    ])
    history = {
        'calls': [],
        'puts': [
            {
                'strike': 95.0, 'volume': 30, 'openInterest': 220,
                **_contract_identity(95.0, 'P', 200),
                'open_interest_as_of': '2026-11-26T16:00:00-05:00',
                'open_interest_as_of_source': 'saved_local_oi_history',
            },
        ],
    }

    result = analyzer.analyze_chain(calls, puts, historical_data=history)

    closing = [s for s in result['puts'] if s.signal_type == 'closing_flow']
    assert closing, 'expected closing_flow signal'
    signal = closing[0].to_dict()
    assert signal['metrics']['oi_change'] == -100.0
    assert signal['metrics']['open_interest'] == 120.0


def test_module30_does_not_compare_different_contract_or_adjusted_terms_at_same_strike():
    analyzer = UnusualActivityAnalyzer()
    current = _contract_identity(100.0, 'C', 100)
    previous = _contract_identity(100.0, 'C', 101)
    current_row = {
        **current,
        'volume': 200,
        'openInterest': 260,
        'lastPrice': 3.5,
        'open_interest_as_of': '2026-11-27T16:00:00-05:00',
        'open_interest_as_of_source': 'saved_local_oi_history',
    }
    previous_row = {
        **previous,
        'volume': 20,
        'openInterest': 100,
        'open_interest_as_of': '2026-11-26T16:00:00-05:00',
        'open_interest_as_of_source': 'saved_local_oi_history',
    }
    result = analyzer.analyze_chain(
        pd.DataFrame([current_row]),
        pd.DataFrame(),
        historical_data={'calls': [previous_row], 'puts': []},
    )

    assert result['oi_change_status'] == 'no_oi_history'
    assert not any(signal.metrics.get('oi_change') is not None for signal in result['calls'])

    previous_row['conId'] = current_row['conId']
    previous_row['is_adjusted'] = True
    previous_row['deliverable'] = {'shares': 50, 'cash': 500}
    previous_row['deliverable_status'] = 'present'
    result = analyzer.analyze_chain(
        pd.DataFrame([current_row]),
        pd.DataFrame(),
        historical_data={'calls': [previous_row], 'puts': []},
    )

    assert result['oi_change_status'] == 'no_oi_history'
    assert not any(signal.metrics.get('oi_change') is not None for signal in result['calls'])


def test_module30_does_not_use_inferred_oi_as_of_for_change():
    analyzer = UnusualActivityAnalyzer()
    calls = pd.DataFrame([
        {
            'strike': 100.0, 'volume': 200, 'openInterest': 260, 'lastPrice': 3.5,
            'open_interest_as_of_source': 'inferred_previous_trading_day_close',
        },
    ])
    puts = pd.DataFrame(columns=['strike', 'volume', 'openInterest', 'lastPrice'])
    history = {
        'calls': [{
            'strike': 100.0, 'volume': 20, 'openInterest': 100,
            'open_interest_as_of': '2026-11-26T16:00:00-05:00',
            'open_interest_as_of_source': 'saved_local_oi_history',
        }],
        'puts': [],
    }

    result = analyzer.analyze_chain(calls, puts, historical_data=history)

    assert result['oi_change_status'] == 'no_oi_history'
    assert result['oi_change_reason'] == 'no_oi_history'
    assert not any(signal.metrics.get('oi_change') is not None for signal in result['calls'])


def test_module30_missing_oi_is_not_treated_as_zero():
    analyzer = UnusualActivityAnalyzer()
    calls = pd.DataFrame([{
        'strike': 100.0,
        'volume': 200,
        'lastPrice': 3.5,
    }])
    puts = pd.DataFrame(columns=['strike', 'volume', 'lastPrice'])

    result = analyzer.analyze_chain(calls, puts)

    assert not any(signal.signal_type == 'high_vol_oi' for signal in result['calls'])
    assert result['calls'] == []


def test_module30_explicit_zero_oi_keeps_zero_oi_signal():
    analyzer = UnusualActivityAnalyzer()
    calls = pd.DataFrame([{
        **_contract_identity(100.0, 'C', 300),
        'strike': 100.0,
        'volume': 200,
        'openInterest': 0,
        **_contract_identity(100.0, 'C', 300),
        'lastPrice': 3.5,
        'open_interest_as_of': '2026-11-27T16:00:00-05:00',
        'open_interest_as_of_source': 'saved_local_oi_history',
    }])
    puts = pd.DataFrame(columns=['strike', 'volume', 'openInterest', 'lastPrice'])

    result = analyzer.analyze_chain(calls, puts)

    zero_oi_signals = [
        signal for signal in result['calls']
        if signal.signal_type == 'high_vol_oi'
    ]
    assert zero_oi_signals
    assert zero_oi_signals[0].metrics['open_interest'] == 0.0
    assert zero_oi_signals[0].metrics['ratio'] is None


def test_module30_verified_oi_without_contract_identity_cannot_create_oi_signal():
    analyzer = UnusualActivityAnalyzer()
    calls = pd.DataFrame([{
        'strike': 100.0,
        'volume': 200,
        'openInterest': 0,
        'lastPrice': 3.5,
        'open_interest_as_of': '2026-11-27T16:00:00-05:00',
        'open_interest_as_of_source': 'saved_local_oi_history',
    }])

    result = analyzer.analyze_chain(calls, pd.DataFrame())

    assert result['oi_provenance_status'] == 'unverified'
    assert result['oi_signal_bonus_allowed'] is False
    assert not any(signal.signal_type == 'high_vol_oi' for signal in result['calls'])


def test_module30_requires_verified_multiplier_for_premium_diagnostic():
    analyzer = UnusualActivityAnalyzer()
    calls = pd.DataFrame([{
        'strike': 100.0,
        'volume': 200,
        'lastPrice': 3.5,
        'contract_multiplier': 100,
    }])

    result = analyzer.analyze_chain(calls, pd.DataFrame())

    smart_money = [signal for signal in result['calls'] if signal.signal_type == 'smart_money']
    assert smart_money
    assert smart_money[0].metrics['premium'] == 70_000.0
    assert smart_money[0].metrics['contract_multiplier'] == 100
    assert smart_money[0].metrics['multiplier_status'] == 'valid'


def test_module30_inferred_oi_produces_no_oi_or_uoa_signal():
    analyzer = UnusualActivityAnalyzer()
    calls = pd.DataFrame([{
        'strike': 100.0,
        'volume': 200,
        'openInterest': 200,
        'lastPrice': 3.5,
        'open_interest_as_of': '2026-11-27T16:00:00-05:00',
        'open_interest_as_of_source': 'inferred_previous_trading_day_close',
    }])

    result = analyzer.analyze_chain(calls, pd.DataFrame())

    assert result['oi_provenance_status'] == 'inferred'
    assert result['oi_signal_bonus_allowed'] is False
    assert result['calls'] == []


def test_module30_deleted_oi_asof_stays_without_oi_signal():
    analyzer = UnusualActivityAnalyzer()
    calls = pd.DataFrame([{
        'strike': 100.0,
        'volume': 200,
        'openInterest': 200,
        'lastPrice': 3.5,
        'open_interest_as_of_source': 'saved_local_oi_history',
    }])

    result = analyzer.analyze_chain(calls, pd.DataFrame())

    assert result['oi_provenance_status'] == 'unverified'
    assert result['calls'] == []


def test_module30_formatter_shows_oi_history_context(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    text = generator._format_module30_unusual_activity(
        {
            'status': 'success',
            'total_signals': 2,
            'history_timestamp': '2026-03-17T22:27:06',
            'oi_change_status': 'available',
            'oi_change_source': 'saved_local_oi_history',
            'calls': [
                {
                    'strike': 632.5,
                    'signal_type': 'opening_build',
                    'metrics': {
                        'volume': 417,
                        'open_interest': 261,
                        'oi_change': 160,
                        'ratio': 4.13,
                    },
                }
            ],
            'puts': [],
        }
    )

    assert 'OI History Timestamp' in text
    assert 'dOI=160' in text
    assert 'Vol/OI=4.13x' in text


def test_module30_formatter_does_not_infer_oi_history_from_timestamp(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    text = generator._format_module30_unusual_activity({
        'status': 'success',
        'history_timestamp': '2026-03-17T22:27:06',
        'total_signals': 1,
        'calls': [{
            'strike': 632.5,
            'signal_type': 'opening_build',
            'metrics': {'volume': 417, 'open_interest': 261, 'oi_change': 160},
        }],
        'puts': [],
    })

    assert 'OI 變化: 未計算（no_oi_history）' in text
    assert 'OI History Timestamp' not in text
    assert 'dOI=160' not in text


def test_module30_formatter_discloses_missing_oi_history(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    text = generator._format_module30_unusual_activity({
        'status': 'success',
        'oi_change_status': 'no_oi_history',
        'oi_change_reason': 'no_oi_history',
        'total_signals': 0,
        'calls': [],
        'puts': [],
    })

    assert 'OI 變化: 未計算（no_oi_history）' in text


def test_module30_formatter_uses_clean_text_layout(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    text = generator._format_module30_unusual_activity(
        {
            'status': 'success',
            'total_signals': 1,
            'calls': [
                {
                    'strike': 330.0,
                    'signal_type': 'smart_money',
                    'metrics': {
                        'volume': 365,
                        'open_interest': 0,
                    },
                }
            ],
            'puts': [],
        }
    )

    assert '=== 模組 30：異動期權分析 ===' in text
    assert 'Call 信號:' in text
    assert '  - $330.0: smart_money (Vol: 365, OI: 0)' in text
    assert '?? Module 30' not in text
