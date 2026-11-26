# Option Data Schema Fixes - Bugfix Design

## Overview

This bugfix addresses three schema inconsistencies in the option data layer that prevent full compliance with the unified `OptionSnapshotSchema` defined in `data_policy.py`. The issues stem from incomplete migration during the Stage 1-3 refactoring:

1. `get_option_quote()` returns `impliedVol` instead of `impliedVolatility` and includes unhashable `iv_metadata` dict
2. `_get_option_data()` returns `open_interest`/`implied_volatility` instead of `openInterest`/`impliedVolatility` and includes unhashable `iv_metadata` dict
3. `get_option_chain()` references undefined `ibkr_available` variable in yfinance fallback path

The fix ensures all option data functions return consistent field names matching `OptionSnapshotSchema`, removes unhashable dict columns, and defines all required variables. The approach is minimal and surgical: rename fields, remove metadata columns, and define the missing variable at function start.

## Glossary

- **Bug_Condition (C)**: The condition that triggers schema inconsistencies - when option data functions return data with non-standard field names or unhashable columns
- **Property (P)**: The desired behavior - all option data functions return `OptionSnapshotSchema`-compliant data with consistent field naming
- **Preservation**: Existing functionality that must remain unchanged - IV normalization, data quality assessment, all existing tests
- **OptionSnapshotSchema**: The unified schema defined in `data_policy.py` that specifies standard field names (`impliedVolatility`, `openInterest`, etc.)
- **iv_metadata**: An unhashable dict column that causes errors when DataFrames are used in operations requiring hashable types
- **_convert_ticker_to_option_snapshot()**: The unified helper function in `ibkr_client.py` that correctly converts IBKR ticker data to `OptionSnapshotSchema` format
- **IVNormalizer**: The utility class that normalizes implied volatility values to percentage format (0-100)

## Bug Details

### Bug Condition

The bug manifests when option data functions return data that does not conform to the unified `OptionSnapshotSchema`. Specifically:

1. `get_option_quote()` uses field name `impliedVol` instead of `impliedVolatility`
2. `get_option_quote()` includes `iv_metadata` dict column
3. `_get_option_data()` uses field names `open_interest` and `implied_volatility` instead of `openInterest` and `impliedVolatility`
4. `_get_option_data()` includes `iv_metadata` dict column
5. `get_option_chain()` references undefined variable `ibkr_available` in the yfinance fallback merge logic

**Formal Specification:**
```
FUNCTION isBugCondition(function_output)
  INPUT: function_output of type Dict or DataFrame
  OUTPUT: boolean
  
  RETURN (function_output.source == 'get_option_quote' 
          AND ('impliedVol' IN function_output.keys() 
               OR 'iv_metadata' IN function_output.keys()))
         OR (function_output.source == '_get_option_data'
             AND ('open_interest' IN function_output.keys()
                  OR 'implied_volatility' IN function_output.keys()
                  OR 'iv_metadata' IN function_output.keys()))
         OR (function_output.source == 'get_option_chain'
             AND execution_path == 'yfinance_fallback'
             AND 'ibkr_available' NOT IN local_variables)
END FUNCTION
```

### Examples

1. **get_option_quote() field naming issue**:
   - Input: `get_option_quote('AAPL', 150.0, '2024-03-15', 'C')`
   - Current output: `{'impliedVol': 25.5, 'iv_metadata': {...}, ...}`
   - Expected output: `{'impliedVolatility': 25.5, ...}` (no iv_metadata)

2. **_get_option_data() field naming issue**:
   - Input: `_get_option_data(option_contract)`
   - Current output: `{'open_interest': 1000, 'implied_volatility': 30.2, 'iv_metadata': {...}, ...}`
   - Expected output: `{'openInterest': 1000, 'impliedVolatility': 30.2, ...}` (no iv_metadata)

3. **get_option_chain() undefined variable**:
   - Input: `get_option_chain('AAPL', '2024-03-15')` when IBKR fails and yfinance fallback is used
   - Current behavior: NameError when trying to merge IBKR OPRA data: `NameError: name 'ibkr_available' is not defined`
   - Expected behavior: Variable is defined at function start, merge logic executes without error

4. **DataFrame unhashable error**:
   - Input: DataFrame with `iv_metadata` column used in groupby or merge operation
   - Current behavior: `TypeError: unhashable type: 'dict'`
   - Expected behavior: No error because `iv_metadata` column is not present

## Expected Behavior

### Preservation Requirements

**Unchanged Behaviors:**
- IV normalization using `IVNormalizer.normalize()` must continue to work exactly as before
- All existing tests in `test_stage123_fixes.py` must continue to pass without modification
- Data quality assessment logic must remain unchanged
- Greeks calculation and retrieval must remain unchanged
- IBKR connection and market data request logic must remain unchanged
- The `_convert_ticker_to_option_snapshot()` helper function behavior must remain unchanged
- All other option data functions not mentioned in the bug condition must remain unchanged

**Scope:**
All inputs and code paths that do NOT involve the three specific functions (`get_option_quote`, `_get_option_data`, `get_option_chain`) should be completely unaffected by this fix. This includes:
- `get_option_chain_snapshot()` which already uses the correct schema
- All stock data functions
- All other IBKR client methods
- Data fetcher methods not related to option chains

## Hypothesized Root Cause

Based on the bug description and code analysis, the root causes are:

1. **Incomplete Migration from Stage 1-3**: The `get_option_quote()` and `_get_option_data()` functions were not fully updated to use the unified `OptionSnapshotSchema` field naming convention when the schema was standardized in `data_policy.py`

2. **Metadata Column Not Removed**: During Stage 1-3 refactoring, `iv_metadata` dict columns were added for debugging/transparency but were not removed before finalizing the schema, causing unhashable type errors in DataFrame operations

3. **Missing Variable Definition**: The `get_option_chain()` function was refactored to use a yfinance fallback path, but the `ibkr_available` variable check was added in the merge logic without defining the variable at the function start

4. **Inconsistent Helper Function Usage**: `get_option_chain_snapshot()` correctly uses `_convert_ticker_to_option_snapshot()` which returns proper schema, but `get_option_quote()` and `_get_option_data()` manually construct their return dicts without using this helper

## Correctness Properties

Property 1: Bug Condition - Schema Compliance

_For any_ call to `get_option_quote()`, `_get_option_data()`, or `get_option_chain()` that returns option data, the fixed functions SHALL return data with field names matching `OptionSnapshotSchema` (`impliedVolatility`, `openInterest`) and SHALL NOT include `iv_metadata` dict columns, and SHALL define all required variables before use.

**Validates: Requirements 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7**

Property 2: Preservation - Existing Functionality

_For any_ input to the three affected functions, the fixed code SHALL produce the same functional behavior as the original code (same IV normalization, same data quality, same Greeks), preserving all existing functionality except for the field naming and metadata column changes.

**Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.5, 3.6**

## Fix Implementation

### Changes Required

Assuming our root cause analysis is correct:

**File**: `data_layer/ibkr_client.py`

**Function 1**: `get_option_quote()` (Line 1400)

**Specific Changes**:
1. **Rename field**: Change `result['impliedVol']` to `result['impliedVolatility']` (Line ~1490)
2. **Remove metadata**: Delete the entire `result['iv_metadata'] = {...}` block (Lines ~1491-1497)
3. **Preserve normalization**: Keep the `IVNormalizer.normalize()` call and assignment to the renamed field

**Function 2**: `_get_option_data()` (Line 1614)

**Specific Changes**:
1. **Rename field**: Change `'open_interest'` to `'openInterest'` in return dict (Line ~1650)
2. **Rename field**: Change `'implied_volatility'` to `'impliedVolatility'` in return dict (Line ~1651)
3. **Remove metadata**: Delete `'iv_metadata': iv_metadata,` from return dict (Line ~1652)
4. **Remove metadata variable**: Delete the `iv_metadata` variable creation block (Lines ~1630-1638)
5. **Preserve normalization**: Keep the `IVNormalizer.normalize()` call and assignment to the renamed field

**File**: `data_layer/data_fetcher.py`

**Function 3**: `get_option_chain()` (Line 3635)

**Specific Changes**:
1. **Define variable**: Add `ibkr_available = False` at the start of the function (after the logger.info line, around Line 3655)
2. **Update variable**: Set `ibkr_available = True` inside the IBKR success block (after successful IBKR data retrieval, around Line 3700)
3. **Preserve logic**: Keep all existing merge logic that uses `ibkr_available` unchanged

### Implementation Notes

- The fix is minimal and surgical - only field names, metadata removal, and variable definition
- No changes to IV normalization logic or data quality assessment
- No changes to existing tests required
- The `_convert_ticker_to_option_snapshot()` helper already implements the correct schema, but we won't refactor `get_option_quote()` to use it (out of scope for this bugfix)

## Testing Strategy

### Validation Approach

The testing strategy follows a two-phase approach: first, surface counterexamples that demonstrate the schema inconsistencies on unfixed code, then verify the fix produces correct field names and no unhashable columns while preserving all existing functionality.

### Exploratory Bug Condition Checking

**Goal**: Surface counterexamples that demonstrate the schema bugs BEFORE implementing the fix. Confirm or refute the root cause analysis. If we refute, we will need to re-hypothesize.

**Test Plan**: Write tests that call the three affected functions and assert the returned data structure matches `OptionSnapshotSchema`. Run these tests on the UNFIXED code to observe failures and confirm the field naming issues and undefined variable error.

**Test Cases**:
1. **get_option_quote() schema test**: Call function and check for `impliedVolatility` field (will fail - finds `impliedVol` instead)
2. **get_option_quote() metadata test**: Call function and check for absence of `iv_metadata` (will fail - field exists)
3. **_get_option_data() schema test**: Call function and check for `openInterest` and `impliedVolatility` fields (will fail - finds `open_interest` and `implied_volatility`)
4. **_get_option_data() metadata test**: Call function and check for absence of `iv_metadata` (will fail - field exists)
5. **get_option_chain() undefined variable test**: Mock IBKR failure and yfinance success, trigger merge logic (will fail with NameError)

**Expected Counterexamples**:
- `get_option_quote()` returns dict with key `'impliedVol'` instead of `'impliedVolatility'`
- `get_option_quote()` returns dict with key `'iv_metadata'` containing unhashable dict
- `_get_option_data()` returns dict with keys `'open_interest'` and `'implied_volatility'` instead of camelCase
- `_get_option_data()` returns dict with key `'iv_metadata'` containing unhashable dict
- `get_option_chain()` raises `NameError: name 'ibkr_available' is not defined` in yfinance fallback path

### Fix Checking

**Goal**: Verify that for all inputs where the bug condition holds, the fixed functions produce the expected schema-compliant behavior.

**Pseudocode:**
```
FOR ALL function_call IN [get_option_quote, _get_option_data, get_option_chain] DO
  result := function_call_fixed(valid_inputs)
  
  IF function_call == get_option_quote THEN
    ASSERT 'impliedVolatility' IN result.keys()
    ASSERT 'impliedVol' NOT IN result.keys()
    ASSERT 'iv_metadata' NOT IN result.keys()
  END IF
  
  IF function_call == _get_option_data THEN
    ASSERT 'openInterest' IN result.keys()
    ASSERT 'impliedVolatility' IN result.keys()
    ASSERT 'open_interest' NOT IN result.keys()
    ASSERT 'implied_volatility' NOT IN result.keys()
    ASSERT 'iv_metadata' NOT IN result.keys()
  END IF
  
  IF function_call == get_option_chain AND path == yfinance_fallback THEN
    ASSERT no NameError raised
    ASSERT result is valid DataFrame
  END IF
END FOR
```

### Preservation Checking

**Goal**: Verify that for all inputs, the fixed functions produce the same functional results as the original functions (same IV values, same Greeks, same data quality) except for the field naming and metadata changes.

**Pseudocode:**
```
FOR ALL valid_input DO
  result_original := function_original(valid_input)
  result_fixed := function_fixed(valid_input)
  
  // Check IV normalization preserved
  IF 'impliedVol' IN result_original THEN
    ASSERT result_original['impliedVol'] == result_fixed['impliedVolatility']
  END IF
  
  IF 'implied_volatility' IN result_original THEN
    ASSERT result_original['implied_volatility'] == result_fixed['impliedVolatility']
  END IF
  
  // Check open interest preserved
  IF 'open_interest' IN result_original THEN
    ASSERT result_original['open_interest'] == result_fixed['openInterest']
  END IF
  
  // Check all other fields unchanged
  FOR ALL field IN [bid, ask, strike, expiration, delta, gamma, theta, vega] DO
    ASSERT result_original[field] == result_fixed[field]
  END FOR
  
  // Check data quality preserved
  ASSERT result_original['data_quality'] == result_fixed['data_quality']
END FOR
```

**Testing Approach**: Property-based testing is recommended for preservation checking because:
- It generates many test cases automatically across the input domain
- It catches edge cases that manual unit tests might miss
- It provides strong guarantees that behavior is unchanged for all inputs except field naming

**Test Plan**: Observe behavior on UNFIXED code first for various option contracts, then write property-based tests capturing that the same IV values, Greeks, and data quality are returned (just with different field names).

**Test Cases**:
1. **IV Normalization Preservation**: Verify that `result_fixed['impliedVolatility']` equals `result_original['impliedVol']` or `result_original['implied_volatility']`
2. **Open Interest Preservation**: Verify that `result_fixed['openInterest']` equals `result_original['open_interest']`
3. **Greeks Preservation**: Verify all Greeks (delta, gamma, theta, vega) have identical values
4. **Data Quality Preservation**: Verify data quality assessment produces same results
5. **Existing Tests Preservation**: Run all tests in `test_stage123_fixes.py` and verify they pass without modification

### Unit Tests

- Test `get_option_quote()` returns `impliedVolatility` field (not `impliedVol`)
- Test `get_option_quote()` does not return `iv_metadata` field
- Test `_get_option_data()` returns `openInterest` and `impliedVolatility` fields (not snake_case)
- Test `_get_option_data()` does not return `iv_metadata` field
- Test `get_option_chain()` defines `ibkr_available` variable before use
- Test DataFrame operations with fixed data do not raise unhashable type errors

### Property-Based Tests

- Generate random option contracts and verify `get_option_quote()` always returns schema-compliant data
- Generate random option contracts and verify `_get_option_data()` always returns schema-compliant data
- Generate random ticker/expiration combinations and verify `get_option_chain()` never raises NameError
- Verify IV normalization produces identical results before and after fix (just different field names)
- Verify all existing tests continue to pass

### Integration Tests

- Test full option chain retrieval flow with IBKR and yfinance fallback
- Test option quote retrieval with various market conditions (RTH, outside RTH, different data quality)
- Test DataFrame operations (groupby, merge, pivot) with fixed option data
- Test that all downstream consumers of option data work correctly with new field names
