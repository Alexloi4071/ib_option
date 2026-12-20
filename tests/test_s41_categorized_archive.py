from calculation_layer.module63_feature_store import RecommendationFeatureStore


def test_s41_categorized_archive_tags_and_query():
    store = RecommendationFeatureStore()
    rec1 = store.build_record(
        ticker="AAPL",
        raw_data={
            "ticker": "AAPL", "current_price": 180.0,
            "expiration_date": "2027-02-19", "days_to_expiration": 45,
            "data_source": "IBKR",
        },
        calculation_results={
            "weights_version": "v1",
            "tested_commit": "abc123",
            "strategy_recommendations": [
                {"strategy_name": "Long Call", "direction": "Bullish", "suggested_strike": 190.0}
            ],
            "module42_volatility_forecast": {"components": {"variance_ratio": 0.80}},
            "module47_event_vol_crush": {"passes_through_event": False},
        },
    )
    rec2 = store.build_record(
        ticker="NVDA",
        raw_data={
            "ticker": "NVDA", "current_price": 140.0,
            "expiration_date": "2027-01-15", "days_to_expiration": 14,
            "data_source": "IBKR",
        },
        calculation_results={
            "weights_version": "v1",
            "strategy_recommendations": [
                {"strategy_name": "Short Put", "direction": "Bullish", "suggested_strike": 130.0}
            ],
            "module42_volatility_forecast": {"components": {"variance_ratio": 1.35}},
            "module47_event_vol_crush": {"passes_through_event": True},
        },
    )
    assert rec1["tags"]["dte_bucket"] == "medium_22_60"
    assert rec1["tags"]["iv_regime"] == "cheap_iv"
    assert rec1["tags"]["event_flag"] == "clear"
    assert rec1["tags"]["moneyness_bucket"] == "otm"
    assert rec1["tags"]["weights_version"] == "v1"
    assert rec1["tags"]["tested_commit"] == "abc123"

    assert rec2["tags"]["dte_bucket"] == "short_8_21"
    assert rec2["tags"]["iv_regime"] == "rich_iv"
    assert rec2["tags"]["event_flag"] == "crosses_event"
    assert rec2["tags"]["moneyness_bucket"] == "otm"

    assert len(store.query_records([rec1, rec2], iv_regime="rich_iv")) == 1
    assert store.query_records([rec1, rec2], strategy="long_call")[0]["ticker"] == "AAPL"
    assert store.query_records([rec1, rec2], event_flag="crosses_event")[0]["ticker"] == "NVDA"
