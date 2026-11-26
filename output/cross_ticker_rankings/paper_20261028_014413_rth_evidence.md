# Cross-Ticker Ranking (Read-Only)

- Generated: 2026-10-28T01:44:18.150461
- Status: completed
- Tickers: AAPL, MSFT, SKYH
- Expiry requests: 6
- Snapshot successes: 6
- Candidate rows: 832
- Ranked rows: 40
- Ranking method: quality_diagnostic_only
- Expected-value coverage: 0/832
- Module 42 forecast coverage: 832/832 candidate rows
- Execution blocked: True

## IBKR Context

- Market data: {'data_type': 'Live', 'code': 1, 'is_rth': True, 'timestamp': '2026-10-27T17:45:43.271804+00:00'}
- Underlying prices: {'AAPL': 346.0, 'MSFT': 532.21, 'SKYH': 9.805}

## Ranked Rows

1. `MSFT` `2026-12-18` `long_put` score=9.1525 source=ibkr_snapshot eligibility=diagnostic_only
2. `MSFT` `2026-12-18` `short_put` score=9.1525 source=ibkr_snapshot eligibility=diagnostic_only
3. `AAPL` `2026-12-18` `long_call` score=8.8923 source=ibkr_snapshot eligibility=diagnostic_only
4. `AAPL` `2026-12-18` `short_call` score=8.8923 source=ibkr_snapshot eligibility=diagnostic_only
5. `AAPL` `2026-12-18` `long_call` score=8.8764 source=ibkr_snapshot eligibility=diagnostic_only
6. `AAPL` `2026-12-18` `short_call` score=8.8764 source=ibkr_snapshot eligibility=diagnostic_only
7. `MSFT` `2026-12-18` `short_call` score=8.8617 source=ibkr_snapshot eligibility=diagnostic_only
8. `MSFT` `2026-12-18` `long_call` score=8.8617 source=ibkr_snapshot eligibility=diagnostic_only
9. `AAPL` `2026-11-20` `long_call` score=8.8042 source=ibkr_snapshot eligibility=diagnostic_only
10. `AAPL` `2026-11-20` `short_call` score=8.8042 source=ibkr_snapshot eligibility=diagnostic_only
11. `MSFT` `2026-12-18` `short_put` score=8.7946 source=ibkr_snapshot eligibility=diagnostic_only
12. `MSFT` `2026-12-18` `long_put` score=8.7946 source=ibkr_snapshot eligibility=diagnostic_only
13. `MSFT` `2026-12-18` `long_call` score=8.768 source=ibkr_snapshot eligibility=diagnostic_only
14. `MSFT` `2026-12-18` `short_call` score=8.768 source=ibkr_snapshot eligibility=diagnostic_only
15. `MSFT` `2026-11-20` `long_call` score=8.6278 source=ibkr_snapshot eligibility=diagnostic_only
16. `MSFT` `2026-11-20` `short_call` score=8.6278 source=ibkr_snapshot eligibility=diagnostic_only
17. `MSFT` `2026-11-20` `short_put` score=8.5904 source=ibkr_snapshot eligibility=diagnostic_only
18. `MSFT` `2026-11-20` `long_put` score=8.5904 source=ibkr_snapshot eligibility=diagnostic_only
19. `MSFT` `2026-11-20` `long_put` score=8.5243 source=ibkr_snapshot eligibility=diagnostic_only
20. `AAPL` `2026-11-20` `short_call` score=8.1982 source=ibkr_snapshot eligibility=diagnostic_only
21. `AAPL` `2026-11-20` `long_call` score=8.1982 source=ibkr_snapshot eligibility=diagnostic_only
22. `AAPL` `2026-11-20` `long_put` score=7.9522 source=ibkr_snapshot eligibility=diagnostic_only
23. `AAPL` `2026-11-20` `short_put` score=7.9522 source=ibkr_snapshot eligibility=diagnostic_only
24. `AAPL` `2026-11-20` `short_put` score=7.9381 source=ibkr_snapshot eligibility=diagnostic_only
25. `AAPL` `2026-12-18` `long_put` score=7.9239 source=ibkr_snapshot eligibility=diagnostic_only
26. `AAPL` `2026-12-18` `short_put` score=7.9239 source=ibkr_snapshot eligibility=diagnostic_only
27. `AAPL` `2026-12-18` `long_put` score=7.5309 source=ibkr_snapshot eligibility=diagnostic_only
28. `SKYH` `2026-11-20` `short_call` score=-43.5211 source=ibkr_snapshot eligibility=diagnostic_only
29. `SKYH` `2026-11-20` `long_call` score=-43.5211 source=ibkr_snapshot eligibility=diagnostic_only
30. `SKYH` `2026-11-20` `short_call` score=-50.0 source=ibkr_snapshot eligibility=diagnostic_only
31. `SKYH` `2026-11-20` `long_call` score=-50.0 source=ibkr_snapshot eligibility=diagnostic_only
32. `SKYH` `2026-11-20` `long_put` score=-95.0 source=ibkr_snapshot eligibility=diagnostic_only
33. `SKYH` `2026-12-18` `short_put` score=-95.0 source=ibkr_snapshot eligibility=diagnostic_only
34. `SKYH` `2026-11-20` `short_put` score=-95.0 source=ibkr_snapshot eligibility=diagnostic_only
35. `SKYH` `2026-12-18` `long_put` score=-95.0 source=ibkr_snapshot eligibility=diagnostic_only
36. `SKYH` `2026-12-18` `long_call` score=-95.0 source=ibkr_snapshot eligibility=diagnostic_only
37. `SKYH` `2026-12-18` `short_call` score=-95.0 source=ibkr_snapshot eligibility=diagnostic_only
38. `SKYH` `2026-11-20` `long_put` score=-95.0 source=ibkr_snapshot eligibility=diagnostic_only
39. `SKYH` `2026-12-18` `short_put` score=-95.0 source=ibkr_snapshot eligibility=diagnostic_only
40. `SKYH` `2026-11-20` `short_put` score=-95.0 source=ibkr_snapshot eligibility=diagnostic_only

## Candidate Coverage

- Tickers represented: 3
- `AAPL`: 320 candidates; expiries=2026-11-20, 2026-12-18; strategies={'long_call': 80, 'short_call': 80, 'long_put': 80, 'short_put': 80}
- `MSFT`: 472 candidates; expiries=2026-11-20, 2026-12-18; strategies={'long_call': 118, 'short_call': 118, 'long_put': 118, 'short_put': 118}
- `SKYH`: 40 candidates; expiries=2026-11-20, 2026-12-18; strategies={'long_call': 10, 'short_call': 10, 'long_put': 10, 'short_put': 10}

## Market Data Quality By Key

- `AAPL:2026-11-20`: type=1; Greeks=100.0%; IV=100.0%; two_sided=90; liquidity_ticks=90
- `AAPL:2026-12-18`: type=1; Greeks=85.71%; IV=85.71%; two_sided=70; liquidity_ticks=57
- `MSFT:2026-11-20`: type=1; Greeks=83.59%; IV=83.59%; two_sided=128; liquidity_ticks=86
- `MSFT:2026-12-18`: type=1; Greeks=66.67%; IV=66.67%; two_sided=108; liquidity_ticks=104
- `SKYH:2026-11-20`: type=1; Greeks=100.0%; IV=100.0%; two_sided=6; liquidity_ticks=10
- `SKYH:2026-12-18`: type=1; Greeks=100.0%; IV=100.0%; two_sided=5; liquidity_ticks=10

## Module 42 Forecast Context By Key

- `AAPL:2026-11-20`: status=available; forecast=22.37%; source=daily_ohlcv_plus_option_chain_iv
- `AAPL:2026-12-18`: status=available; forecast=21.32%; source=daily_ohlcv_plus_option_chain_iv
- `MSFT:2026-11-20`: status=available; forecast=26.49%; source=daily_ohlcv_plus_option_chain_iv
- `MSFT:2026-12-18`: status=available; forecast=24.66%; source=daily_ohlcv_plus_option_chain_iv
- `SKYH:2026-11-20`: status=available; forecast=37.02%; source=daily_ohlcv_plus_option_chain_iv
- `SKYH:2026-12-18`: status=available; forecast=35.80%; source=daily_ohlcv_plus_option_chain_iv
