from types import SimpleNamespace

from main import OptionsAnalysisSystem


def test_candidate_scan_requests_all_available_strikes_without_secondary_chain_fallback():
    requested = []

    def get_option_chain(*args, **kwargs):
        requested.append((args, kwargs))
        return {
            "calls": [],
            "puts": [],
            "strike_scope": "all_available",
            "contract_coverage": {"full_strike_coverage": True},
        }

    system = OptionsAnalysisSystem.__new__(OptionsAnalysisSystem)
    system.fetcher = SimpleNamespace(get_option_chain=get_option_chain)

    chain, scope = system._get_option_chain_for_candidate_scan("AAPL", "2026-12-18", 250.0)

    assert chain["strike_scope"] == "all_available"
    assert scope == "all_available"
    assert requested[0][1]["include_all_strikes"] is True
    assert requested[0][1]["allow_fallback_to_secondary"] is False


def test_legacy_candidate_chain_is_marked_as_bounded_coverage():
    def get_option_chain(ticker, expiration, allow_fallback_to_secondary, current_price):
        return {"calls": [], "puts": []}

    system = OptionsAnalysisSystem.__new__(OptionsAnalysisSystem)
    system.fetcher = SimpleNamespace(get_option_chain=get_option_chain)

    chain, scope = system._get_option_chain_for_candidate_scan("AAPL", "2026-12-18", 250.0)

    assert chain is not None
    assert scope == "legacy_bounded"


def test_candidate_scan_does_not_infer_full_coverage_from_request_alone():
    def get_option_chain(*args, **kwargs):
        return {"calls": [], "puts": []}

    system = OptionsAnalysisSystem.__new__(OptionsAnalysisSystem)
    system.fetcher = SimpleNamespace(get_option_chain=get_option_chain)

    chain, scope = system._get_option_chain_for_candidate_scan("AAPL", "2026-12-18", 250.0)

    assert chain is not None
    assert scope == "unknown"


def test_analysis_prefetches_full_chain_for_the_main_expiration():
    requested = {}
    payload = {
        'expiration_date': '2026-12-18',
        'option_chain': {'strike_scope': 'all_available'},
    }

    def get_complete_analysis_data(*args, **kwargs):
        requested.update(kwargs)
        return payload

    system = OptionsAnalysisSystem.__new__(OptionsAnalysisSystem)
    system.fetcher = SimpleNamespace(get_complete_analysis_data=get_complete_analysis_data)

    result = system._prepare_analysis_data('AAPL', expiration='2026-12-18')

    assert result['option_chain']['strike_scope'] == 'all_available'
    assert requested['include_all_strikes'] is True
