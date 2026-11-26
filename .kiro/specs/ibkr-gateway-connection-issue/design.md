# IBKR Gateway 連接問題 Bugfix Design

## Overview

此 bug 導致系統無法連接到 IBKR Gateway，即使 `.env` 文件中已設置 `IBKR_ENABLED=True` 且 Gateway 正在運行。系統錯誤地顯示 `✗ IBKR (Not enabled)` 並降級到 Yahoo Finance，導致用戶無法使用已訂閱的 OPRA 實時期權數據。

修復策略包括：
1. 診斷 `ib_insync` 導入失敗或連接失敗的根本原因
2. 改進連接錯誤日誌，明確區分 "未啟用"、"導入失敗"、"連接失敗" 三種狀態
3. 確保連接失敗時給出可操作的錯誤信息
4. 驗證環境變量正確讀取和端口配置正確應用

## Glossary

- **Bug_Condition (C)**: 當 `IBKR_ENABLED=True` 且 IBKR Gateway 正在運行時，系統無法成功連接
- **Property (P)**: 系統應成功連接到 IBKR Gateway 並顯示連接狀態，或在失敗時提供明確的錯誤信息
- **Preservation**: 當 `IBKR_ENABLED=False` 或 Gateway 未運行時，系統應繼續使用 Yahoo Finance 降級方案
- **IBKR_AVAILABLE**: 全局變量，指示 `ib_insync` 模塊是否成功導入（`data_layer/data_fetcher.py` 第 80-84 行）
- **IB_INSYNC_AVAILABLE**: 模塊級變量，指示 `ib_insync` 是否可用（`data_layer/ibkr_client.py` 第 127-130 行）
- **use_ibkr**: DataFetcher 實例變量，計算為 `settings.IBKR_ENABLED and IBKR_AVAILABLE`（第 467 行）
- **IBKR Gateway**: Interactive Brokers 的交易網關，默認端口 4002 (paper) 或 4001 (live)

## Bug Details

### Bug Condition

此 bug 在以下條件下發生：用戶已在 `.env` 文件中設置 `IBKR_ENABLED=True`，IBKR Gateway 正在運行並監聽配置的端口（例如 4002），但系統仍然顯示 `✗ IBKR (Not enabled)` 並使用 Yahoo Finance 作為主要數據源。

**Formal Specification:**
```
FUNCTION isBugCondition(system_state)
  INPUT: system_state of type SystemState
  OUTPUT: boolean
  
  RETURN system_state.env_IBKR_ENABLED == True
         AND system_state.gateway_running == True
         AND system_state.gateway_port_listening IN [4001, 4002, 7496, 7497]
         AND (system_state.ibkr_connection_status == 'not_enabled' 
              OR system_state.ibkr_connection_status == 'failed_silently')
         AND system_state.data_source_used == 'Yahoo Finance'
END FUNCTION
```

### Examples

- **Example 1**: `.env` 設置 `IBKR_ENABLED=True`，Gateway 在端口 4002 運行，但測試顯示 `✗ IBKR (Not enabled)`，系統使用 Yahoo Finance
- **Example 2**: `.env` 設置 `IBKR_ENABLED=True`，`ib_insync` 未安裝，系統顯示 `✗ IBKR (Not enabled)` 但沒有說明是導入失敗
- **Example 3**: `.env` 設置 `IBKR_ENABLED=True`，Gateway 運行但端口配置錯誤（例如 `.env` 中是 7497 但 Gateway 使用 4002），連接失敗但錯誤信息不明確
- **Edge Case**: `.env` 設置 `IBKR_ENABLED=True`，Gateway 運行，連接成功但 `_test_connection()` 返回 False，系統誤報為未連接

## Expected Behavior

### Preservation Requirements

**Unchanged Behaviors:**
- 當 `IBKR_ENABLED=False` 時，系統必須跳過 IBKR 連接並直接使用 Yahoo Finance
- 當 IBKR 連接失敗時，系統必須自動降級到 Yahoo Finance 並繼續正常運行（不崩潰）
- Yahoo Finance 數據獲取功能（股票信息、期權鏈、歷史數據）必須保持不變
- 報告生成中的 API 狀態信息格式必須保持一致
- 用戶配置的端口值（`IBKR_PORT_PAPER`、`IBKR_PORT_LIVE`）必須被正確使用

**Scope:**
所有不涉及 `IBKR_ENABLED=True` 且 Gateway 正在運行的情況都應完全不受影響。這包括：
- `IBKR_ENABLED=False` 的配置
- Gateway 未運行時的降級行為
- 其他 API 客戶端的初始化和使用（Yahoo Finance、Finnhub、FRED 等）
- 報告生成和數據處理邏輯

## Hypothesized Root Cause

基於代碼分析和用戶報告的錯誤信息 `Peer closed connection. clientId 1 already in use?`，最可能的問題是：

1. **Client ID 衝突（主要原因）**: `.env` 文件中設置 `IBKR_CLIENT_ID=1`，但這個 ID 已經被另一個連接佔用
   - 可能原因：之前的連接沒有正確斷開，或者有其他程序使用相同的 Client ID
   - 結果：IBKR Gateway 拒絕連接，返回 "clientId already in use" 錯誤
   - 解決方案：實現動態 Client ID 分配，當配置的 ID 被佔用時自動嘗試其他 ID（範圍 1-9999）

2. **ib_insync 導入失敗**: `data_layer/ibkr_client.py` 第 127 行嘗試導入 `ib_insync`，如果失敗會設置 `IB_INSYNC_AVAILABLE = False`，導致 `data_layer/data_fetcher.py` 第 80 行的導入也失敗，設置 `IBKR_AVAILABLE = False`
   - 可能原因：`ib_insync` 未安裝或版本不兼容
   - 結果：`use_ibkr = settings.IBKR_ENABLED and IBKR_AVAILABLE` 計算為 False

3. **端口配置不匹配**: `data_layer/ibkr_client.py` 第 217 行讀取環境變量 `IBKR_PORT_PAPER`，默認值為 4002，但 `test_api_connections.py` 第 310 行使用默認值 7497
   - 可能原因：不同文件使用不同的默認端口值
   - 結果：連接到錯誤的端口導致連接失敗

4. **連接失敗但錯誤信息不明確**: `data_layer/data_fetcher.py` 第 520-527 行捕獲連接異常，但只記錄警告日誌，沒有向用戶顯示明確的錯誤信息
   - 可能原因：異常被捕獲後系統繼續運行，用戶看到的是 "Not enabled" 而不是 "Connection failed"
   - 結果：用戶無法區分配置問題和連接問題

5. **狀態報告邏輯錯誤**: `test_api_connections.py` 或報告生成邏輯可能沒有正確檢查 `IBKR_AVAILABLE` 和連接狀態，導致顯示 "Not enabled" 而不是實際的連接狀態
   - 可能原因：狀態檢查邏輯只檢查 `use_ibkr` 而不檢查 `IBKR_AVAILABLE` 和連接錯誤
   - 結果：即使配置正確，也顯示為 "Not enabled"

## Correctness Properties

Property 1: Bug Condition - IBKR Gateway 成功連接

_For any_ 系統狀態，當 `.env` 文件中設置 `IBKR_ENABLED=True`、`ib_insync` 已安裝、IBKR Gateway 正在運行並監聽配置的端口時，修復後的系統 SHALL 成功連接到 IBKR Gateway，顯示 `✓ IBKR Gateway (port XXXX)` 狀態，並使用 IBKR 作為期權數據的主要來源。

**Validates: Requirements 2.1, 2.2, 2.5**

Property 2: Preservation - 降級行為保持不變

_For any_ 系統狀態，當 `IBKR_ENABLED=False` 或 IBKR Gateway 未運行時，修復後的系統 SHALL 產生與原始系統完全相同的行為，自動降級到 Yahoo Finance 並繼續正常運行，保持所有現有的數據獲取和報告生成功能。

**Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.5**

Property 3: Error Reporting - 明確的錯誤信息

_For any_ 連接失敗情況（`ib_insync` 未安裝、端口錯誤、Gateway 未運行、認證失敗），修復後的系統 SHALL 顯示明確的錯誤信息，說明失敗的具體原因和建議的解決方案，使用戶能夠快速診斷和修復問題。

**Validates: Requirements 2.3, 2.4**

## Fix Implementation

### Changes Required

假設我們的根本原因分析正確，需要進行以下修改：

**File**: `data_layer/ibkr_client.py`

**Function**: `connect`

**Specific Changes**:
1. **實現動態 Client ID 分配**: 在連接失敗時檢測 "clientId already in use" 錯誤，自動嘗試其他 Client ID
   - Client ID 有效範圍：1-9999（IBKR 支持 0-32767，但建議使用較小範圍）
   - 策略：從配置的 client_id 開始，如果失敗則嘗試 client_id+1, client_id+2, ... 直到找到可用的 ID
   - 最多嘗試 10 個不同的 Client ID，避免無限循環
   - 成功連接後記錄使用的 Client ID，並在日誌中顯示

2. **改進連接錯誤日誌**: 在第 318-327 行的異常處理中，記錄更詳細的錯誤信息
   - 記錄異常類型和完整的錯誤消息
   - 檢查常見問題（端口未監聽、認證失敗、超時、Client ID 衝突）
   - 提供診斷建議

3. **驗證端口配置**: 在連接前驗證端口配置是否合理
   - 檢查端口是否在有效範圍內（4001, 4002, 7496, 7497）
   - 如果端口不在常見範圍內，發出警告

**File**: `data_layer/data_fetcher.py`

**Function**: `_initialize_clients`

**Specific Changes**:
4. **改進 IBKR 初始化日誌**: 在第 496-530 行的 IBKR 初始化邏輯中，添加更詳細的日誌
   - 記錄 `IBKR_AVAILABLE` 的值和原因（導入成功/失敗）
   - 記錄 `settings.IBKR_ENABLED` 的值
   - 記錄連接嘗試的詳細信息（主機、端口、client_id）
   - 記錄實際使用的 Client ID（如果與配置不同）
   - 區分 "未啟用"、"導入失敗"、"連接失敗"、"Client ID 衝突" 四種狀態

5. **改進錯誤信息**: 在第 524-527 行的異常處理中，提供更具體的錯誤信息
   - 檢查異常類型（ImportError、ConnectionRefusedError、TimeoutError、Client ID 衝突等）
   - 根據異常類型提供可操作的建議（例如："請安裝 ib_insync"、"請檢查 Gateway 是否運行"、"請檢查端口配置"、"Client ID 已被佔用，已自動切換到 ID X"）

6. **修復 client_status 記錄**: 確保 `self.client_status['ibkr']` 正確記錄所有狀態
   - `{'available': False, 'error': 'Not enabled'}` - 當 `IBKR_ENABLED=False`
   - `{'available': False, 'error': 'Import failed: ib_insync not installed'}` - 當導入失敗
   - `{'available': False, 'error': 'Connection failed: [具體原因]'}` - 當連接失敗
   - `{'available': True, 'error': None, 'client_id': X}` - 當連接成功，記錄實際使用的 Client ID

**File**: `test_api_connections.py`

**Function**: `test_ibkr`

**Specific Changes**:
7. **統一默認端口**: 將第 310 行的默認端口從 7497 改為 4002，與 `ibkr_client.py` 保持一致
   - 或者從 `settings.py` 讀取默認值以確保一致性

8. **改進測試輸出**: 在第 302-304 行，區分 "未啟用"、"導入失敗" 和 "Client ID 衝突"
   - 嘗試導入 `ib_insync`，如果失敗則顯示 "ib_insync 未安裝"
   - 如果導入成功但 `IBKR_ENABLED=False`，則顯示 "IBKR 未啟用"
   - 如果連接失敗且是 Client ID 衝突，顯示實際使用的 Client ID

**File**: `config/settings.py`

**Function**: `validate_config`

**Specific Changes**:
9. **添加端口驗證**: 在第 145-148 行的 IBKR 配置檢查中，添加端口範圍驗證
   - 檢查 `IBKR_PORT_PAPER` 和 `IBKR_PORT_LIVE` 是否在有效範圍內
   - 如果端口不在常見範圍內（4001, 4002, 7496, 7497），添加警告

10. **添加 Client ID 驗證**: 驗證 `IBKR_CLIENT_ID` 是否在有效範圍內（1-9999）
   - 如果 Client ID 超出範圍，添加錯誤
   - 如果 Client ID 為 0，添加警告（0 是有效的但不推薦）

## Testing Strategy

### Validation Approach

測試策略分為兩個階段：首先在未修復的代碼上運行探索性測試以確認 bug 並理解根本原因，然後在修復後驗證連接成功和保持降級行為不變。

### Exploratory Bug Condition Checking

**Goal**: 在實施修復前，在未修復的代碼上運行測試以確認 bug 並識別根本原因。如果測試結果與假設不符，需要重新分析。

**Test Plan**: 創建測試腳本，模擬不同的系統狀態（`ib_insync` 已安裝/未安裝、Gateway 運行/未運行、端口配置正確/錯誤），並記錄系統的實際行為和錯誤信息。在未修復的代碼上運行這些測試。

**Test Cases**:
1. **Test Case 1: ib_insync 未安裝**: 在虛擬環境中卸載 `ib_insync`，設置 `IBKR_ENABLED=True`，運行系統（將在未修復代碼上失敗，應顯示導入錯誤）
2. **Test Case 2: 端口配置錯誤**: 設置 `IBKR_ENABLED=True`，Gateway 在端口 4002 運行，但 `.env` 設置 `IBKR_PORT_PAPER=7497`（將在未修復代碼上失敗，應顯示連接錯誤）
3. **Test Case 3: Gateway 未運行**: 設置 `IBKR_ENABLED=True`，確保 Gateway 未運行（將在未修復代碼上失敗，應顯示連接錯誤）
4. **Test Case 4: 正確配置**: 設置 `IBKR_ENABLED=True`，`ib_insync` 已安裝，Gateway 在正確端口運行（可能在未修復代碼上失敗，取決於實際 bug）

**Expected Counterexamples**:
- 系統顯示 `✗ IBKR (Not enabled)` 即使 `IBKR_ENABLED=True`
- 錯誤日誌不明確，無法區分導入失敗和連接失敗
- 可能的根本原因：`IBKR_AVAILABLE` 為 False（導入失敗）、連接邏輯錯誤、狀態報告邏輯錯誤

### Fix Checking

**Goal**: 驗證對於所有 bug 條件成立的輸入，修復後的系統產生預期行為。

**Pseudocode:**
```
FOR ALL system_state WHERE isBugCondition(system_state) DO
  result := initialize_ibkr_connection_fixed(system_state)
  ASSERT result.connection_status == 'connected'
  ASSERT result.displayed_status == '✓ IBKR Gateway (port XXXX)'
  ASSERT result.data_source_priority[0] == 'IBKR'
END FOR
```

**Test Cases**:
1. **正確配置測試**: `IBKR_ENABLED=True`，`ib_insync` 已安裝，Gateway 在端口 4002 運行 → 應成功連接並顯示 `✓ IBKR Gateway (port 4002)`
2. **Paper Trading 端口測試**: `IBKR_ENABLED=True`，`IBKR_USE_PAPER=True`，Gateway 在端口 4002 運行 → 應連接到端口 4002
3. **Live Trading 端口測試**: `IBKR_ENABLED=True`，`IBKR_USE_PAPER=False`，Gateway 在端口 4001 運行 → 應連接到端口 4001
4. **錯誤信息測試**: `IBKR_ENABLED=True`，Gateway 未運行 → 應顯示明確的錯誤信息（例如："Connection refused: IBKR Gateway 未運行在端口 4002"）

### Preservation Checking

**Goal**: 驗證對於所有 bug 條件不成立的輸入，修復後的系統產生與原始系統相同的結果。

**Pseudocode:**
```
FOR ALL system_state WHERE NOT isBugCondition(system_state) DO
  ASSERT initialize_ibkr_connection_original(system_state) = initialize_ibkr_connection_fixed(system_state)
END FOR
```

**Testing Approach**: 使用 property-based testing 生成各種非 bug 條件的系統狀態，驗證修復前後行為一致。這確保我們沒有破壞現有的降級邏輯。

**Test Plan**: 首先在未修復的代碼上觀察降級行為（`IBKR_ENABLED=False` 或 Gateway 未運行時使用 Yahoo Finance），然後編寫 property-based tests 捕獲這些行為，確保修復後保持不變。

**Test Cases**:
1. **IBKR 未啟用測試**: 在未修復代碼上觀察 `IBKR_ENABLED=False` 時的行為，然後驗證修復後行為相同（跳過 IBKR，使用 Yahoo Finance）
2. **Gateway 未運行降級測試**: 在未修復代碼上觀察 Gateway 未運行時的降級行為，然後驗證修復後行為相同（自動降級，不崩潰）
3. **Yahoo Finance 功能測試**: 驗證 Yahoo Finance 數據獲取功能（股票信息、期權鏈）在修復前後完全相同
4. **報告生成測試**: 驗證報告中的 API 狀態信息格式在修復前後保持一致

### Unit Tests

- 測試 `_initialize_clients` 在不同配置下的行為（`IBKR_ENABLED=True/False`、`IBKR_AVAILABLE=True/False`）
- 測試 `IBKRClient.connect()` 在不同連接狀態下的返回值和錯誤信息
- 測試端口配置讀取邏輯（從環境變量、默認值）
- 測試 `client_status` 字典的正確記錄（區分三種狀態）
- 測試錯誤信息格式（包含可操作的建議）

### Property-Based Tests

- 生成隨機的環境變量配置，驗證系統在所有配置下都能正確初始化（不崩潰）
- 生成隨機的端口號，驗證端口驗證邏輯正確工作
- 生成隨機的連接失敗場景（超時、拒絕連接、認證失敗），驗證錯誤信息都是明確的
- 對於所有 `IBKR_ENABLED=False` 的配置，驗證系統行為與修復前完全相同

### Integration Tests

- 測試完整的初始化流程：從讀取 `.env` 到初始化 DataFetcher 到連接 IBKR Gateway
- 測試數據源優先級：IBKR 連接成功時使用 IBKR，失敗時降級到 Yahoo Finance
- 測試報告生成：驗證 API 狀態信息正確顯示在報告中
- 測試用戶工作流：模擬用戶設置 `IBKR_ENABLED=True`、啟動 Gateway、運行系統的完整流程
