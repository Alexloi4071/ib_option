"""Export embedded legacy snapshot feature records into output/feature_store/ with S4-1 tags (S6P-1).

Strictly read-only over source snapshots (never modifies legacy archives).
Clearly tags exported records with `provenance_scope='legacy_backfill'` so
historical snapshots stay separated from new post-H-18 Paper RTH records.
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from calculation_layer.module63_feature_store import (
    FEATURE_SCHEMA_VERSION,
    RecommendationFeatureStore,
)
from output_layer.output_manager import write_text_atomic


def _iter_indexed_snapshots(source_root: Path) -> Iterable[Tuple[str, Path]]:
    if not source_root.exists():
        return
    for index_path in sorted(source_root.rglob("option_snapshot_index.json")):
        ticker = index_path.parents[1].name.upper() if len(index_path.parents) >= 2 else "UNKNOWN"
        try:
            payload = json.loads(index_path.read_text(encoding="utf-8-sig"))
        except Exception:
            continue
        if not isinstance(payload, list):
            continue
        for item in payload:
            if not isinstance(item, dict):
                continue
            fp = item.get("file_path")
            if not fp:
                continue
            snap_path = Path(str(fp))
            if not snap_path.is_absolute():
                snap_path = REPO_ROOT / snap_path
            if snap_path.is_file():
                yield ticker, snap_path


def enrich_legacy_feature_record(record: Dict[str, Any], *, source_file: str) -> Dict[str, Any]:
    """Attach standardized S4-1 tags to a legacy feature_record without fabricating values."""
    out = copy.deepcopy(record)
    features = out.get("features") or {}
    market = features.get("market_context") or {}
    final_rec = features.get("final_recommendation") or {}
    m42 = features.get("module42_forecast") or {}
    m47 = features.get("module47_event_vol") or {}
    variance_ratio = (m42.get("components") or {}).get("variance_ratio") if isinstance(m42, dict) else None
    passes_event = m47.get("passes_through_event") if isinstance(m47, dict) else None
    event_flag = "crosses_event" if passes_event is True else ("clear" if passes_event is False else "unavailable")

    tags = RecommendationFeatureStore.classify_record_tags(
        ticker=out.get("ticker"),
        expiration=out.get("selected_expiry") or market.get("expiration_date"),
        dte=market.get("days_to_expiration"),
        strategy=out.get("selected_strategy") or final_rec.get("strategy"),
        strike=out.get("selected_strike"),
        underlying_price=out.get("underlying_price") or market.get("current_price"),
        iv_hv_ratio=variance_ratio,
        event_flag=event_flag,
        technical_direction=final_rec.get("direction"),
        weights_version=(out.get("tags") or {}).get("weights_version"),
        tested_commit=(out.get("tags") or {}).get("tested_commit"),
        quote_provenance=market.get("session_type") or "legacy_snapshot",
    )
    tags["provenance_scope"] = "legacy_backfill"
    tags["source_snapshot"] = source_file
    out["tags"] = tags
    out["schema_version"] = FEATURE_SCHEMA_VERSION
    return out


def export_feature_store(source_root: Path, dest_root: Path, *, limit: int | None = None) -> Dict[str, Any]:
    exported = 0
    skipped = 0
    seen_dest: set[Path] = set()
    labeled = 0
    tickers: set[str] = set()

    for ticker, snap_path in _iter_indexed_snapshots(source_root):
        if limit is not None and exported >= limit:
            break
        try:
            snap = json.loads(snap_path.read_text(encoding="utf-8-sig"))
        except Exception:
            skipped += 1
            continue
        rec = snap.get("feature_record") if isinstance(snap, dict) else None
        if not isinstance(rec, dict) or rec.get("schema_version") != FEATURE_SCHEMA_VERSION:
            skipped += 1
            continue
        enriched = enrich_legacy_feature_record(rec, source_file=snap_path.as_posix())
        rec_ticker = str(enriched.get("ticker") or ticker).upper()
        dest_file = dest_root / "legacy" / rec_ticker / f"{snap_path.stem}.json"
        if dest_file in seen_dest:
            continue
        seen_dest.add(dest_file)
        write_text_atomic(dest_file, json.dumps(enriched, ensure_ascii=False, indent=2) + "\n")
        exported += 1
        tickers.add(rec_ticker)
        if (enriched.get("outcome") or {}).get("status") == "labeled":
            labeled += 1

    return {
        "status": "ok",
        "exported_count": exported,
        "labeled_count": labeled,
        "unlabeled_count": exported - labeled,
        "skipped_count": skipped,
        "ticker_count": len(tickers),
        "tickers": sorted(tickers),
        "dest_root": str(dest_root),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", type=Path, default=Path("output"))
    parser.add_argument("--dest-dir", type=Path, default=Path("output/feature_store"))
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args()
    try:
        summary = export_feature_store(args.source_dir, args.dest_dir, limit=args.limit)
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
