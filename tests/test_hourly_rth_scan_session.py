from datetime import datetime

from scripts.run_hourly_rth_scan_session import (
    EASTERN,
    build_quote_replay_command,
    build_scan_command,
    build_underlying_label_command,
    classify_rth,
    parse_scan_summary_paths,
)


def test_classify_rth_open_and_closed_windows():
    assert classify_rth(datetime(2026, 7, 6, 9, 29, tzinfo=EASTERN)) == "before_open"
    assert classify_rth(datetime(2026, 7, 6, 9, 30, tzinfo=EASTERN)) == "open"
    assert classify_rth(datetime(2026, 7, 6, 16, 0, tzinfo=EASTERN)) == "after_close"
    assert classify_rth(datetime(2026, 7, 4, 10, 0, tzinfo=EASTERN)) == "closed"


def test_scan_command_defaults_to_paper_ibkr_fixed_session_inputs():
    command = build_scan_command(
        ["MSFT", "META", "QQQ"],
        "2026-07-31",
        "output/long_call_scans",
        paper=True,
        use_ibkr=True,
    )

    assert "scripts/run_long_call_scan.py" in command
    assert command[command.index("--tickers") + 1: command.index("--expiration")] == ["MSFT", "META", "QQQ"]
    assert command[command.index("--expiration") + 1] == "2026-07-31"
    assert "--paper" in command
    assert "--use-ibkr" in command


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
