import json

import scripts.revalidate_saved_report as revalidator


def test_snapshot_only_revalidation_does_not_claim_a_live_refresh(tmp_path, monkeypatch):
    source = tmp_path / "saved_report.json"
    source.write_text(
        json.dumps(
            {
                "metadata": {"ticker": "AAPL", "generated_at": "2026-10-30T03:52:43"},
                "raw_data": {
                    "ticker": "AAPL",
                    "timestamp": "2026-10-30T03:49:32",
                    "current_price_observed_at": "2026-10-29T19:49:16+00:00",
                },
                "calculations": {},
            }
        ),
        encoding="utf-8",
    )
    captured = {}

    class FakeReportGenerator:
        def __init__(self, output_dir):
            captured["output_dir"] = output_dir

        def generate(self, **kwargs):
            captured.update(kwargs)
            return {"status": "ok"}

    monkeypatch.setattr(revalidator, "ReportGenerator", FakeReportGenerator)

    result = revalidator.revalidate_saved_report(
        source,
        output_dir=tmp_path / "output",
        timestamp="snapshot_check",
        snapshot_only=True,
    )

    context = captured["raw_data"]["revalidation_context"]
    assert result == {"status": "ok"}
    assert context["status"] == "historical_snapshot"
    assert context["live_refresh_attempted"] is False
    assert "live_refresh_status" not in context
    assert context["current_intraday"] is False
    assert "\u6b64" in context["note"] and "\ufffd" not in context["note"]


def test_default_revalidation_does_not_claim_an_unattempted_live_refresh(tmp_path, monkeypatch):
    source = tmp_path / "saved_report.json"
    source.write_text(json.dumps({
        "metadata": {"ticker": "AAPL"},
        "raw_data": {"ticker": "AAPL", "timestamp": "2026-10-30T03:49:32"},
        "calculations": {},
    }), encoding="utf-8")
    captured = {}

    class FakeReportGenerator:
        def __init__(self, output_dir):
            pass

        def generate(self, **kwargs):
            captured.update(kwargs)
            return {"status": "ok"}

    monkeypatch.setattr(revalidator, "ReportGenerator", FakeReportGenerator)

    revalidator.revalidate_saved_report(source, timestamp="default_check")

    context = captured["raw_data"]["revalidation_context"]
    assert context["live_refresh_attempted"] is False
    assert "live_refresh_status" not in context
    assert "live refresh failed" not in json.dumps(context).lower()
