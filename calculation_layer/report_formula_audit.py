"""Independent deterministic checks for persisted option-candidate math."""

from __future__ import annotations

import math
from collections import Counter
from typing import Any, Iterable, Mapping

from utils.option_contract_terms import resolve_contract_multiplier


PRICE_TOLERANCE = 0.0002
MONEY_TOLERANCE = 0.02
PERCENT_TOLERANCE = 0.03


def _number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _same(actual: Any, expected: float | None, tolerance: float) -> bool:
    number = _number(actual)
    if expected is None:
        return number is None
    return number is not None and math.isclose(number, expected, rel_tol=1e-7, abs_tol=tolerance)


def _records(value: Any) -> list[Any]:
    if value is None:
        return []
    if hasattr(value, "to_dict"):
        try:
            records = value.to_dict("records")
            return records if isinstance(records, list) else []
        except (TypeError, ValueError):
            return []
    if isinstance(value, Mapping):
        return [value]
    try:
        return list(value)
    except TypeError:
        return []


def _contract_rows(
    chains: Iterable[Mapping[str, Any]],
) -> dict[tuple[str, float, str], list[Mapping[str, Any]]]:
    indexed: dict[tuple[str, float, str], list[Mapping[str, Any]]] = {}
    for chain in _records(chains):
        if not isinstance(chain, Mapping):
            continue
        expiration = str(chain.get("expiration") or "")[:10]
        for chain_key, option_type in (("calls", "call"), ("puts", "put")):
            for row in _records(chain.get(chain_key)):
                if not isinstance(row, Mapping):
                    continue
                strike = _number(row.get("strike", row.get("strike_price")))
                if strike is not None:
                    indexed.setdefault((expiration, strike, option_type), []).append(row)
    return indexed


def _identity_value(value: Mapping[str, Any], *keys: str) -> Any:
    nested = value.get("contract_identity")
    for source in (value, nested if isinstance(nested, Mapping) else {}):
        for key in keys:
            item = source.get(key)
            if item is not None and str(item).strip():
                return item
    return None


def _match_contract_identity(
    candidate_identity: Mapping[str, Any],
    source_row: Mapping[str, Any],
) -> tuple[bool | None, str | None]:
    """Return identity match and the strongest shared identifier used."""
    for field, aliases in (
        ("con_id", ("conId", "con_id")),
        ("local_symbol", ("localSymbol", "local_symbol")),
    ):
        candidate_value = _identity_value(candidate_identity, *aliases)
        source_value = _identity_value(source_row, *aliases)
        if candidate_value is not None and source_value is not None:
            return str(candidate_value).strip() == str(source_value).strip(), field
    return None, None


def audit_option_candidates(
    candidates: Any,
    *,
    source_chains: Iterable[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """Recompute deterministic payoff fields and audit quote provenance.

    This check validates persisted arithmetic from the saved candidate inputs.
    It cannot prove that those inputs came from the correct live contract or
    that an uncalibrated scenario probability is empirically accurate.
    """
    rows = [row for row in _records(candidates) if isinstance(row, Mapping)]
    source_index = _contract_rows(source_chains)
    mismatches: Counter[str] = Counter()
    source_mismatches: Counter[str] = Counter()
    identity_counts: Counter[str] = Counter()
    quote_chain_match = 0
    quote_chain_checked = 0
    source_identity_checked = 0
    source_identity_matched = 0
    source_identity_unverified = 0
    multiplier_assumed = 0
    multiplier_missing = 0
    multiplier_conflicts = 0
    arithmetic_checked = 0
    model_probability_rows = 0
    invalid_probability_rows = 0

    for row in rows:
        strategy = str(row.get("strategy") or "")
        option_type = str(row.get("option_type") or "").lower()
        is_call = option_type == "call"
        is_long = strategy.startswith("long")
        if strategy not in {"long_call", "long_put", "short_call", "short_put"} or option_type not in {"call", "put"}:
            mismatches["strategy_or_right"] += 1
            continue

        strike = _number(row.get("strike"))
        spot = _number(row.get("underlying_price"))
        premium = _number(row.get("entry_premium_per_share"))
        if strike is None or spot is None or premium is None or min(strike, spot, premium) < 0:
            mismatches["missing_or_invalid_math_input"] += 1
            continue

        identity = row.get("contract_identity")
        identity = identity if isinstance(identity, Mapping) else {}
        if identity.get("conId") is not None or identity.get("con_id") is not None:
            identity_counts["con_id"] += 1
        if identity.get("localSymbol") or identity.get("local_symbol"):
            identity_counts["local_symbol"] += 1
        if identity.get("tradingClass") or identity.get("trading_class"):
            identity_counts["trading_class"] += 1
        if not identity:
            identity_counts["missing_identity"] += 1

        multiplier, multiplier_status = resolve_contract_multiplier(row, identity)
        if multiplier_status != "valid":
            multiplier = None
            if multiplier_status == "conflict":
                multiplier_conflicts += 1
                mismatches["contract_multiplier_conflict"] += 1
            else:
                multiplier_missing += 1
                mismatches["contract_multiplier_missing_or_invalid"] += 1

        intrinsic = max(spot - strike, 0.0) if is_call else max(strike - spot, 0.0)
        sign = 1.0 if is_long else -1.0
        breakeven = strike + premium if is_call else strike - premium
        expected_fields = {
            "intrinsic_value": (intrinsic, PRICE_TOLERANCE),
            "breakeven": (breakeven, PRICE_TOLERANCE),
        }
        if multiplier is not None:
            payoff_total = sign * (intrinsic - premium) * multiplier
            entry_cash = premium * multiplier
            if is_long and is_call:
                max_profit, max_loss = None, entry_cash
            elif is_long and not is_call:
                max_profit, max_loss = max(0.0, strike - premium) * multiplier, entry_cash
            elif not is_long and is_call:
                max_profit, max_loss = entry_cash, None
            else:
                max_profit, max_loss = entry_cash, max(0.0, strike - premium) * multiplier
            expected_fields.update({
                "payoff_at_current_underlying_per_contract": (payoff_total, MONEY_TOLERANCE),
                "entry_cost_per_contract": (entry_cash if is_long and row.get("entry_price_source") == "ask" else None, MONEY_TOLERANCE),
                "credit_per_contract": (entry_cash if not is_long and row.get("entry_price_source") == "bid" else None, MONEY_TOLERANCE),
                "max_profit_per_contract": (max_profit, MONEY_TOLERANCE),
                "max_loss_per_contract": (max_loss, MONEY_TOLERANCE),
            })
        else:
            max_profit = max_loss = None
        row_errors = 0
        for field, (expected, tolerance) in expected_fields.items():
            if not _same(row.get(field), expected, tolerance):
                mismatches[field] += 1
                row_errors += 1

        expected_unlimited_profit = is_long and is_call
        expected_unlimited_loss = (not is_long) and is_call
        if row.get("max_profit_is_unlimited") is not expected_unlimited_profit:
            mismatches["max_profit_is_unlimited"] += 1
            row_errors += 1
        if row.get("max_loss_is_unlimited") is not expected_unlimited_loss:
            mismatches["max_loss_is_unlimited"] += 1
            row_errors += 1

        bid = _number(row.get("bid"))
        ask = _number(row.get("ask"))
        if bid is not None and ask is not None and ask < bid:
            mismatches["crossed_quote"] += 1
        entry_source = str(row.get("entry_price_source") or "")
        expected_entry = ask if is_long else bid
        if expected_entry is not None and expected_entry > 0:
            if entry_source != ("ask" if is_long else "bid") or not _same(premium, expected_entry, PRICE_TOLERANCE):
                mismatches["entry_quote_basis"] += 1
                row_errors += 1
        elif entry_source in {"ask", "bid"}:
            mismatches["entry_quote_basis"] += 1
            row_errors += 1

        mark = _number(row.get("mark_price"))
        last = _number(row.get("last_price"))
        reference_source = str(row.get("reference_price_source") or "")
        reference_price = _number(row.get("reference_price"))
        expected_reference = mark if mark is not None and mark > 0 else last
        expected_reference_source = "mark" if mark is not None and mark > 0 else "last" if last is not None and last > 0 else None
        if expected_reference is not None and (
            not _same(reference_price, expected_reference, PRICE_TOLERANCE)
            or reference_source != expected_reference_source
        ):
            mismatches["reference_quote_basis"] += 1
            row_errors += 1

        reference_below_intrinsic = (
            expected_reference is not None and expected_reference + PRICE_TOLERANCE < intrinsic
        )
        entry_price_raw_below_intrinsic = premium + PRICE_TOLERANCE < intrinsic
        bid_below_intrinsic = bid is not None and bid + PRICE_TOLERANCE < intrinsic
        ask_below_intrinsic = ask is not None and ask + PRICE_TOLERANCE < intrinsic
        # A sell-side bid below intrinsic is not, by itself, proof of bad
        # provider data, but it is not a valid model entry price. A mark/last
        # remains a diagnostic reference rather than an entry quote.
        entry_below_intrinsic = (
            entry_source in {"ask", "bid"} and entry_price_raw_below_intrinsic
        )
        if (
            "entry_price_raw_below_intrinsic" in row
            and bool(row.get("entry_price_raw_below_intrinsic")) != entry_price_raw_below_intrinsic
        ):
            mismatches["entry_intrinsic_raw_flag"] += 1
            row_errors += 1
        if "bid_below_intrinsic" in row and bool(row.get("bid_below_intrinsic")) != bool(bid_below_intrinsic):
            mismatches["bid_intrinsic_flag"] += 1
            row_errors += 1
        if "ask_below_intrinsic" in row and bool(row.get("ask_below_intrinsic")) != bool(ask_below_intrinsic):
            mismatches["ask_intrinsic_flag"] += 1
            row_errors += 1
        if bool(row.get("reference_price_below_intrinsic")) != bool(reference_below_intrinsic):
            mismatches["reference_intrinsic_flag"] += 1
            row_errors += 1
        if bool(row.get("entry_price_below_intrinsic")) != bool(entry_below_intrinsic):
            mismatches["entry_intrinsic_flag"] += 1
            row_errors += 1
        model_valid = (
            entry_source in {"ask", "bid"}
            and not entry_below_intrinsic
        )
        expected_validation = "valid" if model_valid else (
            "reference_only" if entry_source not in {"ask", "bid"} else "invalid"
        )
        if row.get("price_validation_status") != expected_validation:
            mismatches["price_validation_status"] += 1
            row_errors += 1

        spread = ask - bid if bid is not None and ask is not None and ask >= bid else None
        if spread is not None:
            mid = (ask + bid) / 2.0
            expected_spread_pct = spread / mid * 100.0 if mid > 0 else None
            if not _same(row.get("spread_pct"), expected_spread_pct, PERCENT_TOLERANCE):
                mismatches["spread_pct"] += 1
                row_errors += 1

        quality = row.get("quote_quality")
        quality = quality if isinstance(quality, Mapping) else {}
        quality_iv_source = str(quality.get("iv_source") or "").lower()
        candidate_iv_source = str(row.get("volatility_source") or "").lower()
        source_compatible = (
            (quality_iv_source in {"ibkr_snapshot", "ibkr_model", "ibkr"} and candidate_iv_source == "contract_iv")
            or (quality_iv_source in {"local_calculator_fallback", "self_calculated"} and candidate_iv_source == "local_calculator_fallback")
            or (quality_iv_source in {"", "unavailable", "none"} and candidate_iv_source == "historical_volatility_fallback")
            or (quality_iv_source == candidate_iv_source)
        )
        if not source_compatible:
            source_mismatches["iv_source"] += 1
        if row.get("volatility_unit_status") == "conflict":
            source_mismatches["volatility_unit_conflict"] += 1

        probabilities = [
            row.get("probability_of_touch_strike"),
            row.get("probability_of_finishing_itm"),
            row.get("probability_of_profit_at_expiry"),
            row.get("probability_of_max_profit_at_expiry"),
        ]
        available_probabilities = [_number(value) for value in probabilities if value is not None]
        if available_probabilities:
            model_probability_rows += 1
            if any(value is None or value < 0 or value > 1 for value in available_probabilities):
                invalid_probability_rows += 1
                mismatches["probability_range"] += 1
            if row.get("probability_calibrated") is True:
                mismatches["unsupported_calibrated_probability_claim"] += 1
        if not model_valid and any(
            row.get(field) is not None
            for field in (
                "probability_of_touch_strike",
                "probability_of_finishing_itm",
                "probability_of_profit_at_expiry",
                "probability_of_max_profit_at_expiry",
                "expected_value_per_contract",
                "expected_value_contractual_per_contract",
                "expected_value_before_overlays_per_contract",
                "expected_value_with_overlays_per_contract",
            )
        ):
            mismatches["model_output_on_invalid_price_basis"] += 1

        source_rows = source_index.get((str(row.get("expiration") or "")[:10], strike, option_type)) or []
        if source_rows:
            quote_chain_checked += 1
            identity_match = None
            source_row = None
            if identity:
                identity_matches = []
                comparable_identity = False
                for candidate_source_row in source_rows:
                    matched, identity_basis = _match_contract_identity(identity, candidate_source_row)
                    comparable_identity = comparable_identity or identity_basis is not None
                    if matched is True:
                        identity_matches.append(candidate_source_row)
                if identity_matches:
                    source_row = identity_matches[0]
                    identity_match = True
                    source_identity_checked += 1
                    source_identity_matched += 1
                elif comparable_identity:
                    identity_match = False
                    source_identity_checked += 1
                    source_mismatches["contract_identity"] += 1
                else:
                    source_identity_unverified += 1
            else:
                source_identity_unverified += 1

            if source_row is None and len(source_rows) == 1 and identity_match is not False:
                source_row = source_rows[0]
            if source_row is not None:
                source_bid = _number(source_row.get("bid"))
                source_ask = _number(source_row.get("ask"))
                if _same(bid, source_bid, PRICE_TOLERANCE) and _same(ask, source_ask, PRICE_TOLERANCE):
                    quote_chain_match += 1
                else:
                    source_mismatches["primary_chain_quote"] += 1

                # Independently verify the percentage-to-decimal conversion
                # used by a contract-IV candidate. Do not compare an HV
                # fallback against the option-chain IV.
                source_decimal_iv = _number(source_row.get("implied_volatility_decimal"))
                source_percent_iv = None
                for field in ("implied_volatility_percent", "impliedVolatility", "implied_volatility"):
                    value = _number(source_row.get(field))
                    if value is not None and value > 0:
                        if source_percent_iv is not None and not math.isclose(
                            value, source_percent_iv, rel_tol=1e-4, abs_tol=0.01
                        ):
                            source_mismatches["source_iv_percent_alias_conflict"] += 1
                            break
                        source_percent_iv = value
                if source_decimal_iv is not None and source_percent_iv is not None:
                    expected_decimal_iv = source_percent_iv / 100.0
                    if not math.isclose(
                        source_decimal_iv, expected_decimal_iv, rel_tol=1e-4, abs_tol=1e-4
                    ):
                        source_mismatches["source_iv_unit_conflict"] += 1
                elif source_decimal_iv is not None:
                    expected_decimal_iv = source_decimal_iv
                elif source_percent_iv is not None:
                    expected_decimal_iv = source_percent_iv / 100.0
                else:
                    expected_decimal_iv = None

                if candidate_iv_source == "contract_iv" and expected_decimal_iv is not None:
                    if not _same(row.get("iv"), expected_decimal_iv, 1e-4):
                        source_mismatches["candidate_iv_transform"] += 1

        if multiplier is not None:
            arithmetic_checked += 1

    mismatch_total = sum(mismatches.values())
    source_mismatch_total = sum(source_mismatches.values())
    identity_missing = identity_counts.get("missing_identity", 0)
    if not rows:
        status = "unavailable"
    elif (
        mismatch_total or source_mismatch_total or identity_missing or multiplier_assumed
        or multiplier_missing or multiplier_conflicts
        or source_identity_unverified or quote_chain_checked < len(rows)
    ):
        status = "WARN"
    else:
        status = "PASS"

    return {
        "status": status,
        "candidate_count": len(rows),
        "arithmetic_checked_count": arithmetic_checked,
        "arithmetic_mismatch_count": mismatch_total,
        "arithmetic_mismatches_by_field": dict(sorted(mismatches.items())),
        "iv_source_mismatch_count": source_mismatches.get("iv_source", 0),
        "iv_unit_conflict_count": (
            source_mismatches.get("volatility_unit_conflict", 0)
            + source_mismatches.get("source_iv_unit_conflict", 0)
            + source_mismatches.get("source_iv_percent_alias_conflict", 0)
        ),
        "candidate_iv_transform_mismatch_count": source_mismatches.get("candidate_iv_transform", 0),
        "source_mismatches_by_field": dict(sorted(source_mismatches.items())),
        "con_id_present_count": identity_counts.get("con_id", 0),
        "local_symbol_present_count": identity_counts.get("local_symbol", 0),
        "trading_class_present_count": identity_counts.get("trading_class", 0),
        "contract_identity_missing_count": identity_missing,
        "standard_multiplier_assumed_count": multiplier_assumed,
        "contract_multiplier_missing_or_invalid_count": multiplier_missing,
        "contract_multiplier_conflict_count": multiplier_conflicts,
        "primary_chain_quote_checked_count": quote_chain_checked,
        "primary_chain_quote_matched_count": quote_chain_match,
        "primary_chain_quote_unmatched_count": quote_chain_checked - quote_chain_match,
        "quote_source_not_persisted_count": len(rows) - quote_chain_checked,
        "source_contract_identity_checked_count": source_identity_checked,
        "source_contract_identity_matched_count": source_identity_matched,
        "source_contract_identity_unverified_count": source_identity_unverified,
        "model_probability_row_count": model_probability_rows,
        "invalid_probability_range_count": invalid_probability_rows,
        "probabilities_empirically_calibrated": False,
        "scope_note": (
            "Deterministic payoff arithmetic was recomputed from saved candidate inputs. "
            "This does not validate the original provider quote, its timestamp, contract mapping, "
            "or empirical probability calibration."
        ),
    }
