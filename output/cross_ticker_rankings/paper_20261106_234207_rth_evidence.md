# Cross-Ticker Ranking (Read-Only)

- Generated: 2026-11-06T23:42:10.725916
- Status: completed
- Tickers: AAPL
- Expiry requests: 4
- Snapshot successes: 4
- Candidate rows: 1252
- Ranked rows: 3
- Ranking method: strategy_scoped_diagnostic_ev_feature_rank
- Ranking scope: within_strategy_only
- Strike scan scope: all_listed
- Full strike coverage: 4/4 snapshots
- Strategy comparison: scores are not comparable across long call, long put, short call, and short put; each strategy has its own rank.
- Execution-eligible EV coverage: 0/1252
- Diagnostic model EV coverage: 814/1252
- Module 42 forecast coverage: 1252/1252 candidate rows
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

- Market data: {'data_type': 'Live', 'code': 1, 'is_rth': True, 'timestamp': '2026-11-06T15:43:23.480451+00:00'}
- Underlying prices: {'AAPL': 344.01}

## Ranked Rows

1. `AAPL` `2026-12-18` `short_put` strategy_rank=1/313 score=70.6494 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
2. `AAPL` `2027-01-15` `long_put` strategy_rank=1/313 score=68.6671 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
3. `AAPL` `2026-12-11` `short_call` strategy_rank=8/313 score=62.4966 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation

## Strategy Leaderboards (separate scores)

- `long_call`: rows=313; reviewable=0; diagnostic_only=313; top_score=65.4469 top=AAPL 2026-12-18
  - Top 1: `AAPL` `2026-12-18` K=345.0 delta=0.5216092467308044 score=65.4469 EV=40.58 cost=1245.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Top 2: `AAPL` `2027-01-15` K=345.0 delta=0.540910005569458 score=65.3701 EV=53.09 cost=1625.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Top 3: `AAPL` `2027-01-15` K=350.0 delta=0.48752331733703613 score=65.0902 EV=30.15 cost=1370.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Lowest comparison cost: `AAPL` `2026-12-18` K=600.0 value=2.0 basis=premium_debit credit=None eligibility=diagnostic_only
- `long_put`: rows=313; reviewable=0; diagnostic_only=313; top_score=68.6671 top=AAPL 2027-01-15
  - Top 1: `AAPL` `2027-01-15` K=345.0 delta=-0.4711329936981201 score=68.6671 EV=249.05 cost=1475.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Top 2: `AAPL` `2027-01-15` K=350.0 delta=-0.5258253216743469 score=68.664 EV=336.79 cost=1725.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Top 3: `AAPL` `2026-12-18` K=345.0 delta=-0.48206257820129395 score=67.8799 EV=152.86 cost=1210.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Lowest comparison cost: `AAPL` `2026-12-18` K=105.0 value=1.0 basis=premium_debit credit=None eligibility=diagnostic_only
- `short_call`: rows=313; reviewable=0; diagnostic_only=313; top_score=64.8076 top=AAPL 2026-12-18
  - Top 1: `AAPL` `2026-12-18` K=365.0 delta=0.25530707836151123 score=64.8076 EV=47.1 cost=34401.0 cost_basis=covered_share_or_margin_requirement credit=395.0000047683716 eligibility=diagnostic_only
  - Top 2: `AAPL` `2027-01-15` K=375.0 delta=0.22952492535114288 score=64.6131 EV=46.07 cost=34401.0 cost_basis=covered_share_or_margin_requirement credit=430.0000190734863 eligibility=diagnostic_only
  - Top 3: `AAPL` `2026-12-18` K=370.0 delta=0.19902406632900238 score=64.0072 EV=20.2 cost=34401.0 cost_basis=covered_share_or_margin_requirement credit=285.9999895095825 eligibility=diagnostic_only
  - Lowest comparison cost: `AAPL` `2026-12-18` K=365.0 value=34401.0 basis=covered_share_or_margin_requirement credit=395.0000047683716 eligibility=diagnostic_only
- `short_put`: rows=313; reviewable=0; diagnostic_only=313; top_score=70.6494 top=AAPL 2026-12-18
  - Top 1: `AAPL` `2026-12-18` K=305.0 delta=-0.12134068459272385 score=70.6494 EV=153.38 cost=30500.0 cost_basis=assignment_capital_required credit=228.99999618530273 eligibility=diagnostic_only
  - Top 2: `AAPL` `2027-01-15` K=300.0 delta=-0.1311040222644806 score=70.5381 EV=181.54 cost=30000.0 cost_basis=assignment_capital_required credit=320.0000047683716 eligibility=diagnostic_only
  - Top 3: `AAPL` `2026-12-18` K=310.0 delta=-0.14608781039714813 score=70.0503 EV=163.24 cost=31000.0 cost_basis=assignment_capital_required credit=279.9999952316284 eligibility=diagnostic_only
  - Lowest comparison cost: `AAPL` `2027-01-15` K=5.0 value=500.0 basis=assignment_capital_required credit=None eligibility=diagnostic_only

## Candidate Coverage

- Tickers represented: 1
- `AAPL`: 1252 candidates; expiries=2026-12-11, 2026-12-18, 2026-12-24, 2027-01-15; strategies={'long_call': 313, 'short_call': 313, 'long_put': 313, 'short_put': 313}

## Market Data Quality By Key

- `AAPL:2026-12-11`: type=1; Greeks=95.24%; IV=95.24%; two_sided=109; liquidity_ticks=124
- `AAPL:2026-12-18`: type=1; Greeks=100.0%; IV=100.0%; two_sided=157; liquidity_ticks=203
- `AAPL:2026-12-24`: type=1; Greeks=97.06%; IV=97.06%; two_sided=78; liquidity_ticks=100
- `AAPL:2027-01-15`: type=1; Greeks=94.33%; IV=94.33%; two_sided=167; liquidity_ticks=185

## Module 42 Forecast Context By Key

- `AAPL:2026-12-11`: status=available; forecast=23.78%; source=daily_ohlcv_plus_option_chain_iv
- `AAPL:2026-12-18`: status=available; forecast=24.02%; source=daily_ohlcv_plus_option_chain_iv
- `AAPL:2026-12-24`: status=available; forecast=24.56%; source=daily_ohlcv_plus_option_chain_iv
- `AAPL:2027-01-15`: status=available; forecast=23.87%; source=daily_ohlcv_plus_option_chain_iv
