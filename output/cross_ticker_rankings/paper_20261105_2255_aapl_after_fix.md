# Cross-Ticker Ranking (Read-Only)

- Generated: 2026-11-05T23:11:26.337791
- Status: completed
- Tickers: AAPL
- Expiry requests: 4
- Snapshot successes: 4
- Candidate rows: 512
- Ranked rows: 40
- Ranking method: quality_diagnostic_only
- Ranking scope: within_strategy_only
- Strategy comparison: scores are not comparable across long call, long put, short call, and short put; each strategy has its own rank.
- Expected-value coverage: 0/512
- Module 42 forecast coverage: 512/512 candidate rows
- Execution blocked: True

## IBKR Context

- Market data: {'data_type': 'Live', 'code': 1, 'is_rth': True, 'timestamp': '2026-11-05T15:12:12.804532+00:00'}
- Underlying prices: {'AAPL': 348.94}

## Ranked Rows

1. `AAPL` `2026-12-18` `long_call` strategy_rank=1/128 score=8.3416 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
2. `AAPL` `2026-12-18` `short_call` strategy_rank=1/128 score=8.3416 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
3. `AAPL` `2027-01-15` `short_call` strategy_rank=2/128 score=8.254 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
4. `AAPL` `2027-01-15` `long_call` strategy_rank=2/128 score=8.254 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
5. `AAPL` `2027-01-15` `long_call` strategy_rank=3/128 score=8.0471 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
6. `AAPL` `2027-01-15` `short_call` strategy_rank=3/128 score=8.0471 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
7. `AAPL` `2026-12-18` `long_put` strategy_rank=1/128 score=7.9452 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
8. `AAPL` `2026-12-18` `short_put` strategy_rank=1/128 score=7.9452 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
9. `AAPL` `2027-01-15` `long_call` strategy_rank=4/128 score=7.9319 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
10. `AAPL` `2027-01-15` `short_call` strategy_rank=4/128 score=7.9319 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
11. `AAPL` `2026-12-18` `long_put` strategy_rank=2/128 score=7.8339 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
12. `AAPL` `2026-12-18` `short_put` strategy_rank=2/128 score=7.8339 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
13. `AAPL` `2026-12-18` `long_put` strategy_rank=3/128 score=7.5 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
14. `AAPL` `2026-12-18` `short_put` strategy_rank=3/128 score=7.5 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
15. `AAPL` `2026-12-18` `long_call` strategy_rank=6/128 score=7.4625 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
16. `AAPL` `2026-12-18` `short_call` strategy_rank=6/128 score=7.4625 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
17. `AAPL` `2027-01-15` `short_put` strategy_rank=4/128 score=6.7395 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
18. `AAPL` `2027-01-15` `long_put` strategy_rank=4/128 score=6.7395 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
19. `AAPL` `2027-01-15` `long_put` strategy_rank=6/128 score=6.4647 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
20. `AAPL` `2027-01-15` `short_put` strategy_rank=6/128 score=6.4647 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
21. `AAPL` `2026-12-11` `long_call` strategy_rank=19/128 score=6.0023 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
22. `AAPL` `2026-12-11` `short_call` strategy_rank=19/128 score=6.0023 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
23. `AAPL` `2026-12-11` `short_call` strategy_rank=22/128 score=5.7659 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
24. `AAPL` `2026-12-11` `long_call` strategy_rank=22/128 score=5.7659 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
25. `AAPL` `2026-12-11` `short_call` strategy_rank=24/128 score=5.6475 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
26. `AAPL` `2026-12-11` `long_call` strategy_rank=24/128 score=5.6475 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
27. `AAPL` `2026-12-24` `long_put` strategy_rank=23/128 score=5.2972 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
28. `AAPL` `2026-12-24` `short_put` strategy_rank=23/128 score=5.2972 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
29. `AAPL` `2026-12-24` `short_put` strategy_rank=25/128 score=4.9686 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
30. `AAPL` `2026-12-24` `long_put` strategy_rank=25/128 score=4.9686 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
31. `AAPL` `2026-12-24` `short_put` strategy_rank=29/128 score=4.5905 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
32. `AAPL` `2026-12-24` `long_put` strategy_rank=29/128 score=4.5905 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
33. `AAPL` `2026-12-11` `short_put` strategy_rank=30/128 score=4.4326 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
34. `AAPL` `2026-12-11` `long_put` strategy_rank=30/128 score=4.4326 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
35. `AAPL` `2026-12-24` `short_call` strategy_rank=38/128 score=4.3788 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
36. `AAPL` `2026-12-24` `long_call` strategy_rank=38/128 score=4.3788 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
37. `AAPL` `2026-12-24` `short_call` strategy_rank=39/128 score=4.3375 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
38. `AAPL` `2026-12-24` `long_call` strategy_rank=39/128 score=4.3375 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
39. `AAPL` `2026-12-11` `short_put` strategy_rank=39/128 score=3.8108 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
40. `AAPL` `2026-12-11` `long_put` strategy_rank=39/128 score=3.8108 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation

## Strategy Leaderboards (separate scores)

- `long_call`: rows=10; reviewable=0; diagnostic_only=10; top_score=8.3416 top=AAPL 2026-12-18
- `long_put`: rows=10; reviewable=0; diagnostic_only=10; top_score=7.9452 top=AAPL 2026-12-18
- `short_call`: rows=10; reviewable=0; diagnostic_only=10; top_score=8.3416 top=AAPL 2026-12-18
- `short_put`: rows=10; reviewable=0; diagnostic_only=10; top_score=7.9452 top=AAPL 2026-12-18

## Candidate Coverage

- Tickers represented: 1
- `AAPL`: 512 candidates; expiries=2026-12-11, 2026-12-18, 2026-12-24, 2027-01-15; strategies={'long_call': 128, 'short_call': 128, 'long_put': 128, 'short_put': 128}

## Market Data Quality By Key

- `AAPL:2026-12-11`: type=1; Greeks=93.94%; IV=93.94%; two_sided=66; liquidity_ticks=66
- `AAPL:2026-12-18`: type=1; Greeks=97.14%; IV=97.14%; two_sided=67; liquidity_ticks=68
- `AAPL:2026-12-24`: type=1; Greeks=100.0%; IV=100.0%; two_sided=48; liquidity_ticks=58
- `AAPL:2027-01-15`: type=1; Greeks=72.58%; IV=72.58%; two_sided=62; liquidity_ticks=20

## Module 42 Forecast Context By Key

- `AAPL:2026-12-11`: status=available; forecast=22.97%; source=daily_ohlcv_plus_option_chain_iv
- `AAPL:2026-12-18`: status=available; forecast=23.58%; source=daily_ohlcv_plus_option_chain_iv
- `AAPL:2026-12-24`: status=available; forecast=23.57%; source=daily_ohlcv_plus_option_chain_iv
- `AAPL:2027-01-15`: status=available; forecast=23.24%; source=daily_ohlcv_plus_option_chain_iv
