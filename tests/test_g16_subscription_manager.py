import pytest

from data_layer.stream_manager import StreamManager, SubscriptionManager


def test_shared_contract_has_one_lease_and_cancels_after_last_owner():
    manager = SubscriptionManager(max_concurrent=2)
    first = manager.acquire(123, 'top', 'ranker', account='paper')
    second = manager.acquire(123, 'top', 'report', account='paper')
    assert first.request_token == second.request_token
    assert manager.active_count() == 1
    # First release must NOT trigger broker cancel while 'report' still owns the key (H-10).
    assert manager.release(123, 'top', 'ranker', account='paper') == (False, first.request_token)
    assert manager.active_count() == 1
    assert manager.release(123, 'top', 'report', account='paper') == (True, first.request_token)
    assert manager.active_count() == 0


def test_duplicate_owner_is_reference_counted_and_wrong_account_does_not_cancel():
    manager = SubscriptionManager()
    manager.acquire(1, 'greeks', 'scanner', account='paper')
    manager.acquire(1, 'greeks', 'scanner', account='paper')
    assert manager.release(1, 'greeks', 'scanner', account='live')[0] is False
    assert manager.release(1, 'greeks', 'scanner', account='paper')[0] is False
    assert manager.release(1, 'greeks', 'scanner', account='paper')[0] is True


def test_capacity_and_consumer_cleanup_are_atomic():
    manager = SubscriptionManager(max_concurrent=1)
    manager.acquire(1, 'quote', 'a')
    with pytest.raises(RuntimeError):
        manager.acquire(2, 'quote', 'b')
    assert manager.release_consumer('a')
    assert manager.active_count() == 0


def test_h10_stream_manager_cancel_callback_pairs_with_removals():
    cancelled = []
    sm = StreamManager(max_concurrent=2, cancel_callback=lambda s: cancelled.append(s.ticker))
    sm.add_stream('AAPL', 'market_data')
    sm.add_stream('MSFT', 'market_data')
    assert sm.remove_stream('AAPL') is True
    assert sm.clear_all() == 1
    assert sorted(cancelled) == ['AAPL', 'MSFT']


def test_h10_account_aware_pacing_and_fake_ib_req_cancel_pairing(monkeypatch):
    from data_layer.ibkr_client import IBKRClient

    client = object.__new__(IBKRClient)
    monkeypatch.setenv('IBKR_MAX_MKT_DATA_LINES', '20')
    assert client.effective_option_snapshot_batch_size() == 15
    monkeypatch.delenv('IBKR_MAX_MKT_DATA_LINES', raising=False)
    assert client.effective_option_snapshot_batch_size() == 45

    requested, cancelled = [], []
    mgr = SubscriptionManager(max_concurrent=2)
    l1 = mgr.acquire(101, 'top', 'c1', account='paper')
    requested.append(l1.request_token)
    l2 = mgr.acquire(101, 'top', 'c2', account='paper')
    assert l2.request_token == l1.request_token  # shared, no second req
    should_cancel, tok = mgr.release(101, 'top', 'c1', account='paper')
    if should_cancel:
        cancelled.append(tok)
    assert cancelled == []
    should_cancel, tok = mgr.release(101, 'top', 'c2', account='paper')
    if should_cancel:
        cancelled.append(tok)
    assert requested == cancelled == [l1.request_token]
