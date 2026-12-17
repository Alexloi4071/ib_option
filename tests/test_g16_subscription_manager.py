import pytest

from data_layer.stream_manager import SubscriptionManager


def test_shared_contract_has_one_lease_and_cancels_after_last_owner():
    manager = SubscriptionManager(max_concurrent=2)
    first = manager.acquire(123, 'top', 'ranker', account='paper')
    second = manager.acquire(123, 'top', 'report', account='paper')
    assert first.request_token == second.request_token
    assert manager.active_count() == 1
    assert manager.release(123, 'top', 'ranker', account='paper') == (True, first.request_token)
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
