import logging

from calculation_layer.module17_implied_volatility import ImpliedVolatilityCalculator


def test_iv_root_trials_do_not_emit_trial_volatility_as_info(caplog):
    with caplog.at_level(logging.INFO):
        result = ImpliedVolatilityCalculator().calculate_implied_volatility(
            market_price=10.0,
            stock_price=100.0,
            strike_price=100.0,
            risk_free_rate=0.05,
            time_to_expiration=0.5,
            option_type="call",
        )

    assert result.converged is True
    info_messages = [record.getMessage() for record in caplog.records]
    assert not any("波動率: 500.00%" in message for message in info_messages)
    assert not any("波動率: 0.10%" in message for message in info_messages)
    assert any("隱含波動率:" in message for message in info_messages)


def test_nonconverged_iv_bound_is_labelled_diagnostic_not_market_iv(caplog):
    with caplog.at_level(logging.WARNING):
        result = ImpliedVolatilityCalculator(max_iterations=5).calculate_implied_volatility(
            market_price=100.0,
            stock_price=100.0,
            strike_price=100.0,
            risk_free_rate=0.05,
            time_to_expiration=0.5,
            option_type="call",
        )

    assert result.converged is False
    warning_messages = [record.getMessage() for record in caplog.records]
    assert any("bounded diagnostic IV" in message for message in warning_messages)
    assert any("not market IV" in message for message in warning_messages)
