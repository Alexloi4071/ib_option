# Design Document

## Overview

本設計文檔描述了《期權制勝》量化系統增強項目的技術架構和實現方案。系統將新增5個核心計算模塊，修復3個現有問題，並增強數據源降級策略，確保系統在各種情況下都能提供準確的計算結果。

設計原則：
- **向後兼容**：所有修改不破壞現有功能
- **模塊化**：新增模塊獨立可測試
- **降級保護**：多層降級確保系統穩定
- **書本合規**：100%符合《期權制勝》理論
- **完整文檔**：所有公式和簡化都有明確說明

## Architecture

### 系統架構圖

```
┌─────────────────────────────────────────────────────────────┐
│                     Main Application                         │
└─────────────────────────────────────────────────────────────┘
                              │
        ┌─────────────────────┼─────────────────────┐
        │                     │                     │
        ▼                     ▼                     ▼
┌──────────────┐    ┌──────────────┐    ┌──────────────┐
│  Data Layer  │    │ Calculation  │    │ Output Layer │
│              │    │    Layer     │    │              │
└──────────────┘    └──────────────┘    └──────────────┘
        │                     │
        │            ┌────────┴────────┐
        │            │                 │
        ▼            ▼                 ▼
┌──────────────┐  ┌─────────┐  ┌──────────────┐
│ DataFetcher  │  │ Existing│  │ New Modules  │
│  (Enhanced)  │  │ Modules │  │              │
└──────────────┘  │ 1-14    │  └──────────────┘
        │          └─────────┘         │
        │                              │
        ▼                              ▼
┌──────────────────────────────────────────────┐
│         New Calculation Modules              │
│  ┌──────────────────────────────────────┐   │
│  │ Module 15: Black-Scholes Pricing     │   │
│  │ Module 16: Greeks Calculator         │   │
│  │ Module 17: IV Implied Calculator     │   │
│  │ Module 18: Historical Volatility     │   │
│  │ Module 19: Put-Call Parity Validator │   │
│  └──────────────────────────────────────┘   │
└──────────────────────────────────────────────┘
```

### 模塊依賴關係

```
Module 15 (BS Pricing)
    ├─> 被 Module 17 (IV Calculator) 使用
    ├─> 被 Module 19 (Parity Validator) 使用
    └─> 被 DataFetcher 作為降級方案使用

Module 16 (Greeks)
    ├─> 依賴 Module 15 (BS Pricing)
    └─> 被 DataFetcher 作為降級方案使用

Module 17 (IV Calculator)
    └─> 依賴 Module 15 (BS Pricing)

Module 18 (HV Calculator)
    └─> 獨立模塊，只依賴歷史價格數據

Module 19 (Parity Validator)
    └─> 依賴 Module 15 (BS Pricing) 用於理論價計算
```

## Components and Interfaces

### Component 1: Black-Scholes 期權定價模塊 (Module 15)

**文件位置**: `calculation_layer/module15_black_scholes.py`

**類設計**:
```python
class BlackScholesCalculator:
    """
    Black-Scholes 期權定價計算器
    
    功能:
    - 計算 Call 和 Put 期權理論價值
    - 提供標準正態分佈函數 N(x) 和 N'(x)
    - 計算 d1 和 d2 參數
    """
    
    def calculate_option_price(
        self,
        stock_price: float,
        strike_price: float,
        risk_free_rate: float,
        time_to_expiration: float,
        volatility: float,
        option_type: str = 'call'
    ) -> BSPricingResult
    
    def calculate_d1_d2(
        self,
        stock_price: float,
        strike_price: float,
        risk_free_rate: float,
        time_to_expiration: float,
        volatility: float
    ) -> Tuple[float, float]
    
    @staticmethod
    def normal_cdf(x: float) -> float
    
    @staticmethod
    def normal_pdf(x: float) -> float
```

**數據結構**:
```python
@dataclass
class BSPricingResult:
    stock_price: float
    strike_price: float
    risk_free_rate: float
    time_to_expiration: float
    volatility: float
    option_type: str
    d1: float
    d2: float
    option_price: float
    calculation_date: str
```

**核心公式**:
```
Call Price: C = S×N(d1) - K×e^(-r×T)×N(d2)
Put Price:  P = K×e^(-r×T)×N(-d2) - S×N(-d1)

d1 = [ln(S/K) + (r + σ²/2)×T] / (σ×√T)
d2 = d1 - σ×√T

其中:
S = 股價
K = 行使價
r = 無風險利率（小數形式）
T = 到期時間（年）
σ = 波動率（小數形式）
N(x) = 標準正態累積分佈函數
```

### Component 2: Greeks 計算模塊 (Module 16)

**文件位置**: `calculation_layer/module16_greeks.py`

**類設計**:
```python
class GreeksCalculator:
    """
    期權 Greeks 計算器
    
    功能:
    - 計算 Delta, Gamma, Theta, Vega, Rho
    - 支持 Call 和 Put 期權
    - 提供完整的風險指標
    """
    
    def __init__(self):
        self.bs_calculator = BlackScholesCalculator()
    
    def calculate_all_greeks(
        self,
        stock_price: float,
        strike_price: float,
        risk_free_rate: float,
        time_to_expiration: float,
        volatility: float,
        option_type: str = 'call'
    ) -> GreeksResult
    
    def calculate_delta(self, ...) -> float
    def calculate_gamma(self, ...) -> float
    def calculate_theta(self, ...) -> float
    def calculate_vega(self, ...) -> float
    def calculate_rho(self, ...) -> float
```

**數據結構**:
```python
@dataclass
class GreeksResult:
    stock_price: float
    strike_price: float
    option_type: str
    delta: float
    gamma: float
    theta: float
    vega: float
    rho: float
    calculation_date: str
    data_source: str = "Self-Calculated"
```

**核心公式**:
```
Delta (Call): Δ = N(d1)
Delta (Put):  Δ = N(d1) - 1

Gamma: Γ = N'(d1) / (S × σ × √T)

Theta (Call): Θ = -[S×N'(d1)×σ / (2×√T)] - r×K×e^(-r×T)×N(d2)
Theta (Put):  Θ = -[S×N'(d1)×σ / (2×√T)] + r×K×e^(-r×T)×N(-d2)

Vega: ν = S × N'(d1) × √T

Rho (Call): ρ = K×T×e^(-r×T)×N(d2)
Rho (Put):  ρ = -K×T×e^(-r×T)×N(-d2)

其中 N'(x) = (1/√(2π)) × e^(-x²/2)
```

### Component 3: 隱含波動率計算模塊 (Module 17)

**文件位置**: `calculation_layer/module17_implied_volatility.py`

**類設計**:
```python
class ImpliedVolatilityCalculator:
    """
    隱含波動率反推計算器
    
    功能:
    - 從市場期權價格反推 IV
    - 使用 Newton-Raphson 迭代法
    - 提供收斂性驗證
    """
    
    def __init__(self):
        self.bs_calculator = BlackScholesCalculator()
        self.max_iterations = 100
        self.tolerance = 0.0001
    
    def calculate_implied_volatility(
        self,
        market_price: float,
        stock_price: float,
        strike_price: float,
        risk_free_rate: float,
        time_to_expiration: float,
        option_type: str = 'call',
        initial_guess: float = 0.3
    ) -> IVResult
```

**數據結構**:
```python
@dataclass
class IVResult:
    market_price: float
    implied_volatility: float
    iterations: int
    converged: bool
    bs_price: float
    price_difference: float
    calculation_date: str
```

**算法**:
```
Newton-Raphson 迭代:
σ(n+1) = σ(n) - [BS_Price(σ(n)) - Market_Price] / Vega(σ(n))

收斂條件:
|BS_Price(σ(n)) - Market_Price| < tolerance

初始猜測: σ(0) = 0.3 (30%)
最大迭代: 100次
```

### Component 4: 歷史波動率計算模塊 (Module 18)

**文件位置**: `calculation_layer/module18_historical_volatility.py`

**類設計**:
```python
class HistoricalVolatilityCalculator:
    """
    歷史波動率計算器
    
    功能:
    - 計算歷史波動率 (HV)
    - 支持多種回溯期間
    - 提供 IV/HV 比率分析
    """
    
    def calculate_hv(
        self,
        price_series: pd.Series,
        window: int = 30,
        trading_days_per_year: int = 252
    ) -> HVResult
    
    def calculate_iv_hv_ratio(
        self,
        implied_volatility: float,
        historical_volatility: float
    ) -> IVHVRatioResult
```

**數據結構**:
```python
@dataclass
class HVResult:
    historical_volatility: float
    window_days: int
    data_points: int
    start_date: str
    end_date: str
    calculation_date: str

@dataclass
class IVHVRatioResult:
    implied_volatility: float
    historical_volatility: float
    iv_hv_ratio: float
    assessment: str  # "IV高估", "IV低估", "合理"
    calculation_date: str
```

**核心公式**:
```
對數收益率: r(i) = ln(P(i) / P(i-1))

歷史波動率: HV = √[Σ(r(i) - r̄)² / (n-1)] × √252

IV/HV 比率分析:
- 比率 > 1.2: IV高估（市場預期波動大於歷史）
- 比率 < 0.8: IV低估（市場預期波動小於歷史）
- 0.8 ≤ 比率 ≤ 1.2: 合理範圍
```

### Component 5: Put-Call Parity 驗證模塊 (Module 19)

**文件位置**: `calculation_layer/module19_put_call_parity.py`

**類設計**:
```python
class PutCallParityValidator:
    """
    Put-Call Parity 驗證器
    
    功能:
    - 驗證看漲-看跌平價關係
    - 識別套利機會
    - 計算理論利潤
    """
    
    def __init__(self):
        self.bs_calculator = BlackScholesCalculator()
    
    def validate_parity(
        self,
        call_price: float,
        put_price: float,
        stock_price: float,
        strike_price: float,
        risk_free_rate: float,
        time_to_expiration: float,
        transaction_cost: float = 0.005
    ) -> ParityResult
```

**數據結構**:
```python
@dataclass
class ParityResult:
    call_price: float
    put_price: float
    stock_price: float
    strike_price: float
    theoretical_difference: float
    actual_difference: float
    deviation: float
    deviation_percentage: float
    arbitrage_opportunity: bool
    theoretical_profit: float
    strategy: str
    calculation_date: str
```

**核心公式**:
```
Put-Call Parity (完整版):
C - P = S - K×e^(-r×T)

理論差異: Theoretical_Diff = S - K×e^(-r×T)
實際差異: Actual_Diff = C - P
偏離: Deviation = Actual_Diff - Theoretical_Diff

套利條件:
|Deviation| > Transaction_Cost

套利策略:
- 若 Deviation > 0: 沽出 Call, 買入 Put, 買入股票, 借入 K×e^(-r×T)
- 若 Deviation < 0: 買入 Call, 沽出 Put, 沽出股票, 存入 K×e^(-r×T)
```

### Component 6: DataFetcher 增強

**修改文件**: `data_layer/data_fetcher.py`

**增強內容**:
```python
class DataFetcher:
    def __init__(self, use_ibkr: bool = None):
        # 現有初始化...
        
        # 新增: 初始化自主計算模塊
        self.bs_calculator = BlackScholesCalculator()
        self.greeks_calculator = GreeksCalculator()
        self.iv_calculator = ImpliedVolatilityCalculator()
    
    def get_option_greeks(self, ...) -> Dict[str, float]:
        """
        增強的 Greeks 獲取（4級降級）:
        1. IBKR API
        2. Yahoo Finance V2
        3. 自主計算（使用 BS 模型）
        4. 默認值（僅作為最後防線）
        """
        # 方案1: IBKR
        if self.ibkr_client and self.ibkr_client.is_connected():
            try:
                greeks = self.ibkr_client.get_option_greeks(...)
                if greeks:
                    self._record_fallback('option_greeks', 'ibkr')
                    return greeks
            except Exception as e:
                self._record_api_failure('ibkr', str(e))
        
        # 方案2: Yahoo V2
        if self.yahoo_v2_client and self.yahoo_v2_client.is_authenticated():
            try:
                # 嘗試從 Yahoo V2 獲取...
                pass
            except Exception as e:
                self._record_api_failure('yahoo_v2', str(e))
        
        # 方案3: 自主計算（新增）
        try:
            logger.info("  使用自主計算 Greeks...")
            greeks_result = self.greeks_calculator.calculate_all_greeks(
                stock_price=stock_price,
                strike_price=strike,
                risk_free_rate=risk_free_rate,
                time_to_expiration=time_to_exp,
                volatility=iv,
                option_type=option_type
            )
            self._record_fallback('option_greeks', 'self_calculated')
            return greeks_result.to_dict()
        except Exception as e:
            logger.error(f"自主計算 Greeks 失敗: {e}")
        
        # 方案4: 默認值（最後防線）
        logger.warning("⚠ 所有方案失敗，使用默認值")
        self._record_fallback('option_greeks', 'default')
        return default_greeks
    
    def get_implied_volatility_with_validation(
        self,
        ticker: str,
        strike: float,
        expiration: str,
        option_type: str = 'C'
    ) -> Dict[str, Any]:
        """
        新增: 獲取 IV 並驗證
        
        返回:
        {
            'api_iv': float,
            'calculated_iv': float,
            'iv_difference': float,
            'validation_passed': bool,
            'recommended_iv': float
        }
        """
        pass
```

### Component 7: Module 1 時間因子統一

**修改文件**: `calculation_layer/module1_support_resistance.py`

**修改內容**:
```python
class SupportResistanceCalculator:
    # 統一使用交易日常量
    TRADING_DAYS_PER_YEAR = 252
    
    def calculate(self, ...) -> SupportResistanceResult:
        # 修改前: time_factor = days_to_expiration / 365.0
        # 修改後:
        time_factor = math.sqrt(days_to_expiration / self.TRADING_DAYS_PER_YEAR)
        
        # 其餘邏輯保持不變...
    
    def calculate_multi_confidence(self, ...) -> Dict:
        # 已經使用 252，保持不變
        time_factor = math.sqrt(days_to_expiration / self.TRADING_DAYS_PER_YEAR)
        
        # 其餘邏輯保持不變...
```

### Component 8: Module 2 命名優化

**修改文件**: `calculation_layer/module2_fair_value.py`

**修改內容**:
```python
# 選項1: 保持類名，增強文檔和輸出
class FairValueCalculator:
    """
    遠期理論價 (Forward Price) 計算器
    
    ⚠️ 重要說明:
    本模塊計算的是股票的遠期理論價格，不是期權的理論價值。
    
    - 若需計算期權理論價，請使用 Module 15 (Black-Scholes)
    - 本模塊用於 Module 3 的套利分析基準
    
    公式: Forward Price = Spot × e^(r×t) − Dividend
    """
    
    def calculate(self, ...) -> FairValueResult:
        # 計算邏輯保持不變
        
        result = FairValueResult(
            # ... 現有字段 ...
            calculation_method="Forward Price = Spot × e^(r×t) − Dividend (股票遠期價，非期權價)"
        )
        return result

@dataclass
class FairValueResult:
    # ... 現有字段 ...
    
    def to_dict(self) -> Dict:
        return {
            'fair_value': round(self.fair_value, 2),
            'forward_price': round(self.fair_value, 2),  # 明確標示
            'note': '此為股票遠期理論價，非期權理論價',
            # ... 其他字段 ...
        }
```

## Data Models

### 統一的計算結果基類

```python
from dataclasses import dataclass
from typing import Dict
from datetime import datetime

@dataclass
class CalculationResultBase:
    """所有計算結果的基類"""
    calculation_date: str
    
    def to_dict(self) -> Dict:
        """轉換為字典"""
        raise NotImplementedError
    
    @classmethod
    def from_dict(cls, data: Dict):
        """從字典創建"""
        raise NotImplementedError
```

### 配置常量

```python
# config/constants.py 新增

# Black-Scholes 相關常量
BS_MAX_ITERATIONS = 100
BS_TOLERANCE = 0.0001
BS_INITIAL_IV_GUESS = 0.3

# Greeks 計算常量
GREEKS_PRECISION = 6

# 歷史波動率常量
HV_DEFAULT_WINDOW = 30
HV_TRADING_DAYS_PER_YEAR = 252

# Put-Call Parity 常量
PARITY_TRANSACTION_COST = 0.005  # 0.5%
PARITY_DEVIATION_THRESHOLD = 0.01  # 1%

# IV/HV 比率閾值
IV_HV_OVERVALUED_THRESHOLD = 1.2
IV_HV_UNDERVALUED_THRESHOLD = 0.8
```

## Error Handling

### 錯誤處理策略

```python
# 1. 輸入驗證錯誤
class InvalidInputError(ValueError):
    """輸入參數無效"""
    pass

# 2. 計算收斂錯誤
class ConvergenceError(RuntimeError):
    """迭代計算未收斂"""
    pass

# 3. 數據源錯誤
class DataSourceError(RuntimeError):
    """所有數據源失敗"""
    pass

# 錯誤處理示例
def calculate_implied_volatility(self, ...):
    try:
        # 驗證輸入
        if market_price <= 0:
            raise InvalidInputError("市場價格必須大於0")
        
        # 迭代計算
        for i in range(self.max_iterations):
            # ... 計算邏輯 ...
            if converged:
                return result
        
        # 未收斂
        raise ConvergenceError(
            f"IV計算在{self.max_iterations}次迭代後未收斂"
        )
        
    except InvalidInputError as e:
        logger.error(f"輸入驗證失敗: {e}")
        raise
    except ConvergenceError as e:
        logger.warning(f"計算未收斂: {e}")
        # 返回最後一次迭代的結果，但標記為未收斂
        return IVResult(..., converged=False)
    except Exception as e:
        logger.error(f"計算失敗: {e}")
        raise
```

## Testing Strategy

### 單元測試

```python
# tests/test_module15_black_scholes.py
class TestBlackScholesCalculator:
    def test_call_option_pricing(self):
        """測試 Call 期權定價"""
        calc = BlackScholesCalculator()
        result = calc.calculate_option_price(
            stock_price=100,
            strike_price=100,
            risk_free_rate=0.05,
            time_to_expiration=1.0,
            volatility=0.2,
            option_type='call'
        )
        # 驗證結果在合理範圍內
        assert 8 < result.option_price < 12
    
    def test_put_call_parity(self):
        """測試 Put-Call Parity"""
        # C - P 應該等於 S - K×e^(-r×T)
        pass

# tests/test_module16_greeks.py
class TestGreeksCalculator:
    def test_delta_range(self):
        """測試 Delta 在合理範圍內"""
        # Call Delta: 0 到 1
        # Put Delta: -1 到 0
        pass
    
    def test_gamma_positive(self):
        """測試 Gamma 總是正數"""
        pass

# tests/test_integration.py
class TestIntegration:
    def test_data_fetcher_fallback(self):
        """測試 DataFetcher 降級策略"""
        # 模擬 IBKR 失敗，驗證自動降級到自主計算
        pass
    
    def test_module_compatibility(self):
        """測試新舊模塊兼容性"""
        # 確保新模塊不破壞現有功能
        pass
```

### 集成測試

```python
# tests/test_complete_workflow.py
class TestCompleteWorkflow:
    def test_full_analysis_with_new_modules(self):
        """測試完整分析流程（包含新模塊）"""
        # 1. 獲取數據
        # 2. 計算 BS 價格
        # 3. 計算 Greeks
        # 4. 計算 HV
        # 5. 驗證 Parity
        # 6. 生成報告
        pass
```

### 性能測試

```python
# tests/test_performance.py
class TestPerformance:
    def test_bs_calculation_speed(self):
        """測試 BS 計算性能"""
        # 應在 1ms 內完成單次計算
        pass
    
    def test_iv_convergence_speed(self):
        """測試 IV 反推收斂速度"""
        # 應在 10 次迭代內收斂
        pass
```

## Implementation Notes

### 開發順序

1. **Phase 1: 核心計算模塊**（優先級：高）
   - Module 15: Black-Scholes
   - Module 16: Greeks
   - 單元測試

2. **Phase 2: 進階計算模塊**（優先級：高）
   - Module 17: IV Calculator
   - Module 18: HV Calculator
   - Module 19: Parity Validator
   - 單元測試

3. **Phase 3: 集成和修復**（優先級：中）
   - DataFetcher 增強
   - Module 1 時間因子統一
   - Module 2 命名優化
   - 集成測試

4. **Phase 4: 文檔和驗證**（優先級：中）
   - 完善所有文檔
   - 性能測試
   - 用戶驗收測試

### 代碼風格

- 遵循 PEP 8
- 使用 Type Hints
- 完整的 Docstring
- 詳細的註釋（特別是公式推導）

### 依賴管理

```python
# requirements.txt 新增
scipy>=1.9.0  # 用於統計函數
numpy>=1.23.0  # 用於數值計算
```

### 向後兼容性

- 所有現有 API 保持不變
- 新增功能通過新方法提供
- 降級策略透明，不影響現有用戶

## Performance Considerations

### 計算優化

1. **緩存常用計算**
   - 標準正態分佈函數值
   - d1, d2 參數

2. **向量化計算**
   - 使用 NumPy 進行批量計算
   - 避免 Python 循環

3. **早期退出**
   - IV 迭代達到精度後立即返回
   - 輸入驗證失敗快速返回

### 內存管理

- 大型 DataFrame 使用迭代器
- 及時釋放不需要的數據
- 避免重複計算

## Security Considerations

- 輸入驗證防止注入攻擊
- API 密鑰安全存儲
- 日誌不包含敏感信息
- 錯誤信息不洩露系統細節

## Deployment Strategy

### 部署步驟

1. 備份現有系統
2. 安裝新依賴
3. 部署新模塊
4. 運行測試套件
5. 逐步啟用新功能
6. 監控系統性能

### 回滾計劃

- 保留舊版本代碼
- 功能開關控制新模塊
- 快速回滾機制

## Monitoring and Logging

### 日誌策略

```python
# 關鍵操作日誌
logger.info("開始 BS 計算: S=$%.2f, K=$%.2f", stock_price, strike_price)
logger.info("✓ BS 計算完成: 期權價格=$%.2f", option_price)

# 降級日誌
logger.warning("⚠ IBKR API 失敗，降級到自主計算")

# 錯誤日誌
logger.error("✗ IV 計算未收斂: iterations=%d", iterations)
```

### 性能監控

- 計算時間統計
- API 調用成功率
- 降級使用頻率
- 錯誤發生率

## Documentation Requirements

### 代碼文檔

- 每個模塊的完整 README
- API 文檔（參數、返回值、示例）
- 公式推導和參考文獻

### 用戶文檔

- 使用指南
- 常見問題解答
- 故障排除指南

### 開發者文檔

- 架構設計文檔
- 測試指南
- 貢獻指南
