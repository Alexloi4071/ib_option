# Cross-Ticker Ranking (Read-Only)

- Generated: 2026-11-06T03:09:23.968470
- Status: completed
- Tickers: AAPL
- Expiry requests: 4
- Snapshot successes: 4
- Candidate rows: 1164
- Ranked rows: 12
- Ranking method: strategy_scoped_diagnostic_ev_feature_rank
- Ranking scope: within_strategy_only
- Strike scan scope: all_listed
- Full strike coverage: 0/4 snapshots
- Strategy comparison: scores are not comparable across long call, long put, short call, and short put; each strategy has its own rank.
- Execution-eligible EV coverage: 0/1164
- Diagnostic model EV coverage: 960/1164
- Module 42 forecast coverage: 1164/1164 candidate rows
- Execution blocked: True

## Expiration Selection

- Mode: ibkr_listed_default
- Calendar-day window: 30 to 90
- Selected expirations: 2026-12-11, 2026-12-18, 2026-12-24, 2027-01-15
- Expiry provider: ibkr_secdef_opt_params

## Scan Algorithm

- Stage 1: request the listed IBKR strike universe once per ticker and expiry.
- Stage 2: calculate strategy features for every returned contract (delta, IV/HV, surface, OI, volume, spread and capital terms).
- Stage 3: rank the full candidate universe separately for long call, long put, short call and short put; the compact row limit does not change Top 3 selection.
- Full-universe ranking: True

## IBKR Context

- Market data: {'data_type': 'Live', 'code': 1, 'is_rth': True, 'timestamp': '2026-11-05T19:10:21.487321+00:00'}
- Underlying prices: {'AAPL': 343.61}

## Ranked Rows

1. `AAPL` `2026-12-18` `short_put` strategy_rank=1/291 score=72.2969 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
2. `AAPL` `2027-01-15` `short_put` strategy_rank=5/291 score=70.6141 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
3. `AAPL` `2026-12-18` `long_put` strategy_rank=1/291 score=67.8028 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
4. `AAPL` `2026-12-11` `short_put` strategy_rank=13/291 score=66.9062 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
5. `AAPL` `2026-12-18` `long_call` strategy_rank=1/291 score=66.5308 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
6. `AAPL` `2027-01-15` `short_call` strategy_rank=1/291 score=66.394 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
7. `AAPL` `2027-01-15` `long_put` strategy_rank=3/291 score=66.2485 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
8. `AAPL` `2026-12-11` `long_put` strategy_rank=16/291 score=58.4324 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
9. `AAPL` `2026-12-11` `short_call` strategy_rank=28/291 score=55.362 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
10. `AAPL` `2026-12-24` `long_call` strategy_rank=143/291 score=52.3229 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
11. `AAPL` `2026-12-24` `long_call` strategy_rank=148/291 score=51.732 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
12. `AAPL` `2026-12-24` `short_call` strategy_rank=166/291 score=47.0515 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation

## Strategy Leaderboards (separate scores)

- `long_call`: rows=291; reviewable=0; diagnostic_only=291; top_score=66.5308 top=AAPL 2026-12-18
  - Top 1: `AAPL` `2026-12-18` K=350.0 delta=0.45616599917411804 score=66.5308 EV=27.6 cost=1005.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Top 2: `AAPL` `2026-12-18` K=345.0 delta=0.5218309760093689 score=65.768 EV=36.57 cost=1265.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Top 3: `AAPL` `2026-12-18` K=340.0 delta=0.5845040082931519 score=64.7336 EV=50.85 cost=1560.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Lowest comparison cost: `AAPL` `2026-12-18` K=600.0 value=2.0 basis=premium_debit credit=None eligibility=diagnostic_only
- `long_put`: rows=291; reviewable=0; diagnostic_only=291; top_score=67.8028 top=AAPL 2026-12-18
  - Top 1: `AAPL` `2026-12-18` K=350.0 delta=-0.5602465271949768 score=67.8028 EV=240.79 cost=1530.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Top 2: `AAPL` `2026-12-18` K=355.0 delta=-0.6301267743110657 score=66.6453 EV=339.05 cost=1815.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Top 3: `AAPL` `2027-01-15` K=350.0 delta=-0.5290659070014954 score=66.2485 EV=329.47 cost=1795.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Lowest comparison cost: `AAPL` `2026-12-18` K=100.0 value=1.0 basis=premium_debit credit=None eligibility=diagnostic_only
- `short_call`: rows=291; reviewable=0; diagnostic_only=291; top_score=66.394 top=AAPL 2027-01-15
  - Top 1: `AAPL` `2027-01-15` K=370.0 delta=0.27748551964759827 score=66.394 EV=93.71 cost=34361.0 cost_basis=covered_share_or_margin_requirement credit=575.0 eligibility=diagnostic_only
  - Top 2: `AAPL` `2026-12-18` K=365.0 delta=0.2615709900856018 score=65.7895 EV=54.7 cost=34361.0 cost_basis=covered_share_or_margin_requirement credit=415.00000953674316 eligibility=diagnostic_only
  - Top 3: `AAPL` `2026-12-18` K=370.0 delta=0.20652900636196136 score=64.8154 EV=22.14 cost=34361.0 cost_basis=covered_share_or_margin_requirement credit=300.0 eligibility=diagnostic_only
  - Lowest comparison cost: `AAPL` `2027-01-15` K=370.0 value=34361.0 basis=covered_share_or_margin_requirement credit=575.0 eligibility=diagnostic_only
- `short_put`: rows=291; reviewable=0; diagnostic_only=291; top_score=72.2969 top=AAPL 2026-12-18
  - Top 1: `AAPL` `2026-12-18` K=320.0 delta=-0.2235051989555359 score=72.2969 EV=210.83 cost=32000.0 cost_basis=assignment_capital_required credit=484.99999046325684 eligibility=diagnostic_only
  - Top 2: `AAPL` `2026-12-18` K=305.0 delta=-0.13152854144573212 score=71.4456 EV=176.7 cost=30500.0 cost_basis=assignment_capital_required credit=264.0000104904175 eligibility=diagnostic_only
  - Top 3: `AAPL` `2026-12-18` K=310.0 delta=-0.15869243443012238 score=70.9586 EV=187.68 cost=31000.0 cost_basis=assignment_capital_required credit=320.0000047683716 eligibility=diagnostic_only
  - Lowest comparison cost: `AAPL` `2027-01-15` K=5.0 value=500.0 basis=assignment_capital_required credit=None eligibility=diagnostic_only

## Candidate Coverage

- Tickers represented: 1
- `AAPL`: 1164 candidates; expiries=2026-12-11, 2026-12-18, 2026-12-24, 2027-01-15; strategies={'long_call': 291, 'short_call': 291, 'long_put': 291, 'short_put': 291}

## Market Data Quality By Key

- `AAPL:2026-12-11`: type=1; Greeks=93.65%; IV=93.65%; two_sided=110; liquidity_ticks=126
- `AAPL:2026-12-18`: type=1; Greeks=88.73%; IV=88.73%; two_sided=156; liquidity_ticks=196
- `AAPL:2026-12-24`: type=1; Greeks=96.55%; IV=96.55%; two_sided=52; liquidity_ticks=58
- `AAPL:2027-01-15`: type=1; Greeks=95.88%; IV=95.88%; two_sided=162; liquidity_ticks=193

## Module 42 Forecast Context By Key

- `AAPL:2026-12-11`: status=available; forecast=24.26%; source=daily_ohlcv_plus_option_chain_iv
- `AAPL:2026-12-18`: status=available; forecast=24.41%; source=daily_ohlcv_plus_option_chain_iv
- `AAPL:2026-12-24`: status=available; forecast=24.44%; source=daily_ohlcv_plus_option_chain_iv
- `AAPL:2027-01-15`: status=available; forecast=24.23%; source=daily_ohlcv_plus_option_chain_iv
