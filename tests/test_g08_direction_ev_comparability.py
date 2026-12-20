from calculation_layer.cross_ticker_ranker import rank_candidates
from calculation_layer.expected_value_engine import ExpectedValueEngine


def _complete_row(**overrides):
    row = {
        "status": "priced",
        "strategy": "long_call",
        "ticker": "AAPL",
        "expiration": "2099-12-31",
        "strike": 100.0,
        "current_price": 100.0,
        "entry_premium": 2.2,
        "bid": 2.0,
        "ask": 2.2,
        "entry_basis": "ask",
        "multiplier": 100,
        "currency": "USD",
        "data_quality": "good",
        "delta": 0.50,
        "gamma": 0.02,
        "theta": -0.03,
        "vega": 0.12,
        "greeks_source": "ibkr_snapshot",
        "implied_volatility_percent": 30.0,
        "realized_volatility_pct": 25.0,
        "surface_dislocation_percent_points": 0.0,
        "open_interest": 1200,
        "volume": 250,
        "spread_pct": 9.52,
        "contractual_expected_value_per_contract": 12.0,
        "contractual_ev_verified": True,
        "contractual_expected_return_ratio": 0.05,
        "contractual_probability_of_profit": 0.55,
        "expected_value_per_contract": 12.0,
        "expected_value": 12.0,
        "probability_of_profit": 0.55,
        "expected_return_ratio": 0.05,
        "expected_value_model": "test_contractual_model",
        "execution_blocked": False,
        "ranking_eligibility": "review_candidate",
    }
    row.update(overrides)
    return row


def test_direction_flip_does_not_change_contractual_ev():
    engine = ExpectedValueEngine()
    common = dict(
        current_price=100.0,
        strike=105.0,
        premium=3.0,
        option_type="call",
        strategy_type="long_call",
        days_to_expiration=35,
        annualized_volatility=0.30,
        contract_multiplier=100,
        contractual_only=True,
    )
    bullish = engine.evaluate_option_trade(
        **common, direction_bias="bullish", direction_strength=0.9,
    )
    bearish = engine.evaluate_option_trade(
        **common, direction_bias="bearish", direction_strength=0.1,
    )
    assert bullish["expected_value_per_contract"] == bearish["expected_value_per_contract"]
    assert bullish["probability_of_profit"] == bearish["probability_of_profit"]
    assert bullish["valuation_scope"] == "contractual"


def test_unverified_supplied_ev_is_diagnostic_only():
    row = rank_candidates([{
        "status": "priced",
        "strategy": "long_call",
        "expected_value_per_contract": 999.0,
        "data_quality": "good",
    }])[0]
    assert row["expected_value_per_contract"] is None
    assert row["diagnostic_expected_value_per_contract"] == 999.0
    assert row["ranking_score"] is None
    assert row["ranking_eligibility"] == "diagnostic_only"
    assert row["ranking_disposition"] == "do_not_treat_as_trade_recommendation"


def test_incomplete_row_cannot_enter_strategy_top_three():
    complete = _complete_row(strike=101.0)
    incomplete = _complete_row(
        strike=99.0,
        open_interest=None,
        volume=None,
        spread_pct=None,
    )
    ranked = rank_candidates([incomplete, complete], limit=2)
    complete_row = next(row for row in ranked if row["strike"] == 101.0)
    incomplete_row = next(row for row in ranked if row["strike"] == 99.0)
    assert complete_row["ranking_score"] is not None
    assert incomplete_row["ranking_score"] is None
    assert incomplete_row["ranking_eligibility"] == "diagnostic_only"
    assert "liquidity" in incomplete_row["ranking_input_gaps"]
    assert incomplete_row["strategy_rank"] is None
    assert incomplete_row["strategy_top_flag"] is False


def test_h07_ranker_distrusts_unverified_caller_contractual_field():
    row = rank_candidates([{
        "status": "priced",
        "strategy": "long_call",
        "contractual_expected_value_per_contract": 777.0,
        "data_quality": "good",
    }])[0]
    assert row["contractual_expected_value_per_contract"] is None
    assert row["diagnostic_expected_value_per_contract"] == 777.0
    assert row["ranking_eligibility"] == "diagnostic_only"
    assert row["strategy_rank"] is None
    assert row["strategy_top_flag"] is False


def test_h07_volatility_units_no_clamp_and_strict_helper():
    import pytest
    from calculation_layer.volatility_units import decimal_vol, strict_decimal_vol

    assert decimal_vol(600.0, explicit_percent=True) is None
    assert strict_decimal_vol(30.0, unit="percent") == pytest.approx(0.30)
    assert strict_decimal_vol(0.30, unit="decimal") == pytest.approx(0.30)
    assert strict_decimal_vol(600.0, unit="percent") is None
    with pytest.raises(ValueError, match="explicit volatility unit required"):
        strict_decimal_vol(30.0, unit="unknown")
