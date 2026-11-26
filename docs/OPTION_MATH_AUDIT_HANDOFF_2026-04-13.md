# Option Math Audit Handoff

Date: 2026-04-13
Timezone: Asia/Hong_Kong
Intended resume date: 2026-04-14

## Purpose

The immediate goal is not to split into executable option legs yet.

First confirm whether the current report math and option logic are trustworthy:

- option pricing logic
- Greeks
- implied volatility usage
- put-call parity handling
- American option treatment

Only after this is trustworthy should strike-leg decomposition and risk parameters be refined.

## Audited Report Baseline

Primary audited report:

- `D:\option_trading_system\output\AAPL\json\report_AAPL_20260413_213227.json`

Companion outputs from the same open-market run:

- `D:\option_trading_system\output\AAPL\report_AAPL_20260413_213227.txt`
- `D:\option_trading_system\output\AAPL\csv\report_AAPL_20260413_213227.csv`

Run context from that report:

- ticker: `AAPL`
- expiration: `2026-06-18`
- option chain source: `ibkr_snapshot`
- session type: `primary`
- current price: `259.51`
- trade recommendation: `TRADE`
- recommended strategy: `Bull Put Spread`
- alternative strategy observed in output: `Bear Call Spread`

Important note:

- A premarket run earlier on 2026-04-13 returned `NO_TRADE` because Module 22 skipped due to unreliable volume/OI.
- The audited report above is the later regular-session run and is the one used for math verification.

## Relevant Prior Fixes Already Done

These were completed before the audit and are part of the current baseline:

- Renamed duplicate wrapper module from `calculation_layer/module24_volatility_surface.py` to `calculation_layer/volatility_surface_compat.py`.
- Fixed `data_layer/data_fetcher.py` expiration extraction so yfinance `lastTradeDate` is no longer misread as expiration.
- Added regression coverage in `tests/test_yfinance_resilience.py`.
- Test suite previously passed: `126 passed`.

## Core Report Values Verified

ATM node used for verification:

- spot `S = 259.51`
- strike `K = 260.0`
- risk-free rate in raw report: `4.29` percent
- dividend yield in raw report: `0.004` decimal
- implied volatility in raw report: `27.36313629150391` percent
- trading days to expiration: `48`
- calendar days to expiration: `66`
- time used by pricing modules: `48 / 252 = 0.19047619047619047`

ATM option values from report:

- call mark `12.812750816345215`
- put mark `11.434470176696777`
- call delta `0.541252`
- put delta `-0.467643`
- call theta `-0.149732`
- put theta `-0.109401`
- call vega `0.448844`
- put vega `0.44792`
- call rho `0.24393`
- put rho `-0.198912`

## Unit-Normalization Chain Confirmed

The report displays percent-style values in raw data, but the pricing modules use decimal annualized inputs.

Confirmed paths:

- `main.py:1526-1540`
- `main.py:1532-1536`
- `data_layer/data_fetcher.py:5865-5888`

What was confirmed:

- `raw_data.risk_free_rate = 4.29` is a display/report value in percent form.
- `main.py` converts it to `0.0429` before Module 15-19 calculations.
- `raw_data.implied_volatility = 27.36...` is also percent form.
- `main.py` converts it to `0.2736...` before pricing/Greeks.
- This audited run uses trading-day basis, so time to expiration is `days_to_expiration / 252`.

## Independent Numerical Recalculation

Independent scripts were used to reproduce the report without relying on the repo pricing helpers.

### Dividend-Adjusted European BSM

Using:

- `S = 259.51`
- `K = 260.0`
- `r = 0.0429`
- `q = 0.004`
- `T = 0.19047619047619047`
- `sigma = 0.2736313629150391`

Independent BSM results:

- call European price: `13.040282`
- put European price: `11.612014`

Report Module 15 values:

- call European price: `13.0403`
- put European price: `11.6120`

Conclusion:

- BSM implementation matches standard dividend-adjusted formula to rounding precision.

### American CRR Binomial Recalculation

Independent CRR-style recomputation matched report Module 15 closely:

- call American price independent: `13.041256`
- call report Module 15: `13.0413`
- put American price independent: `11.763861`
- put report Module 15: `11.7639`

### American Greeks Recalculation

Independent recomputation versus report Module 16:

Call differences:

- delta diff: `0.000507`
- gamma diff: `-0.000023`
- theta diff: `0.002158` per day
- vega diff: `-0.000045`
- rho diff: `-0.000979`

Put differences:

- delta diff: `0.001993`
- gamma diff: `-0.000031`
- theta diff: `-0.001961` per day
- vega diff: `0.000114`
- rho diff: `-0.002860`

Conclusion:

- Differences are small and consistent with approximation, node layout, bump convention, and rounding.
- No evidence of a hard formula bug in core price/Greek outputs.

### Put-Call Parity Check

Using the same ATM node:

- market `C - P = 1.4250001907348633`
- theoretical `S * exp(-qT) - K * exp(-rT) = 1.4283`
- absolute difference: about `-0.0033`

Conclusion:

- This is a very small deviation.
- Dividend-adjusted parity handling is operationally sound.

## What Was Verified in Code

### Black-Scholes / Dividend Adjustment

Verified in:

- `calculation_layer/module15_black_scholes.py:195-196`
- `calculation_layer/module15_black_scholes.py:230-242`
- `calculation_layer/module15_black_scholes.py:284-286`
- `calculation_layer/module15_black_scholes.py:384-393`

Observed implementation:

- `S_adjusted = S * exp(-qT)`
- price formulas use `S_adjusted * N(d1)` and `K * exp(-rT)`
- discrete dividends are also handled by PV subtraction where applicable

Assessment:

- This matches standard Merton-style dividend-adjusted Black-Scholes logic.

### Greeks

Verified in:

- `calculation_layer/module16_greeks.py:198-201`
- `calculation_layer/module16_greeks.py:276-277`
- `calculation_layer/module16_greeks.py:335-347`
- `calculation_layer/module16_greeks.py:417`
- `calculation_layer/module16_greeks.py:533`

Observed implementation:

- delta includes `exp(-qT)`
- gamma includes `exp(-qT)`
- theta includes dividend term
- theta returned on daily basis using `/252`
- vega returned per 1 vol-point
- rho returned per 1 rate-point

Assessment:

- Conventions are internally consistent and reasonable for the intended reporting style.

### American Option Pricing

Verified in:

- `calculation_layer/american_option_pricer.py:133-139`
- `calculation_layer/american_option_pricer.py:160-182`
- `calculation_layer/american_option_pricer.py:231-232`
- `calculation_layer/american_option_pricer.py:299-300`

Observed implementation:

- CRR-style `u`, `d`, and risk-neutral `p`
- early exercise handled by `max(hold, exercise)`
- daily theta derived from tree and divided by `252`
- final American price protected to be at least European price

Assessment:

- This is a defensible way to handle American equity options.

### Implied Volatility Inversion

Verified in:

- `calculation_layer/module17_implied_volatility.py:24-25`
- `calculation_layer/module17_implied_volatility.py:170-194`
- `calculation_layer/module17_implied_volatility.py:286-415`

Observed implementation:

- Newton-Raphson iteration
- Brenner-Subrahmanyam initial guess
- fallback to bisection when vega is too small
- vega unit conversion is explicitly handled

Assessment:

- Numerical method choice is standard and defensible.

### Put-Call Parity

Verified in:

- `calculation_layer/module19_put_call_parity.py:240-259`
- `calculation_layer/module19_put_call_parity.py:275-276`

Observed implementation:

- uses `S * exp(-qT) - K * exp(-rT)` theoretical difference
- compares against actual `C - P`
- marks whether dividend adjustment is active

Assessment:

- Formula is correct for dividend-adjusted European parity.
- For market parity on American equity options the code correctly avoids claiming strict equality.

## Web Verification Summary

Primary external references consulted:

- Options Industry Council, Black-Scholes Formula  
  https://www.optionseducation.org/advancedconcepts/black-scholes-formula
- Options Industry Council, Delta  
  https://www.optionseducation.org/advancedconcepts/delta
- Options Industry Council, Theta  
  https://www.optionseducation.org/advancedconcepts/theta
- Options Industry Council, Vega  
  https://www.optionseducation.org/advancedconcepts/vega
- Options Industry Council, Put-Call Parity  
  https://www.optionseducation.org/advancedconcepts/put-call-parity
- Cboe, European-Style Option Implied Volatility Calculation Methodology  
  https://cdn.cboe.com/api/global/us_indices/governance/Cboe_European-Style_Option_%20Implied_Volatility_Calculation_%20Methodology.pdf
- FRED DGS10 series  
  https://fred.stlouisfed.org/series/DGS10
- Cox, Ross, Rubinstein (1979) binomial model paper  
  https://bpb-us-w2.wpmucdn.com/u.osu.edu/dist/7/36891/files/2017/07/CRR79-1yy8av8.pdf

Overall comparison result:

- Local core formulas are aligned with standard references.
- No formula mismatch was found in the audited pricing/Greek/parity path.

## Trust Assessment

### Trusted Now

These parts currently look trustworthy:

- Module 15 pricing math
- Module 16 Greeks math
- Module 17 IV inversion method
- Module 19 parity math
- time/rate/IV unit normalization for the audited run

### Not Yet Fully Trusted

These parts are not pure canonical option math and should still be treated as heuristic/modeling layers:

- `calculation_layer/module22_optimal_strike.py`
- `calculation_layer/strategy_recommendation.py`
- higher-level trade recommendation / ranking logic

Reasons:

- Module 22 uses `delta` as a win-probability proxy and builds expected-return scores from that.
- Strategy recommendation uses threshold rules for trend, support/resistance, IV regime, and simplified premium/spread assumptions.
- Example heuristic assumptions include:
  - `premium = current_price * 0.025`
  - `spread_width = current_price * 0.05`
  - IV regime thresholds like `iv_hv_ratio > 1.2`

Relevant code:

- `calculation_layer/module22_optimal_strike.py:1318`
- `calculation_layer/module22_optimal_strike.py:1371-1393`
- `calculation_layer/module22_optimal_strike.py:1446-1457`
- `calculation_layer/strategy_recommendation.py:103`
- `calculation_layer/strategy_recommendation.py:141`
- `calculation_layer/strategy_recommendation.py:211`
- `calculation_layer/strategy_recommendation.py:287`
- `calculation_layer/strategy_recommendation.py:315`

## Residual Risks Still Open

1. Risk-free rate term matching

- Current system uses FRED `DGS10` 10-year Treasury as the risk-free proxy.
- For an option expiring on 2026-06-18, this is acceptable as an approximation, but not term-optimized.
- A shorter-maturity Treasury or curve-based discount factor would be more exact.

2. Mark price versus chosen IV source

- The report uses IBKR ATM IV as the pricing volatility input.
- The actual ATM mark prices imply slightly lower volatility than the chosen ATM IV.
- This is not a formula bug by itself, but it means theoretical values can differ from current mark.

3. American market parity interpretation

- Strict equality is for European parity.
- For American equity options, parity is better treated as bounds rather than exact equality.
- The code mostly respects this, but future presentation should keep this distinction explicit.

4. Strategy recommendations are still heuristic

- Even if core math is correct, `Bull Put Spread` / `Bear Call Spread` recommendations are not yet mathematically "proven correct".
- They are model decisions built on custom rules.

## Operational Note

During a later ad hoc check of `get_risk_free_rate()`, local DataFetcher initialization attempted to connect with current local IBKR settings using port `4001` and mode `live`, and that connection failed.

This did not affect the already-generated audited AAPL report above.

Before tomorrow's live/paper re-run, confirm the local IBKR mode/port is the intended one for paper trading.

## Recommended Resume Plan For 2026-04-14

Resume in this order:

1. Re-open this handoff file and the audited AAPL JSON report.
2. Continue auditing the heuristic layer, not the core pricing layer.
3. Specifically inspect Module 22 and strategy recommendation logic and separate:
   - canonical option math
   - acceptable market heuristics
   - weak or oversimplified assumptions
4. Decide whether the report should be split into:
   - "math-verified outputs"
   - "heuristic trade suggestions"
5. If needed, perform one more regular-session paper run and compare:
   - mark-implied IV
   - chosen ATM IV
   - theoretical price drift across a few strikes, not just ATM

## Concrete Next Tasks

### Task 1: Audit Module 22 Deeply

Check whether these assumptions are acceptable or need to be rewritten:

- `delta` used as win probability
- `1 - abs(delta)` used for short put safety probability
- expected return formulation
- score weighting and bonus logic
- strike ranking dependence on liquidity/open interest/volume

Primary file:

- `D:\option_trading_system\calculation_layer\module22_optimal_strike.py`

### Task 2: Audit Strategy Recommendation Layer

Check whether the following are too simplified:

- trend + support/resistance + valuation threshold logic
- IV regime thresholds
- default premium assumption of `2.5%` of spot
- default spread width assumption of `5%` of spot

Primary file:

- `D:\option_trading_system\calculation_layer\strategy_recommendation.py`

### Task 3: Decide Reporting Separation

Potential improvement:

- Clearly label Modules 15-19 as formula-based math outputs
- Clearly label Module 22 and recommendation layers as heuristic/model-based outputs

This would make the report easier to trust and easier to explain.

### Task 4: Optional Precision Upgrade

Consider replacing the 10-year Treasury proxy with a shorter-maturity rate or curve-based discounting for near-dated equity options.

## Quick Resume References

Main report:

- `D:\option_trading_system\output\AAPL\json\report_AAPL_20260413_213227.json`

Main orchestration:

- `D:\option_trading_system\main.py`

Core math modules:

- `D:\option_trading_system\calculation_layer\module15_black_scholes.py`
- `D:\option_trading_system\calculation_layer\module16_greeks.py`
- `D:\option_trading_system\calculation_layer\module17_implied_volatility.py`
- `D:\option_trading_system\calculation_layer\american_option_pricer.py`
- `D:\option_trading_system\calculation_layer\module19_put_call_parity.py`

Heuristic modules to audit next:

- `D:\option_trading_system\calculation_layer\module22_optimal_strike.py`
- `D:\option_trading_system\calculation_layer\strategy_recommendation.py`

## Bottom-Line Status At End Of 2026-04-13

Status:

- Core option math for the audited AAPL report appears reliable.
- No hard pricing-formula error was found in Modules 15-19.
- The remaining trust question is mainly in the heuristic decision layer, not the mathematical pricing layer.
