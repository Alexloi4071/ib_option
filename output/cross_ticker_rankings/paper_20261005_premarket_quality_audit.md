# Cross-Ticker Ranking (Read-Only)

- Generated: 2026-10-05T19:38:13.047704
- Status: completed
- Tickers: AAPL, MSFT
- Expiry requests: 4
- Snapshot successes: 4
- Candidate rows: 688
- Ranked rows: 20
- Ranking method: quality_diagnostic_only
- Expected-value coverage: 0/688
- Execution blocked: True

## IBKR Context

- Market data: {'data_type': 'Frozen', 'code': 2, 'is_rth': False, 'timestamp': '2026-10-05T11:39:08.619300+00:00'}
- Underlying prices: {'AAPL': 332.825, 'MSFT': 519.62}

## Ranked Rows

1. `MSFT` `2026-12-18` `long_put` score=3.0 source=ibkr_snapshot eligibility=diagnostic_only
2. `MSFT` `2026-12-18` `short_put` score=3.0 source=ibkr_snapshot eligibility=diagnostic_only
3. `MSFT` `2026-12-18` `long_put` score=3.0 source=ibkr_snapshot eligibility=diagnostic_only
4. `MSFT` `2026-12-18` `short_put` score=3.0 source=ibkr_snapshot eligibility=diagnostic_only
5. `AAPL` `2026-11-20` `long_call` score=1.4356 source=ibkr_snapshot eligibility=diagnostic_only
6. `AAPL` `2026-11-20` `short_call` score=1.4356 source=ibkr_snapshot eligibility=diagnostic_only
7. `AAPL` `2026-12-18` `long_call` score=1.4252 source=ibkr_snapshot eligibility=diagnostic_only
8. `AAPL` `2026-12-18` `short_call` score=1.4252 source=ibkr_snapshot eligibility=diagnostic_only
9. `AAPL` `2026-11-20` `long_call` score=1.1454 source=ibkr_snapshot eligibility=diagnostic_only
10. `AAPL` `2026-11-20` `short_call` score=1.1454 source=ibkr_snapshot eligibility=diagnostic_only
11. `MSFT` `2026-11-20` `long_put` score=0.7449 source=ibkr_snapshot eligibility=diagnostic_only
12. `MSFT` `2026-11-20` `short_put` score=0.7449 source=ibkr_snapshot eligibility=diagnostic_only
13. `MSFT` `2026-11-20` `long_call` score=0.7295 source=ibkr_snapshot eligibility=diagnostic_only
14. `MSFT` `2026-11-20` `short_call` score=0.7295 source=ibkr_snapshot eligibility=diagnostic_only
15. `MSFT` `2026-12-18` `long_call` score=0.6657 source=ibkr_snapshot eligibility=diagnostic_only
16. `MSFT` `2026-12-18` `short_call` score=0.6657 source=ibkr_snapshot eligibility=diagnostic_only
17. `AAPL` `2026-11-20` `long_put` score=0.6391 source=ibkr_snapshot eligibility=diagnostic_only
18. `AAPL` `2026-11-20` `short_put` score=0.6391 source=ibkr_snapshot eligibility=diagnostic_only
19. `AAPL` `2026-12-18` `long_put` score=0.5806 source=ibkr_snapshot eligibility=diagnostic_only
20. `AAPL` `2026-12-18` `short_put` score=0.5806 source=ibkr_snapshot eligibility=diagnostic_only

## Candidate Coverage

- Tickers represented: 2
- `AAPL`: 272 candidates; expiries=2026-11-20, 2026-12-18; strategies={'long_call': 68, 'short_call': 68, 'long_put': 68, 'short_put': 68}
- `MSFT`: 416 candidates; expiries=2026-11-20, 2026-12-18; strategies={'long_call': 104, 'short_call': 104, 'long_put': 104, 'short_put': 104}
