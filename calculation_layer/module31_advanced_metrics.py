#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Module 31: Advanced Metrics

Features:
1. Put/Call Ratio (PCR)
2. Max Pain
3. Gamma Exposure (GEX)
"""

import logging
import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import pandas as pd

from calculation_layer.ibkr_quote_quality import is_verified_saved_open_interest

logger = logging.getLogger(__name__)


@dataclass
class MarketMetrics:
    """Container for advanced market metrics."""

    pcr_volume: Optional[float] = None
    pcr_volume_status: str = 'available'
    pcr_volume_reason: Optional[str] = None
    pcr_oi: Optional[float] = None
    pcr_oi_status: str = 'available'
    pcr_oi_reason: Optional[str] = None
    oi_history_status: str = 'no_oi_history'
    oi_history_as_of: Optional[str] = None
    max_pain: Optional[float] = None
    max_pain_status: str = 'available'
    max_pain_reason: Optional[str] = None
    total_gex: Optional[float] = None
    gex_profile: Dict[float, float] = field(default_factory=dict)
    gex_status: str = 'available'
    gex_reason: Optional[str] = None
    status: str = 'success'
    warnings: List[str] = field(default_factory=list)

    @staticmethod
    def _round_or_none(value: Optional[float], digits: int) -> Optional[float]:
        if value is None:
            return None
        return round(float(value), digits)

    def to_dict(self) -> Dict:
        return {
            'status': self.status,
            'warnings': list(self.warnings),
            'pcr_volume': self._round_or_none(self.pcr_volume, 2),
            'pcr_volume_status': self.pcr_volume_status,
            'pcr_volume_reason': self.pcr_volume_reason,
            'pcr_oi': self._round_or_none(self.pcr_oi, 2),
            'pcr_oi_status': self.pcr_oi_status,
            'pcr_oi_reason': self.pcr_oi_reason,
            'oi_history_status': self.oi_history_status,
            'oi_history_as_of': self.oi_history_as_of,
            'max_pain': self._round_or_none(self.max_pain, 2),
            'max_pain_status': self.max_pain_status,
            'max_pain_reason': self.max_pain_reason,
            'total_gex': self._round_or_none(self.total_gex, 0),
            'gex_profile': {float(strike): round(float(value), 2) for strike, value in self.gex_profile.items()},
            'gex_status': self.gex_status,
            'gex_reason': self.gex_reason,
        }


class AdvancedMetricsAnalyzer:
    """Analyze PCR, Max Pain and Gamma Exposure."""

    def __init__(self):
        logger.info("Advanced Metrics analyzer initialized")

    def calculate_metrics(
        self,
        calls_df: pd.DataFrame,
        puts_df: pd.DataFrame,
        current_price: float,
    ) -> MarketMetrics:
        """Calculate advanced option market metrics."""
        try:
            calls_df = self._normalize_option_chain(calls_df)
            puts_df = self._normalize_option_chain(puts_df)
            volume_support = self._summarize_metric_support(calls_df, puts_df, 'volume')
            has_saved_oi_history, oi_history_as_of = self._has_saved_local_oi_history(calls_df, puts_df)

            metrics = MarketMetrics()
            metrics.oi_history_status = 'available' if has_saved_oi_history else 'no_oi_history'
            metrics.oi_history_as_of = oi_history_as_of
            metrics.pcr_volume, metrics.pcr_volume_status, metrics.pcr_volume_reason = self._calculate_volume_pcr(
                calls_df, puts_df, volume_support
            )
            if has_saved_oi_history:
                oi_support = self._summarize_metric_support(calls_df, puts_df, 'openInterest')
                metrics.pcr_oi, metrics.pcr_oi_status, metrics.pcr_oi_reason = self._calculate_oi_pcr(
                    calls_df, puts_df, oi_support
                )
                metrics.max_pain, metrics.max_pain_status, metrics.max_pain_reason = self._calculate_max_pain(
                    calls_df, puts_df, oi_support
                )
                (
                    metrics.total_gex,
                    metrics.gex_profile,
                    metrics.gex_status,
                    metrics.gex_reason,
                ) = self._calculate_gex(calls_df, puts_df, current_price, oi_support)
            else:
                metrics.pcr_oi_status = 'unavailable'
                metrics.pcr_oi_reason = 'no_oi_history'
                metrics.max_pain_status = 'unavailable'
                metrics.max_pain_reason = 'no_oi_history'
                metrics.gex_status = 'unavailable'
                metrics.gex_reason = 'no_oi_history'

            for status, reason in (
                (metrics.pcr_volume_status, metrics.pcr_volume_reason),
                (metrics.pcr_oi_status, metrics.pcr_oi_reason),
                (metrics.max_pain_status, metrics.max_pain_reason),
                (metrics.gex_status, metrics.gex_reason),
            ):
                if status != 'available':
                    metrics.status = 'degraded'
                    if reason and reason not in metrics.warnings:
                        metrics.warnings.append(reason)

            pcr_volume_display = f"{metrics.pcr_volume:.2f}" if metrics.pcr_volume is not None else 'Unavailable'
            max_pain_display = f"${metrics.max_pain:.2f}" if metrics.max_pain is not None else 'Unavailable'
            total_gex_display = (
                f"${metrics.total_gex / 1e6:.1f}M" if metrics.total_gex is not None else 'Unavailable'
            )
            logger.info(
                "Advanced metrics calculated: PCR(Vol)=%s, Max Pain=%s, Total GEX=%s",
                pcr_volume_display,
                max_pain_display,
                total_gex_display,
            )
            if metrics.warnings:
                logger.info("Advanced metrics degraded: %s", '; '.join(metrics.warnings))
            return metrics

        except Exception as e:
            logger.error(f"Advanced metrics calculation failed: {e}")
            return MarketMetrics(
                status='error',
                pcr_volume_status='unavailable',
                pcr_volume_reason=str(e),
                pcr_oi_status='unavailable',
                pcr_oi_reason=str(e),
                max_pain_status='unavailable',
                max_pain_reason=str(e),
                gex_status='unavailable',
                gex_reason=str(e),
                warnings=[str(e)],
            )

    @staticmethod
    def _has_saved_local_oi_history(
        calls: pd.DataFrame,
        puts: pd.DataFrame,
    ) -> Tuple[bool, Optional[str]]:
        """Require explicit, consistent saved-history provenance for OI metrics."""
        dates = set()
        has_oi_rows = False
        for frame in (calls, puts):
            if frame is None or frame.empty or 'openInterest' not in frame.columns:
                continue
            rows = frame[frame['openInterest'].notna()]
            if rows.empty:
                continue
            has_oi_rows = True
            row_records = rows.to_dict('records')
            if not all(is_verified_saved_open_interest(row) for row in row_records):
                return False, None
            row_dates = [str(row.get('open_interest_as_of') or '')[:10] for row in row_records]
            parsed_dates = pd.to_datetime(row_dates, format="%Y-%m-%d", errors="coerce")
            if not row_dates or any(not value for value in row_dates) or parsed_dates.isna().any():
                return False, None
            dates.update(row_dates)

        if not has_oi_rows or len(dates) != 1:
            return False, None
        return True, next(iter(dates))

    def _normalize_option_chain(self, df: pd.DataFrame) -> pd.DataFrame:
        """Normalize column aliases used by different provider paths."""
        if df is None:
            return pd.DataFrame()

        normalized = df.copy()
        if normalized.empty:
            return normalized

        if 'strike' in normalized.columns:
            normalized['strike'] = pd.to_numeric(normalized['strike'], errors='coerce')

        if 'volume' in normalized.columns:
            normalized['volume'] = pd.to_numeric(normalized['volume'], errors='coerce')
        else:
            normalized['volume'] = pd.Series(float('nan'), index=normalized.index, dtype=float)

        if 'gamma' in normalized.columns:
            normalized['gamma'] = pd.to_numeric(normalized['gamma'], errors='coerce')

        oi_series = None
        if 'openInterest' in normalized.columns:
            oi_series = pd.to_numeric(normalized['openInterest'], errors='coerce')
        if 'open_interest' in normalized.columns:
            alias_series = pd.to_numeric(normalized['open_interest'], errors='coerce')
            oi_series = alias_series if oi_series is None else oi_series.fillna(alias_series)
        if oi_series is None:
            oi_series = pd.Series(float('nan'), index=normalized.index, dtype=float)
        normalized['openInterest'] = oi_series.where(oi_series.between(0, math.inf, inclusive='left'))

        return normalized

    def _summarize_metric_support(self, calls: pd.DataFrame, puts: pd.DataFrame, column: str) -> Dict[str, int]:
        """Summarize how much usable metric data is available across the chain."""
        call_positive = self._positive_metric_rows(calls, column)
        put_positive = self._positive_metric_rows(puts, column)
        positive_strikes = sorted(
            set(call_positive['strike'].dropna().tolist() + put_positive['strike'].dropna().tolist())
        )
        return {
            'call_rows': len(call_positive),
            'put_rows': len(put_positive),
            'total_rows': len(call_positive) + len(put_positive),
            'unique_strikes': len(positive_strikes),
        }

    def _positive_metric_rows(self, df: pd.DataFrame, column: str) -> pd.DataFrame:
        if df is None or df.empty or 'strike' not in df.columns or column not in df.columns:
            return pd.DataFrame(columns=['strike', column])
        positive = df[df[column].fillna(0) > 0].copy()
        return positive[positive['strike'].notna()]

    def _positive_oi_rows(self, df: pd.DataFrame) -> pd.DataFrame:
        return self._positive_metric_rows(df, 'openInterest')

    def _calculate_volume_pcr(
        self,
        calls: pd.DataFrame,
        puts: pd.DataFrame,
        volume_support: Dict[str, int],
    ) -> Tuple[Optional[float], str, Optional[str]]:
        """Calculate PCR based on volume without fabricating zero values."""
        try:
            call_total = calls['volume'].fillna(0).sum() if 'volume' in calls.columns else 0
            put_total = puts['volume'].fillna(0).sum() if 'volume' in puts.columns else 0

            if volume_support['total_rows'] == 0:
                return None, 'unavailable', 'Put/Call volume ratio unavailable: option chain missing volume data'
            if call_total <= 0:
                return None, 'unavailable', 'Put/Call volume ratio unavailable: call-side volume is zero or missing'

            ratio = round(float(put_total) / float(call_total), 4)
            if volume_support['call_rows'] == 0 or volume_support['put_rows'] == 0:
                return ratio, 'degraded', 'Put/Call volume ratio computed from partial volume data'
            return ratio, 'available', None

        except Exception as e:
            logger.warning(f"Volume PCR calculation failed: {e}")
            return None, 'unavailable', f'Put/Call volume ratio unavailable: {e}'

    def _calculate_oi_pcr(
        self,
        calls: pd.DataFrame,
        puts: pd.DataFrame,
        oi_support: Dict[str, int],
    ) -> Tuple[Optional[float], str, Optional[str]]:
        """Calculate PCR based on open interest without inventing zero values."""
        try:
            call_total = calls['openInterest'].fillna(0).sum() if 'openInterest' in calls.columns else 0
            put_total = puts['openInterest'].fillna(0).sum() if 'openInterest' in puts.columns else 0

            if oi_support['total_rows'] == 0:
                return None, 'unavailable', 'Put/Call OI ratio unavailable: option chain missing open interest data'
            if call_total <= 0:
                return None, 'unavailable', 'Put/Call OI ratio unavailable: call-side open interest is zero or missing'

            ratio = round(float(put_total) / float(call_total), 4)
            if oi_support['call_rows'] == 0 or oi_support['put_rows'] == 0:
                return ratio, 'degraded', 'Put/Call OI ratio computed from partial open interest data'
            return ratio, 'available', None

        except Exception as e:
            logger.warning(f"OI PCR calculation failed: {e}")
            return None, 'unavailable', f'Put/Call OI ratio unavailable: {e}'

    def _calculate_max_pain(
        self,
        calls: pd.DataFrame,
        puts: pd.DataFrame,
        oi_support: Dict[str, int],
    ) -> Tuple[Optional[float], str, Optional[str]]:
        """Calculate Max Pain while tolerating missing openInterest data."""
        try:
            call_strikes = calls['strike'].dropna().tolist() if 'strike' in calls.columns else []
            put_strikes = puts['strike'].dropna().tolist() if 'strike' in puts.columns else []
            strikes = sorted(set(call_strikes + put_strikes))
            if not strikes:
                return None, 'unavailable', 'Max Pain unavailable: option chain missing strike data'

            calls_oi_rows = self._positive_oi_rows(calls)
            puts_oi_rows = self._positive_oi_rows(puts)

            if oi_support['total_rows'] == 0:
                logger.info("Max Pain skipped: option chain missing openInterest/open_interest data")
                return None, 'unavailable', 'Max Pain unavailable: option chain missing open interest data'
            if oi_support['unique_strikes'] < 2:
                return None, 'unavailable', 'Max Pain unavailable: insufficient open interest depth across strikes'

            calls_oi = calls_oi_rows.groupby('strike')['openInterest'].sum().to_dict() if not calls_oi_rows.empty else {}
            puts_oi = puts_oi_rows.groupby('strike')['openInterest'].sum().to_dict() if not puts_oi_rows.empty else {}

            min_pain = float('inf')
            max_pain_price = None

            for price in strikes:
                pain = 0.0

                for strike, oi in calls_oi.items():
                    if price > strike:
                        pain += (price - strike) * oi

                for strike, oi in puts_oi.items():
                    if price < strike:
                        pain += (strike - price) * oi

                if pain < min_pain:
                    min_pain = pain
                    max_pain_price = float(price)

            if max_pain_price is None:
                return None, 'unavailable', 'Max Pain unavailable: no valid open interest rows were found'
            if oi_support['call_rows'] == 0 or oi_support['put_rows'] == 0:
                return max_pain_price, 'degraded', 'Max Pain computed from partial open interest data'
            return max_pain_price, 'available', None

        except Exception as e:
            logger.warning(f"Max Pain calculation failed: {e}")
            return None, 'unavailable', f'Max Pain unavailable: {e}'

    def _calculate_gex(
        self,
        calls: pd.DataFrame,
        puts: pd.DataFrame,
        current_price: float,
        oi_support: Dict[str, int],
    ) -> Tuple[Optional[float], Dict[float, float], str, Optional[str]]:
        """Calculate net gamma exposure and a strike-by-strike GEX profile."""
        try:
            total_gex = 0.0
            gex_profile: Dict[float, float] = {}
            call_rows = self._valid_gex_rows(calls)
            put_rows = self._valid_gex_rows(puts)

            if call_rows.empty and put_rows.empty:
                logger.info("GEX skipped: option chain missing gamma/open interest data")
                return None, {}, 'unavailable', 'Gamma exposure unavailable: option chain missing gamma/open interest data'

            for side_name, rows in (('calls', call_rows), ('puts', put_rows)):
                if rows.empty:
                    continue
                if 'underlying_shares_per_contract' not in rows.columns:
                    return (
                        None,
                        {},
                        'unavailable',
                        'Gamma exposure unavailable: option deliverable shares per contract are not provided',
                    )
                shares = pd.to_numeric(rows['underlying_shares_per_contract'], errors='coerce')
                if shares.isna().any() or (shares <= 0).any():
                    return (
                        None,
                        {},
                        'unavailable',
                        f'Gamma exposure unavailable: {side_name} have invalid deliverable shares per contract',
                    )

            for _, row in call_rows.iterrows():
                strike = float(row['strike'])
                gamma = float(row['gamma'])
                oi = float(row['openInterest'])
                shares_per_contract = float(row['underlying_shares_per_contract'])
                # Gamma exposure is USD change for a 1% underlying move.
                gex = gamma * oi * shares_per_contract * (current_price ** 2) * 0.01
                total_gex += gex
                gex_profile[strike] = gex_profile.get(strike, 0.0) + gex

            for _, row in put_rows.iterrows():
                strike = float(row['strike'])
                gamma = float(row['gamma'])
                oi = float(row['openInterest'])
                shares_per_contract = float(row['underlying_shares_per_contract'])
                gex = -(gamma * oi * shares_per_contract * (current_price ** 2) * 0.01)
                total_gex += gex
                gex_profile[strike] = gex_profile.get(strike, 0.0) + gex

            if call_rows.empty or put_rows.empty or oi_support['call_rows'] == 0 or oi_support['put_rows'] == 0:
                return total_gex, gex_profile, 'degraded', 'Gamma exposure computed from partial chain gamma/open interest data'
            return total_gex, gex_profile, 'available', None

        except Exception as e:
            logger.warning(f"GEX calculation failed: {e}")
            return None, {}, 'unavailable', f'Gamma exposure unavailable: {e}'

    def _valid_gex_rows(self, df: pd.DataFrame) -> pd.DataFrame:
        if df is None or df.empty:
            return pd.DataFrame(columns=['strike', 'gamma', 'openInterest'])
        if not {'strike', 'gamma', 'openInterest'}.issubset(df.columns):
            return pd.DataFrame(columns=['strike', 'gamma', 'openInterest'])
        rows = df[df['strike'].notna() & df['gamma'].notna() & (df['openInterest'].fillna(0) > 0)].copy()
        return rows
