from __future__ import annotations

import json
from pathlib import Path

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
    return {
        "metadata": {
            "ticker": "NVDA",
            "generated_at": "2026-05-28T10:00:00",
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
                "expiration": "2026-06-18",
                "option_type": "call",
                "strike": 185.0,
                "bid": 5.0,
                "ask": 5.2,
                "mid_price": 5.1,
                "market_price": 5.1,
                "open_interest": open_interest_call,
                "open_interest_as_of": oi_as_of,
                "open_interest_as_of_source": "saved_local_oi_history",
                "volume": call_volume,
                "implied_volatility": 0.42,
                "delta": 0.48,
                "gamma": 0.02,
                "theta": -0.08,
                "vega": 0.22,
                "market_data_type": 1,
                "outside_rth": False,
                "greeks_source": "ibkr_snapshot",
            },
            {
                "contract_key": "2026-06-18::put::175.0000",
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
                "gamma": 0.018,
                "theta": -0.07,
                "vega": 0.2,
                "market_data_type": 1,
                "outside_rth": False,
                "greeks_source": "ibkr_snapshot",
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
