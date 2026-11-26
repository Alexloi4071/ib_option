# Cross-Ticker Ranking (Read-Only)

- Generated: 2026-11-06T02:48:01.506806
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
- Diagnostic model EV coverage: 500/512
- Module 42 forecast coverage: 512/512 candidate rows
- Execution blocked: True

## Expiration Selection

- Mode: ibkr_listed_default
- Calendar-day window: 30 to 90
- Selected expirations: 2026-12-11, 2026-12-18, 2026-12-24, 2027-01-15
- Expiry provider: ibkr_secdef_opt_params

## IBKR Context

- Market data: {'data_type': 'Live', 'code': 1, 'is_rth': True, 'timestamp': '2026-11-05T18:48:30.829619+00:00'}
- Underlying prices: {'AAPL': 343.61}

## Ranked Rows

1. `AAPL` `2027-01-15` `short_put` strategy_rank=1/128 score=71.7725 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
2. `AAPL` `2026-12-18` `short_put` strategy_rank=2/128 score=71.1171 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
3. `AAPL` `2026-12-18` `long_put` strategy_rank=3/128 score=68.2041 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
4. `AAPL` `2026-12-11` `long_call` strategy_rank=41/128 score=56.0996 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
5. `AAPL` `2026-12-24` `short_call` strategy_rank=63/128 score=48.7121 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation

## Strategy Leaderboards (separate scores)

- `long_call`: rows=128; reviewable=0; diagnostic_only=128; top_score=66.3763 top=AAPL 2026-12-18
  - Top 1: `AAPL` `2026-12-18` K=350.0 delta=0.4546245038509369 score=66.3763 EV=13.25 cost=1020.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Top 2: `AAPL` `2026-12-18` K=345.0 delta=0.5202034711837769 score=65.6908 EV=27.13 cost=1275.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Top 3: `AAPL` `2026-12-18` K=340.0 delta=0.5822990536689758 score=64.6393 EV=41.02 cost=1570.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Lowest comparison cost: `AAPL` `2026-12-18` K=425.0 value=11.0 basis=premium_debit credit=None eligibility=diagnostic_only
- `long_put`: rows=128; reviewable=0; diagnostic_only=128; top_score=68.4535 top=AAPL 2027-01-15
  - Top 1: `AAPL` `2027-01-15` K=345.0 delta=-0.4735444188117981 score=68.4535 EV=245.02 cost=1540.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Top 2: `AAPL` `2027-01-15` K=355.0 delta=-0.5827729105949402 score=68.3632 EV=439.57 cost=2055.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Top 3: `AAPL` `2026-12-18` K=345.0 delta=-0.4870736598968506 score=68.2041 EV=155.65 cost=1270.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Lowest comparison cost: `AAPL` `2026-12-11` K=260.0 value=52.0 basis=premium_debit credit=None eligibility=diagnostic_only
- `short_call`: rows=128; reviewable=0; diagnostic_only=128; top_score=68.5612 top=AAPL 2027-01-15
  - Top 1: `AAPL` `2027-01-15` K=375.0 delta=0.2366189956665039 score=68.5612 EV=63.76 cost=34361.0 cost_basis=covered_share_or_margin_requirement credit=459.99999046325684 eligibility=diagnostic_only
  - Top 2: `AAPL` `2026-12-18` K=365.0 delta=0.26347941160202026 score=66.1564 EV=69.28 cost=34361.0 cost_basis=covered_share_or_margin_requirement credit=430.0000190734863 eligibility=diagnostic_only
  - Top 3: `AAPL` `2026-12-18` K=370.0 delta=0.20815281569957733 score=65.2008 EV=31.69 cost=34361.0 cost_basis=covered_share_or_margin_requirement credit=309.99999046325684 eligibility=diagnostic_only
  - Lowest comparison cost: `AAPL` `2027-01-15` K=375.0 value=34361.0 basis=covered_share_or_margin_requirement credit=459.99999046325684 eligibility=diagnostic_only
- `short_put`: rows=128; reviewable=0; diagnostic_only=128; top_score=71.7725 top=AAPL 2027-01-15
  - Top 1: `AAPL` `2027-01-15` K=310.0 delta=-0.18772949278354645 score=71.7725 EV=216.46 cost=31000.0 cost_basis=assignment_capital_required credit=500.0 eligibility=diagnostic_only
  - Top 2: `AAPL` `2026-12-18` K=305.0 delta=-0.13024698197841644 score=71.1171 EV=177.32 cost=30500.0 cost_basis=assignment_capital_required credit=265.00000953674316 eligibility=diagnostic_only
  - Top 3: `AAPL` `2026-12-18` K=310.0 delta=-0.1569170355796814 score=70.8964 EV=187.12 cost=31000.0 cost_basis=assignment_capital_required credit=320.0000047683716 eligibility=diagnostic_only
  - Lowest comparison cost: `AAPL` `2027-01-15` K=260.0 value=26000.0 basis=assignment_capital_required credit=89.99999761581421 eligibility=diagnostic_only

## Candidate Coverage

- Tickers represented: 1
- `AAPL`: 512 candidates; expiries=2026-12-11, 2026-12-18, 2026-12-24, 2027-01-15; strategies={'long_call': 128, 'short_call': 128, 'long_put': 128, 'short_put': 128}

## Market Data Quality By Key

- `AAPL:2026-12-11`: type=1; Greeks=98.53%; IV=98.53%; two_sided=68; liquidity_ticks=68
- `AAPL:2026-12-18`: type=1; Greeks=98.53%; IV=98.53%; two_sided=68; liquidity_ticks=68
- `AAPL:2026-12-24`: type=1; Greeks=100.0%; IV=100.0%; two_sided=52; liquidity_ticks=58
- `AAPL:2027-01-15`: type=1; Greeks=83.87%; IV=83.87%; two_sided=62; liquidity_ticks=62

## Module 42 Forecast Context By Key

- `AAPL:2026-12-11`: status=available; forecast=24.18%; source=daily_ohlcv_plus_option_chain_iv
- `AAPL:2026-12-18`: status=available; forecast=24.43%; source=daily_ohlcv_plus_option_chain_iv
- `AAPL:2026-12-24`: status=available; forecast=24.48%; source=daily_ohlcv_plus_option_chain_iv
- `AAPL:2027-01-15`: status=available; forecast=24.24%; source=daily_ohlcv_plus_option_chain_iv
