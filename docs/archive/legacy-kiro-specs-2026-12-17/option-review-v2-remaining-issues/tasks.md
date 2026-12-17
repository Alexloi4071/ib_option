# Implementation Plan

## BR-01: Unify Progress Total Definition

- [x] 1. Write bug condition exploration test for progress inconsistency
  - **Property 1: Bug Condition** - Progress Total Inconsistency Detection
  - **CRITICAL**: This test MUST FAIL on unfixed code - failure confirms the bug exists
  - **DO NOT attempt to fix the test or the code when it fails**
  - **NOTE**: This test encodes the expected behavior - it will validate the fix when it passes after implementation
  - **GOAL**: Surface counterexamples demonstrating inconsistent progress total usage
  - **Scoped PBT Approach**: Scope the property to concrete failing cases - Module 32 progress calls with different total values
  - Test that all `report_progress()` calls in main analysis workflow use the same `total` parameter (from Bug Condition in design)
  - The test assertions should verify `progress_call.total = TOTAL_ANALYSIS_STEPS` for all calls
  - Run test on UNFIXED code
  - **EXPECTED OUTCOME**: Test FAILS (this is correct - it proves inconsistent totals exist)
  - Document counterexamples found (e.g., "Module 32 uses total=5 while others use total=32")
  - Mark task complete when test is written, run, and failure is documented
  - _Requirements: 3.1, 3.4, 3.8_

- [x] 2. Write preservation property tests for progress reporting (BEFORE implementing fix)
  - **Property 2: Preservation** - Progress Description and Order Preservation
  - **IMPORTANT**: Follow observation-first methodology
  - Observe behavior on UNFIXED code for all progress reporting events
  - Record: progress descriptions, step ordering, module execution sequence
  - Write property-based tests capturing observed behavior patterns from Preservation Requirements
  - Property-based testing generates many test cases for stronger guarantees
  - Run tests on UNFIXED code
  - **EXPECTED OUTCOME**: Tests PASS (this confirms baseline behavior to preserve)
  - Mark task complete when tests are written, run, and passing on unfixed code
  - _Requirements: 4.1, 4.6_

- [x] 3. Fix progress total inconsistency

  - [x] 3.1 Implement unified progress total definition
    - Create or update `calculation_layer/workflow_config.py` with authoritative constant
    - Define `TOTAL_ANALYSIS_STEPS = 32` (or dynamic calculation if conditional modules exist)
    - Search all `report_progress(` calls in the codebase
    - Replace all hard-coded total parameters with `TOTAL_ANALYSIS_STEPS`
    - Pay special attention to Module 32 progress reporting logic
    - Update imports in all affected modules to use the authoritative constant
    - _Bug_Condition: isBugCondition_BR01(progress_call) where progress_call.total != TOTAL_ANALYSIS_STEPS_
    - _Expected_Behavior: FOR ALL progress_call IN analysis_workflow DO ASSERT progress_call.total = TOTAL_ANALYSIS_STEPS_
    - _Preservation: Progress descriptions and step ordering must remain unchanged_
    - _Requirements: 3.1, 3.4, 3.8, 4.1, 4.6_

  - [x] 3.2 Add validation mechanism (optional but recommended)
    - Create wrapper function `report_progress_validated(step, description)` ensuring consistent total usage
    - Update workflow documentation explaining `TOTAL_ANALYSIS_STEPS` maintenance rules
    - Add code review checklist item for future module additions
    - _Requirements: 3.8_

  - [x] 3.3 Verify bug condition exploration test now passes
    - **Property 1: Expected Behavior** - Unified Progress Total
    - **IMPORTANT**: Re-run the SAME test from task 1 - do NOT write a new test
    - The test from task 1 encodes the expected behavior
    - When this test passes, it confirms all progress calls use consistent total
    - Run bug condition exploration test from step 1
    - **EXPECTED OUTCOME**: Test PASSES (confirms progress inconsistency is fixed)
    - _Requirements: 3.1, 3.4, 3.8_

  - [x] 3.4 Verify preservation tests still pass
    - **Property 2: Preservation** - Progress Description and Order Preservation
    - **IMPORTANT**: Re-run the SAME tests from task 2 - do NOT write new tests
    - Run preservation property tests from step 2
    - **EXPECTED OUTCOME**: Tests PASS (confirms no regressions)
    - Confirm all progress descriptions and module execution order remain unchanged

- [x] 4. Checkpoint - Ensure BR-01 tests pass
  - Verify progress total exploration test passes
  - Verify preservation tests pass
  - Verify progress output is monotonic (1/32 to 32/32)
  - Ask user if questions arise

## BR-02: Prevent DataFrame Mutation in Module 27

- [x] 5. Write bug condition exploration test for DataFrame mutation
  - **Property 1: Bug Condition** - DataFrame Schema Pollution Detection
  - **CRITICAL**: This test MUST FAIL on unfixed code - failure confirms the bug exists
  - **DO NOT attempt to fix the test or the code when it fails**
  - **NOTE**: This test encodes the expected behavior - it will validate the fix when it passes after implementation
  - **GOAL**: Surface counterexamples demonstrating in-place DataFrame mutation
  - **Scoped PBT Approach**: Scope the property to concrete failing cases - Module 27 ATM selection with any valid option chain
  - Test that `calls_df.columns` and `puts_df.columns` remain unchanged after ATM selection (from Bug Condition in design)
  - The test assertions should verify no temporary fields like `strike_diff` appear in original DataFrames
  - Run test on UNFIXED code
  - **EXPECTED OUTCOME**: Test FAILS (this is correct - it proves DataFrame pollution exists)
  - Document counterexamples found (e.g., "calls_df gains 'strike_diff' column after Module 27 execution")
  - Mark task complete when test is written, run, and failure is documented
  - _Requirements: 3.2, 3.5, 3.6_

- [x] 6. Write preservation property tests for Module 27 functionality (BEFORE implementing fix)
  - **Property 2: Preservation** - ATM Selection Functional Equivalence
  - **IMPORTANT**: Follow observation-first methodology
  - Observe behavior on UNFIXED code for Module 27 ATM selection
  - Record: ATM call strikes, ATM put strikes, expiry comparison results
  - Write property-based tests capturing observed ATM selection behavior from Preservation Requirements
  - Property-based testing generates many test cases for stronger guarantees
  - Run tests on UNFIXED code
  - **EXPECTED OUTCOME**: Tests PASS (this confirms baseline behavior to preserve)
  - Mark task complete when tests are written, run, and passing on unfixed code
  - _Requirements: 4.2, 4.3, 4.7, 4.9_

- [x] 7. Fix DataFrame mutation in Module 27

  - [x] 7.1 Implement non-mutating ATM selection
    - Locate ATM selection logic in `calculation_layer/module27_atm_selection.py` (or actual file)
    - Create isolated working copies: `calls_work = calls_df.copy()` and `puts_work = puts_df.copy()`
    - Move all temporary field operations to working copies (e.g., `calls_work['strike_diff'] = ...`)
    - Ensure all sorting, filtering, and analysis use working copies only
    - Extract final results (ATM strikes) from working copies without modifying originals
    - Verify function returns without altering `calls_df` or `puts_df` schemas
    - _Bug_Condition: isBugCondition_BR02(operation) where operation adds temporary columns to shared DataFrames without copying_
    - _Expected_Behavior: FOR ALL atm_selection DO ASSERT original_schema = final_schema AND 'strike_diff' NOT IN final_columns_
    - _Preservation: ATM strike selection results and expiry comparisons must remain functionally equivalent_
    - _Requirements: 3.2, 3.5, 3.6, 4.2, 4.3, 4.7, 4.9_

  - [x] 7.2 Add schema validation assertions (optional but recommended)
    - Record original column sets at function entry
    - Assert schemas unchanged at function exit
    - Add defensive checks to catch future mutations
    - _Requirements: 3.6_

  - [x] 7.3 Verify bug condition exploration test now passes
    - **Property 1: Expected Behavior** - DataFrame Schema Immutability
    - **IMPORTANT**: Re-run the SAME test from task 5 - do NOT write a new test
    - The test from task 5 encodes the expected behavior
    - When this test passes, it confirms DataFrames remain unpolluted
    - Run bug condition exploration test from step 5
    - **EXPECTED OUTCOME**: Test PASSES (confirms DataFrame mutation is prevented)
    - _Requirements: 3.2, 3.5, 3.6_

  - [x] 7.4 Verify preservation tests still pass
    - **Property 2: Preservation** - ATM Selection Functional Equivalence
    - **IMPORTANT**: Re-run the SAME tests from task 6 - do NOT write new tests
    - Run preservation property tests from step 6
    - **EXPECTED OUTCOME**: Tests PASS (confirms no regressions)
    - Confirm ATM selection results remain functionally equivalent

- [x] 8. Checkpoint - Ensure BR-02 tests pass
  - Verify DataFrame mutation exploration test passes
  - Verify preservation tests pass
  - Verify no schema drift across multiple runs
  - Ask user if questions arise

## BR-03: Remove Duplicated Module32 Numbering

- [x] 9. Write bug condition exploration test for duplicate module numbering
  - **Property 1: Bug Condition** - Duplicate Module Identity Detection
  - **CRITICAL**: This test MUST FAIL on unfixed code - failure confirms the bug exists
  - **DO NOT attempt to fix the test or the code when it fails**
  - **NOTE**: This test encodes the expected behavior - it will validate the fix when it passes after implementation
  - **GOAL**: Surface counterexamples demonstrating duplicate module numbering
  - **Scoped PBT Approach**: Scope the property to concrete failing case - two files sharing module32 identity
  - Test that each module number in calculation_layer has exactly one owner (from Bug Condition in design)
  - The test assertions should verify no two files share the same extracted module number
  - Run test on UNFIXED code
  - **EXPECTED OUTCOME**: Test FAILS (this is correct - it proves duplicate module32 exists)
  - Document counterexamples found (e.g., "module32_american_pricing.py and module32_complex_strategies.py both use module32")
  - Mark task complete when test is written, run, and failure is documented
  - _Requirements: 3.3, 3.7_

- [x] 10. Write preservation property tests for American pricing and complex strategies (BEFORE implementing fix)
  - **Property 2: Preservation** - Pricing and Strategy Analysis Preservation
  - **IMPORTANT**: Follow observation-first methodology
  - Observe behavior on UNFIXED code for American pricing calculations
  - Observe behavior on UNFIXED code for Module 32 complex strategy analysis
  - Record: pricing results, strategy recommendations, analysis outputs
  - Write property-based tests capturing observed behavior patterns from Preservation Requirements
  - Property-based testing generates many test cases for stronger guarantees
  - Run tests on UNFIXED code
  - **EXPECTED OUTCOME**: Tests PASS (this confirms baseline behavior to preserve)
  - Mark task complete when tests are written, run, and passing on unfixed code
  - _Requirements: 4.4, 4.5, 4.8_

- [x] 11. Fix duplicated module32 numbering

  - [x] 11.1 Rename American pricing module to semantic name
    - Rename `module32_american_pricing.py` to `american_option_pricer.py`
    - Keep `module32_complex_strategies.py` as the sole Module 32
    - Update all imports: `from calculation_layer.american_option_pricer import ...`
    - Search and update all references in code, logs, and comments
    - Update requirements traceability documents to clarify "Module 32 = Complex Strategies Analysis"
    - _Bug_Condition: isBugCondition_BR03(file) where EXISTS other file with same module number_
    - _Expected_Behavior: FOR ALL module_file DO ASSERT unique module_number OR module_number IS NULL_
    - _Preservation: American pricing results and complex strategy analysis must remain functionally equivalent_
    - _Requirements: 3.3, 3.7, 4.4, 4.5, 4.8_

  - [x] 11.2 Create naming convention documentation (optional but recommended)
    - Document calculation layer naming rules
    - Clarify `moduleXX_*.py` for user-facing modules vs `*_pricer.py` for internal engines
    - Add code review checklist for future module additions
    - Consider future namespace split (modules/ vs pricing_engines/) if needed
    - _Requirements: 3.8_

  - [x] 11.3 Verify bug condition exploration test now passes
    - **Property 1: Expected Behavior** - Unique Module Identity
    - **IMPORTANT**: Re-run the SAME test from task 9 - do NOT write a new test
    - The test from task 9 encodes the expected behavior
    - When this test passes, it confirms no duplicate module numbering exists
    - Run bug condition exploration test from step 9
    - **EXPECTED OUTCOME**: Test PASSES (confirms duplicate numbering is resolved)
    - _Requirements: 3.3, 3.7_

  - [x] 11.4 Verify preservation tests still pass
    - **Property 2: Preservation** - Pricing and Strategy Analysis Preservation
    - **IMPORTANT**: Re-run the SAME tests from task 10 - do NOT write new tests
    - Run preservation property tests from step 10
    - **EXPECTED OUTCOME**: Tests PASS (confirms no regressions)
    - Confirm American pricing and complex strategy analysis remain functionally equivalent

- [x] 12. Checkpoint - Ensure BR-03 tests pass
  - Verify duplicate module numbering exploration test passes
  - Verify preservation tests pass
  - Verify all imports resolve correctly
  - Ask user if questions arise

## Final Integration Validation

- [x] 13. Run full analysis smoke test
  - Execute complete 32-module analysis workflow
  - Verify progress is monotonic from 1/32 to 32/32
  - Verify no temporary columns appear in final output
  - Verify all modules execute without import errors
  - Verify results match baseline (no functional regressions)
  - _Requirements: All preservation requirements_

- [x] 14. Verify all acceptance criteria

  - [x] 14.1 Verify BR-01: Unified Progress Total
    - Confirm `TOTAL_ANALYSIS_STEPS` constant exists in `calculation_layer/workflow_config.py`
    - Verify all `report_progress()` calls in main.py use `TOTAL_ANALYSIS_STEPS`
    - Confirm progress monotonicity test passes
    - Verify no hard-coded total values remain in progress calls
    - _Requirements: 3.1, 3.4, 3.8_

  - [x] 14.2 Verify BR-02: DataFrame Schema Immutability
    - Confirm Module 27 ATM selection uses `calls_work = calls_df.copy()`
    - Confirm Module 27 ATM selection uses `puts_work = puts_df.copy()`
    - Verify DataFrame mutation exploration test now passes
    - Verify no `strike_diff` or temporary columns leak to original DataFrames
    - Confirm preservation tests for Module 27 functionality pass
    - _Requirements: 3.2, 3.5, 3.6_

  - [x] 14.3 Verify BR-03: Unique Module Identity
    - Confirm `module32_american_pricing.py` no longer exists (only .pyc cache remains)
    - Confirm `american_option_pricer.py` exists and is importable
    - Verify all imports updated to use `american_option_pricer`
    - Confirm `module32_complex_strategies.py` is the sole Module 32
    - Verify duplicate module numbering test passes
    - Confirm no import errors in full analysis
    - _Requirements: 3.3, 3.7_

  - [x] 14.4 Verify All Preservation Tests Pass
    - Confirm all Property 2 tests pass (pricing, strategies, ATM selection)
    - Verify functional equivalence maintained across all modules
    - Confirm no regressions in calculation accuracy
    - _Requirements: 4.1-4.10_

  - [x] 14.5 Verify Documentation Updated
    - Confirm bugfix.md documents all three fixes
    - Confirm design.md includes implementation details
    - Verify tasks.md reflects completed status
    - Check that code comments reference BR-01, BR-02, BR-03 fixes
    - _Requirements: 3.8_

  - [x] 14.6 Final Integration Check
    - Run full analysis smoke test and confirm all checks pass
    - Verify no new bugs introduced
    - Confirm all test suites pass
    - Validate Definition of Done criteria met
