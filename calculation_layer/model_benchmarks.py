"""Independent numerical checks for the option calculation layer.

The production calculators are intentionally treated as the system under test.
The reference Black--Scholes and Greeks formulas in this module use only
``math.erf`` and do not call the implementation being checked.  The benchmark
is a release/acceptance aid; it does not turn model probabilities into
empirical win rates.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, asdict
from datetime import datetime
from typing import Any, Callable, Dict, List

from calculation_layer.american_option_pricer import AmericanOptionPricer
from calculation_layer.module15_black_scholes import BlackScholesCalculator
from calculation_layer.module16_greeks import GreeksCalculator
from calculation_layer.module17_implied_volatility import ImpliedVolatilityCalculator
from calculation_layer.unified_contract_evaluator import UnifiedContractEvaluator
from utils.options_calendar import EASTERN, time_to_option_expiration_years
from utils.option_contract_terms import resolve_contract_multiplier


def _normal_cdf(value: float) -> float:
    return 0.5 * (1.0 + math.erf(float(value) / math.sqrt(2.0)))


def _normal_pdf(value: float) -> float:
    return math.exp(-0.5 * float(value) ** 2) / math.sqrt(2.0 * math.pi)


def reference_black_scholes(
    stock_price: float,
    strike_price: float,
    risk_free_rate: float,
    time_to_expiration: float,
    volatility: float,
    option_type: str,
    dividend_yield: float = 0.0,
) -> float:
    """Return an independent continuous-dividend European BS value."""
    s = float(stock_price)
    k = float(strike_price)
    r = float(risk_free_rate)
    t = float(time_to_expiration)
    sigma = float(volatility)
    q = float(dividend_yield)
    if min(s, k, t, sigma) <= 0 or not all(math.isfinite(x) for x in (s, k, r, t, sigma, q)):
        raise ValueError("reference Black-Scholes inputs must be finite and positive where required")
    root_t = math.sqrt(t)
    d1 = (math.log(s / k) + (r - q + 0.5 * sigma * sigma) * t) / (sigma * root_t)
    d2 = d1 - sigma * root_t
    discounted_spot = s * math.exp(-q * t)
    discounted_strike = k * math.exp(-r * t)
    normalized = str(option_type).lower()
    if normalized in {"call", "c"}:
        return discounted_spot * _normal_cdf(d1) - discounted_strike * _normal_cdf(d2)
    if normalized in {"put", "p"}:
        return discounted_strike * _normal_cdf(-d2) - discounted_spot * _normal_cdf(-d1)
    raise ValueError("option_type must be call or put")


def reference_greeks(
    stock_price: float,
    strike_price: float,
    risk_free_rate: float,
    time_to_expiration: float,
    volatility: float,
    option_type: str,
    dividend_yield: float = 0.0,
) -> Dict[str, float]:
    """Return independent European Greeks with the system's published units."""
    s = float(stock_price)
    k = float(strike_price)
    r = float(risk_free_rate)
    t = float(time_to_expiration)
    sigma = float(volatility)
    q = float(dividend_yield)
    root_t = math.sqrt(t)
    d1 = (math.log(s / k) + (r - q + 0.5 * sigma * sigma) * t) / (sigma * root_t)
    d2 = d1 - sigma * root_t
    discounted_spot = math.exp(-q * t)
    discounted_strike = math.exp(-r * t)
    normalized = str(option_type).lower()
    if normalized in {"call", "c"}:
        delta = discounted_spot * _normal_cdf(d1)
        theta_annual = (
            -(s * discounted_spot * _normal_pdf(d1) * sigma) / (2.0 * root_t)
            - r * k * discounted_strike * _normal_cdf(d2)
            + q * s * discounted_spot * _normal_cdf(d1)
        )
        rho = k * t * discounted_strike * _normal_cdf(d2) / 100.0
    elif normalized in {"put", "p"}:
        delta = discounted_spot * (_normal_cdf(d1) - 1.0)
        theta_annual = (
            -(s * discounted_spot * _normal_pdf(d1) * sigma) / (2.0 * root_t)
            + r * k * discounted_strike * _normal_cdf(-d2)
            - q * s * discounted_spot * _normal_cdf(-d1)
        )
        rho = -k * t * discounted_strike * _normal_cdf(-d2) / 100.0
    else:
        raise ValueError("option_type must be call or put")
    return {
        "delta": delta,
        "gamma": discounted_spot * _normal_pdf(d1) / (s * sigma * root_t),
        "theta": theta_annual / 365.0,
        "vega": s * discounted_spot * _normal_pdf(d1) * root_t / 100.0,
        "rho": rho,
    }


@dataclass
class BenchmarkCheck:
    name: str
    status: str
    actual: Any
    expected: Any
    tolerance: float | None = None
    detail: str | None = None


def _numeric_check(
    checks: List[BenchmarkCheck],
    name: str,
    actual: float,
    expected: float,
    tolerance: float,
    *,
    detail: str | None = None,
) -> None:
    passed = math.isfinite(float(actual)) and abs(float(actual) - float(expected)) <= float(tolerance)
    checks.append(BenchmarkCheck(
        name=name,
        status="pass" if passed else "fail",
        actual=float(actual),
        expected=float(expected),
        tolerance=float(tolerance),
        detail=detail,
    ))


def run_model_benchmarks() -> Dict[str, Any]:
    """Run deterministic model and unit checks and return an auditable result."""
    checks: List[BenchmarkCheck] = []
    bs = BlackScholesCalculator()
    greeks = GreeksCalculator()

    cases = (
        {"name": "european_call_no_dividend", "option_type": "call", "q": 0.0},
        {"name": "european_put_no_dividend", "option_type": "put", "q": 0.0},
        {"name": "european_call_continuous_dividend", "option_type": "call", "q": 0.025},
        {"name": "european_put_continuous_dividend", "option_type": "put", "q": 0.025},
    )
    common = {
        "stock_price": 100.0,
        "strike_price": 105.0,
        "risk_free_rate": 0.045,
        "time_to_expiration": 0.75,
        "volatility": 0.27,
    }
    for case in cases:
        q = case["q"]
        option_type = case["option_type"]
        expected = reference_black_scholes(**common, option_type=option_type, dividend_yield=q)
        actual = bs.calculate_option_price(
            **common, option_type=option_type, dividend_yield=q,
        ).option_price
        _numeric_check(checks, case["name"], actual, expected, 1e-10)

        expected_greeks = reference_greeks(**common, option_type=option_type, dividend_yield=q)
        actual_greeks = greeks.calculate_all_greeks(
            **common, option_type=option_type, dividend_yield=q, is_american=False,
        )
        for greek_name, expected_value in expected_greeks.items():
            _numeric_check(
                checks,
                f"{case['name']}_{greek_name}",
                getattr(actual_greeks, greek_name),
                expected_value,
                1e-10,
                detail="European formula; theta is USD/calendar day and vega/rho are USD per percentage point",
            )

    # Put-call parity is checked independently from the calculator's parity
    # module so it can catch a common sign, discounting, or dividend error.
    call = reference_black_scholes(**common, option_type="call", dividend_yield=0.025)
    put = reference_black_scholes(**common, option_type="put", dividend_yield=0.025)
    parity_lhs = call - put
    parity_rhs = common["stock_price"] * math.exp(-0.025 * common["time_to_expiration"]) - common["strike_price"] * math.exp(-common["risk_free_rate"] * common["time_to_expiration"])
    _numeric_check(checks, "put_call_parity_reference", parity_lhs, parity_rhs, 1e-12)

    # IV inversion must recover a known volatility from a price generated by
    # the independent formula.  This is intentionally European; American IV
    # has a separate CRR path and is not conflated with this check.
    known_iv = 0.31
    known_iv_inputs = {**common, "volatility": known_iv}
    market_price = reference_black_scholes(
        **known_iv_inputs, option_type="call", dividend_yield=0.0,
    )
    iv_result = ImpliedVolatilityCalculator().calculate_implied_volatility(
        market_price=market_price,
        **{key: value for key, value in common.items() if key != "volatility"},
        option_type="call",
        initial_guess=known_iv,
    )
    _numeric_check(checks, "european_iv_round_trip", iv_result.implied_volatility, known_iv, 2e-4,
                   detail=f"converged={iv_result.converged}")
    checks.append(BenchmarkCheck(
        name="european_iv_converged",
        status="pass" if iv_result.converged else "fail",
        actual=bool(iv_result.converged), expected=True, detail=None,
    ))

    # CRR convergence and early exercise sanity checks.
    american = AmericanOptionPricer()
    no_dividend = american.calculate_american_price(
        stock_price=100.0, strike_price=105.0, risk_free_rate=0.045,
        time_to_expiration=0.75, volatility=0.27, option_type="call",
        dividend_yield=0.0, steps=600,
    )
    european_reference = reference_black_scholes(
        100.0, 105.0, 0.045, 0.75, 0.27, "call", 0.0,
    )
    _numeric_check(checks, "american_call_no_dividend_crr_convergence", no_dividend.american_price,
                   european_reference, 0.05)
    deep_put = american.calculate_american_price(
        stock_price=80.0, strike_price=100.0, risk_free_rate=0.05,
        time_to_expiration=0.5, volatility=0.30, option_type="put", steps=600,
    )
    checks.append(BenchmarkCheck(
        name="american_put_early_exercise_nonnegative",
        status="pass" if deep_put.american_price >= deep_put.european_price else "fail",
        actual=deep_put.american_price,
        expected=deep_put.european_price,
        tolerance=0.0,
        detail="American value must not be below its European lower bound",
    ))

    multiplier, multiplier_status = resolve_contract_multiplier({"multiplier": "100"})
    _numeric_check(checks, "standard_contract_multiplier", float(multiplier or 0), 100.0, 0.0,
                   detail=f"status={multiplier_status}")
    premium = 2.35
    _numeric_check(checks, "premium_to_contract_cost", premium * float(multiplier or 0), 235.0, 1e-12)

    before_close = datetime(2026, 11, 5, 15, 30, tzinfo=EASTERN)
    after_close = datetime(2026, 11, 5, 16, 1, tzinfo=EASTERN)
    intraday_years = time_to_option_expiration_years("2026-11-05", now=before_close)
    after_close_years = time_to_option_expiration_years("2026-11-05", now=after_close)
    # 15:30 ET to the 16:00 ET equity-option close is 30 minutes.  Keep the
    # unit conversion explicit so a hours-versus-days regression is visible.
    half_hour_years = (30.0 * 60.0) / (365.0 * 24.0 * 60.0 * 60.0)
    _numeric_check(checks, "same_day_expiry_positive_before_close", intraday_years, half_hour_years, 1e-12)
    _numeric_check(checks, "same_day_expiry_zero_after_close", after_close_years, 0.0, 1e-12)

    # Check consumer unit conversions against independently bumped option
    # prices, rather than merely comparing the formula that produces vega.
    evaluator = UnifiedContractEvaluator()
    for strategy in ("long_call", "long_put", "short_call", "short_put"):
        kind = "call" if strategy.endswith("call") else "put"
        sign = 1.0 if strategy.startswith("long") else -1.0
        for index, (spot, strike, horizon, volatility, dividend) in enumerate((
            (95.0, 100.0, 30 / 365, 0.20, 0.01),
            (100.0, 100.0, 90 / 365, 0.35, 0.02),
            (120.0, 100.0, 1 / 365, 0.60, 0.0),
        )):
            inputs = dict(stock_price=spot, strike_price=strike, risk_free_rate=0.04,
                          time_to_expiration=horizon, volatility=volatility,
                          option_type=kind, dividend_yield=dividend)
            shift = 0.0001
            up = reference_black_scholes(**{**inputs, "volatility": volatility + shift})
            down = reference_black_scholes(**{**inputs, "volatility": volatility - shift})
            expected = sign * (up - down) / 2.0
            vega = greeks.calculate_vega(**inputs, is_american=False)
            observed = evaluator.evaluate({
                "strategy": strategy, "strike": strike, "entry_premium": 5.0,
                "underlying_price": spot, "multiplier": 100, "contracts": 3,
                "greeks": {"vega": vega}, "iv_shift": shift,
            })["iv_sensitivity"]
            for field, scale in (("estimated_pnl_per_share", 1),
                                 ("estimated_pnl_contract", 100),
                                 ("estimated_pnl_total", 300)):
                _numeric_check(checks, f"{strategy}_vega_bump_{index}_{field}",
                               observed[field], expected * scale, 1e-7 * scale,
                               detail="Independent central price bump; decimal IV to volatility points")

    # A fixed terminal-payoff table supplies independent cashflow expectations.
    # Columns are stock prices 80, 95, 100, 105, 120; premium is $5, strike $100.
    payoff_table = {
        "long_call": [-5.0, -5.0, -5.0, 0.0, 15.0],
        "long_put": [15.0, 0.0, -5.0, -5.0, -5.0],
        "short_call": [5.0, 5.0, 5.0, 0.0, -15.0],
        "short_put": [-15.0, 0.0, 5.0, 5.0, 5.0],
    }
    for strategy, cashflows in payoff_table.items():
        for multiplier, count in ((10, 3), (100, 2)):
            for stock, cashflow in zip((80, 95, 100, 105, 120), cashflows):
                observed = evaluator.evaluate({
                    "strategy": strategy, "strike": 100.0, "entry_premium": 5.0,
                    "underlying_price": float(stock), "multiplier": multiplier,
                    "contracts": count,
                })
                _numeric_check(checks, f"{strategy}_terminal_{stock}_mult_{multiplier}_qty_{count}",
                               observed["payoff_at_underlying_total"], cashflow * multiplier * count,
                               1e-12, detail="Fixed cashflow table; explicit quantity and multiplier")

    failed = [check for check in checks if check.status != "pass"]
    return {
        "schema_version": "option_model_benchmark_v1",
        "status": "pass" if not failed else "fail",
        "calibrated_probability_claim": False,
        "checks": [asdict(check) for check in checks],
        "passed_count": len(checks) - len(failed),
        "failed_count": len(failed),
    }


__all__ = ["reference_black_scholes", "reference_greeks", "run_model_benchmarks"]
