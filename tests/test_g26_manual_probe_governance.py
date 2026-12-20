from __future__ import annotations

import importlib.util
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
PROBES = (
    REPOSITORY_ROOT / "tools" / "manual_probes" / "probe_targeted_monitor.py",
    REPOSITORY_ROOT / "tools" / "manual_probes" / "probe_paper_capabilities.py",
)


@pytest.mark.parametrize("probe_path", PROBES)
def test_importing_probe_does_not_parse_args_or_connect(probe_path):
    spec = importlib.util.spec_from_file_location("manual_ibkr_probe", probe_path)
    module = importlib.util.module_from_spec(spec)

    spec.loader.exec_module(module)

    assert callable(module.main)


@pytest.mark.parametrize("probe_path", PROBES)
def test_probe_requires_explicit_mode_before_connection(probe_path, tmp_path):
    result = subprocess.run(
        [sys.executable, str(probe_path), "--output-dir", str(tmp_path)],
        cwd=REPOSITORY_ROOT,
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )

    assert result.returncode == 2
    assert "--live" in result.stderr
    assert "--paper" in result.stderr
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    ("probe_path", "port"),
    [(probe_path, 4001) for probe_path in PROBES],
)
def test_paper_probe_rejects_live_port_before_connecting(probe_path, port, tmp_path):
    cmd = [
        sys.executable,
        str(probe_path),
        "--paper",
        "--ibkr-port",
        str(port),
        "--output-dir",
        str(tmp_path),
    ]
    if probe_path.name == "probe_targeted_monitor.py":
        cmd.extend(["--expiration", "2027-07-16", "--strike", "200"])
    result = subprocess.run(
        cmd,
        cwd=REPOSITORY_ROOT,
        capture_output=True,
        text=True,
        env={**os.environ, "IBKR_PORT_PAPER": "4002"},
        timeout=10,
        check=False,
    )

    assert result.returncode != 0
    assert "ValueError" in result.stderr
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    ("probe_path", "prefix"),
    [
        (PROBES[0], "targeted_monitor_paper_"),
        (PROBES[1], "paper_capabilities_paper_"),
    ],
)
def test_probe_output_name_includes_mode_and_utc_timestamp(probe_path, prefix, tmp_path):
    spec = importlib.util.spec_from_file_location("manual_ibkr_probe", probe_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    path = module._output_path(str(tmp_path), "paper")

    assert path.parent == tmp_path
    assert re.fullmatch(rf"{prefix}\d{{8}}T\d{{12}}Z\.json", path.name)


def test_large_json_artifacts_keep_original_bytes_in_lfs_and_manifest():
    manifest_path = (
        REPOSITORY_ROOT
        / "output"
        / "verify"
        / "final-fix-v2"
        / "G-26-large-json-manifest.json"
    )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    assert manifest["file_count"] == 8
    assert manifest["total_size_bytes"] == sum(
        row["size_bytes"] for row in manifest["files"]
    )

    for row in manifest["files"]:
        artifact = REPOSITORY_ROOT / row["path"]
        content = artifact.read_bytes()
        pointer = subprocess.run(
            ["git", "show", f":{row['path']}"],
            cwd=REPOSITORY_ROOT,
            capture_output=True,
            check=True,
        ).stdout.decode("ascii")

        assert len(content) == row["size_bytes"]
        assert hashlib.sha256(content).hexdigest() == row["sha256"]
        assert f"oid sha256:{row['sha256']}" in pointer
        assert f"size {row['size_bytes']}" in pointer


def test_virtual_environment_and_hypothesis_cache_are_untracked_but_preserved():
    tracked = subprocess.run(
        ["git", "ls-files", ".hypothesis", "option"],
        cwd=REPOSITORY_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout

    assert tracked == ""
    assert (REPOSITORY_ROOT / ".hypothesis").is_dir()
    assert (REPOSITORY_ROOT / "option").is_dir()
