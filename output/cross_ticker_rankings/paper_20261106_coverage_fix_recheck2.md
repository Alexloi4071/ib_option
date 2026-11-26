# Cross-Ticker Ranking (Read-Only)

- Generated: 2026-11-06T03:26:20.403449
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
- Diagnostic model EV coverage: 682/1164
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

- Market data: {'data_type': 'Live', 'code': 1, 'is_rth': True, 'timestamp': '2026-11-05T19:27:05.330656+00:00'}
- Underlying prices: {'AAPL': 343.48}

## Ranked Rows

1. `AAPL` `2026-12-18` `short_put` strategy_rank=1/291 score=70.9188 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
2. `AAPL` `2027-01-15` `short_put` strategy_rank=6/291 score=67.6479 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
3. `AAPL` `2026-12-18` `long_put` strategy_rank=1/291 score=66.8246 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
4. `AAPL` `2026-12-11` `short_put` strategy_rank=7/291 score=66.7942 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
5. `AAPL` `2027-01-15` `long_put` strategy_rank=2/291 score=66.3919 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
6. `AAPL` `2026-12-11` `short_call` strategy_rank=1/291 score=59.6395 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
7. `AAPL` `2026-12-11` `long_call` strategy_rank=1/291 score=56.8608 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
8. `AAPL` `2026-12-18` `long_call` strategy_rank=4/291 score=54.9896 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
9. `AAPL` `2027-01-15` `short_call` strategy_rank=5/291 score=54.5142 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
10. `AAPL` `2026-12-24` `long_put` strategy_rank=26/291 score=54.0925 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
11. `AAPL` `2026-12-24` `long_call` strategy_rank=63/291 score=52.1315 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
12. `AAPL` `2026-12-24` `short_call` strategy_rank=61/291 score=48.6649 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation

## Strategy Leaderboards (separate scores)

- `long_call`: rows=291; reviewable=0; diagnostic_only=291; top_score=56.8608 top=AAPL 2026-12-11
  - Top 1: `AAPL` `2026-12-11` K=345.0 delta=0.5126115679740906 score=56.8608 EV=-5.35 cost=1165.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Top 2: `AAPL` `2026-12-11` K=355.0 delta=0.366635799407959 score=55.9261 EV=-19.8 cost=695.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Top 3: `AAPL` `2026-12-11` K=340.0 delta=0.5824053883552551 score=55.1203 EV=-85.72 cost=1555.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Lowest comparison cost: `AAPL` `2026-12-18` K=600.0 value=2.0 basis=premium_debit credit=None eligibility=diagnostic_only
- `long_put`: rows=291; reviewable=0; diagnostic_only=291; top_score=66.8246 top=AAPL 2026-12-18
  - Top 1: `AAPL` `2026-12-18` K=355.0 delta=-0.6283508539199829 score=66.8246 EV=358.95 cost=1800.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Top 2: `AAPL` `2027-01-15` K=350.0 delta=-0.530756413936615 score=66.3919 EV=351.22 cost=1780.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Top 3: `AAPL` `2027-01-15` K=340.0 delta=-0.42463329434394836 score=66.3808 EV=159.54 cost=1325.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Lowest comparison cost: `AAPL` `2027-01-15` K=100.0 value=1.0 basis=premium_debit credit=None eligibility=diagnostic_only
- `short_call`: rows=291; reviewable=0; diagnostic_only=291; top_score=59.6395 top=AAPL 2026-12-11
  - Top 1: `AAPL` `2026-12-11` K=360.0 delta=0.29582399129867554 score=59.6395 EV=70.36 cost=34348.0 cost_basis=covered_share_or_margin_requirement credit=450.0 eligibility=diagnostic_only
  - Top 2: `AAPL` `2026-12-11` K=365.0 delta=0.22897669672966003 score=56.0201 EV=13.41 cost=34348.0 cost_basis=covered_share_or_margin_requirement credit=300.0 eligibility=diagnostic_only
  - Top 3: `AAPL` `2026-12-11` K=375.0 delta=0.12428440153598785 score=55.9564 EV=-12.19 cost=34348.0 cost_basis=covered_share_or_margin_requirement credit=142.99999475479126 eligibility=diagnostic_only
  - Lowest comparison cost: `AAPL` `2026-12-11` K=360.0 value=34348.0 basis=covered_share_or_margin_requirement credit=450.0 eligibility=diagnostic_only
- `short_put`: rows=291; reviewable=0; diagnostic_only=291; top_score=70.9188 top=AAPL 2026-12-18
  - Top 1: `AAPL` `2026-12-18` K=310.0 delta=-0.155746191740036 score=70.9188 EV=187.42 cost=31000.0 cost_basis=assignment_capital_required credit=320.0000047683716 eligibility=diagnostic_only
  - Top 2: `AAPL` `2026-12-18` K=315.0 delta=-0.18539932370185852 score=69.8026 EV=195.74 cost=31500.0 cost_basis=assignment_capital_required credit=390.00000953674316 eligibility=diagnostic_only
  - Top 3: `AAPL` `2026-12-18` K=320.0 delta=-0.22208771109580994 score=69.6181 EV=205.12 cost=32000.0 cost_basis=assignment_capital_required credit=480.0000190734863 eligibility=diagnostic_only
  - Lowest comparison cost: `AAPL` `2027-01-15` K=5.0 value=500.0 basis=assignment_capital_required credit=None eligibility=diagnostic_only

## Candidate Coverage

- Tickers represented: 1
- `AAPL`: 1164 candidates; expiries=2026-12-11, 2026-12-18, 2026-12-24, 2027-01-15; strategies={'long_call': 291, 'short_call': 291, 'long_put': 291, 'short_put': 291}

## Market Data Quality By Key

- `AAPL:2026-12-11`: type=1; Greeks=80.95%; IV=80.95%; two_sided=88; liquidity_ticks=79
- `AAPL:2026-12-18`: type=1; Greeks=87.75%; IV=87.75%; two_sided=117; liquidity_ticks=118
- `AAPL:2026-12-24`: type=1; Greeks=91.38%; IV=91.38%; two_sided=51; liquidity_ticks=58
- `AAPL:2027-01-15`: type=1; Greeks=91.75%; IV=91.75%; two_sided=85; liquidity_ticks=116

## Module 42 Forecast Context By Key

- `AAPL:2026-12-11`: status=available; forecast=24.15%; source=daily_ohlcv_plus_option_chain_iv
- `AAPL:2026-12-18`: status=available; forecast=24.35%; source=daily_ohlcv_plus_option_chain_iv
- `AAPL:2026-12-24`: status=available; forecast=24.42%; source=daily_ohlcv_plus_option_chain_iv
- `AAPL:2027-01-15`: status=available; forecast=24.20%; source=daily_ohlcv_plus_option_chain_iv
