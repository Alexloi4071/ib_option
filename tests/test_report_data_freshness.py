from datetime import datetime, timedelta, timezone

import pandas as pd

from output_layer.report_generator import ReportGenerator


def _raw_data(observed_at):
    return {
        "current_price": 100.0,
        "current_price_observed_at": observed_at,
        "freshness_max_age_seconds": 900,
        "quote_usable_for_execution": True,
        "stock_info": {
            "freshness": "observed_recent",
            "freshness_max_age_seconds": 900,
            "observed_at": observed_at,
            "quote_usable_for_execution": True,
        },
    }


def test_saved_underlying_snapshot_is_critical_after_execution_window(tmp_path):
    observed_at = (datetime.now(timezone.utc) - timedelta(seconds=901)).isoformat()
    quality = ReportGenerator(output_dir=str(tmp_path))._resolve_summary_data_quality(
        _raw_data(observed_at), api_status={}, calculation_results={}
    )

    assert quality["status"] == "critical"
    assert any("snapshot is stale" in reason for reason in quality["reasons"])


def test_recent_underlying_snapshot_remains_eligible_for_summary_quality(tmp_path):
    observed_at = datetime.now(timezone.utc).isoformat()
    quality = ReportGenerator(output_dir=str(tmp_path))._resolve_summary_data_quality(
        _raw_data(observed_at), api_status={}, calculation_results={}
    )

    assert quality["status"] == "sufficient"
    assert not any("snapshot is stale" in reason for reason in quality["reasons"])


def test_failed_live_revalidation_is_explicitly_historical_and_critical(tmp_path):
    raw_data = _raw_data(datetime.now(timezone.utc).isoformat())
    raw_data["revalidation_context"] = {
        "status": "historical_snapshot",
        "live_refresh_status": "failed",
        "live_refresh_target": "127.0.0.1:4002",
        "live_refresh_error": "connection refused",
        "snapshot_generated_at": "2026-10-29T23:34:20+08:00",
        "snapshot_analysis_timestamp": "2026-10-29T23:34:20+08:00",
        "current_intraday": False,
        "note": "The report must not be treated as current intraday data.",
    }
    generator = ReportGenerator(output_dir=str(tmp_path))

    quality = generator._resolve_summary_data_quality(
        raw_data, api_status={}, calculation_results={}
    )
    assert quality["status"] == "critical"
    assert any("historical snapshot" in reason for reason in quality["reasons"])
    assert any("current intraday" in reason for reason in quality["reasons"])

    summary = generator._build_report_summary(raw_data, {}, api_status={})
    assert summary["revalidation_context"]["live_refresh_status"] == "failed"
    text = generator._format_decision_summary("AAPL", raw_data, {}, api_status={})
    assert "重新驗證資訊：" in text
    assert "127.0.0.1:4002" in text


def test_historical_snapshot_without_refresh_attempt_is_not_reported_as_failed_refresh(tmp_path):
    raw_data = _raw_data(datetime.now(timezone.utc).isoformat())
    raw_data["revalidation_context"] = {
        "status": "historical_snapshot",
        "live_refresh_attempted": False,
        "current_intraday": False,
    }

    quality = ReportGenerator(output_dir=str(tmp_path))._resolve_summary_data_quality(
        raw_data, api_status={}, calculation_results={}
    )

    assert quality["status"] == "critical"
    assert any("historical snapshot" in reason for reason in quality["reasons"])
    assert not any("refresh failed" in reason.lower() for reason in quality["reasons"])


def test_json_report_preserves_historical_bar_timestamps_and_lineage(tmp_path):
    index = pd.date_range('2026-11-02 09:30', periods=2, freq='D', tz='America/New_York')
    history = pd.DataFrame(
        {
            'Open': [100.0, 101.0], 'High': [102.0, 103.0],
            'Low': [99.0, 100.0], 'Close': [101.0, 102.0],
            'Volume': [1000, 1200],
        },
        index=index,
    )
    history.attrs['data_source'] = 'IBKR'
    history.attrs['historical_data_lineage'] = {
        'ticker': 'AAPL', 'source': 'IBKR', 'requested_period': '1y',
        'requested_interval': '1d', 'bar_interval': '1d',
        'source_timezone': 'America/New_York',
        'returned_rows': 2,
        'first_bar_timestamp': index[0].isoformat(),
        'last_bar_timestamp': index[-1].isoformat(),
        'timestamp_timezone': 'America/New_York',
    }

    report = ReportGenerator(output_dir=str(tmp_path))._generate_json_report(
        'AAPL', '2026-11-06', {'historical_data': history}, {},
    )

    saved_rows = report['raw_data']['historical_data']
    assert len(saved_rows) == 2
    assert saved_rows[0]['bar_timestamp'] == index[0].isoformat()
    assert saved_rows[-1]['bar_timestamp'] == index[-1].isoformat()
    assert report['raw_data']['historical_data_lineage']['source'] == 'IBKR'
    assert report['raw_data']['historical_data_lineage']['requested_interval'] == '1d'
    assert report['report_consistency']['historical_data_lineage_audit']['status'] == 'PASS'


def test_decision_summary_discloses_quote_sources_and_selected_underlying_basis(tmp_path):
    raw_data = {
        "current_price": 352.91,
        "current_price_source": "ibkr_live_tick",
        "current_price_source_timestamp": None,
        "current_price_observed_at": "2026-11-04T18:44:04+00:00",
        "current_price_realtime_eligible": False,
        "stock_info": {
            "quote_source_observations": [
                {
                    "provider": "Finnhub",
                    "price": 352.90,
                    "freshness": "fresh",
                    "realtime_eligible": True,
                        "selected_by_stock_info_policy": True,
                },
                {
                    "provider": "Alpha Vantage",
                    "price": 331.90,
                    "source_timestamp_status": "unavailable",
                    "freshness": "unknown",
                    "realtime_eligible": False,
                    "rejection_reason": "來源時間戳缺失，未採用作即時股價",
                },
                    {
                        "provider": "IBKR",
                        "price": 352.91,
                        "source_timestamp_status": "unavailable",
                        "freshness": "observed_recent",
                        "realtime_eligible": False,
                        "quote_usable_for_execution": True,
                        "market_data_type": 1,
                        "selected_by_stock_info_policy": False,
                    },
            ],
        },
    }

    generator = ReportGenerator(output_dir=str(tmp_path))
    report = generator._format_decision_summary("AAPL", raw_data, {}, api_status={})
    json_report = generator._generate_json_report(
        "AAPL", "2026-11-05", raw_data, {}, api_status={}
    )

    assert "模型採用正股基準：$352.91" in report
    assert "供應商時間戳：未提供" in report
    assert "Alpha Vantage：$331.90；未採用來源" in report
    assert "盈透證券：$352.91；採用來源" in report
    assert "來源時間戳缺失，未採用作即時股價" in report
    assert "與模型基準差額 -21.01" in report
    assert json_report["report_summary"]["quote_source_observations"][1]["price"] == 331.90
    assert json_report["raw_data"]["stock_info"]["quote_source_observations"][1]["source_timestamp_status"] == "unavailable"
    observations = json_report["report_summary"]["quote_source_observations"]
    assert observations[0]["selected_by_stock_info_policy"] is True
    assert observations[0]["selected_for_model_reference"] is False
    assert observations[2]["selected_for_model_reference"] is True


def test_report_backfills_expiration_on_legacy_module22_rows():
    calculations = {
        "module22_optimal_strike": {
            "long_call": {"top_recommendations": [{"strike": 105.0}]}
        }
    }

    ReportGenerator._backfill_ranked_contract_expirations(
        {"expiration_date": "2026-12-18"}, calculations
    )

    assert calculations["module22_optimal_strike"]["long_call"]["expiration"] == "2026-12-18"
    assert calculations["module22_optimal_strike"]["long_call"]["top_recommendations"][0]["expiration"] == "2026-12-18"


def test_report_reconciles_stale_module26_contract_inputs_to_canonical_context():
    calculations = {
        "module24_technical_direction": {
            "combined_direction": "bullish",
            "confidence": "High",
        },
        "canonical_option_context": {
            "long_call": {
                "strike": 350.0,
                "expiration": "2026-12-18",
                "premium_per_share": 13.35,
                "premium_basis": "ask",
                "delta": 0.53,
                "theta": -0.22,
                "open_interest": 28858,
                "volume": 4070,
                "bid": 13.05,
                "ask": 13.35,
                "last_price": 13.10,
                "mark_price": 13.32,
                "contract": {
                    "strike": 350.0,
                    "impliedVolatility": 25.0,
                    "delta": 0.53,
                    "theta": -0.22,
                },
            },
            "long_put": {
                "strike": 345.0,
                "expiration": "2026-12-18",
                "premium_per_share": 10.60,
                "premium_basis": "ask",
                "delta": -0.42,
                "theta": -0.29,
                "open_interest": 3851,
                "volume": 860,
                "bid": 10.35,
                "ask": 10.60,
                "last_price": 10.70,
                "mark_price": 10.52,
                "contract": {
                    "strike": 345.0,
                    "impliedVolatility": 25.5,
                    "delta": -0.42,
                    "theta": -0.29,
                },
            },
        },
        "module26_long_option_analysis": {
            "long_call": {"status": "success", "input": {
                "stock_price": 349.0, "strike_price": 265.0, "premium": 86.5,
                "days_to_expiration": 36, "delta": 0.98, "theta": -0.05,
            }},
            "long_put": {"status": "success", "input": {
                "stock_price": 349.0, "strike_price": 265.0, "premium": 0.33,
                "days_to_expiration": 36, "delta": -0.02, "theta": -0.02,
            }},
        },
    }

    normalized = ReportGenerator._normalize_report_calibration(
        calculations,
        raw_data={"implied_volatility": 25.0},
    )
    module26 = normalized["module26_long_option_analysis"]
    assert module26["report_reconciliation"]["status"] == "reconciled"
    assert module26["long_call"]["input"]["strike_price"] == 350.0
    assert module26["long_call"]["input"]["premium"] == 13.35
    assert module26["long_put"]["input"]["strike_price"] == 345.0
    assert module26["long_put"]["input"]["premium"] == 10.60


def test_report_reconciles_available_module26_leg_when_other_side_is_missing():
    calculations = {
        "module24_technical_direction": {
            "combined_direction": "bullish",
            "confidence": "High",
        },
        "canonical_option_context": {
            "long_call": {
                "strike": 350.0,
                "expiration": "2026-12-18",
                "premium_per_share": 10.0,
                "premium_basis": "ask",
                "contract": {"strike": 350.0, "impliedVolatility": 25.0},
            },
        },
        "module26_long_option_analysis": {
            "long_call": {
                "status": "success",
                "input": {
                    "stock_price": 349.0,
                    "strike_price": 345.0,
                    "premium": 9.0,
                    "days_to_expiration": 36,
                },
            },
            "long_put": {
                "status": "unavailable",
                "reason": "put quote unavailable",
            },
        },
    }

    normalized = ReportGenerator._normalize_report_calibration(
        calculations,
        raw_data={
            "current_price": 349.0,
            "trading_days_to_expiration": 36,
            "expiration_date": "2026-12-18",
            "implied_volatility": 25.0,
        },
    )

    module26 = normalized["module26_long_option_analysis"]
    assert module26["report_reconciliation"]["status"] == "reconciled"
    assert module26["report_reconciliation"]["legs_reconciled"] == ["long_call"]
    assert module26["long_call"]["input"]["strike_price"] == 350.0
    assert module26["long_call"]["input"]["premium"] == 10.0
    assert module26["long_put"]["status"] == "unavailable"
