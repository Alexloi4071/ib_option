import importlib
import json
import sys

import pytest
from fastapi.testclient import TestClient
from calculation_layer.manual_review_audit import attach_review_report, create_review_record, default_review_path, save_review_record


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setenv('OPTION_WEB_ENABLE', '1')
    sys.modules.pop('web_ui.web_app', None)
    mod = importlib.import_module('web_ui.web_app')
    try:
        yield mod.app
    finally:
        sys.modules.pop('web_ui.web_app', None)


def test_review_api_completes_pending_review_and_updates_persisted_report(tmp_path, monkeypatch, app):
    from config.settings import settings
    monkeypatch.setattr(settings, 'OUTPUT_DIR', str(tmp_path))
    path = default_review_path(tmp_path, 'AAPL', timestamp='20260926_120000')
    report_path = tmp_path / 'AAPL' / 'reports' / 'report.json'
    report_path.parent.mkdir(parents=True)
    report_path.write_text(json.dumps({
        'metadata': {}, 'calculations': {},
        'report_summary': {'final_trade_plan': {'action': 'Long Call', 'strike': 100, 'execution_ready': True}},
    }), encoding='utf-8')
    save_review_record(create_review_record({"strategy": "long_call"}), path)
    client = TestClient(app)
    listed = client.get('/api/reviews', params={'ticker': 'AAPL', 'status': 'pending_review'})
    assert listed.status_code == 200
    assert listed.json()['reviews'][0]['path'] == str(path)

    path = listed.json()['reviews'][0]['path']
    fetched = client.get("/api/review", params={"path": path})
    assert fetched.status_code == 200
    record = fetched.json()
    attach_review_report(path, report_path, ticker='AAPL', analysis_date='2026-09-26')
    submitted = client.post("/api/review", params={"path": path}, json={"decision": "modified", "reviewer": "analyst", "modifications": {"quantity": 2, "strike": 102}})
    assert submitted.status_code == 200
    assert submitted.json()["approved_terms"]["quantity"] == 2
    assert submitted.json()['report_update']['status'] == 'updated'
    refreshed = client.get('/api/review', params={'path': path})
    assert refreshed.json()['decision_history'][-1]['status'] == 'modified'
    saved_report = json.loads(report_path.read_text(encoding='utf-8'))
    assert saved_report['report_summary']['final_trade_plan']['strike'] == 102
    assert saved_report['report_summary']['final_trade_plan']['review_status'] == 'modified'


def test_review_api_rejects_final_decision_without_reviewer(tmp_path, monkeypatch, app):
    from config.settings import settings
    monkeypatch.setattr(settings, 'OUTPUT_DIR', str(tmp_path))
    path = default_review_path(tmp_path, 'AAPL', timestamp='20260926_120001')
    save_review_record(create_review_record({}), path)
    response = TestClient(app).post("/api/review", params={"path": str(path)}, json={"decision": "approved", "reviewer": "", "modifications": {}})
    assert response.status_code == 400


def test_review_api_lists_pending_records(tmp_path, monkeypatch, app):
    from config.settings import settings
    monkeypatch.setattr(settings, 'OUTPUT_DIR', str(tmp_path))
    path = default_review_path(tmp_path, 'MSFT', timestamp='20260101_010101')
    save_review_record(create_review_record({'strategy': 'short_put'}), path)
    response = TestClient(app).get('/api/reviews', params={'ticker': 'MSFT', 'status': 'pending_review'})
    assert response.status_code == 200
    assert len(response.json()['reviews']) == 1
    assert response.json()['reviews'][0]['ticker'] == 'MSFT'


def test_review_api_rejects_paths_outside_review_directories(tmp_path, monkeypatch, app):
    from config.settings import settings
    monkeypatch.setattr(settings, 'OUTPUT_DIR', str(tmp_path))
    arbitrary = tmp_path / 'private.json'
    arbitrary.write_text('{"secret": true}', encoding='utf-8')
    client = TestClient(app)
    assert client.get('/api/review', params={'path': str(arbitrary)}).status_code == 404
    assert client.post('/api/review', params={'path': str(arbitrary)}, json={
        'decision': 'rejected', 'reviewer': 'analyst', 'modifications': {},
    }).status_code == 400
