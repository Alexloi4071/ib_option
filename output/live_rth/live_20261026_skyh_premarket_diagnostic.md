# Cross-Ticker Ranking (Read-Only)

- Generated: 2026-10-26T18:41:13.747579
- Status: completed
- Tickers: SKYH
- Expiry requests: 4
- Snapshot successes: 4
- Candidate rows: 64
- Ranked rows: 20
- Ranking method: quality_diagnostic_only
- Expected-value coverage: 0/64
- Execution blocked: True

## IBKR Context

- Market data: {'data_type': 'Frozen', 'code': 2, 'is_rth': False, 'timestamp': '2026-10-26T10:41:36.416396+00:00'}
- Underlying prices: {'SKYH': 9.370000000000001}

## Ranked Rows

1. `SKYH` `2027-04-16` `long_put` score=-33.2941 source=ibkr_snapshot eligibility=diagnostic_only
2. `SKYH` `2027-04-16` `short_put` score=-33.2941 source=ibkr_snapshot eligibility=diagnostic_only
3. `SKYH` `2027-01-15` `short_put` score=-36.961 source=ibkr_snapshot eligibility=diagnostic_only
4. `SKYH` `2027-01-15` `long_put` score=-36.961 source=ibkr_snapshot eligibility=diagnostic_only
5. `SKYH` `2026-12-18` `long_put` score=-38.0 source=ibkr_snapshot eligibility=diagnostic_only
6. `SKYH` `2026-12-18` `short_put` score=-38.0 source=ibkr_snapshot eligibility=diagnostic_only
7. `SKYH` `2026-11-20` `short_put` score=-40.4242 source=ibkr_snapshot eligibility=diagnostic_only
8. `SKYH` `2026-11-20` `long_put` score=-40.4242 source=ibkr_snapshot eligibility=diagnostic_only
9. `SKYH` `2026-11-20` `long_put` score=-41.2432 source=ibkr_snapshot eligibility=diagnostic_only
10. `SKYH` `2027-01-15` `long_call` score=-45.619 source=ibkr_snapshot eligibility=diagnostic_only
11. `SKYH` `2027-01-15` `short_call` score=-45.619 source=ibkr_snapshot eligibility=diagnostic_only
12. `SKYH` `2026-12-18` `long_call` score=-48.8475 source=ibkr_snapshot eligibility=diagnostic_only
13. `SKYH` `2026-12-18` `short_call` score=-48.8475 source=ibkr_snapshot eligibility=diagnostic_only
14. `SKYH` `2027-04-16` `short_call` score=-49.4286 source=ibkr_snapshot eligibility=diagnostic_only
15. `SKYH` `2027-04-16` `long_call` score=-49.4286 source=ibkr_snapshot eligibility=diagnostic_only
16. `SKYH` `2026-11-20` `short_call` score=-50.6316 source=ibkr_snapshot eligibility=diagnostic_only
17. `SKYH` `2026-11-20` `long_call` score=-50.6316 source=ibkr_snapshot eligibility=diagnostic_only
18. `SKYH` `2026-12-18` `short_put` score=-56.8235 source=ibkr_snapshot eligibility=diagnostic_only
19. `SKYH` `2027-04-16` `long_call` score=-59.1111 source=ibkr_snapshot eligibility=diagnostic_only
20. `SKYH` `2027-01-15` `short_call` score=-93.6522 source=ibkr_snapshot eligibility=diagnostic_only

## Candidate Coverage

- Tickers represented: 1
- `SKYH`: 64 candidates; expiries=2026-11-20, 2026-12-18, 2027-01-15, 2027-04-16; strategies={'long_call': 16, 'short_call': 16, 'long_put': 16, 'short_put': 16}

## Market Data Quality By Key

- `SKYH:2026-11-20`: type=2; Greeks=100.0%; IV=100.0%; two_sided=5; liquidity_ticks=0
- `SKYH:2026-12-18`: type=2; Greeks=100.0%; IV=100.0%; two_sided=5; liquidity_ticks=0
- `SKYH:2027-01-15`: type=2; Greeks=100.0%; IV=100.0%; two_sided=6; liquidity_ticks=0
- `SKYH:2027-04-16`: type=2; Greeks=100.0%; IV=100.0%; two_sided=8; liquidity_ticks=0
