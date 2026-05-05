from calculation_layer.module29_short_option_analysis import ShortOptionAnalyzer
from calculation_layer.strategy_recommendation import StrategyRecommender
from output_layer.report_generator import ReportGenerator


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

    assert '交易意圖: 在高 IV 時等待條件式接貨' in text
    assert '書本邏輯:' in text
    assert '結構比較:' in text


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
        }
    )

    assert 'Bullish Structure Comparator' in text
    assert 'Thesis: bullish accumulation' in text
    assert 'Preferred structure: Short Put' in text
    assert 'Why not the other two:' in text
    assert 'Reference structures:' in text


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

    assert 'Shareholder Structure Comparator' in text
    assert 'Preferred structure: Covered Call' in text
    assert 'Shares owned: 200' in text
    assert 'Covered Call (available): strike $108.00' in text
