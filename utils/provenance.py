"""Artifact provenance & SHA-256 verification helpers (H-13)."""

from __future__ import annotations

import hashlib
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional


def compute_file_sha256(path: str | Path) -> str:
    """Return lowercase hex SHA-256 digest of a file."""
    target = Path(path)
    digest = hashlib.sha256()
    with target.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def current_git_commit(repo_root: str | Path | None = None) -> Optional[str]:
    """Return current HEAD commit SHA or None if git is unavailable."""
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(repo_root) if repo_root else None,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        commit = proc.stdout.strip()
        return commit if proc.returncode == 0 and commit else None
    except Exception:
        return None


def build_artifact_provenance(
    artifact_path: str | Path,
    *,
    command: Optional[str] = None,
    run_log: Optional[str] = None,
    tested_commit: Optional[str] = None,
) -> Dict[str, Any]:
    """Build a verifiable provenance header containing SHA-256 and commit metadata."""
    target = Path(artifact_path)
    return {
        "schema_version": "artifact_provenance_v1",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "tested_commit": tested_commit or current_git_commit(),
        "command": command,
        "run_log": run_log,
        "artifact_path": str(target),
        "sha256": compute_file_sha256(target) if target.is_file() else None,
    }


def verify_artifact_sha256(path: str | Path, expected_sha256: str) -> bool:
    """Return True iff the file exists and its SHA-256 matches ``expected_sha256``."""
    target = Path(path)
    if not target.is_file() or not expected_sha256:
        return False
    return compute_file_sha256(target) == str(expected_sha256).strip().lower()
