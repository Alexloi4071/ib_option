# Bugfix Requirements Document

## Introduction

This document specifies the requirements for fixing the "unhashable type: 'dict'" error that occurs when fetching IBKR option chain data for multiple expiries. The bug prevents the system from successfully retrieving option data from IBKR after the first expiry, causing unnecessary degradation to yfinance and RapidAPI fallbacks.

The root cause is that the `_optimize_dataframe_memory` method attempts to optimize DataFrame columns containing dictionary objects (specifically the `iv_metadata` column), which fails when pandas calls `nunique()` on unhashable dict values.

## Bug Analysis

### Current Behavior (Defect)

1.1 WHEN `_optimize_dataframe_memory` processes a DataFrame containing the `iv_metadata` column with dict objects THEN the system crashes with "unhashable type: 'dict'" error

1.2 WHEN IBKR successfully returns option chain data for subsequent expiries THEN the system fails to process the data and incorrectly degrades to yfinance/RapidAPI fallbacks

1.3 WHEN the `nunique()` method is called on object columns containing dictionaries THEN pandas raises a TypeError because dicts cannot be hashed

### Expected Behavior (Correct)

2.1 WHEN `_optimize_dataframe_memory` processes a DataFrame containing the `iv_metadata` column with dict objects THEN the system SHALL skip optimization for that column and continue processing without errors

2.2 WHEN IBKR successfully returns option chain data for subsequent expiries THEN the system SHALL successfully process all expiries without degrading to fallback data sources

2.3 WHEN the optimization method encounters unhashable types in object columns THEN the system SHALL gracefully skip those columns and log a debug message

### Unchanged Behavior (Regression Prevention)

3.1 WHEN `_optimize_dataframe_memory` processes DataFrames with string object columns THEN the system SHALL CONTINUE TO convert them to categorical type when appropriate (unique values < 50% of total rows)

3.2 WHEN `_optimize_dataframe_memory` processes DataFrames with float64 columns THEN the system SHALL CONTINUE TO convert them to float32 when safe to do so

3.3 WHEN IBKR returns option chain data without the `iv_metadata` column THEN the system SHALL CONTINUE TO process the data normally

3.4 WHEN the first expiry is fetched from IBKR THEN the system SHALL CONTINUE TO successfully retrieve and process the data

3.5 WHEN `_optimize_dataframe_memory` processes empty DataFrames THEN the system SHALL CONTINUE TO return them unchanged
