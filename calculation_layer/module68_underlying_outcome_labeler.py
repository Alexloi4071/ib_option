"""Module 68: underlying-price based outcome labeling helpers."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Callable, Dict, Optional, Tuple

from calculation_layer.module64_meta_labeler import MetaLabeler


PriceProvider = Callable[[str, str, int], Optional[Dict[str, Any]]]


class UnderlyingOutcomeLabeler:
    """Create labels from underlying entry/exit prices.

    This is a low-complexity labeler for early validation.  It does not replay
    option prices, spreads, assignment, or multi-leg payoff.  The label method
    explicitly records that limitation.
    """

    def __init__(self, price_provider: Optional[PriceProvider] = None) -> None:
        self.price_provider = price_provider

    def label_record(
        self,
        feature_record: Dict[str, Any],
        *,
        horizon_trading_days: int = 3,
        label_timestamp: Optional[str] = None,
    ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        if not isinstance(feature_record, dict):
            raise ValueError("feature_record must be a dictionary")
        if self.price_provider is None:
            raise ValueError("price_provider is required for underlying outcome labeling")

        ticker = str(feature_record.get("ticker") or "").upper()
        analysis_timestamp = str(feature_record.get("analysis_timestamp") or "")
        prices = self.price_provider(ticker, analysis_timestamp, int(horizon_trading_days))
        if not prices:
            return feature_record, {
                "status": "unavailable",
                "reason": "price provider returned no entry/exit prices",
            }

        entry = self._safe_float(prices.get("entry_price"))
        exit_px = self._safe_float(prices.get("exit_price"))
        if entry is None or exit_px is None:
            return feature_record, {
                "status": "unavailable",
                "reason": "entry or exit price is missing",
            }

        labeled = MetaLabeler.label_record(
            feature_record,
            entry_price=entry,
            exit_price=exit_px,
            entry_underlying_price=entry,
            exit_underlying_price=exit_px,
            max_price=self._safe_float(prices.get("max_price")),
            min_price=self._safe_float(prices.get("min_price")),
            label_method="auto_underlying",
            label_confidence="medium",
            horizon_trading_days=int(horizon_trading_days),
            entry_price_basis=str(prices.get("entry_price_basis") or "underlying_close"),
            exit_price_basis=str(prices.get("exit_price_basis") or "underlying_close"),
            expiry_quality=str(prices.get("expiry_quality") or "unknown"),
            label_timestamp=label_timestamp or datetime.now().isoformat(),
            notes=[
                "Auto label uses underlying prices only; option quote/slippage/assignment are not replayed.",
            ],
        )
        return labeled, {"status": "labeled", "ticker": ticker}

    @staticmethod
    def _safe_float(value: Any) -> Optional[float]:
        if value in (None, ""):
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None
