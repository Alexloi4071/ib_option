import pytest
from datetime import datetime, timezone

from main import OptionsAnalysisSystem
from output_layer.report_generator import ReportGenerator
from calculation_layer.module12_annual_yield import AnnualYieldCalculator
from utils.validation import process_option_with_fallback


def _fresh_quote(**quote):
    return {
        'bid_size': 10,
        'ask_size': 10,
        'market_data_type': 1,
        'quote_observed_at': datetime.now(timezone.utc).isoformat(),
        **quote,
    }


def test_entry_premium_uses_executable_side_and_never_last_or_mark():
    quote = _fresh_quote(
        bid=0.90,
        ask=1.10,
        mark_price=1.00,
        last_price=1.05,
    )

    assert OptionsAnalysisSystem._option_entry_premium(quote, "buy") == 1.10
    assert OptionsAnalysisSystem._option_entry_premium(quote, "sell") == 0.90
    assert OptionsAnalysisSystem._option_entry_premium(
        _fresh_quote(mark_price=1.00, last_price=1.05), "buy"
    ) is None
    assert OptionsAnalysisSystem._option_entry_premium(
        _fresh_quote(mark_price=1.00, last_price=1.05), "sell"
    ) is None
    assert OptionsAnalysisSystem._option_entry_premium({"bid": 0, "ask": -1}, "buy") is None

    with pytest.raises(ValueError):
        OptionsAnalysisSystem._option_entry_premium(quote, "mid")


@pytest.mark.parametrize(
    'quote',
    [
        {'bid': 1.2, 'ask': 1.1, 'bid_size': 10, 'ask_size': 10},
        {'bid': 0.9, 'ask': 1.1, 'bid_size': 10, 'ask_size': 0},
        {'bid': 0.9, 'ask': 1.1, 'bid_size': 10, 'ask_size': 10, 'bid_ask_estimated': True},
        {'bid': 0.9, 'ask': 1.1, 'bid_size': 10, 'ask_size': 10,
         'quote_observed_at': '2020-01-01T00:00:00Z'},
    ],
)
def test_entry_premium_rejects_crossed_stale_estimated_or_unsized_quote(quote):
    enriched = _fresh_quote(**quote)

    assert OptionsAnalysisSystem._option_entry_premium(enriched, 'buy') is None
    assert OptionsAnalysisSystem._option_entry_premium(enriched, 'sell') is None


def test_bid_only_long_and_ask_only_short_are_unavailable():
    observed_at = datetime.now(timezone.utc).isoformat()
    bid_only = {
        'bid': 0.9, 'bid_size': 10, 'market_data_type': 1,
        'quote_observed_at': observed_at,
    }
    ask_only = {
        'ask': 1.1, 'ask_size': 10, 'market_data_type': 1,
        'quote_observed_at': observed_at,
    }

    assert OptionsAnalysisSystem._option_entry_premium(bid_only, 'buy') is None
    assert OptionsAnalysisSystem._option_entry_premium(ask_only, 'sell') is None


def test_contract_lookup_requires_an_exact_preferred_strike():
    contracts = [
        {'strike': 95.0, 'bid': 2.0, 'ask': 2.1},
        {'strike': 105.0, 'bid': 1.0, 'ask': 1.1},
    ]

    assert OptionsAnalysisSystem._find_contract_by_strike(
        contracts, preferred_strike=None, current_price=100.0,
    ) is None
    assert OptionsAnalysisSystem._find_contract_by_strike(
        contracts, preferred_strike=100.0,
    ) is None
    assert OptionsAnalysisSystem._find_contract_by_strike(
        contracts, preferred_strike=105.0,
    )['strike'] == 105.0


def test_bid_ask_estimates_are_kept_separate_from_execution_quotes():
    result = process_option_with_fallback({
        'strike': 100,
        'lastPrice': 1.0,
        'bid': None,
        'ask': None,
        'openInterest': 1000,
        'volume': 200,
    })

    assert result['bid'] is None
    assert result['ask'] is None
    assert result['estimated_bid'] > 0
    assert result['estimated_ask'] > result['estimated_bid']
    assert result['quote_execution_status'] == 'non_executable'


@pytest.mark.parametrize(
    "entry_side,quote,expected",
    [
        ("buy", {"ask": 1.10, "bid": 0.90, "markPrice": 1.00, "lastPrice": 1.05, "_fresh": True}, (1.10, "ask")),
        ("sell", {"ask": 1.10, "bid": 0.90, "markPrice": 1.00, "lastPrice": 1.05, "_fresh": True}, (0.90, "bid")),
        ("buy", {"bid": 0.90, "markPrice": 1.00, "lastPrice": 1.05}, (None, None)),
        ("sell", {"ask": 1.10, "markPrice": 1.00, "lastPrice": 1.05}, (None, None)),
    ],
)
def test_contract_entry_quote_resolver_fails_closed_without_entry_side_quote(
    entry_side, quote, expected
):
    payload = _fresh_quote(**{k: v for k, v in quote.items() if k != "_fresh"}) if quote.get("_fresh") else quote
    assert OptionsAnalysisSystem._resolve_entry_quote_from_contract(
        payload, entry_side=entry_side
    ) == expected


def test_contract_entry_quote_resolver_rejects_non_trade_side():
    with pytest.raises(ValueError, match="entry_side"):
        OptionsAnalysisSystem._resolve_entry_quote_from_contract(
            _fresh_quote(bid=0.90, ask=1.10), entry_side="mid"
        )


@pytest.mark.parametrize(
    "contract,expected",
    [
        ({"implied_volatility_decimal": 0.32}, 0.32),
        ({"implied_volatility_percent": 32.0}, 0.32),
        ({"impliedVolatility": 32.0}, 0.32),
        ({"impliedVolatility": 0.32, "greeks_source": "ibkr_model"}, 0.0032),
        ({"impliedVolatility": 0.32}, None),
    ],
)
def test_option_iv_unit_resolution_uses_provenance_and_rejects_ambiguous_raw_value(
    contract, expected
):
    actual = OptionsAnalysisSystem._option_iv_decimal(contract)
    if expected is None:
        assert actual is None
    else:
        assert actual == pytest.approx(expected)


@pytest.mark.parametrize(
    "strategy,side_key,quote_side",
    [
        ("long_call", "calls", "ask"),
        ("long_put", "puts", "ask"),
        ("short_call", "calls", "bid"),
        ("short_put", "puts", "bid"),
    ],
)
def test_pipeline_expiry_entry_carries_required_executable_quote_side(
    strategy, side_key, quote_side
):
    system = object.__new__(OptionsAnalysisSystem)
    expiry = {
        "expiration": "2026-12-18",
        "calls": [{"strike": 100, **_fresh_quote(bid=0.90, ask=1.10, lastPrice=1.00)}],
        "puts": [{"strike": 100, **_fresh_quote(bid=0.90, ask=1.10, lastPrice=1.00)}],
    }

    entry = system._build_strategy_expiration_entry(
        expiration_payload=expiry,
        strategy_key=strategy,
        preferred_strike=100,
        current_price=100,
    )

    option_data = entry["atm_call" if side_key == "calls" else "atm_put"]
    assert option_data["entry_quote_requirement"] == quote_side
    assert option_data["entry_price"] == (1.10 if quote_side == "ask" else 0.90)
    assert option_data["entry_price_basis"] == quote_side


def test_legacy_short_option_report_discloses_bid_entry_basis(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    report = generator._format_strategy_results(
        "module9_short_call",
        {
            "entry_quote": {"price_source": "bid", "premium_per_share": 0.90},
            "scenarios": [
                {
                    "strike_price": 100,
                    "option_premium": 0.90,
                    "breakeven_price": 100.90,
                    "stock_price_at_expiry": 100,
                    "profit_loss": 0.90,
                    "return_percentage": 100,
                }
            ],
        },
    )

    assert "進場權利金基準：賣方買價（bid）" in report


def test_covered_call_report_discloses_bid_and_calendar_day_basis(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    report = generator._format_module12_annual_yield(
        {
            "initial_premium": 8.90,
            "strike_price": 355,
            "stock_price": 353.33,
            "days_to_expiration": 30,
            "trading_days_to_expiration": 22,
            "calendar_days_to_expiration": 30,
            "day_count_basis": "calendar_days",
            "entry_price_source": "bid",
            "annualized_return": 30.62,
            "annualized_return_with_stock": 32.55,
            "break_even_price": 344.43,
            "max_profit": 10.57,
            "max_loss": 344.43,
        },
        summary={"recommended_strategy": "Observe / Wait", "trade_recommendation": "NO_TRADE"},
    )

    assert "權利金進場基準：賣出方買價（bid）" in report
    assert "到期日計數：交易日 22 天；日曆日 30 天；年化採用 日曆日" in report
    assert "名義年化權利金率：30.62%" in report
    assert "不代表風險調整後回報或策略建議" in report
    assert "本次整體交易判斷：觀望／等待；暫不交易" in report
    assert "風險收益比合理" not in report
    assert "????" not in report


def test_covered_call_metrics_use_bid_and_account_for_below_market_strike():
    metrics = AnnualYieldCalculator.calculate_covered_call_metrics(
        stock_price=100.0,
        strike_price=95.0,
        bid=8.0,
        calendar_days_to_expiration=30,
        trading_days_to_expiration=21,
        time_to_expiration_years=30 / 365,
    )

    assert metrics["initial_premium"] == 8.0
    assert metrics["entry_price_source"] == "bid"
    assert metrics["max_profit"] == 3.0  # $8 credit less $5 of capped stock upside
    assert metrics["max_loss"] == 92.0  # current market value less bid credit
    assert metrics["calendar_days_to_expiration"] == 30
    assert metrics["trading_days_to_expiration"] == 21


def test_covered_call_metrics_reject_missing_sell_side_bid():
    with pytest.raises(ValueError, match="bid must be a finite positive number"):
        AnnualYieldCalculator.calculate_covered_call_metrics(
            stock_price=100.0,
            strike_price=105.0,
            bid=0.0,
            calendar_days_to_expiration=30,
            trading_days_to_expiration=21,
            time_to_expiration_years=30 / 365,
        )


def test_covered_call_metrics_reject_bid_below_intrinsic():
    with pytest.raises(ValueError, match="bid is below call intrinsic value"):
        AnnualYieldCalculator.calculate_covered_call_metrics(
            stock_price=100.0,
            strike_price=95.0,
            bid=4.90,
            calendar_days_to_expiration=30,
            trading_days_to_expiration=21,
            time_to_expiration_years=30 / 365,
        )
