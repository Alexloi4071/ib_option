# Bugfix Requirements Document

## Introduction

此 bugfix 修復 IBKR tick-by-tick 數據流實現中的無限循環和連接錯誤處理問題。當前的 `req_tick_by_tick_data()` 方法使用無條件的 `while True` 循環，導致程序無法正常退出，且在連接失敗時仍會進入數據流循環。這會造成資源洩漏、程序掛起，以及無法優雅地處理錯誤情況。

此修復將引入超時機制、連接狀態檢查、以及可選的 tick 數量限制，確保數據流能夠正常終止並釋放資源。

## Bug Analysis

### Current Behavior (Defect)

1.1 WHEN `req_tick_by_tick_data()` 被調用 THEN 系統進入無條件的 `while True` 循環，永遠不會自動退出

1.2 WHEN IBKR Gateway 未運行或連接失敗 THEN 系統仍然進入 `while True` 循環，持續嘗試讀取數據而不退出

1.3 WHEN 數據流運行時間過長（例如超過合理的時間限制）THEN 系統沒有超時機制來自動終止流

1.4 WHEN 連接在數據流過程中斷開 THEN 系統繼續在循環中運行，沒有檢測到連接狀態變化

1.5 WHEN 用戶想要限制接收的 tick 數量 THEN 系統沒有提供參數來設置最大 tick 數量

### Expected Behavior (Correct)

2.1 WHEN `req_tick_by_tick_data()` 被調用且指定了 `timeout` 參數 THEN 系統應在超時時間到達後自動退出循環並返回

2.2 WHEN IBKR Gateway 未運行或連接失敗 THEN 系統應記錄錯誤並立即返回，不進入數據流循環

2.3 WHEN 數據流運行時間超過指定的 `timeout`（預設 60 秒）THEN 系統應自動終止流並記錄超時信息

2.4 WHEN 連接在數據流過程中斷開 THEN 系統應檢測到連接狀態變化並優雅地退出循環

2.5 WHEN 用戶指定了 `max_ticks` 參數 THEN 系統應在接收到指定數量的 tick 後自動退出循環

2.6 WHEN 數據流正常或異常終止 THEN 系統應取消 tick-by-tick 訂閱以釋放資源

### Unchanged Behavior (Regression Prevention)

3.1 WHEN 連接正常且未達到超時或 tick 限制 THEN 系統應繼續正常接收並 yield tick 數據

3.2 WHEN tick 數據包含 exchange 信息且指定了 `exchange_filter` THEN 系統應繼續正確過濾非匹配的 exchange

3.3 WHEN ticker 包含 rtVolume 或 rtTradeVolume 信息 THEN 系統應繼續正確解析並填充 tick_tags

3.4 WHEN 接收到重複的 tick（相同的 timestamp）THEN 系統應繼續跳過已處理的 tick

3.5 WHEN contract 需要 qualify THEN 系統應繼續在請求數據前先 qualify contract

3.6 WHEN 發生異常 THEN 系統應繼續記錄錯誤到 logger 和 `_record_error()`
