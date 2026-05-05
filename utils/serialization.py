import json
import math
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd


def _sanitize_string(value: str) -> str:
    """Normalize strings so UTF-8 export will not fail on lone surrogates."""
    if not isinstance(value, str):
        value = str(value)
    return value.encode("utf-8", "replace").decode("utf-8")


def _is_missing_scalar(obj: Any) -> bool:
    if obj is pd.NA or obj is pd.NaT:
        return True
    try:
        result = pd.isna(obj)
    except Exception:
        return False
    return isinstance(result, (bool, np.bool_)) and bool(result)


def _convert_key(key: Any) -> str:
    """Convert non-string dictionary keys into JSON-safe strings."""
    if key is None:
        return "null"
    converted = convert_to_serializable(key)
    if isinstance(converted, (dict, list)):
        return json.dumps(converted, ensure_ascii=False, sort_keys=True)
    return _sanitize_string(converted)


def convert_to_serializable(obj: Any) -> Any:
    """Recursively convert values into strict JSON-safe objects."""
    if isinstance(obj, dict):
        return {_convert_key(k): convert_to_serializable(v) for k, v in obj.items()}
    elif isinstance(obj, (list, tuple, set)):
        return [convert_to_serializable(v) for v in obj]
    elif isinstance(obj, bytes):
        return obj.decode("utf-8", "replace")
    elif isinstance(obj, str):
        return _sanitize_string(obj)
    elif isinstance(obj, pd.Timestamp):
        return obj.isoformat()
    elif isinstance(obj, (datetime, date)):
        return obj.isoformat()
    elif isinstance(obj, Path):
        return str(obj)
    elif isinstance(obj, Decimal):
        return None if not obj.is_finite() else float(obj)
    elif isinstance(obj, (np.integer, np.int64, np.int32)):
        return int(obj)
    elif isinstance(obj, (np.floating, np.float64, np.float32)):
        if np.isnan(obj) or np.isinf(obj):
            return None
        return float(obj)
    elif isinstance(obj, float):
        if math.isnan(obj) or math.isinf(obj):
            return None
        return obj
    elif isinstance(obj, (np.bool_, bool)):
        return bool(obj)
    elif isinstance(obj, np.ndarray):
        return convert_to_serializable(obj.tolist())
    elif isinstance(obj, pd.DataFrame):
        return convert_to_serializable(obj.to_dict(orient="records"))
    elif isinstance(obj, pd.Series):
        return convert_to_serializable(obj.to_dict())
    elif _is_missing_scalar(obj):
        return None
    elif obj is None:
        return None
    else:
        return obj


class CustomJSONEncoder(json.JSONEncoder):
    """JSON encoder that sanitizes objects before dump()/dumps()."""

    def default(self, obj):
        converted = convert_to_serializable(obj)
        if converted is not obj:
            return converted
        return super().default(obj)

    def encode(self, obj):
        return super().encode(convert_to_serializable(obj))

    def iterencode(self, obj, _one_shot=False):
        return super().iterencode(convert_to_serializable(obj), _one_shot)
