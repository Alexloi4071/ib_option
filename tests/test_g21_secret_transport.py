from __future__ import annotations

import json
import logging
from types import SimpleNamespace

import pytest
import requests

from data_layer.alpha_vantage_client import AlphaVantageClient
from data_layer.database_manager import DatabaseManager
from data_layer.data_logger import DataLogger
from data_layer.finviz_scraper import FinvizScraper
from data_layer.rapidapi_client import RapidAPIClient
from services.wolfram_service import WolframService
from utils.secret_sanitizer import sanitize_payload, sanitize_text


def test_secret_sanitizer_masks_query_header_bearer_and_nested_fields(monkeypatch):
    canary = 'CANARY-secret-9d2f'
    monkeypatch.setenv('WOLFRAM_APP_ID', canary)
    raw = (
        f'https://api.example/query?appid={canary}&x=1 '
        f'X-Alpha-Vantage-Key: {canary} Authorization: Bearer {canary}'
    )

    sanitized = sanitize_text(raw)
    payload = sanitize_payload({'api_key': canary, 'details': {'error': raw}})

    assert canary not in sanitized
    assert canary not in json.dumps(payload)
    assert 'appid=***' in sanitized
    assert payload['api_key'] == '***'


def test_secret_sanitizer_masks_unconfigured_json_credential_values():
    raw = '{"X-API-Key":"UNKNOWN-HEADER-CANARY","appid":"UNKNOWN-APP-CANARY"}'
    sanitized = sanitize_text(raw)

    assert 'UNKNOWN-HEADER-CANARY' not in sanitized
    assert 'UNKNOWN-APP-CANARY' not in sanitized


def test_wolfram_uses_https_and_query_appid_with_redacted_errors(monkeypatch, caplog):
    canary = 'WOLFRAM-CANARY-55'
    monkeypatch.setenv('WOLFRAM_APP_ID', canary)
    captured = {}

    class Response:
        status_code = 200
        text = '42'

    def request(url, **kwargs):
        captured.update(url=url, **kwargs)
        return Response()

    monkeypatch.setattr('services.wolfram_service.requests.get', request)
    result = WolframService().ask('6 * 7')

    assert result == '42'
    assert captured['url'].startswith('https://')
    assert captured['params']['appid'] == canary

    def fail_request(*_args, **_kwargs):
        raise RuntimeError(f'boom appid={canary}')

    monkeypatch.setattr('services.wolfram_service.requests.get', fail_request)
    with caplog.at_level(logging.ERROR, logger='services.wolfram_service'):
        assert WolframService().ask('6 * 7') == 'Error: Wolfram request failed.'
    assert canary not in caplog.text


def test_alpha_vantage_uses_https_and_query_apikey_without_mutating_params(monkeypatch, caplog):
    canary = 'ALPHA-CANARY-81'
    client = AlphaVantageClient.__new__(AlphaVantageClient)
    client.api_key = canary
    client._rate_limit = lambda: None
    params = {'function': 'GLOBAL_QUOTE', 'symbol': 'AAPL'}
    captured = {}

    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {'Global Quote': {}}

    def request(url, **kwargs):
        captured.update(url=url, **kwargs)
        return Response()

    monkeypatch.setattr('data_layer.alpha_vantage_client.requests.get', request)
    assert client._make_request(params) == {'Global Quote': {}}

    assert captured['url'].startswith('https://')
    assert captured['params']['apikey'] == canary
    assert 'apikey' not in params
    assert canary not in params.values()
    assert client._make_request({'function': 'GLOBAL_QUOTE', 'apikey': canary}) is None

    # Ensure error responses containing the key are redacted before logging.
    class ErrResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {'Error Message': f'invalid apikey={canary}'}

    monkeypatch.setattr('data_layer.alpha_vantage_client.requests.get', lambda *_a, **_kw: ErrResponse())
    with caplog.at_level(logging.ERROR, logger='data_layer.alpha_vantage_client'):
        assert client._make_request({'function': 'GLOBAL_QUOTE', 'symbol': 'AAPL'}) is None
    assert canary not in caplog.text


def test_rapidapi_host_is_allowlisted_and_key_stays_in_headers(monkeypatch):
    canary = 'RAPID-CANARY-29'
    with pytest.raises(ValueError, match='not allowlisted'):
        RapidAPIClient(canary, 'attacker.example')

    client = RapidAPIClient(canary, 'yahoo-finance127.p.rapidapi.com', request_delay=0)
    client._rate_limit_delay = lambda: None
    captured = {}

    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {'ok': True}

    def request(url, **kwargs):
        captured.update(url=url, **kwargs)
        return Response()

    monkeypatch.setattr('data_layer.rapidapi_client.requests.get', request)
    assert client._make_request('/v6/finance/options/AAPL', {'date': '2027-01-15'}) == {'ok': True}

    assert captured['url'].startswith('https://yahoo-finance127.p.rapidapi.com/')
    assert canary not in captured['url']
    assert captured['headers']['X-RapidAPI-Key'] == canary
    assert client._make_request('//attacker.example/path') is None
    assert client._make_request('/v6/finance/options/AAPL', {'api_key': canary}) is None


def test_supabase_requires_https_and_allowlists_persisted_payload(monkeypatch):
    assert DatabaseManager._valid_supabase_url('https://project.supabase.co') is True
    assert DatabaseManager._valid_supabase_url('http://project.supabase.co') is False
    assert DatabaseManager._valid_supabase_url('https://user:pass@project.supabase.co') is False

    manager = DatabaseManager.__new__(DatabaseManager)
    manager.is_configured = True
    manager.supabase_url = 'https://project.supabase.co'
    manager.supabase_key = 'SUPABASE-CANARY'
    manager.headers = {'apikey': manager.supabase_key, 'Authorization': f'Bearer {manager.supabase_key}'}
    captured = {}
    monkeypatch.setattr(
        'data_layer.database_manager.requests.post',
        lambda url, **kwargs: captured.update(url=url, **kwargs) or SimpleNamespace(
            raise_for_status=lambda: None
        ),
    )

    assert manager.insert_module_log(
        'r1', 'AAPL', '2026-12-17', 'module16', raw_data={
            'score': 75,
            'api_key': 'RAW-CANARY',
            'raw_chain': {'strike': 100, 'token': 'RAW-CANARY'},
        }
    ) is True

    assert captured['url'].startswith('https://')
    assert captured['json']['raw_data'] == {'score': 75}
    assert 'RAW-CANARY' not in json.dumps(captured['json'])
    assert manager.insert_module_log('r2', 'AAPL', '2026-12-17', 'module16', raw_data={'token': 'RAW-CANARY'})
    assert captured['json']['raw_data'] == {}


def test_database_error_response_is_redacted_before_logging(monkeypatch, caplog):
    canary = 'SUPABASE-ERROR-CANARY'
    manager = DatabaseManager.__new__(DatabaseManager)
    manager.is_configured = True
    manager.supabase_url = 'https://project.supabase.co'
    manager.supabase_key = canary
    manager.headers = {'apikey': canary, 'Authorization': f'Bearer {canary}'}
    response = SimpleNamespace(status_code=500, text=f'bad request api_key={canary}')
    error = requests.HTTPError('request failed')
    error.response = response
    monkeypatch.setattr('data_layer.database_manager.requests.post', lambda *_args, **_kwargs: (_ for _ in ()).throw(error))

    with caplog.at_level(logging.ERROR, logger='data_layer.database_manager'):
        assert manager.insert_module_log('r1', 'AAPL', '2026-12-17', 'module16') is False

    assert canary not in caplog.text


def test_data_logger_persists_only_allowlisted_sanitized_fields(tmp_path, monkeypatch):
    canary = 'DATALOG-CANARY-111'
    monkeypatch.setenv('RAPIDAPI_KEY', canary)
    data_logger = DataLogger(log_dir=str(tmp_path))
    data_logger.db = None
    data_logger.log_data_fetch(
        'AAPL', 'option_chain', 'success',
        details={
            'provider': 'IBKR', 'rows_received': 12,
            'raw_response': {'authorization': f'Bearer {canary}'},
            'warning_codes': [f'token={canary}'],
        },
    )
    data_logger.log_calculation(
        'AAPL', 'module22', 'success',
        result={'score': 80, 'api_key': canary, 'raw_payload': {'strike': 100}},
    )
    data_logger.log_api_failure(
        'RapidAPI', f'https://provider/?api_key={canary}',
        context={'provider': 'RapidAPI', 'raw_response': canary},
    )
    data_logger.log_error('ProviderError', f'Authorization: Bearer {canary}', {'token': canary})

    text = '\n'.join(path.read_text(encoding='utf-8') for path in tmp_path.glob('*.jsonl'))

    assert canary not in text
    entries = [json.loads(line) for path in tmp_path.glob('*.jsonl') for line in path.read_text(encoding='utf-8').splitlines()]
    fetch = next(item for item in entries if item.get('data_type') == 'option_chain')
    assert 'raw_response' not in fetch['details']
    calculation = next(item for item in entries if item.get('module') == 'module22')
    assert calculation['result'] == {'score': 80}


def test_finviz_elite_cookie_is_host_scoped():
    scraper = FinvizScraper(use_elite=True, elite_cookies={'session': 'COOKIE-CANARY'})

    cookie = next(item for item in scraper.session.cookies if item.name == 'session')
    assert cookie.domain == 'finviz.com'
    assert cookie.domain_specified is True
    scraper.session.close()
