import json
import sys
from pathlib import Path

import pytest

from output_layer.option_decision_report import (
    build_ibkr_session_metadata,
    render_option_decision_report,
)
from scripts.run_cross_ticker_rank_scan import render_markdown


def test_settings_validation_warns_when_ibkr_is_disabled(monkeypatch, capsys):
    from config.settings import Settings

    monkeypatch.setattr(Settings, "IBKR_ENABLED", False)

    assert Settings.validate(verbose=True) is True
    assert "IBKR_ENABLED=False" in capsys.readouterr().out


def test_live_session_metadata_records_read_only_market_data_context():
    result = {
        "mode": "live",
        "ibkr_session_stated_by_user": "live",
        "ibkr_enabled": True,
        "ibkr_context": {
            "host": "127.0.0.1",
            "port": 4001,
            "client_id": 1400,
            "read_only": True,
            "connection": "connected",
            "market_data": {"code": 1, "data_type": "Live", "is_rth": True},
            "underlying_price_observed_at": {
                "NVDA": "2026-11-30T14:35:01+00:00",
            },
        },
    }

    session = build_ibkr_session_metadata(result)
    text = render_option_decision_report(result, ticker="NVDA")
    markdown = render_markdown(result)

    assert session["ibkr_enabled"] is True
    assert session["ibkr_connected"] is True
    assert session["ibkr_mode"] == "live"
    assert session["ibkr_session_stated_by_user"] == "live"
    assert session["ibkr_session_source"] == "user_stated"
    assert session["session_mismatch"] is False
    assert session["ibkr_port"] == 4001
    assert session["client_id"] == 1400
    assert session["market_data_type"] == 1
    assert session["market_data_type_label"] == "Live"
    assert session["market_data_type_source"] == "live_session"
    assert session["opra_subscribed"] == "unknown_verify_in_client_portal"
    assert session["observed_at_et"] == "2026-11-30T09:35:01-05:00"
    assert session["observed_at_local"] == "2026-11-30T22:35:01+08:00"
    assert session["provider_timestamp"] == "not_provided_by_ibkr_api"
    assert "IBKR 工作階段：啟用=是；連線=是；模式=Live；連接埠=4001；Client ID=1400" in text
    assert "OPRA=未知，請於 Client Portal 核實" in text
    assert "市場資料類型=1（Live）" in markdown


def test_failed_connection_cannot_be_reported_as_enabled_or_connected():
    session = build_ibkr_session_metadata({
        "mode": "live",
        "ibkr_enabled": True,
        "ibkr_context": {
            "host": "127.0.0.1",
            "port": 4001,
            "read_only": True,
            "connection": "failed",
            "market_data": {"code": 1, "data_type": "Live"},
        },
    })

    assert session["ibkr_enabled"] is False
    assert session["ibkr_connected"] is False
    assert session["market_data_type"] is None


def test_stated_paper_with_live_gateway_port_records_mismatch():
    result = {
        "ibkr_session_stated_by_user": "paper",
        "ibkr_enabled": True,
        "ibkr_context": {
            "host": "127.0.0.1",
            "port": 4001,
            "client_id": 1401,
            "connection": "connected",
            "market_data": {"code": 1, "data_type": "Live"},
        },
    }
    session = build_ibkr_session_metadata(result)

    assert session["ibkr_mode"] == "paper"
    assert session["ibkr_session_stated_by_user"] == "paper"
    assert session["session_mismatch"] is True
    assert session["session_verification_status"] == "UNVERIFIED"
    assert "UNVERIFIED" in render_markdown(result)
    assert "UNVERIFIED" in render_option_decision_report(result, ticker="NVDA")


def test_stated_paper_with_custom_gateway_port_records_unknown_mismatch():
    result = {
        "ibkr_session_stated_by_user": "paper",
        "ibkr_enabled": True,
        "ibkr_context": {
            "host": "127.0.0.1",
            "port": 4005,
            "client_id": 1404,
            "connection": "connected",
            "market_data": {"code": 1, "data_type": "Live"},
        },
    }

    session = build_ibkr_session_metadata(result)

    assert session["session_mismatch"] == "unknown (custom port)"
    assert "session_mismatch: unknown (custom port)" in render_option_decision_report(
        result, ticker="NVDA"
    )


def test_missing_stated_mode_is_unknown_even_when_port_is_live():
    session = build_ibkr_session_metadata({
        "mode": "live",
        "ibkr_enabled": True,
        "ibkr_context": {
            "host": "127.0.0.1",
            "port": 4001,
            "client_id": 1402,
            "connection": "connected",
        },
    })

    assert session["ibkr_mode"] == "unknown"
    assert session["ibkr_session_stated_by_user"] is None
    assert session["ibkr_session_source"] == "inferred_from_port"
    assert session["session_mismatch"] == "unknown (mode not stated)"


def test_disabled_ibkr_is_an_explicit_no_trade_reason_in_reports():
    result = {"ibkr_enabled": False, "mode": "off", "read_only": True}

    text = render_option_decision_report(result, ticker="NVDA")
    markdown = render_markdown(result)

    required = "IBKR 已停用，因此本次無法取得期權鏈；這是系統設定狀態，並非市場數據訂閱問題。"
    assert required in text
    assert "決策狀態：NO_TRADE；原因：ibkr_disabled。" in text
    assert required in markdown
    assert "原因：ibkr_disabled" in markdown


@pytest.mark.parametrize("quote_available", [True, False])
def test_paper_runner_uses_actual_connection_in_published_reports(monkeypatch, tmp_path, quote_available):
    from scripts import run_cross_ticker_rank_scan as runner

    class PaperClient:
        def __init__(self, *, mode, host, port, client_id):
            assert mode == "paper"
            assert port == 4006
            self.host, self.port, self.client_id = host, port, client_id

        def connect(self, timeout):
            return True

        def get_stock_price_snapshot(self, ticker):
            return {
                "price": 130.0,
                "source": "ibkr_stock_last",
                "quote_usable_for_execution": quote_available,
            }

        def get_market_data_type(self):
            return {"code": 1, "data_type": "Live", "is_rth": True}

        def disconnect(self):
            pass

    class Scanner:
        def run_cross_ticker_rank_scan(self, *_args, **_kwargs):
            assert quote_available
            return {"ranked": [], "candidate_count": 0, "read_only": True}

    output = tmp_path / "ranking.json"
    monkeypatch.setenv("IBKR_PORT_PAPER", "4006")
    monkeypatch.setenv("IBKR_PORT_LIVE", "4005")
    monkeypatch.setattr(runner, "IBKRClient", PaperClient)
    monkeypatch.setattr(runner, "DataFetcher", lambda **_kwargs: object())
    monkeypatch.setattr(runner, "ScannerService", Scanner)
    monkeypatch.setattr(sys, "argv", [
        "run_cross_ticker_rank_scan.py", "--paper", "--tickers", "NVDA",
        "--expiration", "2027-01-15", "--output", str(output),
    ])

    assert runner.main() == (0 if quote_available else 2)
    payload = json.loads(output.read_text(encoding="utf-8"))
    session = payload["metadata"]["ibkr_session"]
    assert payload["ibkr_session_stated_by_user"] == "paper"
    assert payload["read_only"] is True
    assert session["ibkr_mode"] == "paper"
    assert session["ibkr_session_source"] == "user_stated"
    assert session["ibkr_enabled"] is True
    assert session["ibkr_connected"] is True
    assert session["ibkr_port"] == 4006
    assert session["market_data_type"] == 1
    assert session["session_mismatch"] is False
    for report in (output.with_suffix(".md"), Path(payload["user_report"])):
        text = report.read_text(encoding="utf-8-sig")
        assert "用戶聲明工作階段：paper" in text
        assert "ibkr_disabled" not in text


def test_saved_revaluation_reports_offline_even_with_original_session_evidence():
    result = {
        "ibkr_enabled": True,
        "ibkr_session_stated_by_user": "paper",
        "ibkr_context": {
            "mode": "paper",
            "port": 4002,
            "connection": "connected",
            "market_data": {"code": 1, "data_type": "Live", "is_rth": True},
        },
        "revaluation_context": {"ibkr_connection_attempted": False},
    }
    session = build_ibkr_session_metadata(result)
    assert session["ibkr_mode"] == "unknown"
    assert session["ibkr_connected"] is False
    assert session["market_data_type"] is None
    assert session["ibkr_port"] is None
    markdown = render_markdown(result)
    text = render_option_decision_report(result, ticker="NVDA")
    assert "原快照的市場資料：即時" in markdown
    assert "保存行情重新計算" in text
    assert "ibkr_disabled" not in markdown
    assert "ibkr_disabled" not in text
