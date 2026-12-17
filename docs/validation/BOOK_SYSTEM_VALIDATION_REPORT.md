# Book-System Validation Report

> Historical bootstrap report. `strategy_precision=0.944444` comes from 36
> `auto_underlying` target labels. It measures underlying-price label precision,
> not option-contract P/L or trading win rate. These labels do not replay option
> quotes, spreads, fills, slippage, assignment, or multi-leg payoffs.

Schema: `recommendation_validation_v1`
Status: `available`
Sample: `current_output_snapshots`

## Sample

- Total records: 796
- Labeled records: 795
- Target-labeled records: 36
- Unlabeled records: 1
- Tickers: AAPL, ABBV, AMD, AVGO, GOOGL, GPRO, INTC, META, METU, MSFT, NFLX, NVDA, PLTR, QQQ, SQQQ, SVIX, TEST, TQQQ, VZ
- Date range: 2026-04-19T10:45:01.709059 -> 2026-06-09T14:11:58.027077

## Label Quality

- Status: bootstrap
- Methods: auto_underlying=36, auto_underlying_no_trade=759
- Target methods: auto_underlying=36
- Warning count: 3

## Metrics

- strategy_precision: available, value=0.944444, n=36
- strike_ranking_hit_rate: available, value=0.966667, n=30
- expiry_choice_quality: unavailable, n=0
- ev_rank_correlation: insufficient_samples, n=2
- event_window_forecast_error: unavailable, n=0
- execution_quality_false_positive_control: unavailable, n=0
- calibrated_confidence_quality: available, raw_brier=0.192011, calibrated_brier=0.049708, improvement=0.142303

## Improvement Summary

- overall: measurable_bootstrap
- calibration: improved_on_bootstrap_labels
- execution_quality: unknown
- ev_ranking: unknown

## Regressions

- None detected from available labeled records.

## Unknowns

- expiry_choice_quality is unavailable; more labeled records or outcome fields are required.
- ev_rank_correlation is insufficient_samples; more labeled records or outcome fields are required.
- event_window_forecast_error is unavailable; more labeled records or outcome fields are required.
- execution_quality_false_positive_control is unavailable; more labeled records or outcome fields are required.
- Target-labeled sample is below the practical 50-record threshold; treat metrics as workflow/bootstrap checks.
- Target-labeled sample is below 200 records; calibration buckets remain rough guidance.
- All validation targets use underlying-price labels only; option quotes, spreads, fills, slippage, assignment, and multi-leg payoff are not replayed.

## Limitations

- This report compares measurable snapshot features and labels. It cannot replay code from an older commit unless old-engine records are supplied.
- Live IBKR paper runs can verify data plumbing, but improvement claims require labeled historical outcomes.
