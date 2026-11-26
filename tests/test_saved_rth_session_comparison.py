from copy import deepcopy

import pytest

from scripts.compare_saved_rth_sessions import build_comparison


def _observation(day, time, con_id=101, *, bid=2.0, ask=2.2, strategy="long_call"):
    captured_at = f"{day}T{time}:00+00:00"
    identity = {
        "ticker": "NVDA", "expiration": "2026-12-31", "right": "C",
        "strike": 150.0, "currency": "USD", "multiplier": 100,
        "conId": con_id, "localSymbol": "NVDA  261231C00150000",
    }
    quote = {
        **identity, "contract_identity": deepcopy(identity),
        "bid": bid, "ask": ask, "delta": 0.3, "gamma": 0.02,
        "theta": -0.1, "vega": 0.2, "implied_volatility_percent": 40.0,
        "volume": 10, "open_interest": 100, "open_interest_as_of": None,
        "open_interest_freshness": "unknown", "quote_condition_available": False,
        "market_data_type": 1, "outside_rth": False,
        "quote_observed_at": captured_at, "source_timestamp": None,
    }
    return {
        "analysis_id": f"{day}-{time}-{con_id}-{strategy}", "ticker": "NVDA",
        "expiration": "2026-12-31", "captured_at": captured_at,
        "strike": 150.0, "contract_identity": deepcopy(identity),
        "quote": quote, "strategy": strategy, "market_data_type": 1,
        "outside_rth": False, "execution_blocked": True,
        "ranking_eligibility": "diagnostic_only",
        "quote_condition_available": False, "open_interest_freshness": "unknown",
    }


def test_comparison_uses_latest_same_contract_quote_per_eastern_day_and_keeps_gates():
    payload = {"captured": [
        _observation("2026-11-17", "16:00", bid=2.0, ask=2.2),
        _observation("2026-11-17", "17:00", bid=2.1, ask=2.3, strategy="short_call"),
        _observation("2026-11-18", "17:00", bid=1.8, ask=2.0),
        _observation("2026-11-18", "17:00", bid=1.8, ask=2.0, strategy="short_call"),
        _observation("2026-11-18", "17:00", con_id=202, bid=3.0, ask=3.2),
    ]}

    result = build_comparison(
        payload, ticker="nvda", expiration="2026-12-31",
        baseline_date="2026-11-17", followup_date="2026-11-18",
    )

    assert result["status"] == "comparison_ready_with_limitations"
    assert result["counts"]["baseline"]["matching_observations"] == 2
    assert result["counts"]["baseline"]["unique_contracts"] == 1
    assert result["counts"]["followup"]["unique_contracts"] == 2
    assert result["counts"]["matched_contracts"] == 1
    pair = result["pairs"][0]
    assert pair["con_id"] == "101"
    assert pair["baseline"]["values"]["bid"] == 2.1
    assert pair["field_changes"]["bid"]["change"] == pytest.approx(-0.3)
    assert pair["field_changes"]["spread"]["before"] == pytest.approx(0.2)
    assert "quote_condition_unverified" in pair["followup"]["execution_limitations"]
    assert "open_interest_as_of_unavailable" in pair["followup"]["execution_limitations"]
    assert result["checks"]["empirical_outcome_labels_applied"] == 0
    assert result["checks"]["provider_price_truth_verified"] is False


def test_comparison_rejects_two_utc_times_from_same_eastern_date():
    with pytest.raises(ValueError, match="different US Eastern dates"):
        build_comparison(
            {"captured": []}, ticker="NVDA", expiration="2026-12-31",
            baseline_date="2026-11-18", followup_date="2026-11-18",
        )


def test_comparison_flags_contract_term_change_for_same_con_id():
    before = _observation("2026-11-17", "17:00")
    after = _observation("2026-11-18", "17:00")
    after["contract_identity"]["strike"] = 155.0
    after["quote"]["strike"] = 155.0
    after["quote"]["contract_identity"]["strike"] = 155.0
    result = build_comparison(
        {"captured": [before, after]}, ticker="NVDA", expiration="2026-12-31",
        baseline_date="2026-11-17", followup_date="2026-11-18",
    )
    assert result["status"] == "failed"
    assert result["errors"] == [{
        "check": "stable_contract_terms_across_dates", "con_id": "101",
        "field": "strike", "before": 150.0, "after": 155.0,
    }]


def test_comparison_with_no_common_contracts_does_not_report_success():
    result = build_comparison(
        {"captured": [
            _observation("2026-11-17", "17:00", con_id=101),
            _observation("2026-11-18", "17:00", con_id=202),
        ]},
        ticker="NVDA", expiration="2026-12-31",
        baseline_date="2026-11-17", followup_date="2026-11-18",
    )
    assert result["status"] == "no_matching_contracts"
    assert result["checks"]["exact_con_id_matching"] == "NO_MATCH"
    assert "absence from this artifact" in result["coverage_scope"]


def test_comparison_requires_complete_stable_identity_terms():
    before = _observation("2026-11-17", "17:00")
    after = _observation("2026-11-18", "17:00")
    before["contract_identity"].pop("currency")
    after["contract_identity"].pop("currency")
    before["quote"]["contract_identity"].pop("currency")
    after["quote"]["contract_identity"].pop("currency")
    before["quote"].pop("currency")
    after["quote"].pop("currency")
    result = build_comparison(
        {"captured": [before, after]}, ticker="NVDA", expiration="2026-12-31",
        baseline_date="2026-11-17", followup_date="2026-11-18",
    )
    assert result["status"] == "failed"
    assert result["errors"][0]["field"] == "currency"
