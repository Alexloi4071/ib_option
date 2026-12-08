from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest

from calculation_layer.american_option_pricer import AmericanOptionPricer
from calculation_layer.module16_greeks import GreeksCalculator
from calculation_layer.module17_implied_volatility import ImpliedVolatilityCalculator
from calculation_layer.intraday_session import EASTERN
from data_layer.data_fetcher import DataFetcher
from utils.options_calendar import next_standard_monthly_expiration


def _fetcher_with_real_calculators(monkeypatch):
    fetcher = DataFetcher.__new__(DataFetcher)
    fetcher.iv_calculator = ImpliedVolatilityCalculator()
    fetcher.greeks_calculator = GreeksCalculator()
    monkeypatch.setattr(fetcher, "get_option_pricing_rate", lambda *args, **kw: {"rate_decimal": .05, "pricing_eligible": True, "source": "test_term_rate", "as_of": "2026-11-16", "status": "term_matched_treasury_proxy"})
    monkeypatch.setattr(fetcher, "get_discrete_dividends", lambda ticker: [])
    return fetcher


@pytest.mark.parametrize('converged', [True, False])
def test_single_contract_uses_term_matched_fallback_and_rejects_unconverged_iv(monkeypatch, converged):
    fetcher = _fetcher_with_real_calculators(monkeypatch)
    fetcher.fallback_used = {}
    fetcher.ibkr_client = SimpleNamespace(
        is_connected=lambda: True,
        get_option_greeks=lambda *_args: {
            'strike': 100.0, 'bid': 2.0, 'ask': 2.2,
            'greeks_source': 'unavailable', 'greeks_converged': False,
        },
    )
    expiry = next_standard_monthly_expiration(reference_date=date.today() + timedelta(days=30))
    valuation_time = datetime.now(EASTERN)
    expiry_context = DataFetcher._get_option_expiration_context(expiry, now=valuation_time)
    monkeypatch.setattr(fetcher, '_get_option_expiration_context', lambda _expiry: expiry_context)
    monkeypatch.setattr(fetcher, 'get_option_pricing_rate', lambda *_args, **_kwargs: {
        'rate_decimal': 0.037, 'pricing_eligible': True, 'source': 'test_term_rate',
    })
    calls = []

    def solve(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(converged=converged, implied_volatility=0.25 if converged else 5.0)

    monkeypatch.setattr(fetcher.iv_calculator, 'calculate_implied_volatility', solve)
    result = fetcher.get_option_greeks('TEST', 100, expiry, stock_price=100)

    assert len(calls) == 1
    assert calls[0]['time_to_expiration'] == expiry_context['time_to_expiration_years']
    assert calls[0]['risk_free_rate'] == 0.037
    assert calls[0]['market_price'] == 2.1
    assert result['greeks_converged'] is converged
    if converged:
        assert result['impliedVol'] == 25
        assert result['calculation_metadata']['risk_free_rate_source'] == 'test_term_rate'
    else:
        assert result.get('delta') is None
        assert result.get('impliedVol') is None


@pytest.mark.parametrize('use_persisted_cache', [False, True])
def test_real_rate_path_preserves_source_and_percent_conversion_in_local_metadata(
    monkeypatch, tmp_path, use_persisted_cache,
):
    import json

    fetcher = DataFetcher.__new__(DataFetcher)
    fetcher.reset_runtime_caches()
    fetcher.iv_calculator = ImpliedVolatilityCalculator()
    fetcher.greeks_calculator = GreeksCalculator()
    fetcher._option_curve_cache_file = tmp_path / 'rate.json'
    observed_day = datetime.now(EASTERN).date().isoformat()
    raw = {'source': 'FRED_H15_Treasury_CMT', 'observations': [
        {'as_of': observed_day, 'yields_percent': {'DGS1MO': 3.6, 'DGS3MO': 4.2, 'DGS6MO': 4.5}},
    ]}
    provider_calls = []

    def load(**kw):
        provider_calls.append(kw)
        if use_persisted_cache:
            raise TimeoutError('offline')
        return raw

    fetcher._option_curve_loader = load
    if use_persisted_cache:
        fetcher._option_curve_cache_file.write_text(json.dumps(raw), encoding='utf-8')
    monkeypatch.setattr(fetcher, 'get_discrete_dividends', lambda ticker: [])
    monkeypatch.setattr(fetcher, 'get_risk_free_rate', lambda: pytest.fail('10Y macro rate must not enter option pricing'))
    quote = {'strike': 100, 'bid': 4, 'ask': 5, 'implied_volatility_decimal': .25}
    expiry = next_standard_monthly_expiration(reference_date=date.today() + timedelta(days=30))
    fetcher._enrich_ibkr_snapshot_calculations(
        {'calls': [quote], 'puts': []}, ticker='AAPL', current_price=100, expiration=expiry,
    )
    metadata = quote['calculation_metadata']
    matched = fetcher.get_option_pricing_rate(expiry)
    assert metadata['risk_free_rate'] == pytest.approx(matched['rate_decimal'], abs=1e-7)
    assert metadata['risk_free_rate_source'] == 'FRED_H15_Treasury_CMT'
    assert metadata['risk_free_rate_as_of'] == observed_day
    assert metadata['risk_free_rate_term'] == 'term_matched_treasury_proxy'
    assert metadata['option_pricing_rate']['retrieval_status'] == ('cached_after_fetch_failure' if use_persisted_cache else 'fetched')
    assert len(provider_calls) == 1


def test_ibkr_snapshot_fallback_recovers_american_iv_and_greeks(monkeypatch):
    fetcher = _fetcher_with_real_calculators(monkeypatch)
    expiry = date.fromisoformat(next_standard_monthly_expiration(
        reference_date=date.today() + timedelta(days=30)
    ))
    time_to_expiration = fetcher._get_option_expiration_context(
        expiry.isoformat()
    )["time_to_expiration_years"]
    market = AmericanOptionPricer().calculate_american_price(
        stock_price=100.0,
        strike_price=100.0,
        risk_free_rate=0.05,
        time_to_expiration=time_to_expiration,
        volatility=0.25,
        option_type="call",
        steps=150,
    ).american_price
    chain = {
        "calls": [{"strike": 100.0, "bid": market - 0.05, "ask": market + 0.05}],
        "puts": [],
        "data_source": "ibkr_snapshot",
    }

    counts = fetcher._enrich_ibkr_snapshot_calculations(
        chain,
        ticker="AAPL",
        expiration=expiry.isoformat(),
        current_price=100.0,
    )

    contract = chain["calls"][0]
    assert counts["local_iv_fallback_count"] == 1
    assert counts["local_greeks_fallback_count"] == 1
    assert contract["implied_volatility_decimal"] == pytest.approx(0.25, abs=0.01)
    assert contract["iv_source"] == "local_calculator_fallback"
    assert contract["iv_source_raw"] is None
    assert contract["iv_source_raw_status"] == "unavailable_from_provider"
    assert contract["greeks_source_effective"] == "local_calculator_fallback"
    assert contract["greeks_source_raw"] == "ibkr_snapshot"
    assert contract["raw_greeks_missing_fields"] == ["delta", "gamma", "theta", "vega"]
    assert contract["greeks_missing_fields"] == []
    assert contract["greeks_source_raw_status"] == "provider_fields_missing"
    assert contract["greeks_were_calculated"] is True
    assert all(contract[field] is not None for field in ("delta", "gamma", "theta", "vega"))
    assert contract["calculation_metadata"]["model"] == "american_crr"
    assert contract["calculation_metadata"]["price_basis"] == "two_sided_midpoint"
    assert contract["calculation_metadata"]["input_provenance"]["greeks_source_raw"] == "ibkr_snapshot"
    assert contract['theta_day_count_basis_verified'] is True
    assert contract['theta_unit'] == 'USD per calendar day'
    assert contract['theta_day_count_basis'] == '365 calendar days'


def test_local_iv_inversion_uses_contract_stock_observation_not_initial_scan_price(monkeypatch):
    fetcher = _fetcher_with_real_calculators(monkeypatch)
    expiry = next_standard_monthly_expiration(reference_date=date.today() + timedelta(days=30))
    horizon = fetcher._get_option_expiration_context(expiry)['time_to_expiration_years']
    market = AmericanOptionPricer().calculate_american_price(
        stock_price=110, strike_price=110, risk_free_rate=.05,
        time_to_expiration=horizon, volatility=.25, option_type='call', steps=150,
    ).american_price
    quote = {'strike': 110, 'bid': market-.05, 'ask': market+.05,
             'stock_quote_context': {'price': 110, 'source': 'ibkr_stock_bid_ask_mid',
                                     'quote_usable_for_execution': True,
                                     'quote_observed_at': '2026-11-16T14:32:40+00:00'}}
    counts = fetcher._enrich_ibkr_snapshot_calculations(
        {'calls': [quote], 'puts': []}, ticker='AAPL', expiration=expiry, current_price=100,
    )
    assert counts['local_iv_fallback_count'] == 1
    assert quote['implied_volatility_decimal'] == pytest.approx(.25, abs=.005)
    assert quote['calculation_metadata']['stock_price'] == 110
    assert quote['calculation_metadata']['stock_price_input_basis'] == 'per_contract_stock_monitor_observation'
    assert quote['calculation_metadata']['discrete_dividend_schedule'] == []
    assert quote['calculation_metadata']['discrete_dividend_schedule_status'] == 'unavailable_not_confirmed_zero'


def test_unusable_contract_stock_context_blocks_local_model_instead_of_initial_price(monkeypatch):
    fetcher = _fetcher_with_real_calculators(monkeypatch)
    quote = {'strike': 100, 'bid': 4, 'ask': 5, 'warnings': None,
             'stock_quote_context': {'price': 110, 'quote_usable_for_execution': False}}
    counts = fetcher._enrich_ibkr_snapshot_calculations(
        {'calls': [quote], 'puts': []}, ticker='AAPL',
        expiration=next_standard_monthly_expiration(reference_date=date.today()+timedelta(days=30)),
        current_price=100,
    )
    assert counts['local_calculation_failed_count'] == 1
    assert 'delta' not in quote
    assert 'implied_volatility_decimal' not in quote
    assert 'local_calculation_underlying_observation_unusable' in quote['warnings']


def test_mixed_local_greeks_do_not_relabel_provider_theta_basis(monkeypatch):
    fetcher = _fetcher_with_real_calculators(monkeypatch)
    fetcher.greeks_calculator = SimpleNamespace(calculate_all_greeks=lambda **kwargs: SimpleNamespace(
        delta=.5, gamma=.02, theta=-.03, vega=.2,
    ))
    quote = {'strike': 100, 'bid': 4, 'ask': 5, 'implied_volatility_decimal': .25,
             'delta': .7, 'theta': -.1, 'greeks_source': 'ibkr_snapshot',
             'theta_day_count_basis': 'unverified', 'theta_day_count_basis_verified': False}
    fetcher._enrich_ibkr_snapshot_calculations(
        {'calls': [quote], 'puts': []}, ticker='AAPL',
        expiration=next_standard_monthly_expiration(reference_date=date.today()+timedelta(days=30)),
        current_price=100,
    )
    assert quote['delta'] == .7
    assert quote['theta'] == -.1
    assert quote['theta_day_count_basis_verified'] is False
    assert quote['calculation_metadata']['greeks_unit']['theta_day_count_basis'] == 'unverified'
    assert quote['greeks_source_mixed'] is True
    assert quote['greeks_field_sources']['theta'] == 'ibkr_snapshot'
    assert quote['greeks_field_sources']['gamma'] == 'local_calculator_fallback'


def test_ibkr_snapshot_fallback_keeps_failed_inversion_unavailable(monkeypatch):
    fetcher = DataFetcher.__new__(DataFetcher)
    fetcher.iv_calculator = SimpleNamespace(
        calculate_implied_volatility=lambda **kwargs: SimpleNamespace(
            converged=False, implied_volatility=0.25
        )
    )
    fetcher.greeks_calculator = SimpleNamespace()
    monkeypatch.setattr(fetcher, "get_option_pricing_rate", lambda *args, **kw: {"rate_decimal": .05, "pricing_eligible": True, "source": "test_term_rate", "as_of": "2026-11-16", "status": "term_matched_treasury_proxy"})
    monkeypatch.setattr(fetcher, "get_discrete_dividends", lambda ticker: [])
    chain = {
        "calls": [{"strike": 100.0, "bid": 2.0, "ask": 2.2}],
        "puts": [],
    }

    counts = fetcher._enrich_ibkr_snapshot_calculations(
        chain,
        ticker="AAPL",
        expiration=next_standard_monthly_expiration(
            reference_date=date.today() + timedelta(days=30)
        ),
        current_price=100.0,
    )

    contract = chain["calls"][0]
    assert counts["local_iv_fallback_count"] == 0
    assert counts["local_calculation_failed_count"] >= 1
    assert "implied_volatility_decimal" not in contract
    assert "delta" not in contract
    assert "iv_source" not in contract


def test_ibkr_snapshot_fallback_requires_executable_two_sided_quote(monkeypatch):
    fetcher = DataFetcher.__new__(DataFetcher)
    fetcher.iv_calculator = SimpleNamespace()
    fetcher.greeks_calculator = SimpleNamespace()
    monkeypatch.setattr(fetcher, "get_option_pricing_rate", lambda *args, **kw: pytest.fail("rate should not be fetched"))
    chain = {
        "calls": [{"strike": 100.0, "bid": None, "ask": 2.2}],
        "puts": [],
    }

    counts = fetcher._enrich_ibkr_snapshot_calculations(
        chain,
        ticker="AAPL",
        expiration=(date.today() + timedelta(days=30)).isoformat(),
        current_price=100.0,
    )

    assert counts == {
        "local_iv_fallback_count": 0,
        "local_greeks_fallback_count": 0,
        "local_calculation_failed_count": 0,
    }
    assert "implied_volatility_decimal" not in chain["calls"][0]


def test_ibkr_snapshot_fallback_uses_shared_expiry_close_horizon_for_intraday_expiry(monkeypatch):
    import data_layer.data_fetcher as data_fetcher_module
    import utils.options_calendar as options_calendar

    valuation_time = datetime(2026, 11, 27, 12, 30, tzinfo=EASTERN)

    class _FixedDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            if tz is None:
                return valuation_time.replace(tzinfo=None)
            return valuation_time.astimezone(tz)

    monkeypatch.setattr(data_fetcher_module, "datetime", _FixedDateTime)
    expected_horizon = 0.5 / (365.0 * 24.0)
    helper_calls = []

    def expiry_horizon(expiration_date, *, now=None, market_calendar=None):
        helper_calls.append((expiration_date, now))
        return expected_horizon

    monkeypatch.setattr(options_calendar, "time_to_option_expiration_years", expiry_horizon)
    observed = {}

    def calculate_iv(**kwargs):
        observed["iv_time"] = kwargs["time_to_expiration"]
        return SimpleNamespace(converged=True, implied_volatility=0.25)

    def calculate_greeks(**kwargs):
        observed["greeks_time"] = kwargs["time_to_expiration"]
        return SimpleNamespace(delta=0.5, gamma=0.01, theta=-0.1, vega=0.2)

    fetcher = DataFetcher.__new__(DataFetcher)
    fetcher.iv_calculator = SimpleNamespace(calculate_implied_volatility=calculate_iv)
    fetcher.greeks_calculator = SimpleNamespace(calculate_all_greeks=calculate_greeks)
    monkeypatch.setattr(fetcher, "get_option_pricing_rate", lambda *args, **kw: {"rate_decimal": .05, "pricing_eligible": True, "source": "test_term_rate", "as_of": "2026-11-16", "status": "term_matched_treasury_proxy"})
    monkeypatch.setattr(fetcher, "get_discrete_dividends", lambda _ticker: [])
    chain = {
        "calls": [{"strike": 100.0, "bid": 1.0, "ask": 1.2}],
        "puts": [],
        "data_source": "ibkr_snapshot",
    }

    counts = fetcher._enrich_ibkr_snapshot_calculations(
        chain,
        ticker="AAPL",
        expiration="2026-11-27",
        current_price=100.0,
    )

    assert helper_calls == [(date(2026, 11, 27), valuation_time)]
    assert observed == {"iv_time": expected_horizon, "greeks_time": expected_horizon}
    assert counts["local_iv_fallback_count"] == 1
    assert counts["local_greeks_fallback_count"] == 1
    assert chain["calls"][0]["calculation_metadata"]["calendar_days_to_expiration"] == 0
    assert chain["calls"][0]["raw_greeks_missing_fields"] == ["delta", "gamma", "theta", "vega"]
    assert chain["calls"][0]["calculation_metadata"]["time_to_expiration_years"] == expected_horizon
    assert chain["calls"][0]["calculation_metadata"]["calculated_at"] == valuation_time.isoformat(
        timespec="seconds"
    )


def test_get_option_chain_runs_snapshot_fallback_before_dataframe_normalization(monkeypatch):
    fetcher = _fetcher_with_real_calculators(monkeypatch)
    fetcher.use_ibkr = True
    fetcher.fallback_used = {}
    fetcher.fallback_failures = {}
    fetcher.ibkr_client = SimpleNamespace(
        is_connected=lambda: True,
        get_option_chain_snapshot=lambda ticker, expiration, center_strike=None: {
            "calls": [{"strike": 100.0, "bid": 5.45, "ask": 5.65}],
            "puts": [],
            "option_chain_quality": {"model_iv_count": 0},
            "market_data_type": 1,
        },
    )
    expiry = date.fromisoformat(next_standard_monthly_expiration(
        reference_date=date.today() + timedelta(days=30)
    ))
    result = fetcher.get_option_chain(
        "AAPL", expiry, current_price=100.0,
        stock_info={"current_price": 100.0},
        allow_fallback_to_secondary=False,
    )

    assert result["data_source"] == "ibkr_snapshot"
    row = result["calls"].iloc[0].to_dict()
    assert row["iv_source"] == "local_calculator_fallback"
    assert row["greeks_source_effective"] == "local_calculator_fallback"
    assert result["option_chain_quality"]["local_iv_fallback_count"] == 1
    assert result["option_chain_quality"]["local_greeks_fallback_count"] == 1
