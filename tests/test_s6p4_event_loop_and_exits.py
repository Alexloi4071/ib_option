import asyncio
from types import SimpleNamespace

from data_layer.ibkr_client import IBKRClient


def test_s6p4_smart_component_map_recovers_from_closed_event_loop():
    """S6P-4: _request_smart_component_map must not fail with unawaited coroutine on closed loop."""
    client = object.__new__(IBKRClient)
    client._smart_component_maps = {}
    client.SMART_COMPONENT_MAPPING_RETRY_SECONDS = 60

    class _Comp:
        exchangeLetter = "N"
        exchange = "NYSE"

    async def fake_async(_key):
        return [_Comp()]

    client.ib = SimpleNamespace(reqSmartComponentsAsync=fake_async)

    prev_loop = None
    try:
        prev_loop = asyncio.get_event_loop_policy().get_event_loop()
    except RuntimeError:
        pass
    closed_loop = asyncio.new_event_loop()
    closed_loop.close()
    asyncio.set_event_loop(closed_loop)
    try:
        res = client._request_smart_component_map("NASDAQ_CBOE_ARCA", timeout=2.0)
        assert res["status"] == "available"
        assert res["components"] == {"N": "NYSE"}
    finally:
        if prev_loop is not None and not prev_loop.is_closed():
            asyncio.set_event_loop(prev_loop)
        else:
            asyncio.set_event_loop(asyncio.new_event_loop())
