from output_layer.report_generator import ReportGenerator
from types import SimpleNamespace


def test_report_json_contains_review_reference(tmp_path):
    generator = ReportGenerator(output_dir=tmp_path)
    reference = {"status": "approved", "path": "AAPL/reviews/review.json"}
    report = generator._generate_json_report("AAPL", "2026-09-16", {}, {}, review_reference=reference)
    assert report["metadata"]["review_reference"] == reference


def test_report_json_defaults_to_pending_review(tmp_path):
    generator = ReportGenerator(output_dir=tmp_path)
    report = generator._generate_json_report("AAPL", "2026-09-16", {}, {})
    assert report["metadata"]["review_reference"]["status"] == "pending_review"


def test_report_json_preserves_ibkr_session_provenance(tmp_path, synthetic_account_id):
    generator = ReportGenerator(output_dir=tmp_path)
    client = SimpleNamespace(
        mode="live",
        host="127.0.0.1",
        port=4001,
        client_id=1711,
        get_market_data_type=lambda: {
            "data_type": "Live",
            "code": 1,
            "is_rth": True,
            "timestamp": "2026-10-21T15:54:09+00:00",
        },
    )
    fetcher = SimpleNamespace(ibkr_client=client)
    report = generator._generate_json_report(
        "AAPL",
        "2026-10-21",
        {"option_chain": {"market_data_type": 1}},
        {
            "portfolio_risk": {
                "ibkr_margin_snapshot": {
                    "base_currency": "HKD",
                    "values": {"NetLiquidation": {"account": synthetic_account_id}},
                }
            }
        },
        data_fetcher=fetcher,
    )
    provenance = report["metadata"]["market_data_provenance"]
    assert provenance["mode"] == "live"
    assert provenance["account"] == "***REDACTED***"
    assert synthetic_account_id != provenance["account"]
    assert provenance["market_data_type"] == 1
    assert provenance["market_data_type_name"] == "Live"
    assert provenance["is_rth"] is True
    assert provenance["account_base_currency"] == "HKD"
    assert report["market_data_provenance"] == provenance
