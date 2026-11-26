# Book-to-System Knowledge Transfer Plan

## 2026-11-16 來源身份更正（優先於下方歷史規畫）

本地 `Option_Volatility_n_Pricing_-_Sheldon_Natenberg.pdf` 第 2 頁及配套文字實為
Jay Kaeppel 的 *The Option Trader’s Guide to Probability, Volatility, and Timing*。
PDF SHA-256 `fd648d95ae8b0cb6c15874a2cfbc00a890a32032e3761a85fa4178db2d2b5579`。
因此下文 Natenberg 欄位是預期書目，不能視作本地原書已閱讀或規則已正確溯源。
已撤銷 runtime 的 Natenberg covered 宣稱，保留預期書目並附來源警告；相關規則本身仍須
對正確來源及數值證據另行覆核，這次不以更換書名冒充驗證。

本地有 8 個 PDF／7 份文字，而歷史規畫列 9 個來源；Hull 原書未在該資料夾找到，
McMillan PDF 前 4 頁沒有可擷取文字，尚未 OCR／逐頁驗證。其他檔案只核對部分前頁，
不等於全書重讀。證據：`output/verify/theta_basis_audit_20261116/book_pdf_identity.json`。

Date: 2026-05-07
Repo: `D:\option_trading_system`
Goal: transfer book knowledge, techniques, and decision logic into the live option-analysis system so that pricing accuracy, direction judgment, volatility judgment, trade selection, and prediction quality all improve in measurable ways.

## 1. Executive Summary

This document is not a generic book audit.

It is a system-oriented knowledge transfer plan that answers:

1. What are the 9 core books/references?
2. Which parts of those books are relevant to this system?
3. Which existing modules already contain those ideas?
4. Which parts are still missing from the live pipeline?
5. Which missing parts will most improve:
   - pricing accuracy
   - direction judgment
   - forecast accuracy
   - strategy selection accuracy
   - risk-control accuracy
6. How should each knowledge block be implemented and validated?

Important current truth:

- The local `book/` corpus is not read by the runtime today.
- `book/` is ignored by `.gitignore`.
- Therefore direct runtime book integration is still `0%`.
- Current book integration is manual and partial, mainly through:
  - `calculation_layer/strategy_recommendation.py`
  - `calculation_layer/module22_optimal_strike.py`
  - `calculation_layer/module29_short_option_analysis.py`
  - `calculation_layer/expected_value_engine.py`
  - `calculation_layer/module42_volatility_forecast.py`
  - `output_layer/report_generator.py`

So the correct statement is:

- the system already contains some book-inspired logic
- but the system has not yet completed the book-to-system transfer required for higher accuracy

## 2. The 9 Core Books / References

The 9-source set used in this transfer plan is:

| # | Source | Primary value to this system |
| --- | --- | --- |
| 1 | John Hull, *Options, Futures, and Other Derivatives* | Pricing correctness, Greeks consistency, American exercise, volatility surface, risk |
| 2 | Sheldon Natenberg, *Option Volatility and Pricing* | Volatility regime logic, probability framing, structure selection, execution realism |
| 3 | Lawrence G. McMillan, *Options as a Strategic Investment* | Real-world strategy playbooks, rolling, repair, income overlays, position management |
| 4 | Euan Sinclair, *Positional Option Trading* | Expected value, edge, strike/expiry choice, sizing, variance premium |
| 5 | Dan Passarelli, *Trading Options Greeks* | Greek-based trade construction and exposure control |
| 6 | *Volatility Trading* (Wiley, 2013) | Realized/implied vol relationship, forecasting, carry, volatility regime logic |
| 7 | Yves Hilpisch, *Python for Finance* | Numerical valuation, Monte Carlo, vectorization, quantitative engineering |
| 8 | Marcos Lopez de Prado, *Advances in Financial Machine Learning* | Validation, meta-labeling, leakage control, probability calibration |
| 9 | *Option Pricing: A Simplified Approach* | Binomial intuition, replication logic, early-exercise intuition |

Boundary:

- This plan focuses on system-transferable knowledge only.
- It does not try to encode every page of every book.
- Only knowledge that can become a rule, score, model input, simulation logic, validation rule, or report explanation should be transferred.

## 3. What the System Currently Has

## 3.1 Live capabilities

The current system already provides:

- directional context:
  - support/resistance
  - fair value
  - PE and rate/PE context
  - fundamental health
  - momentum and technical direction
- option analytics:
  - Black-Scholes pricing
  - American option pricing support
  - Greeks
  - implied volatility
  - historical volatility
  - put-call parity
  - volatility smile
  - volatility forecast overlay
- contract and strategy selection:
  - strike ranking
  - long option analysis
  - short option analysis
  - multi-expiry comparison
  - complex strategy suggestion
  - strategy recommendation
- execution and governance:
  - VWAP
  - ORB
  - 0DTE filtering
  - dark pool flow
  - position tracking
  - snapshot persistence
- outputs:
  - `TRADE` / `WAIT` / `NO_TRADE`
  - preferred strategy
  - preferred strike / expiry
  - stop / target / blockers
  - assignment-risk summary
  - report text / json / csv
  - scanner opportunity payloads

## 3.2 What answers the system can give users now

The current system can answer:

- Is the setup bullish, bearish, or neutral?
- Is IV rich, cheap, or neutral versus history?
- What is the theoretical option value and Greeks?
- Is there parity deviation or quote inconsistency?
- Which strike is best for long call, long put, short call, or short put?
- Which expiry is relatively better?
- Is the chain executable or too poor-quality to trust?
- Which structure fits the current regime?
- For bullish, bearish, neutral, and shareholder cases, which structure is preferable and why not the alternatives?
- Should the user trade now, wait, or avoid the trade?
- For short options, how serious is assignment or early exercise risk?
- For an existing position, should the user hold, roll, or close?

## 3.3 Current weaknesses

Current weak points that directly limit accuracy:

- `module22_optimal_strike` is still largely heuristic
- win probability and expected return still use proxy logic in many places
- `expected_value_engine.py` is useful but still a lightweight scenario tree
- `module42_volatility_forecast.py` is an ensemble heuristic, not a calibrated model
- no portfolio-level Greeks aggregation
- no portfolio-level VaR / ES layer
- no arbitrage-aware volatility surface in live decision flow
- no event-volatility / earnings-vol-crush engine
- no formal realized-outcome feedback loop
- no ML calibration layer for `TRADE` / `WAIT` / `NO_TRADE`

## 3.4 IBKR subscription fit: OPRA + Network A/B/C

This plan should explicitly be read in the context of the current IBKR setup:

- broker/data source: IBKR API
- currently subscribed:
  - `OPRA`
  - `NYSE (Network A/CTA)`
  - `NYSE American, BATS, ARCA, IEX and Regional Exchanges (Network B)`
  - `NASDAQ (Network C/UTP)`

Practical conclusion:

- for US equity and ETF options, this is already a strong base subscription set
- it is enough for the core current system's live option L1 analytics
- it does not by itself satisfy every quote-quality or freshness gate
- the main gaps are event data, news catalysts, depth/order-book data, index-specific data, and independent API-surface quality fields

### What each IBKR subscription is doing for this system

| Subscription | What it gives | Where the current system can use it | Main limitation |
| --- | --- | --- | --- |
| `OPRA` | US option top-of-book quotes and option-chain data | option chain, bid/ask/last, IV, option volume, observed option open interest, strike ranking, smile/surface input, multi-expiry comparison, short-option risk analysis | does not replace underlying stock/ETF data; numeric OI may be available without provider `as_of`, and quote conditions are not guaranteed through the IBKR API |
| `Network A` | real-time L1 for NYSE-listed underlyings | underlying price, stock bid/ask, historical volatility overlays, dividend/shortable/flow context for NYSE names | only covers Network A-listed underlyings |
| `Network B` | real-time L1 for NYSE American, BATS, ARCA, IEX, regional underlyings; important for many ETFs | same as above, especially useful for ARCA/BATS-listed ETFs and symbols such as SPY-style workflow | only covers Network B-listed underlyings |
| `Network C` | real-time L1 for NASDAQ-listed underlyings | same as above for NASDAQ names such as AAPL/MSFT/TSLA/QQQ-style workflow | only covers Network C-listed underlyings |

### Which current modules are already supported by the 4 subscriptions

Supported well by current subscriptions:

- option-chain and option-valuation modules:
  - `module17_implied_volatility`
  - `module18_historical_volatility`
  - `module22_optimal_strike`
  - `module23_dynamic_iv_threshold`
  - `module25_volatility_smile`
  - `module27_multi_expiry_comparison`
  - `module29_short_option_analysis`
  - `module31_advanced_metrics`
  - `module32_complex_strategies`
  - `module41_volatility_surface`
  - `module42_volatility_forecast`
- Greeks and pricing support:
  - `module16_greeks`
  - `american_option_pricer`
- flow and intraday support from stock-side IBKR ticks:
  - `module35_large_orders`
  - `module36_liquidity`
  - `module37_short_interest`
  - `module_vwap_intraday`
  - `module38_dark_pool`

### Important dependency rule

For option analytics, `OPRA` is necessary but not sufficient by itself.

The system still needs the correct underlying stock/ETF subscription from `Network A`, `B`, or `C` because:

- option Greeks depend on the underlying
- underlying bid/ask and mark context affect execution and valuation
- stock-side real-time ticks are needed for dark-pool, shortable, liquidity, and volume-acceleration modules

### What the current 4 subscriptions do not solve

The current 4 subscriptions do not fully solve:

- earnings/event calendars
- event revisions and catalyst timing
- breaking-news catalysts
- market-depth / order-book analytics
- index-underlying data for index options
- external validation / research datasets

### Recommended extra data sources by use-case

| Missing capability | Best additional source | Why it matters |
| --- | --- | --- |
| earnings dates, revisions, conferences, dividend-event timing | `Wall Street Horizon Corporate Event Data (API)` | best fit for building `module47_event_vol_crush` and improving event-risk filters |
| real-time breaking news catalyst feed | `Benzinga Breaking News API` | useful for reducing false signals caused by fresh news shocks |
| index underlying data for `SPX`, `VIX`, `NDX`, `RUT`-style workflows | appropriate index market data subscription such as CBOE index data | OPRA covers the option, but not the underlying index data needed for complete analysis |
| API/off-platform NASDAQ depth and order-book logic | `NASDAQ TotalView-OpenView` plus `NASDAQ TotalView-OpenView EDS` | required if the system is expanded toward book-pressure, queue, or iceberg-style microstructure logic |
| earnings-expectation drift / surprise-expectation enhancement | `Estimize` or similar research feed | useful if the system later adds pre-earnings expectation-drift scoring |

### Priority view for this specific system

Given the current codebase, the best next data upgrades are:

1. `Wall Street Horizon API`
2. `Benzinga Breaking News API`
3. index-data subscription only if the target universe includes index options
4. `NASDAQ TotalView-OpenView + EDS` only if market-depth logic becomes a real scoring input

### Bottom line for IBKR coverage

For the current system architecture:

- `OPRA + Network A/B/C` is enough for the core US stock/ETF option L1 analysis surface
- this setup is not the entitlement bottleneck today, but it does not satisfy every execution-quality gate
- the bigger bottlenecks are:
  - event data
  - news catalysts
  - surface integration
  - EV calibration
  - portfolio risk aggregation

### Runtime/API validation 2026-10-27

The official IBKR pricing page
(`https://www.interactivebrokers.com/en/pricing/market-data-pricing.php`)
confirms the exchange mapping above, while the IBKR API tick-type documentation
(`https://interactivebrokers.github.io/tws-api/tick_types.html`) warns that not
every tick type is available for every instrument and that the API only delivers
fields exposed by TWS. A narrow read-only Live/RTH probe confirmed that AAPL
`2026-11-20 340C` returned bid/ask, venue, IV, model Greeks, volume and call OI.
It did not return a provider OI-as-of timestamp. A correctly qualified `AllLast`
tick-by-tick request returned Error `10189` (unsupported for the option
contract), zero quote conditions and the normal `reqMktData` snapshot fallback.

Accordingly, the four subscriptions resolve entitlement coverage but do not
resolve quote-condition/OPRA-condition availability, provider OI freshness,
wide or mark-only markets such as SKYH, intraday HMDS outages, or depth/index
data outside the subscribed L1 packages. The runtime must keep those fields
unknown or execution-blocking rather than inferring them from subscription
names.

## 4. Existing Modules Most Relevant To Book Transfer

## 4.1 Already in main pipeline

- `module15_black_scholes`
- `american_option_pricer`
- `module16_greeks`
- `module17_implied_volatility`
- `module18_historical_volatility`
- `module19_put_call_parity`
- `module22_optimal_strike`
- `module23_dynamic_iv_threshold`
- `module25_volatility_smile`
- `module26_long_option_analysis`
- `module27_multi_expiry_comparison`
- `module28_position_calculator`
- `module29_short_option_analysis`
- `module30_unusual_activity`
- `module31_advanced_metrics`
- `module32_complex_strategies`
- `module39_position_tracker`
- `module42_volatility_forecast`
- `strategy_recommendation`

Important code-path evidence:

- `main.py`
  - runs `module42_volatility_forecast` in the main analysis flow
  - runs `module22_optimal_strike` in the main analysis flow
  - runs `module32_complex_strategies` in the main analysis flow
  - runs `module39_position_tracker` for existing positions
  - now runs structure comparators from `strategy_recommendation` for:
    - bullish setups
    - bearish setups
    - neutral setups
    - shareholder / covered-call cases
- `module22_optimal_strike.py`
  - already imports and uses `expected_value_engine.ExpectedValueEngine`
  - therefore EV logic is not theoretical only; it is already part of strike ranking, although still shallow
- `output_layer/report_generator.py`
  - already renders structure-comparator sections
  - already renders assignment-risk and variance-premium context
  - therefore part of the book transfer is already visible in user-facing reports, not only in internal scoring

## 4.2 Present in repo, not fully integrated into the main decision stack

- `module34_volume_profile`
- `module35_large_orders`
- `module36_liquidity`
- `module37_short_interest`
- `module40_overnight_monitor`
- `module41_volatility_surface`

These dormant modules are important because they already exist and can absorb book logic faster than writing brand-new systems from scratch.

Important code-path evidence:

- `module41_volatility_surface`
  - is wired in `controllers/analysis_controller.py`
  - is not yet wired into the primary `main.py` decision path that drives most live report generation
- `module34_volume_profile`
  - is imported in `scanner_service.py`
  - but is not a first-class scoring input in the main decision stack
- `module35_large_orders`, `module36_liquidity`, `module37_short_interest`
  - exist as modules
  - but this audit found no equivalent main-flow activation in `main.py`

So the practical status is:

- these modules are not hypothetical future ideas
- but they are also not yet fully promoted into the core recommendation path
- that is why this document treats them as high-ROI integration targets instead of greenfield builds

## 4.3 Current Branch Progress Relevant To This Audit

The current working branch already shows partial progress on book-to-system transfer in a concrete way:

- `strategy_recommendation.py` now includes explicit structure comparison logic for:
  - bearish structure choice:
    - `Short Stock`
    - `Long Put`
    - `Bear Call Spread`
  - neutral structure choice:
    - `Observe / Wait`
    - `Iron Condor`
    - `Calendar Spread`
- `main.py` now stores these comparator outputs into:
  - `bearish_structure_comparator`
  - `neutral_structure_comparator`
- `report_generator.py` now renders these comparator sections in the final report
- `tests/test_book_logic_strategy_upgrade.py` now validates:
  - comparator preference selection
  - formatter output

Why this matters to the audit:

- this is direct transfer of Natenberg / McMillan / Sinclair style structure-selection logic
- it moves the system from "recommend a strategy" toward "compare competing structures under a regime and explain why"
- it is still rule-based, not outcome-calibrated, so it should be treated as meaningful progress but not end-state completion

## 5. Knowledge Transfer Matrix By Book

## 5.1 Hull

System-relevant knowledge themes:

- Black-Scholes assumptions and limits
- Greeks consistency
- American option valuation
- early exercise and carry logic
- smile/surface thinking
- model calibration
- portfolio risk measurement

| Knowledge block | Existing module coverage | Current gap | Accuracy impact | Transfer target | Validation metric |
| --- | --- | --- | --- | --- | --- |
| BSM pricing and Greeks consistency | `module15`, `module16` | no systematic pricing reconciliation across chain | pricing accuracy | add chain-wide pricing error checks and consistency flags | theoretical vs market mispricing error by strike bucket |
| American option / early exercise | `american_option_pricer`, `module29`, `module22` | not propagated strongly enough into strike ranking | short-option risk accuracy | feed early-exercise premium and carry-vs-exercise cost into `module22`, `module29`, `module32` | reduction in false-positive short-option recommendations |
| Surface logic | `module25`, `module41` | smile exists, live surface ranking does not | IV judgment accuracy | integrate `module41` into `module22`, `module27`, `module42` | forecast error and strike-ranking hit rate improvement |
| Portfolio risk | weak | no portfolio VaR / ES | risk accuracy | create `module44_portfolio_var_es` | realized drawdown vs predicted stress range |

Implementation note:

- Hull knowledge should primarily improve pricing correctness and risk correctness, not headline directional prediction.

## 5.2 Natenberg

System-relevant knowledge themes:

- implied vs historical volatility interpretation
- volatility regime structure choice
- probability framing
- theta and vol-crush awareness
- execution realism
- strategy selection by environment

| Knowledge block | Existing module coverage | Current gap | Accuracy impact | Transfer target | Validation metric |
| --- | --- | --- | --- | --- | --- |
| IV regime to structure mapping | `module23`, `strategy_recommendation`, `module32` | still partly descriptive, not strongly quantified | strategy selection accuracy | add explicit vol-edge score to `module22` and `strategy_recommendation` | strategy win-rate by IV regime |
| Probability framing beyond raw delta | `module22`, `module26`, `module29` | delta still acts as rough proxy too often | trade-selection accuracy | replace or weight delta proxy with regime-aware probability model | probability calibration error |
| Event-volatility and vol crush | weak | largely missing | forecast accuracy and post-event trade accuracy | create `module47_event_vol_crush` | pre/post earnings vol forecast error |
| Execution realism | partial | no real slippage/spread penalty engine | executable recommendation accuracy | create `module48_execution_slippage_model` | fill-quality adjusted P/L |

Implementation note:

- Natenberg is one of the highest-impact books for moving the system from descriptive option analytics to practical option trading decisions.

## 5.3 McMillan

System-relevant knowledge themes:

- covered call management
- short put management
- rolling and repair
- stock replacement / LEAPS
- position lifecycle decisions

| Knowledge block | Existing module coverage | Current gap | Accuracy impact | Transfer target | Validation metric |
| --- | --- | --- | --- | --- | --- |
| Covered call logic | `strategy_recommendation`, `module39` | recommendation exists, lifecycle management does not | user answer quality | create `module51_covered_call_manager` | quality of hold/roll/let-call-away decisions |
| Short put defense and assignment choice | `module29`, `module39` | limited adjustment logic | management accuracy | create `module49_roll_adjustment_engine` | fewer unmanaged assignment-risk errors |
| Repair frameworks | weak | mostly absent | risk control accuracy | create `module50_stock_repair_structures` | loss reduction versus unmanaged baseline |
| LEAPS / stock replacement | weak | mostly absent | capital-efficiency accuracy | extend `strategy_recommendation`, `module32` | comparative EV and capital efficiency |

Implementation note:

- McMillan should improve ongoing position management, not just entry decisions.

## 5.4 Sinclair

System-relevant knowledge themes:

- positive expected value
- edge decomposition
- volatility positions
- strike and expiry choice
- Kelly and sizing discipline
- variance premium

| Knowledge block | Existing module coverage | Current gap | Accuracy impact | Transfer target | Validation metric |
| --- | --- | --- | --- | --- | --- |
| Expected value | `expected_value_engine`, `module22` | current model is still shallow | trade ranking accuracy | upgrade EV to regime-conditioned simulation | EV ranking correlation with realized P/L |
| Strike / expiry edge | `module22`, `module27` | no explicit variance-premium or regime edge score | strike and expiry accuracy | add `module46_strategy_edge_engine` | better realized P/L by chosen strike/expiry |
| Position sizing | `module28` | no Kelly-style logic | risk-adjusted accuracy | create `module52_kelly_sizing` | return per unit drawdown |
| Meta-risk | weak | no edge-vs-tail-risk dashboard | risk control accuracy | create `module54_meta_risk_dashboard` | fewer large-tail recommendation failures |

Implementation note:

- Sinclair should directly improve expected-value quality and sizing discipline.

## 5.5 Passarelli

System-relevant knowledge themes:

- delta/gamma/theta/vega tradeoff
- Greek-based structure selection
- position Greek exposure
- path dependency of option P/L

| Knowledge block | Existing module coverage | Current gap | Accuracy impact | Transfer target | Validation metric |
| --- | --- | --- | --- | --- | --- |
| Per-contract Greeks | `module16` | already present | base analytics | keep | unit tests and pricing sanity |
| Portfolio Greeks | weak | absent from final decision layer | risk-control accuracy | create `module55_portfolio_greeks` | exposure drift vs intended exposure |
| Greek stress testing | weak | absent | path-risk accuracy | create `module56_greek_stress_engine` | stress output vs realized scenario behavior |
| Greek-aware structure wording | `strategy_recommendation` | mostly narrative | answer quality | improve report and decision explanations | user-facing explanation completeness |

Implementation note:

- Passarelli should improve exposure control and explainability more than raw directional prediction.

## 5.6 Volatility Trading

System-relevant knowledge themes:

- realized volatility measurement
- volatility forecasting
- IV vs RV spread
- variance risk premium
- term structure and carry
- hedged-volatility thinking

| Knowledge block | Existing module coverage | Current gap | Accuracy impact | Transfer target | Validation metric |
| --- | --- | --- | --- | --- | --- |
| Realized volatility estimators | `module18` | largely landed | forecast base quality | keep and extend | realized-vol forecast error |
| Volatility forecast ensemble | `module42` | heuristic blend, not calibrated | forecast accuracy | strengthen `module42` with regime learning and surface input | MAPE / RMSE of forward realized vol |
| Variance risk premium | weak | absent | strategy selection accuracy | create `module57_variance_risk_premium` | premium-selling regime win rate |
| Term structure carry | weak | absent | expiry selection accuracy | create `module58_term_structure_carry` | realized carry capture |
| VIX / stress linkage | weak | absent | market stress awareness | create `module59_vix_linkage` | stress-period forecast stability |

Implementation note:

- This book is one of the best sources for improving volatility forecast accuracy and IV-regime decision quality.

## 5.7 Hilpisch

System-relevant knowledge themes:

- Monte Carlo valuation
- vectorization
- scenario engines
- performance engineering
- quantitative service design

| Knowledge block | Existing module coverage | Current gap | Accuracy impact | Transfer target | Validation metric |
| --- | --- | --- | --- | --- | --- |
| Numerical pricing breadth | `module15`, `american_option_pricer` | little Monte Carlo support | pricing robustness | create `module60_monte_carlo_pricer` | pricing consistency across methods |
| Batch scenario analysis | weak | absent | scenario accuracy | create `module61_batch_scenario_engine` | scenario coverage and run-time quality |
| Benchmark harness | weak | absent | model reliability | create `module62_pricing_benchmark_suite` | stable model error reporting |

Implementation note:

- Hilpisch improves engineering quality and quantitative robustness. It is more about making existing logic stronger than inventing a new strategy.

## 5.8 Lopez de Prado

System-relevant knowledge themes:

- leakage control
- non-IID validation
- meta-labeling
- feature stores
- probability calibration
- research discipline

| Knowledge block | Existing module coverage | Current gap | Accuracy impact | Transfer target | Validation metric |
| --- | --- | --- | --- | --- | --- |
| Meta-labeling on top of current rule engine | weak | absent | prediction accuracy | create `module64_meta_labeler` | precision / recall lift over raw rules |
| Purged CV and embargo | absent | no proper validation harness | forecast trustworthiness | create `module65_purged_cv_backtester` | gap between in-sample and out-of-sample results |
| Probability calibration | absent | `TRADE` confidence is not calibrated | answer accuracy | create `module66_probability_calibration` | Brier score / calibration curves |
| Feature history / outcome store | partial via snapshots | not organized as a learning set | learning loop quality | create `module63_feature_store` | stable train/test dataset quality |

Implementation note:

- This book is the main path for improving prediction accuracy in a measurable, statistically defensible way.

## 5.9 Option Pricing: A Simplified Approach

System-relevant knowledge themes:

- binomial tree intuition
- replication logic
- risk-neutral valuation
- American exercise intuition

| Knowledge block | Existing module coverage | Current gap | Accuracy impact | Transfer target | Validation metric |
| --- | --- | --- | --- | --- | --- |
| Binomial valuation intuition | `american_option_pricer` | not consistently propagated into trade ranking | short-option risk accuracy | extend early-exercise premium usage in `module22` and `module29` | fewer bad short-option recommendations near exercise windows |
| Replication / discrete-time intuition | implicit only | not visible in reports | explainability | report-level explanation improvements | clearer user-facing logic |

Implementation note:

- This source mainly strengthens American-option handling and explanation quality.

## 6. Crosswalk: What Improves Which Type of Accuracy

| Accuracy target | Best book sources | Main modules to change | Why |
| --- | --- | --- | --- |
| Pricing accuracy | Hull, Simplified Approach, Hilpisch | `module15`, `american_option_pricer`, `module41`, `module60` | better model choice, better surface logic, stronger numerical validation |
| Direction judgment | Natenberg, McMillan, Sinclair, short-interest / flow modules | `strategy_recommendation`, `module22`, `module34`, `module35`, `module36`, `module37` | direction should use more than price trend; it should include flow, squeeze risk, liquidity, and structure suitability |
| Volatility forecast accuracy | Volatility Trading, Hull, Natenberg | `module18`, `module25`, `module41`, `module42`, `module57`, `module58` | IV/RV relationship and surface/term structure are still underused |
| Strike-selection accuracy | Sinclair, Natenberg, Passarelli | `module22`, `module27`, `module31`, `module41` | current strike ranking is still too heuristic |
| Strategy-selection accuracy | Natenberg, McMillan, Sinclair | `strategy_recommendation`, `module32`, `module46`, `module47` | structure choice should depend on vol regime, event risk, assignment risk, and EV |
| Risk-control accuracy | Hull, Passarelli, McMillan | `module29`, `module39`, `module44`, `module55`, `module56` | current system is stronger at trade entry than full risk aggregation |
| Prediction accuracy | Lopez de Prado, Sinclair | `option_snapshot_store`, `module63`, `module64`, `module65`, `module66` | current outputs are not yet empirically calibrated |

## 7. Highest-ROI Integration Targets

This is the best implementation order if the goal is to improve real answer quality fast.

| Priority | Work item | Book logic source | Expected benefit |
| --- | --- | --- | --- |
| A1 | Integrate `module41_volatility_surface` into `module22`, `module27`, `module42` | Hull, Volatility Trading, Natenberg | better IV judgment, strike ranking, and vol forecast |
| A2 | Upgrade `expected_value_engine.py` from small scenario tree to regime-conditioned simulation | Sinclair, Hilpisch | better EV ranking and better strike/expiry selection |
| A3 | Activate `module34`, `module35`, `module36`, `module37` in main analysis flow | Natenberg, McMillan | better direction judgment and execution quality |
| A4 | Build event-volatility / earnings-vol-crush logic | Natenberg, Volatility Trading | better forecast and post-event trade selection |
| A5 | Build roll / repair manager | McMillan | much stronger existing-position answers |
| A6 | Add portfolio Greeks and VaR / ES | Hull, Passarelli | better real-world risk control |
| A7 | Add meta-labeling and calibrated confidence layer | Lopez de Prado | better prediction trustworthiness |

## 8. Recommended New Modules

| Proposed module | Purpose | Primary knowledge source |
| --- | --- | --- |
| `module43_model_calibration` | calibrate IV inputs and surface assumptions | Hull |
| `module44_portfolio_var_es` | portfolio VaR / ES / concentration / stress | Hull |
| `module45_arbitrage_free_vol_surface` | smooth and constrain surface for live use | Hull |
| `module46_strategy_edge_engine` | convert vol regime, skew, carry, EV into one edge score | Natenberg, Sinclair |
| `module47_event_vol_crush` | earnings / catalyst volatility compression engine | Natenberg, Volatility Trading |
| `module48_execution_slippage_model` | spread and fill-quality penalty model | Natenberg |
| `module49_roll_adjustment_engine` | roll / defend / repair logic | McMillan |
| `module50_stock_repair_structures` | covered stock repair structures | McMillan |
| `module51_covered_call_manager` | covered-call lifecycle logic | McMillan |
| `module52_kelly_sizing` | Kelly and capped-Kelly sizing | Sinclair |
| `module54_meta_risk_dashboard` | edge vs tail-risk summary | Sinclair |
| `module55_portfolio_greeks` | aggregate exposure by portfolio and scenario | Passarelli |
| `module56_greek_stress_engine` | spot/IV/time stress ladder | Passarelli |
| `module57_variance_risk_premium` | IV minus RV regime score | Volatility Trading |
| `module58_term_structure_carry` | front/second-month carry and roll-down logic | Volatility Trading |
| `module59_vix_linkage` | market stress linkage | Volatility Trading |
| `module60_monte_carlo_pricer` | vectorized scenario pricer | Hilpisch |
| `module61_batch_scenario_engine` | reusable scenario engine for reports and scanner | Hilpisch |
| `module62_pricing_benchmark_suite` | compare BSM, tree, MC, realized outcomes | Hilpisch |
| `module63_feature_store` | turn snapshots and outputs into model-ready history | Lopez de Prado |
| `module64_meta_labeler` | decide whether a rule-based signal should be traded | Lopez de Prado |
| `module65_purged_cv_backtester` | non-IID validation harness | Lopez de Prado |
| `module66_probability_calibration` | confidence calibration for recommendations | Lopez de Prado |

## 9. Current User-Facing Output vs Needed Expansion

## 9.1 What users receive now

Users currently receive:

- `TRADE` / `WAIT` / `NO_TRADE`
- directional bias
- recommended strategy
- recommended strike and expiration
- stop / target / blockers
- volatility regime summary
- assignment / early-exercise risk summary
- detailed module report
- scanner candidate summary

## 9.2 What users should receive after the book transfer is expanded

Target upgraded outputs:

- calibrated confidence instead of only heuristic confidence
- explicit edge decomposition:
  - directional edge
  - volatility edge
  - execution-quality edge
  - event-risk penalty
  - assignment-risk penalty
- portfolio-aware risk summary
- roll / repair guidance for existing positions
- event-volatility warning
- variance-premium and term-structure explanation
- confidence score backed by realized-outcome statistics

## 10. Validation Framework Required

If book knowledge is added without validation, accuracy claims are not credible.

Each major transfer should be validated with one or more of:

- strike-ranking hit rate
- realized P/L ranking correlation
- volatility forecast RMSE / MAPE
- Brier score for `TRADE` probability
- calibration curve for confidence buckets
- false-positive reduction in short-option recommendations
- post-event forecast error before and after event module integration
- portfolio stress accuracy versus realized drawdown

## 11. Practical Bottom Line

The system is already a strong rule-based option analysis engine.

But if the real goal is:

- more accurate pricing
- better direction judgment
- better volatility prediction
- better strike/structure choice
- better recommendation accuracy

then the current repo is still in the middle of the book-to-system transfer, not at the end.

The most important missing work is not "add more books."

The most important missing work is:

1. convert more book logic into scoring inputs and risk rules
2. activate dormant but useful modules already in the repo
3. strengthen EV, surface, event-vol, and portfolio-risk layers
4. add empirical validation and confidence calibration

## 12. Current Integration Status of `book/`

Direct integration status of `D:\option_trading_system\book` into runtime:

- runtime retrieval from `book/`: `No`
- parser from `book/` into live rules/features: `No`
- citation/explanation layer from `book/`: `No`
- manual theory transfer into code: `Yes, partial`

Practical answer:

- the system has absorbed part of the books manually
- the local book corpus itself has not yet been operationalized
- meaningful transfer progress should be measured by module logic and validation gains, not by the existence of PDFs or OCR text alone

## 13. Concrete Next Implementation Sequence

If the goal is to continue from this audit document into execution, the next code steps should be:

1. Promote `module41_volatility_surface` into the main live path
   - primary files:
     - `main.py`
     - `calculation_layer/module22_optimal_strike.py`
     - `calculation_layer/module27_multi_expiry_comparison.py`
     - `calculation_layer/module42_volatility_forecast.py`
   - objective:
     - use fitted surface information in strike ranking, expiry comparison, and forward-vol estimation
   - success condition:
     - surface-aware recommendations outperform smile-only heuristics on strike-ranking hit rate and vol-forecast error

2. Upgrade `expected_value_engine.py` from shallow scenario tree to regime-conditioned simulation
   - primary files:
     - `calculation_layer/expected_value_engine.py`
     - `calculation_layer/module22_optimal_strike.py`
   - objective:
     - replace rough delta-proxy style payoff assumptions with a richer distribution and regime-conditioned volatility inputs
   - success condition:
     - EV ranking shows better correlation with realized P/L

3. Promote flow and liquidity modules into core gating
   - primary files:
     - `main.py`
     - `calculation_layer/module34_volume_profile.py`
     - `calculation_layer/module35_large_orders.py`
     - `calculation_layer/module36_liquidity.py`
     - `calculation_layer/module37_short_interest.py`
     - `calculation_layer/strategy_recommendation.py`
   - objective:
     - make structure selection depend on execution quality, squeeze risk, and liquidity instead of direction and IV alone
   - success condition:
     - lower false positives in poor-liquidity or squeeze-risk setups

4. Build event-volatility logic before adding more structure complexity
   - primary files:
     - new `module47_event_vol_crush`
     - `main.py`
     - `strategy_recommendation.py`
     - `report_generator.py`
   - objective:
     - penalize structures that are fragile to earnings / catalyst timing and favor structures that fit pre/post-event IV behavior
   - success condition:
     - improved pre/post-event forecast error and fewer bad premium-selling recommendations around events

5. Only after steps 1 to 4, add calibration and learning layers
   - primary files:
     - snapshot / outcome storage path
     - new `module63_feature_store`
     - new `module64_meta_labeler`
     - new `module65_purged_cv_backtester`
     - new `module66_probability_calibration`
   - objective:
     - turn current rule-engine outputs into empirically scored and calibrated recommendations
   - success condition:
     - measurable improvement in Brier score, calibration curves, and out-of-sample precision

Practical sequencing rule:

- do not start with ML calibration before the main scoring path is surface-aware, event-aware, and execution-aware
- otherwise the system will calibrate around incomplete logic instead of better logic
