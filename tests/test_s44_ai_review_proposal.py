import json
from pathlib import Path

import pytest

from scripts.generate_ai_review_proposal import (
    _assert_safe_output_path,
    build_review_bundle,
)


def test_s44_refuses_to_overwrite_active_baseline(tmp_path):
    with pytest.raises(ValueError, match="scoring_weights_v1.json"):
        _assert_safe_output_path(tmp_path / "scoring_weights_v1.json")

    custom = tmp_path / "active.json"
    custom.write_text(json.dumps({"status": "active_baseline"}), encoding="utf-8")
    with pytest.raises(ValueError, match="active_baseline"):
        _assert_safe_output_path(custom)


def test_s44_proposal_bundle_preserves_weights_under_min_samples():
    records = [
        {
            "tags": {"strategy": "long_call", "iv_regime": "rich_iv", "dte_bucket": "short_8_21", "event_flag": "crosses_event"},
            "features": {"final_recommendation": {"confidence": "High"}},
            "outcome": {
                "status": "labeled", "strategy_suitable": False,
                "entry_underlying_price": 100.0, "exit_underlying_price": 101.0,
                "entry_option_price": 5.0, "exit_option_price": 3.0,
                "delta_entry": 0.5, "vega_entry": 0.15, "theta_daily_entry": -0.05,
                "horizon_trading_days": 2, "entry_iv_decimal": 0.60, "exit_iv_decimal": 0.35,
            },
        }
    ]
    bundle = build_review_bundle(records, proposed_version="v2_test", min_samples_for_adjustment=30)
    prop = bundle["proposal"]
    assert prop["status"] == "proposed_pending_human_approval"
    assert prop["approved_by"] is None
    assert prop["requires_oos_brier_improvement"] is True
    assert prop["parent_version"] == "v1"
    assert prop["environment_thresholds"]["event_proximity_days"] == 14
    assert "維持基準權重不變" in bundle["report_markdown"]


def test_s44_proposal_adjusts_event_window_when_sufficient_iv_crush():
    records = []
    for _ in range(30):
        records.append({
            "tags": {"strategy": "long_call", "iv_regime": "rich_iv", "dte_bucket": "short_8_21", "event_flag": "crosses_event"},
            "features": {"final_recommendation": {"confidence": "Medium"}},
            "outcome": {
                "status": "labeled", "strategy_suitable": False,
                "entry_underlying_price": 100.0, "exit_underlying_price": 101.0,
                "entry_option_price": 5.0, "exit_option_price": 3.0,
                "delta_entry": 0.5, "vega_entry": 0.15, "theta_daily_entry": -0.05,
                "horizon_trading_days": 2, "entry_iv_decimal": 0.60, "exit_iv_decimal": 0.35,
            },
        })
    bundle = build_review_bundle(records, proposed_version="v2_test", min_samples_for_adjustment=30)
    assert bundle["proposal"]["environment_thresholds"]["event_proximity_days"] == 17
    assert bundle["attribution_summary"]["cause_counts"]["volatility_crush_or_overpay"] == 30
