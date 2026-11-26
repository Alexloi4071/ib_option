# Cross-Ticker Ranking (Read-Only)

- Generated: 2026-10-21T23:52:53.339372
- Status: completed
- Tickers: AAPL, MSFT
- Expiry requests: 4
- Snapshot successes: 4
- Candidate rows: 792
- Ranked rows: 20
- Ranking method: quality_diagnostic_only
- Expected-value coverage: 582/792
- Execution blocked: True

## IBKR Context

- Market data: {'data_type': 'Live', 'code': 1, 'is_rth': True, 'timestamp': '2026-10-21T15:54:09.395447+00:00'}
- Underlying prices: {'AAPL': 344.39, 'MSFT': 532.05}

## Ranked Rows

1. `MSFT` `2026-12-18` `short_call` score=4407.7828 source=ibkr_snapshot eligibility=review_candidate
2. `MSFT` `2026-12-18` `long_call` score=4355.6528 source=ibkr_snapshot eligibility=review_candidate
3. `MSFT` `2026-12-18` `long_call` score=4233.5358 source=ibkr_snapshot eligibility=review_candidate
4. `MSFT` `2026-11-20` `long_call` score=3839.4383 source=ibkr_snapshot eligibility=review_candidate
5. `MSFT` `2026-11-20` `short_call` score=3765.4883 source=ibkr_snapshot eligibility=review_candidate
6. `MSFT` `2026-12-18` `long_put` score=3143.964 source=ibkr_snapshot eligibility=review_candidate
7. `MSFT` `2026-12-18` `long_put` score=3134.7009 source=ibkr_snapshot eligibility=review_candidate
8. `MSFT` `2026-12-18` `short_put` score=3121.794 source=ibkr_snapshot eligibility=review_candidate
9. `AAPL` `2026-12-18` `short_call` score=2676.8172 source=ibkr_snapshot eligibility=review_candidate
10. `MSFT` `2026-11-20` `short_put` score=2627.9961 source=ibkr_snapshot eligibility=review_candidate
11. `AAPL` `2026-12-18` `long_call` score=2555.7972 source=ibkr_snapshot eligibility=review_candidate
12. `MSFT` `2026-11-20` `long_put` score=2517.2161 source=ibkr_snapshot eligibility=review_candidate
13. `AAPL` `2026-12-18` `short_put` score=1703.5155 source=ibkr_snapshot eligibility=review_candidate
14. `AAPL` `2026-12-18` `long_put` score=1695.7255 source=ibkr_snapshot eligibility=review_candidate
15. `AAPL` `2026-11-20` `short_call` score=95.5654 source=ibkr_snapshot eligibility=review_candidate
16. `AAPL` `2026-11-20` `short_call` score=70.857 source=ibkr_snapshot eligibility=review_candidate
17. `AAPL` `2026-11-20` `long_call` score=52.0554 source=ibkr_snapshot eligibility=review_candidate
18. `AAPL` `2026-11-20` `short_put` score=7.6019 source=ibkr_snapshot eligibility=diagnostic_only
19. `AAPL` `2026-11-20` `long_put` score=7.6019 source=ibkr_snapshot eligibility=diagnostic_only
20. `AAPL` `2026-11-20` `short_put` score=7.5904 source=ibkr_snapshot eligibility=diagnostic_only

## Candidate Coverage

- Tickers represented: 2
- `AAPL`: 320 candidates; expiries=2026-11-20, 2026-12-18; strategies={'long_call': 80, 'short_call': 80, 'long_put': 80, 'short_put': 80}
- `MSFT`: 472 candidates; expiries=2026-11-20, 2026-12-18; strategies={'long_call': 118, 'short_call': 118, 'long_put': 118, 'short_put': 118}

## Market Data Quality By Key

- `AAPL:2026-11-20`: type=1; Greeks=90.0%; IV=90.0%; two_sided=90; liquidity_ticks=80
- `AAPL:2026-12-18`: type=1; Greeks=57.14%; IV=57.14%; two_sided=70; liquidity_ticks=57
- `MSFT:2026-11-20`: type=1; Greeks=75.78%; IV=75.78%; two_sided=128; liquidity_ticks=75
- `MSFT:2026-12-18`: type=1; Greeks=86.11%; IV=86.11%; two_sided=108; liquidity_ticks=69
