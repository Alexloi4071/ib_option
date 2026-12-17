# Implementation Plan

- [x] 1. Write bug condition exploration test
  - **Property 1: Bug Condition** - Timeout and Connection Control
  - **CRITICAL**: This test MUST FAIL on unfixed code - failure confirms the bug exists
  - **DO NOT attempt to fix the test or the code when it fails**
  - **NOTE**: This test encodes the expected behavior - it will validate the fix when it passes after implementation
  - **GOAL**: Surface counterexamples that demonstrate the bug exists
  - **Scoped PBT Approach**: For deterministic bugs, scope the property to the concrete failing case(s) to ensure reproducibility
  - Test that `req_tick_by_tick_data()` enters infinite loop without exit conditions
  - Test that function does not terminate after reasonable timeout (e.g., 5 seconds)
  - Test that function enters loop even when IBKR Gateway is not running
  - Test that subscription is not cancelled when exception occurs
  - The test assertions should match the Expected Behavior Properties from design:
    - Function should terminate after timeout (default 60 seconds)
    - Function should terminate when max_ticks is reached
    - Function should terminate when connection is lost
    - Subscription should be cancelled to release resources
  - Run test on UNFIXED code
  - **EXPECTED OUTCOME**: Test FAILS (this is correct - it proves the bug exists)
  - Document counterexamples found to understand root cause:
    - Function hangs indefinitely without timeout
    - Function enters loop even with no connection
    - Subscription not cancelled on exception
  - Mark task complete when test is written, run, and failure is documented
  - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6_

- [x] 2. Write preservation property tests (BEFORE implementing fix)
  - **Property 2: Preservation** - Data Processing Logic
  - **IMPORTANT**: Follow observation-first methodology
  - Observe behavior on UNFIXED code for non-buggy inputs (normal data processing scenarios)
  - Write property-based tests capturing observed behavior patterns from Preservation Requirements:
    - Normal tick data reception and yield mechanism
    - Exchange filter logic for filtering non-matching exchanges
    - rtVolume and rtTradeVolume parsing logic
    - Duplicate tick detection (same timestamp) and skipping
    - Contract qualification flow
    - Error logging to logger and `_record_error()`
  - Property-based testing generates many test cases for stronger guarantees
  - Run tests on UNFIXED code
  - **EXPECTED OUTCOME**: Tests PASS (this confirms baseline behavior to preserve)
  - Mark task complete when tests are written, run, and passing on unfixed code
  - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6_

- [x] 3. Fix for infinite loop in req_tick_by_tick_data()

  - [x] 3.1 Add timeout and max_ticks parameters
    - Add `timeout: float = 60.0` parameter (default 60 seconds)
    - Add `max_ticks: Optional[int] = None` parameter (optional)
    - _Bug_Condition: isBugCondition(input) where input.method_name == 'req_tick_by_tick_data' AND (input.has_infinite_loop == True OR input.checks_connection_before_loop == False OR input.has_timeout_mechanism == False OR input.has_resource_cleanup == False)_
    - _Expected_Behavior: Function SHALL automatically terminate after timeout, OR when max_ticks is reached, OR when connection is lost, AND SHALL cancel subscription_
    - _Preservation: All data processing, filtering, parsing, and error logging functionality must remain unchanged_
    - _Requirements: 2.1, 2.5_

  - [x] 3.2 Add connection state check before loop
    - Before entering loop, call `self.isConnected()` to check connection state
    - If not connected, log error and return immediately
    - Log message: "IBKR Gateway not connected, cannot start tick-by-tick stream"
    - _Requirements: 2.2_

  - [x] 3.3 Implement loop exit conditions
    - Replace `while True` with `while self.isConnected()`
    - Add timeout check: `time.time() - start_time < timeout`
    - Add tick count check: `tick_count < max_ticks` (if max_ticks is specified)
    - Initialize `start_time = time.time()` before loop
    - Initialize `tick_count = 0` before loop
    - Increment `tick_count` for each received tick
    - _Requirements: 2.1, 2.3, 2.4, 2.5_

  - [x] 3.4 Add try...finally for resource cleanup
    - Wrap loop with `try...finally` block
    - In `finally` block, call `self.cancelTickByTickData(req_id)` to cancel subscription
    - Ensure subscription is cancelled in all cases (normal exit, timeout, exception)
    - _Requirements: 2.6_

  - [x] 3.5 Add exit logging
    - When timeout occurs, log: "Tick-by-tick stream timed out after {timeout} seconds"
    - When max_ticks reached, log: "Reached max_ticks limit: {max_ticks}"
    - When connection lost, log: "Connection lost during tick-by-tick stream"
    - _Requirements: 2.1, 2.3, 2.4, 2.5_

  - [x] 3.6 Verify bug condition exploration test now passes
    - **Property 1: Expected Behavior** - Timeout and Connection Control
    - **IMPORTANT**: Re-run the SAME test from task 1 - do NOT write a new test
    - The test from task 1 encodes the expected behavior
    - When this test passes, it confirms the expected behavior is satisfied
    - Run bug condition exploration test from step 1
    - **EXPECTED OUTCOME**: Test PASSES (confirms bug is fixed)
    - Verify function terminates after timeout
    - Verify function returns immediately when not connected
    - Verify subscription is cancelled in all cases
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6_

  - [x] 3.7 Verify preservation tests still pass
    - **Property 2: Preservation** - Data Processing Logic
    - **IMPORTANT**: Re-run the SAME tests from task 2 - do NOT write new tests
    - Run preservation property tests from step 2
    - **EXPECTED OUTCOME**: Tests PASS (confirms no regressions)
    - Confirm all tests still pass after fix (no regressions)
    - Verify data reception, filtering, parsing, duplicate detection, qualification, and error logging all work as before
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6_

- [x] 4. Checkpoint - Ensure all tests pass
  - Run all bug condition tests - should PASS
  - Run all preservation tests - should PASS
  - Verify no regressions in existing functionality
  - Ensure all tests pass, ask the user if questions arise
