# Cross-Ticker Ranking (Read-Only)

- Generated: 2026-10-27T21:45:05.994313
- Status: completed
- Tickers: AAPL, MSFT, SKYH
- Expiry requests: 6
- Snapshot successes: 6
- Candidate rows: 808
- Ranked rows: 40
- Ranking method: quality_diagnostic_only
- Expected-value coverage: 0/808
- Module 42 forecast coverage: 808/808 candidate rows
- Execution blocked: True

## IBKR Context

- Market data: {'data_type': 'Live', 'code': 1, 'is_rth': True, 'timestamp': '2026-10-27T13:46:13.103996+00:00'}
- Underlying prices: {'AAPL': 343.255, 'MSFT': 530.33, 'SKYH': 9.5425}

## Ranked Rows

1. `AAPL` `2026-12-18` `long_put` score=9.2424 source=ibkr_snapshot eligibility=diagnostic_only
2. `AAPL` `2026-12-18` `short_put` score=9.2424 source=ibkr_snapshot eligibility=diagnostic_only
3. `AAPL` `2026-12-18` `short_call` score=8.7074 source=ibkr_snapshot eligibility=diagnostic_only
4. `AAPL` `2026-12-18` `long_call` score=8.7074 source=ibkr_snapshot eligibility=diagnostic_only
5. `AAPL` `2026-11-20` `long_call` score=8.5208 source=ibkr_snapshot eligibility=diagnostic_only
6. `AAPL` `2026-11-20` `short_call` score=8.5208 source=ibkr_snapshot eligibility=diagnostic_only
7. `MSFT` `2026-12-18` `long_call` score=8.2746 source=ibkr_snapshot eligibility=diagnostic_only
8. `MSFT` `2026-12-18` `short_call` score=8.2746 source=ibkr_snapshot eligibility=diagnostic_only
9. `AAPL` `2026-12-18` `long_call` score=8.2507 source=ibkr_snapshot eligibility=diagnostic_only
10. `AAPL` `2026-12-18` `short_call` score=8.2507 source=ibkr_snapshot eligibility=diagnostic_only
11. `MSFT` `2026-12-18` `long_call` score=8.0787 source=ibkr_snapshot eligibility=diagnostic_only
12. `MSFT` `2026-12-18` `short_call` score=8.0787 source=ibkr_snapshot eligibility=diagnostic_only
13. `MSFT` `2026-11-20` `long_call` score=8.0658 source=ibkr_snapshot eligibility=diagnostic_only
14. `MSFT` `2026-11-20` `short_call` score=8.0658 source=ibkr_snapshot eligibility=diagnostic_only
15. `MSFT` `2026-11-20` `short_call` score=7.9592 source=ibkr_snapshot eligibility=diagnostic_only
16. `AAPL` `2026-11-20` `long_call` score=7.8843 source=ibkr_snapshot eligibility=diagnostic_only
17. `MSFT` `2026-12-18` `long_put` score=7.7169 source=ibkr_snapshot eligibility=diagnostic_only
18. `MSFT` `2026-12-18` `short_put` score=7.7169 source=ibkr_snapshot eligibility=diagnostic_only
19. `MSFT` `2026-11-20` `short_put` score=7.7154 source=ibkr_snapshot eligibility=diagnostic_only
20. `MSFT` `2026-11-20` `long_put` score=7.7154 source=ibkr_snapshot eligibility=diagnostic_only
21. `MSFT` `2026-12-18` `short_put` score=7.6669 source=ibkr_snapshot eligibility=diagnostic_only
22. `MSFT` `2026-12-18` `long_put` score=7.6669 source=ibkr_snapshot eligibility=diagnostic_only
23. `MSFT` `2026-11-20` `short_put` score=7.4407 source=ibkr_snapshot eligibility=diagnostic_only
24. `AAPL` `2026-12-18` `long_put` score=7.2727 source=ibkr_snapshot eligibility=diagnostic_only
25. `AAPL` `2026-11-20` `long_put` score=6.9697 source=ibkr_snapshot eligibility=diagnostic_only
26. `AAPL` `2026-11-20` `short_put` score=6.9697 source=ibkr_snapshot eligibility=diagnostic_only
27. `AAPL` `2026-11-20` `short_put` score=6.8085 source=ibkr_snapshot eligibility=diagnostic_only
28. `SKYH` `2026-11-20` `short_call` score=-43.5211 source=ibkr_snapshot eligibility=diagnostic_only
29. `SKYH` `2026-11-20` `long_call` score=-43.5211 source=ibkr_snapshot eligibility=diagnostic_only
30. `SKYH` `2026-11-20` `long_call` score=-78.8889 source=ibkr_snapshot eligibility=diagnostic_only
31. `SKYH` `2026-11-20` `short_call` score=-78.8889 source=ibkr_snapshot eligibility=diagnostic_only
32. `SKYH` `2026-11-20` `long_put` score=-95.0 source=ibkr_snapshot eligibility=diagnostic_only
33. `SKYH` `2026-12-18` `short_put` score=-95.0 source=ibkr_snapshot eligibility=diagnostic_only
34. `SKYH` `2026-11-20` `short_put` score=-95.0 source=ibkr_snapshot eligibility=diagnostic_only
35. `SKYH` `2026-12-18` `long_put` score=-95.0 source=ibkr_snapshot eligibility=diagnostic_only
36. `SKYH` `2026-12-18` `long_call` score=-95.0 source=ibkr_snapshot eligibility=diagnostic_only
37. `SKYH` `2026-12-18` `short_call` score=-95.0 source=ibkr_snapshot eligibility=diagnostic_only
38. `SKYH` `2026-11-20` `long_put` score=-95.0 source=ibkr_snapshot eligibility=diagnostic_only
39. `SKYH` `2026-11-20` `short_put` score=-95.0 source=ibkr_snapshot eligibility=diagnostic_only
40. `SKYH` `2026-12-18` `long_put` score=-95.0 source=ibkr_snapshot eligibility=diagnostic_only

## Candidate Coverage

- Tickers represented: 3
- `AAPL`: 312 candidates; expiries=2026-11-20, 2026-12-18; strategies={'long_call': 78, 'short_call': 78, 'long_put': 78, 'short_put': 78}
- `MSFT`: 464 candidates; expiries=2026-11-20, 2026-12-18; strategies={'long_call': 116, 'short_call': 116, 'long_put': 116, 'short_put': 116}
- `SKYH`: 32 candidates; expiries=2026-11-20, 2026-12-18; strategies={'long_call': 8, 'short_call': 8, 'long_put': 8, 'short_put': 8}

## Market Data Quality By Key

- `AAPL:2026-11-20`: type=1; Greeks=100.0%; IV=100.0%; two_sided=88; liquidity_ticks=88
- `AAPL:2026-12-18`: type=1; Greeks=100.0%; IV=100.0%; two_sided=68; liquidity_ticks=68
- `MSFT:2026-11-20`: type=1; Greeks=83.33%; IV=83.33%; two_sided=126; liquidity_ticks=105
- `MSFT:2026-12-18`: type=1; Greeks=100.0%; IV=100.0%; two_sided=106; liquidity_ticks=106
- `SKYH:2026-11-20`: type=1; Greeks=100.0%; IV=100.0%; two_sided=5; liquidity_ticks=8
- `SKYH:2026-12-18`: type=1; Greeks=100.0%; IV=100.0%; two_sided=4; liquidity_ticks=8

## Module 42 Forecast Context By Key

- `AAPL:2026-11-20`: status=available; forecast=22.38%; source=daily_ohlcv_plus_option_chain_iv
- `AAPL:2026-12-18`: status=available; forecast=21.04%; source=daily_ohlcv_plus_option_chain_iv
- `MSFT:2026-11-20`: status=available; forecast=26.70%; source=daily_ohlcv_plus_option_chain_iv
- `MSFT:2026-12-18`: status=available; forecast=24.82%; source=daily_ohlcv_plus_option_chain_iv
- `SKYH:2026-11-20`: status=available; forecast=36.39%; source=daily_ohlcv_plus_option_chain_iv
- `SKYH:2026-12-18`: status=available; forecast=35.69%; source=daily_ohlcv_plus_option_chain_iv
