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
