from __future__ import annotations

import csv
import json
from pathlib import Path

from output_layer.option_snapshot_store import OptionSnapshotStore
from output_layer.output_manager import OutputPathManager
from output_layer.report_generator import ReportGenerator


def _candidate(*, strategy="long_call", expiry="2026-12-31", strike=100.0, gate="pass"):
    right = "C" if strategy.endswith("call") else "P"
    identity = {
        "conId": 12345,
        "right": right,
        "strike": strike,
        "expiration": expiry,
        "multiplier": 100,
        "currency": "USD",
    }
    side = "ask" if strategy.startswith("long") else "bid"
    return {
        "strategy": strategy,
        **identity,
        "contract_identity": dict(identity),
        "contract_multiplier": 100,
        "entry_premium_per_share": 2.0,
        "entry_price_source": side,
        "execution_gate": gate,
        "execution_blockers": [] if gate == "pass" else ["quote_blocked"],
        "execution_review_reasons": [],
        "joint_metrics": {"selection_blockers": [] if gate == "pass" else ["quote_blocked"]},
    }


def _calculations(candidate=None, *, action="MODEL_PREFERENCE", selection_scope="joint_comparison"):
    candidate = candidate or _candidate()
    return {
        "strategy_recommendations": [
            {"strategy_name": "Long Call", "confidence": "High", "reasoning": ["model candidate"]}
        ],
        "module22_optimal_strike": {
            "execution_mode": "live_ready",
            "session_type": "primary",
            "long_call": {"top_recommendations": [{"strike": candidate["strike"], "composite_score": 90}]},
        },
        "option_candidate_comparison": {
            "status": "available",
            "candidates": [dict(candidate)],
            "joint_decision": {
                "action": action,
                "selection_scope": selection_scope,
                "selected_candidate": dict(candidate) if action == "MODEL_PREFERENCE" else None,
            },
        },
    }


def _raw_data():
    return {
        "current_price": 100.0,
        "analysis_date": "2026-12-01",
        "expiration_date": "2026-12-31",
        "requested_expiration": "2026-12-31",
        "calendar_days_to_expiration": 30,
        "trading_days_to_expiration": 21,
        "days_to_expiration": 30,
        "ibkr_session": {
            "mode": "paper",
            "host": "127.0.0.1",
            "port": 4002,
            "account": "DU123456",
            "client_id": 7,
        },
    }


def test_g03_blocked_selected_candidate_fails_closed_and_preserves_diagnostics(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    calculations = _calculations(_candidate(gate="blocked"))
    original = json.loads(json.dumps(calculations))

    summary = generator._build_report_summary(_raw_data(), calculations)

    assert summary["trade_recommendation"] == "NO_TRADE"
    assert summary["final_trade_plan"]["execution_ready"] is False
    assert summary["final_execution_gate"]["status"] == "blocked"
    assert summary["recommended_strike"] is None
    assert calculations == original


def test_g03_missing_joint_decision_does_not_promote_module22_score(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    calculations = _calculations()
    calculations.pop("option_candidate_comparison")

    summary = generator._build_report_summary(_raw_data(), calculations)

    assert summary["trade_recommendation"] == "NO_TRADE"
    assert summary["recommended_strategy"] == "Observe / Wait"
    assert summary["recommended_strike"] is None
    assert summary["final_trade_plan"]["execution_ready"] is False


def test_g03_same_strike_different_expiry_is_not_the_selected_contract(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    selected = _candidate(expiry="2026-12-31")
    comparison_row = _candidate(expiry="2027-01-29")
    calculations = _calculations(selected)
    calculations["option_candidate_comparison"]["candidates"] = [comparison_row]

    summary = generator._build_report_summary(_raw_data(), calculations)

    assert summary["trade_recommendation"] == "NO_TRADE"
    assert "comparison candidate set" in summary["trade_reason"]
    assert summary["final_execution_gate"]["status"] == "blocked"


def test_g03_pending_review_blocks_even_a_passing_candidate(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    calculations = _calculations()
    calculations["review_reference"] = {"status": "pending_review"}

    summary = generator._build_report_summary(_raw_data(), calculations)

    assert summary["trade_recommendation"] == "NO_TRADE"
    assert "pending" in summary["trade_reason"].lower()
    assert summary["final_trade_plan"]["execution_ready"] is False


def test_g03_report_formats_share_one_final_status_and_no_unlabelled_actionable_strike(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    calculations = _calculations(_candidate(gate="blocked"))
    artifacts = generator.generate(
        "TEST",
        "2026-12-01",
        _raw_data(),
        calculations,
        timestamp="20261216_220000",
    )

    report = json.loads(Path(artifacts["json_file"]).read_text(encoding="utf-8"))
    assert report["report_summary"]["trade_recommendation"] == "NO_TRADE"
    assert report["report_summary"]["final_trade_plan"]["execution_ready"] is False
    assert report["structured_output"]["report_context"]["final_status"] == "NO_TRADE"
    assert report["structured_output"]["report_context"]["execution_ready"] is False

    with Path(artifacts["csv_file"]).open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert any(row["指標"] == "report_context.final_status" and row["數值"] == "NO_TRADE" for row in rows)

    text = Path(artifacts["text_file"]).read_text(encoding="utf-8-sig")
    assert "報告狀態" in text
    assert "最終狀態" in text
    assert "H2" in text
    assert "execution_ready" not in text


def test_g03_snapshot_carries_final_status_and_drift_compares_it(tmp_path):
    store = OptionSnapshotStore(OutputPathManager(str(tmp_path / "output")))
    previous = store.build_snapshot_payload(
        "TEST", _raw_data(), _calculations(_candidate(gate="blocked")), report_timestamp="20261216_210000"
    )
    current = store.build_snapshot_payload(
        "TEST", _raw_data(), _calculations(_candidate(gate="blocked")), report_timestamp="20261216_220000"
    )

    assert previous["final_decision"]["status"] == "NO_TRADE"
    drift = store.build_recommendation_drift(current, previous)
    assert drift["current_final_status"] == "NO_TRADE"
    assert drift["previous_final_status"] == "NO_TRADE"
    assert drift["final_status_changed"] is False
