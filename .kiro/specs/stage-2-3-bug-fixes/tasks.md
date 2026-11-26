# Implementation Plan

## Task 1: Bug Condition Exploration Tests（探索性測試）

- [x] 1.1 Write P-1 field priority exploration test
  - **Property 1: Bug Condition** - Field-Level Priority Violation
  - **CRITICAL**: This test MUST FAIL on unfixed code - failure confirms the bug exists
  - **DO NOT attempt to fix the test or the code when it fails**
  - **NOTE**: This test encodes the expected behavior - it will validate the fix when it passes after implementation
  - **GOAL**: Surface counterexamples demonstrating that later data sources overwrite earlier sources
  - **Scoped PBT Approach**: Test concrete case where Finnhub provides `current_price=150.25` and yfinance provides `current_price=150.20`
  - Test that `get_stock_info()` returns `current_price=150.25` (Finnhub priority preserved)
  - Run test on UNFIXED code
  - **EXPECTED OUTCOME**: Test FAILS with `current_price=150.20` (proves yfinance overwrites Finnhub)
  - Document counterexamples found to understand root cause
  - Mark task complete when test is written, run, and failure is documented
  - _Requirements: 1.1, 2.1_

- [x] 1.2 Write P-2 ibkr_available flag exploration test
  - **Property 1: Bug Condition** - IBKR Flag Not Updated on Failure
  - **CRITICAL**: This test MUST FAIL on unfixed code - failure confirms the bug exists
  - **DO NOT attempt to fix the test or the code when it fails**
  - **GOAL**: Surface counterexamples showing flag remains True when IBKR fails
  - **Scoped PBT Approach**: Test concrete case where IBKR connection times out and fallback to yfinance occurs
  - Test that `get_option_chain()` sets `ibkr_available=False` when IBKR fails
  - Run test on UNFIXED code
  - **EXPECTED OUTCOME**: Test FAILS with `ibkr_available=True` (proves flag not updated)
  - Document counterexamples found
  - Mark task complete when test is written, run, and failure is documented
  - _Requirements: 1.2, 2.2_

- [x] 1.3 Write P-3 role confusion exploration test
  - **Property 1: Bug Condition** - get_stock_full_data Returns Main Price Fields
  - **CRITICAL**: This test MUST FAIL on unfixed code
  - **GOAL**: Confirm that `get_stock_full_data()` incorrectly returns main price fields
  - **Scoped PBT Approach**: Test that function returns `last_price`, `volume`, `bid`, `ask` fields
  - Test that these fields should NOT be present (only advanced fields expected)
  - Run test on UNFIXED code
  - **EXPECTED OUTCOME**: Test FAILS (proves main fields are returned)
  - Document counterexamples found
  - Mark task complete when test is written, run, and failure is documented
  - _Requirements: 1.3, 2.3_

- [x] 1.4 Write P-4 camelCase schema exploration test
  - **Property 1: Bug Condition** - IBKR Returns camelCase Field Names
  - **CRITICAL**: This test MUST FAIL on unfixed code
  - **GOAL**: Confirm IBKR returns camelCase instead of snake_case
  - **Scoped PBT Approach**: Test that `get_option_chain_snapshot()` returns fields like `lastPrice`, `impliedVolatility`
  - Test that snake_case fields (`last_price`, `implied_volatility`) are NOT present
  - Run test on UNFIXED code
  - **EXPECTED OUTCOME**: Test FAILS (proves camelCase is used)
  - Document counterexamples found
  - Mark task complete when test is written, run, and failure is documented
  - _Requirements: 1.4, 2.4_

- [x] 1.5 Write P-5 option_type format exploration test
  - **Property 1: Bug Condition** - option_type Uses 'C'/'P' Instead of 'call'/'put'
  - **CRITICAL**: This test MUST FAIL on unfixed code
  - **GOAL**: Confirm option_type uses 'C'/'P' format
  - **Scoped PBT Approach**: Test that `get_option_chain_snapshot()` returns `option_type` or `right` with values 'C'/'P'
  - Test that 'call'/'put' format is NOT used
  - Run test on UNFIXED code
  - **EXPECTED OUTCOME**: Test FAILS (proves 'C'/'P' format is used)
  - Document counterexamples found
  - Mark task complete when test is written, run, and failure is documented
  - _Requirements: 1.5, 2.5_

- [x] 1.6 Write P-7 Finnhub priority exploration test
  - **Property 1: Bug Condition** - Finnhub Not Prioritized in Historical Data
  - **CRITICAL**: This test MUST FAIL on unfixed code
  - **GOAL**: Confirm Finnhub is not prioritized in `get_historical_data()`
  - **Scoped PBT Approach**: Test that when multiple sources available, Finnhub is tried first
  - Inspect source order in `get_historical_data()` implementation
  - Run test on UNFIXED code
  - **EXPECTED OUTCOME**: Test FAILS (proves Finnhub not first priority)
  - Document counterexamples found
  - Mark task complete when test is written, run, and failure is documented
  - _Requirements: 1.6, 2.6_

- [x] 1.7 Write P-8 TypedDict structure exploration test
  - **Property 1: Bug Condition** - get_option_greeks/quote Don't Use TypedDict
  - **CRITICAL**: This test MUST FAIL on unfixed code
  - **GOAL**: Confirm functions return plain dict instead of TypedDict
  - **Scoped PBT Approach**: Test that `get_option_greeks()` and `get_option_quote()` return type is not TypedDict
  - Check return type annotations and actual return values
  - Run test on UNFIXED code
  - **EXPECTED OUTCOME**: Test FAILS (proves plain dict is used)
  - Document counterexamples found
  - Mark task complete when test is written, run, and failure is documented
  - _Requirements: 1.7, 2.7_

- [x] 1.8 Write REDUP-02 IV redundant calculation exploration test
  - **Property 1: Bug Condition** - module17 Called When IBKR IV Available
  - **CRITICAL**: This test MUST FAIL on unfixed code
  - **GOAL**: Confirm module17 is called even when IBKR provides valid IV
  - **Scoped PBT Approach**: Test with IBKR data containing `implied_volatility=0.35`
  - Mock module17 to track if it's called
  - Run test on UNFIXED code
  - **EXPECTED OUTCOME**: Test FAILS (proves module17 is called unnecessarily)
  - Document counterexamples found (e.g., "module17 called 20-60 iterations despite IBKR IV=0.35")
  - Mark task complete when test is written, run, and failure is documented
  - _Requirements: 1.8, 2.8_

- [x] 1.9 Write REDUP-03 delta=0.0 misjudgment exploration test
  - **Property 1: Bug Condition** - delta=0.0 Treated as Missing Data
  - **CRITICAL**: This test MUST FAIL on unfixed code
  - **GOAL**: Confirm delta=0.0 from IBKR is misjudged as missing data
  - **Scoped PBT Approach**: Test with deep OTM option where IBKR returns `delta=0.0`
  - Test that system incorrectly recalculates Greeks instead of using IBKR value
  - Run test on UNFIXED code
  - **EXPECTED OUTCOME**: Test FAILS (proves delta=0.0 triggers recalculation)
  - Document counterexamples found
  - Mark task complete when test is written, run, and failure is documented
  - _Requirements: 1.9, 2.9_

- [x] 1.10 Write BUG-16-05 Rho display exploration test
  - **Property 1: Bug Condition** - Rho Display Uses Double Division
  - **CRITICAL**: This test MUST FAIL on unfixed code
  - **GOAL**: Confirm Rho display divides by 100 twice
  - **Scoped PBT Approach**: Test that `__main__` code in module16 displays `rho / 100`
  - Calculate expected vs actual displayed value
  - Run test on UNFIXED code
  - **EXPECTED OUTCOME**: Test FAILS (proves double division makes value 100x smaller)
  - Document counterexamples found
  - Mark task complete when test is written, run, and failure is documented
  - _Requirements: 1.10, 2.10_

## Task 2: P-1 Field-Level Priority Fix（欄位級優先級修復）

- [x] 2.1 Implement _merge_with_priority() helper function
  - Create new helper function in `data_layer/data_fetcher.py`
  - Accept two dictionaries and priority order as parameters
  - Implement "don't overwrite filled fields" logic
  - Only copy from source dict when target field is None or missing
  - Add unit tests for merge function
  - _Bug_Condition: later_source_overwrites_earlier_source = True_
  - _Expected_Behavior: Preserve high-priority data (Finnhub > yfinance > IBKR)_
  - _Preservation: Single source data fetch behavior unchanged_
  - _Requirements: 1.1, 2.1, 3.1_

- [x] 2.2 Update get_stock_info() to use field-level priority
  - Replace `stock_data.update(ibkr_data)` with `stock_data = _merge_with_priority(stock_data, ibkr_data)`
  - Ensure Finnhub → yfinance → IBKR priority order
  - Test with multiple data sources providing overlapping fields
  - Verify high-priority data is preserved
  - _Bug_Condition: Simple dict.update() overwrites all fields_
  - _Expected_Behavior: Only fill missing fields from lower priority sources_
  - _Preservation: Single source behavior unchanged_
  - _Requirements: 1.1, 2.1, 3.1_

- [x] 2.3 Verify P-1 exploration test now passes
  - **Property 1: Expected Behavior** - Field-Level Priority Preserved
  - **IMPORTANT**: Re-run the SAME test from task 1.1 - do NOT write a new test
  - The test from task 1.1 encodes the expected behavior
  - When this test passes, it confirms Finnhub data is not overwritten by yfinance
  - Run field priority exploration test from step 1.1
  - **EXPECTED OUTCOME**: Test PASSES (confirms priority fix works)
  - _Requirements: 2.1_

## Task 3: P-2 ibkr_available Flag Fix（ibkr_available flag 修復）

- [x] 3.1 Add flag update in IBKR failure paths
  - In `get_option_chain()`, add `ibkr_available = False` in IBKR timeout except block
  - Add `ibkr_available = False` when IBKR returns empty data
  - Add `ibkr_available = False` when falling back to yfinance
  - Ensure flag consistency across all failure paths
  - _Bug_Condition: ibkr_failed AND NOT ibkr_available_flag_updated_
  - _Expected_Behavior: Flag correctly reflects IBKR data availability_
  - _Preservation: Normal IBKR connection behavior unchanged_
  - _Requirements: 1.2, 2.2, 3.2, 3.3_

- [x] 3.2 Verify P-2 exploration test now passes
  - **Property 1: Expected Behavior** - IBKR Flag Correctly Updated
  - **IMPORTANT**: Re-run the SAME test from task 1.2 - do NOT write a new test
  - Run ibkr_available flag exploration test from step 1.2
  - **EXPECTED OUTCOME**: Test PASSES (confirms flag is updated on failure)
  - _Requirements: 2.2_

## Task 4: P-3 get_stock_full_data Role Restriction（get_stock_full_data 角色限制）

- [x] 4.1 Remove main price fields from get_stock_full_data()
  - In `data_layer/ibkr_client.py`, remove `result['price']` assignment
  - Remove `result['bid']` and `result['ask']` assignments
  - Remove `result['volume']` assignment
  - Keep only advanced fields: `historical_volatility_30d`, `implied_volatility_30d`, `dividend_yield`, `mark_price`
  - Update function docstring to clarify it returns only advanced fields
  - _Bug_Condition: returns_main_price_fields = True_
  - _Expected_Behavior: Only return IBKR-specific advanced fields_
  - _Preservation: Advanced fields retrieval unchanged_
  - _Requirements: 1.3, 2.3, 3.3_

- [x] 4.2 Verify P-3 exploration test now passes
  - **Property 1: Expected Behavior** - Only Advanced Fields Returned
  - **IMPORTANT**: Re-run the SAME test from task 1.3 - do NOT write a new test
  - Run role confusion exploration test from step 1.3
  - **EXPECTED OUTCOME**: Test PASSES (confirms main fields removed)
  - _Requirements: 2.3_

## Task 5: P-4/P-5 Schema Unification（Schema 統一）

- [x] 5.1 Convert IBKR field names to snake_case
  - In `_convert_ticker_to_option_snapshot()`, change `lastPrice` to `last_price`
  - Change `markPrice` to `mark_price`
  - Change `openInterest` to `open_interest`
  - Change `impliedVolatility` to `implied_volatility`
  - Update all field references in the function
  - _Bug_Condition: field_naming == 'camelCase'_
  - _Expected_Behavior: Use consistent snake_case naming_
  - _Preservation: Data values unchanged, only field names_
  - _Requirements: 1.4, 2.4_

- [x] 5.2 Convert option_type to 'call'/'put' format
  - In `_convert_ticker_to_option_snapshot()`, change `'option_type': contract.right` to `'option_type': 'call' if contract.right == 'C' else 'put'`
  - Ensure all option type references use 'call'/'put' format
  - Update any downstream code that checks option_type
  - _Bug_Condition: option_type_format IN ['C', 'P']_
  - _Expected_Behavior: Use 'call'/'put' format consistently_
  - _Preservation: Option type logic unchanged, only format_
  - _Requirements: 1.5, 2.5_

- [x] 5.3 Verify P-4 exploration test now passes
  - **Property 1: Expected Behavior** - snake_case Field Names
  - **IMPORTANT**: Re-run the SAME test from task 1.4 - do NOT write a new test
  - Run camelCase schema exploration test from step 1.4
  - **EXPECTED OUTCOME**: Test PASSES (confirms snake_case is used)
  - _Requirements: 2.4_

- [x] 5.4 Verify P-5 exploration test now passes
  - **Property 1: Expected Behavior** - 'call'/'put' Format
  - **IMPORTANT**: Re-run the SAME test from task 1.5 - do NOT write a new test
  - Run option_type format exploration test from step 1.5
  - **EXPECTED OUTCOME**: Test PASSES (confirms 'call'/'put' format)
  - _Requirements: 2.5_

## Task 6: P-7 Finnhub Priority Adjustment（Finnhub 優先級調整）

- [x] 6.1 Adjust data source order in get_historical_data()
  - In `data_layer/data_fetcher.py`, move Finnhub to first position in source list
  - Ensure order is: Finnhub → yfinance → IBKR
  - Update comments to reflect Finnhub as primary technical analysis source
  - _Bug_Condition: NOT finnhub_prioritized_
  - _Expected_Behavior: Finnhub prioritized for historical data_
  - _Preservation: Fallback behavior unchanged_
  - _Requirements: 1.6, 2.6_

- [x] 6.2 Verify P-7 exploration test now passes
  - **Property 1: Expected Behavior** - Finnhub Prioritized
  - **IMPORTANT**: Re-run the SAME test from task 1.6 - do NOT write a new test
  - Run Finnhub priority exploration test from step 1.6
  - **EXPECTED OUTCOME**: Test PASSES (confirms Finnhub is first)
  - _Requirements: 2.6_

## Task 7: P-8 TypedDict Structure Definition（TypedDict 結構定義）

- [x] 7.1 Define TypedDict structures for option data
  - In `data_layer/ibkr_client.py`, add `OptionGreeksData` TypedDict at file top
  - Add `OptionQuoteData` TypedDict with all required fields
  - Include proper type annotations for all fields
  - Add docstrings explaining each TypedDict
  - _Bug_Condition: NOT uses_typed_dict_
  - _Expected_Behavior: Use consistent TypedDict structures_
  - _Preservation: Data structure unchanged, only type annotations_
  - _Requirements: 1.7, 2.7_

- [x] 7.2 Update get_option_greeks() and get_option_quote() return types
  - Change `get_option_greeks()` return type annotation to `OptionGreeksData`
  - Change `get_option_quote()` return type annotation to `OptionQuoteData`
  - Ensure returned dictionaries match TypedDict structure
  - Update function docstrings
  - _Bug_Condition: Returns plain dict_
  - _Expected_Behavior: Return TypedDict for type safety_
  - _Preservation: Return values unchanged, only type annotations_
  - _Requirements: 1.7, 2.7_

- [x] 7.3 Verify P-8 exploration test now passes
  - **Property 1: Expected Behavior** - TypedDict Used
  - **IMPORTANT**: Re-run the SAME test from task 1.7 - do NOT write a new test
  - Run TypedDict structure exploration test from step 1.7
  - **EXPECTED OUTCOME**: Test PASSES (confirms TypedDict is used)
  - _Requirements: 2.7_

## Task 8: REDUP-02 IV Source Judgment（IV 來源判斷）

- [x] 8.1 Add IBKR IV check before calling module17
  - In `calculation_layer/module22_optimal_strike.py`, add "Strategy 0: Use IBKR IV" before existing strategies
  - Check `option.get('implied_volatility')` or `option.get('impliedVolatility')`
  - If IBKR IV exists and is valid (not None, not 0), return it directly with source='ibkr'
  - Only call module17 when IBKR IV is unavailable
  - Add logging to track IV source selection
  - _Bug_Condition: ibkr_iv_available AND calls_module17_
  - _Expected_Behavior: Prioritize IBKR IV, avoid redundant calculation_
  - _Preservation: Calculation when IV unavailable unchanged_
  - _Requirements: 1.8, 2.8, 3.4_

- [x] 8.2 Verify REDUP-02 exploration test now passes
  - **Property 1: Expected Behavior** - IBKR IV Prioritized
  - **IMPORTANT**: Re-run the SAME test from task 1.8 - do NOT write a new test
  - Run IV redundant calculation exploration test from step 1.8
  - **EXPECTED OUTCOME**: Test PASSES (confirms module17 not called when IBKR IV available)
  - _Requirements: 2.8_

## Task 9: REDUP-03 Delta Judgment Logic（Delta 判斷邏輯）

- [x] 9.1 Distinguish delta=0.0 from missing data
  - In `calculation_layer/module22_optimal_strike.py`, change `if delta is None` to `if delta is None or (delta == 0.0 and greeks_source != 'ibkr')`
  - Add logic: if `delta == 0.0` and source is IBKR, treat as valid deep OTM data
  - Only recalculate when delta is truly missing (None) or 0.0 from unreliable source
  - Add comments explaining the distinction
  - _Bug_Condition: delta == 0.0 AND recalculates_greeks_
  - _Expected_Behavior: Recognize valid delta=0.0 from IBKR_
  - _Preservation: Recalculation when delta missing unchanged_
  - _Requirements: 1.9, 2.9, 3.6_

- [x] 9.2 Verify REDUP-03 exploration test now passes
  - **Property 1: Expected Behavior** - delta=0.0 Recognized as Valid
  - **IMPORTANT**: Re-run the SAME test from task 1.9 - do NOT write a new test
  - Run delta=0.0 misjudgment exploration test from step 1.9
  - **EXPECTED OUTCOME**: Test PASSES (confirms delta=0.0 not misjudged)
  - _Requirements: 2.9_

## Task 10: BUG-16-05 Rho Display Correction（Rho 顯示修正）

- [x] 10.1 Fix Rho display logic in module16 __main__
  - In `calculation_layer/module16_greeks.py`, change `print(f"Rho: {result1.rho / 100:.4f}")` to `print(f"Rho: {result1.rho:.4f}")`
  - Remove unnecessary division by 100
  - Update comments to clarify Rho unit (per 1% rate change)
  - _Bug_Condition: applies_double_division = True_
  - _Expected_Behavior: Display Rho without extra division_
  - _Preservation: Rho calculation unchanged, only display_
  - _Requirements: 1.10, 2.10, 3.9_

- [x] 10.2 Verify BUG-16-05 exploration test now passes
  - **Property 1: Expected Behavior** - Rho Display Correct
  - **IMPORTANT**: Re-run the SAME test from task 1.10 - do NOT write a new test
  - Run Rho display exploration test from step 1.10
  - **EXPECTED OUTCOME**: Test PASSES (confirms Rho displays correctly)
  - _Requirements: 2.10_

## Task 11: Fix Checking Tests（修復驗證測試）

- [ ] 11.1 Write comprehensive fix validation tests
  - **Property 1: Expected Behavior** - All Bug Conditions Fixed
  - Test all 10 bug conditions with various input combinations
  - Verify P-1: Field-level priority preserved across all data sources
  - Verify P-2: ibkr_available flag correct in all failure scenarios
  - Verify P-3: get_stock_full_data returns only advanced fields
  - Verify P-4/P-5: Schema consistency (snake_case, 'call'/'put')
  - Verify P-7: Finnhub prioritized in historical data
  - Verify P-8: TypedDict structures used
  - Verify REDUP-02: IBKR IV prioritized, module17 skipped when available
  - Verify REDUP-03: delta=0.0 recognized as valid
  - Verify BUG-16-05: Rho displays correctly
  - All tests should PASS on fixed code
  - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8, 2.9, 2.10_

## Task 12: Preservation Checking Tests（回歸測試）

- [ ] 12.1 Write preservation property tests (observation-first)
  - **Property 2: Preservation** - Non-Buggy Operations Unchanged
  - **IMPORTANT**: Follow observation-first methodology
  - Observe behavior on FIXED code for non-buggy scenarios
  - Write property-based tests capturing observed behavior patterns
  - Test single data source scenarios (Finnhub only, yfinance only, IBKR only)
  - Test error handling when all sources fail
  - Test IBKR advanced fields retrieval when connection normal
  - Test IV/Greeks calculation when data sources don't provide them
  - Test direct module15/16 calls
  - Test input validation and error handling
  - Test Greeks units and calculations
  - Test multi-strike and multi-expiry option chains
  - Verify all tests PASS on FIXED code
  - **EXPECTED OUTCOME**: All preservation tests PASS (confirms no regressions)
  - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.8, 3.9, 3.10_

## Task 13: Checkpoint - Ensure All Tests Pass

- [ ] 13.1 Run complete test suite
  - Run all exploration tests (should now pass after fixes)
  - Run all fix checking tests
  - Run all preservation tests
  - Verify no regressions in existing functionality
  - Ensure all 10 bug fixes are validated
  - Ask user if any questions or issues arise
  - _Requirements: All requirements 1.1-3.10_
