# Bugfix Requirements Document

## Introduction

本文檔描述 module17 (隱含波動率計算)、module18 (歷史波動率計算) 和 module22 (最佳行使價分析) 中發現的 11 個計算邏輯錯誤和數據處理問題。這些 bug 影響期權定價、風險評估和策略推薦的準確性，需要立即修復以確保系統的可靠性。

問題範圍涵蓋：
- 勝率計算錯誤（Short Put 的 win_probability 完全反向）
- 波動率標準化邏輯缺陷（300%-500% IV 被靜默替換成 30%）
- Greeks 單位不統一（IBKR 與 BS 模型混用）
- 收斂條件不當（固定絕對誤差導致高價/低價期權問題）
- 數據過濾不完整（NaN 中間值未處理）
- 錯誤處理不當（靜默返回假中性值）
- 邏輯矛盾（OR 邏輯產生矛盾信號）
- 數據廣播錯誤（忽略 IV Skew）
- 評分上限缺失（bonus_score 可能導致 > 100）
- 數據欄位缺失（mark_price 未儲存）
- 緩存碰撞風險（跨實例共享）

## Bug Analysis

### Current Behavior (Defect)

1.1 WHEN module22 計算 Short Put 策略的 win_probability 時 THEN 系統使用 `win_probability = delta`，導致勝率被算成「被行使的概率」而非「不被行使的概率」，expected_return 完全反向

1.2 WHEN module22._normalize_iv() 接收到 3.0 < raw_iv < 5.0 範圍的波動率時 THEN 系統走入 else 分支返回 DEFAULT_IV = 0.30，導致 300%-500% 的高波動率被靜默替換成 30%

1.3 WHEN module22._analyze_single_strike() 混用 IBKR Greeks 和 BS Greeks 時 THEN 系統未統一單位（IBKR theta 是 $/day，vega 是 $/1% IV；BS 可能不同），導致 Greeks 評分和風險回報評分嚴重失真

1.4 WHEN module17.calculate_implied_volatility() 使用固定 tolerance = 0.0001 作為收斂條件時 THEN 對高價期權（如 $50）過嚴導致迭代次數過多，對低價期權（如 $0.10）過鬆可能無法收斂

1.5 WHEN module18.calculate_hv() 處理包含中間 NaN 值的 price_series 時 THEN 系統不過濾這些 NaN，導致 log_returns 包含 NaN/inf，HV 計算結果不準確或返回 inf

1.6 WHEN module18.calculate_iv_rank() 或 calculate_iv_percentile() 計算失敗時 THEN 系統靜默返回 50.0，調用方無法區分真實中性值和錯誤值

1.7 WHEN module18.get_iv_recommendation() 使用 `if iv_rank >= 80 or iv_percentile >= 80` 判斷時 THEN 在矛盾信號（如 iv_rank=85%, iv_percentile=10%）時仍給出高信心建議

1.8 WHEN module22.analyze_strikes() 計算 iv_rank 時 THEN 全局 iv_rank 被廣播給所有行使價，忽略每個行使價的 IV Skew，導致所有行使價的 IV 評分完全相同

1.9 WHEN module22.calculate_composite_score() 添加 bonus_score 時 THEN 總分可能超過 100，但未設上限，導致下游模組的正規化邏輯可能產生 > 1 的值

1.10 WHEN module22._analyze_single_strike() 計算 mark_price 時 THEN mark_price 被計算但未儲存到 StrikeAnalysis 物件，導致下游模組需要重新查詢 option dict

1.11 WHEN module22._calculate_greeks_cached() 使用模組級 LRU cache 時 THEN 不同 ticker 的 Greeks 可能因為相同的 (stock_price, strike, rate, time, vol, option_type) 參數而碰撞，返回錯誤 ticker 的 Greeks

### Expected Behavior (Correct)

2.1 WHEN module22 計算 Short Put 策略的 win_probability 時 THEN 系統 SHALL 使用 `win_probability = 1 - delta`，正確計算「不被行使的概率」

2.2 WHEN module22._normalize_iv() 接收到 3.0 < raw_iv < 5.0 範圍的波動率時 THEN 系統 SHALL 識別為小數形式（300%-500%），不應返回默認值

2.3 WHEN module22._analyze_single_strike() 混用 IBKR Greeks 和 BS Greeks 時 THEN 系統 SHALL 統一單位，將 IBKR theta 從 $/day 轉換為 $/year，將 IBKR vega 從 $/1% IV 轉換為 $/1.0 IV

2.4 WHEN module17.calculate_implied_volatility() 檢查收斂時 THEN 系統 SHALL 使用相對誤差 + 絕對誤差混合條件：`abs(price_diff) < max(tolerance, market_price * relative_tolerance)`

2.5 WHEN module18.calculate_hv() 處理 price_series 時 THEN 系統 SHALL 在計算 log_returns 前過濾所有 NaN 價格（包括中間值），確保 log_returns 不包含 NaN/inf

2.6 WHEN module18.calculate_iv_rank() 或 calculate_iv_percentile() 計算失敗時 THEN 系統 SHALL 返回 None 而非 50.0，讓調用方能區分錯誤和真實中性值

2.7 WHEN module18.get_iv_recommendation() 判斷 IV 信號時 THEN 系統 SHALL 檢查 iv_rank 和 iv_percentile 的一致性，矛盾信號應降低信心度或標記為 'Conflicting'

2.8 WHEN module22.analyze_strikes() 計算 iv_rank 時 THEN 系統 SHALL 為每個行使價單獨計算 iv_rank（基於該行使價的 IV 與 52 週 IV 範圍），反映 IV Skew

2.9 WHEN module22.calculate_composite_score() 添加 bonus_score 時 THEN 系統 SHALL 設置上限 `min(100.0, weighted_score + bonus_score)`，確保總分不超過 100

2.10 WHEN module22._analyze_single_strike() 計算 mark_price 時 THEN 系統 SHALL 將 mark_price 儲存到 StrikeAnalysis.mark_price 欄位

2.11 WHEN module22._calculate_greeks_cached() 使用 LRU cache 時 THEN 系統 SHALL 在 cache key 中包含 ticker 參數，避免跨 ticker 碰撞

### Unchanged Behavior (Regression Prevention)

3.1 WHEN module22 計算 Long Call/Put 策略的 win_probability 時 THEN 系統 SHALL CONTINUE TO 使用 `win_probability = delta`（此邏輯對 Long 策略是正確的）

3.2 WHEN module22._normalize_iv() 接收到 0.05 <= raw_iv <= 3.0 範圍的波動率時 THEN 系統 SHALL CONTINUE TO 識別為小數形式並直接使用

3.3 WHEN module22._normalize_iv() 接收到 5.0 <= raw_iv <= 300.0 範圍的波動率時 THEN 系統 SHALL CONTINUE TO 識別為百分比形式並除以 100

3.4 WHEN module17.calculate_implied_volatility() 在正常情況下收斂時 THEN 系統 SHALL CONTINUE TO 返回正確的 IVResult 物件

3.5 WHEN module18.calculate_hv() 處理不包含 NaN 的 price_series 時 THEN 系統 SHALL CONTINUE TO 正確計算歷史波動率

3.6 WHEN module18.calculate_iv_rank() 和 calculate_iv_percentile() 計算成功時 THEN 系統 SHALL CONTINUE TO 返回正確的百分比值

3.7 WHEN module18.get_iv_recommendation() 接收到一致的 IV 信號時 THEN 系統 SHALL CONTINUE TO 給出正確的交易建議

3.8 WHEN module22.analyze_strikes() 計算其他評分（liquidity_score, greeks_score, risk_reward_score）時 THEN 系統 SHALL CONTINUE TO 使用現有邏輯

3.9 WHEN module22.calculate_composite_score() 在沒有 bonus_score 時 THEN 系統 SHALL CONTINUE TO 正確計算加權評分

3.10 WHEN module22._analyze_single_strike() 計算其他欄位（bid, ask, delta, gamma 等）時 THEN 系統 SHALL CONTINUE TO 正確填充 StrikeAnalysis 物件

3.11 WHEN module22._calculate_greeks_cached() 在同一 ticker 內使用 cache 時 THEN 系統 SHALL CONTINUE TO 正確返回緩存的 Greeks
