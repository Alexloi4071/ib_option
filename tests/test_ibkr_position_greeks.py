from types import SimpleNamespace

from calculation_layer.portfolio_risk_evaluator import evaluate_portfolio_risk, normalize_ibkr_positions
from data_layer.ibkr_client import IBKRClient


def test_held_option_greeks_are_fetched_read_only_and_joined_by_conid():
    option = SimpleNamespace(conId=22, secType='OPT', currency='USD', multiplier='100')
    stock = SimpleNamespace(conId=33, secType='STK', currency='USD')
    positions = [
        SimpleNamespace(contract=option, position=2),
        SimpleNamespace(contract=stock, position=100),
    ]
    model = SimpleNamespace(delta=.45, gamma=.02, theta=-.08, vega=.14, rho=.03, impliedVol=.32)

    class FakeIB:
        def __init__(self):
            self.qualified = []
            self.snapshots = []
        def qualifyContracts(self, *contracts):
            self.qualified.extend(contracts)
            return list(contracts)
        def reqTickers(self, *contracts):
            self.snapshots.extend(contracts)
            return [SimpleNamespace(contract=option, modelGreeks=model)]

    client = IBKRClient.__new__(IBKRClient)
    client.ib = FakeIB()
    client._current_market_data_type = 2
    client.is_connected = lambda: True
    client.is_rth = lambda: False
    client.refresh_market_data_type = lambda: None
    captured = client.get_option_position_greeks(positions)
    normalized = normalize_ibkr_positions(positions, option_greeks_by_con_id=captured)

    assert list(captured) == ['22']
    assert captured['22']['greeks_source'] == 'ibkr_snapshot'
    assert captured['22']['market_data_type'] == 2
    assert captured['22']['outside_rth'] is True
    assert client.ib.qualified == [option]
    assert client.ib.snapshots == [option]
    assert normalized[0]['greeks']['delta'] == .45
    assert normalized[0]['greeks_source'] == 'ibkr_snapshot'
    assert normalized[0]['currency'] == 'USD'
    assert normalized[1]['greeks_source'] == 'unavailable'
    risk = evaluate_portfolio_risk(normalized)
    assert 'option_greeks_delayed_or_frozen' in risk['risk_warnings']
