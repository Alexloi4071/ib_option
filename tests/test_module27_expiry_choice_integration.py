from datetime import datetime, timezone
from unittest.mock import Mock, patch

import pandas as pd

import main
from calculation_layer.intraday_session import EASTERN
from calculation_layer.module27_multi_expiry_comparison import MultiExpiryAnalyzer
from utils import options_calendar


def _with_executable_expiry_quotes(expiries):
    prepared = []
    for expiry in expiries:
        row = dict(expiry)
        for side in ('atm_call', 'atm_put'):
            contract = row.get(side)
            if not isinstance(contract, dict) or not contract:
                continue
            contract = dict(contract)
            contract.setdefault('multiplier', 100)
            reference = contract.get('lastPrice', contract.get('markPrice', contract.get('entry_price')))
            try:
                reference = float(reference)
            except (TypeError, ValueError):
                reference = None
            if reference is not None and reference > 0:
                contract.setdefault('bid', round(reference * 0.95, 2))
                contract.setdefault('ask', round(reference * 1.05, 2))
            contract.setdefault('bid_size', 10)
            contract.setdefault('ask_size', 10)
            contract.setdefault('market_data_type', 1)
            contract.setdefault('outside_rth', False)
            contract.setdefault('quote_observed_at', datetime.now(timezone.utc).isoformat())
            row[side] = contract
        prepared.append(row)
    return prepared


def test_module27_enriches_expiry_choice_with_volatility_context():
    analyzer = MultiExpiryAnalyzer()

    result = analyzer.analyze_expirations(
        ticker='QQQ',
        current_price=500.0,
        expiration_data=_with_executable_expiry_quotes([
            {
                'expiration': '2026-06-05',
                'days': 12,
                'trading_days': 12,
                'calendar_days': 17,
                'time_to_expiration_years': 17 / 365,
                'atm_call': {
                    'strike': 500.0,
                    'lastPrice': 6.4,
                    'impliedVolatility': 0.40,
                    'delta': 0.51,
                    'theta': -0.22,
                },
            },
            {
                'expiration': '2026-06-26',
                'days': 27,
                'trading_days': 27,
                'calendar_days': 38,
                'time_to_expiration_years': 38 / 365,
                'atm_call': {
                    'strike': 500.0,
                    'lastPrice': 9.5,
                    'impliedVolatility': 0.24,
                    'delta': 0.53,
                    'theta': -0.10,
                },
            },
            {
                'expiration': '2026-07-24',
                'days': 47,
                'trading_days': 47,
                'calendar_days': 66,
                'time_to_expiration_years': 66 / 365,
                'atm_call': {
                    'strike': 500.0,
                    'lastPrice': 13.2,
                    'impliedVolatility': 0.28,
                    'delta': 0.55,
                    'theta': -0.08,
                },
            },
        ]),
        strategy_type='long_call',
        volatility_context={
            'historical_volatility': 0.25,
            'iv_rank': 42.0,
            'iv_percentile': 48.0,
        },
    )

    assert result['status'] == 'success'
    assert result['volatility_curve_context']['historical_volatility_percent'] == 25.0
    assert result['volatility_curve_context']['curve_regime'] == 'inverted'
    assert result['volatility_curve_context']['median_iv_percent'] == 28.0

    by_expiration = {
        item['expiration']: item for item in result['comparison_table']
    }
    june_26 = by_expiration['2026-06-26']
    assert june_26['iv_hv_ratio'] == 0.96
    assert june_26['variance_premium_label'] == 'slightly_cheap_vs_realized'
    assert june_26['term_structure_label'] == 'cheap_vs_curve'
    assert june_26['term_structure_iv_gap_percent_points'] == -4.0
    assert june_26['score_components']['variance_premium_adjustment'] == 4
    assert june_26['score_components']['term_structure_adjustment'] == 6

    detail = next(
        item for item in result['expiration_details']
        if item['expiration'] == '2026-06-26'
    )
    assert detail['variance_premium_label'] == 'slightly_cheap_vs_realized'
    assert detail['term_structure_label'] == 'cheap_vs_curve'

    recommendation = result['recommendation']
    assert recommendation['best_expiration'] == '2026-06-26'
    assert recommendation['variance_premium_context']['iv_hv_ratio'] == 0.96
    assert recommendation['term_structure_context']['label'] == 'cheap_vs_curve'
    assert recommendation['expiry_choice_context']['preferred_holding_window'] == '30-60 trading days'
    assert any('IV/HV 0.96' in reason for reason in recommendation['reasons'])

    selected = by_expiration['2026-06-26']
    assert selected['annualized_return'] is None
    assert selected['delta_leverage_proxy'] is not None


def test_module27_includes_same_day_expiration_only_while_time_remains():
    analyzer = MultiExpiryAnalyzer()
    expiry = {
        'expiration': '2026-10-19',
        'days': 0,
        'trading_days': 0,
        'calendar_days': 0,
        'time_to_expiration_years': 0.5 / (365 * 24),
        'atm_call': {
            'strike': 100.0,
            'lastPrice': 1.0,
            'impliedVolatility': 0.30,
            'delta': 0.35,
            'theta': -0.10,
        },
    }

    result = analyzer.analyze_expirations(
        ticker='TEST', current_price=100.0,
        expiration_data=_with_executable_expiry_quotes([expiry]), strategy_type='long_call'
    )

    assert result['comparison_table'][0]['days'] == 0
    assert result['comparison_table'][0]['calendar_days'] == 0
    assert result['comparison_table'][0]['time_to_expiration_years'] == expiry['time_to_expiration_years']


def test_module27_drops_expiration_after_close():
    analyzer = MultiExpiryAnalyzer()
    assert analyzer._analyze_single_expiration(
        {
            'expiration': '2026-10-19',
            'days': 0,
            'trading_days': 0,
            'calendar_days': 0,
            'time_to_expiration_years': 0.0,
            'atm_call': {'strike': 100.0, 'lastPrice': 1.0},
        },
        current_price=100.0,
        strategy_type='long_call',
        time_to_expiration_years=0.0,
    ) is None


def test_module27_event_volatility_context_penalizes_expiry_that_crosses_earnings():
    analyzer = MultiExpiryAnalyzer()

    result = analyzer.analyze_expirations(
        ticker='AAPL',
        current_price=200.0,
        expiration_data=_with_executable_expiry_quotes([
            {
                'expiration': '2026-05-12',
                'days': 2,
                'trading_days': 2,
                'calendar_days': 3,
                'time_to_expiration_years': 3 / 365,
                'atm_call': {
                    'strike': 200.0,
                    'lastPrice': 4.1,
                    'impliedVolatility': 0.48,
                    'delta': 0.51,
                    'theta': -0.35,
                },
            },
            {
                'expiration': '2026-05-23',
                'days': 10,
                'trading_days': 10,
                'calendar_days': 14,
                'time_to_expiration_years': 14 / 365,
                'atm_call': {
                    'strike': 200.0,
                    'lastPrice': 7.2,
                    'impliedVolatility': 0.34,
                    'delta': 0.52,
                    'theta': -0.15,
                },
            },
        ]),
        strategy_type='long_call',
        volatility_context={
            'historical_volatility': 0.27,
            'earnings_date': '2026-05-12',
            'valuation_date': '2026-05-09',
            'underlying_type': 'equity',
        },
    )

    by_expiration = {item['expiration']: item for item in result['comparison_table']}
    event_expiry = by_expiration['2026-05-12']
    post_event_expiry = by_expiration['2026-05-23']

    assert event_expiry['event_volatility_context']['passes_through_event'] is True
    assert event_expiry['event_volatility_score_adjustment'] < 0
    assert post_event_expiry['event_volatility_context']['passes_through_event'] is True
    assert result['recommendation']['event_volatility_context']['passes_through_event'] is True


def test_module27_preserves_missing_greeks_instead_of_fabricating_atm_defaults():
    analyzer = MultiExpiryAnalyzer()

    result = analyzer.analyze_expirations(
        ticker='MU',
        current_price=120.0,
        expiration_data=_with_executable_expiry_quotes([
            {
                'expiration': '2026-07-17',
                'days': 25,
                'trading_days': 25,
                'calendar_days': 35,
                'time_to_expiration_years': 35 / 365,
                'atm_call': {
                    'strike': 120.0,
                    'lastPrice': 6.0,
                    'impliedVolatility': 0.42,
                    'delta': None,
                    'theta': None,
                    'raw_greeks_missing_fields': ['delta', 'theta'],
                },
            },
            {
                'expiration': '2026-08-21',
                'days': 50,
                'trading_days': 50,
                'calendar_days': 70,
                'time_to_expiration_years': 70 / 365,
                'atm_call': {
                    'strike': 120.0,
                    'lastPrice': 9.0,
                    'impliedVolatility': 0.38,
                    'delta': 0.54,
                    'theta': -0.07,
                },
            },
        ]),
        strategy_type='long_call',
    )

    assert result['status'] == 'success'
    first = next(item for item in result['expiration_details'] if item['expiration'] == '2026-07-17')
    assert first['delta'] is None
    assert first['theta'] is None
    assert first['theta_pct'] is None
    assert first['annualized_return'] is None
    assert first['delta_available'] is False
    assert first['theta_available'] is False
    assert set(first['data_missing_fields']) >= {'delta', 'theta'}
    assert any('Delta is unavailable' in item for item in first['data_quality_warnings'])
    assert any('Theta is unavailable' in item for item in first['data_quality_warnings'])

    table_row = next(item for item in result['comparison_table'] if item['expiration'] == '2026-07-17')
    assert table_row['delta_available'] is False
    assert table_row['theta_available'] is False
    assert table_row['theta_pct'] is None


def test_module27_pipeline_quote_requirement_blocks_reference_price_fallback():
    reference_only = {
        'entry_quote_requirement': 'ask',
        'bid': None,
        'ask': None,
        'markPrice': 1.00,
        'lastPrice': 1.05,
    }
    assert MultiExpiryAnalyzer._resolve_premium_details(reference_only, 'ask') == (None, None)

    executable_ask = {
        **_with_executable_expiry_quotes([{
            'atm_call': {
                'entry_quote_requirement': 'ask',
                'bid': 0.90,
                'ask': 1.10,
                'entry_price': 1.00,
                'entry_price_basis': 'mark',
            },
        }])[0]['atm_call'],
    }
    assert MultiExpiryAnalyzer._resolve_premium_details(executable_ask, 'ask') == (1.10, 'ask')

    missing_bid = {
        'entry_quote_requirement': 'bid',
        'ask': 1.10,
        'markPrice': 1.00,
        'lastPrice': 1.05,
    }
    assert MultiExpiryAnalyzer._resolve_premium_details(missing_bid, 'bid') == (None, None)


def test_module27_withholds_cost_when_contract_multiplier_is_missing():
    expiration = _with_executable_expiry_quotes([{
        'expiration': '2026-12-18',
        'days': 30,
        'calendar_days': 30,
        'atm_call': {
            'strike': 100,
            'lastPrice': 2.0,
            'impliedVolatility': 0.3,
            'multiplier': None,
        },
    }])[0]
    result = MultiExpiryAnalyzer().analyze_expirations(
        ticker='TEST', current_price=100, expiration_data=[expiration], strategy_type='long_call',
    )

    assert result['expiration_details'][0]['status'] == 'unavailable'
    assert result['expiration_details'][0]['reason'] == 'Contract multiplier is missing'
    assert result['comparison_table'][0]['status'] == 'unavailable'
    assert result['recommendation'].get('best_expiration') is None


def test_theta_acceleration_uses_calendar_spacing_and_all_available_observations():
    analyzer = MultiExpiryAnalyzer()
    curve = [
        {'expiration': f'expiry-{days}', 'calendar_days': days, 'days': days,
         'theta_pct': theta, 'strike': 100}
        for days, theta in ((4, 9.0), (12, 4.0), (21, 1.7), (33, 1.1), (48, 0.8))
    ]
    result = analyzer._analyze_theta_curve(list(reversed(curve)))
    assert result['acceleration_calendar_dte'] == 12
    assert result['acceleration_status'] == 'observed'
    assert result['missing_theta_count'] == 0
    assert result['avg_theta_pct'] == 3.32

    insufficient = analyzer._analyze_theta_curve([
        curve[0], dict(curve[1], theta_pct=None), curve[2], dict(curve[3], strike=105), curve[4],
    ])
    assert insufficient['acceleration_point'] is None
    assert insufficient['acceleration_status'] == 'insufficient_comparable_expiries'
    assert insufficient['missing_theta_count'] == 1


def test_comparison_excludes_unverified_theta_from_expiry_decay():
    analyzer = MultiExpiryAnalyzer()
    contract = _with_executable_expiry_quotes([{
        'atm_call': {'strike': 100, 'lastPrice': 2, 'theta': -0.1, 'delta': 0.5},
    }])[0]['atm_call']
    expiry = {'expiration': '2026-12-31', 'days': 30, 'atm_call': contract}
    unverified = analyzer._analyze_single_expiration(expiry, 100, 'long_call')
    assert unverified['theta'] == -0.1
    assert unverified['theta_pct'] is None
    contract.update(theta_day_count_basis='365 calendar days', theta_day_count_basis_verified=True)
    verified = analyzer._analyze_single_expiration(expiry, 100, 'long_call')
    assert verified['theta_pct'] == 4.76


def test_second_round_module32_uses_primary_expiry_chain(monkeypatch, tmp_path):
    observed_at = datetime(2026, 12, 8, 10, 0, tzinfo=EASTERN)

    class SnapshotDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            if tz is None:
                return observed_at.replace(tzinfo=None)
            return observed_at.astimezone(tz)

    monkeypatch.setattr(main, "datetime", SnapshotDateTime)
    monkeypatch.setattr(options_calendar, "datetime", SnapshotDateTime)
    monkeypatch.setattr(main.settings, "OUTPUT_DIR", str(tmp_path))

    primary_expiry = "2027-02-05"
    last_expiry = "2027-02-19"

    def make_chain(strike):
        call = {
            "strike": strike, "lastPrice": 5.0, "bid": 4.9, "ask": 5.1,
            "bid_size": 10, "ask_size": 10,
            "impliedVolatility": 0.30, "delta": 0.5, "gamma": 0.02,
            "theta": -0.05, "vega": 0.1, "rho": 0.01,
            "volume": 100, "openInterest": 500,
            "market_data_type": 1, "outside_rth": False,
            "quote_observed_at": datetime.now(timezone.utc).isoformat(),
        }
        put = {**call, "delta": -0.5, "rho": -0.01}
        return {"calls": [call], "puts": [put], "strike_scope": "all_available"}

    main_chain = make_chain(100.0)
    last_chain = make_chain(200.0)

    class Module32Spy:
        calls = []

        def analyze_vertical_spreads(self, calls, puts, *args, **kwargs):
            self.calls.append(("vertical", list(calls["strike"]), list(puts["strike"])))
            return {"bull_put": [], "bear_call": []}

        def analyze_iron_condor(self, calls, puts, *args, **kwargs):
            self.calls.append(("condor", list(calls["strike"]), list(puts["strike"])))
            return []

        def analyze_straddle_strangle(self, calls, puts, *args, **kwargs):
            self.calls.append(("straddle", list(calls["strike"]), list(puts["strike"])))
            return {"straddle": [], "strangle": []}

    analysis_data = {
        "stock_price": 100.0,
        "current_price": 100.0,
        "eps": 5.0,
        "pe_ratio": 20.0,
        "forward_pe": 18.0,
        "calls": main_chain["calls"],
        "puts": main_chain["puts"],
        "risk_free_rate": 0.05,
        "dividend_yield": 0.02,
        "implied_volatility": 30.0,
        "option_chain": main_chain,
        "atm_option": {
            "strike": 100.0,
            "call": main_chain["calls"][0],
            "put": main_chain["puts"][0],
        },
        "days_to_expiration": 58,
        "expiration_date": primary_expiry,
        "analysis_date": "2026-12-08",
        "option_pricing_rate": {
            "status": "available",
            "rate_decimal": 0.05,
            "pricing_eligible": True,
        },
    }

    with patch("main.DataFetcher"):
        system = main.OptionsAnalysisSystem(use_ibkr=False)

    fetcher = Mock()
    fetcher.trading_days_calc = None
    fetcher.get_complete_analysis_data.return_value = analysis_data
    fetcher.get_option_expirations.return_value = [primary_expiry, last_expiry]
    fetched_expiries = []

    def fetch_chain(ticker, expiry, **kwargs):
        fetched_expiries.append(str(expiry))
        return last_chain if str(expiry) == last_expiry else main_chain

    fetcher.get_option_chain.side_effect = fetch_chain
    fetcher.get_option_pricing_rate.return_value = analysis_data["option_pricing_rate"]
    fetcher.get_option_dividend_inputs.return_value = {
        "schedule": [],
        "schedule_status": "available",
        "complete_schedule_confirmed": True,
        "projection_used": False,
    }
    fetcher.get_daily_data.return_value = pd.DataFrame({
        "Close": [98, 99, 100, 101, 100],
        "High": [99, 100, 101, 102, 101],
        "Low": [97, 98, 99, 100, 99],
        "Open": [98, 99, 100, 101, 100],
        "Volume": [1000] * 5,
    })
    fetcher.option_chain_fallback_sources = []
    system.fetcher = fetcher
    system.validator = Mock()
    system.validator.validate_stock_data.return_value = True
    system.option_snapshot_store.save_snapshot = Mock(return_value="in_memory_snapshot")
    system.report_generator.generate = Mock(return_value={})

    with patch("main.ComplexStrategyAnalyzer", Module32Spy):
        system.run_complete_analysis(
            "TEST",
            expiration=primary_expiry,
            selected_expirations=[primary_expiry, last_expiry],
        )

    assert last_expiry in fetched_expiries, fetched_expiries
    assert Module32Spy.calls == [
        ("vertical", [100.0], [100.0]),
        ("condor", [100.0], [100.0]),
        ("straddle", [100.0], [100.0]),
    ]


def test_module27_pipeline_requires_an_exact_preferred_strike():
    system = object.__new__(main.OptionsAnalysisSystem)
    expiry = {
        'expiration': '2026-12-18',
        'calls': [
            {'strike': 105.0, **_with_executable_expiry_quotes([{
                'atm_call': {'lastPrice': 1.0},
            }])[0]['atm_call']},
        ],
        'puts': [
            {'strike': 95.0, **_with_executable_expiry_quotes([{
                'atm_put': {'lastPrice': 1.0},
            }])[0]['atm_put']},
        ],
    }

    assert system._build_strategy_expiration_entry(
        expiration_payload=expiry,
        strategy_key='long_call',
        preferred_strike=None,
        current_price=100.0,
    ) is None
    assert system._build_strategy_expiration_entry(
        expiration_payload=expiry,
        strategy_key='long_call',
        preferred_strike=100.0,
        current_price=100.0,
    ) is None

    selected = system._build_strategy_expiration_entry(
        expiration_payload=expiry,
        strategy_key='long_call',
        preferred_strike=105.0,
        current_price=100.0,
    )
    assert selected['atm_call']['strike'] == 105.0
    assert selected['atm_call']['selection_source'] == 'preferred_strike'
