# Cross-Ticker Ranking (Read-Only)

- Generated: 2026-11-06T01:23:29.325918
- Status: completed
- Tickers: AAPL
- Expiry requests: 4
- Snapshot successes: 4
- Candidate rows: 520
- Ranked rows: 5
- Ranking method: quality_diagnostic_only
- Ranking scope: within_strategy_only
- Strategy comparison: scores are not comparable across long call, long put, short call, and short put; each strategy has its own rank.
- Expected-value coverage: 0/520
- Module 42 forecast coverage: 520/520 candidate rows
- Execution blocked: True

## IBKR Context

- Market data: {'data_type': 'Live', 'code': 1, 'is_rth': True, 'timestamp': '2026-11-05T17:24:05.578466+00:00'}
- Underlying prices: {'AAPL': 345.13}

## Ranked Rows

1. `AAPL` `2027-01-15` `long_call` strategy_rank=1/130 score=8.6662 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
2. `AAPL` `2027-01-15` `short_call` strategy_rank=1/130 score=8.6662 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
3. `AAPL` `2026-12-18` `long_put` strategy_rank=1/130 score=8.4334 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
4. `AAPL` `2026-12-11` `short_call` strategy_rank=26/130 score=6.4145 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
5. `AAPL` `2026-12-24` `short_put` strategy_rank=28/130 score=5.2589 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation

## Strategy Leaderboards (separate scores)

- `long_call`: rows=1; reviewable=0; diagnostic_only=1; top_score=8.6662 top=AAPL 2027-01-15
- `long_put`: rows=1; reviewable=0; diagnostic_only=1; top_score=8.4334 top=AAPL 2026-12-18
- `short_call`: rows=2; reviewable=0; diagnostic_only=2; top_score=8.6662 top=AAPL 2027-01-15
- `short_put`: rows=1; reviewable=0; diagnostic_only=1; top_score=5.2589 top=AAPL 2026-12-24

## Candidate Coverage

- Tickers represented: 1
- `AAPL`: 520 candidates; expiries=2026-12-11, 2026-12-18, 2026-12-24, 2027-01-15; strategies={'long_call': 130, 'short_call': 130, 'long_put': 130, 'short_put': 130}

## Market Data Quality By Key

- `AAPL:2026-12-11`: type=1; Greeks=89.71%; IV=89.71%; two_sided=68; liquidity_ticks=68
- `AAPL:2026-12-18`: type=1; Greeks=92.86%; IV=92.86%; two_sided=70; liquidity_ticks=64
- `AAPL:2026-12-24`: type=1; Greeks=96.55%; IV=96.55%; two_sided=50; liquidity_ticks=58
- `AAPL:2027-01-15`: type=1; Greeks=100.0%; IV=100.0%; two_sided=64; liquidity_ticks=64

## Module 42 Forecast Context By Key

- `AAPL:2026-12-11`: status=available; forecast=23.75%; source=daily_ohlcv_plus_option_chain_iv
- `AAPL:2026-12-18`: status=available; forecast=23.98%; source=daily_ohlcv_plus_option_chain_iv
- `AAPL:2026-12-24`: status=available; forecast=24.02%; source=daily_ohlcv_plus_option_chain_iv
- `AAPL:2027-01-15`: status=available; forecast=23.85%; source=daily_ohlcv_plus_option_chain_iv
