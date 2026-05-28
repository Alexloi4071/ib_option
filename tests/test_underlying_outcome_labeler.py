from calculation_layer.module68_underlying_outcome_labeler import UnderlyingOutcomeLabeler


def _feature_record(strategy="Long Call"):
    return {
        "schema_version": "recommendation_feature_v1",
        "ticker": "AAPL",
        "analysis_timestamp": "2026-04-19T10:00:00",
        "selected_strategy": strategy,
        "selected_expiry": "2026-06-18",
        "selected_strike": 100.0,
        "underlying_price": 100.0,
        "features": {},
        "outcome": {"status": "unlabeled", "strategy_suitable": None},
    }


def test_underlying_outcome_labeler_labels_from_provider_prices():
    def provider(ticker, analysis_timestamp, horizon_trading_days):
        assert ticker == "AAPL"
        assert analysis_timestamp == "2026-04-19T10:00:00"
        assert horizon_trading_days == 3
        return {
            "entry_price": 100.0,
            "exit_price": 104.0,
            "max_price": 105.0,
            "min_price": 99.0,
            "entry_price_basis": "underlying_close",
            "exit_price_basis": "underlying_close",
        }

    labeler = UnderlyingOutcomeLabeler(price_provider=provider)
    labeled, status = labeler.label_record(
        _feature_record(),
        horizon_trading_days=3,
        label_timestamp="2026-04-23T16:00:00",
    )

    outcome = labeled["outcome"]
    assert status["status"] == "labeled"
    assert outcome["status"] == "labeled"
    assert outcome["label_method"] == "auto_underlying"
    assert outcome["label_confidence"] == "medium"
    assert outcome["horizon_trading_days"] == 3
    assert outcome["entry_underlying_price"] == 100.0
    assert outcome["exit_underlying_price"] == 104.0
    assert outcome["realized_pnl"] == 4.0
    assert outcome["direction_correct"] is True
    assert outcome["strategy_suitable"] is True
    assert outcome["entry_price_basis"] == "underlying_close"
    assert outcome["exit_price_basis"] == "underlying_close"
    assert outcome["notes"] == [
        "Auto label uses underlying prices only; option quote/slippage/assignment are not replayed.",
    ]


def test_underlying_outcome_labeler_returns_unavailable_when_prices_missing():
    labeler = UnderlyingOutcomeLabeler(price_provider=lambda *_args: None)

    labeled, status = labeler.label_record(_feature_record(), horizon_trading_days=3)

    assert labeled["outcome"]["status"] == "unlabeled"
    assert status["status"] == "unavailable"
