from pathlib import Path
from unittest.mock import MagicMock

import pytest

from controllers.analysis_controller import AnalysisController
from data_layer.database_manager import DatabaseManager
from services.ai_analysis_service import AIAnalysisService, get_ai_service


def test_h14_analysis_controller_no_fabricated_iv_or_rate():
    ctrl = object.__new__(AnalysisController)
    assert ctrl._run_module16(100.0, 100.0, "2027-07-16", "call", {}) is None


def test_h14_supabase_host_allowlist_and_no_redirects(monkeypatch):
    monkeypatch.delenv("SUPABASE_ALLOWED_HOSTS", raising=False)
    assert DatabaseManager._valid_supabase_url("https://abc123.supabase.co") is True
    assert DatabaseManager._valid_supabase_url("https://evil.example.com") is False

    monkeypatch.setenv("SUPABASE_URL", "https://abc123.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "dummy-key-value")
    db = DatabaseManager()
    assert db.is_configured is True

    captured = {}

    def fake_post(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        resp = MagicMock()
        resp.raise_for_status.return_value = None
        return resp

    monkeypatch.setattr("data_layer.database_manager.requests.post", fake_post)
    assert db._insert("module_run_log", {"ticker": "AAPL", "module_name": "m1", "status": "ok"}) is True
    assert captured["allow_redirects"] is False


def test_h14_ai_service_no_redirects_and_explicit_key():
    s1 = get_ai_service(api_key="key-one")
    s2 = get_ai_service(api_key="key-two")
    assert s1 is not s2
    assert s1.api_key == "key-one"
    assert s2.api_key == "key-two"
    with pytest.raises(ValueError):
        get_ai_service(api_key="")

    root = Path(__file__).resolve().parents[1]
    ai_src = (root / "services" / "ai_analysis_service.py").read_text(encoding="utf-8")
    assert "allow_redirects=False" in ai_src
    assert 'f"AI 分析生成失敗 (Async): {e}"' not in ai_src


def test_h14_yahoo_client_does_not_log_crumb_fragment():
    root = Path(__file__).resolve().parents[1]
    yf_src = (root / "data_layer" / "yahoo_finance_v2_client.py").read_text(encoding="utf-8")
    assert "crumb[:10]" not in yf_src
