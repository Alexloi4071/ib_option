# calculation_layer/module3_arbitrage_spread.py
"""
模塊3: 套戥水位計算 (Arbitrage Spread)
書籍來源: 《期權制勝2》第一課

修改歷史:
- 2025-12-08: 添加 ATM IV 支持，使用 Module 15 的 calculate_option_price_with_atm_iv 方法
              添加 IV 不一致警告檢測（Requirements 4.1, 4.2, 4.3, 4.4）
"""

import logging
from dataclasses import dataclass, field
from typing import Dict, Optional
from datetime import datetime

logger = logging.getLogger(__name__)


@dataclass
class ArbitrageSpreadResult:
    """套戥水位計算結果"""
    market_option_price: float
    fair_value: float
    arbitrage_spread: float
    spread_percentage: float
    recommendation: str
    calculation_date: str
    # 新增字段：IV 來源和警告（Requirements 4.3, 4.4）
    iv_used: Optional[float] = None  # 使用的 IV 值
    iv_source: Optional[str] = None  # IV 來源標識
    iv_warning: Optional[str] = None  # IV 不一致警告
    
    def to_dict(self) -> Dict:
        """轉換為字典"""
        result = {
            'market_option_price': round(self.market_option_price, 2),
            'fair_value': round(self.fair_value, 2),
            'arbitrage_spread': round(self.arbitrage_spread, 2),
            'spread_percentage': round(self.spread_percentage, 4),
            'recommendation': self.recommendation,
            'calculation_date': self.calculation_date
        }
        # 添加 IV 相關信息（Requirements 4.3）
        if self.iv_used is not None:
            result['iv_used'] = round(self.iv_used, 4)
            result['iv_used_percent'] = round(self.iv_used * 100, 2)
        if self.iv_source is not None:
            result['iv_source'] = self.iv_source
        if self.iv_warning is not None:
            result['iv_warning'] = self.iv_warning
        return result


class ArbitrageSpreadCalculator:
    """
    套戥水位計算器 (使用相對閾值)
    
    書籍來源: 《期權制勝2》第一課
    
    公式 (100%書籍):
    ────────────────────────────────
    套戥水位 = 市場期權價格 - 公允值
    
    套戥百分比 = (套戥水位 / 公允值) × 100%
    
    判斷準則 (使用相對百分比閾值):
    - 套戥百分比 > +5%: 嚴重高估，建議沽出
    - 套戥百分比 +2~+5%: 略高估，觀望或輕倉沽出
    - 套戥百分比 ±2%: 合理定價，無套戥機會
    - 套戥百分比 -2~-5%: 略低估，考慮買入
    - 套戥百分比 < -5%: 嚴重低估，建議買入
    
    理論:
    當市場期權價格偏離理論公允值時，存在套戥機會
    可以通過買入低估期權、沽出高估期權來獲利
    
    為什麼使用相對閾值?
    - $0.50對於$10期權是5% (顯著)
    - $0.50對於$200期權只是0.25% (不顯著)
    - 相對閾值確保判斷標準的一致性
    ────────────────────────────────
    """
    
    # 相對百分比閾值
    THRESHOLDS = {
        'strong_overvalued': 5.0,    # 5%以上 - 嚴重高估
        'overvalued': 2.0,           # 2-5% - 略高估
        'fair': 2.0,                 # ±2% - 合理
        'undervalued': -2.0,         # -2~-5% - 略低估
        'strong_undervalued': -5.0   # -5%以下 - 嚴重低估
    }
    
    def __init__(self):
        """初始化計算器"""
        logger.info("* 套戥水位計算器已初始化")
    
    def calculate(self,
                  market_option_price: float,
                  fair_value: float,
                  bid_price: float = None,
                  ask_price: float = None,
                  calculation_date: str = None) -> ArbitrageSpreadResult:
        """
        計算套戥水位
        
        參數:
            market_option_price: 市場期權價格 (美元)
            fair_value: 公允值 (美元)
            bid_price: 買入價 (可選)
            ask_price: 賣出價 (可選)
            calculation_date: 計算日期
        
        返回:
            ArbitrageSpreadResult: 完整計算結果
        """
        try:
            logger.info(f"開始計算套戥水位...")
            logger.info(f"  市場期權價格: ${market_option_price:.2f}")
            logger.info(f"  公允值: ${fair_value:.2f}")
            if bid_price is not None and ask_price is not None:
                logger.info(f"  Bid/Ask: ${bid_price:.2f} / ${ask_price:.2f}")
            
            # 驗證輸入
            if not self._validate_inputs(market_option_price, fair_value):
                raise ValueError("輸入參數無效")
            
            # 獲取計算日期
            if calculation_date is None:
                calculation_date = datetime.now().strftime('%Y-%m-%d')
            
            # 計算套戥水位
            arbitrage_spread = market_option_price - fair_value
            
            # 計算套戥百分比 (相對閾值)
            spread_percentage = (arbitrage_spread / fair_value) * 100 if fair_value != 0 else 0
            
            # 基於相對閾值判斷
            recommendation = ""
            
            # 如果有 Bid/Ask 數據，進行更精確的判斷
            if bid_price is not None and ask_price is not None and bid_price > 0 and ask_price > 0:
                # 判斷是否真的有偏離空間 (考慮買賣價差)
                if fair_value < bid_price:
                    # 理論價 < Bid，說明市場價(Bid)過高，可以 Sell at Bid
                    real_profit_pct = ((bid_price - fair_value) / fair_value) * 100
                    if real_profit_pct > self.THRESHOLDS['overvalued']:
                        recommendation = f"高估 (Bid > 理論價) - 可考慮沽出 (潛在理論利潤 {real_profit_pct:.1f}%)"
                    else:
                        recommendation = "略高估 - 但利潤空間有限 (考慮交易成本)"
                elif fair_value > ask_price:
                    # 理論價 > Ask，說明市場價(Ask)過低，可以 Buy at Ask
                    real_profit_pct = ((fair_value - ask_price) / ask_price) * 100
                    if real_profit_pct > abs(self.THRESHOLDS['undervalued']):
                        recommendation = f"低估 (Ask < 理論價) - 可考慮買入 (潛在理論利潤 {real_profit_pct:.1f}%)"
                    else:
                        recommendation = "略低估 - 但利潤空間有限 (考慮交易成本)"
                else:
                    # 理論價在 Bid/Ask 之間，無偏離空間
                    recommendation = "合理定價 - 理論價在買賣價差內 (無理論偏離空間)"
            
            # 如果沒有 Bid/Ask 或上面的判斷未觸發 (fallback 到中間價判斷)
            if not recommendation:
                if spread_percentage >= self.THRESHOLDS['strong_overvalued']:
                    recommendation = "嚴重高估 - 強烈偏離 (建議沽出)"
                elif spread_percentage >= self.THRESHOLDS['overvalued']:
                    recommendation = "略高估 - 輕微偏離 (觀望或輕倉沽出)"
                elif spread_percentage >= -self.THRESHOLDS['fair']:
                    recommendation = "合理定價 - 無偏離 (公平價格,建議觀望)"
                elif spread_percentage >= self.THRESHOLDS['strong_undervalued']:
                    recommendation = "略低估 - 輕微偏離 (考慮買入)"
                else:
                    recommendation = "嚴重低估 - 強烈偏離 (建議買入)"
            
            logger.info(f"  計算結果:")
            logger.info(f"    偏離水位: ${arbitrage_spread:.2f}")
            logger.info(f"    偏離百分比: {spread_percentage:.4f}%")
            logger.info(f"    建議: {recommendation}")
            
            result = ArbitrageSpreadResult(
                market_option_price=market_option_price,
                fair_value=fair_value,
                arbitrage_spread=arbitrage_spread,
                spread_percentage=spread_percentage,
                recommendation=recommendation,
                calculation_date=calculation_date
            )
            
            logger.info(f"* 套戥水位計算完成")
            return result
            
        except Exception as e:
            logger.error(f"x 套戥水位計算失敗: {e}")
            raise
    
    def calculate_with_momentum(
        self,
        market_option_price: float,
        fair_value: float,
        momentum_score: float,
        ticker: str = "",
        bid_price: float = None,
        ask_price: float = None,
        calculation_date: str = None
    ) -> ArbitrageSpreadResult:
        """
        計算套戥水位（整合動量過濾器）
        
        這是增強版的calculate方法，會考慮動量因素來調整建議。
        
        參數:
            market_option_price: 市場期權價格
            fair_value: 公允值（期權理論價）
            momentum_score: 動量得分（0-1，來自Module 21）
            ticker: 股票代碼（用於日誌）
            bid_price: 買入價（可選）
            ask_price: 賣出價（可選）
            calculation_date: 計算日期
        
        返回:
            ArbitrageSpreadResult: 包含動量調整後的建議
        
        邏輯:
            1. 先計算基本的套戥水位
            2. 如果期權被高估（建議Short）：
               - 動量強（>0.7）：改為"觀望"（避免逆勢虧損）
               - 動量中（0.4-0.7）：改為"謹慎Short"
               - 動量弱（<0.4）：保持"Short"建議
            3. 如果期權被低估（建議Long）：
               - 動量強：加強"Long"建議
               - 動量弱：保持"Long"建議
        """
        try:
            logger.info(f"開始計算套戥水位（含動量過濾）...")
            if ticker:
                logger.info(f"  股票: {ticker}")
            logger.info(f"  動量得分: {momentum_score:.4f}")
            
            # 第1步：計算基本套戥水位
            basic_result = self.calculate(
                market_option_price=market_option_price,
                fair_value=fair_value,
                bid_price=bid_price,
                ask_price=ask_price,
                calculation_date=calculation_date
            )
            
            # 第2步：根據動量調整建議
            spread_pct = basic_result.spread_percentage
            original_recommendation = basic_result.recommendation
            adjusted_recommendation = original_recommendation
            momentum_note = ""
            
            # 情況1：期權被高估（spread_pct > 2%）
            if spread_pct >= self.THRESHOLDS['overvalued']:
                if momentum_score >= 0.7:
                    # 強動量：不要逆勢做空
                    adjusted_recommendation = f"⚠️ 觀望 - 雖然高估{spread_pct:.1f}%，但動量強勁（{momentum_score:.2f}），不建議逆勢做空"
                    momentum_note = "強動量警告：避免在上漲趨勢中做空（參考NVDA 2023案例）"
                    logger.warning(f"! 動量過濾: 高估但動量強，建議觀望")
                
                elif momentum_score >= 0.4:
                    # 中等動量：謹慎做空
                    adjusted_recommendation = f"⚠️ 謹慎Short - 高估{spread_pct:.1f}%，但動量中等（{momentum_score:.2f}），建議輕倉或觀望"
                    momentum_note = "中等動量：建議等待動量轉弱或使用小倉位"
                    logger.info(f"  動量過濾: 高估+中等動量，謹慎操作")
                
                else:
                    # 弱動量：可以做空
                    adjusted_recommendation = f"✓ Short - 高估{spread_pct:.1f}%且動量轉弱（{momentum_score:.2f}），適合做空"
                    momentum_note = "弱動量確認：估值高+動量弱，做空時機成熟"
                    logger.info(f"  動量過濾: 高估+弱動量，確認Short")
            
            # 情況2：期權被低估（spread_pct < -2%）
            elif spread_pct <= self.THRESHOLDS['undervalued']:
                if momentum_score >= 0.7:
                    # 強動量+低估：強烈買入信號
                    adjusted_recommendation = f"✓✓ 強烈Long - 低估{abs(spread_pct):.1f}%且動量強勁（{momentum_score:.2f}），雙重買入信號"
                    momentum_note = "強動量+低估：最佳買入機會"
                    logger.info(f"  動量過濾: 低估+強動量，強烈Long")
                
                else:
                    # 弱動量+低估：普通買入信號
                    adjusted_recommendation = f"✓ Long - 低估{abs(spread_pct):.1f}%，動量{momentum_score:.2f}"
                    momentum_note = "低估確認：適合買入"
                    logger.info(f"  動量過濾: 低估，確認Long")
            
            # 情況3：合理定價（-2% ~ +2%）
            else:
                momentum_note = f"估值合理，動量{momentum_score:.2f}"
            
            # 第3步：更新結果
            result = ArbitrageSpreadResult(
                market_option_price=basic_result.market_option_price,
                fair_value=basic_result.fair_value,
                arbitrage_spread=basic_result.arbitrage_spread,
                spread_percentage=basic_result.spread_percentage,
                recommendation=adjusted_recommendation,
                calculation_date=basic_result.calculation_date
            )
            
            # 添加額外信息到結果字典
            result_dict = result.to_dict()
            result_dict['momentum_score'] = round(momentum_score, 4)
            result_dict['momentum_note'] = momentum_note
            result_dict['original_recommendation'] = original_recommendation
            result_dict['momentum_adjusted'] = (adjusted_recommendation != original_recommendation)
            
            logger.info(f"  最終建議: {adjusted_recommendation}")
            logger.info(f"* 套戥水位計算完成（含動量過濾）")
            
            return result
            
        except Exception as e:
            logger.error(f"x 套戥水位計算失敗（含動量）: {e}")
            # 降級到基本計算
            return self.calculate(
                market_option_price=market_option_price,
                fair_value=fair_value,
                bid_price=bid_price,
                ask_price=ask_price,
                calculation_date=calculation_date
            )
    
    def calculate_with_atm_iv(
        self,
        market_option_price: float,
        stock_price: float,
        strike_price: float,
        risk_free_rate: float,
        time_to_expiration: float,
        market_iv: float,
        atm_iv: Optional[float] = None,
        option_type: str = 'call',
        bid_price: Optional[float] = None,
        ask_price: Optional[float] = None,
        calculation_date: Optional[str] = None,
        dividend_yield: float = 0.0,
        discrete_dividends: Optional[list] = None,
        borrow_rate: float = 0.0,
        is_american: bool = True,
    ) -> ArbitrageSpreadResult:
        """
        計算套戥水位，使用 ATM IV 計算理論價格
        
        此方法使用 Module 15 的 calculate_option_price_with_atm_iv 方法
        計算期權理論價格（公允值），優先使用 ATM IV 作為波動率輸入。
        
        參數:
            market_option_price: 市場期權價格（美元）
            stock_price: 當前股價（美元）
            strike_price: 行使價（美元）
            risk_free_rate: 無風險利率（年化，小數形式，如 0.05 表示 5%）
            time_to_expiration: 到期時間（年，如 0.077 表示約 28 天）
            market_iv: 整體市場 IV（回退選項，小數形式）
            atm_iv: ATM 隱含波動率（來自 Module 17，可選，小數形式）
            option_type: 期權類型 ('call' 或 'put')
            bid_price: 買入價（可選）
            ask_price: 賣出價（可選）
            calculation_date: 計算日期（YYYY-MM-DD 格式）
        
        返回:
            ArbitrageSpreadResult: 包含套戥水位、IV 來源和警告的完整結果
        
        IV 選擇邏輯（Requirements 4.1）:
            1. 如果 atm_iv 有效（非 None 且 > 0），使用 ATM IV
            2. 否則回退使用 market_iv
        
        IV 不一致警告（Requirements 4.2, 4.4）:
            - 當 ATM IV 與 Market IV 差異超過 30% 時，添加警告
            - 當套戥價差超過 5% 時，驗證是否因 IV 來源不一致導致
        
        示例:
            >>> calc = ArbitrageSpreadCalculator()
            >>> result = calc.calculate_with_atm_iv(
            ...     market_option_price=5.50,
            ...     stock_price=200.0,
            ...     strike_price=200.0,
            ...     risk_free_rate=0.05,
            ...     time_to_expiration=0.077,
            ...     market_iv=0.30,
            ...     atm_iv=0.25,
            ...     option_type='call'
            ... )
            >>> print(f"套戥水位: ${result.arbitrage_spread:.2f}")
            >>> print(f"IV 來源: {result.iv_source}")
        
        Requirements: 4.1, 4.2, 4.3, 4.4
        """
        try:
            logger.info(f"開始計算套戥水位（使用 ATM IV）...")
            logger.info(f"  市場期權價格: ${market_option_price:.2f}")
            logger.info(f"  股價: ${stock_price:.2f}, 行使價: ${strike_price:.2f}")
            logger.info(f"  利率: {risk_free_rate*100:.2f}%, 時間: {time_to_expiration:.4f}年")
            logger.info(f"  Market IV: {market_iv*100:.2f}%")
            
            if atm_iv is not None:
                logger.info(f"  ATM IV: {atm_iv*100:.2f}%")
            else:
                logger.info(f"  ATM IV: 未提供")
            
            # 獲取計算日期
            if calculation_date is None:
                calculation_date = datetime.now().strftime('%Y-%m-%d')
            
            # 導入定價器（H-20: 支援股息、借券費率與美式/歐式定價）
            from calculation_layer.module15_black_scholes import BlackScholesCalculator
            
            bs_calculator = BlackScholesCalculator()
            # L-04: Reject bool values masquerading as numeric IV (True == 1.0)
            if isinstance(atm_iv, bool) or isinstance(market_iv, bool):
                raise ValueError("atm_iv and market_iv cannot be bool")
            if atm_iv is not None and atm_iv > 0:
                iv_used = float(atm_iv)
                iv_source = 'ATM IV (Module 17)'
            else:
                iv_used = float(market_iv)
                iv_source = 'Market IV (fallback)'

            if is_american:
                from calculation_layer.american_option_pricer import AmericanOptionPricer
                am_pricer = AmericanOptionPricer()
                am_res = am_pricer.calculate_american_price(
                    stock_price=stock_price,
                    strike_price=strike_price,
                    risk_free_rate=risk_free_rate,
                    time_to_expiration=time_to_expiration,
                    volatility=iv_used,
                    option_type=option_type,
                    dividend_yield=dividend_yield,
                    discrete_dividends=discrete_dividends,
                    borrow_rate=borrow_rate,
                )
                fair_value = am_res.american_price
            else:
                bs_result = bs_calculator.calculate_option_price_with_atm_iv(
                    stock_price=stock_price,
                    strike_price=strike_price,
                    risk_free_rate=risk_free_rate,
                    time_to_expiration=time_to_expiration,
                    market_iv=market_iv,
                    atm_iv=atm_iv,
                    option_type=option_type,
                    dividend_yield=dividend_yield,
                    discrete_dividends=discrete_dividends,
                    borrow_rate=borrow_rate,
                    calculation_date=calculation_date
                )
                fair_value = bs_result.option_price
                iv_used = bs_result.volatility
                iv_source = bs_result.iv_source
            
            logger.info(f"  理論價格（公允值）: ${fair_value:.4f}")
            logger.info(f"  使用的 IV: {iv_used*100:.2f}%")
            logger.info(f"  IV 來源: {iv_source}")
            
            # 檢查 IV 不一致警告（Requirements 4.2, 4.4）
            iv_warning = self._check_iv_inconsistency(
                atm_iv=atm_iv,
                market_iv=market_iv,
                market_option_price=market_option_price,
                fair_value=fair_value
            )
            
            if iv_warning:
                logger.warning(f"! IV 不一致警告: {iv_warning}")
            
            # 驗證輸入
            if not self._validate_inputs(market_option_price, fair_value):
                raise ValueError("輸入參數無效")
            
            # 計算套戥水位
            arbitrage_spread = market_option_price - fair_value
            
            # 計算套戥百分比
            spread_percentage = (arbitrage_spread / fair_value) * 100 if fair_value != 0 else 0
            
            # 基於相對閾值判斷
            recommendation = ""
            
            # 如果有 Bid/Ask 數據，進行更精確的判斷
            if bid_price is not None and ask_price is not None and bid_price > 0 and ask_price > 0:
                if fair_value < bid_price:
                    real_profit_pct = ((bid_price - fair_value) / fair_value) * 100
                    if real_profit_pct > self.THRESHOLDS['overvalued']:
                        recommendation = f"高估 (Bid > 理論價) - 可直接沽出獲利 (潛在利潤 {real_profit_pct:.1f}%)"
                    else:
                        recommendation = "略高估 - 但利潤空間有限 (考慮交易成本)"
                elif fair_value > ask_price:
                    real_profit_pct = ((fair_value - ask_price) / ask_price) * 100
                    if real_profit_pct > abs(self.THRESHOLDS['undervalued']):
                        recommendation = f"低估 (Ask < 理論價) - 可直接買入獲利 (潛在利潤 {real_profit_pct:.1f}%)"
                    else:
                        recommendation = "略低估 - 但利潤空間有限 (考慮交易成本)"
                else:
                    recommendation = "合理定價 - 理論價在買賣價差內 (無套利空間)"
            
            # Fallback 到中間價判斷
            if not recommendation:
                if spread_percentage >= self.THRESHOLDS['strong_overvalued']:
                    recommendation = "嚴重高估 - 強烈套戥機會 (建議沽出)"
                elif spread_percentage >= self.THRESHOLDS['overvalued']:
                    recommendation = "略高估 - 輕微套戥機會 (觀望或輕倉沽出)"
                elif spread_percentage >= -self.THRESHOLDS['fair']:
                    recommendation = "合理定價 - 無套戥機會 (公平價格,建議觀望)"
                elif spread_percentage >= self.THRESHOLDS['strong_undervalued']:
                    recommendation = "略低估 - 輕微套戥機會 (考慮買入)"
                else:
                    recommendation = "嚴重低估 - 強烈套戥機會 (建議買入)"
            
            logger.info(f"  計算結果:")
            logger.info(f"    套戥水位: ${arbitrage_spread:.2f}")
            logger.info(f"    套戥百分比: {spread_percentage:.4f}%")
            logger.info(f"    建議: {recommendation}")
            
            # 建立結果對象（包含 IV 來源和警告，Requirements 4.3）
            result = ArbitrageSpreadResult(
                market_option_price=market_option_price,
                fair_value=fair_value,
                arbitrage_spread=arbitrage_spread,
                spread_percentage=spread_percentage,
                recommendation=recommendation,
                calculation_date=calculation_date,
                iv_used=iv_used,
                iv_source=iv_source,
                iv_warning=iv_warning
            )
            
            logger.info(f"* 套戥水位計算完成（使用 ATM IV）")
            return result
            
        except Exception as e:
            logger.error(f"x 套戥水位計算失敗（ATM IV）: {e}")
            raise
    
    def _check_iv_inconsistency(
        self,
        atm_iv: Optional[float],
        market_iv: float,
        market_option_price: float,
        fair_value: float
    ) -> Optional[str]:
        """
        檢查 IV 不一致警告
        
        當 ATM IV 與 Market IV 差異較大時，或套戥價差超過 5% 時，
        生成警告信息。
        
        參數:
            atm_iv: ATM 隱含波動率
            market_iv: 整體市場 IV
            market_option_price: 市場期權價格
            fair_value: 理論價格（公允值）
        
        返回:
            str: 警告信息，如果沒有警告則返回 None
        
        Requirements: 4.2, 4.4
        """
        warnings = []
        
        # 檢查 ATM IV 與 Market IV 差異（Requirements 4.4）
        if atm_iv is not None and atm_iv > 0 and market_iv > 0:
            iv_diff_pct = abs(atm_iv - market_iv) / market_iv * 100
            if iv_diff_pct > 30:  # 30% 差異閾值
                warnings.append(
                    f"ATM IV ({atm_iv*100:.1f}%) 與 Market IV ({market_iv*100:.1f}%) "
                    f"差異 {iv_diff_pct:.1f}%，可能影響定價準確性"
                )
        
        # 檢查套戥價差是否超過 5%（Requirements 4.2）
        if fair_value > 0:
            spread_pct = abs(market_option_price - fair_value) / fair_value * 100
            if spread_pct > 5:
                # 如果 ATM IV 和 Market IV 都存在且差異大，可能是 IV 來源不一致導致
                if atm_iv is not None and market_iv > 0:
                    iv_diff_pct = abs(atm_iv - market_iv) / market_iv * 100
                    if iv_diff_pct > 15:  # 15% 差異可能導致顯著價差
                        warnings.append(
                            f"套戥價差 {spread_pct:.1f}% 超過 5%，"
                            f"可能因 IV 來源不一致（ATM vs Market）導致"
                        )
        
        if warnings:
            return "; ".join(warnings)
        return None
    
    @staticmethod
    def _validate_inputs(market_price: float, fair_value: float) -> bool:
        """驗證輸入參數（H-20: 拒收 bool / NaN / Inf）"""
        import math
        logger.info("驗證輸入參數...")
        
        if isinstance(market_price, bool) or not isinstance(market_price, (int, float)) or not math.isfinite(float(market_price)):
            logger.error(f"x 市場價格必須是有限數字")
            return False
        
        if market_price < 0:
            logger.error(f"x 市場價格不能為負")
            return False
        
        if isinstance(fair_value, bool) or not isinstance(fair_value, (int, float)) or not math.isfinite(float(fair_value)):
            logger.error(f"x 公允值必須是有限數字")
            return False
        
        if fair_value <= 0:
            logger.error(f"x 公允值必須大於0")
            return False
        
        logger.info("* 輸入參數驗證通過")
        return True


# 使用示例和測試
if __name__ == "__main__":
    import logging
    logging.basicConfig(level=logging.INFO)
    
    calculator = ArbitrageSpreadCalculator()
    
    print("\n" + "=" * 70)
    print("模塊3: 套戥水位計算")
    print("=" * 70)
    
    # 例子1: 期權高估
    print("\n【例子1】期權高估情況")
    print("-" * 70)
    
    result1 = calculator.calculate(
        market_option_price=3.50,
        fair_value=2.80
    )
    
    print(f"\n計算結果:")
    print(f"  市場期權價格: ${result1.market_option_price:.2f}")
    print(f"  公允值: ${result1.fair_value:.2f}")
    print(f"  套戥水位: ${result1.arbitrage_spread:.2f}")
    print(f"  套戥百分比: {result1.spread_percentage:.4f}%")
    print(f"  建議: {result1.recommendation}")
    
    # 例子2: 期權低估
    print("\n【例子2】期權低估情況")
    print("-" * 70)
    
    result2 = calculator.calculate(
        market_option_price=1.50,
        fair_value=2.80
    )
    
    print(f"\n計算結果:")
    print(f"  市場期權價格: ${result2.market_option_price:.2f}")
    print(f"  公允值: ${result2.fair_value:.2f}")
    print(f"  套戥水位: ${result2.arbitrage_spread:.2f}")
    print(f"  套戥百分比: {result2.spread_percentage:.4f}%")
    print(f"  建議: {result2.recommendation}")
    
    # 例子3: 價格合理
    print("\n【例子3】價格合理情況")
    print("-" * 70)
    
    result3 = calculator.calculate(
        market_option_price=2.80,
        fair_value=2.80
    )
    
    print(f"\n計算結果:")
    print(f"  市場期權價格: ${result3.market_option_price:.2f}")
    print(f"  公允值: ${result3.fair_value:.2f}")
    print(f"  套戥水位: ${result3.arbitrage_spread:.2f}")
    print(f"  套戥百分比: {result3.spread_percentage:.4f}%")
    print(f"  建議: {result3.recommendation}")
    
    print("\n" + "=" * 70)
    print("注: 套戥水位反映市場定價是否合理 (書籍理論)")
    print("=" * 70)
