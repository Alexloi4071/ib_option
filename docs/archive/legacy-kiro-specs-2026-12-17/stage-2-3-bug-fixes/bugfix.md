# Bugfix Requirements Document

## Introduction

本文檔定義 Option System 中 Stage 2（數據來源優先級）和 Stage 3（效能優化）的剩餘問題修復需求。這些問題會導致數據來源混亂、不必要的重複計算，以及數據 schema 不一致。

背景：
- Stage 0（Critical - 防止 crash）：已完成 4/4 ✅
- Stage 1（High - 計算正確性）：已完成 3/3 ✅
- P-5（impliedVolatility/openInterest = 0 處理）：已完成 1/1 ✅

本次修復範圍：
- Stage 2：數據來源優先級問題（P-1, P-2, P-3, P-4, P-7, P-8）
- Stage 3：效能優化問題（REDUP-02, REDUP-03）
- 其他：BUG-16-05（顯示邏輯錯誤）

## Bug Analysis

### Current Behavior (Defect)

#### Stage 2 - 數據來源優先級問題

1.1 WHEN `data_fetcher.get_stock_info()` 從多個來源獲取數據 THEN 後面來源的欄位會無條件覆蓋前面來源的同名欄位（Finnhub → yfinance → IBKR），導致高優先級數據被低優先級數據覆蓋

1.2 WHEN `data_fetcher.get_option_chain()` 中 IBKR 連線超時但未拋例外、或標的無 OPRA 數據、或 yfinance fallback 後 THEN `ibkr_available` flag 未正確更新，導致下游模組誤以為 IBKR 數據可用

1.3 WHEN `ibkr_client.get_stock_full_data()` 被調用 THEN 它返回 `last_price`、`volume`、`52wk_high/low` 等應由其他來源提供的主要股價欄位，導致數據來源角色混亂

1.4 WHEN `ibkr_client.get_option_chain_snapshot()` 返回期權數據 THEN 欄位命名使用 camelCase（如 `lastPrice`、`impliedVolatility`），而 `data_fetcher` 期望 snake_case（如 `last_price`），導致下游取值失敗或使用錯誤欄位

1.5 WHEN `ibkr_client.get_option_chain_snapshot()` 返回期權數據 THEN `right` 欄位使用 'C'/'P'，而下游期望 `option_type` 使用 'call'/'put'，導致條件判斷失敗

1.6 WHEN `data_fetcher.get_historical_data()` 從多個來源獲取歷史數據 THEN Finnhub 未被優先使用，與「Finnhub 為技術分析主來源」的設計目標不一致

1.7 WHEN `ibkr_client.get_option_greeks()` 和 `get_option_quote()` 返回數據 THEN 回傳結構不一致，未使用統一的 TypedDict 或 dataclass，導致下游處理邏輯複雜

#### Stage 3 - 效能優化問題

1.8 WHEN module17 計算 IV 時，即使 IBKR 已提供 `impliedVolatility` THEN module17 仍執行 Newton-Raphson 迭代求解（每個合約 20-60 次迭代），導致不必要的計算開銷

1.9 WHEN module22 處理深度 OTM 期權且 IBKR 返回 `delta = 0.0`（截斷結果）THEN module22 誤判為「無 delta 數據」並重新計算 Greeks，導致不必要的重複計算

#### 其他問題

1.10 WHEN `module16_greeks.py` 的 `__main__` 測試代碼顯示 Rho 值 THEN 使用 `result1.rho / 100` 進行雙重除法，導致顯示值小 100 倍

### Expected Behavior (Correct)

#### Stage 2 - 數據來源優先級問題

2.1 WHEN `data_fetcher.get_stock_info()` 從多個來源獲取數據 THEN 系統 SHALL 實現欄位級優先級規則，已填充的欄位不被後續來源覆蓋，保持 Finnhub（即時報價）> yfinance（基本面）> IBKR（advanced 欄位）的優先級

2.2 WHEN `data_fetcher.get_option_chain()` 中 IBKR 連線異常或數據不可用 THEN 系統 SHALL 正確更新 `ibkr_available` flag 為 False，並在 fallback 到其他來源後保持 flag 狀態一致

2.3 WHEN `ibkr_client.get_stock_full_data()` 被調用 THEN 系統 SHALL 只返回 IBKR 獨有的 advanced 欄位（`historical_volatility_30d`、`dividend_amount`、`mark_price`、`option_implied_vol`），不返回主要股價欄位

2.4 WHEN `ibkr_client.get_option_chain_snapshot()` 返回期權數據 THEN 系統 SHALL 使用與 `data_fetcher` 一致的 snake_case 命名（`last_price`、`implied_volatility`、`open_interest`、`expiry`）

2.5 WHEN `ibkr_client.get_option_chain_snapshot()` 返回期權數據 THEN 系統 SHALL 使用 `option_type` 欄位並返回 'call'/'put' 值，與下游模組期望一致

2.6 WHEN `data_fetcher.get_historical_data()` 從多個來源獲取歷史數據 THEN 系統 SHALL 優先使用 Finnhub 作為技術分析主來源

2.7 WHEN `ibkr_client.get_option_greeks()` 和 `get_option_quote()` 返回數據 THEN 系統 SHALL 使用統一的 TypedDict 或 dataclass 結構

#### Stage 3 - 效能優化問題

2.8 WHEN module17 計算 IV 時，如果 IBKR 已提供有效的 `impliedVolatility`（非 None、非 0）THEN 系統 SHALL 優先使用 IBKR 提供的 IV，避免執行 Newton-Raphson 迭代

2.9 WHEN module22 處理期權且 IBKR 返回 `delta = 0.0` THEN 系統 SHALL 區分「真正的深度 OTM（delta 接近 0）」和「數據缺失」，避免對有效的 delta = 0.0 進行不必要的重新計算

#### 其他問題

2.10 WHEN `module16_greeks.py` 的 `__main__` 測試代碼顯示 Rho 值 THEN 系統 SHALL 直接使用 `result1.rho` 而不進行額外除法，正確顯示「每 1% 利率變化」的影響

### Unchanged Behavior (Regression Prevention)

#### 數據獲取行為

3.1 WHEN 單一數據來源提供完整數據 THEN 系統 SHALL CONTINUE TO 正確返回該來源的所有欄位

3.2 WHEN 所有數據來源都失敗 THEN 系統 SHALL CONTINUE TO 返回適當的錯誤或 None 值

3.3 WHEN IBKR 連線正常且數據完整 THEN 系統 SHALL CONTINUE TO 正確獲取 IBKR 的 advanced 欄位（HV、Dividend、Mark Price）

#### 計算行為

3.4 WHEN 數據來源未提供 IV 或 Greeks THEN 系統 SHALL CONTINUE TO 使用 module17 和 module16 進行計算

3.5 WHEN module15（BS）、module16（Greeks）被直接調用 THEN 系統 SHALL CONTINUE TO 返回正確的計算結果

3.6 WHEN module22 使用有效的 IBKR Greeks 數據（delta > 0）THEN 系統 SHALL CONTINUE TO 直接使用這些數據而不重新計算

#### 錯誤處理

3.7 WHEN 輸入數據無效（如 volatility <= 0、stock_price <= 0）THEN 系統 SHALL CONTINUE TO 拋出 ValueError

3.8 WHEN 計算過程中遇到數學錯誤（如除零、sqrt 負數）THEN 系統 SHALL CONTINUE TO 正確處理並返回適當的錯誤或默認值

#### 其他功能

3.9 WHEN module16 的計算函式被其他模組調用 THEN 系統 SHALL CONTINUE TO 返回正確單位的 Greeks 值（Vega: $/百分點，Charm: 每日變化）

3.10 WHEN 期權鏈包含多個行使價和到期日 THEN 系統 SHALL CONTINUE TO 正確處理所有合約的數據獲取和計算
