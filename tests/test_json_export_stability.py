import json
from pathlib import Path

import pandas as pd

from data_layer.data_fetcher import DataFetcher
from output_layer.json_exporter import JSONExporter


def test_json_exporter_sanitizes_non_json_types_and_nan(tmp_path):
    exporter = JSONExporter(output_dir=str(tmp_path))

    success = exporter.export_results(
        [
            {
                "nan_value": float("nan"),
                "path_value": Path("foo/bar"),
                "set_value": {2, 1},
                "timestamp": pd.Timestamp("2026-04-20T21:54:15"),
                "text": "broken\ud800",
            }
        ],
        filename="sample.json",
    )

    assert success is True

    payload = json.loads((tmp_path / "sample.json").read_text(encoding="utf-8"))
    row = payload["data"][0]

    assert row["nan_value"] is None
    assert row["path_value"] == str(Path("foo/bar"))
    assert sorted(row["set_value"]) == [1, 2]
    assert row["timestamp"] == "2026-04-20T21:54:15"
    assert row["text"].startswith("broken")


def test_api_status_report_normalizes_provider_names_case_insensitively():
    fetcher = DataFetcher.__new__(DataFetcher)
    fetcher.fallback_used = {}
    fetcher.api_failures = {}
    fetcher.use_ibkr = True
    fetcher.ibkr_client = type("IBKRStub", (), {"is_connected": lambda self: True})()
    fetcher.finnhub_client = object()
    fetcher.bs_calculator = None
    fetcher.greeks_calculator = None
    fetcher.iv_calculator = None
    fetcher._attempt_paths = {
        "option_chain": {
            "history": [
                [
                    {"source": "IBKR", "success": True, "timestamp": "2026-04-20T21:54:15"},
                    {"source": "ibkr", "success": False, "timestamp": "2026-04-20T21:54:16"},
                ]
            ]
        }
    }

    api_status = fetcher.get_api_status_report()
    success_rates = api_status["success_rates"]

    assert "IBKR" in success_rates
    assert "ibkr" not in success_rates
    assert success_rates["IBKR"]["total_attempts"] == 2
