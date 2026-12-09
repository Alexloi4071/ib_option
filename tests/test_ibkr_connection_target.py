from data_layer.ibkr_client import resolve_ibkr_connection_target
import pytest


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


def test_resolve_ibkr_connection_target_uses_mode_specific_env_override(monkeypatch):
    monkeypatch.setenv('IBKR_PORT_LIVE', '4005')
    monkeypatch.setenv('IBKR_PORT_PAPER', '4006')

    assert resolve_ibkr_connection_target(mode='live')['port'] == 4005
    assert resolve_ibkr_connection_target(mode='paper')['port'] == 4006


def test_cross_ticker_parser_requires_choice_to_enable_gateway(monkeypatch):
    import sys
    import scripts.run_cross_ticker_rank_scan as runner

    monkeypatch.setenv('IBKR_PORT_LIVE', '4005')
    monkeypatch.setenv('IBKR_PORT_PAPER', '4006')
    monkeypatch.setattr(sys, 'argv', ['run_cross_ticker_rank_scan.py', '--tickers', 'AAPL', '--live'])
    live_args = runner.parse_args()
    live_target = resolve_ibkr_connection_target(
        mode=live_args.ibkr_mode, host=live_args.ibkr_host, port=live_args.ibkr_port,
    )
    assert live_target['mode'] == 'live'
    assert live_target['port'] == 4005

    monkeypatch.setattr(sys, 'argv', ['run_cross_ticker_rank_scan.py', '--tickers', 'AAPL', '--paper'])
    paper_args = runner.parse_args()
    paper_target = resolve_ibkr_connection_target(
        mode=paper_args.ibkr_mode, host=paper_args.ibkr_host, port=paper_args.ibkr_port,
    )
    assert paper_target['mode'] == 'paper'
    assert paper_target['port'] == 4006


def test_main_rejects_both_live_and_paper_before_analysis(monkeypatch):
    import main
    import sys

    monkeypatch.setattr(sys, 'argv', ['main.py', '--ticker', 'AAPL', '--live', '--paper'])

    with pytest.raises(SystemExit) as error:
        main.main()

    assert error.value.code == 2


def test_resolve_ibkr_connection_target_rejects_missing_or_invalid_mode():
    with pytest.raises(ValueError, match="explicitly stated"):
        resolve_ibkr_connection_target(mode=None)
    with pytest.raises(ValueError, match="explicitly stated"):
        resolve_ibkr_connection_target(mode='automatic')


def test_probe_provider_without_mode_does_not_construct_ib_client(monkeypatch):
    import data_layer.ibkr_client as ibkr_module
    from scripts.probe_provider_connectivity import probe_session

    class UnexpectedIB:
        def __init__(self):
            raise AssertionError("IB must not be created without a stated mode")

    monkeypatch.setattr(ibkr_module, "IB", UnexpectedIB)
    result = probe_session()

    assert result["status"] == "connection_not_attempted"
    assert result["reason"] == "no_ibkr_mode_stated"


def test_fx_probe_without_mode_does_not_construct_client(monkeypatch):
    import argparse
    import scripts.probe_ibkr_fx_conversion as probe

    class UnexpectedClient:
        def __init__(self, **_kwargs):
            raise AssertionError("IBKRClient must not be constructed without a stated mode")

    monkeypatch.setattr(probe, "IBKRClient", UnexpectedClient)
    result = probe.run(argparse.Namespace(ibkr_mode=None))

    assert result["status"] == "connection_not_attempted"
    assert result["reason"] == "no_ibkr_mode_stated"


def test_cross_ticker_runner_without_mode_does_not_construct_client(monkeypatch):
    import argparse
    import scripts.run_cross_ticker_rank_scan as runner

    class UnexpectedClient:
        def __init__(self, **_kwargs):
            raise AssertionError('IBKRClient must not be constructed without a stated mode')

    monkeypatch.setattr(runner, 'IBKRClient', UnexpectedClient)
    result = runner.run(argparse.Namespace(
        tickers=['AAPL'], expiration=['2026-12-18'], screening_json=None,
        limit=5, output='ignored.json', dry_run=False, live=False,
        ibkr_mode=None,
    ))

    assert result['dry_run'] is True
    assert result['mode'] == 'unknown'
    assert 'no_ibkr_mode_stated' in result['governance_warnings']
