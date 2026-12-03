import argparse
from pathlib import Path
import copy,json,logging,math,sys,time
from datetime import datetime,timezone
sys.path.insert(0,str(Path.cwd()))
from data_layer.ibkr_client import IBKRClient,resolve_ibkr_connection_target
from data_layer.data_fetcher import DataFetcher
from calculation_layer.american_option_pricer import AmericanOptionPricer
from ib_insync import Option
logging.getLogger('ib_insync').setLevel(logging.WARNING)
parser=argparse.ArgumentParser(description='Run the saved read-only option monitor probe.')
mode_group=parser.add_mutually_exclusive_group(required=True)
mode_group.add_argument('--live',action='store_const',const='live',dest='mode')
mode_group.add_argument('--paper',action='store_const',const='paper',dest='mode')
parser.add_argument('--ibkr-host',default=None)
parser.add_argument('--ibkr-port',type=int,default=None)
args=parser.parse_args()
target=resolve_ibkr_connection_target(mode=args.mode,host=args.ibkr_host,port=args.ibkr_port)
result={'started_at':datetime.now(timezone.utc).isoformat(),'ibkr_session_stated_by_user':args.mode,'ibkr_mode':target['mode'],'ibkr_host':target['host'],'ibkr_port':target['port'],'read_only':True,'order_submission':'disabled','scope':'single_contract_monitor_and_local_model_integration','errors':[],'requests':[],'cancellations':[]}
client=IBKRClient(mode=target['mode'],client_id=1541,host=target['host'],port=target['port'])
option=None
option_active=False
try:
    if not client.connect(timeout=10):
        raise RuntimeError(f"{target['mode']}_connection_failed")
    original_request=client.ib.reqMktData
    original_cancel=client.ib.cancelMktData
    def traced_request(contract,*args,**kwargs):
        result['requests'].append({'secType':contract.secType,'conId':contract.conId,'generic_ticks':args[0] if args else kwargs.get('genericTickList')})
        return original_request(contract,*args,**kwargs)
    def traced_cancel(contract,*args,**kwargs):
        result['cancellations'].append({'secType':contract.secType,'conId':contract.conId})
        return original_cancel(contract,*args,**kwargs)
    client.ib.reqMktData=traced_request
    client.ib.cancelMktData=traced_cancel
    result['stock_subscription']=client.start_stock_quote_monitor('AAPL')
    option=Option('AAPL','20261218',360,'C','SMART',currency='USD',multiplier='100')
    client.ib.qualifyContracts(option)
    ticker=client.ib.reqMktData(option,'100,101,106',False,False)
    option_active=True
    deadline=time.monotonic()+8
    while time.monotonic()<deadline:
        client.ib.sleep(.2)
        if math.isfinite(ticker.bid) and ticker.bid>0 and math.isfinite(ticker.ask) and ticker.ask>=ticker.bid:
            break
    raw=client._convert_ticker_to_option_snapshot(option,'AAPL','2026-12-18')
    result['raw_snapshot']=raw
    result['market_data']=client.get_market_data_type()
    schedule=client.get_discrete_dividends('AAPL')
    result['dividend_schedule']=schedule
    result['requests_after_dividend_read']=copy.deepcopy(result['requests'])
    result['cancellations_after_dividend_read']=copy.deepcopy(result['cancellations'])
    if result['cancellations']:
        result['errors'].append('dividend_reader_cancelled_active_stream')
    if len([r for r in result['requests'] if r['secType']=='STK'])!=1:
        result['errors'].append('stock_stream_request_count_not_one')
    if not schedule:
        result['errors'].append('dividend_schedule_missing_not_assumed_zero')
    shadow=copy.deepcopy(raw)
    result['shadow_reason']='Deliberately remove model IV/Greeks from a COPY of a valid live quote to exercise local fallback; raw provider values above are unchanged.'
    for field in ['delta','gamma','theta','vega','implied_volatility','impliedVolatility','implied_volatility_percent','implied_volatility_decimal']:
        shadow[field]=None
    shadow['iv_source']=None
    shadow['iv_source_raw']=None
    shadow['iv_source_effective']=None
    if not result['errors']:
        fetcher=DataFetcher(use_ibkr=True,ibkr_client=client,initialize_optional_clients=False)
        fetcher.get_discrete_dividends=lambda symbol:schedule
        fetcher._last_discrete_dividends_source='IBKR_monitor_next_dividend_with_projected_quarters'
        before=len(result['requests'])
        result['local_counts']=fetcher._enrich_ibkr_snapshot_calculations({'calls':[shadow],'puts':[],'data_source':'ibkr_snapshot'},ticker='AAPL',expiration='2026-12-18',current_price=1.0)
        result['local_calculation_additional_market_requests']=len(result['requests'])-before
        result['shadow_local_snapshot']=shadow
        m=shadow.get('calculation_metadata') or {}
        if m.get('stock_price')!=(raw.get('stock_quote_context') or {}).get('price'):
            result['errors'].append('local_model_did_not_use_contract_stock_observation')
        if not m or shadow.get('iv_source')!='local_calculator_fallback':
            result['errors'].append('local_iv_not_calculated')
        else:
            price=AmericanOptionPricer().calculate_american_price(stock_price=m['stock_price'],strike_price=shadow['strike'],risk_free_rate=m['risk_free_rate'],time_to_expiration=m['time_to_expiration_years'],volatility=shadow['implied_volatility_decimal'],option_type='call',discrete_dividends=m['discrete_dividend_schedule'],steps=150).american_price
            result['midpoint_reprice_absolute_error']=abs(price-m['midpoint_price'])
            if result['midpoint_reprice_absolute_error']>.02:
                result['errors'].append('local_iv_reprice_error_exceeds_2_cents')
except Exception as exc:
    result['errors'].append(f'{type(exc).__name__}:{exc}')
finally:
    if option_active:
        client.ib.cancelMktData(option)
    client.disconnect()
result['status']='pass' if not result['errors'] else 'blocked_or_fail'
result['finished_at']=datetime.now(timezone.utc).isoformat()
path=Path(f"output/verify/p2b_targeted_monitor_local_{target['mode']}_20261116.json")
path.write_text(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False,default=str),encoding='utf-8')
print(json.dumps({k:result.get(k) for k in ['status','errors','requests','cancellations','local_counts','midpoint_reprice_absolute_error','local_calculation_additional_market_requests']},indent=2))
