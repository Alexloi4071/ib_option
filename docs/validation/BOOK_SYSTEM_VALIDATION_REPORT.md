# Book-System Validation Report

Schema: `recommendation_validation_v1`
Status: `insufficient_labeled_samples`
Sample: `current_output_snapshots`

## Sample

- Total records: 162
- Labeled records: 0
- Unlabeled records: 162
- Tickers: AAPL, GOOGL, MSFT, NVDA, QQQ, TEST
- Date range: 2026-05-26T18:40:34.291574 -> 2026-05-28T12:32:52.228712

## Metrics

- strategy_precision: unavailable, n=0
- strike_ranking_hit_rate: unavailable, n=0
- expiry_choice_quality: unavailable, n=0
- ev_rank_correlation: insufficient_samples, n=0
- event_window_forecast_error: unavailable, n=0
- execution_quality_false_positive_control: unavailable, n=0
- calibrated_confidence_quality: unavailable, n=0

## Improvement Summary

- overall: insufficient labeled sample
- calibration: unknown
- execution_quality: unknown
- ev_ranking: unknown

## Regressions

- None detected from available labeled records.

## Unknowns

- strategy_precision is unavailable; more labeled records or outcome fields are required.
- strike_ranking_hit_rate is unavailable; more labeled records or outcome fields are required.
- expiry_choice_quality is unavailable; more labeled records or outcome fields are required.
- ev_rank_correlation is insufficient_samples; more labeled records or outcome fields are required.
- event_window_forecast_error is unavailable; more labeled records or outcome fields are required.
- execution_quality_false_positive_control is unavailable; more labeled records or outcome fields are required.
- calibrated_confidence_quality is unavailable; more labeled records or outcome fields are required.
- Overall validation sample is below the required labeled-record threshold.

## Limitations

- This report compares measurable snapshot features and labels. It cannot replay code from an older commit unless old-engine records are supplied.
- Live IBKR paper runs can verify data plumbing, but improvement claims require labeled historical outcomes.
