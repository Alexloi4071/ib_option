from calculation_layer.module29_short_option_analysis import ShortOptionAnalyzer
from calculation_layer.book_rule_metadata import analysis_rule_context, registry_status, rules_for_strategy
from calculation_layer.strategy_recommendation import StrategyRecommendation, StrategyRecommender
from output_layer.report_generator import ReportGenerator


def test_book_rule_metadata_registry_is_static_and_book_corpus_optional(tmp_path):
    status = registry_status(tmp_path / "missing-book")
    short_put_rules = rules_for_strategy("Short Put")

    assert status["status"] == "available"
    assert status["runtime_book_access"] is False
    assert status["book_corpus_present"] is False
    assert any(rule["rule_id"] == "OPT_STRAT_001" for rule in short_put_rules)
    assert all(rule["confidence_effect"] for rule in short_put_rules)


def test_analysis_rule_context_is_static_and_groups_book_rules(tmp_path):
    context = analysis_rule_context(tmp_path / "missing-book")

    assert context["runtime_source"] == "static_rule_metadata"
    assert context["runtime_book_access"] is False
    assert context["book_corpus_present"] is False
    assert context["rule_count"] >= 10
    assert not any("Natenberg" in book for book in context["source_books_covered"])
    assert any("Natenberg" in book for book in context["source_books_declared"])
    assert any('Jay Kaeppel' in warning for warning in context['source_attribution_warnings'].values())
    assert any(
        group["category"] == "Volatility and expected move"
        and any(rule["rule_id"] == "OPT_EVENT_001" for rule in group["rules"])
        for group in context["active_rule_groups"]
    )
    assert "does not raise recommendation confidence" in context["confidence_policy"]
    assert any(
        item["book"].startswith("Options, Futures")
        and "OPT_PRICING_001" in item["rule_ids"]
        for item in context["book_coverage"]
    )
    assert any(
        item["book"].startswith("Python for Finance")
        and "OPT_NUMERIC_001" in item["rule_ids"]
        for item in context["book_coverage"]
    )
    assert any(
        item["book"].startswith("Option Pricing")
        and "OPT_EARLY_EXERCISE_001" in item["rule_ids"]
        for item in context["book_coverage"]
    )
    quote_rule = next(rule for rule in rules_for_strategy("Long Call") if rule["rule_id"] == "OPT_QUOTE_001")
    assert any(
        reference["url"] == "https://www.optionseducation.org/referencelibrary/faq/options-exercise"
        for reference in quote_rule["external_references"]
    )


def test_book_rule_metadata_formatter_displays_static_runtime_context(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    context = analysis_rule_context(tmp_path / "missing-book")

    text = generator._format_book_rule_metadata(context)

    assert "Book-Derived Rule Context" in text
    assert "Runtime source: static_rule_metadata" in text
    assert "Runtime book/PDF access: No" in text
    assert "Volatility and expected move" in text
    assert "OPT_EVENT_001" in text
    assert "Mapped rule IDs:" in text
    assert '書本來源待核實' in text
    assert 'Jay Kaeppel' in text
    assert "Options Industry Council - Options Exercise" in text
    assert "https://www.optionseducation.org/referencelibrary/faq/options-exercise" in text
    assert "Source attribution is not live market evidence" in text


def test_strategy_recommender_adds_short_put_when_bullish_high_iv_and_support_nearby():
    recommender = StrategyRecommender()

    recommendations = recommender.recommend(
        current_price=102.0,
        iv_rank=68.0,
        iv_percentile=75.0,
        iv_hv_ratio=1.34,
        support_level=100.0,
        resistance_level=112.0,
        trend='Up',
        valuation='Undervalued',
        days_to_expiry=52,
    )

    short_put = next(rec for rec in recommendations if rec.strategy_name == 'Short Put')

    assert short_put.trade_intent is not None
    assert short_put.thesis_type == 'bullish_accumulation_via_put_sale'
    assert any('接貨' in item for item in short_put.book_principles or [])
    assert 'OPT_STRAT_001' in (short_put.rule_source_ids or [])
    assert any(
        item['concept_id'] == 'short-put-accumulation-assignment'
        for item in short_put.rule_source_metadata or []
    )
    assert 'why_not_long_call' in (short_put.structure_comparison or {})


def test_short_option_analyzer_flags_assignment_risk_for_itm_short_call_near_expiry():
    analyzer = ShortOptionAnalyzer()

    result = analyzer.analyze_short_call(
        stock_price=110.0,
        strike_price=100.0,
        premium=10.05,
        days_to_expiration=5,
        delta=0.88,
        theta=-0.08,
        iv=32.0,
        margin_requirement=2500.0,
    )

    risk = result['risk_profile']['assignment_risk']

    assert risk['level'] == 'High'
    assert risk['intrinsic_value'] == 10.0
    assert risk['time_value'] <= 0.1


def test_strategy_formatter_displays_book_logic_sections(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))

    text = generator._format_strategy_recommendations(
        [
            {
                'strategy_name': 'Short Put',
                'direction': 'Bullish',
                'confidence': 'Medium',
                'reasoning': ['High IV and support nearby'],
                'trade_intent': '在高 IV 時等待條件式接貨',
                'book_principles': ['Short Put 的核心是收權利金等接貨'],
                'structure_comparison': {
                    'why_this': '股價回調時希望以折讓成本累積倉位',
                    'why_not_long_call': 'Long Call 更適合抓快速上衝',
                },
                'suggested_strike': 100.0,
            }
        ]
    )

    assert '\u4ea4\u6613\u610f\u5716\uff1a\u5728\u9ad8 IV \u6642\u7b49\u5f85\u689d\u4ef6\u5f0f\u63a5\u8ca8' in text
    assert '\u66f8\u672c\u908f\u8f2f\uff1a' in text
    assert '\u7d50\u69cb\u6bd4\u8f03\uff1a' in text


def test_strategy_formatter_displays_rule_source_metadata(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))

    text = generator._format_strategy_recommendations(
        [
            {
                'strategy_name': 'Short Put',
                'direction': 'Bullish',
                'confidence': 'Medium',
                'reasoning': ['High IV and support nearby'],
                'rule_source_ids': ['OPT_STRAT_001'],
                'rule_source_metadata': [
                    {
                        'rule_id': 'OPT_STRAT_001',
                        'concept_id': 'short-put-accumulation-assignment',
                        'title': 'Short put is an accumulation and assignment-risk trade',
                        'source_books': ['Options as a Strategic Investment - Lawrence G. McMillan'],
                    }
                ],
            }
        ]
    )

    assert '\u898f\u5247\u4f86\u6e90\uff1a' in text
    assert 'OPT_STRAT_001' in text
    assert 'Options as a Strategic Investment - Lawrence G. McMillan' in text


def test_bullish_structure_comparator_prefers_short_put_for_high_iv_accumulation():
    recommender = StrategyRecommender()

    comparison = recommender.compare_bullish_structures(
        current_price=102.0,
        iv_rank=68.0,
        iv_percentile=74.0,
        iv_hv_ratio=1.31,
        support_level=100.0,
        resistance_level=112.0,
        trend='Up',
        valuation='Undervalued',
        days_to_expiry=45,
        module22_results={
            'short_put': {
                'top_recommendations': [
                    {
                        'strike': 100.0,
                        'composite_score': 78.4,
                        'assignment_risk_level': 'Medium',
                        'assignment_penalty': 4.0,
                    }
                ]
            },
            'long_call': {
                'top_recommendations': [
                    {
                        'strike': 102.0,
                        'composite_score': 63.2,
                        'delta': 0.53,
                    }
                ]
            },
        },
    )

    assert comparison['status'] == 'available'
    assert comparison['thesis'] == 'bullish accumulation'
    assert comparison['preferred_structure'] == 'Short Put'
    assert 'Buy Stock' in comparison['why_not_other_structures']
    assert 'Long Call' in comparison['why_not_other_structures']


def test_bullish_structure_comparator_prefers_long_call_for_low_iv_upside():
    recommender = StrategyRecommender()

    comparison = recommender.compare_bullish_structures(
        current_price=102.0,
        iv_rank=22.0,
        iv_percentile=20.0,
        iv_hv_ratio=0.74,
        support_level=99.0,
        resistance_level=114.0,
        trend='Up',
        valuation='Fair',
        days_to_expiry=35,
        module22_results={
            'long_call': {
                'top_recommendations': [
                    {
                        'strike': 102.0,
                        'composite_score': 79.1,
                        'delta': 0.51,
                    }
                ]
            },
            'short_put': {
                'top_recommendations': [
                    {
                        'strike': 99.0,
                        'composite_score': 58.0,
                        'assignment_penalty': 1.0,
                    }
                ]
            },
        },
    )

    assert comparison['status'] == 'available'
    assert comparison['thesis'] == 'capital-efficient upside'
    assert comparison['preferred_structure'] == 'Long Call'
    assert 'Short Put' in comparison['why_not_other_structures']


def test_bullish_structure_comparator_falls_back_to_buy_stock_on_short_put_assignment_drag():
    recommender = StrategyRecommender()

    comparison = recommender.compare_bullish_structures(
        current_price=102.0,
        iv_rank=66.0,
        iv_percentile=71.0,
        iv_hv_ratio=1.29,
        support_level=100.0,
        resistance_level=110.0,
        trend='Sideways',
        valuation='Undervalued',
        days_to_expiry=18,
        module22_results={
            'short_put': {
                'top_recommendations': [
                    {
                        'strike': 100.0,
                        'composite_score': 76.0,
                        'assignment_risk_level': 'High',
                        'assignment_penalty': 11.5,
                    }
                ]
            }
        },
    )

    assert comparison['status'] == 'available'
    assert comparison['thesis'] == 'bullish accumulation'
    assert comparison['preferred_structure'] == 'Buy Stock'
    assert 'assignment' in comparison['preferred_reason'].lower()
    assert 'Short Put' in comparison['why_not_other_structures']


def test_bullish_structure_comparator_formatter_renders_a2_sections(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))

    text = generator._format_bullish_structure_comparator(
        {
            'status': 'available',
            'thesis': 'bullish accumulation',
            'preferred_structure': 'Short Put',
            'preferred_reason': 'High IV plus support favors premium-funded accumulation.',
            'why_not_other_structures': {
                'Buy Stock': 'Full capital is committed immediately.',
                'Long Call': 'High IV makes long premium expensive.',
            },
            'market_context': {
                'trend': 'Up',
                'valuation': 'Undervalued',
                'iv_regime': 'high',
                'iv_reason': 'IV Rank 68% is elevated',
                'near_support': True,
                'support_level': 100.0,
                'resistance_level': 112.0,
                'upside_room_pct': 9.8,
                'days_to_expiry': 45,
            },
            'structure_evidence': {
                'Buy Stock': {'entry_reference': 102.0},
                'Long Call': {'available': True, 'strike': 102.0, 'module22_score': 63.2, 'delta': 0.53},
                'Short Put': {
                    'available': True,
                    'strike': 100.0,
                    'module22_score': 78.4,
                    'assignment_risk_level': 'Medium',
                    'assignment_penalty': 4.0,
                },
            },
        },
        summary={
            'recommended_strategy': 'Observe / Wait',
            'trade_recommendation': 'NO_TRADE',
        },
    )

    assert '看漲策略結構比較' in text
    assert '市場判斷：看漲吸納' in text
    # H-04: under NO_TRADE, structure comparator must label preferred structure as diagnostic only.
    assert 'Preferred structure (diagnostic only - 暫不交易 / 未通過)：賣出看跌期權' in text
    assert '其他策略不優先的原因：' in text
    assert '參考策略結構：' in text
    assert '最終系統決策：觀望／等待；最終動作：暫不交易。' in text
    assert 'Bullish Structure Comparator' not in text
    assert 'Preferred structure:' not in text


def test_bearish_structure_comparator_prefers_bear_call_spread_for_high_iv_fade():
    recommender = StrategyRecommender()

    comparison = recommender.compare_bearish_structures(
        current_price=108.0,
        iv_rank=71.0,
        iv_percentile=76.0,
        iv_hv_ratio=1.33,
        support_level=98.0,
        resistance_level=110.0,
        trend='Down',
        valuation='Overvalued',
        days_to_expiry=34,
        module22_results={
            'short_call': {
                'top_recommendations': [
                    {
                        'strike': 110.0,
                        'composite_score': 81.2,
                        'delta': 0.27,
                        'assignment_risk_level': 'Medium',
                        'assignment_penalty': 3.0,
                    }
                ]
            },
            'long_put': {
                'top_recommendations': [
                    {
                        'strike': 108.0,
                        'composite_score': 60.1,
                        'delta': -0.49,
                    }
                ]
            },
        },
    )

    assert comparison['status'] == 'available'
    assert comparison['thesis'] == 'premium-funded bearish fade'
    assert comparison['preferred_structure'] == 'Bear Call Spread'
    assert 'Short Stock' in comparison['why_not_other_structures']
    assert 'Long Put' in comparison['why_not_other_structures']


def test_neutral_structure_comparator_prefers_calendar_for_low_iv_range():
    recommender = StrategyRecommender()

    comparison = recommender.compare_neutral_structures(
        current_price=100.0,
        iv_rank=24.0,
        iv_percentile=22.0,
        iv_hv_ratio=0.79,
        support_level=96.0,
        resistance_level=104.0,
        trend='Sideways',
        valuation='Fair',
        days_to_expiry=41,
        module22_results={
            'long_call': {
                'top_recommendations': [
                    {
                        'strike': 100.0,
                        'composite_score': 69.5,
                        'delta': 0.50,
                    }
                ]
            },
            'short_call': {
                'top_recommendations': [
                    {
                        'strike': 104.0,
                        'composite_score': 58.0,
                        'assignment_risk_level': 'Low',
                        'assignment_penalty': 1.2,
                    }
                ]
            },
            'short_put': {
                'top_recommendations': [
                    {
                        'strike': 96.0,
                        'composite_score': 57.5,
                        'assignment_risk_level': 'Low',
                        'assignment_penalty': 1.0,
                    }
                ]
            },
        },
    )

    assert comparison['status'] == 'available'
    assert comparison['thesis'] == 'neutral time-volatility spread'
    assert comparison['preferred_structure'] == 'Calendar Spread'
    assert 'Observe / Wait' in comparison['why_not_other_structures']
    assert 'Iron Condor' in comparison['why_not_other_structures']


def test_bearish_structure_comparator_formatter_renders_sections(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))

    text = generator._format_bearish_structure_comparator(
        {
            'status': 'available',
            'thesis': 'premium-funded bearish fade',
            'preferred_structure': 'Bear Call Spread',
            'preferred_reason': 'Rich IV and nearby resistance favor defined-risk call premium sale.',
            'why_not_other_structures': {
                'Short Stock': 'Risk stays open-ended.',
                'Long Put': 'High IV makes long premium expensive.',
            },
            'market_context': {
                'trend': 'Down',
                'valuation': 'Overvalued',
                'iv_regime': 'high',
                'iv_reason': 'IV Rank 71% is elevated',
                'near_resistance': True,
                'support_level': 98.0,
                'resistance_level': 110.0,
                'downside_room_pct': 9.26,
                'days_to_expiry': 34,
            },
            'structure_evidence': {
                'Short Stock': {'entry_reference': 108.0},
                'Long Put': {'available': True, 'strike': 108.0, 'module22_score': 60.1, 'delta': -0.49},
                'Bear Call Spread': {
                    'available': True,
                    'short_call_strike': 110.0,
                    'module22_score': 81.2,
                    'delta': 0.27,
                    'assignment_risk_level': 'Medium',
                    'assignment_penalty': 3.0,
                },
            },
        }
    )

    assert '看跌策略結構比較' in text
    assert '偏好策略結構：熊市看漲價差' in text
    assert '其他策略不優先的原因：' in text
    assert '熊市看漲價差 (可用)：賣出看漲期權 $110.00' in text


def test_neutral_structure_comparator_formatter_renders_sections(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))

    text = generator._format_neutral_structure_comparator(
        {
            'status': 'available',
            'thesis': 'neutral time-volatility spread',
            'preferred_structure': 'Calendar Spread',
            'preferred_reason': 'Cheap IV and a contained range favor a time spread.',
            'why_not_other_structures': {
                'Observe / Wait': 'It leaves cheap time-spread optionality unused.',
                'Iron Condor': 'IV is not rich enough to sell both sides.',
            },
            'market_context': {
                'trend': 'Sideways',
                'valuation': 'Fair',
                'iv_regime': 'low',
                'iv_reason': 'IV Rank 24% is depressed',
                'support_level': 96.0,
                'resistance_level': 104.0,
                'near_support': False,
                'near_resistance': False,
                'midpoint': 100.0,
                'distance_to_midpoint_pct': 0.0,
                'range_width_pct': 8.0,
                'days_to_expiry': 41,
            },
            'structure_evidence': {
                'Observe / Wait': {'entry_reference': 100.0, 'midpoint': 100.0},
                'Iron Condor': {
                    'available': True,
                    'short_put_strike': 96.0,
                    'short_call_strike': 104.0,
                    'short_put_score': 57.5,
                    'short_call_score': 58.0,
                    'assignment_risk_level': 'Low',
                    'assignment_penalty': 1.2,
                },
                'Calendar Spread': {
                    'available': True,
                    'pivot_strike': 100.0,
                    'module22_score': 69.5,
                    'reference_leg': 'call',
                },
            },
        }
    )

    assert '中性策略結構比較' in text
    assert '偏好策略結構：日曆價差' in text
    assert '區間中點：$100.00' in text
    assert '\u65e5\u66c6\u50f9\u5dee (\u53ef\u7528)\uff1a\u53c3\u8003\u884c\u4f7f\u50f9 $100.00' in text


def test_shareholder_structure_comparator_prefers_covered_call_for_rich_iv_hold(tmp_path):
    recommender = StrategyRecommender()

    comparison = recommender.compare_shareholder_structures(
        current_price=102.0,
        iv_rank=67.0,
        iv_percentile=73.0,
        iv_hv_ratio=1.28,
        support_level=98.0,
        resistance_level=108.0,
        trend='Up',
        valuation='Fair',
        days_to_expiry=32,
        shares_owned=200,
        share_cost_basis=94.0,
        module22_results={
            'short_call': {
                'top_recommendations': [
                    {
                        'strike': 108.0,
                        'composite_score': 79.4,
                        'delta': 0.24,
                        'assignment_risk_level': 'Medium',
                        'assignment_penalty': 3.2,
                    }
                ]
            }
        },
    )

    assert comparison['status'] == 'available'
    assert comparison['preferred_structure'] == 'Covered Call'
    assert comparison['structure_evidence']['Covered Call']['covered_contracts'] == 2
    assert 'Buy & Hold' in comparison['why_not_other_structures']


def test_strategy_recommender_adds_covered_call_when_shareholder_context_present():
    recommender = StrategyRecommender()

    recommendations = recommender.recommend(
        current_price=102.0,
        iv_rank=67.0,
        iv_percentile=73.0,
        iv_hv_ratio=1.28,
        support_level=98.0,
        resistance_level=108.0,
        trend='Up',
        valuation='Fair',
        days_to_expiry=32,
        module22_results={
            'short_call': {
                'top_recommendations': [
                    {
                        'strike': 108.0,
                        'composite_score': 79.4,
                        'delta': 0.24,
                        'assignment_risk_level': 'Medium',
                        'assignment_penalty': 3.2,
                    }
                ]
            }
        },
        shareholder_context={'shares_owned': 200, 'share_cost_basis': 94.0},
    )

    assert recommendations[0].strategy_name == 'Covered Call'
    assert recommendations[0].suggested_strike == 108.0
    assert any('caps upside' in item.lower() for item in recommendations[0].reasoning)


def test_strategy_recommender_execution_gate_blocks_poor_option_liquidity():
    recommender = StrategyRecommender()
    execution_context = recommender.build_execution_quality_context(
        module22_results={
            'long_call': {'top_recommendations': [{'liquidity_score': 28.0}]},
            'long_put': {'top_recommendations': [{'liquidity_score': 31.0}]},
        }
    )

    recommendations = recommender.recommend(
        current_price=100.0,
        iv_rank=22.0,
        iv_percentile=20.0,
        iv_hv_ratio=0.75,
        support_level=96.0,
        resistance_level=112.0,
        trend='Up',
        valuation='Fair',
        days_to_expiry=35,
        execution_quality_context=execution_context,
    )

    assert execution_context['status'] == 'blocked'
    assert recommendations[0].strategy_name == 'Observe / Wait'
    assert recommendations[0].execution_gate_status == 'fallback'
    blocked = [item for item in recommendations if item.strategy_name == 'Long Call'][0]
    assert blocked.execution_gate_status == 'blocked'
    assert blocked.confidence == 'Low'
    assert any('Poor option liquidity' in reason for reason in blocked.execution_gate_reasons)


def test_observe_wait_is_not_reported_as_execution_gate_passed():
    recommender = StrategyRecommender()
    recommendation = StrategyRecommendation(
        strategy_name='Observe / Wait',
        direction='Neutral',
        confidence='Low',
        reasoning=['No immediate setup'],
        key_levels={},
    )

    result = recommender._apply_execution_quality_gates(
        [recommendation],
        {
            'status': 'blocked',
            'option_data_status': 'critical',
            'option_liquidity_status': 'poor',
            'blockers': ['bad quotes'],
        },
    )

    assert result[0].execution_gate_status == 'not_applicable'
    assert 'non-trade waiting plan' in result[0].execution_gate_reasons[0]


def test_strategy_recommender_blocks_delayed_ibkr_option_quotes():
    recommender = StrategyRecommender()
    execution_context = recommender.build_execution_quality_context(
        module22_results={
            'execution_mode': 'live_ready',
            'coverage_audit': {
                'ibkr_market_data': {
                    'market_data_type': 3,
                    'is_delayed': True,
                    'bad_quote_rate_pct': 0.0,
                    'wide_spread_rate_pct': 0.0,
                    'mark_only_rate_pct': 0.0,
                }
            },
            'long_call': {'top_recommendations': [{'liquidity_score': 82.0}]},
        }
    )

    recommendations = recommender.recommend(
        current_price=100.0,
        iv_rank=22.0,
        iv_percentile=20.0,
        iv_hv_ratio=0.75,
        support_level=96.0,
        resistance_level=112.0,
        trend='Up',
        valuation='Fair',
        days_to_expiry=35,
        execution_quality_context=execution_context,
    )

    assert execution_context['status'] == 'blocked'
    assert execution_context['option_data_status'] == 'delayed'
    assert recommendations[0].strategy_name == 'Observe / Wait'
    blocked = [item for item in recommendations if item.strategy_name == 'Long Call'][0]
    assert blocked.execution_gate_status == 'blocked'
    assert any('IBKR option data quality is delayed' in reason for reason in blocked.execution_gate_reasons)


def test_strategy_recommender_execution_gate_demotes_bearish_squeeze_risk():
    recommender = StrategyRecommender()
    execution_context = recommender.build_execution_quality_context(
        short_interest={
            'short_squeeze_potential': True,
            'squeeze_score': 88.0,
            'shortable_difficulty': 'hard',
        }
    )

    recommendations = recommender.recommend(
        current_price=108.0,
        iv_rank=70.0,
        iv_percentile=75.0,
        iv_hv_ratio=1.3,
        support_level=96.0,
        resistance_level=110.0,
        trend='Down',
        valuation='Overvalued',
        days_to_expiry=32,
        execution_quality_context=execution_context,
    )

    assert execution_context['squeeze_risk'] == 'high'
    bearish = [item for item in recommendations if item.strategy_name == 'Bear Call Spread'][0]
    assert bearish.execution_gate_status == 'degraded'
    assert bearish.confidence == 'Medium'
    assert any('squeeze' in reason.lower() for reason in bearish.execution_gate_reasons)


def test_strategy_formatter_displays_execution_quality_gate(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))

    text = generator._format_strategy_recommendations(
        [
            {
                'strategy_name': 'Long Call',
                'direction': 'Bullish',
                'confidence': 'Low',
                'reasoning': ['Low IV but fills are poor'],
                'execution_gate_status': 'blocked',
                'execution_gate_reasons': [
                    'Poor option liquidity blocks option structures that require reliable fills'
                ],
                'execution_quality_context': {
                    'option_liquidity_status': 'poor',
                    'squeeze_risk': 'low',
                    'short_term_liquidity_status': 'healthy',
                },
            }
        ]
    )

    assert '執行品質閘門：未通過' in text
    assert '\u57f7\u884c\u54c1\u8cea\u6458\u8981\uff1a\u671f\u6b0a\u6d41\u52d5\u6027\uff1d\u504f\u4f4e' in text
    assert '\u671f\u6b0a\u6d41\u52d5\u6027\u4e0d\u8db3' in text


def test_shareholder_structure_comparator_formatter_renders_sections(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))

    text = generator._format_shareholder_structure_comparator(
        {
            'status': 'available',
            'thesis': 'yield-enhanced hold',
            'preferred_structure': 'Covered Call',
            'preferred_reason': 'Rich IV and defined upside favor monetizing the held shares.',
            'why_not_other_structures': {
                'Buy & Hold': 'It leaves the call premium unmonetized.',
            },
            'market_context': {
                'shares_owned': 200,
                'covered_contracts': 2,
                'uncovered_shares': 0,
                'share_cost_basis': 94.0,
                'trend': 'Up',
                'valuation': 'Fair',
                'iv_regime': 'high',
                'iv_reason': 'IV Rank 67% is elevated',
                'resistance_level': 108.0,
                'near_resistance': False,
                'upside_room_pct': 5.88,
            },
            'structure_evidence': {
                'Buy & Hold': {
                    'entry_reference': 102.0,
                    'shares_owned': 200,
                    'share_cost_basis': 94.0,
                },
                'Covered Call': {
                    'available': True,
                    'strike': 108.0,
                    'module22_score': 79.4,
                    'delta': 0.24,
                    'assignment_risk_level': 'Medium',
                    'assignment_penalty': 3.2,
                    'call_away_pct': 5.88,
                    'covered_contracts': 2,
                },
            },
        }
    )

    assert '股東持倉策略結構比較' in text
    assert '偏好策略結構：備兌認購期權' in text
    assert '持股數量：200' in text
    assert '備兌認購期權 (可用)：行使價 $108.00' in text
