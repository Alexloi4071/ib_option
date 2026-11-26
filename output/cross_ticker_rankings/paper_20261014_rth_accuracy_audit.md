# Cross-Ticker Ranking (Read-Only)

- Generated: 2026-10-14T21:53:18.592503
- Status: completed
- Tickers: AAPL, MSFT
- Expiry requests: 4
- Snapshot successes: 4
- Candidate rows: 712
- Ranked rows: 20
- Ranking method: quality_diagnostic_only
- Expected-value coverage: 0/712
- Execution blocked: True

## IBKR Context

- Market data: {'data_type': 'Live', 'code': 1, 'is_rth': True, 'timestamp': '2026-10-14T13:54:01.590552+00:00'}
- Underlying prices: {'AAPL': 345.61, 'MSFT': 542.25}

## Ranked Rows

1. `AAPL` `2026-12-18` `long_call` score=8.3523 source=ibkr_snapshot eligibility=review_candidate
2. `AAPL` `2026-12-18` `short_call` score=8.3523 source=ibkr_snapshot eligibility=review_candidate
3. `AAPL` `2026-12-18` `long_call` score=8.2211 source=ibkr_snapshot eligibility=review_candidate
4. `MSFT` `2026-11-20` `short_call` score=8.1624 source=ibkr_snapshot eligibility=review_candidate
5. `MSFT` `2026-11-20` `long_call` score=8.1624 source=ibkr_snapshot eligibility=review_candidate
6. `MSFT` `2026-12-18` `long_call` score=8.0931 source=ibkr_snapshot eligibility=review_candidate
7. `MSFT` `2026-12-18` `short_call` score=8.0931 source=ibkr_snapshot eligibility=review_candidate
8. `MSFT` `2026-11-20` `short_call` score=7.8816 source=ibkr_snapshot eligibility=review_candidate
9. `MSFT` `2026-11-20` `long_put` score=7.6942 source=ibkr_snapshot eligibility=review_candidate
10. `MSFT` `2026-11-20` `short_put` score=7.6942 source=ibkr_snapshot eligibility=review_candidate
11. `AAPL` `2026-12-18` `short_put` score=7.6936 source=ibkr_snapshot eligibility=review_candidate
12. `AAPL` `2026-12-18` `long_put` score=7.6936 source=ibkr_snapshot eligibility=review_candidate
13. `AAPL` `2026-11-20` `short_call` score=7.6628 source=ibkr_snapshot eligibility=diagnostic_only
14. `AAPL` `2026-11-20` `long_call` score=7.6628 source=ibkr_snapshot eligibility=diagnostic_only
15. `AAPL` `2026-11-20` `long_put` score=7.6378 source=ibkr_snapshot eligibility=diagnostic_only
16. `AAPL` `2026-11-20` `short_put` score=7.6378 source=ibkr_snapshot eligibility=diagnostic_only
17. `MSFT` `2026-11-20` `long_put` score=7.6036 source=ibkr_snapshot eligibility=review_candidate
18. `AAPL` `2026-12-18` `short_put` score=7.1963 source=ibkr_snapshot eligibility=review_candidate
19. `MSFT` `2026-12-18` `short_put` score=6.5806 source=ibkr_snapshot eligibility=review_candidate
20. `MSFT` `2026-12-18` `long_put` score=6.5806 source=ibkr_snapshot eligibility=review_candidate

## Candidate Coverage

- Tickers represented: 2
- `AAPL`: 280 candidates; expiries=2026-11-20, 2026-12-18; strategies={'long_call': 70, 'short_call': 70, 'long_put': 70, 'short_put': 70}
- `MSFT`: 432 candidates; expiries=2026-11-20, 2026-12-18; strategies={'long_call': 108, 'short_call': 108, 'long_put': 108, 'short_put': 108}

## Market Data Quality By Key

- `AAPL:2026-11-20`: type=1; Greeks=85.71%; IV=85.71%; two_sided=70; liquidity_ticks=70
- `AAPL:2026-12-18`: type=1; Greeks=80.0%; IV=80.0%; two_sided=70; liquidity_ticks=67
- `MSFT:2026-11-20`: type=1; Greeks=93.52%; IV=93.52%; two_sided=108; liquidity_ticks=104
- `MSFT:2026-12-18`: type=1; Greeks=89.81%; IV=89.81%; two_sided=108; liquidity_ticks=108
