# Hourly RTH Scan Session - 20260706_224929

- Started: 2026-07-06T22:49:29.351887
- Finished: 2026-07-06T22:49:29.353281
- Tickers: MSFT, META, QQQ
- Expiration: `2026-07-31`
- Dry run: True

## Events

- 2026-07-06T22:49:29.351957 `scan`
  - Run: 1
  - Return code: 0
  - Last output: `D:\anaconda3\python.exe scripts/run_long_call_scan.py --tickers MSFT META QQQ --expiration 2026-07-31 --output-dir output/long_call_scans --paper --use-ibkr`
- 2026-07-06T22:49:29.353266 `validation_report`
  - Return code: 0
  - Last output: `D:\anaconda3\python.exe scripts/validate_recommendation_improvement.py --output-dir output`
