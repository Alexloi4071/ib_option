"""G-05 immutable IBKR session and mode isolation checks."""

from __future__ import annotations

import argparse
import sys

import pytest

from data_layer.ibkr_client import (
    IBKRClient,
    validate_ibkr_client_session,
    validate_ibkr_session_target,
)


def test_session_target_rejects_port_from_the_other_mode(monkeypatch):
    monkeypatch.delenv("IBKR_PORT_PAPER", raising=False)
    monkeypatch.delenv("IBKR_PORT_LIVE", raising=False)
    with pytest.raises(ValueError, match="contradicts stated paper"):
        validate_ibkr_session_target("paper", host="127.0.0.1", port=4001)


def test_session_target_rejects_unknown_port_before_client_creation(monkeypatch):
    monkeypatch.delenv("IBKR_PORT_PAPER", raising=False)
    with pytest.raises(ValueError, match="unknown for stated paper"):
        validate_ibkr_session_target("paper", host="127.0.0.1", port=4999)


def test_shared_client_validation_rejects_mode_host_port_and_client_id_mismatch():
    client = object.__new__(IBKRClient)
    client.mode = "live"
    client.host = "127.0.0.2"
    client.port = 4001
    client.client_id = 12
    client.read_only = True
    with pytest.raises(ValueError, match="session mismatch"):
        validate_ibkr_client_session(
            client,
            stated_mode="paper",
            expected_host="127.0.0.1",
            expected_port=4002,
            expected_client_id=13,
        )


def test_long_call_no_ibkr_is_an_explicit_offline_path(monkeypatch):
    import scripts.run_long_call_scan as runner

    monkeypatch.setattr(sys, "argv", [
        "run_long_call_scan.py", "--tickers", "AAPL", "--no-ibkr", "--dry-run",
    ])
    args = runner.parse_args()
    assert args.use_ibkr is False
    assert args.ibkr_mode is None


def test_hourly_scan_no_ibkr_passes_a_disable_flag():
    from scripts.run_hourly_rth_scan_session import build_scan_command

    command = build_scan_command(
        ["AAPL"], "2027-01-15", "output/scans", ibkr_mode=None, use_ibkr=False,
    )
    assert "--no-ibkr" in command
    assert "--use-ibkr" not in command


def test_scanner_without_mode_fails_before_connecting(monkeypatch):
    from scanner_service import ScannerService

    service = ScannerService()
    assert service.ibkr_mode is None
    calls = []
    service.ib.connectAsync = lambda *args, **kwargs: calls.append((args, kwargs))

    import asyncio
    assert asyncio.run(service.connect()) is False
    assert calls == []


def test_evidence_session_namespaces_explicit_paper_artifacts(tmp_path):
    from scripts.run_rth_option_evidence_session import run

    result = run(argparse.Namespace(
        tickers=["AAPL"], expiration=["2027-01-15"], limit=1,
        output_dir=str(tmp_path / "sessions"),
        ranking_output_dir=str(tmp_path / "rankings"),
        collection_output_dir=str(tmp_path / "collections"),
        child_timeout=1.0, dry_run=True, live=False, ibkr_mode="paper",
        user_report_dir=None,
    ))
    command = result["events"][0]["command"]
    ranking_path = command[command.index("--output") + 1]
    collection_path = command[command.index("--collection-batch-output") + 1]
    assert "rankings\\paper\\" in ranking_path or "rankings/paper/" in ranking_path
    assert "collections\\paper\\" in collection_path or "collections/paper/" in collection_path


def test_h03_opposite_mode_port_refused_even_with_env_override(monkeypatch):
    monkeypatch.setenv("IBKR_PORT_PAPER", "4001")
    monkeypatch.setenv("IBKR_PORT_LIVE", "4002")
    with pytest.raises(ValueError, match="contradicts stated paper"):
        validate_ibkr_session_target("paper", host="127.0.0.1", port=4001)
    with pytest.raises(ValueError, match="contradicts stated live"):
        validate_ibkr_session_target("live", host="127.0.0.1", port=4002)
    with pytest.raises(ValueError, match="contradicts stated paper"):
        IBKRClient(host="127.0.0.1", port=4001, mode="paper", client_id=12)
    with pytest.raises(ValueError, match="contradicts stated live"):
        IBKRClient(host="127.0.0.1", port=4002, mode="live", client_id=12)


def test_h03_live_evidence_session_never_writes_into_paper_dir(tmp_path):
    from scripts.run_rth_option_evidence_session import run

    result = run(argparse.Namespace(
        tickers=["AAPL"], expiration=["2027-01-15"], limit=1,
        output_dir=str(tmp_path / "sessions"),
        ranking_output_dir=str(tmp_path / "rankings"),
        collection_output_dir=str(tmp_path / "paper_rth"),
        child_timeout=1.0, dry_run=True, live=True, ibkr_mode="live",
        user_report_dir=None,
    ))
    command = result["events"][0]["command"]
    collection_path = command[command.index("--collection-batch-output") + 1]
    assert "paper_rth" not in collection_path
    assert "live_rth" in collection_path
    assert "paper" not in result["artifacts"]["merged_collection"]
    assert "live" in result["artifacts"]["merged_collection"]

