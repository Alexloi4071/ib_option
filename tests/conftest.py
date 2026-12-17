import pytest


@pytest.fixture
def synthetic_account_id() -> str:
    """Stable fabricated account identifier for offline report/margin fixtures."""
    return 'DU00000000'
