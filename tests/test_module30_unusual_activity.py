import pandas as pd

from calculation_layer.module30_unusual_activity import UnusualActivityAnalyzer
from output_layer.report_generator import ReportGenerator


def test_module30_detects_opening_build_from_oi_change():
    analyzer = UnusualActivityAnalyzer()
    calls = pd.DataFrame([
        {'strike': 100.0, 'volume': 200, 'openInterest': 260, 'lastPrice': 3.5},
    ])
    puts = pd.DataFrame(columns=['strike', 'volume', 'openInterest', 'lastPrice'])
    history = {
        'calls': [
            {'strike': 100.0, 'volume': 20, 'openInterest': 100},
        ],
        'puts': [],
    }

    result = analyzer.analyze_chain(calls, puts, historical_data=history)

    opening = [s for s in result['calls'] if s.signal_type == 'opening_build']
    assert opening, 'expected opening_build signal'
    signal = opening[0].to_dict()
    assert signal['metrics']['oi_change'] == 160.0
    assert signal['metrics']['previous_open_interest'] == 100.0


def test_module30_detects_closing_flow_from_oi_drop():
    analyzer = UnusualActivityAnalyzer()
    calls = pd.DataFrame(columns=['strike', 'volume', 'openInterest', 'lastPrice'])
    puts = pd.DataFrame([
        {'strike': 95.0, 'volume': 150, 'openInterest': 120, 'lastPrice': 4.0},
    ])
    history = {
        'calls': [],
        'puts': [
            {'strike': 95.0, 'volume': 30, 'openInterest': 220},
        ],
    }

    result = analyzer.analyze_chain(calls, puts, historical_data=history)

    closing = [s for s in result['puts'] if s.signal_type == 'closing_flow']
    assert closing, 'expected closing_flow signal'
    signal = closing[0].to_dict()
    assert signal['metrics']['oi_change'] == -100.0
    assert signal['metrics']['open_interest'] == 120.0


def test_module30_formatter_shows_oi_history_context(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    text = generator._format_module30_unusual_activity(
        {
            'status': 'success',
            'total_signals': 2,
            'history_timestamp': '2026-03-17T22:27:06',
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
