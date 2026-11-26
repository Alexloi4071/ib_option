"""Freeze price predictions and assess future outcomes without changing labels.

Interval coverage, strike touch, theoretical terminal option payoff and actual
trade performance have different targets. This module never labels a blocked
recommendation strategy_suitable, fits a model, or submits an order.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import math
from typing import Any

import pandas as pd
import pandas_market_calendars as calendars

from calculation_layer.snapshot_model_details import price_coverage_intervals
from data_layer.data_policy import option_chain_rows
from utils.options_calendar import EASTERN


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        value = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return value if math.isfinite(value) else None


def aware_time(value: Any) -> datetime | None:
    try:
        stamp = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        return stamp.astimezone(timezone.utc) if stamp.tzinfo is not None else None
    except (TypeError, ValueError):
        return None


def build_forecast_validation_records(result: dict, *, origin: str = 'saved_during_analysis',
                                       created_at: str | None = None) -> dict:
    """One record per ticker/expiry/volatility input, not one per option row."""
    created_at = created_at or datetime.now(timezone.utc).isoformat()
    records, skipped = [], []
    grouped_rows = defaultdict(list)
    for row in result.get('candidate_audit_rows') or result.get('ranked') or []:
        if isinstance(row, dict):
            grouped_rows[f"{row.get('ticker')}:{row.get('expiration')}"].append(row)
    context = result.get('ibkr_context') or {}
    keys = set(result.get('snapshots') or {}) | set(result.get('joint_decision_by_ticker_expiry') or {})
    calendar = calendars.get_calendar('NYSE')
    for key in sorted(keys):
        ticker, separator, expiry = str(key).partition(':')
        if not separator:
            continue
        chain = (result.get('snapshots') or {}).get(key) or {}
        decision = (result.get('joint_decision_by_ticker_expiry') or {}).get(key) or {}
        quotes = [quote for side in ('calls', 'puts') for quote in option_chain_rows(chain.get(side))
                  if isinstance(quote, dict)]
        observed = aware_time(result.get('evaluation_time')) or aware_time((context.get('market_data') or {}).get('timestamp'))
        if observed is None:
            observed_times = [aware_time(quote.get('quote_observed_at') or quote.get('observed_at')) for quote in quotes]
            observed = max((stamp for stamp in observed_times if stamp is not None), default=None)
        basis = decision.get('underlying_price_basis') or {}
        spot = _number(basis.get('price')) or _number((context.get('underlying_prices') or {}).get(ticker))
        if observed is None or spot is None or spot <= 0:
            skipped.append({'key': key, 'reason': 'reference_price_or_timezone_verified_prediction_clock_missing'})
            continue
        try:
            schedule = calendar.schedule(start_date=expiry, end_date=expiry)
        except (TypeError, ValueError):
            schedule = []
        if not len(schedule):
            skipped.append({'key': key, 'reason': 'expiry_is_not_an_exchange_session'})
            continue
        end = schedule.iloc[0]['market_close'].to_pydatetime().astimezone(timezone.utc)
        if observed >= end:
            skipped.append({'key': key, 'reason': 'prediction_at_or_after_expiry'})
            continue
        horizon = (end - observed).total_seconds() / (365 * 86400)
        forecast = ((result.get('forecast_context') or {}).get('contexts') or {}).get(key) or {}
        iv = _number((forecast.get('components') or {}).get('current_iv'))
        iv_basis = (forecast.get('provenance') or {}).get('option_iv') or {}
        if iv is None:
            iv_quotes = []
            for quote in quotes:
                vol = _number(quote.get('implied_volatility_decimal'))
                if vol is None:
                    percent = _number(quote.get('implied_volatility_percent'))
                    vol = percent / 100 if percent is not None else None
                strike = _number(quote.get('strike'))
                if vol is not None and vol > 0 and strike is not None:
                    iv_quotes.append((abs(strike - spot), strike, vol, quote))
            if iv_quotes:
                _, strike, iv, quote = min(iv_quotes, key=lambda item: item[:3])
                iv_basis = {'source': quote.get('iv_source'), 'strike': strike,
                            'conId': quote.get('conId') or quote.get('con_id')}
        candidates = []
        common = {}
        for strategy, summary in (decision.get('strategy_summary') or {}).items():
            for candidate in summary.get('diagnostic_top_candidates') or [summary.get('diagnostic_candidate')]:
                if not isinstance(candidate, dict):
                    continue
                identity = candidate.get('contract_identity') or {}
                common[(strategy, str(identity.get('conId') or identity.get('con_id')))] = candidate.get('joint_metrics') or {}
        for row in grouped_rows.get(key) or []:
            identity = row.get('contract_identity') or {}
            con_id = row.get('conId') or row.get('con_id') or identity.get('conId')
            candidates.append({
                'strategy': row.get('strategy'), 'strike': row.get('strike'),
                'conId': con_id, 'multiplier': row.get('multiplier'),
                'entry_premium': row.get('entry_premium'), 'entry_basis': row.get('entry_basis'),
                'bid': row.get('bid'), 'ask': row.get('ask'),
                'price_validation_status': row.get('price_validation_status'),
                'entry_underlying_price': row.get('current_price') or row.get('stock_quote_price'),
                'execution_blocked': row.get('execution_blocked', True),
                'ranking_score': row.get('ranking_score'), 'strategy_rank': row.get('strategy_rank'),
                'common_metrics': deepcopy(common.get((row.get('strategy'), str(con_id))) or {}),
            })
        candidates.sort(key=lambda row: (str(row['strategy']), str(row['conId']), str(row['strike'])))
        sigma = _number(forecast.get('forecast_volatility'))
        if sigma is None:
            sigma = _number(decision.get('forecast_volatility_decimal'))
        for model, volatility in (('market_iv', iv), ('forecast', sigma)):
            if volatility is None or not 0 < volatility <= 5:
                skipped.append({'key': key, 'model': model, 'reason': 'saved_volatility_unavailable'})
                continue
            intervals = price_coverage_intervals(spot, volatility, horizon)
            record = {
                'schema_version': 'price_forecast_record_v1', 'ticker': ticker, 'expiration': expiry,
                'prediction_time': observed.isoformat(), 'outcome_time': end.isoformat(),
                'reference_price': spot, 'reference_price_source': basis.get('source') or 'saved_ibkr_underlying_price',
                'model': model, 'volatility_decimal': volatility, 'horizon_years': horizon,
                'model_version': ('market_iv_lognormal_v1' if model == 'market_iv' else
                                  str(forecast.get('model_name') or 'saved_forecast') + ':' +
                                  str((forecast.get('components') or {}).get('realized_anchor_method') or 'legacy_unspecified')),
                'distribution': 'lognormal_zero_expected_price_return', 'distribution_version': 1,
                'intervals': intervals, 'iv_provenance': iv_basis if model == 'market_iv' else None,
                'candidates': deepcopy(candidates) if model == 'forecast' else [],
                'candidate_scope': 'full_candidate_universe' if result.get('candidate_audit_schema') == 'full_ranked_candidate_rows_v1' else 'saved_subset',
                'prediction_origin': origin, 'created_at': created_at,
                'probability_calibrated': False, 'trade_performance_verified': False,
            }
            material = {key: value for key, value in record.items() if key not in {'created_at', 'candidates', 'candidate_scope'}}
            record['prediction_id'] = hashlib.sha256(json.dumps(material, sort_keys=True, default=str).encode()).hexdigest()
            records.append(record)
    return {'records': records, 'skipped': skipped, 'additional_provider_requests': 0}


def _daily_rows(data: Any, as_of: datetime) -> dict:
    """Only complete, valid NYSE sessions; conflicting duplicates are discarded."""
    if isinstance(data, dict):
        data = data.get('rows') or []
    frame = pd.DataFrame(data or []) if not isinstance(data, pd.DataFrame) else data.copy(deep=True)
    if frame.empty:
        return {}
    if 'timestamp' in frame:
        frame.index = pd.to_datetime(frame.pop('timestamp'), errors='coerce')
    if not isinstance(frame.index, pd.DatetimeIndex) or frame.index.hasnans:
        return {}
    frame.columns = [str(column).capitalize() for column in frame.columns]
    if any(column not in frame for column in ('Open', 'High', 'Low', 'Close')):
        return {}
    frame = frame[['Open', 'High', 'Low', 'Close']].apply(pd.to_numeric, errors='coerce')
    frame.index = pd.Index([stamp.date().isoformat() for stamp in frame.index])
    schedule = calendars.get_calendar('NYSE').schedule(start_date=min(frame.index), end_date=max(frame.index))
    result = {}
    for stamp, group in frame.groupby(level=0):
        session = pd.Timestamp(stamp)
        if len(group.drop_duplicates()) != 1 or session not in schedule.index:
            continue
        close_time = schedule.loc[session, 'market_close'].to_pydatetime()
        if close_time > as_of:
            continue
        row = group.iloc[0]
        values = [_number(row[column]) for column in ('Open', 'High', 'Low', 'Close')]
        if any(value is None or value <= 0 for value in values):
            continue
        op, hi, lo, cl = values
        if hi < max(op, lo, cl) or lo > min(op, hi, cl):
            continue
        result[stamp] = dict(zip(('open', 'high', 'low', 'close'), values))
    return result


def evaluate_forecast_record(record: dict, bars: Any, *, as_of: str,
                              total_cost_per_contract: float | None = None) -> dict:
    """Assess frozen endpoints; terminal option payoff remains a diagnostic proxy."""
    now = aware_time(as_of)
    start, end = aware_time(record.get('prediction_time')), aware_time(record.get('outcome_time'))
    base = {'prediction_id': record.get('prediction_id'), 'ticker': record.get('ticker'),
            'expiration': record.get('expiration'), 'model': record.get('model'),
            'prediction_time': record.get('prediction_time'), 'outcome_time': record.get('outcome_time'),
            'prediction_origin': record.get('prediction_origin'), 'status': 'unavailable',
            'model_version': record.get('model_version') or 'legacy_unspecified',
            'coverage': [], 'candidate_outcomes': [], 'strategy_suitable': None,
            'actual_trade_performance_verified': False}
    if now is None or start is None or end is None or start >= end:
        return {**base, 'reason': 'invalid_or_naive_validation_clock'}
    if now < start:
        return {**base, 'reason': 'validation_precedes_prediction'}
    matured = now >= end
    rows = _daily_rows(bars, now)
    expiry = end.astimezone(EASTERN).date().isoformat()
    terminal = (rows.get(expiry) or {}).get('close') if matured else None
    if matured and terminal is None:
        return {**base, 'reason': 'exact_expiry_session_close_missing'}
    coverage = []
    for interval in (record.get('intervals') or []) if matured else []:
        lower, upper = _number(interval.get('lower')), _number(interval.get('upper'))
        nominal = _number(interval.get('nominal_coverage'))
        if lower is None or upper is None or lower > upper or nominal is None or not 0 < nominal < 1:
            continue
        score = upper - lower + 2 / (1 - nominal) * max(lower - terminal, terminal - upper, 0)
        reference = _number(record.get('reference_price'))
        coverage.append({'nominal_coverage': nominal, 'lower': lower, 'upper': upper,
                         'covered': lower <= terminal <= upper,
                         'interval_score': score,
                         'normalized_interval_score': score / reference if reference and reference > 0 else None})
    path_end = min(end.astimezone(EASTERN).date(), now.astimezone(EASTERN).date())
    schedule = calendars.get_calendar('NYSE').schedule(start_date=start.astimezone(EASTERN).date(), end_date=path_end)
    sessions = [(stamp.date().isoformat(), row['market_open'].to_pydatetime(), row['market_close'].to_pydatetime())
                for stamp, row in schedule.iterrows() if start < row['market_close'].to_pydatetime() <= now]
    missing = [day for day, _, _ in sessions if day not in rows]
    costs = _number(total_cost_per_contract)
    if total_cost_per_contract is not None and (costs is None or costs < 0):
        raise ValueError('Explicit round-trip costs must be finite and non-negative')
    outcomes = []
    spot = _number(record.get('reference_price'))
    for candidate in record.get('candidates') or []:
        strategy, strike = candidate.get('strategy'), _number(candidate.get('strike'))
        if strategy not in {'long_call', 'long_put', 'short_call', 'short_put'} or strike is None or strike <= 0:
            continue
        call = strategy.endswith('call')
        touched = True if spot is not None and (spot >= strike if call else spot <= strike) else None
        ambiguous = False
        for day, opening, _ in sessions:
            row = rows.get(day)
            if row is None:
                continue
            hit = row['high'] >= strike if call else row['low'] <= strike
            if hit and opening >= start:
                touched = True
            elif hit:
                ambiguous = True
        if touched is not True and matured and not missing and not ambiguous:
            touched = False
        bid, ask = _number(candidate.get('bid')), _number(candidate.get('ask'))
        premium, multiplier = _number(candidate.get('entry_premium')), _number(candidate.get('multiplier'))
        side = 'ask' if strategy.startswith('long') else 'bid'
        valid_entry = (bid is not None and ask is not None and 0 <= bid <= ask and ask > 0
                       and premium is not None and premium > 0 and multiplier is not None and multiplier > 0
                       and candidate.get('entry_basis') == side
                       and math.isclose(premium, ask if side == 'ask' else bid, abs_tol=1e-8))
        entry_spot = _number(candidate.get('entry_underlying_price')) or spot
        if entry_spot is not None:
            entry_intrinsic = max(entry_spot - strike, 0) if call else max(strike - entry_spot, 0)
            valid_entry = valid_entry and premium is not None and premium >= entry_intrinsic - 1e-6
        if candidate.get('price_validation_status') not in (None, 'valid'):
            valid_entry = False
        gross = None
        metrics = candidate.get('common_metrics') or {}
        covered = metrics.get('position_basis') == 'covered_stock_plus_call'
        risk = None
        if valid_entry and terminal is not None:
            intrinsic = max(terminal - strike, 0) if call else max(strike - terminal, 0)
            gross = (1 if side == 'ask' else -1) * (intrinsic - premium) * multiplier
            if covered:
                gross = gross + (terminal - spot) * multiplier if spot is not None else None
            risk = (premium if side == 'ask' else spot - premium if covered and spot else strike - premium if strategy == 'short_put' else None)
            risk = risk * multiplier if risk is not None and risk > 0 else None
        net = gross - costs if gross is not None and costs is not None else None
        outcomes.append({
            'strategy': strategy, 'strike': strike, 'conId': candidate.get('conId'),
            'strategy_rank': candidate.get('strategy_rank'), 'strike_touched': touched,
            'touch_limitation': 'missing_path_sessions' if missing and touched is not True else 'entry_session_order_unknown' if ambiguous and touched is not True else None,
            'theoretical_terminal_gross_pnl_per_contract': gross,
            'theoretical_terminal_net_pnl_per_contract': net,
            'gross_profit_proxy': gross > 0 if gross is not None else None,
            'net_profit_proxy': net > 0 if net is not None else None,
            'entry_execution_blocked': candidate.get('execution_blocked', True),
            'terminal_payoff_proxy_entry_usable': valid_entry,
            'position_basis': 'covered_stock_plus_call' if covered else 'single_option',
            'terminal_return_on_max_loss_proxy': gross / risk if gross is not None and risk else None,
            'model_profit_probability': (candidate.get('common_metrics') or {}).get('probability_of_profit_at_expiry'),
            'outcome_method': 'underlying_terminal_contract_payoff_proxy',
            'strategy_suitable': None,
        })
    ranking_validation = {}
    for strategy in ('long_call', 'long_put', 'short_call', 'short_put'):
        valid = [row for row in outcomes if row['strategy'] == strategy and row['terminal_return_on_max_loss_proxy'] is not None]
        # Stored ranks can span tickers/expiries. The first saved rank within
        # this strategy/expiry is its leader, even when the global rank is >1.
        ranked = [row for row in outcomes if row['strategy'] == strategy and _number(row.get('strategy_rank')) is not None]
        top_row = min(ranked, key=lambda row: float(row['strategy_rank'])) if ranked else None
        top = top_row if top_row and top_row['terminal_return_on_max_loss_proxy'] is not None else None
        best = max(valid, key=lambda row: row['terminal_return_on_max_loss_proxy']) if valid else None
        ranking_validation[strategy] = {
            'status': 'diagnostic_terminal_payoff_only' if top and best else 'rank_or_finite_risk_inputs_missing',
            'comparison_scope': record.get('candidate_scope') or 'saved_subset',
            'objective': 'terminal_gross_payoff_divided_by_finite_max_loss_within_same_strategy_and_expiry',
            'rank_one_conId': top.get('conId') if top else None,
            'rank_one_return_proxy': top['terminal_return_on_max_loss_proxy'] if top else None,
            'best_saved_candidate_in_hindsight': best.get('conId') if best else None,
            'best_saved_return_proxy': best['terminal_return_on_max_loss_proxy'] if best else None,
            'rank_one_matches_hindsight_best': math.isclose(top['terminal_return_on_max_loss_proxy'], best['terminal_return_on_max_loss_proxy']) if top and best else None,
            'actual_recommendation_win_rate_verified': False,
        }
    return {**base, 'status': 'evaluated' if matured else 'pending', 'terminal_stock_price': terminal,
            'reason': None if matured else 'forecast_horizon_not_finished',
            'terminal_price_basis': 'expiry_RTH_daily_close', 'coverage': coverage,
            'missing_path_sessions': missing, 'candidate_outcomes': outcomes,
            'ranking_validation': ranking_validation,
            'limitations': ['Underlying outcomes do not prove option fills, adjusted deliverables, early assignment, or actual trade profits.',
                            'Pending non-touches are censored, not failures; only confirmed touches can be reported before the horizon ends.',
                            'Unknown costs leave net P/L and net win-rate labels unavailable.']}


def _wilson(successes: int, count: int) -> list[float] | None:
    if not count:
        return None
    z = 1.959963984540054
    p, z2 = successes / count, z * z
    center = (p + z2 / (2 * count)) / (1 + z2 / count)
    radius = z * math.sqrt(p * (1 - p) / count + z2 / (4 * count * count)) / (1 + z2 / count)
    return [max(0, center - radius), min(1, center + radius)]


def summarize_forecast_outcomes(results: list[dict], *, minimum_independent_samples: int = 100) -> dict:
    unique = {row.get('prediction_id'): row for row in results if row.get('prediction_id')}
    cohorts = defaultdict(list)
    for row in unique.values():
        if row.get('status') == 'evaluated':
            cohorts[(row.get('ticker'), row.get('model'), row.get('model_version'), row.get('prediction_origin'))].append(row)
    selected = set()
    for rows in cohorts.values():
        prior_end = None
        for row in sorted(rows, key=lambda item: (item['outcome_time'], item['prediction_time'])):
            start, end = aware_time(row['prediction_time']), aware_time(row['outcome_time'])
            if prior_end is None or start > prior_end:
                selected.add(row['prediction_id'])
                prior_end = end
    buckets = defaultdict(list)
    for row in unique.values():
        for coverage in row.get('coverage') or []:
            key = (row.get('model'), row.get('model_version') or 'legacy_unspecified', row.get('prediction_origin'), coverage['nominal_coverage'])
            buckets[key].append((row['prediction_id'] in selected, coverage['covered'], coverage.get('normalized_interval_score')))
    metrics = []
    for (model, version, origin, nominal), values in sorted(buckets.items()):
        independent = [hit for included, hit, score in values if included]
        scores = [score for included, _, score in values if included and score is not None]
        count, hits = len(independent), sum(independent)
        metrics.append({'model': model, 'model_version': version, 'prediction_origin': origin, 'nominal_coverage': nominal,
                        'raw_observation_count': len(values), 'nonoverlapping_sample_count': count,
                        'observed_coverage_nonoverlapping': hits / count if count else None,
                        'coverage_gap': hits / count - nominal if count else None,
                        'wilson_interval_95': _wilson(hits, count),
                        'mean_normalized_interval_score': sum(scores) / len(scores) if scores else None,
                        'sample_gate_met': count >= minimum_independent_samples})
    return {
        'unique_prediction_count': len(unique), 'status_counts': dict(Counter(row['status'] for row in unique.values())),
        'duplicate_prediction_count': len(results) - len(unique), 'coverage_metrics': metrics,
        'minimum_nonoverlapping_samples': minimum_independent_samples,
        'calibration_status': 'not_calibrated', 'actual_trade_win_rate': None,
        'calibration_fit_performed': False, 'canonical_trade_labels_changed': False,
        'limitations': ['Nonoverlap removes repeated horizons within each ticker/model/origin; cross-ticker and regime dependence may remain.',
                        'Reconstructed intervals validate the declared distribution using saved inputs; they are not prospectively saved interval predictions.',
                        'Coverage evidence and terminal-payoff proxies cannot establish actual option-trade win rates.'],
    }
