import json
from pathlib import Path
from datetime import date, timedelta

from scripts.revalue_saved_option_snapshot import revalue_snapshot, _timestamp_timezone_status
from utils.options_calendar import next_standard_monthly_expiration


def test_saved_generated_at_timezone_status_is_derived_from_timestamp():
    assert _timestamp_timezone_status("2026-11-07T00:01:00+00:00") == "timezone_encoded"
    assert _timestamp_timezone_status("2026-11-07T00:01:00") == "timezone_not_encoded"
    assert _timestamp_timezone_status("not-a-timestamp") == "invalid"
    assert _timestamp_timezone_status(None) == "missing"


def test_saved_snapshot_revaluation_uses_historical_time_without_mutating_source(tmp_path):
    expiry = next_standard_monthly_expiration(
        reference_date=date(2026, 11, 7) + timedelta(days=30)
    )
    expiry = expiry if isinstance(expiry, str) else expiry.isoformat()
    observed_at = "2026-11-07T00:00:00+00:00"

    def contract(strike, bid, ask):
        return {
            "strike": strike,
            "bid": bid,
            "ask": ask,
            "multiplier": 100,
            "delta": 0.5,
            "implied_volatility_decimal": 0.25,
            "iv_source": "ibkr_snapshot",
            "greeks_source": "ibkr_snapshot",
            "bid_exchange": "CBOE",
            "ask_exchange": "CBOE",
            "open_interest": 100,
            "open_interest_age_days": 1,
            "quote_condition_available": True,
            "outside_rth": False,
            "market_data_type": 1,
            "data_source": "ibkr_snapshot",
            "current_price": 100,
            "current_price_freshness": "observed_recent",
            "observed_at": observed_at,
        }

    source = {
        "generated_at": "2026-11-07T00:01:00",
        "evaluation_time": observed_at,
        "candidate_count": 4,
        "snapshots": {
            f"AAPL:{expiry}": {
                "data_source": "ibkr_snapshot",
                "market_data_type": 1,
                "calls": [contract(100, 1.0, 1.1), contract(105, 0.45, 0.5)],
                "puts": [],
            },
        },
        "ibkr_context": {
            "market_data": {"timestamp": "2026-11-07T00:01:00+00:00"},
            "underlying_prices": {"AAPL": 100.0},
            "underlying_price_sources": {"AAPL": "ibkr_stock_last"},
            "underlying_price_freshness": {"AAPL": "observed_recent"},
            "underlying_price_observed_at": {"AAPL": observed_at},
        },
        "forecast_context": {"contexts": {}},
        "trading_context_by_ticker": {"AAPL": {
            "technical": {"status": "available", "trend": "Bullish"},
            "daily": {"source": "IBKR", "last_session": "2026-11-06"},
        }},
    }
    source_path = tmp_path / "snapshot.json"
    source_path.write_text(json.dumps(source), encoding="utf-8")
    source_before = source_path.read_bytes()

    result = revalue_snapshot(source_path, tmp_path / "out")
    artifact = result["result"]
    long_call = artifact["strategy_rankings"]["long_call"]

    assert source_path.read_bytes() == source_before
    assert artifact["status"] == "historical_diagnostic_only"
    assert artifact["ibkr_connection_attempted"] is False
    assert artifact['joint_decision_by_ticker_expiry'][f'AAPL:{expiry}']['selection_scope'] == 'independent_strategies'
    assert artifact['joint_decision_by_ticker_expiry'][f'AAPL:{expiry}']['selected_candidate'] is None
    assert Path(result['analysis_file']).exists()
    assert Path(result['report_files'][0]).exists()
    assert artifact["evaluation_time"] == "2026-11-07T00:00:00+00:00"
    assert artifact["source_generated_at_timezone_status"] == "timezone_not_encoded"
    assert artifact["trading_context_by_ticker"]["AAPL"]["technical"]["trend"] == "Bullish"
    assert artifact["joint_decision_by_ticker_expiry"][f"AAPL:{expiry}"]["direction_bias"] == "bullish"
    assert artifact["joint_decision_by_ticker_expiry"][f"AAPL:{expiry}"]["direction_status"] == "available"
    assert long_call["lowest_cost_candidate"]["strike"] == 105
    assert long_call["lowest_cost_candidate"]["days_to_expiration"] == (
        (date.fromisoformat(expiry) - date(2026, 11, 7)).days
    )
    lowest_cost = long_call["lowest_cost_candidate"]
    assert lowest_cost["execution_blocked"] is True
    assert {
        "contract_identity_missing_con_id",
        "contract_identity_missing_currency",
    }.issubset(set(lowest_cost["execution_block_reasons"]))
    assert json.loads((tmp_path / "out" / "snapshot_historical_revaluation.json").read_text(encoding="utf-8"))[
        "status"
    ] == "historical_diagnostic_only"
