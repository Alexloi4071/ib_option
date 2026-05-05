import json

import data_layer.data_fetcher as data_fetcher_module

from data_layer.data_fetcher import DataFetcher


def test_get_historical_iv_uses_local_observed_history_before_hv_proxy(tmp_path, monkeypatch):
    output_root = tmp_path / 'output'
    report_dir = output_root / 'TQQQ' / 'json'
    report_dir.mkdir(parents=True)

    base_values = [
        (0.70, 0.68),
        (0.69, 0.67),
        (0.68, 0.66),
        (0.71, 0.69),
        (0.72, 0.70),
        (0.67, 0.65),
        (0.66, 0.64),
        (0.65, 0.63),
        (0.64, 0.62),
        (0.63, 0.61),
    ]

    for index, (call_iv, put_iv) in enumerate(base_values):
        payload = {
            'metadata': {
                'generated_at': f'2026-04-0{1 + (index // 5)}T0{index}:00:00',
                'ticker': 'TQQQ',
            },
            'calculations': {
                'module17_implied_volatility': {
                    'call': {'implied_volatility': call_iv},
                    'put': {'implied_volatility': put_iv},
                }
            },
        }
        report_path = report_dir / f'report_TQQQ_2026040{1 + (index // 5)}_{index:06d}.json'
        report_path.write_text(json.dumps(payload), encoding='utf-8')

    monkeypatch.setattr(data_fetcher_module.settings, 'OUTPUT_DIR', str(output_root))

    class ShouldNotCallTicker:
        def __init__(self, ticker):
            raise AssertionError('yfinance fallback should not run when local history is available')

    monkeypatch.setattr(data_fetcher_module.yf, 'Ticker', ShouldNotCallTicker)

    fetcher = DataFetcher.__new__(DataFetcher)
    fetcher.last_historical_iv_details = {}
    fetcher.enable_local_observed_iv_history = True

    series = DataFetcher.get_historical_iv(fetcher, 'TQQQ', days=252)

    assert series is not None
    details = series.attrs['historical_iv_details']

    assert details['mode'] == 'local_observed_iv'
    assert details['source'] == 'local_report_history_atm_iv'
    assert details['supports_iv_rank'] is False
    assert details['data_points'] == 10
    assert details['data_points_required'] == 200
    assert round(float(series.iloc[0]), 4) == 0.6900
