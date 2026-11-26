from output_layer.report_generator import _report_generator_guardrail_market_context


def test_provider_reported_ex_date_is_not_marked_as_fully_ready():
    context = _report_generator_guardrail_market_context(
        {
            'ticker': 'AAPL',
            'analysis_date': '2026-11-17',
            'ex_dividend_date': '2026-12-01',
            'dividend_event_status': 'provider_reported_next',
            'dividend_event_source': 'yfinance_info',
            'dividend_yield': 0.005,
        },
        {},
    )

    assert context['ex_dividend_readiness'] == 'provider_reported_unconfirmed'
    assert context['dividend_event_source'] == 'yfinance_info'
    assert any('provider-reported' in warning for warning in context['warnings'])


def test_historical_only_dividend_status_does_not_create_an_ex_date():
    context = _report_generator_guardrail_market_context(
        {
            'ticker': 'AAPL',
            'analysis_date': '2026-11-17',
            'ex_dividend_date': '',
            'dividend_event_status': 'historical_only',
            'dividend_yield': 0.005,
        },
        {},
    )

    assert context['ex_dividend_date'] == ''
    assert context['ex_dividend_readiness'] == 'missing'
