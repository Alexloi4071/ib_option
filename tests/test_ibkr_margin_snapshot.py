from types import SimpleNamespace

import pytest

from data_layer.ibkr_client import IBKRClient


def test_margin_snapshot_is_read_only_and_keeps_account_values():
    client = IBKRClient.__new__(IBKRClient)
    client.ib = SimpleNamespace(accountSummary=lambda: [
        SimpleNamespace(tag='AvailableFunds', value='12500', currency='USD', account='DU1'),
        SimpleNamespace(tag='MaintMarginReq', value='4000', currency='USD', account='DU1'),
    ])
    client.is_connected = lambda: True
    result = client.get_margin_snapshot()
    assert result['status'] == 'available'
    assert result['read_only'] is True
    assert result['values']['AvailableFunds']['value'] == 12500.0
    assert result['values']['MaintMarginReq']['currency'] == 'USD'


def test_margin_snapshot_prefers_base_currency_and_preserves_currency_rows():
    client = IBKRClient.__new__(IBKRClient)
    client.ib = SimpleNamespace(accountSummary=lambda: [
        SimpleNamespace(tag='ExcessLiquidity', value='9000', currency='USD', account='DU1'),
        SimpleNamespace(tag='ExcessLiquidity', value='12000', currency='BASE', account='DU1'),
        SimpleNamespace(tag='AvailableFunds', value='10000', currency='USD', account='DU1'),
        SimpleNamespace(tag='AvailableFunds', value='15000', currency='BASE', account='DU1'),
    ])
    client.is_connected = lambda: True
    result = client.get_margin_snapshot()
    assert result['base_currency'] == 'BASE'
    assert result['values']['ExcessLiquidity']['value'] == 12000.0
    assert result['values_by_currency']['ExcessLiquidity']['USD']['value'] == 9000.0
    assert result['values_by_currency']['ExcessLiquidity']['BASE']['value'] == 12000.0


def test_margin_snapshot_does_not_choose_arbitrary_currency_when_base_missing():
    client = IBKRClient.__new__(IBKRClient)
    client.ib = SimpleNamespace(accountSummary=lambda: [
        SimpleNamespace(tag='ExcessLiquidity', value='9000', currency='USD', account='DU1'),
        SimpleNamespace(tag='ExcessLiquidity', value='12000', currency='HKD', account='DU1'),
    ])
    client.is_connected = lambda: True
    result = client.get_margin_snapshot()
    assert result['status'] == 'unavailable'
    assert 'ExcessLiquidity' not in result['values']
    assert 'mixed_currency_value_requires_base:ExcessLiquidity' in result['warnings']


@pytest.mark.parametrize('candidate', [
    {
        'ticker': 'AAPL', 'expiration': '2026-11-20', 'strike': 340,
        'strategy': 'short_put', 'bid': 2.5, 'quantity': 1,
        'side': 'SELL', 'security_type': 'OPT', 'order_type': 'MARKET',
        'right': 'P', 'conId': 1234, 'account_id': 'DU1', 'currency': 'USD',
    },
])
def test_margin_what_if_does_not_connect_or_call_ibkr_for_incomplete_or_disconnected_candidate(candidate):
    class FakeIB:
        def __getattr__(self, name):
            raise AssertionError(f'IBKR method must not be called: {name}')

    client = IBKRClient.__new__(IBKRClient)
    client.ib = FakeIB()
    client.is_connected = lambda: False
    client.connect = lambda: False
    client.account_id = 'DU1'
    result = client.get_margin_what_if(candidate)

    assert result['status'] == 'unavailable'
    assert result['source'] == 'ibkr_what_if_order'
    assert result['read_only'] is True
    assert result['order_submitted'] is False
    assert result['values'] == {}
    assert 'ibkr_not_connected' in result['warnings']


from _g04_order_safety import MarginReadOnlyFakeIB


def test_margin_what_if_is_read_only_and_preserves_broker_delta():
    from ib_insync import Option

    class FakeIB(MarginReadOnlyFakeIB):
        def __init__(self):
            super().__init__(connected=True)

        def qualifyContracts(self, contract):
            self.calls.append(('qualify', contract))
            contract.conId = 1234
            return [contract]

        def whatIfOrder(self, contract, order):
            self.calls.append(('what_if', contract, order))
            return SimpleNamespace(
                initMarginChange='1250.0', maintMarginChange='900.0',
                equityWithLoanChange='-1250.0', commission='1.25',
                maxCommission='2.0', minCommission='1.0',
            )

    client = IBKRClient.__new__(IBKRClient)
    client.ib = FakeIB()
    client.is_connected = lambda: True
    client.account_id = 'DU1'
    result = client.get_margin_what_if({
        'ticker': 'AAPL', 'expiration': '2026-11-20', 'strike': 340,
        'strategy': 'short_put', 'bid': 2.5, 'quantity': 1,
        'side': 'SELL', 'security_type': 'OPT', 'order_type': 'MARKET',
        'right': 'P', 'conId': 1234, 'account_id': 'DU1', 'currency': 'USD',
    })
    assert result['status'] == 'available'
    assert result['read_only'] is True
    assert result['order_submitted'] is False
    assert result['values']['init_margin_change'] == 1250.0
    assert result['contract']['action'] == 'SELL'
    assert result['contract']['conId'] == 1234
    assert client.ib.calls[1][2].whatIf is True


def test_margin_what_if_blocks_incomplete_candidate_without_api_call():
    client = IBKRClient.__new__(IBKRClient)
    client.ib = SimpleNamespace()
    client.is_connected = lambda: True
    client.account_id = 'DU1'
    result = client.get_margin_what_if({'ticker': 'AAPL', 'strategy': 'long_call'})
    assert result['status'] == 'unavailable'
    assert 'candidate_side_type_or_contract_invalid' in result['warnings']


def test_margin_what_if_classifies_options_permission_rejection():
    from types import SimpleNamespace

    class FakeIB:
        def qualifyContracts(self, contract):
            contract.conId = 1234
            return [contract]

        def whatIfOrder(self, contract, order):
            client._last_ib_error_code = 201
            client._last_ib_error_message = 'Order rejected because you do not have trading permissions for this options strategy.'
            return SimpleNamespace(initMarginChange='100')

    client = IBKRClient.__new__(IBKRClient)
    client.ib = FakeIB()
    client.is_connected = lambda: True
    client.account_id = 'DU1'
    client._last_ib_error_code = None
    client._last_ib_error_message = ''
    result = client.get_margin_what_if({
        'ticker': 'AAPL', 'expiration': '2026-11-20', 'strike': 250,
        'strategy': 'short_call', 'bid': 2.5, 'quantity': 1,
        'side': 'SELL', 'security_type': 'OPT', 'order_type': 'MARKET',
        'right': 'C', 'conId': 1234, 'account_id': 'DU1', 'currency': 'USD',
    })
    assert result['error_code'] == 201
    assert result['broker_rejection_reason'] == 'options_strategy_permission_denied'
    assert 'options_strategy_permission_denied' in result['warnings']


@pytest.mark.parametrize('overrides, expected_warning', [
    ({'side': None}, 'candidate_side_type_or_contract_invalid'),
    ({'security_type': None}, 'candidate_side_type_or_contract_invalid'),
    ({'order_type': None}, 'candidate_order_type_invalid_or_missing'),
    ({'quantity': 1.5}, 'candidate_quantity_invalid_or_missing'),
    ({'quantity': float('nan')}, 'candidate_quantity_invalid_or_missing'),
    ({'conId': None}, 'candidate_con_id_invalid_or_missing'),
    ({'account_id': 'DU2'}, 'candidate_account_invalid_or_mismatched'),
    ({'currency': None}, 'candidate_currency_missing'),
    ({'side': 'UNKNOWN'}, 'candidate_side_type_or_contract_invalid'),
])
def test_margin_what_if_rejects_unknown_terms_before_ibkr_call(overrides, expected_warning):
    class FakeIB:
        def __getattr__(self, name):
            raise AssertionError(f'IBKR must not be called for invalid candidate: {name}')

    candidate = {
        'ticker': 'AAPL', 'expiration': '2026-11-20', 'strike': 340,
        'strategy': 'long_call', 'side': 'BUY', 'security_type': 'OPT',
        'order_type': 'MARKET', 'right': 'C', 'quantity': 1,
        'conId': 1234, 'account_id': 'DU1', 'currency': 'USD',
    }
    candidate.update(overrides)
    client = IBKRClient.__new__(IBKRClient)
    client.ib = FakeIB()
    client.account_id = 'DU1'
    client.is_connected = lambda: False
    result = client.get_margin_what_if(candidate)

    assert result['status'] == 'unavailable'
    assert expected_warning in result['warnings']


def test_margin_what_if_rejects_qualified_contract_identity_mismatch():
    class FakeIB:
        def qualifyContracts(self, contract):
            contract.conId = 9999
            return [contract]

    client = IBKRClient.__new__(IBKRClient)
    client.ib = FakeIB()
    client.account_id = 'DU1'
    client.is_connected = lambda: True
    result = client.get_margin_what_if({
        'ticker': 'AAPL', 'expiration': '2026-11-20', 'strike': 340,
        'strategy': 'long_call', 'side': 'BUY', 'security_type': 'OPT',
        'order_type': 'MARKET', 'right': 'C', 'quantity': 1,
        'conId': 1234, 'account_id': 'DU1', 'currency': 'USD',
    })

    assert result['status'] == 'unavailable'
    assert 'qualified_contract_identity_mismatch' in result['warnings']


def test_snapshot_provenance_values_are_json_safe():
    import json
    from data_layer.data_policy import DataSource
    payload = {'source': DataSource.IBKR_SNAPSHOT.value, 'data_source': DataSource.IBKR_SNAPSHOT.value}
    assert json.dumps(payload)


def test_quote_condition_reader_does_not_probe_all_last_as_quote_evidence():
    client = IBKRClient.__new__(IBKRClient)

    def unsupported_call(*args, **kwargs):
        raise AssertionError('AllLast trade conditions cannot verify bid/ask quotes')

    client.ib = SimpleNamespace(
        qualifyContracts=unsupported_call,
        reqTickByTickData=unsupported_call,
    )
    client.is_connected = lambda: True
    result = client.get_option_quote_conditions(SimpleNamespace(symbol='AAPL'), timeout=0.01)
    assert result['quote_conditions'] == []
    assert result['quote_condition_available'] is False
    assert result['quote_condition_source'] == 'not_available_from_adapter'
    assert result['quote_condition_limitation'] == 'snapshot_api_unavailable'
    assert result['request_mode'] == 'none'


def test_quote_condition_reader_preserves_ibkr_request_error_code():
    from types import SimpleNamespace
    client = IBKRClient.__new__(IBKRClient)
    ticker = SimpleNamespace(bid=1.0, ask=1.1)
    client._last_ib_error_code = None
    client._last_ib_error_message = ''

    def request_snapshot(**kwargs):
        client._last_ib_error_code = 354
        client._last_ib_error_message = 'Requested market data is not subscribed'
        return ticker

    client.ib = SimpleNamespace(
        qualifyContracts=lambda contract: [contract],
        reqMktData=request_snapshot,
        cancelMktData=lambda contract: None,
    )
    client.is_connected = lambda: True
    result = client.get_option_quote_conditions(SimpleNamespace(symbol='AAPL'), timeout=0.01)
    assert result['quote_condition_available'] is False
    assert result['quote_condition_source'] == 'ibkr_reqMktData_snapshot_error'
    assert result['error_code'] == 354
    assert 'not subscribed' in result['error']
    assert result['fallback_source'] == 'ibkr_reqMktData_snapshot'
    assert result['fallback_applied'] is True


@pytest.mark.parametrize('quote_field', [
    None, 'quoteCondition', 'quote_condition', 'quoteConditions', 'quote_conditions',
])
def test_snapshot_trade_conditions_cannot_certify_quote_conditions(quote_field):
    from calculation_layer.ibkr_quote_quality import assess_ibkr_quote

    ticker = SimpleNamespace(bid=1.0, ask=1.1, specialConditions='I')
    if quote_field:
        setattr(ticker, quote_field, ['firm'] if quote_field.endswith('s') else 'firm')
    client = IBKRClient.__new__(IBKRClient)
    client.ib = SimpleNamespace(
        qualifyContracts=lambda contract: [contract],
        reqMktData=lambda **kwargs: ticker,
        cancelMktData=lambda contract: None,
    )
    client.is_connected = lambda: True

    result = client.get_option_quote_conditions(SimpleNamespace(symbol='AAPL'), timeout=0)

    assert result['trade_conditions'] == ['I']
    assert result['trade_condition_source'] == 'ibkr_snapshot_specialConditions'
    assert result['quote_condition_available'] is bool(quote_field)
    assert result['quote_conditions'] == (['firm'] if quote_field else [])
    quality = assess_ibkr_quote({**result, 'bid': 1.0, 'ask': 1.1})
    assert quality['quote_condition_status'] == ('available' if quote_field else 'unavailable')


def test_snapshot_blank_quote_condition_remains_unavailable():
    ticker = SimpleNamespace(quoteConditions=[' ', '\t'], specialConditions='I')
    client = IBKRClient.__new__(IBKRClient)
    client.ib = SimpleNamespace(
        qualifyContracts=lambda contract: [contract],
        reqMktData=lambda **kwargs: ticker,
        cancelMktData=lambda contract: None,
    )
    client.is_connected = lambda: True
    result = client.get_option_quote_conditions(SimpleNamespace(symbol='AAPL'), timeout=0)
    assert result['quote_condition_available'] is False
    assert result['quote_conditions'] == []


def test_quote_condition_reader_uses_single_req_mkt_data_snapshot_without_all_last():
    from types import SimpleNamespace

    client = IBKRClient.__new__(IBKRClient)
    calls = {'snapshot': 0, 'tick_by_tick': 0, 'cancel_snapshot': 0}
    ticker = SimpleNamespace(
        bid=1.0, ask=1.1, last=1.05, bidExchange='CBOE',
        askExchange='CBOE', quoteCondition=None,
    )

    def req_snapshot(**kwargs):
        calls['snapshot'] += 1
        # Snapshot option requests must never carry generic ticks.  IBKR
        # rejects that combination with error 321.
        assert kwargs.get('genericTickList') == ''
        assert kwargs.get('snapshot') is True
        return ticker

    def req_ticks(**_kwargs):
        calls['tick_by_tick'] += 1
        raise AssertionError('AllLast must not be requested for a real snapshot probe')

    client.ib = SimpleNamespace(
        qualifyContracts=lambda _contract: [],
        reqMktData=req_snapshot,
        reqTickByTickData=req_ticks,
        cancelMktData=lambda _contract: calls.__setitem__('cancel_snapshot', calls['cancel_snapshot'] + 1),
    )
    client.is_connected = lambda: True
    client._last_ib_error_code = None
    client._last_ib_error_message = ''
    client._generic_tick_list = '100,101,104,106,456'

    result = client.get_option_quote_conditions(SimpleNamespace(symbol='AAPL'), timeout=0.01)

    assert calls == {'snapshot': 1, 'tick_by_tick': 0, 'cancel_snapshot': 1}
    assert result['request_mode'] == 'reqMktData_snapshot'
    assert result['quote_condition_available'] is False
    assert result['quote_condition_source'] == 'not_available_from_reqMktData'
    assert result['fallback_applied'] is True
    assert result['exchange_provenance'] == ['CBOE']


def test_snapshot_probe_ignores_ibkr_farm_status_notifications():
    from types import SimpleNamespace

    client = IBKRClient.__new__(IBKRClient)
    ticker = SimpleNamespace(bid=1.0, ask=1.1, bidExchange='CBOE', askExchange='CBOE')

    def req_snapshot(**_kwargs):
        # A farm reconnect notification can be delivered while the request is
        # pending.  It is not a quote request failure.
        client._last_ib_error_code = 2119
        client._last_ib_error_message = 'Market data farm is connecting:usopt'
        return ticker

    client.ib = SimpleNamespace(
        qualifyContracts=lambda _contract: [],
        reqMktData=req_snapshot,
        cancelMktData=lambda _contract: None,
    )
    client.is_connected = lambda: True
    client._last_ib_error_code = None
    client._last_ib_error_message = ''

    result = client.get_option_quote_conditions(SimpleNamespace(symbol='AAPL'), timeout=0.01)

    assert result['snapshot_quote_status'] == 'available'
    assert 'error' not in result
    assert result['quote_condition_source'] == 'not_available_from_reqMktData'
    assert result['snapshot_quote']['bid'] == 1.0


def test_snapshot_probe_does_not_cancel_after_ibkr_snapshot_end():
    from types import SimpleNamespace

    client = IBKRClient.__new__(IBKRClient)
    class FakeTicker(SimpleNamespace):
        __hash__ = object.__hash__

    ticker = FakeTicker(bid=1.0, ask=1.1)
    cancel_calls = []

    def req_snapshot(**_kwargs):
        return ticker

    # ib_insync removes the request from _reqId2Contract on tickSnapshotEnd,
    # while the ticker2ReqId entry can remain until endTicker.  This is the
    # state that previously caused Error 300 during cleanup.
    wrapper = SimpleNamespace(
        ticker2ReqId={'mktData': {ticker: 77}},
        _reqId2Contract={},
    )
    client.ib = SimpleNamespace(
        wrapper=wrapper,
        qualifyContracts=lambda _contract: [],
        reqMktData=req_snapshot,
        cancelMktData=lambda _contract: cancel_calls.append(True),
    )
    client.is_connected = lambda: True
    client._last_ib_error_code = None
    client._last_ib_error_message = ''

    result = client.get_option_quote_conditions(SimpleNamespace(symbol='AAPL'), timeout=0.01)

    assert result['snapshot_quote_status'] == 'available'
    assert cancel_calls == []
