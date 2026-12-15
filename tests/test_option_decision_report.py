from copy import deepcopy
from pathlib import Path

import pytest

from output_layer.option_decision_report import (
    _find_quote,
    _format_open_interest_as_of,
    _money,
    _percent,
    render_option_decision_report,
)


def saved_result():
    candidate = {
        "strategy": "short_put", "strike": 135, "expiration": "2026-12-31",
        "execution_gate": "blocked", "contract_identity": {"conId": 123, "localSymbol": "NVDA P135"},
        "joint_metrics": {
            "status": "available", "entry_credit_per_contract": 525, "breakeven": 129.75,
            "max_profit_per_contract": 525, "max_loss_per_contract": 12975,
            "capital_required_per_contract": 13500, "expected_value_per_contract": 184.665135,
            "expected_return_on_max_loss": .01423238, "probability_of_profit_at_expiry": .808324,
            "probability_of_touch_strike": .4931745, "probability_of_max_profit_at_expiry": .7408077,
            "selection_blockers": ["報價或指派執行條件未通過"],
        },
    }
    return {
        "status": "completed", "generated_at": "2026-11-17T16:47:49+00:00",
        "joint_decision_by_ticker_expiry": {"NVDA:2026-12-31": {
            "status": "available", "action": "NO_TRADE", "eligible_count": 0,
            "selected_candidate": None, "diagnostic_candidate": candidate,
            "forecast_volatility_decimal": .504725,
            "strategy_summary": {
                "short_put": {"eligible_count": 0, "diagnostic_candidate": candidate},
                "short_call": {"selection_blocker_counts": {"裸賣損失無上限": 43}},
            },
        }},
        "snapshots": {"NVDA:2026-12-31": {"puts": [{
            "ticker": "NVDA", "expiration": "2026-12-31", "right": "P", "strike": 135,
            "conId": 123, "localSymbol": "NVDA P135", "bid": 5.25, "ask": 5.55,
            "open_interest": 854, "volume": 169, "delta": -.2392915,
            "implied_volatility_percent": 63.9771,
            "stock_quote_context": {"price": 153.56},
        }]}},
        "strategy_rankings": {"short_put": {"top_3": [{
            "strike": 135, "expected_value_per_contract": 221.31,
            "ranking_score": 68.3147, "probability_of_profit": .99,
        }]}},
        "candidate_execution_quality": {"blocker_counts": {
            "open_interest_not_fresh": 172, "quote_condition_unverified": 172,
            "exchange_provenance_missing": 172,
        }},
        "account_evidence": {"portfolio_risk": {
            "risk_status": "blocked", "risk_breaches": ["concentration_limit"],
            "out_of_scope_currencies": ["JPY"],
        }},
    }


def test_report_formats_financial_boundaries_with_decimal_half_up_rounding():
    assert _money(154.515) == "154.52 美元"
    assert _percent(.50005, probability=True) == "50.01%"


def test_no_trade_summary_shows_independent_strategy_candidate_and_blocker_counts():
    result = saved_result()
    decision = result["joint_decision_by_ticker_expiry"]["NVDA:2026-12-31"]
    summaries = {}
    strategy_names = ("long_call", "long_put", "short_call", "short_put")
    for index, strategy in enumerate(strategy_names):
        candidate = deepcopy(decision["diagnostic_candidate"])
        candidate.update(strategy=strategy, strike=130 + index * 5)
        summaries[strategy] = {
            "candidate_count": 2,
            "eligible_count": 0,
            "diagnostic_candidate": candidate,
            "selection_blocker_counts": {"quote_condition_unverified": 2},
        }
    decision.update(
        status="available",
        action="NO_TRADE",
        selection_scope="independent_strategies",
        strategy_summary=summaries,
    )
    result["candidate_execution_quality"] = {
        "candidate_count": 8,
        "review_candidate_count": 0,
        "diagnostic_only_count": 8,
        "blocker_counts": {
            "open_interest_not_fresh": 8,
            "quote_condition_unverified": 8,
            "exchange_provenance_missing": 8,
            "invalid_quote_value": 3,
        },
        "counterfactual_review_candidate_count_after_removing_provider_evidence_gates": 0,
        "by_strategy": {
            strategy: {
                "candidate_count": 2,
                "review_candidate_count": 0,
                "diagnostic_only_count": 2,
                "blocker_counts": {"quote_condition_unverified": 2},
            }
            for strategy in strategy_names
        },
    }

    text = render_option_decision_report(result, ticker="NVDA")

    assert "本次共計 8 個策略候選；可供覆核 0 個；僅供診斷 8 個。" in text
    assert "四個策略都有計算和排名" in text
    assert "NO_TRADE（暫不建倉）" in text
    assert "買入認購：候選 2；可覆核 0；僅供診斷 2；診斷首選行使價 K=130。" in text
    assert "未能確認未平倉合約數據的新鮮度：8 列" in text
    assert "同一候選可有多項，數字不可相加" in text
    assert "暫時排除提供者證據閘門後，仍只有 0 個候選通過" in text
    assert "報價數值無效：3 列" in text
    assert "invalid_quote_value" not in text


def test_internal_option_iv_source_code_is_rendered_in_chinese():
    result = saved_result()
    result["forecast_context"] = {"contexts": {"NVDA:2026-12-31": {
        "status": "available",
        "forecast_volatility": .5,
        "provenance": {"option_iv": {"source": "option_chain_iv"}},
    }}}

    text = render_option_decision_report(result, ticker="NVDA")

    assert "期權 IV 來源=期權鏈隱含波動率" in text
    assert "option_chain_iv" not in text


def test_integrated_report_preserves_independent_strategy_and_coverage_meanings():
    from calculation_layer.joint_option_decision import build_joint_decision
    from calculation_layer.snapshot_model_details import build_snapshot_model_details
    result = saved_result()
    candidate = {'strategy': 'short_put', 'expiration': '2026-12-31', 'strike': 135,
                 'entry_premium_per_share': 5.25, 'entry_price_source': 'bid',
                 'contract_multiplier': 100, 'time_to_expiration_years': .1,
                 'price_validation_status': 'valid', 'execution_gate': 'blocked',
                 'contract_identity': {'conId': 123, 'localSymbol': 'NVDA P135'}}
    decision = build_joint_decision([candidate], current_price=153.56, forecast_volatility=.5,
                                    forecast_source='test', direction_bias='bearish')
    decision['underlying_price_basis'] = {'price': 153.56}
    result['joint_decision_by_ticker_expiry']['NVDA:2026-12-31'] = decision
    result['forecast_context'] = {'contexts': {'NVDA:2026-12-31': {'components': {'current_iv': .64}}}}
    result['snapshot_model_details'] = build_snapshot_model_details(result)
    original = deepcopy(result)

    text = render_option_decision_report(result, ticker='NVDA')

    assert result == original
    assert '沒有跨策略優勝者' in text
    assert '模型觀察合約：' not in text
    assert '模組 1：價格區間與各覆蓋率' in text
    assert all(f'{coverage}.00%' in text for coverage in (68, 80, 90, 95, 99))
    assert '70.00% |' not in text
    assert '並非交易勝率、觸價機率或模型準確率' in text
    assert '市場 IV 區間' in text and '預測波動率區間' in text
    assert '模組 16：Greeks 原始輸入與部位風險' in text
    assert '模組 18：歷史波動率' in text
    assert '模組 4：PE 估值｜未完成本次重算：缺少同次 EPS' in text
    assert '212.60' not in text


def test_combined_report_includes_saved_model_inputs_without_refetching_or_mixing_legacy_values():
    result = saved_result()
    evaluation_time = "2026-11-17T16:47:49+00:00"
    result.update({
        "evaluation_time": evaluation_time,
        "forecast_context": {"contexts": {"NVDA:2026-12-31": {
            "status": "available", "forecast_volatility": .459878,
            "model_name": "volatility_forecast_ensemble",
            "components": {"realized_anchor": .433794, "current_iv": .496396},
            "provenance": {
                "source": "daily_ohlcv_plus_option_chain_iv", "daily_points": 199,
                "option_iv": {"status": "available", "source": "ibkr_snapshot", "strike": 150},
            },
        }}},
        "candidate_execution_quality": {"candidate_count": 172, "blocker_counts": {
            "open_interest_not_fresh": 172, "quote_condition_unverified": 172,
        }},
        "ibkr_context": {"market_data_type": {"data_type": "Live", "is_rth": True}},
        "ranked": [{
            "ticker": "NVDA", "expiration": "2026-12-31", "strategy": "short_put",
            "conId": 123, "strike": 135, "strategy_rank": 1, "ranking_score": 68.3,
            "delta": -.2393, "implied_volatility_percent": 63.98, "bid": 5.25,
            "ask": 5.55, "open_interest": 854, "open_interest_as_of": None,
            "volume": 169, "diagnostic_expected_value_per_contract": 221.31,
            "diagnostic_probability_of_profit": .99, "snapshot_source": "ibkr_snapshot",
            "spread_pct": 3.87,
            "ranking_components": {"delta_band_fit": 78.5, "iv_hv_fit": 65.25, "liquidity": 82.0},
            "quote_observed_at": "2026-11-17T16:47:45+00:00", "execution_blocked": True,
            "execution_block_reasons": ["quote_condition_unverified", "open_interest_not_fresh"],
        }],
        "trading_context_by_ticker": {"NVDA": {
            "ticker": "NVDA", "evaluation_time": evaluation_time,
            "technical": {"status": "available", "trend": "Bearish", "price": 153.56,
                          "price_basis": "observed_quote", "rsi": 22.5, "adx": 45.45,
                          "macd": {"histogram": -3.9954}},
            "daily": {"last_session": "2026-11-17", "source": "IBKR"},
        }},
    })

    text = render_option_decision_report(result, ticker="NVDA")

    assert text.index("決策摘要") < text.index("逐模型輸入與計算詳解")
    assert "模型 1：正股技術方向模型" in text
    assert "模型 2：波動率預測與 IV／HV 模型" in text
    assert "模型 4：行使價診斷特徵排名" in text
    assert "K=135；排名=1；診斷分數=68.30" in text
    assert "買價/賣價=5.25 美元/股 / 5.55 美元/股" in text
    assert "價差=3.87%" in text
    assert "Delta 適配 78.50、IV/HV 適配 65.25、流動性 82.00" in text
    assert "OI=854（日期未確認）" in text
    assert "模型 5：成交品質與資料證據閘門" in text
    assert "模型 6：四策略共同損益與概率模型" in text
    assert "本次未執行：舊版單股流程的公允價值、PE 估值" in text
    assert "舊版日期的行情" not in text

    result["ranked"][0]["ranking_score"] = None
    result["ranked"][0]["ranking_score_input_status"] = "uses_missing_input_fallbacks"
    result["ranked"][0]["ranking_component_fallbacks"] = {"iv_hv_fit": 50.0}
    fallback_text = render_option_decision_report(result, ticker="NVDA")
    assert "診斷分數=未提供（缺少排名輸入；僅供內部排序）" in fallback_text


def test_report_uses_common_payoff_and_distinguishes_profit_touch_and_max_profit():
    result = saved_result()
    original = deepcopy(result)
    text = render_option_decision_report(result, ticker="NVDA", source_path=Path("evidence.json"))

    assert "結論：暫不建倉" in text
    assert "模型觀察合約：賣出認沽，行使價 135" in text
    assert "收取權利金 525.00 美元／張" in text
    assert "損益兩平價 129.75 美元" in text
    assert "最大虧損 12,975.00 美元" in text
    assert "模型資金需求 13,500.00 美元" in text
    assert "模型預期損益 +184.67 美元／張" in text
    assert "預期損益／最大風險 1.42%" in text
    assert "到期獲利機率 80.83%" in text
    assert "期間觸及行使價機率 49.32%" in text
    assert "保留全部權利金的機率：74.08%" in text
    assert "觸價代表下跌至行使價的風險" in text
    assert "221.31" not in text and "99.00%" not in text
    assert "854（日期未確認）" in text
    assert "絕對 Delta：0.239" in text
    assert "隱含波動率：63.98%" in text
    assert "最大" in text and "無上限" in text
    assert "集中度超過系統限制" in text
    assert "未經樣本外校準" in text
    assert "保存稽核若顯示通過" in text
    assert "此舊格式產物未保存全量候選" in text
    assert "不代表供應商價格真值或樣本外機率已驗證" in text
    assert text.count("詳細數據及驗收紀錄") == 1
    assert "候選覆蓋" not in text and "snapshot_count" not in text
    assert "69.5603" not in text and "JPY" not in text
    assert result == original


def test_report_discloses_full_candidate_rows_without_claiming_audit_was_run():
    result = saved_result()
    result.update({
        "candidate_count": 172,
        "candidate_audit_schema": "full_ranked_candidate_rows_v1",
        "candidate_audit_row_count": 172,
        "candidate_audit_rows": [{} for _ in range(172)],
    })

    text = render_option_decision_report(result, ticker="NVDA")

    assert "完整候選列 172 列已保存，供保存稽核逐列比對" in text
    assert "是否已執行稽核須以另存的稽核結果為準" in text
    assert "此舊格式產物未保存全量候選" not in text


def test_report_renders_forecast_and_market_iv_ev_side_by_side():
    result = saved_result()
    decision = result["joint_decision_by_ticker_expiry"]["NVDA:2026-12-31"]
    candidate = deepcopy(decision["diagnostic_candidate"])
    candidate["joint_metrics"].update(
        ev_forecast_vol=-12.34,
        ev_at_market_iv=-0.41,
        market_iv_decimal=0.7287,
    )
    decision["strategy_summary"]["short_put"] = {
        "candidate_count": 1,
        "eligible_count": 0,
        "diagnostic_candidate": candidate,
        "diagnostic_top_candidates": [candidate],
    }

    text = render_option_decision_report(result, ticker="NVDA")

    assert "預測波動率 EV -12.34 美元／張" in text
    assert "市場 IV 72.87% 下 EV -0.41 美元／張" in text


def test_report_includes_saved_layered_final_gates():
    result = saved_result()
    decision = result["joint_decision_by_ticker_expiry"]["NVDA:2026-12-31"]
    candidate = deepcopy(decision["diagnostic_candidate"])
    decision["strategy_summary"]["short_put"] = {
        "candidate_count": 1,
        "eligible_count": 0,
        "diagnostic_candidate": candidate,
        "diagnostic_top_candidates": [candidate],
    }
    result["candidate_audit_rows"] = [{
        "ticker": "NVDA",
        "expiration": "2026-12-31",
        "strategy": "short_put",
        "conId": 123,
        "execution_gate": "review_required",
        "gates": [{
            "gate": "direction",
            "severity": "WARNING",
            "passed": False,
            "reason": "direction_assessment_only_not_a_selection_gate",
            "value": {
                "observed_direction": "bearish", "strategy_direction": "bullish",
                "direction_assessment": "against", "selection_gate": False,
            },
            "threshold": "direction assessment only; mismatch is reported and never blocks selection",
        }],
    }]

    text = render_option_decision_report(result, ticker="NVDA")

    assert "交易條件檢查（Final Gates）" in text
    assert "技術方向：未通過（警告）" in text
    assert "方向只作獨立策略評估，不作選擇閘門" in text


def test_report_does_not_claim_missing_gate_evidence_passed():
    result = saved_result()
    decision = result["joint_decision_by_ticker_expiry"]["NVDA:2026-12-31"]
    candidate = deepcopy(decision["diagnostic_candidate"])
    decision["strategy_summary"]["short_put"] = {
        "candidate_count": 1,
        "eligible_count": 0,
        "diagnostic_candidate": candidate,
    }
    result["candidate_audit_rows"] = [{
        "ticker": "NVDA",
        "expiration": "2026-12-31",
        "strategy": "short_put",
        "conId": 123,
        "gates": [],
    }]

    text = render_option_decision_report(result, ticker="NVDA")

    assert "技術方向：未提供 gate 證據" in text
    assert "執行品質：未提供 gate 證據" in text


@pytest.mark.parametrize("change", ["conId", "right", "expiration", "localSymbol"])
def test_quote_enrichment_never_joins_a_different_contract(change):
    result = saved_result()
    quote = result["snapshots"]["NVDA:2026-12-31"]["puts"][0]
    quote[change] = {"conId": 999, "right": "C", "expiration": "2026-12-18", "localSymbol": "OTHER"}[change]

    text = render_option_decision_report(result, ticker="NVDA")
    assert "854（日期未確認）" not in text
    assert "市場買價" not in text
    assert "模型預期損益 +184.67" in text


def test_quote_enrichment_reuses_exact_candidate_oi_provenance_when_snapshot_is_legacy():
    result = saved_result()
    candidate = result["joint_decision_by_ticker_expiry"]["NVDA:2026-12-31"]["diagnostic_candidate"]
    result["candidate_audit_rows"] = [{
        "ticker": "NVDA",
        "expiration": "2026-12-31",
        "strategy": "short_put",
        "conId": 123,
        "strike": 135,
        "open_interest_as_of": "2026-11-24T16:00:00-05:00",
        "open_interest_as_of_source": "inferred_previous_trading_day_close",
        "open_interest_as_of_status": "available",
        "open_interest_age_trading_days": 1,
        "open_interest_freshness": "fresh",
    }]
    result["snapshots"]["NVDA:2026-12-31"]["puts"][0]["open_interest_as_of_status"] = "unavailable"

    quote = _find_quote(result, "NVDA", "2026-12-31", candidate)

    assert quote["open_interest"] == 854
    assert quote["open_interest_as_of"] == "2026-11-24T16:00:00-05:00"
    assert quote["open_interest_as_of_source"] == "inferred_previous_trading_day_close"
    assert quote["open_interest_as_of_status"] == "available"
    assert quote["open_interest_age_trading_days"] == 1
    assert quote["open_interest_freshness"] == "fresh"
    assert "open_interest_provenance_conflicts" not in quote


def test_quote_enrichment_surfaces_oi_provenance_conflict_without_overwriting_snapshot():
    result = saved_result()
    candidate = result["joint_decision_by_ticker_expiry"]["NVDA:2026-12-31"]["diagnostic_candidate"]
    result["snapshots"]["NVDA:2026-12-31"]["puts"][0]["open_interest_as_of"] = "2026-11-25T16:00:00-05:00"
    result["candidate_audit_rows"] = [{
        "ticker": "NVDA",
        "expiration": "2026-12-31",
        "strategy": "short_put",
        "conId": 123,
        "strike": 135,
        "open_interest": 900,
        "open_interest_as_of": "2026-11-24T16:00:00-05:00",
    }]

    quote = _find_quote(result, "NVDA", "2026-12-31", candidate)

    assert quote["open_interest_as_of"] == "2026-11-25T16:00:00-05:00"
    assert quote["open_interest_provenance_conflicts"] == ["open_interest", "open_interest_as_of"]


def test_report_discloses_conflicting_oi_provenance_and_keeps_source_values():
    result = saved_result()
    candidate = result["joint_decision_by_ticker_expiry"]["NVDA:2026-12-31"]["diagnostic_candidate"]
    result["snapshots"]["NVDA:2026-12-31"]["puts"][0]["open_interest_as_of"] = "2026-11-25T16:00:00-05:00"
    result["candidate_audit_rows"] = [{
        "ticker": "NVDA",
        "expiration": "2026-12-31",
        "strategy": "short_put",
        "conId": 123,
        "strike": 135,
        "open_interest": 854,
        "open_interest_as_of": "2026-11-24T16:00:00-05:00",
    }]

    text = render_option_decision_report(result, ticker="NVDA")

    assert "保存 OI 欄位來源不一致（open_interest_as_of）" in text
    assert "2026-11-25T16:00:00-05:00" in text


def test_strategy_rank_detail_uses_the_same_candidate_oi_provenance():
    result = saved_result()
    result["candidate_audit_rows"] = [{
        "ticker": "NVDA",
        "expiration": "2026-12-31",
        "strategy": "short_put",
        "conId": 123,
        "strike": 135,
        "open_interest_as_of": "2026-11-24T16:00:00-05:00",
        "open_interest_as_of_source": "inferred_previous_trading_day_close",
    }]
    result["ranked"] = [{
        "ticker": "NVDA",
        "expiration": "2026-12-31",
        "strategy": "short_put",
        "conId": 123,
        "strike": 135,
        "strategy_rank": 1,
        "ranking_score": 50,
        "open_interest": 854,
        "volume": 169,
    }]

    text = render_option_decision_report(result, ticker="NVDA")

    assert "流動性：OI=854（2026-11-24T16:00:00-05:00（推算：上一交易日收市））；成交量=169" in text


def test_report_renders_oi_as_of_source_for_inferred_date():
    result = saved_result()
    result["candidate_audit_rows"] = [{
        "ticker": "NVDA",
        "expiration": "2026-12-31",
        "strategy": "short_put",
        "conId": 123,
        "strike": 135,
        "open_interest_as_of": "2026-11-24T16:00:00-05:00",
        "open_interest_as_of_source": "inferred_previous_trading_day_close",
    }]
    result["ranked"] = [{
        "ticker": "NVDA",
        "expiration": "2026-12-31",
        "strategy": "short_put",
        "conId": 123,
        "strike": 135,
        "strategy_rank": 1,
        "ranking_score": 50,
        "open_interest": 854,
        "volume": 169,
    }]

    text = render_option_decision_report(result, ticker="NVDA")

    assert "OI=854（2026-11-24T16:00:00-05:00（推算：上一交易日收市））" in text


def test_oi_date_does_not_claim_ibkr_as_of_provenance():
    text = _format_open_interest_as_of("2026-11-24T16:00:00-05:00", "ibkr_api")

    assert text == "2026-11-24T16:00:00-05:00（來源：ibkr_api）"


def test_oi_date_without_source_is_not_rendered_bare():
    text = _format_open_interest_as_of("2026-11-24T16:00:00-05:00")

    assert text == "2026-11-24T16:00:00-05:00（來源未提供）"


def test_rank_detail_displays_missing_oi_and_volume_as_unprovided_not_zero():
    result = saved_result()
    result["snapshots"]["NVDA:2026-12-31"]["puts"][0]["open_interest"] = None
    result["snapshots"]["NVDA:2026-12-31"]["puts"][0]["volume"] = None
    result["ranked"] = [{
        "ticker": "NVDA",
        "expiration": "2026-12-31",
        "strategy": "short_put",
        "conId": 123,
        "strike": 135,
        "strategy_rank": 1,
        "ranking_score": 50,
        "open_interest": None,
        "volume": None,
    }]

    text = render_option_decision_report(result, ticker="NVDA")

    assert "流動性：OI=未提供（日期未確認）；成交量=未提供" in text


def test_zero_probability_is_retained_but_out_of_range_probability_is_not_reinterpreted():
    result = saved_result()
    metrics = result["joint_decision_by_ticker_expiry"]["NVDA:2026-12-31"]["diagnostic_candidate"]["joint_metrics"]
    metrics["probability_of_profit_at_expiry"] = 0
    metrics["probability_of_touch_strike"] = 80.83
    text = render_option_decision_report(result, ticker="NVDA")
    assert "到期獲利機率 0.00%" in text
    assert "期間觸及行使價機率 未提供" in text
    assert "8083" not in text


def test_blocked_candidate_cannot_be_displayed_as_eligible_even_with_inconsistent_action():
    result = saved_result()
    decision = result["joint_decision_by_ticker_expiry"]["NVDA:2026-12-31"]
    decision.update(action="MODEL_PREFERENCE", eligible_count=1, selected_candidate=decision["diagnostic_candidate"])
    text = render_option_decision_report(result, ticker="NVDA")
    assert "結論：暫不建倉" in text
    assert "優先覆核合約" not in text


def test_valid_model_preference_is_preserved_without_claiming_validated_win_rate():
    result = saved_result()
    decision = result["joint_decision_by_ticker_expiry"]["NVDA:2026-12-31"]
    candidate = decision["diagnostic_candidate"]
    candidate["execution_gate"] = "pass"
    candidate["joint_metrics"]["selection_blockers"] = []
    decision.update(action="MODEL_PREFERENCE", eligible_count=1, selected_candidate=candidate)
    result.update(
        ibkr_session_stated_by_user="paper",
        ibkr_enabled=True,
        ibkr_context={
            "host": "127.0.0.1",
            "port": 4002,
            "client_id": 1403,
            "read_only": True,
            "connection": "connected",
        },
    )
    text = render_option_decision_report(result, ticker="NVDA")
    assert "優先覆核合約：賣出認沽" in text
    assert "仍須確認帳戶與成交條件" in text
    assert "不能當作已驗證勝率" in text


def test_itm_long_call_does_not_present_touch_as_a_future_profit_guarantee():
    result = saved_result()
    decision = result["joint_decision_by_ticker_expiry"]["NVDA:2026-12-31"]
    candidate = deepcopy(decision["diagnostic_candidate"])
    candidate.update(strategy="long_call", strike=100, contract_identity={"conId": 456})
    candidate["joint_metrics"].update(
        entry_debit_per_contract=5610, breakeven=156.10, max_loss_per_contract=5610,
        max_profit_per_contract=None, expected_value_per_contract=-248.8169,
        expected_return_on_max_loss=-.0443524, probability_of_touch_strike=1,
        probability_of_profit_at_expiry=.428095,
    )
    decision["strategy_summary"]["long_call"] = {"diagnostic_candidate": candidate}
    result["snapshots"]["NVDA:2026-12-31"]["calls"] = [{
        "conId": 456, "strike": 100, "stock_quote_context": {"price": 153.56},
    }]
    text = render_option_decision_report(result, ticker="NVDA")
    assert "支付權利金 5,610.00 美元／張" in text
    assert "最大盈利 理論無上限" in text
    assert "-248.82 美元／張" in text
    assert "100% 並不代表未來一定獲利" in text


def test_missing_model_does_not_promote_feature_scores_or_fill_technical_analysis():
    result = saved_result()
    result["joint_decision_by_ticker_expiry"] = {}
    text = render_option_decision_report(result, ticker="NVDA")
    assert "資料不足以完成四策略共同比較" in text
    assert "221.31" not in text and "99.00%" not in text
    assert "止盈／止損" in text


def test_other_ticker_or_expiry_cannot_supply_lowest_cost_for_this_group():
    result = saved_result()
    result["strategy_rankings"]["short_put"]["lowest_cost_candidate"] = {
        "ticker": "AAPL", "expiration": "2026-12-31", "strike": 1,
        "comparison_cost_per_contract": 100, "ranking_eligibility": "review_candidate",
        "execution_blocked": False,
    }
    text = render_option_decision_report(result, ticker="NVDA")
    assert "目前無法確認符合資料與執行要求的最低成本合約" in text
    assert "100.00 美元" not in text


def test_current_trading_context_is_integrated_without_turning_technical_score_into_probability():
    result = saved_result()
    result["evaluation_time"] = "2026-11-17T16:48:00+00:00"
    result["trading_context_by_ticker"] = {"NVDA": {
        "ticker": "NVDA", "evaluation_time": result["evaluation_time"],
        "technical": {"status": "available", "trend": "Bullish", "price": 153.56,
                      "rsi": 63.2, "macd": {"histogram": 1.2}, "price_basis": "observed_quote",
                      "missing_sma_periods": [200]},
        "daily": {"last_session": "2026-11-17", "source": "IBKR"},
        "levels": {"status": "available", "range_low": 140, "range_high": 165,
                   "nearest_support": 150, "nearest_resistance": 155},
        "intraday": {"vwap": 154, "opening_low": 152, "opening_high": 156,
                     "source": "IBKR", "last_bar": "2026-11-17T11:30:00-05:00",
                     "last_bar_closed_at": "2026-11-17T11:45:00-05:00"},
        "entry_exit": {"status": "conditional_observation", "direction": "Bullish",
                       "intraday_alignment": False, "bullish_trigger": 156,
                       "bullish_invalidation": 152, "option_exit_price_available": False},
        "earnings": {"status": "estimated", "date": "2026-11-25", "days_until": 8,
                     "time": "unknown", "source": "estimated", "officially_confirmed": False},
    }}
    text = render_option_decision_report(result, ticker="NVDA")
    assert "日線方向：偏多" in text
    assert "本交易日已完成 15 分鐘 K 線" in text
    assert "日內資料來源 IBKR；最新完整 K 線收線時間 2026-11-17 11:45 美東" in text
    assert "目前日內條件尚未與日線同向" in text
    assert "財報日期：2026-11-25（時間未確認；歷史推算，尚未確認；來源 歷史推算）" in text
    assert "缺少 200 期均線" in text
    assert "期權止盈／止損仍須按該合約即時報價" in text
    assert "不代表股價方向或獲利信心" in text
    assert "模型機率尚未經樣本外校準" in text


def test_report_states_the_joint_direction_gate_and_missing_news_context():
    result = saved_result()
    decision = result["joint_decision_by_ticker_expiry"]["NVDA:2026-12-31"]
    decision.update(
        direction_bias="bearish", direction_status="available",
        direction_context={"source": "daily_price_technical_only", "news_sentiment_included": False},
    )
    decision["diagnostic_candidate"]["joint_metrics"]["direction_assessment"] = "against"

    text = render_option_decision_report(result, ticker="NVDA")

    assert "共同決策方向評估：日線技術判讀偏空；只作候選排序背景，不調整模型機率。" in text
    assert "技術背景只納入日線價格資料，未納入公司新聞或消息情緒。" in text
    assert "direction: against（逆勢）" in text


def test_report_explains_underlying_snapshot_gate_and_candidate_count():
    result = saved_result()
    decision = result["joint_decision_by_ticker_expiry"]["NVDA:2026-12-31"]
    decision["underlying_price_basis"] = {"price": 154.515}
    result["candidate_execution_quality"] = {
        "candidate_count": 172,
        "blocker_counts": {"stock_and_option_model_underlying_are_different_snapshots": 172},
    }
    result["snapshots"]["NVDA:2026-12-31"]["puts"] = [{
        "conId": 123, "localSymbol": "NVDA  261231P00125000", "strike": 125,
        "underlying_price": 154.0229,
        "underlying_price_captured_at": "2026-11-18T14:47:16+00:00",
        "stock_quote_context": {
            "price": 154.515, "quote_observed_at": "2026-11-18T14:47:16+00:00",
        },
    }]
    candidate = decision["diagnostic_candidate"]
    candidate.update({
        "strategy": "short_put", "strike": 125,
        "contract_identity": {"conId": 123, "localSymbol": "NVDA  261231P00125000"},
    })
    decision["strategy_summary"]["short_put"]["diagnostic_candidate"] = candidate
    text = render_option_decision_report(result, ticker="NVDA")
    assert "154.52 美元" in text and "154.02 美元" in text
    assert "0.32%" in text and "0.25% 容許值" in text
    assert "正股與期權模型參照價未能通過時間及價格一致性檢查" in text
    assert "股票報價觀察時間 09:47:16 美東、期權模型值本機擷取時間 09:47:16 美東" in text
    assert "供應商原始時間戳未提供" in text
    assert "172/172 個策略候選觸發股票報價與期權模型正股價差異閘門" in text
    assert "時間接近或同為 IBKR 來源，均不足以裁定哪個價格正確" in text
    assert "此欄位缺少供應商原始時間戳" not in text


def test_report_explains_exchange_codes_are_quote_sources_not_execution_venues():
    result = saved_result()
    quote = result["snapshots"]["NVDA:2026-12-31"]["puts"][0]
    quote["bid_exchange_decoded"] = ["CBOE", "AMEX"]
    quote["ask_exchange_decoded"] = ["ISE"]

    text = render_option_decision_report(result, ticker="NVDA")

    assert "交易所欄位列出可能提供買賣報價的來源" in text
    assert "不代表未來成交場所，也不保證可成交" in text


def test_future_mismatched_or_unproven_context_is_not_rendered_as_current_analysis():
    result = saved_result()
    result["evaluation_time"] = "2026-11-17T16:48:00+00:00"
    result["trading_context_by_ticker"] = {"NVDA": {
        "ticker": "NVDA", "evaluation_time": "2026-11-18T16:48:00+00:00",
        "technical": {"status": "available", "trend": "Bullish"},
    }}
    text = render_option_decision_report(result, ticker="NVDA")
    assert "日線方向：偏多" not in text
    assert "缺少可用的完整日線" in text
