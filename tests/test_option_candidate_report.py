from output_layer.report_generator import (
    ReportGenerator,
    _report_generator_format_option_candidate_comparison,
)


def _candidate(strategy, strike, *, debit=None, credit=None, max_loss=200.0, unlimited=False):
    return {
        "strategy": strategy,
        "expiration": "2026-12-01",
        "strike": strike,
        "entry_cost_per_contract": debit,
        "credit_per_contract": credit,
        "max_profit_per_contract": 200.0,
        "max_loss_per_contract": None if unlimited else max_loss,
        "max_profit_is_unlimited": strategy == "long_call",
        "max_loss_is_unlimited": unlimited,
        "probability_of_profit_at_expiry": 0.58,
        "probability_of_touch_strike": 0.72,
        "probability_of_max_profit_at_expiry": 0.84 if strategy.startswith("short") else None,
        "expected_value_contractual_per_contract": 35.0,
        "execution_gate": "review_required",
        "execution_review_reasons": ["quote-condition evidence is unavailable"],
        "breakeven": 102.0,
        "assignment_capital_per_contract": 10000.0 if strategy == "short_put" else None,
        "assignment_gate": "review_required" if strategy.startswith("short") else "not_applicable",
        "assignment_gate_reasons": (
            ["short_call_coverage_unknown"] if strategy == "short_call"
            else ["short_put_assignment_capital_unknown"] if strategy == "short_put"
            else []
        ),
        "assignment_risk_level": "medium" if strategy.startswith("short") else "not_applicable",
        "assignment_adjusted_expected_value_per_contract": 18.0 if strategy.startswith("short") else None,
        "deliverable_status": "unknown" if strategy.startswith("short") else "not_applicable",
        "covered_status": "coverage_unknown" if strategy == "short_call" else "not_applicable",
        "assignment_capital_status": "unknown" if strategy == "short_put" else "not_applicable",
    }


def test_decision_summary_displays_four_strategy_comparison_and_probability_definitions(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    candidates = {
        "long_call": _candidate("long_call", 100.0, debit=220.0),
        "long_put": _candidate("long_put", 100.0, debit=210.0),
        "short_call": _candidate("short_call", 105.0, credit=180.0, unlimited=True),
        "short_put": _candidate("short_put", 95.0, credit=190.0, max_loss=9300.0),
    }
    comparison = {
        "status": "success",
        "scope": {
            "expiration_count": 2,
            "contract_candidate_count": 8,
            "scan_mode": "next_90_calendar_days",
            "transaction_costs_included": False,
        },
        "coverage": {
            "requested_expirations": ["2026-12-01", "2026-12-15"],
            "analyzed_expirations": ["2026-12-01"],
            "missing_expirations": ["2026-12-15"],
            "all_analyzed_expirations_have_full_strike_scope": True,
            "option_chain_quality_by_expiration": {
                f"2026-12-{day}": {
                    "quote_coverage_pct": 100.0,
                    "requested_contract_count": 40,
                    "failed_batch_count": 0,
                }
                for day in ("01", "08", "15", "22")
            },
        },
        "overall_preferred_candidate": candidates["long_call"],
        "strategy_summary": {
            key: {
                "candidate_count": 2,
                "executable_quote_count": 1,
                "best_risk_adjusted_candidate": value,
                "best_model_candidate": value,
                "lowest_debit_candidate": value if key.startswith("long") else None,
                "highest_credit_candidate": value if key.startswith("short") else None,
                "maximum_profit_candidate": None if key == "long_call" else value,
                "maximum_profit_probability_candidate": value if key.startswith("short") else None,
                "maximum_profit_is_unlimited": key == "long_call",
                "review_required_quote_count": 1,
            }
            for key, value in candidates.items()
        },
    }
    report_summary = {
        "option_candidate_comparison": comparison,
        "direction": "Neutral",
        "direction_confidence": "Low",
        "direction_reason": "No clear directional edge",
        "iv_environment": "NORMAL",
        "iv_recommendation": "Wait for a stronger signal",
        "data_quality_status": "sufficient",
        "data_quality_reasons": [],
        "recommended_strategy": "Observe / Wait",
        "strategy_reason": "No actionable edge",
        "analysis_governance": {},
        "recommended_strike": None,
        "risk_analysis": {},
        "trade_recommendation": "NO_TRADE",
        "trade_reason": "Wait",
        "final_trade_plan": {},
        "consistency_checks": {},
        "current_price": 100.0,
        "implied_volatility": 0.30,
        "reference_range_68": None,
        "trading_days_to_expiration": 21,
        "calendar_days_to_expiration": 30,
        "day_count_basis": "calendar_days",
    }
    generator._build_report_summary = lambda *_args, **_kwargs: report_summary

    text = generator._format_decision_summary("TEST", {}, {})

    assert "舊版未來 90 日掃描" in text
    assert "沒有排除少於 30 日的期限" in text
    assert "到期達最大盈利機率最高" in text
    assert "最低賣價成本" in text
    assert "最高買價權利金" in text
    assert "看漲買入的最大盈利無上限" in text
    assert "待確認原因" in text or "缺少報價狀態證據" in text
    assert "未扣券商佣金、稅項及額外滑價" in text

    for strategy in ("看漲買入", "看跌買入", "裸賣看漲", "賣出看跌"):
        assert strategy in text
    for untranslated in (
        "Long Call", "Long Put", "Short Call", "Short Put", "execution_gate",
        "Ask", "Bid", "and this comparator", "execution gate", "PASS", "WARN", "IBKR",
    ):
        assert untranslated not in text
    assert "?" not in text
    assert "assignment_gate" not in text
    assert "到期獲利機率 58.0%" in text
    assert "期間觸及行使價機率 72.0%" in text
    assert "模型機率未經歷史校準" in text
    assert "裸賣看漲的最大損失無上限" in text
    assert "缺少到期日行情：2026-12-15" in text
    assert "最低可執行賣價成本" not in text
    assert "觀察到最低賣價成本" in text
    assert "報價狀態：需人工覆核" in text
    assert "整體首選：沒有通過執行條件的候選" in text
    assert "最高買入" not in text
    assert "2026-12-22 合約行情覆蓋" in text


def test_no_best_candidate_reports_review_and_blocked_counts_without_overstating_failure(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    comparison = {
        "status": "success",
        "scope": {"expiration_count": 1, "contract_candidate_count": 2},
        "strategy_summary": {
            strategy: {
                "candidate_count": 2 if strategy == "long_call" else 0,
                "executable_quote_count": 0,
                "review_required_quote_count": 1 if strategy == "long_call" else 0,
                "best_risk_adjusted_candidate": None,
                "lowest_debit_candidate": None,
                "highest_credit_candidate": None,
                "maximum_profit_candidate": None,
                "maximum_profit_is_unlimited": False,
            }
            for strategy in ("long_call", "long_put", "short_call", "short_put")
        },
        "overall_preferred_candidate": None,
    }

    text = _report_generator_format_option_candidate_comparison(generator, comparison)

    assert "通過 0 個；待確認 1 個；其他 1 個受流動性或報價條件阻擋" in text
    assert "沒有通過流動性及雙邊報價門檻的合約" not in text
