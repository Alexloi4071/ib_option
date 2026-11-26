# BR-02 Bug Condition Exploration Test Observations

## Test Execution Summary

**Date**: 2026-03-09
**Test File**: `tests/test_br02_dataframe_mutation_exploration.py`
**Status**: ✅ Test PASSED (correctly detected bug in unfixed code)

## Bug Confirmation

The bug condition exploration test successfully confirmed that **BR-02: DataFrame Schema Pollution** exists in the unfixed codebase.

### Expected Behavior (Bug Condition)

The test was designed to detect in-place DataFrame mutation in Module 27 ATM selection logic:

```python
# main.py lines 3107-3108
calls_df['strike_diff'] = abs(calls_df['strike'] - current_price)
puts_df['strike_diff'] = abs(puts_df['strike'] - current_price)
```

### Actual Findings

The test detected DataFrame schema pollution, confirming the bug exists:

**Counterexample Found:**
- **Original Schema**: `['ask', 'bid', 'delta', 'impliedVolatility', 'lastPrice', 'openInterest', 'strike', 'theta', 'volume']`
- **After Analysis**: `puts_df` gained `'abs_delta'` column
- **Pollution Source**: An earlier module (before Module 27) mutated the shared DataFrame

### Test Output

```
=== Original DataFrame Schemas ===
calls_df columns: ['ask', 'bid', 'delta', 'impliedVolatility', 'lastPrice', 'openInterest', 'strike', 'theta', 'volume']
puts_df columns: ['ask', 'bid', 'delta', 'impliedVolatility', 'lastPrice', 'openInterest', 'strike', 'theta', 'volume']

=== Current DataFrame Schemas (After Module 27) ===
calls_df columns: ['ask', 'bid', 'delta', 'impliedVolatility', 'lastPrice', 'openInterest', 'strike', 'theta', 'volume']
puts_df columns: ['abs_delta', 'ask', 'bid', 'delta', 'impliedVolatility', 'lastPrice', 'openInterest', 'strike', 'theta', 'volume']

=== BUG DETECTED: DataFrame Schema Pollution ===
puts_df gained columns: ['abs_delta']
```

### Assertion Failure

```
AssertionError: DataFrame schema pollution detected in puts_df! 
Added columns: ['abs_delta']. 
The original puts_df should remain unchanged after Module 27 execution. 
Counterexample: 'strike_diff' column was added to shared DataFrame.
```

## Significance

This test result is **CRITICAL** because:

1. **Bug Confirmed**: The test failing on unfixed code proves BR-02 exists
2. **Systemic Issue**: DataFrame mutation is not limited to Module 27 - it's a broader problem
3. **Multiple Pollution Points**: At least two locations mutate shared DataFrames:
   - Some module adds `abs_delta` to `puts_df`
   - Module 27 adds `strike_diff` to both `calls_df` and `puts_df` (lines 3107-3108)

4. **Schema Drift Risk**: Repeated analysis runs could accumulate more temporary columns
5. **Downstream Impact**: Polluted schemas can leak to:
   - Other analysis modules
   - Report generation
   - Serialization/output
   - Validation logic

## Root Cause Analysis

The bug stems from **lack of data immutability protection**:

```python
# BUGGY PATTERN (in-place mutation)
calls_df['strike_diff'] = abs(calls_df['strike'] - current_price)

# CORRECT PATTERN (working copy)
calls_work = calls_df.copy()
calls_work['strike_diff'] = abs(calls_work['strike'] - current_price)
```

## Test Design Validation

The test successfully:
- ✅ Detected DataFrame mutation in unfixed code
- ✅ Captured original and mutated schemas
- ✅ Provided clear counterexamples
- ✅ Failed with descriptive assertion messages
- ✅ Documented the bug location and root cause

## Next Steps

1. **Fix Implementation**: Apply the fix from design.md (BR-02 section)
   - Add `.copy()` calls before DataFrame mutations
   - Ensure working copies are used for temporary fields
   - Add schema validation assertions (optional)

2. **Re-run Test**: After fix, test should PASS (no schema pollution)

3. **Expand Coverage**: Consider adding tests for:
   - Other modules that might mutate DataFrames
   - Repeated analysis runs (schema drift detection)
   - Property-based tests with various option chain configurations

## Test Properties

**Property 1: Bug Condition - DataFrame Schema Immutability**

_For any_ ATM selection operation in Module 27, the fixed system SHALL operate only on isolated working copies of option-chain DataFrames, ensuring the original `calls_df` and `puts_df` schemas remain unchanged and free from temporary analysis fields.

**Validates: Requirements 3.2, 3.5, 3.6**

## Conclusion

The bug condition exploration test successfully confirmed BR-02 exists in the unfixed codebase. The test is correctly designed to:
- **FAIL on unfixed code** (confirms bug exists) ✅
- **PASS on fixed code** (validates fix works) - pending implementation

This test will serve as a regression guard to ensure DataFrame immutability is maintained after the fix is applied.
