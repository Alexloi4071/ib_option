from datetime import date

from calculation_layer.module_0dte_filter import ExpiryAssessment, ZeroDTEFilter, ZeroDTEResult


class DummyTradingDaysCalculator:
    def calculate_trading_days(self, start_date, end_date):
        start = start_date.date() if hasattr(start_date, "date") else start_date
        end = end_date.date() if hasattr(end_date, "date") else end_date
        return max(0, (end - start).days - 2)


def test_assess_expiration_exposes_calendar_and_trading_dte():
    filter_ = ZeroDTEFilter()
    assessment = filter_._assess_expiration(
        exp_str="2026-03-20",
        today=date(2026, 3, 17),
        time_period="morning",
        trading_days_calculator=DummyTradingDaysCalculator(),
    )

    assert assessment.dte == 3
    assert assessment.calendar_dte == 3
    assert assessment.trading_dte == 1


def test_zero_dte_result_to_dict_exposes_dual_day_counts_and_aliases():
    result = ZeroDTEResult(
        ticker="TEST",
        current_price=100.0,
        analysis_date="2026-03-17",
        expirations_assessed=[
            ExpiryAssessment(
                expiration="2026-03-20",
                dte=3,
                calendar_dte=3,
                trading_dte=1,
                is_0dte=False,
                is_1dte=False,
                is_this_week=True,
                is_monthly=False,
                theta_risk="medium",
                gamma_risk="medium",
                liquidity_note="ok",
                suitability="suitable",
                suitability_reason="test",
            )
        ],
        recommended_expiry="2026-03-20",
        recommended_dte=3,
        recommended_calendar_dte=3,
        recommended_trading_dte=1,
        recommendation_reason="test",
        current_hour_et=10,
        time_period="morning",
        time_note="test",
        vwap_signal="bullish",
        orb_signal="long_call",
        combined_signal="bullish",
    )

    data = result.to_dict()

    assert data["recommended_dte"] == 3
    assert data["recommended_calendar_dte"] == 3
    assert data["recommended_trading_dte"] == 1
    assert data["day_count_basis"] == "calendar_days"
    assert data["time_period"] == "morning"
    assert data["expirations_assessed"][0]["calendar_dte"] == 3
    assert data["expirations"][0]["trading_dte"] == 1
