from calculation_layer.report_formula_audit import audit_option_candidates
import pandas as pd


def _candidate(strategy: str, *, spot: float, strike: float, bid: float, ask: float):
    is_call = strategy.endswith("call")
    is_long = strategy.startswith("long")
    option_type = "call" if is_call else "put"
    premium = ask if is_long else bid
    intrinsic = max(spot - strike, 0.0) if is_call else max(strike - spot, 0.0)
    reference = (bid + ask) / 2
    entry_cash = premium * 100
    breakeven = strike + premium if is_call else strike - premium
    payoff = ((intrinsic - premium) if is_long else (premium - intrinsic)) * 100
    if is_long and is_call:
        max_profit, max_loss = None, entry_cash
    elif is_long:
        max_profit, max_loss = max(0.0, strike - premium) * 100, entry_cash
    elif is_call:
        max_profit, max_loss = entry_cash, None
    else:
        max_profit, max_loss = entry_cash, max(0.0, strike - premium) * 100
    return {
        "strategy": strategy,
        "option_type": option_type,
        "expiration": "2026-12-18",
        "strike": strike,
        "underlying_price": spot,
        "contract_multiplier": 100,
        "entry_premium_per_share": premium,
        "entry_price_source": "ask" if is_long else "bid",
        "reference_price": reference,
        "reference_price_source": "mark",
        "intrinsic_value": intrinsic,
        "breakeven": breakeven,
        "payoff_at_current_underlying_per_contract": payoff,
        "entry_cost_per_contract": entry_cash if is_long else None,
        "credit_per_contract": None if is_long else entry_cash,
        "max_profit_per_contract": max_profit,
        "max_loss_per_contract": max_loss,
        "max_profit_is_unlimited": is_long and is_call,
        "max_loss_is_unlimited": not is_long and is_call,
        "entry_price_raw_below_intrinsic": premium < intrinsic,
        "bid_below_intrinsic": bid < intrinsic,
        "ask_below_intrinsic": ask < intrinsic,
        "entry_price_below_intrinsic": premium < intrinsic,
        "reference_price_below_intrinsic": reference < intrinsic,
        "price_validation_status": "invalid" if premium < intrinsic else "valid",
        "spread_pct": (ask - bid) / reference * 100,
        "bid": bid,
        "ask": ask,
        "mark_price": reference,
        "last_price": None,
        "quote_quality": {"iv_source": "ibkr_model"},
        "volatility_source": "contract_iv",
        "contract_identity": {
            "conId": 12345,
            "localSymbol": "XYZ  261218C00100000",
            "tradingClass": "XYZ",
            "multiplier": "100",
        },
        "probability_calibrated": False,
    }


def _source_chain(candidate):
    quote = {
        "strike": candidate["strike"],
        "bid": candidate["bid"],
        "ask": candidate["ask"],
        **candidate["contract_identity"],
    }
    return [{
        "expiration": candidate["expiration"],
        "calls": [quote] if candidate["option_type"] == "call" else [],
        "puts": [quote] if candidate["option_type"] == "put" else [],
    }]


def test_formula_audit_recomputes_long_call_and_short_put_payoffs():
    candidates = [
        _candidate("long_call", spot=100, strike=100, bid=4.9, ask=5.0),
        _candidate("short_put", spot=100, strike=95, bid=2.0, ask=2.1),
    ]
    source_chains = [chain for candidate in candidates for chain in _source_chain(candidate)]

    audit = audit_option_candidates(candidates, source_chains=source_chains)

    assert audit["status"] == "PASS"
    assert audit["arithmetic_checked_count"] == 2
    assert audit["arithmetic_mismatch_count"] == 0
    assert audit["primary_chain_quote_matched_count"] == 2
    assert audit["probabilities_empirically_calibrated"] is False


def test_formula_audit_warns_for_missing_contract_identity_and_iv_source_conflict():
    candidate = _candidate("long_call", spot=100, strike=100, bid=4.9, ask=5.0)
    candidate["contract_identity"] = {}
    candidate["quote_quality"]["iv_source"] = "local_calculator_fallback"

    audit = audit_option_candidates([candidate], source_chains=_source_chain(candidate))

    assert audit["status"] == "WARN"
    assert audit["contract_identity_missing_count"] == 1
    assert audit["iv_source_mismatch_count"] == 1


def test_formula_audit_flags_probabilities_and_ev_on_intrinsic_invalid_entry():
    candidate = _candidate("long_call", spot=110, strike=100, bid=8.8, ask=9.0)
    candidate.update({
        "probability_of_touch_strike": 0.7,
        "probability_of_profit_at_expiry": 0.6,
        "expected_value_contractual_per_contract": 25.0,
    })

    audit = audit_option_candidates([candidate], source_chains=_source_chain(candidate))

    assert audit["status"] == "WARN"
    assert audit["arithmetic_mismatches_by_field"]["model_output_on_invalid_price_basis"] == 1


def test_formula_audit_flags_model_values_on_subintrinsic_sell_bid():
    candidate = _candidate("short_call", spot=110, strike=100, bid=9.0, ask=11.0)
    candidate.update({
        # Simulate a persisted row created under the prior sell-bid policy.
        "entry_price_below_intrinsic": False,
        "price_validation_status": "valid",
        "probability_of_touch_strike": 0.7,
        "probability_of_profit_at_expiry": 0.6,
        "expected_value_per_contract": 25.0,
        "expected_value_contractual_per_contract": 25.0,
    })

    audit = audit_option_candidates([candidate], source_chains=_source_chain(candidate))

    assert audit["status"] == "WARN"
    assert audit["arithmetic_mismatches_by_field"]["entry_intrinsic_flag"] == 1
    assert audit["arithmetic_mismatches_by_field"]["price_validation_status"] == 1
    assert audit["arithmetic_mismatches_by_field"]["model_output_on_invalid_price_basis"] == 1


def test_formula_audit_checks_unlimited_long_call_profit_and_short_call_loss():
    candidates = [
        _candidate("long_call", spot=100, strike=100, bid=4.9, ask=5.0),
        _candidate("short_call", spot=100, strike=105, bid=2.0, ask=2.1),
    ]

    audit = audit_option_candidates(candidates)

    assert audit["arithmetic_mismatches_by_field"].get("max_profit_is_unlimited", 0) == 0
    assert audit["arithmetic_mismatches_by_field"].get("max_loss_is_unlimited", 0) == 0
    assert audit["arithmetic_mismatch_count"] == 0
    assert audit["status"] == "WARN"  # No persisted primary chain or verified contract identity.


def test_formula_audit_accepts_dataframe_candidates_and_ibkr_chain_rows():
    candidate = _candidate("long_call", spot=100, strike=100, bid=4.9, ask=5.0)
    source_chain = {
        "expiration": candidate["expiration"],
        "calls": pd.DataFrame([{
            "strike": candidate["strike"],
            "bid": candidate["bid"],
            "ask": candidate["ask"],
            **candidate["contract_identity"],
        }]),
        "puts": pd.DataFrame(),
    }

    audit = audit_option_candidates(pd.DataFrame([candidate]), source_chains=[source_chain])

    assert audit["arithmetic_checked_count"] == 1
    assert audit["primary_chain_quote_checked_count"] == 1
    assert audit["primary_chain_quote_matched_count"] == 1
    assert audit["arithmetic_mismatch_count"] == 0


def test_formula_audit_requires_matching_ibkr_contract_identity():
    candidate = _candidate("long_call", spot=100, strike=100, bid=4.9, ask=5.0)
    source = _source_chain(candidate)
    source[0]["calls"][0]["conId"] = 98765

    audit = audit_option_candidates([candidate], source_chains=source)

    assert audit["status"] == "WARN"
    assert audit["arithmetic_checked_count"] == 1
    assert audit["primary_chain_quote_matched_count"] == 0
    assert audit["source_contract_identity_checked_count"] == 1
    assert audit["source_contract_identity_matched_count"] == 0
    assert audit["source_mismatches_by_field"]["contract_identity"] == 1


def test_formula_audit_reconciles_iv_percent_decimal_and_candidate_transform():
    candidate = _candidate("long_call", spot=100, strike=100, bid=4.9, ask=5.0)
    candidate.update({"iv": 0.30, "volatility_source": "contract_iv"})
    source = _source_chain(candidate)
    source[0]["calls"][0].update({
        "impliedVolatility": 30.0,
        "implied_volatility_percent": 30.0,
        "implied_volatility_decimal": 0.30,
    })

    audit = audit_option_candidates([candidate], source_chains=source)

    assert audit["iv_unit_conflict_count"] == 0
    assert audit["candidate_iv_transform_mismatch_count"] == 0


def test_formula_audit_warns_on_iv_unit_conflict_and_wrong_candidate_conversion():
    candidate = _candidate("long_call", spot=100, strike=100, bid=4.9, ask=5.0)
    candidate.update({"iv": 0.60, "volatility_source": "contract_iv"})
    source = _source_chain(candidate)
    source[0]["calls"][0].update({
        "impliedVolatility": 30.0,
        "implied_volatility_percent": 30.0,
        "implied_volatility_decimal": 0.30,
    })

    audit = audit_option_candidates([candidate], source_chains=source)

    assert audit["status"] == "WARN"
    assert audit["iv_unit_conflict_count"] == 0
    assert audit["candidate_iv_transform_mismatch_count"] == 1

    source[0]["calls"][0]["implied_volatility_decimal"] = 0.60
    audit = audit_option_candidates([candidate], source_chains=source)
    assert audit["status"] == "WARN"
    assert audit["iv_unit_conflict_count"] == 1
    assert audit["source_mismatches_by_field"]["source_iv_unit_conflict"] == 1


def test_formula_audit_warns_when_source_contract_identity_is_unavailable():
    candidate = _candidate("long_call", spot=100, strike=100, bid=4.9, ask=5.0)
    source = _source_chain(candidate)
    source[0]["calls"][0].pop("conId")
    source[0]["calls"][0].pop("localSymbol")
    source[0]["calls"][0].pop("tradingClass")
    source[0]["calls"][0].pop("multiplier")

    audit = audit_option_candidates([candidate], source_chains=source)

    assert audit["status"] == "WARN"
    assert audit["primary_chain_quote_matched_count"] == 1
    assert audit["source_contract_identity_unverified_count"] == 1


def test_formula_audit_marks_crossed_quotes_and_out_of_range_probabilities():
    candidate = _candidate("long_call", spot=100, strike=100, bid=5.2, ask=4.8)
    candidate.update({
        "probability_of_profit_at_expiry": 1.2,
        "probability_of_touch_strike": -0.1,
    })

    audit = audit_option_candidates([candidate], source_chains=_source_chain(candidate))

    assert audit["status"] == "WARN"
    assert audit["arithmetic_mismatches_by_field"]["crossed_quote"] == 1
    assert audit["arithmetic_mismatches_by_field"]["probability_range"] == 1
