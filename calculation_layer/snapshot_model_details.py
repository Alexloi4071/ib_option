"""Reconstruct legacy model detail using one saved scan, without provider calls.

Missing fundamental/pricing inputs stay missing. Distribution coverage is a
model assumption, never recommendation confidence or an empirical win rate.
"""
from __future__ import annotations

import math
from statistics import NormalDist
from typing import Any

import pandas as pd

from calculation_layer.module18_historical_volatility import HistoricalVolatilityCalculator
from calculation_layer.module1_support_resistance import lognormal_price_bounds
from data_layer.data_policy import option_chain_rows


STRATEGIES = ('long_call', 'long_put', 'short_call', 'short_put')


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        value = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return value if math.isfinite(value) else None


def price_coverage_intervals(spot: float, volatility: float, horizon: float, *,
                             coverage_levels: tuple[float, ...] = (.68, .80, .90, .95, .99)) -> list[dict]:
    """Central terminal-price intervals under E[S_T]=S_0 lognormal dynamics.

    Linear intervals reproduce the old small-return approximation. They are
    reported separately because their probability mass is not the lognormal
    model's stated coverage, especially over longer/volatile horizons.
    """
    values = [_number(value) for value in (spot, volatility, horizon)]
    if any(value is None or value <= 0 for value in values):
        return []
    spot, volatility, horizon = values
    scale = volatility * math.sqrt(horizon)
    rows = []
    levels = [_number(value) for value in coverage_levels]
    if not levels or any(value is None or not 0 < value < 1 for value in levels):
        raise ValueError('Coverage levels must be finite probabilities between zero and one')
    for coverage in sorted(set(levels)):
        z = NormalDist().inv_cdf((1 + coverage) / 2)
        move = spot * scale * z
        try:
            lower, upper = lognormal_price_bounds(spot, scale, z)
        except (OverflowError, ValueError):
            return []
        if not all(math.isfinite(value) for value in (lower, upper, move)):
            return []
        rows.append({
            'nominal_coverage': coverage, 'z_score': z,
            'lower': lower, 'upper': upper,
            'linear_approximation_lower': spot - move,
            'linear_approximation_upper': spot + move,
            'linear_approximation_move': move,
        })
    return rows


def _quote_for(chain: dict, candidate: dict) -> dict:
    identity = candidate.get('contract_identity') or {}
    con_id = identity.get('conId') or identity.get('con_id')
    symbol = identity.get('localSymbol') or identity.get('local_symbol')
    if not con_id and not symbol:
        return {}
    side = 'calls' if str(candidate.get('strategy')).endswith('call') else 'puts'
    matches = []
    for quote in chain.get(side) or []:
        if con_id and str(quote.get('conId') or quote.get('con_id')) != str(con_id):
            continue
        if not con_id and (quote.get('localSymbol') or quote.get('local_symbol')) != symbol:
            continue
        if symbol and (quote.get('localSymbol') or quote.get('local_symbol')) != symbol:
            continue
        if _number(quote.get('strike')) != _number(candidate.get('strike')):
            continue
        if quote.get('expiration') and quote['expiration'] != candidate.get('expiration'):
            continue
        matches.append(quote)
    return matches[0] if len(matches) == 1 else {}


def _strategy_details(chain: dict, strategy: str, summary: dict, spot: float | None) -> dict:
    candidate = summary.get('best_candidate') or summary.get('diagnostic_candidate') or {}
    metrics = candidate.get('joint_metrics') or {}
    quote = _quote_for(chain, candidate)
    strike = _number(candidate.get('strike'))
    premium = _number(candidate.get('entry_premium_per_share'))
    multiplier = _number(candidate.get('contract_multiplier'))
    sign = 1 if strategy.startswith('long_') else -1
    scenarios = []
    if (spot and strike and premium is not None and premium > 0 and multiplier and
            metrics.get('status') == 'available'):
        for change in (-.20, -.10, -.05, 0, .05, .10, .20):
            terminal = spot * (1 + change)
            intrinsic = max(terminal - strike, 0) if strategy.endswith('call') else max(strike - terminal, 0)
            pnl = sign * (intrinsic - premium) * multiplier
            if metrics.get('position_basis') == 'covered_stock_plus_call':
                pnl += (terminal - spot) * multiplier
            scenarios.append({'stock_change': change, 'terminal_stock_price': terminal,
                              'payoff_per_contract': pnl})
    delta = _number(quote.get('delta'))
    greek_values = {}
    for greek in ('delta', 'gamma', 'theta', 'vega'):
        value = _number(quote.get(greek))
        greek_values[greek] = {
            'option_quote_value': value,
            'position_per_contract': value * sign * multiplier if value is not None and multiplier else None,
        }
    return {
        'status': 'available' if scenarios else 'unavailable',
        'candidate': candidate, 'quote': {key: quote.get(key) for key in (
            'conId', 'localSymbol', 'bid', 'ask', 'volume', 'open_interest', 'open_interest_as_of',
            'implied_volatility_percent', 'quote_observed_at', 'source_timestamp', 'greeks_source',
            'theta_unit', 'vega_unit', 'theta_day_count_basis', 'theta_day_count_basis_verified',
        )},
        'scenarios': scenarios, 'greeks': greek_values,
        'elasticity_absolute': abs(delta) * spot / premium if delta is not None and spot and premium and premium > 0 else None,
        'greek_projection_is_local_approximation': True,
        'probability_calibrated': False,
    }


MISSING_MODEL_INPUTS = (
    (2, '公允價值／持有成本', '缺少同次快照的期限配對利率、股息現值；不是企業內在價值模型。'),
    (3, '期權定價偏離', '缺少可核對的理論定價輸入；市場 IV 反推原價不能用來證明便宜。'),
    (4, 'PE 估值', '缺少同次 EPS、PE、財報期間及合理倍數依據。'),
    (5, '利率與 PE', '缺少同次長債利率、估值倍數及行業資料；利率倒數只是估值參考。'),
    (6, '持股對沖數量', '缺少已確認的對沖股數、目標 Delta 及交割股數。'),
    (11, '合成股票', '缺少相同行使價的完整成交、融資及交割證據。'),
    (12, '持股及期權年化收益', '缺少持股成本、股息和明確持倉用途；不能把單次權利金假定每期重複。'),
    (14, '監察崗位', '缺少經核實的日內入場、期權平倉與風險觸發資料。'),
    (15, '美式／歐式理論定價', '缺少同次期限配對利率、投射股息及可靠價格同步證據，不套用預設利率。'),
    (17, '反推隱含波動率', '本次保留 IBKR IV；缺利率／股息／同步報價，不另造反推 IV。'),
    (19, 'Put-Call Parity', '缺少同次利率、股息、借券及可成交配對；美式期權不能直接當歐式等式。'),
    (20, '基本面健康', '缺少同次盈利、負債、ROE、利潤率與機構持股資料。'),
    (21, '相對動量過濾', '日線方向已有輸出；缺少同次基準指數資料，不能宣稱完成相對動量模型。'),
    (23, '歷史 IV 門檻', '缺少歷史同口徑 IV 序列；HV 不能冒充歷史 IV Rank／Percentile。'),
    (28, '個人資金倉位', '缺少使用者每筆風險預算及接貨／備兌意願；沒有預設個人化建倉數量。'),
    (30, '異動與 OI 變化', '缺少可比的上一日 OI 生效日期及逐筆買賣方向，成交量不證明買方／賣方意圖。'),
    (32, '組合期權', '四個單腿獨立分析；多腿仍須全腿同步報價、交割及指派證據另行驗證。'),
    (41, '跨到期波動率曲面', '單一期限不足以驗證期限結構；單期限 IV 微笑另列。'),
    (47, '財報波動率回落', '財報日期未經官方確認，沒有事件前後可比 IV，不能量化可靠回落幅度。'),
    (66, '交易結果校準', '此保存快照沒有已標註的期權出入場／到期結果；模型機率尚未實證校準。'),
)


def build_snapshot_model_details(result: dict) -> dict[str, dict]:
    """Return per-expiry inputs/outputs; never mutate the saved source."""
    details = {}
    for key, decision in (result.get('joint_decision_by_ticker_expiry') or {}).items():
        ticker, _, expiry = key.partition(':')
        forecast = ((result.get('forecast_context') or {}).get('contexts') or {}).get(key) or {}
        daily = ((result.get('forecast_context') or {}).get('daily_inputs') or {}).get(ticker) or {}
        snapshot = (result.get('snapshots') or {}).get(key) or {}
        chain = {side: option_chain_rows(snapshot.get(side)) for side in ('calls', 'puts')}
        spot = _number((decision.get('underlying_price_basis') or {}).get('price'))
        horizon = next((_number((candidate.get('joint_metrics') or {}).get('horizon_years'))
                        for summary in (decision.get('strategy_summary') or {}).values()
                        for candidate in [summary.get('best_candidate') or summary.get('diagnostic_candidate') or {}]
                        if _number((candidate.get('joint_metrics') or {}).get('horizon_years'))), None)
        if horizon is None:
            from data_layer.freshness import parse_timestamp
            from utils.options_calendar import time_to_option_expiration_years
            observed = parse_timestamp(result.get('evaluation_time'))
            if observed is not None:
                try:
                    horizon = time_to_option_expiration_years(expiry, now=observed)
                except (ValueError, TypeError):
                    pass
        iv = _number((forecast.get('components') or {}).get('current_iv'))
        sigma = _number(decision.get('forecast_volatility_decimal'))
        intervals = {}
        for name, volatility in (('market_iv', iv), ('forecast', sigma)):
            rows = price_coverage_intervals(spot, volatility, horizon)
            intervals[name] = {
                'status': 'available' if rows else 'unavailable',
                'spot': spot, 'volatility_decimal': volatility, 'horizon_years': horizon,
                'day_count_basis': 'actual_365_to_exchange_close', 'rows': rows,
                'model': 'lognormal_zero_expected_price_return', 'empirically_calibrated': False,
                'iv_provenance': (forecast.get('provenance') or {}).get('option_iv') if name == 'market_iv' else forecast.get('model_name'),
            }
        historical = {'status': 'unavailable', 'windows': {}}
        rows = daily.get('rows') or []
        if rows:
            frame = pd.DataFrame(rows)
            if 'timestamp' in frame and 'Close' in frame:
                frame = frame.set_index(pd.to_datetime(frame.pop('timestamp')))
                calculator = HistoricalVolatilityCalculator()
                for window in (10, 20, 30, 60, 90):
                    if len(frame) >= window:
                        try:
                            historical['windows'][str(window)] = calculator.calculate_hv(
                                frame, window=window, calculation_date=str(result.get('evaluation_time'))[:10],
                            ).to_dict()
                        except (TypeError, ValueError, KeyError):
                            continue
                if historical['windows']:
                    historical['status'] = 'available'
                historical['source'] = (daily.get('metadata') or {}).get('source')
                historical['annualization_days'] = 252
        totals = {}
        for side in ('calls', 'puts'):
            quotes = chain.get(side) or []
            totals[side] = {'contracts': len(quotes)}
            for field in ('volume', 'open_interest'):
                values = [_number(quote.get(field)) for quote in quotes]
                valid = [value for value in values if value is not None and value >= 0]
                totals[side][field] = sum(valid) if valid else None
                totals[side][field + '_missing_count'] = len(values) - len(valid)
            totals[side]['oi_date_unverified_count'] = sum(not quote.get('open_interest_as_of') for quote in quotes)
        ratios = {}
        for field in ('volume', 'open_interest'):
            call_total, put_total = totals['calls'].get(field), totals['puts'].get(field)
            ratios[field] = put_total / call_total if call_total and put_total is not None else None
        smile = {}
        for side in ('calls', 'puts'):
            valid = [quote for quote in chain.get(side) or []
                     if _number(quote.get('delta')) is not None
                     and _number(quote.get('implied_volatility_decimal')) is not None]
            nearest = min(valid, key=lambda quote: abs(abs(float(quote['delta'])) - .25)) if valid else {}
            smile[side] = {field: nearest.get(field) for field in ('strike', 'delta', 'implied_volatility_decimal', 'conId')}
        call_iv = _number(smile['calls'].get('implied_volatility_decimal'))
        put_iv = _number(smile['puts'].get('implied_volatility_decimal'))
        smile['put_minus_call_iv_percentage_points'] = (put_iv - call_iv) * 100 if call_iv is not None and put_iv is not None else None
        details[key] = {
            'schema_version': 'snapshot_model_details_v1',
            'evaluation_time': result.get('evaluation_time'), 'ticker': ticker, 'expiration': expiry,
            'source': 'same_scan_saved_inputs', 'additional_provider_requests': 0,
            'price_intervals': intervals, 'historical_volatility': historical,
            'option_activity': {'totals': totals, 'put_call_ratios': ratios,
                                'interpretation': 'descriptive_only_not_trade_direction'},
            'smile_near_25_delta': smile,
            'strategies': {strategy: _strategy_details(chain, strategy,
                           (decision.get('strategy_summary') or {}).get(strategy) or {}, spot)
                           for strategy in STRATEGIES},
            'unavailable_models': [{'module': number, 'title': title, 'reason': reason}
                                   for number, title, reason in MISSING_MODEL_INPUTS],
        }
    return details
