# Bugfix Requirements Document

## Introduction

本系統是一個期權交易分析系統，集成了多個數據源（IBKR、Finnhub、Yahoo Finance、Finviz、Alpha Vantage等）和30多個計算模塊。系統最近從IBKR TWS遷移到IBKR Gateway（paper trading環境，端口4002），但用戶報告系統運行不正常，主要表現為：

1. 數據獲取不完整或失敗
2. 報告中大量數據顯示為"N/A"或缺失
3. API降級鏈可能未正常工作
4. Finviz數據字段全部缺失（0/11可用）

系統影響：
- 用戶無法獲得完整的期權分析報告
- 關鍵數據缺失導致決策依據不足
- 多個計算模塊因數據缺失而無法執行或返回不可靠結果

## Bug Analysis

### Current Behavior (Defect)

1.1 WHEN 系統生成期權分析報告 THEN 報告中顯示大量關鍵數據為"N/A"（如EPS、派息、無風險利率、VIX等）

1.2 WHEN 系統嘗試從Finviz獲取基本面數據 THEN 所有11個字段全部缺失（內部人持股、機構持股、做空比例、平均成交量、PEG、ROE、淨利潤率、負債/股本比、ATR、RSI、Beta）

1.3 WHEN 系統使用API降級鏈獲取數據 THEN 降級過程可能靜默失敗，未正確記錄失敗原因或未嘗試下一個數據源

1.4 WHEN IBKR Gateway連接失敗或數據獲取失敗 THEN 系統未能有效降級到備用數據源（Finnhub、Yahoo Finance等）

1.5 WHEN 多個API同時失敗 THEN 系統未提供清晰的錯誤診斷信息，用戶無法判斷是配置問題、網絡問題還是API限制問題

1.6 WHEN 系統初始化各API客戶端 THEN 某些客戶端初始化失敗但未被正確檢測和報告

1.7 WHEN 系統執行計算模塊 THEN 部分模塊因缺少必要數據而跳過執行，但未在報告中明確標註原因

1.8 WHEN 系統從Yahoo Finance獲取期權鏈數據 THEN 可能因速率限制（429錯誤）或其他原因失敗，但未正確重試或降級

1.9 WHEN 系統從TWS遷移到Gateway後使用端口4002 THEN IBKR客戶端可能因端口配置不一致（代碼中默認7497 vs 實際4002）導致連接失敗

1.10 WHEN IBKR Gateway在盤外時段返回數據 THEN 系統可能獲取到凍結數據（Frozen Data）但未正確標註數據類型和時效性

1.11 WHEN 系統請求IBKR期權Greeks數據 THEN 可能因Greeks收斂超時或數據不完整導致計算模塊無法執行

1.12 WHEN 系統同時使用多個數據源（IBKR、Finnhub、Yahoo Finance）THEN 可能因數據格式不一致（如IV小數vs百分比格式）導致計算錯誤

1.13 WHEN 系統在高頻請求Yahoo Finance API THEN 可能因REQUEST_DELAY設置過短（當前3秒）觸發429速率限制錯誤

1.14 WHEN 系統記錄API故障信息 THEN 可能記錄敏感信息（API Keys）到日誌文件，造成安全風險

### Expected Behavior (Correct)

2.1 WHEN 系統生成期權分析報告 THEN 報告中應包含完整的關鍵數據（EPS、派息、無風險利率、VIX等），或明確標註數據來源和獲取失敗原因

2.2 WHEN 系統嘗試從Finviz獲取基本面數據 THEN 應成功獲取至少80%的可用字段（9/11），或在失敗時記錄詳細的錯誤信息（如反爬蟲攔截、網絡超時等）

2.3 WHEN 系統使用API降級鏈獲取數據 THEN 應按照DATA_PRIORITY配置順序嘗試每個數據源，記錄每次嘗試的結果，並在所有數據源失敗時返回明確的錯誤信息

2.4 WHEN IBKR Gateway連接失敗或數據獲取失敗 THEN 系統應自動降級到Finnhub、Yahoo Finance等備用數據源，並在報告中標註實際使用的數據源

2.5 WHEN 多個API同時失敗 THEN 系統應生成詳細的API故障摘要報告，包括失敗次數、錯誤類型、HTTP狀態碼、失敗時間等，幫助用戶診斷問題

2.6 WHEN 系統初始化各API客戶端 THEN 應驗證每個客戶端的可用性（如測試連接、驗證API Key），並在初始化報告中明確列出可用和不可用的客戶端

2.7 WHEN 系統執行計算模塊 THEN 應在報告中明確標註每個模塊的執行狀態（成功/跳過/失敗）和原因（如"缺少EPS數據"、"IBKR連接失敗"）

2.8 WHEN 系統從Yahoo Finance獲取期權鏈數據 THEN 應實現智能重試機制（指數退避），在遇到429錯誤時自動降級到其他數據源（IBKR、RapidAPI）

2.9 WHEN 系統從TWS遷移到Gateway後使用端口4002 THEN IBKR客戶端應正確讀取.env配置的端口（IBKR_PORT_PAPER=4002），而非使用硬編碼的默認值

2.10 WHEN IBKR Gateway在盤外時段返回數據 THEN 系統應檢測Market Data Type（Live/Frozen），並在報告中明確標註數據類型、獲取時間和時效性警告

2.11 WHEN 系統請求IBKR期權Greeks數據 THEN 應實現收斂等待機制（默認10秒超時），在Greeks未收斂時使用本地Black-Scholes計算器作為降級方案

2.12 WHEN 系統同時使用多個數據源 THEN 應統一數據格式（如IV統一為百分比格式），並在IVNormalizer中記錄轉換過程和來源

2.13 WHEN 系統請求Yahoo Finance API THEN 應根據API響應動態調整REQUEST_DELAY（429錯誤時增加延遲），並記錄速率限制事件

2.14 WHEN 系統記錄API故障信息 THEN 應使用_sanitize_log_message清理敏感信息（API Keys只顯示前4位和後4位），確保日誌安全

### Unchanged Behavior (Regression Prevention)

3.1 WHEN 系統成功從IBKR獲取期權數據 THEN 系統應繼續優先使用IBKR數據（因為用戶已訂閱OPRA實時報價）

3.2 WHEN 系統從任何數據源成功獲取完整數據 THEN 系統應繼續生成完整的分析報告，包含所有30多個計算模塊的結果

3.3 WHEN 系統使用自主計算模塊（Black-Scholes、Greeks、IV Calculator）THEN 這些模塊應繼續正常工作，不受API故障影響

3.4 WHEN 系統配置了有效的API Keys（FRED、Finnhub、Alpha Vantage等）THEN 這些API應繼續正常工作

3.5 WHEN 系統生成報告的數據來源摘要 THEN 應繼續準確標註每個模塊使用的數據源和時間戳

3.6 WHEN 用戶手動輸入期權參數（manual_input模式）THEN 系統應繼續支持此模式，不依賴外部API

3.7 WHEN 系統執行歷史數據分析（如歷史波動率計算）THEN 應繼續使用緩存機制，避免重複請求相同數據

3.8 WHEN 系統處理多個股票代碼的批量分析 THEN 應繼續遵守各API的速率限制，避免被封禁

3.9 WHEN IBKR客戶端使用Generic Tick Tags獲取期權數據 THEN 應繼續使用完整的tick tags配置（CORE、RECOMMENDED、ADVANCED_OPTION_SAFE），不包含僅適用於股票的Tag 292（新聞）

3.10 WHEN 系統在RTH（Regular Trading Hours）期間獲取數據 THEN 應繼續使用Market Data Type = 1（Live），在盤外時段使用Type = 2（Frozen）

3.11 WHEN 系統使用IVNormalizer標準化IV數據 THEN 應繼續檢測小數格式（0-1）並轉換為百分比格式（0-100），記錄轉換過程

3.12 WHEN 系統使用指數退避重試機制 THEN 應繼續使用base_delay * 2^(attempt-1)公式，最大延遲不超過60秒

3.13 WHEN 系統記錄API故障到self.api_failures字典 THEN 應繼續保留最近100條記錄，並清理超過24小時的舊記錄

3.14 WHEN 系統驗證股票代碼格式 THEN 應繼續使用_validate_ticker方法，只允許1-10個字符的字母、數字、點號和連字符組合
