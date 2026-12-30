#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Module 30: unusual options activity analysis."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

import pandas as pd

from calculation_layer.ibkr_quote_quality import (
    INFERRED_OPEN_INTEREST_AS_OF_SOURCE,
    SAVED_OPEN_INTEREST_AS_OF_SOURCE,
    is_verified_saved_open_interest,
)
from utils.option_contract_terms import resolve_contract_multiplier

logger = logging.getLogger(__name__)


@dataclass
class UnusualActivitySignal:
    strike: float
    option_type: str
    signal_type: str
    strength: float
    description: str
    metrics: Dict[str, Any]
    contract_identity_key: Optional[str] = None
    contract_identity: Optional[Dict[str, Any]] = None
    open_interest_as_of: Optional[str] = None
    open_interest_as_of_source: Optional[str] = None
    open_interest_observed_at: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            'strike': float(self.strike),
            'option_type': self.option_type,
            'signal_type': self.signal_type,
            'strength': float(self.strength),
            'description': self.description,
            'metrics': {},
            'contract_identity_key': self.contract_identity_key,
            'contract_identity': self.contract_identity,
            'open_interest_as_of': self.open_interest_as_of,
            'open_interest_as_of_source': self.open_interest_as_of_source,
            'open_interest_observed_at': self.open_interest_observed_at,
        }
        for key, value in self.metrics.items():
            if isinstance(value, (int, float)):
                payload['metrics'][key] = None if pd.isna(value) else float(value)
            else:
                payload['metrics'][key] = value
        return payload


class UnusualActivityAnalyzer:
    """Detect unusual options activity and infer likely opening/closing behavior."""

    MIN_VOLUME = 10
    MIN_PREMIUM = 20_000
    HIGH_VOL_OI_RATIO = 1.5
    OI_SURGE_RATIO = 0.3
    OI_SURGE_MIN_CHANGE = 50
    OPENING_BUILD_RATIO = 0.8
    CLOSING_FLOW_RATIO = -0.2

    def __init__(self) -> None:
        logger.info("* Unusual activity analyzer initialized")

    def analyze_chain(
        self,
        calls_df: pd.DataFrame,
        puts_df: pd.DataFrame,
        historical_data: Optional[Dict[str, Any]] = None,
        *,
        ticker: Optional[str] = None,
        oi_history_root: Optional[str] = None,
    ) -> Dict[str, List[UnusualActivitySignal]]:
        logger.info("Analyzing unusual options activity...")

        if historical_data is None and ticker and oi_history_root:
            historical_data = self.load_saved_oi_history(
                ticker=ticker,
                oi_history_root=oi_history_root,
                calls_df=calls_df,
                puts_df=puts_df,
            )

        oi_provenance_status = self._chain_oi_provenance_status(calls_df, puts_df)
        oi_signals_allowed = oi_provenance_status == 'verified_saved_history'
        call_signals = self._analyze_options(
            calls_df,
            'call',
            allow_oi_derived_signals=oi_signals_allowed,
        )
        put_signals = self._analyze_options(
            puts_df,
            'put',
            allow_oi_derived_signals=oi_signals_allowed,
        )

        oi_change_status = 'no_oi_history'
        oi_change_reason = 'no_oi_history'
        oi_change_source = None
        if historical_data and (
            self._history_uses_inferred_as_of(historical_data)
            or self._frame_uses_inferred_as_of(calls_df)
            or self._frame_uses_inferred_as_of(puts_df)
        ):
            # An inferred previous-session OI date is allowed for liquidity
            # judgement only. It cannot establish a day-over-day change.
            oi_change_source = 'inferred_previous_trading_day_close'
            oi_change_reason = 'no_oi_history'
        elif historical_data and self._has_saved_oi_comparison_history(
            calls_df, puts_df, historical_data, default_ticker=ticker
        ):
            oi_signals = self._analyze_oi_change(calls_df, puts_df, historical_data, default_ticker=ticker)
            call_signals.extend(oi_signals.get('call', []))
            put_signals.extend(oi_signals.get('put', []))
            oi_change_status = 'available'
            oi_change_reason = None
            oi_change_source = 'saved_local_oi_history'

        call_signals.sort(key=lambda item: item.strength, reverse=True)
        put_signals.sort(key=lambda item: item.strength, reverse=True)

        logger.info(
            "  detected %s unusual signals (calls=%s, puts=%s)",
            len(call_signals) + len(put_signals),
            len(call_signals),
            len(put_signals),
        )
        return {
            'calls': call_signals,
            'puts': put_signals,
            'oi_change_status': oi_change_status,
            'oi_change_reason': oi_change_reason,
            'oi_change_source': oi_change_source,
            'oi_provenance_status': oi_provenance_status,
            'oi_signal_bonus_allowed': oi_signals_allowed,
        }

    @classmethod
    def _chain_oi_provenance_status(
        cls,
        calls: pd.DataFrame,
        puts: pd.DataFrame,
    ) -> str:
        """Classify current-chain OI provenance without inferring trust."""
        rows = []
        for frame in (calls, puts):
            if frame is None or frame.empty:
                continue
            rows.extend(frame.to_dict('records'))
        oi_rows = []
        for row in rows:
            oi = row.get('openInterest')
            if oi is None:
                oi = row.get('open_interest')
            if cls._safe_float(oi) is not None:
                oi_rows.append(row)
        if not oi_rows:
            return 'unavailable'
        if any(
            row.get('open_interest_as_of_source') == INFERRED_OPEN_INTEREST_AS_OF_SOURCE
            for row in oi_rows
        ):
            return 'inferred'
        if any(cls._contract_identity_key(row) is None for row in oi_rows):
            return 'unverified'
        if all(is_verified_saved_open_interest(row) for row in oi_rows):
            return 'verified_saved_history'
        return 'unverified'

    @staticmethod
    def _has_saved_oi_comparison_history(
        calls: pd.DataFrame,
        puts: pd.DataFrame,
        history: Dict[str, Any],
        *,
        default_ticker: Optional[str] = None,
    ) -> bool:
        current_rows = []
        for side_right, frame in (('C', calls), ('P', puts)):
            if frame is None or frame.empty:
                continue
            for row in frame.to_dict('records'):
                oi = row.get('openInterest', row.get('open_interest'))
                has_key = (
                    UnusualActivityAnalyzer._contract_identity_key(row) is not None
                    or UnusualActivityAnalyzer._standard_terms_key(
                        row, default_ticker=default_ticker, default_right=side_right
                    ) is not None
                )
                if (
                    UnusualActivityAnalyzer._safe_float(oi) is not None
                    and is_verified_saved_open_interest(row)
                    and has_key
                ):
                    current_rows.append((side_right, row))

        previous_rows = [
            ('C' if side == 'calls' else 'P', row)
            for side in ('calls', 'puts')
            for row in history.get(side) or []
            if isinstance(row, dict)
            and UnusualActivityAnalyzer._safe_float(
                row.get('openInterest', row.get('open_interest'))
            ) is not None
            and is_verified_saved_open_interest(row)
            and (
                UnusualActivityAnalyzer._contract_identity_key(row) is not None
                or UnusualActivityAnalyzer._standard_terms_key(
                    row, default_ticker=default_ticker, default_right=('C' if side == 'calls' else 'P')
                ) is not None
            )
        ]
        if not current_rows or not previous_rows:
            return False

        current_keys = {
            UnusualActivityAnalyzer._contract_identity_key(row) for _, row in current_rows
        } - {None}
        previous_keys = {
            UnusualActivityAnalyzer._contract_identity_key(row) for _, row in previous_rows
        } - {None}
        matched = bool(current_keys.intersection(previous_keys))
        if not matched:
            # R2-H01: Safe fallback on verified standard contract terms ONLY when at least one side lacks
            # explicit broker identity (conId / localSymbol). Never merge two distinct conIds at same strike!
            current_std_pairs = []
            for sr, row in current_rows:
                sk = UnusualActivityAnalyzer._standard_terms_key(
                    row, default_ticker=default_ticker, default_right=sr
                )
                if sk is not None:
                    current_std_pairs.append((sk, UnusualActivityAnalyzer._has_explicit_broker_id(row)))
            previous_std_pairs = []
            for sr, row in previous_rows:
                sk = UnusualActivityAnalyzer._standard_terms_key(
                    row, default_ticker=default_ticker, default_right=sr
                )
                if sk is not None:
                    previous_std_pairs.append((sk, UnusualActivityAnalyzer._has_explicit_broker_id(row)))
            for cur_sk, cur_has_id in current_std_pairs:
                for prev_sk, prev_has_id in previous_std_pairs:
                    if cur_sk == prev_sk and not (cur_has_id and prev_has_id):
                        matched = True
                        break
                if matched:
                    break
        if not matched:
            return False

        source = 'saved_local_oi_history'
        current_dates = {
            str(row.get('open_interest_as_of') or row.get('openInterestAsOf') or '')[:10]
            for _, row in current_rows
            if row.get('open_interest_as_of') or row.get('openInterestAsOf')
        }
        previous_dates = {
            str(row.get('open_interest_as_of') or row.get('openInterestAsOf') or '')[:10]
            for _, row in previous_rows
            if row.get('open_interest_as_of') or row.get('openInterestAsOf')
        }
        return (
            all(row.get('open_interest_as_of_source') == source for _, row in current_rows)
            and all(row.get('open_interest_as_of_source') == source for _, row in previous_rows)
            and len(current_dates) == 1
            and len(previous_dates) == 1
            and next(iter(current_dates)) > next(iter(previous_dates))
        )

    @staticmethod
    def _history_uses_inferred_as_of(history: Dict[str, Any]) -> bool:
        inferred = 'inferred_previous_trading_day_close'
        if history.get('open_interest_as_of_source') == inferred:
            return True
        if history.get('oi_as_of_source') == inferred:
            return True
        for side in ('calls', 'puts'):
            for row in history.get(side) or []:
                if isinstance(row, dict) and (
                    row.get('open_interest_as_of_source') == inferred
                    or row.get('oi_as_of_source') == inferred
                ):
                    return True
        return False

    @staticmethod
    def _frame_uses_inferred_as_of(frame: pd.DataFrame) -> bool:
        if frame is None or frame.empty:
            return False
        source_columns = ('open_interest_as_of_source', 'oi_as_of_source')
        inferred = 'inferred_previous_trading_day_close'
        return any(
            column in frame.columns and frame[column].eq(inferred).any()
            for column in source_columns
        )

    def _analyze_options(
        self,
        df: pd.DataFrame,
        option_type: str,
        *,
        allow_oi_derived_signals: bool = False,
    ) -> List[UnusualActivitySignal]:
        signals: List[UnusualActivitySignal] = []
        if df is None or df.empty:
            return signals

        required_cols = {'strike', 'volume', 'lastPrice'}
        if not required_cols.issubset(df.columns):
            return signals

        for _, row in df.iterrows():
            strike = self._safe_float(row.get('strike'))
            vol = self._safe_float(row.get('volume'))
            oi_value = row.get('openInterest')
            if oi_value is None:
                oi_value = row.get('open_interest')
            oi = self._safe_float(oi_value)
            price = self._safe_float(row.get('lastPrice'))
            if strike is None or vol is None or price is None or vol < self.MIN_VOLUME:
                continue

            # An OI value with inferred, missing, or unverified provenance
            # cannot support any OI-derived activity signal. Allow pure
            # volume x price smart_money detection to run regardless, while
            # strictly withholding unverified OI from OI ratios and signals.
            row_oi_verified = is_verified_saved_open_interest(row)
            contract_identity_key = self._contract_identity_key(row.to_dict())
            effective_oi = oi if row_oi_verified else None

            if allow_oi_derived_signals and row_oi_verified and contract_identity_key is not None and oi is not None and oi > 0:
                ratio = vol / oi
                if ratio >= self.HIGH_VOL_OI_RATIO and vol > 50:
                    strength = min(100.0, 35.0 + ratio * 15.0)
                    signals.append(
                        UnusualActivitySignal(
                            strike=strike,
                            option_type=option_type,
                            signal_type='high_vol_oi',
                            strength=strength,
                            description=f'Volume/OI spike: Vol/OI = {ratio:.1f}x (Vol {vol:.0f}, OI {oi:.0f})',
                            metrics={
                                'volume': vol,
                                'open_interest': oi,
                                'ratio': ratio,
                                **self._oi_provenance_metrics(row.to_dict(), {}),
                            },
                            **self._signal_identity_fields(row.to_dict()),
                        )
                    )
            elif allow_oi_derived_signals and row_oi_verified and contract_identity_key is not None and oi == 0 and vol > 50:
                signals.append(
                    UnusualActivitySignal(
                        strike=strike,
                        option_type=option_type,
                        signal_type='high_vol_oi',
                        strength=90.0,
                        description=f'Possible new line: volume {vol:.0f} against zero reported OI',
                        metrics={
                            'volume': vol,
                            'open_interest': 0.0,
                            'ratio': None,
                            **self._oi_provenance_metrics(row.to_dict(), {}),
                        },
                        **self._signal_identity_fields(row.to_dict()),
                    )
                )

            multiplier, multiplier_status = resolve_contract_multiplier(row.to_dict())
            total_premium = price * vol * multiplier if multiplier is not None else None
            if total_premium is not None and total_premium >= self.MIN_PREMIUM:
                strength = min(100.0, 50.0 + total_premium / self.MIN_PREMIUM * 20.0)
                signals.append(
                    UnusualActivitySignal(
                        strike=strike,
                        option_type=option_type,
                        signal_type='smart_money',
                        strength=strength,
                        description=f'Large premium flow: ${total_premium/1000:.0f}k premium traded',
                        metrics={
                            'premium': total_premium,
                            'volume': vol,
                            'price': price,
                            'open_interest': effective_oi,
                            'contract_multiplier': multiplier,
                            'multiplier_status': multiplier_status,
                            **self._oi_provenance_metrics(row.to_dict(), {}),
                        },
                        **self._signal_identity_fields(row.to_dict()),
                    )
                )

        return signals

    def _analyze_oi_change(
        self,
        current_calls: pd.DataFrame,
        current_puts: pd.DataFrame,
        history: Dict[str, Any],
        *,
        default_ticker: Optional[str] = None,
    ) -> Dict[str, List[UnusualActivitySignal]]:
        previous_calls = self._build_history_lookup(
            history.get('calls'), default_ticker=default_ticker, default_right='C'
        )
        previous_puts = self._build_history_lookup(
            history.get('puts'), default_ticker=default_ticker, default_right='P'
        )
        return {
            'call': self._analyze_oi_change_side(
                current_calls, 'call', previous_calls, default_ticker=default_ticker
            ),
            'put': self._analyze_oi_change_side(
                current_puts, 'put', previous_puts, default_ticker=default_ticker
            ),
        }

    def _analyze_oi_change_side(
        self,
        current_df: pd.DataFrame,
        option_type: str,
        previous_lookup: Dict[str, Dict[str, Any]],
        *,
        default_ticker: Optional[str] = None,
    ) -> List[UnusualActivitySignal]:
        signals: List[UnusualActivitySignal] = []
        if current_df is None or current_df.empty or not previous_lookup:
            return signals
        default_right = 'C' if option_type == 'call' else 'P'

        for _, row in current_df.iterrows():
            strike = self._safe_float(row.get('strike'))
            current_oi = self._safe_float(row.get('openInterest'))
            current_vol = self._safe_float(row.get('volume'))
            if strike is None or current_oi is None:
                continue
            row_dict = row.to_dict()
            contract_identity_key = self._contract_identity_key(row_dict)
            previous = previous_lookup.get(contract_identity_key) if contract_identity_key else None
            if not previous:
                std_key = self._standard_terms_key(
                    row_dict, default_ticker=default_ticker, default_right=default_right
                )
                cand_prev = previous_lookup.get(std_key) if std_key else None
                if cand_prev and not (
                    self._has_explicit_broker_id(row_dict) and cand_prev.get('has_broker_id')
                ):
                    previous = cand_prev
            if not previous:
                continue

            prev_oi = previous.get('open_interest')
            if prev_oi is None:
                continue
            oi_change = current_oi - prev_oi
            if prev_oi > 0:
                oi_change_ratio = oi_change / prev_oi
            elif current_oi > 0:
                oi_change_ratio = 1.0
            else:
                oi_change_ratio = 0.0

            current_vol = current_vol or 0.0
            change_vs_vol = oi_change / current_vol if current_vol > 0 else 0.0

            if oi_change >= self.OI_SURGE_MIN_CHANGE and oi_change_ratio >= self.OI_SURGE_RATIO:
                strength = min(100.0, 55.0 + oi_change_ratio * 45.0)
                signal_type = 'oi_surge'
                description = (
                    f'OI surged by {oi_change:.0f} ({oi_change_ratio:.0%}) versus prior snapshot'
                )
                if current_vol > 0 and change_vs_vol >= self.OPENING_BUILD_RATIO:
                    signal_type = 'opening_build'
                    description = (
                        f'Likely opening build: OI +{oi_change:.0f} ({oi_change_ratio:.0%}), '
                        f'about {change_vs_vol:.0%} of volume became new OI'
                    )
                    strength = min(100.0, strength + 10.0)
                signals.append(
                    UnusualActivitySignal(
                        strike=strike,
                        option_type=option_type,
                        signal_type=signal_type,
                        strength=strength,
                        description=description,
                        metrics={
                            'previous_open_interest': prev_oi,
                            'open_interest': current_oi,
                            'oi_change': oi_change,
                            'oi_change_ratio': oi_change_ratio,
                            'volume': current_vol,
                            'opening_ratio_estimate': change_vs_vol if current_vol > 0 else None,
                            **self._oi_provenance_metrics(row.to_dict(), previous),
                        },
                        **self._signal_identity_fields(row.to_dict()),
                    )
                )
            elif oi_change < 0 and current_vol > 0 and change_vs_vol <= self.CLOSING_FLOW_RATIO:
                strength = min(95.0, 50.0 + abs(change_vs_vol) * 40.0)
                signals.append(
                    UnusualActivitySignal(
                        strike=strike,
                        option_type=option_type,
                        signal_type='closing_flow',
                        strength=strength,
                        description=(
                            f'Likely closing flow: OI {oi_change:.0f} with volume {current_vol:.0f}'
                        ),
                        metrics={
                            'previous_open_interest': prev_oi,
                            'open_interest': current_oi,
                            'oi_change': oi_change,
                            'oi_change_ratio': oi_change_ratio,
                            'volume': current_vol,
                            'opening_ratio_estimate': change_vs_vol,
                            **self._oi_provenance_metrics(row.to_dict(), previous),
                        },
                        **self._signal_identity_fields(row.to_dict()),
                    )
                )

        return signals

    @staticmethod
    def _has_explicit_broker_id(row: Dict[str, Any]) -> bool:
        """Return True when row carries an explicit broker contract identifier (conId or localSymbol)."""
        identity = row.get('contract_identity')
        identity = identity if isinstance(identity, dict) else {}
        for source in (row, identity):
            for name in ('conId', 'con_id', 'localSymbol', 'local_symbol'):
                val = source.get(name)
                if val is not None and str(val).strip():
                    return True
        return False

    @staticmethod
    def _standard_terms_key(
        row: Dict[str, Any],
        *,
        default_ticker: Optional[str] = None,
        default_right: Optional[str] = None,
    ) -> Optional[str]:
        """Fallback contract-terms key for standard (non-adjusted) contracts when conId/localSymbol is absent."""
        identity = row.get('contract_identity')
        identity = identity if isinstance(identity, dict) else {}

        def first(*names: str) -> Any:
            for source in (row, identity):
                for name in names:
                    value = source.get(name)
                    if value is not None and str(value).strip():
                        return value
            return None

        ticker = str(first('ticker', 'symbol') or default_ticker or '').strip().upper()
        expiration = str(first('expiration', 'expiry') or '').strip()[:10]
        raw_right = str(first('right', 'option_type') or default_right or '').strip().upper()
        right = 'C' if raw_right in {'C', 'CALL'} else ('P' if raw_right in {'P', 'PUT'} else '')
        strike = UnusualActivityAnalyzer._safe_float(first('strike'))
        multiplier, multiplier_status = resolve_contract_multiplier(row, identity)
        is_adjusted = first('is_adjusted', 'adjusted')
        if (
            not ticker or not expiration or not right or strike is None
            or multiplier_status != 'valid' or is_adjusted is not False
        ):
            return None
        return f'std::{ticker}::{expiration}::{right}::{strike:.4f}::{multiplier}'

    @staticmethod
    def _build_history_lookup(
        rows: Optional[List[Dict[str, Any]]],
        *,
        default_ticker: Optional[str] = None,
        default_right: Optional[str] = None,
    ) -> Dict[str, Dict[str, Any]]:
        lookup: Dict[str, Dict[str, Any]] = {}
        for row in rows or []:
            identity_key = UnusualActivityAnalyzer._contract_identity_key(row)
            std_key = UnusualActivityAnalyzer._standard_terms_key(
                row, default_ticker=default_ticker, default_right=default_right
            )
            if identity_key is None and std_key is None:
                continue
            oi = row.get('openInterest', row.get('open_interest'))
            volume = row.get('volume')
            record = {
                'open_interest': UnusualActivityAnalyzer._safe_float(oi),
                'volume': UnusualActivityAnalyzer._safe_float(volume),
                'has_broker_id': UnusualActivityAnalyzer._has_explicit_broker_id(row),
                **UnusualActivityAnalyzer._oi_provenance_metrics(row, {}),
            }
            if identity_key is not None:
                lookup[identity_key] = record
            if std_key is not None and std_key not in lookup:
                lookup[std_key] = record
        return lookup

    @staticmethod
    def _contract_identity_key(row: Dict[str, Any]) -> Optional[str]:
        identity = row.get('contract_identity')
        identity = identity if isinstance(identity, dict) else {}

        def first(*names: str) -> Any:
            for source in (row, identity):
                for name in names:
                    value = source.get(name)
                    if value is not None and str(value).strip():
                        return value
            return None

        ticker = str(first('ticker', 'symbol') or '').strip().upper()
        expiration = str(first('expiration', 'expiry') or '').strip()
        right = str(first('right', 'option_type') or '').strip().upper()
        strike = UnusualActivityAnalyzer._safe_float(first('strike'))
        trading_class = first('tradingClass', 'trading_class')
        currency = first('currency')
        multiplier, multiplier_status = resolve_contract_multiplier(row, identity)
        is_adjusted = first('is_adjusted', 'adjusted')
        deliverable = first('deliverable', 'deliverables', 'underlying_deliverable')
        shares = first('underlying_shares_per_contract')
        if (
            not ticker or not expiration or right not in {'C', 'P', 'CALL', 'PUT'}
            or strike is None or not trading_class or not currency
            or multiplier_status != 'valid' or not isinstance(is_adjusted, bool)
            or (is_adjusted is True and deliverable is None and shares is None)
        ):
            return None
        con_id = first('conId', 'con_id')
        local_symbol = first('localSymbol', 'local_symbol')
        terms = '::'.join(map(str, (
            ticker, expiration, right, f'{strike:.8f}', trading_class, currency,
            multiplier, is_adjusted, deliverable if deliverable is not None else shares or 'unknown',
        )))
        if con_id is not None:
            return f'conId::{con_id}::{terms}'
        if local_symbol is not None:
            return f'localSymbol::{local_symbol}::{terms}'
        return 'terms::' + terms

    @staticmethod
    def _signal_identity_fields(row: Dict[str, Any]) -> Dict[str, Any]:
        identity = row.get('contract_identity')
        identity = identity if isinstance(identity, dict) else {}
        return {
            'contract_identity_key': UnusualActivityAnalyzer._contract_identity_key(row),
            'contract_identity': identity or None,
            'open_interest_as_of': row.get('open_interest_as_of') or row.get('openInterestAsOf'),
            'open_interest_as_of_source': row.get('open_interest_as_of_source'),
            'open_interest_observed_at': row.get('open_interest_observed_at'),
        }

    @staticmethod
    def _oi_provenance_metrics(current: Dict[str, Any], previous: Dict[str, Any]) -> Dict[str, Any]:
        return {
            'current_open_interest_as_of': current.get('open_interest_as_of') or current.get('openInterestAsOf'),
            'current_open_interest_as_of_source': current.get('open_interest_as_of_source'),
            'current_open_interest_observed_at': current.get('open_interest_observed_at'),
            'previous_open_interest_as_of': previous.get('open_interest_as_of'),
            'previous_open_interest_as_of_source': previous.get('open_interest_as_of_source'),
            'previous_open_interest_observed_at': previous.get('open_interest_observed_at'),
            'contract_identity_key': UnusualActivityAnalyzer._contract_identity_key(current),
            'contract_identity': current.get('contract_identity'),
            'contract_multiplier': current.get('contract_multiplier', current.get('multiplier')),
            'multiplier_status': resolve_contract_multiplier(current)[1],
            'quote_source_timestamp': current.get('source_timestamp') or current.get('quote_source_timestamp'),
            'quote_observed_at': current.get('quote_observed_at') or current.get('observed_at'),
            'exchange': current.get('exchange') or current.get('primaryExchange'),
            'bid_exchange': current.get('bid_exchange'),
            'ask_exchange': current.get('ask_exchange'),
            'quote_condition': current.get('quote_condition') or current.get('quote_conditions'),
            'quote_condition_source': current.get('quote_condition_source'),
            'quote_condition_status': current.get('quote_condition_status'),
            'quote_provenance': current.get('quote_provenance'),
        }

    @staticmethod
    def load_saved_oi_history(
        ticker: str,
        oi_history_root: str,
        calls_df: Optional[pd.DataFrame] = None,
        puts_df: Optional[pd.DataFrame] = None,
    ) -> Optional[Dict[str, Any]]:
        """Read previous-session verified OI records from local oi_history.jsonl warehouse (W-04)."""
        try:
            from pathlib import Path
            from scripts.run_rth_option_evidence_session import load_previous_oi_map
        except Exception:
            return None

        # Determine current observation date if present on frames to pick strictly prior date
        current_dates = set()
        for frame in (calls_df, puts_df):
            if frame is None or frame.empty:
                continue
            for col in ('open_interest_as_of', 'openInterestAsOf'):
                if col in frame.columns:
                    for val in frame[col].dropna().tolist():
                        s = str(val).strip()[:10]
                        if s:
                            current_dates.add(s)
        before_date = min(current_dates) if current_dates else None
        oi_map = load_previous_oi_map(
            Path(oi_history_root), ticker, before_date=before_date, include_metadata=True
        )
        if not oi_map:
            return None

        calls_rows: List[Dict[str, Any]] = []
        puts_rows: List[Dict[str, Any]] = []
        for key, oi_val in oi_map.items():
            if isinstance(oi_val, dict):
                opt_type = str(oi_val.get('option_type') or oi_val.get('right') or '').strip().lower()
                exp_val = oi_val.get('expiration')
                strike_val = oi_val.get('strike')
                oi_num = oi_val.get('open_interest')
                vol_num = oi_val.get('volume')
                obs_date = oi_val.get('date')
                con_id_val = oi_val.get('conId') if oi_val.get('conId') is not None else oi_val.get('con_id')
                local_sym_val = oi_val.get('localSymbol') or oi_val.get('local_symbol')
            else:
                exp_val, strike_val, right_char = key
                opt_type = str(right_char or '').strip().lower()
                oi_num = int(oi_val)
                vol_num = None
                obs_date = None
                con_id_val = None
                local_sym_val = None
            if not obs_date:
                continue
            entry = {
                'ticker': str(ticker).strip().upper(),
                'expiration': exp_val,
                'strike': strike_val,
                'right': 'C' if opt_type in {'c', 'call'} else 'P',
                'option_type': 'call' if opt_type in {'c', 'call'} else 'put',
                'openInterest': oi_num,
                'open_interest': oi_num,
                'volume': vol_num,
                'tradingClass': str(ticker).strip().upper(),
                'currency': 'USD',
                'multiplier': 100,
                'is_adjusted': False,
                'open_interest_as_of': obs_date,
                'open_interest_as_of_source': SAVED_OPEN_INTEREST_AS_OF_SOURCE,
            }
            if con_id_val is not None:
                entry['conId'] = con_id_val
            if local_sym_val:
                entry['localSymbol'] = local_sym_val
            if entry['right'] == 'C':
                calls_rows.append(entry)
            else:
                puts_rows.append(entry)
        if not calls_rows and not puts_rows:
            return None
        return {
            'calls': calls_rows,
            'puts': puts_rows,
            'open_interest_as_of_source': SAVED_OPEN_INTEREST_AS_OF_SOURCE,
            'source': 'oi_history_jsonl',
        }

    @staticmethod
    def _safe_float(value: Any) -> Optional[float]:
        try:
            if value is None or value == '':
                return None
            value = float(value)
            if pd.isna(value):
                return None
            return value
        except (TypeError, ValueError):
            return None
