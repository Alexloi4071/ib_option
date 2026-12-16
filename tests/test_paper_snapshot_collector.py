import pytest
from calculation_layer.paper_snapshot_collector import collect_paper_snapshot, collect_ranking_observations, find_ranking_exit_observation, label_ranking_collection_batch, label_ranking_observation_pair, label_paper_snapshot, save_paper_snapshot, load_paper_snapshot, build_labeled_dataset, summarize_labeled_dataset, calibration_readiness, build_empirical_validation_report, build_report_from_collection_batches, write_empirical_validation_report, _quote_replay_block_reason
from calculation_layer.paper_rth_scheduler import save_collection_batch

def test_paper_snapshot_is_read_only_and_unlabeled():
    quote = {"bid": 1.2}
    snapshot = collect_paper_snapshot(ticker="aapl", quote=quote, analysis_id="x1")
    quote["bid"] = 9
    assert snapshot["ticker"] == "AAPL"
    assert snapshot["quote"]["bid"] == 1.2
    assert snapshot["read_only"] and not snapshot["order_submitted"]
    assert snapshot["label_status"] == "unlabeled"
    assert snapshot["collection_reason"] == "scheduled_rth_snapshot"
    assert snapshot["outcome"] is None


def test_paper_replay_does_not_block_on_oi_freshness_warning():
    observation = {
        'market_data_type': 1,
        'outside_rth': False,
        'open_interest_freshness': 'stale_over_5_days',
        'quote_condition_available': True,
        'exchange': 'CBOE',
        'quote': {
            'bid': 1.0,
            'ask': 1.1,
            'bid_exchange': 'CBOE',
            'ask_exchange': 'CBOE',
            'open_interest_freshness': 'stale_over_5_days',
        },
        'contract_identity': {'multiplier': 100},
    }

    assert _quote_replay_block_reason(observation) is None

def test_label_paper_snapshot_preserves_entry_and_rejects_second_label():
    snapshot = collect_paper_snapshot(ticker="AAPL", quote={"bid": 1}, analysis_id="x")
    labeled = label_paper_snapshot(snapshot, exit_quote={"bid": 2}, exited_at="2026-01-01", pnl=100, label="profit")
    assert snapshot["label_status"] == "unlabeled"
    assert labeled["label_status"] == "labeled"
    assert labeled["outcome"]["pnl"] == 100
    with pytest.raises(ValueError):
        label_paper_snapshot(labeled, exit_quote={}, exited_at="2026-01-02")

def test_paper_snapshot_round_trip(tmp_path):
    snapshot = collect_paper_snapshot(ticker="AAPL", quote={"bid": 1}, analysis_id="x")
    path = save_paper_snapshot(snapshot, tmp_path / "snapshot.json")
    assert load_paper_snapshot(path)["analysis_id"] == "x"

def test_build_labeled_dataset_excludes_unlabeled():
    entry = collect_paper_snapshot(ticker='AAPL', quote={'bid': 1}, analysis_id='x')
    labeled = label_paper_snapshot(entry, exit_quote={'bid': 2}, exited_at='2026-01-02', pnl=1)
    rows = build_labeled_dataset([entry, labeled])
    assert len(rows) == 1 and rows[0]['analysis_id'] == 'x'
    assert summarize_labeled_dataset(rows)['calibration_status'] == 'not_calibrated'
    assert calibration_readiness(rows, minimum_samples=1)['status'] == 'insufficient_labeled_samples'

def test_empirical_report_is_descriptive_and_uncalibrated():
    labeled = label_paper_snapshot(collect_paper_snapshot(ticker='AAPL', quote={}, analysis_id='x'), exit_quote={}, exited_at='2026-01-02', pnl=2)
    report = build_empirical_validation_report([labeled], minimum_samples=1)
    assert report['dataset']['profit_count'] == 1
    assert report['calibration_status'] == 'not_calibrated'


def test_empirical_report_separates_unlabeled_ranking_observations():
    labeled = label_paper_snapshot(
        collect_paper_snapshot(ticker='AAPL', quote={}, analysis_id='labeled'),
        exit_quote={}, exited_at='2026-01-02', pnl=2,
    )
    ranking = collect_ranking_observations({
        'ranked': [{'ticker': 'AAPL', 'expiration': '2026-11-20', 'strategy': 'long_call'}],
    })['captured'][0]
    report = build_empirical_validation_report([labeled, ranking], minimum_samples=2)
    assert report['collection']['observation_count'] == 2
    assert report['collection']['labeled_observation_count'] == 1
    assert report['collection']['unlabeled_observation_count'] == 1
    assert report['collection']['ranking_observation_count'] == 1
    assert report['dataset']['sample_count'] == 1
    assert report['readiness']['status'] == 'insufficient_labeled_samples'


def test_report_tracks_timing_coverage_for_unlabeled_ranking_observations(tmp_path):
    timing = {
        'status': 'wait',
        'entry_trigger': {'status': 'waiting', 'value': 105.0},
        'exit_rules': {
            'theta_exit': True, 'iv_crush_exit': False,
            'stop_loss': 95.0, 'target_price': 115.0,
        },
        'roll_conditions': ['near_expiry_review'],
    }
    batch = collect_ranking_observations({
        'ranked': [
            {'ticker': 'AAPL', 'expiration': '2026-11-20', 'strategy': 'long_call',
             'entry_exit_timing': timing},
            {'ticker': 'MSFT', 'expiration': '2026-11-20', 'strategy': 'long_put'},
        ],
    }, analysis_id_prefix='timing-run')
    assert batch['captured'][0]['entry_exit_timing'] == timing

    report = build_empirical_validation_report(batch['captured'])
    coverage = report['collection']['timing_coverage']
    assert report['dataset']['sample_count'] == 0
    assert coverage['observation_count'] == 2
    assert coverage['timing_observation_count'] == 1
    assert coverage['timing_missing_count'] == 1
    assert coverage['timing_wait_count'] == 1
    assert coverage['entry_trigger_available_count'] == 1
    assert coverage['stop_loss_reference_count'] == 1
    assert coverage['target_reference_count'] == 1
    assert coverage['theta_exit_rule_count'] == 1
    assert coverage['iv_crush_exit_rule_count'] == 1
    assert coverage['roll_rule_count'] == 1

    markdown = write_empirical_validation_report(report, tmp_path / 'coverage.md')
    text = open(markdown, encoding='utf-8').read()
    assert 'Timing coverage (all observations): 1/2' in text
    assert 'Trigger/stop/target coverage: 1/1/1' in text

def test_report_from_multi_day_batches_deduplicates_and_keeps_errors(tmp_path):
    a = label_paper_snapshot(collect_paper_snapshot(ticker='AAPL', quote={}, analysis_id='a'), exit_quote={}, exited_at='2026-01-02', pnl=1)
    b = label_paper_snapshot(collect_paper_snapshot(ticker='MSFT', quote={}, analysis_id='b'), exit_quote={}, exited_at='2026-01-03', pnl=-1)
    p1 = save_collection_batch({'captured': [a], 'errors': [{'ticker': 'X'}]}, tmp_path / 'd1.json')
    p2 = save_collection_batch({'captured': [a, b], 'errors': []}, tmp_path / 'd2.json')
    report = build_report_from_collection_batches([p1, p2], minimum_samples=2)
    assert report['dataset']['sample_count'] == 2
    assert report['duplicate_analysis_ids'] == ['a']
    assert report['collection_errors'] == [{'ticker': 'X'}]

def test_empirical_report_writes_json_and_markdown(tmp_path):
    report = build_empirical_validation_report([], minimum_samples=1)
    assert 'not_calibrated' in open(write_empirical_validation_report(report, tmp_path / 'report.md'), encoding='utf-8').read()
    assert load_paper_snapshot(write_empirical_validation_report(report, tmp_path / 'report.json'))['calibration_status'] == 'not_calibrated'


def test_labeled_snapshot_preserves_cost_basis_and_horizon():
    snapshot = collect_paper_snapshot(ticker='AAPL', quote={'ask': 2.0}, analysis_id='cost-1', strategy='Long Call', entry_basis='ask', holding_horizon_days=5)
    labeled = label_paper_snapshot(snapshot, exit_quote={'bid': 2.8}, exited_at='2026-01-05', pnl=70, fees=2.5, slippage=1.5, exit_basis='bid')
    outcome = labeled['outcome']
    assert outcome['fees'] == 2.5
    assert outcome['slippage'] == 1.5
    assert outcome['exit_basis'] == 'bid'
    assert outcome['holding_horizon_days'] == 5
    rows = build_labeled_dataset([labeled])
    summary = summarize_labeled_dataset(rows)
    assert summary['cost_observation_count'] == 1
    assert summary['average_holding_horizon_days'] == 5.0


def test_paper_snapshot_preserves_timing_context_and_reports_coverage():
    timing = {
        'status': 'wait',
        'entry_trigger': {'status': 'waiting', 'value': 105.0},
        'roll_conditions': ['near_expiry_review'],
    }
    snapshot = collect_paper_snapshot(
        ticker='AAPL', quote={'ask': 2.0}, analysis_id='timing-1',
        entry_exit_timing=timing,
    )
    timing['status'] = 'ready'
    labeled = label_paper_snapshot(snapshot, exit_quote={'bid': 1.8}, exited_at='2026-01-05', pnl=-20)
    rows = build_labeled_dataset([labeled])
    assert rows[0]['entry_exit_timing']['status'] == 'wait'
    summary = summarize_labeled_dataset(rows)
    assert summary['timing_observation_count'] == 1
    assert summary['timing_wait_count'] == 1
    assert summary['timing_trigger_available_count'] == 1
    assert summary['timing_roll_rule_count'] == 1


def test_ranking_observations_are_separate_unlabeled_read_only_rows():
    batch = collect_ranking_observations({
        'screening': {'source': 'finviz', 'tickers': ['AAPL']},
        'ibkr_context': {'market_data': {'code': 1}},
        'ranked': [{
            'ticker': 'AAPL', 'expiration': '2026-11-20', 'strategy': 'long_call',
            'ranking_score': 8.5, 'snapshot_source': 'ibkr_snapshot',
            'market_data_type': 1, 'ranking_eligibility': 'review_candidate',
            'execution_blocked': False, 'quote_quality_warnings': [],
        }],
    }, analysis_id_prefix='run1')
    row = batch['captured'][0]
    assert batch['schema_version'] == 'paper_ranking_collection_v1'
    assert row['schema_version'] == 'paper_ranking_observation_v1'
    assert row['analysis_id'] == 'run1_AAPL_2026-11-20_long_call_0'
    assert row['label_status'] == 'unlabeled'
    assert row['read_only'] and not row['order_submitted']
    assert row['snapshot_source'] == 'ibkr_snapshot'
    assert row['quote']['ranking_score'] == 8.5


def test_full_candidate_audit_rows_are_all_saved_for_replay():
    rows = [
        {
            'ticker': 'NVDA', 'expiration': '2026-12-31', 'strike': 100,
            'strategy': 'long_call', 'conId': 1, 'quote_observed_at': '2026-11-18T18:30:00+00:00',
        },
        {
            'ticker': 'NVDA', 'expiration': '2026-12-31', 'strike': 100,
            'strategy': 'short_call', 'conId': 1, 'quote_observed_at': '2026-11-18T18:30:00+00:00',
        },
        {
            'ticker': 'NVDA', 'expiration': '2026-12-31', 'strike': 105,
            'strategy': 'long_call', 'conId': 2, 'quote_observed_at': '2026-11-18T18:30:00+00:00',
        },
    ]
    batch = collect_ranking_observations({
        'candidate_audit_schema': 'full_ranked_candidate_rows_v1',
        'candidate_audit_rows': rows,
        'ranked': [rows[0]],
        'candidate_count': 3,
    }, analysis_id_prefix='full-run')
    assert len(batch['captured']) == 3
    assert batch['observation_scope'] == 'full_candidate_universe'
    assert batch['source_row_count'] == 3
    assert batch['captured_count'] == 3
    assert [row['strategy'] for row in batch['captured']] == [
        'long_call', 'short_call', 'long_call',
    ]
    assert {row['captured_at'] for row in batch['captured']} == {'2026-11-18T18:30:00+00:00'}


def test_legacy_ranking_collection_keeps_compact_fallback_scope():
    batch = collect_ranking_observations({
        'ranked': [
            {'ticker': 'AAPL', 'expiration': '2026-11-20', 'strategy': 'long_call'},
            {'ticker': 'AAPL', 'expiration': '2026-11-20', 'strategy': 'long_put'},
        ],
        'candidate_count': 20,
    }, analysis_id_prefix='legacy-run')
    assert len(batch['captured']) == 2
    assert batch['observation_scope'] == 'compact_ranked_view'
    assert batch['source_candidate_count'] == 20

def test_live_ranking_observations_preserve_live_mode_and_reason():
    batch = collect_ranking_observations({
        'mode': 'live',
        'ranked': [{'ticker': 'AAPL', 'expiration': '2026-11-20', 'strategy': 'long_call'}],
    })
    assert batch['collection_reason'] == 'cross_ticker_rank_live'
    assert batch['captured'][0]['mode'] == 'live'
    assert batch['captured'][0]['collection_reason'] == 'cross_ticker_rank_live'


def test_ranking_observation_preserves_provenance_and_oi_freshness_fields():
    batch = collect_ranking_observations({
        'ranked': [{
            'ticker': 'AAPL', 'expiration': '2026-11-20', 'strategy': 'long_call',
            'open_interest_source': 'ibkr_ticker_callOpenInterest',
            'open_interest_as_of': '2026-10-12T14:00:00+00:00',
            'open_interest_observed_at': '2026-10-13T14:00:00+00:00',
            'open_interest_age_days': 1.0, 'open_interest_freshness': 'fresh',
            'exchange_provenance_status': 'present',
            'quote_condition_status': 'unavailable',
            'quote_condition_limitation': 'condition_unavailable_from_provider',
        }],
    })
    row = batch['captured'][0]
    assert row['open_interest_source'] == 'ibkr_ticker_callOpenInterest'
    assert row['open_interest_as_of_status'] is None
    assert row['open_interest_freshness'] == 'fresh'
    assert row['quote_condition_limitation'] == 'condition_unavailable_from_provider'


def test_ranking_quote_replay_uses_long_premium_ask_to_bid_basis():
    entry = {
        'analysis_id': 'e', 'ticker': 'AAPL', 'expiration': '2026-11-20',
        'multiplier': 100,
        'strategy': 'long_call', 'captured_at': '2026-01-01T10:00:00+00:00',
        'quote': {'ask': 2.0, 'bid': 1.8, 'bid_exchange': 'CBOE', 'ask_exchange': 'CBOE'},
        'market_data_type': 1, 'outside_rth': False, 'quote_condition_available': True,
        'open_interest_freshness': 'fresh', 'label_status': 'unlabeled',
    }
    exit_row = {
        'analysis_id': 'x', 'ticker': 'AAPL', 'expiration': '2026-11-20',
        'multiplier': 100,
        'strategy': 'long_call', 'captured_at': '2026-01-02T10:00:00+00:00',
        'quote': {'ask': 2.6, 'bid': 2.4, 'bid_exchange': 'CBOE', 'ask_exchange': 'CBOE'},
        'market_data_type': 1, 'outside_rth': False, 'quote_condition_available': True,
        'open_interest_freshness': 'fresh', 'label_status': 'unlabeled',
    }
    assert find_ranking_exit_observation(entry, [entry, exit_row], minimum_elapsed_days=1) is exit_row
    result = label_ranking_observation_pair(entry, exit_row, fees=1.0)
    assert result['status'] == 'labeled'
    assert result['snapshot']['outcome']['entry_basis'] == 'ask'
    assert result['snapshot']['outcome']['exit_basis'] == 'bid'
    assert result['snapshot']['outcome']['gross_pnl'] == pytest.approx(40.0)
    assert result['snapshot']['outcome']['pnl'] == pytest.approx(39.0)
    assert result['snapshot']['outcome']['holding_horizon_days'] == pytest.approx(1.0)
    assert result['snapshot']['outcome']['entry_captured_at'] == entry['captured_at']
    assert result['snapshot']['outcome']['exit_captured_at'] == exit_row['captured_at']
    assert entry['label_status'] == 'unlabeled'


def test_ranking_quote_replay_rejects_frozen_or_execution_blocked_observations():
    entry = {
        'analysis_id': 'e', 'ticker': 'AAPL', 'expiration': '2026-11-20',
        'multiplier': 100,
        'strike': 100, 'strategy': 'long_call',
        'captured_at': '2026-01-01T10:00:00+00:00',
        'quote': {'bid': 1.8, 'ask': 2.0, 'market_data_type': 2,
                  'bid_exchange': 'CBOE', 'ask_exchange': 'CBOE'},
        'market_data_type': 2, 'outside_rth': False, 'quote_condition_available': True,
        'open_interest_freshness': 'fresh', 'label_status': 'unlabeled',
    }
    exit_row = {
        'analysis_id': 'x', 'ticker': 'AAPL', 'expiration': '2026-11-20',
        'multiplier': 100,
        'strike': 100, 'strategy': 'long_call',
        'captured_at': '2026-01-03T10:00:00+00:00',
        'quote': {'bid': 2.4, 'ask': 2.6, 'market_data_type': 1,
                  'bid_exchange': 'CBOE', 'ask_exchange': 'CBOE'},
        'market_data_type': 1, 'outside_rth': False, 'quote_condition_available': True,
        'open_interest_freshness': 'fresh', 'label_status': 'unlabeled',
    }
    result = label_ranking_observation_pair(entry, exit_row)
    assert result == {
        'status': 'not_labeled',
        'reason': 'entry_quote_not_executable',
        'quality_reason': 'delayed_or_frozen_market_data',
    }

    entry['market_data_type'] = 1
    entry['quote']['market_data_type'] = 1
    exit_row['execution_blocked'] = True
    result = label_ranking_observation_pair(entry, exit_row)
    assert result['reason'] == 'exit_quote_not_executable'
    assert result['quality_reason'] == 'execution_blocked'


def test_ranking_quote_replay_requires_two_sided_valid_quotes_and_skips_bad_exit():
    entry = {
        'analysis_id': 'e', 'ticker': 'AAPL', 'expiration': '2026-11-20',
        'multiplier': 100,
        'strike': 100, 'strategy': 'long_call',
        'captured_at': '2026-01-01T10:00:00+00:00',
        'quote': {'ask': 2.0, 'bid': 1.8, 'bid_exchange': 'CBOE', 'ask_exchange': 'CBOE'},
        'market_data_type': 1, 'outside_rth': False, 'quote_condition_available': True,
        'open_interest_freshness': 'fresh', 'label_status': 'unlabeled',
    }
    missing_side_exit = {
        'analysis_id': 'x1', 'ticker': 'AAPL', 'expiration': '2026-11-20',
        'strike': 100, 'strategy': 'long_call',
        'captured_at': '2026-01-02T10:00:00+00:00',
        'quote': {'bid': 2.4}, 'label_status': 'unlabeled',
    }
    valid_exit = {
        'analysis_id': 'x2', 'ticker': 'AAPL', 'expiration': '2026-11-20',
        'multiplier': 100,
        'strike': 100, 'strategy': 'long_call',
        'captured_at': '2026-01-03T10:00:00+00:00',
        'quote': {'bid': 2.5, 'ask': 2.7, 'bid_exchange': 'CBOE', 'ask_exchange': 'CBOE'},
        'market_data_type': 1, 'outside_rth': False, 'quote_condition_available': True,
        'open_interest_freshness': 'fresh', 'label_status': 'unlabeled',
    }
    preview = label_ranking_collection_batch(
        {'captured': [entry, missing_side_exit, valid_exit]}, minimum_elapsed_days=1,
    )
    assert preview['labeling']['matched_count'] == 1
    assert preview['captured'][0]['outcome']['source_analysis_id'] == 'x2'
    assert preview['captured'][1]['label_status'] == 'unlabeled'

    unverified_entry = {
        **entry,
        'market_data_type': None,
    }
    unverified_entry['quote'] = dict(entry['quote'])
    unverified_entry['quote'].pop('market_data_type', None)
    result = label_ranking_observation_pair(unverified_entry, valid_exit)
    assert result['reason'] == 'entry_quote_not_executable'
    assert result['quality_reason'] == 'market_data_type_unverified'

    missing_entry_side = {
        **entry, 'quote': {'ask': 2.0, 'bid': 1.8},
        'execution_blocked': True,
    }
    result = label_ranking_observation_pair(missing_entry_side, valid_exit)
    assert result['reason'] == 'entry_quote_not_executable'
    assert result['quality_reason'] == 'execution_blocked'


def test_ranking_quote_replay_rejects_crossed_quotes():
    entry = {
        'analysis_id': 'e', 'ticker': 'AAPL', 'expiration': '2026-11-20',
        'strike': 100, 'strategy': 'long_call',
        'captured_at': '2026-01-01T10:00:00+00:00',
        'quote': {'bid': 2.1, 'ask': 2.0, 'bid_exchange': 'CBOE', 'ask_exchange': 'CBOE'},
        'market_data_type': 1, 'outside_rth': False, 'quote_condition_available': True,
        'open_interest_freshness': 'fresh', 'label_status': 'unlabeled',
    }
    exit_row = {
        'analysis_id': 'x', 'ticker': 'AAPL', 'expiration': '2026-11-20',
        'strike': 100, 'strategy': 'long_call',
        'captured_at': '2026-01-03T10:00:00+00:00',
        'quote': {'bid': 2.5, 'ask': 2.6, 'bid_exchange': 'CBOE', 'ask_exchange': 'CBOE'},
        'market_data_type': 1, 'outside_rth': False, 'quote_condition_available': True,
        'open_interest_freshness': 'fresh', 'label_status': 'unlabeled',
    }
    assert label_ranking_observation_pair(entry, exit_row) == {
        'status': 'not_labeled', 'reason': 'entry_quote_not_executable',
        'quality_reason': 'crossed_market',
    }


def test_ranking_quote_replay_requires_exchange_provenance():
    entry = {
        'analysis_id': 'e', 'ticker': 'AAPL', 'expiration': '2026-11-20',
        'strike': 100, 'strategy': 'long_call',
        'captured_at': '2026-01-01T10:00:00+00:00', 'market_data_type': 1,
        'outside_rth': False,
        'quote': {'bid': 1.8, 'ask': 2.0},
    }
    exit_row = {
        'analysis_id': 'x', 'ticker': 'AAPL', 'expiration': '2026-11-20',
        'strike': 100, 'strategy': 'long_call',
        'captured_at': '2026-01-02T10:00:00+00:00', 'market_data_type': 1,
        'outside_rth': False,
        'quote': {'bid': 2.4, 'ask': 2.6},
    }
    result = label_ranking_observation_pair(entry, exit_row)
    assert result['reason'] == 'entry_quote_not_executable'
    assert result['quality_reason'] == 'exchange_provenance_missing'


def test_ranking_quote_replay_requires_explicit_rth_status_and_valid_exchange_values():
    entry = {
        'analysis_id': 'e', 'ticker': 'AAPL', 'expiration': '2026-11-20',
        'strategy': 'long_call', 'captured_at': '2026-01-01T10:00:00+00:00',
        'market_data_type': 1,
        'quote': {'bid': 1.8, 'ask': 2.0,
                  'bid_exchange': 'CBOE', 'ask_exchange': 'CBOE'},
    }
    valid_exit = {
        'analysis_id': 'x', 'ticker': 'AAPL', 'expiration': '2026-11-20',
        'strategy': 'long_call', 'captured_at': '2026-01-02T10:00:00+00:00',
        'market_data_type': 1, 'outside_rth': False,
        'quote': {'bid': 2.4, 'ask': 2.6, 'bid_exchange': 'CBOE', 'ask_exchange': 'CBOE'},
    }
    result = label_ranking_observation_pair(entry, valid_exit)
    assert result['reason'] == 'entry_quote_not_executable'
    assert result['quality_reason'] == 'outside_rth_unverified'

    entry['outside_rth'] = False
    entry['quote']['bid_exchange'] = 'NaN'
    entry['quote']['ask_exchange'] = 'None'
    result = label_ranking_observation_pair(entry, valid_exit)
    assert result['reason'] == 'entry_quote_not_executable'
    assert result['quality_reason'] == 'exchange_provenance_missing'


def test_ranking_quote_replay_accepts_only_explicit_rth_false():
    entry = {
        'analysis_id': 'e', 'ticker': 'AAPL', 'expiration': '2026-11-20',
        'multiplier': 100,
        'strategy': 'long_call', 'captured_at': '2026-01-01T10:00:00+00:00',
        'outside_rth': False, 'market_data_type': 1,
        'quote_condition_available': True, 'open_interest_freshness': 'fresh',
        'quote': {'bid': 1.8, 'ask': 2.0, 'bid_exchange': 'CBOE', 'ask_exchange': 'CBOE'},
    }
    exit_row = {
        **entry, 'analysis_id': 'x', 'captured_at': '2026-01-02T10:00:00+00:00',
        'quote_condition_available': True, 'open_interest_freshness': 'fresh',
        'quote': {'bid': 2.4, 'ask': 2.6, 'bid_exchange': 'CBOE', 'ask_exchange': 'CBOE'},
    }
    assert label_ranking_observation_pair(entry, exit_row)['status'] == 'labeled'


def test_ranking_quote_replay_does_not_cross_strikes():
    entry = {
        'analysis_id': 'e', 'ticker': 'AAPL', 'expiration': '2026-11-20',
        'strike': 100, 'strategy': 'long_call',
        'captured_at': '2026-01-01T10:00:00+00:00',
        'quote': {'ask': 2.0}, 'label_status': 'unlabeled',
    }
    wrong_strike = {
        'analysis_id': 'wrong', 'ticker': 'AAPL', 'expiration': '2026-11-20',
        'strike': 105, 'strategy': 'long_call',
        'captured_at': '2026-01-02T10:00:00+00:00',
        'quote': {'bid': 4.0}, 'label_status': 'unlabeled',
    }
    right_strike = {
        'analysis_id': 'right', 'ticker': 'AAPL', 'expiration': '2026-11-20',
        'strike': 100, 'strategy': 'long_call',
        'captured_at': '2026-01-03T10:00:00+00:00',
        'quote': {'bid': 2.5}, 'label_status': 'unlabeled',
    }
    assert find_ranking_exit_observation(entry, [entry, wrong_strike, right_strike], minimum_elapsed_days=1) is right_strike


def test_ranking_quote_replay_prefers_broker_contract_identity_over_same_strike():
    entry = {
        'analysis_id': 'e', 'ticker': 'AAPL', 'expiration': '2026-11-20',
        'strike': 100, 'strategy': 'long_call',
        'contract_identity': {'conId': 101, 'right': 'C'},
        'captured_at': '2026-01-01T10:00:00+00:00',
        'quote': {'bid': 1.8, 'ask': 2.0}, 'label_status': 'unlabeled',
    }
    wrong_contract = {
        **entry, 'analysis_id': 'wrong', 'captured_at': '2026-01-02T10:00:00+00:00',
        'contract_identity': {'conId': 202, 'right': 'C'},
    }
    right_contract = {
        **entry, 'analysis_id': 'right', 'captured_at': '2026-01-03T10:00:00+00:00',
        'contract_identity': {'conId': 101, 'right': 'C'},
    }
    assert find_ranking_exit_observation(
        entry, [entry, wrong_contract, right_contract], minimum_elapsed_days=1,
    ) is right_contract


def test_ranking_observation_preserves_strike_for_replay_key():
    batch = collect_ranking_observations({
        'ranked': [{'ticker': 'AAPL', 'expiration': '2026-11-20', 'strike': 100,
                    'strategy': 'long_call'}],
    }, analysis_id_prefix='strike-run')
    assert batch['captured'][0]['strike'] == 100


def test_ranking_quote_replay_uses_short_premium_bid_to_ask_and_blocks_missing_quote():
    entry = {
        'analysis_id': 'e', 'ticker': 'AAPL', 'expiration': '2026-11-20',
        'multiplier': 100,
        'strategy': 'short_put', 'captured_at': '2026-01-01T10:00:00+00:00',
        'quote': {'bid': 3.0, 'ask': 3.2, 'bid_exchange': 'CBOE', 'ask_exchange': 'CBOE'},
        'market_data_type': 1, 'outside_rth': False, 'quote_condition_available': True,
        'open_interest_freshness': 'fresh', 'label_status': 'unlabeled',
    }
    exit_row = {'analysis_id': 'x', 'multiplier': 100, 'captured_at': '2026-01-02T10:00:00+00:00',
                'quote': {'bid': 1.8, 'ask': 2.0, 'bid_exchange': 'CBOE', 'ask_exchange': 'CBOE'},
                'market_data_type': 1, 'outside_rth': False,
                'quote_condition_available': True, 'open_interest_freshness': 'fresh'}
    result = label_ranking_observation_pair(entry, exit_row)
    assert result['status'] == 'labeled'
    assert result['snapshot']['outcome']['gross_pnl'] == pytest.approx(100.0)
    blocked = label_ranking_observation_pair(entry, {
        'captured_at': '2026-01-02T10:00:00+00:00',
        'market_data_type': 1,
        'quote': {'bid': 1.0, 'market_data_type': 1},
    })
    assert blocked['reason'] == 'exit_quote_not_executable'
    assert blocked['quality_reason'] == 'one_sided_or_missing_quote'


def test_ranking_quote_replay_requires_explicit_observation_horizon():
    entry = {
        'analysis_id': 'e', 'ticker': 'AAPL', 'expiration': '2026-11-20',
        'multiplier': 100,
        'strategy': 'long_call', 'captured_at': '2026-01-01T10:00:00+00:00',
        'quote': {'ask': 2.0, 'bid': 1.8, 'bid_exchange': 'CBOE', 'ask_exchange': 'CBOE'},
        'market_data_type': 1, 'outside_rth': False, 'quote_condition_available': True,
        'open_interest_freshness': 'fresh', 'label_status': 'unlabeled',
    }
    result = label_ranking_observation_pair(entry, {
        'analysis_id': 'x', 'multiplier': 100, 'captured_at': '2026-01-01T15:00:00+00:00',
        'quote': {'bid': 2.5, 'ask': 2.7, 'bid_exchange': 'CBOE', 'ask_exchange': 'CBOE'},
        'market_data_type': 1, 'outside_rth': False,
        'quote_condition_available': True, 'open_interest_freshness': 'fresh',
    })
    assert result['status'] == 'labeled'
    assert result['snapshot']['outcome']['holding_horizon_days'] == pytest.approx(5 / 24)
    missing_time = label_ranking_observation_pair(entry, {'quote': {'bid': 2.5}})
    assert missing_time == {'status': 'not_labeled', 'reason': 'missing_outcome_horizon'}


def test_ranking_collection_batch_labeling_is_copy_only_and_reports_skips():
    entry = {
        'analysis_id': 'e', 'ticker': 'AAPL', 'expiration': '2026-11-20',
        'multiplier': 100,
        'strategy': 'long_call', 'captured_at': '2026-01-01T10:00:00+00:00',
        'quote': {'ask': 2.0, 'bid': 1.8, 'bid_exchange': 'CBOE', 'ask_exchange': 'CBOE'},
        'market_data_type': 1, 'outside_rth': False, 'quote_condition_available': True,
        'open_interest_freshness': 'fresh', 'label_status': 'unlabeled',
    }
    exit_row = {
        'analysis_id': 'x', 'ticker': 'AAPL', 'expiration': '2026-11-20',
        'multiplier': 100,
        'strategy': 'long_call', 'captured_at': '2026-01-02T10:00:00+00:00',
        'quote': {'bid': 2.5, 'ask': 2.7, 'bid_exchange': 'CBOE', 'ask_exchange': 'CBOE'},
        'market_data_type': 1, 'outside_rth': False, 'quote_condition_available': True,
        'open_interest_freshness': 'fresh', 'label_status': 'unlabeled',
    }
    source = {'captured': [entry, exit_row], 'read_only': True}
    labeled = label_ranking_collection_batch(source, minimum_elapsed_days=1)
    assert labeled['labeling']['matched_count'] == 1
    assert labeled['labeling']['unlabeled_count'] == 1
    assert labeled['captured'][0]['label_status'] == 'labeled'
    assert source['captured'][0]['label_status'] == 'unlabeled'
    assert labeled['captured'][0]['outcome']['source_analysis_id'] == 'x'
    assert labeled['labeling']['status_summary'] == {
        'observation_count': 2,
        'status_counts': {'labeled': 1, 'not_labeled': 1},
        'reason_counts': {'no_matching_exit_observation': 1},
        'quality_reason_counts': {},
        'matched_pair_count': 1,
    }
