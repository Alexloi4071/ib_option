import argparse
import json
import sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from scripts.run_cross_ticker_rank_scan import load_screening, main, render_markdown, run
from utils.options_calendar import select_listed_expirations


def test_runner_dry_run_is_read_only_and_does_not_connect(tmp_path):
    args = argparse.Namespace(
        tickers=["aapl", "MSFT"],
        expiration=["2026/01/01", "20260101"],
        screening_json=None,
        limit=5,
        output=str(tmp_path / "ranking.json"),
        dry_run=True,
        live=False,
    )
    result = run(args)

    assert result["tickers"] == ["AAPL", "MSFT"]
    assert result["read_only"] is True
    assert result["execution_blocked"] is True
    assert result["order_submission"] == "disabled"
    assert result["governance_warnings"] == [
        "dry_run_no_ibkr_connection", "no_ibkr_mode_stated",
    ]
    assert datetime.fromisoformat(result['generated_at']).utcoffset().total_seconds() == 0


def test_atomic_checkpoint_preserves_prior_file_on_replace_error(tmp_path, monkeypatch):
    from pathlib import Path
    import pytest
    from output_layer import output_manager
    from scripts.run_cross_ticker_rank_scan import _write_snapshot_checkpoint

    output = tmp_path / 'ranking.partial.json'
    output.write_text('{"prior": true}', encoding='utf-8')

    real_replace = output_manager.os.replace

    def fail_replace(source, destination):
        if Path(destination) == output:
            raise PermissionError('file locked')
        return real_replace(source, destination)

    monkeypatch.setattr(output_manager.os, 'replace', fail_replace)
    with pytest.raises(PermissionError, match='file locked'):
        _write_snapshot_checkpoint(output, {'snapshots': {}}, {})
    assert json.loads(output.read_text(encoding='utf-8')) == {'prior': True}


def test_runner_without_expiry_selects_all_ibkr_listed_expiries_in_default_window(monkeypatch):
    import scripts.run_cross_ticker_rank_scan as runner

    now = datetime.now(ZoneInfo("America/New_York"))
    today = now.date()

    def next_listed_session(start):
        candidate = start
        while candidate.weekday() >= 5 or not select_listed_expirations(
            [candidate.isoformat()], now=now, min_days=0, max_days=120,
        ):
            candidate += timedelta(days=1)
        return candidate

    eligible_45_date = next_listed_session(today + timedelta(days=45))
    eligible_75_date = next_listed_session(today + timedelta(days=75))
    eligible_45 = eligible_45_date.isoformat()
    eligible_75 = eligible_75_date.isoformat()
    too_soon = (today + timedelta(days=29)).isoformat()
    too_late = (today + timedelta(days=91)).isoformat()
    captured = {}

    class Client:
        host = "127.0.0.1"
        port = 4002
        client_id = 1490

        def __init__(self, **_kwargs):
            pass

        def connect(self, timeout=10):
            return True

        def get_option_expirations(self, ticker):
            assert ticker == "AAPL"
            return [too_soon, eligible_75, eligible_45, too_late]

        def get_stock_price_snapshot(self, ticker):
            return {
                "ticker": ticker,
                "price": 200.0,
                "source": "ibkr_stock_last",
                "freshness": "observed_recent",
                "quote_usable_for_execution": True,
                "status": "available",
                "read_only": True,
            }

        def get_market_data_type(self):
            return {"data_type": "Live", "code": 1, "is_rth": True}

        def disconnect(self):
            pass

    class Fetcher:
        def __init__(self, **_kwargs):
            pass

    class Service:
        def run_cross_ticker_rank_scan(self, *_args, **kwargs):
            captured.update(kwargs)
            return {"ranked": [], "execution_blocked": True}

    monkeypatch.setattr(runner, "IBKRClient", Client)
    monkeypatch.setattr(runner, "DataFetcher", Fetcher)
    monkeypatch.setattr(runner, "ScannerService", Service)
    args = argparse.Namespace(
        tickers=["AAPL"], screening_json=None, limit=5, output="ignored.json",
        dry_run=False, live=False, ibkr_mode="paper",
    )

    result = runner.run(args)

    assert captured["expirations"] == [eligible_45, eligible_75]
    assert result["status"] == "completed"
    assert result["expirations"] == [eligible_45, eligible_75]
    assert result["selected_expirations"] == [eligible_45, eligible_75]
    assert result["expiry_selection"]["mode"] == "ibkr_listed_default"
    assert result["expiry_selection"]["minimum_calendar_days"] == 30
    assert result["expiry_selection"]["maximum_calendar_days"] == 90


def test_runner_embeds_quality_and_account_probes_on_the_same_ibkr_client(monkeypatch):
    import scripts.run_cross_ticker_rank_scan as runner
    import scripts.probe_rth_option_quality as quality_probe
    import scripts.probe_ibkr_fx_conversion as account_probe

    clients = []
    calls = []

    class Client:
        host = "127.0.0.1"
        port = 4002
        client_id = 1491

        def __init__(self, **_kwargs):
            clients.append(self)

        def connect(self, timeout=10):
            return True

        def get_stock_price_snapshot(self, ticker):
            return {
                "ticker": ticker, "price": 200.0, "source": "ibkr_stock_last",
                "freshness": "observed_recent", "quote_usable_for_execution": True,
                "status": "available", "read_only": True,
            }

        def get_market_data_type(self):
            return {"data_type": "Live", "code": 1, "is_rth": True}

        def disconnect(self):
            calls.append(("disconnect", self))

    class Fetcher:
        def __init__(self, **_kwargs):
            pass

    class Service:
        def run_cross_ticker_rank_scan(self, *_args, **_kwargs):
            return {"ranked": [], "snapshots": {}, "execution_blocked": True}

    def quality(client, _ranking, **_kwargs):
        calls.append(("quality", client))
        return {"status": "completed", "read_only": True}

    def account(client, **_kwargs):
        calls.append(("account", client))
        return {"status": "available", "read_only": True}

    monkeypatch.setattr(runner, "IBKRClient", Client)
    monkeypatch.setattr(runner, "DataFetcher", Fetcher)
    monkeypatch.setattr(runner, "ScannerService", Service)
    monkeypatch.setattr(quality_probe, "collect_connected_quality", quality)
    monkeypatch.setattr(account_probe, "collect_connected_account_evidence", account)
    args = argparse.Namespace(
        tickers=["AAPL"], expiration=["2026-12-18"], screening_json=None,
        limit=5, output="ignored.json", dry_run=False, live=False, ibkr_mode="paper",
        with_rth_quality=True, with_account_evidence=True,
    )

    result = runner.run(args)

    assert len(clients) == 1
    assert result["rth_option_quality"]["status"] == "completed"
    assert result["account_evidence"]["status"] == "available"
    assert calls == [("quality", clients[0]), ("account", clients[0]), ("disconnect", clients[0])]


def test_runner_loads_rows_and_markdown_retains_governance(tmp_path):
    path = tmp_path / "screening.json"
    path.write_text(json.dumps({"rows": [{"symbol": "aapl", "rsi": 55}]}), encoding="utf-8")
    rows = load_screening(str(path))
    assert rows[0]["rsi"] == 55

    markdown = render_markdown({
        "generated_at": "2026-09-23T10:00:00",
        "screening": {"tickers": ["AAPL"]},
        "requested_count": 1,
        "snapshot_count": 1,
        "candidate_count": 2,
        "ranked": [{"ticker": "AAPL", "expiration": "2026-01-01",
                    "strategy": "long_call", "ranking_score": 10,
                    "snapshot_source": "ibkr_snapshot",
                    "ranking_eligibility": "review_candidate"}],
        "execution_blocked": True,
    })
    assert "IBKR 快照" in markdown
    assert "下單提交：已停用" in markdown
    assert "排名列" in markdown
    assert "Execution blocked" not in markdown


def test_ranking_markdown_localizes_schema_values_and_summary_labels():
    markdown = render_markdown({
        "status": "completed", "generated_at": "2026-11-07T00:00:00",
        "screening": {"tickers": ["AAPL"]}, "requested_count": 1,
        "snapshot_count": 1, "candidate_count": 1,
        "ranking_method": "strategy_scoped_diagnostic_ev_feature_rank",
        "ranking_scope": "within_strategy_only",
        "expiry_selection": {"mode": "ibkr_listed_default", "selected": ["2026-12-18"],
                             "provider": "ibkr_secdef_opt_params",
                             "minimum_calendar_days": 30, "maximum_calendar_days": 90},
        "selected_expirations": ["2026-12-18"],
        "strike_scan": {"requested_scope": "all_listed", "full_scope_snapshot_count": 1,
                        "snapshot_count": 1},
        "scan_algorithm": {"full_universe_ranked": True},
        "ibkr_context": {"market_data": {"code": 1, "is_rth": True},
                          "underlying_prices": {"AAPL": 200.0}},
        "candidate_execution_quality": {"status": "all_blocked", "blocker_counts": {},
                                        "review_candidate_count": 0, "diagnostic_only_count": 1},
        "ranked": [{"ticker": "AAPL", "expiration": "2026-12-18", "strategy": "long_call",
                    "strategy_rank": 1, "strategy_candidate_count": 1, "ranking_score": 12.5,
                    "snapshot_source": "ibkr_snapshot", "ranking_eligibility": "diagnostic_only",
                    "execution_block_reasons": ["open_interest_not_fresh"]}],
        "strategy_rankings": {"long_call": {"row_count": 1, "review_candidate_count": 0,
                           "diagnostic_only_count": 1, "top_score": 12.5, "top_ticker": "AAPL",
                           "top_expiration": "2026-12-18", "top_3": [{
                               "ticker": "AAPL", "expiration": "2026-12-18", "strike": 200,
                               "delta": 0.5, "ranking_score": 12.5,
                               "diagnostic_expected_value_per_contract": 5,
                               "comparison_cost_per_contract": 100,
                               "comparison_cost_label": "premium_debit",
                               "entry_credit_per_contract": None,
                               "ranking_eligibility": "diagnostic_only"}],
                           "lowest_cost_candidate": {"ticker": "AAPL", "expiration": "2026-12-18",
                               "strike": 200, "comparison_cost_per_contract": 100,
                               "comparison_cost_label": "premium_debit",
                               "entry_credit_per_contract": None,
                               "ranking_eligibility": "diagnostic_only"}}},
        "candidate_coverage": {"ticker_count": 1, "by_ticker": [{"ticker": "AAPL",
                              "candidate_count": 1, "expirations": ["2026-12-18"],
                              "strategies": {"long_call": 1}}]},
        "market_data_quality_by_ticker_expiry": {"AAPL:2026-12-18": {
            "market_data_type": 1, "model_greeks_rate_pct": 100, "model_iv_rate_pct": 100,
            "two_sided_quote_count": 1, "liquidity_tick_count": 1}},
        "forecast_context": {"contexts": {"AAPL:2026-12-18": {
            "status": "available", "forecast_volatility_percent": 25,
            "provenance": {"source": "daily_ohlcv_plus_option_chain_iv"}}}},
    })

    assert "預期值（EV）" in markdown
    assert "完整候選宇宙排名：是" in markdown
    assert "買權長倉" in markdown
    assert "未能確認未平倉合約數據的新鮮度" in markdown
    assert "判讀限制：本次沒有候選通過報價品質閘門" in markdown
    assert "最低買入權利金成本（僅供診斷）" in markdown
    for untranslated in ("Cross-Ticker", "Execution blocked", "strategy_rank=", "long_call",
                         "daily_ohlcv_plus_option_chain_iv", "status=available", "True"):
        assert untranslated not in markdown


def test_ranking_markdown_separates_scan_snapshot_from_calculation_price_lineage():
    markdown = render_markdown({
        "status": "completed", "screening": {"tickers": ["AAPL"]},
        "ibkr_context": {
            "underlying_prices": {"AAPL": 354.93},
            "underlying_price_sources": {"AAPL": "ibkr_stock_last"},
            "underlying_price_observed_at": {"AAPL": "2026-11-17T14:59:47+00:00"},
            "underlying_price_context": {"AAPL": {
                "price": 354.93, "source": "ibkr_stock_last",
                "observed_at": "2026-11-17T14:59:47+00:00", "freshness": "observed_recent",
            }},
            "market_data": {"code": 1, "is_rth": True},
        },
        "underlying_price_lineage": {
            "AAPL:2026-12-18": {
                "candidate_row_count": 408,
                "calculation_prices": [{
                    "price": 354.69, "source": "ibkr_stock_bid_ask_mid",
                    "observed_at": "2026-11-17T15:03:01+00:00", "row_count": 408,
                }],
                "option_model_underlyings": [{
                    "price": 354.4829, "source": "ibkr_option_model_greeks",
                    "observed_at": "2026-11-17T15:03:01+00:00", "row_count": 160,
                }],
                "provenance_status_counts": {"same_window_small_difference": 408},
            },
        },
    })

    assert "正股掃描前快照" in markdown
    assert "候選計算的正股價格來源" in markdown
    assert "354.93" in markdown
    assert "354.69" in markdown
    assert "兩者不可直接視為同一時間點" in markdown
    assert "ibkr_stock_bid_ask_mid" not in markdown


def test_ranking_markdown_explains_provider_evidence_coverage():
    markdown = render_markdown({
        "status": "completed", "screening": {"tickers": ["AAPL"]},
        "ibkr_context": {"market_data": {"code": 1, "is_rth": True}},
        "market_data_quality_by_ticker_expiry": {
            "AAPL:2026-12-18": {
                "total_contracts": 204, "market_data_type": 1,
                "model_greeks_rate_pct": 83.82, "model_iv_rate_pct": 83.82,
                "two_sided_quote_count": 68, "liquidity_tick_count": 124,
                "open_interest_source_count": 124, "open_interest_as_of_count": 0,
                "quote_condition_available_count": 0, "exchange_provenance_count": 0,
                "local_iv_fallback_count": 3, "local_greeks_fallback_count": 3,
                "local_calculation_failed_count": 0,
            },
        },
    })

    assert "證據覆蓋：未平倉合約數值=124/204" in markdown
    assert "未平倉合約日期=0/204" in markdown
    assert "報價條件=0/204" in markdown
    assert "交易所來源=0/204" in markdown
    assert "本地降級計算：IV=3；Greeks=3；失敗=0" in markdown


def test_ranking_markdown_renders_joint_decision_without_mixing_strategy_scores():
    markdown = render_markdown({
        "status": "completed", "screening": {"tickers": ["NVDA"]},
        "candidate_count": 4, "ranked": [],
        "joint_decision_by_ticker_expiry": {
            "NVDA:2026-12-31": {
                "status": "available", "action": "NO_TRADE", "eligible_count": 0,
                "probability_calibrated": False,
                "ranking_basis": "shared_forecast_EV_divided_by_finite_max_loss_before_costs",
                "diagnostic_candidate": {
                    "strategy": "long_call", "strike": 200,
                    "joint_metrics": {
                        "expected_value_per_contract": 125.0,
                        "probability_of_profit_at_expiry": 0.42,
                    },
                },
                "strategy_summary": {
                    "long_call": {
                        "eligible_count": 0,
                        "diagnostic_candidate": {
                            "strategy": "long_call", "strike": 200,
                            "joint_metrics": {
                                "expected_value_per_contract": 125.0,
                                "probability_of_profit_at_expiry": 0.42,
                            },
                        },
                        "selection_blocker_counts": {"報價或指派執行條件未通過": 4},
                    },
                },
                "limitations": ["機率未經樣本外校準"],
            },
        },
    })

    assert "四策略共同決策" in markdown
    assert "共同動作=不交易" in markdown
    assert "可執行 winner：無（不能視為交易建議）" in markdown
    assert "最高診斷候選=買權長倉" in markdown
    assert "共同預測 EV／有限最大損失" in markdown
    assert "報價或指派執行條件未通過：4" in markdown
    assert "機率未經樣本外校準" in markdown


def test_ranking_markdown_separates_account_fx_and_scope_risk():
    markdown = render_markdown({
        "status": "completed", "screening": {"tickers": ["NVDA"]},
        "account_evidence": {
            "status": "blocked",
            "warnings": ["fx_rate_missing:JPY"],
            "fx_conversion": {
                "status": "unavailable", "base_currency": "HKD",
                "missing_currencies": ["JPY"],
            },
            "margin_snapshot": {"status": "available"},
            "portfolio_risk": {
                "risk_scope": "us_equity_options_usd", "scope_currency": "USD",
                "risk_status": "blocked", "risk_breaches": ["concentration_limit"],
                "out_of_scope_currencies": ["JPY"],
                "risk_warnings": ["out_of_scope_positions_informational_only"],
                "broker_margin_delta": {
                    "status": "unavailable",
                    "warnings": ["broker_margin_delta_not_requested"],
                },
            },
        },
    })

    assert "帳戶風險與適用性" in markdown
    assert "美元美股期權範圍" in markdown
    assert "全帳戶 FX 狀態=不可用" in markdown
    assert "缺少貨幣=JPY" in markdown
    assert "集中度超過限制" in markdown
    assert "範圍外持倉貨幣：JPY" in markdown
    assert "out_of_scope_positions:JPY" not in markdown
    assert "不把它改寫成期權價格、Greeks 或共同模型計算成功" in markdown


def test_runner_can_write_empty_dry_run_collection_batch(tmp_path, monkeypatch):
    output = tmp_path / "ranking.json"
    batch_path = tmp_path / "collection.json"
    monkeypatch.setattr(sys, "argv", [
        "run_cross_ticker_rank_scan.py", "--tickers", "AAPL",
        "--expiration", "2026-11-20", "--dry-run",
        "--output", str(output), "--collection-batch-output", str(batch_path),
    ])
    assert main() == 0
    payload = json.loads(batch_path.read_text(encoding="utf-8"))
    assert payload["schema_version"] == "paper_ranking_collection_v1"
    assert payload["captured"] == []
    assert json.loads(output.read_text(encoding="utf-8"))["execution_blocked"] is True


def test_runner_persists_blocked_artifact_when_ibkr_is_unavailable(tmp_path, monkeypatch):
    import scripts.run_cross_ticker_rank_scan as runner

    class UnavailableClient:
        def __init__(self, *, client_id, mode, port, host="127.0.0.1"):
            self.host = host
            self.port = port
            self.client_id = client_id
            self.mode = mode

        def connect(self, timeout=10):
            return False

        def disconnect(self):
            return None

    monkeypatch.setattr(runner, "IBKRClient", UnavailableClient)
    output = tmp_path / "blocked.json"
    batch_path = tmp_path / "blocked_collection.json"
    monkeypatch.setattr(sys, "argv", [
        "run_cross_ticker_rank_scan.py", "--tickers", "AAPL", "MSFT",
        "--expiration", "2026-11-20", "--paper", "--output", str(output),
        "--collection-batch-output", str(batch_path),
    ])

    assert main() == 2
    result = json.loads(output.read_text(encoding="utf-8"))
    batch = json.loads(batch_path.read_text(encoding="utf-8"))
    assert result["status"] == "blocked"
    assert result["fetch_errors"][0]["key"] == "ibkr_connection"
    assert result["ibkr_context"]["connection"] == "failed"
    assert result["ranked"] == []
    assert batch["status"] == "blocked"
    assert batch["captured"] == []
    assert batch["errors"][0]["key"] == "ibkr_connection"


def test_runner_converts_connection_exception_to_blocked_result(monkeypatch):
    import scripts.run_cross_ticker_rank_scan as runner

    class ExplodingClient:
        host = "127.0.0.1"
        port = 4002
        client_id = 1902

        def __init__(self, **kwargs):
            self.port = kwargs["port"]
            self.client_id = kwargs["client_id"]

        def connect(self, timeout=10):
            raise OSError("gateway unavailable")

        def disconnect(self):
            return None

    monkeypatch.setattr(runner, "IBKRClient", ExplodingClient)
    args = argparse.Namespace(
        tickers=["AAPL"], expiration=["2026-11-20"], screening_json=None,
        limit=5, output="ignored.json", dry_run=False, live=False, ibkr_mode="paper",
    )
    result = run(args)
    assert result["status"] == "blocked"
    assert result["fetch_errors"][0]["error"] == "OSError: gateway unavailable"


def test_runner_persists_underlying_snapshot_failure_reason(monkeypatch):
    import scripts.run_cross_ticker_rank_scan as runner

    class Client:
        host = "127.0.0.1"
        port = 4002
        client_id = 1480

        def __init__(self, **_kwargs):
            pass

        def connect(self, timeout=10):
            return True

        def get_stock_price_snapshot(self, ticker):
            return {
                "ticker": ticker,
                "price": None,
                "status": "unavailable",
                "reason": "no_positive_stock_quote_after_snapshot_wait",
                "read_only": True,
            }

        def get_market_data_type(self):
            return {"data_type": "Live", "code": 1, "is_rth": True}

        def disconnect(self):
            return None

    class Fetcher:
        def __init__(self, **_kwargs):
            pass

    class Service:
        def run_cross_ticker_rank_scan(self, *_args, **kwargs):
            self.current_prices = kwargs["current_prices"]
            return {"ranked": [], "execution_blocked": True}

    monkeypatch.setattr(runner, "IBKRClient", Client)
    monkeypatch.setattr(runner, "DataFetcher", Fetcher)
    monkeypatch.setattr(runner, "ScannerService", Service)
    args = argparse.Namespace(
        tickers=["AAPL"], expiration=["2026-11-20"], screening_json=None,
        limit=5, output="ignored.json", dry_run=False, live=False, ibkr_mode="paper",
    )

    result = run(args)
    assert result["ibkr_context"]["underlying_prices"] == {}
    assert result["ibkr_context"]["underlying_price_context"]["AAPL"]["reason"] == (
        "no_positive_stock_quote_after_snapshot_wait"
    )


def test_runner_blocks_before_option_chain_when_all_underlying_quotes_are_unavailable(monkeypatch):
    import scripts.run_cross_ticker_rank_scan as runner

    calls = {"chains": 0}

    class Client:
        host = "127.0.0.1"
        port = 4002
        client_id = 1483

        def __init__(self, **_kwargs):
            pass

        def connect(self, timeout=10):
            return True

        def get_stock_price_snapshot(self, ticker):
            return {
                "ticker": ticker,
                "price": None,
                "status": "unavailable",
                "reason": "no_positive_stock_quote_after_snapshot_wait",
                "read_only": True,
            }

        def get_market_data_type(self):
            return {"data_type": "Live", "code": 1, "is_rth": True}

        def disconnect(self):
            return None

    class Fetcher:
        def __init__(self, **_kwargs):
            pass

        def get_option_chain(self, *args, **kwargs):
            calls["chains"] += 1
            raise AssertionError("option chain must not be requested without an underlying quote")

    class Service:
        def run_cross_ticker_rank_scan(self, *args, **kwargs):
            raise AssertionError("ranking service must not run without an underlying quote")

    monkeypatch.setattr(runner, "IBKRClient", Client)
    monkeypatch.setattr(runner, "DataFetcher", Fetcher)
    monkeypatch.setattr(runner, "ScannerService", Service)
    args = argparse.Namespace(
        tickers=["AAPL"], expiration=["2026-12-18"], screening_json=None,
        limit=5, output="ignored.json", dry_run=False, live=False, ibkr_mode="paper",
    )

    result = runner.run(args)

    assert result["status"] == "blocked"
    assert result["snapshot_count"] == 0
    assert result["candidate_count"] == 0
    assert result["ranked"] == []
    assert result["unavailable_tickers"] == ["AAPL"]
    assert "underlying_quote_unavailable_option_chain_not_requested" in result["governance_warnings"]
    assert result["fetch_errors"][0]["reason"] == "no_positive_stock_quote_after_snapshot_wait"
    assert calls["chains"] == 0


def test_runner_does_not_use_previous_close_as_current_underlying_price(monkeypatch):
    import scripts.run_cross_ticker_rank_scan as runner

    class Client:
        host = "127.0.0.1"
        port = 4002
        client_id = 1481

        def __init__(self, **_kwargs):
            pass

        def connect(self, timeout=10):
            return True

        def get_stock_price_snapshot(self, ticker):
            return {
                "ticker": ticker, "price": 100.0, "source": "ibkr_stock_close",
                "status": "available", "read_only": True,
            }

        def get_market_data_type(self):
            return {"data_type": "Live", "code": 1, "is_rth": True}

        def disconnect(self):
            return None

    class Fetcher:
        def __init__(self, **_kwargs):
            pass

    class Service:
        def run_cross_ticker_rank_scan(self, *_args, **_kwargs):
            return {"ranked": [], "execution_blocked": True}

    monkeypatch.setattr(runner, "IBKRClient", Client)
    monkeypatch.setattr(runner, "DataFetcher", Fetcher)
    monkeypatch.setattr(runner, "ScannerService", Service)
    args = argparse.Namespace(
        tickers=["AAPL"], expiration=["2026-11-20"], screening_json=None,
        limit=5, output="ignored.json", dry_run=False, live=False, ibkr_mode="paper",
    )

    result = run(args)
    assert result["ibkr_context"]["underlying_prices"] == {}
    assert result["ibkr_context"]["underlying_price_context"]["AAPL"]["price"] == 100.0


def test_runner_requires_explicit_execution_eligible_snapshot(monkeypatch):
    import scripts.run_cross_ticker_rank_scan as runner

    snapshot_payload = {
        "ticker": "AAPL",
        "price": 200.0,
        "source": "ibkr_stock_last",
        "status": "available",
        "market_data_type": 1,
        "observed_at": "2026-10-28T12:00:00+00:00",
        "read_only": True,
    }
    captured = []

    class Client:
        host = "127.0.0.1"
        port = 4002
        client_id = 1482

        def __init__(self, **_kwargs):
            pass

        def connect(self, timeout=10):
            return True

        def get_stock_price_snapshot(self, ticker):
            return dict(snapshot_payload)

        def get_market_data_type(self):
            return {"data_type": "Live", "code": 1, "is_rth": True}

        def disconnect(self):
            return None

    class Fetcher:
        def __init__(self, **_kwargs):
            pass

    class Service:
        def run_cross_ticker_rank_scan(self, *_args, **kwargs):
            captured.append(kwargs)
            return {"ranked": [], "execution_blocked": True}

    monkeypatch.setattr(runner, "IBKRClient", Client)
    monkeypatch.setattr(runner, "DataFetcher", Fetcher)
    monkeypatch.setattr(runner, "ScannerService", Service)
    args = argparse.Namespace(
        tickers=["AAPL"], expiration=["2026-11-20"], screening_json=None,
        limit=5, output="ignored.json", dry_run=False, live=False, ibkr_mode="paper",
    )

    first_result = run(args)
    assert first_result["status"] == "blocked"
    assert captured == []

    snapshot_payload.update({
        "freshness": "observed_recent",
        "quote_usable_for_execution": True,
    })
    run(args)
    assert captured[-1]["current_prices"] == {"AAPL": 200.0}


def test_runner_falls_back_to_nearest_earlier_listed_expiry_when_requested_date_is_unlisted(monkeypatch):
    import scripts.run_cross_ticker_rank_scan as runner

    captured = []

    class Client:
        host = "127.0.0.1"
        port = 4002
        client_id = 1492

        def __init__(self, **_kwargs):
            pass

        def connect(self, timeout=10):
            return True

        def get_option_expirations(self, ticker):
            assert ticker == "NVDA"
            return ["2026-12-18", "2027-01-15"]

        def get_stock_price_snapshot(self, ticker):
            return {
                "ticker": ticker, "price": 150.0, "source": "ibkr_stock_last",
                "freshness": "observed_recent", "quote_usable_for_execution": True,
            }

        def get_market_data_type(self):
            return {"data_type": "Live", "code": 1, "is_rth": True}

        def disconnect(self):
            return None

    class Fetcher:
        def __init__(self, **_kwargs):
            pass

    class Service:
        def run_cross_ticker_rank_scan(self, *_args, **kwargs):
            captured.append(list(kwargs["expirations"]))
            return {"snapshots": {"NVDA:2026-12-18": {"calls": [{"strike": 150}], "puts": []}}}

    monkeypatch.setattr(runner, "IBKRClient", Client)
    monkeypatch.setattr(runner, "DataFetcher", Fetcher)
    monkeypatch.setattr(runner, "ScannerService", Service)
    args = argparse.Namespace(
        tickers=["NVDA"], expiration=["2026/12/31"], screening_json=None,
        limit=5, output="ignored.json", dry_run=False, live=False, ibkr_mode="paper",
        fallback_to_previous_expiry=True,
    )

    result = run(args)

    assert captured == [["2026-12-18"]]
    assert result["requested_expirations"] == ["2026/12/31"]
    assert result["selected_expirations"] == ["2026-12-18"]
    assert result["expiry_selection"]["fallback_by_ticker"]["NVDA"] == {
        "ticker": "NVDA",
        "requested": "2026-12-31",
        "selected": "2026-12-18",
        "fallback_applied": True,
        "fallback_reason": "requested_expiration_not_listed",
        "listed_expirations_checked": ["2026-12-18", "2027-01-15"],
        "metadata_error": None,
    }


@pytest.mark.parametrize("listed,previous_has_chain", [
    (["2026-12-18", "2026-12-31"], True),
    (["2026-12-18", "2026-12-31"], False),
    ([], False),
])
def test_runner_retries_nearest_earlier_expiry_when_requested_chain_is_empty(monkeypatch, listed, previous_has_chain):
    import scripts.run_cross_ticker_rank_scan as runner
    from output_layer.option_decision_report import render_option_decision_report

    clients = []
    calls = []

    class Client:
        host = "127.0.0.1"
        port = 4002
        client_id = 1493

        def __init__(self, **_kwargs):
            clients.append(self)

        def connect(self, timeout=10):
            return True

        def get_option_expirations(self, ticker):
            return listed

        def get_stock_price_snapshot(self, ticker):
            return {
                "ticker": ticker, "price": 150.0, "source": "ibkr_stock_last",
                "freshness": "observed_recent", "quote_usable_for_execution": True,
            }

        def get_market_data_type(self):
            return {"data_type": "Live", "code": 1, "is_rth": True}

        def disconnect(self):
            calls.append(("disconnect", self))

    class Fetcher:
        def __init__(self, **_kwargs):
            pass

    class Service:
        def run_cross_ticker_rank_scan(self, *_args, **kwargs):
            expirations = list(kwargs["expirations"])
            calls.append(("scan", clients[0], expirations))
            expiry = expirations[0]
            rows = [{"strike": 150}] if previous_has_chain and expiry == "2026-12-18" else []
            key = f"PLTR:{expiry}"
            return {
                "snapshots": {key: {"calls": rows, "puts": []}},
                "fetch_counts": {key: 1},
                "fetch_errors": [{"key": key, "error": "chain unavailable"}] if expiry == "2026-12-31" else [],
            }

    monkeypatch.setattr(runner, "IBKRClient", Client)
    monkeypatch.setattr(runner, "DataFetcher", Fetcher)
    monkeypatch.setattr(runner, "ScannerService", Service)
    args = argparse.Namespace(
        tickers=["PLTR"], expiration=["2026-12-31"], screening_json=None,
        limit=5, output="ignored.json", dry_run=False, live=False, ibkr_mode="paper",
        fallback_to_previous_expiry=True,
    )

    result = run(args)

    assert len(clients) == 1
    fallback = result["expiry_selection"]["fallback_by_ticker"]["PLTR"]
    if not listed:
        assert calls == [
            ("scan", clients[0], ["2026-12-31"]),
            ("disconnect", clients[0]),
        ]
        assert result["status"] == "blocked"
        assert fallback["fallback_reason"] == "expiry_metadata_unavailable"
        assert fallback["metadata_error"] == "ibkr_option_expiration_metadata_unavailable"
        assert not fallback["fallback_applied"]
        return

    assert calls == [
        ("scan", clients[0], ["2026-12-31"]),
        ("scan", clients[0], ["2026-12-18"]),
        ("disconnect", clients[0]),
    ]
    assert result["selected_expirations"] == ["2026-12-18"]
    assert fallback["fallback_reason"] == "requested_expiration_chain_empty"
    assert fallback["requested_chain_attempt"] == {
        "key": "PLTR:2026-12-31",
        "fetch_count": 1,
        "fetch_errors": [{"key": "PLTR:2026-12-31", "error": "chain unavailable"}],
    }
    note = "原請求到期日 2026-12-31（未能取得期權鏈），本次改查 2026-12-18。"
    assert note in render_markdown(result)
    assert note in render_option_decision_report(result, ticker="PLTR")
    if not previous_has_chain:
        assert result["status"] == "blocked"
        assert result["snapshot_count"] == 0
        assert result["fetch_errors"][0]["error"] == "ibkr_option_chain_unavailable"


def test_runner_serializes_dataframe_snapshots_as_json_records(tmp_path, monkeypatch):
    import pandas as pd
    import scripts.run_cross_ticker_rank_scan as runner

    output = tmp_path / "structured.json"
    monkeypatch.setattr(runner, "run", lambda args: {
        "ranked": [],
        "snapshots": {"AAPL:2026-11-20": {
            "calls": pd.DataFrame([
                {"strike": 100, "bid": 1.2},
                {"strike": 105, "bid": float("nan")},
            ]),
            "puts": pd.DataFrame(columns=["strike", "bid"]),
        }},
    })
    monkeypatch.setattr(sys, "argv", [
        "run_cross_ticker_rank_scan.py", "--tickers", "AAPL",
        "--expiration", "2026-11-20", "--paper", "--output", str(output),
    ])

    assert main() == 0
    payload = json.loads(output.read_text(encoding="utf-8"))
    snapshot = payload["snapshots"]["AAPL:2026-11-20"]
    assert snapshot["calls"] == [
        {"strike": 100, "bid": 1.2},
        {"strike": 105, "bid": None},
    ]
    assert snapshot["puts"] == []


def test_single_ticker_user_report_preserves_no_trade_and_joint_values(tmp_path, monkeypatch):
    import scripts.run_cross_ticker_rank_scan as runner

    output = tmp_path / "output" / "cross_ticker_rankings" / "paper_20261118_004745_rth_evidence.json"
    decision = {
        "status": "available", "action": "NO_TRADE", "eligible_count": 0,
        "selected_candidate": None, "probability_calibrated": False,
        "diagnostic_candidate": {
            "strategy": "short_put", "strike": 135.0,
            "joint_metrics": {"expected_value_per_contract": 184.6651351701073},
        },
    }
    decision["strategy_summary"] = {
        "short_put": {"eligible_count": 0, "diagnostic_candidate": decision["diagnostic_candidate"]},
    }
    monkeypatch.setattr(runner, "run", lambda args: {
        "generated_at": "2026-11-17T16:47:49+00:00", "status": "completed",
        "screening": {"tickers": ["NVDA"]}, "candidate_count": 172,
        "ranked": [], "execution_blocked": True,
        "joint_decision_by_ticker_expiry": {"NVDA:2026-12-31": decision},
    })
    monkeypatch.setattr(sys, "argv", [
        "run_cross_ticker_rank_scan.py", "--tickers", "NVDA",
        "--expiration", "2026-12-31", "--paper", "--output", str(output),
    ])

    assert runner.main() == 0
    payload = json.loads(output.read_text(encoding="utf-8"))
    expected = tmp_path / "output" / "NVDA" / "report_NVDA_20261118_004745.txt"
    assert payload["user_report"] == str(expected)
    assert payload["artifacts"]["user_report"] == str(expected)
    assert payload["joint_decision_by_ticker_expiry"]["NVDA:2026-12-31"] == decision
    text = expected.read_text(encoding="utf-8-sig")
    assert "2026-11-17 11:47:49 美東" in text
    assert payload["candidate_count"] == 172
    assert "結論：暫不建倉" in text
    assert "不能視為交易建議" in text
    assert "參考行使價 135" in text
    assert "模型預期損益 +184.67 美元／張" in text
    assert str(output.with_suffix(".md")) in text


def test_offline_user_report_uses_saved_timestamp_and_keeps_source_unchanged(tmp_path):
    from scripts.run_cross_ticker_rank_scan import publish_user_report

    output = tmp_path / "evidence" / "saved.json"
    output.parent.mkdir()
    result = {
        "generated_at": "2026-11-17T16:47:49+00:00", "status": "blocked",
        "screening": {"tickers": ["nvda", "NVDA"]}, "ranked": [],
        "fetch_errors": [{"key": "ibkr_connection", "error": "Gateway unavailable"}],
    }
    source = json.dumps(result, ensure_ascii=False).encode("utf-8")
    output.write_bytes(source)
    root = tmp_path / "user_reports"

    report = publish_user_report(result, output, report_root=root)

    expected = root / "NVDA" / "report_NVDA_20261117_164749.txt"
    assert report == str(expected)
    assert output.read_bytes() == source
    assert "部分行情未能取得" in expected.read_text(encoding="utf-8-sig")


def test_multi_ticker_scan_does_not_mislabel_combined_report_as_one_stock(tmp_path):
    from scripts.run_cross_ticker_rank_scan import publish_user_report

    assert publish_user_report({
        "tickers": ["NVDA", "AAPL"], "generated_at": "2026-11-17T16:47:49+00:00",
    }, tmp_path / "ranking.json") is None
    assert list(tmp_path.iterdir()) == []


def test_dry_run_does_not_create_user_analysis_report(tmp_path, monkeypatch):
    import scripts.run_cross_ticker_rank_scan as runner

    output = tmp_path / "output" / "cross_ticker_rankings" / "dry_run.json"
    monkeypatch.setattr(sys, "argv", [
        "run_cross_ticker_rank_scan.py", "--tickers", "NVDA", "--dry-run",
        "--output", str(output),
    ])
    assert runner.main() == 0
    assert output.exists()
    assert not list(tmp_path.rglob("report_*.txt"))
    assert "user_report" not in json.loads(output.read_text(encoding="utf-8"))
