"""One Paper client, 25-second deadline; quote-only capability evidence."""
import asyncio
import argparse
import json
import logging
import math
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from ib_insync import IB, Stock, Contract
from data_layer.ibkr_client import IBKRClient, resolve_ibkr_connection_target

parser = argparse.ArgumentParser(description="Run a read-only Gateway capability probe.")
mode_group = parser.add_mutually_exclusive_group(required=True)
mode_group.add_argument("--live", action="store_const", const="live", dest="mode")
mode_group.add_argument("--paper", action="store_const", const="paper", dest="mode")
parser.add_argument("--ibkr-host", default=None)
parser.add_argument("--ibkr-port", type=int, default=None)
args = parser.parse_args()
target = resolve_ibkr_connection_target(
    mode=args.mode, host=args.ibkr_host, port=args.ibkr_port,
)

logging.disable(logging.CRITICAL)
ib = IB()
result = {'observed_at': datetime.now(timezone.utc).isoformat(), 'purpose': 'premarket_capability_only',
          'ibkr_session_stated_by_user': args.mode, 'ibkr_mode': target['mode'],
          'ibkr_host': target['host'], 'ibkr_port': target['port'],
          'client_count': 1, 'connection_attempts': 1, 'order_submission': 'disabled',
          'rth_acceptance': False, 'error_codes': [], 'quotes': []}
streams = []
ib.errorEvent += lambda req_id, code, message, *rest: result['error_codes'].append(code)


def number(value):
    try:
        n = float(value)
        return n if math.isfinite(n) else None
    except (TypeError, ValueError):
        return None


async def probe():
    await ib.connectAsync(target['host'], target['port'],
                          clientId=1917, timeout=5, readonly=True)
    result['connected'] = True
    ib.reqMarketDataType(1)
    stock = Stock('AAPL', 'SMART', 'USD')
    qualified = await asyncio.wait_for(ib.qualifyContractsAsync(stock), timeout=4)
    if not qualified:
        result['reason'] = 'stock_contract_unavailable'
        return
    stock_ticker = ib.reqMktData(stock, '456', False, False)
    streams.append(stock)
    option_tickers = []
    for conid in (927346994, 927347053):
        details = await asyncio.wait_for(ib.reqContractDetailsAsync(Contract(conId=conid, exchange='SMART')), timeout=4)
        if not details:
            continue
        contract = details[0].contract
        ticker = ib.reqMktData(contract, '100,101,106', False, False)
        streams.append(contract)
        option_tickers.append((contract, ticker))
    await asyncio.sleep(3)
    client = IBKRClient(mode=target['mode'], host=target['host'], port=target['port'],
                        client_id=1917, ib_instance=ib, market_data_type=1)
    client._stock_quote_monitors = {'AAPL': (stock, stock_ticker)}
    before = ib.client._reqIdSeq
    schedule1 = client.get_discrete_dividends('AAPL')
    schedule2 = client.get_discrete_dividends('AAPL')
    result['dividend_read_additional_request_ids'] = ib.client._reqIdSeq-before
    result['dividend_event_count'] = len(schedule1)
    result['dividend_repeated_read_event_count'] = len(schedule2)
    result['dividend_events'] = client._dividend_events_by_ticker.get('AAPL', [])
    for contract, ticker in [(stock, stock_ticker), *option_tickers]:
        result['quotes'].append({
            'symbol': contract.symbol, 'sec_type': contract.secType, 'con_id': contract.conId,
            'expiration': contract.lastTradeDateOrContractMonth, 'strike': contract.strike, 'right': contract.right,
            'market_data_type': ticker.marketDataType, 'bid': number(ticker.bid), 'ask': number(ticker.ask),
            'call_open_interest': number(ticker.callOpenInterest), 'put_open_interest': number(ticker.putOpenInterest),
            'open_interest_as_of': None, 'open_interest_as_of_status': 'not_exposed_by_standard_ticker',
            'quote_condition': None, 'quote_condition_status': 'not_exposed_by_standard_ticker',
            'iv_decimal': number(ticker.modelGreeks.impliedVol) if ticker.modelGreeks else None,
        })
    result['stream_count'] = len(streams)


try:
    ib.run(asyncio.wait_for(probe(), timeout=25))
except Exception as exc:
    result['error_type'] = type(exc).__name__
    result['connected'] = result.get('connected', False)
finally:
    if ib.isConnected():
        for contract in streams:
            ib.cancelMktData(contract)
        ib.disconnect()
    result['disconnected'] = not ib.isConnected()
    result['error_codes'] = sorted(set(result['error_codes']))
    Path(__file__).with_suffix('.json').write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))
