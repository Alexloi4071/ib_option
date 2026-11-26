import pytest

from calculation_layer.unified_contract_evaluator import UnifiedContractEvaluator


@pytest.mark.parametrize(
    "strategy,expected_payoff,expected_breakeven",
    [
        ("long_call", 5.0, 105.0),
        ("long_put", -5.0, 95.0),
        ("short_call", -5.0, 105.0),
        ("short_put", 5.0, 95.0),
    ],
)
def test_unifies_expiry_payoff_and_breakeven(strategy, expected_payoff, expected_breakeven):
    result = UnifiedContractEvaluator().evaluate(
        {
            "strategy": strategy,
            "strike": 100,
            "entry_premium": 5,
            "underlying_price": 110,
            "multiplier": 100,
            "current_option_price": 7,
            "bid": 6.8,
            "ask": 7.2,
            "greeks": {"delta": 0.5, "gamma": 0.02, "vega": 10},
        }
    )
    assert result["payoff_at_underlying"] == expected_payoff
    assert result["breakeven"] == expected_breakeven
    assert result["spread_cost"]["absolute"] == pytest.approx(0.4)
    assert result["data_quality"] == "complete"


def test_signed_greeks_and_iv_sensitivity_follow_position_side():
    result = UnifiedContractEvaluator().evaluate(
        {
            "strategy": "short_put",
            "strike": 100,
            "entry_premium": 4,
            "underlying_price": 100,
            "multiplier": 100,
            "greeks": {"delta": -0.5, "vega": 0.12},
            "iv_shift": 0.02,
        }
    )
    assert result["greeks"]["delta"] == pytest.approx(0.5)
    assert result["greeks"]["vega"] == pytest.approx(-0.12)
    assert result["iv_sensitivity"]["estimated_pnl_per_share"] == pytest.approx(-0.24)
    assert result["iv_sensitivity"]["estimated_pnl_contract"] == pytest.approx(-24.0)


@pytest.mark.parametrize('strategy', ['long_call', 'long_put', 'short_call', 'short_put'])
@pytest.mark.parametrize('multiplier,contracts', [(10, 3), (100, 2)])
def test_iv_sensitivity_matches_independent_price_change_and_position_scale(strategy, multiplier, contracts):
    from calculation_layer.model_benchmarks import reference_black_scholes
    from calculation_layer.module16_greeks import GreeksCalculator

    option_type = 'call' if strategy.endswith('call') else 'put'
    sign = 1 if strategy.startswith('long') else -1
    args = dict(stock_price=100.0, strike_price=105.0, risk_free_rate=0.04,
                time_to_expiration=0.25, volatility=0.30, option_type=option_type,
                dividend_yield=0.02)
    vega = GreeksCalculator().calculate_all_greeks(**args, is_american=False).vega
    shift = 0.0001
    up = reference_black_scholes(**{**args, 'volatility': args['volatility'] + shift})
    down = reference_black_scholes(**{**args, 'volatility': args['volatility'] - shift})
    expected_per_share = sign * (up - down) / 2.0

    result = UnifiedContractEvaluator().evaluate({
        'strategy': strategy, 'strike': 105.0, 'entry_premium': 5.0,
        'underlying_price': 100.0, 'multiplier': multiplier, 'contracts': contracts,
        'greeks': {'vega': vega}, 'iv_shift': shift,
    })['iv_sensitivity']

    assert result['estimated_pnl_per_share'] == pytest.approx(expected_per_share, abs=1e-9)
    assert result['estimated_pnl_contract'] == pytest.approx(expected_per_share * multiplier, abs=1e-7)
    assert result['estimated_pnl_total'] == pytest.approx(expected_per_share * multiplier * contracts, abs=1e-6)


@pytest.mark.parametrize('field,value', [
    ('current_option_price', float('nan')), ('current_option_price', float('inf')),
    ('bid', float('nan')), ('ask', float('inf')), ('iv', float('nan')),
    ('iv_shift', float('nan')), ('contracts', True), ('strike', True),
    ('greeks', {'vega': float('nan')}), ('greeks', {'delta': float('inf')}),
])
def test_invalid_numeric_inputs_do_not_produce_priced_nan_outputs(field, value):
    contract = dict(strategy='long_call', strike=100.0, entry_premium=5.0,
                    underlying_price=100.0, multiplier=100)
    contract[field] = value
    with pytest.raises(ValueError):
        UnifiedContractEvaluator().evaluate(contract)


def test_valid_zero_mark_and_negative_iv_shift_keep_position_cashflow_direction():
    result = UnifiedContractEvaluator().evaluate({
        'strategy': 'short_put', 'strike': 100.0, 'entry_premium': 4.0,
        'underlying_price': 100.0, 'current_option_price': 0.0,
        'multiplier': 100, 'contracts': 3, 'greeks': {'vega': 0.2}, 'iv_shift': -0.01,
    })
    assert result['mark_to_market_pnl_total'] == 1200.0
    assert result['iv_sensitivity']['estimated_pnl_total'] == pytest.approx(60.0)


def test_supplied_complete_quality_cannot_hide_crossed_bid_ask():
    result = UnifiedContractEvaluator().evaluate({
        'strategy': 'long_call', 'strike': 100.0, 'entry_premium': 5.0,
        'underlying_price': 100.0, 'multiplier': 100, 'bid': 6.0, 'ask': 5.0,
        'data_quality': 'complete',
    })
    assert result['data_quality'] == 'invalid'


def test_rejects_unsupported_or_invalid_contract():
    with pytest.raises(ValueError, match="unsupported strategy"):
        UnifiedContractEvaluator().evaluate({"strategy": "iron_condor", "strike": 100, "entry_premium": 1, "underlying_price": 100})
    with pytest.raises(ValueError, match="entry_premium"):
        UnifiedContractEvaluator().evaluate({"strategy": "long_call", "strike": 100, "entry_premium": 0, "underlying_price": 100})


def test_rejects_missing_contract_multiplier_instead_of_assuming_standard_size():
    with pytest.raises(ValueError, match="multiplier must be explicitly provided"):
        UnifiedContractEvaluator().evaluate({
            "strategy": "long_call", "strike": 100,
            "entry_premium": 2, "underlying_price": 100,
        })

