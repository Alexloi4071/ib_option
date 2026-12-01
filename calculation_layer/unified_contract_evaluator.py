"""Unified single-leg option contract evaluation.

This module is deliberately data-source agnostic. Callers provide the normalized
contract quote and any already-computed Greeks; the evaluator performs only
deterministic contract math.
"""

from dataclasses import dataclass, field
from utils.options_calendar import theta_basis_metadata
from datetime import datetime, timezone
from math import isfinite
from typing import Any, Dict, Mapping, Optional


STRATEGIES = {"long_call", "long_put", "short_call", "short_put"}


@dataclass(frozen=True)
class ContractInput:
    """Normalized quote inputs; vega is USD/share per volatility point.

    ``iv`` and ``iv_shift`` are decimal volatility (0.25 is 25%, and a
    0.01 shift is one percentage point). Contract count does not change the
    meaning of per-share or per-contract amounts.
    """
    strategy: str
    strike: float
    entry_premium: float
    underlying_price: float
    current_option_price: Optional[float] = None
    contracts: int = 1
    multiplier: Optional[int] = None
    bid: Optional[float] = None
    ask: Optional[float] = None
    greeks: Mapping[str, Any] = field(default_factory=dict)
    iv: Optional[float] = None
    iv_shift: float = 0.01
    liquidity: Mapping[str, Any] = field(default_factory=dict)
    data_quality: Optional[str] = None
    expiration: Optional[str] = None


class UnifiedContractEvaluator:
    """Evaluate normalized long/short call and put contracts."""

    def evaluate(self, contract: ContractInput | Mapping[str, Any]) -> Dict[str, Any]:
        item = self._coerce(contract)
        self._validate(item)
        strategy = item.strategy
        is_call = strategy.endswith("call")
        is_long = strategy.startswith("long")
        sign = 1.0 if is_long else -1.0

        intrinsic = max(item.underlying_price - item.strike, 0.0) if is_call else max(item.strike - item.underlying_price, 0.0)
        payoff = sign * (intrinsic - item.entry_premium)
        breakeven = item.strike + item.entry_premium if is_call else item.strike - item.entry_premium
        max_profit, max_loss = self._limits(item, is_call, is_long)

        mtm = None
        if item.current_option_price is not None:
            mtm = sign * (item.current_option_price - item.entry_premium)

        quote_spread = None
        spread_pct = None
        if item.bid is not None and item.ask is not None:
            quote_spread = item.ask - item.bid
            mid = (item.ask + item.bid) / 2.0
            spread_pct = quote_spread / mid if mid > 0 else None

        greeks = self._signed_greeks(item.greeks, sign)
        greeks.update(theta_basis_metadata(item.greeks))
        iv_sensitivity = None
        if greeks.get("vega") is not None:
            # Published/local and normalized IBKR vega are per one percentage
            # point, whereas iv_shift is a decimal change. Convert exactly once.
            shift_points = item.iv_shift * 100.0
            per_share = greeks["vega"] * shift_points
            per_contract = per_share * item.multiplier
            iv_sensitivity = {
                "iv_shift": item.iv_shift,
                "iv_shift_unit": "decimal_volatility",
                "iv_shift_percentage_points": shift_points,
                "vega_unit": "USD per share per volatility point",
                "approximation": "first_order_vega",
                "estimated_pnl_per_share": per_share,
                "estimated_pnl_contract": per_contract,
                "estimated_pnl_total": per_contract * item.contracts,
            }

        total_scale = item.contracts * item.multiplier
        quality = self._infer_quality(item, quote_spread)
        if quality != "invalid" and item.data_quality:
            quality = item.data_quality
        result = {
            "status": "priced",
            "strategy": strategy,
            "option_type": "call" if is_call else "put",
            "side": "long" if is_long else "short",
            "strike": item.strike,
            "entry_premium": item.entry_premium,
            "underlying_price": item.underlying_price,
            "intrinsic_value": intrinsic,
            "breakeven": breakeven,
            "payoff_at_underlying": payoff,
            "payoff_at_underlying_total": payoff * total_scale,
            "mark_to_market_pnl": mtm,
            "mark_to_market_pnl_total": mtm * total_scale if mtm is not None else None,
            "max_profit": max_profit,
            "max_loss": max_loss,
            "max_profit_total": max_profit * total_scale if max_profit is not None else None,
            "max_loss_total": max_loss * total_scale if max_loss is not None else None,
            "contracts": item.contracts,
            "multiplier": item.multiplier,
            "greeks": greeks,
            "iv": item.iv,
            "iv_sensitivity": iv_sensitivity,
            "spread_cost": {
                "absolute": quote_spread,
                "relative": spread_pct,
                "entry_basis": "ask" if is_long else "bid",
            },
            "liquidity": dict(item.liquidity),
            "data_quality": quality,
            "expiration": item.expiration,
            "evaluated_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        }
        return result

    @staticmethod
    def _coerce(value: ContractInput | Mapping[str, Any]) -> ContractInput:
        if isinstance(value, ContractInput):
            return value
        if not isinstance(value, Mapping):
            raise TypeError("contract must be ContractInput or a mapping")
        aliases = dict(value)
        aliases.setdefault("strike", aliases.get("strike_price"))
        aliases.setdefault("entry_premium", aliases.get("premium", aliases.get("option_premium")))
        aliases.setdefault("underlying_price", aliases.get("stock_price", aliases.get("current_stock_price")))
        aliases.setdefault("current_option_price", aliases.get("mark_price"))
        aliases.setdefault("contracts", aliases.get("num_contracts", 1))
        aliases.setdefault("greeks", aliases.get("option_greeks", {}))
        return ContractInput(**{k: aliases[k] for k in ContractInput.__dataclass_fields__ if k in aliases})

    @staticmethod
    def _validate(item: ContractInput) -> None:
        if item.strategy not in STRATEGIES:
            raise ValueError(f"unsupported strategy: {item.strategy}")
        for name in ("strike", "entry_premium", "underlying_price"):
            value = getattr(item, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(float(value)) or value <= 0:
                raise ValueError(f"{name} must be a finite positive number")
        for name in ("current_option_price", "bid", "ask", "iv"):
            value = getattr(item, name)
            if value is not None and (
                isinstance(value, bool) or not isinstance(value, (int, float))
                or not isfinite(float(value)) or value < 0
            ):
                raise ValueError(f"{name} must be a finite nonnegative number")
        if isinstance(item.iv_shift, bool) or not isinstance(item.iv_shift, (int, float)) or not isfinite(float(item.iv_shift)):
            raise ValueError("iv_shift must be finite decimal volatility")
        if not isinstance(item.contracts, int) or isinstance(item.contracts, bool) or item.contracts <= 0:
            raise ValueError("contracts must be a positive integer")
        if not isinstance(item.multiplier, int) or isinstance(item.multiplier, bool) or item.multiplier <= 0:
            raise ValueError("multiplier must be explicitly provided as a positive integer")
        if not isinstance(item.greeks, Mapping):
            raise ValueError("greeks must be a mapping")
        for name in ("delta", "gamma", "theta", "vega", "rho"):
            value = item.greeks.get(name)
            if value is None:
                continue
            try:
                valid = not isinstance(value, bool) and isfinite(float(value))
            except (TypeError, ValueError, OverflowError):
                valid = False
            if not valid:
                raise ValueError(f"{name} must be finite when provided")

    @staticmethod
    def _limits(item: ContractInput, is_call: bool, is_long: bool):
        if is_long and is_call:
            return None, item.entry_premium
        if is_long and not is_call:
            return max(0.0, item.strike - item.entry_premium), item.entry_premium
        if not is_long and is_call:
            return item.entry_premium, None
        return item.entry_premium, max(0.0, item.strike - item.entry_premium)

    @staticmethod
    def _signed_greeks(raw: Mapping[str, Any], sign: float) -> Dict[str, Optional[float]]:
        result: Dict[str, Optional[float]] = {}
        for name in ("delta", "gamma", "theta", "vega", "rho"):
            value = raw.get(name) if isinstance(raw, Mapping) else None
            if value is None:
                result[name] = None
            else:
                result[name] = float(value) * sign
        return result

    @staticmethod
    def _infer_quality(item: ContractInput, spread: Optional[float]) -> str:
        if item.bid is None or item.ask is None:
            return "partial"
        if spread is None or spread < 0 or item.ask <= 0:
            return "invalid"
        return "complete"


def evaluate_contract(contract: ContractInput | Mapping[str, Any]) -> Dict[str, Any]:
    """Convenience wrapper for callers that do not need an evaluator instance."""
    return UnifiedContractEvaluator().evaluate(contract)
