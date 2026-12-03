import json
import sys

from scripts.audit_option_decision_docs import (
    _provenance_coverage,
    build_reconciliation,
    main,
)


def _batch(path, analysis_id, captured_at):
    path.write_text(json.dumps({
        "schema_version": "paper_ranking_collection_v1",
        "status": "collected",
        "captured": [{"analysis_id": analysis_id, "captured_at": captured_at, "label_status": "unlabeled",
                      "quote": {"bid_exchange": "CBOE", "quote_condition_available": False,
                                "greeks_source": "ibkr_snapshot", "iv_source": "ibkr_snapshot",
                                "open_interest": 10}}],
        "ibkr_context": {"market_data": {"data_type": "Live", "is_rth": True}},
    }), encoding="utf-8")


def test_provenance_coverage_counts_both_open_interest_stale_bands():
    coverage = _provenance_coverage([
        {'quote': {'open_interest_freshness': 'stale_2_5_days'}},
        {'quote': {'open_interest_freshness': 'stale_over_5_days'}},
        {'quote': {'open_interest_freshness': 'stale'}},
    ])

    assert coverage['open_interest_stale'] == 3
    assert coverage['open_interest_stale_2_5_days'] == 1
    assert coverage['open_interest_stale_over_5_days'] == 1


def test_reconciliation_counts_source_batches_and_flags_stale_report(tmp_path):
    paper = tmp_path / "output" / "paper_rth"
    paper.mkdir(parents=True)
    _batch(paper / "collection_20260925_a.json", "a", "2026-09-25T14:00:00+00:00")
    _batch(paper / "collection_20260926_b.json", "b", "2026-09-26T14:00:00+00:00")
    (paper / "empirical_20260926.json").write_text(json.dumps({"collection": {"observation_count": 1}}), encoding="utf-8")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "OPTION_DECISION_SYSTEM_PROGRESS_2026-09-09.md").write_text("2 observations\n", encoding="utf-8")
    result = build_reconciliation(tmp_path)
    assert result["observation_count"] == 2
    assert result["labeled_count"] == 0
    assert result["live_rth_batch_count"] == 2
    assert result["provenance_coverage"]["exchange_present"] == 2
    assert result["provenance_coverage"]["quote_condition_unavailable"] == 2
    assert result["provenance_coverage"]["open_interest_freshness_unknown"] == 2
    assert result["provenance_coverage"]["quote_condition_limitation"] == 2
    assert result["status"] == "needs_document_correction"
    assert "phase_gates" not in result
    assert {item["type"] for item in result["mismatches"]} == {"empirical_report_count_mismatch"}


def test_cli_default_output_uses_non_dated_current_path(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["audit_option_decision_docs.py"])

    assert main() == 0
    assert (tmp_path / "output" / "paper_rth" / "reconciliation_current.json").is_file()
    assert not (tmp_path / "output" / "paper_rth" / "reconciliation_20260926.json").exists()


def test_live_market_acceptance_is_separate_from_document_count_consistency(tmp_path):
    live_root = tmp_path / "output" / "live_rth"
    live_root.mkdir(parents=True)
    (live_root / "live_20261026_skyh_premarket.json").write_text(json.dumps({
        "mode": "live",
        "generated_at": "2026-10-26T10:41:13+00:00",
        "read_only": True,
        "order_submission": "disabled",
        "ibkr_context": {"market_data": {"data_type": "Frozen", "code": 2, "is_rth": False}},
        "ranked": [{
            "market_data_type": 2,
            "outside_rth": True,
            "execution_blocked": True,
            "ranking_eligibility": "diagnostic_only",
            "quote_condition_available": False,
            "open_interest_freshness": "unavailable",
            "annualized_volatility_source": "iv_fallback",
        }],
    }), encoding="utf-8")

    result = build_reconciliation(tmp_path)

    assert result["document_reconciliation"]["status"] == "consistent"
    assert result["status"] == "consistent"
    acceptance = result["live_market_data_acceptance"]
    assert acceptance["status"] == "not_accepted"
    assert "market_data_not_live" in acceptance["blockers"]
    assert "market_data_not_rth" in acceptance["blockers"]
    row = acceptance["row_level_execution"]
    assert row["execution_blocked_count"] == 1
    assert row["quote_condition_available_count"] == 0
    assert row["open_interest_fresh_count"] == 0
    assert row["forecast_volatility_count"] == 0


def test_reconciliation_can_be_scoped_to_current_session_sources(tmp_path):
    source = tmp_path / "collection_current.json"
    merged = tmp_path / "merged_current.json"
    empirical = tmp_path / "empirical_current.json"
    _batch(source, "current", "2026-11-07T00:00:00+00:00")
    merged.write_text(json.dumps({
        "schema_version": "paper_ranking_collection_v1",
        "status": "merged",
        "captured": [{"analysis_id": "current", "captured_at": "2026-11-07T00:00:00+00:00", "label_status": "unlabeled",
                      "quote": {"open_interest": 10}}],
        "source_collection_files": [str(source)],
    }), encoding="utf-8")
    empirical.write_text(json.dumps({"collection": {"observation_count": 1}}), encoding="utf-8")

    result = build_reconciliation(
        tmp_path,
        source_collection_paths=[source],
        canonical_merged_path=merged,
        empirical_report_path=empirical,
    )

    assert result["scope"] == "current_session_sources"
    assert result["observation_count"] == 1
    assert result["source_inventory_count"] == 1
    assert result["scope_status"] == "exact_source_inventory"
    assert result["mismatches"] == []


def test_reconciliation_flags_all_history_merge_when_current_scope_is_requested(tmp_path):
    source = tmp_path / "collection_current.json"
    historical = tmp_path / "collection_historical.json"
    merged = tmp_path / "merged_all.json"
    _batch(source, "current", "2026-11-07T00:00:00+00:00")
    _batch(historical, "historical", "2026-11-06T00:00:00+00:00")
    merged.write_text(json.dumps({
        "schema_version": "paper_ranking_collection_v1",
        "status": "merged",
        "captured": [
            {"analysis_id": "historical", "captured_at": "2026-11-06T00:00:00+00:00", "label_status": "unlabeled"},
            {"analysis_id": "current", "captured_at": "2026-11-07T00:00:00+00:00", "label_status": "unlabeled"},
        ],
        "source_collection_files": [str(historical), str(source)],
    }), encoding="utf-8")

    result = build_reconciliation(
        tmp_path,
        source_collection_paths=[source],
        canonical_merged_path=merged,
    )

    assert result["scope_status"] == "canonical_contains_unscoped_sources"
    assert result["scoped_observation_count"] == 1
    assert result["observation_count"] == 2
    assert {item["type"] for item in result["mismatches"]} == {"canonical_contains_unscoped_sources"}
