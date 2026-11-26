# Implementation Plan

## Overview

本實施計劃將簡化 Yahoo Finance API 客戶端，移除不必要的 OAuth 認證，添加必需的 User-Agent header，並優化錯誤處理。

## Tasks

- [x] 1. 簡化 YahooFinanceClient 類





  - 移除所有 OAuth 相關代碼（token 管理、認證流程）
  - 添加 User-Agent header 設置
  - 更新 API 端點 URL
  - 保留速率限制管理
  - _Requirements: 1.1, 1.2, 2.1, 2.2, 2.3, 3.1, 3.2, 3.3_

- [x] 1.1 Write property test for User-Agent presence


  - **Property 1: User-Agent header presence**
  - **Validates: Requirements 1.2**

- [x] 2. 實現智能重試機制





  - 實現 RetryStrategy 類
  - 支持指數退避（429 錯誤）
  - 支持線性退避（5xx 錯誤）
  - 不重試 4xx 錯誤（除 429）
  - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.5_

- [x] 2.1 Write property test for exponential backoff


  - **Property 4: Exponential backoff for 429 errors**
  - **Validates: Requirements 4.3, 5.1**

- [x] 2.2 Write property test for linear backoff



  - **Property 5: Linear backoff for 5xx errors**
  - **Validates: Requirements 5.2**




- [x] 2.3 Write property test for no retry on 4xx





  - **Property 6: No retry for 4xx errors (except 429)**
  - **Validates: Requirements 5.5**

- [x] 3. 實現數據解析器





  - 創建 YahooDataParser 類
  - 實現 parse_quote() 方法
  - 實現 parse_option_chain() 方法
  - 實現 parse_historical_data() 方法
  - 處理缺失字段（使用默認值）
  - 處理格式錯誤（返回 None）
  - _Requirements: 7.1, 7.2, 7.3, 7.4_

- [x] 3.1 Write property test for default values


  - **Property 9: Default values for missing fields**
  - **Validates: Requirements 7.3**

- [x] 3.2 Write property test for error handling


  - **Property 10: Error handling for malformed responses**
  - **Validates: Requirements 7.4**

- [x] 4. 優化錯誤處理和日誌





  - 實現完整的錯誤日誌（狀態碼、響應體、URL）
  - 實現重試日誌（重試次數、等待時間）
  - 添加 User-Agent 檢查日誌
  - 優化日誌格式（使用 ✓ 和 ✗ 符號）
  - _Requirements: 6.1, 6.2, 6.3, 6.4_

- [x] 4.1 Write property test for error logging


  - **Property 7: Complete error logging**
  - **Validates: Requirements 6.1**

- [x] 4.2 Write property test for retry logging


  - **Property 8: Retry logging completeness**
  - **Validates: Requirements 6.3**
-

- [x] 5. 更新 API 方法實現



  - 更新 get_quote() 使用新端點
  - 更新 get_option_chain() 使用新端點
  - 更新 get_historical_data() 使用新端點
  - 確保所有方法包含 User-Agent
  - 集成重試邏輯
  - _Requirements: 2.1, 2.2, 2.3, 4.1, 4.2_

- [x] 5.1 Write property test for request interval


  - **Property 3: Minimum request interval enforcement**
  - **Validates: Requirements 4.2**



- [x] 5.2 Write property test for no OAuth



  - **Property 2: No OAuth tokens in requests**
  - **Validates: Requirements 3.2**

- [ ] 6. 更新 data_fetcher.py 集成

  - 更新 YahooFinanceClient 初始化（移除 OAuth 參數）


  - 確保降級邏輯正常工作
  - 更新錯誤處理以觸發降級




  - 測試完整的降級流程（IBKR → Yahoo → yfinance）
  - _Requirements: All_

- [x] 6.1 Write integration tests



  - 測試真實 API 調用
  - 測試降級邏輯
  - 測試錯誤恢復

- [x] 7. 清理和文檔更新






  - 刪除 setup_yahoo_oauth.py（不再需要）
  - 更新 README 和文檔
  - 移除 .env 中的 OAuth 配置說明
  - 添加使用示例
  - _Requirements: 3.4_

- [x] 8. Checkpoint - 確保所有測試通過





  - 運行所有單元測試
  - 運行所有屬性測試
  - 運行集成測試
  - 確認沒有回歸問題
  - 詢問用戶是否有問題

## Notes

### 關於測試任務
- 所有測試任務都是必須完成的
- 這確保了代碼質量和正確性
- 測試可以與功能開發並行進行

### 測試策略
- 屬性測試使用 Hypothesis 庫
- 每個屬性測試至少運行 100 次迭代
- 使用 pytest 作為測試框架
- 目標測試覆蓋率 >80%

### 實施順序
1. 先實施核心功能（任務 1-5）
2. 然後實施集成（任務 6）
3. 最後清理和文檔（任務 7）
4. 測試任務可以與功能任務並行

### 關鍵修復
- ✅ User-Agent header - 解決 429 問題
- ✅ 移除 OAuth - 簡化實現
- ✅ 正確端點 - query1.finance.yahoo.com
- ✅ 智能重試 - 指數/線性退避
