"""Module 65: purged cross-validation harness for recommendation records."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from calculation_layer.module64_meta_labeler import parse_optional_bool


class PurgedCVBacktester:
    """Small deterministic purged-CV evaluator for labeled feature records."""

    def __init__(self, n_splits: int = 3, embargo_days: int = 1) -> None:
        self.n_splits = max(2, int(n_splits))
        self.embargo_days = max(0, int(embargo_days))

    def split(self, records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        ordered = self._ordered_records(records)
        if not ordered:
            return []

        fold_size = max(1, len(ordered) // self.n_splits)
        folds = []
        for fold_index in range(self.n_splits):
            start = fold_index * fold_size
            end = len(ordered) if fold_index == self.n_splits - 1 else min(len(ordered), start + fold_size)
            test_records = ordered[start:end]
            if not test_records:
                continue

            test_intervals = [self._record_interval(item) for item in test_records]
            test_starts = [start for start, _end in test_intervals if start is not None]
            test_ends = [end if end is not None else start_time for start_time, end in test_intervals]
            test_ends = [value for value in test_ends if value is not None]
            test_start = min(test_starts) if test_starts else None
            test_end = max(test_ends) if test_ends else None
            unknown_test_intervals = sum(
                1 for start_time, end_time in test_intervals
                if start_time is None or end_time is None
            )
            train_records = []
            purged_overlap_count = 0
            purged_unknown_interval_count = 0
            for item in ordered:
                if item in test_records:
                    continue
                item_start, item_end = self._record_interval(item)
                if item_start is None or item_end is None:
                    purged_unknown_interval_count += 1
                    continue
                if self._is_purged(item_start, item_end, test_start, test_end):
                    purged_overlap_count += 1
                    continue
                train_records.append(item)

            folds.append(
                {
                    "fold": fold_index + 1,
                    "train": train_records,
                    "test": test_records,
                    "train_count": len(train_records),
                    "test_count": len(test_records),
                    "test_start": test_records[0].get("analysis_timestamp"),
                    "test_end": test_end.isoformat() if test_end else test_records[-1].get("analysis_timestamp"),
                    "test_label_interval_unknown_count": unknown_test_intervals,
                    "purged_overlapping_label_intervals": purged_overlap_count,
                    "purged_unknown_train_intervals": purged_unknown_interval_count,
                }
            )
        return folds

    def evaluate(self, records: List[Dict[str, Any]]) -> Dict[str, Any]:
        folds = self.split(records)
        fold_results = []
        all_test_records: List[Dict[str, Any]] = []
        for fold in folds:
            test_records = fold["test"]
            all_test_records.extend(test_records)
            metrics = self._metrics(test_records)
            fold_results.append(
                {
                    "fold": fold["fold"],
                    "train_count": fold["train_count"],
                    "test_count": fold["test_count"],
                    "test_start": fold["test_start"],
                    "test_end": fold["test_end"],
                    "test_label_interval_unknown_count": fold["test_label_interval_unknown_count"],
                    "purged_overlapping_label_intervals": fold["purged_overlapping_label_intervals"],
                    "purged_unknown_train_intervals": fold["purged_unknown_train_intervals"],
                    "metrics": metrics,
                }
            )

        return {
            "status": "available" if fold_results else "unavailable",
            "evaluation_scope": "descriptive_temporal_holdout_outcomes",
            "predictive_model_evaluated": False,
            "out_of_sample_probability_validation": False,
            "excluded_invalid_timestamp_count": sum(
                1 for item in records
                if isinstance(item, dict)
                and PurgedCVBacktester._parse_time(item.get("analysis_timestamp")) is None
            ),
            "n_splits": self.n_splits,
            "embargo_days": self.embargo_days,
            "folds": fold_results,
            "overall_metrics": self._metrics(all_test_records),
        }

    def _is_purged(
        self,
        item_start: Optional[datetime],
        item_end: Optional[datetime],
        test_start: Optional[datetime],
        test_end: Optional[datetime],
    ) -> bool:
        if item_start is None or item_end is None:
            return True
        if test_start is None or test_end is None:
            return True
        lower = test_start - timedelta(days=self.embargo_days)
        upper = test_end + timedelta(days=self.embargo_days)
        return item_start <= upper and item_end >= lower

    @classmethod
    def _record_interval(cls, record: Dict[str, Any]) -> Tuple[Optional[datetime], Optional[datetime]]:
        """Return the observation-to-outcome interval used for purging.

        Prefer an explicit outcome end. If only the documented trading-day
        horizon is available, use two calendar days per session as a
        conservative holiday/weekend-aware approximation. Unknown intervals
        are excluded from training rather than silently treated as point data.
        """
        start = cls._parse_time(record.get("analysis_timestamp"))
        if start is None:
            return None, None
        outcome = record.get("outcome") or {}
        explicit_end = cls._parse_time(outcome.get("outcome_end_timestamp"))
        if explicit_end is not None:
            return start, max(start, explicit_end)
        try:
            horizon = int(outcome.get("horizon_trading_days") or 0)
        except (TypeError, ValueError):
            horizon = 0
        if horizon > 0:
            return start, start + timedelta(days=2 * horizon)
        return start, None

    @staticmethod
    def _metrics(records: List[Dict[str, Any]]) -> Dict[str, Any]:
        labeled = [
            item for item in records
            if ((item.get("outcome") or {}).get("status") == "labeled")
        ]
        if not labeled:
            return {
                "sample_count": 0,
                "precision": None,
                "mean_realized_pnl": None,
                "direction_accuracy": None,
                "ev_rank_correlation_ready": False,
            }

        suitable_values = [
            suitable
            for item in labeled
            if (suitable := parse_optional_bool((item.get("outcome") or {}).get("strategy_suitable"))) is not None
        ]
        direction_values = [
            direction
            for item in labeled
            if (direction := parse_optional_bool((item.get("outcome") or {}).get("direction_correct"))) is not None
        ]
        pnl_values = [
            float((item.get("outcome") or {}).get("realized_pnl"))
            for item in labeled
            if (item.get("outcome") or {}).get("realized_pnl") is not None
        ]
        return {
            "sample_count": len(labeled),
            "precision": (
                round(sum(1 for value in suitable_values if value) / len(suitable_values), 6)
                if suitable_values else None
            ),
            "mean_realized_pnl": (
                round(sum(pnl_values) / len(pnl_values), 6)
                if pnl_values else None
            ),
            "direction_accuracy": (
                round(sum(1 for value in direction_values if value) / len(direction_values), 6)
                if direction_values else None
            ),
            "ev_rank_correlation_ready": len(labeled) >= 5,
        }

    @staticmethod
    def _ordered_records(records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        return sorted(
            [
                item for item in records
                if isinstance(item, dict)
                and PurgedCVBacktester._parse_time(item.get("analysis_timestamp")) is not None
            ],
            key=lambda item: PurgedCVBacktester._parse_time(item.get("analysis_timestamp")) or datetime.min,
        )

    @staticmethod
    def _parse_time(value: Any) -> Optional[datetime]:
        if not value:
            return None
        text = str(value)
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            try:
                parsed = datetime.strptime(text[:10], "%Y-%m-%d")
            except ValueError:
                return None
        if parsed.tzinfo is not None:
            parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
        return parsed
