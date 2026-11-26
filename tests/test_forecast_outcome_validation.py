from copy import deepcopy
import json

import pandas as pd
import pandas_market_calendars as calendars
import pytest

from calculation_layer.forecast_outcome_validation import (
    build_forecast_validation_records, evaluate_forecast_record, summarize_forecast_outcomes,
)
from calculation_layer.paper_rth_scheduler import merge_collection_batches
from calculation_layer.paper_snapshot_collector import collect_ranking_observations
from scripts.validate_price_forecasts import validate_sources, render_validation


def source():
    rows = [{'ticker': 'TEST', 'expiration': '2026-11-20', 'strategy': strategy,
             'strike': 110 if strategy.endswith('call') else 90,
             'bid': 2.5, 'ask': 3., 'entry_premium': 3. if strategy.startswith('long') else 2.5,
             'entry_basis': 'ask' if strategy.startswith('long') else 'bid',
             'multiplier': 100, 'conId': index + 1, 'strategy_rank': 1,
             'execution_blocked': True, 'status': 'priced'}
            for index, strategy in enumerate(('long_call', 'long_put', 'short_call', 'short_put'))]
    return {
        'evaluation_time': '2026-10-19T14:00:00+00:00',
        'snapshots': {'TEST:2026-11-20': {'calls': [], 'puts': []}},
        'ibkr_context': {'underlying_prices': {'TEST': 100}},
        'forecast_context': {'contexts': {'TEST:2026-11-20': {
            'status': 'available', 'forecast_volatility': .3, 'components': {'current_iv': .2}}}},
        'candidate_audit_schema': 'full_ranked_candidate_rows_v1', 'candidate_audit_rows': rows,
    }


def records():
    return build_forecast_validation_records(source())['records']


def history(*, entry_high=105., later_hit=True):
    schedule = calendars.get_calendar('NYSE').schedule(start_date='2026-10-19', end_date='2026-11-20')
    rows = [{'timestamp': str(stamp.date()), 'Open': 100, 'High': 105., 'Low': 98., 'Close': 102}
            for stamp in schedule.index]
    rows[0]['High'] = entry_high
    if later_hit:
        rows[1]['High'] = 112.
    return rows


def test_blocked_recommendations_still_freeze_all_coverage_levels_and_candidate_sides():
    payload = source()
    original = deepcopy(payload)
    evidence = build_forecast_validation_records(payload)
    assert payload == original
    assert len(evidence['records']) == 2
    assert evidence['additional_provider_requests'] == 0
    forecast = next(record for record in evidence['records'] if record['model'] == 'forecast')
    assert forecast['reference_price'] == 100
    assert [interval['nominal_coverage'] for interval in forecast['intervals']] == [.68, .80, .90, .95, .99]
    assert len(forecast['candidates']) == 4
    assert forecast['candidates'][0]['entry_basis'] == 'ask'
    payload['forecast_validation'] = evidence
    batch = collect_ranking_observations(payload)
    assert len(batch['forecast_validation']['records']) == 2
    assert all(row['execution_blocked'] for row in batch['captured'])
    merged = merge_collection_batches([batch, batch])
    assert len(merged['forecast_validation']['records']) == 2
    assert len(merged['forecast_validation']['duplicate_prediction_ids']) == 2


def test_reference_timestamp_requires_a_timezone_and_horizon_must_finish_before_scoring():
    payload = source()
    payload['evaluation_time'] = '2026-10-19T14:00:00'
    assert not build_forecast_validation_records(payload)['records']
    record = records()[1]
    result = evaluate_forecast_record(record, history(), as_of='2026-11-20T15:00:00Z')
    assert result['status'] == 'pending'
    assert result['coverage'] == []
    assert result['strategy_suitable'] is None


def test_interval_coverage_touch_and_terminal_profit_are_different_events():
    record = next(record for record in records() if record['model'] == 'forecast')
    result = evaluate_forecast_record(record, history(), as_of='2026-11-21T00:00:00Z')
    assert result['status'] == 'evaluated'
    assert all(row['covered'] for row in result['coverage'])
    call = next(row for row in result['candidate_outcomes'] if row['strategy'] == 'long_call')
    assert call['strike_touched'] is True
    assert call['theoretical_terminal_gross_pnl_per_contract'] == -300
    assert call['gross_profit_proxy'] is False
    assert call['theoretical_terminal_net_pnl_per_contract'] is None
    assert call['net_profit_proxy'] is None
    assert call['strategy_suitable'] is None
    assert not result['actual_trade_performance_verified']
    short = next(row for row in result['candidate_outcomes'] if row['strategy'] == 'short_call')
    assert short['theoretical_terminal_gross_pnl_per_contract'] == 250
    assert short['entry_execution_blocked']


def test_confirmed_touch_can_be_known_before_expiry_but_non_touch_is_still_censored():
    record = next(record for record in records() if record['model'] == 'forecast')
    result = evaluate_forecast_record(record, history(), as_of='2026-10-21T00:00:00Z')
    assert result['status'] == 'pending'
    assert result['coverage'] == []
    assert result['terminal_stock_price'] is None
    call = next(row for row in result['candidate_outcomes'] if row['strategy'] == 'long_call')
    put = next(row for row in result['candidate_outcomes'] if row['strategy'] == 'long_put')
    assert call['strike_touched'] is True
    assert call['theoretical_terminal_gross_pnl_per_contract'] is None
    assert put['strike_touched'] is None


def test_explicit_costs_are_applied_to_proxy_without_creating_a_real_trade_label():
    record = next(record for record in records() if record['model'] == 'forecast')
    result = evaluate_forecast_record(record, history(), as_of='2026-11-21T00:00:00Z', total_cost_per_contract=10)
    short = next(row for row in result['candidate_outcomes'] if row['strategy'] == 'short_call')
    assert short['theoretical_terminal_net_pnl_per_contract'] == 240
    assert short['net_profit_proxy'] is True
    assert short['strategy_suitable'] is None
    with pytest.raises(ValueError):
        evaluate_forecast_record(record, history(), as_of='2026-11-21T00:00:00Z', total_cost_per_contract=-1)


def test_covered_stock_call_payoff_uses_same_stock_reference_as_its_model_probability():
    record = next(record for record in records() if record['model'] == 'forecast')
    candidate = next(row for row in record['candidates'] if row['strategy'] == 'short_call')
    candidate['common_metrics'] = {'position_basis': 'covered_stock_plus_call'}
    result = evaluate_forecast_record(record, history(), as_of='2026-11-21T00:00:00Z')
    covered = next(row for row in result['candidate_outcomes'] if row['strategy'] == 'short_call')
    assert covered['position_basis'] == 'covered_stock_plus_call'
    assert covered['theoretical_terminal_gross_pnl_per_contract'] == 450
    assert covered['terminal_return_on_max_loss_proxy'] == pytest.approx(450 / 9750)


def test_invalid_entry_prices_do_not_generate_apparent_profitable_outcomes():
    record = next(record for record in records() if record['model'] == 'forecast')
    candidate = next(row for row in record['candidates'] if row['strategy'] == 'long_call')
    candidate.update(strike=90, bid=.8, ask=1., entry_premium=1., entry_underlying_price=100)
    result = evaluate_forecast_record(record, history(), as_of='2026-11-21T00:00:00Z')
    call = next(row for row in result['candidate_outcomes'] if row['strategy'] == 'long_call')
    assert call['strike_touched'] is True
    assert call['terminal_payoff_proxy_entry_usable'] is False
    assert call['theoretical_terminal_gross_pnl_per_contract'] is None
    assert call['gross_profit_proxy'] is None


def test_rank_quality_compares_only_saved_candidates_within_one_strategy_expiry():
    record = next(record for record in records() if record['model'] == 'forecast')
    row = next(row for row in record['candidates'] if row['strategy'] == 'long_call')
    row['strategy_rank'] = 5
    alternative = deepcopy(row)
    alternative.update(conId=999, strike=100, strategy_rank=8, bid=.8, ask=1., entry_premium=1.)
    record['candidates'].append(alternative)
    result = evaluate_forecast_record(record, history(), as_of='2026-11-21T00:00:00Z')
    comparison = result['ranking_validation']['long_call']
    assert comparison['rank_one_conId'] == row['conId']
    assert comparison['best_saved_candidate_in_hindsight'] == 999
    assert comparison['rank_one_matches_hindsight_best'] is False
    assert comparison['actual_recommendation_win_rate_verified'] is False


def test_interval_score_penalizes_width_and_misses_at_the_same_nominal_coverage():
    record = records()[0]
    record['intervals'] = [{'nominal_coverage': .8, 'lower': 99, 'upper': 103},
                           {'nominal_coverage': .8, 'lower': 90, 'upper': 110},
                           {'nominal_coverage': .8, 'lower': 90, 'upper': 91}]
    result = evaluate_forecast_record(record, history(), as_of='2026-11-21T00:00:00Z')
    narrow, wide, miss = result['coverage']
    assert narrow['interval_score'] < wide['interval_score'] < miss['interval_score']


def test_no_future_session_or_wrong_close_is_used_to_fill_an_expiry_gap():
    record = records()[0]
    bars = history()[:-1]
    bars.append({'timestamp': '2026-11-23', 'Open': 101, 'High': 104, 'Low': 100, 'Close': 103})
    result = evaluate_forecast_record(record, bars, as_of='2026-11-24T00:00:00Z')
    assert result['status'] == 'unavailable'
    assert result['reason'] == 'exact_expiry_session_close_missing'


def test_entry_day_intraday_order_and_missing_path_bars_do_not_create_false_touch_labels():
    record = next(record for record in records() if record['model'] == 'forecast')
    result = evaluate_forecast_record(record, history(entry_high=115, later_hit=False), as_of='2026-11-21T00:00:00Z')
    call = next(row for row in result['candidate_outcomes'] if row['strategy'] == 'long_call')
    assert call['strike_touched'] is None
    assert call['touch_limitation'] == 'entry_session_order_unknown'
    bars = history(later_hit=False)
    bars.pop(5)
    result = evaluate_forecast_record(record, bars, as_of='2026-11-21T00:00:00Z')
    call = next(row for row in result['candidate_outcomes'] if row['strategy'] == 'long_call')
    assert call['strike_touched'] is None
    assert call['touch_limitation'] == 'missing_path_sessions'
    complete = evaluate_forecast_record(record, history(later_hit=False), as_of='2026-11-21T00:00:00Z')
    assert next(row for row in complete['candidate_outcomes'] if row['strategy'] == 'long_call')['strike_touched'] is False


def test_conflicting_expiry_bars_are_not_silently_deduplicated():
    record = records()[0]
    bars = history()
    duplicate = deepcopy(bars[-1])
    duplicate['Close'] = 104
    bars.append(duplicate)
    result = evaluate_forecast_record(record, bars, as_of='2026-11-21T00:00:00Z')
    assert result['status'] == 'unavailable'


def test_repeated_horizons_and_option_contracts_do_not_inflate_coverage_sample_size():
    record = records()[0]
    first = evaluate_forecast_record(record, history(), as_of='2026-11-21T00:00:00Z')
    overlapping = deepcopy(first)
    overlapping['prediction_id'] = 'another_prediction'
    overlapping['prediction_time'] = '2026-10-20T14:00:00Z'
    summary = summarize_forecast_outcomes([first, first, overlapping])
    assert summary['unique_prediction_count'] == 2
    assert summary['duplicate_prediction_count'] == 1
    assert all(metric['raw_observation_count'] == 2 for metric in summary['coverage_metrics'])
    assert all(metric['nonoverlapping_sample_count'] == 1 for metric in summary['coverage_metrics'])
    assert all(not metric['sample_gate_met'] for metric in summary['coverage_metrics'])
    assert summary['actual_trade_win_rate'] is None
    assert summary['calibration_status'] == 'not_calibrated'


def test_model_versions_are_kept_in_separate_coverage_cohorts():
    first = evaluate_forecast_record(records()[0], history(), as_of='2026-11-21T00:00:00Z')
    newer = deepcopy(first)
    newer.update(prediction_id='new_model_record', model_version='new_version')
    summary = summarize_forecast_outcomes([first, newer])
    expected_intervals = {interval['nominal_coverage'] for interval in first['coverage']}
    assert len(summary['coverage_metrics']) == 2 * len(expected_intervals)
    assert {metric['nominal_coverage'] for metric in summary['coverage_metrics']} == expected_intervals
    assert all(metric['nonoverlapping_sample_count'] == 1 for metric in summary['coverage_metrics'])


def test_source_validation_is_read_only_and_reports_retrospective_origin(tmp_path):
    path = tmp_path / 'source.json'
    path.write_text(json.dumps(source()), encoding='utf-8')
    original = path.read_bytes()
    result = validate_sources([path], history={'tickers': {'TEST': {'rows': history()}}}, as_of='2026-11-21T00:00:00Z')
    assert path.read_bytes() == original
    assert all(row['prediction_origin'] == 'reconstructed_from_saved_inputs' for row in result['results'])
    assert not result['canonical_trade_labels_changed']
    assert not result['summary']['calibration_fit_performed']
    text = render_validation(result)
    assert '事後重建' in text
    assert '實際期權交易勝率：未提供' in text
