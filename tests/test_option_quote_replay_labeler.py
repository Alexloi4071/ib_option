from calculation_layer.module69_option_quote_replay_labeler import OptionQuoteReplayLabeler


def _snapshot(timestamp, bid, ask, strategy="Long Call"):
    return {
        "metadata": {
            "ticker": "AAPL",
            "generated_at": timestamp,
            "report_timestamp": timestamp.replace("-", "").replace(":", "").replace("T", "_")[:15],
        },
        "market_context": {
            "ticker": "AAPL",
            "expiration_date": "2026-06-18",
            "current_price": 100.0,
            "session_type": "regular",
        },
        "feature_record": {
            "schema_version": "recommendation_feature_v1",
            "ticker": "AAPL",
            "analysis_timestamp": timestamp,
            "selected_strategy": strategy,
            "selected_expiry": "2026-06-18",
            "selected_strike": 100.0,
            "underlying_price": 100.0,
            "features": {
                "final_recommendation": {
                    "strategy": strategy,
                    "confidence": "High",
                }
            },
            "outcome": {"status": "unlabeled", "strategy_suitable": None},
        },
        "contracts": [
            {
                "conId": 9001,
                "localSymbol": "AAPL  260618C00100000",
                "expiration": "2026-06-18",
                "option_type": "call",
                "right": "C",
                "strike": 100.0,
                "multiplier": 100,
                "currency": "USD",
                "bid": bid,
                "ask": ask,
            }
        ],
    }


def test_option_quote_replay_long_call_uses_entry_ask_and_exit_bid():
    labeler = OptionQuoteReplayLabeler()
    labeled, status = labeler.label_snapshot_pair(
        _snapshot("2026-04-19T10:00:00", bid=1.0, ask=1.2),
        _snapshot("2026-04-22T10:00:00", bid=1.8, ask=2.0),
        horizon_trading_days=3,
        commission_per_contract=0.65,
        slippage_per_contract=1.35,
        label_timestamp="2026-04-22T10:01:00",
    )

    outcome = labeled["outcome"]
    assert status["status"] == "labeled"
    assert outcome["label_method"] == "option_quote_replay"
    assert outcome["entry_option_price"] == 1.2
    assert outcome["exit_option_price"] == 1.8
    assert outcome["entry_price_basis"] == "ask"
    assert outcome["exit_price_basis"] == "bid"
    assert outcome["realized_pnl"] == 0.58
    assert outcome["strategy_suitable"] is True
    assert outcome["outcome_end_timestamp"] == "2026-04-22T10:00:00"


def test_option_quote_replay_skips_no_trade_recommendation():
    labeler = OptionQuoteReplayLabeler()
    record, status = labeler.label_snapshot_pair(
        _snapshot("2026-04-19T10:00:00", bid=1.0, ask=1.2, strategy="Observe / Wait"),
        _snapshot("2026-04-22T10:00:00", bid=1.8, ask=2.0, strategy="Observe / Wait"),
    )

    assert status["status"] == "skipped"
    assert record["outcome"]["status"] == "unlabeled"


def test_option_quote_replay_requires_two_sided_exit_quote():
    labeler = OptionQuoteReplayLabeler()
    _record, status = labeler.label_snapshot_pair(
        _snapshot("2026-04-19T10:00:00", bid=1.0, ask=1.2),
        _snapshot("2026-04-22T10:00:00", bid=0.0, ask=2.0),
    )

    assert status["status"] == "unavailable"
    assert "two-sided" in status["reason"]


def test_h08_rejects_crossed_quotes_and_missing_primary_identity():
    labeler = OptionQuoteReplayLabeler()
    _rec, crossed_status = labeler.label_snapshot_pair(
        _snapshot("2026-04-19T10:00:00", bid=1.0, ask=1.2),
        _snapshot("2026-04-22T10:00:00", bid=2.5, ask=2.0),
    )
    assert crossed_status["status"] == "unavailable"

    entry_no_id = _snapshot("2026-04-19T10:00:00", bid=1.0, ask=1.2)
    exit_no_id = _snapshot("2026-04-22T10:00:00", bid=1.8, ask=2.0)
    for snap in (entry_no_id, exit_no_id):
        snap["contracts"][0].pop("conId")
        snap["contracts"][0].pop("localSymbol")
    _rec2, id_status = labeler.label_snapshot_pair(entry_no_id, exit_no_id)
    assert id_status["status"] == "unavailable"
