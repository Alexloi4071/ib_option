"""Unit tests for scripts/run_web_v3_analysis.py summary extraction and wiring."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.run_web_v3_analysis import extract_web_summary


def test_extract_web_summary_reads_saved_report_json_and_68_range(tmp_path: Path):
    report_json = tmp_path / "GOOG_analysis.json"
    report_json.write_text(
        json.dumps({
            "report_summary": {
                "current_price": 278.61,
                "trade_recommendation": "NO_TRADE",
                "recommended_strategy": "Observe / Wait",
                "trade_reason": "Outside RTH / Frozen quote",
                "recommended_strike": None,
                "final_execution_gate": {"status": "blocked"},
            }
        }),
        encoding="utf-8",
    )

    result = {
        "status": "success",
        "raw_data": {
            "expiration_date": "2027-01-15",
            "current_price": 278.61,
            "option_chain_source": "ibkr",
        },
        "calculations": {
            "module1_support_resistance": {
                "support_level": 200.0,
                "resistance_level": 350.0,
                "confidence": "90%",
            },
            "module1_support_resistance_multi": {
                "results": {
                    "68%": {
                        "support": 250.5,
                        "resistance": 309.8,
                        "move_percentage": 10.6,
                    },
                    "90%": {
                        "support": 230.0,
                        "resistance": 330.0,
                        "move_percentage": 17.4,
                    },
                }
            },
        },
        "report": {
            "json_file": str(report_json),
            "csv_file": str(tmp_path / "GOOG.csv"),
            "text_file": str(tmp_path / "GOOG.txt"),
        },
    }

    summary = extract_web_summary(
        result, ticker="GOOG", expiration="2027-01-15", use_ibkr=True
    )

    assert summary["status"] == "success"
    assert summary["ticker"] == "GOOG"
    assert summary["expiration"] == "2027-01-15"
    assert summary["current_price"] == 278.61
    assert summary["option_chain_source"] == "ibkr"
    assert summary["trade_recommendation"] == "NO_TRADE"
    assert summary["recommended_strategy"] == "Observe / Wait"
    assert summary["trade_reason"] == "Outside RTH / Frozen quote"
    assert summary["expected_range_68"] == {
        "support": 250.5,
        "resistance": 309.8,
        "move_percentage": 10.6,
    }
    assert summary["report_files"]["json_file"] == str(report_json)
    assert summary["read_only"] is True
    assert summary["ibkr_mode"] == "paper"


def test_extract_web_summary_does_not_confuse_90pct_range_for_68pct():
    result = {
        "status": "success",
        "raw_data": {"expiration_date": "2027-01-15", "current_price": 100.0},
        "calculations": {
            "module1_support_resistance": {
                "support_level": 80.0,
                "resistance_level": 120.0,
            }
        },
        "report": {},
    }

    summary = extract_web_summary(
        result, ticker="TEST", expiration="2027-01-15", use_ibkr=False
    )

    assert summary["expected_range_68"] is None
    assert summary["ibkr_mode"] == "offline_no_ibkr"


def test_extract_web_summary_handles_error_and_non_dict():
    err = extract_web_summary(
        {"status": "error", "message": "boom", "error_type": "runtime"},
        ticker="GOOG",
        expiration="2027-01-15",
        use_ibkr=True,
    )
    assert err["status"] == "error"
    assert err["message"] == "boom"
    assert err["error_type"] == "runtime"

    bad = extract_web_summary(None, ticker="GOOG", expiration=None, use_ibkr=True)
    assert bad["status"] == "error"


def test_extract_web_summary_includes_four_directions_and_blocking_reasons():
    result = {
        "status": "success",
        "raw_data": {
            "expiration_date": "2027-01-29",
            "current_price": 32.84,
            "option_chain_source": "ibkr_snapshot",
        },
        "calculations": {
            "module22_optimal_strike": {
                "status": "skipped",
                "reason": "Wide bid/ask spread rate is 52.1%; Positive open interest coverage is only 0.0%",
                "session_type": "closed",
                "execution_mode": "quote_only",
                "coverage_audit": {"reasons": ["Wide bid/ask spread rate is 52.1%"]},
                "long_call": {"analyzed_strikes": [], "total_analyzed": 0},
                "long_put": {"analyzed_strikes": [], "total_analyzed": 0},
                "short_call": {"analyzed_strikes": [], "total_analyzed": 0},
                "short_put": {"analyzed_strikes": [], "total_analyzed": 0},
            },
            "module24_technical_direction": {"daily_trend": {"trend": "Bullish", "score": 75.0}},
            "module20_fundamental_health": {"grade": "B - 良好", "score_percentage": 62.5},
            "module18_historical_volatility": {
                "iv_hv_comparison": {"historical_volatility_percent": 28.58, "iv_hv_ratio": 0.8}
            },
            "option_pricing_inputs": {
                "rate": {
                    "status": "term_matched_treasury_proxy",
                    "rate_percent": 4.38,
                    "source": "US_Treasury_Daily_Par_Yield_Curve",
                }
            },
            "bullish_structure_comparator": {
                "status": "available",
                "thesis": "bullish rebound",
                "diagnostic_preferred_structure": "Buy Stock",
                "preferred_reason": "IV is near neutral.",
            },
        },
        "report": {
            "report_summary": {
                "direction": "Bullish",
                "direction_confidence": "Low",
                "iv_environment": "NORMAL",
                "implied_volatility": 22.9,
                "trade_recommendation": "NO_TRADE",
                "recommended_strategy": "Observe / Wait",
                "trade_reason": "Manual review is still pending.",
                "core_option_execution_reasons": ["Underlying price snapshot is stale"],
            }
        },
    }

    summary = extract_web_summary(
        result, ticker="ZIM", expiration="2027-01-29", use_ibkr=True
    )

    assert summary["direction"] == "Bullish"
    assert summary["direction_confidence"] == "Low"
    assert summary["technical_score"] == 75.0
    assert summary["fundamental_grade"] == "B - 良好"
    assert summary["risk_free_rate_source"] == "US_Treasury_Daily_Par_Yield_Curve"
    assert summary["structure_diagnostic"]["preferred_structure"] == "Buy Stock"
    assert len(summary["four_directions"]) == 4
    assert all(row["status"] == "skipped" for row in summary["four_directions"])
    assert "Underlying price snapshot is stale" in summary["blocking_reasons"]
    assert "Wide bid/ask spread rate is 52.1%" in summary["blocking_reasons"]


def test_extract_web_summary_reads_real_module22_top_recommendations_and_composite_score():
    result = {
        "status": "success",
        "raw_data": {"expiration_date": "2027-01-29", "current_price": 280.0},
        "calculations": {
            "module22_optimal_strike": {
                "status": "success",
                "session_type": "primary",
                "execution_mode": "full_ranking",
                "long_call": {
                    "analyzed_strikes": [
                        {"strike": 270.0, "composite_score": 61.5},
                        {"strike": 290.0, "composite_score": 84.2},
                    ],
                    "top_recommendations": [
                        {"strike": 290.0, "composite_score": 84.2, "win_probability": 0.48}
                    ],
                },
                "long_put": {"analyzed_strikes": [], "total_analyzed": 0},
                "short_call": {"analyzed_strikes": [], "total_analyzed": 0},
                "short_put": {
                    "analyzed_strikes": [
                        {"strike": 265.0, "composite_score": 78.9},
                    ]
                },
            }
        },
        "report": {"report_summary": {"trade_recommendation": "NO_TRADE"}},
    }
    summary = extract_web_summary(result, ticker="GOOG", expiration="2027-01-29", use_ibkr=True)
    by_key = {row["key"]: row for row in summary["four_directions"]}
    assert by_key["long_call"]["status"] == "analyzed"
    assert by_key["long_call"]["best_strike"] == 290.0
    assert by_key["long_call"]["score"] == 84.2
    assert by_key["short_put"]["best_strike"] == 265.0
    assert by_key["short_put"]["score"] == 78.9

