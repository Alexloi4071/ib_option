from datetime import datetime

import pandas as pd
import pytest

from main import OptionsAnalysisSystem
from utils.options_calendar import EASTERN


class _MarketCalendar:
    def __init__(self, closes):
        self.closes = closes

    def schedule(self, start_date, end_date):
        close = self.closes.get(start_date)
        return pd.DataFrame({'market_close': [close] if close is not None else []})


def test_expiration_context_keeps_zero_calendar_days_and_uses_intraday_time():
    calendar = _MarketCalendar({
        '2026-10-19': pd.Timestamp('2026-10-19 20:00:00', tz='UTC'),
    })

    context = OptionsAnalysisSystem._build_expiration_context(
        '2026-10-19',
        now=datetime(2026, 10, 19, 15, 30, tzinfo=EASTERN),
        market_calendar=calendar,
        uses_trading_day_count=True,
    )

    assert context['calendar_days_to_expiration'] == 0
    assert context['trading_days_to_expiration'] == 1
    assert context['days_to_expiration'] == 1
    assert context['time_to_expiration_years'] == pytest.approx(0.5 / (365 * 24))


def test_expiration_context_rejects_a_same_day_expiry_after_market_close():
    calendar = _MarketCalendar({
        '2026-10-19': pd.Timestamp('2026-10-19 20:00:00', tz='UTC'),
    })

    with pytest.raises(ValueError, match='交易時段已結束'):
        OptionsAnalysisSystem._build_expiration_context(
            '2026-10-19',
            now=datetime(2026, 10, 19, 16, 1, tzinfo=EASTERN),
            market_calendar=calendar,
            uses_trading_day_count=True,
        )
