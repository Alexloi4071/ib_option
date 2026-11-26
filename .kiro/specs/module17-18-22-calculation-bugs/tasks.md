# Implementation Plan

## Phase 1: Bug Condition Exploration Tests (BEFORE Fix)

- [x] 1. Write bug condition exploration tests for all 11 bugs
  - **Property 1: Bug Condition** - Module17-18-22 Calculation Bugs
  - **CRITICAL**: These tests MUST FAIL on unfixed code - failures confirm the bugs exist
  - **DO NOT attempt to fix the tests or the code when they fail**
  - **NOTE**: These tests encode the expected behavior - they will validate the fixes when they pass after implementation
  - **GOAL**: Surface counterexamples that demonstrate each bug exists
  - **Scoped PBT Approach**: For deterministic bugs, scope properties to concrete failing cases to ensure reproducibility
  - Test implementation details from Bug Condition section in design
  - The test assertions should match the Expected Behavior Properties from design
  - Run tests on UNFIXED code
  - **EXPECTED OUTCOME**: Tests FAIL (this is correct - it proves the bugs exist)
  - Document counterexamples found to understand root causes
  - Mark task complete when tests are written, run, and failures are documented
  - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 1.9, 1.10, 1.11_

  - [x] 1.1 BUG-22-06: Short Put win_probability exploration test
    - Create Short Put scenario: strike=95, current_price=100, delta=0.30
    - Call _calculate_risk_reward_score_v2()
    - Assert win_probability should be 0.70 (1 - delta), not 0.30
    - Observe expected_return calculation error
    - Document: win_probability uses delta instead of 1-delta for Short Put

  - [x] 1.2 BUG-22-04: _normalize_iv 3.0-5.0 range exploration test
    - Input raw_iv values: [3.0, 3.5, 4.0, 4.5, 5.0]
    - Call _normalize_iv()
    - Assert should return raw_iv (not DEFAULT_IV=0.30)
    - Document: 300%-500% IV being replaced with 30%

  - [x] 1.3 BUG-22-02: IBKR Greeks unit mismatch exploration test
    - Mock IBKR Greeks: theta=-0.05 ($/day), vega=0.25 ($/1% IV)
    - Call _analyze_single_strike()
    - Assert theta should be -18.25 ($/year), vega should be 25.0 ($/1.0 IV)
    - Observe greeks_score and risk_reward_score distortion
    - Document: IBKR Greeks used directly without unit conversion

  - [x] 1.4 BUG-17-03: Fixed tolerance convergence exploration test
    - Test high-price option: market_price=$50, tolerance=0.0001
    - Call calculate_implied_volatility()
    - Assert iteration count should be < 30 (not > 50)
    - Test low-price option: market_price=$0.10
    - Assert should converge with adequate precision
    - Document: Fixed absolute tolerance causes convergence issues

  - [x] 1.5 BUG-18-03: NaN in price_series exploration test
    - Input price_series = [100, 101, NaN, 103, 104]
    - Call calculate_hv()
    - Assert should return valid HV (not NaN or inf)
    - Test multiple NaN: [100, NaN, NaN, 103, 104]
    - Document: NaN values not filtered, causing HV calculation failure

  - [x] 1.6 BUG-18-04: iv_rank failure returns 50.0 exploration test
    - Input invalid data to cause calculation failure
    - Call calculate_iv_rank()
    - Assert should return None (not 50.0)
    - Document: Cannot distinguish real 50% from error value

  - [x] 1.7 BUG-18-05: Conflicting IV signals exploration test
    - Input contradictory signals: iv_rank=85%, iv_percentile=10%
    - Call get_iv_recommendation()
    - Assert should mark as conflicting or low confidence (not high confidence)
    - Document: OR logic gives high confidence despite contradiction

  - [x] 1.8 BUG-22-03: Global iv_rank broadcast exploration test
    - Create multiple strikes with different IV (IV Skew)
    - Call analyze_strikes()
    - Assert each strike should have different iv_rank
    - Document: All strikes have same iv_rank (global broadcast)

  - [x] 1.9 BUG-22-05: composite_score > 100 exploration test
    - Create scenario: weighted_score=90, bonus_score=15
    - Call calculate_composite_score()
    - Assert should return 100 (not 105)
    - Document: composite_score exceeds 100 without cap

  - [x] 1.10 BUG-22-07: Missing mark_price field exploration test
    - Call _analyze_single_strike()
    - Check returned StrikeAnalysis object
    - Assert mark_price field should exist and be > 0
    - Document: mark_price calculated but not stored

  - [x] 1.11 BUG-22-08: Cache collision across tickers exploration test
    - Calculate Greeks for ticker='AAPL' with params (100, 100, 0.05, 1.0, 0.25, 'call')
    - Calculate Greeks for ticker='TSLA' with same params
    - Assert should return different Greeks (not same due to cache collision)
    - Document: Different tickers return same cached Greeks

## Phase 2: Bug Fixes Implementation

- [x] 2. Fix BUG-22-06: Short Put win_probability calculation
  - **File**: calculation_layer/module22_optimal_strike.py
  - **Function**: _calculate_risk_reward_score_v2()
  - Separate Short Put from Long Call in win_probability calculation
  - Change logic: if strategy_type == 'short_put': win_probability = 1 - delta
  - Add debug logging for win_probability calculation
  - _Bug_Condition: strategy_type == 'short_put' AND calculating_win_probability_
  - _Expected_Behavior: win_probability = 1 - delta for Short Put_
  - _Preservation: Long Call/Put continue using delta_
  - _Requirements: 1.1, 2.1, 3.1_

- [x] 3. Fix BUG-22-04: _normalize_iv 3.0-5.0 range handling
  - **File**: calculation_layer/module22_optimal_strike.py
  - **Function**: _normalize_iv()
  - Modify condition order: if 0.05 <= raw_iv <= 5.0: return raw_iv
  - Handle 5.0 < raw_iv <= 300.0 as percentage (divide by 100)
  - Add logging for IV format detection
  - _Bug_Condition: 3.0 < raw_iv < 5.0_
  - _Expected_Behavior: Return raw_iv (not DEFAULT_IV)_
  - _Preservation: 0.05-3.0 and 5.0-300.0 ranges unchanged_
  - _Requirements: 1.2, 2.2, 3.2, 3.3_

- [x] 4. Fix BUG-22-02: IBKR Greeks unit standardization
  - **File**: calculation_layer/module22_optimal_strike.py
  - **Function**: _analyze_single_strike()
  - Create _normalize_greeks() helper function
  - Convert IBKR theta: $/day -> $/year (multiply by 365)
  - Convert IBKR vega: $/1% IV -> $/1.0 IV (multiply by 100)
  - Apply normalization in _analyze_single_strike()
  - _Bug_Condition: greeks_source == 'IBKR' AND mixing_with_BS_greeks_
  - _Expected_Behavior: Unified units (theta: $/year, vega: $/1.0 IV)_
  - _Preservation: BS Greeks unchanged_
  - _Requirements: 1.3, 2.3_

- [x] 5. Fix BUG-17-03: Newton-Raphson relative error convergence
  - **File**: calculation_layer/module17_implied_volatility.py
  - **Function**: calculate_implied_volatility()
  - Add relative_tolerance parameter (default 0.001)
  - Change convergence condition: adaptive_tolerance = max(tolerance, market_price * relative_tolerance)
  - Update convergence check: abs(price_diff) < adaptive_tolerance
  - Add logging for adaptive tolerance
  - _Bug_Condition: market_price > 10.0 OR market_price < 1.0_
  - _Expected_Behavior: Adaptive tolerance based on price magnitude_
  - _Preservation: Normal price range ($1-$10) convergence unchanged_
  - _Requirements: 1.4, 2.4, 3.4_

- [x] 6. Fix BUG-18-03: calculate_hv NaN filtering
  - **File**: calculation_layer/module18_historical_volatility.py
  - **Function**: calculate_hv()
  - Filter NaN from price_series before calculating log_returns
  - Check for inf values in log_returns and filter
  - Add validation: require at least 2 data points after filtering
  - Add logging for NaN/inf filtering
  - _Bug_Condition: price_series CONTAINS NaN_in_middle_
  - _Expected_Behavior: Filter all NaN before log_returns calculation_
  - _Preservation: Clean price_series HV calculation unchanged_
  - _Requirements: 1.5, 2.5, 3.5_

- [x] 7. Fix BUG-18-04: iv_rank/iv_percentile return None on failure
  - **File**: calculation_layer/module18_historical_volatility.py
  - **Functions**: calculate_iv_rank(), calculate_iv_percentile()
  - Change return type to Optional[float]
  - Return None instead of 50.0 on calculation failure
  - Update error handling in except blocks
  - Update callers to handle None return
  - _Bug_Condition: iv_rank_result == CALCULATION_FAILED_
  - _Expected_Behavior: Return None (not 50.0)_
  - _Preservation: Successful calculations return correct values_
  - _Requirements: 1.6, 2.6, 3.6_

- [x] 8. Fix BUG-18-05: get_iv_recommendation consistency check
  - **File**: calculation_layer/module18_historical_volatility.py
  - **Function**: get_iv_recommendation()
  - Check iv_rank and iv_percentile consistency
  - Detect conflicting signals: (rank_high AND percentile_low) OR (rank_low AND percentile_high)
  - Return "觀望（信號矛盾）" with low confidence for conflicts
  - Lower confidence to "中" when only one indicator triggers
  - _Bug_Condition: (iv_rank >= 80 AND iv_percentile < 20) OR (iv_rank < 20 AND iv_percentile >= 80)_
  - _Expected_Behavior: Detect contradictions, lower confidence_
  - _Preservation: Consistent signals give correct recommendations_
  - _Requirements: 1.7, 2.7, 3.7_

- [x] 9. Fix BUG-22-03: Per-strike iv_rank calculation
  - **File**: calculation_layer/module22_optimal_strike.py
  - **Function**: analyze_strikes()
  - Add iv_history_by_strike parameter to analyze_strikes()
  - Calculate iv_rank for each strike individually based on its IV history
  - Reflect IV Skew in per-strike iv_rank
  - Fall back to global iv_rank if per-strike data unavailable
  - _Bug_Condition: calculating_iv_rank AND using_global_value_
  - _Expected_Behavior: Per-strike iv_rank reflecting IV Skew_
  - _Preservation: Other score calculations unchanged_
  - _Requirements: 1.8, 2.8, 3.8_

- [x] 10. Fix BUG-22-05: composite_score upper limit
  - **File**: calculation_layer/module22_optimal_strike.py
  - **Function**: calculate_composite_score()
  - Add upper limit: composite_score = min(100.0, weighted_score + bonus_score)
  - Add logging when score is capped
  - _Bug_Condition: composite_score > 100.0_
  - _Expected_Behavior: Cap at 100.0_
  - _Preservation: Scores <= 100 unchanged_
  - _Requirements: 1.9, 2.9, 3.9_

- [x] 11. Fix BUG-22-07: Add mark_price field to StrikeAnalysis
  - **File**: calculation_layer/module22_optimal_strike.py
  - **Dataclass**: StrikeAnalysis
  - Add mark_price: float = 0.0 field to StrikeAnalysis dataclass
  - Store calculated mark_price in _analyze_single_strike()
  - _Bug_Condition: strike_analysis.mark_price == NOT_SET_
  - _Expected_Behavior: mark_price stored in StrikeAnalysis_
  - _Preservation: Other fields unchanged_
  - _Requirements: 1.10, 2.10, 3.10_

- [x] 12. Fix BUG-22-08: Ticker-aware cache key
  - **File**: calculation_layer/module22_optimal_strike.py
  - **Function**: _calculate_greeks_cached()
  - Add ticker parameter to function signature
  - Include ticker in cache key
  - Update all callers to pass ticker parameter
  - _Bug_Condition: cache_params.ticker1 != cache_params.ticker2 AND same_other_params_
  - _Expected_Behavior: Ticker-specific cache (no collision)_
  - _Preservation: Same-ticker cache behavior unchanged_
  - _Requirements: 1.11, 2.11, 3.11_

## Phase 3: Fix Verification Tests

- [x] 13. Verify bug condition exploration tests now pass
  - **Property 1: Expected Behavior** - All 11 Bugs Fixed
  - **IMPORTANT**: Re-run the SAME tests from task 1 - do NOT write new tests
  - The tests from task 1 encode the expected behavior
  - When these tests pass, it confirms the expected behavior is satisfied
  - Run all 11 bug condition exploration tests from task 1
  - **EXPECTED OUTCOME**: All tests PASS (confirms bugs are fixed)
  - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8, 2.9, 2.10, 2.11_

  - [x] 13.1 Verify BUG-22-06 fix: Short Put win_probability = 1 - delta
  - [x] 13.2 Verify BUG-22-04 fix: 3.0-5.0 range returns raw_iv
  - [x] 13.3 Verify BUG-22-02 fix: IBKR Greeks units standardized
  - [x] 13.4 Verify BUG-17-03 fix: Adaptive tolerance convergence
  - [x] 13.5 Verify BUG-18-03 fix: NaN filtered from price_series
  - [x] 13.6 Verify BUG-18-04 fix: Returns None on failure
  - [x] 13.7 Verify BUG-18-05 fix: Conflicting signals detected
  - [x] 13.8 Verify BUG-22-03 fix: Per-strike iv_rank calculated
  - [x] 13.9 Verify BUG-22-05 fix: composite_score capped at 100
  - [x] 13.10 Verify BUG-22-07 fix: mark_price field exists
  - [x] 13.11 Verify BUG-22-08 fix: No cache collision across tickers

## Phase 4: Preservation Tests

- [x] 14. Write and run preservation property tests
  - **Property 2: Preservation** - Unchanged Behaviors
  - **IMPORTANT**: Follow observation-first methodology
  - Observe behavior on FIXED code for non-buggy inputs
  - Write property-based tests capturing observed behavior patterns from Preservation Requirements
  - Property-based testing generates many test cases for stronger guarantees
  - Run tests on FIXED code
  - **EXPECTED OUTCOME**: Tests PASS (confirms no regressions)
  - Mark task complete when tests are written, run, and passing on fixed code
  - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.8, 3.9, 3.10, 3.11_

  - [x] 14.1 Long Call/Put win_probability preservation test
    - Generate random Long Call/Put scenarios
    - Verify win_probability = delta (unchanged)
    - Property: For all Long strategies, win_probability calculation consistent

  - [x] 14.2 Normal IV range preservation test
    - Generate random IV in [0.05, 3.0] and [5.0, 300.0]
    - Verify _normalize_iv() behavior unchanged
    - Property: For normal ranges, normalization logic consistent

  - [x] 14.3 Normal price convergence preservation test
    - Generate random option prices in [$1, $10]
    - Verify calculate_implied_volatility() convergence unchanged
    - Property: For normal prices, convergence behavior consistent

  - [x] 14.4 Clean price_series HV preservation test
    - Generate random price_series without NaN
    - Verify calculate_hv() results unchanged
    - Property: For clean data, HV calculation consistent

  - [x] 14.5 Successful iv_rank preservation test
    - Generate random valid IV history
    - Verify calculate_iv_rank() returns unchanged
    - Property: For successful calculations, return values consistent

  - [x] 14.6 Consistent IV signals preservation test
    - Generate random consistent IV signals (rank and percentile aligned)
    - Verify get_iv_recommendation() unchanged
    - Property: For consistent signals, recommendation logic consistent

  - [x] 14.7 Other score calculations preservation test
    - Generate random strike data
    - Verify liquidity_score, greeks_score unchanged
    - Property: For all strikes, other scores consistent

  - [x] 14.8 Composite score without bonus preservation test
    - Generate random scenarios with bonus_score=0
    - Verify calculate_composite_score() unchanged
    - Property: For no bonus scenarios, scoring consistent

  - [x] 14.9 Other StrikeAnalysis fields preservation test
    - Generate random option data
    - Verify bid, ask, delta, gamma fields unchanged
    - Property: For all fields, population logic consistent

  - [x] 14.10 Same-ticker cache preservation test
    - Calculate Greeks for same ticker multiple times
    - Verify cache hit rate and results unchanged
    - Property: For same ticker, cache behavior consistent

## Phase 5: Integration and Final Validation

- [x] 15. Run integration tests
  - Test complete strike analysis flow from option_chain to recommendations
  - Test Short Put strategy complete calculation with win_probability and expected_return
  - Test high volatility scenarios (IV > 300%) with _normalize_iv and downstream calculations
  - Test mixed IBKR and BS Greeks scenarios with unit standardization
  - Test extreme price options ($0.05, $100) IV calculation with convergence
  - Test historical prices with missing data for HV calculation robustness
  - Test conflicting IV signal scenarios for recommendation logic
  - Test multiple tickers parallel analysis for cache isolation
  - Test all 11 bugs combined scenarios to verify fixes don't interfere
  - Verify all existing integration tests continue to pass

- [x] 16. Checkpoint - Ensure all tests pass
  - Ensure all bug condition tests pass (task 13)
  - Ensure all preservation tests pass (task 14)
  - Ensure all integration tests pass (task 15)
  - Ask the user if questions arise
