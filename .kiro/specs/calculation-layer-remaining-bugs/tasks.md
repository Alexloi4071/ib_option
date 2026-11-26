# Implementation Plan

## Overview

本任務文檔針對 calculation layer 中發現的 7 個 bugs 進行修復。修復策略採用探索式 bugfix 工作流：先編寫測試理解 bug，再實施修復，最後驗證修復效果和保留現有功能。

修復範圍：
- Bug 1: module26 預設值掩蓋數據缺漏（CRITICAL）
- Bug 2: module6 delta=0 時除零錯誤（CRITICAL）
- Bug 3: module36 volume=0 時除零錯誤（需驗證是否已修復）
- Bug 4: module25 curve fitting 數據點不足（需先調查）
- Bug 5: module27 IV diff 計算缺 None 保護（CRITICAL）

---

## Bug 1: module26 預設值掩蓋數據缺漏

### Exploration Phase

- [x] 1. Write bug condition exploration test for module26 default values
  - **Property 1: Bug Condition** - module26 Default Values Mask Missing Data
  - **CRITICAL**: This test MUST FAIL on unfixed code - failure confirms the bug exists
  - **DO NOT attempt to fix the test or the code when it fails**
  - **NOTE**: This test encodes the expected behavior - it will validate the fix when it passes after implementation
  - **GOAL**: Surface counterexamples that demonstrate the bug exists
  - **Scoped PBT Approach**: Scope the property to concrete failing cases: missing iv/theta parameters, decimal IV format
  - Test implementation details from Bug Condition in design:
    - Case 1: Call `analyze_long_call()` without `iv` parameter → should detect missing data but currently returns "🟢 低 IV"
    - Case 2: Call `analyze_long_call()` without `theta` parameter → should detect missing data but currently returns "🟢 極低風險"
    - Case 3: Call with `iv=0.55` (decimal format) → should recognize as 55% IV but currently misclassifies as "低 IV"
  - The test assertions should match the Expected Behavior Properties from design (requirements 2.1, 2.2, 2.3)
  - Run test on UNFIXED code
  - **EXPECTED OUTCOME**: Test FAILS (this is correct - it proves the bug exists)
  - Document counterexamples found to understand root cause
  - Mark task complete when test is written, run, and failure is documented
  - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5_

- [x] 2. Write preservation property tests for module26 (BEFORE implementing fix)
  - **Property 2: Preservation** - module26 Valid Data Processing
  - **IMPORTANT**: Follow observation-first methodology
  - Observe behavior on UNFIXED code for non-buggy inputs:
    - Valid IV in percentage format (20.0-100.0) with valid theta (-5.0 to -0.01)
    - Complete option data with all Greeks present
  - Write property-based tests capturing observed behavior patterns from Preservation Requirements:
    - For valid IV (20-100%) and theta (<0), analysis results should remain unchanged
    - Complete data should produce full analysis with leverage, scenario, theta, IV, and scoring
  - Property-based testing generates many test cases for stronger guarantees
  - Run tests on UNFIXED code
  - **EXPECTED OUTCOME**: Tests PASS (this confirms baseline behavior to preserve)
  - Mark task complete when tests are written, run, and passing on unfixed code
  - _Requirements: 3.1, 3.2_

### Implementation Phase

- [x] 3. Fix module26 default value handling

  - [x] 3.1 Implement the fix in module26_long_option_analysis.py
    - Change function signatures: `iv: Optional[float] = None`, `theta: Optional[float] = None`
    - Add import: `from typing import Dict, Any, Optional`
    - Modify `_analyze_theta()` to check `if theta is None:` and return data insufficient result
    - Modify `_analyze_iv_for_long()` to check `if iv is None:` and return data insufficient result
    - Add IV standardization: `iv_pct = iv * 100 if iv <= 1.0 else iv`
    - Update both `analyze_long_call()` and `analyze_long_put()` functions
    - _Bug_Condition: isBugCondition_Module26(input) where input.iv is NOT provided OR input.iv == 0.0 OR input.theta is NOT provided OR input.theta == 0.0 OR (input.iv is provided AND 0 < input.iv <= 1.0)_
    - _Expected_Behavior: Return "數據不足" message when iv/theta is None; standardize IV to percentage format_
    - _Preservation: Valid data processing (iv 20-100%, theta <0) must remain unchanged_
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 2.1, 2.2, 2.3_

  - [x] 3.2 Verify bug condition exploration test now passes
    - **Property 1: Expected Behavior** - module26 Correctly Handles Missing Data
    - **IMPORTANT**: Re-run the SAME test from task 1 - do NOT write a new test
    - The test from task 1 encodes the expected behavior
    - When this test passes, it confirms the expected behavior is satisfied
    - Run bug condition exploration test from step 1
    - **EXPECTED OUTCOME**: Test PASSES (confirms bug is fixed)
    - _Requirements: 2.1, 2.2, 2.3_

  - [x] 3.3 Verify preservation tests still pass
    - **Property 2: Preservation** - module26 Valid Data Processing Unchanged
    - **IMPORTANT**: Re-run the SAME tests from task 2 - do NOT write new tests
    - Run preservation property tests from step 2
    - **EXPECTED OUTCOME**: Tests PASS (confirms no regressions)
    - Confirm all tests still pass after fix (no regressions)
    - _Requirements: 3.1, 3.2_

---

## Bug 2: module6 delta=0 時除零錯誤

### Exploration Phase

- [x] 4. Write bug condition exploration test for module6 delta validation
  - **Property 1: Bug Condition** - module6 Delta Zero Division Error
  - **CRITICAL**: This test MUST FAIL on unfixed code - failure confirms the bug exists
  - **DO NOT attempt to fix the test or the code when it fails**
  - **NOTE**: This test encodes the expected behavior - it will validate the fix when it passes after implementation
  - **GOAL**: Surface counterexamples that demonstrate the bug exists
  - **Scoped PBT Approach**: Scope the property to concrete failing cases: delta=0.0, delta near zero (0.0001)
  - Test implementation details from Bug Condition in design:
    - Case 1: Call `calculate_with_delta()` with `option_delta=0.0` → should raise ValueError but currently raises ZeroDivisionError
    - Case 2: Call with `option_delta=0.0001` (deep OTM) → should raise ValueError but currently returns unreasonable large contract count
  - The test assertions should match the Expected Behavior Properties from design (requirements 2.4, 2.5)
  - Run test on UNFIXED code
  - **EXPECTED OUTCOME**: Test FAILS (this is correct - it proves the bug exists)
  - Document counterexamples found to understand root cause
  - Mark task complete when test is written, run, and failure is documented
  - _Requirements: 1.6, 1.7_

- [x] 5. Write preservation property tests for module6 (BEFORE implementing fix)
  - **Property 2: Preservation** - module6 Valid Delta Processing
  - **IMPORTANT**: Follow observation-first methodology
  - Observe behavior on UNFIXED code for non-buggy inputs:
    - Valid delta range (0.1-1.0) for normal options
    - ATM options (delta ≈ 0.5), ITM options (delta ≈ 0.8), OTM options (delta ≈ 0.2)
  - Write property-based tests capturing observed behavior patterns from Preservation Requirements:
    - For valid delta (0.1-1.0), hedge quantity calculation should remain unchanged
    - Coverage percentage and contract counts should be accurate
  - Property-based testing generates many test cases for stronger guarantees
  - Run tests on UNFIXED code
  - **EXPECTED OUTCOME**: Tests PASS (this confirms baseline behavior to preserve)
  - Mark task complete when tests are written, run, and passing on unfixed code
  - _Requirements: 3.3, 3.4_

### Implementation Phase

- [x] 6. Fix module6 delta validation

  - [x] 6.1 Implement the fix in module6_hedge_quantity.py
    - Add delta validation before division (after line 148): `if abs(option_delta) < 1e-6: raise ValueError(...)`
    - Improve error message to include suggestion: "深度 OTM 期權不適合用於對沖計算"
    - Keep existing range check (delta <= 0 or delta > 1)
    - _Bug_Condition: isBugCondition_Module6(input) where input.option_delta == 0.0 OR abs(input.option_delta) < 1e-6_
    - _Expected_Behavior: Raise ValueError with clear message when delta is zero or near-zero_
    - _Preservation: Valid delta (0.1-1.0) processing must remain unchanged_
    - _Requirements: 1.6, 1.7, 2.4, 2.5_

  - [x] 6.2 Verify bug condition exploration test now passes
    - **Property 1: Expected Behavior** - module6 Correctly Validates Delta
    - **IMPORTANT**: Re-run the SAME test from task 4 - do NOT write a new test
    - The test from task 4 encodes the expected behavior
    - When this test passes, it confirms the expected behavior is satisfied
    - Run bug condition exploration test from step 4
    - **EXPECTED OUTCOME**: Test PASSES (confirms bug is fixed)
    - _Requirements: 2.4, 2.5_

  - [x] 6.3 Verify preservation tests still pass
    - **Property 2: Preservation** - module6 Valid Delta Processing Unchanged
    - **IMPORTANT**: Re-run the SAME tests from task 5 - do NOT write new tests
    - Run preservation property tests from step 5
    - **EXPECTED OUTCOME**: Tests PASS (confirms no regressions)
    - Confirm all tests still pass after fix (no regressions)
    - _Requirements: 3.3, 3.4_

---

## Bug 3: module36 volume=0 時除零錯誤（驗證階段）

### Investigation Phase

- [x] 7. Investigate module36 zero volume protection
  - **GOAL**: Verify if Bug 3 is already fixed
  - Check `calculation_layer/module36_liquidity.py` line 229 for existing protection
  - Code review shows: `if volume_10min == 0: return 0.0` already exists
  - Write test to verify this protection is complete and covers all code paths
  - Test cases:
    - `volume_3min=0, volume_10min=0` → should return 0.0
    - `volume_3min=100, volume_10min=0` → should return 0.0
  - If tests pass: Bug is already fixed, mark as verified and skip to preservation tests
  - If tests fail: Bug still exists, proceed with fix implementation
  - _Requirements: 1.8, 1.9_

- [x] 8. Write preservation property tests for module36
  - **Property 2: Preservation** - module36 Valid Volume Processing
  - **IMPORTANT**: Follow observation-first methodology
  - Observe behavior on UNFIXED code for non-buggy inputs:
    - Normal trading volume data (volume > 0)
    - Acceleration scenarios (3min rate > 10min rate)
    - Deceleration scenarios (3min rate < 10min rate)
  - Write property-based tests capturing observed behavior patterns from Preservation Requirements:
    - For valid volume data, acceleration ratio calculation should remain unchanged
    - Breakout confirmation and exhaustion signal detection should work correctly
  - Property-based testing generates many test cases for stronger guarantees
  - Run tests on UNFIXED code
  - **EXPECTED OUTCOME**: Tests PASS (this confirms baseline behavior to preserve)
  - Mark task complete when tests are written, run, and passing on unfixed code
  - _Requirements: 3.5, 3.6_

### Conditional Implementation Phase

- [~] 9. Fix module36 zero volume handling (ONLY if investigation in task 7 shows bug still exists)
  - **NOTE**: Skip this task if task 7 verification shows bug is already fixed
  - Add early return in `calculate_acceleration_ratio()`: `if volume_10min == 0: return 0.0`
  - Ensure protection is placed before any division operations
  - _Bug_Condition: isBugCondition_Module36(input) where input.volume_10min == 0_
  - _Expected_Behavior: Return 0.0 when volume is zero, indicating no acceleration_
  - _Preservation: Valid volume data processing must remain unchanged_
  - _Requirements: 1.8, 1.9, 2.6, 2.7_

- [~] 10. Verify preservation tests still pass for module36
  - **Property 2: Preservation** - module36 Valid Volume Processing Unchanged
  - **IMPORTANT**: Re-run the SAME tests from task 8 - do NOT write new tests
  - Run preservation property tests from step 8
  - **EXPECTED OUTCOME**: Tests PASS (confirms no regressions)
  - Confirm all tests still pass after fix (no regressions)
  - _Requirements: 3.5, 3.6_

---

## Bug 4: module25 curve fitting 數據點不足（調查階段）

### Investigation Phase

- [x] 11. Investigate module25 curve fitting implementation
  - **GOAL**: Determine if Bug 4 actually exists
  - Check `calculation_layer/module25_volatility_smile.py` for curve fitting logic
  - Design document notes: Code does NOT use `scipy.optimize.curve_fit()`, uses custom `_calculate_smile()` method
  - Analyze `_calculate_smile()` and related methods to confirm if data point insufficiency is an issue
  - Test with low-liquidity option chain (< 3 valid IV points)
  - If issue exists: Proceed with exploration and fix
  - If issue does not exist: Document findings and skip to preservation tests only
  - _Requirements: 1.10, 1.11_

### Conditional Exploration Phase

- [x] 12. Write bug condition exploration test for module25 (ONLY if investigation shows bug exists)
  - **Property 1: Bug Condition** - module25 Insufficient Data Points
  - **CRITICAL**: This test MUST FAIL on unfixed code - failure confirms the bug exists
  - **DO NOT attempt to fix the test or the code when it fails**
  - **NOTE**: This test encodes the expected behavior - it will validate the fix when it passes after implementation
  - **GOAL**: Surface counterexamples that demonstrate the bug exists
  - **Scoped PBT Approach**: Scope the property to concrete failing cases: option chains with < 3 valid IV points
  - Test implementation details from Bug Condition in design:
    - Case 1: Option chain with only 2 valid IV points → should return insufficient data result but may crash or return unreliable curve
    - Case 2: Option chain with most IV values as None or 0 → should detect insufficient data
  - The test assertions should match the Expected Behavior Properties from design (requirements 2.8, 2.9)
  - Run test on UNFIXED code
  - **EXPECTED OUTCOME**: Test FAILS (this is correct - it proves the bug exists)
  - Document counterexamples found to understand root cause
  - Mark task complete when test is written, run, and failure is documented
  - _Requirements: 1.10, 1.11_

- [x] 13. Write preservation property tests for module25
  - **Property 2: Preservation** - module25 Valid Option Chain Processing
  - **IMPORTANT**: Follow observation-first methodology
  - Observe behavior on UNFIXED code for non-buggy inputs:
    - Complete option chains with 10+ valid IV points
    - High liquidity options (SPY, AAPL) with full data
  - Write property-based tests capturing observed behavior patterns from Preservation Requirements:
    - For complete option chains, volatility smile analysis should remain unchanged
    - Skew analysis and trading recommendations should be accurate
  - Property-based testing generates many test cases for stronger guarantees
  - Run tests on UNFIXED code
  - **EXPECTED OUTCOME**: Tests PASS (this confirms baseline behavior to preserve)
  - Mark task complete when tests are written, run, and passing on unfixed code
  - _Requirements: 3.7, 3.8_

### Conditional Implementation Phase

- [x] 14. Fix module25 data point validation (ONLY if investigation shows bug exists)
  - **NOTE**: Skip this task if task 11 investigation shows bug does not exist
  - Add data point count check in `analyze_smile()` after extracting IV data
  - Check: `total_valid_points = len(call_ivs) + len(put_ivs)`
  - If `total_valid_points < 3`: return `_create_insufficient_data_result()`
  - Implement new method `_create_insufficient_data_result()` to return proper insufficient data result
  - Add protection in `_calculate_smile()` and related methods
  - _Bug_Condition: isBugCondition_Module25(input) where valid_iv_points < 3_
  - _Expected_Behavior: Return insufficient data result with clear message when data points < 3_
  - _Preservation: Complete option chain (10+ points) processing must remain unchanged_
  - _Requirements: 1.10, 1.11, 2.8, 2.9_

- [~] 15. Verify bug condition exploration test now passes for module25 (ONLY if fix was implemented)
  - **Property 1: Expected Behavior** - module25 Correctly Handles Insufficient Data
  - **IMPORTANT**: Re-run the SAME test from task 12 - do NOT write a new test
  - The test from task 12 encodes the expected behavior
  - When this test passes, it confirms the expected behavior is satisfied
  - Run bug condition exploration test from step 12
  - **EXPECTED OUTCOME**: Test PASSES (confirms bug is fixed)
  - _Requirements: 2.8, 2.9_

- [~] 16. Verify preservation tests still pass for module25
  - **Property 2: Preservation** - module25 Valid Option Chain Processing Unchanged
  - **IMPORTANT**: Re-run the SAME tests from task 13 - do NOT write new tests
  - Run preservation property tests from step 13
  - **EXPECTED OUTCOME**: Tests PASS (confirms no regressions)
  - Confirm all tests still pass after fix (no regressions)
  - _Requirements: 3.7, 3.8_

---

## Bug 5: module27 IV diff 計算缺 None 保護

### Exploration Phase

- [x] 17. Write bug condition exploration test for module27 IV None handling
  - **Property 1: Bug Condition** - module27 IV None Causes TypeError
  - **CRITICAL**: This test MUST FAIL on unfixed code - failure confirms the bug exists
  - **DO NOT attempt to fix the test or the code when it fails**
  - **NOTE**: This test encodes the expected behavior - it will validate the fix when it passes after implementation
  - **GOAL**: Surface counterexamples that demonstrate the bug exists
  - **Scoped PBT Approach**: Scope the property to concrete failing cases: expiration data with IV=None
  - Test implementation details from Bug Condition in design:
    - Case 1: One expiration with IV=None, another with valid IV → should handle gracefully but currently may produce misleading results (None converted to 0)
    - Case 2: Both expirations with IV=None → should detect missing data
  - The test assertions should match the Expected Behavior Properties from design (requirements 2.10, 2.11)
  - Run test on UNFIXED code
  - **EXPECTED OUTCOME**: Test FAILS (this is correct - it proves the bug exists)
  - Document counterexamples found to understand root cause
  - Mark task complete when test is written, run, and failure is documented
  - _Requirements: 1.12, 1.13_

- [x] 18. Write preservation property tests for module27 (BEFORE implementing fix)
  - **Property 2: Preservation** - module27 Valid IV Data Processing
  - **IMPORTANT**: Follow observation-first methodology
  - Observe behavior on UNFIXED code for non-buggy inputs:
    - All expirations with complete IV data
    - Long Call strategy expiration selection with valid Greeks
  - Write property-based tests capturing observed behavior patterns from Preservation Requirements:
    - For complete IV data, multi-expiration comparison should remain unchanged
    - Best expiration selection and scoring should be accurate
  - Property-based testing generates many test cases for stronger guarantees
  - Run tests on UNFIXED code
  - **EXPECTED OUTCOME**: Tests PASS (this confirms baseline behavior to preserve)
  - Mark task complete when tests are written, run, and passing on unfixed code
  - _Requirements: 3.9, 3.10_

### Implementation Phase

- [x] 19. Fix module27 IV None protection

  - [x] 19.1 Implement the fix in module27_multi_expiry_comparison.py
    - Modify `_analyze_single_expiration()` line 175: change `iv = option_data.get('impliedVolatility', 0)` to `iv = option_data.get('impliedVolatility', None)`
    - Add None check: `if iv is None or iv == 0:` log warning and handle appropriately
    - Add IV standardization for valid values: `if iv < 1: iv = iv * 100`
    - Modify `_calculate_expiry_score()` to accept `iv: Optional[float]` and handle None case
    - Add None check in scoring logic: `if iv is not None:` before IV-based score adjustments
    - Add data quality warning in result: `'iv_available': iv is not None`
    - Modify `_find_best_expiration()` to count and report missing IV data
    - _Bug_Condition: isBugCondition_Module27(input) where EXISTS expiration with impliedVolatility IS None_
    - _Expected_Behavior: Handle None IV gracefully, skip IV-based scoring, add data quality warning_
    - _Preservation: Complete IV data processing must remain unchanged_
    - _Requirements: 1.12, 1.13, 2.10, 2.11_

  - [x] 19.2 Verify bug condition exploration test now passes
    - **Property 1: Expected Behavior** - module27 Correctly Handles None IV
    - **IMPORTANT**: Re-run the SAME test from task 17 - do NOT write a new test
    - The test from task 17 encodes the expected behavior
    - When this test passes, it confirms the expected behavior is satisfied
    - Run bug condition exploration test from step 17
    - **EXPECTED OUTCOME**: Test PASSES (confirms bug is fixed)
    - _Requirements: 2.10, 2.11_

  - [x] 19.3 Verify preservation tests still pass
    - **Property 2: Preservation** - module27 Valid IV Data Processing Unchanged
    - **IMPORTANT**: Re-run the SAME tests from task 18 - do NOT write new tests
    - Run preservation property tests from step 18
    - **EXPECTED OUTCOME**: Tests PASS (confirms no regressions)
    - Confirm all tests still pass after fix (no regressions)
    - _Requirements: 3.9, 3.10_

---

## Final Checkpoint

- [x] 20. Checkpoint - Ensure all tests pass
  - Run complete test suite for all modified modules
  - Verify all bug condition tests pass (bugs are fixed)
  - Verify all preservation tests pass (no regressions)
  - Review test coverage for edge cases
  - Ask user if any questions arise or if additional testing is needed
