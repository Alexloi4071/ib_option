"""Module 67: fixed-sample validation report for recommendation improvements."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from output_layer.output_manager import write_text_atomic
from calculation_layer.module65_purged_cv_backtester import PurgedCVBacktester
from calculation_layer.module64_meta_labeler import parse_optional_bool
from calculation_layer.module66_probability_calibration import ProbabilityCalibrator


VALIDATION_SCHEMA_VERSION = "recommendation_validation_v1"


class RecommendationValidationReport:
    """Build reproducible validation metrics from labeled feature snapshots."""

    def __init__(self, min_samples: int = 5, n_splits: int = 3, embargo_days: int = 1) -> None:
        self.min_samples = max(1, int(min_samples))
        self.n_splits = max(2, int(n_splits))
        self.embargo_days = max(0, int(embargo_days))

    def load_records_from_output(self, output_dir: str | Path) -> List[Dict[str, Any]]:
        base = Path(output_dir)
        records: List[Dict[str, Any]] = []
        if not base.exists():
            return records

        for index_path in sorted(base.rglob("option_snapshot_index.json")):
            try:
                index_payload = json.loads(index_path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if not isinstance(index_payload, list):
                continue

            for item in index_payload:
                if not isinstance(item, dict):
                    continue
                snapshot_path = item.get("file_path")
                if not snapshot_path:
                    continue
                feature_record = self._load_feature_record(snapshot_path)
                if feature_record:
                    records.append(feature_record)

        return self._dedupe_records(records)

    def build_report(
        self,
        records: List[Dict[str, Any]],
        *,
        sample_id: str = "snapshot_feature_records",
    ) -> Dict[str, Any]:
        all_records = [record for record in records if isinstance(record, dict)]
        labeled = [
            record for record in all_records
            if (record.get("outcome") or {}).get("status") == "labeled"
        ]
        target_labeled = self._target_labeled_records(labeled)
        status = "available" if len(target_labeled) >= self.min_samples else "insufficient_labeled_samples"

        calibration = ProbabilityCalibrator(min_bucket_samples=self.min_samples).fit(target_labeled)
        backtest = PurgedCVBacktester(
            n_splits=self.n_splits,
            embargo_days=self.embargo_days,
        ).evaluate(target_labeled)

        report = {
            "schema_version": VALIDATION_SCHEMA_VERSION,
            "generated_at": datetime.now().isoformat(),
            "sample_id": sample_id,
            "status": status,
            "minimum_required_labeled_samples": self.min_samples,
            "interpretation_notice": (
                "Validation metrics describe their recorded target labels. "
                "Underlying-price labels do not measure option-contract P/L, fills, or a trading win rate."
            ),
            "sample": {
                "total_records": len(all_records),
                "labeled_records": len(labeled),
                "target_labeled_records": len(target_labeled),
                "unlabeled_records": len(all_records) - len(labeled),
                "tickers": sorted({str(record.get("ticker")) for record in all_records if record.get("ticker")}),
                "date_range": self._date_range(all_records),
                "label_methods": self._label_method_counts(labeled),
                "target_label_methods": self._label_method_counts(target_labeled),
            },
            "label_quality": self._label_quality(labeled, target_labeled),
            "baseline_definition": {
                "previous_baseline": "heuristic confidence proxy and rule-engine outputs captured in feature records",
                "current_system": "feature records with EV, surface, event, execution-quality, rule-source, and calibration context",
                "limitation": (
                    "This report compares measurable snapshot features and labels. It cannot replay code from an "
                    "older commit unless old-engine records are supplied. Calibration Brier and curves are "
                    "in-sample descriptive diagnostics; the purged-CV harness reports temporal holdout outcomes "
                    "but does not train or score a predictive probability model."
                ),
            },
            "metrics": {
                "strategy_precision": self._strategy_precision(target_labeled),
                "strike_ranking_hit_rate": self._strike_ranking_hit_rate(target_labeled),
                "expiry_choice_quality": self._expiry_choice_quality(labeled),
                "ev_rank_correlation": self._ev_rank_correlation(target_labeled),
                "event_window_forecast_error": self._event_window_forecast_error(labeled),
                "execution_quality_false_positive_control": self._execution_quality_false_positive_control(target_labeled),
                "calibrated_confidence_quality": self._calibrated_confidence_quality(target_labeled, calibration),
            },
            "purged_cv_backtest": backtest,
            "calibration_model": calibration,
            "out_of_sample_calibration": calibration.get("out_of_sample_diagnostics"),
            "improvement_summary": {},
            "regressions": [],
            "unknowns": [],
        }
        report["improvement_summary"] = self._build_improvement_summary(report)
        report["regressions"] = self._detect_regressions(report)
        report["unknowns"] = self._unknowns(report)
        return report

    def write_report(self, report: Dict[str, Any], output_path: str | Path) -> str:
        path = Path(output_path)
        if path.suffix.lower() == ".json":
            write_text_atomic(path, json.dumps(report, indent=2, ensure_ascii=False) + "\n")
        else:
            write_text_atomic(path, self.format_markdown(report))
        return str(path)

    def format_markdown(self, report: Dict[str, Any]) -> str:
        sample = report.get("sample") or {}
        metrics = report.get("metrics") or {}
        lines = [
            "# Book-System Validation Report",
            "",
            f"> Interpretation: {report.get('interpretation_notice')}",
            "",
            f"Schema: `{report.get('schema_version')}`",
            f"Status: `{report.get('status')}`",
            f"Sample: `{report.get('sample_id')}`",
            "",
            "## Sample",
            "",
            f"- Total records: {sample.get('total_records')}",
            f"- Labeled records: {sample.get('labeled_records')}",
            f"- Target-labeled records: {sample.get('target_labeled_records')}",
            f"- Unlabeled records: {sample.get('unlabeled_records')}",
            f"- Tickers: {', '.join(sample.get('tickers') or []) or 'N/A'}",
            f"- Date range: {self._format_range(sample.get('date_range'))}",
            "",
            "## Label Quality",
            "",
            f"- Status: {(report.get('label_quality') or {}).get('status')}",
            f"- Methods: {self._format_counts((report.get('label_quality') or {}).get('label_methods'))}",
            f"- Target methods: {self._format_counts((report.get('label_quality') or {}).get('target_label_methods'))}",
            f"- Warning count: {len((report.get('label_quality') or {}).get('warnings') or [])}",
            "",
            "## Metrics",
            "",
        ]
        for key, value in metrics.items():
            lines.append(f"- {key}: {self._metric_summary(value)}")

        lines.extend(["", "## Improvement Summary", ""])
        for key, value in (report.get("improvement_summary") or {}).items():
            lines.append(f"- {key}: {value}")

        lines.extend(["", "## Regressions", ""])
        regressions = report.get("regressions") or []
        if regressions:
            lines.extend(f"- {item}" for item in regressions)
        else:
            lines.append("- None detected from available labeled records.")

        lines.extend(["", "## Unknowns", ""])
        unknowns = report.get("unknowns") or []
        if unknowns:
            lines.extend(f"- {item}" for item in unknowns)
        else:
            lines.append("- None.")

        lines.extend(
            [
                "",
                "## Limitations",
                "",
                f"- {(report.get('baseline_definition') or {}).get('limitation')}",
                "- Live IBKR paper runs can verify data plumbing, but improvement claims require labeled historical outcomes.",
                "",
            ]
        )
        return "\n".join(lines)

    def _load_feature_record(self, snapshot_path: Any) -> Optional[Dict[str, Any]]:
        path = Path(str(snapshot_path))
        if not path.exists():
            return None
        try:
            snapshot = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return None
        if not isinstance(snapshot, dict):
            return None
        record = snapshot.get("feature_record")
        return record if isinstance(record, dict) else None

    @staticmethod
    def _dedupe_records(records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        deduped: Dict[Tuple[Any, Any, Any], Dict[str, Any]] = {}
        for record in records:
            key = (
                record.get("ticker"),
                record.get("analysis_timestamp"),
                record.get("selected_strategy"),
            )
            deduped[key] = record
        return sorted(deduped.values(), key=lambda item: str(item.get("analysis_timestamp") or ""))

    @staticmethod
    def _date_range(records: List[Dict[str, Any]]) -> Dict[str, Optional[str]]:
        timestamps = sorted(str(record.get("analysis_timestamp") or "") for record in records if record.get("analysis_timestamp"))
        return {
            "start": timestamps[0] if timestamps else None,
            "end": timestamps[-1] if timestamps else None,
        }

    @staticmethod
    def _target_labeled_records(records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        return [
            record for record in records
            if parse_optional_bool((record.get("outcome") or {}).get("strategy_suitable")) is not None
        ]

    @staticmethod
    def _label_method_counts(records: List[Dict[str, Any]]) -> Dict[str, int]:
        counts: Dict[str, int] = {}
        for record in records:
            method = str((record.get("outcome") or {}).get("label_method") or "unknown")
            counts[method] = counts.get(method, 0) + 1
        return dict(sorted(counts.items()))

    def _label_quality(
        self,
        labeled: List[Dict[str, Any]],
        target_labeled: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        target_methods = self._label_method_counts(target_labeled)
        warnings = []
        target_count = len(target_labeled)
        if target_count < 50:
            warnings.append(
                "Target-labeled sample is below the practical 50-record threshold; treat metrics as workflow/bootstrap checks."
            )
        if target_count < 200:
            warnings.append(
                "Target-labeled sample is below 200 records; calibration buckets remain rough guidance."
            )
        target_method_set = set(target_methods)
        if target_methods and target_method_set.issubset({"auto_underlying"}):
            warnings.append(
                "All validation targets use underlying-price labels only; option quotes, spreads, fills, slippage, assignment, and multi-leg payoff are not replayed."
            )
        elif "option_quote_replay" in target_method_set:
            warnings.append(
                "Some validation targets use saved option quote replay; these still do not prove actual broker fills or assignment outcomes."
            )
        if not target_methods:
            warnings.append("No labeled records contain strategy_suitable targets.")
        return {
            "status": "bootstrap" if warnings else "empirical",
            "label_methods": self._label_method_counts(labeled),
            "target_label_methods": target_methods,
            "warnings": warnings,
        }

    @staticmethod
    def _strategy_precision(records: List[Dict[str, Any]]) -> Dict[str, Any]:
        values = [
            suitable
            for record in records
            if (suitable := parse_optional_bool((record.get("outcome") or {}).get("strategy_suitable"))) is not None
        ]
        return {
            "status": "available" if values else "unavailable",
            "sample_count": len(values),
            "value": round(sum(1 for value in values if value) / len(values), 6) if values else None,
        }

    @staticmethod
    def _strike_ranking_hit_rate(records: List[Dict[str, Any]]) -> Dict[str, Any]:
        values = [
            direction
            for record in records
            if record.get("selected_strike") is not None
            and (direction := parse_optional_bool((record.get("outcome") or {}).get("direction_correct"))) is not None
        ]
        return {
            "status": "available" if values else "unavailable",
            "sample_count": len(values),
            "value": round(sum(1 for value in values if value) / len(values), 6) if values else None,
            "definition": "direction_correct for labeled records with a selected strike",
        }

    @staticmethod
    def _expiry_choice_quality(records: List[Dict[str, Any]]) -> Dict[str, Any]:
        known = [
            (record.get("outcome") or {}).get("expiry_quality")
            for record in records
            if str((record.get("outcome") or {}).get("expiry_quality") or "").lower()
            not in {"", "unknown", "not_applicable", "n/a", "na"}
        ]
        if not known:
            return {
                "status": "unavailable",
                "sample_count": 0,
                "value": None,
                "definition": "share of labeled records with positive expiry_quality",
            }
        positive = sum(1 for value in known if str(value).lower() in {"good", "correct", "suitable", "positive"})
        return {
            "status": "available",
            "sample_count": len(known),
            "value": round(positive / len(known), 6),
            "distribution": {str(value): known.count(value) for value in sorted(set(known))},
        }

    @staticmethod
    def _ev_rank_correlation(records: List[Dict[str, Any]]) -> Dict[str, Any]:
        pairs = []
        for record in records:
            pnl = RecommendationValidationReport._safe_float((record.get("outcome") or {}).get("realized_pnl"))
            ev = RecommendationValidationReport._extract_selected_ev(record)
            if pnl is not None and ev is not None:
                pairs.append((ev, pnl))
        if len(pairs) < 3:
            return {
                "status": "insufficient_samples",
                "sample_count": len(pairs),
                "value": None,
                "definition": "Spearman rank correlation of selected EV proxy versus realized P/L",
            }
        return {
            "status": "available",
            "sample_count": len(pairs),
            "value": round(RecommendationValidationReport._spearman(pairs), 6),
            "definition": "Spearman rank correlation of selected EV proxy versus realized P/L",
        }

    @staticmethod
    def _event_window_forecast_error(records: List[Dict[str, Any]]) -> Dict[str, Any]:
        errors = []
        for record in records:
            outcome = record.get("outcome") or {}
            event_outcome = outcome.get("event_window_outcome") or {}
            if not isinstance(event_outcome, dict):
                continue
            actual = RecommendationValidationReport._safe_float(event_outcome.get("actual_move_percent"))
            expected = RecommendationValidationReport._safe_float(event_outcome.get("expected_move_percent"))
            if actual is not None and expected is not None:
                errors.append(abs(actual - expected))
        return {
            "status": "available" if errors else "unavailable",
            "sample_count": len(errors),
            "mean_abs_error": round(sum(errors) / len(errors), 6) if errors else None,
        }

    @staticmethod
    def _execution_quality_false_positive_control(records: List[Dict[str, Any]]) -> Dict[str, Any]:
        gated = []
        false_positive_blocked = 0
        for record in records:
            final_rec = ((record.get("features") or {}).get("final_recommendation") or {})
            outcome = record.get("outcome") or {}
            gate_status = final_rec.get("execution_gate_status")
            if gate_status in {"blocked", "fallback", "demoted"}:
                gated.append(record)
                if parse_optional_bool(outcome.get("strategy_suitable")) is False:
                    false_positive_blocked += 1
        return {
            "status": "available" if gated else "unavailable",
            "sample_count": len(gated),
            "blocked_false_positive_count": false_positive_blocked,
            "blocked_false_positive_rate": (
                round(false_positive_blocked / len(gated), 6)
                if gated else None
            ),
            "definition": "unsuitable labeled outcomes among execution-gated recommendations",
        }

    @staticmethod
    def _calibrated_confidence_quality(
        records: List[Dict[str, Any]],
        calibration: Dict[str, Any],
    ) -> Dict[str, Any]:
        diagnostics = (calibration or {}).get("diagnostics") or {}
        raw_points = []
        calibrated_points = []
        for record in records:
            suitable = parse_optional_bool((record.get("outcome") or {}).get("strategy_suitable"))
            if suitable is None:
                continue
            final_rec = ((record.get("features") or {}).get("final_recommendation") or {})
            confidence = ProbabilityCalibrator._normalize_confidence(final_rec.get("confidence"))
            raw_prob = ProbabilityCalibrator.DEFAULT_PRIORS.get(confidence, ProbabilityCalibrator.DEFAULT_PRIORS["Low"])
            calibrated_prob = RecommendationValidationReport._safe_float(final_rec.get("calibrated_probability"))
            if calibrated_prob is None:
                calibrated_prob = RecommendationValidationReport._safe_float(
                    ((calibration.get("buckets") or {}).get(confidence) or {}).get("calibrated_probability")
                )
            outcome = 1.0 if suitable else 0.0
            raw_points.append((raw_prob, outcome))
            if calibrated_prob is not None:
                calibrated_points.append((calibrated_prob, outcome))

        raw_brier = RecommendationValidationReport._brier(raw_points)
        calibrated_brier = RecommendationValidationReport._brier(calibrated_points)
        improvement = None
        if raw_brier is not None and calibrated_brier is not None:
            improvement = round(raw_brier - calibrated_brier, 6)
        return {
            "status": diagnostics.get("status", "unavailable"),
            "evaluation_method": diagnostics.get("evaluation_method", "in_sample_descriptive"),
            "out_of_sample_validated": False,
            "sample_count": len(raw_points),
            "raw_heuristic_brier": raw_brier,
            "calibrated_brier": calibrated_brier,
            "brier_improvement": improvement,
            "calibration_curve": diagnostics.get("calibration_curve", []),
        }

    @staticmethod
    def _build_improvement_summary(report: Dict[str, Any]) -> Dict[str, Any]:
        metrics = report.get("metrics") or {}
        oos_cal = metrics.get("out_of_sample_calibration") or {}
        summary = {
            "overall": (
                "measurable_bootstrap"
                if report.get("status") == "available"
                and ((report.get("label_quality") or {}).get("status") == "bootstrap")
                else ("measurable" if report.get("status") == "available" else "insufficient labeled sample")
            ),
            "calibration": "CALIBRATION_GATE_NOT_MET",
            "execution_quality": "unknown",
            "ev_ranking": "unknown",
        }
        # H-25: Verdict must be driven by out-of-sample calibration, never in-sample Brier.
        if oos_cal.get("status") == "available" and oos_cal.get("brier_improvement") is not None:
            oos_improvement = float(oos_cal["brier_improvement"])
            suffix = (
                "_on_bootstrap_labels"
                if (report.get("label_quality") or {}).get("status") == "bootstrap"
                else ""
            )
            base = "improved" if oos_improvement > 0 else ("regressed" if oos_improvement < 0 else "unchanged")
            summary["calibration"] = f"{base}{suffix}"
        execution = metrics.get("execution_quality_false_positive_control") or {}
        if execution.get("status") == "available":
            summary["execution_quality"] = (
                f"blocked {execution.get('blocked_false_positive_count')} unsuitable gated recommendation(s)"
            )
        ev = metrics.get("ev_rank_correlation") or {}
        if ev.get("value") is not None:
            summary["ev_ranking"] = f"rank correlation {ev.get('value')}"
        return summary

    @staticmethod
    def _detect_regressions(report: Dict[str, Any]) -> List[str]:
        regressions = []
        oos_cal = ((report.get("metrics") or {}).get("out_of_sample_calibration") or {})
        oos_improvement = oos_cal.get("brier_improvement") if oos_cal.get("status") == "available" else None
        if oos_improvement is not None and oos_improvement < 0:
            regressions.append(
                f"Out-of-sample calibrated confidence Brier score is worse than heuristic baseline by {abs(oos_improvement):.6f}."
            )
        ev = ((report.get("metrics") or {}).get("ev_rank_correlation") or {})
        if ev.get("value") is not None and ev.get("value") < 0:
            regressions.append("EV rank correlation is negative on the labeled sample.")
        return regressions

    @staticmethod
    def _unknowns(report: Dict[str, Any]) -> List[str]:
        unknowns = []
        metrics = report.get("metrics") or {}
        for key, value in metrics.items():
            if isinstance(value, dict) and value.get("status") in {"unavailable", "insufficient_samples"}:
                unknowns.append(f"{key} is {value.get('status')}; more labeled records or outcome fields are required.")
        if report.get("status") != "available":
            unknowns.append("Overall validation sample is below the required target-labeled-record threshold.")
        for item in ((report.get("label_quality") or {}).get("warnings") or []):
            unknowns.append(item)
        return unknowns

    @staticmethod
    def _extract_selected_ev(record: Dict[str, Any]) -> Optional[float]:
        features = record.get("features") or {}
        module22 = features.get("module22") or {}
        scores = module22.get("strategy_scores") or {}
        selected = str(record.get("selected_strategy") or "").lower()
        key_map = {
            "long call": "long_call",
            "long put": "long_put",
            "short call": "short_call",
            "short put": "short_put",
        }
        for label, key in key_map.items():
            if label in selected:
                return RecommendationValidationReport._safe_float(
                    (scores.get(key) or {}).get("expected_value_per_contract")
                )
        values = [
            RecommendationValidationReport._safe_float(payload.get("expected_value_per_contract"))
            for payload in scores.values()
            if isinstance(payload, dict)
        ]
        values = [value for value in values if value is not None]
        return values[0] if values else None

    @staticmethod
    def _safe_float(value: Any) -> Optional[float]:
        if value in (None, ""):
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _brier(points: List[Tuple[float, float]]) -> Optional[float]:
        if not points:
            return None
        return round(sum((prob - outcome) ** 2 for prob, outcome in points) / len(points), 6)

    @staticmethod
    def _spearman(pairs: List[Tuple[float, float]]) -> float:
        x_ranks = RecommendationValidationReport._ranks([item[0] for item in pairs])
        y_ranks = RecommendationValidationReport._ranks([item[1] for item in pairs])
        return RecommendationValidationReport._pearson(list(zip(x_ranks, y_ranks)))

    @staticmethod
    def _ranks(values: List[float]) -> List[float]:
        sorted_pairs = sorted((value, index) for index, value in enumerate(values))
        ranks = [0.0] * len(values)
        cursor = 0
        while cursor < len(sorted_pairs):
            end = cursor
            while end + 1 < len(sorted_pairs) and sorted_pairs[end + 1][0] == sorted_pairs[cursor][0]:
                end += 1
            avg_rank = (cursor + end + 2) / 2.0
            for pos in range(cursor, end + 1):
                ranks[sorted_pairs[pos][1]] = avg_rank
            cursor = end + 1
        return ranks

    @staticmethod
    def _pearson(pairs: List[Tuple[float, float]]) -> float:
        count = len(pairs)
        x_mean = sum(item[0] for item in pairs) / count
        y_mean = sum(item[1] for item in pairs) / count
        numerator = sum((x - x_mean) * (y - y_mean) for x, y in pairs)
        x_den = sum((x - x_mean) ** 2 for x, _ in pairs)
        y_den = sum((y - y_mean) ** 2 for _, y in pairs)
        if x_den <= 0 or y_den <= 0:
            return 0.0
        return numerator / ((x_den * y_den) ** 0.5)

    @staticmethod
    def _metric_summary(value: Any) -> str:
        if not isinstance(value, dict):
            return str(value)
        status = value.get("status", "unknown")
        if value.get("value") is not None:
            return f"{status}, value={value.get('value')}, n={value.get('sample_count')}"
        if value.get("brier_improvement") is not None:
            return (
                f"{status}, raw_brier={value.get('raw_heuristic_brier')}, "
                f"calibrated_brier={value.get('calibrated_brier')}, "
                f"improvement={value.get('brier_improvement')}"
            )
        if value.get("mean_abs_error") is not None:
            return f"{status}, mean_abs_error={value.get('mean_abs_error')}, n={value.get('sample_count')}"
        return f"{status}, n={value.get('sample_count', 0)}"

    @staticmethod
    def _format_range(value: Any) -> str:
        if not isinstance(value, dict):
            return "N/A"
        start = value.get("start") or "N/A"
        end = value.get("end") or "N/A"
        return f"{start} -> {end}"

    @staticmethod
    def _format_counts(value: Any) -> str:
        if not isinstance(value, dict) or not value:
            return "N/A"
        return ", ".join(f"{key}={count}" for key, count in value.items())
