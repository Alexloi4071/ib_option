"""H-01 acceptance tests: all-providers-down yields no fabricated numeric defaults."""

from unittest.mock import patch

import pandas as pd
import pytest

from calculation_layer.entry_exit_timing import evaluate_entry_exit_timing
from calculation_layer.module14_monitoring_posts import MonitoringPostsCalculator
from calculation_layer.module20_fundamental_health import FundamentalHealthCalculator
from calculation_layer.module21_momentum_filter import MomentumFilter
from calculation_layer.module23_dynamic_iv_threshold import DynamicIVThresholdCalculator
from calculation_layer.module42_volatility_forecast import VolatilityForecastEnsemble
from data_layer.alpha_vantage_client import AlphaVantageClient
from data_layer.dark_pool_analyzer import DarkPoolAnalyzer
from data_layer.data_fetcher import DataFetcher
from data_layer.massive_api_client import MassiveAPIClient
from output_layer.report_generator import ReportGenerator


def test_h01_all_providers_down_no_fabricated_numbers(tmp_path):
    # 1. DataFetcher fallback when stock_info and historical data are unavailable.
    fetcher = DataFetcher(use_ibkr=False)
    with patch.object(fetcher, 'get_stock_info', return_value=None), \
         patch.object(fetcher, 'get_historical_data', return_value=None):
        assert fetcher.get_complete_analysis_data('ZZZZ') is None

    # 2. AlphaVantage quote/overview preserve missing fields as None.
    av = AlphaVantageClient(api_key='dummy-key')
    with patch.object(av, '_make_request', return_value={'Global Quote': {'05. price': '100.0'}}):
        quote = av.get_quote('ZZZZ')
    assert quote is not None
    assert quote['open'] is None and quote['high'] is None and quote['low'] is None
    assert quote['volume'] is None and quote['previous_close'] is None

    with patch.object(av, '_make_request', return_value={'Symbol': 'ZZZZ'}):
        overview = av.get_company_overview('ZZZZ')
    assert overview is not None
    assert overview['pe_ratio'] is None and overview['beta'] is None and overview['eps'] is None

    # 3. Massive API preserves missing numeric fields as None.
    massive = MassiveAPIClient(api_key='dummy-key')
    with patch.object(massive, '_make_request', return_value={'price': 100.0}):
        m_quote = massive.get_quote('ZZZZ')
    assert m_quote is not None
    assert m_quote['open'] is None and m_quote['high'] is None and m_quote['low'] is None

    with patch.object(massive, '_make_request', return_value={'name': 'Test Corp'}):
        m_info = massive.get_company_info('ZZZZ')
    assert m_info is not None
    assert m_info['pe_ratio'] is None and m_info['beta'] is None and m_info['market_cap'] is None

    # 4. DarkPoolAnalyzer unavailable snapshot returns unavailable/None, not 0/neutral.
    dp = DarkPoolAnalyzer().analyze({'ticker': 'ZZZZ', 'data_quality': 'unavailable'})
    assert dp.signal_type == 'unavailable'
    assert dp.confidence is None
    assert dp.dp_ratio is None

    # 5. Module 23 with no historical IV and no VIX does not fabricate VIX=20 thresholds.
    iv_res = DynamicIVThresholdCalculator().calculate_thresholds(current_iv=30.0, historical_iv=None, vix=None)
    assert iv_res.status == 'unavailable'
    assert iv_res.high_threshold is None
    assert iv_res.low_threshold is None
    assert iv_res.median_iv is None

    # 6. Module 21 with <63 rows does not fabricate 3m=1m or neutral 0.5 component scores.
    short_df = pd.DataFrame({
        'Close': [100.0 + i * 0.5 for i in range(35)],
        'Volume': [1000] * 35,
    })
    mom = MomentumFilter().calculate('ZZZZ', historical_data=short_df, benchmark_data=None)
    assert mom.price_change_3m is None
    assert mom.rs_vs_spy is None
    assert mom.relative_strength is None

    # 7. Entry/exit timing with all inputs missing returns unavailable, not ready.
    timing = evaluate_entry_exit_timing()
    assert timing['status'] == 'unavailable'
    assert timing['entry_action'] == 'unavailable'
    assert 'insufficient_timing_inputs' in timing['reasons']

    # 8. Module 20 with all metrics missing returns unavailable/None, not 0/100 D.
    health = FundamentalHealthCalculator().calculate(
        ticker='ZZZZ', peg_ratio=None, roe=None, profit_margin=None, debt_eq=None, inst_own=None
    )
    assert health.status == 'unavailable'
    assert health.health_score is None
    assert health.max_score is None
    assert health.grade == '未提供'

    # 9. Module 14 with missing VIX/dates returns 未評估 instead of OK 正常 / VIX=40.
    posts = MonitoringPostsCalculator().calculate(
        stock_price=100.0, option_premium=2.0, iv=25.0, delta=None,
        open_interest=500, volume=100, bid_ask_spread=0.05, atr=2.0, vix=None,
        dividend_date='', earnings_date='', expiration_date='',
    )
    assert '未評估' in posts.post3_iv_status
    assert '未評估' in posts.post9_dividend_date_status
    assert '未評估' in posts.post10_earnings_date_status
    assert '未評估' in posts.post11_expiration_date_status
    assert '未評估' in posts.post12_vix_status

    # 10. Module 42 with no volatility input remains unavailable.
    fc = VolatilityForecastEnsemble().forecast(
        current_iv=None, module18={}, volatility_surface={}, surface_context={}, module27={}
    )
    assert fc['status'] == 'unavailable'
    assert fc['forecast_volatility'] is None

    # 11. ReportGenerator Module 15 formatter prints 未提供 when values are missing.
    rg = ReportGenerator(output_dir=str(tmp_path))
    m15_text = rg._format_module15_black_scholes({'parameters': {}, 'call': {}, 'put': {}})
    assert '波動率: 未提供' in m15_text
    assert '理論價格: 未提供' in m15_text
    assert '$0.00' not in m15_text
    assert '0.00%' not in m15_text
