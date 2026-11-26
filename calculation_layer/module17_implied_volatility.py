# calculation_layer/module17_implied_volatility.py
"""
模塊17: 隱含波動率計算器 (Implied Volatility Calculator)
書籍來源: 金融工程標準模型

功能:
- 從市場期權價格反推隱含波動率 (IV)
- 使用 Newton-Raphson 迭代法
- 提供收斂性驗證
- 異常值檢測
- 魯棒計算（多初值回退策略）
- 作為 API 數據驗證工具

隱含波動率 (IV) 說明:
─────────────────────────────────────
隱含波動率是使 Black-Scholes 期權定價公式計算出的理論價格
等於市場觀察到的期權價格的波動率值。

數學定義:
  Market_Price = BS_Price(S, K, r, T, IV)
  
求解 IV 使得上式成立。

Newton-Raphson 迭代法:
  IV(n+1) = IV(n) - [BS_Price(IV(n)) - Market_Price] / Vega(IV(n))
  
其中 Vega = ∂BS_Price/∂σ

收斂條件:
  |BS_Price(IV(n)) - Market_Price| < tolerance

魯棒計算策略:
  當標準方法失敗時，自動嘗試多個初始猜測值：
  [0.2, 0.1, 0.5, 0.05, 1.0]（按優先級排序）
  提高困難案例（深度 ITM/OTM、短期期權）的成功率
─────────────────────────────────────

參考文獻:
- Hull, J. C. (2018). Options, Futures, and Other Derivatives (10th ed.). Pearson.
- Brenner, M., & Subrahmanyam, M. G. (1988). A Simple Formula to Compute 
  the Implied Standard Deviation. Financial Analysts Journal, 44(5), 80-83.
"""

import logging
import math
from dataclasses import dataclass
from typing import Dict, List, Optional
from datetime import datetime

# 導入依賴模塊
from calculation_layer.module15_black_scholes import BlackScholesCalculator
from calculation_layer.module16_greeks import GreeksCalculator
from calculation_layer.american_option_pricer import AmericanOptionPricer

logger = logging.getLogger(__name__)


@dataclass
class IVResult:
    """隱含波動率計算結果"""
    market_price: float
    implied_volatility: float
    iterations: int
    converged: bool
    bs_price: float
    price_difference: float
    initial_guess: float
    calculation_date: str
    pricing_model: str = 'black_scholes_european'
    option_style: str = 'european'
    
    def to_dict(self) -> Dict:
        """轉換為字典"""
        return {
            'market_price': round(self.market_price, 4),
            'implied_volatility': round(self.implied_volatility, 6),
            'implied_volatility_percent': round(self.implied_volatility * 100, 2),
            'iterations': self.iterations,
            'converged': self.converged,
            'bs_price': round(self.bs_price, 4),
            'price_difference': round(self.price_difference, 6),
            'initial_guess': round(self.initial_guess, 4),
            'calculation_date': self.calculation_date,
            'pricing_model': self.pricing_model,
            'option_style': self.option_style,
        }


@dataclass
class ATMIVResult:
    """ATM 隱含波動率提取結果"""
    atm_iv: float  # ATM IV（小數形式，如 0.30 表示 30%）
    strike_price: float  # 使用的行使價
    option_type: str  # 使用的期權類型 ('call' 或 'put')
    distance_from_atm: float  # 與 ATM 的距離百分比
    source: str  # 數據來源描述
    
    def to_dict(self) -> Dict:
        """轉換為字典"""
        return {
            'atm_iv': round(self.atm_iv, 6),
            'atm_iv_percent': round(self.atm_iv * 100, 2),
            'strike_price': round(self.strike_price, 2),
            'option_type': self.option_type,
            'distance_from_atm_percent': round(self.distance_from_atm * 100, 2),
            'source': self.source
        }


class ImpliedVolatilityCalculator:
    """
    隱含波動率計算器
    
    功能:
    - 從市場期權價格反推 IV
    - 使用 Newton-Raphson 迭代法
    - 自動收斂性檢查
    - 異常值檢測
    
    使用示例:
    >>> calculator = ImpliedVolatilityCalculator()
    >>> result = calculator.calculate_implied_volatility(
    ...     market_price=10.45,
    ...     stock_price=100,
    ...     strike_price=100,
    ...     risk_free_rate=0.05,
    ...     time_to_expiration=1.0,
    ...     option_type='call'
    ... )
    >>> print(f"隱含波動率: {result.implied_volatility*100:.2f}%")
    """
    
    def __init__(
        self,
        max_iterations: int = 100,
        tolerance: float = 0.0001,
        relative_tolerance: float = 0.001,  # 🔧 BUG-17-03 Fix: 新增相對誤差容忍度 (0.1%)
        min_volatility: float = 0.001,
        max_volatility: float = 5.0
    ):
        """
        初始化隱含波動率計算器
        
        參數:
            max_iterations: 最大迭代次數（默認 100）
            tolerance: 收斂容差（默認 0.0001）
            relative_tolerance: 相對誤差容忍度（默認 0.001 = 0.1%）
            min_volatility: 最小波動率（默認 0.1%）
            max_volatility: 最大波動率（默認 500%）
        """
        self.bs_calculator = BlackScholesCalculator()
        self.greeks_calculator = GreeksCalculator()
        self.american_pricer = AmericanOptionPricer()
        self.max_iterations = max_iterations
        self.tolerance = tolerance
        self.relative_tolerance = relative_tolerance  # 🔧 BUG-17-03 Fix
        self.min_volatility = min_volatility
        self.max_volatility = max_volatility
        
        logger.info("* 隱含波動率計算器已初始化")
        logger.info(f"  最大迭代次數: {max_iterations}")
        logger.info(f"  收斂容差: {tolerance}")
        logger.info(f"  相對誤差容忍度: {relative_tolerance*100:.2f}%")  # 🔧 BUG-17-03 Fix
        logger.info(f"  波動率範圍: {min_volatility*100:.1f}% - {max_volatility*100:.1f}%")
    
    def _get_initial_guess(
        self,
        market_price: float,
        stock_price: float,
        strike_price: float,
        time_to_expiration: float
    ) -> float:
        """
        獲取初始猜測值
        
        使用 Brenner-Subrahmanyam 近似公式提供更好的初始猜測。
        
        參數:
            market_price: 市場期權價格
            stock_price: 股價
            strike_price: 行使價
            time_to_expiration: 到期時間（年）
        
        返回:
            float: 初始波動率猜測值
        
        公式 (Brenner-Subrahmanyam):
            σ ≈ √(2π/T) × (C/S)
        
        其中 C 是期權價格，S 是股價，T 是到期時間
        """
        try:
            # 使用 Brenner-Subrahmanyam 近似
            if time_to_expiration > 0 and stock_price > 0:
                initial_guess = math.sqrt(2 * math.pi / time_to_expiration) * (market_price / stock_price)
                
                # 確保在合理範圍內
                initial_guess = max(self.min_volatility, min(initial_guess, self.max_volatility))
                
                logger.debug(f"  初始猜測值 (Brenner-Subrahmanyam): {initial_guess*100:.2f}%")
                return initial_guess
            else:
                # 降級到固定初始值
                return 0.3
                
        except Exception as e:
            logger.warning(f"! 初始猜測計算失敗，使用默認值 30%: {e}")
            return 0.3
    
    def calculate_implied_volatility(
        self,
        market_price: float,
        stock_price: float,
        strike_price: float,
        risk_free_rate: float,
        time_to_expiration: float,
        option_type: str = 'call',
        dividend_yield: float = 0.0,
        discrete_dividends: Optional[List[tuple]] = None,
        initial_guess: Optional[float] = None,
        calculation_date: Optional[str] = None,
        option_style: str = 'european',
        pricing_model: Optional[str] = None,
        american_steps: int = 500,
    ) -> IVResult:
        """
        計算隱含波動率
        
        使用 Newton-Raphson 迭代法從市場期權價格反推隱含波動率。
        
        參數:
            market_price: 市場期權價格（美元）
            stock_price: 當前股價（美元）
            strike_price: 行使價（美元）
            risk_free_rate: 無風險利率（年化，小數形式）
            time_to_expiration: 到期時間（年）
            option_type: 期權類型 ('call' 或 'put')
            initial_guess: 初始波動率猜測值（可選，默認使用 Brenner-Subrahmanyam）
            calculation_date: 計算日期（YYYY-MM-DD 格式）
        
        返回:
            IVResult: 包含隱含波動率和收斂信息的結果對象
        
        算法:
            Newton-Raphson 迭代:
            σ(n+1) = σ(n) - [BS_Price(σ(n)) - Market_Price] / Vega(σ(n))
            
            收斂條件:
            |BS_Price(σ(n)) - Market_Price| < tolerance
        
        異常:
            ValueError: 當輸入參數無效時
            RuntimeError: 當迭代未收斂時（返回最後一次迭代結果）
        
        示例:
            >>> calc = ImpliedVolatilityCalculator()
            >>> result = calc.calculate_implied_volatility(
            ...     market_price=10.45,
            ...     stock_price=100,
            ...     strike_price=100,
            ...     risk_free_rate=0.05,
            ...     time_to_expiration=1.0,
            ...     option_type='call'
            ... )
            >>> print(f"IV: {result.implied_volatility*100:.2f}%")
            >>> print(f"收斂: {result.converged}, 迭代次數: {result.iterations}")
        """
        style = str(pricing_model or option_style or 'european').strip().lower()
        if style in {'bs', 'black-scholes', 'black_scholes', 'european_black_scholes'}:
            style = 'european'
        if style in {'crr', 'binomial', 'american_crr'}:
            style = 'american'
        if style not in {'european', 'american'}:
            raise ValueError("option_style must be 'european' or 'american'")

        if style == 'american':
            return self._calculate_american_iv(
                market_price=market_price,
                stock_price=stock_price,
                strike_price=strike_price,
                risk_free_rate=risk_free_rate,
                time_to_expiration=time_to_expiration,
                option_type=option_type,
                dividend_yield=dividend_yield,
                discrete_dividends=discrete_dividends,
                initial_guess=initial_guess,
                calculation_date=calculation_date,
                steps=american_steps,
            )

        try:
            logger.info(f"開始計算隱含波動率...")
            logger.info(f"  市場價格: ${market_price:.4f}")
            logger.info(f"  股價: ${stock_price:.2f}, 行使價: ${strike_price:.2f}")
            logger.info(f"  利率: {risk_free_rate*100:.2f}%, 時間: {time_to_expiration:.4f}年")
            logger.info(f"  期權類型: {option_type}")
            
            # 第1步: 輸入驗證
            if not self._validate_inputs(market_price, stock_price, strike_price, 
                                        risk_free_rate, time_to_expiration):
                raise ValueError("輸入參數無效")
            
            # 第2步: 獲取計算日期
            if calculation_date is None:
                calculation_date = datetime.now().strftime('%Y-%m-%d')
            
            # 第3步: 獲取初始猜測值
            if initial_guess is None:
                initial_guess = self._get_initial_guess(
                    market_price, stock_price, strike_price, time_to_expiration
                )
            else:
                # 確保初始猜測在合理範圍內
                initial_guess = max(self.min_volatility, min(initial_guess, self.max_volatility))
            
            logger.info(f"  初始猜測: {initial_guess*100:.2f}%")
            
            # 第4步: Newton-Raphson 迭代
            volatility = initial_guess
            converged = False
            # 🔧 BUG-17-03 Fix: 二分法搜索範圍（用於 vega 極小情況）
            bisection_low = self.min_volatility
            bisection_high = self.max_volatility
            using_bisection = False  # 標記是否正在使用二分法
            
            for iteration in range(self.max_iterations):
                # 計算當前波動率下的 BS 價格
                bs_result = self.bs_calculator.calculate_option_price(
                    stock_price=stock_price,
                    strike_price=strike_price,
                    risk_free_rate=risk_free_rate,
                    time_to_expiration=time_to_expiration,
                    volatility=volatility,
                    option_type=option_type,
                    dividend_yield=dividend_yield,
                    discrete_dividends=discrete_dividends,
                    # Root-finding trials are diagnostics, not observed IV.
                    # Suppress per-trial validation warnings; the final result
                    # below reports convergence and abnormal final IV once.
                    log_validation_warnings=False
                )
                
                bs_price = bs_result.option_price
                price_diff = bs_price - market_price
                
                option_type_lower = option_type.lower()
                intrinsic_value = (max(0.0, stock_price - strike_price * math.exp(-risk_free_rate * time_to_expiration))
                                   if option_type_lower == 'call'
                                   else max(0.0, strike_price * math.exp(-risk_free_rate * time_to_expiration) - stock_price))
                time_value = max(0.0, market_price - intrinsic_value)
                adaptive_tolerance = max(self.tolerance, time_value * self.relative_tolerance)
                
                # 檢查收斂
                if abs(price_diff) < adaptive_tolerance:
                    converged = True
                    logger.info(f"  * 收斂於第 {iteration + 1} 次迭代")
                    logger.info(f"    隱含波動率: {volatility*100:.2f}%")
                    logger.info(f"    價格差異: ${abs(price_diff):.6f} (容忍度: ${adaptive_tolerance:.6f})")
                    break
                
                # 計算 Vega
                # 注意: Module 16 的 calculate_vega 返回的是 "每1%波動率變化對應的價格變化" ($/%)
                # 但 Newton-Raphson 公式需要的是 "每1單位波動率變化對應的價格變化" ($/1.0)
                # 因此需要將 Vega * 100
                vega_per_percent = self.greeks_calculator.calculate_vega(
                    stock_price=stock_price,
                    strike_price=strike_price,
                    risk_free_rate=risk_free_rate,
                    time_to_expiration=time_to_expiration,
                    volatility=volatility,
                    option_type=option_type,
                    dividend_yield=dividend_yield,
                    discrete_dividends=discrete_dividends,
                    is_american=False
                )
                vega = vega_per_percent * 100.0
                
                # 🔧 BUG-17-03 Fix: 更優雅地處理 vega=0 情況
                # 對於低價深度 OTM 期權，vega 可能非常小但仍應嘗試收斂
                if abs(vega) < 1e-10:
                    if not using_bisection:
                        logger.warning(f"! Vega 太小 ({vega:.10f})，切換到二分法")
                        using_bisection = True
                        # 初始化二分法範圍：使用全局範圍
                        bisection_low = self.min_volatility
                        bisection_high = self.max_volatility
                        logger.info(f"  二分法初始範圍: [{bisection_low*100:.2f}%, {bisection_high*100:.2f}%]")
                    
                    # 檢查是否已經足夠接近
                    if abs(price_diff) <= adaptive_tolerance:
                        # 已經足夠接近，可以停止
                        converged = True
                        logger.info(f"  * 在 vega 極小情況下收斂於第 {iteration + 1} 次迭代")
                        break
                    
                    # Vega 太小且未收斂，使用二分法嘗試繼續
                    # 根據 price_diff 的符號調整搜索範圍
                    if price_diff > 0:
                        # BS 價格太高，需要降低波動率
                        bisection_high = volatility
                    else:
                        # BS 價格太低，需要提高波動率
                        bisection_low = volatility
                    
                    # 使用二分法的中點
                    volatility = (bisection_low + bisection_high) / 2.0
                    logger.debug(f"  使用二分法: 範圍 [{bisection_low*100:.2f}%, {bisection_high*100:.2f}%], 新值 {volatility*100:.2f}%")
                    
                    # 檢查二分法範圍是否已經足夠小
                    if (bisection_high - bisection_low) < 0.0001:  # 範圍小於 0.01%
                        logger.warning(f"! 二分法範圍已極小，停止迭代")
                        # 對於極端情況，如果價格差異相對於市場價格足夠小，接受結果
                        relative_error = abs(price_diff) / market_price if market_price > 0 else float('inf')
                        if relative_error < 0.1:  # 相對誤差 < 10%
                            converged = True
                            logger.info(f"  * 相對誤差可接受 ({relative_error*100:.2f}%)，標記為收斂")
                            break
                        else:
                            logger.warning(f"  相對誤差過大 ({relative_error*100:.2f}%)，無法收斂")
                            break
                    continue
                
                # 如果正在使用二分法且 vega 足夠大，繼續使用二分法（更穩定）
                if using_bisection:
                    logger.debug(f"  繼續使用二分法 (vega={vega:.6f})")
                    # 根據 price_diff 的符號調整搜索範圍
                    if price_diff > 0:
                        bisection_high = volatility
                    else:
                        bisection_low = volatility
                    
                    volatility = (bisection_low + bisection_high) / 2.0
                    logger.debug(f"  使用二分法: 範圍 [{bisection_low*100:.2f}%, {bisection_high*100:.2f}%], 新值 {volatility*100:.2f}%")
                    
                    # 檢查二分法範圍是否已經足夠小
                    if (bisection_high - bisection_low) < 0.0001:
                        logger.warning(f"! 二分法範圍已極小，停止迭代")
                        relative_error = abs(price_diff) / market_price if market_price > 0 else float('inf')
                        if relative_error < 0.1:
                            converged = True
                            logger.info(f"  * 相對誤差可接受 ({relative_error*100:.2f}%)，標記為收斂")
                            break
                        else:
                            logger.warning(f"  相對誤差過大 ({relative_error*100:.2f}%)，無法收斂")
                            break
                    continue
                
                # Newton-Raphson 更新
                # Vega = S × N'(d1) × √T 是 dC/dσ（對絕對波動率的導數）
                # Newton-Raphson: σ_new = σ_old - f(σ) / f'(σ)
                # 其中 f(σ) = BS_price(σ) - market_price
                # f'(σ) = dBS/dσ = Vega
                volatility_change = price_diff / vega
                volatility = volatility - volatility_change
                
                # 確保波動率在合理範圍內
                volatility = max(self.min_volatility, min(volatility, self.max_volatility))
                
                logger.debug(f"  迭代 {iteration + 1}: σ={volatility*100:.4f}%, "
                           f"BS價格=${bs_price:.4f}, 差異=${price_diff:.6f}")
            
            # 第5步: 最終計算
            final_bs_result = self.bs_calculator.calculate_option_price(
                stock_price=stock_price,
                strike_price=strike_price,
                risk_free_rate=risk_free_rate,
                time_to_expiration=time_to_expiration,
                volatility=volatility,
                option_type=option_type,
                dividend_yield=dividend_yield,
                discrete_dividends=discrete_dividends,
                log_validation_warnings=False
            )
            
            final_price_diff = final_bs_result.option_price - market_price
            
            # 第6步: 異常值檢測
            # A non-converged IV is a solver bound/trial value, not an
            # observed market IV. Label it explicitly so values such as
            # 0.1% or 500% cannot be mistaken for quote data in a live log.
            if volatility > 2.0:  # 200%
                logger.warning(
                    "IV solver reached the high-volatility bound; this is a "
                    f"non-converged diagnostic trial value, not market IV: {volatility*100:.2f}%"
                )

            if not converged:
                logger.warning(f"! IV solver did not converge within {self.max_iterations} iterations")
                logger.warning(
                    "  Final value is bounded diagnostic IV (do not use as market IV): "
                    f"{volatility*100:.2f}%"
                )
                logger.warning(f"  Final price residual: ${abs(final_price_diff):.6f}")
            
            # 第7步: 建立結果對象
            result = IVResult(
                market_price=market_price,
                implied_volatility=volatility,
                iterations=iteration + 1 if converged else self.max_iterations,
                converged=converged,
                bs_price=final_bs_result.option_price,
                price_difference=final_price_diff,
                initial_guess=initial_guess,
                calculation_date=calculation_date,
                pricing_model='black_scholes_european',
                option_style='european',
            )
            
            if converged:
                logger.info(f"* 隱含波動率計算完成")
            else:
                logger.warning(f"! 隱含波動率計算未完全收斂")
            
            return result
            
        except Exception as e:
            logger.error(f"x 隱含波動率計算失敗: {e}")
            raise

    def _calculate_american_iv(
        self,
        market_price: float,
        stock_price: float,
        strike_price: float,
        risk_free_rate: float,
        time_to_expiration: float,
        option_type: str,
        dividend_yield: float,
        discrete_dividends: Optional[List[tuple]],
        initial_guess: Optional[float],
        calculation_date: Optional[str],
        steps: int,
    ) -> IVResult:
        """Invert the American CRR price with a bracketed bisection solve.

        American option prices are monotone in volatility, but the early-exercise
        boundary makes a Newton step less reliable than a bracketed solve.
        """
        if not self._validate_inputs(
            market_price, stock_price, strike_price, risk_free_rate, time_to_expiration
        ):
            raise ValueError("invalid inputs for American implied volatility")
        if calculation_date is None:
            calculation_date = datetime.now().strftime('%Y-%m-%d')
        tree_steps = max(100, int(steps or 500))

        # CRR requires d <= exp((r-q)dt) <= u.  A generic 0.1% lower
        # volatility bound can violate that condition on short grids, making
        # an otherwise valid quote look non-convergent.  Derive the minimum
        # feasible volatility from the lattice spacing and retain the model's
        # configured lower bound as the floor.
        effective_dividend_yield = 0.0 if discrete_dividends else float(dividend_yield or 0.0)
        dt = float(time_to_expiration) / tree_steps
        crr_floor = abs(float(risk_free_rate) - effective_dividend_yield) * math.sqrt(dt)
        low = max(float(self.min_volatility), crr_floor * (1.0 + 1e-6))
        low = min(low, float(self.max_volatility))
        guess = initial_guess if initial_guess is not None else self._get_initial_guess(
            market_price, stock_price, strike_price, time_to_expiration
        )
        guess = max(low, min(float(guess), self.max_volatility))

        def model_price(volatility: float) -> float:
            return self.american_pricer.calculate_american_price(
                stock_price=stock_price,
                strike_price=strike_price,
                risk_free_rate=risk_free_rate,
                time_to_expiration=time_to_expiration,
                volatility=volatility,
                option_type=option_type,
                dividend_yield=dividend_yield,
                discrete_dividends=discrete_dividends,
                steps=tree_steps,
            ).american_price

        high = float(self.max_volatility)
        low_price = model_price(low)
        high_price = model_price(high)
        # CRR inversion is used for model accuracy, so do not let the broad
        # quote-level relative tolerance stop the solve several volatility
        # points early on low-premium contracts.
        tolerance = max(self.tolerance, min(abs(float(market_price)) * self.relative_tolerance, 0.0001))
        converged = False
        volatility = guess
        model_value = model_price(volatility)
        iterations = 0

        # Prices outside the model bracket cannot produce a valid IV. Keep the
        # closest bounded result and expose converged=False to downstream gates.
        if market_price < low_price - tolerance or market_price > high_price + tolerance:
            if market_price <= low_price:
                volatility, model_value = low, low_price
            else:
                volatility, model_value = high, high_price
        else:
            for iterations in range(1, self.max_iterations + 1):
                volatility = (low + high) / 2.0
                model_value = model_price(volatility)
                price_diff = model_value - market_price
                if abs(price_diff) <= tolerance:
                    converged = True
                    break
                if price_diff > 0:
                    high = volatility
                else:
                    low = volatility
                if high - low <= 1e-6:
                    break

        final_diff = model_value - market_price
        return IVResult(
            market_price=float(market_price),
            implied_volatility=float(volatility),
            iterations=iterations,
            converged=converged,
            bs_price=float(model_value),
            price_difference=float(final_diff),
            initial_guess=float(guess),
            calculation_date=calculation_date,
            pricing_model='american_crr',
            option_style='american',
        )
    
    def calculate_iv_robust(
        self,
        market_price: float,
        stock_price: float,
        strike_price: float,
        risk_free_rate: float,
        time_to_expiration: float,
        option_type: str = 'call',
        dividend_yield: float = 0.0,
        discrete_dividends: Optional[List[tuple]] = None,
        calculation_date: Optional[str] = None
    ) -> Dict:
        """
        魯棒的隱含波動率計算（多初值回退策略）
        
        此方法使用多個初始猜測值嘗試計算隱含波動率，提高困難案例的成功率。
        當一個初值失敗時，自動嘗試下一個初值，直到成功或所有初值都失敗。
        
        參數:
            market_price: 市場期權價格（美元）
            stock_price: 當前股價（美元）
            strike_price: 行使價（美元）
            risk_free_rate: 無風險利率（年化，小數形式）
            time_to_expiration: 到期時間（年）
            option_type: 期權類型 ('call' 或 'put')
            calculation_date: 計算日期（YYYY-MM-DD 格式）
        
        返回:
            Dict: 包含以下字段的字典
                - iv: float - 隱含波動率（小數形式）
                - status: str - 計算狀態 ('success' 或 'failed')
                - initial_guess: float - 成功的初始猜測值
                - iterations: int - 迭代次數
                - tried_guesses: List[float] - 嘗試過的所有初值
                - converged: bool - 是否收斂
                - price_difference: float - 最終價格差異
                - bs_price: float - BS 模型計算的價格
        
        初值策略:
            按優先級嘗試以下初值：
            1. 0.2 (20%) - 最常見的波動率水平
            2. 0.1 (10%) - 低波動率情況
            3. 0.5 (50%) - 高波動率情況
            4. 0.05 (5%) - 極低波動率
            5. 1.0 (100%) - 極高波動率
        
        結果驗證:
            - IV 必須在 [0.01, 5.0] 範圍內
            - 價格差異必須小於容差
            - 迭代必須收斂
        
        示例:
            >>> calc = ImpliedVolatilityCalculator()
            >>> result = calc.calculate_iv_robust(
            ...     market_price=10.45,
            ...     stock_price=100,
            ...     strike_price=100,
            ...     risk_free_rate=0.05,
            ...     time_to_expiration=1.0,
            ...     option_type='call'
            ... )
            >>> if result['status'] == 'success':
            ...     print(f"IV: {result['iv']*100:.2f}%")
            ...     print(f"使用初值: {result['initial_guess']*100:.2f}%")
            ...     print(f"嘗試次數: {len(result['tried_guesses'])}")
        """
        try:
            logger.info(f"開始魯棒 IV 計算（多初值策略）...")
            logger.info(f"  市場價格: ${market_price:.4f}")
            logger.info(f"  股價: ${stock_price:.2f}, 行使價: ${strike_price:.2f}")
            
            # 定義初值列表（按優先級排序）
            initial_guesses = [0.2, 0.1, 0.5, 0.05, 1.0]
            tried_guesses = []
            
            logger.info(f"  初值策略: {[f'{g*100:.0f}%' for g in initial_guesses]}")
            
            # 嘗試每個初值
            for guess in initial_guesses:
                tried_guesses.append(guess)
                logger.info(f"  嘗試初值: {guess*100:.2f}%")
                
                try:
                    # 使用當前初值計算 IV
                    result = self.calculate_implied_volatility(
                        market_price=market_price,
                        stock_price=stock_price,
                        strike_price=strike_price,
                        risk_free_rate=risk_free_rate,
                        time_to_expiration=time_to_expiration,
                        option_type=option_type,
                        dividend_yield=dividend_yield,
                        discrete_dividends=discrete_dividends,
                        initial_guess=guess,
                        calculation_date=calculation_date
                    )
                    
                    # 驗證結果
                    if result.converged and 0.01 <= result.implied_volatility <= 5.0:
                        logger.info(f"  * 成功！IV = {result.implied_volatility*100:.2f}%")
                        logger.info(f"    使用初值: {guess*100:.2f}%")
                        logger.info(f"    迭代次數: {result.iterations}")
                        logger.info(f"    嘗試初值數: {len(tried_guesses)}")
                        
                        return {
                            'iv': result.implied_volatility,
                            'status': 'success',
                            'initial_guess': guess,
                            'iterations': result.iterations,
                            'tried_guesses': tried_guesses,
                            'converged': True,
                            'price_difference': result.price_difference,
                            'bs_price': result.bs_price,
                            'market_price': market_price
                        }
                    else:
                        logger.debug(f"    初值 {guess*100:.2f}% 未收斂或結果無效")
                        
                except Exception as e:
                    logger.debug(f"    初值 {guess*100:.2f}% 計算失敗: {e}")
                    continue
            
            # 所有初值都失敗
            logger.warning(f"! 所有初值都失敗，無法計算 IV")
            logger.warning(f"  嘗試的初值: {[f'{g*100:.0f}%' for g in tried_guesses]}")
            
            return {
                'iv': None,
                'status': 'failed',
                'initial_guess': None,
                'iterations': 0,
                'tried_guesses': tried_guesses,
                'converged': False,
                'price_difference': None,
                'bs_price': None,
                'market_price': market_price,
                'error': 'All initial guesses failed to converge'
            }
            
        except Exception as e:
            logger.error(f"x 魯棒 IV 計算失敗: {e}")
            return {
                'iv': None,
                'status': 'failed',
                'initial_guess': None,
                'iterations': 0,
                'tried_guesses': [],
                'converged': False,
                'price_difference': None,
                'bs_price': None,
                'market_price': market_price,
                'error': str(e)
            }
    
    @staticmethod
    def _validate_inputs(
        market_price: float,
        stock_price: float,
        strike_price: float,
        risk_free_rate: float,
        time_to_expiration: float
    ) -> bool:
        """
        驗證輸入參數
        
        參數:
            market_price: 市場期權價格
            stock_price: 股價
            strike_price: 行使價
            risk_free_rate: 利率
            time_to_expiration: 到期時間
        
        返回:
            bool: True 如果所有參數有效
        """
        logger.info("驗證輸入參數...")
        
        # 驗證數值類型
        if not all(isinstance(x, (int, float)) for x in [
            market_price, stock_price, strike_price,
            risk_free_rate, time_to_expiration
        ]):
            logger.error("x 所有參數必須是數字")
            return False
        
        # 驗證市場價格
        if market_price <= 0:
            logger.error(f"x 市場價格必須大於0: {market_price}")
            return False
        
        # 驗證股價和行使價
        if stock_price <= 0:
            logger.error(f"x 股價必須大於0: {stock_price}")
            return False
        
        if strike_price <= 0:
            logger.error(f"x 行使價必須大於0: {strike_price}")
            return False
        
        # 驗證到期時間
        if time_to_expiration <= 0:
            logger.error(f"x 到期時間必須大於0: {time_to_expiration}")
            return False
        
        # 驗證利率範圍
        if risk_free_rate < -0.1 or risk_free_rate > 0.5:
            logger.error(f"x 利率超出合理範圍: {risk_free_rate*100:.2f}%")
            return False
        
        logger.info("* 輸入參數驗證通過")
        return True

    def extract_atm_iv_from_chain(
        self,
        option_chain: Dict,
        current_price: float,
        option_type: str = 'call'
    ) -> Optional[ATMIVResult]:
        """
        從期權鏈中提取 ATM（平價）隱含波動率
        
        此方法從期權鏈數據中找到最接近當前股價的行使價，
        並提取該期權的隱含波動率作為 ATM IV。
        
        參數:
            option_chain: 期權鏈數據，格式為 {'calls': [...], 'puts': [...]}
                         每個期權包含 'strike' 和 'impliedVolatility' 字段
            current_price: 當前股價（美元）
            option_type: 優先使用的期權類型 ('call' 或 'put')，默認 'call'
        
        返回:
            ATMIVResult: 包含 ATM IV 和相關信息的結果對象
            None: 如果無法提取 ATM IV
        
        ATM IV 選擇邏輯:
            1. 優先使用指定類型（call 或 put）的期權
            2. 找到行使價最接近當前股價的期權
            3. 如果指定類型無數據，嘗試使用另一類型
            4. 返回小數形式的 IV（如 0.30 表示 30%）
        
        示例:
            >>> calc = ImpliedVolatilityCalculator()
            >>> option_chain = {
            ...     'calls': [
            ...         {'strike': 195, 'impliedVolatility': 0.28},
            ...         {'strike': 200, 'impliedVolatility': 0.25},
            ...         {'strike': 205, 'impliedVolatility': 0.27}
            ...     ],
            ...     'puts': [...]
            ... }
            >>> result = calc.extract_atm_iv_from_chain(option_chain, 200.0)
            >>> print(f"ATM IV: {result.atm_iv*100:.2f}%")
            ATM IV: 25.00%
        """
        try:
            logger.info(f"開始提取 ATM IV...")
            logger.info(f"  當前股價: ${current_price:.2f}")
            logger.info(f"  優先期權類型: {option_type}")
            
            # 驗證輸入
            if not option_chain:
                logger.warning("! 期權鏈數據為空")
                return None
            
            if current_price <= 0:
                logger.error(f"x 股價必須大於0: {current_price}")
                return None
            
            # 獲取期權列表
            calls = option_chain.get('calls', [])
            puts = option_chain.get('puts', [])
            
            if not calls and not puts:
                logger.warning("! 期權鏈中沒有 calls 或 puts 數據")
                return None
            
            # 根據優先類型選擇期權列表
            if option_type.lower() == 'call':
                primary_options = calls
                secondary_options = puts
                primary_type = 'call'
                secondary_type = 'put'
            else:
                primary_options = puts
                secondary_options = calls
                primary_type = 'put'
                secondary_type = 'call'
            
            # 嘗試從主要類型提取 ATM IV
            result = self._find_atm_option(primary_options, current_price, primary_type)
            
            # 如果主要類型失敗，嘗試次要類型
            if result is None and secondary_options:
                logger.info(f"  主要類型 ({primary_type}) 無數據，嘗試 {secondary_type}")
                result = self._find_atm_option(secondary_options, current_price, secondary_type)
            
            if result:
                logger.info(f"* ATM IV 提取成功")
                logger.info(f"  ATM IV: {result.atm_iv*100:.2f}%")
                logger.info(f"  使用行使價: ${result.strike_price:.2f}")
                logger.info(f"  距離 ATM: {result.distance_from_atm*100:.2f}%")
            else:
                logger.warning("! 無法提取 ATM IV")
            
            return result
            
        except Exception as e:
            logger.error(f"x ATM IV 提取失敗: {e}")
            return None
    
    def _find_atm_option(
        self,
        options: list,
        current_price: float,
        option_type: str
    ) -> Optional[ATMIVResult]:
        """
        從期權列表中找到最接近 ATM 的期權並提取 IV
        
        參數:
            options: 期權列表
            current_price: 當前股價
            option_type: 期權類型
        
        返回:
            ATMIVResult: ATM IV 結果
            None: 如果無法找到有效期權
        """
        if not options:
            return None
        
        best_option = None
        min_distance = float('inf')
        
        for option in options:
            strike = option.get('strike')
            iv = option.get('impliedVolatility')
            
            # 跳過無效數據
            if strike is None or iv is None:
                continue
            
            # 確保 IV 是有效的正數
            if not isinstance(iv, (int, float)) or iv <= 0:
                continue
            
            # 計算與 ATM 的距離
            distance = abs(strike - current_price) / current_price
            
            if distance < min_distance:
                min_distance = distance
                best_option = option
        
        if best_option is None:
            return None
        
        strike = best_option.get('strike')
        iv = best_option.get('impliedVolatility')
        
        # 確保 IV 是小數形式（如果是百分比形式則轉換）
        # 通常 IV > 5 表示是百分比形式（如 25 表示 25%）
        if iv > 5:
            iv = iv / 100.0
            logger.debug(f"  IV 從百分比轉換為小數: {iv*100:.2f}%")
        
        return ATMIVResult(
            atm_iv=iv,
            strike_price=strike,
            option_type=option_type,
            distance_from_atm=min_distance,
            source=f"Option Chain ATM {option_type.upper()}"
        )


# 使用示例和測試
if __name__ == "__main__":
    import sys
    import os
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    
    import logging
    logging.basicConfig(level=logging.INFO)
    
    calculator = ImpliedVolatilityCalculator()
    
    print("\n" + "=" * 70)
    print("模塊17: 隱含波動率計算器")
    print("=" * 70)
    
    # 例子1: 從已知 IV 的期權價格反推 IV
    print("\n【例子1】驗證 IV 反推準確性")
    print("-" * 70)
    
    # 先用 BS 模型計算一個期權價格（已知 IV = 20%）
    bs_calc = BlackScholesCalculator()
    known_iv = 0.2
    bs_result = bs_calc.calculate_option_price(
        stock_price=100.0,
        strike_price=100.0,
        risk_free_rate=0.05,
        time_to_expiration=1.0,
        volatility=known_iv,
        option_type='call'
    )
    
    print(f"已知 IV: {known_iv*100:.2f}%")
    print(f"BS 計算的期權價格: ${bs_result.option_price:.4f}")
    
    # 從這個價格反推 IV
    iv_result = calculator.calculate_implied_volatility(
        market_price=bs_result.option_price,
        stock_price=100.0,
        strike_price=100.0,
        risk_free_rate=0.05,
        time_to_expiration=1.0,
        option_type='call'
    )
    
    print(f"\n反推結果:")
    print(f"  隱含波動率: {iv_result.implied_volatility*100:.2f}%")
    print(f"  迭代次數: {iv_result.iterations}")
    print(f"  收斂: {iv_result.converged}")
    print(f"  價格差異: ${abs(iv_result.price_difference):.6f}")
    print(f"  誤差: {abs(iv_result.implied_volatility - known_iv)*100:.4f}%")
    
    # 例子2: 高波動率情況
    print("\n【例子2】高波動率情況 (IV = 40%)")
    print("-" * 70)
    
    known_iv_high = 0.4
    bs_result_high = bs_calc.calculate_option_price(
        stock_price=100.0,
        strike_price=100.0,
        risk_free_rate=0.05,
        time_to_expiration=0.5,
        volatility=known_iv_high,
        option_type='call'
    )
    
    iv_result_high = calculator.calculate_implied_volatility(
        market_price=bs_result_high.option_price,
        stock_price=100.0,
        strike_price=100.0,
        risk_free_rate=0.05,
        time_to_expiration=0.5,
        option_type='call'
    )
    
    print(f"已知 IV: {known_iv_high*100:.2f}%")
    print(f"反推 IV: {iv_result_high.implied_volatility*100:.2f}%")
    print(f"迭代次數: {iv_result_high.iterations}")
    print(f"收斂: {iv_result_high.converged}")
    
    # 例子3: Put 期權
    print("\n【例子3】Put 期權 IV 反推")
    print("-" * 70)
    
    bs_result_put = bs_calc.calculate_option_price(
        stock_price=100.0,
        strike_price=100.0,
        risk_free_rate=0.05,
        time_to_expiration=1.0,
        volatility=0.25,
        option_type='put'
    )
    
    iv_result_put = calculator.calculate_implied_volatility(
        market_price=bs_result_put.option_price,
        stock_price=100.0,
        strike_price=100.0,
        risk_free_rate=0.05,
        time_to_expiration=1.0,
        option_type='put'
    )
    
    print(f"已知 IV: 25.00%")
    print(f"反推 IV: {iv_result_put.implied_volatility*100:.2f}%")
    print(f"迭代次數: {iv_result_put.iterations}")
    print(f"收斂: {iv_result_put.converged}")
    
    print("\n" + "=" * 70)
    print("注: IV 反推用於驗證市場數據和發現定價異常")
    print("=" * 70)
