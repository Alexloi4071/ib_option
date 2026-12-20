import json
import math
from datetime import date, datetime

import pytest

from calculation_layer.intraday_session import EASTERN
from data_layer.data_fetcher import DataFetcher
from data_layer.option_pricing_inputs import (
    explicit_option_rate, fetch_treasury_curve, match_treasury_rate, select_dividend_inputs,
)


def curve(day='2026-11-16'):
    return {'source': 'FRED_H15_Treasury_CMT', 'observed_at': '2026-11-17T10:00:00Z',
            'observations': [{'as_of': day, 'yields_percent': {
                'DGS1MO': 3.6, 'DGS3MO': 4.2, 'DGS6MO': 4.5, 'DGS1': 4.8,
                'DGS2': 5.1, 'DGS5': 5.4, 'DGS10': 5.7,
            }}]}


def test_curve_fetch_batches_tenors_and_retains_source_date():
    calls = []

    def get(url, **kwargs):
        calls.append((url, kwargs))
        class Response:
            text = 'observation_date,DGS1MO,DGS3MO\n2026-11-13,3.6,4.2\n2026-11-16,.,4.3\n'
            def raise_for_status(self):
                pass
        return Response()

    result = fetch_treasury_curve(as_of=date(2026, 11, 17), get=get)
    assert len(calls) == 1
    assert calls[0][1]['params']['id'].split(',') == ['DGS1MO', 'DGS3MO', 'DGS6MO', 'DGS1', 'DGS2', 'DGS5', 'DGS10']
    assert result['observations'][0]['as_of'] == '2026-11-13'
    assert 'DGS1MO' not in result['observations'][1]['yields_percent']


@pytest.mark.parametrize('t', [30/365, 0.15, 0.25, 0.5, 1.0, 1.5, 5.0])
def test_matched_rate_has_consistent_percent_units_and_discount(t):
    result = match_treasury_rate(curve(), horizon_years=t, valuation_date=date(2026, 11, 17))
    assert result['pricing_eligible']
    assert result['rate_percent'] == pytest.approx(100 * result['rate_decimal'])
    assert result['discount_factor'] == pytest.approx(math.exp(-result['rate_decimal'] * t))
    assert not result['is_zero_curve']
    assert result['as_of'] == '2026-11-16'
    if t == 0.25:
        assert result['discount_factor'] == pytest.approx(1 / (1 + .042 * .25))
    if t == 1:
        assert result['discount_factor'] == pytest.approx(1 / (1 + .048/2)**2)


def test_log_discount_interpolation_has_independent_numerical_oracle():
    result = match_treasury_rate(curve(), horizon_years=1/6, valuation_date=date(2026, 11, 17))
    assert result['discount_factor'] == pytest.approx(math.sqrt(1/(1+.036/12) * 1/(1+.042/4)))


@pytest.mark.parametrize('day,reason', [('2026-11-18', 'no_common_nonfuture_observation_for_bracket'),
                                       ('2026-11-01', 'treasury_observation_stale')])
def test_future_or_stale_source_dates_fail_even_with_fresh_download(day, reason):
    result = match_treasury_rate(curve(day), horizon_years=.15, valuation_date=date(2026, 11, 17))
    assert result['rate_decimal'] is None
    assert result['reason'] == reason


def test_curve_never_combines_different_dates_to_fill_missing_bracket():
    raw = curve()
    raw['observations'][0]['yields_percent'].pop('DGS1MO')
    raw['observations'].append({'as_of': '2026-11-13', 'yields_percent': {'DGS1MO': 3.6}})
    assert not match_treasury_rate(raw, horizon_years=.15, valuation_date=date(2026, 11, 17))['pricing_eligible']


def test_multiple_expiries_fetch_curve_once_and_use_their_own_horizons(tmp_path):
    fetcher = DataFetcher.__new__(DataFetcher)
    fetcher.reset_runtime_caches()
    calls = []
    fetcher._option_curve_cache_file = tmp_path / 'curve.json'
    fetcher._option_curve_loader = lambda **kw: calls.append(kw) or curve()
    now = datetime(2026, 11, 17, 10, tzinfo=EASTERN)
    short = fetcher.get_option_pricing_rate('2026-12-18', now=now)
    longer = fetcher.get_option_pricing_rate('2027-02-19', now=now)
    assert len(calls) == 1
    assert short['rate_decimal'] != longer['rate_decimal']
    assert short['horizon_years'] < longer['horizon_years']
    ledger = fetcher.get_runtime_fetch_ledger()
    assert ledger['_runtime_option_curve_cache:2026-11-17']['fetch_count'] == 1
    assert ledger['_runtime_option_curve_cache:2026-11-17']['cache_hit_count'] == 1


def test_disk_fallback_keeps_observation_date_and_fails_stale(tmp_path):
    fetcher = DataFetcher.__new__(DataFetcher)
    fetcher._option_curve_cache_file = tmp_path / 'curve.json'
    fetcher._option_curve_cache_file.write_text(json.dumps(curve('2026-10-30')))
    def fail(**kw):
        raise TimeoutError('bounded network timeout')
    fetcher._option_curve_loader = fail
    result = fetcher.get_option_pricing_rate('2026-12-18', now=datetime(2026, 11, 17, 10, tzinfo=EASTERN))
    assert result['retrieval_status'] == 'cached_after_fetch_failure'
    assert result['as_of'] == '2026-10-30'
    assert result['rate_decimal'] is None


def test_zero_user_rate_is_valid_and_percentage_is_converted_once():
    assert explicit_option_rate(0, expiration='2026-12-18')['rate_decimal'] == 0
    assert explicit_option_rate(4.5, expiration='2026-12-18')['rate_decimal'] == .045
    with pytest.raises(ValueError):
        explicit_option_rate(float('nan'), expiration='2026-12-18')


def test_dividends_use_only_known_events_within_exact_horizon_and_deduplicate():
    event = {'ex_date': '2026-11-20', 'amount': .25, 'status': 'provider_reported_next'}
    result = select_dividend_inputs([event, event, {'ex_date': '2026-12-20', 'amount': .3, 'status': 'projected'},
                                     {'ex_date': '2027-02-20', 'amount': .4, 'status': 'issuer_confirmed'}],
                                    valuation_time=datetime(2026, 11, 17, 12, tzinfo=EASTERN), horizon_years=31/365)
    assert result['schedule'] == [(2.5/365, .25)]
    assert not result['complete_schedule_confirmed']
    assert not result['projection_used']


def test_curve_fetch_falls_back_to_us_treasury_csv_when_fred_403():
    calls = []

    def get(url, **kwargs):
        calls.append(url)
        class Response:
            def __init__(self, status_code, text):
                self.status_code = status_code
                self.text = text
            def raise_for_status(self):
                if self.status_code >= 400:
                    raise RuntimeError(f'{self.status_code} Forbidden')

        if 'fred.stlouisfed.org' in url:
            return Response(403, '')
        return Response(
            200,
            'Date,"1 Mo","3 Mo","6 Mo","1 Yr","2 Yr","5 Yr","10 Yr"\n'
            '12/18/2026,4.31,4.42,4.61,4.74,4.81,4.82,4.98\n',
        )

    result = fetch_treasury_curve(as_of=date(2026, 12, 20), get=get)
    assert len(calls) == 2
    assert 'fred.stlouisfed.org' in calls[0]
    assert 'home.treasury.gov' in calls[1]
    assert result['source'] == 'US_Treasury_Daily_Par_Yield_Curve'
    assert result['fallback_from'] == 'FRED_H15_Treasury_CMT'
    assert result['observations'][-1]['as_of'] == '2026-12-18'
    assert result['observations'][-1]['yields_percent']['DGS1MO'] == 4.31
    assert result['observations'][-1]['yields_percent']['DGS10'] == 4.98



def test_dividend_conflict_is_withheld_rather_than_double_counted():
    result = select_dividend_inputs([{'ex_date': '2026-11-20', 'amount': x, 'status': 'provider_reported_next'}
                                    for x in (.25, .3)], valuation_time=datetime(2026, 11, 17, tzinfo=EASTERN), horizon_years=.2)
    assert result['schedule'] == []
    assert len(result['rejected_events']) == 2


def test_ex_date_today_has_already_adjusted_spot_and_empty_is_not_confirmed_zero():
    result = select_dividend_inputs([{'ex_date': '2026-11-17', 'amount': .25, 'status': 'provider_reported_next'}],
                                    valuation_time=datetime(2026, 11, 17, 10, tzinfo=EASTERN), horizon_years=.2)
    assert result['schedule'] == []
    assert result['schedule_status'] == 'unavailable_not_confirmed_zero'


def test_expiry_and_dividend_act365_measure_elapsed_time_across_dst():
    from utils.options_calendar import time_to_option_expiration_years
    valuation = datetime(2026, 10, 30, 16, tzinfo=EASTERN)
    horizon = time_to_option_expiration_years('2026-11-06', now=valuation)
    assert horizon == pytest.approx((7*24+1)/(365*24))
    result = select_dividend_inputs([{'ex_date': '2026-11-06', 'amount': .25, 'status': 'provider_reported_next'}],
                                    valuation_time=valuation, horizon_years=10/365)
    assert result['schedule'][0][0] == pytest.approx((6*24+9)/(365*24))
