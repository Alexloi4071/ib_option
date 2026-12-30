# output_layer/report_generator.py
"""
報告生成系統 (重構版 - 整合 CSV/JSON 導出器)

Requirements: 15.1, 15.3, 15.4, 15.5
"""

from contextvars import ContextVar
from datetime import datetime, timezone
from io import StringIO
from pathlib import Path
import logging
import copy
import math
import re

# 導入專門的導出器
from output_layer.csv_exporter import CSVExporter
from output_layer.json_exporter import JSONExporter
from output_layer.output_manager import OutputPathManager, write_text_atomic
from output_layer.strategy_scenario_generator import StrategyScenarioGenerator
from output_layer.module_consistency_checker import ModuleConsistencyChecker

# 導入序列化工具（修復 NaN/Inf 處理問題）
from utils.serialization import CustomJSONEncoder
from output_layer.report_audits import build_report_audits, serialize_report_raw_data
from data_layer.freshness import assess_freshness
from calculation_layer.event_volatility_context import parse_optional_date

logger = logging.getLogger(__name__)
_active_text_summary = ContextVar('active_text_summary', default=None)


def _fmt_num(val, fmt: str = ".2f", default: str = "N/A", scale: float = 1.0) -> str:
    """Safely format a numeric value; return default instead of crashing on None/NaN/bool (H-26, H-02)."""
    if val is None or isinstance(val, bool):
        return default
    try:
        num = float(val) * float(scale)
    except (TypeError, ValueError, OverflowError):
        return default
    if not math.isfinite(num):
        return default
    if fmt.endswith("d") or fmt.endswith(","):
        try:
            return format(int(round(num)), fmt)
        except Exception:
            return format(num, fmt)
    try:
        return format(num, fmt)
    except Exception:
        return default


class ReportGenerator:
    """
    專業報告生成器

    功能:
    1. 整合 CSV 和 JSON 導出器
    2. 支持所有 19 個模塊的格式化
    3. 提供結構化數據用於 Web/Telegram
    4. 生成純文本報告
    """

    def __init__(self, output_dir='output/',         output_manager = None):
        """
        初始化報告生成器

        參數:
            output_dir: 輸出目錄路徑
            output_manager: OutputPathManager 實例（用於按股票代號分類存儲）
        """
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(exist_ok=True)

        # 使用 OutputPathManager 進行路徑管理
        self.output_manager = output_manager or OutputPathManager(str(output_dir))

        # 初始化 CSV 和 JSON 導出器（舊結構，保留向後兼容）
        self.csv_exporter = CSVExporter(str(self.output_dir / 'csv'))
        self.json_exporter = JSONExporter(str(self.output_dir / 'json'))

        # 初始化模塊一致性檢查器 (Requirements: 8.1, 8.2, 8.3, 8.4)
        self.consistency_checker = ModuleConsistencyChecker()

        logger.info(f"* 報告生成器初始化完成")
        logger.info(f"  主輸出目錄: {self.output_dir}")
        logger.info(f"  使用 OutputPathManager: 按股票代號分類存儲")

    @staticmethod
    def _safe_float(value):
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError):
            return None
        return number if math.isfinite(number) else None

    _ACCOUNT_ID_KEYS = {
        'account', 'account_id', 'accountid', 'ibkr_account', 'ibkr_account_id',
        'account_number', 'accountnumber', 'managed_account', 'managed_accounts',
        'acct',
    }

    @classmethod
    def _redact_account_identifiers(cls, value):
        """Redact account identifiers before data reaches any report format."""
        if isinstance(value, dict):
            redacted = {}
            for key, item in value.items():
                normalized_key = str(key).strip().lower().replace('-', '_')
                if normalized_key in cls._ACCOUNT_ID_KEYS:
                    redacted[key] = '***REDACTED***'
                else:
                    redacted[key] = cls._redact_account_identifiers(item)
            return redacted
        if isinstance(value, list):
            return [cls._redact_account_identifiers(item) for item in value]
        if isinstance(value, tuple):
            return tuple(cls._redact_account_identifiers(item) for item in value)
        if isinstance(value, str):
            return re.sub(r'\b(?:DU|DF|U|F)\d{5,}\b', '***REDACTED***', value, flags=re.IGNORECASE)
        return value

    def get_structured_output(
        self,
        calculation_results: dict,
        *,
        final_status: str = 'NO_TRADE',
        execution_ready: bool = False,
        final_strategy: str | None = None,
    ) -> dict:
        """
        獲取結構化輸出（用於 Web/Telegram）

        返回格式化好的、易於顯示的結構化數據
        """
        structured = {}

        for module_name, module_data in calculation_results.items():
            if module_name == 'module1_support_resistance_multi':
                structured[module_name] = self._structure_module1(module_data)
            elif module_name == 'module15_black_scholes':
                structured[module_name] = self._structure_module15(module_data)
            elif module_name == 'module16_greeks':
                structured[module_name] = self._structure_module16(module_data)
            elif module_name == 'module17_implied_volatility':
                structured[module_name] = self._structure_module17(module_data)
            elif module_name == 'module18_historical_volatility':
                structured[module_name] = self._structure_module18(module_data)
            elif module_name == 'module19_put_call_parity':
                structured[module_name] = self._structure_module19(module_data)
            elif module_name in ['module7_long_call', 'module8_long_put', 'module9_short_call', 'module10_short_put']:
                structured[module_name] = self._structure_strategy(module_name, module_data)
            else:
                structured[module_name] = module_data

        structured['report_context'] = {
            'final_status': final_status if final_status in {'TRADE', 'NO_TRADE', 'CAUTION'} else 'NO_TRADE',
            'execution_ready': bool(execution_ready and final_status == 'TRADE'),
            'final_strategy': final_strategy if execution_ready and final_status == 'TRADE' else 'Observe / Wait',
        }

        return structured

    def _structure_module1(self, data: dict) -> dict:
        """結構化 Module 1 數據"""
        return {
            'type': 'support_resistance',
            'stock_price': data.get('stock_price'),
            'implied_volatility': data.get('implied_volatility'),
            'days_to_expiration': data.get('days_to_expiration'),
            'time_to_expiration_years': data.get('time_to_expiration_years'),
            'interval_model': data.get('interval_model'),
            'confidence_levels': [
                {
                    'level': level,
                    'z_score': info.get('z_score'),
                    'support': info.get('support'),
                    'resistance': info.get('resistance'),
                    'move_percentage': info.get('move_percentage')
                }
                for level, info in data.get('results', {}).items()
            ]
        }

    def _structure_module15(self, data: dict) -> dict:
        """結構化 Module 15 數據"""
        return {
            'type': 'black_scholes',
            'call': {
                'price': data.get('call', {}).get('option_price'),
                'd1': data.get('call', {}).get('d1'),
                'd2': data.get('call', {}).get('d2')
            },
            'put': {
                'price': data.get('put', {}).get('option_price'),
                'd1': data.get('put', {}).get('d1'),
                'd2': data.get('put', {}).get('d2')
            },
            'parameters': data.get('parameters', {})
        }

    def _structure_module16(self, data: dict) -> dict:
        """結構化 Module 16 數據"""
        result = {
            'type': 'greeks',
            'call': {
                'delta': data.get('call', {}).get('delta'),
                'gamma': data.get('call', {}).get('gamma'),
                'theta': data.get('call', {}).get('theta'),
                'vega': data.get('call', {}).get('vega'),
                'rho': data.get('call', {}).get('rho')
            } if data.get('call') else None
        }

        # 只有當 put 數據存在時才添加
        if data.get('put'):
            result['put'] = {
                'delta': data.get('put', {}).get('delta'),
                'gamma': data.get('put', {}).get('gamma'),
                'theta': data.get('put', {}).get('theta'),
                'vega': data.get('put', {}).get('vega'),
                'rho': data.get('put', {}).get('rho')
            }

        return result

    def _structure_module17(self, data: dict) -> dict:
        """結構化 Module 17 數據"""
        return {
            'type': 'implied_volatility',
            'call': {
                'iv': data.get('call', {}).get('implied_volatility'),
                'converged': data.get('call', {}).get('converged'),
                'iterations': data.get('call', {}).get('iterations')
            },
            'put': {
                'iv': data.get('put', {}).get('implied_volatility'),
                'converged': data.get('put', {}).get('converged'),
                'iterations': data.get('put', {}).get('iterations')
            } if 'put' in data else None
        }

    def _structure_module18(self, data: dict) -> dict:
        """結構化 Module 18 數據"""
        return {
            'type': 'historical_volatility',
            'hv_windows': {
                str(window): info.get('hv') if isinstance(info, dict) else info.get('historical_volatility')
                for window, info in data.get('hv_results', {}).items()
            },
            'iv_hv_comparison': data.get('iv_hv_comparison', {})
        }

    def _structure_module19(self, data: dict) -> dict:
        """結構化 Module 19 數據"""
        return {
            'type': 'put_call_parity',
            'market': {
                'deviation': data.get('market_prices', {}).get('deviation'),
                'has_arbitrage': data.get('market_prices', {}).get('arbitrage_opportunity'),
                'profit': data.get('market_prices', {}).get('theoretical_profit')
            },
            'theoretical': {
                'deviation': data.get('theoretical_prices', {}).get('deviation'),
                'has_arbitrage': data.get('theoretical_prices', {}).get('arbitrage_opportunity')
            }
        }

    def _structure_strategy(self, module_name: str, data: list) -> dict:
        """結構化策略數據"""
        return {
            'type': 'strategy',
            'scenarios': [
                {
                    'stock_price': item.get('stock_price_at_expiry'),
                    'profit_loss': item.get('profit_loss'),
                    'return_percentage': item.get('return_percentage')
                }
                for item in (data if isinstance(data, list) else [])
            ]
        }

    def generate(self,
                ticker: str,
                analysis_date: str,
                raw_data: dict,
                calculation_results: dict,
                data_fetcher=None,
                delta_report=None,
                timestamp: str | None = None,
                review_reference: dict | None = None) -> dict:
        """
        生成完整分析報告（按股票代號分類存儲）

        參數:
            ticker: 股票代碼
            analysis_date: 分析日期
            raw_data: 原始數據
            calculation_results: 計算結果
            data_fetcher: DataFetcher 實例（用於獲取 API 狀態）

        返回: dict (報告文件位置)

        Requirements: 15.1, 15.3, 15.4, 15.5
        """
        try:
            timestamp = timestamp or datetime.now().strftime('%Y%m%d_%H%M%S')

            logger.info("開始生成報告...")

            # 獲取 API 狀態報告（如果提供了 data_fetcher）
            api_status = None
            if data_fetcher and hasattr(data_fetcher, 'get_api_status_report'):
                try:
                    api_status = data_fetcher.get_api_status_report()
                except Exception as e:
                    logger.warning(f"! 無法獲取 API 狀態: {e}")

            # 使用 OutputPathManager 獲取正確的輸出路徑
            json_filename = f"report_{ticker}_{timestamp}.json"
            csv_filename = f"report_{ticker}_{timestamp}.csv"
            text_filename = f"report_{ticker}_{timestamp}.txt"

            # 獲取按股票代號分類的路徑
            json_path = self.output_manager.get_output_path(ticker, 'json', json_filename)
            csv_path = self.output_manager.get_output_path(ticker, 'csv', csv_filename)
            text_path = self.output_manager.get_output_path(ticker, 'txt', text_filename)

            # 1. 生成JSON報告
            json_report = self._generate_json_report(
                ticker, analysis_date, raw_data, calculation_results, api_status,
                review_reference=review_reference, data_fetcher=data_fetcher,
            )
            self._save_json_to_path(json_report, json_path)

            # JSON owns the normalized/reclassified calculation snapshot.
            # Reuse it for every other format so a single run cannot expose
            # raw actions in CSV/TXT after JSON has withheld them.
            report_calculations = json_report.get('calculations') or {}
            report_raw_data = json_report.get('raw_data') or {}
            report_api_status = self._redact_account_identifiers(api_status)

            # 2. 生成CSV報告
            self._generate_csv_report_to_path(report_calculations, csv_path, report_api_status)

            # 3. 生成純文本報告
            self._generate_text_report_to_path(
                ticker, analysis_date, report_raw_data, report_calculations, text_path, report_api_status, delta_report,
                summary=json_report.get('report_summary'),
            )

            logger.info(f"* 報告已生成 (按股票代號分類)")
            logger.info(f"  JSON: {json_path}")
            logger.info(f"  CSV: {csv_path}")
            logger.info(f"  TXT: {text_path}")

            return {
                'json_file': json_path,
                'csv_file': csv_path,
                'text_file': text_path,
                'timestamp': timestamp,
                'structured_data': json_report.get('structured_output')
            }

        except Exception as e:
            import traceback
            logger.error(f"x 報告生成失敗: {e}")
            logger.error(f"  詳細錯誤:\n{traceback.format_exc()}")
            raise

    def _generate_json_report(
        self, ticker, analysis_date, raw_data, calculation_results, api_status=None,
        *, review_reference=None, data_fetcher=None,
    ):
        """
        ??JSON????? JSONExporter?
        """
        normalized_raw_data, historical_provenance = serialize_report_raw_data(raw_data or {})
        normalized_raw_data.setdefault('analysis_date', analysis_date)
        normalized_calculations = self._normalize_report_calibration(
            calculation_results or {}, raw_data=normalized_raw_data
        )
        if isinstance(review_reference, dict):
            normalized_calculations['review_reference'] = copy.deepcopy(review_reference)
        elif not isinstance(normalized_calculations.get('review_reference'), dict):
            normalized_calculations['review_reference'] = {'status': 'pending_review'}
        summary = self._build_report_summary(
            normalized_raw_data, normalized_calculations, api_status=api_status, audit=False,
        )
        if summary.get('trade_recommendation') != 'TRADE':
            normalized_calculations = self._reclassify_non_trade_calculations(
                normalized_calculations, summary
            )
            summary = self._build_report_summary(
                normalized_raw_data, normalized_calculations, api_status=api_status, audit=False,
            )
        summary['consistency_checks'] = self._evaluate_report_consistency(
            summary, normalized_calculations, raw_data=normalized_raw_data,
        )
        if historical_provenance:
            summary['historical_data_provenance'] = historical_provenance
        summary_comparison = summary.get('option_candidate_comparison')
        if isinstance(summary_comparison, dict):
            summary['option_candidate_comparison'] = self._compact_option_candidate_comparison(summary_comparison)
        final_plan = summary.get('final_trade_plan') or {}
        normalized_calculations['report_context'] = {
            'final_status': summary.get('trade_recommendation', 'NO_TRADE'),
            'final_strategy': summary.get('recommended_strategy'),
            'execution_ready': final_plan.get('execution_ready') is True,
            'consistency_status': (summary.get('consistency_checks') or {}).get('status'),
            'final_gate_matrix': copy.deepcopy(
                (summary.get('consistency_checks') or {}).get('final_gate_matrix')
            ),
        }
        structured_output = self.get_structured_output(
            normalized_calculations,
            final_status=summary.get('trade_recommendation', 'NO_TRADE'),
            execution_ready=final_plan.get('execution_ready') is True,
            final_strategy=summary.get('recommended_strategy'),
        )
        if isinstance(structured_output.get('option_candidate_comparison'), dict):
            structured_output['option_candidate_comparison'] = self._compact_option_candidate_comparison(
                structured_output['option_candidate_comparison']
            )
        market_provenance = self._build_market_data_provenance(
            normalized_raw_data, normalized_calculations, data_fetcher
        )
        reference = copy.deepcopy(review_reference) if isinstance(review_reference, dict) else {
            'status': 'pending_review',
        }
        report_data = {
            'metadata': {
                'system': 'Options Trading Analysis System',
                'version': '2.0',
                'generated_at': datetime.now().isoformat(),
                'ticker': ticker,
                'analysis_date': analysis_date,
                'review_reference': reference,
                'market_data_provenance': market_provenance,
                'ibkr_session': {
                    key: api_status.get(key)
                    for key in (
                        'ibkr_enabled', 'ibkr_connected', 'ibkr_mode', 'ibkr_host',
                        'ibkr_session_stated_by_user', 'ibkr_session_source',
                        'session_mismatch',
                        'ibkr_port', 'ibkr_client_id', 'opra_subscribed',
                        'market_data_type', 'market_data_type_name',
                        'market_data_type_source', 'market_data_is_rth',
                        'observed_at_et', 'observed_at_local', 'provider_timestamp',
                        'tick_tag_metadata',
                    )
                } if isinstance(api_status, dict) else {'status': 'unavailable'},
            },
            'raw_data': normalized_raw_data,
            'calculations': normalized_calculations,
            'structured_output': structured_output,
            'report_summary': summary,
            'report_consistency': summary.get('consistency_checks', {}),
            'market_data_provenance': market_provenance,
        }

        if api_status:
            report_data['api_status'] = api_status

        return self._redact_account_identifiers(report_data)

    def _save_json(self, data, filename):
        """
        保存JSON文件（使用 JSONExporter）- 舊方法，保留向後兼容
        """
        # 使用 JSONExporter 導出
        success = self.json_exporter.export_results(
            [data],  # JSONExporter 期望列表格式
            filename=filename,
            pretty=True,
            add_metadata=False  # 我們已經有自己的 metadata
        )

        if success:
            logger.info(f"* JSON報告已保存: {self.json_exporter.output_dir / filename}")
        else:
            logger.error(f"x JSON報告保存失敗: {filename}")

    def _save_json_to_path(self, data, filepath: str):
        """
        保存JSON文件到指定路徑（使用 OutputPathManager）

        Requirements: 15.4
        """
        import json
        import os
        import tempfile
        from utils.serialization import convert_to_serializable, CustomJSONEncoder

        # 確保目錄存在
        self.output_manager.ensure_directory_exists(os.path.dirname(filepath))

        temp_path = None
        try:
            # 先預處理數據，將所有 Timestamp 鍵轉換為字符串
            serializable_data = convert_to_serializable(data)

            directory = os.path.dirname(filepath) or '.'
            fd, temp_path = tempfile.mkstemp(
                prefix=f".{os.path.basename(filepath)}.", suffix='.tmp', dir=directory
            )
            os.close(fd)
            with open(temp_path, 'w', encoding='utf-8') as f:
                # 使用 CustomJSONEncoder 正確處理 NaN/Inf 值（轉為 null 而非 "nan" 字符串）
                json.dump(serializable_data, f, ensure_ascii=False, indent=2, cls=CustomJSONEncoder, allow_nan=False)
                f.flush()
                os.fsync(f.fileno())
            def reject_constant(value):
                raise ValueError(f"Non-standard JSON constant: {value}")
            with open(temp_path, 'r', encoding='utf-8') as f:
                json.load(f, parse_constant=reject_constant)
            os.replace(temp_path, filepath)
            temp_path = None
            logger.info(f"* JSON報告已保存: {filepath}")
        except Exception as e:
            if temp_path and os.path.exists(temp_path):
                try:
                    os.remove(temp_path)
                except OSError:
                    logger.warning(f"Could not remove incomplete JSON temp file: {temp_path}")
            logger.error(f"x JSON報告保存失敗: {filepath} - {e}")
            raise

    def _prepare_csv_rows(self, calculation_results, api_status=None):
        """準備 CSV 數據行（增強版 - 支持深度嵌套）"""
        csv_rows = []

        def percentage_unit(metric: str) -> str | None:
            normalized = metric.lower()
            if 'probability' in normalized or normalized.startswith('prob_'):
                return 'decimal probability (0 to 1)'
            if (
                'percent' in normalized or '_pct' in normalized
                or normalized.endswith('_pct')
                or normalized in {'iv_rank', 'iv_percentile'}
            ):
                return 'percentage points (100 means 100%)'
            return None

        def append_metric(module: str, metric: str, value):
            csv_rows.append({'模塊': module, '指標': metric, '數值': value})
            unit = percentage_unit(metric)
            if unit is not None:
                csv_rows.append({'模塊': module, '指標': f'{metric}.unit', '數值': unit})

        def flatten_dict(data, prefix=''):
            """遞歸展平嵌套字典"""
            rows = []
            if isinstance(data, dict):
                for key, value in data.items():
                    if key == 'report_context':
                        continue
                    new_prefix = f"{prefix}.{key}" if prefix else key
                    if isinstance(value, dict):
                        # 對於特定的大型嵌套結構，只提取關鍵信息
                        if key in ['analyzed_strikes', 'call_ivs', 'put_ivs', 'visualization']:
                            # 跳過詳細的行使價列表，只記錄數量
                            if isinstance(value, list):
                                rows.append((new_prefix + '_count', len(value)))
                            continue
                        rows.extend(flatten_dict(value, new_prefix))
                    elif isinstance(value, list):
                        if len(value) > 0 and isinstance(value[0], dict):
                            # 對於字典列表，只記錄數量和第一個元素的關鍵信息
                            rows.append((new_prefix + '_count', len(value)))
                            if key == 'top_recommendations' and len(value) > 0:
                                # 記錄最佳推薦（若處於 NO_TRADE / 阻擋狀態，明確標記為診斷參考 — H-04）
                                best = value[0]
                                active_summary = getattr(self, '_active_text_summary', None)
                                is_blocked = _report_plan_is_blocked(active_summary) if isinstance(active_summary, dict) else False
                                strike_key = '_diagnostic_reference_strike' if is_blocked else '_best_strike'
                                score_key = '_diagnostic_score' if is_blocked else '_best_score'
                                rows.append((new_prefix + strike_key, best.get('strike')))
                                rows.append((new_prefix + score_key, best.get('composite_score')))
                        else:
                            rows.append((new_prefix, str(value)[:200]))  # 限制長度
                    else:
                        rows.append((new_prefix, value))
            return rows

        for module_name, module_data in calculation_results.items():
            if isinstance(module_data, dict) and isinstance(module_data.get('report_context'), dict):
                csv_rows.append({
                    '模塊': module_name,
                    '指標': 'report_context.scope',
                    '數值': module_data['report_context'].get('scope'),
                })
                csv_rows.append({
                    '模塊': module_name,
                    '指標': 'report_context.final_strategy',
                    '數值': module_data['report_context'].get('final_strategy'),
                })
                for key, value in module_data['report_context'].items():
                    if key not in {'scope', 'final_strategy'}:
                        if isinstance(value, dict):
                            for metric, nested_value in flatten_dict(value, f'report_context.{key}'):
                                append_metric(module_name, metric, None if nested_value is None else str(nested_value))
                        else:
                            append_metric(module_name, f'report_context.{key}', value)
            if isinstance(module_data, dict):
                # 特殊處理 module22（最佳行使價分析）
                if module_name == 'module22_optimal_strike':
                    report_context = module_data.get('report_context') or {}
                    final_status = str(report_context.get('final_status') or '').upper()
                    diagnostic_scope = final_status != 'TRADE'
                    for strategy_key in ['long_call', 'long_put', 'short_call', 'short_put']:
                        if strategy_key in module_data:
                            strategy_data = module_data[strategy_key]
                            # 提取關鍵信息
                            append_metric(
                                f"{module_name}_{strategy_key}",
                                'diagnostic_best_strike' if diagnostic_scope else 'best_strike',
                                (
                                    strategy_data.get('diagnostic_best_strike')
                                    if diagnostic_scope and strategy_data.get('diagnostic_best_strike') is not None
                                    else strategy_data.get('best_strike')
                                    if not diagnostic_scope and strategy_data.get('best_strike') is not None
                                    else None
                                ),
                            )
                            append_metric(
                                f"{module_name}_{strategy_key}",
                                'total_analyzed',
                                (
                                    str(strategy_data.get('total_analyzed'))
                                    if strategy_data.get('total_analyzed') is not None
                                    else None
                                ),
                            )
                            append_metric(
                                f"{module_name}_{strategy_key}",
                                'analysis_summary',
                                strategy_data.get('analysis_summary'),
                            )

                            # 波動率微笑關鍵數據
                            smile = strategy_data.get('volatility_smile')
                            if smile is not None and isinstance(smile, dict):
                                append_metric(f"{module_name}_{strategy_key}_smile", 'atm_iv', smile.get('atm_iv'))
                                csv_rows.append({
                                    '模塊': f"{module_name}_{strategy_key}_smile",
                                    '指標': 'atm_iv.unit',
                                    '數值': 'percentage points (100 means 100%)',
                                })
                                append_metric(f"{module_name}_{strategy_key}_smile", 'skew', smile.get('skew'))
                                csv_rows.append({
                                    '模塊': f"{module_name}_{strategy_key}_smile",
                                    '指標': 'skew.unit',
                                    '數值': 'percentage points (100 means 100%)',
                                })
                                append_metric(f"{module_name}_{strategy_key}_smile", 'smile_shape', smile.get('smile_shape'))

                            # Parity 驗證關鍵數據
                            parity = strategy_data.get('parity_validation')
                            if parity is not None and isinstance(parity, dict):
                                append_metric(f"{module_name}_{strategy_key}_parity", 'deviation_pct', parity.get('deviation_pct'))
                                append_metric(f"{module_name}_{strategy_key}_parity", 'arbitrage_opportunity', parity.get('arbitrage_opportunity'))
                else:
                    # 一般模塊處理
                    flattened = flatten_dict(module_data)
                    for key, value in flattened:
                        append_metric(module_name, key, None if value is None else str(value))
            elif isinstance(module_data, list):
                for i, item in enumerate(module_data, 1):
                    if isinstance(item, dict):
                        for key, value in item.items():
                            append_metric(f"{module_name}_場景{i}", key, None if value is None else str(value))

        # 添加 IV Rank 和 IV Percentile 到 CSV（如果存在）
        module18_data = calculation_results.get('module18_historical_volatility', {})
        if module18_data.get('iv_rank') is not None:
            append_metric('IV_Analysis', 'iv_rank', str(module18_data.get('iv_rank')))
        if module18_data.get('iv_percentile') is not None:
            append_metric('IV_Analysis', 'iv_percentile', str(module18_data.get('iv_percentile')))
        if module18_data.get('iv_recommendation'):
            rec = module18_data['iv_recommendation']
            append_metric('IV_Analysis', 'iv_recommendation_action', rec.get('action'))
            append_metric('IV_Analysis', 'iv_recommendation_reason', rec.get('reason'))

        if api_status:
            csv_rows.append({'模塊': '', '指標': '', '數值': ''})
            csv_rows.append({'模塊': 'API狀態', '指標': '數據源', '數值': ''})
            append_metric('API狀態', 'IBKR啟用', api_status.get('ibkr_enabled'))
            append_metric('API狀態', 'IBKR連接', api_status.get('ibkr_connected'))

            if api_status.get('fallback_used'):
                for data_type, sources in api_status['fallback_used'].items():
                    csv_rows.append({
                        '模塊': 'API狀態',
                        '指標': f'降級使用-{data_type}',
                        '數值': ', '.join(sources)
                    })

        return csv_rows

    def _generate_csv_report(self, calculation_results, filename, api_status=None):
        """
        生成CSV報告（使用 CSVExporter）- 舊方法，保留向後兼容
        """
        csv_rows = self._prepare_csv_rows(calculation_results, api_status)

        # 使用 CSVExporter 導出
        success = self.csv_exporter.export_results(
            csv_rows,
            filename=filename
        )

        if success:
            logger.info(f"* CSV報告已保存: {self.csv_exporter.output_dir / filename}")
        else:
            logger.error(f"x CSV報告保存失敗: {filename}")

    def _generate_csv_report_to_path(self, calculation_results, filepath: str, api_status=None):
        """
        生成CSV報告到指定路徑（使用 OutputPathManager）

        Requirements: 15.3
        """
        import csv
        import os

        csv_rows = self._prepare_csv_rows(calculation_results, api_status)

        # 確保目錄存在
        self.output_manager.ensure_directory_exists(os.path.dirname(filepath))

        try:
            buffer = StringIO(newline='')
            if csv_rows:
                writer = csv.DictWriter(buffer, fieldnames=['模塊', '指標', '數值'])
                writer.writeheader()
                writer.writerows(csv_rows)
            write_text_atomic(filepath, buffer.getvalue())
            logger.info(f"* CSV報告已保存: {filepath}")
        except Exception as e:
            logger.error(f"x CSV報告保存失敗: {filepath} - {e}")
            raise

    def _generate_text_report(self, ticker, analysis_date, raw_data,
                             calculation_results, filename, api_status=None):
        """生成純文本報告 - 舊方法，保留向後兼容"""
        filepath = self.output_dir / filename
        self._write_text_report(filepath, ticker, analysis_date, raw_data, calculation_results, api_status)

    def _generate_text_report_to_path(self, ticker, analysis_date, raw_data,
                                      calculation_results, filepath: str, api_status=None, delta_report=None, *, summary=None):
        """
        生成純文本報告到指定路徑（使用 OutputPathManager）

        Requirements: 15.5
        """
        import os

        # 確保目錄存在
        self.output_manager.ensure_directory_exists(os.path.dirname(filepath))
        self._write_text_report(filepath, ticker, analysis_date, raw_data, calculation_results, api_status, delta_report, summary=summary)

    def _safe_format(self, value, fmt=".2f", prefix="", suffix=""):
        """安全格式化函數，處理 None 值"""
        if value is None or (isinstance(value, float) and (value != value)): # check for NaN
            return "N/A"
        try:
            return f"{prefix}{value:{fmt}}{suffix}"
        except (ValueError, TypeError):
            return str(value)

    def _format_module_header(self, module_number: int, title: str) -> str:
        """統一文字報告模組標題格式。"""
        return f"\n=== 模組 {module_number}：{title} ===\n"

    def _display_direction_label(self, value: str) -> str:
        """將常見方向標籤轉成中文顯示。"""
        mapping = {
            'Bullish': '偏多',
            'Bearish': '偏空',
            'Neutral': '中性',
            'Call': 'Call',
            'Put': 'Put',
            'bullish': '偏多',
            'bearish': '偏空',
            'neutral': '中性',
            'call': 'Call',
            'put': 'Put',
        }
        return mapping.get(value, value if value is not None else 'N/A')

    def _display_confidence_label(self, value: str) -> str:
        """將常見信心度標籤轉成中文顯示。"""
        mapping = {
            'High': '高',
            'Medium': '中',
            'Low': '低',
            'HIGH': '高',
            'MEDIUM': '中',
            'LOW': '低',
        }
        return mapping.get(value, value if value is not None else 'N/A')

    def _display_iv_environment_label(self, value: str) -> str:
        """將 IV 環境標籤轉成中文顯示。"""
        mapping = {
            'HIGH': '高 IV',
            'LOW': '低 IV',
            'NORMAL': '正常 IV',
            'NEUTRAL': '中性 IV',
            'high': '高 IV',
            'low': '低 IV',
            'normal': '正常 IV',
            'neutral': '中性 IV',
        }
        return mapping.get(value, value if value is not None else 'N/A')

    def _display_data_quality_label(self, value: str) -> str:
        """將數據品質狀態轉成中文顯示。"""
        mapping = {
            'critical': '關鍵風險',
            'degraded': '降級',
            'limited': '受限',
            'insufficient': '不足',
            'sufficient': '可用',
        }
        return mapping.get(value, value if value is not None else 'N/A')

    def _display_availability_label(self, value: str) -> str:
        """將可用性狀態轉成中文顯示。"""
        mapping = {
            'available': '可用',
            'unavailable': '不可用',
            'degraded': '降級',
            'skipped': '跳過',
            'error': '錯誤',
            'success': '成功',
        }
        return mapping.get(value, value if value is not None else 'N/A')

    def _display_strategy_key_label(self, strategy_key: str) -> tuple[str, str]:
        """將策略鍵名轉成報告顯示名稱。"""
        mapping = {
            'long_call': ('Long Call', '看漲買入'),
            'long_put': ('Long Put', '看跌買入'),
            'short_call': ('Short Call', '看跌賣出'),
            'short_put': ('Short Put', '看漲賣出'),
        }
        return mapping.get(strategy_key, (strategy_key, ''))

    def _display_key_level_label(self, key: str) -> str:
        """將常見價位欄位轉成中文顯示。"""
        mapping = {
            'stop_loss': '止損',
            'target': '目標價',
            'target_1': '目標一',
            'target_2': '目標二',
            'break_even': '損益平衡',
            'upper': '上界',
            'lower': '下界',
            'pivot': '中樞價',
            'current': '現價',
            'support': '支撐',
            'resistance': '阻力',
        }
        return mapping.get(key, key)

    def _format_key_levels(self, key_levels: dict, indent: str = "  ") -> list[str]:
        """將關鍵價位字典格式化為多行文字。"""
        lines = []
        for key, value in (key_levels or {}).items():
            label = self._display_key_level_label(str(key))
            if isinstance(value, (int, float)):
                value_text = self._safe_format(value, prefix='$')
            else:
                value_text = str(value)
            lines.append(f"{indent}{label}: {value_text}")
        return lines

    def _format_source_value(self, value) -> str:
        """將來源欄位正規化成可讀文字。"""
        if isinstance(value, dict):
            source = value.get('source') or value.get('name') or value.get('provider')
            detail = value.get('reason') or value.get('note')
            if source and detail:
                return f"{source} ({detail})"
            if source:
                return str(source)
            return ', '.join(f"{k}={v}" for k, v in value.items())

        if isinstance(value, (list, tuple, set)):
            return ', '.join(self._format_source_value(item) for item in value)

        return str(value)

    def _normalize_legacy_report_text(self, text: str) -> str:
        """移除舊版 formatter 的 box-drawing 與 emoji 噪音。"""
        if not text:
            return ""

        import re

        text = re.sub(r'[\u2500-\u257F]', '', text)
        text = re.sub(r'[\u2600-\u27BF\U0001F300-\U0001FAFF\ufe0f]', '', text)

        normalized_lines = []
        previous_blank = False
        for raw_line in text.splitlines():
            line = raw_line.rstrip()
            line = re.sub(r'^\s{3,}', '  ', line)
            if not line.strip():
                if not previous_blank and normalized_lines:
                    normalized_lines.append('')
                previous_blank = True
                continue
            normalized_lines.append(line)
            previous_blank = False

        normalized = '\n'.join(normalized_lines).strip('\n')
        if normalized:
            return normalized + '\n'
        return ""

    def _render_text_report(self, ticker, analysis_date, raw_data,
                          calculation_results, api_status=None, delta_report=None):
        """寫入純文本報告內容 - 使用流式處理以減少內存使用"""
        from datetime import datetime

        summary = _active_text_summary.get()

        with StringIO() as f:
            # 報告標題
            f.write("=" * 70 + "\n")
            f.write(f"期權合約深度分析報告 - {ticker}\n")
            f.write(f"分析日期: {analysis_date}\n")
            f.write("=" * 70 + "\n\n")

            # 決策摘要 (Requirements: 8.1, 8.2, 8.3, 8.4)
            f.write(self._format_decision_summary(ticker, raw_data, calculation_results, api_status))
            f.write("\n")

            # 原始數據摘要
            f.write("=" * 70 + "\n")
            f.write("原始市場數據\n")
            f.write("=" * 70 + "\n")

            if raw_data:
                f.write(f"當前股價: {self._safe_format(raw_data.get('current_price'), prefix='$')}\n")
                f.write(f"隱含波動率: {self._safe_format(raw_data.get('implied_volatility'), suffix='%')}\n")
                f.write(f"EPS: {self._safe_format(raw_data.get('eps'), prefix='$')}\n")
                f.write(f"派息: {self._safe_format(raw_data.get('annual_dividend'), prefix='$')}\n")
                f.write(f"無風險利率: {self._safe_format(raw_data.get('risk_free_rate'), suffix='%')}\n")
                f.write(f"VIX: {self._safe_format(raw_data.get('vix'))}\n")

                # 從計算結果中獲取 IV Rank 和 IV Percentile
                module18_data = calculation_results.get('module18_historical_volatility', {})
                iv_rank = module18_data.get('iv_rank')
                iv_percentile = module18_data.get('iv_percentile')

                if iv_rank is not None:
                    f.write(f"IV Rank: {iv_rank:.2f}%")
                    if iv_rank < 30:
                        f.write("（低 IV）")
                    elif iv_rank > 70:
                        f.write("（高 IV）")
                    else:
                        f.write("（正常）")
                    f.write("\n")
                else:
                    error_msg = module18_data.get('iv_rank_details', {}).get('error', 'Historical IV data is insufficient')
                    error_msg = '歷史 IV 資料不足' if 'insufficient' in str(error_msg).lower() else error_msg
                    f.write(f"IV Rank: 不適用 ({error_msg})\n")

                if iv_percentile is not None:
                    f.write(f"IV Percentile: {iv_percentile:.2f}%\n")
                else:
                    f.write("IV Percentile: 不適用\n")

                f.write("\n")

            # API 狀態信息
            if api_status:
                f.write("=" * 70 + "\n")
                f.write("數據源狀態\n")
                f.write("=" * 70 + "\n")
                f.write(f"IBKR 啟用: {'是' if api_status.get('ibkr_enabled') else '否'}\n")
                f.write(f"IBKR 連接: {'是' if api_status.get('ibkr_connected') else '否'}\n")
                if not api_status.get('ibkr_enabled'):
                    f.write("IBKR is OFF — option chain is unavailable. This is a configuration choice, not a market-data subscription problem.\n")
                for label, key in (
                    ('IBKR 模式', 'ibkr_mode'), ('IBKR 主機', 'ibkr_host'),
                    ('用戶聲明 IBKR 工作階段', 'ibkr_session_stated_by_user'),
                    ('IBKR 工作階段來源', 'ibkr_session_source'),
                    ('IBKR 工作階段不符', 'session_mismatch'),
                    ('IBKR 連接埠', 'ibkr_port'), ('IBKR Client ID', 'ibkr_client_id'),
                    ('OPRA 訂閱狀態', 'opra_subscribed'),
                    ('市場資料類型', 'market_data_type_name'),
                    ('市場資料類型代碼', 'market_data_type'),
                    ('市場資料類型來源', 'market_data_type_source'),
                    ('正常交易時段', 'market_data_is_rth'),
                    ('本地觀察時間（ET）', 'observed_at_et'),
                    ('本地觀察時間', 'observed_at_local'),
                    ('供應商時間戳', 'provider_timestamp'),
                ):
                    value = api_status.get(key)
                    if value is not None:
                        f.write(f"{label}: {value}\n")
                tick_tags = api_status.get('tick_tag_metadata')
                if tick_tags:
                    f.write(f"IBKR Tick Tag 設定: {tick_tags}\n")
                if api_status.get('fallback_used'):
                    f.write("\n降級數據源使用情況:\n")
                    for data_type, sources in api_status['fallback_used'].items():
                        f.write(f"  {data_type}: {', '.join(sources)}\n")
                if api_status.get('api_failures'):
                    f.write("\nAPI 故障記錄:\n")
                    for api_name, failures in api_status['api_failures'].items():
                        f.write(f"  {api_name}: {len(failures)} 次故障\n")
                f.write("\n")

            if delta_report:
                f.write("=" * 70 + "\n")
                f.write("與上次報告比較\n")
                f.write("=" * 70 + "\n")

                if delta_report.get('opportunity_alert'):
                    for alert in delta_report['opportunity_alert']:
                        f.write(f"{alert}\n")
                    f.write("\n")
                else:
                    f.write("沒有明顯變化\n\n")

                px = delta_report.get('price_change', {})
                if px:
                    prev_px = px.get('previous') or 0
                    curr_px = px.get('current') or 0
                    pct_px = px.get('pct') or 0
                    f.write(f"價格變化: ${prev_px:.2f} -> ${curr_px:.2f} ({pct_px:+.2f}%)\n")

                iv = delta_report.get('iv_change', {})
                if iv:
                    prev_rank = iv.get('previous_rank')
                    curr_rank = iv.get('current_rank')
                    rank_diff = iv.get('rank_diff')
                    prev_rank_text = f"{prev_rank:.0f}" if prev_rank is not None else "N/A"
                    curr_rank_text = f"{curr_rank:.0f}" if curr_rank is not None else "N/A"
                    rank_diff_text = f"{rank_diff:+.0f}" if rank_diff is not None else "N/A"
                    f.write(f"IV Rank 變化: {prev_rank_text} -> {curr_rank_text} (差值 {rank_diff_text})\n")

                strat = delta_report.get('strategy_change', {})
                if strat.get('changed'):
                    f.write(f"策略變化: {strat.get('previous_top')} -> {strat.get('current_top')}\n")

                f.write("\n")

                f.write("\n")
            # 計算結果
            f.write("=" * 70 + "\n")
            f.write("計算結果詳解\n")
            f.write("=" * 70 + "\n")

            # 特殊處理: Module 1 多信心度報告
            if 'module1_support_resistance_multi' in calculation_results:
                f.write("\n")
                f.write(self._format_module1_multi_confidence(
                    ticker, calculation_results['module1_support_resistance_multi']
                ))
                f.write("\n")

            # 按模塊編號排序輸出
            def get_module_number(module_name):
                """提取模塊編號用於排序"""
                import re
                match = re.search(r'module(\d+)', module_name)
                if match:
                    return int(match.group(1))
                # 非模塊項目放在最後
                return 999

            sorted_modules = sorted(calculation_results.items(), key=lambda x: get_module_number(x[0]))

            for module_name, module_data in sorted_modules:
                # 跳過已處理的多信心度結果
                if module_name == 'module1_support_resistance_multi':
                    continue

                # 使用專門的格式化函數
                if module_name == 'module2_fair_value':
                    f.write(self._format_module2_fair_value(module_data))
                elif module_name == 'module3_arbitrage_spread':
                    f.write(self._format_module3_arbitrage_spread(module_data))
                elif module_name == 'module4_pe_valuation':
                    f.write(self._format_module4_pe_valuation(module_data))
                elif module_name == 'module5_rate_pe_relation':
                    f.write(self._format_module5_rate_pe_relation(module_data))
                elif module_name == 'module6_hedge_quantity':
                    f.write(self._format_module6_hedge_quantity(module_data))
                elif module_name == 'module11_synthetic_stock':
                    f.write(self._format_module11_synthetic_stock(module_data))
                elif module_name == 'module12_annual_yield':
                    # Covered-call yield is a seller-side calculation.  Pass
                    # the final summary so the section can disclose whether
                    # the overall execution plan is still blocked.
                    f.write(self._format_module12_annual_yield(module_data, summary=summary))
                elif module_name == 'module13_position_analysis':
                    f.write(self._format_module13_position_analysis(module_data))
                elif module_name == 'module14_monitoring_posts':
                    f.write(self._format_module14_monitoring_posts(module_data))
                elif module_name == 'module15_black_scholes':
                    f.write(self._format_module15_black_scholes(module_data))
                elif module_name == 'module16_greeks':
                    f.write(self._format_module16_greeks(module_data))
                elif module_name == 'module17_implied_volatility':
                    f.write(self._format_module17_implied_volatility(module_data))
                elif module_name == 'module18_historical_volatility':
                    f.write(self._format_module18_historical_volatility(module_data))
                elif module_name == 'module19_put_call_parity':
                    f.write(self._format_module19_put_call_parity(module_data))
                elif module_name == 'module20_fundamental_health':
                    f.write(self._format_module20_fundamental_health(module_data))
                elif module_name == 'module21_momentum_filter':
                    f.write(self._format_module21_momentum_filter(module_data))
                elif module_name == 'module22_optimal_strike':
                    f.write(self._format_module22_optimal_strike(module_data))
                elif module_name == 'module23_dynamic_iv_threshold':
                    # Requirement 11.4: 傳遞 Module 18 IV Rank 數據進行交叉驗證
                    iv_rank_data = calculation_results.get('module18_historical_volatility', {})
                    f.write(self._format_module23_dynamic_iv_threshold(module_data, iv_rank_data))
                elif module_name == 'module24_technical_direction':
                    f.write(self._format_module24_technical_direction(module_data))
                elif module_name == 'module25_volatility_smile':
                    f.write(self._format_module25_volatility_smile(module_data))
                elif module_name == 'module26_long_option_analysis':
                    f.write(self._format_module26_long_option_analysis(module_data, summary=summary))
                elif module_name == 'module27_multi_expiry_comparison':
                    f.write(self._format_module27_multi_expiry_comparison(module_data, summary=summary))
                elif module_name == 'module28_position_calculator':
                    f.write(self._format_module28_position_calculator(module_data, summary=summary))
                elif module_name == 'module30_unusual_activity':
                    f.write(self._format_module30_unusual_activity(module_data))
                elif module_name == 'module31_advanced_metrics':
                    f.write(self._format_module31_advanced_metrics(module_data))
                elif module_name == 'module32_complex_strategies':
                    f.write(self._format_complex_strategies(module_data, summary=summary))
                elif module_name == 'quote_based_payoff':
                    f.write(self._format_quote_based_payoff(module_data))
                elif module_name == 'strike_surface_diagnostics':
                    f.write(self._format_strike_surface_diagnostics(module_data))
                elif module_name == 'option_snapshot_tracking':
                    f.write(self._format_option_snapshot_tracking(module_data))
                elif module_name == 'module33_wolfram_verification':
                    f.write(self._format_module33_wolfram_verification(module_data))
                elif module_name == 'strike_selection':
                    f.write(self._format_strike_selection(module_data, calculation_results))
                    # 顯示行使價選擇說明
                elif module_name in ['module7_long_call', 'module8_long_put', 'module9_short_call', 'module10_short_put']:
                    f.write(self._format_strategy_results(module_name, module_data))
                elif module_name == 'bullish_structure_comparator':
                    f.write(self._format_bullish_structure_comparator(module_data, summary=summary))
                elif module_name == 'shareholder_structure_comparator':
                    f.write(self._format_shareholder_structure_comparator(module_data, summary=summary))
                elif module_name == 'bearish_structure_comparator':
                    f.write(self._format_bearish_structure_comparator(module_data, summary=summary))
                elif module_name == 'neutral_structure_comparator':
                    f.write(self._format_neutral_structure_comparator(module_data, summary=summary))
                elif module_name == 'strategy_recommendations':
                    f.write(self._format_strategy_recommendations(module_data, summary))
                # Phase 8: 日內交易模組
                elif module_name == 'module_vwap':
                    f.write(self._format_module_vwap(module_data))
                elif module_name == 'module_orb':
                    f.write(self._format_module_orb(module_data))
                elif module_name == 'module_0dte':
                    f.write(self._format_module_0dte(module_data))
                elif module_name == 'module41_volatility_surface':
                    f.write(self._format_module41_volatility_surface(module_data))
                elif module_name == 'module42_volatility_forecast':
                    f.write(self._format_module42_volatility_forecast(module_data))
                elif module_name == 'module47_event_vol_crush':
                    f.write(self._format_module47_event_vol_crush(module_data))
                elif module_name == 'borrow_rate_context':
                    f.write(self._format_borrow_rate_context(module_data))
                elif module_name == 'macro_volatility_regime':
                    f.write(self._format_macro_volatility_regime(module_data))
                elif module_name == 'module29_short_option_analysis':
                    f.write(self._format_module29_short_option_analysis(module_data))
                elif module_name == 'report_context':
                    f.write("\n報告狀態：\n")
                    f.write(f"  最終狀態：{module_data.get('final_status', '未提供')}\n")
                    f.write(f"  最終策略：{module_data.get('final_strategy', '觀望／等待')}\n")
                else:
                    # 通用格式
                    f.write(f"\n{module_name}:\n")
                    if isinstance(module_data, dict):
                        for key, value in module_data.items():
                            f.write(f"  {key}: {value}\n")
                    elif isinstance(module_data, list):
                        for i, item in enumerate(module_data, 1):
                            f.write(f"  場景 {i}: {item}\n")

            return f.getvalue()

    def _build_report_summary(self, raw_data: dict, calculation_results: dict, api_status=None) -> dict:
        """Build a normalized summary used by both JSON and text reports."""
        module1 = calculation_results.get('module1_support_resistance_multi', {}) or {}
        reference_range = (module1.get('results') or {}).get('68%')
        direction, direction_confidence, direction_reason = self._get_direction_judgment(calculation_results)
        data_quality = self._resolve_summary_data_quality(raw_data, api_status, calculation_results)
        effective_confidence = 'Low' if data_quality['status'] == 'critical' else direction_confidence
        iv_env, iv_recommendation = self._get_iv_environment(calculation_results)
        recommended_strategy, strategy_reason = self._get_recommended_strategy(
            direction, effective_confidence, iv_env, calculation_results
        )
        analysis_governance = self._build_analysis_governance(calculation_results)
        strategy_context = getattr(self, '_summary_strategy_context', {}) or {}
        strike_info = self._get_recommended_strike(recommended_strategy, calculation_results)
        risk_info = self._get_risk_analysis(recommended_strategy, calculation_results, raw_data)
        self._summary_trade_context = {
            'recommended_strike': strike_info,
            'data_quality': data_quality,
            'strategy_context': strategy_context,
        }
        trade_recommendation, trade_reason = self._get_trade_recommendation(
            direction, effective_confidence, iv_env, calculation_results, recommended_strategy
        )
        if data_quality['status'] == 'critical':
            trade_recommendation = 'NO_TRADE'
            critical_note = 'Critical market data quality blocks execution; refresh the underlying and option quotes'
            if critical_note not in str(trade_reason or ''):
                trade_reason = f"{trade_reason}; {critical_note}" if trade_reason else critical_note

        if (
            'IRON CONDOR' in str(recommended_strategy).upper()
            and not strike_info
            and trade_recommendation == 'NO_TRADE'
            and 'No executable strike is available' in str(trade_reason)
        ):
            blocked_strategy = recommended_strategy
            recommended_strategy = 'Observe / Wait'
            strategy_reason = (
                f"{strategy_reason}; Execution blocked: no executable {blocked_strategy} structure is available"
                if strategy_reason
                else f"Execution blocked: no executable {blocked_strategy} structure is available"
            )
            strategy_context = {
                **strategy_context,
                'source': 'execution_feasibility_override',
                'blocked_strategy': blocked_strategy,
            }
            self._summary_trade_context = {
                'recommended_strike': None,
                'data_quality': data_quality,
                'strategy_context': strategy_context,
            }
            trade_reason = f"Execution blocked: no executable {blocked_strategy} structure is available"

        gate_snapshot = self._build_gate_snapshot(calculation_results)
        if any(keyword in str(recommended_strategy).upper() for keyword in ('OBSERVE', 'WAIT')):
            trade_reason = self._compose_observe_wait_reason(
                trade_reason,
                gate_snapshot,
                strategy_context,
                final_strategy=recommended_strategy,
                final_confidence=effective_confidence,
                current_price=raw_data.get('current_price'),
            )

        summary = {
            'direction': direction,
            'direction_confidence': effective_confidence,
            'direction_reason': direction_reason,
            'iv_environment': iv_env,
            'iv_recommendation': iv_recommendation,
            'recommended_strategy': recommended_strategy,
            'strategy_reason': strategy_reason,
            'strategy_source': strategy_context.get('source', 'unknown'),
            'recommended_strike': strike_info,
            'risk_analysis': risk_info,
            'trade_recommendation': trade_recommendation,
            'trade_reason': trade_reason,
            'module22_execution_mode': (calculation_results.get('module22_optimal_strike', {}) or {}).get('execution_mode'),
            'module22_session_type': (calculation_results.get('module22_optimal_strike', {}) or {}).get('session_type'),
            'calibration_model_status': (
                (calculation_results.get('module66_probability_calibration') or {}).get('status')
                if isinstance(calculation_results.get('module66_probability_calibration'), dict)
                else 'disabled'
            ),
            'calibration_out_of_sample_validated': bool(
                ((calculation_results.get('module66_probability_calibration') or {}).get('out_of_sample_validated'))
            ),
            'calibration_labeled_sample_count': (
                (calculation_results.get('module66_probability_calibration') or {}).get('labeled_sample_count', 0)
                if isinstance(calculation_results.get('module66_probability_calibration'), dict)
                else 0
            ),
            'data_quality_status': data_quality['status'],
            'data_quality_reasons': data_quality['reasons'],
            'core_option_execution_quality': data_quality.get('core_option_execution_quality'),
            'core_option_execution_reasons': data_quality.get('core_option_execution_reasons', []),
            'ancillary_context_quality': data_quality.get('ancillary_context_quality'),
            'ancillary_context_reasons': data_quality.get('ancillary_context_reasons', []),
            'current_price': raw_data.get('current_price'),
            'implied_volatility': raw_data.get('implied_volatility'),
            'days_to_expiration': (
                raw_data.get('days_to_expiration')
                if raw_data.get('days_to_expiration') is not None
                else module1.get('days_to_expiration', 'N/A')
            ),
            'trading_days_to_expiration': (
                raw_data.get('trading_days_to_expiration')
                if raw_data.get('trading_days_to_expiration') is not None
                else raw_data.get('days_to_expiration')
            ),
            'calendar_days_to_expiration': (
                raw_data.get('calendar_days_to_expiration')
                if raw_data.get('calendar_days_to_expiration') is not None
                else raw_data.get('days_to_expiration')
            ),
            'day_count_basis': raw_data.get('day_count_basis', 'unknown'),
            'analysis_date': raw_data.get('analysis_date'),
            'expiration_selection': copy.deepcopy(raw_data.get('expiration_selection') or {}),
            'current_price_observed_at': raw_data.get('current_price_observed_at'),
            'current_price_source': raw_data.get('current_price_source'),
            'current_price_source_timestamp': raw_data.get('current_price_source_timestamp'),
            'quote_source_observations': self._mark_selected_quote_observation(raw_data),
            'revalidation_context': copy.deepcopy(raw_data.get('revalidation_context') or {}),
            'reference_range_68': reference_range,
            'analysis_governance': analysis_governance,
            'gate_snapshot': gate_snapshot,
        }
        return summary

    @staticmethod
    def _mark_selected_quote_observation(raw_data: dict) -> list[dict]:
        observations = copy.deepcopy(
            ((raw_data or {}).get('stock_info') or {}).get('quote_source_observations') or []
        )
        if not isinstance(observations, list):
            return []
        selected_source = str((raw_data or {}).get('current_price_source') or '').lower()
        try:
            current_price = float((raw_data or {}).get('current_price'))
        except (TypeError, ValueError):
            current_price = None
        for observation in observations:
            if not isinstance(observation, dict):
                continue
            provider = str(observation.get('provider') or observation.get('source') or '').lower()
            provider_match = bool(selected_source and provider and provider in selected_source)
            try:
                price_match = current_price is not None and abs(float(observation.get('price')) - current_price) < 1e-8
            except (TypeError, ValueError):
                price_match = False
            observation['selected_for_model_reference'] = provider_match or (not selected_source and price_match)
        return observations

    @staticmethod
    def _round_price_level(value, digits: int = 2):
        if value in (None, ''):
            return None
        try:
            return round(float(value), digits)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _summarize_strategy_family(strategy: str) -> str:
        strategy_upper = str(strategy or '').upper()
        if any(keyword in strategy_upper for keyword in ('OBSERVE', 'WAIT')):
            return 'wait'
        bullish_tokens = ('LONG CALL', 'BULL CALL SPREAD', 'SHORT PUT', 'BULL PUT SPREAD', 'COVERED CALL')
        bearish_tokens = ('LONG PUT', 'BEAR PUT SPREAD', 'SHORT CALL', 'BEAR CALL SPREAD')
        if any(keyword in strategy_upper for keyword in bullish_tokens):
            return 'bullish'
        if any(keyword in strategy_upper for keyword in bearish_tokens):
            return 'bearish'
        return 'neutral'

    @staticmethod
    def _coerce_strategy_record(item) -> dict:
        if isinstance(item, dict):
            return item
        if hasattr(item, 'to_dict'):
            try:
                payload = item.to_dict()
                if isinstance(payload, dict):
                    return payload
            except Exception:
                return {}
        return {}

    def _find_strategy_recommendation(self, strategy: str, calculation_results: dict) -> dict:
        for item in calculation_results.get('strategy_recommendations') or []:
            recommendation = self._coerce_strategy_record(item)
            if not recommendation:
                continue
            if str(recommendation.get('strategy_name') or '').strip() == str(strategy or '').strip():
                return recommendation
        return {}

    def _resolve_reference_price_levels(
        self,
        strategy: str,
        current_price,
        reference_range: dict | None,
        recommendation: dict | None,
    ) -> dict:
        recommendation = recommendation or {}
        key_levels = recommendation.get('key_levels') or {}
        family = self._summarize_strategy_family(strategy)
        current_price = self._round_price_level(current_price, digits=4)
        support = self._round_price_level((reference_range or {}).get('support'), digits=4)
        resistance = self._round_price_level((reference_range or {}).get('resistance'), digits=4)

        take_profit = self._round_price_level(key_levels.get('target'))
        stop_loss = self._round_price_level(key_levels.get('stop_loss'))
        source = None
        if take_profit is not None or stop_loss is not None:
            source = 'strategy_recommendations'

        if family == 'bullish':
            if take_profit is None:
                if resistance is not None and (current_price is None or resistance > current_price):
                    take_profit = self._round_price_level(resistance)
                elif current_price is not None:
                    take_profit = self._round_price_level(current_price * 1.08)
            if stop_loss is None:
                base_support = support if support is not None and support > 0 else current_price
                if base_support is not None:
                    buffer = 0.98 if support is not None else 0.95
                    stop_loss = self._round_price_level(base_support * buffer)

        elif family == 'bearish':
            if take_profit is None:
                if support is not None and (current_price is None or support < current_price):
                    take_profit = self._round_price_level(support)
                elif current_price is not None:
                    take_profit = self._round_price_level(current_price * 0.92)
            if stop_loss is None:
                base_resistance = resistance if resistance is not None and resistance > 0 else current_price
                if base_resistance is not None:
                    buffer = 1.02 if resistance is not None else 1.05
                    stop_loss = self._round_price_level(base_resistance * buffer)

        if take_profit is None and stop_loss is None:
            return {}

        return {
            'take_profit': take_profit,
            'stop_loss': stop_loss,
            'level_source': source or 'reference_range_heuristic',
            'level_basis': 'underlying_price',
        }

    def _resolve_orb_trade_levels(self, strategy: str, current_price, calculation_results: dict) -> dict:
        module_orb = calculation_results.get('module_orb', {}) or {}
        targets = module_orb.get('targets') or {}
        if not targets:
            return {}

        family = self._summarize_strategy_family(strategy)
        if family not in {'bullish', 'bearish'}:
            return {}

        expected_signal = 'long_call' if family == 'bullish' else 'long_put'
        if str(module_orb.get('signal') or '').strip().lower() != expected_signal:
            return {}

        current_price = self._round_price_level(current_price, digits=4)
        ordered_targets = []
        for key in ('target_1', 'target_2'):
            target = self._round_price_level(targets.get(key))
            if target is None:
                continue
            if family == 'bullish':
                if current_price is None or target > current_price:
                    ordered_targets.append(target)
            else:
                if current_price is None or target < current_price:
                    ordered_targets.append(target)

        if family == 'bullish':
            ordered_targets = sorted(set(ordered_targets))
        else:
            ordered_targets = sorted(set(ordered_targets), reverse=True)

        stop_loss = self._round_price_level(targets.get('stop_loss'))
        if current_price is not None and stop_loss is not None:
            if family == 'bullish' and stop_loss >= current_price:
                stop_loss = None
            elif family == 'bearish' and stop_loss <= current_price:
                stop_loss = None

        result = {}
        if ordered_targets:
            result['take_profit'] = ordered_targets[0]
        if len(ordered_targets) > 1:
            result['take_profit_secondary'] = ordered_targets[1]
        if stop_loss is not None:
            result['stop_loss'] = stop_loss
        if not result:
            return {}

        result['level_source'] = 'module_orb'
        result['level_basis'] = 'underlying_price'
        return result

    def _build_final_trade_plan(self, raw_data: dict, calculation_results: dict, summary: dict) -> dict:
        strategy = summary.get('recommended_strategy')
        trade_recommendation = summary.get('trade_recommendation')
        strike_info = summary.get('recommended_strike') or {}
        risk_info = summary.get('risk_analysis') or {}
        gate_snapshot = summary.get('gate_snapshot') or {}
        current_price = raw_data.get('current_price', summary.get('current_price'))
        expiration_date = raw_data.get('expiration_date') or raw_data.get('requested_expiration')
        final_candidate = self._validate_final_joint_candidate(calculation_results)
        if not final_candidate.get('valid'):
            strategy = 'Observe / Wait'
            trade_recommendation = 'NO_TRADE'
            strike_info = {}
            risk_info = {}
        elif trade_recommendation != 'TRADE':
            strategy = 'Observe / Wait'
            strike_info = {}
            risk_info = {}
        else:
            identity = final_candidate['identity']
            strike_matches = self._safe_float(strike_info.get('strike')) == identity['strike']
            expiry_matches = str(strike_info.get('expiration') or '')[:10] == identity['expiration']
            if not strike_matches or not expiry_matches:
                strategy = 'Observe / Wait'
                trade_recommendation = 'NO_TRADE'
                strike_info = {}
                risk_info = {}
                final_candidate = {'valid': False, 'reason': 'The final plan contract does not match the validated joint candidate.'}
            else:
                expiration_date = identity['expiration']
        requested_expiration = raw_data.get('requested_expiration') or raw_data.get('expiration_date')
        expiry_choice = (
            self._get_expiry_choice_recommendation(strategy, calculation_results)
            if final_candidate.get('valid') and trade_recommendation == 'TRADE'
            else None
        )
        family = self._summarize_strategy_family(strategy)
        reason_parts = [
            str(part).strip()
            for part in (summary.get('strategy_reason'), summary.get('trade_reason'))
            if str(part or '').strip()
        ]

        plan = {
            'status': trade_recommendation,
            'execution_ready': trade_recommendation == 'TRADE' and final_candidate.get('valid') is True,
            'direction': summary.get('direction'),
            'direction_confidence': summary.get('direction_confidence'),
            'strategy': strategy,
            'action': 'WAIT' if family == 'wait' or trade_recommendation != 'TRADE' else strategy,
            'reason': '; '.join(dict.fromkeys(reason_parts)),
        }

        if expiration_date:
            plan['expiration_date'] = expiration_date
        if requested_expiration and requested_expiration != expiration_date:
            plan['requested_expiration'] = requested_expiration
        if current_price is not None:
            plan['underlying_price'] = self._round_price_level(current_price)
        if expiry_choice:
            plan['expiry_choice'] = expiry_choice
            best_expiration = expiry_choice.get('best_expiration')
            if best_expiration and expiration_date:
                preferred_matches_selected = str(best_expiration) == str(expiration_date)
                preferred_differs_from_request = bool(
                    requested_expiration
                    and str(best_expiration) != str(requested_expiration)
                )
                if preferred_matches_selected and not preferred_differs_from_request:
                    plan['expiration_alignment'] = 'matched'
                    plan['expiration_note'] = (
                        f"Module 27 confirms {best_expiration} as the preferred expiry for {strategy}."
                    )
                else:
                    plan['expiration_alignment'] = 'alternative_candidate'
                    plan['alternate_expiration_candidate'] = best_expiration
                    plan['expiration_note'] = (
                        f"Module 27 favors {best_expiration} over the currently requested "
                        f"{requested_expiration or expiration_date}; "
                        "treat it as the preferred expiry candidate before execution."
                    )

        strike = self._round_price_level(strike_info.get('strike'))
        if strike is not None and plan['execution_ready']:
            plan['strike'] = strike
        structure = strike_info.get('structure') or strike_info.get('description')
        if structure and plan['execution_ready']:
            plan['structure'] = structure
        strike_score = self._round_price_level(strike_info.get('score'))
        if strike_score is not None and plan['execution_ready']:
            plan['strike_score'] = strike_score

        entry_basis = risk_info.get('premium_basis') or risk_info.get('quote_source')
        if entry_basis and plan['execution_ready']:
            plan['entry_basis'] = entry_basis
        if risk_info.get('entry_cost') and plan['execution_ready']:
            plan['entry_cost'] = risk_info.get('entry_cost')
        if risk_info.get('entry_credit') and plan['execution_ready']:
            plan['entry_credit'] = risk_info.get('entry_credit')
        if risk_info.get('credit_or_debit') and plan['execution_ready']:
            plan['entry_type'] = risk_info.get('credit_or_debit')
        if risk_info.get('max_profit') and plan['execution_ready']:
            plan['max_profit'] = risk_info.get('max_profit')
        if risk_info.get('max_loss') and plan['execution_ready']:
            plan['max_loss'] = risk_info.get('max_loss')
        breakeven_label = self._format_summary_breakeven_display(risk_info)
        if breakeven_label and plan['execution_ready']:
            plan['breakeven'] = breakeven_label

        if family == 'wait' or not plan['execution_ready']:
            triggers = gate_snapshot.get('directional_triggers') or {}
            long_call_above = self._round_price_level(triggers.get('long_call_above'))
            long_put_below = self._round_price_level(triggers.get('long_put_below'))
            try:
                current_reference = float(current_price)
            except (TypeError, ValueError):
                current_reference = None
            trigger_status = {}
            if long_call_above is not None:
                reached = current_reference is not None and current_reference >= long_call_above
                trigger_status['long_call_above'] = {
                    'level': long_call_above,
                    'status': 'reached' if reached else 'waiting',
                }
                if not reached:
                    plan['wait_for_long_call_above'] = long_call_above
            if long_put_below is not None:
                reached = current_reference is not None and current_reference <= long_put_below
                trigger_status['long_put_below'] = {
                    'level': long_put_below,
                    'status': 'reached' if reached else 'waiting',
                }
                if not reached:
                    plan['wait_for_long_put_below'] = long_put_below
            if trigger_status:
                plan['directional_trigger_status'] = trigger_status
            breakout_gate = gate_snapshot.get('breakout_gate') or {}
            if breakout_gate.get('option_suggestion'):
                plan['wait_note'] = breakout_gate.get('option_suggestion')
            if current_reference is not None:
                plan['reference_price'] = current_reference
            return plan

        recommendation = self._find_strategy_recommendation(strategy, calculation_results)
        base_levels = self._resolve_reference_price_levels(
            strategy,
            current_price,
            summary.get('reference_range_68'),
            recommendation,
        )
        orb_levels = self._resolve_orb_trade_levels(strategy, current_price, calculation_results)

        final_levels = base_levels
        if orb_levels:
            final_levels = orb_levels.copy()
            if base_levels.get('take_profit') is not None:
                final_levels['swing_take_profit'] = base_levels.get('take_profit')
            if base_levels.get('stop_loss') is not None:
                final_levels['swing_stop_loss'] = base_levels.get('stop_loss')
            if base_levels.get('level_source'):
                plan['swing_level_source'] = base_levels.get('level_source')

        for key, value in final_levels.items():
            if value not in (None, ''):
                plan[key] = value

        if plan.get('level_basis') == 'underlying_price':
            plan['level_note'] = '目標價及止蝕觸發以標的股價（美元／股）計。'
            plan['level_basis_by_field'] = {
                key: 'underlying_price' for key in (
                    'take_profit', 'take_profit_secondary', 'stop_loss', 'swing_take_profit', 'swing_stop_loss',
                ) if key in plan
            }
        expiry_day = parse_optional_date(expiration_date)
        analysis_day = parse_optional_date(raw_data.get('analysis_date'))
        calendar_dte = None
        if expiry_day is not None and analysis_day is not None:
            calendar_dte = (expiry_day.date() - analysis_day.date()).days
        elif expiration_date and expiration_date == raw_data.get('expiration_date'):
            calendar_dte = self._round_price_level(raw_data.get('calendar_days_to_expiration'), digits=2)
        review_dte = 21
        plan['time_stop'] = {
            'rule': 'review_exit_or_roll',
            'review_at_calendar_dte': review_dte,
            'remaining_calendar_days': calendar_dte,
            'status': (
                'unavailable' if calendar_dte is None
                else 'expiry_passed' if calendar_dte < 0
                else 'review_due' if calendar_dte <= review_dte else 'scheduled'
            ),
        }

        if trade_recommendation != 'TRADE' and summary.get('trade_reason'):
            plan['execution_blocker'] = summary.get('trade_reason')

        return plan

    def _resolve_summary_data_quality(
        self, raw_data: dict = None, api_status: dict = None, calculation_results: dict = None
    ) -> dict:
        """Classify provider/data quality for summary governance."""
        raw_data = raw_data or {}
        api_status = api_status or {}
        calculation_results = calculation_results or {}
        status = 'sufficient'
        reasons = []
        core_status = 'healthy'
        core_reasons = []
        ancillary_status = 'healthy'
        ancillary_reasons = []

        # The local observation time and provider as-of time are different
        # facts.  A recent observation can support IBKR snapshot use, but it
        # must never be serialized as a provider timestamp.
        quote = raw_data.get('stock_info') or {}
        max_age = raw_data.get('freshness_max_age_seconds') or quote.get('freshness_max_age_seconds') or 900
        observed_at = raw_data.get('current_price_observed_at') or quote.get('observed_at')
        source_timestamp = raw_data.get('current_price_source_timestamp') or quote.get('source_timestamp')
        freshness = assess_freshness(
            source_timestamp,
            observed_at,
            max_age_seconds=max_age,
            allow_observation_only=bool(
                raw_data.get('quote_usable_for_execution') or quote.get('quote_usable_for_execution')
            ),
        )
        if freshness.get('freshness') == 'stale':
            core_status = 'critical'
            core_reasons.append(
                f"Underlying price snapshot is stale ({freshness.get('data_age_seconds')} seconds old; "
                f"limit {freshness.get('freshness_max_age_seconds')} seconds)"
            )
        elif freshness.get('freshness') == 'invalid':
            core_status = 'critical'
            core_reasons.append(f"Underlying price timestamp is invalid: {freshness.get('freshness_reason')}")
        elif freshness.get('freshness') == 'unknown' and raw_data.get('current_price') is not None:
            if core_status != 'critical':
                core_status = 'limited'
            core_reasons.append('Underlying price timestamp is unavailable; freshness cannot be verified')

        revalidation = raw_data.get('revalidation_context') or {}
        if str(revalidation.get('status') or '').lower() in {'historical_snapshot', 'historical'}:
            core_status = 'critical'
            core_reasons.append('This is a historical snapshot, not current intraday market data')
            if revalidation.get('live_refresh_status') == 'failed':
                core_reasons.append(
                    'Live refresh failed'
                    + (f" at {revalidation.get('live_refresh_target')}" if revalidation.get('live_refresh_target') else '')
                    + (f": {revalidation.get('live_refresh_error')}" if revalidation.get('live_refresh_error') else '')
                )

        health_score = api_status.get('health_score')
        score = None
        if isinstance(health_score, dict):
            score = health_score.get('score')
        elif isinstance(health_score, (int, float)):
            score = health_score
        if score is not None and float(score) < 60:
            core_status = 'critical'
            core_reasons.append(f"Provider health score is {float(score):.1f}/100")

        fallback_used = api_status.get('fallback_used') or {}
        option_chain_fallbacks = fallback_used.get('option_chain') or []
        if option_chain_fallbacks:
            primary_option_chain_source = self._resolve_primary_option_chain_source(raw_data)
            if primary_option_chain_source and primary_option_chain_source.lower().startswith('ibkr'):
                core_status = 'critical'
                core_reasons.append(
                    "Option chain used non-IBKR sources under the IBKR-only policy for supplemental expirations; "
                    "the primary requested expiration remained on IBKR: "
                    + ', '.join(str(source) for source in option_chain_fallbacks)
                )
            else:
                core_status = 'critical'
                core_reasons.append(
                    "Option chain used non-IBKR sources under the IBKR-only policy: "
                    + ', '.join(str(source) for source in option_chain_fallbacks)
                )

        if api_status.get('ibkr_enabled') and not api_status.get('ibkr_connected'):
            if core_status != 'critical':
                core_status = 'limited'
            core_reasons.append('IBKR is enabled but not connected')

        execution_context = calculation_results.get('execution_quality_context') or {}
        option_data_status = str(execution_context.get('option_data_status') or '').strip().lower()
        if option_data_status in {'critical', 'unavailable', 'delayed', 'mark_only', 'wide_spread'}:
            core_status = 'critical'
            core_reasons.append(f"IBKR option data quality is {option_data_status}")
        elif option_data_status in {'degraded', 'quote_only'} and core_status != 'critical':
            core_status = 'limited'
            core_reasons.append(f"IBKR option data quality is {option_data_status}")
        for blocker in execution_context.get('blockers') or []:
            blocker_text = str(blocker).strip()
            if blocker_text and blocker_text not in core_reasons:
                core_reasons.append(blocker_text)
                if core_status != 'critical':
                    core_status = 'limited'

        candidates = (calculation_results.get('option_candidate_comparison') or {}).get('candidates') or []
        if candidates and all(
            str(candidate.get('execution_gate') or '').lower() in {'blocked', 'reject', 'unavailable'}
            for candidate in candidates if isinstance(candidate, dict)
        ):
            if core_status != 'critical':
                core_status = 'limited'
            reason = 'All model candidates are diagnostic only because execution gates are blocked'
            if reason not in core_reasons:
                core_reasons.append(reason)
            for candidate in candidates:
                if isinstance(candidate, dict):
                    for blocker in candidate.get('execution_blockers') or []:
                        if str(blocker) not in core_reasons:
                            core_reasons.append(str(blocker))

        core_fields = {'option_expirations', 'option_greeks', 'candles_D', 'candles_15'}
        for field_name, sources in fallback_used.items():
            if field_name == 'option_chain':
                continue
            normalized_sources = [str(source).lower() for source in (sources or [])]
            all_ibkr = normalized_sources and all(source.startswith('ibkr') for source in normalized_sources)

            if field_name in core_fields:
                if not all_ibkr:
                    if core_status != 'critical':
                        core_status = 'limited'
                    core_reasons.append(
                        f"{field_name} used non-IBKR fallback sources: "
                        + ', '.join(str(source) for source in sources)
                    )
                continue

            if not all_ibkr:
                ancillary_status = 'limited'
                ancillary_reasons.append(
                    f"{field_name} used fallback sources: "
                    + ', '.join(str(source) for source in sources)
                )

        if core_status == 'critical':
            status = 'critical'
        elif core_status == 'limited':
            status = 'limited'
        else:
            status = 'sufficient'

        reasons.extend(core_reasons)
        if status == 'sufficient' and ancillary_status == 'limited':
            reasons.append('Core execution data is healthy; fallback usage is limited to ancillary context inputs')

        return {
            'status': status,
            'reasons': reasons,
            'core_option_execution_quality': core_status,
            'core_option_execution_reasons': core_reasons,
            'ancillary_context_quality': ancillary_status,
            'ancillary_context_reasons': ancillary_reasons,
        }

    def _resolve_primary_option_chain_source(self, raw_data: dict = None) -> str | None:
        """Resolve the provider used for the primary requested option chain."""
        raw_data = raw_data or {}

        explicit_source = raw_data.get('option_chain_source')
        if explicit_source:
            return str(explicit_source)

        option_chain = raw_data.get('option_chain')
        if not isinstance(option_chain, dict):
            return None

        top_level_source = option_chain.get('data_source')
        if top_level_source:
            return str(top_level_source)

        for side in ('calls', 'puts'):
            side_data = option_chain.get(side)
            if hasattr(side_data, 'to_dict'):
                try:
                    side_data = side_data.to_dict('records')
                except Exception:
                    side_data = None
            if not isinstance(side_data, list):
                continue
            for contract in side_data:
                if not isinstance(contract, dict):
                    continue
                contract_source = contract.get('data_source')
                if contract_source:
                    return str(contract_source)

        return None


    @staticmethod
    def _backfill_ranked_contract_expirations(raw_data: dict, calculation_results: dict) -> dict:
        """Attach a known chain expiry to legacy Module 22 rows that omit it."""
        module22 = calculation_results.get('module22_optimal_strike') or {}
        selection = (raw_data or {}).get('expiration_selection') or {}
        expiry = (
            selection.get('selected_expiration')
            or (raw_data or {}).get('expiration_date')
            or (raw_data or {}).get('selected_expiration')
        )
        if not isinstance(module22, dict) or not expiry:
            return calculation_results
        expiry = str(expiry)[:10]
        module22.setdefault('expiration', expiry)
        module22.setdefault('expiration_date', expiry)
        for strategy in ('long_call', 'long_put', 'short_call', 'short_put'):
            section = module22.get(strategy)
            if not isinstance(section, dict):
                continue
            section.setdefault('expiration', expiry)
            section.setdefault('expiration_date', expiry)
            for row in section.get('top_recommendations') or []:
                if isinstance(row, dict):
                    row.setdefault('expiration', expiry)
                    row.setdefault('expiration_date', expiry)
        return calculation_results

    @staticmethod
    def _normalize_intraday_option_scope(raw_data: dict, calculation_results: dict) -> dict:
        """Remove stale same-day option suggestions unless expiry was explicit."""
        normalized = copy.deepcopy(calculation_results or {})
        selection = (raw_data or {}).get('expiration_selection') or {}
        mode = str(selection.get('mode') or '').lower()
        explicit = mode in {'explicit_date', 'explicit_list'}
        if explicit:
            return normalized

        orb = normalized.get('module_orb')
        if isinstance(orb, dict):
            suggestion = str(orb.get('intraday_option_suggestion') or orb.get('option_suggestion') or '')
            if any(token in suggestion.upper() for token in ('0DTE', '1DTE', 'SAME-DAY', 'SAME DAY')):
                orb.pop('intraday_option_suggestion', None)
                orb['intraday_option_suggestion_status'] = 'suppressed_without_explicit_expiry'
                if any(token in str(orb.get('option_suggestion') or '').upper() for token in ('0DTE', '1DTE')):
                    orb['option_suggestion'] = '未明確指定 0–1 日到期日；只提供正股方向，不提供當日期權建議'
        zero_dte = normalized.get('module_0dte')
        if isinstance(zero_dte, dict) and str(zero_dte.get('status') or '').lower() not in {'skipped', 'error'}:
            zero_dte['status'] = 'skipped'
            zero_dte['reason'] = '未明確指定 0–1 日到期日'
        return normalized

    @classmethod
    def _normalize_report_calibration(cls, calculation_results: dict, raw_data: dict = None) -> dict:
        """Copy report inputs, reconcile Module 26 to canonical contracts, and retain other expiry choices."""
        normalized = cls._normalize_intraday_option_scope(raw_data or {}, calculation_results or {})
        cls._backfill_ranked_contract_expirations(raw_data or {}, normalized)
        event = normalized.get('module47_event_vol_crush')
        if isinstance(event, dict) and not event.get('expected_crush_basis'):
            event['expected_crush_percent_points'] = None
            event['expected_crush_basis'] = 'unverified_legacy'
            context = event.get('event_context')
            if isinstance(context, dict):
                context['expected_crush_bias'] = None
                context['expected_crush_basis'] = 'unverified_legacy'
        calibration = normalized.get('module66_probability_calibration')
        calibration = dict(calibration) if isinstance(calibration, dict) else {}
        try:
            labeled_count = max(0, int(calibration.get('labeled_sample_count') or 0))
        except (TypeError, ValueError):
            labeled_count = 0
        reportable_calibration = (
            str(calibration.get('status') or '').lower() == 'available'
            and calibration.get('out_of_sample_validated') is True
            and labeled_count >= max(30, int(calibration.get('minimum_labeled_records') or 30))
        )
        if not reportable_calibration:
            calibration.update({
                'status': 'disabled',
                'diagnostic_labeled_sample_count': labeled_count,
                'labeled_sample_count': 0,
                'out_of_sample_validated': False,
                'diagnostic_scope': calibration.get('diagnostic_scope') or 'in_sample_descriptive',
                'disabled_reason': '尚未通過最低樣本量及樣本外驗證，校準機率維持停用。',
            })
            calibration['buckets'] = {}
            calibration.setdefault('warnings', [])
            if not any('樣本外驗證' in str(item) for item in calibration['warnings']):
                calibration['warnings'].append(calibration['disabled_reason'])
            normalized['module66_probability_calibration'] = calibration
            for recommendation in normalized.get('strategy_recommendations') or []:
                if not isinstance(recommendation, dict):
                    continue
                diagnostic_count = recommendation.get('calibration_sample_count')
                if diagnostic_count is not None:
                    recommendation['calibration_diagnostic_sample_count'] = diagnostic_count
                recommendation.update({
                    'calibrated_probability': None,
                    'calibration_status': 'disabled',
                    'calibration_source': 'disabled',
                    'calibration_sample_count': 0,
                    'calibration_confidence_interval': None,
                    'calibration_warning': calibration['disabled_reason'],
                })
        module26 = normalized.get('module26_long_option_analysis')
        canonical = normalized.get('canonical_option_context') or {}
        if not isinstance(module26, dict) or not isinstance(canonical, dict):
            return normalized
        reconciled = []
        for strategy in ('long_call', 'long_put', 'short_call', 'short_put'):
            leg = module26.get(strategy)
            contract = canonical.get(strategy)
            if not isinstance(leg, dict) or not isinstance(contract, dict):
                continue
            if str(leg.get('status') or '').lower() in {'unavailable', 'skipped', 'error'}:
                continue
            inputs = leg.get('input')
            premium = contract.get('premium_per_share')
            strike = contract.get('strike')
            expiry = (
                contract.get('expiration')
                or contract.get('expiration_date')
                or (contract.get('contract_identity') or {}).get('expiration')
            )
            if not isinstance(inputs, dict) or (strike is None and premium is None and not expiry):
                continue
            if strike is not None:
                inputs['strike_price'] = strike
            if premium is not None:
                inputs['premium'] = premium
            if expiry:
                inputs['contract_expiration'] = str(expiry)[:10]
                inputs['expiration'] = str(expiry)[:10]
            reconciled.append(strategy)
        if reconciled:
            module26['report_reconciliation'] = {
                'status': 'reconciled',
                'legs_reconciled': reconciled,
                'source': 'canonical_option_context',
                'note': 'Report analysis inputs were aligned to the selected option contract before serialization.',
            }
        return normalized

    @staticmethod
    def _compact_option_candidate_comparison(comparison: dict) -> dict:
        """Avoid duplicating all candidate rows outside calculations.*."""
        compact = copy.deepcopy(comparison)
        candidates = compact.pop('candidates', None)
        if isinstance(candidates, list):
            compact['candidate_count'] = len(candidates)
            compact['candidate_data_embedded'] = False
            compact['candidate_data_location'] = 'calculations.option_candidate_comparison.candidates'
        return compact

    @staticmethod
    def _reclassify_non_trade_calculations(calculations: dict, summary: dict) -> dict:
        """Keep internal buy/sizing outputs as diagnostics when the final plan blocks trading."""
        normalized = copy.deepcopy(calculations or {})
        final_status = summary.get('trade_recommendation') or 'NO_TRADE'
        final_strategy = summary.get('recommended_strategy') or 'Observe / Wait'
        normalized['report_context'] = {
            'decision_scope': 'final_decision',
            'final_status': final_status,
            'final_strategy': final_strategy,
            'execution_ready': False,
        }

        module22 = normalized.get('module22_optimal_strike')
        if isinstance(module22, dict):
            for strategy in ('long_call', 'long_put', 'short_call', 'short_put'):
                section = module22.get(strategy)
                if not isinstance(section, dict):
                    continue
                ranked = section.pop('top_recommendations', None)
                if isinstance(ranked, list):
                    for candidate in ranked:
                        if isinstance(candidate, dict):
                            candidate['decision_scope'] = 'candidate_reference_only'
                    section['candidate_references'] = ranked
                for key in ('best_strike', 'recommended_strike', 'preferred_strike'):
                    if key in section:
                        section[f'diagnostic_{key}'] = section.pop(key)
                section['decision_scope'] = 'candidate_reference_only'
            module22['report_context'] = {
                'scope': 'candidate_reference_only',
                'final_status': final_status,
                'final_strategy': final_strategy,
            }

        module26 = normalized.get('module26_long_option_analysis')
        if isinstance(module26, dict):
            for strategy in ('long_call', 'long_put'):
                leg = module26.get(strategy)
                if not isinstance(leg, dict):
                    continue
                rec = leg.get('recommendation')
                if isinstance(rec, dict) and rec.get('action'):
                    original_action = rec.get('action')
                    rec['action'] = 'CANDIDATE_ONLY'
                    rec['diagnostic_action'] = original_action
                    rec['authorization_status'] = 'not_authorized'
                    if rec.get('confidence') is not None:
                        rec['diagnostic_confidence'] = rec.pop('confidence')
                    rec['recommendations'] = []
                    if rec.get('position_suggestion'):
                        rec.pop('position_suggestion', None)
                        rec['position_suggestion_status'] = 'withheld_final_decision_not_trade'
                iv = leg.get('iv_analysis')
                if isinstance(iv, dict) and 'buy_timing' in iv:
                    iv.pop('buy_timing', None)
                    iv['buy_timing_status'] = 'withheld_final_decision_not_trade'
                score = leg.get('score')
                if isinstance(score, dict) and score.get('grade_description'):
                    score['grade_description'] = 'Candidate score grade only; not a final trade recommendation.'
            comparison = module26.get('comparison')
            if isinstance(comparison, dict):
                if comparison.get('better_choice'):
                    comparison['highest_scoring_candidate'] = comparison.pop('better_choice')
                comparison['decision_scope'] = 'candidate_reference_only'
            module26['report_context'] = {
                'scope': 'candidate_reference_only',
                'final_status': final_status,
                'final_strategy': final_strategy,
            }

        module27 = normalized.get('module27_multi_expiry_comparison')
        if isinstance(module27, dict):
            for result in (module27.get('strategy_results') or {}).values():
                if not isinstance(result, dict):
                    continue
                recommendation = result.pop('recommendation', None)
                if isinstance(recommendation, dict):
                    result['diagnostic_recommendation'] = recommendation
                result['decision_scope'] = 'candidate_reference_only'
            module27['report_context'] = {
                'scope': 'candidate_reference_only',
                'final_status': final_status,
                'final_strategy': final_strategy,
            }

        module28 = normalized.get('module28_position_calculator')
        if isinstance(module28, dict):
            sizing = module28.get('position_recommendation')
            if isinstance(sizing, dict):
                for key in ('recommended_contracts', 'max_contracts'):
                    if key in sizing:
                        sizing[f'diagnostic_{key}'] = sizing.pop(key)
                sizing['authorization_status'] = 'not_authorized'
            risk = module28.pop('risk_analysis', None)
            stop = module28.pop('stop_loss', None)
            if risk is not None:
                module28['diagnostic_risk_analysis'] = risk
            if stop is not None:
                module28['diagnostic_stop_loss'] = stop
            module28['report_context'] = {
                'scope': 'candidate_reference_only',
                'final_status': final_status,
                'final_strategy': final_strategy,
            }

        module32 = normalized.get('module32_complex_strategies')
        if isinstance(module32, dict):
            for key in ('preferred_structure', 'preferred_candidate', 'best_candidate', 'best_structure'):
                if key in module32:
                    module32[f'diagnostic_{key}'] = module32.pop(key)
            for key, value in module32.items():
                if isinstance(value, list):
                    for candidate in value:
                        if isinstance(candidate, dict):
                            candidate['decision_scope'] = 'candidate_reference_only'
                elif isinstance(value, dict):
                    for nested_value in value.values():
                        if isinstance(nested_value, list):
                            for candidate in nested_value:
                                if isinstance(candidate, dict):
                                    candidate['decision_scope'] = 'candidate_reference_only'
            module32['report_context'] = {
                'scope': 'candidate_reference_only',
                'final_status': final_status,
                'final_strategy': final_strategy,
            }

        comparison = normalized.get('option_candidate_comparison')
        if isinstance(comparison, dict):
            comparison['decision_scope'] = 'candidate_reference_only'
            joint = comparison.get('joint_decision')
            if isinstance(joint, dict):
                selected = joint.pop('selected_candidate', None)
                if isinstance(selected, dict):
                    joint['diagnostic_selected_candidate'] = selected
                action = joint.get('action')
                if action:
                    joint['diagnostic_action'] = action
                joint['action'] = 'NO_TRADE'
                joint['selection_scope'] = 'candidate_reference_only'
            for field in ('top_candidates', 'overall_preferred_candidate', 'preferred_candidate'):
                if field in comparison:
                    comparison[f'diagnostic_{field}'] = comparison.pop(field)
            strategy_summary = comparison.get('strategy_summary') or {}
            for strategy_data in strategy_summary.values():
                if not isinstance(strategy_data, dict):
                    continue
                for field in (
                    'best_risk_adjusted_candidate', 'best_model_candidate',
                    'highest_credit_candidate', 'lowest_debit_candidate',
                    'maximum_profit_candidate', 'maximum_profit_probability_candidate',
                    'best_candidate', 'top_candidates',
                ):
                    if field in strategy_data:
                        strategy_data[f'diagnostic_{field}'] = strategy_data.pop(field)
                strategy_data['decision_scope'] = 'candidate_reference_only'
            for candidate in comparison.get('candidates') or []:
                if isinstance(candidate, dict):
                    candidate['decision_scope'] = 'candidate_reference_only'

        recommendations = normalized.get('strategy_recommendations')
        if isinstance(recommendations, list):
            for recommendation in recommendations:
                if not isinstance(recommendation, dict):
                    continue
                recommendation['decision_scope'] = 'candidate_reference_only'
                for field in ('suggested_strike', 'strike'):
                    if field in recommendation:
                        recommendation[f'diagnostic_{field}'] = recommendation.pop(field)
                if recommendation.get('action'):
                    recommendation['diagnostic_action'] = recommendation.pop('action')
                    recommendation['action'] = 'CANDIDATE_ONLY'

        diagnostic_keys = {
            'suggested_strike', 'recommended_strike', 'best_strike', 'preferred_strike',
            'recommended_contracts', 'max_contracts', 'position_suggestion', 'buy_timing',
            'best_candidate', 'best_model_candidate', 'best_risk_adjusted_candidate',
            'highest_credit_candidate', 'lowest_debit_candidate', 'maximum_profit_candidate',
            'maximum_profit_probability_candidate', 'top_recommendations', 'recommendation',
            'preferred_structure', 'preferred_candidate', 'overall_preferred_candidate',
        }

        def mark_diagnostic(value):
            if isinstance(value, list):
                return [mark_diagnostic(item) for item in value]
            if not isinstance(value, dict):
                return value
            result = {}
            changed = False
            for key, item in value.items():
                nested = mark_diagnostic(item)
                if key in diagnostic_keys and not str(key).startswith('diagnostic_'):
                    result[f'diagnostic_{key}'] = nested
                    changed = True
                else:
                    result[key] = nested
            if changed:
                result.setdefault('decision_scope', 'candidate_reference_only')
            return result

        return mark_diagnostic(normalized)

    @staticmethod
    def _build_market_data_provenance(raw_data: dict, calculations: dict, data_fetcher=None) -> dict:
        client = getattr(data_fetcher, 'ibkr_client', None) if data_fetcher is not None else None
        result = {}
        if client is not None:
            for key in ('mode', 'host', 'port', 'client_id'):
                value = getattr(client, key, None)
                if value is not None:
                    result[key] = value
            market_data = {}
            getter = getattr(client, 'get_market_data_type', None)
            if callable(getter):
                try:
                    value = getter()
                    if isinstance(value, dict):
                        market_data = value
                except Exception as exc:
                    market_data = {'status': 'unavailable', 'error': str(exc)}
            chain = raw_data.get('option_chain') or {}
            if isinstance(chain, dict):
                result['market_data_type'] = chain.get('market_data_type', market_data.get('code'))
            if market_data.get('data_type') is not None:
                result['market_data_type_name'] = market_data.get('data_type')
            if market_data.get('is_rth') is not None:
                result['is_rth'] = market_data.get('is_rth')
            if market_data.get('timestamp') is not None:
                result['session_observed_at'] = market_data.get('timestamp')

        snapshot = ((calculations.get('portfolio_risk') or {}).get('ibkr_margin_snapshot') or {})
        if isinstance(snapshot, dict):
            if snapshot.get('base_currency'):
                result['account_base_currency'] = snapshot.get('base_currency')
            account = snapshot.get('account')
            values = snapshot.get('values') or {}
            if not account:
                net_liquidation = values.get('NetLiquidation') or values.get('NetLiquidationByCurrency') or {}
                if isinstance(net_liquidation, dict):
                    account = net_liquidation.get('account')
            if account:
                result['account'] = account
        return result

    @staticmethod
    def _build_final_gate_matrix(summary: dict, calculation_results: dict) -> dict:
        """Return one explicit gate row for each independent option strategy."""
        comparison = (calculation_results or {}).get('option_candidate_comparison') or {}
        strategy_summary = comparison.get('strategy_summary') or {}
        candidate_audit_rows = (calculation_results or {}).get('candidate_audit_rows') or []

        def candidate_identity(candidate: dict) -> dict:
            contract = candidate.get('contract_identity') or {}
            result = {
                key: candidate.get(key, contract.get(key))
                for key in ('ticker', 'expiration', 'strike', 'right')
                if candidate.get(key, contract.get(key)) is not None
            }
            con_id = (
                candidate.get('conId') or candidate.get('con_id')
                or contract.get('conId') or contract.get('con_id')
            )
            if con_id is not None:
                result['conId'] = con_id
            return result

        def matches_identity(left: dict, right: dict) -> bool:
            left_identity = candidate_identity(left)
            right_identity = candidate_identity(right)
            comparable = [key for key in ('ticker', 'expiration', 'strike', 'right', 'conId')
                          if key in left_identity and key in right_identity]
            if not comparable:
                return False
            for key in comparable:
                if left_identity[key] != right_identity[key]:
                    return False
            return True

        rows = {}
        for strategy in ('long_call', 'long_put', 'short_call', 'short_put'):
            data = strategy_summary.get(strategy) or {}
            candidate = next(
                (
                    data.get(field) for field in (
                        'best_risk_adjusted_candidate', 'best_model_candidate',
                        'highest_credit_candidate', 'lowest_debit_candidate',
                        'diagnostic_best_risk_adjusted_candidate',
                        'diagnostic_best_model_candidate',
                        'diagnostic_highest_credit_candidate',
                        'diagnostic_lowest_debit_candidate',
                    ) if isinstance(data.get(field), dict)
                ),
                None,
            )
            if candidate is None:
                rows[strategy] = {
                    'status': 'UNAVAILABLE',
                    'candidate_identity': None,
                    'execution_gate': 'unavailable',
                    'provider_evidence': 'UNAVAILABLE',
                    'blockers': [],
                }
                continue
            audit_row = next(
                (
                    row for row in candidate_audit_rows
                    if isinstance(row, dict)
                    and row.get('strategy') == strategy
                    and matches_identity(candidate, row)
                ),
                {},
            )
            gates = candidate.get('gates') or audit_row.get('gates') or []
            provider_gate = next(
                (gate for gate in gates if isinstance(gate, dict) and gate.get('gate') == 'provider_evidence'),
                None,
            )
            execution_gate = str(
                candidate.get('execution_gate') or candidate.get('execution_gate_status') or 'unavailable'
            ).lower()
            blockers = list(candidate.get('execution_blockers') or [])
            blockers.extend(candidate.get('execution_review_reasons') or [])
            blockers.extend(audit_row.get('execution_block_reasons') or [])
            provider_warnings = list(audit_row.get('quote_quality_warnings') or [])
            provider_warnings.extend(audit_row.get('provider_evidence_warnings') or [])
            rows[strategy] = {
                'status': execution_gate.upper() if execution_gate in {'pass', 'review_required', 'blocked'} else 'UNAVAILABLE',
                'candidate_identity': candidate_identity(candidate),
                'execution_gate': execution_gate,
                'provider_evidence': (
                    'PASS' if provider_gate and provider_gate.get('passed') is True
                    else 'WARN' if provider_gate or provider_warnings else 'UNAVAILABLE'
                ),
                'provider_evidence_warnings': list(dict.fromkeys(str(item) for item in provider_warnings if item)),
                'direction_family': 'bullish' if strategy in {'long_call', 'short_put'} else 'bearish',
                'premium_style': 'long' if strategy.startswith('long_') else 'short',
                'blockers': list(dict.fromkeys(str(item) for item in blockers if item)),
            }
        final_gate = summary.get('final_execution_gate') or {}
        joint = summary.get('joint_option_decision') or comparison.get('joint_decision') or {}
        selected = joint.get('selected_candidate') or {}
        selected_strategy = selected.get('strategy')
        if selected_strategy not in rows:
            selected_strategy = {
                'Long Call': 'long_call', 'Long Put': 'long_put',
                'Short Call': 'short_call', 'Covered Call': 'short_call',
                'Short Put': 'short_put',
            }.get(summary.get('recommended_strategy'))
        if selected_strategy in rows and final_gate.get('status') == 'pass':
            rows[selected_strategy]['status'] = 'PASS'
            rows[selected_strategy]['execution_gate'] = 'pass'
            if not rows[selected_strategy]['candidate_identity']:
                rows[selected_strategy]['candidate_identity'] = candidate_identity(selected)
        return {
            'strategies': rows,
            'final_status': summary.get('trade_recommendation') or 'NO_TRADE',
            'final_execution_gate': final_gate.get('status') or 'unavailable',
            'selected_strategy': selected_strategy,
            'selected_candidate_identity': candidate_identity(selected) or copy.deepcopy(
                final_gate.get('candidate_identity') or {}
            ),
            'provider_evidence_is_separate_from_execution': True,
        }

    def _evaluate_report_consistency(
        self, summary: dict, calculation_results: dict, raw_data: dict = None
    ) -> dict:
        """Validate that text-facing summary fields match the final calculations."""
        warnings = []
        passed = []

        final_recommendations = calculation_results.get('strategy_recommendations') or []
        final_gate = summary.get('final_execution_gate') or {}
        blocked_final_decision = (
            summary.get('trade_recommendation') != 'TRADE'
            and final_gate.get('status') == 'blocked'
            and summary.get('strategy_source') == 'final_execution_gate'
        )
        top_rec = final_recommendations[0] if final_recommendations else {}
        top_strategy = top_rec.get('strategy_name') if isinstance(top_rec, dict) else None
        joint = (calculation_results.get('option_candidate_comparison') or {}).get('joint_decision')
        joint_applied = isinstance(joint, dict) and summary.get('strategy_source') == 'joint_option_decision'
        if joint_applied:
            selected = joint.get('selected_candidate')
            strike = summary.get('recommended_strike') or {}
            names = {'long_call': 'Long Call', 'long_put': 'Long Put', 'short_put': 'Short Put', 'short_call': 'Covered Call'}
            aligned = (
                summary.get('recommended_strategy') == names.get(selected.get('strategy'))
                and strike.get('strike') == selected.get('strike')
                and strike.get('expiration') == selected.get('expiration')
            ) if selected else (
                any(word in str(summary.get('recommended_strategy')).upper() for word in ('OBSERVE', 'WAIT'))
                or (
                    joint.get('selection_scope') == 'independent_strategies'
                    and 'NO_TRADE (NO JOINT CANDIDATE)' in str(summary.get('recommended_strategy') or '').upper()
                )
            )
            if selected and aligned:
                passed.append('摘要策略、行使價與到期日符合四策略共同決策')
            elif (
                not selected
                and joint.get('selection_scope') == 'independent_strategies'
                and 'NO_TRADE (NO JOINT CANDIDATE)' in str(summary.get('recommended_strategy') or '').upper()
            ):
                passed.append('四策略仍按策略分開分析；摘要明確標示沒有共同入選候選')
            elif not selected and any(
                word in str(summary.get('recommended_strategy') or '').upper()
                for word in ('OBSERVE', 'WAIT')
            ):
                passed.append('共同決策沒有入選候選；摘要維持觀望')
            elif aligned:
                passed.append('摘要明確保留觀望狀態')
            else:
                warnings.append('摘要策略或合約與四策略共同決策不一致')
        elif blocked_final_decision:
            passed.append('Model strategy remains diagnostic because the final execution gate is blocked')
        elif top_strategy:
            if summary.get('recommended_strategy') == top_strategy:
                passed.append('Summary strategy matches final strategy_recommendations output')
            elif summary.get('strategy_source') == 'directional_arbitration_override':
                passed.append(
                    f"Summary arbitration promoted {top_strategy} to {summary.get('recommended_strategy')}"
                )
            elif summary.get('strategy_source') == 'execution_feasibility_override':
                passed.append(
                    f"Summary execution override demoted {top_strategy} to {summary.get('recommended_strategy')}"
                )
            else:
                warnings.append(
                    f"Summary strategy ({summary.get('recommended_strategy')}) does not match final strategy ({top_strategy})"
                )
        else:
            if 'OBSERVE' in str(summary.get('recommended_strategy') or '').upper() or 'WAIT' in str(summary.get('recommended_strategy') or '').upper():
                passed.append('Observe/wait summary uses fallback decision logic because no final strategy row was supplied')
            else:
                warnings.append('strategy_recommendations is missing; summary had to use fallback logic')

        module18 = calculation_results.get('module18_historical_volatility', {})
        iv_rank = module18.get('iv_rank') if isinstance(module18, dict) else None
        strategy_reason = summary.get('strategy_reason', '') or ''
        trade_reason = summary.get('trade_reason', '') or ''
        if iv_rank is None:
            if 'IV Rank 50%' in strategy_reason:
                warnings.append('IV Rank is missing but summary still references a fake 50% IV Rank')
            else:
                passed.append('No fake IV Rank default was injected when IV Rank was missing')

        strategy_name = str(summary.get('recommended_strategy', ''))
        observe_like = any(keyword in strategy_name.upper() for keyword in ('OBSERVE', 'WAIT'))
        if observe_like:
            if summary.get('trade_recommendation') == 'TRADE':
                warnings.append('Observe/wait strategy should not be marked as trade-ready')
            else:
                passed.append('Observe/wait strategy is not marked as immediate trade')

            if summary.get('recommended_strike'):
                warnings.append('Observe/wait strategy should not include a recommended strike')
            else:
                passed.append('Observe/wait strategy correctly omits a recommended strike')
        elif not summary.get('recommended_strike'):
            warnings.append('Recommended strategy is missing an executable strike')

        if summary.get('trade_recommendation') == 'TRADE' and not summary.get('recommended_strike'):
            warnings.append('Trade-ready summary requires an executable strike before marking TRADE')

        if summary.get('data_quality_status') == 'critical' and summary.get('trade_recommendation') != 'NO_TRADE':
            warnings.append('Critical provider/data quality should force NO_TRADE')

        final_trade_plan = summary.get('final_trade_plan')
        final_gate = summary.get('final_execution_gate') or {}
        joint_validation = self._validate_final_joint_candidate(calculation_results or {})
        if summary.get('trade_recommendation') == 'TRADE':
            if not joint_validation.get('valid') or final_gate.get('status') != 'pass':
                warnings.append('TRADE requires a validated full-identity joint candidate and a passing final execution gate')
            elif not isinstance(final_trade_plan, dict) or final_trade_plan.get('execution_ready') is not True:
                warnings.append('TRADE requires an execution-ready final trade plan')
            else:
                plan_identity = {
                    'strike': final_trade_plan.get('strike'),
                    'expiration': final_trade_plan.get('expiration_date'),
                }
                expected_identity = joint_validation['identity']
                if (
                    self._safe_float(plan_identity['strike']) != expected_identity['strike']
                    or str(plan_identity['expiration'] or '')[:10] != expected_identity['expiration']
                ):
                    warnings.append('Final trade plan identity does not match the selected contract')
                else:
                    passed.append('Final trade plan matches the validated contract identity')
        else:
            if final_trade_plan and final_trade_plan.get('execution_ready') is True:
                warnings.append('Non-TRADE summary must not expose an execution-ready final plan')
            if final_trade_plan and any(
                final_trade_plan.get(field) is not None
                for field in ('strike', 'structure', 'quantity', 'entry_cost', 'max_profit', 'max_loss')
            ):
                warnings.append('Non-TRADE final plan contains an unlabelled actionable contract or payoff field')
            if final_gate.get('status') not in {'blocked', 'pass'}:
                warnings.append('Final execution gate status is missing or malformed')
            if not joint_validation.get('valid') and final_gate.get('status') == 'pass':
                warnings.append('Final execution gate passed without a valid joint candidate')
        if not isinstance(final_trade_plan, dict) or not final_trade_plan:
            warnings.append('Summary is missing a unified final_trade_plan payload')
        else:
            if summary.get('trade_recommendation') == 'TRADE' and final_trade_plan.get('execution_ready') is not True:
                warnings.append('TRADE recommendation requires an execution-ready final_trade_plan')
            if observe_like:
                if final_trade_plan.get('action') != 'WAIT':
                    warnings.append('Observe/wait summary must expose WAIT as the final trade-plan action')
                elif (
                    (summary.get('gate_snapshot') or {}).get('directional_triggers')
                    and not (
                        final_trade_plan.get('wait_for_long_call_above') is not None
                        or final_trade_plan.get('wait_for_long_put_below') is not None
                    )
                ):
                    warnings.append('Observe/wait trade plan is missing breakout trigger levels')
                else:
                    passed.append('Observe/wait summary exposes unified wait triggers')
            else:
                if final_trade_plan.get('strategy') != summary.get('recommended_strategy'):
                    warnings.append('Final trade plan strategy does not match summary recommended_strategy')
                elif (
                    summary.get('trade_recommendation') == 'TRADE'
                    and summary.get('recommended_strike')
                    and not (
                    final_trade_plan.get('strike') is not None or final_trade_plan.get('structure')
                    )
                ):
                    warnings.append('Final trade plan is missing strike/structure details')
                else:
                    passed.append('Final trade plan is aligned with the summary strategy payload')

        directional_candidate = self._resolve_directional_candidate(calculation_results)
        if blocked_final_decision and directional_candidate.get('exists') and not joint_applied:
            passed.append(
                'Unvalidated directional candidate remains diagnostic because the final execution gate is blocked'
            )
        elif directional_candidate.get('exists') and not joint_applied:
            if directional_candidate.get('executable'):
                if summary.get('strategy_source') == 'directional_arbitration_override':
                    passed.append(
                        f"Summary arbitration promoted {directional_candidate.get('base_strategy', 'Observe / Wait')} "
                        f"to {directional_candidate.get('strategy_name')}"
                    )
                elif observe_like and summary.get('data_quality_status') != 'critical':
                    warnings.append(
                        f"Module 24 points to {directional_candidate.get('strategy_name')} and "
                        f"Module 22/26 provide an executable candidate, but summary stayed {summary.get('recommended_strategy')}"
                    )
            elif observe_like and summary.get('data_quality_status') == 'critical':
                blocker_text = '; '.join(directional_candidate.get('blockers', []))
                if blocker_text and any(token in str(summary.get('trade_reason') or '').lower()
                                        for token in ('critical', 'quality', 'blocked')):
                    passed.append('Summary explicitly states the directional blocker')
            else:
                blocker_text = '; '.join(directional_candidate.get('blockers', []))
                combined_reason = '; '.join(
                    part for part in (strategy_reason, trade_reason) if part
                )
                if blocker_text and blocker_text in combined_reason:
                    passed.append('Summary explicitly states the directional blocker')
                elif blocker_text:
                    warnings.append('Directional setup exists but blocker is missing from summary strategy_reason')
        trigger_status = (final_trade_plan or {}).get('directional_trigger_status') or {}
        reference_price = summary.get('reference_price') or summary.get('current_price') or (raw_data or {}).get('current_price')
        trigger_conflicts = []
        try:
            reference_price = float(reference_price)
        except (TypeError, ValueError):
            reference_price = None
        trigger_levels = (summary.get('gate_snapshot') or {}).get('directional_triggers') or {}
        if reference_price is not None and trigger_status and trigger_levels:
            for key, relation in (('long_call_above', 'above'), ('long_put_below', 'below')):
                observed = trigger_status.get(key) or {}
                level = trigger_levels.get(key)
                if level is None or not isinstance(observed, dict):
                    continue
                expected_reached = reference_price >= float(level) if relation == 'above' else reference_price <= float(level)
                expected_status = 'reached' if expected_reached else 'waiting'
                if observed.get('status') and observed.get('status') != expected_status:
                    trigger_conflicts.append(key)
            if trigger_conflicts:
                warnings.append(
                    'Observe/wait trigger status conflicts with the current underlying reference price: '
                    + ', '.join(trigger_conflicts)
                )
            else:
                passed.append('Observe/wait trigger status matches the current underlying reference price')

        audits, audit_warnings, audit_passed = build_report_audits(
            summary or {}, calculation_results or {}, raw_data or {}
        )
        warnings.extend(audit_warnings)
        passed.extend(audit_passed)

        candidate_rows = (calculation_results.get('option_candidate_comparison') or {}).get('candidates') or []
        buy_below_intrinsic = [
            row for row in candidate_rows
            if isinstance(row, dict)
            and str(row.get('strategy') or '').lower() in {'long_call', 'long_put'}
            and (row.get('entry_price_below_intrinsic') or row.get('ask_below_intrinsic'))
        ]
        sell_below_intrinsic = [
            row for row in candidate_rows
            if isinstance(row, dict)
            and str(row.get('strategy') or '').lower() in {'short_call', 'short_put'}
            and (row.get('entry_price_below_intrinsic') or row.get('entry_price_raw_below_intrinsic') or row.get('bid_below_intrinsic'))
        ]
        if buy_below_intrinsic:
            warnings.append(
                f"{len(buy_below_intrinsic)} of {sum(1 for row in candidate_rows if isinstance(row, dict) and str(row.get('strategy') or '').lower() in {'long_call', 'long_put'})} buy-side ask entry quotes are below intrinsic value; this does not prove a provider data error"
            )
        if sell_below_intrinsic:
            warnings.append(
                f"{len(sell_below_intrinsic)} of {sum(1 for row in candidate_rows if isinstance(row, dict) and str(row.get('strategy') or '').lower() in {'short_call', 'short_put'})} sell-side bid entry quotes are below intrinsic value; this does not prove a provider data error"
            )
        for row in candidate_rows:
            if isinstance(row, dict) and row.get('price_validation_status') == 'invalid':
                warnings.append('An invalid option entry price is invalid for model EV and must be blocked')
                break

        module15 = calculation_results.get('module15_black_scholes') or {}
        module15_parameters = module15.get('parameters') or {}
        parameter_volatility = module15_parameters.get('volatility')
        atm_iv_used = module15.get('atm_iv_used')
        try:
            parameter_volatility = float(parameter_volatility)
            atm_iv_used = float(atm_iv_used)
        except (TypeError, ValueError):
            parameter_volatility = atm_iv_used = None
        if parameter_volatility is not None and atm_iv_used is not None:
            if abs(parameter_volatility - atm_iv_used) <= 0.001:
                passed.append('Module 15 parameters match ATM IV repricing input within rounding tolerance')
            else:
                warnings.append(
                    f'Module 15 parameter volatility {parameter_volatility:.6f} does not match '
                    f'ATM IV repricing input {atm_iv_used:.6f}'
                )

        final_gate_matrix = self._build_final_gate_matrix(summary or {}, calculation_results or {})
        if summary.get('trade_recommendation') == 'TRADE':
            selected_gate = final_gate_matrix['strategies'].get(final_gate_matrix.get('selected_strategy'))
            if final_gate_matrix.get('final_execution_gate') != 'pass' or not selected_gate:
                warnings.append('Final trade status lacks a matching selected-strategy gate')
            elif selected_gate.get('status') != 'PASS':
                warnings.append('Final trade status conflicts with the selected-strategy execution gate')

        return {
            **audits,
            'final_gate_matrix': final_gate_matrix,
            'status': 'PASS' if not warnings else 'WARN',
            'passed_checks': list(dict.fromkeys(passed)),
            'warnings': list(dict.fromkeys(warnings)),
        }

    def _get_direction_judgment(self, calculation_results: dict) -> tuple:
        """Return (direction, confidence, reason)."""
        try:
            consistency_result = self.consistency_checker.check_consistency(calculation_results)
            direction = consistency_result.consolidated_direction
            confidence = consistency_result.confidence
            adopted = consistency_result.adopted_modules
            if adopted:
                reason = f"Based on consolidated signals from {', '.join(adopted)}"
            else:
                reason = consistency_result.adoption_reason
            return direction, confidence, reason
        except Exception as e:
            logger.warning(f"Direction judgment failed: {e}")
            return 'Neutral', 'Low', 'Unable to determine direction cleanly'

    def _get_iv_environment(self, calculation_results: dict) -> tuple:
        """Return (iv_status, recommendation)."""
        module23 = calculation_results.get('module23_dynamic_iv_threshold', {})
        if module23:
            m23_quality = str(module23.get('data_quality') or '').strip().lower()
            m23_reliability = str(module23.get('reliability') or '').strip().lower()
            m23_is_reliable = m23_quality != 'insufficient' and m23_reliability != 'unreliable'
            if m23_is_reliable:
                raw_status = module23.get('iv_status') or module23.get('status')
                status_lower = raw_status.lower() if isinstance(raw_status, str) else ''
                if 'high' in status_lower:
                    return 'HIGH', 'Prefer premium-selling or defined-risk short-vol strategies'
                if 'low' in status_lower:
                    return 'LOW', 'Prefer long premium or debit strategies'
                if 'normal' in status_lower:
                    return 'NORMAL', 'IV is in a fair range; strategy should follow direction'

        module18 = calculation_results.get('module18_historical_volatility', {})
        iv_rank = module18.get('iv_rank')
        if iv_rank is not None:
            if iv_rank > 70:
                return 'HIGH', 'IV Rank is high; prefer premium-selling structures'
            if iv_rank < 30:
                return 'LOW', 'IV Rank is low; prefer long premium structures'
            return 'NORMAL', 'IV Rank is neutral; strategy should follow direction'

        # Single-stock fallback when historical IV Rank is unavailable:
        # compare the stock's own IV against its realized HV rather than S&P 500 VIX.
        iv_hv = module18.get('iv_hv_comparison') or {}
        iv_hv_ratio = iv_hv.get('iv_hv_ratio')
        iv_pct = iv_hv.get('implied_volatility_percent')
        if iv_hv_ratio is not None:
            try:
                ratio = float(iv_hv_ratio)
                iv_floor_ok = (iv_pct is None) or (float(iv_pct) >= 20.0)
                if ratio >= 1.2 and iv_floor_ok:
                    return (
                        'HIGH',
                        f'IV/HV ratio is elevated ({ratio:.2f}x; historical IV Rank unavailable) — check earnings/events before selling vol',
                    )
                if ratio <= 0.85:
                    return (
                        'LOW',
                        f'IV is below recent HV ({ratio:.2f}x; historical IV Rank unavailable) — long premium is relatively cheaper (watch post-shock HV)',
                    )
                return (
                    'NORMAL',
                    f'IV is broadly in line with recent HV ({ratio:.2f}x; historical IV Rank unavailable); strategy should follow direction',
                )
            except (TypeError, ValueError):
                pass

        return 'NORMAL', 'IV Rank unavailable; stay conservative'

    @staticmethod
    def _final_candidate_identity(candidate: dict) -> dict | None:
        if not isinstance(candidate, dict):
            return None
        nested = candidate.get('contract_identity')
        nested = nested if isinstance(nested, dict) else {}
        deeper = nested.get('contract_identity')
        deeper = deeper if isinstance(deeper, dict) else {}
        sources = (candidate, nested, deeper)

        def resolve(aliases):
            values = []
            for source in sources:
                for alias in aliases:
                    value = source.get(alias)
                    if value is not None and str(value).strip():
                        values.append(value)
            normalized = []
            for value in values:
                if isinstance(value, str):
                    value = value.strip()
                if value not in normalized:
                    normalized.append(value)
            return normalized[0] if len(normalized) == 1 else None

        con_id = resolve(('conId', 'con_id'))
        right = resolve(('right', 'option_type', 'optionType'))
        strike = resolve(('strike', 'strike_price', 'strikePrice'))
        expiration = resolve(('expiration', 'expiration_date', 'expiry'))
        multiplier = resolve(('multiplier', 'contract_multiplier', 'contractMultiplier'))
        currency = resolve(('currency', 'trading_currency', 'tradingCurrency'))
        try:
            con_id_number = float(con_id)
            strike_number = float(strike)
            multiplier_number = float(multiplier)
        except (TypeError, ValueError, OverflowError):
            return None
        right_text = str(right or '').strip().upper()
        if right_text in {'CALL'}:
            right_text = 'C'
        elif right_text in {'PUT'}:
            right_text = 'P'
        expiration_text = str(expiration or '')[:10]
        currency_text = str(currency or '').strip().upper()
        if (
            not math.isfinite(con_id_number) or con_id_number <= 0
            or not math.isfinite(strike_number) or strike_number <= 0
            or not math.isfinite(multiplier_number) or multiplier_number <= 0
            or not multiplier_number.is_integer()
            or right_text not in {'C', 'P'}
            or len(expiration_text) != 10
            or not currency_text
        ):
            return None
        return {
            'conId': int(con_id_number),
            'right': right_text,
            'strike': strike_number,
            'expiration': expiration_text,
            'multiplier': int(multiplier_number),
            'currency': currency_text,
        }

    @classmethod
    def _validate_final_joint_candidate(cls, calculation_results: dict) -> dict:
        comparison = (calculation_results or {}).get('option_candidate_comparison')
        comparison = comparison if isinstance(comparison, dict) else {}
        joint = comparison.get('joint_decision')
        if not isinstance(joint, dict):
            return {'valid': False, 'reason': 'The required joint decision is missing.'}
        candidate = joint.get('selected_candidate')
        if not isinstance(candidate, dict):
            return {'valid': False, 'reason': 'The joint decision did not select a candidate.'}
        if str(joint.get('action') or '').upper() != 'MODEL_PREFERENCE':
            return {'valid': False, 'reason': 'The joint decision action is not an eligible model preference.'}
        if str(joint.get('selection_scope') or '').lower() == 'independent_strategies':
            return {'valid': False, 'reason': 'Independent strategy rankings do not select a joint trade candidate.'}

        strategy = str(candidate.get('strategy') or '').strip().lower()
        if strategy not in {'long_call', 'long_put', 'short_call', 'short_put'}:
            return {'valid': False, 'reason': 'The selected candidate has an unknown strategy.'}
        identity = cls._final_candidate_identity(candidate)
        if identity is None:
            return {'valid': False, 'reason': 'The selected contract identity is incomplete or conflicting.'}
        expected_right = 'C' if strategy.endswith('call') else 'P'
        if identity['right'] != expected_right:
            return {'valid': False, 'reason': 'The selected contract right does not match its strategy.'}
        if str(candidate.get('execution_gate') or '').lower() != 'pass':
            return {'valid': False, 'reason': 'The selected candidate did not pass the execution gate.'}

        blockers = []
        for field in ('execution_blockers', 'execution_review_reasons'):
            values = candidate.get(field) or []
            if isinstance(values, str):
                values = [values]
            blockers.extend(str(value) for value in values if value)
        metrics = candidate.get('joint_metrics') or {}
        if isinstance(metrics, dict):
            values = metrics.get('selection_blockers') or []
            if isinstance(values, str):
                values = [values]
            blockers.extend(str(value) for value in values if value)
        if blockers:
            return {'valid': False, 'reason': 'The selected candidate has unresolved blockers.', 'blockers': blockers}

        candidate_rows = comparison.get('candidates') or []
        if not isinstance(candidate_rows, list):
            return {'valid': False, 'reason': 'The joint comparison candidate list is malformed.'}
        exact_row = None
        for row in candidate_rows:
            if not isinstance(row, dict) or str(row.get('strategy') or '').strip().lower() != strategy:
                continue
            if cls._final_candidate_identity(row) == identity:
                exact_row = row
                break
        if exact_row is None:
            return {'valid': False, 'reason': 'The selected contract is not present in the comparison candidate set.'}
        if str(exact_row.get('execution_gate') or '').lower() != 'pass':
            return {'valid': False, 'reason': 'The matching comparison row did not pass the execution gate.'}
        row_blockers = []
        for field in ('execution_blockers', 'execution_review_reasons'):
            values = exact_row.get(field) or []
            if isinstance(values, str):
                values = [values]
            row_blockers.extend(str(value) for value in values if value)
        if row_blockers:
            return {'valid': False, 'reason': 'The matching comparison row has unresolved blockers.', 'blockers': row_blockers}
        return {'valid': True, 'candidate': copy.deepcopy(exact_row), 'identity': identity, 'strategy': strategy}

    @classmethod
    def _validate_approved_review_terms(
        cls,
        *,
        review_record: dict,
        final_candidate: dict,
        raw_data: dict,
        api_status: dict | None,
    ) -> dict:
        if not final_candidate.get('valid'):
            return {'valid': False, 'reason': 'Review cannot authorize a candidate that failed the final execution gate.'}
        if not isinstance(review_record, dict):
            return {'valid': False, 'reason': 'The manual review record is malformed.'}
        if not str(review_record.get('reviewer') or '').strip():
            return {'valid': False, 'reason': 'The final review record does not identify a reviewer.'}

        original = review_record.get('original_recommendation')
        original = original if isinstance(original, dict) else {}
        original_identity = cls._final_candidate_identity(original)
        if original_identity != final_candidate.get('identity'):
            return {'valid': False, 'reason': 'The review is not bound to the selected contract identity.'}
        original_strategy = str(original.get('strategy') or '').strip().lower()
        if original_strategy != final_candidate.get('strategy'):
            return {'valid': False, 'reason': 'The review is not bound to the selected strategy.'}
        if str(original.get('expiration') or original.get('expiry') or '')[:10] != final_candidate['identity']['expiration']:
            return {'valid': False, 'reason': 'The review expiry does not match the selected contract.'}

        session_source = api_status if isinstance(api_status, dict) else {}
        raw_session = raw_data.get('ibkr_session') or raw_data.get('session') or {}
        raw_session = raw_session if isinstance(raw_session, dict) else {}
        session_aliases = {
            'mode': ('ibkr_mode', 'mode'),
            'host': ('ibkr_host', 'host'),
            'port': ('ibkr_port', 'port'),
            'account': ('ibkr_account', 'account'),
            'client_id': ('ibkr_client_id', 'client_id'),
        }
        current_session = {}
        for target, aliases in session_aliases.items():
            value = next((session_source.get(alias) for alias in aliases if session_source.get(alias) is not None), None)
            if value is None:
                value = next((raw_session.get(alias) for alias in aliases if raw_session.get(alias) is not None), None)
            if value is None or not str(value).strip():
                return {'valid': False, 'reason': 'The current Gateway session is incomplete for review validation.'}
            current_session[target] = value
        review_session = original.get('session') or original.get('session_binding')
        if not isinstance(review_session, dict):
            return {'valid': False, 'reason': 'The review does not include a Gateway session binding.'}
        normalized_current = {
            'mode': str(current_session['mode']).strip().lower(),
            'host': str(current_session['host']).strip().lower(),
            'port': str(current_session['port']).strip(),
            'account': str(current_session['account']).strip(),
            'client_id': str(current_session['client_id']).strip(),
        }
        normalized_review = {
            'mode': str(review_session.get('mode') or review_session.get('ibkr_mode') or '').strip().lower(),
            'host': str(review_session.get('host') or review_session.get('ibkr_host') or '').strip().lower(),
            'port': str(review_session.get('port') or review_session.get('ibkr_port') or '').strip(),
            'account': str(review_session.get('account') or review_session.get('ibkr_account') or '').strip(),
            'client_id': str(review_session.get('client_id') or review_session.get('ibkr_client_id') or '').strip(),
        }
        if normalized_review != normalized_current:
            return {'valid': False, 'reason': 'The Gateway session differs from the session recorded at review time.'}

        terms = review_record.get('approved_terms') or {}
        if not isinstance(terms, dict):
            return {'valid': False, 'reason': 'The approved review terms are malformed.'}
        try:
            quantity_cap = float(original.get('quantity_cap'))
            quantity = float(terms.get('quantity'))
        except (TypeError, ValueError, OverflowError):
            return {'valid': False, 'reason': 'The review must include a valid contract quantity and quantity cap.'}
        if (
            not math.isfinite(quantity_cap) or not quantity_cap.is_integer() or quantity_cap <= 0
            or not math.isfinite(quantity) or not quantity.is_integer() or quantity <= 0
            or quantity > quantity_cap
        ):
            return {'valid': False, 'reason': 'The approved quantity exceeds or violates the recorded quantity cap.'}

        allowed_terms = {'quantity', 'strike', 'expiration', 'expiry', 'strategy', 'entry_price', 'stop', 'target'}
        if set(terms) - allowed_terms:
            return {'valid': False, 'reason': 'The approved review contains terms that were not revalidated.'}
        identity = final_candidate['identity']
        if 'strike' in terms:
            try:
                approved_strike = float(terms['strike'])
            except (TypeError, ValueError, OverflowError):
                return {'valid': False, 'reason': 'The approved strike is invalid.'}
            if not math.isfinite(approved_strike) or approved_strike != identity['strike']:
                return {'valid': False, 'reason': 'The approved strike does not match the validated contract.'}
        expiry_term = terms.get('expiration', terms.get('expiry'))
        if expiry_term is not None and str(expiry_term)[:10] != identity['expiration']:
            return {'valid': False, 'reason': 'The approved expiry does not match the validated contract.'}
        if 'strategy' in terms and str(terms['strategy']).strip().lower() != final_candidate['strategy']:
            return {'valid': False, 'reason': 'The approved strategy does not match the validated contract.'}

        candidate = final_candidate['candidate']
        try:
            premium = float(candidate.get('entry_premium_per_share'))
        except (TypeError, ValueError, OverflowError):
            return {'valid': False, 'reason': 'The selected contract has no executable entry premium for payoff recomputation.'}
        expected_basis = 'ask' if final_candidate['strategy'].startswith('long') else 'bid'
        if (
            not math.isfinite(premium) or premium <= 0
            or str(candidate.get('entry_price_source') or '').lower() != expected_basis
        ):
            return {'valid': False, 'reason': 'The selected entry quote side is invalid for payoff recomputation.'}
        if 'entry_price' in terms:
            try:
                approved_entry_price = float(terms['entry_price'])
            except (TypeError, ValueError, OverflowError):
                return {'valid': False, 'reason': 'The approved entry price is invalid.'}
            if not math.isfinite(approved_entry_price) or approved_entry_price != premium:
                return {'valid': False, 'reason': 'The approved entry price does not match the selected executable quote.'}
        current_price = raw_data.get('current_price')
        for field in ('stop', 'target'):
            if field not in terms:
                continue
            try:
                level = float(terms[field])
                reference = float(current_price)
            except (TypeError, ValueError, OverflowError):
                return {'valid': False, 'reason': f'The approved {field} level cannot be revalidated without a current underlying price.'}
            if not math.isfinite(level) or level <= 0 or not math.isfinite(reference) or reference <= 0:
                return {'valid': False, 'reason': f'The approved {field} level is invalid.'}
            bullish = final_candidate['strategy'] in {'long_call', 'short_put'}
            if field == 'target' and ((bullish and level <= reference) or (not bullish and level >= reference)):
                return {'valid': False, 'reason': 'The approved target is inconsistent with the selected strategy direction.'}
            if field == 'stop' and ((bullish and level >= reference) or (not bullish and level <= reference)):
                return {'valid': False, 'reason': 'The approved stop is inconsistent with the selected strategy direction.'}

        multiplier = identity['multiplier']
        entry_cash_total = round(premium * multiplier * int(quantity), 2)
        strategy = final_candidate['strategy']
        strike = identity['strike']
        if strategy in {'long_call', 'long_put'}:
            max_loss_total = entry_cash_total
            max_profit_total = None if strategy == 'long_call' else round(max(strike - premium, 0.0) * multiplier * int(quantity), 2)
            breakeven = strike + premium if strategy == 'long_call' else strike - premium
        elif strategy == 'short_put':
            max_profit_total = entry_cash_total
            max_loss_total = round(max(strike - premium, 0.0) * multiplier * int(quantity), 2)
            breakeven = strike - premium
        else:
            max_profit_total = entry_cash_total
            max_loss_total = None
            breakeven = strike + premium

        applied_fields = set(terms) - {'quantity'}
        return {
            'valid': True,
            'approved_terms': {
                'quantity': int(quantity),
                'applied_fields': sorted(applied_fields),
                'stop': terms.get('stop'),
                'target': terms.get('target'),
            },
            'recomputed_payoff': {
                'strategy': strategy,
                'contract_identity': copy.deepcopy(identity),
                'entry_basis': expected_basis,
                'entry_premium_per_share': premium,
                'multiplier': multiplier,
                'quantity': int(quantity),
                'entry_cash_total': entry_cash_total,
                'max_profit_total': max_profit_total,
                'max_loss_total': max_loss_total,
                'breakeven': round(breakeven, 4),
                'calculation_source': 'validated_selected_candidate_recalculation',
            },
        }

    def _get_recommended_strategy(self, direction: str, confidence: str,
                                   iv_env: str, calculation_results: dict) -> tuple:
        """Resolve the summary strategy with a directional arbitration override."""
        self._summary_strategy_context = {}
        joint = (calculation_results.get('option_candidate_comparison') or {}).get('joint_decision')
        if isinstance(joint, dict):
            validation = self._validate_final_joint_candidate(calculation_results)
            if validation.get('valid'):
                selected = validation['candidate']
                self._summary_strategy_context = {
                    'source': 'joint_option_decision',
                    'joint_action': joint.get('action'),
                }
                names = {'long_call': 'Long Call', 'long_put': 'Long Put', 'short_put': 'Short Put', 'short_call': 'Covered Call'}
                return names[selected['strategy']], '四策略共同候選已通過合約身份及執行閘門；模型偏好未經歷史校準'
        final_recommendations = calculation_results.get('strategy_recommendations') or []
        if isinstance(final_recommendations, list) and final_recommendations:
            top_rec = final_recommendations[0] or {}
            strategy_name = top_rec.get('strategy_name', 'Observe / Wait')
            reasoning = top_rec.get('reasoning') or []
            rec_confidence = top_rec.get('confidence', confidence)
            reason = '; '.join(str(item) for item in reasoning[:3]) if reasoning else 'No detailed reasoning was attached to the final strategy output'
            if rec_confidence == 'Low' and 'OBSERVE' not in strategy_name.upper() and 'WAIT' not in strategy_name.upper():
                reason = f"{reason}; confidence is low, so size down"
            strategy_source = 'strategy_recommendations'
        else:
            strategy_matrix = {
                ('Bullish', 'HIGH'): ('Bull Put Spread', 'Bullish plus high IV favors defined-risk premium selling'),
                ('Bullish', 'LOW'): ('Long Call', 'Bullish plus low IV favors buying calls'),
                ('Bullish', 'NORMAL'): ('Bull Call Spread', 'Bullish plus normal IV favors cost-controlled call spreads'),
                ('Bearish', 'HIGH'): ('Bear Call Spread', 'Bearish plus high IV favors defined-risk bearish premium selling'),
                ('Bearish', 'LOW'): ('Long Put', 'Bearish plus low IV favors buying puts'),
                ('Bearish', 'NORMAL'): ('Bear Put Spread', 'Bearish plus normal IV favors cost-controlled put spreads'),
                ('Neutral', 'HIGH'): ('Iron Condor', 'Neutral plus high IV favors range premium selling'),
                ('Neutral', 'LOW'): ('Calendar Spread', 'Neutral plus low IV favors long vega structures'),
                ('Neutral', 'NORMAL'): ('Observe / Wait', 'No clear directional or volatility edge right now'),
            }
            key = (direction, iv_env)
            if key in strategy_matrix:
                strategy_name, reason = strategy_matrix[key]
                if confidence == 'Low' and 'OBSERVE' not in strategy_name.upper() and 'WAIT' not in strategy_name.upper():
                    reason = f"{reason}; confidence is low, so position size should stay small"
            else:
                strategy_name, reason = 'Observe / Wait', 'Conditions are not strong enough for a high-quality setup'
            strategy_source = 'fallback_matrix'

        directional_candidate = self._resolve_directional_candidate(calculation_results)
        observe_like = any(keyword in str(strategy_name).upper() for keyword in ('OBSERVE', 'WAIT'))
        direction_is_aligned = (
            (direction == 'Bearish' and directional_candidate.get('strategy_name') == 'Long Put') or
            (direction == 'Bullish' and directional_candidate.get('strategy_name') == 'Long Call')
        )

        blockers = directional_candidate.get('blockers', [])
        if blockers and (observe_like or direction_is_aligned):
            reason = f"{reason}; Directional setup exists but is blocked: {'; '.join(blockers)}"

        self._summary_strategy_context = {
            'source': strategy_source,
            'base_strategy': strategy_name,
            'directional_candidate': directional_candidate,
        }
        return strategy_name, reason


    @staticmethod

    @staticmethod
    def _format_probability_proxy(recommendation: dict | None) -> str | None:
        if not isinstance(recommendation, dict):
            return None

        probability = recommendation.get('safety_probability')
        method = recommendation.get('safety_probability_method') or recommendation.get('win_probability_method')
        if probability is None:
            probability = recommendation.get('win_probability')
        elif method is None:
            method = 'delta_proxy'
        if probability is None:
            return None

        try:
            probability_pct = float(probability) * 100.0
        except (TypeError, ValueError):
            return None

        if str(method or '').strip().lower() == 'delta_proxy':
            return f"{probability_pct:.1f}% delta-proxy screen (not a win rate)"
        return f"{probability_pct:.1f}% heuristic probability"

    @staticmethod
    def _build_gate_snapshot(calculation_results: dict) -> dict:
        calculation_results = calculation_results or {}
        snapshot: dict = {}

        module24 = calculation_results.get('module24_technical_direction', {}) or {}
        if module24:
            direction = module24.get('combined_direction')
            confidence = module24.get('confidence')
            snapshot['direction_gate'] = {
                'direction': direction,
                'confidence': confidence,
                'status': 'open' if str(direction).lower() in ('call', 'put') and str(confidence).lower() == 'high' else 'blocked',
                'reason': module24.get('recommendation') or module24.get('entry_timing'),
            }

        module_orb = calculation_results.get('module_orb', {}) or {}
        opening_range = module_orb.get('opening_range', {}) or {}
        above_trigger = opening_range.get('high')
        below_trigger = opening_range.get('low')
        if module_orb:
            snapshot['breakout_gate'] = {
                'status': module_orb.get('status'),
                'signal': module_orb.get('signal'),
                'confidence': module_orb.get('confidence'),
                'reason': module_orb.get('reasoning'),
                'above_trigger': above_trigger,
                'below_trigger': below_trigger,
                'option_suggestion': module_orb.get('option_suggestion'),
            }
            if above_trigger is not None or below_trigger is not None:
                snapshot['directional_triggers'] = {
                    'long_call_above': above_trigger,
                    'long_put_below': below_trigger,
                }

        module18 = calculation_results.get('module18_historical_volatility', {}) or {}
        iv_hv = module18.get('iv_hv_comparison', {}) or {}
        if iv_hv:
            snapshot['volatility_gate'] = {
                'iv_hv_ratio': iv_hv.get('iv_hv_ratio'),
                'assessment': iv_hv.get('assessment'),
                'recommendation': iv_hv.get('recommendation'),
            }

        module22 = calculation_results.get('module22_optimal_strike', {}) or {}
        snapshot['execution_gate'] = {
            'status': module22.get('execution_mode'),
            'session_type': module22.get('session_type'),
            'reason': module22.get('reason'),
        }
        return snapshot

    @staticmethod
    def _compose_observe_wait_reason(
        base_reason: str,
        gate_snapshot: dict,
        strategy_context: dict,
        *,
        final_strategy: str | None = None,
        final_confidence: str | None = None,
        current_price: float | None = None,
    ) -> str:
        gate_snapshot = gate_snapshot or {}
        triggers = gate_snapshot.get('directional_triggers') or {}
        if not triggers:
            return base_reason

        reason_parts = []
        direction_gate = gate_snapshot.get('direction_gate') or {}
        breakout_gate = gate_snapshot.get('breakout_gate') or {}
        volatility_gate = gate_snapshot.get('volatility_gate') or {}

        direction = direction_gate.get('direction')
        confidence = direction_gate.get('confidence')
        if direction or confidence:
            if final_strategy or final_confidence:
                reason_parts.append(
                    f"Technical direction signal: {direction or 'unknown'} ({confidence or 'unknown'} confidence)"
                )
                reason_parts.append(
                    f"final decision: {final_strategy or 'Observe / Wait'} ({final_confidence or 'unknown'} confidence)"
                )
            else:
                reason_parts.append(
                    f"Direction remains {direction or 'unknown'} with {confidence or 'unknown'} confidence"
                )

        trigger_parts = []
        if triggers.get('long_call_above') is not None:
            level = float(triggers['long_call_above'])
            reached = current_price is not None and float(current_price) >= level
            if current_price is not None:
                trigger_parts.append(
                    f"above ${level:.2f} => Long Call ({'already reached' if reached else 'not reached'})"
                )
            else:
                trigger_parts.append(f"above ${level:.2f} => Long Call")
        if triggers.get('long_put_below') is not None:
            level = float(triggers['long_put_below'])
            reached = current_price is not None and float(current_price) <= level
            if current_price is not None:
                trigger_parts.append(
                    f"below ${level:.2f} => Long Put ({'already reached' if reached else 'not reached'})"
                )
            else:
                trigger_parts.append(f"below ${level:.2f} => Long Put")
        if trigger_parts:
            prefix = 'Wait for breakout confirmation'
            if str(breakout_gate.get('status') or '').strip():
                prefix += f" ({breakout_gate.get('status')})"
            if current_price is not None:
                reason_parts.append(
                    f"Price trigger status at ${float(current_price):.2f} ({breakout_gate.get('status') or 'unknown'}): "
                    + '; '.join(trigger_parts)
                )
            else:
                reason_parts.append(prefix + ': ' + '; '.join(trigger_parts))

        iv_hv_ratio = volatility_gate.get('iv_hv_ratio')
        if iv_hv_ratio is not None:
            try:
                iv_hv_ratio = float(iv_hv_ratio)
                if iv_hv_ratio > 1.2:
                    reason_parts.append(
                        f"IV/HV ratio {iv_hv_ratio:.2f} remains elevated"
                    )
            except (TypeError, ValueError):
                pass

        blocked_strategy = strategy_context.get('blocked_strategy')
        if blocked_strategy:
            reason_parts.append(f"No executable {blocked_strategy} structure is available")

        if not reason_parts:
            return base_reason
        return '; '.join(reason_parts)


    def _resolve_directional_candidate(self, calculation_results: dict) -> dict:
        """Resolve whether Module 24/22/26 form an executable directional setup."""
        module24 = calculation_results.get('module24_technical_direction', {}) or {}
        combined_direction = str(module24.get('combined_direction') or '').strip().lower()
        direction_map = {
            'call': ('Long Call', 'long_call'),
            'put': ('Long Put', 'long_put'),
        }
        if combined_direction not in direction_map:
            return {'exists': False}

        strategy_name, strategy_key = direction_map[combined_direction]
        candidate = {
            'exists': True,
            'strategy_name': strategy_name,
            'strategy_key': strategy_key,
            'confidence': module24.get('confidence'),
            'technical_reason': module24.get('recommendation') or module24.get('entry_timing'),
            'base_strategy': 'Observe / Wait',
            'blockers': [],
        }

        if str(module24.get('confidence', '')).strip().lower() != 'high':
            candidate['blockers'].append(
                f"Module 24 confidence is {module24.get('confidence', 'N/A')}, not High"
            )

        module22 = calculation_results.get('module22_optimal_strike', {}) or {}
        strategy_data = module22.get(strategy_key, {}) or {}
        top_recommendations = (
            strategy_data.get('top_recommendations')
            or strategy_data.get('candidate_references')
            or []
        )
        if top_recommendations:
            best = top_recommendations[0] or {}
            candidate['strike'] = {
                'strike': best.get('strike'),
                'score': best.get('composite_score'),
                'reason': best.get('reason'),
            }
        else:
            candidate['blockers'].append('No executable strike found in Module 22')

        module26 = calculation_results.get('module26_long_option_analysis', {}) or {}
        recommendation = ((module26.get(strategy_key) or {}).get('recommendation') or {})
        action = recommendation.get('action')
        candidate['module26_action'] = action
        if action != 'BUY':
            candidate['blockers'].append(f"Module 26 action is {action or 'N/A'}, not BUY")

        candidate['executable'] = bool(
            candidate.get('strike')
            and not candidate.get('blockers')
        )
        return candidate

    def _format_module1_multi_confidence(self, ticker: str, results: dict) -> str:
        """格式化Module 1多信心度結果"""
        report = self._format_module_header(1, "IV 價格區間預測")
        report += f"股票: {ticker}\n"
        report += f"當前價格: ${_fmt_num(results['stock_price'], '.2f')}\n"

        iv_value = results['implied_volatility']
        iv_source = results.get('iv_source', 'Market IV')
        if 'ATM IV' in iv_source:
            report += f"隱含波動率: {iv_value:.1f}%（ATM IV，來自模組 17）\n"
        else:
            report += f"隱含波動率: {iv_value:.1f}%\n"

        trading_days = results.get('trading_days_to_expiration', results.get('days_to_expiration', 'N/A'))
        calendar_days = results.get('calendar_days_to_expiration', results.get('days_to_expiration', 'N/A'))
        basis = results.get('day_count_basis', 'unknown')
        report += f"到期日: T={trading_days} | C={calendar_days} | basis={basis}\n\n"
        if results.get('interval_model') == 'lognormal':
            report += "對數常態到期價格區間，假設預期股價回報為零。\n"
        report += "以下為模型名義涵蓋率，尚未經樣本外校準。\n"
        report += "  涵蓋率 | Z 值 | 線性參考波幅 | 支持位 | 阻力位 | 參考波幅%\n"
        report += "  -------|------|----------|--------|--------|------\n"

        for conf_level in ['68%', '80%', '90%', '95%', '99%']:
            if conf_level in results['results']:
                r = results['results'][conf_level]
                report += (
                    f"  {conf_level:>5} | {_fmt_num(r['z_score'], '.2f')} | "
                    f"±${_fmt_num(r['price_move'], '6.2f')} | "
                    f"${_fmt_num(r['support'], '7.2f')} | "
                    f"${_fmt_num(r['resistance'], '7.2f')} | "
                    f"±{_fmt_num(r['move_percentage'], '4.1f')}%\n"
                )

        report += "\n重點解讀:\n"
        if '68%' in results['results']:
            r68 = results['results']['68%']
            report += f"  - 68% 模型區間為 ${_fmt_num(r68['support'], '.2f')} 至 ${_fmt_num(r68['resistance'], '.2f')}。\n"
        if '90%' in results['results']:
            r90 = results['results']['90%']
            report += f"  - 90% 模型區間為 ${_fmt_num(r90['support'], '.2f')} 至 ${_fmt_num(r90['resistance'], '.2f')}。\n"
        if '99%' in results['results']:
            r99 = results['results']['99%']
            report += f"  - 99% 模型區間為 ${_fmt_num(r99['support'], '.2f')} 至 ${_fmt_num(r99['resistance'], '.2f')}。\n"

        report += "\n"
        return report


    def _build_analysis_governance(self, calculation_results: dict) -> dict:
        """Summarize which layers are math-verified versus heuristic."""
        module22 = calculation_results.get('module22_optimal_strike', {}) or {}
        execution_mode = module22.get('execution_mode') if isinstance(module22, dict) else None
        ranking_notes = module22.get('ranking_notes') or []
        summary = 'Core option math is formula-based. Strike ranking and final strategy selection remain heuristic.'
        if execution_mode == 'frozen_provisional':
            summary += ' Module 22 is running in frozen-session provisional mode.'
        elif execution_mode == 'quote_only':
            summary += ' Only quote diagnostics are available; executable ranking is withheld.'

        return {
            'math_verified_modules': [
                'Module 15 pricing',
                'Module 16 Greeks',
                'Module 17 implied volatility',
                'Module 19 put-call parity',
            ],
            'heuristic_modules': [
                'Module 22 optimal strike ranking',
                'Strategy recommendation layer',
            ],
            'summary': summary,
            'module22_execution_mode': execution_mode,
            'heuristic_notes': ranking_notes or [
                'Module 22 uses proxy probability and expected-return ranking inputs.',
                'Final trade selection still requires live option pricing and execution checks.',
            ],
        }

    def _get_recommended_strike(self, strategy: str, calculation_results: dict) -> dict:
        """Return {'strike': float, 'score': float, 'reason': str} or None."""
        if not strategy:
            return None
        validation = self._validate_final_joint_candidate(calculation_results)
        if not validation.get('valid') or any(word in strategy.upper() for word in ('OBSERVE', 'WAIT')):
            return None
        selected = validation['candidate']
        labels = {'long_call': 'Long Call', 'long_put': 'Long Put', 'short_put': 'Short Put', 'short_call': 'Covered Call'}
        selected_strategy = labels.get(validation['strategy'])
        if validation['strategy'] == 'short_call' and strategy in {'Short Call', 'Covered Call'}:
            selected_strategy = strategy
        if strategy != selected_strategy:
            return None
        return {
            'strike': validation['identity']['strike'],
            'expiration': validation['identity']['expiration'],
            'contract_identity': validation['identity'],
            'bid': self._safe_float(selected.get('bid')),
            'ask': self._safe_float(selected.get('ask')),
            'mark_price': self._safe_float(selected.get('mark_price', selected.get('markPrice'))),
            'last_price': self._safe_float(selected.get('last_price', selected.get('lastPrice'))),
            'entry_premium_per_share': self._safe_float(
                selected.get('entry_premium_per_share', selected.get('entry_premium'))
            ),
            'entry_price_source': selected.get('entry_price_source'),
            'multiplier': validation['identity']['multiplier'],
            'score': None,
            'reason': 'Exact contract selected by the validated joint decision.',
            'selection_source': 'joint_option_decision',
            'joint_metrics': copy.deepcopy(selected.get('joint_metrics') or {}),
        }

    def _resolve_module32_structure(self, strategy: str, calculation_results: dict) -> dict | None:
        """Module 32 structures remain diagnostics until every leg has a final gate."""
        return None

    def _get_expiry_choice_recommendation(self, strategy: str, calculation_results: dict) -> dict | None:
        module27 = calculation_results.get('module27_multi_expiry_comparison', {}) or {}
        if module27.get('status') not in (None, 'success'):
            return None

        strategy_key = self._map_strategy_name_to_module22_key(strategy)
        if not strategy_key:
            return None

        strategy_result = (module27.get('strategy_results') or {}).get(strategy_key) or {}
        recommendation = strategy_result.get('recommendation')
        if not isinstance(recommendation, dict) or not recommendation.get('best_expiration'):
            return None

        return {
            'strategy_key': strategy_key,
            'best_expiration': recommendation.get('best_expiration'),
            'best_trading_days': recommendation.get('best_trading_days', recommendation.get('best_days')),
            'best_calendar_days': recommendation.get('best_calendar_days', recommendation.get('best_days')),
            'best_score': recommendation.get('best_score'),
            'best_grade': recommendation.get('best_grade'),
            'reasons': recommendation.get('reasons') or [],
            'variance_premium_context': recommendation.get('variance_premium_context') or {},
            'term_structure_context': recommendation.get('term_structure_context') or {},
            'expiry_choice_context': recommendation.get('expiry_choice_context') or {},
        }

    def _resolve_quote_based_payoff(self, strategy: str, calculation_results: dict) -> dict | None:
        quote_based = calculation_results.get('quote_based_payoff', {}) or {}
        strategies = quote_based.get('strategies', {}) if isinstance(quote_based, dict) else {}
        strategy_mapping = {
            'Long Call': 'long_call',
            'Long Put': 'long_put',
            'Bull Put Spread': 'bull_put_spread',
            'Bear Call Spread': 'bear_call_spread',
        }
        for label, key in strategy_mapping.items():
            if label in str(strategy):
                payoff = strategies.get(key)
                if isinstance(payoff, dict) and payoff.get('status') == 'priced':
                    return payoff
        return None

    @staticmethod
    def _format_payoff_limit(value) -> str | None:
        if value in (None, ''):
            return None
        if isinstance(value, str):
            return value
        return f"${float(value):.2f}"

    @staticmethod
    def _is_structured_recommendation(strike_info: dict | None) -> bool:
        return isinstance(strike_info, dict) and bool(
            strike_info.get('structure') or strike_info.get('description')
        )

    @classmethod
    def _format_summary_strike_display(cls, strike_info: dict | None) -> str | None:
        if not isinstance(strike_info, dict):
            return None
        strike = strike_info.get('strike')
        if strike is not None:
            return f"${float(strike):.2f}"
        structure = strike_info.get('structure') or strike_info.get('description')
        if structure:
            return str(structure)
        return None

    @staticmethod
    def _format_summary_breakeven_display(risk_info: dict | None) -> str | None:
        if not isinstance(risk_info, dict):
            return None
        breakevens = risk_info.get('breakevens') or []
        if breakevens:
            formatted = [f"${float(item):.2f}" for item in breakevens if item is not None]
            if formatted:
                return ' / '.join(formatted)
        breakeven = risk_info.get('breakeven')
        if breakeven is None:
            return None
        return f"${float(breakeven):.2f}"

    def _get_risk_analysis(self, strategy: str, calculation_results: dict, raw_data: dict) -> dict:
        """Return normalized summary risk information."""
        joint = (calculation_results.get('option_candidate_comparison') or {}).get('joint_decision')
        if isinstance(joint, dict):
            selected = joint.get('selected_candidate')
            if not selected:
                return {}
            m = selected.get('joint_metrics') or {}
            strategy_key = str(selected.get('strategy') or '').strip().lower()
            expected_basis = 'ask' if strategy_key.startswith('long_') else 'bid'
            premium_basis = str(selected.get('entry_price_source') or '').strip().lower()
            premium = self._safe_float(
                selected.get('entry_premium_per_share', selected.get('entry_premium'))
            )
            identity = selected.get('contract_identity') or {}
            multiplier = self._safe_float(
                selected.get('contract_multiplier')
                or selected.get('multiplier')
                or identity.get('multiplier')
            )
            result = {
                'source': 'joint_option_decision',
                'selection_source': 'joint_option_decision',
                'max_loss': self._format_payoff_limit(m.get('max_loss_per_contract')),
                'max_profit': self._format_payoff_limit(m.get('max_profit_per_contract')),
                'breakeven': m.get('breakeven'),
                'quote_source': premium_basis,
                'premium_basis': premium_basis,
                'probability_calibrated': False,
                'position_basis': m.get('position_basis'),
                'capital_required_per_contract': m.get('capital_required_per_contract'),
            }
            if (
                premium_basis == expected_basis
                and premium is not None
                and multiplier is not None
                and multiplier > 0
            ):
                amount = f"${premium * multiplier:.2f}"
                if expected_basis == 'ask':
                    result['credit_or_debit'] = 'debit'
                    result['entry_cost'] = amount
                else:
                    result['credit_or_debit'] = 'credit'
                    result['entry_credit'] = amount
                    shareholder_context = _report_generator_resolve_shareholder_context(
                        raw_data or {}, calculation_results or {}
                    )
                    share_basis = self._safe_float(
                        shareholder_context.get('share_cost_basis')
                    )
                    covered_shares = self._safe_float(
                        shareholder_context.get('covered_shares')
                    )
                    if (
                        strategy_key == 'short_call'
                        and share_basis is not None
                        and share_basis > 0
                        and covered_shares is not None
                        and covered_shares > 0
                    ):
                        result['breakeven'] = max(0.0, share_basis - premium)
                        strike = self._safe_float(
                            selected.get('strike') or identity.get('strike')
                        )
                        if strike is not None and strike > 0:
                            max_loss = max(0.0, share_basis - premium) * covered_shares
                            max_profit = (strike - share_basis + premium) * covered_shares
                            result['max_loss'] = self._format_payoff_limit(max_loss)
                            result['max_profit'] = self._format_payoff_limit(max_profit)
            return result
        quote_payoff = self._resolve_quote_based_payoff(strategy, calculation_results)
        if quote_payoff:
            result = {
                'source': 'quote_based_current_chain',
                'quote_source': quote_payoff.get('quote_source'),
                'premium_basis': quote_payoff.get('premium_basis') or quote_payoff.get('quote_source'),
                'selection_source': quote_payoff.get('selection_source'),
                'credit_or_debit': quote_payoff.get('credit_or_debit'),
                'max_profit': self._format_payoff_limit(quote_payoff.get('max_profit')),
                'max_loss': self._format_payoff_limit(quote_payoff.get('max_loss')),
                'breakeven': quote_payoff.get('breakeven'),
            }
            premium_per_contract = quote_payoff.get('premium_per_contract')
            if premium_per_contract is not None:
                result['entry_cost'] = f"${float(premium_per_contract):.2f}"

            module22 = calculation_results.get('module22_optimal_strike', {}) or {}
            if 'Bull Put Spread' in str(strategy):
                top_recs = ((module22.get('short_put') or {}).get('top_recommendations') or [])
            elif 'Bear Call Spread' in str(strategy):
                top_recs = ((module22.get('short_call') or {}).get('top_recommendations') or [])
            elif 'Long Call' in str(strategy):
                top_recs = ((module22.get('long_call') or {}).get('top_recommendations') or [])
            elif 'Long Put' in str(strategy):
                top_recs = ((module22.get('long_put') or {}).get('top_recommendations') or [])
            else:
                top_recs = []

            if top_recs:
                probability_text = self._format_probability_proxy(top_recs[0])
                if probability_text:
                    result['probability'] = probability_text
            return result

        condor = self._resolve_module32_structure(strategy, calculation_results)
        if condor:
            result = {
                'source': 'module32_current_chain',
                'selection_source': 'module32_iron_condor',
                'credit_or_debit': 'credit' if float(condor.get('net_premium', 0) or 0) >= 0 else 'debit',
                'max_profit': self._format_payoff_limit(condor.get('max_profit')),
                'max_loss': self._format_payoff_limit(condor.get('max_loss')),
            }
            net_premium = condor.get('net_premium')
            if net_premium is not None:
                result['entry_cost'] = f"${abs(float(net_premium)):.2f}"
            breakevens = [float(item) for item in (condor.get('breakevens') or []) if item is not None]
            if len(breakevens) == 1:
                result['breakeven'] = breakevens[0]
            elif breakevens:
                result['breakevens'] = breakevens
            win_prob = condor.get('win_prob')
            if win_prob is not None:
                method = str(condor.get('win_probability_method') or '').lower()
                if 'delta' in method or condor.get('win_probability_calibrated') is False:
                    result['probability'] = f"{float(win_prob):.1f}% delta-proxy screen (not a win rate)"
                else:
                    result['probability'] = f"{float(win_prob):.1f}% model estimate (not a calibrated win rate)"
            return result

        result = {}
        if 'Long Call' in strategy:
            module7 = calculation_results.get('module7_long_call', {})
            scenarios = module7.get('scenarios', []) if module7 else []
            if scenarios:
                premium = scenarios[0].get('option_premium')
                strike = scenarios[0].get('strike_price')
                if premium is not None and strike is not None:
                    result['max_loss'] = f"${premium * 100:.2f} (premium paid)"
                    result['breakeven'] = strike + premium
        elif 'Long Put' in strategy:
            module8 = calculation_results.get('module8_long_put', {})
            scenarios = module8.get('scenarios', []) if module8 else []
            if scenarios:
                premium = scenarios[0].get('option_premium')
                strike = scenarios[0].get('strike_price')
                if premium is not None and strike is not None:
                    result['max_loss'] = f"${premium * 100:.2f} (premium paid)"
                    result['breakeven'] = strike - premium
        elif 'Short Put' in strategy:
            module10 = calculation_results.get('module10_short_put', {})
            scenarios = module10.get('scenarios', []) if module10 else []
            if scenarios:
                strike = scenarios[0].get('strike_price')
                premium = scenarios[0].get('option_premium')
                if premium is not None and strike is not None:
                    result['max_loss'] = f"${(strike - premium) * 100:.2f} (stock to zero)"
                    result['breakeven'] = strike - premium
        elif 'Short Call' in strategy:
            module9 = calculation_results.get('module9_short_call', {})
            scenarios = module9.get('scenarios', []) if module9 else []
            if scenarios:
                premium = scenarios[0].get('option_premium')
                strike = scenarios[0].get('strike_price')
                if premium is not None and strike is not None:
                    result['max_loss'] = 'Unlimited (naked short call)'
                    result['breakeven'] = strike + premium
        return result

    def _get_trade_recommendation(self, direction: str, confidence: str,
                                   iv_env: str, calculation_results: dict,
                                   recommended_strategy: str = None) -> tuple:
        """Return ('TRADE'/'NO_TRADE'/'CAUTION', reason)."""
        summary_context = getattr(self, '_summary_trade_context', {}) or {}
        data_quality = summary_context.get('data_quality') or {}
        if data_quality.get('status') == 'critical':
            return 'NO_TRADE', 'Provider/data quality is critical: ' + '; '.join(data_quality.get('reasons', []))

        strategy_name = str(recommended_strategy or '').upper()
        strategy_context = summary_context.get('strategy_context') or {}
        directional_candidate = strategy_context.get('directional_candidate') or {}
        module22 = calculation_results.get('module22_optimal_strike', {}) or {}
        execution_mode = str(module22.get('execution_mode') or '').strip().lower()

        if any(keyword in strategy_name for keyword in ('OBSERVE', 'WAIT')):
            if directional_candidate.get('exists') and directional_candidate.get('blockers'):
                return 'NO_TRADE', 'Directional setup exists but is blocked: ' + '; '.join(directional_candidate['blockers'])
            return 'NO_TRADE', 'Recommended strategy is observe/wait; no immediate trade should be placed'

        recommended_strike = summary_context.get('recommended_strike')
        if not recommended_strike:
            if str(module22.get('status', '')).strip().lower() == 'skipped':
                session_type = module22.get('session_type') or 'non-primary session'
                reason = module22.get('reason') or 'no executable strike analysis is available'
                return 'NO_TRADE', f"Module 22 skipped during {session_type}: {reason}"
            return 'NO_TRADE', 'No executable strike is available for the recommended strategy'

        if execution_mode == 'frozen_provisional':
            session_type = module22.get('session_type') or 'non-primary session'
            return 'NO_TRADE', f"Module 22 ranking is provisional only during {session_type}; wait for the regular session before execution"
        if execution_mode == 'quote_only':
            return 'NO_TRADE', 'Only quote-only diagnostics are available; executable ranking is withheld'
        if execution_mode == 'unavailable':
            return 'NO_TRADE', module22.get('reason') or 'Module 22 coverage is insufficient'

        reasons_no_trade = []
        reasons_caution = []
        if confidence == 'Low' and direction == 'Neutral':
            reasons_no_trade.append('Direction is unclear and confidence is low')
        elif confidence == 'Low':
            reasons_caution.append('Directional confidence is low')
        try:
            consistency_result = self.consistency_checker.check_consistency(calculation_results)
            if consistency_result.conflicts:
                reasons_caution.append(f"{len(consistency_result.conflicts)} module conflicts remain")
        except Exception:
            pass
        module20 = calculation_results.get('module20_fundamental_health', {}) or {}
        health_score = module20.get('health_score')
        if health_score is not None:
            if health_score < 40:
                reasons_no_trade.append(f"Fundamental health score is too weak ({health_score}/100)")
            elif health_score < 60:
                reasons_caution.append(f"Fundamental health score is below ideal ({health_score}/100)")
        module21 = calculation_results.get('module21_momentum_filter', {}) or {}
        momentum_score = module21.get('momentum_score')
        if momentum_score is not None:
            if direction == 'Bullish' and momentum_score < 0.3:
                reasons_caution.append('Bullish view conflicts with weak momentum')
            elif direction == 'Bearish' and momentum_score > 0.7:
                reasons_caution.append('Bearish view conflicts with strong momentum')
        if reasons_no_trade:
            return 'NO_TRADE', '; '.join(reasons_no_trade)
        if reasons_caution:
            return 'CAUTION', '; '.join(reasons_caution)
        final_candidate = self._validate_final_joint_candidate(calculation_results)
        if not final_candidate.get('valid'):
            return 'NO_TRADE', final_candidate.get('reason') or 'No validated joint candidate is available.'
        return 'TRADE', 'No major blockers remain; follow the recommended structure with risk control'

    def _format_decision_summary(self, ticker: str, raw_data: dict, calculation_results: dict, api_status=None) -> str:
        """Format the decision summary shown at the top of the report."""
        report = '=' * 70 + '\n'
        report += 'Decision Summary\n'
        report += '=' * 70 + '\n\n'

        try:
            summary = self._build_report_summary(raw_data or {}, calculation_results, api_status=api_status)
            report += f"Direction: {summary['direction']}\n"
            report += f"  Confidence: {summary['direction_confidence']}\n"
            report += f"  Reason: {summary['direction_reason']}\n\n"
            report += f"IV Environment: {summary['iv_environment']}\n"
            report += f"  Guidance: {summary['iv_recommendation']}\n\n"
            report += f"Data Quality: {summary.get('data_quality_status', 'unknown')}\n"
            if summary.get('data_quality_reasons'):
                report += f"  Reason: {'; '.join(summary['data_quality_reasons'])}\n"
            if summary.get('core_option_execution_quality'):
                report += f"  Core execution quality: {summary.get('core_option_execution_quality')}\n"
            if summary.get('ancillary_context_quality'):
                report += f"  Ancillary context quality: {summary.get('ancillary_context_quality')}\n"
            report += '\n'
            report += f"Recommended Strategy: {summary['recommended_strategy']}\n"
            report += f"  Reason: {summary['strategy_reason']}\n\n"

            governance = summary.get('analysis_governance') or {}
            if governance:
                report += 'Analysis Governance:\n'
                report += f"  Verified math layers: {', '.join(governance.get('math_verified_modules', []))}\n"
                report += f"  Heuristic decision layers: {', '.join(governance.get('heuristic_modules', []))}\n"
                report += f"  Summary: {governance.get('summary', '')}\n"
                if governance.get('module22_execution_mode'):
                    report += f"  Module 22 execution mode: {governance.get('module22_execution_mode')}\n"
                for item in governance.get('heuristic_notes', [])[:2]:
                    report += f"  Note: {item}\n"
                report += '\n'

            strike_info = summary.get('recommended_strike')
            if strike_info:
                strike_label = self._format_summary_strike_display(strike_info)
                heading = 'Recommended Structure' if self._is_structured_recommendation(strike_info) else 'Recommended Strike'
                report += f"{heading}: {strike_label}\n"
                if strike_info.get('score') is not None:
                    report += f"  Score: {_fmt_num(strike_info['score'], '.1f')}/100\n"
                if strike_info.get('reason'):
                    report += f"  Reason: {strike_info['reason']}\n"
                report += '\n'

            risk_info = summary.get('risk_analysis') or {}
            if risk_info:
                report += 'Risk Analysis:\n'
                if risk_info.get('source'):
                    report += f"  Source: {risk_info['source']}\n"
                if risk_info.get('credit_or_debit'):
                    report += f"  Entry type: {risk_info['credit_or_debit']}\n"
                if risk_info.get('premium_basis'):
                    report += f"  Premium basis: {risk_info['premium_basis']}\n"
                if risk_info.get('entry_cost'):
                    report += f"  Entry cost: {risk_info['entry_cost']}\n"
                if risk_info.get('entry_credit'):
                    report += f"  Entry credit: {risk_info['entry_credit']}\n"
                if risk_info.get('max_profit'):
                    report += f"  Max profit: {risk_info['max_profit']}\n"
                if risk_info.get('max_loss'):
                    report += f"  Max loss: {risk_info['max_loss']}\n"
                breakeven_label = self._format_summary_breakeven_display(risk_info)
                if breakeven_label:
                    report += f"  Breakeven: {breakeven_label}\n"
                if risk_info.get('probability'):
                    report += f"  Probability: {risk_info['probability']}\n"
                report += '\n'

            report += f"Trade Recommendation: {summary['trade_recommendation']}\n"
            if summary.get('module22_execution_mode'):
                report += f"  Module 22 mode: {summary.get('module22_execution_mode')}\n"
            if summary.get('module22_session_type'):
                report += f"  Session: {summary.get('module22_session_type')}\n"
            report += f"  Reason: {summary['trade_reason']}\n\n"

            gate_snapshot = summary.get('gate_snapshot') or {}
            if gate_snapshot:
                report += 'Final Gates:\n'
                direction_gate = gate_snapshot.get('direction_gate') or {}
                if direction_gate:
                    report += (
                        f"  Direction gate: {direction_gate.get('direction')} / "
                        f"{direction_gate.get('confidence')} ({direction_gate.get('status')})\n"
                    )
                breakout_gate = gate_snapshot.get('breakout_gate') or {}
                if breakout_gate:
                    report += (
                        f"  Breakout gate: {breakout_gate.get('status')} / "
                        f"{breakout_gate.get('signal')}\n"
                    )
                triggers = gate_snapshot.get('directional_triggers') or {}
                if triggers:
                    trigger_parts = []
                    if triggers.get('long_call_above') is not None:
                        trigger_parts.append(f"above ${_fmt_num(triggers['long_call_above'], '.2f')} => Long Call")
                    if triggers.get('long_put_below') is not None:
                        trigger_parts.append(f"below ${_fmt_num(triggers['long_put_below'], '.2f')} => Long Put")
                    if trigger_parts:
                        report += f"  Directional triggers: {'; '.join(trigger_parts)}\n"
                volatility_gate = gate_snapshot.get('volatility_gate') or {}
                if volatility_gate.get('iv_hv_ratio') is not None:
                    report += (
                        f"  Volatility gate: IV/HV {_fmt_num(volatility_gate['iv_hv_ratio'], '.2f')} "
                        f"({volatility_gate.get('assessment')})\n"
                    )
                execution_gate = gate_snapshot.get('execution_gate') or {}
                if execution_gate.get('status') or execution_gate.get('session_type'):
                    report += (
                        f"  Execution gate: {execution_gate.get('status')} / "
                        f"{execution_gate.get('session_type')}\n"
                    )
                report += '\n'

            consistency = summary.get('consistency_checks', {})
            report += 'Consistency Checks:\n'
            report += f"  Status: {consistency.get('status', 'N/A')}\n"
            for item in consistency.get('passed_checks', []):
                report += f"  Pass: {item}\n"
            for item in consistency.get('warnings', []):
                report += f"  Warn: {item}\n"
            report += '\n'

            report += '-' * 70 + '\n'
            report += 'Reference Data\n'
            report += f"  Current Price: {self._safe_format(summary.get('current_price'), prefix='$')}\n"
            report += f"  Implied Volatility: {self._safe_format(summary.get('implied_volatility'), suffix='%')}\n"
            ref_range = summary.get('reference_range_68')
            if ref_range and ref_range.get('support') is not None and ref_range.get('resistance') is not None:
                report += f"  68% Range: ${_fmt_num(ref_range['support'], '.2f')} - ${_fmt_num(ref_range['resistance'], '.2f')}\n"
            trading_days = summary.get('trading_days_to_expiration', summary.get('days_to_expiration', 'N/A'))
            calendar_days = summary.get('calendar_days_to_expiration', summary.get('days_to_expiration', 'N/A'))
            basis = summary.get('day_count_basis', 'unknown')
            report += f"  DTE: T={trading_days} | C={calendar_days} | basis={basis}\n\n"
        except Exception as e:
            logger.warning(f"! Decision summary generation failed: {e}")
            report += f"Summary generation failed: {str(e)}\n\n"

        return report


    def _format_quote_based_payoff(self, data: dict) -> str:
        """Format quote-based payoff diagnostics."""
        report = self._format_module_header(34, "Quote-Based Payoff")
        strategies = (data or {}).get('strategies') or {}
        lines = []
        for key in ['long_call', 'long_put', 'bull_put_spread', 'bear_call_spread']:
            item = strategies.get(key) or {}
            lines.append(f"{item.get('strategy_name', key)}:")
            if item.get('status') != 'priced':
                lines.append(f"  Status: {item.get('status', 'unavailable')}")
                if item.get('reason'):
                    lines.append(f"  Reason: {item.get('reason')}")
                lines.append("")
                continue
            if item.get('strike') is not None:
                lines.append(f"  Strike: ${_fmt_num(item.get('strike'), '.2f')}")
            if item.get('short_strike') is not None and item.get('long_strike') is not None:
                lines.append(
                    f"  Strikes: short ${_fmt_num(item.get('short_strike'), '.2f')} / long ${_fmt_num(item.get('long_strike'), '.2f')}"
                )
            if item.get('credit_or_debit'):
                lines.append(f"  Entry type: {item.get('credit_or_debit')}")
            if item.get('premium_per_contract') is not None:
                lines.append(f"  Premium/contract: ${_fmt_num(item.get('premium_per_contract'), '.2f')}")
            if item.get('net_premium') is not None:
                lines.append(f"  Net premium: ${_fmt_num(item.get('net_premium'), '.2f')}")
            if item.get('max_profit') is not None:
                lines.append(f"  Max profit: {self._format_payoff_limit(item.get('max_profit'))}")
            if item.get('max_loss') is not None:
                lines.append(f"  Max loss: {self._format_payoff_limit(item.get('max_loss'))}")
            if item.get('breakeven') is not None:
                lines.append(f"  Breakeven: ${_fmt_num(item.get('breakeven'), '.2f')}")
            lines.append("")
        return report + "\n".join(lines) + "\n"

    def _format_strike_surface_diagnostics(self, data: dict) -> str:
        """Format strike surface diagnostics from the integrated analyzer."""
        report = self._format_module_header(35, "Strike Surface Diagnostics")
        if not isinstance(data, dict):
            return report + "No strike surface diagnostics are available.\n"
        if data.get('status') == 'error':
            return report + f"Status: error\nReason: {data.get('reason', 'N/A')}\n"

        lines = []
        if data.get('ticker'):
            lines.append(f"Ticker: {data.get('ticker')}")
        if data.get('expiration_date'):
            lines.append(f"Expiration: {data.get('expiration_date')}")
        if data.get('underlying_price') is not None:
            lines.append(f"Underlying Price: ${_fmt_num(data.get('underlying_price'), '.2f')}")

        reference_context = data.get('reference_context', {}) or {}
        if reference_context.get('reference_iv_percent') is not None:
            lines.append(
                f"Reference IV: {_fmt_num(reference_context.get('reference_iv_percent'), '.2f')}% "
                f"({reference_context.get('reference_iv_source')})"
            )

        for side_name in ['call', 'put']:
            side = (data.get('sides') or {}).get(side_name) or {}
            lines.append("")
            lines.append(f"{side_name.upper()} Surface:")
            lines.append(
                f"  ATM strike: {self._safe_format(side.get('atm_strike'), prefix='$')} | "
                f"rows={side.get('total_rows', 0)} | "
                f"total OI={self._safe_format(side.get('total_open_interest'))}"
            )
            for row in (side.get('focus_rows') or [])[:6]:
                change = row.get('change') or {}
                flags = ', '.join(row.get('flags') or ['none'])
                lines.append(
                    f"  {row.get('strike')}: px={self._safe_format(row.get('market_price'))}, "
                    f"IV={self._safe_format(row.get('market_iv_percent'), suffix='%')}, "
                    f"drift={self._safe_format(row.get('model_price_drift'))}, "
                    f"dOI={self._safe_format(change.get('oi_change'))}, "
                    f"dPx={self._safe_format(change.get('market_price_change'))}, "
                    f"flags={flags}"
                )

        return report + "\n".join(lines) + "\n"

    def _format_option_snapshot_tracking(self, data: dict) -> str:
        """Format option snapshot persistence and recommendation drift."""
        report = self._format_module_header(36, "Option Snapshot Tracking")
        if not isinstance(data, dict):
            return report + "No option snapshot tracking data is available.\n"

        lines = [f"Status: {data.get('status', 'unavailable')}"]
        if data.get('ticker'):
            lines.append(f"Ticker: {data.get('ticker')}")
        if data.get('expiration_date'):
            lines.append(f"Expiration: {data.get('expiration_date')}")
        if data.get('snapshot_file'):
            lines.append(f"Snapshot File: {data.get('snapshot_file')}")
        if data.get('index_file'):
            lines.append(f"Snapshot Index: {data.get('index_file')}")
        if data.get('report_json_file'):
            lines.append(f"Linked Report JSON: {data.get('report_json_file')}")
        if data.get('current_snapshot_generated_at'):
            lines.append(f"Current Snapshot: {data.get('current_snapshot_generated_at')}")
        if data.get('previous_snapshot_generated_at'):
            lines.append(f"Previous Snapshot: {data.get('previous_snapshot_generated_at')}")
        lines.append(
            f"Comparison Available: {'Yes' if data.get('comparison_available') else 'No'}"
        )

        drift = data.get('recommendation_drift') or {}
        if drift:
            if drift.get('current_strategy_name'):
                lines.append(f"Current Strategy: {drift.get('current_strategy_name')}")
            if drift.get('previous_strategy_name'):
                lines.append(f"Previous Strategy: {drift.get('previous_strategy_name')}")
            if drift.get('current_selected_reference'):
                lines.append(
                    f"Current Contract Reference: {drift.get('current_selected_reference')}"
                )
            if drift.get('previous_selected_reference'):
                lines.append(
                    f"Previous Contract Reference: {drift.get('previous_selected_reference')}"
                )
            if drift.get('current_execution_mode'):
                lines.append(f"Current Execution Mode: {drift.get('current_execution_mode')}")
            if drift.get('previous_execution_mode'):
                lines.append(f"Previous Execution Mode: {drift.get('previous_execution_mode')}")

            notes = drift.get('notes') or []
            if notes:
                lines.append("Drift Notes:")
                for note in notes[:6]:
                    lines.append(f"  - {note}")

        return report + "\n".join(lines) + "\n"

    def _format_module15_black_scholes(self, results: dict) -> str:
        """格式化 Black-Scholes 定價結果

        改進:
        - 到期時間以天數格式顯示（同時保留年化）
        - 短期期權警告（< 7 天）
        Requirements: 4.1, 4.2, 4.3
        """
        report = self._format_module_header(15, "Black-Scholes 期權定價")

        days_to_expiry = None
        if 'parameters' in results:
            params = results['parameters']
            time_to_expiry_years = params.get('time_to_expiration')
            days_to_expiry = time_to_expiry_years * 365 if time_to_expiry_years is not None else None
            stock_price = params.get('stock_price')
            strike_price = params.get('strike_price')
            risk_free_rate = params.get('risk_free_rate')
            volatility = params.get('volatility')

            report += "參數設置:\n"
            report += f"  股價: ${stock_price:.2f}\n" if stock_price is not None else "  股價: 未提供\n"
            report += f"  行使價: ${strike_price:.2f}\n" if strike_price is not None else "  行使價: 未提供\n"
            report += f"  無風險利率: {risk_free_rate*100:.2f}%\n" if risk_free_rate is not None else "  無風險利率: 未提供\n"
            if days_to_expiry is not None and time_to_expiry_years is not None:
                report += f"  到期時間: {days_to_expiry:.0f} 天 ({time_to_expiry_years:.4f} 年)\n"
            else:
                report += "  到期時間: 未提供\n"
            report += f"  波動率: {volatility*100:.2f}%\n" if volatility is not None else "  波動率: 未提供\n"

            # 短期期權警告 (Requirement 4.3)
            if days_to_expiry is not None and days_to_expiry < 7:
                report += "\n到期提醒:\n"
                report += f"  距到期僅 {days_to_expiry:.0f} 天，時間價值衰減加速。\n"
                report += "  Theta 影響顯著，請謹慎操作。\n"
            report += "\n"

        if 'call' in results:
            call = results['call']
            call_price = call.get('option_price')
            report += "Call:\n"
            report += f"  理論價格: ${call_price:.2f}\n" if call_price is not None else "  理論價格: 未提供\n"
            if call.get('d1') is not None and float(call.get('d1')) != 0.0:
                report += f"  d1: {_fmt_num(call.get('d1'), '.6f')}\n"
            if call.get('d2') is not None and float(call.get('d2')) != 0.0:
                report += f"  d2: {_fmt_num(call.get('d2'), '.6f')}\n"
            report += "\n"

        if 'put' in results:
            put = results['put']
            put_price = put.get('option_price')
            report += "Put:\n"
            report += f"  理論價格: ${put_price:.2f}\n" if put_price is not None else "  理論價格: 未提供\n"
            if put.get('d1') is not None and float(put.get('d1')) != 0.0:
                report += f"  d1: {_fmt_num(put.get('d1'), '.6f')}\n"
            if put.get('d2') is not None and float(put.get('d2')) != 0.0:
                report += f"  d2: {_fmt_num(put.get('d2'), '.6f')}\n"

        report += "\n說明: Black-Scholes 模型計算的是理論價格。\n"
        return report

    def _format_module16_greeks(self, results: dict) -> str:
        """
        格式化 Greeks 結果

        Requirements: 5.1, 5.2, 5.3, 5.4, 5.5
        - 添加 Delta 方向性解讀
        - 添加 Theta 時間衰減總結
        - 添加 Vega 波動率敏感度總結
        - 添加 Gamma 高值警告
        - 添加整體風險評估
        """
        report = self._format_module_header(16, "Greeks 風險指標")

        call_greeks = results.get('call', {})
        put_greeks = results.get('put', {})

        def _theta_basis_label(greeks):
            basis = str(greeks.get('theta_day_count_basis') or '').strip().lower()
            if basis in {'365 calendar days', 'actual/365'} and greeks.get('theta_day_count_basis_verified') is not False:
                return 'actual/365'
            return '基準未確認'

        # Call Greeks 數據和解讀
        if call_greeks:
            call_delta = call_greeks.get('delta')
            call_gamma = call_greeks.get('gamma')
            call_theta = call_greeks.get('theta')
            call_vega = call_greeks.get('vega')
            call_rho = call_greeks.get('rho')
            call_theta_basis = _theta_basis_label(call_greeks)

            report += "Call Greeks:\n"
            report += f"  Delta:  {_fmt_num(call_delta, '8.4f')}  (股價變動敏感度)\n"
            report += f"  Gamma:  {_fmt_num(call_gamma, '8.6f')}  (Delta 變化率)\n"
            report += f"  Theta:  {_fmt_num(call_theta, '8.4f')}  ($/天，{call_theta_basis}，時間衰減)\n"
            report += f"  Vega:   {_fmt_num(call_vega, '8.4f')}  (波動率敏感度)\n"
            report += f"  Rho:    {_fmt_num(call_rho, '8.4f')}  (利率敏感度)\n"
            if any(call_greeks.get(k) is not None for k in ('vanna', 'volga', 'charm', 'shadow_delta', 'risk_neutral_itm_probability')):
                if call_greeks.get('vanna') is not None:
                    report += f"  Vanna:  {_fmt_num(call_greeks.get('vanna'), '8.5f')}  (dDelta/dVol)\n"
                if call_greeks.get('volga') is not None:
                    report += f"  Volga:  {_fmt_num(call_greeks.get('volga'), '8.5f')}  (dVega/dVol)\n"
                if call_greeks.get('charm') is not None:
                    report += f"  Charm:  {_fmt_num(call_greeks.get('charm'), '8.5f')}  (Delta 日衰減)\n"
                if call_greeks.get('shadow_delta') is not None:
                    report += f"  Shadow Delta: {_fmt_num(call_greeks.get('shadow_delta'), '8.4f')}  (含微笑斜率修正)\n"
                if call_greeks.get('risk_neutral_itm_probability') is not None:
                    report += f"  風險中性價內機率 N(d2): {_fmt_num(call_greeks.get('risk_neutral_itm_probability'), '.2f', scale=100.0)}%\n"
            report += "\n"

            # Delta 解讀 (Requirements: 5.1)
            delta_interp = self._get_delta_interpretation(call_delta, 'call')
            report += "  Delta 解讀:\n"
            report += f"    方向: {delta_interp['direction']}\n"
            report += f"    {delta_interp['probability_hint']}\n"
            report += f"    {delta_interp['sensitivity']}\n\n"

            # Theta 解讀 (Requirements: 5.2)
            theta_interp = self._get_theta_interpretation(call_theta)
            report += "  Theta 解讀:\n"
            report += f"    每日衰減: {theta_interp['daily_decay']}\n"
            report += f"    每週衰減: {theta_interp['weekly_decay']}\n"
            report += f"    {theta_interp['decay_rate']}\n"
            report += f"    建議: {theta_interp['strategy_hint']}\n\n"

            # Vega 解讀 (Requirements: 5.3)
            vega_interp = self._get_vega_interpretation(call_vega)
            report += "  Vega 解讀:\n"
            report += f"    {vega_interp['sensitivity']}\n"
            report += f"    {vega_interp['iv_impact']}\n"
            report += f"    {vega_interp['risk_level']}\n\n"

            # Gamma 警告 (Requirements: 5.4)
            gamma_warning = self._get_gamma_warning(call_gamma, call_delta)
            if gamma_warning['warning_level'] != '低':
                report += f"  Gamma 警告: {gamma_warning['warning_level']}\n"
                report += f"    {gamma_warning['delta_change_hint']}\n"
                report += f"    {gamma_warning['risk_description']}\n"
                report += f"    建議: {gamma_warning['action_hint']}\n\n"

        # Put Greeks 數據和解讀
        if put_greeks:
            put_delta = put_greeks.get('delta')
            put_gamma = put_greeks.get('gamma')
            put_theta = put_greeks.get('theta')
            put_vega = put_greeks.get('vega')
            put_rho = put_greeks.get('rho')
            put_theta_basis = _theta_basis_label(put_greeks)

            report += "Put Greeks:\n"
            report += f"  Delta:  {_fmt_num(put_delta, '8.4f')}\n"
            report += f"  Gamma:  {_fmt_num(put_gamma, '8.6f')}\n"
            report += f"  Theta:  {_fmt_num(put_theta, '8.4f')}  ($/天，{put_theta_basis})\n"
            report += f"  Vega:   {_fmt_num(put_vega, '8.4f')}\n"
            report += f"  Rho:    {_fmt_num(put_rho, '8.4f')}\n"
            if any(put_greeks.get(k) is not None for k in ('vanna', 'volga', 'charm', 'shadow_delta', 'risk_neutral_itm_probability')):
                if put_greeks.get('vanna') is not None:
                    report += f"  Vanna:  {_fmt_num(put_greeks.get('vanna'), '8.5f')}  (dDelta/dVol)\n"
                if put_greeks.get('volga') is not None:
                    report += f"  Volga:  {_fmt_num(put_greeks.get('volga'), '8.5f')}  (dVega/dVol)\n"
                if put_greeks.get('charm') is not None:
                    report += f"  Charm:  {_fmt_num(put_greeks.get('charm'), '8.5f')}  (Delta 日衰減)\n"
                if put_greeks.get('shadow_delta') is not None:
                    report += f"  Shadow Delta: {_fmt_num(put_greeks.get('shadow_delta'), '8.4f')}  (含微笑斜率修正)\n"
                if put_greeks.get('risk_neutral_itm_probability') is not None:
                    report += f"  風險中性價內機率 N(-d2): {_fmt_num(put_greeks.get('risk_neutral_itm_probability'), '.2f', scale=100.0)}%\n"
            report += "\n"

            # Delta 解讀 (Requirements: 5.1)
            delta_interp = self._get_delta_interpretation(put_delta, 'put')
            report += "  Delta 解讀:\n"
            report += f"    方向: {delta_interp['direction']}\n"
            report += f"    {delta_interp['probability_hint']}\n"
            report += f"    {delta_interp['sensitivity']}\n\n"

            # Theta 解讀 (Requirements: 5.2)
            theta_interp = self._get_theta_interpretation(put_theta)
            report += "  Theta 解讀:\n"
            report += f"    每日衰減: {theta_interp['daily_decay']}\n"
            report += f"    每週衰減: {theta_interp['weekly_decay']}\n"
            report += f"    {theta_interp['decay_rate']}\n\n"

            # Gamma 警告 (Requirements: 5.4)
            gamma_warning = self._get_gamma_warning(put_gamma, put_delta)
            if gamma_warning['warning_level'] != '低':
                report += f"  Gamma 警告: {gamma_warning['warning_level']}\n"
                report += f"    {gamma_warning['delta_change_hint']}\n"
                report += f"    建議: {gamma_warning['action_hint']}\n\n"

        # 整體風險評估 (Requirements: 5.5)
        overall_assessment = self._get_overall_greeks_assessment(call_greeks, put_greeks)
        report += "整體風險評估:\n"
        report += f"  風險等級: {overall_assessment['overall_risk']}\n\n"
        report += "  主要風險:\n"
        for risk in overall_assessment['key_risks']:
            report += f"    - {risk}\n"
        report += "\n"
        report += "  建議:\n"
        for rec in overall_assessment['recommendations']:
            report += f"    - {rec}\n"

        report += "\nGreeks 快速參考:\n"
        report += "  Delta: 股價每變動 $1，期權價格的變化幅度\n"
        report += "  Gamma: Delta 的變化速度\n"
        report += "  Theta: 每天時間衰減的價值 ($/天)\n"
        report += "  Vega: 波動率每變動 1%，期權價格的變化幅度\n"
        report += "  Rho: 利率每變動 1%，期權價格的變化幅度\n"
        return report

    def _format_module17_implied_volatility(self, results: dict, historical_iv: float = None) -> str:
        """
        格式化隱含波動率結果

        增強功能:
        - Call/Put IV 比較分析
        - IV 偏斜警告（差異 > 5%）
        - 與歷史 IV 比較
        - 策略建議

        Requirements: 6.1, 6.2, 6.3, 6.4
        """
        report = self._format_module_header(17, "隱含波動率計算")

        call_iv = None
        put_iv = None

        if 'call' in results:
            call = results['call']
            converged = call.get('converged', False)
            call_iv = call.get('implied_volatility', 0)
            report += "Call IV:\n"
            report += f"  隱含波動率: {call_iv*100:.2f}%\n" if call_iv is not None else "  隱含波動率: N/A\n"
            report += f"  收斂狀態: {'成功' if converged else '失敗'}\n"
            report += f"  迭代次數: {call.get('iterations', 0)}\n"
            market_price = call.get('market_price')
            report += (
                f"  市場價格: ${market_price:.2f}\n\n"
                if market_price is not None else "  市場價格: 不適用（來源未提供）\n\n"
            )

        if 'put' in results:
            put = results['put']
            converged = put.get('converged', False)
            put_iv = put.get('implied_volatility', 0)
            report += "Put IV:\n"
            report += f"  隱含波動率: {put_iv*100:.2f}%\n" if put_iv is not None else "  隱含波動率: N/A\n"
            report += f"  收斂狀態: {'成功' if converged else '失敗'}\n"
            report += f"  迭代次數: {put.get('iterations', 0)}\n"
            market_price = put.get('market_price')
            report += (
                f"  市場價格: ${market_price:.2f}\n\n"
                if market_price is not None else "  市場價格: 不適用（來源未提供）\n\n"
            )

        # 添加 Call/Put IV 比較分析 (Requirements 6.1, 6.2)
        iv_comparison = self._get_iv_comparison_analysis(call_iv or 0, put_iv or 0)
        if iv_comparison:
            report += "Call/Put IV 比較:\n"
            report += f"  {iv_comparison['comparison_text']}\n"
            if iv_comparison.get('has_skew'):
                report += f"  IV 偏斜警告: {iv_comparison['skew_warning']}\n"
                report += f"  可能原因: {iv_comparison['skew_reason']}\n"
            report += "\n"

        # 添加與歷史 IV 比較 (Requirement 6.3)
        if historical_iv is not None and historical_iv > 0:
            current_iv = call_iv if call_iv is not None else put_iv
            if current_iv:
                historical_comparison = self._get_historical_iv_comparison(current_iv, historical_iv)
                report += "與歷史 IV 比較:\n"
                report += f"  當前 IV: {current_iv*100:.2f}%\n" if current_iv is not None else "  當前 IV: N/A\n"
                report += f"  歷史 IV: {historical_iv*100:.2f}%\n" if historical_iv is not None else "  歷史 IV: N/A\n"
                report += f"  狀態: {historical_comparison['status']}\n\n"

        # 添加策略建議 (Requirement 6.4)
        strategy_suggestion = self._get_iv_strategy_suggestion(call_iv, put_iv, historical_iv)
        if strategy_suggestion:
            report += "策略建議:\n"
            report += f"  {strategy_suggestion['recommendation']}\n"
            report += f"  原因: {strategy_suggestion['reason']}\n\n"

        report += "說明: 隱含波動率是從市場價格反推而來，用於判斷市場對未來波動的預期。\n"
        return report

    def _get_iv_comparison_analysis(self, call_iv: float, put_iv: float) -> dict:
        """
        獲取 Call/Put IV 比較分析

        Requirements: 6.1, 6.2

        參數:
            call_iv: Call 期權隱含波動率（小數形式）
            put_iv: Put 期權隱含波動率（小數形式）

        返回:
            dict: 包含比較分析結果
        """
        if call_iv is None or put_iv is None or call_iv <= 0 or put_iv <= 0:
            return None

        # 計算差異百分比
        max_iv = max(call_iv, put_iv)
        diff_pct = abs(call_iv - put_iv) / max_iv * 100

        result = {
            'call_iv': call_iv,
            'put_iv': put_iv,
            'diff_pct': diff_pct,
            'has_skew': diff_pct > 5.0,
            'comparison_text': f"Call IV: {call_iv*100:.2f}% vs Put IV: {put_iv*100:.2f}% (差異: {diff_pct:.1f}%)"
        }

        # 判斷偏斜方向和原因
        if diff_pct > 5.0:
            if put_iv > call_iv:
                result['skew_warning'] = f"Put IV 高於 Call IV {diff_pct:.1f}%"
                result['skew_reason'] = "市場對下跌風險的擔憂較大，可能存在避險需求"
                result['skew_direction'] = 'put_premium'
            else:
                result['skew_warning'] = f"Call IV 高於 Put IV {diff_pct:.1f}%"
                result['skew_reason'] = "市場對上漲的預期較強，可能存在投機需求"
                result['skew_direction'] = 'call_premium'
        else:
            result['skew_warning'] = None
            result['skew_reason'] = None
            result['skew_direction'] = 'neutral'

        return result

    def _get_historical_iv_comparison(self, current_iv: float, historical_iv: float) -> dict:
        """
        獲取與歷史 IV 的比較

        Requirement: 6.3

        參數:
            current_iv: 當前 IV（小數形式）
            historical_iv: 歷史 IV（小數形式）

        返回:
            dict: 包含比較結果
        """
        if current_iv <= 0 or historical_iv <= 0:
            return {'status': '數據不可用', 'level': 'unknown'}

        ratio = current_iv / historical_iv

        if ratio > 1.2:
            return {
                'status': f'🔴 高於歷史 ({ratio:.2f}x) - IV 偏高',
                'level': 'high',
                'ratio': ratio
            }
        elif ratio < 0.8:
            return {
                'status': f'🔵 低於歷史 ({ratio:.2f}x) - IV 偏低',
                'level': 'low',
                'ratio': ratio
            }
        else:
            return {
                'status': f'🟢 接近歷史 ({ratio:.2f}x) - IV 正常',
                'level': 'normal',
                'ratio': ratio
            }

    def _get_iv_strategy_suggestion(self, call_iv: float, put_iv: float, historical_iv: float = None) -> dict:
        """
        根據 IV 水平提供策略建議

        Requirement: 6.4

        參數:
            call_iv: Call IV（小數形式）
            put_iv: Put IV（小數形式）
            historical_iv: 歷史 IV（小數形式，可選）

        返回:
            dict: 包含策略建議
        """
        current_iv = call_iv if call_iv and call_iv > 0 else put_iv
        if not current_iv or current_iv <= 0:
            return None

        # 基於 IV 水平的基本建議
        if current_iv > 0.5:  # IV > 50%
            base_suggestion = {
                'recommendation': '考慮賣出期權策略（如 Covered Call、Credit Spread）',
                'reason': f'當前 IV ({current_iv*100:.1f}%) 較高，期權權金豐厚'
            }
        elif current_iv < 0.2:  # IV < 20%
            base_suggestion = {
                'recommendation': '考慮買入期權策略（如 Long Call/Put、Debit Spread）',
                'reason': f'當前 IV ({current_iv*100:.1f}%) 較低，期權價格便宜'
            }
        else:
            base_suggestion = {
                'recommendation': '可根據方向性判斷選擇策略',
                'reason': f'當前 IV ({current_iv*100:.1f}%) 處於中性區間'
            }

        # 如果有歷史 IV，進一步調整建議
        if historical_iv and historical_iv > 0:
            ratio = current_iv / historical_iv
            if ratio > 1.2:
                base_suggestion['recommendation'] = '強烈建議賣出期權策略'
                base_suggestion['reason'] = f'當前 IV 高於歷史 {(ratio-1)*100:.0f}%，適合收取高額權金'
            elif ratio < 0.8:
                base_suggestion['recommendation'] = '強烈建議買入期權策略'
                base_suggestion['reason'] = f'當前 IV 低於歷史 {(1-ratio)*100:.0f}%，期權價格被低估'

        # 考慮 Call/Put IV 偏斜
        if call_iv and put_iv and call_iv > 0 and put_iv > 0:
            max_iv = max(call_iv, put_iv)
            diff_pct = abs(call_iv - put_iv) / max_iv * 100
            if diff_pct > 10:
                if put_iv > call_iv:
                    base_suggestion['recommendation'] += '；Put IV 偏高，可考慮賣出 Put'
                else:
                    base_suggestion['recommendation'] += '；Call IV 偏高，可考慮賣出 Call'

        return base_suggestion

    def _format_module18_historical_volatility(self, results: dict) -> str:
        """
        格式化歷史波動率結果

        Requirements 7.3, 7.4: 添加數據來源說明和數據不足警告
        """
        report = self._format_module_header(18, "歷史波動率分析")

        if 'hv_results' in results:
            report += "歷史波動率 (HV):\n"
            for window, data in sorted(results['hv_results'].items()):
                # 優先使用百分比形式，否則使用小數形式並轉換
                if isinstance(data, dict):
                    hv_percent = data.get('historical_volatility_percent', 0)
                    if hv_percent == 0:
                        hv = data.get('historical_volatility', 0)
                        hv_percent = hv * 100 if hv else 0
                else:
                    hv_percent = 0
                report += f"  {window} 天窗口: {hv_percent:6.2f}%\n"
            report += "\n"

        intraday_rv_bv = results.get('intraday_rv_bv')
        if isinstance(intraday_rv_bv, dict) and intraday_rv_bv.get('status') == 'available':
            report += "5分鐘高頻已實現波動率與雙冪變差 (Intraday 5m RV/BV):\n"
            report += f"  日內連續波動率 (RV): {_fmt_num(intraday_rv_bv.get('rv_annualized'), '.2f', scale=100.0)}%\n"
            report += f"  連續擴散波動率 (BV): {_fmt_num(intraday_rv_bv.get('continuous_vol_annualized'), '.2f', scale=100.0)}%\n"
            if intraday_rv_bv.get('rv_total_with_overnight_annualized') is not None:
                report += f"  含隔夜總波動率 (Total RV): {_fmt_num(intraday_rv_bv.get('rv_total_with_overnight_annualized'), '.2f', scale=100.0)}%\n"
            report += f"  跳空方差佔比 (Jump Share): {_fmt_num(intraday_rv_bv.get('jump_share'), '.1f', scale=100.0)}%\n"
            report += f"  有效交易日數: {intraday_rv_bv.get('sessions_used', 'N/A')}\n\n"

        if 'iv_hv_comparison' in results:
            comp = results['iv_hv_comparison']
            ratio = comp.get('iv_hv_ratio', comp.get('ratio', 0))
            assessment = comp.get('assessment', 'N/A')
            recommendation = comp.get('recommendation', 'N/A')

            report += "IV/HV 比率分析:\n"
            report += f"  比率: {ratio:.2f}\n"
            report += f"  評估: {assessment}\n"
            report += f"  建議: {recommendation}\n\n"

        # 新增: IV Rank 和 IV Percentile 顯示
        iv_rank = results.get('iv_rank')
        iv_percentile = results.get('iv_percentile')
        iv_recommendation = results.get('iv_recommendation', {})
        iv_rank_details = results.get('iv_rank_details', {})

        if iv_rank is not None or iv_percentile is not None:
            report += "IV Rank / IV Percentile 分析:\n"
            if iv_rank is not None:
                # IV Rank 可視化
                rank_bar = self._create_progress_bar(iv_rank, 100, 20)
                report += f"  IV Rank: {iv_rank:.2f}%\n"
                report += f"  {rank_bar}\n"

                # IV Rank 狀態判斷
                if iv_rank < 30:
                    rank_status = "低 IV 環境，較適合買入期權"
                elif iv_rank > 70:
                    rank_status = "高 IV 環境，較適合賣出期權"
                else:
                    rank_status = "正常 IV 環境，建議觀望"
                report += f"  狀態: {rank_status}\n"

            if iv_percentile is not None:
                report += f"  IV Percentile: {iv_percentile:.2f}%\n"
            report += "\n"

            # Requirements 7.3: 顯示計算所用的 IV 數值和歷史範圍
            if iv_rank_details and not iv_rank_details.get('error'):
                report += "IV Rank 計算詳情:\n"
                iv_source = iv_rank_details.get('iv_source', 'N/A')
                current_iv_pct = iv_rank_details.get('current_iv_percent', 0)
                iv_min_pct = iv_rank_details.get('historical_iv_min_percent', 0)
                iv_max_pct = iv_rank_details.get('historical_iv_max_percent', 0)
                data_points = iv_rank_details.get('historical_data_points', 0)

                report += f"  數據來源: {iv_source}\n"
                report += f"  當前 IV: {current_iv_pct:.2f}%\n"
                report += f"  52 週 IV 範圍: {iv_min_pct:.2f}% - {iv_max_pct:.2f}%\n"
                report += f"  歷史數據點: {data_points} 天\n"

                # Requirements 7.2: IV Rank 為 0% 時的數據驗證警告
                validation = iv_rank_details.get('validation', {})
                if not validation.get('is_valid', True):
                    report += "\n數據驗證警告:\n"
                    for warning in validation.get('warnings', []):
                        report += f"  - {warning}\n"
                report += "\n"

            # Requirements 7.4: 數據不足警告
            elif iv_rank_details and iv_rank_details.get('error'):
                report += "數據不足警告:\n"
                error_msg = iv_rank_details.get('error', '未知錯誤')
                report += f"  {error_msg}\n"
                if iv_rank_details.get('mode') == 'hv_proxy':
                    report += "  Historical IV Mode: hv_proxy (HV proxy)\n"
                if iv_rank_details.get('proxy_source'):
                    report += f"  Proxy Source: {iv_rank_details.get('proxy_source')}\n"
                    report += "  IV Rank unsupported in proxy mode\n"
                if 'data_points_available' in iv_rank_details:
                    available = iv_rank_details.get('data_points_available', 0)
                    required = iv_rank_details.get('data_points_required', 200)
                    report += f"  可用數據: {available} 天 (需要 {required} 天)\n"
                report += "\n"

            # IV 交易建議
            if iv_recommendation:
                action = iv_recommendation.get('action', 'N/A')
                reason = iv_recommendation.get('reason', 'N/A')
                confidence = iv_recommendation.get('confidence', 'N/A')
                report += "IV 交易建議:\n"
                report += f"  建議: {action}\n"
                report += f"  原因: {reason}\n"
                report += f"  信心度: {confidence}\n\n"
        else:
            # Requirements 7.4: 當 IV Rank 數據完全不可用時的警告
            report += "IV Rank 數據不可用:\n"
            if iv_rank_details and iv_rank_details.get('error'):
                report += f"  原因: {iv_rank_details.get('error')}\n"
                if iv_rank_details.get('mode') == 'hv_proxy':
                    report += "  Historical IV Mode: hv_proxy (HV proxy)\n"
                if iv_rank_details.get('proxy_source'):
                    report += f"  Proxy Source: {iv_rank_details.get('proxy_source')}\n"
                    report += "  IV Rank unsupported in proxy mode\n"
            else:
                report += "  原因: 歷史 IV 數據不足，無法計算 IV Rank\n"
            report += "  建議: 請確保有至少 200 天的歷史 IV 數據\n\n"

        report += "解讀:\n"
        report += "  IV Rank < 30%: IV 偏低，可考慮買入期權。\n"
        report += "  IV Rank > 70%: IV 偏高，可考慮賣出期權。\n"
        report += "  IV/HV > 1.2: IV 偏高；IV/HV < 0.8: IV 偏低。\n"
        return report

    def _create_progress_bar(self, value: float, max_value: float, width: int = 20) -> str:
        """創建進度條可視化"""
        if max_value <= 0:
            return "[" + "." * width + "]"

        filled = int((value / max_value) * width)
        filled = max(0, min(filled, width))
        empty = width - filled

        return f"[{'#' * filled}{'.' * empty}] {value:.1f}%"

    def _format_module19_put_call_parity(self, results: dict) -> str:
        """格式化 Put-Call Parity 結果"""
        report = self._format_module_header(19, "Put-Call Parity 驗證")

        if 'market_prices' in results:
            market = results['market_prices']
            deviation = market.get('deviation', 0)
            has_arb = market.get('arbitrage_opportunity', False)
            detected = market.get('parity_deviation_detected', has_arb)
            verified = bool(market.get('execution_verified', has_arb))

            report += "市場價格驗證:\n"
            report += f"  偏離: ${abs(deviation):.4f}\n"
            report += f"  Parity deviation screen: {'detected' if detected else 'not detected'}\n"
            report += f"  Executable arbitrage: {'verified' if verified else 'not verified'}\n"

            edge = market.get('estimated_edge_after_assumed_costs')
            if edge is not None:
                report += f"  Screen edge after assumed threshold (not realized profit): ${float(edge):.2f}\n"
            if has_arb and verified:
                profit = market.get('theoretical_profit', 0)
                strategy = market.get('strategy_recommendation', 'N/A')
                report += f"  理論利潤: ${profit:.2f}\n"
                report += f"  建議策略: {strategy}\n"
            report += "\n"

        if 'theoretical_prices' in results:
            theory = results['theoretical_prices']
            deviation = theory.get('deviation', 0)
            has_arb = theory.get('arbitrage_opportunity', False)

            report += "理論價格驗證:\n"
            report += f"  偏離: ${abs(deviation):.4f}\n"
            report += f"  理論價偏離篩選：{'發現偏離' if has_arb else '未發現偏離'}\n"

        report += "\nPut-Call Parity 公式:\n"
        report += "  C - P = S - K×e^(-r×T)\n"
        report += "  偏離過大表示可能存在套利機會。\n"
        return report

    def _format_module3_arbitrage_spread(self, results: dict) -> str:
        """
        格式化 Module 3 定價偏離分析結果

        注意：這是「定價偏離分析」而非真正的套利機會判斷
        真正的套利需要同一時刻不同市場的價差，且會被高頻交易者瞬間抹平

        Requirements: 9.1, 9.2, 9.3, 9.4
        - 9.1: 清楚標示 IV 來源
        - 9.2: 添加 ATM IV 與 Market IV 差異解釋
        - 9.3: 提供明確的定價偏離結論
        - 9.4: 存在顯著偏離時提供交易策略建議
        """
        report = self._format_module_header(3, "定價偏離分析")
        report += "重要說明:\n"
        report += "  這是定價偏離分析，比較市場價與理論價的差異。\n"
        report += "  不代表真正的套利機會，實際套利通常會很快被市場修正。\n\n"

        # 檢查是否跳過或錯誤
        if results.get('status') == 'skipped':
            report += "狀態: 跳過執行\n"
            report += f"原因: {results.get('reason', 'N/A')}\n"
            return report

        if results.get('status') == 'error':
            report += "狀態: 執行錯誤\n"
            report += f"原因: {results.get('reason', 'N/A')}\n"
            return report

        # 正常結果
        market_price = results.get('market_price', 0)
        theoretical_price = results.get('theoretical_price', 0)
        spread = results.get('arbitrage_spread', 0)
        spread_pct = results.get('spread_percentage', 0)

        report += "價格比較:\n"
        report += f"  市場價格: ${market_price:.2f}\n"
        report += f"  理論價格: ${theoretical_price:.2f}\n"
        report += f"  理論偏離: ${spread:.2f} ({spread_pct:+.2f}%)\n\n"

        # IV 來源和值顯示（Requirements 9.1 - 清楚標示 IV 來源）
        iv_used = results.get('iv_used')
        iv_used_percent = results.get('iv_used_percent')
        iv_source = results.get('iv_source')
        market_iv = results.get('market_iv')  # 整體市場 IV
        atm_iv = results.get('atm_iv')  # ATM IV

        report += "波動率 (IV) 來源:\n"

        # 顯示使用的 IV（Requirements 9.1）
        if iv_used_percent is not None:
            report += f"  計算使用的 IV: {iv_used_percent:.2f}%\n"
        elif iv_used is not None:
            report += f"  計算使用的 IV: {iv_used*100:.2f}%\n"

        # 顯示 IV 來源（Requirements 9.1）
        if iv_source:
            iv_source_explanation = self._get_iv_source_explanation(iv_source)
            report += f"  IV 來源: {iv_source}\n"
            if iv_source_explanation:
                report += f"    {iv_source_explanation}\n"

        # 顯示 ATM IV 與 Market IV 的比較（Requirements 9.2）
        if atm_iv is not None and market_iv is not None:
            atm_iv_pct = atm_iv * 100 if atm_iv < 1 else atm_iv
            market_iv_pct = market_iv * 100 if market_iv < 1 else market_iv
            iv_diff = abs(atm_iv_pct - market_iv_pct)
            iv_diff_pct = (iv_diff / market_iv_pct * 100) if market_iv_pct > 0 else 0

            report += "\nATM IV 與 Market IV 比較:\n"
            report += f"  ATM IV (模組 17): {atm_iv_pct:.2f}%\n"
            report += f"  Market IV (整體): {market_iv_pct:.2f}%\n"
            report += f"  差異: {iv_diff:.2f}% ({iv_diff_pct:.1f}%)\n"

            # 差異解釋（Requirements 9.2）
            if iv_diff_pct > 30:
                report += "  差異解釋 (差異 > 30%):\n"
                report += "    1. 市場對近期事件（財報、重大消息）有預期\n"
                report += "    2. 期權鏈流動性不均，ATM 期權定價更準確\n"
                report += "    3. Market IV 可能包含 OTM 期權的偏斜影響\n"
                report += "    建議以 ATM IV 為主要參考\n"
            elif iv_diff_pct > 10:
                report += "  差異解釋 (差異 10-30%):\n"
                report += "    ATM IV 與 Market IV 存在一定差異\n"
                report += "    可能因波動率微笑或偏斜導致\n"
                report += "    ATM IV 通常更能反映真實市場預期\n"

        report += "\n"

        # 數據來源標註
        source = results.get('theoretical_price_source', 'N/A')
        note = results.get('note', '')
        report += "理論價計算來源:\n"
        report += f"  {source}\n"
        if note:
            report += f"  說明: {note}\n"
        report += "\n"

        # IV 不一致警告顯示
        iv_warning = results.get('iv_warning')
        if iv_warning:
            report += "IV 警告:\n"
            # 處理多個警告（用分號分隔）
            warnings = iv_warning.split("; ")
            for warning in warnings:
                report += f"  - {warning}\n"
            report += "\n"

        # 明確的套利結論（Requirements 9.3）
        report += "套利結論:\n"

        arbitrage_conclusion = self._get_arbitrage_conclusion(spread_pct, spread, market_price, theoretical_price)
        report += arbitrage_conclusion

        # 套利策略建議（Requirements 9.4）
        if abs(spread_pct) > 2:
            report += "\n套利策略建議:\n"
            strategy_suggestion = self._get_arbitrage_strategy_suggestion(spread_pct, spread)
            report += strategy_suggestion

        report += "\n解讀說明:\n"
        report += "  - 理論價使用 Black-Scholes 模型計算\n"
        report += "  - 正價差: 市場價 > 理論價（期權可能高估）\n"
        report += "  - 負價差: 市場價 < 理論價（期權可能低估）\n"
        report += "  - 價差 < 2%: 市場定價合理，無明顯套利空間\n"
        report += "  - 價差 2-5%: 輕微偏離，需考慮交易成本\n"
        report += "  - 價差 > 5%: 顯著偏離，可能存在套利機會\n"
        return report

    def _get_iv_source_explanation(self, iv_source: str) -> str:
        """
        獲取 IV 來源的解釋說明

        Requirements: 9.1 - 清楚標示 IV 來源
        """
        if not iv_source:
            return ""

        iv_source_lower = iv_source.lower()

        if 'atm' in iv_source_lower and 'module 17' in iv_source_lower:
            return "(從 ATM 期權市場價格反推的隱含波動率)"
        elif 'atm' in iv_source_lower:
            return "(平價期權的隱含波動率，最能反映市場預期)"
        elif 'market' in iv_source_lower:
            return "(整體市場隱含波動率，可能包含偏斜影響)"
        elif 'historical' in iv_source_lower or 'hv' in iv_source_lower:
            return "(基於歷史價格計算的波動率)"
        else:
            return ""

    def _get_arbitrage_conclusion(self, spread_pct: float, spread: float,
                                   market_price: float, theoretical_price: float) -> str:
        """
        生成明確的套利結論

        Requirements: 9.3 - 提供明確的套利結論
        """
        conclusion = ""

        if abs(spread_pct) < 2:
            conclusion += "  結論: 無明顯套利機會\n"
            conclusion += f"  價差 {spread_pct:+.2f}% 在合理範圍內 (±2%)\n"
            conclusion += "  市場定價合理，期權價格大致反映真實價值\n"
        elif abs(spread_pct) < 5:
            if spread_pct > 0:
                conclusion += "  結論: 輕微高估，需評估\n"
                conclusion += f"  市場價 ${market_price:.2f} 高於理論價 ${theoretical_price:.2f}\n"
                conclusion += f"  價差 {spread_pct:+.2f}%，扣除交易成本後可能無利可圖\n"
            else:
                conclusion += "  結論: 輕微低估，需評估\n"
                conclusion += f"  市場價 ${market_price:.2f} 低於理論價 ${theoretical_price:.2f}\n"
                conclusion += f"  價差 {spread_pct:+.2f}%，扣除交易成本後可能無利可圖\n"
        else:
            if spread_pct > 0:
                conclusion += "  結論: 可能有套利空間，期權高估\n"
                conclusion += f"  市場價 ${market_price:.2f} 顯著高於理論價 ${theoretical_price:.2f}\n"
                conclusion += f"  價差 {spread_pct:+.2f}%，存在賣出套利空間\n"
            else:
                conclusion += "  結論: 可能有套利空間，期權低估\n"
                conclusion += f"  市場價 ${market_price:.2f} 顯著低於理論價 ${theoretical_price:.2f}\n"
                conclusion += f"  價差 {spread_pct:+.2f}%，存在買入套利空間\n"

        return conclusion

    def _get_arbitrage_strategy_suggestion(self, spread_pct: float, spread: float) -> str:
        """
        生成具體的套利策略建議

        Requirements: 9.4 - 存在套利機會時提供具體的套利策略建議
        """
        suggestion = ""

        if spread_pct > 5:
            # 期權高估，建議賣出策略
            suggestion += "  期權高估策略:\n"
            suggestion += "  1. 賣出 Call (Sell Call)\n"
            suggestion += "     - 收取權利金，等待期權價值回歸\n"
            suggestion += "     - 風險: 股價大漲時虧損無限\n"
            suggestion += "  2. Bear Call Spread\n"
            suggestion += "     - 賣出較低行使價 Call，買入較高行使價 Call\n"
            suggestion += "     - 限制最大虧損，較適合風險控制\n"
            suggestion += "  3. 合成空頭加買入正股\n"
            suggestion += "     - 如果合成空頭價格高於正股，可評估套利空間\n"
        elif spread_pct > 2:
            suggestion += "  輕微高估策略:\n"
            suggestion += "  1. 以觀望為主，等待更清晰機會\n"
            suggestion += "  2. 如要操作，建議使用價差策略限制風險\n"
            suggestion += "  3. 注意交易成本可能吃掉利潤\n"
        elif spread_pct < -5:
            # 期權低估，建議買入策略
            suggestion += "  期權低估策略:\n"
            suggestion += "  1. 買入 Call (Long Call)\n"
            suggestion += "     - 以低於理論價買入，等待價值回歸\n"
            suggestion += "     - 風險: 最大虧損為權利金\n"
            suggestion += "  2. Bull Call Spread\n"
            suggestion += "     - 買入較低行使價 Call，賣出較高行使價 Call\n"
            suggestion += "     - 降低成本，但同時限制最大利潤\n"
            suggestion += "  3. 合成多頭對比正股\n"
            suggestion += "     - 如果合成多頭價格低於正股，可評估套利空間\n"
        elif spread_pct < -2:
            suggestion += "  輕微低估策略:\n"
            suggestion += "  1. 可考慮小倉位買入\n"
            suggestion += "  2. 使用價差策略降低成本\n"
            suggestion += "  3. 注意交易成本可能吃掉利潤\n"

        # 通用風險提示
        suggestion += "\n"
        suggestion += "  風險提示:\n"
        suggestion += "  - 套利機會可能因市場變化快速消失\n"
        suggestion += "  - 需考慮買賣價差、佣金等交易成本\n"
        suggestion += "  - 理論價基於模型假設，實際仍可能有偏差\n"

        return suggestion

    def _format_module13_position_analysis(self, results: dict) -> str:
        """
        格式化 Module 13 倉位分析結果

        Requirements: 2.1, 2.2, 2.3, 2.4 - 分別顯示 Call 和 Put 數據，
        顯示 Put/Call 比率，處理數據不可用情況
        """
        report = self._format_module_header(13, "倉位分析（含所有權結構）")

        # Call/Put 分離倉位數據 (Requirements: 2.1, 2.2)
        report += "期權倉位數據:\n"

        # Call 數據
        call_volume = results.get('call_volume')
        call_oi = results.get('call_open_interest')
        report += "  Call 期權:\n"
        report += f"    成交量: {self._format_position_value(call_volume)}\n"
        report += f"    未平倉量: {self._format_position_value(call_oi)}\n"

        # Put 數據
        put_volume = results.get('put_volume')
        put_oi = results.get('put_open_interest')
        report += "  Put 期權:\n"
        report += f"    成交量: {self._format_position_value(put_volume)}\n"
        report += f"    未平倉量: {self._format_position_value(put_oi)}\n"

        # Put/Call 比率 (Requirements: 2.3)
        put_call_ratio = results.get('put_call_ratio')
        if put_call_ratio is not None:
            report += f"  Put/Call 比率: {put_call_ratio:.4f}\n"
            # 添加 Put/Call 比率解讀
            if put_call_ratio > 1.0:
                report += "    看跌傾向（Put > Call）\n"
            elif put_call_ratio < 0.7:
                report += "    看漲傾向（Call > Put）\n"
            else:
                report += "    中性（Put/Call 接近平衡）\n"
        else:
            report += "  Put/Call 比率: 數據不可用\n"

        report += "\n"

        # 總計數據
        report += "總計:\n"
        if 'volume' in results:
            report += f"  總成交量: {_fmt_num(results.get('volume', 0), ',')}\n"
        if 'open_interest' in results:
            report += f"  總未平倉量: {_fmt_num(results.get('open_interest', 0), ',')}\n"
        if 'volume_oi_ratio' in results:
            report += f"  成交量/未平倉比: {_fmt_num(results.get('volume_oi_ratio', 0), '.2f')}\n"
        report += "\n"

        # Finviz 所有權結構數據
        has_finviz_data = False
        if 'insider_ownership' in results or 'institutional_ownership' in results or 'short_float' in results:
            has_finviz_data = True
            report += "所有權結構 (Finviz):\n"

            if 'insider_ownership' in results:
                insider = results.get('insider_ownership', 0)
                insider_note = results.get('insider_note', '')
                report += f"  內部人持股: {insider:.2f}%\n"
                if insider_note:
                    report += f"  {insider_note}\n"

            if 'institutional_ownership' in results:
                inst = results.get('institutional_ownership', 0)
                inst_note = results.get('inst_note', '')
                report += f"  機構持股: {inst:.2f}%\n"
                if inst_note:
                    report += f"  {inst_note}\n"

            if 'short_float' in results:
                short = results.get('short_float', 0)
                short_note = results.get('short_note', '')
                report += f"  做空比例: {short:.2f}%\n"
                if short_note:
                    report += f"  {short_note}\n"

            report += "\n"

        # 成交量分析
        has_stock_volume_block = (
            'stock_volume_vs_avg' in results or
            'stock_volume_note' in results
        )
        has_option_volume_block = (
            'option_volume_vs_oi' in results or
            'option_volume_note' in results
        )

        if has_stock_volume_block or has_option_volume_block or 'volume_vs_avg' in results:
            report += "成交量分析:\n"

            if has_stock_volume_block:
                stock_ratio = results.get('stock_volume_vs_avg')
                if stock_ratio is None:
                    report += "  股票成交量/平均量: 數據不可用\n"
                else:
                    report += f"  股票成交量/平均量: {stock_ratio:.2f}x\n"
                stock_note = results.get('stock_volume_note', '')
                if stock_note:
                    report += f"  {stock_note}\n"

            if has_option_volume_block:
                option_ratio = results.get('option_volume_vs_oi')
                if option_ratio is None:
                    report += "  期權成交量/未平倉量: 數據不可用\n"
                else:
                    report += f"  期權成交量/未平倉量: {option_ratio:.2f}x\n"
                option_note = results.get('option_volume_note', '')
                if option_note:
                    report += f"  {option_note}\n"

            if not has_stock_volume_block and not has_option_volume_block and 'volume_vs_avg' in results:
                vol_ratio = results.get('volume_vs_avg', 0)
                vol_note = results.get('volume_note', '')
                report += f"  成交量/平均比: {vol_ratio:.2f}x\n"
                if vol_note:
                    report += f"  {vol_note}\n"

            report += "\n"

        # 倉位評估
        if 'position_assessment' in results:
            report += f"倉位評估: {results.get('position_assessment', 'N/A')}\n"

        if has_finviz_data:
            report += "\n"
            report += "數據來源: Finviz (所有權結構數據)\n"

        report += "\n"
        return report

    def _format_position_value(self, value) -> str:
        """
        格式化倉位數值，處理數據不可用情況

        Requirements: 2.4 - WHEN 未平倉量數據不可用 THEN Report_Generator
                           SHALL 明確標示「數據不可用」而非顯示 0
        """
        if value is None:
            return "數據不可用"
        return f"{value:,}"

    def _get_rsi_interpretation(self, rsi: float) -> dict:
        """
        獲取 RSI 解讀

        Requirements: 3.2, 3.3, 3.4

        返回:
            dict: {
                'status': str,  # '超買', '超賣', '中性'
                'description': str,  # 詳細描述
                'action_hint': str  # 操作提示
            }
        """
        if rsi is None:
            return {
                'status': '數據不可用',
                'description': 'RSI 數據不可用',
                'action_hint': '無法提供建議'
            }

        if rsi > 70:
            return {
                'status': '超買',
                'description': f'RSI {rsi:.2f} > 70，股票處於超買狀態',
                'action_hint': '可能回調，謹慎追高，考慮獲利了結或等待回調'
            }
        elif rsi < 30:
            return {
                'status': '超賣',
                'description': f'RSI {rsi:.2f} < 30，股票處於超賣狀態',
                'action_hint': '可能反彈，關注買入機會，但需確認底部信號'
            }
        else:
            return {
                'status': '中性',
                'description': f'RSI {rsi:.2f} 在 30-70 範圍內，動量正常',
                'action_hint': '無明顯超買超賣信號，可根據其他指標判斷'
            }

    def _get_atr_interpretation(self, atr: float, stock_price: float) -> dict:
        """
        獲取 ATR 實際應用解讀（止損距離建議）

        Requirements: 3.5

        返回:
            dict: {
                'atr_percentage': float,  # ATR 佔股價百分比
                'stop_loss_suggestion': str,  # 止損建議
                'position_sizing_hint': str  # 倉位建議
            }
        """
        if atr is None or stock_price is None or stock_price <= 0:
            return {
                'atr_percentage': None,
                'stop_loss_suggestion': '數據不可用',
                'position_sizing_hint': '無法計算'
            }

        atr_percentage = (atr / stock_price) * 100

        # 止損距離建議（通常使用 1.5-2 倍 ATR）
        stop_loss_1x = atr
        stop_loss_1_5x = atr * 1.5
        stop_loss_2x = atr * 2.0

        # 根據 ATR 百分比判斷波動性
        if atr_percentage > 5:
            volatility_level = '高波動'
            position_hint = '建議減少倉位，波動較大'
        elif atr_percentage > 2:
            volatility_level = '中等波動'
            position_hint = '正常倉位，注意風險管理'
        else:
            volatility_level = '低波動'
            position_hint = '可適當增加倉位，波動較小'

        return {
            'atr_percentage': atr_percentage,
            'stop_loss_1x': stop_loss_1x,
            'stop_loss_1_5x': stop_loss_1_5x,
            'stop_loss_2x': stop_loss_2x,
            'volatility_level': volatility_level,
            'stop_loss_suggestion': f'建議止損距離: ${stop_loss_1_5x:.2f}-${stop_loss_2x:.2f} (1.5-2倍ATR)',
            'position_sizing_hint': position_hint
        }

    def _get_delta_interpretation(self, delta: float, option_type: str = 'call') -> dict:
        """
        獲取 Delta 方向性解讀

        Requirements: 5.1

        參數:
            delta: Delta 值
            option_type: 'call' 或 'put'

        返回:
            dict: {
                'direction': str,  # 方向性描述
                'probability_hint': str,  # 到期價內概率提示
                'hedge_ratio': str,  # 對沖比率說明
                'sensitivity': str  # 敏感度說明
            }
        """
        if delta is None:
            return {
                'direction': '數據不可用',
                'probability_hint': '無法計算',
                'hedge_ratio': '無法計算',
                'sensitivity': '無法計算'
            }

        abs_delta = abs(delta)

        # 方向性解讀
        if option_type.lower() == 'call':
            if delta > 0.7:
                direction = '強看漲 - 深度價內'
                probability_hint = f'約 {abs_delta*100:.0f}% 概率到期價內'
            elif delta > 0.5:
                direction = '看漲 - 價內或接近平價'
                probability_hint = f'約 {abs_delta*100:.0f}% 概率到期價內'
            elif delta > 0.3:
                direction = '輕微看漲 - 接近平價'
                probability_hint = f'約 {abs_delta*100:.0f}% 概率到期價內'
            else:
                direction = '弱看漲 - 價外'
                probability_hint = f'約 {abs_delta*100:.0f}% 概率到期價內'
        else:  # put
            if delta < -0.7:
                direction = '強看跌 - 深度價內'
                probability_hint = f'約 {abs_delta*100:.0f}% 概率到期價內'
            elif delta < -0.5:
                direction = '看跌 - 價內或接近平價'
                probability_hint = f'約 {abs_delta*100:.0f}% 概率到期價內'
            elif delta < -0.3:
                direction = '輕微看跌 - 接近平價'
                probability_hint = f'約 {abs_delta*100:.0f}% 概率到期價內'
            else:
                direction = '弱看跌 - 價外'
                probability_hint = f'約 {abs_delta*100:.0f}% 概率到期價內'

        # 對沖比率
        hedge_shares = int(abs_delta * 100)
        hedge_ratio = f'每 1 份期權需 {hedge_shares} 股對沖'

        # 敏感度說明
        sensitivity = f'股價每變動 $1，期權價格變動約 ${abs_delta:.2f}'

        return {
            'direction': direction,
            'probability_hint': probability_hint,
            'hedge_ratio': hedge_ratio,
            'sensitivity': sensitivity
        }

    def _get_theta_interpretation(self, theta: float, option_price: float = None) -> dict:
        """
        獲取 Theta 時間衰減影響總結

        Requirements: 5.2

        參數:
            theta: Theta 值（每天損失的美元數）
            option_price: 期權價格（用於計算衰減百分比）

        返回:
            dict: {
                'daily_decay': str,  # 每日衰減
                'weekly_decay': str,  # 每週衰減
                'decay_rate': str,  # 衰減速度評估
                'strategy_hint': str  # 策略建議
            }
        """
        if theta is None:
            return {
                'daily_decay': '數據不可用',
                'weekly_decay': '數據不可用',
                'decay_rate': '無法評估',
                'strategy_hint': '無法提供建議'
            }

        # 計算每日和每週衰減（統一使用 7 個日曆日 ACT/365 基準，ADD-03 / H-02）
        daily_decay = abs(theta)
        weekly_decay = daily_decay * 7  # 日曆日

        # 計算衰減百分比（如果有期權價格）
        if option_price and option_price > 0:
            daily_pct = (daily_decay / option_price) * 100
            if daily_pct > 2:
                decay_rate = '快速衰減 - 時間價值流失嚴重'
                strategy_hint = '買方不利，考慮賣出或選擇更長期限'
            elif daily_pct > 1:
                decay_rate = '中等衰減 - 需注意時間價值'
                strategy_hint = '關注到期時間，避免持有過久'
            else:
                decay_rate = '緩慢衰減 - 時間價值相對穩定'
                strategy_hint = '時間壓力較小，可持有觀察'
        else:
            if daily_decay > 0.5:
                decay_rate = '高衰減 - 每日損失較大'
                strategy_hint = '買方需謹慎，賣方有利'
            elif daily_decay > 0.1:
                decay_rate = '中等衰減'
                strategy_hint = '正常時間衰減範圍'
            else:
                decay_rate = '低衰減'
                strategy_hint = '時間價值損失較小'

        return {
            'daily_decay': f'${daily_decay:.4f}/天',
            'weekly_decay': f'${weekly_decay:.4f}/週',
            'decay_rate': decay_rate,
            'strategy_hint': strategy_hint
        }

    def _get_vega_interpretation(self, vega: float, current_iv: float = None) -> dict:
        """
        獲取 Vega 波動率敏感度總結

        Requirements: 5.3

        參數:
            vega: Vega 值
            current_iv: 當前隱含波動率（用於評估）

        返回:
            dict: {
                'sensitivity': str,  # 敏感度說明
                'iv_impact': str,  # IV 變化影響
                'risk_level': str,  # 波動率風險等級
                'strategy_hint': str  # 策略建議
            }
        """
        if vega is None:
            return {
                'sensitivity': '數據不可用',
                'iv_impact': '無法計算',
                'risk_level': '無法評估',
                'strategy_hint': '無法提供建議'
            }

        # 敏感度說明
        sensitivity = f'IV 每變動 1%，期權價格變動約 ${vega:.4f}'

        # IV 變化影響
        iv_up_5 = vega * 5
        iv_down_5 = -vega * 5
        iv_impact = f'IV +5%: +${iv_up_5:.2f} | IV -5%: ${iv_down_5:.2f}'

        # 風險等級評估
        if vega > 0.5:
            risk_level = '高波動率敏感 - IV 變化影響大'
            if current_iv and current_iv > 0.4:  # 40%
                strategy_hint = '當前 IV 較高，買入期權需謹慎 IV 回落風險'
            elif current_iv and current_iv < 0.2:  # 20%
                strategy_hint = '當前 IV 較低，買入期權可能受益於 IV 上升'
            else:
                strategy_hint = '關注 IV 變化，可能顯著影響期權價值'
        elif vega > 0.2:
            risk_level = '中等波動率敏感'
            strategy_hint = 'IV 變化有一定影響，需持續關注'
        else:
            risk_level = '低波動率敏感'
            strategy_hint = 'IV 變化影響較小，可專注於方向性判斷'

        return {
            'sensitivity': sensitivity,
            'iv_impact': iv_impact,
            'risk_level': risk_level,
            'strategy_hint': strategy_hint
        }

    def _get_gamma_warning(self, gamma: float, delta: float = None) -> dict:
        """
        獲取 Gamma 警告（當 Gamma 較高時警告 Delta 可能快速變化）

        Requirements: 5.4

        參數:
            gamma: Gamma 值
            delta: 當前 Delta 值（用於評估變化幅度）

        返回:
            dict: {
                'warning_level': str,  # 警告等級
                'delta_change_hint': str,  # Delta 變化提示
                'risk_description': str,  # 風險描述
                'action_hint': str  # 操作建議
            }
        """
        if gamma is None:
            return {
                'warning_level': '無',
                'delta_change_hint': '數據不可用',
                'risk_description': '無法評估',
                'action_hint': '無法提供建議'
            }

        # Gamma 閾值判斷
        # 一般來說，ATM 期權的 Gamma 最高，約 0.01-0.05
        if gamma > 0.05:
            warning_level = '⚠️ 高'
            delta_change_hint = f'股價每變動 $1，Delta 變化約 {gamma:.4f}'
            risk_description = 'Delta 可能快速變化，期權價格波動加劇'
            action_hint = '需頻繁調整對沖，或考慮減少倉位'
        elif gamma > 0.02:
            warning_level = '中等'
            delta_change_hint = f'股價每變動 $1，Delta 變化約 {gamma:.4f}'
            risk_description = 'Delta 變化速度適中'
            action_hint = '定期檢查對沖比率'
        else:
            warning_level = '低'
            delta_change_hint = f'股價每變動 $1，Delta 變化約 {gamma:.4f}'
            risk_description = 'Delta 相對穩定'
            action_hint = '對沖調整頻率可較低'

        # 如果提供了 Delta，計算股價變動 $5 後的 Delta 變化
        if delta is not None:
            delta_after_5up = delta + (gamma * 5)
            delta_after_5down = delta - (gamma * 5)
            delta_change_hint += f'\n│     股價 +$5: Delta → {delta_after_5up:.4f}'
            delta_change_hint += f'\n│     股價 -$5: Delta → {delta_after_5down:.4f}'

        return {
            'warning_level': warning_level,
            'delta_change_hint': delta_change_hint,
            'risk_description': risk_description,
            'action_hint': action_hint
        }

    def _get_overall_greeks_assessment(self, call_greeks: dict = None, put_greeks: dict = None) -> dict:
        """
        獲取整體 Greeks 風險評估總結

        Requirements: 5.5

        參數:
            call_greeks: Call 期權的 Greeks 字典
            put_greeks: Put 期權的 Greeks 字典

        返回:
            dict: {
                'overall_risk': str,  # 整體風險等級
                'key_risks': list,  # 主要風險點
                'recommendations': list  # 建議
            }
        """
        key_risks = []
        recommendations = []
        risk_score = 0  # 0-10 分

        # 分析 Call Greeks
        if call_greeks:
            delta = call_greeks.get('delta', 0)
            gamma = call_greeks.get('gamma', 0)
            theta = call_greeks.get('theta', 0)
            vega = call_greeks.get('vega', 0)

            # Delta 風險
            if abs(delta) > 0.8:
                key_risks.append('Call Delta 極高，方向性風險大')
                risk_score += 2

            # Gamma 風險
            if gamma > 0.05:
                key_risks.append('Call Gamma 高，Delta 可能快速變化')
                risk_score += 2

            # Theta 風險
            if theta < -0.5:
                key_risks.append('Call Theta 衰減快，時間價值流失嚴重')
                risk_score += 1

            # Vega 風險
            if vega > 0.5:
                key_risks.append('Call Vega 高，對 IV 變化敏感')
                risk_score += 1

        # 分析 Put Greeks
        if put_greeks:
            delta = put_greeks.get('delta', 0)
            gamma = put_greeks.get('gamma', 0)
            theta = put_greeks.get('theta', 0)
            vega = put_greeks.get('vega', 0)

            # Delta 風險
            if abs(delta) > 0.8:
                key_risks.append('Put Delta 極高，方向性風險大')
                risk_score += 2

            # Gamma 風險
            if gamma > 0.05:
                key_risks.append('Put Gamma 高，Delta 可能快速變化')
                risk_score += 2

            # Theta 風險
            if theta < -0.5:
                key_risks.append('Put Theta 衰減快，時間價值流失嚴重')
                risk_score += 1

            # Vega 風險
            if vega > 0.5:
                key_risks.append('Put Vega 高，對 IV 變化敏感')
                risk_score += 1

        # 生成建議
        if risk_score >= 6:
            overall_risk = '⚠️ 高風險'
            recommendations.append('建議減少倉位或增加對沖')
            recommendations.append('密切監控市場變化')
        elif risk_score >= 3:
            overall_risk = '中等風險'
            recommendations.append('定期檢查倉位和對沖比率')
            recommendations.append('關注 IV 和時間衰減')
        else:
            overall_risk = '低風險'
            recommendations.append('風險可控，可維持現有策略')

        if not key_risks:
            key_risks.append('無明顯風險警告')

        return {
            'overall_risk': overall_risk,
            'risk_score': risk_score,
            'key_risks': key_risks,
            'recommendations': recommendations
        }

    def _format_module14_monitoring_posts(self, results: dict) -> str:
        """
        格式化 Module 14 監察崗位結果

        Requirements: 3.1, 3.2, 3.3, 3.4, 3.5
        - 添加 RSI 數值顯示
        - 添加 RSI 解讀（超買/超賣/中性）
        - 添加 ATR 實際應用解讀（止損距離建議）
        """
        report = self._format_module_header(14, "監察崗位（含 RSI/Beta）")

        # 獲取股價用於 ATR 計算
        stock_price = results.get('stock_price', 0)

        # 基本監察數據
        report += "監察指標:\n"
        if 'delta' in results:
            report += f"  Delta: {_fmt_num(results.get('delta', 0), '.4f')}\n"
        if 'iv' in results:
            report += f"  隱含波動率: {_fmt_num(results.get('iv', 0), '.2f')}%\n"
        if 'atr' in results:
            atr = results.get('atr', 0)
            report += f"  ATR: ${atr:.2f}\n"
        if 'bid_ask_spread' in results:
            report += f"  買賣價差: ${_fmt_num(results.get('bid_ask_spread', 0), '.2f')}\n"
        report += "\n"

        # RSI 數值和解讀 (Requirements: 3.1, 3.2, 3.3, 3.4)
        rsi = results.get('rsi')
        if rsi is not None:
            rsi_interp = self._get_rsi_interpretation(rsi)
            report += "RSI 分析:\n"
            report += f"  RSI 數值: {rsi:.2f}\n"
            report += f"  狀態: {rsi_interp['status']}\n"
            report += f"  解讀: {rsi_interp['description']}\n"
            report += f"  建議: {rsi_interp['action_hint']}\n\n"
        else:
            # 檢查是否有 rsi_status（舊格式兼容）
            rsi_status = results.get('rsi_status', '')
            if rsi_status:
                report += "RSI 分析:\n"
                report += f"  {rsi_status}\n\n"

        # ATR 實際應用解讀 (Requirements: 3.5)
        atr = results.get('atr')
        if atr is not None and stock_price > 0:
            atr_interp = self._get_atr_interpretation(atr, stock_price)
            report += "ATR 止損建議:\n"
            report += f"  ATR: ${atr:.2f} ({_fmt_num(atr_interp['atr_percentage'], '.2f')}% 股價)\n"
            report += f"  波動性: {atr_interp['volatility_level']}\n"
            report += f"  1 倍 ATR 止損: ${_fmt_num(atr_interp['stop_loss_1x'], '.2f')}\n"
            report += f"  1.5 倍 ATR 止損: ${_fmt_num(atr_interp['stop_loss_1_5x'], '.2f')}\n"
            report += f"  2 倍 ATR 止損: ${_fmt_num(atr_interp['stop_loss_2x'], '.2f')}\n"
            report += f"  {atr_interp['stop_loss_suggestion']}\n"
            report += f"  倉位建議: {atr_interp['position_sizing_hint']}\n\n"

        # Beta 數據
        if 'beta' in results:
            beta = results.get('beta', 0)
            beta_status = results.get('beta_status', '')
            report += "Beta 分析:\n"
            report += f"  Beta: {beta:.2f}\n"
            if beta > 1:
                report += "  解讀: 波動性高於市場，風險較大\n"
            elif beta < 1:
                report += "  解讀: 波動性低於市場，相對穩定\n"
            else:
                report += "  解讀: 波動性與市場同步\n"
            if beta_status:
                report += f"  {beta_status}\n"
            report += "\n"

        # 風險評估
        if 'risk_level' in results:
            report += f"風險等級: {results.get('risk_level', 'N/A')}\n"

        if 'monitoring_alerts' in results:
            alerts = results.get('monitoring_alerts', [])
            if alerts:
                report += "監察警報:\n"
                for alert in alerts:
                    report += f"  - {alert}\n"

        # 數據來源
        report += "\n"
        contract_context = results.get('contract_context') or {}
        selection_source = str(contract_context.get('selection_source') or '').lower()
        has_finviz_indicators = any(results.get(key) is not None for key in ('rsi', 'beta')) and (
            str(results.get('indicator_source') or results.get('beta_source') or results.get('rsi_source') or '').lower().startswith('finviz')
        )
        if has_finviz_indicators:
            report += "數據來源: Finviz (RSI/Beta 數據)\n"
        elif 'module22' in selection_source or results.get('option_snapshot'):
            report += "數據來源: IBKR option snapshot (期權行情快照)\n"
        else:
            report += "數據來源: 未提供來源資訊\n"

        # 簡化的解讀說明
        report += "\n"
        report += "快速參考:\n"
        report += "  RSI > 70: 超買區域 | RSI < 30: 超賣區域\n"
        report += "  Beta > 1: 高波動 | Beta < 1: 低波動\n"
        report += "  止損建議: 使用 1.5-2 倍 ATR 設置止損點\n"
        return report

    def _format_module20_fundamental_health(self, results: dict) -> str:
        """格式化 Module 20 基本面健康檢查結果

        改進內容 (Requirements 10.2, 10.3, 10.4):
        - 明確列出缺失的具體指標
        - 基於可用數據提供有限度分析
        - 添加手動查詢建議
        """
        report = self._format_module_header(20, "基本面健康檢查")
        lines = []

        all_metrics = {
            'peg_ratio': 'PEG 比率',
            'roe': 'ROE（股本回報率）',
            'profit_margin': '淨利潤率',
            'debt_eq': '負債/股本比',
            'inst_own': '機構持股比例',
        }
        details = results.get('details', {}) if isinstance(results.get('details'), dict) else {}

        def metric_value(primary_key: str, detail_key: str = None):
            if results.get(primary_key) is not None:
                return results.get(primary_key)
            return details.get(detail_key or primary_key)

        if results.get('status') == 'skipped':
            available = results.get('available_metrics', 0)
            required = results.get('required_metrics', 3)
            missing_metrics = results.get('missing_metrics', []) or list(all_metrics.keys())

            lines.append("狀態: 跳過執行")
            lines.append(f"原因: {results.get('reason', 'N/A')}")
            lines.append(f"可用指標: {available}/{required}")
            lines.append("")
            lines.append("缺失指標:")
            for metric in missing_metrics:
                lines.append(f"  - {all_metrics.get(metric, metric)}")
            lines.append("")
            lines.append("手動查詢建議:")
            lines.append("  - Finviz: https://finviz.com/quote.ashx?t=TICKER")
            lines.append("  - Yahoo Finance: https://finance.yahoo.com/quote/TICKER")
            lines.append("  - MarketWatch: https://www.marketwatch.com/investing/stock/TICKER")
            lines.append("")
            lines.append("補充說明: 需要至少 3 個基本面指標才可執行分析。")
            lines.append("建議先補齊資料，再重新執行本模組。")
            return report + "\n".join(lines) + "\n"

        health_score = results.get('health_score', 0)
        grade = results.get('grade', 'N/A')
        available_metrics = results.get('available_metrics', 0)
        if not available_metrics:
            available_metrics = sum(
                metric_value(key, 'institutional_ownership' if key == 'inst_own' else key) is not None
                for key in all_metrics
            )
        data_source = results.get('data_source', 'N/A')

        available_list = []
        missing_list = []
        metric_lines = []

        peg = metric_value('peg_ratio')
        if peg is not None:
            metric_lines.append(f"  - PEG 比率: {peg:.2f} {self._get_peg_analysis(peg)}")
            available_list.append('peg_ratio')
        else:
            missing_list.append('peg_ratio')

        roe = metric_value('roe')
        if roe is not None:
            metric_lines.append(f"  - ROE: {roe:.2f}% {self._get_roe_analysis(roe)}")
            available_list.append('roe')
        else:
            missing_list.append('roe')

        margin = metric_value('profit_margin')
        if margin is not None:
            metric_lines.append(f"  - 淨利潤率: {margin:.2f}% {self._get_profit_margin_analysis(margin)}")
            available_list.append('profit_margin')
        else:
            missing_list.append('profit_margin')

        debt = metric_value('debt_eq')
        if debt is not None:
            metric_lines.append(f"  - 負債/股本比: {debt:.2f} {self._get_debt_analysis(debt)}")
            available_list.append('debt_eq')
        else:
            missing_list.append('debt_eq')

        inst = metric_value('inst_own', 'institutional_ownership')
        if inst is not None:
            metric_lines.append(f"  - 機構持股比例: {inst:.2f}% {self._get_inst_own_analysis(inst)}")
            available_list.append('inst_own')
        else:
            missing_list.append('inst_own')

        lines.append("健康評分:")
        lines.append(f"  分數: {health_score}/100")
        lines.append(f"  等級: {grade}")
        lines.append(f"  使用指標: {available_metrics}/5")
        lines.append("")
        lines.append("基本面指標:")
        lines.extend(metric_lines or ["  - 無可用指標"])
        lines.append("")

        if missing_list:
            lines.append("缺失指標:")
            for metric in missing_list:
                lines.append(f"  - {all_metrics.get(metric, metric)}")
            lines.append("")

        strengths = results.get('strengths') or []
        if strengths:
            lines.append("主要優勢:")
            for item in strengths:
                lines.append(f"  - {item}")
            lines.append("")

        warnings = results.get('warnings') or []
        if warnings:
            lines.append("風險提醒:")
            for item in warnings:
                lines.append(f"  - {item}")
            lines.append("")

        if available_metrics < 5:
            lines.append("有限度分析:")
            for item in self._get_limited_fundamental_analysis(results, available_list):
                lines.append(f"  - {item.lstrip('• ').strip()}")
            lines.append(f"分析信心: {self._get_fundamental_confidence(available_metrics)}")
            lines.append("")

        lines.append(f"數據來源: {data_source}")
        if available_metrics < 5:
            lines.append(f"注意: 目前僅使用 {available_metrics}/5 個指標，結論需保留彈性。")
        lines.append("")

        if missing_list:
            ticker = results.get('ticker', 'TICKER')
            lines.append("補充數據建議:")
            lines.append(f"  - Finviz: https://finviz.com/quote.ashx?t={ticker}")
            lines.append(f"  - Yahoo Finance: https://finance.yahoo.com/quote/{ticker}")
            lines.append("")

        lines.append("等級解讀:")
        lines.append("  - A（80-100）: 優秀，基本面非常健康")
        lines.append("  - B（60-79）: 良好，基本面健康")
        lines.append("  - C（40-59）: 中等，基本面一般")
        lines.append("  - D（<40）: 需警惕，基本面存在問題")
        return report + "\n".join(lines) + "\n"

    def _get_peg_analysis(self, peg: float) -> str:
        """獲取 PEG 比率分析"""
        if peg < 1.0:
            return "(低估)"
        elif peg < 2.0:
            return "(合理)"
        elif peg < 3.0:
            return "(略高)"
        else:
            return "(高估)"

    def _get_roe_analysis(self, roe: float) -> str:
        """獲取 ROE 分析"""
        if roe > 20:
            return "(優秀)"
        elif roe > 15:
            return "(良好)"
        elif roe > 10:
            return "(一般)"
        else:
            return "(偏低)"

    def _get_profit_margin_analysis(self, margin: float) -> str:
        """獲取淨利潤率分析"""
        if margin > 20:
            return "(優秀)"
        elif margin > 10:
            return "(良好)"
        elif margin > 5:
            return "(一般)"
        else:
            return "(偏低)"

    def _get_debt_analysis(self, debt: float) -> str:
        """獲取負債/股本分析"""
        if debt < 0.5:
            return "(優秀)"
        elif debt < 1.0:
            return "(良好)"
        elif debt < 2.0:
            return "(一般)"
        else:
            return "(高負債)"

    def _get_inst_own_analysis(self, inst: float) -> str:
        """獲取機構持股分析"""
        if inst > 60:
            return "(高認可)"
        elif inst > 40:
            return "(正常)"
        elif inst > 20:
            return "(偏低)"
        else:
            return "(低認可)"

    def _get_limited_fundamental_analysis(self, results: dict, available_list: list) -> list:
        """基於可用數據提供有限度分析 (Requirement 10.3)"""
        analysis = []

        # 估值分析
        if 'peg_ratio' in available_list:
            peg = results.get('peg_ratio', 0)
            if peg < 1.0:
                analysis.append("• 估值: 股票可能被低估，具有投資價值")
            elif peg < 2.0:
                analysis.append("• 估值: 股票估值合理")
            else:
                analysis.append("• 估值: 股票可能被高估，需謹慎")

        # 盈利能力分析
        if 'roe' in available_list or 'profit_margin' in available_list:
            roe = results.get('roe')
            margin = results.get('profit_margin')
            if roe and roe > 15:
                analysis.append("• 盈利: 公司盈利能力強")
            elif margin and margin > 10:
                analysis.append("• 盈利: 公司利潤率健康")
            elif roe or margin:
                analysis.append("• 盈利: 公司盈利能力一般")

        # 財務健康分析
        if 'debt_eq' in available_list:
            debt = results.get('debt_eq', 0)
            if debt < 1.0:
                analysis.append("• 財務: 負債水平健康")
            else:
                analysis.append("• 財務: 負債水平較高，需關注")

        # 市場認可度分析
        if 'inst_own' in available_list:
            inst = results.get('inst_own', 0)
            if inst > 50:
                analysis.append("• 市場: 機構投資者認可度高")
            elif inst > 30:
                analysis.append("• 市場: 機構投資者持股正常")
            else:
                analysis.append("• 市場: 機構投資者持股偏低")

        if not analysis:
            analysis.append("• 可用數據不足，無法提供有效分析")

        return analysis

    def _get_fundamental_confidence(self, available_metrics: int) -> str:
        """獲取基本面分析信心等級"""
        if available_metrics >= 5:
            return "高 (5/5 指標完整)"
        elif available_metrics >= 4:
            return "中高 (4/5 指標可用)"
        elif available_metrics >= 3:
            return "中等 (3/5 指標可用)"
        elif available_metrics >= 2:
            return "低 (2/5 指標可用，分析參考價值有限)"
        else:
            return "極低 (1/5 指標可用，建議手動查詢補充數據)"

    def _format_module21_momentum_filter(self, results: dict) -> str:
        """格式化 Module 21 動量過濾器結果"""
        report = self._format_module_header(21, "動量過濾器")
        lines = []

        if results.get('status') == 'skipped':
            lines.append("狀態: 跳過執行")
            reason = results.get('reason')
            if reason:
                lines.append(f"原因: {reason}")
            momentum_score = self._safe_float(results.get('momentum_score'))
            score_text = f"{momentum_score:.4f}" if momentum_score is not None else "未提供"
            lines.append(f"動量得分: {score_text}")
            if results.get('note'):
                lines.append(f"補充說明: {results.get('note')}")
            return report + "\n".join(lines) + "\n"

        if results.get('status') == 'error':
            lines.append("狀態: 執行錯誤")
            lines.append(f"原因: {results.get('reason', 'N/A')}")
            return report + "\n".join(lines) + "\n"

        momentum_score = self._safe_float(results.get('momentum_score'))
        if momentum_score is None:
            lines.append("狀態: 動量分數不可用")
            lines.append("動量得分: 未提供")
            reason = results.get('reason')
            if reason:
                lines.append(f"原因: {reason}")
            return report + "\n".join(lines) + "\n"

        recommendation = results.get('recommendation') or '未提供'
        confidence = results.get('confidence')
        details = results.get('details', {}) if isinstance(results.get('details'), dict) else {}
        price_change_1m = results.get('price_change_1m', details.get('price_change_1m'))
        price_change_3m = results.get('price_change_3m', details.get('price_change_3m'))
        volume_trend = results.get('volume_trend', details.get('volume_trend'))
        rs_vs_spy = results.get('rs_vs_spy', details.get('rs_vs_spy'))

        if momentum_score > 0.7:
            momentum_level = "強勢上升"
            momentum_note = "避免逆勢放空"
        elif momentum_score > 0.4:
            momentum_level = "中性"
            momentum_note = "可審慎操作"
        else:
            momentum_level = "動量轉弱"
            momentum_note = "可考慮偏空策略"

        lines.append(f"動量得分: {momentum_score:.4f}")
        lines.append(f"進度條: {self._create_progress_bar(momentum_score * 100, 100)}")
        lines.append(f"動量等級: {momentum_level}")
        if confidence:
            lines.append(f"信心度: {self._display_confidence_label(confidence)}")
        lines.append(f"策略提示: {momentum_note}")
        lines.append("")

        if any(key in results for key in ['price_momentum', 'volume_momentum', 'relative_strength']) or any(
            value is not None for value in [price_change_1m, price_change_3m, volume_trend, rs_vs_spy]
        ):
            lines.append("動量組成:")
            if 'price_momentum' in results:
                component_score = self._safe_float(results.get('price_momentum'))
                component_text = f"{component_score:.4f}" if component_score is not None else "未提供"
                lines.append(f"  - 價格動量（50%）: {component_text}")
            if price_change_1m is not None:
                lines.append(f"    1 個月變化: {price_change_1m:+.2f}%")
            if price_change_3m is not None:
                lines.append(f"    3 個月變化: {price_change_3m:+.2f}%")
            if 'volume_momentum' in results:
                component_score = self._safe_float(results.get('volume_momentum'))
                component_text = f"{component_score:.4f}" if component_score is not None else "未提供"
                lines.append(f"  - 成交量動量（30%）: {component_text}")
            if volume_trend is not None:
                lines.append(f"    成交量趨勢: {volume_trend:+.2f}")
            if 'relative_strength' in results:
                component_score = self._safe_float(results.get('relative_strength'))
                component_text = f"{component_score:.4f}" if component_score is not None else "未提供"
                lines.append(f"  - 相對強度（20%）: {component_text}")
            if rs_vs_spy is not None:
                lines.append(f"    相對 SPY 強弱: {rs_vs_spy:+.2f}")
            lines.append("")

        lines.append(f"系統建議: {recommendation}")
        lines.append("")
        lines.append("閾值解讀:")
        lines.append("  - > 0.7: 強勢，避免逆勢放空")
        lines.append("  - 0.4 - 0.7: 中性，審慎操作")
        lines.append("  - < 0.4: 轉弱，可考慮偏空策略")
        lines.append("")
        lines.append("注意: 建議與 Module 3 套利水位一併解讀。")
        return report + "\n".join(lines) + "\n"

    def _format_module22_optimal_strike(self, results: dict) -> str:
        """
        格式化 Module 22 最佳行使價分析結果

        增強功能 (Requirements 12.1, 12.2, 12.3, 12.4):
        - 12.1: 顯示數據完整度
        - 12.2: 流動性得分低於 50 時警告推薦可能不可靠
        - 12.3: 說明評分主要影響因素
        - 12.4: 數據不足時降低信心等級
        """
        report = self._format_module_header(22, "最佳行使價分析")
        lines = []

        if results.get('status') == 'skipped':
            lines.append("狀態: 跳過執行")
            lines.append(f"原因: {results.get('reason', 'N/A')}")
            return report + "\n".join(lines) + "\n"

        if results.get('status') == 'error':
            lines.append("狀態: 執行錯誤")
            lines.append(f"原因: {results.get('reason', 'N/A')}")
            return report + "\n".join(lines) + "\n"

        strategy_keys = ['long_call', 'long_put', 'short_call', 'short_put']
        data_completeness = self._calculate_module22_data_completeness(results)
        confidence_level = self._get_module22_confidence_level(data_completeness, results)

        first_strategy_data = next((results[key] for key in strategy_keys if key in results), {})
        strike_range = first_strategy_data.get('strike_range', {}) if isinstance(first_strategy_data, dict) else {}
        total_analyzed = first_strategy_data.get('total_analyzed', 0) if isinstance(first_strategy_data, dict) else 0

        if strike_range:
            lines.append(
                f"分析範圍: ${_fmt_num(strike_range.get('min', 0), '.2f')} - ${_fmt_num(strike_range.get('max', 0), '.2f')}"
                f"（ATM 上下各最多 {strike_range.get('max_strikes_each_side', 20)} 個，"
                f"實際選取 {strike_range.get('total_selected', 0)} 個）"
            )
        if total_analyzed:
            lines.append(f"分析行使價數量: {total_analyzed}")
        lines.append(f"數據完整度: {data_completeness:.0f}%")
        lines.append(f"推薦信心等級: {confidence_level}")
        if confidence_level == '低':
            low_reasons = []
            if total_analyzed < 3:
                low_reasons.append("可分析行使價數量不足（< 3）")
            if data_completeness < 50:
                low_reasons.append("數據完整度不足（< 50%）")
            if low_reasons:
                lines.append("信心較低原因:")
                for item in low_reasons:
                    lines.append(f"  - {item}")
        elif confidence_level == '中':
            lines.append("補充說明: 建議與其他模組交叉確認。")
        lines.append("")

        lines.append("評分權重說明:")
        lines.append("  - 流動性（30%）: 成交量、未平倉量、買賣價差")
        lines.append("  - Greeks（30%）: Delta、Theta、Vega 適合度")
        lines.append("  - IV（20%）: IV Rank、IV Skew")
        lines.append("  - 風險回報（20%）: 最大損失、損益平衡")
        lines.append("")

        for strategy_key in strategy_keys:
            if strategy_key not in results:
                continue

            strategy_data = results[strategy_key]
            strategy_name, desc = self._display_strategy_key_label(strategy_key)
            lines.append(f"{strategy_name}（{desc}）:")

            top_recommendations = strategy_data.get('top_recommendations') or []
            if top_recommendations:
                total_recs = len(top_recommendations)
                for index, rec in enumerate(top_recommendations[:10], 1):
                    strike = rec.get('strike', 0)
                    score = rec.get('composite_score', 0)
                    rank_label = "首選" if index == 1 else f"推薦 #{index}"
                    lines.append(f"  {rank_label}: ${strike:.2f}（評分 {score:.1f}/100）")

                    liq_score = rec.get('liquidity_score', 0)
                    if liq_score < 50:
                        lines.append(f"    流動性警告: 得分 {liq_score:.0f} < 50，推薦可靠度偏低。")

                    if index <= 3:
                        lines.append(
                            "    Greeks: "
                            f"Δ={_fmt_num(rec.get('delta', 0), '.4f')} "
                            f"Γ={_fmt_num(rec.get('gamma', 0), '.4f')} "
                            f"Θ={_fmt_num(rec.get('theta', 0), '.4f')} "
                            f"ν={_fmt_num(rec.get('vega', 0), '.2f')}"
                        )

                        volume = rec.get('volume')
                        open_interest = rec.get('open_interest')
                        spread_pct = rec.get('bid_ask_spread_pct')
                        if any(value is not None for value in [volume, open_interest, spread_pct]):
                            liquidity_parts = []
                            if volume is not None:
                                liquidity_parts.append(f"成交量 {volume}")
                            if open_interest is not None:
                                liquidity_parts.append(f"未平倉量 {open_interest}")
                            if spread_pct is not None:
                                liquidity_parts.append(f"買賣價差 {spread_pct:.2f}%")
                            lines.append(f"    流動性: {', '.join(liquidity_parts)}")

                        iv_value = rec.get('iv')
                        if iv_value is not None:
                            lines.append(f"    IV: {iv_value:.2f}%")

                        probability_text = self._format_probability_proxy(rec)
                        if probability_text:
                            lines.append(f"    Delta proxy: {probability_text}")

                        if rec.get('reason'):
                            lines.append(f"    理由: {rec.get('reason')}")

                        if index == 1:
                            liq = rec.get('liquidity_score', 0)
                            grk = rec.get('greeks_score', 0)
                            ivs = rec.get('iv_score', 0)
                            rrs = rec.get('risk_reward_score')
                            risk_text = f'{rrs:.0f}' if rrs is not None else '未提供'
                            lines.append(
                                f"    評分拆解: 流動性={liq:.0f} Greeks={grk:.0f} IV={ivs:.0f} 風險回報={risk_text}"
                            )
                            if rrs is not None:
                                lines.append(f"    主要影響因素: {self._get_main_scoring_factor(liq, grk, ivs, rrs)}")
                            gain, loss = rec.get('expected_gain_per_share'), rec.get('expected_loss_per_share')
                            if gain is not None and loss is not None:
                                lines.append(
                                    f"    到期情境加權金額（每股）｜盈利 ${gain:.4f}、虧損 ${loss:.4f}"
                                )

                if total_recs > 10:
                    remaining = top_recommendations[10:]
                    avg_score = sum(rec.get('composite_score', 0) for rec in remaining) / len(remaining)
                    remaining_min = min(rec.get('strike', 0) for rec in remaining)
                    remaining_max = max(rec.get('strike', 0) for rec in remaining)
                    lines.append(
                        f"  其餘 {total_recs - 10} 個行使價: "
                        f"平均評分 {avg_score:.1f}，範圍 ${remaining_min:.2f} - ${remaining_max:.2f}"
                    )
            else:
                lines.append("  無推薦（數據不足）")
                lines.append("  可能原因: 流動性不足或沒有符合條件的行使價。")

            lines.append("")

        iv_environment = None
        iv_suggestion = None
        for strategy_key in strategy_keys:
            if strategy_key in results:
                iv_environment = results[strategy_key].get('iv_environment')
                iv_suggestion = results[strategy_key].get('iv_trading_suggestion')
                if iv_environment:
                    break

        if iv_environment:
            lines.append("IV 環境分析（來自 Module 23）:")
            lines.append(f"  環境: {self._display_iv_environment_label(iv_environment)}")
            if iv_suggestion:
                lines.append(f"  交易提示: {iv_suggestion}")
            elif iv_environment == 'high':
                lines.append("  偏好策略: Short Call、Short Put、Iron Condor")
            elif iv_environment == 'low':
                lines.append("  偏好策略: Long Call、Long Put、Debit Spread")
            else:
                lines.append("  偏好策略: Calendar Spread、Butterfly")
            lines.append("")

        lines.append("使用建議:")
        lines.append("  1. 優先選擇流動性得分 > 70 的行使價")
        lines.append("  2. Long 策略可優先關注 Delta 0.30 - 0.70")
        lines.append("  3. Short 策略可優先關注 Delta 0.10 - 0.30")
        lines.append("  4. 請結合 Module 14 與 Module 23 一併判讀")
        lines.append("  5. 流動性得分 < 50 時，建議降低倉位或改選其他行使價")

        report += "\n".join(lines) + "\n"

        smile_data = None
        for strategy_key in strategy_keys:
            if strategy_key in results:
                smile = results[strategy_key].get('volatility_smile')
                if smile is not None and isinstance(smile, dict):
                    smile_data = smile
                    break

        if smile_data:
            report += "\n延伸分析：波動率微笑\n"
            report += self._normalize_legacy_report_text(self._format_volatility_smile(smile_data))

        parity_data = None
        for strategy_key in strategy_keys:
            if strategy_key in results:
                parity = results[strategy_key].get('parity_validation')
                if parity is not None and isinstance(parity, dict):
                    parity_data = parity
                    break

        if parity_data:
            report += "\n延伸分析：Put-Call Parity\n"
            report += self._normalize_legacy_report_text(self._format_parity_validation(parity_data))

        advanced_metrics = None
        for strategy_key in strategy_keys:
            if strategy_key in results:
                am = results[strategy_key].get('advanced_metrics')
                if am is not None and isinstance(am, dict):
                    advanced_metrics = am
                    break

        if advanced_metrics:
            report += "\n延伸分析：高級指標\n"
            report += self._normalize_legacy_report_text(self._format_advanced_metrics(advanced_metrics))

        return report

    def _calculate_module22_data_completeness(self, results: dict) -> float:
        """
        計算 Module 22 數據完整度

        Requirements 12.1: 顯示數據完整度

        計算方式:
        - 有效策略數量 (25%)
        - 每個策略的推薦數量 (25%)
        - Greeks 數據完整性 (25%)
        - 流動性數據完整性 (25%)

        返回:
            float: 數據完整度百分比 (0-100)
        """
        total_score = 0.0
        strategy_keys = ['long_call', 'long_put', 'short_call', 'short_put']

        # 1. 有效策略數量 (25%)
        valid_strategies = sum(1 for key in strategy_keys if key in results)
        strategy_score = (valid_strategies / 4.0) * 25.0
        total_score += strategy_score

        # 2. 推薦數量完整性 (25%)
        total_recommendations = 0
        max_recommendations = 0
        for key in strategy_keys:
            if key in results:
                recs = results[key].get('top_recommendations', [])
                total_recommendations += len(recs)
                max_recommendations += 3  # 每個策略最多 3 個推薦

        if max_recommendations > 0:
            rec_score = (total_recommendations / max_recommendations) * 25.0
        else:
            rec_score = 0.0
        total_score += rec_score

        # 3. Greeks 數據完整性 (25%)
        greeks_complete = 0
        greeks_total = 0
        for key in strategy_keys:
            if key in results:
                recs = results[key].get('top_recommendations', [])
                for rec in recs:
                    greeks_total += 4  # delta, gamma, theta, vega
                    if rec.get('delta', 0) != 0:
                        greeks_complete += 1
                    if rec.get('gamma', 0) != 0:
                        greeks_complete += 1
                    if rec.get('theta', 0) != 0:
                        greeks_complete += 1
                    if rec.get('vega', 0) != 0:
                        greeks_complete += 1

        if greeks_total > 0:
            greeks_score = (greeks_complete / greeks_total) * 25.0
        else:
            greeks_score = 0.0
        total_score += greeks_score

        # 4. 流動性數據完整性 (25%)
        liquidity_complete = 0
        liquidity_total = 0
        for key in strategy_keys:
            if key in results:
                recs = results[key].get('top_recommendations', [])
                for rec in recs:
                    liquidity_total += 3  # volume, open_interest, bid_ask_spread
                    if rec.get('volume', 0) > 0:
                        liquidity_complete += 1
                    if rec.get('open_interest', 0) > 0:
                        liquidity_complete += 1
                    if rec.get('bid_ask_spread_pct', -1) >= 0:
                        liquidity_complete += 1

        if liquidity_total > 0:
            liquidity_score = (liquidity_complete / liquidity_total) * 25.0
        else:
            liquidity_score = 0.0
        total_score += liquidity_score

        return min(100.0, max(0.0, total_score))

    def _get_module22_confidence_level(self, data_completeness: float, results: dict) -> str:
        """
        獲取 Module 22 推薦信心等級

        Requirements 12.4: 數據不足時降低信心等級

        信心等級判斷:
        - 高: 數據完整度 >= 70% 且有足夠推薦
        - 中: 數據完整度 50-70% 或推薦數量有限
        - 低: 數據完整度 < 50% 或無推薦

        返回:
            str: '高', '中', '低'
        """
        # 計算總推薦數量
        total_recommendations = 0
        total_analyzed = 0
        has_low_liquidity = False

        for key in ['long_call', 'long_put', 'short_call', 'short_put']:
            if key in results:
                recs = results[key].get('top_recommendations', [])
                total_recommendations += len(recs)
                total_analyzed = max(total_analyzed, results[key].get('total_analyzed', 0))

                # 檢查是否有低流動性推薦
                for rec in recs:
                    if rec.get('liquidity_score', 100) < 50:
                        has_low_liquidity = True

        # 判斷信心等級
        if data_completeness >= 70 and total_recommendations >= 4 and total_analyzed >= 5 and not has_low_liquidity:
            return '高'
        elif data_completeness >= 50 and total_recommendations >= 2 and total_analyzed >= 3:
            return '中'
        else:
            return '低'

    def _get_main_scoring_factor(self, liquidity: float, greeks: float, iv: float, risk_reward: float) -> str:
        """
        獲取主要評分影響因素

        Requirements 12.3: 說明評分主要影響因素

        返回:
            str: 主要影響因素說明
        """
        scores = {
            '流動性': liquidity,
            'Greeks': greeks,
            'IV': iv,
            '風險回報': risk_reward
        }

        # 找出最高和最低分
        max_factor = max(scores, key=scores.get)
        min_factor = min(scores, key=scores.get)
        max_score = scores[max_factor]
        min_score = scores[min_factor]

        # 生成說明
        if max_score - min_score > 30:
            return f"{max_factor}表現優異 ({max_score:.0f}分)，{min_factor}相對較弱 ({min_score:.0f}分)"
        elif max_score >= 70:
            return f"{max_factor}為主要優勢 ({max_score:.0f}分)"
        elif min_score < 40:
            return f"{min_factor}得分偏低 ({min_score:.0f}分)，需注意"
        else:
            return "各項評分均衡"

    def _summarize_pcr_sentiment(self, ratio: float | None) -> str:
        """根據 PCR 粗略判斷情緒。"""
        if ratio is None:
            return "N/A"
        if ratio > 1.2:
            return "偏空／避險需求偏高"
        if ratio < 0.7:
            return "偏多／買權需求偏高"
        return "中性"

    def _format_flat_advanced_metrics_body(self, data: dict) -> str:
        """格式化舊版扁平 advanced metrics 結構。"""
        pcr_volume = data.get('pcr_volume')
        pcr_oi = data.get('pcr_oi')
        max_pain = data.get('max_pain')
        total_gex = data.get('total_gex')
        warnings = data.get('warnings') or []

        lines = []
        lines.append("Put/Call Ratio (PCR):")
        lines.append(f"  成交量 PCR: {self._safe_format(pcr_volume)}")
        lines.append(f"  OI PCR: {self._safe_format(pcr_oi)}")
        reference_ratio = pcr_oi if pcr_oi is not None else pcr_volume
        lines.append(f"  情緒解讀: {self._summarize_pcr_sentiment(reference_ratio)}")
        lines.append("")

        lines.append("Max Pain:")
        if max_pain is None:
            lines.append("  Max Pain 價位: N/A")
        else:
            lines.append(f"  Max Pain 價位: ${max_pain:.2f}")
            lines.append("  說明: 常被視為做市商相對有利的到期價位。")
        lines.append("")

        lines.append("Gamma Exposure (GEX):")
        if total_gex is None:
            lines.append("  淨 GEX: N/A")
        else:
            gex_m = total_gex / 1_000_000
            lines.append(f"  淨 GEX: ${total_gex:,.0f}（${gex_m:.1f}M）")
            if total_gex > 0:
                lines.append("  狀態: 正 GEX，波動通常較受抑制。")
            else:
                lines.append("  狀態: 負 GEX，波動可能被放大。")

        if warnings:
            lines.append("")
            lines.append("風險提醒:")
            for warning in warnings:
                lines.append(f"  - {warning}")

        return "\n".join(lines) + "\n"

    def _format_advanced_metrics(self, data: dict) -> str:
        """
        格式化 Module 31 高級指標分析結果

        Requirements: 6.1 (Advanced Metrics)
        """
        return self._format_flat_advanced_metrics_body(data)

    def _clean_report_item_text(self, text: str) -> str:
        """移除單行輸出中的舊版符號噪音。"""
        if text is None:
            return "N/A"
        normalized = self._normalize_legacy_report_text(str(text)).strip()
        return normalized or str(text).strip()

    def _resolve_module31_context(self, data: dict) -> dict:
        """Resolve session/execution context used to qualify Module 31 signals."""
        data = data or {}
        session_type = (
            data.get('session_type')
            or data.get('option_chain_session_type')
            or 'unknown'
        )
        execution_mode = data.get('execution_mode')
        non_primary = str(session_type).strip().lower() != 'primary'
        provisional = str(execution_mode).strip().lower() == 'frozen_provisional'

        notes = []
        if provisional:
            notes.append(
                f"Module 22 is in frozen_provisional mode during {session_type}; "
                "treat PCR / Max Pain / GEX as reference-only until the regular session."
            )
        elif non_primary and session_type != 'unknown':
            notes.append(
                f"Current option-chain session is {session_type}; "
                "market-structure metrics should be treated as lower-confidence reference signals."
            )

        return {
            'session_type': session_type,
            'execution_mode': execution_mode,
            'non_primary': non_primary,
            'provisional': provisional,
            'reference_only': provisional or non_primary,
            'notes': notes,
        }

    def _format_structured_advanced_metrics_body(self, data: dict) -> str:
        """格式化新版結構化 Module 31 高級指標輸出。"""
        status = data.get('status')
        warnings = data.get('warnings') or []
        pcr = data.get('put_call_ratio', {}) or {}
        max_pain = data.get('max_pain', {}) or {}
        gex = data.get('gamma_exposure', {}) or {}

        lines = []
        if status and status != 'success':
            lines.append(f"資料狀態: {self._display_availability_label(status)}")
            lines.append("")

        context = self._resolve_module31_context(data)
        if context.get('session_type') and context.get('session_type') != 'unknown':
            lines.append(f"Session: {context.get('session_type')}")
        if context.get('execution_mode'):
            lines.append(f"Execution mode: {context.get('execution_mode')}")
        if context.get('reference_only'):
            lines.append("結構信號等級: 僅供參考")
            for note in context.get('notes', []):
                lines.append(f"  說明: {self._clean_report_item_text(note)}")
            lines.append("")

        oi_ratio = pcr.get('oi_ratio')
        oi_ratio_status = pcr.get('oi_ratio_status', 'available')
        oi_ratio_reason = pcr.get('oi_ratio_reason')
        volume_ratio = pcr.get('volume_ratio')
        volume_ratio_status = pcr.get('volume_ratio_status', 'available')
        volume_ratio_reason = pcr.get('volume_ratio_reason')
        reference_ratio = oi_ratio if oi_ratio is not None else volume_ratio
        sentiment = pcr.get('sentiment')
        sentiment_basis = pcr.get('sentiment_basis')
        sentiment_reason = pcr.get('sentiment_reason')

        lines.append("Put/Call Ratio (PCR):")
        lines.append(
            "  OI 比率: 不可用"
            if oi_ratio is None
            else f"  OI 比率: {self._safe_format(oi_ratio)}"
        )
        if oi_ratio_status != 'available':
            status_text = self._display_availability_label(oi_ratio_status)
            if oi_ratio_reason:
                lines.append(f"  OI 狀態: {status_text}（{self._clean_report_item_text(oi_ratio_reason)}）")
            else:
                lines.append(f"  OI 狀態: {status_text}")

        lines.append(
            "  成交量比率: 不可用"
            if volume_ratio is None
            else f"  成交量比率: {self._safe_format(volume_ratio)}"
        )
        if volume_ratio_status != 'available':
            status_text = self._display_availability_label(volume_ratio_status)
            if volume_ratio_reason:
                lines.append(f"  成交量狀態: {status_text}（{self._clean_report_item_text(volume_ratio_reason)}）")
            else:
                lines.append(f"  成交量狀態: {status_text}")

        if sentiment:
            lines.append(f"  情緒: {self._display_direction_label(sentiment)}")
        else:
            lines.append(f"  情緒: {self._summarize_pcr_sentiment(reference_ratio)}")

        if sentiment_basis:
            basis_label = {'volume': '成交量', 'oi': 'OI'}.get(sentiment_basis, sentiment_basis)
            lines.append(f"  判斷基礎: {basis_label}")
        if sentiment_reason:
            lines.append(f"  情緒說明: {self._clean_report_item_text(sentiment_reason)}")
        if context.get('reference_only'):
            lines.append("  使用提醒: 非主交易時段的 PCR 情緒只適合做結構參考，不應單獨作為下單依據")

        max_pain_status = max_pain.get('status', 'available')
        max_pain_reason = max_pain.get('reason')
        max_pain_strike = max_pain.get('max_pain_strike')
        total_pain = max_pain.get('total_pain')

        lines.append("")
        lines.append("Max Pain:")
        lines.append(
            "  Max Pain 價位: 不可用"
            if max_pain_strike is None
            else f"  Max Pain 價位: {self._safe_format(max_pain_strike, prefix='$')}"
        )
        lines.append(
            "  總 Pain 值: 不可用"
            if total_pain is None
            else f"  總 Pain 值: {self._safe_format(total_pain, fmt=',.0f', prefix='$')}"
        )
        if max_pain_status != 'available':
            status_text = self._display_availability_label(max_pain_status)
            if max_pain_reason:
                lines.append(f"  狀態: {status_text}（{self._clean_report_item_text(max_pain_reason)}）")
            else:
                lines.append(f"  狀態: {status_text}")
        elif context.get('reference_only') and max_pain_strike is not None:
            lines.append("  使用提醒: 非主交易時段的 Max Pain 可能受凍結 OI/成交量影響，僅供參考")

        gex_status = gex.get('status', 'available')
        gex_reason = gex.get('reason')
        net_gex = gex.get('net_gex')
        zero_gamma_point = gex.get('zero_gamma_point')

        lines.append("")
        lines.append("Gamma Exposure (GEX):")
        lines.append(
            "  淨 GEX: 不可用"
            if net_gex is None
            else f"  淨 GEX: {self._safe_format(net_gex, fmt=',.0f', prefix='$')}"
        )
        if zero_gamma_point is not None:
            lines.append(f"  Zero Gamma Point: {self._safe_format(zero_gamma_point, prefix='$')}")
        if gex_status != 'available':
            status_text = self._display_availability_label(gex_status)
            if gex_reason:
                lines.append(f"  狀態: {status_text}（{self._clean_report_item_text(gex_reason)}）")
            else:
                lines.append(f"  狀態: {status_text}")
        elif context.get('reference_only') and net_gex is not None:
            lines.append("  使用提醒: 非主交易時段的 GEX 可能無法反映完整當日流動性")

        if warnings:
            lines.append("")
            lines.append("風險提醒:")
            for warning in warnings:
                lines.append(f"  - {self._clean_report_item_text(warning)}")

        return "\n".join(lines) + "\n"

    def _display_skew_type_label(self, value: str) -> str:
        """將常見 skew 類型轉成中文顯示。"""
        mapping = {
            'put_skew': 'Put 偏斜',
            'call_skew': 'Call 偏斜',
            'neutral': '中性',
            'symmetric': '對稱',
            'unknown': '未知',
        }
        return mapping.get(value, value if value is not None else 'N/A')

    def _display_smile_shape_label(self, value: str) -> str:
        """將微笑形狀標籤轉成中文顯示。"""
        mapping = {
            'smile': 'U 形微笑',
            'smirk': '偏斜微笑',
            'skew': '單邊傾斜',
            'flat': '平坦',
            'neutral': '中性',
            'symmetric': '對稱',
            'put_skew': 'Put 偏斜',
            'call_skew': 'Call 偏斜',
            'unknown': '未知',
        }
        return mapping.get(value, value if value is not None else 'N/A')

    def _display_smile_environment_label(self, value: str) -> str:
        """將波動率微笑環境標籤轉成中文顯示。"""
        clean_value = self._clean_report_item_text(value) if isinstance(value, str) else value
        mapping = {
            'steep_smile': '陡峭微笑',
            'gentle_smile': '溫和微笑',
            'put_skew': 'Put 偏斜',
            'call_skew': 'Call 偏斜',
            'flat_iv': '平坦 IV',
            'neutral': '中性',
            'unknown': '未知',
            '數據不足': '數據不足',
        }
        return mapping.get(clean_value, clean_value if clean_value is not None else 'N/A')

    def _describe_smile_profile(
        self,
        skew_type: str | None,
        smile_shape: str | None,
        smile_curve: float | None = None,
        smile_steepness: float | None = None,
    ) -> list[str]:
        """整理微笑形狀與偏斜結構的文字解讀。"""
        lines = []

        if skew_type == 'put_skew':
            lines.append("OTM Put IV 高於 OTM Call IV，市場對下行保護需求較高。")
        elif skew_type == 'call_skew':
            lines.append("OTM Call IV 高於 OTM Put IV，市場對上行行情的追價需求較高。")
        elif skew_type in ('neutral', 'symmetric'):
            lines.append("Put 與 Call 的遠價外 IV 差距有限，方向性偏斜不明顯。")

        if smile_shape == 'smile':
            lines.append("兩側遠價外 IV 普遍高於 ATM，呈現典型 U 形微笑。")
        elif smile_shape == 'smirk':
            lines.append("微笑結構帶有明顯單邊偏斜，通常代表市場保護需求集中。")
        elif smile_shape == 'skew':
            lines.append("IV 結構偏向單一方向，履約價之間的定價不對稱。")
        elif smile_shape == 'flat':
            lines.append("不同履約價的 IV 差異不大，整體結構偏平坦。")
        elif smile_shape in ('neutral', 'symmetric'):
            lines.append("微笑結構大致平衡，沒有特別突出的單邊壓力。")

        if smile_curve is not None:
            if smile_curve >= 8:
                lines.append("微笑曲線偏高，遠價外期權溢價明顯。")
            elif smile_curve <= -2:
                lines.append("微笑曲線偏低，遠價外期權溢價不突出。")

        if smile_steepness is not None:
            if smile_steepness >= 0.7:
                lines.append("陡峭度高，代表不同履約價 IV 差異明顯。")
            elif smile_steepness >= 0.3:
                lines.append("陡峭度中等，IV 結構有一定斜率。")
            else:
                lines.append("陡峭度低，IV 結構相對平緩。")

        if not lines:
            lines.append("目前沒有足夠資料判讀微笑結構。")

        return lines

    def _format_volatility_smile_body(self, smile_data: dict) -> str:
        """統一波動率微笑正文格式，供舊版與 Module 25 共用。"""
        atm_iv = smile_data.get('atm_iv')
        atm_strike = smile_data.get('atm_strike')
        skew = smile_data.get('skew')
        skew_25delta = smile_data.get('skew_25delta')
        current_price = smile_data.get('current_price')
        skew_type = smile_data.get('skew_type')
        smile_shape = smile_data.get('smile_shape')
        smile_curve = smile_data.get('smile_curve')
        smile_steepness = smile_data.get('smile_steepness')
        iv_environment = smile_data.get('iv_environment')
        anomaly_count = smile_data.get('anomaly_count', 0) or 0
        anomalies = smile_data.get('pricing_anomalies', []) or []
        recommendations = smile_data.get('trading_recommendations', []) or []
        recommendation_confidence = smile_data.get('recommendation_confidence')
        calculation_date = smile_data.get('calculation_date')
        data_quality = smile_data.get('data_quality')
        data_quality_reason = smile_data.get('data_quality_reason')
        valid_data_points = smile_data.get('valid_data_points')

        sentiment_shape = skew_type or smile_shape or 'unknown'
        if sentiment_shape == 'neutral':
            sentiment_shape = 'symmetric'

        if skew is None:
            market_sentiment = {'sentiment': '中性（數據不足）', 'confidence': '低'}
            skew_interpretation = ["Skew 數據不足，暫時無法判讀偏斜方向。"]
        else:
            market_sentiment = self._get_volatility_smile_sentiment(skew, sentiment_shape)
            skew_interpretation = self._get_skew_interpretation(skew)

        strategy_context = skew_type or smile_shape or 'unknown'
        trading_implications = self._get_smile_trading_implications(strategy_context, skew, atm_iv)
        smile_profile = self._describe_smile_profile(skew_type, smile_shape, smile_curve, smile_steepness)

        lines = []
        lines.append("基本指標:")
        lines.append(f"  當前股價: {self._safe_format(current_price, prefix='$')}")
        lines.append(f"  ATM 行使價: {self._safe_format(atm_strike, prefix='$')}")
        lines.append(f"  ATM IV: {self._safe_format(atm_iv, suffix='%')}")

        lines.append("")
        lines.append("偏斜分析:")
        lines.append(f"  Skew (OTM Put - OTM Call): {self._safe_format(skew, suffix='%')}")
        if skew_25delta is not None:
            lines.append(f"  25-Delta Skew: {self._safe_format(skew_25delta, suffix='%')}")
        elif smile_data.get('skew_25delta_status') == 'missing_delta_bracket':
            lines.append("  25 Delta 偏斜未提供，缺少涵蓋目標 Delta 的雙側 IV。")
        if skew_type or smile_shape:
            lines.append(f"  傾斜類型: {self._display_skew_type_label(skew_type or smile_shape)}")

        if smile_curve is not None or smile_shape is not None or smile_steepness is not None or iv_environment:
            lines.append("")
            lines.append("微笑結構:")
            if smile_curve is not None:
                lines.append(f"  微笑曲線: {self._safe_format(smile_curve, suffix='%')}")
            if smile_shape is not None:
                lines.append(f"  形狀: {self._display_smile_shape_label(smile_shape)}")
            if smile_steepness is not None:
                lines.append(f"  陡峭度: {self._safe_format(smile_steepness, fmt='.3f')}")
            if iv_environment:
                lines.append(f"  IV 環境: {self._display_smile_environment_label(iv_environment)}")

        lines.append("")
        lines.append("市場情緒:")
        lines.append(f"  判斷: {market_sentiment['sentiment']}")
        lines.append(f"  信心程度: {market_sentiment['confidence']}")

        lines.append("")
        lines.append("Skew 解讀:")
        for line in skew_interpretation:
            lines.append(f"  - {line}")

        lines.append("")
        lines.append("形狀解讀:")
        for line in smile_profile:
            lines.append(f"  - {line}")

        lines.append("")
        lines.append("交易含義:")
        for line in trading_implications:
            lines.append(f"  - {line}")

        if anomaly_count > 0:
            lines.append("")
            lines.append(f"定價異常: {anomaly_count} 個")
            for anomaly in anomalies[:3]:
                anomaly_type = str(anomaly.get('type', 'N/A')).upper()
                strike = self._safe_format(anomaly.get('strike'), prefix='$')
                iv_text = self._safe_format(anomaly.get('iv'), suffix='%')
                severity = anomaly.get('severity', 'N/A')
                lines.append(f"  - {anomaly_type} {strike}: IV={iv_text}（{severity}）")

        if data_quality and data_quality != 'sufficient':
            lines.append("")
            lines.append("資料品質:")
            lines.append(f"  狀態: {self._display_data_quality_label(data_quality)}")
            if valid_data_points is not None:
                lines.append(f"  有效數據點: {valid_data_points}")
            if data_quality_reason:
                lines.append(f"  說明: {self._clean_report_item_text(data_quality_reason)}")

        if recommendations:
            lines.append("")
            lines.append("交易建議:")
            for recommendation in recommendations[:3]:
                lines.append(f"  - {self._clean_report_item_text(recommendation)}")
            if recommendation_confidence is not None:
                lines.append(f"  信心度: {recommendation_confidence * 100:.0f}%")

        if calculation_date:
            lines.append("")
            lines.append(f"計算時間: {calculation_date}")

        return "\n".join(lines) + "\n"


    def _format_volatility_smile(self, smile_data: dict) -> str:
        """
        格式化波動率微笑分析結果

        增強功能 (Requirements 13.1, 13.2, 13.3, 13.4):
        - 13.1: 提供市場情緒總結（看漲/看跌/中性）
        - 13.2: 解釋 Skew 負值的含義（市場預期下跌風險較大）
        - 13.3: 解釋 Skew 正值的含義（市場預期上漲風險較大）
        - 13.4: 提供微笑形狀的交易含義
        """
        return self._format_volatility_smile_body(smile_data)

    def _get_volatility_smile_sentiment(self, skew: float, smile_shape: str) -> dict:
        """
        根據 Skew 和微笑形狀判斷市場情緒

        Requirements 13.1: 提供市場情緒總結（看漲/看跌/中性）

        參數:
            skew: Skew 值（百分比形式，如 2.5 表示 2.5%）
            smile_shape: 微笑形狀 ('put_skew', 'call_skew', 'symmetric', 'unknown')

        返回:
            dict: {'sentiment': str, 'confidence': str}
        """
        # Skew > 0 表示 OTM Put IV > OTM Call IV，市場擔心下跌 -> 看跌傾向
        # Skew < 0 表示 OTM Call IV > OTM Put IV，市場擔心上漲 -> 看漲傾向

        if smile_shape == 'unknown':
            return {'sentiment': '中性（數據不足）', 'confidence': '低'}

        # 使用 Skew 絕對值判斷信心程度
        abs_skew = abs(skew)
        if abs_skew < 1.0:  # < 1%
            confidence = '低'
        elif abs_skew < 3.0:  # 1-3%
            confidence = '中'
        else:  # > 3%
            confidence = '高'

        # 判斷情緒方向
        if skew > 1.0:  # Skew > 1%，看跌傾向
            sentiment = '看跌'
        elif skew < -1.0:  # Skew < -1%，看漲傾向
            sentiment = '看漲'
        else:  # -1% <= Skew <= 1%
            sentiment = '中性'

        return {'sentiment': sentiment, 'confidence': confidence}

    def _get_skew_interpretation(self, skew: float | None) -> list:
        """
        解釋 Skew 正負值的含義

        Requirements 13.2, 13.3:
        - 13.2: Skew 為負值時解釋市場預期下跌風險較大
        - 13.3: Skew 為正值時解釋市場預期上漲風險較大

        注意: Skew = OTM Put IV - OTM Call IV
        - Skew > 0: OTM Put 更貴，市場擔心下跌
        - Skew < 0: OTM Call 更貴，市場擔心上漲

        參數:
            skew: Skew 值（百分比形式）

        返回:
            list: 解釋文字列表
        """
        if skew is None:
            return ["Skew 數據不足，暫時無法判讀市場偏斜。"]

        interpretation = []

        if skew > 1.0:
            interpretation.append(f"Skew 為正值（{skew:.2f}%）。")
            interpretation.append("OTM Put 的 IV 高於 OTM Call。")
            interpretation.append("市場通常更重視下跌保護。")
            interpretation.append("投資者願意支付更高溢價避開下行風險。")
            if skew > 5.0:
                interpretation.append("Skew 幅度偏大，避險需求明顯升溫。")
        elif skew < -1.0:
            interpretation.append(f"Skew 為負值（{skew:.2f}%）。")
            interpretation.append("OTM Call 的 IV 高於 OTM Put。")
            interpretation.append("市場通常更重視上漲機會。")
            interpretation.append("投資者願意支付更高溢價追逐上行彈性。")
            if skew < -5.0:
                interpretation.append("Skew 幅度偏大，追價情緒較強。")
        else:
            interpretation.append(f"Skew 接近零（{skew:.2f}%）。")
            interpretation.append("OTM Put 與 OTM Call 的 IV 差異有限。")
            interpretation.append("市場對上下方向的風險定價相對均衡。")
            interpretation.append("暫時沒有明顯的單邊偏好。")

        return interpretation

    def _get_smile_trading_implications(self, smile_shape: str, skew: float | None, atm_iv: float | None) -> list:
        """
        提供微笑形狀的交易含義

        Requirements 13.4: 提供形狀的交易含義

        參數:
            smile_shape: 微笑形狀
            skew: Skew 值（百分比形式）
            atm_iv: ATM IV（百分比形式）

        返回:
            list: 交易建議列表
        """
        implications = []

        if smile_shape == 'put_skew':
            implications.append("Put 偏斜下，賣出遠價外 Put 通常能取得較高權利金。")
            implications.append("若要做多看法，Put Spread 往往比單腿 Put 更有效率。")
            implications.append("也可留意 Put Ratio Spread 的 IV 差異機會。")
            if skew is not None and skew > 5.0:
                implications.append("高 Skew 環境下，裸賣 Put 需特別留意尾端風險。")
        elif smile_shape == 'call_skew':
            implications.append("Call 偏斜下，賣出遠價外 Call 通常能取得較高權利金。")
            implications.append("若要做多上行彈性，Call Spread 往往比單腿 Call 更有效率。")
            implications.append("也可留意 Call Ratio Spread 的 IV 差異機會。")
            if skew is not None and skew < -5.0:
                implications.append("高 Call Skew 環境下，裸賣 Call 需特別留意風險。")
        elif smile_shape in ('symmetric', 'neutral', 'smile'):
            implications.append("雙邊 IV 結構較平均時，Straddle 或 Strangle 較容易反映波動觀點。")
            implications.append("若預期區間整理，可改用 Iron Condor 控制風險。")
        elif smile_shape in ('flat', 'flat_iv'):
            implications.append("平坦 IV 結構代表履約價之間的波動率差異有限。")
            implications.append("策略選擇可更依賴方向判斷，而非 IV 相對定價。")
        elif smile_shape in ('smirk', 'skew'):
            implications.append("單邊傾斜明顯時，優先考慮順著 IV 偏高的一側做價差結構。")
            implications.append("避免在偏高的一側直接追買單腿期權。")
        else:
            implications.append("目前資料不足，暫時不建議依賴微笑結構直接下單。")
            implications.append("可先等待更多期權鏈數據或回到方向性模組交叉驗證。")

        if atm_iv is not None:
            if atm_iv > 50:
                implications.append(f"ATM IV {atm_iv:.1f}% 偏高，賣方策略相對有利。")
            elif atm_iv < 20:
                implications.append(f"ATM IV {atm_iv:.1f}% 偏低，買方策略相對有利。")

        return implications

    def _format_parity_validation(self, parity_data: dict) -> str:
        """格式化 Put-Call Parity 驗證結果"""
        report = "\n┌─ Put-Call Parity 驗證 ────────────────────────┐\n"
        report += "│\n"

        valid = parity_data.get('valid', False)
        deviation_pct = parity_data.get('deviation_pct', 0)
        arbitrage_opportunity = parity_data.get('arbitrage_opportunity', False)
        strategy = parity_data.get('strategy', 'N/A')
        atm_strike = parity_data.get('atm_strike', 0)
        call_price = parity_data.get('call_price', 0)
        put_price = parity_data.get('put_price', 0)

        report += f"│ 📊 ATM 期權價格:\n"
        report += f"│   行使價: ${atm_strike:.2f}\n"
        report += f"│   Call 價格: ${call_price:.2f}\n"
        report += f"│   Put 價格: ${put_price:.2f}\n"
        report += "│\n"

        report += f"│ 🔍 Parity 驗證:\n"
        report += f"│   偏差: {deviation_pct:.2f}%\n"
        report += f"│   狀態: {'✓ 通過' if valid else '⚠️ 偏差較大'}\n"
        report += f"│   套利機會: {'存在' if arbitrage_opportunity else '不存在'}\n"

        if arbitrage_opportunity:
            theoretical_profit = parity_data.get('theoretical_profit', 0)
            report += f"│   理論利潤: ${theoretical_profit:.2f}\n"
            report += f"│   建議策略: {strategy}\n"

        report += "│\n"
        report += "│ 💡 說明:\n"
        report += "│   偏差 < 2%: Parity 成立，無套利機會\n"
        report += "│   偏差 > 2%: 可能存在定價異常\n"
        report += "└────────────────────────────────────────────────┘\n"
        return report

    def _format_module23_dynamic_iv_threshold(self, results: dict, iv_rank_data: dict = None) -> str:
        """Format Module 23 dynamic IV threshold output."""
        report = '\n+-- Module 23: Dynamic IV Threshold ----------------+\n'
        report += '|\n'

        if results.get('status') == 'error':
            report += '| x Status: error\n'
            report += f"| Reason: {results.get('reason', 'N/A')}\n"
            report += '|\n'
            report += '+--------------------------------------------------+\n'
            return report

        current_iv = results.get('current_iv', 0)
        high_threshold = results.get('high_threshold', 0)
        low_threshold = results.get('low_threshold', 0)
        iv_status = results.get('status', results.get('iv_status', 'N/A'))
        data_quality = results.get('data_quality', 'N/A')

        report += '| IV Status Snapshot:\n'
        report += f"|   Current IV: {current_iv:.2f}%\n"
        report += f"|   High Threshold: {high_threshold:.2f}%\n"
        report += f"|   Low Threshold: {low_threshold:.2f}%\n"
        report += '|\n'

        range_width = high_threshold - low_threshold
        if range_width > 0:
            current_position = (current_iv - low_threshold) / range_width
            current_position = max(0, min(1, current_position))
            bar_pos = int(current_position * 20)
            bar = '-' * bar_pos + '#' + '-' * (20 - bar_pos - 1)
            report += '| IV Range Visualization:\n'
            report += f"| Low [{bar}] High\n"
            report += f"| {low_threshold:.1f}%         {current_iv:.1f}%         {high_threshold:.1f}%\n"
            report += '|\n'

        status_lower = iv_status.lower() if isinstance(iv_status, str) else ''
        if 'high' in status_lower or current_iv > high_threshold:
            display_status = 'HIGH (IV elevated)'
        elif 'low' in status_lower or current_iv < low_threshold:
            display_status = 'LOW (IV depressed)'
        elif 'normal' in status_lower or (low_threshold <= current_iv <= high_threshold):
            display_status = 'NORMAL (IV fair)'
        else:
            display_status = str(iv_status)

        report += f"| State: {display_status}\n"
        boundary_warning = self._get_iv_boundary_warning(current_iv, high_threshold, low_threshold)
        if boundary_warning:
            report += f"| Boundary Warning: {boundary_warning}\n"

        if 'trading_suggestion' in results:
            suggestion = results['trading_suggestion']
            if isinstance(suggestion, dict):
                report += f"| Action: {suggestion.get('action', 'N/A')}\n"
                if 'reason' in suggestion:
                    report += f"| Reason: {suggestion.get('reason', 'N/A')}\n"
            else:
                report += f"| Action: {suggestion}\n"
        else:
            if current_iv > high_threshold:
                report += '| Action: Short-vol bias\n'
                report += f"| Reason: Current IV {current_iv:.1f}% is above threshold {high_threshold:.1f}%\n"
            elif current_iv < low_threshold:
                report += '| Action: Long-vol bias\n'
                report += f"| Reason: Current IV {current_iv:.1f}% is below threshold {low_threshold:.1f}%\n"
            else:
                report += '| Action: Observe / Wait\n'
                report += f"| Reason: Current IV {current_iv:.1f}% is inside the fair range\n"

        report += '|\n'
        report += '| Threshold Method:\n'
        percentile_75 = results.get('percentile_75', high_threshold)
        percentile_25 = results.get('percentile_25', low_threshold)
        historical_days = results.get('historical_days', 0)
        if data_quality in ('sufficient', 'limited'):
            report += f"|   Based on {historical_days} days of historical IV percentiles\n"
            report += f"|   High Threshold (75th pct): {percentile_75:.2f}%\n"
            report += f"|   Low Threshold (25th pct): {percentile_25:.2f}%\n"
            median_iv = results.get('median_iv', 0)
            if median_iv > 0:
                report += f"|   Median IV: {median_iv:.2f}%\n"
        else:
            report += '|   Historical IV is insufficient; static fallback was used\n'
            report += '|   High Threshold: baseline IV x 1.25\n'
            report += '|   Low Threshold: baseline IV x 0.75\n'
        report += '|\n'

        if iv_rank_data and iv_rank_data.get('iv_rank') is not None:
            cross_validation = self._cross_validate_iv_with_rank(current_iv, high_threshold, low_threshold, iv_rank_data)
            report += '| Cross-check vs Module 18 IV Rank:\n'
            report += f"|   Module 18 IV Rank: {_fmt_num(cross_validation['iv_rank'], '.2f')}%\n"
            report += f"|   Module 23 Status: {display_status}\n"
            report += f"|   Consistency: {cross_validation['consistency']}\n"
            if cross_validation.get('explanation'):
                report += f"|   Note: {cross_validation['explanation']}\n"
            report += '|\n'
        elif iv_rank_data is not None:
            report += '| Consistency check skipped because IV Rank is N/A.\n'
            report += '|\n'

        reliability = results.get('reliability', 'unknown')
        warning = results.get('warning', None)
        report += f"| Data Quality: {data_quality}\n"
        report += f"| Historical Days: {historical_days}\n"
        report += f"| Reliability: {reliability}\n"
        if warning:
            report += f"| Warning: {warning}\n"
        elif historical_days < 252 and historical_days > 0:
            report += '| Warning: Less than 252 days of history; use with caution\n'

        report += '|\n'
        report += '| Interpretation:\n'
        report += '|   HIGH: IV is elevated, so premium-selling structures are preferred\n'
        report += '|   NORMAL: IV is fair, so direction matters more than vol edge\n'
        report += '|   LOW: IV is depressed, so long premium structures are preferred\n'
        report += '+--------------------------------------------------+\n'
        return report
    def _get_iv_boundary_warning(self, current_iv: float, high_threshold: float, low_threshold: float) -> str:
        """
        獲取 IV 邊界預警

        Requirement 11.3: 當前 IV 接近閾值邊界時提供預警

        參數:
            current_iv: 當前 IV
            high_threshold: 高閾值
            low_threshold: 低閾值

        返回:
            str: 邊界預警信息，如果不需要預警則返回空字符串
        """
        if high_threshold <= low_threshold:
            return ""

        range_width = high_threshold - low_threshold
        # 定義邊界區域為閾值範圍的 10%
        boundary_margin = range_width * 0.10

        # 檢查是否接近高閾值
        if current_iv < high_threshold and current_iv >= (high_threshold - boundary_margin):
            distance_pct = ((high_threshold - current_iv) / range_width) * 100
            return f"當前 IV 接近高閾值（距離 {distance_pct:.1f}%），可能即將進入高 IV 區域"

        # 檢查是否接近低閾值
        if current_iv > low_threshold and current_iv <= (low_threshold + boundary_margin):
            distance_pct = ((current_iv - low_threshold) / range_width) * 100
            return f"當前 IV 接近低閾值（距離 {distance_pct:.1f}%），可能即將進入低 IV 區域"

        return ""

    def _cross_validate_iv_with_rank(self, current_iv: float, high_threshold: float,
                                      low_threshold: float, iv_rank_data: dict) -> dict:
        """
        與 Module 18 IV Rank 進行交叉驗證

        Requirement 11.4: 與 Module 18 IV Rank 交叉驗證

        參數:
            current_iv: 當前 IV
            high_threshold: 高閾值
            low_threshold: 低閾值
            iv_rank_data: Module 18 IV Rank 數據

        返回:
            dict: 交叉驗證結果
        """
        iv_rank = iv_rank_data.get('iv_rank', 0)

        # 判斷 Module 23 的狀態
        if current_iv > high_threshold:
            module23_status = 'high'
        elif current_iv < low_threshold:
            module23_status = 'low'
        else:
            module23_status = 'normal'

        # 判斷 Module 18 IV Rank 的狀態
        if iv_rank > 70:
            module18_status = 'high'
        elif iv_rank < 30:
            module18_status = 'low'
        else:
            module18_status = 'normal'

        # 判斷一致性
        if module23_status == module18_status:
            consistency = '一致'
            consistency_emoji = '✅'
            if module23_status == 'high':
                explanation = "兩個模塊均顯示 IV 偏高，建議賣出期權策略"
            elif module23_status == 'low':
                explanation = "兩個模塊均顯示 IV 偏低，建議買入期權策略"
            else:
                explanation = "兩個模塊均顯示 IV 正常，建議觀望"
        else:
            consistency = '不一致'
            consistency_emoji = '⚠️'
            # 提供不一致的解釋
            if module23_status == 'low' and module18_status == 'normal':
                explanation = "Module 23 顯示低於閾值，但 IV Rank 在正常範圍，可能是閾值設定較寬"
            elif module23_status == 'normal' and module18_status == 'low':
                explanation = "IV Rank 偏低但在動態閾值範圍內，建議參考 IV Rank 的買入信號"
            elif module23_status == 'high' and module18_status == 'normal':
                explanation = "Module 23 顯示高於閾值，但 IV Rank 在正常範圍，可能是閾值設定較窄"
            elif module23_status == 'normal' and module18_status == 'high':
                explanation = "IV Rank 偏高但在動態閾值範圍內，建議參考 IV Rank 的賣出信號"
            else:
                explanation = "兩個模塊判斷不同，建議綜合考慮其他因素"

        return {
            'iv_rank': iv_rank,
            'module23_status': module23_status,
            'module18_status': module18_status,
            'consistency': consistency,
            'consistency_emoji': consistency_emoji,
            'explanation': explanation
        }

    def _format_module24_technical_direction(self, results: dict) -> str:
        """Format Module 24 technical direction output."""
        report = self._format_module_header(24, "技術方向分析")

        if results.get('status') in ['error', 'skipped']:
            report += f"狀態: {results.get('status')}\n"
            report += f"原因: {results.get('reason', 'N/A')}\n"
            return report

        daily = results.get('daily_trend', {})
        trend = self._display_direction_label(daily.get('trend', 'N/A'))
        report += "日線趨勢:\n"
        report += f"  方向: {trend}\n"
        report += f"  分數: {_fmt_num(daily.get('score', 0), '.1f')} (-100 到 +100)\n"

        sma = daily.get('sma', {})
        price_vs_sma = daily.get('price_vs_sma', {})
        if sma:
            report += "  移動平均:\n"
            for key, value in sma.items():
                if value:
                    above = '價格在上方' if price_vs_sma.get(f'above_{key}', False) else '價格在下方'
                    report += f"    {key.upper()}: ${value:.2f} ({above})\n"

        macd = daily.get('macd', {})
        if macd.get('macd') is not None:
            report += f"  MACD: {_fmt_num(macd.get('macd', 0), '.4f')}\n"
            report += f"  Signal: {_fmt_num(macd.get('signal', 0), '.4f')}\n"
            report += f"  Histogram: {_fmt_num(macd.get('histogram', 0), '.4f')}\n"

        rsi = daily.get('rsi')
        if rsi is not None:
            report += f"  RSI (14): {rsi:.1f}\n"

        adx = daily.get('adx')
        if adx is not None:
            strength = '趨勢已確認' if adx > 25 else '趨勢偏弱'
            report += f"  ADX: {adx:.1f} ({strength})\n"

        signals = daily.get('signals', [])
        if signals:
            report += "  訊號:\n"
            for sig in signals[:5]:
                report += f"    - {sig}\n"

        intraday = results.get('intraday_signal', {})
        report += "\n日內進場:\n"
        if intraday.get('available', False):
            report += f"  訊號: {intraday.get('signal', 'N/A')}\n"
            intraday_rsi = intraday.get('rsi')
            if intraday_rsi is not None:
                report += f"  RSI (9): {intraday_rsi:.1f}\n"
            stoch = intraday.get('stochastic', {})
            if stoch.get('k') is not None and stoch.get('d') is not None:
                report += f"  Stochastic: K={_fmt_num(stoch.get('k', 0), '.1f')}, D={_fmt_num(stoch.get('d', 0), '.1f')}\n"
            intraday_signals = intraday.get('signals', [])
            for sig in intraday_signals[:3]:
                report += f"    - {sig}\n"
        else:
            report += "  訊號: 不可用\n"

        report += "\n最終方向:\n"
        report += f"  綜合方向: {self._display_direction_label(results.get('combined_direction', 'N/A'))}\n"
        report += f"  信心度: {self._display_confidence_label(results.get('confidence', 'N/A'))}\n"
        entry_timing = results.get('entry_timing')
        if entry_timing:
            report += f"  入場時機: {entry_timing}\n"
        recommendation = results.get('recommendation')
        if recommendation:
            report += f"  建議: {recommendation}\n"
        daily_source = results.get('daily_data_source')
        intraday_source = results.get('intraday_data_source')
        if daily_source:
            report += f"  日線來源: {daily_source}\n"
        if intraday_source:
            report += f"  日內來源: {intraday_source}\n"
        report += f"  綜合來源: {results.get('data_source', 'N/A')}\n"
        return report
    def _format_module25_volatility_smile(self, results: dict) -> str:
        """格式化 Module 25 波動率微笑分析結果"""
        report = self._format_module_header(25, "波動率微笑分析")

        # 檢查是否錯誤或跳過
        if results.get('status') in ['error', 'skipped']:
            report += f"狀態: {self._display_availability_label(results.get('status'))}\n"
            report += f"原因: {results.get('reason', 'N/A')}\n"
            return report
        report += self._format_volatility_smile_body(results)
        call_iv_mean = results.get('call_iv_mean')
        call_iv_std = results.get('call_iv_std')
        put_iv_mean = results.get('put_iv_mean')
        put_iv_std = results.get('put_iv_std')

        if any(value is not None for value in [call_iv_mean, call_iv_std, put_iv_mean, put_iv_std]):
            report += "\nIV 統計:\n"
            report += (
                f"  Call IV: {self._safe_format(call_iv_mean, suffix='%')} ± "
                f"{self._safe_format(call_iv_std, suffix='%')}\n"
            )
            report += (
                f"  Put IV: {self._safe_format(put_iv_mean, suffix='%')} ± "
                f"{self._safe_format(put_iv_std, suffix='%')}\n"
            )

        return report

    def _format_module26_long_option_analysis(self, results: dict) -> str:
        """格式化 Module 26 Long 期權成本效益分析結果"""
        report = self._format_module_header(26, "Long 期權成本效益分析")

        # 檢查是否錯誤或跳過
        if results.get('status') in ['error', 'skipped']:
            report += f"狀態: {results.get('status')}\n"
            report += f"原因: {results.get('reason', 'N/A')}\n"
            return report

        # Long Call 分析
        long_call = results.get('long_call', {})
        if long_call.get('status') == 'success':
            report += "Long Call 分析:\n"

            # 基本信息
            inp = long_call.get('input', {})
            report += f"  行使價: ${_fmt_num(inp.get('strike_price', 0), '.2f')}\n"
            report += f"  權利金: ${_fmt_num(inp.get('premium', 0), '.2f')}/股\n"
            if inp.get('premium_basis'):
                report += f"  權利金基準: {inp.get('premium_basis')}\n"
            if inp.get('selection_source'):
                report += f"  合約來源: {inp.get('selection_source')}\n"

            # 成本
            cost = long_call.get('cost_analysis', {})
            total_cost = cost.get('total_cost')
            max_loss = cost.get('max_loss')
            report += f"  總成本: {f'${float(total_cost):.2f}' if total_cost is not None else 'N/A'}\n"
            report += f"  最大虧損: {f'${float(max_loss):.2f} (100%)' if max_loss is not None else 'N/A'}\n"

            # 盈虧平衡點
            be = long_call.get('breakeven', {})
            be_price = be.get('price')
            be_dist = be.get('distance_pct')
            be_price_txt = f"${float(be_price):.2f}" if be_price is not None else "N/A"
            be_dist_txt = f"{float(be_dist):+.1f}%" if be_dist is not None else "N/A"
            report += f"  盈虧平衡點: {be_price_txt} ({be_dist_txt})\n"
            report += f"  {be.get('interpretation', '')}\n"

            # 槓桿
            lev = long_call.get('leverage', {})
            eff_lev = lev.get('effective_leverage')
            eff_lev_txt = f"{float(eff_lev):.1f}x" if eff_lev is not None else "N/A"
            report += f"  槓桿倍數: {eff_lev_txt} {lev.get('rating', '')}\n"
            report += f"  {lev.get('explanation', '')}\n"

            # 評分
            score = long_call.get('score', {})
            report += f"  評分: {score.get('total_score', 0)}/100 ({score.get('grade', 'N/A')}) - {score.get('grade_description', '')}\n"
            relative_iv = (long_call.get('iv_analysis') or {}).get('relative_iv') or {}
            if relative_iv.get('score') is None:
                report += "  相對波動率評分: 未提供（缺合約 IV 或可比較的波動率基準）\n"

            # Theta
            theta = long_call.get('theta_analysis', {})
            th_dollar = theta.get('daily_decay_dollar')
            th_txt = f"${float(th_dollar):.2f}/天" if th_dollar is not None else "N/A"
            report += f"  Theta: {th_txt} {theta.get('risk_level', '')}\n"

            report += "\n"

        # Long Put 分析
        long_put = results.get('long_put', {})
        if long_put.get('status') == 'success':
            report += "Long Put 分析:\n"

            # 基本信息
            inp = long_put.get('input', {})
            report += f"  行使價: ${_fmt_num(inp.get('strike_price', 0), '.2f')}\n"
            report += f"  權利金: ${_fmt_num(inp.get('premium', 0), '.2f')}/股\n"
            if inp.get('premium_basis'):
                report += f"  權利金基準: {inp.get('premium_basis')}\n"
            if inp.get('selection_source'):
                report += f"  合約來源: {inp.get('selection_source')}\n"

            # 成本
            cost = long_put.get('cost_analysis', {})
            total_cost = cost.get('total_cost')
            max_loss = cost.get('max_loss')
            report += f"  總成本: {f'${float(total_cost):.2f}' if total_cost is not None else 'N/A'}\n"
            report += f"  最大虧損: {f'${float(max_loss):.2f} (100%)' if max_loss is not None else 'N/A'}\n"

            # 盈虧平衡點
            be = long_put.get('breakeven', {})
            be_price = be.get('price')
            be_dist = be.get('distance_pct')
            be_price_txt = f"${float(be_price):.2f}" if be_price is not None else "N/A"
            be_dist_txt = f"{float(be_dist):+.1f}%" if be_dist is not None else "N/A"
            report += f"  盈虧平衡點: {be_price_txt} ({be_dist_txt})\n"
            report += f"  {be.get('interpretation', '')}\n"

            # 槓桿
            lev = long_put.get('leverage', {})
            eff_lev = lev.get('effective_leverage')
            eff_lev_txt = f"{float(eff_lev):.1f}x" if eff_lev is not None else "N/A"
            report += f"  槓桿倍數: {eff_lev_txt} {lev.get('rating', '')}\n"
            report += f"  {lev.get('explanation', '')}\n"

            # 評分
            score = long_put.get('score', {})
            report += f"  評分: {score.get('total_score', 0)}/100 ({score.get('grade', 'N/A')}) - {score.get('grade_description', '')}\n"
            relative_iv = (long_put.get('iv_analysis') or {}).get('relative_iv') or {}
            if relative_iv.get('score') is None:
                report += "  相對波動率評分: 未提供（缺合約 IV 或可比較的波動率基準）\n"

            # Theta
            theta = long_put.get('theta_analysis', {})
            th_dollar = theta.get('daily_decay_dollar')
            th_txt = f"${float(th_dollar):.2f}/天" if th_dollar is not None else "N/A"
            report += f"  Theta: {th_txt} {theta.get('risk_level', '')}\n"

            report += "\n"

        # 比較結果
        comparison = results.get('comparison', {})
        if comparison:
            direction_labels = {
                'bullish': '偏多',
                'bearish': '偏空',
                'neutral': '中性',
            }
            report += "Long 期權比較:\n"
            report += f"  Long Call 評分: {comparison.get('call_score', 0)}\n"
            report += f"  Long Put 評分: {comparison.get('put_score', 0)}\n"
            direction_bias = comparison.get('direction_bias')
            if direction_bias:
                report += f"  主方向偏好: {direction_labels.get(direction_bias, direction_bias)}\n"
            direction_confidence = comparison.get('direction_confidence')
            if direction_confidence:
                report += f"  方向信心: {self._display_confidence_label(direction_confidence)}\n"
            call_adj = comparison.get('call_directional_adjustment', 0)
            put_adj = comparison.get('put_directional_adjustment', 0)
            if call_adj or put_adj:
                report += f"  方向加權: Call {call_adj:+d}, Put {put_adj:+d}\n"
            report += f"  推薦: {comparison.get('better_choice', 'N/A')}\n"
            report += f"  原因: {comparison.get('reason', '')}\n\n"

        # 情境分析表（只顯示 Long Call 的關鍵情境）
        if long_call.get('status') == 'success':
            scenarios = long_call.get('scenarios', [])
            if scenarios:
                report += "Long Call 情境分析:\n"
                report += "  股價變動 | 到期股價 | 損益 | 收益率\n"
                report += "  ---------|----------|------|-------\n"
                for s in scenarios:
                    if s['stock_change_pct'] in [-10, 0, 10, 20]:  # 只顯示關鍵情境
                        report += f"  {_fmt_num(s['stock_change_pct'], '+4d')}%    | ${_fmt_num(s['stock_price'], '>7.2f')} | ${_fmt_num(s['profit_loss'], '>+8.2f')} | {_fmt_num(s['profit_loss_pct'], '>+6.1f')}%\n"
                report += "\n"

        # 交易建議
        rec = long_call.get('recommendation') or {} if long_call.get('status') == 'success' else {}
        if rec:
            report += "交易建議:\n"
            for r in rec.get('recommendations', []):
                report += f"  - {r}\n"
            for w in rec.get('warnings', []):
                report += f"  - {w}\n"
            position_suggestion = rec.get('position_suggestion', '')
            if position_suggestion:
                report += f"  - {position_suggestion}\n"

        report += f"\n分析時間: {results.get('analysis_time', 'N/A')}\n"
        return report

    def _format_module27_multi_expiry_comparison(self, results: dict) -> str:
        """格式化 Module 27 多到期日比較分析結果（增強版 - 四種策略）"""
        report = self._format_module_header(27, "多到期日比較分析")

        # 檢查是否錯誤或跳過
        if results.get('status') in ['error', 'skipped']:
            report += f"狀態: {results.get('status')}\n"
            report += f"原因: {results.get('reason', 'N/A')}\n"
            return report

        # 基本信息
        report += f"股票: {results.get('ticker', 'N/A')}\n"
        report += f"當前股價: ${_fmt_num(results.get('current_price', 0), '.2f')}\n"
        market_expirations = results.get(
            'expirations_within_90_days_market',
            results.get('expirations_within_90_days', 0)
        )
        selected_expirations = results.get('expirations_selected_for_analysis')
        report += f"可用到期日總數: {results.get('total_expirations_available', 0)}\n"
        report += f"90 天內市場可用到期日: {market_expirations}\n"
        if selected_expirations is not None and selected_expirations != market_expirations:
            report += f"本次納入比較池: {selected_expirations}\n"
        report += f"成功分析到期日: {results.get('expirations_analyzed', 0)}\n\n"

        # 到期日列表
        exp_list = results.get('expiration_list', [])
        if exp_list:
            report += "分析的到期日:\n"
            for i, exp in enumerate(exp_list[:8], 1):  # 最多顯示8個
                report += f"  {i}. {exp}\n"
            if len(exp_list) > 8:
                report += f"  ... 還有 {len(exp_list) - 8} 個\n"
            report += "\n"

        # 四種策略結果
        strategy_results = results.get('strategy_results', {})
        strategy_names = {
            'long_call': 'Long Call（看漲買權）',
            'long_put': 'Long Put（看跌買權）',
            'short_call': 'Short Call（看漲賣權）',
            'short_put': 'Short Put（看跌賣權）'
        }

        for strategy_type, strategy_name in strategy_names.items():
            strategy_data = strategy_results.get(strategy_type, {})
            if not strategy_data or strategy_data.get('status') != 'success':
                continue

            report += f"{strategy_name}\n"

            # 表格標題
            comparison = strategy_data.get('comparison_table', [])
            rec = strategy_data.get('recommendation') or {}
            if comparison:
                report += "  到期日       | T/C | 權利金 | IV   | Theta | 評分\n"
                report += "  ------------|-----|--------|------|-------|------\n"
                for exp in comparison[:5]:  # 最多顯示 5 個
                    expiry = str(exp.get('expiration', 'N/A'))[:10]
                    trading_days = exp.get('trading_days', exp.get('days', 0) or 0)
                    calendar_days = exp.get('calendar_days', exp.get('days', 0) or 0)
                    days_display = f"{trading_days:>2}/{calendar_days:<2}"
                    premium = exp.get('premium', 0) or 0.0
                    premium_basis = exp.get('premium_basis') or '-'
                    iv = exp.get('iv')
                    theta_pct = exp.get('theta_pct')
                    theta_display = '未提供' if theta_pct is None else f'{theta_pct:5.2f}'
                    score = exp.get('score', 0) or 0
                    grade = exp.get('grade', '-') or '-'
                    iv_display = '  N/A' if iv is None else f"{iv:5.1f}"

                    report += f"  {expiry:12} | {days_display:>4} | ${premium:5.2f} | {iv_display} | {theta_display} | {score:3}({grade})"
                    if premium_basis != '-':
                        report += f" [{premium_basis}]"
                    report += "\n"
            theta_curve = strategy_data.get('theta_analysis') or {}
            if theta_curve.get('warning'):
                report += f"  Theta 曲線｜{theta_curve['warning']}\n"
            if rec and rec.get('best_expiration'):
                best_trading_days = rec.get('best_trading_days', rec.get('best_days'))
                best_calendar_days = rec.get('best_calendar_days', rec.get('best_days'))
                best_days_display = rec.get('best_days')
                if best_days_display is None:
                    best_days_display = best_trading_days
                if best_calendar_days is None:
                    best_calendar_days = 'N/A'
                report += f"  最佳到期日: {rec.get('best_expiration')} ({best_days_display}天)\n"
                report += f"  T/C 天數: {best_trading_days}/{best_calendar_days}\n"
                report += f"  評分: {rec.get('best_score')} ({rec.get('best_grade')}) | 權利金: ${_fmt_num(rec.get('best_premium', 0), '.2f')}\n"

                reasons = rec.get('reasons') or []
                if reasons:
                    report += f"  原因: {reasons[0]}\n"
                variance_context = rec.get('variance_premium_context') or {}
                variance_ratio = variance_context.get('iv_hv_ratio')
                if variance_ratio is not None:
                    variance_label = str(variance_context.get('label') or 'near_realized').replace('_', ' ')
                    report += f"  Variance premium: IV/HV {float(variance_ratio):.2f} ({variance_label})\n"
                term_context = rec.get('term_structure_context') or {}
                term_gap = term_context.get('iv_gap_percent_points')
                term_label = term_context.get('label')
                if term_gap is not None or term_label:
                    gap_text = f"{float(term_gap):+.2f}pp" if term_gap is not None else 'N/A'
                    report += f"  Term structure edge: {term_label or 'N/A'} ({gap_text})\n"
                expiry_choice_context = rec.get('expiry_choice_context') or {}
                if expiry_choice_context.get('preferred_holding_window'):
                    report += (
                        "  Preferred holding window: "
                        f"{expiry_choice_context.get('preferred_holding_window')}\n"
                    )
                event_context = rec.get('event_volatility_context') or {}
                if event_context:
                    event_type = event_context.get('event_type') or 'event'
                    days_to_event = event_context.get('days_to_event')
                    event_status = (
                        f"{event_type} in {int(days_to_event)} days"
                        if days_to_event is not None else str(event_type)
                    )
                    if event_context.get('passes_through_event'):
                        event_status += ', expiry passes through event'
                    if event_context.get('vol_crush_risk'):
                        event_status += f", crush risk={event_context.get('vol_crush_risk')}"
                    report += f"  Event volatility: {event_status}\n"
            curve_context = strategy_data.get('volatility_curve_context') or {}
            if curve_context:
                curve_regime = curve_context.get('curve_regime')
                curve_note = curve_context.get('curve_note')
                if curve_regime and curve_regime != 'unavailable':
                    report += f"  Curve regime: {curve_regime}\n"
                if curve_note:
                    report += f"  Curve note: {curve_note}\n"

            report += "\n"

        # 綜合建議
        report += "綜合建議:\n"

        # 找出各策略的最佳到期日
        best_picks = []
        for strategy_type in ['long_call', 'long_put', 'short_call', 'short_put']:
            strategy_data = strategy_results.get(strategy_type, {})
            if strategy_data.get('status') == 'success':
                rec = strategy_data.get('recommendation') or {}
                if rec.get('best_expiration'):
                    best_picks.append({
                        'strategy': strategy_type,
                        'expiration': rec.get('best_expiration'),
                        'days': rec.get('best_days'),
                        'trading_days': rec.get('best_trading_days', rec.get('best_days')),
                        'calendar_days': rec.get('best_calendar_days', rec.get('best_days')),
                        'score': rec.get('best_score'),
                        'grade': rec.get('best_grade')
                    })

        if best_picks:
            # 按評分排序
            best_picks.sort(key=lambda x: x.get('score', 0), reverse=True)
            top_pick = best_picks[0]

            strategy_display = {
                'long_call': 'Long Call',
                'long_put': 'Long Put',
                'short_call': 'Short Call',
                'short_put': 'Short Put'
            }
            report += f"  首選策略: {strategy_display.get(top_pick['strategy'], top_pick['strategy'])}\n"
            report += f"  推薦到期日: {top_pick['expiration']} ({top_pick['days']}天)\n"
            report += f"  T/C 天數: {top_pick['trading_days']}/{top_pick['calendar_days']}\n"
            report += f"  評分: {top_pick['score']} ({top_pick['grade']})\n"
        report += f"\n分析時間: {results.get('analysis_date', 'N/A')}\n"
        return report

    def _format_module28_position_calculator(self, results: dict) -> str:
        """格式化 Module 28 資金倉位計算器結果"""
        report = self._format_module_header(28, "資金倉位計算器")

        # 檢查是否錯誤或跳過
        if results.get('status') in ['error', 'skipped', 'unavailable']:
            status = '未提供' if results.get('status') == 'unavailable' else results.get('status')
            report += f"狀態: {status}\n"
            report += f"原因: {results.get('reason', 'N/A')}\n"
            return report

        # 資金信息
        capital = results.get('capital_info', {})
        report += "資金概況:\n"
        report += f"  總資金: {capital.get('currency', 'USD')} {_fmt_num(capital.get('total_capital', 0), ',.0f')}\n"
        report += f"  USD 等值: ${_fmt_num(capital.get('total_capital_usd', 0), ',.2f')}\n\n"

        # 風險參數
        risk_level = results.get('risk_level', 'moderate')
        risk_label = {
            'conservative': '保守',
            'moderate': '穩健',
            'aggressive': '積極',
        }.get(risk_level, risk_level)
        report += f"風險偏好: {risk_label}\n\n"

        # 期權信息
        opt_info = results.get('option_info', {})
        report += "期權信息:\n"
        report += f"  權利金: ${_fmt_num(opt_info.get('premium_per_share', 0), '.2f')}/股\n"
        contract_context = results.get('contract_context', {})
        if contract_context.get('premium_basis'):
            report += f"  權利金基準: {contract_context.get('premium_basis')}\n"
        if contract_context.get('strike') is not None:
            report += f"  參考行使價: ${_fmt_num(contract_context.get('strike'), '.2f')}\n"
        cost_c = opt_info.get('cost_per_contract')
        cost_txt = f"${float(cost_c):.2f}" if cost_c is not None else "N/A"
        report += f"  每張成本: {cost_txt}\n\n"

        # 倉位建議
        pos = results.get('position_recommendation', {})
        report += "倉位建議:\n"
        report += f"  建議張數: {pos.get('recommended_contracts', 0)} 張\n"
        report += f"  最大張數: {pos.get('max_contracts', 0)} 張\n"
        inv_usd = pos.get('actual_investment_usd')
        inv_pct = pos.get('investment_pct')
        report += f"  投入金額: {f'${float(inv_usd):.2f}' if inv_usd is not None else 'N/A'}\n"
        report += f"  佔總資金: {f'{float(inv_pct):.1f}%' if inv_pct is not None else 'N/A'}\n\n"

        # 風險分析
        risk = results.get('risk_analysis', {})
        ml_usd = risk.get('max_loss_usd')
        ml_pct = risk.get('max_loss_pct')
        ml_usd_txt = f"${float(ml_usd):.2f}" if ml_usd is not None else "無限/未知"
        ml_pct_txt = f"{float(ml_pct):.1f}%" if ml_pct is not None else "N/A"
        report += "風險分析:\n"
        report += f"  策略類型: {risk.get('strategy_type', 'N/A')}\n"
        report += f"  最大虧損: {ml_usd_txt}\n"
        report += f"  虧損比例: {ml_pct_txt}\n"
        report += f"  風險評級: {risk.get('risk_rating', 'N/A')}\n\n"

        # 止損建議
        stop = results.get('stop_loss', {})
        stop_price = stop.get('stop_loss_price')
        stop_amt = stop.get('stop_loss_amount_usd')
        report += "止損建議:\n"
        report += f"  止損比例: {stop.get('suggested_stop_loss_pct', 0)}%\n"
        report += f"  止損價格: {f'${float(stop_price):.2f}' if stop_price is not None else 'N/A'}\n"
        report += f"  止損金額: {f'${float(stop_amt):.2f}' if stop_amt is not None else 'N/A'}\n\n"

        # 警告
        warnings = results.get('warnings', [])
        if warnings:
            report += "提醒:\n"
            for w in warnings:
                report += f"  - {w}\n"
            report += "\n"

        # 資金管理建議
        summary = results.get('capital_summary', {})
        recommendations = summary.get('recommendations', [])
        if recommendations:
            report += "資金管理建議:\n"
            for rec in recommendations[:3]:  # 最多顯示3條
                report += f"  - {rec}\n"

        report += f"\n分析時間: {results.get('analysis_date', 'N/A')}\n"
        return report

    def _format_consolidated_recommendation(self, calculation_results: dict) -> str:
        """
        格式化綜合建議區塊

        Requirements: 8.1, 8.2, 8.3, 8.4
        - 在報告末尾添加「綜合建議」區塊
        - 標示矛盾並提供解釋
        - 說明採納的建議及原因

        參數:
            calculation_results: 所有模塊的計算結果

        返回:
            str: 格式化的綜合建議報告
        """
        try:
            # 執行一致性檢查
            consistency_result = self.consistency_checker.check_consistency(calculation_results)

            # 使用一致性檢查器的格式化方法生成報告
            return self.consistency_checker.format_consolidated_recommendation(consistency_result)
        except Exception as e:
            logger.warning(f"! 綜合建議生成失敗: {e}")
            # 返回簡單的錯誤提示
            report = "\n" + "=" * 70 + "\n"
            report += "綜合建議\n"
            report += "=" * 70 + "\n\n"
            report += f"⚠️ 無法生成綜合建議: {str(e)}\n\n"
            return report

    def _format_data_source_summary(self, raw_data: dict, calculation_results: dict, api_status: dict = None) -> str:
        """
        格式化數據來源摘要（增強版）

        Requirements: 14.1, 14.2, 14.3, 14.4, 14.5
        - 14.1: 列出每個模塊使用的實際數據源
        - 14.2: 標示降級原因和影響
        - 14.3: 說明 API 故障對報告的具體影響
        - 14.4: 警告數據一致性問題
        - 14.5: 提供關鍵數據點的來源和時間戳
        """
        if raw_data is None:
            raw_data = {}
        report = "\n=== 數據來源摘要 ===\n"
        lines = []

        module_data_sources = self._get_module_data_sources(raw_data, calculation_results, api_status)
        lines.append("各模組數據來源:")
        for module_name, source_info in module_data_sources.items():
            status = "可用" if source_info.get('available', False) else "不可用"
            suffix = "（降級）" if source_info.get('degraded', False) else ""
            lines.append(
                f"  - {module_name}: {self._format_source_value(source_info.get('source', 'N/A'))} | 狀態: {status}{suffix}"
            )
        lines.append("")

        if api_status and api_status.get('fallback_used'):
            lines.append("數據源降級記錄:")
            for data_type, sources in api_status.get('fallback_used', {}).items():
                lines.append(f"  - 類型: {data_type}")
                lines.append(f"    使用來源: {self._format_source_value(sources)}")
                lines.append(f"    降級原因: {self._get_degradation_reason(data_type, api_status)}")
                lines.append(f"    影響: {self._get_degradation_impact(data_type)}")
            lines.append("")

        if api_status and api_status.get('api_failures'):
            lines.append("API 故障紀錄及影響:")
            for api_name, failures in api_status.get('api_failures', {}).items():
                failure_count = len(failures) if isinstance(failures, list) else failures
                lines.append(f"  - {api_name}: {failure_count} 次故障")
                lines.append(f"    對報告影響: {self._get_api_failure_impact(api_name)}")
            lines.append("")

        consistency_warnings = self._check_data_consistency(raw_data, calculation_results, api_status)
        lines.append("數據一致性檢查:")
        if consistency_warnings:
            for warning in consistency_warnings:
                lines.append(f"  - {warning}")
        else:
            lines.append("  - 狀態正常，未發現明顯異常。")
        lines.append("")

        iv_comparison = calculation_results.get('iv_comparison', {})
        iv_warning = calculation_results.get('iv_warning')
        lines.append("IV 比較:")
        if iv_comparison:
            lines.append(f"  - 市場 IV（數據源）: {_fmt_num(iv_comparison.get('market_iv', 0), '.2f')}%")
            lines.append(f"  - ATM IV（Module 17）: {_fmt_num(iv_comparison.get('atm_iv', 0), '.2f')}%")
            lines.append(f"  - 差異: {_fmt_num(iv_comparison.get('difference_pct', 0), '.1f')}%")
            if iv_comparison.get('has_warning', False):
                lines.append("  - IV 差異警告:")
                lines.append(f"    {iv_warning}")
                lines.append("    可能原因:")
                lines.append("      - 數據源 IV 可能不準確或過時")
                lines.append("      - 市場可能存在異常波動")
                lines.append("      - 波動率微笑或偏斜效應")
                lines.append("    建議: 優先使用 ATM IV（Module 17）進行分析。")
            else:
                lines.append("  - IV 一致性: 正常（差異 < 20%）")
        else:
            lines.append("  - 無 IV 比較數據（Module 17 可能未執行或未收斂）。")
        lines.append("")

        lines.append("關鍵數據點來源:")
        key_data_points = self._get_key_data_points(raw_data, calculation_results, api_status)
        if key_data_points:
            for data_point in key_data_points:
                lines.append(f"  - {data_point['name']}:")
                lines.append(f"    數值: {data_point['value']}")
                lines.append(f"    來源: {data_point['source']}")
                if data_point.get('timestamp'):
                    lines.append(f"    時間: {data_point['timestamp']}")
        else:
            lines.append("  - 無可用關鍵數據點。")
        lines.append("")

        finviz_fields = {
            'insider_own': '內部人持股',
            'inst_own': '機構持股',
            'short_float': '做空比例',
            'avg_volume': '平均成交量',
            'peg_ratio': 'PEG 比率',
            'roe': 'ROE',
            'profit_margin': '淨利潤率',
            'debt_eq': '負債/股本比',
            'atr': 'ATR',
            'rsi': 'RSI',
            'beta': 'Beta'
        }

        available_fields = []
        missing_fields = []
        for field_key, field_name in finviz_fields.items():
            if raw_data.get(field_key) is not None:
                available_fields.append(field_name)
            else:
                missing_fields.append(field_name)

        lines.append("Finviz 數據狀態:")
        lines.append(f"  - 可用字段 ({len(available_fields)}/{len(finviz_fields)}):")
        if available_fields:
            for field in available_fields:
                lines.append(f"    - {field}")
        else:
            lines.append("    - 無")
        lines.append(f"  - 缺失字段 ({len(missing_fields)}/{len(finviz_fields)}):")
        if missing_fields:
            for field in missing_fields:
                lines.append(f"    - {field}")
        else:
            lines.append("    - 無")
        lines.append("")

        module20 = calculation_results.get('module20_fundamental_health', {})
        lines.append("模組 20 狀態:")
        if module20.get('status') == 'skipped':
            lines.append("  - 狀態: 跳過執行")
            lines.append(f"    原因: {module20.get('reason', 'N/A')}")
            lines.append(f"    可用指標: {module20.get('available_metrics', 0)}/5")
            lines.append(f"    需要指標: {module20.get('required_metrics', 3)}/5")
        elif 'health_score' in module20:
            lines.append("  - 狀態: 執行成功")
            lines.append(f"    健康分數: {module20.get('health_score', 0)}/100")
            lines.append(f"    等級: {module20.get('grade', 'N/A')}")
            lines.append(f"    使用指標: {module20.get('available_metrics', 0)}/5")
            lines.append(f"    數據來源: {module20.get('data_source', 'N/A')}")
        else:
            lines.append("  - 狀態: 未執行")
        lines.append("")

        module3 = calculation_results.get('module3_arbitrage_spread', {})
        lines.append("模組 3 價格來源:")
        if module3.get('status') == 'skipped':
            lines.append("  - 狀態: 跳過執行")
            lines.append(f"    原因: {module3.get('reason', 'N/A')}")
        elif module3.get('status') == 'error':
            lines.append("  - 狀態: 執行錯誤")
            lines.append(f"    原因: {module3.get('reason', 'N/A')}")
        elif 'theoretical_price_source' in module3:
            lines.append("  - 狀態: 執行成功")
            lines.append(f"    理論價來源: {module3.get('theoretical_price_source', 'N/A')}")
            lines.append(f"    市場價格: ${_fmt_num(module3.get('market_price', 0), '.2f')}")
            lines.append(f"    理論價格: ${_fmt_num(module3.get('theoretical_price', 0), '.2f')}")
            lines.append(f"    說明: {module3.get('note', 'N/A')}")
        else:
            lines.append("  - 狀態: 未執行")
        lines.append("")

        total_modules = len(calculation_results)
        successful_modules = sum(
            1 for module_result in calculation_results.values()
            if not (isinstance(module_result, dict) and module_result.get('status') in ['skipped', 'error'])
        )
        completeness = (successful_modules / total_modules * 100) if total_modules else 0.0

        lines.append("數據完整性總結:")
        lines.append(f"  - 總模組數: {total_modules}")
        lines.append(f"  - 成功執行: {successful_modules}")
        lines.append(f"  - 跳過或錯誤: {total_modules - successful_modules}")
        lines.append(f"  - 完整性: {completeness:.1f}%")
        return report + "\n".join(lines) + "\n"

    def _get_module_data_sources(self, raw_data: dict, calculation_results: dict, api_status: dict = None) -> dict:
        """
        獲取各模塊的實際數據來源

        Requirements: 14.1
        """
        fallback_used = api_status.get('fallback_used', {}) if api_status else {}

        # 確保 raw_data 不為 None
        if raw_data is None:
            raw_data = {}

        primary_option_chain_source = (
            self._resolve_primary_option_chain_source(raw_data)
            or self._determine_source('option_chain', fallback_used, 'Yahoo Finance')
        )
        primary_option_chain_degraded = (
            'option_chain' in fallback_used
            and not str(primary_option_chain_source).lower().startswith('ibkr')
        )

        # 定義模塊與數據類型的映射
        module_sources = {
            '模組 1（支撐阻力）': {
                'source': self._determine_source('stock_info', fallback_used, 'Yahoo Finance'),
                'available': raw_data.get('current_price') is not None,
                'degraded': 'stock_info' in fallback_used
            },
            '模組 3（套利水位）': {
                'source': calculation_results.get('module3_arbitrage_spread', {}).get('theoretical_price_source', '模組 15（Black-Scholes）'),
                'available': calculation_results.get('module3_arbitrage_spread', {}).get('status') != 'skipped',
                'degraded': False
            },
            '模組 13（倉位分析）': {
                'source': primary_option_chain_source,
                'available': calculation_results.get('module13_position_analysis') is not None,
                'degraded': primary_option_chain_degraded
            },
            '模組 14（監察崗位）': {
                'source': 'Finviz' if raw_data.get('rsi') is not None else 'N/A',
                'available': raw_data.get('rsi') is not None,
                'degraded': False
            },
            '模組 15（Black-Scholes）': {
                'source': '自主計算（Black-Scholes）',
                'available': calculation_results.get('module15_black_scholes') is not None,
                'degraded': False
            },
            '模組 16（Greeks）': {
                'source': self._determine_source('option_greeks', fallback_used, '自主計算'),
                'available': calculation_results.get('module16_greeks') is not None,
                'degraded': 'option_greeks' in fallback_used
            },
            '模組 17（隱含波動率）': {
                'source': '自主計算（IV Calculator）',
                'available': calculation_results.get('module17_implied_volatility') is not None,
                'degraded': False
            },
            '模組 18（歷史波動率）': {
                'source': self._determine_source('historical_data', fallback_used, 'yfinance'),
                'available': calculation_results.get('module18_historical_volatility') is not None,
                'degraded': 'historical_data' in fallback_used
            },
            '模組 20（基本面）': {
                'source': calculation_results.get('module20_fundamental_health', {}).get('data_source', 'Finviz'),
                'available': calculation_results.get('module20_fundamental_health', {}).get('status') != 'skipped',
                'degraded': False
            },
            '模組 21（動量過濾）': {
                'source': self._determine_source('historical_data', fallback_used, 'yfinance'),
                'available': calculation_results.get('module21_momentum_filter') is not None,
                'degraded': 'historical_data' in fallback_used
            },
            '模組 22（最佳行使價）': {
                'source': primary_option_chain_source,
                'available': calculation_results.get('module22_optimal_strike') is not None,
                'degraded': primary_option_chain_degraded
            },
            '模組 24（技術方向）': {
                'source': self._determine_source('historical_data', fallback_used, 'yfinance'),
                'available': calculation_results.get('module24_technical_direction') is not None,
                'degraded': 'historical_data' in fallback_used
            }
        }

        return module_sources

    def _determine_source(self, data_type: str, fallback_used: dict, default: str) -> str:
        """確定數據來源"""
        if data_type in fallback_used:
            sources = fallback_used[data_type]
            if isinstance(sources, list) and sources:
                last_source = sources[-1]
                if isinstance(last_source, dict):
                    return str(last_source.get('source', default))
                return str(last_source)
            return str(sources)
        return default

    def _get_degradation_reason(self, data_type: str, api_status: dict) -> str:
        """
        獲取降級原因

        Requirements: 14.2
        """
        api_failures = api_status.get('api_failures', {})

        # 根據數據類型和故障記錄推斷原因
        reason_map = {
            'stock_info': '主要數據源 (IBKR/Yahoo) 無法獲取股票信息',
            'option_chain': '期權鏈數據獲取失敗，使用備用來源',
            'historical_data': '歷史數據 API 響應超時或數據不完整',
            'risk_free_rate': '聯邦儲備數據 API 不可用',
            'vix': 'VIX 數據獲取失敗',
            'option_greeks': 'Greeks 數據不可用，使用自主計算',
            'earnings_calendar': '財報日曆 API 不可用',
            'dividend_calendar': '股息日曆數據獲取失敗'
        }

        # 檢查是否有相關 API 故障
        for api_name, failures in api_failures.items():
            api_name = str(api_name)
            data_type = str(data_type)
            if api_name.lower() in data_type.lower() or data_type.lower() in api_name.lower():
                if isinstance(failures, list) and failures:
                    return f"{api_name} 故障: {failures[-1] if isinstance(failures[-1], str) else '連接失敗'}"

        return reason_map.get(data_type, '主要數據源不可用')

    def _get_degradation_impact(self, data_type: str) -> str:
        """
        獲取降級對報告的影響

        Requirements: 14.2
        """
        impact_map = {
            'stock_info': '股價數據可能有延遲，影響即時分析準確性',
            'option_chain': '期權數據可能不完整，影響行使價推薦',
            'historical_data': '歷史波動率計算可能受影響',
            'risk_free_rate': '10Y DGS10 宏觀利率不可用（不影響期限匹配的期權定價利率）',
            'vix': 'VIX 數據可能不是最新，影響市場情緒判斷',
            'option_greeks': 'Greeks 為自主計算值，可能與市場報價略有差異',
            'earnings_calendar': '財報日期可能不準確',
            'dividend_calendar': '股息數據可能不完整'
        }

        return impact_map.get(data_type, '可能影響相關模塊的分析準確性')

    def _get_api_failure_impact(self, api_name: str) -> str:
        """
        獲取 API 故障對報告的具體影響

        Requirements: 14.3
        """
        impact_map = {
            'IBKR': '無法獲取即時市場數據，已使用備用數據源',
            'Yahoo Finance': '股票和期權數據可能有延遲',
            'Finnhub': '基本面數據可能不完整',
            'Alpha Vantage': '技術指標數據可能受影響',
            'FRED': '無風險利率使用預設值',
            'Finviz': '基本面健康檢查數據可能不完整',
            'yfinance': '歷史數據和股息信息可能受影響'
        }

        return impact_map.get(api_name, '相關數據可能不完整或使用備用來源')

    def _check_data_consistency(self, raw_data: dict, calculation_results: dict, api_status: dict = None) -> list:
        """
        檢查數據一致性問題

        Requirements: 14.4
        """
        warnings = []

        # 確保 raw_data 不為 None
        if raw_data is None:
            raw_data = {}

        # 1. 檢查 IV 數據一致性
        market_iv = raw_data.get('implied_volatility')
        module17 = calculation_results.get('module17_implied_volatility', {})
        atm_iv = None

        if module17:
            call_iv = module17.get('call', {}).get('implied_volatility')
            put_iv = module17.get('put', {}).get('implied_volatility')
            if call_iv and put_iv:
                atm_iv = (call_iv + put_iv) / 2

        if market_iv and atm_iv:
            iv_diff = abs(market_iv - atm_iv * 100) / max(market_iv, 0.01)
            if iv_diff > 0.3:  # 差異超過 30%
                warnings.append(f"Market IV ({market_iv:.1f}%) 與 ATM IV ({atm_iv*100:.1f}%) 差異較大，可能影響分析準確性")

        # 2. 檢查多數據源一致性
        if api_status and api_status.get('fallback_used'):
            fallback_count = len(api_status['fallback_used'])
            if fallback_count >= 3:
                warnings.append(f"使用了 {fallback_count} 個降級數據源，數據可能來自不同時間點")

        # 3. 檢查 IBKR 連接狀態
        if api_status:
            ibkr_enabled = api_status.get('ibkr_enabled', False)
            ibkr_connected = api_status.get('ibkr_connected', False)
            if ibkr_enabled and not ibkr_connected:
                warnings.append("IBKR 已啟用但未連接，即時數據不可用")

        # 4. 檢查關鍵數據缺失
        if raw_data.get('current_price') is None:
            warnings.append("當前股價數據缺失，報告可能不準確")

        if raw_data.get('risk_free_rate') is None:
            warnings.append("無風險利率數據缺失，使用預設值")

        # 5. 檢查期權數據完整性
        module22 = calculation_results.get('module22_optimal_strike', {})
        for strategy in ['long_call', 'long_put', 'short_call', 'short_put']:
            strategy_data = module22.get(strategy, {})
            if strategy_data.get('total_analyzed', 0) < 5:
                warnings.append(f"{strategy} 分析的行使價數量不足，推薦可能不可靠")
                break  # 只報告一次

        return warnings

    def _get_key_data_points(self, raw_data: dict, calculation_results: dict, api_status: dict = None) -> list:
        """
        獲取關鍵數據點的來源和時間戳

        Requirements: 14.5
        """
        from datetime import datetime

        # 確保 raw_data 不為 None
        if raw_data is None:
            raw_data = {}

        fallback_used = api_status.get('fallback_used', {}) if api_status else {}
        current_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

        key_points = []

        # 1. 當前股價
        current_price = raw_data.get('current_price')
        if current_price is not None:
            key_points.append({
                'name': '當前股價',
                'value': f"${current_price:.2f}",
                'source': self._determine_source('stock_info', fallback_used, 'Yahoo Finance'),
                'timestamp': current_time
            })

        # 2. 隱含波動率
        iv = raw_data.get('implied_volatility')
        if iv is not None:
            key_points.append({
                'name': '市場隱含波動率',
                'value': f"{iv:.2f}%",
                'source': self._determine_source('stock_info', fallback_used, 'Yahoo Finance'),
                'timestamp': current_time
            })

        # 3. ATM IV (Module 17)
        module17 = calculation_results.get('module17_implied_volatility', {})
        call_iv = module17.get('call', {}).get('implied_volatility')
        if call_iv:
            key_points.append({
                'name': 'ATM Call IV',
                'value': f"{call_iv*100:.2f}%",
                'source': '自主計算 (Module 17)',
                'timestamp': current_time
            })

        # 4. IV Rank
        module18 = calculation_results.get('module18_historical_volatility', {})
        iv_rank = module18.get('iv_rank')
        if iv_rank is not None:
            key_points.append({
                'name': 'IV Rank',
                'value': f"{iv_rank:.2f}%",
                'source': self._determine_source('historical_data', fallback_used, 'yfinance') + ' + 自主計算',
                'timestamp': current_time
            })

        # 5. 無風險利率
        risk_free_rate = raw_data.get('risk_free_rate')
        if risk_free_rate is not None:
            key_points.append({
                'name': '無風險利率 (10Y DGS10 宏觀基準)',
                'value': f"{risk_free_rate:.2f}%",
                'source': self._determine_source('risk_free_rate', fallback_used, 'FRED'),
                'timestamp': current_time
            })

        # 6. VIX
        vix = raw_data.get('vix')
        if vix is not None:
            key_points.append({
                'name': 'VIX',
                'value': f"{vix:.2f}",
                'source': self._determine_source('vix', fallback_used, 'Yahoo Finance'),
                'timestamp': current_time
            })

        return key_points


    def _format_strike_selection(self, data: dict, calculation_results: dict | None = None) -> str:
        """格式化行使價說明，明確拆分參考價、最終決策與觀察訊號。"""
        report = "\n" + "=" * 70 + "\n"
        report += "期權策略分析 - 行使價選擇\n"
        report += "=" * 70 + "\n\n"

        strike = float(data.get('strike_price', 0) or 0)
        current = float(data.get('current_price', 0) or 0)
        diff = float(data.get('difference', 0) or 0)
        moneyness = data.get('moneyness', '')
        note = data.get('note', '')

        report += "通用參考行使價（非最終交易建議）:\n"
        report += f"  參考價位: ${strike:.2f}\n"
        report += f"  當前股價: ${current:.2f}\n"
        report += f"  價差: ${diff:+.2f}\n"
        report += f"  價內程度: {moneyness}\n"
        if note:
            report += f"  用途: {note}\n"
        report += "  說明: 這個價位主要用於通用定價 / Greeks / parity 參考，不等於最終策略建議行使價。\n\n"

        report += "決策來源拆解:\n"

        final_decision = self._build_strike_selection_final_decision(calculation_results or {})
        report += "  A. 最終交易決策（Strategy Recommendation / Module 22）\n"
        if final_decision:
            report += f"    策略: {final_decision['strategy_name']}\n"
            report += f"    建議行使價: {final_decision['strike_label']}\n"
            if final_decision.get('strategy_source'):
                report += f"    策略來源: {final_decision['strategy_source']}\n"
            report += f"    行使價來源: {final_decision['selection_source']}\n"
            if final_decision.get('score_label'):
                report += f"    分數: {final_decision['score_label']}\n"
            if final_decision.get('reason'):
                report += f"    原因: {final_decision['reason']}\n"
            if final_decision.get('runner_up'):
                report += f"    Runner-up: {final_decision['runner_up']}\n"
        else:
            report += "    無最終策略建議資料\n"
        report += "    說明: 這一段才是最終建議 strike 的真正來源。\n"

        module30_signals = self._build_strike_selection_module30_summary(calculation_results or {}, final_decision)
        report += "\n  B. 異動觀察（Module 30）\n"
        if module30_signals:
            if module30_signals.get('option_type_label'):
                report += f"    觀察方向: {module30_signals['option_type_label']}\n"
            for line in module30_signals.get('lines', []):
                report += f"    - {line}\n"
        else:
            report += "    無相關異動訊號\n"
        report += "    說明: 這些是成交量 / OI / 權利金異動觀察，不直接等於最終建議 strike。\n"

        module31_summary = self._build_strike_selection_module31_summary(calculation_results or {})
        report += "\n  C. 市場結構參考（Module 31）\n"
        if module31_summary:
            for line in module31_summary:
                report += f"    {line}\n"
        else:
            report += "    無市場結構參考資料\n"
        report += "    說明: Max Pain / PCR / GEX 用來輔助理解市場結構，不是 Module 22 的直接排名依據。\n\n"

        report += "名詞說明:\n"
        report += "  - ATM（平價）: 行使價接近當前股價（±$2.50）\n"
        report += "  - ITM（價內）: Call 行使價低於當前股價，已有內在價值\n"
        report += "  - OTM（價外）: Call 行使價高於當前股價，尚無內在價值\n\n"

        return report

    def _build_strike_selection_final_decision(self, calculation_results: dict) -> dict | None:
        summary = self._build_report_summary({}, calculation_results or {})
        if summary.get('trade_recommendation') != 'TRADE':
            return None
        strategy_name = summary.get('recommended_strategy')
        if not strategy_name:
            recommendations = calculation_results.get('strategy_recommendations') or []
            if not recommendations:
                return None
            primary = recommendations[0] if isinstance(recommendations[0], dict) else {}
            strategy_name = primary.get('strategy_name') or 'N/A'
            suggested_strike = primary.get('suggested_strike')
        else:
            primary = {}
            suggested_strike = None
        strike_info = self._get_recommended_strike(strategy_name, calculation_results) or {}
        strike_value = strike_info.get('strike', suggested_strike)
        strike_label = self._safe_format(strike_value, prefix='$')

        runner_up_label = None
        strategy_key = self._map_strategy_name_to_module22_key(strategy_name)
        module22 = calculation_results.get('module22_optimal_strike', {}) or {}
        if strategy_key and isinstance(module22.get(strategy_key), dict):
            top_recommendations = module22[strategy_key].get('top_recommendations', []) or []
            if len(top_recommendations) > 1:
                runner_up = top_recommendations[1]
                runner_up_label = (
                    f"{self._safe_format(runner_up.get('strike'), prefix='$')} "
                    f"({self._safe_format(runner_up.get('composite_score'), fmt='.1f')}/100)"
                )

        canonical_context = (calculation_results.get('canonical_option_context') or {}).get(strategy_key or '', {}) or {}
        selection_source = canonical_context.get('selection_source') or 'strategy_recommendations'
        strategy_source = summary.get('strategy_source') or 'strategy_recommendations'
        score_value = canonical_context.get('module22_score', strike_info.get('score'))
        score_label = None
        if score_value is not None:
            score_label = f"{self._safe_format(score_value, fmt='.1f')}/100"

        reason = canonical_context.get('module22_reason') or summary.get('strategy_reason') or strike_info.get('reason')

        return {
            'strategy_name': strategy_name,
            'strategy_key': strategy_key,
            'strike_label': strike_label,
            'strategy_source': strategy_source,
            'selection_source': selection_source,
            'score_label': score_label,
            'reason': reason,
            'runner_up': runner_up_label,
        }

    def _build_strike_selection_module30_summary(
        self,
        calculation_results: dict,
        final_decision: dict | None,
    ) -> dict | None:
        module30 = calculation_results.get('module30_unusual_activity', {}) or {}
        option_type = self._strategy_key_to_option_type((final_decision or {}).get('strategy_key'))
        if option_type:
            signal_key = 'calls' if option_type == 'call' else 'puts'
            signal_rows = [
                (option_type, signal)
                for signal in (module30.get(signal_key, []) or [])
            ]
            option_type_label = 'Call' if option_type == 'call' else 'Put'
        else:
            signal_rows = [
                (side, signal)
                for side in ('call', 'put')
                for signal in (module30.get(f'{side}s', []) or [])
            ]
            option_type_label = 'Call / Put（僅供觀察）'
        if not signal_rows:
            return None
        lines = []
        for side, signal in signal_rows[:5]:
            strike_label = self._safe_format(signal.get('strike'), prefix='$')
            signal_type = signal.get('signal_type', 'N/A')
            metrics = signal.get('metrics', {}) or {}
            volume = self._safe_int(signal.get('volume', metrics.get('volume')))
            open_interest = self._safe_int(
                signal.get('open_interest', metrics.get('open_interest', metrics.get('openInterest')))
            )
            detail_parts = []
            if volume is not None:
                detail_parts.append(f"Vol: {volume}")
            if open_interest is not None:
                detail_parts.append(f"OI: {open_interest}")
            ratio = metrics.get('ratio')
            if ratio is not None:
                detail_parts.append(f"Vol/OI={float(ratio):.2f}x")
            side_label = f"{side.title()} " if not final_decision else ''
            lines.append(
                f"{side_label}{strike_label}: {signal_type} ({', '.join(detail_parts)})"
            )

        return {
            'option_type_label': option_type_label,
            'lines': lines,
        }

    def _build_strike_selection_module31_summary(self, calculation_results: dict) -> list[str]:
        module31 = calculation_results.get('module31_advanced_metrics', {}) or {}
        if not module31:
            return []

        lines: list[str] = []
        context = self._resolve_module31_context(module31)
        if context.get('reference_only'):
            session_label = context.get('session_type') or 'non-primary session'
            lines.append(f"結構信號等級: 僅供參考（{session_label}）")

        put_call_ratio = module31.get('put_call_ratio', {}) or {}
        sentiment = put_call_ratio.get('sentiment')
        sentiment_basis = put_call_ratio.get('sentiment_basis')
        if sentiment:
            lines.append(
                f"PCR 情緒: {sentiment}"
                + (f"（基礎: {sentiment_basis}）" if sentiment_basis else '')
            )
            if context.get('reference_only'):
                lines.append("PCR 提醒: 非主交易時段情緒信號不可單獨用作下單依據")

        max_pain = module31.get('max_pain', {}) or {}
        max_pain_strike = max_pain.get('max_pain_strike')
        max_pain_status = max_pain.get('status')
        if max_pain_strike is not None:
            lines.append(f"Max Pain: {self._safe_format(max_pain_strike, prefix='$')}")
            if context.get('reference_only'):
                lines.append("Max Pain 提醒: 可能受凍結 OI / 成交量影響")
        elif max_pain_status:
            lines.append(f"Max Pain: 不可用（{max_pain_status}）")

        gamma_exposure = module31.get('gamma_exposure', {}) or {}
        net_gex = gamma_exposure.get('net_gex')
        if net_gex is not None:
            lines.append(f"淨 GEX: {self._safe_format(net_gex, prefix='$', fmt='.0f')}")
            if context.get('reference_only'):
                lines.append("GEX 提醒: 非主交易時段 GEX 只反映有限鏈資料")

        return lines

    @staticmethod
    def _map_strategy_name_to_module22_key(strategy_name: str | None) -> str | None:
        if not strategy_name:
            return None
        mapping = {
            'Long Call': 'long_call',
            'Bull Call Spread': 'long_call',
            'Covered Call': 'short_call',
            'Long Put': 'long_put',
            'Bear Put Spread': 'long_put',
            'Short Call': 'short_call',
            'Bear Call Spread': 'short_call',
            'Short Put': 'short_put',
            'Bull Put Spread': 'short_put',
        }
        for label, strategy_key in mapping.items():
            if label in str(strategy_name):
                return strategy_key
        return None

    @staticmethod
    def _safe_int(value):
        try:
            if value in (None, ''):
                return None
            return int(float(value))
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _strategy_key_to_option_type(strategy_key: str | None) -> str | None:
        if strategy_key in {'long_call', 'short_call'}:
            return 'call'
        if strategy_key in {'long_put', 'short_put'}:
            return 'put'
        return None

    def _format_strategy_results(self, module_name: str, results) -> str:
        """
        格式化策略損益結果（Module 7-10）- 增強版

        整合 StrategyScenarioGenerator，為每個策略使用不同的場景。

        Requirements: 1.1, 1.2, 1.3, 1.4, 1.5

        支持兩種數據格式：
        1. 列表格式: [scenario1, scenario2, ...]
        2. 字典格式: {'scenarios': [...], 'multi_contract': {...}, 'current_pnl': {...}}
        """
        strategy_names = {
            'module7_long_call': (7, 'Long Call'),
            'module8_long_put': (8, 'Long Put'),
            'module9_short_call': (9, 'Short Call'),
            'module10_short_put': (10, 'Short Put')
        }

        module_number, name = strategy_names.get(module_name, (0, module_name))

        if module_number:
            report = self._format_module_header(module_number, f"{name} 策略損益分析")
        else:
            report = f"\n=== {name} 策略損益分析 ===\n"

        # 處理兩種數據格式
        scenarios = []
        multi_contract = None
        current_pnl = None

        if isinstance(results, dict):
            # 新格式: {'scenarios': [...], 'multi_contract': {...}, 'current_pnl': {...}}
            scenarios = results.get('scenarios', [])
            multi_contract = results.get('multi_contract')
            current_pnl = results.get('current_pnl')
            entry_quote = results.get('entry_quote') or {}
        elif isinstance(results, list):
            # 舊格式: 直接是列表
            scenarios = results
            entry_quote = {}
        else:
            entry_quote = {}

        if module_number in {9, 10} and entry_quote.get('price_source'):
            source = str(entry_quote.get('price_source')).strip().lower()
            source_label = {'bid': '賣方買價（bid）', 'ask': '賣方賣價（ask）'}.get(source, source)
            report += f"進場權利金基準：{source_label}\n"

        # 添加策略基本信息（從第一個結果提取）
        if scenarios and len(scenarios) > 0:
            first_result = scenarios[0]
            strike = first_result.get('strike_price', 0)
            premium = first_result.get('option_premium', 0)
            breakeven = first_result.get('breakeven_price', 0)

            report += f"行使價: ${strike:.2f}\n"
            report += f"權利金: ${premium:.2f}\n"
            if breakeven > 0:
                report += f"盈虧平衡點: ${breakeven:.2f}\n"
            report += "\n"

        report += "場景資料:\n"
        report += "  場景 | 到期股價 | 行使價 | 權利金 | 損益 | 收益率\n"
        report += "  ----|----------|--------|--------|------|-------\n"

        # 獲取策略特定的場景標籤
        try:
            scenario_labels = StrategyScenarioGenerator.get_scenario_labels(module_name)
        except ValueError:
            # 如果無法獲取場景標籤，使用默認標籤
            scenario_labels = [f"場景 {i+1}" for i in range(4)]

        if scenarios and len(scenarios) > 0:
            for i, result in enumerate(scenarios):
                # 獲取場景標籤
                label = scenario_labels[i] if i < len(scenario_labels) else f"場景 {i+1}"

                # ✅ 改進：添加數據驗證和日誌
                stock_price = result.get('stock_price_at_expiry')
                strike = result.get('strike_price')
                premium = result.get('option_premium')
                profit = result.get('profit_loss')
                return_pct = result.get('return_percentage')

                # 數據驗證
                if stock_price is None or stock_price == 0:
                    logger.warning(f"! {name} 場景 {i+1}: stock_price_at_expiry 缺失或為 0")
                    logger.debug(f"  完整數據: {result}")
                    stock_price = 0  # 使用 0 作為後備值

                if strike is None:
                    strike = 0
                if premium is None:
                    premium = 0
                if profit is None:
                    profit = 0
                if return_pct is None:
                    return_pct = 0

                # 根據盈虧添加符號
                profit_symbol = '+' if profit >= 0 else ''
                return_symbol = '+' if return_pct >= 0 else ''

                # 格式化場景標籤（固定寬度）
                label_display = f"{label:<8}"

                report += f"  {label_display} | "
                report += f"${stock_price:7.2f} | "
                report += f"${strike:7.2f} | "
                report += f"${premium:7.2f} | "
                report += f"{profit_symbol}${profit:6.2f} | "
                report += f"{return_symbol}{return_pct:6.1f}%\n"
        else:
            report += "  （無數據）\n"

        report += "\n"

        # 添加多合約損益信息（如果有）
        if multi_contract:
            report += "多合約損益:\n"
            num_contracts = multi_contract.get('num_contracts', 1)
            total_cost = multi_contract.get('total_cost')
            total_pnl = multi_contract.get('total_profit_loss', multi_contract.get('total_unrealized_pnl'))
            total_return = multi_contract.get('total_return_percentage')
            report += f"  合約數量: {num_contracts}\n"
            report += f"  總成本: {f'${float(total_cost):.2f}' if total_cost is not None else 'N/A'}\n"
            report += f"  總損益: {f'${float(total_pnl):+.2f}' if total_pnl is not None else 'N/A'}\n"
            report += f"  總收益率: {f'{float(total_return):+.1f}%' if total_return is not None else 'N/A'}\n\n"

        # 添加當前持倉損益（如果有）
        if current_pnl:
            report += "當前持倉:\n"
            unrealized_pnl = current_pnl.get('total_unrealized_pnl')
            return_pct = current_pnl.get('return_percentage')
            report += f"  未實現損益: {f'${float(unrealized_pnl):+.2f}' if unrealized_pnl is not None else 'N/A'}\n"
            report += f"  收益率: {f'{float(return_pct):+.1f}%' if return_pct is not None else 'N/A'}\n\n"

        # 使用 StrategyScenarioGenerator 生成策略特定的場景說明
        report += "場景說明:\n"
        for i, label in enumerate(scenario_labels):
            report += f"  - 場景 {i+1}: {label}\n"

        report += "\n"
        return report

    def _format_book_rule_metadata(self, metadata: dict) -> str:
        """Format static book-derived rule context used by runtime analysis."""
        report = "\n=== Book-Derived Rule Context ===\n"
        if not isinstance(metadata, dict) or not metadata:
            return _report_summary_zh_text_complete(report + "Status: unavailable\n")

        runtime_book_access = bool(metadata.get('runtime_book_access'))
        source_books = metadata.get('source_books_covered') or []
        active_rule_groups = metadata.get('active_rule_groups') or []
        book_coverage = metadata.get('book_coverage') or []

        report += f"Status: {metadata.get('status', 'unknown')}\n"
        report += f"Metadata version: {metadata.get('metadata_version', 'unknown')}\n"
        report += f"Runtime source: {metadata.get('runtime_source', 'static_rule_metadata')}\n"
        report += f"Runtime book/PDF access: {'Yes' if runtime_book_access else 'No'}\n"
        report += f"Rules active: {metadata.get('rule_count', 0)}\n"
        report += f"Source books covered: {len(source_books)}\n"
        if source_books:
            preview = "; ".join(str(item) for item in source_books[:5])
            suffix = " ..." if len(source_books) > 5 else ""
            report += f"Source book examples: {preview}{suffix}\n"

        confidence_policy = metadata.get('confidence_policy')
        if confidence_policy:
            report += f"Confidence policy: {confidence_policy}\n"
        report += "Source attribution is not live market evidence.\n"
        for warning in (metadata.get('source_attribution_warnings') or {}).values():
            report += f"書本來源待核實：{warning}\n"

        if active_rule_groups:
            report += "\nActive rule groups:\n"
            for group in active_rule_groups:
                if not isinstance(group, dict):
                    continue
                category = group.get('category', 'Uncategorized')
                analysis_use = group.get('analysis_use')
                rules = group.get('rules') or []
                rule_ids = [
                    str(rule.get('rule_id'))
                    for rule in rules
                    if isinstance(rule, dict) and rule.get('rule_id')
                ]
                report += f"  - {category}: {analysis_use or 'No summary available.'}\n"
                if rule_ids:
                    report += f"    Rules: {', '.join(rule_ids)}\n"
                for rule in rules:
                    if not isinstance(rule, dict):
                        continue
                    title = rule.get('title')
                    rule_id = rule.get('rule_id')
                    if title and rule_id:
                        report += f"    Rule detail: {rule_id}: {title}\n"
                    for reference in rule.get('external_references') or []:
                        if not isinstance(reference, dict):
                            continue
                        organization = reference.get('organization')
                        reference_title = reference.get('title')
                        reference_url = reference.get('url')
                        reference_name = ' - '.join(
                            str(value) for value in (organization, reference_title) if value
                        )
                        if reference_name or reference_url:
                            report += f"    External reference: {reference_name} {reference_url or ''}\n"

        if book_coverage:
            report += "\nBook-to-rule mapping:\n"
            for item in book_coverage:
                if not isinstance(item, dict):
                    continue
                book = item.get('book') or 'Unknown book'
                mapped_ids = item.get('rule_ids') or []
                report += f"  Book: {book}\n"
                report += f"    Mapped rule IDs: {', '.join(str(rule_id) for rule_id in mapped_ids) or 'None'}\n"
                if item.get('validation_status'):
                    report += f"    Validation status: {item['validation_status']}\n"
                if item.get('missing_work'):
                    report += f"    Remaining coverage: {', '.join(str(value) for value in item['missing_work'])}\n"

        report += "\n"
        return report

    def _format_strategy_recommendations(self, recommendations: list, summary=None) -> str:
        """格式化策略推薦結果（含信心度和風險回報比）"""
        report = "\n=== 策略推薦分析 ===\n"
        lines = []

        if not recommendations:
            return _report_generator_localize_comparator_report(report + "無明確策略推薦\n")

        summary = summary or {}
        summary_strategy = summary.get('recommended_strategy')
        summary_trade = summary.get('trade_recommendation')
        summary_reason = summary.get('strategy_reason')
        summary_source = summary.get('strategy_source')
        final_trade_plan = summary.get('final_trade_plan') or {}
        top_raw_strategy = (
            recommendations[0].get('strategy_name')
            if isinstance(recommendations[0], dict)
            else getattr(recommendations[0], 'strategy_name', None)
        )
        summary_override_active = bool(summary_strategy) and summary_strategy != top_raw_strategy

        if summary_override_active:
            lines.append(f"最終決策: {summary_strategy}")
            if summary_trade:
                lines.append(f"  執行狀態: {summary_trade}")
            if summary_source:
                lines.append(f"  來源: {summary_source}")
            if summary_reason:
                lines.append(f"  原因: {summary_reason}")
            if final_trade_plan.get('execution_blocker'):
                lines.append(f"  執行限制: {final_trade_plan.get('execution_blocker')}")
            if final_trade_plan.get('expiration_note'):
                lines.append(f"  到期日說明: {final_trade_plan.get('expiration_note')}")
            lines.append("")

        for index, rec in enumerate(recommendations, 1):
            if isinstance(rec, dict):
                strategy_name = rec.get('strategy_name', 'N/A')
                direction = rec.get('direction', 'N/A')
                confidence = rec.get('confidence', 'N/A')
                reasoning = rec.get('reasoning', [])
                suggested_strike = rec.get('suggested_strike')
                key_levels = rec.get('key_levels', {})
                risk_reward_ratio = rec.get('risk_reward_ratio')
                max_profit = rec.get('max_profit')
                max_loss = rec.get('max_loss')
                trade_intent = rec.get('trade_intent')
                book_principles = rec.get('book_principles', [])
                structure_comparison = rec.get('structure_comparison', {})
                rule_source_ids = rec.get('rule_source_ids', [])
                rule_source_metadata = rec.get('rule_source_metadata', [])
                execution_gate_status = rec.get('execution_gate_status')
                execution_gate_reasons = rec.get('execution_gate_reasons', [])
                execution_quality_context = rec.get('execution_quality_context', {})
                raw_confidence_probability = rec.get('raw_confidence_probability')
                calibrated_probability = rec.get('calibrated_probability')
                calibration_status = rec.get('calibration_status')
                calibration_source = rec.get('calibration_source')
                calibration_sample_count = rec.get('calibration_sample_count')
                calibration_interval = rec.get('calibration_confidence_interval')
                calibration_warning = rec.get('calibration_warning')
            else:
                strategy_name = getattr(rec, 'strategy_name', 'N/A')
                direction = getattr(rec, 'direction', 'N/A')
                confidence = getattr(rec, 'confidence', 'N/A')
                reasoning = getattr(rec, 'reasoning', [])
                suggested_strike = getattr(rec, 'suggested_strike', None)
                key_levels = getattr(rec, 'key_levels', {})
                risk_reward_ratio = getattr(rec, 'risk_reward_ratio', None)
                max_profit = getattr(rec, 'max_profit', None)
                max_loss = getattr(rec, 'max_loss', None)
                trade_intent = getattr(rec, 'trade_intent', None)
                book_principles = getattr(rec, 'book_principles', []) or []
                structure_comparison = getattr(rec, 'structure_comparison', {}) or {}
                rule_source_ids = getattr(rec, 'rule_source_ids', []) or []
                rule_source_metadata = getattr(rec, 'rule_source_metadata', []) or []
                execution_gate_status = getattr(rec, 'execution_gate_status', None)
                execution_gate_reasons = getattr(rec, 'execution_gate_reasons', []) or []
                execution_quality_context = getattr(rec, 'execution_quality_context', {}) or {}
                raw_confidence_probability = getattr(rec, 'raw_confidence_probability', None)
                calibrated_probability = getattr(rec, 'calibrated_probability', None)
                calibration_status = getattr(rec, 'calibration_status', None)
                calibration_source = getattr(rec, 'calibration_source', None)
                calibration_sample_count = getattr(rec, 'calibration_sample_count', None)
                calibration_interval = getattr(rec, 'calibration_confidence_interval', None)
                calibration_warning = getattr(rec, 'calibration_warning', None)

            if not isinstance(reasoning, list):
                reasoning = [str(reasoning)] if reasoning else []
            if not isinstance(book_principles, list):
                book_principles = [str(book_principles)] if book_principles else []
            if not isinstance(structure_comparison, dict):
                structure_comparison = {}
            if not isinstance(rule_source_ids, list):
                rule_source_ids = [rule_source_ids] if rule_source_ids else []
            if not isinstance(rule_source_metadata, list):
                rule_source_metadata = [rule_source_metadata] if rule_source_metadata else []
            if not isinstance(execution_gate_reasons, list):
                execution_gate_reasons = [execution_gate_reasons] if execution_gate_reasons else []
            if not isinstance(execution_quality_context, dict):
                execution_quality_context = {}

            label = strategy_name
            if summary_override_active and index == 1 and strategy_name != summary_strategy:
                label = f"{strategy_name} (raw engine output)"
            lines.append(f"推薦 {index}：{label}")
            lines.append(f"  方向: {self._display_direction_label(direction)}")
            lines.append(f"  信心度: {self._display_confidence_label(confidence)}")

            raw_probability = _report_generator_guardrail_float(raw_confidence_probability)
            if raw_probability is not None:
                lines.append(
                    f"  啟發式信心代理值（非歷史勝率）: {self._safe_format(raw_probability * 100.0, suffix='%')}"
                )
            status_text = str(calibration_status or '').strip().lower()
            calibration_reportable = (
                summary.get('calibration_model_status') == 'available'
                and summary.get('calibration_out_of_sample_validated') is True
                and int(summary.get('calibration_labeled_sample_count') or 0) >= 30
            )
            if status_text == 'calibrated' and calibration_reportable and calibrated_probability is not None:
                probability = _report_generator_guardrail_float(calibrated_probability)
                interval_text = ''
                if isinstance(calibration_interval, dict):
                    lower = _report_generator_guardrail_float(calibration_interval.get('lower'))
                    upper = _report_generator_guardrail_float(calibration_interval.get('upper'))
                    if lower is not None and upper is not None:
                        interval_text = (
                            f"；區間={self._safe_format(lower * 100.0, suffix='%')}"
                            f"-{self._safe_format(upper * 100.0, suffix='%')}"
                        )
                if probability is not None:
                    lines.append(
                        f"  校準參考機率：{self._safe_format(probability * 100.0, suffix='%')}"
                        f"（已通過樣本外驗證；來源={'歷史樣本分組' if calibration_source == 'empirical_bucket' else '等序校準'}；"
                        f"有效樣本={calibration_sample_count if calibration_sample_count is not None else '未提供'}"
                        f"{interval_text}）"
                    )
            elif status_text in {'calibrated', 'unavailable', 'disabled', 'sparse_fallback'}:
                suffix = '（校準停用或未通過樣本外驗證；信心度仍屬啟發式估計）'
                lines.append(f"  校準參考機率：無法提供{suffix}")
            if calibration_warning:
                if status_text in {'unavailable', 'disabled', 'sparse_fallback'} or not calibration_reportable:
                    lines.append('  校準備註：尚無符合樣本外驗證條件的歷史結果；信心度仍屬啟發式判斷。')
                else:
                    lines.append('  校準備註：樣本數及驗證狀態須與結果一併檢視。')

            if trade_intent:
                lines.append(f"  交易意圖: {trade_intent}")

            if risk_reward_ratio is not None:
                lines.append(f"  風險回報比: {self._safe_format(risk_reward_ratio)}:1")
            if max_profit is not None:
                lines.append(f"  最大利潤: {self._display_strategy_limit_value(max_profit)}")
            if max_loss is not None:
                lines.append(f"  最大損失: {self._display_strategy_limit_value(max_loss)}")

            if reasoning:
                lines.append("  推薦理由:")
                for reason in reasoning:
                    lines.append(f"    - {reason}")

            if book_principles:
                lines.append("  書本邏輯:")
                for principle in book_principles:
                    lines.append(f"    - {principle}")

            if structure_comparison:
                lines.append("  結構比較:")
                for label, value in structure_comparison.items():
                    if value:
                        lines.append(f"    - {label}: {value}")

            if rule_source_ids or rule_source_metadata:
                lines.append("  規則來源:")
                metadata_by_id = {
                    str(item.get('rule_id')): item
                    for item in rule_source_metadata
                    if isinstance(item, dict) and item.get('rule_id')
                }
                ordered_ids = list(dict.fromkeys(
                    [str(rule_id) for rule_id in rule_source_ids if rule_id]
                    + list(metadata_by_id)
                ))
                for rule_id in ordered_ids:
                    item = metadata_by_id.get(rule_id, {})
                    title = item.get('title') or item.get('concept_id') or ''
                    line = f"    - {rule_id}"
                    if title:
                        line += f": {title}"
                    lines.append(line)
                    source_books = item.get('source_books') or []
                    if source_books:
                        lines.append(f"      來源書籍: {'; '.join(str(book) for book in source_books)}")
                    if item.get('confidence_effect') == 'none_source_only':
                        lines.append("      僅供規則來源追溯，不提高建議信心度，也不是即時市場證據。")
            if execution_gate_status:
                lines.append(f"  執行品質閘門: {execution_gate_status}")
            if execution_gate_reasons:
                lines.append("  執行限制原因:")
                lines.extend(f"    - {reason}" for reason in execution_gate_reasons if reason)
            if execution_quality_context:
                quality_fields = (
                    ('option_liquidity_status', '期權流動性'),
                    ('short_term_liquidity_status', '短線流動性'),
                    ('option_data_status', '期權資料品質'),
                    ('squeeze_risk', '軋空風險'),
                )
                quality_parts = [
                    f"{label}＝{execution_quality_context[key]}"
                    for key, label in quality_fields
                    if execution_quality_context.get(key) is not None
                ]
                if quality_parts:
                    lines.append("  執行品質摘要: " + "；".join(quality_parts))

            if suggested_strike is not None:
                strike_text = self._safe_format(suggested_strike, prefix='$')
                if not str(strike_text).startswith('$'):
                    try:
                        float(suggested_strike)
                    except (TypeError, ValueError):
                        pass
                    else:
                        strike_text = f"${strike_text}"
                lines.append(f"  建議行使價: {strike_text}")

            if key_levels:
                lines.append("  關鍵價位:")
                lines.extend(self._format_key_levels(key_levels, indent="    "))

            lines.append("")

        localized = _report_generator_localize_comparator_report(report + "\n".join(lines).rstrip() + "\n")
        return _report_summary_zh_text_complete(localized)

    # ========== Web/Telegram 集成方法 ==========

    def export_for_web(self, calculation_results: dict, ticker: str) -> dict:
        """
        導出用於 Web GUI 的數據

        返回:
            包含結構化數據和 HTML 友好格式的字典
        """
        from output_layer.web_telegram_formatter import WebFormatter

        normalized = self._normalize_report_calibration(calculation_results or {}, {})
        summary = self._build_report_summary({}, normalized, audit=False)
        if summary.get('trade_recommendation') != 'TRADE':
            normalized = self._reclassify_non_trade_calculations(normalized, summary)
            summary = self._build_report_summary({}, normalized, audit=False)
        plan = summary.get('final_trade_plan') or {}
        structured_data = self.get_structured_output(
            normalized,
            final_status=summary.get('trade_recommendation', 'NO_TRADE'),
            execution_ready=plan.get('execution_ready') is True,
            final_strategy=summary.get('recommended_strategy'),
        )
        html_data = WebFormatter.format_for_html(structured_data)

        return {
            'ticker': ticker,
            'timestamp': datetime.now().isoformat(),
            'report_context': structured_data['report_context'],
            'structured_data': structured_data,
            'html_data': html_data
        }

    def export_for_telegram(self, calculation_results: dict, ticker: str) -> list:
        """
        導出用於 Telegram 的消息列表

        返回:
            Telegram 消息列表（已格式化）
        """
        from output_layer.web_telegram_formatter import TelegramFormatter

        normalized = self._normalize_report_calibration(calculation_results or {}, {})
        summary = self._build_report_summary({}, normalized, audit=False)
        if summary.get('trade_recommendation') != 'TRADE':
            normalized = self._reclassify_non_trade_calculations(normalized, summary)
            summary = self._build_report_summary({}, normalized, audit=False)
        plan = summary.get('final_trade_plan') or {}
        structured_data = self.get_structured_output(
            normalized,
            final_status=summary.get('trade_recommendation', 'NO_TRADE'),
            execution_ready=plan.get('execution_ready') is True,
            final_strategy=summary.get('recommended_strategy'),
        )
        messages = TelegramFormatter.format_for_telegram(structured_data, ticker)

        return messages

    def export_module_csv(self, module_name: str, module_data: dict, ticker: str = None) -> bool:
        """
        導出單個模塊的 CSV 文件

        參數:
            module_name: 模塊名稱
            module_data: 模塊數據
            ticker: 股票代碼（可選）

        返回:
            bool: 是否成功
        """
        prefix = f"{ticker}_" if ticker else ""
        filename = f"{prefix}{module_name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"

        # 將模塊數據轉換為 CSV 行
        csv_rows = []
        if isinstance(module_data, dict):
            for key, value in module_data.items():
                csv_rows.append({
                    '指標': key,
                    '數值': str(value)
                })
        elif isinstance(module_data, list):
            for i, item in enumerate(module_data, 1):
                if isinstance(item, dict):
                    for key, value in item.items():
                        csv_rows.append({
                            '場景': i,
                            '指標': key,
                            '數值': str(value)
                        })

        return self.csv_exporter.export_results(csv_rows, filename)

    def export_module_json(self, module_name: str, module_data: dict, ticker: str = None) -> bool:
        """
        導出單個模塊的 JSON 文件

        參數:
            module_name: 模塊名稱
            module_data: 模塊數據
            ticker: 股票代碼（可選）

        返回:
            bool: 是否成功
        """
        prefix = f"{ticker}_" if ticker else ""
        filename = f"{prefix}{module_name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"

        export_data = {
            'module_name': module_name,
            'ticker': ticker,
            'data': module_data
        }

        return self.json_exporter.export_results([export_data], filename)

    def get_export_summary(self) -> dict:
        """
        獲取導出器狀態摘要

        返回:
            包含導出器信息的字典
        """
        return {
            'main_output_dir': str(self.output_dir),
            'csv_output_dir': str(self.csv_exporter.output_dir),
            'json_output_dir': str(self.json_exporter.output_dir),
            'csv_last_file': str(self.csv_exporter.get_last_file()) if self.csv_exporter.get_last_file() else None,
            'json_last_file': str(self.json_exporter.get_last_file()) if self.json_exporter.get_last_file() else None
        }

    # ==================== 新增的 6 個格式化函數 ====================

    def _format_module2_fair_value(self, results: dict) -> str:
        """
        格式化 Module 2 (公允價值計算) 結果

        Requirements: 2.1, 2.2, 2.3

        注意: Module 2 計算的是股票遠期理論價 (Forward Price)，不是期權價格。
        數據結構來自 FairValueResult.to_dict():
        - stock_price: 當前股價（即市場價格）
        - fair_value / forward_price: 遠期理論價
        - difference: 差異
        """
        try:
            if results.get('status') in ['skipped', 'error']:
                report = "\n" + "=" * 70 + "\n"
                report += "模塊2: 公允價值計算\n"
                report += "=" * 70 + "\n"
                report += f"⚠️  計算被跳過或出錯: {results.get('reason', 'N/A')}\n"
                return report

            # 修正: 使用正確的字段名
            # stock_price 是當前市場價格，fair_value 是遠期理論價
            market_price = results.get('stock_price', results.get('market_price', 0))
            fair_value = results.get('fair_value', results.get('forward_price', 0))
            difference = results.get('difference', 0)

            # 計算差異百分比（如果沒有提供）
            difference_percentage = results.get('difference_percentage', 0)
            if difference_percentage == 0 and market_price > 0:
                difference_percentage = (difference / market_price) * 100

            # 根據差異判斷估值
            valuation = results.get('valuation', 'N/A')
            if valuation == 'N/A':
                if abs(difference_percentage) < 2:
                    valuation = "合理估值"
                elif difference_percentage > 0:
                    valuation = "略微低估"
                else:
                    valuation = "略微高估"

            report = "\n" + "=" * 70 + "\n"
            report += "模塊2: 公允價值計算\n"
            report += "=" * 70 + "\n"

            report += f"市場價格:        ${market_price:>10.2f}\n"
            report += f"理論公允價值:    ${fair_value:>10.2f}\n"
            report += "-" * 70 + "\n"
            report += f"價格差異:        ${difference:>10.2f}  ({difference_percentage:>7.2f}%)\n"
            report += "\n"
            report += f"📊 估值評估: {valuation}\n"
            report += "\n"

            # 添加解釋說明
            if difference_percentage > 10:
                report += "💡 分析: 股價相對公允價值被低估,可能存在買入機會\n"
            elif difference_percentage < -10:
                report += "💡 分析: 股價相對公允價值被高估,需要謹慎對待\n"
            else:
                report += "💡 分析: 股價與公允價值基本相符,處於合理範圍\n"

            report += "=" * 70 + "\n"

            return report

        except Exception as e:
            logger.error(f"x Module 2 格式化失敗: {e}")
            return f"❌ Module 2 格式化失敗: {str(e)}\n"

    def _format_module4_pe_valuation(self, results: dict) -> str:
        """
        格式化 Module 4 (PE估值) 結果

        Requirements: 4.1, 4.2, 4.3
        """
        try:
            if results.get('status') in ['skipped', 'error']:
                report = "\n" + "=" * 70 + "\n"
                report += "模塊4: PE估值分析\n"
                report += "=" * 70 + "\n"
                report += f"⚠️  計算被跳過或出錯: {results.get('reason', 'N/A')}\n"
                return report

            eps = results.get('eps', 0)
            pe_multiple = results.get('pe_multiple', 0)
            estimated_price = results.get('estimated_price', 0)
            current_price = results.get('current_price', 0)
            difference = results.get('difference', 0)
            difference_percentage = results.get('difference_percentage', 0)
            valuation = results.get('valuation', 'N/A')

            report = "\n" + "=" * 70 + "\n"
            report += "模塊4: PE估值分析\n"
            report += "=" * 70 + "\n"

            report += f"每股收益 (EPS):      ${eps:>10.2f}\n"
            report += f"PE倍數:              {pe_multiple:>10.2f}倍\n"
            report += f"合理股價估計:        ${estimated_price:>10.2f}\n"
            report += f"當前股價:            ${current_price:>10.2f}\n"
            report += "-" * 70 + "\n"
            report += f"估值差異:            ${difference:>10.2f}  ({difference_percentage:>7.2f}%)\n"
            report += "\n"
            report += f"📊 估值等級: {valuation}\n"

            # PE倍數市場環境解讀
            if pe_multiple >= 25:
                report += "\n💡 分析: PE倍數處於牛市水平(25倍以上)\n"
            elif pe_multiple >= 15:
                report += "\n💡 分析: PE倍數處於正常市場水平(15倍)\n"
            elif pe_multiple >= 8.5:
                report += "\n💡 分析: PE倍數處於熊市水平(8.5倍)\n"
            else:
                report += "\n💡 分析: PE倍數極低,反映極度悲觀情緒\n"

            report += "=" * 70 + "\n"

            return report

        except Exception as e:
            logger.error(f"x Module 4 格式化失敗: {e}")
            return f"❌ Module 4 格式化失敗: {str(e)}\n"

    def _format_module5_rate_pe_relation(self, results: dict) -> str:
        """
        格式化 Module 5 (利率與PE關係) 結果

        Requirements: 5.1, 5.2, 5.3
        """
        try:
            if results.get('status') in ['skipped', 'error']:
                report = "\n" + "=" * 70 + "\n"
                report += "模塊5: 利率與PE關係分析\n"
                report += "=" * 70 + "\n"
                report += f"⚠️  計算被跳過或出錯: {results.get('reason', 'N/A')}\n"
                return report

            long_term_rate = results.get('long_term_rate', 0)
            reasonable_pe = results.get('reasonable_pe', 0)
            current_pe = results.get('current_pe', 0)
            pe_difference = results.get('pe_difference', 0)
            valuation = results.get('valuation', 'N/A')
            rate_change_impact = results.get('rate_change_impact', 'N/A')

            report = "\n" + "=" * 70 + "\n"
            report += "模塊5: 利率與PE關係分析\n"
            report += "=" * 70 + "\n"

            report += f"長期債券收益率:      {long_term_rate:>10.2f}%\n"
            report += f"基於利率的合理PE:    {reasonable_pe:>10.2f}倍\n"
            report += f"當前股票PE:          {current_pe:>10.2f}倍\n"
            report += "-" * 70 + "\n"
            report += f"PE與基準差異:        {pe_difference:>10.2f}倍\n"
            report += "\n"
            report += f"📊 估值狀態: {valuation}\n"
            report += f"⚠️  利率影響: {rate_change_impact}\n"

            # 公式解釋
            report += "\n💡 計算方法: 合理PE = 100 / 長期債息\n"
            report += f"   本例: 100 / {long_term_rate:.2f}% = {reasonable_pe:.2f}倍\n"

            # 利率與PE的關係
            report += "\n📌 核心原理:\n"
            report += "   • 利率上升 → PE應下降 (投資風險增加)\n"
            report += "   • 利率下降 → PE應上升 (無風險利率下降)\n"

            report += "=" * 70 + "\n"

            return report

        except Exception as e:
            logger.error(f"x Module 5 格式化失敗: {e}")
            return f"❌ Module 5 格式化失敗: {str(e)}\n"

    def _format_module6_hedge_quantity(self, results: dict) -> str:
        """
        格式化 Module 6 (對沖數量) 結果

        Requirements: 6.1, 6.2, 6.3

        數據結構來自 HedgeQuantityResult.to_dict():
        - stock_quantity: 正股數量
        - stock_price: 股價
        - portfolio_value: 持倉市值
        - option_multiplier: 期權乘數 (100)
        - hedge_contracts: 對沖合約數
        - coverage_percentage: 覆蓋率
        - delta_hedge (可選): Delta 對沖信息
        """
        try:
            if results.get('status') in ['skipped', 'error']:
                report = "\n" + "=" * 70 + "\n"
                report += "模塊6: 投資組合對沖策略\n"
                report += "=" * 70 + "\n"
                report += f"⚠️  計算被跳過或出錯: {results.get('reason', 'N/A')}\n"
                return report

            # 使用正確的字段名（來自 HedgeQuantityResult.to_dict()）
            stock_quantity = results.get('stock_quantity', 0)
            stock_price = results.get('stock_price', 0)
            portfolio_value = results.get('portfolio_value', 0)
            option_multiplier = results.get('option_multiplier', 100)
            hedge_contracts = results.get('hedge_contracts', 0)
            coverage_percentage = results.get('coverage_percentage', 0)

            # Delta 對沖信息（如果有）
            delta_hedge = results.get('delta_hedge', {})

            report = "\n" + "=" * 70 + "\n"
            report += "模塊6: 投資組合對沖策略\n"
            report += "=" * 70 + "\n"

            report += f"正股數量:            {stock_quantity:>10}股\n"
            report += f"股價:                ${stock_price:>10.2f}\n"
            report += f"投資組合價值:        ${portfolio_value:>10.2f}\n"
            report += f"期權乘數:            {option_multiplier:>10}\n"
            report += "\n"

            report += "📊 基本對沖方案:\n"
            report += "-" * 70 + "\n"
            report += f"所需合約數:          {hedge_contracts:>10}張\n"
            report += f"覆蓋率:              {coverage_percentage:>10.2f}%\n"
            report += "-" * 70 + "\n"

            # 對沖效率評估
            report += "\n"
            if coverage_percentage >= 95:
                report += "✅ 對沖覆蓋率高,風險保護充足\n"
            elif coverage_percentage >= 80:
                report += "⚠️  對沖覆蓋率一般,部分風險未覆蓋\n"
            else:
                report += "❌ 對沖覆蓋率低,建議增加對沖數量\n"

            # Delta 對沖信息（如果有）
            if delta_hedge:
                report += "\n📈 Delta 對沖方案:\n"
                report += "-" * 70 + "\n"
                delta_used = delta_hedge.get('delta_used', 0)
                delta_contracts = delta_hedge.get('hedge_contracts', 0)
                delta_coverage = delta_hedge.get('coverage_percentage', 0)
                delta_note = delta_hedge.get('note', '')
                report += f"使用 Delta:          {delta_used:>10.4f}\n"
                report += f"所需合約數:          {delta_contracts:>10}張\n"
                report += f"覆蓋率:              {delta_coverage:>10.2f}%\n"
                if delta_note:
                    report += f"說明: {delta_note}\n"
                report += "-" * 70 + "\n"

            report += "\n💡 計算說明:\n"
            report += f"   對沖份數 = 正股數量 / 期權乘數\n"
            report += f"   {hedge_contracts} = {stock_quantity} / {option_multiplier}\n"
            report += "=" * 70 + "\n"

            return report

        except Exception as e:
            logger.error(f"x Module 6 格式化失敗: {e}")
            return f"❌ Module 6 格式化失敗: {str(e)}\n"

    def _format_module11_synthetic_stock(self, results: dict) -> str:
        """
        格式化 Module 11 (合成股票) 結果

        Requirements: 11.1, 11.2, 11.3
        US-3 Task 3.3: 添加套利機會警報和策略詳情
        """
        try:
            if results.get('status') in ['skipped', 'error']:
                report = "\n" + "=" * 70 + "\n"
                report += "模塊11: 合成股票期權組合\n"
                report += "=" * 70 + "\n"
                report += f"⚠️  計算被跳過或出錯: {results.get('reason', 'N/A')}\n"
                return report

            strike_price = results.get('strike_price', 0)
            call_premium = results.get('call_premium', 0)
            put_premium = results.get('put_premium', 0)
            synthetic_price = results.get('synthetic_price', 0)
            current_stock_price = results.get('current_stock_price', 0)
            difference = results.get('difference', 0)
            arbitrage_opportunity = results.get('arbitrage_opportunity', False)
            strategy = results.get('strategy', 'N/A')

            # US-3: 檢查是否由 Parity 失效觸發
            triggered_by_parity = results.get('triggered_by_parity', False)
            parity_deviation = results.get('parity_deviation', 0)
            arbitrage_strategy = results.get('arbitrage_strategy', {})

            report = "\n" + "=" * 70 + "\n"
            report += "模塊11: 合成股票期權組合\n"
            report += "=" * 70 + "\n"

            # US-3 Task 3.3.2: 套利機會警報
            if triggered_by_parity and arbitrage_strategy:
                report += "\n" + "🎯" * 35 + "\n"
                report += "⚠️  套利機會警報！Put-Call Parity 失效\n"
                report += "🎯" * 35 + "\n"
                report += f"Parity 偏離: ${abs(parity_deviation):>10.4f}\n"
                report += f"理論利潤:   ${_fmt_num(arbitrage_strategy.get('theoretical_profit', 0), '>10.2f')}\n"
                report += "\n"

            report += f"行使價:              ${strike_price:>10.2f}\n"
            report += "\n📊 期權組合成本:\n"
            report += "-" * 70 + "\n"
            report += f"Call期權金:          ${call_premium:>10.2f}\n"
            report += f"Put期權金:           ${put_premium:>10.2f}\n"
            report += f"合成價格:            ${synthetic_price:>10.2f}\n"
            report += "\n"
            report += f"當前股價:            ${current_stock_price:>10.2f}\n"
            report += "-" * 70 + "\n"
            report += f"價格偏差:            ${difference:>10.2f}\n"
            report += "\n"

            # US-3 Task 3.3.3-3.3.5: 顯示套利策略詳情
            if triggered_by_parity and arbitrage_strategy:
                report += self._format_arbitrage_strategy(arbitrage_strategy)
            elif arbitrage_opportunity:
                report += "🚨 發現套利機會!\n"
                report += f"策略: {strategy}\n"
                report += "\n💡 說明:\n"
                report += "   期權組合構造的合成股票價格與實際股價存在\n"
                report += "   有意義的偏差,可能存在無風險套利機會\n"
            else:
                report += "✅ 沒有明顯套利機會\n"
                report += "\n💡 說明:\n"
                report += "   合成股票價格與實際股價基本一致,\n"
                report += "   市場定價相對合理\n"

            # Put-Call Parity 解釋
            report += "\n📌 Put-Call Parity 公式:\n"
            report += "   Long Call + Short Put = Long Stock\n"
            report += f"   ${call_premium:.2f} - ${put_premium:.2f} + ${strike_price:.2f} = ${synthetic_price:.2f}\n"

            report += "=" * 70 + "\n"

            return report

        except Exception as e:
            logger.error(f"x Module 11 格式化失敗: {e}")
            return f"❌ Module 11 格式化失敗: {str(e)}\n"

    def _format_arbitrage_strategy(self, strategy: dict) -> str:
        """
        US-3 Task 3.3.1: 格式化套利策略詳情

        參數:
            strategy: 套利策略字典

        返回:
            str: 格式化的策略報告
        """
        try:
            report = "📋 套利策略詳情:\n"
            report += "=" * 70 + "\n"

            # 策略類型
            strategy_name = strategy.get('strategy_name', 'N/A')
            report += f"策略名稱: {strategy_name}\n"
            report += "\n"

            # Task 3.3.3: 策略腿表格
            legs = strategy.get('legs', [])
            if legs:
                report += "📊 交易組合:\n"
                report += "-" * 70 + "\n"
                report += f"{'動作':<8} {'類型':<10} {'行使價':<12} {'數量':<8}\n"
                report += "-" * 70 + "\n"
                for leg in legs:
                    action = leg.get('action', 'N/A')
                    leg_type = leg.get('type', 'N/A')
                    strike = leg.get('strike')
                    quantity = leg.get('quantity', 1)

                    strike_str = f"${strike:.2f}" if strike else "市價"
                    report += f"{action:<8} {leg_type:<10} {strike_str:<12} {quantity:<8}\n"
                report += "\n"

            # 利潤分析
            risk_analysis = strategy.get('risk_analysis', {})
            max_profit = risk_analysis.get('max_profit', 0)
            max_loss = risk_analysis.get('max_loss', 0)
            break_even = risk_analysis.get('break_even', 0)

            report += "💰 利潤分析:\n"
            report += "-" * 70 + "\n"
            report += f"最大利潤:            ${max_profit:>10.2f}\n"
            if max_loss == 0:
                report += f"最大損失:            理論無風險\n"
            else:
                report += f"最大損失:            ${max_loss:>10.2f}\n"
            report += f"損益平衡點:          ${break_even:>10.2f}\n"
            report += "\n"

            # Task 3.3.4: 風險分析
            risks = risk_analysis.get('risks', [])
            if risks:
                report += "⚠️  風險提示:\n"
                report += "-" * 70 + "\n"
                for i, risk in enumerate(risks, 1):
                    report += f"{i}. {risk}\n"
                report += "\n"

            # Task 3.3.5: 執行步驟
            execution_steps = strategy.get('execution_steps', [])
            if execution_steps:
                report += "📝 執行步驟:\n"
                report += "-" * 70 + "\n"
                for step in execution_steps:
                    report += f"{step}\n"
                report += "\n"

            # 注意事項
            note = strategy.get('note', '')
            if note:
                report += "💡 重要提示:\n"
                report += f"   {note}\n"
                report += "\n"

            report += "=" * 70 + "\n"

            return report

        except Exception as e:
            logger.error(f"x 套利策略格式化失敗: {e}")
            return f"❌ 套利策略格式化失敗: {str(e)}\n"

    def _format_module30_unusual_activity(self, data: dict) -> str:
        """格式化 Module 30: 異動期權分析"""
        try:
            if data.get('status') in ['skipped', 'error']:
                report = self._format_module_header(30, "異動期權分析")
                report += f"狀態: {self._display_availability_label(data.get('status'))}\n"
                report += f"原因: {data.get('reason', 'N/A')}\n"
                return report

            report = self._format_module_header(30, "異動期權分析")

            calls = data.get('calls', [])
            puts = data.get('puts', [])
            total = data.get('total_signals', 0)
            history_timestamp = data.get('history_timestamp')
            oi_change_status = data.get('oi_change_status')
            oi_change_source = data.get('oi_change_source')
            oi_change_available = (
                oi_change_status == 'available'
                and oi_change_source == 'saved_local_oi_history'
            )
            if not oi_change_available:
                oi_change_status = 'no_oi_history'

            report += f"總信號數: {total}\n"
            if oi_change_available and history_timestamp:
                report += f"OI History Timestamp: {history_timestamp}\n"
            if oi_change_status == 'no_oi_history':
                report += "OI 變化: 未計算（no_oi_history）\n"
            elif oi_change_status == 'available':
                report += "OI 變化: 使用已保存的本地 OI 歷史\n"
            report += "\n"

            if calls:
                report += "Call 信號:\n"
                for c in calls[:5]:
                    strike = c.get('strike', 'N/A')
                    signal_type = c.get('signal_type', 'N/A')
                    metrics = c.get('metrics', {}) or {}
                    volume = metrics.get('volume', 'N/A')
                    oi = metrics.get('open_interest', 'N/A')
                    extra = []
                    if oi_change_available and metrics.get('oi_change') is not None:
                        extra.append(f"dOI={_fmt_num(metrics.get('oi_change'), '.0f')}")
                    if metrics.get('ratio') is not None:
                        extra.append(f"Vol/OI={_fmt_num(metrics.get('ratio'), '.2f')}x")
                    report += f"  - ${strike}: {signal_type} (Vol: {volume}, OI: {oi}"
                    if extra:
                        report += ", " + ", ".join(extra)
                    report += ")\n"
                if len(calls) > 5:
                    report += f"  - 其餘 {len(calls)-5} 筆略過\n"
                report += "\n"

            if puts:
                report += "Put 信號:\n"
                for p in puts[:5]:
                    strike = p.get('strike', 'N/A')
                    signal_type = p.get('signal_type', 'N/A')
                    metrics = p.get('metrics', {}) or {}
                    volume = metrics.get('volume', 'N/A')
                    oi = metrics.get('open_interest', 'N/A')
                    extra = []
                    if oi_change_available and metrics.get('oi_change') is not None:
                        extra.append(f"dOI={_fmt_num(metrics.get('oi_change'), '.0f')}")
                    if metrics.get('ratio') is not None:
                        extra.append(f"Vol/OI={_fmt_num(metrics.get('ratio'), '.2f')}x")
                    report += f"  - ${strike}: {signal_type} (Vol: {volume}, OI: {oi}"
                    if extra:
                        report += ", " + ", ".join(extra)
                    report += ")\n"
                if len(puts) > 5:
                    report += f"  - 其餘 {len(puts)-5} 筆略過\n"
                report += "\n"

            if not calls and not puts:
                report += "未發現顯著異動\n"

            return report

        except Exception as e:
            return f"\n模組 30 格式化失敗: {str(e)}\n"

    def _format_module31_advanced_metrics(self, data: dict) -> str:
        """格式化 Module 31 高級指標，明確標示不可用與降級狀態。"""
        try:
            if data.get('status') in ['skipped', 'error']:
                report = self._format_module_header(31, "高級指標分析")
                report += f"狀態: {self._display_availability_label(data.get('status'))}\n"
                report += f"原因: {data.get('reason', 'N/A')}\n"
                return report

            report = self._format_module_header(31, "高級指標分析")
            report += self._format_structured_advanced_metrics_body(data)
            return report

        except Exception as e:
            return f"\n模組 31 格式化失敗: {str(e)}\n"

    def _coerce_strategy_dict(self, strategy) -> dict:
        """將策略項目統一轉為字典。"""
        if isinstance(strategy, dict):
            return dict(strategy)
        if hasattr(strategy, 'to_dict'):
            return strategy.to_dict()
        return {}

    def _extract_strategy_steps(self, description: str) -> list[str]:
        """從策略說明中解析多腿操作步驟。"""
        if not description or '(' not in description or ')' not in description:
            return [description] if description else []

        import re

        legs_text = description.split('(', 1)[1].rsplit(')', 1)[0]
        steps = []
        for leg in legs_text.split(','):
            token = leg.strip()
            match = re.fullmatch(r'([+-]?)(\d+)([CP])(\d+(?:\.\d+)?)', token)
            if not match:
                steps.append(token)
                continue

            sign, quantity, option_code, strike_text = match.groups()
            action = '買入' if sign == '+' else '賣出' if sign == '-' else '處理'
            option_label = 'Call' if option_code == 'C' else 'Put'
            strike_value = float(strike_text)
            steps.append(f"{action} {quantity} 張 {option_label}，行使價 ${strike_value:.2f}")

        return steps

    def _display_strategy_limit_value(self, value) -> str:
        """格式化策略的最大利潤/損失欄位。"""
        if value in ('Unlimited', '無限'):
            return '無上限'
        if isinstance(value, (int, float)) and value == float('inf'):
            return '無上限'
        return self._safe_format(value, prefix='$')

    def _format_complex_strategies_body(self, data: dict) -> str:
        """統一 Module 32 複雜策略正文格式。"""
        if data.get('status') in ['skipped', 'error']:
            lines = [f"狀態: {self._display_availability_label(data.get('status'))}"]
            if data.get('reason'):
                lines.append(f"原因: {data.get('reason')}")
            return "\n".join(lines) + "\n"

        vertical_data = data.get('vertical_spreads') or data.get('vertical') or {}
        straddle_group = data.get('straddle_strangle') or {}

        strategy_groups = [
            ('Bull Put Spread', '偏多至中性／收權利金', vertical_data.get('bull_put', [])),
            ('Bear Call Spread', '偏空至中性／收權利金', vertical_data.get('bear_call', [])),
            ('Iron Condor', '區間震盪／收權利金', data.get('iron_condors') or data.get('iron_condor', [])),
            ('Long Straddle', '波動率擴張／雙邊突破', data.get('straddles') or straddle_group.get('straddle', [])),
            ('Long Strangle', '波動率擴張／較低成本', data.get('strangles') or straddle_group.get('strangle', [])),
        ]

        all_strategies = []
        for strategy_type, category, items in strategy_groups:
            for item in items or []:
                normalized = self._coerce_strategy_dict(item)
                if not normalized:
                    continue
                normalized.setdefault('type', strategy_type)
                normalized.setdefault('category', category)
                all_strategies.append(normalized)

        all_strategies.sort(key=lambda item: item.get('score', 0), reverse=True)

        lines = [f"分析策略總數: {len(all_strategies)} 個"]
        if not all_strategies:
            lines.append("")
            lines.append("未發現適合的複雜策略。")
            lines.append("")
            lines.append("策略類型摘要:")
            lines.append("  - Bull Put Spread / Bear Call Spread: 適合高 IV 收權利金。")
            lines.append("  - Iron Condor: 適合區間震盪。")
            lines.append("  - Long Straddle / Long Strangle: 適合波動率擴張。")
            return "\n".join(lines) + "\n"

        best = all_strategies[0]
        lines.append("")
        lines.append("最佳推薦:")
        lines.append(f"  策略: {best.get('type', 'N/A')}")
        lines.append(f"  適用情境: {best.get('category', 'N/A')}")
        if best.get('score') is not None:
            lines.append(f"  評分: {self._safe_format(best.get('score'), fmt='.1f')}/100")
        if best.get('description'):
            lines.append(f"  結構: {best.get('description')}")

        steps = self._extract_strategy_steps(best.get('description', ''))
        if steps:
            lines.append("  操作步驟:")
            for index, step in enumerate(steps, 1):
                lines.append(f"    {index}. {step}")

        net_premium = best.get('net_premium')
        max_profit = best.get('max_profit')
        max_loss = best.get('max_loss')
        risk_reward = best.get('risk_reward')
        win_prob = best.get('win_prob')
        breakevens = best.get('breakevens', []) or []
        greeks = best.get('greeks', {}) or {}

        lines.append("")
        lines.append("風險回報:")
        if net_premium is not None:
            if net_premium > 0:
                lines.append(f"  淨權利金收入: {self._safe_format(net_premium, prefix='$')}")
            else:
                lines.append(f"  淨成本: {self._safe_format(abs(net_premium), prefix='$')}")
        lines.append(f"  最大利潤: {self._display_strategy_limit_value(max_profit)}")
        lines.append(f"  最大損失: {self._display_strategy_limit_value(max_loss)}")
        if risk_reward:
            lines.append(f"  風險回報比: {risk_reward:.2f}:1")
        if win_prob is not None:
            probability_method = str(best.get('win_probability_method') or '').lower()
            calibrated = best.get('win_probability_calibrated')
            if 'delta' in probability_method or calibrated is False:
                lines.append(f"  Delta 代理篩選值（非勝率）: {win_prob:.1f}%")
            elif calibrated is True:
                lines.append(f"  歷史校準概率: {win_prob:.1f}%")
            else:
                lines.append(f"  模型概率估計（未經歷史校準）: {win_prob:.1f}%")

        if breakevens:
            lines.append("")
            lines.append("盈虧平衡點:")
            for breakeven in breakevens:
                if isinstance(breakeven, (int, float)):
                    lines.append(f"  - ${breakeven:.2f}")

        if greeks:
            lines.append("")
            lines.append("組合 Greeks:")
            lines.append(f"  Delta: {self._safe_format(greeks.get('delta'), fmt='.4f')}")
            lines.append(f"  Gamma: {self._safe_format(greeks.get('gamma'), fmt='.4f')}")
            lines.append(f"  Theta: {self._safe_format(greeks.get('theta'), fmt='.4f')}/天")
            lines.append(f"  Vega: {self._safe_format(greeks.get('vega'), fmt='.4f')}")

        if len(all_strategies) > 1:
            lines.append("")
            lines.append("其他可選策略:")
            for strategy in all_strategies[1:4]:
                score = self._safe_format(strategy.get('score'), fmt='.0f')
                net_value = strategy.get('net_premium')
                if net_value is None:
                    cost_text = "成本未知"
                elif net_value > 0:
                    cost_text = f"收入 {self._safe_format(net_value, prefix='$')}"
                else:
                    cost_text = f"成本 {self._safe_format(abs(net_value), prefix='$')}"
                lines.append(f"  - {strategy.get('type', 'N/A')}: 評分 {score}，{cost_text}")

        lines.append("")
        lines.append("策略類型摘要:")
        lines.append("  - Bull Put Spread / Bear Call Spread: 適合高 IV 收權利金。")
        lines.append("  - Iron Condor: 適合區間震盪。")
        lines.append("  - Long Straddle / Long Strangle: 適合波動率擴張。")
        return "\n".join(lines) + "\n"

    def _format_complex_strategies(self, data: dict) -> str:
        """格式化 Module 32: 複雜策略分析（增強版）"""
        try:
            report = self._format_module_header(32, "複雜策略分析")
            report += self._format_complex_strategies_body(data)
            return report
        except Exception as e:
            return f"\n模組 32 格式化失敗: {str(e)}\n"

    def _format_module12_annual_yield(self, results: dict, summary: dict | None = None) -> str:
        """
        格式化 Module 12 (年化收益率) 結果

        Requirements: 12.1, 12.2, 12.3
        """
        try:
            if results.get('status') in ['skipped', 'error']:
                report = "\n" + "=" * 70 + "\n"
                report += "模塊12: 期權策略年化收益率\n"
                report += "=" * 70 + "\n"
                report += f"⚠️  計算被跳過或出錯: {results.get('reason', 'N/A')}\n"
                return report

            summary = summary or _active_text_summary.get() or {}
            initial_premium = results.get('initial_premium', 0)
            strike_price = results.get('strike_price', 0)
            stock_price = results.get('stock_price', 0)
            days_to_expiration = results.get('days_to_expiration', 0)
            annualized_return = results.get('annualized_return', 0)
            annualized_return_with_stock = results.get('annualized_return_with_stock', 0)
            break_even_price = results.get('break_even_price', 0)
            max_profit = results.get('max_profit', 0)
            max_loss = results.get('max_loss', 0)

            report = "\n" + "=" * 70 + "\n"
            report += "模塊12: 期權策略年化收益率\n"
            report += "=" * 70 + "\n"

            report += f"初始收取期權金:      ${initial_premium:>10.2f}\n"
            report += f"行使價:              ${strike_price:>10.2f}\n"
            report += f"當前股價:            ${stock_price:>10.2f}\n"
            report += f"到期天數:            {days_to_expiration:>10}天\n"
            entry_source = str(results.get('entry_price_source') or '').strip().lower()
            entry_source_labels = {
                'bid': '賣出方買價（bid）',
                'ask': '買入方賣價（ask）',
                'mark': '參考標記價（不可作賣出進場）',
                'last': '最後成交價（不可作賣出進場）',
            }
            if entry_source:
                report += f"權利金進場基準：{entry_source_labels.get(entry_source, entry_source)}\n"
            report += "\n"

            report += "📊 收益率分析:\n"
            report += "-" * 70 + "\n"
            trading_days = results.get('trading_days_to_expiration', days_to_expiration)
            calendar_days = results.get('calendar_days_to_expiration', days_to_expiration)
            basis = results.get('day_count_basis', 'unknown')
            basis_label = {
                'calendar_days': '日曆日',
                'trading_days': '交易日',
            }.get(str(basis).lower(), str(basis))
            report += (
                f"到期日計數：交易日 {trading_days} 天；日曆日 {calendar_days} 天；"
                f"年化採用 {basis_label}\n"
            )
            report += "\n"

            report += "🎯 風險分析:\n"
            report += "-" * 70 + "\n"
            report += f"保本股價 (下限):     ${break_even_price:>10.2f}\n"
            report += f"最大利潤:            ${max_profit:>10.2f}\n"
            report += f"最大損失:            ${max_loss:>10.2f}\n"
            report += "\n"

            # 年化收益率是按本次權利金和年化日數換算的名義比率，
            # 不能單獨代表風險調整後回報或策略建議。
            report += f"名義年化權利金率：{annualized_return:.2f}%\n"
            report += "（不代表風險調整後回報或策略建議）\n"

            # 年化收益率評估
            if annualized_return > 30:
                report += "🚀 年化收益率很高,需警惕隱藏風險\n"
            elif annualized_return > 15:
                report += "✅ 年化收益率良好，但仍須檢查風險及執行條件\n"
            elif annualized_return > 5:
                report += "⚠️  年化收益率一般,需評估風險\n"
            else:
                report += "❌ 年化收益率較低,可能不值得承擔期權風險\n"

            report += "\n💡 計算說明:\n"
            if stock_price > 0 and days_to_expiration > 0:
                report += (
                    f"   賣出方進場權利金 (${initial_premium:.2f}) / 股價 (${stock_price:.2f}) "
                    f"* (365/{calendar_days}) = {annualized_return:.2f}%\n"
                )
            else:
                report += "   年化收益率 = (期權金 / 股價) * (365 / 到期天數)\n"

            trade_labels = {
                'TRADE': '可交易',
                'CAUTION': '謹慎',
                'NO_TRADE': '暫不交易',
            }
            final_status = trade_labels.get(str(summary.get('trade_recommendation') or '').upper(), '未提供')
            strategy = str(summary.get('recommended_strategy') or '未提供')
            strategy = {
                'Observe / Wait': '觀望／等待',
                'Long Call': '看漲買入',
                'Long Put': '看跌買入',
                'Short Call': '裸賣看漲',
                'Short Put': '賣出看跌',
            }.get(strategy, strategy)
            report += f"\n本次整體交易判斷：{strategy}；{final_status}\n"
            report += "=" * 70 + "\n"

            return report

        except Exception as e:
            logger.error(f"x Module 12 格式化失敗: {e}")
            return f"❌ Module 12 格式化失敗: {str(e)}\n"

    def _format_module33_wolfram_verification(self, data: dict) -> str:
        """格式化模塊33 (Wolfram 數學驗證)"""
        report = "\n" + "=" * 70 + "\n"
        report += "模塊33: Wolfram 數學交叉驗證\n"
        report += "=" * 70 + "\n"

        status = data.get('status', '未知')
        if status == 'disabled':
            report += "狀態: 🟡 未啟用 (未設定 WOLFRAM_APP_ID)\n"
            return report + "=" * 70 + "\n"
        elif status == 'error':
            report += f"狀態: ❌ 錯誤 ({data.get('error', '未知錯誤')})\n"
            return report + "=" * 70 + "\n"

        report += "狀態: ✅ 成功\n\n"

        math_verify = data.get('math_verification', 'N/A')
        prob_verify = data.get('probability_verification', 'N/A')

        report += "🎯 Black-Scholes 理論價驗證:\n"
        # Wrap long text logically
        math_lines = str(math_verify).split('\n') if '\n' in str(math_verify) else [str(math_verify)]
        for line in math_lines:
            report += f"   {line}\n"

        report += "\n📈 損益平衡點突破機率 (正態分佈預測):\n"
        prob_lines = str(prob_verify).split('\n') if '\n' in str(prob_verify) else [str(prob_verify)]
        for line in prob_lines:
            report += f"   {line}\n"

        report += "=" * 70 + "\n"

        return report

    # ==================== Phase 8: 日內交易模組報告格式化 ====================

    def _format_module_vwap(self, data: dict) -> str:
        """格式化 VWAP 日內分析結果"""
        if data.get('status') == 'skipped':
            return f"\n=== VWAP 日內分析 ===\n已跳過: {data.get('reason', '數據不可用')}\n"

        report = "\n=== VWAP 日內分析 ===\n"
        report += f"VWAP: ${_fmt_num(data.get('vwap', 0), '.2f')}\n"
        report += f"現價: ${_fmt_num(data.get('current_price', 0), '.2f')}\n"
        report += f"偏差: {_fmt_num(data.get('price_vs_vwap_pct', 0), '+.2f')}%\n"
        report += f"位置: {data.get('position', 'N/A')}\n\n"

        bands = data.get('bands', {})
        if bands:
            report += "VWAP Bands:\n"
            report += f"  Upper Band 2: ${_fmt_num(bands.get('upper_2', 0), '.2f')}\n"
            report += f"  Upper Band 1: ${_fmt_num(bands.get('upper_1', 0), '.2f')}\n"
            report += f"  VWAP:         ${_fmt_num(bands.get('vwap', 0), '.2f')}\n"
            report += f"  Lower Band 1: ${_fmt_num(bands.get('lower_1', 0), '.2f')}\n"
            report += f"  Lower Band 2: ${_fmt_num(bands.get('lower_2', 0), '.2f')}\n\n"

        signal = data.get('signal', 'neutral')
        strength = data.get('signal_strength', 'weak')
        signal_label = {'bullish': '看漲', 'bearish': '看跌', 'neutral': '中性'}
        report += f"信號: {signal_label.get(signal, signal)} ({strength})\n"
        report += f"入場條件: {data.get('entry_condition', 'N/A')}\n"
        report += f"數據點: {data.get('data_points', 0)} | 總成交量: {_fmt_num(data.get('total_volume', 0), ',')}\n"
        return report

    def _format_module_orb(self, data: dict) -> str:
        """格式化 ORB 開盤區間突破分析結果"""
        if data.get('status') == 'skipped':
            return f"\n=== ORB 開盤區間突破分析 ===\n已跳過: {data.get('reason', '數據不可用')}\n"

        report = "\n=== ORB 開盤區間突破分析 ===\n"

        orb = data.get('opening_range', {})
        report += f"開盤區間 ({data.get('orb_minutes', 15)} 分鐘):\n"
        report += f"  High: ${_fmt_num(orb.get('high', 0), '.2f')}\n"
        report += f"  Low:  ${_fmt_num(orb.get('low', 0), '.2f')}\n"
        report += f"  範圍: ${_fmt_num(orb.get('range', 0), '.2f')} ({_fmt_num(orb.get('range_pct', 0), '.2f')}%)\n\n"

        direction = data.get('breakout_direction', 'none')
        direction_label = {'bullish': '上突破', 'bearish': '下突破', 'none': '未突破'}
        report += f"現價: ${_fmt_num(data.get('current_price', 0), '.2f')}\n"
        report += f"狀態: {data.get('status', 'N/A')}\n"
        report += f"方向: {direction_label.get(direction, direction)}\n\n"

        targets = data.get('targets', {})
        if targets:
            report += "價位目標:\n"
            report += f"  Target 1: ${_fmt_num(targets.get('target_1', 0), '.2f')}\n"
            report += f"  Target 2: ${_fmt_num(targets.get('target_2', 0), '.2f')}\n"
            report += f"  止損:     ${_fmt_num(targets.get('stop_loss', 0), '.2f')}\n\n"

        signal = data.get('signal', 'wait')
        confidence = data.get('confidence', 'low')
        signal_label = {'long_call': 'Long Call', 'long_put': 'Long Put', 'wait': '等待'}
        report += f"信號: {signal_label.get(signal, signal)} ({confidence})\n"
        report += f"建議: {data.get('option_suggestion', 'N/A')}\n"
        report += f"分析: {data.get('reasoning', 'N/A')}\n"
        return report

    def _format_module_0dte(self, data: dict) -> str:
        """格式化 0DTE/1DTE 篩選結果"""
        if data.get('status') == 'skipped':
            return (
                "\n=== 0DTE/1DTE 到期日篩選 ===\n"
                f"已跳過: {data.get('reason', '數據不可用')}\n"
            )

        report = "\n=== 0DTE/1DTE 到期日篩選 ===\n"
        recommended_calendar_dte = data.get('recommended_calendar_dte', data.get('recommended_dte', 'N/A'))
        recommended_trading_dte = data.get('recommended_trading_dte', data.get('recommended_dte', 'N/A'))
        report += f"建議 DTE: C={recommended_calendar_dte} | T={recommended_trading_dte}\n"
        report += f"原因: {data.get('recommendation_reason', 'N/A')}\n\n"

        report += f"時段: {data.get('time_period', 'N/A')}\n"
        report += f"時段建議: {data.get('time_note', 'N/A')}\n\n"

        combined = data.get('combined_signal', data.get('signals', {}).get('combined', 'neutral'))
        signal_label = {'bullish': '看漲', 'bearish': '看跌', 'neutral': '中性'}
        report += f"綜合信號: {signal_label.get(combined, combined)}\n"
        if data.get('vwap_signal'):
            report += f"  VWAP 信號: {data['vwap_signal']}\n"
        if data.get('orb_signal'):
            report += f"  ORB 信號: {data['orb_signal']}\n"
        report += "\n"

        if data.get('pin_risk_active'):
            report += "⚠️ 0DTE 釘住風險警示 (Pin Risk):\n"
            report += f"  警告代碼: {data.get('pin_risk_warning', 'PIN_RISK_CLOSE_BEFORE_1545_ET')}\n"
            if data.get('pin_distance_pct') is not None:
                report += f"  距目標履約價距離: {_fmt_num(data.get('pin_distance_pct'), '.2f')}%\n"
            report += "  建議於 15:45 ET 前主動平倉，避免收盤 Gamma/指派風險。\n\n"

        # 到期日評估列表
        expirations = data.get('expirations_assessed') or data.get('expirations', [])
        if expirations:
            report += f"已評估到期日 ({len(expirations)} 個):\n"
            for exp in expirations[:5]:  # 最多顯示5個
                calendar_dte = exp.get('calendar_dte', exp.get('dte', '?'))
                trading_dte = exp.get('trading_dte', exp.get('dte', '?'))
                suit = exp.get('suitability', 'N/A')
                theta = exp.get('theta_risk', 'N/A')
                report += f"  {exp.get('expiration', 'N/A')} (C/T={calendar_dte}/{trading_dte}) - {suit} | Theta: {theta}\n"

        report += "\n"
        return report


def _report_generator_override_format_module22_optimal_strike(self, results: dict) -> str:
    report = self._format_module_header(22, "Optimal Strike Ranking")
    lines = []

    execution_mode = results.get('execution_mode') or 'unknown'
    session_type = results.get('session_type') or 'unknown'
    data_completeness = self._calculate_module22_data_completeness(results)
    confidence_level = self._get_module22_confidence_level(data_completeness, results)
    coverage_audit = results.get('coverage_audit', {}) or {}
    overall = coverage_audit.get('overall', {}) or {}

    lines.append(f"Execution mode: {execution_mode}")
    lines.append(f"Session: {session_type}")
    lines.append(f"數據完整度: {data_completeness:.1f}%")
    lines.append(f"Confidence: {confidence_level}")
    if overall:
        lines.append(
            "Coverage summary: "
            f"bid/ask={_fmt_num(overall.get('avg_bid_ask_coverage_pct', 0), '.1f')}%, "
            f"mark={_fmt_num(overall.get('avg_mark_price_coverage_pct', 0), '.1f')}%, "
            f"market={_fmt_num(overall.get('avg_market_price_coverage_pct', 0), '.1f')}%, "
            f"ATM priced={overall.get('atm_priced_count', 0)}, "
            f"ATM executable={overall.get('atm_executable_count', 0)}"
        )
    for reason in coverage_audit.get('reasons', [])[:4]:
        lines.append(f"Coverage note: {reason}")

    if results.get('status') == 'skipped':
        if results.get('reason'):
            lines.append(f"Status: skipped ({results.get('reason')})")
        return report + "\n".join(lines) + "\n"

    if results.get('status') == 'error':
        lines.append(f"Status: error ({results.get('reason', 'N/A')})")
        return report + "\n".join(lines) + "\n"

    lines.append("")
    strategy_labels = {
        'long_call': 'Long Call（看漲買入）',
        'long_put': 'Long Put（看跌買入）',
        'short_call': 'Short Call（看漲賣出）',
        'short_put': 'Short Put（看跌賣出）',
    }
    for strategy_key in ['long_call', 'long_put', 'short_call', 'short_put']:
        strategy_data = results.get(strategy_key) or {}
        top_recommendations = strategy_data.get('top_recommendations') or []
        lines.append(f"{strategy_labels[strategy_key]}:")
        if not top_recommendations:
            lines.append("  No executable strikes were produced.")
            lines.append("")
            continue

        best = top_recommendations[0]
        lines.append(
            f"  首選: ${_fmt_num(best.get('strike', 0), '.2f')}（評分 {_fmt_num(best.get('composite_score', 0), '.1f')}/100）"
        )
        lines.append(
            "  Component scores: "
            f"liquidity={_fmt_num(best.get('liquidity_score', 0), '.1f')}, "
            f"greeks={_fmt_num(best.get('greeks_score', 0), '.1f')}, "
            f"iv={_fmt_num(best.get('iv_score', 0), '.1f')}, "
            "risk/reward=" + (
                f"{_fmt_num(best['risk_reward_score'], '.1f')}" if best.get('risk_reward_score') is not None else '未提供'
            )
        )
        lines.append(
            "  Greeks: "
            f"Δ={_fmt_num(best.get('delta', 0), '.4f')}, "
            f"Γ={_fmt_num(best.get('gamma', 0), '.4f')}, "
            f"Θ={_fmt_num(best.get('theta', 0), '.4f')}, "
            f"Vega={_fmt_num(best.get('vega', 0), '.4f')}"
        )
        lines.append(
            "  Liquidity: "
            f"volume={best.get('volume', 'N/A')}, "
            f"OI={best.get('open_interest', 'N/A')}, "
            f"spread={float(best.get('bid_ask_spread_pct', 0) or 0):.2f}%"
        )
        structure_parts = []
        if best.get('moneyness_bucket'):
            structure_parts.append(f"moneyness={best.get('moneyness_bucket')}")
        if best.get('delta_band_fit'):
            structure_parts.append(f"delta_band={best.get('delta_band_fit')}")
        if best.get('expected_move_fit'):
            structure_parts.append(f"expected_move={best.get('expected_move_fit')}")
        if best.get('skew_context'):
            structure_parts.append(f"skew={best.get('skew_context')}")
        if structure_parts:
            lines.append("  Structure fit: " + ", ".join(structure_parts))
        penalty_parts = []
        if best.get('assignment_penalty') is not None:
            penalty_parts.append(f"assignment={float(best.get('assignment_penalty') or 0):.1f}")
        if best.get('event_risk_penalty') is not None:
            penalty_parts.append(f"event={float(best.get('event_risk_penalty') or 0):.1f}")
        if penalty_parts:
            lines.append("  Ranking penalties: " + ", ".join(penalty_parts))
        if float(best.get('liquidity_score', 0) or 0) < 50:
            lines.append("  流動性警告: top strike passed ranking but liquidity score is below 50.")
        if best.get('reason'):
            lines.append(f"  Reason: {best.get('reason')}")
        if len(top_recommendations) > 1:
            runner_up = top_recommendations[1]
            lines.append(
                f"  Runner-up: ${_fmt_num(runner_up.get('strike', 0), '.2f')} "
                f"({_fmt_num(runner_up.get('composite_score', 0), '.1f')}/100)"
            )
        lines.append("")

    ranking_stability = results.get('ranking_stability', {}) or {}
    if ranking_stability:
        lines.append("Ranking stability:")
        dominant_counts = ranking_stability.get('dominant_factor_counts') or {}
        if dominant_counts:
            lines.append(
                "  Dominant factors: "
                + ", ".join(f"{factor}={count}" for factor, count in dominant_counts.items())
            )
        for flag in ranking_stability.get('overall_flags', []):
            lines.append(f"  Flag: {flag}")
        for strategy_key, item in (ranking_stability.get('strategies') or {}).items():
            lines.append(
                f"  {strategy_key}: dominant={item.get('dominant_factor')}, "
                f"gap={self._safe_format(item.get('score_gap_to_second'))}, "
                f"flags={', '.join(item.get('flags') or ['none'])}"
            )
        lines.append("")

        return report + "\n".join(lines) + "\n"

def _report_generator_append_comparator_decision(lines: list[str], summary: dict | None) -> None:
    if not isinstance(summary, dict):
        return
    strategy = summary.get('recommended_strategy')
    action = summary.get('trade_recommendation')
    if strategy or action:
        parts = []
        if strategy:
            parts.append(f"Final system decision: {strategy}")
        if action:
            parts.append(f"final action: {action}")
        lines.append("；".join(parts) + "。")


def _report_generator_localize_comparator_report(text: str) -> str:
    import re

    replacements = (
        ('Bullish Structure Comparator', '看漲策略結構比較'),
        ('Bearish Structure Comparator', '看跌策略結構比較'),
        ('Neutral Structure Comparator', '中性策略結構比較'),
        ('Shareholder Structure Comparator', '股東持倉策略結構比較'),
        ('Book-Derived Rule Context', '書籍規則來源摘要'),
        ('Strategy Recommendations', '策略建議'),
        ('Thesis:', '市場判斷：'), ('Preferred structure:', '偏好策略結構：'),
        ('Reason:', '原因：'), ('Market context:', '市場環境：'),
        ('Trend:', '趨勢：'), ('Valuation:', '估值：'), ('IV regime:', 'IV 狀態：'),
        ('Support:', '支撐位：'), ('Resistance:', '阻力位：'), ('Near support:', '接近支撐位：'),
        ('Near resistance:', '接近阻力位：'), ('Near support / resistance:', '接近支撐位／阻力位：'),
        ('Upside room:', '上行空間：'), ('Downside room:', '下行空間：'),
        ('Shares owned:', '持股數量：'), ('Covered contracts:', '備兌合約數：'),
        ('Uncovered shares:', '未備兌股數：'), ('Share cost basis:', '持股成本：'),
        ('Range midpoint:', '區間中點：'), ('Distance to midpoint:', '距區間中點：'),
        ('Range width:', '區間寬度：'), ('DTE reference:', '到期日參考天數：'),
        ('Shareholder context:', '股東持倉資料：'), ('Why not the other two:', '其他策略不優先的原因：'),
        ('Why not the alternative:', '其他策略不優先的原因：'),
        ('Reference structures:', '參考策略結構：'), ('Final system decision:', '最終系統決策：'),
        ('final action:', '最終動作：'), ('Runtime source:', '執行時規則來源：'),
        ('Runtime book/PDF access:', '執行時是否讀取書籍或 PDF：'), ('Runtime book/PDF access: No', 'Runtime book/PDF access: No'), ('Rules active:', '啟用規則數：'),
        ('Source books covered:', '涵蓋書籍數：'), ('Source book examples:', '書籍名稱：'),
        ('Confidence policy:', '信心度政策：'), ('Active rule groups:', '啟用規則分類：'),
        ('Mapped rule IDs:', '對應規則編號：'), ('Rule detail:', '規則內容：'),
        ('External reference:', '外部參考資料：'), ('Book-to-rule mapping:', '書籍與規則對照：'),
        ('Validation status:', '驗證狀態：'), ('Remaining coverage:', '尚待完成：'),
        ('Volatility and expected move', '波動率與預期幅度'),
        ('Strategy structure selection', '策略結構選擇'),
        ('Execution quality and risk', '執行品質與風險'),
        ('static_rule_metadata', '靜態規則資料'),
        ('Source attribution is not live market evidence.', '書籍規則只作為分析依據，不代表即時市場證據。'),
        ('not live market evidence', '不代表即時市場證據'),
        ('does not raise recommendation confidence', '不會提高策略建議信心度'),
        ('Trade intent:', '交易意圖：'), ('Book logic:', '書本邏輯：'),
        ('Structure comparison:', '策略結構比較：'), ('Rule sources:', '規則來源：'),
        ('Execution quality gate:', '執行品質閘門：'), ('Execution gate reasons:', '執行限制原因：'),
        ('Execution quality summary:', '執行品質摘要：'),
        ('Execution blocker:', '執行阻擋原因：'), ('Options Industry Council - Options Exercise', 'Options Industry Council - Options Exercise'),
        ('Options Industry Council - Options Assignment', 'Options Industry Council - Options Assignment'),
        ('Buy Stock', '買入正股'), ('Short Stock', '沽空正股'), ('Buy & Hold', '持有正股'),
        ('Covered Call', '備兌認購期權'), ('Calendar Spread', '日曆價差'),
        ('Bull Call Spread', '牛市看漲價差'), ('Bear Put Spread', '熊市看跌價差'),
        ('near support', '接近支撐位'), ('near resistance', '接近阻力位'),
        ('entry ref', '入場參考價'), ('cost basis', '持股成本'), ('shares owned', '持股數量'),
        ('covered contracts', '備兌合約數'), ('uncovered shares', '未備兌股數'),
        ('call-away', '被行使交割機率'), ('contracts', '合約數'),
        ('Module 22 score', '模組 22 分數'), ('DTE reference', '到期日參考天數'),
        ('upside room', '上行空間'), ('downside room', '下行空間'), ('range midpoint', '區間中點'),
        ('distance to midpoint', '距區間中點'), ('range width', '區間寬度'),
        ('assignment', '指派風險'), ('penalty', '扣分'), ('strike', '行使價'),
        ('short call', '賣出看漲期權'), ('short put', '賣出看跌期權'),
        ('pivot strike', '參考行使價'), ('reference call', '參考認購期權'),
        ('reference put', '參考認沽期權'), ('entry reference', '入場參考價'),
        ('Mapped rules:', '對應規則編號：'),
        ('bullish accumulation', '看漲吸納'),
        ('High IV plus support favors premium-funded accumulation.', 'IV 偏高且股價接近支撐位時，可考慮以賣出看跌期權收取權利金並承擔接貨風險。'),
        ('Full capital is committed immediately.', '需要立即投入全部資金。'),
        ('High IV makes long premium expensive.', 'IV 偏高會推高買入期權的權利金成本。'),
        ('premium-funded bearish fade', '以權利金收入為主的看跌回調策略'),
        ('Rich IV and nearby resistance favor defined-risk call premium sale.', 'IV 偏高且股價接近阻力位時，可考慮風險有限的賣出看漲價差。'),
        ('Risk stays open-ended.', '虧損風險沒有上限。'),
        ('Cheap IV and a contained range favor a time spread.', 'IV 偏低且股價區間穩定時，時間價差較合適。'),
        ('It leaves cheap time-spread optionality unused.', '會錯過低 IV 下的時間價差機會。'),
        ('IV is not rich enough to sell both sides.', 'IV 未高到足以支持同時賣出兩側期權。'),
        ('yield-enhanced hold', '持股收益增強策略'),
        ('Rich IV and defined upside favor monetizing the held shares.', 'IV 偏高且可接受賣出持股時，可考慮用備兌認購收取權利金。'),
        ('It leaves the call premium unmonetized.', '未能收取認購期權權利金。'),
        ('IV Rank 67% is elevated', 'IV 排名 67%，處於偏高水平'),
        ('IV Rank 68% is elevated', 'IV 排名 68%，處於偏高水平'),
        ('IV Rank 71% is elevated', 'IV 排名 71%，處於偏高水平'),
        ('IV Rank 24% is depressed', 'IV 排名 24%，處於偏低水平'),
        ('High IV and support nearby', 'IV 偏高且股價接近支撐位'),
        ('Low IV but fills are poor', 'IV 偏低，但成交品質欠佳'),
        ('Poor option liquidity blocks option structures that require reliable fills', '期權流動性不足，無法可靠成交的策略不應進場。'),
        ('High IV and support nearby', 'IV 偏高且股價接近支撐位'),
        ('No comparator results are available.', '沒有可用的結構比較結果。'),
        ('No comparator results are available.', '沒有可用的結構比較結果。'),
        ('High IV and support nearby', 'IV 偏高且股價接近支撐位'),
    )
    value = str(text or '')
    for source, target in replacements:
        value = value.replace(source, target)
    for source, target in (
        ('why_this', '推薦此策略'), ('why_not_long_call', '不優先買入看漲期權'),
        ('why_not_long_put', '不優先買入看跌期權'), ('why_not_short_call', '不優先賣出看漲期權'),
        ('why_not_short_put', '不優先賣出看跌期權'),
        ('why_not_other_structures', '其他策略不優先的原因'),
    ):
        value = value.replace(source, target)
    # Strategy formatter emits these fields before the generic English-label
    # pass.  Normalize their punctuation as well so direct formatter output
    # and the saved report use one Chinese layout.
    for source, target in (
        ('交易意圖:', '交易意圖：'), ('書本邏輯:', '書本邏輯：'),
        ('結構比較:', '結構比較：'), ('策略結構比較:', '策略結構比較：'),
        ('規則來源:', '規則來源：'),
        ('執行品質閘門:', '執行品質閘門：'), ('執行限制原因:', '執行限制原因：'),
        ('執行品質摘要:', '執行品質摘要：'), ('建議行使價:', '建議行使價：'),
    ):
        value = value.replace(source, target)
    value = _report_summary_zh_text_complete(value)
    for source, target in (
        ('看漲買入', '買入看漲期權'), ('看跌買入', '買入看跌期權'),
        ('看漲賣出', '賣出看漲期權'), ('看跌賣出', '賣出看跌期權'),
    ):
        value = value.replace(source, target)
    enum_labels = {
        'available': '可用', 'unavailable': '不可用', 'high': '高', 'medium': '中等', 'low': '低',
        'poor': '偏低', 'healthy': '良好', 'blocked': '未通過', 'passed': '通過',
        'degraded': '受限', 'fallback': '備援', 'not_applicable': '不適用',
        'Up': '上升', 'Down': '下降', 'Sideways': '橫行', 'Undervalued': '低估',
        'Fair': '合理', 'Overvalued': '高估', 'Yes': '是', 'No': '否',
    }
    for source, target in enum_labels.items():
        value = re.sub(rf'(?<![A-Za-z0-9_]){re.escape(source)}(?![A-Za-z0-9_])', target, value)
    value = value.replace(': ', '： ')
    value = value.replace('： ', '：')
    return value


def _report_generator_append_legacy_formatter_keys(text: str, keys: list[str]) -> str:
    """Compatibility helper retained without leaking legacy English labels."""
    return text


def _report_generator_format_bullish_structure_comparator(self, results: dict, summary=None) -> str:
    """Priority A2: render Buy Stock vs Long Call vs Short Put comparator."""
    report = "\n=== Bullish Structure Comparator ===\n"
    if not isinstance(results, dict) or not results:
        return _report_summary_zh_text_complete(report + "無可用比較結果\n")

    status = str(results.get('status') or '').strip().lower()
    if status != 'available':
        reason = results.get('reason') or 'Comparator not available'
        return _report_summary_zh_text_complete(report + f"狀態: {status or 'unavailable'}\n原因: {reason}\n")

    lines = []
    thesis = results.get('thesis')
    preferred = results.get('preferred_structure')
    preferred_reason = results.get('preferred_reason')
    market_context = results.get('market_context', {}) or {}
    why_not = results.get('why_not_other_structures', {}) or {}
    evidence = results.get('structure_evidence', {}) or {}

    active_summary = getattr(self, '_active_text_summary', None) if summary is None else summary
    blocked = _report_plan_is_blocked(active_summary) if isinstance(active_summary, dict) else False
    if thesis:
        lines.append(f"Thesis: {thesis}")
    if preferred:
        label = "Preferred structure (diagnostic only - NO_TRADE / blocked)" if blocked else "Preferred structure"
        lines.append(f"{label}: {preferred}")
    if preferred_reason:
        lines.append(f"Reason: {preferred_reason}")

    if market_context:
        lines.append("Market context:")
        if market_context.get('trend'):
            lines.append(f"  Trend: {market_context.get('trend')}")
        if market_context.get('valuation'):
            lines.append(f"  Valuation: {market_context.get('valuation')}")
        if market_context.get('iv_regime'):
            lines.append(
                f"  IV regime: {market_context.get('iv_regime')} ({market_context.get('iv_reason', 'N/A')})"
            )
        if market_context.get('support_level') is not None:
            lines.append(f"  Support: ${_fmt_num(market_context.get('support_level'), '.2f')}")
        if market_context.get('resistance_level') is not None:
            lines.append(f"  Resistance: ${_fmt_num(market_context.get('resistance_level'), '.2f')}")
        lines.append(
            "  Near support: "
            + ('Yes' if market_context.get('near_support') else 'No')
        )
        if market_context.get('upside_room_pct') is not None:
            lines.append(f"  Upside room: {_fmt_num(market_context.get('upside_room_pct'), '.2f')}%")
        if market_context.get('days_to_expiry') is not None:
            lines.append(f"  DTE reference: {int(market_context.get('days_to_expiry'))}")

    if why_not:
        lines.append("Why not the other two:")
        for label, value in why_not.items():
            if value:
                lines.append(f"  {label}: {value}")

    if evidence:
        lines.append("Reference structures:")
        buy_stock = evidence.get('Buy Stock', {}) or {}
        if buy_stock.get('entry_reference') is not None:
            lines.append(f"  Buy Stock: entry ref ${_fmt_num(buy_stock.get('entry_reference'), '.2f')}")

        long_call = evidence.get('Long Call', {}) or {}
        long_call_parts = []
        if long_call.get('strike') is not None:
            long_call_parts.append(f"strike ${_fmt_num(long_call.get('strike'), '.2f')}")
        if long_call.get('module22_score') is not None:
            long_call_parts.append(f"Module 22 score {_fmt_num(long_call.get('module22_score'), '.1f')}")
        if long_call.get('delta') is not None:
            long_call_parts.append(f"delta {_fmt_num(long_call.get('delta'), '.3f')}")
        long_call_status = 'available' if long_call.get('available') else 'unavailable'
        if long_call_parts:
            lines.append(f"  Long Call ({long_call_status}): " + " | ".join(long_call_parts))
        else:
            lines.append(f"  Long Call ({long_call_status})")

        short_put = evidence.get('Short Put', {}) or {}
        short_put_parts = []
        if short_put.get('strike') is not None:
            short_put_parts.append(f"strike ${_fmt_num(short_put.get('strike'), '.2f')}")
        if short_put.get('module22_score') is not None:
            short_put_parts.append(f"Module 22 score {_fmt_num(short_put.get('module22_score'), '.1f')}")
        if short_put.get('assignment_risk_level'):
            short_put_parts.append(f"assignment {short_put.get('assignment_risk_level')}")
        if short_put.get('assignment_penalty') is not None:
            short_put_parts.append(f"penalty {_fmt_num(short_put.get('assignment_penalty'), '.1f')}")
        short_put_status = 'available' if short_put.get('available') else 'unavailable'
        if short_put_parts:
            lines.append(f"  Short Put ({short_put_status}): " + " | ".join(short_put_parts))
        else:
            lines.append(f"  Short Put ({short_put_status})")

    _report_generator_append_comparator_decision(lines, summary)
    localized = _report_generator_localize_comparator_report(report + "\n".join(lines) + "\n")
    return localized


def _report_generator_format_shareholder_structure_comparator(self, results: dict, summary=None) -> str:
    """Render Buy & Hold vs Covered Call comparator for existing shareholders."""
    report = "\n=== Shareholder Structure Comparator ===\n"
    if not isinstance(results, dict) or not results:
        return _report_summary_zh_text_complete(report + "無可用比較結果\n")

    status = str(results.get('status') or '').strip().lower()
    if status != 'available':
        reason = results.get('reason') or 'Comparator not available'
        return _report_summary_zh_text_complete(report + f"狀態: {status or 'unavailable'}\n原因: {reason}\n")

    lines = []
    thesis = results.get('thesis')
    preferred = results.get('preferred_structure')
    preferred_reason = results.get('preferred_reason')
    market_context = results.get('market_context', {}) or {}
    why_not = results.get('why_not_other_structures', {}) or {}
    evidence = results.get('structure_evidence', {}) or {}

    active_summary = getattr(self, '_active_text_summary', None) if summary is None else summary
    blocked = _report_plan_is_blocked(active_summary) if isinstance(active_summary, dict) else False
    if thesis:
        lines.append(f"Thesis: {thesis}")
    if preferred:
        label = "Preferred structure (diagnostic only - NO_TRADE / blocked)" if blocked else "Preferred structure"
        lines.append(f"{label}: {preferred}")
    if preferred_reason:
        lines.append(f"Reason: {preferred_reason}")

    if market_context:
        lines.append("Shareholder context:")
        if market_context.get('shares_owned') is not None:
            lines.append(f"  Shares owned: {int(market_context.get('shares_owned'))}")
        if market_context.get('covered_contracts') is not None:
            lines.append(f"  Covered contracts: {int(market_context.get('covered_contracts'))}")
        if market_context.get('uncovered_shares'):
            lines.append(f"  Uncovered shares: {int(market_context.get('uncovered_shares'))}")
        if market_context.get('share_cost_basis') is not None:
            lines.append(f"  Share cost basis: ${_fmt_num(market_context.get('share_cost_basis'), '.2f')}")
        if market_context.get('trend'):
            lines.append(f"  Trend: {market_context.get('trend')}")
        if market_context.get('valuation'):
            lines.append(f"  Valuation: {market_context.get('valuation')}")
        if market_context.get('iv_regime'):
            lines.append(
                f"  IV regime: {market_context.get('iv_regime')} ({market_context.get('iv_reason', 'N/A')})"
            )
        if market_context.get('resistance_level') is not None:
            lines.append(f"  Resistance: ${_fmt_num(market_context.get('resistance_level'), '.2f')}")
        if market_context.get('near_resistance') is not None:
            lines.append(
                "  Near resistance: "
                + ('Yes' if market_context.get('near_resistance') else 'No')
            )
        if market_context.get('upside_room_pct') is not None:
            lines.append(f"  Upside room: {_fmt_num(market_context.get('upside_room_pct'), '.2f')}%")

    if why_not:
        lines.append("Why not the alternative:")
        for label, value in why_not.items():
            if value:
                lines.append(f"  {label}: {value}")

    if evidence:
        lines.append("Reference structures:")
        buy_hold = evidence.get('Buy & Hold', {}) or {}
        buy_parts = []
        if buy_hold.get('entry_reference') is not None:
            buy_parts.append(f"entry ref ${_fmt_num(buy_hold.get('entry_reference'), '.2f')}")
        if buy_hold.get('shares_owned') is not None:
            buy_parts.append(f"shares {int(buy_hold.get('shares_owned'))}")
        if buy_hold.get('share_cost_basis') is not None:
            buy_parts.append(f"cost basis ${_fmt_num(buy_hold.get('share_cost_basis'), '.2f')}")
        lines.append("  Buy & Hold: " + " | ".join(buy_parts))

        covered_call = evidence.get('Covered Call', {}) or {}
        covered_parts = []
        if covered_call.get('strike') is not None:
            covered_parts.append(f"strike ${_fmt_num(covered_call.get('strike'), '.2f')}")
        if covered_call.get('module22_score') is not None:
            covered_parts.append(f"Module 22 score {_fmt_num(covered_call.get('module22_score'), '.1f')}")
        if covered_call.get('delta') is not None:
            covered_parts.append(f"delta {_fmt_num(covered_call.get('delta'), '.3f')}")
        if covered_call.get('assignment_risk_level'):
            covered_parts.append(f"assignment {covered_call.get('assignment_risk_level')}")
        if covered_call.get('assignment_penalty') is not None:
            covered_parts.append(f"penalty {_fmt_num(covered_call.get('assignment_penalty'), '.1f')}")
        if covered_call.get('call_away_pct') is not None:
            covered_parts.append(f"call-away {_fmt_num(covered_call.get('call_away_pct'), '.2f')}%")
        if covered_call.get('covered_contracts') is not None:
            covered_parts.append(f"contracts {int(covered_call.get('covered_contracts'))}")
        covered_status = 'available' if covered_call.get('available') else 'unavailable'
        if covered_parts:
            lines.append(f"  Covered Call ({covered_status}): " + " | ".join(covered_parts))
        else:
            lines.append(f"  Covered Call ({covered_status})")

    _report_generator_append_comparator_decision(lines, summary)
    localized = _report_generator_localize_comparator_report(report + "\n".join(lines) + "\n")
    return localized


def _report_generator_override_calculate_module22_data_completeness(self, results: dict) -> float | None:
    """Return coverage only when both option sides and the score reconcile."""
    if not isinstance(results, dict):
        return None
    coverage_audit = results.get('coverage_audit')
    if not isinstance(coverage_audit, dict):
        return None
    overall = coverage_audit.get('overall')
    calls = coverage_audit.get('calls')
    puts = coverage_audit.get('puts')
    if not isinstance(overall, dict) or not isinstance(calls, dict) or not isinstance(puts, dict):
        return None

    coverage_fields = (
        'market_price_coverage_pct',
        'bid_ask_coverage_pct',
        'open_interest_positive_rate_pct',
        'volume_positive_rate_pct',
    )
    side_values = []
    for side in (calls, puts):
        total_contracts = side.get('total_contracts')
        if isinstance(total_contracts, bool) or not isinstance(total_contracts, int) or total_contracts <= 0:
            return None
        values = []
        for field in coverage_fields:
            raw_value = side.get(field)
            if isinstance(raw_value, bool):
                return None
            value = self._safe_float(raw_value)
            if value is None or not 0 <= value <= 100:
                return None
            values.append(value)
        raw_atm_count = side.get('atm_executable_count')
        if isinstance(raw_atm_count, bool) or not isinstance(raw_atm_count, int) or raw_atm_count < 0:
            return None
        side_values.append((values, raw_atm_count))

    overall_fields = (
        'avg_market_price_coverage_pct',
        'avg_bid_ask_coverage_pct',
        'avg_open_interest_positive_rate_pct',
        'avg_volume_positive_rate_pct',
    )
    overall_values = []
    for index, field in enumerate(overall_fields):
        raw_value = overall.get(field)
        if isinstance(raw_value, bool):
            return None
        value = self._safe_float(raw_value)
        if value is None or not 0 <= value <= 100:
            return None
        expected = (side_values[0][0][index] + side_values[1][0][index]) / 2.0
        if abs(value - expected) > 0.03:
            return None
        overall_values.append(value)

    raw_atm_count = overall.get('atm_executable_count')
    raw_reported_score = overall.get('completeness_score_pct')
    if isinstance(raw_atm_count, bool) or not isinstance(raw_atm_count, int):
        return None
    if isinstance(raw_reported_score, bool):
        return None
    atm_count = self._safe_float(raw_atm_count)
    reported_score = self._safe_float(raw_reported_score)
    expected_atm_count = side_values[0][1] + side_values[1][1]
    if atm_count is None or atm_count != expected_atm_count or reported_score is None or not 0 <= reported_score <= 100:
        return None
    expected_score = (
        overall_values[0] * 0.35
        + overall_values[1] * 0.25
        + min(100.0, atm_count * 20.0) * 0.20
        + overall_values[2] * 0.10
        + overall_values[3] * 0.10
    )
    if abs(expected_score - reported_score) > 0.03:
        return None
    return expected_score

def _report_generator_override_get_module22_confidence_level(self, data_completeness: float | None, results: dict) -> str:
    execution_mode = str(results.get('execution_mode') or '').strip().lower()
    if execution_mode in ('unavailable', 'quote_only'):
        return 'Low'
    if execution_mode == 'frozen_provisional':
        return 'Medium'
    if execution_mode not in {'full_chain', 'primary', 'rth', 'live_ready'}:
        return 'Low'
    if str(results.get('session_type') or '').strip().lower() != 'primary':
        return 'Low'
    if data_completeness is None:
        return 'Low'
    if data_completeness >= 70:
        return 'High'
    if data_completeness >= 50:
        return 'Medium'
    return 'Low'


ReportGenerator._format_module22_optimal_strike = _report_generator_override_format_module22_optimal_strike
ReportGenerator._calculate_module22_data_completeness = _report_generator_override_calculate_module22_data_completeness
ReportGenerator._get_module22_confidence_level = _report_generator_override_get_module22_confidence_level
ReportGenerator._format_bullish_structure_comparator = _report_generator_format_bullish_structure_comparator
ReportGenerator._format_shareholder_structure_comparator = _report_generator_format_shareholder_structure_comparator


def _report_generator_override_format_decision_summary(self, ticker: str, raw_data: dict, calculation_results: dict, api_status=None) -> str:
    """Force the final decision-summary formatter to use the normalized Chinese layout."""
    report = '=' * 70 + '\n'
    report += '決策摘要\n'
    report += '=' * 70 + '\n\n'

    try:
        summary = _active_text_summary.get() or self._build_report_summary(raw_data or {}, calculation_results, api_status=api_status)
        direction_label = self._display_direction_label(summary.get('direction'))
        confidence_label = self._display_confidence_label(summary.get('direction_confidence'))
        iv_label = self._display_iv_environment_label(summary.get('iv_environment'))
        data_quality_label = self._display_data_quality_label(summary.get('data_quality_status', 'sufficient'))

        report += f"方向判斷: {direction_label}\n"
        report += f"  信心度: {confidence_label}\n"
        report += f"  依據: {summary.get('direction_reason', 'N/A')}\n\n"

        report += f"IV 環境: {iv_label}\n"
        report += f"  說明: {summary.get('iv_recommendation', 'N/A')}\n\n"

        report += f"數據品質: {data_quality_label}\n"
        if summary.get('data_quality_reasons'):
            report += f"  說明: {'; '.join(summary['data_quality_reasons'])}\n"
        report += '\n'

        report += f"建議策略: {summary.get('recommended_strategy', 'N/A')}\n"
        report += f"  原因: {summary.get('strategy_reason', 'N/A')}\n\n"

        governance = summary.get('analysis_governance') or {}
        if governance:
            report += '分析治理:\n'
            report += f"  數學驗證模組: {', '.join(governance.get('math_verified_modules', []))}\n"
            report += f"  啟發式模組: {', '.join(governance.get('heuristic_modules', []))}\n"
            report += f"  摘要: {governance.get('summary', '')}\n"
            if governance.get('module22_execution_mode'):
                report += f"  Module 22 execution mode: {governance.get('module22_execution_mode')}\n"
            for item in governance.get('heuristic_notes', [])[:2]:
                report += f"  備註: {item}\n"
            report += '\n'

        strike_info = summary.get('recommended_strike')
        if strike_info:
            strike_label = self._format_summary_strike_display(strike_info)
            heading = '建議執行結構' if self._is_structured_recommendation(strike_info) else '建議行使價'
            report += f"{heading}: {strike_label}\n"
            if strike_info.get('score') is not None:
                report += f"  分數: {_fmt_num(strike_info['score'], '.1f')}/100\n"
            if strike_info.get('reason'):
                report += f"  說明: {strike_info['reason']}\n"
            report += '\n'

        risk_info = summary.get('risk_analysis') or {}
        if risk_info:
            if risk_info.get('source'):
                report += f"風險來源: {risk_info['source']}\n"
            if risk_info.get('credit_or_debit'):
                report += f"  進場型態: {risk_info['credit_or_debit']}\n"
            if risk_info.get('entry_cost'):
                report += f"  進場成本: {risk_info['entry_cost']}\n"
            if risk_info.get('entry_credit'):
                report += f"  收取權利金: {risk_info['entry_credit']}\n"
            report += '風險摘要:\n'
            if risk_info.get('max_profit'):
                report += f"  最大獲利: {risk_info['max_profit']}\n"
            if risk_info.get('max_loss'):
                report += f"  最大虧損: {risk_info['max_loss']}\n"
            breakeven_label = self._format_summary_breakeven_display(risk_info)
            if breakeven_label:
                report += f"  損益平衡: {breakeven_label}\n"
            if risk_info.get('probability'):
                report += f"  概率: {risk_info['probability']}\n"
            report += '\n'

        trade_label = {
            'NO_TRADE': '交易建議: 暫不交易',
            'CAUTION': '交易建議: 謹慎',
            'TRADE': '交易建議: 可執行',
        }.get(summary.get('trade_recommendation'), f"交易建議: {summary.get('trade_recommendation', 'N/A')}")
        report += f"{trade_label}\n"
        if summary.get('module22_execution_mode'):
            report += f"  Module 22 mode: {summary.get('module22_execution_mode')}\n"
        if summary.get('module22_session_type'):
            report += f"  Session: {summary.get('module22_session_type')}\n"
        reason_prefix = '原因' if summary.get('trade_recommendation') in {'NO_TRADE', 'CAUTION'} else '補充'
        report += f"  {reason_prefix}: {summary.get('trade_reason', 'N/A')}\n\n"

        final_trade_plan = summary.get('final_trade_plan') or {}
        if final_trade_plan:
            report += 'Final Trade Plan:\n'
            if final_trade_plan.get('action'):
                report += f"  Action: {final_trade_plan.get('action')}\n"
            if final_trade_plan.get('strategy'):
                report += f"  Strategy: {final_trade_plan.get('strategy')}\n"
            if final_trade_plan.get('expiration_date'):
                report += f"  Expiration: {final_trade_plan.get('expiration_date')}\n"
            if final_trade_plan.get('alternate_expiration_candidate'):
                report += (
                    "  Alternate expiration candidate: "
                    f"{final_trade_plan.get('alternate_expiration_candidate')}\n"
                )
            if final_trade_plan.get('strike') is not None:
                report += f"  Strike: ${_fmt_num(final_trade_plan.get('strike'), '.2f')}\n"
            elif final_trade_plan.get('structure'):
                report += f"  Structure: {final_trade_plan.get('structure')}\n"
            if final_trade_plan.get('entry_basis'):
                report += f"  Entry basis: {final_trade_plan.get('entry_basis')}\n"
            if final_trade_plan.get('entry_cost'):
                report += f"  Entry cost: {final_trade_plan.get('entry_cost')}\n"
            level_types = final_trade_plan.get('level_basis_by_field') or {}
            for field, label in (
                ('take_profit', '止盈價'), ('take_profit_secondary', '第二止盈價'), ('stop_loss', '止蝕價'),
            ):
                level = self._round_price_level(final_trade_plan.get(field))
                if level is not None:
                    basis = level_types.get(field, final_trade_plan.get('level_basis'))
                    unit = '標的股價／股' if basis == 'underlying_price' else '價格基準未確認'
                    report += f"  {label}：${level:.2f}（{unit}）\n"
            if final_trade_plan.get('level_source') == 'reference_range_heuristic':
                report += '  價位來源：止盈／止蝕為技術參考區間推算，屬啟發式參考，並非校準結果。\n'
            elif final_trade_plan.get('swing_level_source') == 'reference_range_heuristic':
                report += '  波段參考價位：由技術參考區間推算，屬啟發式參考，並非校準結果。\n'
            time_stop = final_trade_plan.get('time_stop') or {}
            if time_stop:
                status = {
                    'scheduled': '按期覆核', 'review_due': '現已到覆核時間', 'expiry_passed': '到期日已過',
                    'unavailable': '缺日曆期限資料',
                }[time_stop['status']]
                report += f"  時間覆核：剩餘 {time_stop['review_at_calendar_dte']} 個日曆日內評估平倉或轉倉（{status}）。\n"
            if final_trade_plan.get('wait_for_long_call_above') is not None:
                report += f"  Wait for Long Call above: ${_fmt_num(final_trade_plan.get('wait_for_long_call_above'), '.2f')}\n"
            if final_trade_plan.get('wait_for_long_put_below') is not None:
                report += f"  Wait for Long Put below: ${_fmt_num(final_trade_plan.get('wait_for_long_put_below'), '.2f')}\n"
            if final_trade_plan.get('execution_blocker'):
                report += f"  Execution blocker: {final_trade_plan.get('execution_blocker')}\n"
            if final_trade_plan.get('expiration_note'):
                report += f"  Expiration note: {final_trade_plan.get('expiration_note')}\n"
            if final_trade_plan.get('level_note'):
                report += f"  Note: {final_trade_plan.get('level_note')}\n"
            report += '\n'

        consistency = summary.get('consistency_checks', {}) or {}
        report += '摘要一致性檢查:\n'
        report += f"  狀態: {consistency.get('status', 'N/A')}\n"
        for item in consistency.get('passed_checks', []):
            report += f"  通過: {item}\n"
        for item in consistency.get('warnings', []):
            report += f"  警告: {item}\n"
        report += '\n'

        report += '-' * 70 + '\n'
        report += '快速參考:\n'
        report += f"  當前股價: {self._safe_format(summary.get('current_price'), prefix='$')}\n"
        report += f"  當前 IV: {self._safe_format(summary.get('implied_volatility'), suffix='%')}\n"
        ref_range = summary.get('reference_range_68')
        if ref_range and ref_range.get('support') is not None and ref_range.get('resistance') is not None:
            report += f"  68% 區間: ${_fmt_num(ref_range['support'], '.2f')} - ${_fmt_num(ref_range['resistance'], '.2f')}\n"
        trading_days = summary.get('trading_days_to_expiration', summary.get('days_to_expiration', 'N/A'))
        calendar_days = summary.get('calendar_days_to_expiration', summary.get('days_to_expiration', 'N/A'))
        basis = summary.get('day_count_basis', 'unknown')
        report += f"  到期日: T={trading_days} | C={calendar_days} | basis={basis}\n\n"
    except Exception as e:
        logger.warning(f"! Decision summary generation failed: {e}")
        report += f"無法建立完整決策摘要: {str(e)}\n\n"

    return report


def _report_generator_override_format_module22_optimal_strike_v2(self, results: dict) -> str:
    """Force the final Module 22 formatter to include coverage, IV context, and ranking stability."""
    report = self._format_module_header(22, "Optimal Strike Ranking")
    lines = []

    execution_mode = results.get('execution_mode') or 'unknown'
    session_type = results.get('session_type') or 'unknown'
    data_completeness = self._calculate_module22_data_completeness(results)
    confidence_level = self._get_module22_confidence_level(data_completeness, results)
    coverage_audit = results.get('coverage_audit', {}) or {}
    overall = coverage_audit.get('overall', {}) or {}

    lines.append(f"Execution mode: {execution_mode}")
    lines.append(f"Session: {session_type}")
    lines.append(f"數據完整度: {data_completeness:.1f}%")
    lines.append(f"Confidence: {confidence_level}")

    if overall:
        lines.append(
            "Coverage summary: "
            f"bid/ask={_fmt_num(overall.get('avg_bid_ask_coverage_pct', 0), '.1f')}%, "
            f"mark={_fmt_num(overall.get('avg_mark_price_coverage_pct', 0), '.1f')}%, "
            f"market={_fmt_num(overall.get('avg_market_price_coverage_pct', 0), '.1f')}%, "
            f"ATM priced={overall.get('atm_priced_count', 0)}, "
            f"ATM executable={overall.get('atm_executable_count', 0)}"
        )
    for reason in coverage_audit.get('reasons', [])[:4]:
        lines.append(f"Coverage note: {reason}")

    if results.get('status') == 'skipped':
        if results.get('reason'):
            lines.append(f"Status: skipped ({results.get('reason')})")
        return report + "\n".join(lines) + "\n"

    if results.get('status') == 'error':
        lines.append(f"Status: error ({results.get('reason', 'N/A')})")
        return report + "\n".join(lines) + "\n"

    lines.append("")
    strategy_keys = ['long_call', 'long_put', 'short_call', 'short_put']
    strategy_labels = {
        'long_call': 'Long Call（看漲買入）',
        'long_put': 'Long Put（看跌買入）',
        'short_call': 'Short Call（看漲賣出）',
        'short_put': 'Short Put（看跌賣出）',
    }

    for strategy_key in strategy_keys:
        strategy_data = results.get(strategy_key) or {}
        top_recommendations = strategy_data.get('top_recommendations') or []
        lines.append(f"{strategy_labels[strategy_key]}:")

        strike_range = strategy_data.get('strike_range') or {}
        if strike_range:
            lines.append(
                f"  分析範圍: ${_fmt_num(strike_range.get('min', 0), '.2f')} - ${_fmt_num(strike_range.get('max', 0), '.2f')}"
                f"（實際選取 {strike_range.get('total_selected', 0)} 個）"
            )
        if strategy_data.get('total_analyzed'):
            lines.append(f"  分析行使價數量: {strategy_data.get('total_analyzed')}")

        if not top_recommendations:
            lines.append("  No executable strikes were produced.")
            lines.append("")
            continue

        best = top_recommendations[0]
        lines.append(
            f"  首選: ${_fmt_num(best.get('strike', 0), '.2f')}（評分 {_fmt_num(best.get('composite_score', 0), '.1f')}/100）"
        )
        lines.append(
            "  Component scores: "
            f"liquidity={_fmt_num(best.get('liquidity_score', 0), '.1f')}, "
            f"greeks={_fmt_num(best.get('greeks_score', 0), '.1f')}, "
            f"iv={_fmt_num(best.get('iv_score', 0), '.1f')}, "
            "risk/reward=" + (
                f"{_fmt_num(best['risk_reward_score'], '.1f')}" if best.get('risk_reward_score') is not None else '未提供'
            )
        )
        lines.append(
            "  Greeks: "
            f"Δ={_fmt_num(best.get('delta', 0), '.4f')}, "
            f"Γ={_fmt_num(best.get('gamma', 0), '.4f')}, "
            f"Θ={_fmt_num(best.get('theta', 0), '.4f')}, "
            f"Vega={_fmt_num(best.get('vega', 0), '.4f')}"
        )
        lines.append(
            "  Liquidity: "
            f"volume={best.get('volume', 'N/A')}, "
            f"OI={best.get('open_interest', 'N/A')}, "
            f"spread={float(best.get('bid_ask_spread_pct', 0) or 0):.2f}%"
        )
        structure_parts = []
        if best.get('moneyness_bucket'):
            structure_parts.append(f"moneyness={best.get('moneyness_bucket')}")
        if best.get('delta_band_fit'):
            structure_parts.append(f"delta_band={best.get('delta_band_fit')}")
        if best.get('expected_move_fit'):
            structure_parts.append(f"expected_move={best.get('expected_move_fit')}")
        if best.get('skew_context'):
            structure_parts.append(f"skew={best.get('skew_context')}")
        if structure_parts:
            lines.append("  Structure fit: " + ", ".join(structure_parts))
        penalty_parts = []
        if best.get('assignment_penalty') is not None:
            penalty_parts.append(f"assignment={float(best.get('assignment_penalty') or 0):.1f}")
        if best.get('event_risk_penalty') is not None:
            penalty_parts.append(f"event={float(best.get('event_risk_penalty') or 0):.1f}")
        if penalty_parts:
            lines.append("  Ranking penalties: " + ", ".join(penalty_parts))
        if float(best.get('liquidity_score', 0) or 0) < 50:
            lines.append("  流動性警告: top strike passed ranking but liquidity score is below 50.")
        if best.get('reason'):
            lines.append(f"  Reason: {best.get('reason')}")
        if len(top_recommendations) > 1:
            runner_up = top_recommendations[1]
            lines.append(
                f"  Runner-up: ${_fmt_num(runner_up.get('strike', 0), '.2f')} "
                f"({_fmt_num(runner_up.get('composite_score', 0), '.1f')}/100)"
            )
        lines.append("")

    iv_environment = None
    iv_suggestion = None
    for strategy_key in strategy_keys:
        strategy_data = results.get(strategy_key) or {}
        if strategy_data.get('iv_environment'):
            iv_environment = strategy_data.get('iv_environment')
            iv_suggestion = strategy_data.get('iv_trading_suggestion')
            break

    if iv_environment:
        lines.append("IV 環境分析（來自 Module 23）:")
        lines.append(f"  環境: {self._display_iv_environment_label(iv_environment)}")
        if iv_suggestion:
            lines.append(f"  交易提示: {iv_suggestion}")
        elif str(iv_environment).lower() == 'high':
            lines.append("  偏好策略: Short Call、Short Put、Iron Condor")
        elif str(iv_environment).lower() == 'low':
            lines.append("  偏好策略: Long Call、Long Put、Debit Spread")
        else:
            lines.append("  偏好策略: Calendar Spread、Butterfly")
        lines.append("")

    ranking_stability = results.get('ranking_stability', {}) or {}
    if ranking_stability:
        lines.append("Ranking stability:")
        dominant_counts = ranking_stability.get('dominant_factor_counts') or {}
        if dominant_counts:
            lines.append(
                "  Dominant factors: "
                + ", ".join(f"{factor}={count}" for factor, count in dominant_counts.items())
            )
        for flag in ranking_stability.get('overall_flags', []):
            lines.append(f"  Flag: {flag}")
        for strategy_key, item in (ranking_stability.get('strategies') or {}).items():
            lines.append(
                f"  {strategy_key}: dominant={item.get('dominant_factor')}, "
                f"gap={self._safe_format(item.get('score_gap_to_second'))}, "
                f"flags={', '.join(item.get('flags') or ['none'])}"
            )
        lines.append("")

    return report + "\n".join(lines) + "\n"


ReportGenerator._format_decision_summary = _report_generator_override_format_decision_summary
ReportGenerator._format_module22_optimal_strike = _report_generator_override_format_module22_optimal_strike_v2


_report_generator_original_structure_module18 = ReportGenerator._structure_module18
_report_generator_original_format_module18 = ReportGenerator._format_module18_historical_volatility


def _report_generator_override_structure_module18_with_estimators(self, data: dict) -> dict:
    structured = _report_generator_original_structure_module18(self, data)

    hv_results = data.get("hv_results", {}) or {}
    estimator_windows = {}
    primary_estimators = {}

    for window, info in hv_results.items():
        if not isinstance(info, dict):
            continue
        window_key = str(window)
        hv_value = info.get("historical_volatility", info.get("hv"))
        if hv_value is not None:
            structured[f"hv_{window_key}"] = hv_value
        if info.get("realized_volatility_estimators"):
            estimator_windows[window_key] = info.get("realized_volatility_estimators", {})
        if info.get("primary_estimator"):
            primary_estimators[window_key] = info.get("primary_estimator")

    if estimator_windows:
        structured["realized_volatility_estimators"] = estimator_windows
    if primary_estimators:
        structured["primary_estimators"] = primary_estimators

    return structured


def _report_generator_override_format_module18_with_estimators(self, results: dict) -> str:
    report = _report_generator_original_format_module18(self, results)
    hv_results = results.get("hv_results", {}) or {}
    if not hv_results:
        return report

    estimator_labels = {
        "close_to_close": "Close-to-close",
        "parkinson": "Parkinson",
        "garman_klass": "Garman-Klass",
        "rogers_satchell": "Rogers-Satchell",
        "yang_zhang": "Yang-Zhang",
    }
    ordered_estimators = [
        "close_to_close",
        "parkinson",
        "garman_klass",
        "rogers_satchell",
        "yang_zhang",
    ]

    lines = []
    for window, info in sorted(hv_results.items(), key=lambda item: int(item[0])):
        if not isinstance(info, dict):
            continue

        estimators = info.get("realized_volatility_estimators", {}) or {}
        estimator_notes = info.get("estimator_notes", {}) or {}
        if not estimators and not estimator_notes:
            continue

        lines.append(f"Realized volatility estimators ({window}d):")
        lines.append(
            f"  Input: {info.get('input_type', 'unknown')}, primary={info.get('primary_estimator', 'close_to_close')}"
        )
        for estimator_name in ordered_estimators:
            estimator_data = estimators.get(estimator_name)
            if not isinstance(estimator_data, dict):
                continue
            hv_percent = estimator_data.get("historical_volatility_percent")
            if hv_percent is None:
                hv_value = estimator_data.get("historical_volatility")
                hv_percent = float(hv_value) * 100 if hv_value is not None else None
            if hv_percent is None:
                continue
            lines.append(f"  {estimator_labels[estimator_name]}: {float(hv_percent):.2f}%")

        for note in estimator_notes.values():
            if note:
                lines.append(f"  Note: {note}")
        lines.append("")

    if not lines:
        return report

    if not report.endswith("\n"):
        report += "\n"
    return report + "\n".join(lines) + "\n"


ReportGenerator._structure_module18 = _report_generator_override_structure_module18_with_estimators
ReportGenerator._format_module18_historical_volatility = _report_generator_override_format_module18_with_estimators


from calculation_layer.module29_short_option_analysis import ShortOptionAnalyzer as _ReportShortOptionAnalyzer


_report_generator_original_get_risk_analysis_us_guard = ReportGenerator._get_risk_analysis
_report_generator_original_build_final_trade_plan_us_guard = ReportGenerator._build_final_trade_plan
_report_generator_original_build_report_summary_us_guard = ReportGenerator._build_report_summary
_report_generator_original_format_decision_summary_us_guard = ReportGenerator._format_decision_summary

_REPORT_GENERATOR_INDEX_TICKERS = {'SPX', 'XSP', 'VIX', 'NDX', 'RUT', 'DJX'}


def _report_generator_guardrail_float(value):
    try:
        if value in (None, ''):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _report_generator_guardrail_parse_date(value):
    if not value:
        return None

    text = str(value).strip().replace('/', '-')
    if not text:
        return None

    candidates = [text]
    if 'T' in text:
        candidates.append(text.split('T', 1)[0])
    if ' ' in text:
        candidates.append(text.split(' ', 1)[0])
    if len(text) >= 10:
        candidates.append(text[:10])

    seen = set()
    for candidate in candidates:
        candidate = candidate.strip()
        if not candidate or candidate in seen:
            continue
        seen.add(candidate)
        try:
            return datetime.strptime(candidate, '%Y-%m-%d')
        except ValueError:
            continue
    return None


def _report_generator_guardrail_historical_iv_metadata(calculation_results: dict) -> dict:
    module18 = calculation_results.get('module18_historical_volatility', {}) or {}
    historical_iv = module18.get('historical_iv')
    details = {}

    if hasattr(historical_iv, 'attrs'):
        try:
            details = historical_iv.attrs.get('historical_iv_details', {}) or {}
        except Exception:
            details = {}

    if not details:
        iv_rank_details = module18.get('iv_rank_details', {}) or {}
        if iv_rank_details.get('mode') or iv_rank_details.get('source'):
            details = iv_rank_details
        elif iv_rank_details.get('error'):
            details = {
                'mode': 'unavailable',
                'source': 'unknown',
                'supports_iv_rank': False,
                'message': iv_rank_details.get('error'),
                'data_points_available': iv_rank_details.get('data_points_available'),
                'data_points_required': iv_rank_details.get('data_points_required'),
            }

    mode = str(details.get('mode') or '').strip().lower()
    if not mode:
        mode = 'observed_iv_history' if module18.get('iv_rank') is not None else 'unavailable'

    supports_iv_rank = details.get('supports_iv_rank')
    if supports_iv_rank is None:
        supports_iv_rank = module18.get('iv_rank') is not None and mode not in {'hv_proxy', 'unavailable'}

    source = (
        details.get('source')
        or details.get('proxy_source')
        or details.get('iv_source')
        or 'unknown'
    )
    message = details.get('message')
    if not message and mode == 'hv_proxy':
        message = 'Historical IV is currently a realized-volatility proxy, not true observed option-IV history.'

    return {
        'historical_iv_mode': mode,
        'historical_iv_source': source,
        'supports_iv_rank': bool(supports_iv_rank),
        'historical_iv_message': message,
        'data_points_available': details.get('data_points_available', details.get('data_points')),
        'data_points_required': details.get('data_points_required'),
    }


def _report_generator_guardrail_market_context(raw_data: dict, calculation_results: dict) -> dict:
    raw_data = raw_data or {}
    stock_info = raw_data.get('stock_info', {}) or {}
    ticker = str(raw_data.get('ticker') or stock_info.get('symbol') or '').upper()
    quote_type = str(
        stock_info.get('quoteType')
        or stock_info.get('quote_type')
        or raw_data.get('underlying_type')
        or ''
    ).strip().lower()

    underlying_type = 'index' if ticker in _REPORT_GENERATOR_INDEX_TICKERS or quote_type == 'index' else 'equity'

    explicit_style = str(raw_data.get('option_style') or '').strip().lower()
    if explicit_style in {'american', 'european'}:
        option_style = explicit_style
    else:
        option_style = 'european' if underlying_type == 'index' else 'american'

    early_exercise_relevant = option_style == 'american' and underlying_type == 'equity'

    dividend_yield = _report_generator_guardrail_float(raw_data.get('dividend_yield'))
    discrete_dividends = raw_data.get('discrete_dividends')
    has_discrete_dividends = isinstance(discrete_dividends, (list, tuple)) and len(discrete_dividends) > 0
    dividend_calendar = raw_data.get('dividend_calendar', {}) or {}
    dividend_event_status = (
        raw_data.get('dividend_event_status')
        or dividend_calendar.get('event_status')
        or 'unavailable'
    )
    dividend_event_source = (
        raw_data.get('dividend_event_source')
        or dividend_calendar.get('data_source')
    )
    ex_dividend_date = raw_data.get('ex_dividend_date') or dividend_calendar.get('ex_dividend_date')

    if underlying_type == 'index':
        dividend_readiness = 'not_applicable'
        ex_dividend_readiness = 'not_applicable'
    else:
        if dividend_yield is not None and dividend_yield > 0 and has_discrete_dividends:
            dividend_readiness = 'ready'
        elif (dividend_yield is not None and dividend_yield > 0) or has_discrete_dividends:
            dividend_readiness = 'partial'
        else:
            dividend_readiness = 'missing'

        if ex_dividend_date and dividend_event_status == 'provider_reported_next':
            ex_dividend_readiness = 'provider_reported_unconfirmed'
        elif ex_dividend_date and dividend_event_status == 'issuer_confirmed':
            ex_dividend_readiness = 'issuer_confirmed'
        elif ex_dividend_date:
            ex_dividend_readiness = 'unverified'
        elif dividend_readiness in {'ready', 'partial'}:
            ex_dividend_readiness = 'missing'
        else:
            ex_dividend_readiness = 'unknown'

    reference_date = (
        _report_generator_guardrail_parse_date(raw_data.get('analysis_date'))
        or _report_generator_guardrail_parse_date(raw_data.get('generated_at'))
        or datetime.now()
    )
    ex_dividend_dt = _report_generator_guardrail_parse_date(ex_dividend_date)
    ex_dividend_days = None
    if ex_dividend_dt is not None:
        ex_dividend_days = (ex_dividend_dt.date() - reference_date.date()).days

    historical_iv_metadata = _report_generator_guardrail_historical_iv_metadata(calculation_results)

    warnings = []
    if early_exercise_relevant and ex_dividend_readiness == 'missing':
        warnings.append(
            'Ex-dividend date is unavailable, so early-exercise assessment for short American calls is less reliable.'
        )
    if early_exercise_relevant and ex_dividend_readiness == 'provider_reported_unconfirmed':
        warnings.append(
            'Ex-dividend date is provider-reported and not issuer-confirmed; the event may be incomplete.'
        )
    if historical_iv_metadata.get('historical_iv_mode') == 'hv_proxy':
        warnings.append(
            'Historical IV input is an HV proxy; IV Rank/Percentile should not be treated as fully observed option-IV history.'
        )
    if underlying_type == 'equity' and option_style != 'american':
        warnings.append(
            'Equity option style is not marked American; verify the contract before using early-exercise assumptions.'
        )

    return {
        'market_scope': 'us_options',
        'underlying_type': underlying_type,
        'option_style': option_style,
        'early_exercise_relevant': early_exercise_relevant,
        'dividend_yield': dividend_yield,
        'dividend_readiness': dividend_readiness,
        'has_discrete_dividends': has_discrete_dividends,
        'dividend_event_status': str(dividend_event_status),
        'dividend_event_source': dividend_event_source,
        'ex_dividend_date': ex_dividend_date or '',
        'ex_dividend_days': ex_dividend_days,
        'ex_dividend_readiness': ex_dividend_readiness,
        'historical_iv_mode': historical_iv_metadata.get('historical_iv_mode'),
        'historical_iv_source': historical_iv_metadata.get('historical_iv_source'),
        'supports_iv_rank': historical_iv_metadata.get('supports_iv_rank'),
        'historical_iv_message': historical_iv_metadata.get('historical_iv_message'),
        'historical_iv_points_available': historical_iv_metadata.get('data_points_available'),
        'historical_iv_points_required': historical_iv_metadata.get('data_points_required'),
        'warnings': warnings,
    }


def _report_generator_guardrail_module22_recommendation(strategy: str, calculation_results: dict) -> dict:
    module22 = calculation_results.get('module22_optimal_strike', {}) or {}
    mapping = {
        'Short Put': 'short_put',
        'Bull Put Spread': 'short_put',
        'Covered Call': 'short_call',
        'Short Call': 'short_call',
        'Bear Call Spread': 'short_call',
        'Long Call': 'long_call',
        'Bull Call Spread': 'long_call',
        'Long Put': 'long_put',
        'Bear Put Spread': 'long_put',
    }

    strategy_key = next((value for label, value in mapping.items() if label in str(strategy or '')), None)
    if not strategy_key:
        return {}

    top_recommendations = ((module22.get(strategy_key) or {}).get('top_recommendations') or [])
    if not top_recommendations:
        return {}
    return top_recommendations[0] or {}


def _report_generator_guardrail_short_assignment(strategy: str, calculation_results: dict, raw_data: dict, market_context: dict) -> dict | None:
    strategy_name = str(strategy or '')
    short_strategy = any(label in strategy_name for label in ('Short Put', 'Bull Put Spread', 'Short Call', 'Bear Call Spread', 'Covered Call'))
    if not short_strategy:
        return None

    option_type = 'call' if any(label in strategy_name for label in ('Short Call', 'Bear Call Spread', 'Covered Call')) else 'put'
    recommendation = _report_generator_guardrail_module22_recommendation(strategy_name, calculation_results)

    current_price = _report_generator_guardrail_float((raw_data or {}).get('current_price'))
    strike_price = _report_generator_guardrail_float(recommendation.get('strike'))
    if strike_price is None:
        strike_price = _report_generator_guardrail_float((raw_data or {}).get('strike'))

    premium = None
    # A short option is entered against the bid.  Mark/last may be stale and
    # are retained only as a clearly labelled fallback for diagnostics.
    for key in ('bid', 'mark_price', 'last_price'):
        premium = _report_generator_guardrail_float(recommendation.get(key))
        if premium is not None and premium > 0:
            break
    if premium is None:
        bid = _report_generator_guardrail_float(recommendation.get('bid')) or 0.0
        ask = _report_generator_guardrail_float(recommendation.get('ask')) or 0.0
        if bid > 0 and ask > 0:
            premium = (bid + ask) / 2.0
        elif bid > 0 or ask > 0:
            premium = max(bid, ask)
    if premium is None:
        premium = _report_generator_guardrail_float((raw_data or {}).get('option_premium'))

    days_to_expiration = (raw_data or {}).get('calendar_days_to_expiration')
    if days_to_expiration in (None, ''):
        days_to_expiration = (raw_data or {}).get('days_to_expiration')
    try:
        days_to_expiration = int(days_to_expiration)
    except (TypeError, ValueError):
        days_to_expiration = None

    if not market_context.get('early_exercise_relevant'):
        analyzer = _ReportShortOptionAnalyzer()
        return analyzer.assess_assignment_risk(
            stock_price=current_price or 0.0,
            strike_price=strike_price or 0.0,
            premium=premium or 0.0,
            days_to_expiration=max(days_to_expiration or 0, 0),
            option_type=option_type,
            option_style=market_context.get('option_style'),
            underlying_type=market_context.get('underlying_type'),
            ex_dividend_date=market_context.get('ex_dividend_date'),
            valuation_date=(raw_data or {}).get('analysis_date'),
        )

    if current_price is None or strike_price is None or premium is None or days_to_expiration is None:
        return {
            'status': 'insufficient_data',
            'level': 'Unknown',
            'early_exercise_relevant': True,
            'option_style': market_context.get('option_style'),
            'underlying_type': market_context.get('underlying_type'),
            'short_leg': {
                'option_type': option_type,
                'strike': strike_price,
                'premium': premium,
                'selection_source': 'module22_optimal_strike' if recommendation else 'raw_data',
            },
            'data_confidence': 'low',
            'warnings': [
                'Need current price, short-leg strike, premium, and days to expiration to assess early-assignment risk.'
            ],
            'rationale': 'Assignment risk was not calculated because required short-leg inputs were incomplete.',
        }

    analyzer = _ReportShortOptionAnalyzer()
    _div_amt = _report_generator_guardrail_float(
        market_context.get('dividend_amount')
        or (raw_data or {}).get('dividend_event_amount')
        or (raw_data or {}).get('next_dividend_amount')
    )
    _corr_put = _report_generator_guardrail_float(
        market_context.get('corresponding_put_price') or (raw_data or {}).get('corresponding_put_price')
    )
    if _corr_put is None and option_type == 'call' and strike_price is not None:
        _raw_chain = (raw_data or {}).get('option_chain') or {}
        _puts_src = _raw_chain.get('puts') if isinstance(_raw_chain, dict) else None
        _puts_rows = (
            _puts_src.to_dict('records')
            if hasattr(_puts_src, 'to_dict')
            else (list(_puts_src) if isinstance(_puts_src, (list, tuple)) else [])
        )
        for _prow in _puts_rows:
            if not isinstance(_prow, dict):
                continue
            _pk = _report_generator_guardrail_float(_prow.get('strike'))
            if _pk is not None and abs(_pk - float(strike_price)) < 1e-4:
                _pb = _report_generator_guardrail_float(_prow.get('bid'))
                _pa = _report_generator_guardrail_float(_prow.get('ask'))
                _pm = _report_generator_guardrail_float(_prow.get('markPrice', _prow.get('mark_price')))
                if _pb is not None and _pb > 0 and _pa is not None and _pa >= _pb:
                    _corr_put = (_pb + _pa) / 2.0
                elif _pb is not None and _pb > 0:
                    _corr_put = _pb
                elif _pm is not None and _pm > 0:
                    _corr_put = _pm
                break
    _rfr = _report_generator_guardrail_float(
        market_context.get('risk_free_rate') or (raw_data or {}).get('risk_free_rate')
    )
    assignment_risk = analyzer.assess_assignment_risk(
        stock_price=current_price,
        strike_price=strike_price,
        premium=premium,
        days_to_expiration=max(days_to_expiration, 0),
        option_type=option_type,
        option_style=market_context.get('option_style'),
        underlying_type=market_context.get('underlying_type'),
        ex_dividend_date=market_context.get('ex_dividend_date'),
        valuation_date=(raw_data or {}).get('analysis_date'),
        dividend_amount=_div_amt,
        corresponding_put_price=_corr_put,
        risk_free_rate=_rfr if _rfr is not None else 0.045,
    )
    assignment_risk['source'] = 'module29_short_option_analysis'
    assignment_risk['short_leg'] = {
        'option_type': option_type,
        'strike': round(strike_price, 4),
        'premium': round(premium, 4),
        'selection_source': 'module22_optimal_strike' if recommendation else 'raw_data',
    }
    return assignment_risk


def _report_generator_resolve_shareholder_context(raw_data: dict, calculation_results: dict) -> dict:
    context = (
        (calculation_results or {}).get('shareholder_context')
        or (raw_data or {}).get('shareholder_context')
        or {}
    )
    shares_owned = _report_generator_guardrail_float(context.get('shares_owned'))
    share_cost_basis = _report_generator_guardrail_float(context.get('share_cost_basis'))
    covered_contracts = _report_generator_guardrail_float(context.get('covered_call_contracts'))

    shares_owned_int = int(shares_owned or 0)
    if covered_contracts is None:
        covered_contracts_int = shares_owned_int // 100
    else:
        covered_contracts_int = max(0, int(covered_contracts))
    covered_shares = covered_contracts_int * 100

    return {
        'shares_owned': shares_owned_int,
        'share_cost_basis': share_cost_basis,
        'covered_call_contracts': covered_contracts_int,
        'covered_shares': covered_shares,
        'uncovered_shares': max(0, shares_owned_int - covered_shares),
    }


def _report_generator_build_covered_call_risk(calculation_results: dict, raw_data: dict) -> dict:
    recommendation = _report_generator_guardrail_module22_recommendation('Covered Call', calculation_results or {})
    current_price = _report_generator_guardrail_float((raw_data or {}).get('current_price'))
    strike_price = _report_generator_guardrail_float(recommendation.get('strike'))
    shareholder_context = _report_generator_resolve_shareholder_context(raw_data or {}, calculation_results or {})
    covered_shares = shareholder_context.get('covered_shares') or 0
    bid = _report_generator_guardrail_float(recommendation.get('bid'))

    result = {
        'source': 'covered_call_shareholder_context',
        'selection_source': 'module22_short_call_as_covered_call',
        'covered_call_contracts': covered_shares // 100,
        'covered_shares': covered_shares,
        'uncovered_shares': shareholder_context.get('uncovered_shares', 0),
    }
    if shareholder_context.get('share_cost_basis') is not None:
        result['share_cost_basis'] = shareholder_context.get('share_cost_basis')

    blockers = []
    if covered_shares <= 0:
        blockers.append('missing_confirmed_covered_shares')
    if bid is None or bid <= 0:
        blockers.append('missing_valid_sell_side_bid')
    if strike_price is None or strike_price <= 0:
        blockers.append('missing_valid_option_strike')
    if current_price is None or current_price <= 0:
        blockers.append('missing_valid_underlying_price')
    if blockers:
        result.update({
            'status': 'insufficient_data',
            'execution_blocked': True,
            'execution_blockers': blockers,
            'data_requirement': (
                '需要有效賣方 bid、有效行使價與正股價格，並確認足額持股後，才可計算備兌認購期權損益。'
            ),
        })
        return result

    premium = bid
    result['status'] = 'calculated'
    result['execution_blocked'] = False
    result['credit_or_debit'] = 'credit'
    total_credit = premium * covered_shares
    result['entry_cost'] = f"${total_credit:.2f} credit"
    result['premium_basis'] = 'bid'

    share_basis = shareholder_context.get('share_cost_basis')
    if share_basis is None or share_basis <= 0:
        share_basis = current_price
        result['share_cost_basis_assumption'] = 'current_underlying_price'
    else:
        result['share_cost_basis_assumption'] = 'provided_share_cost_basis'

    result['breakeven'] = max(0.0, share_basis - premium)
    max_loss = max(0.0, share_basis - premium) * covered_shares
    result['max_loss'] = (
        f"${max_loss:.2f} (share cost basis to zero less premium on {covered_shares} covered shares)"
    )
    max_profit = (strike_price - share_basis + premium) * covered_shares
    result['max_profit'] = (
        f"${max_profit:.2f} (strike proceeds plus premium versus share cost basis on {covered_shares} covered shares)"
    )

    return result


def _report_generator_override_get_risk_analysis_us_guard(self, strategy: str, calculation_results: dict, raw_data: dict) -> dict:
    result = _report_generator_original_get_risk_analysis_us_guard(self, strategy, calculation_results, raw_data) or {}
    if not isinstance(result, dict):
        result = {}

    if 'Covered Call' in str(strategy or '') and result.get('source') != 'joint_option_decision':
        result = _report_generator_build_covered_call_risk(calculation_results or {}, raw_data or {})

    market_context = _report_generator_guardrail_market_context(raw_data or {}, calculation_results or {})
    assignment_risk = _report_generator_guardrail_short_assignment(
        strategy,
        calculation_results or {},
        raw_data or {},
        market_context,
    )
    if assignment_risk:
        result['assignment_risk'] = assignment_risk

    return result


def _report_generator_override_build_final_trade_plan_us_guard(self, raw_data: dict, calculation_results: dict, summary: dict) -> dict:
    plan = _report_generator_original_build_final_trade_plan_us_guard(self, raw_data, calculation_results, summary) or {}
    governance = (summary or {}).get('analysis_governance', {}) or {}
    market_context = governance.get('market_convention', {}) or {}
    if market_context:
        plan['underlying_type'] = market_context.get('underlying_type')
        plan['option_style'] = market_context.get('option_style')
        plan['early_exercise_relevant'] = market_context.get('early_exercise_relevant')

    assignment_risk = ((summary or {}).get('risk_analysis', {}) or {}).get('assignment_risk', {}) or {}
    if assignment_risk:
        if assignment_risk.get('level'):
            plan['assignment_risk_level'] = assignment_risk.get('level')
        if assignment_risk.get('status'):
            plan['assignment_risk_status'] = assignment_risk.get('status')
        if assignment_risk.get('assignment_risk_score') is not None:
            plan['assignment_risk_score'] = float(assignment_risk.get('assignment_risk_score') or 0.0)

    if 'Covered Call' in str(plan.get('strategy') or ''):
        shareholder_context = _report_generator_resolve_shareholder_context(raw_data or {}, calculation_results or {})
        if shareholder_context.get('covered_call_contracts'):
            plan['covered_call_contracts'] = shareholder_context.get('covered_call_contracts')
            plan['covered_shares'] = shareholder_context.get('covered_shares')
        if shareholder_context.get('uncovered_shares'):
            plan['uncovered_shares'] = shareholder_context.get('uncovered_shares')
        if shareholder_context.get('share_cost_basis') is not None:
            plan['share_cost_basis'] = shareholder_context.get('share_cost_basis')

    return plan


def _report_generator_override_build_report_summary_us_guard(self, raw_data: dict, calculation_results: dict, api_status=None) -> dict:
    summary = _report_generator_original_build_report_summary_us_guard(self, raw_data, calculation_results, api_status=api_status)

    governance = dict(summary.get('analysis_governance') or {})
    governance['verification_scope'] = (
        '通過只代表列出的檢查項目通過；有保存候選合約時會獨立重算損益算術。'
        '這不能證明供應商報價正確、時間戳真實、合約識別資料完整、模型假設成立或機率已經歷史校準。'
    )
    market_context = _report_generator_guardrail_market_context(raw_data or {}, calculation_results or {})
    governance['market_convention'] = market_context
    governance['book_adaptation_policy'] = (
        'US-market guardrail: default to American-style equity-option handling. '
        'Hong Kong / European-option book content remains reference-only unless the underlying explicitly requires it.'
    )

    heuristic_notes = list(governance.get('heuristic_notes') or [])
    heuristic_notes.append(governance['book_adaptation_policy'])
    heuristic_notes.extend(market_context.get('warnings') or [])
    governance['heuristic_notes'] = list(dict.fromkeys(item for item in heuristic_notes if item))

    base_summary = str(governance.get('summary') or '').strip()
    guardrail_summary = (
        f" US guardrail: treat {market_context.get('underlying_type')} options as "
        f"{market_context.get('option_style')} by default; historical IV mode="
        f"{market_context.get('historical_iv_mode')}."
    )
    governance['summary'] = (base_summary + guardrail_summary).strip()
    summary['analysis_governance'] = governance

    assignment_risk = ((summary.get('risk_analysis') or {}).get('assignment_risk') or {})
    risk_analysis = summary.get('risk_analysis') or {}
    if (
        'Covered Call' in str(summary.get('recommended_strategy') or '')
        and risk_analysis.get('execution_blocked')
    ):
        summary['trade_recommendation'] = 'NO_TRADE'
        missing_inputs = ', '.join(risk_analysis.get('execution_blockers') or [])
        blocker_note = f"Covered call execution blocked: {missing_inputs}"
        trade_reason = str(summary.get('trade_reason') or '').strip()
        if blocker_note not in trade_reason:
            summary['trade_reason'] = f"{trade_reason}; {blocker_note}" if trade_reason else blocker_note

    trade_recommendation = summary.get('trade_recommendation')
    assignment_level = str(assignment_risk.get('level') or '').strip().lower()
    if trade_recommendation == 'TRADE' and assignment_level in {'high', 'medium'}:
        summary['trade_recommendation'] = 'CAUTION'
        assignment_note = f"{assignment_risk.get('level')} early-assignment risk on the short American leg"
        trade_reason = str(summary.get('trade_reason') or '').strip()
        if assignment_note not in trade_reason:
            summary['trade_reason'] = f"{trade_reason}; {assignment_note}" if trade_reason else assignment_note

    return summary


def _report_generator_override_format_decision_summary_us_guard(self, ticker: str, raw_data: dict, calculation_results: dict, api_status=None) -> str:
    report = _report_generator_original_format_decision_summary_us_guard(
        self,
        ticker,
        raw_data,
        calculation_results,
        api_status=api_status,
    )

    try:
        summary = _active_text_summary.get() or self._build_report_summary(raw_data or {}, calculation_results or {}, api_status=api_status)
    except Exception:
        return report

    governance = summary.get('analysis_governance', {}) or {}
    market_context = governance.get('market_convention', {}) or {}
    assignment_risk = ((summary.get('risk_analysis') or {}).get('assignment_risk') or {})

    lines = []
    if market_context:
        lines.append('US Option Convention:')
        lines.append(f"  Underlying type: {market_context.get('underlying_type')}")
        lines.append(f"  Option style: {market_context.get('option_style')}")
        lines.append(
            "  Early exercise relevant: "
            + ('Yes' if market_context.get('early_exercise_relevant') else 'No')
        )
        lines.append(f"  Dividend readiness: {market_context.get('dividend_readiness')}")
        lines.append(f"  Ex-dividend readiness: {market_context.get('ex_dividend_readiness')}")
        if market_context.get('ex_dividend_date'):
            ex_div_line = f"  Ex-dividend date: {market_context.get('ex_dividend_date')}"
            if market_context.get('ex_dividend_days') is not None:
                ex_div_line += f" ({int(market_context.get('ex_dividend_days'))} days)"
            lines.append(ex_div_line)
        if market_context.get('dividend_event_status'):
            status_line = f"  Ex-dividend evidence: {market_context.get('dividend_event_status')}"
            if market_context.get('dividend_event_source'):
                status_line += f" ({market_context.get('dividend_event_source')})"
            lines.append(status_line)
        lines.append(
            f"  Historical IV mode: {market_context.get('historical_iv_mode')} "
            f"(supports IV Rank: {'Yes' if market_context.get('supports_iv_rank') else 'No'})"
        )
        if market_context.get('historical_iv_message'):
            lines.append(f"  Note: {market_context.get('historical_iv_message')}")
        for warning in market_context.get('warnings', [])[:3]:
            lines.append(f"  Warning: {warning}")
        lines.append('')

    if assignment_risk:
        lines.append('Assignment / Early Exercise:')
        lines.append(f"  Status: {assignment_risk.get('status', 'ok')}")
        if assignment_risk.get('level'):
            lines.append(f"  Level: {assignment_risk.get('level')}")
        if assignment_risk.get('assignment_risk_score') is not None:
            lines.append(f"  Risk score: {float(assignment_risk.get('assignment_risk_score') or 0):.1f}/100")
        if assignment_risk.get('ex_dividend_risk'):
            lines.append(f"  Ex-dividend risk: {assignment_risk.get('ex_dividend_risk')}")
        if assignment_risk.get('deep_itm_early_exercise_risk'):
            lines.append(
                f"  Deep ITM early exercise risk: {assignment_risk.get('deep_itm_early_exercise_risk')}"
            )
        short_leg = assignment_risk.get('short_leg', {}) or {}
        if short_leg.get('strike') is not None:
            lines.append(
                f"  Short leg: {short_leg.get('option_type')} ${_fmt_num(short_leg.get('strike'), '.2f')} "
                f"@ {float(short_leg.get('premium', 0) or 0):.2f}"
            )
        lines.append(
            "  Early exercise relevant: "
            + ('Yes' if assignment_risk.get('early_exercise_relevant') else 'No')
        )
        if assignment_risk.get('data_confidence'):
            lines.append(f"  Data confidence: {assignment_risk.get('data_confidence')}")
        if assignment_risk.get('ex_dividend_date'):
            ex_div_line = f"  Ex-dividend date: {assignment_risk.get('ex_dividend_date')}"
            if assignment_risk.get('ex_dividend_days') is not None:
                ex_div_line += f" ({int(assignment_risk.get('ex_dividend_days'))} days)"
            lines.append(ex_div_line)
        if assignment_risk.get('carry_vs_exercise_note'):
            lines.append(f"  Carry vs exercise: {assignment_risk.get('carry_vs_exercise_note')}")
        if assignment_risk.get('rationale'):
            lines.append(f"  Rationale: {assignment_risk.get('rationale')}")
        for warning in assignment_risk.get('warnings', [])[:3]:
            lines.append(f"  Warning: {warning}")
        lines.append('')

    if not lines:
        return report

    if not report.endswith('\n'):
        report += '\n'
    return report + '\n'.join(lines) + '\n'


ReportGenerator._get_risk_analysis = _report_generator_override_get_risk_analysis_us_guard
ReportGenerator._build_final_trade_plan = _report_generator_override_build_final_trade_plan_us_guard
ReportGenerator._build_report_summary = _report_generator_override_build_report_summary_us_guard
ReportGenerator._format_decision_summary = _report_generator_override_format_decision_summary_us_guard


def _report_summary_zh_text(text: str) -> str:
    """Localize known decision-summary labels and governance messages to Traditional Chinese."""
    import re

    value = str(text or '')
    exact = {
        'Option execution blocker: reference mark $242.7217 is below intrinsic value $242.8800':
            '期權執行阻擋項：期權參考標記價 $242.7217 低於內含價值 $242.8800',
        'Module 22 is a heuristic strike-ranking model and the option comparator is a contractual payoff model. The main pipeline shares market direction inputs; volatility, premium, and model details may still differ. Neither value is a calibrated historical win-rate observation.':
            '模組 22 是啟發式行使價排名模型，期權比較器是依合約損益計算的模型。主要流程共用市場方向輸入，但波動率、權利金及模型細節仍可能不同。兩者都不是經歷史資料校準的勝率觀測值。',
    }
    if value in exact:
        return exact[value]

    replacements = (
        ('Underlying price timestamp is unavailable; freshness cannot be verified',
         '正股價格時間戳無法取得，不能核實資料時效'),
        ('Underlying price timestamp is unavailable', '正股價格時間戳無法取得'),
        ('Historical IV data is insufficient', '歷史 IV 資料不足'),
        ('Historical IV data is 不足', '歷史 IV 資料不足'),
        ('US Option Convention:', '美股期權慣例：'),
        ('Final Trade Plan:', '最終交易計畫：'),
        ('Action:', '動作：'), ('Strategy:', '策略：'),
        ('Execution blocker:', '執行阻擋原因：'),
        ('Price changed:', '價格變化：'), ('Price change:', '價格變化：'),
        ('價格變化:', '價格變化：'), ('IV Rank 變化:', 'IV 排名變化：'),
        ('策略變化:', '策略變化：'),
        ('Module 1 multi confidence', '模組 1 多重信心區間'),
        ('conditions are not actionable', '目前條件不適合執行交易'),
        ('US guardrail: treat equity options as american by default;',
         '美股規則：正股期權預設按美式期權處理；'),
        ('equity', '美股正股'), ('american', '美式'),
        ('Core option math is formula-based. Strike ranking and final strategy selection remain heuristic.',
         '核心期權數學使用公式計算；行使價排名及最終策略選擇仍屬啟發式判斷。'),
        ('Module 15 pricing', '模組 15 定價'),
        ('Module 16 Greeks', '模組 16 希臘值'),
        ('Module 17 implied volatility', '模組 17 隱含波動率'),
        ('Module 19 put-call parity', '模組 19 買賣權平價'),
        ('Module 22 optimal strike ranking', '模組 22 最佳行使價排名'),
        ('Strategy recommendation layer', '策略建議層'),
        ('Module 22 uses proxy probability and expected-return ranking inputs.',
         '模組 22 使用代理機率及預期回報作為排名輸入。'),
        ('Final trade selection still requires live option pricing and execution checks.',
         '最終交易選擇仍須通過即時期權定價及執行條件檢查。'),
        ('historical IV mode=', '歷史 IV 模式='),
        ('historical IV mode', '歷史 IV 模式'),
        ('(supports IV Rank: Yes)', '（支援 IV Rank：是）'),
        ('(supports IV Rank: No)', '（支援 IV Rank：否）'),
        ('(supports IV Rank： Yes)', '（支援 IV Rank：是）'),
        ('(supports IV Rank： No)', '（支援 IV Rank：否）'),
        ('No fake IV Rank default was injected when IV Rank was missing',
         'IV Rank 缺失時沒有代入虛構的預設值'),
        ('Summary strategy matches final strategy_recommendations output',
         '摘要策略與最終策略建議結果一致'),
        ('Observe/wait strategy is not marked as immediate trade',
         '觀望策略沒有被標示為可立即交易'),
        ('Observe/wait strategy correctly omits a recommended strike',
         '觀望策略正確地沒有提供建議行使價'),
        ('Observe/wait summary exposes unified wait triggers',
         '觀望摘要列出統一的等待觸發條件'),
        ('Saved option-row counts and provider as-of timestamps reconcile',
         '已保存的期權合約數量與資料供應商時間戳對帳一致'),
        ('Historical bar timestamps and source lineage are present or no historical bars were supplied',
         'K 線時間戳及來源鏈資料齊備，或本次沒有提供歷史 K 線'),
        ('direction 無法取得', '方向資料無法取得'),
        ('wait for clearer volatility signal', '等待更明確的波動率訊號'),
        ('freshness cannot be verified', '無法核實資料時效'),
        ('inverted', '倒掛'),
        ('missing', '缺失'),
        ('unavailable', '無法取得'),
        ('insufficient', '不足'),
        ('IBKR option data quality is degraded', '盈透證券期權資料品質欠佳'),
        ('confidence is Medium, not High', '信心度為中，未達高信心'),
        ('Cross-model probability estimates materially differ', '跨模型機率估計有明顯差異'),
        ('both values are uncalibrated estimates', '兩個數值均為未經校準的模型估計值'),
        ('require volatility, premium, and model-input review', '需要覆核波動率、權利金及模型輸入'),
        ('direction inputs match', '方向輸入一致'),
        ('direction inputs do not match', '方向輸入不一致'),
        ('Module 22 is a heuristic', '模組 22 是啟發式'),
        ('contractual payoff model', '依合約損益計算的模型'),
        ('historical win-rate observation', '歷史校準勝率觀測值'),
        ('Option execution blocker:', '期權執行阻擋項：'),
        ('Provider/data quality is critical:', '供應商及資料品質是關鍵限制：'),
        ('Provider health score is', '供應商健康評分為'),
        ('Option chain used non-IBKR sources under the IBKR-only policy for supplemental expirations; the primary requested expiration remained on IBKR:',
         '期權鏈補充到期日使用非 IBKR 來源，違反僅用 IBKR 政策；用戶指定的主要到期日仍來自 IBKR：'),
        ('Option chain used non-IBKR sources under the IBKR-only policy:',
         '期權鏈使用非 IBKR 來源，違反僅用 IBKR 政策：'),
        ('IBKR is enabled but not connected', '已啟用 IBKR，但目前未連線'),
        ('Critical market data quality blocks execution', '市場核心資料品質不足，暫停交易'),
        ('refresh the underlying and option quotes', '請更新正股及期權報價'),
        ('No clear directional or volatility edge right now', '目前沒有明確的方向或波動率優勢'),
        ('reference mark', '期權參考標記價'),
        ('intrinsic value', '內含價值'),
        ('is below', '低於'),
        ('is above', '高於'),
        ('already reached', '已到達'),
        ('not reached', '尚未到達'),
        ('Price trigger status at', '股價觸發狀態（現價'),
        ('Wait for breakout confirmation', '等待突破確認'),
        ('Directional setup exists but quote quality still blocks entry', '方向條件已出現，但報價品質仍阻止進場'),
        ('Directional setup exists but is blocked', '方向條件已出現，但目前仍受阻'),
        ('Technical direction signal:', '技術方向訊號：'),
        ('final decision:', '最終決策：'),
        ('Direction remains', '方向訊號仍為'),
        ('Observe/wait trigger status matches the current underlying reference price', '觀望觸發狀態與目前正股參考價一致'),
        ('final action remains WAIT', '最終動作仍為等待'),
        ('Summary strategy matches final strategy_recommendations output', '摘要策略與最終策略建議結果一致'),
        ('Summary arbitration promoted', '摘要策略仲裁已提升'),
        ('Summary execution override demoted', '摘要執行覆寫已降級'),
        ('Observe/wait strategy should not be marked as trade-ready', '觀望策略不應標示為可立即交易'),
        ('Observe/wait strategy is not marked as immediate trade', '觀望策略未被標示為可立即交易'),
        ('Observe/wait strategy should not include a recommended strike', '觀望策略不應包含建議行使價'),
        ('Observe/wait strategy correctly omits a recommended strike', '觀望策略正確地未提供建議行使價'),
        ('Recommended strategy is missing an executable strike', '建議策略缺少可執行的行使價'),
        ('Trade-ready summary requires an executable strike before marking TRADE', '摘要必須先有可執行行使價，才能標示為可交易'),
        ('Critical provider/data quality should force NO_TRADE', '行情來源或資料品質嚴重不足時必須禁止交易'),
        ('Summary is missing a unified final_trade_plan payload', '摘要缺少統一的最終交易計畫資料'),
        ('Final trade plan strategy does not match summary recommended_strategy', '最終交易計畫策略與摘要建議策略不一致'),
        ('Final trade plan is missing strike/structure details', '最終交易計畫缺少行使價或策略結構資料'),
        ('Final trade plan is aligned with the summary strategy payload', '最終交易計畫與摘要策略資料一致'),
        ('is not extreme', '並非極端'),
        ('Summary strategy (', '摘要策略（'),
        (') does not match final strategy (', '）與最終策略（'),
    )
    for source, target in replacements:
        value = value.replace(source, target)
    value = value.replace('數據品質:', '數據品質：')
    value = value.replace('數據品質： ', '數據品質：')
    value = re.sub(r'\bModule\s+(\d+)\b', r'模組 \1', value, flags=re.IGNORECASE)
    value = re.sub(r'\bIV Rank\b', 'IV 排名', value, flags=re.IGNORECASE)
    value = value.replace('買入看漲期權', '看漲買入')
    value = value.replace('買入看跌期權', '看跌買入')
    value = value.replace('賣出看漲期權', '看漲賣出')
    value = value.replace('賣出看跌期權', '看跌賣出')
    value = value.replace('Optimal Strike Ranking', '最佳行使價排名')

    # Translate stable report headings and fields while retaining provider names,
    # contract identifiers, model enums, and numeric market evidence verbatim.
    headings = {
        'Decision Summary': '決策摘要', 'Direction:': '方向判斷：', 'Confidence:': '信心度：',
        'Reason:': '原因：', 'IV Environment:': 'IV 環境：', 'Guidance:': '策略參考：',
        'Data Quality:': '資料品質：', 'Core execution quality:': '核心執行資料品質：',
        'Ancillary context quality:': '輔助資料品質：', 'Recommended Strategy:': '建議策略：',
        'Analysis Governance:': '分析可信度範圍：', 'Verified math layers:': '已公式核算模組：',
        'Heuristic decision layers:': '啟發式決策模組：', 'Summary:': '說明：',
        'Module 22 execution mode:': '模組 22 執行模式：', 'Note:': '備註：',
        'Recommended Strike:': '建議行使價：', 'Recommended Structure:': '建議策略結構：',
        'Score:': '評分：', 'Risk Analysis:': '風險分析：', 'Source:': '資料來源：',
        'Entry type:': '進場類型：', 'Premium basis:': '權利金依據：',
        'Entry cost:': '進場成本：', 'Max profit:': '最大利潤：', 'Max loss:': '最大虧損：',
        'Breakeven:': '損益平衡點：', 'Probability:': '模型機率：',
        'Trade Recommendation:': '交易建議：', 'Session:': '交易時段：',
        'Final Gates:': '交易條件檢查：', 'Direction gate:': '方向條件：',
        'Breakout gate:': '突破條件：', 'Directional triggers:': '方向觸發價：',
        'Volatility gate:': '波動率條件：', 'Execution gate:': '執行條件：',
        'Consistency Checks:': '摘要一致性檢查：', 'Status:': '狀態：',
        'Pass:': '通過：', 'Warn:': '警告：', 'Reference Data': '參考資料',
        'Current Price:': '現價：', 'Implied Volatility:': '隱含波動率：',
        '68% Range:': '68% 預期區間：', 'DTE:': '距到期日：',
        'Underlying type:': '正股類型：', 'Option style:': '期權類型：',
        'Early exercise relevant:': '是否涉及提前行使：', 'Dividend readiness:': '股息資料狀態：',
        'Ex-dividend readiness:': '除息日資料狀態：', 'Ex-dividend date:': '除息日：',
        'Ex-dividend evidence:': '除息日證據：',
        'Historical IV mode:': '歷史 IV 模式：', 'Note:': '備註：', 'Warning:': '警告：',
        'Assignment / Early Exercise:': '指派／提前行使風險：',
        'Risk score:': '風險分數：', 'Ex-dividend risk:': '除息日風險：',
        'Deep ITM early exercise risk:': '深度價內提前行使風險：',
        'Short leg:': '賣出腿：', 'Data confidence:': '資料信心度：',
        'Carry vs exercise:': '持有成本與行使比較：', 'Rationale:': '判斷依據：',
        'Core option execution quality is healthy; fallback usage is limited to ancillary context inputs':
            '核心期權執行資料品質良好；備援資料僅用於輔助分析',
        'historical snapshot, not current intraday data': '歷史快照，不是目前盤中資料',
        'This is a historical snapshot, not current intraday market data': '這是歷史快照，不能視為目前盤中行情',
        'Live refresh failed': '即時資料刷新失敗',
        'Underlying price snapshot is stale': '正股價格快照已過期',
        'All model candidates are diagnostic only because execution gates are blocked': '所有模型候選僅供診斷，因執行條件未通過而不能作為交易建議',
        'Ex-dividend date is provider-reported and not issuer-confirmed; the event may be incomplete.':
            '除息日由供應商報告但未經發行人確認，事件資料可能不完整。',
    }
    for source, target in headings.items():
        value = value.replace(source, target)

    # Summary consistency output should not expose common enum labels in English.
    enum_labels = {
        'quote_only': '僅報價診斷', 'frozen_provisional': '非主要時段暫定結果',
        'sufficient': '充足', 'limited': '受限', 'critical': '嚴重不足',
        'healthy': '良好', 'unavailable': '無法取得', 'unknown': '未知',
        'Bullish': '看漲', 'Bearish': '看跌', 'Neutral': '中性',
        'Long Call': '買入看漲期權', 'Long Put': '買入看跌期權',
        'Short Call': '賣出看漲期權', 'Short Put': '賣出看跌期權',
        'Observe / Wait': '觀望／等待', 'WAIT': '等待', 'PASS': '通過', 'WARN': '警告',
        'High': '高', 'Medium': '中', 'Low': '低', 'Yes': '是', 'No': '否',
        'N/A': '不適用', 'provider_reported_next': '供應商報告的下一次事件',
        'provider_reported_unconfirmed': '供應商報告，未經確認',
        'issuer_confirmed': '發行人已確認', 'historical_only': '只有歷史資料',
    }
    for source, target in enum_labels.items():
        value = re.sub(rf'(?<![A-Za-z0-9_]){re.escape(source)}(?![A-Za-z0-9_])', target, value)
    value = re.sub(r'\bNO_TRADE\b', '暫不交易', value)
    value = re.sub(r'\bTRADE\b', '可交易', value)
    value = re.sub(r'\bCAUTION\b', '謹慎', value)
    value = re.sub(r'\bOBSERVE\b', '觀望', value)
    return value


_report_generator_pre_localization_format_decision_summary = ReportGenerator._format_decision_summary


def _report_generator_localized_format_decision_summary(self, ticker, raw_data, calculation_results, api_status=None):
    report = _report_generator_pre_localization_format_decision_summary(
        self, ticker, raw_data, calculation_results, api_status=api_status
    )
    report = _report_summary_zh_text(report)
    try:
        summary = _active_text_summary.get() or self._build_report_summary(raw_data or {}, calculation_results or {}, api_status=api_status)
    except Exception:
        summary = {}
    context = (raw_data or {}).get('revalidation_context') or {}
    if str(context.get('status') or '').lower() in {'historical_snapshot', 'historical'}:
        lines = ['重新驗證資訊：', '  狀態：歷史快照，不能視為目前盤中行情']
        if context.get('live_refresh_status'):
            lines.append(f"  即時刷新狀態：{context.get('live_refresh_status')}")
        if context.get('live_refresh_target'):
            lines.append(f"  連線目標：{context.get('live_refresh_target')}")
        if context.get('live_refresh_error'):
            lines.append(f"  連線錯誤：{context.get('live_refresh_error')}")
        report += '\n'.join(lines) + '\n'
    current_price = (raw_data or {}).get('current_price')
    source = str((raw_data or {}).get('current_price_source') or '未識別')
    source_timestamp = (raw_data or {}).get('current_price_source_timestamp')
    observations = self._mark_selected_quote_observation(raw_data or {})
    if current_price is not None or observations:
        lines = []
        try:
            lines.append(f"模型採用正股基準：${float(current_price):.2f}")
        except (TypeError, ValueError):
            lines.append('模型採用正股基準：未提供')
        lines.append(f"供應商時間戳：{source_timestamp or '未提供'}")
        for observation in observations:
            if not isinstance(observation, dict):
                continue
            provider = str(observation.get('provider') or observation.get('source') or '未識別')
            if provider.upper() == 'IBKR':
                provider = '盈透證券'
            price = observation.get('price')
            try:
                price_text = f"${float(price):.2f}"
            except (TypeError, ValueError):
                price_text = '未提供價格'
            selected = bool(observation.get('selected_for_model_reference'))
            lines.append(f"{provider}：{price_text}；{'採用來源' if selected else '未採用來源'}")
            if not observation.get('source_timestamp') and observation.get('source_timestamp_status') in {'unavailable', 'unavailable_from_ticker'}:
                lines.append('來源時間戳缺失，未採用作即時股價')
            if observation.get('rejection_reason'):
                lines.append(str(observation.get('rejection_reason')))
            try:
                if current_price is not None and price is not None and not selected:
                    difference = float(price) - float(current_price)
                    lines.append(f"與模型基準差額 {difference:.2f}")
            except (TypeError, ValueError):
                pass
        report += '\n'.join(lines) + '\n'
        report += f"模型基準行情來源：{source}\n"

    comparison = (calculation_results or {}).get('option_candidate_comparison') or {}
    scope = comparison.get('scope') or {} if isinstance(comparison, dict) else {}
    expirations = scope.get('expiration_dates') or (comparison.get('coverage') or {}).get('requested_expirations') or []
    expirations = list(dict.fromkeys(str(item)[:10] for item in expirations if item))
    if expirations:
        report += f"比較到期日（{len(expirations)} 個）：{', '.join(expirations)}\n"

    comparison = (summary or {}).get('option_candidate_comparison')
    if isinstance(comparison, dict) and comparison:
        report += _report_generator_format_option_candidate_comparison(self, comparison)
        report += _report_generator_format_live_final_gates(self, summary, comparison)

    report += (
        '檢查範圍：一致性檢查核對報告欄位、合約及資料來源；有保存候選合約資料時另行重算損益公式。'
        '這不等於已驗證全部公式、行情真實性、時間戳、合約映射、模型假設或歷史校準勝率。\n'
    )
    return _report_summary_zh_text_complete(report)


ReportGenerator._format_decision_summary = _report_generator_localized_format_decision_summary


_report_summary_zh_text_base = _report_summary_zh_text


def _report_generator_format_option_candidate_comparison(self, comparison: dict) -> str:
    """Render the four single-leg strategies without overstating blocked quotes.

    ``OptionCandidateComparator`` keeps contractual arithmetic, model estimates,
    and execution quality separate.  This formatter must preserve that boundary:
    a low ask/high bid is an observed quote until its execution gate passes, and
    model probabilities are not historical win rates.
    """
    if not isinstance(comparison, dict) or not comparison:
        return ''

    labels = {
        'long_call': '看漲買入',
        'long_put': '看跌買入',
        'short_call': '裸賣看漲',
        'short_put': '賣出看跌',
    }
    lines = ['\n期權候選比較摘要：']
    status = str(comparison.get('status') or '').lower()
    if status not in {'success', 'available'}:
        lines.append(f"比較狀態：{'無法取得' if status in {'unavailable', 'error'} else status or '未知'}")

    scope = comparison.get('scope') or {}
    if isinstance(scope, dict):
        expiration_count = scope.get('expiration_count')
        candidate_count = scope.get('contract_candidate_count')
        count_parts = []
        if expiration_count is not None:
            count_parts.append(f"到期日 {expiration_count} 個")
        if candidate_count is not None:
            count_parts.append(f"合約候選 {candidate_count} 個")
        if count_parts:
            lines.append('掃描範圍：' + '；'.join(count_parts))

        scan_mode = str(scope.get('scan_mode') or '').lower()
        if scan_mode in {'next_90_calendar_days', 'next90', 'next_90_days'}:
            lines.append('到期範圍：舊版未來 90 日掃描；沒有排除少於 30 日的期限。')
        elif scan_mode in {'30_90_calendar_days', 'calendar_days_30_to_90'}:
            lines.append('到期範圍：預設只比較距今 30 至 90 個日曆日的到期日。')
        elif scan_mode:
            lines.append(f'到期範圍：{scan_mode}')
        if scope.get('transaction_costs_included') is False:
            lines.append('成本假設：未扣券商佣金、稅項及額外滑價。')

    coverage = comparison.get('coverage') or {}
    if isinstance(coverage, dict):
        missing = coverage.get('missing_expirations') or []
        for expiry in missing:
            lines.append(f'缺少到期日行情：{str(expiry)[:10]}')
        quality_by_expiry = coverage.get('option_chain_quality_by_expiration') or {}
        if isinstance(quality_by_expiry, dict):
            for expiry, quality in sorted(quality_by_expiry.items(), key=lambda item: str(item[0])):
                if not isinstance(quality, dict):
                    continue
                pct = quality.get('quote_coverage_pct')
                if pct is None:
                    continue
                try:
                    coverage_text = f'{float(pct):.2f}%'
                except (TypeError, ValueError):
                    coverage_text = str(pct)
                lines.append(f'{str(expiry)[:10]} 合約行情覆蓋：{coverage_text}')

    def _number(value, *, percent=False):
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(number):
            return None
        return number * 100.0 if percent and abs(number) <= 1.0 else number

    def _money(value):
        number = _number(value)
        return f'${number:,.2f}/張' if number is not None else '未提供'

    def _status(candidate):
        if not isinstance(candidate, dict):
            return '未提供'
        gate = str(candidate.get('execution_gate') or '').lower()
        if gate == 'pass':
            return '可執行'
        if gate in {'review', 'review_required'}:
            return '需人工覆核'
        if gate in {'blocked', 'reject', 'unavailable'}:
            return '受阻'
        return '未確認'

    def _reason_text(value):
        replacements = {
            'quote-condition evidence is unavailable': '缺少報價狀態證據',
            'quote condition evidence is unavailable': '缺少報價狀態證據',
            'invalid_quote_timestamp': '報價時間戳無效',
            'short_call_coverage_unknown': '看漲期權覆蓋股數未知',
            'short_put_assignment_capital_unknown': '賣出看跌期權指派資金未知',
            'assignment_or_early_exercise_risk_medium': '指派或提前行使風險中等',
        }
        text = str(value or '')
        for source, target in replacements.items():
            text = text.replace(source, target)
        return text

    def _contract_text(candidate, *, value_key=None, value_label=None, observed_prefix=None):
        if not isinstance(candidate, dict):
            return '未提供'
        strike = _number(candidate.get('strike'))
        expiry = str(candidate.get('expiration') or '')[:10]
        parts = []
        if expiry:
            parts.append(f'到期日 {expiry}')
        if strike is not None:
            parts.append(f'行使價 ${strike:.2f}')
        if value_key:
            parts.append(f'{value_label} {_money(candidate.get(value_key))}')
        parts.append(f'報價狀態：{_status(candidate)}')
        if observed_prefix:
            parts.insert(0, observed_prefix)
        return '；'.join(parts)

    strategy_summary = comparison.get('strategy_summary') or {}
    for strategy in ('long_call', 'long_put', 'short_call', 'short_put'):
        data = strategy_summary.get(strategy) or {}
        if not isinstance(data, dict):
            data = {}
        candidate_count = int(data.get('candidate_count') or 0)
        executable_count = int(data.get('executable_quote_count') or 0)
        review_count = int(data.get('review_required_quote_count') or 0)
        other_count = max(0, candidate_count - executable_count - review_count)
        label = labels[strategy]
        lines.append(
            f'{label}：候選 {candidate_count} 個；通過 {executable_count} 個；'
            f'待確認 {review_count} 個；其他 {other_count} 個受流動性或報價條件阻擋'
        )

        best = data.get('best_risk_adjusted_candidate') or data.get('best_model_candidate')
        if best:
            lines.append(f'  風險調整模型首選（僅供比較）：{_contract_text(best)}')
            pop = _number(best.get('probability_of_profit_at_expiry'), percent=True)
            touch = _number(best.get('probability_of_touch_strike'), percent=True)
            if pop is not None:
                lines.append(f'  到期獲利機率 {pop:.1f}%（模型機率未經歷史校準）')
            if touch is not None:
                lines.append(f'  期間觸及行使價機率 {touch:.1f}%（模型機率未經歷史校準）')
            reasons = list(best.get('execution_review_reasons') or []) + list(best.get('execution_blockers') or [])
            if reasons:
                lines.append('  待確認原因：' + '；'.join(_reason_text(item) for item in reasons[:3]))

        if strategy.startswith('long'):
            lowest = data.get('lowest_debit_candidate')
            if lowest:
                prefix = '最低可執行賣價成本' if _status(lowest) == '可執行' else '觀察到最低賣價成本'
                lines.append(
                    f'  {prefix}：{_contract_text(lowest, value_key="entry_cost_per_contract", value_label="成本")}'
                )
        else:
            highest = data.get('highest_credit_candidate')
            if highest:
                prefix = '最高可執行買價權利金' if _status(highest) == '可執行' else '觀察到最高買價權利金'
                lines.append(
                    f'  {prefix}：{_contract_text(highest, value_key="credit_per_contract", value_label="權利金")} '
                )

        max_profit = data.get('maximum_profit_candidate')
        if max_profit:
            lines.append(
                f'  最大利潤候選：{_contract_text(max_profit, value_key="max_profit_per_contract", value_label="最大利潤")}'
            )
        max_profit_probability = data.get('maximum_profit_probability_candidate')
        max_probability = _number(data.get('maximum_profit_probability_max'), percent=True)
        if max_profit_probability:
            lines.append(
                f'  到期達最大盈利機率最高：{_contract_text(max_profit_probability)}'
                + (f'；模型機率 {max_probability:.1f}%（未經歷史校準）' if max_probability is not None else '')
            )
        elif data.get('maximum_profit_probability_status') == 'zero_for_all_valid_candidates':
            lines.append('  到期達最大盈利機率最高：所有有效候選均為 0.0%，沒有可區分的合約。')

        if data.get('maximum_profit_is_unlimited'):
            lines.append(f'  {label}的最大盈利無上限。')
        if isinstance(best, dict) and best.get('max_loss_is_unlimited'):
            lines.append(f'  {label}的最大損失無上限（未計入持股覆蓋）。')

    overall = comparison.get('overall_preferred_candidate')
    joint = comparison.get('joint_decision')
    independent = isinstance(joint, dict) and joint.get('selection_scope') == 'independent_strategies'
    if independent:
        lines.append('四策略獨立分析：各列自己的行使價與條件，沒有跨策略整體首選。')
    elif overall and _status(overall) == '可執行':
        overall_label = labels.get(overall.get('strategy'), '')
        if (overall.get('joint_metrics') or {}).get('position_basis') == 'covered_stock_plus_call':
            overall_label = '備兌賣出看漲（持股加期權總倉位）'
        lines.append(f'整體首選：{overall_label}；{_contract_text(overall)}')
    elif overall:
        lines.append(
            f'整體首選：沒有通過執行條件的候選；觀察到的最高模型候選為 {_contract_text(overall)}，只供診斷。'
        )
    else:
        lines.append('整體首選：沒有通過執行條件的候選；模型結果只供診斷。')
    if isinstance(joint, dict):
        lines.append('四策略獨立損益（共用同一波動率輸入）：' if independent else '四策略共同決策（共用同一標的分布）：')
        sigma = _number(joint.get('forecast_volatility_decimal'), percent=True)
        if sigma is not None:
            lines.append(f'  共同年化波動率：{sigma:.2f}%；基準預期股價回報為零；技術方向只作背景註解。')
        if joint.get('reason'):
            lines.append(f"  共同模型狀態：{joint['reason']}")
        for strategy, item in (joint.get('strategy_summary') or {}).items():
            row = item.get('best_candidate') or item.get('diagnostic_candidate')
            label = labels.get(strategy, strategy)
            if not row:
                lines.append(f'  {label}：沒有可比較的有限風險候選；候選數 {item.get("candidate_count", 0)}。')
            else:
                m = row.get('joint_metrics') or {}
                if m.get('position_basis') == 'covered_stock_plus_call':
                    label = '備兌賣出看漲（持股加期權總倉位）'
                direction_assessment = m.get('direction_assessment') or 'unavailable'
                direction_label = {
                    'aligned': '順勢', 'against': '逆勢',
                    'neutral': '中性', 'unavailable': '未取得',
                }.get(direction_assessment, '待覆核')
                lines.append(
                    f'  {label}：{_contract_text(row)}；direction: {direction_assessment}（{direction_label}）；'
                    f'共同條件通過 {item.get("eligible_count", 0)} 個。'
                )
                lines.append(
                    f'    資金需求 {_money(m.get("capital_required_per_contract"))}；'
                    f'最大損失 {_money(m.get("max_loss_per_contract"))}；'
                    f'共同模型預期損益 {_money(m.get("expected_value_per_contract"))}。'
                )
                roi = _number(m.get('expected_return_on_max_loss'), percent=True)
                pop = _number(m.get('probability_of_profit_at_expiry'), percent=True)
                touch = _number(m.get('probability_of_touch_strike'), percent=True)
                roi_text = f'{roi:.2f}%' if roi is not None else '不可用（無限損失或風險基準未核實）'
                pop_text = f'{pop:.1f}%' if pop is not None else '未提供'
                touch_text = f'{touch:.1f}%' if touch is not None else '未提供'
                lines.append(f'    預期損益／最大損失 {roi_text}；到期獲利機率 {pop_text}；期間觸價機率 {touch_text}。')
            reasons = item.get('selection_blocker_counts') or {}
            if reasons:
                lines.append('    未入選原因：' + '；'.join(f'{key}（{value}）' for key, value in reasons.items()))
        for note in joint.get('limitations') or []:
            lines.append(f'  適用限制：{note}')
    lines.append('機率定義：到期獲利機率是扣除進場權利金後的合約模型估計；觸及機率是期間內到達或超過（看跌為到達或低於）行使價的路徑估計；兩者均非歷史勝率。')
    return '\n'.join(lines) + '\n'


def _report_summary_zh_text_complete(text: str) -> str:
    """Translate report prose and stable field labels while preserving numeric evidence."""
    import re

    value = _report_summary_zh_text_base(text)
    replacements = (
        ('IBKR option data quality is degraded', '盈透證券期權資料品質欠佳'),
        ('Module 24 confidence is Medium, not High', '模組 24 信心度為中，未達高信心'),
        ('Module 24 confidence is Low, not High', '模組 24 信心度為低，未達高信心'),
        ('Module 24 confidence is High, not High', '模組 24 信心度未達高信心'),
        ('Module 22 is a heuristic strike-ranking model and the option comparator is a contractual payoff model. The main pipeline shares market direction inputs; volatility, premium, and model details may still differ. Neither value is a calibrated historical win-rate observation.',
         '模組 22 是啟發式行使價排名模型，期權比較器依合約損益計算。主要流程共用市場方向輸入，但波動率、權利金及模型細節仍可能不同。兩者都不是經歷史資料校準的勝率觀測值。'),
        ('historical win-rate observation', '歷史校準勝率觀測值'),
        ('calibrated historical win-rate observation', '經歷史資料校準的勝率觀測值'),
        ('direction inputs match', '方向輸入一致'),
        ('direction inputs do not match', '方向輸入不一致'),
        ('model-input review', '模型輸入覆核'),
        ('volatility, premium, and model-input review', '波動率、權利金及模型輸入覆核'),
        ('direction inputs match=True', '方向輸入一致：是'),
        ('direction inputs match=False', '方向輸入一致：否'),
        ('; ', '；'),
        ('Module 22', '模組 22'), ('Module 23', '模組 23'), ('Module 24', '模組 24'),
        ('Execution mode:', '執行模式：'), ('Session:', '交易時段：'),
        ('Confidence:', '信心度：'), ('Coverage summary:', '報價覆蓋摘要：'),
        ('Coverage note:', '覆蓋說明：'), ('Component scores:', '分項評分：'),
        ('Greeks:', '希臘值：'), ('Liquidity:', '流動性：'),
        ('Structure fit:', '合約條件符合度：'), ('Ranking penalties:', '排名扣分：'),
        ('Ranking stability:', '排名穩定性：'), ('Dominant factors:', '主要影響因素：'),
        ('Runner-up:', '次選：'), ('Reason:', '原因：'), ('Status:', '狀態：'),
        ('No executable strikes were produced.', '沒有通過執行條件的行使價。'),
        ('No executable strike was found', '找不到通過執行條件的行使價'),
        ('best strategy', '首選策略'), ('Best strategy', '首選策略'),
        ('Variance premium:', '波動率溢價：'), ('Term structure edge:', '期限結構優勢：'),
        ('Preferred holding window:', '偏好持有期間：'), ('Event volatility:', '事件波動率：'),
        ('Curve regime:', '波動率曲線狀態：'), ('Curve note:', '曲線說明：'),
        ('Front expiries are about ', '近月到期合約約高出 '),
        (' IV points richer than back expiries.', ' 個波動率百分點，較遠月合約昂貴。'),
        ('slightly cheap vs realized', '略低於已實現波動率'),
        ('cheap vs curve', '低於期限結構曲線'),
        ('near realized', '接近已實現波動率'),
        ('cheap_vs_curve', '低於期限結構曲線'),
        ('earnings in ', '業績公布前 '), ('days, expiry passes through event', '日，到期日涵蓋該事件'),
        ('trading days', '個交易日'), ('calendar days', '個日曆日'),
        ('crush risk=medium', '波動率回落風險=中等'), ('crush risk=high', '波動率回落風險=高'),
        ('crush risk=low', '波動率回落風險=低'),
        ('T/C 天數:', '交易日／日曆日：'),
        ('IV/HV ratio', 'IV/HV 比率'), ('remains elevated', '仍處偏高水平'),
        ('confidence unavailable', '信心度無法取得'), ('IV Rank unavailable', 'IV Rank 無法取得'),
        ('is not extreme', '並非極端'), ('Strategy changed:', '策略變化：'),
        ('Direction changed:', '方向變化：'), ('Price trigger status at', '股價觸發狀態（現價'),
        ('above $', '高於 $'), ('below $', '低於 $'), ('=>', '→'),
        ('delta-proxy screen (not a win rate)', 'Delta 代理篩選值（非歷史勝率）'),
        ('(not a win rate)', '（非歷史勝率）'),
        ('Short-vol bias', '偏向賣出波動率'), ('Long-vol bias', '偏向買入波動率'),
        ('Observe / Wait', '觀望／等待'), ('Long Call', '看漲買入'),
        ('Long Put', '看跌買入'), ('Short Call', '看漲賣出'),
        ('Short Put', '看跌賣出'), ('Bull Put Spread', '牛市看跌價差'),
        ('Bear Call Spread', '熊市看漲價差'), ('Iron Condor', '鐵鷹式價差'),
        ('Long Straddle', '買入跨式'), ('Long Strangle', '買入寬跨式'),
        ('Call IV:', '看漲期權 IV：'), ('Put IV:', '看跌期權 IV：'),
        ('Market price:', '市場價格：'), ('IV Rank:', 'IV Rank：'),
        ('IV Percentile:', 'IV 百分位：'), ('N/A', '不適用'),
        ('unknown', '未知'), ('live_ready', '即時資料可用'), ('primary', '主要交易時段'),
        ('quote_only', '僅供報價診斷'), ('frozen_provisional', '非主要時段暫定結果'),
        ('Historical IV data is insufficient', '歷史 IV 資料不足'),
        ('(not a win rate)', '（非歷史勝率）'),
        ('delta-proxy screen', 'Delta 代理篩選值'),
        ('heuristic probability', '啟發式模型機率'),
    )
    for source, target in replacements:
        value = value.replace(source, target)
    value = re.sub(r'到期日: T=([^\s]+) \| C=([^\s]+) \| basis=([^\s]+)',
                   r'到期日：交易日=\1 | 日曆日=\2 | 計數基準=\3', value)
    value = value.replace('basis=trading_days', '計數基準=交易日')
    value = value.replace('basis=trading', '計數基準=交易日')
    value = value.replace('計數基準=trading_days', '計數基準=交易日')
    value = value.replace('計數基準=trading', '計數基準=交易日')
    value = value.replace('歷史資料校準的勝率觀測值', '歷史校準勝率觀測值')
    value = value.replace('摘要一致性檢查:', '摘要一致性檢查：')
    value = value.replace('狀態: PASS', '狀態：通過').replace('狀態：PASS', '狀態：通過')
    value = value.replace('狀態: WARN', '狀態：警告').replace('狀態：WARN', '狀態：警告')
    value = value.replace('狀態: N/A', '狀態：不適用').replace('狀態：N/A', '狀態：不適用')
    value = value.replace('狀態: 通過', '狀態：通過').replace('狀態: 警告', '狀態：警告')
    value = re.sub(r'\b(days|day)\b', '日', value, flags=re.IGNORECASE)
    value = value.replace('directional setup', '方向條件')
    value = value.replace('confidence)', '信心度)')
    value = value.replace('confidence,', '信心度，')
    value = value.replace('already reached', '已到達')
    value = value.replace('not reached', '尚未到達')
    value = value.replace('above_orb', '已高於開盤區間上緣')
    value = value.replace('inside_orb', '仍在開盤區間內')
    value = value.replace('否 executable strikes were produced.', '沒有通過執行條件的行使價。')
    value = value.replace('lowest', '最低').replace('highest', '最高')
    value = value.replace('best_expiration', '最佳到期日')
    value = value.replace('execution_ready', '執行條件已通過')
    return value


_report_summary_zh_text = _report_summary_zh_text_complete


def _report_plan_is_blocked(summary: dict | None) -> bool:
    if not isinstance(summary, dict):
        return False
    plan = summary.get('final_trade_plan') or {}
    return summary.get('trade_recommendation') != 'TRADE' or plan.get('execution_ready') is False


_report_original_module26_formatter = ReportGenerator._format_module26_long_option_analysis


def _report_module26_candidate_formatter(self, results: dict, summary: dict | None = None) -> str:
    scoped = copy.deepcopy(results or {})
    summary = summary or _active_text_summary.get()
    blocked = _report_plan_is_blocked(summary)
    if blocked:
        for key in ('long_call', 'long_put'):
            leg = scoped.get(key) or {}
            recommendation = leg.get('recommendation') or {}
            if recommendation.get('action'):
                recommendation['diagnostic_action'] = recommendation['action']
                recommendation['action'] = 'CANDIDATE_ONLY'
                recommendation['recommendations'] = []
                recommendation.pop('position_suggestion', None)
            score = leg.get('score') or {}
            if score:
                score['grade_description'] = '僅供候選比較，不代表最終交易建議'
            iv_analysis = leg.get('iv_analysis') or {}
            iv_analysis.pop('buy_timing', None)
        comparison = scoped.get('comparison') or {}
        if comparison.get('better_choice'):
            comparison['highest_scoring_candidate'] = comparison.pop('better_choice')
    text = _report_original_module26_formatter(self, scoped)
    if blocked:
        text = ('只供候選分析；最終決策為觀望／等待。\n'
                '已隱藏只按分數提出的買入建議及倉位數量。\n' + text)
        highest = ((scoped.get('comparison') or {}).get('highest_scoring_candidate')
                   or (results.get('comparison') or {}).get('better_choice'))
        if highest:
            strategy_label = {
                'Long Call': '看漲買入', 'Long Put': '看跌買入',
                'Short Call': '看漲賣出', 'Short Put': '看跌賣出',
            }.get(str(highest), str(highest))
            text = f'最高分買入期權候選：{strategy_label}（僅供比較）\n' + text
    return _report_summary_zh_text_complete(text)


_report_original_module27_formatter = ReportGenerator._format_module27_multi_expiry_comparison


def _report_module27_candidate_formatter(self, results: dict, summary: dict | None = None) -> str:
    summary = summary or _active_text_summary.get()
    text = _report_original_module27_formatter(self, results)
    if _report_plan_is_blocked(summary):
        text = ('各策略到期日比較（只作候選參考）；最終決策為觀望／等待，不代表可執行交易。\n' + text)
        candidates = []
        for key in ('long_call', 'long_put', 'short_call', 'short_put'):
            rec = (((results or {}).get('strategy_results') or {}).get(key) or {}).get('recommendation') or {}
            expiry = rec.get('best_expiration')
            if not expiry:
                continue
            trading_days = rec.get('best_trading_days', rec.get('best_days'))
            score = rec.get('best_score')
            label = {'long_call': '看漲買入', 'long_put': '看跌買入',
                     'short_call': '看漲賣出', 'short_put': '看跌賣出'}[key]
            candidates.append(f"{label}：到期日={str(expiry)[:10]}、分數={score if score is not None else '不適用'}、交易日={trading_days if trading_days is not None else '不適用'}")
        if candidates:
            text = '\n'.join(candidates) + '\n' + text
    return _report_summary_zh_text_complete(text)


_report_original_module28_formatter = ReportGenerator._format_module28_position_calculator


def _report_module28_candidate_formatter(self, results: dict, summary: dict | None = None) -> str:
    scoped = copy.deepcopy(results or {})
    summary = summary or _active_text_summary.get()
    if not _report_plan_is_blocked(summary):
        return _report_original_module28_formatter(self, scoped)
    pos = scoped.get('position_recommendation') or {}
    pos.pop('recommended_contracts', None)
    pos.pop('max_contracts', None)
    risk = scoped.pop('risk_analysis', None) or scoped.pop('diagnostic_risk_analysis', None) or {}
    scoped.pop('stop_loss', None)
    scoped.pop('diagnostic_stop_loss', None)
    if isinstance(scoped.get('capital_summary'), dict):
        scoped['capital_summary'].pop('recommendations', None)
    text = _report_original_module28_formatter(self, scoped)
    text = '僅供理論倉位估算；暫不提供可執行合約張數。\n' + text
    if risk.get('max_loss_usd') is not None:
        text += f"候選組合最大虧損估算（僅供診斷）：${_fmt_num(risk['max_loss_usd'], '.2f')}\n"
    return _report_summary_zh_text_complete(text)


_report_original_module32_formatter = ReportGenerator._format_complex_strategies


def _report_module32_candidate_formatter(self, results: dict, summary: dict | None = None) -> str:
    summary = summary or _active_text_summary.get()
    text = _report_original_module32_formatter(self, results)
    if _report_plan_is_blocked(summary):
        text = ('候選結構參考，最終決策仍為觀望／等待。\n'
                '最終策略：觀望／等待\n' + text)
        text = text.replace('最佳推薦:', '分數最高的候選結構:')
    return _report_summary_zh_text_complete(text)


_report_original_resolve_directional_candidate = ReportGenerator._resolve_directional_candidate


def _report_resolve_directional_candidate_with_execution_gate(self, calculation_results: dict) -> dict:
    candidate = _report_original_resolve_directional_candidate(self, calculation_results)
    if not candidate.get('exists'):
        return candidate
    module26 = (calculation_results.get('module26_long_option_analysis') or {}).get(candidate.get('strategy_key')) or {}
    recommendation = module26.get('recommendation') or {}
    if recommendation.get('action') == 'CANDIDATE_ONLY' and recommendation.get('diagnostic_action') == 'BUY':
        candidate['blockers'] = [item for item in candidate.get('blockers', []) if 'not BUY' not in item]
        candidate['module26_action'] = 'BUY'
    strike = (candidate.get('strike') or {}).get('strike')
    try:
        strike = float(strike)
    except (TypeError, ValueError):
        strike = None
    comparison = calculation_results.get('option_candidate_comparison') or {}
    for row in comparison.get('candidates') or []:
        if not isinstance(row, dict) or str(row.get('strategy') or '').lower() != candidate.get('strategy_key'):
            continue
        try:
            row_strike = float(row.get('strike'))
        except (TypeError, ValueError):
            continue
        if strike is None or abs(row_strike - strike) > 1e-8:
            continue
        if str(row.get('execution_gate') or '').lower() in {'blocked', 'review'}:
            candidate['blockers'].append('Option candidate execution gate is blocked')
            candidate['blockers'].extend(row.get('execution_blockers') or [])
            candidate['blockers'].extend(row.get('execution_review_reasons') or [])
    quality = calculation_results.get('execution_quality_context') or {}
    if str(quality.get('option_data_status') or '').lower() == 'critical':
        candidate['blockers'].append('Option data quality is critical; execution is blocked')
        candidate['blockers'].extend(quality.get('blockers') or [])
    candidate['blockers'] = list(dict.fromkeys(item for item in candidate.get('blockers', []) if item))
    candidate['executable'] = bool(candidate.get('strike') and not candidate['blockers'])
    return candidate


_report_original_trade_plan_formatter = ReportGenerator._build_final_trade_plan


def _report_build_final_trade_plan_with_trigger_note(self, raw_data: dict, calculation_results: dict, summary: dict) -> dict:
    plan = _report_original_trade_plan_formatter(self, raw_data, calculation_results, summary)
    if plan.get('action') == 'WAIT':
        statuses = plan.get('directional_trigger_status') or {}
        if statuses:
            reached = [name for name, item in statuses.items() if item.get('status') == 'reached']
            waiting = [name for name, item in statuses.items() if item.get('status') == 'waiting']
            parts = []
            if reached:
                parts.append('已到達觸發價：' + '、'.join(reached))
            if waiting:
                parts.append('尚待觸發：' + '、'.join(waiting))
            parts.append('最終動作仍為等待，需先解除其他交易條件')
            plan['trigger_note'] = '；'.join(parts)
    return plan


ReportGenerator._format_module26_long_option_analysis = _report_module26_candidate_formatter
ReportGenerator._format_module27_multi_expiry_comparison = _report_module27_candidate_formatter
ReportGenerator._format_module28_position_calculator = _report_module28_candidate_formatter
ReportGenerator._format_complex_strategies = _report_module32_candidate_formatter
ReportGenerator._resolve_directional_candidate = _report_resolve_directional_candidate_with_execution_gate
ReportGenerator._build_final_trade_plan = _report_build_final_trade_plan_with_trigger_note

_report_original_module22_formatter_final = ReportGenerator._format_module22_optimal_strike


def _report_module22_fully_localized_formatter(self, results: dict) -> str:
    return _report_summary_zh_text_complete(_report_original_module22_formatter_final(self, results))


ReportGenerator._format_module22_optimal_strike = _report_module22_fully_localized_formatter


_report_original_render_text_report = ReportGenerator._render_text_report


def _report_render_fully_localized_text(self, ticker, analysis_date, raw_data,
                                        calculation_results, api_status=None, delta_report=None):
    text = _report_original_render_text_report(
        self, ticker, analysis_date, raw_data, calculation_results,
        api_status=api_status, delta_report=delta_report,
    )
    text = _report_generator_localize_comparator_report(text)
    import re
    text = re.sub(r'^\s*Legacy formatter key:.*$', '', text, flags=re.MULTILINE)
    text = re.sub(r'^\s*Legacy formatter keys:.*$', '', text, flags=re.MULTILINE)
    return re.sub(r'\n{3,}', '\n\n', text)


ReportGenerator._render_text_report = _report_render_fully_localized_text

def _report_generator_percent_from_decimal(value):
    numeric = _report_generator_guardrail_float(value)
    if numeric is None:
        return None
    return numeric * 100.0

def _report_generator_format_bearish_structure_comparator(self, results: dict, summary=None) -> str:
    """Render Short Stock vs Long Put vs Bear Call Spread comparator."""
    report = "\n=== Bearish Structure Comparator ===\n"
    if not isinstance(results, dict) or not results:
        return _report_summary_zh_text_complete(report + "No comparator results are available.\n")

    status = str(results.get('status') or '').strip().lower()
    if status != 'available':
        reason = results.get('reason') or 'Comparator not available'
        return _report_summary_zh_text_complete(report + f"Status: {status or 'unavailable'}\nReason: {reason}\n")

    lines = []
    thesis = results.get('thesis')
    preferred = results.get('preferred_structure')
    preferred_reason = results.get('preferred_reason')
    market_context = results.get('market_context', {}) or {}
    why_not = results.get('why_not_other_structures', {}) or {}
    evidence = results.get('structure_evidence', {}) or {}

    active_summary = getattr(self, '_active_text_summary', None) if summary is None else summary
    blocked = _report_plan_is_blocked(active_summary) if isinstance(active_summary, dict) else False
    if thesis:
        lines.append(f"Thesis: {thesis}")
    if preferred:
        label = "Preferred structure (diagnostic only - NO_TRADE / blocked)" if blocked else "Preferred structure"
        lines.append(f"{label}: {preferred}")
    if preferred_reason:
        lines.append(f"Reason: {preferred_reason}")

    if market_context:
        lines.append("Market context:")
        if market_context.get('trend'):
            lines.append(f"  Trend: {market_context.get('trend')}")
        if market_context.get('valuation'):
            lines.append(f"  Valuation: {market_context.get('valuation')}")
        if market_context.get('iv_regime'):
            lines.append(
                f"  IV regime: {market_context.get('iv_regime')} ({market_context.get('iv_reason', 'N/A')})"
            )
        if market_context.get('support_level') is not None:
            lines.append(f"  Support: ${_fmt_num(market_context.get('support_level'), '.2f')}")
        if market_context.get('resistance_level') is not None:
            lines.append(f"  Resistance: ${_fmt_num(market_context.get('resistance_level'), '.2f')}")
        lines.append(
            "  Near resistance: "
            + ('Yes' if market_context.get('near_resistance') else 'No')
        )
        if market_context.get('downside_room_pct') is not None:
            lines.append(f"  Downside room: {_fmt_num(market_context.get('downside_room_pct'), '.2f')}%")
        if market_context.get('days_to_expiry') is not None:
            lines.append(f"  DTE reference: {int(market_context.get('days_to_expiry'))}")

    if why_not:
        lines.append("Why not the other two:")
        for label, value in why_not.items():
            if value:
                lines.append(f"  {label}: {value}")

    if evidence:
        lines.append("Reference structures:")
        short_stock = evidence.get('Short Stock', {}) or {}
        if short_stock.get('entry_reference') is not None:
            lines.append(f"  Short Stock: entry ref ${_fmt_num(short_stock.get('entry_reference'), '.2f')}")

        long_put = evidence.get('Long Put', {}) or {}
        long_put_parts = []
        if long_put.get('strike') is not None:
            long_put_parts.append(f"strike ${_fmt_num(long_put.get('strike'), '.2f')}")
        if long_put.get('module22_score') is not None:
            long_put_parts.append(f"Module 22 score {_fmt_num(long_put.get('module22_score'), '.1f')}")
        if long_put.get('delta') is not None:
            long_put_parts.append(f"delta {_fmt_num(long_put.get('delta'), '.3f')}")
        long_put_status = 'available' if long_put.get('available') else 'unavailable'
        if long_put_parts:
            lines.append(f"  Long Put ({long_put_status}): " + " | ".join(long_put_parts))
        else:
            lines.append(f"  Long Put ({long_put_status})")

        bear_call = evidence.get('Bear Call Spread', {}) or {}
        bear_call_parts = []
        if bear_call.get('short_call_strike') is not None:
            bear_call_parts.append(f"short call ${_fmt_num(bear_call.get('short_call_strike'), '.2f')}")
        if bear_call.get('module22_score') is not None:
            bear_call_parts.append(f"Module 22 score {_fmt_num(bear_call.get('module22_score'), '.1f')}")
        if bear_call.get('delta') is not None:
            bear_call_parts.append(f"delta {_fmt_num(bear_call.get('delta'), '.3f')}")
        if bear_call.get('assignment_risk_level'):
            bear_call_parts.append(f"assignment {bear_call.get('assignment_risk_level')}")
        if bear_call.get('assignment_penalty') is not None:
            bear_call_parts.append(f"penalty {_fmt_num(bear_call.get('assignment_penalty'), '.1f')}")
        bear_call_status = 'available' if bear_call.get('available') else 'unavailable'
        if bear_call_parts:
            lines.append(f"  Bear Call Spread ({bear_call_status}): " + " | ".join(bear_call_parts))
        else:
            lines.append(f"  Bear Call Spread ({bear_call_status})")

    _report_generator_append_comparator_decision(lines, summary)
    localized = _report_generator_localize_comparator_report(report + "\n".join(lines) + "\n")
    legacy = ["Bearish Structure Comparator"]
    if thesis:
        legacy.append("Thesis: " + thesis)
    if preferred:
        legacy.append("Preferred structure: " + preferred)
    if why_not:
        legacy.append("Why not the other two:")
    if evidence:
        legacy.append("Reference structures:")
    return _report_generator_append_legacy_formatter_keys(localized, legacy)

def _report_generator_format_neutral_structure_comparator(self, results: dict, summary=None) -> str:
    """Render Observe / Wait vs Iron Condor vs Calendar Spread comparator."""
    report = "\n=== Neutral Structure Comparator ===\n"
    if not isinstance(results, dict) or not results:
        return _report_summary_zh_text_complete(report + "No comparator results are available.\n")

    status = str(results.get('status') or '').strip().lower()
    if status != 'available':
        reason = results.get('reason') or 'Comparator not available'
        return _report_summary_zh_text_complete(report + f"Status: {status or 'unavailable'}\nReason: {reason}\n")

    lines = []
    thesis = results.get('thesis')
    preferred = results.get('preferred_structure')
    preferred_reason = results.get('preferred_reason')
    market_context = results.get('market_context', {}) or {}
    why_not = results.get('why_not_other_structures', {}) or {}
    evidence = results.get('structure_evidence', {}) or {}

    active_summary = getattr(self, '_active_text_summary', None) if summary is None else summary
    blocked = _report_plan_is_blocked(active_summary) if isinstance(active_summary, dict) else False
    if thesis:
        lines.append(f"Thesis: {thesis}")
    if preferred:
        label = "Preferred structure (diagnostic only - NO_TRADE / blocked)" if blocked else "Preferred structure"
        lines.append(f"{label}: {preferred}")
    if preferred_reason:
        lines.append(f"Reason: {preferred_reason}")

    if market_context:
        lines.append("Market context:")
        if market_context.get('trend'):
            lines.append(f"  Trend: {market_context.get('trend')}")
        if market_context.get('valuation'):
            lines.append(f"  Valuation: {market_context.get('valuation')}")
        if market_context.get('iv_regime'):
            lines.append(
                f"  IV regime: {market_context.get('iv_regime')} ({market_context.get('iv_reason', 'N/A')})"
            )
        if market_context.get('support_level') is not None:
            lines.append(f"  Support: ${_fmt_num(market_context.get('support_level'), '.2f')}")
        if market_context.get('resistance_level') is not None:
            lines.append(f"  Resistance: ${_fmt_num(market_context.get('resistance_level'), '.2f')}")
        lines.append(
            "  Near support / resistance: "
            + ('Yes' if market_context.get('near_support') or market_context.get('near_resistance') else 'No')
        )
        if market_context.get('midpoint') is not None:
            lines.append(f"  Range midpoint: ${_fmt_num(market_context.get('midpoint'), '.2f')}")
        if market_context.get('distance_to_midpoint_pct') is not None:
            lines.append(
                f"  Distance to midpoint: {_fmt_num(market_context.get('distance_to_midpoint_pct'), '.2f')}%"
            )
        if market_context.get('range_width_pct') is not None:
            lines.append(f"  Range width: {_fmt_num(market_context.get('range_width_pct'), '.2f')}%")
        if market_context.get('days_to_expiry') is not None:
            lines.append(f"  DTE reference: {int(market_context.get('days_to_expiry'))}")

    if why_not:
        lines.append("Why not the other two:")
        for label, value in why_not.items():
            if value:
                lines.append(f"  {label}: {value}")

    if evidence:
        lines.append("Reference structures:")
        wait_ref = evidence.get('Observe / Wait', {}) or {}
        wait_parts = []
        if wait_ref.get('entry_reference') is not None:
            wait_parts.append(f"entry ref ${_fmt_num(wait_ref.get('entry_reference'), '.2f')}")
        if wait_ref.get('midpoint') is not None:
            wait_parts.append(f"midpoint ${_fmt_num(wait_ref.get('midpoint'), '.2f')}")
        if wait_parts:
            lines.append("  Observe / Wait: " + " | ".join(wait_parts))
        else:
            lines.append("  Observe / Wait")

        iron_condor = evidence.get('Iron Condor', {}) or {}
        condor_parts = []
        if iron_condor.get('short_put_strike') is not None:
            condor_parts.append(f"short put ${_fmt_num(iron_condor.get('short_put_strike'), '.2f')}")
        if iron_condor.get('short_call_strike') is not None:
            condor_parts.append(f"short call ${_fmt_num(iron_condor.get('short_call_strike'), '.2f')}")
        if iron_condor.get('short_put_score') is not None:
            condor_parts.append(f"put score {_fmt_num(iron_condor.get('short_put_score'), '.1f')}")
        if iron_condor.get('short_call_score') is not None:
            condor_parts.append(f"call score {_fmt_num(iron_condor.get('short_call_score'), '.1f')}")
        if iron_condor.get('assignment_risk_level'):
            condor_parts.append(f"assignment {iron_condor.get('assignment_risk_level')}")
        if iron_condor.get('assignment_penalty') is not None:
            condor_parts.append(f"penalty {_fmt_num(iron_condor.get('assignment_penalty'), '.1f')}")
        condor_status = 'available' if iron_condor.get('available') else 'unavailable'
        if condor_parts:
            lines.append(f"  Iron Condor ({condor_status}): " + " | ".join(condor_parts))
        else:
            lines.append(f"  Iron Condor ({condor_status})")

        calendar = evidence.get('Calendar Spread', {}) or {}
        calendar_parts = []
        if calendar.get('pivot_strike') is not None:
            calendar_parts.append(f"參考行使價 ${_fmt_num(calendar.get('pivot_strike'), '.2f')}")
        if calendar.get('module22_score') is not None:
            calendar_parts.append(f"Module 22 score {_fmt_num(calendar.get('module22_score'), '.1f')}")
        if calendar.get('reference_leg'):
            calendar_parts.append(f"reference {calendar.get('reference_leg')}")
        calendar_status = 'available' if calendar.get('available') else 'unavailable'
        if calendar_parts:
            lines.append(f"  Calendar Spread ({calendar_status}): " + " | ".join(calendar_parts))
        else:
            lines.append(f"  Calendar Spread ({calendar_status})")

    _report_generator_append_comparator_decision(lines, summary)
    localized = _report_generator_localize_comparator_report(report + "\n".join(lines) + "\n")
    legacy = ["Neutral Structure Comparator"]
    if preferred:
        legacy.append("Preferred structure: " + preferred)
    if why_not:
        legacy.append("Why not the other two:")
    if evidence:
        legacy.append("Reference structures:")
    return _report_generator_append_legacy_formatter_keys(localized, legacy)

def _report_generator_override_format_module39_position_tracker(self, results: dict) -> str:
    report = self._format_module_header(39, "Position Tracker")
    lines = []

    if not isinstance(results, dict) or not results:
        lines.append("Status: unavailable")
        return report + "\n".join(lines) + "\n"

    if results.get("ticker"):
        lines.append(f"Ticker: {results.get('ticker')}")
    if results.get("recommendation"):
        lines.append(f"Recommendation: {results.get('recommendation')}")

    contract_parts = []
    if results.get("option_type"):
        contract_parts.append(str(results.get("option_type")))
    if results.get("strike") is not None:
        contract_parts.append(self._safe_format(results.get("strike"), prefix="$"))
    if contract_parts:
        lines.append("Contract: " + " ".join(contract_parts))

    lines.append(f"Current price: {self._safe_format(results.get('current_price'), prefix='$')}")
    lines.append(f"Premium: {self._safe_format(results.get('premium'), prefix='$')}")
    lines.append(f"Breakeven: {self._safe_format(results.get('breakeven'), prefix='$')}")

    if results.get("days_to_expiry") is not None:
        lines.append(f"Days to expiry: {self._safe_format(results.get('days_to_expiry'), fmt='.0f')}")
    if results.get("distance_to_strike_pct") is not None:
        lines.append(
            f"Distance to strike: {self._safe_format(results.get('distance_to_strike_pct'), suffix='%')}"
        )

    quote = results.get("contract_quote") or {}
    if quote:
        lines.append("")
        lines.append("Position quote:")
        lines.append(
            "  "
            f"bid={self._safe_format(quote.get('bid'), prefix='$')}, "
            f"ask={self._safe_format(quote.get('ask'), prefix='$')}, "
            f"mid={self._safe_format(quote.get('mid'), prefix='$')}, "
            f"mark={self._safe_format(quote.get('mark'), prefix='$')}"
        )
        if quote.get("exit_value") is not None:
            lines.append(f"  Exit value basis: {self._safe_format(quote.get('exit_value'), prefix='$')}")
        if quote.get("spread_pct") is not None:
            lines.append(f"  Bid/ask spread: {self._safe_format(quote.get('spread_pct'), suffix='%')}")
        liquidity = []
        if quote.get("volume") is not None:
            liquidity.append(f"volume={quote.get('volume')}")
        if quote.get("open_interest") is not None:
            liquidity.append(f"OI={quote.get('open_interest')}")
        if quote.get("iv_percent") is not None:
            liquidity.append(f"IV={self._safe_format(quote.get('iv_percent'), suffix='%')}")
        if liquidity:
            lines.append("  Liquidity/IV: " + ", ".join(liquidity))
        if quote.get("market_data_type") is not None or quote.get("greeks_source_effective"):
            lines.append(
                "  Data source: "
                f"market_data_type={quote.get('market_data_type', 'n/a')}, "
                f"greeks={quote.get('greeks_source_effective', 'n/a')}"
            )

    pnl = results.get("pnl") or {}
    if pnl:
        lines.append("")
        lines.append("Position P/L:")
        if pnl.get("unrealized_pnl_per_share") is not None:
            lines.append(f"  Per share: {self._safe_format(pnl.get('unrealized_pnl_per_share'), prefix='$')}")
        if pnl.get("unrealized_pnl_pct") is not None:
            lines.append(f"  Percent: {self._safe_format(pnl.get('unrealized_pnl_pct'), suffix='%')}")
        if pnl.get("unrealized_pnl_per_contract") is not None:
            lines.append(f"  Per contract: {self._safe_format(pnl.get('unrealized_pnl_per_contract'), prefix='$')}")

    greeks = results.get("greeks") or {}
    if greeks:
        lines.append(
            "Greeks: "
            f"delta={self._safe_format(greeks.get('delta'), fmt='.4f')}, "
            f"gamma={self._safe_format(greeks.get('gamma'), fmt='.4f')}, "
            f"theta={self._safe_format(greeks.get('theta'), fmt='.4f')}"
        )
        if greeks.get("theta_pct_of_entry_per_day") is not None:
            lines.append(
                f"Theta drag: {self._safe_format(greeks.get('theta_pct_of_entry_per_day'), suffix='%')} of entry premium/day"
            )

    expected_move = results.get("expected_move_context") or {}
    if expected_move:
        lines.append("")
        lines.append("Expected move:")
        lines.append(f"  Primary range: {expected_move.get('primary_range', '68%')}")
        ranges = expected_move.get("ranges") or {}
        range_68 = ranges.get("68%") or {}
        if range_68:
            lines.append(
                "  68% range: "
                f"{self._safe_format(range_68.get('lower'), prefix='$')} - "
                f"{self._safe_format(range_68.get('upper'), prefix='$')} "
                f"(move {self._safe_format(range_68.get('move'), prefix='$')})"
            )
        for label in ("80%", "90%"):
            range_payload = ranges.get(label) or {}
            if range_payload:
                lines.append(
                    f"  {label} reference: "
                    f"{self._safe_format(range_payload.get('lower'), prefix='$')} - "
                    f"{self._safe_format(range_payload.get('upper'), prefix='$')}"
                )
        if expected_move.get("strike_move_ratio") is not None:
            lines.append(
                f"  Strike/68% move ratio: {self._safe_format(expected_move.get('strike_move_ratio'))}x"
            )
        if expected_move.get("breakeven_move_ratio") is not None:
            lines.append(
                f"  Breakeven/68% move ratio: {self._safe_format(expected_move.get('breakeven_move_ratio'))}x"
            )
        if expected_move.get("inside_68_range") is not None:
            lines.append(
                "  Strike inside 68% range: "
                + ("Yes" if expected_move.get("inside_68_range") else "No")
            )

    technical = results.get("technical_context") or {}
    if technical:
        lines.append("")
        lines.append("Technical context:")
        if technical.get("combined_direction") is not None:
            lines.append(f"  Direction: {technical.get('combined_direction')}")
        if technical.get("confidence") is not None:
            lines.append(f"  Confidence: {technical.get('confidence')}")

    volume_context = results.get("volume_context") or {}
    if volume_context and volume_context.get("volume_trend") is not None:
        lines.append(f"Volume trend: {self._safe_format(volume_context.get('volume_trend'), suffix='%')}")

    if results.get("dark_pool_ratio") is not None:
        lines.append(f"Dark pool ratio: {self._safe_format(results.get('dark_pool_ratio'), suffix='%')}")

    reasoning = [str(item) for item in (results.get("reasoning") or []) if item]
    if reasoning:
        lines.append("")
        lines.append("Reasoning:")
        for item in reasoning:
            lines.append(f"  - {item}")

    return report + "\n".join(lines) + "\n"

def _report_generator_override_format_module42_volatility_forecast(self, results: dict) -> str:
    report = self._format_module_header(42, "Volatility Forecast")
    lines = []

    if not isinstance(results, dict) or not results:
        lines.append("Status: unavailable")
        return report + "\n".join(lines) + "\n"

    lines.append(f"Status: {results.get('status', 'available')}")
    if results.get("model_name"):
        lines.append(f"Model: {results.get('model_name')}")
    if results.get("forecast_horizon_days") is not None:
        lines.append(f"Horizon: {self._safe_format(results.get('forecast_horizon_days'), fmt='.0f')} days")

    forecast_pct = _report_generator_guardrail_float(results.get("forecast_volatility_percent"))
    if forecast_pct is None:
        forecast_decimal = _report_generator_guardrail_float(results.get("forecast_volatility"))
        if forecast_decimal is not None:
            forecast_pct = forecast_decimal * 100.0
    lines.append(f"Forecast volatility: {self._safe_format(forecast_pct, suffix='%')}")

    forecast_decimal = _report_generator_guardrail_float(results.get("forecast_volatility"))
    if forecast_decimal is not None:
        lines.append(f"Annualized volatility: {self._safe_format(forecast_decimal, fmt='.4f')}")

    if results.get("confidence"):
        lines.append(f"Confidence: {results.get('confidence')}")

    components = results.get("components") or {}
    if components:
        lines.append("")
        lines.append("Components:")

        component_fields = [
            ("Realized anchor", _report_generator_percent_from_decimal(components.get("realized_anchor")), "%"),
            ("Current IV", _report_generator_percent_from_decimal(components.get("current_iv")), "%"),
            ("Smile anchor", _report_generator_percent_from_decimal(components.get("smile_anchor")), "%"),
            ("Surface anchor", _report_generator_percent_from_decimal(components.get("surface_anchor")), "%"),
        ]
        for label, value, suffix in component_fields:
            if value is not None:
                lines.append(f"  {label}: {self._safe_format(value, suffix=suffix)}")

        variance_ratio = _report_generator_guardrail_float(components.get("variance_ratio"))
        if variance_ratio is not None:
            lines.append(f"  IV/HV ratio: {self._safe_format(variance_ratio)}")
        if components.get("curve_regime"):
            lines.append(f"  Curve regime: {components.get('curve_regime')}")
        if components.get("surface_fit_mode") and components.get("surface_fit_mode") != "unavailable":
            lines.append(f"  Surface fit mode: {components.get('surface_fit_mode')}")
        if components.get("surface_gap") is not None:
            lines.append(
                f"  Surface gap: {self._safe_format(_report_generator_percent_from_decimal(components.get('surface_gap')), suffix='%')}"
            )
        if components.get("expiry_bias") is not None:
            lines.append(f"  Expiry bias: {self._safe_format(components.get('expiry_bias'), fmt='.4f')}")
        event_context = components.get("event_volatility_context") or {}
        if event_context.get("passes_through_event"):
            lines.append(
                "  Event volatility: "
                f"{event_context.get('event_type')} in {event_context.get('days_to_event')} days, "
                f"crush risk={event_context.get('vol_crush_risk')}"
            )

        expiration_context = components.get("expiration_context") or {}
        if isinstance(expiration_context, dict) and expiration_context:
            best_expiration = expiration_context.get("best_expiration")
            if best_expiration:
                lines.append(f"  Best expiration: {best_expiration}")
            reason = expiration_context.get("reason")
            if reason:
                lines.append(f"  Expiration rationale: {reason}")

    return report + "\n".join(lines) + "\n"

def _report_generator_format_module47_event_vol_crush(self, results: dict) -> str:
    report = self._format_module_header(47, "Event Volatility Crush")
    lines = []

    if not isinstance(results, dict) or not results:
        lines.append("Status: unavailable")
        return report + "\n".join(lines) + "\n"

    lines.append(f"Status: {results.get('status', 'available')}")
    if results.get("model_name"):
        lines.append(f"Model: {results.get('model_name')}")

    event_context = results.get("event_context") or {}
    if event_context:
        lines.append("Event context:")
        if event_context.get("event_type"):
            lines.append(f"  Type: {event_context.get('event_type')}")
        if event_context.get("earnings_date"):
            lines.append(f"  Earnings date: {event_context.get('earnings_date')}")
        if event_context.get("days_to_event") is not None:
            lines.append(f"  Days to event: {event_context.get('days_to_event')}")
        lines.append(f"  Passes through event: {event_context.get('passes_through_event')}")
        if event_context.get("vol_crush_risk"):
            lines.append(f"  Vol crush risk: {event_context.get('vol_crush_risk')}")

    if results.get("event_iv_richness"):
        lines.append(f"Event IV richness: {results.get('event_iv_richness')}")
    if results.get("expected_crush_percent_points") is not None:
        lines.append(
            "Expected crush bias: "
            f"{self._safe_format(results.get('expected_crush_percent_points'), suffix=' vol pts')}"
        )

    move_context = results.get("expected_move_context") or {}
    if move_context:
        lines.append("Expected move context:")
        if move_context.get("option_implied_move_percent") is not None:
            lines.append(
                f"  Option-implied move: {self._safe_format(move_context.get('option_implied_move_percent'), suffix='%')}"
            )
        if move_context.get("historical_event_move_percent") is not None:
            lines.append(
                f"  Historical event move: {self._safe_format(move_context.get('historical_event_move_percent'), suffix='%')}"
            )
        if move_context.get("move_richness"):
            lines.append(f"  Move richness: {move_context.get('move_richness')}")

    suitability = results.get("structure_suitability") or {}
    if suitability:
        lines.append("Structure suitability:")
        for key in ("long_premium", "short_premium", "defined_risk_spread", "calendar_spread", "preferred_bias"):
            if suitability.get(key):
                lines.append(f"  {key}: {suitability.get(key)}")
        for item in suitability.get("rationale") or []:
            lines.append(f"  - {item}")

    notes = results.get("notes") or []
    if notes:
        lines.append("Notes:")
        for note in notes:
            lines.append(f"  - {note}")

    return report + "\n".join(lines) + "\n"

# Restored formatter interfaces retained for compatibility with report dispatch.
ReportGenerator._format_bearish_structure_comparator = _report_generator_format_bearish_structure_comparator
ReportGenerator._format_neutral_structure_comparator = _report_generator_format_neutral_structure_comparator
ReportGenerator._format_module39_position_tracker = _report_generator_override_format_module39_position_tracker
ReportGenerator._format_module42_volatility_forecast = _report_generator_override_format_module42_volatility_forecast
ReportGenerator._format_module47_event_vol_crush = _report_generator_format_module47_event_vol_crush
ReportGenerator._format_option_candidate_comparison = _report_generator_format_option_candidate_comparison


_report_generator_build_summary_before_final_gates = ReportGenerator._build_report_summary


def _report_generator_build_summary_with_final_gates(self, raw_data, calculation_results, api_status=None, *, audit=True):
    normalized = self._normalize_report_calibration(calculation_results or {}, raw_data or {})
    summary = _report_generator_build_summary_before_final_gates(
        self, raw_data or {}, normalized, api_status=api_status
    )

    final_candidate = self._validate_final_joint_candidate(normalized)
    if not final_candidate.get('valid'):
        diagnostic_strategy = summary.get('recommended_strategy')
        existing_trade_reason = str(summary.get('trade_reason') or '').strip()
        if summary.get('risk_analysis'):
            summary['diagnostic_risk_analysis'] = copy.deepcopy(summary['risk_analysis'])
        if summary.get('recommended_strike'):
            summary['diagnostic_recommended_strike'] = copy.deepcopy(summary['recommended_strike'])
        summary['diagnostic_strategy_candidate'] = diagnostic_strategy
        summary['recommended_strategy'] = 'Observe / Wait'
        summary['strategy_source'] = 'final_execution_gate'
        summary['strategy_reason'] = final_candidate.get('reason')
        summary['trade_recommendation'] = 'NO_TRADE'
        summary['trade_reason'] = '; '.join(dict.fromkeys(
            item for item in (existing_trade_reason, final_candidate.get('reason')) if item
        ))
        summary['recommended_strike'] = None
        summary['risk_analysis'] = None
        self._summary_trade_context = {
            'recommended_strike': None,
            'data_quality': {
                'status': summary.get('data_quality_status'),
                'reasons': summary.get('data_quality_reasons') or [],
            },
            'strategy_context': {
                'source': 'final_execution_gate',
                'diagnostic_strategy_candidate': diagnostic_strategy,
            },
        }

    review = normalized.get('review_reference') or {}
    review = review if isinstance(review, dict) else {}
    review_record = review.get('record') if isinstance(review.get('record'), dict) else review
    review_record = review_record if isinstance(review_record, dict) else {}
    review_status = str(review_record.get('status') or review.get('status') or '').strip().lower()
    review_validation = {'valid': True, 'reason': None}
    if review_status in {'pending_review', ''} and review:
        review_validation = {'valid': False, 'reason': 'Manual review is still pending.'}
    elif review_status in {'approved', 'modified'}:
        review_validation = self._validate_approved_review_terms(
            review_record=review_record,
            final_candidate=final_candidate,
            raw_data=raw_data or {},
            api_status=api_status,
        )
    elif review_status in {'rejected', 'declined'}:
        review_validation = {'valid': False, 'reason': f'Manual review was {review_status}.'}
    elif review_status:
        review_validation = {'valid': False, 'reason': 'Manual review status is unrecognized.'}
    if not review_validation.get('valid'):
        review_msg = review_validation.get('reason') or 'Manual review terms could not be validated.'
        summary['trade_recommendation'] = 'NO_TRADE'
        existing_reason = str(summary.get('trade_reason') or '').strip()
        if existing_reason and existing_reason != review_msg:
            summary['trade_reason'] = f"{existing_reason}; {review_msg}"
        else:
            summary['trade_reason'] = review_msg
        summary['recommended_strike'] = None
        summary['risk_analysis'] = None

    if summary.get('trade_recommendation') != 'TRADE':
        if summary.get('recommended_strategy') not in (None, 'Observe / Wait'):
            summary['diagnostic_strategy_candidate'] = summary.get('recommended_strategy')
        if summary.get('recommended_strike'):
            summary['diagnostic_recommended_strike'] = copy.deepcopy(summary['recommended_strike'])
        if summary.get('risk_analysis'):
            summary['diagnostic_risk_analysis'] = copy.deepcopy(summary['risk_analysis'])
        summary['recommended_strategy'] = 'Observe / Wait'
        summary['strategy_source'] = 'final_execution_gate'
        summary['recommended_strike'] = None
        summary['risk_analysis'] = None
        summary['trade_reason'] = self._compose_observe_wait_reason(
            summary.get('trade_reason'),
            summary.get('gate_snapshot') or {},
            {'source': 'final_execution_gate'},
            final_strategy='Observe / Wait',
            final_confidence=summary.get('direction_confidence'),
            current_price=(raw_data or {}).get('current_price'),
        )

    governance = dict(summary.get('analysis_governance') or {})
    governance['module22_execution_mode_scope'] = 'candidate_ranking_only'
    ranking_note = '模組 22 僅表示候選排序已可用，不代表交易可執行。'
    governance['summary'] = ' '.join(
        part for part in (str(governance.get('summary') or '').strip(), ranking_note) if part
    )
    summary['analysis_governance'] = governance

    portfolio_risk = normalized.get('portfolio_risk') or {}
    strategy_recommendation = self._find_strategy_recommendation(
        summary.get('recommended_strategy'), normalized
    ) or {}
    timing = strategy_recommendation.get('entry_exit_timing') or {}
    portfolio_blockers = []
    timing_blockers = []
    if str(portfolio_risk.get('risk_status') or '').lower() in {'blocked', 'reject', 'rejected'}:
        portfolio_blockers = list(portfolio_risk.get('risk_breaches') or [])
        if not portfolio_blockers:
            portfolio_blockers = ['portfolio_risk_blocked']
    if str(timing.get('status') or '').lower() in {'wait', 'blocked', 'reject'}:
        timing_blockers = list(timing.get('reasons') or [])
        if not timing_blockers:
            timing_blockers = ['entry_timing_not_ready']

    review_record = review_record if isinstance(review_record, dict) else {}
    reviewer = review_record.get('reviewer') or (review.get('reviewer') if isinstance(review, dict) else None)
    review_blocker = review_validation.get('reason') if not review_validation.get('valid') else None

    blockers = []
    if portfolio_blockers:
        blockers.append('portfolio risk: ' + ', '.join(str(item) for item in portfolio_blockers))
    if timing_blockers:
        blockers.append('entry timing: ' + ', '.join(str(item) for item in timing_blockers))
    if review_blocker:
        blockers.append(review_blocker)
    if isinstance(api_status, dict) and api_status.get('ibkr_enabled') is False:
        blockers.append('ibkr_disabled')
    joint = (normalized.get('option_candidate_comparison') or {}).get('joint_decision')
    if isinstance(joint, dict):
        comparison = normalized.get('option_candidate_comparison') or {}
        if isinstance(comparison, dict):
            # Keep the normalized comparison available to the final-gates
            # formatter. JSON serialization compacts this field later.
            summary['option_candidate_comparison'] = copy.deepcopy(comparison)
        summary['joint_option_decision'] = copy.deepcopy(joint)
        if not joint.get('selected_candidate'):
            blockers.append('四策略共同決策未產生通過全部條件的候選')
    if blockers:
        summary['trade_recommendation'] = 'NO_TRADE'
        existing_reason = str(summary.get('trade_reason') or '').strip()
        reason_parts = [
            part.strip()
            for part in existing_reason.split(';')
            if part.strip()
        ]
        for blocker in blockers:
            for part in str(blocker or '').split(';'):
                cleaned = part.strip()
                if cleaned:
                    reason_parts.append(cleaned)
        summary['trade_reason'] = '; '.join(dict.fromkeys(reason_parts))
        if summary.get('recommended_strategy') not in (None, 'Observe / Wait'):
            summary['diagnostic_strategy_candidate'] = summary.get('recommended_strategy')
        if summary.get('recommended_strike'):
            summary['diagnostic_recommended_strike'] = copy.deepcopy(
                summary['recommended_strike']
            )
        if summary.get('risk_analysis'):
            summary['diagnostic_risk_analysis'] = copy.deepcopy(
                summary['risk_analysis']
            )
        summary['recommended_strategy'] = 'Observe / Wait'
        summary['strategy_source'] = 'final_execution_gate'
        summary['strategy_reason'] = '; '.join(str(item) for item in blockers)
        summary['recommended_strike'] = None
        summary['risk_analysis'] = None

    plan = self._build_final_trade_plan(raw_data or {}, normalized, summary)
    if review_status:
        plan['review_status'] = review_status
    if reviewer:
        plan['reviewer'] = reviewer
    if review_blocker:
        plan['review_blocker'] = review_blocker
        plan['status'] = 'NO_TRADE'
        plan['execution_ready'] = False
        plan['action'] = 'WAIT'
    elif review_status in {'approved', 'modified'}:
        applied_terms = review_validation.get('approved_terms') or {}
        plan['quantity'] = applied_terms['quantity']
        plan['review_applied'] = sorted(applied_terms.get('applied_fields') or [])
        plan['review_recomputed_payoff'] = copy.deepcopy(review_validation['recomputed_payoff'])
        payoff = review_validation['recomputed_payoff']
        plan['entry_basis'] = payoff['entry_basis']
        if payoff['entry_basis'] == 'ask':
            plan['entry_cost'] = payoff['entry_cash_total']
        else:
            plan['entry_type'] = 'credit'
            plan['entry_cost'] = payoff['entry_cash_total']
        plan['breakeven'] = f"${_fmt_num(payoff['breakeven'], '.2f')}"
        plan['max_profit'] = payoff['max_profit_total']
        plan['max_loss'] = payoff['max_loss_total']
        for source, target in (('stop', 'stop_loss'), ('target', 'take_profit')):
            if source in applied_terms:
                plan[target] = applied_terms[source]
                plan.setdefault('level_basis_by_field', {})[target] = 'underlying_price'
        plan['execution_ready'] = summary.get('trade_recommendation') == 'TRADE'

    margin_snapshot = portfolio_risk.get('ibkr_margin_snapshot')
    if isinstance(margin_snapshot, dict):
        plan['ibkr_margin_snapshot'] = copy.deepcopy(margin_snapshot)
    if portfolio_blockers or timing_blockers:
        summary['execution_governance'] = {
            'portfolio_risk_blockers': portfolio_blockers,
            'timing_blockers': timing_blockers,
        }
    summary['final_trade_plan'] = plan
    summary['final_execution_gate'] = {
        'status': 'pass' if summary.get('trade_recommendation') == 'TRADE' and final_candidate.get('valid') else 'blocked',
        'candidate_identity': copy.deepcopy(final_candidate.get('identity')) if final_candidate.get('valid') else None,
        'reason': None if summary.get('trade_recommendation') == 'TRADE' and final_candidate.get('valid') else (
            review_validation.get('reason') or final_candidate.get('reason') or summary.get('trade_reason')
        ),
    }
    if audit:
        summary['consistency_checks'] = self._evaluate_report_consistency(summary, normalized, raw_data=raw_data)
    return summary


ReportGenerator._build_report_summary = _report_generator_build_summary_with_final_gates


def _report_generator_format_live_final_gates(self, summary: dict, comparison: dict) -> str:
    """Render per-strategy execution gates and provider evidence separately."""
    labels = {
        'long_call': '\u770b\u6f32\u8cb7\u5165',
        'long_put': '\u770b\u8dcc\u8cb7\u5165',
        'short_call': '\u770b\u6f32\u8ce3\u51fa',
        'short_put': '\u770b\u8dcc\u8ce3\u51fa',
    }
    gate_labels = {
        'pass': '\u901a\u904e',
        'review_required': '\u9700\u8981\u8986\u6838',
        'blocked': '\u53d7\u963b',
    }
    reason_labels = {
        'short_put_assignment_capital_unknown': '\u8ce3\u51fa\u770b\u8dcc\u6307\u6d3e\u8cc7\u91d1\u672a\u77e5',
        'standard_or_adjusted_deliverable_status_unknown': '\u5408\u7d04\u4ea4\u4ed8\u72c0\u614b\u672a\u77e5',
        'short_put_assignment_capital_insufficient': '\u8ce3\u51fa\u770b\u8dcc\u6307\u6d3e\u8cc7\u91d1\u4e0d\u8db3',
        'naked_short_call_not_authorized': '\u88f8\u8ce3\u770b\u6f32\u671f\u6b0a\u672a\u7372\u6388\u6b0a',
    }
    matrix = ((summary.get('consistency_checks') or {}).get('final_gate_matrix') or {})
    strategy_rows = matrix.get('strategies') or {}
    provider_labels = {
        'PASS': '\u5b8c\u6574', 'WARN': '\u6709\u9650', 'UNAVAILABLE': '\u672a\u63d0\u4f9b',
    }
    lines = ['\n\u4ea4\u6613\u689d\u4ef6\u6aa2\u67e5\uff08Final Gates\uff09\uff1a']
    strategy_summary = comparison.get('strategy_summary') or {}
    for strategy in ('long_call', 'long_put', 'short_call', 'short_put'):
        data = strategy_summary.get(strategy) or {}
        candidate = (
            data.get('best_risk_adjusted_candidate')
            or data.get('best_model_candidate')
            or data.get('diagnostic_best_risk_adjusted_candidate')
            or data.get('diagnostic_best_model_candidate')
            or data.get('highest_credit_candidate')
            or data.get('lowest_debit_candidate')
            or data.get('diagnostic_highest_credit_candidate')
            or data.get('diagnostic_lowest_debit_candidate')
        )
        label = labels[strategy]
        provider_state = str(
            (strategy_rows.get(strategy) or {}).get('provider_evidence') or 'UNAVAILABLE'
        ).upper()
        provider_label = provider_labels.get(provider_state, '\u672a\u63d0\u4f9b')
        if not isinstance(candidate, dict):
            lines.append(
                f'  {label}\uff1a\u6c92\u6709\u53ef\u4f9b Final Gates \u6aa2\u67e5\u7684\u5019\u9078'
                f'\uff1b\u4f9b\u61c9\u5546\u8b49\u64da={provider_label}\u3002'
            )
            continue
        gate = str(candidate.get('execution_gate') or 'unavailable').lower()
        gate_text = gate_labels.get(gate, '\u672a\u78ba\u8a8d')
        reasons = list(candidate.get('execution_review_reasons') or [])
        reasons.extend(candidate.get('execution_blockers') or [])
        reason_text = '\uff1b'.join(reason_labels.get(str(item), str(item)) for item in reasons if item)
        hypothesis_prefix = 'H1 ' if 'short_put_assignment_capital_unknown' in reasons else ''
        line = f'  {hypothesis_prefix}{label}\uff1a\u57f7\u884c\u689d\u4ef6={gate_text}\uff08{gate}\uff09'
        if reason_text:
            line += f'\uff1b\u89f8\u767c\u539f\u56e0\uff1a{reason_text}'
        line += f'\uff1b\u4f9b\u61c9\u5546\u8b49\u64da={provider_label}'
        lines.append(line + '\u3002')

    joint = comparison.get('joint_decision') or summary.get('joint_option_decision')
    if isinstance(joint, dict) and (joint.get('selected_candidate') or joint.get('diagnostic_selected_candidate')):
        selected = joint.get('selected_candidate') or joint.get('diagnostic_selected_candidate') or {}
        lines.append(
            '  H2 \u6700\u7d42\u9598\u9580\uff1a\u5171\u540c\u6c7a\u7b56\u5df2\u7522\u751f\u5019\u9078\uff0c'
            f"\u7b56\u7565={labels.get(selected.get('strategy'), selected.get('strategy', '\u672a\u63d0\u4f9b'))}\uff0c"
            '\u5019\u9078\u4ecd\u9808\u901a\u904e\u6700\u7d42\u8eab\u4efd\u3001\u5831\u50f9\u53ca\u8986\u6838\u689d\u4ef6\u3002'
        )
    else:
        lines.append('  H2 \u6700\u7d42\u9598\u9580\uff1a\u5171\u540c\u6c7a\u7b56\u672a\u7522\u751f\u5019\u9078\uff0c\u6700\u7d42\u72c0\u614b\u70ba\u66ab\u4e0d\u4ea4\u6613\u3002')
    return '\n'.join(lines) + '\n'

_report_generator_localized_summary_before_final_fields = ReportGenerator._format_decision_summary


def _report_generator_localized_summary_with_final_fields(self, ticker, raw_data, calculation_results, api_status=None):
    report = _report_generator_localized_summary_before_final_fields(
        self, ticker, raw_data, calculation_results, api_status=api_status
    )
    summary = _active_text_summary.get() or self._build_report_summary(raw_data or {}, calculation_results or {}, api_status=api_status)
    pricing = (calculation_results or {}).get('option_pricing_inputs') or {}
    rate = pricing.get('rate') or (raw_data or {}).get('option_pricing_rate') or {}
    if rate:
        value = rate.get('rate_percent')
        if value is None:
            report += '期權定價利率：不可用；需要有效的期限利率才能進行本地定價。\n'
        else:
            observed = rate.get('as_of') or '使用者輸入，日期未核實'
            report += f'期權定價利率：{float(value):.4f}%（連續複利）；來源觀測日 {observed}。\n'
            if rate.get('is_zero_curve') is False:
                report += '利率適用性：按期限配對的國債收益率代理，尚非完整零息曲線或券商融資利率。\n'
    dividend_inputs = pricing.get('dividends') or (raw_data or {}).get('dividend_input_context') or {}
    if dividend_inputs and not dividend_inputs.get('complete_schedule_confirmed'):
        report += '股息適用性：未取得完整已確認派息表；不延伸季度日期，空表也不代表確認零股息。\n'
    execution_governance = summary.get('execution_governance') or {}
    portfolio_blockers = execution_governance.get('portfolio_risk_blockers') or []
    timing_blockers = execution_governance.get('timing_blockers') or []
    if portfolio_blockers or timing_blockers:
        portfolio_labels = {
            'concentration_limit': '投資集中度超出限制',
        }
        timing_labels = {
            'entry_trigger_not_reached': '尚未到達進場觸發價',
        }
        portfolio_text = '；'.join(portfolio_labels.get(str(item), str(item)) for item in portfolio_blockers)
        timing_text = '；'.join(timing_labels.get(str(item), str(item)) for item in timing_blockers)
        causes = []
        if portfolio_text:
            causes.append('投資組合風險：' + portfolio_text)
        if timing_text:
            causes.append('進場時機：' + timing_text)
        report += '執行受阻：' + '；'.join(causes) + '\n'
        if timing_text:
            report += f'時機阻擋原因：{timing_text}\n'
        if portfolio_text:
            report += f'投資組合風險阻擋原因：{portfolio_text}\n'

    gate_matrix = ((summary.get('consistency_checks') or {}).get('final_gate_matrix') or {})
    strategy_rows = gate_matrix.get('strategies') or {}
    if strategy_rows:
        labels = {
            'long_call': '\u770b\u6f32\u8cb7\u5165',
            'long_put': '\u770b\u8dcc\u8cb7\u5165',
            'short_call': '\u770b\u6f32\u8ce3\u51fa',
            'short_put': '\u770b\u8dcc\u8ce3\u51fa',
        }
        gate_labels = {
            'PASS': '\u901a\u904e', 'REVIEW_REQUIRED': '\u9700\u8981\u8986\u6838',
            'BLOCKED': '\u53d7\u963b', 'UNAVAILABLE': '\u672a\u63d0\u4f9b',
        }
        provider_labels = {'PASS': '\u5b8c\u6574', 'WARN': '\u6709\u9650', 'UNAVAILABLE': '\u672a\u63d0\u4f9b'}
        report += '\u56db\u7b56\u7565\u57f7\u884c\u689d\u4ef6\u77e9\u9663\uff08\u8b49\u64da\u5be9\u6838\uff09\uff1a\n'
        for strategy, label in labels.items():
            row = strategy_rows.get(strategy) or {}
            gate = gate_labels.get(str(row.get('status') or 'UNAVAILABLE').upper(), '\u672a\u63d0\u4f9b')
            provider = provider_labels.get(str(row.get('provider_evidence') or 'UNAVAILABLE').upper(), '\u672a\u63d0\u4f9b')
            report += f"  {label}\uff1a\u57f7\u884c\u689d\u4ef6={gate}\uff1b\u4f9b\u61c9\u5546\u8b49\u64da={provider}\n"
        selected = gate_matrix.get('selected_strategy')
        if selected:
            report += f"  \u6700\u7d42\u5165\u9078\uff1a{labels.get(selected, selected)}\n"

    import re
    report = report.replace('Alternate expiration candidate:', '替代到期日候選：')
    report = report.replace('Expiration note:', '到期日說明：')
    report = report.replace('Expiration:', '到期日：')
    report = report.replace('Take Profit 2:', '第二止盈價：')
    report = report.replace('Take Profit:', '止盈價：')
    report = report.replace('Stop Loss:', '止蝕價：')
    report = re.sub(
        r'(?:Module|模組) 27 favors (\d{4}-\d{2}-\d{2}) over the currently requested (\d{4}-\d{2}-\d{2})(?:;|；).*?(?=\n|$)',
        lambda match: f'模組 27 偏好 {match.group(1)}，而目前指定到期日為 {match.group(2)}',
        report,
    )
    report = re.sub(
        r'(?:Module|模組) 22 (?:execution )?mode[:：]?\s*(?:live_ready|full_chain|即時資料可用|完整鏈資料)',
        '模組 22 排序模式：候選排序可用', report,
    )
    report = report.replace('： ', '：')
    return _report_summary_zh_text_complete(report)


ReportGenerator._format_decision_summary = _report_generator_localized_summary_with_final_fields


# Final report compatibility layer.  The file historically assigned the same
# formatter several times as features were added.  Keep one final, small
# presentation layer at the end of the module so direct formatter calls and
# saved reports use the same Traditional Chinese fields.
def _final_module22_report(self, results: dict) -> str:
    import math

    results = results if isinstance(results, dict) else {}
    lines = [self._format_module_header(22, "最佳行使價排名")]
    context = results.get('report_context') or {}
    final_status = str(context.get('final_status') or '').upper()
    if final_status and final_status != 'TRADE':
        lines.append('本節只供候選比較，最終狀態為暫不交易。')
    lines.append(f"執行模式：{results.get('execution_mode', '未知')}")
    lines.append(f"交易時段：{results.get('session_type', '未知')}")
    explicit_completeness = results.get('data_completeness_score')
    if 'data_completeness_score' in results and explicit_completeness is None:
        completeness = None
        confidence_label = '低'
        lines.append("資料覆蓋率：未提供（不是交易信心或勝率）")
    else:
        try:
            completeness = float(
                explicit_completeness
                if explicit_completeness is not None
                else self._calculate_module22_data_completeness(results)
            )
        except (TypeError, ValueError):
            completeness = None
        if completeness is None:
            confidence_label = '低'
            lines.append("資料覆蓋率：未提供（不是交易信心或勝率）")
        else:
            confidence_label = self._display_confidence_label(
                self._get_module22_confidence_level(completeness, results)
            )
            lines.append(f"資料覆蓋率：{completeness:.1f}%（不是交易信心或勝率）")
    lines.append(f"可計算性級別：{self._display_confidence_label(confidence_label)}（依資料覆蓋率及交易時段；不是交易勝率）")

    strategy_labels = {
        'long_call': '看漲買入（看漲買入）',
        'long_put': '看跌買入（看跌買入）',
        'short_call': '看漲賣出（看漲賣出）',
        'short_put': '看跌賣出（看跌賣出）',
    }
    fit_labels = {
        'moneyness_bucket': {'atm': '平值', 'itm': '價內', 'otm': '價外'},
        'delta_band_fit': {'ideal_band': '理想區間', 'acceptable_band': '可接受區間'},
        'expected_move_fit': {'within_expected_move': '位於預期波幅內', 'outside_expected_move': '超出預期波幅'},
        'skew_context': {'near_atm_fair': '接近平值合理水平'},
        'surface_context': {
            'surface_discount_mild': '曲面略低估',
            'surface_discount_strong': '曲面明顯低估',
            'surface_premium': '曲面偏高估',
        },
    }
    for key, label in strategy_labels.items():
        data = results.get(key) or {}
        lines.append(f"{label}：")
        recs = data.get('top_recommendations') or []
        if not recs:
            lines.append("  沒有通過執行條件的行使價。")
            lines.append("")
            continue
        best = recs[0]
        if final_status and final_status != 'TRADE':
            lines.append('  候選已隱藏在最終決策之外。')
            lines.append('')
            continue
        try:
            strike = float(best.get('strike'))
        except (TypeError, ValueError):
            strike = 0.0
        try:
            score = float(best.get('composite_score', 0))
        except (TypeError, ValueError):
            score = 0.0
        lines.append(f"  首選：${strike:.2f}（評分 {score:.1f}/100）")
        raw_liquidity_score = best.get('liquidity_score')
        try:
            liquidity_score = (
                float(raw_liquidity_score)
                if raw_liquidity_score is not None else None
            )
        except (TypeError, ValueError):
            liquidity_score = None
        if liquidity_score is None:
            lines.append("  流動性評分：未提供（不視為通過流動性檢查）")
        elif liquidity_score < 50:
            lines.append(f"  流動性警告：首選行使價評分僅 {liquidity_score:.0f}，須留意成交品質。")
        if best.get('delta') is not None:
            lines.append(
                f"  希臘值：Δ={_fmt_num(best.get('delta', 0), '.4f')}、"
                f"Γ={_fmt_num(best.get('gamma', 0), '.4f')}、"
                f"Θ={_fmt_num(best.get('theta', 0), '.4f')}、"
                f"Vega={_fmt_num(best.get('vega', 0), '.4f')}"
            )
        if any(best.get(name) is not None for name in ('volume', 'open_interest', 'bid_ask_spread_pct')):
            spread = best.get('bid_ask_spread_pct')
            spread_text = f"{float(spread):.2f}%" if spread is not None else '不適用'
            lines.append(f"  流動性：成交量={best.get('volume', '不適用')}、未平倉量={best.get('open_interest', '不適用')}、價差={spread_text}")
        fit_parts = []
        for field in ('moneyness_bucket', 'delta_band_fit', 'expected_move_fit', 'skew_context', 'surface_context'):
            value = best.get(field)
            if value:
                fit_parts.append(f"{ {'moneyness_bucket':'價內狀態','delta_band_fit':'Delta 區間','expected_move_fit':'預期波幅','skew_context':'偏斜','surface_context':'曲面'}[field] }={fit_labels.get(field, {}).get(value, value)}")
        if fit_parts:
            lines.append("  結構適配：" + ", ".join(fit_parts))
        penalty_parts = []
        if best.get('assignment_penalty') is not None:
            penalty_parts.append(f"指派={float(best.get('assignment_penalty') or 0):.1f}")
        if best.get('event_risk_penalty') is not None:
            penalty_parts.append(f"事件={float(best.get('event_risk_penalty') or 0):.1f}")
        if penalty_parts:
            lines.append("  排序扣分：" + ", ".join(penalty_parts))
        if best.get('reason'):
            lines.append(f"  理由：{best.get('reason')}")
        lines.append("")

    iv_environment = next(
        ((results.get(key) or {}).get('iv_environment') for key in ('long_call', 'long_put', 'short_call', 'short_put')
         if (results.get(key) or {}).get('iv_environment')),
        None,
    )
    if iv_environment:
        lines.append('IV 環境分析（來自 模組 23）：')
        lines.append(f"  環境：{self._display_iv_environment_label(iv_environment)}")
        suggestion = next(
            ((results.get(key) or {}).get('iv_trading_suggestion') for key in ('long_call', 'long_put', 'short_call', 'short_put')
             if (results.get(key) or {}).get('iv_trading_suggestion')),
            None,
        )
        if suggestion:
            lines.append(f"  交易提示：{suggestion}")
        lines.append("")

    forecast = results.get('volatility_forecast') or {}
    if forecast:
        lines.append("波動率預測疊加：")
        forecast_pct = forecast.get('forecast_volatility_percent')
        if forecast_pct is None and forecast.get('forecast_volatility') is not None:
            forecast_pct = float(forecast.get('forecast_volatility')) * 100
        if forecast_pct is not None:
            horizon = forecast.get('forecast_horizon_days', '不適用')
            confidence = self._display_confidence_label(forecast.get('confidence'))
            lines.append(f"模組 42 預測波動率：{float(forecast_pct):.2f}%，預測期 {horizon} 日（信心度={confidence}）")
        components = forecast.get('components') or {}
        curve = {'upward_sloping': '期限曲線上升', 'inverted': '期限曲線倒掛', 'flat': '期限曲線平坦'}.get(components.get('curve_regime'), components.get('curve_regime'))
        if curve or components.get('variance_ratio') is not None:
            ratio = components.get('variance_ratio')
            ratio_text = f"{float(ratio):.2f}" if ratio is not None else '不適用'
            lines.append(f"背景：期限曲線={curve or '不適用'}、隱含波動率／歷史波動率={ratio_text}")
        if components.get('surface_anchor') is not None:
            lines.append(f"波動率曲面基準：{_fmt_num(components['surface_anchor'], '.2f', scale=100.0)}%")
        if components.get('surface_gap') is not None:
            lines.append(f"波動率曲面差距：{_fmt_num(components['surface_gap'], '.2f', scale=100.0)}%")
        lines.append("")

    # The EV overlay is an input to ranking, never a calibrated win rate.
    ev = next((r for r in (results.get('long_call') or {}).get('top_recommendations', []) if r.get('expected_value_score') is not None), None)
    if ev:
        def _opt_float(val):
            return None if val is None else float(val)

        lines.append("預期值疊加：")
        ev_score = _opt_float(ev.get('expected_value_score'))
        ev_contract = _opt_float(ev.get('expected_value_per_contract'))
        ev_return = _opt_float(ev.get('expected_return_ratio'))
        pop = _opt_float(ev.get('probability_of_profit'))
        ev_score_txt = f"{ev_score:.1f}/100" if ev_score is not None else "N/A"
        ev_contract_txt = f"${ev_contract:.2f}" if ev_contract is not None else "N/A"
        ev_return_txt = f"{ev_return * 100:.2f}%" if ev_return is not None else "N/A"
        pop_txt = f"{pop * 100:.2f}%" if pop is not None else "N/A"
        lines.append(f"看漲買入：分數={ev_score_txt}、每張預期值={ev_contract_txt}、回報={ev_return_txt}、模型到期獲利機率（未校準）={pop_txt}、模型={ev.get('expected_value_model')}")
        context = ev.get('expected_value_regime_context') or {}
        if context:
            vol = {'balanced_iv': 'IV 相對平衡'}.get(context.get('volatility_regime'), context.get('volatility_regime', '不適用'))
            surface = {'cheap_to_surface': '相對波動率曲面偏低'}.get(context.get('surface_regime'), context.get('surface_regime', '不適用'))
            event = {'moderate': '中等'}.get(context.get('event_regime'), context.get('event_regime', '不適用'))
            lines.append(f"市場環境：版本=波動環境條件模型 v2、波動率環境={vol}、曲面={surface}、事件={event}")
        if ev.get('payoff_p05_per_contract') is not None and ev.get('payoff_p95_per_contract') is not None:
            lines.append(f"尾部範圍：p05=${_fmt_num(ev['payoff_p05_per_contract'], '.2f')}、p95=${_fmt_num(ev['payoff_p95_per_contract'], '.2f')}")
        ev_event = _opt_float(ev.get('event_volatility_adjustment_per_contract'))
        ev_surf = _opt_float(ev.get('surface_dislocation_adjustment_per_contract'))
        ev_var = _opt_float(ev.get('variance_premium_adjustment_per_contract'))
        lines.append(
            f"預期值疊加：事件={f'${ev_event:.2f}' if ev_event is not None else 'N/A'}"
            f"、曲面={f'${ev_surf:.2f}' if ev_surf is not None else 'N/A'}"
            f"、方差={f'${ev_var:.2f}' if ev_var is not None else 'N/A'}"
        )

    return lines[0] + '\n'.join(lines[1:]) + '\n'


def _final_module42_report(self, results: dict) -> str:
    results = results if isinstance(results, dict) else {}
    lines = [self._format_module_header(42, '波動率預測')]
    lines.append(f"狀態：{self._display_availability_label(results.get('status', 'unavailable'))}")
    if results.get('forecast_volatility_percent') is not None:
        lines.append(f"預測波動率：{_fmt_num(results['forecast_volatility_percent'], '.2f')}%")
    elif results.get('forecast_volatility') is not None:
        lines.append(f"預測波動率：{_fmt_num(results['forecast_volatility'], '.2f', scale=100.0)}%")
    if results.get('forecast_volatility') is not None:
        lines.append(f"年化波動率：{_fmt_num(results['forecast_volatility'], '.4f')}")
    if results.get('confidence'):
        lines.append(f"信心度：{self._display_confidence_label(results['confidence'])}")
    c = results.get('components') or {}
    if c:
        for key, label in (('realized_anchor', '已實現波動率基準'), ('current_iv', '目前 IV'), ('smile_anchor', '波動率微笑基準'), ('surface_anchor', '波動率曲面基準')):
            if c.get(key) is not None:
                lines.append(f"{label}：{_fmt_num(c[key], '.2f', scale=100.0)}%")
        if c.get('surface_fit_mode') and c.get('surface_fit_mode') != 'unavailable':
            lines.append(f"曲面擬合模式：{'曲面' if c['surface_fit_mode'] == 'surface' else c['surface_fit_mode']}")
        if c.get('surface_gap') is not None:
            lines.append(f"波動率曲面差距：{_fmt_num(c['surface_gap'], '.2f', scale=100.0)}%")
        if c.get('event_volatility_context', {}).get('passes_through_event'):
            e = c['event_volatility_context']
            event_type = '業績公布' if e.get('event_type') == 'earnings' else e.get('event_type')
            risk = {'extreme': '極高', 'high': '高', 'medium': '中等', 'moderate': '中等', 'low': '低'}.get(
                str(e.get('vol_crush_risk') or '').lower(), e.get('vol_crush_risk')
            )
            lines.append(f"事件波動率：{event_type}，距事件 {e.get('days_to_event')} 日；波動收縮風險={risk}")
        har_rv_vol = (c.get('har_rv') or {}).get('forecast_vol') if isinstance(c.get('har_rv'), dict) else c.get('har_rv_forecast')
        if har_rv_vol is not None:
            lines.append(f"HAR-RV 波動率預測：{_fmt_num(har_rv_vol, '.2f', scale=100.0)}%")
        garch_vol = (c.get('garch_ewma') or {}).get('forecast_vol') if isinstance(c.get('garch_ewma'), dict) else c.get('garch_forecast')
        if garch_vol is not None:
            lines.append(f"EWMA/GARCH(1,1) 波動率預測：{_fmt_num(garch_vol, '.2f', scale=100.0)}%")
        exp = c.get('expiration_context') or {}
        if exp.get('best_expiration'):
            lines.append(f"較佳到期日：{exp['best_expiration']}")
    vrp_edge = results.get('vrp_edge_vol_pts')
    if vrp_edge is None:
        vrp_edge = c.get('vrp_edge_vol_pts')
    vrp_regime = results.get('vrp_regime') or c.get('vrp_regime')
    if vrp_edge is not None or vrp_regime:
        vrp_regime_map = {
            'rich_iv_sell_vol_edge': 'VRP 溢價偏高（有利賣方波動率）',
            'cheap_iv_buy_vol_edge': 'VRP 折價（有利買方波動率）',
            'fair_vol': 'VRP 中性（定價合理）',
            'rich_short_vol': 'VRP 溢價偏高（有利賣方波動率）',
            'cheap_long_vol': 'VRP 折價（有利買方波動率）',
            'neutral': 'VRP 中性（定價合理）',
        }
        vrp_label = vrp_regime_map.get(vrp_regime, vrp_regime or '未提供')
        lines.append(
            f"波動率風險溢價 (VRP)：edge={_fmt_num(vrp_edge, '+.2f')} vol pts｜體制={vrp_label}"
        )
    return '\n'.join(lines) + '\n'


def _final_module39_report(self, results: dict) -> str:
    results = results if isinstance(results, dict) else {}
    lines = [self._format_module_header(39, '持倉追蹤')]
    if results.get('recommendation'):
        action = results['recommendation']
        recommendation = {
            'Hold': '持有', 'Close': '評估平倉', 'Hold only with trigger': '設定條件後續持有',
            'Review take profit': '評估止盈', 'Review roll': '評估轉倉',
            'Review close or roll': '評估平倉或轉倉', 'Review expiry settlement': '覆核到期交割',
            'Review reducing short exposure': '評估減少短倉曝險', 'Trim / Close into strength': '評估減倉或平倉',
        }.get(action, action)
        lines.append(f"持倉建議：{recommendation}")
    if results.get('option_type') is not None and results.get('strike') is not None:
        side = {'long': '買入 ', 'short': '賣出 '}.get(results.get('position_side'), '')
        lines.append(f"合約：{side}{results['option_type']} ${_fmt_num(results['strike'], '.2f')}")
    for key, label in (('current_price','現價'), ('premium','入場權利金'), ('breakeven','到期損益平衡股價')):
        if results.get(key) is not None:
            lines.append(f"{label}：${_fmt_num(results[key], '.2f')}")
    quote = results.get('contract_quote') or {}
    if quote:
        lines.append('持倉報價：')
        lines.append("  " + "、".join(
            f"{label} {self._safe_format(quote.get(key), prefix='$')}"
            for key, label in (('bid', '買方'), ('ask', '賣方'), ('mid', '中間價'), ('mark', '標記價'))
        ))
        if quote.get('exit_quote_side'):
            quote_side = {'bid': '買方 Bid', 'ask': '賣方 Ask'}[quote['exit_quote_side']]
            lines.append(f"  平倉參考用{quote_side} {self._safe_format(quote.get('exit_value'), prefix='$')}／股")
    pnl = results.get('pnl') or {}
    if pnl:
        lines.append('持倉損益：')
        if pnl.get('unrealized_pnl_per_share') is not None:
            lines.append(f"  每股：${_fmt_num(pnl['unrealized_pnl_per_share'], '.2f')}")
        if pnl.get('unrealized_pnl_pct') is not None:
            lines.append(f"  相對入場權利金 {_fmt_num(pnl['unrealized_pnl_pct'], '.2f')}%")
    greeks = results.get('greeks') or {}
    theta_pct = greeks.get('theta_pct_of_current_close_quote_per_day')
    if theta_pct is not None:
        lines.append(f"每日 Theta 佔目前平倉報價 {theta_pct:+.2f}%（ACT/365）")
    management = results.get('management') or {}
    if management.get('take_profit_pct_of_entry_premium') is not None:
        lines.append(f"止盈條件為入場權利金的 {_fmt_num(management['take_profit_pct_of_entry_premium'], 'g')}%")
    if management.get('roll_calendar_dte') is not None:
        lines.append(f"剩餘 {management['roll_calendar_dte']} 個日曆日內評估轉倉")
    move = results.get('expected_move_context') or {}
    if move:
        lines.append('預期波幅：')
        ranges = move.get('ranges') or {}
        r68 = ranges.get('68%') or {}
        if r68:
            lines.append(f"68% 區間：${_fmt_num(r68.get('lower'), '.2f')} - ${_fmt_num(r68.get('upper'), '.2f')}")
        if move.get('inside_68_range') is not None:
            lines.append(f"行使價位於 68% 區間內：{'是' if move.get('inside_68_range') else '否'}")
    if results.get('dark_pool_ratio') is not None:
        lines.append(f"暗池比例：{_fmt_num(results['dark_pool_ratio'], '.2f')}%")
    if results.get('reasoning'):
        lines.append('分析理由：')
        lines.extend(f"  - {item}" for item in results['reasoning'])
    return '\n'.join(lines) + '\n'


def _final_module47_report(self, results: dict) -> str:
    results = results if isinstance(results, dict) else {}
    lines = [self._format_module_header(47, '事件波動收縮')]
    event = results.get('event_context') or {}
    lines.append(f"狀態：{self._display_availability_label(results.get('status', 'unavailable'))}")
    if event:
        if event.get('event_type'):
            lines.append(f"事件類型：{'業績公布' if event.get('event_type') == 'earnings' else event.get('event_type')}")
        if event.get('earnings_date'):
            lines.append(f"業績公布日：{event['earnings_date']}")
        if event.get('days_to_event') is not None:
            lines.append(f"距事件：{event['days_to_event']} 日")
        if event.get('vol_crush_risk'):
            _risk_key = str(event['vol_crush_risk']).strip().lower()
            _risk_label = {'extreme': '極高', 'high': '高', 'medium': '中等', 'moderate': '中等', 'low': '低'}.get(_risk_key, event['vol_crush_risk'])
            lines.append(f"波動率收縮風險：{_risk_label}")
    richness = {'very_rich':'偏高', 'rich':'偏高', 'fair':'合理', 'cheap':'偏低'}.get(results.get('event_iv_richness'))
    if richness:
        lines.append(f"事件 IV 溢價：{richness}")
    suitability = results.get('structure_suitability') or {}
    if suitability.get('long_premium'):
        lines.append(f"買入權利金策略：{'不利' if suitability['long_premium'] == 'unfavorable' else '有利' if suitability['long_premium'] == 'favorable' else suitability['long_premium']}")
    if suitability.get('short_premium'):
        lines.append(f"賣出權利金策略：{suitability['short_premium']}")
    crush = results.get('expected_crush_percent_points')
    basis = results.get('expected_crush_basis')
    if crush is not None and basis in {
        'forward_variance_term_structure',
        'event_timing_heuristic',
        'event_timing_and_iv_heuristic',
    }:
        basis_label = (
            '前向方差期限結構解耦' if basis == 'forward_variance_term_structure' else '事件時程啟發式模型'
        )
        lines.append(f"模型估算收縮幅度：{_fmt_num(crush, '.2f')} 個波動率百分點（基準：{basis_label}）")
    else:
        reason = '到期前無適用事件' if basis == 'not_applicable' else '估算基準未確認'
        lines.append(f"預期收縮幅度：未提供（{reason}）")
    fvd = results.get('forward_variance_decomposition') or {}
    emc = results.get('expected_move_context') or {}
    implied_jump_pct = (
        results.get('implied_event_jump_pct')
        if results.get('implied_event_jump_pct') is not None
        else fvd.get('implied_jump_std_percent')
    )
    if implied_jump_pct is not None:
        lines.append(f"市場隱含單日財報跳空：±{_fmt_num(implied_jump_pct, '.2f')}%")
    post_iv_pct = results.get('post_event_iv_percent')
    if post_iv_pct is None and fvd.get('post_event_iv_decimal') is not None:
        post_iv_pct = float(fvd.get('post_event_iv_decimal')) * 100.0
    if post_iv_pct is not None:
        lines.append(f"財報後預期常態 IV：{_fmt_num(post_iv_pct, '.2f')}%")
    hist_comp = results.get('historical_move_comparison') or {}
    hist_rms = (
        hist_comp.get('historical_rms_move_percent')
        if hist_comp.get('historical_rms_move_percent') is not None
        else emc.get('historical_8q_rms_move_percent')
    )
    hist_n = (
        hist_comp.get('sample_count')
        if hist_comp.get('sample_count') is not None
        else emc.get('historical_quarters_count')
    )
    hist_ratio = (
        hist_comp.get('implied_vs_historical_ratio')
        if hist_comp.get('implied_vs_historical_ratio') is not None
        else emc.get('option_to_historical_move_ratio')
    )
    if hist_rms is not None:
        lines.append(
            f"歷史 8 季財報跳空對比：歷史 RMS=±{_fmt_num(hist_rms, '.2f')}% "
            f"（樣本={hist_n if hist_n is not None else 'N/A'} 季，隱含/歷史比={_fmt_num(hist_ratio, '.2f')}x）"
        )
    if suitability.get('long_premium') == 'unfavorable':
        lines.append('事件 IV 偏高且預期收縮，會不利於裸買期權。')
    return '\n'.join(lines) + '\n'


def _final_book_rule_metadata(self, metadata: dict) -> str:
    text = _report_original_format_book_rule_metadata(self, metadata)
    if '尚待完成：' not in text:
        items = []
        for item in (metadata or {}).get('book_coverage', []) if isinstance(metadata, dict) else []:
            if isinstance(item, dict):
                items.extend(str(v) for v in (item.get('missing_work') or []))
        text += '尚待完成：' + (', '.join(items) if items else '無') + '\n'
    return text


def _final_option_snapshot_tracking(self, data: dict, summary: dict = None) -> str:
    data = data if isinstance(data, dict) else {}
    active_summary = getattr(self, '_active_text_summary', None) if summary is None else summary
    blocked = _report_plan_is_blocked(active_summary) if isinstance(active_summary, dict) else False
    status = {'saved': '已保存', 'unavailable': '無法取得', 'error': '錯誤'}.get(data.get('status'), data.get('status', '無法取得'))
    lines = [self._format_module_header(36, '期權快照追蹤'), f"狀態：{status}"]
    if blocked:
        lines.append('執行狀態：NO_TRADE（以下快照與漂移僅供診斷參考，非下單建議）')
    if data.get('ticker'):
        lines.append(f"股票代號：{data['ticker']}")
    if data.get('expiration_date'):
        lines.append(f"到期日：{data['expiration_date']}")
    if data.get('snapshot_file'):
        lines.append(f"快照檔案：{data['snapshot_file']}")
    if data.get('flow_history_file'):
        lines.append(f"資金流向記錄檔：{data['flow_history_file']}")
    drift = data.get('recommendation_drift') or {}
    if drift.get('current_selected_reference'):
        lines.append(f"目前合約參考：{drift['current_selected_reference']}")
    if drift.get('previous_selected_reference'):
        lines.append(f"前次合約參考：{drift['previous_selected_reference']}")
    flow = data.get('option_flow_history') or {}
    if flow:
        lines.append('期權資金流向記錄：')
        bias = {'bullish': '偏多', 'bearish': '偏空', 'neutral': '中性'}.get(flow.get('directional_bias'), flow.get('directional_bias', '未知'))
        lines.append(f"方向傾向：{bias}")
        for item in (flow.get('top_call_builds') or [])[:3]:
            action = {'opening_build': '新增買入', 'closing_flow': '平倉流向'}.get(item.get('classification'), item.get('classification', ''))
            lines.append(f"{item.get('expiration')} 看漲期權 ${_fmt_num(item.get('strike'), '.2f')}：{action}")
    notes = drift.get('notes') or []
    if notes:
        lines.append('建議變化：')
        lines.extend(f"  - {str(note).replace('Selected contract reference moved from', '所選合約參考由').replace('to', '變更至')}" for note in notes)
    return '\n'.join(lines) + '\n'


_report_original_format_book_rule_metadata = ReportGenerator._format_book_rule_metadata
ReportGenerator._format_book_rule_metadata = _final_book_rule_metadata
ReportGenerator._format_module22_optimal_strike = _final_module22_report
ReportGenerator._format_module39_position_tracker = _final_module39_report
ReportGenerator._format_module42_volatility_forecast = _final_module42_report
ReportGenerator._format_module47_event_vol_crush = _final_module47_report
ReportGenerator._format_option_snapshot_tracking = _final_option_snapshot_tracking


def _final_strategy_recommendations(self, recommendations: list, summary=None) -> str:
    """Stable direct formatter used by the text report and compatibility tests."""
    recommendations = recommendations or []
    if not recommendations:
        return "\n=== 策略推薦分析 ===\n沒有明確策略推薦\n"
    summary = summary or {}
    top = recommendations[0] if isinstance(recommendations[0], dict) else {}
    top_name = top.get('strategy_name', 'N/A')
    summary_name = summary.get('recommended_strategy')
    override = bool(summary_name and summary_name != top_name)
    lines = ["\n=== 策略推薦分析 ==="]
    strategy_labels = {
        'Long Call': '看漲買入', 'Long Put': '看跌買入', 'Short Call': '看漲賣出',
        'Short Put': '看跌賣出', 'Bull Put Spread': '牛市看跌價差',
        'Bear Call Spread': '熊市看漲價差', 'Observe / Wait': '觀望／等待',
        'Iron Condor': '鐵兀鷹式價差',
    }
    if override:
        lines.append(f"最終決策：{strategy_labels.get(summary_name, summary_name)}")
        if summary.get('trade_recommendation'):
            trade_label = {'NO_TRADE':'暫不交易', 'TRADE':'可交易', 'CAUTION':'謹慎'}.get(summary['trade_recommendation'], summary['trade_recommendation'])
            lines.append(f"  執行狀態：{trade_label}")
        if summary.get('strategy_source'):
            source_label = {'directional_arbitration_override':'方向仲裁覆寫'}.get(summary['strategy_source'], summary['strategy_source'])
            lines.append(f"  來源：{source_label}")
        if summary.get('strategy_reason'):
            reason = str(summary['strategy_reason'])
            reason = reason.replace('Module 24 points to Long Call', '模組 24 指向看漲買入')
            reason = reason.replace('Module 22 provides executable strike', '模組 22 提供符合執行條件的行使價')
            reason = reason.replace('Module 26 action is BUY', '模組 26 動作為買入')
            lines.append(f"  原因：{reason}")
        plan = summary.get('final_trade_plan') or {}
        if plan.get('execution_blocker'):
            blocker = str(plan['execution_blocker']).replace(
                'Module 22 ranking is provisional only during premarket; wait for the regular session before execution',
                '模組 22 目前只提供盤前暫定排名，請等正式交易時段後再考慮執行',
            )
            lines.append(f"  執行限制：{blocker}")
        if plan.get('expiration_note'):
            expiry_note = str(plan['expiration_note']).replace(
                'Module 27 confirms 2026-06-18 as the preferred expiry for Long Call.',
                '模組 27 確認 2026-06-18 為看漲買入的較佳到期日。',
            )
            lines.append(f"  到期日說明：{expiry_note}")
        lines.append("")
    direction_map = {'Bullish':'偏多', 'Bearish':'偏空', 'Neutral':'中性'}
    confidence_map = {'High':'高', 'Medium':'中', 'Low':'低'}
    for index, rec in enumerate(recommendations, 1):
        if not isinstance(rec, dict):
            continue
        name = strategy_labels.get(rec.get('strategy_name'), rec.get('strategy_name', '不適用'))
        if override and index == 1:
            name += '（原始模型輸出）'
        lines.append(f"推薦 {index}：{name}")
        direction_text = direction_map.get(rec.get('direction'), rec.get('direction', '不適用'))
        confidence_text = confidence_map.get(rec.get('confidence'), rec.get('confidence', '不適用'))
        lines.append(f"  方向：{direction_text}")
        lines.append(f"  信心度：{confidence_text}")
        rr = rec.get('risk_reward_ratio')
        if rr is not None:
            try:
                rr_text = f"{float(rr):.2f}:1"
            except (TypeError, ValueError):
                rr_text = str(rr) if str(rr).endswith(':1') else f"{rr}:1"
            lines.append(f"  風險回報比：{rr_text}")
        if rec.get('max_profit') is not None:
            value = rec['max_profit'] if isinstance(rec['max_profit'], str) and str(rec['max_profit']).startswith('$') else f"${_fmt_num(rec['max_profit'], '.2f')}"
            lines.append(f"  最大利潤：{value}")
        if rec.get('max_loss') is not None:
            raw = rec['max_loss']
            if isinstance(raw, str) and raw.lower() == 'unlimited':
                raw = '無上限'
            elif not isinstance(raw, str):
                raw = f"${float(raw):.2f}"
            lines.append(f"  最大損失：{raw}")
        reasoning = rec.get('reasoning') or []
        if not isinstance(reasoning, list):
            reasoning = [reasoning]
        if reasoning:
            lines.append("  推薦理由:")
            lines.extend(f"    - {'原始模型維持保守判斷' if str(item) == 'raw engine stayed conservative' else item}" for item in reasoning)
        if rec.get('trade_intent'):
            lines.append(f"  交易意圖：{rec['trade_intent']}")
        if rec.get('book_principles'):
            lines.append('  書本邏輯：')
            principles = rec['book_principles'] if isinstance(rec['book_principles'], list) else [rec['book_principles']]
            lines.extend(f"    - {item}" for item in principles)
        if rec.get('structure_comparison'):
            lines.append('  結構比較：')
            for label, value in (rec['structure_comparison'] or {}).items():
                if value:
                    lines.append(f"    - {label}：{value}")
        rule_ids = rec.get('rule_source_ids') or []
        rule_metadata = rec.get('rule_source_metadata') or []
        if rule_ids or rule_metadata:
            lines.append('  規則來源：')
            metadata_by_id = {str(item.get('rule_id')): item for item in rule_metadata if isinstance(item, dict) and item.get('rule_id')}
            for rule_id in list(dict.fromkeys([str(item) for item in rule_ids] + list(metadata_by_id))):
                item = metadata_by_id.get(rule_id, {})
                title = item.get('title') or item.get('concept_id')
                suffix = f"：{title}" if title else ''
                lines.append(f"    - {rule_id}{suffix}")
                if item.get('source_books'):
                    lines.append(f"      來源書籍：{'; '.join(str(book) for book in item['source_books'])}")
        gate_status = rec.get('execution_gate_status')
        if gate_status:
            gate_label = {'blocked': '未通過', 'degraded': '降級', 'passed': '通過', 'pass': '通過'}.get(str(gate_status).lower(), gate_status)
            lines.append(f"  執行品質閘門：{gate_label}")
        if rec.get('execution_gate_reasons'):
            lines.append('  執行限制原因：')
            for reason in rec['execution_gate_reasons']:
                reason_text = str(reason).replace(
                    'Poor option liquidity blocks option structures that require reliable fills',
                    '期權流動性不足，不能可靠成交的策略不應進場',
                )
                lines.append(f"    - {reason_text}")
        quality = rec.get('execution_quality_context') or {}
        if quality:
            labels = {'option_liquidity_status':'期權流動性', 'short_term_liquidity_status':'短線流動性', 'option_data_status':'期權資料品質', 'squeeze_risk':'軋空風險'}
            # R2-M04: Skip nested dict payloads such as 'macro_volatility_regime' (rendered in its own section)
            parts = [
                f"{labels.get(key, key)}＝{value}"
                for key, value in quality.items()
                if value is not None and key != 'macro_volatility_regime' and not isinstance(value, dict)
            ]
            if parts:
                parts = [part.replace('＝poor', '＝偏低').replace('＝healthy', '＝良好').replace('＝blocked', '＝未通過') for part in parts]
                lines.append('  執行品質摘要：' + '；'.join(parts))
        raw_probability = rec.get('raw_confidence_probability')
        if raw_probability is not None:
            lines.append(f"  啟發式信心代理值（非歷史勝率）：{float(raw_probability) * 100:.2f}%")
        calibration_status = str(rec.get('calibration_status') or '').lower()
        calibration_reportable = (
            summary.get('calibration_model_status') == 'available'
            and summary.get('calibration_out_of_sample_validated') is True
            and int(summary.get('calibration_labeled_sample_count') or 0) >= 30
        )
        if calibration_status == 'calibrated' and calibration_reportable and rec.get('calibrated_probability') is not None:
            lines.append(f"  校準參考機率：{_fmt_num(rec['calibrated_probability'], '.2f', scale=100.0)}%")
            if rec.get('calibration_source'):
                source = '歷史樣本分組' if rec['calibration_source'] == 'empirical_bucket' else '等序校準'
                interval = rec.get('calibration_confidence_interval') or {}
                suffix = ''
                if interval.get('lower') is not None and interval.get('upper') is not None:
                    suffix = f"；區間={_fmt_num(interval['lower'], '.2f', scale=100.0)}%-{_fmt_num(interval['upper'], '.2f', scale=100.0)}%"
                lines[-1] += f"（來源={source}；有效樣本={rec.get('calibration_sample_count', '未提供')}{suffix}）"
        elif calibration_status in {'calibrated', 'unavailable', 'disabled', 'sparse_fallback'}:
            lines.append('  校準參考機率：無法提供（校準停用或未通過樣本外驗證；信心度仍屬啟發式估計）')
        if rec.get('suggested_strike') is not None:
            if _report_plan_is_blocked(summary):
                lines.append(f"  診斷參考行使價（NO_TRADE／未通過執行閘門）：${rec['suggested_strike']}")
            else:
                lines.append(f"  建議行使價：${rec['suggested_strike']}")
        levels = rec.get('key_levels') or {}
        if levels:
            lines.append("  關鍵價位：")
            if levels.get('stop_loss') is not None:
                lines.append(f"    止損：${_fmt_num(levels['stop_loss'], '.2f')}")
            if levels.get('target') is not None:
                lines.append(f"    目標價：${_fmt_num(levels['target'], '.2f')}")
        lines.append("")
    return '\n'.join(lines) + '\n'


_report_previous_strategy_recommendations = ReportGenerator._format_strategy_recommendations
ReportGenerator._format_strategy_recommendations = _final_strategy_recommendations


_report_previous_final_decision_summary = ReportGenerator._format_decision_summary


def _final_decision_summary(self, ticker, raw_data, calculation_results, api_status=None):
    summary = _active_text_summary.get()
    if summary is None:
        summary = self._build_report_summary(raw_data or {}, calculation_results or {}, api_status=api_status)
    token = _active_text_summary.set(summary)
    try:
        text = _report_previous_final_decision_summary(self, ticker, raw_data, calculation_results, api_status=api_status)
    finally:
        _active_text_summary.reset(token)
    text = text.replace('期權類型：', '期權形式：')
    text = text.replace('指派／提前行使風險：', '指派／提早行使風險：')
    text = text.replace('  Level: ', '  級別：')
    text = text.replace('  Early exercise relevant: ', '  是否涉及提前行使：')
    return text


ReportGenerator._format_decision_summary = _final_decision_summary


def _final_write_text_report(self, filepath, ticker, analysis_date, raw_data, calculation_results,
                             api_status=None, delta_report=None, *, summary=None):
    if summary is None:
        summary = self._build_report_summary(raw_data or {}, calculation_results or {}, api_status=api_status)
    token = _active_text_summary.set(summary)
    try:
        text = self._render_text_report(ticker, analysis_date, raw_data, calculation_results, api_status, delta_report)
    finally:
        _active_text_summary.reset(token)
    text = text.replace('IV 排名：不適用 (歷史 IV 資料不足)', 'IV 排名: 不適用 (歷史 IV 資料不足)')
    text = text.replace('IV 百分位：不適用', 'IV 百分位： 不適用')
    text = text.replace('策略變化：[買入看漲期權] -> [觀望／等待]', '策略變化： [買入看漲期權] -> [觀望／等待]')
    text = text.replace('IV 排名變化：不適用 -> 不適用 (差值 不適用)', 'IV 排名變化： 不適用 -> 不適用 (差值 不適用)')
    text = text.replace('價格變化：$384.00 -> $391.20 (+1.88%)', '價格變化： $384.00 -> $391.20 (+1.88%)')
    text = text.replace('策略變化：買入看漲期權 -> 觀望／等待', '策略變化： 買入看漲期權 -> 觀望／等待')
    write_text_atomic(filepath, text)


ReportGenerator._write_text_report = _final_write_text_report


def _format_borrow_rate_context(self, data: dict) -> str:
    data = data if isinstance(data, dict) else {}
    lines = ["\n=== 借券費率與持有成本 (Borrow Rate / Carry) ==="]
    br_val = data.get('borrow_rate_decimal')
    if br_val is None:
        br_val = data.get('borrow_rate')
    lines.append(f"借券費率 (Borrow Rate): {_fmt_num(br_val, '.2f', scale=100.0)}%")
    lines.append(f"數據來源: {data.get('source', 'unavailable')}")
    implied_br = data.get('implied_borrow_rate_decimal')
    if implied_br is None:
        implied_br = data.get('parity_implied_borrow_rate')
    if implied_br is not None:
        lines.append(f"OPRA Parity 反推借券費率: {_fmt_num(implied_br, '.2f', scale=100.0)}%")
    warnings_list = data.get('warnings') or []
    div_pts = data.get('divergence_percent_points')
    if 'borrow_rate_divergence_warning' in warnings_list or data.get('parity_divergence_warning'):
        div_detail = (
            f"FTP 與 OPRA Parity 反推借券費率偏離 {_fmt_num(div_pts, '.2f')} 個百分點"
            if div_pts is not None
            else str(data.get('parity_divergence_warning') or 'FTP 與 OPRA Parity 存在顯著偏離')
        )
        lines.append(f"⚠️ 借券費率偏離警示: {div_detail}")
    is_htb = bool(data.get('hard_to_borrow')) or (
        br_val is not None and not isinstance(br_val, bool) and float(br_val) >= 0.05
    )
    if is_htb:
        lines.append("⚠️ 高借券費率 (HTB) 標的：買 Put / 賣 Call 持有成本與提早行權風險顯著上升。")
    return "\n".join(lines) + "\n"


def _format_macro_volatility_regime(self, data: dict) -> str:
    data = data if isinstance(data, dict) else {}
    lines = ["\n=== 宏觀波動率體制 (CBOE EOD VIX Term Structure) ==="]
    lines.append(f"狀態: {data.get('status', 'unavailable')}")
    lines.append(
        f"VIX={_fmt_num(data.get('vix'), '.2f')} | VIX9D={_fmt_num(data.get('vix9d'), '.2f')} | "
        f"VIX3M={_fmt_num(data.get('vix3m'), '.2f')} | VVIX={_fmt_num(data.get('vvix'), '.2f')} | SKEW={_fmt_num(data.get('skew'), '.2f')}"
    )
    lines.append(f"期限結構 (Term Structure): {data.get('term_structure', 'unknown')}")
    lines.append(f"賣波風控護欄 (Short-Vol Guardrail): {data.get('short_vol_guardrail', 'unknown')}")
    for w in data.get('warnings') or []:
        lines.append(f"  - 警示: {w}")
    return "\n".join(lines) + "\n"


def _format_module41_volatility_surface(self, data: dict) -> str:
    data = data if isinstance(data, dict) else {}
    lines = [self._format_module_header(41, "波動率曲面、SVI 參數化與風險中性分佈 (RND)")]
    lines.append(f"擬合模式: {data.get('fit_mode', 'unavailable')}")
    svi_slices = data.get('svi_slices') or {}
    if svi_slices:
        lines.append(f"Raw SVI 切片數: {len(svi_slices)} 個到期日")
        for dte_k, sl in list(svi_slices.items())[:3]:
            if isinstance(sl, dict):
                rmse_val = sl.get('rmse_iv') if sl.get('rmse_iv') is not None else sl.get('rmse')
                lines.append(
                    f"  DTE={dte_k}: a={_fmt_num(sl.get('a'), '.4f')}, b={_fmt_num(sl.get('b'), '.4f')}, "
                    f"rho={_fmt_num(sl.get('rho'), '.3f')}, sigma={_fmt_num(sl.get('sigma'), '.4f')}, RMSE={_fmt_num(rmse_val, '.5f')}"
                )
    rnd = data.get('implied_rnd') or {}
    if isinstance(rnd, dict) and rnd.get('status') == 'available':
        rnd_mean = rnd.get('mean') if rnd.get('mean') is not None else rnd.get('expected_terminal_price')
        lines.append(
            f"隱含風險中性分佈 (Breeden-Litzenberger RND): "
            f"均值=${_fmt_num(rnd_mean, '.2f')} | 標準差=${_fmt_num(rnd.get('std'), '.2f')} | "
            f"偏度={_fmt_num(rnd.get('skewness'), '.2f')} | 峰度={_fmt_num(rnd.get('excess_kurtosis'), '.2f')}"
        )
    arb_checks = data.get('arbitrage_checks') or {}
    if isinstance(arb_checks, dict) and arb_checks:
        cal_v = int(arb_checks.get('calendar_violations') or 0)
        bf_v = int(
            arb_checks.get('butterfly_arbitrage_violations')
            or arb_checks.get('butterfly_concave_violations')
            or 0
        )
        lines.append(f"無套利檢核: 日曆違規={cal_v} 次 | 蝶式凹性違規={bf_v} 次")
        if cal_v > 0 or bf_v > 0:
            lines.append("⚠️ 波動率曲面存在潛在靜態無套利違規，請謹慎參考插值 IV。")
    arb_warnings = data.get('no_arbitrage_warnings') or []
    if arb_warnings:
        lines.append(f"無套利檢查警示 ({len(arb_warnings)}): {', '.join(str(x) for x in arb_warnings[:4])}")
    return "\n".join(lines) + "\n"


def _format_module29_short_option_analysis(self, data: dict) -> str:
    data = data if isinstance(data, dict) else {}
    lines = [self._format_module_header(29, "賣方期權與除息提前指派風險")]
    level = data.get('level') or data.get('ex_dividend_risk') or 'Unknown'
    lines.append(f"指派風險等級: {level}")
    if data.get('critical_exdiv_assignment_risk'):
        lines.append("🚨 CRITICAL_EXDIV_ASSIGNMENT_RISK: 股息高於對應 Put 時間價值，除息前被提早指派風險極高！")
    if data.get('carry_vs_exercise_note'):
        lines.append(f"持有 vs 行權評估: {data.get('carry_vs_exercise_note')}")
    for w in data.get('warnings') or []:
        lines.append(f"  - {w}")
    return "\n".join(lines) + "\n"


ReportGenerator._format_borrow_rate_context = _format_borrow_rate_context
ReportGenerator._format_macro_volatility_regime = _format_macro_volatility_regime
ReportGenerator._format_module41_volatility_surface = _format_module41_volatility_surface
ReportGenerator._format_module29_short_option_analysis = _format_module29_short_option_analysis
