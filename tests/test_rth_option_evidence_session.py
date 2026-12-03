import json
import sys
from pathlib import Path

import pandas as pd
import pytest

from scripts.probe_rth_option_quality import _compact_expiry, _sample_ranked_rows, _surface_summary, collect_connected_quality
from calculation_layer.paper_rth_scheduler import load_collection_batch, save_collection_batch
from scripts.run_rth_option_evidence_session import (
    _classify_ranking_event,
    _embedded_probe_event,
    _refresh_collection_rollups,
    _run_child,
    render_session_markdown,
    run,
)


def test_quality_probe_normalizes_expiry_and_samples_contracts():
    assert _compact_expiry("2026-11-20") == "20261120"
    rows = [
        {"ticker": "AAPL", "expiration": "2026-11-20", "strategy": "long_call", "conId": 1},
        {"ticker": "AAPL", "expiration": "2026-11-20", "strategy": "long_put", "conId": 2},
        {"ticker": "MSFT", "expiration": "2026-12-18", "strategy": "long_call", "conId": 3},
    ]
    assert [row["conId"] for row in _sample_ranked_rows(rows, 2)] == [1, 2]


def test_quality_probe_reuses_live_dataframe_and_respects_explicit_iv_units(monkeypatch):
    import scripts.probe_rth_option_quality as probe

    class Surface:
        def fit_surface(self, frame, _price):
            assert frame["implied_volatility"].tolist() == pytest.approx([0.005] * 5)
            return True

        def describe(self, **_kwargs):
            return {}

    monkeypatch.setattr(probe, "VolatilitySurface", Surface)
    calls = pd.DataFrame([{"strike": strike, "implied_volatility_percent": 0.5,
                           "implied_volatility": 0.5, "days_to_expiration": 30}
                          for strike in (90, 95, 100, 105, 110)])

    summary = _surface_summary({"calls": calls, "puts": pd.DataFrame()}, "AAPL:2026-12-18", 100)

    assert summary["status"] == "available"
    assert summary["data_points"] == 5


def test_integrated_quality_probe_reuses_ranking_quotes_without_second_subscription():
    class Client:
        def get_market_data_type(self):
            return {"data_type": "Live", "code": 1}

        def is_rth(self):
            return True

        def get_intraday_bars(self, *_args, **_kwargs):
            return None

        def get_option_quote_conditions(self, *_args, **_kwargs):
            raise AssertionError("integrated probe must reuse ranking snapshot")

    ranking = {
        "ranked": [{
            "ticker": "AAPL", "expiration": "2026-12-18", "strike": 300,
            "strategy": "short_put", "right": "P", "conId": 123,
            "bid": 2.1, "ask": 2.2, "volume": 50, "mark": None, "last": None,
            "bid_exchange": "CBOE", "ask_exchange": "CBOE",
            "quote_condition_available": False,
            "quote_condition_source": "not_available_from_reqMktData",
            "contract_identity": {"conId": 123, "right": "P", "multiplier": 100},
        }],
        "snapshots": {},
        "ibkr_context": {"underlying_prices": {}},
    }

    result = collect_connected_quality(Client(), ranking, tickers=["AAPL"], top_contracts=1)
    probe = result["quote_condition_probes"][0]
    assert result["status"] == "completed"
    assert probe["request_mode"] == "reused_ranking_snapshot"
    assert probe["snapshot_quote"] == {
        "bid": 2.1, "ask": 2.2, "last": None, "mark": None, "volume": 50,
    }
    assert probe["fallback_reason"] == "reuse_existing_chain_snapshot_without_duplicate_subscription"


def test_integrated_quality_probe_reuses_attempted_intraday_context_without_retrying_bars():
    class Client:
        def get_market_data_type(self):
            return {"data_type": "Live", "code": 1}

        def is_rth(self):
            return True

        def get_intraday_bars(self, *_args, **_kwargs):
            raise AssertionError("the integrated probe must not retry a saved bar request")

    ranking = {"ranked": [], "snapshots": {}, "ibkr_context": {},
        "trading_context_by_ticker": {"NVDA": {
            "historical_provider_requests_skipped": False,
            "intraday": {"status": "unavailable", "reason": "no_completed_current_session_bars",
                         "fetch_attempted": True, "selected_bar_size": "15 mins"},
            "intraday_input": {"metadata": {"row_count": 0}, "rows": []},
        }}}
    result = collect_connected_quality(Client(), ranking, tickers=["NVDA"])
    assert result["intraday"]["NVDA"]["request_mode"] == "reused_trading_context"
    assert result["intraday"]["NVDA"]["status"] == "unavailable"


def test_evidence_session_dry_run_is_read_only(tmp_path):
    import argparse

    args = argparse.Namespace(
        tickers=["AAPL", "MSFT"], expiration=["2026-11-20", "2026-12-18"],
        limit=4, output_dir=str(tmp_path / "session"), ranking_output_dir=str(tmp_path / "rank"),
        collection_output_dir=str(tmp_path / "collection"), child_timeout=2.0,
        dry_run=True, live=False,
    )
    result = run(args)
    assert result["status"] == "completed"
    assert result["order_submission"] == "disabled"
    assert result["what_if_requested"] is False
    assert result["automatic_label_apply"] is False
    assert all(event["read_only"] for event in result["events"])
    assert not list(tmp_path.rglob("*.json"))


def test_evidence_session_dry_run_allows_default_expiry_window(tmp_path):
    import argparse

    args = argparse.Namespace(
        tickers=["AAPL"], expiration=None, limit=4,
        output_dir=str(tmp_path / "session"), ranking_output_dir=str(tmp_path / "rank"),
        collection_output_dir=str(tmp_path / "collection"), child_timeout=2.0,
        dry_run=True, live=False,
    )
    result = run(args)
    command = result["events"][0]["command"]
    assert "--expiration" not in command
    assert result["expirations"] == []


def test_session_markdown_is_traditional_chinese():
    markdown = render_session_markdown({
        "session_id": "20261107_001639", "status": "completed", "mode": "paper",
        "tickers": ["AAPL"], "expirations": [],
        "events": [
            {"label": "cross_ticker_ranking", "status": "completed", "returncode": 0},
            {"label": "rth_option_quality", "status": "embedded_in_cross_ticker_ranking_single_client"},
        ],
        "artifacts": {"ranking": "output/ranking.json",
                      "quality": "embedded_in_ranking_single_client_session"},
    })
    assert "正常交易時段（RTH）期權驗收紀錄" in markdown
    assert "下單提交：已停用" in markdown
    assert "執行階段" in markdown
    assert "Cross-Ticker Ranking" not in markdown
    assert "Status:" not in markdown
    assert "已由同一排名連線取得" in markdown
    assert "embedded_in_ranking_single_client_session" not in markdown


def test_account_data_capture_does_not_hide_a_blocked_portfolio_risk_gate():
    event = _embedded_probe_event("account_margin_greeks_fx", {
        "status": "available",
        "portfolio_risk": {
            "risk_status": "blocked", "risk_breaches": ["concentration_limit"],
        },
    }, dry_run=False)

    assert event["embedded_status"] == "available"
    assert event["risk_gate_status"] == "blocked"
    assert event["status"] == "embedded_with_risk_or_data_block"
    assert event["blocked"] is True
    markdown = render_session_markdown({
        "session_id": "20261118_224705", "status": "partial_or_blocked", "mode": "paper",
        "tickers": ["NVDA"], "expirations": ["2026-12-31"], "events": [event], "artifacts": {},
    })
    assert "帳戶風險閘門=受阻" in markdown
    assert "持倉集中度超限" in markdown


def test_completed_ranking_with_return_code_two_is_classified_as_evidence_block(tmp_path):
    ranking_path = tmp_path / "ranking.json"
    ranking_path.write_text(json.dumps({
        "status": "completed",
        "execution_blocked": True,
        "embedded_evidence_status": "blocked",
        "embedded_evidence_failures": ["account_evidence"],
        "candidate_count": 408,
        "ranked": [{"ticker": "AAPL"}],
    }), encoding="utf-8")

    event = _classify_ranking_event({
        "status": "failed", "returncode": 2,
    }, ranking_path)

    assert event["status"] == "completed_with_evidence_block"
    assert event["ranking_completed"] is True
    assert event["failure_class"] == "embedded_evidence_or_account_risk_block"
    assert event["candidate_count"] == 408


def test_child_timeout_preserves_serializable_log_tail():
    command = [sys.executable, "-X", "utf8", "-u", "-c",
               "import sys, time; print(chr(0x9032)); sys.stderr.buffer.write(b'incomplete: \\xe5\\n'); time.sleep(10)"]
    event = _run_child("cross_ticker_ranking", command, timeout=1, dry_run=False)

    assert event["status"] == "timeout"
    assert event["returncode"] == 124
    assert event["stdout_tail"] == ["進"]
    assert event["stderr_tail"] == ["incomplete: \ufffd"]
    if sys.platform == "win32":
        assert event["process_tree_stop_returncode"] == 0
    json.dumps(event, ensure_ascii=False, allow_nan=False)


def test_session_runs_follow_up_stages_when_ranking_artifact_completed_with_block(tmp_path, monkeypatch):
    import scripts.run_rth_option_evidence_session as session_runner

    def fake_child(label, command, *, timeout, dry_run):
        if label == "cross_ticker_ranking":
            output_path = Path(command[command.index("--output") + 1])
            collection_path = Path(command[command.index("--collection-batch-output") + 1])
            output_path.parent.mkdir(parents=True, exist_ok=True)
            collection_path.parent.mkdir(parents=True, exist_ok=True)
            user_report = tmp_path / "output" / "AAPL" / "report_AAPL_test.txt"
            user_report.parent.mkdir(parents=True, exist_ok=True)
            user_report.write_text("分析結果受阻", encoding="utf-8")
            output_path.write_text(json.dumps({
                "status": "completed", "execution_blocked": True,
                "embedded_evidence_status": "blocked",
                "embedded_evidence_failures": ["account_evidence"],
                "candidate_count": 4, "ranked": [{"ticker": "AAPL"}],
                "rth_option_quality": {"status": "completed"},
                "account_evidence": {"status": "blocked", "warnings": ["fx_rate_missing:JPY"]},
                "user_report": str(user_report),
            }), encoding="utf-8")
            save_collection_batch({
                "schema_version": "paper_ranking_collection_v1", "status": "collected",
                "captured": [], "read_only": True,
            }, collection_path)
        return {
            "label": label, "status": "failed" if label == "cross_ticker_ranking" else "completed",
            "returncode": 2 if label == "cross_ticker_ranking" else 0,
            "read_only": True, "order_submitted": False,
        }

    monkeypatch.setattr(session_runner, "_run_child", fake_child)
    args = type("Args", (), {
        "tickers": ["AAPL"], "expiration": ["2026-12-18"], "limit": 4,
        "output_dir": str(tmp_path / "session"),
        "ranking_output_dir": str(tmp_path / "rank"),
        "collection_output_dir": str(tmp_path / "collection"),
        "child_timeout": 2.0, "dry_run": False, "live": False, "ibkr_mode": "paper",
    })()

    result = run(args)
    events = {event["label"]: event for event in result["events"]}

    assert result["status"] == "partial_or_blocked"
    assert result["ibkr_session_stated_by_user"] == "paper"
    assert events["cross_ticker_ranking"]["status"] == "completed_with_evidence_block"
    assert events["cross_ticker_ranking"]["ranking_completed"] is True
    assert events["rth_option_quality"]["status"] == "embedded_in_cross_ticker_ranking_single_client"
    assert events["account_margin_greeks_fx"]["status"] == "embedded_with_risk_or_data_block"
    assert events["quote_replay_preview"]["status"] == "completed"
    assert result["artifacts"]["user_report"] == str(tmp_path / "output" / "AAPL" / "report_AAPL_test.txt")
    assert "使用者分析報告" in render_session_markdown(result)


def test_session_passes_explicit_user_report_root_to_single_client_scan(tmp_path):
    import argparse

    report_root = tmp_path / "output"
    result = run(argparse.Namespace(
        tickers=["NVDA"], expiration=["2026-12-31"], limit=12,
        output_dir=str(tmp_path / "sessions"), ranking_output_dir=str(tmp_path / "rank"),
        collection_output_dir=str(tmp_path / "collection"), child_timeout=2.0,
        user_report_dir=str(report_root), dry_run=True, live=False,
    ))
    command = result["events"][0]["command"]
    assert command[command.index("--user-report-dir") + 1] == str(report_root)
    assert not report_root.exists()


def test_rollup_refresh_merges_sources_without_applying_labels(tmp_path):
    collection_dir = tmp_path / "collection"
    collection_dir.mkdir()
    batches = [
        {"schema_version": "paper_ranking_collection_v1", "status": "collected",
         "captured": [{"analysis_id": "a", "label_status": "unlabeled"}], "read_only": True},
        {"schema_version": "paper_ranking_collection_v1", "status": "collected",
         "captured": [{"analysis_id": "b", "label_status": "unlabeled"}], "read_only": True},
    ]
    for index, batch in enumerate(batches):
        save_collection_batch(batch, collection_dir / f"collection_source_{index}.json")

    event = _refresh_collection_rollups(
        collection_dir,
        collection_dir / "collection_20261028_all_replay_merged.json",
        collection_dir / "empirical_20261028_all_replay.json",
        dry_run=False,
    )

    merged = load_collection_batch(collection_dir / "collection_20261028_all_replay_merged.json")
    report = json.loads((collection_dir / "empirical_20261028_all_replay.json").read_text(encoding="utf-8"))
    assert event["status"] == "completed"
    assert event["observation_count"] == 2
    assert event["duplicate_analysis_id_count"] == 0
    assert event["labeled_count"] == 0
    assert merged["read_only"] is True
    assert len(merged["captured"]) == 2
    assert report["calibration_status"] == "not_calibrated"
