# IBKR Unhashable Dict Fix Design

## Overview

This design addresses the "unhashable type: 'dict'" error that occurs when `_optimize_dataframe_memory` attempts to optimize DataFrame columns containing dictionary objects. The bug manifests specifically when processing IBKR option chain data with the `iv_metadata` column, which contains dict objects with IV normalization metadata. The fix will add type checking to skip optimization for columns containing unhashable types (dicts, lists, sets) while preserving all existing optimization behavior for string and numeric columns.

## Glossary

- **Bug_Condition (C)**: The condition that triggers the bug - when `_optimize_dataframe_memory` processes object columns containing unhashable types (dict, list, set)
- **Property (P)**: The desired behavior - the method should skip optimization for unhashable columns and continue processing without errors
- **Preservation**: Existing optimization behavior for string and numeric columns must remain unchanged
- **_optimize_dataframe_memory**: The method in `data_layer/data_fetcher.py` (line 1543) that optimizes DataFrame memory usage by converting float64 to float32 and strings to categorical types
- **iv_metadata**: A dict column added to option chain DataFrames containing `{'original_value': float, 'normalized_value': float, 'source': str, 'ticker': str}` for IV normalization tracking
- **nunique()**: Pandas method that counts unique values in a column, which fails on unhashable types because it attempts to create a set internally

## Bug Details

### Bug Condition

The bug manifests when `_optimize_dataframe_memory` processes a DataFrame containing object columns with unhashable types (dict, list, set). The method calls `df[col].nunique()` on all object columns to determine if they should be converted to categorical type, but `nunique()` internally attempts to hash values, causing a TypeError for unhashable types.

**Formal Specification:**
```
FUNCTION isBugCondition(input)
  INPUT: input of type (DataFrame, column_name)
  OUTPUT: boolean
  
  RETURN input.df[input.column_name].dtype == 'object'
         AND EXISTS value IN input.df[input.column_name] WHERE type(value) IN [dict, list, set]
         AND input.df[input.column_name].nunique() is called
END FUNCTION
```

### Examples

- **Example 1**: DataFrame with `iv_metadata` column containing `{'original_value': 0.25, 'normalized_value': 0.25, 'source': 'IBKR', 'ticker': 'AAPL'}` - calling `nunique()` raises TypeError
- **Example 2**: DataFrame with a column containing list values `[1, 2, 3]` - calling `nunique()` raises TypeError
- **Example 3**: DataFrame with a column containing set values `{1, 2, 3}` - calling `nunique()` raises TypeError
- **Edge Case**: DataFrame with mixed types in object column (some strings, some dicts) - calling `nunique()` raises TypeError on first dict encountered

## Expected Behavior

### Preservation Requirements

**Unchanged Behaviors:**
- String object columns with high cardinality (unique values >= 50% of rows) must continue to remain as object type
- String object columns with low cardinality (unique values < 50% of rows) must continue to be converted to categorical type
- Float64 columns must continue to be converted to float32 when safe
- Empty DataFrames must continue to be returned unchanged
- Columns that fail conversion (ValueError, OverflowError) must continue to be left unchanged

**Scope:**
All inputs that do NOT involve object columns with unhashable types should be completely unaffected by this fix. This includes:
- DataFrames with only numeric columns
- DataFrames with only string object columns
- DataFrames with no `iv_metadata` column
- Empty DataFrames

## Hypothesized Root Cause

Based on the bug description and code analysis, the root cause is:

1. **Missing Type Validation**: The method does not check if object column values are hashable before calling `nunique()`
   - Line 1565: `if df[col].nunique() < len(df) * 0.5:` directly calls `nunique()` without checking value types
   - The `iv_metadata` column contains dict objects: `{'original_value': float, 'normalized_value': float, 'source': str, 'ticker': str}`
   - Pandas `nunique()` internally uses set operations which require hashable types

2. **No Exception Handling for TypeError**: The try-except block only catches ValueError and TypeError during the `astype('category')` conversion, not during the `nunique()` call
   - The exception occurs before reaching the try-except block
   - The method crashes instead of gracefully skipping the problematic column

3. **Assumption of Hashable Object Types**: The method assumes all object columns contain hashable types (strings, None)
   - This assumption was valid before the introduction of `iv_metadata` dict column
   - The addition of dict columns broke this implicit assumption

## Correctness Properties

Property 1: Bug Condition - Skip Unhashable Columns

_For any_ DataFrame where an object column contains unhashable types (dict, list, set), the fixed `_optimize_dataframe_memory` method SHALL skip optimization for that column, log a debug message, and continue processing remaining columns without raising a TypeError.

**Validates: Requirements 2.1, 2.3**

Property 2: Preservation - Existing Optimization Behavior

_For any_ DataFrame where object columns contain only hashable types (strings, numbers, None) and numeric columns contain float64 values, the fixed method SHALL produce exactly the same optimization results as the original method, preserving categorical conversion for low-cardinality string columns and float32 conversion for numeric columns.

**Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.5**

## Fix Implementation

### Changes Required

Assuming our root cause analysis is correct:

**File**: `data_layer/data_fetcher.py`

**Function**: `_optimize_dataframe_memory` (line 1543)

**Specific Changes**:

1. **Add Hashability Check**: Before calling `nunique()`, check if the column contains hashable values
   - Sample the first non-null value to determine if the column contains unhashable types
   - Use `isinstance(value, (dict, list, set))` to detect unhashable types
   - Skip optimization if unhashable types are detected

2. **Wrap nunique() Call in Try-Except**: Add TypeError handling around the `nunique()` call
   - Catch TypeError that occurs when `nunique()` encounters unhashable types
   - Log a debug message indicating the column was skipped
   - Continue processing remaining columns

3. **Add Debug Logging**: Log when columns are skipped due to unhashable types
   - Use `self.logger.debug()` to log the column name and reason for skipping
   - Include the detected type in the log message for debugging

4. **Preserve Existing Exception Handling**: Keep the existing try-except block for `astype()` conversions
   - The existing ValueError and TypeError handling for conversion failures should remain unchanged
   - The new TypeError handling is specifically for the `nunique()` call

5. **Optimize Performance**: Only check hashability for object columns, not numeric columns
   - The hashability check should only apply to the object column optimization loop
   - Float column optimization should remain unchanged

### Pseudocode for Fix

```python
def _optimize_dataframe_memory(self, df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    
    # Float optimization (unchanged)
    float_cols = df.select_dtypes(include=['float64']).columns
    for col in float_cols:
        try:
            df[col] = df[col].astype('float32')
        except (ValueError, OverflowError):
            pass
    
    # Object column optimization (with hashability check)
    object_cols = df.select_dtypes(include=['object']).columns
    for col in object_cols:
        try:
            # Check if column contains unhashable types
            sample_value = df[col].dropna().iloc[0] if not df[col].dropna().empty else None
            if sample_value is not None and isinstance(sample_value, (dict, list, set)):
                self.logger.debug(f"Skipping optimization for column '{col}' containing unhashable type: {type(sample_value).__name__}")
                continue
            
            # Existing optimization logic
            if df[col].nunique() < len(df) * 0.5:
                try:
                    df[col] = df[col].astype('category')
                except (ValueError, TypeError):
                    pass
        except (TypeError, KeyError, IndexError):
            # Handle edge cases: empty column, nunique() failure, etc.
            self.logger.debug(f"Skipping optimization for column '{col}' due to error")
            continue
    
    return df
```

## Testing Strategy

### Validation Approach

The testing strategy follows a two-phase approach: first, surface counterexamples that demonstrate the bug on unfixed code, then verify the fix works correctly and preserves existing behavior.

### Exploratory Bug Condition Checking

**Goal**: Surface counterexamples that demonstrate the bug BEFORE implementing the fix. Confirm or refute the root cause analysis. If we refute, we will need to re-hypothesize.

**Test Plan**: Create DataFrames with dict columns and call `_optimize_dataframe_memory` on the UNFIXED code. Observe the TypeError and confirm it occurs at the `nunique()` call.

**Test Cases**:
1. **IV Metadata Dict Column**: Create DataFrame with `iv_metadata` column containing dict objects (will fail on unfixed code)
2. **List Column**: Create DataFrame with object column containing list values (will fail on unfixed code)
3. **Set Column**: Create DataFrame with object column containing set values (will fail on unfixed code)
4. **Mixed Type Column**: Create DataFrame with object column containing both strings and dicts (will fail on unfixed code)

**Expected Counterexamples**:
- TypeError: unhashable type: 'dict' raised when `nunique()` is called
- Possible causes: missing hashability check, no exception handling for `nunique()` call

### Fix Checking

**Goal**: Verify that for all inputs where the bug condition holds, the fixed function produces the expected behavior.

**Pseudocode:**
```
FOR ALL input WHERE isBugCondition(input) DO
  result := _optimize_dataframe_memory_fixed(input.df)
  ASSERT no_exception_raised()
  ASSERT result[input.column_name].dtype == 'object'  # Column unchanged
  ASSERT result[input.column_name].equals(input.df[input.column_name])  # Values unchanged
END FOR
```

### Preservation Checking

**Goal**: Verify that for all inputs where the bug condition does NOT hold, the fixed function produces the same result as the original function.

**Pseudocode:**
```
FOR ALL input WHERE NOT isBugCondition(input) DO
  ASSERT _optimize_dataframe_memory_original(input) = _optimize_dataframe_memory_fixed(input)
END FOR
```

**Testing Approach**: Property-based testing is recommended for preservation checking because:
- It generates many test cases automatically across the input domain
- It catches edge cases that manual unit tests might miss
- It provides strong guarantees that behavior is unchanged for all non-buggy inputs

**Test Plan**: Observe behavior on UNFIXED code first for string and numeric columns, then write property-based tests capturing that behavior.

**Test Cases**:
1. **String Categorical Conversion**: Observe that low-cardinality string columns are converted to categorical on unfixed code, verify this continues after fix
2. **Float32 Conversion**: Observe that float64 columns are converted to float32 on unfixed code, verify this continues after fix
3. **High Cardinality Strings**: Observe that high-cardinality string columns remain as object type on unfixed code, verify this continues after fix
4. **Empty DataFrame**: Observe that empty DataFrames are returned unchanged on unfixed code, verify this continues after fix

### Unit Tests

- Test DataFrame with `iv_metadata` dict column is processed without errors
- Test DataFrame with list column is processed without errors
- Test DataFrame with set column is processed without errors
- Test DataFrame with mixed hashable/unhashable types is processed without errors
- Test that unhashable columns remain as object type after optimization
- Test that string columns continue to be converted to categorical when appropriate
- Test that float64 columns continue to be converted to float32
- Test that empty DataFrames are returned unchanged
- Test that debug logging occurs when unhashable columns are skipped

### Property-Based Tests

- Generate random DataFrames with various column types and verify no exceptions are raised
- Generate random DataFrames with only hashable types and verify optimization results match original behavior
- Generate random DataFrames with mixed hashable/unhashable columns and verify hashable columns are still optimized
- Test across many DataFrame sizes and column configurations

### Integration Tests

- Test full IBKR option chain fetch flow with multiple expiries (the original bug scenario)
- Test that option chain data with `iv_metadata` is successfully processed without degrading to fallbacks
- Test that memory optimization still provides benefits for large DataFrames with string columns
- Test that the fix works correctly in the context of the full data fetching pipeline
