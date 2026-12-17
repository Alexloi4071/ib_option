# Implementation Plan

- [x] 1. Write bug condition exploration test
  - **Property 1: Bug Condition** - IBKR Gateway 成功連接
  - **CRITICAL**: This test MUST FAIL on unfixed code - failure confirms the bug exists
  - **DO NOT attempt to fix the test or the code when it fails**
  - **NOTE**: This test encodes the expected behavior - it will validate the fix when it passes after implementation
  - **GOAL**: Surface counterexamples that demonstrate the bug exists
  - **Scoped PBT Approach**: For deterministic bugs, scope the property to the concrete failing case(s) to ensure reproducibility
  - Test that when `IBKR_ENABLED=True`, `ib_insync` is installed, and IBKR Gateway is running on configured port, system successfully connects to IBKR Gateway
  - The test assertions should verify: connection_status == 'connected', displayed_status contains '✓ IBKR Gateway (port XXXX)', data_source_priority[0] == 'IBKR'
  - Run test on UNFIXED code with scenarios: ib_insync not installed, port mismatch, Gateway not running, correct configuration
  - **EXPECTED OUTCOME**: Test FAILS (this is correct - it proves the bug exists)
  - Document counterexamples found: system shows '✗ IBKR (Not enabled)' even when IBKR_ENABLED=True, unclear error messages, IBKR_AVAILABLE=False
  - Mark task complete when test is written, run, and failure is documented
  - _Requirements: 2.1, 2.2, 2.5_

- [x] 2. Write preservation property tests (BEFORE implementing fix)
  - **Property 2: Preservation** - 降級行為保持不變
  - **IMPORTANT**: Follow observation-first methodology
  - Observe behavior on UNFIXED code for non-buggy inputs: IBKR_ENABLED=False, Gateway not running
  - Write property-based tests capturing observed behavior patterns:
    - When IBKR_ENABLED=False, system skips IBKR connection and uses Yahoo Finance
    - When Gateway not running, system auto-degrades to Yahoo Finance without crashing
    - Yahoo Finance data fetching (stock info, options chain, historical data) works correctly
    - Report generation includes API status information in consistent format
    - User-configured port values are correctly used
  - Property-based testing generates many test cases for stronger guarantees
  - Run tests on UNFIXED code
  - **EXPECTED OUTCOME**: Tests PASS (this confirms baseline behavior to preserve)
  - Mark task complete when tests are written, run, and passing on unfixed code
  - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5_

- [ ] 3. Fix for IBKR Gateway 連接問題

  - [x] 3.1 實現動態 Client ID 分配 (data_layer/ibkr_client.py)
    - 在 `connect` 方法中實現 Client ID 衝突檢測和自動重試邏輯
    - 當連接失敗且錯誤信息包含 "clientId already in use" 時，自動嘗試下一個 Client ID
    - Client ID 範圍：1-9999（最多嘗試 10 個不同的 ID）
    - 成功連接後記錄實際使用的 Client ID
    - 在日誌中顯示 Client ID 切換信息（例如："Client ID 1 已被佔用，嘗試 Client ID 2"）
    - _Bug_Condition: clientId already in use error_
    - _Expected_Behavior: Automatically try alternative Client IDs and connect successfully_
    - _Preservation: Connection with available Client ID must work identically_
    - _Requirements: 2.1, 2.2, 2.3_

  - [x] 3.2 改進 IBKR 初始化日誌和錯誤信息 (data_layer/data_fetcher.py)
    - 在 `_initialize_clients` 方法（第 496-530 行）中添加詳細日誌
    - 記錄 IBKR_AVAILABLE 的值和原因（導入成功/失敗）
    - 記錄 settings.IBKR_ENABLED 的值
    - 記錄連接嘗試的詳細信息（主機、端口、client_id）
    - 記錄實際使用的 Client ID（如果與配置不同）
    - 在異常處理（第 524-527 行）中提供具體錯誤信息和可操作建議
    - 修復 client_status['ibkr'] 記錄，區分四種狀態：未啟用、導入失敗、連接失敗、Client ID 衝突
    - _Bug_Condition: isBugCondition(system_state) where IBKR_ENABLED=True AND gateway_running=True AND connection fails_
    - _Expected_Behavior: System connects successfully OR provides clear error message with actionable suggestions_
    - _Preservation: IBKR_ENABLED=False and Gateway not running scenarios must behave identically_
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 3.1, 3.2_

  - [x] 3.3 改進 IBKR 連接錯誤日誌 (data_layer/ibkr_client.py)
    - 在 `connect` 方法（第 318-327 行）的異常處理中記錄詳細錯誤信息
    - 記錄異常類型和完整錯誤消息
    - 檢查常見問題（端口未監聽、認證失敗、超時、Client ID 衝突）並提供診斷建議
    - 在連接前驗證端口配置是否在有效範圍內（4001, 4002, 7496, 7497）
    - 如果端口不在常見範圍內，發出警告
    - _Bug_Condition: Connection fails but error message is unclear_
    - _Expected_Behavior: Clear error message with specific cause and suggested solution_
    - _Preservation: Connection success scenarios must behave identically_
    - _Requirements: 2.2, 2.3, 2.4_

  - [x] 3.4 統一默認端口配置 (test_api_connections.py)
    - 將 `test_ibkr` 函數（第 310 行）的默認端口從 7497 改為 4002
    - 或從 settings.py 讀取默認值以確保一致性
    - 改進測試輸出（第 302-304 行），區分 "未啟用"、"導入失敗" 和 "Client ID 衝突"
    - 嘗試導入 ib_insync，如果失敗則顯示 "ib_insync 未安裝"
    - 如果導入成功但 IBKR_ENABLED=False，則顯示 "IBKR 未啟用"
    - 如果連接失敗且是 Client ID 衝突，顯示實際使用的 Client ID
    - _Bug_Condition: Port mismatch between different files_
    - _Expected_Behavior: Consistent default port across all files_
    - _Preservation: Test behavior for IBKR_ENABLED=False must remain unchanged_
    - _Requirements: 2.1, 2.4, 3.5_

  - [x] 3.5 添加端口和 Client ID 驗證 (config/settings.py)
    - 在 `validate_config` 方法（第 145-148 行）的 IBKR 配置檢查中添加端口範圍驗證
    - 檢查 IBKR_PORT_PAPER 和 IBKR_PORT_LIVE 是否在有效範圍內
    - 如果端口不在常見範圍內（4001, 4002, 7496, 7497），添加警告
    - 添加 IBKR_CLIENT_ID 驗證，確保在有效範圍內（1-9999）
    - 如果 Client ID 超出範圍，添加錯誤；如果為 0，添加警告
    - _Bug_Condition: Invalid port or Client ID configuration not detected_
    - _Expected_Behavior: Port and Client ID validation with warnings for unusual values_
    - _Preservation: Valid configurations must work identically_
    - _Requirements: 2.4, 3.5_

  - [x] 3.6 Verify bug condition exploration test now passes
    - **Property 1: Expected Behavior** - IBKR Gateway 成功連接
    - **IMPORTANT**: Re-run the SAME test from task 1 - do NOT write a new test
    - The test from task 1 encodes the expected behavior
    - When this test passes, it confirms the expected behavior is satisfied
    - Run bug condition exploration test from step 1
    - **EXPECTED OUTCOME**: Test PASSES (confirms bug is fixed)
    - Verify: system connects to IBKR Gateway when IBKR_ENABLED=True and Gateway is running
    - Verify: system automatically handles Client ID conflicts by trying alternative IDs
    - Verify: clear error messages when connection fails (ib_insync not installed, port mismatch, Gateway not running)
    - Verify: displayed status correctly shows '✓ IBKR Gateway (port XXXX, client_id YY)' or specific error
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5_

  - [x] 3.7 Verify preservation tests still pass
    - **Property 2: Preservation** - 降級行為保持不變
    - **IMPORTANT**: Re-run the SAME tests from task 2 - do NOT write new tests
    - Run preservation property tests from step 2
    - **EXPECTED OUTCOME**: Tests PASS (confirms no regressions)
    - Verify: IBKR_ENABLED=False behavior unchanged
    - Verify: Gateway not running degradation behavior unchanged
    - Verify: Yahoo Finance functionality unchanged
    - Verify: Report generation format unchanged
    - Verify: Port configuration handling unchanged
    - Confirm all tests still pass after fix (no regressions)

- [x] 4. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.
