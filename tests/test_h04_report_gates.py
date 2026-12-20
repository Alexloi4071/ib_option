"""H-04 acceptance tests: every-path NO_TRADE gates and audit UNAVAILABLE."""

from output_layer.report_audits import (
    _cross_model_probability_audit,
    _expiration_window_audit,
    _historical_lineage_audit,
    _reconciliation_audit,
)
from output_layer.report_generator import ReportGenerator
from output_layer.web_telegram_formatter import WebFormatter


def test_h04_all_four_audit_sites_return_unavailable_on_empty_evidence():
    prob, _ = _cross_model_probability_audit({})
    assert prob["status"] == "UNAVAILABLE"

    expiry, _ = _expiration_window_audit({}, {})
    assert expiry["status"] == "UNAVAILABLE"

    recon, _ = _reconciliation_audit({})
    assert recon["status"] == "UNAVAILABLE"
    assert recon["module26"]["status"] == "UNAVAILABLE"
    assert recon["module27"]["status"] == "UNAVAILABLE"

    lineage = _historical_lineage_audit({})
    assert lineage["status"] == "UNAVAILABLE"


def test_h04_no_trade_gates_across_comparators_snapshot_and_recommendations(tmp_path):
    rg = ReportGenerator(output_dir=str(tmp_path))
    blocked_summary = {"trade_recommendation": "NO_TRADE", "execution_ready": False}
    rg._active_text_summary = blocked_summary

    comp_text = rg._format_bullish_structure_comparator(
        {"status": "available", "preferred_structure": "Long Call"},
        summary=blocked_summary,
    )
    assert "diagnostic only -" in comp_text and "暫不交易" in comp_text

    snap_text = rg._format_option_snapshot_tracking(
        {"status": "saved", "ticker": "AAPL"},
        summary=blocked_summary,
    )
    assert "NO_TRADE" in snap_text

    rec_text = rg._format_strategy_recommendations(
        [{"strategy_name": "Long Call", "suggested_strike": 200}],
        summary=blocked_summary,
    )
    assert "診斷參考行使價（NO_TRADE／未通過執行閘門）：$200" in rec_text
    assert "\n  建議行使價：$200" not in rec_text


def test_h04_web_formatter_exposes_final_gate_from_report_context():
    html = WebFormatter.format_for_html({
        "module1": {
            "type": "support_resistance",
            "stock_price": 100.0,
            "implied_volatility": 25.0,
            "confidence_levels": [],
            "report_context": {
                "trade_recommendation": "NO_TRADE",
                "execution_ready": False,
                "final_strategy": "Observe / Wait",
            },
        }
    })
    assert html["_final_gate"]["status"] == "NO_TRADE"
    assert html["_final_gate"]["execution_ready"] is False
    assert html["_final_gate"]["diagnostic_only"] is True
