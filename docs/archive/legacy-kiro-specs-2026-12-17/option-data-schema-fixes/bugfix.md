# Bugfix Requirements Document: Option Data Schema Fixes

## Introduction

This bugfix addresses three high-priority schema inconsistencies and undefined variable issues remaining from the option trading system data layer refactoring (Stages 1-3). The core functionality is working and tested, but these issues prevent full compliance with the unified data policy defined in `data_policy.py`:

1. `get_option_quote()` uses inconsistent field naming and includes unhashable `iv_metadata` dict
2. `_get_option_data()` uses inconsistent field naming and includes unhashable `iv_metadata` dict  
3. `get_option_chain()` references undefined `ibkr_available` variable in yfinance fallback path

These issues cause:
- Unhashable dict errors when DataFrames contain `iv_metadata` columns
- Schema inconsistencies across different option data functions
- NameError when yfinance fallback path is executed

The fix ensures all option data functions return the unified `OptionSnapshotSchema` format with consistent field naming (e.g., `openInterest`, `impliedVolatility`) and no unhashable dict columns.

## Bug Analysis

### Current Behavior (Defect)

1.1 WHEN `get_option_quote()` is called THEN the system returns data with field name `impliedVol` instead of `impliedVolatility`

1.2 WHEN `get_option_quote()` is called THEN the system includes an `iv_metadata` dict column that causes unhashable type errors in DataFrames

1.3 WHEN `get_option_quote()` is called THEN the system does not use the unified `_convert_ticker_to_option_snapshot()` helper function

1.4 WHEN `_get_option_data()` is called THEN the system returns data with field name `open_interest` instead of `openInterest`

1.5 WHEN `_get_option_data()` is called THEN the system returns data with field name `implied_volatility` instead of `impliedVolatility`

1.6 WHEN `_get_option_data()` is called THEN the system includes an `iv_metadata` dict column that causes unhashable type errors in DataFrames

1.7 WHEN `get_option_chain()` executes the yfinance fallback path and attempts to merge IBKR OPRA data THEN the system references undefined variable `ibkr_available` causing a NameError

### Expected Behavior (Correct)

2.1 WHEN `get_option_quote()` is called THEN the system SHALL return data with field name `impliedVolatility` (matching `OptionSnapshotSchema`)

2.2 WHEN `get_option_quote()` is called THEN the system SHALL NOT include `iv_metadata` dict column in the returned data

2.3 WHEN `get_option_quote()` is called THEN the system SHALL use consistent field naming aligned with `OptionSnapshotSchema` from `data_policy.py`

2.4 WHEN `_get_option_data()` is called THEN the system SHALL return data with field name `openInterest` (matching `OptionSnapshotSchema`)

2.5 WHEN `_get_option_data()` is called THEN the system SHALL return data with field name `impliedVolatility` (matching `OptionSnapshotSchema`)

2.6 WHEN `_get_option_data()` is called THEN the system SHALL NOT include `iv_metadata` dict column in the returned data

2.7 WHEN `get_option_chain()` executes the yfinance fallback path THEN the system SHALL define `ibkr_available` variable at function start to avoid NameError

### Unchanged Behavior (Regression Prevention)

3.1 WHEN any option data function is called with valid inputs THEN the system SHALL CONTINUE TO return normalized IV values in percentage format (0-100)

3.2 WHEN `get_option_chain_snapshot()` is called THEN the system SHALL CONTINUE TO use the unified `_convert_ticker_to_option_snapshot()` helper and return `OptionSnapshotSchema` format

3.3 WHEN option data functions are called THEN the system SHALL CONTINUE TO include all required fields: strike, expiration, option_type, bid, ask, impliedVolatility, Greeks

3.4 WHEN IBKR client functions are called THEN the system SHALL CONTINUE TO apply IV normalization using `IVNormalizer.normalize()`

3.5 WHEN `get_option_chain()` is called with IBKR available THEN the system SHALL CONTINUE TO prioritize IBKR snapshot data over yfinance

3.6 WHEN existing tests in `test_stage123_fixes.py` are run THEN they SHALL CONTINUE TO pass without modification
