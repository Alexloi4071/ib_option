"""Module 66: empirical probability calibration for recommendation confidence."""

from __future__ import annotations

from math import sqrt
from typing import Any, Dict, List, Optional, Tuple

from calculation_layer.module64_meta_labeler import parse_optional_bool


class ProbabilityCalibrator:
    """Calibrate heuristic confidence using labeled historical feature records."""

    DEFAULT_PRIORS = {
        "High": 0.62,
        "Medium": 0.52,
        "Low": 0.42,
    }
    CONFIDENCE_ORDER = ["Low", "Medium", "High"]

    def __init__(self, min_bucket_samples: int = 5, isotonic_min_samples: int = 30) -> None:
        self.min_bucket_samples = max(1, int(min_bucket_samples))
        self.isotonic_min_samples = max(self.min_bucket_samples, int(isotonic_min_samples))

    def fit(self, records: List[Dict[str, Any]]) -> Dict[str, Any]:
        buckets: Dict[str, List[bool]] = {"High": [], "Medium": [], "Low": []}
        for record in records:
            confidence = self._extract_confidence(record)
            suitable = self._extract_strategy_suitable(record)
            parsed_suitable = parse_optional_bool(suitable)
            if confidence in buckets and parsed_suitable is not None:
                buckets[confidence].append(parsed_suitable)

        total_labeled = sum(len(outcomes) for outcomes in buckets.values())
        calibration = {
            "status": "available" if total_labeled else "unavailable",
            "model_name": "reliability_bucket_calibrator_v1",
            "min_bucket_samples": self.min_bucket_samples,
            "isotonic_min_samples": self.isotonic_min_samples,
            "labeled_sample_count": total_labeled,
            "buckets": {},
            "warnings": [],
            "diagnostic_scope": "in_sample_descriptive",
            "out_of_sample_validated": False,
        }
        if not total_labeled:
            calibration["warnings"].append(
                "No labeled historical recommendation records are available; confidence remains heuristic."
            )

        for confidence in self.CONFIDENCE_ORDER:
            outcomes = buckets[confidence]
            sample_count = len(outcomes)
            if sample_count >= self.min_bucket_samples:
                probability = sum(1 for item in outcomes if item) / sample_count
                source = "empirical_bucket"
            else:
                probability = None
                source = "unavailable"
                if total_labeled:
                    calibration["warnings"].append(
                        f"{confidence} confidence bucket has only {sample_count} labeled samples; "
                        "calibrated probability is unavailable."
                    )
            calibration["buckets"][confidence] = {
                "sample_count": sample_count,
                "observed_success_rate": (
                    round(sum(1 for item in outcomes if item) / sample_count, 6)
                    if sample_count
                    else None
                ),
                "raw_confidence_probability": self.DEFAULT_PRIORS[confidence],
                "calibrated_probability": (
                    round(probability, 6) if probability is not None else None
                ),
                "confidence_interval": self._wilson_interval(outcomes),
                "source": source,
            }

        if total_labeled >= self.isotonic_min_samples:
            self._apply_isotonic_adjustment(calibration)

        calibration["diagnostics"] = self.build_diagnostics(records, calibration)
        calibration["out_of_sample_diagnostics"] = self.evaluate_chronological_oos(records)
        return calibration

    def evaluate_chronological_oos(
        self,
        records: List[Dict[str, Any]],
        *,
        train_fraction: float = 0.7,
    ) -> Dict[str, Any]:
        """Evaluate out-of-sample Brier score by fitting on earlier records and scoring later records."""
        usable = [
            rec for rec in records
            if self._extract_confidence(rec) in self.CONFIDENCE_ORDER
            and parse_optional_bool(self._extract_strategy_suitable(rec)) is not None
        ]
        if len(usable) < max(4, self.min_bucket_samples + 1):
            return {
                "status": "insufficient_samples",
                "train_sample_count": 0,
                "oos_sample_count": 0,
                "oos_brier_score": None,
                "raw_oos_brier_score": None,
            }
        usable.sort(key=lambda r: str(r.get("analysis_timestamp") or r.get("timestamp") or r.get("date") or ""))
        split_idx = max(1, min(len(usable) - 1, int(round(len(usable) * float(train_fraction)))))
        train_records = usable[:split_idx]
        test_records = usable[split_idx:]
        buckets: Dict[str, List[bool]] = {"High": [], "Medium": [], "Low": []}
        for rec in train_records:
            conf = self._extract_confidence(rec)
            ok = parse_optional_bool(self._extract_strategy_suitable(rec))
            if conf in buckets and ok is not None:
                buckets[conf].append(ok)
        cal_sq_err: List[float] = []
        raw_sq_err: List[float] = []
        for rec in test_records:
            conf = self._extract_confidence(rec)
            ok = parse_optional_bool(self._extract_strategy_suitable(rec))
            if conf not in buckets or ok is None:
                continue
            y = 1.0 if ok else 0.0
            raw_p = self.DEFAULT_PRIORS[conf]
            raw_sq_err.append((raw_p - y) ** 2)
            if len(buckets[conf]) >= self.min_bucket_samples:
                cal_p = sum(1 for item in buckets[conf] if item) / len(buckets[conf])
                cal_sq_err.append((cal_p - y) ** 2)
        return {
            "status": "available" if cal_sq_err else "insufficient_bucket_samples",
            "diagnostic_scope": "chronological_holdout_oos",
            "train_sample_count": len(train_records),
            "oos_sample_count": len(test_records),
            "oos_calibrated_scored_count": len(cal_sq_err),
            "oos_brier_score": round(sum(cal_sq_err) / len(cal_sq_err), 6) if cal_sq_err else None,
            "raw_oos_brier_score": round(sum(raw_sq_err) / len(raw_sq_err), 6) if raw_sq_err else None,
        }

    def calibrate_recommendation(
        self,
        recommendation: Dict[str, Any],
        calibration_model: Optional[Dict[str, Any]],
    ) -> Dict[str, Any]:
        rec = dict(recommendation or {})
        confidence = self._normalize_confidence(rec.get("confidence"))
        model = calibration_model or {}
        model_status = model.get("status") or "unavailable"

        rec["heuristic_confidence"] = confidence
        rec["raw_confidence_probability"] = self.DEFAULT_PRIORS.get(confidence, self.DEFAULT_PRIORS["Low"])

        if model_status in {"disabled", "unavailable"}:
            rec["calibrated_probability"] = None
            rec["calibration_sample_count"] = 0
            rec["calibration_source"] = model_status
            rec["calibration_status"] = model_status
            rec["calibration_confidence_interval"] = None
            rec["calibration_warning"] = (
                "Calibration disabled; confidence remains heuristic."
                if model_status == "disabled"
                else "No labeled historical records available; confidence remains heuristic."
            )
            return rec

        bucket = ((model.get("buckets") or {}).get(confidence) or {})
        if not bucket:
            bucket = {
                "sample_count": 0,
                "calibrated_probability": None,
                "source": "unavailable",
            }

        rec["calibrated_probability"] = bucket.get("calibrated_probability")
        rec["calibration_sample_count"] = bucket.get("sample_count", 0)
        rec["calibration_source"] = bucket.get("source", "unavailable")
        rec["calibration_confidence_interval"] = bucket.get("confidence_interval")
        rec["calibration_status"] = (
            "calibrated"
            if bucket.get("source") in {"empirical_bucket", "isotonic_bucket"}
            and bucket.get("calibrated_probability") is not None
            else "unavailable"
        )
        if rec["calibration_status"] == "unavailable":
            rec["calibration_warning"] = (
                f"Only {rec['calibration_sample_count']} labeled samples in the "
                f"{confidence} bucket; calibrated probability is unavailable."
            )
        return rec

    @classmethod
    def calibrate_recommendations(
        cls,
        recommendations: List[Dict[str, Any]],
        calibration_model: Optional[Dict[str, Any]],
        *,
        min_bucket_samples: int = 5,
    ) -> List[Dict[str, Any]]:
        calibrator = cls(min_bucket_samples=min_bucket_samples)
        return [
            calibrator.calibrate_recommendation(item, calibration_model)
            for item in recommendations
            if isinstance(item, dict)
        ]

    def build_diagnostics(
        self,
        records: List[Dict[str, Any]],
        calibration_model: Optional[Dict[str, Any]],
    ) -> Dict[str, Any]:
        model = calibration_model or {}
        points: List[Tuple[str, float, bool]] = []
        for record in records:
            suitable = self._extract_strategy_suitable(record)
            if suitable is None:
                continue
            confidence = self._extract_confidence(record)
            bucket = ((model.get("buckets") or {}).get(confidence) or {})
            probability = self._safe_float(bucket.get("calibrated_probability"))
            if probability is None:
                continue
            points.append((confidence, probability, suitable))

        if not points:
            return {
                "status": "unavailable",
                "sample_count": 0,
                "brier_score": None,
                "calibration_curve": [],
            }

        curve = []
        for confidence in self.CONFIDENCE_ORDER:
            confidence_points = [point for point in points if point[0] == confidence]
            if not confidence_points:
                continue
            observed = sum(1 for _, _, outcome in confidence_points if outcome) / len(confidence_points)
            predicted = sum(probability for _, probability, _ in confidence_points) / len(confidence_points)
            bucket = ((model.get("buckets") or {}).get(confidence) or {})
            curve.append(
                {
                    "confidence": confidence,
                    "sample_count": len(confidence_points),
                    "mean_predicted_probability": round(predicted, 6),
                    "observed_success_rate": round(observed, 6),
                    "source": bucket.get("source", "unavailable"),
                }
            )

        n_total = len(points)
        brier_mean = sum((probability - (1.0 if outcome else 0.0)) ** 2 for _, probability, outcome in points) / n_total
        base_rate = sum(1.0 for _, _, outcome in points if outcome) / n_total
        uncertainty = base_rate * (1.0 - base_rate)
        reliability = 0.0
        resolution = 0.0
        for row in curve:
            weight = row["sample_count"] / n_total
            p_k = row["mean_predicted_probability"]
            o_k = row["observed_success_rate"]
            reliability += weight * (p_k - o_k) ** 2
            resolution += weight * (o_k - base_rate) ** 2
        brier_skill_score = (1.0 - brier_mean / uncertainty) if uncertainty > 0 else None
        out_of_sample = bool(model.get("out_of_sample_validated", False))
        calibration_verdict = (
            "calibrated_oos"
            if (out_of_sample and n_total >= self.isotonic_min_samples)
            else "not_calibrated"
        )
        return {
            "status": "available",
            "evaluation_method": "in_sample_descriptive",
            "out_of_sample_validated": out_of_sample,
            "calibration_verdict": calibration_verdict,
            "sample_count": n_total,
            "base_rate": round(base_rate, 6),
            "brier_score": round(brier_mean, 6),
            "murphy_decomposition": {
                "reliability": round(reliability, 6),
                "resolution": round(resolution, 6),
                "uncertainty": round(uncertainty, 6),
                "brier_check": round(reliability - resolution + uncertainty, 6),
                "brier_skill_score": round(brier_skill_score, 6) if brier_skill_score is not None else None,
            },
            "calibration_curve": curve,
        }

    @staticmethod
    def _extract_confidence(record: Dict[str, Any]) -> str:
        features = record.get("features") or {}
        final_rec = features.get("final_recommendation") or {}
        confidence = final_rec.get("confidence")
        return ProbabilityCalibrator._normalize_confidence(confidence)

    @staticmethod
    def _extract_strategy_suitable(record: Dict[str, Any]) -> Optional[bool]:
        outcome = record.get("outcome") or {}
        return parse_optional_bool(outcome.get("strategy_suitable"))

    @staticmethod
    def _normalize_confidence(value: Any) -> str:
        text = str(value or "").strip().lower()
        if text == "high":
            return "High"
        if text == "medium":
            return "Medium"
        if text == "low":
            return "Low"
        return None

    @staticmethod
    def _safe_float(value: Any) -> Optional[float]:
        if value in (None, ""):
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _wilson_interval(outcomes: List[bool]) -> Optional[Dict[str, float]]:
        sample_count = len(outcomes)
        if not sample_count:
            return None
        z = 1.96
        successes = sum(1 for item in outcomes if item)
        phat = successes / sample_count
        denominator = 1.0 + (z * z / sample_count)
        centre = phat + (z * z / (2 * sample_count))
        margin = z * sqrt((phat * (1.0 - phat) + (z * z / (4 * sample_count))) / sample_count)
        lower = max(0.0, (centre - margin) / denominator)
        upper = min(1.0, (centre + margin) / denominator)
        return {"lower": round(lower, 6), "upper": round(upper, 6)}

    def _apply_isotonic_adjustment(self, calibration: Dict[str, Any]) -> None:
        empirical = []
        for index, confidence in enumerate(self.CONFIDENCE_ORDER):
            bucket = (calibration.get("buckets") or {}).get(confidence) or {}
            if bucket.get("source") == "empirical_bucket":
                empirical.append(
                    {
                        "index": index,
                        "confidence": confidence,
                        "probability": float(bucket.get("calibrated_probability")),
                        "weight": max(1, int(bucket.get("sample_count") or 0)),
                    }
                )
        if len(empirical) < 2:
            return

        blocks = [
            {
                "start": item["index"],
                "end": item["index"],
                "weight": item["weight"],
                "value": item["probability"],
                "labels": [item["confidence"]],
            }
            for item in empirical
        ]
        cursor = 0
        while cursor < len(blocks) - 1:
            if blocks[cursor]["value"] <= blocks[cursor + 1]["value"]:
                cursor += 1
                continue
            left = blocks[cursor]
            right = blocks[cursor + 1]
            merged_weight = left["weight"] + right["weight"]
            merged_value = (
                (left["value"] * left["weight"]) + (right["value"] * right["weight"])
            ) / merged_weight
            blocks[cursor : cursor + 2] = [
                {
                    "start": left["start"],
                    "end": right["end"],
                    "weight": merged_weight,
                    "value": merged_value,
                    "labels": left["labels"] + right["labels"],
                }
            ]
            cursor = max(0, cursor - 1)

        for block in blocks:
            for confidence in block["labels"]:
                bucket = calibration["buckets"][confidence]
                bucket["raw_empirical_probability"] = bucket["calibrated_probability"]
                bucket["calibrated_probability"] = round(block["value"], 6)
                bucket["source"] = "isotonic_bucket"
