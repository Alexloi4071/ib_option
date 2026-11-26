from calculation_layer.module63_feature_store import RecommendationFeatureStore
from calculation_layer.module64_meta_labeler import MetaLabeler
from calculation_layer.module65_purged_cv_backtester import PurgedCVBacktester
from datetime import datetime


def _record(day: int, strategy: str = "Long Call"):
    return RecommendationFeatureStore().build_record(
        ticker="AAPL",
        raw_data={
            "ticker": "AAPL",
            "current_price": 100.0 + day,
            "expiration_date": "2026-06-18",
            "days_to_expiration": 30,
        },
        calculation_results={
            "strategy_recommendations": [
                {
                    "strategy_name": strategy,
                    "confidence": "Medium",
                    "direction": "Bullish" if strategy != "Long Put" else "Bearish",
                    "suggested_strike": 100.0 + day,
                }
            ],
        },
        analysis_timestamp=f"2026-04-{day:02d}T10:00:00",
    )


def test_meta_labeler_labels_bullish_direction_and_excursions():
    record = _record(10, "Long Call")

    labeled = MetaLabeler.label_record(
        record,
        entry_price=110.0,
        exit_price=116.0,
        max_price=119.0,
        min_price=107.0,
        label_timestamp="2026-04-20T10:00:00",
    )

    outcome = labeled["outcome"]
    assert outcome["status"] == "labeled"
    assert outcome["realized_pnl"] == 6.0
    assert outcome["direction_correct"] is True
    assert outcome["strategy_suitable"] is True
    assert outcome["max_adverse_excursion"] == 3.0
    assert outcome["max_favorable_excursion"] == 9.0
    assert outcome["label_method"] == "manual"
    assert outcome["label_confidence"] == "medium"
    assert "entry_underlying_price" in outcome


def test_meta_labeler_preserves_option_price_label_metadata():
    record = _record(10, "Long Call")

    labeled = MetaLabeler.label_record(
        record,
        entry_price=110.0,
        exit_price=114.0,
        entry_option_price=2.4,
        exit_option_price=3.1,
        entry_price_basis="ask",
        exit_price_basis="bid",
        label_method="manual_csv",
        label_confidence="high",
        horizon_trading_days=3,
        slippage_per_contract=1.25,
        commission_per_contract=0.65,
        target_hit=True,
        expiry_quality="good",
        trade_outcome_quality="profitable",
    )

    outcome = labeled["outcome"]
    assert outcome["realized_pnl"] == 0.7
    assert outcome["entry_option_price"] == 2.4
    assert outcome["exit_option_price"] == 3.1
    assert outcome["entry_price_basis"] == "ask"
    assert outcome["exit_price_basis"] == "bid"
    assert outcome["label_method"] == "manual_csv"
    assert outcome["label_confidence"] == "high"
    assert outcome["horizon_trading_days"] == 3
    assert outcome["slippage_per_contract"] == 1.25
    assert outcome["commission_per_contract"] == 0.65
    assert outcome["target_hit"] is True
    assert outcome["expiry_quality"] == "good"
    assert outcome["trade_outcome_quality"] == "profitable"


def test_meta_labeler_auto_underlying_does_not_create_strategy_suitable_target():
    record = _record(10, "Long Call")

    labeled = MetaLabeler.label_record(
        record,
        entry_underlying_price=110.0,
        exit_underlying_price=116.0,
        max_price=119.0,
        min_price=107.0,
        label_method="auto_underlying",
        entry_price_basis="underlying_close",
        exit_price_basis="underlying_close",
    )

    outcome = labeled["outcome"]
    assert outcome["realized_pnl"] is None
    assert outcome["realized_pnl_basis"] is None
    assert outcome["direction_correct"] is True
    assert outcome["strategy_suitable"] is None
    assert any("Underlying-only label" in note for note in outcome["notes"])


def test_meta_labeler_parses_false_string_as_false_suitability():
    labeled = MetaLabeler.label_record(
        _record(10),
        realized_pnl=-1.0,
        strategy_suitable="false",
    )

    assert labeled["outcome"]["strategy_suitable"] is False


def test_meta_labeler_labels_bearish_direction():
    record = _record(10, "Long Put")

    labeled = MetaLabeler.label_record(
        record,
        entry_price=110.0,
        exit_price=104.0,
        max_price=112.0,
        min_price=101.0,
    )

    outcome = labeled["outcome"]
    assert outcome["realized_pnl"] == 6.0
    assert outcome["direction_correct"] is True
    assert outcome["max_adverse_excursion"] == 2.0
    assert outcome["max_favorable_excursion"] == 9.0


def test_purged_cv_backtester_applies_embargo_and_reports_metrics():
    records = []
    for day in range(1, 7):
        record = _record(day)
        exit_price = record["underlying_price"] + (2.0 if day % 2 else -1.0)
        records.append(
            MetaLabeler.label_record(
                record,
                entry_price=record["underlying_price"],
                exit_price=exit_price,
                max_price=record["underlying_price"] + 3.0,
                min_price=record["underlying_price"] - 2.0,
                label_timestamp=f"2026-04-{day + 1:02d}T10:00:00",
            )
        )

    backtester = PurgedCVBacktester(n_splits=3, embargo_days=1)
    folds = backtester.split(records)
    result = backtester.evaluate(records)

    assert len(folds) == 3
    assert folds[0]["test_count"] == 2
    assert folds[0]["train_count"] < 4
    assert result["status"] == "available"
    assert result["overall_metrics"]["sample_count"] == 6
    assert result["overall_metrics"]["precision"] == 0.5
    assert result["overall_metrics"]["direction_accuracy"] == 0.5


def test_purged_cv_metrics_do_not_count_false_string_label_as_success():
    record = _record(10)
    record["outcome"] = {
        "status": "labeled",
        "strategy_suitable": "false",
        "direction_correct": "false",
    }

    metrics = PurgedCVBacktester._metrics([record])

    assert metrics["precision"] == 0.0
    assert metrics["direction_accuracy"] == 0.0


def test_purged_cv_removes_training_labels_that_overlap_test_outcomes_and_embargo():
    backtester = PurgedCVBacktester(embargo_days=1)
    test_start = datetime(2026, 4, 10)
    test_end = datetime(2026, 4, 11)

    assert backtester._is_purged(
        datetime(2026, 4, 8), datetime(2026, 4, 12), test_start, test_end
    )  # Outcome interval overlaps the test interval.
    assert not backtester._is_purged(
        datetime(2026, 4, 1), datetime(2026, 4, 2), test_start, test_end
    )
    assert backtester._is_purged(
        datetime(2026, 4, 12), datetime(2026, 4, 13), test_start, test_end
    )  # Embargo includes the day after the test outcome window.


def test_purged_cv_excludes_training_rows_with_unknown_outcome_intervals():
    record = _record(1)
    record["outcome"] = {
        "status": "labeled",
        "strategy_suitable": True,
        "horizon_trading_days": None,
        "outcome_end_timestamp": None,
    }

    assert PurgedCVBacktester._record_interval(record)[1] is None
