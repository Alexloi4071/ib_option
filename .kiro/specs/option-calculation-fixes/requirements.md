# Requirements Document

## Introduction

本文檔定義了期權交易分析系統中發現的 5 個關鍵計算和推薦問題的修復需求。這些問題影響了系統的計算準確性和推薦安全性，需要緊急修復以避免用戶遭受潛在損失。

問題來源：對 GOOG 期權報告的驗證分析（2025-12-08）

## Glossary

- **Black-Scholes Model**: 期權定價的標準數學模型，用於計算期權理論價格
- **Greeks**: 期權風險指標，包括 Delta、Gamma、Theta、Vega、Rho
- **Theta**: 期權價格對時間流逝的敏感度，表示每天的時間價值衰減
- **IV (Implied Volatility)**: 隱含波動率，從市場價格反推的波動率
- **ATM IV**: 平價期權（行使價接近當前股價）的隱含波動率
- **Market IV**: 整體市場的隱含波動率
- **ITM (In-The-Money)**: 價內期權，對於 Put 期權指行使價高於當前股價
- **OTM (Out-of-The-Money)**: 價外期權，對於 Put 期權指行使價低於當前股價
- **Short Put**: 賣出認沽期權策略，收取權利金但承擔接貨義務
- **IV Rank**: 當前 IV 在過去一年 IV 範圍中的百分位位置
- **Module 15**: Black-Scholes 期權定價模組
- **Module 16**: Greeks 風險指標計算模組
- **Module 17**: 隱含波動率計算模組
- **Module 22**: 最佳行使價分析模組
- **Module 3**: 套戥水位計算模組

## Requirements

### Requirement 1: Theta 單位修正

**User Story:** As a 期權交易者, I want Theta 以每日單位顯示, so that 我能正確理解每天的時間價值衰減金額。

#### Acceptance Criteria

1. WHEN Module 16 計算 Theta THEN the System SHALL 返回每日 Theta 值（年化 Theta 除以 365）
2. WHEN 報告顯示 Theta THEN the System SHALL 標註單位為「$/天」
3. WHEN ATM 期權的 Theta 被計算 THEN the System SHALL 產生範圍在 -$0.10 到 -$1.00 之間的合理值（28天到期）
4. WHEN Theta 計算完成 THEN the System SHALL 在日誌中記錄年化值和每日值以便驗證

### Requirement 2: Short Put ITM 過濾

**User Story:** As a 期權交易者, I want 系統過濾掉危險的 ITM Short Put 推薦, so that 我不會收到可能導致重大損失的推薦。

#### Acceptance Criteria

1. WHEN Module 22 分析 Short Put 策略 THEN the System SHALL 過濾掉行使價大於或等於當前股價的期權
2. WHEN Module 22 分析 Short Put 策略 THEN the System SHALL 過濾掉 Delta 絕對值大於 0.35 的期權
3. WHEN Module 22 分析 Short Put 策略 THEN the System SHALL 確保推薦的行使價至少低於當前股價 3%
4. WHEN 被過濾的 Short Put 被跳過 THEN the System SHALL 在日誌中記錄跳過原因
5. WHEN Short Put 推薦生成 THEN the System SHALL 在推薦理由中顯示安全概率（1 - Delta）

### Requirement 3: Black-Scholes 使用 ATM IV

**User Story:** As a 期權交易者, I want Black-Scholes 計算使用 ATM IV, so that 理論價格更接近市場實際定價。

#### Acceptance Criteria

1. WHEN Module 15 計算期權理論價格 THEN the System SHALL 優先使用 Module 17 計算的 ATM IV
2. WHEN ATM IV 不可用 THEN the System SHALL 回退使用整體市場 IV 並在報告中標註
3. WHEN 理論價格計算完成 THEN the System SHALL 在報告中顯示使用的 IV 來源
4. WHEN 使用 ATM IV 計算 THEN the System SHALL 產生與市場價格偏差小於 15% 的理論價格

### Requirement 4: 套戥水位使用正確 IV

**User Story:** As a 期權交易者, I want 套戥水位計算使用正確的 IV, so that 套利機會判斷更準確。

#### Acceptance Criteria

1. WHEN Module 3 計算套戥水位 THEN the System SHALL 使用 Module 17 計算的 ATM IV 作為理論價格的波動率輸入
2. WHEN 套戥價差超過 5% THEN the System SHALL 驗證是否因為 IV 來源不一致導致
3. WHEN 套戥水位報告生成 THEN the System SHALL 顯示理論價格使用的 IV 值和來源
4. WHEN IV 來源不一致被檢測到 THEN the System SHALL 在報告中添加警告說明

### Requirement 5: IV Rank 數據驗證

**User Story:** As a 期權交易者, I want IV Rank 計算基於足夠的歷史數據, so that IV 環境判斷更可靠。

#### Acceptance Criteria

1. WHEN IV Rank 被計算 THEN the System SHALL 使用至少 252 個交易日的歷史 IV 數據
2. WHEN 歷史數據少於 252 天 THEN the System SHALL 在報告中標註數據不足警告
3. WHEN IV Rank 計算完成 THEN the System SHALL 在報告中顯示使用的歷史數據天數
4. WHEN 歷史數據少於 60 天 THEN the System SHALL 標註 IV Rank 為「不可靠」並建議謹慎使用
