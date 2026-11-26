# Cross-Ticker Ranking (Read-Only)

- Generated: 2026-11-06T01:14:45.283322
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

- Market data: {'data_type': 'Live', 'code': 1, 'is_rth': True, 'timestamp': '2026-11-05T17:15:47.594964+00:00'}
- Underlying prices: {'AAPL': 345.51}

## Ranked Rows

1. `AAPL` `2027-01-15` `long_call` strategy_rank=1/130 score=8.6041 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
2. `AAPL` `2027-01-15` `short_call` strategy_rank=1/130 score=8.6041 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
3. `AAPL` `2026-12-18` `short_call` strategy_rank=3/130 score=8.3161 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
4. `AAPL` `2026-12-11` `long_put` strategy_rank=14/130 score=5.8698 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
5. `AAPL` `2026-12-24` `short_put` strategy_rank=61/130 score=-0.0696 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation

## Strategy Leaderboards (separate scores)

- `long_call`: rows=1; reviewable=0; diagnostic_only=1; top_score=8.6041 top=AAPL 2027-01-15
- `long_put`: rows=1; reviewable=0; diagnostic_only=1; top_score=5.8698 top=AAPL 2026-12-11
- `short_call`: rows=2; reviewable=0; diagnostic_only=2; top_score=8.6041 top=AAPL 2027-01-15
- `short_put`: rows=1; reviewable=0; diagnostic_only=1; top_score=-0.0696 top=AAPL 2026-12-24

## Candidate Coverage

- Tickers represented: 1
- `AAPL`: 520 candidates; expiries=2026-12-11, 2026-12-18, 2026-12-24, 2027-01-15; strategies={'long_call': 130, 'short_call': 130, 'long_put': 130, 'short_put': 130}

## Market Data Quality By Key

- `AAPL:2026-12-11`: type=1; Greeks=63.24%; IV=63.24%; two_sided=68; liquidity_ticks=66
- `AAPL:2026-12-18`: type=1; Greeks=75.71%; IV=75.71%; two_sided=70; liquidity_ticks=50
- `AAPL:2026-12-24`: type=1; Greeks=81.03%; IV=81.03%; two_sided=48; liquidity_ticks=56
- `AAPL:2027-01-15`: type=1; Greeks=100.0%; IV=100.0%; two_sided=64; liquidity_ticks=64

## Module 42 Forecast Context By Key

- `AAPL:2026-12-11`: status=available; forecast=23.88%; source=daily_ohlcv_plus_option_chain_iv
- `AAPL:2026-12-18`: status=available; forecast=24.07%; source=daily_ohlcv_plus_option_chain_iv
- `AAPL:2026-12-24`: status=available; forecast=24.08%; source=daily_ohlcv_plus_option_chain_iv
- `AAPL:2027-01-15`: status=available; forecast=23.92%; source=daily_ohlcv_plus_option_chain_iv
