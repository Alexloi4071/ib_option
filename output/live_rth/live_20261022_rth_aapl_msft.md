# Cross-Ticker Ranking (Read-Only)

- Generated: 2026-10-22T00:59:39.885782
- Status: completed
- Tickers: AAPL, MSFT
- Expiry requests: 4
- Snapshot successes: 4
- Candidate rows: 792
- Ranked rows: 20
- Ranking method: quality_diagnostic_only
- Expected-value coverage: 750/792
- Execution blocked: True

## IBKR Context

- Market data: {'data_type': 'Live', 'code': 1, 'is_rth': True, 'timestamp': '2026-10-21T17:01:25.632234+00:00'}
- Underlying prices: {'AAPL': 344.08, 'MSFT': 532.695}

## Ranked Rows

1. `MSFT` `2026-12-18` `short_call` score=4443.4918 source=ibkr_snapshot eligibility=review_candidate
2. `MSFT` `2026-12-18` `long_call` score=4367.7918 source=ibkr_snapshot eligibility=review_candidate
3. `MSFT` `2026-11-20` `long_call` score=3819.5366 source=ibkr_snapshot eligibility=review_candidate
4. `MSFT` `2026-11-20` `short_call` score=3741.1066 source=ibkr_snapshot eligibility=review_candidate
5. `MSFT` `2026-11-20` `long_call` score=3692.61 source=ibkr_snapshot eligibility=review_candidate
6. `MSFT` `2026-12-18` `long_put` score=3412.8977 source=ibkr_snapshot eligibility=review_candidate
7. `MSFT` `2026-12-18` `short_put` score=3185.0577 source=ibkr_snapshot eligibility=review_candidate
8. `MSFT` `2026-12-18` `short_put` score=3142.003 source=ibkr_snapshot eligibility=review_candidate
9. `MSFT` `2026-11-20` `short_put` score=2675.855 source=ibkr_snapshot eligibility=review_candidate
10. `AAPL` `2026-12-18` `short_call` score=2627.4645 source=ibkr_snapshot eligibility=review_candidate
11. `MSFT` `2026-11-20` `long_put` score=2616.2547 source=ibkr_snapshot eligibility=review_candidate
12. `AAPL` `2026-12-18` `long_call` score=2554.5645 source=ibkr_snapshot eligibility=review_candidate
13. `AAPL` `2026-12-18` `short_call` score=2537.4381 source=ibkr_snapshot eligibility=review_candidate
14. `AAPL` `2026-12-18` `long_put` score=2436.387 source=ibkr_snapshot eligibility=review_candidate
15. `AAPL` `2026-11-20` `long_call` score=2315.1652 source=ibkr_snapshot eligibility=review_candidate
16. `AAPL` `2026-11-20` `long_put` score=2268.8748 source=ibkr_snapshot eligibility=review_candidate
17. `AAPL` `2026-11-20` `short_call` score=2250.0452 source=ibkr_snapshot eligibility=review_candidate
18. `AAPL` `2026-12-18` `short_put` score=2213.927 source=ibkr_snapshot eligibility=review_candidate
19. `AAPL` `2026-11-20` `short_put` score=2162.7848 source=ibkr_snapshot eligibility=review_candidate
20. `AAPL` `2026-11-20` `long_put` score=1387.0696 source=ibkr_snapshot eligibility=review_candidate

## Candidate Coverage

- Tickers represented: 2
- `AAPL`: 320 candidates; expiries=2026-11-20, 2026-12-18; strategies={'long_call': 80, 'short_call': 80, 'long_put': 80, 'short_put': 80}
- `MSFT`: 472 candidates; expiries=2026-11-20, 2026-12-18; strategies={'long_call': 118, 'short_call': 118, 'long_put': 118, 'short_put': 118}

## Market Data Quality By Key

- `AAPL:2026-11-20`: type=1; Greeks=98.89%; IV=98.89%; two_sided=90; liquidity_ticks=90
- `AAPL:2026-12-18`: type=1; Greeks=88.57%; IV=88.57%; two_sided=70; liquidity_ticks=70
- `MSFT:2026-11-20`: type=1; Greeks=75.78%; IV=75.78%; two_sided=128; liquidity_ticks=69
- `MSFT:2026-12-18`: type=1; Greeks=59.26%; IV=59.26%; two_sided=108; liquidity_ticks=50
