# Cross-Ticker Ranking (Read-Only)

- Generated: 2026-10-15T23:07:25.638128
- Status: completed
- Tickers: AAPL, MSFT
- Expiry requests: 4
- Snapshot successes: 4
- Candidate rows: 712
- Ranked rows: 20
- Ranking method: quality_diagnostic_only
- Expected-value coverage: 582/712
- Execution blocked: True

## IBKR Context

- Market data: {'data_type': 'Live', 'code': 1, 'is_rth': True, 'timestamp': '2026-10-15T15:08:17.346543+00:00'}
- Underlying prices: {'AAPL': 344.98, 'MSFT': 538.02}

## Ranked Rows

1. `MSFT` `2026-12-18` `long_call` score=4473.4343 source=ibkr_snapshot eligibility=review_candidate
2. `MSFT` `2026-12-18` `long_call` score=4364.0485 source=ibkr_snapshot eligibility=review_candidate
3. `MSFT` `2026-12-18` `short_call` score=4309.2243 source=ibkr_snapshot eligibility=review_candidate
4. `MSFT` `2026-12-18` `short_call` score=4253.9185 source=ibkr_snapshot eligibility=review_candidate
5. `MSFT` `2026-11-20` `long_call` score=3972.0395 source=ibkr_snapshot eligibility=review_candidate
6. `MSFT` `2026-11-20` `short_call` score=3852.9695 source=ibkr_snapshot eligibility=review_candidate
7. `MSFT` `2026-12-18` `short_put` score=3210.8558 source=ibkr_snapshot eligibility=review_candidate
8. `MSFT` `2026-12-18` `long_put` score=3183.4458 source=ibkr_snapshot eligibility=review_candidate
9. `MSFT` `2026-11-20` `short_put` score=2833.6358 source=ibkr_snapshot eligibility=review_candidate
10. `AAPL` `2026-12-18` `short_call` score=2677.1898 source=ibkr_snapshot eligibility=review_candidate
11. `MSFT` `2026-11-20` `long_put` score=2671.5558 source=ibkr_snapshot eligibility=review_candidate
12. `AAPL` `2026-12-18` `long_call` score=2622.5398 source=ibkr_snapshot eligibility=review_candidate
13. `AAPL` `2026-12-18` `long_put` score=2472.2784 source=ibkr_snapshot eligibility=review_candidate
14. `AAPL` `2026-11-20` `long_call` score=2429.234 source=ibkr_snapshot eligibility=review_candidate
15. `AAPL` `2026-11-20` `short_call` score=2371.284 source=ibkr_snapshot eligibility=review_candidate
16. `AAPL` `2026-11-20` `long_put` score=2298.8392 source=ibkr_snapshot eligibility=review_candidate
17. `AAPL` `2026-11-20` `long_put` score=2222.7453 source=ibkr_snapshot eligibility=review_candidate
18. `AAPL` `2026-12-18` `short_put` score=2213.5784 source=ibkr_snapshot eligibility=review_candidate
19. `AAPL` `2026-11-20` `short_put` score=2170.1092 source=ibkr_snapshot eligibility=review_candidate
20. `AAPL` `2026-11-20` `short_put` score=2051.8153 source=ibkr_snapshot eligibility=review_candidate

## Candidate Coverage

- Tickers represented: 2
- `AAPL`: 280 candidates; expiries=2026-11-20, 2026-12-18; strategies={'long_call': 70, 'short_call': 70, 'long_put': 70, 'short_put': 70}
- `MSFT`: 432 candidates; expiries=2026-11-20, 2026-12-18; strategies={'long_call': 108, 'short_call': 108, 'long_put': 108, 'short_put': 108}

## Market Data Quality By Key

- `AAPL:2026-11-20`: type=1; Greeks=88.57%; IV=88.57%; two_sided=70; liquidity_ticks=70
- `AAPL:2026-12-18`: type=1; Greeks=84.29%; IV=84.29%; two_sided=70; liquidity_ticks=65
- `MSFT:2026-11-20`: type=1; Greeks=100.0%; IV=100.0%; two_sided=108; liquidity_ticks=108
- `MSFT:2026-12-18`: type=1; Greeks=99.07%; IV=99.07%; two_sided=108; liquidity_ticks=85
