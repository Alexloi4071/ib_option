from types import SimpleNamespace

from output_layer.report_generator import ReportGenerator


def test_summary_downgrades_confidence_when_provider_quality_is_critical(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    generator._get_direction_judgment = lambda calculation_results: (
        'Bullish',
        'High',
        'directional alignment is strong',
    )
    generator._get_iv_environment = lambda calculation_results: (
        'NORMAL',
        'volatility is acceptable',
    )
    generator._get_recommended_strike = lambda strategy, calculation_results: {
        'strike': 210.0,
        'score': 88.0,
        'reason': 'best liquidity',
        'total_analyzed': 20,
        'liquidity_score': 82.0,
    }
    generator._get_risk_analysis = lambda strategy, calculation_results, raw_data: None
    generator.consistency_checker.check_consistency = lambda calculation_results: SimpleNamespace(
        conflicts=[],
        consolidated_direction='Bullish',
        confidence='High',
        adopted_modules=[],
        adoption_reason='ok',
    )

    raw_data = {
        'current_price': 210.0,
        'implied_volatility': 35.0,
        'days_to_expiration': 30,
    }
    calculation_results = {
        'strategy_recommendations': [
            {
                'strategy_name': 'Long Call',
                'confidence': 'High',
                'reasoning': ['directional setup confirmed'],
            }
        ],
        'module18_historical_volatility': {
            'historical_iv_mode': 'local_observed_iv',
            'historical_iv_source': 'local_report_history_atm_iv',
            'iv_rank_details': {
                'mode': 'local_observed_iv',
                'source': 'local_report_history_atm_iv',
                'data_points_available': 10,
                'data_points_required': 200,
            },
        },
        'module20_fundamental_health': {
            'health_score': 80,
        },
        'module21_momentum_filter': {
            'momentum_score': 0.8,
        },
        'module26_long_option_analysis': {
            'long_call': {
                'recommendation': {
                    'action': 'BUY',
                    'confidence': 'HIGH',
                }
            }
        },
    }
    api_status = {
        'health_score': {'score': 55.0},
        'fallback_used': {
            'option_chain': ['Yahoo Finance'],
            'historical_data': ['local_report_history_atm_iv'],
        },
        'ibkr_enabled': True,
        'ibkr_connected': False,
    }

    summary = generator._build_report_summary(raw_data, calculation_results, api_status=api_status)

    assert summary['direction_confidence'] == 'Low'
    assert summary['trade_recommendation'] == 'NO_TRADE'
    assert summary['data_quality_status'] == 'critical'
    assert any('Option chain required fallback sources' in reason for reason in summary['data_quality_reasons'])

    text = generator._format_decision_summary('TSLA', raw_data, calculation_results, api_status=api_status)

    assert '數據品質: 關鍵風險' in text
    assert 'Provider/data quality is critical' in text


def test_summary_treats_supplemental_option_chain_fallback_as_limited_when_primary_is_ibkr(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    generator._get_direction_judgment = lambda calculation_results: (
        'Bullish',
        'High',
        'directional alignment is strong',
    )
    generator._get_iv_environment = lambda calculation_results: (
        'NORMAL',
        'volatility is acceptable',
    )
    generator._get_recommended_strike = lambda strategy, calculation_results: {
        'strike': 210.0,
        'score': 88.0,
        'reason': 'best liquidity',
        'total_analyzed': 20,
        'liquidity_score': 82.0,
    }
    generator._get_risk_analysis = lambda strategy, calculation_results, raw_data: None
    generator.consistency_checker.check_consistency = lambda calculation_results: SimpleNamespace(
        conflicts=[],
        consolidated_direction='Bullish',
        confidence='High',
        adopted_modules=[],
        adoption_reason='ok',
    )

    raw_data = {
        'current_price': 210.0,
        'implied_volatility': 35.0,
        'days_to_expiration': 30,
        'option_chain_source': 'ibkr_snapshot',
    }
    calculation_results = {
        'strategy_recommendations': [
            {
                'strategy_name': 'Long Call',
                'confidence': 'High',
                'reasoning': ['directional setup confirmed'],
            }
        ],
        'module18_historical_volatility': {
            'historical_iv_mode': 'local_observed_iv',
            'historical_iv_source': 'local_report_history_atm_iv',
            'iv_rank_details': {
                'mode': 'local_observed_iv',
                'source': 'local_report_history_atm_iv',
                'data_points_available': 10,
                'data_points_required': 200,
            },
        },
        'module20_fundamental_health': {
            'health_score': 80,
        },
        'module21_momentum_filter': {
            'momentum_score': 0.8,
        },
        'module26_long_option_analysis': {
            'long_call': {
                'recommendation': {
                    'action': 'BUY',
                    'confidence': 'HIGH',
                }
            }
        },
    }
    api_status = {
        'health_score': {'score': 90.0},
        'fallback_used': {
            'option_chain': ['yfinance'],
            'historical_data': ['local_report_history_atm_iv'],
        },
        'ibkr_enabled': True,
        'ibkr_connected': True,
    }

    summary = generator._build_report_summary(raw_data, calculation_results, api_status=api_status)

    assert summary['direction_confidence'] == 'High'
    assert summary['data_quality_status'] == 'limited'
    assert not any('Option chain required fallback sources' in reason for reason in summary['data_quality_reasons'])
    assert any('primary requested expiration remained on IBKR' in reason for reason in summary['data_quality_reasons'])


def test_summary_blocks_trade_when_ibkr_option_quotes_are_delayed(tmp_path):
    generator = ReportGenerator(output_dir=str(tmp_path))
    generator._get_direction_judgment = lambda calculation_results: (
        'Bullish',
        'High',
        'directional alignment is strong',
    )
    generator._get_iv_environment = lambda calculation_results: (
        'LOW',
        'long premium is acceptable',
    )
    generator._get_recommended_strike = lambda strategy, calculation_results: {
        'strike': 210.0,
        'score': 88.0,
        'reason': 'best liquidity',
    }
    generator._get_risk_analysis = lambda strategy, calculation_results, raw_data: None
    generator.consistency_checker.check_consistency = lambda calculation_results: SimpleNamespace(
        conflicts=[],
        consolidated_direction='Bullish',
        confidence='High',
        adopted_modules=[],
        adoption_reason='ok',
    )

    raw_data = {
        'current_price': 210.0,
        'implied_volatility': 25.0,
        'days_to_expiration': 30,
        'option_chain_source': 'ibkr_snapshot',
    }
    calculation_results = {
        'execution_quality_context': {
            'status': 'blocked',
            'option_data_status': 'delayed',
            'ibkr_market_data_type': 3,
            'blockers': ['IBKR option quotes are delayed/frozen, not suitable for live execution'],
        },
        'strategy_recommendations': [
            {
                'strategy_name': 'Long Call',
                'confidence': 'High',
                'reasoning': ['directional setup confirmed'],
            }
        ],
        'module20_fundamental_health': {
            'health_score': 80,
        },
        'module21_momentum_filter': {
            'momentum_score': 0.8,
        },
    }
    api_status = {
        'health_score': {'score': 95.0},
        'fallback_used': {},
        'ibkr_enabled': True,
        'ibkr_connected': True,
    }

    summary = generator._build_report_summary(raw_data, calculation_results, api_status=api_status)

    assert summary['data_quality_status'] == 'critical'
    assert summary['trade_recommendation'] == 'NO_TRADE'
    assert 'IBKR option data quality is delayed' in summary['trade_reason']
