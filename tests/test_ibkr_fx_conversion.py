from types import SimpleNamespace

import pytest

from data_layer.ibkr_client import IBKRClient
from scripts.probe_ibkr_fx_conversion import _position_identity


def _client_with_quotes(quotes):
    class FakeIB:
        def qualifyContracts(self, contract):
            return [contract]

        def reqMktData(self, contract, *args, **kwargs):
            return quotes.get(f"{contract.symbol}{contract.currency}")

        def ticker(self, contract):
            return quotes.get(f"{contract.symbol}{contract.currency}")

        def cancelMktData(self, contract):
            return None

        def sleep(self, seconds):
            return None

    client = IBKRClient.__new__(IBKRClient)
    client.ib = FakeIB()
    client._current_market_data_type = 1
    client.is_connected = lambda: True
    client.connect = lambda: True
    client.refresh_market_data_type = lambda: None
    client.is_rth = lambda: True
    return client


def test_fx_conversion_uses_two_sided_direct_quotes_and_preserves_provenance():
    client = _client_with_quotes({
        "USDHKD": SimpleNamespace(bid=7.79, ask=7.81, bidExchange="IDEALPRO", askExchange="IDEALPRO"),
        "JPYHKD": SimpleNamespace(bid=0.052, ask=0.054, bidExchange="IDEALPRO", askExchange="IDEALPRO"),
    })

    result = client.get_fx_conversion_context("HKD", ["USD", "JPY"], timeout=0.01)

    assert result["status"] == "available"
    assert result["rates"]["USD"] == pytest.approx(7.80)
    assert result["rates"]["JPY"] == pytest.approx(0.053)
    assert result["rate_metadata"]["USD"]["pair"] == "USDHKD"
    assert result["rate_metadata"]["USD"]["direction"] == "direct"
    assert result["provider_as_of_status"] == "unavailable"
    assert result["observed_at"]
    assert result["outside_rth"] is False


def test_fx_conversion_can_invert_a_two_sided_quote():
    client = _client_with_quotes({
        "HKDJPY": SimpleNamespace(bid=19.0, ask=21.0),
    })

    result = client.get_fx_conversion_context("HKD", ["JPY"], timeout=0.01)

    assert result["status"] == "available"
    assert result["rates"]["JPY"] == pytest.approx(1 / 20.0)
    assert result["rate_metadata"]["JPY"]["direction"] == "inverse"


def test_fx_conversion_does_not_request_unqualified_direct_pair():
    calls = []
    cancellations = []

    class FakeIB:
        def qualifyContracts(self, contract):
            pair = f"{contract.symbol}{contract.currency}"
            return [] if pair == "JPYHKD" else [contract]

        def reqMktData(self, contract, *args, **kwargs):
            pair = f"{contract.symbol}{contract.currency}"
            calls.append(pair)
            return SimpleNamespace(bid=19.0, ask=21.0)

        def ticker(self, contract):
            return SimpleNamespace(bid=19.0, ask=21.0)

        def cancelMktData(self, contract):
            cancellations.append(f"{contract.symbol}{contract.currency}")

        def sleep(self, seconds):
            return None

    client = IBKRClient.__new__(IBKRClient)
    client.ib = FakeIB()
    client._current_market_data_type = 1
    client.is_connected = lambda: True
    client.connect = lambda: True
    client.refresh_market_data_type = lambda: None
    client.is_rth = lambda: True

    result = client.get_fx_conversion_context("HKD", ["JPY"], timeout=0.01)

    assert result["status"] == "available"
    assert result["rate_metadata"]["JPY"]["pair"] == "HKDJPY"
    assert calls == ["HKDJPY"]
    assert cancellations == ["HKDJPY"]


def test_fx_conversion_rejects_last_only_or_missing_two_sided_quote():
    client = _client_with_quotes({
        "USDHKD": SimpleNamespace(last=7.8, bid=None, ask=None),
    })

    result = client.get_fx_conversion_context("HKD", ["USD"], timeout=0.01)

    assert result["status"] == "unavailable"
    assert result["missing_currencies"] == ["USD"]
    assert result["rates"] == {"HKD": 1.0}
    assert "fx_rate_missing:USD" in result["warnings"]


def test_position_inventory_contains_contract_identity_and_quantity_only():
    row = _position_identity({
        "symbol": "VZ", "security_type": "OPT", "quantity": 1,
        "expiration": "20261030", "strike": 45, "option_type": "C",
        "currency": "USD", "multiplier": 100, "con_id": 123,
        "average_cost": 2.5, "market_value": 250,
    })

    assert row == {
        "symbol": "VZ", "security_type": "OPT", "quantity": 1,
        "expiration": "20261030", "strike": 45, "option_type": "C",
        "currency": "USD", "multiplier": 100, "con_id": 123,
    }
