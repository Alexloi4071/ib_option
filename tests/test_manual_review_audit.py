import json

from calculation_layer.manual_review_audit import (
    create_review_record, save_review_record, load_review_record,
    default_review_path, decide_review_record, attach_review_report,
    list_review_records,
)

def test_review_record_preserves_original_and_terms():
    source = {"strategy": "long_call", "premium": 2.5}
    record = create_review_record(source, reviewer="analyst", modifications={"quantity": 2, "stop": 1.2})
    source["premium"] = 9
    assert record["status"] == "pending_review"
    assert record["original_recommendation"]["premium"] == 2.5
    assert record["approved_terms"]["quantity"] == 2

def test_final_decision_requires_reviewer():
    import pytest
    with pytest.raises(ValueError):
        create_review_record({}, decision="approved")

def test_review_record_round_trips_without_mutation(tmp_path):
    record = create_review_record({'strategy': 'long_call'}, reviewer=None)
    path = save_review_record(record, tmp_path / 'review.json')
    loaded = load_review_record(path)
    assert loaded['original_recommendation']['strategy'] == 'long_call'
    assert loaded['status'] == 'pending_review'

def test_decide_review_record_preserves_original(tmp_path):
    path = tmp_path / 'review.json'
    save_review_record(create_review_record({'strategy': 'long_call'}), path)
    updated = decide_review_record(path, decision='modified', reviewer='analyst', modifications={'quantity': 2})
    assert updated['status'] == 'modified'
    assert updated['original_recommendation']['strategy'] == 'long_call'
    assert load_review_record(path)['approved_terms']['quantity'] == 2
    history = load_review_record(path)['decision_history']
    assert [item['status'] for item in history] == ['pending_review', 'modified']


def test_review_decision_updates_linked_saved_report(tmp_path):
    review_path = tmp_path / 'review.json'
    report_path = tmp_path / 'report.json'
    save_review_record(create_review_record({'strategy': 'long_call'}), review_path)
    report_path.write_text(json.dumps({
        'metadata': {'review_reference': {'status': 'pending_review', 'path': str(review_path)}},
        'calculations': {'review_reference': {'status': 'pending_review', 'path': str(review_path)}},
        'report_summary': {'final_trade_plan': {'action': 'Long Call', 'execution_ready': True, 'strike': 100}},
    }), encoding='utf-8')
    original_report = report_path.read_bytes()
    attach_review_report(review_path, report_path, ticker='AAPL', analysis_date='2026-09-26')
    updated = decide_review_record(review_path, decision='modified', reviewer='analyst', modifications={'strike': 102})
    assert updated['report_update']['status'] == 'updated'
    report = json.loads(report_path.read_text(encoding='utf-8'))
    plan = report['report_summary']['final_trade_plan']
    assert plan['review_status'] == 'modified'
    assert plan['strike'] == 102
    assert report['metadata']['review_reference']['record']['reviewer'] == 'analyst'
    assert report_path.with_suffix(report_path.suffix + '.bak').read_bytes() == original_report

def test_default_review_path_is_ticker_scoped(tmp_path):
    assert str(default_review_path(tmp_path, 'aapl', timestamp='20260101_010101')).endswith('AAPL\\reviews\\review_AAPL_20260101_010101.json')


def test_list_review_records_filters_to_review_folders_and_status(tmp_path):
    pending = default_review_path(tmp_path, 'aapl', timestamp='20260101_010101')
    approved = default_review_path(tmp_path, 'aapl', timestamp='20260101_010102')
    save_review_record(create_review_record({'strategy': 'long_call'}), pending)
    save_review_record(create_review_record({'strategy': 'long_put'}, decision='approved', reviewer='analyst'), approved)
    (tmp_path / 'AAPL' / 'not_a_review.json').write_text('{}', encoding='utf-8')
    rows = list_review_records(tmp_path, ticker='AAPL', status='pending_review')
    assert len(rows) == 1
    assert rows[0]['status'] == 'pending_review'
    assert rows[0]['ticker'] == 'AAPL'
