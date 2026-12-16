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

logger = logging.getLogger(__name__)


@dataclass
class UnusualActivitySignal:
    strike: float
    option_type: str
    signal_type: str
    strength: float
    description: str
    metrics: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            'strike': float(self.strike),
            'option_type': self.option_type,
            'signal_type': self.signal_type,
            'strength': float(self.strength),
            'description': self.description,
            'metrics': {},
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
    ) -> Dict[str, List[UnusualActivitySignal]]:
        logger.info("Analyzing unusual options activity...")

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
            calls_df, puts_df, historical_data
        ):
            oi_signals = self._analyze_oi_change(calls_df, puts_df, historical_data)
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
        if all(is_verified_saved_open_interest(row) for row in oi_rows):
            return 'verified_saved_history'
        return 'unverified'

    @staticmethod
    def _has_saved_oi_comparison_history(
        calls: pd.DataFrame,
        puts: pd.DataFrame,
        history: Dict[str, Any],
    ) -> bool:
        current_rows = []
        for frame in (calls, puts):
            if frame is None or frame.empty:
                continue
            for row in frame.to_dict('records'):
                oi = row.get('openInterest', row.get('open_interest'))
                if UnusualActivityAnalyzer._safe_float(oi) is not None:
                    current_rows.append(row)

        previous_rows = [
            row
            for side in ('calls', 'puts')
            for row in history.get(side) or []
            if isinstance(row, dict)
            and UnusualActivityAnalyzer._safe_float(
                row.get('openInterest', row.get('open_interest'))
            ) is not None
        ]
        if not current_rows or not previous_rows:
            return False

        source = 'saved_local_oi_history'
        current_dates = {
            str(row.get('open_interest_as_of') or row.get('openInterestAsOf') or '')[:10]
            for row in current_rows
            if row.get('open_interest_as_of') or row.get('openInterestAsOf')
        }
        previous_dates = {
            str(row.get('open_interest_as_of') or row.get('openInterestAsOf') or '')[:10]
            for row in previous_rows
            if row.get('open_interest_as_of') or row.get('openInterestAsOf')
        }
        return (
            all(row.get('open_interest_as_of_source') == source for row in current_rows)
            and all(row.get('open_interest_as_of_source') == source for row in previous_rows)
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
            # cannot support any contract-level activity signal.  Rows with
            # no OI at all may still expose a volume/premium diagnostic, but
            # they can never produce an OI ratio or OI-zero signal.
            row_oi_verified = is_verified_saved_open_interest(row)
            if oi is not None and not row_oi_verified:
                continue

            if allow_oi_derived_signals and row_oi_verified and oi is not None and oi > 0:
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
                            },
                        )
                    )
            elif allow_oi_derived_signals and row_oi_verified and oi == 0 and vol > 50:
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
                        },
                    )
                )

            total_premium = price * vol * 100.0
            if total_premium >= self.MIN_PREMIUM:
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
                            'open_interest': oi,
                        },
                    )
                )

        return signals

    def _analyze_oi_change(
        self,
        current_calls: pd.DataFrame,
        current_puts: pd.DataFrame,
        history: Dict[str, Any],
    ) -> Dict[str, List[UnusualActivitySignal]]:
        previous_calls = self._build_history_lookup(history.get('calls'))
        previous_puts = self._build_history_lookup(history.get('puts'))
        return {
            'call': self._analyze_oi_change_side(current_calls, 'call', previous_calls),
            'put': self._analyze_oi_change_side(current_puts, 'put', previous_puts),
        }

    def _analyze_oi_change_side(
        self,
        current_df: pd.DataFrame,
        option_type: str,
        previous_lookup: Dict[float, Dict[str, float]],
    ) -> List[UnusualActivitySignal]:
        signals: List[UnusualActivitySignal] = []
        if current_df is None or current_df.empty or not previous_lookup:
            return signals

        for _, row in current_df.iterrows():
            strike = self._safe_float(row.get('strike'))
            current_oi = self._safe_float(row.get('openInterest'))
            current_vol = self._safe_float(row.get('volume'))
            if strike is None or current_oi is None:
                continue
            previous = previous_lookup.get(strike)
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
                        },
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
                        },
                    )
                )

        return signals

    @staticmethod
    def _build_history_lookup(rows: Optional[List[Dict[str, Any]]]) -> Dict[float, Dict[str, float]]:
        lookup: Dict[float, Dict[str, float]] = {}
        for row in rows or []:
            strike = UnusualActivityAnalyzer._safe_float(row.get('strike'))
            if strike is None:
                continue
            oi = row.get('openInterest', row.get('open_interest'))
            volume = row.get('volume')
            lookup[strike] = {
                'open_interest': UnusualActivityAnalyzer._safe_float(oi),
                'volume': UnusualActivityAnalyzer._safe_float(volume),
            }
        return lookup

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
