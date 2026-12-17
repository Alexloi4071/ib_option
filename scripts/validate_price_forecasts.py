"""Validate frozen price forecasts; optionally fetch IBKR daily bars once/ticker.

Sources and canonical option-trade labels remain immutable. Older scans can
support an explicitly retrospective interval reconstruction, never a fabricated
prospectively saved forecast or verified option fill.
"""
from __future__ import annotations

import argparse
import math
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from calculation_layer.forecast_outcome_validation import (
    aware_time, build_forecast_validation_records, evaluate_forecast_record, summarize_forecast_outcomes,
)
from calculation_layer.paper_rth_scheduler import _json_safe
from output_layer.output_manager import write_text_atomic


def positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a whole number") from exc
    if number <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return number


def valid_port(value: str) -> int:
    number = positive_int(value)
    if number > 65535:
        raise argparse.ArgumentTypeError("must be between 1 and 65535")
    return number


def valid_client_id(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a whole number") from exc
    if not 0 <= number <= 2147483647:
        raise argparse.ArgumentTypeError("must be between 0 and 2147483647")
    return number


def non_negative_finite_float(value: str) -> float:
    try:
        number = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a number") from exc
    if not math.isfinite(number) or number < 0:
        raise argparse.ArgumentTypeError("must be finite and zero or greater")
    return number


def collect_daily_history(
    tickers: list[str], *, client_id: int = 1506, ibkr_mode: str | None = None,
    ibkr_host: str | None = None, ibkr_port: int | None = None,
) -> dict:
    from data_layer.ibkr_client import IBKRClient, validate_ibkr_session_target
    from calculation_layer.trading_context import prepare_daily_candles, candle_evidence
    import logging
    wrapper_logger = logging.getLogger('ib_insync.wrapper')
    previous_wrapper_level = wrapper_logger.level
    wrapper_logger.setLevel(logging.WARNING)
    result = {'source': 'IBKR', 'mode': ibkr_mode, 'ibkr_session_stated_by_user': ibkr_mode,
              'read_only': True, 'order_submitted': False,
              'tickers': {}, 'fetch_counts': {}, 'errors': [], 'client_count': 1}
    if ibkr_mode not in {'live', 'paper'}:
        result['status'] = 'connection_not_attempted'
        result['errors'].append({'reason': 'no_ibkr_mode_stated'})
        return result
    target = validate_ibkr_session_target(
        mode=ibkr_mode, host=ibkr_host, port=ibkr_port,
    )
    client = IBKRClient(
        host=target['host'], port=target['port'], mode=target['mode'], client_id=client_id,
    )
    client.max_connection_attempts = 1
    client.ib.RequestTimeout = 20
    try:
        if not client.connect(timeout=10, market_data_type=1):
            result['status'] = 'connection_unavailable'
            result['errors'].append({'reason': client.last_error or 'IBKR Paper connection unavailable'})
            return result
        result['connection'] = {'host': client.host, 'port': client.port, 'client_id': client.client_id,
                                'is_rth': client.is_rth()}
        for ticker in sorted(set(tickers)):
            result['fetch_counts'][ticker] = 1
            try:
                frame = client.get_historical_data(ticker, period='1y', interval='1d', request_timeout=20)
                frame, metadata = prepare_daily_candles(frame, evaluation_time=datetime.now(timezone.utc))
                result['tickers'][ticker] = candle_evidence(frame, metadata)
                result['tickers'][ticker]['metadata'].update({
                    'request': 'IBKR historical TRADES, 1 day, useRTH=True',
                    'corporate_action_basis': 'provider_history_not_independently_verified',
                })
                if frame.empty:
                    result['errors'].append({'ticker': ticker, 'reason': 'no_valid_completed_daily_bars'})
            except Exception as exc:
                result['errors'].append({'ticker': ticker, 'reason': f'{type(exc).__name__}: {exc}'})
        result['status'] = 'partial' if result['errors'] else 'collected'
        return result
    finally:
        client.disconnect()
        result['disconnected'] = True
        result['collected_at'] = datetime.now(timezone.utc).isoformat()
        wrapper_logger.setLevel(previous_wrapper_level)


def render_validation(report: dict) -> str:
    summary = report['summary']
    counts = summary['status_counts']
    history = report.get('history') or {}
    lines = ['價格預測與後續結果驗證', '=' * 64,
             f"驗證時點（UTC）：{report['as_of']}",
             f"IBKR 用戶聲明工作階段：{history.get('ibkr_session_stated_by_user') or '未提供'}",
             f"IBKR 連線工作階段：{history.get('mode') or 'unknown'}；連線狀態：{history.get('status') or '未提供'}",
             f"去重後價格預測：{summary['unique_prediction_count']}；"
             f"已核對到期結果：{counts.get('evaluated', 0)}；等待到期：{counts.get('pending', 0)}；"
             f"缺結果資料：{counts.get('unavailable', 0)}。",
             '價格預測按股票／到期日／模型／時點計一次，沒有把每個行使價都當獨立價格樣本。',
             '實際期權交易勝率：未提供。未修改原始報告、推薦結果或正式交易標籤。', '',
             '覆蓋率核對（排除同一股票的重疊持有期間）',
             '模型 | 記錄來源 | 名義覆蓋率 | 非重疊樣本 | 實際覆蓋率 | 95%統計區間']
    origins = {'saved_during_analysis': '分析時保存', 'offline_recalculation': '離線重算保存',
               'reconstructed_from_saved_inputs': '由舊輸入事後重建'}
    for metric in summary['coverage_metrics']:
        coverage = metric['observed_coverage_nonoverlapping']
        band = metric['wilson_interval_95']
        lines.append(f"{'市場IV' if metric['model'] == 'market_iv' else '波動率預測'} | "
                     f"{origins.get(metric['prediction_origin'], metric['prediction_origin'])} | "
                     f"{metric['nominal_coverage']:.0%} | {metric['nonoverlapping_sample_count']} | "
                     f"{coverage:.2%} | {band[0]:.2%}～{band[1]:.2%}")
    if not summary['coverage_metrics']:
        lines.append('尚無到期且具備準確到期交易日收市價的預測，不能計算實際覆蓋率。')
    lines.extend(['', '各預測結果'])
    for result in report['results']:
        state = {'pending': '等待到期', 'evaluated': '已核對收市價', 'unavailable': '缺結果資料'}.get(result['status'], result['status'])
        lines.append(f"  {result['ticker']}／{result['expiration']}／{result['model']}：{state}；"
                     f"預測於 {result['prediction_time']}。")
        if result.get('terminal_stock_price') is not None:
            lines.append(f"    到期日RTH收市：{result['terminal_stock_price']:.4f} 美元。")
        if result.get('reason'):
            lines.append('    原因：' + {'forecast_horizon_not_finished': '預測期限尚未完結',
                                       'exact_expiry_session_close_missing': '缺少準確到期交易日的完整收市價'}.get(result['reason'], result['reason']))
    lines.extend(['', '判讀與限制',
                  '名義68%不等於已驗證68%勝率；先看實際有多少到期價格落在原先保存的上下限。',
                  '同一覆蓋率另保存區間分數：同時評估區間寬度與越界誤差；不同模型版本分開統計。',
                  '觸及行使價不等於到期獲利；JSON把觸價、理論到期毛損益及已知成本後損益分開保存。',
                  '日線無法確定預測當天的最高／最低價發生在預測前或後時，觸價結果保持未知。',
                  '理論到期損益代理值假設未提前行使／指派，不證明期權實際成交或真實交易獲利。',
                  '舊資料事後重建區間只作診斷，與分析當時已保存的預測分開統計。',
                  '已排除同股票重疊期限，但不同股票和市況仍可能相關；樣本小時95%統計區間會很寬。',
                  f"最少非重疊樣本門檻：{summary['minimum_nonoverlapping_samples']}；本次沒有擬合或宣稱完成校準。"])
    if report.get('skipped'):
        lines.extend(['', f"未能建立預測：{len(report['skipped'])} 項；缺參照價、時區或波動率等理由詳見JSON。"])
    if report.get('history', {}).get('errors'):
        lines.extend(['', 'IBKR歷史資料有缺項，詳見保存的歷史數據檔；沒有以其他日期的收市價替代。'])
    return '\n'.join(lines) + '\n'


def validate_sources(sources: list[Path], *, history: dict, as_of: str,
                     total_cost_per_contract: float | None = None) -> dict:
    if aware_time(as_of) is None:
        raise ValueError('as_of must include a timezone')
    forecasts, skipped, source_records = [], [], []
    for path in sources:
        raw = path.read_bytes()
        payload = json.loads(raw.decode('utf-8-sig'))
        evidence = payload.get('forecast_validation')
        if not isinstance(evidence, dict) or not evidence.get('records'):
            evidence = build_forecast_validation_records(payload, origin='reconstructed_from_saved_inputs')
        forecasts.extend(evidence.get('records') or [])
        skipped.extend({'source': str(path), **row} for row in evidence.get('skipped') or [])
        source_records.append({'file': str(path), 'sha256': hashlib.sha256(raw).hexdigest(),
                               'forecast_record_count': len(evidence.get('records') or [])})
    results = []
    for forecast in forecasts:
        result = evaluate_forecast_record(forecast, (history.get('tickers') or {}).get(forecast.get('ticker')),
                                         as_of=as_of, total_cost_per_contract=total_cost_per_contract)
        results.append(result)
    return {'schema_version': 'price_forecast_validation_v1', 'as_of': as_of,
            'sources': source_records, 'predictions': forecasts, 'results': results,
            'summary': summarize_forecast_outcomes(results), 'skipped': skipped,
            'history': {key: value for key, value in history.items() if key != 'tickers'},
            'read_only': True, 'orders_submitted': False, 'canonical_trade_labels_changed': False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sources', nargs='+', type=Path, required=True)
    parser.add_argument('--history-json', type=Path)
    parser.add_argument('--collect-ibkr-history', action='store_true')
    parser.add_argument('--ibkr-mode', choices=('live', 'paper'), default=None)
    parser.add_argument('--ibkr-host', default=None)
    parser.add_argument('--ibkr-port', type=valid_port, default=None)
    parser.add_argument('--client-id', type=valid_client_id, default=1506)
    parser.add_argument('--as-of', default=None)
    parser.add_argument('--total-cost-per-contract', type=non_negative_finite_float, default=None)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if bool(args.history_json) == args.collect_ibkr_history:
        parser.error('Choose exactly one of --history-json or --collect-ibkr-history')
    if args.collect_ibkr_history and args.ibkr_mode is None:
        parser.error('--collect-ibkr-history requires a stated --paper or --live mode')
    protected = {path.resolve() for path in args.sources}
    if args.history_json:
        protected.add(args.history_json.resolve())
    report_path = args.output.with_suffix('.txt')
    history_path = args.output.with_name(args.output.stem + '_history.json')
    outputs = (args.output, report_path, history_path) if args.collect_ibkr_history else (args.output, report_path)
    if any(path.resolve() in protected for path in outputs):
        parser.error('Output paths must be separate from source evidence')
    if len({path.resolve() for path in outputs}) != len(outputs):
        parser.error('JSON, text, and history output paths must be separate')
    if args.collect_ibkr_history:
        tickers = set()
        for source in args.sources:
            payload = json.loads(source.read_text(encoding='utf-8-sig'))
            tickers.update(str(key).partition(':')[0] for key in (payload.get('snapshots') or {}))
            tickers.update(record['ticker'] for record in (payload.get('forecast_validation') or {}).get('records') or [])
        history = collect_daily_history(
            sorted(tickers), client_id=args.client_id, ibkr_mode=args.ibkr_mode,
            ibkr_host=args.ibkr_host, ibkr_port=args.ibkr_port,
        )
        write_text_atomic(history_path, json.dumps(_json_safe(history), ensure_ascii=False, indent=2, allow_nan=False) + '\n')
    else:
        history = json.loads(args.history_json.read_text(encoding='utf-8-sig'))
    result = validate_sources(args.sources, history=history,
                              as_of=args.as_of or datetime.now(timezone.utc).isoformat(),
                              total_cost_per_contract=args.total_cost_per_contract)
    write_text_atomic(args.output, json.dumps(_json_safe(result), ensure_ascii=False, indent=2, allow_nan=False) + '\n')
    write_text_atomic(report_path, render_validation(result))
    print(json.dumps({'output': str(args.output), 'report': str(report_path),
                      'summary': result['summary']}, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    raise SystemExit(main())
