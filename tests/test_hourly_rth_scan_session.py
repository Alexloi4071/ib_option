from datetime import date, datetime, timedelta
import json

from scripts import run_hourly_rth_scan_session as hourly_runner
from scripts.run_hourly_rth_scan_session import (
    EASTERN,
    build_quote_replay_command,
    build_scan_command,
    build_underlying_label_command,
    classify_rth,
    parse_scan_summary_paths,
    run_command,
)
from utils.options_calendar import next_standard_monthly_expiration


def test_classify_rth_open_and_closed_windows():
    assert classify_rth(datetime(2026, 7, 6, 9, 29, tzinfo=EASTERN)) == "before_open"
    assert classify_rth(datetime(2026, 7, 6, 9, 30, tzinfo=EASTERN)) == "open"
    assert classify_rth(datetime(2026, 7, 6, 16, 0, tzinfo=EASTERN)) == "after_close"
    assert classify_rth(datetime(2026, 7, 4, 10, 0, tzinfo=EASTERN)) == "closed"


def test_scan_command_passes_explicit_paper_session_inputs():
    command = build_scan_command(
        ["MSFT", "META", "QQQ"],
        "2026-07-31",
        "output/long_call_scans",
        ibkr_mode="paper",
        use_ibkr=True,
    )

    assert "scripts/run_long_call_scan.py" in command
    assert command[command.index("--tickers") + 1: command.index("--expiration")] == ["MSFT", "META", "QQQ"]
    assert command[command.index("--expiration") + 1] == "2026-07-31"
    assert "--paper" in command
    assert "--use-ibkr" in command


def test_next_standard_monthly_expiration_skips_current_expiry():
    assert next_standard_monthly_expiration(date(2026, 10, 19)) == "2026-11-20"
    assert next_standard_monthly_expiration(date(2026, 11, 20)) == "2026-12-18"


def test_next_standard_monthly_expiration_adjusts_to_prior_session_for_holiday():
    class HolidayCalendar:
        def valid_days(self, start_date, end_date):
            expiry = date.fromisoformat(end_date)
            return [expiry - timedelta(days=1)]

    assert next_standard_monthly_expiration(
        date(2026, 10, 19), market_calendar=HolidayCalendar()
    ) == "2026-11-19"


def test_hourly_session_uses_future_expiration_when_not_specified(monkeypatch, tmp_path):
    expected_expiration = next_standard_monthly_expiration(datetime.now(EASTERN).date())
    commands = []

    def fake_run_command(command, *, dry_run):
        commands.append(command)
        return {"returncode": 0, "stdout": "", "stderr": ""}

    monkeypatch.setattr(hourly_runner.sys, "argv", [
        "run_hourly_rth_scan_session.py", "--tickers", "AAPL", "--max-runs", "1",
        "--run-outside-rth", "--dry-run", "--no-post-close-validation",
        "--output-dir", str(tmp_path),
    ])
    monkeypatch.setattr(hourly_runner, "run_command", fake_run_command)

    assert hourly_runner.main() == 0
    assert commands[0][commands[0].index("--expiration") + 1] == expected_expiration
    session_path = next(tmp_path.glob("hourly_rth_session_*.json"))
    session = json.loads(session_path.read_text(encoding="utf-8"))
    assert session["expiration"] == expected_expiration
    assert session["ibkr_session_stated_by_user"] is None
    assert "IBKR session stated by user: unknown" in session_path.with_suffix(".md").read_text(encoding="utf-8")


def test_label_commands_are_dry_run_by_default():
    quote_replay = build_quote_replay_command("QQQ", "output", horizon_days=3, limit=20)
    underlying = build_underlying_label_command("QQQ", "output", horizon_days=3)

    assert "--auto-option-quote-replay" in quote_replay
    assert "--auto-underlying" in underlying
    assert "--apply" not in quote_replay
    assert "--apply" not in underlying


def test_parse_scan_summary_paths():
    parsed = parse_scan_summary_paths(
        "noise\njson=output/long_call_scans/long_call_scan_1.json\nmd=output/long_call_scans/long_call_scan_1.md\n"
    )

    assert parsed == {
        "json": "output/long_call_scans/long_call_scan_1.json",
        "markdown": "output/long_call_scans/long_call_scan_1.md",
    }


def test_run_command_decodes_child_output_as_utf8(monkeypatch, capsys):
    calls = []

    class Completed:
        returncode = 0
        stdout = "完成 ✓"
        stderr = "警告 ⚠"

    def fake_run(*args, **kwargs):
        calls.append((args, kwargs))
        return Completed()

    monkeypatch.setattr(hourly_runner.subprocess, "run", fake_run)

    result = run_command(["child.py"], dry_run=False)

    assert result == {"returncode": 0, "stdout": "完成 ✓", "stderr": "警告 ⚠"}
    assert calls[0][1]["encoding"] == "utf-8"
    assert calls[0][1]["errors"] == "replace"
    assert "完成 ✓" in capsys.readouterr().out
