from calculation_layer.ibkr_quote_quality import assess_ibkr_quote
from data_layer.freshness import assess_freshness

def test_ibkr_quote_quality_prioritizes_ibkr_and_flags_stale_wide_quote():
    result = assess_ibkr_quote({"bid": 1, "ask": 2, "market_data_type": 2, "greeks_source": "ibkr"})
    assert result["source_priority"] == "ibkr"
    assert result["greeks_priority"] == "ibkr_then_self_calculated"
    assert result["status"] == "degraded"
    assert "delayed_or_frozen_market_data" in result["warnings"]

def test_quote_quality_recognizes_market_data_names():
    result = assess_ibkr_quote({"bid": 1, "ask": 1.1, "market_data_type": "Frozen"})
    assert "delayed_or_frozen_market_data" in result["warnings"]

def test_quote_quality_flags_stale_quote_and_oi():
    result = assess_ibkr_quote({"bid": 1, "ask": 1.1, "quote_age_seconds": 901, "open_interest_age_days": 3, "exchange": "CBOE"})
    assert "stale_quote" in result["warnings"]
    assert "open_interest_may_be_stale" in result["warnings"]
    assert result["exchange"] == "CBOE"
    assert result['open_interest_freshness'] == 'stale_2_5_days'


def test_quote_quality_distinguishes_open_interest_over_five_days():
    result = assess_ibkr_quote({
        "bid": 1,
        "ask": 1.1,
        "open_interest_age_days": 6,
        "exchange": "CBOE",
    })

    assert result["open_interest_freshness"] == "stale_over_5_days"
    assert "stale_open_interest" in result["warnings"]


def test_quote_quality_can_be_replayed_at_explicit_historical_time():
    quote = {
        'bid': 1.0,
        'ask': 1.1,
        'exchange': 'CBOE',
        'market_data_type': 1,
        'data_source': 'ibkr_snapshot',
        'observed_at': '2026-11-07T00:00:00+00:00',
    }

    historical = assess_ibkr_quote(
        quote,
        now='2026-11-07T00:01:00+00:00',
    )
    current = assess_ibkr_quote(
        quote,
        now='2026-11-16T00:00:00+00:00',
    )

    assert historical['quote_freshness'] == 'observed_recent'
    assert 'stale_quote' not in historical['warnings']
    assert current['quote_freshness'] == 'stale'
    assert 'stale_quote' in current['warnings']


def test_quote_quality_marks_open_interest_freshness_unknown_without_asof_age():
    result = assess_ibkr_quote({
        'bid': 1, 'ask': 1.1, 'open_interest': 250, 'exchange': 'CBOE',
    })
    assert result['open_interest_freshness'] == 'unknown'
    assert 'open_interest_age_unavailable' in result['warnings']


def test_quote_quality_accepts_recent_open_interest_age():
    result = assess_ibkr_quote({
        'bid': 1, 'ask': 1.1, 'open_interest': 250,
        'open_interest_age_days': 1, 'exchange': 'CBOE',
    })
    assert result['open_interest_freshness'] == 'fresh'
    assert 'stale_open_interest' not in result['warnings']

def test_quote_quality_preserves_exchange_provenance_and_condition():
    result = assess_ibkr_quote({"bid": 1, "ask": 1.1, "bid_exchange": "CBOE", "ask_exchange": "ISE", "quote_condition": "indicative"})
    assert result["bid_exchange"] == "CBOE"
    assert result["ask_exchange"] == "ISE"
    assert "non_executable_quote_condition" in result["warnings"]


def test_quote_quality_distinguishes_unavailable_condition_from_non_executable_condition():
    result = assess_ibkr_quote({"bid": 1, "ask": 1.1, "exchange": "CBOE", "quote_condition_available": False, "quote_condition_source": "not_available_from_reqMktData"})
    assert result["quote_condition_available"] is False
    assert result["quote_condition_source"] == "not_available_from_reqMktData"
    assert "non_executable_quote_condition" not in result["warnings"]


def test_quote_quality_flags_condition_lists_and_invalid_age_values():
    result = assess_ibkr_quote({
        "bid": 1,
        "ask": 1.1,
        "exchange": "CBOE",
        "quote_conditions": ["I", "not firm"],
        "quote_age_seconds": "unknown",
    })
    assert "non_executable_quote_condition" in result["warnings"]
    assert "invalid_quote_age" in result["warnings"]


def test_quote_quality_flags_nan_quotes_as_invalid_and_missing():
    result = assess_ibkr_quote({"bid": float("nan"), "ask": 1.1, "exchange": "CBOE"})
    assert "invalid_quote_value" in result["warnings"]


def test_quote_quality_replays_normalized_invalid_quote_provenance():
    for missing in (float("nan"), None):
        result = assess_ibkr_quote({
            "bid": missing, "ask": missing, "exchange": "CBOE",
            "invalid_quote_fields": ["bid", "ask"],
        })
        assert result["warnings"].count("invalid_quote_value") == 1
        assert "one_sided_or_missing_quote" in result["warnings"]
        assert result["status"] == "degraded"


def test_quote_quality_preserves_fallback_greek_and_iv_provenance():
    result = assess_ibkr_quote({
        "bid": 1.0, "ask": 1.1, "exchange": "CBOE",
        "delta": 0.4, "implied_volatility_percent": 35.0,
        "greeks_source": "local_calculator_fallback",
        "iv_source": "self_calculated",
    })
    assert result["greeks_source"] == "local_calculator_fallback"
    assert result["iv_source"] == "self_calculated"
    assert result["greeks_reliability"] == "fallback_or_unknown"
    assert "self_calculated_greeks_fallback" in result["warnings"]
    assert "self_calculated_iv_fallback" in result["warnings"]


def test_quote_quality_derives_open_interest_age_only_from_explicit_timestamps():
    result = assess_ibkr_quote({
        "bid": 1.0, "ask": 1.1, "open_interest": 250,
        "open_interest_source": "ibkr_ticker_callOpenInterest",
        "open_interest_as_of": "2026-10-12T14:00:00+00:00",
        "open_interest_observed_at": "2026-10-13T14:00:00+00:00",
        "exchange": "CBOE",
    })
    assert result["open_interest_age_days"] == 1.0
    assert result["open_interest_freshness"] == "fresh"
    assert result["open_interest_as_of_status"] == "available"
    assert result["open_interest_source"] == "ibkr_ticker_callOpenInterest"
    assert "open_interest_age_unavailable" not in result["warnings"]


def test_quote_quality_infers_previous_nyse_close_before_thanksgiving():
    result = assess_ibkr_quote({
        'bid': 1.0,
        'ask': 1.1,
        'open_interest': 250,
        'observed_at': '2026-11-25T09:43:00-05:00',
        'exchange': 'CBOE',
    })

    assert result['open_interest_as_of'] == '2026-11-24T16:00:00-05:00'
    assert result['open_interest_as_of_source'] == 'inferred_previous_trading_day_close'
    assert result['open_interest_age_trading_days'] == 1
    assert result['open_interest_age_severity'] == 'INFO'


def test_quote_quality_infers_previous_friday_after_thanksgiving_holiday():
    result = assess_ibkr_quote({
        'bid': 1.0,
        'ask': 1.1,
        'open_interest': 250,
        'observed_at': '2026-11-30T09:00:00-05:00',
        'exchange': 'CBOE',
    })

    assert result['open_interest_as_of'] == '2026-11-27T16:00:00-05:00'
    assert result['open_interest_as_of_source'] == 'inferred_previous_trading_day_close'
    assert result['open_interest_age_trading_days'] == 1
    assert result['open_interest_age_severity'] == 'INFO'


def test_quote_quality_reports_quote_condition_and_exchange_statuses():
    unavailable = assess_ibkr_quote({
        "bid": 1.0, "ask": 1.1, "exchange": "CBOE",
        "quote_condition_available": False,
        "quote_condition_source": "not_available_from_reqMktData",
    })
    missing = assess_ibkr_quote({"bid": 1.0, "ask": 1.1})
    assert unavailable["quote_condition_status"] == "unavailable"
    assert unavailable["exchange_provenance_status"] == "present"
    assert missing["exchange_provenance_status"] == "missing"
    assert missing["quote_condition_status"] == "unverified"


def test_quote_quality_marks_estimated_bid_ask_as_non_executable():
    result = assess_ibkr_quote({
        "bid": 1.0,
        "ask": 1.1,
        "bid_ask_estimated": True,
        "bid_ask_source": "estimated_from_last",
        "exchange": "CBOE",
    })
    assert result["bid_ask_estimated"] is True
    assert result["quote_execution_status"] == "non_executable"
    assert "estimated_bid_ask" in result["warnings"]
    assert result["status"] == "degraded"


def test_quote_quality_requires_positive_sizes_on_both_quote_sides():
    missing = assess_ibkr_quote({
        'bid': 1.0,
        'ask': 1.1,
        'market_data_type': 1,
        'quote_observed_at': '2026-12-16T10:00:00-05:00',
    }, now='2026-12-16T10:00:01-05:00')
    sized = assess_ibkr_quote({
        'bid': 1.0,
        'ask': 1.1,
        'bid_size': 3,
        'ask_size': 4,
        'market_data_type': 1,
        'quote_observed_at': '2026-12-16T10:00:00-05:00',
    }, now='2026-12-16T10:00:01-05:00')

    assert 'quote_size_unavailable' in missing['warnings']
    assert 'quote_size_unavailable' not in sized['warnings']
    assert sized['bid_size'] == 3
    assert sized['ask_size'] == 4


def test_quote_quality_uses_legacy_alias_when_canonical_provenance_is_none():
    result = assess_ibkr_quote({
        "bid": 1.0,
        "ask": 1.1,
        "exchange": "CBOE",
        "open_interest": None,
        "openInterest": 42,
        "open_interest_source": None,
        "openInterestSource": "ibkr_legacy",
        "open_interest_as_of": None,
        "openInterestAsOf": "2026-10-13T14:00:00+00:00",
    })
    assert result["open_interest"] == 42
    assert result["open_interest_source"] == "ibkr_legacy"
    assert result["open_interest_as_of"] == "2026-10-13T14:00:00+00:00"


def test_quote_quality_does_not_preserve_unsupported_ibkr_oi_asof_claim():
    result = assess_ibkr_quote({
        'bid': 1.0,
        'ask': 1.1,
        'open_interest': 250,
        'open_interest_as_of': '2026-10-13T14:00:00+00:00',
        'open_interest_as_of_source': 'ibkr_api',
        'exchange': 'CBOE',
    })

    assert result['open_interest_as_of'] is None
    assert result['open_interest_as_of_source'] is None
    assert result['open_interest_as_of_status'] == 'unavailable'
