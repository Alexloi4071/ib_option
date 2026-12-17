import pytest

from main import OptionsAnalysisSystem
from calculation_layer.manual_review_audit import resolve_review_path


def test_manual_option_type_normalizes_call_and_put_without_swapping():
    assert OptionsAnalysisSystem._normalize_manual_option_type('call') == 'C'
    assert OptionsAnalysisSystem._normalize_manual_option_type('P') == 'P'
    with pytest.raises(ValueError):
        OptionsAnalysisSystem._normalize_manual_option_type('X')


def test_review_path_rejects_traversal(tmp_path):
    with pytest.raises(ValueError):
        resolve_review_path(tmp_path, tmp_path / '..' / 'secret.json')
    with pytest.raises(ValueError):
        resolve_review_path(tmp_path, tmp_path / 'AAPL' / 'other' / 'review.json')


def test_exact_strike_lookup_does_not_silently_use_nearest():
    rows = [{'strike': 100.0, 'right': 'C'}]
    assert OptionsAnalysisSystem._find_contract_by_strike(rows, preferred_strike=101.0) is None
