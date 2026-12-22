import json
from datetime import date
from unittest.mock import Mock

import pandas as pd
import pytest

import data_layer.data_fetcher as data_fetcher_module
import main as main_module











from calculation_layer.strategy_recommendation import StrategyRecommender





from data_layer.data_fetcher import DataFetcher





from main import OptionsAnalysisSystem

















def test_option_chain_expiration_guard_rejects_mismatch():





    fetcher = DataFetcher.__new__(DataFetcher)





    option_chain = {





        'calls': [{'contractSymbol': 'META260406C00517500'}],





        'puts': [],





        'data_source': 'RapidAPI (test)',





    }











    result, error = fetcher._finalize_option_chain_result(option_chain, '2026-06-18', 'RapidAPI')











    assert result is None





    assert 'option_chain_source_must_be_ibkr' in error







def test_get_risk_free_rate_reuses_session_cache_after_fred_failure(tmp_path):
    class FlakyFred:
        def __init__(self):
            self.calls = 0

        def get_series(self, symbol):
            self.calls += 1
            assert symbol == 'DGS10'
            if self.calls == 1:
                return pd.Series([4.33])
            raise RuntimeError('Internal Server Error')

    fetcher = DataFetcher.__new__(DataFetcher)
    fetcher.fred_client = FlakyFred()
    fetcher._last_successful_risk_free_rate = None
    fetcher._risk_free_rate_cache_file = tmp_path / 'risk_free_rate_fred.json'

    recorded_success = []
    recorded_failure = []
    fetcher._record_fallback = lambda data_type, source, **kwargs: recorded_success.append((data_type, source))
    fetcher._record_fallback_failure = lambda data_type, source, reason: recorded_failure.append((data_type, source, reason))
    fetcher._log_attempt_path = lambda data_type: None

    first_rate = fetcher.get_risk_free_rate()
    second_rate = fetcher.get_risk_free_rate()

    assert first_rate == 4.33
    assert second_rate == 4.33
    assert recorded_failure[-1][0] == 'risk_free_rate'
    assert recorded_success[-1] == ('risk_free_rate', 'FRED session cache')

    payload = json.loads(fetcher._risk_free_rate_cache_file.read_text(encoding='utf-8'))
    assert payload['rate'] == 4.33


def test_get_risk_free_rate_uses_local_cache_when_fred_is_unavailable(tmp_path):
    from datetime import datetime, timezone
    cache_file = tmp_path / 'risk_free_rate_fred.json'
    cache_file.write_text(
        json.dumps({'rate': 4.21, 'timestamp': datetime.now(timezone.utc).isoformat(), 'source': 'FRED'}),
        encoding='utf-8',
    )

    class FailingFred:
        def get_series(self, symbol):
            raise RuntimeError('Internal Server Error')

    fetcher = DataFetcher.__new__(DataFetcher)
    fetcher.fred_client = FailingFred()
    fetcher._last_successful_risk_free_rate = None
    fetcher._risk_free_rate_cache_file = cache_file

    recorded_success = []
    fetcher._record_fallback = lambda data_type, source, **kwargs: recorded_success.append((data_type, source))
    fetcher._record_fallback_failure = lambda *args, **kwargs: None
    fetcher._log_attempt_path = lambda data_type: None

    rate = fetcher.get_risk_free_rate()

    assert rate == 4.21
    assert recorded_success[-1] == ('risk_free_rate', 'FRED local cache')


def test_get_risk_free_rate_stays_unavailable_when_no_cache_is_available(tmp_path):
    class FailingFred:
        def get_series(self, symbol):
            raise RuntimeError('Internal Server Error')

    fetcher = DataFetcher.__new__(DataFetcher)
    fetcher.fred_client = FailingFred()
    fetcher._last_successful_risk_free_rate = None
    fetcher._risk_free_rate_cache_file = tmp_path / 'missing_risk_free_rate_fred.json'

    recorded_success = []
    fetcher._record_fallback = lambda data_type, source, **kwargs: recorded_success.append((data_type, source))
    fetcher._record_fallback_failure = lambda *args, **kwargs: None
    fetcher._log_attempt_path = lambda data_type: None

    rate = fetcher.get_risk_free_rate()

    assert rate is None
    assert not recorded_success

















def test_option_chain_expiration_guard_accepts_equivalent_slash_format():

    fetcher = DataFetcher.__new__(DataFetcher)

    option_chain = {
        'calls': [{'contractSymbol': 'TSLA260618C00340000'}],
        'puts': [{'contractSymbol': 'TSLA260618P00340000'}],
        'expiration': '2026-06-18',
        'data_source': 'IBKR Snapshot (test)',
    }

    result, error = fetcher._finalize_option_chain_result(option_chain, '2026/6/18', 'IBKR Snapshot')

    assert error is None
    assert result is not None
    assert result['expiration'] == '2026-06-18'


def test_prepare_analysis_data_normalizes_requested_expiration_before_comparison():

    system = OptionsAnalysisSystem.__new__(OptionsAnalysisSystem)
    system.fetcher = Mock()

    prefetched = {
        'analysis_date': '2026-04-05',
        'expiration_date': '2026-06-18',
        'option_chain': {'calls': [], 'puts': []},
    }

    prepared = system._prepare_analysis_data(
        ticker='TSLA',
        expiration='2026/6/18',
        normalized_selected_expirations=['2026/6/18'],
        prefetched_analysis_data=prefetched,
    )

    assert prepared['expiration_date'] == '2026-06-18'
    assert prepared['requested_expiration'] == '2026-06-18'
    assert prepared['selected_expirations'] == ['2026-06-18']


def test_run_complete_analysis_ignores_ambiguous_dividend_rate_and_uses_canonical_fallback(monkeypatch):
    system = OptionsAnalysisSystem.__new__(OptionsAnalysisSystem)
    system.fetcher = Mock()
    system.fetcher.reset_runtime_caches = Mock()
    system.fetcher.get_dividend_yield = Mock(return_value=0.0)
    system.fetcher.get_discrete_dividends = Mock(return_value=None)
    system.validator = Mock()
    system.validator.validate_stock_data.return_value = True
    system._prepare_analysis_data = Mock(
        return_value={
            'analysis_date': '2026-05-05',
            'expiration_date': '2027-01-15',
            'days_to_expiration': 177,
            'current_price': 1.44,
            'implied_volatility': 30.0,
            'stock_info': {'dividend_rate': 0.2},
            'option_chain': {
                'calls': [{'strike': 1.5}],
                'puts': [{'strike': 1.5}],
            },
        }
    )

    class StopAfterDividend:
        def __init__(self, *args, **kwargs):
            raise RuntimeError('stop_after_dividend')

    monkeypatch.setattr(main_module, 'SupportResistanceCalculator', StopAfterDividend)

    result = system.run_complete_analysis(
        ticker='GPRO',
        expiration='2027-01-15',
    )

    assert result['status'] == 'error'
    assert result['message'] == 'stop_after_dividend'
    assert system._prepare_analysis_data.return_value['dividend_yield'] == 0.0
    system.fetcher.get_dividend_yield.assert_called_once_with('GPRO')
    # Redundant pre-M1 get_discrete_dividends() call was removed; dividends are fetched once via get_option_dividend_inputs().
    system.fetcher.get_discrete_dividends.assert_not_called()


def test_normalize_dividend_yield_requires_explicit_units():
    normalize = OptionsAnalysisSystem._normalize_dividend_yield
    assert normalize(0.0042, unit='decimal_ratio') == 0.0042
    assert normalize(0.2, unit='percent') == 0.002
    assert normalize(0.2, unit='decimal_ratio') == 0.2
    assert normalize(0.42) is None
    assert normalize(42.0, unit='percent') is None
    assert normalize(1.06, unit='annual_per_share', current_price=343.46) == pytest.approx(1.06 / 343.46)


def test_run_complete_analysis_normalizes_percent_style_stock_dividend_rate(monkeypatch):
    system = OptionsAnalysisSystem.__new__(OptionsAnalysisSystem)
    system.fetcher = Mock()
    system.fetcher.reset_runtime_caches = Mock()
    system.fetcher.get_dividend_yield = Mock(return_value=0.0)
    system.fetcher.get_discrete_dividends = Mock(return_value=None)
    system.validator = Mock()
    system.validator.validate_stock_data.return_value = True
    prepared_payload = {
        'analysis_date': '2026-07-06',
        'expiration_date': '2026-07-31',
        'days_to_expiration': 25,
        'current_price': 556.0,
        'implied_volatility': 20.0,
        'stock_info': {'dividend_rate': 0.42, 'dividend_rate_unit': 'percent'},
        'option_chain': {
            'calls': [{'strike': 560.0}],
            'puts': [{'strike': 560.0}],
        },
    }
    system._prepare_analysis_data = Mock(return_value=prepared_payload)

    class StopAfterDividend:
        def __init__(self, *args, **kwargs):
            raise RuntimeError('stop_after_dividend')

    monkeypatch.setattr(main_module, 'SupportResistanceCalculator', StopAfterDividend)

    result = system.run_complete_analysis(
        ticker='QQQ',
        expiration='2026-07-31',
    )

    assert result['status'] == 'error'
    assert result['message'] == 'stop_after_dividend'
    assert prepared_payload['dividend_yield'] == 0.0042
    system.fetcher.get_dividend_yield.assert_not_called()
    # Redundant pre-M1 get_discrete_dividends() call was removed; dividends are fetched once via get_option_dividend_inputs().
    system.fetcher.get_discrete_dividends.assert_not_called()


def test_intraday_phase8_availability_differentiates_vwap_and_orb_thresholds():
    system = OptionsAnalysisSystem.__new__(OptionsAnalysisSystem)
    intraday_df = pd.DataFrame(
        {
            'High': [1.0] * 8,
            'Low': [1.0] * 8,
            'Close': [1.0] * 8,
            'Volume': [100] * 8,
        }
    )

    gate = system._classify_intraday_phase8_availability(intraday_df, orb_minutes=15)

    assert gate['bar_count'] == 8
    assert gate['has_any_data'] is True
    assert gate['has_vwap_data'] is True
    assert gate['has_orb_data'] is False


def test_intraday_phase8_availability_handles_missing_intraday_data():
    system = OptionsAnalysisSystem.__new__(OptionsAnalysisSystem)

    gate = system._classify_intraday_phase8_availability(None, orb_minutes=15)

    assert gate['bar_count'] == 0
    assert gate['has_any_data'] is False
    assert gate['has_vwap_data'] is False
    assert gate['has_orb_data'] is False


def test_phase8_current_session_filter_drops_prior_session_bars():
    system = OptionsAnalysisSystem.__new__(OptionsAnalysisSystem)
    intraday_df = pd.DataFrame(
        {'Close': [10.0, 10.1]},
        index=pd.DatetimeIndex(['2026-10-23 15:59', '2026-10-26 09:30']),
    )

    current = system._filter_intraday_bars_for_session(intraday_df, date(2026, 10, 26))

    assert list(current['Close']) == [10.1]


def test_phase8_current_session_filter_converts_aware_index_to_eastern_date():
    system = OptionsAnalysisSystem.__new__(OptionsAnalysisSystem)
    intraday_df = pd.DataFrame(
        {'Close': [10.0, 10.1]},
        index=pd.DatetimeIndex([
            '2026-10-26 13:29:00+00:00',
            '2026-10-26 13:30:00+00:00',
        ]),
    )

    current = system._filter_intraday_bars_for_session(intraday_df, date(2026, 10, 26))

    assert list(current['Close']) == [10.0, 10.1]


def test_phase8_current_session_filter_uses_eastern_date_across_utc_midnight():
    system = OptionsAnalysisSystem.__new__(OptionsAnalysisSystem)
    intraday_df = pd.DataFrame(
        {'Close': [10.0, 10.1]},
        index=pd.DatetimeIndex([
            '2026-10-27 00:30:00+00:00',
            '2026-10-27 13:30:00+00:00',
        ]),
    )

    current = system._filter_intraday_bars_for_session(intraday_df, date(2026, 10, 26))

    assert list(current['Close']) == [10.0]
    assert str(current.index.tz) == 'America/New_York'


def test_normalize_expiration_text_accepts_slash_format():
    assert OptionsAnalysisSystem._normalize_expiration_text('2026/6/18') == '2026-06-18'


def test_merge_option_contract_metrics_backfills_missing_greeks_and_iv():
    option_payload = {
        'expiration': '2026/6/18',
        'delta': 0.0,
        'theta': 0.0,
        'impliedVolatility': None,
        'implied_volatility': None,
        'greeks_source': None,
        'iv_source': None,
    }

    merged = OptionsAnalysisSystem._merge_option_contract_metrics(
        option_payload,
        greeks_payload={
            'delta': 0.546475,
            'theta': -0.297195,
            'gamma': 0.005829,
            'data_source': 'Self-Calculated',
        },
        iv_payload={
            'implied_volatility': 0.44489593505859376,
            'source': 'Market IV (Finnhub)',
        },
    )

    assert merged['expiration'] == '2026-06-18'
    assert merged['delta'] == 0.546475
    assert merged['theta'] == -0.297195
    assert merged['gamma'] == 0.005829
    assert merged['impliedVolatility'] == 44.489593505859375
    assert merged['implied_volatility'] == 44.489593505859375
    assert merged['greeks_source'] == 'Self-Calculated'
    assert merged['iv_source'] == 'Market IV (Finnhub)'


def test_attach_day_count_context_copies_trading_and_calendar_days():
    payload = {'days_to_expiration': 50}
    enriched = OptionsAnalysisSystem._attach_day_count_context(
        payload,
        {
            'trading_days_to_expiration': 50,
            'calendar_days_to_expiration': 70,
            'day_count_basis': 'trading_days',
        },
    )

    assert enriched['trading_days_to_expiration'] == 50
    assert enriched['calendar_days_to_expiration'] == 70
    assert enriched['day_count_basis'] == 'trading_days'


def test_prepare_analysis_data_reuses_prefetched_payload_without_refetch():





    system = OptionsAnalysisSystem.__new__(OptionsAnalysisSystem)





    system.fetcher = Mock()





    prefetched = {





        'analysis_date': '2026-04-05',





        'expiration_date': '2026-06-18',





        'days_to_expiration': 53,





        'trading_days_to_expiration': 53,





        'calendar_days_to_expiration': 74,





        'day_count_basis': 'trading',





        'option_chain': {'calls': [{'strike': 575.0}], 'puts': []},





    }











    prepared = system._prepare_analysis_data(





        ticker='META',





        expiration='2026-06-18',





        normalized_selected_expirations=['2026-06-18'],





        prefetched_analysis_data=prefetched,





    )











    system.fetcher.get_complete_analysis_data.assert_not_called()





    assert prepared['requested_expiration'] == '2026-06-18'





    assert prepared['selected_expirations'] == ['2026-06-18']
    prepared['option_chain']['calls'][0]['strike'] = 580.0
    assert prefetched['option_chain']['calls'][0]['strike'] == 575.0


def test_option_chain_can_skip_secondary_fallbacks_when_requested():
    fetcher = DataFetcher.__new__(DataFetcher)
    fetcher.use_ibkr = False
    fetcher.ibkr_client = None
    fetcher.get_stock_info = lambda ticker: {}

    result = fetcher.get_option_chain(
        'TSLA',
        '2026-06-18',
        allow_fallback_to_secondary=False,
    )

    assert result is None




























def test_strategy_volatility_context_preserves_missing_iv_rank():





    system = OptionsAnalysisSystem.__new__(OptionsAnalysisSystem)





    system.analysis_results = {





        'module18_historical_volatility': {





            'iv_hv_comparison': {'iv_hv_ratio': 0.85},





            'iv_rank_details': {'error': 'insufficient history'},





        }





    }











    context = system._get_strategy_volatility_context()











    assert context['iv_hv_ratio'] == 0.85





    assert context['iv_rank'] is None





    assert context['iv_percentile'] is None

















def test_strategy_recommender_does_not_fabricate_iv_rank_50_when_missing():





    recommender = StrategyRecommender()











    recommendations = recommender.recommend(





        current_price=100.0,





        iv_rank=None,





        iv_percentile=None,





        iv_hv_ratio=1.0,





        support_level=90.0,





        resistance_level=110.0,





        trend='Down',





        valuation='Fair',





        days_to_expiry=45,





    )











    joined_reasoning = ' '.join(





        reason





        for recommendation in recommendations





        for reason in recommendation.reasoning





    )











    assert 'IV Rank 50%' not in joined_reasoning





    assert 'IV Rank/Percentile unavailable' in joined_reasoning or 'IV Rank missing' in joined_reasoning













def test_strategy_recommender_withholds_rr_without_live_option_prices():

    recommender = StrategyRecommender()

    recommendations = recommender.recommend(
        current_price=100.0,
        iv_rank=10.0,
        iv_percentile=12.0,
        iv_hv_ratio=0.75,
        support_level=95.0,
        resistance_level=110.0,
        trend='Up',
        valuation='Fair',
        days_to_expiry=45,
    )

    long_call = next(rec for rec in recommendations if rec.strategy_name == 'Long Call')

    assert long_call.risk_reward_ratio is None
    assert long_call.max_profit is None
    assert long_call.max_loss is None
    assert long_call.risk_model == 'requires_live_option_pricing'
    assert long_call.pricing_requirements.startswith('Resolve final strike')
    assert any('Risk/reward is withheld here' in item for item in long_call.reasoning)


def test_get_historical_iv_marks_hv_proxy_metadata(monkeypatch):



    history = pd.DataFrame(



        {



            'Close': [100 + (i * 0.15) + ((-1) ** i) * 0.35 for i in range(340)]



        }



    )







    class FakeTicker:



        def history(self, period):



            return history







    monkeypatch.setattr(data_fetcher_module.yf, 'Ticker', lambda ticker: FakeTicker())







    fetcher = DataFetcher.__new__(DataFetcher)



    fetcher.last_historical_iv_details = {}







    series = DataFetcher.get_historical_iv(fetcher, 'META', days=252)







    assert series is not None



    details = series.attrs['historical_iv_details']



    assert details['mode'] == 'hv_proxy'



    assert details['supports_iv_rank'] is False



    assert 'Do not compute IV Rank/Percentile' in details['message']




def test_module31_sentiment_unavailable_when_oi_and_volume_ratios_missing():
    system = OptionsAnalysisSystem.__new__(OptionsAnalysisSystem)

    payload = system._build_module31_put_call_ratio_payload(
        {
            'pcr_oi': None,
            'pcr_oi_status': 'unavailable',
            'pcr_oi_reason': 'Put/Call OI ratio unavailable: option chain missing open interest data',
            'pcr_volume': None,
            'pcr_volume_status': 'unavailable',
            'pcr_volume_reason': 'Put/Call volume ratio unavailable: option chain missing volume data',
        }
    )

    assert payload['sentiment'] == 'Unavailable'
    assert payload['sentiment_basis'] is None
    assert 'unavailable' in payload['sentiment_reason'].lower()


def test_module11_parity_context_aligns_display_fields_to_module19():
    system = OptionsAnalysisSystem.__new__(OptionsAnalysisSystem)

    result = system._run_module11_with_parity_context(
        parity_result={
            'deviation': 0.0,
            'arbitrage_opportunity': False,
            'strategy': 'No arbitrage',
        },
        stock_price=44.10,
        strike_price=44.0,
        call_premium=1.25,
        put_premium=1.15,
        risk_free_rate=0.04,
        time_to_expiration=30 / 365,
        dividend_yield=0.0,
    )

    assert result is not None
    assert result['arbitrage_opportunity'] is False
    assert result['synthetic_price'] == 44.10
    assert result['difference'] == 0.0


def test_strategy_recommendation_strikes_are_cleared_when_module22_is_skipped():
    system = OptionsAnalysisSystem.__new__(OptionsAnalysisSystem)
    system.analysis_results = {
        'module22_optimal_strike': {
            'status': 'skipped',
            'reason': 'overnight session',
        }
    }

    synced = system._synchronize_strategy_recommendation_strikes(
        [
            {
                'strategy_name': 'Long Put',
                'suggested_strike': 44.0,
                'reasoning': ['directional setup confirmed'],
            }
        ]
    )

    assert synced[0]['suggested_strike'] is None
    assert any('Module 22 skipped' in reason for reason in synced[0]['reasoning'])



def test_strategy_report_formatter_omits_strike_when_suggested_strike_is_none(tmp_path):
    from output_layer.report_generator import ReportGenerator

    generator = ReportGenerator(output_dir=str(tmp_path))
    text = generator._format_strategy_recommendations(
        [
            {
                'strategy_name': 'Long Put',
                'direction': 'Bearish',
                'confidence': 'High',
                'reasoning': ['Module 22 skipped; executable strike withheld until a tradable session is available'],
                'suggested_strike': None,
            }
        ]
    )

    assert '?????' not in text
