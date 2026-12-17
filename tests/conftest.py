import datetime as datetime_module
import sys
from copy import deepcopy
from datetime import date as DateType
from datetime import datetime as DateTimeType
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest


FROZEN_NOW = DateTimeType(2026, 1, 5, 10, 0, tzinfo=ZoneInfo('America/New_York'))


@pytest.fixture
def frozen_clock(monkeypatch, request):
    """Freeze project time readers at a test module's declared valuation time."""
    project_root = Path(__file__).resolve().parents[1]
    real_datetime = datetime_module.datetime
    real_date = datetime_module.date
    frozen_value = getattr(request.module, 'FROZEN_TEST_NOW', None)
    frozen_now = (
        DateTimeType.fromisoformat(frozen_value)
        if isinstance(frozen_value, str)
        else FROZEN_NOW
    )

    class TestDateTime(real_datetime):
        @classmethod
        def now(cls, tz=None):
            if tz is None:
                return frozen_now.replace(tzinfo=None)
            return frozen_now.astimezone(tz)

        @classmethod
        def utcnow(cls):
            return frozen_now.astimezone(ZoneInfo('UTC')).replace(tzinfo=None)

    class TestDate(real_date):
        @classmethod
        def today(cls):
            return frozen_now.date()

    for module in tuple(sys.modules.values()):
        module_path = getattr(module, '__file__', None)
        if not module_path:
            continue
        try:
            resolved_path = Path(module_path).resolve()
            resolved_path.relative_to(project_root)
        except (OSError, ValueError):
            continue
        if any(part.lower() in {'.venv', '.venv3135', 'venv', 'site-packages'} for part in resolved_path.parts):
            continue

        for name, value in tuple(vars(module).items()):
            if value is real_datetime:
                monkeypatch.setattr(module, name, TestDateTime)
            elif value is real_date:
                monkeypatch.setattr(module, name, TestDate)


@pytest.fixture
def synthetic_account_id() -> str:
    """Stable fabricated account identifier for offline report/margin fixtures."""
    return 'DU00000000'


@pytest.fixture
def attach_valid_joint_candidate():
    """Attach internally consistent contract evidence to a report fixture."""
    def attach(calculations, *, strategy, expiration, strike, bid, ask):
        right = "C" if strategy.endswith("call") else "P"
        multiplier = 100
        entry_basis = "ask" if strategy.startswith("long_") else "bid"
        entry_premium = ask if entry_basis == "ask" else bid
        identity = {
            "conId": 100000 + int(round(float(strike) * 10)),
            "right": right,
            "strike": float(strike),
            "expiration": expiration,
            "multiplier": multiplier,
            "currency": "USD",
        }
        candidate = {
            **identity,
            "strategy": strategy,
            "contract_identity": dict(identity),
            "bid": bid,
            "ask": ask,
            "entry_premium_per_share": entry_premium,
            "entry_price_source": entry_basis,
            "contract_multiplier": multiplier,
            "execution_gate": "pass",
            "execution_blockers": [],
            "execution_review_reasons": [],
            "joint_metrics": {
                "selection_blockers": [],
                "max_loss_per_contract": (
                    entry_premium * multiplier
                    if strategy.startswith("long_")
                    else None
                ),
                "max_profit_per_contract": None,
                "breakeven": (
                    float(strike) + entry_premium
                    if strategy == "long_call"
                    else float(strike) - entry_premium
                    if strategy == "long_put"
                    else None
                ),
                "capital_required_per_contract": (
                    entry_premium * multiplier
                    if strategy.startswith("long_")
                    else float(strike) * multiplier
                    if strategy == "short_put"
                    else None
                ),
            },
        }

        comparison = calculations.setdefault("option_candidate_comparison", {})
        comparison["status"] = "available"
        comparison.setdefault("candidates", []).append(deepcopy(candidate))
        comparison["joint_decision"] = {
            "action": "MODEL_PREFERENCE",
            "selection_scope": "joint_comparison",
            "selected_candidate": deepcopy(candidate),
        }

        module22 = calculations.setdefault("module22_optimal_strike", {})
        strategy_rows = module22.setdefault(strategy, {}).setdefault(
            "top_recommendations", []
        )
        strategy_rows.append({
            **identity,
            "bid": bid,
            "ask": ask,
            "bid_size": 10,
            "ask_size": 10,
            "multiplier": multiplier,
        })
        return candidate

    return attach
