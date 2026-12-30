"""Compare four strategies under one explicitly shared, uncalibrated forecast.

Contract IVs remain pricing diagnostics. They must not give each strike its own
underlying distribution when selecting a strategy. No provider calls live here.
"""
from __future__ import annotations

import math
from typing import Any, Mapping

from calculation_layer.volatility_units import decimal_vol, percent_field_to_decimal

STRATEGIES = ('long_call', 'long_put', 'short_call', 'short_put')

_PROVIDER_EVIDENCE_WARNINGS = {
    'exchange_provenance_missing',
    'open_interest_not_fresh',
    'quote_condition_unverified',
    'stale_open_interest',
}


def normalize_direction_bias(value: Any) -> str:
    """Normalize legacy Call/Put labels to the common market-direction vocabulary.

    A call or put is an option type, not by itself a position direction: a
    short put is bullish while a long put is bearish.  The caller supplies the
    position separately, so this helper only normalizes the underlying thesis.
    Unknown values fail closed as ``unavailable`` instead of silently becoming
    neutral.
    """
    text = str(value or '').strip().lower()
    aliases = {
        'bullish': 'bullish', 'bull': 'bullish', 'up': 'bullish',
        'call': 'bullish',
        'bearish': 'bearish', 'bear': 'bearish', 'down': 'bearish',
        'put': 'bearish',
        'neutral': 'neutral', 'sideways': 'neutral', 'range': 'neutral',
        'wait': 'neutral',
        'unavailable': 'unavailable', 'unknown': 'unavailable',
        'missing': 'unavailable', 'none': 'unavailable',
    }
    return aliases.get(text, 'unavailable')


def _number(value):
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (TypeError, ValueError):
        return None


def _cdf(x):
    return .5 * math.erfc(-x / math.sqrt(2))


def _expected_intrinsic(*, strategy: str, spot: float, strike: float,
                        horizon: float, sigma: float,
                        risk_free_rate: float = 0.0,
                        dividend_yield: float = 0.0,
                        borrow_rate: float = 0.0) -> tuple[float, float, float]:
    """Return discounted expected intrinsic value (PV), ITM probability and log scale.

    Uses BS-Merton carry (r, q + b) with e^{-rT} discounting so fair market quotes
    yield zero EV when sigma equals market IV (P0-08 / W-03).
    """
    r_val = float(risk_free_rate or 0.0)
    q_eff = float(dividend_yield or 0.0) + float(borrow_rate or 0.0)
    scale = sigma * math.sqrt(horizon)
    mean_log = (r_val - q_eff - 0.5 * sigma * sigma) * horizon

    def below(barrier: float) -> float:
        return _cdf((math.log(barrier / spot) - mean_log) / scale) if barrier > 0 else 0.0

    d2 = (math.log(spot / strike) + mean_log) / scale
    d1 = d2 + scale
    df_r = math.exp(-r_val * horizon)
    df_q = math.exp(-q_eff * horizon)
    call = max(0.0, spot * df_q * _cdf(d1) - strike * df_r * _cdf(d2))
    put = max(0.0, strike * df_r * _cdf(-d2) - spot * df_q * _cdf(-d1))
    is_call = strategy.endswith('call')
    return (call if is_call else put), (1 - below(strike) if is_call else below(strike)), scale


def _metrics(candidate, *, spot, sigma, risk_free_rate: float = 0.0, dividend_yield: float = 0.0, borrow_rate: float = 0.0):
    t = _number(candidate.get('time_to_expiration_years'))
    k = _number(candidate.get('strike'))
    p = _number(candidate.get('entry_premium_per_share'))
    multiplier = _number(candidate.get('contract_multiplier'))
    if (t is None or t <= 0 or k is None or k <= 0 or p is None or p <= 0
            or multiplier is None or multiplier <= 0):
        return {'status': 'unavailable', 'reason': '損益或到期時間輸入無效', 'reason_code': 'invalid_payoff_or_horizon'}
    if candidate.get('price_validation_status') != 'valid' or candidate.get('volatility_unit_status') == 'conflict':
        return {'status': 'unavailable', 'reason': '報價無效或單位衝突', 'reason_code': 'invalid_quote_or_conflicting_units'}
    contract_spot = _number(candidate.get('underlying_price'))
    if contract_spot is not None and abs(contract_spot-spot)/spot > .0025:
        return {'status': 'unavailable', 'reason': '合約正股觀測與共同分布基準不在同一價格範圍'}
    strategy = candidate['strategy']
    cand_r = _number(candidate.get('risk_free_rate'))
    cand_q = _number(candidate.get('dividend_yield'))
    cand_b = _number(candidate.get('borrow_rate'))
    r_val = cand_r if cand_r is not None else float(risk_free_rate or 0.0)
    q_val = cand_q if cand_q is not None else float(dividend_yield or 0.0)
    b_val = cand_b if cand_b is not None else float(borrow_rate or 0.0)
    intrinsic_expectation, itm, scale = _expected_intrinsic(
        strategy=strategy, spot=spot, strike=k, horizon=t, sigma=sigma,
        risk_free_rate=r_val, dividend_yield=q_val, borrow_rate=b_val,
    )
    mean_log = (r_val - q_val - b_val - 0.5 * sigma * sigma) * t

    def below(barrier):
        return _cdf((math.log(barrier / spot) - mean_log) / scale) if barrier > 0 else 0.0

    is_call = strategy.endswith('call')
    long = strategy.startswith('long')
    ev = intrinsic_expectation - p if long else p - intrinsic_expectation
    breakeven = k + p if is_call else k - p
    pop = (1 - below(breakeven) if strategy in {'long_call', 'short_put'} else below(breakeven))
    max_loss = p if long else k - p if strategy == 'short_put' else None
    max_profit = None if strategy == 'long_call' else k - p if strategy == 'long_put' else p
    position_basis = 'single_option'
    capital_required = p if long else k if strategy == 'short_put' else None
    comparability_reasons = []
    if strategy == 'short_call' and candidate.get('covered_status') == 'covered_authorized':
        deliverable = _number(candidate.get('deliverable'))
        standard = candidate.get('deliverable_status') == 'standard_declared'
        if not standard and (deliverable is None or not math.isclose(deliverable, multiplier)):
            comparability_reasons.append('備兌合約的正股交收數量尚未核實')
        # Mark existing shares at today's opportunity cost; historical cost
        # basis must not inflate the current trade's expected return.
        position_basis = 'covered_stock_plus_call'
        call_intrinsic, _, _ = _expected_intrinsic(
            strategy='short_call', spot=spot, strike=k, horizon=t, sigma=sigma,
            risk_free_rate=r_val, dividend_yield=q_val, borrow_rate=b_val,
        )
        ev = p - call_intrinsic
        breakeven = spot - p
        max_loss = spot - p
        max_profit = k - spot + p
        pop = 1 - below(breakeven) if max_profit > 0 else 0.0
        capital_required = spot
    elif strategy == 'short_call':
        comparability_reasons.append('裸賣看漲損失無上限，不能使用有限風險回報率排序')

    if max_loss is not None and max_loss <= 0:
        comparability_reasons.append('最大損失或權利金不符合此簡單合約模型')
    # Reflection principle for log-price Brownian motion; touch differs from
    # finish-ITM and from a premium-adjusted profit probability.
    already_touched = spot >= k if is_call else spot <= k
    if already_touched:
        touch = 1.0
    else:
        a = math.log(k / spot) if is_call else math.log(spot / k)
        signed_mean = mean_log if is_call else -mean_log
        exponent = 2 * signed_mean * a / (scale * scale)
        touch = _cdf((signed_mean - a)/scale) + math.exp(min(exponent, 700)) * _cdf((-signed_mean-a)/scale)
    risk = max_loss * multiplier if max_loss is not None else None
    market_iv = decimal_vol(candidate.get('implied_volatility_decimal'))
    if market_iv is None:
        market_iv = percent_field_to_decimal(candidate.get('implied_volatility_percent'))
    if market_iv is None:
        market_iv = decimal_vol(candidate.get('implied_volatility'))
    if market_iv is None:
        market_iv = decimal_vol(candidate.get('iv'))
    ev_at_market_iv = None
    if market_iv is not None and 0.0001 <= market_iv <= 5:
        market_intrinsic, _, _ = _expected_intrinsic(
            strategy=strategy, spot=spot, strike=k, horizon=t, sigma=market_iv,
            risk_free_rate=r_val, dividend_yield=q_val, borrow_rate=b_val,
        )
        market_ev = market_intrinsic - p if long else p - market_intrinsic
        if position_basis == 'covered_stock_plus_call':
            market_ev = p - market_intrinsic
        ev_at_market_iv = market_ev * multiplier
    naked_short_call = strategy == 'short_call' and position_basis == 'single_option'
    return {
        'status': 'available', 'position_basis': position_basis,
        'forecast_volatility_decimal': sigma, 'horizon_years': t,
        'expected_price_return_annual': r_val - q_val - b_val,
        'risk_free_rate': r_val,
        'dividend_yield': q_val,
        'borrow_rate': b_val,
        'expected_value_per_contract': ev * multiplier,
        'ev_forecast_vol': ev * multiplier,
        'ev_at_market_iv': ev_at_market_iv,
        'market_iv_decimal': market_iv,
        'expected_return_on_max_loss': ev * multiplier / risk if risk and not comparability_reasons else None,
        'max_loss_per_contract': risk, 'max_profit_per_contract': max_profit * multiplier if max_profit is not None else None,
        'max_loss_is_unlimited': max_loss is None,
        'capital_required_per_contract': capital_required * multiplier if capital_required is not None else None,
        'entry_debit_per_contract': p * multiplier if long else 0.0,
        'entry_credit_per_contract': p * multiplier if not long else 0.0,
        'breakeven': breakeven, 'probability_of_profit_at_expiry': max(0.0, min(1.0, pop)),
        'probability_of_finishing_itm': itm, 'probability_of_touch_strike': max(0.0, min(1.0, touch)),
        'probability_of_max_profit_at_expiry': (
            1-below(k) if position_basis == 'covered_stock_plus_call' else
            1-itm if not long else 0.0 if strategy == 'long_put' else None
        ),
        'comparability_reasons': comparability_reasons,
        'eligible': not naked_short_call,
        'eligibility_reason_code': 'naked_short_call_unlimited_loss' if naked_short_call else None,
        'comparability': 'excluded_from_cross_strategy_comparison' if naked_short_call else 'comparable_within_strategy',
        'probability_calibrated': False, 'commissions_funding_and_dividends_included': False,
    }


def build_joint_decision(candidates: list[dict[str, Any]], *, current_price: float,
                         forecast_volatility: float | None, forecast_source: str,
                         direction_bias: str | None = None,
                         direction_status: str | None = None,
                         direction_context: dict[str, Any] | None = None,
                         selection_scope: str = 'independent_strategies',
                         limit: int = 3,
                         anchor_68_bounds: tuple[float, float] | None = None,
                         implied_rnd: dict[str, Any] | None = None,
                         implied_rnd_by_expiry: dict[str, dict[str, Any]] | None = None,
                         risk_free_rate: float = 0.0,
                         dividend_yield: float = 0.0,
                         borrow_rate: float = 0.0,
                         user_direction_override: bool = False) -> dict[str, Any]:
    """Attach shared-forecast metrics and return a compact common decision.

    Per-strike IV, heuristic strategy scores and assignment penalty multipliers
    never enter this common expected payoff calculation. Quality gates remain
    intact. All amounts refer to one contract at its own expiry, before costs.
    """
    if selection_scope not in {'independent_strategies', 'joint_comparison'}:
        raise ValueError('Unknown strategy selection scope')
    independent = selection_scope == 'independent_strategies'
    sigma = _number(forecast_volatility)
    spot = _number(current_price)
    normalized_bias = normalize_direction_bias(direction_bias)
    normalized_status = str(direction_status or '').strip().lower()
    if normalized_status not in {'available', 'unavailable'}:
        normalized_status = 'available' if normalized_bias != 'unavailable' else 'unavailable'
    if normalized_bias == 'unavailable':
        normalized_status = 'unavailable'
    direction_unavailable = normalized_status == 'unavailable'
    if direction_unavailable:
        normalized_bias = 'unavailable'
        direction_reason = '缺少可用技術方向；暫不推薦方向性單腿策略'
    elif normalized_bias == 'neutral':
        direction_reason = '技術方向中性；現有四種單腿策略均有方向曝險'
    else:
        direction_reason = None
    base = {
        'status': 'unavailable', 'action': 'NO_TRADE', 'selected_candidate': None,
        'selection_scope': selection_scope,
        'forecast_source': forecast_source, 'forecast_volatility_decimal': sigma,
        'probability_calibrated': False,
        'ranking_basis': ('within_strategy_feature_rank_with_shared_forecast_payoffs_before_costs'
                          if independent else 'shared_forecast_EV_divided_by_finite_max_loss_before_costs'),
        'direction_bias': normalized_bias, 'direction_status': normalized_status,
        'direction_reason': direction_reason,
        'direction_context': dict(direction_context or {}), 'strategy_summary': {},
        'anchor_68_bounds': (
            [round(float(anchor_68_bounds[0]), 4), round(float(anchor_68_bounds[1]), 4)]
            if anchor_68_bounds and len(anchor_68_bounds) == 2 else None
        ),
        'implied_rnd_status': (
            implied_rnd.get('status', 'unavailable') if isinstance(implied_rnd, dict) else 'unavailable'
        ),
        'limitations': [
            ('四策略分別分析及排名；不合併 Long Call 與 Short Put，也不產生跨策略優勝者。'
             if independent else '共同分布採用同一個有來源的波動率輸入和零預期股價回報基準；技術方向只作排序背景，不轉成勝率或漂移。'),
            '方向判斷目前只使用日線價格技術資料；公司新聞／消息情緒尚未接入共同決策。',
            '機率與預期損益未經樣本外校準；未扣佣金、融資、稅項和持股現金股息。',
            '回報率是各自持有至到期的回報，不是年化回報；跨期限風險不同。',
            '備兌看漲按現價計入持股資本與到期股價損益；提前指派仍由獨立風險閘門處理。',
        ],
    }
    valid_forecast = sigma is not None and 0.0001 <= sigma <= 5 and spot is not None and spot > 0
    base['reason'] = None if valid_forecast else '缺少可供四策略共用且單位明確的歷史波動率'
    all_eligible = []
    all_diagnostics = []

    def summary(row):
        return {key: row.get(key) for key in (
            'strategy', 'expiration', 'strike', 'contract_multiplier', 'entry_premium_per_share',
            'entry_price_source', 'execution_gate', 'contract_identity', 'joint_metrics',
            'strategy_rank', 'ranking_score', 'delta',
            'ranking_eligibility', 'ranking_input_gaps',
        )}

    def rank(row):
        m = row['joint_metrics']
        if independent:
            # Existing feature scores are meaningful within one strategy only.
            # Do not let a tiny far-OTM premium win solely on EV/debit.
            strategy_rank = _number(row.get('strategy_rank'))
            score = _number(row.get('ranking_score'))
            return (-(strategy_rank if strategy_rank is not None else math.inf),
                    score if score is not None else -math.inf,
                    m.get('expected_return_on_max_loss') if m.get('expected_return_on_max_loss') is not None else -math.inf,
                    m['expected_value_per_contract'])
        return (
            m.get('expected_return_on_max_loss') if m.get('expected_return_on_max_loss') is not None else -math.inf,
            m['probability_of_profit_at_expiry'],
            m['expected_value_per_contract'],
        )

    for strategy in STRATEGIES:
        rows = [row for row in candidates if row.get('strategy') == strategy]
        diagnostics, eligible, reasons = [], [], {}
        for row in rows:
            m = (
                _metrics(
                    row, spot=spot, sigma=sigma,
                    risk_free_rate=risk_free_rate, dividend_yield=dividend_yield,
                    borrow_rate=borrow_rate,
                )
                if valid_forecast else {'status': 'unavailable', 'reason': base['reason']}
            )
            row['joint_metrics'] = m
            if m.get('status') != 'available':
                reason = m.get('reason') or '共同模型不可用'
                reasons[reason] = reasons.get(reason, 0) + 1
                continue
            # Anchor strike distance in sigma relative to the shared lognormal 1-sigma horizon.
            strike_val = _number(row.get('strike'))
            horizon_val = _number(m.get('horizon_years'))
            if valid_forecast and strike_val and strike_val > 0 and horizon_val and horizon_val > 0:
                sigma_t = sigma * math.sqrt(horizon_val)
                z_dist = (math.log(strike_val / spot) + 0.5 * sigma_t * sigma_t) / sigma_t
                m['anchor_68_distance_sigma'] = round(z_dist, 4)
                m['within_68_range'] = abs(z_dist) <= 1.0
            else:
                m['anchor_68_distance_sigma'] = None
                m['within_68_range'] = None
            row_exp_key = str(row.get('expiration') or '')[:10]
            row_implied_rnd = (
                (implied_rnd_by_expiry or {}).get(row_exp_key)
                if implied_rnd_by_expiry is not None
                else implied_rnd
            )
            if isinstance(row_implied_rnd, dict) and row_implied_rnd.get('status') == 'available':
                from calculation_layer.expected_value_engine import ExpectedValueEngine
                row_rfr = _number(row.get('risk_free_rate'))
                eff_rfr = float(row_rfr) if row_rfr is not None else float(risk_free_rate or 0.0)
                rnd_eval = ExpectedValueEngine.evaluate_ev_from_rnd(
                    row_implied_rnd,
                    strike=float(row.get('strike')),
                    premium=float(row.get('entry_premium_per_share')),
                    option_type='call' if strategy.endswith('call') else 'put',
                    strategy_type=strategy,
                    contract_multiplier=int(_number(row.get('contract_multiplier')) or 0) or None,
                    risk_free_rate=eff_rfr,
                    horizon_years=horizon_val,
                )
                m['ev_at_implied_rnd_per_contract'] = rnd_eval.get('expected_value_per_contract')
                m['implied_rnd_pop'] = rnd_eval.get('probability_of_profit_at_expiry')
            else:
                m['ev_at_implied_rnd_per_contract'] = None
                m['implied_rnd_pop'] = None
            if independent or m['expected_return_on_max_loss'] is not None:
                diagnostics.append(row)
            bullish_position = strategy in {'long_call', 'short_put'} or m.get('position_basis') == 'covered_stock_plus_call'
            direction_ok = (
                not direction_unavailable
                and normalized_bias != 'neutral'
                and normalized_bias == ('bullish' if bullish_position else 'bearish')
            )
            m['direction_assessment'] = (
                'unavailable' if direction_unavailable else 'neutral' if normalized_bias == 'neutral'
                else 'aligned' if direction_ok else 'against'
            )
            m['direction_warning'] = (
                None
                if m['direction_assessment'] == 'aligned'
                else 'strategy_direction_against_technical_assessment'
                if m['direction_assessment'] == 'against'
                else 'technical_direction_unavailable_or_neutral'
            )
            if m['expected_value_per_contract'] > 0 and m['expected_return_on_max_loss'] is not None:
                all_diagnostics.append(row)
            blockers = list(m.get('comparability_reasons') or [])
            warning_values = row.get('quote_quality_warnings')
            if warning_values is None:
                qq_block = row.get('quote_quality')
                if isinstance(qq_block, dict):
                    warning_values = qq_block.get('warnings') or []
                elif isinstance(qq_block, (list, tuple, set)):
                    warning_values = qq_block
                else:
                    warning_values = []
            if isinstance(warning_values, str):
                warning_values = [warning_values]
            elif not isinstance(warning_values, (list, tuple, set)):
                warning_values = []
            execution_values = row.get('execution_block_reasons')
            if execution_values is None:
                execution_values = row.get('execution_blockers') or []
            if isinstance(execution_values, str):
                execution_values = [execution_values]
            elif not isinstance(execution_values, (list, tuple, set)):
                execution_values = []
            provider_evidence_gap = bool({
                str(value).strip()
                for value in (*warning_values, *execution_values)
                if str(value).strip()
            } & _PROVIDER_EVIDENCE_WARNINGS)
            if provider_evidence_gap and row.get('execution_gate') == 'pass':
                row['execution_gate'] = 'review_required'
            if row.get('execution_gate') != 'pass':
                blockers.append('報價或指派執行條件未通過')
            if m['direction_assessment'] == 'against' and not user_direction_override:
                blockers.append('策略方向與技術方向相反')
            if m['expected_value_per_contract'] <= 0:
                blockers.append('共同模型預期損益不為正')
            m['selection_blockers'] = blockers
            for reason in blockers:
                reasons[reason] = reasons.get(reason, 0) + 1
            if not blockers and m['expected_return_on_max_loss'] is not None:
                eligible.append(row)
        eligible.sort(key=rank, reverse=True)
        diagnostics.sort(key=rank, reverse=True)
        base['strategy_summary'][strategy] = {
            'candidate_count': len(rows), 'eligible_count': len(eligible),
            'best_candidate': summary(eligible[0]) if eligible else None,
            'diagnostic_candidate': summary(diagnostics[0]) if diagnostics else None,
            'diagnostic_top_candidates': [summary(row) for row in diagnostics[:max(1, limit)]],
            'top_candidates': [summary(row) for row in eligible[:max(1, limit)]],
            'analysis_action': 'CONDITIONAL_REVIEW' if eligible else 'NO_TRADE',
            'ranking_scope': 'within_strategy_only',
            'selection_blocker_counts': reasons,
        }
        all_eligible.extend(eligible)
    all_eligible.sort(key=rank, reverse=True)
    all_diagnostics.sort(key=rank, reverse=True)
    base.update({
        'status': 'available' if valid_forecast else 'unavailable',
        'action': ('INDEPENDENT_REVIEW' if independent else 'MODEL_PREFERENCE') if all_eligible else 'NO_TRADE',
        'selected_candidate': None if independent else summary(all_eligible[0]) if all_eligible else None,
        'diagnostic_candidate': None if independent else summary(all_diagnostics[0]) if all_diagnostics else None,
        'top_candidates': [] if independent else [summary(row) for row in all_eligible[:max(1, limit)]],
        'eligible_count': len(all_eligible),
    })
    return base
