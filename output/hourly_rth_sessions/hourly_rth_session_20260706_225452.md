# Hourly RTH Scan Session - 20260706_225452

- Started: 2026-07-06T22:54:52.295817
- Finished: 2026-07-06T22:54:52.622217
- Tickers: MSFT, META, QQQ
- Expiration: `2026-07-31`
- Dry run: True

## Events

- 2026-07-06T22:54:52.615642 `scan`
  - Run: 1
  - Return code: 0
  - Last output: `D:\anaconda3\python.exe scripts/run_long_call_scan.py --tickers MSFT META QQQ --expiration 2026-07-31 --output-dir output/long_call_scans --paper --use-ibkr`
- 2026-07-06T22:54:52.615663 `quote_replay_dry_run`
  - Ticker: MSFT
  - Run: 1
  - Return code: 0
  - Last output: `D:\anaconda3\python.exe scripts/label_recommendation_outcomes.py --output-dir output --ticker MSFT --auto-option-quote-replay --horizon-days 3 --exit-after-days 0 --limit 20`
- 2026-07-06T22:54:52.615674 `quote_replay_dry_run`
  - Ticker: META
  - Run: 1
  - Return code: 0
  - Last output: `D:\anaconda3\python.exe scripts/label_recommendation_outcomes.py --output-dir output --ticker META --auto-option-quote-replay --horizon-days 3 --exit-after-days 0 --limit 20`
- 2026-07-06T22:54:52.615696 `quote_replay_dry_run`
  - Ticker: QQQ
  - Run: 1
  - Return code: 0
  - Last output: `D:\anaconda3\python.exe scripts/label_recommendation_outcomes.py --output-dir output --ticker QQQ --auto-option-quote-replay --horizon-days 3 --exit-after-days 0 --limit 20`
- 2026-07-06T22:54:52.622207 `validation_report`
  - Return code: 0
  - Last output: `D:\anaconda3\python.exe scripts/validate_recommendation_improvement.py --output-dir output`
