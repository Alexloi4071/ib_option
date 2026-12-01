# calculation_layer/module16_greeks.py
"""
模塊16: Greeks 期權風險指標計算
書籍來源: 金融工程標準模型

功能:
- 計算期權的 Greeks 風險指標
- 支持 Delta, Gamma, Theta, Vega, Rho
- 支持 Call 和 Put 期權
- 提供完整的風險管理指標

理論基礎:
Greeks 是期權價格對各種市場參數的敏感度指標，用於風險管理和對沖策略。
每個 Greek 代表期權價格對特定參數變化的偏導數。

核心公式:
─────────────────────────────────────
Delta (Δ):
  Call: Δ = N(d1)
  Put:  Δ = N(d1) - 1
  含義: 期權價格對股價變化的敏感度

Gamma (Γ):
  Γ = N'(d1) / (S × σ × √T)
  含義: Delta 對股價變化的敏感度（Delta 的變化率）

Theta (Θ):
  Call: Θ = -[S×N'(d1)×σ / (2×√T)] - r×K×e^(-r×T)×N(d2)
  Put:  Θ = -[S×N'(d1)×σ / (2×√T)] + r×K×e^(-r×T)×N(-d2)
  含義: 期權價格對時間流逝的敏感度（時間衰減）

Vega (ν):
  ν = S × N'(d1) × √T
  含義: 期權價格對波動率變化的敏感度

Rho (ρ):
  Call: ρ = K×T×e^(-r×T)×N(d2)
  Put:  ρ = -K×T×e^(-r×T)×N(-d2)
  含義: 期權價格對利率變化的敏感度

其中:
N(x) = 標準正態累積分佈函數
N'(x) = 標準正態概率密度函數 = (1/√(2π)) × e^(-x²/2)
─────────────────────────────────────

參考文獻:
- Hull, J. C. (2018). Options, Futures, and Other Derivatives (10th ed.). Pearson.
- Natenberg, S. (1994). Option Volatility and Pricing. McGraw-Hill.
"""

import logging
import math
from dataclasses import dataclass
from typing import Dict
from datetime import datetime

from utils.options_calendar import CALENDAR_DAYS_PER_YEAR, CALENDAR_THETA_BASIS

# 導入 Module 15 的 Black-Scholes 計算器 和 AmericanOptionPricer
try:
    from calculation_layer.module15_black_scholes import BlackScholesCalculator
    from calculation_layer.american_option_pricer import AmericanOptionPricer
except ImportError:
    from module15_black_scholes import BlackScholesCalculator
    from american_option_pricer import AmericanOptionPricer

logger = logging.getLogger(__name__)


@dataclass
class GreeksResult:
    """Greeks 計算結果"""
    stock_price: float
    strike_price: float
    risk_free_rate: float
    time_to_expiration: float
    volatility: float
    option_type: str
    delta: float
    gamma: float
    theta: float
    vega: float
    rho: float
    calculation_date: str
    data_source: str = "Self-Calculated"
    model: str = "Black-Scholes Greeks"
    theta_unit: str = "USD per calendar day"
    vega_unit: str = "USD per volatility point"
    theta_day_count_basis: str = CALENDAR_THETA_BASIS
    theta_day_count_basis_verified: bool = True
    vega_basis: str = "1 volatility point"
    
    def to_dict(self) -> Dict:
        """轉換為字典"""
        return {
            'stock_price': round(self.stock_price, 2),
            'strike_price': round(self.strike_price, 2),
            'risk_free_rate': round(self.risk_free_rate, 6),
            'time_to_expiration': round(self.time_to_expiration, 4),
            'volatility': round(self.volatility, 4),
            'option_type': self.option_type,
            'delta': round(self.delta, 6),
            'gamma': round(self.gamma, 6),
            'theta': round(self.theta, 6),
            'vega': round(self.vega, 6),
            'rho': round(self.rho, 6),
            'calculation_date': self.calculation_date,
            'data_source': self.data_source,
            'model': self.model,
            'theta_unit': self.theta_unit,
            'vega_unit': self.vega_unit,
            'theta_day_count_basis': self.theta_day_count_basis,
            'theta_day_count_basis_verified': self.theta_day_count_basis_verified,
            'vega_basis': self.vega_basis,
        }


class GreeksCalculator:
    """
    期權 Greeks 計算器
    
    功能:
    - 計算 Delta, Gamma, Theta, Vega, Rho
    - 支持 Call 和 Put 期權
    - 提供完整的風險指標
    - 依賴 Module 15 的 Black-Scholes 計算器
    
    使用示例:
    >>> calculator = GreeksCalculator()
    >>> result = calculator.calculate_all_greeks(
    ...     stock_price=100,
    ...     strike_price=100,
    ...     risk_free_rate=0.05,
    ...     time_to_expiration=1.0,
    ...     volatility=0.2,
    ...     option_type='call'
    ... )
    >>> print(f"Delta: {result.delta:.4f}")
    >>> print(f"Gamma: {result.gamma:.4f}")
    """
    
    def __init__(self):
        """初始化 Greeks 計算器"""
        self.bs_calculator = BlackScholesCalculator()
        self.am_pricer = AmericanOptionPricer()
        logger.info("* Greeks 計算器已初始化")
    
    def calculate_delta(
        self,
        stock_price: float,
        strike_price: float,
        risk_free_rate: float,
        time_to_expiration: float,
        volatility: float,
        option_type: str = 'call',
        dividend_yield: float = 0.0,  # 🆕 Fix 6: 股息率支持
        is_american: bool = True,
        discrete_dividends: list = None
    ) -> float:
        """
        計算 Delta
        
        Delta 衡量期權價格對股價變化的敏感度。
        
        參數:
            stock_price: 當前股價
            strike_price: 行使價
            risk_free_rate: 無風險利率
            time_to_expiration: 到期時間（年）
            volatility: 波動率
            option_type: 期權類型 ('call' 或 'put')
        
        返回:
            float: Delta 值
                Call: 0 到 1 之間
                Put: -1 到 0 之間
        
        公式:
            Call Delta: Δ = N(d1)
            Put Delta:  Δ = N(d1) - 1
        
        解釋:
            - Delta = 0.5 表示股價上漲 $1，期權價格上漲 $0.50
            - Call Delta 為正，Put Delta 為負
            - ATM 期權的 Delta 約為 ±0.5
        """
        try:
            if is_american:
                logger.debug(f"  使用美式二叉樹模型計算單獨 Delta ({option_type})...")
                am_result = self.am_pricer.calculate_american_price(
                    stock_price=stock_price, strike_price=strike_price,
                    risk_free_rate=risk_free_rate, time_to_expiration=time_to_expiration,
                    volatility=volatility, option_type=option_type,
                    dividend_yield=dividend_yield, discrete_dividends=discrete_dividends,
                    steps=500
                )
                delta = am_result.delta
            else:
                # 計算 d1
                d1, _ = self.bs_calculator.calculate_d1_d2(
                    stock_price, strike_price, risk_free_rate,
                    time_to_expiration, volatility, dividend_yield
                )
                
                # 計算 Delta
                option_type_lower = option_type.lower()
                
                if option_type_lower == 'call':
                    # Call Delta: N(d1)
                    delta = math.exp(-dividend_yield * time_to_expiration) * self.bs_calculator.normal_cdf(d1)
                elif option_type_lower == 'put':
                    # Put Delta: N(d1) - 1
                    delta = math.exp(-dividend_yield * time_to_expiration) * (self.bs_calculator.normal_cdf(d1) - 1)
                else:
                    raise ValueError(f"無效的期權類型: {option_type}")
            
            logger.debug(f"  Delta ({option_type}): {delta:.6f}")
            
            return delta
            
        except Exception as e:
            logger.error(f"✗ 計算 Delta 失敗: {e}")
            raise

    def calculate_gamma(
        self,
        stock_price: float,
        strike_price: float,
        risk_free_rate: float,
        time_to_expiration: float,
        volatility: float,
        dividend_yield: float = 0.0,  # 🆕 Fix 6: 股息率支持
        is_american: bool = True,
        discrete_dividends: list = None
    ) -> float:
        """
        計算 Gamma
        
        Gamma 衡量 Delta 對股價變化的敏感度（Delta 的變化率）。
        Gamma 對 Call 和 Put 期權都是相同的（總是正數）。
        
        參數:
            stock_price: 當前股價
            strike_price: 行使價
            risk_free_rate: 無風險利率
            time_to_expiration: 到期時間（年）
            volatility: 波動率
        
        返回:
            float: Gamma 值（總是正數）
        
        公式:
            Γ = N'(d1) / (S × σ × √T)
        
        解釋:
            - Gamma 總是正數
            - ATM 期權的 Gamma 最大
            - Gamma 衡量對沖組合的穩定性
            - 高 Gamma 意味著需要頻繁調整對沖
        """
        try:
            # 🔧 BUG-16-02 Fix: T=0 時避免 ZeroDivisionError
            if time_to_expiration < 1e-10:
                logger.debug("  Gamma: 0.0 (T≈0, 到期時 Gamma 趨向 0)")
                return 0.0

            if is_american:
                logger.debug(f"  使用美式二叉樹模型計算單獨 Gamma...")
                # Call vs Put Gamma 應該是一樣的，但是為了統一輸入我們使用 call
                am_result = self.am_pricer.calculate_american_price(
                    stock_price=stock_price, strike_price=strike_price,
                    risk_free_rate=risk_free_rate, time_to_expiration=time_to_expiration,
                    volatility=volatility, option_type='call',
                    dividend_yield=dividend_yield, discrete_dividends=discrete_dividends,
                    steps=500
                )
                gamma = am_result.gamma
            else:
                # 計算 d1
                d1, _ = self.bs_calculator.calculate_d1_d2(
                    stock_price, strike_price, risk_free_rate,
                    time_to_expiration, volatility, dividend_yield
                )
                
                # 計算 Gamma
                # Γ = N'(d1) / (S × σ × √T)
                sqrt_t = math.sqrt(time_to_expiration)
                gamma = (math.exp(-dividend_yield * time_to_expiration) * self.bs_calculator.normal_pdf(d1) / 
                        (stock_price * volatility * sqrt_t))
            
            logger.debug(f"  Gamma: {gamma:.6f}")
            
            # 驗證 Gamma 為正數
            if gamma < 0:
                logger.warning(f"⚠ Gamma 應該為正數，但得到: {gamma}")
            
            return gamma
            
        except Exception as e:
            logger.error(f"✗ 計算 Gamma 失敗: {e}")
            raise
    
    def _calculate_theta_annual(
        self,
        stock_price: float,
        strike_price: float,
        risk_free_rate: float,
        time_to_expiration: float,
        volatility: float,
        option_type: str = 'call',
        dividend_yield: float = 0.0  # 🆕 Fix 6: 股息率支持
    ) -> float:
        """
        計算年化 Theta（內部方法）
        
        參數:
            stock_price: 當前股價
            strike_price: 行使價
            risk_free_rate: 無風險利率
            time_to_expiration: 到期時間（年）
            volatility: 波動率
            option_type: 期權類型 ('call' 或 'put')
        
        返回:
            float: 年化 Theta 值
        
        公式:
            Call: Θ = -[S×N'(d1)×σ / (2×√T)] - r×K×e^(-r×T)×N(d2)
            Put:  Θ = -[S×N'(d1)×σ / (2×√T)] + r×K×e^(-r×T)×N(-d2)
        """
        # 🔧 BUG-16-02 Fix: T=0 時避免 ZeroDivisionError
        if time_to_expiration < 1e-10:
            logger.debug("  Theta: 0.0 (T≈0, 到期時 Theta 趨向 0)")
            return 0.0
        
        # 計算 d1 和 d2
        d1, d2 = self.bs_calculator.calculate_d1_d2(
            stock_price, strike_price, risk_free_rate,
            time_to_expiration, volatility, dividend_yield
        )
        
        # 計算共同項
        sqrt_t = math.sqrt(time_to_expiration)
        discount_factor = math.exp(-risk_free_rate * time_to_expiration)
        
        # 第一項（對 Call 和 Put 都相同）
        term1 = -(stock_price * math.exp(-dividend_yield * time_to_expiration) * self.bs_calculator.normal_pdf(d1) * volatility) / (2 * sqrt_t)
        
        # 第二項（Call 和 Put 不同）
        option_type_lower = option_type.lower()
        
        if option_type_lower == 'call':
            # Call Theta
            term2 = -risk_free_rate * strike_price * discount_factor * self.bs_calculator.normal_cdf(d2)
            theta_annual = term1 + term2 + dividend_yield * stock_price * math.exp(-dividend_yield * time_to_expiration) * self.bs_calculator.normal_cdf(d1)
        elif option_type_lower == 'put':
            # Put Theta
            term2 = risk_free_rate * strike_price * discount_factor * self.bs_calculator.normal_cdf(-d2)
            theta_annual = term1 + term2 - dividend_yield * stock_price * math.exp(-dividend_yield * time_to_expiration) * self.bs_calculator.normal_cdf(-d1)
        else:
            raise ValueError(f"無效的期權類型: {option_type}")
        
        return theta_annual

    def calculate_theta(
        self,
        stock_price: float,
        strike_price: float,
        risk_free_rate: float,
        time_to_expiration: float,
        volatility: float,
        option_type: str = 'call',
        dividend_yield: float = 0.0,  # 🆕 Fix 6: 股息率支持
        is_american: bool = True,
        discrete_dividends: list = None
    ) -> float:
        """
        計算 Theta（每日時間衰減）
        
        Theta 衡量期權價格對時間流逝的敏感度（時間衰減）。
        通常為負數，表示隨著時間流逝，期權價值減少。
        
        參數:
            stock_price: 當前股價
            strike_price: 行使價
            risk_free_rate: 無風險利率
            time_to_expiration: 到期時間（年）
            volatility: 波動率
            option_type: 期權類型 ('call' 或 'put')
        
        返回:
            float: 每日曆日 Theta 值（美元／日曆日）
        
        公式:
            Call: Θ = -[S×N'(d1)×σ / (2×√T)] - r×K×e^(-r×T)×N(d2)
            Put:  Θ = -[S×N'(d1)×σ / (2×√T)] + r×K×e^(-r×T)×N(-d2)
            每日 Theta = 年化 Theta / 365 個日曆日
        
        解釋:
            - Theta 通常為負（時間衰減）
            - ATM 期權的 Theta 最大（絕對值）
            - 接近到期時，Theta 加速
            - 返回值為每日衰減金額，例如 -0.05 表示每天損失 $0.05
        """
        try:
            if is_american:
                logger.debug(f"  使用美式二叉樹模型計算單獨 Theta ({option_type})...")
                if time_to_expiration < 1e-10:
                    logger.debug("  Theta: 0.0 (T≈0, 到期時 Theta 趨向 0)")
                    return 0.0
                am_result = self.am_pricer.calculate_american_price(
                    stock_price=stock_price, strike_price=strike_price,
                    risk_free_rate=risk_free_rate, time_to_expiration=time_to_expiration,
                    volatility=volatility, option_type=option_type,
                    dividend_yield=dividend_yield, discrete_dividends=discrete_dividends,
                    steps=500
                )
                theta_daily = am_result.theta
                theta_annual = theta_daily * CALENDAR_DAYS_PER_YEAR
            else:
                # 計算年化 Theta
                theta_annual = self._calculate_theta_annual(
                    stock_price, strike_price, risk_free_rate,
                    time_to_expiration, volatility, option_type, dividend_yield
                )
                
                theta_daily = theta_annual / CALENDAR_DAYS_PER_YEAR
            
            # 記錄年化值和每日值以便驗證
            logger.debug(f"  Theta ({option_type}): 年化={theta_annual:.6f}, 每日={theta_daily:.6f} ($/天)")
            
            return theta_daily
            
        except Exception as e:
            logger.error(f"✗ 計算 Theta 失敗: {e}")
            raise
    
    def calculate_vega(
        self,
        stock_price: float,
        strike_price: float,
        risk_free_rate: float,
        time_to_expiration: float,
        volatility: float,
        option_type: str = 'call',  # Added for unified interface, though vega same
        dividend_yield: float = 0.0,  # 🆕 Fix 6: 股息率支持
        is_american: bool = True,
        discrete_dividends: list = None
    ) -> float:
        """
        計算 Vega
        
        Vega 衡量期權價格對波動率變化的敏感度。
        Vega 對 Call 和 Put 期權都是相同的（總是正數）。
        
        參數:
            stock_price: 當前股價
            strike_price: 行使價
            risk_free_rate: 無風險利率
            time_to_expiration: 到期時間（年）
            volatility: 波動率
        
        返回:
            float: Vega 值（單位：美元/百分點 或 $/%)
                   表示隱含波動率(IV)變化 1 個百分點時，期權價格的變化金額
        
        公式:
            ν = S × N'(d1) × √T / 100
        
        單位說明:
            **重要**: 本函數返回的 Vega 單位為「美元/百分點」($/%)
            
            - Vega = 0.20 表示：
              * 當 IV 從 20% 變為 21% 時（變化 1 個百分點），期權價格增加 $0.20
              * 當 IV 從 30% 變為 31% 時（變化 1 個百分點），期權價格增加 $0.20
            
            - 計算 IV 變化對價格的影響：
              * ΔPrice = Vega × ΔIV_百分點
              * 例如：Vega = 0.25，IV 從 25% 升至 30%（變化 5 個百分點）
                       ΔPrice = 0.25 × 5 = $1.25
            
            - **注意**: 已經除以 100，無需再次除以 100
              * ✓ 正確: price_change = vega * iv_change_in_percentage_points
              * ✗ 錯誤: price_change = vega * iv_change_in_percentage_points / 100
        
        使用示例:
            >>> calc = GreeksCalculator()
            >>> vega = calc.calculate_vega(
            ...     stock_price=100, strike_price=100,
            ...     risk_free_rate=0.05, time_to_expiration=1.0,
            ...     volatility=0.20
            ... )
            >>> # vega ≈ 0.3989
            >>> 
            >>> # 計算 IV 從 20% 升至 25% 的價格變化
            >>> iv_change = 5  # 5 個百分點
            >>> price_change = vega * iv_change
            >>> # price_change ≈ 0.3989 * 5 = 1.9945
        
        特性:
            - Vega 總是正數（買入期權總是做多波動率）
            - ATM 期權的 Vega 最大
            - 長期期權的 Vega 更大
            - Call 和 Put 的 Vega 相同（相同行使價和到期日）
        """
        try:
            if is_american:
                logger.debug(f"  使用美式二叉樹模型計算單獨 Vega (Bump Method)...")
                # 計算 Vega (Bump 1%)
                am_result = self.am_pricer.calculate_american_price(
                    stock_price=stock_price,
                    strike_price=strike_price,
                    risk_free_rate=risk_free_rate,
                    time_to_expiration=time_to_expiration,
                    volatility=volatility,
                    option_type=option_type,
                    dividend_yield=dividend_yield,
                    discrete_dividends=discrete_dividends,
                    steps=500
                )
                vega_bump_res = self.am_pricer.calculate_american_price(
                    stock_price=stock_price,
                    strike_price=strike_price,
                    risk_free_rate=risk_free_rate,
                    time_to_expiration=time_to_expiration,
                    volatility=volatility + 0.01,
                    option_type=option_type,
                    dividend_yield=dividend_yield,
                    discrete_dividends=discrete_dividends,
                    steps=500
                )
                vega = max(0.0, vega_bump_res.american_price - am_result.american_price)
            else:
                # 計算 d1
                d1, _ = self.bs_calculator.calculate_d1_d2(
                    stock_price, strike_price, risk_free_rate,
                    time_to_expiration, volatility, dividend_yield
                )
                
                # 計算 Vega
                # ν = S × N'(d1) × √T / 100
                sqrt_t = math.sqrt(time_to_expiration)
                vega = stock_price * math.exp(-dividend_yield * time_to_expiration) * self.bs_calculator.normal_pdf(d1) * sqrt_t / 100
                
            logger.debug(f"  Vega: {vega:.6f}")
            
            # 驗證 Vega 為正數
            if vega < 0:
                logger.warning(f"⚠ Vega 應該為正數，但得到: {vega}")
            
            return vega
            
        except Exception as e:
            logger.error(f"✗ 計算 Vega 失敗: {e}")
            raise
    
    def calculate_rho(
        self,
        stock_price: float,
        strike_price: float,
        risk_free_rate: float,
        time_to_expiration: float,
        volatility: float,
        option_type: str = 'call',
        dividend_yield: float = 0.0,  # 🆕 Fix 6: 股息率支持
        is_american: bool = True,
        discrete_dividends: list = None
    ) -> float:
        """
        計算 Rho
        
        Rho 衡量期權價格對利率變化的敏感度。
        
        參數:
            stock_price: 當前股價
            strike_price: 行使價
            risk_free_rate: 無風險利率
            time_to_expiration: 到期時間（年）
            volatility: 波動率
            option_type: 期權類型 ('call' 或 'put')
        
        返回:
            float: Rho 值（對 1% 利率變化的敏感度）
        
        公式:
            Call: ρ = K×T×e^(-r×T)×N(d2)
            Put:  ρ = -K×T×e^(-r×T)×N(-d2)
        
        解釋:
            - Call Rho 為正，Put Rho 為負
            - 長期期權的 Rho 更大
            - 在低利率環境下，Rho 的影響較小
        """
        try:
            if is_american:
                logger.debug(f"  使用美式二叉樹模型計算單獨 Rho (Bump Method)...")
                # 計算 Rho (Bump 1%)
                am_result = self.am_pricer.calculate_american_price(
                    stock_price=stock_price,
                    strike_price=strike_price,
                    risk_free_rate=risk_free_rate,
                    time_to_expiration=time_to_expiration,
                    volatility=volatility,
                    option_type=option_type,
                    dividend_yield=dividend_yield,
                    discrete_dividends=discrete_dividends,
                    steps=500
                )
                rho_bump_res = self.am_pricer.calculate_american_price(
                    stock_price=stock_price,
                    strike_price=strike_price,
                    risk_free_rate=risk_free_rate + 0.01,
                    time_to_expiration=time_to_expiration,
                    volatility=volatility,
                    option_type=option_type,
                    dividend_yield=dividend_yield,
                    discrete_dividends=discrete_dividends,
                    steps=500
                )
                rho = rho_bump_res.american_price - am_result.american_price
            else:
                # 計算 d2
                _, d2 = self.bs_calculator.calculate_d1_d2(
                    stock_price, strike_price, risk_free_rate,
                    time_to_expiration, volatility, dividend_yield
                )
                
                # 計算折現因子
                discount_factor = math.exp(-risk_free_rate * time_to_expiration)
                
                # 計算 Rho
                option_type_lower = option_type.lower()
                
                if option_type_lower == 'call':
                    # Fix 2: Call Rho: K×T×e^(-r×T)×N(d2) / 100（業界標準：每1%利率變化）
                    rho = strike_price * time_to_expiration * discount_factor * self.bs_calculator.normal_cdf(d2) / 100
                elif option_type_lower == 'put':
                    # Fix 2: Put Rho: -K×T×e^(-r×T)×N(-d2) / 100（業界標準：每1%利率變化）
                    rho = -strike_price * time_to_expiration * discount_factor * self.bs_calculator.normal_cdf(-d2) / 100
                else:
                    raise ValueError(f"無效的期權類型: {option_type}")
            
            logger.debug(f"  Rho ({option_type}): {rho:.6f}")
            
            return rho
            
        except Exception as e:
            logger.error(f"✗ 計算 Rho 失敗: {e}")
            raise
    
    def calculate_all_greeks(
        self,
        stock_price: float,
        strike_price: float,
        risk_free_rate: float,
        time_to_expiration: float,
        volatility: float,
        option_type: str = 'call',
        dividend_yield: float = 0.0,  # 🆕 Fix 6: 股息率（對高股息股如 VZ 影響顯著）
        discrete_dividends: list = None,
        calculation_date: str = None,
        is_american: bool = True  # 預設為美股期權（支援提早履約）
    ) -> GreeksResult:
        """
        計算所有 Greeks
        
        一次性計算所有風險指標，提高效率。
        
        參數:
            stock_price: 當前股價
            strike_price: 行使價
            risk_free_rate: 無風險利率（年化，小數形式）
            time_to_expiration: 到期時間（年）
            volatility: 波動率（年化，小數形式）
            option_type: 期權類型 ('call' 或 'put')
            calculation_date: 計算日期（YYYY-MM-DD 格式）
        
        返回:
            GreeksResult: 包含所有 Greeks 的結果對象
        
        示例:
            >>> calc = GreeksCalculator()
            >>> result = calc.calculate_all_greeks(
            ...     stock_price=100,
            ...     strike_price=100,
            ...     risk_free_rate=0.05,
            ...     time_to_expiration=1.0,
            ...     volatility=0.2,
            ...     option_type='call'
            ... )
            >>> print(f"Delta: {result.delta:.4f}")
            >>> print(f"Gamma: {result.gamma:.4f}")
            >>> print(f"Theta: {result.theta:.4f}")
            >>> print(f"Vega: {result.vega:.4f}")
            >>> print(f"Rho: {result.rho:.4f}")
        
        異常:
            ValueError: 當輸入參數無效時
        """
        try:
            logger.info(f"開始計算 Greeks...")
            logger.info(f"  股價: ${stock_price:.2f}, 行使價: ${strike_price:.2f}")
            logger.info(f"  利率: {risk_free_rate*100:.2f}%, 時間: {time_to_expiration:.4f}年")
            logger.info(f"  波動率: {volatility*100:.2f}%, 類型: {option_type}")
            
            # 驗證輸入
            if not self.bs_calculator._validate_inputs(
                stock_price, strike_price, risk_free_rate,
                time_to_expiration, volatility, option_type,
                # Greeks are downstream of the quote/IV quality gate. Avoid
                # repeating low/high solver-bound warnings here as if they
                # were fresh market observations; the contract diagnostics
                # retain the source and convergence status separately.
                emit_warnings=False,
            ):
                raise ValueError("輸入參數無效")
            
            # 獲取計算日期
            if calculation_date is None:
                calculation_date = datetime.now().strftime('%Y-%m-%d')
            
            if is_american:
                logger.info("  使用美式二叉樹模型計算 Greeks...")
                am_result = self.am_pricer.calculate_american_price(
                    stock_price=stock_price,
                    strike_price=strike_price,
                    risk_free_rate=risk_free_rate,
                    time_to_expiration=time_to_expiration,
                    volatility=volatility,
                    option_type=option_type,
                    dividend_yield=dividend_yield,
                    discrete_dividends=discrete_dividends,
                    steps=500
                )
                delta = am_result.delta
                gamma = am_result.gamma
                theta = am_result.theta
                theta_basis_verified = am_result.theta_day_count_basis_verified
                
                # 計算 Vega (Bump 1%)
                vega_bump_res = self.am_pricer.calculate_american_price(
                    stock_price=stock_price,
                    strike_price=strike_price,
                    risk_free_rate=risk_free_rate,
                    time_to_expiration=time_to_expiration,
                    volatility=volatility + 0.01,
                    option_type=option_type,
                    dividend_yield=dividend_yield,
                    discrete_dividends=discrete_dividends,
                    steps=500
                )
                vega = max(0.0, vega_bump_res.american_price - am_result.american_price)
                
                # 計算 Rho (Bump 1%)
                rho_bump_res = self.am_pricer.calculate_american_price(
                    stock_price=stock_price,
                    strike_price=strike_price,
                    risk_free_rate=risk_free_rate + 0.01,
                    time_to_expiration=time_to_expiration,
                    volatility=volatility,
                    option_type=option_type,
                    dividend_yield=dividend_yield,
                    discrete_dividends=discrete_dividends,
                    steps=500
                )
                rho = rho_bump_res.american_price - am_result.american_price
                
            else:
                theta_basis_verified = True
                # 歐式期權離散股息處理 (John Hull Ch. 15)
                # S_adj = S - PV(D); q_adj = 0  
                calc_stock_price = stock_price
                calc_dividend_yield = dividend_yield
                
                if discrete_dividends and time_to_expiration > 0:
                    valid_divs = [(t_div, amt) for t_div, amt in discrete_dividends if 0 < t_div <= time_to_expiration]
                    if valid_divs:
                        pv_divs = sum(amt * math.exp(-risk_free_rate * t_div) for t_div, amt in valid_divs)
                        calc_stock_price = max(0.01, stock_price - pv_divs)
                        calc_dividend_yield = 0.0
                        
                # 🔧 REDUP-01 Fix: 只計算一次 d1, d2，避免重複計算
                d1, d2 = self.bs_calculator.calculate_d1_d2(
                    calc_stock_price, strike_price, risk_free_rate,
                    time_to_expiration, volatility, calc_dividend_yield
                )
                
                sqrt_t = math.sqrt(time_to_expiration)
                discount_factor = math.exp(-risk_free_rate * time_to_expiration)
                option_type_lower = option_type.lower()
                
                # 計算所有歐式 Greeks
                # Delta
                if option_type_lower == 'call':
                    delta = math.exp(-calc_dividend_yield * time_to_expiration) * self.bs_calculator.normal_cdf(d1)
                else:  # put
                    delta = math.exp(-calc_dividend_yield * time_to_expiration) * (self.bs_calculator.normal_cdf(d1) - 1)
                
                # Gamma (T=0 保護)
                if time_to_expiration < 1e-10:
                    gamma = 0.0
                else:
                    gamma = (math.exp(-calc_dividend_yield * time_to_expiration) * self.bs_calculator.normal_pdf(d1) / 
                            (calc_stock_price * volatility * sqrt_t))
                
                # Theta (T=0 保護)
                if time_to_expiration < 1e-10:
                    theta = 0.0
                else:
                    # 年化 Theta
                    term1 = -(calc_stock_price * math.exp(-calc_dividend_yield * time_to_expiration) * self.bs_calculator.normal_pdf(d1) * volatility) / (2 * sqrt_t)
                    if option_type_lower == 'call':
                        term2 = -risk_free_rate * strike_price * discount_factor * self.bs_calculator.normal_cdf(d2)
                    else:  # put
                        term2 = risk_free_rate * strike_price * discount_factor * self.bs_calculator.normal_cdf(-d2)
                    theta_annual = term1 + term2 + (calc_dividend_yield * calc_stock_price * math.exp(-calc_dividend_yield * time_to_expiration) * self.bs_calculator.normal_cdf(d1) if option_type_lower == 'call' else -calc_dividend_yield * calc_stock_price * math.exp(-calc_dividend_yield * time_to_expiration) * self.bs_calculator.normal_cdf(-d1))
                    # 轉換為每日 Theta
                    theta = theta_annual / CALENDAR_DAYS_PER_YEAR
                
                # Vega
                vega = calc_stock_price * math.exp(-calc_dividend_yield * time_to_expiration) * self.bs_calculator.normal_pdf(d1) * sqrt_t / 100
                
                # Rho
                if option_type_lower == 'call':
                    rho = strike_price * time_to_expiration * discount_factor * self.bs_calculator.normal_cdf(d2) / 100
                else:  # put
                    rho = -strike_price * time_to_expiration * discount_factor * self.bs_calculator.normal_cdf(-d2) / 100
            
            logger.info(f"  計算結果:")
            logger.info(f"    Delta = {delta:.6f}")
            logger.info(f"    Gamma = {gamma:.6f}")
            logger.info(f"    Theta = {theta:.6f} (美元／日曆日)")
            logger.info(f"    Vega = {vega:.6f}")
            logger.info(f"    Rho = {rho:.6f}")
            
            # 驗證 Greeks 值是否在合理範圍
            try:
                from utils.validation import GreeksValidator
                greeks_to_validate = {
                    'delta': delta,
                    'gamma': gamma,
                    'theta': theta,
                    'vega': vega,
                    'rho': rho
                }
                validation_result = GreeksValidator.validate_greeks(greeks_to_validate)
                
                if not validation_result['is_valid']:
                    logger.warning(f"⚠ Greeks 驗證警告: {validation_result['invalid_greeks']}")
                    for greek_name in validation_result['invalid_greeks']:
                        detail = validation_result['details'].get(greek_name, {})
                        logger.warning(f"    {greek_name}: {detail.get('message', 'Unknown error')}")
            except ImportError:
                logger.debug("  Greeks 驗證模塊未安裝，跳過驗證")
            except Exception as e:
                logger.debug(f"  Greeks 驗證失敗: {e}")
            
            # 建立結果對象
            result = GreeksResult(
                stock_price=stock_price,
                strike_price=strike_price,
                risk_free_rate=risk_free_rate,
                time_to_expiration=time_to_expiration,
                volatility=volatility,
                option_type=option_type.lower(),
                delta=delta,
                gamma=gamma,
                theta=theta,
                theta_unit=('USD per calendar day' if theta_basis_verified else 'basis unverified'),
                theta_day_count_basis=(CALENDAR_THETA_BASIS if theta_basis_verified else 'unverified'),
                theta_day_count_basis_verified=theta_basis_verified,
                vega=vega,
                rho=rho,
                calculation_date=calculation_date,
                model='American Greeks (binomial approximation)' if is_american else 'Black-Scholes Greeks'
            )
            
            logger.info(f"  Greeks 計算完成")
            
            return result
            
        except Exception as e:
            logger.error(f"✗ Greeks 計算失敗: {e}")
            raise


    # ========== 交叉 Greeks (Cross Greeks) ==========
    
    def calculate_vanna(
        self,
        stock_price: float,
        strike_price: float,
        risk_free_rate: float,
        time_to_expiration: float,
        volatility: float,
        dividend_yield: float = 0.0
    ) -> float:
        """
        計算 Vanna (∂Delta/∂σ 或 ∂Vega/∂S)
        
        Vanna 衡量 Delta 對波動率變化的敏感度，或 Vega 對股價變化的敏感度。
        Vanna 對 Call 和 Put 期權都是相同的。
        
        參數:
            stock_price: 當前股價
            strike_price: 行使價
            risk_free_rate: 無風險利率（年化，小數形式）
            time_to_expiration: 到期時間（年）
            volatility: 波動率（年化，小數形式）
            dividend_yield: 股息率（年化，小數形式），默認 0
        
        返回:
            float: Vanna 值（單位與 Vega 一致：$/百分點/美元）
        
        公式:
            Vanna = -N'(d1) × d2 / σ / 100
            
            其中:
            - N'(d1) = 標準正態概率密度函數
            - d2 = d1 - σ√T
            - σ = 波動率
            - 除以 100 是為了與 Vega 的單位一致（$/百分點）
        
        單位說明:
            🔧 BUG-16-03 Fix: Vanna 單位必須與 Vega 一致
            - Vega 單位: $/百分點（已除以 100）
            - Vanna = ∂Vega/∂S，所以單位應該是: ($/百分點)/美元
            - 因此 Vanna 也需要除以 100
        
        解釋:
            - Vanna 衡量波動率變化時 Delta 的變化
            - ATM 期權的 Vanna 接近 0
            - Vanna 用於動態對沖策略調整
        
        示例:
            >>> calc = GreeksCalculator()
            >>> vanna = calc.calculate_vanna(
            ...     stock_price=100,
            ...     strike_price=100,
            ...     risk_free_rate=0.05,
            ...     time_to_expiration=1.0,
            ...     volatility=0.20
            ... )
            >>> print(f"Vanna: {vanna:.6f}")
        """
        try:
            # 計算 d1, d2
            d1, d2 = self.bs_calculator.calculate_d1_d2(
                stock_price, strike_price, risk_free_rate,
                time_to_expiration, volatility, dividend_yield
            )
            
            # 🔧 BUG-16-03 Fix: Vanna 需要除以 100 以與 Vega 單位一致
            # Vanna = -N'(d1) × d2 / σ / 100
            vanna = -self.bs_calculator.normal_pdf(d1) * d2 / volatility / 100
            
            logger.debug(f"  Vanna: {vanna:.6f}")
            
            return vanna
            
        except Exception as e:
            logger.error(f"✗ 計算 Vanna 失敗: {e}")
            raise
    
    def calculate_volga(
        self,
        stock_price: float,
        strike_price: float,
        risk_free_rate: float,
        time_to_expiration: float,
        volatility: float,
        dividend_yield: float = 0.0
    ) -> float:
        """
        計算 Volga (∂Vega/∂σ 或 ∂²C/∂σ²)
        
        Volga 衡量 Vega 對波動率變化的敏感度（Vega 的凸性）。
        Volga 對 Call 和 Put 期權都是相同的，且總是正值。
        
        參數:
            stock_price: 當前股價
            strike_price: 行使價
            risk_free_rate: 無風險利率（年化，小數形式）
            time_to_expiration: 到期時間（年）
            volatility: 波動率（年化，小數形式）
            dividend_yield: 股息率（年化，小數形式），默認 0
        
        返回:
            float: Volga 值（總是正數）
        
        公式:
            Volga = Vega_raw × d1 × d2 / σ = S × N'(d1) × √T × d1 × d2 / σ
            
            其中:
            - S = 股價
            - N'(d1) = 標準正態概率密度函數
            - √T = 到期時間的平方根
            - d1, d2 = Black-Scholes 參數
            - σ = 波動率
        
        解釋:
            - Volga 總是正值（Vega 的凸性）
            - ATM 期權的 Volga 最大
            - Volga 用於分析 Vega 的非線性特性
            - 高 Volga 意味著 Vega 對波動率變化敏感
        
        示例:
            >>> calc = GreeksCalculator()
            >>> volga = calc.calculate_volga(
            ...     stock_price=100,
            ...     strike_price=100,
            ...     risk_free_rate=0.05,
            ...     time_to_expiration=1.0,
            ...     volatility=0.20
            ... )
            >>> print(f"Volga: {volga:.6f}")
        """
        try:
            # 計算 d1, d2
            d1, d2 = self.bs_calculator.calculate_d1_d2(
                stock_price, strike_price, risk_free_rate,
                time_to_expiration, volatility, dividend_yield
            )
            
            # 🔧 BUG-16-01 Fix: Volga 公式需要包含 √T 因子
            # Volga = S × N'(d1) × √T × d1 × d2 / σ
            sqrt_t = math.sqrt(time_to_expiration)
            volga = stock_price * self.bs_calculator.normal_pdf(d1) * sqrt_t * d1 * d2 / volatility
            
            logger.debug(f"  Volga: {volga:.6f}")
            
            # 驗證 Volga 為正數
            if volga < 0:
                logger.warning(f"⚠ Volga 應該為正數，但得到: {volga}")
            
            return volga
            
        except Exception as e:
            logger.error(f"✗ 計算 Volga 失敗: {e}")
            raise
    
    def calculate_charm(
        self,
        stock_price: float,
        strike_price: float,
        risk_free_rate: float,
        time_to_expiration: float,
        volatility: float,
        option_type: str = 'call',
        dividend_yield: float = 0.0
    ) -> float:
        """
        計算 Charm (∂Delta/∂T 或 Delta Decay)
        
        Charm 衡量 Delta 對時間流逝的變化（Delta 的時間衰減）。
        
        參數:
            stock_price: 當前股價
            strike_price: 行使價
            risk_free_rate: 無風險利率（年化，小數形式）
            time_to_expiration: 到期時間（年）
            volatility: 波動率（年化，小數形式）
            option_type: 期權類型 ('call' 或 'put')
            dividend_yield: 股息率（年化，小數形式），默認 0
        
        返回:
            float: Charm 值（每日 Delta 變化）
        
        公式:
            Charm_annual = -N'(d1) × [2rT - d2×σ×√T] / (2T×σ×√T)
            Charm_daily = Charm_annual / 252
            
            其中:
            - N'(d1) = 標準正態概率密度函數
            - r = 無風險利率
            - T = 到期時間
            - σ = 波動率
            - 252 = 一年交易日數
        
        單位說明:
            返回每交易日 Charm
            - 原公式計算的是年化 Charm
            - 除以 252 轉換為每日 Charm
            - Charm 使用 252 個交易日的日數基準
        
        解釋:
            - Charm 衡量時間流逝對 Delta 的影響
            - ATM Call 的 Charm 通常為負值
            - ATM Put 的 Charm 通常為正值
            - Charm 用於預測對沖組合的 Delta 變化
        
        示例:
            >>> calc = GreeksCalculator()
            >>> charm = calc.calculate_charm(
            ...     stock_price=100,
            ...     strike_price=100,
            ...     risk_free_rate=0.05,
            ...     time_to_expiration=1.0,
            ...     volatility=0.20,
            ...     option_type='call'
            ... )
            >>> print(f"Charm (daily): {charm:.6f}")
        """
        try:
            # 計算 d1, d2
            d1, d2 = self.bs_calculator.calculate_d1_d2(
                stock_price, strike_price, risk_free_rate,
                time_to_expiration, volatility, dividend_yield
            )
            
            sqrt_t = math.sqrt(time_to_expiration)
            
            # Charm_annual = -N'(d1) × [2rT - d2×σ×√T] / (2T×σ×√T)
            numerator = 2 * risk_free_rate * time_to_expiration - d2 * volatility * sqrt_t
            denominator = 2 * time_to_expiration * volatility * sqrt_t
            
            charm_annual = -self.bs_calculator.normal_pdf(d1) * numerator / denominator
            
            # 轉換為每交易日 Charm
            charm_daily = charm_annual / 252.0
            
            # Call 和 Put 的 Charm 公式相同（在 Black-Scholes 框架下）
            # 但符號可能不同
            
            logger.debug(f"  Charm ({option_type}, daily): {charm_daily:.6f}")
            
            return charm_daily
            
        except Exception as e:
            logger.error(f"✗ 計算 Charm 失敗: {e}")
            raise
    
    def calculate_all_cross_greeks(
        self,
        stock_price: float,
        strike_price: float,
        risk_free_rate: float,
        time_to_expiration: float,
        volatility: float,
        option_type: str = 'call',
        dividend_yield: float = 0.0
    ) -> Dict[str, float]:
        """
        計算所有交叉 Greeks
        
        一次性計算 Vanna, Volga, Charm 三個交叉 Greeks。
        
        參數:
            stock_price: 當前股價
            strike_price: 行使價
            risk_free_rate: 無風險利率（年化，小數形式）
            time_to_expiration: 到期時間（年）
            volatility: 波動率（年化，小數形式）
            option_type: 期權類型 ('call' 或 'put')
            dividend_yield: 股息率（年化，小數形式），默認 0
        
        返回:
            Dict[str, float]: {
                'vanna': float,  # ∂Delta/∂σ
                'volga': float,  # ∂Vega/∂σ
                'charm': float   # ∂Delta/∂T
            }
        
        示例:
            >>> calc = GreeksCalculator()
            >>> cross_greeks = calc.calculate_all_cross_greeks(
            ...     stock_price=100,
            ...     strike_price=100,
            ...     risk_free_rate=0.05,
            ...     time_to_expiration=1.0,
            ...     volatility=0.20,
            ...     option_type='call'
            ... )
            >>> print(f"Vanna: {cross_greeks['vanna']:.6f}")
            >>> print(f"Volga: {cross_greeks['volga']:.6f}")
            >>> print(f"Charm: {cross_greeks['charm']:.6f}")
        """
        logger.info(f"開始計算交叉 Greeks...")
        
        return {
            'vanna': self.calculate_vanna(
                stock_price, strike_price, risk_free_rate,
                time_to_expiration, volatility, dividend_yield
            ),
            'volga': self.calculate_volga(
                stock_price, strike_price, risk_free_rate,
                time_to_expiration, volatility, dividend_yield
            ),
            'charm': self.calculate_charm(
                stock_price, strike_price, risk_free_rate,
                time_to_expiration, volatility, option_type, dividend_yield
            )
        }


# 使用示例和測試
if __name__ == "__main__":
    import logging
    logging.basicConfig(level=logging.INFO)
    
    calculator = GreeksCalculator()
    
    print("\n" + "=" * 70)
    print("模塊16: Greeks 期權風險指標計算")
    print("=" * 70)
    
    # 例子1: ATM Call 期權的 Greeks
    print("\n【例子1】ATM Call 期權的 Greeks")
    print("-" * 70)
    
    result1 = calculator.calculate_all_greeks(
        stock_price=100.0,
        strike_price=100.0,
        risk_free_rate=0.05,
        time_to_expiration=1.0,
        volatility=0.2,
        option_type='call'
    )
    
    print(f"\n計算結果:")
    print(f"  股價: ${result1.stock_price:.2f}")
    print(f"  行使價: ${result1.strike_price:.2f}")
    print(f"  期權類型: {result1.option_type.upper()}")
    print(f"\nGreeks:")
    print(f"  Delta:  {result1.delta:>10.6f}  (股價變化 $1 → 期權價格變化 ${result1.delta:.2f})")
    print(f"  Gamma:  {result1.gamma:>10.6f}  (股價變化 $1 → Delta 變化 {result1.gamma:.6f})")
    print(f"  Theta:  {result1.theta:>10.6f}  (每日曆日時間衰減)")
    print(f"  Vega:   {result1.vega:>10.6f}  (IV 變化 1 個百分點 → 期權價格變化 ${result1.vega:.4f})")
    print(f"  Rho:    {result1.rho:>10.6f}  (利率變化 1 個百分點 → 期權價格變化 ${result1.rho:.4f})")
    
    # 例子2: ATM Put 期權的 Greeks
    print("\n【例子2】ATM Put 期權的 Greeks")
    print("-" * 70)
    
    result2 = calculator.calculate_all_greeks(
        stock_price=100.0,
        strike_price=100.0,
        risk_free_rate=0.05,
        time_to_expiration=1.0,
        volatility=0.2,
        option_type='put'
    )
    
    print(f"\n計算結果:")
    print(f"  期權類型: {result2.option_type.upper()}")
    print(f"\nGreeks:")
    print(f"  Delta:  {result2.delta:>10.6f}  (注: Put Delta 為負)")
    print(f"  Gamma:  {result2.gamma:>10.6f}  (與 Call 相同)")
    print(f"  Theta:  {result2.theta:>10.6f}")
    print(f"  Vega:   {result2.vega:>10.6f}  (與 Call 相同)")
    print(f"  Rho:    {result2.rho:>10.6f}  (注: Put Rho 為負)")
    
    # 例子3: ITM Call 期權的 Greeks
    print("\n【例子3】ITM Call 期權的 Greeks (股價 > 行使價)")
    print("-" * 70)
    
    result3 = calculator.calculate_all_greeks(
        stock_price=110.0,
        strike_price=100.0,
        risk_free_rate=0.05,
        time_to_expiration=0.5,
        volatility=0.25,
        option_type='call'
    )
    
    print(f"\n計算結果:")
    print(f"  股價: ${result3.stock_price:.2f}")
    print(f"  行使價: ${result3.strike_price:.2f}")
    print(f"  Delta:  {result3.delta:>10.6f}  (ITM Call Delta 接近 1)")
    print(f"  Gamma:  {result3.gamma:>10.6f}")
    
    # 例子4: OTM Call 期權的 Greeks
    print("\n【例子4】OTM Call 期權的 Greeks (股價 < 行使價)")
    print("-" * 70)
    
    result4 = calculator.calculate_all_greeks(
        stock_price=90.0,
        strike_price=100.0,
        risk_free_rate=0.05,
        time_to_expiration=0.5,
        volatility=0.25,
        option_type='call'
    )
    
    print(f"\n計算結果:")
    print(f"  股價: ${result4.stock_price:.2f}")
    print(f"  行使價: ${result4.strike_price:.2f}")
    print(f"  Delta:  {result4.delta:>10.6f}  (OTM Call Delta 接近 0)")
    print(f"  Gamma:  {result4.gamma:>10.6f}")
    
    # 例子5: Greeks 的對稱性驗證
    print("\n【例子5】Greeks 的對稱性驗證")
    print("-" * 70)
    
    print(f"\nCall vs Put (相同參數):")
    print(f"  Gamma (Call): {result1.gamma:.6f}")
    print(f"  Gamma (Put):  {result2.gamma:.6f}")
    print(f"  差異: {abs(result1.gamma - result2.gamma):.8f}")
    
    print(f"\n  Vega (Call): {result1.vega:.6f}")
    print(f"  Vega (Put):  {result2.vega:.6f}")
    print(f"  差異: {abs(result1.vega - result2.vega):.8f}")
    
    print(f"\n  Delta (Call): {result1.delta:.6f}")
    print(f"  Delta (Put):  {result2.delta:.6f}")
    print(f"  Delta 差異: {result1.delta - result2.delta:.6f}  (應該接近 1)")
    
    print("\n" + "=" * 70)
    print("注: Greeks 用於風險管理和對沖策略")
    print("=" * 70)
