"""G-04 read-only order-submission traps and smoke preflight checks."""

from __future__ import annotations

import ast
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from calculation_layer.manual_review_audit import create_review_record
from calculation_layer.paper_snapshot_collector import collect_paper_snapshot
from data_layer.ibkr_client import IBKRClient, resolve_ibkr_connection_target
from _g04_order_safety import MarginReadOnlyFakeIB, ReadOnlyFakeIB


REPO_ROOT = Path(__file__).resolve().parents[1]


def _production_python_files():
    excluded = {"tests", "output", "__pycache__", ".git", "option"}
    for path in REPO_ROOT.rglob("*.py"):
        parts = path.relative_to(REPO_ROOT).parts
        if any(
            part in excluded or part.startswith('.venv') or part.startswith('venv')
            for part in parts
        ):
            continue
        yield path


def _forbidden_order_calls(path: Path):
    tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
    forbidden = {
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
    calls = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        if node.func.attr in forbidden:
            calls.append((node.func.attr, node.lineno))
    return calls


def test_production_code_has_no_order_submission_or_order_mutation_calls():
    violations = {
        str(path.relative_to(REPO_ROOT)): _forbidden_order_calls(path)
        for path in _production_python_files()
        if _forbidden_order_calls(path)
    }
    assert violations == {}, json.dumps(violations, ensure_ascii=False)


def test_static_trap_rejects_a_new_place_order_call(tmp_path):
    candidate = tmp_path / "future_order_path.py"
    candidate.write_text("ib.placeOrder(contract, order)\n", encoding="utf-8")
    assert _forbidden_order_calls(candidate) == [("placeOrder", 1)]


@pytest.mark.parametrize(
    "method",
    sorted(ReadOnlyFakeIB.FORBIDDEN_METHODS),
)
def test_shared_fake_traps_every_forbidden_ibkr_method(method):
    fake = ReadOnlyFakeIB()
    with pytest.raises(AssertionError, match="forbidden IBKR method"):
        getattr(fake, method)()
    assert fake.forbidden_calls == [method]


def test_margin_path_uses_shared_fake_and_allows_only_what_if_and_market_data_cleanup():
    fake = MarginReadOnlyFakeIB(connected=True)
    client = IBKRClient.__new__(IBKRClient)
    client.ib = fake
    client.is_connected = lambda: True
    client.account_id = "DU1"
    result = client.get_margin_what_if(
        {
            "ticker": "AAPL",
            "expiration": "2026-12-18",
            "strike": 100,
            "right": "C",
            "strategy": "long_call",
            "ask": 2.0,
            "quantity": 1,
            "side": "BUY",
            "security_type": "OPT",
            "order_type": "MARKET",
            "conId": 1234,
            "account_id": "DU1",
            "currency": "USD",
        }
    )
    assert result["read_only"] is True
    assert result["order_submitted"] is False
    assert result["status"] == "available"
    assert fake.forbidden_calls == []


def test_scanner_evidence_rank_paper_and_review_paths_are_read_only():
    """Exercise the shared fake at every G-04 boundary without a Gateway."""
    fake = ReadOnlyFakeIB()

    # Scanner and ranking paths carry an IB object but never need order APIs.
    from scanner_service import ScannerService

    scanner = ScannerService.__new__(ScannerService)
    scanner.ib = fake
    scanner.latest_cross_ticker_rankings = None
    scanner.finviz = None
    scanner.latest_scan_diagnostics = {}
    scanner.run_cross_ticker_rank_scan(
        SimpleNamespace(), screening_results=[], expirations=["2026-12-18"]
    )

    # Evidence collection and Paper snapshots have no order route.  Inject the
    # same fake through a client wrapper so an accidental order call in the
    # quality probe fails immediately.
    from scripts.probe_rth_option_quality import collect_connected_quality

    evidence_client = SimpleNamespace(
        ib=fake,
        get_market_data_type=lambda: {"data_type": "Live", "code": 1},
        is_rth=lambda: True,
    )
    evidence = collect_connected_quality(
        evidence_client,
        {"ranked": [], "snapshots": {}, "ibkr_context": {}},
        tickers=[],
    )
    assert evidence["read_only"] is True
    assert evidence["order_submitted"] is False

    # Paper snapshots have no order route.  Keep the same fake alive while the
    # snapshot and review objects are created to cover both boundaries.
    snapshot = collect_paper_snapshot(
        ticker="AAPL", quote={"bid": 1.0}, analysis_id="g04-paper"
    )
    review = create_review_record({"strategy": "long_call"})
    assert snapshot["read_only"] is True
    assert snapshot["order_submitted"] is False
    assert review["status"] == "pending_review"
    assert fake.forbidden_calls == []


def test_paper_target_is_explicit_and_readonly_before_connection():
    target = resolve_ibkr_connection_target(mode="paper", host="127.0.0.1", port=4002)
    assert target["mode"] == "paper"
    assert target["host"] == "127.0.0.1"
    assert target["port"] == 4002

    fake = MarginReadOnlyFakeIB(connected=False)
    client = IBKRClient(
        mode="paper",
        host=target["host"],
        port=target["port"],
        client_id=1998,
        ib_instance=fake,
    )
    assert client.mode == "paper"
    assert client.host == target["host"]
    assert client.port == target["port"]
    assert fake.calls == []


def test_smoke_rejects_live_before_client_construction(monkeypatch):
    from test_full_analysis_smoke_test import _resolve_paper_smoke_target

    with pytest.raises(AssertionError, match="IBKR_SMOKE_MODE=paper"):
        _resolve_paper_smoke_target({
            "IBKR_SMOKE_MODE": "live",
            "IBKR_SMOKE_HOST": "127.0.0.1",
            "IBKR_SMOKE_PORT": "4001",
        })


def test_smoke_rejects_unknown_port_before_client_construction(monkeypatch):
    from test_full_analysis_smoke_test import _resolve_paper_smoke_target

    monkeypatch.delenv("IBKR_PORT_PAPER", raising=False)
    with pytest.raises(AssertionError, match="unknown Paper Gateway port"):
        _resolve_paper_smoke_target({
            "IBKR_SMOKE_MODE": "paper",
            "IBKR_SMOKE_HOST": "127.0.0.1",
            "IBKR_SMOKE_PORT": "4999",
        })

