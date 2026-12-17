# Requirements Document

## Introduction

本規格文檔定義了《期權制勝》量化系統的增強需求，基於兩份代碼審查報告的發現，目標是將系統從85分的實用系統提升到95分的完整系統，同時保持與書本理論的100%合規性。

## Glossary

- **System**: 《期權制勝》量化交易系統
- **BS Model**: Black-Scholes 期權定價模型
- **Greeks**: 期權風險指標（Delta, Gamma, Theta, Vega, Rho）
- **IV**: Implied Volatility（隱含波動率）
- **HV**: Historical Volatility（歷史波動率）
- **API Fallback**: API降級策略，當主要數據源失敗時使用備用方案
- **Put-Call Parity**: 看漲-看跌平價關係
- **Forward Price**: 遠期理論價格
- **Fair Value**: 公允值（在本系統中特指遠期理論價）

## Requirements

### Requirement 1: Black-Scholes 期權定價模塊

**User Story:** 作為期權交易者，我希望系統能夠獨立計算期權理論價值，以便在API失敗時仍能進行準確的套利分析。

#### Acceptance Criteria

1. WHEN 系統需要計算期權理論價時，THE System SHALL 使用 Black-Scholes 模型計算 Call 和 Put 期權的理論價值
2. WHEN 計算 Call 期權價格時，THE System SHALL 使用公式 `C = S×N(d1) - K×e^(-r×T)×N(d2)`
3. WHEN 計算 Put 期權價格時，THE System SHALL 使用公式 `P = K×e^(-r×T)×N(-d2) - S×N(-d1)`
4. WHERE d1 和 d2 需要計算，THE System SHALL 使用標準 BS 公式 `d1 = [ln(S/K) + (r + σ²/2)×T] / (σ×√T)` 和 `d2 = d1 - σ×√T`
5. WHEN 輸入參數包含股價、行使價、利率、時間、波動率時，THE System SHALL 驗證所有參數的有效性並返回準確的期權價格

### Requirement 2: Greeks 自主計算功能

**User Story:** 作為期權交易者，我希望系統能夠自主計算 Greeks，以便在 IBKR API 不可用時仍能進行風險管理。

#### Acceptance Criteria

1. WHEN 系統需要計算 Delta 時，THE System SHALL 使用公式 `Delta_call = N(d1)` 和 `Delta_put = N(d1) - 1`
2. WHEN 系統需要計算 Gamma 時，THE System SHALL 使用公式 `Gamma = N'(d1) / (S × σ × √T)`
3. WHEN 系統需要計算 Theta 時，THE System SHALL 計算期權價值隨時間衰減的速率
4. WHEN 系統需要計算 Vega 時，THE System SHALL 使用公式 `Vega = S × N'(d1) × √T`
5. WHEN 系統需要計算 Rho 時，THE System SHALL 計算期權價值對利率變化的敏感度
6. WHEN IBKR API 失敗時，THE System SHALL 自動使用自主計算的 Greeks 替代默認值

### Requirement 3: 隱含波動率反推計算

**User Story:** 作為期權交易者，我希望系統能夠從市場期權價格反推隱含波動率，以便驗證市場數據的準確性。

#### Acceptance Criteria

1. WHEN 系統獲得市場期權價格時，THE System SHALL 使用 Newton-Raphson 迭代法反推隱含波動率
2. WHEN 迭代計算時，THE System SHALL 在100次迭代內收斂到精度0.0001
3. IF 迭代未收斂，THEN THE System SHALL 返回錯誤信息並記錄日誌
4. WHEN 反推的 IV 超出合理範圍（0-500%）時，THE System SHALL 標記為異常值
5. WHEN API 提供的 IV 與反推的 IV 差異超過5%時，THE System SHALL 發出警告

### Requirement 4: 歷史波動率計算模塊

**User Story:** 作為期權交易者，我希望系統能夠計算歷史波動率並與隱含波動率對比，以便識別波動率套利機會。

#### Acceptance Criteria

1. WHEN 系統計算歷史波動率時，THE System SHALL 使用公式 `HV = √(Σ(ln(Si/Si-1))²/(n-1)) × √252`
2. WHEN 計算 HV 時，THE System SHALL 支持可配置的回溯期間（10天、20天、30天、60天）
3. WHEN HV 計算完成時，THE System SHALL 計算 IV/HV 比率
4. WHEN IV/HV 比率大於1.2時，THE System SHALL 標記為「IV高估」
5. WHEN IV/HV 比率小於0.8時，THE System SHALL 標記為「IV低估」

### Requirement 5: Put-Call Parity 驗證功能

**User Story:** 作為期權交易者，我希望系統能夠驗證 Put-Call Parity 關係，以便發現套利機會。

#### Acceptance Criteria

1. WHEN 系統獲得同一行使價的 Call 和 Put 價格時，THE System SHALL 驗證平價關係 `C - P = S - K×e^(-r×T)`
2. WHEN 平價關係偏離超過交易成本（0.5%）時，THE System SHALL 標記為套利機會
3. WHEN 發現套利機會時，THE System SHALL 計算理論利潤並提供交易建議
4. WHEN 驗證失敗時，THE System SHALL 記錄詳細的偏離信息
5. WHERE Module 11 使用簡化公式，THE System SHALL 在輸出中明確標示忽略了利率折現

### Requirement 6: Module 2 命名優化

**User Story:** 作為系統維護者，我希望 Module 2 的命名能夠準確反映其功能，以便避免與期權定價混淆。

#### Acceptance Criteria

1. WHEN 系統初始化 Module 2 時，THE System SHALL 使用類名 `ForwardPriceCalculator` 或保持 `FairValueCalculator` 但在文檔中明確說明
2. WHEN 輸出結果時，THE System SHALL 同時提供 `fair_value` 和 `forward_price` 兩個字段
3. WHEN 生成報告時，THE System SHALL 在標題中使用「遠期理論價」而非「公允值」
4. WHEN 用戶查看文檔時，THE System SHALL 在顯著位置說明此模塊不計算期權定價
5. WHERE 需要期權理論價時，THE System SHALL 引導用戶使用新的 BS 模塊

### Requirement 7: 數據源降級策略增強

**User Story:** 作為系統用戶，我希望在主要數據源失敗時，系統能夠使用自主計算作為降級方案，而不是返回不準確的默認值。

#### Acceptance Criteria

1. WHEN IBKR API 獲取 Greeks 失敗時，THE System SHALL 使用自主計算的 Greeks
2. WHEN 所有 API 獲取 IV 失敗時，THE System SHALL 嘗試從期權價格反推 IV
3. WHEN 期權理論價無法從 API 獲取時，THE System SHALL 使用 BS 模型計算
4. WHEN 使用降級方案時，THE System SHALL 在輸出中明確標示數據來源
5. WHEN 生成 API 狀態報告時，THE System SHALL 包含自主計算的使用次數

### Requirement 8: Module 1 時間因子統一

**User Story:** 作為系統用戶，我希望 Module 1 的所有計算方法使用一致的時間因子，以便確保結果的一致性。

#### Acceptance Criteria

1. WHEN 系統計算時間因子時，THE System SHALL 統一使用252交易日標準
2. WHEN `calculate()` 方法計算時，THE System SHALL 使用 `time_factor = math.sqrt(days_to_expiration / 252)`
3. WHEN `calculate_multi_confidence()` 方法計算時，THE System SHALL 使用相同的時間因子公式
4. WHEN 配置中定義交易日常量時，THE System SHALL 使用 `TRADING_DAYS_PER_YEAR = 252`
5. WHERE 用戶需要使用日曆日時，THE System SHALL 提供可選參數但默認使用交易日

### Requirement 9: 集成測試和驗證

**User Story:** 作為系統維護者，我希望所有新增和修改的模塊都經過完整測試，以便確保系統穩定性。

#### Acceptance Criteria

1. WHEN 新模塊開發完成時，THE System SHALL 包含單元測試覆蓋核心功能
2. WHEN 修改現有模塊時，THE System SHALL 確保不破壞現有功能
3. WHEN 集成新模塊時，THE System SHALL 驗證與現有模塊的兼容性
4. WHEN 運行測試時，THE System SHALL 驗證計算結果與書本理論的一致性
5. WHEN 測試失敗時，THE System SHALL 提供詳細的錯誤信息和修復建議

### Requirement 10: 文檔和註釋完善

**User Story:** 作為系統用戶和維護者，我希望所有模塊都有完整的文檔和註釋，以便理解和維護代碼。

#### Acceptance Criteria

1. WHEN 新增模塊時，THE System SHALL 包含完整的 docstring 說明功能、參數和返回值
2. WHEN 使用簡化公式時，THE System SHALL 在註釋中明確說明簡化的原因和影響
3. WHEN 實現複雜算法時，THE System SHALL 提供公式推導和參考文獻
4. WHEN 模塊與書本理論對應時，THE System SHALL 在文檔中標註書籍來源和章節
5. WHERE 存在已知限制時，THE System SHALL 在文檔中明確說明限制和替代方案
