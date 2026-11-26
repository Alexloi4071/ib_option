from types import SimpleNamespace

import data_layer.ibkr_client as ibkr_module


def _client_with_chain(monkeypatch, *, omit=None):
    strikes = [float(value) for value in range(40, 100)]
    contracts = []
    con_id = 1
    for strike in strikes:
        for right in ('C', 'P'):
            if omit == (strike, right):
                continue
            contract = SimpleNamespace(
                strike=strike,
                right=right,
                conId=con_id,
                localSymbol=f'TEST {right} {strike}',
                tradingClass='TEST',
                currency='USD',
                multiplier='100',
            )
            contracts.append(SimpleNamespace(contract=contract))
            con_id += 1

    chain = SimpleNamespace(expirations=['20261218'], strikes=strikes)

    class FakeIB:
        def __init__(self):
            self.contract_detail_requests = 0
            self.chain_definition_requests = 0

        def qualifyContracts(self, contract):
            contract.conId = 123

        def reqSecDefOptParams(self, *_args):
            self.chain_definition_requests += 1
            return [chain]

        def reqContractDetails(self, _contract):
            self.contract_detail_requests += 1
            return contracts

    monkeypatch.setattr(ibkr_module, 'Stock', lambda *args, **kwargs: SimpleNamespace(symbol=args[0], secType='STK', conId=0))
    monkeypatch.setattr(ibkr_module, 'Option', lambda *args, **kwargs: SimpleNamespace(**kwargs))

    client = ibkr_module.IBKRClient.__new__(ibkr_module.IBKRClient)
    client.ib = FakeIB()
    client.connected = True
    client.is_connected = lambda: True
    client._current_market_data_type = 1
    client._get_market_data_type_name = lambda: 'Live'
    client.is_rth = lambda: True
    client._option_contract_structure_cache = {}
    return client, strikes


def test_all_strike_chain_returns_all_listed_calls_and_puts_and_reuses_contract_details(monkeypatch):
    client, strikes = _client_with_chain(monkeypatch)

    assert client.get_option_expirations('test') == ['2026-12-18']
    first = client.get_option_chain('TEST', '2026-12-18', include_all_strikes=True)
    second = client.get_option_chain('TEST', '2026-12-18', include_all_strikes=True)

    assert len(first['calls']) == len(strikes)
    assert len(first['puts']) == len(strikes)
    assert first['strike_scope'] == 'all_available'
    assert first['contract_coverage']['full_strike_coverage'] is True
    assert first['contract_coverage']['listed_contract_count'] == 2 * len(strikes)
    assert first['contract_coverage']['missing_contract_count'] == 0
    assert second['contract_coverage']['contract_structure_source'] == 'runtime_cache'
    assert client.ib.contract_detail_requests == 1
    assert client.ib.chain_definition_requests == 1


def test_secdef_side_without_an_actual_contract_does_not_reduce_actual_coverage(monkeypatch):
    client, strikes = _client_with_chain(monkeypatch, omit=(50.0, 'P'))

    result = client.get_option_chain('TEST', '2026-12-18', include_all_strikes=True)

    assert len(result['calls']) == len(strikes)
    assert len(result['puts']) == len(strikes) - 1
    assert result['strike_scope'] == 'all_available'
    assert result['contract_coverage']['full_strike_coverage'] is True
    assert result['contract_coverage']['listed_contract_count'] == 2 * len(strikes) - 1
    assert result['contract_coverage']['returned_contract_count'] == 2 * len(strikes) - 1
    assert result['contract_coverage']['missing_contract_count'] == 0
    assert result['contract_coverage']['missing_contract_examples'] == []
    assert result['contract_coverage']['secdef_uninstantiated_contract_count'] == 1
    assert result['contract_coverage']['secdef_uninstantiated_contract_examples'] == [
        {'strike': 50.0, 'right': 'P'}
    ]


def test_secdef_only_strikes_are_diagnostic_and_not_missing_contracts(monkeypatch):
    client, strikes = _client_with_chain(monkeypatch, omit=None)
    # Remove every contract at one sec-def strike.  It remains in the
    # theoretical sec-def list but is not part of the actual contract
    # universe returned by reqContractDetails.
    original_req = client.ib.reqContractDetails
    def req_without_entire_strike(option):
        return [
            detail for detail in original_req(option)
            if float(detail.contract.strike) != 50.0
        ]
    client.ib.reqContractDetails = req_without_entire_strike

    result = client.get_option_chain('TEST', '2026-12-18', include_all_strikes=True)

    assert result['strike_scope'] == 'all_available'
    assert result['contract_coverage']['full_strike_coverage'] is True
    assert result['contract_coverage']['missing_contract_count'] == 0
    assert result['contract_coverage']['secdef_only_strike_count'] == 1
    assert result['contract_coverage']['secdef_only_strike_examples'] == [50.0]
