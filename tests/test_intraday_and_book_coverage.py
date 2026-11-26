from datetime import datetime

import numpy as np
import pandas as pd
import pytest
from datetime import date, datetime

from calculation_layer.book_rule_metadata import analysis_rule_context
from calculation_layer.module_vwap_intraday import VWAPIntradayAnalyzer
from calculation_layer.module_orb import ORBAnalyzer
from calculation_layer.intraday_session import eastern_session_date
from main import OptionsAnalysisSystem
from output_layer.report_generator import ReportGenerator


def _bars(freq="15min", count=8):
    index = pd.date_range("2026-10-26 09:30", periods=count, freq=freq)
    close = np.linspace(100.0, 101.0, count)
    return pd.DataFrame(
        {
            "Open": close,
            "High": close + 0.5,
            "Low": close - 0.5,
            "Close": close,
            "Volume": np.full(count, 1000),
        },
        index=index,
    )


def test_phase8_orb_uses_actual_15m_bar_count_and_records_provenance():
    result = ORBAnalyzer(orb_minutes=15).calculate(
        "TEST", _bars(), 101.0, session_date=date(2026, 10, 26)
    )

    assert result.bar_minutes == 15.0
    assert result.opening_range_bars == 1
    assert result.to_dict()["opening_range_bars"] == 1
    assert result.to_dict()["session_date"] == "2026-10-26"


def test_intraday_modules_use_only_the_requested_eastern_session():
    bars = pd.DataFrame(
        {
            "High": [1000.0, 102.0, 200.0, 103.0],
            "Low": [1.0, 99.0, 1.0, 100.0],
            "Close": [500.0, 101.0, 150.0, 102.0],
            "Volume": [90000, 100, 70000, 300],
        },
        index=pd.DatetimeIndex(
            [
                "2026-10-26T13:30:00+00:00",
                "2026-10-27T13:30:00+00:00",
                "2026-10-27T13:45:00+00:00",
                "2026-10-27T14:00:00+00:00",
            ]
        ),
    )

    orb = ORBAnalyzer(orb_minutes=15, bar_minutes=15).calculate(
        "TEST", bars, 101.5, session_date=date(2026, 10, 27)
    )
    vwap = VWAPIntradayAnalyzer().calculate(
        "TEST", bars, 101.5, session_date=date(2026, 10, 27)
    )

    assert orb.opening_high == 102.0
    assert orb.opening_low == 99.0
    assert orb.opening_range_bars == 1
    assert orb.session_date == "2026-10-27"
    assert vwap.total_volume == 70400
    assert vwap.data_points == 3
    assert vwap.session_date == "2026-10-27"


def test_intraday_modules_do_not_fall_back_to_stale_sessions():
    stale = _bars(count=4)

    with pytest.raises(ValueError, match="no intraday bars for Eastern session"):
        VWAPIntradayAnalyzer().calculate(
            "TEST", stale, 101.0, session_date=date(2026, 10, 27)
        )

    with pytest.raises(ValueError, match="no intraday bars for Eastern session"):
        ORBAnalyzer(orb_minutes=15).calculate(
            "TEST", stale, 101.0, session_date=date(2026, 10, 27)
        )


def test_analysis_session_date_uses_eastern_market_date_from_hong_kong_time():
    hong_kong_run_time = datetime.fromisoformat("2026-11-05T01:37:00+08:00")

    assert eastern_session_date(hong_kong_run_time) == date(2026, 11, 4)


def test_phase8_availability_uses_configured_bar_size():
    system = OptionsAnalysisSystem.__new__(OptionsAnalysisSystem)
    gate = system._classify_intraday_phase8_availability(
        _bars(count=2), orb_minutes=15, bar_size="15 mins"
    )

    assert gate["required_orb_bars"] == 1
    assert gate["has_orb_data"] is True
    assert gate["bar_minutes"] == 15.0


def test_market_context_modules_return_explicit_provider_statuses():
    system = OptionsAnalysisSystem.__new__(OptionsAnalysisSystem)
    system.analysis_results = {}
    system.settings = type("Settings", (), {})()
    analysis_data = {
        "current_price": 101.0,
        "historical_data": _bars(freq="D", count=30),
        "ibkr_stock_snapshot": {},
    }

    result = system._run_market_context_modules(
        "TEST", analysis_data, intraday_df=_bars(), intraday_bar_size="15 mins"
    )

    assert result["module34_volume_profile"]["status"] == "success"
    assert result["module36_liquidity"]["status"] == "degraded"
    assert result["module35_large_orders"]["status"] == "unavailable"
    assert result["module37_short_interest"]["status"] == "unavailable"


def test_book_report_lists_all_sources_and_remaining_work(tmp_path):
    context = analysis_rule_context(tmp_path / "book")
    text = ReportGenerator(output_dir=str(tmp_path))._format_book_rule_metadata(context)

    assert context["book_coverage_summary"]["declared_book_count"] == 9
    assert "John Hull" in text
    assert "Yves Hilpisch" in text
    assert "blocked_0_labeled_records" in text
    assert "尚待完成：" in text
