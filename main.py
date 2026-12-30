# main.py
"""
主程序入口 - 期權分析系統第1階段
"""

import os
# Prevent Fortran runtime error (MKL library conflict)
os.environ['KMP_DUPLICATE_LIB_OK'] = 'TRUE'

import copy
import logging
import argparse
import math
from datetime import datetime, timedelta
import sys
import os

# Windows encoding fix to prevent UnicodeEncodeError on emojis
if hasattr(sys.stdout, 'reconfigure'):
    try:
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass

# 獲取項目根目錄
current_dir = os.path.dirname(os.path.abspath(__file__))
root_dir = current_dir  # main.py 在根目錄

# 確保 logs 目錄存在
logs_dir = os.path.join(root_dir, 'logs')
os.makedirs(logs_dir, exist_ok=True)

# 配置日誌（使用 UTF-8 編碼）
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(os.path.join(logs_dir, f"main_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"), encoding='utf-8'),
        logging.StreamHandler(sys.stdout)
    ]
)
logging.getLogger('numexpr').setLevel(logging.WARNING)
logging.getLogger('numexpr.utils').setLevel(logging.WARNING)

# Windows 終端 UTF-8 支持
if sys.platform == 'win32':
    try:
        # 設置 Windows 控制台為 UTF-8 模式
        import ctypes
        kernel32 = ctypes.windll.kernel32
        kernel32.SetConsoleOutputCP(65001)  # UTF-8 code page
    except:
        pass

logger = logging.getLogger(__name__)

# 導入模塊
from config.settings import settings
from data_layer.data_fetcher import DataFetcher
from data_layer.data_validator import DataValidator
from data_layer.ibkr_client import normalize_ibkr_expiration, resolve_ibkr_connection_target
from calculation_layer.module1_support_resistance import SupportResistanceCalculator
from calculation_layer.module2_fair_value import FairValueCalculator
from calculation_layer.module3_arbitrage_spread import ArbitrageSpreadCalculator
from calculation_layer.module4_pe_valuation import PEValuationCalculator
from calculation_layer.module5_rate_pe_relation import RatePERelationCalculator
from calculation_layer.module6_hedge_quantity import HedgeQuantityCalculator
from calculation_layer.module7_long_call import LongCallCalculator
from calculation_layer.module8_long_put import LongPutCalculator
from calculation_layer.module9_short_call import ShortCallCalculator
from calculation_layer.module10_short_put import ShortPutCalculator
from calculation_layer.module11_synthetic_stock import SyntheticStockCalculator
from calculation_layer.module12_annual_yield import AnnualYieldCalculator
from calculation_layer.module13_position_analysis import PositionAnalysisCalculator
from calculation_layer.module14_monitoring_posts import MonitoringPostsCalculator
# 新增模塊 (Module 15-19)
from calculation_layer.module15_black_scholes import BlackScholesCalculator
from calculation_layer.module16_greeks import GreeksCalculator
from calculation_layer.module17_implied_volatility import ImpliedVolatilityCalculator
# 新增模塊 (Module 21 - 動量過濾器)
from calculation_layer.module21_momentum_filter import MomentumFilter
from calculation_layer.module18_historical_volatility import HistoricalVolatilityCalculator
from calculation_layer.module19_put_call_parity import PutCallParityValidator
# Module 20: 基本面健康檢查
from calculation_layer.module20_fundamental_health import FundamentalHealthCalculator
# Module 22: 最佳行使價分析
from calculation_layer.module22_optimal_strike import OptimalStrikeCalculator
# Module 23: 動態IV閾值
from calculation_layer.module23_dynamic_iv_threshold import DynamicIVThresholdCalculator
# Module 24: 技術方向分析
from calculation_layer.module24_technical_direction import TechnicalDirectionAnalyzer
# Module 25: 波動率微笑分析
from calculation_layer.module25_volatility_smile import VolatilitySmileAnalyzer
from calculation_layer.module41_volatility_surface import VolatilitySurface
# Module 26: Long 期權成本效益分析
from calculation_layer.module26_long_option_analysis import LongOptionAnalyzer
# Module 27: 多到期日比較
from calculation_layer.module27_multi_expiry_comparison import MultiExpiryAnalyzer
# Module 28: 資金倉位計算器
from calculation_layer.module28_position_calculator import PositionCalculator
from utils.option_contract_terms import resolve_contract_multiplier
# Module 30: 異動期權分析
from calculation_layer.module30_unusual_activity import UnusualActivityAnalyzer
# Module 31: 高級市場指標
from calculation_layer.module31_advanced_metrics import AdvancedMetricsAnalyzer
# Module 32: 高級組合策略
from calculation_layer.module32_complex_strategies import ComplexStrategyAnalyzer
from calculation_layer.module42_volatility_forecast import VolatilityForecastEnsemble
from calculation_layer.module47_event_vol_crush import EventVolCrushAnalyzer
from calculation_layer.volatility_units import (
    MAX_DECIMAL_VOL,
    decimal_field_to_percent,
    decimal_vol,
    percent_field_to_decimal,
)
from calculation_layer.book_rule_metadata import analysis_rule_context as book_rule_analysis_context
from calculation_layer.module66_probability_calibration import ProbabilityCalibrator
from calculation_layer.pipeline_option_diagnostics import OptionPipelineDiagnostics
from calculation_layer.ibkr_quote_quality import assess_ibkr_quote
# 新增: 策略推薦
from calculation_layer.strategy_recommendation import StrategyRecommender
# Workflow configuration (BR-01 fix: unified progress total)
from calculation_layer.workflow_config import TOTAL_ANALYSIS_STEPS
# Phase 8: 日內交易模組
from calculation_layer.module_vwap_intraday import VWAPIntradayAnalyzer
from calculation_layer.module_orb import ORBAnalyzer
from calculation_layer.module_0dte_filter import ZeroDTEFilter
from output_layer.report_generator import ReportGenerator
from output_layer.output_manager import OutputPathManager
from output_layer.history_manager import HistoryManager
from output_layer.delta_analyzer import DeltaAnalyzer
from output_layer.strategy_scenario_generator import StrategyScenarioGenerator
from output_layer.strike_surface_analyzer import StrikeSurfaceAnalyzer
from output_layer.option_snapshot_store import OptionSnapshotStore


class OptionsAnalysisSystem:
    """
    完整期權分析系統 (第1階段)
    
    流程:
    1. 獲取數據 (數據層)
    2. 驗證數據 (驗證層)
    3. 運行計算模塊 (計算層)
    4. 生成報告 (輸出層)
    """
    
    def __init__(
        self,
        use_ibkr: bool = None,
        ibkr_client=None,
        initialize_optional_clients: bool = True,
    ):
        """
        初始化系統
        
        參數:
            use_ibkr: 是否使用 IBKR（None 時從 settings 讀取）
            ibkr_client: 現有的 IBKRClient 實例 (用於共享連接)
            initialize_optional_clients: 是否初始化外部 API 客戶端（--manual 模式可設 False）
        """
        logger.info("=" * 70)
        logger.info("期權分析系統啟動")
        logger.info(f"系統版本: {settings.VERSION}")
        logger.info(f"當前時間: {datetime.now()}")
        logger.info("=" * 70)
        
        self.fetcher = DataFetcher(
            use_ibkr=use_ibkr,
            ibkr_client=ibkr_client,
            initialize_optional_clients=initialize_optional_clients,
        )
        self.validator = DataValidator()
        
        # 初始化輸出管理器
        self.output_manager = OutputPathManager(settings.OUTPUT_DIR)
        
        # 初始化報告生成器
        self.report_generator = ReportGenerator(settings.OUTPUT_DIR, self.output_manager)
        
        # 初始化歷史管理器和差異分析器
        self.history_manager = HistoryManager(self.output_manager)
        self.option_snapshot_store = OptionSnapshotStore(self.output_manager)
        self.delta_analyzer = DeltaAnalyzer()
        self.analysis_results = {}
    
    def validate_data_completeness(self, data: dict, required_fields: list) -> dict:
        """
        驗證數據完整性 (US-2: 空數據保護)
        
        參數:
            data: 待驗證的數據字典
            required_fields: 必需字段列表
        
        返回:
            dict: {
                'is_valid': bool,
                'missing_fields': List[str],
                'error_message': str
            }
        """
        missing_fields = []
        for field in required_fields:
            if field not in data or data[field] is None:
                missing_fields.append(field)
        
        is_valid = len(missing_fields) == 0
        error_message = f"缺少必需字段: {', '.join(missing_fields)}" if not is_valid else None
        
        return {
            'is_valid': is_valid,
            'missing_fields': missing_fields,
            'error_message': error_message
        }

    @staticmethod
    def _count_intraday_bars(intraday_df) -> int:
        """Return a safe row count for intraday data containers."""
        if intraday_df is None:
            return 0
        try:
            return int(len(intraday_df))
        except TypeError:
            return 0

    @classmethod
    def _classify_intraday_phase8_availability(
        cls,
        intraday_df,
        orb_minutes: int = 15,
        bar_size=None,
    ) -> dict:
        """Differentiate partial intraday coverage for VWAP versus ORB gating.

        ``orb_minutes`` is a duration, while the number of rows needed for an
        opening range depends on the provider's bar size.  The old code treated
        the duration as a row count, which made a two-row 15-minute response
        look insufficient for a 15-minute ORB.  Keep the conservative legacy
        behaviour when no bar size is known, but calculate the required row
        count when the provider has told us its interval.
        """
        bar_count = cls._count_intraday_bars(intraday_df)

        bar_minutes = None
        if bar_size is not None:
            text = str(bar_size).strip().lower()
            try:
                import re
                match = re.search(r"([0-9]+(?:\.[0-9]+)?)", text)
                value = float(match.group(1)) if match else None
                if value is not None:
                    if 'hour' in text or text.endswith('h'):
                        value *= 60.0
                    elif 'day' in text or text.endswith('d'):
                        value *= 390.0
                    bar_minutes = value if value > 0 else None
            except (TypeError, ValueError):
                bar_minutes = None

        if bar_minutes is not None:
            required_orb_bars = max(1, int(math.ceil(float(orb_minutes) / bar_minutes)))
        else:
            # Without interval provenance, retain the prior conservative gate.
            required_orb_bars = max(int(orb_minutes), 2)

        return {
            'bar_count': bar_count,
            'has_any_data': bar_count > 0,
            'has_vwap_data': bar_count >= 2,
            'has_orb_data': bar_count >= required_orb_bars,
            'required_orb_bars': required_orb_bars,
            'bar_minutes': float(bar_minutes) if bar_minutes is not None else None,
        }

    @classmethod
    def _nearest_option_row(cls, option_rows, current_price):
        """Return the nearest strike without modifying the source container."""
        if option_rows is None:
            return None
        try:
            import pandas as pd
            if isinstance(option_rows, pd.DataFrame):
                if option_rows.empty or 'strike' not in option_rows.columns:
                    return None
                strikes = pd.to_numeric(option_rows['strike'], errors='coerce')
                target = cls._safe_float(current_price)
                if target is None:
                    return option_rows.iloc[0].copy()
                valid = strikes.notna()
                if not valid.any():
                    return None
                distances = (strikes.loc[valid] - target).abs()
                return option_rows.loc[distances.idxmin()].copy()
        except Exception:
            # Fall through to the list-of-dicts path below.
            pass

        if isinstance(option_rows, (list, tuple)):
            target = cls._safe_float(current_price)
            candidates = []
            for row in option_rows:
                if not isinstance(row, dict):
                    continue
                strike = cls._safe_float(row.get('strike'))
                if strike is None:
                    continue
                distance = abs(strike - target) if target is not None else 0.0
                candidates.append((distance, row))
            if candidates:
                return copy.deepcopy(min(candidates, key=lambda item: item[0])[1])
        return None

    @classmethod
    def _option_entry_premium(cls, quote, entry_side='buy'):
        """Return only the executable bid/ask for an option entry.

        Last and mark prices are intentionally excluded.  They are reference
        values, not executable prices, and using them creates false breakevens
        and expected values in the report.
        """
        side = str(entry_side or '').strip().lower()
        if side not in {'buy', 'sell'}:
            raise ValueError("entry_side must be 'buy' or 'sell'")
        if not isinstance(quote, dict):
            return None
        bid = cls._safe_float(quote.get('bid'))
        ask = cls._safe_float(quote.get('ask'))
        bid_size = cls._safe_float(quote.get('bid_size', quote.get('bidSize')))
        ask_size = cls._safe_float(quote.get('ask_size', quote.get('askSize')))
        if (
            bid is None or ask is None or bid <= 0 or ask < bid
            or bid_size is None or ask_size is None or bid_size <= 0 or ask_size <= 0
        ):
            return None
        quality = assess_ibkr_quote(quote)
        if (
            quality.get('quote_freshness') not in {'fresh', 'observed_recent'}
            or quality.get('bid_ask_estimated')
            or 'non_executable_quote_condition' in quality.get('warnings', [])
            or 'delayed_or_frozen_market_data' in quality.get('warnings', [])
            or 'outside_rth' in quality.get('warnings', [])
        ):
            return None
        field = 'ask' if side == 'buy' else 'bid'
        value = cls._safe_float(quote.get(field))
        return float(value) if value is not None and value > 0 else None

    @classmethod
    def _option_iv_decimal(cls, contract, *, allow_unitless_legacy=False):
        """Resolve an option IV only when the contract provides its unit.

        Prefer explicit decimal/percent fields. A unitless legacy field is
        accepted when source metadata defines its convention. Module 17 can
        opt into the shared convention for older option-chain rows.
        """
        if not isinstance(contract, dict):
            return None

        decimal_value = cls._safe_float(contract.get('implied_volatility_decimal'))
        if decimal_value is not None and 0 < decimal_value <= MAX_DECIMAL_VOL:
            return decimal_vol(decimal_value)

        percent_value = cls._safe_float(
            contract.get('implied_volatility_percent')
        )
        if percent_value is not None and 0 < percent_value <= MAX_DECIMAL_VOL * 100:
            return percent_field_to_decimal(percent_value)

        raw = cls._safe_float(
            contract.get('impliedVolatility', contract.get('implied_volatility'))
        )
        if raw is None or raw <= 0 or raw > MAX_DECIMAL_VOL * 100:
            return None

        source = ' '.join(str(contract.get(key) or '') for key in (
            'iv_source', 'iv_source_effective', 'greeks_source', 'data_source'
        )).lower()
        if 'ibkr' in source or 'interactive brokers' in source:
            return percent_field_to_decimal(raw)
        if 'yahoo' in source or 'yfinance' in source or allow_unitless_legacy:
            return decimal_vol(raw)
        # Values above 5 cannot reasonably be a decimal volatility in this
        # pipeline, but values at or below 5 are ambiguous without provenance.
        if raw > MAX_DECIMAL_VOL:
            return percent_field_to_decimal(raw)
        return None

    def _run_technical_direction_module(self, ticker, analysis_data, current_price):
        """Run Module 24 once and retain its data for downstream ranking."""
        technical_direction = None
        try:
            daily_data = self.fetcher.get_daily_candles(ticker, days=200)
            intraday_data = self.fetcher.get_intraday_candles(
                ticker, resolution='15', days=5
            )
            # Keep the single provider response available to the optional
            # market-context modules; do not issue a second identical request.
            self._last_intraday_data = intraday_data
            if daily_data is not None and len(daily_data) >= 50:
                _m24_is_rth = None
                try:
                    if self.fetcher.ibkr_client and hasattr(self.fetcher.ibkr_client, 'is_rth'):
                        _m24_is_rth = bool(self.fetcher.ibkr_client.is_rth())
                except Exception:
                    _m24_is_rth = None
                tech_result = TechnicalDirectionAnalyzer().analyze(
                    ticker=ticker,
                    daily_data=daily_data,
                    intraday_data=intraday_data,
                    current_price=current_price,
                    finviz_rsi=(analysis_data or {}).get('rsi'),
                    finviz_atr=(analysis_data or {}).get('atr'),
                    is_rth=_m24_is_rth,
                )
                self.analysis_results['module24_technical_direction'] = tech_result.to_dict()
                technical_direction = tech_result
                logger.info("Module 24 completed: %s (%s)", tech_result.combined_direction, tech_result.confidence)
            else:
                self.analysis_results['module24_technical_direction'] = {
                    'status': 'skipped',
                    'reason': 'daily historical data unavailable or too short',
                }
        except Exception as exc:
            logger.warning("Module 24 failed: %s", exc)
            self.analysis_results['module24_technical_direction'] = {
                'status': 'error',
                'reason': str(exc),
            }
        return technical_direction

    def _run_market_context_modules(
        self,
        ticker,
        analysis_data,
        intraday_df=None,
        intraday_bar_size=None,
    ) -> dict:
        """Run optional market-context modules with explicit degradation states.

        A missing IBKR tick entitlement must not be converted into fabricated
        zeroes.  Each module therefore reports ``success``, ``degraded`` or
        ``unavailable`` and preserves the provider/source reason.
        """
        analysis_data = analysis_data or {}
        results = {}

        try:
            from calculation_layer.module34_volume_profile import VolumeProfileAnalyzer
            daily_data = analysis_data.get('historical_data')
            volume_result = VolumeProfileAnalyzer().analyze(
                ticker=ticker,
                daily_data=daily_data,
                current_price=self._safe_float(analysis_data.get('current_price')),
            )
            if volume_result is None:
                results['module34_volume_profile'] = {
                    'status': 'unavailable',
                    'provider': 'historical_data',
                    'reason': 'insufficient or invalid daily OHLCV data',
                }
            else:
                results['module34_volume_profile'] = {
                    'status': 'success',
                    'provider': 'historical_data',
                    'data': volume_result.to_dict(),
                }
        except Exception as exc:
            results['module34_volume_profile'] = {
                'status': 'error', 'provider': 'historical_data', 'reason': str(exc)
            }

        # Module 36 requires tick windows (3/5/10 minutes).  A 15-minute
        # candle response is useful context but cannot satisfy that contract.
        bar_minutes = self._classify_intraday_phase8_availability(
            intraday_df, bar_size=intraday_bar_size
        ).get('bar_minutes')
        if intraday_df is None or self._count_intraday_bars(intraday_df) == 0:
            results['module36_liquidity'] = {
                'status': 'unavailable',
                'provider': 'IBKR_intraday',
                'reason': 'no intraday volume bars available',
            }
        elif bar_minutes is None or bar_minutes > 5:
            results['module36_liquidity'] = {
                'status': 'degraded',
                'provider': 'IBKR_intraday',
                'reason': 'intraday interval does not expose independent 3/5/10 minute windows',
                'bar_minutes': bar_minutes,
            }
        else:
            results['module36_liquidity'] = {
                'status': 'degraded',
                'provider': 'IBKR_intraday',
                'reason': 'window aggregation requires tick-volume provenance',
                'bar_minutes': bar_minutes,
            }

        tick_rows = analysis_data.get('large_orders') or analysis_data.get('tick_data')
        if tick_rows:
            # Keep the raw entitlement visible until a typed tick adapter is
            # available; do not silently reinterpret arbitrary rows.
            results['module35_large_orders'] = {
                'status': 'degraded',
                'provider': 'IBKR_tick_by_tick',
                'reason': 'tick rows were returned but no typed adapter was supplied',
            }
        else:
            results['module35_large_orders'] = {
                'status': 'unavailable',
                'provider': 'IBKR_tick_by_tick',
                'reason': 'tick-by-tick entitlement/data not available',
            }

        snapshot = analysis_data.get('ibkr_stock_snapshot') or {}
        shortable_shares = snapshot.get('shortableShares', snapshot.get('shortable_shares'))
        shortable_difficulty = snapshot.get('shortableDifficulty', snapshot.get('shortable_difficulty'))
        if shortable_shares is None or shortable_difficulty is None:
            results['module37_short_interest'] = {
                'status': 'unavailable',
                'provider': 'IBKR_shortable_shares',
                'reason': 'shortable shares/difficulty fields not returned',
            }
        else:
            try:
                from calculation_layer.module37_short_interest import ShortInterestAnalyzer
                short_result = ShortInterestAnalyzer().analyze_short_interest(
                    ticker=ticker,
                    shortable_difficulty=int(shortable_difficulty),
                    shortable_shares=int(shortable_shares),
                    price_trend='flat',
                )
                results['module37_short_interest'] = {
                    'status': 'success',
                    'provider': 'IBKR_shortable_shares',
                    'data': short_result.to_dict(),
                }
            except Exception as exc:
                results['module37_short_interest'] = {
                    'status': 'error',
                    'provider': 'IBKR_shortable_shares',
                    'reason': str(exc),
                }

        self.analysis_results.update(results)
        return results

    @staticmethod
    def _filter_intraday_bars_for_session(intraday_df, session_date):
        """Keep only bars whose timestamp falls on the requested US/Eastern date.

        IBKR may return naive timestamps or UTC-aware timestamps depending on
        the adapter path. Normalising to Eastern before filtering prevents a
        prior session (or the UTC date after midnight) from contaminating VWAP
        and ORB calculations.
        """
        if intraday_df is None:
            return intraday_df
        try:
            import pandas as pd
            from utils.options_calendar import EASTERN
            frame = intraday_df.copy()
            if not isinstance(frame.index, pd.DatetimeIndex):
                return frame
            if frame.index.tz is None:
                frame.index = frame.index.tz_localize(EASTERN)
            else:
                frame.index = frame.index.tz_convert(EASTERN)
            target = session_date.date() if isinstance(session_date, datetime) else session_date
            return frame.loc[frame.index.date == target].copy()
        except Exception:
            return intraday_df.copy() if hasattr(intraday_df, 'copy') else intraday_df

    @staticmethod
    def _normalize_expiration_text(expiration: str) -> str:
        """Normalize supported expiration inputs into canonical YYYY-MM-DD text."""
        text = str(expiration or '').strip()
        if not text:
            return text
        try:
            return normalize_ibkr_expiration(text)['canonical']
        except ValueError:
            return text

    @staticmethod
    def _get_option_chain_for_expiry(option_chain_by_expiry: dict, expiration: str):
        """Return the saved call/put chain for one canonical expiry."""
        expiration_key = OptionsAnalysisSystem._normalize_expiration_text(expiration)
        chain = (option_chain_by_expiry or {}).get(expiration_key)
        if not isinstance(chain, dict):
            return None, None
        return copy.deepcopy(chain.get('calls') or []), copy.deepcopy(chain.get('puts') or [])

    @staticmethod
    def _build_expiration_context(
        expiration: str,
        *,
        now: datetime = None,
        market_calendar=None,
        uses_trading_day_count: bool = False,
    ) -> dict:
        """Resolve one listed expiry without inventing a fallback horizon."""
        from utils.options_calendar import (
            EASTERN,
            remaining_trading_sessions,
            time_to_option_expiration_years,
        )

        expiration_text = str(expiration or '').strip()[:10]
        if not expiration_text:
            raise ValueError('缺少到期日，不能建立期權期限')
        expiry_day = datetime.strptime(expiration_text, '%Y-%m-%d').date()
        valuation_time = now or datetime.now(EASTERN)
        if valuation_time.tzinfo is None:
            valuation_time = valuation_time.replace(tzinfo=EASTERN)
        valuation_time = valuation_time.astimezone(EASTERN)

        calendar_days = (expiry_day - valuation_time.date()).days
        time_years = time_to_option_expiration_years(
            expiration_text,
            now=valuation_time,
            market_calendar=market_calendar,
        )
        if not math.isfinite(float(time_years)) or time_years <= 0:
            raise ValueError(
                f'到期日 {expiration_text} 的期權交易時段已結束或日期無效，拒絕使用過期合約分析'
            )

        trading_days = remaining_trading_sessions(
            expiration_text,
            now=valuation_time,
            market_calendar=market_calendar,
        )
        return {
            'expiration_date': expiration_text,
            'calendar_days_to_expiration': int(calendar_days),
            'trading_days_to_expiration': int(trading_days),
            'days_to_expiration': int(trading_days if uses_trading_day_count else calendar_days),
            'day_count_basis': 'trading_days' if uses_trading_day_count else 'calendar_days',
            'time_to_expiration_years': float(time_years),
        }

    @classmethod
    def _merge_option_contract_metrics(
        cls,
        option_payload: dict,
        greeks_payload: dict = None,
        iv_payload: dict = None,
    ) -> dict:
        """Backfill ATM option payloads with later-computed Greeks/IV."""
        if not isinstance(option_payload, dict):
            return option_payload

        normalized_expiration = cls._normalize_expiration_text(option_payload.get('expiration'))
        if normalized_expiration:
            option_payload['expiration'] = normalized_expiration

        if isinstance(greeks_payload, dict):
            option_strike = cls._safe_float(option_payload.get('strike'))
            greeks_strike = cls._safe_float(
                greeks_payload.get('strike_price', greeks_payload.get('strike'))
            )
            if (
                option_strike is not None
                and greeks_strike is not None
                and abs(option_strike - greeks_strike) > 0.01
            ):
                notes = option_payload.setdefault('metric_alignment_notes', [])
                notes.append(
                    f"Skipped Greeks merge because contract strike {option_strike:.2f} "
                    f"does not match Greeks strike {greeks_strike:.2f}"
                )
                greeks_payload = None

        if isinstance(greeks_payload, dict):
            for key in ('delta', 'gamma', 'theta', 'vega', 'rho', 'pvDividend', 'optPrice', 'undPrice'):
                value = greeks_payload.get(key)
                if value is not None:
                    option_payload[key] = value

            if greeks_payload.get('pvDividend') is not None:
                option_payload['pv_dividend'] = greeks_payload['pvDividend']

            greeks_source = greeks_payload.get('data_source')
            if greeks_source:
                option_payload['greeks_source'] = greeks_source

        if isinstance(iv_payload, dict):
            option_strike = cls._safe_float(option_payload.get('strike'))
            iv_strike = cls._safe_float(iv_payload.get('strike_price', iv_payload.get('strike')))
            if (
                option_strike is not None
                and iv_strike is not None
                and abs(option_strike - iv_strike) > 0.01
            ):
                notes = option_payload.setdefault('metric_alignment_notes', [])
                notes.append(
                    f"Skipped IV merge because contract strike {option_strike:.2f} "
                    f"does not match IV strike {iv_strike:.2f}"
                )
                iv_payload = None

        if isinstance(iv_payload, dict):
            # Module 17's unsuffixed result is also decimal. Prefer it to
            # the solver's rounded percentage field when both are present.
            iv_fields = dict(iv_payload)
            if iv_fields.get('implied_volatility_decimal') is None:
                iv_fields['implied_volatility_decimal'] = iv_payload.get('implied_volatility')
            iv_decimal = cls._option_iv_decimal(iv_fields, allow_unitless_legacy=True)
            if iv_decimal is None:
                iv_decimal = decimal_vol(iv_payload.get('impliedVol'))
            if iv_decimal is not None:
                iv_percentage = decimal_field_to_percent(iv_decimal)
                option_payload['impliedVolatility'] = iv_percentage
                option_payload['implied_volatility'] = iv_percentage
                option_payload['implied_volatility_percent'] = iv_percentage
                option_payload['implied_volatility_decimal'] = iv_decimal

            iv_source = iv_payload.get('source') or iv_payload.get('iv_source')
            if iv_source:
                option_payload['iv_source'] = iv_source

        return option_payload

    @staticmethod
    def _safe_float(value):
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        if math.isnan(number) or math.isinf(number):
            return None
        return number

    @staticmethod
    def _normalize_manual_option_type(value):
        normalized = str(value or '').strip().upper()
        if normalized in {'C', 'CALL'}:
            return 'C'
        if normalized in {'P', 'PUT'}:
            return 'P'
        raise ValueError('option_type must be C/Call or P/Put')

    @classmethod
    def _safe_int(cls, value, default=None):
        number = cls._safe_float(value)
        if number is None:
            return default
        return int(number)

    @classmethod
    def _normalize_contract_snapshot(
        cls,
        contract_payload: dict,
        option_type: str = None,
    ) -> dict | None:
        if not isinstance(contract_payload, dict):
            return None

        normalized = copy.deepcopy(contract_payload)
        if option_type:
            normalized['option_type'] = option_type

        expiration = cls._normalize_expiration_text(normalized.get('expiration'))
        if expiration:
            normalized['expiration'] = expiration

        strike = cls._safe_float(normalized.get('strike'))
        if strike is not None:
            normalized['strike'] = strike

        bid = cls._safe_float(normalized.get('bid'))
        ask = cls._safe_float(normalized.get('ask'))
        bid_size = cls._safe_float(normalized.get('bid_size', normalized.get('bidSize')))
        ask_size = cls._safe_float(normalized.get('ask_size', normalized.get('askSize')))
        last_price = cls._safe_float(
            normalized.get('lastPrice', normalized.get('last_price', normalized.get('last')))
        )
        mark_price = cls._safe_float(
            normalized.get('markPrice', normalized.get('mark_price'))
        )

        if bid is not None:
            normalized['bid'] = bid
        if ask is not None:
            normalized['ask'] = ask
        if bid_size is not None:
            normalized['bid_size'] = int(bid_size) if bid_size.is_integer() else bid_size
        if ask_size is not None:
            normalized['ask_size'] = int(ask_size) if ask_size.is_integer() else ask_size
        if last_price is not None:
            normalized['lastPrice'] = last_price
            normalized['last_price'] = last_price
        if mark_price is not None:
            normalized['markPrice'] = mark_price
            normalized['mark_price'] = mark_price

        if bid is not None and ask is not None and bid >= 0 and ask >= 0:
            normalized['mid_price'] = (bid + ask) / 2.0

        open_interest = normalized.get('openInterest', normalized.get('open_interest'))
        if open_interest is not None:
            open_interest_value = cls._safe_int(open_interest)
            normalized['openInterest'] = open_interest_value
            normalized['open_interest'] = open_interest_value

        volume = normalized.get('volume')
        if volume is not None:
            normalized['volume'] = cls._safe_int(volume)

        return normalized

    @classmethod
    def _find_contract_by_strike(
        cls,
        contracts: list,
        preferred_strike: float = None,
        current_price: float = None,
    ) -> dict | None:
        if not isinstance(contracts, list) or not contracts:
            return None

        normalized_contracts = []
        for row in contracts:
            normalized = cls._normalize_contract_snapshot(row)
            if isinstance(normalized, dict) and normalized.get('strike') is not None:
                normalized_contracts.append(normalized)

        if not normalized_contracts or preferred_strike is None:
            return None

        strike_value = cls._safe_float(preferred_strike)
        if strike_value is not None:
            exact_match = next(
                (
                    row for row in normalized_contracts
                    if abs(float(row.get('strike')) - strike_value) < 0.01
                ),
                None,
            )
            if exact_match:
                return exact_match
            return None

        return None

    @classmethod
    def _resolve_entry_quote_from_contract(
        cls,
        contract_payload: dict,
        entry_side: str = 'buy',
    ) -> tuple[float | None, str | None]:
        side = str(entry_side or '').strip().lower()
        if side not in {'buy', 'sell'}:
            raise ValueError("entry_side must be 'buy' or 'sell'")
        normalized = cls._normalize_contract_snapshot(contract_payload)
        if not isinstance(normalized, dict):
            return None, None

        premium = cls._option_entry_premium(normalized, entry_side=side)
        if premium is None:
            return None, None
        return premium, 'ask' if side == 'buy' else 'bid'

    def _build_canonical_contract_context(self, option_chain: dict | None) -> dict:
        module22_results = self.analysis_results.get('module22_optimal_strike', {}) or {}
        option_chain = option_chain or {}
        contexts = {}
        comparator_contexts = self.analysis_results.get('comparator_canonical_context', {}) or {}

        strategy_mapping = {
            'long_call': ('calls', 'call', 'buy'),
            'long_put': ('puts', 'put', 'buy'),
            'short_call': ('calls', 'call', 'sell'),
            'short_put': ('puts', 'put', 'sell'),
        }

        for strategy_key, (side_key, option_type, entry_side) in strategy_mapping.items():
            comparator_context = comparator_contexts.get(strategy_key)
            if isinstance(comparator_context, dict):
                # Module 27/option-candidate comparison is the canonical
                # source when it has selected an executable contract.  Do not
                # silently replace that contract with Module 22's nearest
                # strike merely because the local chain is bounded.
                comparator_contract = self._normalize_contract_snapshot(
                    comparator_context.get('contract') or {},
                    option_type=option_type,
                ) or {}
                comparator_strike = self._safe_float(
                    comparator_context.get('strike', comparator_contract.get('strike'))
                )
                if comparator_strike is not None:
                    comparator_contract['strike'] = comparator_strike
                comparator_expiration = self._normalize_expiration_text(
                    comparator_context.get('expiration', comparator_contract.get('expiration'))
                )
                if comparator_expiration:
                    comparator_contract['expiration'] = comparator_expiration

                if not comparator_contract.get('strike') and comparator_strike is not None:
                    comparator_contract = self._find_contract_by_strike(
                        option_chain.get(side_key, []),
                        preferred_strike=comparator_strike,
                    ) or comparator_contract
                    comparator_contract = self._normalize_contract_snapshot(
                        comparator_contract, option_type=option_type
                    ) or {}

                entry_price, premium_basis = self._resolve_entry_quote_from_contract(
                    comparator_contract, entry_side=entry_side
                )
                supplied_entry_price = self._safe_float(comparator_context.get('premium_per_share'))
                supplied_basis = str(comparator_context.get('premium_basis') or '').lower()
                if (
                    entry_price is None or supplied_entry_price is None
                    or supplied_basis != premium_basis
                    or abs(supplied_entry_price - entry_price) > 1e-6
                ):
                    continue
                if entry_price is None or entry_price <= 0:
                    continue

                context = copy.deepcopy(comparator_context)
                context.update({
                    'strategy_key': strategy_key,
                    'option_type': option_type,
                    'entry_side': entry_side,
                    'selection_source': comparator_context.get(
                        'selection_source', 'comparator_best_risk_adjusted'
                    ),
                    'strike': comparator_strike if comparator_strike is not None else comparator_contract.get('strike'),
                    'expiration': comparator_expiration or comparator_contract.get('expiration'),
                    'premium_per_share': round(float(entry_price), 6),
                    'premium_basis': premium_basis,
                    'bid': self._safe_float(comparator_contract.get('bid')),
                    'ask': self._safe_float(comparator_contract.get('ask')),
                    'last_price': self._safe_float(comparator_contract.get('lastPrice', comparator_contract.get('last_price'))),
                    'mark_price': self._safe_float(comparator_contract.get('markPrice', comparator_contract.get('mark_price'))),
                    'open_interest': self._safe_int(comparator_contract.get('openInterest', comparator_contract.get('open_interest'))),
                    'volume': self._safe_int(comparator_contract.get('volume')),
                    'contract': comparator_contract,
                })
                contexts[strategy_key] = context
                continue

            strategy_results = module22_results.get(strategy_key, {}) or {}
            preferred_strike = self._resolve_module22_recommendation_strike(
                strategy_key,
                strategy_results,
            )
            contract = self._find_contract_by_strike(
                option_chain.get(side_key, []),
                preferred_strike=preferred_strike,
            )
            if not isinstance(contract, dict):
                continue

            contract = self._normalize_contract_snapshot(contract, option_type=option_type) or {}
            top_recommendations = strategy_results.get('top_recommendations') or []
            best_recommendation = top_recommendations[0] if top_recommendations else {}

            for greek_field in ('delta', 'gamma', 'theta', 'vega', 'rho'):
                metric_value = self._safe_float(best_recommendation.get(greek_field))
                if metric_value is not None:
                    # Provider Greeks are contract-level values.  Module 22
                    # ranking values may be scaled/display units, so preserve
                    # the provider value and retain the ranked value separately.
                    contract[f'module22_{greek_field}'] = metric_value
                    if self._safe_float(contract.get(greek_field)) is None:
                        contract[greek_field] = metric_value

            iv_value = self._safe_float(best_recommendation.get('iv'))
            if iv_value is not None:
                contract['module22_iv'] = iv_value
                provider_iv = self._safe_float(
                    contract.get('impliedVolatility', contract.get('implied_volatility'))
                )
                if provider_iv is None:
                    contract['impliedVolatility'] = iv_value
                    contract['implied_volatility'] = iv_value
                    contract['iv_source'] = 'module22_derived'

            if best_recommendation.get('reason'):
                contract['module22_reason'] = best_recommendation.get('reason')

            if best_recommendation.get('composite_score') is not None:
                contract['module22_score'] = best_recommendation.get('composite_score')

            for liquidity_field in ('volume', 'open_interest', 'openInterest'):
                metric_value = best_recommendation.get(liquidity_field)
                if metric_value is None:
                    continue
                metric_int = self._safe_int(metric_value)
                if metric_int is None:
                    continue
                if liquidity_field.startswith('open'):
                    contract['openInterest'] = metric_int
                    contract['open_interest'] = metric_int
                else:
                    contract['volume'] = metric_int

            entry_price, premium_basis = self._resolve_entry_quote_from_contract(
                contract,
                entry_side=entry_side,
            )
            if entry_price is None or entry_price <= 0:
                continue

            contexts[strategy_key] = {
                'strategy_key': strategy_key,
                'option_type': option_type,
                'entry_side': entry_side,
                'selection_source': 'module22_best_strike',
                'strike': contract.get('strike'),
                'expiration': (
                    contract.get('expiration')
                    or contract.get('expiration_date')
                    or (contract.get('contract_identity') or {}).get('expiration')
                ),
                'premium_per_share': round(float(entry_price), 6),
                'premium_basis': premium_basis,
                'bid': self._safe_float(contract.get('bid')),
                'ask': self._safe_float(contract.get('ask')),
                'last_price': self._safe_float(contract.get('lastPrice', contract.get('last_price'))),
                'mark_price': self._safe_float(contract.get('markPrice', contract.get('mark_price'))),
                'open_interest': self._safe_int(contract.get('openInterest')),
                'volume': self._safe_int(contract.get('volume')),
                'module22_score': best_recommendation.get('composite_score'),
                'module22_reason': best_recommendation.get('reason'),
                'contract': contract,
            }

        return contexts

    @staticmethod
    def _extract_8q_earnings_moves(
        hist_df,
        earnings_dates_list,
        *,
        default_session: str | None = None,
        today_et=None,
    ) -> list[float]:
        """Extract up to 8 strictly-past quarterly earnings reaction returns (%) aligned to BMO/AMC (R2-C03)."""
        moves: list[float] = []
        if hist_df is None or len(hist_df) < 5 or not earnings_dates_list:
            return moves
        try:
            import pandas as pd
            from utils.options_calendar import EASTERN
            close_col = 'Close' if 'Close' in hist_df.columns else ('close' if 'close' in hist_df.columns else None)
            if close_col is None:
                return moves
            df_sorted = hist_df.sort_index()
            dates_idx = []
            for x in df_sorted.index:
                ts = pd.Timestamp(x)
                if ts.tzinfo is not None:
                    ts = ts.tz_convert(EASTERN).tz_localize(None)
                dates_idx.append(ts.normalize())
            closes = [float(x) for x in df_sorted[close_col].tolist()]
            ref_today = (
                pd.Timestamp(today_et).normalize()
                if today_et is not None
                else pd.Timestamp(datetime.now(EASTERN).date()).normalize()
            )

            def _norm_sess(raw) -> str:
                txt = str(raw or '').strip().lower()
                if txt in {'bmo', 'before market open', 'pre-market', 'premarket', 'before_open'}:
                    return 'bmo'
                if txt in {'amc', 'after market close', 'post-market', 'postmarket', 'after_close'}:
                    return 'amc'
                return 'unknown'

            fallback_sess = _norm_sess(default_session)
            parsed_records: list[tuple[pd.Timestamp, str]] = []
            seen_dates: set[pd.Timestamp] = set()
            for item in list(earnings_dates_list):
                if isinstance(item, dict):
                    raw_d = item.get('date') or item.get('earnings_date')
                    sess = _norm_sess(item.get('session') or item.get('hour') or fallback_sess)
                else:
                    raw_d = item
                    sess = fallback_sess
                if not raw_d:
                    continue
                try:
                    ed_ts = pd.Timestamp(str(raw_d)[:10]).normalize()
                except Exception:
                    continue
                # Strictly past dates only (exclude upcoming/today earnings)
                if ed_ts >= ref_today or ed_ts in seen_dates:
                    continue
                seen_dates.add(ed_ts)
                parsed_records.append((ed_ts, sess))

            # Sort descending (most recent quarters first)
            parsed_records.sort(key=lambda pair: pair[0], reverse=True)

            for ed_ts, sess in parsed_records:
                pos = next((i for i, d in enumerate(dates_idx) if d >= ed_ts), None)
                if pos is None:
                    continue
                pct: float | None = None
                if sess == 'bmo':
                    # BMO: released before open on pos -> reaction is close[pos] / close[pos - 1] - 1
                    if pos >= 1 and closes[pos - 1] > 0:
                        pct = (closes[pos] - closes[pos - 1]) / closes[pos - 1] * 100.0
                elif sess == 'amc':
                    # AMC: released after close on pos -> reaction is close[pos + 1] / close[pos] - 1
                    if pos + 1 < len(closes) and closes[pos] > 0:
                        pct = (closes[pos + 1] - closes[pos]) / closes[pos] * 100.0
                else:
                    # Unknown session: compare same-day vs next-day reaction magnitude, preserving sign
                    r_same = (
                        (closes[pos] - closes[pos - 1]) / closes[pos - 1] * 100.0
                        if (pos >= 1 and closes[pos - 1] > 0)
                        else None
                    )
                    r_next = (
                        (closes[pos + 1] - closes[pos]) / closes[pos] * 100.0
                        if (pos + 1 < len(closes) and closes[pos] > 0)
                        else None
                    )
                    if r_same is not None and r_next is not None:
                        pct = r_same if abs(r_same) >= abs(r_next) else r_next
                    else:
                        pct = r_same if r_same is not None else r_next

                if pct is not None and math.isfinite(pct):
                    moves.append(round(float(pct), 3))
                if len(moves) >= 8:
                    break
        except Exception:
            return moves
        return moves

    def _find_user_position_contract(
        self,
        option_chain: dict | None,
        strike: float,
        option_type: str,
    ) -> dict | None:
        """Return the exact user-position contract from the live option chain."""
        option_chain = option_chain or {}
        side_key = 'calls' if str(option_type or '').strip().upper() in {'C', 'CALL'} else 'puts'
        contract = self._find_contract_by_strike(
            option_chain.get(side_key, []),
            preferred_strike=strike,
        )
        if not isinstance(contract, dict):
            return None
        return self._normalize_contract_snapshot(
            contract,
            option_type='call' if side_key == 'calls' else 'put',
        )

    @classmethod
    def _position_contract_needs_live_refresh(cls, contract: dict | None) -> bool:
        """Return True when the chain row is not enough for an exit decision."""
        if not isinstance(contract, dict) or not contract:
            return True

        bid = cls._safe_float(contract.get('bid'))
        ask = cls._safe_float(contract.get('ask'))
        mark = cls._safe_float(contract.get('markPrice', contract.get('mark_price')))
        last = cls._safe_float(contract.get('lastPrice', contract.get('last_price')))
        has_quote = (
            (bid is not None and bid >= 0)
            or (ask is not None and ask > 0)
            or (mark is not None and mark > 0)
            or (last is not None and last > 0)
        )
        has_greeks = any(
            cls._safe_float(contract.get(key)) is not None
            for key in ('delta', 'gamma', 'theta', 'vega')
        )
        has_iv = cls._safe_float(
            contract.get('implied_volatility_decimal')
            or contract.get('implied_volatility_percent')
            or contract.get('impliedVolatility')
            or contract.get('implied_volatility')
        ) is not None
        return not (has_quote and (has_greeks or has_iv))

    def _fetch_live_user_position_contract(
        self,
        ticker: str,
        expiration: str,
        strike: float,
        option_type: str,
    ) -> dict | None:
        """Fetch the exact held contract from IBKR when the chain row is incomplete."""
        ibkr_client = getattr(getattr(self, 'fetcher', None), 'ibkr_client', None)
        if ibkr_client is None or not hasattr(ibkr_client, 'get_option_quote'):
            return None
        try:
            if hasattr(ibkr_client, 'is_connected') and not ibkr_client.is_connected():
                return None
            quote = ibkr_client.get_option_quote(
                ticker=ticker,
                strike=float(strike),
                expiration=expiration,
                option_type=str(option_type or 'C').upper(),
            )
        except Exception as exc:
            logger.warning("Could not fetch live position quote for %s %.2f %s: %s", ticker, strike, option_type, exc)
            return None

        if not isinstance(quote, dict):
            return None

        normalized = self._normalize_contract_snapshot(
            quote,
            option_type='call' if str(option_type or '').strip().upper() in {'C', 'CALL'} else 'put',
        )
        if not isinstance(normalized, dict):
            return None

        normalized['position_quote_source'] = 'ibkr_exact_contract'
        normalized.setdefault('expiration', self._normalize_expiration_text(expiration))
        return normalized

    @classmethod
    def _merge_position_contract_refresh(
        cls,
        chain_contract: dict | None,
        live_contract: dict | None,
    ) -> dict:
        """Prefer live exact-contract fields while preserving chain metadata."""
        merged = {}
        if isinstance(chain_contract, dict):
            merged.update(chain_contract)
        if isinstance(live_contract, dict):
            merged.update({key: value for key, value in live_contract.items() if value is not None})
        return cls._normalize_contract_snapshot(merged) or merged

    def _build_expected_move_context(
        self,
        current_price: float,
        days_to_expiry: int,
        contract_quote: dict | None = None,
        option_chain: dict | None = None,
    ) -> dict:
        """Build primary 68% expected-move context for position decisions."""
        current = self._safe_float(current_price)
        days = self._safe_float(days_to_expiry)
        if current is None or current <= 0 or days is None or days <= 0:
            return {'status': 'unavailable', 'primary_range': '68%'}

        iv_decimal = self._safe_float((contract_quote or {}).get('implied_volatility_decimal'))
        if iv_decimal is None:
            iv_pct_explicit = self._safe_float((contract_quote or {}).get('implied_volatility_percent'))
            if iv_pct_explicit is not None and iv_pct_explicit > 0:
                iv_decimal = iv_pct_explicit / 100.0
        if iv_decimal is None:
            iv_raw = self._safe_float(
                (contract_quote or {}).get('impliedVolatility')
                or (contract_quote or {}).get('implied_volatility')
            )
            if iv_raw is not None and iv_raw > 0:
                iv_decimal = iv_raw / 100.0 if iv_raw > 5 else iv_raw

        source = 'position_contract_iv'
        if iv_decimal is None:
            atm = (option_chain or {}).get('atm_option') or {}
            call_iv = self._safe_float(((atm.get('call') or {}).get('implied_volatility_decimal')))
            put_iv = self._safe_float(((atm.get('put') or {}).get('implied_volatility_decimal')))
            ivs = [value for value in (call_iv, put_iv) if value is not None and value > 0]
            if ivs:
                iv_decimal = sum(ivs) / len(ivs)
                source = 'atm_option_iv'

        if iv_decimal is None or iv_decimal <= 0:
            return {'status': 'unavailable', 'primary_range': '68%'}

        # days_to_expiry passed from main.py is calendar_days_to_expiration -> ACT/365.
        one_sigma = current * iv_decimal * math.sqrt(days / 365.0)
        ranges = {}
        for label, z_score in (('68%', 1.0), ('80%', 1.28), ('90%', 1.645)):
            move = one_sigma * z_score
            ranges[label] = {
                'z_score': z_score,
                'move': round(move, 4),
                'lower': round(current - move, 4),
                'upper': round(current + move, 4),
                'move_pct': round(move / current * 100.0, 4),
            }

        return {
            'status': 'available',
            'primary_range': '68%',
            'source': source,
            'iv_decimal': round(iv_decimal, 6),
            'iv_percent': round(iv_decimal * 100.0, 4),
            'days_to_expiry': int(days),
            'one_sigma_move': one_sigma,
            'lower_68': ranges['68%']['lower'],
            'upper_68': ranges['68%']['upper'],
            'ranges': ranges,
        }

    def _build_strategy_expiration_entry(
        self,
        expiration_payload: dict,
        strategy_key: str,
        preferred_strike: float,
        current_price: float,
        canonical_contract: dict | None = None,
        canonical_entry_price: float | None = None,
        canonical_entry_basis: str | None = None,
    ) -> dict | None:
        if not isinstance(expiration_payload, dict):
            return None
        requested_strike = self._safe_float(preferred_strike)
        if requested_strike is None or requested_strike <= 0:
            return None

        option_type = 'call' if strategy_key in ('long_call', 'short_call') else 'put'
        side_key = 'calls' if option_type == 'call' else 'puts'
        entry_side = 'sell' if strategy_key.startswith('short') else 'buy'
        contracts = expiration_payload.get(side_key) or []
        selected_contract = self._find_contract_by_strike(
            contracts,
            preferred_strike=requested_strike,
        )
        # Reuse the contract/quote selected by the canonical comparator when
        # it refers to this expiration and strike.  Re-scanning the bounded
        # expiry payload can otherwise change the premium used in Module 27.
        canonical = self._normalize_contract_snapshot(
            canonical_contract, option_type=option_type
        ) if isinstance(canonical_contract, dict) else None
        if isinstance(canonical, dict):
            canonical_strike = self._safe_float(canonical.get('strike'))
            payload_expiration = self._normalize_expiration_text(expiration_payload.get('expiration'))
            canonical_expiration = self._normalize_expiration_text(canonical.get('expiration'))
            strike_matches = (
                canonical_strike is not None
                and (preferred_strike is None or abs(canonical_strike - float(preferred_strike)) < 0.01)
            )
            expiration_matches = (
                not canonical_expiration
                or not payload_expiration
                or canonical_expiration == payload_expiration
            )
            if strike_matches and expiration_matches:
                selected_contract = canonical
        if not isinstance(selected_contract, dict):
            return None

        selected_contract = self._normalize_contract_snapshot(
            selected_contract,
            option_type=option_type,
        ) or {}

        actual_strike = self._safe_float(selected_contract.get('strike'))
        if actual_strike is None or abs(requested_strike - actual_strike) >= 0.01:
            return None
        selection_source = 'preferred_strike'
        entry_price, premium_basis = self._resolve_entry_quote_from_contract(
            selected_contract,
            entry_side=entry_side,
        )
        supplied_price = self._safe_float(canonical_entry_price)
        if canonical_entry_price is not None and (
            supplied_price is None
            or entry_price is None
            or abs(supplied_price - entry_price) > 1e-6
            or canonical_entry_basis != premium_basis
        ):
            return None
        # Module 27 has a legacy direct-caller compatibility path that can
        # analyze reference-only last/mark prices.  Pipeline-built entries
        # must not use that fallback: carry the required executable side into
        # the expiry analyzer even when the quote is missing.
        selected_contract['entry_quote_requirement'] = (
            'bid' if entry_side == 'sell' else 'ask'
        )
        if entry_price is not None:
            selected_contract['entry_price'] = entry_price
            selected_contract['entry_price_basis'] = premium_basis
        selected_contract['selection_source'] = selection_source
        if requested_strike is not None:
            selected_contract['requested_strike'] = requested_strike

        entry = {
            'expiration': self._normalize_expiration_text(expiration_payload.get('expiration')),
            'days': expiration_payload.get('days'),
            'trading_days': expiration_payload.get('trading_days', expiration_payload.get('days')),
            'calendar_days': expiration_payload.get('calendar_days', expiration_payload.get('days')),
            'time_to_expiration_years': expiration_payload.get('time_to_expiration_years'),
            'strike_scope': expiration_payload.get('strike_scope', 'unknown'),
            'selection_source': selection_source,
        }
        if option_type == 'call':
            entry['atm_call'] = selected_contract
            entry['atm_put'] = expiration_payload.get('atm_put') or {}
        else:
            entry['atm_put'] = selected_contract
            entry['atm_call'] = expiration_payload.get('atm_call') or {}
        return entry

    def _get_option_chain_for_candidate_scan(
        self,
        ticker: str,
        expiration: str,
        current_price: float,
    ) -> tuple[dict | None, str]:
        """Request the full listed strike set for the cross-expiry report.

        Older test/dummy fetchers may not implement ``include_all_strikes``;
        those can still supply a bounded diagnostic chain, which is marked so
        the report does not claim complete strike coverage.
        """
        try:
            chain = self.fetcher.get_option_chain(
                ticker,
                expiration,
                allow_fallback_to_secondary=False,
                current_price=current_price,
                include_all_strikes=True,
            )
            requested_scope = "all_available"
        except TypeError as exc:
            if "include_all_strikes" not in str(exc):
                raise
            chain = self.fetcher.get_option_chain(
                ticker,
                expiration,
                allow_fallback_to_secondary=False,
                current_price=current_price,
            )
            requested_scope = "legacy_bounded"

        if not isinstance(chain, dict):
            return None, "unavailable"
        # A request flag is not proof of coverage. Only the provider's
        # explicit response may claim ``all_available``.
        scope = str(chain.get("strike_scope") or ("unknown" if requested_scope == "all_available" else requested_scope))
        return chain, scope

    def _refresh_single_leg_directional_modules(
        self,
        current_price: float,
        analysis_date_str: str,
        default_num_contracts: int,
        contract_contexts: dict,
    ) -> None:
        long_call_context = (contract_contexts or {}).get('long_call') or {}
        if long_call_context.get('strike') and long_call_context.get('premium_per_share'):
            try:
                long_call_calc = LongCallCalculator()
                call_strike = float(long_call_context['strike'])
                call_premium = float(long_call_context['premium_per_share'])
                long_call_scenarios = StrategyScenarioGenerator.get_scenario_prices('long_call', current_price)
                long_call_results = [
                    long_call_calc.calculate(
                        strike_price=call_strike,
                        option_premium=call_premium,
                        stock_price_at_expiry=price,
                        calculation_date=analysis_date_str,
                    ).to_dict()
                    for price in long_call_scenarios
                ]
                long_call_multi = long_call_calc.calculate_with_contracts(
                    strike_price=call_strike,
                    option_premium=call_premium,
                    stock_price_at_expiry=current_price,
                    num_contracts=default_num_contracts,
                    calculation_date=analysis_date_str,
                )
                long_call_current_pnl = long_call_calc.calculate_current_pnl(
                    strike_price=call_strike,
                    option_premium=call_premium,
                    current_stock_price=current_price,
                    current_option_price=call_premium,
                    num_contracts=default_num_contracts,
                    calculation_date=analysis_date_str,
                )
                self.analysis_results['module7_long_call'] = {
                    'scenarios': long_call_results,
                    'multi_contract': long_call_multi,
                    'current_pnl': long_call_current_pnl,
                    'contract_context': copy.deepcopy(long_call_context),
                }
            except Exception as exc:
                logger.warning("  Module 7 canonical refresh failed: %s", exc)

        long_put_context = (contract_contexts or {}).get('long_put') or {}
        if long_put_context.get('strike') and long_put_context.get('premium_per_share'):
            try:
                long_put_calc = LongPutCalculator()
                put_strike = float(long_put_context['strike'])
                put_premium = float(long_put_context['premium_per_share'])
                long_put_scenarios = StrategyScenarioGenerator.get_scenario_prices('long_put', current_price)
                long_put_results = [
                    long_put_calc.calculate(
                        strike_price=put_strike,
                        option_premium=put_premium,
                        stock_price_at_expiry=price,
                        calculation_date=analysis_date_str,
                    ).to_dict()
                    for price in long_put_scenarios
                ]
                long_put_multi = long_put_calc.calculate_with_contracts(
                    strike_price=put_strike,
                    option_premium=put_premium,
                    stock_price_at_expiry=current_price,
                    num_contracts=default_num_contracts,
                    calculation_date=analysis_date_str,
                )
                long_put_current_pnl = long_put_calc.calculate_current_pnl(
                    strike_price=put_strike,
                    option_premium=put_premium,
                    current_stock_price=current_price,
                    current_option_price=put_premium,
                    num_contracts=default_num_contracts,
                    calculation_date=analysis_date_str,
                )
                self.analysis_results['module8_long_put'] = {
                    'scenarios': long_put_results,
                    'multi_contract': long_put_multi,
                    'current_pnl': long_put_current_pnl,
                    'contract_context': copy.deepcopy(long_put_context),
                }
            except Exception as exc:
                logger.warning("  Module 8 canonical refresh failed: %s", exc)

    def _refresh_monitoring_posts_from_context(
        self,
        analysis_data: dict,
        current_price: float,
        analysis_date_str: str,
        contract_contexts: dict,
    ) -> None:
        long_call_context = (contract_contexts or {}).get('long_call') or {}
        contract = long_call_context.get('contract') or {}
        premium = self._safe_float(long_call_context.get('premium_per_share'))
        strike = self._safe_float(long_call_context.get('strike'))
        if not contract or premium is None or premium <= 0 or strike is None:
            return

        try:
            vix_value = analysis_data.get('vix')
            if vix_value is None:
                vix_value = None

            atr_value = analysis_data.get('atr')
            if not atr_value or atr_value <= 0:
                stock_high = analysis_data.get('stock_high')
                stock_low = analysis_data.get('stock_low')
                if stock_high is not None and stock_low is not None:
                    atr_value = max(0.0, float(stock_high) - float(stock_low))
                else:
                    atr_value = None

            bid = self._safe_float(contract.get('bid')) or 0.0
            ask = self._safe_float(contract.get('ask')) or 0.0
            bid_ask_spread = max(0.0, ask - bid)

            iv_value = self._safe_float(contract.get('implied_volatility_percent'))
            if iv_value is None:
                iv_dec_explicit = self._safe_float(contract.get('implied_volatility_decimal'))
                if iv_dec_explicit is not None and iv_dec_explicit > 0:
                    iv_value = iv_dec_explicit * 100.0
            if iv_value is None:
                raw_contract_iv = self._safe_float(
                    contract.get('impliedVolatility', contract.get('implied_volatility'))
                )
                if raw_contract_iv is not None and raw_contract_iv > 0:
                    iv_unit = str(contract.get('implied_volatility_unit') or '').strip().lower()
                    if iv_unit == 'decimal':
                        iv_value = raw_contract_iv * 100.0
                    elif iv_unit == 'percent':
                        iv_value = raw_contract_iv
                    else:
                        iv_value = raw_contract_iv * 100.0 if raw_contract_iv <= 3.0 else raw_contract_iv
            if iv_value is None:
                # analysis_data['implied_volatility'] is already normalized to percent (H-06)
                iv_value = self._safe_float(analysis_data.get('implied_volatility'))

            delta_value = self._safe_float(contract.get('delta'))

            hv_pct = self._safe_float(
                ((self.analysis_results.get('module18_historical_volatility') or {}).get('iv_hv_comparison') or {}).get('historical_volatility_percent')
            )
            monitoring_result = MonitoringPostsCalculator().calculate(
                stock_price=current_price,
                option_premium=premium,
                iv=iv_value,
                delta=delta_value,
                position_side='long',
                open_interest=self._safe_int(long_call_context.get('open_interest'), default=0),
                volume=self._safe_int(long_call_context.get('volume'), default=0),
                bid_ask_spread=bid_ask_spread,
                atr=atr_value,
                vix=vix_value,
                dividend_date=analysis_data.get('ex_dividend_date', ''),
                earnings_date=analysis_data.get('next_earnings_date', ''),
                expiration_date=analysis_data.get('expiration_date', ''),
                calculation_date=analysis_date_str,
                historical_volatility=hv_pct,
            )
            result_dict = monitoring_result.to_dict()
            result_dict['contract_context'] = {
                'strategy_key': 'long_call',
                'strike': strike,
                'premium_basis': long_call_context.get('premium_basis'),
                'selection_source': long_call_context.get('selection_source'),
                'open_interest': long_call_context.get('open_interest'),
                'volume': long_call_context.get('volume'),
                'bid': long_call_context.get('bid'),
                'ask': long_call_context.get('ask'),
                'mark_price': long_call_context.get('mark_price'),
                'last_price': long_call_context.get('last_price'),
            }
            prior = self.analysis_results.get('module14_monitoring_posts') or {}
            prior_iv_rank = (prior.get('post_details') or {}).get('post13')
            if prior_iv_rank:
                result_dict['post_details']['post13'] = prior_iv_rank
                result_dict['post13_iv_rank_status'] = prior_iv_rank.get('status')
                if prior_iv_rank.get('value') is not None and not 30 <= prior_iv_rank['value'] <= 70:
                    alerts = result_dict['total_alerts'] + 1
                    result_dict['total_alerts'] = alerts
                    result_dict['risk_level'] = '高風險' if alerts >= 4 else '中風險' if alerts >= 2 else '低風險'
            self.analysis_results['module14_monitoring_posts'] = result_dict
        except Exception as exc:
            logger.warning("  Module 14 canonical refresh failed: %s", exc)

    def _sync_canonical_context_dependents(
        self,
        option_chain: dict | None,
        analysis_data: dict,
        current_price: float,
        analysis_date_str: str,
        default_num_contracts: int,
    ) -> dict:
        canonical_option_context = self._build_canonical_contract_context(option_chain)
        if canonical_option_context == self.analysis_results.get('canonical_option_context'):
            return canonical_option_context
        self.analysis_results['canonical_option_context'] = canonical_option_context
        self._refresh_single_leg_directional_modules(
            current_price=current_price,
            analysis_date_str=analysis_date_str,
            default_num_contracts=default_num_contracts,
            contract_contexts=canonical_option_context,
        )
        self._refresh_monitoring_posts_from_context(
            analysis_data=analysis_data,
            current_price=current_price,
            analysis_date_str=analysis_date_str,
            contract_contexts=canonical_option_context,
        )
        return canonical_option_context

    def _calculate_selected_position(self) -> dict:
        """Size the contract selected by the existing option comparison."""
        comparison = self.analysis_results.get('option_candidate_comparison') or {}
        decision = comparison.get('joint_decision') or {}
        selected = decision.get('selected_candidate')
        if decision.get('action') != 'MODEL_PREFERENCE' or not isinstance(selected, dict):
            return {'status': 'skipped', 'reason': '未選定期權策略'}

        strategy = selected.get('strategy')
        if strategy not in {'long_call', 'long_put', 'short_call', 'short_put'}:
            return {'status': 'skipped', 'reason': '未選定單腿期權策略'}
        metrics = selected.get('joint_metrics') or {}
        if (
            selected.get('execution_gate') != 'pass'
            or metrics.get('status') != 'available'
            or metrics.get('selection_blockers')
        ):
            return {'status': 'skipped', 'reason': '選定合約未通過倉位計算條件'}

        premium = self._safe_float(selected.get('entry_premium_per_share'))
        if premium is None or premium <= 0:
            return {'status': 'skipped', 'reason': '選定合約未提供有效入場權利金'}

        total_capital = getattr(self, 'total_capital', None)
        currency = getattr(self, 'currency', None)
        if total_capital is None or currency is None:
            return {
                'status': 'unavailable',
                'reason': 'capital_or_currency_unavailable',
                'capital_summary': {
                    'total_capital': total_capital,
                    'currency': currency,
                    'total_capital_usd': None,
                    'option_budget_usd': None,
                },
            }
        calculator = PositionCalculator(total_capital=total_capital, currency=currency)
        result = calculator.calculate_position(
            option_premium=premium,
            strategy_type=strategy,
            strike_price=selected.get('strike'),
            margin_per_contract=metrics.get('capital_required_per_contract'),
            max_loss_per_contract=metrics.get('max_loss_per_contract'),
            contract_multiplier=selected.get('contract_multiplier'),
            position_basis=metrics.get('position_basis'),
        )
        result['capital_summary'] = calculator.get_position_summary()
        result['contract_context'] = {
            'strategy_key': strategy,
            'strike': selected.get('strike'),
            'expiration': selected.get('expiration'),
            'premium_basis': selected.get('entry_price_source'),
            'selection_source': 'joint_option_decision',
        }
        return result

    @staticmethod
    def _attach_day_count_context(result_payload: dict, analysis_data: dict) -> dict:
        """Attach trading/calendar day-count metadata to result payloads."""
        if not isinstance(result_payload, dict):
            return result_payload

        if isinstance(analysis_data, dict):
            trading_days = analysis_data.get('trading_days_to_expiration')
            calendar_days = analysis_data.get('calendar_days_to_expiration')
            day_count_basis = analysis_data.get('day_count_basis')

            if trading_days is not None:
                result_payload['trading_days_to_expiration'] = trading_days
            if calendar_days is not None:
                result_payload['calendar_days_to_expiration'] = calendar_days
            if day_count_basis:
                result_payload['day_count_basis'] = day_count_basis

        return result_payload

    @staticmethod
    def _normalize_dividend_yield(value, unit=None, current_price=None):
        """Normalize an explicitly identified dividend field to a decimal ratio.

        Provider fields named ``dividend_rate`` are ambiguous unless their
        unit is carried alongside them.  Unknown units therefore return
        ``None`` instead of guessing between a ratio, percent and dollars per
        share.
        """
        if value in (None, ""):
            return None
        try:
            dividend_yield = float(value)
        except (TypeError, ValueError):
            return None
        if math.isnan(dividend_yield) or math.isinf(dividend_yield) or dividend_yield < 0:
            return None
        normalized_unit = str(unit or '').strip().lower()
        if normalized_unit in {'decimal', 'decimal_ratio', 'ratio'}:
            return dividend_yield if dividend_yield <= 1.0 else None
        if normalized_unit in {'percent', '%', 'percentage'}:
            return dividend_yield / 100.0 if dividend_yield <= 20.0 else None
        if normalized_unit in {'annual_per_share', 'per_share', 'dollars_per_share'}:
            try:
                price = float(current_price)
            except (TypeError, ValueError):
                return None
            if not math.isfinite(price) or price <= 0:
                return None
            result = dividend_yield / price
            return result if result <= 1.0 else None
        return None

    def _prepare_analysis_data(self, ticker: str, expiration: str = None,
                               normalized_selected_expirations: list = None,
                               prefetched_analysis_data: dict = None,
                               include_dark_pool: bool = False) -> dict:
        """Prepare analysis payload and preserve prefetch-compatible behavior."""
        if prefetched_analysis_data is not None:
            self.fetcher.reset_runtime_caches()
            analysis_data = copy.deepcopy(prefetched_analysis_data)
        else:
            try:
                analysis_data = self.fetcher.get_complete_analysis_data(
                    ticker,
                    expiration,
                    include_dark_pool=include_dark_pool,
                    include_all_strikes=True,
                )
            except TypeError as exc:
                if 'include_all_strikes' not in str(exc):
                    raise
                # Compatibility for legacy test/dummy fetchers. The resulting
                # payload remains marked unknown/bounded and is refreshed by
                # Module 27 when the provider supports the explicit flag.
                analysis_data = self.fetcher.get_complete_analysis_data(
                    ticker,
                    expiration,
                    include_dark_pool=include_dark_pool,
                )

        if analysis_data is None:
            return None

        requested_expiration = expiration or analysis_data.get('expiration_date')
        actual_expiration = analysis_data.get('expiration_date')
        normalized_requested_expiration = self._normalize_expiration_text(requested_expiration)
        normalized_actual_expiration = self._normalize_expiration_text(actual_expiration)

        if (
            normalized_requested_expiration
            and normalized_actual_expiration
            and normalized_requested_expiration != normalized_actual_expiration
        ):
            raise ValueError(
                f"Prepared analysis payload expiration mismatch: requested {normalized_requested_expiration}, "
                f"received {normalized_actual_expiration}"
            )

        selected_expirations = []
        for item in normalized_selected_expirations or []:
            text = self._normalize_expiration_text(item)
            if text and text not in selected_expirations:
                selected_expirations.append(text)

        if (
            normalized_requested_expiration
            and normalized_requested_expiration not in selected_expirations
        ):
            selected_expirations.insert(0, normalized_requested_expiration)

        analysis_data['expiration_date'] = normalized_actual_expiration or normalized_requested_expiration
        analysis_data['requested_expiration'] = normalized_requested_expiration
        analysis_data['selected_expirations'] = selected_expirations
        return analysis_data

    def _resolve_previous_surface_report(self, ticker: str, expiration: str = None):
        """Load the latest historical report when it matches the requested expiration."""
        previous_report = self.history_manager.get_last_run(ticker)
        if not isinstance(previous_report, dict):
            return None

        previous_raw = previous_report.get('raw_data', {}) or {}
        previous_expiration = self._normalize_expiration_text(
            previous_raw.get('expiration_date') or previous_raw.get('requested_expiration')
        )
        requested_expiration = self._normalize_expiration_text(expiration)
        if previous_expiration and requested_expiration and previous_expiration != requested_expiration:
            return None
        return previous_report

    def _build_surface_report_payload(self, ticker: str, analysis_data: dict, option_chain_converted: dict) -> dict:
        """Build a report-like payload for strike surface diagnostics before serialization."""
        raw_data = copy.deepcopy(analysis_data or {})
        raw_data['ticker'] = raw_data.get('ticker') or ticker
        raw_data['option_chain'] = copy.deepcopy(option_chain_converted or {'calls': [], 'puts': []})
        return {
            'metadata': {
                'ticker': ticker,
                'generated_at': datetime.now().isoformat(),
            },
            'raw_data': raw_data,
        }

    def _build_option_snapshot_payload(
        self,
        ticker: str,
        analysis_data: dict,
        report_timestamp: str,
        report_paths: dict | None = None,
    ) -> dict:
        snapshot_store = getattr(self, 'option_snapshot_store', None)
        if snapshot_store is None:
            output_manager = getattr(self, 'output_manager', None) or OutputPathManager(settings.OUTPUT_DIR)
            self.output_manager = output_manager
            snapshot_store = OptionSnapshotStore(output_manager)
            self.option_snapshot_store = snapshot_store

        return snapshot_store.build_snapshot_payload(
            ticker=ticker,
            raw_data=analysis_data,
            calculation_results=self.analysis_results,
            report_timestamp=report_timestamp,
            report_reference=report_paths or {},
        )

    def _prepare_option_snapshot_tracking(
        self,
        ticker: str,
        analysis_data: dict,
        report_timestamp: str,
        report_paths: dict | None = None,
    ) -> tuple[dict, dict]:
        snapshot_store = getattr(self, 'option_snapshot_store', None)
        if snapshot_store is None:
            output_manager = getattr(self, 'output_manager', None) or OutputPathManager(settings.OUTPUT_DIR)
            self.output_manager = output_manager
            snapshot_store = OptionSnapshotStore(output_manager)
            self.option_snapshot_store = snapshot_store

        snapshot_payload = self._build_option_snapshot_payload(
            ticker=ticker,
            analysis_data=analysis_data,
            report_timestamp=report_timestamp,
            report_paths=report_paths,
        )
        previous_snapshot = snapshot_store.get_last_snapshot(
            ticker=ticker,
            expiration=analysis_data.get('expiration_date'),
            before_timestamp=report_timestamp,
        )
        recommendation_drift = snapshot_store.build_recommendation_drift(
            snapshot_payload,
            previous_snapshot,
        )
        flow_observation = snapshot_store.flow_history_store.build_observation(
            ticker=ticker,
            timestamp=report_timestamp,
            snapshot=snapshot_payload,
            previous_snapshot=previous_snapshot,
            source_snapshot_file=snapshot_store.get_snapshot_path(ticker, report_timestamp),
        )

        tracking = {
            'status': 'ready_to_save',
            'ticker': ticker,
            'expiration_date': (snapshot_payload.get('market_context', {}) or {}).get('expiration_date'),
            'snapshot_file': snapshot_store.get_snapshot_path(ticker, report_timestamp),
            'index_file': snapshot_store.get_index_path(ticker),
            'flow_history_file': snapshot_store.flow_history_store.get_observation_path(ticker, report_timestamp),
            'flow_history_index_file': snapshot_store.flow_history_store.get_index_path(ticker),
            'report_json_file': (report_paths or {}).get('json_file'),
            'comparison_available': recommendation_drift.get('comparison_available', False),
            'current_snapshot_generated_at': (snapshot_payload.get('metadata', {}) or {}).get('generated_at'),
            'previous_snapshot_generated_at': recommendation_drift.get('previous_generated_at'),
            'recommendation_drift': recommendation_drift,
            'option_flow_history': flow_observation.get('summary', {}),
        }
        return snapshot_payload, tracking

    def _load_labeled_feature_records_for_calibration(self, ticker: str, limit: int = 250) -> list:
        snapshot_store = getattr(self, 'option_snapshot_store', None)
        if snapshot_store is None:
            return []

        records = []
        for index_record in reversed(snapshot_store.load_index(ticker)):
            snapshot = snapshot_store.load_snapshot(index_record.get('file_path'))
            if not isinstance(snapshot, dict):
                continue
            feature_record = snapshot.get('feature_record')
            if not isinstance(feature_record, dict):
                continue
            outcome = feature_record.get('outcome') or {}
            if outcome.get('status') != 'labeled':
                continue
            if outcome.get('strategy_suitable') is None:
                continue
            records.append(feature_record)
            if len(records) >= limit:
                break

        return list(reversed(records))

    def _calibrate_strategy_recommendations(self, ticker: str, recommendations: list) -> tuple[list, dict]:
        calibrator = ProbabilityCalibrator()
        labeled_records = self._load_labeled_feature_records_for_calibration(ticker)
        # A handful of labels is useful for diagnostics but is not enough to
        # turn a heuristic confidence bucket into a reported probability.  In
        # particular, feature snapshots may be underlying-only labels and are
        # not an out-of-sample option fill validation set.  Keep calibration
        # disabled until the minimum evidence gate is met.
        minimum_records = max(30, calibrator.isotonic_min_samples)
        if len(labeled_records) >= minimum_records:
            calibration_model = calibrator.fit(labeled_records)
        else:
            calibration_model = {
                'status': 'disabled',
                'model_name': 'reliability_bucket_calibrator_v1',
                'labeled_sample_count': len(labeled_records),
                'minimum_labeled_records': minimum_records,
                'buckets': {},
                'warnings': [
                    'Calibration disabled until at least 30 labeled records are available; confidence remains heuristic.'
                ],
                'diagnostics': {
                    'status': 'disabled',
                    'sample_count': len(labeled_records),
                    'brier_score': None,
                    'calibration_curve': [],
                },
            }

        calibrated = calibrator.calibrate_recommendations(recommendations, calibration_model)
        self.analysis_results['module66_probability_calibration'] = calibration_model
        return calibrated, calibration_model

    def _attach_quote_based_payoff_to_recommendations(self, recommendations: list, quote_based_payoff: dict) -> list:
        """Enrich strategy recommendations with quote-based payoff fields when available."""
        if not recommendations:
            return []

        strategy_mapping = {
            'Long Call': 'long_call',
            'Long Put': 'long_put',
            'Bull Put Spread': 'bull_put_spread',
            'Bear Call Spread': 'bear_call_spread',
        }
        payoff_lookup = (quote_based_payoff or {}).get('strategies') or {}
        enriched_recommendations = [copy.deepcopy(rec) for rec in recommendations]

        for rec in enriched_recommendations:
            if not isinstance(rec, dict):
                continue

            strategy_name = str(rec.get('strategy_name', ''))
            payoff_key = None
            for label, candidate in strategy_mapping.items():
                if label in strategy_name:
                    payoff_key = candidate
                    break
            if not payoff_key:
                continue

            payoff = payoff_lookup.get(payoff_key) or {}
            if payoff.get('status') != 'priced':
                continue

            rec['quote_based_payoff'] = payoff
            rec['risk_model'] = 'quote_based_live_contracts'
            rec['pricing_requirements'] = 'satisfied_from_current_option_chain'
            if payoff.get('max_profit') not in (None, ''):
                rec['max_profit'] = payoff.get('max_profit')
            if payoff.get('max_loss') not in (None, ''):
                rec['max_loss'] = payoff.get('max_loss')

            max_profit = payoff.get('max_profit')
            max_loss = payoff.get('max_loss')
            if isinstance(max_profit, (int, float)) and isinstance(max_loss, (int, float)) and max_loss > 0:
                rec['risk_reward_ratio'] = round(max_profit / max_loss, 4)

            reasoning = rec.get('reasoning')
            if not isinstance(reasoning, list):
                reasoning = [str(reasoning)] if reasoning else []
            pricing_note = (
                f"Quote-based payoff verified via {payoff.get('quote_source') or payoff.get('selection_source') or 'current chain'}"
            )
            if pricing_note not in reasoning:
                reasoning.append(pricing_note)
            rec['reasoning'] = reasoning

        return enriched_recommendations
    
    def run_complete_analysis(self, ticker: str, expiration: str = None, 
                             confidence: float = 1.0, use_ibkr: bool = None,
                             strike: float = None, premium: float = None, 
                             option_type: str = None, selected_expirations: list = None,
                             iv: float = None, delta: float = None, gamma: float = None,
                             theta: float = None, vega: float = None, rho: float = None,
                             risk_free_rate: float = None,
                             progress_callback=None, monthly_only: bool = False,
                             include_dark_pool: bool = False, is_existing_position: bool = False,
                             shares_owned: int = 0, share_cost_basis: float = None,
                             position_side: str = 'long', position_take_profit_pct: float = None,
                             position_roll_dte: int = None):
        """
        運行完整分析
        
        參數:
            ticker: 股票代碼
            expiration: 期權到期日 (可選)
            confidence: IV 信心度 Z 值 (默認 1.0)
            use_ibkr: 是否使用 IBKR 數據源 (None 時從 settings 讀取)
            strike: 期權行使價 (可選)
            premium: 期權價格 (可選)
            option_type: 期權類型 'C' (Call) 或 'P' (Put) (可選)
            selected_expirations: 用戶選擇的多個到期日列表 (用於 Module 27)
            iv: 隱含波動率覆蓋 (可選)
            delta, gamma, theta, vega, rho: Greeks 覆蓋 (可選)
            risk_free_rate: 無風險利率覆蓋 (可選)
            progress_callback: 進度回調函數 (step, total, message, module_name)
            monthly_only: 只使用標準月度期權到期日 (每月第三個星期五)
        
        返回:
            dict: 完整分析結果
        """
        # 進度報告輔助函數 - 使用統一的 TOTAL_ANALYSIS_STEPS
        def report_progress(step, message, module_name=None):
            """
            報告分析進度
            
            Args:
                step: 當前步驟編號 (0-28)
                message: 進度消息
                module_name: 模塊名稱（可選）
            
            Note:
                total 參數已內部固定為 TOTAL_ANALYSIS_STEPS，確保進度一致性
            """
            if progress_callback:
                try:
                    progress_callback(step, TOTAL_ANALYSIS_STEPS, message, module_name)
                except Exception as e:
                    logger.warning(f"進度回調失敗: {e}")
        
        try:
            logger.info(f"\n開始分析 {ticker}")
            explicit_user_expiration = self._normalize_expiration_text(expiration) if expiration else None
            # 清空上一輪結果
            self.analysis_results = {}
            
            # 保存用戶選擇的多個到期日（用於 Module 27）
            normalized_selected_expirations = []
            for item in selected_expirations or []:
                text = self._normalize_expiration_text(item)
                if text and text not in normalized_selected_expirations:
                    normalized_selected_expirations.append(text)
            self.selected_expirations = normalized_selected_expirations

            # When a user supplies several expirations but no primary date,
            # anchor the detailed single-expiry modules to the first request.
            # Module 27 still evaluates the full requested list.
            if not expiration and normalized_selected_expirations:
                expiration = normalized_selected_expirations[0]
            
            # 報告初始進度
            report_progress(0, "初始化分析系統...", "初始化")
            
            # 檢查是否需要重新初始化 DataFetcher
            # 只有當 use_ibkr 設置與現有 fetcher 不同時才重新初始化
            need_reinit = False
            if use_ibkr is not None:
                current_use_ibkr = getattr(self.fetcher, 'use_ibkr', None)
                if current_use_ibkr != use_ibkr:
                    need_reinit = True
            
            if need_reinit:
                # 先斷開舊的 IBKR 連接，避免 Client ID 衝突
                if hasattr(self, 'fetcher') and self.fetcher and hasattr(self.fetcher, 'ibkr_client'):
                    if self.fetcher.ibkr_client:
                        try:
                            self.fetcher.ibkr_client.disconnect()
                            logger.info("已斷開舊的 IBKR 連接")
                        except Exception as e:
                            logger.warning(f"斷開舊 IBKR 連接時出錯: {e}")
                
                self.fetcher = DataFetcher(use_ibkr=use_ibkr)
                logger.info(f"數據源設置: IBKR={'啟用' if use_ibkr else '禁用'}")
            
            
            # 優先處理 monthly_only 邏輯：如果在 fetch 之前確定到期日，可以避免 fetch 錯誤的數據
            if monthly_only and not expiration:
                try:
                    logger.info("Monthly-only 啟用: 正在搜尋最近的標準月度到期日...")
                    # 臨時獲取可用到期日列表
                    avail_expirations = self.fetcher.get_option_expirations(ticker)
                    if avail_expirations:
                        from utils.trading_days import is_third_friday
                        from utils.options_calendar import select_listed_expirations
                        normalized_expirations = [
                            self._normalize_expiration_text(item)
                            for item in avail_expirations
                        ]
                        within_default_window = {
                            item
                            for item, _ in select_listed_expirations(normalized_expirations)
                        }
                        valid_monthlies = sorted(
                            exp for exp in within_default_window if is_third_friday(exp)
                        )
                        
                        if valid_monthlies:
                            expiration = valid_monthlies[0]
                            logger.info(f"Monthly-only: 自動選擇了最近的標準月度到期日 {expiration}")
                        else:
                            raise ValueError(
                                "Monthly-only: 30–90 個日曆日內沒有可用的標準月度到期日"
                            )
                    else:
                        raise ValueError(f"{ticker} 無法取得已上市到期日清單")
                except Exception as e:
                    logger.error(f"搜尋預設 30–90 日月度到期日失敗: {e}")
                    return {
                        'status': 'error',
                        'message': str(e),
                        'error_type': 'expiration_selection',
                        'ticker': ticker,
                        'available_expirations': [],
                        'timestamp': datetime.now().isoformat(),
                    }

            # 第1步: 獲取數據
            report_progress(1, "獲取市場數據...", "數據獲取")
            logger.info("→ 第1步: 獲取市場數據...")
            analysis_data = self._prepare_analysis_data(
                ticker=ticker,
                expiration=expiration,
                normalized_selected_expirations=normalized_selected_expirations,
                include_dark_pool=include_dark_pool,
            )
            shareholder_context = {}
            if shares_owned and int(shares_owned) > 0:
                shareholder_context = {
                    'shares_owned': int(shares_owned),
                    'share_cost_basis': self._safe_float(share_cost_basis),
                    'covered_call_contracts': int(shares_owned) // 100,
                }
                analysis_data['shareholder_context'] = shareholder_context
                self.analysis_results['shareholder_context'] = shareholder_context
            
            # 如果啟用 monthly_only，過濾到標準月度到期日（第三個星期五）
            if monthly_only and analysis_data:
                try:
                    from utils.trading_days import is_third_friday
                    
                    # 過濾期權鏈中的到期日
                    option_chain = analysis_data.get('option_chain', {})
                    if option_chain:
                        def get_exp_date(item):
                            if isinstance(item, dict):
                                return item.get('expiration', '')
                            elif hasattr(item, 'expiration'):
                                return item.expiration
                            return ''

                        all_exps = set()
                        # 安全地收集所有到期日
                        calls = option_chain.get('calls', [])
                        if isinstance(calls, list):
                            for c in calls:
                                exp = get_exp_date(c)
                                if exp: all_exps.add(exp)
                        
                        puts = option_chain.get('puts', [])
                        if isinstance(puts, list):
                            for p in puts:
                                exp = get_exp_date(p)
                                if exp: all_exps.add(exp)
                        
                        # 過濾只保留第三個星期五
                        valid_exps = {exp for exp in all_exps if is_third_friday(exp)}
                        
                        if valid_exps:
                            logger.info(f"Monthly-only 過濾: 從 {len(all_exps)} 個到期日過濾到 {len(valid_exps)} 個標準月度到期日")
                            
                            # 更新 option_chain
                            if isinstance(calls, list):
                                analysis_data['option_chain']['calls'] = [
                                    c for c in calls 
                                    if get_exp_date(c) in valid_exps
                                ]
                            if isinstance(puts, list):
                                analysis_data['option_chain']['puts'] = [
                                    p for p in puts
                                    if get_exp_date(p) in valid_exps
                                ]
                            
                            # 如果用戶未指定到期日且過濾後有數據，使用第一個標準月度到期日
                            if not expiration and valid_exps:
                                sorted_exps = sorted(valid_exps)
                                expiration = sorted_exps[0]
                                analysis_data['expiration_date'] = expiration
                                logger.info(f"自動選擇標準月度到期日: {expiration}")
                        else:
                            logger.warning("Monthly-only 過濾: 沒有找到標準月度到期日")
                except Exception as e:
                    logger.warning(f"月度過濾時發生錯誤: {e}，跳過過濾")
            
            # US-2: 空數據保護 - 檢查 stock_data
            if not analysis_data:
                error_msg = f"無法獲取 {ticker} 的股票數據"
                logger.error(error_msg)
                return {
                    'status': 'error',
                    'message': error_msg,
                    'error_type': 'no_data',
                    'ticker': ticker,
                    'available_expirations': [], # 防止 KeyError
                    'timestamp': datetime.now().isoformat()
                }
            
            # US-2: 檢查 current_price 是否存在
            if not analysis_data.get('current_price'):
                error_msg = f"無法獲取 {ticker} 的當前股價"
                logger.error(error_msg)
                return {
                    'status': 'error',
                    'message': error_msg,
                    'error_type': 'missing_price',
                    'ticker': ticker,
                    'timestamp': datetime.now().isoformat()
                }
            
            # US-2: 檢查 option_chain 數據
            option_chain = analysis_data.get('option_chain', {})
            if not option_chain:
                error_msg = f"無法獲取 {ticker} 的期權鏈數據"
                logger.error(error_msg)
                # 嘗試獲取可用的到期日列表
                available_expirations = []
                try:
                    available_expirations = self.fetcher.get_option_expirations(ticker)
                except Exception as e:
                    logger.warning(f"無法獲取可用到期日: {e}")
                
                return {
                    'status': 'error',
                    'message': error_msg,
                    'error_type': 'no_option_chain',
                    'ticker': ticker,
                    'available_expirations': available_expirations,
                    'timestamp': datetime.now().isoformat()
                }
            
            # US-2: 檢查 calls_df 和 puts_df
            calls_df = option_chain.get('calls')
            puts_df = option_chain.get('puts')
            
            if calls_df is None or (hasattr(calls_df, 'empty') and calls_df.empty):
                logger.warning(f"{ticker} 的 Call 期權數據為空")
            
            if puts_df is None or (hasattr(puts_df, 'empty') and puts_df.empty):
                logger.warning(f"{ticker} 的 Put 期權數據為空")
            
            # 如果 calls 和 puts 都為空，返回錯誤
            calls_empty = calls_df is None or (hasattr(calls_df, 'empty') and calls_df.empty)
            puts_empty = puts_df is None or (hasattr(puts_df, 'empty') and puts_df.empty)
            
            if calls_empty and puts_empty:
                error_msg = f"{ticker} 的期權數據完全為空（Call 和 Put 都無數據）"
                logger.error(error_msg)
                return {
                    'status': 'error',
                    'message': error_msg,
                    'error_type': 'empty_options',
                    'ticker': ticker,
                    'expiration': expiration,
                    'timestamp': datetime.now().isoformat()
                }
            
            # 如果提供了 strike/premium/type，更新 analysis_data
            if strike is not None:
                analysis_data['strike'] = strike
            if premium is not None:
                analysis_data['option_premium'] = premium
            if option_type is not None:
                analysis_data['option_type'] = option_type.upper()
            
            # 使用者覆蓋參數注入 (Phase 8.1)
            if iv is not None:
                analysis_data['implied_volatility'] = iv
                # 同時嘗試更新 option chain 中選定合約的 IV (如果稍後選定的話)
                
            if risk_free_rate is not None:
                from data_layer.option_pricing_inputs import explicit_option_rate
                analysis_data['option_pricing_rate'] = explicit_option_rate(
                    risk_free_rate, expiration=analysis_data.get('expiration_date')
                )
            
            # Greeks 覆蓋暫存 - 稍後注入到 selected_option 中
            self.greeks_override = {
                'delta': delta, 'gamma': gamma, 'theta': theta, 'vega': vega, 'rho': rho
            }
            
            # 第2步: 驗證數據
            report_progress(2, "驗證數據完整性...", "數據驗證")
            logger.info("\n→ 第2步: 驗證數據完整性...")
            if not self.validator.validate_stock_data(analysis_data):
                raise ValueError("數據驗證失敗")
            
            # US-1 Task 2.4.1: 獲取股息收益率（用於 Module 15 和 Module 19）
            logger.info("\n→ 獲取股息數據...")
            dividend_yield = 0.0  # 默認值
            
            # Fix 11: 優先從已經抓取的 stock_info 中獲取 (包含從 IBKR 來的最新數據)
            stock_info = analysis_data.get('stock_info', {})
            current_price_for_dividend = analysis_data.get('current_price')
            if stock_info.get('dividend_yield') is not None:
                stock_dividend_rate = stock_info.get('dividend_yield')
                stock_dividend_unit = stock_info.get('dividend_yield_unit') or 'decimal_ratio'
            else:
                stock_dividend_rate = stock_info.get('dividend_rate')
                # dividend_rate has no safe implicit unit. Require the
                # provider's companion field before using it.
                stock_dividend_unit = stock_info.get('dividend_rate_unit')
            normalized_stock_dividend_yield = self._normalize_dividend_yield(
                stock_dividend_rate,
                unit=stock_dividend_unit,
                current_price=current_price_for_dividend,
            )
            if normalized_stock_dividend_yield is not None and normalized_stock_dividend_yield > 0:
                dividend_yield = normalized_stock_dividend_yield
                logger.info(f"  * Fix 11 ✅ 股息收益率: {dividend_yield:.4f} ({dividend_yield*100:.2f}%) (來自已獲取數據)")
                analysis_data['dividend_yield'] = dividend_yield
            else:
                try:
                    dividend_yield = self._normalize_dividend_yield(
                        self.fetcher.get_dividend_yield(ticker),
                        unit='decimal_ratio',
                    ) or 0.0
                    if dividend_yield > 0:
                        logger.info(f"  * 股息收益率: {dividend_yield:.4f} ({dividend_yield*100:.2f}%)")
                        analysis_data['dividend_yield'] = dividend_yield
                    else:
                        logger.info(f"  * {ticker} 無股息或股息數據不可用")
                        analysis_data['dividend_yield'] = 0.0
                except Exception as e:
                    logger.warning(f"  ! 獲取股息數據失敗: {e}，使用默認值 0.0")
                    dividend_yield = 0.0
                    analysis_data['dividend_yield'] = 0.0
                    
            # Phase 3: discrete dividends are fetched once via get_option_dividend_inputs() below
            # to avoid a redundant provider call whose result gets overwritten.
            analysis_data['discrete_dividends'] = None
            
            # 第3步: 運行計算模塊
            report_progress(3, "開始運行計算模塊...", "Module 1: 支持/阻力位")
            logger.info("\n→ 第3步: 運行計算模塊...")
            
            # 模塊1: 支持/阻力位 (IV法) - 多信心度計算
            sr_calc = SupportResistanceCalculator()
            expiration_date = self._normalize_expiration_text(analysis_data.get('expiration_date'))
            if not expiration_date:
                raise ValueError("缺少到期日，不能建立期權期限")

            from utils.options_calendar import EASTERN
            valuation_time = datetime.now(EASTERN)
            trading_calc = getattr(self.fetcher, 'trading_days_calc', None)
            market_calendar = getattr(trading_calc, 'calendar', None)
            expiration_context = self._build_expiration_context(
                expiration_date,
                now=valuation_time,
                market_calendar=market_calendar,
                uses_trading_day_count=bool(trading_calc),
            )
            calendar_days_to_expiration = expiration_context['calendar_days_to_expiration']
            trading_days_to_expiration = expiration_context['trading_days_to_expiration']
            days_to_expiration = expiration_context['days_to_expiration']
            time_to_expiration_years = expiration_context['time_to_expiration_years']
            analysis_data.update(expiration_context)
            import math
            option_rate_context = analysis_data.get('option_pricing_rate')
            if not isinstance(option_rate_context, dict):
                option_rate_context = self.fetcher.get_option_pricing_rate(expiration_date, now=valuation_time)
            if not isinstance(option_rate_context, dict):
                option_rate_context = {'status': 'unavailable', 'rate_decimal': None, 'pricing_eligible': False}
            pricing_rate_decimal = (
                self._safe_float(option_rate_context.get('rate_decimal'))
                if option_rate_context.get('pricing_eligible') else None
            )
            analysis_data['option_pricing_rate'] = option_rate_context
            dividend_input_context = self.fetcher.get_option_dividend_inputs(ticker, expiration_date, now=valuation_time)
            if not isinstance(dividend_input_context, dict):
                dividend_input_context = {'schedule': [], 'schedule_status': 'unavailable_not_confirmed_zero',
                                          'complete_schedule_confirmed': False, 'projection_used': False}
            discrete_dividends = dividend_input_context.get('schedule') or []
            analysis_data['discrete_dividends'] = discrete_dividends
            analysis_data['dividend_input_context'] = dividend_input_context
            # One dividend representation per model: dated cash events override
            # the continuous yield; historical yields remain a labelled proxy.
            dividend_input_context['continuous_yield_used'] = 0.0 if discrete_dividends else dividend_yield
            dividend_input_context['pricing_basis'] = (
                'dated_provider_events_only' if discrete_dividends else 'continuous_yield_proxy'
                if dividend_yield > 0 else 'unknown_assumed_zero_for_diagnostics'
            )
            self.analysis_results['option_pricing_inputs'] = {
                'rate': option_rate_context, 'dividends': dividend_input_context,
            }

            # days_to_expiration remains the declared day-count input; the exact
            # ACT/365 expiry-close horizon is passed separately to pricing models.
            is_calendar_days = not trading_calc
            
            sr_results_multi = sr_calc.calculate_multi_confidence(
                stock_price=analysis_data['current_price'],
                implied_volatility=analysis_data['implied_volatility'],
                days_to_expiration=int(days_to_expiration),
                confidence_levels=['68%', '80%', '90%', '95%', '99%'],  # 用戶Excel的5個信心度
                time_to_expiration_years=time_to_expiration_years,
            )
            
            # 保存多信心度結果
            self.analysis_results['module1_support_resistance_multi'] = self._attach_day_count_context(
                sr_results_multi,
                analysis_data,
            )
            
            # 兼容性: 保留單一信心度計算 (使用90%作為默認)
            # 新增: is_calendar_days 參數，自動將日曆日轉換為交易日
            sr_result_single = sr_calc.calculate(
                stock_price=analysis_data['current_price'],
                implied_volatility=analysis_data['implied_volatility'],
                days_to_expiration=int(days_to_expiration),
                z_score=1.645,  # 90%信心度
                is_calendar_days=is_calendar_days,
                time_to_expiration_years=time_to_expiration_years,
            )
            self.analysis_results['module1_support_resistance'] = self._attach_day_count_context(
                sr_result_single.to_dict(),
                analysis_data,
            )
            
            logger.info(f"* 模塊1完成: 多信心度計算 + 單一信心度 (90%), 日曆日模式: {is_calendar_days}")

            # C-06: 接入宏觀波動率體制 (CBOE EOD VIX/VIX9D/VIX3M/VVIX/SKEW Term Structure & Short-Vol Guardrail)
            macro_vol_regime = None
            if hasattr(self.fetcher, 'get_macro_volatility_regime'):
                try:
                    macro_vol_regime = self.fetcher.get_macro_volatility_regime()
                except Exception as mv_exc:
                    logger.debug("Macro volatility regime lookup skipped: %s", mv_exc)
            if isinstance(macro_vol_regime, dict):
                self.analysis_results['macro_volatility_regime'] = macro_vol_regime
                analysis_data['macro_volatility_regime'] = macro_vol_regime

            # Pre-extract option chain & compute OPRA-validated Borrow Rate BEFORE M2/M15 (W-03)
            option_chain = analysis_data.get('option_chain', {}) or {}
            calls_data = option_chain.get('calls', [])
            puts_data = option_chain.get('puts', [])
            calls_list = calls_data.to_dict('records') if hasattr(calls_data, 'to_dict') else list(calls_data or [])
            puts_list = puts_data.to_dict('records') if hasattr(puts_data, 'to_dict') else list(puts_data or [])
            is_index = ticker.upper() in ['SPX', 'XSP', 'VIX', 'NDX', 'RUT', 'DJX']
            borrow_rate = 0.0
            borrow_rate_context = {
                'status': 'not_applicable' if is_index else 'unavailable',
                'borrow_rate': 0.0,
                'borrow_rate_decimal': 0.0,
                'source': 'index_zero' if is_index else 'default_zero',
            }
            if not is_index and hasattr(self.fetcher, 'get_borrow_rate'):
                try:
                    _parity_k = None
                    _parity_c_mid = None
                    _parity_p_mid = None
                    _spot_px = self._safe_float(analysis_data.get('current_price'))
                    if _spot_px and _spot_px > 0 and calls_list and puts_list:
                        _atm_c_ref = min(
                            (r for r in calls_list if self._safe_float(r.get('strike')) is not None),
                            key=lambda r: abs(float(r.get('strike')) - _spot_px),
                            default=None,
                        )
                        if _atm_c_ref is not None:
                            _parity_k = float(_atm_c_ref.get('strike'))
                            _atm_p_ref = next(
                                (r for r in puts_list if self._safe_float(r.get('strike')) is not None and abs(float(r.get('strike')) - _parity_k) < 1e-4),
                                None,
                            )
                            def _mid_or_mark(row):
                                if not isinstance(row, dict):
                                    return None
                                b_v = self._safe_float(row.get('bid'))
                                a_v = self._safe_float(row.get('ask'))
                                if b_v is not None and a_v is not None and b_v > 0 and a_v >= b_v:
                                    return (b_v + a_v) / 2.0
                                mk = self._safe_float(row.get('markPrice', row.get('mark_price', row.get('lastPrice'))))
                                return mk if mk is not None and mk > 0 else None
                            _parity_c_mid = _mid_or_mark(_atm_c_ref)
                            _parity_p_mid = _mid_or_mark(_atm_p_ref)
                    # R2-H02: Only pass discrete_dividends to parity borrow estimator when schedule is confirmed or non-empty
                    _parity_discrete_divs = (
                        discrete_dividends
                        if (dividend_input_context.get('complete_schedule_confirmed') or bool(discrete_dividends))
                        else None
                    )
                    borrow_rate_context = self.fetcher.get_borrow_rate(
                        ticker,
                        spot=_spot_px,
                        strike=_parity_k,
                        call_mid=_parity_c_mid,
                        put_mid=_parity_p_mid,
                        risk_free_rate=float(pricing_rate_decimal or 0.0),
                        time_to_expiration=float(time_to_expiration_years or 0.0),
                        dividend_yield=float(dividend_yield or 0.0),
                        discrete_dividends=_parity_discrete_divs,
                    ) or borrow_rate_context
                    br_dec = borrow_rate_context.get('borrow_rate_decimal', borrow_rate_context.get('borrow_rate'))
                    if isinstance(br_dec, (int, float)) and not isinstance(br_dec, bool) and math.isfinite(float(br_dec)) and 0.0 <= float(br_dec) <= 2.0:
                        borrow_rate = float(br_dec)
                    borrow_rate_context['borrow_rate'] = borrow_rate
                    borrow_rate_context['borrow_rate_decimal'] = borrow_rate
                except Exception as br_exc:
                    logger.debug("Borrow rate lookup skipped for %s: %s", ticker, br_exc)
            self.analysis_results['borrow_rate_context'] = borrow_rate_context
            analysis_data['borrow_rate'] = borrow_rate

            # 模塊2: 公允值 / 遠期理論價（含借券費率 carry，W-03）
            analysis_date_str = analysis_data.get('analysis_date')
            days_to_expiration = analysis_data.get('days_to_expiration')  # 從 data_fetcher 獲取交易日數
            fv_calc = FairValueCalculator()
            fv_result = fv_calc.calculate(
                stock_price=analysis_data['current_price'],
                risk_free_rate=pricing_rate_decimal * 100,
                expiration_date=analysis_data.get('expiration_date', analysis_date_str),
                expected_dividend=(
                    sum(amount * math.exp(pricing_rate_decimal * (time_to_expiration_years - t))
                        for t, amount in discrete_dividends) if discrete_dividends else
                    analysis_data['current_price'] * math.exp(pricing_rate_decimal * time_to_expiration_years)
                    * (-math.expm1(-dividend_yield * time_to_expiration_years))
                ),
                calculation_date=analysis_date_str,
                days_to_expiration=days_to_expiration,
                calendar_days_to_expiration=calendar_days_to_expiration,
                trading_days_to_expiration=trading_days_to_expiration,
                time_to_expiration_years=time_to_expiration_years,
                day_count_basis='trading_days' if trading_calc else 'calendar_days',
                borrow_rate=borrow_rate,
            ) if pricing_rate_decimal is not None else None
            fv_result_dict = fv_result.to_dict() if fv_result else {'status': 'unavailable', 'reason': '期限利率不可用'}
            fv_result_dict['option_pricing_inputs'] = self.analysis_results['option_pricing_inputs']
            self.analysis_results['module2_fair_value'] = fv_result_dict
            logger.info("* 模塊2完成: 公允值計算 (borrow_rate=%.4f)", borrow_rate)
            
            # Legacy calculations use a strike only when the user supplied that
            # exact strike.  ATM remains a reference and is never substituted.
            requested_strike = self._safe_float(strike)
            selected_call = self._find_contract_by_strike(
                calls_list, preferred_strike=requested_strike,
            ) if requested_strike is not None and requested_strike > 0 else None
            selected_put = self._find_contract_by_strike(
                puts_list, preferred_strike=requested_strike,
            ) if requested_strike is not None and requested_strike > 0 else None
            if requested_strike is None:
                logger.info("  未指定行使價；ATM 僅供參考，舊式單行使價模組不作倉位計算")
            elif selected_call is None or selected_put is None:
                logger.warning("  用戶指定行使價未在期權鏈兩側同時找到；不改用 ATM")

            atm_call = selected_call or {}
            atm_put = selected_put or {}
            atm_strike = requested_strike if selected_call or selected_put else None
            if requested_strike is not None and (selected_call is None or selected_put is None):
                raise ValueError('requested strike is unavailable for both option rights')

            call_bid = self._safe_float(atm_call.get('bid')) or 0.0
            call_ask = self._safe_float(atm_call.get('ask')) or 0.0
            put_bid = self._safe_float(atm_put.get('bid')) or 0.0
            put_ask = self._safe_float(atm_put.get('ask')) or 0.0
            call_last_price_raw = self._safe_float(
                atm_call.get('lastPrice', atm_call.get('last_price'))
            ) or 0.0
            put_last_price_raw = self._safe_float(
                atm_put.get('lastPrice', atm_put.get('last_price'))
            ) or 0.0
            call_mid_price = (
                (call_bid + call_ask) / 2.0
                if call_bid > 0 and call_ask >= call_bid else 0.0
            )
            put_mid_price = (
                (put_bid + put_ask) / 2.0
                if put_bid > 0 and put_ask >= put_bid else 0.0
            )
            call_last_price = call_mid_price or call_last_price_raw or (
                self._safe_float(atm_call.get('markPrice', atm_call.get('mark_price'))) or 0.0
            )
            put_last_price = put_mid_price or put_last_price_raw or (
                self._safe_float(atm_put.get('markPrice', atm_put.get('mark_price'))) or 0.0
            )
            call_long_entry_premium = self._option_entry_premium(atm_call, 'buy') or 0.0
            call_short_entry_premium = self._option_entry_premium(atm_call, 'sell') or 0.0
            put_long_entry_premium = self._option_entry_premium(atm_put, 'buy') or 0.0
            put_short_entry_premium = self._option_entry_premium(atm_put, 'sell') or 0.0
            call_volume = self._safe_int(atm_call.get('volume'), default=0)
            call_open_interest = self._safe_int(atm_call.get('openInterest'), default=0)
            # 新增 Put 成交量和未平倉量 (Requirements: 2.1, 2.2)
            put_volume = self._safe_int(atm_put.get('volume'), default=0)
            put_open_interest = self._safe_int(atm_put.get('openInterest'), default=0)
            # Check user override first
            if hasattr(self, 'greeks_override') and self.greeks_override.get('delta') is not None:
                call_delta = self.greeks_override.get('delta')
            else:
                call_delta = atm_call.get('delta')

            if call_delta is not None:
                try:
                    call_delta = float(call_delta)
                except (TypeError, ValueError):
                    call_delta = None
            bid_ask_spread = max(0.0, call_ask - call_bid)
            strike_price = float(atm_strike) if atm_strike is not None else None
            default_stock_quantity = 1000
            option_multiplier = settings.OPTION_MULTIPLIER
            current_price = analysis_data['current_price']
            
            # 記錄行使價選擇信息（用於報告）
            if strike_price:
                diff = current_price - strike_price
                if abs(diff) < 2.5:
                    moneyness = "ATM（平價）"
                elif diff > 0:
                    moneyness = f"ITM（價內 ${diff:.2f}）"
                else:
                    moneyness = f"OTM（價外 ${-diff:.2f}）"
                
                selection_note = "選擇最接近當前股價的行使價"
                if strike is not None and strike > 0 and abs(strike_price - strike) < 0.01:
                    selection_note = "用戶指定行使價"

                self.analysis_results['strike_selection'] = {
                    'strike_price': strike_price,
                    'current_price': current_price,
                    'difference': diff,
                    'moneyness': moneyness,
                    'note': selection_note
                }
                logger.info(f"* 行使價選擇: ${strike_price:.2f} ({moneyness})")
                logger.info(f"  當前股價: ${current_price:.2f}")
            
            # ! 模塊3 已移至 Module 15 之後執行（需要使用期權理論價而非股票遠期價）
            # 原位置的 Module 3 調用已註釋，請參見 Module 19 之後的新實現
            
            # 模塊4: PE估值（使用真實 PE，優先 Forward PE）
            report_progress(4, "計算 PE 估值...", "Module 4: PE估值")
            try:
                eps = analysis_data.get('eps')
                # ✅ 優先使用 Forward PE（更準確），否則使用 TTM PE
                pe_multiple = analysis_data.get('forward_pe') or analysis_data.get('pe_ratio')
                
                # 如果沒有真實 PE，才使用默認值（並記錄警告）
                if not pe_multiple or pe_multiple <= 0:
                    pe_multiple = settings.PE_NORMAL
                    logger.warning(f"! 未獲取到真實 PE，使用默認值 {settings.PE_NORMAL}")
                
                if eps and pe_multiple and eps > 0 and pe_multiple > 0:
                    pe_calc = PEValuationCalculator()
                    pe_result = pe_calc.calculate(
                        eps=eps,
                        pe_multiple=pe_multiple,
                        current_price=current_price,
                        calculation_date=analysis_date_str
                    )
                    
                    # 添加 PEG 分析（如果有）
                    result_dict = pe_result.to_dict()
                    peg_ratio = analysis_data.get('peg_ratio')
                    if peg_ratio:
                        result_dict['peg_ratio'] = round(peg_ratio, 2)
                        # 使用 PEG 判斷估值
                        if peg_ratio < 1.0:
                            result_dict['peg_valuation'] = "低估（PEG < 1）"
                        elif peg_ratio < 2.0:
                            result_dict['peg_valuation'] = "合理（PEG 1-2）"
                        else:
                            result_dict['peg_valuation'] = "高估（PEG > 2）"
                    
                    self.analysis_results['module4_pe_valuation'] = result_dict
                    logger.info("* 模塊4完成: PE估值（使用真實 PE）")
            except Exception as exc:
                logger.warning("! 模塊4執行失敗: %s", exc)
            
            # 模塊5: 利率與PE關係（使用真實 PE + 行業分析）
            try:
                long_term_rate = analysis_data.get('risk_free_rate')
                # ✅ 優先使用 Forward PE
                current_pe = analysis_data.get('forward_pe') or analysis_data.get('pe_ratio')
                # 新增: 獲取行業信息用於行業PE範圍判斷
                sector = analysis_data.get('sector')
                
                if long_term_rate and current_pe and long_term_rate > 0 and current_pe > 0:
                    rate_pe_calc = RatePERelationCalculator()
                    # 新增: 傳遞 sector 參數進行行業PE範圍判斷
                    rate_pe_result = rate_pe_calc.calculate(
                        long_term_rate=long_term_rate,
                        current_pe=current_pe,
                        sector=sector,  # 新增: 行業參數
                        calculation_date=analysis_date_str
                    )
                    
                    # 添加 PEG 和行業分析（美國市場標準）
                    result_dict = rate_pe_result.to_dict()
                    peg_ratio = analysis_data.get('peg_ratio')
                    sector_raw = analysis_data.get('sector', 'Unknown')
                    
                    # 行業映射表：將 Finviz/Finnhub 返回的行業名稱映射到標準 GICS 分類
                    # 這樣可以處理不同 API 返回的不同行業名稱
                    sector_mapping = {
                        # Finviz 返回的行業 -> 標準分類
                        'Media': 'Communication Services',
                        'Internet Content & Information': 'Communication Services',
                        'Interactive Media & Services': 'Communication Services',
                        'Entertainment': 'Communication Services',
                        'Telecom Services': 'Communication Services',
                        'Software': 'Technology',
                        'Software - Infrastructure': 'Technology',
                        'Software - Application': 'Technology',
                        'Semiconductors': 'Technology',
                        'Semiconductor Equipment & Materials': 'Technology',
                        'Computer Hardware': 'Technology',
                        'Electronic Components': 'Technology',
                        'Information Technology Services': 'Technology',
                        'Consumer Electronics': 'Technology',
                        'Banks': 'Financials',
                        'Banks - Regional': 'Financials',
                        'Insurance': 'Financials',
                        'Asset Management': 'Financials',
                        'Financial Services': 'Financials',
                        'Credit Services': 'Financials',
                        'Capital Markets': 'Financials',
                        'Biotechnology': 'Healthcare',
                        'Drug Manufacturers': 'Healthcare',
                        'Medical Devices': 'Healthcare',
                        'Healthcare Plans': 'Healthcare',
                        'Retail - Cyclical': 'Consumer Discretionary',
                        'Auto Manufacturers': 'Consumer Discretionary',
                        'Restaurants': 'Consumer Discretionary',
                        'Apparel Retail': 'Consumer Discretionary',
                        'Consumer Cyclical': 'Consumer Discretionary',
                        'Beverages': 'Consumer Staples',
                        'Food Products': 'Consumer Staples',
                        'Household Products': 'Consumer Staples',
                        'Tobacco': 'Consumer Staples',
                        'Oil & Gas': 'Energy',
                        'Oil & Gas E&P': 'Energy',
                        'Oil & Gas Integrated': 'Energy',
                        'Aerospace & Defense': 'Industrials',
                        'Airlines': 'Industrials',
                        'Railroads': 'Industrials',
                        'Trucking': 'Industrials',
                        'REITs': 'Real Estate',
                        'Real Estate Services': 'Real Estate',
                        'Utilities - Regulated': 'Utilities',
                        'Utilities - Diversified': 'Utilities',
                        'Chemicals': 'Materials',
                        'Steel': 'Materials',
                        'Gold': 'Materials',
                    }
                    
                    # 嘗試映射行業，如果沒有映射則使用原始值
                    sector = sector_mapping.get(sector_raw, sector_raw)
                    
                    # 美國市場行業 PE 範圍（基於 GICS 標準分類）
                    sector_pe_ranges = {
                        'Technology': (25, 40),
                        'Communication Services': (15, 25),
                        'Consumer Discretionary': (20, 30),
                        'Consumer Staples': (18, 25),
                        'Healthcare': (20, 30),
                        'Financials': (10, 15),
                        'Industrials': (15, 25),
                        'Energy': (10, 20),
                        'Utilities': (15, 20),
                        'Real Estate': (20, 30),
                        'Materials': (12, 18),
                    }
                    
                    # 行業 PE 分析
                    if sector and sector in sector_pe_ranges:
                        pe_min, pe_max = sector_pe_ranges[sector]
                        # 顯示原始行業和映射後的標準分類
                        if sector_raw != sector:
                            result_dict['行業'] = f"{sector_raw} → {sector}"
                        else:
                            result_dict['行業'] = sector
                        result_dict['行業PE範圍'] = f"{pe_min}-{pe_max}"
                        
                        if current_pe < pe_min:
                            result_dict['行業比較'] = f"* PE {current_pe:.1f} 低於行業範圍（{pe_min}-{pe_max}）"
                        elif current_pe > pe_max:
                            result_dict['行業比較'] = f"! PE {current_pe:.1f} 高於行業範圍（{pe_min}-{pe_max}）"
                        else:
                            result_dict['行業比較'] = f"* PE {current_pe:.1f} 在行業範圍內（{pe_min}-{pe_max}）"
                    else:
                        result_dict['行業'] = sector_raw or 'Unknown'
                        result_dict['行業比較'] = f"無行業數據（{sector_raw} 未在映射表中）"
                        # 記錄未知行業，方便以後添加到映射表
                        if sector_raw and sector_raw != 'Unknown':
                            logger.warning(f"! 未知行業分類: '{sector_raw}'，請考慮添加到 sector_mapping")
                    
                    # PEG 分析（美國市場標準）
                    if peg_ratio:
                        result_dict['peg_ratio'] = round(peg_ratio, 2)
                        
                        if peg_ratio < 1.0:
                            peg_評估 = f"* PEG={peg_ratio:.1f}<1.0，估值吸引"
                        elif peg_ratio < 1.5:
                            peg_評估 = f"* PEG={peg_ratio:.1f}<1.5，估值合理"
                        elif peg_ratio < 2.0:
                            peg_評估 = f"! PEG={peg_ratio:.1f}<2.0，估值略高"
                        else:
                            peg_評估 = f"! PEG={peg_ratio:.1f}>2.0，估值偏高"
                        
                        result_dict['PEG評估'] = peg_評估
                    else:
                        result_dict['PEG評估'] = "無 PEG 數據"
                    
                    # 綜合評估（三層分析）
                    評估要點 = []
                    評估要點.append(f"利率基準 PE={result_dict['reasonable_pe']:.1f}")
                    
                    if '行業PE範圍' in result_dict:
                        評估要點.append(f"行業範圍={result_dict['行業PE範圍']}")
                    
                    if peg_ratio:
                        評估要點.append(f"PEG={peg_ratio:.1f}")
                    
                    result_dict['評估框架'] = " | ".join(評估要點)
                    result_dict['說明'] = (
                        "基於美國市場標準：1) 利率基準 PE（理論最低），"
                        "2) 行業平均 PE（同業比較），3) PEG 比率（增長調整）"
                    )
                    
                    self.analysis_results['module5_rate_pe_relation'] = result_dict
                    logger.info("* 模塊5完成: 利率與PE關係（含 PEG 綜合分析）")
            except Exception as exc:
                logger.warning("! 模塊5執行失敗: %s", exc)
            
            # 模塊6: 對沖量（支持 Delta 對沖；若無經驗證交割股數則回報 structured unavailable）
            try:
                hedge_calc = HedgeQuantityCalculator()
                _m6_shares = None
                _m6_chain = analysis_data.get('option_chain') or {}
                for _m6_side in ('calls', 'puts'):
                    _m6_rows = _m6_chain.get(_m6_side)
                    if hasattr(_m6_rows, 'to_dict'):
                        _m6_rows = _m6_rows.to_dict('records')
                    if isinstance(_m6_rows, list):
                        for _m6_row in _m6_rows:
                            if isinstance(_m6_row, dict) and _m6_row.get('underlying_shares_per_contract_status') == 'valid':
                                _m6_shares = _m6_row.get('underlying_shares_per_contract')
                                break
                    if _m6_shares is not None:
                        break
                if _m6_shares is None:
                    self.analysis_results['module6_hedge_quantity'] = {
                        'status': 'unavailable',
                        'reason': 'underlying_shares_per_contract_missing_from_provider',
                        'stock_quantity': default_stock_quantity,
                        'stock_price': current_price,
                        'calculation_date': analysis_date_str,
                    }
                    logger.info("* 模塊6跳過: IBKR 合約未提供已驗證的交割股數 (unavailable)")
                else:
                    # 基本對沖計算
                    hedge_result = hedge_calc.calculate(
                        stock_quantity=default_stock_quantity,
                        stock_price=current_price,
                        calculation_date=analysis_date_str,
                        underlying_shares_per_contract=_m6_shares,
                    )
                    hedge_result_dict = hedge_result.to_dict()
                    
                    # 新增: 如果有 Delta 值，計算 Delta 對沖
                    if call_delta is not None and call_delta > 0:
                        hedge_result_delta = hedge_calc.calculate_with_delta(
                            stock_quantity=default_stock_quantity,
                            stock_price=current_price,
                            option_delta=abs(call_delta),  # 使用絕對值
                            calculation_date=analysis_date_str,
                            underlying_shares_per_contract=_m6_shares,
                        )
                        hedge_result_dict['delta_hedge'] = {
                            'delta_used': round(abs(call_delta), 4),
                            'hedge_contracts': hedge_result_delta.hedge_contracts,
                            'coverage_percentage': round(hedge_result_delta.coverage_percentage, 2),
                            'note': f'使用 Delta={abs(call_delta):.4f} 計算對沖量'
                        }
                        logger.info(f"  Delta 對沖: {hedge_result_delta.hedge_contracts}張 (Delta={abs(call_delta):.4f})")
                    
                    self.analysis_results['module6_hedge_quantity'] = hedge_result_dict
                    logger.info("* 模塊6完成: 對沖量")
            except Exception as exc:
                logger.warning("! 模塊6執行失敗: %s", exc)
            
            # 模塊7-10: 單腿策略損益（支持多張合約和持倉期損益）
            # 使用 StrategyScenarioGenerator 為每個策略生成正確的場景
            # Requirements: 1.1, 1.2, 1.3, 1.4, 1.5
            
            # 默認合約數量（可從用戶輸入獲取）
            default_num_contracts = 1
            
            if strike_price and strike_price > 0:
                # 模塊7: Long Call
                # 場景: 下跌10%, 維持不變, 上漲10%, 上漲20%
                try:
                    if call_long_entry_premium > 0 and strike_price is not None:
                        long_call_calc = LongCallCalculator()
                        # 使用 StrategyScenarioGenerator 獲取正確的場景價格
                        long_call_scenarios = StrategyScenarioGenerator.get_scenario_prices('long_call', current_price)
                        # 基本損益計算（到期情境）
                        long_call_results = [
                            long_call_calc.calculate(
                                strike_price=strike_price,
                                option_premium=call_long_entry_premium,
                                stock_price_at_expiry=price,
                                calculation_date=analysis_date_str
                            ).to_dict()
                            for price in long_call_scenarios
                        ]
                        
                        # 新增: 多張合約損益計算
                        long_call_multi = long_call_calc.calculate_with_contracts(
                            strike_price=strike_price,
                            option_premium=call_long_entry_premium,
                            stock_price_at_expiry=current_price,
                            num_contracts=default_num_contracts,
                            calculation_date=analysis_date_str
                        )
                        
                        # 新增: 當前持倉損益（假設當前期權價格 = 市場價格）
                        long_call_current_pnl = long_call_calc.calculate_current_pnl(
                            strike_price=strike_price,
                            option_premium=call_long_entry_premium,
                            current_stock_price=current_price,
                            current_option_price=call_long_entry_premium,
                            num_contracts=default_num_contracts,
                            calculation_date=analysis_date_str
                        )
                        
                        self.analysis_results['module7_long_call'] = {
                            'scenarios': long_call_results,
                            'multi_contract': long_call_multi,
                            'current_pnl': long_call_current_pnl,
                            'entry_quote': {
                                'price_source': 'ask',
                                'premium_per_share': call_long_entry_premium,
                            },
                        }
                        logger.info("* 模塊7完成: Long Call 損益（含多合約和持倉期損益）")
                except Exception as exc:
                    logger.warning("! 模塊7執行失敗: %s", exc)
                
                # 模塊8: Long Put
                # 場景: 下跌20%, 下跌10%, 維持不變, 上漲10%
                try:
                    if put_long_entry_premium > 0 and strike_price is not None:
                        long_put_calc = LongPutCalculator()
                        # 使用 StrategyScenarioGenerator 獲取正確的場景價格
                        long_put_scenarios = StrategyScenarioGenerator.get_scenario_prices('long_put', current_price)
                        long_put_results = [
                            long_put_calc.calculate(
                                strike_price=strike_price,
                                option_premium=put_long_entry_premium,
                                stock_price_at_expiry=price,
                                calculation_date=analysis_date_str
                            ).to_dict()
                            for price in long_put_scenarios
                        ]
                        
                        # 新增: 多張合約損益計算
                        long_put_multi = long_put_calc.calculate_with_contracts(
                            strike_price=strike_price,
                            option_premium=put_long_entry_premium,
                            stock_price_at_expiry=current_price,
                            num_contracts=default_num_contracts,
                            calculation_date=analysis_date_str
                        )
                        
                        # 新增: 當前持倉損益
                        long_put_current_pnl = long_put_calc.calculate_current_pnl(
                            strike_price=strike_price,
                            option_premium=put_long_entry_premium,
                            current_stock_price=current_price,
                            current_option_price=put_long_entry_premium,
                            num_contracts=default_num_contracts,
                            calculation_date=analysis_date_str
                        )
                        
                        self.analysis_results['module8_long_put'] = {
                            'scenarios': long_put_results,
                            'multi_contract': long_put_multi,
                            'current_pnl': long_put_current_pnl,
                            'entry_quote': {
                                'price_source': 'ask',
                                'premium_per_share': put_long_entry_premium,
                            },
                        }
                        logger.info("* 模塊8完成: Long Put 損益（含多合約和持倉期損益）")
                except Exception as exc:
                    logger.warning("! 模塊8執行失敗: %s", exc)
                
                # 模塊9: Short Call
                # 場景: 維持不變, 上漲5%, 上漲10%, 上漲20%
                try:
                    if call_short_entry_premium > 0 and strike_price is not None:
                        short_call_calc = ShortCallCalculator()
                        # 使用 StrategyScenarioGenerator 獲取正確的場景價格
                        short_call_scenarios = StrategyScenarioGenerator.get_scenario_prices('short_call', current_price)
                        short_call_results = [
                            short_call_calc.calculate(
                                strike_price=strike_price,
                                option_premium=call_short_entry_premium,
                                stock_price_at_expiry=price,
                                calculation_date=analysis_date_str
                            ).to_dict()
                            for price in short_call_scenarios
                        ]
                        
                        # 新增: 多張合約損益計算
                        short_call_multi = short_call_calc.calculate_with_contracts(
                            strike_price=strike_price,
                            option_premium=call_short_entry_premium,
                            stock_price_at_expiry=current_price,
                            num_contracts=default_num_contracts,
                            calculation_date=analysis_date_str
                        )
                        
                        # 新增: 當前持倉損益
                        short_call_current_pnl = short_call_calc.calculate_current_pnl(
                            strike_price=strike_price,
                            option_premium=call_short_entry_premium,
                            current_stock_price=current_price,
                            current_option_price=call_short_entry_premium,
                            num_contracts=default_num_contracts,
                            calculation_date=analysis_date_str
                        )
                        
                        self.analysis_results['module9_short_call'] = {
                            'scenarios': short_call_results,
                            'multi_contract': short_call_multi,
                            'current_pnl': short_call_current_pnl,
                            'entry_quote': {
                                'price_source': 'bid',
                                'premium_per_share': call_short_entry_premium,
                            },
                        }
                        logger.info("* 模塊9完成: Short Call 損益（含多合約和持倉期損益）")
                except Exception as exc:
                    logger.warning("! 模塊9執行失敗: %s", exc)
                
                # 模塊10: Short Put
                # 場景: 下跌20%, 下跌10%, 下跌5%, 維持不變
                try:
                    if put_short_entry_premium > 0 and strike_price is not None:
                        short_put_calc = ShortPutCalculator()
                        # 使用 StrategyScenarioGenerator 獲取正確的場景價格
                        short_put_scenarios = StrategyScenarioGenerator.get_scenario_prices('short_put', current_price)
                        short_put_results = [
                            short_put_calc.calculate(
                                strike_price=strike_price,
                                option_premium=put_short_entry_premium,
                                stock_price_at_expiry=price,
                                calculation_date=analysis_date_str
                            ).to_dict()
                            for price in short_put_scenarios
                        ]
                        
                        # 新增: 多張合約損益計算
                        short_put_multi = short_put_calc.calculate_with_contracts(
                            strike_price=strike_price,
                            option_premium=put_short_entry_premium,
                            stock_price_at_expiry=current_price,
                            num_contracts=default_num_contracts,
                            calculation_date=analysis_date_str
                        )
                        
                        # 新增: 當前持倉損益
                        short_put_current_pnl = short_put_calc.calculate_current_pnl(
                            strike_price=strike_price,
                            option_premium=put_short_entry_premium,
                            current_stock_price=current_price,
                            current_option_price=put_short_entry_premium,
                            num_contracts=default_num_contracts,
                            calculation_date=analysis_date_str
                        )
                        
                        self.analysis_results['module10_short_put'] = {
                            'scenarios': short_put_results,
                            'multi_contract': short_put_multi,
                            'current_pnl': short_put_current_pnl,
                            'entry_quote': {
                                'price_source': 'bid',
                                'premium_per_share': put_short_entry_premium,
                            },
                        }
                        logger.info("* 模塊10完成: Short Put 損益（含多合約和持倉期損益）")
                except Exception as exc:
                    logger.warning("! 模塊10執行失敗: %s", exc)
            
            # 模塊11: 合成正股（支持股息調整）
            report_progress(11, "計算合成正股...", "Module 11: 合成正股")
            try:
                if strike_price and call_last_price >= 0 and put_last_price >= 0:
                    # 獲取無風險利率和到期時間
                    m11_risk_free_rate = pricing_rate_decimal
                    if m11_risk_free_rate is None:
                        raise ValueError('期限利率不可用，停止合成正股定價')
                    m11_time_to_expiration = time_to_expiration_years
                    
                    synthetic_calc = SyntheticStockCalculator()
                    
                    # 新增: 獲取股息收益率（從 Finviz/Yahoo Finance 降級獲取）
                    # 數據來源優先級: Finviz → Alpha Vantage → Massive API → Yahoo Finance
                    dividend_yield = analysis_data.get('dividend_yield', 0) or 0
                    
                    if dividend_yield and dividend_yield > 0:
                        # 使用股息收益率計算合成正股
                        logger.info(f"  使用股息收益率: {dividend_yield:.2f}%")
                        synthetic_result = synthetic_calc.calculate_with_dividend_yield(
                            strike_price=strike_price,
                            call_premium=call_last_price,
                            put_premium=put_last_price,
                            current_stock_price=current_price,
                            risk_free_rate=m11_risk_free_rate,
                            time_to_expiration=m11_time_to_expiration,
                            dividend_yield=dividend_yield,  # 新增: 股息收益率
                            calculation_date=analysis_date_str
                        )
                    else:
                        # 無股息數據，使用基本計算
                        logger.info("  無股息數據，使用基本計算")
                        synthetic_result = synthetic_calc.calculate(
                            strike_price=strike_price,
                            call_premium=call_last_price,
                            put_premium=put_last_price,
                            current_stock_price=current_price,
                            risk_free_rate=m11_risk_free_rate,
                            time_to_expiration=m11_time_to_expiration,
                            calculation_date=analysis_date_str
                        )
                    
                    result_dict = synthetic_result.to_dict()
                    result_dict['dividend_yield_used'] = dividend_yield if dividend_yield else 0
                    result_dict['data_source'] = 'Finviz/Yahoo Finance (降級模式)'
                    
                    self.analysis_results['module11_synthetic_stock'] = result_dict
                    logger.info("* 模塊11完成: 合成正股（含股息調整）")
            except Exception as exc:
                logger.warning("! 模塊11執行失敗: %s", exc)
            
            # 模塊12: 年息收益率（Covered Call 策略）
            # 計算賣出 Call 期權的年化收益率
            try:
                if (
                    strike_price and strike_price > 0 and current_price and current_price > 0
                    and calendar_days_to_expiration > 0 and time_to_expiration_years > 0
                ):
                    if call_bid <= 0:
                        self.analysis_results['module12_annual_yield'] = {
                            'status': 'skipped',
                            'reason': '缺少有效賣方買價（bid），不以 mid、mark 或 last 冒充可成交進場價',
                            'entry_price_source': None,
                            'calendar_days_to_expiration': int(calendar_days_to_expiration),
                            'trading_days_to_expiration': int(trading_days_to_expiration),
                            'day_count_basis': 'calendar_days',
                        }
                        logger.warning("! 模塊12跳過：缺少有效賣方買價（bid）")
                    else:
                        module12_result = AnnualYieldCalculator.calculate_covered_call_metrics(
                            stock_price=current_price,
                            strike_price=strike_price,
                            bid=call_bid,
                            calendar_days_to_expiration=calendar_days_to_expiration,
                            trading_days_to_expiration=trading_days_to_expiration,
                            time_to_expiration_years=time_to_expiration_years,
                        )
                        module12_result['bid'] = call_bid
                        module12_result['ask'] = call_ask
                        module12_result['calculation_date'] = analysis_date_str
                        self.analysis_results['module12_annual_yield'] = module12_result
                        logger.info(
                            "* 模塊12完成：賣方買價年化權利金率 %.2f%%",
                            module12_result['annualized_return'],
                        )
                else:
                    # 數據不足，記錄跳過原因
                    self.analysis_results['module12_annual_yield'] = {
                        'status': 'skipped',
                        'reason': (
                            f'數據不足或到期日不足以年化: strike={strike_price}, '
                            f'premium={call_last_price}, calendar_days={calendar_days_to_expiration}'
                        )
                    }
                    logger.warning("! 模塊12跳過: 數據不足")
            except Exception as exc:
                logger.warning("! 模塊12執行失敗: %s", exc)
                self.analysis_results['module12_annual_yield'] = {
                    'status': 'error',
                    'reason': str(exc)
                }
            
            # 模塊13: 倉位分析（增強版 - 包含 Finviz 數據和 Call/Put 分離）
            # Requirements: 2.1, 2.2, 2.3 - 分別顯示 Call 和 Put 的成交量和未平倉量
            try:
                if call_volume >= 0 and call_open_interest >= 0:
                    price_change_pct = 0.0
                    stock_open = analysis_data.get('stock_open')
                    if stock_open and stock_open > 0:
                        price_change_pct = ((current_price - stock_open) / stock_open) * 100
                    
                    # 計算總成交量和總未平倉量
                    total_volume = call_volume + put_volume
                    total_open_interest = call_open_interest + put_open_interest
                    
                    position_calc = PositionAnalysisCalculator()
                    position_result = position_calc.calculate(
                        volume=total_volume,
                        open_interest=total_open_interest,
                        price_change=price_change_pct,
                        calculation_date=analysis_date_str,
                        # 傳遞 Call/Put 分離數據 (Requirements: 2.1, 2.2)
                        call_volume=call_volume if call_volume > 0 else None,
                        call_open_interest=call_open_interest if call_open_interest > 0 else None,
                        put_volume=put_volume if put_volume > 0 else None,
                        put_open_interest=put_open_interest if put_open_interest > 0 else None
                    )
                    
                    result_dict = position_result.to_dict()
                    
                    # ✅ 添加 Finviz 所有權結構數據
                    insider_own = analysis_data.get('insider_own')
                    inst_own = analysis_data.get('inst_own')
                    short_float = analysis_data.get('short_float')
                    avg_volume = analysis_data.get('avg_volume')
                    
                    if insider_own is not None:
                        result_dict['insider_ownership'] = round(insider_own, 2)
                        if insider_own > 10:
                            result_dict['insider_note'] = "⚠️ 內部人持股高（>10%），可能有重大消息"
                        elif insider_own > 5:
                            result_dict['insider_note'] = "✓ 內部人持股正常（5-10%）"
                        else:
                            result_dict['insider_note'] = "內部人持股低（<5%）"
                    
                    if inst_own is not None:
                        result_dict['institutional_ownership'] = round(inst_own, 2)
                        if inst_own > 70:
                            result_dict['inst_note'] = "✓ 機構持股高（>70%），股票穩定"
                        elif inst_own > 40:
                            result_dict['inst_note'] = "✓ 機構持股正常（40-70%）"
                        else:
                            result_dict['inst_note'] = "⚠️ 機構持股低（<40%），流動性可能較差"
                    
                    if short_float is not None:
                        result_dict['short_float'] = round(short_float, 2)
                        if short_float > 10:
                            result_dict['short_note'] = "⚠️ 做空比例高（>10%），可能有軋空風險"
                        elif short_float > 5:
                            result_dict['short_note'] = "做空比例中等（5-10%）"
                        else:
                            result_dict['short_note'] = "✓ 做空比例低（<5%）"
                    
                    # 拆分股票量比與期權活躍度，避免把不同維度的成交量混成同一個指標
                    stock_volume = analysis_data.get('volume')
                    stock_volume_ratio = None
                    if avg_volume and avg_volume > 0:
                        if stock_volume is not None:
                            stock_volume_ratio = stock_volume / avg_volume
                            result_dict['stock_volume_vs_avg'] = round(stock_volume_ratio, 2)
                            if stock_volume == 0:
                                result_dict['stock_volume_note'] = "股票成交量為 0，可能為非交易時段或資料未更新"
                            elif stock_volume_ratio > 2.0:
                                result_dict['stock_volume_note'] = "⚠️ 股票成交量異常放大（>2倍平均）"
                            elif stock_volume_ratio > 1.5:
                                result_dict['stock_volume_note'] = "股票成交量放大（1.5-2倍平均）"
                            elif stock_volume_ratio < 0.5:
                                result_dict['stock_volume_note'] = "⚠️ 股票成交量萎縮（<0.5倍平均）"
                            else:
                                result_dict['stock_volume_note'] = "✓ 股票成交量正常"
                        else:
                            result_dict['stock_volume_note'] = "股票成交量數據不可用"
                    else:
                        result_dict['stock_volume_note'] = "缺少股票平均成交量，無法計算股票量比"

                    option_volume_ratio = None
                    if total_open_interest > 0:
                        option_volume_ratio = total_volume / total_open_interest
                        result_dict['option_volume_vs_oi'] = round(option_volume_ratio, 2)
                        if total_volume == 0:
                            result_dict['option_volume_note'] = "期權成交量為 0，可能為非交易時段或流動性偏低"
                        elif option_volume_ratio >= 1.0:
                            result_dict['option_volume_note'] = "⚠️ 期權成交量接近或超過未平倉量，可能有大量新倉或換倉"
                        elif option_volume_ratio >= 0.5:
                            result_dict['option_volume_note'] = "期權成交活躍度偏高"
                        else:
                            result_dict['option_volume_note'] = "✓ 期權成交活躍度正常"
                    elif total_volume > 0:
                        result_dict['option_volume_note'] = "缺少期權未平倉量，無法判斷活躍度"
                    else:
                        result_dict['option_volume_note'] = "期權成交量/未平倉量數據不可用"

                    # 向後兼容保留舊欄位，但明確只代表股票量比
                    if stock_volume_ratio is not None:
                        result_dict['volume_vs_avg'] = round(stock_volume_ratio, 2)
                        result_dict['volume_note'] = result_dict.get('stock_volume_note')
                    
                    self.analysis_results['module13_position_analysis'] = result_dict
                    logger.info("✓ 模塊13完成: 倉位分析（含所有權結構）")
            except Exception as exc:
                logger.warning("⚠ 模塊13執行失敗: %s", exc)
            
            # Refresh monitoring once the selected option's Greeks and IV are available.
            report_progress(14, "計算監察崗位...", "Module 14: 監察崗位")
            try:
                # ✅ 確保 Delta 有值 (默認 0.5 ATM)
                delta_value = call_delta
                
                vix_value = analysis_data.get('vix')
                if vix_value is None:
                    logger.warning("! VIX unavailable; Module 14 monitoring is unavailable")

                atr_value = analysis_data.get('atr')
                if not atr_value or atr_value <= 0:
                    stock_high = analysis_data.get('stock_high')
                    stock_low = analysis_data.get('stock_low')
                    if stock_high is not None and stock_low is not None:
                        atr_value = max(0.0, float(stock_high) - float(stock_low))
                        logger.info(f"  ATR from high-low range: {atr_value:.2f}")
                    else:
                        atr_value = None
                        logger.info("  ATR unavailable")
                else:
                    logger.info(f"  ATR from provider: {atr_value:.2f}")

                
                # 寬鬆的執行條件
                if (
                    delta_value is not None and vix_value is not None and
                    atr_value is not None and call_volume is not None and
                    call_open_interest is not None
                ):
                    monitoring_calc = MonitoringPostsCalculator()
                    monitoring_result = monitoring_calc.calculate(
                        stock_price=current_price,
                        option_premium=call_last_price,
                        iv=analysis_data['implied_volatility'],
                        delta=delta_value,
                        open_interest=call_open_interest,
                        volume=call_volume,
                        bid_ask_spread=bid_ask_spread,
                        atr=atr_value,  # ✅ 使用 Finviz ATR
                        vix=vix_value,
                        dividend_date=analysis_data.get('ex_dividend_date', ''),
                        earnings_date=analysis_data.get('next_earnings_date', ''),
                        expiration_date=analysis_data.get('expiration_date', ''),
                        calculation_date=analysis_date_str
                    )
                    
                    result_dict = monitoring_result.to_dict()
                    
                    self.analysis_results['module14_monitoring_posts'] = result_dict
                    logger.info("* 模塊14完成: 12監察崗位")
                else:
                    logger.warning("! 模塊14跳過: 缺少成交量或持倉量數據")
            except Exception as exc:
                logger.warning("! 模塊14執行失敗: %s", exc)
            
            # ========== 新增模塊 (Module 15-19) ==========
            report_progress(15, "計算期權定價與 Greeks...", "Module 15-19: 期權定價")
            logger.info("\n→ 運行新增模塊 (Module 15-19)...")
            
            # 準備新模塊所需的共同參數
            # 📍 FIX: DataFetcher 返回的是百分比形式,需轉換為小數
            risk_free_rate = pricing_rate_decimal

            logger.info(
                "  時間計算: 以到期交易時段收市時間計算 ACT/365 (calendar=%s, trading_sessions=%s, T=%.8f年)",
                calendar_days_to_expiration,
                trading_days_to_expiration,
                time_to_expiration_years,
            )
            
            volatility_raw = analysis_data.get('implied_volatility')
            volatility_numeric = self._safe_float(volatility_raw)
            volatility_estimate = (
                volatility_numeric / 100.0
                if volatility_numeric is not None and volatility_numeric > 0
                else None
            )
            
            # IV 來源追蹤變量（初始使用 Market IV）
            atm_iv_available = False
            iv_source = "Market IV (initial)"
            
            # Reuse pre-computed OPRA-validated borrow_rate (W-03)
            vol_display = f"{volatility_estimate:.4f}" if volatility_estimate is not None else "unavailable"
            logger.info(f"共同參數: risk_free_rate={risk_free_rate}, "
                       f"time_to_expiration={time_to_expiration_years:.4f}年, "
                       f"volatility={vol_display}, borrow_rate={borrow_rate:.4f}")
            
            # 模塊15: Black-Scholes 期權定價（優先使用 API，失敗時降級到自主計算）
            try:
                if strike_price and strike_price > 0 and volatility_estimate is not None:
                    # 嘗試從 API 獲取理論價格
                    api_call_price = None
                    api_put_price = None
                    data_source = "API"
                    
                    try:
                        # 方案1: 使用 DataFetcher 真實簽名分別查詢 Call / Put 理論價 (H-09)
                        api_call_result = self.fetcher.get_option_theoretical_price(
                            ticker=ticker,
                            strike=strike_price,
                            expiration=analysis_data.get('expiration_date'),
                            option_type='C',
                            stock_price=current_price,
                            volatility=volatility_estimate,
                            risk_free_rate=risk_free_rate,
                        )
                        api_put_result = self.fetcher.get_option_theoretical_price(
                            ticker=ticker,
                            strike=strike_price,
                            expiration=analysis_data.get('expiration_date'),
                            option_type='P',
                            stock_price=current_price,
                            volatility=volatility_estimate,
                            risk_free_rate=risk_free_rate,
                        )
                        api_call_price = api_call_result.get('theoretical_price') if isinstance(api_call_result, dict) else None
                        api_put_price = api_put_result.get('theoretical_price') if isinstance(api_put_result, dict) else None
                        if api_call_price and api_call_price > 0 and api_put_price and api_put_price > 0:
                            logger.info("  使用 API 提供的理論價格")
                        else:
                            api_call_price = None
                            api_put_price = None
                    except Exception as e:
                        logger.debug(f"  API 獲取失敗: {e}，降級到自主計算")
                    
                    # 方案2: 如果 API 失敗或數據無效，使用自主計算
                    if not api_call_price or not api_put_price:
                        is_index = ticker.upper() in ['SPX', 'XSP', 'VIX', 'NDX', 'RUT', 'DJX']
                        if is_index:
                            logger.info(f"  使用自主計算 (Black-Scholes 模型 - 指數期權)")
                            data_source = "Self-Calculated (Black-Scholes)"
                            bs_calc = BlackScholesCalculator()
                            
                            bs_call_result = bs_calc.calculate_option_price(
                                stock_price=current_price, strike_price=strike_price,
                                risk_free_rate=risk_free_rate, time_to_expiration=time_to_expiration_years,
                                volatility=volatility_estimate, option_type='call',
                                dividend_yield=0.0 if discrete_dividends else dividend_yield,
                                discrete_dividends=discrete_dividends,
                                borrow_rate=borrow_rate,
                            )
                            bs_put_result = bs_calc.calculate_option_price(
                                stock_price=current_price, strike_price=strike_price,
                                risk_free_rate=risk_free_rate, time_to_expiration=time_to_expiration_years,
                                volatility=volatility_estimate, option_type='put',
                                dividend_yield=0.0 if discrete_dividends else dividend_yield,
                                discrete_dividends=discrete_dividends,
                                borrow_rate=borrow_rate,
                            )
                            call_dict = bs_call_result.to_dict()
                            put_dict = bs_put_result.to_dict()
                        else:
                            logger.info(f"  使用自主計算 (BAW 美式定價模型 - 美股期權)")
                            data_source = "Self-Calculated (American/BAW)"
                            try:
                                from calculation_layer.american_option_pricer import AmericanOptionPricer
                                am_calc = AmericanOptionPricer()
                                am_call_result = am_calc.calculate_american_price(
                                    stock_price=current_price, strike_price=strike_price,
                                    risk_free_rate=risk_free_rate, time_to_expiration=time_to_expiration_years,
                                    volatility=volatility_estimate, option_type='call',
                                    dividend_yield=0.0 if discrete_dividends else dividend_yield,
                                    discrete_dividends=discrete_dividends,
                                    borrow_rate=borrow_rate,
                                )
                                am_put_result = am_calc.calculate_american_price(
                                    stock_price=current_price, strike_price=strike_price,
                                    risk_free_rate=risk_free_rate, time_to_expiration=time_to_expiration_years,
                                    volatility=volatility_estimate, option_type='put',
                                    dividend_yield=0.0 if discrete_dividends else dividend_yield,
                                    discrete_dividends=discrete_dividends,
                                    borrow_rate=borrow_rate,
                                )
                                call_dict = {
                                    'option_price': round(am_call_result.american_price, 4),
                                    'intrinsic_value': round(max(0.0, current_price - strike_price), 4),
                                    'time_value': round(max(0.0, am_call_result.american_price - max(0.0, current_price - strike_price)), 4),
                                    'early_exercise_premium': round(am_call_result.early_exercise_premium, 4),
                                    'european_price': round(am_call_result.european_price, 4),
                                    'model_used': am_call_result.model_used
                                }
                                put_dict = {
                                    'option_price': round(am_put_result.american_price, 4),
                                    'intrinsic_value': round(max(0.0, strike_price - current_price), 4),
                                    'time_value': round(max(0.0, am_put_result.american_price - max(0.0, strike_price - current_price)), 4),
                                    'early_exercise_premium': round(am_put_result.early_exercise_premium, 4),
                                    'european_price': round(am_put_result.european_price, 4),
                                    'model_used': am_put_result.model_used
                                }
                            except ImportError as e:
                                logger.warning(f"美式模型加載失敗: {e}，回退到 Black-Scholes")
                                data_source = "Self-Calculated (Black-Scholes Fallback)"
                                bs_calc = BlackScholesCalculator()
                                bs_call_result = bs_calc.calculate_option_price(
                                    stock_price=current_price, strike_price=strike_price,
                                    risk_free_rate=risk_free_rate, time_to_expiration=time_to_expiration_years,
                                    volatility=volatility_estimate, option_type='call',
                                    dividend_yield=0.0 if discrete_dividends else dividend_yield,
                                    discrete_dividends=discrete_dividends,
                                    borrow_rate=borrow_rate,
                                )
                                bs_put_result = bs_calc.calculate_option_price(
                                    stock_price=current_price, strike_price=strike_price,
                                    risk_free_rate=risk_free_rate, time_to_expiration=time_to_expiration_years,
                                    volatility=volatility_estimate, option_type='put',
                                    dividend_yield=0.0 if discrete_dividends else dividend_yield,
                                    discrete_dividends=discrete_dividends,
                                    borrow_rate=borrow_rate,
                                )
                                call_dict = bs_call_result.to_dict()
                                put_dict = bs_put_result.to_dict()
                        
                        self.analysis_results['module15_black_scholes'] = {
                            'call': call_dict,
                            'put': put_dict,
                            'parameters': {
                                'stock_price': current_price,
                                'strike_price': strike_price,
                                'risk_free_rate': risk_free_rate,
                                'time_to_expiration': time_to_expiration_years,
                                'volatility': volatility_estimate,
                                'dividend_yield': dividend_yield  # US-1 Task 2.4.4: 包含股息信息
                            },
                            'data_source': data_source,
                            'dividend_adjusted': dividend_yield > 0  # US-1 Task 2.4.4: 標識是否使用股息調整
                        }
                        logger.info(f"* 模塊15完成: Black-Scholes 定價 (Call=${call_dict['option_price']:.2f}, Put=${put_dict['option_price']:.2f}) [{data_source}]")
                    else:
                        # 使用 API 數據
                        self.analysis_results['module15_black_scholes'] = {
                            'call': {
                                'option_price': api_call_price,
                                'stock_price': current_price,
                                'strike_price': strike_price,
                                'model': 'Black-Scholes',
                                'dividend_yield': dividend_yield,  # US-1 Task 2.4.4: 包含股息信息
                                'dividend_adjusted': dividend_yield > 0
                            },
                            'put': {
                                'option_price': api_put_price,
                                'stock_price': current_price,
                                'strike_price': strike_price,
                                'model': 'Black-Scholes',
                                'dividend_yield': dividend_yield,  # US-1 Task 2.4.4: 包含股息信息
                                'dividend_adjusted': dividend_yield > 0
                            },
                            'parameters': {
                                'stock_price': current_price,
                                'strike_price': strike_price,
                                'risk_free_rate': risk_free_rate,
                                'time_to_expiration': time_to_expiration_years,
                                'volatility': volatility_estimate,
                                'dividend_yield': dividend_yield  # US-1 Task 2.4.4: 包含股息信息
                            },
                            'data_source': data_source,
                            'dividend_adjusted': dividend_yield > 0  # US-1 Task 2.4.4: 標識是否使用股息調整
                        }
                        logger.info(f"* 模塊15完成: Black-Scholes 定價 (Call=${api_call_price:.2f}, Put=${api_put_price:.2f}) [{data_source}]")
            except Exception as exc:
                logger.warning("! 模塊15執行失敗: %s", exc)
            
            # 模塊16: Greeks 計算（優先使用 API，失敗時降級到自主計算）
            try:
                if strike_price and strike_price > 0:
                    # 嘗試從 API 獲取 Greeks
                    api_call_greeks = None
                    api_put_greeks = None
                    data_source = "API"
                    
                    try:
                        # 方案1: 嘗試從 API 獲取 Call Greeks
                        api_call_greeks = self.fetcher.get_option_greeks(
                            ticker=ticker,
                            strike=strike_price,
                            expiration=analysis_data.get('expiration_date'),
                            option_type='C',
                            stock_price=current_price,
                            iv=volatility_estimate
                        )
                        
                        # 嘗試從 API 獲取 Put Greeks
                        api_put_greeks = self.fetcher.get_option_greeks(
                            ticker=ticker,
                            strike=strike_price,
                            expiration=analysis_data.get('expiration_date'),
                            option_type='P',
                            stock_price=current_price,
                            iv=volatility_estimate
                        )
                        
                        # 檢查 API 數據是否有效（至少要有 Delta）
                        if api_call_greeks and api_call_greeks.get('delta') is not None and \
                           api_put_greeks and api_put_greeks.get('delta') is not None:
                            if any(quote.get('greeks_source') == 'local_calculator_fallback'
                                   for quote in (api_call_greeks, api_put_greeks)):
                                data_source = 'IBKR quotes with local CRR Greeks'
                            logger.info("  Greeks 來源 %s", data_source)
                        else:
                            api_call_greeks = None
                            api_put_greeks = None
                    except Exception as e:
                        logger.debug(f"  API 獲取失敗: {e}，降級到自主計算")
                    
                    # 方案2: 如果 API 失敗或數據無效，使用自主計算
                    if not api_call_greeks or not api_put_greeks:
                        logger.info(f"  使用自主計算 (Greeks 公式)")
                        data_source = "Self-Calculated"
                        greeks_calc = GreeksCalculator()
                        
                        # 計算 Call Greeks
                        call_greeks = greeks_calc.calculate_all_greeks(
                            stock_price=current_price,
                            strike_price=strike_price,
                            risk_free_rate=risk_free_rate,
                            time_to_expiration=time_to_expiration_years,
                            volatility=volatility_estimate,
                            option_type='call',
                            dividend_yield=dividend_yield,
                            discrete_dividends=discrete_dividends,
                            is_american=(not is_index),
                            borrow_rate=borrow_rate,
                        )
                        
                        # 計算 Put Greeks
                        put_greeks = greeks_calc.calculate_all_greeks(
                            stock_price=current_price,
                            strike_price=strike_price,
                            risk_free_rate=risk_free_rate,
                            time_to_expiration=time_to_expiration_years,
                            volatility=volatility_estimate,
                            option_type='put',
                            dividend_yield=dividend_yield,
                            discrete_dividends=discrete_dividends,
                            is_american=(not is_index),
                            borrow_rate=borrow_rate,
                        )
                        
                        self.analysis_results['module16_greeks'] = {
                            'call': call_greeks.to_dict(),
                            'put': put_greeks.to_dict(),
                            'data_source': data_source
                        }
                        logger.info(f"* 模塊16完成: Greeks 計算 (Call Delta={call_greeks.delta:.4f}, Gamma={call_greeks.gamma:.6f}) [{data_source}]")
                    else:
                        # 使用 API 數據，並補算二階跨階 Greeks (Vanna/Volga/Charm) 與 N(d2) (W-08)
                        try:
                            if volatility_estimate and volatility_estimate > 0 and time_to_expiration_years > 0:
                                _g_enrich = GreeksCalculator()
                                for _s_key, _g_dict in (('call', api_call_greeks), ('put', api_put_greeks)):
                                    if not isinstance(_g_dict, dict):
                                        continue
                                    _local_g = _g_enrich.calculate_all_greeks(
                                        stock_price=current_price,
                                        strike_price=strike_price,
                                        risk_free_rate=risk_free_rate,
                                        time_to_expiration=time_to_expiration_years,
                                        volatility=volatility_estimate,
                                        option_type=_s_key,
                                        dividend_yield=dividend_yield,
                                        discrete_dividends=discrete_dividends,
                                        is_american=(not is_index),
                                        borrow_rate=borrow_rate,
                                    ).to_dict()
                                    for _extra_k in ('vanna', 'volga', 'charm', 'risk_neutral_itm_probability'):
                                        if _g_dict.get(_extra_k) is None and _local_g.get(_extra_k) is not None:
                                            _g_dict[_extra_k] = _local_g[_extra_k]
                        except Exception as _enrich_exc:
                            logger.debug("API Greeks 2nd-order enrichment skipped: %s", _enrich_exc)
                        self.analysis_results['module16_greeks'] = {
                            'call': api_call_greeks,
                            'put': api_put_greeks,
                            'data_source': data_source
                        }
                        logger.info(f"* 模塊16完成: Greeks 計算 (Call Delta={api_call_greeks.get('delta', 0):.4f}) [{data_source}]")
            except Exception as exc:
                logger.warning("! 模塊16執行失敗: %s", exc)
            
            # Module 16 Override Injection (H-24 / H-06: preserve call >= 0 and put <= 0 via parity)
            if hasattr(self, 'greeks_override') and isinstance(self.greeks_override, dict):
                greeks_res = self.analysis_results.get('module16_greeks', {})
                if greeks_res:
                    overridden_keys = []
                    override_side = str(self.greeks_override.get('option_type') or self.greeks_override.get('side') or '').strip().lower()
                    override_side = {'c': 'call', 'p': 'put'}.get(override_side, override_side)
                    for side_key in ('call', 'put'):
                        if override_side in ('call', 'put') and side_key != override_side:
                            continue
                        if side_key in greeks_res and isinstance(greeks_res[side_key], dict):
                            for k, v in self.greeks_override.items():
                                if k in ('option_type', 'side') or v is None:
                                    continue
                                if k == 'delta' and override_side not in ('call', 'put'):
                                    val_f = float(v)
                                    if side_key == 'call':
                                        greeks_res[side_key][k] = val_f + 1.0 if val_f < 0 else val_f
                                    else:
                                        greeks_res[side_key][k] = val_f - 1.0 if val_f >= 0 else val_f
                                else:
                                    greeks_res[side_key][k] = v
                                overridden_keys.append(k)
                    if overridden_keys:
                        logger.info(f"* Greeks Override Applied: {list(set(overridden_keys))}")
            
            # 模塊17: 隱含波動率計算
            # 優先使用期權鏈提供的 IV
            # 原因：Newton-Raphson 在市場價格與理論價差距大時會失敗
            try:
                if strike_price and strike_price > 0:
                    call_chain_iv = self._option_iv_decimal(atm_call, allow_unitless_legacy=True)
                    put_chain_iv = self._option_iv_decimal(atm_put, allow_unitless_legacy=True)
                    
                    iv_results = {}
                    use_chain_iv = False
                    
                    # 如果期權鏈有提供 IV，直接使用
                    if call_chain_iv is not None:
                        iv_results['call'] = {
                            'implied_volatility': call_chain_iv,
                            'converged': True,
                            'iterations': 0,
                            'market_price': call_last_price,
                            'source': 'IBKR ATM IV (直接提供)',
                            'note': '使用 IBKR 提供的 IV，基於市場買賣價計算'
                        }
                        use_chain_iv = True
                        logger.info(f"  Call IV: {decimal_field_to_percent(call_chain_iv):.2f}% (IBKR 直接提供)")
                    
                    if put_chain_iv is not None:
                        iv_results['put'] = {
                            'implied_volatility': put_chain_iv,
                            'converged': True,
                            'iterations': 0,
                            'market_price': put_last_price,
                            'source': 'IBKR ATM IV (直接提供)',
                            'note': '使用 IBKR 提供的 IV，基於市場買賣價計算'
                        }
                        use_chain_iv = True
                        logger.info(f"  Put IV: {decimal_field_to_percent(put_chain_iv):.2f}% (IBKR 直接提供)")
                    
                    # 如果期權鏈沒有提供 IV，使用 Market IV（從 Finnhub 獲取）
                    if not use_chain_iv:
                        # 使用 Market IV 作為備選（已經在 volatility_estimate 中）
                        market_iv = volatility_estimate  # 這是從 Finnhub 獲取的 Market IV
                        
                        if market_iv and market_iv > 0:
                            logger.info(f"  期權鏈未提供 IV，使用 Market IV: {market_iv*100:.2f}%")
                            iv_results['call'] = {
                                'implied_volatility': market_iv,
                                'converged': True,
                                'iterations': 0,
                                'market_price': call_last_price,
                                'source': 'Market IV (Finnhub)',
                                'note': '使用 Finnhub 提供的 Market IV，因為期權鏈未提供 IV'
                            }
                            use_chain_iv = True  # 標記為已獲取 IV
                            
                            if put_last_price > 0:
                                iv_results['put'] = {
                                    'implied_volatility': market_iv,
                                    'converged': True,
                                    'iterations': 0,
                                    'market_price': put_last_price,
                                    'source': 'Market IV (Finnhub)',
                                    'note': '使用 Finnhub 提供的 Market IV'
                                }
                        else:
                            # 最後備選：嘗試 Newton-Raphson 計算
                            logger.info("  Market IV 不可用，嘗試 Newton-Raphson 計算...")
                            iv_calc = ImpliedVolatilityCalculator()
                            
                            call_iv_result = iv_calc.calculate_implied_volatility(
                                market_price=call_last_price,
                                stock_price=current_price,
                                strike_price=strike_price,
                                risk_free_rate=risk_free_rate,
                                time_to_expiration=time_to_expiration_years,
                                option_type='call',
                                dividend_yield=dividend_yield,
                                discrete_dividends=discrete_dividends,
                                option_style='european' if is_index else 'american',
                                borrow_rate=borrow_rate,
                            )
                            
                            iv_results['call'] = call_iv_result.to_dict()
                            iv_results['call']['source'] = '自行計算 (Newton-Raphson)'
                            
                            if put_last_price > 0:
                                put_iv_result = iv_calc.calculate_implied_volatility(
                                    market_price=put_last_price,
                                    stock_price=current_price,
                                    strike_price=strike_price,
                                    risk_free_rate=risk_free_rate,
                                    time_to_expiration=time_to_expiration_years,
                                    option_type='put',
                                    dividend_yield=dividend_yield,
                                    discrete_dividends=discrete_dividends,
                                    option_style='european' if is_index else 'american',
                                    borrow_rate=borrow_rate,
                                )
                                iv_results['put'] = put_iv_result.to_dict()
                                iv_results['put']['source'] = '自行計算 (Newton-Raphson)'
                    
                    self.analysis_results['module17_implied_volatility'] = iv_results
                    
                    # 判斷 IV 是否成功獲取（期權鏈 IV 或自行計算）
                    call_iv_converged = iv_results.get('call', {}).get('converged', False)
                    call_iv_value = iv_results.get('call', {}).get('implied_volatility', 0)
                    iv_source_type = iv_results.get('call', {}).get('source', 'unknown')
                    
                    if call_iv_converged and call_iv_value > 0:
                        logger.info(f"* 模塊17完成: 隱含波動率計算 (Call IV={call_iv_value*100:.2f}%, 來源: {iv_source_type})")
                        
                        # ========== 核心修復: 更新 volatility_estimate 為 ATM IV ==========
                        # Requirements 1.1, 6.2: Module 17 成功後更新 volatility_estimate
                        atm_iv = call_iv_value  # 從 Module 17 提取 ATM IV
                        
                        # ★ 核心修復：更新 volatility_estimate 為 ATM IV
                        volatility_estimate = atm_iv
                        atm_iv_available = True
                        iv_source = "ATM IV (Module 17)"
                        
                        # 記錄 ATM IV 與 Market IV 的差異百分比
                        iv_diff_pct = (
                            abs(atm_iv * 100 - volatility_raw) / volatility_raw * 100
                            if volatility_raw is not None and volatility_raw > 0 else None
                        )
                        logger.info(f"  ★ volatility_estimate 已更新為 ATM IV: {atm_iv*100:.2f}%")
                        logger.info("    原始 Market IV: %s", f"{volatility_raw:.2f}%" if volatility_raw is not None else "unavailable")
                        logger.info("    差異: %s", f"{iv_diff_pct:.1f}%" if iv_diff_pct is not None else "unavailable")
                        
                        # ========== Requirements 5.1: IV 差異警告邏輯 ==========
                        # 如果 ATM IV 與 Market IV 差異超過 20%，記錄警告日誌並添加 iv_warning 字段
                        iv_warning = None
                        if iv_diff_pct is not None and iv_diff_pct > 20:
                            iv_warning = f"ATM IV ({atm_iv*100:.2f}%) 與 Market IV ({volatility_raw:.2f}%) 差異 {iv_diff_pct:.1f}%，超過 20% 閾值"
                            logger.warning(f"  ⚠️ IV 差異警告: {iv_warning}")
                            logger.warning(f"    可能原因: 數據源問題、市場異常波動或波動率微笑/偏斜")
                        
                        # 將 IV 警告添加到 analysis_results 中
                        self.analysis_results['iv_warning'] = iv_warning
                        self.analysis_results['iv_comparison'] = {
                            'market_iv': round(volatility_raw, 2) if volatility_raw is not None else None,
                            'atm_iv': round(atm_iv * 100, 2),
                            'difference_pct': round(iv_diff_pct, 1) if iv_diff_pct is not None else None,
                            'warning_threshold': 20,
                            'has_warning': iv_diff_pct is not None and iv_diff_pct > 20
                        }
                        # ========== IV 差異警告邏輯結束 ==========
                        
                        # ========== ATM IV 集成: 更新 Module 15 使用 ATM IV ==========
                        # Requirements 3.1, 3.2, 3.3: 使用 ATM IV 優先計算期權理論價格
                        logger.info(f"\n→ ATM IV 集成: 使用 ATM IV ({atm_iv*100:.2f}%) 更新 Module 15 計算...")
                        
                        try:
                            is_index = ticker.upper() in ['SPX', 'XSP', 'VIX', 'NDX', 'RUT', 'DJX']
                            if is_index:
                                bs_calc_atm = BlackScholesCalculator()
                                _atm_div_yield = 0.0 if discrete_dividends else dividend_yield
                                bs_call_atm = bs_calc_atm.calculate_option_price_with_atm_iv(
                                    stock_price=current_price, strike_price=strike_price,
                                    risk_free_rate=risk_free_rate, time_to_expiration=time_to_expiration_years,
                                    market_iv=volatility_estimate, atm_iv=atm_iv, option_type='call',
                                    dividend_yield=_atm_div_yield,
                                    discrete_dividends=discrete_dividends,
                                )
                                bs_put_atm = bs_calc_atm.calculate_option_price_with_atm_iv(
                                    stock_price=current_price, strike_price=strike_price,
                                    risk_free_rate=risk_free_rate, time_to_expiration=time_to_expiration_years,
                                    market_iv=volatility_estimate, atm_iv=atm_iv, option_type='put',
                                    dividend_yield=_atm_div_yield,
                                    discrete_dividends=discrete_dividends,
                                )
                                call_atm_dict = bs_call_atm.to_dict()
                                put_atm_dict = bs_put_atm.to_dict()
                                option_price_c = bs_call_atm.option_price
                                option_price_p = bs_put_atm.option_price
                                iv_source_c = bs_call_atm.iv_source
                                iv_source_p = bs_put_atm.iv_source
                            else:
                                from calculation_layer.american_option_pricer import AmericanOptionPricer
                                am_calc = AmericanOptionPricer()
                                _atm_div_yield = 0.0 if discrete_dividends else dividend_yield
                                am_call_atm = am_calc.calculate_american_price(
                                    stock_price=current_price, strike_price=strike_price,
                                    risk_free_rate=risk_free_rate, time_to_expiration=time_to_expiration_years,
                                    volatility=atm_iv, option_type='call',
                                    dividend_yield=_atm_div_yield,
                                    discrete_dividends=discrete_dividends,
                                    borrow_rate=borrow_rate,
                                )
                                am_put_atm = am_calc.calculate_american_price(
                                    stock_price=current_price, strike_price=strike_price,
                                    risk_free_rate=risk_free_rate, time_to_expiration=time_to_expiration_years,
                                    volatility=atm_iv, option_type='put',
                                    dividend_yield=_atm_div_yield,
                                    discrete_dividends=discrete_dividends,
                                    borrow_rate=borrow_rate,
                                )
                                call_atm_dict = {
                                    'option_price': round(am_call_atm.american_price, 4),
                                    'intrinsic_value': round(max(0.0, current_price - strike_price), 4),
                                    'time_value': round(max(0.0, am_call_atm.american_price - max(0.0, current_price - strike_price)), 4),
                                    'early_exercise_premium': round(am_call_atm.early_exercise_premium, 4),
                                    'european_price': round(am_call_atm.european_price, 4),
                                    'model_used': am_call_atm.model_used,
                                    'iv_source': 'Module 17 (ATM Call IV)'
                                }
                                put_atm_dict = {
                                    'option_price': round(am_put_atm.american_price, 4),
                                    'intrinsic_value': round(max(0.0, strike_price - current_price), 4),
                                    'time_value': round(max(0.0, am_put_atm.american_price - max(0.0, strike_price - current_price)), 4),
                                    'early_exercise_premium': round(am_put_atm.early_exercise_premium, 4),
                                    'european_price': round(am_put_atm.european_price, 4),
                                    'model_used': am_put_atm.model_used,
                                    'iv_source': 'Module 17 (ATM Call IV)'
                                }
                                option_price_c = am_call_atm.american_price
                                option_price_p = am_put_atm.american_price
                                iv_source_c = 'Module 17 (ATM Call IV)'
                                iv_source_p = 'Module 17 (ATM Call IV)'
                            
                            # 更新 Module 15 結果，添加 ATM IV 信息
                            if 'module15_black_scholes' in self.analysis_results:
                                self.analysis_results['module15_black_scholes']['call_atm_iv'] = call_atm_dict
                                self.analysis_results['module15_black_scholes']['put_atm_iv'] = put_atm_dict
                                self.analysis_results['module15_black_scholes']['atm_iv_used'] = round(atm_iv, 4)
                                self.analysis_results['module15_black_scholes']['atm_iv_source'] = 'Module 17 (ATM Call IV)'
                                
                                # 更新主要的 call/put 結果為 ATM IV 版本
                                self.analysis_results['module15_black_scholes']['call'] = call_atm_dict
                                self.analysis_results['module15_black_scholes']['put'] = put_atm_dict
                            
                            logger.info(f"  * ATM IV 更新完成:")
                            logger.info(f"    Call 理論價: ${option_price_c:.2f} (IV來源: {iv_source_c})")
                            logger.info(f"    Put 理論價: ${option_price_p:.2f} (IV來源: {iv_source_p})")
                        except Exception as atm_exc:
                            logger.warning(f"! ATM IV 更新失敗: {atm_exc}，保留原始 Module 15 結果")
                        # ========== ATM IV 集成結束 ==========
                        
                        # ========== Module 16 ATM IV 更新: 使用 ATM IV 重新計算 Greeks ==========
                        # Requirements 2.1, 2.3: 使用 ATM IV 更新 Greeks 計算並添加 IV 來源標記
                        try:
                            logger.info(f"\n→ Module 16 ATM IV 更新: 使用 ATM IV ({atm_iv*100:.2f}%) 重新計算 Greeks...")
                            
                            greeks_calc_atm = GreeksCalculator()
                            
                            # 使用 ATM IV 重新計算 Call Greeks (R2-H02: 透傳 borrow_rate)
                            call_greeks_atm = greeks_calc_atm.calculate_all_greeks(
                                stock_price=current_price,
                                strike_price=strike_price,
                                risk_free_rate=risk_free_rate,
                                time_to_expiration=time_to_expiration_years,
                                volatility=atm_iv,  # 使用 ATM IV
                                option_type='call',
                                dividend_yield=dividend_yield,
                                discrete_dividends=discrete_dividends,
                                is_american=(not is_index),
                                borrow_rate=borrow_rate,
                            )
                            
                            # 使用 ATM IV 重新計算 Put Greeks (R2-H02: 透傳 borrow_rate)
                            put_greeks_atm = greeks_calc_atm.calculate_all_greeks(
                                stock_price=current_price,
                                strike_price=strike_price,
                                risk_free_rate=risk_free_rate,
                                time_to_expiration=time_to_expiration_years,
                                volatility=atm_iv,  # 使用 ATM IV
                                option_type='put',
                                dividend_yield=dividend_yield,
                                discrete_dividends=discrete_dividends,
                                is_american=(not is_index),
                                borrow_rate=borrow_rate,
                            )
                            
                            # 更新 Module 16 結果，添加 IV 來源標記
                            if 'module16_greeks' in self.analysis_results:
                                self.analysis_results['module16_greeks']['call'] = call_greeks_atm.to_dict()
                                self.analysis_results['module16_greeks']['put'] = put_greeks_atm.to_dict()
                                self.analysis_results['module16_greeks']['iv_source'] = iv_source
                                self.analysis_results['module16_greeks']['iv_used'] = round(atm_iv, 6)
                                self.analysis_results['module16_greeks']['iv_used_pct'] = round(atm_iv * 100, 2)
                                self.analysis_results['module16_greeks']['market_iv'] = round(volatility_raw / 100, 6) if volatility_raw is not None else None
                                self.analysis_results['module16_greeks']['market_iv_pct'] = round(volatility_raw, 2) if volatility_raw is not None else None
                                self.analysis_results['module16_greeks']['data_source'] = 'Self-Calculated (ATM IV)'
                            
                            logger.info(f"  * Module 16 ATM IV 更新完成:")
                            logger.info(f"    Call Delta: {call_greeks_atm.delta:.4f}, Gamma: {call_greeks_atm.gamma:.6f}")
                            logger.info(f"    Put Delta: {put_greeks_atm.delta:.4f}, Gamma: {put_greeks_atm.gamma:.6f}")
                            logger.info(f"    IV 來源: {iv_source}, IV 使用: {atm_iv*100:.2f}%")
                        except Exception as m16_exc:
                            logger.warning(f"! Module 16 ATM IV 更新失敗: {m16_exc}，保留原始結果")
                            # 即使更新失敗，也添加 IV 來源標記（使用原始 Market IV）
                            if 'module16_greeks' in self.analysis_results:
                                self.analysis_results['module16_greeks']['iv_source'] = "Market IV (ATM IV update failed)"
                                self.analysis_results['module16_greeks']['iv_used'] = round(volatility_estimate, 6)
                                self.analysis_results['module16_greeks']['iv_used_pct'] = round(volatility_estimate * 100, 2)
                        # ========== Module 16 ATM IV 更新結束 ==========
                        
                        # ========== Module 1 ATM IV 更新: 使用 ATM IV 重新計算支持/阻力位 ==========
                        # 優先使用 Module 17 計算的 ATM IV，而非 Yahoo Finance 的市場 IV
                        try:
                            atm_iv_pct = atm_iv * 100  # 轉換為百分比格式
                            market_iv_pct = analysis_data['implied_volatility']
                            
                            # 只有當 ATM IV 與市場 IV 差異超過 10% 時才更新
                            iv_diff_pct = abs(atm_iv_pct - market_iv_pct) / market_iv_pct * 100 if market_iv_pct > 0 else 0
                            
                            if iv_diff_pct > 10:
                                logger.info(f"\n→ Module 1 ATM IV 更新: ATM IV ({atm_iv_pct:.2f}%) vs 市場 IV ({market_iv_pct:.2f}%), 差異 {iv_diff_pct:.1f}%")
                                
                                # 使用 ATM IV 重新計算多信心度支持/阻力位
                                sr_results_multi_atm = sr_calc.calculate_multi_confidence(
                                    stock_price=analysis_data['current_price'],
                                    implied_volatility=atm_iv_pct,  # 使用 ATM IV
                                    days_to_expiration=int(days_to_expiration),
                                    confidence_levels=['68%', '80%', '90%', '95%', '99%'],
                                    time_to_expiration_years=time_to_expiration_years,
                                )
                                
                                # 使用 ATM IV 重新計算單一信心度 (90%)
                                sr_result_single_atm = sr_calc.calculate(
                                    stock_price=analysis_data['current_price'],
                                    implied_volatility=atm_iv_pct,  # 使用 ATM IV
                                    days_to_expiration=int(days_to_expiration),
                                    z_score=1.645,
                                    time_to_expiration_years=time_to_expiration_years,
                                )
                                
                                # 更新 Module 1 結果
                                self.analysis_results['module1_support_resistance_multi'] = self._attach_day_count_context(
                                    sr_results_multi_atm,
                                    analysis_data,
                                )
                                self.analysis_results['module1_support_resistance'] = self._attach_day_count_context(
                                    sr_result_single_atm.to_dict(),
                                    analysis_data,
                                )
                                
                                # 添加 IV 來源標記
                                self.analysis_results['module1_support_resistance']['iv_source'] = 'ATM IV (Module 17)'
                                self.analysis_results['module1_support_resistance']['market_iv'] = market_iv_pct
                                self.analysis_results['module1_support_resistance']['atm_iv'] = atm_iv_pct
                                
                                logger.info(f"  * Module 1 已更新: 使用 ATM IV ({atm_iv_pct:.2f}%) 替代市場 IV ({market_iv_pct:.2f}%)")
                                logger.info(f"    90% 信心度區間: ${sr_result_single_atm.support_level:.2f} - ${sr_result_single_atm.resistance_level:.2f}")
                            else:
                                logger.info(f"  Module 1 保持不變: ATM IV ({atm_iv_pct:.2f}%) 與市場 IV ({market_iv_pct:.2f}%) 差異小於 10%")
                        except Exception as m1_exc:
                            logger.warning(f"! Module 1 ATM IV 更新失敗: {m1_exc}，保留原始結果")
                        # ========== Module 1 ATM IV 更新結束 ==========
                        
                    else:
                        # Requirements 1.2: Module 17 不收斂時的回退邏輯
                        atm_iv_available = False
                        iv_source = "Market IV (fallback)"
                        logger.warning(f"! 模塊17: Call IV 未收斂 ({call_iv_result.iterations}次迭代)")
                        logger.warning("  保持使用 Market IV: %s", f"{volatility_raw:.2f}%" if volatility_raw is not None else "unavailable")
                        
                        # Requirements 2.3: 在 Module 16 結果中添加 IV 來源標記（回退情況）
                        if 'module16_greeks' in self.analysis_results:
                            self.analysis_results['module16_greeks']['iv_source'] = iv_source
                            self.analysis_results['module16_greeks']['iv_used'] = round(volatility_estimate, 6)
                            self.analysis_results['module16_greeks']['iv_used_pct'] = round(volatility_estimate * 100, 2)
            except Exception as exc:
                # Module 17 執行失敗時也設置回退狀態
                atm_iv_available = False
                iv_source = "Market IV (fallback - Module 17 error)"
                logger.warning("! 模塊17執行失敗: %s", exc)
                
                # Requirements 2.3: 在 Module 16 結果中添加 IV 來源標記（錯誤情況）
                if 'module16_greeks' in self.analysis_results:
                    self.analysis_results['module16_greeks']['iv_source'] = iv_source
                    self.analysis_results['module16_greeks']['iv_used'] = round(volatility_estimate, 6)
                    self.analysis_results['module16_greeks']['iv_used_pct'] = round(volatility_estimate * 100, 2)
            
            module16_greeks = self.analysis_results.get('module16_greeks', {})
            module17_iv = self.analysis_results.get('module17_implied_volatility', {})
            if isinstance(atm_call, dict):
                self._merge_option_contract_metrics(
                    atm_call,
                    module16_greeks.get('call'),
                    module17_iv.get('call'),
                )
            if isinstance(atm_put, dict):
                self._merge_option_contract_metrics(
                    atm_put,
                    module16_greeks.get('put'),
                    module17_iv.get('put'),
                )

            analysis_data['expiration_date'] = self._normalize_expiration_text(
                analysis_data.get('expiration_date')
            )
            if volatility_estimate is not None:
                analysis_data['implied_volatility'] = volatility_estimate * 100

            if call_volume >= 0 and call_open_interest >= 0:
                try:
                    refreshed_vix = analysis_data.get('vix')
                    if refreshed_vix is None:
                        refreshed_vix = None

                    refreshed_atr = analysis_data.get('atr')
                    if not refreshed_atr or refreshed_atr <= 0:
                        stock_high = analysis_data.get('stock_high')
                        stock_low = analysis_data.get('stock_low')
                        if stock_high is not None and stock_low is not None:
                            refreshed_atr = max(0.0, float(stock_high) - float(stock_low))
                        else:
                            refreshed_atr = None

                    refreshed_delta = atm_call.get('delta') if isinstance(atm_call, dict) else None
                    if refreshed_delta is None:
                        refreshed_delta = call_delta

                    if refreshed_vix is None or refreshed_atr is None or refreshed_delta is None:
                        raise ValueError('monitoring_inputs_unavailable')
                    hv_pct = self._safe_float(
                        ((self.analysis_results.get('module18_historical_volatility') or {}).get('iv_hv_comparison') or {}).get('historical_volatility_percent')
                    )
                    monitoring_result = MonitoringPostsCalculator().calculate(
                        stock_price=current_price,
                        option_premium=call_last_price,
                        iv=analysis_data.get('implied_volatility'),
                        delta=refreshed_delta,
                        position_side='long',
                        open_interest=call_open_interest,
                        volume=call_volume,
                        bid_ask_spread=bid_ask_spread,
                        atr=refreshed_atr,
                        vix=refreshed_vix,
                        dividend_date=analysis_data.get('ex_dividend_date', ''),
                        earnings_date=analysis_data.get('next_earnings_date', ''),
                        expiration_date=analysis_data.get('expiration_date', ''),
                        calculation_date=analysis_date_str,
                        historical_volatility=hv_pct,
                    )
                    self.analysis_results['module14_monitoring_posts'] = monitoring_result.to_dict()
                    logger.info("  Module 14 refreshed with Module 16/17 Delta/IV")
                except Exception as exc:
                    logger.warning("  Module 14 refresh failed: %s", exc)

            # 模塊18: 歷史波動率計算 + IV Rank/Percentile（增強版）
            try:
                # 嘗試獲取歷史價格數據
                historical_data = analysis_data.get('historical_data')
                if historical_data is not None and len(historical_data) > 30:
                    hv_calc = HistoricalVolatilityCalculator()
                    
                    # 計算多個窗口期的歷史波動率
                    hv_results = hv_calc.calculate_multiple_windows(
                        historical_data,
                        windows=[10, 20, 30]
                    )
                    
                    # Fix 11: 如果有 IBKR 提供的即時 HV，覆蓋 30 天的延遲計算結果
                    ibkr_hv_pct = analysis_data.get('stock_info', {}).get('historical_volatility')
                    if ibkr_hv_pct and 30 in hv_results:
                        logger.info(f"  Fix 11 ✅ 取代自算數據，使用 IBKR Tick 104 即時 30 天 HV: {ibkr_hv_pct:.2f}%")
                        hv_results[30].historical_volatility = ibkr_hv_pct / 100.0  # 內部以小數儲存
                        hv_results[30].calculation_date += " (IBKR Tick 104)"
                    
                    # W-02: Compute 5-min intraday RV / Bipower Variation (when 5m bars available from IBKR/fetcher)
                    intraday_rv_bv = None
                    try:
                        _ibkr_c = getattr(self.fetcher, 'ibkr_client', None)
                        _bars_5m = None
                        if _ibkr_c is not None and hasattr(_ibkr_c, 'is_connected') and _ibkr_c.is_connected():
                            _bars_5m = _ibkr_c.get_historical_data(ticker, period='1mo', interval='5m')
                        elif analysis_data.get('intraday_5m_bars') is not None:
                            _bars_5m = analysis_data.get('intraday_5m_bars')
                        if _bars_5m is not None and len(_bars_5m) >= 20:
                            intraday_rv_bv = hv_calc.calculate_intraday_rv_bv(_bars_5m)
                    except Exception as _rv_exc:
                        logger.debug("M18 5m intraday RV/BV skipped: %s", _rv_exc)

                    # 使用 30 天 HV 與 IV 比較
                    hv_30 = hv_results.get(30)
                    if hv_30 and volatility_estimate:
                        iv_hv_ratio = hv_calc.calculate_iv_hv_ratio(
                            implied_volatility=volatility_estimate,
                            historical_volatility=hv_30.historical_volatility
                        )
                        
                        result_dict = {
                            'hv_results': {k: v.to_dict() for k, v in hv_results.items()},
                            'iv_hv_comparison': iv_hv_ratio.to_dict(),
                            **({'intraday_rv_bv': intraday_rv_bv} if isinstance(intraday_rv_bv, dict) else {}),
                        }
                        
                        # ★ Requirements 3.1, 3.2, 3.3: 添加 IV 來源追蹤到 iv_hv_comparison
                        result_dict['iv_hv_comparison']['iv_source'] = iv_source
                        result_dict['iv_hv_comparison']['iv_used'] = round(volatility_estimate, 6)
                        result_dict['iv_hv_comparison']['iv_used_pct'] = round(volatility_estimate * 100, 2)
                        
                        # ✅ 新增: IV Rank 和 IV Percentile 計算（如果有足夠的歷史數據）
                        # 需要至少 200 天數據（約 10 個月），理想是 252 天（1年）
                        # Requirements 7.1: 使用 ATM IV 而非 Market IV 計算 IV Rank
                        if len(historical_data) >= 200:
                            logger.info("  計算 IV Rank 和 IV Percentile (52週基準)...")
                            
                            # 嘗試獲取歷史IV數據（如果data_fetcher支持）
                            try:
                                historical_iv = self.fetcher.get_historical_iv(ticker, days=252)
                                
                                # 接受至少 200 天的數據
                                if historical_iv is not None and len(historical_iv) >= 200:
                                    # Requirements 7.1: 優先使用 ATM IV（來自 Module 17）
                                    # 如果 ATM IV 不可用，則使用 Market IV 作為備選
                                    atm_iv_for_rank = None
                                    iv_source_for_rank = 'Market IV'
                                    
                                    # 嘗試從 Module 17 結果獲取 ATM IV
                                    if 'module17_implied_volatility' in self.analysis_results:
                                        m17_result = self.analysis_results['module17_implied_volatility']
                                        if m17_result.get('call', {}).get('converged', False):
                                            atm_iv_for_rank = m17_result['call'].get('implied_volatility')
                                            iv_source_for_rank = 'ATM IV (Module 17)'
                                            logger.info(f"  使用 ATM IV ({atm_iv_for_rank*100:.2f}%) 計算 IV Rank")
                                            
                                            # ======================================================================
                                            # 修正: IV 差異過大時更新全局數據並重跑關鍵模塊 (Module 1)
                                            # ======================================================================
                                            current_iv_pct = atm_iv_for_rank * 100
                                            original_iv = analysis_data.get('implied_volatility', 0)
                                            
                                            # 如果新舊 IV 差異超過 10% (絕對值)，則更新並重跑
                                            if original_iv > 0 and abs(current_iv_pct - original_iv) / original_iv > 0.1:
                                                logger.warning(f"  ! 發現 IV 差異顯著: API IV={original_iv:.2f}% vs ATM IV={current_iv_pct:.2f}%")
                                                logger.warning(f"  ! 更新全局 IV 並重跑 Module 1 (支持/阻力位)...")
                                                
                                                # 1. 更新全局數據
                                                analysis_data['implied_volatility'] = current_iv_pct
                                                volatility_estimate = current_iv_pct / 100.0  # 轉換: 28.0% → 0.28
                                                logger.info(f"  ★ volatility_estimate 已更新為 ATM IV: {volatility_estimate*100:.2f}% (小數格式: {volatility_estimate:.4f})")
                                                
                                                # 2. 重跑 Module 1
                                                try:
                                                    sr_calc = SupportResistanceCalculator()
                                                    days = self._safe_int(analysis_data.get('days_to_expiration'), default=0)
                                                    # 多信心度
                                                    sr_results_multi = sr_calc.calculate_multi_confidence(
                                                        stock_price=analysis_data['current_price'],
                                                        implied_volatility=current_iv_pct,
                                                        days_to_expiration=int(days),
                                                        confidence_levels=['68%', '80%', '90%', '95%', '99%'],
                                                        time_to_expiration_years=time_to_expiration_years,
                                                    )
                                                    self.analysis_results['module1_support_resistance_multi'] = self._attach_day_count_context(
                                                        sr_results_multi,
                                                        analysis_data,
                                                    )
                                                    
                                                    # 單一信心度 (90%)
                                                    is_cal = not getattr(self.fetcher, 'trading_days_calc', None)
                                                    sr_result_single = sr_calc.calculate(
                                                        stock_price=analysis_data['current_price'],
                                                        implied_volatility=current_iv_pct,
                                                        days_to_expiration=int(days),
                                                        z_score=1.645,
                                                        is_calendar_days=is_cal,
                                                        time_to_expiration_years=time_to_expiration_years,
                                                    )
                                                    self.analysis_results['module1_support_resistance'] = self._attach_day_count_context(
                                                        sr_result_single.to_dict(),
                                                        analysis_data,
                                                    )
                                                    logger.info("  ✓ Module 1 重跑完成 (使用更新後的 IV)")
                                                except Exception as re_err:
                                                    logger.warning(f"  ! Module 1 重跑失敗: {re_err}")
                                            # ======================================================================
                                    
                                    # 如果 ATM IV 不可用，使用 Market IV
                                    if atm_iv_for_rank is None:
                                        atm_iv_for_rank = volatility_estimate
                                        iv_source_for_rank = 'Market IV (備選)'
                                        logger.info(f"  ATM IV 不可用，使用 Market IV ({atm_iv_for_rank*100:.2f}%) 計算 IV Rank")
                                    
                                    # 計算 IV Rank
                                    iv_rank = hv_calc.calculate_iv_rank(
                                        current_iv=atm_iv_for_rank,
                                        historical_iv_series=historical_iv
                                    )
                                    
                                    # 計算 IV Percentile
                                    iv_percentile = hv_calc.calculate_iv_percentile(
                                        current_iv=atm_iv_for_rank,
                                        historical_iv_series=historical_iv
                                    )
                                    
                                    # 🔧 BUG-18-04 Fix: 處理 None 返回值
                                    if iv_rank is None or iv_percentile is None:
                                        logger.warning(f"  ! IV Rank/Percentile 計算失敗，跳過 IV 分析")
                                        result_dict['iv_rank'] = None
                                        result_dict['iv_percentile'] = None
                                        result_dict['iv_recommendation'] = "無法計算（數據不足）"
                                        result_dict['note'] = 'IV Rank/Percentile 計算失敗'
                                        result_dict['historical_iv'] = historical_iv
                                    else:
                                        # 計算 IV 範圍
                                        iv_min = float(historical_iv.min())
                                        iv_max = float(historical_iv.max())
                                        
                                        # Requirements 7.2: IV Rank 為 0% 時的數據驗證
                                        iv_rank_validation = {
                                            'is_valid': True,
                                            'warnings': []
                                        }
                                        
                                        if iv_rank == 0.0:
                                            # 檢查當前 IV 是否真的等於歷史最低
                                            if abs(atm_iv_for_rank - iv_min) > 0.001:
                                                iv_rank_validation['is_valid'] = False
                                                iv_rank_validation['warnings'].append(
                                                    f"IV Rank 為 0% 但當前 IV ({atm_iv_for_rank*100:.2f}%) 不等於歷史最低 ({iv_min*100:.2f}%)"
                                                )
                                            # 檢查歷史數據是否有足夠變化
                                            if iv_max - iv_min < 0.01:  # 歷史範圍小於 1%
                                                iv_rank_validation['is_valid'] = False
                                                iv_rank_validation['warnings'].append(
                                                    f"歷史 IV 範圍過小 ({iv_min*100:.2f}% - {iv_max*100:.2f}%)，數據可能不準確"
                                                )
                                            logger.warning(f"  ! IV Rank 為 0%，進行數據驗證...")
                                            for warning in iv_rank_validation['warnings']:
                                                logger.warning(f"    {warning}")
                                        
                                        # 獲取交易建議
                                        iv_recommendation = hv_calc.get_iv_recommendation(iv_rank, iv_percentile)
                                        
                                        result_dict['iv_rank'] = iv_rank
                                        result_dict['iv_percentile'] = iv_percentile
                                        result_dict['iv_recommendation'] = iv_recommendation
                                        result_dict['note'] = '基於252個交易日(52週)的歷史IV數據'
                                        # 修復 (2025-12-07): 保存 historical_iv 供 Module 23 使用
                                        result_dict['historical_iv'] = historical_iv
                                        
                                        # Requirements 7.1, 7.3: 記錄 IV 來源和歷史範圍
                                        result_dict['iv_rank_details'] = {
                                            'current_iv': round(atm_iv_for_rank, 6),
                                            'current_iv_percent': round(atm_iv_for_rank * 100, 2),
                                            'iv_source': iv_source_for_rank,
                                            'historical_iv_min': round(iv_min, 6),
                                            'historical_iv_max': round(iv_max, 6),
                                            'historical_iv_min_percent': round(iv_min * 100, 2),
                                            'historical_iv_max_percent': round(iv_max * 100, 2),
                                            'historical_data_points': len(historical_iv),
                                            'validation': iv_rank_validation
                                        }
                                    
                                    logger.info(f"  IV Rank: {iv_rank:.2f}%, IV Percentile: {iv_percentile:.2f}%")
                                    logger.info(f"  IV 來源: {iv_source_for_rank}, 當前 IV: {atm_iv_for_rank*100:.2f}%")
                                    logger.info(f"  歷史 IV 範圍: {iv_min*100:.2f}% - {iv_max*100:.2f}%")
                                    logger.info(f"  建議: {iv_recommendation['action']} - {iv_recommendation['reason']}")
                                else:
                                    logger.info("  ! 無法獲取歷史IV數據，跳過IV Rank/Percentile計算")
                                    result_dict['iv_rank_details'] = {
                                        'error': '歷史 IV 數據不足',
                                        'data_points_available': len(historical_iv) if historical_iv is not None else 0,
                                        'data_points_required': 200
                                    }
                            except Exception as e:
                                logger.debug(f"  ! 獲取歷史IV失敗: {e}")
                                result_dict['iv_rank_details'] = {
                                    'error': f'獲取歷史 IV 失敗: {str(e)}'
                                }
                        
                        self.analysis_results['module18_historical_volatility'] = result_dict
                        logger.info(f"* 模塊18完成: 歷史波動率計算 (HV30={hv_30.historical_volatility*100:.2f}%, IV/HV={iv_hv_ratio.iv_hv_ratio:.2f})")
                        
                        # ========== 崗位13: IV Rank 整合到 Module 14 ==========
                        # 將 Module 18 計算的 IV Rank 傳入 Module 14 作為崗位13
                        try:
                            if 'module14_monitoring_posts' in self.analysis_results:
                                iv_rank_value = result_dict.get('iv_rank')
                                _m14_calc = locals().get('monitoring_calc') or MonitoringPostsCalculator()
                                # 調用 check_iv_rank_post 方法 (P0-27: prevent UnboundLocalError when Pass 1 skipped)
                                iv_rank_result = _m14_calc.check_iv_rank_post(iv_rank_value)
                                
                                # 更新 Module 14 結果
                                module14_result = self.analysis_results['module14_monitoring_posts']
                                module14_result['post13_iv_rank_status'] = iv_rank_result['status']
                                module14_result['post_details']['post13'] = iv_rank_result
                                
                                # 如果 IV Rank 觸發警告，更新警報計數
                                if iv_rank_value is not None and (iv_rank_value > 70 or iv_rank_value < 30):
                                    module14_result['total_alerts'] = module14_result.get('total_alerts', 0) + 1
                                    # 重新計算風險等級
                                    alerts = module14_result['total_alerts']
                                    if alerts >= 4:
                                        module14_result['risk_level'] = "高風險"
                                    elif alerts >= 2:
                                        module14_result['risk_level'] = "中風險"
                                    else:
                                        module14_result['risk_level'] = "低風險"
                                
                                logger.info(f"  崗位13整合完成: IV Rank {iv_rank_value}% - {iv_rank_result['status']}")
                        except Exception as e:
                            logger.warning(f"  ! 崗位13整合失敗: {e}")
                        
                    else:
                        self.analysis_results['module18_historical_volatility'] = {
                            'hv_results': {k: v.to_dict() for k, v in hv_results.items()},
                            **({'intraday_rv_bv': intraday_rv_bv} if isinstance(intraday_rv_bv, dict) else {}),
                        }
                        logger.info("* 模塊18完成: 歷史波動率計算")
                else:
                    logger.info("! 模塊18跳過: 歷史數據不足")
            except Exception as exc:
                logger.warning("! 模塊18執行失敗: %s", exc)

            # W-07 & R2-C03: Compute 8-quarter historical earnings jump percentages with BMO/AMC reaction-day alignment
            _hist_earnings_dates = analysis_data.get('historical_earnings_dates')
            if not _hist_earnings_dates and hasattr(self.fetcher, 'get_historical_earnings_dates'):
                try:
                    _hist_earnings_dates = self.fetcher.get_historical_earnings_dates(ticker, limit=8)
                except Exception:
                    _hist_earnings_dates = None
            _earnings_session = (
                analysis_data.get('earnings_session')
                or analysis_data.get('earnings_call_time')
            )
            _historical_earnings_moves_8q = (
                list(analysis_data.get('historical_earnings_moves_percent'))
                if isinstance(analysis_data.get('historical_earnings_moves_percent'), (list, tuple))
                else self._extract_8q_earnings_moves(
                    analysis_data.get('historical_data'),
                    _hist_earnings_dates,
                    default_session=_earnings_session,
                )
            )

            def _extract_m18_baseline_vol(m18_dict):
                if not isinstance(m18_dict, dict):
                    return None
                _irv = m18_dict.get('intraday_rv_bv')
                if isinstance(_irv, dict) and _irv.get('status') == 'available':
                    _bv = self._safe_float(_irv.get('continuous_vol_annualized', _irv.get('annualized_bv')))
                    if _bv is not None and _bv > 0:
                        return _bv
                _hvr = m18_dict.get('hv_results') or {}
                for _w in (20, '20', 30, '30', 10, '10'):
                    _entry = _hvr.get(_w)
                    if isinstance(_entry, dict):
                        _hv_dec = self._safe_float(_entry.get('historical_volatility'))
                        if _hv_dec is not None and _hv_dec > 0:
                            return _hv_dec
                return None

            def _extract_m18_rv_series(m18_dict):
                if not isinstance(m18_dict, dict):
                    return None
                _irv = m18_dict.get('intraday_rv_bv')
                if isinstance(_irv, dict) and _irv.get('status') == 'available':
                    return _irv.get('daily_total_variance_annualized_series') or _irv.get('daily_rv_annualized_series')
                return None

            try:
                module18_payload = self.analysis_results.get('module18_historical_volatility', {}) or {}
                if module18_payload:
                    forecast_engine = VolatilityForecastEnsemble(
                        forecast_horizon_days=max(1, int(calendar_days_to_expiration))
                    )
                    event_vol_crush = EventVolCrushAnalyzer().analyze(
                        ticker=ticker,
                        current_price=current_price,
                        earnings_date=analysis_data.get('next_earnings_date'),
                        valuation_date=analysis_data.get('analysis_date') or analysis_date_str,
                        days_to_expiration=int(calendar_days_to_expiration),
                        current_iv=volatility_estimate,
                        underlying_type='index' if ticker.upper() in ['SPX', 'XSP', 'VIX', 'NDX', 'RUT', 'DJX'] else 'equity',
                        baseline_vol=_extract_m18_baseline_vol(module18_payload),
                        historical_earnings_moves_percent=_historical_earnings_moves_8q or None,
                        earnings_session=_earnings_session,
                    )
                    self.analysis_results['module47_event_vol_crush'] = event_vol_crush
                    self.analysis_results['module42_volatility_forecast'] = forecast_engine.forecast(
                        current_iv=volatility_estimate,
                        module18=module18_payload,
                        volatility_surface=self.analysis_results.get('module25_volatility_smile', {}) or {},
                        surface_context=self.analysis_results.get('module41_volatility_surface', {}) or {},
                        module27=self.analysis_results.get('module27_multi_expiry_comparison', {}) or {},
                        current_price=current_price,
                        earnings_date=analysis_data.get('next_earnings_date'),
                        valuation_date=analysis_data.get('analysis_date') or analysis_date_str,
                        underlying_type='index' if ticker.upper() in ['SPX', 'XSP', 'VIX', 'NDX', 'RUT', 'DJX'] else 'equity',
                        event_volatility=event_vol_crush,
                        historical_prices=analysis_data.get('historical_data'),
                        realized_variance_series=_extract_m18_rv_series(module18_payload),
                        historical_earnings_moves_percent=_historical_earnings_moves_8q or None,
                    )
                    _m42_pct = (self.analysis_results['module42_volatility_forecast'] or {}).get(
                        'forecast_volatility_percent'
                    )
                    if _m42_pct is not None:
                        logger.info("* 模塊42完成: volatility forecast %.2f%%", float(_m42_pct))
                    else:
                        logger.info("* 模塊42完成: volatility forecast unavailable")
            except Exception as exc:
                logger.warning("! 模塊42執行失敗: %s", exc)
            
            # 模塊19: Put-Call Parity 驗證
            try:
                if strike_price and strike_price > 0 and call_last_price > 0 and put_last_price > 0:
                    parity_validator = PutCallParityValidator()
                    
                    is_index_for_parity = ticker.upper() in ['SPX', 'XSP', 'VIX', 'NDX', 'RUT', 'DJX']
                    
                    # 也計算理論價格的 Parity（用於驗證，含 borrow_rate，W-03）
                    theoretical_parity = parity_validator.validate_with_theoretical_prices(
                        stock_price=current_price,
                        strike_price=strike_price,
                        risk_free_rate=risk_free_rate,
                        time_to_expiration=time_to_expiration_years,
                        volatility=volatility_estimate,
                        dividend_yield=0.0 if discrete_dividends else dividend_yield,
                        borrow_rate=borrow_rate,
                    )
                    
                    # P0-04: Run M19 for both European indices (equality) and American equities (no-arbitrage bounds)
                    parity_result = parity_validator.validate_parity(
                        call_price=call_last_price,
                        put_price=put_last_price,
                        stock_price=current_price,
                        strike_price=strike_price,
                        risk_free_rate=risk_free_rate,
                        time_to_expiration=time_to_expiration_years,
                        dividend_yield=0.0 if discrete_dividends else dividend_yield,
                        discrete_dividends=discrete_dividends,
                        is_american=not is_index_for_parity,
                        transaction_cost=0.10,
                        borrow_rate=borrow_rate,
                    )
                    market_parity_dict = parity_result.to_dict()
                    if parity_result.arbitrage_opportunity:
                        logger.info("* Module 19: Put-Call parity deviation indicates possible arbitrage")
                    else:
                        logger.info(
                            "* Module 19: Put-Call parity (%s) appears within expected range",
                            "European" if is_index_for_parity else "American bounds",
                        )
                    
                    self.analysis_results['module19_put_call_parity'] = {
                        'market_prices': market_parity_dict,
                        'theoretical_prices': theoretical_parity.to_dict()
                    }
            except Exception as exc:
                logger.warning("! 模塊19執行失敗: %s", exc)
            
            # ========== US-3: Module 11 & 19 邏輯綁定 ==========
            # Task 3.1.1-3.1.4: 檢測 Module 19 套利機會，自動觸發 Module 11 分析
            try:
                if 'module19_put_call_parity' in self.analysis_results:
                    parity_data = self.analysis_results['module19_put_call_parity']
                    market_parity = parity_data.get('market_prices', {})
                    
                    # Task 3.1.1: 檢測套利機會
                    if isinstance(market_parity, dict) and market_parity:
                        logger.info("\n→ US-3: 使用 Module 19 的 parity 結果對齊 Module 11 顯示...")
                        logger.info(f"  Parity deviation: ${market_parity.get('deviation', 0):.4f}")
                        logger.info(f"  Theoretical profit: ${market_parity.get('theoretical_profit', 0):.4f}")

                        synthetic_result = self._run_module11_with_parity_context(
                            parity_result=market_parity,
                            stock_price=current_price,
                            strike_price=strike_price,
                            call_premium=call_last_price,
                            put_premium=put_last_price,
                            risk_free_rate=risk_free_rate,
                            time_to_expiration=time_to_expiration_years,
                            dividend_yield=dividend_yield
                        )

                        if synthetic_result:
                            arbitrage_strategy = (
                                self._generate_arbitrage_strategy(
                                    parity_result=market_parity,
                                    synthetic_result=synthetic_result,
                                    stock_price=current_price,
                                    strike_price=strike_price
                                )
                                if market_parity.get('arbitrage_opportunity', False)
                                else {}
                            )

                            parity_aligned_result = {
                                **synthetic_result,
                                'triggered_by_parity': True,
                                'parity_deviation': market_parity.get('deviation'),
                                'arbitrage_strategy': arbitrage_strategy,
                            }
                            self.analysis_results['module11_synthetic'] = parity_aligned_result
                            self.analysis_results['module11_synthetic_stock'] = copy.deepcopy(parity_aligned_result)

                            logger.info("* US-3: Module 11 aligned to Module 19")
                            logger.info(f"  Arbitrage flag: {market_parity.get('arbitrage_opportunity', False)}")
                            logger.info(f"  Theoretical profit: ${market_parity.get('theoretical_profit', 0):.4f}")
            except Exception as exc:
                logger.warning(f"! US-3: Module 11 & 19 綁定失敗: {exc}")
            
            # ========== 模塊21: 動量過濾器 (新增) ==========
            report_progress(20, "計算基本面健康...", "Module 20: 基本面健康")
            report_progress(21, "計算動量過濾器...", "Module 21: 動量過濾器")
            logger.info("\n→ 運行 Module 21: 動量過濾器...")
            momentum_score = None
            try:
                # 嘗試獲取歷史數據
                historical_data = analysis_data.get('historical_data')
                if historical_data is not None and len(historical_data) >= 30:
                    logger.info("  計算動量得分...")
                    
                    momentum_filter = MomentumFilter(data_fetcher=self.fetcher)
                    momentum_result = momentum_filter.calculate(
                        ticker=ticker,
                        historical_data=historical_data,
                        calculation_date=analysis_date_str
                    )
                    
                    momentum_score = momentum_result.momentum_score
                    self.analysis_results['module21_momentum_filter'] = momentum_result.to_dict()
                    
                    logger.info(f"* 模塊21完成: 動量過濾器")
                    logger.info(f"  動量得分: {momentum_score:.4f}")
                    logger.info(f"  建議: {momentum_result.recommendation}")
                else:
                    logger.info("! 模塊21跳過: 歷史數據不足（需要至少30天數據）")
                    self.analysis_results['module21_momentum_filter'] = {
                        'status': 'skipped',
                        'reason': '歷史數據不足',
                        'momentum_score': None,
                        'note': '動量資料不可用，未提供預設分數'
                    }
            except Exception as exc:
                logger.warning(f"! 模塊21執行失敗: {exc}")
                self.analysis_results['module21_momentum_filter'] = {
                    'status': 'error',
                    'reason': str(exc),
                    'momentum_score': None,
                    'note': '動量資料不可用，未提供預設分數'
                }
            
            # ========== 模塊3: 套戥水位 (使用 ATM IV + 動量整合) ==========
            # 注意: Module 3 必須在 Module 15, Module 17 和 Module 21 之後執行
            # 原因: 需要使用 ATM IV 計算期權理論價，並整合動量因素
            # Requirements: 4.1, 4.2, 4.3, 4.4 - 使用 ATM IV 計算套戥水位
            logger.info("\n→ 運行 Module 3: 套戥水位計算（使用 ATM IV + 動量整合）...")
            try:
                # 從 Module 15 獲取期權理論價和 ATM IV 信息
                bs_results = self.analysis_results.get('module15_black_scholes')
                iv17_results = self.analysis_results.get('module17_implied_volatility')
                
                # 提取 ATM IV（來自 Module 17）
                atm_iv_for_arb = None
                if iv17_results and 'call' in iv17_results:
                    call_iv_data = iv17_results['call']
                    if call_iv_data.get('converged', False):
                        atm_iv_for_arb = call_iv_data.get('implied_volatility')
                
                # 詳細檢查前置條件
                logger.info("  檢查前置條件:")
                logger.info(f"    市場期權價格: ${call_last_price:.2f}" if call_last_price > 0 else "    x 市場期權價格不可用")
                logger.info(f"    Module 15 結果: {'* 可用' if bs_results else 'x 不可用'}")
                logger.info(f"    ATM IV (Module 17): {atm_iv_for_arb*100:.2f}%" if atm_iv_for_arb else "    x ATM IV 不可用")
                logger.info(
                    f"    動量得分: {momentum_score:.4f}"
                    if momentum_score is not None else "    x 動量得分不可用"
                )
                
                if call_last_price > 0 and bs_results:
                    # 獲取 Call 期權理論價（已使用 ATM IV 計算）
                    call_theoretical_price = bs_results.get('call', {}).get('option_price')
                    iv_source = bs_results.get('atm_iv_source', 'Market IV')
                    
                    if call_theoretical_price and call_theoretical_price > 0:
                        logger.info(f"    期權理論價: ${call_theoretical_price:.2f} (IV來源: {iv_source})")
                        logger.info("  * 所有前置條件滿足，執行套戥水位計算（ATM IV + 動量整合）...")
                        
                        arb_calc = ArbitrageSpreadCalculator()
                        
                        # ✅ Requirements 4.1, 4.2: 使用 ATM IV 計算套戥水位
                        # 如果有 ATM IV，使用 calculate_with_atm_iv 方法
                        if atm_iv_for_arb and atm_iv_for_arb > 0:
                            arb_result = arb_calc.calculate_with_atm_iv(
                                market_option_price=call_last_price,
                                stock_price=current_price,
                                strike_price=strike_price,
                                risk_free_rate=risk_free_rate,
                                time_to_expiration=time_to_expiration_years,
                                market_iv=volatility_estimate,
                                atm_iv=atm_iv_for_arb,
                                option_type='call',
                                bid_price=call_bid,
                                ask_price=call_ask,
                                calculation_date=analysis_date_str,
                                dividend_yield=0.0 if discrete_dividends else dividend_yield,
                                discrete_dividends=discrete_dividends,
                                borrow_rate=borrow_rate,
                                is_american=(not is_index),
                            )
                            iv_method = 'ATM IV (Module 17)'
                        else:
                            # 回退到使用已計算的理論價（可能已使用 ATM IV）
                            arb_result = arb_calc.calculate(
                                market_option_price=call_last_price,
                                fair_value=call_theoretical_price,
                                bid_price=call_bid,
                                ask_price=call_ask,
                                calculation_date=analysis_date_str
                            )
                            iv_method = iv_source
                        
                        # 應用動量調整到建議
                        original_recommendation = arb_result.recommendation
                        adjusted_recommendation = original_recommendation
                        momentum_note = ""
                        spread_pct = arb_result.spread_percentage
                        
                        # 動量調整邏輯（與 calculate_with_momentum 相同；P0-28: guard momentum_score=None）
                        if momentum_score is None:
                            momentum_note = "動量數據不足，維持原始套戥評估"
                        elif spread_pct >= 2.0:  # 高估
                            if momentum_score >= 0.7:
                                adjusted_recommendation = f"⚠️ 觀望 - 雖然高估{spread_pct:.1f}%，但動量強勁（{momentum_score:.2f}），不建議逆勢做空"
                                momentum_note = "強動量警告：避免在上漲趨勢中做空"
                            elif momentum_score >= 0.4:
                                adjusted_recommendation = f"⚠️ 謹慎Short - 高估{spread_pct:.1f}%，但動量中等（{momentum_score:.2f}）"
                                momentum_note = "中等動量：建議等待動量轉弱"
                            else:
                                adjusted_recommendation = f"✓ Short - 高估{spread_pct:.1f}%且動量轉弱（{momentum_score:.2f}）"
                                momentum_note = "弱動量確認：做空時機成熟"
                        elif spread_pct <= -2.0:  # 低估
                            if momentum_score >= 0.7:
                                adjusted_recommendation = f"✓✓ 強烈Long - 低估{abs(spread_pct):.1f}%且動量強勁（{momentum_score:.2f}）"
                                momentum_note = "強動量+低估：最佳買入機會"
                            else:
                                adjusted_recommendation = f"✓ Long - 低估{abs(spread_pct):.1f}%，動量{momentum_score:.2f}"
                                momentum_note = "低估確認：適合買入"
                        else:
                            momentum_note = f"估值合理，動量{momentum_score:.2f}"
                        
                        # 在結果中添加數據來源標註（Requirements 4.3）
                        result_dict = arb_result.to_dict()
                        result_dict['note'] = f'使用 {iv_method} 計算期權理論價 + 動量過濾器'
                        result_dict['theoretical_price_source'] = f'Module 15 (Black-Scholes with {iv_method})'
                        result_dict['momentum_source'] = 'Module 21 (Momentum Filter)'
                        result_dict['theoretical_price'] = round(arb_result.fair_value, 2)
                        result_dict['market_price'] = round(call_last_price, 2)
                        result_dict['momentum_score'] = round(momentum_score, 4) if momentum_score is not None else None
                        result_dict['momentum_note'] = momentum_note
                        result_dict['original_recommendation'] = original_recommendation
                        result_dict['recommendation'] = adjusted_recommendation
                        result_dict['momentum_adjusted'] = (adjusted_recommendation != original_recommendation)
                        
                        self.analysis_results['module3_arbitrage_spread'] = result_dict
                        logger.info(f"* 模塊3完成: 套戥水位（ATM IV + 動量整合）")
                        logger.info(f"  市場價: ${call_last_price:.2f}")
                        logger.info(f"  理論價: ${arb_result.fair_value:.2f} (IV來源: {iv_method})")
                        logger.info(f"  價差: ${arb_result.arbitrage_spread:.2f} ({arb_result.spread_percentage:.2f}%)")
                        logger.info(f"  動量得分: {f'{momentum_score:.4f}' if momentum_score is not None else 'N/A'}")
                        logger.info(f"  建議: {adjusted_recommendation}")
                    else:
                        # ✅ Task 6: 詳細記錄無期權理論價的情況
                        logger.warning("! 模塊3跳過: 無法獲取期權理論價")
                        logger.warning("  原因: Module 15 未返回有效的期權理論價")
                        logger.warning("  可能原因:")
                        logger.warning("    1. Module 15 計算失敗")
                        logger.warning("    2. 期權理論價為 0 或負數")
                        logger.warning("    3. 數據格式錯誤")
                        logger.warning("  建議: 檢查 Module 15 的執行日誌")
                        
                        self.analysis_results['module3_arbitrage_spread'] = {
                            'status': 'skipped',
                            'reason': '無法獲取期權理論價',
                            'module15_status': 'available' if bs_results else 'unavailable',
                            'theoretical_price': call_theoretical_price,
                            'degradation_note': '! 降級: 需要 Module 15 提供有效的期權理論價'
                        }
                else:
                    # ✅ Task 6: 詳細記錄缺少前置條件的情況
                    missing_conditions = []
                    if call_last_price <= 0:
                        missing_conditions.append('市場期權價格')
                    if not bs_results:
                        missing_conditions.append('Module 15 結果')
                    
                    logger.warning(f"! 模塊3跳過: 缺少前置條件")
                    logger.warning(f"  缺少: {', '.join(missing_conditions)}")
                    logger.warning(f"  說明:")
                    if call_last_price <= 0:
                        logger.warning(f"    - 市場期權價格無效 (${call_last_price:.2f})")
                    if not bs_results:
                        logger.warning(f"    - Module 15 未執行或執行失敗")
                    logger.warning(f"  建議: 確保期權鏈數據可用且 Module 15 成功執行")
                    
                    self.analysis_results['module3_arbitrage_spread'] = {
                        'status': 'skipped',
                        'reason': f'缺少前置條件: {", ".join(missing_conditions)}',
                        'market_price': call_last_price,
                        'module15_available': bs_results is not None,
                        'degradation_note': '! 降級: 套戥水位計算需要市場價格和期權理論價'
                    }
            except Exception as exc:
                # ✅ Task 6: 增強錯誤處理
                logger.error(f"x 模塊3執行失敗: {exc}")
                logger.error(f"  錯誤類型: {type(exc).__name__}")
                logger.error(f"  建議: 檢查數據格式或聯繫技術支持")
                
                self.analysis_results['module3_arbitrage_spread'] = {
                    'status': 'error',
                    'reason': str(exc),
                    'error_type': type(exc).__name__,
                    'degradation_note': '! 降級: 模塊執行失敗，請檢查日誌'
                }
            
            # ========== Module 20: 基本面健康檢查 (使用 Finviz 數據) ==========
            logger.info("\n→ 運行 Module 20: 基本面健康檢查...")
            try:
                # ✅ Task 6: 增強數據不足處理
                # 從 analysis_data 獲取 Finviz 數據
                peg_ratio = analysis_data.get('peg_ratio')
                roe = analysis_data.get('roe')
                profit_margin = analysis_data.get('profit_margin')
                debt_eq = analysis_data.get('debt_eq')
                inst_own = analysis_data.get('inst_own')
                
                # 詳細記錄每個指標的狀態
                logger.info("  檢查基本面數據可用性:")
                metrics_status = {
                    'peg_ratio': peg_ratio,
                    'roe': roe,
                    'profit_margin': profit_margin,
                    'debt_eq': debt_eq,
                    'inst_own': inst_own
                }
                
                for metric_name, metric_value in metrics_status.items():
                    if metric_value is not None:
                        logger.info(f"    * {metric_name}: {metric_value}")
                    else:
                        logger.warning(f"    x {metric_name}: 數據不可用")
                
                # 計算可用指標數量
                available_metrics = sum([v is not None for v in metrics_status.values()])
                
                # 如果 >= 3 個指標，執行計算
                if available_metrics >= 3:
                    logger.info(f"  * 數據充足 ({available_metrics}/5 個指標)，執行基本面健康檢查...")
                    
                    health_calc = FundamentalHealthCalculator()
                    health_result = health_calc.calculate(
                        ticker=ticker,
                        peg_ratio=peg_ratio,
                        roe=roe,
                        profit_margin=profit_margin,
                        debt_eq=debt_eq,
                        inst_own=inst_own,
                        calculation_date=analysis_date_str
                    )
                    
                    # 在結果中標註使用的指標數量和數據來源
                    result_dict = health_result.to_dict()
                    result_dict['data_source'] = 'Finviz'
                    result_dict['available_metrics'] = available_metrics
                    result_dict['required_metrics'] = 3
                    result_dict['missing_metrics'] = [k for k, v in metrics_status.items() if v is None]
                    
                    self.analysis_results['module20_fundamental_health'] = result_dict
                    logger.info(f"* 模塊20完成: 基本面健康檢查 (使用 {available_metrics}/5 個指標)")
                    logger.info(f"  健康分數: {health_result.health_score}/100, 等級: {health_result.grade}")
                else:
                    # ✅ Task 6: 增強降級處理 - 如果 < 3 個指標，跳過執行並詳細記錄原因
                    missing_metrics = [k for k, v in metrics_status.items() if v is None]
                    logger.warning(f"! 模塊20跳過: 基本面數據不足")
                    logger.warning(f"  需要: 至少 3/5 個指標")
                    logger.warning(f"  實際: {available_metrics}/5 個指標")
                    logger.warning(f"  缺失指標: {', '.join(missing_metrics)}")
                    logger.warning(f"  建議: 檢查 Finviz 數據源或使用其他股票")
                    
                    self.analysis_results['module20_fundamental_health'] = {
                        'status': 'skipped',
                        'reason': f'數據不足 (僅 {available_metrics}/5 個指標)',
                        'available_metrics': available_metrics,
                        'required_metrics': 3,
                        'missing_metrics': missing_metrics,
                        'available_data': {k: v for k, v in metrics_status.items() if v is not None},
                        'degradation_note': '! 降級: 基本面健康檢查需要至少3個指標才能執行'
                    }
            except Exception as exc:
                # ✅ Task 6: 增強錯誤處理
                logger.error(f"x 模塊20執行失敗: {exc}")
                logger.error(f"  錯誤類型: {type(exc).__name__}")
                logger.error(f"  建議: 檢查數據格式或聯繫技術支持")
                
                self.analysis_results['module20_fundamental_health'] = {
                    'status': 'error',
                    'reason': str(exc),
                    'error_type': type(exc).__name__,
                    'degradation_note': '! 降級: 模塊執行失敗，請檢查日誌'
                }
            
            # ========== 模塊23: 動態IV閾值 (移到 Module 22 之前) ==========
            # 原因: Module 22 需要 Module 23 的 IV 環境信息來調整推薦策略
            report_progress(22, "計算動態 IV 閾值...", "Module 23: 動態IV閾值")
            logger.info("\n→ 運行 Module 23: 動態IV閾值計算...")
            iv_environment = None
            iv_trading_suggestion = None
            vix_value = analysis_data.get('vix')
            try:
                dynamic_iv_calc = DynamicIVThresholdCalculator()
                
                # 獲取歷史IV數據
                historical_iv = None
                hv_data = self.analysis_results.get('module18_historical_volatility', {})
                if 'historical_iv' in hv_data:
                    historical_iv = hv_data['historical_iv']
                
                # ★ 修復 (Requirements 4.1, 4.2, 4.3): 使用 ATM IV (volatility_estimate) 而非 Market IV
                # volatility_estimate 在 Module 17 成功後已更新為 ATM IV
                current_iv_for_threshold = volatility_estimate * 100 if volatility_estimate is not None else None
                
                # 計算動態閾值
                if current_iv_for_threshold is None:
                    raise ValueError('implied_volatility_unavailable')
                iv_threshold_result = dynamic_iv_calc.calculate_thresholds(
                    current_iv=current_iv_for_threshold,  # 使用 ATM IV (如果可用)
                    historical_iv=historical_iv,
                    vix=vix_value
                )
                
                self.analysis_results['module23_dynamic_iv_threshold'] = iv_threshold_result.to_dict()
                
                # ★ 添加 IV 來源標記 (Requirements 4.3)
                self.analysis_results['module23_dynamic_iv_threshold']['iv_source'] = iv_source
                self.analysis_results['module23_dynamic_iv_threshold']['iv_used'] = round(current_iv_for_threshold, 2)
                self.analysis_results['module23_dynamic_iv_threshold']['iv_used_decimal'] = round(volatility_estimate, 6)
                self.analysis_results['module23_dynamic_iv_threshold']['market_iv'] = analysis_data.get('implied_volatility')
                self.analysis_results['module23_dynamic_iv_threshold']['atm_iv_available'] = atm_iv_available
                
                # 獲取交易建議
                trading_suggestion = dynamic_iv_calc.get_trading_suggestion(iv_threshold_result)
                self.analysis_results['module23_dynamic_iv_threshold']['trading_suggestion'] = trading_suggestion
                iv_trading_suggestion = trading_suggestion
                
                # 確定 IV 環境（用於 Module 22 整合）
                # 當 Module 23 歷史 IV 不足（僅以大盤 VIX 參考）時，改以個股 IV/HV 比率判定。
                m23_reliable = (
                    iv_threshold_result.data_quality != 'insufficient'
                    and iv_threshold_result.reliability != 'unreliable'
                )
                iv_hv_ratio = ((hv_data.get('iv_hv_comparison') or {}).get('iv_hv_ratio'))
                if m23_reliable and iv_threshold_result.current_iv is not None:
                    if (
                        iv_threshold_result.high_threshold is not None
                        and iv_threshold_result.current_iv > iv_threshold_result.high_threshold
                    ):
                        iv_environment = 'high'
                    elif (
                        iv_threshold_result.low_threshold is not None
                        and iv_threshold_result.current_iv < iv_threshold_result.low_threshold
                    ):
                        iv_environment = 'low'
                    else:
                        iv_environment = 'neutral'
                elif iv_hv_ratio is not None and iv_threshold_result.current_iv is not None:
                    ratio_val = float(iv_hv_ratio)
                    if ratio_val >= 1.2 and iv_threshold_result.current_iv >= 20.0:
                        iv_environment = 'high'
                    elif ratio_val <= 0.85:
                        iv_environment = 'low'
                    else:
                        iv_environment = 'neutral'
                else:
                    iv_environment = 'neutral'
                
                logger.info(f"* 模塊23完成: 動態IV閾值計算")
                logger.info(
                    f"  當前IV: {iv_threshold_result.current_iv:.2f}% (來源: {iv_source})"
                    if iv_threshold_result.current_iv is not None else f"  當前IV: N/A (來源: {iv_source})"
                )
                logger.info(
                    f"  高閾值: {iv_threshold_result.high_threshold:.2f}%"
                    if iv_threshold_result.high_threshold is not None else "  高閾值: N/A"
                )
                logger.info(
                    f"  低閾值: {iv_threshold_result.low_threshold:.2f}%"
                    if iv_threshold_result.low_threshold is not None else "  低閾值: N/A"
                )
                logger.info(f"  狀態: {iv_threshold_result.status}")
                logger.info(f"  IV環境: {iv_environment}")
                logger.info(f"  數據質量: {iv_threshold_result.data_quality}")
                logger.info(f"  歷史數據: {iv_threshold_result.historical_days} 天")
                logger.info(f"  可靠性: {iv_threshold_result.reliability}")
                # 顯示 Market IV 與 ATM IV 的差異（如果 ATM IV 可用）
                if atm_iv_available:
                    market_iv_val = analysis_data.get('implied_volatility')
                    if market_iv_val is not None:
                        logger.info("  Market IV: %.2f%% (ATM IV difference: %.2f%%)", market_iv_val, abs(current_iv_for_threshold - market_iv_val))
                if iv_threshold_result.warning:
                    logger.warning(f"  ⚠️ {iv_threshold_result.warning}")
            except Exception as exc:
                logger.warning(f"! 模塊23執行失敗: {exc}")
                self.analysis_results['module23_dynamic_iv_threshold'] = {
                    'status': 'error',
                    'reason': str(exc)
                }
            
            # ========== 模塊22: 最佳行使價分析 (整合 Module 23 IV 環境) ==========
            # Module 24: technical direction must be available before Module 22 ranking.
            # Module 24 shares the Module 22 progress slot because it now
            # executes immediately before ranking; equal steps keep the
            # single progress stream monotonic without inventing a new total.
            report_progress(23, "分析技術方向...", "Module 24: 技術方向")
            logger.info("Running Module 24: technical direction")
            technical_direction = self._run_technical_direction_module(
                ticker=ticker, analysis_data=analysis_data, current_price=current_price
            )
            self._run_market_context_modules(
                ticker=ticker,
                analysis_data=analysis_data,
                intraday_df=getattr(self, "_last_intraday_data", None),
                intraday_bar_size="15 mins",
            )

            report_progress(23, "分析最佳行使價...", "Module 22: 最佳行使價")
            logger.info("\n→ 運行 Module 22: 最佳行使價分析...")
            pipeline_diagnostics = OptionPipelineDiagnostics()
            option_chain_raw = analysis_data.get('option_chain', {})
            option_chain_converted = pipeline_diagnostics.normalize_option_chain(option_chain_raw)
            optimal_strike_calc = OptimalStrikeCalculator()
            ranked_forecast = None

            # ── 非交易時段自動降級 ─────────────────────────────────────────────
            # Module 22 依賴成交量 (Volume) 和未平倉量 (OI) 進行流動性評分
            # 夜盤/盤前時段這些數據不可用，會產生誤導性信號，自動跳過
            try:
                from data_layer.session_utils import is_non_primary_session, get_session_type as _get_session_type
                _current_session = _get_session_type()
            except ImportError:
                _current_session = 'primary'

            if _current_session in ('overnight', 'premarket'):
                logger.warning(
                    f"⚠️  Module 22 已跳過 (非交易時段: {_current_session})。"
                    f"Volume/OI 數據在 {_current_session} 時段不可靠，待正常交易時段重新運行。"
                )
                self.analysis_results['module22_optimal_strike'] = {
                    'status': 'skipped',
                    'reason': f'非交易時段 ({_current_session}): Volume/OI 數據不可靠，請在交易時段運行',
                    'session_type': _current_session,
                }
            else:
                try:
                    volatility_context = self._get_strategy_volatility_context()
                    iv_rank_value = volatility_context.get('iv_rank')
                    volatility_forecast = self.analysis_results.get('module42_volatility_forecast', {}) or {}

                    if option_chain_converted['calls'] or option_chain_converted['puts']:
                        
                        # 分析四種策略的最佳行使價
                        strategies = ['long_call', 'long_put', 'short_call', 'short_put']
                        optimal_results = {}
                        is_index_underlying = ticker.upper() in ['SPX', 'XSP', 'VIX', 'NDX', 'RUT', 'DJX']
                        option_underlying_type = 'index' if is_index_underlying else 'equity'
                        option_style = 'european' if is_index_underlying else 'american'
                        valuation_date = analysis_data.get('analysis_date') or analysis_date_str
                        ex_dividend_date = analysis_data.get('ex_dividend_date')
                        earnings_date = analysis_data.get('next_earnings_date')
                        
                        # Task 14.1: 獲取 Module 1 支持阻力位數據用於 Long/Short 策略增強
                        sr_data = self.analysis_results.get('module1_support_resistance', {})
                        support_resistance_data = None
                        if sr_data:
                            support_resistance_data = {
                                'support_level': sr_data.get('support_level'),
                                'resistance_level': sr_data.get('resistance_level')
                            }
                            logger.info(f"  使用 Module 1 支持阻力位: 支持 ${support_resistance_data.get('support_level', 0):.2f}, 阻力 ${support_resistance_data.get('resistance_level', 0):.2f}")
                        
                        for strategy in strategies:
                            # Task 14.1: 傳入 support_resistance_data 和啟用 enable_max_profit_analysis
                            result = optimal_strike_calc.analyze_strikes(
                                ticker=ticker,
                                current_price=current_price,
                                option_chain=option_chain_converted,
                                strategy_type=strategy,
                                days_to_expiration=int(calendar_days_to_expiration),
                                time_to_expiration_years=time_to_expiration_years,
                                iv_rank=iv_rank_value,
                                support_resistance_data=support_resistance_data,  # 新增: 支持阻力位數據
                                enable_max_profit_analysis=True,  # Enable Long/Short strategy enhancement
                                risk_free_rate=risk_free_rate,
                                dividend_yield=dividend_yield,
                                discrete_dividends=discrete_dividends,
                                borrow_rate=borrow_rate,
                                option_style=option_style,
                                underlying_type=option_underlying_type,
                                ex_dividend_date=ex_dividend_date,
                                valuation_date=valuation_date,
                                earnings_date=earnings_date,
                                volatility_forecast=volatility_forecast,
                                volatility_surface=self.analysis_results.get('module41_volatility_surface', {}) or {},
                            )
                            
                            # 整合 Module 23 IV 環境信息
                            result['iv_environment'] = iv_environment
                            result['iv_trading_suggestion'] = iv_trading_suggestion
                            
                            optimal_results[strategy] = result
                            
                            # Task 14.2: 更新日誌輸出，包含新的分析結果
                            if result.get('best_strike'):
                                best_rec = result['top_recommendations'][0] if result['top_recommendations'] else {}
                                composite_score = best_rec.get('composite_score', 0)
                                max_profit_score = best_rec.get('max_profit_score', 0)
                                
                                # 根據策略類型顯示不同信息
                                if strategy in ['long_call', 'long_put']:
                                    # Long 策略: 優先顯示 EV / PoP，若有多情境資料亦保留
                                    multi_scenario = best_rec.get('multi_scenario_profit', {})
                                    optimal_exit = best_rec.get('optimal_exit_timing', {})
                                    ev_contract = best_rec.get('expected_value_per_contract')
                                    pop_val = best_rec.get('probability_of_profit')
                                    if pop_val is None:
                                        pop_val = best_rec.get('win_probability')
                                    if multi_scenario and multi_scenario.get('expected_profit_pct') is not None:
                                        expected_pct = multi_scenario.get('expected_profit_pct', 0)
                                        exit_day = optimal_exit.get('recommended_exit_day', 0) if optimal_exit else 0
                                        logger.info(f"  {strategy}: 最佳行使價 ${result['best_strike']:.2f}, 評分 {composite_score:.1f}, 期望收益 {expected_pct:.0f}%, 建議持倉 {exit_day} 天")
                                    else:
                                        ev_txt = f"${float(ev_contract):+.2f}" if ev_contract is not None else "N/A"
                                        pop_txt = f"{float(pop_val)*100:.1f}%" if pop_val is not None else "N/A"
                                        logger.info(f"  {strategy}: 最佳行使價 ${result['best_strike']:.2f}, 評分 {composite_score:.1f}, EV {ev_txt}/張, PoP {pop_txt}")
                                else:
                                    # Short 策略: 優先顯示 PoP / EV，若有舊版年化欄位亦保留
                                    premium_analysis = best_rec.get('premium_analysis', {})
                                    if premium_analysis and premium_analysis.get('safe_probability') is not None:
                                        safe_prob = premium_analysis.get('safe_probability', 0)
                                        annualized = premium_analysis.get('annualized_yield_pct', 0)
                                        logger.info(f"  {strategy}: 最佳行使價 ${result['best_strike']:.2f}, 評分 {composite_score:.1f}, 安全概率 {safe_prob*100:.0f}%, 年化 {annualized:.0f}%")
                                    else:
                                        ev_contract = best_rec.get('expected_value_per_contract')
                                        pop_val = best_rec.get('probability_of_profit')
                                        if pop_val is None:
                                            pop_val = best_rec.get('win_probability')
                                        ev_txt = f"${float(ev_contract):+.2f}" if ev_contract is not None else "N/A"
                                        pop_txt = f"{float(pop_val)*100:.1f}%" if pop_val is not None else "N/A"
                                        logger.info(f"  {strategy}: 最佳行使價 ${result['best_strike']:.2f}, 評分 {composite_score:.1f}, EV {ev_txt}/張, PoP {pop_txt}")
                        
                        self.analysis_results['module22_optimal_strike'] = optimal_results
                        ranked_forecast = volatility_forecast
                        logger.info("* 模塊22完成: 最佳行使價分析")
                        logger.info(f"  IV環境整合: {iv_environment}")
                    else:
                        logger.info("! 模塊22跳過: 期權鏈數據不足")
                        self.analysis_results['module22_optimal_strike'] = {
                            'status': 'skipped',
                            'reason': '期權鏈數據不足'
                        }
                        self.analysis_results['canonical_option_context'] = {}
                except Exception as exc:
                    logger.warning(f"! 模塊22執行失敗: {exc}")
                    self.analysis_results['module22_optimal_strike'] = {
                        'status': 'error',
                        'reason': str(exc)
                    }
                    self.analysis_results['canonical_option_context'] = {}
            
            # ========== Module 32: 高級組合策略 (Complex Strategies) ==========
            # Phase 3 Item: 位於 Module 22 之後，利用 IV 和預處理過的數據
            report_progress(24, "分析高級組合策略...", "Module 32: 組合策略")
            logger.info("\n→ 運行 Module 32: 高級組合策略分析...")
            try:
                import pandas as pd
                complex_analyzer = ComplexStrategyAnalyzer()
                
                # 準備 DataFrames (從 option_chain_converted 重建)
                calls_df_complex = None
                puts_df_complex = None

                try:
                    coverage_audit = pipeline_diagnostics.assess_chain_completeness(
                        option_chain=option_chain_raw,
                        current_price=current_price,
                        session_type=_current_session,
                        nearby_count=6,
                        normalized_chain=option_chain_converted,
                    )

                    module22_overlay = self.analysis_results.get('module22_optimal_strike', {}) or {}
                    if not isinstance(module22_overlay, dict):
                        module22_overlay = {}
                    module22_overlay['session_type'] = _current_session
                    module22_overlay['execution_mode'] = coverage_audit.get('execution_mode', 'unavailable')
                    module22_overlay['coverage_audit'] = coverage_audit

                    try:
                        strike_surface_analyzer = StrikeSurfaceAnalyzer()
                        current_surface_report = self._build_surface_report_payload(
                            ticker=ticker,
                            analysis_data=analysis_data,
                            option_chain_converted=option_chain_converted,
                        )
                        previous_surface_report = self._resolve_previous_surface_report(
                            ticker=ticker,
                            expiration=analysis_data.get('expiration_date'),
                        )
                        self.analysis_results['strike_surface_diagnostics'] = strike_surface_analyzer.analyze_report(
                            current_report=current_surface_report,
                            previous_report=previous_surface_report,
                            nearby_strikes=2,
                            top_oi=3,
                        )
                    except Exception as exc:
                        logger.warning(f"! Strike surface diagnostics failed: {exc}")
                        self.analysis_results['strike_surface_diagnostics'] = {
                            'status': 'error',
                            'reason': str(exc),
                        }

                    needs_rerun = (
                        _current_session not in ('overnight', 'premarket')
                        and module22_overlay.get('status') in ('skipped', 'error')
                    )

                    if not option_chain_converted['calls'] and not option_chain_converted['puts']:
                        module22_overlay['status'] = 'skipped'
                        module22_overlay['reason'] = 'Option chain is empty'
                    elif coverage_audit.get('execution_mode') in ('unavailable', 'quote_only'):
                        module22_overlay['status'] = 'skipped'
                        module22_overlay['reason'] = '; '.join(coverage_audit.get('reasons') or []) or (
                            'Quote coverage is insufficient for executable strike ranking'
                        )
                    elif needs_rerun:
                        volatility_context = self._get_strategy_volatility_context()
                        iv_rank_value = volatility_context.get('iv_rank')
                        strategies = ['long_call', 'long_put', 'short_call', 'short_put']
                        optimal_results = {}
                        is_index_underlying = ticker.upper() in ['SPX', 'XSP', 'VIX', 'NDX', 'RUT', 'DJX']
                        option_underlying_type = 'index' if is_index_underlying else 'equity'
                        option_style = 'european' if is_index_underlying else 'american'
                        valuation_date = analysis_data.get('analysis_date') or analysis_date_str
                        ex_dividend_date = analysis_data.get('ex_dividend_date')
                        earnings_date = analysis_data.get('next_earnings_date')
                        sr_data = self.analysis_results.get('module1_support_resistance', {})
                        support_resistance_data = None
                        if sr_data:
                            support_resistance_data = {
                                'support_level': sr_data.get('support_level'),
                                'resistance_level': sr_data.get('resistance_level'),
                            }

                        for strategy in strategies:
                            result = optimal_strike_calc.analyze_strikes(
                                ticker=ticker,
                                current_price=current_price,
                                option_chain=option_chain_converted,
                                strategy_type=strategy,
                                days_to_expiration=int(calendar_days_to_expiration),
                                time_to_expiration_years=time_to_expiration_years,
                                iv_rank=iv_rank_value,
                                support_resistance_data=support_resistance_data,
                                enable_max_profit_analysis=True,
                                risk_free_rate=risk_free_rate,
                                dividend_yield=dividend_yield,
                                discrete_dividends=discrete_dividends,
                                borrow_rate=borrow_rate,
                                option_style=option_style,
                                underlying_type=option_underlying_type,
                                ex_dividend_date=ex_dividend_date,
                                valuation_date=valuation_date,
                                earnings_date=earnings_date,
                                volatility_forecast=self.analysis_results.get('module42_volatility_forecast', {}) or {},
                                volatility_surface=self.analysis_results.get('module41_volatility_surface', {}) or {},
                            )
                            result['iv_environment'] = iv_environment
                            result['iv_trading_suggestion'] = iv_trading_suggestion
                            optimal_results[strategy] = result

                        module22_overlay.update(optimal_results)
                        has_ranked_recommendations = any(
                            (optimal_results.get(strategy, {}).get('top_recommendations') or [])
                            for strategy in strategies
                        )
                        has_analyzed_strikes = any(
                            (optimal_results.get(strategy, {}).get('total_analyzed') or 0) > 0
                            for strategy in strategies
                        )
                        if has_ranked_recommendations or has_analyzed_strikes:
                            module22_overlay['status'] = 'success'
                            module22_overlay.pop('reason', None)
                        else:
                            module22_overlay['status'] = 'skipped'
                            module22_overlay['reason'] = (
                                'Module 22 produced no provisional strikes after frozen-session rerun'
                            )
                        logger.info(
                            "Module 22 overlay recomputed strike ranking in %s mode",
                            module22_overlay.get('execution_mode'),
                        )

                    module22_overlay['ranking_stability'] = pipeline_diagnostics.build_ranking_stability(module22_overlay)
                    self.analysis_results['module22_optimal_strike'] = module22_overlay
                    self._sync_canonical_context_dependents(
                        option_chain=option_chain_converted,
                        analysis_data=analysis_data,
                        current_price=current_price,
                        analysis_date_str=analysis_date_str,
                        default_num_contracts=default_num_contracts,
                    )

                except Exception as exc:
                    logger.warning(f"! Module 22 coverage overlay failed: {exc}")

                if option_chain_converted.get('calls'):
                    calls_df_complex = pd.DataFrame(option_chain_converted['calls'])
                if option_chain_converted.get('puts'):
                    puts_df_complex = pd.DataFrame(option_chain_converted['puts'])
                    
                if calls_df_complex is not None and not calls_df_complex.empty and \
                   puts_df_complex is not None and not puts_df_complex.empty:
                    is_index_underlying = ticker.upper() in ['SPX', 'XSP', 'VIX', 'NDX', 'RUT', 'DJX']
                    option_underlying_type = 'index' if is_index_underlying else 'equity'
                    option_style = 'european' if is_index_underlying else 'american'
                    valuation_date = analysis_data.get('analysis_date') or analysis_date_str
                    ex_dividend_date = analysis_data.get('ex_dividend_date')

                    # R2-H04: Extract upcoming dividend amount & same-strike put map for M29 & M32
                    _upcoming_div_amount = self._safe_float(analysis_data.get('dividend_event_amount'))
                    if _upcoming_div_amount is None and discrete_dividends:
                        _valid_divs_m29 = sorted(
                            [(float(td), float(amt)) for td, amt in discrete_dividends if 0 < float(td) <= float(time_to_expiration_years) and float(amt) > 0],
                            key=lambda x: x[0],
                        )
                        if _valid_divs_m29:
                            _upcoming_div_amount = _valid_divs_m29[0][1]
                    _put_prices_m29 = complex_analyzer._build_put_price_map(puts_df_complex)

                    # R2-H04: Wire M29 exact D > P early-assignment assessment into analysis_results
                    try:
                        from calculation_layer.module29_short_option_analysis import ShortOptionAnalyzer as _M29Analyzer
                        _m29_strike = strike_price if (strike_price and strike_price > 0) else (
                            self._safe_float((option_chain_converted.get('calls') or [{}])[0].get('strike'))
                        )
                        _m29_call_prem = call_short_entry_premium or call_last_price or 0.0
                        if _m29_strike and _m29_strike > 0:
                            _m29_corr_put = _put_prices_m29.get(float(_m29_strike))
                            if _m29_corr_put is None:
                                _m29_corr_put = next(
                                    (px for k_p, px in _put_prices_m29.items() if abs(k_p - float(_m29_strike)) < 1e-4),
                                    None,
                                )
                            self.analysis_results['module29_short_option_analysis'] = _M29Analyzer().assess_assignment_risk(
                                stock_price=current_price,
                                strike_price=float(_m29_strike),
                                premium=float(_m29_call_prem),
                                days_to_expiration=max(0, int(calendar_days_to_expiration)),
                                option_type='call',
                                option_style=option_style,
                                underlying_type=option_underlying_type,
                                ex_dividend_date=ex_dividend_date,
                                valuation_date=valuation_date,
                                dividend_amount=_upcoming_div_amount,
                                corresponding_put_price=_m29_corr_put,
                                risk_free_rate=float(risk_free_rate if risk_free_rate is not None else 0.045),
                            )
                    except Exception as _m29_exc:
                        logger.debug("M29 assignment risk assessment skipped: %s", _m29_exc)
                    
                    # 1. 垂直價差
                    vertical_results = complex_analyzer.analyze_vertical_spreads(
                        calls_df_complex, puts_df_complex, current_price,
                        days_to_expiration=int(calendar_days_to_expiration),
                        time_to_expiration_years=time_to_expiration_years,
                        risk_free_rate=risk_free_rate,
                        dividend_yield=dividend_yield,
                        option_style=option_style,
                        underlying_type=option_underlying_type,
                        ex_dividend_date=ex_dividend_date,
                        valuation_date=valuation_date,
                        dividend_amount=_upcoming_div_amount,
                        corresponding_put_prices=_put_prices_m29,
                    )
                    
                    # 2. 鐵兀鷹
                    condor_results = complex_analyzer.analyze_iron_condor(
                        calls_df_complex, puts_df_complex, current_price,
                        days_to_expiration=int(calendar_days_to_expiration),
                        time_to_expiration_years=time_to_expiration_years,
                        risk_free_rate=risk_free_rate,
                        dividend_yield=dividend_yield,
                        option_style=option_style,
                        underlying_type=option_underlying_type,
                        ex_dividend_date=ex_dividend_date,
                        valuation_date=valuation_date,
                        dividend_amount=_upcoming_div_amount,
                        corresponding_put_prices=_put_prices_m29,
                    )
                    
                    # 3. 跨式/寬跨式
                    straddle_results = complex_analyzer.analyze_straddle_strangle(
                        calls_df_complex, puts_df_complex, current_price,
                        days_to_expiration=int(calendar_days_to_expiration),
                        time_to_expiration_years=time_to_expiration_years,
                        risk_free_rate=risk_free_rate,
                        dividend_yield=dividend_yield,
                        option_style=option_style,
                        underlying_type=option_underlying_type,
                        ex_dividend_date=ex_dividend_date,
                        valuation_date=valuation_date,
                    )
                    
                    _m32_bull_put = [s.to_dict() for s in vertical_results.get('bull_put', [])]
                    _m32_bear_call = [s.to_dict() for s in vertical_results.get('bear_call', [])]
                    _m32_condors = [s.to_dict() for s in condor_results]
                    _m32_straddles = [s.to_dict() for s in straddle_results.get('straddle', [])]
                    _m32_strangles = [s.to_dict() for s in straddle_results.get('strangle', [])]
                    _m32_total = len(_m32_bull_put) + len(_m32_bear_call) + len(_m32_condors) + len(_m32_straddles) + len(_m32_strangles)
                    self.analysis_results['module32_complex_strategies'] = {
                        'status': 'success' if _m32_total > 0 else 'unavailable',
                        **({} if _m32_total > 0 else {'reason': 'no_strategy_passed_pricing_or_delta_filters'}),
                        'total_strategies': _m32_total,
                        'vertical': {
                            'bull_put': _m32_bull_put,
                            'bear_call': _m32_bear_call
                        },
                        'vertical_spreads': {
                            'bull_put': _m32_bull_put,
                            'bear_call': _m32_bear_call
                        },
                        'iron_condor': _m32_condors,
                        'iron_condors': _m32_condors,
                        'straddle_strangle': {
                            'straddle': _m32_straddles,
                            'strangle': _m32_strangles
                        },
                        'straddles': _m32_straddles,
                        'strangles': _m32_strangles,
                    }
                    self.analysis_results['quote_based_payoff'] = pipeline_diagnostics.build_quote_based_payoffs(
                        option_chain=option_chain_converted,
                        current_price=current_price,
                        module22_results=self.analysis_results.get('module22_optimal_strike', {}),
                        vertical_results=vertical_results,
                    )
                    
                    logger.info(f"* 模塊32完成: 高級組合策略")
                    logger.info(f"  Bull Put: {len(vertical_results.get('bull_put', []))} | Bear Call: {len(vertical_results.get('bear_call', []))}")
                    logger.info(f"  Iron Condor: {len(condor_results)}")
                    logger.info(f"  Straddle/Strangle: {len(straddle_results.get('straddle', [])) + len(straddle_results.get('strangle', []))}")
                    
                else:
                    logger.warning("! 模塊32跳過: 數據不足 (DataFrame 為空)")
                    self.analysis_results['module32_complex_strategies'] = {'status': 'skipped', 'reason': 'Data unavailable'}
                    self.analysis_results['quote_based_payoff'] = pipeline_diagnostics.build_quote_based_payoffs(
                        option_chain=option_chain_converted,
                        current_price=current_price,
                        module22_results=self.analysis_results.get('module22_optimal_strike', {}),
                        vertical_results={},
                    )
                    
            except Exception as exc:
                logger.warning(f"! 模塊32執行失敗: {exc}")
                import traceback
                traceback.print_exc()
                self.analysis_results['module32_complex_strategies'] = {'status': 'error', 'reason': str(exc)}
                try:
                    self.analysis_results['quote_based_payoff'] = pipeline_diagnostics.build_quote_based_payoffs(
                        option_chain=option_chain_converted,
                        current_price=current_price,
                        module22_results=self.analysis_results.get('module22_optimal_strike', {}),
                        vertical_results={},
                    )
                except Exception:
                    self.analysis_results['quote_based_payoff'] = {'status': 'error', 'reason': str(exc)}

            # ========== 模塊24: 技術方向分析 ==========
            # Module 25: 波動率微笑分析
            report_progress(26, "分析波動率微笑...", "Module 25: 波動率微笑")
            logger.info("\n→ 運行 Module 25: 波動率微笑分析...")
            try:
                if option_chain and 'calls' in option_chain and 'puts' in option_chain:
                    # 準備期權鏈數據
                    calls_list = option_chain['calls'].to_dict('records') if hasattr(option_chain['calls'], 'to_dict') else option_chain['calls']
                    puts_list = option_chain['puts'].to_dict('records') if hasattr(option_chain['puts'], 'to_dict') else option_chain['puts']
                    
                    smile_analyzer = VolatilitySmileAnalyzer()
                    smile_result = smile_analyzer.analyze_smile(
                        option_chain={'calls': calls_list, 'puts': puts_list},
                        current_price=current_price,
                        time_to_expiration=time_to_expiration_years,
                        risk_free_rate=risk_free_rate
                    )
                    
                    self.analysis_results['module25_volatility_smile'] = smile_result.to_dict()
                    try:
                        surface_rows = []
                        for side_list in (calls_list, puts_list):
                            side_df = pd.DataFrame(side_list)
                            if side_df.empty or 'strike' not in side_df.columns:
                                continue
                            if 'impliedVolatility' in side_df.columns and 'implied_volatility' not in side_df.columns:
                                side_df = side_df.rename(columns={'impliedVolatility': 'implied_volatility'})
                            if 'implied_volatility' not in side_df.columns:
                                continue
                            side_df['dte'] = int(calendar_days_to_expiration)
                            surface_rows.append(side_df[['strike', 'dte', 'implied_volatility']].copy())

                        if surface_rows:
                            surface_df = pd.concat(surface_rows, ignore_index=True)
                            surface_model = VolatilitySurface()
                            if surface_model.fit_surface(
                                surface_df,
                                current_price,
                                risk_free_rate=risk_free_rate,
                                dividend_yield=dividend_yield,
                                borrow_rate=borrow_rate,
                            ):
                                m41_desc = surface_model.describe(
                                    current_stock_price=current_price,
                                    dte=int(calendar_days_to_expiration),
                                )
                                try:
                                    m41_desc['implied_rnd'] = surface_model.build_implied_rnd(
                                        time_to_expiration_days=int(calendar_days_to_expiration),
                                        current_stock_price=current_price,
                                    )
                                except Exception as rnd_exc:
                                    logger.debug("M41 implied RND skipped: %s", rnd_exc)
                                self.analysis_results['module41_volatility_surface'] = m41_desc
                                # M-02: Compute Shadow Delta using the contract's OWN strike slope (not ATM slope)
                                # and verify Vega unit before passing to calculate_shadow_delta
                                _target_k_slope = float(strike_price) if (strike_price and strike_price > 0) else float(current_price)
                                slope_per_dollar = surface_model.estimate_local_iv_slope_per_dollar(
                                    strike=_target_k_slope,
                                    time_to_expiration_days=int(calendar_days_to_expiration),
                                    current_stock_price=current_price,
                                )
                                if slope_per_dollar is None:
                                    slope_per_dollar = m41_desc.get('atm_local_iv_slope_per_dollar')
                                m16_res = self.analysis_results.get('module16_greeks')
                                if slope_per_dollar is not None and isinstance(m16_res, dict):
                                    for side_key in ('call', 'put'):
                                        side_g = m16_res.get(side_key)
                                        if isinstance(side_g, dict) and side_g.get('delta') is not None and side_g.get('vega') is not None:
                                            try:
                                                _v_raw = float(side_g['vega'])
                                                # R2-M06: Tighten Vega unit heuristic against theoretical ATM max per-1%-vol Vega (0.004 * S * sqrt(T))
                                                _v_unit_cap = max(
                                                    0.5,
                                                    0.02 * float(current_price) * math.sqrt(max(float(time_to_expiration_years), 1e-4)),
                                                )
                                                _v_per_1pct = (_v_raw / 100.0) if abs(_v_raw) > _v_unit_cap else _v_raw
                                                side_g['shadow_delta'] = round(
                                                    GreeksCalculator.calculate_shadow_delta(
                                                        side_g['delta'], _v_per_1pct, slope_per_dollar
                                                    ),
                                                    6,
                                                )
                                            except Exception:
                                                pass
                            else:
                                self.analysis_results['module41_volatility_surface'] = {
                                    'status': 'unavailable',
                                    'fit_mode': 'unavailable',
                                    'reason': 'surface_fit_failed',
                                }
                    except Exception as exc:
                        logger.warning(f"! Module 41 surface summary failed: {exc}")
                        self.analysis_results['module41_volatility_surface'] = {
                            'status': 'error',
                            'reason': str(exc),
                        }
                    
                    atm_iv_text = f"{smile_result.atm_iv * 100:.2f}%" if smile_result.atm_iv is not None else "N/A"
                    logger.info(f"  ATM IV: {atm_iv_text}")
                    if smile_result.skew is not None:
                        logger.info("  Skew: %.2f%% (%s)", smile_result.skew * 100, smile_result.skew_type)
                    logger.info(f"  微笑形狀: {smile_result.smile_shape}")
                    logger.info(f"  IV 環境: {smile_result.iv_environment}")
                    if smile_result.anomaly_count > 0:
                        logger.warning(f"  定價異常: {smile_result.anomaly_count} 個")
                    logger.info("* 模塊25完成: 波動率微笑分析")
                else:
                    logger.warning("! 模塊25跳過: 期權鏈數據不完整")
                    self.analysis_results['module25_volatility_smile'] = {
                        'status': 'skipped',
                        'reason': '期權鏈數據不完整'
                    }
            except Exception as exc:
                logger.warning(f"! 模塊25執行失敗: {exc}")
                import traceback
                traceback.print_exc()
                self.analysis_results['module25_volatility_smile'] = {
                    'status': 'error',
                    'reason': str(exc)
                }
            
            # Module 26: Long 期權成本效益分析
            report_progress(27, "分析 Long 期權成本效益...", "Module 26: Long期權分析")
            logger.info("\n→ 運行 Module 26: Long 期權成本效益分析...")
            try:
                long_analyzer = LongOptionAnalyzer()
                
                # 優先使用用戶指定的行使價，否則使用 ATM
                requested_strike = self._safe_float(strike)
                target_strike = requested_strike if requested_strike and requested_strike > 0 else None
                
                contract_contexts = self.analysis_results.get('canonical_option_context', {}) or {}
                call_context = copy.deepcopy((contract_contexts.get('long_call') or {}))
                put_context = copy.deepcopy((contract_contexts.get('long_put') or {}))
                target_call = copy.deepcopy(call_context.get('contract')) if call_context else None
                target_put = copy.deepcopy(put_context.get('contract')) if put_context else None
                
                if (not target_call or not target_put) and option_chain:
                    calls_df = option_chain['calls']
                    puts_df = option_chain['puts']
                    calls_list = calls_df.to_dict('records') if hasattr(calls_df, 'to_dict') else list(calls_df or [])
                    puts_list = puts_df.to_dict('records') if hasattr(puts_df, 'to_dict') else list(puts_df or [])
                    module22_results = self.analysis_results.get('module22_optimal_strike', {}) or {}
                    if not target_call:
                        preferred_call_strike = self._resolve_module22_recommendation_strike(
                            'long_call', module22_results.get('long_call', {})
                        )
                        target_call = self._find_contract_by_strike(
                            calls_list, preferred_strike=preferred_call_strike
                        )
                    if not target_put:
                        preferred_put_strike = self._resolve_module22_recommendation_strike(
                            'long_put', module22_results.get('long_put', {})
                        )
                        target_put = self._find_contract_by_strike(
                            puts_list, preferred_strike=preferred_put_strike
                        )
                
                if target_call and target_put:
                    self._merge_option_contract_metrics(
                        target_call,
                        self.analysis_results.get('module16_greeks', {}).get('call'),
                        self.analysis_results.get('module17_implied_volatility', {}).get('call'),
                    )
                    self._merge_option_contract_metrics(
                        target_put,
                        self.analysis_results.get('module16_greeks', {}).get('put'),
                        self.analysis_results.get('module17_implied_volatility', {}).get('put'),
                    )

                    call_premium, call_premium_basis = self._resolve_entry_quote_from_contract(
                        target_call, entry_side='buy',
                    )
                    put_premium, put_premium_basis = self._resolve_entry_quote_from_contract(
                        target_put, entry_side='buy',
                    )
                    
                    # 獲取 Greeks
                    call_delta = self._safe_float(target_call.get('delta'))
                    put_delta = self._safe_float(target_put.get('delta'))
                    call_theta = self._safe_float(target_call.get('theta'))
                    put_theta = self._safe_float(target_put.get('theta'))
                    
                    # 獲取 IV (轉換為小數格式)
                    call_iv_decimal = self._option_iv_decimal(target_call)
                    put_iv_decimal = self._option_iv_decimal(target_put)
                    direction_bias = None
                    direction_confidence = None
                    if technical_direction:
                        direction_bias = getattr(technical_direction, 'combined_direction', None)
                        direction_confidence = getattr(technical_direction, 'confidence', None)
                    elif self.analysis_results.get('module24_technical_direction'):
                        direction_data = self.analysis_results.get('module24_technical_direction', {})
                        direction_bias = direction_data.get('combined_direction')
                        direction_confidence = direction_data.get('confidence')
                    
                    hv_context = self.analysis_results.get('module18_historical_volatility') or {}
                    hv_results = hv_context.get('hv_results') or {}
                    hv30 = hv_results.get(30) or hv_results.get('30') or {}
                    realized_hv = self._safe_float(hv30.get('historical_volatility'))
                    iv_rank = self._safe_float(hv_context.get('iv_rank'))
                    rank_validation = (hv_context.get('iv_rank_details') or {}).get('validation') or {}
                    if rank_validation.get('is_valid') is False:
                        iv_rank = None

                    # 分析 Long Call 和 Long Put
                    module26_result = long_analyzer.analyze_both(
                        stock_price=current_price,
                        call_strike=target_call.get('strike', target_strike),
                        call_premium=call_premium,
                        put_strike=target_put.get('strike', target_strike),
                        put_premium=put_premium,
                        days_to_expiration=(
                            self._safe_int(days_to_expiration)
                            if self._safe_int(days_to_expiration) is not None
                            else 0
                        ),
                        call_delta=call_delta,
                        put_delta=put_delta,
                        call_theta=call_theta,
                        put_theta=put_theta,
                        call_iv=call_iv_decimal,
                        put_iv=put_iv_decimal,
                        call_contract_size=resolve_contract_multiplier(target_call or {})[0],
                        put_contract_size=resolve_contract_multiplier(target_put or {})[0],
                        iv_rank=iv_rank,
                        realized_volatility_pct=realized_hv * 100.0 if realized_hv is not None else None,
                        direction_bias=direction_bias,
                        direction_confidence=direction_confidence
                    )

                    module26_result.setdefault('contract_context', {})
                    module26_result['contract_context']['long_call'] = {
                        **copy.deepcopy(call_context),
                        'premium_per_share': call_premium,
                        'premium_basis': call_premium_basis,
                    }
                    module26_result['contract_context']['long_put'] = {
                        **copy.deepcopy(put_context),
                        'premium_per_share': put_premium,
                        'premium_basis': put_premium_basis,
                    }

                    for strategy_key, context, premium_basis in (
                        ('long_call', call_context, call_premium_basis),
                        ('long_put', put_context, put_premium_basis),
                    ):
                        strategy_result = module26_result.get(strategy_key) or {}
                        input_payload = strategy_result.get('input') or {}
                        input_payload['selection_source'] = context.get('selection_source')
                        input_payload['premium_basis'] = premium_basis
                        input_payload['contract_expiration'] = context.get('expiration')
                        input_payload['contract_open_interest'] = context.get('open_interest')
                        input_payload['contract_volume'] = context.get('volume')
                        input_payload['contract_bid'] = context.get('bid')
                        input_payload['contract_ask'] = context.get('ask')
                        input_payload['contract_last_price'] = context.get('last_price')
                        input_payload['contract_mark_price'] = context.get('mark_price')
                        contract = target_call if strategy_key == 'long_call' else target_put
                        input_payload['iv_source'] = (
                            contract.get('iv_source')
                            or contract.get('iv_source_effective')
                            or contract.get('greeks_source')
                            or contract.get('data_source')
                            or ('unavailable' if input_payload.get('iv') is None else 'contract_iv')
                        )
                        input_payload['iv_unit'] = 'decimal' if input_payload.get('iv') is not None else None
                        strategy_result['input'] = input_payload
                    
                    self.analysis_results['module26_long_option_analysis'] = module26_result
                    
                    # 輸出摘要
                    call_result = module26_result.get('long_call') or {}
                    put_result = module26_result.get('long_put') or {}
                    call_score_data = call_result.get('score') or {}
                    put_score_data = put_result.get('score') or {}
                    call_score = call_score_data.get('total_score')
                    put_score = put_score_data.get('total_score')
                    better = (module26_result.get('comparison') or {}).get('better_choice')

                    logger.info(
                        "  Long Call 評分: %s (%s)",
                        call_score if call_score is not None else '不可用',
                        call_score_data.get('grade', call_result.get('status', '不可用')),
                    )
                    logger.info(
                        "  Long Put 評分: %s (%s)",
                        put_score if put_score is not None else '不可用',
                        put_score_data.get('grade', put_result.get('status', '不可用')),
                    )
                    logger.info(f"  推薦: {better}")
                    logger.info("* 模塊26完成: Long 期權成本效益分析")
                else:
                    logger.warning("! 模塊26跳過: 無法獲取指定行使價期權數據")
                    self.analysis_results['module26_long_option_analysis'] = {
                        'status': 'skipped',
                        'reason': '無法獲取指定行使價期權數據'
                    }
            except Exception as exc:
                logger.warning(f"! 模塊26執行失敗: {exc}")
                import traceback
                traceback.print_exc()
                self.analysis_results['module26_long_option_analysis'] = {
                    'status': 'error',
                    'reason': str(exc)
                }
            
            # Module 27: 多到期日比較分析（增強版 - 所有到期日 + 四種策略）
            report_progress(28, "比較多個到期日...", "Module 27: 多到期日比較")
            logger.info("\n→ 運行 Module 27: 多到期日比較分析（增強版）...")
            try:
                multi_expiry_analyzer = MultiExpiryAnalyzer()
                
                # 獲取所有可用到期日
                all_expirations = [
                    self._normalize_expiration_text(item)
                    for item in (self.fetcher.get_option_expirations(ticker) or [])
                    if self._normalize_expiration_text(item)
                ]
                
                # 如果啟用 monthly_only，過濾到標準月度到期日
                if monthly_only:
                    try:
                        from utils.trading_days import is_third_friday
                        original_count = len(all_expirations)
                        all_expirations = [exp for exp in all_expirations if is_third_friday(exp)]
                        logger.info(f"  Monthly-only (Module 27): 從 {original_count} 個過濾到 {len(all_expirations)} 個標準月度到期日")
                    except Exception as e:
                        logger.warning(f"  Monthly-only filter checking failed: {e}")

                logger.info(f"  獲取到 {len(all_expirations)} 個可用到期日")
                
                # 檢查是否有用戶選擇的到期日
                user_selected = list(getattr(self, 'selected_expirations', None) or [])
                if not user_selected and explicit_user_expiration:
                    user_selected = [explicit_user_expiration]
                
                # 未指定到期日：只掃描 30–90 個日曆日；明確指定到期日：
                # 只要該日期仍在 IBKR 列表且尚未收市，保留明確請求，不默默改用近月/ATM。
                # from datetime import timedelta  # Redundant, already imported globally
                try:
                    from utils.options_calendar import (
                        EASTERN,
                        remaining_trading_sessions,
                        select_listed_expirations,
                        time_to_option_expiration_years,
                    )
                    expiry_selection_time = datetime.now(EASTERN)
                    today = expiry_selection_time.date()
                except Exception:
                    expiry_selection_time = datetime.now()
                    today = datetime.now().date()
                    remaining_trading_sessions = None
                    select_listed_expirations = None
                    time_to_option_expiration_years = None
                max_days = 90
                if select_listed_expirations is not None:
                    valid_expirations = select_listed_expirations(
                        all_expirations,
                        now=expiry_selection_time,
                        min_days=30,
                        max_days=max_days,
                        requested_expirations=user_selected or None,
                        market_calendar=market_calendar,
                    )
                else:
                    # Keep a strict fallback only if the local calendar helper
                    # cannot import. It still enforces the 30–90 calendar-day
                    # default and never fabricates an expiry horizon.
                    valid_expirations = []
                    for exp_str in all_expirations:
                        try:
                            exp_date = datetime.strptime(exp_str, '%Y-%m-%d').date()
                            days_diff = (exp_date - today).days
                            expiry_time_years = max(days_diff, 0) / 365.0
                            if expiry_time_years <= 0:
                                continue
                            if user_selected:
                                if days_diff < 0 or exp_str not in user_selected:
                                    continue
                            elif not (30 <= days_diff <= max_days):
                                continue
                            valid_expirations.append((exp_str, days_diff))
                        except ValueError:
                            continue
                
                # 按天數排序
                valid_expirations.sort(key=lambda x: x[1])
                market_expirations_within_90_days = len(valid_expirations)
                logger.info(
                    "  到期日篩選: %s，共 %s 個",
                    "用戶明確指定日期" if user_selected else f"默認 {30}–{max_days} 個日曆日",
                    market_expirations_within_90_days,
                )
                
                # 如果用戶選擇了特定到期日，優先使用
                if user_selected and len(user_selected) > 0:
                    logger.info(f"  用戶選擇了 {len(user_selected)} 個到期日進行比較")
                    # 過濾出用戶選擇的有效到期日
                    user_valid = [(exp, days) for exp, days in valid_expirations if exp in user_selected]
                    if user_valid:
                        valid_expirations = user_valid
                        logger.info(f"  使用用戶選擇的 {len(valid_expirations)} 個到期日")

                expirations_selected_for_analysis = len(valid_expirations)
                
                if valid_expirations:
                    # 收集每個到期日的期權數據
                    expiration_data = []
                    option_chain_by_expiry = {}
                    strike_scope_by_expiration = {}
                    contract_contexts = self.analysis_results.get('canonical_option_context', {}) or {}

                    def _records(value):
                        if value is None:
                            return []
                        if hasattr(value, 'to_dict'):
                            try:
                                return value.to_dict('records')
                            except TypeError:
                                return value.to_dict(orient='records')
                        return [dict(item) for item in value if isinstance(item, dict)]

                    def _dataframe(value):
                        import pandas as pd
                        if isinstance(value, pd.DataFrame):
                            return value.copy()
                        return pd.DataFrame(_records(value))

                    initial_strike_scope = str(
                        (analysis_data.get('option_chain') or {}).get('strike_scope')
                        or 'unknown'
                    )
                    
                    # 首先檢查是否已有當前到期日的數據（避免重複請求）
                    # 不依賴 atm_call/atm_put（未帶 --strike 時兩者為空 dict）
                    current_exp = analysis_data.get('expiration_date')
                    _init_calls = _records(option_chain_converted.get('calls', []))
                    _init_puts = _records(option_chain_converted.get('puts', []))
                    if current_exp and _init_calls and _init_puts:
                        _eff_atm_call = copy.deepcopy(atm_call) if atm_call else min(
                            _init_calls, key=lambda r: abs(float(r.get('strike') or 0) - float(current_price or 0))
                        )
                        _eff_atm_put = copy.deepcopy(atm_put) if atm_put else min(
                            _init_puts, key=lambda r: abs(float(r.get('strike') or 0) - float(current_price or 0))
                        )
                        current_expiration_day = datetime.strptime(str(current_exp)[:10], '%Y-%m-%d').date()
                        current_calendar_days = (current_expiration_day - today).days
                        current_trading_days = (
                            remaining_trading_sessions(
                                current_exp,
                                now=expiry_selection_time,
                                market_calendar=market_calendar,
                            )
                            if remaining_trading_sessions is not None
                            else max(0, int(round(current_calendar_days * 5 / 7)))
                        )
                        current_days = max(0, current_calendar_days)
                        current_time_to_expiration_years = (
                            time_to_option_expiration_years(
                                current_exp,
                                now=expiry_selection_time,
                                market_calendar=market_calendar,
                            )
                            if time_to_option_expiration_years is not None
                            else max(current_calendar_days, 0) / 365.0
                        )
                        if current_time_to_expiration_years > 0:
                            current_chain = {
                                'calls': copy.deepcopy(_init_calls),
                                'puts': copy.deepcopy(_init_puts),
                            }
                            current_scope = initial_strike_scope
                            # A bounded initial chain must not be presented as a
                            # complete strike universe. Refresh only the selected
                            # expiry with the provider's explicit all-strikes flag.
                            if current_exp in {exp for exp, _ in valid_expirations} and current_scope != 'all_available':
                                try:
                                    refreshed_chain, refreshed_scope = self._get_option_chain_for_candidate_scan(
                                        ticker, str(current_exp), current_price
                                    )
                                    if refreshed_chain:
                                        current_chain = {
                                            'calls': copy.deepcopy(refreshed_chain.get('calls') or []),
                                            'puts': copy.deepcopy(refreshed_chain.get('puts') or []),
                                        }
                                        current_scope = refreshed_scope
                                except Exception as exc:
                                    logger.warning(
                                        "    無法更新 %s 的完整行使價集合，保留初始資料: %s",
                                        current_exp,
                                        exc,
                                    )
                            option_chain_by_expiry[str(current_exp)] = current_chain
                            strike_scope_by_expiration[str(current_exp)] = current_scope
                            # 只有當用戶沒有選擇特定到期日，或當前到期日在用戶選擇中時才添加
                            if not user_selected or current_exp in user_selected:
                                expiration_data.append({
                                    'expiration': current_exp,
                                    'days': current_days,
                                    'trading_days': current_trading_days,
                                    'calendar_days': current_calendar_days,
                                    'time_to_expiration_years': current_time_to_expiration_years,
                                    'calls': copy.deepcopy(current_chain['calls']),
                                    'puts': copy.deepcopy(current_chain['puts']),
                                    'atm_call': _eff_atm_call,
                                    'atm_put': _eff_atm_put,
                                    'strike_scope': current_scope,
                                })
                                logger.info(
                                    "    ✓ %s (%s calendar days, %s trading days): strike scope=%s",
                                    current_exp,
                                    current_calendar_days,
                                    current_trading_days,
                                    current_scope,
                                )
                    
                    # 限制額外請求的到期日數量（避免 API 限制）
                    # 如果用戶選擇了特定到期日，則獲取所有選擇的到期日
                    max_additional_requests = len(user_selected) if user_selected else len(valid_expirations)
                    additional_count = 0
                    
                    for exp_str, days_diff in valid_expirations:
                        # 跳過已載入數據的到期日
                        if str(exp_str) in option_chain_by_expiry:
                            continue
                        
                        # 檢查是否達到請求限制（僅在非用戶選擇模式下限制）
                        if not user_selected and additional_count >= max_additional_requests:
                            logger.info(f"    已達到額外請求限制 ({max_additional_requests})，跳過剩餘到期日")
                            break
                        
                        try:
                            # 獲取該到期日的完整上市行使價集合；若舊式測試
                            # fetcher 不接受 include_all_strikes，helper 會明確
                            # 標記為 legacy_bounded，報告不會誤稱完整覆蓋。
                            exp_chain, strike_scope = self._get_option_chain_for_candidate_scan(
                                ticker, exp_str, current_price
                            )
                            if not exp_chain:
                                continue

                            option_chain_by_expiry[str(exp_str)] = {
                                'calls': copy.deepcopy(exp_chain.get('calls') or []),
                                'puts': copy.deepcopy(exp_chain.get('puts') or []),
                            }
                            strike_scope_by_expiration[str(exp_str)] = strike_scope
                            
                            calls_df = _dataframe(exp_chain.get('calls'))
                            puts_df = _dataframe(exp_chain.get('puts'))
                            
                            if calls_df.empty or puts_df.empty:
                                continue
                            
                            # 找到 ATM 期權（最接近當前股價的行使價）
                            # BR-02 Fix: Create isolated working copies to avoid mutating shared DataFrames
                            calls_work = calls_df.copy()
                            puts_work = puts_df.copy()
                            
                            calls_work['strike_diff'] = abs(calls_work['strike'] - current_price)
                            puts_work['strike_diff'] = abs(puts_work['strike'] - current_price)
                            
                            atm_call_row = calls_work.loc[calls_work['strike_diff'].idxmin()]
                            atm_put_row = puts_work.loc[puts_work['strike_diff'].idxmin()]
                            
                            exp_data = {
                                'expiration': exp_str,
                                'days': days_diff,
                                'trading_days': (
                                    remaining_trading_sessions(
                                        exp_str,
                                        now=expiry_selection_time,
                                        market_calendar=market_calendar,
                                    )
                                    if remaining_trading_sessions is not None
                                    else max(0, int(round(days_diff * 5 / 7)))
                                ),
                                'calendar_days': days_diff,
                                'time_to_expiration_years': self._build_expiration_context(
                                    exp_str, now=expiry_selection_time, market_calendar=market_calendar,
                                    uses_trading_day_count=bool(trading_calc),
                                )['time_to_expiration_years'],
                                'calls': _records(calls_df),
                                'puts': _records(puts_df),
                                'atm_call': atm_call_row.to_dict(),
                                'atm_put': atm_put_row.to_dict(),
                                'strike_scope': strike_scope or 'unknown',
                            }
                            expiration_data.append(exp_data)
                            additional_count += 1
                            logger.info(
                                "    ✓ %s (%s calendar days): ATM strike $%.2f; strike scope=%s",
                                exp_str,
                                days_diff,
                                float(atm_call_row['strike']),
                                strike_scope or 'unknown',
                            )
                            
                        except Exception as e:
                            logger.warning(f"    x {exp_str}: 獲取數據失敗 - {e}")
                            # 如果遇到 429 錯誤，停止請求
                            if '429' in str(e) or 'rate limit' in str(e).lower():
                                logger.warning("    遇到 API 速率限制，停止額外請求")
                                break
                            continue
                    
                    logger.info(f"  成功獲取 {len(expiration_data)} 個到期日的期權數據")
                    
                    if expiration_data:
                        # 按天數排序
                        expiration_data.sort(key=lambda x: x['days'])
                        
                        # 分析所有四種策略
                        strategy_types = ['long_call', 'long_put', 'short_call', 'short_put']
                        all_strategy_results = {}
                        
                        volatility_context = self._get_strategy_volatility_context()
                        module18 = self.analysis_results.get('module18_historical_volatility', {}) or {}
                        hv_results = module18.get('hv_results', {}) or {}
                        hv30 = hv_results.get(30) or hv_results.get('30') or {}
                        hv30_value = None
                        hv30_percent = None
                        if isinstance(hv30, dict):
                            hv30_value = self._safe_float(hv30.get('historical_volatility'))
                            hv30_percent = self._safe_float(hv30.get('historical_volatility_percent'))
                        if hv30_value is not None:
                            volatility_context['historical_volatility'] = hv30_value
                        if hv30_percent is not None:
                            volatility_context['historical_volatility_percent'] = hv30_percent
                        volatility_context['earnings_date'] = analysis_data.get('next_earnings_date')
                        volatility_context['valuation_date'] = analysis_data.get('analysis_date') or analysis_date_str
                        volatility_context['underlying_type'] = 'index' if ticker.upper() in ['SPX', 'XSP', 'VIX', 'NDX', 'RUT', 'DJX'] else 'equity'

                        # Full contract comparison is deliberately kept
                        # separate from Module 27's expiry heuristic.  It
                        # enumerates every returned strike and reports four
                        # strategy leaderboards with explicit quote gates.
                        try:
                            from calculation_layer.option_candidate_comparator import OptionCandidateComparator

                            direction_payload = self.analysis_results.get('module24_technical_direction') or {}
                            if not isinstance(direction_payload, dict):
                                direction_payload = {
                                    'combined_direction': getattr(direction_payload, 'combined_direction', None),
                                    'confidence': getattr(direction_payload, 'confidence', None),
                                }
                            raw_direction = str(
                                direction_payload.get('combined_direction')
                                or direction_payload.get('direction')
                                or 'neutral'
                            ).strip().lower()
                            candidate_direction = (
                                'bullish' if raw_direction in {'call', 'bullish', 'up'}
                                else 'bearish' if raw_direction in {'put', 'bearish', 'down'}
                                else 'neutral'
                            )
                            confidence_value = direction_payload.get('confidence')
                            if isinstance(confidence_value, str):
                                confidence_strength = {
                                    'high': 0.65,
                                    'medium': 0.40,
                                    'low': 0.20,
                                }.get(confidence_value.strip().lower(), 0.30)
                            else:
                                confidence_strength = self._safe_float(confidence_value)
                                if confidence_strength is None:
                                    confidence_strength = 0.30
                                if confidence_strength > 1.0:
                                    confidence_strength /= 100.0
                                confidence_strength = max(0.0, min(1.0, confidence_strength))
                            fallback_volatility = (
                                volatility_context.get('historical_volatility')
                                or (hv30_percent / 100.0 if hv30_percent is not None else None)
                            )
                            # W-06 & R2-H03: Refit multi-expiry M41 Volatility Surface & build per-expiry RND map (no cross-expiry broadcast!)
                            _m41_multi_rnd = (self.analysis_results.get('module41_volatility_surface') or {}).get('implied_rnd')
                            _implied_rnd_by_expiry = {}
                            try:
                                _multi_surface_frames = []
                                for _exp_item in (expiration_data or []):
                                    _d_m41 = _exp_item.get('calendar_days') or _exp_item.get('days')
                                    if not _d_m41 or float(_d_m41) <= 0:
                                        continue
                                    for _side_k in ('calls', 'puts'):
                                        _s_rows = _exp_item.get(_side_k) or []
                                        if not _s_rows:
                                            continue
                                        _sdf = pd.DataFrame(_s_rows)
                                        if _sdf.empty or 'strike' not in _sdf.columns:
                                            continue
                                        if 'impliedVolatility' in _sdf.columns and 'implied_volatility' not in _sdf.columns:
                                            _sdf = _sdf.rename(columns={'impliedVolatility': 'implied_volatility'})
                                        if 'implied_volatility' not in _sdf.columns:
                                            continue
                                        _sdf['dte'] = int(round(float(_d_m41)))
                                        _multi_surface_frames.append(_sdf[['strike', 'dte', 'implied_volatility']].copy())
                                if len(_multi_surface_frames) >= 2:
                                    _multi_surf_df = pd.concat(_multi_surface_frames, ignore_index=True)
                                    _multi_surf_model = VolatilitySurface()
                                    if _multi_surf_model.fit_surface(
                                        _multi_surf_df,
                                        current_price,
                                        risk_free_rate=float(pricing_rate_decimal or 0.0),
                                        dividend_yield=float(dividend_yield or 0.0),
                                        borrow_rate=float(borrow_rate or 0.0),
                                    ):
                                        _m41_multi_desc = _multi_surf_model.describe(
                                            current_stock_price=current_price,
                                            dte=int(calendar_days_to_expiration),
                                        )
                                        _m41_multi_rnd = _multi_surf_model.build_implied_rnd(
                                            time_to_expiration_days=int(calendar_days_to_expiration),
                                            current_stock_price=current_price,
                                        )
                                        _m41_multi_desc['implied_rnd'] = _m41_multi_rnd
                                        self.analysis_results['module41_volatility_surface'] = _m41_multi_desc
                                        # Build distinct RND per expiry in expiration_data (R2-H03)
                                        for _exp_item in (expiration_data or []):
                                            _exp_key = str(_exp_item.get('expiration') or '')[:10]
                                            _exp_dte = _exp_item.get('calendar_days') or _exp_item.get('days')
                                            if _exp_key and _exp_dte and float(_exp_dte) > 0:
                                                _exp_rnd = _multi_surf_model.build_implied_rnd(
                                                    time_to_expiration_days=int(round(float(_exp_dte))),
                                                    current_stock_price=current_price,
                                                )
                                                if isinstance(_exp_rnd, dict) and _exp_rnd.get('status') == 'available':
                                                    _implied_rnd_by_expiry[_exp_key] = _exp_rnd
                                        # R2-M06: Refresh M16 shadow_delta using multi-expiry refitted surface
                                        _k_ref = float(strike_price) if (strike_price and strike_price > 0) else float(current_price)
                                        _slope_multi = _multi_surf_model.estimate_local_iv_slope_per_dollar(
                                            strike=_k_ref,
                                            time_to_expiration_days=int(calendar_days_to_expiration),
                                            current_stock_price=current_price,
                                        )
                                        _m16_post = self.analysis_results.get('module16_greeks')
                                        if _slope_multi is not None and isinstance(_m16_post, dict):
                                            _v_unit_cap = max(0.5, float(current_price) * math.sqrt(max(float(time_to_expiration_years), 1e-4)) * 0.4 * 0.05)
                                            for _sk in ('call', 'put'):
                                                _sg = _m16_post.get(_sk)
                                                if isinstance(_sg, dict) and _sg.get('delta') is not None and _sg.get('vega') is not None:
                                                    try:
                                                        _vr = float(_sg['vega'])
                                                        _vp = (_vr / 100.0) if abs(_vr) > _v_unit_cap else _vr
                                                        _sg['shadow_delta'] = round(
                                                            GreeksCalculator.calculate_shadow_delta(_sg['delta'], _vp, _slope_multi),
                                                            6,
                                                        )
                                                    except Exception:
                                                        pass
                            except Exception as _m41_refit_exc:
                                logger.debug("Multi-expiry M41 surface refit skipped: %s", _m41_refit_exc)

                            _comp_div_amt = self._safe_float(analysis_data.get('dividend_event_amount'))
                            if _comp_div_amt is None and discrete_dividends:
                                _c_divs = sorted(
                                    [(float(td), float(amt)) for td, amt in discrete_dividends if float(td) > 0 and float(amt) > 0],
                                    key=lambda x: x[0],
                                )
                                if _c_divs:
                                    _comp_div_amt = _c_divs[0][1]
                            candidate_comparison = OptionCandidateComparator().compare(
                                expiration_data=expiration_data,
                                current_price=current_price,
                                direction_bias=candidate_direction,
                                direction_strength=confidence_strength,
                                fallback_volatility=fallback_volatility,
                                evaluation_time=datetime.now(EASTERN),
                                selection_scope='joint_comparison',
                                risk_free_rate=float(pricing_rate_decimal or 0.0),
                                dividend_yield=float(dividend_yield or 0.0),
                                borrow_rate=float(borrow_rate or 0.0),
                                implied_rnd_by_expiry=_implied_rnd_by_expiry if _implied_rnd_by_expiry else None,
                                account_context={
                                    **(analysis_data.get('account_context') or {}),
                                    **({'shares_available': int(shares_owned)} if shares_owned and int(shares_owned) > 0 else {}),
                                    **({'next_dividend_amount': _comp_div_amt} if _comp_div_amt is not None else {}),
                                    **({'ex_dividend_date': analysis_data.get('ex_dividend_date')} if analysis_data.get('ex_dividend_date') else {}),
                                },
                            )
                            requested_expiration_dates = [exp for exp, _ in valid_expirations]
                            analyzed_expiration_dates = sorted({
                                str(item.get('expiration')) for item in expiration_data
                                if item.get('expiration')
                            })
                            candidate_comparison['coverage'] = {
                                'requested_expirations': requested_expiration_dates,
                                'analyzed_expirations': analyzed_expiration_dates,
                                'missing_expirations': [
                                    exp for exp in requested_expiration_dates
                                    if exp not in analyzed_expiration_dates
                                ],
                                'strike_scope_by_expiration': dict(strike_scope_by_expiration),
                                'all_analyzed_expirations_have_full_strike_scope': bool(analyzed_expiration_dates)
                                and all(
                                    strike_scope_by_expiration.get(exp) == 'all_available'
                                    for exp in analyzed_expiration_dates
                                ),
                            }
                            self.analysis_results['option_candidate_comparison'] = candidate_comparison
                        except Exception as exc:
                            logger.warning("四策略全行使價比較失敗: %s", exc)
                            self.analysis_results['option_candidate_comparison'] = {
                                'status': 'error',
                                'reason': str(exc),
                                'coverage': {
                                    'requested_expirations': [exp for exp, _ in valid_expirations],
                                    'analyzed_expirations': [str(item.get('expiration')) for item in expiration_data],
                                    'strike_scope_by_expiration': dict(strike_scope_by_expiration),
                                },
                            }

                        for strategy in strategy_types:
                            preferred_strike = self._safe_float(
                                (contract_contexts.get(strategy) or {}).get('strike')
                            )
                            strategy_expiration_data = [
                                self._build_strategy_expiration_entry(
                                    expiration_payload=exp_payload,
                                    strategy_key=strategy,
                                    preferred_strike=preferred_strike,
                                    current_price=current_price,
                                )
                                for exp_payload in expiration_data
                            ]
                            strategy_expiration_data = [
                                exp_payload for exp_payload in strategy_expiration_data
                                if isinstance(exp_payload, dict)
                            ]
                            result = multi_expiry_analyzer.analyze_expirations(
                                ticker=ticker,
                                current_price=current_price,
                                expiration_data=strategy_expiration_data,
                                strategy_type=strategy,
                                volatility_context=volatility_context,
                            )
                            all_strategy_results[strategy] = result
                            
                            if result.get('status') == 'success':
                                rec = result.get('recommendation') or {}
                                if rec.get('best_expiration'):
                                    logger.info(f"    {strategy}: 最佳 {rec.get('best_expiration')} ({rec.get('best_days')}天) 評分 {rec.get('best_score')} ({rec.get('best_grade')})")
                        
                        # 整合結果
                        self.analysis_results['module27_multi_expiry_comparison'] = {
                            'status': 'success',
                            'ticker': ticker,
                            'current_price': current_price,
                            'analysis_date': datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                            'total_expirations_available': len(all_expirations),
                            'expirations_within_90_days': market_expirations_within_90_days,
                            'expirations_within_90_days_market': market_expirations_within_90_days,
                            'expirations_selected_for_analysis': expirations_selected_for_analysis,
                            'expirations_analyzed': len(expiration_data),
                            'expirations_requested_for_analysis': len(valid_expirations),
                            'strike_scope_by_expiration': dict(strike_scope_by_expiration),
                            'strategies_analyzed': strategy_types,
                            'strategy_results': all_strategy_results,
                            'expiration_list': [e['expiration'] for e in expiration_data]
                        }
                        
                        logger.info(f"* 模塊27完成: 分析 {len(expiration_data)} 個到期日 x 4 種策略")

                        try:
                            module18_payload = self.analysis_results.get('module18_historical_volatility', {}) or {}
                            if module18_payload:
                                forecast_engine = VolatilityForecastEnsemble(
                                    forecast_horizon_days=max(1, int(calendar_days_to_expiration))
                                )
                                # C-01: Extract multi-expiry ATM IV term structure from actual expiration_data keys
                                m27_ts_points = []
                                for _exp_item in (expiration_data or []):
                                    _d_exp = (
                                        _exp_item.get('calendar_days')
                                        or _exp_item.get('days')
                                        or _exp_item.get('days_to_expiration')
                                        or _exp_item.get('calendar_days_to_expiration')
                                    )
                                    _raw_exp_iv = (
                                        _exp_item.get('atm_iv')
                                        if _exp_item.get('atm_iv') is not None
                                        else _exp_item.get('avg_iv')
                                    )
                                    _iv_dec = None
                                    if _raw_exp_iv is not None:
                                        from calculation_layer.volatility_units import decimal_vol as _m27_decimal_vol
                                        _iv_dec = _m27_decimal_vol(_raw_exp_iv)
                                    else:
                                        _c_iv = self._option_iv_decimal(_exp_item.get('atm_call') or {}, allow_unitless_legacy=True)
                                        _p_iv = self._option_iv_decimal(_exp_item.get('atm_put') or {}, allow_unitless_legacy=True)
                                        _valid_ivs = [v for v in (_c_iv, _p_iv) if v is not None and v > 0]
                                        if _valid_ivs:
                                            _iv_dec = sum(_valid_ivs) / len(_valid_ivs)
                                    if _d_exp and _iv_dec and float(_d_exp) > 0 and float(_iv_dec) > 0:
                                        m27_ts_points.append((float(_d_exp), float(_iv_dec)))
                                event_vol_crush = EventVolCrushAnalyzer().analyze(
                                    ticker=ticker,
                                    current_price=current_price,
                                    earnings_date=analysis_data.get('next_earnings_date'),
                                    valuation_date=analysis_data.get('analysis_date') or analysis_date_str,
                                    days_to_expiration=int(calendar_days_to_expiration),
                                    current_iv=volatility_estimate,
                                    underlying_type='index' if ticker.upper() in ['SPX', 'XSP', 'VIX', 'NDX', 'RUT', 'DJX'] else 'equity',
                                    term_structure_points=m27_ts_points or None,
                                    baseline_vol=_extract_m18_baseline_vol(module18_payload),
                                    historical_earnings_moves_percent=_historical_earnings_moves_8q or None,
                                    earnings_session=_earnings_session,
                                )
                                self.analysis_results['module47_event_vol_crush'] = event_vol_crush
                                self.analysis_results['module42_volatility_forecast'] = forecast_engine.forecast(
                                    current_iv=volatility_estimate,
                                    module18=module18_payload,
                                    volatility_surface=self.analysis_results.get('module25_volatility_smile', {}) or {},
                                    surface_context=self.analysis_results.get('module41_volatility_surface', {}) or {},
                                    module27=self.analysis_results.get('module27_multi_expiry_comparison', {}) or {},
                                    current_price=current_price,
                                    earnings_date=analysis_data.get('next_earnings_date'),
                                    valuation_date=analysis_data.get('analysis_date') or analysis_date_str,
                                    underlying_type='index' if ticker.upper() in ['SPX', 'XSP', 'VIX', 'NDX', 'RUT', 'DJX'] else 'equity',
                                    event_volatility=event_vol_crush,
                                    historical_prices=analysis_data.get('historical_data'),
                                    realized_variance_series=_extract_m18_rv_series(module18_payload),
                                    historical_earnings_moves_percent=_historical_earnings_moves_8q or None,
                                    term_structure_points=m27_ts_points or None,
                                )
                                _m42_p2_pct = (self.analysis_results['module42_volatility_forecast'] or {}).get(
                                    'forecast_volatility_percent'
                                )
                                if _m42_p2_pct is not None:
                                    logger.info(
                                        "* 模塊42更新: volatility forecast %.2f%%",
                                        float(_m42_p2_pct),
                                    )
                                else:
                                    logger.info("* 模塊42更新: volatility forecast unavailable")
                        except Exception as exc:
                            logger.warning("! 模塊42更新失敗: %s", exc)

                        try:
                            volatility_forecast = self.analysis_results.get('module42_volatility_forecast', {}) or {}
                            _existing_m22 = self.analysis_results.get('module22_optimal_strike') or {}
                            _m22_gate_blocked = (
                                isinstance(_existing_m22, dict)
                                and (
                                    _existing_m22.get('status') == 'skipped'
                                    or ((_existing_m22.get('coverage_audit') or {}).get('execution_mode') in ('unavailable', 'quote_only'))
                                )
                            )
                            if (
                                not _m22_gate_blocked
                                and _current_session not in ('overnight', 'premarket')
                                and (option_chain_converted.get('calls') or option_chain_converted.get('puts'))
                                and volatility_forecast != ranked_forecast
                            ):
                                strategies = ['long_call', 'long_put', 'short_call', 'short_put']
                                refreshed_results = {}
                                volatility_context = self._get_strategy_volatility_context()
                                iv_rank_value = volatility_context.get('iv_rank')
                                is_index_underlying = ticker.upper() in ['SPX', 'XSP', 'VIX', 'NDX', 'RUT', 'DJX']
                                option_underlying_type = 'index' if is_index_underlying else 'equity'
                                option_style = 'european' if is_index_underlying else 'american'
                                valuation_date = analysis_data.get('analysis_date') or analysis_date_str
                                ex_dividend_date = analysis_data.get('ex_dividend_date')
                                earnings_date = analysis_data.get('next_earnings_date')
                                sr_data = self.analysis_results.get('module1_support_resistance', {})
                                support_resistance_data = None
                                if sr_data:
                                    support_resistance_data = {
                                        'support_level': sr_data.get('support_level'),
                                        'resistance_level': sr_data.get('resistance_level')
                                    }

                                for strategy in strategies:
                                    result = optimal_strike_calc.analyze_strikes(
                                        ticker=ticker,
                                        current_price=current_price,
                                        option_chain=option_chain_converted,
                                        strategy_type=strategy,
                                        days_to_expiration=int(calendar_days_to_expiration),
                                        time_to_expiration_years=time_to_expiration_years,
                                        iv_rank=iv_rank_value,
                                        support_resistance_data=support_resistance_data,
                                        enable_max_profit_analysis=True,
                                        risk_free_rate=risk_free_rate,
                                        dividend_yield=dividend_yield,
                                        discrete_dividends=discrete_dividends,
                                        borrow_rate=borrow_rate,
                                        option_style=option_style,
                                        underlying_type=option_underlying_type,
                                        ex_dividend_date=ex_dividend_date,
                                        valuation_date=valuation_date,
                                        earnings_date=earnings_date,
                                        volatility_forecast=volatility_forecast,
                                        volatility_surface=self.analysis_results.get('module41_volatility_surface', {}) or {},
                                    )
                                    result['iv_environment'] = iv_environment
                                    result['iv_trading_suggestion'] = iv_trading_suggestion
                                    refreshed_results[strategy] = result

                                module22_results = self.analysis_results.get('module22_optimal_strike', {}) or {}
                                if not isinstance(module22_results, dict):
                                    module22_results = {}
                                module22_results.update(refreshed_results)
                                module22_results['status'] = 'success'
                                module22_results.pop('reason', None)
                                self.analysis_results['module22_optimal_strike'] = module22_results
                                self._sync_canonical_context_dependents(
                                    option_chain=option_chain_converted,
                                    analysis_data=analysis_data,
                                    current_price=current_price,
                                    analysis_date_str=analysis_date_str,
                                    default_num_contracts=default_num_contracts,
                                )
                                logger.info("* 模塊22更新: refreshed with surface + expiry context")
                        except Exception as exc:
                            logger.warning("! 模塊22更新失敗: %s", exc)
                    else:
                        logger.warning("! 模塊27: 無法獲取任何到期日的期權數據")
                        self.analysis_results['module27_multi_expiry_comparison'] = {
                            'status': 'error',
                            'reason': '無法獲取期權數據'
                        }
                else:
                    logger.warning(f"! 模塊27: 無 ≤{max_days} 天的到期日")
                    self.analysis_results['module27_multi_expiry_comparison'] = {
                        'status': 'skipped',
                        'reason': f'無 ≤{max_days} 天的到期日'
                    }
                    
            except Exception as exc:
                logger.warning(f"! 模塊27執行失敗: {exc}")
                import traceback
                traceback.print_exc()
                self.analysis_results['module27_multi_expiry_comparison'] = {
                    'status': 'error',
                    'reason': str(exc)
                }
            
            # Module 28: 資金倉位計算器（只使用明確提供的資金與幣別）
            report_progress(28, "計算資金倉位...", "Module 28: 資金倉位")
            logger.info("\n→ 運行 Module 28: 資金倉位計算器...")
            try:
                position_result = self._calculate_selected_position()
                self.analysis_results['module28_position_calculator'] = position_result
                if position_result.get('status') == 'success':
                    contracts = position_result['position_recommendation']['recommended_contracts']
                    logger.info("  模塊28完成: %s，建議 %s 張", position_result['contract_context']['strategy_key'], contracts)
                else:
                    logger.info("  模塊28 %s: %s", position_result.get('status'), position_result.get('reason'))
            except Exception as exc:
                logger.warning(f"! 模塊28執行失敗: {exc}")
                self.analysis_results['module28_position_calculator'] = {
                    'status': 'error',
                    'reason': str(exc)
                }

            # Module 27 leaves the loop variables on its last expiry. Restore
            # the primary analysis expiry before the second-round modules use
            # them with the primary expiry's DTE and pricing context.
            calls_df, puts_df = self._get_option_chain_for_expiry(
                locals().get('option_chain_by_expiry'),
                analysis_data.get('expiration_date'),
            )
            if calls_df is None or puts_df is None:
                fallback_chain = locals().get('option_chain_converted')
                if not (isinstance(fallback_chain, dict) and fallback_chain.get('calls') is not None and fallback_chain.get('puts') is not None):
                    fallback_chain = analysis_data.get('option_chain')
                if isinstance(fallback_chain, dict) and fallback_chain.get('calls') is not None and fallback_chain.get('puts') is not None:
                    calls_df = fallback_chain.get('calls')
                    puts_df = fallback_chain.get('puts')
                    logger.info(
                        "Primary expiry %s reusing already-fetched option_chain for second-round modules",
                        analysis_data.get('expiration_date'),
                    )
                else:
                    logger.warning(
                        "Primary expiry %s has no saved option chain; second-round modules will skip",
                        analysis_data.get('expiration_date'),
                    )
            
            shared_chain_diagnostics = {}
            if calls_df is not None and puts_df is not None:
                shared_chain_diagnostics = optimal_strike_calc.cached_chain_diagnostics(
                    {'calls': calls_df, 'puts': puts_df}, current_price, time_to_expiration_years,
                )

            # ========== Module 30: 異動期權分析 ==========
            logger.info("\n→ 運行 Module 30: 異動期權分析...")

            # ── 非交易時段自動降級 ─────────────────────────────────────────────
            # Module 30 依賴 Volume 異動偵測（成交量突破平均值），盤前/夜盤無參考基線
            try:
                from data_layer.session_utils import get_session_type as _get_session_m30
                _session_m30 = _get_session_m30()
            except ImportError:
                _session_m30 = 'primary'

            if _session_m30 in ('overnight', 'premarket'):
                logger.warning(
                    f"⚠️  Module 30 已跳過 (非交易時段: {_session_m30})。"
                    f"Volume 異動偵測在 {_session_m30} 時段的基線不可靠，待正常交易時段重新運行。"
                )
                self.analysis_results['module30_unusual_activity'] = {
                    'status': 'skipped',
                    'reason': f'非交易時段 ({_session_m30}): Volume 異動基線不可靠，請在交易時段運行',
                    'session_type': _session_m30,
                }
            else:
                try:
                    if calls_df is not None and puts_df is not None:
                        import pandas as pd
                        calls_df_pd = pd.DataFrame(calls_df) if not isinstance(calls_df, pd.DataFrame) else calls_df
                        puts_df_pd = pd.DataFrame(puts_df) if not isinstance(puts_df, pd.DataFrame) else puts_df

                        if not calls_df_pd.empty and not puts_df_pd.empty:
                            uoa_result = shared_chain_diagnostics.get('unusual_activity_result')
                            if uoa_result is None:
                                uoa_result = UnusualActivityAnalyzer().analyze_chain(calls_df_pd, puts_df_pd)

                            self.analysis_results['module30_unusual_activity'] = {
                                'status': 'success',
                                'calls': [s.to_dict() if hasattr(s, 'to_dict') else s for s in uoa_result.get('calls', [])],
                                'puts': [s.to_dict() if hasattr(s, 'to_dict') else s for s in uoa_result.get('puts', [])],
                                'total_signals': len(uoa_result.get('calls', [])) + len(uoa_result.get('puts', [])),
                                'oi_change_status': uoa_result.get('oi_change_status', 'no_oi_history'),
                                'oi_change_reason': uoa_result.get('oi_change_reason', 'no_oi_history'),
                                'oi_change_source': uoa_result.get('oi_change_source'),
                            }
                            logger.info(f"* 模塊30完成: 發現 {len(uoa_result.get('calls', []))} 個 Call 異動, {len(uoa_result.get('puts', []))} 個 Put 異動")
                        else:
                            logger.warning("! 模塊30跳過: 期權鏈數據為空")
                            self.analysis_results['module30_unusual_activity'] = {'status': 'skipped', 'reason': '期權鏈數據為空'}
                    else:
                        logger.warning("! 模塊30跳過: 無期權鏈數據")
                        self.analysis_results['module30_unusual_activity'] = {'status': 'skipped', 'reason': '無期權鏈數據'}
                except Exception as exc:
                    logger.warning(f"! 模塊30執行失敗: {exc}")
                    self.analysis_results['module30_unusual_activity'] = {'status': 'error', 'reason': str(exc)}

            
            # ========== Module 31: 高級市場指標 ==========
            logger.info("\n→ 運行 Module 31: 高級市場指標...")
            try:
                if calls_df is not None and puts_df is not None:
                    import pandas as pd
                    calls_df_pd = pd.DataFrame(calls_df) if not isinstance(calls_df, pd.DataFrame) else calls_df
                    puts_df_pd = pd.DataFrame(puts_df) if not isinstance(puts_df, pd.DataFrame) else puts_df
                    
                    if not calls_df_pd.empty and not puts_df_pd.empty:
                        result_dict = shared_chain_diagnostics.get('advanced_metrics')
                        if result_dict is None:
                            adv_result = AdvancedMetricsAnalyzer().calculate_metrics(calls_df_pd, puts_df_pd, current_price)
                            result_dict = adv_result.to_dict() if hasattr(adv_result, 'to_dict') else adv_result

                        self.analysis_results['module31_advanced_metrics'] = {
                            'status': result_dict.get('status', 'success'),
                            'warnings': result_dict.get('warnings', []),
                            'oi_history_status': result_dict.get('oi_history_status', 'no_oi_history'),
                            'oi_history_as_of': result_dict.get('oi_history_as_of'),
                            'session_type': (self.analysis_results.get('module22_optimal_strike', {}) or {}).get('session_type'),
                            'execution_mode': (self.analysis_results.get('module22_optimal_strike', {}) or {}).get('execution_mode'),
                            'option_chain_session_type': analysis_data.get('option_chain_session_type'),
                            'put_call_ratio': self._build_module31_put_call_ratio_payload(result_dict),
                            'max_pain': {
                                'status': result_dict.get('max_pain_status', 'available'),
                                'reason': result_dict.get('max_pain_reason'),
                                'max_pain_strike': result_dict.get('max_pain'),
                                'total_pain': result_dict.get('total_pain'),
                            },
                            'gamma_exposure': {
                                'status': result_dict.get('gex_status', 'available'),
                                'reason': result_dict.get('gex_reason'),
                                'net_gex': result_dict.get('total_gex'),
                                'profile': result_dict.get('gex_profile', {}),
                                'zero_gamma_point': None,
                            }
                        }
                        self.analysis_results['module31_advanced_metrics']['put_call_ratio']['oi_ratio_status'] = result_dict.get(
                            'pcr_oi_status', 'unavailable'
                        )
                        self.analysis_results['module31_advanced_metrics']['put_call_ratio']['oi_ratio_reason'] = result_dict.get(
                            'pcr_oi_reason'
                        )
                        self.analysis_results['module31_advanced_metrics']['put_call_ratio']['volume_ratio_status'] = result_dict.get(
                            'pcr_volume_status', 'unavailable'
                        )
                        self.analysis_results['module31_advanced_metrics']['put_call_ratio']['volume_ratio_reason'] = result_dict.get(
                            'pcr_volume_reason'
                        )

                        logger.info(
                            f"  Put/Call Ratio (OI): {result_dict.get('pcr_oi')}"
                            if result_dict.get('pcr_oi') is not None
                            else f"  Put/Call Ratio (OI): Unavailable ({result_dict.get('pcr_oi_reason', 'missing open interest data')})"
                        )
                        logger.info(
                            f"  Max Pain: ${result_dict.get('max_pain')}"
                            if result_dict.get('max_pain') is not None
                            else f"  Max Pain: Unavailable ({result_dict.get('max_pain_reason', 'missing open interest data')})"
                        )
                        logger.info("* 模塊31完成: 高級市場指標")
                    else:
                        logger.warning("! 模塊31跳過: 期權鏈數據為空")
                        self.analysis_results['module31_advanced_metrics'] = {'status': 'skipped', 'reason': '期權鏈數據為空'}
                else:
                    logger.warning("! 模塊31跳過: 無期權鏈數據")
                    self.analysis_results['module31_advanced_metrics'] = {'status': 'skipped', 'reason': '無期權鏈數據'}
            except Exception as exc:
                logger.warning(f"! 模塊31執行失敗: {exc}")
                self.analysis_results['module31_advanced_metrics'] = {'status': 'error', 'reason': str(exc)}
            
            # ========== Module 32: 複雜策略分析 ==========
            logger.info("\n→ 運行 Module 32: 複雜策略分析...")
            try:
                existing_m32 = self.analysis_results.get('module32_complex_strategies')
                if isinstance(existing_m32, dict) and existing_m32.get('status') in {'success', 'unavailable'}:
                    logger.info(
                        "* 模塊32沿用主到期日既有結果 (status=%s, total=%s)",
                        existing_m32.get('status'),
                        existing_m32.get('total_strategies'),
                    )
                elif calls_df is not None and puts_df is not None:
                    import pandas as pd
                    calls_df_pd = pd.DataFrame(calls_df) if not isinstance(calls_df, pd.DataFrame) else calls_df
                    puts_df_pd = pd.DataFrame(puts_df) if not isinstance(puts_df, pd.DataFrame) else puts_df
                    
                    if not calls_df_pd.empty and not puts_df_pd.empty:
                        complex_analyzer = ComplexStrategyAnalyzer()
                        is_index_underlying = ticker.upper() in ['SPX', 'XSP', 'VIX', 'NDX', 'RUT', 'DJX']
                        option_underlying_type = 'index' if is_index_underlying else 'equity'
                        option_style = 'european' if is_index_underlying else 'american'
                        valuation_date = analysis_data.get('analysis_date') or analysis_date_str
                        ex_dividend_date = analysis_data.get('ex_dividend_date')
                        
                        # 分析垂直價差
                        vertical_spreads = complex_analyzer.analyze_vertical_spreads(
                            calls_df_pd,
                            puts_df_pd,
                            current_price,
                            days_to_expiration=int(calendar_days_to_expiration),
                            risk_free_rate=risk_free_rate,
                            dividend_yield=dividend_yield,
                            option_style=option_style,
                            underlying_type=option_underlying_type,
                            ex_dividend_date=ex_dividend_date,
                            valuation_date=valuation_date,
                            time_to_expiration_years=time_to_expiration_years,
                        )
                        
                        # 分析鐵兀鷹
                        iron_condors = complex_analyzer.analyze_iron_condor(
                            calls_df_pd,
                            puts_df_pd,
                            current_price,
                            days_to_expiration=int(calendar_days_to_expiration),
                            risk_free_rate=risk_free_rate,
                            dividend_yield=dividend_yield,
                            option_style=option_style,
                            underlying_type=option_underlying_type,
                            ex_dividend_date=ex_dividend_date,
                            valuation_date=valuation_date,
                            time_to_expiration_years=time_to_expiration_years,
                        )
                        
                        # 分析跨式/寬跨式
                        straddles = complex_analyzer.analyze_straddle_strangle(
                            calls_df_pd,
                            puts_df_pd,
                            current_price,
                            days_to_expiration=int(calendar_days_to_expiration),
                            risk_free_rate=risk_free_rate,
                            dividend_yield=dividend_yield,
                            option_style=option_style,
                            underlying_type=option_underlying_type,
                            ex_dividend_date=ex_dividend_date,
                            valuation_date=valuation_date,
                            time_to_expiration_years=time_to_expiration_years,
                        )
                        
                        _m32_bull_put = [s.to_dict() for s in vertical_spreads.get('bull_put', [])]
                        _m32_bear_call = [s.to_dict() for s in vertical_spreads.get('bear_call', [])]
                        _m32_condors = [s.to_dict() for s in iron_condors]
                        _m32_straddles = [s.to_dict() for s in straddles.get('straddle', [])]
                        _m32_strangles = [s.to_dict() for s in straddles.get('strangle', [])]
                        total_strategies = (
                            len(_m32_bull_put) +
                            len(_m32_bear_call) +
                            len(_m32_condors) +
                            len(_m32_straddles) +
                            len(_m32_strangles)
                        )
                        self.analysis_results['module32_complex_strategies'] = {
                            'status': 'success' if total_strategies > 0 else 'unavailable',
                            **({} if total_strategies > 0 else {'reason': 'no_strategy_passed_pricing_or_delta_filters'}),
                            'total_strategies': total_strategies,
                            'vertical': {
                                'bull_put': _m32_bull_put,
                                'bear_call': _m32_bear_call
                            },
                            'vertical_spreads': {
                                'bull_put': _m32_bull_put,
                                'bear_call': _m32_bear_call
                            },
                            'iron_condor': _m32_condors,
                            'iron_condors': _m32_condors,
                            'straddle_strangle': {
                                'straddle': _m32_straddles,
                                'strangle': _m32_strangles
                            },
                            'straddles': _m32_straddles,
                            'strangles': _m32_strangles
                        }
                        logger.info(f"* 模塊32完成: 發現 {total_strategies} 個複雜策略")
                    else:
                        logger.warning("! 模塊32跳過: 期權鏈數據為空")
                        self.analysis_results['module32_complex_strategies'] = {'status': 'skipped', 'reason': '期權鏈數據為空'}
                else:
                    logger.warning("! 模塊32跳過: 無期權鏈數據")
                    self.analysis_results['module32_complex_strategies'] = {'status': 'skipped', 'reason': '無期權鏈數據'}
            except Exception as exc:
                logger.warning(f"! 模塊32執行失敗: {exc}")
                import traceback
                traceback.print_exc()
                self.analysis_results['module32_complex_strategies'] = {'status': 'error', 'reason': str(exc)}
            
            # 新增: 策略推薦引擎（整合 Module 24 技術方向）
            logger.info("\n→ 運行策略推薦引擎...")
            try:
                # 準備輸入數據
                # 1. 趨勢判斷 - 優先使用 Module 24 技術方向
                sr_data = self.analysis_results.get('module1_support_resistance')
                trend = 'Sideways'
                support = 0
                resistance = 0
                
                # 始終從 Module 1 獲取支持/阻力位（用於策略推薦）
                if sr_data:
                    support = sr_data.get('support_level', 0)
                    resistance = sr_data.get('resistance_level', 0)
                
                # 使用 Module 24 技術方向（如果可用）
                if technical_direction and technical_direction.daily_trend:
                    if technical_direction.daily_trend.trend == 'Bullish':
                        trend = 'Up'
                    elif technical_direction.daily_trend.trend == 'Bearish':
                        trend = 'Down'
                    logger.info(f"  趨勢來源: Module 24 技術分析 ({trend})")
                
                # 2. 估值判斷
                pe_data = self.analysis_results.get('module4_pe_valuation')
                valuation = 'Fair'
                if pe_data:
                    peg_val = pe_data.get('peg_valuation', '')
                    if '低估' in peg_val: valuation = 'Undervalued'
                    elif '高估' in peg_val: valuation = 'Overvalued'
                
                # 3. 波動率分析 - 使用真實 IV Rank 和 IV/HV 比率
                volatility_context = self._get_strategy_volatility_context()
                iv_hv_ratio = volatility_context.get('iv_hv_ratio', 1.0)
                iv_rank_value = volatility_context.get('iv_rank')
                iv_percentile_value = volatility_context.get('iv_percentile')
                iv_rank_display = f"{iv_rank_value:.1f}%" if iv_rank_value is not None else "N/A"
                iv_percentile_display = (
                    f"{iv_percentile_value:.1f}%"
                    if iv_percentile_value is not None
                    else "N/A"
                )

                logger.info(
                    f"  IV Rank: {iv_rank_display}, IV Percentile: {iv_percentile_display}, "
                    f"IV/HV: {iv_hv_ratio:.2f}, ???? {valuation}"
                )
                logger.info(f"  ????? ${support:.2f}, ????? ${resistance:.2f}")

                # ??????
                recommender = StrategyRecommender()
                shareholder_context = analysis_data.get('shareholder_context', {}) or {}
                execution_quality_context = recommender.build_execution_quality_context(
                    module22_results=self.analysis_results.get('module22_optimal_strike', {}),
                    volume_profile=self.analysis_results.get('module34_volume_profile', {}),
                    large_orders=self.analysis_results.get('module35_large_orders', {}),
                    liquidity_metrics=self.analysis_results.get('module36_liquidity', {}),
                    short_interest=self.analysis_results.get('module37_short_interest', {}),
                )
                if isinstance(self.analysis_results.get('macro_volatility_regime'), dict):
                    execution_quality_context['macro_volatility_regime'] = self.analysis_results['macro_volatility_regime']
                self.analysis_results['execution_quality_context'] = execution_quality_context
                recommendations = recommender.recommend(
                    current_price=current_price,
                    iv_rank=iv_rank_value,
                    iv_percentile=iv_percentile_value,
                    iv_hv_ratio=iv_hv_ratio,
                    support_level=support,
                    resistance_level=resistance,
                    trend=trend,
                    valuation=valuation,
                    days_to_expiry=int(calendar_days_to_expiration),
                    module22_results=self.analysis_results.get('module22_optimal_strike', {}),
                    shareholder_context=shareholder_context,
                    execution_quality_context=execution_quality_context,
                )
                self.analysis_results['bullish_structure_comparator'] = recommender.compare_bullish_structures(
                    current_price=current_price,
                    iv_rank=iv_rank_value,
                    iv_percentile=iv_percentile_value,
                    iv_hv_ratio=iv_hv_ratio,
                    support_level=support,
                    resistance_level=resistance,
                    trend=trend,
                    valuation=valuation,
                    days_to_expiry=int(calendar_days_to_expiration),
                    module22_results=self.analysis_results.get('module22_optimal_strike', {}),
                )
                self.analysis_results['bearish_structure_comparator'] = recommender.compare_bearish_structures(
                    current_price=current_price,
                    iv_rank=iv_rank_value,
                    iv_percentile=iv_percentile_value,
                    iv_hv_ratio=iv_hv_ratio,
                    support_level=support,
                    resistance_level=resistance,
                    trend=trend,
                    valuation=valuation,
                    days_to_expiry=int(calendar_days_to_expiration),
                    module22_results=self.analysis_results.get('module22_optimal_strike', {}),
                )
                self.analysis_results['neutral_structure_comparator'] = recommender.compare_neutral_structures(
                    current_price=current_price,
                    iv_rank=iv_rank_value,
                    iv_percentile=iv_percentile_value,
                    iv_hv_ratio=iv_hv_ratio,
                    support_level=support,
                    resistance_level=resistance,
                    trend=trend,
                    valuation=valuation,
                    days_to_expiry=int(calendar_days_to_expiration),
                    module22_results=self.analysis_results.get('module22_optimal_strike', {}),
                )
                if int(shareholder_context.get('shares_owned') or 0) >= 100:
                    self.analysis_results['shareholder_structure_comparator'] = recommender.compare_shareholder_structures(
                        current_price=current_price,
                        iv_rank=iv_rank_value,
                        iv_percentile=iv_percentile_value,
                        iv_hv_ratio=iv_hv_ratio,
                        support_level=support,
                        resistance_level=resistance,
                        trend=trend,
                        valuation=valuation,
                        days_to_expiry=int(calendar_days_to_expiration),
                        shares_owned=int(shareholder_context.get('shares_owned') or 0),
                        share_cost_basis=self._safe_float(shareholder_context.get('share_cost_basis')),
                        module22_results=self.analysis_results.get('module22_optimal_strike', {}),
                    )
                
                sanitized_recommendations = self._synchronize_strategy_recommendation_strikes(
                    [r.to_dict() for r in recommendations]
                )
                sanitized_recommendations = self._attach_quote_based_payoff_to_recommendations(
                    sanitized_recommendations,
                    self.analysis_results.get('quote_based_payoff', {}),
                )
                sanitized_recommendations, _calibration_model = self._calibrate_strategy_recommendations(
                    ticker,
                    sanitized_recommendations,
                )
                self.analysis_results['strategy_recommendations'] = sanitized_recommendations
                self.analysis_results['book_rule_metadata'] = book_rule_analysis_context('book')
                logger.info(f"* 策略推薦完成: 生成 {len(recommendations)} 個建議")
                
            except Exception as exc:
                logger.warning("! 策略推薦執行失敗: %s", exc)

            # ========== Phase 8: 日內交易模組 (VWAP / ORB / 0DTE) ==========
            # 設計: 可選執行 — 無日內數據時自動跳過，不影響現有分析
            logger.info("\n→ Phase 8: 日內交易分析 (VWAP / ORB / 0DTE)...")
            try:
                # 獲取 1 分鐘 K 線（直接從 IBKR 取得）
                intraday_df = None
                _phase8_raw_count = 0
                if self.fetcher.ibkr_client and self.fetcher.ibkr_client.is_connected():
                    intraday_df = self.fetcher.get_intraday_bars_cached(ticker, bar_size='1 min', duration='1 D')
                    _phase8_raw_count = self._count_intraday_bars(intraday_df)
                    try:
                        from utils.options_calendar import EASTERN
                        session_date = datetime.now(EASTERN).date()
                    except Exception:
                        session_date = datetime.now().date()
                    intraday_df = self._filter_intraday_bars_for_session(intraday_df, session_date)
                else:
                    logger.info("  * IBKR 未連接，跳過日內分析")
                
                current_price = analysis_data.get('current_price', 0)
                orb_minutes = 15
                intraday_gate = self._classify_intraday_phase8_availability(
                    intraday_df,
                    orb_minutes=orb_minutes,
                )
                intraday_bar_count = intraday_gate['bar_count']

                if intraday_gate['has_any_data']:
                    logger.info(
                        f"  * 獲取 {intraday_bar_count} 條 1 分鐘 K 線，按模組成熟度執行日內分析..."
                    )
                elif _phase8_raw_count > 0:
                    logger.info(
                        f"  * 已獲取 {_phase8_raw_count} 條 K 線，但均非今日 ({session_date} ET) 時段已過濾；僅執行不依賴盤中 bars 的模組"
                    )
                else:
                    logger.info("  * 無可用 1 分鐘 K 線數據，僅執行不依賴盤中 bars 的模組")

                vwap_result = None
                orb_result = None

                # ── VWAP 分析 ──
                if intraday_gate['has_vwap_data']:
                    try:
                        vwap_analyzer = VWAPIntradayAnalyzer()
                        vwap_result = vwap_analyzer.calculate(ticker, intraday_df, current_price)
                        self.analysis_results['module_vwap'] = vwap_result.to_dict()
                        logger.info(
                            f"  * VWAP: ${vwap_result.vwap:.2f} | 信號: {vwap_result.signal} ({vwap_result.signal_strength})"
                        )
                    except Exception as e:
                        logger.warning(f"  ! VWAP 分析失敗: {e}")
                        self.analysis_results['module_vwap'] = {'status': 'error', 'reason': str(e)}
                else:
                    self.analysis_results['module_vwap'] = {
                        'status': 'skipped',
                        'reason': f'VWAP 至少需要 2 條 1 分鐘 K 線，當前僅有 {intraday_bar_count} 條',
                    }

                # ── ORB 分析 ──
                if intraday_gate['has_orb_data']:
                    try:
                        orb_analyzer = ORBAnalyzer(orb_minutes=orb_minutes)
                        orb_result = orb_analyzer.calculate(ticker, intraday_df, current_price)
                        self.analysis_results['module_orb'] = orb_result.to_dict()
                        logger.info(
                            f"  * ORB: {orb_result.breakout_direction} | 信號: {orb_result.signal} ({orb_result.confidence})"
                        )
                    except Exception as e:
                        logger.warning(f"  ! ORB 分析失敗: {e}")
                        self.analysis_results['module_orb'] = {'status': 'error', 'reason': str(e)}
                else:
                    self.analysis_results['module_orb'] = {
                        'status': 'skipped',
                        'reason': (
                            f'ORB({orb_minutes}m) 開盤區間尚未完成，至少需要 {orb_minutes} 條 '
                            f'1 分鐘 K 線，當前僅有 {intraday_bar_count} 條'
                        ),
                    }

                # ── 0DTE 篩選（整合 VWAP / ORB 信號）──
                try:
                    dte_filter = ZeroDTEFilter()
                    all_expirations = []
                    try:
                        all_expirations = self.fetcher.get_option_expirations(ticker) or []
                    except Exception:
                        pass

                    if all_expirations:
                        _dte_target_strike = strike_price if (strike_price and strike_price > 0) else None
                        if _dte_target_strike is None:
                            _canon = self.analysis_results.get('canonical_option_context') or {}
                            for _sk in ('long_call', 'long_put', 'short_call', 'short_put'):
                                _cs = self._safe_float((_canon.get(_sk) or {}).get('strike'))
                                if _cs and _cs > 0:
                                    _dte_target_strike = _cs
                                    break
                        dte_result = dte_filter.analyze(
                            ticker=ticker,
                            current_price=current_price,
                            available_expirations=all_expirations,
                            vwap_signal=vwap_result.signal if vwap_result else None,
                            orb_signal=orb_result.signal if orb_result else None,
                            target_strike=_dte_target_strike,
                        )
                        self.analysis_results['module_0dte'] = dte_result.to_dict()
                        logger.info(
                            f"  * 0DTE: 推薦到期日 {dte_result.recommended_expiry} | 綜合信號: {dte_result.combined_signal}"
                        )
                    else:
                        logger.info("  * 跳過 0DTE 分析: 無可用到期日")
                        self.analysis_results['module_0dte'] = {
                            'status': 'skipped',
                            'reason': '無可用到期日',
                        }
                except Exception as e:
                    logger.warning(f"  ! 0DTE 分析失敗: {e}")
                    self.analysis_results['module_0dte'] = {'status': 'error', 'reason': str(e)}

                logger.info("* Phase 8 日內分析完成")
            except Exception as e:
                logger.warning(f"! Phase 8 日內分析整體失敗: {e}")

            # 第4步: 生成報告
            logger.info("\n→ 第4步: 生成分析報告...")
            # 歷史記錄對比
            delta_report = None
            try:
                # 獲取上次運行結果
                last_run = self.history_manager.get_last_run(ticker)
                
                # 生成當前運行結果的預覽字典 (用於比較)
                current_run_preview = {
                    'metadata': {
                        'generated_at': datetime.now().isoformat(),
                        'ticker': ticker
                    },
                    'raw_data': analysis_data,
                    'calculations': self.analysis_results
                }
                
                if last_run:
                    logger.info(f"發現歷史記錄 ({last_run['metadata'].get('generated_at')})，正在對比...")
                    delta_report = self.delta_analyzer.compare_results(current_run_preview, last_run)
                    if delta_report['opportunity_alert']:
                        logger.info(f"發現 {len(delta_report['opportunity_alert'])} 個異動信號!")
                else:
                    logger.info("未發現歷史記錄，將建立首次索引")
                    
            except Exception as e:
                logger.warning(f"歷史對比失敗: {e}")

            # Phase 5: Position Tracker
            if is_existing_position:
                logger.info("\n→ 執行 Phase 5: Position Tracker 分析 (已持有部位評估)...")
                try:
                    from calculation_layer.module39_position_tracker import PositionTracker
                    tracker = PositionTracker()
                    
                    # 獲取所需的期權金, Greeks, 與 暗池數據
                    opt_type = option_type if option_type else ('C' if 'call' in str(strike).lower() else ('P' if 'put' in str(strike).lower() else 'C'))
                    position_contract = self._find_user_position_contract(
                        analysis_data.get('option_chain'),
                        strike=strike,
                        option_type=opt_type,
                    ) or {}
                    if self._position_contract_needs_live_refresh(position_contract):
                        live_position_contract = self._fetch_live_user_position_contract(
                            ticker=ticker,
                            expiration=analysis_data.get('expiration_date') or expiration,
                            strike=strike,
                            option_type=opt_type,
                        )
                        position_contract = self._merge_position_contract_refresh(
                            position_contract,
                            live_position_contract,
                        )
                    expected_move_context = self._build_expected_move_context(
                        current_price=analysis_data.get('current_price', 0),
                        days_to_expiry=calendar_days_to_expiration,
                        contract_quote=position_contract,
                        option_chain=analysis_data.get('option_chain'),
                    )
                    technical_context = self.analysis_results.get('module24_technical_direction', {}) or {}
                    volume_context = (
                        (self.analysis_results.get('module21_momentum_filter', {}) or {}).get('details')
                        or self.analysis_results.get('module21_momentum_filter', {})
                        or {}
                    )
                    dp_info = (
                        self.analysis_results.get('module38_dark_pool')
                        or (analysis_data.get('stock_info') or {}).get('dark_pool')
                    )
                    
                    if not dp_info and include_dark_pool:
                        # 嘗試手動獲取
                        logger.info("  正在臨時同步獲取 Dark Pool 數據供 Position Tracker 參考 (需時~30秒)...")
                        dp_info = self.fetcher.get_dark_pool_data(ticker=ticker, duration_seconds=30)
                        if dp_info:
                            self.analysis_results['module38_dark_pool'] = dp_info
                    
                    tracker_result = tracker.evaluate_position(
                        ticker=ticker,
                        current_price=analysis_data.get('current_price', 0),
                        strike=strike,
                        option_type=opt_type,
                        days_to_expiry=calendar_days_to_expiration,
                        premium=premium,
                        greeks=position_contract,
                        position_side=position_side,
                        take_profit_pct=position_take_profit_pct,
                        roll_dte=position_roll_dte,
                        dark_pool_data=dp_info,
                        contract_quote=position_contract,
                        expected_move_context=expected_move_context,
                        technical_context=technical_context,
                        volume_context=volume_context,
                    )
                    
                    self.analysis_results['module39_position_tracker'] = tracker_result
                    logger.info(f"  * 策略建議: {tracker_result['recommendation']}")
                    logger.info(f"  * 理據: {' '.join(tracker_result['reasoning'])}")

                except Exception as e:
                    logger.error(f"  x Position Tracker 執行失敗: {e}")

            report_timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            planned_report_paths = {
                'json_file': self.output_manager.get_output_path(
                    ticker, 'json', f"report_{ticker}_{report_timestamp}.json"
                ),
                'csv_file': self.output_manager.get_output_path(
                    ticker, 'csv', f"report_{ticker}_{report_timestamp}.csv"
                ),
                'text_file': self.output_manager.get_output_path(
                    ticker, 'txt', f"report_{ticker}_{report_timestamp}.txt"
                ),
            }

            try:
                snapshot_payload, snapshot_tracking = self._prepare_option_snapshot_tracking(
                    ticker=ticker,
                    analysis_data=analysis_data,
                    report_timestamp=report_timestamp,
                    report_paths=planned_report_paths,
                )
                snapshot_path = self.option_snapshot_store.save_snapshot(
                    ticker=ticker,
                    timestamp=report_timestamp,
                    payload=snapshot_payload,
                    previous_snapshot=self.option_snapshot_store.get_last_snapshot(
                        ticker=ticker,
                        expiration=analysis_data.get('expiration_date'),
                        before_timestamp=report_timestamp,
                    ),
                )
                snapshot_tracking['status'] = 'saved'
                snapshot_tracking['snapshot_file'] = snapshot_path
                self.analysis_results['option_snapshot_tracking'] = snapshot_tracking
                logger.info(f"* Option snapshot saved: {snapshot_path}")
            except Exception as e:
                logger.warning(f"Option snapshot persistence failed: {e}")
                self.analysis_results['option_snapshot_tracking'] = {
                    'status': 'error',
                    'reason': str(e),
                }

            # 生成報告
            report_progress(30, 'Generating report...', 'Report Generation')
            report = self.report_generator.generate(
                ticker=ticker,
                analysis_date=analysis_data['analysis_date'],
                raw_data=analysis_data,
                calculation_results=self.analysis_results,
                data_fetcher=self.fetcher,
                delta_report=delta_report,  # 傳遞差異報告
                timestamp=report_timestamp,
            )
            
            # 保存本次運行記錄
            try:
                if report and 'json_file' in report:
                    # 構建簡單摘要
                    summary = {
                        'price': analysis_data.get('current_price'),
                        'direction': self.analysis_results.get('module24_technical_direction', {}).get('combined_direction'),
                        'score': self.analysis_results.get('module20_fundamental_health', {}).get('health_score')
                    }
                    
                    self.history_manager.save_run_record(
                        ticker=ticker,
                        timestamp=report['timestamp'],
                        json_path=report['json_file'],
                        result_summary=summary
                    )
            except Exception as e:
                logger.warning(f"保存歷史索引失敗: {e}")

            logger.info(f"\n* 分析完成！結果已生成")
            logger.info("=" * 70)
            
            return {
                'status': 'success',
                'ticker': ticker,
                'timestamp': datetime.now(),
                'raw_data': analysis_data,
                'calculations': self.analysis_results,
                'delta_report': delta_report,
                'report': report
            }
            
        except Exception as e:
            logger.error(f"\nx 分析失敗: {e}")
            return {
                'status': 'error',
                'message': str(e)
            }
    
    def _get_strategy_volatility_context(self) -> dict:
        hv_data = self.analysis_results.get('module18_historical_volatility') or {}
        iv_hv_comparison = hv_data.get('iv_hv_comparison') or {}

        iv_hv_ratio = iv_hv_comparison.get('iv_hv_ratio')
        if iv_hv_ratio is None:
            iv_hv_ratio = iv_hv_comparison.get('ratio')

        try:
            iv_hv_ratio = float(iv_hv_ratio) if iv_hv_ratio is not None else 1.0
        except (TypeError, ValueError):
            iv_hv_ratio = 1.0

        def _coerce_optional_float(value):
            if value is None:
                return None
            try:
                return float(value)
            except (TypeError, ValueError):
                return None

        return {
            'iv_hv_ratio': iv_hv_ratio,
            'iv_rank': _coerce_optional_float(hv_data.get('iv_rank')),
            'iv_percentile': _coerce_optional_float(hv_data.get('iv_percentile')),
        }

    def _classify_put_call_sentiment(
        self,
        ratio: float,
        basis: str,
        status: str = 'available',
        reason: str = None
    ) -> dict:
        if ratio is None or status not in ('available', 'degraded'):
            return {
                'sentiment': 'Unavailable',
                'sentiment_basis': None,
                'sentiment_reason': reason or f'Put/Call sentiment unavailable: {basis} ratio is not available',
            }

        if ratio > 1:
            sentiment = 'Bearish'
        elif ratio < 0.7:
            sentiment = 'Bullish'
        else:
            sentiment = 'Neutral'

        return {
            'sentiment': sentiment,
            'sentiment_basis': basis,
            'sentiment_reason': reason if status != 'available' else None,
        }

    def _build_module31_put_call_ratio_payload(self, result_dict: dict) -> dict:
        oi_ratio = result_dict.get('pcr_oi')
        oi_status = result_dict.get('pcr_oi_status', 'available')
        oi_reason = result_dict.get('pcr_oi_reason')
        volume_ratio = result_dict.get('pcr_volume')
        volume_status = result_dict.get('pcr_volume_status', 'available')
        volume_reason = result_dict.get('pcr_volume_reason')

        if oi_ratio is not None and oi_status in ('available', 'degraded'):
            sentiment_payload = self._classify_put_call_sentiment(
                oi_ratio,
                'open_interest',
                oi_status,
                oi_reason,
            )
        elif volume_ratio is not None and volume_status in ('available', 'degraded'):
            sentiment_payload = self._classify_put_call_sentiment(
                volume_ratio,
                'volume',
                volume_status,
                volume_reason,
            )
        else:
            sentiment_payload = {
                'sentiment': 'Unavailable',
                'sentiment_basis': None,
                'sentiment_reason': (
                    oi_reason
                    or volume_reason
                    or 'Put/Call sentiment unavailable: no valid OI or volume ratio is available'
                ),
            }

        return {
            'oi_ratio': oi_ratio,
            'oi_ratio_status': oi_status,
            'oi_ratio_reason': oi_reason,
            'volume_ratio': volume_ratio,
            'volume_ratio_status': volume_status,
            'volume_ratio_reason': volume_reason,
            **sentiment_payload,
        }

    def _resolve_module22_recommendation_strike(self, strategy_key: str, strategy_results: dict):
        if not strategy_key or not isinstance(strategy_results, dict):
            return None

        top_recommendations = strategy_results.get('top_recommendations') or []
        best_recommendation = top_recommendations[0] if top_recommendations else {}
        resolved_strike = (
            best_recommendation.get('strike')
            if isinstance(best_recommendation, dict) else None
        )
        if resolved_strike in (None, '', 0):
            resolved_strike = strategy_results.get('best_strike')
        if resolved_strike in (None, '', 0):
            return None
        try:
            return float(resolved_strike)
        except (TypeError, ValueError):
            return None

    def _synchronize_strategy_recommendation_strikes(self, recommendations: list) -> list:
        if not recommendations:
            return []

        strategy_mapping = {
            'Long Call': 'long_call',
            'Bull Call Spread': 'long_call',
            'Covered Call': 'short_call',
            'Long Put': 'long_put',
            'Bear Put Spread': 'long_put',
            'Short Put': 'short_put',
            'Bull Put Spread': 'short_put',
            'Short Call': 'short_call',
            'Bear Call Spread': 'short_call',
        }
        sanitized_recommendations = [copy.deepcopy(rec) for rec in recommendations]
        module22_results = self.analysis_results.get('module22_optimal_strike', {}) or {}
        module22_status = module22_results.get('status') if isinstance(module22_results, dict) else None
        module22_reason = module22_results.get('reason') if isinstance(module22_results, dict) else None

        if not isinstance(module22_results, dict) or not module22_results or module22_status in ('skipped', 'error'):
            note = 'Module 22 skipped; executable strike withheld until a tradable session is available'
            if module22_reason:
                note = f'{note} ({module22_reason})'
            for rec in sanitized_recommendations:
                if not isinstance(rec, dict):
                    continue
                rec['suggested_strike'] = None
                reasoning = rec.get('reasoning')
                if not isinstance(reasoning, list):
                    reasoning = [str(reasoning)] if reasoning else []
                if note not in reasoning:
                    reasoning.append(note)
                rec['reasoning'] = reasoning
            return sanitized_recommendations

        for rec in sanitized_recommendations:
            if not isinstance(rec, dict):
                continue
            strategy_name = str(rec.get('strategy_name', ''))
            strategy_key = None
            for label, candidate_key in strategy_mapping.items():
                if label in strategy_name:
                    strategy_key = candidate_key
                    break
            resolved_strike = self._resolve_module22_recommendation_strike(
                strategy_key,
                module22_results.get(strategy_key, {}) if strategy_key else {},
            )
            rec['suggested_strike'] = resolved_strike
            if resolved_strike is None and strategy_key:
                note = 'Module 22 did not produce an executable strike for this strategy'
                reasoning = rec.get('reasoning')
                if not isinstance(reasoning, list):
                    reasoning = [str(reasoning)] if reasoning else []
                if note not in reasoning:
                    reasoning.append(note)
                rec['reasoning'] = reasoning

        return sanitized_recommendations

    def _run_module11_with_parity_context(
        self,
        parity_result: dict,
        stock_price: float,
        strike_price: float,
        call_premium: float,
        put_premium: float,
        risk_free_rate: float,
        time_to_expiration: float,
        dividend_yield: float = 0.0
    ) -> dict:
        """Align Module 11 display fields to the Module 19 parity result."""
        try:
            logger.info("  Running Module 11 with parity-aligned display context...")

            synthetic_calc = SyntheticStockCalculator()
            expected_dividend = 0.0
            if dividend_yield > 0:
                expected_dividend = stock_price * dividend_yield * time_to_expiration

            synthetic_result = synthetic_calc.calculate(
                strike_price=strike_price,
                call_premium=call_premium,
                put_premium=put_premium,
                current_stock_price=stock_price,
                risk_free_rate=risk_free_rate,
                time_to_expiration=time_to_expiration,
                expected_dividend=expected_dividend,
                dividend_time=time_to_expiration / 2.0 if expected_dividend > 0 else None
            )

            result_dict = synthetic_result.to_dict()
            raw_synthetic_price = result_dict.get('synthetic_price')
            raw_difference = result_dict.get('difference')
            parity_deviation_raw = parity_result.get('deviation', 0) if isinstance(parity_result, dict) else 0
            try:
                parity_deviation = float(parity_deviation_raw or 0.0)
            except (TypeError, ValueError):
                parity_deviation = 0.0

            aligned_synthetic_price = round(float(stock_price) + parity_deviation, 4)
            aligned_difference = round(float(stock_price) - aligned_synthetic_price, 4)

            result_dict.update({
                'synthetic_price': aligned_synthetic_price,
                'difference': aligned_difference,
                'arbitrage_opportunity': bool(parity_result.get('arbitrage_opportunity', False)) if isinstance(parity_result, dict) else False,
                'strategy': (
                    parity_result.get('strategy')
                    if isinstance(parity_result, dict) and parity_result.get('strategy')
                    else result_dict.get('strategy')
                ),
                'triggered_by_parity': True,
                'parity_deviation': parity_result.get('deviation') if isinstance(parity_result, dict) else None,
                'raw_synthetic_price': raw_synthetic_price,
                'raw_difference': raw_difference,
            })

            logger.info("  * Module 11 display aligned to Module 19")
            logger.info(f"    Display synthetic price: ${aligned_synthetic_price:.2f}")
            logger.info(f"    Display difference: ${aligned_difference:.2f}")
            return result_dict

        except Exception as e:
            logger.error(f"  x Module 11 parity alignment failed: {e}")
            return None

    def _generate_arbitrage_strategy(
        self,
        parity_result: dict,
        synthetic_result: dict,
        stock_price: float,
        strike_price: float
    ) -> dict:
        """
        Task 3.2: 生成完整的套利策略建議
        
        參數:
            parity_result: Module 19 的 Parity 驗證結果
            synthetic_result: Module 11 的合成正股結果
            stock_price: 當前股價
            strike_price: 行使價
        
        返回:
            dict: 套利策略詳情
        """
        try:
            deviation = parity_result.get('deviation', 0)
            theoretical_profit = parity_result.get('theoretical_profit', 0)
            
            # Task 3.2.2-3.2.3: 根據偏離方向確定策略類型
            if deviation > 0:
                # Call 相對高估 → Short Synthetic
                strategy_type = 'short_synthetic'
                strategy_name = '合成 Short Stock'
                
                # Task 3.2.1: 生成策略腿
                legs = [
                    {'action': '沽出', 'type': 'Call', 'strike': strike_price, 'quantity': 1},
                    {'action': '買入', 'type': 'Put', 'strike': strike_price, 'quantity': 1},
                    {'action': '買入', 'type': 'Stock', 'strike': None, 'quantity': 100}
                ]
                
                # Task 3.2.5: 風險分析
                risks = [
                    '執行風險：需要同時執行多個交易',
                    '流動性風險：期權市場流動性不足可能導致滑點',
                    '時間風險：價格可能在執行過程中變化',
                    '保證金風險：沽出 Call 需要保證金'
                ]
                
            else:
                # Put 相對高估 → Long Synthetic
                strategy_type = 'long_synthetic'
                strategy_name = '合成 Long Stock'
                
                legs = [
                    {'action': '買入', 'type': 'Call', 'strike': strike_price, 'quantity': 1},
                    {'action': '沽出', 'type': 'Put', 'strike': strike_price, 'quantity': 1},
                    {'action': '沽出', 'type': 'Stock', 'strike': None, 'quantity': 100}
                ]
                
                risks = [
                    '執行風險：需要同時執行多個交易',
                    '流動性風險：期權市場流動性不足可能導致滑點',
                    '時間風險：價格可能在執行過程中變化',
                    '融券風險：需要融券賣出股票',
                    '保證金風險：沽出 Put 需要保證金'
                ]
            
            # Task 3.2.4: 計算理論利潤
            max_profit = theoretical_profit
            max_loss = 0.0  # 理論上無風險（實際有執行風險）
            break_even = stock_price
            
            # Task 3.2.6: 生成執行步驟
            execution_steps = [
                f'1. 同時下單：{legs[0]["action"]} {legs[0]["type"]} + {legs[1]["action"]} {legs[1]["type"]} + {legs[2]["action"]} {legs[2]["type"]}',
                '2. 確保所有訂單以限價單執行，避免滑點',
                '3. 持有至到期日或 Parity 恢復正常',
                f'4. 理論利潤約 ${theoretical_profit:.2f}（扣除交易成本前）'
            ]
            
            strategy = {
                'strategy_type': strategy_type,
                'strategy_name': strategy_name,
                'legs': legs,
                'theoretical_profit': theoretical_profit,
                'risk_analysis': {
                    'max_profit': max_profit,
                    'max_loss': max_loss,
                    'break_even': break_even,
                    'risks': risks
                },
                'execution_steps': execution_steps,
                'note': '此為理論套利策略，實際執行需考慮交易成本、滑點和市場流動性'
            }
            
            logger.info(f"  * 套利策略生成完成: {strategy_name}")
            
            return strategy
            
        except Exception as e:
            logger.error(f"  x 套利策略生成失敗: {e}")
            return {
                'strategy_type': 'unknown',
                'error': str(e)
            }
    
    def run_manual_analysis(self, ticker: str, manual_data: dict, confidence: float = 1.0):
        """
        手動輸入模式分析 - 繞過 API，使用用戶提供的數據
        
        參數:
            ticker: 股票代碼
            manual_data: 手動輸入的數據字典，包含:
                - stock_price: 當前股價 (必填)
                - strike: 行使價 (必填)
                - expiration: 到期日 YYYY-MM-DD (必填)
                - premium: 期權價格
                - option_type: 'C' 或 'P'
                - iv: 隱含波動率 (%)
                - bid/ask: 買賣價
                - delta/gamma/theta: Greeks
                - open_interest/volume: 持倉量/成交量
            confidence: IV 信心度 Z 值
        
        返回:
            dict: 分析結果
        """
        try:
            logger.info(f"\n開始手動模式分析 {ticker}")
            self.analysis_results = {}
            
            # 提取手動數據
            stock_price = manual_data['stock_price']
            strike = manual_data['strike']
            expiration = manual_data['expiration']
            premium = manual_data.get('premium', 0)
            option_type = self._normalize_manual_option_type(manual_data.get('option_type', 'C'))
            iv = manual_data.get('iv')
            bid = manual_data.get('bid', 0)
            ask = manual_data.get('ask', 0)
            delta = manual_data.get('delta')
            gamma = manual_data.get('gamma')
            theta = manual_data.get('theta')
            open_interest = manual_data.get('open_interest', 0)
            volume = manual_data.get('volume', 0)
            
            # 計算到期天數
            from utils.options_calendar import EASTERN
            trading_calc = getattr(self.fetcher, 'trading_days_calc', None)
            expiration_context = self._build_expiration_context(
                expiration,
                now=datetime.now(EASTERN),
                market_calendar=getattr(trading_calc, 'calendar', None),
                uses_trading_day_count=bool(trading_calc),
            )
            days_to_expiration = expiration_context['days_to_expiration']
            time_to_expiry = expiration_context['time_to_expiration_years']
            
            logger.info(f"  股價: ${stock_price:.2f}")
            logger.info(f"  行使價: ${strike:.2f}")
            logger.info(f"  到期日: {expiration} ({days_to_expiration} 天)")
            _manual_is_call = str(option_type or '').strip().upper() in {'C', 'CALL'}
            manual_borrow_rate = float(manual_data.get('borrow_rate', 0.0) or 0.0)
            logger.info(f"  期權類型: {'Call' if _manual_is_call else 'Put'}")
            logger.info(f"  期權價格: ${premium:.2f}")
            logger.info(f"  IV: {iv:.1f}%")
            
            # 模塊1: 支持/阻力位 (IV法)
            sr_calc = SupportResistanceCalculator()
            sr_results_multi = sr_calc.calculate_multi_confidence(
                stock_price=stock_price,
                implied_volatility=iv,
                days_to_expiration=int(days_to_expiration),
                confidence_levels=['68%', '80%', '90%', '95%', '99%'],
                time_to_expiration_years=time_to_expiry,
            )
            self.analysis_results['module1_support_resistance_multi'] = sr_results_multi
            logger.info("* 模塊1完成: 支持/阻力位")
            
            # 模塊2: 公允值
            analysis_date_str = datetime.now().strftime('%Y-%m-%d')
            fv_calc = FairValueCalculator()
            fv_result = fv_calc.calculate(
                stock_price=stock_price,
                risk_free_rate=float(manual_data.get('risk_free_rate', 4.5) if manual_data.get('risk_free_rate') is not None else 4.5),
                expiration_date=expiration,
                expected_dividend=0,
                calculation_date=analysis_date_str,
                days_to_expiration=days_to_expiration,
                calendar_days_to_expiration=expiration_context['calendar_days_to_expiration'],
                trading_days_to_expiration=expiration_context['trading_days_to_expiration'],
                time_to_expiration_years=time_to_expiry,
                day_count_basis=expiration_context['day_count_basis'],
                borrow_rate=float(manual_data.get('borrow_rate', 0.0) or 0.0),
            )
            self.analysis_results['module2_fair_value'] = fv_result.to_dict()
            logger.info("* 模塊2完成: 公允值")
            
            # 模塊7-10: 單腿策略損益
            price_scenarios = [
                round(stock_price * 0.9, 2),
                round(stock_price, 2),
                round(stock_price * 1.1, 2)
            ]
            
            if _manual_is_call:
                # Long Call
                long_call_calc = LongCallCalculator()
                long_call_results = [
                    long_call_calc.calculate(
                        strike_price=strike,
                        option_premium=premium,
                        stock_price_at_expiry=price,
                        calculation_date=analysis_date_str
                    ).to_dict()
                    for price in price_scenarios
                ]
                self.analysis_results['module7_long_call'] = long_call_results
                logger.info("* 模塊7完成: Long Call 損益")
                
                # Short Call
                short_call_calc = ShortCallCalculator()
                short_call_results = [
                    short_call_calc.calculate(
                        strike_price=strike,
                        option_premium=premium,
                        stock_price_at_expiry=price,
                        calculation_date=analysis_date_str
                    ).to_dict()
                    for price in price_scenarios
                ]
                self.analysis_results['module9_short_call'] = short_call_results
                logger.info("* 模塊9完成: Short Call 損益")
            else:
                # Long Put
                long_put_calc = LongPutCalculator()
                long_put_results = [
                    long_put_calc.calculate(
                        strike_price=strike,
                        option_premium=premium,
                        stock_price_at_expiry=price,
                        calculation_date=analysis_date_str
                    ).to_dict()
                    for price in price_scenarios
                ]
                self.analysis_results['module8_long_put'] = long_put_results
                logger.info("* 模塊8完成: Long Put 損益")
                
                # Short Put
                short_put_calc = ShortPutCalculator()
                short_put_results = [
                    short_put_calc.calculate(
                        strike_price=strike,
                        option_premium=premium,
                        stock_price_at_expiry=price,
                        calculation_date=analysis_date_str
                    ).to_dict()
                    for price in price_scenarios
                ]
                self.analysis_results['module10_short_put'] = short_put_results
                logger.info("* 模塊10完成: Short Put 損益")
            
            # 模塊15: 理論價計算 (Black-Scholes 或 American BAW)
            manual_r_pct = float(manual_data.get('risk_free_rate', 4.5) if manual_data.get('risk_free_rate') is not None else 4.5)
            manual_r_dec = manual_r_pct / 100.0
            is_index = str(ticker or '').strip().upper() in {'SPX', 'XSP', 'VIX', 'NDX', 'RUT', 'DJX'}
            pricing_option_type = 'call' if _manual_is_call else 'put'
            if is_index:
                bs_calc = BlackScholesCalculator()
                bs_result = bs_calc.calculate_option_price(
                    stock_price=stock_price,
                    strike_price=strike,
                    time_to_expiration=time_to_expiry,
                    risk_free_rate=manual_r_dec,
                    volatility=iv / 100.0,
                    option_type=pricing_option_type,
                    borrow_rate=manual_borrow_rate,
                )
                self.analysis_results['module15_black_scholes'] = bs_result.to_dict()
                logger.info("* 模塊15完成: Black-Scholes 理論價")
            else:
                try:
                    from calculation_layer.american_option_pricer import AmericanOptionPricer
                    am_calc = AmericanOptionPricer()
                    am_result = am_calc.calculate_american_price(
                        stock_price=stock_price,
                        strike_price=strike,
                        risk_free_rate=manual_r_dec,
                        time_to_expiration=time_to_expiry,
                        volatility=iv / 100.0,
                        option_type=pricing_option_type,
                        borrow_rate=manual_borrow_rate,
                    )
                    intrinsic_val = max(0.0, stock_price - strike if pricing_option_type == 'call' else strike - stock_price)
                    self.analysis_results['module15_black_scholes'] = {
                        'option_price': round(am_result.american_price, 4),
                        'intrinsic_value': round(intrinsic_val, 4),
                        'time_value': round(max(0.0, am_result.american_price - intrinsic_val), 4),
                        'early_exercise_premium': round(am_result.early_exercise_premium, 4),
                        'european_price': round(am_result.european_price, 4),
                        'model_used': am_result.model_used
                    }
                    logger.info("* 模塊15完成: American CRR 理論價")
                except ImportError as e:
                    logger.warning(f"美式模型載入失敗: {e}，回退使用 Black-Scholes")
                    bs_calc = BlackScholesCalculator()
                    bs_result = bs_calc.calculate_option_price(
                        stock_price=stock_price,
                        strike_price=strike,
                        time_to_expiration=time_to_expiry,
                        risk_free_rate=manual_r_dec,
                        volatility=iv / 100.0,
                        option_type=pricing_option_type,
                        borrow_rate=manual_borrow_rate,
                    )
                    self.analysis_results['module15_black_scholes'] = bs_result.to_dict()
                    logger.info("* 模塊15完成: Black-Scholes 理論價 (Fallback)")
            
            # 模塊16: Greeks（如果用戶沒提供，使用計算值）
            greeks_calc = GreeksCalculator()
            greeks_result = greeks_calc.calculate_all_greeks(
                stock_price=stock_price,
                strike_price=strike,
                time_to_expiration=time_to_expiry,
                risk_free_rate=manual_r_dec,
                volatility=iv / 100.0,
                option_type=pricing_option_type,
                is_american=(not is_index),
                borrow_rate=manual_borrow_rate,
            )
            
            # 如果用戶提供了 Greeks，使用用戶的值
            greeks_dict = greeks_result.to_dict()
            if delta is not None:
                greeks_dict['delta'] = delta
                greeks_dict['delta_source'] = 'manual'
            if gamma is not None:
                greeks_dict['gamma'] = gamma
                greeks_dict['gamma_source'] = 'manual'
            if theta is not None:
                greeks_dict['theta'] = theta
                greeks_dict['theta_source'] = 'manual'
            
            self.analysis_results['module16_greeks'] = greeks_dict
            logger.info("* 模塊16完成: Greeks")
            
            # 模塊33: Wolfram 數學驗證
            from calculation_layer.module33_wolfram_verification import WolframVerifier
            wolfram_verifier = WolframVerifier()
            # 估算損益平衡點
            breakeven_target = strike + premium if pricing_option_type == 'call' else strike - premium
            wolfram_result = wolfram_verifier.verify(
                stock_price=stock_price,
                strike_price=strike,
                time_to_expiration_years=time_to_expiry,
                risk_free_rate=manual_r_dec,
                volatility=iv / 100.0,
                option_type=pricing_option_type,
                breakeven_price=breakeven_target
            )
            self.analysis_results['module33_wolfram_verification'] = wolfram_result
            logger.info("* 模塊33完成: Wolfram 數學驗證")
            
            # 記錄手動輸入的數據
            self.analysis_results['manual_input'] = {
                'stock_price': stock_price,
                'strike': strike,
                'expiration': expiration,
                'days_to_expiration': days_to_expiration,
                'premium': premium,
                'option_type': option_type,
                'iv': iv,
                'bid': bid,
                'ask': ask,
                'bid_ask_spread': ask - bid if bid and ask else None,
                'delta': delta,
                'gamma': gamma,
                'theta': theta,
                'open_interest': open_interest,
                'volume': volume
            }
            
            # 生成報告
            logger.info("\n→ 生成分析報告...")
            
            # 構建簡化的 analysis_data 用於報告
            analysis_data = {
                'ticker': ticker,
                'current_price': stock_price,
                'implied_volatility': iv,
                'expiration_date': expiration,
                'days_to_expiration': days_to_expiration,
                'calendar_days_to_expiration': expiration_context['calendar_days_to_expiration'],
                'trading_days_to_expiration': expiration_context['trading_days_to_expiration'],
                'day_count_basis': expiration_context['day_count_basis'],
                'time_to_expiration_years': time_to_expiry,
                'analysis_date': analysis_date_str,
                'atm_option': {
                    'strike': strike,
                    'call' if _manual_is_call else 'put': {
                        'bid': bid,
                        'ask': ask,
                        'lastPrice': premium,
                        'volume': volume,
                        'openInterest': open_interest,
                        'delta': delta,
                        'gamma': gamma,
                        'theta': theta
                    }
                },
                'data_source': 'manual_input'
            }
            
            report = self.report_generator.generate(
                ticker=ticker,
                analysis_date=analysis_date_str,
                raw_data=analysis_data,
                calculation_results=self.analysis_results
            )
            
            logger.info("=" * 70)
            logger.info("手動模式分析完成！")
            logger.info("=" * 70)
            
            return {
                'status': 'success',
                'ticker': ticker,
                'timestamp': datetime.now(),
                'raw_data': analysis_data,
                'calculations': self.analysis_results,
                'report': report,
                'mode': 'manual'
            }
            
        except Exception as e:
            logger.error(f"\nx 手動模式分析失敗: {e}")
            import traceback
            traceback.print_exc()
            return {
                'status': 'error',
                'message': str(e)
            }
    
    def run_hybrid_analysis(self, ticker: str, expiration: str, 
                           user_overrides: dict, confidence: float = 1.0):
        """
        混合模式分析 - 從 API 獲取股票數據，用戶補充期權數據
        
        參數:
            ticker: 股票代碼
            expiration: 到期日 YYYY-MM-DD
            user_overrides: 用戶覆蓋的數據，可包含:
                - strike: 行使價 (必填)
                - premium: 期權價格
                - option_type: 'C' 或 'P'
                - iv: 隱含波動率 (%)
                - bid/ask: 買賣價
                - delta/gamma/theta/vega/rho: Greeks
                - open_interest/volume: 持倉量/成交量
                - stock_price: 覆蓋 API 股價
                - eps/pe/dividend: 覆蓋基本面數據
            confidence: IV 信心度 Z 值
        
        返回:
            dict: 分析結果
        """
        try:
            logger.info(f"\n開始混合模式分析 {ticker}")
            self.analysis_results = {}
            
            # 第1步: 從 API 獲取股票基本數據
            logger.info("→ 從 API 獲取股票基本數據...")
            
            stock_info = self.fetcher.get_stock_info(ticker)
            if not stock_info:
                logger.warning("! API 無法獲取股票數據，使用用戶提供的數據")
                stock_info = {}
            
            # 獲取無風險利率（允許顯式 0.0；未指定時優先取期限匹配殖利率曲線）
            risk_free_rate = user_overrides.get('risk_free_rate')
            if risk_free_rate is None:
                try:
                    rate_ctx = self.fetcher.get_option_pricing_rate(expiration)
                    if isinstance(rate_ctx, dict) and rate_ctx.get('pricing_eligible') and rate_ctx.get('rate_percent') is not None:
                        risk_free_rate = float(rate_ctx['rate_percent'])
                except Exception:
                    risk_free_rate = None
            if risk_free_rate is None:
                try:
                    risk_free_rate = self.fetcher.get_risk_free_rate()
                except Exception:
                    risk_free_rate = None
            if risk_free_rate is None:
                raise ValueError(
                    "無風險利率不可用，不能使用未核實的預設值進行混合模式期權定價；"
                    "請提供 risk_free_rate 或恢復可核對的利率來源。"
                )
            risk_free_rate = float(risk_free_rate)

            # 合併數據：API 數據 + 用戶覆蓋
            stock_price = user_overrides.get('stock_price') or stock_info.get('current_price') or stock_info.get('price')
            if not stock_price:
                raise ValueError("無法獲取股價，請使用 --stock-price 參數提供")

            strike = user_overrides.get('strike')
            if not strike:
                raise ValueError("請使用 --strike 參數提供行使價")

            option_type = user_overrides.get('option_type', 'C')
            option_right = 'C' if str(option_type or '').strip().upper().startswith('C') else 'P'
            pricing_option_type = 'call' if option_right == 'C' else 'put'
            premium = user_overrides.get('premium', 0)
            iv = user_overrides.get('iv')
            if iv is None or float(iv) <= 0:
                raise ValueError("請使用 --iv 參數提供有效的隱含波動率（百分比，例如 30 代表 30%）")
            iv = float(iv)
            bid = user_overrides.get('bid', 0)
            ask = user_overrides.get('ask', 0)
            delta = user_overrides.get('delta')
            gamma = user_overrides.get('gamma')
            theta = user_overrides.get('theta')
            vega = user_overrides.get('vega')
            rho = user_overrides.get('rho')
            open_interest = user_overrides.get('open_interest', 0)
            volume = user_overrides.get('volume', 0)
            
            # 基本面數據
            eps = user_overrides.get('eps') or stock_info.get('eps') or stock_info.get('eps_ttm')
            pe = user_overrides.get('pe') or stock_info.get('pe_ratio') or stock_info.get('pe')
            dividend = user_overrides.get('dividend') or stock_info.get('annual_dividend', 0)
            
            # 計算到期天數
            from utils.options_calendar import EASTERN
            trading_calc = getattr(self.fetcher, 'trading_days_calc', None)
            expiration_context = self._build_expiration_context(
                expiration,
                now=datetime.now(EASTERN),
                market_calendar=getattr(trading_calc, 'calendar', None),
                uses_trading_day_count=bool(trading_calc),
            )
            days_to_expiration = expiration_context['days_to_expiration']
            time_to_expiry = expiration_context['time_to_expiration_years']
            
            _hybrid_is_call = str(option_type or '').strip().upper() in {'C', 'CALL'}
            hybrid_borrow_rate = float(user_overrides.get('borrow_rate', 0.0) or 0.0)
            logger.info(f"\n=== 數據來源摘要 ===")
            logger.info(f"  股價: ${stock_price:.2f} {'(API)' if not user_overrides.get('stock_price') else '(手動)'}")
            logger.info(f"  行使價: ${strike:.2f} (手動)")
            logger.info(f"  到期日: {expiration} ({days_to_expiration} 天)")
            logger.info(f"  期權類型: {'Call' if _hybrid_is_call else 'Put'}")
            logger.info(f"  期權價格: ${premium:.2f} (手動)")
            logger.info(f"  IV: {iv:.1f}% (手動)")
            logger.info(f"  無風險利率: {risk_free_rate:.2f}%")
            if eps:
                logger.info(f"  EPS: ${eps:.2f} {'(API)' if not user_overrides.get('eps') else '(手動)'}")
            if pe:
                logger.info(f"  P/E: {pe:.2f} {'(API)' if not user_overrides.get('pe') else '(手動)'}")
            
            # 構建 analysis_data
            analysis_date_str = datetime.now().strftime('%Y-%m-%d')
            analysis_data = {
                'ticker': ticker,
                'current_price': stock_price,
                'implied_volatility': iv,
                'expiration_date': expiration,
                'days_to_expiration': days_to_expiration,
                'calendar_days_to_expiration': expiration_context['calendar_days_to_expiration'],
                'trading_days_to_expiration': expiration_context['trading_days_to_expiration'],
                'day_count_basis': expiration_context['day_count_basis'],
                'time_to_expiration_years': time_to_expiry,
                'analysis_date': analysis_date_str,
                'risk_free_rate': risk_free_rate,
                'eps': eps,
                'pe_ratio': pe,
                'annual_dividend': dividend,
                'atm_option': {
                    'strike': strike,
                    'call' if _hybrid_is_call else 'put': {
                        'bid': bid,
                        'ask': ask,
                        'lastPrice': premium,
                        'volume': volume,
                        'openInterest': open_interest,
                        'delta': delta,
                        'gamma': gamma,
                        'theta': theta
                    }
                },
                'data_source': 'hybrid (API + manual)'
            }
            
            # 運行計算模塊
            logger.info("\n→ 運行計算模塊...")
            
            # 模塊1: 支持/阻力位
            sr_calc = SupportResistanceCalculator()
            sr_results_multi = sr_calc.calculate_multi_confidence(
                stock_price=stock_price,
                implied_volatility=iv,
                days_to_expiration=int(days_to_expiration),
                confidence_levels=['68%', '80%', '90%', '95%', '99%'],
                time_to_expiration_years=time_to_expiry,
            )
            self.analysis_results['module1_support_resistance_multi'] = sr_results_multi
            logger.info("* 模塊1完成: 支持/阻力位")
            
            # 模塊2: 公允值
            fv_calc = FairValueCalculator()
            fv_result = fv_calc.calculate(
                stock_price=stock_price,
                risk_free_rate=risk_free_rate,
                expiration_date=expiration,
                expected_dividend=dividend or 0,
                calculation_date=analysis_date_str,
                days_to_expiration=days_to_expiration,
                calendar_days_to_expiration=expiration_context['calendar_days_to_expiration'],
                trading_days_to_expiration=expiration_context['trading_days_to_expiration'],
                time_to_expiration_years=time_to_expiry,
                day_count_basis=expiration_context['day_count_basis'],
                borrow_rate=hybrid_borrow_rate,
            )
            self.analysis_results['module2_fair_value'] = fv_result.to_dict()
            logger.info("* 模塊2完成: 公允值")
            
            # 模塊4: PE估值（如果有數據）
            if eps and pe and eps > 0 and pe > 0:
                pe_calc = PEValuationCalculator()
                pe_result = pe_calc.calculate(
                    eps=eps,
                    pe_multiple=pe,
                    current_price=stock_price,
                    calculation_date=analysis_date_str
                )
                self.analysis_results['module4_pe_valuation'] = pe_result.to_dict()
                logger.info("* 模塊4完成: PE估值")
            
            # 模塊7-10: 單腿策略損益
            price_scenarios = [
                round(stock_price * 0.9, 2),
                round(stock_price, 2),
                round(stock_price * 1.1, 2)
            ]
            
            if _hybrid_is_call:
                long_call_calc = LongCallCalculator()
                long_call_results = [
                    long_call_calc.calculate(
                        strike_price=strike,
                        option_premium=premium,
                        stock_price_at_expiry=price,
                        calculation_date=analysis_date_str
                    ).to_dict()
                    for price in price_scenarios
                ]
                self.analysis_results['module7_long_call'] = long_call_results
                logger.info("* 模塊7完成: Long Call 損益")
                
                short_call_calc = ShortCallCalculator()
                short_call_results = [
                    short_call_calc.calculate(
                        strike_price=strike,
                        option_premium=premium,
                        stock_price_at_expiry=price,
                        calculation_date=analysis_date_str
                    ).to_dict()
                    for price in price_scenarios
                ]
                self.analysis_results['module9_short_call'] = short_call_results
                logger.info("* 模塊9完成: Short Call 損益")
            else:
                long_put_calc = LongPutCalculator()
                long_put_results = [
                    long_put_calc.calculate(
                        strike_price=strike,
                        option_premium=premium,
                        stock_price_at_expiry=price,
                        calculation_date=analysis_date_str
                    ).to_dict()
                    for price in price_scenarios
                ]
                self.analysis_results['module8_long_put'] = long_put_results
                logger.info("* 模塊8完成: Long Put 損益")
                
                short_put_calc = ShortPutCalculator()
                short_put_results = [
                    short_put_calc.calculate(
                        strike_price=strike,
                        option_premium=premium,
                        stock_price_at_expiry=price,
                        calculation_date=analysis_date_str
                    ).to_dict()
                    for price in price_scenarios
                ]
                self.analysis_results['module10_short_put'] = short_put_results
                logger.info("* 模塊10完成: Short Put 損益")
            
            # 模塊15: 理論價計算 (Black-Scholes 或 American CRR)
            is_index = str(ticker or '').strip().upper() in {'SPX', 'XSP', 'VIX', 'NDX', 'RUT', 'DJX'}
            if is_index:
                bs_calc = BlackScholesCalculator()
                bs_result = bs_calc.calculate_option_price(
                    stock_price=stock_price,
                    strike_price=strike,
                    time_to_expiration=time_to_expiry,
                    risk_free_rate=risk_free_rate / 100.0,
                    volatility=iv / 100.0,
                    option_type=pricing_option_type,
                    borrow_rate=hybrid_borrow_rate,
                )
                self.analysis_results['module15_black_scholes'] = bs_result.to_dict()
                logger.info("* 模塊15完成: Black-Scholes 理論價")
            else:
                try:
                    from calculation_layer.american_option_pricer import AmericanOptionPricer
                    am_calc = AmericanOptionPricer()
                    am_result = am_calc.calculate_american_price(
                        stock_price=stock_price,
                        strike_price=strike,
                        risk_free_rate=risk_free_rate / 100.0,
                        time_to_expiration=time_to_expiry,
                        volatility=iv / 100.0,
                        option_type=pricing_option_type,
                        borrow_rate=hybrid_borrow_rate,
                    )
                    intrinsic_val = max(0.0, stock_price - strike if pricing_option_type == 'call' else strike - stock_price)
                    self.analysis_results['module15_black_scholes'] = {
                        'option_price': round(am_result.american_price, 4),
                        'intrinsic_value': round(intrinsic_val, 4),
                        'time_value': round(max(0.0, am_result.american_price - intrinsic_val), 4),
                        'early_exercise_premium': round(am_result.early_exercise_premium, 4),
                        'european_price': round(am_result.european_price, 4),
                        'model_used': am_result.model_used
                    }
                    logger.info("* 模塊15完成: American CRR 理論價")
                except ImportError as e:
                    logger.warning(f"美式模型載入失敗: {e}，回退使用 Black-Scholes")
                    bs_calc = BlackScholesCalculator()
                    bs_result = bs_calc.calculate_option_price(
                        stock_price=stock_price,
                        strike_price=strike,
                        time_to_expiration=time_to_expiry,
                        risk_free_rate=risk_free_rate / 100.0,
                        volatility=iv / 100.0,
                        option_type=pricing_option_type,
                        borrow_rate=hybrid_borrow_rate,
                    )
                    self.analysis_results['module15_black_scholes'] = bs_result.to_dict()
                    logger.info("* 模塊15完成: Black-Scholes 理論價 (Fallback)")

            # 模塊16: Greeks
            greeks_calc = GreeksCalculator()
            greeks_result = greeks_calc.calculate_all_greeks(
                stock_price=stock_price,
                strike_price=strike,
                time_to_expiration=time_to_expiry,
                risk_free_rate=risk_free_rate / 100.0,
                volatility=iv / 100.0,
                option_type=pricing_option_type,
                is_american=(not is_index),
                borrow_rate=hybrid_borrow_rate,
            )
            
            greeks_dict = greeks_result.to_dict()
            # 用戶提供的 Greeks 覆蓋計算值
            if delta is not None:
                greeks_dict['delta'] = delta
                greeks_dict['delta_source'] = 'manual (IBKR)'
            if gamma is not None:
                greeks_dict['gamma'] = gamma
                greeks_dict['gamma_source'] = 'manual (IBKR)'
            if theta is not None:
                greeks_dict['theta'] = theta
                greeks_dict['theta_source'] = 'manual (IBKR)'
            if vega is not None:
                greeks_dict['vega'] = vega
                greeks_dict['vega_source'] = 'manual (IBKR)'
            if rho is not None:
                greeks_dict['rho'] = rho
                greeks_dict['rho_source'] = 'manual (IBKR)'
            
            self.analysis_results['module16_greeks'] = greeks_dict
            logger.info("* 模塊16完成: Greeks")
            
            # 模塊33: Wolfram 數學驗證
            from calculation_layer.module33_wolfram_verification import WolframVerifier
            wolfram_verifier = WolframVerifier()
            # 估算損益平衡點
            breakeven_target = strike + premium if option_type.lower() in ('c', 'call') else strike - premium
            wolfram_result = wolfram_verifier.verify(
                stock_price=stock_price,
                strike_price=strike,
                time_to_expiration_years=time_to_expiry,
                risk_free_rate=risk_free_rate / 100.0,
                volatility=iv / 100.0,
                option_type=option_type,
                breakeven_price=breakeven_target
            )
            self.analysis_results['module33_wolfram_verification'] = wolfram_result
            logger.info("* 模塊33完成: Wolfram 數學驗證")
            
            # 記錄數據來源
            self.analysis_results['data_sources'] = {
                'mode': 'hybrid',
                'api_data': ['stock_price', 'eps', 'pe', 'risk_free_rate'] if not user_overrides.get('stock_price') else [],
                'manual_data': list(user_overrides.keys())
            }
            
            # 生成報告
            logger.info("\n→ 生成分析報告...")
            report = self.report_generator.generate(
                ticker=ticker,
                analysis_date=analysis_date_str,
                raw_data=analysis_data,
                calculation_results=self.analysis_results
            )
            
            logger.info("=" * 70)
            logger.info("混合模式分析完成！")
            logger.info("=" * 70)
            
            return {
                'status': 'success',
                'ticker': ticker,
                'timestamp': datetime.now(),
                'raw_data': analysis_data,
                'calculations': self.analysis_results,
                'report': report,
                'mode': 'hybrid'
            }
            
        except Exception as e:
            logger.error(f"\nx 混合模式分析失敗: {e}")
            import traceback
            traceback.print_exc()
            return {
                'status': 'error',
                'message': str(e)
            }


def main():
    """主函數"""
    paper_target = resolve_ibkr_connection_target(mode='paper', host=settings.IBKR_HOST)
    live_target = resolve_ibkr_connection_target(mode='live', host=settings.IBKR_HOST)
    parser = argparse.ArgumentParser(
        description='美股期權分析系統 - 基於《期權制勝》書籍'
    )
    parser.add_argument('--ticker', type=str, required=True,
                       help='股票代碼 (例: AAPL, MSFT)')
    parser.add_argument('--expiration', type=str, default=None,
                       help='期權到期日期 (格式: YYYY-MM-DD, 可選)')
    parser.add_argument('--confidence', type=float, default=1.0,
                       choices=[1.0, 1.28, 1.645, 2.0],
                       help='IV 信心度 Z 值 (1.0=68%%, 1.28=80%%, 1.645=90%%, 2.0=95%%)')
    parser.add_argument('--strike', type=float, default=None,
                       help='期權行使價 (美元, 可選)')
    parser.add_argument('--premium', type=float, default=None,
                       help='期權價格 (美元, 可選)')
    parser.add_argument('--type', type=str, default=None, choices=['C', 'P', 'c', 'p'],
                       help='期權類型: C (Call) 或 P (Put)')
    parser.add_argument('--use-ibkr', action='store_true', default=None,
                       help='使用 IBKR 數據源 (需要 TWS/Gateway 運行)')
    
    # IBKR 模式選擇
    ibkr_mode_group = parser.add_mutually_exclusive_group()
    ibkr_mode_group.add_argument('--live', action='store_true', default=False,
                                 help=f"使用 IBKR Live 賬戶 ({live_target['mode_label']} via {live_target['platform']} {live_target['host']}:{live_target['port']})")
    ibkr_mode_group.add_argument('--paper', action='store_true', default=False,
                                 help=f"使用 IBKR Paper Trading 賬戶 ({paper_target['mode_label']} via {paper_target['platform']} {paper_target['host']}:{paper_target['port']})")
    
    # 到期日過濾
    parser.add_argument('--monthly-only', action='store_true', default=False,
                       help='只顯示標準月度期權到期日（每月第三個星期五）')
    
    # Phase 5: Dark Pool & Position Tracking
    parser.add_argument('--dark-pool', action='store_true', default=False,
                       help='[Phase 5] 自動攔截 IBKR Dark Pool Ticks (約需60秒) 以獲取機構建倉數據')
    parser.add_argument('--position', type=str, default=None,
                       help='持倉分析，例如 "VZ 2026-06-18 49.5 P"。--premium 為實際入場權利金')
    parser.add_argument('--position-side', choices=('long', 'short'), default='long',
                        help='持倉方向（既有 --position 輸入預設為 long）')
    parser.add_argument('--position-take-profit-pct', type=float,
                        help='止盈門檻，相對入場權利金的百分比')
    parser.add_argument('--position-roll-dte', type=int,
                        help='剩餘日曆天數達門檻時，提示評估轉倉')
    parser.add_argument('--shares-owned', type=int, default=0,
                       help='現有正股股數；>=100 時會啟用 covered-call / 持股管理比較')
    parser.add_argument('--share-cost-basis', type=float, default=None,
                       help='現有正股持倉成本（每股）')
    
    # 手動輸入模式參數（繞過 API）
    parser.add_argument('--manual', action='store_true', default=False,
                       help='完全手動模式，繞過所有 API')
    parser.add_argument('--hybrid', action='store_true', default=False,
                       help='混合模式：API 獲取股票數據 + 手動輸入期權數據')
    
    # 可手動覆蓋的參數（混合模式或手動模式使用）
    parser.add_argument('--stock-price', type=float, default=None,
                       help='當前股價 (手動模式必填，混合模式可選)')
    parser.add_argument('--iv', type=float, default=None,
                       help='隱含波動率 %% (例: 68.6 表示 68.6%%)')
    parser.add_argument('--bid', type=float, default=None,
                       help='期權買價 Bid')
    parser.add_argument('--ask', type=float, default=None,
                       help='期權賣價 Ask')
    parser.add_argument('--delta', type=float, default=None,
                       help='Delta 值')
    parser.add_argument('--gamma', type=float, default=None,
                       help='Gamma 值')
    parser.add_argument('--theta', type=float, default=None,
                       help='Theta 值')
    parser.add_argument('--vega', type=float, default=None,
                       help='Vega 值')
    parser.add_argument('--rho', type=float, default=None,
                       help='Rho 值')
    parser.add_argument('--open-interest', type=int, default=None,
                       help='未平倉合約數')
    parser.add_argument('--volume', type=int, default=None,
                       help='成交量')
    
    # 額外的股票/基本面參數
    parser.add_argument('--eps', type=float, default=None,
                       help='每股盈利 EPS')
    parser.add_argument('--pe', type=float, default=None,
                       help='市盈率 P/E')
    parser.add_argument('--dividend', type=float, default=None,
                       help='年度股息')
    parser.add_argument('--risk-free-rate', type=float, default=None,
                       help='無風險利率 %% (默認 4.5)')
    
    args = parser.parse_args()
    
    # 解析現有持倉 --position ("VZ 2026-06-18 49.5 P")
    is_existing_position = False
    if args.position:
        try:
            parts = args.position.split()
            if len(parts) >= 4:
                args.ticker = parts[0].upper()
                args.expiration = parts[1]
                args.strike = float(parts[2])
                args.type = parts[3].upper()
                is_existing_position = True
                print(f"[Phase 5] 追蹤現有部位: {args.ticker} {args.strike} {args.type} 到期日: {args.expiration}")
            else:
                print("⚠️ --position 格式錯誤。正確範例: --position 'VZ 2026-06-18 49.5 P'")
                return
        except Exception as e:
            print(f"⚠️ --position 解析失敗: {e}")
            return
    
    if args.live:
        # 使用 Live 賬戶
        settings.IBKR_SESSION_STATED_BY_USER = 'live'
        if args.use_ibkr is None:
            args.use_ibkr = True  # 自動啟用 IBKR
        live_target = resolve_ibkr_connection_target(mode='live', host=settings.IBKR_HOST)
        logger.info(
            f"IBKR 模式: {live_target['mode_label']} via {live_target['platform']} "
            f"({live_target['host']}:{live_target['port']})"
        )
    elif args.paper:
        # 使用 Paper 賬戶
        settings.IBKR_SESSION_STATED_BY_USER = 'paper'
        if args.use_ibkr is None:
            args.use_ibkr = True  # 自動啟用 IBKR
        paper_target = resolve_ibkr_connection_target(mode='paper', host=settings.IBKR_HOST)
        logger.info(
            f"IBKR 模式: {paper_target['mode_label']} via {paper_target['platform']} "
            f"({paper_target['host']}:{paper_target['port']})"
        )
    else:
        settings.IBKR_SESSION_STATED_BY_USER = None
        if args.use_ibkr or settings.IBKR_ENABLED:
            logger.warning("no IBKR mode stated — IBKR connection disabled for this run")
        args.use_ibkr = False
    
    # 構建用戶覆蓋數據（適用於所有模式）
    user_overrides = {
        'stock_price': args.stock_price,
        'strike': args.strike,
        'expiration': args.expiration,
        'premium': args.premium,
        'option_type': (args.type or 'C').upper() if args.type else None,
        'iv': args.iv,
        'bid': args.bid,
        'ask': args.ask,
        'delta': args.delta,
        'gamma': args.gamma,
        'theta': args.theta,
        'vega': args.vega,
        'rho': args.rho,
        'open_interest': args.open_interest,
        'volume': args.volume,
        'eps': args.eps,
        'pe': args.pe,
        'dividend': args.dividend,
        'risk_free_rate': args.risk_free_rate
    }
    # 移除 None 值
    user_overrides = {k: v for k, v in user_overrides.items() if v is not None}
    
    # 完全手動模式
    if args.manual:
        # 驗證必填參數
        if not args.stock_price:
            print("錯誤: 手動模式需要 --stock-price 參數")
            return 2
        if not args.strike:
            print("錯誤: 手動模式需要 --strike 參數")
            return 2
        if not args.expiration:
            print("錯誤: 手動模式需要 --expiration 參數")
            return 2
        
        # 構建手動數據
        manual_data = {
            'stock_price': args.stock_price,
            'strike': args.strike,
            'expiration': args.expiration,
            'premium': args.premium or ((args.bid + args.ask) / 2 if args.bid and args.ask else 0),
            'option_type': 'call' if (args.type or 'C').upper().startswith('C') else 'put',
            'iv': args.iv,
            'bid': args.bid,
            'ask': args.ask,
            'delta': args.delta,
            'gamma': args.gamma,
            'theta': args.theta,
            'vega': args.vega,
            'rho': args.rho,
            'open_interest': args.open_interest,
            'volume': args.volume,
            'eps': args.eps,
            'pe': args.pe,
            'dividend': args.dividend,
            'risk_free_rate': args.risk_free_rate or 4.5
        }
        
        print("\n" + "=" * 70)
        print("完全手動模式 - 期權分析")
        print("=" * 70)
        
        # 啟動系統（手動模式：跳過外部 API 客戶端初始化）
        system = OptionsAnalysisSystem(use_ibkr=False, initialize_optional_clients=False)
        results = system.run_manual_analysis(
            ticker=args.ticker,
            manual_data=manual_data,
            confidence=args.confidence
        )
    
    # 混合模式：API 獲取股票數據 + 手動輸入期權數據
    elif args.hybrid:
        if not args.strike:
            print("錯誤: 混合模式需要 --strike 參數")
            return 2
        if not args.expiration:
            print("錯誤: 混合模式需要 --expiration 參數")
            return 2
        
        print("\n" + "=" * 70)
        print("混合模式 - API + 手動輸入")
        print("=" * 70)
        print("從 API 獲取: 股價、EPS、PE、無風險利率等")
        print("手動輸入: 期權價格、IV、Greeks 等")
        print("=" * 70)
        
        # 啟動系統（混合模式）
        system = OptionsAnalysisSystem(use_ibkr=args.use_ibkr)
        results = system.run_hybrid_analysis(
            ticker=args.ticker,
            expiration=args.expiration,
            user_overrides=user_overrides,
            confidence=args.confidence
        )
    
    else:
        # 正常模式支援 expiration/strike/premium/type 作為目標合約選擇參數，
        # 僅拒絕無法在正常模式生效的覆蓋參數（H-09）
        normal_mode_allowed = {'expiration', 'strike', 'premium', 'option_type'}
        unsupported_overrides = sorted(k for k in user_overrides if k not in normal_mode_allowed)
        if unsupported_overrides:
            print(
                f"[ERROR] 正常模式不支援 user_overrides ({unsupported_overrides})；"
                "請改用 --hybrid 或 --manual 模式以確保參數生效。"
            )
            return 2
        logging.getLogger("ib_insync.wrapper").setLevel(logging.WARNING)
        # 啟動系統（正常模式直接傳入 use_ibkr，避免 DataFetcher 重複初始化）
        system = OptionsAnalysisSystem(use_ibkr=args.use_ibkr)
        results = system.run_complete_analysis(
            ticker=args.ticker,
            expiration=args.expiration,
            confidence=args.confidence,
            use_ibkr=args.use_ibkr,
            strike=args.strike,
            premium=args.premium,
            option_type=args.type,
            monthly_only=args.monthly_only,
            include_dark_pool=args.dark_pool,
            is_existing_position=is_existing_position,
            position_side=args.position_side,
            position_take_profit_pct=args.position_take_profit_pct,
            position_roll_dte=args.position_roll_dte,
            shares_owned=args.shares_owned,
            share_cost_basis=args.share_cost_basis,
        )
    
    # 輸出結果
    if results and results.get('status') == 'success':
        print("\n" + "=" * 70)
        print("分析成功！")
        print("=" * 70)
        print(f"股票: {results['ticker']}")
        # Fix: 使用 safe print 避免 Windows cp950 UnicodeEncodeError
        def safe_print(text):
            """安全列印，處理 Windows 終端編碼問題"""
            try:
                # 將 Unicode 特殊字符替換為 ASCII 等價物
                safe_text = str(text).replace('\u2212', '-').replace('\u2013', '-').replace('\u2014', '-')
                print(safe_text)
            except UnicodeEncodeError:
                print(text.encode('ascii', 'replace').decode('ascii'))
        
        safe_print(f"\n計算結果:")
        
        for module, data in results['calculations'].items():
            safe_print(f"\n{module}:")
            # 處理列表類型的數據（如 module7_long_call）
            if isinstance(data, list):
                for i, item in enumerate(data):
                    safe_print(f"  場景 {i+1}:")
                    if isinstance(item, dict):
                        for key, value in item.items():
                            safe_print(f"    {key}: {value}")
                    else:
                        safe_print(f"    {item}")
            # 處理字典類型的數據
            elif isinstance(data, dict):
                for key, value in data.items():
                    safe_print(f"  {key}: {value}")
            # 處理其他類型
            else:
                safe_print(f"  {data}")
        
        safe_print(f"\n報告文件:")
        for file_type, file_path in results['report'].items():
            if file_type != 'timestamp':
                safe_print(f"  {file_type}: {file_path}")
        
        safe_print("=" * 70)
        
        # 清理 IBKR 連接
        if 'system' in locals() and hasattr(system, 'fetcher') and hasattr(system.fetcher, 'ibkr_client'):
            if system.fetcher.ibkr_client and system.fetcher.ibkr_client.is_connected():
                try:
                    system.fetcher.ibkr_client.disconnect()
                    logger.info("已斷開 IBKR 連接")
                except Exception as e:
                    logger.warning(f"斷開 IBKR 連接時出錯: {e}")
    else:
        if results and 'message' in results:
            print(f"\n x 分析失敗: {results['message']}")
        else:
            print(f"\n x 分析失敗: 未知錯誤 (Results: {results})")
        
        # 清理 IBKR 連接
        if 'system' in locals() and hasattr(system, 'fetcher') and hasattr(system.fetcher, 'ibkr_client'):
            if system.fetcher.ibkr_client and system.fetcher.ibkr_client.is_connected():
                try:
                    system.fetcher.ibkr_client.disconnect()
                    logger.info("已斷開 IBKR 連接")
                except Exception as e:
                    logger.warning(f"斷開 IBKR 連接時出錯: {e}")
        
        sys.exit(1)


if __name__ == "__main__":
    sys.exit(main() or 0)

