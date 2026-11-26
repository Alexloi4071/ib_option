# Cross-Ticker Ranking (Read-Only)

- Generated: 2026-11-06T00:00:21.469713
- Status: completed
- Tickers: AAPL
- Expiry requests: 4
- Snapshot successes: 4
- Candidate rows: 1164
- Ranked rows: 20
- Ranking method: quality_diagnostic_only
- Ranking scope: within_strategy_only
- Strategy comparison: scores are not comparable across long call, long put, short call, and short put; each strategy has its own rank.
- Expected-value coverage: 0/1164
- Module 42 forecast coverage: 1164/1164 candidate rows
- Execution blocked: True

## IBKR Context

- Market data: {'data_type': 'Live', 'code': 1, 'is_rth': True, 'timestamp': '2026-11-05T16:02:33.767236+00:00'}
- Underlying prices: {}

## Ranked Rows

1. `AAPL` `2026-12-11` `long_call` strategy_rank=1/291 score=-97.0 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
2. `AAPL` `2026-12-18` `long_put` strategy_rank=64/291 score=-97.0 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
3. `AAPL` `2026-12-24` `short_call` strategy_rank=166/291 score=-97.0 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
4. `AAPL` `2027-01-15` `short_put` strategy_rank=195/291 score=-97.0 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
5. `AAPL` `2026-12-11` `long_put` strategy_rank=1/291 score=-97.0 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
6. `AAPL` `2026-12-18` `long_call` strategy_rank=64/291 score=-97.0 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
7. `AAPL` `2026-12-24` `short_put` strategy_rank=166/291 score=-97.0 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
8. `AAPL` `2027-01-15` `short_call` strategy_rank=195/291 score=-97.0 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
9. `AAPL` `2026-12-11` `short_call` strategy_rank=1/291 score=-97.0 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
10. `AAPL` `2026-12-18` `short_put` strategy_rank=64/291 score=-97.0 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
11. `AAPL` `2026-12-24` `long_call` strategy_rank=166/291 score=-97.0 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
12. `AAPL` `2027-01-15` `long_put` strategy_rank=195/291 score=-97.0 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
13. `AAPL` `2026-12-11` `short_put` strategy_rank=1/291 score=-97.0 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
14. `AAPL` `2026-12-18` `short_call` strategy_rank=64/291 score=-97.0 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
15. `AAPL` `2026-12-24` `long_put` strategy_rank=166/291 score=-97.0 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
16. `AAPL` `2027-01-15` `long_call` strategy_rank=195/291 score=-97.0 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
17. `AAPL` `2026-12-11` `long_call` strategy_rank=2/291 score=-97.0 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
18. `AAPL` `2026-12-18` `long_put` strategy_rank=65/291 score=-97.0 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
19. `AAPL` `2026-12-24` `short_call` strategy_rank=167/291 score=-97.0 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
20. `AAPL` `2027-01-15` `short_put` strategy_rank=196/291 score=-97.0 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation

## Strategy Leaderboards (separate scores)

- `long_call`: rows=5; reviewable=0; diagnostic_only=5; top_score=-97.0 top=AAPL 2026-12-11
- `long_put`: rows=5; reviewable=0; diagnostic_only=5; top_score=-97.0 top=AAPL 2026-12-18
- `short_call`: rows=5; reviewable=0; diagnostic_only=5; top_score=-97.0 top=AAPL 2026-12-24
- `short_put`: rows=5; reviewable=0; diagnostic_only=5; top_score=-97.0 top=AAPL 2027-01-15

## Candidate Coverage

- Tickers represented: 1
- `AAPL`: 1164 candidates; expiries=2026-12-11, 2026-12-18, 2026-12-24, 2027-01-15; strategies={'long_call': 291, 'short_call': 291, 'long_put': 291, 'short_put': 291}

## Market Data Quality By Key

- `AAPL:2026-12-11`: type=1; Greeks=0.0%; IV=0.0%; two_sided=0; liquidity_ticks=0
- `AAPL:2026-12-18`: type=1; Greeks=0.0%; IV=0.0%; two_sided=0; liquidity_ticks=0
- `AAPL:2026-12-24`: type=1; Greeks=0.0%; IV=0.0%; two_sided=0; liquidity_ticks=0
- `AAPL:2027-01-15`: type=1; Greeks=0.0%; IV=0.0%; two_sided=0; liquidity_ticks=0

## Module 42 Forecast Context By Key

- `AAPL:2026-12-11`: status=available; forecast=22.75%; source=daily_ohlcv
- `AAPL:2026-12-18`: status=available; forecast=22.75%; source=daily_ohlcv
- `AAPL:2026-12-24`: status=available; forecast=22.75%; source=daily_ohlcv
- `AAPL:2027-01-15`: status=available; forecast=22.75%; source=daily_ohlcv
