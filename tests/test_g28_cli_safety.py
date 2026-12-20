import json
import subprocess
import sys
from pathlib import Path

import pytest

from output_layer import output_manager
from output_layer.option_snapshot_store import OptionSnapshotStore
from output_layer.output_manager import OutputPathManager
from scripts.backfill_option_flow_history import backfill_option_flow_history
from scripts import audit_saved_option_data, label_ranking_collection


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]


def test_atomic_text_write_keeps_backup_and_original_when_replace_fails(tmp_path, monkeypatch):
    target = tmp_path / "snapshot.json"
    original = b'{"state":"before"}\n'
    target.write_bytes(original)
    real_replace = output_manager.os.replace

    def fail_target_replace(source, destination):
        if Path(destination) == target:
            raise OSError("simulated replacement failure")
        return real_replace(source, destination)

    monkeypatch.setattr(output_manager.os, "replace", fail_target_replace)

    with pytest.raises(OSError, match="simulated replacement failure"):
        output_manager.write_text_atomic(target, '{"state":"after"}\n', backup_existing=True)

    assert target.read_bytes() == original
    assert Path(str(target) + ".bak").read_bytes() == original
    assert not list(tmp_path.glob("*.tmp"))


def test_option_flow_apply_backs_up_overwritten_observation_and_index(tmp_path):
    output_root = tmp_path / "output"
    store = OptionSnapshotStore(OutputPathManager(str(output_root)))
    timestamp = "20261217_120000"
    store.save_snapshot(
        "AAPL",
        timestamp,
        {
            "metadata": {"ticker": "AAPL", "generated_at": "2026-12-17T12:00:00+00:00"},
            "market_context": {"ticker": "AAPL", "expiration_date": "2027-01-29"},
            "contracts": [],
        },
    )
    flow_path = Path(store.flow_history_store.get_observation_path("AAPL", timestamp))
    flow_index_path = Path(store.flow_history_store.get_index_path("AAPL"))
    old_flow = b"previous observation\n"
    old_index = b"previous index\n"
    flow_path.write_bytes(old_flow)
    flow_index_path.write_bytes(old_index)

    result = backfill_option_flow_history(
        store=store,
        output_dir=str(output_root),
        ticker="AAPL",
        apply=True,
        overwrite=True,
        limit=1,
    )

    assert result["written"] == 1
    assert Path(str(flow_path) + ".bak").read_bytes() == old_flow
    assert Path(str(flow_index_path) + ".bak").read_bytes() == old_index


def test_label_ranking_refuses_input_overwrite_before_reading(tmp_path, monkeypatch, capsys):
    source = tmp_path / "collection.json"
    original = b'{"captured":[]}\n'
    source.write_bytes(original)
    monkeypatch.setattr(sys, "argv", [
        "label_ranking_collection.py", str(source), "--apply", "--output", str(source),
    ])

    with pytest.raises(SystemExit) as error:
        label_ranking_collection.main()

    assert error.value.code == 2
    assert "separate from the input" in capsys.readouterr().err
    assert source.read_bytes() == original


def test_saved_data_audit_refuses_output_equal_to_source_before_reading(tmp_path, monkeypatch, capsys):
    source = tmp_path / "snapshot.json"
    source.write_text("not JSON", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", [
        "audit_saved_option_data.py", str(source), "--output", str(source),
    ])

    with pytest.raises(SystemExit) as error:
        audit_saved_option_data.main()

    assert error.value.code == 2
    assert "paths must be separate" in capsys.readouterr().err
    assert source.read_text(encoding="utf-8") == "not JSON"


def test_saved_report_revalidation_refuses_generated_json_equal_to_source(tmp_path, monkeypatch, capsys):
    from scripts.revalidate_saved_report import main

    output_root = tmp_path / "output"
    source = output_root / "AAPL" / "json" / "report_AAPL_same.json"
    source.parent.mkdir(parents=True)
    original = json.dumps({"metadata": {"ticker": "AAPL"}, "raw_data": {}, "calculations": {}})
    source.write_text(original, encoding="utf-8")
    monkeypatch.setattr(sys, "argv", [
        "revalidate_saved_report.py", str(source), "--output-dir", str(output_root),
        "--ticker", "AAPL", "--timestamp", "same",
    ])

    with pytest.raises(SystemExit) as error:
        main()

    assert error.value.code == 2
    assert "separate from the source report" in capsys.readouterr().err
    assert source.read_text(encoding="utf-8") == original


@pytest.mark.parametrize(
    ("module_name", "entrypoint", "argv", "expected_message"),
    [
        (
            "scripts.audit_saved_rth_acceptance",
            "main",
            ["audit_saved_rth_acceptance.py", "same.json", "--output", "same.json"],
            "paths must be separate",
        ),
        (
            "scripts.compare_saved_rth_sessions",
            "main",
            ["compare_saved_rth_sessions.py", "same.json", "--ticker", "AAPL",
             "--expiration", "2027-01-15", "--baseline-date", "2026-12-01",
             "--followup-date", "2026-12-02", "--output", "same.json"],
            "separate from the source",
        ),
        (
            "scripts.probe_rth_option_quality",
            "parse_args",
            ["probe_rth_option_quality.py", "--ranking", "same.json", "--output", "same.json"],
            "separate from the ranking input",
        ),
        (
            "scripts.validate_price_forecasts",
            "main",
            ["validate_price_forecasts.py", "--sources", "same.json", "--history-json", "history.json",
             "--output", "same.json"],
            "separate from source evidence",
        ),
        (
            "scripts.audit_option_decision_docs",
            "main",
            ["audit_option_decision_docs.py", "--canonical-merged", "same.json", "--output", "same.json"],
            "separate from every source",
        ),
        (
            "scripts.run_cross_ticker_rank_scan",
            "parse_args",
            ["run_cross_ticker_rank_scan.py", "--tickers", "AAPL", "--paper",
             "--screening-json", "same.json", "--output", "same.json"],
            "paths must be separate",
        ),
    ],
)
def test_cli_output_source_collisions_exit_two(module_name, entrypoint, argv, expected_message, monkeypatch, capsys):
    module = __import__(module_name, fromlist=[entrypoint])
    monkeypatch.setattr(sys, "argv", argv)

    with pytest.raises(SystemExit) as error:
        getattr(module, entrypoint)()

    assert error.value.code == 2
    assert expected_message in capsys.readouterr().err


def test_live_scan_without_stated_mode_returns_two_without_connecting(monkeypatch):
    from scripts.run_long_call_scan import main

    monkeypatch.setattr(sys, "argv", ["run_long_call_scan.py", "--use-ibkr"])

    assert main() == 2


def test_cross_ticker_scan_requires_explicit_mode_unless_dry_run(monkeypatch, capsys):
    from scripts.run_cross_ticker_rank_scan import parse_args

    monkeypatch.setattr(sys, "argv", ["run_cross_ticker_rank_scan.py", "--tickers", "AAPL"])

    with pytest.raises(SystemExit) as error:
        parse_args()

    assert error.value.code == 2
    assert "stated --paper or --live" in capsys.readouterr().err


def test_rth_evidence_runner_without_mode_exits_two_before_writing_artifacts(tmp_path, monkeypatch, capsys):
    from scripts.run_rth_option_evidence_session import main

    output_dir = tmp_path / "session"
    monkeypatch.setattr(sys, "argv", [
        "run_rth_option_evidence_session.py", "--output-dir", str(output_dir),
    ])

    with pytest.raises(SystemExit) as error:
        main()

    assert error.value.code == 2
    assert "stated --paper or --live" in capsys.readouterr().err
    assert not list(output_dir.glob("rth_option_evidence_session_*.json"))


def test_cli_scanner_without_mode_exits_two_before_starting_scan():
    result = subprocess.run(
        [sys.executable, "run_cli_scanner.py"],
        cwd=REPOSITORY_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=20,
    )

    assert result.returncode == 2
    assert "no IBKR mode stated" in result.stderr


@pytest.mark.parametrize(
    ("module_name", "argv", "expected_message"),
    [
        (
            "scripts.run_hourly_rth_scan_session",
            ["run_hourly_rth_scan_session.py", "--paper", "--interval-minutes", "-1"],
            "finite and greater than zero",
        ),
        (
            "scripts.run_rth_option_evidence_session",
            ["run_rth_option_evidence_session.py", "--paper", "--limit", "0"],
            "greater than zero",
        ),
        (
            "scripts.probe_ibkr_fx_conversion",
            ["probe_ibkr_fx_conversion.py", "--paper", "--ibkr-port", "65536"],
            "between 1 and 65535",
        ),
        (
            "scripts.probe_rth_option_quality",
            ["probe_rth_option_quality.py", "--ranking", "input.json", "--output", "out.json",
             "--ibkr-port", "-1"],
            "between 1 and 65535",
        ),
        (
            "scripts.label_ranking_collection",
            ["label_ranking_collection.py", "input.json", "--minimum-elapsed-days", "-0.1"],
            "zero or greater",
        ),
    ],
)
def test_invalid_cli_numeric_ranges_exit_two(module_name, argv, expected_message, monkeypatch, capsys):
    module = __import__(module_name, fromlist=["parse_args"])
    monkeypatch.setattr(sys, "argv", argv)

    with pytest.raises(SystemExit) as error:
        module.parse_args()

    assert error.value.code == 2
    assert expected_message in capsys.readouterr().err


def test_scan_batch_files_are_relative_parameterized_and_have_no_stale_expiry():
    batch_paths = (
        REPOSITORY_ROOT / "快速開始.bat",
        REPOSITORY_ROOT / "scripts" / "run_3d_underlying_labels.bat",
        REPOSITORY_ROOT / "scripts" / "run_close_validation_report.bat",
        REPOSITORY_ROOT / "scripts" / "run_hourly_rth_scan_session.bat",
        REPOSITORY_ROOT / "scripts" / "run_long_call_scan_scheduled.bat",
        REPOSITORY_ROOT / "scripts" / "run_rth_option_evidence_session.bat",
    )

    for path in batch_paths:
        content = path.read_text(encoding="utf-8")
        assert "D:\\option_trading_system" not in content
        assert "%~dp0" in content
        assert ".venv3135" in content or path.name == "快速開始.bat"

    quick_start = (REPOSITORY_ROOT / "快速開始.bat").read_text(encoding="utf-8")
    assert 'main.py --ticker "%ticker%"' in quick_start
    assert not (REPOSITORY_ROOT / "fix_and_run.bat").exists()
    assert "*.bak" in (REPOSITORY_ROOT / ".gitignore").read_text(encoding="utf-8")

    scheduled = "\n".join(
        (REPOSITORY_ROOT / "scripts" / name).read_text(encoding="utf-8")
        for name in (
            "run_hourly_rth_scan_session.bat",
            "run_long_call_scan_scheduled.bat",
            "run_rth_option_evidence_session.bat",
        )
    )
    assert "--expiration 2026-" not in scheduled
    assert "--expiration 2026" not in scheduled


@pytest.mark.skipif(sys.platform != "win32", reason="Windows cmd.exe batch launcher")
def test_no_mode_operational_batch_exits_two_before_running_python():
    result = subprocess.run(
        ["cmd.exe", "/c", "scripts\\run_hourly_rth_scan_session.bat"],
        cwd=REPOSITORY_ROOT,
        capture_output=True,
        text=True,
        timeout=10,
    )

    assert result.returncode == 2
    assert "Pass --live or --paper" in result.stdout
