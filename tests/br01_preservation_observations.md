# BR-01 Preservation Observations

## Purpose
This document records the observed behavior on UNFIXED code for BR-01 (Progress Total Inconsistency).
These observations form the baseline that must be preserved after implementing the fix.

## Test Execution Date
2024-03-08

## Observed Behavior on Unfixed Code

### 1. Progress Descriptions
All expected module descriptions are present and correctly reported:

1. Module 1: 支持/阻力位
2. Module 4: PE估值
3. Module 11: 合成正股
4. Module 14: 監察崗位
5. Module 15-19: 期權定價
6. Module 20: 基本面健康
7. Module 21: 動量過濾器
8. Module 22: 最佳行使價
9. Module 23: 動態IV閾值
10. Module 24: 技術方向
11. Module 25: 波動率微笑
12. Module 26: Long期權分析
13. Module 27: 多到期日比較
14. Module 28: 資金倉位
15. Module 32: 組合策略

**Total: 15 distinct modules**

### 2. Step Ordering
Observed step sequence: `[1, 2, 3, 4, 11, 14, 15, 20, 21, 23, 22, 30, 24, 25, 26, 27, 28]`

Key observations:
- Steps 1-3: Initialization and data fetching
- Module 23 runs BEFORE Module 22 (intentional dependency)
- Module 32 runs at step 30 (in the middle of the workflow)
- Steps are not strictly sequential (some numbers skipped)

### 3. Module Execution Sequence
Observed execution order:

1. Module 1: 支持/阻力位
2. Module 4: PE估值
3. Module 11: 合成正股
4. Module 14: 監察崗位
5. Module 15-19: 期權定價
6. Module 20: 基本面健康
7. Module 21: 動量過濾器
8. Module 23: 動態IV閾值 ← Runs BEFORE Module 22
9. Module 22: 最佳行使價
10. Module 32: 組合策略 ← Runs in the MIDDLE
11. Module 24: 技術方向
12. Module 25: 波動率微笑
13. Module 26: Long期權分析
14. Module 27: 多到期日比較
15. Module 28: 資金倉位

**Total: 17 progress calls (including initialization and data steps)**

### 4. Critical Modules
The following modules are considered critical and must always be executed:
- Module 1: 支持/阻力位 (foundation)
- Module 15-19: 期權定價 (core pricing)
- Module 27: 多到期日比較 (multi-expiry analysis)
- Module 28: 資金倉位 (position sizing)
- Module 32: 組合策略 (complex strategies)

### 5. Bug Condition Confirmed
**Inconsistent Progress Totals Detected:**
- Most modules use `total=28`
- Module 32 uses `total=40`

This confirms the bug exists and needs to be fixed.

## Preservation Requirements

After fixing BR-01 (unifying progress totals), the following MUST remain unchanged:

✅ **Progress Descriptions**: All 15 module descriptions must remain identical
✅ **Step Ordering**: Steps must be reported in the same sequence
✅ **Module Execution Sequence**: Modules must execute in the same order
✅ **Module Coverage**: All 15 modules must be executed (no skipping)
✅ **Critical Modules**: All 5 critical modules must be present

## What WILL Change (Expected)

❌ **Progress Totals**: Will be unified to a single consistent value
❌ **Progress Percentages**: Will be calculated consistently across all modules

## Test Results

All preservation tests PASSED on unfixed code:
- ✅ test_progress_descriptions_preserved
- ✅ test_progress_step_ordering_preserved
- ✅ test_module_execution_sequence_preserved
- ✅ test_all_modules_executed
- ✅ test_preservation_property_across_inputs (3 examples)

## Next Steps

1. Implement BR-01 fix (unify progress totals)
2. Re-run preservation tests to confirm no regressions
3. Re-run bug condition test to confirm fix works
4. Verify progress output is monotonic

## Notes

- The test suite uses mocked data to isolate progress reporting behavior
- Some modules may report errors due to mocking, but progress calls are still captured
- The preservation tests are designed to be resilient to minor variations in execution
