# data_layer/data_fetcher.py
"""
完整數據獲取類 (第1階段完整實現)
集成 Yahoo Finance 2.0 OAuth API
"""

import copy
import json
import math
import re
from pathlib import Path
import yfinance as yf
import pandas as pd
import numpy as np
from calculation_layer.volatility_units import percent_vol
from calculation_layer.intraday_session import EASTERN
from fredapi import Fred
import finnhub
import time
import traceback
from datetime import datetime, timedelta, timezone
from typing import Dict, Optional, Any, List
import logging
import sys
import os
from utils.yfinance_patch import get_patched_session

# 添加config模塊到路徑
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config.settings import settings
from config.api_config import api_config
from data_layer.freshness import is_usable_realtime, stamp_payload

# 尝试导入交易日计算器（可选）
try:
    from utils.trading_days import TradingDaysCalculator
    TRADING_DAYS_AVAILABLE = True
except ImportError:
    TRADING_DAYS_AVAILABLE = False
    TradingDaysCalculator = None
    logger_init = logging.getLogger(__name__)
    logger_init.warning("交易日计算器不可用（缺少 pandas_market_calendars），将使用日历日计算")

# 導入統一的數據標準化工具
try:
    from utils.data_normalization import normalize_numeric_value, is_valid_numeric
    DATA_NORMALIZATION_AVAILABLE = True
except ImportError:
    DATA_NORMALIZATION_AVAILABLE = False
    # 提供回退實現
    def normalize_numeric_value(value, default=None):
        if value is None:
            return default
        if isinstance(value, float) and (np.isnan(value) or np.isinf(value)):
            return default
        return value
    def is_valid_numeric(value):
        if value is None:
            return False
        if isinstance(value, float) and (np.isnan(value) or np.isinf(value)):
            return False
        return True

# 導入 bid/ask 估算工具
try:
    from utils.validation import BidAskEstimator, process_option_with_fallback
    BID_ASK_ESTIMATOR_AVAILABLE = True
except ImportError:
    BID_ASK_ESTIMATOR_AVAILABLE = False
    BidAskEstimator = None
    process_option_with_fallback = None
    logger_init = logging.getLogger(__name__)
    logger_init.debug("Bid/Ask 估算工具不可用")

# 嘗試導入 Yahoo Finance 客户端（简化版）
try:
    from data_layer.yahoo_finance_v2_client import YahooFinanceV2Client, YahooDataParser
    YAHOO_V2_AVAILABLE = True
except ImportError:
    YAHOO_V2_AVAILABLE = False
    logger_init = logging.getLogger(__name__)
    logger_init.warning("Yahoo Finance 客户端不可用，将使用 yfinance")

# 尝试导入 IBKR 客户端
try:
    from data_layer.ibkr_client import (
        IBKRClient,
        normalize_ibkr_expiration,
        resolve_ibkr_connection_target,
        validate_ibkr_client_session,
        validate_ibkr_session_target,
    )
    IBKR_AVAILABLE = True
except ImportError:
    IBKR_AVAILABLE = False
    normalize_ibkr_expiration = None
    logger_init = logging.getLogger(__name__)
    logger_init.warning("IBKR 客户端不可用，将使用其他数据源")

# Session 工具（盤前/盤後/夜盤保護）
try:
    from data_layer.session_utils import (
        get_session_type,
        is_non_primary_session,
        is_overnight_session,
        quote_passes_liquidity_check,
        label_data_with_session,
    )
    SESSION_UTILS_AVAILABLE = True
except ImportError:
    SESSION_UTILS_AVAILABLE = False
    # Fallback stubs so the rest of the code runs without error
    def get_session_type(*args, **kwargs): return "primary"
    def is_non_primary_session(*args, **kwargs): return False
    def is_overnight_session(*args, **kwargs): return False
    def quote_passes_liquidity_check(bid, ask, *args, **kwargs): return True, ""
    def label_data_with_session(data, *args, **kwargs): return {**data, "session_type": "primary", "is_overnight": False}

# 配置日誌
logger = logging.getLogger(__name__)
logging.basicConfig(
    level=settings.LOG_LEVEL,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(
            f"{settings.LOG_DIR}data_fetcher_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log",
            encoding='utf-8',
        ),
        logging.StreamHandler()
    ]
)


class SensitiveDataFilter(logging.Filter):
    """
    日誌過濾器 - 自動清理敏感信息（Task 21.2）

    日誌與 API 錯誤記錄共用完整遮蔽，不保留憑證片段。

    Requirements: 1.14, 2.14
    """

    def __init__(self):
        super().__init__()
        # 從環境變量獲取需要清理的 API Keys
        self.api_key_names = [
            'FRED_API_KEY', 'FINNHUB_API_KEY', 'RAPIDAPI_KEY',
            'ALPHA_VANTAGE_API_KEY', 'MASSIVE_API_KEY', 'NVIDIA_API_KEY',
            'WOLFRAM_APP_ID',
            'SUPABASE_KEY', 'SUPABASE_DB_PASSWORD',
            'YAHOO_CLIENT_SECRET', 'YAHOO_OAUTH_CLIENT_SECRET', 'YAHOO_OAUTH_TOKEN',
        ]

    def filter(self, record):
        """
        過濾日誌記錄，清理敏感信息

        參數:
            record: 日誌記錄對象

        返回:
            True（總是允許日誌通過，但會修改消息內容）
        """
        message = record.getMessage()
        sanitized = self._sanitize_message(message)
        if sanitized != message:
            record.msg, record.args = sanitized, ()
        if record.exc_info and not record.exc_text:
            record.exc_text = logging.Formatter().formatException(record.exc_info)
        if record.exc_text:
            record.exc_text = self._sanitize_message(record.exc_text)
        if record.stack_info:
            record.stack_info = self._sanitize_message(record.stack_info)

        return True

    def _sanitize_message(self, message: str) -> str:
        """
        清理消息中的敏感信息

        參數:
            message: 原始消息

        返回:
            清理後的消息
        """
        if not message:
            return message
        from utils.secret_sanitizer import sanitize_text

        configured_values = tuple(
            value
            for name in self.api_key_names
            for value in (os.environ.get(name), getattr(settings, name, None))
            if isinstance(value, str) and value
        )
        return sanitize_text(message, extra_secrets=configured_values)


# 應用 SensitiveDataFilter 到所有日誌處理器（Task 21.2）
_sensitive_filter = SensitiveDataFilter()
for handler in logger.handlers:
    handler.addFilter(_sensitive_filter)

# 同時應用到根日誌記錄器，確保所有模塊的日誌都被過濾
root_logger = logging.getLogger()
for handler in root_logger.handlers:
    if not any(isinstance(f, SensitiveDataFilter) for f in handler.filters):
        handler.addFilter(_sensitive_filter)


class IVNormalizer:
    """
    IV（隱含波動率）數據標準化工具

    解決問題：
    - Yahoo Finance 返回的 IV 是小數格式（如 0.6 表示 60%）
    - 系統內部使用百分比格式（如 60 表示 60%）
    - 避免在多個位置重複轉換導致錯誤

    使用示例:
        >>> result = IVNormalizer.normalize_iv(0.65, source='yahoo_finance')
        >>> print(result['normalized_iv'])  # 65.0
        >>> print(result['was_decimal'])    # True
    """

    # IV 閾值常量
    DECIMAL_THRESHOLD = 1.0  # 小於此值視為小數格式
    MIN_VALID_IV = 0.01      # 最小有效 IV（1%）
    MAX_VALID_IV = 500.0     # 最大有效 IV（500%）
    ABNORMAL_HIGH_IV = 200.0 # 異常高 IV 閾值
    ABNORMAL_LOW_IV = 5.0    # 異常低 IV 閾值

    @staticmethod
    def to_percent(raw_iv: float, source: str = 'unknown', ticker: str = '') -> Optional[float]:
        """Return IV in percent units, e.g. 1.02 -> 102.0 and 102.0 -> 102.0."""
        return IVNormalizer.normalize(raw_iv, source=source, ticker=ticker)

    @staticmethod
    def to_decimal(raw_iv: float, source: str = 'unknown', ticker: str = '') -> Optional[float]:
        """Return IV in decimal units, e.g. 1.02 -> 1.02 and 102.0 -> 1.02."""
        iv_percent = IVNormalizer.to_percent(raw_iv, source=source, ticker=ticker)
        if iv_percent is None:
            return None
        return iv_percent / 100.0

    @staticmethod
    def normalize_pair(raw_iv: float, source: str = 'unknown', ticker: str = '') -> Dict[str, Any]:
        """Return explicit IV units so downstream code does not infer percent vs decimal."""
        iv_percent = IVNormalizer.to_percent(raw_iv, source=source, ticker=ticker)
        return {
            'implied_volatility_percent': iv_percent,
            'implied_volatility_decimal': iv_percent / 100.0 if iv_percent is not None else None,
            'source': source,
        }

    @staticmethod
    def normalize(raw_iv: float, source: str, ticker: str = '') -> float:
        """
        Task 17.3: Simplified IV normalization method for use in get_option_chain()

        Normalizes IV to percentage format (0-100) and logs conversions.

        參數:
            raw_iv: Raw IV value from data source
            source: Data source name ('IBKR', 'Yahoo', 'Finnhub', etc.)
            ticker: Stock ticker (optional, for logging)

        返回:
            float: Normalized IV in percentage format, or None if invalid

        Requirements: 1.12, 2.12, 3.11
        """
        if raw_iv is None:
            return None

        try:
            iv_float = float(raw_iv)
        except (ValueError, TypeError):
            logger.warning(f"IV normalized: invalid value '{raw_iv}' from {source} for {ticker}")
            return None

        # Handle negative or NaN
        if iv_float < 0 or np.isnan(iv_float):
            logger.warning(f"IV normalized: invalid value {iv_float} from {source} for {ticker}")
            return None

        source_text = str(source or '').lower()
        explicit_decimal = 'ibkr' in source_text or 'decimal' in source_text or 'model' in source_text
        normalized = percent_vol(iv_float, explicit_decimal=explicit_decimal)
        if normalized is None:
            logger.warning(f"IV normalized: invalid normalized value {iv_float} from {source} for {ticker}")
            return None
        if explicit_decimal or iv_float <= 5.0:
            logger.info(f"IV normalized: {iv_float} -> {normalized:.2f}% (source: {source}, ticker: {ticker})")
        else:
            logger.debug(f"IV normalized: {iv_float}% (source: {source}, ticker: {ticker})")

        return normalized

    @staticmethod
    def is_decimal_format(iv_value: float) -> bool:
        """
        判斷 IV 是否為小數格式 (0-1)

        參數:
            iv_value: IV 值

        返回:
            bool: True 表示小數格式，False 表示百分比格式
        """
        if iv_value is None:
            return False

        # 小於 1 的正數視為小數格式
        # 注意：某些極低 IV 股票可能有 0.5% 的 IV，但這種情況很罕見
        return 0 < iv_value < IVNormalizer.DECIMAL_THRESHOLD

    @staticmethod
    def normalize_iv(iv_value: float, source: str = 'unknown') -> Dict[str, Any]:
        """
        將 IV 標準化為百分比格式

        參數:
            iv_value: 原始 IV 值
            source: 數據來源標識（用於日誌）

        返回:
            dict: {
                'normalized_iv': float,  # 百分比格式 (0-500+)
                'original_iv': float,    # 原始值
                'was_decimal': bool,     # 是否從小數轉換
                'source': str,           # 數據來源
                'is_valid': bool,        # 是否為有效值
                'is_abnormal': bool,     # 是否為異常值
                'abnormal_reason': str   # 異常原因（如果有）
            }
        """
        result = {
            'normalized_iv': None,
            'original_iv': iv_value,
            'was_decimal': False,
            'source': source,
            'is_valid': False,
            'is_abnormal': False,
            'abnormal_reason': None
        }

        # 處理無效輸入
        if iv_value is None:
            result['abnormal_reason'] = 'IV value is None'
            logger.warning(f"IV 標準化: 輸入值為 None (來源: {source})")
            return result

        try:
            iv_float = float(iv_value)
        except (ValueError, TypeError):
            result['abnormal_reason'] = f'Cannot convert to float: {iv_value}'
            logger.warning(f"IV 標準化: 無法轉換為數字 '{iv_value}' (來源: {source})")
            return result

        # 處理負數和 NaN
        if iv_float < 0 or np.isnan(iv_float):
            result['abnormal_reason'] = f'Invalid IV value: {iv_float}'
            logger.warning(f"IV 標準化: 無效值 {iv_float} (來源: {source})")
            return result

        # 判斷格式並轉換
        was_decimal = IVNormalizer.is_decimal_format(iv_float)

        if was_decimal:
            normalized_iv = iv_float * 100
            logger.debug(f"IV 標準化: {iv_float} -> {normalized_iv}% (小數轉百分比, 來源: {source})")
        else:
            normalized_iv = iv_float
            logger.debug(f"IV 標準化: {iv_float}% (已是百分比格式, 來源: {source})")

        source_text = str(source or '').lower()
        was_decimal = (
            'ibkr' in source_text
            or 'decimal' in source_text
            or 'model' in source_text
            or IVNormalizer.is_decimal_format(iv_float)
        )
        normalized_iv = percent_vol(iv_float, explicit_decimal=was_decimal)
        if normalized_iv is None:
            result['abnormal_reason'] = f'Invalid normalized IV value: {iv_float}'
            return result

        result['normalized_iv'] = normalized_iv
        result['was_decimal'] = was_decimal
        result['is_valid'] = True

        # 檢查異常值
        if normalized_iv > IVNormalizer.ABNORMAL_HIGH_IV:
            result['is_abnormal'] = True
            result['abnormal_reason'] = f'IV 異常高: {normalized_iv:.2f}% > {IVNormalizer.ABNORMAL_HIGH_IV}%'
            logger.warning(f"IV 標準化警告: {result['abnormal_reason']} (來源: {source})")
        elif normalized_iv < IVNormalizer.ABNORMAL_LOW_IV:
            result['is_abnormal'] = True
            result['abnormal_reason'] = f'IV 異常低: {normalized_iv:.2f}% < {IVNormalizer.ABNORMAL_LOW_IV}%'
            logger.warning(f"IV 標準化警告: {result['abnormal_reason']} (來源: {source})")

        return result

    @staticmethod
    def validate_iv_consistency(api_iv: float, calculated_iv: float,
                                 tolerance_percent: float = 5.0) -> Dict[str, Any]:
        """
        驗證 API IV 和計算 IV 的一致性

        參數:
            api_iv: API 提供的 IV（百分比格式）
            calculated_iv: 計算得出的 IV（百分比格式）
            tolerance_percent: 允許的差異百分比

        返回:
            dict: {
                'is_consistent': bool,
                'difference': float,
                'difference_percent': float,
                'recommended_iv': float,
                'recommendation_reason': str
            }
        """
        if api_iv is None or calculated_iv is None:
            return {
                'is_consistent': False,
                'difference': None,
                'difference_percent': None,
                'recommended_iv': api_iv or calculated_iv,
                'recommendation_reason': 'One or both IV values are None'
            }

        difference = abs(api_iv - calculated_iv)
        difference_percent = (difference / api_iv * 100) if api_iv > 0 else 0
        is_consistent = difference_percent <= tolerance_percent

        if is_consistent:
            # 一致時使用平均值
            recommended_iv = (api_iv + calculated_iv) / 2
            reason = f'IV 一致 (差異 {difference_percent:.1f}% <= {tolerance_percent}%)，使用平均值'
        else:
            # 不一致時優先使用 API 值（通常更可靠）
            recommended_iv = api_iv
            reason = f'IV 不一致 (差異 {difference_percent:.1f}% > {tolerance_percent}%)，使用 API 值'
            logger.warning(f"IV 驗證警告: API IV={api_iv:.2f}%, 計算 IV={calculated_iv:.2f}%, 差異={difference_percent:.1f}%")

        return {
            'is_consistent': is_consistent,
            'difference': difference,
            'difference_percent': difference_percent,
            'recommended_iv': recommended_iv,
            'recommendation_reason': reason
        }


class DataFetcher:
    """完整數據獲取類（支持多数据源降级）"""

    def __init__(
        self,
        use_ibkr: bool = None,
        ibkr_client=None,
        initialize_optional_clients: bool = True,
    ):
        """
        初始化數據獲取器

        參數:
            use_ibkr: 是否使用 IBKR（None 時從 settings 讀取）
            ibkr_client: 現有的 IBKRClient 實例 (用於共享連接)
            initialize_optional_clients: 是否初始化 Yahoo/Finnhub/FRED/Finviz
                等備用或補充客戶端。IBKR 只讀驗收可設為 False，避免啟動
                不會被使用的客戶端或在初始化時重複做 API 驗證請求。
        """
        self.yahoo_v2_client = None
        self.yfinance_client = None
        self.fred_client = None
        self.finnhub_client = None
        self.ibkr_client = None
        self.finviz_scraper = None  # Finviz 抓取器
        self.last_request_time = 0
        self.request_delay = settings.REQUEST_DELAY
        self.session = get_patched_session()
        self.last_historical_iv_details = {}
        self.enable_local_observed_iv_history = True
        self._last_successful_risk_free_rate = None
        self._risk_free_rate_cache_file = Path(settings.CACHE_DIR) / "risk_free_rate_fred.json"
        self._yfinance_cache_ttl_seconds = 300
        self._yfinance_ticker_cache = {}
        self._yfinance_payload_cache = {}
        self.reset_runtime_caches()

        # API 故障記錄（用於報告）
        self.api_failures = {}  # {api_name: [error_messages]}
        self.fallback_used = {}  # {data_type: [used_sources]}

        # 模塊執行狀態追蹤（Task 20.1）
        self.module_status = {}  # {module_name: {'status': 'success'|'skipped'|'failed', 'reason': str|None}}

        # 動態速率限制（Task 22.1）
        self.base_delay = 3  # 基礎延遲（秒）
        self.current_delay = self.base_delay  # 當前延遲（秒）
        self.rate_limit_events = []  # 速率限制事件記錄
        self.max_delay = 30  # 最大延遲（秒）
        self.min_delay = self.base_delay  # 最小延遲（秒）

        # 初始化交易日计算器（如果可用）
        if TRADING_DAYS_AVAILABLE and TradingDaysCalculator:
            try:
                self.trading_days_calc = TradingDaysCalculator(exchange='NYSE')
            except Exception as exc:
                logger.warning("! 無法初始化交易日曆: %s", exc)
                self.trading_days_calc = None
        else:
            self.trading_days_calc = None
            logger.info("i 交易日计算器不可用，将使用日历日计算")

        # 決定是否使用 IBKR
        if use_ibkr is None:
            use_ibkr = settings.IBKR_ENABLED

        self.use_ibkr = use_ibkr and IBKR_AVAILABLE
        self.ibkr_session_stated_by_user = getattr(
            settings, 'IBKR_SESSION_STATED_BY_USER', None
        )
        self.initialize_optional_clients = bool(initialize_optional_clients)

        # 初始化自主計算模塊（用於降級策略）
        try:
            from calculation_layer.module15_black_scholes import BlackScholesCalculator
            from calculation_layer.module16_greeks import GreeksCalculator
            from calculation_layer.module17_implied_volatility import ImpliedVolatilityCalculator

            self.bs_calculator = BlackScholesCalculator()
            self.greeks_calculator = GreeksCalculator()
            self.iv_calculator = ImpliedVolatilityCalculator()
            logger.info("* 自主計算模塊已初始化（BS, Greeks, IV）")
        except ImportError as e:
            logger.warning(f"! 自主計算模塊不可用: {e}，降級策略將受限")
            self.bs_calculator = None
            self.greeks_calculator = None
            self.iv_calculator = None

        self.initialization_status = self._initialize_clients(
            ibkr_client,
            initialize_optional_clients=self.initialize_optional_clients,
        )
        logger.info("DataFetcher已初始化")

    def reset_runtime_caches(self) -> None:
        """Reset per-analysis memoized payloads to avoid cross-run staleness."""
        self._runtime_stock_info_cache = {}
        self._runtime_finviz_fundamentals_cache = {}
        self._runtime_option_chain_cache = {}
        self._runtime_historical_cache = {}
        # Remember invalid/empty historical responses for this analysis run.
        # Without a negative cache, a malformed provider payload is retried on
        # every helper call even though the logical request key is identical.
        self._runtime_historical_invalid_cache = set()
        self._runtime_expiration_cache = {}
        self._runtime_candles_cache = {}
        self._runtime_earnings_calendar_cache = {}
        self._runtime_risk_free_cache = {}
        self._runtime_dividend_yield_cache = {}
        self._runtime_discrete_dividends_cache = {}
        self._runtime_discrete_dividend_sources = {}
        self._runtime_option_curve_cache = {}
        self._runtime_vix_cache = {}
        self._dividend_events_by_ticker = {}
        self._runtime_historical_iv_cache = {}
        self._runtime_cache_written_at = {}
        self._runtime_fetch_ledger = {}
        self._runtime_quote_source_observations = []
        self._yfinance_payload_cache = {}

    @staticmethod
    def _provider_timestamp(value: Any) -> Optional[Any]:
        """Return a provider timestamp candidate without using local time."""
        if value in (None, ""):
            return None
        return value

    def _stamp_market_payload(
        self,
        payload: Dict[str, Any],
        *,
        source_timestamp: Any = None,
        observed_at: Any = None,
        allow_observation_only: bool = False,
    ) -> Dict[str, Any]:
        return stamp_payload(
            payload,
            source_timestamp=source_timestamp,
            observed_at=observed_at,
            max_age_seconds=getattr(settings, 'MAX_REALTIME_AGE_SECONDS', 900),
            allow_observation_only=allow_observation_only,
        )

    def _enforce_stock_quote_freshness(self, stock_info: Dict[str, Any]) -> Dict[str, Any]:
        """Mark or remove an underlying price that cannot meet the 15m rule."""
        payload = dict(stock_info or {})
        source = str(
            payload.get('current_price_source')
            or payload.get('price_data_source')
            or payload.get('data_source')
            or ''
        ).lower()
        market_data_type = payload.get('market_data_type')
        live_ibkr_observation = (
            source.startswith('ibkr')
            and market_data_type in (1, '1', 'Live', 'live')
            and payload.get('price_is_previous_close') is not True
        )
        payload = self._stamp_market_payload(
            payload,
            source_timestamp=(
                payload.get('source_timestamp')
                or payload.get('quote_source_timestamp')
                or payload.get('regularMarketTime')
                or payload.get('regularMarketTimestamp')
            ),
            observed_at=payload.get('quote_observed_at') or payload.get('observed_at'),
            allow_observation_only=live_ibkr_observation,
        )
        eligible = is_usable_realtime(payload, allow_observation_only=live_ibkr_observation)
        payload['realtime_eligible'] = payload.get('freshness') == 'fresh'
        payload['quote_usable_for_execution'] = eligible
        if not eligible:
            warning = {
                'unknown': 'quote_timestamp_unknown',
                'invalid': 'quote_timestamp_invalid',
                'stale': 'quote_timestamp_outside_900_seconds',
            }
            payload['quote_freshness_warning'] = warning.get(
                payload.get('freshness'), 'quote_timestamp_unverified'
            )
        return payload

    @staticmethod
    def _finviz_enabled() -> bool:
        return bool(getattr(settings, 'ENABLE_FINVIZ', False))

    def _record_runtime_fetch(self, key: str, *, event: str, source: str = None,
                              refresh_reason: str = None) -> None:
        """Record cache/provider activity for the current analysis run."""
        ledger = getattr(self, '_runtime_fetch_ledger', None)
        if ledger is None:
            ledger = {}
            self._runtime_fetch_ledger = ledger
        entry = ledger.setdefault(
            str(key), {'fetch_count': 0, 'cache_hit_count': 0, 'events': []}
        )
        if event == 'fetch':
            entry['fetch_count'] += 1
        elif event == 'cache_hit':
            entry['cache_hit_count'] += 1
        payload = {'event': event}
        if source:
            payload['source'] = str(source)
        if refresh_reason:
            payload['refresh_reason'] = str(refresh_reason)
        entry['events'].append(payload)

    def get_runtime_fetch_ledger(self) -> Dict[str, Any]:
        """Return an isolated fetch ledger for reports and snapshots."""
        return copy.deepcopy(getattr(self, '_runtime_fetch_ledger', {}))

    def _record_quote_source_observation(
        self,
        ticker: str,
        provider: str,
        price: Any,
        *,
        source_timestamp: Any = None,
        observed_at: Any = None,
        freshness: str = None,
        realtime_eligible: bool = None,
        quote_usable_for_execution: bool = None,
        market_data_type: Any = None,
        rejection_reason: str = None,
    ) -> Dict[str, Any]:
        """Keep the actual provider quote and its freshness decision for audits."""
        numeric_price = self._to_finite_number(price, default=None)
        observation = {
            'ticker': str(ticker or '').upper(),
            'provider': str(provider or 'unknown'),
            'price': numeric_price,
            'source_timestamp': copy.deepcopy(source_timestamp),
            'observed_at': copy.deepcopy(observed_at),
            'source_timestamp_status': (
                'available' if source_timestamp not in (None, '') else 'unavailable'
            ),
            'freshness': freshness or 'unknown',
            'realtime_eligible': realtime_eligible,
            'quote_usable_for_execution': quote_usable_for_execution,
            'market_data_type': market_data_type,
            'rejection_reason': rejection_reason,
        }
        ledger = getattr(self, '_runtime_quote_source_observations', None)
        if ledger is None:
            ledger = []
            self._runtime_quote_source_observations = ledger
        ledger.append(observation)
        return copy.deepcopy(observation)

    def get_runtime_quote_source_observations(self) -> list:
        """Return provider quote observations without exposing mutable state."""
        return copy.deepcopy(getattr(self, '_runtime_quote_source_observations', []))

    @staticmethod
    def _clone_runtime_payload(payload):
        """Return an isolated copy so callers cannot mutate cached state."""
        if isinstance(payload, pd.DataFrame):
            return payload.copy(deep=True)
        if isinstance(payload, dict):
            return {
                key: DataFetcher._clone_runtime_payload(value)
                for key, value in payload.items()
            }
        if isinstance(payload, list):
            return [DataFetcher._clone_runtime_payload(value) for value in payload]
        return copy.deepcopy(payload)

    _SESSION_SCOPED_CACHES = frozenset({
        '_runtime_stock_info_cache',
        '_runtime_option_chain_cache',
        '_runtime_option_curve_cache',
        '_runtime_expiration_cache',
        '_runtime_historical_cache',
        '_runtime_candles_cache',
        '_runtime_historical_iv_cache',
    })

    _RUNTIME_CACHE_TTL_DEFAULTS = {
        '_runtime_stock_info_cache': ('CACHE_DURATION_STOCK_INFO', 300),
        '_runtime_option_chain_cache': ('CACHE_DURATION_OPTION_CHAIN', 60),
        '_runtime_option_curve_cache': ('CACHE_DURATION_OPTION_CHAIN', 60),
        '_runtime_expiration_cache': ('CACHE_DURATION_OPTION_CHAIN', 60),
        '_runtime_historical_cache': ('CACHE_DURATION_HISTORICAL', 3600),
        '_runtime_candles_cache': ('CACHE_DURATION_HISTORICAL', 900),
        '_runtime_historical_iv_cache': ('CACHE_DURATION_HISTORICAL', 3600),
        '_runtime_dividend_yield_cache': ('CACHE_DURATION_HISTORICAL', 3600),
        '_runtime_discrete_dividends_cache': ('CACHE_DURATION_HISTORICAL', 3600),
        '_runtime_earnings_calendar_cache': ('CACHE_DURATION_HISTORICAL', 3600),
        '_runtime_risk_free_cache': ('CACHE_DURATION_HISTORICAL', 3600),
        '_runtime_vix_cache': ('CACHE_DURATION_MACRO', 300),
        '_runtime_finviz_fundamentals_cache': ('CACHE_DURATION_FUNDAMENTALS', 3600),
    }

    def _runtime_session_cache_scope(self):
        client = getattr(self, 'ibkr_client', None)
        mode = getattr(client, 'mode', None) if client is not None else None
        account_id = getattr(client, 'account_id', None) if client is not None else None
        mdt = getattr(client, 'market_data_type', None) if client is not None else None
        if mode is None and account_id is None and mdt is None:
            return None
        return (
            str(mode).lower() if mode is not None else None,
            str(account_id).strip() if account_id else None,
            int(mdt) if isinstance(mdt, int) else mdt,
        )

    def _effective_runtime_cache_key(self, cache_name: str, cache_key):
        if cache_name in self._SESSION_SCOPED_CACHES:
            scope = self._runtime_session_cache_scope()
            if scope is not None:
                return (cache_key, ('session_scope', *scope))
        return cache_key

    def _get_runtime_cache_entry(self, cache_name: str, cache_key):
        cache = getattr(self, cache_name, None) or {}
        scoped_key = self._effective_runtime_cache_key(cache_name, cache_key)
        if scoped_key not in cache:
            return None
        written = getattr(self, '_runtime_cache_written_at', {}).get((cache_name, scoped_key))
        if written is not None:
            import time as _time
            setting_name, fallback_ttl = self._RUNTIME_CACHE_TTL_DEFAULTS.get(cache_name, (None, 900))
            raw_ttl = getattr(settings, setting_name, fallback_ttl) if setting_name else fallback_ttl
            ttl = max(0, int(raw_ttl))
            if _time.time() - written > ttl:
                cache.pop(scoped_key, None)
                getattr(self, '_runtime_cache_written_at', {}).pop((cache_name, scoped_key), None)
                return None
        self._record_runtime_fetch(
            f"{cache_name}:{cache_key}",
            event='cache_hit',
            source=(cache[scoped_key].get('data_source')
                    if isinstance(cache[scoped_key], dict) else None),
        )
        return self._clone_runtime_payload(cache[scoped_key])

    def _set_runtime_cache_entry(self, cache_name: str, cache_key, payload) -> None:
        if payload is None:
            return
        cache = getattr(self, cache_name, None)
        if cache is None:
            cache = {}
            setattr(self, cache_name, cache)
        scoped_key = self._effective_runtime_cache_key(cache_name, cache_key)
        cache[scoped_key] = self._clone_runtime_payload(payload)
        import time as _time
        written_at = getattr(self, '_runtime_cache_written_at', None)
        if written_at is None:
            written_at = self._runtime_cache_written_at = {}
        written_at[(cache_name, scoped_key)] = _time.time()

    def _cache_and_return_runtime_payload(
        self,
        cache_name: str,
        cache_key,
        payload,
        *,
        enabled: bool = True,
    ):
        if enabled and payload is not None:
            self._set_runtime_cache_entry(cache_name, cache_key, payload)
            self._record_runtime_fetch(
                f"{cache_name}:{cache_key}",
                event='fetch',
                source=(payload.get('data_source')
                        if isinstance(payload, dict) else None),
            )
            # Returning through _get_runtime_cache_entry() used to log the
            # just-fetched payload as a cache hit.  Return an isolated copy
            # directly; cache_hit should count only a later caller reusing it.
            return self._clone_runtime_payload(payload)
        return payload

    def _get_cached_finviz_fundamentals(self, ticker: str) -> Optional[Dict[str, Any]]:
        """Reuse Finviz fundamentals within the same analysis run."""
        if not self._finviz_enabled() or not getattr(self, 'finviz_scraper', None):
            return None

        ticker_key = str(ticker or '').upper()
        runtime_cache = getattr(self, '_runtime_finviz_fundamentals_cache', None)
        if runtime_cache is None:
            runtime_cache = {}
            self._runtime_finviz_fundamentals_cache = runtime_cache
        # Route hits through _get_runtime_cache_entry so TTL expiry is honored.
        if ticker_key in runtime_cache:
            cached = self._get_runtime_cache_entry(
                '_runtime_finviz_fundamentals_cache',
                ticker_key,
            )
            if cached is not None:
                logger.info("  使用 Finviz runtime cache...")
                return cached
            # If the cached entry itself is a None miss still inside TTL, keep returning None.
            scoped_key = self._effective_runtime_cache_key('_runtime_finviz_fundamentals_cache', ticker_key)
            if scoped_key in runtime_cache and runtime_cache.get(scoped_key) is None:
                return None

        fundamentals = self.finviz_scraper.get_stock_fundamentals(ticker)
        # Memoize both hits and misses with TTL timestamps in _runtime_cache_written_at.
        if fundamentals is None:
            scoped_key = self._effective_runtime_cache_key('_runtime_finviz_fundamentals_cache', ticker_key)
            runtime_cache[scoped_key] = None
            written_at = getattr(self, '_runtime_cache_written_at', None)
            if written_at is None:
                written_at = self._runtime_cache_written_at = {}
            written_at[('_runtime_finviz_fundamentals_cache', scoped_key)] = time.time()
            return None
        self._set_runtime_cache_entry(
            '_runtime_finviz_fundamentals_cache',
            ticker_key,
            fundamentals,
        )
        return self._clone_runtime_payload(fundamentals)

    def _initialize_clients(
        self,
        shared_ibkr_client=None,
        *,
        initialize_optional_clients: bool = True,
    ):
        """初始化各API客户端"""
        # Fix Bug 1.6: Initialize client_status dictionary to track initialization results
        self.client_status = {}

        try:
            # IBKR 客户端（如果启用）
            if self.use_ibkr:
                # 記錄 IBKR 配置狀態
                logger.info("=" * 50)
                logger.info("IBKR 初始化開始")
                logger.info(f"  IBKR_ENABLED (settings): {settings.IBKR_ENABLED}")
                logger.info(f"  IBKR_AVAILABLE (ib_insync 導入): {IBKR_AVAILABLE}")
                logger.info(f"  use_ibkr (最終決定): {self.use_ibkr}")

                if not IBKR_AVAILABLE:
                    error_msg = "ib_insync 模塊未安裝或導入失敗"
                    logger.error(f"x {error_msg}")
                    logger.info("  建議: pip install ib_insync")
                    self.client_status['ibkr'] = {'available': False, 'error': f'Import failed: {error_msg}'}
                    logger.info("=" * 50)
                elif self.ibkr_session_stated_by_user not in {'live', 'paper'}:
                    self.client_status['ibkr'] = {
                        'available': False,
                        'error': 'no_ibkr_mode_stated',
                    }
                    logger.warning('IBKR session not stated; refusing to accept or construct a client')
                    logger.info("=" * 50)
                elif shared_ibkr_client:
                     self.ibkr_client = shared_ibkr_client
                     try:
                         validate_ibkr_client_session(
                             shared_ibkr_client,
                             stated_mode=self.ibkr_session_stated_by_user,
                             expected_host=settings.IBKR_HOST,
                             expected_port=None,
                             expected_account_id=getattr(settings, 'IBKR_ACCOUNT_ID', None),
                             expected_client_id=(
                                 (getattr(shared_ibkr_client, 'session_statement', {}) or {}).get('client_id')
                                 or getattr(shared_ibkr_client, 'client_id', None)
                             ),
                         )
                     except (TypeError, ValueError) as exc:
                         self.ibkr_client = None
                         self.client_status['ibkr'] = {
                             'available': False,
                             'error': f'shared_client_session_mismatch:{exc}',
                         }
                         logger.error("IBKR shared client session mismatch: %s", exc)
                         logger.info("=" * 50)
                         return self.client_status
                     logger.info("* 使用共享的 IBKR 客户端")
                     # Test connection
                     if hasattr(shared_ibkr_client, '_test_connection'):
                         if shared_ibkr_client._test_connection():
                             actual_client_id = getattr(shared_ibkr_client, 'client_id', 'unknown')
                             logger.info(f"  ✓ 共享連接已驗證 (Client ID: {actual_client_id})")
                             self.client_status['ibkr'] = {'available': True, 'error': None, 'client_id': actual_client_id}
                         else:
                             self.client_status['ibkr'] = {'available': False, 'error': 'Connection test failed'}
                     else:
                         # Fallback for older clients without _test_connection
                         is_conn = shared_ibkr_client.is_connected() if hasattr(shared_ibkr_client, 'is_connected') else shared_ibkr_client.connected
                         actual_client_id = getattr(shared_ibkr_client, 'client_id', 'unknown')
                         self.client_status['ibkr'] = {'available': is_conn, 'error': None if is_conn else 'Not connected', 'client_id': actual_client_id}
                     logger.info("=" * 50)
                else:
                    try:
                        target = validate_ibkr_session_target(
                            mode=self.ibkr_session_stated_by_user,
                            host=settings.IBKR_HOST,
                        )

                        logger.info(f"  連接參數:")
                        logger.info(f"    主機: {target['host']}")
                        logger.info(f"    端口: {target['port']} ({target['mode_label']})")
                        logger.info(f"    Client ID: {settings.IBKR_CLIENT_ID}")
                        logger.info(f"    模式: {target['mode']}")

                        self.ibkr_client = IBKRClient(
                            host=target['host'],
                            port=target['port'],
                            client_id=settings.IBKR_CLIENT_ID,
                            mode=target['mode'],
                            tick_tag_categories=[
                                item.strip() for item in str(
                                    settings.IBKR_TICK_TAG_CATEGORIES
                                ).split(',') if item.strip()
                            ],
                        )

                        # 尝试连接（不强制，失败时使用降级方案）
                        if self.ibkr_client.connect():
                            actual_client_id = self.ibkr_client.client_id
                            if actual_client_id != settings.IBKR_CLIENT_ID:
                                logger.warning(f"  ! Client ID 已自動調整: {settings.IBKR_CLIENT_ID} → {actual_client_id}")
                            logger.info(f"* IBKR 客户端已初始化并连接 (Client ID: {actual_client_id})")
                            self.client_status['ibkr'] = {'available': True, 'error': None, 'client_id': actual_client_id}
                        else:
                            error_msg = self.ibkr_client.last_error if hasattr(self.ibkr_client, 'last_error') and self.ibkr_client.last_error else 'Unknown error'
                            logger.warning(f"! IBKR 客户端初始化但未连接: {error_msg}")
                            logger.warning("  將使用降級方案 (Yahoo Finance)")
                            logger.info("  可能原因:")
                            logger.info("    1. IBKR Gateway 未運行")
                            logger.info("    2. 端口配置錯誤")
                            logger.info("    3. Client ID 衝突（已嘗試自動切換）")
                            logger.info("    4. 網絡連接問題")
                            self.client_status['ibkr'] = {'available': False, 'error': f'Connection failed: {error_msg}'}
                    except Exception as e:
                        error_msg = str(e)
                        error_type = type(e).__name__

                        logger.error(f"x IBKR 初始化失败: {error_type} - {error_msg}")

                        # 根據錯誤類型提供具體建議
                        if 'ConnectionRefusedError' in error_type or 'refused' in error_msg.lower():
                            _ibkr_port_display = (
                                target.get('port', settings.IBKR_PORT)
                                if 'target' in locals() and isinstance(target, dict)
                                else settings.IBKR_PORT
                            )
                            logger.info("  診斷建議:")
                            logger.info("    1. 確認 IBKR Gateway 正在運行")
                            logger.info(f"    2. 檢查端口配置是否正確 (當前: {_ibkr_port_display})")
                            logger.info("    3. 檢查防火牆設置")
                        elif 'TimeoutError' in error_type or 'timeout' in error_msg.lower():
                            logger.info("  診斷建議:")
                            logger.info("    1. 檢查網絡連接")
                            logger.info("    2. 增加連接超時時間")
                            logger.info("    3. 確認 IBKR Gateway 響應正常")
                        elif 'clientId' in error_msg.lower() and 'already in use' in error_msg.lower():
                            logger.info("  診斷建議:")
                            logger.info("    1. Client ID 衝突（系統已嘗試自動切換）")
                            logger.info("    2. 關閉其他使用相同 Client ID 的程序")
                            logger.info("    3. 或修改 .env 中的 IBKR_CLIENT_ID")
                        else:
                            logger.info("  診斷建議:")
                            logger.info("    1. 檢查錯誤信息")
                            logger.info("    2. 確認 IBKR Gateway 配置正確")
                            logger.info("    3. 查看 IBKR Gateway 日誌")

                        logger.warning("  將使用降級方案 (Yahoo Finance)")
                        self._record_api_failure('ibkr', error_msg)
                        self.ibkr_client = None
                        self.client_status['ibkr'] = {'available': False, 'error': f'{error_type}: {error_msg}'}

                    logger.info("=" * 50)
            else:
                logger.info("=" * 50)
                logger.info("IBKR 未啟用")
                logger.info(f"  IBKR_ENABLED (settings): {settings.IBKR_ENABLED}")
                logger.info(f"  IBKR_AVAILABLE (ib_insync 導入): {IBKR_AVAILABLE}")
                logger.info("  將使用其他數據源 (Yahoo Finance)")
                logger.info("=" * 50)
                self.client_status['ibkr'] = {'available': False, 'error': 'Not enabled'}

            if not initialize_optional_clients:
                # The IBKR-only ranking path still keeps the local yfinance
                # module available as a last-resort reader for historical
                # candles, but does not construct optional API clients or
                # validate their credentials during startup.
                self.yahoo_v2_client = None
                self.yfinance_client = yf
                self.fred_client = None
                self.finnhub_client = None
                self.finviz_scraper = None
                self.rapidapi_client = None
                self.alpha_vantage_client = None
                self.massive_api_client = None
                for client_name in (
                    "yahoo", "fred", "finnhub", "finviz", "rapidapi",
                    "alpha_vantage", "massive_api",
                ):
                    self.client_status[client_name] = {
                        "available": False,
                        "error": "disabled_for_ibkr_read_only_scan",
                    }
                logger.info(
                    "i Optional data clients disabled for IBKR read-only scan; "
                    "no fallback credential validation requests will be made"
                )
                self._print_initialization_summary()
                return True

            # Yahoo Finance 客户端（優化版，支持 UA 輪換和智能重試）
            # Yahoo Finance 客户端（優化版，支持 UA 輪換和智能重試）
            if YAHOO_V2_AVAILABLE:
                try:
                    # 使用較長的延遲（12秒）避免 429 錯誤
                    yahoo_delay = max(self.request_delay, 12.0)
                    self.yahoo_v2_client = YahooFinanceV2Client(
                        request_delay=yahoo_delay,
                        max_retries=5  # 增加重試次數
                    )
                    logger.info(f"* Yahoo Finance 客户端已初始化（優化版，延遲: {yahoo_delay}s）")
                    self.client_status['yahoo'] = {'available': True, 'error': None}
                except Exception as e:
                    logger.warning(f"! Yahoo Finance 初始化失败: {e}")
                    self._record_api_failure('yahoo_v2', str(e))
                    self.yahoo_v2_client = None
                    self.client_status['yahoo'] = {'available': False, 'error': str(e)}
            else:
                self.client_status['yahoo'] = {'available': False, 'error': 'YahooFinanceV2Client not available'}

            # yfinance 作为降级方案
            self.yfinance_client = yf
            logger.info("* yfinance客户端已初始化（降级方案）")

            # FRED客户端
            if settings.FRED_API_KEY:
                try:
                    self.fred_client = Fred(api_key=settings.FRED_API_KEY)
                    logger.info("* FRED客户端已初始化")
                    # Validate API key by making a test request
                    self.client_status['fred'] = self._validate_fred_client()
                except Exception as e:
                    logger.warning(f"! FRED 初始化失败: {e}")
                    self._record_api_failure('FRED', str(e))
                    self.fred_client = None
                    self.client_status['fred'] = {'available': False, 'error': str(e)}
            else:
                logger.warning("! FRED_API_KEY未設置，FRED功能將不可用")
                self.client_status['fred'] = {'available': False, 'error': 'API key not configured'}

            # Finnhub客户端
            if settings.FINNHUB_API_KEY:
                try:
                    self.finnhub_client = finnhub.Client(api_key=settings.FINNHUB_API_KEY)
                    logger.info("* Finnhub客户端已初始化")
                    # Validate API key
                    self.client_status['finnhub'] = self._validate_finnhub_client()
                except Exception as e:
                    error_message = self._sanitize_log_message(str(e))
                    logger.warning(f"! Finnhub 初始化失败: {error_message}")
                    self._record_api_failure('finnhub', error_message)
                    self.finnhub_client = None
                    self.client_status['finnhub'] = {'available': False, 'error': error_message}
            else:
                logger.warning("! FINNHUB_API_KEY未設置，Finnhub功能將不可用")
                self.client_status['finnhub'] = {'available': False, 'error': 'API key not configured'}

            # Finviz is fundamentals/screening enrichment. It is enabled by
            # default and never participates in quote or option fallback.
            if self._finviz_enabled():
                try:
                    from data_layer.finviz_scraper import FinvizScraper
                    self.finviz_scraper = FinvizScraper(request_delay=self.request_delay)
                    logger.info("* Finviz enrichment scraper enabled")
                except Exception as e:
                    logger.warning(f"! Finviz initialization failed: {e}")
                    self._record_api_failure('Finviz', str(e))
                    self.finviz_scraper = None
            else:
                logger.info("i Finviz enrichment disabled by configuration")
                self.finviz_scraper = None

            # RapidAPI 客戶端（備用數據源）
            if settings.RAPIDAPI_KEY and settings.RAPIDAPI_HOST:
                try:
                    from data_layer.rapidapi_client import RapidAPIClient
                    self.rapidapi_client = RapidAPIClient(
                        api_key=settings.RAPIDAPI_KEY,
                        host=settings.RAPIDAPI_HOST,
                        request_delay=self.request_delay,
                        monthly_limit=500  # 免費版限制
                    )
                    logger.info("* RapidAPI 客戶端已初始化")
                except Exception as e:
                    logger.warning(f"! RapidAPI 初始化失敗: {e}")
                    self._record_api_failure('RapidAPI', str(e))
                    self.rapidapi_client = None
            else:
                logger.info("i RapidAPI 未配置，跳過初始化")
                self.rapidapi_client = None

            # Alpha Vantage 客戶端（技術指標 + 歷史數據）
            if settings.ALPHA_VANTAGE_API_KEY:
                try:
                    from data_layer.alpha_vantage_client import AlphaVantageClient
                    self.alpha_vantage_client = AlphaVantageClient(
                        api_key=settings.ALPHA_VANTAGE_API_KEY,
                        request_delay=12.0  # Alpha Vantage 免費版限制: 5次/分鐘
                    )
                    logger.info("* Alpha Vantage 客戶端已初始化（技術指標 + 歷史數據）")
                    self.client_status['alpha_vantage'] = {'available': True, 'error': None}
                except Exception as e:
                    logger.warning(f"! Alpha Vantage 初始化失敗: {e}")
                    self._record_api_failure('Alpha Vantage', str(e))
                    self.alpha_vantage_client = None
                    self.client_status['alpha_vantage'] = {'available': False, 'error': str(e)}
            else:
                logger.info("i Alpha Vantage 未配置，跳過初始化")
                self.alpha_vantage_client = None
                self.client_status['alpha_vantage'] = {'available': False, 'error': 'API key not configured'}

            # Massive API 客戶端（備用數據源）
            if settings.MASSIVE_API_KEY:
                try:
                    from data_layer.massive_api_client import MassiveAPIClient
                    self.massive_api_client = MassiveAPIClient(
                        api_key=settings.MASSIVE_API_KEY,
                        request_delay=1.0
                    )
                    logger.info("* Massive API 客戶端已初始化（備用數據源）")
                except Exception as e:
                    logger.warning(f"! Massive API 初始化失敗: {e}")
                    self._record_api_failure('Massive API', str(e))
                    self.massive_api_client = None
            else:
                logger.info("i Massive API 未配置，跳過初始化")
                self.massive_api_client = None

            # Fix Bug 1.6: Print initialization summary
            self._print_initialization_summary()

            return True
        except Exception as e:
            logger.error(f"x 客户端初始化失敗: {e}")
            return False

    def _validate_finnhub_client(self) -> Dict[str, Any]:
        """
        Validate Finnhub API client by testing API key

        Returns:
            Dict with 'available' (bool) and 'error' (str or None)
        """
        try:
            if not self.finnhub_client:
                return {'available': False, 'error': 'Client not initialized'}

            # Test API key with a simple quote request
            test_result = self.finnhub_client.quote('AAPL')

            if test_result and 'c' in test_result:
                return {'available': True, 'error': None}
            else:
                return {'available': False, 'error': 'Invalid API response'}
        except Exception as e:
            error_msg = str(e)
            if 'Invalid API key' in error_msg or '401' in error_msg or '403' in error_msg:
                return {'available': False, 'error': 'Invalid API Key'}
            else:
                return {'available': False, 'error': self._sanitize_log_message(f'Validation failed: {error_msg}')}

    def _validate_fred_client(self) -> Dict[str, Any]:
        """
        Validate FRED API client by testing API key

        Returns:
            Dict with 'available' (bool) and 'error' (str or None)
        """
        try:
            if not self.fred_client:
                return {'available': False, 'error': 'Client not initialized'}

            # Test API key with a simple series request
            test_result = self.fred_client.get_series('DGS10', limit=1)

            if test_result is not None and len(test_result) > 0:
                return {'available': True, 'error': None}
            else:
                return {'available': False, 'error': 'Invalid API response'}
        except Exception as e:
            error_msg = str(e)
            if 'Invalid API key' in error_msg or '400' in error_msg or '403' in error_msg:
                return {'available': False, 'error': 'Invalid API Key'}
            else:
                return {'available': False, 'error': f'Validation failed: {error_msg}'}

    def _print_initialization_summary(self):
        """
        Print API Client Initialization Summary to console

        Format:
        API Client Initialization Summary:
        ✓ IBKR Gateway (port resolved by mode: paper 4002 / live 4001 by default,
          overridable by IBKR_PORT_PAPER / IBKR_PORT_LIVE)
        ✗ Finnhub (Invalid API Key)
        ✓ Yahoo Finance
        """
        logger.info("=" * 80)
        logger.info("API Client Initialization Summary:")
        logger.info("=" * 80)

        for client_name, status in self.client_status.items():
            if status['available']:
                # Get additional info for IBKR
                if client_name == 'ibkr' and self.ibkr_client:
                    port = self.ibkr_client.port
                    logger.info(f"✓ {client_name.upper()} Gateway (port {port})")
                else:
                    logger.info(f"✓ {client_name.upper()}")
            else:
                error = status.get('error', 'Unknown error')
                logger.info(f"✗ {client_name.upper()} ({error})")

        logger.info("=" * 80)

    @staticmethod
    def _normalize_provider_label(source: Any) -> str:
        """Normalize provider labels so analytics/report JSON stays stable across cases."""
        label = str(source or '').strip()
        if not label:
            return 'Unknown'

        normalized = re.sub(r'[\s\-]+', '_', label).lower()
        aliases = {
            'alpha_vantage': 'Alpha Vantage',
            'bs_calculated': 'bs_calculated',
            'finviz': 'Finviz',
            'finnhub': 'Finnhub',
            'fred': 'FRED',
            'ibkr': 'IBKR',
            'ibkr_model': 'IBKR Model',
            'ibkr_snapshot': 'IBKR Snapshot',
            'ibkr_tick': 'IBKR Tick',
            'interactive_brokers': 'IBKR',
            'rapidapi': 'RapidAPI',
            'self_calculated': 'self_calculated',
            'yahoo': 'Yahoo Finance',
            'yahoo_finance': 'Yahoo Finance',
            'yahoo_v2': 'Yahoo V2',
            'yfinance': 'yfinance',
        }
        return aliases.get(normalized, label)

    def _record_api_failure(
        self,
        api_name: str,
        error_message: str,
        operation: str = None,
        request_url: str = None,
        request_params: Dict = None,
        response_status: int = None,
        stack_trace: str = None,
        error_type: str = None,
        data_type: str = None
    ):
        """
        記錄 API 故障（增強版）

        記錄完整的錯誤上下文信息，包括請求 URL、參數和響應狀態碼。
        同時實現錯誤日誌清理機制，限制每個 API 最多保留 100 條記錄，
        並清理超過 24 小時的舊記錄。

        參數:
            api_name: API 名稱 ('Finnhub', 'Yahoo V2', etc.)
            error_message: 錯誤消息
            operation: 操作名稱 ('get_earnings_calendar', etc.)
            request_url: 請求 URL（可選）
            request_params: 請求參數（可選）
            response_status: HTTP 響應狀態碼（可選）
            stack_trace: 錯誤堆棧（可選）
            error_type: 錯誤類型 ('ConnectionTimeout', '429', '403', etc.)
            data_type: 數據類型 ('stock_price', 'option_chain', 'earnings', etc.)

        Requirements: 5.3, 5.4, 7.1, 7.2, 7.3, 7.4
        """
        api_name = self._normalize_provider_label(api_name)
        if api_name not in self.api_failures:
            self.api_failures[api_name] = []

        # 構建詳細的錯誤記錄
        sanitized_message = self._sanitize_log_message(error_message)
        error_record = {
            'timestamp': datetime.now().isoformat(),
            'error_message': sanitized_message,
            'error': sanitized_message  # 保留向後兼容性
        }

        # 添加錯誤類型（如果未提供，嘗試從錯誤消息推斷）
        if error_type:
            error_record['error_type'] = error_type
        elif response_status:
            error_record['error_type'] = f'HTTP_{response_status}'
        else:
            # 嘗試從錯誤消息推斷錯誤類型
            error_lower = error_message.lower()
            if 'timeout' in error_lower or 'timed out' in error_lower:
                error_record['error_type'] = 'ConnectionTimeout'
            elif 'connection' in error_lower:
                error_record['error_type'] = 'ConnectionError'
            elif 'rate limit' in error_lower or '429' in error_message:
                error_record['error_type'] = 'RateLimitError'
            elif 'forbidden' in error_lower or '403' in error_message:
                error_record['error_type'] = 'ForbiddenError'
            elif 'not found' in error_lower or '404' in error_message:
                error_record['error_type'] = 'NotFoundError'
            else:
                error_record['error_type'] = 'UnknownError'

        # 添加數據類型
        if data_type:
            error_record['data_type'] = data_type

        # 添加可選的上下文信息
        if operation:
            error_record['operation'] = operation
        if request_url:
            # 清理敏感信息（API Keys）
            error_record['request_url'] = self._sanitize_url(request_url)
        if request_params:
            # 清理敏感信息
            error_record['request_params'] = self._sanitize_params(request_params)
        if response_status:
            error_record['response_status'] = response_status
            error_record['http_status'] = response_status  # 添加 http_status 別名
        if stack_trace:
            stack_trace = self._sanitize_log_message(stack_trace)
            error_record['stack_trace'] = stack_trace[:2000]

        self.api_failures[api_name].append(error_record)

        # 錯誤日誌清理機制
        self._cleanup_api_failure_records(api_name)

        # 記錄日誌（使用結構化格式）
        log_parts = [f"API 故障: {api_name}"]
        if operation:
            log_parts.append(f"操作: {operation}")
        if data_type:
            log_parts.append(f"數據類型: {data_type}")
        log_parts.append(f"錯誤: {sanitized_message}")
        if error_type:
            log_parts.append(f"類型: {error_type}")
        if response_status:
            log_parts.append(f"狀態碼: {response_status}")

        logger.warning(" | ".join(log_parts))

        if stack_trace:
            logger.debug(f"堆棧信息: {stack_trace[:500]}...")

    def _check_data_completeness(self, data: Dict[str, Any], required_fields: List[str]) -> Dict[str, Any]:
        """
        Task 19.1: Check data completeness and identify missing fields with reasons

        Parameters:
            data: Data dictionary to check
            required_fields: List of required field names

        Returns:
            dict: {
                'complete': bool,
                'missing_fields': List[str],
                'missing_reasons': Dict[str, str],
                'completeness_percentage': float
            }
        """
        missing_fields = []
        missing_reasons = {}

        for field in required_fields:
            if field not in data or data[field] is None or data[field] == 'N/A':
                missing_fields.append(field)
                # Get reason for missing field
                reason = self._get_missing_reason(field)
                missing_reasons[field] = reason
                logger.warning(f"Missing {field}: {reason}")

        completeness_percentage = ((len(required_fields) - len(missing_fields)) / len(required_fields)) * 100

        return {
            'complete': len(missing_fields) == 0,
            'missing_fields': missing_fields,
            'missing_reasons': missing_reasons,
            'completeness_percentage': completeness_percentage
        }

    def _get_missing_reason(self, field: str) -> str:
        """
        Task 19.1: Determine the reason why a field is missing

        Parameters:
            field: Field name

        Returns:
            str: Reason for missing field
        """
        # Check API failures for this field
        field_to_api_mapping = {
            'eps': ['Finnhub', 'Alpha Vantage', 'Yahoo Finance'],
            'dividend': ['Yahoo Finance', 'Alpha Vantage'],
            'risk_free_rate': ['FRED'],
            'vix': ['Yahoo Finance', 'CBOE'],
            'iv': ['IBKR', 'Yahoo Finance'],
            'greeks': ['IBKR'],
            'beta': ['Finnhub', 'Yahoo Finance'],
            'market_cap': ['Finnhub', 'Yahoo Finance'],
            'pe_ratio': ['Finnhub', 'Yahoo Finance'],
            'forward_pe': ['Finnhub', 'Yahoo Finance']
        }

        potential_sources = field_to_api_mapping.get(field, [])

        # Check if any of the potential sources failed
        failed_sources = []
        for source in potential_sources:
            if source in self.api_failures and len(self.api_failures[source]) > 0:
                # Get the most recent error
                recent_error = self.api_failures[source][-1]
                error_msg = recent_error.get('error', 'Unknown error')
                failed_sources.append(f"{source} ({error_msg})")

        if failed_sources:
            return f"All sources failed: {', '.join(failed_sources)}"
        elif not potential_sources:
            return "No data source configured for this field"
        else:
            return f"Data not available from {', '.join(potential_sources)}"

    def format_field_with_reason(self, field_name: str, value: Any, data_source: str = None) -> str:
        """
        Task 19.2: Format a field with failure reason annotation or data source

        Parameters:
            field_name: Name of the field
            value: Field value
            data_source: Data source name (if available)

        Returns:
            str: Formatted field string with annotation

        Examples:
            - "EPS: $2.50 (Source: Finnhub)"
            - "EPS: N/A (IBKR connection failed, Finnhub API key invalid)"
            - "VIX: N/A (All sources failed: IBKR timeout, Yahoo 429 error)"
        """
        if value is None or value == 'N/A' or (isinstance(value, str) and value.strip() == ''):
            # Field is missing, add failure reason
            reason = self._get_missing_reason(field_name)
            return f"{field_name}: N/A ({reason})"
        else:
            # Field has value, add data source if available
            if data_source:
                return f"{field_name}: {value} (Source: {data_source})"
            else:
                return f"{field_name}: {value}"

    def _cleanup_api_failure_records(self, api_name: str):
        """
        清理 API 故障記錄

        限制每個 API 最多保留 100 條記錄，並清理超過 24 小時的舊記錄。

        參數:
            api_name: API 名稱

        Requirements: 7.1, 7.2
        """
        if api_name not in self.api_failures:
            return

        records = self.api_failures[api_name]

        # 限制: 每個 API 最多保留 100 條記錄
        max_records = getattr(settings, 'MAX_API_FAILURE_RECORDS', 100)
        if len(records) > max_records:
            self.api_failures[api_name] = records[-max_records:]
            logger.debug(f"清理 {api_name} 故障記錄，保留最近 {max_records} 條")

        # 清理超過 24 小時的記錄
        retention_hours = getattr(settings, 'API_FAILURE_RETENTION_HOURS', 24)
        cutoff_time = datetime.now() - timedelta(hours=retention_hours)

        original_count = len(self.api_failures[api_name])
        self.api_failures[api_name] = [
            record for record in self.api_failures[api_name]
            if self._parse_timestamp(record.get('timestamp', '')) > cutoff_time
        ]

        cleaned_count = original_count - len(self.api_failures[api_name])
        if cleaned_count > 0:
            logger.debug(f"清理 {api_name} 過期故障記錄: {cleaned_count} 條")

    def _parse_timestamp(self, timestamp_str: str) -> datetime:
        """
        解析時間戳字符串

        參數:
            timestamp_str: ISO 格式的時間戳字符串

        返回:
            datetime 對象，解析失敗時返回最小時間
        """
        try:
            return datetime.fromisoformat(timestamp_str)
        except (ValueError, TypeError):
            return datetime.min

    def _sanitize_url(self, url: str) -> str:
        """遮蔽請求網址中的憑證。"""
        return self._sanitize_log_message(url)

    def _sanitize_params(self, params: Dict) -> Dict:
        """
        清理參數中的敏感信息

        參數:
            params: 原始參數字典

        返回:
            清理後的參數字典
        """
        if not params:
            return params

        sensitive_keys = ['api_key', 'apikey', 'token', 'key', 'secret', 'password']
        result = params.copy()

        for key in result:
            if any(sensitive in key.lower() for sensitive in sensitive_keys):
                result[key] = '***'
            elif isinstance(result[key], str):
                result[key] = self._sanitize_log_message(result[key])

        return result

    def _sanitize_log_message(self, message: str) -> str:
        """保存 API 診斷前套用與日誌相同的憑證遮蔽。"""
        return _sensitive_filter._sanitize_message(message)

    def _validate_ticker(self, ticker: str) -> bool:
        """
        驗證股票代碼格式

        確保股票代碼符合有效格式，防止注入攻擊和無效請求。

        有效格式:
        - 1-10 個字符
        - 只允許大寫字母、數字、點號(.)和連字符(-)
        - 例如: AAPL, BRK.B, BRK-A, GOOGL

        參數:
            ticker: 股票代碼

        返回:
            bool: 是否為有效的股票代碼

        Requirements: Security Considerations
        """
        if not ticker:
            logger.warning("股票代碼為空")
            return False

        import re

        # 轉換為大寫
        ticker_upper = ticker.upper().strip()

        # 驗證長度
        if len(ticker_upper) < 1 or len(ticker_upper) > 10:
            logger.warning(f"股票代碼長度無效: {len(ticker_upper)} (應為 1-10)")
            return False

        # 驗證格式: 只允許字母、數字、點號和連字符
        pattern = r'^[A-Z0-9.\-]{1,10}$'
        if not re.match(pattern, ticker_upper):
            logger.warning(f"股票代碼格式無效: {ticker_upper}")
            return False

        # 不允許以點號或連字符開頭或結尾
        if ticker_upper.startswith('.') or ticker_upper.startswith('-'):
            logger.warning(f"股票代碼不能以特殊字符開頭: {ticker_upper}")
            return False

        if ticker_upper.endswith('.') or ticker_upper.endswith('-'):
            logger.warning(f"股票代碼不能以特殊字符結尾: {ticker_upper}")
            return False

        return True

    def _normalize_ticker(self, ticker: str) -> Optional[str]:
        """
        標準化股票代碼

        將股票代碼轉換為標準格式（大寫、去除空白）。
        如果代碼無效，返回 None。

        參數:
            ticker: 原始股票代碼

        返回:
            str: 標準化後的股票代碼，無效時返回 None

        Requirements: Security Considerations
        """
        if not ticker:
            return None

        normalized = ticker.upper().strip()

        if self._validate_ticker(normalized):
            return normalized

        return None

    def _handle_api_failure(
        self,
        api_name: str,
        operation: str,
        error: Exception,
        request_url: str = None,
        request_params: Dict = None,
        response_status: int = None
    ) -> None:
        """
        統一的 API 失敗處理

        提供統一的錯誤處理接口，自動提取錯誤類型、消息和堆棧信息，
        並調用 _record_api_failure 記錄詳細的錯誤上下文。

        參數:
            api_name: API 名稱 ('Finnhub', 'Yahoo V2', etc.)
            operation: 操作名稱 ('get_earnings_calendar', etc.)
            error: 異常對象
            request_url: 請求 URL（可選）
            request_params: 請求參數（可選）
            response_status: HTTP 響應狀態碼（可選）

        Requirements: 5.3, 5.4, 7.1, 7.2, 7.3, 7.4
        """
        # 提取錯誤信息
        error_type = type(error).__name__
        error_message = self._sanitize_log_message(str(error))
        stack_trace = self._sanitize_log_message(traceback.format_exc())

        # 構建完整的錯誤消息
        full_error_message = f"{operation}: [{error_type}] {error_message}"

        # 記錄 API 故障
        self._record_api_failure(
            api_name=api_name,
            error_message=full_error_message,
            operation=operation,
            request_url=request_url,
            request_params=request_params,
            response_status=response_status,
            stack_trace=stack_trace
        )

        # 記錄詳細的錯誤日誌
        logger.error(f"✗ {api_name} {operation} 失敗: [{error_type}] {error_message}")
        logger.debug(f"完整堆棧信息:\n{stack_trace}")

    def cleanup_all_api_failure_records(self):
        """
        清理所有 API 的故障記錄

        遍歷所有 API 並執行清理操作。
        """
        for api_name in list(self.api_failures.keys()):
            self._cleanup_api_failure_records(api_name)

        logger.info("已清理所有 API 故障記錄")

    def get_api_failure_summary(self) -> Dict[str, Any]:
        """
        獲取 API 故障摘要

        返回:
            dict: 包含各 API 故障統計的摘要
                - total_failures: 總故障次數
                - by_source: 按來源分類的故障統計
                - by_error_type: 按錯誤類型分類的故障統計
                - recent_failures: 最近的故障記錄（每個來源最多5條）
        """
        total_failures = 0
        by_source = {}
        by_error_type = {}
        recent_failures = []

        for api_name, records in self.api_failures.items():
            if not records:
                continue

            # 統計該來源的故障次數
            source_count = len(records)
            total_failures += source_count
            by_source[api_name] = source_count

            # 統計錯誤類型
            for record in records:
                error_type = record.get('error_type', 'Unknown')
                by_error_type[error_type] = by_error_type.get(error_type, 0) + 1

            # 收集最近的故障（每個來源最多5條）
            recent_records = records[-5:] if len(records) > 5 else records
            for record in recent_records:
                recent_failures.append({
                    'source': api_name,
                    'timestamp': record.get('timestamp'),
                    'error_type': record.get('error_type', 'Unknown'),
                    'error_message': record.get('error_message', ''),
                    'operation': record.get('operation', 'unknown'),
                    'response_status': record.get('response_status')
                })

        # 按時間戳排序最近的故障（最新的在前）
        recent_failures.sort(key=lambda x: x.get('timestamp', ''), reverse=True)

        summary = {
            'total_failures': total_failures,
            'by_source': by_source,
            'by_error_type': by_error_type,
            'recent_failures': recent_failures[:25]  # 限制最多返回25條最近的故障
        }

        return summary

    def execute_module(
        self,
        module_name: str,
        module_func: callable,
        required_data: List[str] = None,
        *args,
        **kwargs
    ) -> Any:
        """
        執行模塊並追蹤狀態（Task 20.1）

        這是一個包裝方法，用於執行分析模塊並記錄執行狀態。
        在執行前檢查所需數據是否可用，執行後記錄成功或失敗狀態。

        參數:
            module_name: 模塊名稱（用於狀態追蹤）
            module_func: 要執行的模塊函數
            required_data: 所需數據字段列表（可選）
            *args, **kwargs: 傳遞給模塊函數的參數

        返回:
            模塊函數的返回值，如果跳過或失敗則返回 None

        Requirements: 1.7, 2.7
        """
        # 檢查所需數據
        if required_data:
            missing_data = []
            for field in required_data:
                # 檢查 kwargs 中是否有該字段且不為 None
                if field in kwargs:
                    value = kwargs[field]
                    if value is None or (isinstance(value, (int, float)) and pd.isna(value)):
                        missing_data.append(field)
                else:
                    missing_data.append(field)

            if missing_data:
                reason = f"Missing required data: {', '.join(missing_data)}"
                self.module_status[module_name] = {
                    'status': 'skipped',
                    'reason': reason
                }
                logger.info(f"Module {module_name} skipped: {reason}")
                return None

        # 執行模塊
        try:
            result = module_func(*args, **kwargs)
            self.module_status[module_name] = {
                'status': 'success',
                'reason': None
            }
            logger.info(f"Module {module_name} success")
            return result
        except Exception as e:
            error_type = type(e).__name__
            error_message = str(e)
            reason = f"{error_type}: {error_message}"
            self.module_status[module_name] = {
                'status': 'failed',
                'reason': reason
            }
            logger.error(f"Module {module_name} failed: {reason}")
            return None

    def get_module_execution_summary(self) -> Dict[str, Any]:
        """
        獲取模塊執行摘要（Task 20.2）

        返回:
            dict: 包含模塊執行統計的摘要
                - total_modules: 總模塊數
                - successful: 成功執行的模塊數
                - skipped: 跳過的模塊數
                - failed: 失敗的模塊數
                - modules: 各模塊的詳細狀態

        Requirements: 1.7, 2.7
        """
        total_modules = len(self.module_status)
        successful = sum(1 for m in self.module_status.values() if m['status'] == 'success')
        skipped = sum(1 for m in self.module_status.values() if m['status'] == 'skipped')
        failed = sum(1 for m in self.module_status.values() if m['status'] == 'failed')

        summary = {
            'total_modules': total_modules,
            'successful': successful,
            'skipped': skipped,
            'failed': failed,
            'modules': self.module_status.copy()
        }

        return summary

    def _adjust_delay_on_rate_limit(self):
        """
        在遇到速率限制時調整延遲（Task 22.1）

        當收到 429 錯誤時，將當前延遲加倍（最大 30 秒）。
        記錄速率限制事件以供報告使用。

        Requirements: 1.13, 2.13
        """
        old_delay = self.current_delay
        self.current_delay = min(self.current_delay * 2, self.max_delay)

        # 記錄速率限制事件
        event = {
            'timestamp': datetime.now().isoformat(),
            'old_delay': old_delay,
            'new_delay': self.current_delay
        }
        self.rate_limit_events.append(event)

        # 清理超過 24 小時的舊事件
        cutoff_time = datetime.now() - timedelta(hours=24)
        self.rate_limit_events = [
            e for e in self.rate_limit_events
            if datetime.fromisoformat(e['timestamp']) > cutoff_time
        ]

        logger.info(f"Rate limit hit, increasing delay to {self.current_delay}s")

    def _reset_delay_on_success(self):
        """
        在請求成功時逐漸降低延遲（Task 22.1）

        當請求成功時，將當前延遲乘以 0.8（最小為基礎延遲）。
        這允許系統在速率限制解除後逐漸恢復到正常速度。

        Requirements: 1.13, 2.13
        """
        old_delay = self.current_delay
        self.current_delay = max(self.current_delay * 0.8, self.min_delay)

        if old_delay != self.current_delay:
            logger.info(f"Request successful, decreasing delay to {self.current_delay}s")

    def get_rate_limit_summary(self) -> Dict[str, Any]:
        """
        獲取速率限制摘要（Task 22.2）

        返回:
            dict: 包含速率限制統計的摘要
                - current_delay: 當前延遲（秒）
                - base_delay: 基礎延遲（秒）
                - rate_limit_events_count: 24小時內的速率限制事件數
                - last_event: 最近的速率限制事件
                - events: 所有速率限制事件列表

        Requirements: 1.13, 2.13
        """
        last_event = self.rate_limit_events[-1] if self.rate_limit_events else None

        summary = {
            'current_delay': self.current_delay,
            'base_delay': self.base_delay,
            'rate_limit_events_count': len(self.rate_limit_events),
            'last_event': last_event,
            'events': self.rate_limit_events.copy()
        }

        return summary

    def _optimize_dataframe_memory(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        優化 DataFrame 內存使用
        - 將 float64 轉換為 float32（在精度允許的情況下）
        - 使用 categorical 類型處理重複字符串值
        - 跳過包含 unhashable 類型（dict, list, set）的列
        """
        if df.empty:
            return df

        # 轉換數值列為 float32
        float_cols = df.select_dtypes(include=['float64']).columns
        for col in float_cols:
            # 檢查是否可以安全轉換為 float32
            # 只轉換不會損失精度的列
            try:
                df[col] = df[col].astype('float32')
            except (ValueError, OverflowError):
                # 如果轉換失敗，保持原樣
                pass

        # 轉換重複字符串為 categorical
        object_cols = df.select_dtypes(include=['object']).columns
        for col in object_cols:
            try:
                # 檢查列是否包含 unhashable 類型（dict, list, set）
                sample_value = df[col].dropna().iloc[0] if not df[col].dropna().empty else None
                if sample_value is not None and isinstance(sample_value, (dict, list, set)):
                    logger.debug(f"跳過優化列 '{col}'：包含 unhashable 類型 {type(sample_value).__name__}")
                    continue

                # 只有當唯一值數量少於總行數的 50% 時才轉換
                if df[col].nunique() < len(df) * 0.5:
                    try:
                        df[col] = df[col].astype('category')
                    except (ValueError, TypeError):
                        pass
            except (TypeError, KeyError, IndexError):
                # 處理邊緣情況：空列、nunique() 失敗等
                logger.debug(f"跳過優化列 '{col}'：發生錯誤")
                continue

        return df

    def _safe_int(self, value, default=0):
        """安全地將值轉換為整數"""
        try:
            if pd.isna(value):
                return default
            return int(value)
        except (ValueError, TypeError):
            return default

    def _ensure_yfinance_cache(self):
        if not hasattr(self, '_yfinance_cache_ttl_seconds') or self._yfinance_cache_ttl_seconds is None:
            self._yfinance_cache_ttl_seconds = 300
        if not hasattr(self, '_yfinance_ticker_cache') or self._yfinance_ticker_cache is None:
            self._yfinance_ticker_cache = {}
        if not hasattr(self, '_yfinance_payload_cache') or self._yfinance_payload_cache is None:
            self._yfinance_payload_cache = {}

    def _get_cached_yfinance_ticker(self, ticker: str):
        self._ensure_yfinance_cache()
        cache_key = str(ticker or '').upper()
        now_ts = time.time()
        cached = self._yfinance_ticker_cache.get(cache_key)
        if cached and now_ts - cached['timestamp'] < self._yfinance_cache_ttl_seconds:
            return cached['value']

        ticker_obj = yf.Ticker(ticker)
        self._yfinance_ticker_cache[cache_key] = {
            'value': ticker_obj,
            'timestamp': now_ts,
        }
        return ticker_obj

    def _get_cached_yfinance_payload(self, ticker: str, payload_name: str):
        self._ensure_yfinance_cache()
        cache_key = (str(ticker or '').upper(), payload_name)
        now_ts = time.time()
        cached = self._yfinance_payload_cache.get(cache_key)
        if cached and now_ts - cached['timestamp'] < self._yfinance_cache_ttl_seconds:
            val = cached['value']
            return dict(val) if isinstance(val, dict) else val

        ticker_obj = self._get_cached_yfinance_ticker(ticker)
        payload = getattr(ticker_obj, payload_name)
        self._yfinance_payload_cache[cache_key] = {
            'value': payload,
            'timestamp': now_ts,
        }
        return dict(payload) if isinstance(payload, dict) else payload

    def _to_finite_number(self, value, default=0, cast=None):
        value = normalize_numeric_value(value, None)
        if value is None:
            return default

        if isinstance(value, str):
            stripped = value.replace(',', '').strip()
            if not stripped:
                return default
            try:
                value = float(stripped)
            except (TypeError, ValueError):
                return default

        try:
            numeric = float(value)
        except (TypeError, ValueError):
            return default

        if np.isnan(numeric) or np.isinf(numeric):
            return default

        if cast is int:
            return int(numeric)
        if cast is float:
            return float(numeric)
        return numeric

    def _first_positive_number(self, *values, default=0.0) -> float:
        for value in values:
            numeric = self._to_finite_number(value, default=None)
            if numeric is not None and numeric > 0:
                return float(numeric)
        return default

    def _coerce_naive_timestamp(self, value) -> Optional[pd.Timestamp]:
        if value is None:
            return None

        try:
            ts = pd.Timestamp(value)
        except (TypeError, ValueError):
            return None

        if pd.isna(ts):
            return None

        try:
            if ts.tzinfo is not None:
                ts = ts.tz_localize(None)
        except TypeError:
            try:
                ts = ts.tz_convert(None)
            except (TypeError, AttributeError):
                pass

        return ts

    def _extract_yfinance_earnings_dates(self, payload) -> List[pd.Timestamp]:
        if payload is None:
            return []

        raw_values = []
        if isinstance(payload, dict):
            raw_values = (
                payload.get('Earnings Date')
                or payload.get('earningsDate')
                or payload.get('earnings_dates')
                or []
            )
        elif isinstance(payload, pd.DataFrame):
            if payload.empty:
                raw_values = []
            elif 'Earnings Date' in payload.columns:
                raw_values = payload['Earnings Date'].tolist()
            elif 'Earnings Date' in payload.index:
                earnings_date = payload.loc['Earnings Date']
                raw_values = earnings_date.tolist() if isinstance(earnings_date, pd.Series) else [earnings_date]
            elif isinstance(payload.index, pd.DatetimeIndex):
                raw_values = list(payload.index)
        elif isinstance(payload, pd.Series):
            raw_values = payload.tolist()
        elif isinstance(payload, (list, tuple, set, pd.Index)):
            raw_values = list(payload)
        else:
            raw_values = [payload]

        normalized_dates = []
        for item in raw_values:
            nested_items = list(item) if isinstance(item, (list, tuple, set, pd.Series, pd.Index)) else [item]
            for nested_item in nested_items:
                ts = self._coerce_naive_timestamp(nested_item)
                if ts is not None:
                    normalized_dates.append(ts)

        return sorted({ts.isoformat(): ts for ts in normalized_dates}.values())

    def _get_option_field(self, option_row: Any, *field_names: str) -> Any:
        """Return the first non-null option field value across camelCase and snake_case names."""
        if option_row is None:
            return None

        for field_name in field_names:
            try:
                value = option_row.get(field_name) if hasattr(option_row, 'get') else getattr(option_row, field_name, None)
            except Exception:
                value = None
            if value is None or pd.isna(value):
                continue
            return value

        return None

    def _safe_option_float(self, option_row: Any, *field_names: str) -> Optional[float]:
        value = self._get_option_field(option_row, *field_names)
        if value is None:
            return None
        try:
            float_value = float(value)
        except (TypeError, ValueError):
            return None
        if np.isnan(float_value) or np.isinf(float_value):
            return None
        return float_value

    def _get_option_implied_volatility(self, option_row: Any) -> Optional[float]:
        """Return direct IV only when the feed actually provided a usable value."""
        iv_value = self._safe_option_float(
            option_row,
            'implied_volatility_percent',
            'impliedVolatility',
            'implied_volatility',
        )
        if iv_value is None or iv_value <= 0:
            return None
        return iv_value

    def _get_option_market_price(self, option_row: Any) -> Optional[float]:
        """Return the best usable premium from direct price fields or bid/ask midpoint."""
        for field_name in (
            'lastPrice', 'last_price', 'last',
            'markPrice', 'mark_price',
            'mid', 'optPrice', 'opt_price'
        ):
            market_price = self._safe_option_float(option_row, field_name)
            if market_price is not None and market_price > 0:
                return market_price

        bid = self._safe_option_float(option_row, 'bid')
        ask = self._safe_option_float(option_row, 'ask')
        if bid is not None and ask is not None and bid > 0 and ask > 0:
            return (bid + ask) / 2

        return None

    def _has_usable_option_data(self, option_row: Any) -> bool:
        """Treat premium or IV as usable option data for same-expiry strike fallback."""
        return (
            self._get_option_market_price(option_row) is not None or
            self._get_option_implied_volatility(option_row) is not None
        )

    def _get_nearest_direct_iv(
        self,
        option_df: pd.DataFrame,
        target_strike: float
    ) -> Optional[Dict[str, Any]]:
        """Find the nearest same-expiry contract that already has a direct IV from market data."""
        if option_df is None or option_df.empty or 'strike' not in option_df.columns:
            return None

        candidates: List[Dict[str, Any]] = []
        for _, option_row in option_df.iterrows():
            strike_value = self._safe_option_float(option_row, 'strike')
            direct_iv = self._get_option_implied_volatility(option_row)
            if strike_value is None or direct_iv is None:
                continue

            candidates.append({
                'option_row': option_row,
                'strike': float(strike_value),
                'iv': float(direct_iv),
                'distance': abs(float(strike_value) - target_strike),
            })

        if not candidates:
            return None

        candidates.sort(key=lambda candidate: candidate['distance'])
        return candidates[0]

    def _get_nearest_priced_option(
        self,
        option_df: pd.DataFrame,
        target_strike: float
    ) -> Optional[Dict[str, Any]]:
        """Find the nearest same-expiry contract that still has a usable market price."""
        if option_df is None or option_df.empty or 'strike' not in option_df.columns:
            return None

        candidates: List[Dict[str, Any]] = []
        for _, option_row in option_df.iterrows():
            strike_value = self._safe_option_float(option_row, 'strike')
            market_price = self._get_option_market_price(option_row)
            if strike_value is None or market_price is None or market_price <= 0:
                continue

            candidates.append({
                'option_row': option_row,
                'strike': float(strike_value),
                'market_price': float(market_price),
                'distance': abs(float(strike_value) - target_strike),
            })

        if not candidates:
            return None

        candidates.sort(key=lambda candidate: candidate['distance'])
        return candidates[0]

    def _infer_iv_from_option_price(
        self,
        option_row: Any,
        stock_price: float,
        strike_price: float,
        risk_free_rate: float,
        time_to_expiration: float,
        option_type: str
    ) -> Optional[Dict[str, Any]]:
        """Infer IV from an IBKR option price only when direct IV is unavailable."""
        if not self.iv_calculator:
            return None
        if stock_price is None or stock_price <= 0 or time_to_expiration is None or time_to_expiration <= 0:
            return None

        market_price = self._get_option_market_price(option_row)
        if market_price is None or market_price <= 0:
            return None

        try:
            iv_result = self.iv_calculator.calculate_implied_volatility(
                market_price=market_price,
                stock_price=float(stock_price),
                strike_price=float(strike_price),
                risk_free_rate=float(risk_free_rate),
                time_to_expiration=float(time_to_expiration),
                option_type=option_type,
                option_style='american',
            )
        except Exception as exc:
            logger.warning(f"  ! IV inversion failed for {option_type} {strike_price}: {exc}")
            return None

        if not iv_result.converged or iv_result.implied_volatility is None:
            return None
        implied_iv_percent = float(iv_result.implied_volatility) * 100.0
        if not math.isfinite(implied_iv_percent) or implied_iv_percent <= 0:
            return None

        return {
            'iv': implied_iv_percent,
            'market_price': market_price,
            'converged': bool(iv_result.converged),
            'iterations': int(iv_result.iterations),
        }

    def _resolve_preferred_option_iv(
        self,
        call_atm: Any,
        put_atm: Any,
        atm_strike: float,
        calls_df: Optional[pd.DataFrame] = None,
        puts_df: Optional[pd.DataFrame] = None,
        stock_price: Optional[float] = None,
        risk_free_rate: Optional[float] = None,
        time_to_expiration: Optional[float] = None,
        allow_price_inversion: bool = False,
    ) -> Optional[Dict[str, Any]]:
        """Resolve IV in strict order: direct IV, nearest same-expiry direct IV, then price inversion."""
        target_strike = float(atm_strike)
        direct_candidates: List[Dict[str, Any]] = []

        for option_row, option_type, side_df in (
            (call_atm, 'call', calls_df),
            (put_atm, 'put', puts_df),
        ):
            strike_value = self._safe_option_float(option_row, 'strike') or target_strike
            direct_iv = self._get_option_implied_volatility(option_row)
            if direct_iv is not None:
                direct_candidates.append({
                    'iv': float(direct_iv),
                    'source': f"ATM direct IV ({option_type} ${strike_value:.2f})",
                    'option_type': option_type,
                    'strike': float(strike_value),
                    'distance': abs(float(strike_value) - target_strike),
                })
                continue

            nearest_direct_iv = self._get_nearest_direct_iv(side_df, target_strike)
            if nearest_direct_iv is not None:
                direct_candidates.append({
                    'iv': float(nearest_direct_iv['iv']),
                    'source': f"nearest direct IV ({option_type} ${nearest_direct_iv['strike']:.2f})",
                    'option_type': option_type,
                    'strike': float(nearest_direct_iv['strike']),
                    'distance': float(nearest_direct_iv['distance']),
                })

        if direct_candidates:
            direct_candidates.sort(key=lambda candidate: (candidate['distance'], 0 if candidate['option_type'] == 'call' else 1))
            return direct_candidates[0]

        if not allow_price_inversion:
            return None

        if (
            stock_price is None or stock_price <= 0 or
            risk_free_rate is None or
            time_to_expiration is None or time_to_expiration <= 0
        ):
            return None

        inversion_candidates: List[Dict[str, Any]] = []
        for option_row, option_type, side_df in (
            (call_atm, 'call', calls_df),
            (put_atm, 'put', puts_df),
        ):
            selected_row = option_row
            strike_value = self._safe_option_float(selected_row, 'strike') or target_strike
            market_price = self._get_option_market_price(selected_row)
            price_source = 'ATM'

            if market_price is None or market_price <= 0:
                nearest_priced_option = self._get_nearest_priced_option(side_df, target_strike)
                if nearest_priced_option is not None:
                    selected_row = nearest_priced_option['option_row']
                    strike_value = float(nearest_priced_option['strike'])
                    market_price = float(nearest_priced_option['market_price'])
                    price_source = f"nearest priced {option_type}"

            inversion_result = self._infer_iv_from_option_price(
                option_row=selected_row,
                stock_price=float(stock_price),
                strike_price=float(strike_value),
                risk_free_rate=float(risk_free_rate),
                time_to_expiration=float(time_to_expiration),
                option_type=option_type
            )
            if inversion_result is None:
                continue

            inversion_candidates.append({
                'iv': float(inversion_result['iv']),
                'source': (
                    f"IBKR price inversion ({option_type} ${strike_value:.2f}, "
                    f"premium ${inversion_result['market_price']:.2f}, "
                    f"source={price_source}, converged={inversion_result['converged']})"
                ),
                'option_type': option_type,
                'strike': float(strike_value),
                'distance': abs(float(strike_value) - target_strike),
            })

        if not inversion_candidates:
            return None

        inversion_candidates.sort(key=lambda candidate: (candidate['distance'], 0 if candidate['option_type'] == 'call' else 1))
        return inversion_candidates[0]

    @staticmethod
    def _get_option_expiration_context(expiration, *, now=None, market_calendar=None):
        """Return calendar DTE and the ACT/365 horizon to the option session close."""
        from utils.options_calendar import time_to_option_expiration_years

        expiration_text = str(expiration or '').strip()
        if len(expiration_text) >= 8 and expiration_text[:8].isdigit() and (
            len(expiration_text) == 8 or expiration_text[8] != '-'
        ):
            expiration_text = f'{expiration_text[:4]}-{expiration_text[4:6]}-{expiration_text[6:8]}'
        else:
            expiration_text = expiration_text[:10]
        expiration_date = datetime.strptime(expiration_text, '%Y-%m-%d').date()

        if now is None:
            import utils.options_calendar as _calendar
            clock_type = getattr(_calendar, 'datetime', datetime)
            clock_now = clock_type.now(EASTERN)
            # Keep compatibility with callers that inject this module's clock
            # while allowing the shared calendar clock to drive expiry tests.
            if getattr(clock_type, '__module__', 'datetime') == 'datetime' and datetime is not clock_type:
                clock_now = datetime.now(EASTERN)
            valuation_time = clock_now
        else:
            valuation_time = now
        if valuation_time.tzinfo is None:
            valuation_time = valuation_time.replace(tzinfo=EASTERN)
        else:
            valuation_time = valuation_time.astimezone(EASTERN)

        time_to_expiration = time_to_option_expiration_years(
            expiration_date,
            now=valuation_time,
            market_calendar=market_calendar,
        )
        return {
            'expiration_date': expiration_date,
            'valuation_time': valuation_time,
            'calendar_days_to_expiration': int((expiration_date - valuation_time.date()).days),
            'time_to_expiration_years': float(time_to_expiration),
        }

    def _enrich_ibkr_snapshot_calculations(
        self,
        chain_data: Dict[str, Any],
        *,
        ticker: str,
        expiration: str,
        current_price: float,
    ) -> Dict[str, int]:
        """Fill missing option IV/Greeks from executable IBKR quotes.

        IBKR model Greeks are authoritative when present.  For a contract with
        a valid two-sided quote but missing model fields, invert the midpoint
        with the American CRR model and calculate only the missing fields.  A
        failed or non-converged inversion is left unavailable; no default
        volatility or placeholder Greek is introduced.
        """
        counts = {
            'local_iv_fallback_count': 0,
            'local_greeks_fallback_count': 0,
            'local_calculation_failed_count': 0,
        }
        if not isinstance(chain_data, dict) or current_price is None or float(current_price or 0) <= 0:
            return counts
        if not self.iv_calculator or not self.greeks_calculator:
            return counts

        try:
            expiration_context = self._get_option_expiration_context(expiration)
            calendar_days = expiration_context['calendar_days_to_expiration']
            time_to_expiration = expiration_context['time_to_expiration_years']
            valuation_time = expiration_context['valuation_time']
        except (TypeError, ValueError):
            return counts
        if not np.isfinite(time_to_expiration) or time_to_expiration <= 0:
            return counts

        required_greeks = ('delta', 'gamma', 'theta', 'vega')

        def _existing_iv_decimal(contract: Dict[str, Any]) -> Optional[float]:
            direct_decimal = self._safe_option_float(contract, 'implied_volatility_decimal')
            if direct_decimal is not None and 0.001 <= direct_decimal <= 5.0:
                return direct_decimal
            direct_percent = self._get_option_implied_volatility(contract)
            if direct_percent is not None:
                decimal = direct_percent / 100.0
                if 0.001 <= decimal <= 5.0:
                    return decimal
            return None

        # Avoid fetching shared model inputs when every contract is already
        # complete or has no executable two-sided quote.
        needs_calculation = False
        for side_name in ('calls', 'puts'):
            for contract in chain_data.get(side_name, []) or []:
                if not isinstance(contract, dict):
                    continue
                bid = self._safe_option_float(contract, 'bid')
                ask = self._safe_option_float(contract, 'ask')
                if bid is None or ask is None or bid <= 0 or ask <= 0 or ask < bid:
                    continue
                if _existing_iv_decimal(contract) is None or any(
                    self._safe_option_float(contract, field) is None
                    for field in required_greeks
                ):
                    needs_calculation = True
                    break
            if needs_calculation:
                break
        if not needs_calculation:
            return counts

        rate_context = self.get_option_pricing_rate(expiration, now=valuation_time)
        risk_free_rate = rate_context.get('rate_decimal')
        if risk_free_rate is None or not rate_context.get('pricing_eligible'):
            for side_name in ('calls', 'puts'):
                for contract in chain_data.get(side_name, []) or []:
                    if isinstance(contract, dict) and (
                        _existing_iv_decimal(contract) is None or any(
                            self._safe_option_float(contract, field) is None for field in required_greeks
                        )
                    ):
                        contract['local_calculation_input_status'] = 'rate_unavailable'
                        contract['option_pricing_rate'] = copy.deepcopy(rate_context)
                        counts['local_calculation_failed_count'] += 1
            return counts

        try:
            discrete_dividends = self.get_discrete_dividends(ticker)
        except Exception:
            discrete_dividends = []
        if not isinstance(discrete_dividends, list):
            discrete_dividends = []
        from data_layer.option_pricing_inputs import select_dividend_inputs
        dividend_context = select_dividend_inputs(
            getattr(self, '_dividend_events_by_ticker', {}).get(str(ticker).upper(), []),
            valuation_time=valuation_time, horizon_years=time_to_expiration,
        )
        discrete_dividends = dividend_context['schedule']

        for side_name, option_type in (('calls', 'call'), ('puts', 'put')):
            contracts = chain_data.get(side_name)
            if not isinstance(contracts, list):
                continue
            for contract in contracts:
                if not isinstance(contract, dict):
                    continue
                try:
                    strike = float(contract.get('strike'))
                    bid = float(contract.get('bid'))
                    ask = float(contract.get('ask'))
                except (TypeError, ValueError):
                    continue
                if not all(np.isfinite(value) for value in (strike, bid, ask)):
                    continue
                if strike <= 0 or bid <= 0 or ask <= 0 or ask < bid:
                    continue

                # Preserve the provider values before any local calculation
                # fills missing IV or Greeks. The post-calculation fields are
                # useful to the ranker, while these fields explain what IBKR
                # actually supplied for this contract.
                if 'iv_source_raw' not in contract:
                    contract['iv_source_raw'] = contract.get('iv_source')
                if 'iv_source_raw_status' not in contract:
                    contract['iv_source_raw_status'] = (
                        'provider_value_available'
                        if contract.get('iv_source_raw') else 'unavailable_from_provider'
                    )
                raw_greeks_source = contract.get('greeks_source_raw')
                chain_source_value = chain_data.get('data_source') or chain_data.get('option_chain_source')
                chain_source = str(chain_source_value or '').lower()
                if not raw_greeks_source:
                    raw_greeks_source = contract.get('greeks_source')
                if not raw_greeks_source and chain_source.startswith('ibkr'):
                    # The chain proves which provider snapshot supplied the row,
                    # even when that snapshot returned no complete model Greeks.
                    raw_greeks_source = chain_source_value or 'ibkr_snapshot'
                if 'greeks_source_raw' not in contract or not contract.get('greeks_source_raw'):
                    contract['greeks_source_raw'] = raw_greeks_source
                raw_missing = contract.get('raw_greeks_missing_fields')
                raw_missing = list(raw_missing) if isinstance(raw_missing, (list, tuple, set)) else []
                for field in required_greeks:
                    if self._safe_option_float(contract, field) is None and field not in raw_missing:
                        raw_missing.append(field)
                contract['raw_greeks_missing_fields'] = raw_missing
                if 'greeks_source_raw_status' not in contract or not contract.get('greeks_source_raw_status'):
                    contract['greeks_source_raw_status'] = (
                        'provider_fields_missing' if raw_missing
                        else 'provider_values_available' if contract.get('greeks_source_raw')
                        else 'unavailable_from_provider'
                    )

                existing_volatility = _existing_iv_decimal(contract)
                missing_iv = existing_volatility is None
                missing_greeks = any(
                    self._safe_option_float(contract, field) is None
                    for field in required_greeks
                )
                if not missing_iv and not missing_greeks:
                    continue

                # Prefer the stock observation captured with this option row.
                # An explicitly unusable monitor value must not silently use
                # the price from the beginning of a potentially long scan.
                stock_context = contract.get('stock_quote_context')
                if isinstance(stock_context, dict):
                    model_stock_price = self._safe_option_float(stock_context, 'price')
                    if (model_stock_price is None or model_stock_price <= 0
                            or stock_context.get('quote_usable_for_execution') is not True):
                        counts['local_calculation_failed_count'] += 1
                        existing_warnings = contract.get('warnings')
                        if not isinstance(existing_warnings, list):
                            existing_warnings = contract['warnings'] = []
                        existing_warnings.append('local_calculation_underlying_observation_unusable')
                        continue
                    model_stock_source = stock_context.get('source')
                    model_stock_observed_at = stock_context.get('quote_observed_at')
                    model_stock_basis = 'per_contract_stock_monitor_observation'
                else:
                    model_stock_price = float(current_price)
                    model_stock_source = 'caller_supplied_current_price'
                    model_stock_observed_at = None
                    model_stock_basis = 'caller_supplied_without_contract_monitor'

                midpoint = (bid + ask) / 2.0
                warnings = contract.get('warnings')
                if not isinstance(warnings, list):
                    warnings = []
                    contract['warnings'] = warnings
                volatility = existing_volatility
                iv_result = None
                if missing_iv:
                    try:
                        iv_result = self.iv_calculator.calculate_implied_volatility(
                            market_price=midpoint,
                            stock_price=model_stock_price,
                            strike_price=strike,
                            risk_free_rate=risk_free_rate,
                            time_to_expiration=time_to_expiration,
                            option_type=option_type,
                            dividend_yield=0.0,
                            discrete_dividends=discrete_dividends,
                            option_style='american',
                            american_steps=150,
                        )
                    except Exception:
                        iv_result = None
                    if iv_result is not None and bool(getattr(iv_result, 'converged', False)):
                        candidate_volatility = self._safe_option_float(
                            iv_result, 'implied_volatility'
                        )
                        if candidate_volatility is not None and 0.001 <= candidate_volatility <= 5.0:
                            volatility = candidate_volatility
                            contract['impliedVolatility'] = candidate_volatility * 100.0
                            contract['implied_volatility'] = candidate_volatility * 100.0
                            contract['implied_volatility_percent'] = candidate_volatility * 100.0
                            contract['implied_volatility_decimal'] = candidate_volatility
                            contract['iv_source'] = 'local_calculator_fallback'
                            contract['iv_source_effective'] = 'local_calculator_fallback'
                            contract['iv_source_raw'] = contract.get('iv_source_raw') or None
                            contract['iv_source_raw_status'] = (
                                'provider_value_available' if contract['iv_source_raw']
                                else 'unavailable_from_provider'
                            )
                            counts['local_iv_fallback_count'] += 1
                            warnings.append('self_calculated_iv_fallback')
                        else:
                            volatility = None
                            counts['local_calculation_failed_count'] += 1
                    else:
                        volatility = None
                        counts['local_calculation_failed_count'] += 1

                if missing_greeks and volatility is not None:
                    try:
                        local_greeks = self.greeks_calculator.calculate_all_greeks(
                            stock_price=model_stock_price,
                            strike_price=strike,
                            risk_free_rate=risk_free_rate,
                            time_to_expiration=time_to_expiration,
                            volatility=float(volatility),
                            option_type=option_type,
                            dividend_yield=0.0,
                            discrete_dividends=discrete_dividends,
                            is_american=True,
                        )
                        local_values = local_greeks.to_dict() if hasattr(local_greeks, 'to_dict') else vars(local_greeks)
                        filled = False
                        filled_fields = []
                        for field in required_greeks:
                            if self._safe_option_float(contract, field) is None:
                                value = self._safe_option_float(local_values, field)
                                if value is not None:
                                    contract[field] = value
                                    filled = True
                                    filled_fields.append(field)
                        if filled:
                            field_sources = {
                                field: ('local_calculator_fallback' if field in filled_fields
                                        else contract.get('greeks_source_effective') or contract.get('greeks_source'))
                                for field in required_greeks
                            }
                            contract['greeks_field_sources'] = field_sources
                            contract['greeks_source_mixed'] = len(filled_fields) < len(required_greeks)
                            if 'theta' in filled_fields:
                                contract['theta_source'] = 'local_calculator_fallback'
                                theta_basis = local_values.get('theta_day_count_basis')
                                theta_unit = local_values.get('theta_unit')
                                theta_basis_verified = (
                                    local_values.get('model') == 'American Greeks (binomial approximation)'
                                    and theta_basis == '365 calendar days'
                                    and theta_unit == 'USD per calendar day'
                                )
                                contract['theta_unit'] = (
                                    theta_unit if theta_basis_verified else 'basis unverified'
                                )
                                contract['theta_day_count_basis'] = (
                                    theta_basis if theta_basis_verified else 'basis unverified'
                                )
                                contract['theta_day_count_basis_verified'] = theta_basis_verified
                            if 'vega' in filled_fields:
                                contract['vega_unit'] = 'USD per volatility point'
                            contract['greeks_source'] = 'local_calculator_fallback'
                            contract['greeks_source_effective'] = 'local_calculator_fallback'
                            contract['greeks_were_calculated'] = True
                            contract['greeks_source_raw_status'] = (
                                'provider_fields_missing' if contract.get('raw_greeks_missing_fields')
                                else 'provider_values_available'
                            )
                            counts['local_greeks_fallback_count'] += 1
                            warnings.append('self_calculated_greeks_fallback')
                        remaining_greeks = [
                            field for field in required_greeks
                            if self._safe_option_float(contract, field) is None
                        ]
                        # Keep raw provider omissions separate from fields that
                        # remain unavailable after the local fallback.
                        contract['greeks_missing_fields'] = remaining_greeks
                    except Exception:
                        counts['local_calculation_failed_count'] += 1
                elif missing_greeks:
                    counts['local_calculation_failed_count'] += 1

                if contract.get('iv_source') == 'local_calculator_fallback' or contract.get('greeks_source') == 'local_calculator_fallback':
                    contract['calculation_metadata'] = {
                        'model': 'american_crr',
                        'option_style': 'american',
                        'price_basis': 'two_sided_midpoint',
                        'midpoint_price': midpoint,
                        'stock_price': model_stock_price,
                        'stock_price_source': model_stock_source,
                        'stock_price_observed_at': model_stock_observed_at,
                        'stock_price_input_basis': model_stock_basis,
                        'time_to_expiration_years': time_to_expiration,
                        'calendar_days_to_expiration': calendar_days,
                        'day_count_basis': 'ACT/365 to option expiration session close',
                        'risk_free_rate': risk_free_rate,
                        'risk_free_rate_source': rate_context.get('source'),
                        'risk_free_rate_as_of': rate_context.get('as_of'),
                        'risk_free_rate_term': rate_context.get('status'),
                        'option_pricing_rate': copy.deepcopy(rate_context),
                        'discrete_dividend_count': len(discrete_dividends),
                        'discrete_dividend_schedule': [list(item) for item in discrete_dividends],
                        'discrete_dividend_source': getattr(self, '_last_discrete_dividends_source', 'provider_or_unavailable'),
                        'discrete_dividend_schedule_status': dividend_context['schedule_status'],
                        'discrete_dividend_projection_assumption': 'none_provider_events_only',
                        'dividend_input_context': copy.deepcopy(dividend_context),
                        'greeks_unit': {
                            'theta': contract.get('theta_unit', 'unverified'),
                            'theta_day_count_basis': contract.get('theta_day_count_basis', 'unverified'),
                            'theta_day_count_basis_verified': contract.get('theta_day_count_basis_verified', False),
                            'vega': 'USD per volatility point',
                            'vega_basis': '1 volatility point',
                        },
                        'input_provenance': {
                            'price_basis': 'IBKR bid/ask midpoint',
                            'stock_price': model_stock_price,
                            'stock_price_input_basis': model_stock_basis,
                            'stock_price_observed_at': model_stock_observed_at,
                            'iv_source_raw': contract.get('iv_source_raw'),
                            'iv_source_raw_status': contract.get('iv_source_raw_status'),
                            'greeks_source_raw': contract.get('greeks_source_raw'),
                            'greeks_source_raw_status': contract.get('greeks_source_raw_status'),
                            'raw_greeks_missing_fields': list(
                                contract.get('raw_greeks_missing_fields') or []
                            ),
                            'quote_observed_at': contract.get('quote_observed_at'),
                            'source_timestamp': contract.get('source_timestamp'),
                        },
                        'calculated_at': valuation_time.isoformat(timespec='seconds'),
                    }

        return counts

    def _add_option_column_aliases(self, option_df: pd.DataFrame) -> pd.DataFrame:
        """Mirror IBKR snake_case and yfinance camelCase columns without overwriting valid data."""
        if option_df is None or option_df.empty:
            return option_df

        alias_pairs = (
            ('lastPrice', 'last_price'),
            ('markPrice', 'mark_price'),
            ('impliedVolatility', 'implied_volatility'),
            ('openInterest', 'open_interest'),
        )

        normalized_df = option_df.copy()
        for camel_name, snake_name in alias_pairs:
            if camel_name in normalized_df.columns and snake_name not in normalized_df.columns:
                normalized_df[snake_name] = normalized_df[camel_name]
            elif snake_name in normalized_df.columns and camel_name not in normalized_df.columns:
                normalized_df[camel_name] = normalized_df[snake_name]
            elif camel_name in normalized_df.columns and snake_name in normalized_df.columns:
                normalized_df[camel_name] = normalized_df[camel_name].where(
                    normalized_df[camel_name].notna(),
                    normalized_df[snake_name]
                )
                normalized_df[snake_name] = normalized_df[snake_name].where(
                    normalized_df[snake_name].notna(),
                    normalized_df[camel_name]
                )

        return normalized_df

    def _sanitize_yfinance_option_chain_frame(self, option_df: pd.DataFrame) -> pd.DataFrame:
        """Drop obviously dead yfinance rows while preserving usable quotes."""
        if option_df is None or option_df.empty:
            return option_df

        cleaned_df = self._add_option_column_aliases(option_df.copy())

        for field_name in ('lastPrice', 'last_price', 'markPrice', 'mark_price'):
            if field_name in cleaned_df.columns:
                cleaned_df[field_name] = cleaned_df[field_name].where(cleaned_df[field_name] > 0, np.nan)

        if 'strike' in cleaned_df.columns:
            cleaned_df = cleaned_df[cleaned_df['strike'].fillna(0) > 0]

        bid_series = cleaned_df['bid'] if 'bid' in cleaned_df.columns else pd.Series(0, index=cleaned_df.index)
        ask_series = cleaned_df['ask'] if 'ask' in cleaned_df.columns else pd.Series(0, index=cleaned_df.index)
        last_series = cleaned_df['lastPrice'] if 'lastPrice' in cleaned_df.columns else pd.Series(np.nan, index=cleaned_df.index)
        mark_series = cleaned_df['markPrice'] if 'markPrice' in cleaned_df.columns else pd.Series(np.nan, index=cleaned_df.index)
        iv_series = cleaned_df['impliedVolatility'] if 'impliedVolatility' in cleaned_df.columns else pd.Series(0, index=cleaned_df.index)
        volume_series = cleaned_df['volume'] if 'volume' in cleaned_df.columns else pd.Series(0, index=cleaned_df.index)
        oi_series = cleaned_df['openInterest'] if 'openInterest' in cleaned_df.columns else pd.Series(0, index=cleaned_df.index)

        has_usable_quote = (
            bid_series.fillna(0) > 0
        ) | (
            ask_series.fillna(0) > 0
        ) | (
            last_series.fillna(0) > 0
        ) | (
            mark_series.fillna(0) > 0
        ) | (
            iv_series.fillna(0) > 0
        ) | (
            volume_series.fillna(0) > 0
        ) | (
            oi_series.fillna(0) > 0
        )

        return cleaned_df[has_usable_quote].copy()

    def _select_best_atm_contract_pair(
        self,
        calls_df: pd.DataFrame,
        puts_df: pd.DataFrame,
        current_price: float
    ) -> Optional[Dict[str, Any]]:
        """Select the nearest same-expiry strike that still has usable premium or IV."""
        if calls_df is None or puts_df is None or calls_df.empty or puts_df.empty:
            return None
        if 'strike' not in calls_df.columns or 'strike' not in puts_df.columns:
            return None

        candidate_rows: List[Dict[str, Any]] = []
        common_strikes = sorted(set(calls_df['strike']).intersection(set(puts_df['strike'])))
        for strike in common_strikes:
            call_matches = calls_df[calls_df['strike'] == strike]
            put_matches = puts_df[puts_df['strike'] == strike]
            if call_matches.empty or put_matches.empty:
                continue

            call_row = call_matches.iloc[0]
            put_row = put_matches.iloc[0]
            call_usable = self._has_usable_option_data(call_row)
            put_usable = self._has_usable_option_data(put_row)
            usability_score = int(call_usable) + int(put_usable)

            candidate_rows.append({
                'strike': float(strike),
                'call_row': call_row,
                'put_row': put_row,
                'distance': abs(float(strike) - current_price),
                'score': usability_score,
            })

        if not candidate_rows:
            return None

        usable_candidates = [candidate for candidate in candidate_rows if candidate['score'] > 0]
        ranked_candidates = usable_candidates if usable_candidates else candidate_rows
        ranked_candidates.sort(key=lambda candidate: (candidate['distance'], -candidate['score']))
        best_candidate = ranked_candidates[0]
        nearest_strike = min(common_strikes, key=lambda strike: abs(float(strike) - current_price))

        return {
            'call_atm': best_candidate['call_row'],
            'put_atm': best_candidate['put_row'],
            'atm_strike': best_candidate['strike'],
            'strike_price_diff': best_candidate['distance'],
            'used_fallback_strike': abs(best_candidate['strike'] - float(nearest_strike)) > 0.009,
            'call_usable': self._has_usable_option_data(best_candidate['call_row']),
            'put_usable': self._has_usable_option_data(best_candidate['put_row']),
        }

    def _fill_missing_bid_ask(self, option_df: pd.DataFrame, option_type: str = 'call') -> pd.DataFrame:
        """
        填補缺失的 bid/ask 數據

        當期權數據缺失 bid/ask 時，保留估算值作診斷，不填入可執行報價欄位

        參數:
            option_df: 期權 DataFrame
            option_type: 'call' 或 'put'

        返回:
            DataFrame: 填補後的期權數據

        Requirements: Code_Fix_Plan.md - 問題3
        """
        if option_df.empty:
            return option_df

        if not BID_ASK_ESTIMATOR_AVAILABLE or BidAskEstimator is None:
            return option_df

        result_df = option_df.copy()
        filled_count = 0

        for idx, row in result_df.iterrows():
            bid = row.get('bid')
            ask = row.get('ask')

            # 檢查是否需要估算
            needs_estimation = (
                pd.isna(bid) or pd.isna(ask) or
                bid <= 0 or ask <= 0
            )

            if needs_estimation:
                market_price = row.get('lastPrice') or row.get('last')

                if market_price and market_price > 0:
                    estimated = BidAskEstimator.estimate_bid_ask(
                        market_price=market_price,
                        open_interest=self._safe_int(row.get('openInterest')),
                        volume=self._safe_int(row.get('volume')),
                        option_type=option_type
                    )

                    if estimated:
                        result_df.at[idx, 'estimated_bid'] = estimated['bid']
                        result_df.at[idx, 'estimated_ask'] = estimated['ask']
                        result_df.at[idx, 'estimated_spread'] = estimated['spread']
                        result_df.at[idx, 'bid_ask_estimated'] = True
                        result_df.at[idx, 'bid_ask_source'] = 'estimated_from_last'
                        result_df.at[idx, 'quote_execution_status'] = 'non_executable'
                        filled_count += 1

        if filled_count > 0:
            logger.info(f"  填補了 {filled_count} 個 {option_type} 期權的 bid/ask 數據")

        return result_df

    def _log_attempt_path(self, data_type: str):
        """
        輸出完整的嘗試路徑日誌

        在日誌中輸出數據獲取操作的完整嘗試路徑，包括所有嘗試過的數據源
        及其結果（成功/失敗）。

        參數:
            data_type: 數據類型

        Requirements: 5.5
        """
        if not hasattr(self, '_attempt_paths') or data_type not in self._attempt_paths:
            return

        attempts = self._attempt_paths[data_type]['current_attempt']
        if not attempts:
            return

        # 構建嘗試路徑字符串
        path_parts = []
        for attempt in attempts:
            source = attempt['source']
            if attempt['success']:
                path_parts.append(f"{source}(✓)")
            else:
                error = attempt.get('error_reason', 'failed')
                # 截斷過長的錯誤信息
                if len(error) > 30:
                    error = error[:27] + '...'
                path_parts.append(f"{source}(✗:{error})")

        path_str = " → ".join(path_parts)

        # 統計信息
        total_attempts = len(attempts)
        failed_attempts = sum(1 for a in attempts if not a['success'])

        # 輸出日誌
        if failed_attempts > 0:
            logger.info(f"  降級路徑 [{data_type}]: {path_str}")
            logger.info(f"  嘗試統計: {total_attempts} 次嘗試, {failed_attempts} 次失敗")
        else:
            logger.debug(f"  數據源路徑 [{data_type}]: {path_str}")

    def get_attempt_path_summary(self, data_type: str = None) -> Dict[str, Any]:
        """
        獲取嘗試路徑摘要

        返回指定數據類型或所有數據類型的嘗試路徑統計信息。

        參數:
            data_type: 數據類型（可選，如不指定則返回所有類型）

        返回:
            dict: 嘗試路徑摘要，包含各數據類型的嘗試統計

        Requirements: 5.5
        """
        if not hasattr(self, '_attempt_paths'):
            return {}

        def summarize_type(dt: str) -> Dict:
            if dt not in self._attempt_paths:
                return {}

            history = self._attempt_paths[dt]['history']
            if not history:
                return {'total_operations': 0}

            # 統計各數據源的使用次數和成功率
            source_stats = {}
            total_attempts = 0
            total_failures = 0

            for path in history:
                for attempt in path:
                    source = self._normalize_provider_label(attempt['source'])
                    if source not in source_stats:
                        source_stats[source] = {'attempts': 0, 'successes': 0, 'failures': 0}

                    source_stats[source]['attempts'] += 1
                    total_attempts += 1

                    if attempt['success']:
                        source_stats[source]['successes'] += 1
                    else:
                        source_stats[source]['failures'] += 1
                        total_failures += 1

            # 計算成功率
            for source in source_stats:
                stats = source_stats[source]
                stats['success_rate'] = (
                    stats['successes'] / stats['attempts'] * 100
                    if stats['attempts'] > 0 else 0
                )

            return {
                'total_operations': len(history),
                'total_attempts': total_attempts,
                'total_failures': total_failures,
                'average_attempts_per_operation': total_attempts / len(history) if history else 0,
                'source_statistics': source_stats
            }

        if data_type:
            return {data_type: summarize_type(data_type)}
        else:
            return {dt: summarize_type(dt) for dt in self._attempt_paths.keys()}

    # ==================== Task 16: API Degradation Chain and Retry Mechanisms ====================

    # Task 16.1: Enhanced API degradation logic
    FALLBACK_TRIGGERS = [
        ConnectionError,
        TimeoutError,
        Exception,  # Includes HTTPError, DataValidationError, etc.
    ]

    def _fetch_with_fallback(self, data_type: str, sources: List[str], fetch_func_map: Dict[str, callable], *args, **kwargs):
        """
        Fetch data with fallback mechanism through multiple sources.

        Implements the API degradation chain by attempting each data source in priority order.
        Logs each attempt and records failures for diagnostics.

        Args:
            data_type: Type of data being fetched (e.g., 'stock_info', 'option_chain')
            sources: List of data source names in priority order
            fetch_func_map: Dict mapping source names to fetch functions
            *args, **kwargs: Arguments to pass to fetch functions

        Returns:
            Data from the first successful source, or None if all fail

        Requirements: 1.3, 1.4, 2.3, 2.4, 3.1
        """
        # Initialize attempt path tracking if not exists
        if not hasattr(self, '_attempt_paths'):
            self._attempt_paths = {}

        if data_type not in self._attempt_paths:
            self._attempt_paths[data_type] = {'history': [], 'current_attempt': []}

        current_attempt = []

        for source in sources:
            fetch_func = fetch_func_map.get(source)

            if not fetch_func:
                logger.debug(f"  {source}: No fetch function available, skipping")
                continue

            try:
                logger.info(f"Attempting {source} for {data_type}...")

                # Attempt to fetch data
                result = fetch_func(*args, **kwargs)

                if result is not None:
                    # Success
                    logger.info(f"✓ {source} succeeded for {data_type}")
                    current_attempt.append({
                        'source': source,
                        'success': True,
                        'error_reason': None,
                        'timestamp': datetime.now().isoformat()
                    })

                    # Record successful fallback
                    self._record_fallback(data_type, source, success=True)

                    # Save attempt history
                    self._attempt_paths[data_type]['history'].append(current_attempt)

                    return result
                else:
                    # Returned None - treat as failure
                    error_msg = "Returned None or empty data"
                    logger.warning(f"{source} failed: {error_msg}, trying next source...")

                    current_attempt.append({
                        'source': source,
                        'success': False,
                        'error_reason': error_msg,
                        'timestamp': datetime.now().isoformat()
                    })

                    self._record_fallback_failure(data_type, source, error_msg)

            except Exception as e:
                # Exception occurred
                error_type = type(e).__name__
                error_message = self._sanitize_log_message(str(e))
                full_error = f"{error_type} - {error_message}"

                logger.warning(f"{source} failed: {full_error}, trying next source...")

                current_attempt.append({
                    'source': source,
                    'success': False,
                    'error_reason': full_error,
                    'timestamp': datetime.now().isoformat()
                })

                # Record API failure
                self._record_api_failure(source, error_message, operation=f'fetch_{data_type}')
                self._record_fallback_failure(data_type, source, full_error)

        # All sources failed
        logger.error(f"✗ All sources failed for {data_type}")
        self._attempt_paths[data_type]['history'].append(current_attempt)

        return None

    # Task 16.2: Intelligent retry mechanism with exponential backoff
    def _retry_with_backoff(self, func: callable, max_retries: int = 3, base_delay: float = 2.0, *args, **kwargs):
        """
        Retry a function with exponential backoff.

        Implements intelligent retry logic with exponential backoff for transient errors.
        Special handling for 429 (rate limit) errors.

        Args:
            func: Function to retry
            max_retries: Maximum number of retry attempts
            base_delay: Base delay in seconds (default 2.0)
            *args, **kwargs: Arguments to pass to the function

        Returns:
            Result from successful function call

        Raises:
            Exception: After max retries exceeded

        Requirements: 1.8, 2.8, 3.12
        """
        import requests

        for attempt in range(1, max_retries + 1):
            try:
                return func(*args, **kwargs)

            except requests.exceptions.HTTPError as e:
                if hasattr(e, 'response') and e.response is not None and e.response.status_code == 429:
                    # Rate limit error - use exponential backoff
                    if attempt < max_retries:
                        delay = min(base_delay * (2 ** (attempt - 1)), 60)
                        logger.warning(f"Rate limit hit, retrying in {delay}s... (attempt {attempt}/{max_retries})")
                        time.sleep(delay)
                    else:
                        logger.error(f"Max retries exceeded after {max_retries} attempts")
                        raise Exception(f"MaxRetriesExceeded: Failed after {max_retries} attempts due to rate limiting")
                else:
                    # Other HTTP error - don't retry
                    raise

            except (ConnectionError, TimeoutError) as e:
                # Transient network errors - retry with backoff
                if attempt < max_retries:
                    delay = min(base_delay * (2 ** (attempt - 1)), 60)
                    logger.warning(f"Network error, retrying in {delay}s... (attempt {attempt}/{max_retries}): {e}")
                    time.sleep(delay)
                else:
                    logger.error(f"Max retries exceeded after {max_retries} attempts")
                    raise Exception(f"MaxRetriesExceeded: Failed after {max_retries} attempts due to network errors")

            except Exception as e:
                # Other exceptions - don't retry
                raise

        # Should not reach here
        raise Exception(f"MaxRetriesExceeded: Failed after {max_retries} attempts")

    def _merge_with_priority(self, target: Dict, source: Dict) -> Dict:
        """
        Merge two dictionaries with field-level priority preservation.

        Only copies fields from source to target when the target field is None or missing.
        This ensures that high-priority data sources are not overwritten by lower-priority sources.

        Args:
            target: Target dictionary (higher priority data)
            source: Source dictionary (lower priority data)

        Returns:
            dict: Merged dictionary with priority preserved

        Requirements: 1.1, 2.1, 3.1
        """
        if not target:
            return source.copy() if source else {}

        if not source:
            return target.copy()

        result = target.copy()
        target_has_div_rate = result.get('dividend_rate') is not None
        if not target_has_div_rate and 'dividend_rate_unit' in result:
            # Drop stale orphan unit when target has no dividend_rate value.
            result['dividend_rate_unit'] = None

        for key, value in source.items():
            # Keep (dividend_rate, dividend_rate_unit) strictly atomic regardless of key order.
            if key == 'dividend_rate_unit':
                continue
            if key == 'dividend_rate':
                if not target_has_div_rate and value is not None:
                    result['dividend_rate'] = value
                    result['dividend_rate_unit'] = source.get('dividend_rate_unit')
                    target_has_div_rate = True
                continue
            # Only copy from source if target doesn't have this field or it's None
            if key not in result or result[key] is None:
                result[key] = value

        return result


    def get_api_status_report(self) -> Dict[str, Any]:
        """
        獲取 API 狀態報告（增強版）

        返回包含以下信息的報告：
        - API 故障記錄
        - 降級使用情況
        - 成功率統計
        - 自主計算統計
        - 數據源健康度評分

        返回:
            dict: 包含 API 故障、降級使用情況和自主計算統計的報告

        Requirements: 6.1, 6.2, 6.3, 6.4, 6.5
        """
        # 計算降級使用統計
        total_fallback_calls = sum(len(sources) for sources in self.fallback_used.values())

        # 統計各降級方案的使用次數
        fallback_stats = {}
        for data_type, sources in self.fallback_used.items():
            fallback_stats[data_type] = {
                'sources_used': sources,
                'call_count': len(sources)
            }

        # 統計自主計算的使用情況
        self_calculated_count = 0
        self_calculated_types = []

        for data_type, sources in self.fallback_used.items():
            for source in sources:
                source_name = source.get('source') if isinstance(source, dict) else source
                source_name = str(source_name)
                if 'self_calculated' in source_name.lower() or 'bs_calculated' in source_name.lower():
                    self_calculated_count += 1
                    if data_type not in self_calculated_types:
                        self_calculated_types.append(data_type)

        # 計算自主計算使用百分比
        self_calculated_percentage = (self_calculated_count / total_fallback_calls * 100) if total_fallback_calls > 0 else 0

        # 統計各 API 的故障次數
        api_failure_counts = {api: len(errors) for api, errors in self.api_failures.items()}
        total_failures = sum(api_failure_counts.values())

        # 計算成功率統計（Requirements 6.2）
        success_rate_stats = self._calculate_success_rates()

        # 計算數據源健康度評分（Requirements 6.5）
        health_score = self._calculate_health_score(
            total_failures,
            total_fallback_calls,
            success_rate_stats
        )

        client = self.ibkr_client
        connected = bool(client and client.is_connected())
        observed_at_utc = datetime.now(timezone.utc)
        try:
            from zoneinfo import ZoneInfo
            observed_at_et = observed_at_utc.astimezone(ZoneInfo('America/New_York'))
            observed_at_local = observed_at_utc.astimezone()
        except Exception:
            observed_at_et = observed_at_utc
            observed_at_local = observed_at_utc
        market_data = {}
        if connected and client is not None:
            try:
                market_data = client.get_market_data_type() or {}
            except Exception as exc:
                market_data = {'status': 'unavailable', 'error': str(exc)}
        tick_tag_metadata = {}
        if client is not None:
            getter = getattr(client, 'get_tick_tag_metadata', None)
            if callable(getter):
                try:
                    tick_tag_metadata = getter() or {}
                except Exception as exc:
                    tick_tag_metadata = {'status': 'unavailable', 'error': str(exc)}

        return {
            # 原有字段
            'api_failures': self.api_failures,
            'fallback_used': self.fallback_used,
            'ibkr_enabled': self.use_ibkr,
            'ibkr_connected': connected,
            'ibkr_mode': (
                getattr(client, 'mode', None)
                if client is not None
                else 'unknown' if self.use_ibkr else 'off'
            ),
            'ibkr_session_stated_by_user': getattr(self, 'ibkr_session_stated_by_user', None),
            'ibkr_session_source': 'user_stated' if getattr(self, 'ibkr_session_stated_by_user', None) else 'unknown',
            'session_mismatch': (
                'unknown (mode not stated)'
                if self.use_ibkr and getattr(self, 'ibkr_session_stated_by_user', None) not in {'live', 'paper'}
                else bool(
                    getattr(self, 'ibkr_session_stated_by_user', None) in {'live', 'paper'}
                    and client is not None
                    and getattr(client, 'mode', None) in {'live', 'paper'}
                    and getattr(client, 'mode', None) != getattr(self, 'ibkr_session_stated_by_user', None)
                )
            ),
            'ibkr_host': getattr(client, 'host', None) if client is not None else None,
            'ibkr_port': getattr(client, 'port', None) if client is not None else None,
            'ibkr_client_id': getattr(client, 'client_id', None) if client is not None else None,
            'opra_subscribed': 'unknown_verify_in_client_portal',
            'market_data_type': market_data.get('code') if connected else None,
            'market_data_type_name': market_data.get('data_type') if connected else None,
            'market_data_type_source': 'live_session' if connected else 'unavailable',
            'market_data_is_rth': market_data.get('is_rth') if connected else None,
            'observed_at_et': observed_at_et.isoformat(),
            'observed_at_local': observed_at_local.isoformat(),
            'provider_timestamp': 'not_provided_by_ibkr_api',
            'tick_tag_metadata': tick_tag_metadata,

            # 新增統計字段
            'statistics': {
                'total_fallback_calls': total_fallback_calls,
                'total_api_failures': total_failures,
                'self_calculated_count': self_calculated_count,
                'self_calculated_percentage': round(self_calculated_percentage, 2),
                'self_calculated_types': self_calculated_types,
                'api_failure_counts': api_failure_counts,
                'fallback_by_type': fallback_stats
            },

            # 成功率統計（Requirements 6.2）
            'success_rates': success_rate_stats,

            # 降級使用統計（Requirements 6.3）
            'fallback_statistics': self.get_attempt_path_summary(),

            # 數據源健康度評分（Requirements 6.5）
            'health_score': health_score,

            # 自主計算模塊可用性
            'self_calculation_available': {
                'bs_calculator': self.bs_calculator is not None,
                'greeks_calculator': self.greeks_calculator is not None,
                'iv_calculator': self.iv_calculator is not None
            }
        }

    def _calculate_success_rates(self) -> Dict[str, Any]:
        """
        計算各 API 的成功率統計

        基於嘗試路徑歷史記錄計算每個數據源的成功率。

        返回:
            dict: 各 API 的成功率統計

        Requirements: 6.2
        """
        if not hasattr(self, '_attempt_paths'):
            return {}

        api_stats = {}

        for data_type, paths_data in self._attempt_paths.items():
            history = paths_data.get('history', [])

            for path in history:
                for attempt in path:
                    source = self._normalize_provider_label(attempt['source'])

                    if source not in api_stats:
                        api_stats[source] = {
                            'total_attempts': 0,
                            'successes': 0,
                            'failures': 0
                        }

                    api_stats[source]['total_attempts'] += 1
                    if attempt['success']:
                        api_stats[source]['successes'] += 1
                    else:
                        api_stats[source]['failures'] += 1

        # 計算成功率
        for source, stats in api_stats.items():
            if stats['total_attempts'] > 0:
                stats['success_rate'] = round(
                    stats['successes'] / stats['total_attempts'] * 100, 2
                )
            else:
                stats['success_rate'] = 0.0

        return api_stats

    def _calculate_health_score(
        self,
        total_failures: int,
        total_fallback_calls: int,
        success_rates: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        計算數據源健康度評分

        評分標準：
        - 100: 優秀 - 無故障，主要數據源正常
        - 80-99: 良好 - 少量故障，降級正常工作
        - 60-79: 一般 - 較多故障，依賴降級方案
        - 40-59: 較差 - 大量故障，數據可靠性下降
        - 0-39: 危險 - 嚴重故障，需要立即處理

        返回:
            dict: 健康度評分和狀態

        Requirements: 6.5
        """
        # 基礎分數 100
        score = 100.0
        issues = []

        # 根據故障數量扣分
        if total_failures > 0:
            # 每個故障扣 2 分，最多扣 30 分
            failure_penalty = min(total_failures * 2, 30)
            score -= failure_penalty
            if total_failures > 5:
                issues.append(f"高故障率: {total_failures} 次故障")

        # 根據降級使用情況扣分
        if total_fallback_calls > 0:
            # 計算主要數據源的成功率
            primary_sources = ['finnhub', 'Finviz', 'IBKR', 'Yahoo V2']
            primary_success_rate = 0
            primary_count = 0

            for source in primary_sources:
                if source in success_rates:
                    primary_success_rate += success_rates[source].get('success_rate', 0)
                    primary_count += 1

            if primary_count > 0:
                avg_primary_rate = primary_success_rate / primary_count
                if avg_primary_rate < 80:
                    # 主要數據源成功率低於 80% 扣分
                    rate_penalty = (80 - avg_primary_rate) * 0.5
                    score -= rate_penalty
                    issues.append(f"主要數據源成功率低: {avg_primary_rate:.1f}%")

        # 檢查關鍵客戶端可用性
        if not self.finnhub_client:
            score -= 10
            issues.append("Finnhub 客戶端不可用")

        if self.use_ibkr and (not self.ibkr_client or not self.ibkr_client.is_connected()):
            score -= 15
            issues.append("IBKR 已啟用但未連接")

        # 確保分數在 0-100 範圍內
        score = max(0, min(100, score))

        # 確定健康狀態
        if score >= 80:
            status = 'healthy'
            status_text = '健康'
        elif score >= 60:
            status = 'degraded'
            status_text = '降級'
        elif score >= 40:
            status = 'warning'
            status_text = '警告'
        else:
            status = 'critical'
            status_text = '危險'

        return {
            'score': round(score, 1),
            'status': status,
            'status_text': status_text,
            'issues': issues,
            'timestamp': datetime.now().isoformat()
        }

    def get_health_check(self) -> Dict[str, Any]:
        """
        系統健康檢查

        執行快速健康檢查，返回系統狀態和任何警告或錯誤。

        返回:
            dict: 健康檢查結果
            {
                'status': 'healthy' | 'degraded' | 'unhealthy',
                'warnings': List[str],
                'errors': List[str],
                'api_availability': Dict[str, bool],
                'timestamp': str
            }

        Requirements: 6.1, 6.2, 6.3, 6.4, 6.5
        """
        health = {
            'status': 'healthy',
            'warnings': [],
            'errors': [],
            'api_availability': {},
            'timestamp': datetime.now().isoformat()
        }

        # 檢查各 API 客戶端可用性
        health['api_availability'] = {
            'finnhub': self.finnhub_client is not None,
            'fred': self.fred_client is not None,
            'yahoo_v2': self.yahoo_v2_client is not None,
            'yfinance': self.yfinance_client is not None,
            'finviz': self.finviz_scraper is not None,
            'ibkr': self.ibkr_client is not None and (
                self.ibkr_client.is_connected() if self.ibkr_client else False
            ),
            'rapidapi': getattr(self, 'rapidapi_client', None) is not None,
            'alpha_vantage': getattr(self, 'alpha_vantage_client', None) is not None,
            'massive_api': getattr(self, 'massive_api_client', None) is not None
        }

        # 檢查 API 故障率
        for api_name, failures in self.api_failures.items():
            failure_count = len(failures)
            if failure_count > 10:
                health['errors'].append(f"{api_name} 有 {failure_count} 次故障")
            elif failure_count > 5:
                health['warnings'].append(f"{api_name} 有 {failure_count} 次故障")

        # 檢查 RapidAPI 使用量
        if hasattr(self, 'rapidapi_client') and self.rapidapi_client:
            if hasattr(self.rapidapi_client, 'rate_limiter'):
                usage = getattr(self.rapidapi_client.rate_limiter, 'usage_count', 0)
                if usage > 450:
                    health['warnings'].append(f"RapidAPI 使用量接近限制: {usage}/500")
                elif usage > 400:
                    health['warnings'].append(f"RapidAPI 使用量較高: {usage}/500")

        # 檢查 IBKR 連接狀態
        if self.use_ibkr:
            if not self.ibkr_client:
                health['warnings'].append("IBKR 已啟用但客戶端未初始化")
            elif not self.ibkr_client.is_connected():
                health['warnings'].append("IBKR 已啟用但未連接")

        # 檢查自主計算模塊
        if not self.bs_calculator or not self.greeks_calculator or not self.iv_calculator:
            health['warnings'].append("部分自主計算模塊不可用")

        # 確定整體狀態
        if health['errors']:
            health['status'] = 'unhealthy'
        elif health['warnings']:
            health['status'] = 'degraded'
        else:
            health['status'] = 'healthy'

        return health

    def _rate_limit_delay(self, retry_count: int = 0):
        """
        请求速率限制（帶指數退避）

        參數:
            retry_count: 重試次數（用於指數退避）
        """
        elapsed = time.time() - self.last_request_time

        # 基礎延遲
        base_delay = self.request_delay

        # 如果是重試，使用指數退避
        if retry_count > 0:
            # 指數退避: 2^retry_count * base_delay，最多 30 秒
            backoff_delay = min(base_delay * (2 ** retry_count), 30.0)
            logger.info(f"重試 #{retry_count}，使用指數退避延遲: {backoff_delay:.2f}秒")
            time.sleep(backoff_delay)
        elif elapsed < base_delay:
            # 正常速率限制
            sleep_time = base_delay - elapsed
            logger.debug(f"速率限制延迟: {sleep_time:.2f}秒")
            time.sleep(sleep_time)

        self.last_request_time = time.time()
    # ==================== 股票基本數據 ====================

    # ========================================================================
    # Stage 2: 新的欄位級數據獲取函式（漸進式重構）
    # 這些函式遵循 data_policy.py 定義的欄位權責
    # ========================================================================

    def get_stock_quote_primary(self, ticker: str) -> Optional[Dict[str, Any]]:
        """
        獲取股票實時報價（Quote 數據）

        職責：只負責實時價格與技術數據
        主來源：Finnhub → Alpha Vantage → yfinance

        返回欄位：
        - current_price, open, intraday_high, intraday_low
        - previous_close, volume, change, change_percent
        - data_source, data_timestamp, is_market_hours

        Ref: option-data-review.md Section II.2, data_policy.py STOCK_QUOTE_AUTHORITY
        """
        from data_layer.data_policy import DataSource, StockQuoteSchema
        from datetime import datetime as _dt

        logger.info(f"獲取 {ticker} 實時報價（Quote Primary）...")

        # Prefer the configured IBKR feed for the underlying quote.  A live
        # snapshot has a local observation time; delayed/frozen market-data
        # type remains explicit for downstream execution gates.
        if self.use_ibkr and self.ibkr_client and self.ibkr_client.is_connected():
            try:
                logger.info("  使用 IBKR Tick...")
                ibkr_data = self.ibkr_client.get_stock_full_data(ticker)
                current_price = self._first_positive_number(
                    ibkr_data.get('price') if ibkr_data else None,
                    ibkr_data.get('mark_price') if ibkr_data else None,
                    ibkr_data.get('last_price') if ibkr_data else None,
                    default=None,
                )
                if current_price is not None and current_price > 0:
                    market_data_type = ibkr_data.get('market_data_type')
                    live_ibkr_observation = (
                        market_data_type in (1, '1', 'Live', 'live')
                        and ibkr_data.get('price_is_previous_close') is not True
                    )
                    quote_data = self._stamp_market_payload({
                        'ticker': ticker,
                        'current_price': current_price,
                        'open': self._to_finite_number(ibkr_data.get('open'), default=None),
                        'intraday_high': self._to_finite_number(ibkr_data.get('high'), default=None),
                        'intraday_low': self._to_finite_number(ibkr_data.get('low'), default=None),
                        'previous_close': self._to_finite_number(ibkr_data.get('previous_close'), default=None),
                        'volume': self._to_finite_number(ibkr_data.get('volume'), default=None, cast=int),
                        'data_source': 'ibkr_tick',
                        'data_timestamp': ibkr_data.get('source_timestamp') or ibkr_data.get('observed_at'),
                        'market_data_type': ibkr_data.get('market_data_type'),
                        'observed_at': ibkr_data.get('observed_at') or ibkr_data.get('quote_observed_at'),
                        'price_is_previous_close': ibkr_data.get('price_is_previous_close'),
                        'outside_rth': ibkr_data.get('outside_rth'),
                    }, source_timestamp=ibkr_data.get('source_timestamp'),
                       observed_at=ibkr_data.get('observed_at') or ibkr_data.get('quote_observed_at'),
                       allow_observation_only=live_ibkr_observation)
                    if market_data_type in (2, 3, 4, '2', '3', '4', 'Delayed', 'Frozen', 'Delayed Frozen'):
                        self._record_fallback_failure('stock_quote', 'ibkr_tick', 'delayed_or_frozen_market_data')
                    elif is_usable_realtime(quote_data, allow_observation_only=live_ibkr_observation):
                        quote_data['realtime_eligible'] = quote_data.get('freshness') == 'fresh'
                        quote_data['quote_usable_for_execution'] = True
                        self._record_fallback('stock_quote', 'ibkr_tick')
                        return quote_data
                    else:
                        self._record_fallback_failure('stock_quote', 'ibkr_tick', quote_data.get('freshness'))
            except Exception as e:
                logger.warning(f"! IBKR Tick 獲取失敗: {e}")
                self._record_api_failure('IBKR', f"get_stock_quote_primary: {e}")
                self._record_fallback_failure('stock_quote', 'ibkr_tick', str(e))

        # 方案2: Finnhub（免費報價；t 欄位是來源時間）
        if self.finnhub_client:
            try:
                logger.info("  使用 Finnhub API...")
                self._rate_limit_delay()

                quote = self.finnhub_client.quote(ticker)

                if quote and quote.get('c') is not None and quote.get('c') > 0:
                    quote_data = self._stamp_market_payload({
                        'ticker': ticker,
                        'current_price': quote.get('c'),
                        'open': quote.get('o'),
                        'intraday_high': quote.get('h'),
                        'intraday_low': quote.get('l'),
                        'previous_close': quote.get('pc'),
                        'change': quote.get('d'),
                        'change_percent': quote.get('dp'),
                        'volume': None,  # Finnhub quote 不提供 volume
                        'data_source': DataSource.FINNHUB,
                        'is_market_hours': True,
                        'data_timestamp': quote.get('t'),
                    }, source_timestamp=quote.get('t'))

                    if is_usable_realtime(quote_data):
                        logger.info(f"* 成功獲取 {ticker} 報價 (Finnhub): ${quote_data['current_price']:.2f}")
                        self._record_fallback('stock_quote', DataSource.FINNHUB)
                        return quote_data
                    logger.warning("! Finnhub quote timestamp is missing or older than the freshness limit")
                    self._record_fallback_failure('stock_quote', DataSource.FINNHUB, quote_data.get('freshness'))
                else:
                    logger.warning("! Finnhub 返回無效數據")
                    self._record_fallback_failure('stock_quote', DataSource.FINNHUB, '返回無效數據')
            except Exception as e:
                logger.warning(f"! Finnhub 獲取失敗: {e}")
                self._record_api_failure('Finnhub', f"get_stock_quote_primary: {e}")
                self._record_fallback_failure('stock_quote', DataSource.FINNHUB, str(e))

        # 方案3: Alpha Vantage (timestamp is often unavailable on the free tier)
        if hasattr(self, 'alpha_vantage_client') and self.alpha_vantage_client:
            try:
                logger.info("  使用 Alpha Vantage API...")
                quote_data_av = self.alpha_vantage_client.get_quote(ticker)

                if quote_data_av and quote_data_av.get('current_price') is not None and quote_data_av.get('current_price') > 0:
                    quote_data = self._stamp_market_payload({
                        'ticker': ticker,
                        'current_price': quote_data_av.get('current_price'),
                        'open': quote_data_av.get('open'),
                        'intraday_high': quote_data_av.get('high'),
                        'intraday_low': quote_data_av.get('low'),
                        'previous_close': quote_data_av.get('previous_close'),
                        'volume': quote_data_av.get('volume'),
                        'change': quote_data_av.get('change'),
                        'change_percent': quote_data_av.get('change_percent'),
                        'data_source': DataSource.ALPHA_VANTAGE,
                        'data_timestamp': quote_data_av.get('source_timestamp') or quote_data_av.get('timestamp'),
                    }, source_timestamp=quote_data_av.get('source_timestamp') or quote_data_av.get('timestamp'))

                    if is_usable_realtime(quote_data):
                        logger.info(f"* 成功獲取 {ticker} 報價 (Alpha Vantage): ${quote_data['current_price']:.2f}")
                        self._record_fallback('stock_quote', DataSource.ALPHA_VANTAGE)
                        return quote_data
                    logger.warning("! Alpha Vantage quote timestamp is missing or older than the freshness limit")
                    self._record_fallback_failure('stock_quote', DataSource.ALPHA_VANTAGE, quote_data.get('freshness'))
                else:
                    logger.warning("! Alpha Vantage 返回無效數據")
                    self._record_fallback_failure('stock_quote', DataSource.ALPHA_VANTAGE, '返回無效數據')
            except Exception as e:
                logger.warning(f"! Alpha Vantage 獲取失敗: {e}")
                self._record_api_failure('Alpha Vantage', f"get_stock_quote_primary: {e}")
                self._record_fallback_failure('stock_quote', DataSource.ALPHA_VANTAGE, str(e))

        # 方案4: yfinance（最後備用）
        try:
            self._rate_limit_delay()
            logger.info("  使用 yfinance...")
            info = self._get_cached_yfinance_payload(ticker, 'info') or {}

            current_price = self._first_positive_number(
                info.get('currentPrice'),
                info.get('regularMarketPrice'),
                default=None,
            )
            if current_price is not None and current_price > 0:
                quote_data = self._stamp_market_payload({
                    'ticker': ticker,
                    'current_price': current_price,
                    'open': self._to_finite_number(info.get('open'), default=None),
                    'intraday_high': self._to_finite_number(info.get('dayHigh'), default=None),
                    'intraday_low': self._to_finite_number(info.get('dayLow'), default=None),
                    'previous_close': self._to_finite_number(info.get('previousClose'), default=None),
                    'volume': self._to_finite_number(info.get('volume'), default=None, cast=int),
                    'data_source': DataSource.YFINANCE,
                        'data_timestamp': info.get('regularMarketTime') or info.get('regularMarketTimestamp'),
                }, source_timestamp=info.get('regularMarketTime') or info.get('regularMarketTimestamp'))

                if is_usable_realtime(quote_data):
                    logger.info(f"* 成功獲取 {ticker} 報價 (yfinance): ${quote_data['current_price']:.2f}")
                    self._record_fallback('stock_quote', DataSource.YFINANCE)
                    return quote_data
                logger.warning("! yfinance quote timestamp is missing or older than the freshness limit")
                self._record_fallback_failure('stock_quote', DataSource.YFINANCE, quote_data.get('freshness'))
                # Preserve a diagnostic fallback for callers that need a
                # number, while explicitly preventing it from being treated
                # as a realtime execution quote.
                quote_data['realtime_eligible'] = False
                return quote_data
        except Exception as e:
            logger.error(f"x yfinance 獲取報價失敗: {e}")
            self._record_api_failure('yfinance', f"get_stock_quote_primary: {e}")

        logger.error(f"x 無法獲取 {ticker} 報價（所有來源失敗）")
        return None

    def _get_fundamentals_preferred(self, ticker: str) -> Optional[Dict[str, Any]]:
        """Fetch company fundamentals in the Finviz-first order."""
        from data_layer.data_policy import DataSource, StockFundamentalsSchema

        def finviz_schema(validated: Dict[str, Any]) -> StockFundamentalsSchema:
            source = validated.get('data_source')
            if source != 'Finviz+yfinance':
                source = DataSource.FINVIZ
            return {
                'ticker': ticker,
                'market_cap': validated.get('market_cap'),
                'pe_ratio': validated.get('pe'),
                'forward_pe': validated.get('forward_pe'),
                'peg_ratio': validated.get('peg'),
                'eps': validated.get('eps_ttm'),
                'eps_ttm': validated.get('eps_ttm'),
                'eps_next_y': validated.get('eps_next_y'),
                'beta': validated.get('beta'),
                'sector': validated.get('sector'),
                'industry': validated.get('industry'),
                'company_name': validated.get('company_name'),
                'profit_margin': validated.get('profit_margin'),
                'operating_margin': validated.get('operating_margin'),
                'roe': validated.get('roe'),
                'roa': validated.get('roa'),
                'debt_eq': validated.get('debt_eq'),
                'insider_own': validated.get('insider_own'),
                'inst_own': validated.get('inst_own'),
                'short_float': validated.get('short_float'),
                'data_source': source,
            }

        # Finviz is preferred. The scraper owns the request cache and block
        # cooldown, so a failed page does not get retried by every caller.
        if self._finviz_enabled() and getattr(self, 'finviz_scraper', None):
            try:
                finviz_data = self._get_cached_finviz_fundamentals(ticker)
                if finviz_data:
                    validated = self._validate_and_supplement_finviz_data(
                        finviz_data, ticker
                    )
                    if validated:
                        self._record_fallback(
                            'stock_fundamentals', DataSource.FINVIZ
                        )
                        return finviz_schema(validated)
                    self._record_fallback_failure(
                        'stock_fundamentals', DataSource.FINVIZ, 'validation_failed'
                    )
                else:
                    self._record_fallback_failure(
                        'stock_fundamentals',
                        DataSource.FINVIZ,
                        'empty_or_blocked_response',
                    )
            except Exception as exc:
                logger.warning("Finviz fundamentals failed for %s: %s", ticker, exc)
                self._record_api_failure(
                    'Finviz', f"get_stock_fundamentals_primary: {exc}"
                )
                self._record_fallback_failure(
                    'stock_fundamentals', DataSource.FINVIZ, str(exc)
                )

        # yfinance is the first fallback and is used only for company info.
        try:
            info = self._get_cached_yfinance_payload(ticker, 'info') or {}
            yfinance_data: StockFundamentalsSchema = {
                'ticker': ticker,
                'market_cap': self._to_finite_number(info.get('marketCap'), default=None),
                'pe_ratio': (
                    self._to_finite_number(info.get('trailingPE'), default=None)
                    if self._to_finite_number(info.get('trailingPE'), default=None) not in {0, 0.0}
                    else None
                ),
                'forward_pe': self._to_finite_number(info.get('forwardPE'), default=None),
                'peg_ratio': self._to_finite_number(info.get('pegRatio'), default=None),
                'eps': (
                    self._to_finite_number(info.get('trailingEps'), default=None)
                    if self._to_finite_number(info.get('trailingEps'), default=None) not in {0, 0.0}
                    else None
                ),
                'eps_ttm': (
                    self._to_finite_number(info.get('trailingEps'), default=None)
                    if self._to_finite_number(info.get('trailingEps'), default=None) not in {0, 0.0}
                    else None
                ),
                'eps_next_y': self._to_finite_number(info.get('forwardEps'), default=None),
                'beta': self._to_finite_number(info.get('beta'), default=None),
                'sector': info.get('sector'),
                'industry': info.get('industry'),
                'company_name': info.get('longName') or info.get('shortName'),
                # Normalize yfinance decimal margins/ownership (*100) and percentage D/E (/100)
                # to match Finviz / Module 20 units.
                'profit_margin': (
                    round(self._to_finite_number(info.get('profitMargins'), default=None) * 100.0, 4)
                    if self._to_finite_number(info.get('profitMargins'), default=None) is not None else None
                ),
                'operating_margin': (
                    round(self._to_finite_number(info.get('operatingMargins'), default=None) * 100.0, 4)
                    if self._to_finite_number(info.get('operatingMargins'), default=None) is not None else None
                ),
                'roe': (
                    round(self._to_finite_number(info.get('returnOnEquity'), default=None) * 100.0, 4)
                    if self._to_finite_number(info.get('returnOnEquity'), default=None) is not None else None
                ),
                'roa': (
                    round(self._to_finite_number(info.get('returnOnAssets'), default=None) * 100.0, 4)
                    if self._to_finite_number(info.get('returnOnAssets'), default=None) is not None else None
                ),
                'debt_eq': (
                    round(self._to_finite_number(info.get('debtToEquity'), default=None) / 100.0, 4)
                    if self._to_finite_number(info.get('debtToEquity'), default=None) is not None else None
                ),
                'insider_own': (
                    round(self._to_finite_number(info.get('heldPercentInsiders'), default=None) * 100.0, 4)
                    if self._to_finite_number(info.get('heldPercentInsiders'), default=None) is not None else None
                ),
                'inst_own': (
                    round(self._to_finite_number(info.get('heldPercentInstitutions'), default=None) * 100.0, 4)
                    if self._to_finite_number(info.get('heldPercentInstitutions'), default=None) is not None else None
                ),
                'short_float': (
                    round(self._to_finite_number(info.get('shortPercentOfFloat'), default=None) * 100.0, 4)
                    if self._to_finite_number(info.get('shortPercentOfFloat'), default=None) is not None else None
                ),
                'data_source': DataSource.YFINANCE,
            }
            if any(
                value not in (None, '')
                for key, value in yfinance_data.items()
                if key not in {'ticker', 'data_source'}
            ):
                self._record_fallback('stock_fundamentals', DataSource.YFINANCE)
                return yfinance_data
            self._record_fallback_failure(
                'stock_fundamentals', DataSource.YFINANCE, 'empty_or_invalid_response'
            )
        except Exception as exc:
            logger.warning("yfinance fundamentals failed for %s: %s", ticker, exc)
            self._record_api_failure(
                'yfinance', f"get_stock_fundamentals_primary: {exc}"
            )
            self._record_fallback_failure(
                'stock_fundamentals', DataSource.YFINANCE, str(exc)
            )

        # Keep the keyed API clients as later fallbacks for deployments where
        # both free/local sources return no company-info payload.
        finnhub_client = getattr(self, 'finnhub_client', None)
        if finnhub_client:
            try:
                self._rate_limit_delay()
                profile = finnhub_client.company_profile2(symbol=ticker)
                if profile:
                    fundamentals: StockFundamentalsSchema = {
                        'ticker': ticker,
                        'company_name': profile.get('name', ''),
                        'market_cap': (
                            profile.get('marketCapitalization', 0) * 1000000
                            if profile.get('marketCapitalization') else 0
                        ),
                        'sector': profile.get('finnhubIndustry', ''),
                        'industry': profile.get('finnhubIndustry', ''),
                        'data_source': DataSource.FINNHUB,
                    }
                    self._record_fallback('stock_fundamentals', DataSource.FINNHUB)
                    return fundamentals
            except Exception as exc:
                logger.warning("Finnhub fundamentals failed for %s: %s", ticker, exc)
                self._record_api_failure(
                    'Finnhub', f"get_stock_fundamentals_primary: {exc}"
                )
                self._record_fallback_failure(
                    'stock_fundamentals', DataSource.FINNHUB, str(exc)
                )

        alpha_client = getattr(self, 'alpha_vantage_client', None)
        if alpha_client:
            try:
                overview = alpha_client.get_company_overview(ticker)
                if overview:
                    fundamentals = {
                        'ticker': ticker,
                            'market_cap': overview.get('market_cap'),
                        'pe_ratio': overview.get('pe_ratio', 0),
                        'forward_pe': overview.get('forward_pe', 0),
                        'eps': overview.get('eps', 0),
                        'beta': overview.get('beta', 0),
                        'company_name': overview.get('company_name', ''),
                        'sector': overview.get('sector', ''),
                        'industry': overview.get('industry', ''),
                        'data_source': DataSource.ALPHA_VANTAGE,
                    }
                    self._record_fallback(
                        'stock_fundamentals', DataSource.ALPHA_VANTAGE
                    )
                    return fundamentals
            except Exception as exc:
                logger.warning(
                    "Alpha Vantage fundamentals failed for %s: %s", ticker, exc
                )
                self._record_api_failure(
                    'Alpha Vantage', f"get_stock_fundamentals_primary: {exc}"
                )
                self._record_fallback_failure(
                    'stock_fundamentals', DataSource.ALPHA_VANTAGE, str(exc)
                )
        return None

    def get_stock_fundamentals_primary(self, ticker: str) -> Optional[Dict[str, Any]]:
        """Return fundamentals with Finviz first and yfinance as fallback.

        Finnhub and Alpha Vantage remain last-resort API fallbacks.  This
        method never reads option-chain data from any of these providers.
        """
        logger.info("Fetching %s fundamentals (Finviz -> yfinance -> APIs)...", ticker)
        return self._get_fundamentals_preferred(ticker)

    def get_stock_advanced_from_ibkr(self, ticker: str) -> Optional[Dict[str, Any]]:
        """
        獲取股票進階數據（IBKR 專屬）

        職責：只負責 IBKR Tick 提供的進階指標
        主來源：IBKR Tick 104/106/232/456

        返回欄位：
        - historical_volatility_30d (HV-30, Tick 104)
        - implied_volatility_30d (IV-30, Tick 106)
        - dividend_yield (Tick 456)
        - annual_dividend (Tick 456)
        - mark_price (Tick 232)
        - hv_source, div_source, data_source

        注意：此函式不應被用作主股價來源

        Ref: option-data-review.md Section III.2, data_policy.py STOCK_ADVANCED_AUTHORITY
        """
        from data_layer.data_policy import DataSource, StockAdvancedSchema

        logger.info(f"獲取 {ticker} 進階數據（IBKR Advanced）...")

        if not (self.use_ibkr and self.ibkr_client and self.ibkr_client.is_connected()):
            logger.warning("! IBKR 未連接，無法獲取進階數據")
            return None

        try:
            ibkr_data = self.ibkr_client.get_stock_full_data(ticker)

            if ibkr_data:
                # Fix OPRA Review 1.3 & 1.4: IBKR 已返回 percentage 格式，不需要再 *100
                advanced: StockAdvancedSchema = {
                    'ticker': ticker,
                    'historical_volatility_30d': ibkr_data.get('historical_volatility_30d'),  # 已是 percentage
                    'implied_volatility_30d': ibkr_data.get('implied_volatility_30d'),  # 已是 percentage
                    'dividend_yield': ibkr_data.get('dividend_yield'),
                    'annual_dividend': ibkr_data.get('annual_dividend'),
                    'mark_price': ibkr_data.get('mark_price'),
                    'hv_source': ibkr_data.get('hv_source', DataSource.IBKR_TICK),
                    'div_source': ibkr_data.get('div_source', DataSource.IBKR_TICK),
                    'data_source': DataSource.IBKR_TICK,
                }

                logger.info(f"* 成功獲取 {ticker} 進階數據 (IBKR)")
                if advanced.get('historical_volatility_30d'):
                    logger.info(f"  HV-30: {advanced['historical_volatility_30d']:.2f}%")
                if advanced.get('dividend_yield'):
                    logger.info(f"  Div Yield: {advanced['dividend_yield']*100:.2f}%")

                self._record_fallback('stock_advanced', DataSource.IBKR_TICK)
                return advanced
            else:
                logger.warning("! IBKR 返回空數據")
                return None
        except Exception as e:
            logger.error(f"x IBKR 獲取進階數據失敗: {e}")
            self._record_api_failure('IBKR', f"get_stock_advanced_from_ibkr: {e}")
            return None

    def merge_stock_snapshot(
        self,
        quote: Optional[Dict[str, Any]] = None,
        fundamentals: Optional[Dict[str, Any]] = None,
        advanced: Optional[Dict[str, Any]] = None
    ) -> Optional[Dict[str, Any]]:
        """
        合併股票快照數據（欄位級合併）

        遵循 data_policy.py 定義的欄位權責，禁止錯誤覆蓋。

        合併規則：
        1. Quote 欄位優先級：Finnhub > Alpha Vantage > yfinance
        2. Fundamentals 欄位優先級：Finviz > Finnhub > Alpha Vantage
        3. Advanced 欄位優先級：IBKR Tick（獨佔）
        4. 禁止 Finviz/IBKR 覆蓋 Finnhub 的 current_price
        5. 記錄每個欄位的實際來源

        參數:
            quote: Quote 數據（來自 get_stock_quote_primary）
            fundamentals: Fundamentals 數據（來自 get_stock_fundamentals_primary）
            advanced: Advanced 數據（來自 get_stock_advanced_from_ibkr）

        返回:
            Dict: 完整的股票快照，包含 field_sources metadata

        Ref: option-data-review.md Section II.2
        """
        from data_layer.data_policy import DataSource, StockSnapshotSchema, assess_data_quality, STOCK_QUOTE_REQUIRED_FIELDS

        if not any([quote, fundamentals, advanced]):
            logger.error("x merge_stock_snapshot: 所有輸入都為 None")
            return None

        snapshot: StockSnapshotSchema = {}
        field_sources: Dict[str, str] = {}

        # 合併 Quote 數據
        if quote:
            for key, value in quote.items():
                if key not in ['data_source', 'data_timestamp', 'is_market_hours'] and value is not None:
                    snapshot[key] = value
                    field_sources[key] = quote.get('data_source', DataSource.UNKNOWN)

            # 保留 metadata
            if 'data_timestamp' in quote:
                snapshot['data_timestamp'] = quote['data_timestamp']
            if 'is_market_hours' in quote:
                snapshot['is_market_hours'] = quote['is_market_hours']

        # 合併 Fundamentals 數據（不覆蓋 Quote 欄位）
        if fundamentals:
            for key, value in fundamentals.items():
                if key not in ['data_source', 'ticker'] and value is not None:
                    # 只在欄位不存在時才添加
                    if key not in snapshot:
                        snapshot[key] = value
                        field_sources[key] = fundamentals.get('data_source', DataSource.UNKNOWN)

        # 合併 Advanced 數據（IBKR 專屬欄位）
        if advanced:
            for key, value in advanced.items():
                if key not in ['data_source', 'ticker', 'hv_source', 'div_source'] and value is not None:
                    snapshot[key] = value
                    field_sources[key] = advanced.get('data_source', DataSource.UNKNOWN)

        # 添加 metadata
        snapshot['field_sources'] = field_sources
        snapshot['data_quality'] = assess_data_quality(snapshot, STOCK_QUOTE_REQUIRED_FIELDS)

        logger.info(f"* 合併股票快照完成，數據質量: {snapshot['data_quality']}")
        logger.debug(f"  欄位來源: {field_sources}")

        return snapshot

    # ========================================================================
    # Dark Pool 數據獲取（Layer 2）
    # ========================================================================

    def get_dark_pool_data(
        self,
        ticker: str,
        duration_seconds: int = 60,
        min_block_size: int   = 10_000,
        method: str           = 'both',
    ) -> Optional[Dict[str, Any]]:
        """
        Layer 2：Dark Pool 數據聚合函式

        職責邊界：
          - 只負責呼叫 IBKR Layer 1 並做「資料清洗 + 欄位標準化」
          - 不做交易訊號決策（那是 Layer 3 DarkPoolAnalyzer 的職責）
          - 如果 IBKR 不可用，返回 None + 記錄 warning（不 fallback 其他來源）
            原因：Dark Pool 數據只有 IBKR 能提供，沒有等效替代源

        Field Authority Map（遵循 data_policy.py）：
          dp_volume    → IBKR ONLY（不可被其他來源覆蓋）
          dp_ratio     → IBKR ONLY
          vwap         → 優先 Tick 48 解析，備用 Tick 74
          block_trades → IBKR ONLY

        返回（標準化後的 DarkPoolSnapshot schema）：
            {
              'ticker':             str,
              'dp_volume':          int,        # 最佳 DP 量估計（consensus 優先）
              'dp_ratio':           float,      # 最佳 DP 比例 0-100%
              'dp_ratio_diff':      float,      # 差值法（方法 A）
              'dp_ratio_exchange':  float,      # 交易所過濾法（方法 B）
              'methods_agree':      bool,
              'vwap':               Optional[float],
              'block_count':        int,
              'block_volume':       int,
              'raw_ticks':          List[TickByTickData],  # 原始 DP tick
              'duration_seconds':   int,
              'data_source':        'ibkr_dp',
              'data_quality':       str,        # 'complete' | 'partial' | 'unavailable'
              'timestamp':          str,
              'warnings':           List[str],
            }
        """
        logger.info(f"DataFetcher: 獲取 {ticker} Dark Pool 數據 (duration={duration_seconds}s)...")

        # ── IBKR 可用性檢查 ──────────────────────────────────────
        if not self.ibkr_client or not self.ibkr_client.is_connected():
            logger.warning(f"! {ticker}: IBKR 不可用，Dark Pool 數據無法獲取")
            return None  # 無替代來源，直接 None

        # ── 呼叫 Layer 1 ─────────────────────────────────────────
        raw = self.ibkr_client.get_dark_pool_ticks(
            ticker=ticker,
            duration_seconds=duration_seconds,
            min_block_size=min_block_size,
            method=method,
        )

        if raw is None:
            logger.warning(f"! {ticker}: Layer 1 get_dark_pool_ticks() 返回 None")
            return None

        warnings = raw.get('warnings', [])

        # ── 選取最佳 DP 量估計 ────────────────────────────────────
        dp_volume_best = 0
        dp_ratio_best  = 0.0

        ratio_diff     = raw.get('dp_ratio_diff', 0.0)
        ratio_exchange = raw.get('dp_ratio_exchange', 0.0)
        consensus      = raw.get('dp_ratio_consensus')

        if consensus is not None:
            dp_ratio_best  = consensus
            # 量估計：取兩方法平均
            vol_diff = raw.get('dp_volume_diff', 0)
            vol_exch = raw.get('dp_volume_exchange', 0)
            dp_volume_best = (vol_diff + vol_exch) // 2
        elif ratio_diff > 0:
            dp_ratio_best  = ratio_diff
            dp_volume_best = raw.get('dp_volume_diff', 0)
        elif ratio_exchange > 0:
            dp_ratio_best  = ratio_exchange
            dp_volume_best = raw.get('dp_volume_exchange', 0)
        else:
            warnings.append("無法計算有效 DP ratio，兩方法均為 0")

        # ── 數據質量評估 ──────────────────────────────────────────
        has_diff     = raw.get('rt_volume_total', 0) > 0
        has_exchange = raw.get('dp_volume_exchange', 0) >= 0 and raw.get('dp_ticks') is not None

        if has_diff and has_exchange:
            data_quality = 'complete'
        elif has_diff or has_exchange:
            data_quality = 'partial'
        else:
            data_quality = 'unavailable'

        snapshot = {
            'ticker':            ticker,
            'dp_volume':         dp_volume_best,
            'dp_ratio':          round(dp_ratio_best, 2),
            'dp_ratio_diff':     round(ratio_diff, 2),
            'dp_ratio_exchange': round(ratio_exchange, 2),
            'methods_agree':     raw.get('methods_agree'),
            'vwap':              raw.get('vwap'),
            'block_count':       raw.get('dp_block_count', 0),
            'block_volume':      raw.get('dp_block_volume', 0),
            'raw_ticks':         raw.get('dp_ticks', []),
            'duration_seconds':  duration_seconds,
            'data_source':       'ibkr_dp',
            'data_quality':      data_quality,
            'timestamp':         raw.get('timestamp_end', ''),
            'warnings':          warnings,
        }

        # ── 注入 Session 標籤 ─────────────────────────────────────
        # 標記數據採集時的交易時段，讓報告可以顯示「此數據屬於夜盤/盤前時段」
        session = get_session_type()
        snapshot['session_type'] = session
        snapshot['is_overnight'] = session in ('overnight', 'premarket')

        if snapshot['is_overnight']:
            night_warning = (
                f"⚠️  Dark Pool 數據採集於非交易時段 ({session})，"
                f"可能缺乏成交數據。建議在正常交易時段 (09:30-16:15 ET) 重新獲取。"
            )
            snapshot['warnings'].append(night_warning)
            logger.warning(f"  ! {ticker} DP 數據採集於 {session} 時段，可靠性較低")

        logger.info(
            f"* DataFetcher DP: {ticker} "
            f"dp_ratio={snapshot['dp_ratio']}%, "
            f"volume={snapshot['dp_volume']}, "
            f"blocks={snapshot['block_count']}, "
            f"quality={data_quality}, "
            f"session={session}"
        )
        return snapshot


    # ========================================================================
    # 原有的 get_stock_info（保留以保持向後兼容）
    # 未來將逐步遷移到新的 get_stock_quote_primary + merge_stock_snapshot
    # ========================================================================

    def get_stock_info(self, ticker, **kwargs):
        """Return stock context while preserving quote source and freshness.

        External prices require a valid provider timestamp within the configured
        age limit. A Live IBKR snapshot can be used when external prices fail
        that gate; Finviz is fundamentals enrichment only.
        """
        logger.info(f"開始獲取 {ticker} 基本信息...")
        use_runtime_cache = kwargs.pop('use_runtime_cache', True)
        stock_info_cache_key = (
            str(ticker or '').upper(),
            bool(kwargs.get('include_dark_pool', False)),
            int(kwargs.get('dp_duration', 30) or 30),
            int(kwargs.get('dp_min_block', 10_000) or 10_000),
        )
        if use_runtime_cache:
            cached_stock_info = self._get_runtime_cache_entry(
                '_runtime_stock_info_cache',
                stock_info_cache_key,
            )
            if cached_stock_info is not None:
                logger.info("  使用 stock_info runtime cache...")
                return self._enforce_stock_quote_freshness(cached_stock_info)

        stock_data = None

        def attach_quote_source_observations(payload):
            if not payload:
                return payload
            result = dict(payload)
            observations = [
                item for item in self.get_runtime_quote_source_observations()
                if item.get('ticker') == str(ticker or '').upper()
            ]
            selected_source = str(
                result.get('current_price_source')
                or result.get('price_data_source')
                or result.get('data_source')
                or ''
            ).lower()

            def provider_matches(provider):
                provider = str(provider or '').lower()
                if 'ibkr' in selected_source:
                    return 'ibkr' in provider
                if 'finnhub' in selected_source:
                    return 'finnhub' in provider
                if 'alpha' in selected_source:
                    return 'alpha' in provider
                if 'yfinance' in selected_source or 'yahoo' in selected_source:
                    return 'yfinance' in provider or 'yahoo' in provider
                if 'massive' in selected_source:
                    return 'massive' in provider
                return bool(selected_source and provider == selected_source)

            for item in observations:
                item['selected_by_stock_info_policy'] = provider_matches(item.get('provider'))
                if item['selected_by_stock_info_policy']:
                    item['selection_reason'] = 'selected_by_stock_info_provider_policy'
                elif item.get('rejection_reason'):
                    item['selection_reason'] = 'not_selected_due_to_quote_quality'
                else:
                    item['selection_reason'] = 'not_selected_by_source_priority'
            result['quote_source_observations'] = observations
            return result

        # Resolve company fields through the same Finviz-first policy used by
        # the standalone fundamentals API. Quote fields below retain their
        # own provider and freshness rules, while these fields are overlaid at
        # the end so Finnhub/Alpha profile data cannot replace Finviz values.
        preferred_fundamentals = None
        try:
            preferred_fundamentals = self.get_stock_fundamentals_primary(ticker)
        except Exception as exc:
            logger.warning("Fundamentals lookup failed for %s: %s", ticker, exc)

        def apply_preferred_fundamentals(payload):
            if not payload or not preferred_fundamentals:
                return payload
            result = dict(payload)
            for key, value in preferred_fundamentals.items():
                if key not in {'ticker', 'data_source'} and value is not None:
                    result[key] = value
            result['fundamentals_data_source'] = preferred_fundamentals.get(
                'data_source'
            )
            return result

        # Finnhub is accepted only when its provider timestamp passes the
        # configured quote-age policy.
        if self.finnhub_client:
            try:
                logger.info("  使用 Finnhub API...")
                self._rate_limit_delay()

                # 獲取實時報價
                quote = self.finnhub_client.quote(ticker)

                quote_freshness = self._stamp_market_payload(
                    {'current_price': quote.get('c') if quote else None},
                    source_timestamp=quote.get('t') if quote else None,
                )
                quote_is_usable = bool(quote and is_usable_realtime(quote_freshness))
                if quote and quote.get('c') is not None and quote.get('c') > 0:
                    freshness = quote_freshness.get('freshness')
                    self._record_quote_source_observation(
                        ticker,
                        'Finnhub',
                        quote.get('c'),
                        source_timestamp=quote_freshness.get('source_timestamp'),
                        observed_at=quote_freshness.get('observed_at'),
                        freshness=freshness,
                        realtime_eligible=quote_is_usable,
                        quote_usable_for_execution=quote_is_usable,
                        rejection_reason=(None if quote_is_usable else {
                            'unknown': '來源時間戳缺失，無法驗證報價即時性',
                            'invalid': '來源時間戳格式無效',
                            'stale': '來源時間戳超出允許的新鮮度',
                        }.get(freshness, '未通過即時報價檢查')),
                    )
                if quote and not is_usable_realtime(quote_freshness):
                    self._record_fallback_failure(
                        'stock_info', 'Finnhub', quote_freshness.get('freshness')
                    )
                    quote = None

                if quote and quote.get('c') is not None and quote.get('c') > 0:  # 'c' = current price
                    # 獲取公司基本資料
                    profile = None
                    try:
                        profile = self.finnhub_client.company_profile2(symbol=ticker)
                    except:
                        pass

                    from datetime import datetime as _dt
                    stock_data = {
                        'ticker': ticker,
                        'current_price': quote.get('c'),  # current price
                        'open': quote.get('o'),  # open
                        # Fix: 改名 intraday_high/low，明確這是盤中未結算值（非歷史已確定值）
                        # 避免下游 ML/HV 計算誤用未結算盤中數據（倒推風險）
                        'intraday_high': quote.get('h', 0),   # ⚠️ 盤中最高（未結算）
                        'intraday_low': quote.get('l', 0),    # ⚠️ 盤中最低（未結算）
                        'high': quote.get('h', 0),            # 向後兼容保留
                        'low': quote.get('l', 0),             # 向後兼容保留
                        'previous_close': quote.get('pc'),  # previous close
                        'change': quote.get('d'),          # change
                        'change_percent': quote.get('dp'), # change percent
                        'volume': None,  # Finnhub quote 不提供 volume
                        'data_source': 'Finnhub',
                        'is_market_hours': True,              # 標記為盤中數據
                        'data_timestamp': quote.get('t'),
                        'source_timestamp': quote_freshness.get('source_timestamp'),
                        'observed_at': quote_freshness.get('observed_at'),
                        'freshness': quote_freshness.get('freshness'),
                        'data_age_seconds': quote_freshness.get('data_age_seconds'),
                    }

                    # 補充公司資料
                    if profile:
                        stock_data.update({
                            'company_name': profile.get('name', ''),
                            'market_cap': profile.get('marketCapitalization', 0) * 1000000 if profile.get('marketCapitalization') else None,
                            'sector': profile.get('finnhubIndustry', ''),
                            'industry': profile.get('finnhubIndustry', ''),
                            'country': profile.get('country', ''),
                            'exchange': profile.get('exchange', ''),
                            'ipo_date': profile.get('ipo', ''),
                            'logo': profile.get('logo', ''),
                            'weburl': profile.get('weburl', '')
                        })

                    logger.info(f"* 成功獲取 {ticker} 基本信息 (Finnhub)")
                    logger.info(f"  當前股價: ${stock_data['current_price']:.2f}")
                    self._record_fallback('stock_info', 'Finnhub')
                else:
                    logger.warning("! Finnhub 返回無效數據，降級到 Alpha Vantage")
                    self._record_fallback_failure('stock_info', 'Finnhub', '返回無效數據')
            except Exception as e:
                logger.warning(f"! Finnhub 獲取失敗: {e}，降級到 Alpha Vantage")
                self._record_api_failure('Finnhub', f"get_stock_info: {e}")
                self._record_fallback_failure('stock_info', 'Finnhub', str(e))

        def _has_core_fundamentals(payload: Optional[Dict[str, Any]]) -> bool:
            if not isinstance(payload, dict):
                return False
            has_valuation = (
                payload.get('pe_ratio') is not None
                or payload.get('eps') is not None
                or payload.get('market_cap') is not None
            )
            has_profile = bool(payload.get('sector') or payload.get('company_name'))
            return bool(has_valuation and has_profile)

        # H-04 & R2-M05: Overlay cached/preferred fundamentals BEFORE checking whether AV/Finviz are needed
        if stock_data:
            stock_data = apply_preferred_fundamentals(stock_data)
            stock_data = self._enforce_stock_quote_freshness(stock_data)

        # 方案2: Alpha Vantage（僅在缺少可用即時報價或核心基本面時才調用，H-04）
        need_av_quote = not (stock_data and stock_data.get('quote_usable_for_execution'))
        need_av_fundamentals = not _has_core_fundamentals(stock_data)
        if (
            (need_av_quote or need_av_fundamentals)
            and hasattr(self, 'alpha_vantage_client')
            and self.alpha_vantage_client
        ):
            try:
                logger.info("  使用 Alpha Vantage API...")
                quote_data = self.alpha_vantage_client.get_quote(ticker)

                if quote_data and quote_data.get('current_price') is not None and quote_data.get('current_price') > 0:
                    av_source_timestamp = (
                        quote_data.get('source_timestamp') or quote_data.get('timestamp')
                    )
                    av_freshness = self._stamp_market_payload(
                        {'current_price': quote_data.get('current_price')},
                        source_timestamp=av_source_timestamp,
                    )
                    av_quote_is_usable = is_usable_realtime(av_freshness)
                    av_freshness_status = av_freshness.get('freshness')
                    self._record_quote_source_observation(
                        ticker,
                        'Alpha Vantage',
                        quote_data.get('current_price'),
                        source_timestamp=av_freshness.get('source_timestamp'),
                        observed_at=av_freshness.get('observed_at'),
                        freshness=av_freshness_status,
                        realtime_eligible=av_quote_is_usable,
                        quote_usable_for_execution=av_quote_is_usable,
                        rejection_reason=(None if av_quote_is_usable else {
                            'unknown': '來源時間戳缺失，未採用作即時股價',
                            'invalid': '來源時間戳格式無效，未採用作即時股價',
                            'stale': '來源時間戳超出允許的新鮮度，未採用作即時股價',
                        }.get(av_freshness_status, '未通過即時報價檢查')),
                    )
                    # 嘗試獲取公司概況補充數據
                    overview = None
                    try:
                        overview = self.alpha_vantage_client.get_company_overview(ticker)
                    except:
                        pass

                    alpha_vantage_data = {
                        'ticker': ticker,
                        'current_price': quote_data.get('current_price'),
                        'open': quote_data.get('open'),
                        'high': quote_data.get('high'),
                        'low': quote_data.get('low'),
                        'volume': quote_data.get('volume'),
                        'previous_close': quote_data.get('previous_close'),
                        'change': quote_data.get('change'),
                        'change_percent': quote_data.get('change_percent'),
                        'source_timestamp': av_freshness.get('source_timestamp'),
                        'observed_at': av_freshness.get('observed_at'),
                        'freshness': av_freshness.get('freshness'),
                        'data_age_seconds': av_freshness.get('data_age_seconds'),
                        'realtime_eligible': av_quote_is_usable,
                        'quote_usable_for_execution': av_quote_is_usable,
                        'data_source': 'Alpha Vantage',
                    }

                    # 補充公司概況數據
                    if overview:
                        alpha_vantage_data.update({
                            'market_cap': overview.get('market_cap'),
                            'pe_ratio': overview.get('pe_ratio'),
                            'forward_pe': overview.get('forward_pe'),
                            'eps': overview.get('eps'),
                            'beta': overview.get('beta'),
                            'dividend_rate': overview.get('dividend_yield'),
                            'dividend_rate_unit': 'decimal_ratio',
                            'company_name': overview.get('company_name', ''),
                            'sector': overview.get('sector', ''),
                            'industry': overview.get('industry', ''),
                            'fifty_two_week_high': overview.get('52_week_high'),
                            'fifty_two_week_low': overview.get('52_week_low')
                        })

                    existing_source = stock_data.get('data_source') if stock_data else None
                    if stock_data:
                        stock_data = self._merge_with_priority(stock_data, alpha_vantage_data)
                        logger.info(f"* Alpha Vantage 補充完成，保留主來源: {existing_source}")
                    else:
                        stock_data = alpha_vantage_data
                        logger.info(f"* 成功獲取 {ticker} 基本信息 (Alpha Vantage)")
                        logger.info(f"  當前股價: ${alpha_vantage_data['current_price']:.2f}")
                        self._record_fallback('stock_info', 'Alpha Vantage')
                    # 不提早返回
                else:
                    logger.warning("! Alpha Vantage 返回無效數據，降級到 Finviz")
                    self._record_fallback_failure('stock_info', 'Alpha Vantage', '返回無效數據')
            except Exception as e:
                logger.warning(f"! Alpha Vantage 獲取失敗: {e}，降級到 Finviz")
                self._record_api_failure('Alpha Vantage', f"get_stock_info: {e}")
                self._record_fallback_failure('stock_info', 'Alpha Vantage', str(e))

        # Track any IBKR stock snapshot already fetched in this call to avoid duplicate subscriptions.
        ibkr_cached_full_data = None

        # R2-M05: If IBKR is already connected and external quote is still unusable, fetch IBKR live quote
        # BEFORE Finviz so IBKR live quote + cached preferred_fundamentals can skip redundant Finviz scraping.
        if (
            (not stock_data or not stock_data.get('quote_usable_for_execution'))
            and self.use_ibkr and self.ibkr_client and self.ibkr_client.is_connected()
        ):
            try:
                logger.info("  使用 IBKR 獲取股價與進階Tick (R2-M05 優先檢查)...")
                ibkr_data = self.ibkr_client.get_stock_full_data(ticker)
                ibkr_cached_full_data = ibkr_data
                if ibkr_data and ibkr_data.get('price') and ibkr_data['price'] > 0:
                    price = ibkr_data['price']
                    ibkr_stock_data = {
                        'ticker': ticker,
                        'current_price': price,
                        'last_price': ibkr_data.get('last_price'),
                        'previous_close': ibkr_data.get('previous_close'),
                        'bid': ibkr_data.get('bid'),
                        'ask': ibkr_data.get('ask'),
                        'volume': ibkr_data.get('volume'),
                        'open': ibkr_data.get('open'),
                        'high': ibkr_data.get('high'),
                        'low': ibkr_data.get('low'),
                        'dividend_rate': ibkr_data.get('dividend_yield'),
                        'dividend_rate_unit': 'decimal_ratio' if ibkr_data.get('dividend_yield') is not None else None,
                        'historical_volatility': ibkr_data.get('historical_volatility'),
                        'historical_volatility_30d': ibkr_data.get('historical_volatility_30d'),
                        'implied_volatility': ibkr_data.get('implied_volatility'),
                        'implied_volatility_30d': ibkr_data.get('implied_volatility_30d'),
                        'mark_price': ibkr_data.get('mark_price'),
                        'source_timestamp': ibkr_data.get('source_timestamp'),
                        'observed_at': ibkr_data.get('observed_at'),
                        'market_data_type': ibkr_data.get('market_data_type'),
                        'price_is_previous_close': ibkr_data.get('price_is_previous_close'),
                        'price_data_source': 'ibkr_tick',
                        'current_price_source': 'ibkr_live_tick',
                        'data_source': 'IBKR',
                    }
                    ibkr_stock_data = self._enforce_stock_quote_freshness(ibkr_stock_data)
                    self._record_quote_source_observation(
                        ticker,
                        'IBKR',
                        price,
                        source_timestamp=ibkr_stock_data.get('source_timestamp'),
                        observed_at=ibkr_stock_data.get('observed_at'),
                        freshness=ibkr_stock_data.get('freshness'),
                        realtime_eligible=ibkr_stock_data.get('realtime_eligible'),
                        quote_usable_for_execution=ibkr_stock_data.get('quote_usable_for_execution'),
                        market_data_type=ibkr_stock_data.get('market_data_type'),
                        rejection_reason=ibkr_stock_data.get('quote_freshness_warning'),
                    )
                    if ibkr_stock_data.get('quote_usable_for_execution'):
                        stock_data = self._merge_with_priority(ibkr_stock_data, stock_data or {})
                        logger.info(f"* 成功獲取 {ticker} 基本信息 (IBKR)")
                        logger.info(f"  當前股價: ${price:.2f}")
                        self._record_fallback('stock_info', 'IBKR')
                    elif not stock_data:
                        stock_data = ibkr_stock_data
            except Exception as e:
                logger.warning(f"! IBKR 優先獲取股價失敗: {e}")

        # R2-M05: Refresh fundamentals overlay & freshness before deciding whether Finviz is needed
        if stock_data:
            stock_data = apply_preferred_fundamentals(stock_data)
            stock_data = self._enforce_stock_quote_freshness(stock_data)

        # 方案3: 使用 Finviz（僅在尚未滿足報價或核心估值基本面時才抓取，H-04 & R2-M05）
        need_finviz = (
            not stock_data
            or not stock_data.get('quote_usable_for_execution')
            or not _has_core_fundamentals(stock_data)
            or (stock_data.get('pe_ratio') is None and stock_data.get('eps') is None)
        )
        if need_finviz and self._finviz_enabled() and hasattr(self, 'finviz_scraper') and self.finviz_scraper:
            try:
                logger.info("  使用 Finviz...")
                finviz_data = self._get_cached_finviz_fundamentals(ticker)

                if finviz_data:
                    # 驗證和補充 Finviz 數據
                    validated_data = self._validate_and_supplement_finviz_data(finviz_data, ticker)

                    if validated_data:
                        # 轉換為標準格式
                        finviz_stock_data = {
                            'ticker': ticker,
                            'current_price': validated_data.get('price'),
                            'open': None,  # Finviz 不提供當日開盤價
                            'high': None,
                            'low': None,
                            'volume': validated_data.get('volume'),
                            'market_cap': validated_data.get('market_cap'),
                            'pe_ratio': validated_data.get('pe'),
                            'forward_pe': validated_data.get('forward_pe'),
                            'peg_ratio': validated_data.get('peg'),
                            'dividend_rate': validated_data.get('dividend_yield'),
                            'eps': validated_data.get('eps_ttm'),
                            'eps_next_y': validated_data.get('eps_next_y'),
                            'beta': validated_data.get('beta'),
                            'atr': validated_data.get('atr'),
                            'rsi': validated_data.get('rsi'),
                            'company_name': validated_data.get('company_name'),
                            'sector': validated_data.get('sector'),
                            'industry': validated_data.get('industry'),
                            'target_price': validated_data.get('target_price'),
                            'profit_margin': validated_data.get('profit_margin'),
                            'operating_margin': validated_data.get('operating_margin'),
                            'roe': validated_data.get('roe'),
                            'roa': validated_data.get('roa'),
                            'debt_eq': validated_data.get('debt_eq'),
                            'dividend_rate_unit': 'percent',
                            'insider_own': validated_data.get('insider_own'),
                            'inst_own': validated_data.get('inst_own'),
                            'short_float': validated_data.get('short_float'),
                            'avg_volume': validated_data.get('avg_volume'),
                            'data_source': validated_data.get('data_source', 'Finviz'),
                            'missing_fields': validated_data.get('missing_fields', []),
                            'supplemented_fields': validated_data.get('supplemented_fields', []),
                            'data_quality': validated_data.get('data_quality', 'complete')
                        }

                        existing_source = stock_data.get('data_source') if stock_data else None
                        if stock_data:
                            stock_data = self._merge_with_priority(stock_data, finviz_stock_data)
                            logger.info(f"* Finviz 補充完成，保留主來源: {existing_source}")
                        else:
                            stock_data = finviz_stock_data
                            logger.info(f"* 成功獲取 {ticker} 基本信息 (Finviz)")
                            if finviz_stock_data.get('current_price') is not None:
                                logger.info(f"  當前股價: ${finviz_stock_data['current_price']:.2f}")
                        if finviz_stock_data['eps']:
                            logger.info(f"  EPS (TTM): ${finviz_stock_data['eps']:.2f}")
                        if finviz_stock_data['pe_ratio']:
                            logger.info(f"  P/E: {finviz_stock_data['pe_ratio']:.2f}")

                        # 記錄數據質量
                        if finviz_stock_data['data_quality'] != 'complete':
                            logger.warning(f"  ! 數據質量: {finviz_stock_data['data_quality']}")
                        if finviz_stock_data['supplemented_fields']:
                            logger.info(f"  i 補充字段: {', '.join(finviz_stock_data['supplemented_fields'])}")

                        if not existing_source:
                            self._record_fallback('stock_info', 'Finviz')
                        # 不提早返回
                    else:
                        logger.warning("! Finviz 數據驗證失敗，降級到 Yahoo Finance")
                        self._record_fallback_failure('stock_info', 'Finviz', '數據驗證失敗')
                else:
                    logger.warning("! Finviz 未返回數據，降級到 Yahoo Finance")
                    self._record_fallback_failure('stock_info', 'Finviz', '未返回數據')

            except Exception as e:
                logger.warning(f"! Finviz 獲取失敗: {e}，降級到 Yahoo Finance")
                self._record_api_failure('Finviz', f"get_stock_info: {e}")
                self._record_fallback_failure('stock_info', 'Finviz', str(e))

        if stock_data:
            stock_data = self._enforce_stock_quote_freshness(stock_data)

        # Refresh with IBKR if the external quote cannot be verified inside
        # the configured age limit and IBKR was not already queried above.
        if (
            ibkr_cached_full_data is None
            and (not stock_data or not stock_data.get('quote_usable_for_execution'))
            and self.use_ibkr and self.ibkr_client and self.ibkr_client.is_connected()
        ):
            try:
                logger.info("  使用 IBKR 獲取股價與進階Tick...")
                ibkr_data = self.ibkr_client.get_stock_full_data(ticker)
                ibkr_cached_full_data = ibkr_data

                if ibkr_data and ibkr_data.get('price') and ibkr_data['price'] > 0:
                    price = ibkr_data['price']
                    ibkr_stock_data = {
                        'ticker': ticker,
                        'current_price': price,
                        'last_price': ibkr_data.get('last_price'),
                        'previous_close': ibkr_data.get('previous_close'),
                        'bid': ibkr_data.get('bid'),
                        'ask': ibkr_data.get('ask'),
                        'volume': ibkr_data.get('volume'),
                        'open': ibkr_data.get('open'),
                        'high': ibkr_data.get('high'),
                        'low': ibkr_data.get('low'),
                        'dividend_rate': ibkr_data.get('dividend_yield'),
                        'dividend_rate_unit': 'decimal_ratio' if ibkr_data.get('dividend_yield') is not None else None,
                        'historical_volatility': ibkr_data.get('historical_volatility'),
                        'historical_volatility_30d': ibkr_data.get('historical_volatility_30d'),
                        'implied_volatility': ibkr_data.get('implied_volatility'),
                        'implied_volatility_30d': ibkr_data.get('implied_volatility_30d'),
                        'mark_price': ibkr_data.get('mark_price'),
                        'source_timestamp': ibkr_data.get('source_timestamp'),
                        'observed_at': ibkr_data.get('observed_at'),
                        'market_data_type': ibkr_data.get('market_data_type'),
                        'price_is_previous_close': ibkr_data.get('price_is_previous_close'),
                        'price_data_source': 'ibkr_tick',
                        'current_price_source': 'ibkr_live_tick',
                        'data_source': 'IBKR'
                    }
                    ibkr_stock_data = self._enforce_stock_quote_freshness(ibkr_stock_data)
                    self._record_quote_source_observation(
                        ticker,
                        'IBKR',
                        price,
                        source_timestamp=ibkr_stock_data.get('source_timestamp'),
                        observed_at=ibkr_stock_data.get('observed_at'),
                        freshness=ibkr_stock_data.get('freshness'),
                        realtime_eligible=ibkr_stock_data.get('realtime_eligible'),
                        quote_usable_for_execution=ibkr_stock_data.get('quote_usable_for_execution'),
                        market_data_type=ibkr_stock_data.get('market_data_type'),
                        rejection_reason=ibkr_stock_data.get('quote_freshness_warning'),
                    )
                    if ibkr_stock_data.get('quote_usable_for_execution'):
                        stock_data = self._merge_with_priority(ibkr_stock_data, stock_data or {})
                        logger.info(f"* 成功獲取 {ticker} 基本信息 (IBKR)")
                        logger.info(f"  當前股價: ${price:.2f}")
                        self._record_fallback('stock_info', 'IBKR')
                    elif not stock_data:
                        stock_data = ibkr_stock_data
                        logger.warning("! IBKR price observation is not fresh enough for execution")
                else:
                    logger.warning("! IBKR 返回無效股價")
            except Exception as e:
                logger.warning(f"! IBKR 獲取股價失敗: {e}")

        # 最終合併 IBKR 的高級數據防護網 (HV, Dividends, MarkPrice)
        # Task 2.2: Use _merge_with_priority() to preserve high-priority data
        if (
            stock_data and self.use_ibkr and self.ibkr_client and self.ibkr_client.is_connected()
            and stock_data.get('data_source') != 'IBKR'
        ):
            try:
                ibkr_data = ibkr_cached_full_data if ibkr_cached_full_data is not None else self.ibkr_client.get_stock_full_data(ticker)
                ibkr_cached_full_data = ibkr_data
                if ibkr_data:
                    if ibkr_data.get('price') and ibkr_data['price'] > 0:
                        ibkr_quote = self._enforce_stock_quote_freshness({
                            'current_price': ibkr_data.get('price'),
                            'current_price_source': 'ibkr_live_tick',
                            'price_data_source': 'ibkr_tick',
                            'data_source': 'IBKR',
                            'source_timestamp': ibkr_data.get('source_timestamp'),
                            'observed_at': ibkr_data.get('observed_at'),
                            'market_data_type': ibkr_data.get('market_data_type'),
                            'price_is_previous_close': ibkr_data.get('price_is_previous_close'),
                        })
                        self._record_quote_source_observation(
                            ticker,
                            'IBKR',
                            ibkr_data.get('price'),
                            source_timestamp=ibkr_quote.get('source_timestamp'),
                            observed_at=ibkr_quote.get('observed_at'),
                            freshness=ibkr_quote.get('freshness'),
                            realtime_eligible=ibkr_quote.get('realtime_eligible'),
                            quote_usable_for_execution=ibkr_quote.get('quote_usable_for_execution'),
                            market_data_type=ibkr_quote.get('market_data_type'),
                            rejection_reason=ibkr_quote.get('quote_freshness_warning'),
                        )
                    # Use field-level priority merge: stock_data (higher priority) + ibkr_data (lower priority)
                    stock_data = self._merge_with_priority(stock_data, ibkr_data)
            except Exception as e:
                logger.debug(f"合併 IBKR 進階 Tick 時發生錯誤: {e}")

        # ── Dark Pool 數據（可選，需 IBKR + 明確要求） ──────────────
        # 預設不自動獲取（duration=60s 會阻塞主流程）
        # 呼叫方透過 include_dark_pool=True 顯式請求
        # 使用方式: get_stock_info(ticker, include_dark_pool=True, dp_duration=30)
        if stock_data and kwargs.get('include_dark_pool', False):
            try:
                dp_data = self.get_dark_pool_data(
                    ticker=ticker,
                    duration_seconds=kwargs.get('dp_duration', 30),
                    min_block_size=kwargs.get('dp_min_block', 10_000),
                )
                if dp_data:
                    stock_data['dark_pool'] = dp_data
                    # 欄位級提升（下游可直接用）
                    stock_data['dp_ratio']      = dp_data['dp_ratio']
                    stock_data['vwap']          = dp_data['vwap']
                    stock_data['dp_block_count'] = dp_data['block_count']
                    logger.info(f"  + Dark Pool 數據已整合: DP ratio={dp_data['dp_ratio']}%")
            except Exception as e:
                logger.warning(f"! Dark Pool 數據獲取失敗: {e}")

        # 如果前面的主要來源都成功了，返回結果
        stock_data = apply_preferred_fundamentals(stock_data)
        if stock_data and ibkr_cached_full_data is not None:
            stock_data['_ibkr_live_data'] = ibkr_cached_full_data
        if stock_data and stock_data.get('quote_usable_for_execution'):
            return self._cache_and_return_runtime_payload(
                '_runtime_stock_info_cache',
                stock_info_cache_key,
                attach_quote_source_observations(stock_data),
                enabled=use_runtime_cache,
            )

        # 方案4: 降级到 Massive API（僅在顯式啟用且前面全部未取得報價時才使用，且不覆寫既有 stock_data，H-01）
        if (
            not stock_data
            and bool(getattr(settings, 'ENABLE_MASSIVE_FALLBACK', False))
            and hasattr(self, 'massive_api_client')
            and self.massive_api_client
        ):
            try:
                logger.info("  使用 Massive API...")
                quote_data = self.massive_api_client.get_quote(ticker)

                if quote_data and quote_data.get('current_price') is not None and quote_data.get('current_price') > 0:
                    # 嘗試獲取公司信息補充數據
                    company_info = None
                    try:
                        company_info = self.massive_api_client.get_company_info(ticker)
                    except:
                        pass

                    stock_data = {
                        'ticker': ticker,
                        'current_price': quote_data.get('current_price'),
                        'open': quote_data.get('open'),
                        'high': quote_data.get('high'),
                        'low': quote_data.get('low'),
                        'volume': quote_data.get('volume'),
                        'previous_close': quote_data.get('previous_close'),
                        'data_source': 'Massive API'
                    }
                    stock_data = self._stamp_market_payload(
                        stock_data,
                        source_timestamp=(
                            quote_data.get('source_timestamp')
                            or quote_data.get('timestamp')
                            or quote_data.get('t')
                        ),
                    )
                    stock_data['realtime_eligible'] = is_usable_realtime(stock_data)

                    # 補充公司信息
                    if company_info:
                        stock_data.update({
                            'market_cap': company_info.get('market_cap'),
                            'pe_ratio': company_info.get('pe_ratio'),
                            'eps': company_info.get('eps'),
                            'beta': company_info.get('beta'),
                            'dividend_rate': company_info.get('dividend_yield'),
                            'dividend_rate_unit': 'decimal_ratio',
                            'company_name': company_info.get('company_name', ''),
                            'sector': company_info.get('sector', ''),
                            'industry': company_info.get('industry', '')
                        })

                    stock_data = self._enforce_stock_quote_freshness(stock_data)
                    self._record_quote_source_observation(
                        ticker,
                        'Massive API',
                        quote_data.get('current_price'),
                        source_timestamp=stock_data.get('source_timestamp'),
                        observed_at=stock_data.get('observed_at'),
                        freshness=stock_data.get('freshness'),
                        realtime_eligible=stock_data.get('realtime_eligible'),
                        quote_usable_for_execution=stock_data.get('quote_usable_for_execution'),
                        rejection_reason=stock_data.get('quote_freshness_warning'),
                    )
                    if stock_data.get('quote_usable_for_execution'):
                        stock_data = apply_preferred_fundamentals(stock_data)
                        logger.info(f"* 成功獲取 {ticker} 基本信息 (Massive API)")
                        logger.info(f"  當前股價: ${stock_data['current_price']:.2f}")
                        self._record_fallback('stock_info', 'Massive API')
                        return self._cache_and_return_runtime_payload(
                            '_runtime_stock_info_cache',
                            stock_info_cache_key,
                            attach_quote_source_observations(stock_data),
                            enabled=use_runtime_cache,
                        )
                    self._record_fallback_failure('stock_info', 'Massive API', stock_data.get('freshness'))
                else:
                    logger.warning("! Massive API 返回無效數據，降級到 yfinance")
                    self._record_fallback_failure('stock_info', 'Massive API', '返回無效數據')
            except Exception as e:
                logger.warning(f"! Massive API 獲取失敗: {e}，降級到 yfinance")
                self._record_api_failure('Massive API', f"get_stock_info: {e}")
                self._record_fallback_failure('stock_info', 'Massive API', str(e))

        # 方案5: 降级到 yfinance（最後備用；H-04: 若已有有效股價且非空則不無條件重打 yfinance）
        need_yfinance_fallback = (
            not stock_data
            or stock_data.get('current_price') is None
            or (
                not stock_data.get('quote_usable_for_execution')
                and stock_data.get('data_source') != 'IBKR'
                and not _has_core_fundamentals(stock_data)
            )
        )
        if need_yfinance_fallback:
            try:
                self._rate_limit_delay()
                logger.info("  使用 yfinance (最後備用)...")
                info = self._get_cached_yfinance_payload(ticker, 'info') or {}
                current_price = self._first_positive_number(
                    info.get('currentPrice'),
                    info.get('regularMarketPrice'),
                    default=None,
                )

                yahoo_stock_data = {
                    'ticker': ticker,
                    'current_price': current_price,
                    'current_price_source': 'yfinance',
                    'open': self._to_finite_number(info.get('open'), default=None),
                    'high': self._to_finite_number(info.get('dayHigh'), default=None),
                    'low': self._to_finite_number(info.get('dayLow'), default=None),
                    'volume': self._to_finite_number(info.get('volume'), default=None, cast=int),
                    'market_cap': self._to_finite_number(info.get('marketCap'), default=None),
                    'pe_ratio': self._to_finite_number(info.get('trailingPE'), default=None),
                    'dividend_rate': self._to_finite_number(info.get('dividendRate'), default=None),
                    'dividend_rate_unit': 'annual_per_share',
                    'eps': (
                        self._to_finite_number(info.get('trailingEps'), default=None)
                        if self._to_finite_number(info.get('trailingEps'), default=None) not in {0, 0.0}
                        else None
                    ),
                    'fifty_two_week_high': self._to_finite_number(info.get('fiftyTwoWeekHigh'), default=None),
                    'fifty_two_week_low': self._to_finite_number(info.get('fiftyTwoWeekLow'), default=None),
                    'beta': self._to_finite_number(info.get('beta'), default=None),
                    'company_name': info.get('longName', ''),
                    'sector': info.get('sector', ''),
                    'industry': info.get('industry', ''),
                    'data_source': 'yfinance'
                }
                yahoo_stock_data = self._stamp_market_payload(
                    yahoo_stock_data,
                    source_timestamp=info.get('regularMarketTime') or info.get('regularMarketTimestamp'),
                )
                yahoo_stock_data['realtime_eligible'] = is_usable_realtime(yahoo_stock_data)
                yahoo_stock_data = self._enforce_stock_quote_freshness(yahoo_stock_data)
                self._record_quote_source_observation(
                    ticker,
                    'yfinance',
                    current_price,
                    source_timestamp=yahoo_stock_data.get('source_timestamp'),
                    observed_at=yahoo_stock_data.get('observed_at'),
                    freshness=yahoo_stock_data.get('freshness'),
                    realtime_eligible=yahoo_stock_data.get('realtime_eligible'),
                    quote_usable_for_execution=yahoo_stock_data.get('quote_usable_for_execution'),
                    rejection_reason=yahoo_stock_data.get('quote_freshness_warning'),
                )
                # Keep existing higher-priority source (e.g. IBKR) as primary target; yfinance only fills gaps.
                stock_data = self._merge_with_priority(stock_data or {}, yahoo_stock_data)
                stock_data = apply_preferred_fundamentals(stock_data)
                stock_data = self._enforce_stock_quote_freshness(stock_data)

                logger.info(f"* 成功獲取 {ticker} 基本信息 (yfinance)")
                if stock_data.get('current_price') is not None:
                    logger.info(f"  當前股價: ${stock_data['current_price']:.2f}")
                if stock_data.get('pe_ratio'):
                    logger.info(f"  市盈率: {stock_data['pe_ratio']:.2f}")
                if stock_data.get('eps'):
                    logger.info(f"  EPS: ${stock_data['eps']:.2f}")
                self._record_fallback('stock_info', 'yfinance')

                return self._cache_and_return_runtime_payload(
                    '_runtime_stock_info_cache',
                    stock_info_cache_key,
                    attach_quote_source_observations(stock_data),
                    enabled=use_runtime_cache,
                )

            except Exception as e:
                logger.error(f"x 獲取 {ticker} 基本信息失敗: {e}")
                self._record_api_failure('yfinance', f"get_stock_info: {e}")

        # A quote with unknown provenance may still be useful for diagnostics
        # or historical calculations, but it must retain the explicit false
        # execution flag rather than disappearing as if no data existed.
        if stock_data:
            stock_data = apply_preferred_fundamentals(stock_data)
            stock_data = self._enforce_stock_quote_freshness(stock_data)
            stock_data['realtime_eligible'] = False
            return self._cache_and_return_runtime_payload(
                '_runtime_stock_info_cache',
                stock_info_cache_key,
                attach_quote_source_observations(stock_data),
                enabled=use_runtime_cache,
            )

        # 最終檢查: 如果所有來源都失敗
        logger.error(f"x 無法獲取 {ticker} 基本信息 (所有來源失敗)")
        self._record_fallback_failure('stock_info', 'All Sources', '全部失敗')
        return None

    def get_historical_data(self, ticker, period='1mo', interval='1d', max_retries=3):
        key = f"historical:{str(ticker or '').upper()}:{period}:{interval}"
        cached = self._get_runtime_cache_entry('_runtime_historical_cache', key)
        if cached is not None:
            return cached
        invalid_cache = getattr(self, '_runtime_historical_invalid_cache', None)
        if not isinstance(invalid_cache, dict):
            invalid_cache = {}
        invalid_ts = invalid_cache.get(key)
        if invalid_ts is not None and (time.time() - invalid_ts) < 120.0:
            self._record_runtime_fetch(
                f"_runtime_historical_cache:{key}",
                event='cache_hit',
                source='invalid_payload',
            )
            return None
        result = self._get_historical_data_uncached(ticker, period, interval, max_retries)
        if result is not None:
            result = self._normalize_historical_ohlcv(
                result, ticker=ticker, requested_period=period,
                requested_interval=interval,
            )
        if result is not None:
            invalid_cache.pop(key, None)
            self._runtime_historical_invalid_cache = invalid_cache
            return self._cache_and_return_runtime_payload('_runtime_historical_cache', key, result)
        invalid_cache[key] = time.time()
        self._runtime_historical_invalid_cache = invalid_cache
        self._record_runtime_fetch(
            f"_runtime_historical_cache:{key}",
            event='fetch',
            source='invalid_payload',
        )
        return result

    @staticmethod
    def _normalize_historical_ohlcv(
        data, ticker=None, requested_period=None, requested_interval=None,
        source=None, source_timezone=None,
    ):
        """Return sorted, validated OHLCV bars with canonical column names."""
        if data is None:
            return None
        try:
            frame = data.copy() if isinstance(data, pd.DataFrame) else pd.DataFrame(data)
        except Exception:
            return None
        if frame.empty or len(frame.index) == 0:
            return None

        canonical_fields = ('Open', 'High', 'Low', 'Close', 'Volume')
        ticker_key = str(ticker or '').strip().lower()
        normalized = pd.DataFrame(index=frame.index)
        source_columns = list(frame.columns)
        for field in canonical_fields:
            matches = []
            for position, column in enumerate(source_columns):
                parts = column if isinstance(column, tuple) else (column,)
                normalized_parts = [str(part).strip().lower() for part in parts]
                if field.lower() in normalized_parts:
                    ticker_match = bool(ticker_key and ticker_key in normalized_parts)
                    matches.append((not ticker_match, position))
            if matches:
                _, selected_position = min(matches)
                normalized[field] = frame.iloc[:, selected_position]

        if any(field not in normalized.columns for field in canonical_fields):
            return None

        index = pd.Index(frame.index)
        if pd.api.types.is_numeric_dtype(index.dtype):
            numeric_index = pd.to_numeric(index, errors='coerce')
            median_value = float(numeric_index.dropna().median()) if numeric_index.notna().any() else 0.0
            unit = 'ms' if abs(median_value) >= 1e11 else 's' if abs(median_value) >= 1e8 else None
            parsed_index = pd.to_datetime(index, unit=unit, errors='coerce') if unit else pd.to_datetime(index, errors='coerce')
        else:
            parsed_index = pd.to_datetime(index, errors='coerce')
        normalized.index = parsed_index
        normalized = normalized.loc[~normalized.index.isna()]
        if normalized.empty:
            return None

        for field in canonical_fields:
            normalized[field] = pd.to_numeric(normalized[field], errors='coerce')
        prices = normalized[['Open', 'High', 'Low', 'Close']]
        finite_prices = prices.apply(
            lambda column: column.map(lambda value: pd.notna(value) and float('-inf') < float(value) < float('inf'))
        ).all(axis=1)
        coherent_prices = (
            (prices > 0).all(axis=1)
            & (normalized['High'] >= normalized['Low'])
            & (normalized['High'] >= prices[['Open', 'Close']].max(axis=1))
            & (normalized['Low'] <= prices[['Open', 'Close']].min(axis=1))
            & (normalized['Volume'] >= 0)
        )
        normalized = normalized.loc[finite_prices & coherent_prices]
        normalized = normalized.sort_index()
        normalized = normalized.loc[~normalized.index.duplicated(keep='last')]
        if normalized.empty:
            return None

        inherited_attrs = dict(getattr(frame, 'attrs', {}) or {})
        normalized.attrs.update(inherited_attrs)
        resolved_source = source or inherited_attrs.get('data_source') or inherited_attrs.get('source') or 'unknown'
        resolved_interval = (
            requested_interval
            or inherited_attrs.get('requested_interval')
            or inherited_attrs.get('interval')
            or inherited_attrs.get('bar_interval')
            or 'unknown'
        )
        resolved_timezone = (
            source_timezone
            or inherited_attrs.get('source_timezone')
            or inherited_attrs.get('timezone')
        )
        if not resolved_timezone:
            index_timezone = getattr(normalized.index, 'tz', None)
            resolved_timezone = str(index_timezone) if index_timezone is not None else 'unknown'
        try:
            first_timestamp = normalized.index[0]
            last_timestamp = normalized.index[-1]
            first_timestamp_text = first_timestamp.isoformat()
            last_timestamp_text = last_timestamp.isoformat()
        except (AttributeError, IndexError, TypeError):
            first_timestamp_text = None
            last_timestamp_text = None
        normalized.attrs['data_source'] = resolved_source
        normalized.attrs['historical_data_lineage'] = {
            'ticker': str(ticker or inherited_attrs.get('ticker') or '').upper() or None,
            'source': resolved_source,
            'requested_period': requested_period or inherited_attrs.get('requested_period'),
            'requested_interval': resolved_interval,
            'bar_interval': resolved_interval,
            'source_timezone': resolved_timezone,
            'returned_rows': int(len(normalized)),
            'first_bar_timestamp': first_timestamp_text,
            'last_bar_timestamp': last_timestamp_text,
            'timestamp_timezone': (
                str(getattr(normalized.index, 'tz', None))
                if getattr(normalized.index, 'tz', None) is not None else 'naive'
            ),
            'index_is_monotonic_increasing': bool(normalized.index.is_monotonic_increasing),
            'duplicate_timestamp_count': int(normalized.index.duplicated().sum()),
        }
        normalized.attrs['ohlcv_validation'] = {
            'status': 'valid',
            'rows_returned': len(normalized),
            'columns': list(canonical_fields),
            'lineage': dict(normalized.attrs['historical_data_lineage']),
        }
        return normalized

    def _get_historical_data_uncached(self, ticker, period='1mo', interval='1d', max_retries=3):
        """
        獲取歷史OHLCV數據（支持多數據源降級）

        降級順序: Finnhub → IBKR → yfinance → Yahoo Finance V2 → Alpha Vantage → Massive API → RapidAPI

        Finnhub 作為技術分析主來源，優先使用

        參數:
            ticker: 股票代碼
            period: 時間週期 ('1d', '5d', '1mo', '3mo', '1y')
            interval: K線間隔 ('1m', '5m', '15m', '30m', '60m', '1d')
            max_retries: 最大重試次數（默認3次）

        返回: DataFrame
        """
        logger.info(f"開始獲取 {ticker} 歷史數據... (週期: {period}, 間隔: {interval})")

        # 方案0: 最高優先級 - Finnhub（技術分析主來源）
        if self.finnhub_client and interval in ['1d', 'D']:  # Finnhub 主要支持日線數據
            try:
                logger.info("  使用 Finnhub API (最高優先級 - 技術分析主來源)...")

                # 將 period 轉換為天數
                period_days = {
                    '1d': 1, '5d': 5, '1mo': 30, '3mo': 90,
                    '6mo': 180, '1y': 365, '2y': 730, '5y': 1825
                }
                days = period_days.get(period, 200)

                hist = self.get_finnhub_candles(ticker, resolution='D', days=days)
                if hist is not None and not hist.empty:
                    hist = self._normalize_historical_ohlcv(
                        hist, ticker=ticker, requested_period=period,
                        requested_interval=interval, source='Finnhub',
                    )

                if hist is not None and not hist.empty:
                    logger.info(f"* 成功獲取 {ticker} 的 {len(hist)} 條歷史記錄 (Finnhub)")
                    self._record_fallback('historical_data', 'Finnhub')
                    return hist
                else:
                    logger.warning("! Finnhub 返回空數據，降級到 IBKR")
                    self._record_fallback_failure('historical_data', 'Finnhub', '返回空數據')
            except Exception as e:
                logger.warning(f"! Finnhub 獲取失敗: {e}，降級到 IBKR")
                self._record_api_failure('Finnhub', f"get_historical_data: {e}")
                self._record_fallback_failure('historical_data', 'Finnhub', str(e))

        # 方案1: IBKR（第二優先級）
        # 方案1: IBKR（第二優先級）
        if self.ibkr_client and self.ibkr_client.is_connected():
            try:
                logger.info("  使用 IBKR API (第二優先級)...")
                hist = self.ibkr_client.get_historical_data(ticker, period=period, interval=interval)
                if hist is not None and not hist.empty:
                    hist = self._normalize_historical_ohlcv(
                        hist, ticker=ticker, requested_period=period,
                        requested_interval=interval, source='IBKR',
                    )

                if hist is not None and not hist.empty:
                    logger.info(f"* 成功獲取 {ticker} 的 {len(hist)} 條歷史記錄 (IBKR)")
                    self._record_fallback('historical_data', 'IBKR')
                    return hist
                else:
                    logger.warning("! IBKR 返回空數據，降級到 yfinance")
                    self._record_fallback_failure('historical_data', 'IBKR', '返回空數據')
            except Exception as e:
                logger.warning(f"! IBKR 獲取失敗: {e}，降級到 yfinance")
                self._record_api_failure('IBKR', f"get_historical_data: {e}")
                self._record_fallback_failure('historical_data', 'IBKR', str(e))

        return self._get_historical_data_fallbacks(ticker, period, interval)

    def _get_historical_data_fallbacks(self, ticker, period, interval, *, minimum_bars=1):
        """Try secondary historical providers without repeating IBKR or Finnhub."""
        # 方案2: yfinance（第三優先級 - 使用 curl_cffi，更不容易被限流）
        # 2025-12-07: 將 yfinance 提升到 Yahoo Finance V2 之前，因為 yfinance 0.2.66 有更好的 429 處理
        try:
            logger.info(f"  使用 yfinance 獲取歷史數據...")
            stock = self._get_cached_yfinance_ticker(ticker)
            hist = stock.history(period=period, interval=interval, auto_adjust=False)
            hist = self._normalize_historical_ohlcv(
                hist, ticker=ticker, requested_period=period,
                requested_interval=interval, source='yfinance',
            )

            if hist is not None and len(hist) >= minimum_bars:
                logger.info(f"* 成功獲取 {ticker} 的 {len(hist)} 條歷史記錄 (yfinance)")
                self._record_fallback('historical_data', 'yfinance')
                return hist
            else:
                logger.warning(f"! yfinance 未獲得 {ticker} 的歷史數據，降級到 Yahoo Finance V2")
                self._record_fallback_failure('historical_data', 'yfinance', '未獲得數據')
        except Exception as e:
            logger.warning(f"! yfinance 獲取失敗: {e}，降級到 Yahoo Finance V2")
            self._record_api_failure('yfinance', f"get_historical_data: {e}")
            self._record_fallback_failure('historical_data', 'yfinance', str(e))

        # 方案3: Yahoo Finance V2（第四優先級 - 備用）
        if self.yahoo_v2_client:
            try:
                logger.info(f"  使用 Yahoo Finance V2 獲取歷史數據...")

                response = self.yahoo_v2_client.get_historical_data(ticker, period=period, interval=interval)

                if response and 'chart' in response:
                    result = response['chart'].get('result', [])
                    if result and len(result) > 0:
                        data = result[0]
                        timestamps = data.get('timestamp', [])
                        indicators = data.get('indicators', {})
                        quote = indicators.get('quote', [{}])[0]

                        if timestamps and quote:
                            hist = pd.DataFrame({
                                'Open': quote.get('open', []),
                                'High': quote.get('high', []),
                                'Low': quote.get('low', []),
                                'Close': quote.get('close', []),
                                'Volume': quote.get('volume', [])
                            }, index=pd.to_datetime(timestamps, unit='s'))

                            # 移除 NaN 行
                            hist = hist.dropna()
                            hist = self._normalize_historical_ohlcv(
                                hist, ticker=ticker, requested_period=period,
                                requested_interval=interval, source='Yahoo Finance V2',
                            )

                            if hist is not None and len(hist) >= minimum_bars:
                                logger.info(f"* 成功獲取 {ticker} 的 {len(hist)} 條歷史記錄 (Yahoo Finance V2)")
                                self._record_fallback('historical_data', 'Yahoo Finance V2')
                                return hist

                logger.warning(f"! Yahoo Finance V2 未獲得 {ticker} 的歷史數據，降級到 Alpha Vantage")
                self._record_fallback_failure('historical_data', 'Yahoo Finance V2', '未獲得數據')

            except Exception as e:
                logger.warning(f"! Yahoo Finance V2 獲取失敗: {e}，降級到 Alpha Vantage")
                self._record_api_failure('Yahoo Finance V2', f"get_historical_data: {e}")
                self._record_fallback_failure('historical_data', 'Yahoo Finance V2', str(e))

        # 方案4: Alpha Vantage（第五優先級）
        # 方案4: 降級到 Alpha Vantage (僅限日線；避免將日線誤標為盤中 K 線)
        is_intraday_request = str(interval or '1d').strip().lower() not in {'1d', '1day', 'day', 'daily', '1wk', '1mo'}
        if hasattr(self, 'alpha_vantage_client') and self.alpha_vantage_client and not is_intraday_request:
            try:
                logger.info(f"  使用 Alpha Vantage 獲取歷史數據...")

                # 根據 period 決定 outputsize
                outputsize = 'full' if period in ['1y', '2y', '5y', 'max'] else 'compact'

                hist = self.alpha_vantage_client.get_daily_prices(ticker, outputsize=outputsize)
                if hist is not None and not hist.empty:
                    hist = self._normalize_historical_ohlcv(
                        hist, ticker=ticker, requested_period=period,
                        requested_interval=interval, source='Alpha Vantage',
                    )

                if hist is not None and len(hist) >= minimum_bars:
                    logger.info(f"* 成功獲取 {ticker} 的 {len(hist)} 條歷史記錄 (Alpha Vantage)")
                    self._record_fallback('historical_data', 'Alpha Vantage')
                    return hist
                else:
                    logger.warning(f"! Alpha Vantage 未獲得 {ticker} 的歷史數據，降級到 yfinance")
                    self._record_fallback_failure('historical_data', 'Alpha Vantage', '未獲得數據')

            except Exception as e:
                logger.warning(f"! Alpha Vantage 獲取失敗: {e}，降級到 yfinance")
                self._record_api_failure('Alpha Vantage', f"get_historical_data: {e}")
                self._record_fallback_failure('historical_data', 'Alpha Vantage', str(e))

        # 方案5: yfinance 已在上面嘗試過，這裡跳過
        # 2025-12-07: yfinance 已提升到第二優先級，不需要在這裡重複嘗試
        logger.info("  yfinance 已在上面嘗試過，降級到 Massive API...")

        # 方案6: 降級到 Massive API (僅限日線)
        if hasattr(self, 'massive_api_client') and self.massive_api_client and not is_intraday_request:
            try:
                logger.info(f"  使用 Massive API 獲取歷史數據...")

                # 根據 period 計算天數
                period_days = {
                    '1d': 1, '5d': 5, '1mo': 30, '3mo': 90,
                    '6mo': 180, '1y': 365, '2y': 730, '5y': 1825
                }
                days = period_days.get(period, 100)

                hist = self.massive_api_client.get_daily_prices(ticker, days=days)
                if hist is not None and not hist.empty:
                    hist = self._normalize_historical_ohlcv(
                        hist, ticker=ticker, requested_period=period,
                        requested_interval=interval, source='Massive API',
                    )

                if hist is not None and len(hist) >= minimum_bars:
                    logger.info(f"* 成功獲取 {ticker} 的 {len(hist)} 條歷史記錄 (Massive API)")
                    self._record_fallback('historical_data', 'Massive API')
                    return hist
                else:
                    logger.warning(f"! Massive API 未獲得 {ticker} 的歷史數據，降級到 RapidAPI")
                    self._record_fallback_failure('historical_data', 'Massive API', '未獲得數據')

            except Exception as e:
                logger.warning(f"! Massive API 獲取失敗: {e}，降級到 RapidAPI")
                self._record_api_failure('Massive API', f"get_historical_data: {e}")
                self._record_fallback_failure('historical_data', 'Massive API', str(e))

        # 方案7: 降級到 RapidAPI（最後備用；僅限日線）
        if hasattr(self, 'rapidapi_client') and self.rapidapi_client and not is_intraday_request:
            try:
                logger.info(f"  使用 RapidAPI 獲取歷史數據...")

                response = self.rapidapi_client.get_historical_data(ticker, period=period)

                if response and response.get('body'):
                    body = response['body']

                    # 解析 RapidAPI 歷史數據
                    if isinstance(body, list) and len(body) > 0:
                        hist = pd.DataFrame(body)

                        # 標準化列名
                        column_mapping = {
                            'date': 'Date',
                            'open': 'Open',
                            'high': 'High',
                            'low': 'Low',
                            'close': 'Close',
                            'volume': 'Volume'
                        }

                        for old_name, new_name in column_mapping.items():
                            if old_name in hist.columns:
                                hist.rename(columns={old_name: new_name}, inplace=True)

                        # 設置日期索引
                        if 'Date' in hist.columns:
                            hist['Date'] = pd.to_datetime(hist['Date'])
                            hist.set_index('Date', inplace=True)

                        if not hist.empty:
                            hist = self._normalize_historical_ohlcv(
                                hist, ticker=ticker, requested_period=period,
                                requested_interval=interval, source='RapidAPI',
                            )
                        if hist is not None and len(hist) >= minimum_bars:
                            logger.info(f"* 成功獲取 {ticker} 的 {len(hist)} 條歷史記錄 (RapidAPI)")
                            self._record_fallback('historical_data', 'RapidAPI')
                            return hist

                logger.warning(f"! RapidAPI 未獲得 {ticker} 的歷史數據")
                self._record_fallback_failure('historical_data', 'RapidAPI', '未獲得數據')

            except Exception as e:
                logger.warning(f"! RapidAPI 獲取失敗: {e}")
                self._record_api_failure('RapidAPI', f"get_historical_data: {e}")
                self._record_fallback_failure('historical_data', 'RapidAPI', str(e))

        # 所有數據源都失敗，輸出完整嘗試路徑
        self._log_attempt_path('historical_data')
        logger.error(f"x 所有數據源都無法獲取 {ticker} 歷史數據")
        return None

    # ==================== 期權數據 ====================

    def get_option_expirations(self, ticker):
        key = f"expirations:{str(ticker or '').upper()}"
        cached = self._get_runtime_cache_entry('_runtime_expiration_cache', key)
        if cached is not None:
            return cached
        result = self._get_option_expirations_uncached(ticker)
        return self._cache_and_return_runtime_payload('_runtime_expiration_cache', key, result or [])

    def _get_option_expirations_uncached(self, ticker):
        """
        獲取所有期權到期日期 (增強版：IBKR 優先)

        策略:
        1. 優先使用 IBKR (reqSecDefOptParams)
        2. 如果失敗，回退到 YahooFinanceV2Client
        3. 如果失敗，回退到 yfinance (已打補丁)

        參數:
            ticker: 股票代碼

        返回: list of str (格式: YYYY-MM-DD)
        """
        try:
            self._rate_limit_delay()
            logger.info(f"開始獲取 {ticker} 期權到期日期...")

            # 使用標準標示符
            ticker_normalized = self._normalize_ticker(ticker) or ticker

            # 方案 1: IBKR (最優先)
            if self.use_ibkr and self.ibkr_client and self.ibkr_client.is_connected():
                try:
                    logger.info("  使用 IBKR API...")
                    expirations = self.ibkr_client.get_option_expirations(ticker_normalized)

                    if expirations and len(expirations) > 0:
                        logger.info(f"✓ 成功獲取 {ticker} 的 {len(expirations)} 個到期日期 (IBKR)")
                        self._record_fallback('option_expirations', 'ibkr')
                        return expirations
                    else:
                        logger.warning("! IBKR 獲取到期日列表為空，嘗試備用方案")
                        self._record_fallback_failure('option_expirations', 'ibkr', '返回空列表')
                except Exception as e:
                    logger.warning(f"! IBKR 獲取到期日失敗: {e}")
                    self._record_api_failure('ibkr', f"get_option_expirations: {e}")
                    self._record_fallback_failure('option_expirations', 'ibkr', str(e))

            # Option contract metadata and chains are IBKR-only (H-02).
            return []

        except Exception as ge:
            logger.error(f"✗ get_option_expirations 發生未預期錯誤: {ge}")
            return []

    def get_option_chain(self, ticker, expiration, strike_range_pct=30,
                         allow_fallback_to_secondary=False, current_price=None,
                         stock_info=None, include_all_strikes=False):
        """
        從 IBKR 快照擷取指定到期日的合約、報價及 Greeks。

        參數:
            ticker: 股票代碼
            expiration: 到期日（YYYY-MM-DD）
            strike_range_pct: 選取現價上下的行使價百分比，預設 30%
            include_all_strikes: 擷取所有可用行使價
            allow_fallback_to_secondary: 保留舊介面參數，期權鏈只用 IBKR

        取得快照時返回字典，無可用快照時返回 None。
        {
            'calls': DataFrame,
            'puts': DataFrame,
            'expiration': str,
            'data_source': str
        }
        """
        import gc

        normalized_expiration = self._normalize_expiration_value(expiration) or expiration
        if current_price is None and stock_info:
            current_price = stock_info.get('current_price', 0)
        current_price = float(current_price or 0)

        logger.info(f"開始獲取 {ticker} {expiration} 期權鏈 (IBKR First, 行使價範圍: ±{strike_range_pct}%)...")

        # Initialize ibkr_available flag to track if IBKR data is actually available
        ibkr_available = self.use_ibkr and self.ibkr_client and self.ibkr_client.is_connected()

        # 0. 獲取當前股價（用於過濾期權鏈）
        if current_price <= 0:
            if stock_info is None:
                stock_info = self.get_stock_info(ticker)
            if stock_info:
                current_price = float(stock_info.get('current_price', 0) or 0)

        # Avoid invalidating the whole option-chain cache on a $0.01 underlying tick.
        cache_price_bucket = (
            0.0 if include_all_strikes
            else (round(current_price, 0) if current_price > 0 else 0.0)
        )
        option_chain_cache_key = (
            str(ticker or '').upper(),
            normalized_expiration,
            float(strike_range_pct),
            bool(allow_fallback_to_secondary),
            bool(include_all_strikes),
            cache_price_bucket,
        )
        cached_option_chain = self._get_runtime_cache_entry(
            '_runtime_option_chain_cache',
            option_chain_cache_key,
        )
        if cached_option_chain is not None:
            logger.info("  使用 option_chain runtime cache...")
            return cached_option_chain

        # 計算行使價過濾範圍
        strike_min = current_price * (1 - strike_range_pct / 100) if current_price > 0 else 0
        strike_max = current_price * (1 + strike_range_pct / 100) if current_price > 0 else float('inf')

        logger.info(f"  行使價過濾範圍: ${strike_min:.2f} - ${strike_max:.2f} (中心: ${current_price:.2f})")

        # 1. IBKR 方案 (優先)
        if self.use_ibkr and self.ibkr_client and self.ibkr_client.is_connected():
            try:
                logger.info(f"  使用 IBKR Snapshot (Center: {current_price})...")

                # 調用新的智能快照方法
                # 如果有股價，則獲取 ATM +/- 30% (擴大一點範圍)
                # 如果無股價，則獲取全部 (center_strike=None)
                snapshot_kwargs = {
                    'center_strike': (
                        None if include_all_strikes
                        else (current_price if current_price > 0 else None)
                    )
                }
                if include_all_strikes:
                    snapshot_kwargs['include_all_strikes'] = True
                chain_data = self.ibkr_client.get_option_chain_snapshot(
                    ticker,
                    expiration,
                    **snapshot_kwargs,
                )

                if chain_data and (chain_data['calls'] or chain_data['puts']):
                    # IBKR model fields can be absent even when the quote is
                    # executable.  Fill only those missing fields from the
                    # American CRR model and retain explicit provenance.
                    calculation_counts = self._enrich_ibkr_snapshot_calculations(
                        chain_data,
                        ticker=ticker,
                        expiration=normalized_expiration,
                        current_price=current_price,
                    )
                    chain_quality = chain_data.get('option_chain_quality')
                    if not isinstance(chain_quality, dict):
                        chain_quality = {}
                    chain_quality.update(calculation_counts)
                    chain_quality['local_calculation_enabled'] = bool(
                        self.iv_calculator and self.greeks_calculator
                    )
                    chain_data['option_chain_quality'] = chain_quality
                    chain_data['ibkr_market_data_quality'] = chain_quality

                    calls_df = self._add_option_column_aliases(pd.DataFrame(chain_data['calls']))
                    puts_df = self._add_option_column_aliases(pd.DataFrame(chain_data['puts']))

                    # 應用行使價過濾
                    if (
                        not include_all_strikes
                        and not calls_df.empty
                        and 'strike' in calls_df.columns
                        and current_price > 0
                    ):
                        original_count = len(calls_df)
                        calls_df = calls_df[(calls_df['strike'] >= strike_min) & (calls_df['strike'] <= strike_max)]
                        logger.info(f"  Call 期權過濾: {original_count} -> {len(calls_df)} 個")

                    if (
                        not include_all_strikes
                        and not puts_df.empty
                        and 'strike' in puts_df.columns
                        and current_price > 0
                    ):
                        original_count = len(puts_df)
                        puts_df = puts_df[(puts_df['strike'] >= strike_min) & (puts_df['strike'] <= strike_max)]
                        logger.info(f"  Put 期權過濾: {original_count} -> {len(puts_df)} 個")

                    # 優化數據類型以減少內存使用
                    calls_df = self._optimize_dataframe_memory(calls_df)
                    puts_df = self._optimize_dataframe_memory(puts_df)

                    if not calls_df.empty or not puts_df.empty:
                        logger.info(f"* 成功獲取 {ticker} {expiration} 期權鏈 (IBKR Snapshot)")
                        logger.info(f"  Call期權: {len(calls_df)} 個")
                        logger.info(f"  Put期權: {len(puts_df)} 個")

                        # ── Session-aware Spread Quality Filter ──────────────────
                        # 夜盤/盤前時段對期權報價品質要求更嚴格
                        session = get_session_type()
                        liquidity_warnings: list[str] = []

                        if session in ('overnight', 'premarket'):
                            logger.warning(
                                f"  ⚠️  非交易時段 ({session}): 對 {ticker} 期權鏈啟動嚴格流動性過濾"
                            )
                            for df_ref, opt_type in [(calls_df, 'Call'), (puts_df, 'Put')]:
                                if df_ref.empty:
                                    continue
                                has_bid = 'bid' in df_ref.columns
                                has_ask = 'ask' in df_ref.columns
                                has_bid_size = 'bid_size' in df_ref.columns
                                has_ask_size = 'ask_size' in df_ref.columns
                                if has_bid and has_ask:
                                    total = len(df_ref)
                                    low_liq_mask = pd.Series([False] * total, index=df_ref.index)
                                    sample_reason = None
                                    for idx in df_ref.index:
                                        raw_bid = df_ref.at[idx, 'bid']
                                        raw_ask = df_ref.at[idx, 'ask']
                                        bid_v = float(raw_bid) if pd.notna(raw_bid) else 0.0
                                        ask_v = float(raw_ask) if pd.notna(raw_ask) else 0.0
                                        raw_bs = df_ref.at[idx, 'bid_size'] if has_bid_size else None
                                        raw_as = df_ref.at[idx, 'ask_size'] if has_ask_size else None
                                        bid_sz = int(raw_bs) if (raw_bs is not None and pd.notna(raw_bs)) else 0
                                        ask_sz = int(raw_as) if (raw_as is not None and pd.notna(raw_as)) else 0
                                        passed, reason = quote_passes_liquidity_check(
                                            bid=bid_v, ask=ask_v,
                                            bid_size=bid_sz, ask_size=ask_sz,
                                        )
                                        if not passed:
                                            low_liq_mask.at[idx] = True
                                            if sample_reason is None:
                                                sample_reason = reason
                                    low_count = int(low_liq_mask.sum())
                                    if low_count > 0:
                                        if 'data_quality' in df_ref.columns and hasattr(df_ref['data_quality'], 'cat'):
                                            if 'low_liquidity' not in df_ref['data_quality'].cat.categories:
                                                df_ref['data_quality'] = df_ref['data_quality'].cat.add_categories(['low_liquidity'])
                                        df_ref.loc[low_liq_mask, 'data_quality'] = 'low_liquidity'
                                        msg = (
                                            f"{opt_type}: {low_count}/{total} 個行使價在 {session} 時段"
                                            f"報價流動性不足 ({sample_reason or 'spread/size gate'})，已標記 low_liquidity"
                                        )
                                        liquidity_warnings.append(msg)
                                        logger.warning(f"    ! {msg}")

                        # 清理內存
                        gc.collect()

                        result = {
                            'calls': calls_df,
                            'puts': puts_df,
                            'expiration': expiration,
                            'data_source': 'ibkr_snapshot',
                            'ibkr_available': True,
                            'session_type': session if SESSION_UTILS_AVAILABLE else 'primary',
                            'liquidity_warnings': liquidity_warnings,
                             'option_chain_quality': chain_data.get('option_chain_quality') or chain_data.get('ibkr_market_data_quality') or {},
                             'ibkr_market_data_quality': chain_data.get('ibkr_market_data_quality') or chain_data.get('option_chain_quality') or {},
                             'market_data_type': chain_data.get('market_data_type'),
                             'calculation_fallback': calculation_counts,
                            'strike_scope': chain_data.get('strike_scope') or (
                                'unknown' if include_all_strikes else 'within_configured_range'
                            ),
                            'contract_coverage': chain_data.get('contract_coverage') or {},
                        }
                        result, error = self._finalize_option_chain_result(result, expiration, 'IBKR Snapshot')
                        if error:
                            logger.error(error)
                            return None
                        return self._cache_and_return_runtime_payload(
                            '_runtime_option_chain_cache',
                            option_chain_cache_key,
                            result,
                        )
                    else:
                        logger.warning("! IBKR 返回了空數據結構")
                        ibkr_available = False
                else:
                    logger.warning("! IBKR 獲取期權鏈快照失敗")
                    ibkr_available = False

            except Exception as e:
                logger.error(f"x IBKR 獲取期權鏈失敗: {e}")
                ibkr_available = False

        if not allow_fallback_to_secondary:
            logger.warning(
                f"! {ticker} {expiration} 已禁用次級期權鏈降級來源；IBKR 失敗後直接跳過"
            )
            return None

        # Option data is sourced exclusively from IBKR. Keep the legacy
        # argument for call compatibility, but never enable external option
        # providers after an IBKR failure.
        logger.warning(
            "IBKR option chain unavailable for %s %s; external option fallbacks are disabled",
            ticker,
            expiration,
        )
        return None

    def _finalize_option_chain_result(self, option_chain, requested_expiration, source_name=None):
        """Normalize option-chain output and reject expiration mismatches."""
        if option_chain is None:
            return None, "Option chain result is None"

        from data_layer.field_validation import validate_option_chain_source
        source_ok, source_reason = validate_option_chain_source(
            option_chain.get('data_source') or source_name
        )
        if not source_ok:
            return None, f"Option chain rejected: {source_reason}"

        normalized_requested_expiration = (
            self._normalize_expiration_value(requested_expiration) or requested_expiration
        )
        normalized_result = dict(option_chain)
        normalized_result['expiration'] = normalized_requested_expiration

        actual_expirations = self._collect_option_chain_expirations(option_chain)
        if not actual_expirations or actual_expirations == {normalized_requested_expiration}:
            return normalized_result, None

        actual_display = ', '.join(sorted(actual_expirations))
        source_label = source_name or option_chain.get('data_source') or 'unknown source'
        error_message = (
            f"Option chain expiration mismatch from {source_label}: "
            f"requested {normalized_requested_expiration}, received {actual_display}"
        )
        return None, error_message

    def _collect_option_chain_expirations(self, option_chain) -> set:
        """Collect concrete expirations embedded in an option-chain payload."""
        expirations = set()

        explicit_expiration = self._normalize_expiration_value(option_chain.get('expiration'))
        if explicit_expiration:
            expirations.add(explicit_expiration)

        for side in ('calls', 'puts'):
            side_data = option_chain.get(side)
            if side_data is None:
                continue

            if hasattr(side_data, 'iterrows'):
                for _, row in side_data.iterrows():
                    expiration = self._extract_option_expiration(row)
                    if expiration:
                        expirations.add(expiration)
            elif isinstance(side_data, list):
                for item in side_data:
                    expiration = self._extract_option_expiration(item)
                    if expiration:
                        expirations.add(expiration)

        return expirations

    def _extract_option_expiration(self, option_row):
        """Extract a normalized expiration from a dict/Series-like option row."""
        fields = (
            'expiration',
            'expirationDate',
            'lastTradeDateOrContractMonth',
            'contractSymbol',
            'contract_symbol',
            'symbol',
        )

        for field in fields:
            value = None
            if isinstance(option_row, dict):
                value = option_row.get(field)
            else:
                try:
                    value = option_row.get(field)
                except Exception:
                    value = None

            expiration = self._normalize_expiration_value(value)
            if expiration:
                return expiration

        return None

    def _normalize_expiration_value(self, value):
        """Normalize supported expiration encodings into YYYY-MM-DD."""
        if value is None:
            return None

        if normalize_ibkr_expiration is not None:
            try:
                return normalize_ibkr_expiration(value)['canonical']
            except ValueError:
                pass

        text = str(value).strip()
        if not text:
            return None

        direct_match = re.match(r'^(\d{4})-(\d{2})-(\d{2})', text)
        if direct_match:
            return f"{direct_match.group(1)}-{direct_match.group(2)}-{direct_match.group(3)}"

        compact_match = re.match(r'^(\d{8})$', text)
        if compact_match:
            return f"{text[:4]}-{text[4:6]}-{text[6:8]}"

        contract_match = re.search(r'(\d{2})(\d{2})(\d{2})[CP]\d{8}$', text)
        if contract_match:
            year, month, day = contract_match.groups()
            return f"20{year}-{month}-{day}"

        return None

    def get_option_greeks(self, ticker: str, strike: float,
                         expiration: str, option_type: str = 'C',
                         stock_price: float = None, iv: float = None,
                         risk_free_rate: float = None) -> Optional[Dict[str, float]]:
        """
        獲取期權 Greeks（Delta, Gamma, Theta, Vega, Rho）
        支持4級降級策略

        參數:
            ticker: 股票代碼
            strike: 行使價
            expiration: 到期日期 (YYYY-MM-DD)
            option_type: 'C' (Call) 或 'P' (Put)
            stock_price: 當前股價（可選，用於自主計算）
            iv: 隱含波動率（可選，用於自主計算）
            risk_free_rate: 無風險利率（可選，用於自主計算）

        返回:
            dict: {'delta': float, 'gamma': float, 'theta': float, 'vega': float, 'rho': float, 'source': str}
            失敗返回默認值
        """
        logger.info(f"開始獲取 {ticker} {strike} {option_type} Greeks...")

        # 方案1: 嘗試使用 IBKR（提供真實 Greeks）
        if self.ibkr_client and self.ibkr_client.is_connected():
            try:
                logger.info("  使用 IBKR...")
                greeks = self.ibkr_client.get_option_greeks(ticker, strike, expiration, option_type)

                if greeks:
                    greeks['source'] = 'IBKR'
                    self._record_fallback('option_greeks', 'IBKR')
                    if greeks.get('greeks_source') == 'unavailable':
                        bid = self._safe_option_float(greeks, 'bid')
                        ask = self._safe_option_float(greeks, 'ask')
                        if bid is not None and ask is not None and 0 < bid <= ask:
                            if stock_price is None:
                                stock_context = self.ibkr_client.get_stock_price_snapshot(ticker)
                                greeks['stock_quote_context'] = stock_context
                                stock_price = stock_context.get('price') if stock_context else None
                            side = 'calls' if option_type.upper() in {'CALL', 'C'} else 'puts'
                            self._enrich_ibkr_snapshot_calculations(
                                {side: [greeks], 'data_source': 'ibkr_snapshot'},
                                ticker=ticker, expiration=expiration, current_price=stock_price,
                            )
                            if greeks.get('greeks_source') == 'local_calculator_fallback':
                                greeks['source'] = 'Self-Calculated (CRR Model)'
                                greeks['impliedVol'] = greeks.get('implied_volatility_percent')
                                greeks['greeks_converged'] = not greeks.get('greeks_missing_fields')
                                self._record_fallback('option_greeks', 'self_calculated')
                    return greeks
                else:
                    logger.warning("! IBKR 返回空 Greeks 數據，降級到自主計算")
                    self._record_fallback_failure('option_greeks', 'IBKR', '返回空數據')
            except Exception as e:
                logger.warning(f"! IBKR 獲取 Greeks 失敗: {e}，降級到自主計算")
                self._record_api_failure('ibkr', f"get_option_greeks: {str(e)}")
                self._record_fallback_failure('option_greeks', 'IBKR', str(e))

        # 方案2: Yahoo Finance 不提供 Greeks 數據，直接跳過
        # 降級到自主計算

        # 方案3: 使用自主計算（新增）
        if self.greeks_calculator:
            try:
                logger.info("  使用自主計算 Greeks...")

                # 獲取必要的參數
                if stock_price is None:
                    stock_info = self.get_stock_info(ticker)
                    stock_price = stock_info['current_price'] if stock_info else None

                if iv is None:
                    iv = self.extract_implied_volatility(ticker, expiration)
                    if iv:
                        iv = iv / 100.0  # 轉換為小數形式

                if risk_free_rate is None:
                    risk_free_rate = self.get_option_pricing_rate(expiration).get('rate_decimal')

                # 計算到期時間
                expiry_context = self._get_option_expiration_context(expiration)
                days_to_exp = expiry_context['calendar_days_to_expiration']
                time_to_exp = expiry_context['time_to_expiration_years']

                # 驗證所有參數都可用
                if stock_price and iv and risk_free_rate is not None and time_to_exp > 0:
                    # 轉換期權類型 (P0-22)
                    opt_type = 'call' if str(option_type or '').strip().upper() in ('C', 'CALL') else 'put'

                    # 計算 Greeks
                    greeks_result = self.greeks_calculator.calculate_all_greeks(
                        stock_price=stock_price,
                        strike_price=strike,
                        risk_free_rate=risk_free_rate,
                        time_to_expiration=time_to_exp,
                        volatility=iv,
                        option_type=opt_type
                    )

                    greeks_dict = {
                        'delta': greeks_result.delta,
                        'gamma': greeks_result.gamma,
                        'theta': greeks_result.theta,
                        'vega': greeks_result.vega,
                        'rho': greeks_result.rho,
                        'source': 'Self-Calculated (BS Model)'
                    }

                    logger.info(f"* 成功自主計算 Greeks")
                    logger.info(f"  Delta: {greeks_dict['delta']:.4f}")
                    logger.info(f"  Gamma: {greeks_dict['gamma']:.4f}")
                    logger.info(f"  Theta: {greeks_dict['theta']:.4f}")
                    logger.info(f"  Vega: {greeks_dict['vega']:.4f}")
                    logger.info(f"  Rho: {greeks_dict['rho']:.4f}")

                    self._record_fallback('option_greeks', 'self_calculated')
                    return greeks_dict
                else:
                    logger.warning(f"! 自主計算參數不足: stock_price={stock_price}, iv={iv}, rate={risk_free_rate}")
                    self._record_fallback_failure('option_greeks', 'self_calculated', '參數不足')

            except Exception as e:
                logger.error(f"x 自主計算 Greeks 失敗: {e}")
                self._record_api_failure('self_calculated', f"get_option_greeks: {str(e)}")
                self._record_fallback_failure('option_greeks', 'self_calculated', str(e))

        # 方案4: 最後降級 - 返回默認值（避免系統崩潰）
        # 輸出完整嘗試路徑
        self._log_attempt_path('option_greeks')
        logger.warning("! 所有方案失敗，使用默認 Greeks 值")
        logger.warning("IBKR and local Greeks unavailable; returning no option Greeks")
        return None

    def get_atm_option(self, ticker, expiration, option_chain_data=None, current_price=None):
        """
        獲取ATM (At-The-Money) 期權

        參數:
            ticker: 股票代碼
            expiration: 到期日期
            option_chain_data: 已獲取的期權鏈數據 (可選，避免重複獲取)
            current_price: 當前股價 (可選)

        返回: dict
        {
            'call_atm': Series,
            'put_atm': Series,
            'atm_strike': float,
            'current_price': float,
            'strike_price_diff': float,
            'strike_price_diff_percent': float,
            'used_fallback_strike': bool
        }
        """
        try:
            logger.info(f"開始獲取 {ticker} ATM期權...")

            if option_chain_data is None:
                option_chain_data = self.get_option_chain(ticker, expiration)
                if not option_chain_data:
                    raise ValueError('無法獲取期權鏈數據')

            calls = option_chain_data['calls']
            puts = option_chain_data['puts']

            if current_price is None:
                stock_info = self.get_stock_info(ticker)
                current_price = stock_info.get('current_price') if stock_info else None
                if current_price is None or float(current_price) <= 0:
                    raise ValueError('IBKR-backed underlying price is required for ATM selection')

            strikes = calls['strike'].values
            logger.debug(f"  可用行使價數量: {len(strikes)}")
            logger.debug(f"  行使價範圍: ${min(strikes):.2f} - ${max(strikes):.2f}")

            atm_selection = self._select_best_atm_contract_pair(calls, puts, current_price)
            if atm_selection is None:
                raise ValueError('unable to select ATM contract pair')

            atm_strike = atm_selection['atm_strike']
            strike_diff = atm_selection['strike_price_diff']
            strike_diff_percent = (strike_diff / current_price * 100) if current_price > 0 else 0
            call_atm = atm_selection['call_atm']
            put_atm = atm_selection['put_atm']
            used_fallback_strike = atm_selection.get('used_fallback_strike', False)

            logger.info(f"* {ticker} ATM期權選擇結果:")
            logger.info(f"  當前股價: ${current_price:.2f}")
            logger.info(f"  選擇行使價: ${atm_strike:.2f}")
            logger.info(f"  價差: ${strike_diff:.2f} ({strike_diff_percent:.2f}%)")
            if used_fallback_strike:
                logger.warning(f"  ! ATM contract had minimal data; using nearest valid strike ${atm_strike:.2f} within the same expiry")

            call_iv = self._get_option_implied_volatility(call_atm)
            put_iv = self._get_option_implied_volatility(put_atm)

            if call_iv is not None:
                logger.info(f"  ATM Call IV: {call_iv:.2f}%")
            else:
                logger.warning("  ATM Call IV: N/A")

            if put_iv is not None:
                logger.info(f"  ATM Put IV: {put_iv:.2f}%")
            else:
                logger.warning("  ATM Put IV: N/A")

            if call_iv is not None and put_iv is not None:
                iv_diff = abs(call_iv - put_iv)
                if iv_diff > 5:
                    logger.warning(f"  ! Call/Put IV 差異較大: {iv_diff:.2f}%")

            return {
                'call_atm': call_atm,
                'put_atm': put_atm,
                'atm_strike': atm_strike,
                'current_price': current_price,
                'strike_price_diff': strike_diff,
                'strike_price_diff_percent': strike_diff_percent,
                'used_fallback_strike': used_fallback_strike
            }

        except Exception as e:
            logger.error(f"x 獲取 {ticker} ATM期權失敗: {e}")
            return None

    def extract_implied_volatility(self, ticker, expiration):
        """
        提取隱含波動率 (IV)

        參數:
            ticker: 股票代碼
            expiration: 到期日期

        返回: float (百分比形式 0-100)
        """
        try:
            logger.info(f"開始提取 {ticker} 隱含波動率...")
            atm_data = self.get_atm_option(ticker, expiration)
            if atm_data is None:
                return None

            option_chain = self.get_option_chain(
                ticker,
                expiration,
                current_price=atm_data.get('current_price'),
            )
            calls_df = option_chain.get('calls') if option_chain else None
            puts_df = option_chain.get('puts') if option_chain else None
            option_chain_source = str(option_chain.get('data_source', '') or '').lower() if option_chain else ''

            stock_price = atm_data.get('current_price')
            if stock_price is None or stock_price <= 0:
                stock_info = self.get_stock_info(ticker)
                stock_price = stock_info.get('current_price') if stock_info else None

            iv_inversion_risk_free_rate = self.get_option_pricing_rate(expiration).get('rate_decimal')

            iv_time_to_expiration = None
            try:
                expiry_context = self._get_option_expiration_context(expiration)
                if expiry_context['time_to_expiration_years'] > 0:
                    iv_time_to_expiration = expiry_context['time_to_expiration_years']
            except Exception:
                iv_time_to_expiration = None

            preferred_iv = self._resolve_preferred_option_iv(
                call_atm=atm_data['call_atm'],
                put_atm=atm_data['put_atm'],
                atm_strike=float(atm_data['atm_strike']),
                calls_df=calls_df,
                puts_df=puts_df,
                stock_price=float(stock_price) if stock_price is not None else None,
                risk_free_rate=iv_inversion_risk_free_rate,
                time_to_expiration=iv_time_to_expiration,
                allow_price_inversion=option_chain_source.startswith('ibkr'),
            )
            if preferred_iv is None:
                return None

            iv = float(preferred_iv['iv'])
            logger.info(f"* {ticker} 隱含波動率: {iv:.2f}% ({preferred_iv['source']})")

            return iv

        except Exception as e:
            logger.error(f"x 提取 {ticker} IV失敗: {e}")
            return None

    def get_implied_volatility_with_validation(
        self,
        ticker: str,
        strike: float,
        expiration: str,
        option_type: str = 'C',
        market_price: float = None
    ) -> Optional[Dict[str, Any]]:
        """
        獲取隱含波動率並驗證（新增方法）

        此方法結合 API 提供的 IV 和自主反推的 IV，提供更可靠的波動率數據。

        工作流程:
        1. 從 API 獲取市場提供的 IV
        2. 使用 Module 17 從期權價格反推 IV
        3. 對比兩者差異並驗證
        4. 返回推薦的 IV 值

        參數:
            ticker: 股票代碼
            strike: 行使價
            expiration: 到期日期 (YYYY-MM-DD)
            option_type: 'C' (Call) 或 'P' (Put)
            market_price: 期權市場價格（可選，如不提供則從 API 獲取）

        返回:
            dict: {
                'api_iv': float,              # API 提供的 IV（百分比）
                'calculated_iv': float,       # 反推計算的 IV（百分比）
                'iv_difference': float,       # 差異（百分比點）
                'iv_difference_percent': float, # 差異百分比
                'validation_passed': bool,    # 驗證是否通過（差異 < 5%）
                'recommended_iv': float,      # 推薦使用的 IV（百分比）
                'data_source': str,           # 數據來源說明
                'converged': bool,            # 反推計算是否收斂
                'iterations': int,            # 迭代次數
                'calculation_date': str       # 計算日期
            }
            失敗返回 None
        """
        logger.info(f"開始 IV 驗證: {ticker} {strike} {option_type}...")

        if not self.iv_calculator:
            logger.warning("! IV 計算器不可用，無法進行驗證")
            return None

        try:
            # 步驟1: 獲取 API 提供的 IV
            api_iv = None
            try:
                logger.info("  步驟1: 獲取 API 提供的 IV...")

                # 嘗試從期權鏈獲取 (P0-22)
                option_chain = self.get_option_chain(ticker, expiration)
                df_key = 'calls' if str(option_type or '').strip().upper() in ('C', 'CALL') else 'puts'
                df = option_chain.get(df_key) if isinstance(option_chain, dict) else None
                if df is not None and not df.empty:
                    # 找到對應行使價的期權
                    matching_options = df[df['strike'] == strike]
                    if not matching_options.empty:
                        api_iv_raw = matching_options.iloc[0].get('impliedVolatility')
                        if api_iv_raw is not None and not isinstance(api_iv_raw, bool):
                            parsed_iv = float(api_iv_raw)
                            if math.isfinite(parsed_iv) and parsed_iv > 0:
                                api_iv = parsed_iv
                                logger.info(f"  * API IV: {api_iv:.2f}%")
                    else:
                        logger.warning(f"  ! 未找到行使價 {strike} 的期權")

            except Exception as e:
                logger.warning(f"  ! 獲取 API IV 失敗: {e}")

            # 步驟2: 獲取必要參數用於反推計算
            logger.info("  步驟2: 準備反推計算參數...")

            # 獲取股價
            stock_info = self.get_stock_info(ticker)
            if not stock_info:
                logger.error("  x 無法獲取股價")
                return None
            stock_price = stock_info['current_price']

            # 獲取市場期權價格（優先 mid / markPrice，最後才退回可能過期的 lastPrice）
            used_stale_last_price = False
            if market_price is None:
                try:
                    option_chain = self.get_option_chain(ticker, expiration)
                    df_key = 'calls' if str(option_type or '').strip().upper() in ('C', 'CALL') else 'puts'
                    df = option_chain.get(df_key) if isinstance(option_chain, dict) else None
                    if df is not None and not df.empty:
                        matching_options = df[df['strike'] == strike]
                        if not matching_options.empty:
                            row = matching_options.iloc[0]
                            bid_v = self._to_finite_number(row.get('bid'), default=None)
                            ask_v = self._to_finite_number(row.get('ask'), default=None)
                            mark_v = self._to_finite_number(row.get('markPrice'), default=None)
                            last_v = self._to_finite_number(row.get('lastPrice'), default=None)
                            if bid_v is not None and ask_v is not None and bid_v > 0 and ask_v >= bid_v:
                                market_price = (bid_v + ask_v) / 2.0
                            elif mark_v is not None and mark_v > 0:
                                market_price = mark_v
                            elif last_v is not None and last_v > 0:
                                market_price = last_v
                                used_stale_last_price = True
                            if market_price is None:
                                logger.error(f"  x 行使價 {strike} 缺少有效期權報價")
                                return None
                            logger.info(f"  * 市場價格: ${market_price:.2f} ({'stale lastPrice' if used_stale_last_price else 'mid/mark'})")
                        else:
                            logger.error(f"  x 未找到行使價 {strike} 的期權價格")
                            return None
                except Exception as e:
                    logger.error(f"  x 獲取期權價格失敗: {e}")
                    return None

            # 獲取無風險利率
            risk_free_rate = self.get_option_pricing_rate(expiration).get('rate_decimal')
            if risk_free_rate is None:
                logger.warning("  ! 缺少有效期限利率，停止本地 IV 反推")
                return None

            # 計算到期時間
            expiry_context = self._get_option_expiration_context(expiration)
            days_to_exp = expiry_context['calendar_days_to_expiration']
            time_to_exp = expiry_context['time_to_expiration_years']

            if time_to_exp <= 0:
                logger.error("  x 期權已到期或到期時間無效")
                return None

            logger.info(f"  * 參數準備完成: S=${stock_price:.2f}, K=${strike:.2f}, T={time_to_exp:.4f}年")

            # 步驟3: 使用 Module 17 反推 IV (P0-22)
            logger.info("  步驟3: 使用 Newton-Raphson 反推 IV...")

            opt_type = 'call' if str(option_type or '').strip().upper() in ('C', 'CALL') else 'put'

            try:
                div_yield_for_iv = float(self.get_dividend_yield(ticker) or 0.0)
            except Exception:
                div_yield_for_iv = 0.0

            iv_result = self.iv_calculator.calculate_implied_volatility(
                market_price=market_price,
                stock_price=stock_price,
                strike_price=strike,
                risk_free_rate=risk_free_rate,
                time_to_expiration=time_to_exp,
                option_type=opt_type,
                option_style='american',
                dividend_yield=div_yield_for_iv,
            )

            converged = bool(iv_result.converged and iv_result.implied_volatility is not None)
            calculated_iv = (iv_result.implied_volatility * 100) if iv_result.implied_volatility is not None else None
            iterations = iv_result.iterations

            if calculated_iv is not None:
                logger.info(f"  * 反推 IV: {calculated_iv:.2f}% (迭代 {iterations} 次, 收斂: {converged})")
            else:
                logger.warning(f"  ! 反推 IV 未收斂 (迭代 {iterations} 次)")

            # 步驟4: 對比和驗證
            logger.info("  步驟4: 對比和驗證...")

            if api_iv is not None and calculated_iv is not None:
                iv_difference = abs(calculated_iv - api_iv)
                iv_difference_percent = (iv_difference / api_iv * 100) if api_iv > 0 else 0
                validation_passed = iv_difference_percent < 5.0  # 差異小於 5% 視為通過

                logger.info(f"  API IV: {api_iv:.2f}%")
                logger.info(f"  計算 IV: {calculated_iv:.2f}%")
                logger.info(f"  差異: {iv_difference:.2f}% ({iv_difference_percent:.1f}%)")

                if validation_passed:
                    logger.info("  * 驗證通過（差異 < 5%）")
                    recommended_iv = (api_iv + calculated_iv) / 2  # 使用平均值
                    data_source = "API + Calculated (Average)"
                else:
                    logger.warning(f"  ! 驗證差異 {iv_difference_percent:.1f}% >= 5%")
                    # 不要用過期 lastPrice 或無股息反推去覆蓋 IBKR/API 官方模型 IV
                    if used_stale_last_price:
                        recommended_iv = api_iv
                        data_source = "API (Ignored Stale LastPrice Fallback)"
                    elif converged:
                        recommended_iv = api_iv
                        data_source = "API (Divergence Warning vs Local IV)"
                    else:
                        recommended_iv = api_iv
                        data_source = "API (Calculation Not Converged)"
            elif api_iv is not None and calculated_iv is None:
                logger.warning("  ! 本地反推未收斂，保留 API 官方 IV")
                iv_difference = None
                iv_difference_percent = None
                validation_passed = False
                recommended_iv = api_iv
                data_source = "API (Calculation Not Converged)"
            else:
                # 沒有 API IV，只能使用計算值
                logger.warning("  ! 無 API IV，僅使用計算值")
                iv_difference = 0
                iv_difference_percent = 0
                validation_passed = converged
                recommended_iv = calculated_iv
                data_source = "Calculated Only (No API Data)"

            result = {
                'api_iv': api_iv,
                'calculated_iv': calculated_iv,
                'iv_difference': iv_difference,
                'iv_difference_percent': iv_difference_percent,
                'validation_passed': validation_passed,
                'recommended_iv': recommended_iv,
                'data_source': data_source,
                'converged': converged,
                'iterations': iterations,
                'calculation_date': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            }

            logger.info(f"* IV 驗證完成")
            if recommended_iv is not None and math.isfinite(float(recommended_iv)):
                logger.info(f"  推薦 IV: {float(recommended_iv):.2f}% ({data_source})")
            else:
                logger.info(f"  推薦 IV: N/A ({data_source})")

            self._record_fallback('iv_validation', 'completed')
            return result

        except Exception as e:
            logger.error(f"x IV 驗證失敗: {e}")
            self._record_api_failure('iv_validation', str(e))
            return None

    def get_option_theoretical_price(
        self,
        ticker: str,
        strike: float,
        expiration: str,
        option_type: str = 'C',
        stock_price: float = None,
        volatility: float = None,
        risk_free_rate: float = None
    ) -> Optional[Dict[str, Any]]:
        """
        獲取期權理論價格（新增方法）

        使用 Black-Scholes 模型計算期權理論價格，作為 API 失敗時的降級方案。

        參數:
            ticker: 股票代碼
            strike: 行使價
            expiration: 到期日期 (YYYY-MM-DD)
            option_type: 'C' (Call) 或 'P' (Put)
            stock_price: 當前股價（可選，如不提供則從 API 獲取）
            volatility: 波動率（小數形式，可選，如不提供則從 API 獲取）
            risk_free_rate: 無風險利率（小數形式，可選，如不提供則從 API 獲取）

        返回:
            dict: {
                'theoretical_price': float,    # 理論價格
                'stock_price': float,          # 股價
                'strike_price': float,         # 行使價
                'volatility': float,           # 波動率（小數形式）
                'volatility_percent': float,   # 波動率（百分比）
                'risk_free_rate': float,       # 無風險利率（小數形式）
                'risk_free_rate_percent': float, # 無風險利率（百分比）
                'time_to_expiration': float,   # 到期時間（年）
                'days_to_expiration': int,     # 到期天數
                'option_type': str,            # 期權類型
                'd1': float,                   # BS 模型 d1 參數
                'd2': float,                   # BS 模型 d2 參數
                'data_source': str,            # 數據來源說明
                'calculation_date': str        # 計算日期
            }
            失敗返回 None
        """
        logger.info(f"開始計算期權理論價: {ticker} {strike} {option_type}...")

        if not self.bs_calculator:
            logger.warning("! BS 計算器不可用，無法計算理論價")
            return None

        try:
            # 步驟1: 獲取股價
            if stock_price is None:
                logger.info("  步驟1: 獲取股價...")
                stock_info = self.get_stock_info(ticker)
                if not stock_info:
                    logger.error("  x 無法獲取股價")
                    return None
                stock_price = stock_info['current_price']
                logger.info(f"  * 股價: ${stock_price:.2f}")
            else:
                logger.info(f"  使用提供的股價: ${stock_price:.2f}")

            # 步驟2: 獲取波動率
            if volatility is None:
                logger.info("  步驟2: 獲取波動率...")
                iv = self.extract_implied_volatility(ticker, expiration)
                if iv is None:
                    logger.warning("  ! 缺少 IV，停止理論定價")
                    return None
                else:
                    volatility = iv / 100.0  # 轉換為小數形式
                logger.info(f"  * 波動率: {volatility*100:.2f}%")
            else:
                logger.info(f"  使用提供的波動率: {volatility*100:.2f}%")

            # 步驟3: 獲取無風險利率
            if risk_free_rate is None:
                logger.info("  步驟3: 獲取無風險利率...")
                risk_free_rate = self.get_option_pricing_rate(expiration).get('rate_decimal')
                if risk_free_rate is None:
                    logger.warning("  ! 缺少有效期限利率，停止理論定價")
                    return None
                logger.info(f"  * 無風險利率: {risk_free_rate*100:.2f}%")
            else:
                logger.info(f"  使用提供的無風險利率: {risk_free_rate*100:.2f}%")

            # 步驟4: 計算到期時間
            logger.info("  步驟4: 計算到期時間...")
            expiry_context = self._get_option_expiration_context(expiration)
            days_to_exp = expiry_context['calendar_days_to_expiration']
            time_to_exp = expiry_context['time_to_expiration_years']

            if time_to_exp <= 0:
                logger.error("  x 期權已到期或到期時間無效")
                return None

            logger.info(f"  * 到期時間: {days_to_exp} 天 ({time_to_exp:.4f} 年)")

            # 步驟5: 使用 BS 模型計算理論價 (P0-22)
            logger.info("  步驟5: 計算 Black-Scholes 理論價...")

            opt_type = 'call' if str(option_type or '').strip().upper() in ('C', 'CALL') else 'put'

            bs_result = self.bs_calculator.calculate_option_price(
                stock_price=stock_price,
                strike_price=strike,
                risk_free_rate=risk_free_rate,
                time_to_expiration=time_to_exp,
                volatility=volatility,
                option_type=opt_type
            )

            theoretical_price = bs_result.option_price
            d1 = bs_result.d1
            d2 = bs_result.d2

            logger.info(f"  * 理論價格: ${theoretical_price:.2f}")
            logger.info(f"  d1: {d1:.4f}, d2: {d2:.4f}")

            # 構建返回結果
            result = {
                'theoretical_price': theoretical_price,
                'stock_price': stock_price,
                'strike_price': strike,
                'volatility': volatility,
                'volatility_percent': volatility * 100,
                'risk_free_rate': risk_free_rate,
                'risk_free_rate_percent': risk_free_rate * 100,
                'time_to_expiration': time_to_exp,
                'days_to_expiration': days_to_exp,
                'option_type': opt_type,
                'd1': d1,
                'd2': d2,
                'data_source': 'Black-Scholes Model (Self-Calculated)',
                'calculation_date': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            }

            logger.info(f"* 期權理論價計算完成")
            logger.info(f"  {opt_type.upper()} 期權理論價: ${theoretical_price:.2f}")

            self._record_fallback('option_theoretical_price', 'bs_calculated')
            return result

        except Exception as e:
            logger.error(f"x 期權理論價計算失敗: {e}")
            self._record_api_failure('option_theoretical_price', str(e))
            return None

    # ==================== 基本面數據 ====================

    def get_eps(self, ticker):
        """
        獲取EPS (每股收益)

        參數:
            ticker: 股票代碼

        返回: float
        """
        try:
            logger.info(f"開始獲取 {ticker} EPS...")
            info = self._get_cached_yfinance_payload(ticker, 'info') or {}
            eps = info.get('trailingEps', None)

            if eps:
                logger.info(f"* {ticker} EPS: ${eps:.2f}")
            else:
                logger.warning(f"! {ticker} 無EPS數據")

            return eps

        except Exception as e:
            logger.error(f"x 獲取 {ticker} EPS失敗: {e}")
            return None

    def get_dividends(self, ticker, years=1):
        """
        獲取派息信息

        參數:
            ticker: 股票代碼
            years: 回溯年數

        返回: dict
        {
            'annual_dividend': float,
            'dividend_history': Series,
            'total_recent_dividends': float
        }
        """
        try:
            logger.info(f"開始獲取 {ticker} 派息信息...")
            stock = self._get_cached_yfinance_ticker(ticker)

            # 獲取派息歷史
            div_hist = self._get_cached_yfinance_payload(ticker, 'dividends')

            if div_hist.empty:
                logger.warning(f"! {ticker} 無派息歷史")
                return {
                    'annual_dividend': 0,
                    'dividend_history': None,
                    'total_recent_dividends': 0
                }

            # 最近X年派息
            cutoff_date = datetime.now() - timedelta(days=365*years)

            # 處理timezone問題：如果index有timezone，轉換cutoff_date
            if hasattr(div_hist.index, 'tz') and div_hist.index.tz is not None:
                # 將cutoff_date轉換為與index相同的timezone
                import pytz
                cutoff_date = cutoff_date.replace(tzinfo=pytz.UTC).astimezone(div_hist.index.tz)

            recent_div = div_hist[div_hist.index >= cutoff_date]
            annual_div = recent_div.sum()

            logger.info(f"* {ticker} 年派息: ${annual_div:.4f}")
            logger.info(f"  派息次數: {len(recent_div)}")

            return {
                'annual_dividend': annual_div,
                'dividend_history': recent_div,
                'total_recent_dividends': annual_div
            }

        except Exception as e:
            logger.error(f"x 獲取 {ticker} 派息失敗: {e}")
            return None

    def get_dividend_yield(self, ticker: str) -> float:
        """
        獲取年化股息率（支持多數據源降級）

        數據來源優先級:
        1. Yahoo Finance: info['dividendYield']（最優先，直接提供年化股息率）
        2. Finviz: fundamentals['dividend_yield']（降級方案）
        3. 計算方式: annual_dividend / current_price（最後降級）

        參數:
            ticker: 股票代碼

        返回:
            float: 年化股息率（小數形式，如 0.025 表示 2.5%）
                   如果無股息或獲取失敗，返回 0.0

        示例:
            >>> fetcher = DataFetcher()
            >>> # 高股息股票（如 KO）
            >>> div_yield = fetcher.get_dividend_yield('KO')
            >>> print(f"KO 股息率: {div_yield*100:.2f}%")

            >>> # 無股息股票（如 TSLA）
            >>> div_yield = fetcher.get_dividend_yield('TSLA')
            >>> print(f"TSLA 股息率: {div_yield*100:.2f}%")  # 應該是 0.00%

        注意:
            - 返回值已經是小數形式（如 0.03 表示 3%），無需再除以 100
            - 對於無股息股票，返回 0.0
            - 如果所有數據源都失敗，返回 0.0 並記錄警告
        """
        cache_key = str(ticker or '').upper()
        cached = self._get_runtime_cache_entry('_runtime_dividend_yield_cache', cache_key)
        if cached is not None:
            return cached
        try:
            logger.info(f"開始獲取 {ticker} 股息率...")

            # 方法1: Yahoo Finance trailingAnnualDividendYield (always decimal) / dividendYield (0.2.50+ may return percentage)
            try:
                info = self._get_cached_yfinance_payload(ticker, 'info') or {}
                raw_trailing = info.get('trailingAnnualDividendYield')
                if raw_trailing is not None:
                    trailing_yield = float(raw_trailing)
                    if 0 <= trailing_yield <= 0.2:
                        logger.info(f"* {ticker} 股息率: {trailing_yield*100:.2f}% (來源: Yahoo Finance trailingAnnualDividendYield)")
                        self._record_fallback('dividend_yield', 'Yahoo Finance', success=True)
                        return self._cache_and_return_runtime_payload('_runtime_dividend_yield_cache', cache_key, trailing_yield)

                if 'dividendYield' in info and info['dividendYield'] is not None:
                    raw_div_yield = float(info['dividendYield'])
                    # H-04: yfinance >= 0.2.50 returns dividendYield in percentage points (e.g. 0.15 for 0.15%!).
                    # Prefer explicit dividendRate / price cross-check; otherwise detect modern yfinance percentage scale.
                    ref_price = None
                    for price_key in ('currentPrice', 'regularMarketPrice', 'previousClose'):
                        val = info.get(price_key)
                        if val is not None and not isinstance(val, bool) and math.isfinite(float(val)) and float(val) > 0:
                            ref_price = float(val)
                            break
                    div_rate = info.get('dividendRate')
                    if (
                        div_rate is not None
                        and not isinstance(div_rate, bool)
                        and math.isfinite(float(div_rate))
                        and float(div_rate) >= 0
                        and ref_price
                    ):
                        ref_yield = float(div_rate) / ref_price
                        if 0 <= ref_yield <= 0.2:
                            dividend_yield = (
                                raw_div_yield / 100.0
                                if abs((raw_div_yield / 100.0) - ref_yield) <= abs(raw_div_yield - ref_yield)
                                else raw_div_yield
                            )
                        else:
                            dividend_yield = raw_div_yield / 100.0 if raw_div_yield > 0.2 else raw_div_yield
                    elif raw_div_yield > 0.2:
                        dividend_yield = raw_div_yield / 100.0
                    else:
                        # Modern yfinance (>=0.2.50) reports dividendYield in percent even when <= 0.2 (e.g. 0.15% -> 0.0015).
                        try:
                            import yfinance as _yf_mod
                            _yf_ver = tuple(int(p) for p in str(getattr(_yf_mod, '__version__', '0.0.0')).split('.')[:3] if p.isdigit())
                        except Exception:
                            _yf_ver = (0, 0, 0)
                        if _yf_ver >= (0, 2, 50) and raw_div_yield > 0.0:
                            dividend_yield = raw_div_yield / 100.0
                        else:
                            dividend_yield = raw_div_yield

                    if 0 <= dividend_yield <= 0.2:  # 合理範圍檢查（0% - 20%）
                        logger.info(f"* {ticker} 股息率: {dividend_yield*100:.2f}% (來源: Yahoo Finance)")
                        self._record_fallback('dividend_yield', 'Yahoo Finance', success=True)
                        return self._cache_and_return_runtime_payload('_runtime_dividend_yield_cache', cache_key, dividend_yield)
                    else:
                        logger.warning(f"! Yahoo Finance 股息率超出合理範圍: {dividend_yield*100:.2f}%")

            except Exception as e:
                logger.debug(f"Yahoo Finance 股息率獲取失敗: {e}")
                self._record_fallback('dividend_yield', 'Yahoo Finance', success=False, error_reason=str(e))

            # 方法2: Finviz fundamentals['dividend_yield']（降級方案）
            if self._finviz_enabled() and self.finviz_scraper:
                try:
                    fundamentals = self._get_cached_finviz_fundamentals(ticker)

                    if fundamentals and 'dividend_yield' in fundamentals:
                        div_yield_str = fundamentals['dividend_yield']

                        # Finviz 返回格式: "3.25%" 或 "-"
                        if div_yield_str and div_yield_str != '-':
                            # Finviz scraper returns percentage values, e.g. 5.4 for 5.4%
                            if isinstance(div_yield_str, str):
                                dividend_yield = float(div_yield_str.rstrip('%')) / 100
                            else:
                                dividend_yield = float(div_yield_str) / 100

                            if 0 <= dividend_yield <= 0.2:
                                logger.info(f"* {ticker} 股息率: {dividend_yield*100:.2f}% (來源: Finviz)")
                                self._record_fallback('dividend_yield', 'Finviz', success=True)
                                return self._cache_and_return_runtime_payload('_runtime_dividend_yield_cache', cache_key, dividend_yield)
                        else:
                            logger.debug(f"Finviz 顯示 {ticker} 無股息")

                except Exception as e:
                    logger.debug(f"Finviz 股息率獲取失敗: {e}")
                    self._record_fallback('dividend_yield', 'Finviz', success=False, error_reason=str(e))

            # 方法3: 計算方式 annual_dividend / current_price（最後降級）
            try:
                # 獲取年度股息
                div_data = self.get_dividends(ticker, years=1)

                if div_data and div_data['annual_dividend'] > 0:
                    annual_dividend = div_data['annual_dividend']

                    # 獲取當前股價
                    stock_info = self.get_stock_info(ticker)

                    if stock_info and 'current_price' in stock_info:
                        current_price = stock_info['current_price']

                        if current_price > 0:
                            dividend_yield = annual_dividend / current_price

                            # 加入 ETF 豁免機制
                            is_etf = ticker.upper() in ['SPY', 'QQQ', 'TQQQ', 'SQQQ', 'IWM', 'DIA', 'VIX', 'UVXY', 'VXX']

                            # 定義關鍵字段和所有預期字段
                            critical_fields = ['price']
                            if not is_etf:
                                critical_fields.extend(['eps_ttm', 'pe'])

                            all_expected_fields = [
                                'price', 'eps_ttm', 'pe', 'forward_pe', 'peg', 'market_cap']

                            if 0 <= dividend_yield <= 0.2:
                                logger.info(f"* {ticker} 股息率: {dividend_yield*100:.2f}% (來源: 計算)")
                                logger.info(f"  年度股息: ${annual_dividend:.2f}, 當前股價: ${current_price:.2f}")
                                self._record_fallback('dividend_yield', 'Calculated', success=True)
                                return self._cache_and_return_runtime_payload('_runtime_dividend_yield_cache', cache_key, dividend_yield)
                            else:
                                logger.warning(f"! 計算的股息率超出合理範圍: {dividend_yield*100:.2f}%")

            except Exception as e:
                logger.debug(f"計算股息率失敗: {e}")
                self._record_fallback('dividend_yield', 'Calculated', success=False, error_reason=str(e))

            # 所有方法都失敗，返回 0.0（不寫入 1 小時快取，避免暫時性故障把股息清零）
            logger.info(f"* {ticker} 無股息或無法獲取股息率，使用 0.0")
            return 0.0

        except Exception as e:
            logger.error(f"x 獲取 {ticker} 股息率失敗: {e}")
            logger.error(traceback.format_exc())
            return 0.0

    def get_discrete_dividends(self, ticker: str) -> list:
        """Return provider next-event data only; never infer quarterly payments.

        Generic tick 456 returns dividend tick 59. Historical payments and
        annual yield / 4 do not establish a future ex-date or cash amount.
        """
        cache_key = str(ticker or '').upper()
        cached = self._get_runtime_cache_entry('_runtime_discrete_dividends_cache', cache_key)
        sources = getattr(self, '_discrete_dividend_source_by_ticker', None)
        if sources is None:
            sources = self._discrete_dividend_source_by_ticker = {}
        if cached is not None:
            self._last_discrete_dividends_source = sources.get(cache_key, 'unverified_cached_schedule')
            return cached
        schedule, source = [], 'unavailable'
        try:
            client = getattr(self, 'ibkr_client', None)
            if client and client.is_connected():
                schedule = client.get_discrete_dividends(ticker) or []
                source = 'IBKR_provider_reported_next_event_only' if schedule else 'unavailable'
                event_store = getattr(self, '_dividend_events_by_ticker', None)
                if event_store is None:
                    event_store = self._dividend_events_by_ticker = {}
                event_store[cache_key] = copy.deepcopy(
                    getattr(client, '_dividend_events_by_ticker', {}).get(cache_key, [])
                )
                self._record_fallback('discrete_dividends', 'IBKR', success=bool(schedule))
        except Exception as exc:
            logger.warning('Provider dividend event unavailable for %s: %s', ticker, exc)
        sources[cache_key] = source
        self._last_discrete_dividends_source = source
        return self._cache_and_return_runtime_payload('_runtime_discrete_dividends_cache', cache_key, schedule)

    def get_option_pricing_rate(self, expiration: str, *, now=None) -> Dict[str, Any]:
        """Match the option horizon; keep get_risk_free_rate's 10Y macro field.

        Fetch the whole curve once per analysis. Missing/stale rate metadata
        never silently becomes a zero rate or an unmatched 10Y pricing rate.
        """
        from data_layer.option_pricing_inputs import fetch_treasury_curve, match_treasury_rate
        expiry = self._get_option_expiration_context(expiration, now=now)
        valuation_day = expiry['valuation_time'].date()
        key = valuation_day.isoformat()
        cache = getattr(self, '_runtime_option_curve_cache', None)
        if cache is None:
            cache = self._runtime_option_curve_cache = {}
        curve = self._get_runtime_cache_entry('_runtime_option_curve_cache', key)
        if curve is None:
            curve_file = getattr(self, '_option_curve_cache_file', Path(settings.CACHE_DIR) / 'option_treasury_curve.json')
            try:
                saved = json.loads(curve_file.read_text(encoding='utf-8'))
            except (OSError, TypeError, ValueError):
                saved = {}
            try:
                loader = getattr(self, '_option_curve_loader', fetch_treasury_curve)
                curve = loader(as_of=valuation_day)
                try:
                    curve_file.parent.mkdir(parents=True, exist_ok=True)
                    from output_layer.output_manager import write_text_atomic
                    write_text_atomic(curve_file, json.dumps(curve) + "\n")
                except OSError:
                    pass
            except Exception as exc:
                curve = {**saved, 'fetch_error': str(exc),
                         'retrieval_status': 'cached_after_fetch_failure' if saved else 'unavailable'}
            self._cache_and_return_runtime_payload('_runtime_option_curve_cache', key, curve)
        result = match_treasury_rate(
            curve, horizon_years=expiry['time_to_expiration_years'], valuation_date=valuation_day,
        )
        result['expiration'] = expiry['expiration_date'].isoformat()
        result['retrieval_status'] = curve.get('retrieval_status', 'fetched')
        if curve.get('fetch_error'):
            result['fetch_error'] = curve['fetch_error']
        return result

    def get_option_dividend_inputs(self, ticker: str, expiration: str, *, now=None) -> Dict[str, Any]:
        """Re-use dated provider events, filtered to this contract's exact horizon."""
        from data_layer.option_pricing_inputs import select_dividend_inputs
        expiry = self._get_option_expiration_context(expiration, now=now)
        self.get_discrete_dividends(ticker)
        return select_dividend_inputs(
            getattr(self, '_dividend_events_by_ticker', {}).get(str(ticker).upper(), []),
            valuation_time=expiry['valuation_time'], horizon_years=expiry['time_to_expiration_years'],
        )

    def get_risk_free_rate(self):
        # Minimal injected fetchers used by legacy callers may not initialize
        # runtime caches; preserve their existing fallback semantics.
        runtime_cache_ready = hasattr(self, '_runtime_fetch_ledger')
        if runtime_cache_ready:
            cached = self._get_runtime_cache_entry('_runtime_risk_free_cache', 'risk_free_rate:US10Y')
            if cached is not None:
                return cached
        result = self._get_risk_free_rate_uncached()
        if not runtime_cache_ready:
            return result
        return self._cache_and_return_runtime_payload(
            '_runtime_risk_free_cache', 'risk_free_rate:US10Y', result
        )

    def _get_risk_free_rate_uncached(self):
        """
        獲取無風險利率 (10年期國債收益率)

        返回: float (百分比形式)
        """
        try:
            if not self.fred_client:
                logger.warning("! FRED客户端未初始化，無法獲取利率")
                self._record_fallback_failure('risk_free_rate', 'FRED', '客戶端未初始化')
                return self._resolve_risk_free_rate_fallback('FRED client unavailable')

            logger.info("開始獲取無風險利率...")
            dgs10 = self.fred_client.get_series('DGS10')

            if dgs10 is None or dgs10.empty:
                logger.warning("! 無法獲取10年期國債收益率")
                self._record_fallback_failure('risk_free_rate', 'FRED', '無法獲取數據')
                return self._resolve_risk_free_rate_fallback('FRED returned empty series')

            rate = float(dgs10.dropna().iloc[-1])
            logger.info(f"* 10年期國債收益率: {rate:.2f}%")
            self._cache_risk_free_rate(rate)
            self._record_fallback('risk_free_rate', 'FRED')

            return rate

        except Exception as e:
            logger.error(f"x 獲取無風險利率失敗: {e}")
            self._record_fallback_failure('risk_free_rate', 'FRED', str(e))
            return self._resolve_risk_free_rate_fallback(str(e))

    def _cache_risk_free_rate(self, rate: float) -> None:
        """Persist the latest successful FRED rate for same-run and cross-run fallback."""
        try:
            numeric_rate = float(rate)
        except (TypeError, ValueError):
            return

        self._last_successful_risk_free_rate = numeric_rate

        try:
            cache_file = getattr(self, '_risk_free_rate_cache_file', None)
            if cache_file is None:
                cache_file = Path(settings.CACHE_DIR) / "risk_free_rate_fred.json"
                self._risk_free_rate_cache_file = cache_file

            cache_file.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                'rate': numeric_rate,
                'timestamp': datetime.now(timezone.utc).isoformat(),
                'source': 'FRED',
            }
            self._last_successful_risk_free_rate_at = time.monotonic()
            from output_layer.output_manager import write_text_atomic
            write_text_atomic(cache_file, json.dumps(payload) + "\n")
        except Exception as cache_exc:
            logger.debug("Risk-free rate cache write failed: %s", cache_exc)

    def _load_cached_risk_free_rate(self) -> Optional[float]:
        """Load the last persisted successful FRED rate, if available."""
        max_age_seconds = int(getattr(settings, 'CACHE_DURATION_RISK_FREE_RATE', 24 * 3600) or 24 * 3600)
        max_age_seconds = max(max_age_seconds, 3600)
        cached_rate = getattr(self, '_last_successful_risk_free_rate', None)
        cached_at = getattr(self, '_last_successful_risk_free_rate_at', None)
        if (
            isinstance(cached_rate, (int, float))
            and not isinstance(cached_rate, bool)
            and math.isfinite(float(cached_rate))
            and cached_at is not None
            and (time.monotonic() - float(cached_at)) <= max_age_seconds
        ):
            return float(cached_rate)

        cache_file = getattr(self, '_risk_free_rate_cache_file', None)
        if cache_file is None:
            cache_file = Path(settings.CACHE_DIR) / "risk_free_rate_fred.json"
            self._risk_free_rate_cache_file = cache_file

        if not cache_file.exists():
            return None

        try:
            payload = json.loads(cache_file.read_text(encoding='utf-8'))
            rate = payload.get('rate')
            if isinstance(rate, (int, float)) and not isinstance(rate, bool) and math.isfinite(float(rate)):
                ts_raw = payload.get('timestamp') or payload.get('fetched_at') or payload.get('saved_at')
                age_seconds = None
                if ts_raw:
                    try:
                        saved_dt = datetime.fromisoformat(str(ts_raw).replace('Z', '+00:00'))
                        if saved_dt.tzinfo is None:
                            # Legacy naive timestamps were written in local time.
                            saved_dt = saved_dt.astimezone()
                        age_seconds = (datetime.now(timezone.utc) - saved_dt.astimezone(timezone.utc)).total_seconds()
                    except (TypeError, ValueError):
                        logger.debug("Risk-free rate disk cache has unparseable timestamp: %r", ts_raw)
                        return None
                else:
                    try:
                        age_seconds = time.time() - cache_file.stat().st_mtime
                    except OSError:
                        return None
                if age_seconds > max_age_seconds:
                    logger.debug("Risk-free rate disk cache expired (age=%.0fs > %ss)", age_seconds, max_age_seconds)
                    return None
                self._last_successful_risk_free_rate = float(rate)
                self._last_successful_risk_free_rate_at = time.monotonic()
                return float(rate)
        except Exception as cache_exc:
            logger.debug("Risk-free rate cache read failed: %s", cache_exc)

        return None

    def _resolve_risk_free_rate_fallback(self, failure_reason: str) -> Optional[float]:
        """Return only a dated/previously fetched rate when FRED is unavailable.

        A hard-coded rate would make a missing macro input look like an
        observed market value and would silently change option valuation.
        """
        had_session_rate = isinstance(
            getattr(self, '_last_successful_risk_free_rate', None),
            (int, float),
        )
        cached_rate = self._load_cached_risk_free_rate()
        if cached_rate is not None:
            logger.warning(
                "! 無風險利率改用快取值 %.2f%% (原因: %s)",
                cached_rate,
                failure_reason,
            )
            cache_source = 'FRED session cache' if had_session_rate else 'FRED local cache'
            self._record_fallback('risk_free_rate', cache_source)
            return float(cached_rate)

        logger.warning(
            "! 無風險利率不可用，沒有使用預設值 (原因: %s)",
            failure_reason,
        )
        return None

    def get_vix(self):
        """
        獲取VIX指數（CBOE Volatility Index）

        優先使用 Yahoo Finance 獲取實時 VIX，失敗時降級到 FRED

        返回: float
        """
        try:
            cached_vix = self._get_runtime_cache_entry('_runtime_vix_cache', 'VIX')
            if cached_vix is not None:
                return cached_vix
            # 優先使用 Yahoo Finance 獲取實時 VIX
            logger.info("開始獲取VIX指數...")
            try:
                vix_ticker = yf.Ticker("^VIX")
                vix_data = vix_ticker.history(period="1d")

                if not vix_data.empty:
                    vix_value = float(vix_data['Close'].iloc[-1])
                    if math.isfinite(vix_value) and vix_value > 0:
                        logger.info(f"* VIX指數 (Yahoo Finance 實時): {vix_value:.2f}")
                        self._record_fallback('vix', 'Yahoo Finance')
                        self._set_runtime_cache_entry('_runtime_vix_cache', 'VIX', vix_value)
                        return vix_value
                else:
                    logger.warning("! Yahoo Finance VIX 數據為空，降級到 FRED")
                    self._record_fallback_failure('vix', 'Yahoo Finance', '數據為空')
            except Exception as e:
                logger.warning(f"! Yahoo Finance 獲取 VIX 失敗: {e}，降級到 FRED")
                self._record_fallback_failure('vix', 'Yahoo Finance', str(e))

            # 降級：使用 FRED 獲取 VIX（C-06: 失敗或 NaN 時改為繼續落入 CBOE EOD 備援，不提前 return None）
            if self.fred_client:
                try:
                    vix = self.fred_client.get_series('VIXCLS')
                    if vix is not None and not vix.empty:
                        valid_vix = vix.dropna()
                        if not valid_vix.empty:
                            vix_value = float(valid_vix.iloc[-1])
                            if math.isfinite(vix_value) and vix_value > 0:
                                logger.info(f"* VIX指數 (FRED 收盤價): {vix_value:.2f}")
                                logger.warning("  ! 注意：FRED VIX 數據可能有1天延遲")
                                self._set_runtime_cache_entry('_runtime_vix_cache', 'VIX', vix_value)
                                self._record_fallback('vix', 'FRED')
                                return vix_value
                        logger.warning("! FRED VIX 數據為 NaN 或無效，嘗試免費 CBOE EOD 備援")
                        self._record_fallback_failure('vix', 'FRED', 'invalid_nan_vix')
                    else:
                        logger.warning("! FRED 無法獲取VIX，嘗試免費 CBOE EOD 備援")
                        self._record_fallback_failure('vix', 'FRED', '無法獲取數據')
                except Exception as fred_exc:
                    logger.warning(f"! FRED 獲取 VIX 失敗: {fred_exc}，嘗試免費 CBOE EOD 備援")
                    self._record_fallback_failure('vix', 'FRED', str(fred_exc))
            else:
                logger.warning("! FRED客户端未初始化，嘗試免費 CBOE EOD VIX 降級")

            # Phase 1 ($0): CBOE free public EOD CSV fallback for VIX
            try:
                regime = self.get_macro_volatility_regime()
                cboe_vix = regime.get('vix') if isinstance(regime, dict) else None
                if cboe_vix is not None and math.isfinite(float(cboe_vix)) and float(cboe_vix) > 0:
                    logger.info(f"* VIX指數 (CBOE EOD 免費CSV): {float(cboe_vix):.2f}")
                    self._set_runtime_cache_entry('_runtime_vix_cache', 'VIX', float(cboe_vix))
                    self._record_fallback('vix', 'CBOE_EOD')
                    return float(cboe_vix)
            except Exception as cboe_exc:
                logger.debug("CBOE EOD VIX fallback failed: %s", cboe_exc)

            self._log_attempt_path('vix')
            return None

        except Exception as e:
            logger.error(f"x 獲取VIX失敗: {e}")
            self._log_attempt_path('vix')
            return None

    def get_macro_volatility_regime(self, *, force_refresh: bool = False, allow_network: bool = True) -> Dict[str, Any]:
        """Fetch free CBOE EOD volatility regime (VIX/VIX9D/VIX3M/VVIX/SKEW, Contango vs Backwardation)."""
        from data_layer.cboe_eod_client import CBOEEODClient
        client = getattr(self, '_cboe_eod_client', None)
        if client is None:
            client = CBOEEODClient(cache_dir=Path(settings.CACHE_DIR) / 'cboe_eod')
            self._cboe_eod_client = client
        return client.get_volatility_regime(force_refresh=force_refresh, allow_network=allow_network)

    def get_borrow_rate(
        self,
        ticker: str,
        *,
        spot: Optional[float] = None,
        strike: Optional[float] = None,
        call_mid: Optional[float] = None,
        put_mid: Optional[float] = None,
        risk_free_rate: Optional[float] = None,
        time_to_expiration: Optional[float] = None,
        dividend_yield: float = 0.0,
        discrete_dividends: Optional[list] = None,
        allow_network: bool = True,
    ) -> Dict[str, Any]:
        """Resolve annualized SLB borrow fee rate b via IBKR free FTP usa.txt + OPRA parity cross-check."""
        from data_layer.borrow_rate_provider import IBKRBorrowRateProvider
        provider = getattr(self, '_borrow_rate_provider', None)
        if provider is None:
            provider = IBKRBorrowRateProvider(cache_dir=Path(settings.CACHE_DIR) / 'borrow_rates')
            self._borrow_rate_provider = provider
        return provider.get_borrow_rate(
            ticker,
            spot=spot,
            strike=strike,
            call_mid=call_mid,
            put_mid=put_mid,
            risk_free_rate=risk_free_rate,
            time_to_expiration=time_to_expiration,
            dividend_yield=dividend_yield,
            discrete_dividends=discrete_dividends,
            allow_network=allow_network,
        )

    # ==================== 歷史IV數據 ====================

    def get_historical_iv(self, ticker: str, days: int = 252) -> Optional[pd.Series]:
        """優先拉取 IBKR OPTION_IMPLIED_VOLATILITY 歷史 IV30，其次本地觀測 IV，最後退回 HV30 proxy。"""
        cache_key = (str(ticker or '').upper(), int(days))
        cached = self._get_runtime_cache_entry('_runtime_historical_iv_cache', cache_key)
        if cached is not None:
            return cached
        try:
            logger.info(f"開始獲取 {ticker} 歷史 IV 序列 ({days} 天)...")
            required_points = max(1, min(int(days), 200))
            self.last_historical_iv_details = {}

            # Phase 1 ($0): IBKR OPTION_IMPLIED_VOLATILITY 1-year observed IV30 history
            ibkr_partial_candidate = None
            ibkr_partial_details = None
            if (
                getattr(self, 'use_ibkr', False)
                and getattr(self, 'ibkr_client', None) is not None
                and hasattr(self.ibkr_client, 'get_historical_iv_series')
                and self.ibkr_client.is_connected()
            ):
                try:
                    duration_str = '2 Y' if int(days) > 260 else '1 Y'
                    ibkr_iv_series = self.ibkr_client.get_historical_iv_series(
                        ticker,
                        duration=duration_str,
                        what_to_show='OPTION_IMPLIED_VOLATILITY',
                    )
                    if ibkr_iv_series is not None and len(ibkr_iv_series) >= 2:
                        ibkr_iv_series = ibkr_iv_series.iloc[-min(int(days), len(ibkr_iv_series)):]
                        details = dict(getattr(ibkr_iv_series, 'attrs', {}).get('historical_iv_details') or {})
                        details.setdefault('mode', 'ibkr_observed_iv')
                        details.setdefault('source', 'ibkr_historical_option_implied_volatility')
                        details['data_points'] = len(ibkr_iv_series)
                        details['data_points_available'] = len(ibkr_iv_series)
                        details['data_points_required'] = required_points
                        details['supports_iv_rank'] = len(ibkr_iv_series) >= required_points
                        ibkr_iv_series.attrs['historical_iv_details'] = details
                        # H-10: Only return immediately if IBKR meets required_points; otherwise check local history first!
                        if len(ibkr_iv_series) >= required_points:
                            self.last_historical_iv_details = details
                            self._record_fallback('historical_iv', 'IBKR_OPTION_IMPLIED_VOLATILITY')
                            return self._cache_and_return_runtime_payload(
                                '_runtime_historical_iv_cache', cache_key, ibkr_iv_series
                            )
                        ibkr_partial_candidate = ibkr_iv_series
                        ibkr_partial_details = details
                except Exception as ibkr_iv_exc:
                    logger.warning(f"! IBKR 歷史 IV30 獲取失敗，將嘗試備援: {ibkr_iv_exc}")

            if getattr(self, 'enable_local_observed_iv_history', False):
                local_series = self._load_local_observed_iv_history(ticker, required_points)
                if local_series is not None and len(local_series) > 0:
                    if ibkr_partial_candidate is None or len(local_series) > len(ibkr_partial_candidate):
                        return self._cache_and_return_runtime_payload(
                            '_runtime_historical_iv_cache', cache_key, local_series
                        )

            if ibkr_partial_candidate is not None:
                self.last_historical_iv_details = ibkr_partial_details or {}
                self._record_fallback('historical_iv', 'IBKR_OPTION_IMPLIED_VOLATILITY')
                return self._cache_and_return_runtime_payload(
                    '_runtime_historical_iv_cache', cache_key, ibkr_partial_candidate
                )

            extended_days = days + 30
            try:
                stock = yf.Ticker(ticker)
                calendar_days = int(extended_days * 1.5)
                hist = stock.history(period=f"{calendar_days}d")

                if hist.empty or len(hist) < 30:
                    logger.warning(f"! {ticker} ????????????? HV proxy")
                    return None

                log_returns = np.log(hist['Close'] / hist['Close'].shift(1))
                rolling_hv = log_returns.rolling(window=30).std() * np.sqrt(252)
                rolling_hv = rolling_hv.dropna()

                if len(rolling_hv) < days:
                    logger.warning(f"! {ticker} 30-day HV ????: {len(rolling_hv)} < {days}")
                    if len(rolling_hv) < 60:
                        return None
                    logger.info(f"  ???? HV ??: {len(rolling_hv)} ?")

                historical_iv = rolling_hv.iloc[-min(days, len(rolling_hv)):]
                details = {
                    'mode': 'hv_proxy',
                    'source': 'yfinance_historical_price_hv30_proxy',
                    'proxy_source': 'yfinance_historical_price_hv30_proxy',
                    'supports_iv_rank': False,
                    'data_points': len(historical_iv),
                    'data_points_available': len(historical_iv),
                    'data_points_required': required_points,
                    'message': 'Do not compute IV Rank/Percentile from a 30-day HV proxy.',
                }
                historical_iv.attrs['historical_iv_details'] = details
                self.last_historical_iv_details = details

                logger.info(f"* ??? {ticker} ? HV proxy ????: {len(historical_iv)} ?")
                return self._cache_and_return_runtime_payload(
                    '_runtime_historical_iv_cache', cache_key, historical_iv
                )

            except Exception as e:
                logger.warning(f"! yfinance ?? IV ????: {e}")
                return None

        except Exception as e:
            logger.error(f"x ???? IV ??: {e}")
            return None

    def _load_local_observed_iv_history(self, ticker: str, required_points: int) -> Optional[pd.Series]:
        report_dir = Path(settings.OUTPUT_DIR) / ticker / 'json'
        if not report_dir.exists():
            return None

        values = []
        for report_path in sorted(report_dir.glob(f'report_{ticker}_*.json')):
            try:
                payload = json.loads(report_path.read_text(encoding='utf-8'))
            except Exception:
                continue

            module17 = (payload.get('calculations') or {}).get('module17_implied_volatility') or {}
            call_iv = ((module17.get('call') or {}).get('implied_volatility'))
            put_iv = ((module17.get('put') or {}).get('implied_volatility'))
            observed = [float(iv) for iv in (call_iv, put_iv) if isinstance(iv, (int, float)) and iv > 0]
            if not observed:
                continue
            values.append(sum(observed) / len(observed))

        if not values:
            return None

        series = pd.Series(values, dtype=float)
        details = {
            'mode': 'local_observed_iv',
            'source': 'local_report_history_atm_iv',
            'supports_iv_rank': len(series) >= required_points,
            'data_points': len(series),
            'data_points_available': len(series),
            'data_points_required': required_points,
            'message': (
                'Local observed ATM IV history loaded from prior reports.'
                if len(series) >= required_points
                else 'Observed ATM IV history is available locally, but sample is too short. Do not compute IV Rank/Percentile yet.'
            ),
        }
        series.attrs['historical_iv_details'] = details
        self.last_historical_iv_details = details
        logger.info(f"* ??????? ATM IV ??: {len(series)} ?")
        return series

    def get_earnings_calendar(self, ticker):
        """One calendar lookup per symbol/run, including unsuccessful lookups."""
        symbol = str(ticker).strip().upper()
        cache = getattr(self, '_runtime_earnings_calendar_cache', None)
        if cache is None:
            cache = self._runtime_earnings_calendar_cache = {}
        scoped_key = self._effective_runtime_cache_key('_runtime_earnings_calendar_cache', symbol)
        if scoped_key in cache:
            cached_val = self._get_runtime_cache_entry('_runtime_earnings_calendar_cache', symbol)
            if cached_val is not None or (scoped_key in cache and cache.get(scoped_key) is None):
                return cached_val
        result = self._get_earnings_calendar_uncached(symbol)
        if isinstance(result, dict):
            result = {**result, 'ticker': symbol,
                      'observed_at': datetime.now(timezone.utc).isoformat(timespec='seconds')}
            self._set_runtime_cache_entry('_runtime_earnings_calendar_cache', symbol, result)
        else:
            cache[scoped_key] = None
            written_at = getattr(self, '_runtime_cache_written_at', None)
            if written_at is None:
                written_at = self._runtime_cache_written_at = {}
            written_at[('_runtime_earnings_calendar_cache', scoped_key)] = time.time()
        self._record_runtime_fetch(f'_runtime_earnings_calendar_cache:{symbol}', event='fetch',
                                   source=result.get('data_source') if isinstance(result, dict) else None)
        return self._clone_runtime_payload(result)

    def _get_earnings_calendar_uncached(self, ticker):
        """
        獲取業績發布日期（多層降級）- 岗位10監察

        降級順序:
        1. Finnhub API
        2. yfinance calendar
        3. 歷史業績日期推測（+90天）

        參數:
            ticker: 股票代碼

        返回: dict
        {
            'next_earnings_date': str (YYYY-MM-DD),
            'earnings_call_time': str,
            'eps_estimate': float,
            'revenue_estimate': float,
            'data_source': str,  # 'finnhub', 'yfinance', 'estimated'
            'is_estimated': bool,
            'confidence': str  # 'high', 'medium', 'low'
        }
        """
        logger.info(f"開始獲取 {ticker} 業績日期...")

        # 方案1: 優先使用 Finnhub
        if self.finnhub_client:
            try:
                logger.info("  使用 Finnhub API...")

                # 獲取財報日曆 (未來90天)
                from_date = datetime.now(EASTERN).strftime('%Y-%m-%d')
                to_date = (datetime.now(EASTERN) + timedelta(days=90)).strftime('%Y-%m-%d')

                earnings = self.finnhub_client.earnings_calendar(
                    _from=from_date,
                    to=to_date,
                    symbol=ticker,
                    international=False
                )

                if earnings and 'earningsCalendar' in earnings:
                    # Neither ordering nor symbol isolation is assumed.
                    calendar = []
                    for row in earnings['earningsCalendar'] or []:
                        if not isinstance(row, dict) or str(row.get('symbol') or '').upper() != ticker:
                            continue
                        try:
                            event_date = datetime.strptime(str(row.get('date')), '%Y-%m-%d').date()
                        except (TypeError, ValueError):
                            continue
                        if from_date <= event_date.isoformat() <= to_date:
                            calendar.append(row)
                    calendar.sort(key=lambda row: row['date'])

                    if len(calendar) > 0:
                        next_earnings = calendar[0]

                        result = {
                            'next_earnings_date': next_earnings.get('date', ''),
                            'earnings_call_time': next_earnings.get('hour') or 'unknown',
                            'eps_estimate': next_earnings.get('epsEstimate', 0),
                            'revenue_estimate': next_earnings.get('revenueEstimate', 0),
                            'data_source': 'finnhub',
                            'is_estimated': False,
                            'confidence': 'high'
                        }

                        logger.info(f"* 從 Finnhub 獲取 {ticker} 業績日期: {result['next_earnings_date']} ({result['earnings_call_time']})")
                        self._record_fallback('earnings_calendar', 'finnhub')
                        return result

                logger.warning(f"! Finnhub 無 {ticker} 近期業績安排，嘗試降級到 yfinance")
                self._record_fallback_failure('earnings_calendar', 'Finnhub', '無近期業績安排')

            except Exception as e:
                logger.warning(f"! Finnhub 獲取業績日期失敗: {e}，降級到 yfinance")
                self._record_api_failure('Finnhub', f"get_earnings_calendar: {e}")
                self._record_fallback_failure('earnings_calendar', 'Finnhub', str(e))
        else:
            logger.info("  Finnhub 客戶端未初始化，跳過")
            self._record_fallback_failure('earnings_calendar', 'Finnhub', '客戶端未初始化')

        # 方案2: 降級到 yfinance calendar
        try:
            logger.info("  使用 yfinance calendar...")
            calendar = self._get_cached_yfinance_payload(ticker, 'calendar')
            earnings_dates = self._extract_yfinance_earnings_dates(calendar)

            next_date = None
            if earnings_dates:
                today = datetime.now(EASTERN).date()
                future_dates = [ts for ts in earnings_dates if ts.date() >= today]
                next_date = min(future_dates, key=lambda ts: ts.date()) if future_dates else None

            if next_date is not None:
                result = {
                    'next_earnings_date': next_date.strftime('%Y-%m-%d'),
                    'earnings_call_time': 'unknown',
                    'eps_estimate': 0,
                    'revenue_estimate': 0,
                    'data_source': 'yfinance',
                    'is_estimated': False,
                    'confidence': 'medium'
                }

                logger.info(f"* 敺?yfinance ?脣? {ticker} 璆剔蜀?交?: {result['next_earnings_date']}")
                self._record_fallback('earnings_calendar', 'yfinance')
                return result

            if False and calendar is not None and not getattr(calendar, 'empty', True):
                # yfinance calendar 返回 DataFrame，包含 'Earnings Date' 等信息
                if 'Earnings Date' in calendar.index:
                    earnings_date = calendar.loc['Earnings Date']

                    # 處理可能的多個日期（範圍）
                    if isinstance(earnings_date, pd.Series):
                        # 取第一個日期
                        next_date = earnings_date.iloc[0] if len(earnings_date) > 0 else None
                    else:
                        next_date = earnings_date

                    if next_date and not pd.isna(next_date):
                        # 轉換為字符串格式
                        if isinstance(next_date, pd.Timestamp):
                            date_str = next_date.strftime('%Y-%m-%d')
                        else:
                            date_str = str(next_date)

                        result = {
                            'next_earnings_date': date_str,
                            'earnings_call_time': 'unknown',  # yfinance 不提供
                            'eps_estimate': 0,  # yfinance calendar 不提供
                            'revenue_estimate': 0,
                            'data_source': 'yfinance',
                            'is_estimated': False,
                            'confidence': 'medium'
                        }

                        logger.info(f"* 從 yfinance 獲取 {ticker} 業績日期: {result['next_earnings_date']}")
                        self._record_fallback('earnings_calendar', 'yfinance')
                        return result

            logger.warning(f"! yfinance 無 {ticker} 業績日期，嘗試歷史推測")
            self._record_fallback_failure('earnings_calendar', 'yfinance', '無業績日期')

        except Exception as e:
            logger.warning(f"! yfinance 獲取業績日期失敗: {e}，嘗試歷史推測")
            self._record_api_failure('yfinance', f"get_earnings_calendar: {e}")
            self._record_fallback_failure('earnings_calendar', 'yfinance', str(e))

        # Historical cadence does not establish a provider-confirmed future event date.
        logger.warning("Earnings calendar unavailable; no provider-confirmed date")

        # 所有方案都失敗，輸出完整嘗試路徑
        self._log_attempt_path('earnings_calendar')
        logger.error(f"x 所有方案都無法獲取 {ticker} 業績日期")
        return None

    def _validate_and_supplement_finviz_data(
        self,
        finviz_data: Dict,
        ticker: str
    ) -> Optional[Dict]:
        """
        驗證 Finviz 數據並補充缺失的關鍵字段

        策略:
        1. 檢查關鍵字段（price, eps, pe）是否存在
        2. 如果關鍵字段缺失，嘗試從 yfinance 補充
        3. 記錄缺失和補充的字段
        4. 評估數據質量（complete/partial/minimal）

        參數:
            finviz_data: Finviz 原始數據
            ticker: 股票代碼

        返回:
            增強後的數據字典，包含:
            - missing_fields: 缺失的字段列表
            - supplemented_fields: 從其他源補充的字段列表
            - data_quality: 'complete' | 'partial' | 'minimal'
            - data_source: 'Finviz' | 'Finviz+yfinance'

            驗證失敗返回 None
        """
        try:
            # 定義關鍵字段和所有預期字段
            critical_fields = ['price']
            all_expected_fields = [
                'price', 'eps_ttm', 'pe', 'forward_pe', 'peg', 'market_cap',
                'volume', 'dividend_yield', 'beta', 'atr', 'rsi',
                'company_name', 'sector', 'industry', 'target_price',
                'profit_margin', 'operating_margin', 'roe', 'roa', 'debt_eq',
                'insider_own', 'inst_own', 'short_float', 'avg_volume', 'eps_next_y'
            ]

            # 檢查缺失字段
            missing_fields = []
            missing_critical = []

            for field in all_expected_fields:
                if field not in finviz_data or finviz_data[field] is None:
                    missing_fields.append(field)
                    if field in critical_fields:
                        missing_critical.append(field)

            # 記錄缺失字段
            if missing_fields:
                logger.warning(f"! Finviz 缺失字段 ({len(missing_fields)}/{len(all_expected_fields)}): {', '.join(missing_fields[:5])}")
                if len(missing_fields) > 5:
                    logger.debug(f"  完整缺失列表: {', '.join(missing_fields)}")

            # 如果關鍵字段缺失，嘗試從 yfinance 補充
            supplemented_fields = []
            if missing_critical:
                logger.info(f"  嘗試從 yfinance 補充關鍵字段: {', '.join(missing_critical)}")

                try:
                    info = self._get_cached_yfinance_payload(ticker, 'info') or {}

                    # 補充 price (P0-26: never mutate cached info dict or overwrite with 0.0)
                    if 'price' in missing_critical:
                        fallback_price = self._first_positive_number(
                            info.get('currentPrice'),
                            info.get('regularMarketPrice'),
                            default=None,
                        )
                        if fallback_price is not None:
                            finviz_data['price'] = fallback_price
                            supplemented_fields.append('price')
                            logger.debug(f"  * 補充 price: ${fallback_price:.2f}")

                    # 補充 eps
                    if 'eps_ttm' in missing_critical and 'trailingEps' in info:
                        finviz_data['eps_ttm'] = info['trailingEps']
                        supplemented_fields.append('eps_ttm')
                        logger.debug(f"  * 補充 eps_ttm: ${info['trailingEps']:.2f}")

                    # 補充 pe
                    if 'pe' in missing_critical and 'trailingPE' in info:
                        finviz_data['pe'] = info['trailingPE']
                        supplemented_fields.append('pe')
                        logger.debug(f"  * 補充 pe: {info['trailingPE']:.2f}")

                    if supplemented_fields:
                        logger.info(f"  * 成功補充 {len(supplemented_fields)} 個關鍵字段")

                except Exception as e:
                    logger.warning(f"  ! yfinance 補充失敗: {e}")

            # 再次檢查關鍵字段
            still_missing_critical = [f for f in critical_fields
                                     if f not in finviz_data or finviz_data[f] is None]

            if still_missing_critical:
                logger.error(f"  x 關鍵字段仍然缺失: {', '.join(still_missing_critical)}")
                return None

            # 計算數據質量
            available_fields = sum(1 for f in all_expected_fields
                                 if f in finviz_data and finviz_data[f] is not None)
            quality_ratio = available_fields / len(all_expected_fields)

            if quality_ratio >= 0.9:
                data_quality = 'complete'
            elif quality_ratio >= 0.6:
                data_quality = 'partial'
            else:
                data_quality = 'minimal'

            logger.debug(f"  數據質量: {data_quality} ({available_fields}/{len(all_expected_fields)} 字段可用)")

            # 添加元數據
            missing_fields = [
                field for field in all_expected_fields
                if finviz_data.get(field) is None
            ]
            finviz_data['missing_fields'] = missing_fields
            finviz_data['supplemented_fields'] = supplemented_fields
            finviz_data['data_quality'] = data_quality
            finviz_data['data_source'] = 'Finviz+yfinance' if supplemented_fields else 'Finviz'

            return finviz_data

        except Exception as e:
            logger.error(f"x Finviz 數據驗證失敗: {e}")
            return None

    def _estimate_earnings_date_from_history(self, ticker: str) -> Optional[Dict]:
        """Historical cadence is not a provider-confirmed future event date."""
        logger.debug("Historical earnings cadence is not used as a future event substitute")
        return None

    def get_dividend_calendar(self, ticker, *, as_of=None):
        """
        獲取派息日期 - 岗位9監察

        只接受觀察日當天或之後有日期的供應商事件；歷史派息不推算未來除息日。

        參數:
            ticker: 股票代碼

        返回: dict
        {
            'ex_dividend_date': str (YYYY-MM-DD),
            'payment_date': str (YYYY-MM-DD),
            'dividend_amount': float,
            'frequency': str
        }
        """
        try:
            logger.info(f"開始獲取 {ticker} 派息信息...")
            from calculation_layer.intraday_session import EASTERN

            valuation_time = as_of or datetime.now(EASTERN)
            if not isinstance(valuation_time, datetime):
                valuation_time = datetime.combine(valuation_time, datetime.min.time(), tzinfo=EASTERN)
            elif valuation_time.tzinfo is None:
                valuation_time = valuation_time.replace(tzinfo=EASTERN)
            else:
                valuation_time = valuation_time.astimezone(EASTERN)
            valuation_day = valuation_time.date()

            # 方法1: 使用yfinance (主要)
            info = self._get_cached_yfinance_payload(ticker, 'info') or {}

            result = {
                'ex_dividend_date': '',
                'payment_date': '',
                'dividend_amount': None,
                'annual_dividend_rate': None,
                'frequency': '',
                'event_status': 'unavailable',
                'data_source': None,
                'issuer_confirmed': False,
            }

            # Yahoo exDividendDate may be the latest historical date. It is
            # usable as a calendar event only when it is not before valuation.
            if 'exDividendDate' in info and info['exDividendDate']:
                try:
                    ex_date = datetime.fromtimestamp(
                        float(info['exDividendDate']), tz=timezone.utc
                    ).astimezone(EASTERN).date()
                    if ex_date >= valuation_day:
                        result['ex_dividend_date'] = ex_date.isoformat()
                        result['event_status'] = 'provider_reported_next'
                        result['data_source'] = 'yfinance_info'
                    else:
                        result['event_status'] = 'historical_only'
                        result['data_source'] = 'yfinance_info'
                except (TypeError, ValueError, OSError, OverflowError):
                    logger.debug('無法解析 Yahoo 除息日期: %r', info.get('exDividendDate'))

            # dividendRate is an annualized rate, not the amount of the next
            # individual payment. Keep it separate from event cash amounts.
            try:
                annual_rate = float(info.get('dividendRate'))
                if math.isfinite(annual_rate) and annual_rate >= 0:
                    result['annual_dividend_rate'] = annual_rate
            except (TypeError, ValueError):
                pass

            # 推測派息頻率
            dividends = self._get_cached_yfinance_payload(ticker, 'dividends')
            if dividends is not None and len(dividends) >= 4:
                result['frequency'] = '季度'
            elif dividends is not None and len(dividends) >= 2:
                result['frequency'] = '半年'
            elif dividends is not None and len(dividends) >= 1:
                result['frequency'] = '年度'
            if dividends is not None and len(dividends) > 0 and not result['ex_dividend_date']:
                result['event_status'] = 'historical_only'
                result['data_source'] = result['data_source'] or 'yfinance_dividend_history'

            if result['ex_dividend_date']:
                logger.info(f"* {ticker} 除息日: {result['ex_dividend_date']}")
                self._record_fallback('dividend_calendar', 'yfinance')
                return result
            else:
                logger.warning(f"! yfinance 無 {ticker} 除息日期，嘗試 Finnhub")
                self._record_fallback_failure('dividend_calendar', 'yfinance', '無除息日期')

            # 方法2: 使用finnhub (備用)
            if self.finnhub_client:
                logger.info(f"  嘗試使用Finnhub獲取派息信息...")

                try:
                    dividends_data = self.finnhub_client.stock_dividends(
                        ticker,
                        _from=(valuation_day - timedelta(days=365)).strftime('%Y-%m-%d'),
                        to=(valuation_day + timedelta(days=180)).strftime('%Y-%m-%d')
                    )

                    if dividends_data and len(dividends_data) > 0:
                        future_dividends = []
                        for event in dividends_data:
                            try:
                                ex_day = datetime.strptime(
                                    str(event.get('exDate', '')), '%Y-%m-%d'
                                ).date()
                            except (TypeError, ValueError):
                                continue
                            if ex_day >= valuation_day:
                                future_dividends.append((ex_day, event))

                        if not future_dividends:
                            result['event_status'] = 'historical_only'
                            result['data_source'] = 'Finnhub'
                            self._record_fallback_failure(
                                'dividend_calendar', 'Finnhub',
                                '回應沒有觀察日當天或之後的除息事件'
                            )
                            return result

                        ex_day, next_event = min(future_dividends, key=lambda item: item[0])
                        result['ex_dividend_date'] = ex_day.isoformat()
                        result['payment_date'] = next_event.get('payDate', '') or ''
                        try:
                            amount = float(next_event.get('amount'))
                            if math.isfinite(amount) and amount >= 0:
                                result['dividend_amount'] = amount
                        except (TypeError, ValueError):
                            pass
                        result['event_status'] = 'provider_reported_next'
                        result['data_source'] = 'Finnhub'

                        logger.info(f"* {ticker} 除息日(Finnhub): {result['ex_dividend_date']}")
                        self._record_fallback('dividend_calendar', 'Finnhub')
                        return result
                    else:
                        logger.warning(f"! Finnhub 無 {ticker} 派息數據")
                        self._record_fallback_failure('dividend_calendar', 'Finnhub', '無派息數據')
                except Exception as e:
                    logger.warning(f"  Finnhub派息數據獲取失敗: {e}")
                    self._record_fallback_failure('dividend_calendar', 'Finnhub', str(e))
            else:
                self._record_fallback_failure('dividend_calendar', 'Finnhub', '客戶端未初始化')

            # 所有方案都失敗，輸出完整嘗試路徑
            self._log_attempt_path('dividend_calendar')
            logger.warning(f"! {ticker} 無派息信息")
            return result

        except Exception as e:
            logger.error(f"x 獲取 {ticker} 派息信息失敗: {e}")
            self._log_attempt_path('dividend_calendar')
            return None

    # ==================== 完整數據包 ====================

    @staticmethod
    def _normalize_earnings_session(raw_session: Any) -> str:
        """Normalize earnings release session label into 'bmo' | 'amc' | 'unknown' (R2-C03)."""
        text = str(raw_session or '').strip().lower()
        if text in {'bmo', 'before market open', 'pre-market', 'premarket', 'before_open', 'morning'}:
            return 'bmo'
        if text in {'amc', 'after market close', 'post-market', 'postmarket', 'after_close', 'afterhours', 'evening'}:
            return 'amc'
        return 'unknown'

    def get_historical_earnings_dates(self, ticker: str, limit: int = 8) -> List[Dict[str, Any]]:
        """Return strictly past historical earnings dates with BMO/AMC session tags (R2-C03)."""
        sym = str(ticker or '').strip().upper()
        max_items = max(1, int(limit or 8))
        today_et = datetime.now(EASTERN).date()
        records_by_date: Dict[str, str] = {}

        # 1. Try Finnhub company_earnings / earnings_calendar (past 2.5 years)
        if getattr(self, 'finnhub_client', None) is not None:
            try:
                from_dt = (today_et - timedelta(days=920)).strftime('%Y-%m-%d')
                to_dt = (today_et - timedelta(days=1)).strftime('%Y-%m-%d')
                cal = self.finnhub_client.earnings_calendar(_from=from_dt, to=to_dt, symbol=sym)
                for row in (cal.get('earningsCalendar') or []) if isinstance(cal, dict) else []:
                    raw_d = str(row.get('date') or '')[:10]
                    if not raw_d:
                        continue
                    try:
                        d_obj = datetime.strptime(raw_d, '%Y-%m-%d').date()
                    except ValueError:
                        continue
                    if d_obj >= today_et:
                        continue
                    sess = self._normalize_earnings_session(row.get('hour'))
                    prev = records_by_date.get(raw_d)
                    if prev is None or (prev == 'unknown' and sess != 'unknown'):
                        records_by_date[raw_d] = sess
            except Exception as fh_exc:
                logger.debug("Finnhub historical earnings dates skipped for %s: %s", sym, fh_exc)

        # 2. Fallback / supplement with yfinance get_earnings_dates
        if len(records_by_date) < max_items:
            try:
                tk = yf.Ticker(sym)
                ed_df = tk.get_earnings_dates(limit=max(16, max_items * 2))
                if ed_df is not None and not ed_df.empty:
                    for idx_ts in ed_df.index:
                        try:
                            ts_obj = pd.Timestamp(idx_ts)
                            if ts_obj.tzinfo is not None:
                                ts_et = ts_obj.tz_convert(EASTERN)
                                d_obj = ts_et.date()
                                if ts_et.hour < 12:
                                    sess = 'bmo'
                                elif ts_et.hour >= 16:
                                    sess = 'amc'
                                else:
                                    sess = 'unknown'
                            else:
                                d_obj = ts_obj.date()
                                sess = 'unknown'
                        except Exception:
                            continue
                        if d_obj >= today_et:
                            continue
                        raw_d = d_obj.isoformat()
                        if raw_d not in records_by_date or (records_by_date[raw_d] == 'unknown' and sess != 'unknown'):
                            records_by_date[raw_d] = sess
            except Exception as yf_exc:
                logger.debug("yfinance historical earnings dates skipped for %s: %s", sym, yf_exc)

        ordered = sorted(records_by_date.items(), key=lambda item: item[0], reverse=True)
        return [{'date': d_str, 'session': sess} for d_str, sess in ordered[:max_items]]

    def get_complete_analysis_data(
        self,
        ticker,
        expiration=None,
        include_dark_pool=False,
        include_all_strikes=False,
    ):
        """
        獲取完整的分析所需數據包

        參數:
            ticker: 股票代碼
            expiration: 期權到期日期 (可選)
            include_dark_pool: 是否攔截暗池大單 (Phase 5)

        返回: dict (包含所有必需數據)
        """
        try:
            logger.info("=" * 70)
            logger.info(f"開始獲取 {ticker} 的完整分析數據包...")
            logger.info("=" * 70)

            # 1. 股票基本信息
            logger.info("\n[步驟1/6] 獲取股票基本信息...")
            self.reset_runtime_caches()
            stock_info = self.get_stock_info(ticker, include_dark_pool=include_dark_pool)
            if not stock_info:
                logger.warning(f"! 無法從 API 獲取 {ticker} 基本信息，使用降級方案...")
                # 降級方案：缺失欄位保留 None，不偽造數值預設值 (H-01)
                stock_info = {
                    'ticker': ticker,
                    'current_price': None,
                    'open': None,
                    'high': None,
                    'low': None,
                    'volume': None,
                    'market_cap': None,
                    'pe_ratio': None,
                    'dividend_rate': None,
                    'eps': None,
                    'fifty_two_week_high': None,
                    'fifty_two_week_low': None,
                    'beta': None,
                    'company_name': ticker,
                    'sector': None,
                    'industry': None,
                    'data_source': 'unavailable',
                    'status': 'unavailable',
                }

            current_price = stock_info.get('current_price')
            current_price_source = stock_info.get('current_price_source') or stock_info.get('data_source') or 'unavailable'

            if self.use_ibkr and self.ibkr_client and self.ibkr_client.is_connected():
                try:
                    ibkr_live_data = stock_info.get('_ibkr_live_data') or self.ibkr_client.get_stock_full_data(ticker)
                    ibkr_live_price = self._first_positive_number(
                        ibkr_live_data.get('mark_price') if ibkr_live_data else None,
                        ibkr_live_data.get('price') if ibkr_live_data else None,
                        ibkr_live_data.get('last_price') if ibkr_live_data else None,
                        default=0.0,
                    )
                    if ibkr_live_price > 0:
                        ibkr_quote = {
                            **stock_info,
                            'current_price': float(ibkr_live_price),
                            'current_price_source': 'ibkr_live_tick',
                            'price_data_source': 'ibkr_tick',
                            'price_is_previous_close': ibkr_live_data.get('price_is_previous_close'),
                            'source_timestamp': ibkr_live_data.get('source_timestamp'),
                            'observed_at': ibkr_live_data.get('observed_at'),
                            'market_data_type': ibkr_live_data.get('market_data_type'),
                            'outside_rth': ibkr_live_data.get('outside_rth'),
                        }
                        ibkr_quote = self._enforce_stock_quote_freshness(ibkr_quote)
                        if ibkr_quote.get('quote_usable_for_execution'):
                            stock_info = ibkr_quote
                            current_price = float(ibkr_live_price)
                            current_price_source = 'ibkr_live_tick'
                            stock_info['ibkr_live_price'] = current_price
                            stock_info['ibkr_live_price_fields'] = {
                            'price': ibkr_live_data.get('price'),
                            'mark_price': ibkr_live_data.get('mark_price'),
                            'last_price': ibkr_live_data.get('last_price'),
                        }
                            logger.info(f"  * Using recent IBKR observation for intraday analysis: ${current_price:.2f}")
                        else:
                            logger.warning(
                                "  ! IBKR underlying quote is not usable: %s",
                                ibkr_quote.get('freshness_reason') or ibkr_quote.get('freshness'),
                            )
                    # Preserve the complete read-only stock tick snapshot for
                    # Modules 36/37.  Do not flatten missing shortable fields
                    # into zero: downstream reports must distinguish unknown
                    # broker data from a real zero.
                    if isinstance(ibkr_live_data, dict):
                        stock_info['ibkr_stock_snapshot'] = dict(ibkr_live_data)
                except Exception as exc:
                    logger.warning(f"  ! IBKR live stock price refresh failed: {exc}")

            # ✅ 補充 Finviz 數據（如果主數據源不是 Finviz）
            if False and stock_info.get('data_source') != 'Finviz' and hasattr(self, 'finviz_scraper') and self.finviz_scraper:
                logger.info("  補充 Finviz 數據...")
                try:
                    finviz_data = self._get_cached_finviz_fundamentals(ticker)
                    if finviz_data:
                        # 補充 Finviz 特有的字段
                        finviz_fields_to_add = [
                            'insider_own', 'inst_own', 'short_float', 'avg_volume',
                            'peg', 'roe', 'roa', 'profit_margin', 'operating_margin',
                            'debt_eq', 'atr', 'rsi', 'beta', 'target_price',
                            'forward_pe', 'sector', 'industry', 'company_name'
                        ]
                        for field in finviz_fields_to_add:
                            if finviz_data.get(field) is not None and stock_info.get(field) is None:
                                stock_info[field] = finviz_data[field]
                        # 特殊處理：peg -> peg_ratio
                        if finviz_data.get('peg') is not None and stock_info.get('peg_ratio') is None:
                            stock_info['peg_ratio'] = finviz_data['peg']
                        logger.info(f"  * Finviz 數據補充完成")
                except Exception as e:
                    logger.warning(f"  ! Finviz 數據補充失敗: {e}")

            # 如果沒有有效 current_price，嘗試從歷史數據獲取
            if not current_price or current_price <= 0:
                logger.info("  嘗試從歷史數據獲取當前價格...")
                try:
                    hist = self.get_historical_data(ticker, period='1d', interval='1d')
                    if hist is not None and not hist.empty:
                        current_price = float(hist['Close'].iloc[-1])
                        stock_info['current_price'] = current_price
                        current_price_source = 'historical_close_fallback'
                        stock_info['current_price_source'] = current_price_source
                        stock_info['open'] = float(hist['Open'].iloc[-1])
                        stock_info['high'] = float(hist['High'].iloc[-1])
                        stock_info['low'] = float(hist['Low'].iloc[-1])
                        stock_info['volume'] = int(hist['Volume'].iloc[-1])
                        logger.info(f"  * 從歷史數據獲取價格: ${current_price:.2f}")
                except Exception as e:
                    logger.warning(f"  從歷史數據獲取價格失敗: {e}")

            # 最後檢查：如果還是沒有價格，則無法繼續
            if not current_price or current_price <= 0:
                raise ValueError(f"{ticker} 無法獲取有效股價，請稍後重試或檢查網絡連接")

            # 2. 確定期權到期日
            logger.info("\n[步驟2/6] 確定期權到期日期...")
            if expiration is None:
                expirations = self.get_option_expirations(ticker)
                if not expirations:
                    raise ValueError(f"{ticker} 無可用期權")
                from utils.options_calendar import select_default_expiration

                expiration = select_default_expiration(expirations)
                if expiration is None:
                    raise ValueError(
                        f"{ticker} 沒有可用到期日在預設 30–90 個日曆日範圍內；"
                        "請明確指定到期日後再分析"
                    )

            expiration_context = self._get_option_expiration_context(expiration)
            if (
                not np.isfinite(expiration_context['time_to_expiration_years'])
                or expiration_context['time_to_expiration_years'] <= 0
            ):
                raise ValueError(
                    f"Option expiry {expiration!s} is not an active US options session"
                )
            expiration = expiration_context['expiration_date'].isoformat()

            logger.info(f"使用期權到期日: {expiration}")

            # 3. 期權鏈數據
            logger.info("\n[步驟3/6] 獲取期權鏈數據...")
            option_chain = self.get_option_chain(
                ticker,
                expiration,
                current_price=current_price,
                stock_info=stock_info,
                include_all_strikes=include_all_strikes,
            )
            if not option_chain:
                raise ValueError(f"無法獲取 {ticker} 期權鏈")

            # 4. ATM 期權數據與隱含波動率
            logger.info("\n[步驟4/6] 獲取ATM期權與隱含波動率...")
            atm_data = self.get_atm_option(ticker, expiration, option_chain_data=option_chain, current_price=current_price)
            if atm_data is None:
                raise ValueError(f"無法獲取 {ticker} ATM 期權資料")

            call_atm = atm_data['call_atm']
            put_atm = atm_data['put_atm']
            atm_strike = atm_data['atm_strike']
            fallback_chain_ivs = []
            for side in ('calls', 'puts'):
                side_df = option_chain.get(side)
                if side_df is None or getattr(side_df, 'empty', True):
                    continue
                for _, side_row in side_df.iterrows():
                    raw_chain_iv = self._get_option_implied_volatility(side_row)
                    if raw_chain_iv is None:
                        continue
                    chain_iv_result = IVNormalizer.normalize_iv(raw_chain_iv, source=f'{side}_chain')
                    if chain_iv_result['is_valid'] and chain_iv_result['normalized_iv'] > 0:
                        fallback_chain_ivs.append(chain_iv_result['normalized_iv'])
            chain_iv_fallback = None
            if fallback_chain_ivs:
                fallback_chain_ivs.sort()
                chain_iv_fallback = fallback_chain_ivs[len(fallback_chain_ivs) // 2]

            option_pricing_rate = self.get_option_pricing_rate(expiration)
            iv_inversion_risk_free_rate = option_pricing_rate.get('rate_decimal')
            iv_time_to_expiration = None
            try:
                expiry_context = self._get_option_expiration_context(expiration)
                if expiry_context['time_to_expiration_years'] > 0:
                    iv_time_to_expiration = expiry_context['time_to_expiration_years']
            except Exception:
                iv_time_to_expiration = None

            preferred_iv = self._resolve_preferred_option_iv(
                call_atm=call_atm,
                put_atm=put_atm,
                atm_strike=float(atm_strike),
                calls_df=option_chain.get('calls'),
                puts_df=option_chain.get('puts'),
                stock_price=float(current_price),
                risk_free_rate=iv_inversion_risk_free_rate,
                time_to_expiration=iv_time_to_expiration,
                allow_price_inversion=str(option_chain.get('data_source', '') or '').lower().startswith('ibkr'),
            )

            raw_iv = float(preferred_iv['iv']) if preferred_iv is not None else None
            iv_source_description = preferred_iv['source'] if preferred_iv is not None else None

            iv_result = (IVNormalizer.normalize_iv(raw_iv, source='atm_option') if raw_iv is not None else None)

            if iv_result and iv_result['is_valid']:
                iv = iv_result['normalized_iv']
                logger.info(f"  * ATM Call IV: {iv:.2f}% ({iv_source_description})")

                if iv_result['is_abnormal']:
                    logger.warning(f"  ! IV 異常警告: {iv_result['abnormal_reason']}")
                    put_iv_raw = self._get_option_implied_volatility(put_atm)
                    put_iv_result = (IVNormalizer.normalize_iv(put_iv_raw, source='atm_put_option') if put_iv_raw is not None else None)
                    if put_iv_result and put_iv_result['is_valid'] and not put_iv_result['is_abnormal']:
                        logger.info(f"  * 使用 Put IV 作為備選: {put_iv_result['normalized_iv']:.2f}%")
                        iv = (iv + put_iv_result['normalized_iv']) / 2
                        logger.info(f"  * 使用 Call/Put IV 平均值: {iv:.2f}%")
                    elif chain_iv_fallback is not None:
                        iv = chain_iv_fallback
                        logger.info(f"  * 使用期權鏈 IV 中位數作為備選: {iv:.2f}%")
                    elif iv <= 0:
                        iv = None
                        logger.warning("  ! IV unavailable")
            else:
                logger.error("IV unavailable: %s", iv_result.get('abnormal_reason') if iv_result else 'no verified option IV')
                if chain_iv_fallback is not None:
                    iv = chain_iv_fallback
                    logger.info(f"  * 使用期權鏈 IV 中位數作為備選: {iv:.2f}%")
                else:
                    iv = None
                    logger.warning("  ! IV unavailable")

            # 5. 基本面數據
            logger.info("\n[步驟5/6] 獲取基本面數據...")
            eps = self.get_eps(ticker)
            dividends = self.get_dividends(ticker)

            # 5.1 歷史數據 (用於 Module 18 HV計算 + IV Rank/Percentile + 8季財報跳空，R2-C03)
            logger.info("\n[步驟5.1/6] 獲取歷史數據 (用於HV計算、IV Rank 與 8 季歷史財報跳空)...")
            # 使用 2y (2年 ~504 交易日) 以完整覆蓋 8 個季度財報與 252 日 IV Rank
            historical_data = self.get_historical_data(ticker, period='2y', interval='1d')
            if historical_data is not None and not historical_data.empty:
                logger.info(f"  * 獲取了 {len(historical_data)} 條歷史記錄")
                if len(historical_data) >= 252:
                    logger.info(f"  * 數據足夠計算 IV Rank/Percentile (252天基準)")
                else:
                    logger.warning(f"  ! 數據不足252天，IV Rank/Percentile 可能不準確")
            else:
                logger.warning("  ! 無法獲取歷史數據，HV 和 IV Rank 計算將跳過")

            # 6. 宏觀數據 (ADD-02: reuse already-fetched option_pricing_rate without double Treasury CMT fetch)
            logger.info("\n[步驟6/7] 獲取宏觀數據...")
            risk_free_rate = self.get_risk_free_rate()
            if risk_free_rate is None and isinstance(option_pricing_rate, dict):
                if option_pricing_rate.get('pricing_eligible') and option_pricing_rate.get('rate_percent') is not None:
                    risk_free_rate = float(option_pricing_rate['rate_percent'])
                    logger.info(
                        "* 無風險利率已改用公開期限配對國債代理值: %.4f%% (%s)",
                        risk_free_rate,
                        option_pricing_rate.get('source') or 'Treasury_CMT',
                    )
                    self._record_fallback('risk_free_rate', str(option_pricing_rate.get('source') or 'Treasury_CMT'))
            vix = self.get_vix()

            # 7. 業績和派息數據
            logger.info("\n[步驟7/7] 獲取業績和派息日期...")
            earnings_calendar = self.get_earnings_calendar(ticker)
            historical_earnings_dates = self.get_historical_earnings_dates(ticker, limit=8)
            dividend_calendar = self.get_dividend_calendar(ticker)

            # 計算天數至到期
            exp_date = pd.to_datetime(expiration).to_pydatetime()
            # Expiry eligibility and DTE are exchange-calendar concepts. Use
            # the US options market date even when this process runs in Asia.
            today_dt = datetime.now(EASTERN)
            calendar_days_to_exp = max(0, (exp_date.date() - today_dt.date()).days)
            if self.trading_days_calc:
                days_to_exp = self.trading_days_calc.calculate_trading_days(
                    today_dt,
                    exp_date
                )
            else:
                days_to_exp = calendar_days_to_exp

            option_chain_source = option_chain.get('data_source') if isinstance(option_chain, dict) else None
            option_chain_session_type = option_chain.get('session_type') if isinstance(option_chain, dict) else None

            # 組合完整數據包
            history_attrs = getattr(historical_data, 'attrs', {}) if historical_data is not None else {}
            historical_data_lineage = (
                dict(history_attrs.get('historical_data_lineage') or {})
                if isinstance(history_attrs, dict) else {}
            )
            if historical_data is not None and hasattr(historical_data, 'index'):
                historical_data_lineage.setdefault('ticker', str(ticker or '').upper())
                historical_data_lineage.setdefault('source', history_attrs.get('data_source', 'unknown'))
                historical_data_lineage.setdefault('requested_period', '2y')
                historical_data_lineage.setdefault('requested_interval', '1d')
                historical_data_lineage.setdefault('bar_interval', historical_data_lineage.get('requested_interval', 'unknown'))
                historical_data_lineage.setdefault('returned_rows', int(len(historical_data)))
                historical_data_lineage.setdefault(
                    'first_bar_timestamp', historical_data.index[0].isoformat() if len(historical_data.index) else None
                )
                historical_data_lineage.setdefault(
                    'last_bar_timestamp', historical_data.index[-1].isoformat() if len(historical_data.index) else None
                )
                index_tz = getattr(historical_data.index, 'tz', None)
                historical_data_lineage.setdefault('timestamp_timezone', str(index_tz) if index_tz is not None else 'naive')

            complete_data = {
                'ticker': ticker,
                'timestamp': datetime.now(EASTERN),
                'analysis_date': today_dt.strftime('%Y-%m-%d'),
                'stock_info': self._clone_runtime_payload(stock_info),
                'ibkr_stock_snapshot': self._clone_runtime_payload(
                    stock_info.get('ibkr_stock_snapshot')
                ) if isinstance(stock_info.get('ibkr_stock_snapshot'), dict) else None,

                # 股票數據（使用 .get() 確保有默認值）
                'current_price': current_price,
                'current_price_source': current_price_source,
                'current_price_freshness': stock_info.get('freshness'),
                'current_price_freshness_reason': stock_info.get('freshness_reason'),
                'current_price_source_timestamp': stock_info.get('source_timestamp'),
                'current_price_observed_at': stock_info.get('observed_at'),
                'current_price_realtime_eligible': stock_info.get('realtime_eligible'),
                'quote_usable_for_execution': stock_info.get('quote_usable_for_execution'),
                'stock_open': stock_info.get('open'),
                'stock_high': stock_info.get('high'),
                'stock_low': stock_info.get('low'),
                'volume': stock_info.get('volume'),
                'market_cap': stock_info.get('market_cap'),
                'pe_ratio': stock_info.get('pe_ratio'),
                'eps': eps,
                'company_name': stock_info.get('company_name', ticker),
                'sector': stock_info.get('sector', 'Unknown'),
                'industry': stock_info.get('industry', 'Unknown'),

                # 派息數據
                'annual_dividend': dividends.get('annual_dividend') if dividends else None,
                'dividend_rate': stock_info.get('dividend_rate'),
                'dividend_rate_unit': stock_info.get('dividend_rate_unit'),
                'dividend_yield': stock_info.get('dividend_yield'),

                # ✅ Finviz 額外數據（所有權結構）
                'insider_own': stock_info.get('insider_own'),
                'inst_own': stock_info.get('inst_own'),
                'short_float': stock_info.get('short_float'),
                'avg_volume': stock_info.get('avg_volume'),

                # ✅ Finviz 額外數據（基本面指標）
                'forward_pe': stock_info.get('forward_pe'),
                'peg_ratio': stock_info.get('peg_ratio'),
                'roe': stock_info.get('roe'),
                'roa': stock_info.get('roa'),
                'profit_margin': stock_info.get('profit_margin'),
                'operating_margin': stock_info.get('operating_margin'),
                'debt_eq': stock_info.get('debt_eq'),

                # ✅ Finviz 額外數據（技術指標）
                # 注意：ATR 用於 Module 14 崗位8（《期權制勝》第十四課）
                # RSI 和 Beta 保留供未來使用，但不屬於原書的12監察崗位
                'atr': stock_info.get('atr'),
                'rsi': stock_info.get('rsi'),
                'beta': stock_info.get('beta'),
                'target_price': stock_info.get('target_price'),

                # 期權數據
                'expiration_date': expiration,
                'days_to_expiration': days_to_exp,
                'trading_days_to_expiration': days_to_exp,
                'calendar_days_to_expiration': calendar_days_to_exp,
                'day_count_basis': 'trading_days' if self.trading_days_calc else 'calendar_days',
                'implied_volatility': iv,
                'option_chain': option_chain,
                'option_chain_source': option_chain_source,
                'option_chain_session_type': option_chain_session_type,
                'atm_option': {
                    'strike': float(atm_strike),
                    'call': call_atm.to_dict(),
                    'put': put_atm.to_dict()
                },

                # 宏觀數據
                'risk_free_rate': risk_free_rate,
                'option_pricing_rate': option_pricing_rate,
                'vix': vix,

                # 業績和派息數據
                'next_earnings_date': earnings_calendar.get('next_earnings_date', '') if earnings_calendar else '',
                'earnings_call_time': earnings_calendar.get('earnings_call_time', '') if earnings_calendar else '',
                'earnings_session': self._normalize_earnings_session(
                    earnings_calendar.get('earnings_call_time', '') if earnings_calendar else ''
                ),
                'historical_earnings_dates': historical_earnings_dates,
                'eps_estimate': earnings_calendar.get('eps_estimate') if earnings_calendar else None,
                'ex_dividend_date': dividend_calendar.get('ex_dividend_date', '') if dividend_calendar else '',
                'dividend_payment_date': dividend_calendar.get('payment_date', '') if dividend_calendar else '',
                'dividend_frequency': dividend_calendar.get('frequency', '') if dividend_calendar else '',
            'dividend_event_status': dividend_calendar.get('event_status', 'unavailable') if dividend_calendar else 'unavailable',
            'dividend_event_source': dividend_calendar.get('data_source') if dividend_calendar else None,
            'dividend_event_amount': dividend_calendar.get('dividend_amount') if dividend_calendar else None,
            'annual_dividend_rate': dividend_calendar.get('annual_dividend_rate') if dividend_calendar else None,
            'dividend_event_issuer_confirmed': bool(dividend_calendar.get('issuer_confirmed')) if dividend_calendar else False,

                # 歷史數據
                'historical_data': historical_data,
                'historical_data_lineage': historical_data_lineage,
            }

            # ✅ Task 6: 記錄 Finviz 數據獲取狀態（增強版）
            finviz_fields = ['insider_own', 'inst_own', 'short_float', 'avg_volume',
                           'peg_ratio', 'roe', 'profit_margin', 'debt_eq', 'atr', 'rsi', 'beta']
            available_finviz_fields = [f for f in finviz_fields if complete_data.get(f) is not None]
            missing_finviz_fields = [f for f in finviz_fields if complete_data.get(f) is None]

            # 詳細記錄每個字段的狀態
            logger.info(f"\n{'='*70}")
            logger.info(f"Finviz 數據完整性檢查:")
            logger.info(f"{'='*70}")

            if available_finviz_fields:
                logger.info(f"* 可用字段 ({len(available_finviz_fields)}/{len(finviz_fields)}):")
                for field in available_finviz_fields:
                    value = complete_data.get(field)
                    logger.info(f"  * {field}: {value}")

            if missing_finviz_fields:
                logger.warning(f"! 缺失字段 ({len(missing_finviz_fields)}/{len(finviz_fields)}):")
                for field in missing_finviz_fields:
                    logger.warning(f"  x {field}: 數據不可用")
                # 只記錄一次 Finviz 數據不完整的故障，而不是每個字段都記錄
                # 這樣可以避免故障計數膨脹
                if len(missing_finviz_fields) == len(finviz_fields):
                    # 所有字段都缺失，說明 Finviz 連接可能失敗
                    self._record_api_failure('Finviz', f"連接失敗: 所有 {len(finviz_fields)} 個字段都無法獲取")
                elif len(missing_finviz_fields) > len(finviz_fields) * 0.5:
                    # 超過一半字段缺失，記錄一次警告
                    self._record_api_failure('Finviz', f"數據不完整: {len(missing_finviz_fields)}/{len(finviz_fields)} 字段缺失")

            # 記錄降級使用情況
            if missing_finviz_fields:
                self._record_fallback('finviz_data', f'Partial data ({len(available_finviz_fields)}/{len(finviz_fields)} fields)')

            logger.info(f"{'='*70}")

            logger.info("\n" + "=" * 70)
            logger.info(f"* 成功獲取 {ticker} 的完整分析數據")
            logger.info("=" * 70)

            # Preserve per-run provider/cache provenance for downstream audits.
            complete_data['fetch_ledger'] = self.get_runtime_fetch_ledger()
            return complete_data

        except Exception as e:
            logger.error(f"\nx 獲取完整分析數據失敗: {e}")
            return None


    # ==================== 技術指標 (Alpha Vantage 整合) ====================

    def get_technical_indicators(self, ticker: str, indicators: list = None) -> Dict[str, Any]:
        """
        獲取技術指標（支持多數據源降級）

        降級順序: Finviz → Alpha Vantage → 自主計算

        參數:
            ticker: 股票代碼
            indicators: 指標列表 ['atr', 'rsi', 'sma', 'ema']，默認 ['atr', 'rsi']

        返回:
            dict: 包含請求的技術指標
        """
        if indicators is None:
            indicators = ['atr', 'rsi']

        logger.info(f"開始獲取 {ticker} 技術指標: {indicators}")

        results = {
            'ticker': ticker,
            'timestamp': datetime.now().isoformat()
        }

        for indicator in indicators:
            indicator_lower = indicator.lower()

            # 方案1: 嘗試從 Finviz 獲取（如果已有數據）
            if self._finviz_enabled() and self.finviz_scraper:
                try:
                    finviz_data = self._get_cached_finviz_fundamentals(ticker)
                    if finviz_data:
                        if indicator_lower == 'atr' and finviz_data.get('atr'):
                            results['atr'] = finviz_data['atr']
                            results['atr_source'] = 'Finviz'
                            self._record_fallback(f'technical_{indicator_lower}', 'Finviz')
                            logger.info(f"  * ATR (Finviz): ${results['atr']:.2f}")
                            continue
                        elif indicator_lower == 'rsi' and finviz_data.get('rsi'):
                            results['rsi'] = finviz_data['rsi']
                            results['rsi_source'] = 'Finviz'
                            self._record_fallback(f'technical_{indicator_lower}', 'Finviz')
                            logger.info(f"  * RSI (Finviz): {results['rsi']:.2f}")
                            continue
                        elif indicator_lower == 'beta' and finviz_data.get('beta'):
                            results['beta'] = finviz_data['beta']
                            results['beta_source'] = 'Finviz'
                            self._record_fallback(f'technical_{indicator_lower}', 'Finviz')
                            logger.info(f"  * Beta (Finviz): {results['beta']:.2f}")
                            continue
                except Exception as e:
                    logger.debug(f"  Finviz 獲取 {indicator} 失敗: {e}")

            # 方案2: 降級到 Alpha Vantage
            if hasattr(self, 'alpha_vantage_client') and self.alpha_vantage_client:
                try:
                    if indicator_lower == 'atr':
                        atr_data = self.alpha_vantage_client.get_atr(ticker)
                        if atr_data:
                            results['atr'] = atr_data['atr']
                            results['atr_source'] = 'Alpha Vantage'
                            self._record_fallback(f'technical_{indicator_lower}', 'Alpha Vantage')
                            logger.info(f"  * ATR (Alpha Vantage): ${results['atr']:.2f}")
                            continue

                    elif indicator_lower == 'rsi':
                        rsi_data = self.alpha_vantage_client.get_rsi(ticker)
                        if rsi_data:
                            results['rsi'] = rsi_data['rsi']
                            results['rsi_signal'] = rsi_data.get('signal_cn', '')
                            results['rsi_source'] = 'Alpha Vantage'
                            self._record_fallback(f'technical_{indicator_lower}', 'Alpha Vantage')
                            logger.info(f"  * RSI (Alpha Vantage): {results['rsi']:.2f}")
                            continue

                    elif indicator_lower == 'sma':
                        sma_data = self.alpha_vantage_client.get_sma(ticker)
                        if sma_data:
                            results['sma'] = sma_data['sma']
                            results['sma_source'] = 'Alpha Vantage'
                            self._record_fallback(f'technical_{indicator_lower}', 'Alpha Vantage')
                            logger.info(f"  * SMA (Alpha Vantage): ${results['sma']:.2f}")
                            continue

                    elif indicator_lower == 'ema':
                        ema_data = self.alpha_vantage_client.get_ema(ticker)
                        if ema_data:
                            results['ema'] = ema_data['ema']
                            results['ema_source'] = 'Alpha Vantage'
                            self._record_fallback(f'technical_{indicator_lower}', 'Alpha Vantage')
                            logger.info(f"  * EMA (Alpha Vantage): ${results['ema']:.2f}")
                            continue

                except Exception as e:
                    logger.warning(f"  Alpha Vantage 獲取 {indicator} 失敗: {e}")
                    self._record_api_failure('Alpha Vantage', f"get_{indicator}: {e}")

            # 方案3: 自主計算（僅適用於 ATR）
            if indicator_lower == 'atr':
                try:
                    logger.info(f"  嘗試自主計算 ATR...")
                    hist = self.get_historical_data(ticker, period='1mo', interval='1d')
                    if hist is not None and len(hist) >= 14:
                        # 計算 ATR
                        high = hist['High']
                        low = hist['Low']
                        close = hist['Close']

                        tr1 = high - low
                        tr2 = abs(high - close.shift(1))
                        tr3 = abs(low - close.shift(1))

                        tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
                        atr = tr.rolling(window=14).mean().iloc[-1]

                        results['atr'] = atr
                        results['atr_source'] = 'Self-Calculated'
                        self._record_fallback(f'technical_{indicator_lower}', 'Self-Calculated')
                        logger.info(f"  * ATR (自主計算): ${atr:.2f}")
                        continue
                except Exception as e:
                    logger.warning(f"  自主計算 ATR 失敗: {e}")

            # 如果所有方案都失敗
            logger.warning(f"  ! 無法獲取 {indicator}")
            results[indicator_lower] = None

        logger.info(f"* 技術指標獲取完成")
        return results

    def get_atr(self, ticker: str) -> Optional[float]:
        """
        獲取 ATR (Average True Range)

        降級順序: Finviz → Alpha Vantage → 自主計算

        參數:
            ticker: 股票代碼

        返回:
            float: ATR 值，失敗返回 None
        """
        result = self.get_technical_indicators(ticker, ['atr'])
        return result.get('atr')

    def get_rsi(self, ticker: str) -> Optional[Dict[str, Any]]:
        """
        獲取 RSI (Relative Strength Index)

        降級順序: Finviz → Alpha Vantage

        參數:
            ticker: 股票代碼

        返回:
            dict: {'rsi': float, 'signal': str}，失敗返回 None
        """
        result = self.get_technical_indicators(ticker, ['rsi'])
        if result.get('rsi') is not None:
            return {
                'rsi': result['rsi'],
                'signal': result.get('rsi_signal', ''),
                'source': result.get('rsi_source', '')
            }
        return None

    # ==================== Finnhub K線數據 (Module 24 技術方向分析) ====================

    def get_finnhub_candles(self, ticker: str, resolution: str = 'D',
                           days: int = 200) -> Optional[pd.DataFrame]:
        """
        從 Finnhub 獲取 K 線數據

        參數:
            ticker: 股票代碼
            resolution: 時間框架 ('1', '5', '15', '30', '60', 'D', 'W', 'M')
            days: 回看天數

        返回:
            pd.DataFrame: 包含 Open, High, Low, Close, Volume 的 DataFrame

        Requirements: 1.1, 2.1
        """
        try:
            logger.info(f"從 Finnhub 獲取 {ticker} K線數據 (resolution={resolution}, days={days})...")

            if not self.finnhub_client:
                logger.warning("Finnhub 客戶端未初始化")
                return None

            forbidden = getattr(self, '_finnhub_forbidden_endpoints', None)
            if forbidden is not None and 'stock_candles' in forbidden:
                logger.info("  跳過 Finnhub K線（本次執行已確認方案無權限 HTTP 403）")
                return None

            # 計算時間範圍
            to_time = int(datetime.now().timestamp())
            from_time = int((datetime.now() - timedelta(days=days)).timestamp())

            # 調用 Finnhub API
            candles = self.finnhub_client.stock_candles(
                ticker.upper(),
                resolution,
                from_time,
                to_time
            )

            if candles and candles.get('s') == 'ok':
                df = pd.DataFrame({
                    'Open': candles['o'],
                    'High': candles['h'],
                    'Low': candles['l'],
                    'Close': candles['c'],
                    'Volume': candles['v'],
                    'Timestamp': candles['t']
                })

                # 轉換時間戳為日期索引
                df['Date'] = pd.to_datetime(df['Timestamp'], unit='s')
                df.set_index('Date', inplace=True)
                df.drop('Timestamp', axis=1, inplace=True)

                logger.info(f"  * 成功獲取 {len(df)} 根 K 線")
                self._record_fallback(f'candles_{resolution}', 'Finnhub')
                return df
            else:
                logger.warning(f"  ! Finnhub 返回無效數據: {candles.get('s', 'unknown')}")
                return None

        except Exception as e:
            err_text = str(e)
            if '403' in err_text or "don't have access" in err_text.lower():
                if getattr(self, '_finnhub_forbidden_endpoints', None) is None:
                    self._finnhub_forbidden_endpoints = set()
                self._finnhub_forbidden_endpoints.add('stock_candles')
            logger.warning(f"  ! Finnhub K線獲取失敗: {e}")
            self._record_api_failure('Finnhub', f"stock_candles: {e}")
            return None

    def get_daily_candles(self, ticker: str, days: int = 200) -> Optional[pd.DataFrame]:
        key = f"candles:daily:{str(ticker or '').upper()}:{int(days)}"
        cached = self._get_runtime_cache_entry('_runtime_candles_cache', key)
        if cached is not None:
            return cached
        requested_at = datetime.now(timezone.utc)
        result = self._get_daily_candles_uncached(ticker, days)
        if isinstance(result, pd.DataFrame):
            result = result.copy(deep=True)
            result.attrs.setdefault('requested_at', requested_at.isoformat())
            result.attrs.setdefault('observed_at', datetime.now(timezone.utc).isoformat())
        return self._cache_and_return_runtime_payload('_runtime_candles_cache', key, result)

    def _get_daily_candles_uncached(self, ticker: str, days: int = 200) -> Optional[pd.DataFrame]:
        """
        獲取日線 K 線數據（支持降級）

        降級順序: IBKR → Finnhub → 其他歷史行情來源

        Requirements: 1.1, 1.4
        """
        # 方案1: Finnhub
        # Use the same IBKR session as the option chain for daily RTH bars.
        # Calling get_historical_data() here would preserve its legacy
        # Finnhub-first order and could mix provider timestamps in the
        # realized-volatility input.
        ibkr_client = getattr(self, 'ibkr_client', None)
        if (
            bool(getattr(self, 'use_ibkr', False))
            and ibkr_client is not None
            and callable(getattr(ibkr_client, 'is_connected', None))
            and ibkr_client.is_connected()
        ):
            try:
                logger.info("Using IBKR RTH daily bars as the primary volatility source")
                hist = ibkr_client.get_historical_data(
                    ticker, period=f'{int(days)}d', interval='1d'
                )
                hist = self._normalize_historical_ohlcv(hist, ticker=ticker)
                if hist is not None and len(hist) >= 50:
                    hist.attrs['data_source'] = 'IBKR'
                    hist.attrs['source_priority'] = 'ibkr_rth_primary'
                    hist.attrs['rth_requested'] = True
                    self._record_fallback('candles_D', 'IBKR')
                    return hist
                self._record_fallback_failure(
                    'candles_D', 'IBKR', 'insufficient_or_invalid_rth_bars'
                )
            except Exception as exc:
                logger.warning("IBKR daily candles failed; falling back: %s", exc)
                self._record_api_failure('IBKR', f'get_daily_candles: {exc}')
                self._record_fallback_failure('candles_D', 'IBKR', str(exc))

        # Finnhub remains a secondary source when IBKR is unavailable.
        df = self.get_finnhub_candles(ticker, 'D', days)
        if df is not None and len(df) >= 50:
            try:
                df.attrs['data_source'] = 'Finnhub'
                df.attrs['source_priority'] = 'finnhub_secondary'
            except Exception:
                pass
            return df

        logger.info("使用備用來源取得日線資料")
        try:
            hist = self._get_historical_data_fallbacks(
                ticker, period=f'{int(days)}d', interval='1d', minimum_bars=50,
            )
            if hist is not None:
                self._record_fallback('candles_D', hist.attrs['data_source'])
                return hist
        except Exception as e:
            logger.warning("備用日線來源失敗: %s", e)

        return None

    def get_intraday_candles(self, ticker: str, resolution: str = '15',
                            days: int = 5) -> Optional[pd.DataFrame]:
        key = f"candles:intraday:{str(ticker or '').upper()}:{resolution}:{int(days)}"
        cached = self._get_runtime_cache_entry('_runtime_candles_cache', key)
        if cached is not None:
            return cached
        result = self._get_intraday_candles_uncached(ticker, resolution, days)
        return self._cache_and_return_runtime_payload('_runtime_candles_cache', key, result)

    def get_intraday_bars_cached(self, ticker: str, bar_size: str = '1 min',
                                 duration: str = '1 D'):
        """Cache IBKR intraday bars within the current analysis run."""
        key = f"ibkr_bars:{str(ticker or '').upper()}:{bar_size}:{duration}"
        cached = self._get_runtime_cache_entry('_runtime_candles_cache', key)
        if cached is not None:
            return cached
        if not self.ibkr_client or not self.ibkr_client.is_connected():
            return None
        result = self.ibkr_client.get_intraday_bars(
            ticker, bar_size=bar_size, duration=duration
        )
        return self._cache_and_return_runtime_payload('_runtime_candles_cache', key, result)

    def _get_intraday_candles_uncached(self, ticker: str, resolution: str = '15',
                                       days: int = 5) -> Optional[pd.DataFrame]:
        """
        獲取日內 K 線數據（支持降級）

        降級順序: Finnhub → Yahoo Finance

        參數:
            ticker: 股票代碼
            resolution: 時間框架 ('1', '5', '15', '30', '60')
            days: 回看天數

        Requirements: 2.1, 2.4
        """
        # 方案1: Finnhub
        df = self.get_finnhub_candles(ticker, resolution, days)
        if df is not None and len(df) >= 20:
            return df

        # 方案2: 降級到 Yahoo Finance
        logger.info(f"  降級到 Yahoo Finance 獲取 {resolution} 分鐘數據...")
        try:
            # Yahoo Finance 的 interval 格式
            yf_interval = f'{resolution}m'
            history_len_before = len(
                getattr(self, '_attempt_paths', {}).get('historical_data', {}).get('history', [])
            )
            hist = self.get_historical_data(ticker, period=f'{days}d', interval=yf_interval)
            if hist is not None and len(hist) >= 20:
                actual_source = self._get_latest_attempt_success_source(
                    'historical_data',
                    previous_history_len=history_len_before,
                ) or 'historical_data'
                self._record_fallback(f'candles_{resolution}', actual_source)
                return hist
        except Exception as e:
            logger.warning(f"  ! Yahoo Finance {resolution}分鐘數據獲取失敗: {e}")

        return None

    def _get_latest_attempt_success_source(
        self,
        data_type: str,
        previous_history_len: int | None = None,
    ) -> Optional[str]:
        """Return the latest successful source recorded for a data type."""
        attempt_paths = getattr(self, '_attempt_paths', {})
        history = attempt_paths.get(data_type, {}).get('history', [])
        if not history:
            return None
        if previous_history_len is not None and len(history) <= previous_history_len:
            return None

        latest_attempt = history[-1]
        for attempt in reversed(latest_attempt):
            if attempt.get('success'):
                return attempt.get('source')
        return None

    def get_finnhub_aggregate_indicator(self, ticker: str,
                                        resolution: str = 'D') -> Optional[Dict]:
        """
        從 Finnhub 獲取綜合技術分析信號

        返回:
            {
                'signal': 'buy' | 'sell' | 'neutral',
                'buy_count': int,
                'sell_count': int,
                'neutral_count': int,
                'adx': float,
                'trending': bool
            }

        Requirements: 1.1
        """
        try:
            logger.info(f"從 Finnhub 獲取 {ticker} 綜合技術分析...")

            if not self.finnhub_client:
                logger.warning("Finnhub 客戶端未初始化")
                return None

            result = self.finnhub_client.aggregate_indicator(ticker.upper(), resolution)

            if result:
                tech_analysis = result.get('technicalAnalysis', {})
                trend = result.get('trend', {})

                output = {
                    'signal': tech_analysis.get('signal', 'neutral'),
                    'buy_count': tech_analysis.get('count', {}).get('buy', 0),
                    'sell_count': tech_analysis.get('count', {}).get('sell', 0),
                    'neutral_count': tech_analysis.get('count', {}).get('neutral', 0),
                    'adx': trend.get('adx'),
                    'trending': trend.get('trending', False)
                }

                logger.info(f"  * 綜合信號: {output['signal']} (買:{output['buy_count']}, 賣:{output['sell_count']})")
                return output

            return None

        except Exception as e:
            logger.warning(f"  ! Finnhub 綜合指標獲取失敗: {e}")
            return None


    def _record_fallback(
        self,
        data_type: str,
        source: str,
        success: bool = True,
        error_reason: str = None
    ):
        """
        Record successful fallback usage.

        Args:
            data_type: Type of data (e.g., 'stock_info')
            source: Data source name
        """
        source = self._normalize_provider_label(source)
        if success and data_type == 'risk_free_rate':
            self._last_risk_free_rate_source = source
        if success and data_type == 'discrete_dividends':
            self._last_discrete_dividends_source = source

        if data_type not in self.fallback_used:
            self.fallback_used[data_type] = []

        if not hasattr(self, '_attempt_paths'):
            self._attempt_paths = {}

        if data_type not in self._attempt_paths:
            self._attempt_paths[data_type] = {
                'current_attempt': [],
                'history': []
            }

        attempt_record = {
            'source': source,
            'success': success,
            'timestamp': datetime.now().isoformat()
        }
        if not success and error_reason:
            attempt_record['error_reason'] = self._sanitize_log_message(error_reason)

        self._attempt_paths[data_type]['current_attempt'].append(attempt_record)

        if success:
            if source not in self.fallback_used[data_type]:
                self.fallback_used[data_type].append(source)
            self._log_attempt_path(data_type)
            self._attempt_paths[data_type]['history'].append(
                self._attempt_paths[data_type]['current_attempt'].copy()
            )
            self._attempt_paths[data_type]['current_attempt'] = []
            if len(self._attempt_paths[data_type]['history']) > 50:
                self._attempt_paths[data_type]['history'] = self._attempt_paths[data_type]['history'][-50:]

    def _record_fallback_failure(self, data_type: str, source: str, reason: str):
        """
        Record fallback attempt failure.

        Args:
            data_type: Type of data
            source: Data source name
            reason: Failure reason
        """
        self._record_fallback(data_type, source, success=False, error_reason=reason)

# 使用示例
if __name__ == "__main__":
    logger.info("啟動DataFetcher測試...")

    fetcher = DataFetcher()

    # 獲取AAPL的完整分析數據
    data = fetcher.get_complete_analysis_data('AAPL')

    if data:
        print("\n" + "=" * 70)
        print("完整分析數據獲取成功！")
        print("=" * 70)
        print(f"股票代碼: {data['ticker']}")
        print(f"公司名稱: {data['company_name']}")
        print(f"當前股價: ${data['current_price']:.2f}")
        print(f"隱含波動率: {data['implied_volatility']:.2f}%")
        print(f"無風險利率: {data['risk_free_rate']:.2f}%")
        print(f"VIX: {data['vix']:.2f}")
        print(f"EPS: ${data['eps']:.2f}")
        print(f"派息: ${data['annual_dividend']:.2f}")
        print(f"期權到期日: {data['expiration_date']}")
        print(f"距離到期: {data['days_to_expiration']} 天")
        print("=" * 70)
