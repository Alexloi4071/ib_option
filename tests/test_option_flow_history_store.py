from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from output_layer.option_flow_history_store import OptionFlowHistoryStore
from output_layer.option_snapshot_store import OptionSnapshotStore
from output_layer.output_manager import OutputPathManager
from scripts.backfill_option_flow_history import backfill_option_flow_history


def _snapshot(
    open_interest_call: int,
    open_interest_put: int,
    *,
    call_volume: int = 120,
    oi_as_of: str = "2026-05-27T16:00:00-04:00",
) -> dict:
    generated_date = oi_as_of[:10]
    quote_timestamp = datetime.now(ZoneInfo("America/New_York")).isoformat()
    return {
        "metadata": {
            "ticker": "NVDA",
            "generated_at": f"{generated_date}T10:00:00-04:00",
            "snapshot_version": 1,
        },
        "market_context": {
            "ticker": "NVDA",
            "current_price": 180.0,
            "expiration_date": "2026-06-18",
            "session_type": "primary",
            "option_chain_source": "ibkr_snapshot",
        },
        "execution_quality_context": {
            "option_data_status": "healthy",
        },
        "contracts": [
            {
                "contract_key": "2026-06-18::call::185.0000",
                "ticker": "NVDA",
                "conId": 101,
                "localSymbol": "NVDA  260618C00185000",
                "tradingClass": "NVDA",
                "currency": "USD",
                "multiplier": "100",
                "is_adjusted": False,
                "expiration": "2026-06-18",
                "option_type": "call",
                "strike": 185.0,
                "bid": 5.0,
                "ask": 5.2,
                "long_entry_premium": 999,
                "long_entry_premium_source": "last",
                "short_entry_premium": 777,
                "short_entry_premium_source": "mid",
                "mid_price": 5.1,
                "market_price": 5.1,
                "open_interest": open_interest_call,
                "open_interest_as_of": oi_as_of,
                "open_interest_as_of_source": "saved_local_oi_history",
                "volume": call_volume,
                "implied_volatility": 0.42,
                "delta": 0.48,
                "delta_source": "ibkr_model_greeks",
                "gamma": 0.02,
                "theta": -0.08,
                "vega": 0.22,
                "market_data_type": 1,
                "outside_rth": False,
                "greeks_source": "ibkr_snapshot",
                "source_timestamp": quote_timestamp,
                "quote_observed_at": quote_timestamp,
                "quote_condition": "regular",
                "quote_freshness": "fresh",
                "bid_ask_estimated": False,
                "bid_size": 10,
                "ask_size": 12,
            },
            {
                "contract_key": "2026-06-18::put::175.0000",
                "ticker": "NVDA",
                "conId": 102,
                "localSymbol": "NVDA  260618P00175000",
                "tradingClass": "NVDA",
                "currency": "USD",
                "multiplier": "100",
                "is_adjusted": False,
                "expiration": "2026-06-18",
                "option_type": "put",
                "strike": 175.0,
                "bid": 4.1,
                "ask": 4.3,
                "mid_price": 4.2,
                "market_price": 4.2,
                "open_interest": open_interest_put,
                "open_interest_as_of": oi_as_of,
                "open_interest_as_of_source": "saved_local_oi_history",
                "volume": 40,
                "implied_volatility": 0.41,
                "delta": -0.39,
                "delta_source": "ibkr_model_greeks",
                "gamma": 0.018,
                "theta": -0.07,
                "vega": 0.2,
                "market_data_type": 1,
                "outside_rth": False,
                "greeks_source": "ibkr_snapshot",
                "source_timestamp": quote_timestamp,
                "quote_observed_at": quote_timestamp,
                "quote_condition": "regular",
                "quote_freshness": "fresh",
                "bid_ask_estimated": False,
                "bid_size": 10,
                "ask_size": 12,
            },
        ],
    }


def test_option_flow_history_detects_opening_build_and_bias(tmp_path: Path):
    output_manager = OutputPathManager(str(tmp_path / "output"))
    store = OptionFlowHistoryStore(output_manager)
    previous = _snapshot(100, 300)
    current = _snapshot(220, 280, oi_as_of="2026-05-28T16:00:00-04:00")

    observation = store.build_observation(
        ticker="NVDA",
        timestamp="20260528_100000",
        snapshot=current,
        previous_snapshot=previous,
        source_snapshot_file="snapshot.json",
    )

    call = next(row for row in observation["contracts"] if row["option_type"] == "call")
    summary = observation["summary"]

    assert call["oi_change"] == 120
    assert call["flow_classification"] == "opening_build"
    assert call["opening_ratio_estimate"] == 1.0
    assert call["long_entry_premium"] == 5.2
    assert call["long_entry_premium_source"] == "ask"
    assert call["short_entry_premium"] == 5.0
    assert call["short_entry_premium_source"] == "bid"
    assert summary["comparison_available"] is True
    assert summary["call_opening_build_count"] == 1
    assert summary["directional_bias"] == "bullish"
    assert summary["confidence"] in {"low", "medium"}


def test_option_flow_history_writes_non_finite_values_as_null(tmp_path: Path):
    output_manager = OutputPathManager(str(tmp_path / "output"))
    store = OptionFlowHistoryStore(output_manager)
    path = tmp_path / "output" / "flow.json"

    store._write_json(str(path), {"missing": float("nan"), "nested": [float("inf")]})

    payload = json.loads(
        path.read_text(encoding="utf-8"),
        parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)),
    )
    assert payload == {"missing": None, "nested": [None]}


def test_option_snapshot_store_writes_flow_history_next_to_snapshot(tmp_path: Path):
    output_manager = OutputPathManager(str(tmp_path / "output"))
    store = OptionSnapshotStore(output_manager)
    previous = _snapshot(100, 300)
    current = _snapshot(220, 280, oi_as_of="2026-05-28T16:00:00-04:00")

    store.save_snapshot("NVDA", "20260528_093000", previous)
    store.save_snapshot("NVDA", "20260528_100000", current)

    flow_index = store.flow_history_store.load_index("NVDA")
    latest = store.flow_history_store.load_observation(flow_index[-1]["file_path"])

    assert len(flow_index) == 2
    assert latest is not None
    assert latest["summary"]["comparison_available"] is True
    assert latest["summary"]["directional_bias"] == "bullish"
    assert Path(flow_index[-1]["file_path"]).name == "option_flow_NVDA_20260528_100000.json"


def test_backfill_option_flow_history_is_dry_run_by_default(tmp_path: Path):
    output_manager = OutputPathManager(str(tmp_path / "output"))
    store = OptionSnapshotStore(output_manager)
    previous = _snapshot(100, 300)
    current = _snapshot(220, 280, oi_as_of="2026-05-28T16:00:00-04:00")

    store.get_snapshot_path("NVDA", "20260528_093000")
    store._write_json(store.get_snapshot_path("NVDA", "20260528_093000"), previous)
    store._write_json(store.get_snapshot_path("NVDA", "20260528_100000"), current)
    store._write_json(
        store.get_index_path("NVDA"),
        [
            {
                "timestamp": "20260528_093000",
                "expiration": "2026-06-18",
                "file_path": store.get_snapshot_path("NVDA", "20260528_093000"),
            },
            {
                "timestamp": "20260528_100000",
                "expiration": "2026-06-18",
                "file_path": store.get_snapshot_path("NVDA", "20260528_100000"),
            },
        ],
    )

    summary = backfill_option_flow_history(
        store=store,
        output_dir=str(tmp_path / "output"),
        ticker="NVDA",
        apply=False,
    )

    assert summary["would_write"] == 2
    assert summary["written"] == 0
    assert store.flow_history_store.load_index("NVDA") == []


def test_backfill_option_flow_history_apply_builds_comparable_history(tmp_path: Path):
    output_manager = OutputPathManager(str(tmp_path / "output"))
    store = OptionSnapshotStore(output_manager)
    previous = _snapshot(100, 300)
    current = _snapshot(220, 280, oi_as_of="2026-05-28T16:00:00-04:00")

    store._write_json(store.get_snapshot_path("NVDA", "20260528_093000"), previous)
    store._write_json(store.get_snapshot_path("NVDA", "20260528_100000"), current)
    store._write_json(
        store.get_index_path("NVDA"),
        [
            {
                "timestamp": "20260528_093000",
                "expiration": "2026-06-18",
                "file_path": store.get_snapshot_path("NVDA", "20260528_093000"),
            },
            {
                "timestamp": "20260528_100000",
                "expiration": "2026-06-18",
                "file_path": store.get_snapshot_path("NVDA", "20260528_100000"),
            },
        ],
    )

    summary = backfill_option_flow_history(
        store=store,
        output_dir=str(tmp_path / "output"),
        ticker="NVDA",
        apply=True,
    )
    latest = store.flow_history_store.get_last_observation("NVDA")

    assert summary["written"] == 2
    assert latest is not None
    assert latest["summary"]["comparison_available"] is True
    assert latest["summary"]["call_opening_build_count"] == 1


def test_flow_history_downgrades_bias_without_volume_support(tmp_path: Path):
    output_manager = OutputPathManager(str(tmp_path / "output"))
    store = OptionFlowHistoryStore(output_manager)
    previous = _snapshot(100, 300)
    current = _snapshot(
        220,
        280,
        call_volume=0,
        oi_as_of="2026-05-28T16:00:00-04:00",
    )

    observation = store.build_observation(
        ticker="NVDA",
        timestamp="20260528_100000",
        snapshot=current,
        previous_snapshot=previous,
        source_snapshot_file="snapshot.json",
    )

    assert observation["summary"]["directional_bias"] == "bullish"
    assert observation["summary"]["confidence"] == "low"
    assert observation["summary"]["volume_supported_flow_count"] == 0
    assert "lack same-snapshot volume support" in observation["summary"]["confidence_reason"]
    assert any("no same-snapshot volume support" in item for item in observation["summary"]["warnings"])


def test_flow_history_does_not_match_different_contract_identity_at_same_strike(tmp_path: Path):
    store = OptionFlowHistoryStore(OutputPathManager(str(tmp_path / "output")))
    previous = _snapshot(100, 300)
    current = _snapshot(220, 280, oi_as_of="2026-05-28T16:00:00-04:00")
    current["contracts"][0]["conId"] = 999

    observation = store.build_observation(
        "NVDA", "20260528_100000", current, previous_snapshot=previous
    )

    call = next(row for row in observation["contracts"] if row["option_type"] == "call")
    assert call["previous_open_interest"] is None
    assert call["oi_change"] is None
    assert call["flow_classification"] == "no_prior_contract"
    assert observation["summary"]["comparison_available"] is True
    assert observation["summary"]["comparable_contracts"] == 1


def test_flow_history_does_not_match_adjusted_terms_with_same_conid(tmp_path: Path):
    store = OptionFlowHistoryStore(OutputPathManager(str(tmp_path / "output")))
    previous = _snapshot(100, 300)
    current = _snapshot(220, 280, oi_as_of="2026-05-28T16:00:00-04:00")
    current["contracts"][0].update({
        "is_adjusted": True,
        "deliverable": {"shares": 50, "cash": 500},
        "deliverable_status": "present",
    })

    observation = store.build_observation(
        "NVDA", "20260528_100000", current, previous_snapshot=previous
    )

    call = next(row for row in observation["contracts"] if row["option_type"] == "call")
    assert call["previous_open_interest"] is None
    assert call["oi_change"] is None


def test_flow_history_missing_multiplier_prevents_identity_match(tmp_path: Path):
    store = OptionFlowHistoryStore(OutputPathManager(str(tmp_path / "output")))
    previous = _snapshot(100, 300)
    current = _snapshot(220, 280, oi_as_of="2026-05-28T16:00:00-04:00")
    current["contracts"][0].pop("multiplier")

    observation = store.build_observation(
        "NVDA", "20260528_100000", current, previous_snapshot=previous
    )

    call = next(row for row in observation["contracts"] if row["option_type"] == "call")
    assert call["multiplier"] is None
    assert call["multiplier_status"] == "missing"
    assert call["previous_open_interest"] is None
    assert call["oi_change"] is None


def test_flow_history_missing_delta_is_unscored_and_has_no_direction(tmp_path: Path):
    store = OptionFlowHistoryStore(OutputPathManager(str(tmp_path / "output")))
    previous = _snapshot(100, 300)
    current = _snapshot(220, 280, oi_as_of="2026-05-28T16:00:00-04:00")
    current["contracts"][0]["delta"] = None

    observation = store.build_observation(
        "NVDA", "20260528_100000", current, previous_snapshot=previous
    )

    call = next(row for row in observation["contracts"] if row["option_type"] == "call")
    assert call["flow_classification"] == "opening_build"
    assert call["flow_score"] is None
    assert observation["summary"]["directional_bias"] is None
    assert observation["summary"]["confidence"] is None
    assert observation["summary"]["directional_status"] == "unavailable"


def test_flow_history_rejects_future_or_same_time_previous_snapshot(tmp_path: Path):
    store = OptionFlowHistoryStore(OutputPathManager(str(tmp_path / "output")))
    current = _snapshot(220, 280, oi_as_of="2026-05-28T16:00:00-04:00")
    same_time = _snapshot(100, 300, oi_as_of="2026-05-28T16:00:00-04:00")
    future = _snapshot(100, 300, oi_as_of="2026-05-29T16:00:00-04:00")

    for previous in (same_time, future):
        observation = store.build_observation(
            "NVDA", "20260528_100000", current, previous_snapshot=previous
        )
        assert observation["metadata"]["previous_snapshot_status"] != "verified_earlier"
        assert observation["summary"]["comparison_available"] is False


def test_flow_history_rejects_previous_snapshot_for_other_ticker_or_expiry(tmp_path: Path):
    store = OptionFlowHistoryStore(OutputPathManager(str(tmp_path / "output")))
    current = _snapshot(220, 280, oi_as_of="2026-05-28T16:00:00-04:00")
    wrong_ticker = _snapshot(100, 300)
    wrong_ticker["metadata"]["ticker"] = "AAPL"
    wrong_expiry = _snapshot(100, 300)
    wrong_expiry["market_context"]["expiration_date"] = "2026-06-19"

    for previous in (wrong_ticker, wrong_expiry):
        observation = store.build_observation(
            "NVDA", "20260528_100000", current, previous_snapshot=previous
        )
        assert observation["metadata"]["previous_snapshot_status"] != "verified_earlier"
        assert observation["summary"]["comparison_available"] is False


def test_flow_history_ignores_duplicate_contract_identities(tmp_path: Path):
    store = OptionFlowHistoryStore(OutputPathManager(str(tmp_path / "output")))
    previous = _snapshot(100, 300)
    current = _snapshot(220, 280, oi_as_of="2026-05-28T16:00:00-04:00")
    current["contracts"].append(dict(current["contracts"][0]))

    observation = store.build_observation(
        "NVDA", "20260528_100000", current, previous_snapshot=previous
    )
    calls = [row for row in observation["contracts"] if row["option_type"] == "call"]

    assert len(calls) == 2
    assert all(row["previous_open_interest"] is None for row in calls)
    assert all(row["oi_change"] is None for row in calls)


def test_snapshot_store_preserves_contract_identity_multiplier_and_entry_side(tmp_path: Path):
    store = OptionSnapshotStore(OutputPathManager(str(tmp_path / "output")))
    normalized = store._normalize_contract(_snapshot(100, 300)["contracts"][0], option_type="call")

    assert normalized["conId"] == 101
    assert normalized["multiplier"] == 100
    assert normalized["multiplier_status"] == "valid"
    assert normalized["is_adjusted"] is False
    assert normalized["long_entry_premium"] == 5.2
    assert normalized["long_entry_premium_source"] == "ask"
    assert normalized["short_entry_premium"] == 5.0
    assert normalized["short_entry_premium_source"] == "bid"


def test_flow_history_withholds_entry_premium_without_verified_fresh_sized_quote(tmp_path: Path):
    store = OptionFlowHistoryStore(OutputPathManager(str(tmp_path / "output")))
    snapshot = _snapshot(100, 300)
    snapshot["contracts"][0]["bid_ask_estimated"] = True

    observation = store.build_observation("NVDA", "20260528_100000", snapshot)
    call = next(row for row in observation["contracts"] if row["option_type"] == "call")

    assert call["long_entry_premium"] is None
    assert call["long_entry_premium_source"] is None
    assert call["short_entry_premium"] is None
    assert call["short_entry_premium_source"] is None
