# calculation_layer/american_option_pricer.py
"""
美式期權定價模型 (American Option Pricing)

**BR-03 Fix**: Renamed from module32_american_pricing.py to semantic internal naming.
This is an internal pricing engine, not a user-facing numbered analysis module.
Module 32 now unambiguously refers to module32_complex_strategies.py (Complex Strategies Analysis).

功能:
- 計算美式 Call 和 Put 期權的理論價值
- 支持向量化的 Cox-Ross-Rubinstein (CRR) 二叉樹模型
- 直接從二叉樹節點提取美式期權 Greeks (Delta, Gamma, Theta)
- 精確計算美式期權的提早履約溢價 (Early Exercise Premium)

理論基礎:
由於美股期權多為美式，可以隨時提早履約。傳統 Black-Scholes 假設只能在到期日履約，
這會導致在有股息或深度價內時低估選項價值。John Hull 推薦使用二叉樹直接定價並提取 Greeks。

核心算法:
1. Vectorized CRR Binomial Tree (二叉樹):
   將時間分為 N 步，建立股價二叉樹，由後向前推導期權價值，每個節點考慮是否提早履約。
   使用 Numpy 矩陣運算，將傳統 python loop O(n^2) 效能提升，允許步數 > 500。
2. Greeks 提取 (John Hull Ch. 21):
   直接利用樹的前兩步節點計算 Delta, Gamma, Theta
"""

import logging
import math
import numpy as np
from dataclasses import dataclass
from typing import Dict, Optional, Tuple

# 依賴 Black-Scholes 作為基準對比
try:
    from calculation_layer.module15_black_scholes import BlackScholesCalculator
except ImportError:
    from module15_black_scholes import BlackScholesCalculator

logger = logging.getLogger(__name__)


def dividends_before_expiration(dividends, horizon: float) -> list[tuple[float, float]]:
    """Select valid non-negative cash flows strictly between valuation and expiration."""
    selected: list[tuple[float, float]] = []
    for event_time, amount in (dividends or ()):
        t_val = float(event_time)
        a_val = float(amount)
        if not (math.isfinite(t_val) and math.isfinite(a_val)):
            raise ValueError("discrete dividend time and amount must be finite")
        if a_val < 0:
            raise ValueError(f"discrete dividend amount cannot be negative: {a_val}")
        if 0 < t_val < horizon and a_val > 0:
            selected.append((t_val, a_val))
    return selected


@dataclass
class AmericanPricingResult:
    """美式期權定價與 Greeks 結果"""
    stock_price: float
    strike_price: float
    risk_free_rate: float
    time_to_expiration: float
    volatility: float
    option_type: str
    dividend_yield: float
    european_price: float
    american_price: float
    early_exercise_premium: float
    model_used: str
    calculation_date: str
    delta: float = 0.0
    gamma: float = 0.0
    theta: float = 0.0
    borrow_rate: float = 0.0

    def to_dict(self) -> Dict:
        return {
            'stock_price': round(self.stock_price, 2),
            'strike_price': round(self.strike_price, 2),
            'risk_free_rate': round(self.risk_free_rate, 6),
            'time_to_expiration': round(self.time_to_expiration, 4),
            'volatility': round(self.volatility, 4),
            'option_type': self.option_type,
            'dividend_yield': round(self.dividend_yield, 6),
            'borrow_rate': round(self.borrow_rate, 6),
            'european_price': round(self.european_price, 4),
            'american_price': round(self.american_price, 4),
            'early_exercise_premium': round(self.early_exercise_premium, 4),
            'model_used': self.model_used,
            'calculation_date': self.calculation_date,
            'delta': round(self.delta, 6),
            'gamma': round(self.gamma, 6),
            'theta': round(self.theta, 6)
        }

class AmericanOptionPricer:
    """
    美式期權定價與 Greeks 計算器
    使用 Vectorized Binomial Tree 方法 (基於 John Hull)
    """

    def __init__(self):
        self.bs_calculator = BlackScholesCalculator()
        logger.info("✓ 美式期權定價器已初始化 (Vectorized CRR Binomial Tree)")

    def price_binomial_tree(self, 
                            S: float, K: float, T: float, r: float, 
                            sigma: float, option_type: str = 'call', 
                            q: float = 0.0, discrete_dividends: Optional[list] = None, 
                            steps: int = 500, borrow_rate: float = 0.0,
                            _skip_exdiv_theta_fd: bool = False) -> Tuple[float, float, float, float]:
        """
        使用 Numpy 向量化的 Cox-Ross-Rubinstein (CRR) 二叉樹模型計算美式期權定價與 Greeks
        
        參數:
            S: 當前股價
            K: 行使價
            T: 到期時間(年)
            r: 無風險利率
            sigma: 波動率
            option_type: 'call' 或 'put'
            q: 股息率 (如提供 discrete_dividends，將覆寫此連續股息率)
            discrete_dividends: 離散股息列表，格式為 [(time_to_ex_date_years, amount), ...]
            steps: 樹的步數 (向量化後建議可設500步獲得高精度)
            
        返回:
            Tuple[float, float, float, float]: (期權價格, Delta, Gamma, 每日 Theta)
        """
        option_type = str(option_type).strip().lower()
        option_type = {'c': 'call', 'p': 'put'}.get(option_type, option_type)
        if option_type not in {'call', 'put'}:
            raise ValueError("option_type must be 'call' or 'put'")
        if any(isinstance(value, bool) for value in (S, K, T, r, sigma, q, borrow_rate)):
            raise ValueError("CRR inputs cannot be bool")
        if not all(math.isfinite(float(value)) for value in (S, K, T, r, sigma, q, borrow_rate)):
            raise ValueError("CRR inputs must be finite")
        if S <= 0 or K <= 0 or T < 0 or sigma <= 0:
            raise ValueError("CRR requires S/K > 0, T >= 0, and volatility > 0")
        if not (0.0 <= float(q) <= 0.5):
            raise ValueError(f"CRR requires 0 <= dividend_yield <= 0.5, got {q}")
        if not (0.0 <= float(borrow_rate) <= 2.0):
            raise ValueError(f"CRR requires 0 <= borrow_rate <= 2.0, got {borrow_rate}")
        if not (-0.1 <= float(r) <= 0.5):
            raise ValueError(f"CRR requires -0.1 <= risk_free_rate <= 0.5, got {r}")
        if float(sigma) > 5.0:
            raise ValueError(f"CRR requires volatility <= 5.0, got {sigma}")

        is_call = option_type == 'call'
        if T <= 0:
            intrinsic = max(0.0, S - K) if is_call else max(0.0, K - S)
            return intrinsic, 0.0, 0.0, 0.0
            
        if steps < 3:
            steps = 3  # 需要至少 3 步來提取 Gamma

        valid_divs = dividends_before_expiration(discrete_dividends, T)

        S_star = S
        if valid_divs:
            # 扣除所有期間股息的現值得到無股息資產價格 S*
            pv_divs = sum(amt * math.exp(-r * t_div) for t_div, amt in valid_divs)
            S_star = S - pv_divs
            q = 0.0  # 覆寫連續股息率為 0，因已提取離散股息
            if S_star <= 0:
                raise ValueError("present value of discrete dividends must be below stock price")

        dt = T / steps
        step_vol = sigma * math.sqrt(dt)
        if not math.isfinite(step_vol) or step_vol <= 0.0:
            raise ValueError("volatility/time step underflows; cannot construct CRR binomial lattice")
        try:
            u = math.exp(step_vol)
        except OverflowError as exc:
            raise ValueError("volatility/time step overflows CRR binomial lattice") from exc
        if not math.isfinite(u) or u <= 1.0:
            raise ValueError("volatility/time step underflows or overflows CRR binomial lattice")
        d = 1.0 / u
        if not math.isfinite(d) or u <= d:
            raise ValueError("invalid CRR binomial lattice factors (u <= d)")
        
        # 風險中性機率 p（計入有效持有成本 r_carry = r - q - b）
        q_eff = float(q) + float(borrow_rate)
        a = math.exp((r - q_eff) * dt)
        p = (a - d) / (u - d)
        if not 0.0 <= p <= 1.0:
            raise ValueError(
                "CRR risk-neutral probability is outside [0, 1]; "
                "increase volatility/steps or use a compatible model"
            )
        
        # 折現因子
        discount = math.exp(-r * dt)
        
        # 初始化樹的最後一層 (到期日), 共 steps + 1 個節點（用 exp 指數避免 u**n * d**k = inf * 0 = nan）
        max_log_move = step_vol * steps
        if max_log_move > 700.0:
            raise ValueError("volatility * sqrt(T * steps) exceeds float64 exponent range")
        terminal_exponents = step_vol * (steps - 2 * np.arange(steps + 1))
        
        # 到期日時，S* = S_T (因為到達到期的剩餘股息現值為 0)
        ST = S_star * np.exp(terminal_exponents)
        
        if is_call:
            prices = np.maximum(0.0, ST - K)
        else:
            prices = np.maximum(0.0, K - ST)
            
        prices_step2 = None
        prices_step1 = None
        hold_val_step0 = None

        # 預先計算每筆離散股息在 t=0 的現值與到期前時間，避免迴圈內重複呼叫 exp()
        valid_div_pv0 = (
            [(t_div, amt * math.exp(-r * t_div)) for t_div, amt in valid_divs]
            if valid_divs else []
        )

        # 從後往前推導
        for step in range(steps - 1, -1, -1):
            t_k = step * dt
            
            # 預期持有價值向量
            hold_val = discount * (p * prices[:-1] + (1 - p) * prices[1:])
            
            # 當前節點底層資產 S* 價格向量（避免 pow 溢位）
            st_price_star = S_star * np.exp(step_vol * (step - 2 * np.arange(step + 1)))
            
            # 計算當前節點真實股票價格 = S* + 此刻後續剩餘股息之現值
            pv_rem_divs = 0.0
            if valid_div_pv0:
                rem_pv0 = sum(pv0 for t_div, pv0 in valid_div_pv0 if t_div > t_k)
                if rem_pv0:
                    pv_rem_divs = rem_pv0 * math.exp(r * t_k)
            st_price = st_price_star + pv_rem_divs
            
            # 提早履約價值
            if is_call:
                exercise_val = np.maximum(0.0, st_price - K)
            else:
                exercise_val = np.maximum(0.0, K - st_price)
                
            # 美式期權: 取兩者最大
            prices = np.maximum(hold_val, exercise_val)

            # 保存特定步數的定價矩陣以計算 Greeks
            if step == 2:
                prices_step2 = prices.copy()
            elif step == 1:
                prices_step1 = prices.copy()
            elif step == 0:
                hold_val_step0 = float(hold_val[0])

        f0 = float(prices[0])

        # 計算 Greeks (John Hull Ch.21)
        delta = 0.0
        gamma = 0.0
        theta_daily = 0.0
        
        try:
            # Greeks calculation helper for actual S
            def get_actual_s(step_num):
                t_k = step_num * dt
                rem_divs = sum(amt * math.exp(-r * (t_div - t_k)) for t_div, amt in valid_divs if t_div > t_k) if valid_divs else 0.0
                return rem_divs
                
            # 1. Delta: 取 t=1
            f1_1 = float(prices_step1[0]) # Up
            f1_0 = float(prices_step1[1]) # Down
            pv_d_1 = get_actual_s(1)
            S1_1 = S_star * u + pv_d_1
            S1_0 = S_star * d + pv_d_1
            delta = (f1_1 - f1_0) / (S1_1 - S1_0) if (S1_1 - S1_0) != 0 else 0
            
            # 2. Gamma: 取 t=2
            f2_2 = float(prices_step2[0]) # Up-Up
            f2_1 = float(prices_step2[1]) # Up-Down (or Down-Up)
            f2_0 = float(prices_step2[2]) # Down-Down
            pv_d_2 = get_actual_s(2)
            S2_2 = S_star * u * u + pv_d_2
            S2_1 = S_star + pv_d_2
            S2_0 = S_star * d * d + pv_d_2
            
            # Gamma = [ (f2_2 - f2_1) / (S2_2 - S2_1) - (f2_1 - f2_0) / (S2_1 - S2_0) ] / [ 0.5 * (S2_2 - S2_0) ]
            delta_up = (f2_2 - f2_1) / (S2_2 - S2_1) if (S2_2 - S2_1) != 0 else 0
            delta_down = (f2_1 - f2_0) / (S2_1 - S2_0) if (S2_1 - S2_0) != 0 else 0
            gamma_h = 0.5 * (S2_2 - S2_0)
            gamma = (delta_up - delta_down) / gamma_h if gamma_h != 0 else 0
            
            # 3. Theta: 取 t=2 推至 t=0
            # H-01 / P0-07 / R2-H06: Whenever any discrete ex-dividend falls inside (0, 2*dt],
            # node (step=2, j=1) sits AFTER the ex-dividend jump while t=0 sits BEFORE it.
            # Choose a sub-step finite-difference bump strictly inside the same binomial step bucket
            # (m_step * dt, (m_step + 1) * dt] matching the exact `t_div > step * dt` predicate so
            # neither tree crosses a discrete dividend step boundary.
            divs_in_2dt = [t_div for t_div, _ in valid_divs if 0.0 < t_div <= 2.0 * dt]
            if divs_in_2dt and not _skip_exdiv_theta_fd:
                t_min = min(divs_in_2dt)
                m_step = int(math.floor(t_min / dt)) if dt > 0 else 0
                while m_step > 0 and not (t_min > m_step * dt):
                    m_step -= 1
                while dt > 0 and t_min > (m_step + 1) * dt:
                    m_step += 1
                margin_down = t_min - m_step * dt
                margin_up = (m_step + 1) * dt - t_min
                eps_cap = 0.25 / 365.0
                if margin_down >= margin_up and margin_down > 1e-6 * dt:
                    eps_t = min(0.25 * margin_down, eps_cap)
                    if eps_t > 1e-9 and (T - eps_t) > 1e-8:
                        shifted_divs = [
                            (t_div - eps_t, amt) for t_div, amt in valid_divs if (t_div - eps_t) > 0.0
                        ]
                        f_eps, _, _, _ = self.price_binomial_tree(
                            S=S, K=K, T=T - eps_t, r=r, sigma=sigma,
                            option_type=option_type, q=q,
                            discrete_dividends=shifted_divs,
                            steps=steps, borrow_rate=borrow_rate,
                            _skip_exdiv_theta_fd=True,
                        )
                        theta_annual = (f_eps - f0) / eps_t
                    else:
                        theta_annual = (f2_1 - f0) / (2 * dt) if dt != 0 else 0.0
                elif margin_up > 1e-6 * dt:
                    eps_t = min(0.25 * margin_up, eps_cap)
                    if eps_t > 1e-9:
                        shifted_divs = [(t_div + eps_t, amt) for t_div, amt in valid_divs]
                        f_plus, _, _, _ = self.price_binomial_tree(
                            S=S, K=K, T=T + eps_t, r=r, sigma=sigma,
                            option_type=option_type, q=q,
                            discrete_dividends=shifted_divs,
                            steps=steps, borrow_rate=borrow_rate,
                            _skip_exdiv_theta_fd=True,
                        )
                        theta_annual = (f0 - f_plus) / eps_t
                    else:
                        theta_annual = (f2_1 - f0) / (2 * dt) if dt != 0 else 0.0
                elif hold_val_step0 is not None and f0 > hold_val_step0 + 1e-12:
                    theta_annual = (f2_1 - hold_val_step0) / (2 * dt) if dt != 0 else 0.0
                else:
                    theta_annual = (f2_1 - f0) / (2 * dt) if dt != 0 else 0.0
            else:
                theta_annual = (f2_1 - f0) / (2 * dt) if dt != 0 else 0.0
            # Theta is reported on the same actual/365 calendar-day basis as
            # the rest of the option pricing pipeline.
            theta_daily = theta_annual / 365.0
            
        except Exception as e:
            logger.warning(f"⚠ Extracting Greeks from Binomial Tree failed. Using 0s. Error: {e}")

        return f0, delta, gamma, theta_daily

    def calculate_american_price(
        self,
        stock_price: float,
        strike_price: float,
        risk_free_rate: float,
        time_to_expiration: float,
        volatility: float,
        option_type: str = 'call',
        dividend_yield: float = 0.0,
        discrete_dividends: Optional[list] = None,
        model: str = 'binomial',
        steps: int = 500,
        borrow_rate: float = 0.0,
    ) -> AmericanPricingResult:
        """
        計算美式期權價格與 Greeks，並對比歐式價格
        
        提供向下兼容的 API，內部使用向量化二叉樹計算
        """
        import datetime
        calc_date = datetime.datetime.now().strftime("%Y-%m-%d")

        valid_divs = dividends_before_expiration(discrete_dividends, time_to_expiration)
        pv_divs = sum(amount * math.exp(-risk_free_rate * event_time) for event_time, amount in valid_divs)
        bs_result = self.bs_calculator.calculate_option_price(
            stock_price=stock_price - pv_divs,
            strike_price=strike_price,
            risk_free_rate=risk_free_rate,
            time_to_expiration=time_to_expiration,
            volatility=volatility,
            option_type=option_type,
            dividend_yield=0.0 if valid_divs else dividend_yield,
            log_validation_warnings=False,
            borrow_rate=borrow_rate,
        )
        euro_price = bs_result.option_price

        # 3. 美式價格與 Greeks
        am_price, delta, gamma, theta = self.price_binomial_tree(
            S=stock_price, K=strike_price, T=time_to_expiration,
            r=risk_free_rate, sigma=volatility, option_type=option_type,
            q=dividend_yield, discrete_dividends=valid_divs, steps=steps,
            borrow_rate=borrow_rate,
        )
            
        # 價格合理性保護 (美式 >= 歐式)
        am_price = max(am_price, euro_price)
        premium = am_price - euro_price

        return AmericanPricingResult(
            stock_price=stock_price,
            strike_price=strike_price,
            risk_free_rate=risk_free_rate,
            time_to_expiration=time_to_expiration,
            volatility=volatility,
            option_type=option_type,
            dividend_yield=dividend_yield,
            european_price=euro_price,
            american_price=am_price,
            early_exercise_premium=premium,
            model_used='binomial',
            calculation_date=calc_date,
            delta=delta,
            gamma=gamma,
            theta=theta,
            borrow_rate=float(borrow_rate),
        )
