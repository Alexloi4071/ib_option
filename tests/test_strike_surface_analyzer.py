from __future__ import annotations

import json
from pathlib import Path

from output_layer.strike_surface_analyzer import StrikeSurfaceAnalyzer


def _option_row(
    strike: float,
    bid: float,
    ask: float,
    mark: float,
    oi: float,
    volume: float,
    iv_percent: float,
    delta: float,
) -> dict:
    return {
        'strike': strike,
        'bid': bid,
        'ask': ask,
        'markPrice': mark,
        'lastPrice': mark,
        'openInterest': oi,
        'volume': volume,
        'impliedVolatility': iv_percent,
        'delta': delta,
        'gamma': 0.02,
        'theta': -0.05,
        'vega': 0.12,
        'rho': 0.03,
        'tradingClass': 'TEST',
        'currency': 'USD',
        'multiplier': '100',
        'is_adjusted': False,
        'deliverable_status': 'standard_declared',
        'quote_observed_at': '2026-04-14T10:00:00-04:00',
        'exchange': 'SMART',
        'quote_condition': 'regular',
        'open_interest_as_of': '2026-04-14T16:00:00-04:00',
        'open_interest_as_of_source': 'saved_local_oi_history',
    }


def _build_report(
    generated_at: str,
    calls: list[dict],
    puts: list[dict],
    current_price: float = 100.0,
) -> dict:
    return {
        'metadata': {
            'ticker': 'TEST',
            'generated_at': generated_at,
        },
        'raw_data': {
            'ticker': 'TEST',
            'current_price': current_price,
            'expiration_date': '2026-06-18',
            'trading_days_to_expiration': 48,
            'calendar_days_to_expiration': 66,
            'day_count_basis': 'trading_days',
            'implied_volatility': 25.0,
            'risk_free_rate': 4.29,
            'dividend_yield': 0.004,
            'option_chain': {
                'calls': calls,
                'puts': puts,
            },
        },
    }


def test_strike_surface_adds_top_oi_strike_outside_near_atm_window():
    analyzer = StrikeSurfaceAnalyzer()
    calls = [
        _option_row(90.0, 11.8, 12.2, 12.0, 120, 12, 29.0, 0.80),
        _option_row(95.0, 8.4, 8.8, 8.6, 150, 18, 27.0, 0.68),
        _option_row(100.0, 5.8, 6.2, 6.0, 180, 25, 25.0, 0.52),
        _option_row(105.0, 3.8, 4.2, 4.0, 170, 30, 24.0, 0.39),
        _option_row(110.0, 2.2, 2.6, 2.4, 190, 22, 23.0, 0.28),
        _option_row(120.0, 0.7, 1.1, 0.9, 5000, 55, 22.0, 0.12),
    ]
    puts = [
        _option_row(90.0, 0.9, 1.2, 1.0, 110, 15, 30.0, -0.10),
        _option_row(95.0, 1.8, 2.1, 2.0, 140, 20, 28.0, -0.22),
        _option_row(100.0, 3.3, 3.7, 3.5, 175, 28, 25.0, -0.46),
        _option_row(105.0, 5.6, 6.0, 5.8, 155, 24, 24.0, -0.60),
        _option_row(110.0, 8.8, 9.2, 9.0, 130, 18, 23.5, -0.73),
    ]
    report = _build_report('2026-04-14T10:00:00', calls, puts)

    audit = analyzer.analyze_report(report, nearby_strikes=1, top_oi=1)

    call_focus_rows = audit['sides']['call']['focus_rows']
    strikes = [row['strike'] for row in call_focus_rows]
    assert strikes == [95.0, 100.0, 105.0, 120.0]

    oi_wall_row = next(row for row in call_focus_rows if row['strike'] == 120.0)
    assert 'top_open_interest' in oi_wall_row['selection_reasons']
    assert 'oi_concentration' in oi_wall_row['flags']


def test_strike_surface_reports_oi_build_and_unusual_activity_from_previous_snapshot():
    analyzer = StrikeSurfaceAnalyzer()
    previous_calls = [
        _option_row(95.0, 8.4, 8.8, 8.6, 150, 18, 27.0, 0.68),
        _option_row(100.0, 5.8, 6.2, 6.0, 180, 25, 25.0, 0.52),
        _option_row(105.0, 3.0, 3.4, 3.2, 100, 20, 21.0, 0.39),
    ]
    current_calls = [
        _option_row(95.0, 8.5, 8.9, 8.7, 155, 20, 27.4, 0.67),
        _option_row(100.0, 6.0, 6.3, 6.1, 185, 30, 25.3, 0.51),
        _option_row(105.0, 4.4, 4.8, 4.6, 260, 180, 26.5, 0.42),
    ]
    previous_puts = [
        _option_row(95.0, 1.8, 2.1, 2.0, 140, 20, 28.0, -0.22),
        _option_row(100.0, 3.3, 3.7, 3.5, 175, 28, 25.0, -0.46),
        _option_row(105.0, 5.6, 6.0, 5.8, 155, 24, 24.0, -0.60),
    ]
    current_puts = [
        _option_row(95.0, 1.7, 2.0, 1.9, 138, 18, 28.1, -0.23),
        _option_row(100.0, 3.5, 3.9, 3.7, 176, 32, 25.2, -0.47),
        _option_row(105.0, 5.7, 6.1, 5.9, 150, 22, 24.1, -0.61),
    ]

    for row in previous_calls + previous_puts:
        row['open_interest_as_of'] = '2026-04-13T16:00:00-04:00'
        row['open_interest_as_of_source'] = 'saved_local_oi_history'
    for row in current_calls + current_puts:
        row['open_interest_as_of'] = '2026-04-14T16:00:00-04:00'
        row['open_interest_as_of_source'] = 'saved_local_oi_history'

    previous_report = _build_report('2026-04-13T15:59:00', previous_calls, previous_puts)
    current_report = _build_report('2026-04-14T09:40:00', current_calls, current_puts)

    audit = analyzer.analyze_report(
        current_report=current_report,
        previous_report=previous_report,
        nearby_strikes=1,
        top_oi=1,
    )

    focus_row = next(row for row in audit['sides']['call']['focus_rows'] if row['strike'] == 105.0)
    assert focus_row['change']['oi_change'] == 160.0
    assert 'oi_build' in focus_row['change']['flags']
    assert 'repriced' in focus_row['change']['flags']
    assert 'iv_repriced' in focus_row['change']['flags']

    call_signal_types = [signal['signal_type'] for signal in audit['unusual_activity_signals']['calls']]
    assert 'opening_build' in call_signal_types
    opening_signal = next(
        signal for signal in audit['unusual_activity_signals']['calls']
        if signal['signal_type'] == 'opening_build'
    )
    assert opening_signal['contract_identity_key']
    assert opening_signal['contract_identity']['tradingClass'] == 'TEST'
    assert opening_signal['metrics']['contract_multiplier'] == 100
    assert opening_signal['metrics']['quote_observed_at'] == '2026-04-14T10:00:00-04:00'
    assert opening_signal['metrics']['quote_condition'] == 'regular'


def test_strike_surface_resolves_previous_report_from_history_index(tmp_path: Path):
    analyzer = StrikeSurfaceAnalyzer()
    report_dir = tmp_path / 'output' / 'TEST' / 'json'
    report_dir.mkdir(parents=True)

    previous_path = report_dir / 'report_TEST_20260413_213227.json'
    current_path = report_dir / 'report_TEST_20260414_101500.json'
    payload = _build_report('2026-04-14T10:15:00', [], [])
    previous_path.write_text(json.dumps(payload), encoding='utf-8')
    current_path.write_text(json.dumps(payload), encoding='utf-8')

    history = [
        {
            'timestamp': '20260413_213227',
            'file_path': 'output/TEST\\json\\report_TEST_20260413_213227.json',
        },
        {
            'timestamp': '20260414_101500',
            'file_path': 'output/TEST\\json\\report_TEST_20260414_101500.json',
        },
    ]
    (report_dir / 'history_index.json').write_text(json.dumps(history), encoding='utf-8')

    resolved = analyzer.resolve_previous_report_path(current_path)
    assert resolved == previous_path.resolve()


def test_surface_rejects_previous_report_for_another_ticker_or_expiry():
    analyzer = StrikeSurfaceAnalyzer()
    calls = [_option_row(100, 5.8, 6.2, 6.0, 180, 25, 25.0, 0.52)]
    current = _build_report('2026-04-14T10:00:00-04:00', calls, [])

    other_ticker = _build_report('2026-04-13T10:00:00-04:00', calls, [])
    other_ticker['raw_data']['ticker'] = 'OTHER'
    other_expiry = _build_report('2026-04-13T10:00:00-04:00', calls, [])
    other_expiry['raw_data']['expiration_date'] = '2026-06-19'

    for previous in (other_ticker, other_expiry):
        audit = analyzer.analyze_report(current, previous)
        assert audit['comparison_available'] is False
        assert audit['matched_contract_count'] == 0
        assert not audit['sides']['call']['top_changes']


def test_surface_rejects_future_or_equal_previous_report_time():
    analyzer = StrikeSurfaceAnalyzer()
    row = _option_row(100, 5.8, 6.2, 6.0, 180, 25, 25.0, 0.52)
    current = _build_report('2026-04-14T10:00:00-04:00', [row], [])

    for timestamp in ('2026-04-14T10:00:00-04:00', '2026-04-15T10:00:00-04:00'):
        previous = _build_report(timestamp, [dict(row)], [])
        audit = analyzer.analyze_report(current, previous)
        assert audit['comparison_available'] is False
        assert audit['comparison_status'] == 'previous_report_not_strictly_earlier'


def test_surface_does_not_pair_adjusted_and_standard_contracts_at_same_strike():
    analyzer = StrikeSurfaceAnalyzer()
    previous_row = _option_row(100, 5.8, 6.2, 6.0, 100, 25, 25.0, 0.52)
    current_row = _option_row(100, 5.8, 6.2, 6.0, 260, 25, 25.0, 0.52)
    current_row.update({
        'is_adjusted': True,
        'deliverable': {'shares': 50, 'cash': 500},
        'deliverable_status': 'present',
    })
    previous_row['open_interest_as_of'] = '2026-04-13T16:00:00-04:00'
    current_row['open_interest_as_of'] = '2026-04-14T16:00:00-04:00'
    current = _build_report('2026-04-14T10:00:00-04:00', [current_row], [])
    previous = _build_report('2026-04-13T10:00:00-04:00', [previous_row], [])

    audit = analyzer.analyze_report(current, previous)

    assert audit['comparison_available'] is False
    assert audit['comparison_status'] == 'no_identity_matched_contracts'
    assert audit['sides']['call']['matched_contract_count'] == 0
    assert audit['sides']['call']['focus_rows'][0]['change'] == {}


def test_surface_matches_saved_oi_history_by_contract_identity_and_keeps_provenance():
    analyzer = StrikeSurfaceAnalyzer()
    previous_row = _option_row(100, 5.8, 6.2, 6.0, 100, 25, 25.0, 0.52)
    current_row = _option_row(100, 6.0, 6.4, 6.2, 260, 25, 25.0, 0.52)
    previous_row['open_interest_as_of'] = '2026-04-13T16:00:00-04:00'
    current_row['open_interest_as_of'] = '2026-04-14T16:00:00-04:00'
    current = _build_report('2026-04-14T10:00:00-04:00', [current_row], [])
    previous = _build_report('2026-04-13T10:00:00-04:00', [previous_row], [])

    audit = analyzer.analyze_report(current, previous)
    row = audit['sides']['call']['focus_rows'][0]

    assert audit['comparison_available'] is True
    assert row['change']['oi_change'] == 160.0
    assert row['contract_identity_key']
    assert row['open_interest_as_of_source'] == 'saved_local_oi_history'
    assert row['oi_signal_provenance'] == 'verified_saved_history'
    assert row['change']['oi_change_status'] == 'available'
    assert row['quote_observed_at'] == '2026-04-14T10:00:00-04:00'
    assert row['exchange'] == 'SMART'
    assert row['quote_condition'] == 'regular'
