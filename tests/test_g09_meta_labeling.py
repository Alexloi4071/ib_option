import json
from pathlib import Path

import pandas as pd

from calculation_layer.module21_momentum_filter import MomentumFilter
from calculation_layer.module64_meta_labeler import MetaLabeler
from scripts.label_recommendation_outcomes import find_label_for_record, _atomic_write_json_with_backup


def _record(strategy="Short Put"):
    return {
        "ticker": "AAPL",
        "analysis_timestamp": "2026-01-02T10:00:00",
        "selected_strategy": strategy,
        "underlying_price": 100.0,
    }


def test_short_option_pnl_uses_entry_minus_exit_and_unknown_when_missing():
    labeled = MetaLabeler.label_record(
        _record(), entry_option_price=2.0, exit_option_price=0.5,
        commission_per_contract=0.25, horizon_trading_days=3,
        outcome_end_timestamp="2026-01-07T10:00:00",
    )
    assert labeled["outcome"]["realized_pnl"] == 1.5
    assert labeled["outcome"]["realized_pnl_basis"] == "option_price_short"
    assert labeled["outcome"]["strategy_suitable"] is True
    assert labeled["outcome"]["horizon_complete"] is True

    unknown = MetaLabeler.label_record(_record(), horizon_trading_days=3)
    assert unknown["outcome"]["realized_pnl"] is None
    assert unknown["outcome"]["strategy_suitable"] is None


def test_blank_manual_label_matches_no_snapshot(tmp_path):
    snapshot_path = tmp_path / "output" / "AAPL" / "snapshot.json"
    snapshot_path.parent.mkdir(parents=True)
    snapshot = {"feature_record": _record()}
    assert find_label_for_record([{}], snapshot_path, snapshot, snapshot["feature_record"]) is None


def test_label_write_is_atomic_and_keeps_backup(tmp_path):
    path = tmp_path / "snapshot.json"
    path.write_text('{"version": 1}\n', encoding="utf-8")
    _atomic_write_json_with_backup(path, {"version": 2})
    assert json.loads(path.read_text(encoding="utf-8"))["version"] == 2
    assert json.loads(path.with_suffix(".json.bak").read_text(encoding="utf-8"))["version"] == 1


def test_momentum_supplied_history_is_truncated_at_as_of(monkeypatch):
    dates = pd.date_range("2026-01-01", periods=45, freq="D")
    frame = pd.DataFrame({"Close": range(100, 145), "Volume": [1000] * 45}, index=dates)
    seen = {}
    original = MomentumFilter._calculate_price_momentum
    def capture(self, bounded):
        seen["last"] = bounded.index.max()
        return original(self, bounded)
    monkeypatch.setattr(MomentumFilter, "_calculate_price_momentum", capture)
    MomentumFilter().calculate("AAPL", historical_data=frame, as_of_date="2026-01-30")
    assert seen["last"] == pd.Timestamp("2026-01-30")
