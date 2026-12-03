import json
import logging
import traceback
from pathlib import Path
from urllib.parse import quote

import pandas as pd

from data_layer.data_fetcher import DataFetcher, SensitiveDataFilter
from output_layer.json_exporter import JSONExporter
from output_layer.report_generator import ReportGenerator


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


def test_api_status_report_records_stated_ibkr_session_in_saved_report(tmp_path):
    fetcher = DataFetcher.__new__(DataFetcher)
    fetcher.fallback_used = {}
    fetcher.api_failures = {}
    fetcher.use_ibkr = True
    fetcher.ibkr_client = type("IBKRStub", (), {
        "is_connected": lambda self: True, "mode": "paper",
    })()
    fetcher.ibkr_session_stated_by_user = "paper"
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
    assert api_status["ibkr_session_stated_by_user"] == "paper"
    assert api_status["ibkr_session_source"] == "user_stated"
    assert api_status["session_mismatch"] is False

    artifacts = ReportGenerator(output_dir=tmp_path).generate(
        "AAPL", "2026-12-03", {}, {}, data_fetcher=fetcher,
        timestamp="20261203_120000",
    )
    payload = json.loads(Path(artifacts["json_file"]).read_text(encoding="utf-8"))
    assert payload["metadata"]["ibkr_session"]["ibkr_session_stated_by_user"] == "paper"
    text = Path(artifacts["text_file"]).read_text(encoding="utf-8-sig")
    assert "用戶聲明 IBKR 工作階段：paper" in text


def test_report_and_logs_fully_redact_finnhub_credentials(tmp_path, monkeypatch, caplog):
    key = "fixture918+offlineQ652"
    monkeypatch.setenv("FINNHUB_API_KEY", key)
    encoded_key = quote(key, safe="")
    request_url = f"https://finnhub.io/api/v1/quote?symbol=AAPL&token={encoded_key}&limit=1"
    fetcher = DataFetcher.__new__(DataFetcher)
    fetcher.api_failures = {}
    fetcher.fallback_used = {}
    fetcher._attempt_paths = {}
    fetcher.use_ibkr = False
    fetcher.ibkr_client = None
    fetcher.finnhub_client = None
    fetcher.bs_calculator = fetcher.greeks_calculator = fetcher.iv_calculator = None

    logger = logging.getLogger("data_layer.data_fetcher")
    transport_logger = logging.getLogger("urllib3.connectionpool")
    caplog.set_level(logging.DEBUG, logger=logger.name)
    caplog.set_level(logging.DEBUG, logger=transport_logger.name)
    monkeypatch.setattr(caplog.handler, "filters", [*caplog.handler.filters, SensitiveDataFilter()])
    try:
        raise TimeoutError(f"Timed out for {request_url} with credential {key}")
    except TimeoutError as error:
        fetcher._record_api_failure(
            "Finnhub", str(error), operation="get_stock_quote_primary",
            request_url=request_url, request_params={"symbol": "AAPL", "token": key},
            stack_trace=traceback.format_exc(),
        )
        fetcher._record_fallback_failure("stock_quote", "Finnhub", str(error))
        logger.debug("Finnhub request failed: %s", error, exc_info=True)
        transport_logger.debug('"GET %s HTTP/1.1" 503', request_url)

    artifacts = ReportGenerator(output_dir=tmp_path).generate(
        "AAPL", "2026-12-02", {}, {}, data_fetcher=fetcher, timestamp="20261202_120000",
    )
    json_text, csv_text, txt_text = (
        Path(artifacts[name]).read_text(encoding="utf-8")
        for name in ("json_file", "csv_file", "text_file")
    )
    error_record = json.loads(json_text)["api_status"]["api_failures"]["Finnhub"][0]
    safe_url = "https://finnhub.io/api/v1/quote?symbol=AAPL&token=***&limit=1"
    assert error_record["error_type"] == "ConnectionTimeout"
    assert error_record["error"] == error_record["error_message"]
    assert safe_url in error_record["error_message"]
    assert error_record["request_url"] == safe_url
    assert error_record["request_params"] == {"symbol": "AAPL", "token": "***"}
    assert safe_url in error_record["stack_trace"]
    assert f'"GET {safe_url} HTTP/1.1" 503' in caplog.text

    attempt = fetcher._attempt_paths["stock_quote"]["current_attempt"][0]
    for text in (json_text, csv_text, txt_text, attempt["error_reason"], caplog.text):
        assert key not in text
        assert encoded_key not in text
        assert f"{key[:4]}...{key[-4:]}" not in text
