from __future__ import annotations

import json
import logging
import math
import os
import statistics
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

import pandas as pd

from calculation_layer.module30_unusual_activity import UnusualActivityAnalyzer
from calculation_layer.ibkr_quote_quality import (
    INFERRED_OPEN_INTEREST_AS_OF_SOURCE,
    is_verified_saved_open_interest,
)
from utils.option_contract_terms import resolve_contract_multiplier

logger = logging.getLogger(__name__)


class StrikeSurfaceAnalyzer:
    """Audit option-chain strike surfaces with OI concentration and snapshot deltas."""

    MIN_OI_CHANGE = 50.0
    MIN_OI_CHANGE_RATIO = 0.30
    MIN_IV_GAP_PP = 3.0
    MIN_MODEL_DRIFT_ABS = 0.35
    MIN_MODEL_DRIFT_RATIO = 0.15
    OI_CONCENTRATION_SHARE = 0.18
    OI_CONCENTRATION_ZSCORE = 1.50
    OI_LOCAL_RATIO = 1.80

    def __init__(self) -> None:
        self.unusual_activity_analyzer = UnusualActivityAnalyzer()

    @staticmethod
    def load_report(report_path: str | Path) -> Dict[str, Any]:
        path = Path(report_path)
        return json.loads(path.read_text(encoding='utf-8'))

    def resolve_previous_report_path(self, current_report_path: str | Path) -> Optional[Path]:
        current_path = Path(current_report_path).resolve()
        history_path = current_path.parent / 'history_index.json'
        if not history_path.exists():
            return None

        repo_root = self._find_repo_root(current_path)
        try:
            history = json.loads(history_path.read_text(encoding='utf-8'))
        except Exception as exc:
            logger.warning("Failed to load history index from %s: %s", history_path, exc)
            return None

        normalized_entries: List[Tuple[str, Path]] = []
        for record in history:
            record_path = self._normalize_history_path(repo_root, record.get('file_path'))
            if record_path is None:
                continue
            normalized_entries.append((str(record.get('timestamp') or ''), record_path))

        if not normalized_entries:
            return None

        normalized_current = current_path.resolve(strict=False)
        current_idx = next(
            (idx for idx, (_, path) in enumerate(normalized_entries) if path.resolve(strict=False) == normalized_current),
            None,
        )
        if current_idx is not None:
            for idx in range(current_idx - 1, -1, -1):
                candidate = normalized_entries[idx][1]
                if candidate.exists():
                    return candidate

        for _, candidate in reversed(normalized_entries):
            if candidate.exists() and candidate.resolve(strict=False) != normalized_current:
                return candidate
        return None

    def analyze_report(
        self,
        current_report: Dict[str, Any],
        previous_report: Optional[Dict[str, Any]] = None,
        nearby_strikes: int = 2,
        top_oi: int = 3,
    ) -> Dict[str, Any]:
        raw_data = current_report.get('raw_data', {})
        spot = self._safe_float(raw_data.get('current_price'))
        expiration = raw_data.get('expiration_date')
        comparison_status = self._previous_report_status(current_report, previous_report)
        if comparison_status != 'verified_earlier_same_ticker_expiry':
            previous_report = None
        current_calls = self._normalize_chain_rows(raw_data, 'call')
        current_puts = self._normalize_chain_rows(raw_data, 'put')

        previous_calls: List[Dict[str, Any]] = []
        previous_puts: List[Dict[str, Any]] = []
        if previous_report:
            previous_raw = previous_report.get('raw_data', {})
            previous_calls = self._normalize_chain_rows(previous_raw, 'call')
            previous_puts = self._normalize_chain_rows(previous_raw, 'put')

        reference_iv, reference_iv_source = self._resolve_reference_iv(raw_data, current_calls + current_puts, spot)
        risk_free_rate = self._normalize_ratio(raw_data.get('risk_free_rate'))
        dividend_yield = self._normalize_ratio(
            raw_data.get('dividend_yield', raw_data.get('dividend_rate'))
        )
        time_to_expiration = self._extract_time_to_expiration(raw_data)

        notes = self._build_data_quality_notes(current_calls, current_puts)

        call_side = self._analyze_side(
            current_rows=current_calls,
            previous_rows=previous_calls,
            spot=spot,
            nearby_strikes=nearby_strikes,
            top_oi=top_oi,
            reference_iv=reference_iv,
            reference_iv_source=reference_iv_source,
            risk_free_rate=risk_free_rate,
            dividend_yield=dividend_yield,
            time_to_expiration=time_to_expiration,
        )
        put_side = self._analyze_side(
            current_rows=current_puts,
            previous_rows=previous_puts,
            spot=spot,
            nearby_strikes=nearby_strikes,
            top_oi=top_oi,
            reference_iv=reference_iv,
            reference_iv_source=reference_iv_source,
            risk_free_rate=risk_free_rate,
            dividend_yield=dividend_yield,
            time_to_expiration=time_to_expiration,
        )

        unusual_activity = self._build_unusual_activity(current_calls, current_puts, previous_calls, previous_puts)

        matched_contracts = (
            call_side.get('matched_contract_count', 0)
            + put_side.get('matched_contract_count', 0)
        )
        return {
            'ticker': raw_data.get('ticker') or current_report.get('metadata', {}).get('ticker'),
            'expiration_date': expiration,
            'current_report_generated_at': current_report.get('metadata', {}).get('generated_at'),
            'previous_report_generated_at': previous_report.get('metadata', {}).get('generated_at') if previous_report else None,
            'underlying_price': self._round_or_none(spot, 4),
            'comparison_available': matched_contracts > 0,
            'comparison_status': (
                'available_identity_matched_history'
                if matched_contracts > 0
                else 'no_identity_matched_contracts'
                if comparison_status == 'verified_earlier_same_ticker_expiry'
                else comparison_status
            ),
            'matched_contract_count': matched_contracts,
            'selection_policy': {
                'nearby_strikes_each_side': int(max(0, nearby_strikes)),
                'extra_top_open_interest_strikes': int(max(0, top_oi)),
                'description': 'ATM plus nearby strikes, expanded by open-interest concentrations',
            },
            'reference_context': {
                'reference_iv_percent': self._round_or_none(reference_iv * 100.0 if reference_iv is not None else None, 4),
                'reference_iv_source': reference_iv_source,
                'risk_free_rate_percent': self._round_or_none(risk_free_rate * 100.0 if risk_free_rate is not None else None, 4),
                'dividend_yield_percent': self._round_or_none(dividend_yield * 100.0 if dividend_yield is not None else None, 4),
                'time_to_expiration_years': self._round_or_none(time_to_expiration, 6),
            },
            'analysis_notes': notes,
            'sides': {
                'call': call_side,
                'put': put_side,
            },
            'unusual_activity_signals': unusual_activity,
        }

    def render_text(self, audit: Dict[str, Any]) -> str:
        lines = [
            f"Ticker: {audit.get('ticker')}",
            f"Expiration: {audit.get('expiration_date')}",
            f"Current Report: {audit.get('current_report_generated_at')}",
        ]
        if audit.get('previous_report_generated_at'):
            lines.append(f"Previous Report: {audit.get('previous_report_generated_at')}")

        spot = audit.get('underlying_price')
        if spot is not None:
            lines.append(f"Underlying Price: {spot:.2f}")

        ref = audit.get('reference_context', {})
        ref_iv = ref.get('reference_iv_percent')
        if ref_iv is not None:
            lines.append(
                f"Reference IV: {ref_iv:.2f}% ({ref.get('reference_iv_source')})"
            )
        if ref.get('time_to_expiration_years') is not None:
            lines.append(f"Time to Expiry: {ref.get('time_to_expiration_years'):.6f} years")

        notes = audit.get('analysis_notes') or []
        if notes:
            lines.append("")
            lines.append("Notes:")
            for note in notes:
                lines.append(f"  - {note}")

        for side_name in ('call', 'put'):
            side = audit.get('sides', {}).get(side_name, {})
            lines.append("")
            lines.append(f"{side_name.upper()} Surface")
            lines.append(
                f"  ATM strike: {self._display_number(side.get('atm_strike'))} | "
                f"rows: {side.get('total_rows', 0)} | "
                f"total OI: {self._display_number(side.get('total_open_interest'), digits=0)}"
            )

            top_oi_rows = side.get('top_open_interest') or []
            if top_oi_rows:
                lines.append("  OI concentrations:")
                for row in top_oi_rows:
                    share = row.get('oi_share_percent')
                    local_ratio = row.get('oi_local_ratio')
                    flags = ', '.join(row.get('flags') or []) or 'none'
                    lines.append(
                        "    - "
                        f"{row['strike']:.1f}: OI={self._display_number(row.get('open_interest'), digits=0)}, "
                        f"share={self._display_number(share)}%, local_ratio={self._display_number(local_ratio)}, "
                        f"flags={flags}"
                    )

            focus_rows = side.get('focus_rows') or []
            if focus_rows:
                lines.append("  Focus rows:")
                for row in focus_rows:
                    change = row.get('change') or {}
                    selection = ','.join(row.get('selection_reasons') or []) or 'none'
                    flags = ','.join(row.get('flags') or []) or 'none'
                    drift = self._display_number(row.get('model_price_drift'))
                    iv_gap_value = row.get('iv_gap_percent_points')
                    iv_gap = (
                        f"{self._display_number(iv_gap_value)}pp"
                        if iv_gap_value is not None
                        else 'n/a'
                    )
                    change_bits = []
                    if change.get('oi_change') is not None:
                        change_bits.append(f"dOI={self._display_number(change.get('oi_change'), digits=0)}")
                    if change.get('market_price_change') is not None:
                        change_bits.append(f"dPx={self._display_number(change.get('market_price_change'))}")
                    if change.get('iv_change_percent_points') is not None:
                        change_bits.append(f"dIV={self._display_number(change.get('iv_change_percent_points'))}pp")
                    change_text = ', '.join(change_bits) if change_bits else 'no prior snapshot'

                    lines.append(
                        "    - "
                        f"{row['strike']:.1f}: px={self._display_number(row.get('market_price'))}, "
                        f"OI={self._display_number(row.get('open_interest'), digits=0)}, "
                        f"vol={self._display_number(row.get('volume'), digits=0)}, "
                        f"IV={self._display_number(row.get('market_iv_percent'))}%, "
                        f"IV gap={iv_gap}, "
                        f"model drift={drift}, "
                        f"select={selection}, flags={flags}, changes={change_text}"
                    )

            top_changes = side.get('top_changes') or []
            if top_changes:
                lines.append("  Top snapshot changes:")
                for row in top_changes:
                    lines.append(
                        "    - "
                        f"{row['strike']:.1f}: dOI={self._display_number(row.get('oi_change'), digits=0)}, "
                        f"dPx={self._display_number(row.get('market_price_change'))}, "
                        f"flags={','.join(row.get('flags') or []) or 'none'}"
                    )

        unusual_activity = audit.get('unusual_activity_signals') or {}
        call_signals = unusual_activity.get('calls') or []
        put_signals = unusual_activity.get('puts') or []
        if call_signals or put_signals:
            lines.append("")
            lines.append("Unusual Activity")
            for label, signals in (('calls', call_signals), ('puts', put_signals)):
                if not signals:
                    continue
                lines.append(f"  {label}:")
                for signal in signals[:5]:
                    lines.append(
                        "    - "
                        f"{signal.get('strike')}: {signal.get('signal_type')} | {signal.get('description')}"
                    )

        return '\n'.join(lines)

    def _analyze_side(
        self,
        current_rows: List[Dict[str, Any]],
        previous_rows: List[Dict[str, Any]],
        spot: Optional[float],
        nearby_strikes: int,
        top_oi: int,
        reference_iv: Optional[float],
        reference_iv_source: Optional[str],
        risk_free_rate: Optional[float],
        dividend_yield: Optional[float],
        time_to_expiration: Optional[float],
    ) -> Dict[str, Any]:
        if not current_rows:
            return {
                'atm_strike': None,
                'total_rows': 0,
                'total_open_interest': None,
                'matched_contract_count': 0,
                'focus_rows': [],
                'top_open_interest': [],
                'top_changes': [],
                'reference_iv_source': reference_iv_source,
            }

        rows = [dict(row) for row in current_rows]
        previous_lookup = self._unique_identity_lookup(previous_rows)
        verified_oi_rows = [
            row for row in rows
            if row.get('open_interest') is not None
            and row.get('oi_signal_provenance') == 'verified_saved_history'
            and row.get('contract_identity_key') is not None
        ]
        total_oi = sum((row.get('open_interest') or 0.0) for row in verified_oi_rows)
        if not verified_oi_rows:
            total_oi = None
        positive_oi = [row.get('open_interest') for row in verified_oi_rows if (row.get('open_interest') or 0.0) > 0]
        oi_mean = statistics.fmean(positive_oi) if positive_oi else 0.0
        oi_stdev = statistics.pstdev(positive_oi) if len(positive_oi) >= 2 else 0.0
        oi_change_available = self._oi_comparison_available(rows, previous_rows)
        iv_change_available = any(row.get('market_iv') is not None and row.get('market_iv') > 0 for row in rows)

        atm_idx = 0
        if spot is not None:
            atm_idx = min(range(len(rows)), key=lambda idx: abs(rows[idx]['strike'] - spot))
        atm_strike = rows[atm_idx]['strike']

        matched_contract_count = 0
        for idx, row in enumerate(rows):
            identity_key = row.get('contract_identity_key')
            previous_row = previous_lookup.get(identity_key) if identity_key else None
            if previous_row is not None:
                matched_contract_count += 1
            oi_signal_available = (
                row.get('oi_signal_provenance') == 'verified_saved_history'
                and row.get('contract_identity_key') is not None
            )
            local_oi_ratio = (
                self._compute_local_oi_ratio(rows, idx, oi_mean)
                if oi_signal_available else None
            )
            oi_value = row.get('open_interest') or 0.0
            oi_share_percent = (
                (oi_value / total_oi * 100.0)
                if oi_signal_available and total_oi is not None and total_oi > 0 else None
            )
            oi_zscore = (
                ((oi_value - oi_mean) / oi_stdev)
                if oi_signal_available and oi_stdev > 0 else None
            )

            model_price = None
            if (
                spot is not None
                and risk_free_rate is not None
                and time_to_expiration is not None
                and reference_iv is not None
                and reference_iv > 0
            ):
                model_price = self._black_scholes_price(
                    stock_price=spot,
                    strike_price=row['strike'],
                    risk_free_rate=risk_free_rate,
                    time_to_expiration=time_to_expiration,
                    volatility=reference_iv,
                    option_type=row['option_type'],
                    dividend_yield=dividend_yield or 0.0,
                )

            model_drift = None
            market_price = row.get('market_price')
            if model_price is not None and market_price is not None:
                model_drift = model_price - market_price

            row['reference_iv_percent'] = self._round_or_none(reference_iv * 100.0 if reference_iv is not None else None, 4)
            row['market_iv_percent'] = self._round_or_none(
                row['market_iv'] * 100.0 if row.get('market_iv') is not None else None,
                4,
            )
            row['iv_gap_percent_points'] = self._round_or_none(
                (row['market_iv'] - reference_iv) * 100.0
                if row.get('market_iv') is not None and reference_iv is not None
                else None,
                4,
            )
            row['reference_model_price'] = self._round_or_none(model_price, 4)
            row['model_price_drift'] = self._round_or_none(model_drift, 4)
            row['oi_share_percent'] = self._round_or_none(oi_share_percent, 4)
            row['oi_zscore'] = self._round_or_none(oi_zscore, 4)
            row['oi_local_ratio'] = self._round_or_none(local_oi_ratio, 4)
            row['distance_from_spot'] = self._round_or_none(abs(row['strike'] - spot) if spot is not None else None, 4)
            row['volume_oi_ratio'] = self._round_or_none(
                row['volume'] / oi_value
                if oi_signal_available and oi_value > 0 and row.get('volume') is not None
                else None,
                4,
            )
            row['flags'] = self._build_surface_flags(row)
            row['change'] = self._build_change_payload(
                row,
                previous_row,
                allow_oi_change=(
                    oi_change_available
                    and previous_row is not None
                    and is_verified_saved_open_interest(row)
                    and is_verified_saved_open_interest(previous_row)
                ),
                allow_iv_change=iv_change_available,
            )

        focus_rows = self._select_focus_rows(rows, atm_idx, nearby_strikes, top_oi)
        top_open_interest = self._summarize_top_open_interest(rows, top_oi)
        top_changes = self._summarize_top_changes(rows)

        return {
            'atm_strike': self._round_or_none(atm_strike, 4),
            'total_rows': len(rows),
            'total_open_interest': self._round_or_none(total_oi, 0),
            'matched_contract_count': matched_contract_count,
            'focus_rows': focus_rows,
            'top_open_interest': top_open_interest,
            'top_changes': top_changes,
            'reference_iv_source': reference_iv_source,
        }

    @staticmethod
    def _oi_comparison_available(
        current_rows: List[Dict[str, Any]],
        previous_rows: List[Dict[str, Any]],
    ) -> bool:
        """Permit OI changes only for dated local snapshots."""
        current_with_oi = [
            row for row in current_rows
            if row.get('open_interest') is not None
            and is_verified_saved_open_interest(row)
        ]
        previous_with_oi = [
            row for row in previous_rows
            if row.get('open_interest') is not None
            and is_verified_saved_open_interest(row)
        ]
        if not current_with_oi or not previous_with_oi:
            return False
        source = 'saved_local_oi_history'
        current_dates = {
            str(row.get('open_interest_as_of') or '')[:10]
            for row in current_with_oi
        }
        previous_dates = {
            str(row.get('open_interest_as_of') or '')[:10]
            for row in previous_with_oi
        }
        return (
            all(row.get('open_interest_as_of_source') == source for row in current_with_oi)
            and all(row.get('open_interest_as_of_source') == source for row in previous_with_oi)
            and len(current_dates) == 1
            and '' not in current_dates
            and len(previous_dates) == 1
            and '' not in previous_dates
            and next(iter(current_dates)) > next(iter(previous_dates))
        )

    @classmethod
    def _previous_report_status(
        cls,
        current_report: Dict[str, Any],
        previous_report: Optional[Dict[str, Any]],
    ) -> str:
        if not isinstance(previous_report, dict):
            return 'no_previous_report'
        current_raw = current_report.get('raw_data') or {}
        previous_raw = previous_report.get('raw_data') or {}
        current_metadata = current_report.get('metadata') or {}
        previous_metadata = previous_report.get('metadata') or {}
        current_ticker = str(
            current_raw.get('ticker') or current_metadata.get('ticker') or ''
        ).strip().upper()
        previous_ticker = str(
            previous_raw.get('ticker') or previous_metadata.get('ticker') or ''
        ).strip().upper()
        if not current_ticker or current_ticker != previous_ticker:
            return 'ticker_mismatch_or_unavailable'
        current_expiration = str(current_raw.get('expiration_date') or '').strip()
        previous_expiration = str(previous_raw.get('expiration_date') or '').strip()
        if not current_expiration or current_expiration != previous_expiration:
            return 'expiry_mismatch_or_unavailable'
        current_time = cls._report_timestamp_key(
            current_metadata.get('generated_at') or current_raw.get('generated_at')
        )
        previous_time = cls._report_timestamp_key(
            previous_metadata.get('generated_at') or previous_raw.get('generated_at')
        )
        if current_time is None or previous_time is None:
            return 'report_timestamp_unavailable'
        if previous_time >= current_time:
            return 'previous_report_not_strictly_earlier'
        return 'verified_earlier_same_ticker_expiry'

    @staticmethod
    def _report_timestamp_key(value: Any) -> Optional[datetime]:
        if value is None:
            return None
        text = str(value).strip()
        try:
            parsed = datetime.fromisoformat(text.replace('Z', '+00:00'))
        except ValueError:
            return None
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=ZoneInfo('America/New_York'))
        return parsed.astimezone(ZoneInfo('UTC'))

    @classmethod
    def _unique_identity_lookup(cls, rows: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
        matches: Dict[str, Dict[str, Any]] = {}
        duplicates: set[str] = set()
        for row in rows:
            key = cls._contract_identity_key(row)
            if key is None:
                continue
            if key in matches:
                duplicates.add(key)
            matches[key] = row
        return {key: row for key, row in matches.items() if key not in duplicates}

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
        strike = StrikeSurfaceAnalyzer._safe_float(first('strike'))
        trading_class = first('tradingClass', 'trading_class')
        currency = first('currency')
        multiplier, multiplier_status = resolve_contract_multiplier(row, identity)
        is_adjusted = first('is_adjusted', 'adjusted')
        deliverable = first('deliverable', 'deliverables', 'underlying_deliverable')
        underlying_shares = first('underlying_shares_per_contract')
        if (
            not ticker
            or not expiration
            or right not in {'C', 'P', 'CALL', 'PUT'}
            or strike is None
            or not trading_class
            or not currency
            or multiplier_status != 'valid'
            or not isinstance(is_adjusted, bool)
            or (is_adjusted is True and deliverable is None and underlying_shares is None)
        ):
            return None
        con_id = first('conId', 'con_id')
        if con_id is not None:
            return f'conId::{con_id}'
        local_symbol = first('localSymbol', 'local_symbol')
        if local_symbol is not None:
            return f'localSymbol::{local_symbol}'
        terms = (
            ticker,
            expiration,
            right,
            f'{strike:.8f}',
            str(trading_class),
            str(currency),
            str(multiplier),
            str(is_adjusted),
            str(first('deliverable_status') or 'unknown'),
            str(deliverable if deliverable is not None else underlying_shares or 'unknown'),
        )
        return 'terms::' + '::'.join(terms)

    def _normalize_chain_rows(self, raw_data: Dict[str, Any], option_type: str) -> List[Dict[str, Any]]:
        option_chain = raw_data.get('option_chain') or {}
        key = 'calls' if option_type == 'call' else 'puts'
        rows = option_chain.get(key) or []

        normalized_rows: List[Dict[str, Any]] = []
        for row in rows:
            strike = self._safe_float(row.get('strike'))
            if strike is None:
                continue

            bid = self._safe_float(row.get('bid'))
            ask = self._safe_float(row.get('ask'))
            last_price = self._safe_float(row.get('lastPrice', row.get('last_price')))
            mark_price = self._safe_float(row.get('markPrice', row.get('mark_price')))
            mid_price = self._compute_mid_price(bid, ask)
            market_price = self._pick_market_price(mark_price, mid_price, last_price)
            implied_volatility = self._normalize_ratio(
                row.get('impliedVolatility', row.get('implied_volatility'))
            )
            open_interest = self._safe_float(row.get('openInterest', row.get('open_interest')))
            volume = self._safe_float(row.get('volume'))

            contract_identity = row.get('contract_identity')
            contract_identity = contract_identity if isinstance(contract_identity, dict) else {}
            contract = {**contract_identity, **row}
            identity_fields = (
                'conId', 'con_id', 'localSymbol', 'local_symbol', 'tradingClass',
                'trading_class', 'currency', 'multiplier', 'contract_multiplier',
                'right', 'ticker', 'symbol', 'expiration', 'expiry', 'strike',
                'is_adjusted', 'adjusted', 'deliverable', 'deliverables',
                'underlying_deliverable', 'underlying_shares_per_contract',
            )
            normalized_identity = {
                key: contract[key]
                for key in identity_fields
                if contract.get(key) is not None
            }
            multiplier, multiplier_status = resolve_contract_multiplier(row, contract_identity)
            is_adjusted = contract.get('is_adjusted', contract.get('adjusted'))
            deliverable = contract.get('deliverable', contract.get('deliverables', contract.get('underlying_deliverable')))
            underlying_shares = self._safe_float(contract.get('underlying_shares_per_contract'))
            if contract.get('deliverable_status') is not None:
                deliverable_status = contract['deliverable_status']
            elif is_adjusted is True and deliverable is None and underlying_shares is None:
                deliverable_status = 'missing_for_adjusted'
            elif deliverable is not None or underlying_shares is not None:
                deliverable_status = 'present'
            elif is_adjusted is False:
                deliverable_status = 'standard_declared'
            else:
                deliverable_status = 'unknown'
            normalized = {
                    'strike': strike,
                    'option_type': option_type,
                    'right': contract.get('right') or ('C' if option_type == 'call' else 'P'),
                    'expiration': contract.get('expiration') or contract.get('expiry') or raw_data.get('expiration_date'),
                    'ticker': contract.get('ticker') or contract.get('symbol') or raw_data.get('ticker'),
                    'conId': contract.get('conId', contract.get('con_id')),
                    'localSymbol': contract.get('localSymbol', contract.get('local_symbol')),
                    'tradingClass': contract.get('tradingClass', contract.get('trading_class')),
                    'currency': contract.get('currency'),
                    'multiplier': multiplier,
                    'multiplier_status': multiplier_status,
                    'is_adjusted': is_adjusted,
                    'deliverable': deliverable,
                    'deliverable_status': deliverable_status,
                    'underlying_shares_per_contract': underlying_shares,
                    'contract_symbol': row.get('contractSymbol', row.get('contract_symbol')),
                    'contract_identity': normalized_identity,
                    'bid': self._round_or_none(bid, 4),
                    'ask': self._round_or_none(ask, 4),
                    'spread': self._round_or_none((ask - bid) if bid is not None and ask is not None else None, 4),
                    'mid_price': self._round_or_none(mid_price, 4),
                    'mark_price': self._round_or_none(mark_price, 4),
                    'last_price': self._round_or_none(last_price, 4),
                    'market_price': self._round_or_none(market_price, 4),
                    'open_interest': self._round_or_none(open_interest, 4),
                    'open_interest_source': row.get('open_interest_source') or row.get('openInterestSource'),
                    'volume': self._round_or_none(volume, 4),
                    'market_iv': implied_volatility,
                    'delta': self._round_or_none(self._safe_float(row.get('delta')), 6),
                    'gamma': self._round_or_none(self._safe_float(row.get('gamma')), 6),
                    'theta': self._round_or_none(self._safe_float(row.get('theta')), 6),
                    'vega': self._round_or_none(self._safe_float(row.get('vega')), 6),
                    'rho': self._round_or_none(self._safe_float(row.get('rho')), 6),
                    'open_interest_as_of': row.get('open_interest_as_of') or row.get('openInterestAsOf'),
                    'open_interest_as_of_status': row.get('open_interest_as_of_status'),
                    'open_interest_as_of_source': row.get('open_interest_as_of_source'),
                    'open_interest_observed_at': row.get('open_interest_observed_at'),
                    'source_timestamp': row.get('source_timestamp') or row.get('quote_source_timestamp'),
                    'observed_at': row.get('observed_at') or row.get('quote_observed_at'),
                    'quote_observed_at': row.get('quote_observed_at') or row.get('observed_at'),
                    'exchange': row.get('exchange') or row.get('primaryExchange'),
                    'primaryExchange': row.get('primaryExchange'),
                    'bid_exchange': row.get('bid_exchange'),
                    'ask_exchange': row.get('ask_exchange'),
                    'quote_condition': row.get('quote_condition') or row.get('quote_conditions'),
                    'quote_condition_source': row.get('quote_condition_source'),
                    'quote_condition_available': row.get('quote_condition_available'),
                    'quote_condition_status': row.get('quote_condition_status'),
                    'quote_provenance': row.get('quote_provenance'),
                    'quote_quality_warnings': list(row.get('quote_quality_warnings') or []),
                    'oi_signal_provenance': (
                        'verified_saved_history'
                        if is_verified_saved_open_interest(row)
                        else 'inferred'
                        if row.get('open_interest_as_of_source') == INFERRED_OPEN_INTEREST_AS_OF_SOURCE
                        else 'unverified'
                    ),
                    'contract_symbol': row.get('contractSymbol', row.get('contract_symbol')),
                }
            normalized['identity_status'] = row.get('identity_status') or (
                'con_id' if normalized['conId'] is not None
                else 'local_symbol' if normalized['localSymbol']
                else 'terms' if all((normalized['tradingClass'], normalized['currency'], normalized['multiplier'] is not None, is_adjusted is not None))
                else 'unavailable'
            )
            normalized['contract_identity_key'] = self._contract_identity_key(normalized)
            normalized_rows.append(normalized)

        normalized_rows.sort(key=lambda item: item['strike'])
        return normalized_rows

    def _resolve_reference_iv(
        self,
        raw_data: Dict[str, Any],
        rows: List[Dict[str, Any]],
        spot: Optional[float],
    ) -> Tuple[Optional[float], Optional[str]]:
        raw_iv = self._normalize_ratio(raw_data.get('implied_volatility'))
        if raw_iv is not None and raw_iv > 0:
            return raw_iv, 'raw_data.implied_volatility'

        valid_rows = [row for row in rows if row.get('market_iv') is not None and row.get('market_iv') > 0]
        if spot is not None and valid_rows:
            atm_row = min(valid_rows, key=lambda item: abs(item['strike'] - spot))
            return atm_row['market_iv'], 'atm_chain_iv'

        if valid_rows:
            median_iv = statistics.median([row['market_iv'] for row in valid_rows])
            return float(median_iv), 'surface_median_iv'

        return None, None

    def _extract_time_to_expiration(self, raw_data: Dict[str, Any]) -> Optional[float]:
        trading_days = self._safe_float(raw_data.get('trading_days_to_expiration'))
        if trading_days is not None and trading_days >= 0:
            return trading_days / 252.0

        calendar_days = self._safe_float(raw_data.get('calendar_days_to_expiration'))
        if calendar_days is not None and calendar_days >= 0:
            return calendar_days / 365.0

        days = self._safe_float(raw_data.get('days_to_expiration'))
        basis = str(raw_data.get('day_count_basis') or '').lower()
        if days is None:
            return None
        if 'calendar' in basis:
            return days / 365.0
        return days / 252.0

    def _build_data_quality_notes(
        self,
        calls: List[Dict[str, Any]],
        puts: List[Dict[str, Any]],
    ) -> List[str]:
        notes: List[str] = []
        for label, rows in (('call', calls), ('put', puts)):
            if not rows:
                notes.append(f'{label} surface is empty in the current snapshot')
                continue

            positive_oi_rows = [
                row for row in rows
                if (row.get('open_interest') or 0.0) > 0
                and row.get('oi_signal_provenance') == 'verified_saved_history'
                and row.get('contract_identity_key') is not None
            ]
            if not positive_oi_rows:
                notes.append(
                    f'{label} surface has no positive open interest in the current snapshot; '
                    'treat OI concentration signals as unavailable'
                )

            valid_iv_rows = [row for row in rows if row.get('market_iv') is not None and row.get('market_iv') > 0]
            if not valid_iv_rows:
                notes.append(
                    f'{label} surface is missing per-strike market IV in the current snapshot; '
                    'IV gap and model drift may be reference-only'
                )
        return notes

    def _select_focus_rows(
        self,
        rows: List[Dict[str, Any]],
        atm_idx: int,
        nearby_strikes: int,
        top_oi: int,
    ) -> List[Dict[str, Any]]:
        selected: Dict[float, Dict[str, Any]] = {}

        start_idx = max(0, atm_idx - max(0, nearby_strikes))
        end_idx = min(len(rows), atm_idx + max(0, nearby_strikes) + 1)
        for row in rows[start_idx:end_idx]:
            selected[row['strike']] = self._with_selection_reason(row, 'near_atm')

        positive_oi_rows = [
            row for row in rows if (row.get('open_interest') or 0.0) > 0
        ]
        positive_oi_rows.sort(
            key=lambda item: (
                item.get('open_interest') or 0.0,
                -(item.get('distance_from_spot') or 0.0),
            ),
            reverse=True,
        )

        for row in positive_oi_rows[: max(0, top_oi)]:
            existing = selected.get(row['strike'])
            if existing is None:
                selected[row['strike']] = self._with_selection_reason(row, 'top_open_interest')
            else:
                existing['selection_reasons'] = sorted(
                    set(existing.get('selection_reasons', []) + ['top_open_interest'])
                )

        return [selected[strike] for strike in sorted(selected)]

    def _summarize_top_open_interest(self, rows: List[Dict[str, Any]], top_oi: int) -> List[Dict[str, Any]]:
        positive_oi_rows = [row for row in rows if (row.get('open_interest') or 0.0) > 0]
        positive_oi_rows.sort(key=lambda item: item.get('open_interest') or 0.0, reverse=True)

        summary: List[Dict[str, Any]] = []
        for row in positive_oi_rows[: max(0, top_oi)]:
            summary.append(
                {
                    'contract_identity_key': row.get('contract_identity_key'),
                    'contract_identity': row.get('contract_identity'),
                    'strike': row['strike'],
                    'open_interest': self._round_or_none(row.get('open_interest'), 0),
                    'open_interest_as_of': row.get('open_interest_as_of'),
                    'open_interest_as_of_source': row.get('open_interest_as_of_source'),
                    'open_interest_observed_at': row.get('open_interest_observed_at'),
                    'quote_observed_at': row.get('quote_observed_at'),
                    'quote_condition': row.get('quote_condition'),
                    'quote_provenance': row.get('quote_provenance'),
                    'oi_signal_provenance': row.get('oi_signal_provenance'),
                    'oi_share_percent': self._round_or_none(row.get('oi_share_percent'), 4),
                    'oi_zscore': self._round_or_none(row.get('oi_zscore'), 4),
                    'oi_local_ratio': self._round_or_none(row.get('oi_local_ratio'), 4),
                    'flags': list(row.get('flags') or []),
                }
            )
        return summary

    def _summarize_top_changes(self, rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        changed_rows = []
        for row in rows:
            change = row.get('change') or {}
            if not change:
                continue

            score = max(
                abs(change.get('oi_change') or 0.0),
                abs(change.get('market_price_change') or 0.0) * 100.0,
                abs(change.get('iv_change_percent_points') or 0.0) * 50.0,
            )
            if score <= 0:
                continue
            changed_rows.append((score, row))

        changed_rows.sort(key=lambda item: item[0], reverse=True)

        summary: List[Dict[str, Any]] = []
        for _, row in changed_rows[:5]:
            change = row.get('change') or {}
            summary.append(
                {
                    'contract_identity_key': row.get('contract_identity_key'),
                    'contract_identity': row.get('contract_identity'),
                    'strike': row['strike'],
                    'oi_change': self._round_or_none(change.get('oi_change'), 0),
                    'oi_change_ratio': self._round_or_none(change.get('oi_change_ratio'), 4),
                    'open_interest_as_of': row.get('open_interest_as_of'),
                    'open_interest_as_of_source': row.get('open_interest_as_of_source'),
                    'open_interest_observed_at': row.get('open_interest_observed_at'),
                    'quote_observed_at': row.get('quote_observed_at'),
                    'quote_condition': row.get('quote_condition'),
                    'quote_provenance': row.get('quote_provenance'),
                    'oi_signal_provenance': row.get('oi_signal_provenance'),
                    'market_price_change': self._round_or_none(change.get('market_price_change'), 4),
                    'iv_change_percent_points': self._round_or_none(change.get('iv_change_percent_points'), 4),
                    'flags': list(change.get('flags') or []),
                }
            )
        return summary

    def _build_surface_flags(self, row: Dict[str, Any]) -> List[str]:
        flags: List[str] = []

        oi_share_percent = row.get('oi_share_percent')
        oi_zscore = row.get('oi_zscore')
        oi_local_ratio = row.get('oi_local_ratio')
        if (
            (oi_share_percent is not None and oi_share_percent / 100.0 >= self.OI_CONCENTRATION_SHARE)
            or (oi_zscore is not None and oi_zscore >= self.OI_CONCENTRATION_ZSCORE)
            or (oi_local_ratio is not None and oi_local_ratio >= self.OI_LOCAL_RATIO)
        ):
            flags.append('oi_concentration')

        volume_oi_ratio = row.get('volume_oi_ratio')
        if volume_oi_ratio is not None and volume_oi_ratio >= 0.5:
            flags.append('volume_vs_oi_elevated')

        iv_gap_pp = row.get('iv_gap_percent_points')
        if iv_gap_pp is not None and abs(iv_gap_pp) >= self.MIN_IV_GAP_PP:
            flags.append('iv_gap_large')

        model_drift = row.get('model_price_drift')
        market_price = row.get('market_price')
        if (
            model_drift is not None
            and market_price is not None
            and abs(model_drift) >= max(self.MIN_MODEL_DRIFT_ABS, abs(market_price) * self.MIN_MODEL_DRIFT_RATIO)
        ):
            flags.append('reference_price_gap')

        spread = row.get('spread')
        mid_price = row.get('mid_price')
        if (
            spread is not None
            and mid_price is not None
            and mid_price > 0
            and spread / mid_price >= 0.20
        ):
            flags.append('wide_spread')

        return flags

    def _build_change_payload(
        self,
        current_row: Dict[str, Any],
        previous_row: Optional[Dict[str, Any]],
        allow_oi_change: bool,
        allow_iv_change: bool,
    ) -> Dict[str, Any]:
        if previous_row is None:
            return {}

        current_oi = current_row.get('open_interest')
        previous_oi = previous_row.get('open_interest')
        oi_change = None
        oi_change_ratio = None
        if allow_oi_change and current_oi is not None and previous_oi is not None:
            oi_change = current_oi - previous_oi
            if previous_oi > 0:
                oi_change_ratio = oi_change / previous_oi
            elif current_oi > 0:
                oi_change_ratio = 1.0
            else:
                oi_change_ratio = 0.0

        current_market = current_row.get('market_price')
        previous_market = previous_row.get('market_price')
        market_price_change = (
            current_market - previous_market
            if current_market is not None and previous_market is not None
            else None
        )

        current_iv = current_row.get('market_iv')
        previous_iv = previous_row.get('market_iv')
        iv_change_pp = (
            (current_iv - previous_iv) * 100.0
            if allow_iv_change and current_iv is not None and previous_iv is not None
            else None
        )

        flags: List[str] = []
        if oi_change is not None and oi_change_ratio is not None:
            if oi_change >= self.MIN_OI_CHANGE and oi_change_ratio >= self.MIN_OI_CHANGE_RATIO:
                flags.append('oi_build')
            elif oi_change <= -self.MIN_OI_CHANGE and oi_change_ratio <= -self.MIN_OI_CHANGE_RATIO:
                flags.append('oi_unwind')

        if (
            market_price_change is not None
            and previous_market is not None
            and abs(market_price_change) >= max(self.MIN_MODEL_DRIFT_ABS, abs(previous_market) * self.MIN_MODEL_DRIFT_RATIO)
        ):
            flags.append('repriced')

        if iv_change_pp is not None and abs(iv_change_pp) >= self.MIN_IV_GAP_PP:
            flags.append('iv_repriced')

        return {
            'previous_open_interest': self._round_or_none(previous_oi, 4),
            'oi_change': self._round_or_none(oi_change, 4),
            'oi_change_ratio': self._round_or_none(oi_change_ratio, 4),
            'oi_change_status': 'available' if oi_change is not None else 'no_oi_history',
            'oi_change_reason': None if oi_change is not None else 'no_oi_history',
            'previous_market_price': self._round_or_none(previous_market, 4),
            'market_price_change': self._round_or_none(market_price_change, 4),
            'previous_iv_percent': self._round_or_none(previous_iv * 100.0 if previous_iv is not None else None, 4),
            'iv_change_percent_points': self._round_or_none(iv_change_pp, 4),
            'flags': flags,
        }

    def _build_unusual_activity(
        self,
        current_calls: List[Dict[str, Any]],
        current_puts: List[Dict[str, Any]],
        previous_calls: List[Dict[str, Any]],
        previous_puts: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        call_pairs = self._matched_unique_strike_rows(current_calls, previous_calls)
        put_pairs = self._matched_unique_strike_rows(current_puts, previous_puts)
        if not call_pairs and not put_pairs:
            return {
                'calls': [],
                'puts': [],
                'oi_change_status': 'no_oi_history',
                'oi_change_reason': 'no_oi_history',
            }

        matched_previous_calls = [pair[1] for pair in call_pairs]
        matched_previous_puts = [pair[1] for pair in put_pairs]
        current_calls_df = pd.DataFrame(self._to_uoa_rows(current_calls))
        current_puts_df = pd.DataFrame(self._to_uoa_rows(current_puts))
        history_payload = {
            'calls': self._to_uoa_rows(matched_previous_calls),
            'puts': self._to_uoa_rows(matched_previous_puts),
        }
        current_sources = [
            row.get('open_interest_as_of_source')
            for row in (*current_calls, *current_puts)
            if row.get('open_interest_as_of_source')
        ]
        previous_sources = [
            row.get('open_interest_as_of_source')
            for row in (*matched_previous_calls, *matched_previous_puts)
            if row.get('open_interest_as_of_source')
        ]
        if current_sources:
            history_payload['open_interest_as_of_source'] = current_sources[0]
        elif previous_sources:
            history_payload['open_interest_as_of_source'] = previous_sources[0]

        result = self.unusual_activity_analyzer.analyze_chain(
            current_calls_df,
            current_puts_df,
            historical_data=history_payload,
        )
        return {
            'calls': [signal.to_dict() if hasattr(signal, 'to_dict') else signal for signal in result.get('calls', [])[:5]],
            'puts': [signal.to_dict() if hasattr(signal, 'to_dict') else signal for signal in result.get('puts', [])[:5]],
            'oi_change_status': result.get('oi_change_status', 'no_oi_history'),
            'oi_change_reason': result.get('oi_change_reason', 'no_oi_history'),
        }

    def _to_uoa_rows(self, rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        payload = []
        for row in rows:
            payload.append(
                {
                    'ticker': row.get('ticker'),
                    'expiration': row.get('expiration'),
                    'right': row.get('right'),
                    'tradingClass': row.get('tradingClass'),
                    'currency': row.get('currency'),
                    'strike': row.get('strike'),
                    'volume': row.get('volume'),
                    'openInterest': row.get('open_interest'),
                    'lastPrice': row.get('last_price') or row.get('market_price'),
                    'contract_multiplier': row.get('multiplier'),
                    'is_adjusted': row.get('is_adjusted'),
                    'deliverable': row.get('deliverable'),
                    'deliverable_status': row.get('deliverable_status'),
                    'underlying_shares_per_contract': row.get('underlying_shares_per_contract'),
                    'contract_identity_key': row.get('contract_identity_key'),
                    'contract_identity': row.get('contract_identity'),
                    'open_interest_as_of': row.get('open_interest_as_of'),
                    'open_interest_as_of_source': row.get('open_interest_as_of_source'),
                    'open_interest_observed_at': row.get('open_interest_observed_at'),
                    'source_timestamp': row.get('source_timestamp'),
                    'observed_at': row.get('observed_at'),
                    'quote_observed_at': row.get('quote_observed_at'),
                    'exchange': row.get('exchange'),
                    'primaryExchange': row.get('primaryExchange'),
                    'bid_exchange': row.get('bid_exchange'),
                    'ask_exchange': row.get('ask_exchange'),
                    'quote_condition': row.get('quote_condition'),
                    'quote_condition_source': row.get('quote_condition_source'),
                    'quote_condition_available': row.get('quote_condition_available'),
                    'quote_condition_status': row.get('quote_condition_status'),
                    'quote_provenance': row.get('quote_provenance'),
                    'oi_signal_provenance': row.get('oi_signal_provenance'),
                }
            )
        return payload

    @classmethod
    def _matched_unique_strike_rows(
        cls,
        current_rows: List[Dict[str, Any]],
        previous_rows: List[Dict[str, Any]],
    ) -> List[Tuple[Dict[str, Any], Dict[str, Any]]]:
        previous_lookup = cls._unique_identity_lookup(previous_rows)
        current_lookup = cls._unique_identity_lookup(current_rows)
        pairs = [
            (current, previous_lookup[key])
            for key, current in current_lookup.items()
            if key in previous_lookup
            and cls._contract_terms_compatible(current, previous_lookup[key])
        ]
        current_strike_counts: Dict[float, int] = {}
        previous_strike_counts: Dict[float, int] = {}
        for current, previous in pairs:
            current_strike_counts[current['strike']] = current_strike_counts.get(current['strike'], 0) + 1
            previous_strike_counts[previous['strike']] = previous_strike_counts.get(previous['strike'], 0) + 1
        return [
            (current, previous)
            for current, previous in pairs
            if current['strike'] == previous['strike']
            and current_strike_counts[current['strike']] == 1
            and previous_strike_counts[previous['strike']] == 1
        ]

    @staticmethod
    def _contract_terms_compatible(
        current: Dict[str, Any],
        previous: Dict[str, Any],
    ) -> bool:
        current_identity = current.get('contract_identity')
        previous_identity = previous.get('contract_identity')
        current_identity = current_identity if isinstance(current_identity, dict) else {}
        previous_identity = previous_identity if isinstance(previous_identity, dict) else {}
        aliases = (
            ('ticker', 'symbol'),
            ('expiration', 'expiry'),
            ('right', 'option_type'),
            ('strike',),
            ('tradingClass', 'trading_class'),
            ('currency',),
            ('multiplier', 'contract_multiplier'),
            ('is_adjusted', 'adjusted'),
            ('deliverable', 'deliverables', 'underlying_deliverable'),
            ('underlying_shares_per_contract',),
        )
        for names in aliases:
            left = next(
                (source.get(name) for source in (current, current_identity) for name in names if source.get(name) is not None),
                None,
            )
            right = next(
                (source.get(name) for source in (previous, previous_identity) for name in names if source.get(name) is not None),
                None,
            )
            if left is not None and right is not None and str(left) != str(right):
                return False
        return True

    def _compute_local_oi_ratio(
        self,
        rows: List[Dict[str, Any]],
        idx: int,
        oi_mean: float,
    ) -> Optional[float]:
        neighbors: List[float] = []
        for neighbor_idx in (idx - 1, idx + 1):
            if 0 <= neighbor_idx < len(rows):
                neighbor = rows[neighbor_idx]
                neighbor_oi = neighbor.get('open_interest')
                if (
                    neighbor.get('oi_signal_provenance') == 'verified_saved_history'
                    and neighbor.get('contract_identity_key') is not None
                    and neighbor_oi is not None
                    and neighbor_oi > 0
                ):
                    neighbors.append(neighbor_oi)

        baseline = statistics.fmean(neighbors) if neighbors else oi_mean
        current_oi = rows[idx].get('open_interest')
        if baseline is None or baseline <= 0 or current_oi is None:
            return None
        return current_oi / baseline

    @staticmethod
    def _find_repo_root(current_report_path: Path) -> Path:
        for parent in current_report_path.parents:
            if parent.name.lower() == 'output' and parent.parent:
                return parent.parent
        return current_report_path.parents[0]

    @staticmethod
    def _normalize_history_path(repo_root: Path, file_path: Any) -> Optional[Path]:
        if not file_path:
            return None

        normalized_text = str(file_path).replace('\\', os.sep)
        path = Path(normalized_text)
        if not path.is_absolute():
            path = repo_root / path
        return path.resolve(strict=False)

    @staticmethod
    def _compute_mid_price(bid: Optional[float], ask: Optional[float]) -> Optional[float]:
        if bid is None or ask is None:
            return None
        if bid <= 0 and ask <= 0:
            return None
        return (bid + ask) / 2.0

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

    @staticmethod
    def _black_scholes_price(
        stock_price: float,
        strike_price: float,
        risk_free_rate: float,
        time_to_expiration: float,
        volatility: float,
        option_type: str,
        dividend_yield: float = 0.0,
    ) -> float:
        if stock_price <= 0 or strike_price <= 0:
            return 0.0

        if time_to_expiration <= 0 or volatility <= 0:
            forward_stock = stock_price * math.exp(-dividend_yield * max(time_to_expiration, 0.0))
            discounted_strike = strike_price * math.exp(-risk_free_rate * max(time_to_expiration, 0.0))
            if option_type == 'call':
                return max(forward_stock - discounted_strike, 0.0)
            return max(discounted_strike - forward_stock, 0.0)

        sqrt_t = math.sqrt(time_to_expiration)
        adjusted_stock = stock_price * math.exp(-dividend_yield * time_to_expiration)
        d1 = (
            math.log(adjusted_stock / strike_price)
            + (risk_free_rate + 0.5 * volatility * volatility) * time_to_expiration
        ) / (volatility * sqrt_t)
        d2 = d1 - volatility * sqrt_t
        discount = math.exp(-risk_free_rate * time_to_expiration)

        if option_type == 'call':
            return adjusted_stock * StrikeSurfaceAnalyzer._normal_cdf(d1) - strike_price * discount * StrikeSurfaceAnalyzer._normal_cdf(d2)
        return strike_price * discount * StrikeSurfaceAnalyzer._normal_cdf(-d2) - adjusted_stock * StrikeSurfaceAnalyzer._normal_cdf(-d1)

    @staticmethod
    def _normal_cdf(value: float) -> float:
        return 0.5 * (1.0 + math.erf(value / math.sqrt(2.0)))

    @staticmethod
    def _normalize_ratio(value: Any) -> Optional[float]:
        normalized = StrikeSurfaceAnalyzer._safe_float(value)
        if normalized is None:
            return None
        if abs(normalized) > 1.0:
            return normalized / 100.0
        return normalized

    @staticmethod
    def _safe_float(value: Any) -> Optional[float]:
        if value is None:
            return None
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        if math.isnan(number) or math.isinf(number):
            return None
        return number

    @staticmethod
    def _round_or_none(value: Optional[float], digits: int) -> Optional[float]:
        if value is None:
            return None
        return round(float(value), digits)

    @staticmethod
    def _with_selection_reason(row: Dict[str, Any], reason: str) -> Dict[str, Any]:
        cloned = dict(row)
        cloned['selection_reasons'] = sorted(set(list(cloned.get('selection_reasons', [])) + [reason]))
        return cloned

    @staticmethod
    def _display_number(value: Any, digits: int = 2) -> str:
        if value is None:
            return 'n/a'
        try:
            return f"{float(value):.{digits}f}"
        except (TypeError, ValueError):
            return str(value)
