import json

from scripts.backfill_legacy_feature_records import main as backfill_main


def _write_legacy_snapshot(root):
    json_dir = root / "output" / "AAPL" / "json"
    json_dir.mkdir(parents=True)
    snapshot_path = json_dir / "option_snapshot_AAPL_20260419_100000.json"
    snapshot = {
        "metadata": {
            "ticker": "AAPL",
            "generated_at": "2026-04-19T10:00:00",
            "report_timestamp": "20260419_100000",
        },
        "market_context": {
            "ticker": "AAPL",
            "expiration_date": "2026-06-18",
            "current_price": 100.0,
            "days_to_expiration": 30,
        },
        "top_recommendation": {
            "strategy_name": "Long Call",
            "confidence": "High",
            "suggested_strike": 100.0,
        },
        "module22_summary": {
            "best_strikes": {
                "long_call": {
                    "strike": 100.0,
                    "score": 88.0,
                }
            }
        },
    }
    snapshot_path.write_text(json.dumps(snapshot), encoding="utf-8")
    index_path = json_dir / "option_snapshot_index.json"
    index_path.write_text(
        json.dumps(
            [
                {
                    "timestamp": "20260419_100000",
                    "generated_at": "2026-04-19T10:00:00",
                    "file_path": str(snapshot_path),
                }
            ]
        ),
        encoding="utf-8",
    )
    return snapshot_path


def test_backfill_legacy_feature_records_dry_run_and_apply(tmp_path, monkeypatch):
    snapshot_path = _write_legacy_snapshot(tmp_path)

    monkeypatch.setattr(
        "sys.argv",
        [
            "backfill_legacy_feature_records.py",
            "--output-dir",
            str(tmp_path / "output"),
        ],
    )
    assert backfill_main() == 0
    dry_payload = json.loads(snapshot_path.read_text(encoding="utf-8"))
    assert "feature_record" not in dry_payload

    monkeypatch.setattr(
        "sys.argv",
        [
            "backfill_legacy_feature_records.py",
            "--output-dir",
            str(tmp_path / "output"),
            "--apply",
        ],
    )
    original_bytes = snapshot_path.read_bytes()
    assert backfill_main() == 0
    applied_payload = json.loads(snapshot_path.read_text(encoding="utf-8"))
    assert snapshot_path.with_suffix(snapshot_path.suffix + ".bak").read_bytes() == original_bytes
    record = applied_payload["feature_record"]
    assert record["schema_version"] == "recommendation_feature_v1"
    assert record["selected_strategy"] == "Long Call"
    assert record["selected_strike"] == 100.0
    assert record["outcome"]["status"] == "unlabeled"
