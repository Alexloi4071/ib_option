# Cross-Ticker Ranking (Read-Only)

- Generated: 2026-11-06T01:50:32.726174
- Status: completed
- Tickers: AAPL
- Expiry requests: 4
- Snapshot successes: 4
- Candidate rows: 520
- Ranked rows: 16
- Ranking method: strategy_scoped_diagnostic_ev_feature_rank
- Ranking scope: within_strategy_only
- Strategy comparison: scores are not comparable across long call, long put, short call, and short put; each strategy has its own rank.
- Execution-eligible EV coverage: 0/520
- Diagnostic model EV coverage: 496/520
- Module 42 forecast coverage: 520/520 candidate rows
- Execution blocked: True

## IBKR Context

- Market data: {'data_type': 'Live', 'code': 1, 'is_rth': True, 'timestamp': '2026-11-05T17:51:24.648857+00:00'}
- Underlying prices: {'AAPL': 345.04}

## Ranked Rows

## Revalidation Scope

- Source artifact: output\cross_ticker_rankings\paper_20261106_strategy_rank_v2.json
- Live refresh: False
- Purpose: recomputed cost fields with current comparator; provider snapshot unchanged
- Warning: historical recheck; not current market guidance

1. `AAPL` `2026-12-18` `short_put` strategy_rank=1/130 score=70.8122 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
2. `AAPL` `2027-01-15` `short_put` strategy_rank=5/130 score=69.003 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
3. `AAPL` `2026-12-18` `long_put` strategy_rank=1/130 score=68.3871 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
4. `AAPL` `2027-01-15` `long_put` strategy_rank=2/130 score=67.0666 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
5. `AAPL` `2026-12-18` `long_call` strategy_rank=1/130 score=66.4052 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
6. `AAPL` `2026-12-18` `short_call` strategy_rank=1/130 score=65.9919 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
7. `AAPL` `2027-01-15` `long_call` strategy_rank=2/130 score=65.3469 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
8. `AAPL` `2027-01-15` `short_call` strategy_rank=3/130 score=63.9921 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
9. `AAPL` `2026-12-11` `short_put` strategy_rank=20/130 score=63.6986 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
10. `AAPL` `2026-12-11` `long_put` strategy_rank=12/130 score=62.457 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
11. `AAPL` `2026-12-11` `long_call` strategy_rank=13/130 score=60.6282 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
12. `AAPL` `2026-12-11` `short_call` strategy_rank=31/130 score=54.9784 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
13. `AAPL` `2026-12-24` `long_put` strategy_rank=36/130 score=53.5469 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
14. `AAPL` `2026-12-24` `short_put` strategy_rank=52/130 score=52.9859 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
15. `AAPL` `2026-12-24` `long_call` strategy_rank=57/130 score=51.8383 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
16. `AAPL` `2026-12-24` `short_call` strategy_rank=73/130 score=46.7214 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation

## Strategy Leaderboards (separate scores)

- `long_call`: rows=130; reviewable=0; diagnostic_only=130; top_score=66.4052 top=AAPL 2026-12-18
  - Top 1: `AAPL` `2026-12-18` K=350.0 delta=0.47103530168533325 score=66.4052 EV=38.76 cost=1060.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Top 2: `AAPL` `2027-01-15` K=350.0 delta=0.5022220015525818 score=65.3469 EV=33.08 cost=1460.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Top 3: `AAPL` `2027-01-15` K=345.0 delta=0.5534999966621399 score=64.4442 EV=45.33 cost=1730.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Lowest comparison cost: `AAPL` `2026-12-18` K=425.0 value=11.0 basis=premium_debit credit=None eligibility=diagnostic_only
- `long_put`: rows=130; reviewable=0; diagnostic_only=130; top_score=68.3871 top=AAPL 2026-12-18
  - Top 1: `AAPL` `2026-12-18` K=345.0 delta=-0.4701935052871704 score=68.3871 EV=140.51 cost=1190.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Top 2: `AAPL` `2027-01-15` K=350.0 delta=-0.5116260051727295 score=67.0666 EV=322.81 cost=1700.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Top 3: `AAPL` `2026-12-18` K=355.0 delta=-0.607934832572937 score=66.7007 EV=326.19 cost=1710.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Lowest comparison cost: `AAPL` `2026-12-18` K=260.0 value=51.0 basis=premium_debit credit=None eligibility=diagnostic_only
- `short_call`: rows=130; reviewable=0; diagnostic_only=130; top_score=65.9919 top=AAPL 2026-12-18
  - Top 1: `AAPL` `2026-12-18` K=365.0 delta=0.2740781009197235 score=65.9919 EV=65.67 cost=34504.0 cost_basis=covered_share_or_margin_requirement credit=450.0 eligibility=diagnostic_only
  - Top 2: `AAPL` `2026-12-18` K=370.0 delta=0.21762211620807648 score=65.1234 EV=26.89 cost=34504.0 cost_basis=covered_share_or_margin_requirement credit=325.0 eligibility=diagnostic_only
  - Top 3: `AAPL` `2027-01-15` K=370.0 delta=0.28962185978889465 score=63.9921 EV=97.33 cost=34504.0 cost_basis=covered_share_or_margin_requirement credit=605.0000190734863 eligibility=diagnostic_only
  - Lowest comparison cost: `AAPL` `2026-12-18` K=365.0 value=34504.0 basis=covered_share_or_margin_requirement credit=450.0 eligibility=diagnostic_only
- `short_put`: rows=130; reviewable=0; diagnostic_only=130; top_score=70.8122 top=AAPL 2026-12-18
  - Top 1: `AAPL` `2026-12-18` K=305.0 delta=-0.12168669700622559 score=70.8122 EV=159.74 cost=30500.0 cost_basis=assignment_capital_required credit=235.99998950958252 eligibility=diagnostic_only
  - Top 2: `AAPL` `2026-12-18` K=310.0 delta=-0.14622026681900024 score=70.8009 EV=173.24 cost=31000.0 cost_basis=assignment_capital_required credit=290.00000953674316 eligibility=diagnostic_only
  - Top 3: `AAPL` `2026-12-18` K=295.0 delta=-0.08335541933774948 score=70.1456 EV=130.11 cost=29500.0 cost_basis=assignment_capital_required credit=159.0000033378601 eligibility=diagnostic_only
  - Lowest comparison cost: `AAPL` `2027-01-15` K=260.0 value=26000.0 basis=assignment_capital_required credit=75.0 eligibility=diagnostic_only

## Candidate Coverage

- Tickers represented: 1
- `AAPL`: 520 candidates; expiries=2026-12-11, 2026-12-18, 2026-12-24, 2027-01-15; strategies={'long_call': 130, 'short_call': 130, 'long_put': 130, 'short_put': 130}

## Market Data Quality By Key

- `AAPL:2026-12-11`: type=1; Greeks=100.0%; IV=100.0%; two_sided=68; liquidity_ticks=68
- `AAPL:2026-12-18`: type=1; Greeks=85.71%; IV=85.71%; two_sided=67; liquidity_ticks=61
- `AAPL:2026-12-24`: type=1; Greeks=100.0%; IV=100.0%; two_sided=49; liquidity_ticks=58
- `AAPL:2027-01-15`: type=1; Greeks=51.56%; IV=51.56%; two_sided=64; liquidity_ticks=46

## Module 42 Forecast Context By Key

- `AAPL:2026-12-11`: status=available; forecast=23.95%; source=daily_ohlcv_plus_option_chain_iv
- `AAPL:2026-12-18`: status=available; forecast=24.23%; source=daily_ohlcv_plus_option_chain_iv
- `AAPL:2026-12-24`: status=available; forecast=24.27%; source=daily_ohlcv_plus_option_chain_iv
- `AAPL:2027-01-15`: status=available; forecast=24.12%; source=daily_ohlcv_plus_option_chain_iv
