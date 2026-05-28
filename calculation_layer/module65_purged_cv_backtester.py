"""Module 65: purged cross-validation harness for recommendation records."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple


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

            test_start = self._parse_time(test_records[0].get("analysis_timestamp"))
            test_end = self._parse_time(test_records[-1].get("analysis_timestamp"))
            train_records = []
            for item in ordered:
                if item in test_records:
                    continue
                item_time = self._parse_time(item.get("analysis_timestamp"))
                if self._is_purged(item_time, test_start, test_end):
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
                    "test_end": test_records[-1].get("analysis_timestamp"),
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
                    "metrics": metrics,
                }
            )

        return {
            "status": "available" if fold_results else "unavailable",
            "n_splits": self.n_splits,
            "embargo_days": self.embargo_days,
            "folds": fold_results,
            "overall_metrics": self._metrics(all_test_records),
        }

    def _is_purged(
        self,
        item_time: Optional[datetime],
        test_start: Optional[datetime],
        test_end: Optional[datetime],
    ) -> bool:
        if item_time is None or test_start is None or test_end is None:
            return False
        lower = test_start - timedelta(days=self.embargo_days)
        upper = test_end + timedelta(days=self.embargo_days)
        return lower <= item_time <= upper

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
            bool((item.get("outcome") or {}).get("strategy_suitable"))
            for item in labeled
            if (item.get("outcome") or {}).get("strategy_suitable") is not None
        ]
        direction_values = [
            bool((item.get("outcome") or {}).get("direction_correct"))
            for item in labeled
            if (item.get("outcome") or {}).get("direction_correct") is not None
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
            [item for item in records if isinstance(item, dict)],
            key=lambda item: str(item.get("analysis_timestamp") or ""),
        )

    @staticmethod
    def _parse_time(value: Any) -> Optional[datetime]:
        if not value:
            return None
        text = str(value)
        try:
            return datetime.fromisoformat(text)
        except ValueError:
            try:
                return datetime.strptime(text[:10], "%Y-%m-%d")
            except ValueError:
                return None
