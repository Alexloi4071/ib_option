"""Versioned loader for externalized option scoring weights (S2-2 / Stage 4)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict

_REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_WEIGHTS_PATH = _REPO_ROOT / "config" / "scoring_weights_v1.json"

_REQUIRED_STRATEGIES = ("long_call", "long_put", "short_call", "short_put")


def load_scoring_weights(path: str | Path | None = None) -> Dict[str, Any]:
    """Load and validate a versioned scoring weights JSON file.

    Fails loudly with ValueError on missing required sections instead of
    silently substituting invented numbers.
    """
    target = Path(path) if path is not None else DEFAULT_WEIGHTS_PATH
    if not target.is_file():
        raise ValueError(f"Scoring weights file not found: {target}")
    payload = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("Scoring weights payload must be a JSON object")
    if not str(payload.get("weights_version") or "").strip():
        raise ValueError("Scoring weights missing weights_version")
    profiles = payload.get("delta_profiles")
    if not isinstance(profiles, dict) or any(s not in profiles for s in _REQUIRED_STRATEGIES):
        raise ValueError("Scoring weights missing required strategy delta_profiles")
    for strategy in _REQUIRED_STRATEGIES:
        band = profiles[strategy]
        for key in ("ideal_min", "ideal_max", "workable_min", "workable_max"):
            val = band.get(key)
            if not isinstance(val, (int, float)) or not (0.0 < float(val) <= 1.0):
                raise ValueError(f"Invalid delta profile {strategy}.{key}: {val}")
    if not isinstance(payload.get("environment_thresholds"), dict):
        raise ValueError("Scoring weights missing environment_thresholds")
    if not isinstance(payload.get("layer2_component_weights"), dict):
        raise ValueError("Scoring weights missing layer2_component_weights")
    return payload
