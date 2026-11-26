# Implementation Plan

- [x] 1. 修復 Finviz 安全格式化問題
  - [x] 1.1 在 finviz_scraper.py 中添加 SafeFormatter 類
    - 實現 format_number, format_currency, format_percent 方法
    - 處理 None, NaN 和無效類型
    - _Requirements: 2.1, 2.2_
  - [x] 1.2 修復 get_stock_fundamentals 中的日誌格式化
    - 將所有 f-string 格式化替換為 SafeFormatter 調用
    - 確保 None 值不會導致異常
    - _Requirements: 2.1, 2.2_
  - [ ]* 1.3 編寫 SafeFormatter 屬性測試
    - **Property 4: 安全格式化處理 None**
    - **Validates: Requirements 2.1, 2.2**

- [x] 2. 修復 IV 數據標準化問題
  - [x] 2.1 在 data_fetcher.py 中添加 IVNormalizer 類
    - 實現 normalize_iv 和 is_decimal_format 方法
    - 添加轉換標記防止重複轉換
    - _Requirements: 1.1, 1.3_
  - [x]* 2.2 編寫 IV 標準化屬性測試
    - **Property 1: IV 標準化正確性**
    - **Validates: Requirements 1.1**
  - [ ]* 2.3 編寫 IV 轉換冪等性測試
    - **Property 3: IV 轉換冪等性**
    - **Validates: Requirements 1.3**

- [x] 3. 修復 get_option_chain 中的 IV 轉換
  - [x] 3.1 移除 get_option_chain 中的 IV 乘以 100 邏輯
    - 改為在統一位置使用 IVNormalizer
    - 添加日誌記錄原始值和轉換後的值
    - _Requirements: 1.1, 3.1_

- [x] 4. 修復 get_complete_analysis_data 中的 IV 處理
  - [x] 4.1 使用 IVNormalizer 統一處理 IV
    - 移除重複的 IV 轉換邏輯
    - 添加 IV 異常值檢測和警告
    - _Requirements: 1.1, 1.4, 3.2_
  - [ ]* 4.2 編寫異常 IV 警告測試
    - **Property 7: 異常 IV 警告觸發**
    - **Validates: Requirements 3.2**

- [x] 5. 改進 ATM 期權選擇邏輯
  - [x] 5.1 增強 get_atm_option 方法的日誌
    - 記錄選擇的行使價和對應的 IV
    - 記錄當前股價和價差
    - _Requirements: 1.2_
  - [ ]* 5.2 編寫 ATM 選擇屬性測試
    - **Property 2: ATM 行使價選擇正確性**
    - **Validates: Requirements 1.2**

- [x] 6. 改進 Finviz 部分數據處理
  - [x] 6.1 修改 get_stock_fundamentals 返回部分數據

    - 添加 DataQualityIndicator
    - 確保關鍵字段存在時返回數據
    - _Requirements: 2.3, 2.4_
  - [ ]* 6.2 編寫部分數據成功返回測試
    - **Property 5: 部分數據成功返回**
    - **Validates: Requirements 2.3**

- [ ] 7. Checkpoint - 確保所有測試通過
  - Ensure all tests pass, ask the user if questions arise.
