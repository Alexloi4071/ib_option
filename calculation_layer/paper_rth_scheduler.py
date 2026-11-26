"""Deterministic scheduler for read-only Paper RTH snapshot collection."""
from datetime import datetime, time
from typing import Any, Callable, Dict, Iterable
from pathlib import Path
import json
import math
import os
import tempfile


def _json_safe(value: Any) -> Any:
    """Normalize provider values before strict JSON persistence."""
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if hasattr(value, "item") and not isinstance(value, (str, bytes)):
        try:
            return _json_safe(value.item())
        except (TypeError, ValueError):
            pass
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if hasattr(value, "isoformat") and callable(value.isoformat):
        try:
            return value.isoformat()
        except (TypeError, ValueError):
            pass
    return value

def collect_due_snapshots(*, tickers: Iterable[str], now: datetime, collector: Callable[..., Dict[str, Any]], rth_start: time = time(9, 30), rth_end: time = time(16, 0), analysis_id_prefix: str = "rth") -> Dict[str, Any]:
    """Collect one snapshot per ticker only during the configured RTH window."""
    in_rth = rth_start <= now.time() <= rth_end
    result = {"status": "collected" if in_rth else "skipped_outside_rth", "captured": [], "errors": [], "read_only": True}
    if not in_rth:
        return result
    for ticker in dict.fromkeys(str(item).upper() for item in (tickers or []) if item):
        try:
            result["captured"].append(collector(
                ticker=ticker,
                analysis_id=f"{analysis_id_prefix}_{ticker}_{now:%Y%m%d_%H%M%S}",
                collection_reason="scheduled_rth_snapshot",
            ))
        except Exception as exc:
            result["errors"].append({"ticker": ticker, "error": str(exc)})
    return result

def save_collection_batch(batch: Dict[str, Any], path: str | Path) -> str:
    """Persist a collection batch with an atomic replace."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f"{target.stem}_", suffix=".tmp", dir=str(target.parent))
    try:
        serialized = json.dumps(
            _json_safe(batch or {}),
            indent=2,
            ensure_ascii=False,
            allow_nan=False,
        )
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(serialized)
            handle.write("\n")
        os.replace(temporary, target)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return str(target)

def load_collection_batch(path: str | Path) -> Dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))

def merge_collection_batches(batches: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    """Merge persisted daily batches without silently duplicating observations."""
    batches = list(batches or [])
    captured = []
    errors = []
    seen = set()
    duplicates = []
    forecast_records = {}
    forecast_duplicates = []
    for batch in batches or []:
        if not isinstance(batch, dict):
            continue
        errors.extend(list(batch.get("errors") or []))
        for forecast in (batch.get('forecast_validation') or {}).get('records') or []:
            if not isinstance(forecast, dict) or not forecast.get('prediction_id'):
                continue
            identity = forecast['prediction_id']
            if identity in forecast_records:
                forecast_duplicates.append(identity)
                continue
            forecast_records[identity] = forecast
        for item in batch.get("captured") or []:
            if not isinstance(item, dict):
                continue
            analysis_id = str(item.get("analysis_id") or "")
            if analysis_id and analysis_id in seen:
                duplicates.append(analysis_id)
                continue
            if analysis_id:
                seen.add(analysis_id)
            captured.append(item)
    return {"status": "merged", "captured": captured, "errors": errors,
            "duplicate_analysis_ids": duplicates, "read_only": True,
            'forecast_validation': {'records': list(forecast_records.values()),
                                    'duplicate_prediction_ids': forecast_duplicates},
            "batch_count": sum(1 for batch in (batches or []) if isinstance(batch, dict))}

def default_batch_path(root: str | Path, *, when: datetime | None = None) -> Path:
    stamp = (when or datetime.now()).strftime("%Y%m%d")
    return Path(root) / "paper_rth" / f"collection_{stamp}.json"

def collect_and_save_due_snapshots(*, tickers: Iterable[str], now: datetime, collector: Callable[..., Dict[str, Any]], output_root: str | Path, **kwargs: Any) -> Dict[str, Any]:
    """Collect the due snapshots and persist the daily batch atomically by contract."""
    result = collect_due_snapshots(tickers=tickers, now=now, collector=collector, **kwargs)
    path = default_batch_path(output_root, when=now)
    result["batch_path"] = save_collection_batch(result, path)
    return result
