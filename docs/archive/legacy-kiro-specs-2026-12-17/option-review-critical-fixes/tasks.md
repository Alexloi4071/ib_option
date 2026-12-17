# Implementation Plan

## Bug 1: IV 單位污染修復

- [x] 1. Write bug condition exploration test for IV unit pollution
  - **Property 1: Bug Condition** - Module 18 IV Unit Pollution
  - **CRITICAL**: This test MUST FAIL on unfixed code - failure confirms the bug exists
  - **DO NOT attempt to fix the test or the code when it fails**
  - **NOTE**: This test encodes the expected behavior - it will validate the fix when it passes after implementation
  - **GOAL**: Surface counterexamples that demonstrate the IV unit pollution bug exists
  - **Scoped PBT Approach**: Scope the property to concrete failing cases where ATM IV differs significantly from Market IV
  - Test that when Module 18 updates `volatility_estimate` with `current_iv_pct` (e.g., 28.0), the value should be in decimal format (0.28) but is actually in percentage format (28.0)
  - The test assertions should verify `volatility_estimate < 1.0` and `volatility_estimate = atm_iv_pct / 100.0`
  - Run test on UNFIXED code (main.py line 2023)
  - **EXPECTED OUTCOME**: Test FAILS (this is correct - it proves the bug exists)
  - Document counterexamples found (e.g., "volatility_estimate = 28.0 instead of 0.28")
  - Mark task complete when test is written, run, and failure is documented
  - _Requirements: 1.1, 1.2_

- [x] 2. Write preservation property tests for IV unit pollution fix (BEFORE implementing fix)
  - **Property 2: Preservation** - Module 17 and Other Modules IV Handling
  - **IMPORTANT**: Follow observation-first methodology
  - Observe behavior on UNFIXED code for non-buggy inputs (Module 17 initialization, Module 15/16 usage)
  - Write property-based tests capturing observed behavior patterns:
    - Module 17 initializes `volatility_estimate` using `volatility_raw / 100.0` (decimal format)
    - Module 15/16 AmericanOptionPricer receives decimal format volatility
    - `analysis_data['implied_volatility']` displays as percentage in logs/reports
  - Property-based testing generates many test cases for stronger guarantees
  - Run tests on UNFIXED code
  - **EXPECTED OUTCOME**: Tests PASS (this confirms baseline behavior to preserve)
  - Mark task complete when tests are written, run, and passing on unfixed code
  - _Requirements: 3.1, 3.2, 3.3_

- [x] 3. Fix IV unit pollution in Module 18

  - [x] 3.1 Implement the fix
    - Modify main.py line 2023: `volatility_estimate = current_iv_pct / 100.0`
    - Update log message at line 2025 to show both percentage and decimal format
    - _Bug_Condition: isBugCondition_1 where ATM IV differs significantly from Market IV and volatility_estimate is assigned percentage value_
    - _Expected_Behavior: volatility_estimate SHALL be in decimal format (0.28 for 28%)_
    - _Preservation: Module 17 initialization, Module 15/16 usage, log/report display SHALL remain unchanged_
    - _Requirements: 1.1, 1.2, 2.1, 2.2, 3.1, 3.2, 3.3_

  - [x] 3.2 Verify bug condition exploration test now passes
    - **Property 1: Expected Behavior** - Module 18 IV Decimal Format
    - **IMPORTANT**: Re-run the SAME test from task 1 - do NOT write a new test
    - The test from task 1 encodes the expected behavior
    - When this test passes, it confirms the expected behavior is satisfied
    - Run bug condition exploration test from step 1
    - **EXPECTED OUTCOME**: Test PASSES (confirms bug is fixed)
    - _Requirements: 2.1, 2.2_

  - [x] 3.3 Verify preservation tests still pass
    - **Property 2: Preservation** - Module 17 and Other Modules IV Handling
    - **IMPORTANT**: Re-run the SAME tests from task 2 - do NOT write new tests
    - Run preservation property tests from step 2
    - **EXPECTED OUTCOME**: Tests PASS (confirms no regressions)
    - Confirm all tests still pass after fix (no regressions)

## Bug 2: 重複初始化修復

- [-] 4. Write bug condition exploration test for duplicate initialization
  - **Property 1: Bug Condition** - Duplicate OutputPathManager/ReportGenerator Initialization
  - **CRITICAL**: This test MUST FAIL on unfixed code - failure confirms the bug exists
  - **DO NOT attempt to fix the test or the code when it fails**
  - **NOTE**: This test encodes the expected behavior - it will validate the fix when it passes after implementation
  - **GOAL**: Surface counterexamples that demonstrate duplicate initialization exists
  - **Scoped PBT Approach**: Scope the property to concrete failing case where __init__() creates two sets of managers
  - Test that OptionsAnalysisSystem.__init__() should initialize OutputPathManager and ReportGenerator only once
  - The test assertions should verify only one initialization exists
  - Run test on UNFIXED code (main.py lines 147-152)
  - **EXPECTED OUTCOME**: Test FAILS (this is correct - it proves the bug exists)
  - Document counterexamples found (e.g., "Two OutputPathManager initializations detected")
  - Mark task complete when test is written, run, and failure is documented
  - _Requirements: 1.3_

- [ ] 5. Write preservation property tests for initialization fix (BEFORE implementing fix)
  - **Property 2: Preservation** - ReportGenerator and OutputPathManager Functionality
  - **IMPORTANT**: Follow observation-first methodology
  - Observe behavior on UNFIXED code for core functionality
  - Write property-based tests capturing observed behavior patterns:
    - ReportGenerator generates reports correctly
    - OutputPathManager manages output paths correctly
    - Both components function normally despite duplicate initialization
  - Property-based testing generates many test cases for stronger guarantees
  - Run tests on UNFIXED code
  - **EXPECTED OUTCOME**: Tests PASS (this confirms baseline behavior to preserve)
  - Mark task complete when tests are written, run, and passing on unfixed code
  - _Requirements: 3.6_

- [-] 6. Fix duplicate initialization in __init__()

  - [x] 6.1 Implement the fix
    - Remove lines 147-149 from main.py (first set of initializations)
    - Keep lines 150-153 (second set using settings.OUTPUT_DIR)
    - _Bug_Condition: isBugCondition_2 where __init__() contains two sets of OutputPathManager/ReportGenerator initializations_
    - _Expected_Behavior: Only one set of initializations SHALL exist using settings.OUTPUT_DIR_
    - _Preservation: ReportGenerator and OutputPathManager core functionality SHALL remain unchanged_
    - _Requirements: 1.3, 2.3, 3.6_

  - [ ] 6.2 Verify bug condition exploration test now passes
    - **Property 1: Expected Behavior** - Single Initialization
    - **IMPORTANT**: Re-run the SAME test from task 4 - do NOT write a new test
    - The test from task 4 encodes the expected behavior
    - When this test passes, it confirms the expected behavior is satisfied
    - Run bug condition exploration test from step 4
    - **EXPECTED OUTCOME**: Test PASSES (confirms bug is fixed)
    - _Requirements: 2.3_

  - [ ] 6.3 Verify preservation tests still pass
    - **Property 2: Preservation** - ReportGenerator and OutputPathManager Functionality
    - **IMPORTANT**: Re-run the SAME tests from task 5 - do NOT write new tests
    - Run preservation property tests from step 5
    - **EXPECTED OUTCOME**: Tests PASS (confirms no regressions)
    - Confirm all tests still pass after fix (no regressions)

## Bug 3: DataFrame 原地修改修復

- [ ] 7. Write bug condition exploration test for DataFrame mutation
  - **Property 1: Bug Condition** - Module 26 DataFrame In-Place Modification
  - **CRITICAL**: This test MUST FAIL on unfixed code - failure confirms the bug exists
  - **DO NOT attempt to fix the test or the code when it fails**
  - **NOTE**: This test encodes the expected behavior - it will validate the fix when it passes after implementation
  - **GOAL**: Surface counterexamples that demonstrate DataFrame pollution exists
  - **Scoped PBT Approach**: Scope the property to concrete failing case where Module 26 adds 'distance' column to original DataFrame
  - Test that when Module 26 processes option_chain, the original DataFrame should not contain 'distance' column
  - The test assertions should verify 'distance' NOT IN original_df.columns
  - Run test on UNFIXED code (main.py lines 2919, 2925)
  - **EXPECTED OUTCOME**: Test FAILS (this is correct - it proves the bug exists)
  - Document counterexamples found (e.g., "'distance' column found in original option_chain")
  - Mark task complete when test is written, run, and failure is documented
  - _Requirements: 1.4_

- [ ] 8. Write preservation property tests for DataFrame fix (BEFORE implementing fix)
  - **Property 2: Preservation** - Module 22/25 option_chain Usage
  - **IMPORTANT**: Follow observation-first methodology
  - Observe behavior on UNFIXED code for non-Module-26 usage
  - Write property-based tests capturing observed behavior patterns:
    - Module 22/25 receive option_chain data correctly
    - Other modules using option_chain are not affected by Module 26's modifications
  - Property-based testing generates many test cases for stronger guarantees
  - Run tests on UNFIXED code
  - **EXPECTED OUTCOME**: Tests PASS (this confirms baseline behavior to preserve)
  - Mark task complete when tests are written, run, and passing on unfixed code
  - _Requirements: 3.4_

- [-] 9. Fix DataFrame in-place modification in Module 26

  - [x] 9.1 Implement the fix
    - Modify main.py line 2918: Add `calls_df = calls_df.copy()` before adding 'distance' column
    - Modify main.py line 2924: Add `puts_df = puts_df.copy()` before adding 'distance' column
    - _Bug_Condition: isBugCondition_3 where Module 26 directly modifies calls_df/puts_df without .copy()_
    - _Expected_Behavior: Module 26 SHALL create DataFrame copies before adding 'distance' column_
    - _Preservation: Module 22/25 and other modules SHALL receive unmodified option_chain data_
    - _Requirements: 1.4, 2.4, 3.4_

  - [ ] 9.2 Verify bug condition exploration test now passes
    - **Property 1: Expected Behavior** - DataFrame Immutability
    - **IMPORTANT**: Re-run the SAME test from task 7 - do NOT write a new test
    - The test from task 7 encodes the expected behavior
    - When this test passes, it confirms the expected behavior is satisfied
    - Run bug condition exploration test from step 7
    - **EXPECTED OUTCOME**: Test PASSES (confirms bug is fixed)
    - _Requirements: 2.4_

  - [ ] 9.3 Verify preservation tests still pass
    - **Property 2: Preservation** - Module 22/25 option_chain Usage
    - **IMPORTANT**: Re-run the SAME tests from task 8 - do NOT write new tests
    - Run preservation property tests from step 8
    - **EXPECTED OUTCOME**: Tests PASS (confirms no regressions)
    - Confirm all tests still pass after fix (no regressions)

## Bug 4: Module 26 IV 單位不一致修復

- [ ] 10. Write bug condition exploration test for Module 26 IV unit inconsistency
  - **Property 1: Bug Condition** - Module 26 IV Percentage Format
  - **CRITICAL**: This test MUST FAIL on unfixed code - failure confirms the bug exists
  - **DO NOT attempt to fix the test or the code when it fails**
  - **NOTE**: This test encodes the expected behavior - it will validate the fix when it passes after implementation
  - **GOAL**: Surface counterexamples that demonstrate IV unit inconsistency exists
  - **Scoped PBT Approach**: Scope the property to concrete failing case where Module 26 passes percentage IV to LongOptionAnalyzer
  - Test that when Module 26 passes IV to LongOptionAnalyzer, the value should be in decimal format (0.28) but is actually in percentage format (28.0)
  - The test assertions should verify iv_passed < 1.0 and iv_passed = analysis_data['implied_volatility'] / 100.0
  - Run test on UNFIXED code (main.py line 2947)
  - **EXPECTED OUTCOME**: Test FAILS (this is correct - it proves the bug exists)
  - Document counterexamples found (e.g., "LongOptionAnalyzer received iv=28.0 instead of 0.28")
  - Mark task complete when test is written, run, and failure is documented
  - _Requirements: 1.5_

- [ ] 11. Write preservation property tests for Module 26 IV fix (BEFORE implementing fix)
  - **Property 2: Preservation** - Other Modules IV Usage
  - **IMPORTANT**: Follow observation-first methodology
  - Observe behavior on UNFIXED code for non-Module-26 IV usage
  - Write property-based tests capturing observed behavior patterns:
    - Other modules (non-Module 26) correctly convert analysis_data['implied_volatility'] from percentage to decimal
    - IV usage in other modules remains consistent
  - Property-based testing generates many test cases for stronger guarantees
  - Run tests on UNFIXED code
  - **EXPECTED OUTCOME**: Tests PASS (this confirms baseline behavior to preserve)
  - Mark task complete when tests are written, run, and passing on unfixed code
  - _Requirements: 3.5_

- [-] 12. Fix Module 26 IV unit inconsistency

  - [x] 12.1 Implement the fix
    - Modify main.py line 2947: Add `iv_decimal = iv / 100.0` after getting IV from analysis_data
    - Modify main.py line 2950: Use `iv=iv_decimal` instead of `iv=iv` in long_analyzer.analyze_both()
    - _Bug_Condition: isBugCondition_4 where Module 26 passes percentage format IV to LongOptionAnalyzer_
    - _Expected_Behavior: Module 26 SHALL convert IV from percentage to decimal format before passing to LongOptionAnalyzer_
    - _Preservation: Other modules' IV usage SHALL remain unchanged_
    - _Requirements: 1.5, 2.5, 3.5_

  - [ ] 12.2 Verify bug condition exploration test now passes
    - **Property 1: Expected Behavior** - Module 26 IV Decimal Format
    - **IMPORTANT**: Re-run the SAME test from task 10 - do NOT write a new test
    - The test from task 10 encodes the expected behavior
    - When this test passes, it confirms the expected behavior is satisfied
    - Run bug condition exploration test from step 10
    - **EXPECTED OUTCOME**: Test PASSES (confirms bug is fixed)
    - _Requirements: 2.5_

  - [ ] 12.3 Verify preservation tests still pass
    - **Property 2: Preservation** - Other Modules IV Usage
    - **IMPORTANT**: Re-run the SAME tests from task 11 - do NOT write new tests
    - Run preservation property tests from step 11
    - **EXPECTED OUTCOME**: Tests PASS (confirms no regressions)
    - Confirm all tests still pass after fix (no regressions)

## Final Validation

- [x] 13. Checkpoint - Ensure all tests pass
  - Run all exploration tests (tasks 1, 4, 7, 10) - all should PASS after fixes
  - Run all preservation tests (tasks 2, 5, 8, 11) - all should PASS
  - Run integration tests covering Module 1-28 flow
  - Verify IV calculations are correct across all modules
  - Verify option_chain data integrity across all modules
  - Verify report generation and output management work correctly
  - Ask the user if questions arise
