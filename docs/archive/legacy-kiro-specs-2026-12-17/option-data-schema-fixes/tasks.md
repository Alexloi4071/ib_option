r# Implementation Plan

- [ ] 1. Write bug condition exploration tests
  - **Property 1: Bug Condition** - Schema Inconsistencies and Undefined Variable
  - **CRITICAL**: These tests MUST FAIL on unfixed code - failure confirms the bugs exist
  - **DO NOT attempt to fix the tests or the code when they fail**
  - **NOTE**: These tests encode the expected behavior - they will validate the fix when they pass after implementation
  - **GOAL**: Surface counterexamples that demonstrate the three schema bugs exist
  - **Scoped PBT Approach**: Scope properties to concrete failing cases for reproducibility

  - [ ] 1.1 Test get_option_quote() returns 'impliedVolatility' field (not 'impliedVol')
    - Call `get_option_quote()` with valid option parameters (e.g., 'AAPL', 150.0, '2024-03-15', 'C')
    - Assert returned dict contains key 'impliedVolatility'
    - Assert returned dict does NOT contain key 'impliedVol'
    - Run on UNFIXED code
    - **EXPECTED OUTCOME**: Test FAILS (finds 'impliedVol' instead of 'impliedVolatility')
    - Document counterexample: actual field name found
    - _Requirements: 1.1, 2.1_

  - [ ] 1.2 Test get_option_quote() does not include 'iv_metadata' dict column
    - Call `get_option_quote()` with valid option parameters
    - Assert returned dict does NOT contain key 'iv_metadata'
    - Run on UNFIXED code
    - **EXPECTED OUTCOME**: Test FAILS (finds unhashable 'iv_metadata' dict)
    - Document counterexample: presence of iv_metadata field
    - _Requirements: 1.2, 2.2_

  - [ ] 1.3 Test _get_option_data() returns 'openInterest' field (not 'open_interest')
    - Call `_get_option_data()` with valid option contract
    - Assert returned dict contains key 'openInterest'
    - Assert returned dict does NOT contain key 'open_interest'
    - Run on UNFIXED code
    - **EXPECTED OUTCOME**: Test FAILS (finds 'open_interest' instead of 'openInterest')
    - Document counterexample: actual field name found
    - _Requirements: 1.4, 2.4_

  - [ ] 1.4 Test _get_option_data() returns 'impliedVolatility' field (not 'implied_volatility')
    - Call `_get_option_data()` with valid option contract
    - Assert returned dict contains key 'impliedVolatility'
    - Assert returned dict does NOT contain key 'implied_volatility'
    - Run on UNFIXED code
    - **EXPECTED OUTCOME**: Test FAILS (finds 'implied_volatility' instead of 'impliedVolatility')
    - Document counterexample: actual field name found
    - _Requirements: 1.5, 2.5_

  - [ ] 1.5 Test _get_option_data() does not include 'iv_metadata' dict column
    - Call `_get_option_data()` with valid option contract
    - Assert returned dict does NOT contain key 'iv_metadata'
    - Run on UNFIXED code
    - **EXPECTED OUTCOME**: Test FAILS (finds unhashable 'iv_metadata' dict)
    - Document counterexample: presence of iv_metadata field
    - _Requirements: 1.6, 2.6_

  - [ ] 1.6 Test get_option_chain() defines 'ibkr_available' variable before use
    - Mock IBKR client to fail (simulate connection error)
    - Mock yfinance to succeed with valid option chain data
    - Call `get_option_chain()` to trigger yfinance fallback path
    - Trigger the merge logic that references 'ibkr_available'
    - Run on UNFIXED code
    - **EXPECTED OUTCOME**: Test FAILS with NameError: name 'ibkr_available' is not defined
    - Document counterexample: NameError traceback
    - _Requirements: 1.7, 2.7_

  - [ ] 1.7 Mark exploration phase complete
    - Review all documented counterexamples
    - Confirm bugs are reproducible and understood
    - Proceed to preservation tests

- [ ] 2. Write preservation property tests (BEFORE implementing fix)
  - **Property 2: Preservation** - Existing Functionality Unchanged
  - **IMPORTANT**: Follow observation-first methodology
  - Observe behavior on UNFIXED code for non-buggy aspects (IV values, Greeks, data quality)
  - Write property-based tests capturing observed behavior patterns from Preservation Requirements
  - Property-based testing generates many test cases for stronger guarantees
  - Run tests on UNFIXED code
  - **EXPECTED OUTCOME**: Tests PASS (confirms baseline behavior to preserve)

  - [ ] 2.1 Test IV normalization is preserved in get_option_quote()
    - Observe: Call `get_option_quote()` on UNFIXED code and record IV value from 'impliedVol' field
    - Write property: For any valid option, `result_fixed['impliedVolatility']` equals `result_original['impliedVol']`
    - Test that IV normalization using `IVNormalizer.normalize()` produces identical values
    - Verify test passes on UNFIXED code (comparing original field to itself)
    - _Requirements: 3.1, 3.4_

  - [ ] 2.2 Test IV normalization is preserved in _get_option_data()
    - Observe: Call `_get_option_data()` on UNFIXED code and record IV value from 'implied_volatility' field
    - Write property: For any valid option, `result_fixed['impliedVolatility']` equals `result_original['implied_volatility']`
    - Test that IV normalization produces identical values
    - Verify test passes on UNFIXED code
    - _Requirements: 3.1, 3.4_

  - [ ] 2.3 Test open interest values are preserved in _get_option_data()
    - Observe: Call `_get_option_data()` on UNFIXED code and record value from 'open_interest' field
    - Write property: For any valid option, `result_fixed['openInterest']` equals `result_original['open_interest']`
    - Verify test passes on UNFIXED code
    - _Requirements: 3.3_

  - [ ] 2.4 Test Greeks are preserved in get_option_quote()
    - Observe: Call `get_option_quote()` on UNFIXED code and record delta, gamma, theta, vega values
    - Write property: For any valid option, all Greeks (delta, gamma, theta, vega) have identical values before and after fix
    - Verify test passes on UNFIXED code
    - _Requirements: 3.3_

  - [ ] 2.5 Test Greeks are preserved in _get_option_data()
    - Observe: Call `_get_option_data()` on UNFIXED code and record Greeks values
    - Write property: For any valid option, all Greeks have identical values before and after fix
    - Verify test passes on UNFIXED code
    - _Requirements: 3.3_

  - [ ] 2.6 Test data quality assessment is preserved
    - Observe: Call both functions on UNFIXED code and record 'data_quality' field values
    - Write property: For any valid option, data quality assessment produces same results before and after fix
    - Verify test passes on UNFIXED code
    - _Requirements: 3.3_

  - [ ] 2.7 Test get_option_chain() IBKR prioritization is preserved
    - Observe: Call `get_option_chain()` with IBKR available on UNFIXED code
    - Write property: When IBKR is available, IBKR snapshot data is prioritized over yfinance
    - Verify test passes on UNFIXED code
    - _Requirements: 3.5_

  - [ ] 2.8 Test get_option_chain_snapshot() remains unchanged
    - Observe: Call `get_option_chain_snapshot()` on UNFIXED code
    - Write property: Function continues to use `_convert_ticker_to_option_snapshot()` helper and returns OptionSnapshotSchema format
    - Verify test passes on UNFIXED code
    - _Requirements: 3.2_

  - [ ] 2.9 Test existing tests in test_stage123_fixes.py still pass
    - Run all existing tests in `test_stage123_fixes.py` on UNFIXED code
    - Document which tests pass (baseline)
    - Write property: All tests that pass on UNFIXED code must continue to pass on FIXED code
    - _Requirements: 3.6_

  - [ ] 2.10 Mark preservation phase complete
    - Review all preservation tests
    - Confirm all tests pass on UNFIXED code
    - Proceed to implementation

- [ ] 3. Fix for option data schema inconsistencies

  - [ ] 3.1 Fix get_option_quote() schema compliance
    - Open `data_layer/ibkr_client.py`
    - Navigate to `get_option_quote()` function (around line 1400)
    - Locate the field assignment for implied volatility (around line 1490)
    - Change `result['impliedVol']` to `result['impliedVolatility']`
    - Locate the `iv_metadata` dict creation block (around lines 1491-1497)
    - Delete the entire `result['iv_metadata'] = {...}` block
    - Preserve the `IVNormalizer.normalize()` call and assignment to the renamed field
    - Verify no other references to 'impliedVol' or 'iv_metadata' in this function
    - _Bug_Condition: isBugCondition(output) where output contains 'impliedVol' or 'iv_metadata'_
    - _Expected_Behavior: output contains 'impliedVolatility' and no 'iv_metadata'_
    - _Preservation: IV normalization, Greeks, data quality unchanged_
    - _Requirements: 1.1, 1.2, 1.3, 2.1, 2.2, 2.3, 3.1, 3.3, 3.4_

  - [ ] 3.2 Fix _get_option_data() schema compliance
    - Open `data_layer/ibkr_client.py`
    - Navigate to `_get_option_data()` function (around line 1614)
    - Locate the return dict construction (around lines 1650-1652)
    - Change `'open_interest'` to `'openInterest'` in return dict
    - Change `'implied_volatility'` to `'impliedVolatility'` in return dict
    - Delete `'iv_metadata': iv_metadata,` from return dict
    - Locate the `iv_metadata` variable creation block (around lines 1630-1638)
    - Delete the entire `iv_metadata = {...}` variable creation block
    - Preserve the `IVNormalizer.normalize()` call and assignment to the renamed field
    - Verify no other references to snake_case field names or 'iv_metadata' in this function
    - _Bug_Condition: isBugCondition(output) where output contains 'open_interest', 'implied_volatility', or 'iv_metadata'_
    - _Expected_Behavior: output contains 'openInterest', 'impliedVolatility', and no 'iv_metadata'_
    - _Preservation: IV normalization, Greeks, data quality unchanged_
    - _Requirements: 1.4, 1.5, 1.6, 2.4, 2.5, 2.6, 3.1, 3.3, 3.4_

  - [ ] 3.3 Fix get_option_chain() undefined variable
    - Open `data_layer/data_fetcher.py`
    - Navigate to `get_option_chain()` function (around line 3635)
    - Locate the function start (after the logger.info line, around line 3655)
    - Add `ibkr_available = False` at the start of the function
    - Locate the IBKR success block (after successful IBKR data retrieval, around line 3700)
    - Add `ibkr_available = True` inside the IBKR success block
    - Verify the existing merge logic that uses `ibkr_available` remains unchanged
    - Verify no other undefined variables in the yfinance fallback path
    - _Bug_Condition: isBugCondition(execution) where 'ibkr_available' NOT IN local_variables_
    - _Expected_Behavior: 'ibkr_available' is defined before use, no NameError_
    - _Preservation: IBKR prioritization, merge logic unchanged_
    - _Requirements: 1.7, 2.7, 3.5_

  - [ ] 3.4 Verify bug condition exploration tests now pass
    - **Property 1: Expected Behavior** - Schema Compliance Achieved
    - **IMPORTANT**: Re-run the SAME tests from task 1 - do NOT write new tests
    - The tests from task 1 encode the expected behavior
    - When these tests pass, it confirms the expected behavior is satisfied
    - Run all exploration tests from step 1 (tasks 1.1-1.6)
    - **EXPECTED OUTCOME**: All tests PASS (confirms bugs are fixed)
    - Verify get_option_quote() returns 'impliedVolatility' field
    - Verify get_option_quote() does not include 'iv_metadata'
    - Verify _get_option_data() returns 'openInterest' and 'impliedVolatility' fields
    - Verify _get_option_data() does not include 'iv_metadata'
    - Verify get_option_chain() does not raise NameError
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7_

  - [ ] 3.5 Verify preservation tests still pass
    - **Property 2: Preservation** - Existing Functionality Preserved
    - **IMPORTANT**: Re-run the SAME tests from task 2 - do NOT write new tests
    - Run all preservation tests from step 2 (tasks 2.1-2.9)
    - **EXPECTED OUTCOME**: All tests PASS (confirms no regressions)
    - Verify IV normalization produces identical values (just different field names)
    - Verify open interest values are identical
    - Verify Greeks are identical
    - Verify data quality assessment is identical
    - Verify get_option_chain() IBKR prioritization unchanged
    - Verify get_option_chain_snapshot() unchanged
    - Verify all existing tests in test_stage123_fixes.py still pass
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6_

  - [ ] 3.6 Test DataFrame operations with fixed data
    - Create DataFrame with option data from fixed functions
    - Test groupby operation (should not raise unhashable type error)
    - Test merge operation (should not raise unhashable type error)
    - Test pivot operation (should not raise unhashable type error)
    - Verify all operations complete successfully
    - _Requirements: 1.2, 1.6, 2.2, 2.6_

- [ ] 4. Checkpoint - Ensure all tests pass
  - Run all exploration tests (task 1) - should now PASS
  - Run all preservation tests (task 2) - should still PASS
  - Run all existing tests in test_stage123_fixes.py - should still PASS
  - Run DataFrame operation tests (task 3.6) - should PASS
  - Verify no unhashable type errors occur
  - Verify no NameError occurs in get_option_chain()
  - Verify all field names match OptionSnapshotSchema
  - Ask the user if questions arise
