# Cross-Ticker Ranking (Read-Only)

- Generated: 2026-10-05T21:32:24.436924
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

- Market data: {'data_type': 'Live', 'code': 1, 'is_rth': True, 'timestamp': '2026-10-05T13:32:55.219939+00:00'}
- Underlying prices: {'AAPL': 333.78, 'MSFT': 525.79}

## Ranked Rows

1. `AAPL` `2026-12-18` `long_call` score=8.367 source=ibkr_snapshot eligibility=review_candidate
2. `AAPL` `2026-12-18` `short_call` score=8.367 source=ibkr_snapshot eligibility=review_candidate
3. `AAPL` `2026-12-18` `long_call` score=8.0072 source=ibkr_snapshot eligibility=review_candidate
4. `MSFT` `2026-11-20` `short_call` score=7.7258 source=ibkr_snapshot eligibility=review_candidate
5. `MSFT` `2026-11-20` `long_call` score=7.7258 source=ibkr_snapshot eligibility=review_candidate
6. `AAPL` `2026-11-20` `long_call` score=7.7012 source=ibkr_snapshot eligibility=diagnostic_only
7. `AAPL` `2026-11-20` `short_call` score=7.7012 source=ibkr_snapshot eligibility=diagnostic_only
8. `MSFT` `2026-11-20` `short_call` score=7.7012 source=ibkr_snapshot eligibility=review_candidate
9. `MSFT` `2026-12-18` `short_call` score=7.6573 source=ibkr_snapshot eligibility=review_candidate
10. `MSFT` `2026-12-18` `long_call` score=7.6573 source=ibkr_snapshot eligibility=review_candidate
11. `MSFT` `2026-11-20` `long_put` score=7.5848 source=ibkr_snapshot eligibility=review_candidate
12. `MSFT` `2026-11-20` `short_put` score=7.5848 source=ibkr_snapshot eligibility=review_candidate
13. `MSFT` `2026-11-20` `long_put` score=7.3832 source=ibkr_snapshot eligibility=review_candidate
14. `AAPL` `2026-11-20` `long_put` score=7.3653 source=ibkr_snapshot eligibility=review_candidate
15. `AAPL` `2026-11-20` `short_put` score=7.3653 source=ibkr_snapshot eligibility=review_candidate
16. `AAPL` `2026-12-18` `short_put` score=7.2222 source=ibkr_snapshot eligibility=review_candidate
17. `AAPL` `2026-12-18` `long_put` score=7.2222 source=ibkr_snapshot eligibility=review_candidate
18. `AAPL` `2026-12-18` `short_put` score=6.731 source=ibkr_snapshot eligibility=review_candidate
19. `MSFT` `2026-12-18` `short_put` score=2.7318 source=ibkr_snapshot eligibility=review_candidate
20. `MSFT` `2026-12-18` `long_put` score=2.7318 source=ibkr_snapshot eligibility=review_candidate

## Candidate Coverage

- Tickers represented: 2
- `AAPL`: 264 candidates; expiries=2026-11-20, 2026-12-18; strategies={'long_call': 66, 'short_call': 66, 'long_put': 66, 'short_put': 66}
- `MSFT`: 424 candidates; expiries=2026-11-20, 2026-12-18; strategies={'long_call': 106, 'short_call': 106, 'long_put': 106, 'short_put': 106}

## Market Data Quality By Key

- `AAPL:2026-11-20`: type=1; Greeks=100.0%; IV=100.0%; two_sided=66; liquidity_ticks=66
- `AAPL:2026-12-18`: type=1; Greeks=90.91%; IV=90.91%; two_sided=66; liquidity_ticks=66
- `MSFT:2026-11-20`: type=1; Greeks=85.85%; IV=85.85%; two_sided=106; liquidity_ticks=101
- `MSFT:2026-12-18`: type=1; Greeks=92.45%; IV=92.45%; two_sided=85; liquidity_ticks=79
