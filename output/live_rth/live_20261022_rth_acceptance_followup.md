# Cross-Ticker Ranking (Read-Only)

- Generated: 2026-10-22T01:15:30.276695
- Status: completed
- Tickers: AAPL, MSFT
- Expiry requests: 4
- Snapshot successes: 4
- Candidate rows: 792
- Ranked rows: 20
- Ranking method: quality_diagnostic_only
- Expected-value coverage: 756/792
- Execution blocked: True

## IBKR Context

- Market data: {'data_type': 'Live', 'code': 1, 'is_rth': True, 'timestamp': '2026-10-21T17:16:30.888870+00:00'}
- Underlying prices: {'AAPL': 344.44, 'MSFT': 533.01}

## Ranked Rows

1. `MSFT` `2026-12-18` `short_call` score=4426.9424 source=ibkr_snapshot eligibility=review_candidate
2. `MSFT` `2026-12-18` `long_call` score=4385.3624 source=ibkr_snapshot eligibility=review_candidate
3. `MSFT` `2026-12-18` `short_call` score=4281.1454 source=ibkr_snapshot eligibility=review_candidate
4. `MSFT` `2026-12-18` `long_call` score=4259.9354 source=ibkr_snapshot eligibility=review_candidate
5. `MSFT` `2026-11-20` `long_call` score=3829.5348 source=ibkr_snapshot eligibility=review_candidate
6. `MSFT` `2026-11-20` `short_call` score=3740.9048 source=ibkr_snapshot eligibility=review_candidate
7. `MSFT` `2026-12-18` `long_put` score=3707.0664 source=ibkr_snapshot eligibility=review_candidate
8. `MSFT` `2026-12-18` `short_put` score=3420.1764 source=ibkr_snapshot eligibility=review_candidate
9. `MSFT` `2026-11-20` `long_put` score=3333.6247 source=ibkr_snapshot eligibility=review_candidate
10. `MSFT` `2026-11-20` `short_put` score=3246.5547 source=ibkr_snapshot eligibility=review_candidate
11. `AAPL` `2026-12-18` `short_call` score=2622.7797 source=ibkr_snapshot eligibility=review_candidate
12. `AAPL` `2026-12-18` `long_call` score=2603.3097 source=ibkr_snapshot eligibility=review_candidate
13. `AAPL` `2026-11-20` `long_put` score=2285.9799 source=ibkr_snapshot eligibility=review_candidate
14. `AAPL` `2026-11-20` `long_call` score=2274.9051 source=ibkr_snapshot eligibility=review_candidate
15. `AAPL` `2026-11-20` `short_call` score=2218.8251 source=ibkr_snapshot eligibility=review_candidate
16. `AAPL` `2026-11-20` `short_put` score=2189.2999 source=ibkr_snapshot eligibility=review_candidate
17. `AAPL` `2026-11-20` `long_put` score=2185.0979 source=ibkr_snapshot eligibility=review_candidate
18. `AAPL` `2026-11-20` `short_put` score=2071.7179 source=ibkr_snapshot eligibility=review_candidate
19. `AAPL` `2026-12-18` `short_put` score=1757.9499 source=ibkr_snapshot eligibility=review_candidate
20. `AAPL` `2026-12-18` `long_put` score=1644.8299 source=ibkr_snapshot eligibility=review_candidate

## Candidate Coverage

- Tickers represented: 2
- `AAPL`: 320 candidates; expiries=2026-11-20, 2026-12-18; strategies={'long_call': 80, 'short_call': 80, 'long_put': 80, 'short_put': 80}
- `MSFT`: 472 candidates; expiries=2026-11-20, 2026-12-18; strategies={'long_call': 118, 'short_call': 118, 'long_put': 118, 'short_put': 118}

## Market Data Quality By Key

- `AAPL:2026-11-20`: type=1; Greeks=93.33%; IV=93.33%; two_sided=90; liquidity_ticks=72
- `AAPL:2026-12-18`: type=1; Greeks=54.29%; IV=54.29%; two_sided=70; liquidity_ticks=46
- `MSFT:2026-11-20`: type=1; Greeks=89.06%; IV=89.06%; two_sided=128; liquidity_ticks=125
- `MSFT:2026-12-18`: type=1; Greeks=81.48%; IV=81.48%; two_sided=108; liquidity_ticks=100
