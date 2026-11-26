# Bugfix Requirements Document

## Introduction

用戶報告系統沒有連接到 IBKR Gateway，而是使用 Yahoo Finance 作為主要數據源。這違反了系統的設計意圖，因為 IBKR 應該是所有期權鏈數據的主要來源。測試日誌顯示 `✗ IBKR (Not enabled)`，即使 `.env` 文件中已設置 `IBKR_ENABLED=True`。

此 bug 影響數據源優先級和期權數據的準確性，因為 IBKR 提供更準確的實時期權數據（用戶已訂閱 OPRA + Network A/B/C）。

## Bug Analysis

### Current Behavior (Defect)

1.1 WHEN `.env` 文件中設置 `IBKR_ENABLED=True` 且 IBKR Gateway 正在運行 THEN 系統仍然顯示 `✗ IBKR (Not enabled)` 並使用 Yahoo Finance 作為主要數據源

1.2 WHEN 系統初始化時 THEN IBKR 客戶端沒有嘗試連接到 Gateway，或連接失敗後沒有給出明確的錯誤信息

1.3 WHEN IBKR 連接失敗時 THEN 系統自動降級到 Yahoo Finance 但沒有給出警告或錯誤提示

1.4 WHEN 用戶查看系統狀態時 THEN 無法區分 "IBKR 未啟用" 和 "IBKR 啟用但連接失敗" 兩種情況

### Expected Behavior (Correct)

2.1 WHEN `.env` 文件中設置 `IBKR_ENABLED=True` 且 IBKR Gateway 正在運行（端口 4002/4001）THEN 系統 SHALL 成功連接到 IBKR Gateway 並顯示 `✓ IBKR Gateway (port 4002)`

2.2 WHEN 系統初始化時且 `IBKR_ENABLED=True` THEN 系統 SHALL 嘗試連接到 IBKR Gateway 並記錄連接嘗試的詳細日誌（包括端口、主機、錯誤信息）

2.3 WHEN IBKR 連接失敗時 THEN 系統 SHALL 顯示明確的警告信息說明連接失敗原因（例如："IBKR Gateway 未運行"、"端口連接被拒絕"、"認證失敗"）並自動降級到 Yahoo Finance

2.4 WHEN 用戶查看系統狀態時 THEN 系統 SHALL 清楚顯示 IBKR 的配置狀態（啟用/未啟用）和連接狀態（已連接/未連接/連接失敗）

2.5 WHEN IBKR 成功連接時 THEN 系統 SHALL 使用以下數據源優先級：IBKR (期權鏈) > Finnhub (股票數據) > Finviz (基本面) > Yahoo Finance (後備)

### Unchanged Behavior (Regression Prevention)

3.1 WHEN `.env` 文件中設置 `IBKR_ENABLED=False` THEN 系統 SHALL CONTINUE TO 跳過 IBKR 連接並直接使用 Yahoo Finance 作為主要數據源

3.2 WHEN IBKR Gateway 未運行且 `IBKR_ENABLED=True` THEN 系統 SHALL CONTINUE TO 自動降級到 Yahoo Finance 並繼續正常運行（不崩潰）

3.3 WHEN 使用 Yahoo Finance 作為數據源時 THEN 系統 SHALL CONTINUE TO 正確獲取股票信息、期權鏈和歷史數據

3.4 WHEN 系統生成報告時 THEN 系統 SHALL CONTINUE TO 在報告中包含 API 狀態信息（IBKR 啟用、IBKR 連接、降級使用的數據源）

3.5 WHEN 用戶配置 IBKR 端口（`IBKR_PORT_PAPER`、`IBKR_PORT_LIVE`）THEN 系統 SHALL CONTINUE TO 使用配置的端口值而不是硬編碼的默認值
