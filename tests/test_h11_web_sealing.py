import importlib
import sys
from pathlib import Path

import pytest


def test_h11_web_modules_blocked_at_import(monkeypatch):
    monkeypatch.delenv("OPTION_WEB_ENABLE", raising=False)
    for mod_name in ("web_layer.app", "web_ui.web_app"):
        sys.modules.pop(mod_name, None)
        with pytest.raises(RuntimeError, match="OPTION_WEB_ENABLE"):
            importlib.import_module(mod_name)


def test_h11_legacy_frontend_has_no_mock_demo_hooks():
    root = Path(__file__).resolve().parents[1]
    js_text = (root / "web_layer" / "static" / "js" / "main.js").read_text(encoding="utf-8")
    html_text = (root / "web_layer" / "templates" / "index.html").read_text(encoding="utf-8")
    assert "/api/analyze?mock=true" not in js_text
    assert "'MOCK'" not in js_text
    assert "'DEMO'" not in js_text
    assert "value='MOCK'" not in html_text
