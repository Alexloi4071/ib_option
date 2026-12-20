import json

import pytest

from calculation_layer.cross_ticker_ranker import _STRATEGY_DELTA_PROFILES
from calculation_layer.strategy_recommendation import StrategyRecommender
from utils.scoring_weights import load_scoring_weights


def test_s22_scoring_weights_v1_loader_and_validation(tmp_path):
    cfg = load_scoring_weights()
    assert cfg["weights_version"] == "v1"
    for strategy in ("long_call", "long_put", "short_call", "short_put"):
        assert strategy in _STRATEGY_DELTA_PROFILES
        assert _STRATEGY_DELTA_PROFILES[strategy]["ideal_min"] == cfg["delta_profiles"][strategy]["ideal_min"]

    bad_file = tmp_path / "bad_weights.json"
    bad_file.write_text(json.dumps({"weights_version": "bad"}), encoding="utf-8")
    with pytest.raises(ValueError):
        load_scoring_weights(bad_file)


def test_s22_support_resistance_proximity_requires_abs():
    rec = StrategyRecommender()
    # Price crashed 50% BELOW support: must NOT report near_support=True.
    bull = rec.compare_bullish_structures(
        current_price=50.0, iv_rank=60.0, iv_percentile=60.0, iv_hv_ratio=1.3,
        support_level=100.0, resistance_level=120.0,
        trend="Sideways", valuation="Fair", days_to_expiry=30,
    )
    assert bull["market_context"]["near_support"] is False

    # Price rallied 50% ABOVE resistance: must NOT report near_resistance=True.
    bear = rec.compare_bearish_structures(
        current_price=150.0, iv_rank=60.0, iv_percentile=60.0, iv_hv_ratio=1.3,
        support_level=80.0, resistance_level=100.0,
        trend="Sideways", valuation="Fair", days_to_expiry=30,
    )
    assert bear["market_context"]["near_resistance"] is False


def test_s22_layer2_environment_synthesis():
    rec = StrategyRecommender()
    env = rec.synthesize_market_environment(
        fundamental_health_score=78.0,
        trend="Bullish",
        momentum_score=72.0,
        iv_hv_ratio=1.35,
        iv_rank=62.0,
        days_to_event=6,
    )
    assert env["weights_version"] == "v1"
    assert env["posture"] == "bullish_short_premium"
    assert env["favored_strategies"] == ["short_put", "long_call"]
    assert env["components"]["fundamental_health"] == "healthy"
    assert env["components"]["event_risk"] == "elevated"

    missing = rec.synthesize_market_environment()
    assert missing["posture"] == "unavailable"
    assert missing["favored_strategies"] == []
    assert missing["components"]["fundamental_health"] == "unavailable"
