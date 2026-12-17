from datetime import datetime, timezone

import pytest

from calculation_layer.option_candidate_comparator import (
    OptionCandidateComparator,
    resolve_canonical_candidates,
)

FROZEN_TEST_NOW = '2026-11-01T10:00:00-05:00'
pytestmark = pytest.mark.usefixtures('frozen_clock')


def _contract(strike, bid, ask, iv=0.30):
    return {
        "conId": 12345,
        "strike": strike,
        "multiplier": 100,
        "currency": "USD",
        "bid": bid,
        "bid_size": 10,
        "ask": ask,
        "ask_size": 10,
        "markPrice": (bid + ask) / 2,
        "lastPrice": (bid + ask) / 2,
        # Canonical chain fields use percent points; the explicit decimal
        # alias is the unit consumed by scenario models.
        "impliedVolatility": iv * 100 if iv is not None else None,
        "implied_volatility_percent": iv * 100 if iv is not None else None,
        "implied_volatility_decimal": iv,
        "delta": 0.5,
        "gamma": 0.02,
        "theta": -0.03,
        "vega": 0.12,
        "volume": 250,
        "openInterest": 1200,
        "open_interest_age_days": 0.5,
        "market_data_type": 1,
        "data_source": "IBKR option snapshot",
        "exchange": "CBOE",
        "quote_condition": "firm",
        "quote_condition_available": True,
        "quote_condition_source": "ibkr_ticker",
        "quote_observed_at": datetime.now(timezone.utc).isoformat(),
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "outside_rth": False,
    }


def test_resolver_joins_executable_leader_to_exact_expiry_and_contract_identity():
    row = _contract(105, 1.8, 2.0)
    row["conId"] = 12345
    comparison = {
        "strategy_summary": {
            "long_call": {
                "best_risk_adjusted_candidate": {
                    "strategy": "long_call",
                    "option_type": "call",
                    "expiration": "2026-12-18",
                    "strike": 105,
                    "execution_gate": "pass",
                    "contract_identity": {"conId": 12345},
                    "entry_premium_per_share": 2.0,
                    "entry_price_source": "ask",
                }
            }
        }
    }

    resolved = resolve_canonical_candidates(
        comparison,
        [{"expiration": "2026-12-18", "calls": [row], "puts": []}],
    )

    assert resolved["long_call"]["contract"]["conId"] == 12345
    assert resolved["long_call"]["contract"]["strike"] == 105
    assert resolved["long_call"]["candidate"]["expiration"] == "2026-12-18"


def test_contract_stock_observation_drives_intrinsic_and_blocks_mixed_reference():
    contract = _contract(110, 2, 2.1)
    contract['stock_quote_context'] = {'price': 110, 'quote_usable_for_execution': True}
    result = OptionCandidateComparator().compare(
        expiration_data=[{'expiration': '2026-12-18', 'calendar_days': 31,
                          'time_to_expiration_years': 31/365, 'calls': [contract], 'puts': []}],
        current_price=120, fallback_volatility=.3,
    )
    row = next(r for r in result['candidates'] if r['strategy'] == 'long_call')
    assert row['underlying_price'] == 110
    assert row['scan_reference_underlying_price'] == 120
    assert row['intrinsic_value'] == 0
    assert row['price_validation_status'] == 'valid'
    assert 'underlying_quote_differs_from_shared_scan_reference' in row['execution_blockers']
    assert result['overall_preferred_candidate'] is None
    assert row['joint_metrics']['status'] == 'unavailable'


def test_resolver_fails_closed_when_stable_contract_identity_does_not_match():
    row = _contract(105, 1.8, 2.0)
    row["conId"] = 98765
    comparison = {
        "strategy_summary": {
            "long_call": {
                "best_risk_adjusted_candidate": {
                    "strategy": "long_call",
                    "option_type": "call",
                    "expiration": "2026-12-18",
                    "strike": 105,
                    "execution_gate": "pass",
                    "contract_identity": {"conId": 12345},
                    "entry_premium_per_share": 2.0,
                    "entry_price_source": "ask",
                }
            }
        }
    }

    resolved = resolve_canonical_candidates(
        comparison,
        [{"expiration": "2026-12-18", "calls": [row], "puts": []}],
    )

    assert resolved == {}


def test_resolver_does_not_choose_first_row_for_ambiguous_strike_only_join():
    comparison = {
        "strategy_summary": {
            "long_call": {
                "best_risk_adjusted_candidate": {
                    "strategy": "long_call",
                    "option_type": "call",
                    "expiration": "2026-12-18",
                    "strike": 105,
                    "execution_gate": "pass",
                    "contract_identity": {"multiplier": "100"},
                    "entry_premium_per_share": 2.0,
                    "entry_price_source": "ask",
                }
            }
        }
    }

    resolved = resolve_canonical_candidates(
        comparison,
        [{
            "expiration": "2026-12-18",
            "calls": [_contract(105, 1.8, 2.0), _contract(105, 1.9, 2.1)],
            "puts": [],
        }],
    )

    assert resolved == {}


def test_comparator_uses_entry_side_quotes_for_all_four_strategies():
    result = OptionCandidateComparator().compare(
        expiration_data=[
            {
                "expiration": "2026-12-01",
                "calendar_days": 30,
                "trading_days": 21,
                "time_to_expiration_years": 30 / 365,
                "calls": [_contract(100, 2.0, 2.2), _contract(105, 0.8, 1.0)],
                "puts": [_contract(100, 2.4, 2.6), _contract(95, 0.7, 0.9)],
            },
            {
                "expiration": "2026-12-15",
                "calendar_days": 44,
                "trading_days": 31,
                "time_to_expiration_years": 44 / 365,
                "calls": [_contract(100, 3.2, 3.5)],
                "puts": [_contract(100, 3.5, 3.8)],
            },
        ],
        current_price=100,
        direction_bias="bullish",
        direction_strength=0.4,
    )

    assert result["status"] == "success"
    assert result["scope"]["expiration_count"] == 2
    assert result["scope"]["probabilities_calibrated"] is False
    assert {item["strategy"] for item in result["candidates"]} == {
        "long_call", "long_put", "short_call", "short_put"
    }

    long_call = next(
        item for item in result["candidates"]
        if item["strategy"] == "long_call" and item["strike"] == 100
    )
    short_call = next(
        item for item in result["candidates"]
        if item["strategy"] == "short_call" and item["strike"] == 100
    )
    assert long_call["entry_premium_per_share"] == 2.2
    assert long_call["entry_cost_per_contract"] == 220
    assert long_call["max_loss_per_contract"] == 220
    assert long_call["max_profit_is_unlimited"] is True
    assert short_call["entry_premium_per_share"] == 2.0
    assert short_call["credit_per_contract"] == 200
    assert short_call["max_loss_is_unlimited"] is True
    assert short_call["risk_gate"] == "unlimited_loss"
    assert long_call["probability_of_touch_strike"] == 1.0
    assert 0 <= long_call["probability_of_profit_at_expiry"] <= 1
    overall_preferred = result["overall_preferred_candidate"]
    assert overall_preferred is None or overall_preferred["strategy"] != "short_call"
    assert result["strategy_summary"]["short_call"]["best_risk_adjusted_candidate"] is None
    assert result["strategy_summary"]["short_call"]["maximum_profit_probability_candidate"] is not None
    assert result["strategy_summary"]["long_call"]["maximum_profit_is_unlimited"] is True
    reported_call = result["strategy_summary"]["long_call"]["lowest_debit_candidate"]
    assert reported_call["expected_value_contractual_per_contract"] is not None


def test_contractual_ev_is_invariant_to_direction_and_overlay_inputs():
    payload = [{
        "expiration": "2026-12-01", "calendar_days": 30,
        "trading_days": 21, "time_to_expiration_years": 30 / 365,
        "calls": [_contract(100, 2.0, 2.2)], "puts": [],
    }]
    bullish = OptionCandidateComparator().compare(
        expiration_data=payload, current_price=100,
        direction_bias="bullish", direction_strength=.9,
    )
    bearish = OptionCandidateComparator().compare(
        expiration_data=payload, current_price=100,
        direction_bias="bearish", direction_strength=.1,
    )
    left = bullish["candidates"][0]
    right = bearish["candidates"][0]
    assert left["expected_value_contractual_per_contract"] == right["expected_value_contractual_per_contract"]
    assert left["model_assumptions"]["direction_used_for_contractual_ev"] is False
    assert right["model_assumptions"]["direction_used_for_contractual_ev"] is False
    assert bullish["overall_preferred_candidate"] is None
    assert bearish["overall_preferred_candidate"] is None


def test_comparator_normalizes_module24_call_put_direction_labels():
    contract = _contract(100, 2.0, 2.2)
    result = OptionCandidateComparator().compare(
        expiration_data=[{
            "expiration": "2026-12-18", "calendar_days": 30,
            "trading_days": 21, "time_to_expiration_years": 30 / 365,
            "calls": [contract], "puts": [dict(contract)],
        }],
        current_price=100, direction_bias="Put", direction_strength=.5,
        fallback_volatility=.30,
    )
    assert result["direction_bias"] == "bearish"
    assert result["joint_decision"]["direction_bias"] == "bearish"
    assert result["joint_decision"]["selected_candidate"] is None or (
        result["joint_decision"]["selected_candidate"]["strategy"] == "long_put"
    )


def test_comparator_uses_ibkr_nonstandard_contract_multiplier_for_cost_and_assignment():
    call = _contract(100, 2.0, 2.2)
    call["multiplier"] = 10
    put = _contract(100, 2.0, 2.2)
    put["multiplier"] = 10
    result = OptionCandidateComparator().compare(
        expiration_data=[{
            "expiration": "2026-12-01",
            "calendar_days": 30,
            "trading_days": 21,
            "time_to_expiration_years": 30 / 365,
            "calls": [call],
            "puts": [put],
        }],
        current_price=100,
    )

    long_call = next(item for item in result["candidates"] if item["strategy"] == "long_call")
    short_put = next(item for item in result["candidates"] if item["strategy"] == "short_put")
    assert long_call["contract_multiplier"] == 10
    assert long_call["entry_cost_per_contract"] == 22
    assert long_call["max_loss_per_contract"] == 22
    assert short_put["contract_multiplier"] == 10
    assert short_put["assignment_capital_per_contract"] == 1000


def test_short_legs_require_explicit_assignment_authorization_and_deliverable():
    result = OptionCandidateComparator().compare(
        expiration_data=[{
            "expiration": "2026-12-01",
            "calendar_days": 30,
            "trading_days": 21,
            "time_to_expiration_years": 30 / 365,
            "calls": [_contract(100, 2.0, 2.2)],
            "puts": [_contract(100, 2.0, 2.2)],
        }],
        current_price=100,
    )

    short_call = next(item for item in result["candidates"] if item["strategy"] == "short_call")
    short_put = next(item for item in result["candidates"] if item["strategy"] == "short_put")
    assert short_call["execution_gate"] == "review_required"
    assert "short_call_coverage_unknown" in short_call["execution_review_reasons"]
    assert short_put["execution_gate"] == "review_required"
    assert "short_put_assignment_capital_unknown" in short_put["execution_review_reasons"]
    assert short_put["deliverable_status"] == "unknown"
    assert short_put["assignment_adjusted_expected_value_per_contract"] is not None


def test_authorized_short_put_can_pass_only_with_standard_deliverable():
    contract = _contract(95, 1.8, 1.95)
    contract["is_adjusted"] = False
    result = OptionCandidateComparator().compare(
        expiration_data=[{
            "expiration": "2026-12-01",
            "calendar_days": 30,
            "trading_days": 21,
            "time_to_expiration_years": 30 / 365,
            "calls": [],
            "puts": [contract],
        }],
        current_price=100,
        account_context={"cash_secured": True},
    )

    short_put = next(item for item in result["candidates"] if item["strategy"] == "short_put")
    assert short_put["execution_gate"] == "pass"
    assert short_put["assignment_gate"] == "pass"
    assert short_put["assignment_capital_status"] == "authorized"
    assert short_put["deliverable_status"] == "standard_declared"


def test_high_assignment_risk_blocks_even_a_covered_short_call():
    contract = _contract(80, 20.0, 20.5)
    contract.update({"is_adjusted": False, "ex_dividend_date": "2026-11-07"})
    result = OptionCandidateComparator().compare(
        expiration_data=[{
            "expiration": "2026-12-01",
            "calendar_days": 5,
            "trading_days": 4,
            "time_to_expiration_years": 5 / 365,
            "calls": [contract],
            "puts": [],
        }],
        current_price=100,
        account_context={"covered_position": True, "valuation_date": "2026-11-06"},
    )

    short_call = next(item for item in result["candidates"] if item["strategy"] == "short_call")
    assert short_call["assignment_risk_level"] == "High"
    assert short_call["execution_gate"] == "blocked"
    assert "assignment_or_early_exercise_risk_high" in short_call["execution_blockers"]


def test_adjusted_short_contract_without_deliverable_is_blocked():
    contract = _contract(95, 1.8, 1.95)
    contract.update({"is_adjusted": True, "underlying_shares_per_contract_status": "missing"})
    result = OptionCandidateComparator().compare(
        expiration_data=[{
            "expiration": "2026-12-01",
            "calendar_days": 30,
            "trading_days": 21,
            "time_to_expiration_years": 30 / 365,
            "calls": [],
            "puts": [contract],
        }],
        current_price=100,
        account_context={"cash_secured": True},
    )

    short_put = next(item for item in result["candidates"] if item["strategy"] == "short_put")
    assert short_put["deliverable_status"] == "missing_for_adjusted"
    assert short_put["execution_gate"] == "blocked"
    assert "adjusted_contract_deliverable_unavailable" in short_put["execution_blockers"]


def test_comparator_fails_closed_when_contract_multiplier_is_missing_or_conflicting():
    missing = _contract(100, 2.0, 2.2)
    missing.pop("multiplier")
    conflicting = _contract(105, 1.0, 1.2)
    conflicting["contract_identity"] = {"multiplier": 10}

    result = OptionCandidateComparator().compare(
        expiration_data=[{
            "expiration": "2026-12-01",
            "calendar_days": 30,
            "trading_days": 21,
            "time_to_expiration_years": 30 / 365,
            "calls": [missing, conflicting],
            "puts": [],
        }],
        current_price=100,
    )

    assert result["candidates"] == []
    assert result["scope"]["skipped_candidate_reasons_by_strategy"]["long_call"] == {
        "contract_multiplier_missing": 1,
        "contract_multiplier_conflict": 1,
    }


def test_comparator_blocks_wide_or_one_sided_quotes_but_keeps_report_diagnostic():
    result = OptionCandidateComparator().compare(
        expiration_data=[
            {
                "expiration": "2026-12-01",
                "calendar_days": 30,
                "trading_days": 21,
                "time_to_expiration_years": 30 / 365,
                "calls": [_contract(100, 1.0, 2.0)],
                "puts": [{
                    "strike": 100,
                    "bid": 0.8,
                    "ask": 1.0,
                    "impliedVolatility": 0.30,
                    "volume": 250,
                    "openInterest": 1200,
                }],
            }
        ],
        current_price=100,
    )

    wide_call = next(item for item in result["candidates"] if item["strategy"] == "long_call")
    assert wide_call["execution_gate"] == "blocked"
    assert any("spread" in reason for reason in wide_call["execution_blockers"])
    assert result["strategy_summary"]["long_call"]["executable_quote_count"] == 0


def test_comparator_reports_no_model_probability_without_iv_or_time():
    result = OptionCandidateComparator().compare(
        expiration_data=[
            {
                "expiration": "2026-12-01",
                "calendar_days": 30,
                "trading_days": 21,
                "time_to_expiration_years": None,
                "calls": [_contract(100, 2.0, 2.2, iv=None)],
                "puts": [],
            }
        ],
        current_price=100,
    )

    call = result["candidates"][0]
    assert call["probability_of_touch_strike"] is None
    assert call["probability_of_profit_at_expiry"] is None
    assert call["expected_value_per_contract"] is None


def test_comparator_does_not_select_arbitrary_zero_max_profit_probability_strike():
    result = OptionCandidateComparator().compare(
        expiration_data=[
            {
                "expiration": "2026-12-01",
                "calendar_days": 30,
                "trading_days": 21,
                "time_to_expiration_years": 30 / 365,
                "calls": [],
                "puts": [_contract(100, 2.0, 2.2), _contract(95, 1.0, 1.2)],
            }
        ],
        current_price=100,
    )

    summary = result["strategy_summary"]["long_put"]
    assert summary["maximum_profit_probability_candidate"] is None
    assert summary["maximum_profit_probability_status"] == "zero_for_all_valid_candidates"
    assert summary["maximum_profit_probability_max"] == 0.0


def test_comparator_keeps_expiration_when_only_one_option_side_is_available():
    result = OptionCandidateComparator().compare(
        expiration_data=[
            {
                "expiration": "2026-12-01",
                "calendar_days": 30,
                "trading_days": 21,
                "time_to_expiration_years": 30 / 365,
                "calls": [_contract(100, 2.0, 2.2)],
                "puts": [],
            }
        ],
        current_price=100,
    )

    assert result["scope"]["expiration_count"] == 1
    assert {item["strategy"] for item in result["candidates"]} == {"long_call", "short_call"}
    assert result["strategy_summary"]["long_put"]["candidate_count"] == 0
    assert result["strategy_summary"]["short_put"]["candidate_count"] == 0


def test_quote_without_live_or_freshness_evidence_is_review_required_not_actionable():
    contract = _contract(100, 2.0, 2.2)
    for key in (
        "market_data_type", "data_source", "exchange", "quote_condition",
        "quote_condition_available", "quote_condition_source", "quote_observed_at",
        "observed_at", "open_interest_age_days",
    ):
        contract.pop(key, None)

    result = OptionCandidateComparator().compare(
        expiration_data=[{
            "expiration": "2026-12-01",
            "calendar_days": 30,
            "trading_days": 21,
            "time_to_expiration_years": 30 / 365,
            "calls": [contract],
            "puts": [],
        }],
        current_price=100,
    )

    call = result["candidates"][0]
    summary = result["strategy_summary"]["long_call"]
    assert call["execution_gate"] == "review_required"
    assert call["execution_review_reasons"]
    assert summary["executable_quote_count"] == 0
    assert summary["best_model_candidate"]["execution_gate"] == "review_required"
    assert summary["lowest_debit_candidate"] is not None


def test_recent_live_ibkr_observation_without_provider_asof_can_pass_freshness_gate():
    contract = _contract(100, 2.0, 2.2)
    contract.pop("source_timestamp", None)

    result = OptionCandidateComparator().compare(
        expiration_data=[{
            "expiration": "2026-12-01",
            "calendar_days": 30,
            "trading_days": 21,
            "time_to_expiration_years": 30 / 365,
            "calls": [contract],
            "puts": [],
        }],
        current_price=100,
    )

    call = next(item for item in result["candidates"] if item["strategy"] == "long_call")
    assert call["quote_quality"]["quote_freshness"] == "observed_recent"
    assert call["execution_gate"] == "pass"
    assert result["strategy_summary"]["long_call"]["executable_quote_count"] == 1


def test_comparator_uses_one_explicit_evaluation_time_for_quote_quality(monkeypatch):
    import calculation_layer.option_candidate_comparator as comparator_module

    observed_times = []
    original_assess = comparator_module.assess_ibkr_quote

    def assess_at_shared_time(contract, *, now=None):
        observed_times.append(now)
        return original_assess(contract, now=now)

    monkeypatch.setattr(
        comparator_module, "assess_ibkr_quote", assess_at_shared_time
    )
    evaluation_time = datetime(2026, 11, 1, 16, 0, tzinfo=timezone.utc)
    result = OptionCandidateComparator().compare(
        expiration_data=[{
            "expiration": "2026-12-01",
            "calendar_days": 30,
            "time_to_expiration_years": 30 / 365,
            "calls": [_contract(100, 2.0, 2.2)],
            "puts": [],
        }],
        current_price=100.0,
        fallback_volatility=0.30,
        evaluation_time=evaluation_time,
    )

    assert result["candidates"]
    assert observed_times
    assert all(observed == evaluation_time for observed in observed_times)


def test_provider_evidence_defects_are_review_required_until_all_three_resolve():
    contract = _contract(100, 2.0, 2.2)
    contract.update({
        "open_interest_as_of": "2020-01-01T16:00:00-05:00",
        "open_interest_as_of_source": "saved_local_oi_history",
    })
    for key in ("exchange", "quote_condition", "quote_condition_available"):
        contract.pop(key, None)

    result = OptionCandidateComparator().compare(
        expiration_data=[{
            "expiration": "2026-12-01",
            "calendar_days": 30,
            "trading_days": 21,
            "time_to_expiration_years": 30 / 365,
            "calls": [contract],
            "puts": [],
        }],
        current_price=100,
    )
    review = next(item for item in result["candidates"] if item["strategy"] == "long_call")
    assert review["execution_gate"] == "review_required"
    assert "quote-condition evidence is unavailable" in review["execution_review_reasons"]
    assert "open-interest freshness is not confirmed" in review["execution_review_reasons"]
    assert "quote exchange provenance is unavailable" in review["execution_review_reasons"]
    assert result["strategy_summary"]["long_call"]["executable_quote_count"] == 0
    assert result["strategy_summary"]["long_call"]["best_risk_adjusted_candidate"] is None
    assert result["overall_preferred_candidate"] is None

    resolved_contract = _contract(100, 2.0, 2.2)
    resolved = OptionCandidateComparator().compare(
        expiration_data=[{
            "expiration": "2026-12-01",
            "calendar_days": 30,
            "trading_days": 21,
            "time_to_expiration_years": 30 / 365,
            "calls": [resolved_contract],
            "puts": [],
        }],
        current_price=100,
    )
    passed = next(item for item in resolved["candidates"] if item["strategy"] == "long_call")
    assert passed["execution_gate"] == "pass"


def test_delayed_market_data_blocks_comparator_candidate():
    contract = _contract(100, 2.0, 2.2)
    contract["market_data_type"] = 2

    result = OptionCandidateComparator().compare(
        expiration_data=[{
            "expiration": "2026-12-01",
            "calendar_days": 30,
            "trading_days": 21,
            "time_to_expiration_years": 30 / 365,
            "calls": [contract],
            "puts": [],
        }],
        current_price=100,
        fallback_volatility=.30,
    )

    call = result["candidates"][0]
    assert call["execution_gate"] == "blocked"
    assert "delayed_or_frozen_market_data" in call["execution_blockers"]
    # The quote is not executable, but its valid premium can still support a
    # diagnostic model candidate.  Execution status remains visible on it.
    model_candidate = result["strategy_summary"]["long_call"]["best_model_candidate"]
    assert model_candidate is not None
    assert model_candidate["execution_gate"] == "blocked"
    assert model_candidate["expected_value_contractual_per_contract"] is not None
    assert result["scope"]["execution_candidate_rule"].startswith("execution_gate=pass")
    assert result["overall_model_candidate"] is None
    assert result['joint_decision']['selection_scope'] == 'independent_strategies'
    assert result['joint_decision']['strategy_summary']['long_call']['diagnostic_candidate'] is not None
    assert result['joint_decision']['strategy_summary']['long_call']['diagnostic_candidate']['execution_gate'] == 'blocked'


def test_comparator_rejects_prices_below_intrinsic_value_for_model_ranking():
    contract = _contract(110, 0.5, 0.6)
    result = OptionCandidateComparator().compare(
        expiration_data=[{
            "expiration": "2026-12-01",
            "calendar_days": 30,
            "trading_days": 21,
            "time_to_expiration_years": 30 / 365,
            "calls": [contract],
            "puts": [],
        }],
        current_price=120,
    )

    call = next(item for item in result["candidates"] if item["strategy"] == "long_call")
    assert call["intrinsic_value"] == 10.0
    assert call["entry_price_below_intrinsic"] is True
    assert call["ask_below_intrinsic"] is True
    assert call["price_validation_reason"].startswith("entry-side ask below intrinsic value")
    assert call["price_validation_status"] == "invalid"
    assert call["probability_of_profit_at_expiry"] is None
    assert call["expected_value_per_contract"] is None
    assert any("below intrinsic value" in item for item in call["execution_blockers"])


def test_comparator_rejects_subintrinsic_sell_bid_as_model_entry_price():
    contract = _contract(110, 10.0, 10.5)
    # A low displayed bid is not proof of bad provider data, but it cannot
    # support a model EV or executable recommendation for a short entry.
    contract["bid"] = 9.995
    contract["ask"] = 10.50

    result = OptionCandidateComparator().compare(
        expiration_data=[{
            "expiration": "2026-12-01",
            "calendar_days": 30,
            "trading_days": 21,
            "time_to_expiration_years": 30 / 365,
            "calls": [contract],
            "puts": [],
        }],
        current_price=120,
    )

    short_call = next(item for item in result["candidates"] if item["strategy"] == "short_call")
    assert short_call["entry_price_raw_below_intrinsic"] is True
    assert short_call["bid_below_intrinsic"] is True
    assert short_call["ask_below_intrinsic"] is False
    assert short_call["entry_price_below_intrinsic"] is True
    assert short_call["price_validation_status"] == "invalid"
    assert short_call["price_validation_reason"].startswith("entry-side bid below intrinsic")
    assert short_call["price_validation_tolerance"] == 0.0002
    assert short_call["probability_of_profit_at_expiry"] is None
    assert short_call["expected_value_contractual_per_contract"] is None
    assert any("entry-side bid" in item for item in short_call["execution_blockers"])


def test_comparator_rejects_subintrinsic_short_put_bid_too():
    contract = _contract(130, 9.5, 10.5)
    result = OptionCandidateComparator().compare(
        expiration_data=[{
            "expiration": "2026-12-01",
            "calendar_days": 30,
            "trading_days": 21,
            "time_to_expiration_years": 30 / 365,
            "calls": [],
            "puts": [contract],
        }],
        current_price=120,
    )

    short_put = next(item for item in result["candidates"] if item["strategy"] == "short_put")
    assert short_put["intrinsic_value"] == 10.0
    assert short_put["bid_below_intrinsic"] is True
    assert short_put["entry_price_below_intrinsic"] is True
    assert short_put["price_validation_status"] == "invalid"
    assert short_put["probability_of_profit_at_expiry"] is None
    assert short_put["expected_value_contractual_per_contract"] is None
    assert any("entry-side bid" in item for item in short_put["execution_blockers"])


def test_comparator_rejects_long_put_ask_below_intrinsic():
    contract = _contract(130, 9.5, 9.9)
    result = OptionCandidateComparator().compare(
        expiration_data=[{
            "expiration": "2026-12-01",
            "calendar_days": 30,
            "trading_days": 21,
            "time_to_expiration_years": 30 / 365,
            "calls": [],
            "puts": [contract],
        }],
        current_price=120,
    )

    long_put = next(item for item in result["candidates"] if item["strategy"] == "long_put")
    assert long_put["intrinsic_value"] == 10.0
    assert long_put["ask_below_intrinsic"] is True
    assert long_put["entry_price_below_intrinsic"] is True
    assert long_put["price_validation_status"] == "invalid"
    assert long_put["probability_of_profit_at_expiry"] is None


def test_comparator_keeps_reference_below_intrinsic_as_review_diagnostic():
    contract = _contract(110, 10.0, 10.5)
    # The entry ask is valid. The non-executable reference mark is retained as
    # a review diagnostic without suppressing the entry-price model estimate.
    contract["markPrice"] = 0.5
    contract["lastPrice"] = 0.5

    result = OptionCandidateComparator().compare(
        expiration_data=[{
            "expiration": "2026-12-01",
            "calendar_days": 30,
            "trading_days": 21,
            "time_to_expiration_years": 30 / 365,
            "calls": [contract],
            "puts": [],
        }],
        current_price=120,
    )

    call = next(item for item in result["candidates"] if item["strategy"] == "long_call")
    assert call["entry_price_below_intrinsic"] is False
    assert call["reference_price_below_intrinsic"] is True
    assert call["price_validation_status"] == "valid"
    assert call["probability_of_profit_at_expiry"] is not None
    assert call["expected_value_per_contract"] is not None
    assert call["execution_gate"] == "review_required"


def test_reference_only_price_cannot_produce_cost_probability_or_model_ranking():
    contract = _contract(100, 2.0, 2.2)
    contract["ask"] = None
    contract["conId"] = 123456
    contract["localSymbol"] = "AAPL  261218C00100000"

    result = OptionCandidateComparator().compare(
        expiration_data=[{
            "expiration": "2026-12-18",
            "calendar_days": 44,
            "trading_days": 31,
            "time_to_expiration_years": 44 / 365,
            "calls": [contract],
            "puts": [],
        }],
        current_price=100,
    )

    call = next(item for item in result["candidates"] if item["strategy"] == "long_call")
    assert call["entry_price_source"] == "mark_reference"
    assert call["price_validation_status"] == "reference_only"
    assert call["entry_cost_per_contract"] is None
    assert call["probability_of_profit_at_expiry"] is None
    assert call["expected_value_contractual_per_contract"] is None
    assert call["contract_identity"]["conId"] == 123456
    assert call["contract_identity"]["localSymbol"] == "AAPL  261218C00100000"
    assert result["strategy_summary"]["long_call"]["best_model_candidate"] is None
    assert result["strategy_summary"]["long_call"]["lowest_debit_candidate"] is None


def test_comparator_falls_back_to_snake_case_open_interest_when_camel_case_is_null():
    for camel_case_value in (None, float("nan")):
        contract = _contract(100, 2.0, 2.2)
        contract["openInterest"] = camel_case_value
        contract["open_interest"] = 19475

        result = OptionCandidateComparator().compare(
            expiration_data=[{
                "expiration": "2026-12-01",
                "calendar_days": 30,
                "trading_days": 21,
                "time_to_expiration_years": 30 / 365,
                "calls": [contract],
                "puts": [],
            }],
            current_price=100,
        )

        call = next(item for item in result["candidates"] if item["strategy"] == "long_call")
        assert call["open_interest"] == 19475
        assert call["quote_quality"]["open_interest"] == 19475
        assert "liquidity screen" not in " ".join(call["execution_blockers"])


def test_comparator_skips_nan_effective_iv_source_and_uses_ibkr_source():
    contract = _contract(100, 2.0, 2.2)
    contract["iv_source_effective"] = float("nan")
    contract["iv_source"] = "ibkr_snapshot"

    result = OptionCandidateComparator().compare(
        expiration_data=[{
            "expiration": "2026-12-01",
            "calendar_days": 30,
            "trading_days": 21,
            "time_to_expiration_years": 30 / 365,
            "calls": [contract],
            "puts": [],
        }],
        current_price=100,
    )

    call = next(item for item in result["candidates"] if item["strategy"] == "long_call")
    assert call["volatility_source"] == "contract_iv"
    from calculation_layer.report_formula_audit import audit_option_candidates

    audit = audit_option_candidates([call], source_chains=[{
        "expiration": "2026-12-01",
        "calls": [contract],
        "puts": [],
    }])
    assert audit["iv_source_mismatch_count"] == 0


def test_comparator_uses_explicit_percent_and_decimal_iv_units_for_low_iv():
    contract = _contract(100, 2.0, 2.2)
    contract["impliedVolatility"] = 1.5
    contract["implied_volatility_percent"] = 1.5
    contract["implied_volatility_decimal"] = 0.015

    result = OptionCandidateComparator().compare(
        expiration_data=[{
            "expiration": "2026-12-01",
            "calendar_days": 30,
            "trading_days": 21,
            "time_to_expiration_years": 30 / 365,
            "calls": [contract],
            "puts": [],
        }],
        current_price=100,
    )

    call = next(item for item in result["candidates"] if item["strategy"] == "long_call")
    assert call["iv"] == 0.015
    assert call["volatility_unit_status"] == "consistent"
    assert call["probability_of_profit_at_expiry"] is not None


def test_comparator_suppresses_probability_when_iv_unit_fields_conflict():
    contract = _contract(100, 2.0, 2.2)
    contract["impliedVolatility"] = 30.0
    contract["implied_volatility_percent"] = 30.0
    contract["implied_volatility_decimal"] = 0.60

    result = OptionCandidateComparator().compare(
        expiration_data=[{
            "expiration": "2026-12-01",
            "calendar_days": 30,
            "trading_days": 21,
            "time_to_expiration_years": 30 / 365,
            "calls": [contract],
            "puts": [],
        }],
        current_price=100,
        fallback_volatility=0.30,
    )

    call = next(item for item in result["candidates"] if item["strategy"] == "long_call")
    assert call["iv"] is None
    assert call["volatility_unit_status"] == "conflict"
    assert call["probability_of_profit_at_expiry"] is None
    assert call["probability_unavailable_reason"] == "contract IV percent and decimal fields disagree"


def test_comparator_respects_explicit_decimal_unit_for_high_historical_volatility():
    contract = _contract(100, 2.0, 2.2, iv=None)
    result = OptionCandidateComparator().compare(
        expiration_data=[{
            "expiration": "2026-12-01",
            "calendar_days": 30,
            "trading_days": 21,
            "time_to_expiration_years": 30 / 365,
            "calls": [contract],
            "puts": [],
        }],
        current_price=100,
        fallback_volatility=2.5,
        fallback_volatility_unit="decimal",
    )

    call = next(item for item in result["candidates"] if item["strategy"] == "long_call")
    assert call["iv"] == 2.5
    assert call["volatility_source"] == "historical_volatility_fallback"
    assert call["volatility_input_basis"] == "historical_volatility_decimal"


def test_comparator_converts_percent_historical_volatility_only_when_declared():
    contract = _contract(100, 2.0, 2.2, iv=None)
    result = OptionCandidateComparator().compare(
        expiration_data=[{
            "expiration": "2026-12-01",
            "calendar_days": 30,
            "trading_days": 21,
            "time_to_expiration_years": 30 / 365,
            "calls": [contract],
            "puts": [],
        }],
        current_price=100,
        fallback_volatility=250.0,
        fallback_volatility_unit="percent",
    )

    call = next(item for item in result["candidates"] if item["strategy"] == "long_call")
    assert call["iv"] == 2.5
    assert call["volatility_source"] == "historical_volatility_fallback"
