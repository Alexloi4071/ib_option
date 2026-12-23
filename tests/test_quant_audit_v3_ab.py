"""Regression tests for quant_risk_audit_v3.md Batch A & B (2 CRITICAL + 12 HIGH)."""

from __future__ import annotations

import math
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from calculation_layer.american_option_pricer import AmericanOptionPricer
from calculation_layer.module15_black_scholes import BlackScholesCalculator
from calculation_layer.module16_greeks import GreeksCalculator
from calculation_layer.module25_volatility_smile import VolatilitySmileAnalyzer
from calculation_layer.module2_fair_value import FairValueCalculator
from data_layer.data_validator import DataValidator
from data_layer.ibkr_client import (
    IBKRClient,
    MARKET_DATA_TYPE_DELAYED,
    MARKET_DATA_TYPE_DELAYED_FROZEN,
)
from output_layer.report_generator import ReportGenerator, _final_module22_report


def _make_stub_client(is_connected: bool = False, is_rth: bool = True) -> IBKRClient:
    client = IBKRClient.__new__(IBKRClient)
    client.ib = MagicMock()
    client.ib.isConnected.return_value = is_connected
    client.connected = False
    client._connection_verified = False
    client._market_data_type_override = None
    client._live_market_data_conflict_detected = False
    client._current_market_data_type = None
    client._smart_component_maps = {}
    client._option_chain_definitions_cache = {}
    client._stock_quote_monitors = {}
    client.client_id = 99
    client.host = "127.0.0.1"
    client.port = 4002
    client.read_only = True
    client.max_retries = 1
    client.connection_attempts = 0
    client.max_connection_attempts = 1
    client._last_ib_error_code = None
    client._last_ib_error_message = ""
    client._record_error = MagicMock()
    client.stop_stock_quote_monitors = MagicMock()
    client.is_rth = MagicMock(return_value=is_rth)
    return client


def test_a1_01_moneyness_bucket_iv_not_scaled_100x():
    analyzer = VolatilitySmileAnalyzer()
    calls = [{"strike": 100.0, "impliedVolatility": 0.30, "volume": 10}]
    puts = [{"strike": 100.0, "impliedVolatility": 0.32, "volume": 12}]
    buckets = analyzer._create_moneyness_buckets(calls, puts, 100.0, 100.0)
    atm = next(b for b in buckets if math.isclose(b.moneyness_pct, 1.0))
    assert math.isclose(atm.call_iv, 0.30, rel_tol=1e-6)
    assert math.isclose(atm.put_iv, 0.32, rel_tol=1e-6)
    d = atm.to_dict()
    assert math.isclose(d["call_iv"], 30.0, abs_tol=0.01)
    assert math.isclose(d["put_iv"], 32.0, abs_tol=0.01)
    assert math.isclose(d["avg_iv"], 31.0, abs_tol=0.01)


def test_a1_02_bs_rejects_nan_or_bool_dividend_yield():
    pricer = BlackScholesCalculator()
    with pytest.raises(ValueError):
        pricer.calculate_option_price(
            stock_price=100.0,
            strike_price=100.0,
            risk_free_rate=0.04,
            time_to_expiration=0.25,
            volatility=0.25,
            option_type="call",
            dividend_yield=float("nan"),
        )
    with pytest.raises(ValueError):
        pricer.calculate_option_price(
            stock_price=100.0,
            strike_price=100.0,
            risk_free_rate=0.04,
            time_to_expiration=0.25,
            volatility=0.25,
            option_type="call",
            dividend_yield=True,  # type: ignore[arg-type]
        )


def test_a1_03_module2_respects_day_count_basis():
    calc = FairValueCalculator()
    r_td = calc.calculate(
        stock_price=100.0,
        risk_free_rate=5.0,
        days_to_expiration=21,
        day_count_basis="trading_days",
    )
    r_cd = calc.calculate(
        stock_price=100.0,
        risk_free_rate=5.0,
        days_to_expiration=21,
        day_count_basis="calendar_days",
    )
    assert math.isclose(r_td.fair_value, 100.0 * math.exp(0.05 * (21 / 252.0)), rel_tol=1e-6)
    assert math.isclose(r_cd.fair_value, 100.0 * math.exp(0.05 * (21 / 365.0)), rel_tol=1e-6)
    assert r_td.fair_value > r_cd.fair_value


def test_a1_04_american_all_greeks_boundary_inputs():
    calc = GreeksCalculator()
    for kwargs in (
        dict(volatility=5.0, risk_free_rate=0.05),
        dict(volatility=0.30, risk_free_rate=0.5),
        dict(volatility=0.30, risk_free_rate=-0.10),
        dict(volatility=0.004, risk_free_rate=0.05),
    ):
        res = calc.calculate_all_greeks(
            stock_price=100.0,
            strike_price=100.0,
            time_to_expiration=1.0,
            option_type="put",
            is_american=True,
            **kwargs,
        )
        assert math.isfinite(res.vega)
        assert math.isfinite(res.rho)
        if kwargs["risk_free_rate"] == -0.10:
            assert res.rho != 0.0


def test_a1_05_american_pricer_extreme_and_tiny_vol():
    pricer = AmericanOptionPricer()
    with pytest.raises(ValueError):
        pricer.price_binomial_tree(
            S=100.0, K=100.0, T=0.5, r=0.04, sigma=1e-20, option_type="call", steps=100
        )
    with pytest.raises(ValueError):
        pricer.price_binomial_tree(
            S=100.0, K=100.0, T=0.5, r=0.04, sigma=1000.0, option_type="call", steps=100
        )


def test_a2_01_disconnect_and_stale_connected_flag():
    client = _make_stub_client(is_connected=False)
    client.connected = True
    client._connection_verified = True
    client.disconnect()
    assert client.connected is False
    assert client._connection_verified is False

    # Simulate unexpected socket drop when connect() is invoked again
    client.connected = True
    client._connection_verified = True
    client.ib.isConnected.return_value = False
    client.ib.connect.side_effect = RuntimeError("refused")
    assert client.connect() is False
    assert client.connected is False
    assert client._connection_verified is False


def test_a2_03_10197_after_hours_keeps_delayed_frozen():
    client = _make_stub_client(is_connected=True, is_rth=False)
    client._live_market_data_conflict_detected = True
    assert client._determine_market_data_type() == MARKET_DATA_TYPE_DELAYED_FROZEN

    client.is_rth.return_value = True
    assert client._determine_market_data_type() == MARKET_DATA_TYPE_DELAYED


def test_a2_04_data_validator_rejects_nan_inf_dblmax_bool():
    base = {
        "ticker": "META",
        "current_price": 500.0,
        "implied_volatility": 0.30,
        "risk_free_rate": 4.2,
    }
    assert DataValidator.validate_stock_data(dict(base)) is True
    for bad in (float("nan"), float("inf"), 1.7976931348623157e308, True):
        for field in ("current_price", "implied_volatility", "risk_free_rate"):
            d = dict(base)
            d[field] = bad
            assert DataValidator.validate_stock_data(d) is False


def test_a2_05_crossed_market_not_counted_as_two_sided():
    client = _make_stub_client(is_connected=True)
    contract = SimpleNamespace(right="C")
    ticker = SimpleNamespace(
        bid=5.0,
        ask=4.0,
        last=None,
        markPrice=None,
        callOpenInterest=10,
        volume=1,
        modelGreeks=None,
        quoteCondition=None,
        quote_condition=None,
        bidExchange=None,
        askExchange=None,
        lastExchange=None,
    )
    client.ib.ticker.return_value = ticker
    stats = client._option_snapshot_wait_stats([contract])
    assert stats["two_sided_quote_count"] == 0
    assert stats["wide_spread_count"] == 0


def test_a2_02_06_dblmax_and_inf_sentinels_filtered():
    client = _make_stub_client(is_connected=True)
    assert client._finite_ibkr_number(1.7976931348623157e308) is None
    assert client._finite_ibkr_number(float("inf")) is None
    assert client._optional_int(float("inf")) is None
    assert client._is_valid_price(1.7976931348623157e308) is False


def test_a3_01_02_03_report_generator_handles_none_values():
    rg = ReportGenerator()

    m26 = {
        "status": "success",
        "long_call": {
            "status": "success",
            "input": {"strike_price": 100.0, "premium": 5.0},
            "cost_analysis": {"total_cost": None, "max_loss": None},
            "breakeven": {"price": None, "distance_pct": None, "interpretation": ""},
            "leverage": {"effective_leverage": None, "rating": "", "explanation": ""},
            "score": {"total_score": 50, "grade": "C"},
            "theta_analysis": {"daily_decay_dollar": None, "risk_level": ""},
        },
        "long_put": {
            "status": "success",
            "input": {"strike_price": 100.0, "premium": 5.0},
            "cost_analysis": {"total_cost": None, "max_loss": None},
            "breakeven": {"price": None, "distance_pct": None, "interpretation": ""},
            "leverage": {"effective_leverage": None, "rating": "", "explanation": ""},
            "score": {"total_score": 50, "grade": "C"},
            "theta_analysis": {"daily_decay_dollar": None, "risk_level": ""},
        },
    }
    txt26 = rg._format_module26_long_option_analysis(m26)
    assert ("N/A" in txt26) or ("不適用" in txt26)

    m28 = {
        "status": "success",
        "capital_usd": 10000.0,
        "risk_level": "moderate",
        "option_info": {"premium_per_share": 5.0, "cost_per_contract": None},
        "position_recommendation": {
            "recommended_contracts": 0,
            "max_contracts": 0,
            "actual_investment_usd": None,
            "investment_pct": None,
        },
        "risk_analysis": {
            "strategy_type": "short_call",
            "max_loss_usd": None,
            "max_loss_pct": None,
            "risk_rating": "extreme",
        },
        "stop_loss": {
            "suggested_stop_loss_pct": 100,
            "stop_loss_price": None,
            "stop_loss_amount_usd": None,
        },
    }
    txt28 = rg._format_module28_position_calculator(m28)
    assert "無限/未知" in txt28

    m22 = {
        "status": "success",
        "long_call": {
            "top_recommendations": [
                {
                    "expected_value_score": 55.0,
                    "expected_value_per_contract": None,
                    "expected_return_ratio": None,
                    "probability_of_profit": None,
                    "expected_value_model": "v2",
                    "event_volatility_adjustment_per_contract": None,
                    "surface_dislocation_adjustment_per_contract": None,
                    "variance_premium_adjustment_per_contract": None,
                }
            ]
        },
    }
    txt22 = _final_module22_report(rg, m22)
    assert ("N/A" in txt22) or ("不適用" in txt22)
