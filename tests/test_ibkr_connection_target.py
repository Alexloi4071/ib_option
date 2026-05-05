from data_layer.ibkr_client import resolve_ibkr_connection_target


def test_resolve_ibkr_connection_target_defaults_to_gateway_ports(monkeypatch):
    monkeypatch.delenv('IBKR_PORT_PAPER', raising=False)
    monkeypatch.delenv('IBKR_PORT_LIVE', raising=False)

    paper = resolve_ibkr_connection_target(mode='paper')
    live = resolve_ibkr_connection_target(mode='live')

    assert paper['port'] == 4002
    assert paper['platform'] == 'IB Gateway'
    assert paper['mode'] == 'paper'

    assert live['port'] == 4001
    assert live['platform'] == 'IB Gateway'
    assert live['mode'] == 'live'


def test_resolve_ibkr_connection_target_recognizes_tws_ports():
    target = resolve_ibkr_connection_target(mode='paper', host='127.0.0.1', port=7497)

    assert target['port'] == 7497
    assert target['platform'] == 'TWS'
    assert target['mode'] == 'paper'
    assert target['mode_label'] == 'Paper Trading'
    assert '127.0.0.1:7497' in target['descriptor']
