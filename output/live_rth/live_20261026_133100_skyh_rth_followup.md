# Cross-Ticker Ranking (Read-Only)

- Generated: 2026-10-26T21:31:03.045066
- Status: completed
- Tickers: SKYH
- Expiry requests: 1
- Snapshot successes: 1
- Candidate rows: 16
- Ranked rows: 16
- Ranking method: quality_diagnostic_only
- Expected-value coverage: 0/16
- Execution blocked: True

## IBKR Context

- Market data: {'data_type': 'Live', 'code': 1, 'is_rth': True, 'timestamp': '2026-10-26T13:31:18.437635+00:00'}
- Underlying prices: {'SKYH': 9.505}

## Ranked Rows

1. `SKYH` `2026-11-20` `long_put` score=-91.7742 source=ibkr_snapshot eligibility=diagnostic_only
2. `SKYH` `2026-11-20` `short_put` score=-91.7742 source=ibkr_snapshot eligibility=diagnostic_only
3. `SKYH` `2026-11-20` `long_call` score=-95.0 source=ibkr_snapshot eligibility=diagnostic_only
4. `SKYH` `2026-11-20` `short_call` score=-95.0 source=ibkr_snapshot eligibility=diagnostic_only
5. `SKYH` `2026-11-20` `long_put` score=-95.0 source=ibkr_snapshot eligibility=diagnostic_only
6. `SKYH` `2026-11-20` `short_put` score=-95.0 source=ibkr_snapshot eligibility=diagnostic_only
7. `SKYH` `2026-11-20` `long_put` score=-95.0 source=ibkr_snapshot eligibility=diagnostic_only
8. `SKYH` `2026-11-20` `short_put` score=-95.0 source=ibkr_snapshot eligibility=diagnostic_only
9. `SKYH` `2026-11-20` `long_call` score=-106.1111 source=ibkr_snapshot eligibility=diagnostic_only
10. `SKYH` `2026-11-20` `short_call` score=-106.1111 source=ibkr_snapshot eligibility=diagnostic_only
11. `SKYH` `2026-11-20` `long_call` score=-132.2549 source=ibkr_snapshot eligibility=diagnostic_only
12. `SKYH` `2026-11-20` `short_call` score=-132.2549 source=ibkr_snapshot eligibility=diagnostic_only
13. `SKYH` `2026-11-20` `long_call` score=-152.8947 source=ibkr_snapshot eligibility=diagnostic_only
14. `SKYH` `2026-11-20` `short_call` score=-152.8947 source=ibkr_snapshot eligibility=diagnostic_only
15. `SKYH` `2026-11-20` `long_put` score=-159.8925 source=ibkr_snapshot eligibility=diagnostic_only
16. `SKYH` `2026-11-20` `short_put` score=-159.8925 source=ibkr_snapshot eligibility=diagnostic_only

## Candidate Coverage

- Tickers represented: 1
- `SKYH`: 16 candidates; expiries=2026-11-20; strategies={'long_call': 4, 'short_call': 4, 'long_put': 4, 'short_put': 4}

## Market Data Quality By Key

- `SKYH:2026-11-20`: type=1; Greeks=100.0%; IV=100.0%; two_sided=5; liquidity_ticks=2
