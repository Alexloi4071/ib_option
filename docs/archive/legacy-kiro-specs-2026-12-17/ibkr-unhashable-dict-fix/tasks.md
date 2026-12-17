# Implementation Plan

- [ ] 1. Write bug condition exploration test
  - **Property 1: Bug Condition** - Unhashable Type in Object Column
  - **CRITICAL**: This test MUST FAIL on unfixed code - failure confirms the bug exists
  - **DO NOT attempt to fix the test or the code when it fails**
  - **NOTE**: This test encodes the expected behavior - it will validate the fix when it passes after implementation
  - **GOAL**: Surface counterexamples that demonstrate the bug exists
  - **Scoped PBT Approach**: Scope the property to concrete failing cases - DataFrames with object columns containing dict, list, or set values
  - Test that `_optimize_dataframe_memory` raises TypeError when processing DataFrames with:
    - `iv_metadata` column containing dict objects `{'original_value': float, 'normalized_value': float, 'source': str, 'ticker': str}`
    - Object columns containing list values `[1, 2, 3]`
    - Object columns containing set values `{1, 2, 3}`
    - Object columns with mixed types (strings and dicts)
  - Run test on UNFIXED code
  - **EXPECTED OUTCOME**: Test FAILS with TypeError: unhashable type: 'dict' (this is correct - it proves the bug exists)
  - Document counterexamples found to understand root cause (confirm error occurs at `nunique()` call)
  - Mark task complete when test is written, run, and failure is documented
  - _Requirements: 2.1_

- [ ] 2. Write preservation property tests (BEFORE implementing fix)
  - **Property 2: Preservation** - Existing Optimization Behavior
  - **IMPORTANT**: Follow observation-first methodology
  - Observe behavior on UNFIXED code for DataFrames with only hashable types:
    - Low-cardinality string columns (< 50% unique) are converted to categorical
    - High-cardinality string columns (>= 50% unique) remain as object type
    - Float64 columns are converted to float32
    - Empty DataFrames are returned unchanged
    - Columns that fail conversion (ValueError, OverflowError) are left unchanged
  - Write property-based tests capturing observed behavior patterns:
    - For all DataFrames with string columns where nunique < 50% of rows, verify categorical conversion
    - For all DataFrames with float64 columns, verify float32 conversion
    - For all empty DataFrames, verify no changes
    - For all DataFrames with high-cardinality strings, verify object type preserved
  - Property-based testing generates many test cases for stronger guarantees
  - Run tests on UNFIXED code
  - **EXPECTED OUTCOME**: Tests PASS (this confirms baseline behavior to preserve)
  - Mark task complete when tests are written, run, and passing on unfixed code
  - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5_

- [ ] 3. Fix for unhashable type error in _optimize_dataframe_memory

  - [ ] 3.1 Implement the fix in data_layer/data_fetcher.py
    - Add hashability check before calling `nunique()` on object columns
    - Sample the first non-null value to detect unhashable types (dict, list, set)
    - Use `isinstance(value, (dict, list, set))` to identify unhashable types
    - Skip optimization for columns containing unhashable types
    - Add debug logging when columns are skipped: `self.logger.debug(f"Skipping optimization for column '{col}' containing unhashable type: {type(sample_value).__name__}")`
    - Wrap the hashability check and `nunique()` call in try-except to handle edge cases (empty columns, KeyError, IndexError)
    - Preserve existing exception handling for `astype()` conversions (ValueError, TypeError)
    - Ensure float column optimization remains unchanged
    - _Bug_Condition: isBugCondition(input) where input.df[input.column_name].dtype == 'object' AND EXISTS value IN input.df[input.column_name] WHERE type(value) IN [dict, list, set] AND input.df[input.column_name].nunique() is called_
    - _Expected_Behavior: For any DataFrame where an object column contains unhashable types (dict, list, set), the method SHALL skip optimization for that column, log a debug message, and continue processing remaining columns without raising a TypeError_
    - _Preservation: String object columns with low cardinality must continue to be converted to categorical; float64 columns must continue to be converted to float32; empty DataFrames must continue to be returned unchanged; columns that fail conversion must continue to be left unchanged_
    - _Requirements: 2.1, 2.3, 3.1, 3.2, 3.3, 3.4, 3.5_

  - [ ] 3.2 Verify bug condition exploration test now passes
    - **Property 1: Expected Behavior** - Unhashable Type Handling
    - **IMPORTANT**: Re-run the SAME test from task 1 - do NOT write a new test
    - The test from task 1 encodes the expected behavior
    - When this test passes, it confirms the expected behavior is satisfied
    - Run bug condition exploration test from step 1
    - **EXPECTED OUTCOME**: Test PASSES (confirms bug is fixed - no TypeError raised, unhashable columns remain as object type)
    - _Requirements: 2.1, 2.3_

  - [ ] 3.3 Verify preservation tests still pass
    - **Property 2: Preservation** - Existing Optimization Behavior
    - **IMPORTANT**: Re-run the SAME tests from task 2 - do NOT write new tests
    - Run preservation property tests from step 2
    - **EXPECTED OUTCOME**: Tests PASS (confirms no regressions - string categorical conversion, float32 conversion, empty DataFrame handling all unchanged)
    - Confirm all tests still pass after fix (no regressions)

- [ ] 4. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.
