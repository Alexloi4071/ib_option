from output_layer.report_generator import ReportGenerator


def test_strike_selection_report_separates_reference_decision_and_market_context(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))

    text = generator._format_strike_selection(
        {
            'strike_price': 685.0,
            'current_price': 684.67,
            'difference': -0.33,
            'moneyness': 'ATM（平價）',
            'note': '選擇最接近當前股價的參考行使價',
        },
        {
            'strategy_recommendations': [
                {
                    'strategy_name': 'Long Call',
                    'suggested_strike': 675.0,
                }
            ],
            'module22_optimal_strike': {
                'execution_mode': 'frozen_provisional',
                'session_type': 'premarket',
                'long_call': {
                    'top_recommendations': [
                        {
                            'strike': 675.0,
                            'composite_score': 81.71,
                            'reason': '🔥 [smart_money] Large premium flow、流動性優秀、Delta 接近 ATM',
                        },
                        {
                            'strike': 700.0,
                            'composite_score': 81.28,
                        },
                    ]
                }
            },
            'canonical_option_context': {
                'long_call': {
                    'selection_source': 'module22_best_strike',
                    'module22_score': 81.71,
                    'module22_reason': '🔥 [smart_money] Large premium flow、流動性優秀、Delta 接近 ATM',
                }
            },
            'module30_unusual_activity': {
                'calls': [
                    {
                        'strike': 660.0,
                        'signal_type': 'smart_money',
                        'metrics': {'volume': 41, 'open_interest': 363},
                    },
                    {
                        'strike': 672.5,
                        'signal_type': 'smart_money',
                        'metrics': {'volume': 407, 'open_interest': 22},
                    },
                ]
            },
            'module31_advanced_metrics': {
                'session_type': 'premarket',
                'execution_mode': 'frozen_provisional',
                'put_call_ratio': {
                    'sentiment': '偏多',
                    'sentiment_basis': 'open_interest',
                },
                'max_pain': {
                    'status': 'available',
                    'max_pain_strike': 660.0,
                },
                'gamma_exposure': {
                    'net_gex': 1216341,
                },
            },
        },
    )

    assert '通用參考行使價（非最終交易建議）' in text
    assert 'A. 最終交易決策（Strategy Recommendation / Module 22）' in text
    assert '無最終策略建議資料' in text
    assert '建議行使價: $675.00' not in text
    assert '策略: Long Call' not in text
    assert '行使價來源: module22_best_strike' not in text
    assert 'Runner-up: $700.00 (81.3/100)' not in text
    assert 'B. 異動觀察（Module 30）' in text
    assert 'Call / Put（僅供觀察）' in text
    assert 'Call $672.50: smart_money (Vol: 407, OI: 22)' in text
    assert 'C. 市場結構參考（Module 31）' in text
    assert '結構信號等級: 僅供參考（premarket）' in text
    assert 'PCR 情緒: 偏多（基礎: open_interest）' in text
    assert 'PCR 提醒: 非主交易時段情緒信號不可單獨用作下單依據' in text
    assert 'Max Pain: $660.00' in text
    assert 'Max Pain 提醒: 可能受凍結 OI / 成交量影響' in text
    assert '淨 GEX: $1216341' in text
