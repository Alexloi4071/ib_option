from datetime import datetime

import pandas as pd

from calculation_layer.american_option_pricer import AmericanOptionPricer
from calculation_layer.module17_implied_volatility import ImpliedVolatilityCalculator
from calculation_layer.module31_advanced_metrics import AdvancedMetricsAnalyzer
from calculation_layer.module47_event_vol_crush import EventVolCrushAnalyzer


def test_american_greeks_are_side_aware_and_theta_uses_actual_365():
    pricer = AmericanOptionPricer()
    call = pricer.calculate_american_price(100, 100, .05, 30 / 365, .25, 'call', steps=180)
    put = pricer.calculate_american_price(100, 100, .05, 30 / 365, .25, 'put', steps=180)
    assert call.gamma > 0
    assert put.gamma > 0
    assert call.delta > 0
    assert put.delta < 0
    assert call.theta < 0


def test_non_converged_iv_has_no_bound_value():
    result = ImpliedVolatilityCalculator().calculate_implied_volatility(
        market_price=1000.0, stock_price=100.0, strike_price=100.0,
        risk_free_rate=.05, time_to_expiration=30 / 365, option_type='call',
    )
    assert result.converged is False
    assert result.implied_volatility is None
    assert result.to_dict()['implied_volatility_decimal'] is None


def test_gex_is_signed_usd_per_one_percent_move():
    analyzer = AdvancedMetricsAnalyzer()
    metadata = {'open_interest_as_of': '2026-12-16T16:00:00-05:00',
                'open_interest_as_of_source': 'saved_local_oi_history'}
    calls = pd.DataFrame([{'strike': 100, 'openInterest': 100, 'gamma': .02,
                           'underlying_shares_per_contract': 100, **metadata}])
    puts = pd.DataFrame([{'strike': 100, 'openInterest': 50, 'gamma': .01,
                          'underlying_shares_per_contract': 100, **metadata}])
    result = analyzer.calculate_metrics(calls, puts, 100).to_dict()
    assert result['total_gex'] == 15000.0


def test_event_crush_uses_decimal_iv_as_explicit_input():
    result = EventVolCrushAnalyzer().analyze(
        ticker='META', current_price=500, earnings_date='2027-01-02',
        valuation_date='2026-12-30', days_to_expiration=10, current_iv=.58,
        underlying_type='equity',
    )
    assert result['status'] == 'available'
    assert result['event_context']['event_iv_richness'] == 'very_rich'
    assert result['expected_crush_percent_points'] < 0
