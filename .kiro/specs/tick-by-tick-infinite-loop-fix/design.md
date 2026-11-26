# Tick-by-Tick Infinite Loop Fix Design

## Overview

此 bugfix 修復 IBKR tick-by-tick 數據流實現中的無限循環問題。當前的 `req_tick_by_tick_data()` 方法使用無條件的 `while True` 循環，導致程序無法正常退出，且在連接失敗時仍會進入數據流循環。修復策略包括：引入超時機制（預設 60 秒）、添加可選的 tick 數量限制、在循環前後檢查連接狀態、以及使用 `try...finally` 確保資源釋放。

## Glossary

- **Bug_Condition (C)**: 觸發 bug 的條件 - 當 `req_tick_by_tick_data()` 被調用時，系統進入無限循環且無法自動退出
- **Property (P)**: 期望的行為 - 數據流應在超時、達到 tick 限制、或連接失敗時自動終止並釋放資源
- **Preservation**: 現有的數據接收、過濾、解析邏輯必須保持不變
- **req_tick_by_tick_data()**: `IBDataStream` 類中的方法，用於請求並接收 tick-by-tick 數據流
- **timeout**: 新增參數，指定數據流的最大運行時間（秒），預設為 60 秒
- **max_ticks**: 新增可選參數，限制接收的 tick 數量
- **isConnected()**: IB API 方法，檢查與 IBKR Gateway 的連接狀態

## Bug Details

### Bug Condition

此 bug 在以下情況下發生：當 `req_tick_by_tick_data()` 被調用時，無論連接狀態如何，系統都會進入無條件的 `while True` 循環。該循環沒有退出條件，導致程序無法正常終止，且在連接失敗時仍會持續運行。

**Formal Specification:**
```
FUNCTION isBugCondition(input)
  INPUT: input of type FunctionCall with method_name and connection_state
  OUTPUT: boolean
  
  RETURN input.method_name == 'req_tick_by_tick_data'
         AND (input.has_infinite_loop == True
              OR input.checks_connection_before_loop == False
              OR input.has_timeout_mechanism == False
              OR input.has_resource_cleanup == False)
END FUNCTION
```

### Examples

- **Example 1**: 調用 `req_tick_by_tick_data(contract, tick_type="Last")` 且 IBKR Gateway 正常運行
  - **Expected**: 接收數據 60 秒後自動退出並取消訂閱
  - **Actual**: 進入無限循環，永不退出

- **Example 2**: 調用 `req_tick_by_tick_data(contract, tick_type="Last")` 但 IBKR Gateway 未運行
  - **Expected**: 檢測到連接失敗，記錄錯誤並立即返回
  - **Actual**: 仍然進入 `while True` 循環，持續嘗試讀取數據

- **Example 3**: 調用 `req_tick_by_tick_data(contract, tick_type="Last", max_ticks=100)`
  - **Expected**: 接收 100 個 tick 後自動退出
  - **Actual**: 沒有 `max_ticks` 參數，無法限制 tick 數量

- **Edge Case**: 連接在數據流過程中斷開
  - **Expected**: 檢測到連接狀態變化，優雅地退出循環並取消訂閱
  - **Actual**: 循環繼續運行，沒有檢測連接狀態

## Expected Behavior

### Preservation Requirements

**Unchanged Behaviors:**
- 正常的 tick 數據接收和 yield 機制必須繼續工作
- exchange_filter 的過濾邏輯必須保持不變
- rtVolume 和 rtTradeVolume 的解析邏輯必須保持不變
- 重複 tick 的跳過邏輯必須保持不變
- contract qualify 的流程必須保持不變
- 錯誤記錄機制（logger 和 `_record_error()`）必須保持不變

**Scope:**
所有不涉及循環控制、超時檢查、連接狀態檢查、資源清理的輸入都應完全不受此修復影響。這包括：
- 正常的 tick 數據處理流程
- exchange 過濾邏輯
- tick_tags 解析邏輯
- 重複檢測邏輯
- contract qualification 流程
- 錯誤處理和記錄

## Hypothesized Root Cause

基於 bug 描述，最可能的問題是：

1. **無條件循環**: 使用 `while True` 沒有任何退出條件，導致程序無法自動終止
   - 缺少超時機制
   - 缺少 tick 數量限制
   - 缺少連接狀態檢查

2. **缺少連接狀態檢查**: 在進入循環前沒有驗證連接是否成功
   - 即使 IBKR Gateway 未運行，仍會進入循環
   - 循環中沒有定期檢查連接狀態

3. **資源洩漏**: 沒有使用 `try...finally` 確保取消訂閱
   - 當異常發生時，可能無法取消訂閱
   - 資源無法正確釋放

4. **缺少參數化控制**: 沒有提供 timeout 和 max_ticks 參數
   - 用戶無法控制數據流的運行時間
   - 用戶無法限制接收的 tick 數量

## Correctness Properties

Property 1: Bug Condition - Timeout and Connection Control

_For any_ call to `req_tick_by_tick_data()` where the bug condition holds (infinite loop without exit conditions), the fixed function SHALL automatically terminate after the specified timeout (default 60 seconds), OR when max_ticks is reached, OR when connection is lost, AND SHALL cancel the subscription to release resources.

**Validates: Requirements 2.1, 2.2, 2.3, 2.4, 2.5, 2.6**

Property 2: Preservation - Data Processing Logic

_For any_ tick data received during normal operation where the bug condition does NOT hold (data processing, filtering, parsing), the fixed function SHALL produce exactly the same behavior as the original function, preserving all existing data handling, filtering, parsing, and error logging functionality.

**Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.5, 3.6**

## Fix Implementation

### Changes Required

假設我們的根本原因分析正確：

**File**: `ib_data_stream.py` (或包含 `req_tick_by_tick_data()` 的文件)

**Function**: `req_tick_by_tick_data()`

**Specific Changes**:
1. **添加新參數**:
   - 添加 `timeout: float = 60.0` 參數（預設 60 秒）
   - 添加 `max_ticks: Optional[int] = None` 參數（可選）

2. **連接狀態檢查（循環前）**:
   - 在進入循環前調用 `self.isConnected()` 檢查連接狀態
   - 如果未連接，記錄錯誤並立即返回

3. **循環條件改進**:
   - 將 `while True` 改為 `while self.isConnected()`
   - 添加超時檢查：`time.time() - start_time < timeout`
   - 添加 tick 計數檢查：`tick_count < max_ticks` (如果指定了 max_ticks)

4. **資源清理保證**:
   - 使用 `try...finally` 包裹循環
   - 在 `finally` 區塊中調用 `self.cancelTickByTickData(req_id)` 取消訂閱

5. **超時和退出日誌**:
   - 當超時時記錄 "Tick-by-tick stream timed out after {timeout} seconds"
   - 當達到 max_ticks 時記錄 "Reached max_ticks limit: {max_ticks}"
   - 當連接斷開時記錄 "Connection lost during tick-by-tick stream"

## Testing Strategy

### Validation Approach

測試策略採用兩階段方法：首先在未修復的代碼上展示 bug 的反例，然後驗證修復後的代碼能正確工作並保持現有行為。

### Exploratory Bug Condition Checking

**Goal**: 在實施修復前，在未修復的代碼上展示 bug 的反例。確認或反駁根本原因分析。如果反駁，需要重新假設。

**Test Plan**: 編寫測試模擬各種場景（正常連接、連接失敗、長時間運行），並在未修復的代碼上運行這些測試以觀察失敗並理解根本原因。

**Test Cases**:
1. **Infinite Loop Test**: 調用 `req_tick_by_tick_data()` 並等待 5 秒，驗證函數不會自動退出（在未修復代碼上會掛起）
2. **No Connection Test**: 在 IBKR Gateway 未運行時調用函數，驗證是否進入無限循環（在未修復代碼上會進入循環）
3. **No Timeout Test**: 調用函數並驗證沒有超時機制（在未修復代碼上會永遠運行）
4. **Resource Leak Test**: 模擬異常並驗證訂閱是否被取消（在未修復代碼上可能洩漏資源）

**Expected Counterexamples**:
- 函數進入無限循環，永不退出
- 即使連接失敗，仍然進入循環
- 沒有超時機制，無法自動終止
- 異常發生時可能無法取消訂閱

### Fix Checking

**Goal**: 驗證對於所有滿足 bug 條件的輸入，修復後的函數產生期望的行為。

**Pseudocode:**
```
FOR ALL input WHERE isBugCondition(input) DO
  result := req_tick_by_tick_data_fixed(input)
  ASSERT result.terminated_correctly == True
  ASSERT result.subscription_cancelled == True
  ASSERT (result.reason IN ['timeout', 'max_ticks_reached', 'connection_lost'])
END FOR
```

### Preservation Checking

**Goal**: 驗證對於所有不滿足 bug 條件的輸入，修復後的函數產生與原始函數相同的結果。

**Pseudocode:**
```
FOR ALL input WHERE NOT isBugCondition(input) DO
  ASSERT req_tick_by_tick_data_original(input) = req_tick_by_tick_data_fixed(input)
END FOR
```

**Testing Approach**: 建議使用 property-based testing 進行 preservation checking，因為：
- 它自動生成許多測試案例覆蓋輸入域
- 它能捕獲手動單元測試可能遺漏的邊緣案例
- 它提供強有力的保證，確保所有非 bug 輸入的行為保持不變

**Test Plan**: 首先在未修復的代碼上觀察正常數據處理行為，然後編寫 property-based tests 捕獲該行為。

**Test Cases**:
1. **Data Reception Preservation**: 驗證正常的 tick 數據接收和 yield 機制在修復後繼續工作
2. **Exchange Filter Preservation**: 驗證 exchange_filter 的過濾邏輯在修復後保持不變
3. **Parsing Logic Preservation**: 驗證 rtVolume 和 tick_tags 解析邏輯在修復後保持不變
4. **Duplicate Detection Preservation**: 驗證重複 tick 的跳過邏輯在修復後保持不變

### Unit Tests

- 測試 timeout 參數是否正確終止數據流
- 測試 max_ticks 參數是否正確限制 tick 數量
- 測試連接失敗時是否立即返回
- 測試連接在數據流過程中斷開時是否優雅退出
- 測試資源清理（取消訂閱）是否在所有情況下執行
- 測試邊緣案例（timeout=0, max_ticks=1, 連接立即斷開）

### Property-Based Tests

- 生成隨機的 timeout 值，驗證數據流在指定時間後終止
- 生成隨機的 max_ticks 值，驗證接收到指定數量的 tick 後終止
- 生成隨機的 tick 數據，驗證數據處理邏輯保持不變
- 生成隨機的 exchange_filter 配置，驗證過濾邏輯保持不變
- 測試在各種場景下資源清理都能正確執行

### Integration Tests

- 測試完整的數據流流程，包括連接、接收數據、超時、取消訂閱
- 測試在真實 IBKR Gateway 環境下的行為
- 測試多次調用 `req_tick_by_tick_data()` 的資源管理
- 測試與其他 IB API 方法的交互是否正常
