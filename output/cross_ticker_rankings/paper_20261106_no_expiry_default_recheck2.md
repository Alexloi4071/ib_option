# Cross-Ticker Ranking (Read-Only)

- Generated: 2026-11-06T02:51:57.976908
- Status: completed
- Tickers: AAPL
- Expiry requests: 4
- Snapshot successes: 4
- Candidate rows: 512
- Ranked rows: 5
- Ranking method: strategy_scoped_diagnostic_ev_feature_rank
- Ranking scope: within_strategy_only
- Strategy comparison: scores are not comparable across long call, long put, short call, and short put; each strategy has its own rank.
- Execution-eligible EV coverage: 0/512
- Diagnostic model EV coverage: 182/512
- Module 42 forecast coverage: 512/512 candidate rows
- Execution blocked: True

## Expiration Selection

- Mode: ibkr_listed_default
- Calendar-day window: 30 to 90
- Selected expirations: 2026-12-11, 2026-12-18, 2026-12-24, 2027-01-15
- Expiry provider: ibkr_secdef_opt_params

## IBKR Context

- Market data: {'data_type': 'Live', 'code': 1, 'is_rth': True, 'timestamp': '2026-11-05T18:52:19.134215+00:00'}
- Underlying prices: {'AAPL': 343.685}

## Ranked Rows

1. `AAPL` `2026-12-18` `short_put` strategy_rank=1/128 score=71.1516 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
2. `AAPL` `2026-12-18` `long_put` strategy_rank=1/128 score=68.0075 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
3. `AAPL` `2027-01-15` `long_call` strategy_rank=7/128 score=61.9509 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
4. `AAPL` `2026-12-24` `long_put` strategy_rank=15/128 score=52.206 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
5. `AAPL` `2026-12-11` `short_call` strategy_rank=42/128 score=49.0437 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation

## Strategy Leaderboards (separate scores)

- `long_call`: rows=128; reviewable=0; diagnostic_only=128; top_score=66.5444 top=AAPL 2026-12-18
  - Top 1: `AAPL` `2026-12-18` K=350.0 delta=0.45238250494003296 score=66.5444 EV=24.09 cost=1015.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Top 2: `AAPL` `2026-12-18` K=340.0 delta=0.5806645750999451 score=64.843 EV=58.24 cost=1560.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Top 3: `AAPL` `2026-12-18` K=335.0 delta=0.6384652256965637 score=64.3558 EV=80.86 cost=1885.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Lowest comparison cost: `AAPL` `2026-12-18` K=425.0 value=11.0 basis=premium_debit credit=None eligibility=diagnostic_only
- `long_put`: rows=128; reviewable=0; diagnostic_only=128; top_score=68.0075 top=AAPL 2026-12-18
  - Top 1: `AAPL` `2026-12-18` K=345.0 delta=-0.4891027510166168 score=68.0075 EV=140.47 cost=1285.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Top 2: `AAPL` `2026-12-18` K=350.0 delta=-0.5559661388397217 score=67.8362 EV=238.25 cost=1530.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Top 3: `AAPL` `2026-12-18` K=355.0 delta=-0.6252864599227905 score=66.6622 EV=340.42 cost=1810.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Lowest comparison cost: `AAPL` `2026-12-18` K=260.0 value=57.0 basis=premium_debit credit=None eligibility=diagnostic_only
- `short_call`: rows=128; reviewable=0; diagnostic_only=128; top_score=66.2266 top=AAPL 2026-12-18
  - Top 1: `AAPL` `2026-12-18` K=375.0 delta=0.15864598751068115 score=66.2266 EV=5.5 cost=34368.5 cost_basis=covered_share_or_margin_requirement credit=220.00000476837158 eligibility=diagnostic_only
  - Top 2: `AAPL` `2026-12-18` K=365.0 delta=0.2613421678543091 score=65.8832 EV=60.38 cost=34368.5 cost_basis=covered_share_or_margin_requirement credit=425.0 eligibility=diagnostic_only
  - Top 3: `AAPL` `2026-12-18` K=370.0 delta=0.20570363104343414 score=65.0195 EV=28.12 cost=34368.5 cost_basis=covered_share_or_margin_requirement credit=309.99999046325684 eligibility=diagnostic_only
  - Lowest comparison cost: `AAPL` `2026-12-18` K=375.0 value=34368.5 basis=covered_share_or_margin_requirement credit=220.00000476837158 eligibility=diagnostic_only
- `short_put`: rows=128; reviewable=0; diagnostic_only=128; top_score=71.1516 top=AAPL 2026-12-18
  - Top 1: `AAPL` `2026-12-18` K=305.0 delta=-0.13143394887447357 score=71.1516 EV=182.03 cost=30500.0 cost_basis=assignment_capital_required credit=270.0000047683716 eligibility=diagnostic_only
  - Top 2: `AAPL` `2026-12-18` K=310.0 delta=-0.15833218395709991 score=70.9125 EV=186.83 cost=31000.0 cost_basis=assignment_capital_required credit=320.0000047683716 eligibility=diagnostic_only
  - Top 3: `AAPL` `2026-12-18` K=295.0 delta=-0.09074002504348755 score=70.6956 EV=143.8 cost=29500.0 cost_basis=assignment_capital_required credit=177.99999713897705 eligibility=diagnostic_only
  - Lowest comparison cost: `AAPL` `2026-12-18` K=260.0 value=26000.0 basis=assignment_capital_required credit=40.99999964237213 eligibility=diagnostic_only

## Candidate Coverage

- Tickers represented: 1
- `AAPL`: 512 candidates; expiries=2026-12-11, 2026-12-18, 2026-12-24, 2027-01-15; strategies={'long_call': 128, 'short_call': 128, 'long_put': 128, 'short_put': 128}

## Market Data Quality By Key

- `AAPL:2026-12-11`: type=1; Greeks=91.18%; IV=91.18%; two_sided=0; liquidity_ticks=0
- `AAPL:2026-12-18`: type=1; Greeks=98.53%; IV=98.53%; two_sided=64; liquidity_ticks=64
- `AAPL:2026-12-24`: type=1; Greeks=86.21%; IV=86.21%; two_sided=13; liquidity_ticks=13
- `AAPL:2027-01-15`: type=1; Greeks=83.87%; IV=83.87%; two_sided=14; liquidity_ticks=14

## Module 42 Forecast Context By Key

- `AAPL:2026-12-11`: status=available; forecast=23.98%; source=daily_ohlcv_plus_option_chain_iv
- `AAPL:2026-12-18`: status=available; forecast=24.49%; source=daily_ohlcv_plus_option_chain_iv
- `AAPL:2026-12-24`: status=available; forecast=24.48%; source=daily_ohlcv_plus_option_chain_iv
- `AAPL:2027-01-15`: status=available; forecast=24.21%; source=daily_ohlcv_plus_option_chain_iv
