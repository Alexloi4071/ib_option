# System Freeze with High RAM Usage Bugfix Design

## Overview

The IBKR options analysis system experiences a system freeze with high RAM consumption when running analysis on stocks with large option chains (e.g., VZ with expiry 2026/06/18). The system hangs for approximately 15 minutes without progress updates, CPU usage remains low while RAM is maxed out, indicating a memory leak or inefficient data processing issue. The bug occurs during report generation after all calculation modules complete successfully, suggesting the issue is in the output layer's data aggregation or formatting logic.

## Glossary

- **Bug_Condition (C)**: The condition that triggers the bug - when analyzing stocks with large option chains (many strikes and/or many expiration dates) causing excessive memory accumulation
- **Property (P)**: The desired behavior - system SHALL complete analysis within reasonable time (<5 minutes) with RAM usage <80% and regular progress updates
- **Preservation**: Existing analysis functionality for stocks with small option chains must remain unchanged
- **Option Chain**: The complete set of available call and put options for a stock across all strikes and expirations
- **ATM (At-The-Money)**: Options with strike prices closest to the current stock price
- **Module 27**: Multi-expiry comparison module that analyzes multiple expiration dates
- **Module 22**: Optimal strike analysis module that processes all available strikes
- **Report Generator**: The component in `output_layer/report_generator.py` that formats and writes analysis results

## Bug Details

### Bug Condition

The bug manifests when analyzing stocks with large option chains containing many strikes and/or many expiration dates. The system successfully completes all 32 calculation modules but freezes during report generation, with RAM usage reaching maximum capacity while CPU remains low.

**Formal Specification:**
```
FUNCTION isBugCondition(input)
  INPUT: input of type AnalysisRequest
  OUTPUT: boolean
  
  option_chain = input.option_chain
  num_strikes = COUNT(UNIQUE(option_chain.calls.strike)) + COUNT(UNIQUE(option_chain.puts.strike))
  num_expirations = COUNT(UNIQUE(option_chain.calls.expiration)) + COUNT(UNIQUE(option_chain.puts.expiration))
  
  RETURN (num_strikes > 100 OR num_expirations > 20)
         AND system_freezes_during_report_generation
         AND RAM_usage >= 80%
         AND CPU_usage < 20%
         AND no_console_output_for > 15_minutes
END FUNCTION
```

### Examples

- **VZ with expiry 2026/06/18**: System freezes after Module 32 completes, last console output shows "我看卡在這大約15分鐘也沒更新", RAM maxed out, CPU low
- **Stocks with 200+ strikes**: System may accumulate DataFrames in memory without releasing them during Module 22 (optimal strike analysis)
- **Stocks with 30+ expirations**: Module 27 (multi-expiry comparison) may create large intermediate data structures that are not garbage collected
- **Edge case - Small option chains (< 50 strikes, < 10 expirations)**: System completes successfully within 2-3 minutes

## Expected Behavior

### Preservation Requirements

**Unchanged Behaviors:**
- Analysis on stocks with small option chains (< 50 strikes, < 10 expirations) must continue to complete successfully within 2-3 minutes
- All 32 calculation modules must continue to execute correctly and produce accurate results
- Report format and content must remain unchanged for all successfully completed analyses
- IBKR data fetching and processing must continue to work correctly

**Scope:**
All inputs that do NOT involve large option chains (< 100 strikes AND < 20 expirations) should be completely unaffected by this fix. This includes:
- Small-cap stocks with limited option activity
- Near-term expiration analysis (single expiration date)
- Stocks with narrow strike ranges

## Hypothesized Root Cause

Based on the bug description and code analysis, the most likely issues are:

1. **Memory Leak in Module 22 (Optimal Strike Analysis)**: The module processes all available strikes and may accumulate large DataFrames in memory without releasing them. The code iterates through all strikes to calculate liquidity scores, Greeks, and IV metrics, potentially creating copies of data that are not garbage collected.

2. **Memory Leak in Module 27 (Multi-Expiry Comparison)**: When analyzing multiple expiration dates, the module may accumulate option chain data for each expiration without releasing intermediate results. The `analyze_expirations` method processes each expiration sequentially and may hold references to all processed data.

3. **Report Generator Data Accumulation**: The `_write_text_report` method in `report_generator.py` may accumulate large strings or data structures when formatting results for stocks with extensive option chains. The method processes all modules sequentially and may not release memory between module formatting operations.

4. **DataFrame Memory Retention**: The `get_option_chain` method in `data_fetcher.py` returns full DataFrames for calls and puts. For stocks with large option chains, these DataFrames may consume significant memory and may not be properly released after processing, especially if multiple copies are created during analysis.

5. **Inefficient Data Filtering**: The system may fetch and process the entire option chain (all strikes, all expirations) even when only ATM options are needed for most calculations. This results in unnecessary memory consumption for data that is never used.

## Correctness Properties

Property 1: Bug Condition - Memory-Efficient Processing

_For any_ stock analysis where the option chain contains more than 100 strikes OR more than 20 expirations (isBugCondition returns true), the fixed system SHALL complete the analysis within 5 minutes with RAM usage remaining below 80% of available memory, providing console output updates at regular intervals (at least every 30 seconds).

**Validates: Requirements 2.1, 2.2, 2.3**

Property 2: Preservation - Small Option Chain Performance

_For any_ stock analysis where the option chain contains fewer than 100 strikes AND fewer than 20 expirations (isBugCondition returns false), the fixed system SHALL produce exactly the same results as the original system, completing analysis within the same time frame (2-3 minutes) and generating identical reports.

**Validates: Requirements 3.1, 3.2, 3.3, 3.4**

## Fix Implementation

### Changes Required

Assuming our root cause analysis is correct:

**File**: `calculation_layer/module22_optimal_strike.py`

**Function**: `analyze_strikes` and related methods

**Specific Changes**:
1. **Implement Strike Filtering**: Instead of processing all strikes, filter to only analyze strikes within a reasonable range (e.g., ATM ± 30% or ± 20 strikes, whichever is smaller)
   - Add parameter `max_strikes_to_analyze` with default value 40
   - Filter strikes before processing to reduce memory footprint

2. **Release DataFrame Memory**: Explicitly delete intermediate DataFrames after processing each strike
   - Use `del dataframe` and `gc.collect()` after processing large data structures
   - Avoid creating unnecessary copies of DataFrames

3. **Stream Processing**: Process strikes in batches rather than loading all at once
   - Implement batch processing with configurable batch size (default 20 strikes)
   - Release memory after each batch

**File**: `calculation_layer/module27_multi_expiry_comparison.py`

**Function**: `analyze_expirations`

**Specific Changes**:
1. **Limit Expiration Analysis**: Cap the number of expirations analyzed to a reasonable number (e.g., 10 nearest expirations)
   - Add parameter `max_expirations` with default value 10
   - Sort expirations by date and select only the nearest ones

2. **Release Intermediate Data**: Delete expiration data after processing each expiration
   - Clear `expiration_details` list after aggregating results
   - Use `gc.collect()` after processing each expiration

3. **Lazy Loading**: Only fetch option chain data for expirations that will be analyzed
   - Modify data fetcher to support fetching specific expirations only

**File**: `output_layer/report_generator.py`

**Function**: `_write_text_report` and `_format_module22_optimal_strike`

**Specific Changes**:
1. **Streaming Report Generation**: Write report sections to file incrementally instead of building entire report in memory
   - Open file in append mode
   - Write each module section immediately after formatting
   - Avoid accumulating large strings in memory

2. **Limit Module 22 Output**: Reduce the amount of data included in Module 22 report section
   - Only include top 10 recommended strikes instead of all analyzed strikes
   - Summarize remaining strikes with aggregate statistics

3. **Memory-Efficient String Formatting**: Use generators instead of list comprehensions for large data sets
   - Replace `[format(item) for item in large_list]` with generator expressions
   - Use `io.StringIO` for building large strings incrementally

**File**: `data_layer/data_fetcher.py`

**Function**: `get_option_chain` and `get_complete_analysis_data`

**Specific Changes**:
1. **Implement Smart Filtering**: Filter option chain data at fetch time to reduce memory footprint
   - Add parameter `strike_range_pct` to limit strikes fetched (default 30%)
   - Only fetch strikes within ATM ± strike_range_pct

2. **Optimize DataFrame Storage**: Use more memory-efficient data types for DataFrame columns
   - Convert float64 to float32 where precision allows
   - Use categorical data types for repeated string values

3. **Add Progress Logging**: Insert progress log statements during option chain processing
   - Log after every 50 strikes processed
   - Log memory usage periodically

4. **Explicit Memory Cleanup**: Add cleanup code after option chain processing
   - Delete temporary DataFrames
   - Call `gc.collect()` after major processing steps

5. **Implement Pagination**: For very large option chains, fetch data in pages
   - Fetch strikes in batches of 100
   - Process and release each batch before fetching next

## Testing Strategy

### Validation Approach

The testing strategy follows a two-phase approach: first, surface counterexamples that demonstrate the bug on unfixed code, then verify the fix works correctly and preserves existing behavior.

### Exploratory Bug Condition Checking

**Goal**: Surface counterexamples that demonstrate the bug BEFORE implementing the fix. Confirm or refute the root cause analysis. If we refute, we will need to re-hypothesize.

**Test Plan**: Write tests that simulate analysis of stocks with large option chains and monitor memory usage and execution time. Run these tests on the UNFIXED code to observe failures and understand the root cause.

**Test Cases**:
1. **VZ Large Option Chain Test**: Run analysis on VZ with expiry 2026/06/18 and monitor memory usage (will fail on unfixed code - should freeze or exceed memory limit)
2. **Synthetic Large Option Chain Test**: Create synthetic option chain data with 200 strikes and 30 expirations, run analysis (will fail on unfixed code - should consume excessive memory)
3. **Module 22 Memory Test**: Run Module 22 with 150 strikes and monitor memory growth (will fail on unfixed code - should show linear memory growth)
4. **Module 27 Memory Test**: Run Module 27 with 25 expirations and monitor memory usage (will fail on unfixed code - should accumulate data)

**Expected Counterexamples**:
- Memory usage grows linearly with number of strikes/expirations
- System freezes or becomes unresponsive after 10-15 minutes
- No progress output during report generation phase
- Possible causes: DataFrame accumulation, lack of garbage collection, inefficient string concatenation

### Fix Checking

**Goal**: Verify that for all inputs where the bug condition holds, the fixed function produces the expected behavior.

**Pseudocode:**
```
FOR ALL input WHERE isBugCondition(input) DO
  result := analyze_stock_fixed(input)
  ASSERT result.execution_time < 300 seconds
  ASSERT result.peak_memory_usage < 0.8 * available_memory
  ASSERT result.progress_updates_count >= result.execution_time / 30
  ASSERT result.status = "success"
END FOR
```

### Preservation Checking

**Goal**: Verify that for all inputs where the bug condition does NOT hold, the fixed function produces the same result as the original function.

**Pseudocode:**
```
FOR ALL input WHERE NOT isBugCondition(input) DO
  result_original := analyze_stock_original(input)
  result_fixed := analyze_stock_fixed(input)
  ASSERT result_original.calculation_results = result_fixed.calculation_results
  ASSERT result_original.report_content = result_fixed.report_content
  ASSERT ABS(result_original.execution_time - result_fixed.execution_time) < 10 seconds
END FOR
```

**Testing Approach**: Property-based testing is recommended for preservation checking because:
- It generates many test cases automatically across the input domain
- It catches edge cases that manual unit tests might miss
- It provides strong guarantees that behavior is unchanged for all non-buggy inputs

**Test Plan**: Observe behavior on UNFIXED code first for small option chains, then write property-based tests capturing that behavior.

**Test Cases**:
1. **Small Option Chain Preservation**: Run analysis on stocks with < 50 strikes and < 10 expirations, verify results match original
2. **Report Content Preservation**: Verify report format and content remain identical for small option chains
3. **Module Results Preservation**: Verify all 32 modules produce identical results for small option chains
4. **Performance Preservation**: Verify execution time remains similar (within 10%) for small option chains

### Unit Tests

- Test strike filtering logic with various strike ranges (50, 100, 200 strikes)
- Test expiration limiting logic with various expiration counts (5, 10, 20, 30 expirations)
- Test memory cleanup functions (verify DataFrames are deleted and memory is released)
- Test streaming report generation (verify file is written incrementally)
- Test progress logging (verify log statements are emitted at correct intervals)

### Property-Based Tests

- Generate random option chains with varying sizes (10-300 strikes, 1-50 expirations) and verify memory usage stays within bounds
- Generate random stock prices and verify strike filtering produces correct ATM-centered ranges
- Test that all valid option chain configurations complete within time limit
- Test that memory usage is proportional to filtered data size, not original data size

### Integration Tests

- Test full analysis flow with VZ (large option chain) and verify completion within 5 minutes
- Test full analysis flow with small-cap stock (small option chain) and verify results unchanged
- Test memory usage across multiple sequential analyses (verify no memory leak between runs)
- Test progress updates are emitted regularly during long-running analyses
