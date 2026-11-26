# Cross-Ticker Ranking (Read-Only)

- Generated: 2026-11-06T03:21:28.649561
- Status: completed
- Tickers: AAPL
- Expiry requests: 4
- Snapshot successes: 4
- Candidate rows: 1164
- Ranked rows: 12
- Ranking method: strategy_scoped_diagnostic_ev_feature_rank
- Ranking scope: within_strategy_only
- Strike scan scope: all_listed
- Full strike coverage: 4/4 snapshots
- Strategy comparison: scores are not comparable across long call, long put, short call, and short put; each strategy has its own rank.
- Execution-eligible EV coverage: 0/1164
- Diagnostic model EV coverage: 956/1164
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

- Market data: {'data_type': 'Live', 'code': 1, 'is_rth': True, 'timestamp': '2026-11-05T19:22:23.309315+00:00'}
- Underlying prices: {'AAPL': 343.33}

## Ranked Rows

1. `AAPL` `2026-12-18` `short_put` strategy_rank=1/291 score=70.6391 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
2. `AAPL` `2027-01-15` `short_put` strategy_rank=2/291 score=70.3694 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
3. `AAPL` `2026-12-11` `short_put` strategy_rank=3/291 score=69.9578 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
4. `AAPL` `2027-01-15` `long_put` strategy_rank=1/291 score=69.1825 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
5. `AAPL` `2026-12-18` `short_call` strategy_rank=1/291 score=68.0321 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
6. `AAPL` `2027-01-15` `short_call` strategy_rank=2/291 score=66.5397 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
7. `AAPL` `2026-12-18` `long_call` strategy_rank=1/291 score=66.3612 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
8. `AAPL` `2026-12-11` `short_call` strategy_rank=8/291 score=63.0861 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
9. `AAPL` `2026-12-11` `long_put` strategy_rank=15/291 score=59.1881 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
10. `AAPL` `2026-12-24` `long_put` strategy_rank=31/291 score=54.7786 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
11. `AAPL` `2026-12-24` `long_call` strategy_rank=152/291 score=51.5021 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
12. `AAPL` `2026-12-24` `long_call` strategy_rank=181/291 score=51.0597 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation

## Strategy Leaderboards (separate scores)

- `long_call`: rows=291; reviewable=0; diagnostic_only=291; top_score=66.3612 top=AAPL 2026-12-18
  - Top 1: `AAPL` `2026-12-18` K=350.0 delta=0.4533349871635437 score=66.3612 EV=10.11 cost=1005.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Top 2: `AAPL` `2027-01-15` K=350.0 delta=0.48452699184417725 score=65.6288 EV=19.87 cost=1375.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Top 3: `AAPL` `2027-01-15` K=345.0 delta=0.5361279845237732 score=64.7248 EV=29.46 cost=1640.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Lowest comparison cost: `AAPL` `2026-12-18` K=600.0 value=2.0 basis=premium_debit credit=None eligibility=diagnostic_only
- `long_put`: rows=291; reviewable=0; diagnostic_only=291; top_score=69.1825 top=AAPL 2027-01-15
  - Top 1: `AAPL` `2027-01-15` K=345.0 delta=-0.47435513138771057 score=69.1825 EV=269.48 cost=1525.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Top 2: `AAPL` `2027-01-15` K=350.0 delta=-0.5289580225944519 score=66.575 EV=370.23 cost=1765.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Top 3: `AAPL` `2027-01-15` K=355.0 delta=-0.584734320640564 score=66.0013 EV=472.97 cost=2035.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Lowest comparison cost: `AAPL` `2026-12-18` K=105.0 value=1.0 basis=premium_debit credit=None eligibility=diagnostic_only
- `short_call`: rows=291; reviewable=0; diagnostic_only=291; top_score=68.0321 top=AAPL 2026-12-18
  - Top 1: `AAPL` `2026-12-18` K=370.0 delta=0.20633600652217865 score=68.0321 EV=39.21 cost=34333.0 cost_basis=covered_share_or_margin_requirement credit=309.99999046325684 eligibility=diagnostic_only
  - Top 2: `AAPL` `2027-01-15` K=370.0 delta=0.2785789966583252 score=66.5397 EV=98.71 cost=34333.0 cost_basis=covered_share_or_margin_requirement credit=569.9999809265137 eligibility=diagnostic_only
  - Top 3: `AAPL` `2026-12-18` K=365.0 delta=0.26210498809814453 score=66.4192 EV=72.79 cost=34333.0 cost_basis=covered_share_or_margin_requirement credit=425.0 eligibility=diagnostic_only
  - Lowest comparison cost: `AAPL` `2026-12-18` K=370.0 value=34333.0 basis=covered_share_or_margin_requirement credit=309.99999046325684 eligibility=diagnostic_only
- `short_put`: rows=291; reviewable=0; diagnostic_only=291; top_score=70.6391 top=AAPL 2026-12-18
  - Top 1: `AAPL` `2026-12-18` K=310.0 delta=-0.15407496690750122 score=70.6391 EV=175.83 cost=31000.0 cost_basis=assignment_capital_required credit=309.99999046325684 eligibility=diagnostic_only
  - Top 2: `AAPL` `2027-01-15` K=300.0 delta=-0.13629378378391266 score=70.3694 EV=185.41 cost=30000.0 cost_basis=assignment_capital_required credit=340.00000953674316 eligibility=diagnostic_only
  - Top 3: `AAPL` `2026-12-11` K=310.0 delta=-0.14107534289360046 score=69.9578 EV=165.47 cost=31000.0 cost_basis=assignment_capital_required credit=258.99999141693115 eligibility=diagnostic_only
  - Lowest comparison cost: `AAPL` `2027-01-15` K=5.0 value=500.0 basis=assignment_capital_required credit=None eligibility=diagnostic_only

## Candidate Coverage

- Tickers represented: 1
- `AAPL`: 1164 candidates; expiries=2026-12-11, 2026-12-18, 2026-12-24, 2027-01-15; strategies={'long_call': 291, 'short_call': 291, 'long_put': 291, 'short_put': 291}

## Market Data Quality By Key

- `AAPL:2026-12-11`: type=1; Greeks=98.41%; IV=98.41%; two_sided=110; liquidity_ticks=112
- `AAPL:2026-12-18`: type=1; Greeks=83.33%; IV=83.33%; two_sided=156; liquidity_ticks=185
- `AAPL:2026-12-24`: type=1; Greeks=81.03%; IV=81.03%; two_sided=51; liquidity_ticks=58
- `AAPL:2027-01-15`: type=1; Greeks=91.75%; IV=91.75%; two_sided=161; liquidity_ticks=192

## Module 42 Forecast Context By Key

- `AAPL:2026-12-11`: status=available; forecast=24.12%; source=daily_ohlcv_plus_option_chain_iv
- `AAPL:2026-12-18`: status=available; forecast=24.36%; source=daily_ohlcv_plus_option_chain_iv
- `AAPL:2026-12-24`: status=available; forecast=24.43%; source=daily_ohlcv_plus_option_chain_iv
- `AAPL:2027-01-15`: status=available; forecast=24.15%; source=daily_ohlcv_plus_option_chain_iv
