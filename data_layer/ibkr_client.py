# data_layer/ibkr_client.py
"""
Interactive Brokers (IBKR) API 客戶端
支持 TWS 和 IB Gateway 連接

優化功能:
- 動態 Market Data Type 切換 (RTH vs 盤後)
- 完整 Generic Tick Tags 配置
- Greeks 數據收斂等待機制
- Underlying Price 驗證
- 數據質量評估
- 增強錯誤處理
"""

import logging
from utils.option_contract_terms import resolve_contract_multiplier
import time
import os
import re
import math
import socket
import threading
from contextlib import contextmanager
from typing import Dict, Optional, Any, Iterable, List, TypedDict
from datetime import datetime, date as dt_date, time as dt_time, timezone
import pytz
from data_layer.freshness import (
    DEFAULT_MAX_AGE_SECONDS,
    assess_freshness,
    is_usable_realtime,
    parse_timestamp,
)

logger = logging.getLogger(__name__)


def _ibkr_observation_timestamp(value: Any) -> Optional[str]:
    """Normalize IBKR's optional local tick-observation timestamp."""
    if isinstance(value, datetime) and value.tzinfo is None:
        value = value.astimezone()
    parsed = parse_timestamp(value)
    return parsed.isoformat(timespec='seconds') if parsed is not None else None

# ============================================================================
# TypedDict Definitions for Option Data Structures
# ============================================================================

class OptionGreeksData(TypedDict, total=False):
    """
    TypedDict for option Greeks data returned by get_option_greeks()
    
    This structure ensures consistent return types and provides type hints
    for downstream modules.
    """
    # Contract identification
    strike: float
    expiration: str
    option_type: str
    
    # Greeks
    delta: Optional[float]
    gamma: Optional[float]
    theta: Optional[float]
    vega: Optional[float]
    rho: Optional[float]
    
    # Volatility and prices
    impliedVol: Optional[float]
    undPrice: Optional[float]
    optPrice: Optional[float]
    pvDividend: Optional[float]
    
    # Quote data
    bid: Optional[float]
    ask: Optional[float]
    bid_size: Optional[int]
    ask_size: Optional[int]
    last: Optional[float]
    mid: Optional[float]
    
    # Volume and open interest
    volume: Optional[int]
    openInterest: Optional[int]
    
    # Metadata
    source: str
    greeks_source: str
    data_quality: str
    market_data_type: int
    outside_rth: bool
    greeks_converged: bool
    convergence_time: Optional[float]
    undPrice_valid: Optional[bool]
    
    # Warnings and quality indicators
    warnings: List[str]
    iv_spike_warning: Optional[bool]
    
    # Additional metadata
    metadata: Optional[Dict[str, Any]]
    iv_metadata: Optional[Dict[str, Any]]


class OptionQuoteData(TypedDict, total=False):
    """
    TypedDict for option quote data returned by get_option_quote()
    
    This structure ensures consistent return types for option quotes.
    """
    # Contract identification
    strike: float
    expiration: str
    option_type: str
    
    # Quote data
    bid: Optional[float]
    ask: Optional[float]
    last: Optional[float]
    mid: Optional[float]
    markPrice: Optional[float]
    bid_exchange: Optional[str]
    ask_exchange: Optional[str]
    last_exchange: Optional[str]
    exchange: Optional[str]
    
    # Volume and open interest
    volume: Optional[int]
    openInterest: Optional[int]
    
    # Greeks (if available)
    delta: Optional[float]
    gamma: Optional[float]
    theta: Optional[float]
    vega: Optional[float]
    impliedVolatility: Optional[float]
    undPrice: Optional[float]
    optPrice: Optional[float]
    pvDividend: Optional[float]
    greeks_source: Optional[str]
    
    # Metadata
    data_source: str
    data_quality: str
    market_data_type: int
    outside_rth: bool
    tick_tags_used: str
    
    # Warnings
    warnings: List[str]
    iv_spike_warning: Optional[bool]

# ============================================================================
# Market Data Type 常量
# ============================================================================
MARKET_DATA_TYPE_LIVE = 1           # 實時數據 (RTH 期間使用)
MARKET_DATA_TYPE_FROZEN = 2         # 凍結數據 (盤後使用，返回收盤價)
MARKET_DATA_TYPE_DELAYED = 3        # 延遲數據 (15-20分鐘延遲)
MARKET_DATA_TYPE_DELAYED_FROZEN = 4 # 延遲凍結數據

# ============================================================================
# RTH (Regular Trading Hours) 時間定義 - 美東時間
# ============================================================================
RTH_START = dt_time(9, 30)   # 09:30 ET
RTH_END = dt_time(16, 0)     # 16:00 ET
ET_TIMEZONE = pytz.timezone('America/New_York')

# ============================================================================
# Greeks 收斂參數
# ============================================================================
GREEKS_INITIAL_TIMEOUT = 10      # 初始等待時間（秒）
GREEKS_STABILIZATION_TIMEOUT = 3 # 穩定等待時間（秒）
GREEKS_STABILITY_TOLERANCE = 0.001  # Greeks 穩定性容差

# ============================================================================
# 價格驗證參數
# ============================================================================
PRICE_MISMATCH_THRESHOLD = 0.01  # 1% 價格偏差閾值
IV_SPIKE_THRESHOLD = 3.0         # 300% IV 異常閾值

# ============================================================================
# 錯誤處理參數
# ============================================================================
MAX_RECENT_ERRORS = 50
BACKOFF_BASE = 2.0
BACKOFF_MAX = 60.0

# ============================================================================
# Dark Pool 數據常量
# ============================================================================
DARK_POOL_TICK_TAGS   = '233,375'       # Tick 48 (rtVolume) + Tick 77 (rtTradeVolume)
DARK_POOL_VWAP_TAG    = '258'           # Tick 74 (VWAP) - 備用
DARK_POOL_EXCHANGE    = 'D'             # FINRA ADF / Dark Pool
DARK_POOL_BLOCK_SIZE  = 10_000          # 大單門檻（股數）

# ============================================================================
# Generic Tick Tags 完整配置
# 參考: https://interactivebrokers.github.io/tws-api/tick_types.html
# ============================================================================
TICK_TAGS_CONFIG = {
    'CORE': {
        # 期權交易核心數據 - 適用於股票和期權
        '100': 'Option Call/Put Volume (Tick 29,30)',
        '101': 'Option Call/Put Open Interest (Tick 27,28)',
        '104': 'Option Historical Volatility 30-day (Tick 23)',
        '106': 'Option Implied Volatility 30-day (Tick 24)',
    },
    'RECOMMENDED': {
        # 推薦的額外數據 - 適用於股票和期權
        '105': 'Average Option Volume (Tick 87)',
        '165': '52-Week High/Low + 90-day Avg Volume (Tick 15-21)',
        '232': 'Mark Price - Theoretical calculated value (Tick 37)',
        '233': 'RT Volume / Time & Sales (Tick 48) - 異動大單監測',
        '236': 'Shortable status + Shortable Shares (Tick 46,89) - 做空可用性',
    },
    'ADVANCED_OPTION_SAFE': {
        # 進階分析數據 - 適用於期權（排除新聞相關標籤）
        # '225': 'Auction Data - Volume/Price/Imbalance (Tick 34-36,61)',  # 需要額外訂閱，Paper Trading 不可用
        '293': 'Trade Count for the day (Tick 54)',
        '294': 'Trade Rate per minute (Tick 55)',
        '295': 'Volume Rate per minute (Tick 56)',
        '318': 'Last RTH Trade price (Tick 57)',
        '375': 'RT Trade Volume excluding unreportable (Tick 77)',
        '411': 'RT Historical Volatility 30-day (Tick 58)',
        '456': 'IB Dividends info (Tick 59)',
        '595': 'Short-Term Volume 3/5/10 minutes (Tick 63-65)',
    },
    'STOCK_ONLY': {
        # 僅適用於股票（不能用於期權）
        '292': 'News feed for contract (Tick 62) - 只能用於股票/指數/現金',
    }
}

def build_generic_tick_list(categories: List[str] = None, contract_type: str = 'option') -> str:
    """
    構建 Generic Tick Tags 字符串
    
    參數:
        categories: 要包含的類別列表，默認根據 contract_type 自動選擇
        contract_type: 'stock' 或 'option'，用於排除不適用的標籤
    
    返回:
        str: 逗號分隔的 tick tag 字符串
    """
    if categories is None:
        if contract_type == 'stock':
            # 股票可以使用所有標籤，包括新聞
            categories = ['CORE', 'RECOMMENDED', 'ADVANCED_OPTION_SAFE', 'STOCK_ONLY']
        else:
            # 期權不能使用新聞相關標籤（會導致 Error 10094）
            categories = ['CORE', 'RECOMMENDED', 'ADVANCED_OPTION_SAFE']
    
    tags = []
    for category in categories:
        if category in TICK_TAGS_CONFIG:
            tags.extend(TICK_TAGS_CONFIG[category].keys())
    
    # 按數字排序並去重
    return ','.join(sorted(set(tags), key=int))


def resolve_ibkr_connection_target(mode: str, host: str = None, port: int = None) -> Dict[str, Any]:
    """Resolve the effective IBKR connection target."""
    normalized_mode = str(mode or '').strip().lower()
    if normalized_mode not in {'paper', 'live'}:
        raise ValueError("IBKR mode must be explicitly stated as 'live' or 'paper'")

    resolved_host = host or os.getenv('IBKR_HOST', '127.0.0.1')
    if port is None:
        env_key = 'IBKR_PORT_LIVE' if normalized_mode == 'live' else 'IBKR_PORT_PAPER'
        default_port = 4001 if normalized_mode == 'live' else 4002
        resolved_port = int(os.getenv(env_key, default_port))
    else:
        resolved_port = int(port)

    platform = 'TWS' if resolved_port in {7496, 7497} else 'IB Gateway'
    mode_label = 'Live Trading' if normalized_mode == 'live' else 'Paper Trading'

    return {
        'host': resolved_host,
        'port': resolved_port,
        'mode': normalized_mode,
        'mode_label': mode_label,
        'platform': platform,
        'descriptor': f"{mode_label} via {platform} ({resolved_host}:{resolved_port})",
    }


_IBKR_MODE_PORTS = {
    'paper': frozenset({4002, 7497}),
    'live': frozenset({4001, 7496}),
}


def validate_ibkr_session_target(
    mode: str,
    host: str = None,
    port: int = None,
) -> Dict[str, Any]:
    """Resolve and verify one immutable Gateway/TWS session target.

    A mode statement is meaningful only when the selected port belongs to that
    mode.  Opposite-mode and unknown ports are rejected before an API client
    can be constructed, even if an environment override attempts to alias them.
    """
    target = resolve_ibkr_connection_target(mode=mode, host=host, port=port)
    normalized_mode = target['mode']
    selected_port = int(target['port'])
    opposite_mode = 'paper' if normalized_mode == 'live' else 'live'
    if selected_port in _IBKR_MODE_PORTS[opposite_mode]:
        raise ValueError(
            f"IBKR port {selected_port} contradicts stated {normalized_mode} mode"
        )
    if selected_port in _IBKR_MODE_PORTS[normalized_mode]:
        target['session_verification'] = 'verified_standard_port'
        return target

    raise ValueError(
        f"IBKR port {selected_port} is unknown for stated {normalized_mode} mode"
    )


def build_ibkr_session_statement(
    *,
    mode: str,
    host: str = None,
    port: int = None,
    account_id: str = None,
    client_id: int,
) -> Dict[str, Any]:
    """Create the immutable per-run session identity recorded in artifacts."""
    target = validate_ibkr_session_target(mode=mode, host=host, port=port)
    return {
        'mode': target['mode'],
        'host': target['host'],
        'port': int(target['port']),
        'account_id': str(account_id).strip() if account_id else None,
        'client_id': int(client_id),
        'read_only': True,
        'session_verification': target['session_verification'],
    }


def validate_ibkr_client_session(
    client: Any,
    *,
    stated_mode: str,
    expected_host: str = None,
    expected_port: int = None,
    expected_account_id: str = None,
    expected_client_id: int = None,
) -> Dict[str, Any]:
    """Verify a shared client against the immutable run statement."""
    statement = build_ibkr_session_statement(
        mode=stated_mode,
        host=expected_host,
        port=expected_port,
        account_id=expected_account_id,
        client_id=expected_client_id if expected_client_id is not None
        else getattr(client, 'client_id', None),
    )
    actual = {
        'mode': str(getattr(client, 'mode', '') or '').strip().lower(),
        'host': getattr(client, 'host', None),
        'port': getattr(client, 'port', None),
        'client_id': getattr(client, 'client_id', None),
        'account_id': getattr(client, 'account_id', None),
        'read_only': getattr(client, 'read_only', True),
    }
    mismatches = []
    for field in ('mode', 'host', 'port', 'client_id'):
        if str(actual[field]) != str(statement[field]):
            mismatches.append(field)
    if statement['account_id'] and actual['account_id'] not in (None, statement['account_id']):
        mismatches.append('account_id')
    if actual['read_only'] is not True:
        mismatches.append('read_only')
    if mismatches:
        raise ValueError(
            'IBKR shared client session mismatch: ' + ','.join(mismatches)
        )
    return statement


def normalize_ibkr_expiration(expiration: Any) -> Dict[str, str]:
    """Normalize supported expiration inputs into canonical and IBKR formats."""
    if isinstance(expiration, datetime):
        exp_date = expiration.date()
    elif isinstance(expiration, dt_date):
        exp_date = expiration
    else:
        raw_value = str(expiration or '').strip()
        if not raw_value:
            raise ValueError('Expiration is required')

        cleaned_value = re.sub(r'\s+', '', raw_value)
        exp_date = None

        for fmt in ('%Y-%m-%d', '%Y/%m/%d', '%Y%m%d'):
            try:
                exp_date = datetime.strptime(cleaned_value, fmt).date()
                break
            except ValueError:
                continue

        if exp_date is None:
            digits_only = re.sub(r'\D', '', cleaned_value)
            if len(digits_only) != 8:
                raise ValueError(f'Unsupported expiration format: {expiration}')
            exp_date = datetime.strptime(digits_only, '%Y%m%d').date()

    return {
        'canonical': exp_date.strftime('%Y-%m-%d'),
        'ibkr': exp_date.strftime('%Y%m%d'),
    }


def is_ibkr_client_id_conflict(error_message: str = '', error_code: Optional[int] = None) -> bool:
    """Return True when the failure indicates an IBKR client-id collision."""
    if error_code == 326:
        return True

    normalized_message = str(error_message or '').strip().lower()
    if not normalized_message:
        return False

    return (
        'error 326' in normalized_message
        or (
            'already in use' in normalized_message
            and ('clientid' in normalized_message or 'client id' in normalized_message)
        )
    )


def probe_ibkr_api_ports(
    host: str = '127.0.0.1',
    ports: Optional[List[int]] = None,
    timeout: float = 0.35,
) -> Dict[int, bool]:
    """Probe local API listeners for a useful connection failure diagnostic.

    This only opens and closes a TCP socket. It does not perform an IBKR API
    handshake, request market data, synchronize the account, or submit orders.
    The helper is intentionally limited to the caller-supplied ports so it can
    also be used with non-default Gateway/TWS configurations.
    """
    candidate_ports = list(ports or [])
    status: Dict[int, bool] = {}
    for candidate in candidate_ports:
        try:
            port = int(candidate)
            with socket.create_connection((str(host), port), timeout=float(timeout)):
                status[port] = True
        except (OSError, TypeError, ValueError):
            try:
                status[int(candidate)] = False
            except (TypeError, ValueError):
                continue
    return status


def extract_ibkr_dividend_fields(div_info: Any) -> Dict[str, Any]:
    """Extract dividend fields from ib_insync Dividends objects or legacy CSV strings."""
    if not div_info:
        return {}

    annual_dividend = None
    next_annual_dividend = None
    next_dividend_date = None
    next_dividend_amount = None

    if any(hasattr(div_info, attr) for attr in ('past12Months', 'next12Months', 'nextDate', 'nextAmount')):
        annual_dividend = getattr(div_info, 'past12Months', None)
        next_annual_dividend = getattr(div_info, 'next12Months', None)
        next_dividend_date = getattr(div_info, 'nextDate', None)
        next_dividend_amount = getattr(div_info, 'nextAmount', None)
    else:
        parts = [part.strip() for part in str(div_info).split(',')]
        if len(parts) >= 1 and parts[0]:
            annual_dividend = parts[0]
        if len(parts) >= 2 and parts[1]:
            next_annual_dividend = parts[1]
        if len(parts) >= 3 and parts[2]:
            next_dividend_date = parts[2]
        if len(parts) >= 4 and parts[3]:
            next_dividend_amount = parts[3]

    def _to_float(value: Any) -> Optional[float]:
        if isinstance(value, bool) or value in (None, ''):
            return None
        try:
            numeric_value = float(value)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(numeric_value) or abs(numeric_value) >= 1e100:
            return None
        return numeric_value

    def _to_iso_date(value: Any) -> Optional[str]:
        if value in (None, ''):
            return None
        if isinstance(value, datetime):
            return value.date().isoformat()
        if isinstance(value, dt_date):
            return value.isoformat()

        text = str(value).strip()
        for fmt in ('%Y%m%d', '%Y-%m-%d', '%Y/%m/%d'):
            try:
                return datetime.strptime(text, fmt).date().isoformat()
            except ValueError:
                continue
        return text or None

    extracted = {}
    annual_dividend_value = _to_float(annual_dividend)
    if annual_dividend_value is not None:
        extracted['annual_dividend'] = annual_dividend_value

    next_annual_dividend_value = _to_float(next_annual_dividend)
    if next_annual_dividend_value is not None:
        extracted['next_annual_dividend'] = next_annual_dividend_value

    next_dividend_amount_value = _to_float(next_dividend_amount)
    if next_dividend_amount_value is not None:
        extracted['next_dividend_amount'] = next_dividend_amount_value

    next_dividend_date_value = _to_iso_date(next_dividend_date)
    if next_dividend_date_value:
        extracted['next_dividend_date'] = next_dividend_date_value

    return extracted


def normalize_ibkr_percentage_value(value: Any) -> Optional[float]:
    """Normalize IBKR volatility-style values to 0-100 percentage format."""
    if isinstance(value, bool) or value in (None, ''):
        return None

    try:
        numeric_value = float(value)
    except (TypeError, ValueError):
        return None

    if not math.isfinite(numeric_value) or abs(numeric_value) >= 1e100 or numeric_value < 0:
        return None

    if 0 < numeric_value < 1:
        return numeric_value * 100.0

    return numeric_value


def normalize_ibkr_model_iv_to_percent(value: Any) -> Optional[float]:
    """Normalize IBKR decimal volatility ticks (104/106/411/modelGreeks.impliedVol) to percent.

    Official IBKR TWS API spec: volatility ticks are always decimal ratios
    (e.g. 0.205 -> 20.5%, 1.08 -> 108.0%), with -1/-2/NaN/DBL_MAX sentinels.
    """
    if value in (None, ''):
        return None

    try:
        numeric_value = float(value)
    except (TypeError, ValueError):
        return None

    if not math.isfinite(numeric_value) or numeric_value <= 0 or numeric_value >= 1e100:
        return None

    return numeric_value * 100.0

# 嘗試導入 ib_insync（IBKR Python API）
try:
    from ib_insync import IB, Stock, Option, Forex, Contract, util
    IB_INSYNC_AVAILABLE = True
except ImportError:
    IB_INSYNC_AVAILABLE = False
    # 定義虛擬類以防止 NameError
    class Contract: pass
    class IB: pass
    class Stock: pass
    class Option: pass
    class Forex: pass
    logger.warning("! ib_insync 未安裝，IBKR 功能將不可用。安裝: pip install ib_insync")

# Import dataclass for TickByTickData
from dataclasses import dataclass, field
from typing import Generator


@dataclass
class TickByTickData:
    """
    Tick-by-Tick data structure for real-time market data
    
    Attributes:
        ticker: Stock symbol
        timestamp: Tick timestamp
        price: Trade price
        size: Trade size (shares)
        exchange: Exchange code ('D' for FINRA ADF/dark pools)
        tick_type: Type of tick ('Last', 'AllLast', 'BidAsk', 'MidPoint')
        tick_tags: Dictionary mapping tick tag IDs to values
    """
    ticker: str
    timestamp: datetime
    price: float
    size: int
    exchange: str
    tick_type: str
    tick_tags: Dict[int, Any] = field(default_factory=dict)
    
    def get_tag(self, tag_id: int) -> Any:
        """Get value for a specific tick tag ID"""
        return self.tick_tags.get(tag_id)
    
    def has_tag(self, tag_id: int) -> bool:
        """Check if a specific tick tag exists"""
        return tag_id in self.tick_tags
    
    def has_tags(self, *tag_ids: int) -> bool:
        """Check if all specified tick tags exist"""
        return all(tag_id in self.tick_tags for tag_id in tag_ids)


class IBKRClient:
    """

    Interactive Brokers 客戶端
    
    功能:
    - 連接 TWS 或 IB Gateway
    - 獲取實時期權數據
    - 獲取 Greeks (Delta, Gamma, Theta, Vega, Rho)
    - 獲取實時 Bid/Ask 價差
    - 自動重試和錯誤處理
    - 支持降級到其他數據源
    
    優化功能 (v2.0):
    - 動態 Market Data Type 切換 (RTH vs 盤後)
    - 完整 Generic Tick Tags 配置
    - Greeks 數據收斂等待機制
    - Underlying Price 驗證
    - 數據質量評估
    """
    
    OPTION_SNAPSHOT_BATCH_SIZE = 45
    OPTION_SNAPSHOT_BATCH_WAIT_SECONDS = 12
    OPTION_SNAPSHOT_UNDERLYING_RESERVE = 5

    def effective_total_market_data_lines(self) -> int:
        """Total market-data line budget (option batch + underlying reserve, R2-C01)."""
        raw_limit = os.getenv('IBKR_MAX_MKT_DATA_LINES', '').strip()
        if raw_limit:
            try:
                parsed = int(raw_limit)
                if parsed > 0:
                    return max(2, parsed)
            except ValueError:
                pass
        return self.OPTION_SNAPSHOT_BATCH_SIZE + self.OPTION_SNAPSHOT_UNDERLYING_RESERVE

    def effective_option_snapshot_batch_size(self) -> int:
        """Account-aware snapshot batch size with headroom for underlying ticks (H-10, R2-C01)."""
        total = self.effective_total_market_data_lines()
        return max(1, min(self.OPTION_SNAPSHOT_BATCH_SIZE, total - self.OPTION_SNAPSHOT_UNDERLYING_RESERVE))
    OPTION_CHAIN_STRUCTURE_CACHE_TTL_SECONDS = 300
    SMART_COMPONENT_MAPPING_LIMIT = 8
    SMART_COMPONENT_MAPPING_RETRY_SECONDS = 60
    SMART_COMPONENT_BATCH_TIMEOUT_SECONDS = 2.0

    def __init__(self, host: str = "127.0.0.1", port: int = None, 
                 client_id: int = 100, mode: str = None,
                 market_data_type: int = None,
                 tick_tag_categories: List[str] = None,
                 ib_instance=None, account_id: str = None): # New param
        """
        初始化 IBKR 客戶端
        
        參數:
            ...
            ib_instance: 現有的 IB 實例（用於共享連接）
        """
        if not IB_INSYNC_AVAILABLE:
            raise ImportError("ib_insync 未安裝，無法使用 IBKR 功能")
        
        connection_target = validate_ibkr_session_target(mode=mode, host=host, port=port)
        self.host = connection_target['host']
        port = connection_target['port']
        
        # 驗證端口配置
        common_ports = [4001, 4002, 7496, 7497]
        if port not in common_ports:
            logger.warning(f"! 端口 {port} 不在常見範圍內 {common_ports}")
            logger.warning("  常見端口配置:")
            logger.warning("    4002 - IB Gateway Paper Trading")
            logger.warning("    4001 - IB Gateway Live Trading")
            logger.warning("    7497 - TWS Paper Trading")
            logger.warning("    7496 - TWS Live Trading")
        
        self.port = port
        logger.info(
            f"Connecting to {connection_target['platform']} on "
            f"{self.host}:{port} ({connection_target['mode_label']})"
        )
        
        from data_layer.stream_manager import SubscriptionManager
        self.subscription_manager = SubscriptionManager(
            max_concurrent=self.effective_total_market_data_lines()
        )
        # 驗證 Client ID 範圍
        if client_id < 0 or client_id > 9999:
            logger.error(f"x Client ID {client_id} 超出有效範圍 (0-9999)")
            logger.warning("  建議使用 1-9999 範圍內的 Client ID")
        elif client_id == 0:
            logger.warning(f"! Client ID 0 是有效的但不推薦使用")
            logger.warning("  建議使用 1-9999 範圍內的 Client ID")
        
        self.client_id = client_id
        self.mode = connection_target['mode']
        # All analysis clients connect with ib_insync's readonly flag.  Keep
        # the invariant explicit so smoke tests and report governance can
        # verify it before any analysis work starts.
        self.read_only = True
        self.account_id = str(account_id).strip() if account_id else None
        self.session_statement = build_ibkr_session_statement(
            mode=self.mode, host=self.host, port=self.port,
            account_id=self.account_id, client_id=self.client_id,
        )
        self.ib = ib_instance if ib_instance else IB() # Use existing or create new
        self.connected = ib_instance.isConnected() if ib_instance else False
        self.last_error = None
        self.connection_attempts = 0
        self.max_connection_attempts = 3
        self._last_ib_error_code: Optional[int] = None
        self._last_ib_error_message: str = ''
        self._last_connect_error_code: Optional[int] = None
        self._last_connect_error_message: str = ''

        if getattr(self.ib, 'errorEvent', None):
            self.ib.errorEvent += self._handle_ib_error
        
        # 新增: Market Data Type 管理
        self._market_data_type_override = market_data_type
        self._current_market_data_type = None
        self._live_market_data_conflict_detected = False
        # Contract definitions change far less often than quotes. Keep the
        # contract-details response briefly so a bounded quote request followed
        # by a full-strike scan does not issue the same expensive IBKR query
        # twice for the same underlying and expiry.
        self._option_contract_structure_cache: Dict[str, Dict[str, Any]] = {}
        self._smart_component_maps: Dict[str, Dict[str, Any]] = {}
        
        # 新增: Generic Tick Tags 配置
        # 注意: 默認使用期權安全的標籤（不包含 Tag 292 新聞）
        self._tick_tag_categories = list(
            tick_tag_categories or ['CORE', 'RECOMMENDED', 'ADVANCED_OPTION_SAFE']
        )
        self._unknown_tick_tag_categories = [
            category for category in self._tick_tag_categories
            if category not in TICK_TAGS_CONFIG
        ]
        if self._unknown_tick_tag_categories:
            logger.warning(
                "Unknown IBKR tick-tag categories ignored: %s",
                ', '.join(self._unknown_tick_tag_categories),
            )
        self._generic_tick_list = build_generic_tick_list(self._tick_tag_categories, contract_type='option')
        # 為股票準備完整的 tick list（包含新聞）
        self._stock_tick_list = build_generic_tick_list(contract_type='stock')
        
        # 新增: 錯誤追蹤
        self._recent_errors: List[Dict] = []
        
        # 新增: 數據質量追蹤
        self._data_quality_tracker: Dict[str, Any] = {}
        
        # Fix Bug 1.9: Add connection status flag (renamed to avoid conflict with is_connected() method)
        self._connection_verified = False
        
        logger.info(f"IBKR 客戶端初始化: {self.host}:{port} (mode={mode}, client_id={client_id})")
        logger.info(f"  Generic Tick Tags (期權): {self._generic_tick_list}")

    def get_tick_tag_metadata(self) -> Dict[str, Any]:
        """Return configured and ignored tick-tag categories for provenance."""
        return {
            'configured_categories': list(self._tick_tag_categories),
            'unknown_categories': list(self._unknown_tick_tag_categories),
            'effective_option_tick_list': self._generic_tick_list,
            'status': 'warning' if self._unknown_tick_tag_categories else 'ok',
        }
    
    def _handle_ib_error(self, req_id: int, error_code: int, error_msg: str, contract=None):
        """Capture the latest IBKR error so connect retries can classify failures."""
        self._last_ib_error_code = error_code
        self._last_ib_error_message = str(error_msg or '')

        if error_code == 326:
            self._last_connect_error_code = error_code
            self._last_connect_error_message = self._last_ib_error_message
        elif error_code == 10197 and 'competing live session' in self._last_ib_error_message.lower():
            self._live_market_data_conflict_detected = True
            logger.warning(
                "IBKR live market data is blocked by a competing live session; "
                "falling back to delayed market data for this client."
            )
            if self._market_data_type_override is None:
                self._switch_to_delayed_market_data_for_live_conflict()

    def _test_connection(self) -> bool:
        """
        Test IBKR connection after initialization
        
        Returns:
            bool: True if connected, False otherwise
        """
        try:
            if self.ib and self.ib.isConnected():
                self._connection_verified = True
                logger.info(f"[OK] IBKR Gateway connection verified on port {self.port}")
                return True
            else:
                self._connection_verified = False
                logger.warning(f"[ERR] IBKR Gateway not connected on port {self.port}")
                return False
        except Exception as e:
            self._connection_verified = False
            error_msg = f"IBKR connection test failed: {type(e).__name__} - {str(e)}"
            logger.error(error_msg)
            self._record_error(0, error_msg, '_test_connection')
            return False
    
    def connect(self, timeout: int = 10, market_data_type: int = None) -> bool:
        """
        連接到 TWS/Gateway（帶指數退避重試和動態 Client ID 分配）
        
        參數:
            timeout: 連接超時時間（秒）
            market_data_type: 強制指定 Market Data Type，None 為自動判斷
        
        返回:
            bool: 是否成功連接
        """
        if self.is_connected():
            self.connected = True
            logger.info("IBKR 已連接，無需重複連接")
            return True
        if self.connected:
            logger.warning("IBKR socket 已斷開，重置過期連線狀態並重新連接")
            self.connected = False
            self._connection_verified = False
        
        if not IB_INSYNC_AVAILABLE:
            logger.error("x ib_insync 未安裝，無法連接 IBKR")
            return False
        
        # 指數退避重試參數
        base_delay = 2.0  # 初始等待時間（秒）
        max_delay = 30.0  # 最大等待時間（秒）
        
        # 動態 Client ID 分配參數
        original_client_id = self.client_id
        # Client ID is part of the immutable session statement.

        
        while self.connection_attempts < self.max_connection_attempts:
            try:
                self._last_connect_error_code = None
                self._last_connect_error_message = ''
                self._last_ib_error_code = None
                self._last_ib_error_message = ''

                # 計算當前嘗試的 Client ID
                current_client_id = original_client_id
                
                # 確保 Client ID 在有效範圍內 (1-9999)
                if current_client_id > 9999:
                    logger.error(f"x Client ID {current_client_id} 超出有效範圍 (1-9999)，無法繼續嘗試")
                    break
                
                self.ib.connect(
                    host=self.host,
                    port=self.port,
                    clientId=current_client_id,
                    timeout=timeout,
                    readonly=True,
                )
                
                if self.ib.isConnected():
                    self._smart_component_maps.clear()
                    self.connected = True
                    self.last_error = None
                    self._connection_verified = True  # Fix Bug 1.9: Set connection verified flag
                    self.connection_attempts = 0
                    
                    # 動態設置 Market Data Type
                    self._apply_market_data_type(market_data_type)
                    
                    logger.info(f"* IBKR 連接成功 ({self.mode} mode, Client ID: {current_client_id})")
                    logger.info("  數據源配置:")
                    logger.info(f"    - Market Data Type: {self._current_market_data_type} ({self._get_market_data_type_name()})")
                    logger.info(f"    - Generic Tick Tags: {self._generic_tick_list}")
                    logger.info(f"    - 當前是否 RTH: {self.is_rth()}")
                    return True
                else:
                    logger.warning("! IBKR 連接後狀態異常：未連接")
                    self.connection_attempts += 1
                    
            except Exception as e:
                error_code = self._last_connect_error_code or self._last_ib_error_code or 0
                error_msg = str(e).strip() or self._last_connect_error_message or self._last_ib_error_message or type(e).__name__
                connection_level_failure = (
                    error_code == 0
                    and any(token in error_msg.lower() for token in (
                        'connection refused', 'winerror 1225', '10061',
                        'timed out', 'timeout', 'no connection could be made',
                    ))
                )
                if connection_level_failure:
                    listener_status = probe_ibkr_api_ports(host=self.host, ports=[self.port])
                    open_ports = [port for port, is_open in listener_status.items() if is_open]
                    if open_ports:
                        error_msg = (
                            f"{error_msg}; TCP listener(s) detected on {open_ports}, "
                            f"but selected {self.host}:{self.port} is unavailable "
                            f"for {self.mode} mode"
                        )
                    else:
                        error_msg = (
                            f"{error_msg}; no IBKR API listener detected on "
                            f"{self.host}:4001/4002/7496/7497"
                        )
                self.last_error = error_msg
                self._record_error(error_code, error_msg, 'connect')
                
                # 檢查是否是 Client ID 衝突錯誤
                is_client_id_conflict = is_ibkr_client_id_conflict(
                    error_message=error_msg,
                    error_code=error_code,
                )

                try:
                    if self.ib.isConnected():
                        self.ib.disconnect()
                except Exception:
                    pass
                
                if is_client_id_conflict:
                    # A client-id collision is a session integrity failure.
                    # Never impersonate another run by silently changing IDs.
                    self.connection_attempts = self.max_connection_attempts
                    self.last_error = f"client_id_conflict: {error_msg}"
                    logger.error(
                        "IBKR client ID %s is already in use; refusing fallback IDs",
                        current_client_id,
                    )
                    return False

                self.connection_attempts += 1
                logger.warning(f"! IBKR connection failed (attempt {self.connection_attempts}/{self.max_connection_attempts}): {e}")
            # 如果還有重試機會，使用指數退避等待
            if self.connection_attempts < self.max_connection_attempts:
                # 計算指數退避延遲: base_delay * 2^(attempt-1)
                delay = min(base_delay * (2 ** (self.connection_attempts - 1)), max_delay)
                logger.info(f"  等待 {delay:.1f} 秒後重試...")
                time.sleep(delay)
        
        logger.error(f"x IBKR 連接失敗，已達最大重試次數 ({self.max_connection_attempts})。請檢查 TWS/Gateway 是否運行")
        return False
    
    # ========================================================================
    # RTH 和 Market Data Type 管理方法
    # ========================================================================
    
    def is_rth(self) -> bool:
        """
        檢查當前是否在正常交易時段 (Regular Trading Hours)
        
        RTH: 週一至週五 09:30-16:00 美東時間
        
        返回:
            bool: True 如果在 RTH 內
        """
        now_et = datetime.now(ET_TIMEZONE)
        current_time = now_et.time()
        weekday = now_et.weekday()
        
        # 週末不是 RTH (週六=5, 週日=6)
        if weekday >= 5:
            return False

        # 檢查美股休市日曆（如聖誕節、感恩節、獨立日）
        try:
            from utils.options_calendar import _cached_nyse_calendar
            cal = _cached_nyse_calendar()
            today_str = now_et.date().isoformat()
            sched = cal.schedule(start_date=today_str, end_date=today_str)
            if sched is None or len(sched) == 0:
                return False
            close_ts = sched.iloc[0]["market_close"]
            close_et = close_ts.to_pydatetime().astimezone(ET_TIMEZONE) if hasattr(close_ts, "to_pydatetime") else close_ts.astimezone(ET_TIMEZONE)
            return RTH_START <= current_time <= min(RTH_END, close_et.time())
        except Exception as exc:
            logger.warning("NYSE calendar lookup failed in is_rth: %s", exc)

        # 檢查時間範圍
        return RTH_START <= current_time <= RTH_END
    
    def _determine_market_data_type(self, user_override: int = None) -> int:
        """
        決定應使用的 Market Data Type
        
        優先級:
        1. 方法參數 user_override
        2. 初始化時的 _market_data_type_override
        3. 根據 RTH 自動判斷
        
        返回:
            int: Market Data Type (1=Live, 2=Frozen)
        """
        # 優先使用用戶指定
        if user_override is not None:
            return user_override
        
        if self._market_data_type_override is not None:
            return self._market_data_type_override
        if self._live_market_data_conflict_detected:
            return MARKET_DATA_TYPE_DELAYED if self.is_rth() else MARKET_DATA_TYPE_DELAYED_FROZEN
        
        # 自動判斷: RTH 用 Live，盤後用 Frozen
        return MARKET_DATA_TYPE_LIVE if self.is_rth() else MARKET_DATA_TYPE_FROZEN
    
    def _apply_market_data_type(self, user_override: int = None):
        """應用 Market Data Type 設置"""
        data_type = self._determine_market_data_type(user_override)
        self._current_market_data_type = data_type
        self.ib.reqMarketDataType(data_type)
        
        reason = "用戶指定" if (user_override or self._market_data_type_override) else ("RTH 期間" if self.is_rth() else "盤後時段")
        logger.info(f"  Market Data Type 設置為 {data_type} ({self._get_market_data_type_name()}) - {reason}")
    
    def _get_market_data_type_name(self) -> str:
        """獲取 Market Data Type 名稱"""
        names = {
            MARKET_DATA_TYPE_LIVE: 'Live',
            MARKET_DATA_TYPE_FROZEN: 'Frozen',
            MARKET_DATA_TYPE_DELAYED: 'Delayed',
            MARKET_DATA_TYPE_DELAYED_FROZEN: 'Delayed Frozen'
        }
        return names.get(self._current_market_data_type, 'Unknown')
    
    @property
    def market_data_type(self) -> int:
        """獲取當前 Market Data Type"""
        return self._current_market_data_type
    
    def set_market_data_type(self, data_type: int):
        """
        手動設置 Market Data Type
        
        參數:
            data_type: 1=Live, 2=Frozen, 3=Delayed, 4=Delayed Frozen
        """
        if not self.is_connected():
            logger.warning("! IBKR 未連接，無法設置 Market Data Type")
            return
        
        old_type = self._current_market_data_type
        self._current_market_data_type = data_type
        self.ib.reqMarketDataType(data_type)
        logger.info(f"Market Data Type 從 {old_type} 切換到 {data_type} ({self._get_market_data_type_name()})")

    def _switch_to_delayed_market_data_for_live_conflict(self) -> bool:
        """Switch to delayed/delayed-frozen quotes after IBKR 10197 errors."""
        if self._market_data_type_override is not None:
            return False
        if not self.is_connected():
            return False
        target_type = MARKET_DATA_TYPE_DELAYED if self.is_rth() else MARKET_DATA_TYPE_DELAYED_FROZEN
        if self._current_market_data_type in (MARKET_DATA_TYPE_DELAYED, MARKET_DATA_TYPE_DELAYED_FROZEN):
            return False

        old_type = self._current_market_data_type
        self._current_market_data_type = target_type
        self.ib.reqMarketDataType(target_type)
        logger.warning(
            "Market Data Type switched from %s to %s (%s) after IBKR 10197 live-session conflict.",
            old_type,
            target_type,
            "Delayed" if target_type == MARKET_DATA_TYPE_DELAYED else "Delayed Frozen",
        )
        return True
    
    def get_market_data_type(self) -> Dict[str, Any]:
        """
        Task 18.1: Get current market data type information
        
        Returns:
            dict: Market data type information including:
                - data_type: 'Live', 'Frozen', 'Delayed', etc.
                - code: Market data type code (1, 2, 3, 4)
                - is_rth: Whether currently in regular trading hours
                - timestamp: Current timestamp
        """
        from datetime import datetime, timezone
        
        return {
            'data_type': self._get_market_data_type_name(),
            'code': self._current_market_data_type,
            'is_rth': self.is_rth(),
            'timestamp': datetime.now(timezone.utc).isoformat()
        }
    
    def refresh_market_data_type(self):
        """根據當前時間刷新 Market Data Type"""
        if not self.is_connected():
            return
        
        new_type = self._determine_market_data_type()
        if new_type != self._current_market_data_type:
            self.set_market_data_type(new_type)
    
    # ========================================================================
    # 錯誤處理方法
    # ========================================================================
    
    def _record_error(self, error_code: int, error_msg: str, context: str = ''):
        """記錄錯誤"""
        error_record = {
            'timestamp': datetime.now().isoformat(),
            'code': error_code,
            'message': error_msg,
            'context': context
        }
        
        self._recent_errors.append(error_record)
        
        # 保持錯誤列表大小
        if len(self._recent_errors) > MAX_RECENT_ERRORS:
            self._recent_errors = self._recent_errors[-MAX_RECENT_ERRORS:]
        
        logger.error(f"IBKR Error [{error_code}]: {error_msg} ({context})")
    
    def get_recent_errors(self) -> List[Dict]:
        """獲取最近的錯誤記錄"""
        return self._recent_errors.copy()
    
    # ========================================================================
    # 數據質量評估方法
    # ========================================================================
    
    def _assess_data_quality(self, data: Dict) -> str:
        """
        評估數據質量
        
        返回:
            str: 'complete', 'partial', 或 'minimal'
        """
        required_fields = ['bid', 'ask', 'delta', 'gamma', 'theta', 'vega']
        optional_fields = ['volume', 'openInterest', 'undPrice', 'optPrice']

        # Quote and snapshot paths use both camelCase and snake_case IV keys.
        # Count the normalized IV value once instead of requiring one spelling.
        required_count = sum(1 for f in required_fields if data.get(f) is not None)
        iv_value = next(
            (data.get(key) for key in ('impliedVolatility', 'impliedVol', 'implied_volatility')
             if data.get(key) is not None),
            None,
        )
        required_count += 1 if iv_value is not None else 0
        
        required_total = len(required_fields) + 1  # normalized IV value
        if required_count == required_total:
            return 'complete'
        elif required_count >= required_total * 0.5:
            return 'partial'
        else:
            return 'minimal'
    
    # ========================================================================
    # Greeks 收斂等待方法
    # ========================================================================
    
    def _wait_for_greeks_convergence(self, option_contract, timeout: int = GREEKS_INITIAL_TIMEOUT) -> Dict:
        """
        等待 Greeks 數據收斂
        
        IBKR 的 Greeks 計算需要時間收斂，此方法會等待數據穩定後再返回
        
        參數:
            option_contract: 期權合約
            timeout: 最大等待時間（秒）
        
        返回:
            dict: 包含 greeks, converged, convergence_time, warnings
        """
        start_time = time.time()
        last_greeks = None
        stable_count = 0
        warnings = []
        
        while time.time() - start_time < timeout:
            ticker_data = self.ib.ticker(option_contract)
            
            if ticker_data and ticker_data.modelGreeks:
                current_greeks = {
                    'delta': ticker_data.modelGreeks.delta,
                    'gamma': ticker_data.modelGreeks.gamma,
                    'theta': ticker_data.modelGreeks.theta,
                    'vega': ticker_data.modelGreeks.vega,
                    'rho': getattr(ticker_data.modelGreeks, 'rho', None),
                    'impliedVol': ticker_data.modelGreeks.impliedVol,
                    'undPrice': ticker_data.modelGreeks.undPrice,
                    'optPrice': ticker_data.modelGreeks.optPrice,
                    'pvDividend': getattr(ticker_data.modelGreeks, 'pvDividend', None),
                }
                
                # 檢查核心值是否有效（排除 NaN / Inf / DBL_MAX sentinel）
                core_values = [current_greeks['delta'], current_greeks['gamma'], 
                              current_greeks['theta'], current_greeks['vega']]
                
                if all(self._finite_ibkr_number(v) is not None for v in core_values):
                    # 檢查是否穩定（與上次相同）
                    if last_greeks and self._greeks_are_stable(last_greeks, current_greeks):
                        stable_count += 1
                        if stable_count >= 2:
                            elapsed = time.time() - start_time
                            logger.info(f"  Greeks 收斂完成，耗時 {elapsed:.1f} 秒")
                            return {
                                'greeks': current_greeks,
                                'converged': True,
                                'convergence_time': elapsed,
                                'warnings': warnings
                            }
                    else:
                        stable_count = 0
                    
                    last_greeks = current_greeks
            
            self.ib.sleep(0.5)
        
        # 超時返回部分數據
        elapsed = time.time() - start_time
        warnings.append(f'Greeks 未在 {timeout} 秒內完全收斂')
        logger.warning(f"  Greeks 收斂超時 ({elapsed:.1f} 秒)")
        
        return {
            'greeks': last_greeks,
            'converged': False,
            'convergence_time': elapsed,
            'warnings': warnings
        }
    
    def _greeks_are_stable(self, prev: Dict, curr: Dict, tolerance: float = GREEKS_STABILITY_TOLERANCE) -> bool:
        """檢查 Greeks 是否穩定"""
        for key in ['delta', 'gamma', 'theta', 'vega']:
            prev_val = prev.get(key)
            curr_val = curr.get(key)
            if prev_val is None or curr_val is None:
                return False
            try:
                pv = float(prev_val)
                cv = float(curr_val)
            except (TypeError, ValueError):
                return False
            if not (math.isfinite(pv) and math.isfinite(cv) and abs(pv) < 1e100 and abs(cv) < 1e100):
                return False
            if abs(pv - cv) > tolerance:
                return False
        return True
    
    # ========================================================================
    # Underlying Price 驗證方法
    # ========================================================================
    
    def _validate_underlying_price(self, und_price: float, known_price: float = None) -> Dict:
        """
        驗證 IBKR 計算 Greeks 時使用的標的物價格
        
        參數:
            und_price: IBKR 返回的 undPrice
            known_price: 已知的股票價格（可選）
        
        返回:
            dict: 包含 valid, warnings, deviation 等信息
        """
        result = {
            'und_price': und_price,
            'valid': True,
            'warnings': []
        }
        
        # 檢查 undPrice 是否有效（排除 None / NaN / Inf / DBL_MAX / <= 0）
        if self._finite_ibkr_number(und_price) is None or float(und_price) <= 0:
            result['valid'] = False
            result['warnings'].append('undPrice 為 None 或無效值')
            return result
        
        # 如果有已知價格，檢查偏差
        if known_price and known_price > 0:
            deviation = abs(und_price - known_price) / known_price
            result['known_price'] = known_price
            result['deviation'] = deviation
            
            if deviation > PRICE_MISMATCH_THRESHOLD:
                result['warnings'].append(
                    f'undPrice ({und_price:.2f}) 與已知價格 ({known_price:.2f}) 偏差 {deviation*100:.2f}%'
                )
                logger.warning(f"  價格偏差警告: undPrice={und_price:.2f}, known={known_price:.2f}, deviation={deviation*100:.2f}%")
        
        return result
    
    def disconnect(self):
        """斷開連接"""
        self.stop_stock_quote_monitors()
        mgr = getattr(self, 'subscription_manager', None)
        if mgr is not None and hasattr(mgr, 'release_all'):
            try:
                mgr.release_all()
            except Exception:
                pass
        self._smart_component_maps.clear()
        getattr(self, '_option_chain_definitions_cache', {}).clear()
        getattr(self, '_option_contract_structure_cache', {}).clear()
        if self.ib and hasattr(self.ib, 'errorEvent') and hasattr(self, '_handle_ib_error'):
            try:
                self.ib.errorEvent -= self._handle_ib_error
            except Exception:
                pass
        if self.ib and self.ib.isConnected():
            try:
                self.ib.disconnect()
                logger.info("* IBKR 已斷開連接")
            except Exception as e:
                logger.error(f"x IBKR 斷開連接失敗: {e}")
        self.connected = False
        self._connection_verified = False
    
    def is_connected(self) -> bool:
        """檢查是否已連接"""
        if not IB_INSYNC_AVAILABLE:
            return False
        
        try:
            return self.ib.isConnected() if self.ib else False
        except:
            return False

    @staticmethod
    def _build_underlying_contract(ticker: str):
        """Build an Index contract for known US index symbols (SPX/XSP/VIX/NDX/RUT/DJX) or Stock otherwise (R2-M01)."""
        sym_upper = str(ticker or '').strip().upper()
        _index_exchanges = {
            'SPX': 'CBOE', 'XSP': 'CBOE', 'VIX': 'CBOE', 'OEX': 'CBOE',
            'VIX9D': 'CBOE', 'VIX3M': 'CBOE', 'VVIX': 'CBOE', 'SKEW': 'CBOE',
            'DJX': 'CBOE', 'NDX': 'NASDAQ', 'RUT': 'RUSSELL',
        }
        if sym_upper in _index_exchanges:
            try:
                from ib_insync import Index
                return Index(sym_upper, _index_exchanges[sym_upper], 'USD')
            except Exception:
                return Stock(sym_upper, 'SMART', 'USD')
        return Stock(sym_upper, 'SMART', 'USD')

    def _get_option_chain_definitions(self, ticker: str) -> list:
        """Reuse the IBKR security definitions within this connection."""
        symbol = ticker.strip().upper()
        cache = getattr(self, '_option_chain_definitions_cache', None)
        if cache is None:
            cache = self._option_chain_definitions_cache = {}
        cached = cache.get(symbol)
        if cached is not None:
            captured_at, chains = cached
            if time.monotonic() - captured_at <= self.OPTION_CHAIN_STRUCTURE_CACHE_TTL_SECONDS:
                return chains

        underlying = self._build_underlying_contract(symbol)
        self.ib.qualifyContracts(underlying)
        if not underlying.conId:
            return []
        chains = self.ib.reqSecDefOptParams(underlying.symbol, '', underlying.secType, underlying.conId) or []
        if chains:
            cache[symbol] = (time.monotonic(), chains)
        return chains
    
    def get_option_expirations(self, ticker: str) -> Optional[list]:
        """
        獲取期權到期日列表 (使用 reqSecDefOptParams)
        
        參數:
            ticker: 股票代碼
        
        返回:
            list of str: 到期日期列表 (格式: YYYY-MM-DD)，失敗返回 None
        """
        if not self.is_connected():
            if not self.connect():
                logger.warning("! IBKR 未連接，無法獲取期權到期日")
                return None
        
        try:
            logger.info(f"開始獲取 {ticker} 期權到期日列表 (IBKR)...")
            
            chains = self._get_option_chain_definitions(ticker)
            
            if not chains:
                logger.warning(f"! {ticker} 無可用期權鏈定義 (IBKR)")
                return None
            
            # 收集所有到期日（去重）
            all_expirations = set()
            for chain in chains:
                for exp_date in chain.expirations:
                    if isinstance(exp_date, str):
                        # 格式: YYYYMMDD -> YYYY-MM-DD
                        if len(exp_date) == 8:
                            formatted = f"{exp_date[:4]}-{exp_date[4:6]}-{exp_date[6:8]}"
                            all_expirations.add(formatted)
                        else:
                            all_expirations.add(exp_date)
                    else:
                        all_expirations.add(exp_date.strftime('%Y-%m-%d'))
            
            if all_expirations:
                result = sorted(list(all_expirations))
                logger.info(f"[OK] Fetched {len(result)} IBKR expirations for {ticker}")
                return result
            else:
                logger.warning(f"! {ticker} IBKR 返回的到期日列表為空")
                return None
                
        except Exception as e:
            logger.error(f"[ERR] Failed to fetch IBKR option expirations: {e}")
            return None
    
    ALLOWED_HISTORICAL_WHAT_TO_SHOW = frozenset({
        'TRADES',
        'MIDPOINT',
        'OPTION_IMPLIED_VOLATILITY',
        'HISTORICAL_VOLATILITY',
    })

    def get_historical_data(self, ticker: str, period: str = '1mo', interval: str = '1d',
                            request_timeout: float = None,
                            what_to_show: str = 'TRADES') -> Optional['pd.DataFrame']:
        """
        獲取歷史 OHLCV 或歷史波動率數據 (使用 reqHistoricalData)
        
        參數:
            ticker: 股票代碼
            period: 時間週期 (yfinance 風格: '1d', '5d', '1mo', '3mo', '6mo', '1y', '2y')
            interval: K線間隔 (yfinance 風格: '1m', '5m', '15m', '30m', '1h', '1d', '1wk')
            what_to_show: 白名單 {'TRADES', 'MIDPOINT', 'OPTION_IMPLIED_VOLATILITY', 'HISTORICAL_VOLATILITY'}
        
        返回:
            pandas DataFrame (Open, High, Low, Close, Volume)，失敗返回 None
        """
        import pandas as pd

        normalized_wts = str(what_to_show or 'TRADES').strip().upper()
        if normalized_wts not in self.ALLOWED_HISTORICAL_WHAT_TO_SHOW:
            raise ValueError(
                f"Unsupported what_to_show={what_to_show!r}; allowed={sorted(self.ALLOWED_HISTORICAL_WHAT_TO_SHOW)}"
            )
        
        if not self.is_connected():
            if not self.connect():
                logger.warning("! IBKR 未連接，無法獲取歷史數據")
                return None
        
        try:
            logger.info(f"開始獲取 {ticker} 歷史數據 (IBKR)... (週期: {period}, 間隔: {interval})")
            
            # --- 將 yfinance 風格的 period 轉換為 IBKR 的 durationStr ---
            period_map = {
                '1d': '1 D',
                '2d': '2 D',
                '5d': '5 D',
                '1mo': '1 M',
                '3mo': '3 M',
                '6mo': '6 M',
                '1y': '1 Y',
                '2y': '2 Y',
            }
            # 也支持 '30d', '60d', '90d', '252d' 這類格式
            duration_str = period_map.get(period)
            if duration_str is None:
                # 嘗試解析 'Nd' 格式
                if period.endswith('d') and period[:-1].isdigit():
                    days = int(period[:-1])
                    duration_str = f"{days} D"
                else:
                    logger.warning(f"! 不支持的 period 格式: {period}，使用默認 1 M")
                    duration_str = '1 M'
            
            # --- 將 yfinance 風格的 interval 轉換為 IBKR 的 barSizeSetting ---
            interval_map = {
                '1m': '1 min',
                '2m': '2 mins',
                '5m': '5 mins',
                '15m': '15 mins',
                '30m': '30 mins',
                '1h': '1 hour',
                '60m': '1 hour',
                '1d': '1 day',
                '1wk': '1 week',
                '1mo': '1 month',
            }
            bar_size = interval_map.get(interval)
            if bar_size is None:
                logger.warning(f"! 不支持的 interval 格式: {interval}，使用默認 1 day")
                bar_size = '1 day'
            
            # 使用經白名單校驗的 what_to_show（支援 TRADES / MIDPOINT / OPTION_IMPLIED_VOLATILITY / HISTORICAL_VOLATILITY）
            what_to_show = normalized_wts
            
            # 創建股票或指數合約（M-11 & R2-M01: 統一經由 _build_underlying_contract）
            stock = self._build_underlying_contract(ticker)
            self.ib.qualifyContracts(stock)
            
            # 請求歷史數據
            requested_at = datetime.now(timezone.utc)
            historical_request_options = {}
            if request_timeout is not None:
                if not math.isfinite(float(request_timeout)) or request_timeout <= 0:
                    raise ValueError('Historical request timeout must be finite and positive')
                historical_request_options['timeout'] = float(request_timeout)
            bars = self.ib.reqHistoricalData(
                stock,
                endDateTime='',  # 到最新
                durationStr=duration_str,
                barSizeSetting=bar_size,
                whatToShow=what_to_show,
                useRTH=True,  # 只要常規交易時段
                # Intraday format 2 returns timezone-aware UTC datetimes. The
                # local TWS timezone must not decide the trading-session date.
                formatDate=2 if bar_size in {
                    '1 min', '2 mins', '5 mins', '15 mins', '30 mins', '1 hour'
                } else 1,
                **historical_request_options,
            )
            observed_at = datetime.now(timezone.utc)
            
            if not bars:
                logger.warning(f"! IBKR 返回空的歷史數據 ({ticker})")
                return None
            
            # 將 BarData 轉換為 DataFrame
            data = []
            for bar in bars:
                data.append({
                    'Open': bar.open,
                    'High': bar.high,
                    'Low': bar.low,
                    'Close': bar.close,
                    'Volume': self._optional_int(bar.volume)
                })
            
            # 使用 bar.date 作為索引
            dates = [bar.date for bar in bars]
            df = pd.DataFrame(data, index=pd.DatetimeIndex(dates))
            df.index.name = 'Date'
            df.attrs.update({
                'data_source': 'IBKR',
                'what_to_show': what_to_show,
                'requested_at': requested_at.isoformat(),
                'observed_at': observed_at.isoformat(),
            })
            
            # 移除 NaN 行 (IV/HV bars may have Volume=None/0 so only require OHLC finite)
            if what_to_show in {'OPTION_IMPLIED_VOLATILITY', 'HISTORICAL_VOLATILITY'}:
                df = df.dropna(subset=['Open', 'High', 'Low', 'Close'])
            else:
                df = df.dropna()
            
            if df.empty:
                logger.warning(f"! IBKR 歷史數據轉換後為空 ({ticker})")
                return None
            
            logger.info(f"[OK] Fetched {len(df)} IBKR historical bars for {ticker} ({bar_size}, {what_to_show})")
            return df
            
        except Exception as e:
            logger.error(f"[ERR] Failed to fetch IBKR historical data: {e}")
            return None

    def get_historical_iv_series(
        self,
        ticker: str,
        *,
        duration: str = '1 Y',
        what_to_show: str = 'OPTION_IMPLIED_VOLATILITY',
        cache_dir: Optional[str] = None,
        request_timeout: float = None,
    ) -> Optional['pd.Series']:
        """Fetch 1Y-2Y daily IBKR OPTION_IMPLIED_VOLATILITY (or HISTORICAL_VOLATILITY) with incremental local cache (Phase 1)."""
        import json as _json
        import pandas as pd
        from pathlib import Path as _Path

        sym = str(ticker or '').strip().upper()
        wts = str(what_to_show or 'OPTION_IMPLIED_VOLATILITY').strip().upper()
        if wts not in {'OPTION_IMPLIED_VOLATILITY', 'HISTORICAL_VOLATILITY'}:
            raise ValueError(f"Unsupported volatility series what_to_show={what_to_show!r}")

        resolved_cache_dir = (
            cache_dir
            if cache_dir is not None
            else getattr(self, '_iv_history_cache_dir', 'cache/ibkr_iv_history')
        )
        cache_root = _Path(resolved_cache_dir)
        cache_file = cache_root / f"{sym}_{wts.lower()}.json"
        cached_map: Dict[str, float] = {}
        last_cached_date: Optional[str] = None
        cached_updated_at: Optional[datetime] = None
        if cache_file.exists():
            try:
                raw_payload = _json.loads(cache_file.read_text(encoding='utf-8'))
                if isinstance(raw_payload, dict) and isinstance(raw_payload.get('values'), dict):
                    for d_key, v_raw in raw_payload['values'].items():
                        val = self._finite_ibkr_number(v_raw)
                        if val is not None and val > 0:
                            cached_map[str(d_key)[:10]] = float(val)
                    if cached_map:
                        last_cached_date = max(cached_map.keys())
                    raw_updated = raw_payload.get('updated_at')
                    if raw_updated:
                        cached_updated_at = parse_timestamp(raw_updated)
            except Exception as cache_exc:
                logger.debug("IBKR IV history cache read skipped for %s: %s", sym, cache_exc)

        from zoneinfo import ZoneInfo as _ZoneInfo
        _et_tz = _ZoneInfo('America/New_York')
        now_et = datetime.now(_et_tz)
        today_et = now_et.strftime('%Y-%m-%d')
        dur_norm = str(duration or '1 Y').strip().upper()
        requested_2y = dur_norm.startswith('2')
        min_points_for_duration = 380 if requested_2y else 180

        # H-10: Check calendar gap, 2Y upgrade requirement, and intraday RTH staleness
        fetch_period: Optional[str]
        if last_cached_date and len(cached_map) >= min_points_for_duration:
            try:
                gap_days = (now_et.date() - datetime.strptime(last_cached_date, '%Y-%m-%d').date()).days
            except Exception:
                gap_days = 999

            # Do not permanently lock a partial RTH bar cached before 16:15 ET
            cached_intraday_today = False
            if last_cached_date >= today_et:
                if cached_updated_at is not None:
                    upd_et = cached_updated_at.astimezone(_et_tz)
                    market_closed_now = (now_et.weekday() >= 5) or (now_et.hour > 16 or (now_et.hour == 16 and now_et.minute >= 15))
                    updated_before_close = (upd_et.date() == now_et.date()) and (upd_et.hour < 16 or (upd_et.hour == 16 and upd_et.minute < 15))
                    if updated_before_close and (market_closed_now or (now_et - upd_et).total_seconds() >= 900):
                        cached_intraday_today = True
                if cached_intraday_today:
                    fetch_period = '5d'
                else:
                    fetch_period = None
            elif gap_days <= 4:
                fetch_period = '5d'
            elif gap_days <= 25:
                fetch_period = '1mo'
            elif gap_days <= 85:
                fetch_period = '3mo'
            else:
                fetch_period = '2y' if requested_2y else '1y'
        else:
            fetch_period = '2y' if requested_2y else '1y'

        if fetch_period is not None:
            df = self.get_historical_data(
                sym,
                period=fetch_period,
                interval='1d',
                request_timeout=request_timeout,
                what_to_show=wts,
            )
            if df is not None and not df.empty and 'Close' in df.columns:
                for idx_val, close_val in df['Close'].items():
                    num = self._finite_ibkr_number(close_val)
                    if num is not None and num > 0:
                        day_str = idx_val.strftime('%Y-%m-%d') if hasattr(idx_val, 'strftime') else str(idx_val)[:10]
                        cached_map[day_str] = float(num)
                try:
                    cache_root.mkdir(parents=True, exist_ok=True)
                    tmp_file = cache_root / f"{cache_file.name}.{os.getpid()}.{threading.get_ident()}.tmp"
                    tmp_file.write_text(
                        _json.dumps({
                            'ticker': sym,
                            'what_to_show': wts,
                            'updated_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
                            'values': dict(sorted(cached_map.items())),
                        }),
                        encoding='utf-8',
                    )
                    tmp_file.replace(cache_file)
                except Exception as write_exc:
                    logger.debug("IBKR IV history cache write failed for %s: %s", sym, write_exc)

        if not cached_map:
            return None

        ordered = sorted(cached_map.items())
        series = pd.Series(
            [v for _, v in ordered],
            index=pd.to_datetime([k for k, _ in ordered]),
            name=wts.lower(),
            dtype=float,
        )
        details = {
            'mode': 'ibkr_observed_iv' if wts == 'OPTION_IMPLIED_VOLATILITY' else 'ibkr_historical_vol',
            'source': f'ibkr_historical_{wts.lower()}',
            'what_to_show': wts,
            'supports_iv_rank': bool(wts == 'OPTION_IMPLIED_VOLATILITY' and len(series) >= 200),
            'data_points': int(len(series)),
            'data_points_available': int(len(series)),
            'start_date': ordered[0][0],
            'end_date': ordered[-1][0],
        }
        series.attrs['historical_iv_details'] = details
        return series
    
    def get_intraday_bars(self, ticker: str, bar_size: str = '1 min', duration: str = '1 D') -> Optional['pd.DataFrame']:
        """
        獲取日內 OHLCV K線數據（Phase 8: VWAP/ORB 用）
        
        參數:
            ticker: 股票代碼
            bar_size: K線尺寸 ('1 min', '5 mins', '15 mins')
            duration: 時間範圍 ('1 D' = 今日數據)
        
        返回:
            pandas DataFrame (Open, High, Low, Close, Volume)，
            索引為 DatetimeIndex；失敗返回 None
        """
        # 將 bar_size 映射回 yfinance 格式，利用現有 get_historical_data
        bar_to_interval = {
            '1 min': '1m',
            '5 mins': '5m',
            '15 mins': '15m',
            '30 mins': '30m',
            '1 hour': '1h',
        }
        dur_to_period = {
            '1 D': '1d',
            '2 D': '2d',
        }
        interval = bar_to_interval.get(bar_size, '1m')
        period = dur_to_period.get(duration, '1d')
        
        logger.info(f"Phase 8: 獲取 {ticker} 日內 K 線 (bar={bar_size}, duration={duration})...")
        
        result = self.get_historical_data(ticker, period=period, interval=interval)
        
        if result is not None and not result.empty:
            logger.info(f"* Phase 8: 獲取 {ticker} 日內 {len(result)} 條 K 線")
        else:
            logger.warning(f"! Phase 8: {ticker} 日內 K 線為空（可能非盤中時段）")
        
        return result
    
    def get_option_chain(
        self,
        ticker: str,
        expiration: str,
        stock_price: float = 0,
        include_all_strikes: bool = False,
    ) -> Optional[Dict[str, Any]]:
        """
        獲取期權鏈數據（只獲取合約信息，不獲取市場數據）
        
        注意：此方法只返回期權合約的基本信息（行使價、到期日等），
        不包含市場數據（bid/ask/last）和 Greeks。
        Greeks 應由本地計算模塊（Black-Scholes）計算。
        
        參數:
            ticker: 股票代碼
            expiration: 到期日期 (YYYY-MM-DD)
            stock_price: 當前股價（用於過濾行使價範圍，可選）
        
        返回:
            dict: 期權鏈數據，失敗返回 None
        """
        if not self.is_connected():
            if not self.connect():
                logger.warning("! IBKR 未連接，無法獲取期權鏈")
                return None
        
        try:
            logger.info(f"開始獲取 {ticker} {expiration} 期權鏈 (IBKR - 僅合約信息)...")
            
            # 創建股票合約
            expiration_info = normalize_ibkr_expiration(expiration)
            expiration = expiration_info['canonical']
            # 獲取期權鏈定義（不需要市場數據訂閱）
            chains = self._get_option_chain_definitions(ticker)
            
            if not chains:
                logger.warning(f"! {ticker} 無可用期權鏈")
                return None
            
            # 找到匹配的到期日
            target_exp_str = expiration_info['ibkr']
            matching_chain = None
            matching_chains = []
            available_expirations = []
            
            for chain in chains:
                for exp_date in chain.expirations:
                    if isinstance(exp_date, str):
                        exp_str = exp_date
                    else:
                        exp_str = exp_date.strftime('%Y%m%d')
                    
                    available_expirations.append(exp_str)
                    
                    if exp_str == target_exp_str:
                        matching_chains.append(chain)
            if matching_chains:
                # P0-23: Prefer SMART exchange and standard multiplier='100' non-adjusted classes,
                # preserving legitimate weekly index classes (e.g. SPXW, NDXP, RUTW) while rejecting
                # adjusted equity classes (e.g. AAPL1).
                smart_chains = [
                    c for c in matching_chains
                    if str(getattr(c, 'exchange', '') or '').strip().upper() == 'SMART'
                ]
                if smart_chains:
                    matching_chains = smart_chains

                mult100_chains = [
                    c for c in matching_chains
                    if str(getattr(c, 'multiplier', '100') or '100').strip() in ('100', '100.0')
                ]
                if mult100_chains:
                    matching_chains = mult100_chains

                ticker_upper = ticker.upper()
                std_index_weeklies = {
                    'SPX': {'SPX', 'SPXW'},
                    'NDX': {'NDX', 'NDXP'},
                    'RUT': {'RUT', 'RUTW'},
                    'XSP': {'XSP'},
                }
                allowed_classes = std_index_weeklies.get(ticker_upper)
                if allowed_classes is not None:
                    preferred = [
                        c for c in matching_chains
                        if str(getattr(c, 'tradingClass', '') or '').strip().upper() in allowed_classes
                    ]
                    # M-10: Deterministic ordering — prefer standard root class (SPX/NDX/RUT) over weekly class
                    preferred.sort(
                        key=lambda c: (
                            0 if str(getattr(c, 'tradingClass', '') or '').strip().upper() == ticker_upper else 1,
                            str(getattr(c, 'tradingClass', '') or '').strip().upper(),
                            str(getattr(c, 'exchange', '') or '').strip().upper(),
                        )
                    )
                else:
                    preferred = [
                        c for c in matching_chains
                        if str(getattr(c, 'tradingClass', '') or '').strip().upper() == ticker_upper
                    ]
                    if not preferred:
                        # Exclude adjusted numeric-suffix trading classes (e.g., AAPL1) when ticker doesn't end in digit
                        non_adjusted = [
                            c for c in matching_chains
                            if not (
                                not ticker_upper[-1:].isdigit()
                                and str(getattr(c, 'tradingClass', '') or '').strip()[-1:].isdigit()
                            )
                        ]
                        preferred = non_adjusted
                if preferred:
                    matching_chains = preferred
                    matching_chain = matching_chains[0]
                else:
                    # M-10: Never silently fall back to adjusted-only classes (e.g. AAPL1)
                    logger.warning(
                        "! %s %s 僅找到非標準/調整型期權合約類 (%s)，已拒絕使用",
                        ticker,
                        expiration,
                        [getattr(c, 'tradingClass', None) for c in matching_chains],
                    )
                    matching_chain = None
            
            if not matching_chain:
                logger.warning(f"! 未找到 {ticker} {expiration} 的期權鏈")
                logger.info(f"  目標到期日: {target_exp_str}")
                logger.info(f"  可用到期日 (前10個): {sorted(set(available_expirations))[:10]}")
                return None
            
            # 構建期權合約列表
            calls = []
            puts = []
            
            # 轉換日期格式: YYYY-MM-DD -> YYYYMMDD
            exp_formatted = expiration_info['ibkr']
            
            # 使用傳入的股價或默認範圍
            current_price = stock_price if stock_price > 0 else 0
            # M-10: Collect strikes ONLY from the selected matching_chain (do not merge SPX + SPXW strikes)
            listed_strikes = sorted({
                float(strike)
                for strike in (getattr(matching_chain, 'strikes', ()) or ())
            })
            
            # Full candidate scans must use every strike in the IBKR chain.
            # The old no-price path silently truncated this to the middle 50.
            if include_all_strikes:
                filtered_strikes = listed_strikes
                logger.info("  全行使價掃描: IBKR 合約定義列出 %s 個行使價", len(filtered_strikes))
            elif current_price > 0:
                min_strike = current_price * 0.7
                max_strike = current_price * 1.3
                filtered_strikes = [s for s in listed_strikes if min_strike <= s <= max_strike]
                logger.info(f"  過濾行使價: {len(listed_strikes)} -> {len(filtered_strikes)} (股價 ${current_price:.2f})")
            else:
                # 沒有股價時的一般診斷請求只取中間 50 個；完整掃描會
                # 明確使用 include_all_strikes=True。
                all_strikes = listed_strikes
                mid = len(all_strikes) // 2
                filtered_strikes = all_strikes[max(0, mid-25):mid+25]
                logger.info(f"  限制行使價數量: {len(listed_strikes)} -> {len(filtered_strikes)}")
            
            # 使用 reqContractDetails 獲取實際存在的期權合約（不需要市場數據訂閱）
            logger.info(f"  使用 reqContractDetails 獲取期權合約列表...")
            
            std_trading_class = getattr(matching_chain, 'tradingClass', None) or ticker.upper()
            option_filter = Option(
                symbol=ticker,
                lastTradeDateOrContractMonth=exp_formatted,
                exchange='SMART',
                currency='USD',
                tradingClass=std_trading_class,
                multiplier='100',
            )
            
            try:
                # Reuse contract identity briefly; prices and Greeks are still
                # fetched fresh by the option snapshot request.
                structure_key = f"{ticker.upper()}:{expiration_info['ibkr']}:{std_trading_class}"
                now_monotonic = time.monotonic()
                structure_cache = getattr(self, '_option_contract_structure_cache', None)
                if structure_cache is None:
                    structure_cache = {}
                    self._option_contract_structure_cache = structure_cache
                cached_structure = structure_cache.get(structure_key)
                cache_age = (
                    now_monotonic - float(cached_structure.get('cached_at', 0))
                    if isinstance(cached_structure, dict)
                    else float('inf')
                )
                if (
                    isinstance(cached_structure, dict)
                    and cache_age <= self.OPTION_CHAIN_STRUCTURE_CACHE_TTL_SECONDS
                ):
                    contract_details_list = cached_structure.get('contract_details') or []
                    listed_strikes = list(cached_structure.get('listed_strikes') or [])
                    contract_structure_source = 'runtime_cache'
                    logger.info(
                        "  使用合約結構快取: %s (age=%.1fs, contracts=%s)",
                        structure_key, cache_age, len(contract_details_list),
                    )
                else:
                    contract_details_list = self.ib.reqContractDetails(option_filter)
                    listed_strikes = list(listed_strikes)
                    contract_structure_source = 'ibkr_secdef_contract_details'
                    structure_cache[structure_key] = {
                        'cached_at': now_monotonic,
                        'contract_details': list(contract_details_list or []),
                        'listed_strikes': listed_strikes,
                    }
                
                if contract_details_list:
                    logger.info(f"  找到 {len(contract_details_list)} 個期權合約")
                    
                    # 過濾行使價範圍與非標準/調整型合約，只返回合約基本信息
                    for cd in contract_details_list:
                        contract = cd.contract
                        c_mult = str(getattr(contract, 'multiplier', '') or '')
                        c_tc = str(getattr(contract, 'tradingClass', '') or '').upper()
                        if c_mult and c_mult != '100':
                            continue
                        if std_trading_class and c_tc and c_tc != str(std_trading_class).upper():
                            continue
                        strike = contract.strike
                        
                        # 只處理在價格範圍內的行使價
                        if current_price > 0 and not include_all_strikes:
                            if strike < current_price * 0.7 or strike > current_price * 1.3:
                                continue
                        
                        # 只返回合約基本信息，不獲取市場數據
                        option_data = {
                            'strike': strike,
                            'expiration': expiration,
                            'option_type': contract.right,
                            'conId': contract.conId,
                            'localSymbol': contract.localSymbol,
                            'local_symbol': contract.localSymbol,
                            'tradingClass': getattr(contract, 'tradingClass', None),
                            'trading_class': getattr(contract, 'tradingClass', None),
                            'currency': getattr(contract, 'currency', None) or 'USD',
                            'multiplier': resolve_contract_multiplier(getattr(contract, 'multiplier', None))[0],
                            'multiplier_status': resolve_contract_multiplier(getattr(contract, 'multiplier', None))[1],
                            'data_source': 'ibkr'
                        }
                        # IBKR's multiplier is a pricing scale, not proof of
                        # the physical deliverable for an adjusted contract.
                        # Preserve an explicit deliverable field only when the
                        # API object actually exposes one; callers must fail
                        # closed when it is absent instead of assuming 100.
                        deliverable = (
                            getattr(contract, 'underlyingSharesPerContract', None)
                            or getattr(contract, 'underlying_shares_per_contract', None)
                            or getattr(contract, 'deliverableShares', None)
                            or getattr(contract, 'deliverable_shares', None)
                            or getattr(cd, 'underlyingSharesPerContract', None)
                            or getattr(cd, 'underlying_shares_per_contract', None)
                        )
                        deliverable_value, deliverable_status = resolve_contract_multiplier(deliverable)
                        option_data['underlying_shares_per_contract'] = (
                            deliverable_value if deliverable_status == 'valid' else None
                        )
                        option_data['underlying_shares_per_contract_status'] = deliverable_status
                        option_data['underlying_shares_per_contract_source'] = (
                            'ibkr_contract_details_explicit' if deliverable_status == 'valid' else None
                        )
                        
                        # Task 18.1: Add metadata with data type, timestamp
                        from datetime import datetime, timezone
                        option_data['metadata'] = {
                            'data_type': self._get_market_data_type_name(),
                            'timestamp': datetime.now(timezone.utc).isoformat(),
                            'market_data_type_code': self._current_market_data_type,
                            'is_rth': self.is_rth()
                        }
                        
                        # Add warning for frozen data
                        if self._current_market_data_type == MARKET_DATA_TYPE_FROZEN:
                            option_data['metadata']['frozen_data_warning'] = True
                        
                        if contract.right == 'C':
                            calls.append(option_data)
                        else:
                            puts.append(option_data)
                    
                    # 按行使價排序
                    calls.sort(key=lambda x: x['strike'])
                    puts.sort(key=lambda x: x['strike'])

                    # reqSecDefOptParams describes a theoretical/available
                    # strike universe.  It is not a guarantee that both
                    # sides of every strike can be instantiated for this
                    # expiry.  reqContractDetails is the authoritative
                    # contract universe for this request.  Comparing the
                    # returned rows to sec-def directly used to label valid
                    # sec-def-only strikes as missing contracts.
                    secdef_strikes = {
                        float(strike)
                        for strike in listed_strikes
                    }
                    secdef_pairs = {
                        (float(strike), right)
                        for strike in secdef_strikes
                        for right in ('C', 'P')
                    }
                    contract_detail_pairs = {
                        (float(getattr(detail.contract, 'strike', 0)),
                         getattr(detail.contract, 'right', None))
                        for detail in contract_details_list
                        if getattr(detail, 'contract', None) is not None
                        and getattr(detail.contract, 'right', None) in ('C', 'P')
                    }
                    returned_pairs = {
                        (float(row['strike']), row['option_type'])
                        for row in calls + puts
                    }
                    contract_detail_strikes = {
                        strike for strike, _right in contract_detail_pairs
                    }
                    # reqContractDetails is the authoritative universe of
                    # actual contracts.  Do not infer that both rights exist
                    # for every strike: sec-def lists theoretical strikes,
                    # while a missing call/put side may not be a listed
                    # contract for this expiry.
                    actual_expected_pairs = {
                        pair for pair in contract_detail_pairs
                    }
                    missing_pairs = actual_expected_pairs - returned_pairs
                    # These are strikes/contract sides described by sec-def
                    # but absent from reqContractDetails.  They are retained
                    # as a provider-structure diagnostic, not as missing
                    # tradable contracts.
                    missing_secdef_pairs = secdef_pairs - contract_detail_pairs
                    secdef_only_strikes = secdef_strikes - contract_detail_strikes
                    full_coverage = (
                        bool(include_all_strikes)
                        and bool(contract_detail_pairs)
                        and not missing_pairs
                    )
                    if include_all_strikes and full_coverage:
                        strike_scope = 'all_available'
                    elif include_all_strikes:
                        strike_scope = 'incomplete_all_requested'
                    else:
                        strike_scope = 'bounded'
                    
                    logger.info(f"* 獲取 {ticker} 期權鏈完成: {len(calls)} calls, {len(puts)} puts")
                    
                    return {
                        'calls': calls,
                        'puts': puts,
                        'expiration': expiration,
                        'strikes': sorted(set([c['strike'] for c in calls + puts])),
                        'data_source': 'ibkr',
                        'strike_scope': strike_scope,
                        'contract_coverage': {
                            'requested_scope': 'all_listed' if include_all_strikes else 'near_spot_or_bounded',
                            'strike_scope': strike_scope,
                            'full_strike_coverage': full_coverage,
                            # Keep listed_strike_count for compatibility: it
                            # is the sec-def theoretical strike count.
                            'listed_strike_count': len(secdef_strikes),
                            'contract_detail_strike_count': len(contract_detail_strikes),
                            'secdef_only_strike_count': len(secdef_only_strikes),
                            'secdef_only_strike_examples': sorted(secdef_only_strikes)[:20],
                            'returned_strike_count': len({float(row['strike']) for row in calls + puts}),
                            # listed_contract_count means the expected
                            # two-sided actual reqContractDetails universe.
                            # The raw contract-detail pair count and the
                            # theoretical sec-def pair count are exposed
                            # separately.
                            'listed_contract_count': len(actual_expected_pairs),
                            'contract_detail_pair_count': len(contract_detail_pairs),
                            'secdef_contract_count': len(secdef_pairs),
                            # Theoretical sec-def strike/right combinations
                            # that reqContractDetails did not instantiate are
                            # diagnostic only; they are not missing actual
                            # contracts and must not reduce actual coverage.
                            'secdef_uninstantiated_contract_count': len(missing_secdef_pairs),
                            'secdef_uninstantiated_contract_examples': [
                                {'strike': strike, 'right': right}
                                for strike, right in sorted(missing_secdef_pairs)[:20]
                            ],
                            'returned_contract_count': len(returned_pairs),
                            'missing_contract_count': len(missing_pairs),
                            'missing_contract_examples': [
                                {'strike': strike, 'right': right}
                                for strike, right in sorted(missing_pairs)[:20]
                            ],
                            'missing_secdef_contract_count': len(missing_secdef_pairs),
                            'missing_secdef_contract_examples': [
                                {'strike': strike, 'right': right}
                                for strike, right in sorted(missing_secdef_pairs)[:20]
                            ],
                            'contract_structure_source': contract_structure_source,
                            'contract_structure_cache_age_seconds': (
                                round(cache_age, 2)
                                if contract_structure_source == 'runtime_cache'
                                else 0.0
                            ),
                            'contract_details_count': len(contract_details_list),
                        },
                    }
                else:
                    logger.warning(f"! reqContractDetails 未返回任何合約")
                    return None
                    
            except Exception as e:
                logger.warning(f"! reqContractDetails 失敗: {e}")
                return None
            
        except Exception as e:
            self.last_error = str(e)
            logger.error(f"x 獲取 {ticker} 期權鏈失敗: {e}")
            return None
    
    def get_option_greeks(self, ticker: str, strike: float, 
                          expiration: str, option_type: str = 'C',
                          known_stock_price: float = None) -> Optional[OptionGreeksData]:
        """
        獲取期權 Greeks（優化版）
        
        優化功能:
        - 使用完整 Generic Tick Tags
        - 等待 Greeks 數據收斂
        - 驗證 undPrice/optPrice
        - 數據質量評估
        - 盤外時段警告
        
        參數:
            ticker: 股票代碼
            strike: 行使價
            expiration: 到期日期 (YYYY-MM-DD)
            option_type: 'C' (Call) 或 'P' (Put)
            known_stock_price: 已知股價（用於驗證 undPrice）
        
        返回:
            OptionGreeksData: 包含 Greeks、數據質量指標、警告等完整信息
        """
        if not self.is_connected():
            if not self.connect():
                logger.warning("! IBKR 未連接，無法獲取 Greeks")
                return None
        
        option = None
        market_data_requested = False
        try:
            logger.info(f"開始獲取 {ticker} {strike} {option_type} Greeks (IBKR 優化版)...")
            logger.info(f"  使用 Generic Tick Tags: {self._generic_tick_list}")
            
            # 刷新 Market Data Type（確保使用正確的類型）
            self.refresh_market_data_type()
            
            expiration_info = normalize_ibkr_expiration(expiration)
            expiration = expiration_info['canonical']

            # 轉換日期格式: YYYY-MM-DD -> YYYYMMDD
            exp_formatted = expiration_info['ibkr']
            
            # 創建期權合約（明確指定標準 multiplier='100' 避免匹配調整型/mini 合約）
            option = Option(
                symbol=ticker,
                lastTradeDateOrContractMonth=exp_formatted,
                strike=strike,
                right=option_type,
                multiplier='100',
                exchange='SMART',
                currency='USD'
            )
            qualified = self.ib.qualifyContracts(option)
            
            if not qualified:
                logger.warning(f"! 無法驗證期權合約: {ticker} {strike} {option_type}")
                return None
            if str(getattr(qualified[0], 'multiplier', '') or '') not in ('', '100'):
                logger.warning(f"! 匹配的期權合約乘數非標準 100: {getattr(qualified[0], 'multiplier', None)}")
                return None
            
            logger.info(f"  期權合約已驗證: {option.localSymbol}, conId={option.conId}")
            
            # 請求期權市場數據 - 使用完整 Generic Tick Tags（經 SubscriptionManager 租約，C-05）
            self._acquire_mkt_data_lease(option, 'option_greeks_stream', 'get_option_greeks')
            market_data_requested = True
            self.ib.reqMktData(option, self._generic_tick_list, False, False)  # snapshot=False
            
            # 初始化結果
            result = {
                'strike': strike,
                'expiration': expiration,
                'option_type': option_type,
                'source': 'ibkr',
                'market_data_type': self._current_market_data_type,
                'outside_rth': not self.is_rth(),
                'warnings': []
            }
            
            # Task 18.1: Add metadata with data type, timestamp, and age
            from datetime import datetime, timezone
            current_time = datetime.now(timezone.utc)
            
            result['metadata'] = {
                'data_type': self._get_market_data_type_name(),  # 'Live', 'Frozen', 'Delayed'
                'timestamp': current_time.isoformat(),
                'market_data_type_code': self._current_market_data_type,
                'is_rth': self.is_rth()
            }
            
            # Add warning for frozen data
            if self._current_market_data_type == MARKET_DATA_TYPE_FROZEN:
                result['warnings'].append('Warning: Data is from previous trading session (Frozen data)')
                result['metadata']['frozen_data_warning'] = True
            
            # 等待 Greeks 收斂
            convergence_result = self._wait_for_greeks_convergence(option, GREEKS_INITIAL_TIMEOUT)


            if convergence_result['greeks']:
                greeks = convergence_result['greeks']
                
                # 填充 Greeks 數據（過濾 NaN / Inf / DBL_MAX）
                result['delta'] = self._finite_ibkr_number(greeks.get('delta'))
                result['gamma'] = self._finite_ibkr_number(greeks.get('gamma'))
                result['theta'] = self._finite_ibkr_number(greeks.get('theta'))
                result['vega'] = self._finite_ibkr_number(greeks.get('vega'))
                result['rho'] = self._finite_ibkr_number(greeks.get('rho'))
                
                # Task 17.3: Apply IV normalization to IBKR data
                raw_iv = greeks.get('impliedVol')
                if raw_iv is not None:
                    # Import IVNormalizer
                    try:
                        normalized_iv = normalize_ibkr_model_iv_to_percent(raw_iv)
                        result['impliedVol'] = normalized_iv
                        
                        # Add IV metadata
                        result['iv_metadata'] = {
                            'original_value': raw_iv,
                            'normalized_value': normalized_iv,
                            'source': 'IBKR',
                            'format_detected': 'ibkr_model_decimal'
                        }
                    except ImportError:
                        # Fallback if IVNormalizer not available
                        result['impliedVol'] = raw_iv
                        logger.warning("IVNormalizer not available, using raw IV value")
                else:
                    result['impliedVol'] = None
                
                und_price_val = self._finite_ibkr_number(greeks.get('undPrice'))
                opt_price_val = self._finite_ibkr_number(greeks.get('optPrice'))
                pv_div_val = self._finite_ibkr_number(greeks.get('pvDividend'))
                result['undPrice'] = und_price_val if (und_price_val is not None and und_price_val > 0) else None
                result['optPrice'] = opt_price_val if (opt_price_val is not None and opt_price_val >= 0) else None
                result['pvDividend'] = pv_div_val if (pv_div_val is not None and pv_div_val >= 0) else None
                result['greeks_converged'] = convergence_result['converged']
                result['convergence_time'] = convergence_result['convergence_time']
                result['greeks_source'] = 'ibkr_model'
                
                # 驗證 undPrice
                if result['undPrice'] is not None:
                    price_validation = self._validate_underlying_price(
                        result['undPrice'], 
                        known_stock_price
                    )
                    if price_validation['warnings']:
                        result['warnings'].extend(price_validation['warnings'])
                    result['undPrice_valid'] = price_validation['valid']
                
                # 檢查 IV 異常（盤外時段可能出現）
                if result.get('impliedVol') and result['impliedVol'] > IV_SPIKE_THRESHOLD * 100.0:
                    result['warnings'].append(
                        f'IV 異常高 ({result["impliedVol"]:.1f}%)，可能因盤外時段 bid/ask 價差過大'
                    )
                    result['iv_spike_warning'] = True
            else:
                result['greeks_source'] = 'unavailable'
                result['greeks_converged'] = False
                result['warnings'].append('ibkr_model_greeks_unavailable')

            # 添加收斂警告
            if convergence_result.get('warnings'):
                result['warnings'].extend(convergence_result['warnings'])
            
            # 獲取報價數據
            ticker_data = self.ib.ticker(option)
            if ticker_data:
                # Bid/Ask/Last
                if ticker_data.bid is not None and self._is_valid_price(ticker_data.bid):
                    result['bid'] = float(ticker_data.bid)
                if ticker_data.ask is not None and self._is_valid_price(ticker_data.ask):
                    result['ask'] = float(ticker_data.ask)
                if ticker_data.last is not None and self._is_valid_price(ticker_data.last):
                    result['last'] = float(ticker_data.last)
                
                # Volume 和 OI
                volume_value = self._optional_int(getattr(ticker_data, 'volume', None))
                liquidity_missing_fields = []
                if volume_value is not None:
                    result['volume'] = volume_value
                else:
                    liquidity_missing_fields.append('volume')
                open_interest_value, open_interest_source = self._get_option_open_interest_with_source(
                    ticker_data,
                    option_type,
                )
                if open_interest_value is not None:
                    result['openInterest'] = open_interest_value
                    result['open_interest'] = open_interest_value
                else:
                    liquidity_missing_fields.append('openInterest')
                result['liquidity_missing_fields'] = liquidity_missing_fields
                result['open_interest_source'] = open_interest_source
                result['open_interest_as_of'] = None
                result['open_interest_as_of_status'] = 'unavailable'
                result['open_interest_observed_at'] = datetime.now(timezone.utc).isoformat(timespec='seconds')
                
                # 計算中間價（排除倒掛盤口 bid > ask）
                if 'bid' in result and 'ask' in result:
                    if result['ask'] >= result['bid']:
                        result['mid'] = (result['bid'] + result['ask']) / 2
                    else:
                        result['warnings'].append(
                            f"倒掛盤口 (crossed market): bid={result['bid']} > ask={result['ask']}，略過 mid"
                        )
                elif self._is_valid_price(getattr(ticker_data, 'markPrice', None)):
                    result['mid'] = float(ticker_data.markPrice)
            
            # 評估數據質量
            result['data_quality'] = self._assess_data_quality(result)
            
            # 盤外時段警告
            if result['outside_rth']:
                result['warnings'].append('數據獲取於盤外時段，Greeks 可能不準確')
            
            # 過濾 None 值（保留重要字段）
            important_fields = ['strike', 'expiration', 'option_type', 'source', 'data_quality', 
                               'greeks_source', 'outside_rth', 'warnings', 'market_data_type']
            result = {k: v for k, v in result.items() if v is not None or k in important_fields}
            
            logger.info(f"* 獲取期權 Greeks 完成: data_quality={result.get('data_quality')}, converged={result.get('greeks_converged')}")
            return result
                
        except Exception as e:
            self.last_error = str(e)
            self._record_error(0, str(e), f'get_option_greeks({ticker}, {strike}, {option_type})')
            logger.error(f"x 獲取 Greeks 失敗: {e}")
            return None
        finally:
            if market_data_requested and option is not None:
                try:
                    self._release_mkt_data_lease(option, 'option_greeks_stream', 'get_option_greeks')
                except Exception:
                    logger.debug("Unable to cancel option Greeks market data", exc_info=True)

    @staticmethod
    def _finite_ibkr_number(value, *, max_abs: float = 1e100) -> Optional[float]:
        """Return float if value is a finite, non-bool, non-DBL_MAX IBKR number."""
        if value is None or isinstance(value, bool):
            return None
        try:
            num = float(value)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(num) or abs(num) >= max_abs:
            return None
        return num

    def _is_valid_price(self, price) -> bool:
        """檢查價格是否有效（非 NaN、非 Inf、非 DBL_MAX、> 0）"""
        p = self._finite_ibkr_number(price)
        if p is None or p <= 0:
            return False
        return True

    def _cancel_mkt_data_if_active(self, contract: Contract, ticker=None) -> bool:
        """Cancel a temporary market-data request if IBKR has not ended it."""
        wrapper = getattr(self.ib, 'wrapper', None)
        if wrapper is not None:
            ticker_map = getattr(wrapper, 'ticker2ReqId', {}).get('mktData', {})
            active_requests = getattr(wrapper, '_reqId2Contract', {})
            request_id = ticker_map.get(ticker) if ticker is not None else None
            if request_id is None and active_requests:
                target_conid = getattr(contract, 'conId', 0)
                for req_id, active_contract in list(active_requests.items()):
                    if active_contract is contract or (
                        target_conid and getattr(active_contract, 'conId', 0) == target_conid
                    ):
                        request_id = req_id
                        break
            if request_id not in active_requests:
                return False
        self.ib.cancelMktData(contract)
        return True

    @staticmethod
    def _optional_int(value) -> Optional[int]:
        if value is None or isinstance(value, bool):
            return None
        try:
            numeric_value = float(value)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(numeric_value) or numeric_value < 0 or abs(numeric_value) >= 1e100:
            return None
        return int(numeric_value)

    def _get_option_open_interest_from_ticker(self, ticker_data, option_type: str) -> Optional[int]:
        value, _ = self._get_option_open_interest_with_source(ticker_data, option_type)
        return value

    def _get_option_open_interest_with_source(self, ticker_data, option_type: str) -> tuple[Optional[int], Optional[str]]:
        """Return the side-specific OI tick and its IBKR field provenance.

        IBKR does not expose an OI as-of timestamp on the tested ``Ticker``
        surface.  The caller therefore records the source field and observed
        time separately instead of treating the observation time as OI age.
        """
        right = str(option_type or '').upper()
        side_name = 'callOpenInterest' if right in {'C', 'CALL'} else 'putOpenInterest'
        side_value = getattr(ticker_data, side_name, None)
        generic_value = getattr(ticker_data, 'openInterest', None)
        for value, source in ((side_value, f'ibkr_ticker_{side_name}'),
                              (generic_value, 'ibkr_ticker_openInterest')):
            normalized = self._optional_int(value)
            if normalized is not None:
                return normalized, source
        return None, None
    
    def get_option_quote(self, ticker: str, strike: float, 
                         expiration: str, option_type: str = 'C') -> Optional[OptionQuoteData]:
        """
        獲取期權報價數據（優化版，使用完整 Tick Tags）
        
        這個方法專門獲取期權的基本報價數據，包含數據質量指標。
        
        參數:
            ticker: 股票代碼
            strike: 行使價
            expiration: 到期日期 (YYYY-MM-DD)
            option_type: 'C' (Call) 或 'P' (Put)
        
        返回:
            OptionQuoteData: 包含報價、數據質量、警告等完整信息
        """
        if not self.is_connected():
            if not self.connect():
                logger.warning("! IBKR 未連接，無法獲取期權報價")
                return None
        
        option = None
        market_data_requested = False
        try:
            logger.info(f"開始獲取 {ticker} {strike} {option_type} 期權報價 (IBKR 優化版)...")
            
            # 刷新 Market Data Type
            self.refresh_market_data_type()
            
            expiration_info = normalize_ibkr_expiration(expiration)
            expiration = expiration_info['canonical']

            # 轉換日期格式
            exp_formatted = expiration_info['ibkr']
            
            # 創建期權合約（明確指定標準 multiplier='100' 避免匹配調整型/mini 合約）
            option = Option(
                symbol=ticker,
                lastTradeDateOrContractMonth=exp_formatted,
                strike=strike,
                right=option_type,
                multiplier='100',
                exchange='SMART',
                currency='USD'
            )
            
            qualified = []
            try:
                qualified = self.ib.qualifyContracts(option)
            except Exception as qual_err:
                logger.debug(f"  合約驗證時出現警告（可忽略）: {qual_err}")
            
            if not qualified or not option.conId:
                logger.warning(f"! 無法驗證期權合約: {ticker} {strike} {option_type}")
                return None
            if str(getattr(qualified[0], 'multiplier', '') or '') not in ('', '100'):
                logger.warning(f"! 匹配的期權合約乘數非標準 100: {getattr(qualified[0], 'multiplier', None)}")
                return None
            
            # 請求期權報價 - 使用完整 Generic Tick Tags（經 SubscriptionManager 租約，C-05）
            self._acquire_mkt_data_lease(option, 'option_quote_stream', 'get_option_quote')
            market_data_requested = True
            self.ib.reqMktData(option, self._generic_tick_list, False, False)
            
            # 等待數據（增加等待時間以確保數據完整）
            ticker_data = None
            for i in range(10):  # 最多等待 10 秒
                self.ib.sleep(1)
                ticker_data = self.ib.ticker(option)
                if ticker_data:
                    has_bid = self._is_valid_price(ticker_data.bid)
                    has_ask = self._is_valid_price(ticker_data.ask)
                    if has_bid or has_ask:
                        # 再等待一下讓更多數據到達
                        if i < 3:
                            continue
                        break
            
            if not ticker_data:
                return None
            
            result = {
                'strike': strike,
                'expiration': expiration,
                'option_type': option_type,
                'data_source': 'ibkr_opra',
                'market_data_type': self._current_market_data_type,
                'outside_rth': not self.is_rth(),
                'warnings': [],
                'tick_tags_used': self._generic_tick_list
            }
            
            # 收集報價數據
            try:
                logger.debug(f"  原始數據: bid={ticker_data.bid}, ask={ticker_data.ask}, last={ticker_data.last}, volume={ticker_data.volume}")
                
                if self._is_valid_price(ticker_data.bid):
                    result['bid'] = float(ticker_data.bid)
                else:
                    result.setdefault('quote_missing_fields', []).append('bid')
                
                if self._is_valid_price(ticker_data.ask):
                    result['ask'] = float(ticker_data.ask)
                else:
                    result.setdefault('quote_missing_fields', []).append('ask')

                bid_size = self._optional_int(getattr(ticker_data, 'bidSize', None))
                ask_size = self._optional_int(getattr(ticker_data, 'askSize', None))
                if bid_size is not None:
                    result['bid_size'] = bid_size
                if ask_size is not None:
                    result['ask_size'] = ask_size
                
                if self._is_valid_price(ticker_data.last):
                    result['last'] = float(ticker_data.last)
                    result['lastPrice'] = float(ticker_data.last)
                    result['last_price'] = float(ticker_data.last)
                else:
                    result.setdefault('quote_missing_fields', []).append('lastPrice')
                
                volume_value = self._optional_int(getattr(ticker_data, 'volume', None))
                if volume_value is not None:
                    result['volume'] = volume_value
                else:
                    result.setdefault('liquidity_missing_fields', []).append('volume')
                
                # Open Interest
                open_interest_value, open_interest_source = self._get_option_open_interest_with_source(
                    ticker_data,
                    option_type,
                )
                if open_interest_value is not None:
                    result['openInterest'] = open_interest_value
                    result['open_interest'] = open_interest_value
                else:
                    result.setdefault('liquidity_missing_fields', []).append('openInterest')
                result['open_interest_source'] = open_interest_source
                result['open_interest_as_of'] = None
                result['open_interest_as_of_status'] = 'unavailable'
                result['open_interest_observed_at'] = datetime.now(timezone.utc).isoformat(timespec='seconds')
                
                # Greeks（如果可用；過濾 NaN / Inf / DBL_MAX sentinel）
                if ticker_data.modelGreeks:
                    result['delta'] = self._finite_ibkr_number(ticker_data.modelGreeks.delta)
                    result['gamma'] = self._finite_ibkr_number(ticker_data.modelGreeks.gamma)
                    result['theta'] = self._finite_ibkr_number(ticker_data.modelGreeks.theta)
                    result['vega'] = self._finite_ibkr_number(ticker_data.modelGreeks.vega)
                    result['pvDividend'] = self._finite_ibkr_number(getattr(ticker_data.modelGreeks, 'pvDividend', None))
                    
                    # Task 17.3: Apply IV normalization to IBKR data
                    raw_iv = ticker_data.modelGreeks.impliedVol
                    if raw_iv is not None:
                        normalized_iv = normalize_ibkr_model_iv_to_percent(raw_iv)
                        result['impliedVolatility'] = normalized_iv
                        result['implied_volatility'] = normalized_iv
                        result['implied_volatility_percent'] = normalized_iv
                        result['implied_volatility_decimal'] = raw_iv if normalized_iv is not None else None
                    else:
                        result['impliedVolatility'] = None
                    
                    result['undPrice'] = self._finite_ibkr_number(ticker_data.modelGreeks.undPrice)
                    result['optPrice'] = self._finite_ibkr_number(ticker_data.modelGreeks.optPrice)
                    result['greeks_source'] = 'ibkr_model'
                    
                    # 檢查 IV 異常
                    if result.get('impliedVolatility') and result['impliedVolatility'] > IV_SPIKE_THRESHOLD * 100.0:
                        result['warnings'].append(f'IV 異常高 ({result["impliedVolatility"]:.1f}%)')
                        result['iv_spike_warning'] = True
                    
            except (ValueError, TypeError) as e:
                logger.debug(f"  處理報價數據時出錯: {e}")
            
            # Fix 11: 優先使用 Tick 232 Mark Price 作為中間價（攔截 Inf / DBL_MAX）
            mark_price = getattr(ticker_data, 'markPrice', None)
            mp = self._finite_ibkr_number(mark_price)
            if mp is not None and mp > 0:
                result['markPrice'] = mp
                result['mark_price'] = mp
                result['mid'] = mp  # 使用 IBKR 的 markPrice 而非 (bid+ask)/2
                logger.debug(f"  Tick 232 Mark Price: ${mp:.4f}")
            
            # Fallback: 如果沒有 markPrice，使用 (bid+ask)/2（排除倒掛盤口）
            if 'mid' not in result and 'bid' in result and 'ask' in result:
                if result['ask'] >= result['bid']:
                    result['mid'] = (result['bid'] + result['ask']) / 2
                else:
                    result.setdefault('warnings', []).append(
                        f"倒掛盤口 (crossed market): bid={result['bid']} > ask={result['ask']}，略過 mid"
                    )

            # Preserve actual quote-venue provenance when IBKR dispatches it.
            # The SMART contract route is intentionally not used as a venue.
            result.update(self._exchange_provenance_fields(
                ticker_data, self._smart_component_maps_for_tickers((ticker_data,)),
                outside_rth=result['outside_rth'],
            ))
            result['quote_observed_at'] = datetime.now(timezone.utc).isoformat(timespec='seconds')
            result['source_timestamp'] = None
            result['source_timestamp_status'] = 'unavailable_from_ticker'
            result['quote_timestamp_status'] = 'local_observation_time_only'
            result['exchange'] = (
                result.get('bid_exchange')
                or result.get('ask_exchange')
                or result.get('last_exchange')
            )
            
            # 評估數據質量
            result['data_quality'] = self._assess_data_quality(result)
            
            # 盤外時段警告
            if result['outside_rth']:
                result['warnings'].append('數據獲取於盤外時段')
            
            logger.info(f"* 獲取期權報價成功: data_quality={result.get('data_quality')}")
            return result
            
        except Exception as e:
            self._record_error(0, str(e), f'get_option_quote({ticker}, {strike}, {option_type})')
            logger.error(f"x 獲取期權報價失敗: {e}")
            return None
        finally:
            if market_data_requested and option is not None:
                try:
                    self._release_mkt_data_lease(option, 'option_quote_stream', 'get_option_quote')
                except Exception:
                    logger.debug("Unable to cancel option quote market data", exc_info=True)
    
    def get_bid_ask_spread(self, ticker: str, strike: float, 
                          expiration: str, option_type: str = 'C') -> Optional[float]:
        """
        獲取實時 Bid/Ask 價差
        
        參數:
            ticker: 股票代碼
            strike: 行使價
            expiration: 到期日期
            option_type: 'C' 或 'P'
        
        返回:
            float: 價差（美元），失敗返回 None
        """
        if not self.is_connected():
            if not self.connect():
                return None
        
        option = None
        market_data_requested = False
        try:
            expiration_info = normalize_ibkr_expiration(expiration)

            # 轉換日期格式: YYYY-MM-DD -> YYYYMMDD
            exp_formatted = expiration_info['ibkr']
            
            option = Option(
                ticker,
                exp_formatted,
                strike,
                option_type,
                exchange='SMART',
                multiplier='100',
                currency='USD',
            )
            qualified = self.ib.qualifyContracts(option)
            if not qualified or not getattr(option, 'conId', None):
                return None
            self._acquire_mkt_data_lease(option, 'option_spread_stream', 'get_bid_ask_spread')
            market_data_requested = True
            self.ib.reqMktData(option, self._generic_tick_list, False, False)
            self.ib.sleep(1)
            
            ticker_data = self.ib.ticker(option)
            bid = getattr(ticker_data, 'bid', None) if ticker_data else None
            ask = getattr(ticker_data, 'ask', None) if ticker_data else None
            if self._is_valid_price(bid) and self._is_valid_price(ask) and float(ask) >= float(bid):
                spread = float(ask) - float(bid)
                logger.info(f"* Bid/Ask 價差: ${spread:.2f}")
                return spread
            else:
                return None
                
        except Exception as e:
            logger.error(f"x 獲取 Bid/Ask 價差失敗: {e}")
            return None
        finally:
            if market_data_requested and option is not None:
                try:
                    self._release_mkt_data_lease(option, 'option_spread_stream', 'get_bid_ask_spread')
                except Exception:
                    logger.debug("Unable to cancel bid/ask market data", exc_info=True)
    
    def _get_option_data(self, contract: Contract) -> Optional[Dict[str, Any]]:
        """獲取單個期權合約的市場數據"""
        market_data_requested = False
        try:
            self._acquire_mkt_data_lease(contract, 'option_data_stream', '_get_option_data')
            market_data_requested = True
            self.ib.reqMktData(contract, getattr(self, '_generic_tick_list', ''), False, False)
            self.ib.sleep(0.5)  # 等待數據
            
            ticker_data = self.ib.ticker(contract)
            if not ticker_data:
                return None
            
            # Task 17.3: Apply IV normalization to IBKR data
            raw_iv = getattr(ticker_data, 'impliedVolatility', None)
            normalized_iv = None
            
            # 🔧 P-5 Fix: 過濾 IV = 0（無效數據）
            if raw_iv is not None and raw_iv > 0:
                normalized_iv = normalize_ibkr_model_iv_to_percent(raw_iv)
            elif raw_iv == 0:
                logger.debug(f"IV = 0 (無效數據)，設為 None")
                normalized_iv = None
            
            # Keep received zero values and normalize unavailable volume/OI ticks.
            open_interest = self._get_option_open_interest_from_ticker(
                ticker_data,
                getattr(contract, 'right', ''),
            )
            volume = self._optional_int(getattr(ticker_data, 'volume', None))
            liquidity_missing_fields = []
            if volume is None:
                liquidity_missing_fields.append('volume')
            if open_interest is None:
                liquidity_missing_fields.append('openInterest')
            bid = float(ticker_data.bid) if self._is_valid_price(getattr(ticker_data, 'bid', None)) else None
            ask = float(ticker_data.ask) if self._is_valid_price(getattr(ticker_data, 'ask', None)) else None
            last = float(ticker_data.last) if self._is_valid_price(getattr(ticker_data, 'last', None)) else None
            
            deliverable = (
                getattr(contract, 'underlyingSharesPerContract', None)
                or getattr(contract, 'underlying_shares_per_contract', None)
                or getattr(contract, 'deliverableShares', None)
                or getattr(contract, 'deliverable_shares', None)
            )
            deliverable_value, deliverable_status = resolve_contract_multiplier(deliverable)
            return {
                'strike': contract.strike,
                'expiration': contract.lastTradeDateOrContractMonth,
                'option_type': contract.right,
                'bid': bid,
                'ask': ask,
                'last': last,
                'lastPrice': last,
                'last_price': last,
                'volume': volume,
                'openInterest': open_interest,
                'open_interest': open_interest,
                'impliedVolatility': normalized_iv,
                'implied_volatility': normalized_iv,
                'underlying_shares_per_contract': (
                    deliverable_value if deliverable_status == 'valid' else None
                ),
                'underlying_shares_per_contract_status': deliverable_status,
                'underlying_shares_per_contract_source': (
                    'ibkr_contract_explicit' if deliverable_status == 'valid' else None
                ),
                'delta': self._finite_ibkr_number(ticker_data.modelGreeks.delta) if ticker_data.modelGreeks else None,
                'gamma': self._finite_ibkr_number(ticker_data.modelGreeks.gamma) if ticker_data.modelGreeks else None,
                'theta': self._finite_ibkr_number(ticker_data.modelGreeks.theta) if ticker_data.modelGreeks else None,
                'vega': self._finite_ibkr_number(ticker_data.modelGreeks.vega) if ticker_data.modelGreeks else None,
                'volume_missing': volume is None,
                'open_interest_missing': open_interest is None,
                'liquidity_missing_fields': liquidity_missing_fields,
                'data_source': 'ibkr'
            }
        except Exception as e:
            logger.debug(f"獲取期權數據失敗: {e}")
            return None
        finally:
            if market_data_requested:
                try:
                    self._release_mkt_data_lease(contract, 'option_data_stream', '_get_option_data')
                except Exception:
                    logger.debug("Unable to cancel option data market data", exc_info=True)
    
    def _subscription_contract_key(self, contract: Contract) -> str:
        con_id = getattr(contract, 'conId', 0)
        if con_id:
            return str(con_id)
        symbol = str(getattr(contract, 'symbol', '') or '').strip().upper()
        sec_type = str(getattr(contract, 'secType', '') or '').strip().upper()
        expiry = str(getattr(contract, 'lastTradeDateOrContractMonth', '') or '')
        strike = str(getattr(contract, 'strike', '') or '')
        right = str(getattr(contract, 'right', '') or '')
        return f"{symbol}:{sec_type}:{expiry}:{strike}:{right}"

    def _acquire_mkt_data_lease(
        self,
        contract: Contract,
        tick_type: str,
        consumer: str,
        *,
        is_snapshot: bool = False,
    ) -> Optional[Any]:
        """Acquire a reference-counted market-data lease via SubscriptionManager (S-01, H-02, R2-C01)."""
        mgr = getattr(self, 'subscription_manager', None)
        if mgr is None:
            return None
        con_key = self._subscription_contract_key(contract)
        account = str(getattr(self, 'account_id', '') or '')
        return mgr.acquire(
            con_id=con_key,
            tick_type=tick_type,
            consumer=consumer,
            account=account,
            is_snapshot=is_snapshot,
        )

    def _release_mkt_data_lease(
        self,
        contract: Contract,
        tick_type: str,
        consumer: str,
        ticker=None,
        *,
        is_snapshot: bool = False,
    ) -> bool:
        """Release lease and cancel broker market data ONLY when final streaming owner releases (R2-C01)."""
        mgr = getattr(self, 'subscription_manager', None)
        if mgr is not None:
            con_key = self._subscription_contract_key(contract)
            account = str(getattr(self, 'account_id', '') or '')
            should_cancel, _ = mgr.release(con_id=con_key, tick_type=tick_type, consumer=consumer, account=account)
            if is_snapshot:
                # Never cancel a snapshot if a live streaming lease owns this contract,
                # or if wrapper is absent / already completed via tickSnapshotEnd.
                if hasattr(mgr, 'has_active_streaming_lease') and mgr.has_active_streaming_lease(con_key, account=account):
                    return False
                if getattr(self.ib, 'wrapper', None) is None:
                    return False
                return self._cancel_mkt_data_if_active(contract, ticker)
            if not should_cancel:
                return False
        return self._cancel_mkt_data_if_active(contract, ticker)

    def start_stock_quote_monitor(self, ticker: str) -> Dict[str, Any]:
        """Subscribe once per symbol on this client, for in-scan reuse."""
        symbol = str(ticker or '').strip().upper()
        monitors = getattr(self, '_stock_quote_monitors', None)
        if monitors is None:
            monitors = self._stock_quote_monitors = {}
        if symbol in monitors:
            return {'status': 'reused', 'ticker': symbol, 'requests': 0}
        if not self.is_connected():
            return {'status': 'unavailable', 'reason': 'ibkr_not_connected'}
        contract = Stock(symbol, 'SMART', 'USD')
        self.ib.qualifyContracts(contract)
        # Include dividend tick 456 in the existing stock subscription, so
        # local option calculations need no second stock stream.
        self._acquire_mkt_data_lease(contract, 'stock_mkt_data', 'stock_quote_monitor')
        try:
            ticker_data = self.ib.reqMktData(contract, '456', False, False)
        except Exception:
            self._release_mkt_data_lease(contract, 'stock_mkt_data', 'stock_quote_monitor')
            raise
        monitors[symbol] = (contract, ticker_data)
        return {'status': 'subscribed', 'ticker': symbol, 'requests': 1}

    def stop_stock_quote_monitors(self) -> None:
        """Cancel only subscriptions owned by this monitor."""
        monitors = getattr(self, '_stock_quote_monitors', {})
        for contract, ticker_data in list(monitors.values()):
            try:
                self._release_mkt_data_lease(contract, 'stock_mkt_data', 'stock_quote_monitor', ticker=ticker_data)
            except Exception:
                pass
        monitors.clear()

    def read_stock_quote_monitor(self, ticker: str) -> Optional[Dict[str, Any]]:
        """Read the latest received ticker without making a provider request."""
        monitor = getattr(self, '_stock_quote_monitors', {}).get(str(ticker).upper())
        if monitor is None:
            return None
        _, ticker_data = monitor
        def positive(value):
            if isinstance(value, bool):
                return None
            try:
                number = float(value)
            except (TypeError, ValueError):
                return None
            return number if math.isfinite(number) and 0 < number < 1e100 else None
        bid = positive(getattr(ticker_data, 'bid', None))
        ask = positive(getattr(ticker_data, 'ask', None))
        last = positive(getattr(ticker_data, 'last', None))
        mid = (bid + ask) / 2 if bid is not None and ask is not None and ask >= bid else None
        price = mid if mid is not None else last
        observed = _ibkr_observation_timestamp(getattr(ticker_data, 'time', None))
        market_type = getattr(ticker_data, 'marketDataType', None) or self._current_market_data_type
        live = market_type == MARKET_DATA_TYPE_LIVE and self._current_market_data_type == MARKET_DATA_TYPE_LIVE
        crossed = bid is not None and ask is not None and ask < bid
        freshness = assess_freshness(None, observed, allow_observation_only=live)
        return {
            'ticker': str(ticker).upper(), 'price': price,
            'source': 'ibkr_stock_bid_ask_mid' if mid is not None else 'ibkr_stock_last' if last else None,
            'bid': bid, 'ask': ask, 'last': last, 'observed_at': observed,
            'quote_observed_at': observed, 'source_timestamp': None,
            'price_timestamp_status': 'ibkr_tick_observation_only' if observed else 'timestamp_unavailable',
            'captured_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
            'market_data_type': market_type, 'outside_rth': not self.is_rth(),
            'freshness': freshness['freshness'],
            'data_age_seconds': freshness.get('data_age_seconds'),
            'quote_usable_for_execution': bool(price and live and not crossed and observed and is_usable_realtime(freshness, allow_observation_only=True)),
            'request_mode': 'existing_stock_subscription', 'additional_provider_requests': 0,
        }

    def get_stock_price_snapshot(self, ticker: str) -> Dict[str, Any]:
        """Return a read-only stock quote with source and failure diagnostics.

        Keep the object returned by ``reqMktData`` as a fallback because some
        ib_insync versions do not immediately expose it through
        ``ib.ticker(contract)``.
        """
        from datetime import datetime, timezone

        normalized_ticker = str(ticker or '').upper().strip()
        result: Dict[str, Any] = {
            'ticker': normalized_ticker,
            'price': None,
            'source': None,
            'status': 'unavailable',
            'reason': None,
            # Do not populate this until a quote was actually received.  A
            # function-call timestamp cannot prove that the provider returned
            # a current quote.
            'observed_at': None,
            'source_timestamp': None,
            'source_timestamp_status': 'unavailable_from_ticker',
            'price_timestamp_status': 'timestamp_unavailable',
            'freshness': 'unknown',
            'freshness_reason': 'provider_timestamp_unavailable',
            'data_age_seconds': None,
            'freshness_max_age_seconds': DEFAULT_MAX_AGE_SECONDS,
            'realtime_eligible': False,
            'quote_usable_for_execution': False,
            'market_data_type': self._current_market_data_type,
            'outside_rth': not self.is_rth(),
            'read_only': True,
        }
        if not self.is_connected() and not self.connect():
            result['reason'] = 'ibkr_not_connected'
            return result

        # Session errors (for example IBKR 10197) can change the effective
        # market-data type after connect.  Refresh it before deciding whether
        # an observation-only timestamp is eligible for execution.
        try:
            self.refresh_market_data_type()
        except Exception as exc:
            logger.debug("Unable to refresh IBKR market-data type for stock snapshot: %s", exc)
        result['market_data_type'] = self._current_market_data_type
        result['outside_rth'] = not self.is_rth()

        def positive(value: Any) -> float | None:
            if isinstance(value, bool):
                return None
            try:
                number = float(value)
            except (TypeError, ValueError):
                return None
            return number if math.isfinite(number) and 0 < number < 1e100 else None

        snapshot_contract = None
        snapshot_ticker = None
        snapshot_requested = False
        try:
            monitor = getattr(self, '_stock_quote_monitors', {}).get(normalized_ticker)
            if monitor is not None:
                contract, requested_ticker = monitor
            else:
                contract = Stock(normalized_ticker, 'SMART', 'USD')
                snapshot_contract = contract
                self.ib.qualifyContracts(contract)
                self._acquire_mkt_data_lease(contract, 'stock_snapshot', 'stock_price_snapshot', is_snapshot=True)
                snapshot_requested = True
                requested_ticker = self.ib.reqMktData(contract, '', True, False)
                snapshot_ticker = requested_ticker
            start_time = time.time()
            close_candidate = None
            while time.time() - start_time < 4:
                self.ib.sleep(0.1)
                try:
                    ticker_data = self.ib.ticker(contract)
                except Exception:
                    ticker_data = None
                def quote_fields(source):
                    if source is None:
                        return {}
                    try:
                        market_value = source.marketPrice()
                    except Exception:
                        market_value = None
                    return {
                        'last': positive(getattr(source, 'last', None)),
                        'close': positive(getattr(source, 'close', None)),
                        'bid': positive(getattr(source, 'bid', None)),
                        'ask': positive(getattr(source, 'ask', None)),
                        'market_price': positive(market_value),
                    }

                fields = quote_fields(ticker_data)
                if not any(fields.values()) and requested_ticker is not None:
                    ticker_data = requested_ticker
                    fields = quote_fields(ticker_data)
                if ticker_data is None:
                    continue
                ticker_time = _ibkr_observation_timestamp(getattr(ticker_data, 'time', None))
                result['quote_fields'] = fields

                def mark_observation() -> None:
                    captured_at = ticker_time or datetime.now(timezone.utc).isoformat(timespec='seconds')
                    result['observed_at'] = captured_at
                    result['quote_observed_at'] = captured_at
                    result['price_timestamp_status'] = (
                        'ibkr_tick_observation_only'
                        if ticker_time else 'local_capture_time_only'
                    )

                last = fields.get('last')
                if last is not None:
                    mark_observation()
                    result.update({'price': last, 'source': 'ibkr_stock_last', 'status': 'available'})
                    break

                bid = fields.get('bid')
                ask = fields.get('ask')
                if bid is not None and ask is not None and ask >= bid:
                    mark_observation()
                    result.update({
                        'price': (bid + ask) / 2.0,
                        'source': 'ibkr_stock_bid_ask_mid',
                        'status': 'available',
                        'bid': bid,
                        'ask': ask,
                    })
                    break

                close = fields.get('close')
                market_price = fields.get('market_price')
                # Guard against ib_insync Ticker.marketPrice() silently falling back to previous close
                # or computing mid on crossed/inverted quotes (bid > ask) (P0-25).
                is_crossed_quote = bid is not None and ask is not None and bid > ask
                is_close_fallback = (
                    market_price is not None
                    and close is not None
                    and math.isclose(market_price, close, rel_tol=1e-9, abs_tol=1e-9)
                )
                if market_price is not None and not is_close_fallback and not is_crossed_quote:
                    mark_observation()
                    result.update({'price': market_price, 'source': 'ibkr_stock_market_price', 'status': 'available'})
                    break

                if close is not None:
                    close_candidate = close

            if result['price'] is None and close_candidate is not None:
                result.update({'price': close_candidate, 'source': 'ibkr_stock_close', 'status': 'available'})
                result['price_is_previous_close'] = True
                result['reason'] = 'previous_close_only'
                result['price_timestamp_status'] = 'previous_close_not_current_quote'
            if result['price'] is None:
                result['reason'] = 'no_positive_stock_quote_after_snapshot_wait'

            live_observation = (
                result.get('status') == 'available'
                and result.get('source') != 'ibkr_stock_close'
                and self._current_market_data_type == MARKET_DATA_TYPE_LIVE
            )
            try:
                from config.settings import settings
                max_age_seconds = int(getattr(settings, 'MAX_REALTIME_AGE_SECONDS', DEFAULT_MAX_AGE_SECONDS))
            except (ImportError, TypeError, ValueError):
                max_age_seconds = DEFAULT_MAX_AGE_SECONDS
            freshness = assess_freshness(
                source_timestamp=result.get('source_timestamp'),
                observed_at=result.get('observed_at'),
                max_age_seconds=max_age_seconds,
                allow_observation_only=live_observation,
            )
            if result.get('observed_at') is None:
                freshness['observed_at'] = None
            result.update(freshness)
            result['realtime_eligible'] = result.get('freshness') == 'fresh'
            result['quote_usable_for_execution'] = bool(
                live_observation
                and not result.get('price_is_previous_close', False)
                and is_usable_realtime(result, allow_observation_only=True)
            )
            if not result['quote_usable_for_execution'] and result.get('status') == 'available':
                result['quote_freshness_warning'] = (
                    'delayed_or_frozen_market_data'
                    if self._current_market_data_type != MARKET_DATA_TYPE_LIVE
                    else result.get('freshness_reason') or 'quote_timestamp_unverified'
                )
            logger.info(
                "IBKR stock snapshot %s: status=%s source=%s price=%s",
                normalized_ticker, result['status'], result['source'], result['price'],
            )
            return result
        except Exception as exc:
            result['reason'] = f'{type(exc).__name__}: {exc}'
            logger.error("IBKR stock snapshot failed for %s: %s", normalized_ticker, exc)
            return result
        finally:
            if snapshot_requested and snapshot_contract is not None:
                try:
                    self._release_mkt_data_lease(
                        snapshot_contract, 'stock_snapshot', 'stock_price_snapshot', ticker=snapshot_ticker, is_snapshot=True
                    )
                except Exception:
                    logger.debug("Unable to cancel stock snapshot request", exc_info=True)

    def get_stock_price(self, ticker: str) -> Optional[float]:
        """Return the numeric price from the read-only stock snapshot."""
        snapshot = self.get_stock_price_snapshot(ticker)
        return snapshot.get('price') if snapshot.get('status') == 'available' else None

    @staticmethod
    def _tick_available(value) -> bool:
        if value is None:
            return False
        try:
            numeric_value = float(value)
        except (TypeError, ValueError):
            return False
        return math.isfinite(numeric_value) and numeric_value >= 0

    def _option_snapshot_wait_stats(self, contracts: List[Contract]) -> Dict[str, Any]:
        stats = {
            'total_contracts': len(contracts),
            'quote_liquidity_pending': 0,
            'quote_data_count': 0,
            'liquidity_tick_count': 0,
            'model_greeks_count': 0,
            'model_iv_count': 0,
            'two_sided_quote_count': 0,
            'wide_spread_count': 0,
            'mark_only_count': 0,
            'mark_without_two_sided_quote_count': 0,
            'open_interest_source_count': 0,
            'open_interest_as_of_count': 0,
            'open_interest_as_of_unavailable_count': 0,
            'quote_condition_available_count': 0,
            'quote_condition_unavailable_count': 0,
            'exchange_provenance_count': 0,
        }

        for contract in contracts:
            ticker_data = self.ib.ticker(contract)
            if not ticker_data:
                stats['quote_liquidity_pending'] += 1
                continue

            bid = getattr(ticker_data, 'bid', None)
            ask = getattr(ticker_data, 'ask', None)
            last = getattr(ticker_data, 'last', None)
            mark = getattr(ticker_data, 'markPrice', None)
            has_bid = self._is_valid_price(bid)
            has_ask = self._is_valid_price(ask)
            has_last = self._is_valid_price(last)
            has_mark = self._is_valid_price(mark)
            has_two_sided_quote = has_bid and has_ask and float(ask) >= float(bid)
            has_quote_data = (
                has_last or has_bid or has_ask or has_mark or
                bool(
                    getattr(ticker_data, 'modelGreeks', None)
                    and self._is_valid_price(ticker_data.modelGreeks.impliedVol)
                )
            )

            side_oi = (
                getattr(ticker_data, 'callOpenInterest', None)
                if getattr(contract, 'right', '') == 'C'
                else getattr(ticker_data, 'putOpenInterest', None)
            )
            has_volume_tick = self._tick_available(getattr(ticker_data, 'volume', None))
            has_oi_tick = (
                self._tick_available(side_oi) or
                self._tick_available(getattr(ticker_data, 'openInterest', None))
            )
            has_liquidity_tick = has_volume_tick and has_oi_tick
            if has_oi_tick:
                stats['open_interest_source_count'] += 1
                # IBKR reqMktData exposes the OI value but no provider as-of
                # timestamp on the tested Ticker surface.
                stats['open_interest_as_of_unavailable_count'] += 1
            if getattr(ticker_data, 'quoteCondition', None) is not None or getattr(ticker_data, 'quote_condition', None) is not None:
                stats['quote_condition_available_count'] += 1
            else:
                stats['quote_condition_unavailable_count'] += 1
            if any(getattr(ticker_data, field, None) for field in ('bidExchange', 'askExchange', 'lastExchange')):
                stats['exchange_provenance_count'] += 1

            if has_quote_data:
                stats['quote_data_count'] += 1
            if has_liquidity_tick:
                stats['liquidity_tick_count'] += 1
            if has_two_sided_quote:
                stats['two_sided_quote_count'] += 1
                mid = (float(bid) + float(ask)) / 2.0
                if mid > 0 and ((float(ask) - float(bid)) / mid * 100.0) > 20.0:
                    stats['wide_spread_count'] += 1
            elif has_mark:
                stats['mark_only_count'] += 1
                stats['mark_without_two_sided_quote_count'] += 1

            model_greeks = getattr(ticker_data, 'modelGreeks', None)
            if model_greeks:
                core_greeks = [
                    getattr(model_greeks, 'delta', None),
                    getattr(model_greeks, 'gamma', None),
                    getattr(model_greeks, 'theta', None),
                    getattr(model_greeks, 'vega', None),
                ]
                if all(self._finite_ibkr_number(value) is not None for value in core_greeks):
                    stats['model_greeks_count'] += 1
                raw_miv = self._finite_ibkr_number(getattr(model_greeks, 'impliedVol', None))
                if raw_miv is not None and raw_miv > 0:
                    stats['model_iv_count'] += 1

            if not (has_quote_data and has_liquidity_tick):
                stats['quote_liquidity_pending'] += 1

        return stats

    def _request_smart_component_map(self, key: str, timeout: float) -> Dict[str, Any]:
        """The bboExchange ID is opaque; use it verbatim with ib_insync."""
        code_map = {}
        status = 'empty'
        coro = None
        try:
            coro = self.ib.reqSmartComponentsAsync(key)
            import asyncio as _asyncio
            loop = None
            try:
                loop = _asyncio.get_event_loop_policy().get_event_loop()
            except Exception:
                loop = None
            if loop is not None and not loop.is_closed():
                components = util.run(coro, timeout=timeout) or ()
            else:
                components = _asyncio.run(_asyncio.wait_for(coro, timeout=timeout)) or ()
            for item in components:
                letter = str(getattr(item, 'exchangeLetter', '') or '').strip()
                venue = str(getattr(item, 'exchange', '') or '').strip()
                if len(letter) == 1 and venue:
                    code_map[letter] = venue
            if code_map:
                status = 'available'
        except TimeoutError:
            status = 'timeout'
            if coro is not None:
                try:
                    coro.close()
                except Exception:
                    pass
        except Exception as exc:
            logger.debug("IBKR smart component lookup failed for %s: %s", key, exc)
            status = 'error'
            if coro is not None:
                try:
                    coro.close()
                except Exception:
                    pass
        result = {
            'status': status,
            'components': code_map if status == 'available' else {},
            'retry_after': time.monotonic() + self.SMART_COMPONENT_MAPPING_RETRY_SECONDS,
        }
        self._smart_component_maps[key] = result
        return result

    def _smart_component_maps_for_tickers(self, tickers: Iterable[Any]) -> Dict[str, Dict[str, Any]]:
        """Reuse maps per connection; limit new requests and wait per batch."""
        if not self.is_connected() or not self.is_rth():
            return {}
        mapping_ids = dict.fromkeys(
            str(getattr(ticker_data, 'bboExchange', '') or '').strip()
            for ticker_data in tickers
            if any(getattr(ticker_data, field, None) for field in ('bidExchange', 'askExchange', 'lastExchange'))
        )
        maps = {}
        request_count = 0
        deadline = time.monotonic() + self.SMART_COMPONENT_BATCH_TIMEOUT_SECONDS
        for key in mapping_ids:
            if not key:
                continue
            cached = self._smart_component_maps.get(key)
            if cached and (cached['status'] == 'available' or cached['retry_after'] > time.monotonic()):
                maps[key] = cached
                continue
            remaining = deadline - time.monotonic()
            if remaining > 0 and request_count < self.SMART_COMPONENT_MAPPING_LIMIT:
                maps[key] = self._request_smart_component_map(key, remaining)
                request_count += 1
        return maps

    @staticmethod
    def _exchange_provenance_fields(
        ticker_data: Any, maps: Dict[str, Dict[str, Any]] | None = None, *, outside_rth: bool
    ) -> Dict[str, Any]:
        """Preserve IBKR quote-source codes and decode the possible venue set.

        IBKR's bid/ask/last exchange ticks identify the exchange or exchanges
        posting that quote.  The value can contain several one-letter codes;
        it is not a promise that an order would execute on one specific venue.
        Keep the wire value and decoded list separate so downstream reports do
        not turn quote provenance into execution-venue certainty.
        """
        mapping_id = str(getattr(ticker_data, 'bboExchange', '') or '').strip() or None
        mapping = (maps or {}).get(mapping_id) if not outside_rth else None
        code_map = mapping['components'] if mapping else {}
        map_status = (
            'missing' if not mapping_id else
            'outside_rth' if outside_rth else
            mapping['status'] if mapping else 'not_requested'
        )
        result: Dict[str, Any] = {
            'bbo_exchange_map_id': mapping_id,
            'bbo_exchange_map_status': map_status,
            'bbo_exchange_map_semantics': 'opaque_component_exchange_mapping_id',
            'exchange_provenance_semantics': 'quote_posting_venue_set',
            'exchange_provenance_is_single_execution_venue': False,
        }
        for side, attribute in (
            ('bid', 'bidExchange'), ('ask', 'askExchange'), ('last', 'lastExchange'),
        ):
            raw = str(getattr(ticker_data, attribute, '') or '').strip() or None
            decoded = None
            if raw is None:
                status = 'missing'
            elif not mapping_id:
                status = 'unresolved_mapping_id_unavailable'
            elif map_status != 'available':
                status = f'unresolved_mapping_{map_status}'
            elif raw in code_map.values():
                decoded = [raw]
                status = 'already_named'
            elif all(letter in code_map for letter in raw):
                decoded = list(dict.fromkeys(code_map[letter] for letter in raw))
                status = 'decoded'
            else:
                status = 'unresolved_unknown_code'
            result[f'{side}_exchange'] = raw
            result[f'{side}_exchange_raw'] = raw
            result[f'{side}_exchange_decoded'] = decoded
            # Explicit alias for consumers that need the meaning of the list;
            # keep *_decoded for backward compatibility with saved evidence.
            result[f'{side}_exchange_venues'] = decoded
            result[f'{side}_exchange_resolution_status'] = status
        quote_sides = ('bid', 'ask')
        quote_statuses = [result.get(f'{side}_exchange_resolution_status') for side in quote_sides]
        if all(status in {'decoded', 'already_named'} for status in quote_statuses):
            result['exchange_resolution_status'] = 'resolved'
        elif any(str(status).startswith('unresolved') for status in quote_statuses):
            result['exchange_resolution_status'] = 'unresolved'
        elif any(status in {'decoded', 'already_named'} for status in quote_statuses):
            result['exchange_resolution_status'] = 'partial'
        else:
            result['exchange_resolution_status'] = 'missing'
        return result

    @staticmethod
    def _iter_option_snapshot_batches(contracts: List[Contract], batch_size: int):
        size = max(1, int(batch_size))
        for start in range(0, len(contracts), size):
            yield contracts[start:start + size]

    def _snapshot_option_contract_batch(
        self,
        contracts: List[Contract],
        *,
        ticker: str,
        expiration: str,
    ) -> Dict[str, Any]:
        start_time = time.time()
        quote_liquidity_ready_at = None
        delayed_retry_done = False
        wait_stats: Dict[str, Any] = {}
        snapshots = []

        leased_contracts: List[Contract] = []
        try:
            for contract in contracts:
                self._acquire_mkt_data_lease(contract, 'option_chain_batch_stream', 'option_chain_batch')
                leased_contracts.append(contract)
                self.ib.reqMktData(contract, self._generic_tick_list, False, False)

            wait_stats = self._option_snapshot_wait_stats(contracts)
            while time.time() - start_time < self.OPTION_SNAPSHOT_BATCH_WAIT_SECONDS:
                self.ib.sleep(0.2)
                if self._live_market_data_conflict_detected and not delayed_retry_done:
                    switched = self._switch_to_delayed_market_data_for_live_conflict()
                    # Even if the error callback already switched _current_market_data_type,
                    # in-flight subscriptions must still be cancelled and re-subscribed once.
                    if switched or self._current_market_data_type in (MARKET_DATA_TYPE_DELAYED, MARKET_DATA_TYPE_DELAYED_FROZEN):
                        while leased_contracts:
                            c_rel = leased_contracts.pop()
                            try:
                                self._release_mkt_data_lease(c_rel, 'option_chain_batch_stream', 'option_chain_batch')
                            except Exception:
                                pass
                        for contract in contracts:
                            self._acquire_mkt_data_lease(contract, 'option_chain_batch_stream', 'option_chain_batch')
                            leased_contracts.append(contract)
                            self.ib.reqMktData(contract, self._generic_tick_list, False, False)
                        start_time = time.time()
                        quote_liquidity_ready_at = None
                    delayed_retry_done = True
                    continue

                wait_stats = self._option_snapshot_wait_stats(contracts)
                total = max(wait_stats.get('total_contracts', len(contracts)), 1)
                greeks_rate = wait_stats.get('model_greeks_count', 0) / total
                iv_rate = wait_stats.get('model_iv_count', 0) / total
                pending = wait_stats.get('quote_liquidity_pending', len(contracts))
                if pending == 0 and quote_liquidity_ready_at is None:
                    quote_liquidity_ready_at = time.time()
                if greeks_rate >= 0.80 and iv_rate >= 0.80:
                    break
                if quote_liquidity_ready_at is not None and time.time() - quote_liquidity_ready_at >= 3.0:
                    break
                if time.time() - start_time >= 8.0 and pending == 0 and greeks_rate > 0:
                    break

            wait_stats = self._option_snapshot_wait_stats(contracts)
            venue_maps = self._smart_component_maps_for_tickers(self.ib.ticker(c) for c in contracts)
            for contract in contracts:
                try:
                    option_snapshot = self._convert_ticker_to_option_snapshot(
                        contract, ticker, expiration, venue_maps=venue_maps
                    )
                except Exception as exc:
                    logger.debug(
                        "Skipping malformed option snapshot %s: %s",
                        getattr(contract, 'localSymbol', None) or getattr(contract, 'strike', None),
                        exc,
                    )
                    continue
                if option_snapshot:
                    snapshots.append(option_snapshot)

            return {
                'snapshots': snapshots,
                'wait_stats': wait_stats,
                'wait_seconds': round(time.time() - start_time, 2),
            }
        finally:
            while leased_contracts:
                contract = leased_contracts.pop()
                try:
                    self._release_mkt_data_lease(contract, 'option_chain_batch_stream', 'option_chain_batch')
                except Exception:
                    pass

    def get_margin_snapshot(self) -> Dict[str, Any]:
        """Return read-only IBKR account margin values with source provenance."""
        result = {
            'status': 'unavailable', 'source': 'ibkr_account_summary',
            'read_only': True, 'values': {}, 'values_by_currency': {},
            'base_currency': None, 'warnings': [],
        }
        if not self.is_connected() and not self.connect():
            result['warnings'].append('ibkr_not_connected')
            return result
        try:
            rows = self.ib.accountSummary() or []
            wanted = {
                'NetLiquidation', 'AvailableFunds', 'BuyingPower',
                'MaintMarginReq', 'InitMarginReq', 'ExcessLiquidity',
            }
            for row in rows:
                tag = str(getattr(row, 'tag', '') or '')
                if tag not in wanted:
                    continue
                value = getattr(row, 'value', None)
                try:
                    value = float(value)
                except (TypeError, ValueError):
                    pass
                entry = {
                    'value': value,
                    'currency': getattr(row, 'currency', None),
                    'account': getattr(row, 'account', None),
                }
                currency = str(entry['currency'] or 'UNKNOWN').upper()
                result['values_by_currency'].setdefault(tag, {})[currency] = entry
            currencies_seen = set()
            for tag, currency_values in result['values_by_currency'].items():
                currencies_seen.update(currency_values)
                if 'BASE' in currency_values:
                    result['values'][tag] = currency_values['BASE']
                elif len(currency_values) == 1:
                    result['values'][tag] = next(iter(currency_values.values()))
                else:
                    result['warnings'].append(f'mixed_currency_value_requires_base:{tag}')
            if 'BASE' in currencies_seen:
                result['base_currency'] = 'BASE'
            elif len(currencies_seen) == 1:
                result['base_currency'] = next(iter(currencies_seen))
            result['status'] = 'available' if result['values'] else 'unavailable'
            if not result['values']:
                result['warnings'].append('margin_fields_missing')
        except Exception as exc:
            result['warnings'].append(f'margin_api_error:{exc}')
        return result

    def get_fx_conversion_context(
        self,
        base_currency: str,
        currencies: List[str],
        *,
        timeout: float = 4.0,
    ) -> Dict[str, Any]:
        """Fetch read-only two-sided FX quotes for portfolio conversion.

        Rates are currency-to-base midpoints from IBKR ``Forex`` contracts.
        A quote observation is not treated as a provider as-of timestamp; the
        returned context keeps the observation time and quote bounds explicit.
        Every requested non-base currency must have a valid two-sided quote.
        """
        observed_at = datetime.now(timezone.utc).isoformat(timespec='seconds')
        normalized_base = str(base_currency or '').strip().upper()
        requested = sorted({str(item or '').strip().upper() for item in currencies if str(item or '').strip()})
        result: Dict[str, Any] = {
            'status': 'unavailable',
            'source': 'ibkr_forex_reqMktData_snapshot',
            'read_only': True,
            'base_currency': normalized_base or None,
            'rates': {},
            'rate_metadata': {},
            'requested_currencies': requested,
            'missing_currencies': [],
            'warnings': [],
            'as_of': None,
            'provider_as_of_status': 'unavailable',
            'observed_at': observed_at,
            'market_data_type': self._current_market_data_type,
            'outside_rth': None,
        }
        if not normalized_base:
            result['warnings'].append('base_currency_missing')
            return result
        if not requested:
            result['status'] = 'not_required'
            result['rates'][normalized_base] = 1.0
            result['requested_currencies'] = [normalized_base]
            return result
        if normalized_base not in requested:
            requested.append(normalized_base)
            requested.sort()
            result['requested_currencies'] = requested
        if not self.is_connected() and not self.connect():
            result['warnings'].append('ibkr_not_connected')
            result['missing_currencies'] = [item for item in requested if item != normalized_base]
            return result

        try:
            self.refresh_market_data_type()
        except Exception as exc:
            result['warnings'].append(f'market_data_type_refresh_error:{exc}')
        result['market_data_type'] = self._current_market_data_type
        try:
            result['outside_rth'] = not self.is_rth()
        except Exception:
            result['outside_rth'] = None

        def finite_positive(value: Any) -> Optional[float]:
            try:
                number = float(value)
            except (TypeError, ValueError):
                return None
            return number if math.isfinite(number) and number > 0 else None

        def read_pair(pair: str) -> Dict[str, Any] | None:
            contract = Forex(pair)
            qualified = self.ib.qualifyContracts(contract) or []
            # Do not submit reqMktData for an unqualified pair.  IBKR emits an
            # ``Unknown contract`` error for unsupported direct orientations
            # such as JPYHKD even when the inverse HKDJPY is available.
            if not qualified:
                return None
            contract = qualified[0]
            ticker = None
            request_started = False
            try:
                self._acquire_mkt_data_lease(contract, 'forex_snapshot', 'fx_rates', is_snapshot=True)
                request_started = True
                ticker = self.ib.reqMktData(contract, '', True, False)
                deadline = time.time() + max(0.1, float(timeout))
                while time.time() < deadline:
                    self.ib.sleep(0.1)
                    current = self.ib.ticker(contract) or ticker
                    bid = finite_positive(getattr(current, 'bid', None))
                    ask = finite_positive(getattr(current, 'ask', None))
                    if bid is None or ask is None or ask < bid:
                        continue
                    midpoint = (bid + ask) / 2.0
                    if midpoint <= 0 or not math.isfinite(midpoint):
                        continue
                    return {
                        'pair': pair,
                        'bid': bid,
                        'ask': ask,
                        'midpoint': midpoint,
                        'bid_exchange': getattr(current, 'bidExchange', None),
                        'ask_exchange': getattr(current, 'askExchange', None),
                        'observed_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
                        'market_data_type': self._current_market_data_type,
                        'outside_rth': not self.is_rth(),
                    }
                return None
            finally:
                if request_started:
                    self._release_mkt_data_lease(contract, 'forex_snapshot', 'fx_rates', ticker=ticker, is_snapshot=True)

        result['rates'][normalized_base] = 1.0
        for currency in requested:
            if currency == normalized_base:
                continue
            direct_pair = f'{currency}{normalized_base}'
            inverse_pair = f'{normalized_base}{currency}'
            quote = None
            # IBKR does not list every currency orientation.  HKDJPY is the
            # supported quote for converting JPY to HKD on this account; try
            # it first so the known-invalid JPYHKD contract is never qualified.
            pair_candidates = (
                ((inverse_pair, 'inverse'), (direct_pair, 'direct'))
                if normalized_base == 'HKD' and currency == 'JPY'
                else ((direct_pair, 'direct'), (inverse_pair, 'inverse'))
            )
            direction = 'direct'
            for pair, candidate_direction in pair_candidates:
                try:
                    quote = read_pair(pair)
                except Exception as exc:
                    result['warnings'].append(f'fx_quote_error:{pair}:{exc}')
                if quote is not None:
                    direction = candidate_direction
                    break
            if quote is None:
                result['missing_currencies'].append(currency)
                continue
            rate = quote['midpoint'] if direction == 'direct' else 1.0 / quote['midpoint']
            result['rates'][currency] = rate
            result['rate_metadata'][currency] = {
                **quote,
                'direction': direction,
                'currency_to_base_rate': rate,
                'provider_as_of_status': 'unavailable',
            }
        if result['missing_currencies']:
            result['warnings'].extend(
                f'fx_rate_missing:{currency}' for currency in result['missing_currencies']
            )
            return result
        result['status'] = 'available' if len(result['rates']) > 1 else 'not_required'
        return result

    def get_option_position_greeks(self, positions: List[Any]) -> Dict[str, Dict[str, Any]]:
        """Fetch read-only IBKR model Greeks for held option contracts by conId."""
        result: Dict[str, Dict[str, Any]] = {}
        option_contracts = []
        for position in positions or []:
            contract = getattr(position, 'contract', None)
            if (str(getattr(contract, 'secType', '') or '').upper() == 'OPT'
                    and getattr(contract, 'conId', None)):
                option_contracts.append(contract)
        if not option_contracts:
            return result
        if not self.is_connected() and not self.connect():
            return result
        try:
            qualified = self.ib.qualifyContracts(*option_contracts) or []
            if not qualified:
                return result
            self.refresh_market_data_type()
            # ``reqTickers`` uses one-shot snapshot requests and ib_insync ends
            # their snapshot ticker after responses arrive. The helper also
            # cancels a request if a wrapper leaves it in the streaming map.
            tickers = self.ib.reqTickers(*qualified) or []
            for ticker in tickers:
                contract = getattr(ticker, 'contract', None)
                con_id = getattr(contract, 'conId', None)
                if con_id is None:
                    continue
                model = getattr(ticker, 'modelGreeks', None)
                greeks = {
                    name: getattr(model, name, None)
                    for name in ('delta', 'gamma', 'vega', 'theta', 'rho')
                } if model is not None else {}
                valid_core = all(
                    isinstance(greeks.get(name), (int, float))
                    and math.isfinite(float(greeks[name]))
                    for name in ('delta', 'gamma', 'vega', 'theta')
                )
                result[str(con_id)] = {
                    'greeks': greeks,
                    'greeks_source': 'ibkr_snapshot' if valid_core else 'ibkr_snapshot_partial',
                    'greeks_reliability': 'ibkr_authoritative' if valid_core else 'degraded',
                    'implied_volatility': (
                        normalize_ibkr_model_iv_to_percent(getattr(model, 'impliedVol', None))
                        if model is not None else None
                    ),
                    'implied_volatility_decimal': (
                        float(getattr(model, 'impliedVol', None))
                        if model is not None
                        and isinstance(getattr(model, 'impliedVol', None), (int, float))
                        and math.isfinite(float(getattr(model, 'impliedVol', None)))
                        and 0 < float(getattr(model, 'impliedVol', None)) < 1e100
                        else None
                    ),
                    'market_data_type': self._current_market_data_type,
                    'outside_rth': not self.is_rth(),
                    'greeks_timestamp': datetime.now().astimezone().isoformat(timespec='seconds'),
                }
        except Exception as exc:
            logger.warning('Unable to fetch held-option model Greeks: %s', exc)
        finally:
            for ticker in locals().get('tickers', []):
                contract = getattr(ticker, 'contract', None)
                if contract is None:
                    continue
                try:
                    self._cancel_mkt_data_if_active(contract, ticker)
                except Exception:
                    logger.debug(
                        'Unable to clean held-option Greeks snapshot: %s',
                        getattr(contract, 'conId', None),
                        exc_info=True,
                    )
        return result

    def get_margin_what_if(self, candidate: Dict[str, Any]) -> Dict[str, Any]:
        """Request broker margin changes without submitting an order.

        IBKR's ``whatIfOrder`` endpoint returns an ``OrderState`` and does not
        create an order. Missing contract or executable-price fields are
        reported explicitly so callers never turn a partial candidate into a
        fabricated margin delta.
        """
        result = {
            'status': 'unavailable', 'source': 'ibkr_what_if_order',
            'read_only': True, 'order_submitted': False, 'values': {}, 'warnings': [],
        }
        if not isinstance(candidate, dict):
            result['warnings'].append('candidate_missing')
            return result
        ticker = str(candidate.get('ticker') or candidate.get('symbol') or '').strip().upper()
        strike = candidate.get('strike')
        expiry = candidate.get('expiration') or candidate.get('expiry')
        strategy = str(candidate.get('strategy') or '').lower()
        right = str(candidate.get('right') or '').upper()
        side = str(candidate.get('side') or '').upper()
        security_type = str(candidate.get('security_type') or '').upper()
        order_type = str(candidate.get('order_type') or '').upper()
        order_type = {'LMT': 'LIMIT', 'MKT': 'MARKET'}.get(order_type, order_type)
        account_id = str(candidate.get('account_id') or '').strip()
        currency = str(candidate.get('currency') or '').strip().upper()
        raw_con_id = candidate.get('conId', candidate.get('con_id'))
        raw_quantity = candidate.get('quantity')
        try:
            if isinstance(strike, bool):
                raise ValueError
            strike = float(strike)
        except (TypeError, ValueError, OverflowError):
            strike = None
        try:
            if isinstance(raw_con_id, bool):
                raise ValueError
            con_id_number = float(raw_con_id)
            con_id = int(con_id_number) if math.isfinite(con_id_number) and con_id_number > 0 and con_id_number.is_integer() else None
        except (TypeError, ValueError, OverflowError):
            con_id = None
        try:
            if isinstance(raw_quantity, bool):
                raise ValueError
            quantity_number = float(raw_quantity)
            quantity = int(quantity_number) if math.isfinite(quantity_number) and quantity_number > 0 and quantity_number.is_integer() else None
        except (TypeError, ValueError, OverflowError):
            quantity = None
        raw_price = candidate.get('limit_price')
        try:
            if isinstance(raw_price, bool):
                raise ValueError
            price = float(raw_price) if raw_price is not None else None
        except (TypeError, ValueError, OverflowError):
            price = None
        if (
            not re.fullmatch(r'[A-Z0-9.^-]{1,20}', ticker)
            or strike is None or not math.isfinite(strike) or strike <= 0
            or not expiry or right not in {'C', 'P'}
            or side not in {'BUY', 'SELL'} or security_type != 'OPT'
            or strategy not in {'long_call', 'long_put', 'short_call', 'short_put'}
            or (strategy.startswith('long_') and side != 'BUY')
            or (strategy.startswith('short_') and side != 'SELL')
            or right != ('C' if strategy.endswith('call') else 'P')
        ):
            result['warnings'].append('candidate_side_type_or_contract_invalid')
            return result
        if con_id is None:
            result['warnings'].append('candidate_con_id_invalid_or_missing')
            return result
        if quantity is None:
            result['warnings'].append('candidate_quantity_invalid_or_missing')
            return result
        configured_account = str(getattr(self, 'account_id', None) or '').strip()
        if not account_id or not configured_account or account_id != configured_account:
            result['warnings'].append('candidate_account_invalid_or_mismatched')
            return result
        if not currency:
            result['warnings'].append('candidate_currency_missing')
            return result
        if order_type not in {'LIMIT', 'MARKET'}:
            result['warnings'].append('candidate_order_type_invalid_or_missing')
            return result
        if order_type == 'LIMIT' and (price is None or not math.isfinite(price) or price <= 0):
            result['warnings'].append('candidate_limit_price_missing')
            return result
        if order_type == 'MARKET' and price is not None:
            result['warnings'].append('market_what_if_must_not_carry_limit_price')
            return result
        try:
            normalized_expiry = normalize_ibkr_expiration(expiry)
        except (TypeError, ValueError, KeyError):
            result['warnings'].append('candidate_expiration_invalid')
            return result

        if not self.is_connected():
            result['warnings'].append('ibkr_not_connected')
            return result
        try:
            from ib_insync import LimitOrder, MarketOrder
            contract = Option(ticker, normalized_expiry['ibkr'], strike, right, 'SMART', currency=currency)
            contract.conId = con_id
            qualified = self.ib.qualifyContracts(contract) or []
            if not qualified or getattr(qualified[0], 'conId', None) != con_id:
                result['warnings'].append('qualified_contract_identity_mismatch')
                return result
            contract = qualified[0]
            qualified_expiry = str(getattr(contract, 'lastTradeDateOrContractMonth', '') or '')
            qualified_expiry = normalize_ibkr_expiration(qualified_expiry).get('canonical') if qualified_expiry else None
            qualified_matches = (
                str(getattr(contract, 'symbol', '') or '').upper() == ticker
                and qualified_expiry == normalized_expiry['canonical']
                and float(getattr(contract, 'strike', float('nan'))) == strike
                and str(getattr(contract, 'right', '') or '').upper() == right
                and str(getattr(contract, 'currency', '') or '').upper() == currency
            )
            if not qualified_matches:
                result['warnings'].append('qualified_contract_terms_mismatch')
                return result
            if order_type == 'LIMIT':
                order = LimitOrder(side, quantity, price, tif='DAY')
            else:
                order = MarketOrder(side, quantity, tif='DAY')
            order.account = account_id
            order.whatIf = True
            self._last_ib_error_code = None
            self._last_ib_error_message = ''
            state = self.ib.whatIfOrder(contract, order)
            request_error_code = getattr(self, '_last_ib_error_code', None)
            request_error_message = getattr(self, '_last_ib_error_message', '')
            if request_error_code is not None:
                result['error_code'] = request_error_code
                result['error'] = 'IBKR rejected the read-only margin estimate.'
                result['warnings'].append(f'ibkr_error_{request_error_code}')
                if request_error_code == 201 and 'permission' in request_error_message.lower():
                    result['broker_rejection_reason'] = 'options_strategy_permission_denied'
                    result['warnings'].append('options_strategy_permission_denied')
            fields = {
                'init_margin_change': 'initMarginChange',
                'maint_margin_change': 'maintMarginChange',
                'equity_with_loan_change': 'equityWithLoanChange',
                'commission': 'commission',
                'max_commission': 'maxCommission',
                'min_commission': 'minCommission',
            }
            for output_name, attribute in fields.items():
                value = getattr(state, attribute, None)
                try:
                    value = float(value) if value not in (None, '') else None
                except (TypeError, ValueError):
                    value = None
                if value is not None and not math.isfinite(value):
                    value = None
                result['values'][output_name] = value
            result['contract'] = {
                'ticker': ticker, 'expiration': normalized_expiry['canonical'],
                'conId': con_id, 'right': right, 'action': side,
                'quantity': quantity, 'order_type': order_type.lower(),
                'limit_price': price if order_type == 'LIMIT' else None,
                'account_id': account_id, 'currency': currency,
            }
            result['status'] = 'available' if any(value is not None for value in result['values'].values()) else 'unavailable'
            if result['status'] != 'available':
                result['warnings'].append('what_if_margin_fields_missing')
        except Exception as exc:
            result['warnings'].append(f'what_if_margin_api_error:{type(exc).__name__}')
        return result

    def _get_option_quote_conditions_snapshot(
        self, contract: Contract, *, timeout: float = 2.0
    ) -> Dict[str, Any]:
        """Read one option quote through the authoritative snapshot path.

        IBKR does not expose OPRA quote-condition fields on every
        ``reqMktData`` ticker.  A snapshot is still the correct low-cost
        fallback for bid/ask and exchange provenance; the missing condition
        is returned explicitly instead of issuing an ``AllLast`` stream for
        every contract.  ``AllLast.specialConditions`` describes trades,
        so it must never certify bid/ask quote conditions.
        """
        result = {
            'quote_conditions': [], 'quote_condition_available': False,
            'quote_condition_source': 'not_available_from_reqMktData',
            'trade_conditions': [], 'trade_condition_source': 'unavailable',
            'exchange_provenance': [], 'read_only': True,
            'fallback_source': 'ibkr_reqMktData_snapshot',
            'fallback_applied': True,
            'fallback_reason': 'tick_by_tick_probe_disabled_for_option_snapshot',
            'request_mode': 'reqMktData_snapshot',
        }
        if not self.is_connected():
            result['quote_condition_source'] = 'ibkr_not_connected'
            result['fallback_applied'] = False
            return result

        ticker = None
        lease_acquired = False
        try:
            previous_error_code = getattr(self, '_last_ib_error_code', None)
            previous_error_message = getattr(self, '_last_ib_error_message', '')
            self._last_ib_error_code = None
            self._last_ib_error_message = ''
            self.ib.qualifyContracts(contract)
            generic_ticks = ''
            self._acquire_mkt_data_lease(contract, 'option_quote_cond_snapshot', 'quote_conditions', is_snapshot=True)
            lease_acquired = True
            try:
                ticker = self.ib.reqMktData(
                    contract=contract,
                    genericTickList=generic_ticks,
                    snapshot=True,
                    regulatorySnapshot=False,
                )
            except TypeError:
                # A few gateway wrappers expose only positional arguments.
                ticker = self.ib.reqMktData(contract, generic_ticks, True, False)

            started = time.time()
            while True:
                if ticker is None:
                    try:
                        ticker = self.ib.ticker(contract)
                    except Exception:
                        ticker = None
                if ticker is not None:
                    break
                if time.time() - started >= max(float(timeout), 0.0):
                    break
                self.ib.sleep(0.05)

            if ticker is not None:
                condition_values = []
                for attr in (
                    'quoteCondition', 'quote_condition',
                    'quoteConditions', 'quote_conditions',
                ):
                    value = getattr(ticker, attr, None)
                    if isinstance(value, (list, tuple, set)):
                        condition_values.extend(str(item) for item in value if item)
                    elif value:
                        condition_values.append(str(value))
                result['quote_conditions'] = list(dict.fromkeys(
                    value.strip() for value in condition_values if value.strip()
                ))
                # A last-trade condition is a different data item from a
                # bid/ask quote condition, even when both are on one ticker.
                trade_conditions = getattr(ticker, 'specialConditions', None)
                if trade_conditions:
                    if not isinstance(trade_conditions, (list, tuple, set)):
                        trade_conditions = [trade_conditions]
                    result['trade_conditions'] = list(dict.fromkeys(
                        str(value) for value in trade_conditions if value
                    ))
                    if result['trade_conditions']:
                        result['trade_condition_source'] = 'ibkr_snapshot_specialConditions'
                for attr in ('bidExchange', 'askExchange', 'lastExchange', 'exchange'):
                    value = getattr(ticker, attr, None)
                    if value:
                        result['exchange_provenance'].append(str(value))
                result['exchange_provenance'] = list(dict.fromkeys(result['exchange_provenance']))
                quote = {}
                liquidity_missing_fields = []
                for attr in ('bid', 'ask', 'last', 'markPrice', 'volume', 'openInterest'):
                    value = getattr(ticker, attr, None)
                    if attr in {'volume', 'openInterest'}:
                        value = self._optional_int(value)
                        if value is None:
                            liquidity_missing_fields.append(attr)
                    elif not self._is_valid_price(value):
                        value = None
                    else:
                        value = float(value)
                    if value is not None:
                        quote[attr] = value
                if quote:
                    result['snapshot_quote'] = quote
                if liquidity_missing_fields:
                    result['liquidity_missing_fields'] = liquidity_missing_fields

            result['quote_condition_available'] = bool(result['quote_conditions'])
            if result['quote_condition_available']:
                result['quote_condition_source'] = 'ibkr_reqMktData_snapshot'
            request_error_code = getattr(self, '_last_ib_error_code', None)
            request_error_message = getattr(self, '_last_ib_error_message', '')
            # 2104/2106/2107/2119/2158 are farm-status notifications, not
            # failures of this request.  They can arrive while a snapshot is
            # waiting for the option farm to reconnect and must not turn a
            # valid quote into an error record.
            farm_status_codes = {2104, 2106, 2107, 2119, 2158}
            if request_error_code is not None and request_error_code not in farm_status_codes:
                result['error_code'] = request_error_code
                result['error'] = request_error_message
                result['quote_condition_source'] = 'ibkr_reqMktData_snapshot_error'
            elif ticker is None:
                result['snapshot_quote_status'] = 'unavailable'
            else:
                result['snapshot_quote_status'] = 'available'
            if (request_error_code is None or request_error_code in farm_status_codes) and previous_error_code is not None:
                self._last_ib_error_code = previous_error_code
                self._last_ib_error_message = previous_error_message
        except Exception as exc:
            result['error'] = str(exc)
            result['quote_condition_source'] = 'ibkr_reqMktData_snapshot_error'
        finally:
            try:
                if lease_acquired:
                    self._release_mkt_data_lease(
                        contract, 'option_quote_cond_snapshot', 'quote_conditions', ticker=ticker, is_snapshot=True
                    )
            except Exception:
                pass
        return result

    def get_option_quote_conditions(self, contract: Contract, *, timeout: float = 2.0) -> Dict[str, Any]:
        """Read explicitly supplied quote metadata using one snapshot.

        Ordinary IBKR tickers may not expose OPRA quote conditions. AllLast
        contains trade conditions, not evidence that a bid/ask is firm.
        Missing quote metadata remains unavailable; no substitute trade
        stream is opened, including with adapters lacking ``reqMktData``.
        """
        result = {
            'quote_conditions': [], 'quote_condition_available': False,
            'quote_condition_source': 'not_available_from_adapter',
            'exchange_provenance': [], 'read_only': True,
            'request_mode': 'none',
        }
        if not self.is_connected():
            result['quote_condition_source'] = 'ibkr_not_connected'
            return result
        if callable(getattr(self.ib, 'reqMktData', None)):
            return self._get_option_quote_conditions_snapshot(contract, timeout=timeout)
        result['quote_condition_limitation'] = 'snapshot_api_unavailable'
        result['fallback_applied'] = False
        return result

    def get_option_chain_snapshot(self, ticker: str, expiration: str, 
                                 center_strike: float = None,
                                 include_all_strikes: bool = False) -> Optional[Dict[str, Any]]:
        """
        獲取期權鏈快照（結構 + 實時數據）- 統一 Schema
        
        高效獲取整個期權鏈的實時數據，返回統一的 OptionSnapshotSchema 格式。
        
        策略：
        1. 獲取所有合約
        2. 過濾（如果指定了 center_strike，只獲取附近的合約，例如 +/- 25%）
        3. 批量請求快照數據
        4. 收集結果並轉換為統一 schema
        
        參數:
            ticker: 股票代碼
            expiration: 到期日 (YYYY-MM-DD)
            center_strike: 中心行使價（通常是當前股價），用於過濾。如果為 None 則獲取全部（慎用）
            
        返回:
            dict: {
                'calls': List[OptionSnapshotSchema],
                'puts': List[OptionSnapshotSchema]
            }
        
        Ref: option-data-review.md Section III.4, data_policy.py OptionSnapshotSchema
        """
        if not self.is_connected() and not self.connect():
            return None
            
        import math
        from data_layer.data_policy import DataSource

        requested_market_data_contracts = []

        def cancel_requested_market_data():
            while requested_market_data_contracts:
                contract = requested_market_data_contracts.pop()
                try:
                    self._release_mkt_data_lease(
                        contract, 'option_chain_snapshot_stream', 'option_chain_snapshot'
                    )
                except Exception:
                    logger.debug(
                        "Unable to cancel option-chain market data",
                        exc_info=True,
                    )
            
        try:
            expiration_info = normalize_ibkr_expiration(expiration)
            expiration = expiration_info['canonical']
            logger.info(f"正在獲取 {ticker} {expiration} 期權鏈快照（統一 Schema）...")
            
            # 1. 獲取鏈結構
            self.refresh_market_data_type()
            
            # 格式化日期
            exp_formatted = expiration_info['ibkr']
            
            # 查找合約
            chain_structure = self.get_option_chain(
                ticker,
                expiration,
                stock_price=center_strike if center_strike else 0,
                include_all_strikes=include_all_strikes,
            )
            
            if not chain_structure:
                logger.warning("無法獲取期權鏈結構")
                return None
                
            calls = chain_structure.get('calls', [])
            puts = chain_structure.get('puts', [])
            
            all_contracts = []
            
            # 過濾邏輯 (如果提供了 center_strike)
            if center_strike:
                # Match DataFetcher's default ATM +/- 30% range instead of silently clipping at 25%.
                lower_bound = center_strike * 0.70
                upper_bound = center_strike * 1.30
                
                valid_calls = [c for c in calls if lower_bound <= c['strike'] <= upper_bound]
                valid_puts = [c for c in puts if lower_bound <= c['strike'] <= upper_bound]
                
                logger.info(f"過濾合約: Calls {len(calls)}->{len(valid_calls)}, Puts {len(puts)}->{len(valid_puts)}")
                
                # 轉換為 Contract 對象
                for c in valid_calls:
                    contract = Option(ticker, exp_formatted, c['strike'], 'C', 'SMART')
                    contract.conId = c.get('conId', 0)
                    contract.localSymbol = c.get('localSymbol') or c.get('local_symbol')
                    contract.tradingClass = c.get('tradingClass') or c.get('trading_class')
                    contract.currency = c.get('currency') or 'USD'
                    contract.multiplier = str(c.get('multiplier') or '')
                    all_contracts.append(contract)
                    
                for p in valid_puts:
                    contract = Option(ticker, exp_formatted, p['strike'], 'P', 'SMART')
                    contract.conId = p.get('conId', 0)
                    contract.localSymbol = p.get('localSymbol') or p.get('local_symbol')
                    contract.tradingClass = p.get('tradingClass') or p.get('trading_class')
                    contract.currency = p.get('currency') or 'USD'
                    contract.multiplier = str(p.get('multiplier') or '')
                    all_contracts.append(contract)
            else:
                # 全部獲取 (注意流量控制)
                if include_all_strikes:
                    logger.info("include_all_strikes=True，將獲取完整期權鏈")
                else:
                    logger.warning("未指定 center_strike 且 include_all_strikes=False，將依預設區間獲取期權鏈")
                for c in calls:
                    contract = Option(ticker, exp_formatted, c['strike'], 'C', 'SMART')
                    contract.conId = c.get('conId', 0)
                    contract.localSymbol = c.get('localSymbol') or c.get('local_symbol')
                    contract.tradingClass = c.get('tradingClass') or c.get('trading_class')
                    contract.currency = c.get('currency') or 'USD'
                    contract.multiplier = str(c.get('multiplier') or '')
                    all_contracts.append(contract)
                for p in puts:
                    contract = Option(ticker, exp_formatted, p['strike'], 'P', 'SMART')
                    contract.conId = p.get('conId', 0)
                    contract.localSymbol = p.get('localSymbol') or p.get('local_symbol')
                    contract.tradingClass = p.get('tradingClass') or p.get('trading_class')
                    contract.currency = p.get('currency') or 'USD'
                    contract.multiplier = str(p.get('multiplier') or '')
                    all_contracts.append(contract)

            if not all_contracts:
                return {'calls': [], 'puts': []}

            batch_size = self.effective_option_snapshot_batch_size()
            _sub_mgr = getattr(self, 'subscription_manager', None)
            if _sub_mgr is not None:
                available_slots = max(1, int(_sub_mgr.max_concurrent) - int(_sub_mgr.active_count()))
                batch_size = min(batch_size, available_slots)
            if len(all_contracts) > batch_size:
                logger.info(
                    "Fetching %s option contracts in batches of at most %s",
                    len(all_contracts),
                    batch_size,
                )
                snapshots = []
                aggregate_stats: Dict[str, int] = {}
                failed_batch_count = 0
                failed_contract_count = 0
                wait_seconds = 0.0
                batches = list(self._iter_option_snapshot_batches(
                    all_contracts, batch_size
                ))
                for batch_index, contracts_batch in enumerate(batches, start=1):
                    try:
                        batch_result = self._snapshot_option_contract_batch(
                            contracts_batch,
                            ticker=ticker,
                            expiration=expiration,
                        )
                    except Exception as exc:
                        failed_batch_count += 1
                        failed_contract_count += len(contracts_batch)
                        logger.warning(
                            "Option quote batch %s/%s failed: %s",
                            batch_index,
                            len(batches),
                            exc,
                        )
                        continue
                    snapshots.extend(batch_result.get('snapshots') or [])
                    wait_seconds += float(batch_result.get('wait_seconds') or 0.0)
                    for key, value in (batch_result.get('wait_stats') or {}).items():
                        if isinstance(value, (int, float)):
                            aggregate_stats[key] = aggregate_stats.get(key, 0) + int(value)

                total_contracts = len(all_contracts)
                if failed_contract_count:
                    aggregate_stats['quote_liquidity_pending'] = (
                        aggregate_stats.get('quote_liquidity_pending', 0)
                        + failed_contract_count
                    )
                option_chain_quality = {
                    'source': DataSource.IBKR_SNAPSHOT,
                    'market_data_type': self._current_market_data_type,
                    **aggregate_stats,
                    'total_contracts': total_contracts,
                    'requested_contract_count': total_contracts,
                    'snapshot_contract_count': len(snapshots),
                    'failed_contract_count': failed_contract_count,
                    'failed_batch_count': failed_batch_count,
                    'batch_size': batch_size,
                    'batch_count': len(batches),
                    'quote_coverage_pct': round(
                        aggregate_stats.get('quote_data_count', 0) / max(total_contracts, 1) * 100.0,
                        2,
                    ),
                    'mark_only_count_definition': (
                        'Positive mark price with no positive bid-and-ask pair; '
                        'a one-sided bid or ask may still be present.'
                    ),
                    'model_greeks_rate_pct': round(
                        aggregate_stats.get('model_greeks_count', 0) / max(total_contracts, 1) * 100.0,
                        2,
                    ),
                    'model_iv_rate_pct': round(
                        aggregate_stats.get('model_iv_count', 0) / max(total_contracts, 1) * 100.0,
                        2,
                    ),
                    'wait_seconds': round(wait_seconds, 2),
                }
                call_data = [item for item in snapshots if item.get('option_type') == 'call']
                put_data = [item for item in snapshots if item.get('option_type') == 'put']
                logger.info(
                    "Batched option snapshot complete: calls=%s puts=%s quote coverage=%.1f%%",
                    len(call_data),
                    len(put_data),
                    option_chain_quality['quote_coverage_pct'],
                )
                return {
                    'calls': call_data,
                    'puts': put_data,
                    'option_chain_quality': option_chain_quality,
                    'ibkr_market_data_quality': option_chain_quality,
                    'market_data_type': self._current_market_data_type,
                    'data_source': DataSource.IBKR_SNAPSHOT,
                    'strike_scope': chain_structure.get('strike_scope', 'unknown'),
                    'contract_coverage': chain_structure.get('contract_coverage', {}),
                }

            # 2. 批量請求數據
            logger.info(f"請求 {len(all_contracts)} 個合約的快照數據...")
            
            # 使用流式訂閱 + 短暫等待 + 取消訂閱 (Streaming Burst)
            for contract in all_contracts:
                self._acquire_mkt_data_lease(
                    contract, 'option_chain_snapshot_stream', 'option_chain_snapshot'
                )
                requested_market_data_contracts.append(contract)
                self.ib.reqMktData(contract, self._generic_tick_list, False, False) 
            
            # 3. 等待數據填充（最多 8 秒）
            start_time = time.time()
            quote_liquidity_ready_at = None
            delayed_retry_done = False
            wait_stats = self._option_snapshot_wait_stats(all_contracts)
            while time.time() - start_time < 12:
                self.ib.sleep(0.2)
                if self._live_market_data_conflict_detected and not delayed_retry_done:
                    switched = self._switch_to_delayed_market_data_for_live_conflict()
                    if switched or self._current_market_data_type in (MARKET_DATA_TYPE_DELAYED, MARKET_DATA_TYPE_DELAYED_FROZEN):
                        cancel_requested_market_data()
                        for contract in all_contracts:
                            self._acquire_mkt_data_lease(
                                contract, 'option_chain_snapshot_stream', 'option_chain_snapshot'
                            )
                            requested_market_data_contracts.append(contract)
                            self.ib.reqMktData(contract, self._generic_tick_list, False, False)
                        start_time = time.time()
                        quote_liquidity_ready_at = None
                    delayed_retry_done = True
                    continue
                pending = 0
                for c in all_contracts:
                    t = self.ib.ticker(c)
                    has_quote_data = (
                        self._is_valid_price(getattr(t, 'last', None)) or
                        self._is_valid_price(getattr(t, 'bid', None)) or
                        self._is_valid_price(getattr(t, 'ask', None)) or
                        self._is_valid_price(getattr(t, 'markPrice', None)) or
                        bool(
                            getattr(t, 'modelGreeks', None)
                            and self._is_valid_price(getattr(t.modelGreeks, 'impliedVol', None))
                        )
                    )
                    side_oi = (
                        getattr(t, 'callOpenInterest', None)
                        if c.right == 'C'
                        else getattr(t, 'putOpenInterest', None)
                    )
                    has_volume_tick = self._tick_available(getattr(t, 'volume', None))
                    has_oi_tick = (
                        self._tick_available(side_oi) or
                        self._tick_available(getattr(t, 'openInterest', None))
                    )
                    has_liquidity_tick = has_volume_tick and has_oi_tick
                    if not (has_quote_data and has_liquidity_tick):
                        pending += 1
                
                wait_stats = self._option_snapshot_wait_stats(all_contracts)
                total_wait_contracts = max(wait_stats.get('total_contracts', len(all_contracts)), 1)
                model_greeks_rate = wait_stats.get('model_greeks_count', 0) / total_wait_contracts
                model_iv_rate = wait_stats.get('model_iv_count', 0) / total_wait_contracts
                if pending == 0 and quote_liquidity_ready_at is None:
                    quote_liquidity_ready_at = time.time()
                if model_greeks_rate >= 0.80 and model_iv_rate >= 0.80:
                    break
                if quote_liquidity_ready_at is not None and time.time() - quote_liquidity_ready_at >= 3.0:
                    break
                if time.time() - start_time >= 8.0 and pending == 0 and model_greeks_rate > 0:
                    break

            venue_maps = self._smart_component_maps_for_tickers(self.ib.ticker(c) for c in all_contracts)
                    
            # 4. 收集結果並轉換為統一 schema
            total_wait_contracts = max(wait_stats.get('total_contracts', len(all_contracts)), 1)
            option_chain_quality = {
                'source': DataSource.IBKR_SNAPSHOT,
                'market_data_type': self._current_market_data_type,
                'model_greeks_count': wait_stats.get('model_greeks_count', 0),
                'model_greeks_rate_pct': round(wait_stats.get('model_greeks_count', 0) / total_wait_contracts * 100.0, 2),
                'model_iv_count': wait_stats.get('model_iv_count', 0),
                'model_iv_rate_pct': round(wait_stats.get('model_iv_count', 0) / total_wait_contracts * 100.0, 2),
                'two_sided_quote_count': wait_stats.get('two_sided_quote_count', 0),
                'wide_spread_count': wait_stats.get('wide_spread_count', 0),
                'mark_only_count': wait_stats.get('mark_only_count', 0),
                'mark_without_two_sided_quote_count': wait_stats.get('mark_without_two_sided_quote_count', 0),
                'mark_only_count_definition': (
                    'Positive mark price with no positive bid-and-ask pair; '
                    'a one-sided bid or ask may still be present.'
                ),
                'quote_data_count': wait_stats.get('quote_data_count', 0),
                 'liquidity_tick_count': wait_stats.get('liquidity_tick_count', 0),
                 'open_interest_source_count': wait_stats.get('open_interest_source_count', 0),
                 'open_interest_as_of_count': wait_stats.get('open_interest_as_of_count', 0),
                 'open_interest_as_of_unavailable_count': wait_stats.get('open_interest_as_of_unavailable_count', 0),
                 'quote_condition_available_count': wait_stats.get('quote_condition_available_count', 0),
                 'quote_condition_unavailable_count': wait_stats.get('quote_condition_unavailable_count', 0),
                 'exchange_provenance_count': wait_stats.get('exchange_provenance_count', 0),
                 'wait_seconds': round(time.time() - start_time, 2),
            }
            logger.info(
                "Option snapshot model data coverage: Greeks %.1f%%, IV %.1f%% after %.1fs",
                option_chain_quality['model_greeks_rate_pct'],
                option_chain_quality['model_iv_rate_pct'],
                option_chain_quality['wait_seconds'],
            )

            call_data = []
            put_data = []
            
            for contract in all_contracts:
                # 轉換為統一 schema
                option_snapshot = self._convert_ticker_to_option_snapshot(
                    contract, ticker, expiration, venue_maps=venue_maps
                )
                
                if option_snapshot:
                    if contract.right == 'C':
                        call_data.append(option_snapshot)
                    else:
                        put_data.append(option_snapshot)

            # Keep the non-batched and batched snapshot quality schemas
            # equivalent.  Without these fields a small expiry silently
            # appeared to have unknown quote coverage in cross-expiry
            # reports even though its individual quote counters were present.
            snapshot_contract_count = len(call_data) + len(put_data)
            requested_contract_count = len(all_contracts)
            option_chain_quality.update({
                'total_contracts': requested_contract_count,
                'requested_contract_count': requested_contract_count,
                'snapshot_contract_count': snapshot_contract_count,
                'failed_contract_count': 0,
                'failed_batch_count': 0,
                'batch_size': requested_contract_count,
                'batch_count': 1,
                'quote_coverage_pct': round(
                    option_chain_quality.get('quote_data_count', 0)
                    / max(requested_contract_count, 1) * 100.0,
                    2,
                ),
                'quote_liquidity_pending': max(
                    requested_contract_count
                    - option_chain_quality.get('liquidity_tick_count', 0),
                    0,
                ),
            })
            
            logger.info(f"快照獲取完成。Calls: {len(call_data)}, Puts: {len(put_data)}")
            
            return {
                'calls': call_data,
                'puts': put_data,
                'option_chain_quality': option_chain_quality,
                'ibkr_market_data_quality': option_chain_quality,
                'market_data_type': self._current_market_data_type,
                'data_source': DataSource.IBKR_SNAPSHOT,
                'strike_scope': chain_structure.get('strike_scope', 'unknown'),
                'contract_coverage': chain_structure.get('contract_coverage', {}),
            }
        except Exception as e:
            logger.error(f"獲取期權鏈快照失敗: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return None
        finally:
            cancel_requested_market_data()
    
    def _convert_ticker_to_option_snapshot(
        self, 
        contract: Contract, 
        ticker: str, 
        expiration: str,
        *,
        venue_maps: Dict[str, Dict[str, Any]] | None = None,
    ) -> Optional[Dict[str, Any]]:
        """
        將 IBKR Ticker 數據轉換為統一的 OptionSnapshotSchema
        
        這是統一 schema 的核心轉換函式，確保所有 IBKR 期權數據都使用相同格式。
        
        參數:
            contract: IBKR 合約對象
            ticker: 股票代碼
            expiration: 到期日 (YYYY-MM-DD)
        
        返回:
            Dict: OptionSnapshotSchema 格式的數據
        
        Ref: data_policy.py OptionSnapshotSchema
        """
        import math
        from data_layer.data_policy import DataSource, VOLATILITY_UNIT_STANDARD
        
        t = self.ib.ticker(contract)
        
        if not t:
            return None
        
        # 安全轉換函式
        def safe_int(val, default=0):
            if val is None:
                return default
            try:
                if math.isnan(val):
                    return default
                return int(val)
            except (TypeError, ValueError):
                return default
        
        def safe_float(val, default=0.0):
            if val is None:
                return default
            try:
                if math.isnan(val):
                    return default
                return float(val)
            except (TypeError, ValueError):
                return default

        def optional_float(val):
            if val is None:
                return None
            try:
                fval = float(val)
            except (TypeError, ValueError):
                return None
            if not math.isfinite(fval) or abs(fval) >= 1e100:
                return None
            return fval

        def optional_int(val):
            return self._optional_int(val)
        
        # 獲取 Open Interest
        oi = None
        call_oi = getattr(t, 'callOpenInterest', None)
        put_oi = getattr(t, 'putOpenInterest', None) 
        generic_oi = getattr(t, 'openInterest', None)
        
        def first_available_int_source(*value_sources):
            for value, source in value_sources:
                normalized = optional_int(value)
                if normalized is not None:
                    return normalized, source
            return None, None

        if contract.right == 'C':
            oi, open_interest_source = first_available_int_source(
                (call_oi, 'ibkr_ticker_callOpenInterest'),
                (generic_oi, 'ibkr_ticker_openInterest'),
            )
        else:
            oi, open_interest_source = first_available_int_source(
                (put_oi, 'ibkr_ticker_putOpenInterest'),
                (generic_oi, 'ibkr_ticker_openInterest'),
            )
        
        # IV 標準化（統一為百分比格式 0-100）
        raw_iv = (
            t.modelGreeks.impliedVol
            if t.modelGreeks and t.modelGreeks.impliedVol is not None
            else None
        )
        normalized_iv = None
        normalized_iv_decimal = None
        
        if raw_iv is not None:
            normalized_iv = normalize_ibkr_model_iv_to_percent(raw_iv)
            normalized_iv_decimal = float(raw_iv) if normalized_iv is not None else None
        
        # 構建統一 schema
        warnings = []
        if self._current_market_data_type in (MARKET_DATA_TYPE_DELAYED, MARKET_DATA_TYPE_DELAYED_FROZEN):
            warnings.append('IBKR market data is delayed')
        if self._current_market_data_type in (MARKET_DATA_TYPE_FROZEN, MARKET_DATA_TYPE_DELAYED_FROZEN):
            warnings.append('IBKR market data is frozen')
        outside_rth = not self.is_rth()
        if outside_rth:
            warnings.append('Option snapshot was collected outside regular trading hours')

        raw_quote_values = {
            'bid': getattr(t, 'bid', None),
            'ask': getattr(t, 'ask', None),
            'lastPrice': getattr(t, 'last', None),
            'markPrice': getattr(t, 'markPrice', None),
        }
        invalid_quote_fields = [
            field for field, value in raw_quote_values.items()
            if value is not None and not self._is_valid_price(value)
        ]
        volume = optional_int(getattr(t, 'volume', None))
        open_interest = optional_int(oi)
        bid = optional_float(t.bid if self._is_valid_price(t.bid) else None)
        ask = optional_float(t.ask if self._is_valid_price(t.ask) else None)
        bid_size = optional_int(getattr(t, 'bidSize', None))
        ask_size = optional_int(getattr(t, 'askSize', None))
        last_price = optional_float(t.last if self._is_valid_price(t.last) else None)
        raw_mark = getattr(t, 'markPrice', None)
        mark_price = optional_float(raw_mark if self._is_valid_price(raw_mark) else None)
        delta = optional_float(t.modelGreeks.delta if t.modelGreeks else None)
        gamma = optional_float(t.modelGreeks.gamma if t.modelGreeks else None)
        theta = optional_float(t.modelGreeks.theta if t.modelGreeks else None)
        vega = optional_float(t.modelGreeks.vega if t.modelGreeks else None)
        raw_greeks_missing_fields = [
            field_name
            for field_name, value in (
                ('delta', delta),
                ('gamma', gamma),
                ('theta', theta),
                ('vega', vega),
            )
            if value is None
        ]
        has_complete_model_greeks = not raw_greeks_missing_fields
        greeks_source = DataSource.IBKR_SNAPSHOT if has_complete_model_greeks else None
        quote_missing_fields = [
            field_name
            for field_name, value in (
                ('bid', bid),
                ('ask', ask),
                ('lastPrice', last_price),
                ('markPrice', mark_price),
            )
            if value is None
        ]
        liquidity_missing_fields = []
        if volume is None:
            liquidity_missing_fields.append('volume')
            warnings.append('IBKR option volume tick was not dispatched')
        if open_interest is None:
            liquidity_missing_fields.append('openInterest')
            warnings.append('IBKR option open-interest tick was not dispatched')

        exchange_fields = self._exchange_provenance_fields(t, venue_maps, outside_rth=outside_rth)
        bid_exchange = exchange_fields.get('bid_exchange')
        ask_exchange = exchange_fields.get('ask_exchange')
        last_exchange = exchange_fields.get('last_exchange')
        contract_exchange = str(getattr(contract, 'exchange', '') or '') or None
        contract_primary_exchange = str(getattr(contract, 'primaryExchange', '') or '') or None
        # ib_insync Ticker does not expose OPRA quote-condition attributes for
        # reqMktData snapshots. Preserve an explicit availability state instead
        # of treating the absent field as a valid condition.
        quote_condition = getattr(t, 'quoteCondition', None) or getattr(t, 'quote_condition', None)
        quote_condition_source = 'ibkr_ticker' if quote_condition is not None else 'not_available_from_reqMktData'
        quote_observed_at = _ibkr_observation_timestamp(getattr(t, 'time', None))
        observation_captured_at = datetime.now(timezone.utc).isoformat(timespec='seconds')
        open_interest_observed_at = datetime.now(timezone.utc).isoformat(timespec='seconds')
        underlying_price = optional_float(
            getattr(t.modelGreeks, 'undPrice', None) if t.modelGreeks else None
        )
        underlying_price_captured_at = datetime.now(timezone.utc).isoformat(timespec='seconds')
        contract_con_id = getattr(contract, 'conId', None)
        contract_local_symbol = getattr(contract, 'localSymbol', None) or None
        contract_trading_class = getattr(contract, 'tradingClass', None) or None
        contract_currency = getattr(contract, 'currency', None) or 'USD'
        contract_multiplier, multiplier_status = resolve_contract_multiplier(
            getattr(contract, 'multiplier', None)
        )
        deliverable = (
            getattr(contract, 'underlyingSharesPerContract', None)
            or getattr(contract, 'underlying_shares_per_contract', None)
            or getattr(contract, 'deliverableShares', None)
            or getattr(contract, 'deliverable_shares', None)
        )
        deliverable_value, deliverable_status = resolve_contract_multiplier(deliverable)
        option_snapshot = {
            # 合約識別
            'ticker': ticker,
            'strike': float(contract.strike),
            'expiration': expiration,
            'option_type': 'call' if contract.right == 'C' else 'put',  # Convert 'C'/'P' to 'call'/'put'
            'right': str(getattr(contract, 'right', '') or '').upper() or None,
            'conId': contract_con_id,
            'con_id': contract_con_id,
            'localSymbol': contract_local_symbol,
            'local_symbol': contract_local_symbol,
            'tradingClass': contract_trading_class,
            'trading_class': contract_trading_class,
            'currency': str(contract_currency).upper(),
            'multiplier': contract_multiplier,
            'multiplier_status': multiplier_status,
            'underlying_shares_per_contract': (
                deliverable_value if deliverable_status == 'valid' else None
            ),
            'underlying_shares_per_contract_status': deliverable_status,
            'underlying_shares_per_contract_source': (
                'ibkr_contract_explicit' if deliverable_status == 'valid' else None
            ),
            'contract_identity': {
                'conId': contract_con_id,
                'localSymbol': contract_local_symbol,
                'tradingClass': contract_trading_class,
                'currency': str(contract_currency).upper(),
                'multiplier': contract_multiplier,
                'multiplier_status': multiplier_status,
                'underlying_shares_per_contract': (
                    deliverable_value if deliverable_status == 'valid' else None
                ),
                'underlying_shares_per_contract_status': deliverable_status,
                'ticker': ticker,
                'expiration': expiration,
                'strike': float(contract.strike),
                'right': str(getattr(contract, 'right', '') or '').upper() or None,
            },
            
            # 價格數據 (使用 snake_case)
            'bid': bid,
            'ask': ask,
            'bid_size': bid_size,
            'ask_size': ask_size,
            'last_price': last_price,
            'lastPrice': last_price,
            'mark_price': mark_price,
            'markPrice': mark_price,
            
            # 成交量與持倉 (使用 snake_case)
            'volume': volume,
            'open_interest': open_interest,
            'openInterest': open_interest,
            'open_interest_source': open_interest_source,
            'open_interest_as_of': None,
            'open_interest_as_of_status': 'unavailable',
            'open_interest_observed_at': open_interest_observed_at,
            # Keep model underlying price distinct from a stock quote snapshot.
            'underlying_price': underlying_price,
            'underlying_price_source': 'ibkr_option_model_greeks' if underlying_price is not None else None,
            'underlying_price_captured_at': underlying_price_captured_at if underlying_price is not None else None,
            'underlying_price_timestamp_status': 'local_capture_time_only' if underlying_price is not None else 'unavailable',
            'stock_quote_context': self.read_stock_quote_monitor(ticker),
            
            # Greeks
            'delta': delta,
            'gamma': gamma,
            'theta': theta,
            'vega': vega,
            'theta_unit': 'USD per provider day (basis unverified)',
            'vega_unit': 'USD per volatility point',
            'theta_day_count_basis': 'unverified',
            'theta_day_count_basis_verified': False,
            'vega_basis': '1 volatility point',
            'rho': optional_float(getattr(t.modelGreeks, 'rho', None) if t.modelGreeks else None),
            'pv_dividend': optional_float(getattr(t.modelGreeks, 'pvDividend', None) if t.modelGreeks else None),
            'pvDividend': optional_float(getattr(t.modelGreeks, 'pvDividend', None) if t.modelGreeks else None),
            
            # 波動率（統一為百分比格式 0-100，使用 snake_case）
            'implied_volatility': normalized_iv,
            'impliedVolatility': normalized_iv,
            'implied_volatility_percent': normalized_iv,
            'implied_volatility_decimal': normalized_iv_decimal,
            
            # Metadata
            'greeks_source': greeks_source.value if hasattr(greeks_source, 'value') else greeks_source,
            'greeks_source_raw': DataSource.IBKR_SNAPSHOT.value if t.modelGreeks else None,
            'greeks_source_effective': greeks_source.value if hasattr(greeks_source, 'value') else greeks_source,
            'raw_greeks_missing_fields': raw_greeks_missing_fields,
            'greeks_missing_fields': raw_greeks_missing_fields,
            'greeks_were_calculated': False,
            'iv_source': DataSource.IBKR_SNAPSHOT.value if normalized_iv is not None else None,
            'data_source': DataSource.IBKR_SNAPSHOT.value,
            'data_quality': self._assess_option_data_quality(t, contract),
            'market_data_type': getattr(t, 'marketDataType', None) or self._current_market_data_type,
            'source_timestamp': None,
            'source_timestamp_status': 'unavailable_from_ticker',
            'quote_observed_at': quote_observed_at,
            'observed_at': observation_captured_at,
            'quote_timestamp_status': (
                'ibkr_tick_observation_only' if quote_observed_at else 'timestamp_unavailable'
            ),
            'outside_rth': outside_rth,
            'quote_missing_fields': quote_missing_fields,
            # IBKR may expose NaN/negative quote sentinels.  They are normalized
            # to null above, so retain the raw invalid-field provenance for
            # deterministic replay and acceptance audits.
            'invalid_quote_fields': invalid_quote_fields,
            'liquidity_missing_fields': liquidity_missing_fields,
            'volume_missing': volume is None,
            'open_interest_missing': open_interest is None,
            'warnings': warnings,
            'exchange': bid_exchange or ask_exchange or last_exchange,
            **exchange_fields,
            'contract_exchange': contract_exchange,
            'contract_primary_exchange': contract_primary_exchange,
            'quote_condition': quote_condition,
            'quote_condition_source': quote_condition_source,
            'quote_condition_available': quote_condition is not None,
        }
        
        return option_snapshot
    
    def _assess_option_data_quality(self, ticker_data, contract) -> str:
        """
        評估期權數據質量
        
        返回:
            str: 'complete', 'partial', 'minimal'
        """
        required_fields = ['bid', 'ask', 'impliedVolatility']
        optional_fields = ['delta', 'gamma', 'theta', 'vega', 'volume', 'openInterest']
        
        has_bid = bool(getattr(ticker_data, 'bid', None) is not None and self._is_valid_price(ticker_data.bid))
        has_ask = bool(getattr(ticker_data, 'ask', None) is not None and self._is_valid_price(ticker_data.ask))
        raw_assess_iv = (
            self._finite_ibkr_number(getattr(ticker_data.modelGreeks, 'impliedVol', None))
            if getattr(ticker_data, 'modelGreeks', None) is not None else None
        )
        has_iv = bool(raw_assess_iv is not None and raw_assess_iv > 0)

        required_count = sum([has_bid, has_ask, has_iv])
        
        if required_count == 3:
            # 檢查 optional fields (P0-25: reject NaN/Inf/DBL_MAX Greeks via _finite_ibkr_number)
            mg = getattr(ticker_data, 'modelGreeks', None)
            has_greeks = bool(
                mg is not None
                and all(
                    self._finite_ibkr_number(getattr(mg, g_attr, None)) is not None
                    for g_attr in ('delta', 'gamma', 'theta', 'vega')
                )
            )
            has_volume = self._optional_int(getattr(ticker_data, 'volume', None)) is not None
            has_open_interest = self._get_option_open_interest_from_ticker(
                ticker_data,
                getattr(contract, 'right', ''),
            ) is not None
            
            if has_greeks and has_volume and has_open_interest:
                return 'complete'
            else:
                return 'partial'
        elif required_count >= 2:
            return 'partial'
        else:
            return 'minimal'

    def get_stock_full_data(self, ticker: str) -> Optional[Dict[str, Any]]:
        """
        獲取股票 IBKR 獨有的 advanced 欄位
        
        以 IBKR advanced tick 為主，但也會補回實際已到達的基礎價量欄位，
        供舊調用端兼容使用（例如 price / last_price / previous_close / volume）。
        
        Tick 104 (Historical Volatility 30-day) → 直接使用，替代 Yahoo Finance 重算
        Tick 456 (IB Dividends / Dividend Yield) → 直接使用，傳入 module16 Greeks
        Tick 232 (Mark Price) → IBKR 計算的理論中間價，比 (bid+ask)/2 更準
        Tick 106 (Implied Volatility 30-day) → IBKR 計算的 30 天隱含波動率
        
        返回:
            dict: {
                'price': float,               # 相容鍵，優先 last，再退回 mark/close
                'last_price': float,
                'previous_close': float,
                'bid': float,
                'ask': float,
                'volume': int,
                'mark_price': float,          # Tick 232 (IBKR 理論中間價)
                'historical_volatility_30d': float, # Tick 104 (IBKR HV-30)
                'implied_volatility_30d': float, # Tick 106 (IBKR IV-30)
                'dividend_yield': float,       # Tick 456 (IBKR Dividend Yield)
                'annual_dividend': float,      # Tick 456 (年度股息)
                'hv_source': 'ibkr_tick104',   # 數據來源標識
                'div_source': 'ibkr_tick456',
            }
        """
        if not self.is_connected():
            if not self.connect():
                return None

        stock_contract = None
        stock_ticker = None
        market_data_requested = False
        try:
            logger.info(f"Fix 11: 獲取 {ticker} 完整股票數據 (含 Tick 104/456)...")
            self.refresh_market_data_type()

            stock = Stock(ticker, 'SMART', 'USD')
            stock_contract = stock
            self.ib.qualifyContracts(stock)

            # 使用包含 Tick 104/456 的完整 tick list（含 STOCK_ONLY 的新聞 Tick 292）
            stock_tick_list = self._stock_tick_list  # 包含 104, 106, 232, 456

            self._acquire_mkt_data_lease(stock, 'stock_full_stream', 'stock_full_data')
            market_data_requested = True
            stock_ticker = self.ib.reqMktData(stock, stock_tick_list, False, False)

            # 等待數據（最多 8 秒，確保 Tick 104/456 到達）
            ticker_data = None
            for i in range(8):
                self.ib.sleep(1)
                ticker_data = self.ib.ticker(stock)
                if ticker_data:
                    # 等到至少有 price 和 hv
                    has_price = (
                        self._is_valid_price(getattr(ticker_data, 'last', None)) or
                        self._is_valid_price(getattr(ticker_data, 'close', None))
                    )
                    if has_price and i >= 2:
                        break

            if not ticker_data:
                logger.warning(f"! {ticker}: 無法獲取股票數據")
                return None

            result = {
                'ticker': ticker,
                'data_source': 'ibkr_tick',
                'source_timestamp': None,
                'source_timestamp_status': 'unavailable_from_ticker',
                'observed_at': _ibkr_observation_timestamp(getattr(ticker_data, 'time', None)),
                'market_data_type': getattr(ticker_data, 'marketDataType', None) or self._current_market_data_type,
                'outside_rth': not self.is_rth(),
                'hv_source': 'ibkr_tick104',   # Fix 11: 數據來源標識
                'div_source': 'ibkr_tick456',
            }

            import math

            last_price = getattr(ticker_data, 'last', None)
            close_price = getattr(ticker_data, 'close', None)
            bid_price = getattr(ticker_data, 'bid', None)
            ask_price = getattr(ticker_data, 'ask', None)
            volume = getattr(ticker_data, 'volume', None)

            def _valid_float(value: Any) -> Optional[float]:
                return self._finite_ibkr_number(value)

            def _valid_int(value: Any) -> Optional[int]:
                return self._optional_int(value)

            if self._is_valid_price(last_price):
                result['last_price'] = float(last_price)

            if self._is_valid_price(close_price):
                result['previous_close'] = float(close_price)
                result['close_price'] = float(close_price)

            if self._is_valid_price(bid_price):
                result['bid'] = float(bid_price)

            if self._is_valid_price(ask_price):
                result['ask'] = float(ask_price)

            volume_value = self._optional_int(volume)
            if volume_value is not None:
                result['volume'] = volume_value

            trade_count = _valid_int(getattr(ticker_data, 'tradeCount', None))
            if trade_count is not None:
                result['trade_count'] = trade_count

            trade_rate = _valid_float(getattr(ticker_data, 'tradeRate', None))
            if trade_rate is not None:
                result['trade_rate'] = trade_rate

            volume_rate = _valid_float(getattr(ticker_data, 'volumeRate', None))
            if volume_rate is not None:
                result['volume_rate'] = volume_rate

            average_option_volume = _valid_int(getattr(ticker_data, 'avOptionVolume', None))
            if average_option_volume is not None:
                result['average_option_volume'] = average_option_volume

            shortable = _valid_float(getattr(ticker_data, 'shortable', None))
            if shortable is not None:
                result['shortable'] = shortable

            shortable_shares = _valid_int(getattr(ticker_data, 'shortableShares', None))
            if shortable_shares is not None:
                result['shortable_shares'] = shortable_shares

            real_time_trade_volume = _valid_int(getattr(ticker_data, 'rtTradeVolume', None))
            if real_time_trade_volume is not None:
                result['real_time_trade_volume'] = real_time_trade_volume

            vwap = _valid_float(getattr(ticker_data, 'vwap', None))
            if vwap is not None and vwap > 0:
                result['vwap'] = vwap

            for exchange_attr, result_key in (
                ('bidExchange', 'bid_exchange'),
                ('askExchange', 'ask_exchange'),
                ('lastExchange', 'last_exchange'),
            ):
                exchange_value = str(getattr(ticker_data, exchange_attr, '') or '').strip()
                if exchange_value:
                    result[result_key] = exchange_value

            # ── Tick 232: Mark Price（比 mid 更準） ─────────
            # IBKR 的 markPrice 是理論計算的中間價，而非簡單 (bid+ask)/2
            mark_price = getattr(ticker_data, 'markPrice', None)
            if self._is_valid_price(mark_price):
                mp = float(mark_price)
                result['mark_price'] = mp
                logger.info(f"  Tick 232 Mark Price: ${mp:.4f}")

            # ── Tick 104: Historical Volatility 30d ─────────
            # Fix 11: 直接從 IBKR 獲取 HV，替代 Yahoo Finance 重算
            # Fix OPRA Review 1.3 & 1.4: 保持 percentage 格式，修正欄位名
            hv = getattr(ticker_data, 'histVolatility', None)
            if hv is None:
                # ib_insync 可能用不同屬性名
                hv = getattr(ticker_data, 'historicalVolatility', None)
            if hv is not None:
                try:
                    hv_val = normalize_ibkr_model_iv_to_percent(hv)
                    if hv_val is not None and hv_val > 0:
                        result['historical_volatility_30d'] = hv_val
                        result['historical_volatility'] = hv_val
                        logger.info(f"  Tick 104 HV-30: {hv_val:.2f}%  ← 直接使用 IBKR 數據")
                except (TypeError, ValueError):
                    pass

            # ── Tick 106: Implied Volatility 30d ────────────
            # Fix OPRA Review 1.3: 保持 percentage 格式
            rt_hv = normalize_ibkr_model_iv_to_percent(getattr(ticker_data, 'rtHistVolatility', None))
            if rt_hv is not None and rt_hv > 0:
                result['real_time_historical_volatility'] = rt_hv

            iv_30 = getattr(ticker_data, 'impliedVolatility', None)
            if iv_30 is not None:
                try:
                    iv_val = normalize_ibkr_model_iv_to_percent(iv_30)
                    if iv_val is not None and iv_val > 0:
                        result['implied_volatility_30d'] = iv_val
                        result['implied_volatility'] = iv_val
                        logger.info(f"  Tick 106 IV-30:  {iv_val:.2f}%")
                except (TypeError, ValueError):
                    pass

            # ── Tick 456: IB Dividends / Dividend Yield ─────
            # Fix 11: 直接從 IBKR 獲取股息率，傳入 module16 Greeks
            # ib_insync 中 Tick 456 可能回傳 Dividends 物件或舊版 CSV 字串。
            div_info = getattr(ticker_data, 'dividends', None)
            if div_info:
                try:
                    dividend_fields = extract_ibkr_dividend_fields(div_info)
                    result.update(dividend_fields)

                    price_for_yield = (
                        result.get('last_price')
                        or result.get('mark_price')
                        or result.get('previous_close')
                    )
                    annual_div = dividend_fields.get('annual_dividend')

                    if price_for_yield and price_for_yield > 0 and annual_div and annual_div > 0:
                        div_yield = annual_div / price_for_yield
                        result['dividend_yield'] = div_yield
                        logger.info(f"  Tick 456 Div: ${annual_div:.4f}/年 → "
                                    f"Yield {div_yield*100:.2f}%  ← 直接使用 IBKR 數據")
                except (ValueError, IndexError, TypeError):
                    pass

            bid_value = result.get('bid')
            ask_value = result.get('ask')
            bid_ask_mid = (
                (bid_value + ask_value) / 2.0
                if bid_value is not None and ask_value is not None and ask_value >= bid_value
                else None
            )
            result['price'] = (
                result.get('last_price')
                or result.get('mark_price')
                or bid_ask_mid
                or result.get('previous_close')
            )
            result['price_is_previous_close'] = (
                result.get('last_price') is None and result.get('mark_price') is None
                and bid_ask_mid is None
                and result.get('previous_close') is not None
            )
            result['price_source'] = (
                'last' if result.get('last_price') is not None
                else 'mark' if result.get('mark_price') is not None
                else 'bid_ask_mid' if bid_ask_mid is not None
                else 'previous_close' if result.get('previous_close') is not None
                else 'unavailable'
            )
            if result.get('price') is not None and not result.get('price_is_previous_close'):
                result['observed_at'] = result.get('observed_at') or datetime.now(timezone.utc).isoformat(timespec='seconds')
                result['quote_observed_at'] = result.get('observed_at')
                result['price_timestamp_status'] = (
                    'ibkr_tick_observation_only'
                    if _ibkr_observation_timestamp(getattr(ticker_data, 'time', None))
                    else 'local_capture_time_only'
                )
            else:
                result['quote_observed_at'] = None
                result['price_timestamp_status'] = 'previous_close_not_current_quote' if result.get('price_is_previous_close') else 'timestamp_unavailable'

            logger.info(f"* Fix 11: {ticker} 完整數據獲取成功 "
                        f"(Price={'有' if 'price' in result else '無'}, "
                        f"HV={'有' if 'historical_volatility_30d' in result else '無'}, "
                        f"DivYield={'有' if 'dividend_yield' in result else '無'})")
            return result

        except Exception as e:
            self._record_error(0, str(e), f'get_stock_full_data({ticker})')
            logger.error(f"x Fix 11 獲取完整股票數據失敗: {e}")
            return None
        finally:
            if market_data_requested and stock_contract is not None:
                try:
                    self._release_mkt_data_lease(
                        stock_contract, 'stock_full_stream', 'stock_full_data', ticker=stock_ticker
                    )
                except Exception:
                    logger.debug("Unable to cancel full-stock market data", exc_info=True)

    def get_dark_pool_ticks(
        self,
        ticker: str,
        duration_seconds: int    = 60,
        min_block_size: int      = DARK_POOL_BLOCK_SIZE,
        include_vwap: bool       = True,
        method: str              = 'both',   # 'diff' | 'exchange' | 'both'
    ) -> Optional[Dict[str, Any]]:
        """
        獲取 Dark Pool 訊號數據（雙方法交叉驗證）

        方法 A（差值法）── reqMktData + genericTickList='233,375'
          rtVolume   (Tick 48, tag 233) = 全部成交量（含 Dark Pool）
          rtTradeVolume (Tick 77, tag 375) = 只含可回報交易所成交量
          DP Volume = rtVolume_total - rtTradeVolume_total

        方法 B（Exchange 過濾法）── reqTickByTickData(AllLast) + exchange=='D'
          exchange=='D' 代表 FINRA ADF，即 Dark Pool 成交回報

        VWAP 來源（優先序）：
          1. Tick 48 rtVolume 字串第 5 欄（方法 A 附帶，最即時）
          2. Tick 74（tag 258），若方法 A 訂閱失敗時啟用

        參數:
            ticker:           股票代碼
            duration_seconds: 採樣時長（秒），建議生產環境用 300（5 分鐘）
            min_block_size:   大單門檻（股數），預設 10,000
            include_vwap:     是否解析 VWAP（略增 CPU）
            method:           'diff'（僅差值法）| 'exchange'（僅交易所過濾）| 'both'（雙重驗證）

        返回:
            {
              # ── 差值法結果（method A） ──────────────────────
              'rt_volume_total':      int,    # Tick 48 累計（全部成交）
              'rt_trade_volume_total': int,   # Tick 77 累計（可回報成交）
              'dp_volume_diff':       int,    # 差值法推算 DP 量 = Tick48 - Tick77
              'dp_ratio_diff':        float,  # DP 比例（差值法）0-100%

              # ── 交易所過濾法結果（method B） ──────────────────
              'dp_volume_exchange':   int,    # exchange=='D' 成交量合計
              'dp_ratio_exchange':    float,  # DP 比例（交易所過濾法）0-100%
              'dp_block_count':       int,    # 大單筆數（size >= min_block_size）
              'dp_block_volume':      int,    # 大單總量
              'dp_ticks':             List[TickByTickData],  # 原始 DP tick list

              # ── VWAP ─────────────────────────────────────────
              'vwap':                 float,  # 當前 VWAP（Tick 48 解析）

              # ── 交叉驗證 ─────────────────────────────────────
              'methods_agree':        bool,   # 兩方法 DP ratio 差距 < 5%
              'dp_ratio_consensus':   float,  # 兩方法平均（若 both）

              # ── Metadata ─────────────────────────────────────
              'ticker':               str,
              'duration_seconds':     int,
              'min_block_size':       int,
              'timestamp_start':      str,   # ISO 8601
              'timestamp_end':        str,
              'data_source':          'ibkr_dp',
              'warnings':             List[str],
            }
            None  ← 連線失敗或無法獲取數據
        """
        if not self.is_connected():
            if not self.connect():
                logger.warning(f"! {ticker}: IBKR 未連接，無法獲取 Dark Pool 數據")
                return None

        from datetime import datetime, timezone
        import math

        warnings: list = []
        result: Dict[str, Any] = {
            'ticker':           ticker,
            'duration_seconds': duration_seconds,
            'min_block_size':   min_block_size,
            'timestamp_start':  datetime.now(timezone.utc).isoformat(),
            'data_source':      'ibkr_dp',
            'warnings':         warnings,
            # 差值法預設
            'rt_volume_total':       0,
            'rt_trade_volume_total':  0,
            'dp_volume_diff':         0,
            'dp_ratio_diff':          0.0,
            # 交易所法預設
            'dp_volume_exchange':    0,
            'dp_ratio_exchange':     0.0,
            'dp_block_count':        0,
            'dp_block_volume':       0,
            'dp_ticks':              [],
            # VWAP
            'vwap':                  None,
            # 交叉驗證
            'methods_agree':         None,
            'dp_ratio_consensus':    None,
        }

        market_data_contract = None
        market_data_ticker = None
        market_data_requested = False
        try:
            stock = Stock(ticker, 'SMART', 'USD')
            market_data_contract = stock
            self.ib.qualifyContracts(stock)

            # ════════════════════════════════════════════════════
            # 方法 A：reqMktData + Tick 48 (233) + Tick 77 (375)
            # ════════════════════════════════════════════════════
            run_diff = method in ('diff', 'both')

            rt_volume_accum      = 0.0  # Tick 48 累計
            rt_trade_vol_accum   = 0.0  # Tick 77 累計
            last_vwap            = None

            if run_diff:
                # 構建 tick tag 字串
                tags_to_use = DARK_POOL_TICK_TAGS
                if include_vwap:
                    tags_to_use = DARK_POOL_TICK_TAGS + ',' + DARK_POOL_VWAP_TAG  # '233,258,375'

                logger.info(f"  方法 A：reqMktData with genericTickList='{tags_to_use}'")
                self._acquire_mkt_data_lease(stock, 'dark_pool_stream', 'dark_pool_ticks')
                market_data_requested = True
                mkt_ticker = self.ib.reqMktData(stock, tags_to_use, False, False)
                market_data_ticker = mkt_ticker

                # 等待 Tick 48 / 77 資料填入
                start_a = time.time()
                prev_rt_vol   = 0.0
                prev_rt_trade = 0.0

                while time.time() - start_a < duration_seconds:
                    self.ib.sleep(0.5)

                    # ── Tick 48: rtVolume 字串解析 ──────────────
                    # 格式: "price;size;unixTimeMs;totalVolume;vwap;singleTrade"
                    rt_vol_str = getattr(mkt_ticker, 'rtVolume', None)
                    if rt_vol_str:
                        try:
                            parts = str(rt_vol_str).split(';')
                            if len(parts) >= 4 and parts[3]:
                                total_vol = float(parts[3])  # 累計總量（IBKR 原生）
                                if math.isfinite(total_vol) and abs(total_vol) < 1e100 and total_vol > prev_rt_vol:
                                    rt_volume_accum += (total_vol - prev_rt_vol)
                                    prev_rt_vol = total_vol

                                # VWAP 解析（第 5 欄）
                                if include_vwap and len(parts) >= 5:
                                    vwap_val = float(parts[4]) if parts[4] else None
                                    if vwap_val and math.isfinite(vwap_val) and 0 < vwap_val < 1e100:
                                        last_vwap = vwap_val
                        except (ValueError, IndexError):
                            pass

                    # ── Tick 77: rtTradeVolume（分號字串 price;size;ts;totalVol;...） ────
                    rt_trade_vol = getattr(mkt_ticker, 'rtTradeVolume', None)
                    if rt_trade_vol is not None:
                        try:
                            if isinstance(rt_trade_vol, str) and ';' in rt_trade_vol:
                                parts = rt_trade_vol.split(';')
                                tv = float(parts[3]) if len(parts) >= 4 and parts[3] else float('nan')
                            else:
                                tv = float(rt_trade_vol)
                            if math.isfinite(tv) and tv > prev_rt_trade:
                                rt_trade_vol_accum += (tv - prev_rt_trade)
                                prev_rt_trade = tv
                        except (TypeError, ValueError, IndexError):
                            pass

                    # ── Tick 74: 備用 VWAP（若 Tick 48 沒有） ──
                    if include_vwap and last_vwap is None:
                        tick74_vwap = getattr(mkt_ticker, 'vwap', None)
                        if tick74_vwap is not None:
                            try:
                                v = float(tick74_vwap)
                                if math.isfinite(v) and 0 < v < 1e100:
                                    last_vwap = v
                            except (TypeError, ValueError):
                                pass

                # 填入差值法結果
                dp_diff = max(0, int(rt_volume_accum - rt_trade_vol_accum))
                total_a = int(rt_volume_accum)

                result['rt_volume_total']      = total_a
                result['rt_trade_volume_total'] = int(rt_trade_vol_accum)
                result['dp_volume_diff']        = dp_diff
                result['dp_ratio_diff']         = round(dp_diff / total_a * 100, 2) if total_a > 0 else 0.0
                result['vwap']                  = last_vwap

                if total_a == 0:
                    warnings.append("方法 A：duration 期間無 rtVolume 更新（可能非交易時段）")

                logger.info(
                    f"  方法 A 完成：rtVol={total_a}, rtTradeVol={int(rt_trade_vol_accum)}, "
                    f"DP={dp_diff} ({result['dp_ratio_diff']:.1f}%), VWAP={last_vwap}"
                )

            # ════════════════════════════════════════════════════
            # 方法 B：reqTickByTickData + exchange=='D' 過濾
            # ════════════════════════════════════════════════════
            run_exchange = method in ('exchange', 'both')

            dp_ticks_b:  list = []
            dp_vol_b:    int  = 0
            total_vol_b: int  = 0
            block_count  = 0
            block_vol    = 0

            if run_exchange:
                logger.info(f"  方法 B：reqTickByTickData AllLast, exchange_filter='D'")

                all_ticks_b:  list = []

                # 使用修正後的 req_tick_by_tick_data（注意：不傳 exchange_filter，自己篩）
                for tick in self.req_tick_by_tick_data(
                    contract=stock,
                    tick_type='AllLast',
                    exchange_filter=None,      # 先不過濾，讓所有 tick 流入以計算分母
                    timeout=float(duration_seconds),
                    max_ticks=None
                ):
                    all_ticks_b.append(tick)
                    total_vol_b += tick.size

                    if tick.exchange == DARK_POOL_EXCHANGE:
                        dp_ticks_b.append(tick)
                        dp_vol_b += tick.size

                        if tick.size >= min_block_size:
                            block_count += 1
                            block_vol   += tick.size

                result['dp_volume_exchange'] = dp_vol_b
                result['dp_ratio_exchange']  = round(dp_vol_b / total_vol_b * 100, 2) if total_vol_b > 0 else 0.0
                result['dp_block_count']     = block_count
                result['dp_block_volume']    = block_vol
                result['dp_ticks']           = dp_ticks_b   # 原始 DP tick list

                if total_vol_b == 0:
                    warnings.append("方法 B：duration 期間無 AllLast tick（可能非交易時段或 TWS 未授權）")

                logger.info(
                    f"  方法 B 完成：allTicks={len(all_ticks_b)}, DP ticks={len(dp_ticks_b)}, "
                    f"DP vol={dp_vol_b} ({result['dp_ratio_exchange']:.1f}%), "
                    f"block trades={block_count}"
                )

            # ════════════════════════════════════════════════════
            # 交叉驗證（method=='both' 時）
            # ════════════════════════════════════════════════════
            if run_diff and run_exchange:
                ratio_a = result['dp_ratio_diff']
                ratio_b = result['dp_ratio_exchange']
                diff_pct = abs(ratio_a - ratio_b)

                result['methods_agree']      = diff_pct < 5.0  # 差距 < 5% 視為一致
                result['dp_ratio_consensus'] = round((ratio_a + ratio_b) / 2, 2)

                if not result['methods_agree']:
                    warnings.append(
                        f"方法 A ({ratio_a:.1f}%) 與方法 B ({ratio_b:.1f}%) "
                        f"差距 {diff_pct:.1f}%，超過 5% 門檻，建議人工確認"
                    )
                logger.info(
                    f"  交叉驗證：agree={result['methods_agree']}, "
                    f"consensus DP ratio={result['dp_ratio_consensus']}%"
                )

            result['timestamp_end'] = datetime.now(timezone.utc).isoformat()
            return result

        except Exception as e:
            self._record_error(0, str(e), f'get_dark_pool_ticks({ticker})')
            logger.error(f"x get_dark_pool_ticks 失敗: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return None
        finally:
            if market_data_requested and market_data_contract is not None:
                try:
                    self._release_mkt_data_lease(
                        market_data_contract, 'dark_pool_stream', 'dark_pool_ticks', ticker=market_data_ticker
                    )
                except Exception:
                    logger.debug("Unable to cancel dark-pool market data", exc_info=True)

    def __enter__(self):
        """上下文管理器入口"""
        self.connect()
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """上下文管理器出口"""
        self.disconnect()

    def get_discrete_dividends(self, ticker: str) -> list:
        """
        取得股票的離散股息時程。

        返回:
            list: [(time_to_ex_date_years, dividend_amount), ...]
        """
        event_store = getattr(self, '_dividend_events_by_ticker', None)
        if event_store is None:
            event_store = self._dividend_events_by_ticker = {}
        event_store[str(ticker).upper()] = []
        if not self.is_connected():
            return []

        try:
            from ib_insync import Stock

            from calculation_layer.intraday_session import EASTERN
            now = datetime.now(EASTERN)

            def _extract_discrete_dividends(ticker_data) -> list:
                discrete_divs = []
                div = getattr(ticker_data, 'dividends', None)
                if not div:
                    return discrete_divs

                next_date = getattr(div, 'nextDate', None)
                next_amount = getattr(div, 'nextAmount', None)
                if not next_date or next_amount in (None, ''):
                    return discrete_divs

                try:
                    next_date_str = str(next_date).strip()
                    date_formats = ("%Y%m%d", "%Y-%m-%d")
                    ex_date = None
                    for date_format in date_formats:
                        try:
                            ex_date = datetime.strptime(next_date_str, date_format)
                            break
                        except ValueError:
                            continue

                    if ex_date is None:
                        raise ValueError(f"unsupported dividend date format: {next_date_str}")

                    ex_date = ex_date.replace(tzinfo=EASTERN)
                    if ex_date <= now:
                        return discrete_divs

                    years_to_ex = (ex_date.astimezone(timezone.utc) - now.astimezone(timezone.utc)).total_seconds() / (365 * 86400)
                    amount = float(next_amount)
                    if not math.isfinite(amount) or amount < 0:
                        return []
                    discrete_divs.append((years_to_ex, amount))
                    event_store[str(ticker).upper()] = [{
                        'ex_date': ex_date.date().isoformat(), 'amount': amount,
                        'status': 'provider_reported_next', 'source': 'IBKR_generic_tick_456',
                        'observed_at': now.isoformat(), 'issuer_confirmed': False,
                    }]
                except Exception as e:
                    logger.warning(f"解析 IB 股息資料失敗 {ticker}: {e}")

                return discrete_divs

            def _request_dividends(contract_to_use) -> list:
                ticker_data = None
                request_started = False
                try:
                    # IBKR dividends are exposed on generic tick 456 and must be requested as streaming data.
                    self._acquire_mkt_data_lease(contract_to_use, 'dividend_stream', 'discrete_dividends')
                    request_started = True
                    ticker_data = self.ib.reqMktData(contract_to_use, '456', False, False)
                    self.ib.sleep(2)
                    return _extract_discrete_dividends(ticker_data)
                finally:
                    if request_started:
                        try:
                            self._release_mkt_data_lease(
                                contract_to_use, 'dividend_stream', 'discrete_dividends', ticker=ticker_data
                            )
                        except Exception:
                            pass

            monitor = getattr(self, '_stock_quote_monitors', {}).get(str(ticker).upper())
            if monitor is not None:
                # The monitor already requested tick 456. Read its ticker;
                # never cancel it or retry via a second stock subscription.
                schedule = _extract_discrete_dividends(monitor[1])
                if not schedule:
                    self.ib.sleep(0.2)
                    schedule = _extract_discrete_dividends(monitor[1])
                return schedule

            base_contract = Stock(ticker, 'SMART', 'USD')
            qualified = self.ib.qualifyContracts(base_contract)
            contract = qualified[0] if qualified else base_contract

            contracts_to_try = [contract]
            primary_exchange = getattr(contract, 'primaryExchange', '')
            if primary_exchange and primary_exchange not in {'', 'SMART'}:
                direct_contract = Stock(ticker, primary_exchange, 'USD')
                direct_qualified = self.ib.qualifyContracts(direct_contract)
                if direct_qualified:
                    contracts_to_try.append(direct_qualified[0])

            seen_contracts = set()
            for contract_to_use in contracts_to_try:
                contract_key = (
                    getattr(contract_to_use, 'symbol', ''),
                    getattr(contract_to_use, 'exchange', ''),
                    getattr(contract_to_use, 'primaryExchange', '')
                )
                if contract_key in seen_contracts:
                    continue
                seen_contracts.add(contract_key)

                discrete_divs = _request_dividends(contract_to_use)
                if discrete_divs:
                    logger.info(
                        f"IBKR 離散股息 {ticker} ({getattr(contract_to_use, 'exchange', 'SMART')}): "
                        f"{discrete_divs}"
                    )
                    return discrete_divs

            logger.info(f"IBKR 暫無 {ticker} 可用的離散股息資料")
            return []

        except Exception as e:
            logger.error(f"取得 IBKR 離散股息失敗 {ticker}: {e}")
            return []

    def req_tick_by_tick_data(
        self,
        contract: Contract,
        tick_type: str = 'AllLast',
        exchange_filter: Optional[str] = None,
        timeout: float = 60.0,
        max_ticks: Optional[int] = None
    ) -> Generator[TickByTickData, None, None]:
        """
        Request tick-by-tick data stream with optional exchange filtering
        
        Fix: Dark Pool Patch 1.1 - 修正 ib_insync API 使用錯誤
        - 使用正確的屬性: tickByTickAllLasts / tickByTickBidAsks / tickByTickMidPoints
        - 修正 cancelTickByTickData 調用方式
        - 移除錯誤的 Tick 48/77 讀取邏輯（這些是 reqMktData 的屬性）
        
        Args:
            contract: IBKR contract object (Stock, Option, etc.)
            tick_type: Type of tick data ('Last', 'AllLast', 'BidAsk', 'MidPoint')
                      'AllLast' includes all trades including dark pools
            exchange_filter: Optional exchange filter ('D' for FINRA ADF/dark pools)
            timeout: Maximum time to stream data in seconds (default: 60.0)
            max_ticks: Optional maximum number of ticks to receive before stopping
        
        Yields:
            TickByTickData: Stream of tick-by-tick data objects
        
        Example:
            >>> client = IBKRClient()
            >>> client.connect()
            >>> contract = Stock('NVDA', 'SMART', 'USD')
            >>> # Stream for 30 seconds or until 100 ticks received
            >>> for tick in client.req_tick_by_tick_data(contract, 'AllLast', 'D', timeout=30.0, max_ticks=100):
            ...     print(f"Dark pool trade: {tick.price} x {tick.size}")
        """
        if not self.is_connected():
            logger.error("IBKR Gateway not connected")
            return

        try:
            self.ib.qualifyContracts(contract)

            ticker = self.ib.reqTickByTickData(
                contract=contract,
                tickType=tick_type,
                numberOfTicks=0,  # 0 = streaming
                ignoreSize=False
            )

            logger.info(
                f"Started tick-by-tick stream: {contract.symbol} "
                f"(type={tick_type}, exchange_filter={exchange_filter}, "
                f"timeout={timeout}s, max_ticks={max_ticks})"
            )

            start_time = time.time()
            tick_count = 0

            while self.is_connected():
                # Check timeout and max_ticks
                if time.time() - start_time >= timeout:
                    logger.info(f"Stream timeout after {timeout}s ({tick_count} ticks received)")
                    break
                if max_ticks is not None and tick_count >= max_ticks:
                    logger.info(f"Max ticks reached: {max_ticks}")
                    break

                # Let ib_insync event loop fill Ticker
                self.ib.sleep(0.02)

                # Read correct attribute based on tick_type
                if tick_type in ('AllLast', 'Last', 'BidAsk', 'MidPoint'):
                    raw_ticks = ticker.tickByTicks
                else:
                    raw_ticks = ticker.tickByTicks

                if not raw_ticks:
                    continue

                # Process and clear list to avoid duplicates
                batch = list(raw_ticks)
                raw_ticks.clear()  # Critical: clear processed ticks

                for tick in batch:
                    exchange = getattr(tick, 'exchange', '') or ''

                    # Exchange filter ('D' = FINRA ADF = Dark Pool)
                    if exchange_filter and exchange != exchange_filter:
                        continue

                    tick_data = TickByTickData(
                        ticker=contract.symbol,
                        timestamp=getattr(tick, 'time', datetime.now()),
                        price=float(getattr(tick, 'price', 0.0)),
                        size=int(getattr(tick, 'size', 0)),
                        exchange=exchange,
                        tick_type=tick_type,
                        tick_tags={}
                    )

                    tick_count += 1
                    yield tick_data

        except Exception as e:
            logger.error(f"req_tick_by_tick_data error: {e}")
            self._record_error(0, str(e), f'req_tick_by_tick_data({contract.symbol})')
        finally:
            # cancelTickByTickData needs contract + tickType, not req_id
            try:
                self.ib.cancelTickByTickData(contract, tick_type)
                logger.debug(f"Cancelled tick-by-tick: {contract.symbol} ({tick_type})")
            except Exception as e:
                logger.warning(f"Cancel tick-by-tick failed: {e}")





# 使用示例
if __name__ == "__main__":
    import argparse
    import logging
    logging.basicConfig(level=logging.INFO)

    parser = argparse.ArgumentParser(description="Run a read-only IBKR client smoke check.")
    mode_group = parser.add_mutually_exclusive_group(required=True)
    mode_group.add_argument("--live", action="store_const", const="live", dest="mode")
    mode_group.add_argument("--paper", action="store_const", const="paper", dest="mode")
    args = parser.parse_args()

    client = IBKRClient(mode=args.mode)
    
    if client.connect():
        print("* IBKR 連接成功")
        
        # 測試獲取期權鏈
        chain = client.get_option_chain('AAPL', '2024-12-20')
        if chain:
            print(f"* 獲取期權鏈成功: {len(chain['calls'])} calls")
        
        client.disconnect()
    else:
        print("x IBKR 連接失敗，請確保 TWS 或 IB Gateway 正在運行")

