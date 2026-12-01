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
        "ibkr_enabled": True,
        "ibkr_context": {
            "host": "127.0.0.1",
            "port": 4001,
            "client_id": 1400,
            "connection": "connected",
            "read_only": True,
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


@pytest.mark.parametrize("configured", [None, True])
def test_failed_connection_remains_disconnected_after_serializing_session(configured):
    result = {
        "mode": "live", "status": "blocked", "candidate_count": 0,
        "ibkr_enabled": configured,
        "ibkr_context": {
            "connection": "failed", "read_only": True,
            "market_data": {"code": 1},
        },
        "ibkr_session": {"ibkr_enabled": True, "ibkr_connected": True},
        "fetch_errors": [{"key": "ibkr_connection", "error": "IBKR connection failed"}],
    }
    session = build_ibkr_session_metadata(result)
    assert session["connection"] == "failed"
    assert session["ibkr_enabled"] is None
    assert session["ibkr_connected"] is False
    assert session["market_data_type"] is None
    assert session["market_data_type_source"] == "unavailable"

    result["metadata"] = {"ibkr_session": session}
    assert build_ibkr_session_metadata(result) == session
    text = render_option_decision_report(result, ticker="NVDA")
    markdown = render_markdown(result)
    assert "IBKR 連線失敗" in text
    assert "決策狀態：NO_TRADE；原因：ibkr_connection_failed。" in text
    assert "IBKR connection failed" in markdown
    assert "ibkr_disabled" not in text
    assert "ibkr_disabled" not in markdown


@pytest.mark.parametrize(("enabled", "connection"), [(None, None), (True, None), (None, "connected")])
def test_session_requires_both_enabled_and_connection_evidence(enabled, connection):
    session = build_ibkr_session_metadata({
        "mode": "live",
        "ibkr_enabled": enabled,
        "ibkr_context": {"connection": connection, "market_data": {"code": 1}, "read_only": True},
    })
    assert session["ibkr_enabled"] is None
    assert session["ibkr_connected"] is None
    assert session["market_data_type"] is None


def test_disabled_ibkr_is_an_explicit_no_trade_reason_in_reports():
    result = {"ibkr_enabled": False, "mode": "off", "read_only": True}

    text = render_option_decision_report(result, ticker="NVDA")
    markdown = render_markdown(result)

    required = "IBKR 已停用，因此本次無法取得期權鏈；這是系統設定狀態，並非市場數據訂閱問題。"
    assert required in text
    assert "決策狀態：NO_TRADE；原因：ibkr_disabled。" in text
    assert required in markdown
    assert "原因：ibkr_disabled" in markdown
