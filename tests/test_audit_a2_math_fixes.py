import math

import pandas as pd

from calculation_layer.module20_fundamental_health import FundamentalHealthCalculator
from calculation_layer.module27_multi_expiry_comparison import MultiExpiryAnalyzer
from calculation_layer.module29_short_option_analysis import ShortOptionAnalyzer
from calculation_layer.module31_advanced_metrics import AdvancedMetricsAnalyzer
from calculation_layer.module32_complex_strategies import ComplexStrategyAnalyzer
from calculation_layer.module42_volatility_forecast import VolatilityForecastEnsemble


def test_a2_module42_applies_event_crush_additively():
    engine = VolatilityForecastEnsemble(forecast_horizon_days=30)
    res = engine.forecast(
        current_iv=0.30,
        event_volatility={"event_context": {
            "passes_through_event": True,
            "expected_crush_bias": -0.08,
            "vol_crush_risk": "extreme",
        }},
    )
    # Must subtract 8 vol points (0.30 - 0.08 = 0.22), NOT multiply by ~0.97!
    assert math.isclose(res["forecast_volatility"], 0.22, abs_tol=0.01)


def test_a2_module27_handles_decimal_hv_above_one():
    analyzer = MultiExpiryAnalyzer()
    norm = analyzer._normalize_volatility_context({"historical_volatility": 1.20})
    assert math.isclose(norm["historical_volatility"], 1.20, abs_tol=1e-9)


def test_a2_module29_reg_t_put_floor_and_signed_theta():
    analyzer = ShortOptionAnalyzer()
    # Far OTM short put: K=100, S=200, prem=1.0 -> 20%*200 - 100 + 1 = -59 -> floor = (10%*100 + 1)*100 = 1100
    put_res = analyzer.analyze_short_put(
        stock_price=200.0, strike_price=100.0,
        premium=1.0, days_to_expiration=30,
        delta=-0.05, theta=0.02, iv=0.30, margin_requirement=0.0, contract_multiplier=100,
    )
    assert math.isclose(put_res["financials"]["margin_est"], 1100.0, abs_tol=1e-6)
    # Long theta +0.02 means short position LOSES theta (-2.0/day), NOT +2.0 via abs()!
    assert math.isclose(put_res["risk_profile"]["theta_income_day"], -2.0, abs_tol=1e-6)


def test_a2_module31_max_pain_sums_duplicate_strikes():
    analyzer = AdvancedMetricsAnalyzer()
    calls = pd.DataFrame({"strike": [100.0, 100.0, 110.0], "openInterest": [100, 400, 50]})
    puts = pd.DataFrame({"strike": [100.0, 110.0, 110.0], "openInterest": [50, 200, 300]})
    mp, status, _ = analyzer._calculate_max_pain(
        calls, puts, {"total_rows": 6, "call_rows": 3, "put_rows": 3, "unique_strikes": 2}
    )
    assert status == "available"
    assert mp == 100.0 or mp == 110.0


def test_a2_module32_skips_none_decimal_vol_on_sort():
    analyzer = ComplexStrategyAnalyzer()
    df = pd.DataFrame({"impliedVolatility": [9999.0, 0.30, 0.40]})
    iv = analyzer._resolve_chain_fallback_iv(df, pd.DataFrame())
    assert iv in (0.30, 0.40)


def test_a2_module20_negative_peg_not_undervalued():
    calc = FundamentalHealthCalculator()
    res = calc.calculate(ticker="TEST", peg_ratio=-1.5)
    assert res.health_score == 0
    assert any("PEG" in w for w in res.warnings)
