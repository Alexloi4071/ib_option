"""Shared read-only IBKR test double for the G-04 safety checks.

The production workflows are analysis and evidence collectors.  A test double
used by all G-04 paths must fail loudly if a future change reaches an order
submission, order cancellation, exercise, liquidation, or order modification
API.  ``cancelMktData`` remains available because it only releases a market
data subscription and is part of normal read-only cleanup.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any


class ReadOnlyFakeIB:
    """Minimal IB object that traps every order side effect."""

    FORBIDDEN_METHODS = frozenset(
        {
            "place" + "Order",
            "submit" + "Order",
            "exercise",
            "liquidation",
            "liquidate",
            "transmit",
            "cancel",
            "cancel" + "Order",
            "modify",
            "modify" + "Order",
        }
    )

    def __init__(self) -> None:
        self.connected = False
        self.calls: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []
        self.forbidden_calls: list[str] = []
        self.errorEvent = []

    def __getattr__(self, name: str):
        if name in self.FORBIDDEN_METHODS:
            def reject(*args: Any, **kwargs: Any):
                self.forbidden_calls.append(name)
                raise AssertionError(f"read-only analysis called forbidden IBKR method: {name}")

            return reject
        raise AttributeError(name)

    def isConnected(self) -> bool:
        return self.connected

    def connect(self, *args: Any, **kwargs: Any) -> None:
        self.calls.append(("connect", args, kwargs))
        self.connected = True

    def connectAsync(self, *args: Any, **kwargs: Any) -> None:
        self.calls.append(("connectAsync", args, kwargs))
        self.connected = True

    def disconnect(self) -> None:
        self.calls.append(("disconnect", (), {}))
        self.connected = False

    def cancelMktData(self, *args: Any, **kwargs: Any) -> None:
        self.calls.append(("cancelMktData", args, kwargs))


class MarginReadOnlyFakeIB(ReadOnlyFakeIB):
    """Read-only fake with the account and what-if methods used by margin tests."""

    def __init__(self, *, connected: bool = True) -> None:
        super().__init__()
        self.connected = connected

    def accountSummary(self):
        self.calls.append(("accountSummary", (), {}))
        return [SimpleNamespace(tag="AvailableFunds", value="1000", currency="USD", account="DU1")]

    def qualifyContracts(self, contract):
        if not getattr(contract, 'conId', None):
            contract.conId = 1234
        self.calls.append(("qualifyContracts", (contract,), {}))
        return [contract]

    def whatIfOrder(self, contract, order):
        self.calls.append(("whatIfOrder", (contract, order), {}))
        return SimpleNamespace(
            initMarginChange="100",
            maintMarginChange="100",
            equityWithLoanChange="-100",
            commission="1",
            maxCommission="1",
            minCommission="1",
        )

