# Implementation Plan

- [x] 1. 創建 YahooDataParser 類



  - 實現 Yahoo Finance V2 響應解析器
  - 創建 `data_layer/yahoo_finance_v2_client.py` 中的 `YahooDataParser` 類
  - 實現 `parse_quote()`, `parse_option_chain()`, `parse_historical_data()` 方法
  - _Requirements: 2.2, 2.3, 2.4_



- [x] 1.1 為 YahooDataParser 編寫單元測試


  - 測試所有解析方法的正確性
  - 測試邊界情況和錯誤處理
  - _Requirements: 8.2_

- [x] 2. 創建 RapidAPIClient 類





  - 實現 RapidAPI 客戶端封裝

  - 創建 `data_layer/rapidapi_client.py` 文件
  - 實現 `get_quote()` 和 `get_historical_data()` 方法
  - 實現速率限制追蹤（500次/月）
  - _Requirements: 3.1, 3.2, 3.3, 3.4_




- [x] 2.1 為 RapidAPIClient 編寫單元測試


  - 測試 API 請求構建
  - 測試速率限制邏輯
  - 測試響應解析
  - _Requirements: 8.3_

- [x] 3. 增強 DataFetcher 初始化



  - 在 `_initialize_clients()` 中添加 RapidAPI 客戶端初始化
  - 添加錯誤處理和日誌記錄
  - _Requirements: 3.1, 3.5_

- [x] 4. 實現 Finnhub 業績日曆降級方案


  - 修改 `get_earnings_calendar()` 方法


  - 實現 Finnhub → yfinance → 歷史推測的降級鏈
  - 添加 `_estimate_earnings_date_from_history()` 輔助方法
  - 添加數據源標記和信心度指標


  - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5_



- [x] 4.1 編寫業績日曆降級的屬性測試
  - **Property 1: Earnings Calendar Fallback Chain Completeness**
  - **Validates: Requirements 1.1, 1.3, 1.5**
  - 測試完整的降級鏈執行


  - 驗證永不拋出未處理異常
  - _Requirements: 8.1_

- [x] 5. 增強 Finviz 錯誤處理





  - 創建 `_validate_and_supplement_finviz_data()` 方法
  - 實現關鍵字段缺失時的 yfinance 補充邏輯
  - 添加數據質量評估（complete/partial/minimal）
  - 添加詳細的字段可用性日誌
  - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5_

- [x] 5.1 編寫 Finviz 錯誤處理的屬性測試


  - **Property 4: Finviz Partial Data Handling**
  - **Validates: Requirements 4.1, 4.3**
  - **Property 6: Critical Field Supplementation**
  - **Validates: Requirements 4.2**
  - 測試部分數據可用時的優雅處理
  - 測試關鍵字段補充邏輯
  - _Requirements: 8.4_

- [x] 6. 統一錯誤處理機制










  - 創建 `_handle_api_failure()` 統一錯誤處理方法
  - 增強 `_record_api_failure()` 添加更多上下文信息
  - 實現錯誤日誌清理機制（限制數量和時間）
  - _Requirements: 5.3, 5.4, 7.1, 7.2, 7.3, 7.4_

- [x] 7. 增強降級策略記錄








  - 確保所有降級操作都調用 `_record_fallback()`


  - 在日誌中輸出完整的嘗試路徑
  - _Requirements: 5.2, 5.5_

- [ ] 8. 實現 API 狀態監控增強
  - 增強 `get_api_status_report()` 方法
  - 添加成功率統計
  - 添加降級使用統計
  - 創建 `get_health_check()` 方法
  - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5_

- [x] 9. 優化緩存策略






  - 增強 `_is_cache_valid()` 支持不同數據類型的緩存時長



  - 實現 `_get_cache_duration_for_key()` 方法
  - 添加手動失效緩存功能
  - _Requirements: Performance Optimization_


- [x] 10. 添加配置管理




  - 更新 `.env` 文件添加新配置項
  - 更新 `config/settings.py` 讀取新配置
  - 添加配置驗證邏輯


  - _Requirements: 9.2, 9.3_






- [ ] 11. 實現安全增強
  - 創建 `_sanitize_log_message()` 方法
  - 創建 `_validate_ticker()` 方法
  - 在所有日誌輸出前清理敏感信息

  - _Requirements: Security Considerations_

- [ ] 12. 更新文檔
  - 更新 `DATA_SOURCES_COMPLETE_ANALYSIS.md`
  - 更新 `.env` 配置說明
  - 更新 `config/api_config.py` 文檔字符串
  - 創建使用示例文檔
  - _Requirements: 9.1, 9.2, 9.3, 9.4_

- [ ] 13. Checkpoint - 確保所有測試通過
  - 運行所有單元測試
  - 運行所有屬性測試
  - 運行集成測試
  - 確保所有測試通過，如有問題請詢問用戶
  - _Requirements: 8.5_

- [ ] 14. 編寫集成測試
  - 測試完整的數據獲取流程
  - 測試 API 故障恢復
  - 測試多數據源協同工作
  - _Requirements: 8.1, 8.2, 8.3, 8.4_

- [ ] 15. 性能測試和優化
  - 測試請求延遲
  - 測試緩存效果
  - 優化瓶頸（如有）
  - _Requirements: Performance Considerations_

- [ ] 16. 最終驗證和部署準備
  - 運行完整的系統測試
  - 驗證向後兼容性
  - 生成測試覆蓋率報告
  - 準備部署文檔
  - _Requirements: 10.1, 10.3, 10.5_

