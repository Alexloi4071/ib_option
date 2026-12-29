import math

import pytest

from calculation_layer.joint_option_decision import build_joint_decision

FROZEN_TEST_NOW = '2026-11-17T10:00:00-05:00'
pytestmark = pytest.mark.usefixtures('frozen_clock')


def candidate(strategy, premium=3, strike=100, **extra):
    right = 'C' if strategy.endswith('call') else 'P'
    identity = {
        'conId': 70000 + int(round(float(strike) * 10)) + (1 if right == 'C' else 2),
        'right': right,
        'strike': strike,
        'expiration': '2026-12-18',
        'multiplier': 100,
        'currency': 'USD',
    }
    return {**identity, 'contract_identity': dict(identity),
            'strategy': strategy, 'expiration': '2026-12-18', 'strike': strike,
            'time_to_expiration_years': .25, 'entry_premium_per_share': premium,
            'entry_price_source': 'ask' if strategy.startswith('long') else 'bid',
            'contract_multiplier': 100, 'price_validation_status': 'valid',
            'execution_gate': 'pass', **extra}


def decide(rows, **extra):
    extra.setdefault('direction_bias', 'bullish')
    extra.setdefault('selection_scope', 'joint_comparison')
    return build_joint_decision(rows, current_price=100, forecast_volatility=.30,
                                forecast_source='historical_volatility_30d', **extra)


def test_four_payoffs_share_one_distribution_and_obey_put_call_parity():
    rows = [candidate(s) for s in ('long_call', 'long_put', 'short_call', 'short_put')]
    decide(rows)
    lc, lp, sc, sp = [r['joint_metrics'] for r in rows]
    # Undiscounted E[S_T]=S_0 and K=S_0 imply E[call]=E[put].
    assert lc['expected_value_per_contract'] == pytest.approx(lp['expected_value_per_contract'])
    assert lc['expected_value_per_contract'] == pytest.approx(-sc['expected_value_per_contract'])
    assert lp['expected_value_per_contract'] == pytest.approx(-sp['expected_value_per_contract'])
    for row in rows:
        assert row['joint_metrics']['forecast_volatility_decimal'] == .30
        assert not row['joint_metrics']['probability_calibrated']


def test_expected_call_value_matches_independent_atm_analytic_formula():
    row = candidate('long_call')
    decide([row])
    # E[(S_T-S_0)+] = S_0 * erf(sigma sqrt(T)/(2 sqrt(2))).
    expected_call = 100 * math.erf(.30 * math.sqrt(.25)/(2*math.sqrt(2)))
    assert row['joint_metrics']['expected_value_per_contract'] == pytest.approx((expected_call-3)*100)


def test_changing_strike_iv_cannot_change_common_payoff_distribution():
    a = candidate('long_call', iv=.12)
    b = candidate('long_call', iv=1.2)
    decide([a, b])
    common_a = {k: v for k, v in a['joint_metrics'].items() if k not in ('market_iv_decimal', 'ev_at_market_iv')}
    common_b = {k: v for k, v in b['joint_metrics'].items() if k not in ('market_iv_decimal', 'ev_at_market_iv')}
    assert common_a == common_b
    assert a['joint_metrics']['market_iv_decimal'] == .12
    assert b['joint_metrics']['market_iv_decimal'] == 1.2
    assert a['joint_metrics']['ev_at_market_iv'] != b['joint_metrics']['ev_at_market_iv']


def test_covered_call_uses_total_position_risk_and_current_capital():
    row = candidate('short_call', premium=8, strike=105, covered_status='covered_authorized',
                    deliverable_status='standard_declared', share_cost_basis=5)
    result = decide([row])
    metrics = row['joint_metrics']
    assert metrics['position_basis'] == 'covered_stock_plus_call'
    assert metrics['max_loss_per_contract'] == 9200
    assert metrics['max_profit_per_contract'] == 1300
    assert metrics['capital_required_per_contract'] == 10000
    assert metrics['breakeven'] == 92
    assert result['selected_candidate']['strategy'] == 'short_call'
    assert metrics['probability_of_profit_at_expiry'] > metrics['probability_of_max_profit_at_expiry']


def test_naked_call_is_visible_but_has_no_fabricated_finite_capital():
    row = candidate('short_call', premium=10)
    result = decide([row])
    assert row['joint_metrics']['max_loss_is_unlimited']
    assert row['joint_metrics']['expected_return_on_max_loss'] is None
    assert row['joint_metrics']['capital_required_per_contract'] is None
    assert result['selected_candidate'] is None
    assert result['strategy_summary']['short_call']['candidate_count'] == 1


def test_unverified_adjusted_covered_deliverable_cannot_win():
    row = candidate('short_call', premium=10, covered_status='covered_authorized', deliverable_status='present', deliverable=150)
    result = decide([row])
    assert result['selected_candidate'] is None
    assert row['joint_metrics']['comparability_reasons']


def test_quality_failure_suppresses_winner_without_deleting_diagnostics():
    row = candidate('long_call', premium=1, execution_gate='blocked')
    result = decide([row])
    assert result['action'] == 'NO_TRADE'
    assert result['diagnostic_candidate']['strike'] == 100
    assert result['strategy_summary']['long_call']['eligible_count'] == 0


def test_direction_assessment_never_changes_joint_ranking_or_contractual_probability():
    call = candidate('long_call', premium=1)
    put = candidate('long_put', premium=1)
    # Q2(A): Counter-trend strategies are hard-blocked in default mode, while remaining
    # visible in diagnostics and eligible when user_direction_override=True.
    result = decide([call, put], direction_bias='bullish')
    assert result['selected_candidate']['strategy'] == 'long_call'
    assert result['strategy_summary']['long_put']['eligible_count'] == 0
    contra = put['joint_metrics']
    assert contra['direction_assessment'] == 'against'
    assert contra['direction_warning'] == 'strategy_direction_against_technical_assessment'
    assert 'direction_score' not in contra
    assert '策略方向與技術方向相反' in contra['selection_blockers']

    override_put = candidate('long_put', premium=1)
    override_call = candidate('long_call', premium=1)
    overridden = build_joint_decision(
        [override_call, override_put], current_price=100, forecast_volatility=.30,
        forecast_source='historical_volatility_30d', direction_bias='bullish',
        selection_scope='joint_comparison', user_direction_override=True,
    )
    assert overridden['strategy_summary']['long_put']['eligible_count'] == 1
    assert override_put['joint_metrics']['direction_warning'] == 'strategy_direction_against_technical_assessment'
    assert override_put['joint_metrics']['selection_blockers'] == []

    bullish_call_ev = call['joint_metrics']['expected_value_per_contract']
    bearish_call = candidate('long_call', premium=1)
    bearish_put = candidate('long_put', premium=1)
    flipped = decide([bearish_call, bearish_put], direction_bias='bearish')
    assert flipped['selected_candidate']['strategy'] == 'long_put'
    assert bearish_call['joint_metrics']['expected_value_per_contract'] == bullish_call_ev
    neutral_call = candidate('long_call', premium=1)
    decide([neutral_call], direction_bias='neutral')
    assert neutral_call['joint_metrics']['probability_of_profit_at_expiry'] == call['joint_metrics']['probability_of_profit_at_expiry']


def test_missing_or_neutral_direction_warns_without_blocking_strategy_results():
    for kwargs, expected_assessment in (
        ({}, 'unavailable'),
        ({'direction_bias': 'neutral'}, 'neutral'),
    ):
        row = candidate('long_put', premium=1)
        result = build_joint_decision(
            [row], current_price=100, forecast_volatility=.30,
            forecast_source='historical_volatility_30d', **kwargs,
            selection_scope='joint_comparison',
        )
        assert result['action'] == 'MODEL_PREFERENCE'
        assert result['selected_candidate']['strategy'] == 'long_put'
        assert result['diagnostic_candidate']['strategy'] == 'long_put'
        assert row['joint_metrics']['direction_assessment'] == expected_assessment
        assert row['joint_metrics']['direction_warning'] == 'technical_direction_unavailable_or_neutral'
        assert row['joint_metrics']['selection_blockers'] == []


def test_bearish_direction_keeps_counter_trend_candidates_visible_and_eligible():
    put = candidate('long_put', premium=1)
    call = candidate('long_call', premium=1)
    result = decide([put, call], direction_bias='bearish')

    assert result['selected_candidate']['strategy'] == 'long_put'
    assert result['strategy_summary']['long_call']['eligible_count'] == 0
    assert result['strategy_summary']['long_call']['diagnostic_candidate']['joint_metrics']['direction_assessment'] == 'against'
    assert '策略方向與技術方向相反' in result['strategy_summary']['long_call']['diagnostic_candidate']['joint_metrics']['selection_blockers']

    # Explicit user direction override restores eligibility while keeping warning
    override_res = build_joint_decision(
        [candidate('long_put', premium=1), candidate('long_call', premium=1)],
        current_price=100, forecast_volatility=.30,
        forecast_source='historical_volatility_30d', direction_bias='bearish',
        selection_scope='joint_comparison', user_direction_override=True,
    )
    assert override_res['strategy_summary']['long_call']['eligible_count'] == 1
    assert override_res['strategy_summary']['long_call']['best_candidate']['joint_metrics']['selection_blockers'] == []


def test_overall_diagnostic_candidate_ignores_direction_score_without_hiding_rows():
    call = candidate('long_call', premium=.05)
    put = candidate('long_put', premium=1)
    result = decide([call, put], direction_bias='bearish')

    assert call['joint_metrics']['expected_return_on_max_loss'] > put['joint_metrics']['expected_return_on_max_loss']
    assert result['diagnostic_candidate']['strategy'] == 'long_call'
    assert result['strategy_summary']['long_call']['diagnostic_candidate']['strategy'] == 'long_call'
    assert result['strategy_summary']['long_call']['diagnostic_candidate']['joint_metrics']['direction_assessment'] == 'against'

    unavailable = decide([put], direction_bias='unavailable')
    assert unavailable['diagnostic_candidate']['strategy'] == 'long_put'
    assert unavailable['strategy_summary']['long_put']['diagnostic_candidate']['strategy'] == 'long_put'


@pytest.mark.parametrize(('legacy_label', 'expected_strategy'), [
    ('Call', 'long_call'),
    ('Put', 'long_put'),
])
def test_legacy_call_put_direction_labels_are_normalized(legacy_label, expected_strategy):
    rows = [candidate('long_call'), candidate('long_put')]
    result = build_joint_decision(
        rows, current_price=100, forecast_volatility=.30,
        forecast_source='historical_volatility_30d', direction_bias=legacy_label,
        selection_scope='joint_comparison',
    )
    assert result['direction_bias'] == ('bullish' if legacy_label == 'Call' else 'bearish')
    assert result['selected_candidate']['strategy'] in {'long_call', 'long_put'}


def test_no_shared_forecast_means_no_overall_preference():
    rows = [candidate('long_call', iv=.3)]
    result = build_joint_decision(rows, current_price=100, forecast_volatility=None, forecast_source='missing')
    assert result['status'] == 'unavailable'
    assert result['selected_candidate'] is None
    assert set(result['strategy_summary']) == {'long_call', 'long_put', 'short_call', 'short_put'}


def test_default_analysis_is_independent_for_all_four_strategies_without_overall_winner():
    rows = [candidate(strategy, premium=1 if strategy.startswith('long') else 9)
            for strategy in ('long_call', 'long_put', 'short_call', 'short_put')]
    result = build_joint_decision(rows, current_price=100, forecast_volatility=.3,
                                  forecast_source='test', direction_bias='bearish')
    assert result['selection_scope'] == 'independent_strategies'
    assert result['selected_candidate'] is None
    assert result['diagnostic_candidate'] is None
    assert not result['top_candidates']
    assert result['strategy_summary']['long_call']['eligible_count'] == 0
    assert result['strategy_summary']['long_put']['eligible_count'] == 1
    assert result['strategy_summary']['short_put']['eligible_count'] == 0
    assert result['strategy_summary']['short_call']['diagnostic_candidate'] is not None
    assert result['strategy_summary']['short_call']['eligible_count'] == 0
    assert result['strategy_summary']['long_call']['diagnostic_candidate']['joint_metrics']['direction_assessment'] == 'against'
    assert result['strategy_summary']['long_put']['best_candidate']['joint_metrics']['direction_assessment'] == 'aligned'


def test_independent_strategy_uses_own_feature_rank_instead_of_tiny_premium_ev_ratio():
    lottery = candidate('long_call', premium=.01, strike=140, strategy_rank=9, ranking_score=30)
    balanced = candidate('long_call', premium=3, strike=105, strategy_rank=1, ranking_score=80)
    result = build_joint_decision([lottery, balanced], current_price=100, forecast_volatility=.3,
                                  forecast_source='test', direction_bias='bullish')
    assert lottery['joint_metrics']['expected_return_on_max_loss'] > balanced['joint_metrics']['expected_return_on_max_loss']
    assert result['strategy_summary']['long_call']['diagnostic_candidate']['strike'] == 105
    assert result['strategy_summary']['long_call']['best_candidate']['strike'] == 105


def test_missing_direction_preserves_independent_analysis_without_fabricating_a_signal():
    row = candidate('long_call', premium=1)
    result = build_joint_decision([row], current_price=100, forecast_volatility=.3, forecast_source='test')
    assert result['direction_status'] == 'unavailable'
    assert result['strategy_summary']['long_call']['diagnostic_candidate'] is not None
    assert row['joint_metrics']['direction_assessment'] == 'unavailable'
    assert result['selected_candidate'] is None


def test_ranker_direction_gate_reports_counter_trend_as_warning_not_blocker():
    from calculation_layer.cross_ticker_ranker import _candidate_gate_audit

    gates = _candidate_gate_audit(
        {
            'strategy': 'long_call',
            'bid': 1.0,
            'ask': 1.1,
            'price_validation_status': 'valid',
        },
        {'technical': {'status': 'available', 'trend': 'bearish'}},
    )
    direction = next(gate for gate in gates if gate['gate'] == 'direction')

    assert direction['severity'] == 'WARNING'
    assert direction['passed'] is False
    assert direction['reason'] == 'direction_assessment_only_not_a_selection_gate'
    assert direction['value']['direction_assessment'] == 'against'
    assert direction['value']['selection_gate'] is False
    assert 'never blocks selection' in direction['threshold']


def test_ranker_direction_assessment_matches_covered_call_position_basis():
    from calculation_layer.cross_ticker_ranker import _candidate_gate_audit

    gates = _candidate_gate_audit(
        {
            'strategy': 'short_call',
            'bid': 1.0,
            'ask': 1.1,
            'price_validation_status': 'valid',
            'joint_metrics': {'position_basis': 'covered_stock_plus_call'},
        },
        {'technical': {'status': 'available', 'trend': 'bullish'}},
    )
    direction = next(gate for gate in gates if gate['gate'] == 'direction')

    assert direction['value']['strategy_direction'] == 'bullish'
    assert direction['value']['direction_assessment'] == 'aligned'
    assert direction['severity'] == 'INFO'


def test_touch_finish_itm_and_profit_are_distinct_and_ordered_for_otm_long():
    row = candidate('long_call', strike=110)
    decide([row])
    m = row['joint_metrics']
    assert 0 < m['probability_of_profit_at_expiry'] < m['probability_of_finishing_itm'] < m['probability_of_touch_strike'] < 1


def test_unattainable_long_put_breakeven_has_zero_profit_probability():
    row = candidate('long_put', premium=101)
    result = decide([row])
    assert row['joint_metrics']['probability_of_profit_at_expiry'] == 0
    assert result['selected_candidate'] is None


def test_horizon_and_multiplier_change_amounts_in_the_expected_direction():
    short = candidate('long_call')
    longer = candidate('long_call', time_to_expiration_years=1)
    mini = candidate('long_call', contract_multiplier=10)
    decide([short, longer, mini])
    assert longer['joint_metrics']['expected_value_per_contract'] > short['joint_metrics']['expected_value_per_contract']
    assert mini['joint_metrics']['expected_value_per_contract'] == pytest.approx(short['joint_metrics']['expected_value_per_contract']/10)
    assert mini['joint_metrics']['expected_return_on_max_loss'] == pytest.approx(short['joint_metrics']['expected_return_on_max_loss'])


def test_scanner_joins_existing_forecast_without_any_data_provider_calls():
    from calculation_layer.cross_ticker_ranker import joint_decisions_from_rank_rows
    rows = [{'ticker': 'TEST', 'expiration': '2026-12-18', 'strategy': s, 'strike': 100,
             'multiplier': 100, 'current_price': 100, 'entry_premium': 1,
             'entry_basis': 'ask' if s.startswith('long') else 'bid',
             'price_validation_status': 'valid', 'execution_blocked': True,
             'calendar_days_to_expiration': 31}
            for s in ('long_call', 'long_put', 'short_call', 'short_put')]
    result = joint_decisions_from_rank_rows(rows, forecast_contexts={
        'TEST:2026-12-18': {'status': 'available', 'forecast_volatility': .3, 'source': 'saved_forecast'},
    }, evaluation_time='2026-11-17T15:00:00Z')
    decision = result['TEST:2026-12-18']
    assert decision['status'] == 'available'
    assert decision['forecast_source'] == 'saved_forecast'
    assert decision['action'] == 'NO_TRADE'
    assert decision['diagnostic_candidate'] is None
    assert decision['strategy_summary']['long_call']['diagnostic_candidate'] is not None
    assert sum(item['candidate_count'] for item in decision['strategy_summary'].values()) == 4


def test_scanner_resolves_expiry_calendar_once_per_group(monkeypatch):
    import utils.options_calendar as calendar
    from calculation_layer.cross_ticker_ranker import joint_decisions_from_rank_rows
    calls = []
    monkeypatch.setattr(calendar, 'time_to_option_expiration_years', lambda expiry, **kw: calls.append(expiry) or .1)
    rows = [{'ticker': 'TEST', 'expiration': expiry, 'strategy': s, 'strike': 100,
             'multiplier': 100, 'current_price': 100, 'entry_premium': 1,
             'entry_basis': 'ask', 'price_validation_status': 'valid', 'execution_blocked': True}
            for expiry in ('2026-12-18', '2027-01-15') for s in ('long_call', 'long_put', 'short_call', 'short_put')]
    joint_decisions_from_rank_rows(rows, evaluation_time='2026-11-17T15:00:00Z')
    assert calls == ['2026-12-18', '2027-01-15']


def test_joint_report_and_summary_keep_the_same_contract_and_covered_risk():
    from output_layer.report_generator import ReportGenerator, _report_generator_format_option_candidate_comparison
    row = candidate('short_call', premium=8, strike=105, covered_status='covered_authorized',
                    deliverable_status='standard_declared')
    joint = decide([row], direction_bias='bullish')
    comparison = {'status': 'success', 'candidates': [row], 'joint_decision': joint, 'strategy_summary': {},
                  'overall_preferred_candidate': row}
    calculations = {'option_candidate_comparison': comparison}
    reporter = ReportGenerator.__new__(ReportGenerator)
    name, reason = reporter._get_recommended_strategy('Bullish', 'High', 'HIGH', calculations)
    assert name == 'Covered Call'
    strike = reporter._get_recommended_strike(name, calculations)
    assert strike['strike'] == 105
    assert strike['expiration'] == '2026-12-18'
    risk = reporter._get_risk_analysis(name, calculations, {'current_price': 100})
    assert risk['breakeven'] == 92
    assert risk['capital_required_per_contract'] == 10000
    text = _report_generator_format_option_candidate_comparison(reporter, comparison)
    assert '四策略共同決策' in text
    assert '備兌賣出看漲（持股加期權總倉位）' in text
    assert '$9,200.00/張' in text
    assert '$10,000.00/張' in text


def test_independent_no_joint_candidate_keeps_strategy_as_diagnostic():
    from output_layer.report_generator import ReportGenerator
    reporter = ReportGenerator.__new__(ReportGenerator)
    calculations = {
        'option_candidate_comparison': {'joint_decision': {
            'selection_scope': 'independent_strategies',
            'action': 'INDEPENDENT_REVIEW',
            'selected_candidate': None,
            'reason': 'independent strategies retain separate results',
        }},
        'strategy_recommendations': [{'strategy_name': 'Long Call', 'confidence': 'High'}],
    }
    strategy, reason = reporter._get_recommended_strategy('Bullish', 'High', 'LOW', calculations)
    assert strategy == 'Long Call'
    assert reporter._summary_strategy_context['source'] == 'strategy_recommendations'
    assert reason


def test_independent_no_joint_candidate_without_strategy_results_is_explicit_no_trade():
    from output_layer.report_generator import ReportGenerator
    reporter = ReportGenerator.__new__(ReportGenerator)
    calculations = {
        'option_candidate_comparison': {'joint_decision': {
            'selection_scope': 'independent_strategies',
            'action': 'INDEPENDENT_REVIEW',
            'selected_candidate': None,
            'reason': 'no cross-strategy selection by design',
        }},
    }
    strategy, reason = reporter._get_recommended_strategy('Bullish', 'High', 'LOW', calculations)
    assert strategy == 'Long Call'
    assert reason


def test_report_summary_keeps_independent_no_candidate_as_no_trade(tmp_path):
    from output_layer.report_generator import ReportGenerator

    reporter = ReportGenerator(output_dir=str(tmp_path))
    summary = reporter._build_report_summary(
        {'current_price': 100.0, 'expiration_date': '2026-12-18'},
        {'option_candidate_comparison': {'joint_decision': {
            'selection_scope': 'independent_strategies',
            'action': 'INDEPENDENT_REVIEW',
            'selected_candidate': None,
            'reason': 'independent strategies retain separate results',
        }}},
    )

    assert summary['recommended_strategy'] == 'Observe / Wait'
    assert summary['trade_recommendation'] == 'NO_TRADE'
    assert 'joint decision did not select a candidate' in summary['trade_reason'].lower()
    assert summary['strategy_source'] == 'final_execution_gate'
    assert summary['recommended_strike'] is None
    assert summary['diagnostic_strategy_candidate'] == 'Observe / Wait'


def test_short_put_margin_authorization_does_not_imply_cash_for_assignment():
    from calculation_layer.option_candidate_comparator import OptionCandidateComparator
    result = OptionCandidateComparator._assess_assignment_context(
        contract={'is_adjusted': False}, strategy='short_put', stock_price=100, strike_price=95,
        premium=3, days_to_expiration=31, multiplier=100,
        account_context={'margin_available': 100000},
    )
    assert result['assignment_capital_status'] == 'unknown'


def test_complete_report_summary_uses_joint_contract_when_legacy_strategy_disagrees(tmp_path):
    from output_layer.report_generator import ReportGenerator
    row = candidate('long_call', premium=1, strike=105)
    joint = decide([row], direction_bias='bullish')
    calculations = {'option_candidate_comparison': {'status': 'success', 'candidates': [row],
                    'joint_decision': joint, 'strategy_summary': {}, 'overall_preferred_candidate': row},
                    'strategy_recommendations': [{'strategy_name': 'Long Put', 'confidence': 'High'}]}
    reporter = ReportGenerator(output_dir=str(tmp_path))
    reporter._get_direction_judgment = lambda calculations: ('Bullish', 'High', 'test direction')
    reporter._get_iv_environment = lambda calculations: ('LOW', 'test IV')
    raw = {'current_price': 100, 'expiration_date': '2026-12-11', 'implied_volatility': 30}
    summary = reporter._build_report_summary(raw, calculations)
    assert summary['strategy_source'] == 'joint_option_decision'
    assert summary['recommended_strategy'] == 'Long Call'
    assert summary['recommended_strike']['strike'] == 105
    assert summary['final_trade_plan']['expiration_date'] == '2026-12-18'
    checks = summary['consistency_checks']
    assert any('四策略共同決策' in item for item in checks['passed_checks'])
    assert not any('does not match final strategy' in item for item in checks['warnings'])
