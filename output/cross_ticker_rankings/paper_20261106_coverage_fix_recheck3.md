# Cross-Ticker Ranking (Read-Only)

- Generated: 2026-11-06T03:36:57.434234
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
- Diagnostic model EV coverage: 948/1164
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

- Market data: {'data_type': 'Live', 'code': 1, 'is_rth': True, 'timestamp': '2026-11-05T19:37:57.370723+00:00'}
- Underlying prices: {'AAPL': 343.93}

## Ranked Rows

1. `AAPL` `2026-12-18` `short_put` strategy_rank=1/291 score=70.7544 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
2. `AAPL` `2027-01-15` `short_put` strategy_rank=2/291 score=70.4961 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
3. `AAPL` `2027-01-15` `long_put` strategy_rank=1/291 score=69.0986 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
4. `AAPL` `2026-12-18` `long_put` strategy_rank=4/291 score=66.8627 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
5. `AAPL` `2026-12-11` `short_put` strategy_rank=13/291 score=66.7158 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
6. `AAPL` `2026-12-18` `long_call` strategy_rank=1/291 score=66.4035 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
7. `AAPL` `2027-01-15` `short_call` strategy_rank=2/291 score=65.406 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
8. `AAPL` `2026-12-11` `long_call` strategy_rank=14/291 score=60.2307 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
9. `AAPL` `2026-12-11` `short_call` strategy_rank=15/291 score=59.0434 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
10. `AAPL` `2026-12-24` `long_put` strategy_rank=49/291 score=53.1093 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
11. `AAPL` `2026-12-24` `long_call` strategy_rank=144/291 score=52.4713 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
12. `AAPL` `2026-12-24` `short_call` strategy_rank=102/291 score=50.9993 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation

## Strategy Leaderboards (separate scores)

- `long_call`: rows=291; reviewable=0; diagnostic_only=291; top_score=66.4035 top=AAPL 2026-12-18
  - Top 1: `AAPL` `2026-12-18` K=350.0 delta=0.46057000756263733 score=66.4035 EV=23.51 cost=1025.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Top 2: `AAPL` `2027-01-15` K=350.0 delta=0.487392395734787 score=65.7573 EV=39.25 cost=1395.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Top 3: `AAPL` `2026-12-18` K=345.0 delta=0.5239613652229309 score=65.7179 EV=34.32 cost=1285.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Lowest comparison cost: `AAPL` `2026-12-18` K=600.0 value=2.0 basis=premium_debit credit=None eligibility=diagnostic_only
- `long_put`: rows=291; reviewable=0; diagnostic_only=291; top_score=69.0986 top=AAPL 2027-01-15
  - Top 1: `AAPL` `2027-01-15` K=350.0 delta=-0.5253646969795227 score=69.0986 EV=353.92 cost=1750.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Top 2: `AAPL` `2027-01-15` K=345.0 delta=-0.4711425304412842 score=68.6372 EV=255.7 cost=1510.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Top 3: `AAPL` `2027-01-15` K=355.0 delta=-0.5810380578041077 score=68.4762 EV=446.88 cost=2025.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Lowest comparison cost: `AAPL` `2027-01-15` K=100.0 value=1.0 basis=premium_debit credit=None eligibility=diagnostic_only
- `short_call`: rows=291; reviewable=0; diagnostic_only=291; top_score=66.2197 top=AAPL 2026-12-18
  - Top 1: `AAPL` `2026-12-18` K=365.0 delta=0.2662290036678314 score=66.2197 EV=64.1 cost=34393.0 cost_basis=covered_share_or_margin_requirement credit=430.0000190734863 eligibility=diagnostic_only
  - Top 2: `AAPL` `2027-01-15` K=375.0 delta=0.23407305777072906 score=65.406 EV=42.14 cost=34393.0 cost_basis=covered_share_or_margin_requirement credit=444.9999809265137 eligibility=diagnostic_only
  - Top 3: `AAPL` `2026-12-18` K=370.0 delta=0.208825945854187 score=65.0224 EV=26.95 cost=34393.0 cost_basis=covered_share_or_margin_requirement credit=309.99999046325684 eligibility=diagnostic_only
  - Lowest comparison cost: `AAPL` `2026-12-18` K=365.0 value=34393.0 basis=covered_share_or_margin_requirement credit=430.0000190734863 eligibility=diagnostic_only
- `short_put`: rows=291; reviewable=0; diagnostic_only=291; top_score=70.7544 top=AAPL 2026-12-18
  - Top 1: `AAPL` `2026-12-18` K=310.0 delta=-0.15391525626182556 score=70.7544 EV=175.63 cost=31000.0 cost_basis=assignment_capital_required credit=304.9999952316284 eligibility=diagnostic_only
  - Top 2: `AAPL` `2027-01-15` K=300.0 delta=-0.13672615587711334 score=70.4961 EV=188.69 cost=30000.0 cost_basis=assignment_capital_required credit=340.00000953674316 eligibility=diagnostic_only
  - Top 3: `AAPL` `2026-12-18` K=315.0 delta=-0.18340981006622314 score=69.9222 EV=185.35 cost=31500.0 cost_basis=assignment_capital_required credit=375.0 eligibility=diagnostic_only
  - Lowest comparison cost: `AAPL` `2027-01-15` K=5.0 value=500.0 basis=assignment_capital_required credit=None eligibility=diagnostic_only

## Candidate Coverage

- Tickers represented: 1
- `AAPL`: 1164 candidates; expiries=2026-12-11, 2026-12-18, 2026-12-24, 2027-01-15; strategies={'long_call': 291, 'short_call': 291, 'long_put': 291, 'short_put': 291}

## Market Data Quality By Key

- `AAPL:2026-12-11`: type=1; Greeks=84.13%; IV=84.13%; two_sided=106; liquidity_ticks=121
- `AAPL:2026-12-18`: type=1; Greeks=91.18%; IV=91.18%; two_sided=156; liquidity_ticks=197
- `AAPL:2026-12-24`: type=1; Greeks=100.0%; IV=100.0%; two_sided=51; liquidity_ticks=58
- `AAPL:2027-01-15`: type=1; Greeks=91.24%; IV=91.24%; two_sided=161; liquidity_ticks=160

## Module 42 Forecast Context By Key

- `AAPL:2026-12-11`: status=available; forecast=24.14%; source=daily_ohlcv_plus_option_chain_iv
- `AAPL:2026-12-18`: status=available; forecast=24.39%; source=daily_ohlcv_plus_option_chain_iv
- `AAPL:2026-12-24`: status=available; forecast=24.43%; source=daily_ohlcv_plus_option_chain_iv
- `AAPL:2027-01-15`: status=available; forecast=24.23%; source=daily_ohlcv_plus_option_chain_iv
