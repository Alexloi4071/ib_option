# Cross-Ticker Ranking (Read-Only)

- Generated: 2026-10-26T22:27:08.554923
- Status: completed
- Tickers: AAPL, MSFT, SKYH
- Expiry requests: 3
- Snapshot successes: 3
- Candidate rows: 444
- Ranked rows: 20
- Ranking method: quality_diagnostic_only
- Expected-value coverage: 0/444
- Execution blocked: True

## IBKR Context

- Market data: {'data_type': 'Live', 'code': 1, 'is_rth': True, 'timestamp': '2026-10-26T14:27:44.428337+00:00'}
- Underlying prices: {'AAPL': 345.29, 'MSFT': 527.02, 'SKYH': 9.51}

## Ranked Rows

1. `MSFT` `2026-11-20` `long_call` score=9.032 source=ibkr_snapshot eligibility=diagnostic_only
2. `MSFT` `2026-11-20` `short_call` score=9.032 source=ibkr_snapshot eligibility=diagnostic_only
3. `MSFT` `2026-11-20` `long_call` score=8.9312 source=ibkr_snapshot eligibility=diagnostic_only
4. `MSFT` `2026-11-20` `short_call` score=8.9312 source=ibkr_snapshot eligibility=diagnostic_only
5. `AAPL` `2026-11-20` `short_call` score=8.6415 source=ibkr_snapshot eligibility=diagnostic_only
6. `AAPL` `2026-11-20` `long_call` score=8.6415 source=ibkr_snapshot eligibility=diagnostic_only
7. `AAPL` `2026-11-20` `short_call` score=8.2249 source=ibkr_snapshot eligibility=diagnostic_only
8. `AAPL` `2026-11-20` `long_call` score=8.2249 source=ibkr_snapshot eligibility=diagnostic_only
9. `MSFT` `2026-11-20` `short_put` score=8.0952 source=ibkr_snapshot eligibility=diagnostic_only
10. `MSFT` `2026-11-20` `long_put` score=8.0952 source=ibkr_snapshot eligibility=diagnostic_only
11. `MSFT` `2026-11-20` `short_put` score=7.9198 source=ibkr_snapshot eligibility=diagnostic_only
12. `AAPL` `2026-11-20` `long_put` score=6.995 source=ibkr_snapshot eligibility=diagnostic_only
13. `AAPL` `2026-11-20` `short_put` score=6.995 source=ibkr_snapshot eligibility=diagnostic_only
14. `AAPL` `2026-11-20` `long_put` score=6.8912 source=ibkr_snapshot eligibility=diagnostic_only
15. `SKYH` `2026-11-20` `long_put` score=-86.7742 source=ibkr_snapshot eligibility=diagnostic_only
16. `SKYH` `2026-11-20` `short_put` score=-86.7742 source=ibkr_snapshot eligibility=diagnostic_only
17. `SKYH` `2026-11-20` `long_call` score=-95.0 source=ibkr_snapshot eligibility=diagnostic_only
18. `SKYH` `2026-11-20` `short_call` score=-95.0 source=ibkr_snapshot eligibility=diagnostic_only
19. `SKYH` `2026-11-20` `long_put` score=-95.0 source=ibkr_snapshot eligibility=diagnostic_only
20. `SKYH` `2026-11-20` `short_put` score=-95.0 source=ibkr_snapshot eligibility=diagnostic_only

## Candidate Coverage

- Tickers represented: 3
- `AAPL`: 180 candidates; expiries=2026-11-20; strategies={'long_call': 45, 'short_call': 45, 'long_put': 45, 'short_put': 45}
- `MSFT`: 248 candidates; expiries=2026-11-20; strategies={'long_call': 62, 'short_call': 62, 'long_put': 62, 'short_put': 62}
- `SKYH`: 16 candidates; expiries=2026-11-20; strategies={'long_call': 4, 'short_call': 4, 'long_put': 4, 'short_put': 4}

## Market Data Quality By Key

- `AAPL:2026-11-20`: type=1; Greeks=100.0%; IV=100.0%; two_sided=90; liquidity_ticks=90
- `MSFT:2026-11-20`: type=1; Greeks=87.9%; IV=87.9%; two_sided=119; liquidity_ticks=114
- `SKYH:2026-11-20`: type=1; Greeks=100.0%; IV=100.0%; two_sided=5; liquidity_ticks=8
