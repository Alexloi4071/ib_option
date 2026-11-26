from datetime import datetime
from calculation_layer.paper_rth_scheduler import collect_due_snapshots, collect_and_save_due_snapshots
from calculation_layer.paper_rth_scheduler import save_collection_batch, load_collection_batch, default_batch_path, merge_collection_batches

def test_scheduler_skips_outside_rth():
    result = collect_due_snapshots(tickers=['aapl'], now=datetime(2026, 1, 1, 8, 0), collector=lambda **kwargs: kwargs)
    assert result['status'] == 'skipped_outside_rth'
    assert result['captured'] == []

def test_scheduler_deduplicates_and_records_errors():
    def collector(**kwargs):
        if kwargs['ticker'] == 'BAD': raise RuntimeError('quote unavailable')
        return kwargs
    result = collect_due_snapshots(tickers=['aapl', 'AAPL', 'BAD'], now=datetime(2026, 1, 1, 10, 0), collector=collector)
    assert result['status'] == 'collected'
    assert len(result['captured']) == 1
    assert result['errors'][0]['ticker'] == 'BAD'

def test_scheduler_assigns_unique_analysis_ids_per_ticker():
    result = collect_due_snapshots(
        tickers=['AAPL', 'MSFT'],
        now=datetime(2026, 1, 1, 10, 0),
        collector=lambda **kwargs: kwargs,
    )
    ids = [item['analysis_id'] for item in result['captured']]
    assert len(ids) == 2
    assert len(set(ids)) == 2
    assert 'AAPL' in ids[0] and 'MSFT' in ids[1]

def test_collection_batch_round_trip(tmp_path):
    path = save_collection_batch({'status': 'collected', 'captured': []}, tmp_path / 'batch.json')
    assert load_collection_batch(path)['status'] == 'collected'

def test_collection_batch_normalizes_nonfinite_values_for_strict_json(tmp_path):
    path = save_collection_batch(
        {'nan': float('nan'), 'positive_inf': float('inf')},
        tmp_path / 'strict.json',
    )
    payload = load_collection_batch(path)
    assert payload == {'nan': None, 'positive_inf': None}

def test_default_batch_path_is_date_scoped(tmp_path):
    assert str(default_batch_path(tmp_path, when=datetime(2026, 1, 2))).endswith('paper_rth\\collection_20260102.json')

def test_collect_and_save_writes_daily_batch(tmp_path):
    result = collect_and_save_due_snapshots(tickers=['AAPL'], now=datetime(2026, 1, 2, 10), collector=lambda **kwargs: kwargs, output_root=tmp_path)
    assert result['status'] == 'collected'
    assert load_collection_batch(result['batch_path'])['captured'][0]['ticker'] == 'AAPL'

def test_merge_batches_deduplicates_ids_and_preserves_errors():
    first = {'captured': [{'analysis_id': 'a'}, {'analysis_id': 'b'}], 'errors': [{'ticker': 'X'}]}
    second = {'captured': [{'analysis_id': 'b'}, {'analysis_id': 'c'}], 'errors': [{'ticker': 'Y'}]}
    merged = merge_collection_batches([first, second])
    assert [item['analysis_id'] for item in merged['captured']] == ['a', 'b', 'c']
    assert merged['duplicate_analysis_ids'] == ['b']
    assert len(merged['errors']) == 2
