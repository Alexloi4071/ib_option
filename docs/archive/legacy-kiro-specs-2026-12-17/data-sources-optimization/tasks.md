# Implementation Plan

- [x] 1. 更新 yfinance 版本
  - [x] 1.1 更新 requirements.txt 中的 yfinance 版本
    - 將 yfinance==0.2.32 更新為 yfinance>=0.2.66
    - 運行 pip install -r requirements.txt 更新
    - _Requirements: 1.1_

  - [x] 1.2 測試 yfinance 新版本兼容性
    - 運行現有測試確保兼容
    - 檢查 API 變更並適配
    - _Requirements: 1.2, 1.3_

- [x] 2. 創建 User-Agent 輪換器
  - [x] 2.1 創建 data_layer/utils/user_agent_rotator.py
    - 實現 UserAgentRotator 類
    - 包含 13 種常見瀏覽器 User-Agent
    - 實現 get_next() 和 get_random() 方法
    - _Requirements: 2.4, 4.1_
  - [x] 2.2 編寫 User-Agent 輪換屬性測試
    - **Property 1: User-Agent 輪換正確性**
    - TestUserAgentRotator 類（11 個測試）
    - **Validates: Requirements 2.4**

- [x] 3. 創建重試處理器
  - [x] 3.1 創建 data_layer/utils/retry_handler.py
    - 實現 RetryConfig 數據類
    - 實現 RetryHandler 類
    - 支持指數、線性、固定延遲策略
    - _Requirements: 3.1, 3.3_

  - [x] 3.2 編寫指數退避屬性測試
    - **Property 2: 指數退避正確性**
    - TestRetryHandler 類（15 個測試）
    - **Validates: Requirements 3.1**

  - [x] 3.3 編寫線性退避屬性測試
    - **Property 3: 線性退避正確性**
    - test_linear_backoff_correctness, test_linear_delay_increases_linearly
    - **Validates: Requirements 3.3**

- [x] 4. 優化 Yahoo Finance V2 Crumb 管理
  - [x] 4.1 實現 CrumbManager 類
    - 在 yahoo_finance_v2_client.py 中添加 CrumbManager
    - 實現 3 種 Crumb 獲取方法（API、頁面提取、Consent）
    - 實現自動過期檢測和刷新（30 分鐘 TTL）
    - _Requirements: 2.1, 2.2, 2.3_
  - [x] 4.2 集成 User-Agent 輪換到 Yahoo Finance V2
    - 在請求中使用 UserAgentRotator
    - 每次請求使用不同的 User-Agent（_rotate_user_agent 方法）
    - _Requirements: 2.4_
  - [x] 4.3 優化錯誤處理和重試邏輯
    - 集成 RetryHandler
    - 實現 429/401/5xx 錯誤的智能處理
    - 支持超時和連接錯誤重試
    - _Requirements: 3.1, 3.2, 3.3, 3.4_

- [x] 5. Checkpoint - 確保 Yahoo Finance V2 優化正常
  - 所有測試通過（60 個測試）

- [x] 6. 優化 Finviz 抓取器
  - [x] 6.1 集成 User-Agent 輪換到 Finviz
    - 使用 UserAgentRotator（_rotate_user_agent 方法）
    - 每次請求更換 User-Agent
    - _Requirements: 4.1, 4.4_
  - [x] 6.2 實現隨機延遲
    - 在請求之間添加 1-3 秒隨機延遲
    - 使用 random.uniform(*self.random_delay_range)
    - _Requirements: 4.3_
  - [x] 6.3 編寫隨機延遲範圍屬性測試
    - **Property 5: 隨機延遲範圍**
    - TestFinvizRandomDelay 類（3 個測試）
    - **Validates: Requirements 4.3**
  - [x] 6.4 實現封鎖檢測
    - 檢測 CAPTCHA 頁面（BLOCK_INDICATORS）
    - 檢測 403/429 響應（_detect_block 方法）
    - 記錄警告日誌
    - _Requirements: 4.2_
  - [x] 6.5 實現多重選擇器容錯
    - 添加多個 CSS 選擇器（TABLE_SELECTORS）
    - 依次嘗試直到成功（_find_table 方法）
    - _Requirements: 5.1_
  - [x] 6.6 編寫請求頭完整性屬性測試
    - **Property 4: 請求頭完整性**
    - TestFinvizRequestHeaders 類（4 個測試）
    - **Validates: Requirements 4.1**

- [x] 7. 優化數值解析
  - [x] 7.1 增強 _parse_value 方法
    - 支持 K, M, B, T 後綴（千、百萬、十億、萬億）
    - 支持百分比格式
    - 支持負數（包括會計格式）
    - 支持千位分隔符
    - _Requirements: 5.3_
  - [x] 7.2 編寫數值解析屬性測試
    - **Property 7: 數值解析正確性**
    - TestNumericParsing 類（12 個測試）
    - **Validates: Requirements 5.3**
  - [x] 7.3 編寫容錯解析屬性測試
    - **Property 8: 容錯解析**
    - test_parse_invalid_values, test_parse_roundtrip
    - **Validates: Requirements 5.2**

- [x] 8. 優化連接管理
  - [x] 8.1 配置會話超時
    - 創建 ConnectionConfig 類（utils/__init__.py）
    - 設置 connect timeout: 5s, read timeout: 15-20s
    - Yahoo: (5s, 20s), Finviz: (5s, 15s)
    - _Requirements: 6.3_
  - [x] 8.2 實現會話復用
    - 所有客戶端使用 requests.Session
    - 配置 HTTPAdapter 連接池（pool_connections=10, pool_maxsize=10）
    - Yahoo Finance V2: 添加 _session_created_at 用於過期檢測
    - _Requirements: 6.1, 6.2_

- [x] 9. Final Checkpoint - 確保所有測試通過
  - 60 個測試全部通過
  - UserAgentRotator: 11 個測試
  - RetryHandler: 15 個測試
  - FinvizScraper: 34 個測試
