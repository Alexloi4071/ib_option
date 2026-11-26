import pytest

from calculation_layer.module6_hedge_quantity import HedgeQuantityCalculator


def test_hedge_quantity_uses_explicit_deliverable_shares():
    result = HedgeQuantityCalculator().calculate(
        stock_quantity=1000,
        stock_price=100.0,
        underlying_shares_per_contract=25,
    )

    assert result.hedge_contracts == 40
    assert result.coverage_percentage == 100.0
    assert result.to_dict()['underlying_shares_per_contract'] == 25


def test_hedge_quantity_does_not_assume_standard_100_share_deliverable():
    with pytest.raises(ValueError, match='交割股數不可用'):
        HedgeQuantityCalculator().calculate(
            stock_quantity=1000,
            stock_price=100.0,
        )


def test_delta_hedge_uses_deliverable_shares_per_contract():
    result = HedgeQuantityCalculator().calculate_with_delta(
        stock_quantity=1000,
        stock_price=100.0,
        option_delta=0.5,
        underlying_shares_per_contract=25,
    )

    assert result.hedge_contracts == 80
    assert result.coverage_percentage == 100.0
