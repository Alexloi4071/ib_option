import csv
import json

from output_layer.option_snapshot_store import OptionSnapshotStore
from output_layer.output_manager import OutputPathManager
from scripts.label_recommendation_outcomes import main as label_main


def _snapshot_payload():
    return {
        "metadata": {
            "ticker": "AAPL",
            "generated_at": "2026-04-19T10:00:00",
            "report_timestamp": "20260419_100000",
            "snapshot_version": 1,
        },
        "market_context": {
            "ticker": "AAPL",
            "expiration_date": "2026-06-18",
            "current_price": 100.0,
        },
        "feature_record": {
            "schema_version": "recommendation_feature_v1",
            "ticker": "AAPL",
            "analysis_timestamp": "2026-04-19T10:00:00",
            "selected_strategy": "Long Call",
            "selected_expiry": "2026-06-18",
            "selected_strike": 100.0,
            "underlying_price": 100.0,
            "features": {
                "final_recommendation": {
                    "strategy": "Long Call",
                    "confidence": "High",
                }
            },
            "outcome": {
                "status": "unlabeled",
                "strategy_suitable": None,
            },
        },
    }


def _snapshot_payload_with_strategy(strategy):
    payload = _snapshot_payload()
    payload["feature_record"]["selected_strategy"] = strategy
    payload["feature_record"]["features"]["final_recommendation"]["strategy"] = strategy
    payload["feature_record"]["features"]["final_recommendation"]["confidence"] = "Low"
    return payload


def _write_csv(path, snapshot_path):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "snapshot_path",
                "entry_price",
                "exit_price",
                "strategy_suitable",
                "direction_correct",
                "label_method",
                "label_confidence",
                "horizon_trading_days",
                "entry_price_basis",
                "exit_price_basis",
                "notes",
            ],
        )
        writer.writeheader()
        writer.writerow(
            {
                "snapshot_path": str(snapshot_path),
                "entry_price": "100",
                "exit_price": "104",
                "strategy_suitable": "true",
                "direction_correct": "true",
                "label_method": "manual_csv",
                "label_confidence": "high",
                "horizon_trading_days": "3",
                "entry_price_basis": "underlying_close",
                "exit_price_basis": "underlying_close",
                "notes": "unit fixture",
            }
        )


def test_label_recommendation_outcomes_cli_dry_run_and_apply(tmp_path, monkeypatch):
    output_manager = OutputPathManager(str(tmp_path / "output"))
    store = OptionSnapshotStore(output_manager)
    snapshot_path = store.save_snapshot("AAPL", "20260419_100000", _snapshot_payload())
    csv_path = tmp_path / "labels.csv"
    _write_csv(csv_path, snapshot_path)

    monkeypatch.setattr(
        "sys.argv",
        [
            "label_recommendation_outcomes.py",
            "--output-dir",
            str(tmp_path / "output"),
            "--manual-csv",
            str(csv_path),
            "--ticker",
            "AAPL",
        ],
    )
    assert label_main() == 0
    dry_payload = json.loads(open(snapshot_path, encoding="utf-8").read())
    assert dry_payload["feature_record"]["outcome"]["status"] == "unlabeled"

    monkeypatch.setattr(
        "sys.argv",
        [
            "label_recommendation_outcomes.py",
            "--output-dir",
            str(tmp_path / "output"),
            "--manual-csv",
            str(csv_path),
            "--ticker",
            "AAPL",
            "--apply",
        ],
    )
    assert label_main() == 0
    applied_payload = json.loads(open(snapshot_path, encoding="utf-8").read())
    outcome = applied_payload["feature_record"]["outcome"]
    assert outcome["status"] == "labeled"
    assert outcome["label_method"] == "manual_csv"
    assert outcome["label_confidence"] == "high"
    assert outcome["horizon_trading_days"] == 3
    assert outcome["strategy_suitable"] is True
    assert outcome["direction_correct"] is True
    assert outcome["entry_price_basis"] == "underlying_close"
    assert outcome["exit_price_basis"] == "underlying_close"


def test_label_recommendation_outcomes_cli_auto_underlying_apply(tmp_path, monkeypatch):
    output_manager = OutputPathManager(str(tmp_path / "output"))
    store = OptionSnapshotStore(output_manager)
    snapshot_path = store.save_snapshot("AAPL", "20260419_100000", _snapshot_payload())

    def fake_provider(ticker, analysis_timestamp, horizon_trading_days):
        assert ticker == "AAPL"
        assert analysis_timestamp == "2026-04-19T10:00:00"
        assert horizon_trading_days == 3
        return {
            "entry_price": 100.0,
            "exit_price": 106.0,
            "max_price": 107.0,
            "min_price": 99.0,
            "entry_price_basis": "underlying_close",
            "exit_price_basis": "underlying_close",
        }

    monkeypatch.setattr(
        "scripts.label_recommendation_outcomes.yfinance_underlying_price_provider",
        fake_provider,
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "label_recommendation_outcomes.py",
            "--output-dir",
            str(tmp_path / "output"),
            "--ticker",
            "AAPL",
            "--horizon-days",
            "3",
            "--auto-underlying",
            "--apply",
        ],
    )

    assert label_main() == 0
    applied_payload = json.loads(open(snapshot_path, encoding="utf-8").read())
    outcome = applied_payload["feature_record"]["outcome"]
    assert outcome["status"] == "labeled"
    assert outcome["label_method"] == "auto_underlying"
    assert outcome["horizon_trading_days"] == 3
    assert outcome["realized_pnl"] is None
    assert outcome["direction_correct"] is True
    assert outcome["strategy_suitable"] is None
    assert applied_payload["outcome_placeholder"]["label_method"] == "auto_underlying"


def test_label_recommendation_outcomes_cli_auto_underlying_no_trade_has_no_target(tmp_path, monkeypatch):
    output_manager = OutputPathManager(str(tmp_path / "output"))
    store = OptionSnapshotStore(output_manager)
    snapshot_path = store.save_snapshot(
        "AAPL",
        "20260419_100000",
        _snapshot_payload_with_strategy("Observe / Wait"),
    )

    def fake_provider(_ticker, _analysis_timestamp, _horizon_trading_days):
        return {
            "entry_price": 100.0,
            "exit_price": 106.0,
            "max_price": 107.0,
            "min_price": 99.0,
            "entry_price_basis": "underlying_close",
            "exit_price_basis": "underlying_close",
        }

    monkeypatch.setattr(
        "scripts.label_recommendation_outcomes.yfinance_underlying_price_provider",
        fake_provider,
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "label_recommendation_outcomes.py",
            "--output-dir",
            str(tmp_path / "output"),
            "--ticker",
            "AAPL",
            "--horizon-days",
            "3",
            "--auto-underlying",
            "--apply",
        ],
    )

    assert label_main() == 0
    applied_payload = json.loads(open(snapshot_path, encoding="utf-8").read())
    outcome = applied_payload["feature_record"]["outcome"]
    assert outcome["status"] == "labeled"
    assert outcome["label_method"] == "auto_underlying_no_trade"
    assert outcome["strategy_suitable"] is None
    assert outcome["realized_pnl"] is None


def test_label_recommendation_outcomes_cli_option_quote_replay_apply(tmp_path, monkeypatch):
    output_manager = OutputPathManager(str(tmp_path / "output"))
    store = OptionSnapshotStore(output_manager)
    entry_payload = _snapshot_payload()
    entry_payload["metadata"]["generated_at"] = "2026-04-19T10:00:00"
    entry_payload["feature_record"]["analysis_timestamp"] = "2026-04-19T10:00:00"
    entry_payload["contracts"] = [
        {
            "conId": 9001,
            "localSymbol": "AAPL  260618C00100000",
            "expiration": "2026-06-18",
            "option_type": "call",
            "right": "C",
            "strike": 100.0,
            "multiplier": 100,
            "currency": "USD",
            "bid": 1.0,
            "ask": 1.2,
        }
    ]
    exit_payload = _snapshot_payload()
    exit_payload["metadata"]["generated_at"] = "2026-04-22T10:00:00"
    exit_payload["feature_record"]["analysis_timestamp"] = "2026-04-22T10:00:00"
    exit_payload["contracts"] = [
        {
            "conId": 9001,
            "localSymbol": "AAPL  260618C00100000",
            "expiration": "2026-06-18",
            "option_type": "call",
            "right": "C",
            "strike": 100.0,
            "multiplier": 100,
            "currency": "USD",
            "bid": 1.8,
            "ask": 2.0,
        }
    ]
    entry_path = store.save_snapshot("AAPL", "20260419_100000", entry_payload)
    store.save_snapshot("AAPL", "20260422_100000", exit_payload)

    monkeypatch.setattr(
        "sys.argv",
        [
            "label_recommendation_outcomes.py",
            "--output-dir",
            str(tmp_path / "output"),
            "--ticker",
            "AAPL",
            "--auto-option-quote-replay",
            "--horizon-days",
            "3",
        ],
    )
    assert label_main() == 0
    dry_payload = json.loads(open(entry_path, encoding="utf-8").read())
    assert dry_payload["feature_record"]["outcome"]["status"] == "unlabeled"

    monkeypatch.setattr(
        "sys.argv",
        [
            "label_recommendation_outcomes.py",
            "--output-dir",
            str(tmp_path / "output"),
            "--ticker",
            "AAPL",
            "--auto-option-quote-replay",
            "--horizon-days",
            "3",
            "--commission-per-contract",
            "0.65",
            "--slippage-per-contract",
            "1.35",
            "--apply",
        ],
    )
    assert label_main() == 0
    applied_payload = json.loads(open(entry_path, encoding="utf-8").read())
    outcome = applied_payload["feature_record"]["outcome"]
    assert outcome["status"] == "labeled"
    assert outcome["label_method"] == "option_quote_replay"
    assert outcome["entry_option_price"] == 1.2
    assert outcome["exit_option_price"] == 1.8
    assert outcome["realized_pnl"] == 0.58


def test_h08_partial_csv_label_never_matches_and_unknown_calendar_blocks(tmp_path, monkeypatch):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from scripts.label_recommendation_outcomes import find_label_for_record
    import scripts.run_hourly_rth_scan_session as hourly

    record = {
        "ticker": "AAPL",
        "analysis_timestamp": "2026-04-19T10:00:00",
        "selected_strategy": "Long Call",
    }
    snap_path = tmp_path / "snap.json"
    assert find_label_for_record([{"ticker": "AAPL"}], snap_path, {}, record) is None
    assert find_label_for_record([{"ticker": "AAPL", "analysis_timestamp": "2026-04-19T10:00:00"}], snap_path, {}, record) is None
    assert find_label_for_record([{
        "ticker": "AAPL",
        "analysis_timestamp": "2026-04-19T10:00:00",
        "selected_strategy": "Long Call",
    }], snap_path, {}, record) is not None

    monkeypatch.setattr(hourly, "NYSE_CALENDAR", None)
    assert hourly.classify_rth(datetime(2026, 12, 21, 11, 0, tzinfo=ZoneInfo("America/New_York"))) == "unknown"
