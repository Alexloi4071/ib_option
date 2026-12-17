import json
import sys
from pathlib import Path

from scripts.label_ranking_collection import main


def test_label_ranking_collection_cli_defaults_to_preview(tmp_path, monkeypatch, capsys):
    source = tmp_path / "batch.json"
    source.write_text(json.dumps({"captured": []}), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["label_ranking_collection.py", str(source)])
    assert main() == 0
    output = capsys.readouterr().out
    assert "dry_run=true" in output
    assert not (tmp_path / "labeled.json").exists()


def test_label_ranking_collection_cli_requires_output_for_apply(tmp_path, monkeypatch, capsys):
    source = tmp_path / "batch.json"
    source.write_text(json.dumps({"captured": []}), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["label_ranking_collection.py", str(source), "--apply"])
    try:
        main()
    except SystemExit as exc:
        assert exc.code == 2
        assert "--output is required" in capsys.readouterr().err
    else:
        raise AssertionError("expected missing output failure")


def test_label_ranking_collection_cli_defaults_to_one_day_horizon(tmp_path, monkeypatch, capsys):
    source = tmp_path / "batch.json"
    source.write_text(json.dumps({"captured": [
        {
            "analysis_id": "entry", "ticker": "AAPL", "expiration": "2026-11-20",
            "strike": 100, "strategy": "long_call", "captured_at": "2026-01-01T10:00:00+00:00",
            "quote": {"bid": 1.9, "ask": 2.0, "bid_exchange": "CBOE", "ask_exchange": "CBOE",
                       "quote_condition_available": True, "open_interest_freshness": "fresh"},
            "market_data_type": 1, "outside_rth": False,
            "ranking_eligibility": "review_candidate", "execution_blocked": False,
            "label_status": "unlabeled",
        },
        {
            "analysis_id": "exit", "ticker": "AAPL", "expiration": "2026-11-20",
            "strike": 100, "strategy": "long_call", "captured_at": "2026-01-01T15:00:00+00:00",
            "quote": {"bid": 2.5, "ask": 2.6, "bid_exchange": "CBOE", "ask_exchange": "CBOE",
                       "quote_condition_available": True, "open_interest_freshness": "fresh"},
            "market_data_type": 1, "outside_rth": False,
            "ranking_eligibility": "review_candidate", "execution_blocked": False,
            "label_status": "unlabeled",
        },
    ]}), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["label_ranking_collection.py", str(source)])
    assert main() == 0
    assert '"minimum_elapsed_days": 1.0' in capsys.readouterr().out


def test_label_ranking_collection_cli_allows_explicit_short_horizon(tmp_path, monkeypatch, capsys):
    source = tmp_path / "batch.json"
    source.write_text(json.dumps({"captured": [
        {
            "analysis_id": "entry", "ticker": "AAPL", "expiration": "2026-11-20",
            "strike": 100, "strategy": "long_call", "captured_at": "2026-01-01T10:00:00+00:00",
            "quote": {"bid": 1.9, "ask": 2.0, "bid_exchange": "CBOE", "ask_exchange": "CBOE",
                       "quote_condition_available": True, "open_interest_freshness": "fresh"},
            "market_data_type": 1, "outside_rth": False,
            "ranking_eligibility": "review_candidate", "execution_blocked": False,
            "label_status": "unlabeled",
        },
        {
            "analysis_id": "exit", "ticker": "AAPL", "expiration": "2026-11-20",
            "strike": 100, "strategy": "long_call", "captured_at": "2026-01-01T15:00:00+00:00",
            "quote": {"bid": 2.5, "ask": 2.6, "bid_exchange": "CBOE", "ask_exchange": "CBOE",
                       "quote_condition_available": True, "open_interest_freshness": "fresh"},
            "market_data_type": 1, "outside_rth": False,
            "ranking_eligibility": "review_candidate", "execution_blocked": False,
            "label_status": "unlabeled",
        },
    ]}), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["label_ranking_collection.py", str(source), "--minimum-elapsed-days", "0"])
    assert main() == 0
    output = capsys.readouterr().out
    assert '"matched_count": 1' in output


def test_label_ranking_collection_cli_writes_full_statuses_separately(tmp_path, monkeypatch, capsys):
    source = tmp_path / "batch.json"
    status_output = tmp_path / "statuses.json"
    source.write_text(json.dumps({"captured": []}), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", [
        "label_ranking_collection.py", str(source), "--status-output", str(status_output),
    ])
    assert main() == 0
    output = capsys.readouterr().out
    assert "status_output=" in output
    assert '"statuses": [' not in output
    assert json.loads(status_output.read_text(encoding="utf-8")) == []


def test_label_ranking_apply_backs_up_existing_destination(tmp_path, monkeypatch, capsys):
    source = tmp_path / "batch.json"
    output = tmp_path / "labeled.json"
    source.write_text(json.dumps({"captured": []}), encoding="utf-8")
    original_output = b"previous output\n"
    output.write_bytes(original_output)
    monkeypatch.setattr(sys, "argv", [
        "label_ranking_collection.py", str(source), "--apply", "--output", str(output),
    ])

    assert main() == 0

    assert Path(str(output) + ".bak").read_bytes() == original_output
    assert json.loads(output.read_text(encoding="utf-8"))["captured"] == []
    assert "dry_run=false" in capsys.readouterr().out
