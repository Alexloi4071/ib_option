import math
import socket
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from functools import partial
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import main
import calculation_layer.module27_multi_expiry_comparison as module27
from calculation_layer.module16_greeks import GreeksCalculator
from calculation_layer.module17_implied_volatility import ImpliedVolatilityCalculator
from calculation_layer.module11_synthetic_stock import SyntheticStockCalculator
from calculation_layer.module19_put_call_parity import PutCallParityValidator
from calculation_layer.module22_optimal_strike import OptimalStrikeCalculator, StrikeAnalysis
from calculation_layer.model_benchmarks import reference_black_scholes, reference_greeks
from calculation_layer.module26_long_option_analysis import LongOptionAnalyzer
from calculation_layer.module29_short_option_analysis import ShortOptionAnalyzer
from data_layer.data_fetcher import DataFetcher
from output_layer.report_generator import ReportGenerator
from utils.options_calendar import next_standard_monthly_expiration


def test_vanna_and_volga_match_vega_derivatives_with_dividends():
    calculator = GreeksCalculator()
    spot, strike, rate, years, sigma, yield_rate = 100.0, 100.0, 0.04, 0.75, 0.25, 0.04
    spot_step, vol_step = 0.001, 0.00001

    def vega(s, vol):
        return reference_greeks(s, strike, rate, years, vol, 'call', yield_rate)['vega']

    vanna = calculator.calculate_vanna(spot, strike, rate, years, sigma, yield_rate)
    volga = calculator.calculate_volga(spot, strike, rate, years, sigma, yield_rate)
    assert vanna == pytest.approx((vega(spot + spot_step, sigma) - vega(spot - spot_step, sigma)) / (2 * spot_step))
    assert volga == pytest.approx((vega(spot, sigma + vol_step) - vega(spot, sigma - vol_step)) / (2 * vol_step))
    assert volga < 0


@pytest.mark.parametrize('option_type', ['call', 'put'])
def test_charm_matches_daily_delta_decay_with_dividends(option_type):
    calculator = GreeksCalculator()
    spot, strike, rate, years, sigma, yield_rate = 103.0, 100.0, 0.04, 0.75, 0.25, 0.03
    time_step = 0.00001

    def delta(t):
        return reference_greeks(spot, strike, rate, t, sigma, option_type, yield_rate)['delta']

    charm = calculator.calculate_charm(spot, strike, rate, years, sigma, option_type, yield_rate)
    assert charm == pytest.approx((delta(years - time_step) - delta(years + time_step)) / (2 * time_step * 365))


@pytest.mark.parametrize('years', [0, 1e-12])
def test_cross_greeks_follow_expiry_guard(years):
    result = GreeksCalculator().calculate_all_cross_greeks(100.0, 100.0, 0.04, years, 0.25)
    assert result == {'vanna': 0.0, 'volga': 0.0, 'charm': 0.0}


def test_self_calculated_greeks_publish_explicit_units():
    result = GreeksCalculator().calculate_all_greeks(
        stock_price=100,
        strike_price=100,
        risk_free_rate=0.05,
        time_to_expiration=30 / 365,
        volatility=0.25,
        option_type='call',
        is_american=False,
    ).to_dict()

    assert result['theta_unit'] == 'USD per calendar day'
    assert result['theta_day_count_basis'] == '365 calendar days'
    assert result['vega_unit'] == 'USD per volatility point'
    assert result['vega_basis'] == '1 volatility point'


def test_ibkr_theta_normalization_requires_verified_basis():
    with pytest.raises(ValueError, match='explicitly verified'):
        OptimalStrikeCalculator()._normalize_greeks(-0.10, 0.20, source='IBKR')


@pytest.mark.parametrize('basis,expected_theta', [
    ('252 trading days', -0.10 * 252 / 365),
    ('365 calendar days', -0.10),
])
def test_theta_normalization_keeps_daily_units_and_vega_points(basis, expected_theta):
    theta, vega = OptimalStrikeCalculator()._normalize_greeks(
        -0.10, 0.20, source='IBKR', theta_day_count_basis=basis,
    )
    assert theta == pytest.approx(expected_theta)
    assert vega == pytest.approx(0.20)


def test_analytic_greeks_convert_to_same_daily_point_units():
    theta, vega = OptimalStrikeCalculator()._normalize_greeks(-36.5, 20, source='BS')
    assert theta == pytest.approx(-0.10)
    assert vega == pytest.approx(0.20)


def test_module16_american_theta_is_converted_to_calendar_day_basis():
    calculator = GreeksCalculator()
    parameters = {
        'stock_price': 100,
        'strike_price': 100,
        'risk_free_rate': 0.05,
        'time_to_expiration': 30 / 365,
        'volatility': 0.25,
        'option_type': 'call',
    }

    result = calculator.calculate_all_greeks(**parameters, is_american=True)
    raw_american = calculator.am_pricer.calculate_american_price(
        stock_price=parameters['stock_price'],
        strike_price=parameters['strike_price'],
        risk_free_rate=parameters['risk_free_rate'],
        time_to_expiration=parameters['time_to_expiration'],
        volatility=parameters['volatility'],
        option_type=parameters['option_type'],
        steps=500,
    )

    # H-12: AmericanOptionPricer already returns Theta on the ACT/365 calendar-day basis.
    assert result.theta == pytest.approx(raw_american.theta)
    assert result.to_dict()['theta_day_count_basis'] == '365 calendar days'


def test_module16_european_theta_is_annual_theta_per_calendar_day():
    calculator = GreeksCalculator()
    parameters = {
        'stock_price': 100,
        'strike_price': 100,
        'risk_free_rate': 0.05,
        'time_to_expiration': 30 / 365,
        'volatility': 0.25,
        'option_type': 'call',
        'dividend_yield': 0.0,
    }

    result = calculator.calculate_all_greeks(**parameters, is_american=False)
    annual_theta = calculator._calculate_theta_annual(
        parameters['stock_price'],
        parameters['strike_price'],
        parameters['risk_free_rate'],
        parameters['time_to_expiration'],
        parameters['volatility'],
        parameters['option_type'],
        parameters['dividend_yield'],
    )

    assert result.theta == pytest.approx(annual_theta / 365)


def test_data_fetcher_module16_theta_reaches_module22_without_rescaling(monkeypatch):
    fetcher = DataFetcher.__new__(DataFetcher)
    fetcher.iv_calculator = ImpliedVolatilityCalculator()
    fetcher.greeks_calculator = GreeksCalculator()
    monkeypatch.setattr(fetcher, 'get_option_pricing_rate', lambda *args, **kwargs: {
        'rate_decimal': 0.05,
        'pricing_eligible': True,
        'source': 'test_term_rate',
        'as_of': '2026-12-01',
        'status': 'term_matched_treasury_proxy',
    })
    monkeypatch.setattr(fetcher, 'get_discrete_dividends', lambda ticker: [])

    expiration = next_standard_monthly_expiration(
        reference_date=date.today() + timedelta(days=30)
    )
    quote = {
        'strike': 100.0,
        'bid': 4.0,
        'ask': 4.2,
        'implied_volatility_decimal': 0.25,
    }
    chain = {'calls': [quote], 'puts': [], 'data_source': 'ibkr_snapshot'}

    counts = fetcher._enrich_ibkr_snapshot_calculations(
        chain,
        ticker='AAPL',
        expiration=expiration,
        current_price=100.0,
    )

    contract = chain['calls'][0]
    assert counts['local_greeks_fallback_count'] == 1
    assert contract['theta_unit'] == 'USD per calendar day'
    assert contract['theta_day_count_basis'] == '365 calendar days'
    assert contract['theta_day_count_basis_verified'] is True

    expected_greeks = fetcher.greeks_calculator.calculate_all_greeks(
        stock_price=100.0,
        strike_price=100.0,
        risk_free_rate=0.05,
        time_to_expiration=contract['calculation_metadata']['time_to_expiration_years'],
        volatility=0.25,
        option_type='call',
        dividend_yield=0.0,
        discrete_dividends=[],
        is_american=True,
    ).to_dict()
    assert contract['theta'] == pytest.approx(expected_greeks['theta'])

    normalized_theta, _ = OptimalStrikeCalculator()._normalize_greeks(
        contract['theta'],
        contract['vega'],
        source='IBKR',
        theta_day_count_basis=contract['theta_day_count_basis'],
    )
    assert normalized_theta == pytest.approx(contract['theta'])
    assert normalized_theta != pytest.approx(contract['theta'] * 252 / 365)


def test_data_fetcher_unverified_theta_is_replaced_before_module22_scoring(monkeypatch):
    fetcher = DataFetcher.__new__(DataFetcher)
    fetcher.iv_calculator = object()
    fetcher.greeks_calculator = SimpleNamespace(calculate_all_greeks=lambda **kwargs: SimpleNamespace(
        delta=0.5, gamma=0.01, theta=-999.0, vega=0.2,
    ))
    monkeypatch.setattr(fetcher, 'get_option_pricing_rate', lambda *args, **kwargs: {
        'rate_decimal': 0.05,
        'pricing_eligible': True,
        'source': 'test_term_rate',
        'as_of': '2026-12-01',
        'status': 'term_matched_treasury_proxy',
    })
    monkeypatch.setattr(fetcher, 'get_discrete_dividends', lambda ticker: [])
    expiration = next_standard_monthly_expiration(
        reference_date=date.today() + timedelta(days=30)
    )
    quote = {
        'strike': 100.0,
        'bid': 4.0,
        'ask': 4.2,
        'implied_volatility_decimal': 0.25,
    }

    fetcher._enrich_ibkr_snapshot_calculations(
        {'calls': [quote], 'puts': []},
        ticker='AAPL',
        expiration=expiration,
        current_price=100.0,
    )

    assert quote['theta'] == -999.0
    assert quote['theta_unit'] == 'basis unverified'
    assert quote['theta_day_count_basis'] == 'basis unverified'
    assert quote['theta_day_count_basis_verified'] is False

    row = OptimalStrikeCalculator()._analyze_single_strike(
        'AAPL', quote, 'call', 100.0, 'long_call', 60, None, None,
        risk_free_rate=0.05,
        dividend_yield=0.0,
        time_to_expiration_years=60 / 365,
    )
    assert row is not None
    assert row.theta_source == 'local_calculator_365_calendar_days'
    assert row.theta != -999.0


def test_calculate_theta_european_uses_calendar_days():
    calculator = GreeksCalculator()
    parameters = {
        'stock_price': 100,
        'strike_price': 100,
        'risk_free_rate': 0.05,
        'time_to_expiration': 30 / 365,
        'volatility': 0.25,
        'option_type': 'call',
        'dividend_yield': 0.0,
    }

    theta = calculator.calculate_theta(**parameters, is_american=False)
    annual_theta = calculator._calculate_theta_annual(
        parameters['stock_price'],
        parameters['strike_price'],
        parameters['risk_free_rate'],
        parameters['time_to_expiration'],
        parameters['volatility'],
        parameters['option_type'],
        parameters['dividend_yield'],
    )

    assert theta == pytest.approx(annual_theta / 365)


def test_calculate_theta_american_converts_tree_basis_to_calendar_days():
    calculator = GreeksCalculator()
    parameters = {
        'stock_price': 100,
        'strike_price': 100,
        'risk_free_rate': 0.05,
        'time_to_expiration': 30 / 365,
        'volatility': 0.25,
        'option_type': 'call',
        'dividend_yield': 0.0,
    }

    raw_american = calculator.am_pricer.calculate_american_price(
        stock_price=parameters['stock_price'],
        strike_price=parameters['strike_price'],
        risk_free_rate=parameters['risk_free_rate'],
        time_to_expiration=parameters['time_to_expiration'],
        volatility=parameters['volatility'],
        option_type=parameters['option_type'],
        steps=500,
    )
    theta = calculator.calculate_theta(**parameters, is_american=True)

    # H-12: AmericanOptionPricer already returns Theta on the ACT/365 calendar-day basis.
    assert theta == pytest.approx(raw_american.theta)


def test_module16_report_displays_theta_basis_and_unverified_state(tmp_path):
    text = ReportGenerator(output_dir=str(tmp_path))._format_module16_greeks({
        'call': {
            'delta': 0.5, 'gamma': 0.01, 'theta': -0.10, 'vega': 0.20, 'rho': 0.03,
            'theta_day_count_basis': '365 calendar days',
        },
        'put': {
            'delta': -0.5, 'gamma': 0.01, 'theta': -0.11, 'vega': 0.20, 'rho': -0.03,
            'theta_day_count_basis': 'unverified',
            'theta_day_count_basis_verified': False,
        },
    })

    assert 'Theta:' in text
    assert '$/天，actual/365，時間衰減' in text
    assert '$/天，基準未確認' in text


@pytest.mark.parametrize('kind', ['call', 'put'])
def test_module22_unverified_broker_theta_uses_independent_daily_model(kind):
    option = {
        'strike': 100, 'bid': 5, 'ask': 5.1, 'delta': .5 if kind == 'call' else -.5,
        'gamma': .01, 'theta': -999, 'vega': .2, 'implied_volatility_decimal': .25,
        'greeks_source': 'ibkr_snapshot',
        # Old saved rows included this label without provider evidence.
        'theta_day_count_basis': '252 trading days',
    }
    row = OptimalStrikeCalculator()._analyze_single_strike(
        'AAPL', option, kind, 100, 'long_' + kind, 60, None, None,
        risk_free_rate=.04, dividend_yield=.01, time_to_expiration_years=60/365,
    )
    assert row is not None
    step = 1e-5
    args = dict(stock_price=100, strike_price=100, risk_free_rate=.04,
                volatility=.25, dividend_yield=.01, option_type=kind)
    shorter = reference_black_scholes(**args, time_to_expiration=60/365-step)
    longer = reference_black_scholes(**args, time_to_expiration=60/365+step)
    expected_daily = (shorter-longer)/(2*step*365)
    assert row.theta == pytest.approx(expected_daily, rel=2e-6)
    assert row.raw_theta == -999
    assert row.vega == .2
    assert row.theta_source == 'local_black_scholes_theta_basis_fallback'
    assert row.greek_unit_warnings
    assert row.to_dict()['theta_unit'] == 'USD per calendar day'


def test_local_recalculated_greeks_share_same_daily_point_scale(monkeypatch):
    calc = OptimalStrikeCalculator()
    monkeypatch.setattr(calc, '_cached_greeks', lambda **kwargs: (.5, .01, -.10, .2, .03))
    row = calc._analyze_single_strike(
        'AAPL', {'strike': 100, 'bid': 5, 'ask': 5.1, 'implied_volatility_decimal': .25},
        'call', 100, 'long_call', 60, None, None,
    )
    assert row is not None
    assert row.theta == -.10
    assert row.vega == .2
    assert row.greeks_were_calculated is True
    assert row.theta_source == 'local_calculator_365_calendar_days'


@pytest.mark.parametrize('strategy', ['long_call', 'long_put'])
def test_terminal_payoff_proxy_does_not_charge_theta_again(strategy):
    kind = strategy.split('_')[1]
    score_inputs = []
    for theta in (-.1, -10):
        row = StrikeAnalysis(strike=100, option_type=kind, bid=4.9, ask=5,
                             delta=.5, theta=theta, vega=.2)
        score = OptimalStrikeCalculator()._calculate_risk_reward_score_v2(
            row, 100, strategy, 120 if kind == 'call' else 80, holding_days=30,
        )
        # Terminal intrinsic $20 minus $5 premium, or a loss of $5.
        assert row.expected_return == pytest.approx(.5*15-.5*5)
        assert row.theta_adjusted_return == row.expected_return
        assert row.theta_adjustment_applied is False
        score_inputs.append(score)
    assert score_inputs[0] == score_inputs[1]


def test_synthetic_stock_parity_uses_continuous_dividend_yield_exactly():
    calculator = SyntheticStockCalculator()
    result = calculator.calculate_with_dividend_yield(
        strike_price=100.0,
        call_premium=8.0,
        put_premium=5.0,
        current_stock_price=104.0,
        risk_free_rate=0.04,
        time_to_expiration=0.5,
        dividend_yield=0.02,
        calculation_date='2026-01-01',
    )

    expected = (8.0 - 5.0 + 100.0 * math.exp(-0.04 * 0.5)) * math.exp(0.02 * 0.5)
    assert result.synthetic_price == pytest.approx(expected)
    assert result.dividend_yield == pytest.approx(0.02)
    assert result.dividend_model == 'continuous_yield'
    assert result.parity_deviation_detected is True
    assert result.arbitrage_opportunity is False
    assert result.to_dict()['dividend_model'] == 'continuous_yield'


def test_synthetic_stock_parity_adds_present_value_of_cash_dividends():
    result = SyntheticStockCalculator().calculate(
        strike_price=100.0,
        call_premium=8.0,
        put_premium=5.0,
        current_stock_price=103.0,
        risk_free_rate=0.04,
        time_to_expiration=0.5,
        expected_dividend=1.0,
        dividend_time=0.25,
        calculation_date='2026-01-01',
    )

    expected = 8.0 - 5.0 + 100.0 * math.exp(-0.04 * 0.5) + math.exp(-0.04 * 0.25)
    assert result.synthetic_price == pytest.approx(expected)
    assert result.arbitrage_opportunity is False


def test_synthetic_stock_rejects_percentage_scale_dividend_yield():
    with pytest.raises(ValueError, match='decimal ratio'):
        SyntheticStockCalculator().calculate_with_dividend_yield(
            strike_price=100.0,
            call_premium=8.0,
            put_premium=5.0,
            current_stock_price=103.0,
            risk_free_rate=0.04,
            time_to_expiration=0.5,
            dividend_yield=2.0,
        )


def test_put_call_parity_deviation_is_surfaced_but_execution_remains_unverified():
    result = PutCallParityValidator().validate_parity(
        call_price=8.0,
        put_price=5.0,
        stock_price=100.0,
        strike_price=100.0,
        risk_free_rate=0.04,
        time_to_expiration=0.5,
        transaction_cost=0.005,
        calculation_date='2026-01-01',
    ).to_dict()

    assert result['parity_deviation_detected'] is True
    assert result['arbitrage_opportunity'] is True
    assert result['execution_verified'] is False
    assert result['price_basis'] == 'last_price_parity_screen'
    assert result['theoretical_profit'] == pytest.approx(abs(result['deviation']))
    assert result['estimated_edge_after_assumed_costs'] > 0.0


def test_put_call_parity_within_cost_threshold_has_no_screened_opportunity():
    result = PutCallParityValidator().validate_parity(
        call_price=100.0 - 100.0 * math.exp(-0.04 * 0.5) + 5.0,
        put_price=5.0,
        stock_price=100.0,
        strike_price=100.0,
        risk_free_rate=0.04,
        time_to_expiration=0.5,
        transaction_cost=0.005,
        calculation_date='2026-01-01',
    ).to_dict()

    assert result['parity_deviation_detected'] is False
    assert result['arbitrage_opportunity'] is False
    assert result['theoretical_profit'] == 0.0


def test_put_call_parity_rejects_negative_cost_threshold():
    with pytest.raises(ValueError, match='transaction_cost'):
        PutCallParityValidator().validate_parity(
            call_price=8.0,
            put_price=5.0,
            stock_price=100.0,
            strike_price=100.0,
            risk_free_rate=0.04,
            time_to_expiration=0.5,
            transaction_cost=-0.01,
        )


@pytest.mark.parametrize('spot', [100, 6000])
def test_parity_transaction_cost_is_fixed_dollars_per_underlying_unit(spot):
    result = PutCallParityValidator().validate_parity(
        call_price=5.25, put_price=5, stock_price=spot, strike_price=spot,
        risk_free_rate=0, time_to_expiration=0.5, transaction_cost=0.10,
    ).to_dict()

    assert result['assumed_cost_threshold'] == pytest.approx(0.10)
    assert result['estimated_edge_after_assumed_costs'] == pytest.approx(0.15)
    assert result['execution_verified'] is False
    assert result['assumed_cost_threshold_unit'] == 'USD per underlying unit'


@pytest.fixture
def block_external_connections_m02(monkeypatch):
    def fail_connection(*args, **kwargs):
        pytest.fail("Unexpected network connection in offline M-02 test")
    monkeypatch.setattr(socket.socket, "connect", fail_connection)
    monkeypatch.setattr(socket.socket, "connect_ex", fail_connection)


@pytest.mark.usefixtures("block_external_connections_m02")
def test_main_passes_120_percent_to_greeks_and_contracts(monkeypatch):
    expiry = "2027-01-15"
    quote = {
        "strike": 100.0,
        "bid": 5.0,
        "ask": 5.2,
        "bid_size": 10,
        "ask_size": 10,
        "market_data_type": 1,
        "quote_observed_at": datetime.now(timezone.utc).isoformat(),
        "multiplier": "100",
        "lastPrice": 5.1,
        "implied_volatility_decimal": 1.2,
    }
    system = main.OptionsAnalysisSystem.__new__(main.OptionsAnalysisSystem)
    system.fetcher = Mock(use_ibkr=False, ibkr_client=None, trading_days_calc=None)
    system.fetcher.get_dividend_yield.return_value = 0.0
    system.fetcher.get_discrete_dividends.return_value = []
    system.fetcher.get_option_dividend_inputs.return_value = {"schedule": []}
    system.fetcher.get_option_theoretical_price.return_value = None
    system.fetcher.get_option_greeks.return_value = None
    system.validator = Mock()
    system.validator.validate_stock_data.return_value = True
    system._prepare_analysis_data = Mock(return_value={
        "analysis_date": "2026-12-07", "expiration_date": expiry,
        "current_price": 100.0, "implied_volatility": 25.0,
        "days_to_expiration": 39, "risk_free_rate": 4.5,
        "option_pricing_rate": {"rate_decimal": .045, "pricing_eligible": True},
        "stock_info": {},
        "atm_option": {"strike": 100.0, "call": dict(quote), "put": dict(quote)},
        "option_chain": {"calls": [dict(quote)], "puts": [dict(quote)]},
    })
    system._build_expiration_context = Mock(return_value={
        "calendar_days_to_expiration": 39, "trading_days_to_expiration": 27,
        "days_to_expiration": 39, "time_to_expiration_years": 39 / 365,
    })

    class ReachedMerge(BaseException):
        pass

    repricing_inputs = defaultdict(list)
    merged_ivs = []
    calculate = main.GreeksCalculator.calculate_all_greeks
    merge = system._merge_option_contract_metrics

    def capture_greeks(calculator, *args, **kwargs):
        repricing_inputs[kwargs["option_type"]].append(kwargs["volatility"])
        return calculate(calculator, *args, **kwargs)

    def capture_merge(*args, **kwargs):
        merged = merge(*args, **kwargs)
        merged_ivs.append(merged["implied_volatility_decimal"])
        if len(merged_ivs) == 2:
            raise ReachedMerge
        return merged

    monkeypatch.setattr(main.GreeksCalculator, "calculate_all_greeks", capture_greeks)
    monkeypatch.setattr(system, "_merge_option_contract_metrics", capture_merge)

    with pytest.raises(ReachedMerge):
        system.run_complete_analysis("TEST", expiration=expiry, strike=100.0)

    iv_results = system.analysis_results["module17_implied_volatility"]
    observed_ivs = [iv_results[side]["implied_volatility"] for side in ("call", "put")]
    assert observed_ivs == pytest.approx([1.2, 1.2])
    assert merged_ivs == pytest.approx([1.2, 1.2])
    for side in ("call", "put"):
        assert repricing_inputs[side][-1] == pytest.approx(1.2)


@pytest.fixture(params=("call", "put"))
def long_option_at_120_percent_iv(request):
    option_type = request.param
    analyzer = LongOptionAnalyzer()
    analyze = partial(
        getattr(analyzer, f"analyze_long_{option_type}"),
        stock_price=100.0,
        strike_price=100.0,
        premium=5.0,
        days_to_expiration=40,
        delta=.5,
        theta=-.04,
        iv=1.2,
        contract_size=100,
    )
    return f"long_{option_type}", analyze


@pytest.mark.parametrize(
    ("volatility_reference", "expected_source", "expected_relative_score"),
    [
        pytest.param({}, None, None, id="missing_reference"),
        pytest.param(
            {"realized_volatility_pct": 150.0},
            "option_quote_and_historical_volatility", 100.0, id="historical_volatility",
        ),
        pytest.param({"iv_rank": 70.0}, "historical_iv_rank", 30.0, id="iv_rank"),
    ],
)
@pytest.mark.usefixtures("block_external_connections_m02")
def test_long_option_uses_relative_iv_score(
    long_option_at_120_percent_iv, volatility_reference, expected_source, expected_relative_score,
):
    _, analyze = long_option_at_120_percent_iv
    result = analyze(**volatility_reference)
    assert result["status"] == "success"
    assert result["iv_analysis"]["current_iv"] == pytest.approx(120.0)
    relative_iv = result["iv_analysis"]["relative_iv"]
    assert relative_iv["source"] == expected_source
    if expected_relative_score is None:
        assert relative_iv["score"] is None
        assert "relative_iv_reference" in result["score"]["incomplete_inputs"]
    else:
        assert relative_iv["score"] == pytest.approx(expected_relative_score)


@pytest.mark.usefixtures("block_external_connections_m02")
def test_module26_report_marks_missing_relative_iv_score_as_unavailable(
    long_option_at_120_percent_iv, tmp_path,
):
    strategy, analyze = long_option_at_120_percent_iv
    result = analyze()
    report = ReportGenerator(output_dir=str(tmp_path))._format_module26_long_option_analysis(
        {strategy: result}, summary={"trade_recommendation": "NO_TRADE"},
    )
    assert any(
        "相對波動率" in line and "未提供" in line and "倉位" not in line
        for line in report.splitlines()
    ), report


_M02_EXPIRY_IV_FORMATS = (
    pytest.param(
        {"implied_volatility_decimal": 1.2, "impliedVolatility": 1.2}, id="decimal_and_legacy",
    ),
    pytest.param({"implied_volatility_percent": 120.0}, id="percent"),
    pytest.param({"impliedVolatility": 1.2}, id="legacy_decimal"),
)


def _compare_expiry_with_120_percent_iv(monkeypatch, iv_fields, *, theta_basis_verified):
    analyzer = module27.MultiExpiryAnalyzer()
    context_inputs = []
    build_context = module27.build_event_volatility_context

    def capture_context(**kwargs):
        context_inputs.append(kwargs["current_iv"])
        return build_context(**kwargs)

    monkeypatch.setattr(module27, "build_event_volatility_context", capture_context)
    atm_call = {
        "strike": 100.0,
        "bid": 4.9,
        "ask": 5.1,
        "bid_size": 10,
        "ask_size": 10,
        "market_data_type": 1,
        "quote_observed_at": datetime.now(timezone.utc).isoformat(),
        "multiplier": "100",
        "lastPrice": 5.0,
        "theta": -.04,
        "delta": .5,
        **iv_fields,
    }
    if theta_basis_verified:
        atm_call.update(theta_day_count_basis="365 calendar days", theta_day_count_basis_verified=True)
    result = analyzer.analyze_expirations(
        ticker="TEST", current_price=100.0, strategy_type="long_call",
        expiration_data=[{"expiration": "2027-01-15", "days": 40, "atm_call": atm_call}],
        volatility_context={"historical_volatility": .4},
    )
    row = result["comparison_table"][0]
    assert row["iv"] == pytest.approx(120.0)
    assert row["iv_hv_ratio"] == pytest.approx(3.0)
    assert context_inputs == pytest.approx([1.2])
    return row


@pytest.mark.parametrize("iv_fields", _M02_EXPIRY_IV_FORMATS)
@pytest.mark.usefixtures("block_external_connections_m02")
def test_expiry_base_score_with_missing_theta_basis(monkeypatch, iv_fields):
    row = _compare_expiry_with_120_percent_iv(monkeypatch, iv_fields, theta_basis_verified=False)
    assert row["theta_pct"] is None
    assert row["base_score"] == 60


@pytest.mark.parametrize("iv_fields", _M02_EXPIRY_IV_FORMATS)
@pytest.mark.usefixtures("block_external_connections_m02")
def test_expiry_base_score_with_verified_theta_basis(monkeypatch, iv_fields):
    row = _compare_expiry_with_120_percent_iv(monkeypatch, iv_fields, theta_basis_verified=True)
    assert row["theta_pct"] == pytest.approx(0.78)
    assert row["base_score"] == 80


@pytest.mark.parametrize(("iv", "expected_iv_percent"), [(1.2, 120.0), (.15, 15.0)])
@pytest.mark.usefixtures("block_external_connections_m02")
def test_short_option_normalizes_iv_units(iv, expected_iv_percent):
    result = ShortOptionAnalyzer().analyze_short_put(
        100.0, 95.0, 2.0, 45, -.25, -.04, iv, contract_multiplier=100,
    )
    assert result["relative_iv"]["iv_percent"] == pytest.approx(expected_iv_percent)


@pytest.mark.usefixtures("block_external_connections_m02")
def test_short_option_equivalent_iv_units_give_the_same_relative_score():
    analyzer = ShortOptionAnalyzer()
    inputs = dict(
        stock_price=100.0, strike_price=95.0, premium=2.0, days_to_expiration=45,
        delta=-.25, theta=-.04, contract_multiplier=100, realized_volatility_pct=50.0,
    )
    decimal = analyzer.analyze_short_put(**inputs, iv=.55)
    percent = analyzer.analyze_short_put(**inputs, iv=55.0)

    for result in (decimal, percent):
        relative_iv = result["relative_iv"]
        assert relative_iv["iv_percent"] == pytest.approx(55.0)
        assert relative_iv["source"] == "option_quote_and_historical_volatility"
        assert relative_iv["score"] is not None
    assert decimal["relative_iv"]["score"] == percent["relative_iv"]["score"]
    assert decimal["score"]["total_score"] == percent["score"]["total_score"]
