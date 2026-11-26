# Cross-Ticker Ranking (Read-Only)

- Generated: 2026-11-06T02:35:13.845547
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
- Diagnostic model EV coverage: 498/512
- Module 42 forecast coverage: 512/512 candidate rows
- Execution blocked: True

## Expiration Selection

- Mode: ibkr_listed_default
- Calendar-day window: 30 to 90
- Selected expirations: 2026-12-11, 2026-12-18, 2026-12-24, 2027-01-15
- Expiry provider: ibkr_secdef_opt_params

## IBKR Context

- Market data: {'data_type': 'Live', 'code': 1, 'is_rth': True, 'timestamp': '2026-11-05T18:35:53.117538+00:00'}
- Underlying prices: {'AAPL': 342.255}

## Ranked Rows

1. `AAPL` `2026-12-18` `short_put` strategy_rank=1/128 score=72.7235 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
2. `AAPL` `2027-01-15` `short_put` strategy_rank=4/128 score=71.0313 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
3. `AAPL` `2027-01-15` `long_put` strategy_rank=1/128 score=68.9043 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
4. `AAPL` `2026-12-11` `short_call` strategy_rank=14/128 score=59.2798 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation
5. `AAPL` `2026-12-24` `long_call` strategy_rank=59/128 score=51.6258 source=ibkr_snapshot eligibility=diagnostic_only disposition=do_not_treat_as_trade_recommendation

## Strategy Leaderboards (separate scores)

- `long_call`: rows=128; reviewable=0; diagnostic_only=128; top_score=64.4056 top=AAPL 2026-12-18
  - Top 1: `AAPL` `2026-12-18` K=340.0 delta=0.5665237307548523 score=64.4056 EV=42.05 cost=1495.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Top 2: `AAPL` `2027-01-15` K=350.0 delta=0.47133782505989075 score=63.1867 EV=12.92 cost=1350.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Top 3: `AAPL` `2026-12-18` K=345.0 delta=0.5036817789077759 score=62.9325 EV=28.38 cost=1210.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Lowest comparison cost: `AAPL` `2026-12-18` K=425.0 value=11.0 basis=premium_debit credit=None eligibility=diagnostic_only
- `long_put`: rows=128; reviewable=0; diagnostic_only=128; top_score=68.9043 top=AAPL 2027-01-15
  - Top 1: `AAPL` `2027-01-15` K=345.0 delta=-0.4869680106639862 score=68.9043 EV=277.35 cost=1610.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Top 2: `AAPL` `2026-12-18` K=345.0 delta=-0.5039756894111633 score=68.6143 EV=182.92 cost=1345.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Top 3: `AAPL` `2026-12-18` K=350.0 delta=-0.574430525302887 score=68.3153 EV=284.19 cost=1600.0 cost_basis=premium_debit credit=None eligibility=diagnostic_only
  - Lowest comparison cost: `AAPL` `2026-12-11` K=260.0 value=52.0 basis=premium_debit credit=None eligibility=diagnostic_only
- `short_call`: rows=128; reviewable=0; diagnostic_only=128; top_score=66.383 top=AAPL 2027-01-15
  - Top 1: `AAPL` `2027-01-15` K=370.0 delta=0.2698397636413574 score=66.383 EV=99.63 cost=34225.5 cost_basis=covered_share_or_margin_requirement credit=565.0000095367432 eligibility=diagnostic_only
  - Top 2: `AAPL` `2026-12-18` K=365.0 delta=0.2465447187423706 score=65.4731 EV=54.77 cost=34225.5 cost_basis=covered_share_or_margin_requirement credit=400.0 eligibility=diagnostic_only
  - Top 3: `AAPL` `2027-01-15` K=375.0 delta=0.22648856043815613 score=65.4457 EV=46.82 cost=34225.5 cost_basis=covered_share_or_margin_requirement credit=430.0000190734863 eligibility=diagnostic_only
  - Lowest comparison cost: `AAPL` `2027-01-15` K=370.0 value=34225.5 basis=covered_share_or_margin_requirement credit=565.0000095367432 eligibility=diagnostic_only
- `short_put`: rows=128; reviewable=0; diagnostic_only=128; top_score=72.7235 top=AAPL 2026-12-18
  - Top 1: `AAPL` `2026-12-18` K=300.0 delta=-0.11568187922239304 score=72.7235 EV=171.63 cost=30000.0 cost_basis=assignment_capital_required credit=238.0000114440918 eligibility=diagnostic_only
  - Top 2: `AAPL` `2026-12-18` K=320.0 delta=-0.23382088541984558 score=72.1773 EV=212.67 cost=32000.0 cost_basis=assignment_capital_required credit=519.9999809265137 eligibility=diagnostic_only
  - Top 3: `AAPL` `2026-12-18` K=290.0 delta=-0.08029644936323166 score=71.0791 EV=135.32 cost=29000.0 cost_basis=assignment_capital_required credit=160.0000023841858 eligibility=diagnostic_only
  - Lowest comparison cost: `AAPL` `2027-01-15` K=260.0 value=26000.0 basis=assignment_capital_required credit=92.00000166893005 eligibility=diagnostic_only

## Candidate Coverage

- Tickers represented: 1
- `AAPL`: 512 candidates; expiries=2026-12-11, 2026-12-18, 2026-12-24, 2027-01-15; strategies={'long_call': 128, 'short_call': 128, 'long_put': 128, 'short_put': 128}

## Market Data Quality By Key

- `AAPL:2026-12-11`: type=1; Greeks=91.18%; IV=91.18%; two_sided=68; liquidity_ticks=68
- `AAPL:2026-12-18`: type=1; Greeks=91.18%; IV=91.18%; two_sided=67; liquidity_ticks=65
- `AAPL:2026-12-24`: type=1; Greeks=100.0%; IV=100.0%; two_sided=52; liquidity_ticks=58
- `AAPL:2027-01-15`: type=1; Greeks=79.03%; IV=79.03%; two_sided=62; liquidity_ticks=53

## Module 42 Forecast Context By Key

- `AAPL:2026-12-11`: status=available; forecast=24.59%; source=daily_ohlcv_plus_option_chain_iv
- `AAPL:2026-12-18`: status=available; forecast=24.78%; source=daily_ohlcv_plus_option_chain_iv
- `AAPL:2026-12-24`: status=available; forecast=24.80%; source=daily_ohlcv_plus_option_chain_iv
- `AAPL:2027-01-15`: status=available; forecast=24.53%; source=daily_ohlcv_plus_option_chain_iv
