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

# 導入 Module 15 的 Black-Scholes 計算器 和 AmericanOptionPricer
try:
    from calculation_layer.module15_black_scholes import BlackScholesCalculator
    from calculation_layer.american_option_pricer import AmericanOptionPricer
except ImportError:
    from module15_black_scholes import BlackScholesCalculator
    from american_option_pricer import AmericanOptionPricer

logger = logging.getLogger(__name__)


def calendar_day_theta(value, basis: str | None, *, verified: bool) -> float | None:
    """Convert a verified dollar-per-day Theta to the calendar-day basis."""
    if not verified or value is None or not math.isfinite(value):
        return None
    if basis == '365 calendar days':
        return value
    if basis == '252 trading days':
        return value * 252.0 / 365.0
    return None


def premium_greek_metrics(
    premium: float | None,
    theta_daily: float | None,
    vega_per_point: float | None,
    gamma: float | None,
) -> dict:
    """Return per-unit sensitivities and the local Gamma/Theta offset in dollars."""
    valid_premium = premium is not None and math.isfinite(premium) and premium > 0
    has_theta = theta_daily is not None and math.isfinite(theta_daily)
    has_vega = vega_per_point is not None and math.isfinite(vega_per_point)
    has_gamma = gamma is not None and math.isfinite(gamma) and gamma > 0
    return {
        'theta_pct_of_entry_premium_per_day': (
            theta_daily / premium * 100.0 if valid_premium and has_theta else None
        ),
        'vega_pct_of_entry_premium_per_vol_point': (
            vega_per_point / premium * 100.0 if valid_premium and has_vega else None
        ),
        'gamma_theta_breakeven_move': (
            math.sqrt(2.0 * abs(theta_daily) / gamma) if has_gamma and has_theta else None
        ),
    }


def premium_greek_scores(metrics: dict, *, is_long: bool, daily_move: float | None) -> dict:
    """Grade exposures within a strategy on a 0–100 heuristic scale."""
    theta_pct = metrics['theta_pct_of_entry_premium_per_day']
    vega_pct = metrics['vega_pct_of_entry_premium_per_vol_point']
    breakeven_move = metrics['gamma_theta_breakeven_move']
    theta_score = None
    if theta_pct is not None:
        decay = max(-theta_pct, 0.0)
        theta_score = 100.0 / (1.0 + decay) if is_long else 100.0 * decay / (1.0 + decay)

    vega_score = None
    if vega_pct is not None:
        exposure = abs(vega_pct)
        vega_score = 100.0 * exposure / (1.0 + exposure) if is_long else 100.0 / (1.0 + exposure)

    gamma_score = None
    if breakeven_move is not None and daily_move is not None and daily_move > 0:
        move_ratio = breakeven_move / daily_move
        gamma_score = 100.0 / (1.0 + move_ratio * move_ratio)
        if not is_long:
            gamma_score = 100.0 - gamma_score
    return {'theta': theta_score, 'vega': vega_score, 'gamma_theta': gamma_score}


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
    theta_day_count_basis: str = "365 calendar days"
    vega_basis: str = "1 volatility point"
    borrow_rate: float = 0.0
    risk_neutral_itm_probability: float = None
    vanna: float = None
    volga: float = None
    charm: float = None
    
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
            'vanna': round(self.vanna, 6) if self.vanna is not None else None,
            'volga': round(self.volga, 6) if self.volga is not None else None,
            'charm': round(self.charm, 6) if self.charm is not None else None,
            'borrow_rate': round(self.borrow_rate, 6),
            'risk_neutral_itm_probability': (
                round(self.risk_neutral_itm_probability, 6)
                if self.risk_neutral_itm_probability is not None else None
            ),
            'probability_semantics': {
                'hedge_delta': round(self.delta, 6),
                'risk_neutral_itm_prob_nd2': (
                    round(self.risk_neutral_itm_probability, 6)
                    if self.risk_neutral_itm_probability is not None else None
                ),
                'note': 'Delta is hedge sensitivity, distinct from risk-neutral N(d2) and real-world POP.',
            },
            'calculation_date': self.calculation_date,
            'data_source': self.data_source,
            'model': self.model,
            'theta_unit': self.theta_unit,
            'vega_unit': self.vega_unit,
            'theta_day_count_basis': self.theta_day_count_basis,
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
    
    @staticmethod
    def _validate_borrow_rate(borrow_rate: float) -> float:
        """Validate borrow_rate consistently across all Greeks methods (R2-M03)."""
        if isinstance(borrow_rate, bool) or not isinstance(borrow_rate, (int, float)) or not math.isfinite(float(borrow_rate)):
            raise ValueError(f"borrow_rate 必須為有限數值: {borrow_rate}")
        val = float(borrow_rate)
        if val < 0.0 or val > 2.0:
            raise ValueError(f"borrow_rate 超出合理範圍 [0, 2.0]: {borrow_rate}")
        return val

    @staticmethod
    def _adjust_european_dividend_inputs(
        stock_price: float,
        risk_free_rate: float,
        time_to_expiration: float,
        dividend_yield: float,
        discrete_dividends: list = None,
    ) -> tuple[float, float]:
        """Apply strict (0 < t < T) discrete-dividend PV adjustment for European BS."""
        if discrete_dividends and time_to_expiration > 0:
            valid_divs = []
            for t_div, amt in discrete_dividends:
                t_val = float(t_div)
                a_val = float(amt)
                if not (math.isfinite(t_val) and math.isfinite(a_val)):
                    raise ValueError("discrete dividend time and amount must be finite")
                if a_val < 0:
                    raise ValueError(f"discrete dividend amount cannot be negative: {a_val}")
                if 0 < t_val < time_to_expiration and a_val > 0:
                    valid_divs.append((t_val, a_val))
            if valid_divs:
                pv_divs = sum(amt * math.exp(-risk_free_rate * t_div) for t_div, amt in valid_divs)
                adjusted_spot = stock_price - pv_divs
                if adjusted_spot <= 0:
                    raise ValueError("present value of discrete dividends must be below stock price")
                return adjusted_spot, 0.0
        return stock_price, dividend_yield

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
        discrete_dividends: list = None,
        borrow_rate: float = 0.0,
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
                    steps=500, borrow_rate=self._validate_borrow_rate(borrow_rate),
                )
                delta = am_result.delta
            else:
                borrow_rate = self._validate_borrow_rate(borrow_rate)
                adj_spot, adj_q = self._adjust_european_dividend_inputs(
                    stock_price, risk_free_rate, time_to_expiration, dividend_yield, discrete_dividends
                )
                adj_q = adj_q + borrow_rate
                # 計算 d1
                d1, _ = self.bs_calculator.calculate_d1_d2(
                    adj_spot, strike_price, risk_free_rate,
                    time_to_expiration, volatility, adj_q
                )
                
                # 計算 Delta
                option_type_raw = option_type.lower().strip()
                option_type_lower = {'c': 'call', 'call': 'call', 'p': 'put', 'put': 'put'}.get(option_type_raw)
                
                if option_type_lower == 'call':
                    # Call Delta: N(d1)
                    delta = math.exp(-adj_q * time_to_expiration) * self.bs_calculator.normal_cdf(d1)
                elif option_type_lower == 'put':
                    # Put Delta: N(d1) - 1
                    delta = math.exp(-adj_q * time_to_expiration) * (self.bs_calculator.normal_cdf(d1) - 1)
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
        discrete_dividends: list = None,
        option_type: str = 'call',
        borrow_rate: float = 0.0,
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
            borrow_rate = self._validate_borrow_rate(borrow_rate)
            # 🔧 BUG-16-02 Fix: T=0 時避免 ZeroDivisionError
            if time_to_expiration < 1e-10:
                logger.debug("  Gamma: 0.0 (T≈0, 到期時 Gamma 趨向 0)")
                return 0.0

            if is_american:
                logger.debug(f"  使用美式二叉樹模型計算單獨 Gamma...")
                # American Put Gamma diverges from Call Gamma near the early-exercise boundary (Hull Ch. 21).
                am_result = self.am_pricer.calculate_american_price(
                    stock_price=stock_price, strike_price=strike_price,
                    risk_free_rate=risk_free_rate, time_to_expiration=time_to_expiration,
                    volatility=volatility, option_type=option_type,
                    dividend_yield=dividend_yield, discrete_dividends=discrete_dividends,
                    steps=500, borrow_rate=borrow_rate,
                )
                gamma = am_result.gamma
            else:
                adj_spot, adj_q = self._adjust_european_dividend_inputs(
                    stock_price, risk_free_rate, time_to_expiration, dividend_yield, discrete_dividends
                )
                adj_q = adj_q + borrow_rate
                # 計算 d1
                d1, _ = self.bs_calculator.calculate_d1_d2(
                    adj_spot, strike_price, risk_free_rate,
                    time_to_expiration, volatility, adj_q
                )
                
                # 計算 Gamma
                # Γ = N'(d1) / (S × σ × √T)
                sqrt_t = math.sqrt(time_to_expiration)
                gamma = (math.exp(-adj_q * time_to_expiration) * self.bs_calculator.normal_pdf(d1) / 
                        (adj_spot * volatility * sqrt_t))
            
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
        option_type_raw = option_type.lower().strip()
        option_type_lower = {'c': 'call', 'call': 'call', 'p': 'put', 'put': 'put'}.get(option_type_raw)
        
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
        discrete_dividends: list = None,
        borrow_rate: float = 0.0,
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
            float: 每日 Theta 值（$/天）
        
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
            borrow_rate = self._validate_borrow_rate(borrow_rate)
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
                    steps=500, borrow_rate=borrow_rate,
                )
                # AmericanOptionPricer returns Theta already scaled per 365 calendar days.
                theta_daily = am_result.theta
                theta_annual = am_result.theta * 365.0
            else:
                adj_spot, adj_q = self._adjust_european_dividend_inputs(
                    stock_price, risk_free_rate, time_to_expiration, dividend_yield, discrete_dividends
                )
                adj_q = adj_q + borrow_rate
                # 計算年化 Theta
                theta_annual = self._calculate_theta_annual(
                    adj_spot, strike_price, risk_free_rate,
                    time_to_expiration, volatility, option_type, adj_q
                )
                # Discrete-dividend chain-rule correction: d(S_adj)/dt = -r * PV(D)
                # R2-M03: Include exp(-adj_q * T) discount on delta_adj so single calculate_theta matches calculate_all_greeks
                pv_divs = stock_price - adj_spot
                if discrete_dividends and pv_divs > 0.0 and time_to_expiration > 1e-10:
                    d1_th, _ = self.bs_calculator.calculate_d1_d2(
                        adj_spot, strike_price, risk_free_rate,
                        time_to_expiration, volatility, adj_q
                    )
                    ot_raw = option_type.lower().strip()
                    ot_norm = 'call' if ot_raw in ('call', 'c') else 'put'
                    q_disc_th = math.exp(-adj_q * time_to_expiration)
                    delta_adj = (
                        q_disc_th * self.bs_calculator.normal_cdf(d1_th)
                        if ot_norm == 'call'
                        else q_disc_th * (self.bs_calculator.normal_cdf(d1_th) - 1.0)
                    )
                    theta_annual += -risk_free_rate * pv_divs * delta_adj

                theta_daily = theta_annual / 365.0
            
            # 記錄年化值和每日值以便驗證
            logger.debug(f"  Theta ({option_type}): 年化={theta_annual:.6f}, 每曆日={theta_daily:.6f} ($/day)")
            
            return theta_daily
            
        except Exception as e:
            logger.error(f"✗ 計算 Theta 失敗: {e}")
            raise
    
    def _american_effective_dividend_context(
        self,
        time_to_expiration: float,
        dividend_yield: float,
        discrete_dividends: list = None,
        borrow_rate: float = 0.0,
    ):
        """Return (effective_q_plus_borrow, valid_discrete_divs) matching CRR lattice rules (C-04)."""
        valid_divs = []
        if discrete_dividends and time_to_expiration > 0:
            for item in discrete_dividends:
                try:
                    t_div, amt = float(item[0]), float(item[1])
                except (TypeError, ValueError, IndexError):
                    continue
                if math.isfinite(t_div) and math.isfinite(amt) and 0.0 < t_div < time_to_expiration and amt > 0.0:
                    valid_divs.append((t_div, amt))
        eff_q = (0.0 if valid_divs else float(dividend_yield or 0.0)) + float(borrow_rate or 0.0)
        return eff_q, valid_divs

    def _american_vega_bounds(
        self,
        risk_free_rate: float,
        time_to_expiration: float,
        volatility: float,
        dividend_yield: float,
        discrete_dividends: list = None,
        steps: int = 500,
        h_v: float = 0.01,
        borrow_rate: float = 0.0,
    ):
        """Clamp CRR central-diff volatility bounds using effective q + borrow_rate after discrete divs."""
        eff_q, _ = self._american_effective_dividend_context(
            time_to_expiration, dividend_yield, discrete_dividends, borrow_rate=borrow_rate
        )
        dt = time_to_expiration / float(steps) if time_to_expiration > 0 else 0.0
        crr_vol_floor = abs(risk_free_rate - eff_q) * math.sqrt(dt) if dt > 0 else 0.0
        min_valid_vol = max(1e-4, crr_vol_floor * (1.0 + 1e-6))
        v_up = min(5.0, volatility + h_v)
        v_dn = max(min_valid_vol, volatility - h_v)
        v_dn = min(v_dn, volatility)
        v_up = max(v_up, volatility)
        return v_dn, v_up

    def _american_rho_bounds(
        self,
        stock_price: float,
        risk_free_rate: float,
        time_to_expiration: float,
        volatility: float,
        dividend_yield: float,
        discrete_dividends: list = None,
        steps: int = 500,
        h_r: float = 0.01,
        borrow_rate: float = 0.0,
    ):
        """Clamp CRR Rho rate bounds to lattice stability and S > PV(D) without inverting r_dn <= r <= r_up."""
        eff_q, valid_divs = self._american_effective_dividend_context(
            time_to_expiration, dividend_yield, discrete_dividends, borrow_rate=borrow_rate
        )
        dt = time_to_expiration / float(steps) if time_to_expiration > 0 else 0.0
        if dt > 0 and volatility > 0:
            max_abs_carry = (volatility / math.sqrt(dt)) * (1.0 - 1e-6)
            lo_stab = max(-0.1, eff_q - max_abs_carry)
            hi_stab = min(0.5, eff_q + max_abs_carry)
        else:
            lo_stab, hi_stab = -0.1, 0.5

        r_dn = max(lo_stab, risk_free_rate - h_r)
        r_up = min(hi_stab, risk_free_rate + h_r)
        # Maintain ordering invariant r_dn <= risk_free_rate <= r_up (FIX-01)
        r_dn = min(r_dn, risk_free_rate)
        r_up = max(r_up, risk_free_rate)

        if valid_divs:
            def pv_at(rate: float) -> float:
                return sum(amt * math.exp(-rate * t_div) for t_div, amt in valid_divs)

            if stock_price - pv_at(r_dn) <= 1e-6:
                lo_b, hi_b = r_dn, risk_free_rate
                if stock_price - pv_at(hi_b) <= 1e-6:
                    r_dn = risk_free_rate
                else:
                    for _ in range(32):
                        mid = 0.5 * (lo_b + hi_b)
                        if stock_price - pv_at(mid) > 1e-6:
                            hi_b = mid
                        else:
                            lo_b = mid
                    r_dn = hi_b

        if (r_up - r_dn) <= 1e-12:
            return risk_free_rate, risk_free_rate
        return r_dn, r_up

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
        discrete_dividends: list = None,
        borrow_rate: float = 0.0,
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
            borrow_rate = self._validate_borrow_rate(borrow_rate)
            if is_american:
                logger.debug(f"  使用美式二叉樹模型計算單獨 Vega (Clamped Central Diff)...")
                v_dn, v_up = self._american_vega_bounds(
                    risk_free_rate, time_to_expiration, volatility,
                    dividend_yield, discrete_dividends, steps=500, h_v=0.01,
                    borrow_rate=borrow_rate,
                )
                if (v_up - v_dn) <= 1e-12:
                    vega = 0.0
                else:
                    vega_up = self.am_pricer.calculate_american_price(
                        stock_price=stock_price,
                        strike_price=strike_price,
                        risk_free_rate=risk_free_rate,
                        time_to_expiration=time_to_expiration,
                        volatility=v_up,
                        option_type=option_type,
                        dividend_yield=dividend_yield,
                        discrete_dividends=discrete_dividends,
                        steps=500,
                        borrow_rate=borrow_rate,
                    )
                    vega_dn = self.am_pricer.calculate_american_price(
                        stock_price=stock_price,
                        strike_price=strike_price,
                        risk_free_rate=risk_free_rate,
                        time_to_expiration=time_to_expiration,
                        volatility=v_dn,
                        option_type=option_type,
                        dividend_yield=dividend_yield,
                        discrete_dividends=discrete_dividends,
                        steps=500,
                        borrow_rate=borrow_rate,
                    )
                    vega = ((vega_up.american_price - vega_dn.american_price) / (v_up - v_dn)) * 0.01
            else:
                calc_stock_price = stock_price
                calc_dividend_yield = dividend_yield + float(borrow_rate or 0.0)
                if discrete_dividends and time_to_expiration > 0:
                    valid_divs = []
                    for t_div, amount in discrete_dividends:
                        if isinstance(t_div, bool) or isinstance(amount, bool):
                            raise ValueError("離散股息參數不能為 bool")
                        if not (math.isfinite(float(t_div)) and math.isfinite(float(amount))):
                            raise ValueError("離散股息參數必須為有限數值")
                        if float(amount) < 0:
                            raise ValueError(f"離散股息金額不能為負: {amount}")
                        if 0 < float(t_div) < time_to_expiration and float(amount) > 0:
                            valid_divs.append((float(t_div), float(amount)))
                    if valid_divs:
                        pv_divs = sum(
                            amount * math.exp(-risk_free_rate * t_div)
                            for t_div, amount in valid_divs
                        )
                        if pv_divs >= stock_price:
                            raise ValueError("離散股息現值不能大於或等於股價")
                        calc_stock_price = stock_price - pv_divs
                        calc_dividend_yield = float(borrow_rate or 0.0)

                # 計算 d1
                d1, _ = self.bs_calculator.calculate_d1_d2(
                    calc_stock_price, strike_price, risk_free_rate,
                    time_to_expiration, volatility, calc_dividend_yield
                )
                
                # 計算 Vega
                # ν = S × N'(d1) × √T / 100
                sqrt_t = math.sqrt(time_to_expiration)
                vega = (
                    calc_stock_price
                    * math.exp(-calc_dividend_yield * time_to_expiration)
                    * self.bs_calculator.normal_pdf(d1)
                    * sqrt_t
                    / 100
                )
                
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
        discrete_dividends: list = None,
        borrow_rate: float = 0.0,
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
            borrow_rate = self._validate_borrow_rate(borrow_rate)
            if is_american:
                logger.debug(f"  使用美式二叉樹模型計算單獨 Rho (Clamped Central Diff)...")
                r_dn, r_up = self._american_rho_bounds(
                    stock_price, risk_free_rate, time_to_expiration, volatility,
                    dividend_yield, discrete_dividends, steps=500, h_r=0.01,
                    borrow_rate=borrow_rate,
                )
                if (r_up - r_dn) <= 1e-12:
                    rho = 0.0
                else:
                    rho_up = self.am_pricer.calculate_american_price(
                        stock_price=stock_price,
                        strike_price=strike_price,
                        risk_free_rate=r_up,
                        time_to_expiration=time_to_expiration,
                        volatility=volatility,
                        option_type=option_type,
                        dividend_yield=dividend_yield,
                        discrete_dividends=discrete_dividends,
                        steps=500,
                        borrow_rate=borrow_rate,
                    )
                    rho_dn = self.am_pricer.calculate_american_price(
                        stock_price=stock_price,
                        strike_price=strike_price,
                        risk_free_rate=r_dn,
                        time_to_expiration=time_to_expiration,
                        volatility=volatility,
                        option_type=option_type,
                        dividend_yield=dividend_yield,
                        discrete_dividends=discrete_dividends,
                        steps=500,
                        borrow_rate=borrow_rate,
                    )
                    rho = ((rho_up.american_price - rho_dn.american_price) / (r_up - r_dn)) * 0.01
            else:
                adj_spot, adj_q = self._adjust_european_dividend_inputs(
                    stock_price, risk_free_rate, time_to_expiration, dividend_yield, discrete_dividends
                )
                adj_q = adj_q + float(borrow_rate or 0.0)
                # Track d(S_adj)/dr when discrete dividends are discounted at r.
                d_spot_dr = 0.0
                if discrete_dividends and time_to_expiration > 0:
                    for item in discrete_dividends:
                        try:
                            t_div, amt = float(item[0]), float(item[1])
                        except (TypeError, ValueError, IndexError):
                            continue
                        if 0 < t_div < time_to_expiration and amt > 0:
                            d_spot_dr += t_div * amt * math.exp(-risk_free_rate * t_div)
                # 計算 d1, d2
                d1, d2 = self.bs_calculator.calculate_d1_d2(
                    adj_spot, strike_price, risk_free_rate,
                    time_to_expiration, volatility, adj_q
                )
                
                # 計算折現因子
                discount_factor = math.exp(-risk_free_rate * time_to_expiration)
                
                # 計算 Rho
                option_type_raw = option_type.lower().strip()
                option_type_lower = 'call' if option_type_raw in ('call', 'c') else 'put' if option_type_raw in ('put', 'p') else option_type_raw
                
                if option_type_lower == 'call':
                    delta_div = math.exp(-adj_q * time_to_expiration) * self.bs_calculator.normal_cdf(d1)
                    rho = (
                        strike_price * time_to_expiration * discount_factor * self.bs_calculator.normal_cdf(d2)
                        + delta_div * d_spot_dr
                    ) / 100
                elif option_type_lower == 'put':
                    delta_div = math.exp(-adj_q * time_to_expiration) * (self.bs_calculator.normal_cdf(d1) - 1)
                    rho = (
                        -strike_price * time_to_expiration * discount_factor * self.bs_calculator.normal_cdf(-d2)
                        + delta_div * d_spot_dr
                    ) / 100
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
        is_american: bool = True,  # 預設為美股期權（支援提早履約）
        borrow_rate: float = 0.0,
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
            
            borrow_rate = self._validate_borrow_rate(borrow_rate)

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
                    steps=500,
                    borrow_rate=borrow_rate,
                )
                delta = am_result.delta
                gamma = am_result.gamma
                # AmericanOptionPricer already returns Theta per 365 calendar days (H-12).
                theta = am_result.theta
                
                # 計算 Vega (中央差分，端點嚴格夾限於 CRR/BS 合法區間內，C-04 保留 borrow_rate)
                v_dn, v_up = self._american_vega_bounds(
                    risk_free_rate, time_to_expiration, volatility,
                    dividend_yield, discrete_dividends, steps=500, h_v=0.01,
                    borrow_rate=borrow_rate,
                )
                if (v_up - v_dn) <= 1e-12:
                    vega = 0.0
                else:
                    vega_up = self.am_pricer.calculate_american_price(
                        stock_price=stock_price,
                        strike_price=strike_price,
                        risk_free_rate=risk_free_rate,
                        time_to_expiration=time_to_expiration,
                        volatility=v_up,
                        option_type=option_type,
                        dividend_yield=dividend_yield,
                        discrete_dividends=discrete_dividends,
                        steps=500,
                        borrow_rate=borrow_rate,
                    )
                    vega_dn = self.am_pricer.calculate_american_price(
                        stock_price=stock_price,
                        strike_price=strike_price,
                        risk_free_rate=risk_free_rate,
                        time_to_expiration=time_to_expiration,
                        volatility=v_dn,
                        option_type=option_type,
                        dividend_yield=dividend_yield,
                        discrete_dividends=discrete_dividends,
                        steps=500,
                        borrow_rate=borrow_rate,
                    )
                    denom_v = v_up - v_dn
                    vega = ((vega_up.american_price - vega_dn.american_price) / denom_v) * 0.01
                
                # 計算 Rho (中央差分，端點夾限於 CRR 穩定區間與 S > PV(D)，維持 r_dn <= r <= r_up，C-04 保留 borrow_rate)
                r_dn, r_up = self._american_rho_bounds(
                    stock_price, risk_free_rate, time_to_expiration, volatility,
                    dividend_yield, discrete_dividends, steps=500, h_r=0.01,
                    borrow_rate=borrow_rate,
                )
                if (r_up - r_dn) <= 1e-12:
                    rho = 0.0
                else:
                    rho_up = self.am_pricer.calculate_american_price(
                        stock_price=stock_price,
                        strike_price=strike_price,
                        risk_free_rate=r_up,
                        time_to_expiration=time_to_expiration,
                        volatility=volatility,
                        option_type=option_type,
                        dividend_yield=dividend_yield,
                        discrete_dividends=discrete_dividends,
                        steps=500,
                        borrow_rate=borrow_rate,
                    )
                    rho_dn = self.am_pricer.calculate_american_price(
                        stock_price=stock_price,
                        strike_price=strike_price,
                        risk_free_rate=r_dn,
                        time_to_expiration=time_to_expiration,
                        volatility=volatility,
                        option_type=option_type,
                        dividend_yield=dividend_yield,
                        discrete_dividends=discrete_dividends,
                        steps=500,
                        borrow_rate=borrow_rate,
                    )
                    denom_r = r_up - r_dn
                    rho = ((rho_up.american_price - rho_dn.american_price) / denom_r) * 0.01
                
            else:
                # 歐式期權離散股息與借券費率處理 (John Hull Ch. 15)
                # S_adj = S - PV(D); q_adj = borrow_rate (若有離散股息) else q + borrow_rate
                calc_stock_price = stock_price
                calc_dividend_yield = dividend_yield + borrow_rate
                d_spot_dr = 0.0
                
                if discrete_dividends and time_to_expiration > 0:
                    valid_divs = []
                    for t_div, amt in discrete_dividends:
                        if isinstance(t_div, bool) or isinstance(amt, bool):
                            raise ValueError("離散股息參數不能為 bool")
                        if not (math.isfinite(float(t_div)) and math.isfinite(float(amt))):
                            raise ValueError("離散股息參數必須為有限數值")
                        if float(amt) < 0:
                            raise ValueError(f"離散股息金額不能為負: {amt}")
                        if 0 < float(t_div) < time_to_expiration and float(amt) > 0:
                            valid_divs.append((float(t_div), float(amt)))
                    if valid_divs:
                        pv_divs = sum(amt * math.exp(-risk_free_rate * t_div) for t_div, amt in valid_divs)
                        if pv_divs >= stock_price:
                            raise ValueError("離散股息現值不能大於或等於股價")
                        calc_stock_price = stock_price - pv_divs
                        d_spot_dr = sum(t_div * amt * math.exp(-risk_free_rate * t_div) for t_div, amt in valid_divs)
                        calc_dividend_yield = borrow_rate
                        
                # 🔧 REDUP-01 Fix: 只計算一次 d1, d2，避免重複計算
                d1, d2 = self.bs_calculator.calculate_d1_d2(
                    calc_stock_price, strike_price, risk_free_rate,
                    time_to_expiration, volatility, calc_dividend_yield
                )
                
                sqrt_t = math.sqrt(time_to_expiration)
                discount_factor = math.exp(-risk_free_rate * time_to_expiration)
                option_type_raw = option_type.lower().strip()
                option_type_lower = 'call' if option_type_raw in ('call', 'c') else 'put'
                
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
                    # Discrete-dividend chain-rule correction: d(S_adj)/dt = -r * PV(D)
                    pv_divs_theta = stock_price - calc_stock_price
                    if discrete_dividends and pv_divs_theta > 0.0:
                        theta_annual += -risk_free_rate * pv_divs_theta * delta
                    theta = theta_annual / 365.0
                
                # Vega
                vega = calc_stock_price * math.exp(-calc_dividend_yield * time_to_expiration) * self.bs_calculator.normal_pdf(d1) * sqrt_t / 100
                
                # Rho (C-04: include exp(-calc_dividend_yield * T) on d_spot_dr when discrete_dividends + borrow_rate > 0)
                carry_disc_rho = math.exp(-calc_dividend_yield * time_to_expiration)
                if option_type_lower == 'call':
                    rho = (
                        strike_price * time_to_expiration * discount_factor * self.bs_calculator.normal_cdf(d2)
                        + d_spot_dr * carry_disc_rho * self.bs_calculator.normal_cdf(d1)
                    ) / 100
                else:  # put
                    rho = (
                        -strike_price * time_to_expiration * discount_factor * self.bs_calculator.normal_cdf(-d2)
                        + d_spot_dr * carry_disc_rho * (self.bs_calculator.normal_cdf(d1) - 1)
                    ) / 100
            
            logger.info(f"  計算結果:")
            logger.info(f"    Delta = {delta:.6f}")
            logger.info(f"    Gamma = {gamma:.6f}")
            logger.info(f"    Theta = {theta:.6f} ($/曆日)")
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
            
            # Compute analytical risk-neutral ITM probability N(d2)/N(-d2) & cross Greeks (ADD-04 / Phase 2)
            rn_itm_prob = None
            vanna_val = None
            volga_val = None
            charm_val = None
            try:
                adj_s_cg, adj_q_cg = self._adjust_european_dividend_inputs(
                    stock_price, risk_free_rate, time_to_expiration, dividend_yield, discrete_dividends
                )
                eff_q_cg = adj_q_cg + borrow_rate
                _, d2_cg = self.bs_calculator.calculate_d1_d2(
                    adj_s_cg, strike_price, risk_free_rate, time_to_expiration, volatility, eff_q_cg
                )
                opt_norm_cg = 'call' if option_type.lower().strip() in ('call', 'c') else 'put'
                rn_itm_prob = float(
                    self.bs_calculator.normal_cdf(d2_cg)
                    if opt_norm_cg == 'call' else self.bs_calculator.normal_cdf(-d2_cg)
                )
                cross_g = self.calculate_all_cross_greeks(
                    stock_price=stock_price,
                    strike_price=strike_price,
                    risk_free_rate=risk_free_rate,
                    time_to_expiration=time_to_expiration,
                    volatility=volatility,
                    option_type=opt_norm_cg,
                    dividend_yield=dividend_yield,
                    discrete_dividends=discrete_dividends,
                    borrow_rate=borrow_rate,
                )
                vanna_val = cross_g['vanna']
                volga_val = cross_g['volga']
                charm_val = cross_g['charm']
            except Exception as cg_exc:
                logger.debug("Cross Greeks / N(d2) calculation skipped: %s", cg_exc)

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
                vega=vega,
                rho=rho,
                calculation_date=calculation_date,
                model='American Greeks (binomial approximation)' if is_american else 'Black-Scholes Greeks',
                borrow_rate=borrow_rate,
                risk_neutral_itm_probability=rn_itm_prob,
                vanna=vanna_val,
                volga=volga_val,
                charm=charm_val,
            )
            
            logger.info(f"  Greeks 計算完成")
            
            return result
            
        except Exception as e:
            logger.error(f"✗ Greeks 計算失敗: {e}")
            raise


    # ========== 交叉 Greeks (Cross Greeks) & Shadow Delta ==========

    @staticmethod
    def calculate_shadow_delta(
        delta: float,
        vega: float,
        d_iv_decimal_per_dollar: float,
    ) -> float:
        """Compute skew-adjusted Shadow Delta: Delta + (Vega * 100) * (d(sigma_dec)/dS).

        Note: vega is in USD per 1 vol point (0.01 decimal), so vega * 100 is USD per 1.00 decimal vol.
        """
        for val in (delta, vega, d_iv_decimal_per_dollar):
            if isinstance(val, bool) or not math.isfinite(float(val)):
                raise ValueError("Shadow Delta inputs must be finite real numbers")
        return float(delta) + (float(vega) * 100.0) * float(d_iv_decimal_per_dollar)

    def _validate_cross_greek_inputs(
        self,
        stock_price: float,
        strike_price: float,
        risk_free_rate: float,
        time_to_expiration: float,
        volatility: float,
        dividend_yield: float,
        borrow_rate: float,
        option_type: str = 'call',
    ) -> None:
        if any(
            isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v))
            for v in (stock_price, strike_price, risk_free_rate, time_to_expiration, volatility, dividend_yield, borrow_rate)
        ):
            raise ValueError("Cross-Greek numeric inputs must be finite non-bool values")
        if stock_price <= 0 or strike_price <= 0 or time_to_expiration < 0 or volatility < 0:
            raise ValueError("Cross-Greek requires S>0, K>0, T>=0, sigma>=0")
        if dividend_yield < 0 or borrow_rate < 0 or borrow_rate > 2.0:
            raise ValueError("Cross-Greek requires dividend_yield>=0 and 0<=borrow_rate<=2.0")
        kind_raw = str(option_type or '').lower().strip()
        if kind_raw not in {'c', 'call', 'p', 'put'}:
            raise ValueError("option_type must be 'call' or 'put'")

    def calculate_vanna(
        self,
        stock_price: float,
        strike_price: float,
        risk_free_rate: float,
        time_to_expiration: float,
        volatility: float,
        dividend_yield: float = 0.0,
        discrete_dividends: list = None,
        borrow_rate: float = 0.0,
    ) -> float:
        """Return the change in per-point Vega per dollar of underlying price."""
        self._validate_cross_greek_inputs(
            stock_price, strike_price, risk_free_rate,
            time_to_expiration, volatility, dividend_yield, borrow_rate,
        )
        if time_to_expiration < 1e-10 or volatility < 1e-10:
            return 0.0
        adj_spot, adj_q = self._adjust_european_dividend_inputs(
            stock_price, risk_free_rate, time_to_expiration, dividend_yield, discrete_dividends
        )
        eff_q = adj_q + float(borrow_rate)
        d1, d2 = self.bs_calculator.calculate_d1_d2(
            adj_spot, strike_price, risk_free_rate,
            time_to_expiration, volatility, eff_q,
        )
        discount = math.exp(-eff_q * time_to_expiration)
        return -discount * self.bs_calculator.normal_pdf(d1) * d2 / (volatility * 100)

    def calculate_volga(
        self,
        stock_price: float,
        strike_price: float,
        risk_free_rate: float,
        time_to_expiration: float,
        volatility: float,
        dividend_yield: float = 0.0,
        discrete_dividends: list = None,
        borrow_rate: float = 0.0,
    ) -> float:
        """Differentiate per-point Vega with respect to decimal volatility.

        The sign follows d1 times d2. Near a forward-ATM strike, d1 and d2
        can have opposite signs and Volga is then negative.
        """
        self._validate_cross_greek_inputs(
            stock_price, strike_price, risk_free_rate,
            time_to_expiration, volatility, dividend_yield, borrow_rate,
        )
        if time_to_expiration < 1e-10 or volatility < 1e-10:
            return 0.0
        adj_spot, adj_q = self._adjust_european_dividend_inputs(
            stock_price, risk_free_rate, time_to_expiration, dividend_yield, discrete_dividends
        )
        eff_q = adj_q + float(borrow_rate)
        d1, d2 = self.bs_calculator.calculate_d1_d2(
            adj_spot, strike_price, risk_free_rate,
            time_to_expiration, volatility, eff_q,
        )
        vega = (
            adj_spot * math.exp(-eff_q * time_to_expiration)
            * self.bs_calculator.normal_pdf(d1) * math.sqrt(time_to_expiration) / 100
        )
        return vega * d1 * d2 / volatility

    def calculate_charm(
        self,
        stock_price: float,
        strike_price: float,
        risk_free_rate: float,
        time_to_expiration: float,
        volatility: float,
        option_type: str = 'call',
        dividend_yield: float = 0.0,
        discrete_dividends: list = None,
        borrow_rate: float = 0.0,
    ) -> float:
        """Return Delta's change per elapsed calendar day, holding spot fixed."""
        self._validate_cross_greek_inputs(
            stock_price, strike_price, risk_free_rate,
            time_to_expiration, volatility, dividend_yield, borrow_rate, option_type=option_type,
        )
        kind_raw = option_type.lower().strip()
        kind = {'c': 'call', 'call': 'call', 'p': 'put', 'put': 'put'}.get(kind_raw)
        if time_to_expiration < 1e-10 or volatility < 1e-10:
            return 0.0

        adj_spot, adj_q = self._adjust_european_dividend_inputs(
            stock_price, risk_free_rate, time_to_expiration, dividend_yield, discrete_dividends
        )
        eff_q = adj_q + float(borrow_rate)
        d1, d2 = self.bs_calculator.calculate_d1_d2(
            adj_spot, strike_price, risk_free_rate,
            time_to_expiration, volatility, eff_q,
        )
        d1_time_derivative = (
            (risk_free_rate - eff_q) / (volatility * math.sqrt(time_to_expiration))
            - d2 / (2 * time_to_expiration)
        )
        delta_cdf = self.bs_calculator.normal_cdf(d1) - (kind == 'put')
        discount = math.exp(-eff_q * time_to_expiration)
        elapsed_time_delta = discount * (
            eff_q * delta_cdf - self.bs_calculator.normal_pdf(d1) * d1_time_derivative
        )
        # M-06: Discrete-dividend chain-rule term: d(S_adj)/dt = -r * PV(D) => d(Delta)/dt adds -r * PV(D) * Gamma
        pv_divs_charm = stock_price - adj_spot
        if discrete_dividends and pv_divs_charm > 0.0 and time_to_expiration > 1e-10:
            gamma_adj = discount * self.bs_calculator.normal_pdf(d1) / (
                adj_spot * volatility * math.sqrt(time_to_expiration)
            )
            elapsed_time_delta += -risk_free_rate * pv_divs_charm * gamma_adj
        return elapsed_time_delta / 365.0

    def calculate_all_cross_greeks(
        self,
        stock_price: float,
        strike_price: float,
        risk_free_rate: float,
        time_to_expiration: float,
        volatility: float,
        option_type: str = 'call',
        dividend_yield: float = 0.0,
        discrete_dividends: list = None,
        borrow_rate: float = 0.0,
    ) -> Dict[str, float]:
        """Return Vanna, Volga and Charm in their respective calculation units."""
        return {
            'vanna': self.calculate_vanna(
                stock_price, strike_price, risk_free_rate,
                time_to_expiration, volatility, dividend_yield,
                discrete_dividends=discrete_dividends, borrow_rate=borrow_rate,
            ),
            'volga': self.calculate_volga(
                stock_price, strike_price, risk_free_rate,
                time_to_expiration, volatility, dividend_yield,
                discrete_dividends=discrete_dividends, borrow_rate=borrow_rate,
            ),
            'charm': self.calculate_charm(
                stock_price, strike_price, risk_free_rate,
                time_to_expiration, volatility, option_type, dividend_yield,
                discrete_dividends=discrete_dividends, borrow_rate=borrow_rate,
            ),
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
    print(f"  Theta:  {result1.theta:>10.6f}  (每日時間衰減 $/天)")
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
