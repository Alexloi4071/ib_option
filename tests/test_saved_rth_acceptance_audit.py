import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

from scripts.audit_saved_rth_acceptance import audit


STRATEGIES = ("long_call", "long_put", "short_call", "short_put")


def _evidence():
    expiration = "2026-12-18"
    observed_at = "2026-11-18T15:00:15+00:00"
    quotes = {}
    ranked = []

    for right, side, con_id in (("C", "calls", 101), ("P", "puts", 102)):
        local_symbol = f"AAPL  261218{right}00100000"
        identity = {
            "ticker": "AAPL", "expiration": expiration, "strike": 100.0,
            "right": right, "conId": con_id, "localSymbol": local_symbol,
            "tradingClass": "AAPL", "currency": "USD", "multiplier": 100,
        }
        quote = {
            **identity,
            "contract_identity": deepcopy(identity),
            "con_id": con_id,
            "local_symbol": local_symbol,
            "trading_class": "AAPL",
            "option_type": "call" if right == "C" else "put",
            "bid": 2.0, "ask": 2.1, "data_source": "ibkr_snapshot",
            "volume": 10, "open_interest": 20, "openInterest": 20,
            "implied_volatility_percent": 25.0,
            "implied_volatility_decimal": 0.25,
            "quote_observed_at": observed_at,
            "source_timestamp": observed_at,
            "open_interest_as_of": "2026-11-17",
            "quote_condition_available": True,
            "underlying_shares_per_contract": 100,
            "stock_quote_context": {
                "price": 100.0, "quote_observed_at": observed_at,
                "additional_provider_requests": 0,
                "quote_usable_for_execution": True,
            },
        }
        quotes[side] = [quote]

        for strategy in STRATEGIES:
            if strategy.endswith("call") != (right == "C"):
                continue
            is_long = strategy.startswith("long_")
            premium = quote["ask"] if is_long else quote["bid"]
            is_call = right == "C"
            entry_cost = premium * 100 if is_long else None
            entry_credit = premium * 100 if not is_long else None
            max_profit = (
                None if is_long and is_call
                else (100.0 - premium) * 100 if is_long
                else premium * 100
            )
            max_loss = (
                premium * 100 if is_long
                else None if is_call
                else (100.0 - premium) * 100
            )
            row = {
                "ticker": "AAPL", "expiration": expiration, "strike": 100.0,
                "right": right, "strategy": strategy,
                "conId": con_id, "con_id": con_id,
                "localSymbol": local_symbol, "multiplier": 100,
                "currency": "USD", "bid": quote["bid"], "ask": quote["ask"],
                "entry_premium": premium, "current_price": 100.0,
                "breakeven_price": 100.0 + premium if is_call else 100.0 - premium,
                "entry_cost_per_contract": entry_cost,
                "entry_credit_per_contract": entry_credit,
                "max_profit_per_contract": max_profit,
                "max_loss_per_contract": max_loss,
                "probability_of_profit": 0.5,
                "probability_of_touch": 0.5,
                "probability_of_finishing_itm": 0.5,
                "probability_of_max_profit_at_expiry": 0.5,
                "execution_blocked": False,
                "ranking_eligibility": "review_candidate",
                "quality_gate_status": "pass",
            }
            ranked.append(row)

    strategy_rankings = {
        row["strategy"]: {
            "top_3": [deepcopy(row)],
            "reviewable_top_3": [],
            "lowest_cost_candidate": deepcopy(row),
        }
        for row in ranked
    }
    payload = {
        "snapshots": {"AAPL:2026-12-18": {"expiration": expiration, **quotes}},
        "fetch_counts": {"AAPL:2026-12-18": 1},
        "ibkr_context": {"stock_monitor_requests": {"AAPL": {"requests": 1}}},
        "evaluation_time": observed_at,
        "ranked": ranked,
        "top_3_by_strategy": {
            strategy: [deepcopy(row) for row in ranked if row["strategy"] == strategy]
            for strategy in STRATEGIES
        },
        "strategy_rankings": strategy_rankings,
        "execution_blocked": True,
        "candidate_execution_quality": {"status": "all_blocked"},
    }
    from calculation_layer.cross_ticker_ranker import candidates_from_snapshots, rank_candidates
    candidate_inputs = candidates_from_snapshots(payload, evaluation_time=observed_at)
    payload["candidate_audit_schema"] = "full_ranked_candidate_rows_v1"
    payload["candidate_audit_rows"] = rank_candidates(
        candidate_inputs, limit=len(candidate_inputs), balance_coverage=False,
    )
    payload["candidate_audit_row_count"] = len(payload["candidate_audit_rows"])
    return payload


def _write_inputs(tmp_path, payload, *, report_text="NO_TRADE\n未經樣本外校準\n"):
    source = tmp_path / "ranking.json"
    source.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    report = tmp_path / "report.txt"
    report.write_text(report_text, encoding="utf-8-sig")
    return source, report


def test_saved_ranking_audit_accepts_consistent_four_strategy_copies_and_bom_report(tmp_path):
    source, report = _write_inputs(tmp_path, _evidence())

    result = audit(source, report=report)

    assert result["status"] == "PARTIAL"
    assert result["internal_consistency"]["four_strategies_in_saved_rankings"] == {
        strategy: True for strategy in STRATEGIES
    }
    assert report.read_bytes().startswith(b"\xef\xbb\xbf")
    assert result["report_disclosure"]["status"] == "PASS"
    assert result["internal_consistency"]["full_candidate_arithmetic"]["status"] == "PASS"
    assert result["internal_consistency"]["full_candidate_arithmetic"]["expected_candidate_count"] == 4
    assert result["internal_consistency"]["full_candidate_arithmetic"]["recomputed_candidate_count"] == 4
    assert result["internal_consistency"]["full_candidate_arithmetic"]["compared_persisted_rows"] == 4
    assert result["internal_consistency"]["full_candidate_arithmetic"]["persisted_full_candidate_rows"] == 4
    assert result["internal_consistency"]["full_candidate_arithmetic"]["status"] == "PASS"
    assert result["internal_consistency"]["ranked_rows"]["exchange_resolution_semantics"].endswith(
        "They do not identify or guarantee the venue of a future execution."
    )


def test_full_candidate_audit_rebuilds_persisted_layered_gates(tmp_path):
    payload = _evidence()
    from calculation_layer.cross_ticker_ranker import _candidate_gate_audit

    context = {"technical": {"status": "available", "trend": "Bullish"}}
    for row in payload["candidate_audit_rows"]:
        row["gates"] = _candidate_gate_audit(row, context)
    payload["trading_context_by_ticker"] = {"AAPL": context}
    source, report = _write_inputs(tmp_path, payload)

    result = audit(source, report=report)

    assert result["status"] == "PARTIAL"
    assert result["internal_consistency"]["full_candidate_arithmetic"]["status"] == "PASS"


def test_saved_ranking_audit_detects_bid_ask_copy_corruption(tmp_path):
    payload = _evidence()
    payload["ranked"][0]["ask"] = 9.99
    source, report = _write_inputs(tmp_path, payload)

    result = audit(source, report=report)

    assert result["internal_consistency"]["ranked_rows"]["status"] == "FAIL"
    assert any(
        error.get("check") == "ranked_input_matches_snapshot" and error.get("field") == "ask"
        for error in result["internal_consistency"]["ranked_rows"]["errors"]
    )


def test_full_candidate_rebuild_detects_payoff_formula_drift(tmp_path, monkeypatch):
    from scripts import audit_saved_rth_acceptance

    original = audit_saved_rth_acceptance.rank_candidates

    def changed_payoff(candidates, limit, *, balance_coverage=False):
        rows = original(candidates, limit=limit, balance_coverage=balance_coverage)
        rows[0]["breakeven_price"] += 1.0
        return rows

    monkeypatch.setattr(audit_saved_rth_acceptance, "rank_candidates", changed_payoff)
    source, report = _write_inputs(tmp_path, _evidence())

    result = audit(source, report=report)

    full_candidate = result["internal_consistency"]["full_candidate_arithmetic"]
    assert full_candidate["status"] == "FAIL"
    assert any(
        error.get("check") == "rebuilt_candidate_payoff_matches_independent_formula"
        and error.get("field") == "breakeven_price"
        for error in full_candidate["errors"]
    )


def test_full_candidate_audit_detects_missing_persisted_row(tmp_path):
    payload = _evidence()
    payload["candidate_audit_rows"].pop()
    payload["candidate_audit_row_count"] -= 1
    source, report = _write_inputs(tmp_path, payload)

    result = audit(source, report=report)

    full_candidate = result["internal_consistency"]["full_candidate_arithmetic"]
    assert result["status"] == "FAIL"
    assert any(error.get("check") == "persisted_full_candidate_identity_coverage"
               and error.get("missing_count") == 1 for error in full_candidate["errors"])


def test_full_candidate_audit_detects_duplicate_persisted_identity(tmp_path):
    payload = _evidence()
    payload["candidate_audit_rows"].append(deepcopy(payload["candidate_audit_rows"][0]))
    payload["candidate_audit_row_count"] += 1
    source, report = _write_inputs(tmp_path, payload)

    result = audit(source, report=report)

    assert result["status"] == "FAIL"
    assert any(error.get("check") == "duplicate_persisted_candidate"
               for error in result["internal_consistency"]["full_candidate_arithmetic"]["errors"])


def test_full_candidate_audit_detects_non_payoff_field_mismatch(tmp_path):
    payload = _evidence()
    payload["candidate_audit_rows"][0]["ranking_score"] = 1.0
    source, report = _write_inputs(tmp_path, payload)

    result = audit(source, report=report)

    assert result["status"] == "FAIL"
    assert any(error.get("check") == "persisted_candidate_row_matches_rebuild"
               and error.get("field") == "ranking_score"
               for error in result["internal_consistency"]["full_candidate_arithmetic"]["errors"])


def test_full_candidate_audit_treats_null_assignment_evidence_as_missing(tmp_path):
    from calculation_layer.cross_ticker_ranker import candidates_from_snapshots, rank_candidates

    payload = _evidence()
    quote = payload["snapshots"]["AAPL:2026-12-18"]["calls"][0]
    quote["underlying_shares_per_contract"] = None
    candidates = candidates_from_snapshots(payload, evaluation_time=payload["evaluation_time"])
    payload["candidate_audit_rows"] = rank_candidates(
        candidates, limit=len(candidates), balance_coverage=False,
    )
    for row in payload["candidate_audit_rows"]:
        if row["conId"] == quote["conId"]:
            row["assignment_context"] = {"underlying_shares_per_contract": None}
    payload["candidate_audit_row_count"] = len(payload["candidate_audit_rows"])
    source, report = _write_inputs(tmp_path, payload)

    result = audit(source, report=report)

    full_candidate = result["internal_consistency"]["full_candidate_arithmetic"]
    assert result["status"] == "PARTIAL"
    assert full_candidate["status"] == "PASS"
    assert full_candidate["compared_persisted_rows"] == 4
    assert result["internal_consistency"]["lineage"]["limitation_counts"]["share_deliverable_unverified"] == 1


def test_full_candidate_audit_treats_null_invalid_quote_fields_as_empty(tmp_path):
    payload = _evidence()
    payload["candidate_audit_rows"][0].pop("invalid_quote_fields", None)
    payload["candidate_audit_rows"][1]["invalid_quote_fields"] = None
    source, report = _write_inputs(tmp_path, payload)

    result = audit(source, report=report)

    full_candidate = result["internal_consistency"]["full_candidate_arithmetic"]
    assert result["status"] == "PARTIAL"
    assert full_candidate["status"] == "PASS"
    assert full_candidate["compared_persisted_rows"] == 4


def test_full_candidate_audit_ignores_duplicate_warning_but_detects_a_new_warning(tmp_path):
    payload = _evidence()
    warnings = payload["candidate_audit_rows"][0]["quote_quality"]["warnings"]
    assert warnings
    warnings.append(warnings[0])
    source, report = _write_inputs(tmp_path, payload)
    assert audit(source, report=report)["status"] == "PARTIAL"

    warnings.append("unexpected_warning")
    source, report = _write_inputs(tmp_path, payload)
    failures = audit(source, report=report)["internal_consistency"]["full_candidate_arithmetic"]["errors"]
    assert any(error.get("field") == "quote_quality" for error in failures)


def test_full_candidate_audit_rejects_unknown_schema_version(tmp_path):
    payload = _evidence()
    payload["candidate_audit_schema"] = "full_ranked_candidate_rows_v0"
    source, report = _write_inputs(tmp_path, payload)

    result = audit(source, report=report)

    assert result["status"] == "FAIL"
    assert any(error.get("check") == "persisted_candidate_schema_version"
               for error in result["internal_consistency"]["full_candidate_arithmetic"]["errors"])


def test_legacy_ranking_artifact_is_partial_without_full_candidate_rows(tmp_path):
    payload = _evidence()
    payload.pop("candidate_audit_schema")
    payload.pop("candidate_audit_rows")
    payload.pop("candidate_audit_row_count")
    source, report = _write_inputs(tmp_path, payload)

    result = audit(source, report=report)

    assert result["status"] == "PARTIAL"
    assert result["internal_consistency"]["status"] == "PARTIAL"
    assert result["internal_consistency"]["full_candidate_arithmetic"]["status"] == "PARTIAL"
    assert "legacy artifact did not persist full candidate rows" in result["interpretation"]


def test_saved_ranking_audit_detects_ranked_copy_field_disagreement(tmp_path):
    payload = _evidence()
    payload["strategy_rankings"]["long_call"]["top_3"][0]["max_loss_per_contract"] = 1.0
    source, report = _write_inputs(tmp_path, payload)

    result = audit(source, report=report)

    assert any(
        error.get("check") == "ranked_views_disagree"
        and error.get("field") == "max_loss_per_contract"
        for error in result["internal_consistency"]["ranked_rows"]["errors"]
    )


def test_saved_ranking_audit_fails_when_a_strategy_is_missing_from_all_views(tmp_path):
    payload = _evidence()
    strategy = "long_put"
    payload["ranked"] = [row for row in payload["ranked"] if row["strategy"] != strategy]
    payload["top_3_by_strategy"].pop(strategy)
    payload["strategy_rankings"].pop(strategy)
    source, report = _write_inputs(tmp_path, payload)

    result = audit(source, report=report)

    assert result["status"] == "FAIL"
    assert "four_strategies_missing_from_saved_rankings" in result["internal_consistency"]["errors"]
    assert result["internal_consistency"]["four_strategies_in_saved_rankings"][strategy] is False


def test_saved_ranking_audit_cli_writes_parseable_json_with_real_final_newline(tmp_path, monkeypatch):
    from scripts import audit_saved_rth_acceptance

    source, report = _write_inputs(tmp_path, _evidence())
    output = tmp_path / "audit.json"
    monkeypatch.setattr(sys, "argv", [
        "audit_saved_rth_acceptance.py", str(source), "--report", str(report),
        "--output", str(output),
    ])

    assert audit_saved_rth_acceptance.main() == 2
    raw = output.read_bytes()
    assert raw.endswith(b"\n")
    assert not raw.endswith(b"}\\n")
    assert json.loads(raw.decode("utf-8"))["status"] == "PARTIAL"


def test_saved_ranking_audit_script_runs_from_outside_repository_root(tmp_path):
    source, report = _write_inputs(tmp_path, _evidence())
    output = tmp_path / "audit.json"
    script = Path(__file__).resolve().parents[1] / "scripts" / "audit_saved_rth_acceptance.py"

    completed = subprocess.run(
        [sys.executable, str(script), str(source), "--report", str(report), "--output", str(output)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 2, completed.stderr
    assert json.loads(output.read_text(encoding="utf-8"))["status"] == "PARTIAL"


def test_saved_ranking_audit_artifact_records_commit_command_and_run_log(tmp_path):
    source, report = _write_inputs(tmp_path, _evidence())
    output = tmp_path / "audit.json"
    run_log = tmp_path / "audit.log"
    script = Path(__file__).resolve().parents[1] / "scripts" / "audit_saved_rth_acceptance.py"

    completed = subprocess.run(
        [sys.executable, str(script), str(source), "--report", str(report),
         "--output", str(output), "--run-log", str(run_log)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 2
    artifact = json.loads(output.read_text(encoding="utf-8"))
    provenance = artifact["provenance"]
    assert len(provenance["tested_commit"]) == 40
    assert "audit_saved_rth_acceptance.py" in provenance["command"]
    assert provenance["run_log"] == str(run_log.resolve())
    assert run_log.exists()
    assert f"tested_commit={provenance['tested_commit']}" in run_log.read_text(encoding="utf-8")
