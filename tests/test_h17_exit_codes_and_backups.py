import subprocess
import sys
from pathlib import Path

from output_layer.output_manager import write_text_atomic


def test_h17_backup_existing_preserves_prior_bak_with_timestamp(tmp_path):
    target = tmp_path / "data.json"
    write_text_atomic(target, "v1\n", backup_existing=True)
    write_text_atomic(target, "v2\n", backup_existing=True)
    write_text_atomic(target, "v3\n", backup_existing=True)
    assert target.read_text(encoding="utf-8") == "v3\n"
    assert Path(str(target) + ".bak").read_text(encoding="utf-8") == "v2\n"
    timestamped = sorted(tmp_path.glob("data.json.*.bak"))
    assert len(timestamped) == 1
    assert timestamped[0].read_text(encoding="utf-8") == "v1\n"


def test_h17_probe_provider_connectivity_runs_without_pythonpath():
    # Must import output_layer cleanly even when invoked directly from repo root without PYTHONPATH.
    proc = subprocess.run(
        [sys.executable, "scripts/probe_provider_connectivity.py", "--help"],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert proc.returncode == 0
    assert "--ibkr-mode" in proc.stdout


def test_h17_probe_targeted_monitor_rejects_expired_contract():
    proc = subprocess.run(
        [sys.executable, "tools/manual_probes/probe_targeted_monitor.py",
         "--paper", "--expiration", "2020-01-17", "--strike", "100"],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert proc.returncode == 2
    assert "expired" in proc.stderr.lower()
