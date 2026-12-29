from calculation_layer.portfolio_risk_evaluator import evaluate_portfolio_risk, normalize_ibkr_positions, apply_ibkr_margin_snapshot, apply_ibkr_margin_delta

def test_portfolio_risk_reports_before_after_and_assignment_capital():
    result = evaluate_portfolio_risk([{"quantity": 2, "currency": "USD", "market_value": 1000, "greeks": {"delta": .5, "gamma": .1}}], {"strategy": "short_put", "strike": 90, "quantity": 1, "multiplier": 100, "currency": "USD", "greeks": {"delta": -.3}})
    assert result["before"]["delta"] == 1.0
    assert result["after"]["delta"] == 31.0
    assert result["assignment_capital_required"] == 9000
    assert result["manual_review_required"]
    assert result["estimated_margin_requirement"] == 1800
    assert result["largest_position_concentration"] == 1.0
    assert "concentration_limit" in result["risk_breaches"]
    assert result["risk_status"] == "blocked"

def test_normalize_ibkr_positions():
    class C: symbol = "AAPL"
    class P: contract = C(); position = 3; marketValue = 500
    assert normalize_ibkr_positions([P()])[0]["symbol"] == "AAPL"


def test_normalize_ibkr_positions_preserves_contract_identity_and_greeks():
    class C:
        symbol = "AAPL"
        conId = 42
        strike = 100.0
        right = "P"
        lastTradeDateOrContractMonth = "20261218"
        secType = "OPT"
        currency = "USD"
        multiplier = "100"
    class G:
        delta = -0.4
        gamma = 0.03
        theta = -0.02
        vega = 0.11
    class P:
        contract = C(); position = -2; marketValue = -850; avgCost = 4.0; marketPrice = 4.25; modelGreeks = G()
    row = normalize_ibkr_positions([P()])[0]
    assert row['con_id'] == 42
    assert row['option_type'] == 'P'
    assert row['security_type'] == 'OPT'
    assert row['greeks']['delta'] == -0.4
    assert row['market_price'] == 4.25
    assert row['currency'] == 'USD'
    assert row['multiplier'] == 100
    assert row['greeks_source'] == 'ibkr_position_model_greeks'
    assert row['greeks_reliability'] == 'timestamp_unverified'


def test_option_positions_with_missing_multiplier_are_explicit_and_block_greek_totals():
    class C:
        symbol = 'AAPL'
        secId = 'AAPL'
        conId = 43
        strike = 100.0
        right = 'P'
        lastTradeDateOrContractMonth = '20261218'
        secType = 'OPT'
        currency = 'USD'
        multiplier = ''

    class P:
        contract = C(); position = -1; marketValue = -200

    normalized = normalize_ibkr_positions([P()])[0]
    assert normalized['multiplier'] is None
    assert normalized['multiplier_status'] == 'missing'
    result = evaluate_portfolio_risk([{
        **normalized,
        'greeks': {'delta': -0.4, 'gamma': 0.02, 'vega': 0.1, 'theta': -0.05},
    }])
    assert result['before']['delta'] is None
    assert result['greek_status'] == 'partial'
    assert result['risk_status'] == 'blocked'
    assert 'option_contract_multiplier_unresolved' in result['risk_warnings']


def test_short_candidate_without_multiplier_withholds_capital_and_margin_estimates():
    result = evaluate_portfolio_risk([], {
        'strategy': 'short_put', 'strike': 100, 'quantity': 1, 'greeks': {},
    })
    assert result['assignment_capital_required'] is None
    assert result['estimated_margin_requirement'] is None
    assert result['risk_status'] == 'blocked'
    assert 'assignment_capital_unavailable_due_to_multiplier' in result['risk_warnings']


def test_portfolio_concentration_includes_candidate_notional():
    result = evaluate_portfolio_risk(
        [{'quantity': 1, 'currency': 'USD', 'market_value': 1000, 'greeks': {}}],
        {'strategy': 'long_call', 'quantity': 1, 'currency': 'USD', 'market_value': 3000, 'greeks': {}},
        limits={'max_concentration': 0.7, 'max_abs_delta': 100, 'max_assignment_capital': float('inf')},
    )
    assert result['candidate_notional'] == 3000
    assert result['after_total_notional'] == 4000
    assert result['largest_position_concentration'] == 0.75
    assert 'concentration_limit' in result['risk_breaches']


def test_margin_snapshot_adds_read_only_headroom_and_blocks_negative_headroom():
    risk = evaluate_portfolio_risk([], {'strategy': 'short_put', 'strike': 100, 'quantity': 1, 'multiplier': 100, 'currency': 'USD', 'greeks': {}})
    enriched = apply_ibkr_margin_snapshot(risk, {
        'status': 'available', 'source': 'ibkr_account_summary', 'read_only': True,
        'values': {'ExcessLiquidity': {'value': 1000, 'currency': 'USD'}},
    })
    assert enriched['broker_margin_context']['excess_liquidity'] == 1000
    assert enriched['margin_headroom_after_estimate'] == -1000
    assert enriched['margin_headroom_status'] == 'blocked'
    assert 'margin_headroom_limit' in enriched['risk_breaches']


def test_missing_margin_estimate_does_not_report_full_broker_headroom_as_available():
    risk = evaluate_portfolio_risk([], {
        'strategy': 'short_put', 'strike': 100, 'quantity': 1,
        'currency': 'USD', 'greeks': {},
    })
    enriched = apply_ibkr_margin_snapshot(risk, {
        'status': 'available', 'source': 'ibkr_account_summary', 'read_only': True,
        'values': {'ExcessLiquidity': {'value': 10000, 'currency': 'USD'}},
    })
    assert enriched['margin_headroom_after_estimate'] is None
    assert enriched['margin_headroom_status'] == 'unavailable'
    assert 'estimated_margin_requirement_unavailable' in enriched['risk_warnings']


def test_margin_estimate_is_not_subtracted_from_different_currency_headroom():
    risk = evaluate_portfolio_risk([], {
        'strategy': 'short_put', 'strike': 100, 'quantity': 1,
        'multiplier': 100, 'currency': 'USD', 'greeks': {},
    })
    enriched = apply_ibkr_margin_snapshot(risk, {
        'status': 'available', 'source': 'ibkr_account_summary', 'read_only': True,
        'values': {'ExcessLiquidity': {'value': 10000, 'currency': 'HKD'}},
    })
    assert enriched['margin_headroom_status'] == 'informational_currency_mismatch'
    assert enriched['margin_headroom_after_estimate'] is None
    assert 'broker_margin_currency_mismatch_informational' in enriched['risk_warnings']
    assert enriched['risk_status'] == 'within_limits'


def test_margin_snapshot_missing_is_explicit_warning():
    risk = apply_ibkr_margin_snapshot(evaluate_portfolio_risk([]), None)
    assert risk['margin_headroom_status'] == 'unavailable'
    assert 'broker_margin_headroom_unavailable' in risk['risk_warnings']


def test_broker_margin_delta_updates_read_only_headroom():
    risk = apply_ibkr_margin_snapshot(evaluate_portfolio_risk([]), {
        'status': 'available', 'values': {'ExcessLiquidity': {'value': 5000}},
        'source': 'ibkr_account_summary', 'read_only': True,
    })
    enriched = apply_ibkr_margin_delta(risk, {
        'status': 'available', 'source': 'ibkr_what_if_order',
        'values': {'init_margin_change': 4200},
        'read_only': True, 'order_submitted': False,
    })
    assert enriched['broker_margin_delta_status'] == 'available'
    assert enriched['margin_headroom_after_broker_delta'] == 800
    assert enriched['risk_status'] == 'within_limits'


def test_portfolio_reports_option_greek_coverage_and_candidate_warning():
    result = evaluate_portfolio_risk(
        [{'option_type': 'P', 'strike': 100, 'quantity': 1, 'currency': 'USD', 'greeks': {'delta': -0.4}}],
        {'strategy': 'long_put', 'quantity': 1, 'currency': 'USD', 'greeks': {'delta': -0.3}},
    )
    assert result['option_position_count'] == 1
    assert result['greek_coverage']['delta']['coverage_pct'] == 100.0
    assert result['greek_coverage']['gamma']['coverage_pct'] == 0.0
    assert 'option_greeks_missing:gamma,vega,theta' in result['risk_warnings']
    assert 'candidate_greeks_incomplete' in result['risk_warnings']


def test_stock_contracts_are_not_counted_as_option_greek_rows():
    result = evaluate_portfolio_risk([
        {'security_type': 'STK', 'option_type': '0', 'strike': 0.0, 'quantity': 100, 'currency': 'USD', 'greeks': {}},
    ])
    assert result['option_position_count'] == 0
    assert result['risk_warnings'] == []


def test_normalize_ibkr_positions_merges_portfolio_market_value_by_conid():
    class Contract:
        conId = 7
        symbol = 'AAPL'
        secType = 'STK'
    class Position:
        contract = Contract()
        position = 10
        avgCost = 100.0
    class PortfolioItem:
        contract = Contract()
        marketValue = 1250.0
        marketPrice = 125.0
        averageCost = 100.0
    row = normalize_ibkr_positions([Position()], portfolio_items=[PortfolioItem()])[0]
    assert row['market_value'] == 1250.0
    assert row['market_price'] == 125.0


def test_mixed_currency_greeks_are_reported_separately_and_risk_is_blocked():
    result = evaluate_portfolio_risk([
        {'quantity': 2, 'currency': 'USD', 'security_type': 'OPT', 'multiplier': 100,
         'greeks': {'delta': .5, 'gamma': .01, 'vega': .2, 'theta': -.1}},
        {'quantity': 1, 'currency': 'HKD', 'security_type': 'OPT', 'multiplier': 100,
         'greeks': {'delta': .3, 'gamma': .02, 'vega': .15, 'theta': -.08}},
    ])
    assert result['risk_scope'] == 'us_equity_options_usd'
    assert result['currency_conversion_available'] is True
    assert result['before']['delta'] == 100
    assert result['after_total_notional'] == 0
    assert result['largest_position_concentration'] == 0.0
    assert result['greek_exposure_by_currency']['USD']['before']['delta'] == 100
    assert result['greek_exposure_by_currency']['HKD']['before']['delta'] == 30
    assert result['out_of_scope_currencies'] == ['HKD']
    assert 'out_of_scope_positions_informational_only' in result['risk_warnings']
    assert 'multi_currency_conversion_unavailable' not in result['risk_breaches']
    assert result['risk_status'] == 'within_limits'


def test_explicit_fx_conversion_produces_base_currency_exposure():
    result = evaluate_portfolio_risk([
        {'quantity': 2, 'currency': 'USD', 'security_type': 'OPT', 'multiplier': 100,
         'market_value': 1000, 'greeks': {'delta': .5, 'gamma': .01, 'vega': .2, 'theta': -.1}},
        {'quantity': 1, 'currency': 'HKD', 'security_type': 'OPT', 'multiplier': 100,
         'market_value': 2000, 'greeks': {'delta': .3, 'gamma': .02, 'vega': .15, 'theta': -.08}},
    ], fx_conversion={
        'base_currency': 'HKD', 'rates': {'USD/HKD': 7.8},
        'source': 'explicit_test_rate', 'as_of': '2026-10-13T14:00:00+00:00',
    })
    assert result['currency_conversion_available'] is True
    assert result['fx_conversion']['status'] == 'not_required'
    assert result['fx_conversion']['rates']['USD'] == 1.0
    assert result['before']['delta'] == 100.0
    assert result['greek_currency'] == 'USD'
    assert result['notional_by_currency_base']['USD'] == 1000.0
    assert 'fx_conversion_ignored_us_options_scope' in result['risk_warnings']


def test_incomplete_explicit_fx_context_keeps_cross_currency_risk_blocked():
    result = evaluate_portfolio_risk([
        {'currency': 'USD', 'security_type': 'STK', 'quantity': 1, 'market_value': 1000, 'greeks': {}},
        {'currency': 'JPY', 'security_type': 'STK', 'quantity': 1, 'market_value': 1000, 'greeks': {}},
    ], fx_conversion={
        'base_currency': 'HKD', 'rates': {'USD/HKD': 7.8}, 'source': 'partial_test_rate',
    })
    assert result['currency_conversion_available'] is True
    assert result['fx_conversion']['missing_currencies'] == []
    assert result['out_of_scope_currencies'] == ['JPY']
    assert 'out_of_scope_positions_informational_only' in result['risk_warnings']
    assert 'multi_currency_conversion_unavailable' not in result['risk_breaches']


def test_position_greek_status_distinguishes_no_position_and_partial_delayed_data():
    empty = evaluate_portfolio_risk([])
    assert empty['greek_status'] == 'no_option_positions'
    assert empty['greek_coverage_status'] == 'not_applicable'

    partial = evaluate_portfolio_risk([{
        'security_type': 'OPT', 'option_type': 'C', 'currency': 'USD',
        'quantity': 1, 'greeks': {'delta': .4}, 'market_data_type': 1,
    }])
    assert partial['greek_status'] == 'partial'
    assert partial['greek_coverage_status'] == 'partial'
    assert partial['partial_option_greek_position_count'] == 1

    delayed = evaluate_portfolio_risk([{
        'security_type': 'OPT', 'option_type': 'C', 'currency': 'USD',
        'quantity': 1, 'greeks': {'delta': .4, 'gamma': .01, 'vega': .2, 'theta': -.1},
        'market_data_type': 2,
    }])
    assert delayed['greek_status'] == 'delayed_or_frozen'
    assert delayed['greek_coverage_status'] == 'degraded'
