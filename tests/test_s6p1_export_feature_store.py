import json

from scripts.export_feature_store_index import export_feature_store


def test_s6p1_export_feature_store_enriches_legacy_tags(tmp_path):
    src = tmp_path / "out"
    ticker_dir = src / "AAPL" / "json"
    ticker_dir.mkdir(parents=True)
    snap_path = ticker_dir / "snap_1.json"
    snap_path.write_text(json.dumps({
        "feature_record": {
            "schema_version": "recommendation_feature_v1",
            "ticker": "AAPL",
            "analysis_timestamp": "2026-10-01T15:00:00+00:00",
            "selected_strategy": "Long Call",
            "selected_expiry": "2026-11-20",
            "selected_strike": 220.0,
            "underlying_price": 210.0,
            "features": {
                "market_context": {"days_to_expiration": 45, "current_price": 210.0},
                "final_recommendation": {"strategy": "Long Call", "direction": "Bullish"},
                "module42_forecast": {"components": {"variance_ratio": 0.80}},
                "module47_event_vol": {"passes_through_event": False},
            },
            "outcome": {"status": "unlabeled"},
        }
    }), encoding="utf-8")
    (ticker_dir / "option_snapshot_index.json").write_text(
        json.dumps([{"file_path": str(snap_path)}]), encoding="utf-8"
    )
    dest = tmp_path / "feature_store"
    summary = export_feature_store(src, dest)
    assert summary["exported_count"] == 1
    assert summary["ticker_count"] == 1
    exported = json.loads((dest / "legacy" / "AAPL" / "snap_1.json").read_text(encoding="utf-8"))
    assert exported["tags"]["provenance_scope"] == "legacy_backfill"
    assert exported["tags"]["dte_bucket"] == "medium_22_60"
    assert exported["tags"]["iv_regime"] == "cheap_iv"
    assert exported["tags"]["moneyness_bucket"] == "otm"
