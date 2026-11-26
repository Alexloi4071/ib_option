# Cross-Ticker Ranking (Read-Only)

- Generated: 2026-10-15T00:38:55.581150
- Status: completed
- Tickers: AAPL, MSFT
- Expiry requests: 4
- Snapshot successes: 4
- Candidate rows: 712
- Ranked rows: 20
- Ranking method: quality_diagnostic_only
- Expected-value coverage: 584/712
- Execution blocked: True

## IBKR Context

- Market data: {'data_type': 'Live', 'code': 1, 'is_rth': True, 'timestamp': '2026-10-14T16:39:43.727104+00:00'}
- Underlying prices: {'AAPL': 344.69, 'MSFT': 536.34}

## Ranked Rows

1. `MSFT` `2026-12-18` `short_call` score=4427.4799 source=ibkr_snapshot eligibility=review_candidate
2. `MSFT` `2026-12-18` `long_call` score=4356.1099 source=ibkr_snapshot eligibility=review_candidate
3. `MSFT` `2026-12-18` `short_call` score=4296.9827 source=ibkr_snapshot eligibility=review_candidate
4. `MSFT` `2026-11-20` `short_call` score=3988.081 source=ibkr_snapshot eligibility=review_candidate
5. `MSFT` `2026-11-20` `long_call` score=3855.121 source=ibkr_snapshot eligibility=review_candidate
6. `MSFT` `2026-11-20` `short_put` score=2801.3957 source=ibkr_snapshot eligibility=review_candidate
7. `MSFT` `2026-11-20` `short_put` score=2793.8282 source=ibkr_snapshot eligibility=review_candidate
8. `MSFT` `2026-12-18` `long_put` score=2791.1808 source=ibkr_snapshot eligibility=review_candidate
9. `AAPL` `2026-12-18` `short_call` score=2716.9793 source=ibkr_snapshot eligibility=review_candidate
10. `MSFT` `2026-11-20` `long_put` score=2691.2982 source=ibkr_snapshot eligibility=review_candidate
11. `AAPL` `2026-12-18` `long_call` score=2532.3793 source=ibkr_snapshot eligibility=review_candidate
12. `MSFT` `2026-12-18` `short_put` score=2447.2308 source=ibkr_snapshot eligibility=review_candidate
13. `AAPL` `2026-11-20` `short_call` score=2362.3142 source=ibkr_snapshot eligibility=review_candidate
14. `AAPL` `2026-11-20` `long_call` score=2321.5842 source=ibkr_snapshot eligibility=review_candidate
15. `AAPL` `2026-11-20` `long_call` score=2261.8017 source=ibkr_snapshot eligibility=review_candidate
16. `AAPL` `2026-12-18` `short_put` score=1793.7247 source=ibkr_snapshot eligibility=review_candidate
17. `AAPL` `2026-12-18` `long_put` score=1749.0947 source=ibkr_snapshot eligibility=review_candidate
18. `AAPL` `2026-12-18` `long_put` score=1726.9775 source=ibkr_snapshot eligibility=review_candidate
19. `AAPL` `2026-11-20` `long_put` score=1538.2777 source=ibkr_snapshot eligibility=review_candidate
20. `AAPL` `2026-11-20` `short_put` score=1524.1677 source=ibkr_snapshot eligibility=review_candidate

## Candidate Coverage

- Tickers represented: 2
- `AAPL`: 280 candidates; expiries=2026-11-20, 2026-12-18; strategies={'long_call': 70, 'short_call': 70, 'long_put': 70, 'short_put': 70}
- `MSFT`: 432 candidates; expiries=2026-11-20, 2026-12-18; strategies={'long_call': 108, 'short_call': 108, 'long_put': 108, 'short_put': 108}

## Market Data Quality By Key

- `AAPL:2026-11-20`: type=1; Greeks=88.57%; IV=88.57%; two_sided=70; liquidity_ticks=60
- `AAPL:2026-12-18`: type=1; Greeks=72.86%; IV=72.86%; two_sided=70; liquidity_ticks=41
- `MSFT:2026-11-20`: type=1; Greeks=93.52%; IV=93.52%; two_sided=108; liquidity_ticks=104
- `MSFT:2026-12-18`: type=1; Greeks=85.19%; IV=85.19%; two_sided=107; liquidity_ticks=102
