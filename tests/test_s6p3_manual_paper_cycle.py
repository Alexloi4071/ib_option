import json
import subprocess
import sys
from pathlib import Path


def test_s6p3_manual_cycle_offline_end_to_end(tmp_path):
    src = tmp_path / "out"
    tdir = src / "AAPL" / "json"
    tdir.mkdir(parents=True)
    snap = tdir / "snap1.json"
    snap.write_text(json.dumps({
        "feature_record": {
            "schema_version": "recommendation_feature_v1",
            "ticker": "AAPL",
            "selected_strategy": "Long Call",
            "selected_expiry": "2027-03-19",
            "selected_strike": 200.0,
            "underlying_price": 190.0,
            "features": {"market_context": {"days_to_expiration": 45}},
            "outcome": {"status": "unlabeled"},
        }
    }), encoding="utf-8")
    (tdir / "option_snapshot_index.json").write_text(json.dumps([{"file_path": str(snap)}]), encoding="utf-8")

    store = tmp_path / "store"
    props = tmp_path / "props"
    proc = subprocess.run(
        [sys.executable, "scripts/run_manual_paper_cycle.py", "--offline",
         "--source-dir", str(src), "--store-dir", str(store), "--proposal-dir", str(props)],
        capture_output=True, text=True, timeout=30, check=False,
    )
    assert proc.returncode == 0
    payload = json.loads(proc.stdout)
    assert payload["status"] == "ok"
    assert len(list(props.glob("weights_proposal_*.json"))) == 1
    assert len(list(props.glob("review_report_*.md"))) == 1


def test_s6p3_manual_cycle_paper_rejects_live_port(tmp_path):
    proc = subprocess.run(
        [sys.executable, "scripts/run_manual_paper_cycle.py", "--paper", "--ibkr-port", "4001",
         "--source-dir", str(tmp_path), "--store-dir", str(tmp_path / "s"), "--proposal-dir", str(tmp_path / "p")],
        capture_output=True, text=True, timeout=15, check=False,
    )
    assert proc.returncode == 2
