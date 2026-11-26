# Implementation Plan

## Phase 1: Exploratory Bug Condition Testing (BEFORE Fix)

### Layer 1: Connection and Configuration Issues (P1 - Critical)

- [x] 1. Write bug condition exploration test - IBKR Gateway Port Configuration
  - **Property 1: Bug Condition** - IBKR Gateway Port Mismatch
  - **CRITICAL**: This test MUST FAIL on unfixed code - failure confirms the bug exists
  - **DO NOT attempt to fix the test or the code when it fails**
  - **NOTE**: This test encodes the expected behavior - it will validate the fix when it passes after implementation
  - **GOAL**: Surface counterexamples that demonstrate port configuration is not read from .env
  - **Scoped PBT Approach**: Test with .env configured IBKR_PORT_PAPER=4002, Gateway running on port 4002
  - Test that IBKRClient connects to port 4002 (from Bug Condition 1.9 in design)
  - Run test on UNFIXED code
  - **EXPECTED OUTCOME**: Test FAILS (connection attempts port 7497 instead of 4002)
  - Document counterexamples: "IBKRClient.__init__() uses hardcoded port 7497, ignores .env IBKR_PORT_PAPER=4002"
  - Mark task complete when test is written, run, and failure is documented
  - _Requirements: 1.9, 2.9_

- [x] 2. Write bug condition exploration test - API Client Initialization Validation
  - **Property 1: Bug Condition** - API Client Silent Initialization Failure
  - **CRITICAL**: This test MUST FAIL on unfixed code - failure confirms the bug exists
  - **DO NOT attempt to fix the test or the code when it fails**
  - **GOAL**: Surface counterexamples showing initialization failures are not detected
  - **Scoped PBT Approach**: Test with invalid Finnhub API Key, valid IBKR and Yahoo configs
  - Test that client_status dictionary correctly reflects each client's availability (from Bug Condition 1.6)
  - Run test on UNFIXED code
  - **EXPECTED OUTCOME**: Test FAILS (client_status is empty or doesn't reflect Finnhub failure)
  - Document counterexamples: "Finnhub initialization fails but client_status shows no error"
  - Mark task complete when test is written, run, and failure is documented
  - _Requirements: 1.6, 2.6_


### Layer 2: API Degradation Chain Issues (P2 - High)

- [x] 3. Write bug condition exploration test - API Degradation Chain Execution
  - **Property 1: Bug Condition** - API Degradation Chain Silent Failure
  - **CRITICAL**: This test MUST FAIL on unfixed code - failure confirms the bug exists
  - **GOAL**: Surface counterexamples showing degradation chain doesn't execute properly
  - **Scoped PBT Approach**: Mock IBKR ConnectionTimeout, Finnhub configured and available
  - Test that system attempts Finnhub after IBKR fails (from Bug Conditions 1.3, 1.4)
  - Test that degradation process is logged with attempt results
  - Run test on UNFIXED code
  - **EXPECTED OUTCOME**: Test FAILS (returns N/A without attempting Finnhub)
  - Document counterexamples: "IBKR fails with ConnectionTimeout, Finnhub not attempted, returns N/A"
  - Mark task complete when test is written, run, and failure is documented
  - _Requirements: 1.3, 1.4, 2.3, 2.4_

- [x] 4. Write bug condition exploration test - Yahoo Finance 429 Retry Mechanism
  - **Property 1: Bug Condition** - Yahoo Finance Rate Limit No Retry
  - **CRITICAL**: This test MUST FAIL on unfixed code - failure confirms the bug exists
  - **GOAL**: Surface counterexamples showing 429 errors are not retried
  - **Scoped PBT Approach**: Mock Yahoo Finance returns 429 on first request, success on second
  - Test that system implements exponential backoff retry for 429 errors (from Bug Condition 1.8)
  - Run test on UNFIXED code
  - **EXPECTED OUTCOME**: Test FAILS (no retry, returns N/A immediately)
  - Document counterexamples: "Yahoo Finance 429 error treated as permanent failure, no retry attempted"
  - Mark task complete when test is written, run, and failure is documented
  - _Requirements: 1.8, 2.8_

### Layer 3: Data Quality and Format Issues (P2 - High)

- [x] 5. Write bug condition exploration test - Finviz Data Scraping
  - **Property 1: Bug Condition** - Finviz Data Complete Failure
  - **CRITICAL**: This test MUST FAIL on unfixed code - failure confirms the bug exists
  - **GOAL**: Surface counterexamples showing Finviz scraper returns no data
  - **Scoped PBT Approach**: Request AAPL fundamentals from Finviz (11 fields expected)
  - Test that at least 9/11 fields are retrieved, or detailed error is logged (from Bug Condition 1.2)
  - Run test on UNFIXED code
  - **EXPECTED OUTCOME**: Test FAILS (all 11 fields return None, no error logs)
  - Document counterexamples: "Finviz returns 0/11 fields, no HTTP error logged, possible anti-scraping block"
  - Mark task complete when test is written, run, and failure is documented
  - _Requirements: 1.2, 2.2_

- [x] 6. Write bug condition exploration test - IV Format Consistency
  - **Property 1: Bug Condition** - Multi-Source IV Format Inconsistency
  - **CRITICAL**: This test MUST FAIL on unfixed code - failure confirms the bug exists
  - **GOAL**: Surface counterexamples showing IV format inconsistency causes calculation errors
  - **Scoped PBT Approach**: Mock IBKR returns IV=0.25 (decimal), Yahoo returns IV=25 (percentage)
  - Test that IVNormalizer unifies both to percentage format (from Bug Condition 1.12)
  - Test that Black-Scholes calculation produces consistent results
  - Run test on UNFIXED code
  - **EXPECTED OUTCOME**: Test FAILS (calculation results differ by 100x)
  - Document counterexamples: "IBKR IV=0.25 and Yahoo IV=25 produce different Black-Scholes results"
  - Mark task complete when test is written, run, and failure is documented
  - _Requirements: 1.12, 2.12_

- [x] 7. Write bug condition exploration test - IBKR Market Data Type Detection
  - **Property 1: Bug Condition** - IBKR Frozen Data Not Labeled
  - **CRITICAL**: This test MUST FAIL on unfixed code - failure confirms the bug exists
  - **GOAL**: Surface counterexamples showing frozen data lacks type annotation
  - **Scoped PBT Approach**: Request IBKR data during off-hours (weekend or evening)
  - Test that data includes metadata with data_type (Live/Frozen/Delayed) and timestamp (from Bug Condition 1.10)
  - Run test on UNFIXED code
  - **EXPECTED OUTCOME**: Test FAILS (no metadata, no data type label)
  - Document counterexamples: "Saturday data request returns frozen data without type label or age warning"
  - Mark task complete when test is written, run, and failure is documented
  - _Requirements: 1.10, 2.10_

- [x] 8. Write bug condition exploration test - IBKR Greeks Convergence
  - **Property 1: Bug Condition** - Greeks Convergence Timeout No Fallback
  - **CRITICAL**: This test MUST FAIL on unfixed code - failure confirms the bug exists
  - **GOAL**: Surface counterexamples showing Greeks timeout returns None without fallback
  - **Scoped PBT Approach**: Request Greeks for deep OTM option (strike 50% away from spot)
  - Test that system waits for convergence (10s timeout) then uses local Black-Scholes calculator (from Bug Condition 1.11)
  - Run test on UNFIXED code
  - **EXPECTED OUTCOME**: Test FAILS (Greeks returns None, no local calculation fallback)
  - Document counterexamples: "Deep OTM option Greeks timeout after 10s, returns None instead of local calculation"
  - Mark task complete when test is written, run, and failure is documented
  - _Requirements: 1.11, 2.11_

### Layer 4: Diagnostic and Logging Issues (P3 - Medium)

- [x] 9. Write bug condition exploration test - Report Data Completeness
  - **Property 1: Bug Condition** - Report N/A Data Without Reason
  - **CRITICAL**: This test MUST FAIL on unfixed code - failure confirms the bug exists
  - **GOAL**: Surface counterexamples showing N/A data lacks failure reason annotation
  - **Scoped PBT Approach**: Mock multiple API failures (IBKR timeout, Finnhub invalid key)
  - Test that report includes failure reason for each N/A field (from Bug Condition 1.1)
  - Run test on UNFIXED code
  - **EXPECTED OUTCOME**: Test FAILS (report shows "EPS: N/A" without reason)
  - Document counterexamples: "Report shows multiple N/A fields without explaining which APIs failed"
  - Mark task complete when test is written, run, and failure is documented
  - _Requirements: 1.1, 2.1_

- [x] 10. Write bug condition exploration test - API Failure Summary
  - **Property 1: Bug Condition** - API Failure Diagnostic Insufficient
  - **CRITICAL**: This test MUST FAIL on unfixed code - failure confirms the bug exists
  - **GOAL**: Surface counterexamples showing API failures lack detailed diagnostic summary
  - **Scoped PBT Approach**: Mock various API failures (ConnectionTimeout, 429, 403)
  - Test that get_api_failure_summary() returns detailed breakdown by source and error type (from Bug Condition 1.5)
  - Run test on UNFIXED code
  - **EXPECTED OUTCOME**: Test FAILS (summary is empty or incomplete)
  - Document counterexamples: "15 API failures occurred but get_api_failure_summary() returns empty dict"
  - Mark task complete when test is written, run, and failure is documented
  - _Requirements: 1.5, 2.5_

- [x] 11. Write bug condition exploration test - Module Execution Status
  - **Property 1: Bug Condition** - Module Skip Reason Not Recorded
  - **CRITICAL**: This test MUST FAIL on unfixed code - failure confirms the bug exists
  - **GOAL**: Surface counterexamples showing skipped modules lack reason annotation
  - **Scoped PBT Approach**: Mock missing EPS data, attempt to run Dividend Discount Model
  - Test that module_status records skip reason (from Bug Condition 1.7)
  - Run test on UNFIXED code
  - **EXPECTED OUTCOME**: Test FAILS (module skipped but no reason recorded)
  - Document counterexamples: "Dividend Discount Model skipped but module_status has no entry or reason"
  - Mark task complete when test is written, run, and failure is documented
  - _Requirements: 1.7, 2.7_

- [x] 12. Write bug condition exploration test - Log Sensitive Data Sanitization
  - **Property 1: Bug Condition** - API Keys Leaked in Logs
  - **CRITICAL**: This test MUST FAIL on unfixed code - failure confirms the bug exists
  - **GOAL**: Surface counterexamples showing full API keys appear in logs
  - **Scoped PBT Approach**: Mock Finnhub API failure, trigger error logging
  - Test that logs sanitize API keys to show only first 4 and last 4 characters (from Bug Condition 1.14)
  - Run test on UNFIXED code
  - **EXPECTED OUTCOME**: Test FAILS (full API key appears in log)
  - Document counterexamples: "Error log contains full URL with token=abc123xyz789def456"
  - Mark task complete when test is written, run, and failure is documented
  - _Requirements: 1.14, 2.14_

### Layer 5: Performance and Rate Limiting Issues (P4 - Low)

- [x] 13. Write bug condition exploration test - Yahoo Finance Dynamic Rate Limiting
  - **Property 1: Bug Condition** - Fixed Delay Causes Rate Limit Errors
  - **CRITICAL**: This test MUST FAIL on unfixed code - failure confirms the bug exists
  - **GOAL**: Surface counterexamples showing fixed 3s delay triggers 429 errors
  - **Scoped PBT Approach**: Make rapid Yahoo Finance requests with REQUEST_DELAY=3s
  - Test that system dynamically adjusts delay after 429 errors (from Bug Condition 1.13)
  - Run test on UNFIXED code
  - **EXPECTED OUTCOME**: Test FAILS (429 errors occur, delay stays at 3s)
  - Document counterexamples: "5 requests with 3s delay trigger 429 error, delay not increased"
  - Mark task complete when test is written, run, and failure is documented
  - _Requirements: 1.13, 2.13_


## Phase 2: Preservation Property Testing (BEFORE Fix)

- [x] 14. Write preservation property tests - Core System Behaviors
  - **Property 2: Preservation** - Existing Functionality Must Remain Unchanged
  - **IMPORTANT**: Follow observation-first methodology
  - Observe behavior on UNFIXED code for non-buggy inputs (successful scenarios)
  - Write property-based tests capturing observed behavior patterns from Preservation Requirements
  - Property-based testing generates many test cases for stronger guarantees
  - Run tests on UNFIXED code
  - **EXPECTED OUTCOME**: Tests PASS (this confirms baseline behavior to preserve)
  - Mark task complete when tests are written, run, and passing on unfixed code
  
  **Test Coverage**:
  - **IBKR Data Priority**: When IBKR successfully returns data, system uses IBKR (not fallback sources)
  - **Autonomous Calculation Modules**: Black-Scholes, Greeks Calculator, IV Calculator produce consistent results
  - **Manual Input Mode**: System supports manual_input mode without external API dependency
  - **Cache Mechanism**: Second request for same historical data hits cache, no new API call
  - **Rate Limit Compliance**: Batch analysis respects API rate limits with proper delays
  - **Generic Tick Tags**: IBKR requests use CORE, RECOMMENDED, ADVANCED_OPTION_SAFE tags (not Tag 292)
  - **Market Data Type Switching**: RTH uses Type=1 (Live), off-hours uses Type=2 (Frozen)
  - **IVNormalizer Logic**: Decimal format (0-1) converts to percentage (0-100)
  - **Exponential Backoff Formula**: Retry delay = base_delay * 2^(attempt-1), max 60s
  - **API Failure Record Limit**: api_failures dict keeps max 100 records, cleans >24h old
  - **Ticker Validation**: _validate_ticker allows 1-10 chars (letters, numbers, dots, hyphens)
  - **Complete Report Generation**: When data is complete, report includes all 30+ modules
  - **Data Source Summary**: Report accurately labels data source and timestamp for each module
  - **Valid API Keys**: Configured API keys (FRED, Finnhub, Alpha Vantage) continue working
  
  _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.8, 3.9, 3.10, 3.11, 3.12, 3.13, 3.14_


## Phase 3: Implementation and Verification

### Layer 1: IBKR Gateway Connection and Configuration (P1 - Critical)

- [x] 15. Fix IBKR Gateway port configuration and API client initialization

  - [x] 15.1 Implement IBKR port configuration fix
    - Modify `IBKRClient.__init__()` to read port from environment variable
    - Change from hardcoded `port = 7497` to `port = int(os.getenv('IBKR_PORT_PAPER', 4002))`
    - Add logging: `logger.info(f"Connecting to IBKR Gateway on port {port}")`
    - Implement `_test_connection()` method to verify connection after initialization
    - Set `self.is_connected` flag based on connection test result
    - Log connection failures with detailed error information
    - _Bug_Condition: context.ibkr_port != context.env_configured_port_
    - _Expected_Behavior: System reads .env IBKR_PORT_PAPER and connects successfully_
    - _Preservation: IBKR data priority and existing connection logic unchanged_
    - _Requirements: 1.9, 2.9, 3.1_

  - [x] 15.2 Implement API client initialization validation
    - Add `_validate_client()` method for each API client
    - Implement `_validate_api_key()` to test API key validity
    - Create `self.client_status` dictionary to track initialization results
    - Structure: `{'ibkr': {'available': bool, 'error': str|None}, ...}`
    - Add initialization summary logging at system startup
    - Format: "✓ IBKR Gateway (port 4002)" or "✗ Finnhub (Invalid API Key)"
    - _Bug_Condition: context.api_client_initialized == false AND context.api_client_error == null_
    - _Expected_Behavior: All client initialization results recorded in client_status_
    - _Preservation: Valid API keys continue working normally_
    - _Requirements: 1.6, 2.6, 3.4_

  - [x] 15.3 Verify bug condition exploration tests now pass
    - **Property 1: Expected Behavior** - IBKR Gateway Port Configuration
    - **IMPORTANT**: Re-run the SAME tests from tasks 1-2 - do NOT write new tests
    - Run IBKR port configuration test from task 1
    - Run API client initialization test from task 2
    - **EXPECTED OUTCOME**: Both tests PASS (confirms bugs are fixed)
    - _Requirements: 2.9, 2.6_

  - [x] 15.4 Verify preservation tests still pass
    - **Property 2: Preservation** - Layer 1 Preservation
    - **IMPORTANT**: Re-run relevant preservation tests from task 14
    - Verify IBKR data priority preserved
    - Verify valid API keys still work
    - **EXPECTED OUTCOME**: Tests PASS (confirms no regressions)

### Layer 2: API Degradation Chain Optimization (P2 - High)

- [x] 16. Fix API degradation chain and retry mechanisms

  - [x] 16.1 Enhance API degradation logic
    - Expand `FALLBACK_TRIGGERS` to include all error types
    - Add: ConnectionError, TimeoutError, HTTPError, DataValidationError
    - Implement degradation attempt logging for each data source
    - Log format: "Attempting {source} for {data_type}..."
    - Log failures: "{source} failed: {error_type} - {error_message}, trying next source..."
    - Update `_fetch_with_fallback()` to iterate through DATA_PRIORITY sources
    - _Bug_Condition: context.primary_api_failed AND context.fallback_api_not_attempted_
    - _Expected_Behavior: System attempts all configured fallback sources in priority order_
    - _Preservation: Existing data source priority (IBKR first) unchanged_
    - _Requirements: 1.3, 1.4, 2.3, 2.4, 3.1_

  - [x] 16.2 Implement intelligent retry mechanism with exponential backoff
    - Create `_retry_with_backoff()` method with max_retries parameter
    - Implement exponential backoff: `delay = min(base_delay * (2 ** (attempt - 1)), 60)`
    - Special handling for 429 errors: log "Rate limit hit, retrying in {delay}s..."
    - Raise MaxRetriesExceeded after max attempts
    - Apply to Yahoo Finance and other rate-limited APIs
    - _Bug_Condition: context.api_error_code == 429 AND context.retry_count == 0_
    - _Expected_Behavior: 429 errors trigger exponential backoff retry_
    - _Preservation: Existing exponential backoff formula unchanged_
    - _Requirements: 1.8, 2.8, 3.12_

  - [x] 16.3 Implement degradation process recording
    - Record each attempt to `self.api_failures` dictionary
    - Structure: `{'timestamp': datetime, 'data_type': str, 'error_type': str, 'error_message': str, 'http_status': int|None}`
    - Add degradation path to report: "Data Source: Finnhub (fallback from IBKR)"
    - Include timing: "IBKR failed: ConnectionTimeout after 10s, Finnhub succeeded in 2.3s"
    - _Bug_Condition: Degradation attempts not logged_
    - _Expected_Behavior: Complete degradation chain logged and visible in report_
    - _Preservation: API failure record limit (100 records, 24h cleanup) unchanged_
    - _Requirements: 2.3, 2.4, 2.5, 3.13_

  - [x] 16.4 Verify bug condition exploration test now passes
    - **Property 1: Expected Behavior** - API Degradation Chain
    - **IMPORTANT**: Re-run the SAME tests from tasks 3-4 - do NOT write new tests
    - Run API degradation chain test from task 3
    - Run Yahoo Finance 429 retry test from task 4
    - **EXPECTED OUTCOME**: Both tests PASS (confirms degradation chain works)
    - _Requirements: 2.3, 2.4, 2.8_

  - [x] 16.5 Verify preservation tests still pass
    - **Property 2: Preservation** - Layer 2 Preservation
    - **IMPORTANT**: Re-run relevant preservation tests from task 14
    - Verify IBKR data priority preserved
    - Verify rate limit compliance preserved
    - Verify exponential backoff formula unchanged
    - **EXPECTED OUTCOME**: Tests PASS (confirms no regressions)

### Layer 3: Data Quality and Format Fixes (P2 - High)

- [x] 17. Fix Finviz scraper and data format consistency

  - [x] 17.1 Enhance Finviz scraper HTTP configuration
    - Add complete headers to Finviz requests
    - Include: User-Agent (Mozilla/5.0), Referer (https://finviz.com/), Accept, Accept-Language
    - Increase timeout to 15 seconds
    - Add retry mechanism (max_retries=3)
    - _Bug_Condition: context.finviz_fields_available < 9 AND context.finviz_error == null_
    - _Expected_Behavior: Finviz returns ≥9/11 fields or logs detailed error_
    - _Preservation: Finviz data structure and field names unchanged_
    - _Requirements: 1.2, 2.2_

  - [x] 17.2 Improve Finviz error handling and logging
    - Catch and log specific HTTP errors (403, 503, timeout)
    - Log format: "Finviz HTTP error: {status_code} - {reason}"
    - Call `_record_api_failure('finviz', 'fundamentals', error)` on failure
    - Validate parsed data: count non-None fields
    - Log: "Finviz data: {available_fields}/11 fields available"
    - Warn if < 9 fields: "Finviz data incomplete: only {available_fields}/11 fields"
    - _Bug_Condition: Finviz failures not logged_
    - _Expected_Behavior: All Finviz errors logged with HTTP status and reason_
    - _Preservation: Existing error handling patterns unchanged_
    - _Requirements: 1.2, 2.2, 2.5_

  - [x] 17.3 Implement IV format normalization across all data sources
    - Extend IVNormalizer application to all data sources (IBKR, Yahoo, Finnhub)
    - In each `get_option_chain()`: `option['iv'] = IVNormalizer.normalize(raw_iv, source, ticker)`
    - Enhance format detection: handle decimal (0-1) and percentage (0-100) formats
    - Log conversions: "IV normalized: {original} -> {normalized}% (source: {source})"
    - Add metadata: `option['iv_metadata'] = {'original_value': raw, 'normalized_value': normalized, 'source': source, 'format_detected': 'decimal'|'percentage'}`
    - _Bug_Condition: context.iv_format_inconsistent == true_
    - _Expected_Behavior: All IV data unified to percentage format (0-100)_
    - _Preservation: IVNormalizer conversion logic (0-1 → 0-100) unchanged_
    - _Requirements: 1.12, 2.12, 3.11_

  - [x] 17.4 Verify bug condition exploration tests now pass
    - **Property 1: Expected Behavior** - Data Quality and Format
    - **IMPORTANT**: Re-run the SAME tests from tasks 5-6 - do NOT write new tests
    - Run Finviz scraper test from task 5
    - Run IV format consistency test from task 6
    - **EXPECTED OUTCOME**: Both tests PASS (confirms data quality fixes work)
    - _Requirements: 2.2, 2.12_

  - [x] 17.5 Verify preservation tests still pass
    - **Property 2: Preservation** - Layer 3 Preservation
    - **IMPORTANT**: Re-run relevant preservation tests from task 14
    - Verify IVNormalizer logic unchanged
    - Verify autonomous calculation modules produce consistent results
    - **EXPECTED OUTCOME**: Tests PASS (confirms no regressions)

- [x] 18. Fix IBKR data type detection and Greeks convergence

  - [x] 18.1 Implement Market Data Type detection and annotation
    - Add `get_market_data_type()` method to read IBKR Market Data Type (1=Live, 2=Frozen, 3=Delayed)
    - Add metadata to data objects: `data['metadata'] = {'data_type': 'Live'|'Frozen'|'Delayed', 'timestamp': datetime, 'age_hours': float}`
    - Calculate age: `(datetime.now() - last_update).total_seconds() / 3600`
    - Add to report: "Data Type: Frozen (Last Updated: 2024-01-05 16:00 ET, Age: 18 hours)"
    - Add warning for frozen data: "⚠️ Warning: Data is from previous trading session"
    - _Bug_Condition: context.ibkr_data_type == "Frozen" AND context.data_type_label == null_
    - _Expected_Behavior: All IBKR data labeled with type, timestamp, and age_
    - _Preservation: Market Data Type switching logic (RTH=Live, off-hours=Frozen) unchanged_
    - _Requirements: 1.10, 2.10, 3.10_

  - [x] 18.2 Implement Greeks convergence waiting mechanism
    - Add `_wait_for_greeks_convergence()` method with timeout parameter (default 10s)
    - Implement convergence check: `_greeks_converged()` validates all Greeks are non-None and stable
    - Poll every 0.5s until convergence or timeout
    - Log: "Greeks converged in {elapsed:.2f}s" or "Greeks convergence timeout after {timeout}s"
    - _Bug_Condition: context.greeks_converged == false AND context.greeks_fallback_not_used_
    - _Expected_Behavior: System waits for Greeks convergence up to timeout_
    - _Preservation: Greeks calculation logic unchanged_
    - _Requirements: 1.11, 2.11_

  - [x] 18.3 Implement Greeks fallback to local Black-Scholes calculator
    - Modify `get_option_greeks()` to attempt IBKR first, fallback to local calculator
    - On timeout: "Using local Black-Scholes calculator for Greeks"
    - Call: `self.bs_calculator.calculate_greeks(S, K, T, r, sigma)`
    - Return: `{'source': 'Local Calculator (IBKR timeout)', 'greeks': local_greeks}`
    - Add source annotation to report: "Greeks Source: Local Calculator (IBKR timeout)"
    - _Bug_Condition: Greeks timeout returns None_
    - _Expected_Behavior: Local calculator provides Greeks when IBKR times out_
    - _Preservation: Autonomous Black-Scholes calculator unchanged_
    - _Requirements: 1.11, 2.11, 3.3_

  - [x] 18.4 Verify bug condition exploration tests now pass
    - **Property 1: Expected Behavior** - IBKR Data Quality
    - **IMPORTANT**: Re-run the SAME tests from tasks 7-8 - do NOT write new tests
    - Run Market Data Type detection test from task 7
    - Run Greeks convergence test from task 8
    - **EXPECTED OUTCOME**: Both tests PASS (confirms IBKR data quality fixes work)
    - _Requirements: 2.10, 2.11_

  - [x] 18.5 Verify preservation tests still pass
    - **Property 2: Preservation** - Layer 3 IBKR Preservation
    - **IMPORTANT**: Re-run relevant preservation tests from task 14
    - Verify Market Data Type switching logic unchanged
    - Verify autonomous Greeks calculator unchanged
    - Verify Generic Tick Tags unchanged
    - **EXPECTED OUTCOME**: Tests PASS (confirms no regressions)


### Layer 4: Diagnostic and Logging Enhancements (P3 - Medium)

- [x] 19. Enhance report diagnostics and API failure tracking

  - [x] 19.1 Implement data completeness checking
    - Add `_check_data_completeness()` method to verify required fields
    - Check: eps, dividend, risk_free_rate, vix, iv, greeks
    - For each missing field, call `_get_missing_reason(field)` to determine cause
    - Log warnings: "Missing {field}: {reason}"
    - Return list of missing fields with reasons
    - _Bug_Condition: context.report_na_count > 5 AND context.na_reason_missing_
    - _Expected_Behavior: Every N/A field has documented reason_
    - _Preservation: Report structure and format unchanged_
    - _Requirements: 1.1, 2.1, 3.2, 3.5_

  - [x] 19.2 Add failure reason annotations to report
    - For each N/A field, add inline annotation with failure reason
    - Format: "EPS: N/A (IBKR connection failed, Finnhub API key invalid)"
    - For successful fields: "Dividend: $2.50 (Source: Yahoo Finance)"
    - For complete failures: "VIX: N/A (All sources failed: IBKR timeout, Yahoo 429 error)"
    - Ensure annotations are clear and actionable
    - _Bug_Condition: N/A data without explanation_
    - _Expected_Behavior: All N/A fields annotated with failure chain_
    - _Preservation: Data source summary format unchanged_
    - _Requirements: 1.1, 2.1, 3.5_

  - [x] 19.3 Implement comprehensive API failure summary
    - Create `get_api_failure_summary()` method
    - Calculate: total_failures, by_source breakdown, by_error_type breakdown
    - Collect recent_failures (last 5 per source)
    - Structure: `{'total_failures': int, 'by_source': dict, 'by_error_type': dict, 'recent_failures': list}`
    - Format for report:
      ```
      API Failure Summary (Last 24 Hours):
      Total Failures: 15
      By Source: IBKR: 8, Yahoo: 5, Finviz: 2
      Recent Failures: [timestamp] source - error_type: message
      ```
    - _Bug_Condition: context.api_failures_count > 0 AND context.failure_summary == null_
    - _Expected_Behavior: Detailed API failure summary in report_
    - _Preservation: API failure record structure unchanged_
    - _Requirements: 1.5, 2.5, 3.13_

  - [x] 19.4 Verify bug condition exploration tests now pass
    - **Property 1: Expected Behavior** - Report Diagnostics
    - **IMPORTANT**: Re-run the SAME tests from tasks 9-10 - do NOT write new tests
    - Run report data completeness test from task 9
    - Run API failure summary test from task 10
    - **EXPECTED OUTCOME**: Both tests PASS (confirms diagnostic enhancements work)
    - _Requirements: 2.1, 2.5_

  - [x] 19.5 Verify preservation tests still pass
    - **Property 2: Preservation** - Layer 4 Report Preservation
    - **IMPORTANT**: Re-run relevant preservation tests from task 14
    - Verify complete report generation unchanged
    - Verify data source summary format unchanged
    - **EXPECTED OUTCOME**: Tests PASS (confirms no regressions)

- [x] 20. Implement module execution status tracking

  - [x] 20.1 Create module status tracking system
    - Add `self.module_status = {}` dictionary
    - Create `execute_module()` wrapper method
    - Check required data before execution: `missing_data = [field for field in required_data if not self.data.get(field)]`
    - If data missing: record status='skipped', reason='Missing required data: {fields}'
    - If execution succeeds: record status='success', reason=None
    - If execution fails: record status='failed', reason='{error_type}: {error_message}'
    - Log all status changes: "Module {name} {status}: {reason}"
    - _Bug_Condition: context.module_skipped AND context.skip_reason == null_
    - _Expected_Behavior: All module executions tracked with status and reason_
    - _Preservation: Module execution logic unchanged_
    - _Requirements: 1.7, 2.7, 3.2_

  - [x] 20.2 Add module execution summary to report
    - Create dedicated section: "Module Execution Summary"
    - Format:
      ```
      ✓ Black-Scholes Pricing (Success)
      ✓ Greeks Calculation (Success)
      ⊘ Dividend Discount Model (Skipped: Missing EPS data)
      ✗ Historical Volatility (Failed: InsufficientDataError: Need 30 days)
      ```
    - Add totals: "Total: 25 success, 3 skipped, 2 failed"
    - Ensure summary is clear and actionable
    - _Bug_Condition: Module status not visible in report_
    - _Expected_Behavior: Complete module execution summary in report_
    - _Preservation: Module list and execution order unchanged_
    - _Requirements: 1.7, 2.7, 3.2_

  - [x] 20.3 Verify bug condition exploration test now passes
    - **Property 1: Expected Behavior** - Module Execution Status
    - **IMPORTANT**: Re-run the SAME test from task 11 - do NOT write a new test
    - Run module execution status test from task 11
    - **EXPECTED OUTCOME**: Test PASSES (confirms module tracking works)
    - _Requirements: 2.7_

  - [x] 20.4 Verify preservation tests still pass
    - **Property 2: Preservation** - Layer 4 Module Preservation
    - **IMPORTANT**: Re-run relevant preservation tests from task 14
    - Verify all 30+ modules still execute when data is complete
    - Verify module execution order unchanged
    - **EXPECTED OUTCOME**: Tests PASS (confirms no regressions)

- [x] 21. Implement log sanitization for sensitive data

  - [x] 21.1 Create sensitive data sanitization function
    - Implement `_sanitize_log_message()` function
    - Pattern 1: API keys in URLs: `([?&](?:token|apikey|api_key|key)=)([a-zA-Z0-9]{4})[a-zA-Z0-9]+([a-zA-Z0-9]{4})`
    - Replace with: `\1\2...\3` (shows first 4 and last 4 chars)
    - Pattern 2: Standalone API keys: `\b([a-zA-Z0-9]{4})[a-zA-Z0-9]{12,}([a-zA-Z0-9]{4})\b`
    - Pattern 3: Passwords: `([?&](?:password|passwd|pwd)=)[^&\s]+` → `\1***`
    - Test with unit tests to verify patterns work correctly
    - _Bug_Condition: context.log_contains_api_key == true_
    - _Expected_Behavior: All API keys sanitized to abc1...x789 format_
    - _Preservation: Log content and structure otherwise unchanged_
    - _Requirements: 1.14, 2.14_

  - [x] 21.2 Apply sanitization filter to all log handlers
    - Create `SensitiveDataFilter(logging.Filter)` class
    - Override `filter()` method: `record.msg = _sanitize_log_message(str(record.msg))`
    - Add filter to all logger handlers: `handler.addFilter(SensitiveDataFilter())`
    - Verify filter is applied to all log levels (DEBUG, INFO, WARNING, ERROR)
    - Test with various log messages containing API keys
    - _Bug_Condition: Logs contain full API keys_
    - _Expected_Behavior: All logs automatically sanitized_
    - _Preservation: Logging behavior and levels unchanged_
    - _Requirements: 1.14, 2.14_

  - [x] 21.3 Verify bug condition exploration test now passes
    - **Property 1: Expected Behavior** - Log Sanitization
    - **IMPORTANT**: Re-run the SAME test from task 12 - do NOT write a new test
    - Run log sanitization test from task 12
    - **EXPECTED OUTCOME**: Test PASSES (confirms API keys are sanitized)
    - _Requirements: 2.14_

  - [x] 21.4 Verify preservation tests still pass
    - **Property 2: Preservation** - Layer 4 Logging Preservation
    - **IMPORTANT**: Re-run relevant preservation tests from task 14
    - Verify log content (non-sensitive parts) unchanged
    - Verify log levels and formatting unchanged
    - **EXPECTED OUTCOME**: Tests PASS (confirms no regressions)

### Layer 5: Performance and Rate Limiting Optimization (P4 - Low)

- [x] 22. Implement dynamic rate limiting for Yahoo Finance

  - [x] 22.1 Create dynamic delay adjustment mechanism
    - Add instance variables: `self.base_delay = 3`, `self.current_delay = self.base_delay`, `self.rate_limit_events = []`
    - Implement `_adjust_delay_on_rate_limit()`: doubles current_delay (max 30s)
    - Record event: `self.rate_limit_events.append({'timestamp': datetime, 'new_delay': current_delay})`
    - Log: "Rate limit hit, increasing delay to {current_delay}s"
    - Implement `_reset_delay_on_success()`: gradually decrease delay (multiply by 0.8, min base_delay)
    - Log: "Request successful, decreasing delay to {current_delay}s"
    - _Bug_Condition: context.yahoo_request_delay < 5 AND context.rate_limit_errors > 0_
    - _Expected_Behavior: Delay dynamically adjusts based on 429 responses_
    - _Preservation: Base delay and max delay limits unchanged_
    - _Requirements: 1.13, 2.13, 3.8_

  - [x] 22.2 Implement rate limit event tracking and reporting
    - Create `get_rate_limit_summary()` method
    - Return: "Rate limit events: {count} in last 24h, Current delay: {delay}s"
    - Add to API status summary in report:
      ```
      Yahoo Finance Status:
      - Current delay: 12s (increased from 3s due to rate limiting)
      - Rate limit events: 5 in last 24 hours
      - Last event: 2024-01-06 10:28:42
      ```
    - Clean old events (>24h) periodically
    - _Bug_Condition: Rate limit events not tracked_
    - _Expected_Behavior: Rate limit history visible in report_
    - _Preservation: Rate limit compliance behavior unchanged_
    - _Requirements: 1.13, 2.13, 3.8_

  - [x] 22.3 Verify bug condition exploration test now passes
    - **Property 1: Expected Behavior** - Dynamic Rate Limiting
    - **IMPORTANT**: Re-run the SAME test from task 13 - do NOT write a new test
    - Run Yahoo Finance dynamic rate limiting test from task 13
    - **EXPECTED OUTCOME**: Test PASSES (confirms dynamic delay works)
    - _Requirements: 2.13_

  - [x] 22.4 Verify preservation tests still pass
    - **Property 2: Preservation** - Layer 5 Performance Preservation
    - **IMPORTANT**: Re-run relevant preservation tests from task 14
    - Verify rate limit compliance preserved
    - Verify batch analysis timing reasonable
    - **EXPECTED OUTCOME**: Tests PASS (confirms no regressions)


## Phase 4: Integration Testing and Validation

- [x] 23. Run comprehensive integration tests

  - [x] 23.1 End-to-end complete flow test
    - Test scenario: IBKR connected, all APIs available, RTH period
    - Request: Complete option analysis for AAPL
    - Verify: All 30+ modules execute successfully
    - Verify: Report includes complete data with proper source annotations
    - Verify: No N/A fields (or all N/A fields have clear reasons)
    - Verify: Module execution summary shows all success
    - _Requirements: All requirements_

  - [x] 23.2 End-to-end degradation flow test
    - Test scenario: IBKR connection fails, fallback to Finnhub and Yahoo
    - Request: Complete option analysis for MSFT
    - Verify: Degradation chain executes (IBKR → Finnhub → Yahoo)
    - Verify: Report shows data sources used (e.g., "EPS: $X.XX (Source: Finnhub)")
    - Verify: API failure summary shows IBKR failure details
    - Verify: Final report is complete despite IBKR failure
    - _Requirements: 2.3, 2.4, 2.5, 2.8_

  - [x] 23.3 End-to-end manual input mode test
    - Test scenario: All external APIs disabled, manual_input mode
    - Input: Manual option parameters (S, K, T, r, sigma)
    - Verify: Autonomous calculation modules work (Black-Scholes, Greeks, IV Calculator)
    - Verify: Report generated with calculated values
    - Verify: No API calls made
    - _Requirements: 3.3, 3.6_

  - [x] 23.4 Batch analysis test
    - Test scenario: Analyze 10 tickers (AAPL, MSFT, GOOGL, TSLA, NVDA, SPY, QQQ, IWM, DIA, META)
    - Verify: Rate limiting respected (proper delays between requests)
    - Verify: Cache mechanism works (second request for same ticker is fast)
    - Verify: Each ticker gets independent report
    - Verify: Total execution time reasonable (not excessive)
    - Measure: API calls per ticker, cache hit rate, total time
    - _Requirements: 3.7, 3.8_

  - [x] 23.5 Off-hours frozen data test
    - Test scenario: Weekend or evening (off-hours), IBKR returns frozen data
    - Request: Option analysis for SPY
    - Verify: Data type detected as "Frozen"
    - Verify: Report includes timestamp and age warning
    - Verify: Report shows: "Data Type: Frozen (Last Updated: [date], Age: [hours])"
    - Verify: Warning: "⚠️ Data is from previous trading session"
    - _Requirements: 2.10, 3.10_

  - [x] 23.6 Greeks convergence timeout test
    - Test scenario: Deep OTM option (strike 50% away from spot)
    - Request: Greeks calculation
    - Verify: System waits for IBKR Greeks convergence (up to 10s)
    - If timeout: Verify fallback to local Black-Scholes calculator
    - Verify: Report shows Greeks source: "Local Calculator (IBKR timeout)" if fallback used
    - Verify: Greeks values are reasonable (delta, gamma, theta, vega, rho)
    - _Requirements: 2.11, 3.3_

  - [x] 23.7 Multi-source IV format test
    - Test scenario: Fetch IV from IBKR (decimal format) and Yahoo (percentage format)
    - Verify: Both IVs normalized to percentage format (0-100)
    - Verify: Black-Scholes calculation produces consistent results
    - Verify: No 100x calculation errors
    - Verify: IV metadata shows format detection and conversion
    - _Requirements: 2.12, 3.11_

  - [x] 23.8 API failure diagnostic test
    - Test scenario: Simulate multiple API failures (IBKR timeout, Yahoo 429, Finviz 403)
    - Verify: All failures logged to api_failures dictionary
    - Verify: API failure summary generated with correct counts
    - Verify: Report shows detailed failure breakdown by source and error type
    - Verify: Recent failures list shows last 5 per source
    - _Requirements: 2.5, 3.13_

  - [x] 23.9 Log sanitization verification test
    - Test scenario: Trigger various API errors that log URLs with API keys
    - Check: All log files (application.log, error.log, debug.log)
    - Verify: No full API keys in any log file
    - Verify: All API keys sanitized to "abc1...x789" format
    - Verify: Logs still contain useful diagnostic information
    - _Requirements: 2.14_

  - [x] 23.10 Performance and resource usage test
    - Test scenario: Long-running analysis (50 tickers)
    - Monitor: Memory usage, CPU usage, network requests
    - Verify: No memory leaks (memory usage stable)
    - Verify: Cache reduces redundant API calls
    - Verify: api_failures dictionary size limited (max 100 records)
    - Verify: Old records (>24h) cleaned up
    - Measure: Total execution time, API calls per ticker, cache hit rate
    - _Requirements: 3.7, 3.13_

- [x] 24. Checkpoint - Ensure all tests pass
  - Verify all exploratory tests (tasks 1-13) now PASS on fixed code
  - Verify all preservation tests (task 14) still PASS on fixed code
  - Verify all implementation verification tests (tasks 15.3-22.4) PASS
  - Verify all integration tests (task 23) PASS
  - Review test coverage: aim for ≥90% unit test coverage, 100% bug condition coverage
  - If any tests fail, investigate root cause and adjust implementation
  - Document any remaining issues or limitations
  - Ask user if questions arise or if ready to proceed to deployment


## Summary

This implementation plan addresses 14 interconnected defects in the IBKR system integration through 8 layers of fixes:

**Priority 1 (Critical)**: Layer 1 - IBKR Gateway connection and API client initialization (Tasks 15)
**Priority 2 (High)**: Layer 2 - API degradation chain and retry mechanisms (Tasks 16-18)
**Priority 3 (Medium)**: Layer 4 - Diagnostic and logging enhancements (Tasks 19-21)
**Priority 4 (Low)**: Layer 5 - Performance and rate limiting optimization (Task 22)

**Testing Approach**:
- Phase 1: Exploratory testing on UNFIXED code (Tasks 1-13) - confirms bugs exist
- Phase 2: Preservation testing on UNFIXED code (Task 14) - establishes baseline
- Phase 3: Implementation with verification (Tasks 15-22) - fixes bugs and validates
- Phase 4: Integration testing (Tasks 23-24) - end-to-end validation

**Key Files Modified**:
- `data_layer/ibkr_client.py` - Connection, port config, Greeks convergence, data type detection
- `data_layer/data_manager.py` - API degradation chain, retry mechanisms, failure tracking
- `data_layer/finviz_scraper.py` - HTTP config, error handling, field validation
- `data_layer/yahoo_finance_client.py` - Dynamic rate limiting, retry with backoff
- `utils/iv_normalizer.py` - Multi-source IV format normalization
- `utils/logger.py` - Sensitive data sanitization filter
- `report/report_generator.py` - Data completeness checking, failure annotations, module status
- `config/settings.py` - Port configuration reading from .env

**Expected Outcomes**:
- IBKR Gateway connects successfully using configured port (4002)
- API degradation chain executes properly with full logging
- Finviz scraper retrieves ≥9/11 fields or logs detailed errors
- All IV data unified to percentage format (0-100)
- IBKR frozen data properly labeled with timestamps and warnings
- Greeks convergence with fallback to local calculator
- Complete diagnostic information in reports (no unexplained N/A data)
- API failure summary with detailed breakdown
- Module execution status tracked and reported
- All logs sanitized (API keys show as abc1...x789)
- Dynamic rate limiting prevents 429 errors
- All preservation requirements maintained (IBKR priority, autonomous modules, cache, etc.)

