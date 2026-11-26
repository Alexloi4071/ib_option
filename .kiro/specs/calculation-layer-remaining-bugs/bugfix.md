# Bugfix Requirements Document

## Introduction

在完成 module17-18-22-calculation-bugs spec（修復了 11 個 bugs）後，通過全系統掃描發現 option trading system 的計算層還存在多個問題。這些問題會導致系統 crash、給出錯誤的交易建議，或在邊緣情況下產生不正確的計算結果。

本次修復涵蓋 5 個 CRITICAL 級別的 bugs（會導致 crash 或錯誤交易建議）和 2 個 MEDIUM 級別的 bugs（需要驗證和修復的邊緣情況）。

影響範圍：
- module26: Long 期權分析（IV/Theta 預設值掩蓋數據缺漏）
- module6: 對沖量計算（delta=0 時 crash）
- module36: 流動性監控（volume=0 時 crash）
- module25: 波動率微笑分析（curve fitting 邊緣情況）
- module27: 多到期日比較（IV diff 計算缺 None 保護）

## Bug Analysis

### Current Behavior (Defect)

#### 1. module26 預設值掩蓋數據缺漏問題

1.1 WHEN module26 `analyze_long_call()` 被調用且上游未提供 `iv` 參數時 THEN 系統使用預設值 `iv=0.0` 進入 `_analyze_iv_for_long(0, 'call')`

1.2 WHEN `_analyze_iv_for_long()` 收到 `iv=0` 時 THEN 系統執行 `if iv < 20:` 判斷為 True，返回「🟢 低 IV，適合買入」的錯誤建議

1.3 WHEN module26 `analyze_long_call()` 被調用且上游未提供 `theta` 參數時 THEN 系統使用預設值 `theta=0.0` 進入 `_analyze_theta(0.0, ...)`

1.4 WHEN `_analyze_theta()` 收到 `theta=0.0` 時 THEN 系統計算 `daily_decay = abs(0.0) = 0`，返回「🟢 極低風險」的錯誤評估

1.5 WHEN module26 收到小數形式的 IV（例如 `iv=0.55` 表示 55%）時 THEN 系統在 `_analyze_iv_for_long()` 中執行 `if iv < 20:` 判斷為 True，錯誤地將 55% IV 判定為「低 IV」

#### 2. module6 delta=0 時除零錯誤

1.6 WHEN module6 `calculate_with_delta()` 收到 `option_delta=0.0` 時 THEN 系統在 line 155 執行 `hedge_contracts = int(stock_quantity / (self.OPTION_MULTIPLIER * option_delta))` 導致 ZeroDivisionError

1.7 WHEN IBKR 對深度 OTM 期權回傳 `delta=0.0` 時 THEN 系統 crash 無法完成對沖量計算

#### 3. module36 volume=0 時除零錯誤

1.8 WHEN module36 `calculate_acceleration_ratio()` 收到 `volume_10min=0` 時 THEN 系統在 line 200-203 計算 `rate_10min = volume_10min / 10.0 = 0`，然後在 `acceleration_ratio = rate_3min / rate_10min` 導致 ZeroDivisionError

1.9 WHEN 低流動性期權在盤前或盤後交易時 `volume_10min=0` THEN 系統 crash 無法完成流動性分析

#### 4. module25 curve fitting 數據點不足

1.10 WHEN module25 `analyze_smile()` 處理低流動性期權鏈且有效 IV 點少於 3 個時 THEN `scipy.optimize.curve_fit()` 可能拋出異常或返回不可靠結果

1.11 WHEN 期權鏈中大部分期權的 `impliedVolatility=0` 或 `None` 時 THEN 系統可能無法生成有效的波動率微笑曲線

#### 5. module27 IV diff 計算缺 None 保護

1.12 WHEN module27 計算 `iv_diff = iv_far - iv_near` 且 `iv_far` 或 `iv_near` 為 `None` 時 THEN 系統拋出 TypeError: unsupported operand type(s) for -: 'NoneType' and 'float'

1.13 WHEN 跨到期日比較時某個到期日的 IV 數據缺失時 THEN 系統 crash 無法完成多到期日比較分析

### Expected Behavior (Correct)

#### 1. module26 應正確處理數據缺漏

2.1 WHEN module26 `analyze_long_call()` 被調用且上游未提供 `iv` 參數時 THEN 系統應使用 `iv: Optional[float] = None` 並在 `_analyze_iv_for_long()` 中檢測到 `iv is None`，返回「數據不足，無法評估 IV」

2.2 WHEN module26 `analyze_long_call()` 被調用且上游未提供 `theta` 參數時 THEN 系統應使用 `theta: Optional[float] = None` 並在 `_analyze_theta()` 中檢測到 `theta is None`，返回「數據不足，無法評估 Theta 風險」

2.3 WHEN module26 收到 IV 值時 THEN 系統應在 `_analyze_iv_for_long()` 入口標準化 IV：`iv_pct = iv * 100 if iv <= 1.0 else iv`，確保統一使用百分比形式進行判斷

#### 2. module6 應驗證 delta 有效性

2.4 WHEN module6 `calculate_with_delta()` 收到 `option_delta` 時 THEN 系統應在除法前檢查 `if abs(option_delta) < 1e-6: raise ValueError("Delta 值過小或為零，無法計算對沖量")`

2.5 WHEN delta 值無效時 THEN 系統應拋出清晰的錯誤訊息而非 ZeroDivisionError

#### 3. module36 應處理零成交量情況

2.6 WHEN module36 `calculate_acceleration_ratio()` 收到 `volume_10min=0` 時 THEN 系統應在 line 195 添加早退邏輯 `if volume_10min == 0: return 0.0`，避免除零錯誤

2.7 WHEN 成交量為零時 THEN 系統應返回 `acceleration_ratio=0.0` 表示無加速，而非 crash

#### 4. module25 應驗證 curve fitting 數據充足性

2.8 WHEN module25 準備進行 curve fitting 時 THEN 系統應檢查有效 IV 點數量，如果少於 3 個點則跳過 curve fitting，返回簡化的分析結果

2.9 WHEN 數據點不足時 THEN 系統應在結果中標註「數據不足，無法生成完整波動率微笑曲線」

#### 5. module27 應保護 IV diff 計算

2.10 WHEN module27 計算 IV 差異時 THEN 系統應先檢查 `if iv_far is None or iv_near is None:`，如果任一為 None 則返回 None 或跳過該比較

2.11 WHEN IV 數據缺失時 THEN 系統應在結果中標註「部分到期日 IV 數據缺失」而非 crash

### Unchanged Behavior (Regression Prevention)

#### 1. module26 正常數據處理不變

3.1 WHEN module26 收到有效的 `iv=55.0`（百分比形式）和 `theta=-0.65` 時 THEN 系統應繼續正確分析並返回準確的評分和建議

3.2 WHEN module26 處理完整的期權數據時 THEN 系統應繼續生成包含槓桿分析、情境分析、Theta 分析、IV 分析和綜合評分的完整結果

#### 2. module6 正常 delta 計算不變

3.3 WHEN module6 收到有效的 `option_delta=0.5` 時 THEN 系統應繼續正確計算對沖合約數量

3.4 WHEN module6 處理 ATM 期權（delta ≈ 0.5）時 THEN 系統應繼續返回準確的對沖量和覆蓋率

#### 3. module36 正常成交量分析不變

3.5 WHEN module36 收到有效的成交量數據（`volume_3min=100000, volume_5min=150000, volume_10min=250000`）時 THEN 系統應繼續正確計算加速比率和檢測突破/衰竭信號

3.6 WHEN module36 處理正常交易時段的流動性數據時 THEN 系統應繼續準確識別 breakout confirmation 和 exhaustion signal

#### 4. module25 正常波動率分析不變

3.7 WHEN module25 收到完整的期權鏈數據（包含 10+ 個有效 IV 點）時 THEN 系統應繼續生成準確的波動率微笑曲線、Skew 分析和交易建議

3.8 WHEN module25 處理高流動性期權（如 SPY, AAPL）時 THEN 系統應繼續正確識別 IV 環境和定價異常

#### 5. module27 正常多到期日比較不變

3.9 WHEN module27 收到所有到期日的完整 IV 數據時 THEN 系統應繼續正確比較不同到期日的性價比並推薦最佳到期日

3.10 WHEN module27 處理 Long Call 策略的到期日選擇時 THEN 系統應繼續準確評估 Theta 衰減曲線和年化收益率
