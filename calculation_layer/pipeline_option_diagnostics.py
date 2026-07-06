from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

import pandas as pd


class OptionPipelineDiagnostics:
    """Pipeline-facing option chain diagnostics and quote-based payoff helpers."""

    STRATEGY_KEYS = ('long_call', 'long_put', 'short_call', 'short_put')
    STRATEGY_LABELS = {
        'long_call': 'Long Call',
        'long_put': 'Long Put',
        'short_call': 'Short Call',
        'short_put': 'Short Put',
        'bull_put_spread': 'Bull Put Spread',
        'bear_call_spread': 'Bear Call Spread',
    }

    def normalize_option_chain(self, option_chain: Dict[str, Any] | None) -> Dict[str, List[Dict[str, Any]]]:
        option_chain = option_chain or {}
        return {
            'calls': self._normalize_side(option_chain.get('calls')),
            'puts': self._normalize_side(option_chain.get('puts')),
        }

    def assess_chain_completeness(
        self,
        option_chain: Dict[str, Any] | None,
        current_price: float,
        session_type: str = 'primary',
        nearby_count: int = 5,
    ) -> Dict[str, Any]:
        option_chain = option_chain or {}
        normalized = self.normalize_option_chain(option_chain)
        calls = normalized['calls']
        puts = normalized['puts']

        call_side = self._build_side_coverage(calls, current_price=current_price, nearby_count=nearby_count)
        put_side = self._build_side_coverage(puts, current_price=current_price, nearby_count=nearby_count)

        bid_ask_avg = self._avg(
            call_side.get('bid_ask_coverage_pct'),
            put_side.get('bid_ask_coverage_pct'),
        )
        mark_avg = self._avg(
            call_side.get('mark_price_coverage_pct'),
            put_side.get('mark_price_coverage_pct'),
        )
        market_avg = self._avg(
            call_side.get('market_price_coverage_pct'),
            put_side.get('market_price_coverage_pct'),
        )
        oi_positive_avg = self._avg(
            call_side.get('open_interest_positive_rate_pct'),
            put_side.get('open_interest_positive_rate_pct'),
        )
        volume_positive_avg = self._avg(
            call_side.get('volume_positive_rate_pct'),
            put_side.get('volume_positive_rate_pct'),
        )
        atm_priced_count = int(call_side.get('atm_priced_count', 0)) + int(put_side.get('atm_priced_count', 0))
        atm_executable_count = int(call_side.get('atm_executable_count', 0)) + int(put_side.get('atm_executable_count', 0))

        completeness_score = (
            market_avg * 0.35 +
            bid_ask_avg * 0.25 +
            min(100.0, atm_executable_count * 20.0) * 0.20 +
            oi_positive_avg * 0.10 +
            volume_positive_avg * 0.10
        )

        if market_avg < 20.0 or atm_priced_count < 2:
            execution_mode = 'unavailable'
            status = 'insufficient'
        elif bid_ask_avg < 10.0 or atm_executable_count < 2:
            execution_mode = 'quote_only'
            status = 'diagnostic_only'
        elif session_type in ('overnight', 'premarket'):
            execution_mode = 'frozen_provisional'
            status = 'usable'
        else:
            execution_mode = 'live_ready'
            status = 'usable'

        reasons: List[str] = []
        ibkr_market_data = self._extract_ibkr_market_data_context(option_chain, normalized)
        if session_type in ('overnight', 'premarket'):
            reasons.append(f'Non-primary session detected: {session_type}')
        if ibkr_market_data['market_data_type'] in (3, 4):
            reasons.append(
                f"IBKR option quotes are delayed/frozen (market_data_type={ibkr_market_data['market_data_type']})"
            )
        if ibkr_market_data['bad_quote_rate_pct'] >= 20.0:
            reasons.append(f"IBKR bad quote rate is {ibkr_market_data['bad_quote_rate_pct']:.1f}%")
        if ibkr_market_data['wide_spread_rate_pct'] >= 20.0:
            reasons.append(f"Wide bid/ask spread rate is {ibkr_market_data['wide_spread_rate_pct']:.1f}%")
        if ibkr_market_data['mark_only_rate_pct'] >= 50.0:
            reasons.append(f"Mark-only quote rate is {ibkr_market_data['mark_only_rate_pct']:.1f}%")
        if ibkr_market_data.get('model_greeks_rate_pct', 100.0) < 25.0:
            reasons.append(f"IBKR model Greeks coverage is only {ibkr_market_data['model_greeks_rate_pct']:.1f}%")
        if ibkr_market_data.get('model_iv_rate_pct', 100.0) < 25.0:
            reasons.append(f"IBKR model IV coverage is only {ibkr_market_data['model_iv_rate_pct']:.1f}%")
        if market_avg < 50.0:
            reasons.append(f'Market price coverage is only {market_avg:.1f}%')
        if bid_ask_avg < 25.0:
            reasons.append(f'Bid/ask coverage is only {bid_ask_avg:.1f}%')
        if oi_positive_avg < 15.0:
            reasons.append(f'Positive open interest coverage is only {oi_positive_avg:.1f}%')
        if volume_positive_avg < 10.0:
            reasons.append(f'Positive volume coverage is only {volume_positive_avg:.1f}%')
        if atm_executable_count < 2:
            reasons.append('Too few ATM-near contracts have executable quotes')

        return {
            'status': status,
            'execution_mode': execution_mode,
            'session_type': session_type,
            'overall': {
                'completeness_score_pct': round(completeness_score, 2),
                'avg_bid_ask_coverage_pct': round(bid_ask_avg, 2),
                'avg_mark_price_coverage_pct': round(mark_avg, 2),
                'avg_market_price_coverage_pct': round(market_avg, 2),
                'avg_open_interest_positive_rate_pct': round(oi_positive_avg, 2),
                'avg_volume_positive_rate_pct': round(volume_positive_avg, 2),
                'atm_priced_count': atm_priced_count,
                'atm_executable_count': atm_executable_count,
                'quote_only_diagnostic_ready': execution_mode in ('quote_only', 'frozen_provisional', 'live_ready'),
                'ranking_ready': execution_mode in ('frozen_provisional', 'live_ready'),
            },
            'ibkr_market_data': ibkr_market_data,
            'reasons': reasons,
            'calls': call_side,
            'puts': put_side,
        }

    def build_quote_based_payoffs(
        self,
        option_chain: Dict[str, Any] | None,
        current_price: float,
        module22_results: Dict[str, Any] | None = None,
        vertical_results: Dict[str, List[Any]] | None = None,
    ) -> Dict[str, Any]:
        normalized = self.normalize_option_chain(option_chain)
        module22_results = module22_results or {}
        vertical_results = vertical_results or {}

        results = {
            'long_call': self._build_single_leg_payoff(
                strategy_key='long_call',
                option_type='call',
                side_rows=normalized['calls'],
                current_price=current_price,
                module22_results=module22_results,
            ),
            'long_put': self._build_single_leg_payoff(
                strategy_key='long_put',
                option_type='put',
                side_rows=normalized['puts'],
                current_price=current_price,
                module22_results=module22_results,
            ),
            'bull_put_spread': self._build_vertical_spread_payoff(
                strategy_key='bull_put_spread',
                spreads=vertical_results.get('bull_put') or [],
                target_short_strike=self._resolve_best_strike(module22_results, 'short_put'),
            ),
            'bear_call_spread': self._build_vertical_spread_payoff(
                strategy_key='bear_call_spread',
                spreads=vertical_results.get('bear_call') or [],
                target_short_strike=self._resolve_best_strike(module22_results, 'short_call'),
            ),
        }

        return {
            'status': 'success',
            'strategies': results,
        }

    def build_ranking_stability(self, module22_results: Dict[str, Any] | None) -> Dict[str, Any]:
        module22_results = module22_results or {}
        diagnostics: Dict[str, Any] = {}
        dominant_counts = {'liquidity': 0, 'greeks': 0, 'iv': 0, 'risk_reward': 0}
        liquidity_dominant = []
        tight_races = []

        for strategy_key in self.STRATEGY_KEYS:
            strategy_data = module22_results.get(strategy_key)
            if not isinstance(strategy_data, dict):
                continue

            top_recommendations = strategy_data.get('top_recommendations') or []
            if not top_recommendations:
                continue

            top = top_recommendations[0]
            components = {
                'liquidity': float(top.get('liquidity_score') or 0.0),
                'greeks': float(top.get('greeks_score') or 0.0),
                'iv': float(top.get('iv_score') or 0.0),
                'risk_reward': float(top.get('risk_reward_score') or 0.0),
            }
            ranked_components = sorted(components.items(), key=lambda item: item[1], reverse=True)
            dominant_factor, dominant_value = ranked_components[0]
            second_factor, second_value = ranked_components[1]
            dominance_margin = dominant_value - second_value
            dominant_counts[dominant_factor] += 1

            score_gap_to_second = None
            if len(top_recommendations) > 1:
                score_gap_to_second = float(top.get('composite_score') or 0.0) - float(
                    top_recommendations[1].get('composite_score') or 0.0
                )

            flags: List[str] = []
            if dominant_factor == 'liquidity' and dominance_margin >= 15.0:
                flags.append('liquidity_dominant')
                liquidity_dominant.append(strategy_key)
            if score_gap_to_second is not None and score_gap_to_second < 3.0:
                flags.append('tight_ranking')
                tight_races.append(strategy_key)

            diagnostics[strategy_key] = {
                'strategy_label': self.STRATEGY_LABELS[strategy_key],
                'top_strike': top.get('strike'),
                'top_score': top.get('composite_score'),
                'runner_up_strike': (
                    top_recommendations[1].get('strike')
                    if len(top_recommendations) > 1
                    else None
                ),
                'score_gap_to_second': round(score_gap_to_second, 4) if score_gap_to_second is not None else None,
                'dominant_factor': dominant_factor,
                'dominant_factor_margin': round(dominance_margin, 4),
                'component_scores': {key: round(value, 4) for key, value in components.items()},
                'flags': flags,
            }

        overall_flags: List[str] = []
        if len(liquidity_dominant) >= 2:
            overall_flags.append('liquidity_overweights_multiple_strategies')
        if len(tight_races) >= 2:
            overall_flags.append('multiple_rankings_are_tight')

        return {
            'status': 'success' if diagnostics else 'unavailable',
            'dominant_factor_counts': dominant_counts,
            'liquidity_dominant_strategies': liquidity_dominant,
            'tight_race_strategies': tight_races,
            'overall_flags': overall_flags,
            'strategies': diagnostics,
        }

    def _normalize_side(self, side_data: Any) -> List[Dict[str, Any]]:
        if side_data is None:
            return []
        if isinstance(side_data, pd.DataFrame):
            if side_data.empty:
                return []
            rows = side_data.to_dict('records')
        elif isinstance(side_data, list):
            rows = side_data
        else:
            return []

        normalized_rows: List[Dict[str, Any]] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            strike = self._safe_float(row.get('strike'))
            if strike is None:
                continue
            bid = self._safe_float(row.get('bid'))
            ask = self._safe_float(row.get('ask'))
            last_price = self._safe_float(row.get('lastPrice', row.get('last_price')))
            mark_price = self._safe_float(row.get('markPrice', row.get('mark_price')))
            mid_price = self._compute_mid_price(bid, ask)
            market_price = self._pick_market_price(mark_price, mid_price, last_price)
            normalized_rows.append(
                {
                    'strike': strike,
                    'bid': bid,
                    'ask': ask,
                    'mid_price': mid_price,
                    'mark_price': mark_price,
                    'last_price': last_price,
                    'market_price': market_price,
                    'volume': self._safe_int(row.get('volume')),
                    'open_interest': self._safe_int(row.get('openInterest', row.get('open_interest'))),
                    'implied_volatility': self._safe_float(row.get('impliedVolatility', row.get('implied_volatility'))),
                    'impliedVolatility': self._safe_float(row.get('impliedVolatility', row.get('implied_volatility'))),
                    'implied_volatility_percent': self._safe_float(row.get('implied_volatility_percent')),
                    'implied_volatility_decimal': self._safe_float(row.get('implied_volatility_decimal')),
                    'delta': self._safe_float(row.get('delta')),
                    'gamma': self._safe_float(row.get('gamma')),
                    'theta': self._safe_float(row.get('theta')),
                    'vega': self._safe_float(row.get('vega')),
                    'rho': self._safe_float(row.get('rho')),
                    'pvDividend': self._safe_float(row.get('pvDividend', row.get('pv_dividend'))),
                    'pv_dividend': self._safe_float(row.get('pvDividend', row.get('pv_dividend'))),
                    'greeks_source': row.get('greeks_source'),
                    'greeks_source_raw': row.get('greeks_source_raw') or row.get('greeks_source'),
                    'greeks_source_effective': row.get('greeks_source_effective') or row.get('greeks_source'),
                    'raw_greeks_missing_fields': list(row.get('raw_greeks_missing_fields') or []),
                    'greeks_missing_fields': list(row.get('greeks_missing_fields') or []),
                    'greeks_were_calculated': bool(row.get('greeks_were_calculated', False)),
                    'data_quality': row.get('data_quality'),
                    'market_data_type': self._safe_int(row.get('market_data_type')),
                    'outside_rth': row.get('outside_rth'),
                    'warnings': row.get('warnings') or [],
                }
            )

        normalized_rows.sort(key=lambda item: item['strike'])
        return normalized_rows

    def _build_side_coverage(self, rows: List[Dict[str, Any]], current_price: float, nearby_count: int) -> Dict[str, Any]:
        if not rows:
            return {
                'total_contracts': 0,
                'bid_ask_coverage_pct': 0.0,
                'mark_price_coverage_pct': 0.0,
                'market_price_coverage_pct': 0.0,
                'open_interest_missing_rate_pct': 100.0,
                'open_interest_positive_rate_pct': 0.0,
                'volume_missing_rate_pct': 100.0,
                'volume_positive_rate_pct': 0.0,
                'atm_nearby_contracts': [],
                'atm_priced_count': 0,
                'atm_executable_count': 0,
            }

        total = len(rows)
        bid_ask_count = sum(1 for row in rows if (row.get('bid') or 0) > 0 and (row.get('ask') or 0) > 0)
        mark_count = sum(1 for row in rows if (row.get('mark_price') or 0) > 0)
        market_count = sum(1 for row in rows if (row.get('market_price') or 0) > 0)
        oi_missing = sum(1 for row in rows if row.get('open_interest') is None)
        oi_positive = sum(1 for row in rows if (row.get('open_interest') or 0) > 0)
        volume_missing = sum(1 for row in rows if row.get('volume') is None)
        volume_positive = sum(1 for row in rows if (row.get('volume') or 0) > 0)

        nearby_rows = sorted(rows, key=lambda row: abs(row['strike'] - current_price))[:max(1, nearby_count)]
        atm_contracts = []
        atm_priced_count = 0
        atm_executable_count = 0
        for row in nearby_rows:
            is_priced = (row.get('market_price') or 0) > 0
            is_executable = ((row.get('bid') or 0) > 0) or ((row.get('ask') or 0) > 0) or ((row.get('mark_price') or 0) > 0)
            if is_priced:
                atm_priced_count += 1
            if is_executable:
                atm_executable_count += 1
            atm_contracts.append(
                {
                    'strike': row['strike'],
                    'bid': self._round_or_none(row.get('bid')),
                    'ask': self._round_or_none(row.get('ask')),
                    'mark_price': self._round_or_none(row.get('mark_price')),
                    'market_price': self._round_or_none(row.get('market_price')),
                    'open_interest': row.get('open_interest'),
                    'volume': row.get('volume'),
                    'is_priced': is_priced,
                    'is_executable': is_executable,
                }
            )

        return {
            'total_contracts': total,
            'bid_ask_coverage_pct': round((bid_ask_count / total) * 100.0, 2),
            'mark_price_coverage_pct': round((mark_count / total) * 100.0, 2),
            'market_price_coverage_pct': round((market_count / total) * 100.0, 2),
            'open_interest_missing_rate_pct': round((oi_missing / total) * 100.0, 2),
            'open_interest_positive_rate_pct': round((oi_positive / total) * 100.0, 2),
            'volume_missing_rate_pct': round((volume_missing / total) * 100.0, 2),
            'volume_positive_rate_pct': round((volume_positive / total) * 100.0, 2),
            'atm_nearby_contracts': atm_contracts,
            'atm_priced_count': atm_priced_count,
            'atm_executable_count': atm_executable_count,
        }

    def _build_single_leg_payoff(
        self,
        strategy_key: str,
        option_type: str,
        side_rows: List[Dict[str, Any]],
        current_price: float,
        module22_results: Dict[str, Any],
    ) -> Dict[str, Any]:
        preferred_strike = self._resolve_best_strike(module22_results, strategy_key)
        selection_source = 'module22_best_strike' if preferred_strike is not None else 'atm_fallback'
        contract = self._find_contract(side_rows, preferred_strike, current_price=current_price)
        if not contract:
            return {
                'strategy_name': self.STRATEGY_LABELS[strategy_key],
                'status': 'unavailable',
                'reason': 'No priced contract is available',
            }

        premium_per_share, quote_source = self._resolve_entry_quote(contract, side='buy')
        if premium_per_share is None or premium_per_share <= 0:
            return {
                'strategy_name': self.STRATEGY_LABELS[strategy_key],
                'status': 'unavailable',
                'reason': 'No executable debit quote is available',
            }

        strike = float(contract['strike'])
        max_loss = premium_per_share * 100.0
        if option_type == 'call':
            max_profit: float | str = 'Unlimited'
            breakeven = strike + premium_per_share
        else:
            max_profit = max(0.0, (strike - premium_per_share) * 100.0)
            breakeven = strike - premium_per_share

        return {
            'strategy_name': self.STRATEGY_LABELS[strategy_key],
            'status': 'priced',
            'quote_source': quote_source,
            'premium_basis': quote_source,
            'selection_source': selection_source,
            'strike': strike,
            'expiration': contract.get('expiration'),
            'bid': self._round_or_none(contract.get('bid')),
            'ask': self._round_or_none(contract.get('ask')),
            'mark_price': self._round_or_none(contract.get('mark_price')),
            'last_price': self._round_or_none(contract.get('last_price')),
            'open_interest': contract.get('open_interest'),
            'volume': contract.get('volume'),
            'premium_per_share': round(premium_per_share, 4),
            'premium_per_contract': round(max_loss, 2),
            'credit_or_debit': 'debit',
            'max_profit': max_profit if isinstance(max_profit, str) else round(max_profit, 2),
            'max_loss': round(max_loss, 2),
            'breakeven': round(breakeven, 4),
        }

    def _build_vertical_spread_payoff(
        self,
        strategy_key: str,
        spreads: List[Any],
        target_short_strike: Optional[float],
    ) -> Dict[str, Any]:
        selected = self._select_spread(spreads, target_short_strike=target_short_strike)
        if selected is None:
            return {
                'strategy_name': self.STRATEGY_LABELS[strategy_key],
                'status': 'unavailable',
                'reason': 'No quote-based spread candidate is available',
            }

        short_leg = next((leg for leg in selected.legs if getattr(leg, 'action', '').lower() == 'sell'), None)
        long_leg = next((leg for leg in selected.legs if getattr(leg, 'action', '').lower() == 'buy'), None)
        if short_leg is None or long_leg is None:
            return {
                'strategy_name': self.STRATEGY_LABELS[strategy_key],
                'status': 'unavailable',
                'reason': 'Spread legs could not be resolved',
            }

        selected_by = 'module32_top_spread'
        if target_short_strike is not None and float(short_leg.strike) == float(target_short_strike):
            selected_by = 'matched_module22_short_strike'

        return {
            'strategy_name': self.STRATEGY_LABELS[strategy_key],
            'status': 'priced',
            'selection_source': selected_by,
            'short_strike': round(float(short_leg.strike), 4),
            'long_strike': round(float(long_leg.strike), 4),
            'short_leg_premium': round(float(short_leg.premium), 4),
            'long_leg_premium': round(float(long_leg.premium), 4),
            'net_premium': round(float(selected.net_premium), 2),
            'credit_or_debit': 'credit' if float(selected.net_premium) >= 0 else 'debit',
            'max_profit': round(float(selected.max_profit), 2) if math.isfinite(float(selected.max_profit)) else 'Unlimited',
            'max_loss': round(float(selected.max_loss), 2) if math.isfinite(float(selected.max_loss)) else 'Unlimited',
            'breakeven': round(float(selected.breakevens[0]), 4) if getattr(selected, 'breakevens', None) else None,
            'width': round(abs(float(short_leg.strike) - float(long_leg.strike)), 4),
        }

    def _resolve_best_strike(self, module22_results: Dict[str, Any], strategy_key: str) -> Optional[float]:
        strategy_data = module22_results.get(strategy_key)
        if not isinstance(strategy_data, dict):
            return None
        top_recommendations = strategy_data.get('top_recommendations') or []
        if top_recommendations:
            strike = top_recommendations[0].get('strike')
            if strike is not None:
                return float(strike)
        strike = strategy_data.get('best_strike')
        return float(strike) if strike not in (None, '') else None

    def _find_contract(
        self,
        rows: List[Dict[str, Any]],
        preferred_strike: Optional[float],
        current_price: float,
    ) -> Optional[Dict[str, Any]]:
        if not rows:
            return None
        if preferred_strike is not None:
            priced_matches = [
                row for row in rows
                if float(row['strike']) == float(preferred_strike) and (row.get('market_price') or 0) > 0
            ]
            if priced_matches:
                return priced_matches[0]
            all_matches = [row for row in rows if float(row['strike']) == float(preferred_strike)]
            if all_matches:
                return all_matches[0]
        return min(rows, key=lambda row: abs(float(row['strike']) - float(current_price)))

    def _select_spread(self, spreads: List[Any], target_short_strike: Optional[float]) -> Optional[Any]:
        if not spreads:
            return None
        if target_short_strike is None:
            return spreads[0]
        return min(
            spreads,
            key=lambda spread: abs(
                self._extract_short_strike(spread) - float(target_short_strike)
            ),
        )

    def _extract_short_strike(self, spread: Any) -> float:
        for leg in getattr(spread, 'legs', []):
            if getattr(leg, 'action', '').lower() == 'sell':
                return float(leg.strike)
        return 0.0

    def _resolve_entry_quote(self, row: Dict[str, Any], side: str) -> tuple[Optional[float], str]:
        if side == 'buy':
            candidates = (
                ('ask', row.get('ask')),
                ('mark', row.get('mark_price')),
                ('mid', row.get('mid_price')),
                ('last', row.get('last_price')),
                ('bid', row.get('bid')),
            )
        else:
            candidates = (
                ('bid', row.get('bid')),
                ('mark', row.get('mark_price')),
                ('mid', row.get('mid_price')),
                ('last', row.get('last_price')),
                ('ask', row.get('ask')),
            )

        for source, value in candidates:
            numeric_value = self._safe_float(value)
            if numeric_value is not None and numeric_value > 0:
                return numeric_value, source
        return None, 'unavailable'

    @staticmethod
    def _compute_mid_price(bid: Optional[float], ask: Optional[float]) -> Optional[float]:
        if bid is None or ask is None:
            return None
        if bid > 0 and ask > 0:
            return (bid + ask) / 2.0
        return None

    @staticmethod
    def _pick_market_price(
        mark_price: Optional[float],
        mid_price: Optional[float],
        last_price: Optional[float],
    ) -> Optional[float]:
        for value in (mark_price, mid_price, last_price):
            if value is not None and value > 0:
                return value
        return None

    def _extract_ibkr_market_data_context(
        self,
        option_chain: Dict[str, Any],
        normalized: Dict[str, List[Dict[str, Any]]],
    ) -> Dict[str, Any]:
        chain_quality = option_chain.get('option_chain_quality') or option_chain.get('ibkr_market_data_quality') or {}
        rows = list(normalized.get('calls') or []) + list(normalized.get('puts') or [])
        total = len(rows)

        market_data_type = self._safe_int(
            chain_quality.get('market_data_type')
            or option_chain.get('market_data_type')
            or next((row.get('market_data_type') for row in rows if row.get('market_data_type') is not None), None)
        )

        bad_quotes = 0
        wide_spreads = 0
        mark_only = 0
        two_sided = 0
        model_greeks_count = 0
        model_iv_count = 0
        warnings: List[str] = []
        for row in rows:
            row_quality = str(row.get('data_quality') or '').lower()
            row_warnings = row.get('warnings') or []
            if isinstance(row_warnings, list):
                warnings.extend(str(item) for item in row_warnings if item)

            bid = row.get('bid') or 0.0
            ask = row.get('ask') or 0.0
            mark_price = row.get('mark_price') or 0.0
            mid = self._compute_mid_price(row.get('bid'), row.get('ask'))
            if bid > 0 and ask > 0:
                two_sided += 1
                spread_pct = ((ask - bid) / mid * 100.0) if mid and mid > 0 else None
                if spread_pct is not None and spread_pct > 20.0:
                    wide_spreads += 1
            elif mark_price > 0:
                mark_only += 1

            if row_quality in {'delayed', 'frozen', 'low_liquidity', 'bad_quote', 'invalid'}:
                bad_quotes += 1
            elif bid > 0 and ask > 0 and ask < bid:
                bad_quotes += 1

            if all(row.get(field_name) is not None for field_name in ('delta', 'gamma', 'theta', 'vega')):
                model_greeks_count += 1
            if (
                row.get('implied_volatility_decimal') is not None or
                row.get('implied_volatility_percent') is not None or
                row.get('implied_volatility') is not None or
                row.get('impliedVolatility') is not None
            ):
                model_iv_count += 1

        if chain_quality.get('warnings'):
            warnings.extend(str(item) for item in chain_quality.get('warnings') or [] if item)
        chain_model_greeks_count = self._safe_int(chain_quality.get('model_greeks_count'))
        chain_model_iv_count = self._safe_int(chain_quality.get('model_iv_count'))
        if chain_model_greeks_count is not None:
            model_greeks_count = chain_model_greeks_count
        if chain_model_iv_count is not None:
            model_iv_count = chain_model_iv_count

        return {
            'source': option_chain.get('data_source'),
            'market_data_type': market_data_type,
            'is_delayed': market_data_type in (3, 4) or bool(chain_quality.get('is_delayed')),
            'is_frozen': market_data_type in (2, 4) or bool(chain_quality.get('is_frozen')),
            'total_contracts': total,
            'two_sided_quote_count': two_sided,
            'mark_only_count': mark_only,
            'bad_quote_count': bad_quotes,
            'wide_spread_count': wide_spreads,
            'mark_only_rate_pct': round((mark_only / total) * 100.0, 2) if total else 0.0,
            'bad_quote_rate_pct': round((bad_quotes / total) * 100.0, 2) if total else 0.0,
            'wide_spread_rate_pct': round((wide_spreads / total) * 100.0, 2) if total else 0.0,
            'model_greeks_count': model_greeks_count,
            'model_greeks_rate_pct': round((model_greeks_count / total) * 100.0, 2) if total else 0.0,
            'model_iv_count': model_iv_count,
            'model_iv_rate_pct': round((model_iv_count / total) * 100.0, 2) if total else 0.0,
            'wait_seconds': chain_quality.get('wait_seconds'),
            'warnings': warnings[:8],
        }

    @staticmethod
    def _safe_float(value: Any) -> Optional[float]:
        try:
            if value is None or pd.isna(value):
                return None
            numeric_value = float(value)
            if math.isnan(numeric_value) or math.isinf(numeric_value):
                return None
            return numeric_value
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _safe_int(value: Any) -> Optional[int]:
        numeric_value = OptionPipelineDiagnostics._safe_float(value)
        if numeric_value is None:
            return None
        return int(numeric_value)

    @staticmethod
    def _round_or_none(value: Optional[float], digits: int = 4) -> Optional[float]:
        if value is None:
            return None
        return round(float(value), digits)

    @staticmethod
    def _avg(*values: Optional[float]) -> float:
        valid_values = [float(value) for value in values if value is not None]
        if not valid_values:
            return 0.0
        return sum(valid_values) / len(valid_values)
