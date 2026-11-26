# Cross-Ticker Ranking (Read-Only)

- Generated: 2026-10-16T00:41:46.447517
- Status: completed
- Tickers: AAPL, MSFT
- Expiry requests: 4
- Snapshot successes: 4
- Candidate rows: 712
- Ranked rows: 20
- Ranking method: quality_diagnostic_only
- Expected-value coverage: 682/712
- Execution blocked: True

## IBKR Context

- Market data: {'data_type': 'Live', 'code': 1, 'is_rth': True, 'timestamp': '2026-10-15T16:43:50.599694+00:00'}
- Underlying prices: {'AAPL': 344.31, 'MSFT': 539.72}

## Ranked Rows

1. `MSFT` `2026-12-18` `long_call` score=4511.3909 source=ibkr_snapshot eligibility=review_candidate
2. `MSFT` `2026-12-18` `short_call` score=4426.0009 source=ibkr_snapshot eligibility=review_candidate
3. `MSFT` `2026-12-18` `long_call` score=4357.9699 source=ibkr_snapshot eligibility=review_candidate
4. `MSFT` `2026-11-20` `short_call` score=4038.8174 source=ibkr_snapshot eligibility=review_candidate
5. `MSFT` `2026-11-20` `long_call` score=3986.9274 source=ibkr_snapshot eligibility=review_candidate
6. `MSFT` `2026-12-18` `long_put` score=3221.4295 source=ibkr_snapshot eligibility=review_candidate
7. `MSFT` `2026-12-18` `short_put` score=3210.0295 source=ibkr_snapshot eligibility=review_candidate
8. `MSFT` `2026-12-18` `long_put` score=3188.3804 source=ibkr_snapshot eligibility=review_candidate
9. `MSFT` `2026-11-20` `long_put` score=2866.0949 source=ibkr_snapshot eligibility=review_candidate
10. `MSFT` `2026-11-20` `short_put` score=2762.857 source=ibkr_snapshot eligibility=review_candidate
11. `AAPL` `2026-12-18` `short_call` score=2657.779 source=ibkr_snapshot eligibility=review_candidate
12. `AAPL` `2026-12-18` `long_call` score=2590.419 source=ibkr_snapshot eligibility=review_candidate
13. `AAPL` `2026-12-18` `long_put` score=2578.5397 source=ibkr_snapshot eligibility=review_candidate
14. `AAPL` `2026-11-20` `long_call` score=2378.6136 source=ibkr_snapshot eligibility=review_candidate
15. `AAPL` `2026-11-20` `short_call` score=2319.1736 source=ibkr_snapshot eligibility=review_candidate
16. `AAPL` `2026-12-18` `short_put` score=2243.6997 source=ibkr_snapshot eligibility=review_candidate
17. `AAPL` `2026-11-20` `short_call` score=2157.3287 source=ibkr_snapshot eligibility=review_candidate
18. `AAPL` `2026-11-20` `short_put` score=1622.3016 source=ibkr_snapshot eligibility=review_candidate
19. `AAPL` `2026-11-20` `short_put` score=1542.7484 source=ibkr_snapshot eligibility=review_candidate
20. `AAPL` `2026-11-20` `long_put` score=1476.8416 source=ibkr_snapshot eligibility=review_candidate

## Candidate Coverage

- Tickers represented: 2
- `AAPL`: 280 candidates; expiries=2026-11-20, 2026-12-18; strategies={'long_call': 70, 'short_call': 70, 'long_put': 70, 'short_put': 70}
- `MSFT`: 432 candidates; expiries=2026-11-20, 2026-12-18; strategies={'long_call': 108, 'short_call': 108, 'long_put': 108, 'short_put': 108}

## Market Data Quality By Key

- `AAPL:2026-11-20`: type=1; Greeks=70.0%; IV=70.0%; two_sided=70; liquidity_ticks=41
- `AAPL:2026-12-18`: type=1; Greeks=84.29%; IV=84.29%; two_sided=70; liquidity_ticks=70
- `MSFT:2026-11-20`: type=1; Greeks=87.04%; IV=87.04%; two_sided=108; liquidity_ticks=82
- `MSFT:2026-12-18`: type=1; Greeks=43.52%; IV=43.52%; two_sided=108; liquidity_ticks=67
