import math

from calculation_layer.expected_value_engine import ExpectedValueEngine
from calculation_layer.joint_option_decision import build_joint_decision
from calculation_layer.module15_black_scholes import BlackScholesCalculator
from calculation_layer.module1_support_resistance import (
    SupportResistanceCalculator,
    anchor_price_to_range,
    price_distance_in_sigma,
)


def test_s21_lognormal_68_anchor_sigma_distance():
    calc = SupportResistanceCalculator()
    res = calc.calculate(stock_price=100.0, implied_volatility=30.0, days_to_expiration=365, z_score=1.0)
    sup_anchor = res.anchor_price(res.support_level)
    res_anchor = res.anchor_price(res.resistance_level)
    assert math.isclose(sup_anchor["distance_in_sigma"], -1.0, abs_tol=0.01)
    assert math.isclose(res_anchor["distance_in_sigma"], 1.0, abs_tol=0.01)
    assert sup_anchor["within_68_pct"] is True
    assert res_anchor["within_68_pct"] is True
    far = anchor_price_to_range(100.0, 160.0, 0.30)
    assert far["within_68_pct"] is False
    assert far["position_label"] == "above_1sigma"
    assert price_distance_in_sigma(100.0, 70.0, 0.30) < -1.0


def test_s21_butterfly_rnd_and_dual_engine_ev():
    bs = BlackScholesCalculator()
    spot, t, sigma = 100.0, 0.25, 0.30
    strikes = list(range(70, 135, 5))
    quotes = [
        (float(k), bs.calculate_option_price(
            stock_price=spot, strike_price=float(k), time_to_expiration=t,
            risk_free_rate=0.0, volatility=sigma, option_type="call",
            log_validation_warnings=False,
        ).option_price)
        for k in strikes
    ]
    rnd = ExpectedValueEngine.build_butterfly_rnd(quotes, option_type="call", risk_free_rate=0.0, horizon_years=t)
    assert rnd["status"] == "available"
    assert math.isclose(sum(pt["probability"] for pt in rnd["points"]), 1.0, abs_tol=1e-6)
    assert 96.0 <= rnd["expected_terminal_price"] <= 104.0

    # Insufficient strikes fail closed.
    assert ExpectedValueEngine.build_butterfly_rnd(quotes[:3])["status"] == "unavailable"
    # Severely non-convex chain fails closed.
    bad_quotes = [(80.0, 10.0), (90.0, 15.0), (100.0, 1.0), (110.0, 12.0), (120.0, 0.5)]
    assert ExpectedValueEngine.build_butterfly_rnd(bad_quotes)["status"] == "unavailable"

    engine = ExpectedValueEngine(contract_multiplier=100)
    # Missing cost inputs must NOT fabricate 0.0.
    no_cost = engine.evaluate_option_trade(
        current_price=spot, strike=105.0, premium=3.0, option_type="call",
        strategy_type="long_call", days_to_expiration=91, annualized_volatility=sigma,
        contractual_only=True, time_to_expiration_years=t,
        theta_daily=-0.05, gamma=0.02, vega=0.12, iv_rank=75.0,
        event_volatility_context={"days_to_event": 5},
        implied_rnd=rnd,
    )
    assert no_cost["cost_basis_status"] == "excluded_missing_cost_inputs"
    assert no_cost["net_ev_after_costs_per_contract"] is None
    assert no_cost["implied_rnd_comparison"]["status"] == "available"
    gd = no_cost["greek_diagnostics"]
    assert math.isclose(gd["daily_gamma_theta_breakeven_move"], math.sqrt(2 * 0.05 / 0.02), abs_tol=1e-4)
    assert math.isclose(gd["theta_daily_pct_of_premium"], 0.05 / 3.0 * 100.0, abs_tol=1e-3)
    assert gd["elevated_event_iv_crush_risk"] is True

    with_cost = engine.evaluate_option_trade(
        current_price=spot, strike=105.0, premium=3.0, option_type="call",
        strategy_type="long_call", days_to_expiration=91, annualized_volatility=sigma,
        contractual_only=True, time_to_expiration_years=t,
        slippage_per_contract=4.0, commission_per_contract=1.5,
    )
    assert with_cost["cost_basis_status"] == "complete"
    assert math.isclose(
        with_cost["net_ev_after_costs_per_contract"],
        round(with_cost["expected_value_per_contract"] - 5.5, 2),
        abs_tol=0.01,
    )


def test_s21_joint_decision_attaches_68_anchor_and_rnd():
    bs = BlackScholesCalculator()
    spot, t, sigma = 100.0, 0.25, 0.30
    quotes = [
        (float(k), bs.calculate_option_price(
            stock_price=spot, strike_price=float(k), time_to_expiration=t,
            risk_free_rate=0.0, volatility=sigma, option_type="call",
            log_validation_warnings=False,
        ).option_price)
        for k in range(70, 135, 5)
    ]
    rnd = ExpectedValueEngine.build_butterfly_rnd(quotes, horizon_years=t)
    candidates = [{
        "strategy": "long_call", "expiration": "2027-03-19", "strike": 105.0,
        "contract_multiplier": 100, "entry_premium_per_share": 3.0,
        "time_to_expiration_years": t, "price_validation_status": "valid",
        "execution_gate": "pass", "underlying_price": spot,
    }]
    out = build_joint_decision(
        candidates, current_price=spot, forecast_volatility=sigma,
        forecast_source="hv_20", direction_bias="bullish",
        anchor_68_bounds=(85.0, 115.0), implied_rnd=rnd,
    )
    assert out["anchor_68_bounds"] == [85.0, 115.0]
    assert out["implied_rnd_status"] == "available"
    row_metrics = out["strategy_summary"]["long_call"]["diagnostic_candidate"]["joint_metrics"]
    assert row_metrics["anchor_68_distance_sigma"] is not None
    assert row_metrics["within_68_range"] is True
    assert row_metrics["ev_at_implied_rnd_per_contract"] is not None
