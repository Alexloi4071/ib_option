import pytest

from data_layer.ibkr_client import (
    is_ibkr_client_id_conflict,
    normalize_ibkr_expiration,
    normalize_ibkr_percentage_value,
)


def test_normalize_ibkr_expiration_accepts_slash_format():
    normalized = normalize_ibkr_expiration('2026/6/18')

    assert normalized['canonical'] == '2026-06-18'
    assert normalized['ibkr'] == '20260618'


def test_normalize_ibkr_expiration_accepts_compact_format():
    normalized = normalize_ibkr_expiration('20260618')

    assert normalized['canonical'] == '2026-06-18'
    assert normalized['ibkr'] == '20260618'


def test_normalize_ibkr_expiration_rejects_invalid_format():
    with pytest.raises(ValueError):
        normalize_ibkr_expiration('18-06-2026')


def test_is_ibkr_client_id_conflict_matches_error_code_without_message():
    assert is_ibkr_client_id_conflict('', error_code=326) is True


def test_is_ibkr_client_id_conflict_matches_message_text():
    assert is_ibkr_client_id_conflict(
        'Unable to connect as the client id is already in use. Retry with a unique client id.'
    ) is True


def test_normalize_ibkr_percentage_value_converts_decimal_to_percent():
    assert normalize_ibkr_percentage_value(0.40361412485526327) == pytest.approx(40.36141248552633)


def test_normalize_ibkr_percentage_value_preserves_existing_percent():
    assert normalize_ibkr_percentage_value(40.36) == pytest.approx(40.36)
