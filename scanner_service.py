import asyncio
import logging
import json
import os
import random
import math
import sys
from typing import Any, Callable, List, Dict, Optional
from datetime import datetime

import nest_asyncio

# Windows encoding fix to prevent UnicodeEncodeError on emojis
if hasattr(sys.stdout, 'reconfigure'):
    try:
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass

from ib_insync import *
from config.settings import settings as SETTINGS
from config.strategy_profiles import ALL_PROFILES, StrategyProfile
from data_layer.finviz_scraper import FinvizScraper
from calculation_layer.module26_long_option_analysis import LongOptionAnalyzer
from calculation_layer.module29_short_option_analysis import ShortOptionAnalyzer
from calculation_layer.module30_unusual_activity import UnusualActivityAnalyzer
from calculation_layer.module24_technical_direction import TechnicalDirectionAnalyzer
from calculation_layer.module34_volume_profile import VolumeProfileAnalyzer
from calculation_layer.cross_ticker_ranker import screen_and_rank
from data_layer.ibkr_client import IBKRClient, validate_ibkr_session_target # Import Client Wrapper
from data_layer.sqlite_manager import SQLiteManager
from main import OptionsAnalysisSystem # Import System
from output_layer.output_manager import write_text_atomic

# 配置日誌
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler("scanner_service.log"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger("ScannerService")


def _select_scanner_expiration(expirations, now=None):
    """Return the nearest listed expiry in the default 30-to-90-day window."""
    from zoneinfo import ZoneInfo

    timezone = ZoneInfo('America/New_York')
    valuation_time = now or datetime.now(timezone)
    if valuation_time.tzinfo is None:
        valuation_time = valuation_time.replace(tzinfo=timezone)
    valuation_date = valuation_time.astimezone(timezone).date()
    eligible = []
    for value in expirations or []:
        try:
            expiration = datetime.strptime(str(value), '%Y%m%d').date()
        except (TypeError, ValueError):
            continue
        days = (expiration - valuation_date).days
        if 30 <= days <= 90:
            eligible.append((expiration, days))
    if not eligible:
        return None
    expiration, days = min(eligible, key=lambda item: (item[1], item[0]))
    return expiration.strftime('%Y%m%d'), days


def _scanner_calendar_days(expiration, now=None):
    """Calendar DTE using New York dates, without mixing aware datetimes."""
    from zoneinfo import ZoneInfo

    timezone = ZoneInfo('America/New_York')
    valuation_time = now or datetime.now(timezone)
    if valuation_time.tzinfo is None:
        valuation_time = valuation_time.replace(tzinfo=timezone)
    valuation_date = valuation_time.astimezone(timezone).date()
    expiry_date = datetime.strptime(str(expiration), '%Y%m%d').date()
    return (expiry_date - valuation_date).days


class IBKRErrorFilter(logging.Filter):
    def filter(self, record):
        msg = record.getMessage()
        if "Error 200" in msg or "Error 2119" in msg or "Warning 2119" in msg:
            return False
        return True

logging.getLogger('ib_insync.wrapper').addFilter(IBKRErrorFilter())
logging.getLogger('ib_insync.ib').addFilter(IBKRErrorFilter())


# 配置 (這些現在應該從 settings 或 profiles 獲取，保留以免破壞舊代碼)
CLIENT_ID = 104 
SCAN_INTERVAL = 900 # 15 Minutes 
OUTPUT_FILE = "hot_options.json"
MOCK_MODE = False # 設置為 False 以啟用真實連接

class ScannerService:
    def __init__(self, ibkr_mode: str = None):
        self.ib = IB()
        # A missing mode keeps the service offline. Connection attempts fail
        # closed in _connect_if_needed without consulting legacy settings.
        self.ibkr_mode = ibkr_mode if ibkr_mode in {'live', 'paper'} else None
        self.ib.errorEvent += self.on_error
        self.finviz = FinvizScraper() if getattr(SETTINGS, 'ENABLE_FINVIZ', False) else None
        self.analyzer = LongOptionAnalyzer()
        self.short_analyzer = ShortOptionAnalyzer()
        self.uoa_analyzer = UnusualActivityAnalyzer()  # 異動期權分析器
        self.tech_analyzer = TechnicalDirectionAnalyzer()
        self.volume_profile = VolumeProfileAnalyzer()
        self.db = SQLiteManager()
        self.is_connected = False
        self.running = False
        self.latest_opportunities = []
        self._loop_task = None
        self.last_scan_time = None
        self.status_message = "Ready"
        self.analysis_system = None
        self._shared_ibkr_client = None
        self._analysis_lock = asyncio.Lock()
        self._connection_lock = asyncio.Lock()
        self._option_chain_definitions = {}
        from data_layer.stream_manager import SubscriptionManager
        self.subscription_manager = SubscriptionManager()
        # Phase 7 read-only cross-ticker workflow output.  This is kept
        # separate from legacy opportunity rows so diagnostic rankings cannot
        # be mistaken for executable orders.
        self.latest_cross_ticker_rankings = None
        self.latest_scan_diagnostics = {}

    async def _fetch_dark_pool_top_candidates(self, opportunities: List[Dict]) -> List[Dict]:
        """
        [Phase 5] Auto-trigger Dark Pool scanning for the top 3 candidates.
        Reuse the read-only scanner session for the sequential collections.
        """
        if not opportunities:
            return opportunities
            
        # 1. Sort by score and get Top 3 tickers
        target_opps = sorted(opportunities, key=lambda x: x.get('score', 0), reverse=True)[:3]
        target_tickers = list(set([opp['ticker'] for opp in target_opps]))
        
        if not target_tickers:
            return opportunities
            
        logger.info(f"========== 啟動 Phase 5 暗池深度掃描 (Top {len(target_tickers)} 候選: {target_tickers}) ==========")
        
        try:
            async with self._analysis_lock:
                if not self.running or not await self.connect():
                    return opportunities
                nest_asyncio.apply(asyncio.get_running_loop())
                from data_layer.data_fetcher import DataFetcher

                fetcher = DataFetcher(
                    use_ibkr=True,
                    ibkr_client=self._shared_ibkr_client,
                    initialize_optional_clients=False,
                )
                dp_results = {}
                for ticker in target_tickers:
                    if not self.running or not self.ib.isConnected():
                        break
                    data = fetcher.get_dark_pool_data(ticker=ticker, duration_seconds=30)
                    if data:
                        dp_results[ticker] = data
            if dp_results:
                for opp in opportunities:
                    ticker = opp.get('ticker')
                    if ticker in dp_results:
                        opp['dark_pool'] = dp_results[ticker]
                        opp['dp_ratio'] = dp_results[ticker].get('dp_ratio', 0)
                        logger.info(f"  ✅ 成功附加 {ticker} 暗池數據 (DP Ratio: {opp['dp_ratio']}%)")
        except Exception as e:
            logger.warning(f"Dark Pool 背景掃描失敗: {e}")
            
        return opportunities

    def clear_opportunities(self):
        self.latest_opportunities = []
        logger.info("Cleared previous opportunities.")
        
    def sanitize_data(self, data):
        """Recursively replace NaN/Infinity with None for JSON compliance"""
        if isinstance(data, dict):
            return {k: self.sanitize_data(v) for k, v in data.items()}
        elif isinstance(data, list):
            return [self.sanitize_data(i) for i in data]
        elif isinstance(data, float):
            if math.isnan(data) or math.isinf(data):
                return None
        return data
        
    def on_error(self, reqId, errorCode, errorString, contract):
        if errorCode not in [200, 2104, 2106, 2108, 2119, 2158]: # 忽略常見的市場數據連接與查無合約提示
            logger.error(f"IBKR Error {errorCode}: {errorString}")

    async def connect(self):
        async with self._connection_lock:
            return await self._connect_if_needed()

    async def _connect_if_needed(self):
        if self.is_connected and self.ib.isConnected():
            return True
        if self.ibkr_mode is None:
            logger.error("IBKR session not stated; use --live or --paper before connecting.")
            return False
        target = validate_ibkr_session_target(
            mode=self.ibkr_mode,
            host=SETTINGS.IBKR_HOST,
        )
        logger.info(
            f"Connecting to IBKR ({target['mode_label']}, Host: {target['host']}, "
            f"Port: {target['port']}, ClientId: {CLIENT_ID})..."
        )
        try:
            await self.ib.connectAsync(target['host'], target['port'], clientId=CLIENT_ID, readonly=True)
            if self._shared_ibkr_client is None:
                self._shared_ibkr_client = IBKRClient(
                    host=target['host'], port=target['port'], mode=target['mode'],
                    client_id=CLIENT_ID, ib_instance=self.ib,
                )
            self._shared_ibkr_client.set_market_data_type(1)
            self._option_chain_definitions.clear()
            self.is_connected = True
            logger.info("IBKR Connected!")
            return True
        except Exception as e:
            logger.error(f"Connection failed: {e}")
            if self.ib.isConnected():
                self.ib.disconnect()
            self.is_connected = False
            return False

    async def start(self, selected_strategies: List[str] = None):
        """Start the scanner loop"""
        if self.running:
            logger.warning("Scanner is already running.")
            return
            
        self.running = True
        self.clear_opportunities() # Clear old data on start
        self._loop_task = asyncio.create_task(self.run_loop(selected_strategies))
        logger.info(f"Scanner started with strategies: {selected_strategies}")

    def _scanner_sub_mgr(self):
        shared = getattr(self, '_shared_ibkr_client', None)
        mgr = getattr(shared, 'subscription_manager', None) if shared is not None else None
        if mgr is not None:
            return mgr
        if not hasattr(self, 'subscription_manager') or self.subscription_manager is None:
            from data_layer.stream_manager import SubscriptionManager
            self.subscription_manager = SubscriptionManager()
        return self.subscription_manager

    @staticmethod
    def _scanner_contract_key(contract) -> str:
        con_id = getattr(contract, 'conId', 0)
        if con_id:
            return str(con_id)
        return (
            f"{str(getattr(contract, 'symbol', '') or '').upper()}:"
            f"{str(getattr(contract, 'secType', '') or '').upper()}:"
            f"{str(getattr(contract, 'lastTradeDateOrContractMonth', '') or '')}:"
            f"{str(getattr(contract, 'strike', '') or '')}:"
            f"{str(getattr(contract, 'right', '') or '')}"
        )

    def _acquire_scanner_lease(self, contract, tick_type: str, consumer: str, *, is_snapshot: bool = False):
        mgr = self._scanner_sub_mgr()
        return mgr.acquire(
            con_id=self._scanner_contract_key(contract),
            tick_type=tick_type,
            consumer=consumer,
            is_snapshot=is_snapshot,
        )

    def _release_scanner_lease(self, contract, tick_type: str, consumer: str, *, is_snapshot: bool = False):
        mgr = self._scanner_sub_mgr()
        con_key = self._scanner_contract_key(contract)
        should_cancel, _ = mgr.release(
            con_id=con_key, tick_type=tick_type, consumer=consumer
        )
        # R2-C01: Never cancelMktData on a snapshot unless wrapper still tracks it AND no active streaming lease exists
        if is_snapshot:
            if hasattr(mgr, 'has_active_streaming_lease') and mgr.has_active_streaming_lease(con_key):
                return
            wrapper = getattr(self.ib, 'wrapper', None)
            if wrapper is None:
                return
            active_contracts = getattr(wrapper, '_reqId2Contract', {})
            target_conid = getattr(contract, 'conId', 0)
            still_active = any(
                c is contract or (target_conid and getattr(c, 'conId', 0) == target_conid)
                for c in active_contracts.values()
            )
            if not still_active:
                return
            should_cancel = True
        if should_cancel and hasattr(self.ib, 'cancelMktData'):
            try:
                if not hasattr(self.ib, 'isConnected') or self.ib.isConnected():
                    self.ib.cancelMktData(contract)
            except Exception:
                pass

    async def stop(self):
        """Stop the scanner loop"""
        self.running = False
        logger.info("Scanner Service Stopping...")
        
        # Wait for the loop task to finish
        if self._loop_task:
            try:
                await self._loop_task
            except asyncio.CancelledError:
                pass
            self._loop_task = None
            
        async with self._analysis_lock:
            mgr = self._scanner_sub_mgr()
            if hasattr(mgr, 'release_all'):
                mgr.release_all()
            if self.ib.isConnected():
                self.ib.disconnect()
            self.is_connected = False
            self._option_chain_definitions.clear()
        logger.info("Scanner Service Stopped properly.")

    async def get_candidates_for_profile(self, profile_name: str, profile: StrategyProfile) -> List[str]:
        """
        Get list of ticker candidates for a given profile.
        Tries Finviz Screener first, then falls back to static list.
        """
        logger.info(f"正在為策略 '{profile.name}' 獲取候選清單...")
        
        # 1. Try Dynamic Fetch via Finviz
        candidates = []
        try:
            # S-06: Run blocking Finviz scraper (threading.RLock + HTTP) in worker thread so asyncio loop never stalls
            if self.finviz is not None and not MOCK_MODE:
                results = await asyncio.to_thread(
                    self.finviz.get_screener_results,
                    profile.criteria.finviz_filters,
                    10,
                )
                candidates = [r['ticker'] for r in results]
                if candidates:
                    logger.info(f"[{profile.name}] 從 Finviz 獲取到 {len(candidates)} 隻股票: {candidates}")
        except Exception as e:
            logger.warning(f"[{profile.name}] Finviz 搜索失敗: {e}")
            
        # 2. Fallback to Static List 
        STATIC_WATCHLISTS = {
            "The_Titans": ["NVDA", "TSLA", "AAPL", "AMD", "MSFT", "AMZN", "GOOGL", "META", "ASML", "AVGO", "AMAT"],
            "Momentum_Growth": ["PLTR", "COIN", "MARA", "MSTR", "SMCI", "ARM", "CVNA"],
            "Catalysts_News": ["NVDA", "TSLA"],
            # 中小型股: AI / 量子計算 / 無人機 / 創新科技
            "Small_Cap_Movers": ["SOUN", "IONQ", "RGTI", "QBTS", "BBAI", "KULR", "ACHR", "RXRX", "RCAT", "ASTS"],
        }
        
        if not candidates:
            candidates = STATIC_WATCHLISTS.get(profile_name, [])
            logger.info(f"[{profile.name}] 使用靜態默認清單: {candidates}")
            
        return candidates

    def collect_screening_results(self, selected_strategies: Optional[List[str]] = None,
                                  limit: int = 10) -> Dict[str, Any]:
        """Collect raw Finviz rows for the Phase 7 ranking workflow.

        The legacy scanner only returned symbols, which discarded screening
        provenance.  This method keeps each provider row and records fallback
        profiles without making any option-data or order request.
        """
        profiles = list(ALL_PROFILES.values())
        if selected_strategies:
            profiles = [p for p in profiles if p.name in selected_strategies]
        rows: List[Dict[str, Any]] = []
        errors: List[Dict[str, str]] = []
        for profile in profiles:
            profile_rows: List[Any] = []
            try:
                if self.finviz is not None and not MOCK_MODE:
                    profile_rows = self.finviz.get_screener_results(
                        profile.criteria.finviz_filters, limit=limit
                    ) or []
            except Exception as exc:
                errors.append({'profile': profile.name, 'error': str(exc)})
                logger.warning("[%s] Phase 7 screening failed: %s", profile.name, exc)
            if profile_rows:
                for row in profile_rows:
                    if isinstance(row, dict):
                        rows.append({**row, 'profile': profile.name})
            else:
                # Preserve the same static fallback used by the legacy loop.
                fallback = {
                    "The_Titans": ["NVDA", "TSLA", "AAPL", "AMD", "MSFT"],
                    "Momentum_Growth": ["PLTR", "COIN", "MARA", "MSTR"],
                    "Catalysts_News": ["NVDA", "TSLA"],
                    "Small_Cap_Movers": ["SOUN", "IONQ", "RGTI", "QBTS"],
                }.get(profile.name, [])
                rows.extend({'ticker': ticker, 'profile': profile.name,
                             'screening_fallback': 'static'} for ticker in fallback)
        return {'rows': rows, 'errors': errors, 'read_only': True,
                'provider': 'finviz' if self.finviz is not None else 'static_watchlist',
                'requested_profiles': [p.name for p in profiles]}

    def run_cross_ticker_rank_scan(self, fetcher: Any,
                                   screening_results: Optional[List[Any]] = None,
                                   expirations: Optional[List[str]] = None,
                                   *, selected_strategies: Optional[List[str]] = None,
                                   limit: int = 20,
                                   current_prices: Optional[Dict[str, float]] = None,
                                   current_price_sources: Optional[Dict[str, str]] = None,
                                    current_price_freshness_by_ticker: Optional[Dict[str, str]] = None,
                                    current_price_observed_at_by_ticker: Optional[Dict[str, str]] = None,
                                   evaluation_time: Any = None,
                                   include_all_strikes: bool = True,
                                   snapshot_checkpoint_callback: Optional[Callable[[Dict[str, Any]], None]] = None) -> Dict[str, Any]:
        """Run Phase 7's auditable, read-only cross-ticker ranking workflow.

        ``fetcher`` must be the already configured DataFetcher (IBKR-first in
        production).  Expirations are explicit to prevent hidden per-ticker
        date discovery and provider calls.  No order API is reachable here.
        """
        screening_meta = None
        if screening_results is None:
            screening_meta = self.collect_screening_results(selected_strategies)
            screening_results = screening_meta['rows']
        requested_expirations = list(expirations or [])
        if not requested_expirations:
            result = {
                'screening': {'tickers': [], 'rows': [], 'source': 'finviz',
                              'count': 0, 'read_only': True},
                'ranked': [], 'summary': {'ticker_count': 0, 'by_ticker': []},
                'snapshots': {}, 'fetch_counts': {}, 'fetch_errors': [],
                'candidate_count': 0, 'requested_count': 0,
                'read_only': True,
                'governance_warnings': ['explicit_expirations_required'],
            }
            if screening_meta:
                result['screening_collection'] = screening_meta
            self.latest_cross_ticker_rankings = result
            return result
        screening_source = (
            (screening_meta or {}).get('provider')
            if screening_meta else 'external'
        ) or 'external'
        result = screen_and_rank(
            fetcher, screening_results, requested_expirations,
            source=screening_source, current_prices=current_prices,
            current_price_sources=current_price_sources,
            current_price_freshness_by_ticker=current_price_freshness_by_ticker,
            current_price_observed_at_by_ticker=current_price_observed_at_by_ticker,
            evaluation_time=evaluation_time,
            include_all_strikes=include_all_strikes,
            snapshot_checkpoint_callback=snapshot_checkpoint_callback,
            limit=limit,
        )
        result['read_only'] = True
        result['execution_blocked'] = True
        result['governance'] = {
            'order_submission': 'disabled',
            'ranking_purpose': 'diagnostic_review_only',
            'provider_refresh': 'explicit_expiration_snapshot',
        }
        if screening_meta:
            result['screening_collection'] = screening_meta
        self.latest_cross_ticker_rankings = result
        return result

    async def scan_ticker(self, ticker: str, profile: StrategyProfile) -> List[Dict]:
        if not self.running: return []
        return await self._scan_ticker_impl(ticker, profile)

    async def _scan_ticker_impl(self, ticker: str, profile: StrategyProfile) -> List[Dict]:
        """
        Analyze a single ticker for opportunities based on the profile.
        Checks:
        1. Pre-market / Real-time Gap
        2. Volume
        3. Option Analysis (Long Call / Long Put)
        """
        logger.info(f"開始分析 {ticker} ({profile.name})...")
        
        # 1. Get Market Data (Price, Gap, Volume)
        contract = Stock(ticker, 'SMART', 'USD')
        await self.ib.qualifyContractsAsync(contract)
        
        # Stock direction and gap filters are execution inputs.  Request live
        # data explicitly and refuse to turn a delayed/frozen snapshot into a
        # trade opportunity.  IBKR may still return a different type when the
        # account is not entitled or the market is closed, so the returned
        # ticker type is checked below as well.
        self.ib.reqMarketDataType(1)
        
        # Request Snapshot (leased via SubscriptionManager, C-05 / R2-C01)
        self._acquire_scanner_lease(contract, 'scanner_stock_snapshot', 'analyze_ticker', is_snapshot=True)
        try:
            ticker_data = self.ib.reqMktData(contract, '', True, False)
            # Wait for data (IBKR snapshot is async but usually fast, looping a bit safely)
            for _ in range(10):
                await asyncio.sleep(0.5)
                # Check if we have either last or close available and valid (M-09: bool/DBL_MAX safe)
                has_last = self._finite_positive_price(getattr(ticker_data, 'last', None)) is not None
                has_close = self._finite_positive_price(getattr(ticker_data, 'close', None)) is not None
                if has_last or has_close:
                    break
        finally:
            self._release_scanner_lease(contract, 'scanner_stock_snapshot', 'analyze_ticker', is_snapshot=True)
                
        market_data_type = getattr(ticker_data, 'marketDataType', None)
        if market_data_type != 1:
            type_names = {None: 'unavailable', 2: 'frozen', 3: 'delayed', 4: 'delayed_frozen'}
            reason = f"stock quote market data type={type_names.get(market_data_type, market_data_type)}"
            logger.warning("%s: %s; scanner opportunity is unavailable", ticker, reason)
            diagnostics = getattr(self, 'latest_scan_diagnostics', None)
            if not isinstance(diagnostics, dict):
                diagnostics = {}
                self.latest_scan_diagnostics = diagnostics
            diagnostics[ticker] = {
                'status': 'unavailable',
                'reason': reason,
                'market_data_type': market_data_type,
                'execution_blocked': True,
            }
            return []

        has_last = self._finite_positive_price(getattr(ticker_data, 'last', None)) is not None
        has_close = self._finite_positive_price(getattr(ticker_data, 'close', None)) is not None
                
        if not has_last and not has_close:
            logger.warning(f"{ticker} 無法獲取有效報價，跳過")
            return []

        if not has_last:
            reason = 'live_stock_trade_price_unavailable'
            diagnostics = getattr(self, 'latest_scan_diagnostics', None)
            if not isinstance(diagnostics, dict):
                diagnostics = {}
                self.latest_scan_diagnostics = diagnostics
            diagnostics[ticker] = {
                'status': 'unavailable',
                'reason': reason,
                'market_data_type': market_data_type,
                'execution_blocked': True,
            }
            return []
            
        # Calculate Gap
        # Note: In pre-market, 'close' is usually yesterday's close. 'last' is current pre-market price.
        prev_close = ticker_data.close if has_close else ticker_data.last
        current_price = ticker_data.last if has_last else prev_close
        
        gap_pct = 0.0
        if prev_close > 0:
            gap_pct = ((current_price - prev_close) / prev_close) * 100
            
        vol_num = self._finite_number(getattr(ticker_data, 'volume', None))
        volume = vol_num if (vol_num is not None and vol_num >= 0) else 0
        
        logger.info(f"{ticker}: Price={current_price}, Gap={gap_pct:.2f}%, Vol={volume}")
        
        # 2. Filter by Profile Criteria
        criteria = profile.criteria
        
        # A close-only/zero-gap observation is not a directional signal.
        if abs(gap_pct) < criteria.gap_min_pct:
            logger.info(f"{ticker} Gap {gap_pct:.2f}% < Min {criteria.gap_min_pct}%, 忽略")
            return []
            
        if criteria.gap_max_pct and abs(gap_pct) > criteria.gap_max_pct:
            # For Titans, we skip if gap is TOO big (might be overextended).
            # For Catalysts, gap_max_pct is None (unlimited).
            logger.info(f"{ticker} Gap {gap_pct:.2f}% > Max {criteria.gap_max_pct}%, 忽略")
            return []
            
        # Check Volume (if available in pre-market)
        # IBKR pre-market volume can be tricky, sometimes it's daily volume.
        # We'll be lenient here if volume is 0 or missing, but log it.
        # if volume < criteria.min_volume: ...
        
        # 3. Determine Direction & Analyze Options
        found_opportunities = []
        
        # Auto-Detect Direction
        # Gap Up -> Long Call
        # Gap Down -> Long Put
        direction = "CALL" if gap_pct > 0 else "PUT"
        
        # --- Long Strategies (Trend Following) ---
        if 'LONG_CALL' in criteria.preferred_strategies and direction == "CALL":
            # Analyze Long Call
            res = await self.analyze_options(ticker, current_price, "C", profile)
            if res: found_opportunities.append(res)
            
        if 'LONG_PUT' in criteria.preferred_strategies and direction == "PUT":
            # Analyze Long Put
            res = await self.analyze_options(ticker, current_price, "P", profile)
            if res: found_opportunities.append(res)

        # --- Short Strategies (Reversion / Income) ---
        # Short Call (Bearish/Neutral): Fade the rip (Gap Up > 3%)
        if 'SHORT_CALL' in criteria.preferred_strategies and gap_pct > 3.0:
             # Sell Call (OTM)
             res = await self.analyze_short_options(ticker, current_price, "C", profile)
             if res: found_opportunities.append(res)

        # Short Put (Bullish/Neutral): Buy the dip (Gap Down > 4%) OR Bullish Trend (Gap Up > 0.5% for Titans)
        if 'SHORT_PUT' in criteria.preferred_strategies:
             is_dip_buy = gap_pct < -4.0
             is_bullish_income = gap_pct > 0.5 and profile.name == "The_Titans"
             
             if is_dip_buy or is_bullish_income:
                 # Sell Put (OTM)
                 res = await self.analyze_short_options(ticker, current_price, "P", profile)
                 if res: found_opportunities.append(res)
            
        return found_opportunities

    async def run_deep_analysis(self, ticker: str, setup_info: Dict = None):
        """Run the detailed analysis on the scanner's existing read-only session."""
        setup = setup_info or {}
        strategy = str(setup.get('strategy') or '')
        option_type = 'C' if 'CALL' in strategy else 'P' if 'PUT' in strategy else None

        def progress_callback(step, total, message, module_name=None):
            self.status_message = f"analyzing {ticker}: [{step}/{total}] {message}"
            logger.info(self.status_message)

        async with self._analysis_lock:
            if not await self.connect():
                raise RuntimeError("No stated and connected IBKR session for the detailed analysis.")
            # ib_insync's synchronous facade must use the loop which owns IB.
            # The same loop keeps processing ticks while a request is pending.
            nest_asyncio.apply(asyncio.get_running_loop())
            try:
                if self.analysis_system is None:
                    self.analysis_system = OptionsAnalysisSystem(use_ibkr=True, ibkr_client=self._shared_ibkr_client)
                self.analysis_system.fetcher.ibkr_session_stated_by_user = self.ibkr_mode
                result = self.analysis_system.run_complete_analysis(
                    ticker=ticker,
                    strike=setup.get('strike'),
                    expiration=setup.get('expiry'),
                    option_type=option_type,
                    progress_callback=progress_callback,
                )
                self.status_message = f"Deep Analysis for {ticker} Completed."
                return result
            except Exception as exc:
                self.status_message = f"Analysis Failed: {exc}"
                raise

    async def _get_option_chain_definition(self, ticker: str):
        """Use one set of contract definitions for both rights during a scan."""
        symbol = ticker.strip().upper()
        if symbol in self._option_chain_definitions:
            return self._option_chain_definitions[symbol]
        contract = Stock(symbol, 'SMART', 'USD')
        if not await self.ib.qualifyContractsAsync(contract):
            return None
        chains = await self.ib.reqSecDefOptParamsAsync(contract.symbol, '', contract.secType, contract.conId)
        if not chains:
            return None
        chain = next((item for item in chains if item.exchange == 'SMART'), chains[0])
        self._option_chain_definitions[symbol] = chain
        return chain

    @staticmethod
    def _finite_positive_price(value) -> Optional[float]:
        if value is None or isinstance(value, bool):
            return None
        try:
            num = float(value)
        except (TypeError, ValueError):
            return None
        return num if math.isfinite(num) and 0 < num < 1e100 else None

    @staticmethod
    def _finite_number(value, *, max_abs: float = 1e100) -> Optional[float]:
        if value is None or isinstance(value, bool):
            return None
        try:
            num = float(value)
        except (TypeError, ValueError):
            return None
        return num if math.isfinite(num) and abs(num) < max_abs else None

    @staticmethod
    def _is_live_quote_type(ticker_data) -> bool:
        # M-09 & R2-M08: Reject None and bool (True == 1 in Python) consistently
        mdt = getattr(ticker_data, 'marketDataType', None)
        return not isinstance(mdt, bool) and mdt == 1

    async def _get_scanner_option_quote(self, contract):
        if not await self.ib.qualifyContractsAsync(contract):
            return None
        self.ib.reqMarketDataType(1)
        self._acquire_scanner_lease(contract, 'scanner_option_stream', '_get_scanner_option_quote')
        try:
            quote = self.ib.reqMktData(contract, '100,101,106', False, False)
            quote_ready_at = None
            for step in range(20):
                if not self.running:
                    return None
                await asyncio.sleep(0.1)
                bid = self._finite_positive_price(getattr(quote, 'bid', None))
                ask = self._finite_positive_price(getattr(quote, 'ask', None))
                has_two_sided = bid is not None and ask is not None and bid <= ask
                if not has_two_sided:
                    continue
                if not self._is_live_quote_type(quote):
                    return None
                if quote_ready_at is None:
                    quote_ready_at = step
                mg = getattr(quote, 'modelGreeks', None)
                raw_iv = getattr(mg, 'impliedVol', None) if mg is not None else None
                iv_val = self._finite_positive_price(raw_iv)
                if iv_val is None:
                    iv_val = self._finite_positive_price(getattr(quote, 'impliedVolatility', None))
                if iv_val is not None or (step - quote_ready_at >= 6):
                    return quote
            return None
        finally:
            self._release_scanner_lease(contract, 'scanner_option_stream', '_get_scanner_option_quote')

    async def analyze_options(self, ticker: str, stock_price: float, right: str, profile: StrategyProfile, target_strike_price: float = None) -> Optional[Dict]:
        """
        Fetch option chain and score the best contract.
        """
        chain = await self._get_option_chain_definition(ticker)
        if chain is None:
            return None
        selected_expiry = _select_scanner_expiration(chain.expirations)
        if selected_expiry is None:
            return None
        expiry, actual_dte = selected_expiry

        # Find Strikes
        strikes = [k for k in chain.strikes if k % 1 == 0 or k % 2.5 == 0] # Filter weird strikes
        
        if target_strike_price is not None:
            # We already have a specific strike from Volume Profile
            target_strikes = [k for k in strikes if abs(k - target_strike_price) < (stock_price * 0.10)]
            target_strike = min(target_strikes, key=lambda x: abs(x - target_strike_price)) if target_strikes else min(strikes, key=lambda x: abs(x - target_strike_price))
        elif right == 'C': # CALL
            target_strikes = [k for k in strikes if k >= stock_price * 0.95 and k <= stock_price * 1.05]
            if not target_strikes: return None
            target_strike = min(target_strikes, key=lambda x: abs(x - stock_price))
        else: # PUT
            target_strikes = [k for k in strikes if k <= stock_price * 1.05 and k >= stock_price * 0.95]
            if not target_strikes: return None
            target_strike = min(target_strikes, key=lambda x: abs(x - stock_price))
        
        # Get Option Market Data
        opt_contract = Option(ticker, expiry, target_strike, right, 'SMART')
        opt_data = await self._get_scanner_option_quote(opt_contract)
        if opt_data is None:
            return None

        # Run Analysis Module 26
        # Note: module26 expects certain args.
        # We can map IBKR data to what the analyzer needs.
        # Implied Vol and Greeks are in opt_data.modelGreeks; fall back to top-level impliedVolatility if present.
        mg = getattr(opt_data, 'modelGreeks', None)
        iv = self._finite_positive_price(getattr(mg, 'impliedVol', None) if mg is not None else None)
        if iv is None:
            iv = self._finite_positive_price(getattr(opt_data, 'impliedVolatility', None))
        if iv is None:
            return None
        
        premium = opt_data.ask
        
        raw_mult = getattr(opt_contract, 'multiplier', None)
        try:
            norm_mult = int(float(raw_mult)) if raw_mult is not None and not isinstance(raw_mult, bool) else None
        except (TypeError, ValueError):
            norm_mult = None

        analysis_result = {}
        if right == 'C':
            analysis_result = self.analyzer.analyze_long_call(
                stock_price=stock_price, strike_price=target_strike, premium=premium,
                days_to_expiration=actual_dte,
                iv=iv,
                contract_size=norm_mult,
            )
        else:
            analysis_result = self.analyzer.analyze_long_put(
                stock_price=stock_price, strike_price=target_strike, premium=premium,
                days_to_expiration=actual_dte,
                iv=iv,
                contract_size=norm_mult,
            )
            
        # Check Score
        score = analysis_result.get('score', {}).get('total_score', 0)
        
        if score > 60: # Threshold
            return {
                'ticker': ticker,
                'profile': profile.name,
                'strategy': f"LONG_{right == 'C' and 'CALL' or 'PUT'}",
                'strike': target_strike,
                'expiry': expiry,
                'price': stock_price,
                'premium': premium,
                'score': score,
                'analysis': analysis_result
            }
        return None

    async def analyze_short_options(self, ticker: str, stock_price: float, right: str, profile: StrategyProfile, target_strike_price: float = None) -> Optional[Dict]:
        """
        Analyze Short Call/Put opportunities.
        """
        chain = await self._get_option_chain_definition(ticker)
        if chain is None:
            return None

        selected_expiry = _select_scanner_expiration(chain.expirations)
        if selected_expiry is None:
            return None
        expiry, days_to_expiry = selected_expiry

        # Find Strikes (OTM) - always sort chain.strikes (set) before indexing (P0-19)
        strikes = sorted(k for k in chain.strikes if k % 1 == 0 or k % 2.5 == 0)
        
        if target_strike_price is not None:
            target_strikes = [k for k in strikes if abs(k - target_strike_price) < (stock_price * 0.10)]
            target_strike = min(target_strikes, key=lambda x: abs(x - target_strike_price)) if target_strikes else min(strikes, key=lambda x: abs(x - target_strike_price))
        elif right == 'C': # Short Call -> Want OTM (Strike > Price)
            target_strikes = [k for k in strikes if k > stock_price * 1.05 and k < stock_price * 1.15]
            if not target_strikes: return None
            target_strike = target_strikes[0]
        else: # Short Put -> Want OTM (Strike < Price)
            target_strikes = [k for k in strikes if k < stock_price * 0.95 and k > stock_price * 0.85]
            if not target_strikes: return None
            target_strike = target_strikes[-1]
        
        # Get Data
        opt_contract = Option(ticker, expiry, target_strike, right, 'SMART')
        opt_data = await self._get_scanner_option_quote(opt_contract)
        if opt_data is None:
            return None

        mg = getattr(opt_data, 'modelGreeks', None)
        iv = self._finite_positive_price(getattr(mg, 'impliedVol', None) if mg is not None else None)
        if iv is None:
            iv = self._finite_positive_price(getattr(opt_data, 'impliedVolatility', None))
        delta = self._finite_number(getattr(mg, 'delta', None) if mg is not None else None)
        theta = self._finite_number(getattr(mg, 'theta', None) if mg is not None else None)
        if iv is None or delta is None or theta is None:
            return None

        premium = opt_data.bid
        
        # Run short analysis with the calendar-day expiry horizon.
        
        if right == 'C':
            analysis = self.short_analyzer.analyze_short_call(
                stock_price, target_strike, premium, days_to_expiry, delta, theta, iv
            )
        else:
            analysis = self.short_analyzer.analyze_short_put(
                stock_price, target_strike, premium, days_to_expiry, delta, theta, iv
            )
            
        score = analysis.get('score', {}).get('total_score', 0)
        
        if score > 60:
             return {
                'ticker': ticker,
                'profile': profile.name,
                'strategy': f"SHORT_{right == 'C' and 'CALL' or 'PUT'}",
                'strike': target_strike,
                'expiry': expiry,
                'price': stock_price,
                'premium': premium,
                'score': score,
                'analysis': analysis
            }
        return None

    async def scan_for_unusual_activity(self, ticker: str) -> List[Dict]:
        """
        異動期權偵測 (UOA) - 對一岇股票主動投放的 30-90 天期符進行分析
        檢測: Volume Spike / 高 Vol/OI 比率 / 機構大單
        """
        if not self.running:
            return []
        
        logger.info(f"[UOA] 檢查 {ticker} 的異動期權訊號...")
        results = []
        
        try:
            import pandas as pd
            from datetime import datetime
            
            chain = await self._get_option_chain_definition(ticker)
            if chain is None:
                return []

            # 選 30-90 天到期日
            from zoneinfo import ZoneInfo
            today = datetime.now(ZoneInfo('America/New_York'))
            today_str = today.strftime('%Y%m%d')
            expirations = sorted([exp for exp in chain.expirations if exp > today_str])
            target_exp = None
            for exp in expirations:
                # Compare dates in the same timezone-normalized domain.  The
                # old subtraction mixed a date-like expiry with an aware
                # datetime, which can fail or produce the wrong horizon around
                # midnight and daylight-saving transitions.
                dte = _scanner_calendar_days(exp, now=today)
                if 30 <= dte <= 90:
                    target_exp = exp
                    break
            if not target_exp:
                return []
            
            # 獲取股價 (Fix Batch B + P0-19 + C-05: leased + live type check + finite positive price + cleanup)
            contract = Stock(ticker, 'SMART', 'USD')
            await self.ib.qualifyContractsAsync(contract)
            self.ib.reqMarketDataType(1)
            self._acquire_scanner_lease(contract, 'scanner_uoa_stock_snapshot', 'scan_uoa_stock', is_snapshot=True)
            try:
                stk_data = self.ib.reqMktData(contract, '', True, False)
                await asyncio.sleep(1)
                if not self._is_live_quote_type(stk_data):
                    return []
                current_price = (
                    self._finite_positive_price(getattr(stk_data, 'last', None))
                    or self._finite_positive_price(getattr(stk_data, 'close', None))
                    or 0.0
                )
            finally:
                self._release_scanner_lease(contract, 'scanner_uoa_stock_snapshot', 'scan_uoa_stock', is_snapshot=True)
            if current_price <= 0:
                return []
            
            # 獲取期權鎔定賃 (ATM 上下各 10%)
            strikes = sorted([k for k in chain.strikes
                              if current_price * 0.90 <= k <= current_price * 1.10])
            if not strikes:
                return []
            
            # 分別獲取 Call / Put 快照
            all_rows_call = []
            all_rows_put = []
            
            # 選取距離 ATM 最近的最多 10 個履約價（避免 strikes[:10] 只掃到最低價）
            strikes_near_atm = sorted(strikes, key=lambda k: abs(k - current_price))[:10]
            for strike in sorted(strikes_near_atm):  # 限制 10 個履約價，避免超載
                for right in ('C', 'P'):
                    opt = Option(ticker, target_exp, strike, right, 'SMART')
                    subscribed = False
                    try:
                        await self.ib.qualifyContractsAsync(opt)
                        self.ib.reqMarketDataType(1)
                        self._acquire_scanner_lease(opt, 'scanner_uoa_option_stream', 'scan_uoa_option')
                        subscribed = True
                        opt_data = self.ib.reqMktData(opt, '100,101', False, False)
                        await asyncio.sleep(0.2)
                        if not self._is_live_quote_type(opt_data):
                            continue

                        vol = self._finite_number(getattr(opt_data, 'volume', None))
                        oi_attr = 'callOpenInterest' if right == 'C' else 'putOpenInterest'
                        oi = self._finite_number(getattr(opt_data, oi_attr, None))
                        last = (
                            self._finite_positive_price(getattr(opt_data, 'last', None))
                            or self._finite_positive_price(getattr(opt_data, 'close', None))
                        )

                        row = {
                            'strike': strike,
                            'volume': vol if (vol is not None and vol >= 0) else None,
                            'openInterest': oi if (oi is not None and oi >= 0) else None,
                            'lastPrice': last,
                        }
                        if right == 'C':
                            all_rows_call.append(row)
                        else:
                            all_rows_put.append(row)
                    except Exception:
                        continue
                    finally:
                        if subscribed:
                            self._release_scanner_lease(opt, 'scanner_uoa_option_stream', 'scan_uoa_option')
            
            calls_df = pd.DataFrame(all_rows_call) if all_rows_call else pd.DataFrame()
            puts_df = pd.DataFrame(all_rows_put) if all_rows_put else pd.DataFrame()
            
            # 執行 UOA 分析
            uoa_result = self.uoa_analyzer.analyze_chain(calls_df, puts_df)
            
            for signal in uoa_result.get('calls', []) + uoa_result.get('puts', []):
                if signal.strength >= 60:  # 只國報高分訊號
                    results.append({
                        'ticker': ticker,
                        'profile': 'UOA_Scanner',
                        'strategy': f"異動_{'CALL' if signal.option_type == 'call' else 'PUT'}",
                        'strike': signal.strike,
                        'expiry': target_exp,
                        'price': current_price,
                        'premium': signal.metrics.get('premium', 0),
                        'score': signal.strength,
                        'signal_type': signal.signal_type,
                        'description': signal.description,
                        'analysis': signal.to_dict()
                    })
                    logger.info(f"  ⚡ [UOA] {ticker} 異動訊號: {signal.description}")
        
        except Exception as e:
            logger.warning(f"[UOA] {ticker} 分析失敗: {e}")
        
        return results

    async def run_loop(self, selected_strategies: List[str] = None, single_pass: bool = False):
        """Main Loop: UOA-First Pipeline"""
        logger.info("啟動掃描服務 (UOA-First 模式)...")
        import pandas as pd
        from datetime import datetime, timedelta
        
        # Filter profiles based on selection
        active_profiles = list(ALL_PROFILES.values()) 
        if selected_strategies:
            active_profiles = [p for p in active_profiles if p.name in selected_strategies]
            logger.info(f"已選擇策略: {selected_strategies}")
        
        try:
            while self.running:
                self._option_chain_definitions.clear()
                if not self.is_connected:
                    await self.connect()
                    
                if not self.ib.isConnected():
                    logger.error("IBKR 未連接，等待重試...")
                    await asyncio.sleep(10)
                    continue

                all_opportunities = []
                
                # Part 1: UOA 首重掃描
                logger.info("[UOA] 開始從選定策略名單中偵測異動期權...")
                all_tickers = set()
                profile_mapping = {}
                for profile in active_profiles:
                    tickers = await self.get_candidates_for_profile(profile.name, profile)
                    for t in tickers:
                        all_tickers.add(t)
                        if t not in profile_mapping:
                            profile_mapping[t] = profile
                
                logger.info(f"========== 啟動 UOA 第一階段掃描 ({len(all_tickers)} 支股票) ==========")
                for ticker in all_tickers:
                    if not self.running: break
                    
                    # 1. 第一層過濾: UOA 異動偵測 (Smart Money)
                    uoa_opps = await self.scan_for_unusual_activity(ticker)
                    if not uoa_opps:
                        continue
                        
                    # 找出最強的一個訊號
                    best_uoa = sorted(uoa_opps, key=lambda x: x['score'], reverse=True)[0]
                    direction = 'CALL' if 'CALL' in best_uoa['strategy'] else 'PUT'
                    
                    logger.info(f"  ⚡ {ticker} 發現強烈異動 ({direction}, Score: {best_uoa['score']})，進入技術面確認...")
                    
                    # 2. 第二層確認: 讀取 K 線進行多重均線與籌碼分析
                    contract = Stock(ticker, 'SMART', 'USD')
                    await self.ib.qualifyContractsAsync(contract)
                    
                    self.ib.reqMarketDataType(1)
                    self._acquire_scanner_lease(contract, 'scanner_loop_stock_snapshot', 'run_loop', is_snapshot=True)
                    try:
                        stk_data = self.ib.reqMktData(contract, '', True, False)
                        await asyncio.sleep(1)
                        if not self._is_live_quote_type(stk_data):
                            continue
                        current_price = (
                            self._finite_positive_price(getattr(stk_data, 'last', None))
                            or self._finite_positive_price(getattr(stk_data, 'close', None))
                        )
                    finally:
                        self._release_scanner_lease(contract, 'scanner_loop_stock_snapshot', 'run_loop', is_snapshot=True)
                    if not current_price: continue

                    bars = await self.ib.reqHistoricalDataAsync(
                        contract, endDateTime='', durationStr='1 Y',
                        barSizeSetting='1 day', whatToShow='TRADES', useRTH=True
                    )
                    
                    if not bars or len(bars) < 50:
                        logger.warning(f"  {ticker} 歷史數據不足，跳過技術面確認。")
                        continue
                        
                    df = pd.DataFrame([{
                        'Date': b.date, 'Open': b.open, 'High': b.high, 
                        'Low': b.low, 'Close': b.close, 'Volume': b.volume
                    } for b in bars])
                    df.set_index('Date', inplace=True)
                    
                    # 技術面趨勢分析
                    tech_result = self.tech_analyzer.analyze(ticker, df, current_price=current_price)
                    daily_trend = tech_result.daily_trend.trend # 'Bullish', 'Bearish', 'Neutral'
                    
                    # 趨勢必須支持異動方向
                    if direction == 'CALL' and daily_trend != 'Bullish':
                        logger.info(f"  {ticker} 放棄: UOA(Call) 與均線趨勢({daily_trend})衝突。")
                        continue
                    if direction == 'PUT' and daily_trend != 'Bearish':
                        logger.info(f"  {ticker} 放棄: UOA(Put) 與均線趨勢({daily_trend})衝突。")
                        continue
                        
                    # 籌碼分佈分析 (POC/HVN)
                    vp_result = self.volume_profile.analyze(ticker, df, current_price=current_price)
                    if not vp_result: continue
                    
                    # 3. 第三層: 基於 POC/HVN 的精準行使價選擇
                    target_strike = current_price
                    if direction == 'CALL':
                        supports = vp_result.get_support_levels(current_price)
                        if supports:
                            target_strike = supports[0] # 取最靠近現價的下方支撐
                            logger.info(f"  {ticker} 趨勢吻合！尋找到下方籌碼支撐位: {target_strike:.2f}")
                        else:
                            target_strike = current_price * 0.95
                    else:
                        resistances = vp_result.get_resistance_levels(current_price)
                        if resistances:
                            target_strike = resistances[0] # 取最靠近現價的上方阻力
                            logger.info(f"  {ticker} 趨勢吻合！尋找到上方籌碼阻力位: {target_strike:.2f}")
                        else:
                            target_strike = current_price * 1.05
                            
                    # 4. 生成選中的期權機會
                    profile = profile_mapping.get(ticker)
                    if not profile: continue
                    
                    # 分析 Long 方向 (如果 Profile 支持)
                    if 'LONG_CALL' in profile.criteria.preferred_strategies and direction == 'CALL':
                        res = await self.analyze_options(ticker, current_price, "C", profile, target_strike_price=target_strike)
                        if res: 
                            res['reasoning'] = f"UOA偵測 + {daily_trend}確認 + 支撐位({target_strike:.2f})"
                            res['uoa_score'] = best_uoa['score']
                            all_opportunities.append(res)
                            
                    if 'LONG_PUT' in profile.criteria.preferred_strategies and direction == 'PUT':
                        res = await self.analyze_options(ticker, current_price, "P", profile, target_strike_price=target_strike)
                        if res: 
                            res['reasoning'] = f"UOA偵測 + {daily_trend}確認 + 阻力位({target_strike:.2f})"
                            res['uoa_score'] = best_uoa['score']
                            all_opportunities.append(res)
                            
                    # 分析 Short 放向防守 (如果 Profile 支持)
                    if 'SHORT_PUT' in profile.criteria.preferred_strategies and direction == 'CALL':
                        res = await self.analyze_short_options(ticker, current_price, "P", profile, target_strike_price=target_strike)
                        if res: 
                            res['reasoning'] = f"UOA大單看漲 + {daily_trend}確認 + 賣出支撐區間Put防守({target_strike:.2f})"
                            res['uoa_score'] = best_uoa['score']
                            all_opportunities.append(res)
                            
                    if 'SHORT_CALL' in profile.criteria.preferred_strategies and direction == 'PUT':
                        res = await self.analyze_short_options(ticker, current_price, "C", profile, target_strike_price=target_strike)
                        if res: 
                            res['reasoning'] = f"UOA大單看跌 + {daily_trend}確認 + 賣出阻力區間Call防守({target_strike:.2f})"
                            res['uoa_score'] = best_uoa['score']
                            all_opportunities.append(res)
                            
                # Output Results
                if all_opportunities:
                    # [Phase 5] Auto Fetch Dark Pool for top 3 before saving
                    all_opportunities = await self._fetch_dark_pool_top_candidates(all_opportunities)
                    
                    # Sanitize data to remove NaNs before usage
                    clean_opps = self.sanitize_data(all_opportunities)
                    self.latest_opportunities = clean_opps # Update in-memory for Web UI
                    self.last_scan_time = datetime.now()
                    self.status_message = f"Scan Complete. Found {len(clean_opps)} opportunities."
                    logger.info(f"掃描完成! 發現 {len(clean_opps)} 個機會")
                    
                    # [NEW] Phase E: Trigger Deep Analysis for Top 1 Pick
                    try:
                        if clean_opps:
                            top_opp = sorted(clean_opps, key=lambda x: x.get('score', 0), reverse=True)[0]
                            logger.info(f"🏆 自動觸發 Top 1 候選標的深度分析 (40 模組): {top_opp['ticker']}")
                            await self.run_deep_analysis(top_opp['ticker'], setup_info=top_opp)
                    except Exception as e:
                        logger.error(f"Failed to auto-trigger deep analysis: {e}")

                    # Save to file as backup
                    try:
                        write_text_atomic(
                            OUTPUT_FILE,
                            json.dumps(clean_opps, default=str, indent=4, ensure_ascii=False) + "\n",
                        )
                        # Save to SQLite
                        self.db.bulk_insert(clean_opps)
                    except Exception as e:
                        logger.error(f"Failed to save results: {e}")
                else:
                    self.last_scan_time = datetime.now()
                    self.status_message = "Scan Complete. No opportunities found."
                    logger.info("本輪掃描未發現高分機會。")
                    try:
                        write_text_atomic(OUTPUT_FILE, "[]\n")
                    except Exception as e:
                        logger.error(f"Failed to clear results file: {e}")
                    
                if single_pass:
                    logger.info("Single pass complete. Exiting loop.")
                    break
                    
                # Wait interval
                for _ in range(SCAN_INTERVAL):
                    if not self.running: break
                    
                    # Check connection health periodically
                    if not self.ib.isConnected():
                         logger.warning("IBKR Disconnected! Attempting reconnect...")
                         await self.connect()

                    await asyncio.sleep(1)
                    
        except KeyboardInterrupt:
            logger.info("Scanner Service Stopped")
        except Exception as e:
            logger.error(f"Scanner Loop Error: {e}")
        finally:
            self.running = False
            async with self._analysis_lock:
                mgr = self._scanner_sub_mgr()
                if hasattr(mgr, 'release_all'):
                    mgr.release_all()
                self.ib.disconnect()
                self.is_connected = False

    async def run_loop_technical(self, selected_strategies: List[str] = None, single_pass: bool = False):
        """Technical-First Pipeline (RSI, MACD, MA, Vol Profile) - 適用於盤前或無期權即時異動環境"""
        logger.info("啟動掃描服務 (Technical-First 模式)...")
        import pandas as pd
        from datetime import datetime
        
        active_profiles = list(ALL_PROFILES.values()) 
        if selected_strategies:
            active_profiles = [p for p in active_profiles if p.name in selected_strategies]
            logger.info(f"已選擇策略: {selected_strategies}")
            
        try:
            while self.running:
                self._option_chain_definitions.clear()
                if not self.is_connected:
                    await self.connect()
                if not self.ib.isConnected():
                    logger.error("IBKR 未連接，等待重試...")
                    await asyncio.sleep(10)
                    continue

                all_opportunities = []
                all_tickers = set()
                profile_mapping = {}
                for profile in active_profiles:
                    tickers = await self.get_candidates_for_profile(profile.name, profile)
                    for t in tickers:
                        all_tickers.add(t)
                        if t not in profile_mapping:
                            profile_mapping[t] = profile

                logger.info(f"========== 啟動 Technical-First 掃描 ({len(all_tickers)} 支股票) ==========")
                for ticker in all_tickers:
                    if not self.running: break
                    
                    try:
                        contract = Stock(ticker, 'SMART', 'USD')
                        await self.ib.qualifyContractsAsync(contract)
                        
                        self.ib.reqMarketDataType(1)
                        self._acquire_scanner_lease(contract, 'scanner_tech_stock_snapshot', 'run_loop_technical', is_snapshot=True)
                        try:
                            stk_data = self.ib.reqMktData(contract, '', True, False)
                            await asyncio.sleep(1)
                            if not self._is_live_quote_type(stk_data):
                                continue
                            current_price = (
                                self._finite_positive_price(getattr(stk_data, 'last', None))
                                or self._finite_positive_price(getattr(stk_data, 'close', None))
                            )
                        finally:
                            self._release_scanner_lease(contract, 'scanner_tech_stock_snapshot', 'run_loop_technical', is_snapshot=True)
                        if not current_price: continue
                        
                        bars = await self.ib.reqHistoricalDataAsync(
                            contract, endDateTime='', durationStr='1 Y',
                            barSizeSetting='1 day', whatToShow='TRADES', useRTH=True
                        )
                        if not bars or len(bars) < 50:
                            continue
                            
                        df = pd.DataFrame([{
                            'Date': b.date, 'Open': b.open, 'High': b.high, 
                            'Low': b.low, 'Close': b.close, 'Volume': b.volume
                        } for b in bars])
                        df.set_index('Date', inplace=True)
                        
                        # 1. 技術面趨勢分析 (MA, RSI, MACD)
                        tech_result = self.tech_analyzer.analyze(ticker, df, current_price=current_price)
                        daily_trend = tech_result.daily_trend.trend # 'Bullish', 'Bearish', 'Neutral'
                        rsi = tech_result.daily_trend.rsi or 50.0
                        
                        if daily_trend == 'Neutral':
                            continue
                            
                        # 2. 籌碼分佈分析 (POC/HVN)
                        vp_result = self.volume_profile.analyze(ticker, df, current_price=current_price)
                        if not vp_result: continue
                        
                        profile = profile_mapping.get(ticker)
                        if not profile: continue
                        
                        logger.info(f"  > {ticker} 趨勢: {daily_trend}, RSI: {rsi:.1f}, POC: {vp_result.poc:.2f}")
                        
                        # 3. 決策邏輯
                        target_strike = current_price
                        reasoning = ""
                        
                        # Bullish (避免 RSI 超買)
                        if daily_trend == 'Bullish' and rsi < 70:
                            supports = vp_result.get_support_levels(current_price)
                            if supports:
                                target_strike = max(supports)
                            else:
                                target_strike = vp_result.poc
                                
                            reasoning = f"Tech 看漲 (RSI:{rsi:.1f}) + 籌碼支撐({target_strike:.2f})"
                            
                            if 'LONG_CALL' in profile.criteria.preferred_strategies:
                                res = await self.analyze_options(ticker, current_price, "C", profile, target_strike_price=target_strike)
                                if res: 
                                    res['reasoning'] = reasoning; res['uoa_score'] = 0; all_opportunities.append(res)
                            if 'SHORT_PUT' in profile.criteria.preferred_strategies:
                                res = await self.analyze_short_options(ticker, current_price, "P", profile, target_strike_price=target_strike)
                                if res: 
                                    res['reasoning'] = reasoning; res['uoa_score'] = 0; all_opportunities.append(res)
                                    
                        # Bearish (避免 RSI 超賣)
                        elif daily_trend == 'Bearish' and rsi > 30:
                            resistances = vp_result.get_resistance_levels(current_price)
                            if resistances:
                                target_strike = min(resistances)
                            else:
                                target_strike = vp_result.poc
                                
                            reasoning = f"Tech 看跌 (RSI:{rsi:.1f}) + 籌碼阻力({target_strike:.2f})"
                            
                            if 'LONG_PUT' in profile.criteria.preferred_strategies:
                                res = await self.analyze_options(ticker, current_price, "P", profile, target_strike_price=target_strike)
                                if res: 
                                    res['reasoning'] = reasoning; res['uoa_score'] = 0; all_opportunities.append(res)
                            if 'SHORT_CALL' in profile.criteria.preferred_strategies:
                                res = await self.analyze_short_options(ticker, current_price, "C", profile, target_strike_price=target_strike)
                                if res: 
                                    res['reasoning'] = reasoning; res['uoa_score'] = 0; all_opportunities.append(res)
                                    
                    except Exception as e:
                        logger.warning(f"  {ticker} Technical 掃描錯誤: {e}")

                # output
                if all_opportunities:
                    # [Phase 5] Auto Fetch Dark Pool for top 3 before saving
                    all_opportunities = await self._fetch_dark_pool_top_candidates(all_opportunities)
                
                    clean_opps = self.sanitize_data(all_opportunities)
                    self.latest_opportunities = clean_opps
                    self.last_scan_time = datetime.now()
                    self.status_message = f"Tech Scan Complete. Found {len(clean_opps)} opportunities."
                    logger.info(f"技術面掃描完成! 發現 {len(clean_opps)} 個機會")
                    
                    # [NEW] Phase E: Trigger Deep Analysis for Top 1 Pick
                    try:
                        if clean_opps:
                            top_opp = sorted(clean_opps, key=lambda x: x.get('score', 0), reverse=True)[0]
                            logger.info(f"🏆 自動觸發 Top 1 候選標的技術面深度分析 (40 模組): {top_opp['ticker']}")
                            await self.run_deep_analysis(top_opp['ticker'], setup_info=top_opp)
                    except Exception as e:
                        logger.error(f"Failed to auto-trigger deep analysis in tech loop: {e}")

                    try:
                        write_text_atomic(
                            OUTPUT_FILE,
                            json.dumps(clean_opps, default=str, indent=4, ensure_ascii=False) + "\n",
                        )
                        self.db.bulk_insert(clean_opps)
                    except Exception as e:
                        logger.error(f"Failed to save results: {e}")
                else:
                    self.last_scan_time = datetime.now()
                    self.status_message = "Tech Scan Complete. No opportunities found."
                    logger.info("本輪技術面掃描未發現符合條件機會。")
                    try:
                        write_text_atomic(OUTPUT_FILE, "[]\n")
                    except Exception as e:
                        logger.error(f"Failed to clear results file: {e}")

                if single_pass:
                    logger.info("Single pass complete. Exiting loop.")
                    break
                
                for _ in range(SCAN_INTERVAL):
                    if not self.running: break
                    if not self.ib.isConnected(): await self.connect()
                    await asyncio.sleep(1)

        except KeyboardInterrupt:
            logger.info("Scanner Service Stopped")
        except Exception as e:
            logger.error(f"Technical Loop Error: {e}")
        finally:
            self.running = False
            async with self._analysis_lock:
                mgr = self._scanner_sub_mgr()
                if hasattr(mgr, 'release_all'):
                    mgr.release_all()
                self.ib.disconnect()
                self.is_connected = False

    def run(self):
        self.running = True
        asyncio.run(self.run_loop())

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Run the IBKR scanner service.")
    mode_group = parser.add_mutually_exclusive_group(required=True)
    mode_group.add_argument("--live", action="store_const", const="live", dest="mode")
    mode_group.add_argument("--paper", action="store_const", const="paper", dest="mode")
    args = parser.parse_args()
    SETTINGS.IBKR_SESSION_STATED_BY_USER = args.mode
    service = ScannerService(ibkr_mode=args.mode)
    service.run()
