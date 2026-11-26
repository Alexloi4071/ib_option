import pytest

from utils.option_contract_terms import resolve_contract_multiplier


@pytest.mark.parametrize(
    "sources,expected,status",
    [
        (({"multiplier": "100"},), 100, "valid"),
        (({"multiplier": 10}, {"contract_multiplier": 10}), 10, "valid"),
        (({},), None, "missing"),
        (({"multiplier": 0},), None, "invalid"),
        (({"multiplier": 100.5},), None, "invalid"),
        (({"multiplier": "NaN"},), None, "invalid"),
        (({"multiplier": 100}, {"multiplier": 10}), None, "conflict"),
    ],
)
def test_multiplier_resolution_is_explicit_and_rejects_invalid_or_conflicting_values(
    sources, expected, status
):
    assert resolve_contract_multiplier(*sources) == (expected, status)
