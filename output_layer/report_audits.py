"""Independent consistency checks for report inputs and option data.

These checks reconcile fields and provenance. They do not certify a model's
probabilities as empirical win rates or replace the independent payoff audit.
"""

from __future__ import annotations

import copy
import math
from datetime import date
from typing import Any

from calculation_layer.report_formula_audit import audit_option_candidates


def _records(value: Any) -> list[dict]:
    if value is None:
        return []
    if hasattr(value, "to_dict"):
        try:
            value = value.to_dict("records")
        except Exception:
            return []
    if not isinstance(value, list):
        return []
    return [row for row in value if isinstance(row, dict)]


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return result if math.isfinite(result) else None


def _expiration(row: dict) -> str | None:
    value = row.get("expiration") or row.get("expiration_date") or row.get("contract_expiration")
    return str(value)[:10] if value else None


def _candidate_identity(row: dict) -> tuple[str, str | None, float | None]:
    strategy = str(row.get("strategy") or row.get("strategy_key") or "").lower()
    return strategy, _expiration(row), _number(row.get("strike"))


def _candidate_rows(calculations: dict) -> list[dict]:
    comparison = calculations.get("option_candidate_comparison") or {}
    return _records(comparison.get("candidates")) if isinstance(comparison, dict) else []


def _has_timestamp_value(value: Any) -> bool:
    """Return True only for real non-empty, non-NaN timestamp values."""
    if value is None or isinstance(value, bool):
        return False
    if isinstance(value, float):
        return math.isfinite(value)
    text = str(value).strip().lower()
    return text not in {"", "none", "null", "nan", "nat", "unavailable"}


def _contract_value_audit(raw_data: dict) -> tuple[dict, list[str]]:
    chain = raw_data.get("option_chain") or {}
    if not isinstance(chain, dict):
        chain = {}
    rows = [row for side in ("calls", "puts") for row in _records(chain.get(side))]
    counts = {
        "contracts_checked": len(rows),
        "iv_percent_decimal_pairs": 0,
        "iv_conversion_mismatches": 0,
        "greek_unit_mismatches": 0,
        "greek_unit_unverified": 0,
        "greeks_source_lineage_issues": 0,
        "source_timestamp_count": 0,
        "observation_timestamp_count": 0,
    }
    mismatches: list[dict] = []
    for index, row in enumerate(rows):
        percent = _number(row.get("implied_volatility_percent"))
        if percent is None:
            raw_iv_alt = _number(row.get("impliedVolatility"))
            # FIX-05: impliedVolatility from IBKR/normalized rows can already be decimal (<= 5.0);
            # only treat it as percentage when strictly > 5.0 so decimal rows are not divided by 100.
            if raw_iv_alt is not None and raw_iv_alt > 5.0:
                percent = raw_iv_alt
        decimal = _number(row.get("implied_volatility_decimal"))
        if decimal is None:
            decimal = _number(row.get("implied_volatility"))
            if decimal is not None and decimal > 5.0:
                decimal = None
        if percent is not None and decimal is not None:
            counts["iv_percent_decimal_pairs"] += 1
            if abs(percent / 100.0 - decimal) > 0.005:
                counts["iv_conversion_mismatches"] += 1
                mismatches.append({"row": index, "field": "iv_percent_decimal", "percent": percent, "decimal": decimal})

        theta_unit = str(row.get("theta_unit") or (row.get("calculation_metadata") or {}).get("greeks_unit", {}).get("theta") or "").lower()
        if 'unverified' in theta_unit or row.get('theta_day_count_basis') == 'unverified':
            counts['greek_unit_unverified'] += 1
        elif theta_unit and 'theta' in row and not any(
            unit in theta_unit for unit in ('calendar day', 'trading day', 'per year')
        ):
            counts["greek_unit_mismatches"] += 1
            mismatches.append({"row": index, "field": "theta_unit", "value": theta_unit})
        vega_unit = str(row.get("vega_unit") or (row.get("calculation_metadata") or {}).get("greeks_unit", {}).get("vega") or "").lower()
        if vega_unit and ("1%" in vega_unit or "one percent" in vega_unit) and "volatility point" not in vega_unit:
            counts["greek_unit_mismatches"] += 1
            mismatches.append({"row": index, "field": "vega_unit", "value": vega_unit})

        effective = row.get("greeks_source_effective") or row.get("greeks_source")
        raw_status = row.get("greeks_source_raw_status")
        calculated = row.get("greeks_were_calculated") is True
        local_effective = str(effective or "").lower() in {"local_calculator_fallback", "self_calculated", "local_model"}
        raw_missing = row.get("raw_greeks_missing_fields") or []
        if calculated and not local_effective:
            counts["greeks_source_lineage_issues"] += 1
            mismatches.append({"row": index, "field": "greeks_source_lineage", "effective": effective, "calculated": True})
        elif raw_status == "provider_values_available" and raw_missing and local_effective:
            counts["greeks_source_lineage_issues"] += 1
            mismatches.append({"row": index, "field": "greeks_source_lineage", "raw_status": raw_status, "raw_missing_fields": raw_missing})
        elif raw_status == "provider_fields_missing" and not row.get("greeks_source_raw"):
            counts["greeks_source_lineage_issues"] += 1
            mismatches.append({"row": index, "field": "greeks_source_lineage", "raw_status": raw_status, "raw_source": None})

        if _has_timestamp_value(row.get("source_timestamp")) or _has_timestamp_value(row.get("source_timestamp_utc")):
            counts["source_timestamp_count"] += 1
        if _has_timestamp_value(row.get("quote_observed_at")) or _has_timestamp_value(row.get("observed_at")):
            counts["observation_timestamp_count"] += 1

    warnings = []
    if counts["iv_conversion_mismatches"]:
        warnings.append(f"IV percent/decimal conversion mismatch on {counts['iv_conversion_mismatches']} contract rows")
    if counts["greek_unit_mismatches"]:
        warnings.append(f"Greek unit metadata mismatch on {counts['greek_unit_mismatches']} fields")
    if counts['greek_unit_unverified']:
        warnings.append(f"{counts['greek_unit_unverified']} 張合約的 Theta 日基準未經提供者核實，不可視為單位驗收通過。")
    if counts["greeks_source_lineage_issues"]:
        warnings.append(f"Greeks source lineage is inconsistent on {counts['greeks_source_lineage_issues']} contract rows")
    result = {
        "status": (
            "UNAVAILABLE"
            if not rows
            else "WARN" if mismatches or counts['greek_unit_unverified'] else "PASS"
        ),
        "counts": counts,
        "mismatches": mismatches,
        "evidence_scope": "saved contract values only; empty input is unavailable",
    }
    return result, warnings


def _option_data_audit(calculations: dict, raw_data: dict) -> tuple[dict, list[str]]:
    chain = raw_data.get("option_chain") or {}
    chain = chain if isinstance(chain, dict) else {}
    rows_by_side = {side: _records(chain.get(side)) for side in ("calls", "puts")}
    coverage = ((calculations.get("module22_optimal_strike") or {}).get("coverage_audit") or {})
    mismatches: list[dict] = []
    checks: list[str] = []
    warnings: list[str] = []
    expected_counts: dict[str, dict] = {}

    for side in ("calls", "puts"):
        rows = rows_by_side[side]
        asof_count = sum(
            _has_timestamp_value(row.get("open_interest_as_of"))
            or _has_timestamp_value(row.get("openInterestAsOf"))
            for row in rows
        )
        expected_counts[side] = {"contract_rows": len(rows), "open_interest_as_of_count": asof_count}
        side_coverage = coverage.get(side) or {}
        stated = side_coverage.get("open_interest_as_of_count")
        inferred = int(side_coverage.get("open_interest_as_of_inferred_count") or 0)
        # Compare provider-only timestamps apples-to-apples against raw saved rows.
        provider_stated = (int(stated) - inferred) if stated is not None else None
        if provider_stated is not None and provider_stated != asof_count:
            mismatch = {
                "field": "open_interest_as_of_count",
                "reported_field": f"coverage_audit.{side}.open_interest_as_of_count",
                "expected_from_contract_rows": asof_count,
                "reported": stated,
                "inferred": inferred,
            }
            mismatches.append(mismatch)
            warnings.append(
                f"{mismatch['reported_field']} reports {stated} ({inferred} inferred); saved contract rows contain {asof_count} provider as-of timestamps"
            )
        elif rows:
            checks.append(f"{side} open-interest as-of count matches saved provider timestamps ({asof_count}; inferred={inferred})")

    quality = chain.get("option_chain_quality") or {}
    if quality.get("open_interest_as_of_count") is not None:
        expected = sum(item["open_interest_as_of_count"] for item in expected_counts.values())
        if int(quality["open_interest_as_of_count"]) != expected:
            mismatches.append({
                "field": "option_chain_quality.open_interest_as_of_count",
                "expected_from_contract_rows": expected,
                "reported": quality["open_interest_as_of_count"],
            })
            warnings.append(
                "option_chain_quality.open_interest_as_of_count disagrees with saved contract timestamps"
            )

    all_rows = rows_by_side["calls"] + rows_by_side["puts"]
    option_audit = {
        "status": (
            "UNAVAILABLE"
            if not all_rows
            else "WARN" if mismatches else "PASS"
        ),
        "source_contract_counts": {"selected_expiration": len(all_rows), **expected_counts},
        "checks": checks,
        "mismatches": mismatches,
    }
    contract_audit, contract_warnings = _contract_value_audit(raw_data)
    option_audit["contract_value_audit"] = contract_audit
    warnings.extend(contract_warnings)
    if contract_audit["status"] == "UNAVAILABLE" and not all_rows and not mismatches:
        option_audit["status"] = "UNAVAILABLE"
    elif contract_audit["status"] != "PASS":
        option_audit["status"] = "WARN"
    return option_audit, warnings


def _cross_model_probability_audit(calculations: dict) -> tuple[dict, list[str]]:
    module22 = calculations.get("module22_optimal_strike") or {}
    candidates = _candidate_rows(calculations)
    rows: list[dict] = []
    warnings: list[str] = []
    for strategy in ("long_call", "long_put", "short_call", "short_put"):
        section = module22.get(strategy) or {}
        ranked = section.get("top_recommendations") or []
        if not ranked:
            continue
        ranked_candidate = ranked[0]
        ranked_identity = (strategy, _expiration(ranked_candidate), _number(ranked_candidate.get("strike")))
        match = next((candidate for candidate in candidates if _candidate_identity(candidate) == ranked_identity), None)
        if match is None:
            continue
        model_pop = _number(ranked_candidate.get("win_probability"))
        contract_pop = _number(match.get("probability_of_profit_at_expiry"))
        model_touch = _number(ranked_candidate.get("probability_of_touch_strike"))
        contract_touch = _number(match.get("probability_of_touch_strike"))
        pop_diff = round(abs(model_pop - contract_pop), 10) if model_pop is not None and contract_pop is not None else None
        touch_diff = round(abs(model_touch - contract_touch), 10) if model_touch is not None and contract_touch is not None else None
        assumptions = match.get("model_assumptions") or {}
        bias = ranked_candidate.get("probability_direction_bias")
        strength = _number(ranked_candidate.get("probability_direction_strength"))
        direction_match = (
            (bias is None or str(bias).lower() == str(assumptions.get("direction_bias") or "").lower())
            and (strength is None or _number(assumptions.get("direction_strength")) is None
                 or abs(strength - _number(assumptions.get("direction_strength"))) <= 1e-6)
        )
        status = "model_difference" if (pop_diff is not None and pop_diff >= 0.05) or (touch_diff is not None and touch_diff >= 0.05) else "aligned_estimate"
        rows.append({
            "strategy": strategy,
            "expiration": ranked_identity[1],
            "strike": ranked_identity[2],
            "probability_difference_absolute": pop_diff,
            "touch_probability_difference_absolute": touch_diff,
            "direction_inputs_match": direction_match,
            "status": status,
            "model22_probability_definition": ranked_candidate.get("probability_definition"),
            "comparator_probability_definition": (calculations.get("option_candidate_comparison") or {}).get("scope", {}).get("probability_field_definitions", {}).get("probability_of_profit_at_expiry"),
        })
        if status == "model_difference":
            warnings.append(f"Cross-model probability estimates materially differ for {strategy} {ranked_identity[1]} strike {ranked_identity[2]}: POP difference={pop_diff or 0.0}, touch difference={touch_diff or 0.0}; direction inputs match={direction_match}; both values are uncalibrated estimates and require volatility, premium, and model-input review")
    note = "Module 22 is a heuristic strike-ranking model and the option comparator is a contractual payoff model. The main pipeline shares market direction inputs; volatility, premium, and model details may still differ. Neither value is a calibrated historical win-rate observation."
    status = "UNAVAILABLE" if not rows else ("WARN" if warnings else "PASS")
    return {"status": status, "rows": rows, "note": note}, warnings


def _expiration_window_audit(summary: dict, calculations: dict) -> tuple[dict, list[str]]:
    selection = summary.get("expiration_selection") or {}
    comparison = calculations.get("option_candidate_comparison") or {}
    scope = comparison.get("scope") or {}
    coverage = comparison.get("coverage") or {}
    candidates = _candidate_rows(calculations)
    expirations = scope.get("expiration_dates") or coverage.get("requested_expirations") or []
    expirations = list(dict.fromkeys(str(value)[:10] for value in expirations if value))
    selected = selection.get("selected_expiration") or summary.get("expiration_date")
    mode = selection.get("mode")
    explicit = (
        mode in {"explicit_date", "explicit_list"}
        if mode
        else scope.get("scan_mode") == "explicit_expirations"
    )
    raw_min = selection.get("minimum_calendar_days")
    raw_max = selection.get("maximum_calendar_days")
    minimum = int(raw_min) if raw_min is not None and not isinstance(raw_min, bool) else 30
    maximum = int(raw_max) if raw_max is not None and not isinstance(raw_max, bool) else 90
    # The selected market snapshot's observation date anchors DTE checks.
    # The report generation date may be later than the market data itself.
    reference_value = summary.get("current_price_observed_at") or summary.get("analysis_date")
    reference = None
    try:
        reference = date.fromisoformat(str(reference_value)[:10])
    except (TypeError, ValueError):
        pass
    out_of_window = []
    if reference:
        for expiry in expirations:
            try:
                days = (date.fromisoformat(expiry) - reference).days
            except ValueError:
                continue
            if not minimum <= days <= maximum:
                out_of_window.append({"expiration": expiry, "calendar_days": days})
    counts: dict[str, int] = {}
    for candidate in candidates:
        expiry = _expiration(candidate)
        if expiry:
            counts[expiry] = counts.get(expiry, 0) + 1
    provenance = "explicit" if explicit else ("known_default_window" if scope.get("scan_mode") == "next_30_to_90_calendar_days" else "unknown")
    warnings = []
    selected_out_of_window = False
    if selected and reference:
        try:
            selected_days = (date.fromisoformat(str(selected)[:10]) - reference).days
            selected_out_of_window = not (minimum <= selected_days <= maximum)
        except (TypeError, ValueError):
            selected_out_of_window = False
    if not explicit and (out_of_window or selected_out_of_window):
        warnings.append(f"Default expiration selection is outside the required {minimum}-to-{maximum} calendar-day window")
    if not explicit and provenance == "unknown" and (selected or expirations or scope.get("scan_mode")):
        warnings.append("Default expiration request provenance is unknown")
    has_expiry_evidence = bool(selected or expirations or reference)
    return {
        "status": "UNAVAILABLE" if not has_expiry_evidence else ("WARN" if warnings else "PASS"),
        "selected_expiration": str(selected)[:10] if selected else None,
        "comparison_expirations": expirations,
        "candidate_counts_by_expiration": counts,
        "caller_selection_provenance": provenance,
        "out_of_window_expirations": out_of_window,
        "explicit_expiry_exempt": explicit,
        "minimum_calendar_days": minimum,
        "maximum_calendar_days": maximum,
    }, warnings


def _reconciliation_audit(calculations: dict) -> tuple[dict, list[str]]:
    canonical = calculations.get("canonical_option_context") or {}
    module26 = calculations.get("module26_long_option_analysis") or {}
    module27 = calculations.get("module27_multi_expiry_comparison") or {}
    comparator_rows = _candidate_rows(calculations)
    warnings: list[str] = []
    rows26: list[dict] = []
    rows27: list[dict] = []
    for strategy in ("long_call", "long_put", "short_call", "short_put"):
        expected = canonical.get(strategy) or {}
        analyzed = module26.get(strategy) or {}
        analyzed_input = analyzed.get("input") or {}
        mismatches = []
        if expected and analyzed_input:
            if _number(expected.get("strike")) is not None and _number(analyzed_input.get("strike_price")) != _number(expected.get("strike")):
                mismatches.append("strike")
            premium = expected.get("premium_per_share")
            if _number(premium) is not None and _number(analyzed_input.get("premium")) != _number(premium):
                mismatches.append("premium")
            expected_exp = _expiration(expected)
            actual_exp = _expiration(analyzed_input)
            if expected_exp and actual_exp and expected_exp != actual_exp:
                mismatches.append("expiration")
            rows26.append({"strategy": strategy, "status": "WARN" if mismatches else "PASS", "mismatches": mismatches})
            if mismatches:
                warnings.append(f"Module 26 {strategy} differs from canonical contract on: {', '.join(mismatches)}")
        elif analyzed_input:
            rows26.append({"strategy": strategy, "status": "WARN", "mismatches": ["canonical_contract_missing"]})
            warnings.append(f"Module 26 {strategy} cannot be reconciled because canonical contract is missing")

        strategy_result = (module27.get("strategy_results") or {}).get(strategy) or {}
        recommendation = strategy_result.get("recommendation") or {}
        selected_expiry = recommendation.get("best_expiration")
        if not selected_expiry:
            continue
        selected_expiry = str(selected_expiry)[:10]
        details = next((row for row in strategy_result.get("expiration_details", []) if _expiration(row) == selected_expiry), {})
        same_expiry = next((row for row in comparator_rows if str(row.get("strategy") or "").lower() == strategy and _expiration(row) == selected_expiry), None)
        comparison_row = same_expiry or details
        if not comparison_row:
            rows27.append({"strategy": strategy, "expiration": selected_expiry, "status": "WARN", "reconciliation_basis": "missing_selected_expiry_contract"})
            warnings.append(f"Module 27 {strategy} selected expiry has no matching candidate contract")
            continue
        mismatch = []
        if same_expiry and _number(comparison_row.get("strike")) is not None and _number(details.get("strike")) is not None and _number(comparison_row.get("strike")) != _number(details.get("strike")):
            mismatch.append("strike")
        if same_expiry and _number(comparison_row.get("entry_premium_per_share")) is not None and _number(details.get("premium")) is not None and _number(comparison_row.get("entry_premium_per_share")) != _number(details.get("premium")):
            mismatch.append("premium")
        basis = "same_expiry_comparator_candidate" if same_expiry else "module27_expiration_detail"
        rows27.append({"strategy": strategy, "expiration": selected_expiry, "status": "WARN" if mismatch else "PASS", "reconciliation_basis": basis, "mismatches": mismatch})
        if mismatch:
            warnings.append(f"Module 27 {strategy} differs from its selected-expiry contract on: {', '.join(mismatch)}")
    status26 = "UNAVAILABLE" if not rows26 else ("WARN" if any(r["status"] != "PASS" for r in rows26) else "PASS")
    status27 = "UNAVAILABLE" if not rows27 else ("WARN" if any(r["status"] != "PASS" for r in rows27) else "PASS")
    status = "WARN" if warnings else ("UNAVAILABLE" if not rows26 and not rows27 else "PASS")
    return {"status": status, "module26": {"status": status26, "rows": rows26}, "module27": {"status": status27, "rows": rows27}}, warnings


def _historical_lineage_audit(raw_data: dict) -> dict:
    lineage = raw_data.get("historical_data_lineage") or {}
    bars = raw_data.get("historical_data") or []
    count = len(_records(bars))
    required = ("source", "bar_interval", "source_timezone", "first_bar_timestamp", "last_bar_timestamp")
    if count == 0:
        status = "UNAVAILABLE"
    else:
        status = "PASS" if all(lineage.get(key) for key in required) else "WARN"
    return {
        "status": status,
        "bar_count": count,
        "lineage": lineage,
        "timestamp_count": sum(bool(row.get("bar_timestamp")) for row in _records(bars)),
    }


def _formula_arithmetic_audit(calculations: dict, raw_data: dict) -> tuple[dict, list[str]]:
    comparison = calculations.get("option_candidate_comparison") or {}
    candidates = comparison.get("candidates") or [] if isinstance(comparison, dict) else []
    chain = raw_data.get("option_chain") or {}
    source_chains = [chain] if isinstance(chain, dict) and chain else []
    audit = audit_option_candidates(candidates, source_chains=source_chains)
    warnings = []
    if audit.get("status") == "WARN":
        warnings.append(
            "Independent option-candidate arithmetic or saved-source reconciliation found mismatches or missing evidence; inspect formula_arithmetic_audit details"
        )
    elif not candidates:
        # No persisted candidate rows is an evidence gap, not a successful
        # formula verification.  Keep this local to the audit section so the
        # surrounding report can still describe unrelated consistency checks.
        audit = {
            **audit,
            "status": "UNAVAILABLE",
            "evidence_scope": "no persisted option candidates were supplied",
        }
    return audit, warnings


def _strategy_alignment_audit(summary: dict) -> tuple[dict, list[str]]:
    """Describe direction and volatility-fit mismatches without changing gates."""
    strategy = summary.get('recommended_strategy')
    if strategy in {None, 'Observe / Wait'}:
        strategy = summary.get('diagnostic_strategy_candidate')
    strategy_text = str(strategy or '').strip().lower()
    strategy_direction = None
    premium_style = None
    if strategy_text in {'long call', 'long_call', 'short put', 'short_put'}:
        strategy_direction = 'bullish'
    elif strategy_text in {'covered call', 'covered_call'}:
        # FIX-05: Covered Call is mildly bullish (long underlying + short OTM call), not bearish.
        strategy_direction = 'bullish'
    elif strategy_text in {'long put', 'long_put', 'short call', 'short_call'}:
        strategy_direction = 'bearish'
    if strategy_text in {'long call', 'long_call', 'long put', 'long_put'}:
        premium_style = 'long'
    elif strategy_text in {'short call', 'short_call', 'short put', 'short_put', 'covered call'}:
        premium_style = 'short'

    direction = str(summary.get('direction') or '').strip().lower()
    iv_environment = str(summary.get('iv_environment') or '').strip().lower()
    direction_mismatch = (
        direction in {'bullish', 'bearish'}
        and strategy_direction is not None
        and direction != strategy_direction
    )
    iv_mismatch = (
        (iv_environment == 'high' and premium_style == 'long')
        or (iv_environment == 'low' and premium_style == 'short')
    )
    warnings = []
    if direction_mismatch:
        warnings.append(
            f"Selected strategy direction ({strategy_direction}) differs from the assessed underlying direction ({direction}); direction remains an assessment, not a selection gate"
        )
    if iv_mismatch:
        warnings.append(
            f"Selected {premium_style}-premium strategy is not aligned with the reported {iv_environment} IV regime"
        )
    status = 'WARN' if warnings else (
        'PASS' if strategy_direction is not None and premium_style is not None
        and direction in {'bullish', 'bearish', 'neutral'}
        and iv_environment in {'high', 'low', 'normal', 'neutral'}
        else 'UNAVAILABLE'
    )
    return {
        'status': status,
        'strategy': strategy,
        'strategy_direction': strategy_direction,
        'assessed_direction': direction or None,
        'premium_style': premium_style,
        'iv_environment': iv_environment or None,
        'direction_is_a_gate': False,
        'mismatches': warnings,
    }, warnings


def build_report_audits(summary: dict, calculations: dict, raw_data: dict) -> tuple[dict, list[str], list[str]]:
    """Return supplemental audits, warnings, and passed checks."""
    option_data, option_warnings = _option_data_audit(calculations, raw_data)
    cross_model, probability_warnings = _cross_model_probability_audit(calculations)
    expiration, expiration_warnings = _expiration_window_audit(summary, calculations)
    reconciliation, reconciliation_warnings = _reconciliation_audit(calculations)
    historical = _historical_lineage_audit(raw_data)
    formula_arithmetic, formula_warnings = _formula_arithmetic_audit(calculations, raw_data)
    strategy_alignment, strategy_alignment_warnings = _strategy_alignment_audit(summary)

    audits = {
        "option_data_consistency_audit": option_data,
        "cross_model_probability_audit": cross_model,
        "expiration_window_audit": expiration,
        "reconciliation_audit": reconciliation,
        "historical_data_lineage_audit": historical,
        "formula_arithmetic_audit": formula_arithmetic,
        "strategy_alignment_audit": strategy_alignment,
        "verification_scope": "PASS applies only to the listed consistency checks. Formula arithmetic is independently recomputed when persisted candidates are available. This does not prove provider quote correctness, timestamp truth, contract mapping without matching identifiers, model assumptions, or empirical probability calibration.",
    }
    warnings = (
        option_warnings + probability_warnings + expiration_warnings
        + reconciliation_warnings + formula_warnings + strategy_alignment_warnings
    )
    if historical["status"] != "PASS":
        warnings.append("Historical market bars do not have complete provider and timestamp lineage")
    passed = []
    if option_data["status"] == "PASS":
        passed.append("Saved option-row counts and provider as-of timestamps reconcile")
    if historical["status"] == "PASS":
        passed.append("Historical bar timestamps and source lineage are present or no historical bars were supplied")
    if cross_model["rows"] and not probability_warnings:
        passed.append("Cross-model probability estimates are labeled and aligned within the review threshold")
    if formula_arithmetic.get("status") == "PASS":
        passed.append("Persisted option-candidate payoff arithmetic passed an independent recomputation")
    if strategy_alignment.get('status') == 'PASS':
        passed.append('Selected strategy direction and premium style were compared with the reported direction and IV regime')
    return audits, warnings, passed


def serialize_report_raw_data(raw_data: dict) -> tuple[dict, dict]:
    """Copy report inputs and preserve DataFrame bar timestamps/attrs."""
    normalized = copy.deepcopy(raw_data or {})
    provenance: dict = {}
    for key in ("historical_data", "daily_candles", "intraday_candles"):
        value = normalized.get(key)
        if value is None or not hasattr(value, "to_dict"):
            continue
        attrs = dict(getattr(value, "attrs", {}) or {})
        lineage = attrs.get("historical_data_lineage") or attrs.get("data_lineage")
        if lineage:
            normalized["historical_data_lineage"] = lineage
            provenance[key] = lineage
        rows = value.reset_index().to_dict("records")
        index_name = value.index.name or "index"
        for row in rows:
            timestamp = row.get(index_name)
            if hasattr(timestamp, "isoformat"):
                row["bar_timestamp"] = timestamp.isoformat()
            elif timestamp is not None:
                row["bar_timestamp"] = str(timestamp)
            row.pop(index_name, None)
        normalized[key] = rows
    return normalized, provenance

