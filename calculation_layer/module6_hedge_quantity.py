# calculation_layer/module6_hedge_quantity.py
"""
模塊6: 對沖量計算 (Hedge Quantity)
書籍來源: 《期權制勝》第七課
"""

import logging
from dataclasses import dataclass
from typing import Dict, Optional
from datetime import datetime
from utils.option_contract_terms import resolve_contract_multiplier

logger = logging.getLogger(__name__)


@dataclass
class HedgeQuantityResult:
    """對沖量計算結果"""
    stock_quantity: int
    stock_price: float
    portfolio_value: float
    underlying_shares_per_contract: Optional[int]
    hedge_contracts: int
    coverage_percentage: float
    calculation_date: str
    
    def to_dict(self) -> Dict:
        """轉換為字典"""
        return {
            'stock_quantity': self.stock_quantity,
            'stock_price': round(self.stock_price, 2),
            'portfolio_value': round(self.portfolio_value, 2),
            'underlying_shares_per_contract': self.underlying_shares_per_contract,
            'hedge_contracts': self.hedge_contracts,
            'coverage_percentage': round(self.coverage_percentage, 2),
            'calculation_date': self.calculation_date
        }


class HedgeQuantityCalculator:
    """
    對沖量計算器
    
    書籍來源: 《期權制勝》第七課
    
    公式 (100%書籍):
    ────────────────────────────────
    對沖份數 = 正股數量 / (每張合約實際交割股數)
    
    其中:
    - 正股持倉市值 = 正股數量 × 股價
    - 每張合約實際交割股數需由合約條款資料提供
    
    原理:
    標準合約通常交割100股，但調整合約可以不同
    對沖就是用期權來抵消正股的風險
    Put 對沖股數必須按該合約交割股數計算
    
    例子:
    - 持有1000股，股價100：市值10萬
    - 若每張合約交割100股，則需要 1000 / 100 = 10張
    ────────────────────────────────
    """
    
    def __init__(self):
        """初始化計算器"""
        logger.info("* 對沖量計算器已初始化")
    
    def calculate(self,
                  stock_quantity: int,
                  stock_price: float,
                  underlying_shares_per_contract: int = None,
                  calculation_date: str = None) -> HedgeQuantityResult:
        """
        計算對沖量
        
        參數:
            stock_quantity: 正股數量 (股)
            stock_price: 股價 (美元)
            underlying_shares_per_contract: 已核實每張實際交割股數；不可用合約乘數代替
            calculation_date: 計算日期
        
        返回:
            HedgeQuantityResult: 完整計算結果
        """
        try:
            logger.info(f"開始計算對沖量...")
            logger.info(f"  正股數量: {stock_quantity}股")
            logger.info(f"  股價: ${stock_price:.2f}")
            
            # 驗證輸入
            if not self._validate_inputs(stock_quantity, stock_price):
                raise ValueError("輸入參數無效")

            multiplier, multiplier_status = resolve_contract_multiplier(underlying_shares_per_contract)
            if multiplier_status != 'valid' or multiplier is None:
                raise ValueError(f"每張合約交割股數不可用: {multiplier_status}")
            
            if calculation_date is None:
                calculation_date = datetime.now().strftime('%Y-%m-%d')
            
            # 計算持倉市值
            portfolio_value = stock_quantity * stock_price
            
            logger.info(f"  持倉市值: ${portfolio_value:.2f}")
            
            # 計算對沖份數
            # 公式: 對沖份數 = 股數 / 每張合約實際交割股數
            hedge_contracts = int(stock_quantity / multiplier)
            
            # 計算覆蓋率
            # 覆蓋率按每張合約實際交割股數計算
            covered_shares = hedge_contracts * multiplier
            coverage_percentage = (covered_shares / stock_quantity) * 100
            
            logger.info(f"  計算結果:")
            logger.info(f"    對沖合約數: {hedge_contracts}張")
            logger.info(f"    覆蓋率: {coverage_percentage:.2f}%")
            
            result = HedgeQuantityResult(
                stock_quantity=stock_quantity,
                stock_price=stock_price,
                portfolio_value=portfolio_value,
                underlying_shares_per_contract=multiplier,
                hedge_contracts=hedge_contracts,
                coverage_percentage=coverage_percentage,
                calculation_date=calculation_date
            )
            
            logger.info(f"* 對沖量計算完成")
            return result
            
        except Exception as e:
            logger.error(f"x 對沖量計算失敗: {e}")
            raise
    
    def calculate_with_delta(
        self,
        stock_quantity: int,
        stock_price: float,
        option_delta: float,
        underlying_shares_per_contract: int = None,
        calculation_date: str = None
    ) -> HedgeQuantityResult:
        """
        計算對沖量（考慮 Delta 值）
        
        參數:
            stock_quantity: 正股數量 (股)
            stock_price: 股價 (美元)
            option_delta: 期權 Delta 值 (0-1 之間，絕對值)
            underlying_shares_per_contract: 已核實每張實際交割股數；不可用合約乘數代替
                - ATM Call/Put: Delta ≈ 0.5
                - ITM Call: Delta ≈ 0.7-0.9
                - OTM Call: Delta ≈ 0.1-0.3
                - Put 的 Delta 為負，但這裡使用絕對值
            calculation_date: 計算日期
        
        返回:
            HedgeQuantityResult: 完整計算結果
        
        公式:
            對沖份數 = 正股數量 / (期權合約乘數 × Delta)
        
        例子:
            - 1000 股, Delta = 1.0 → 需要 10 張合約
            - 1000 股, Delta = 0.5 → 需要 20 張合約 (ATM 期權)
            - 1000 股, Delta = 0.25 → 需要 40 張合約 (OTM 期權)
        """
        try:
            logger.info(f"開始計算對沖量（含 Delta）...")
            logger.info(f"  正股數量: {stock_quantity}股")
            logger.info(f"  股價: ${stock_price:.2f}")
            logger.info(f"  期權 Delta: {option_delta:.4f}")
            
            # 驗證輸入
            if not self._validate_inputs(stock_quantity, stock_price):
                raise ValueError("輸入參數無效")

            multiplier, multiplier_status = resolve_contract_multiplier(underlying_shares_per_contract)
            if multiplier_status != 'valid' or multiplier is None:
                raise ValueError(f"每張合約交割股數不可用: {multiplier_status}")
            
            # 驗證 Delta
            if not isinstance(option_delta, (int, float)):
                raise ValueError(f"Delta 必須是數字: {option_delta}")
            
            # 檢查 Delta 是否過小或為零（深度 OTM 期權）
            # 使用 0.01 (1%) 作為閾值，低於此值的 delta 被視為過小
            if abs(option_delta) < 0.01:
                raise ValueError(
                    f"Delta 值過小或為零 ({option_delta:.6f})，無法計算對沖量。"
                    f"深度 OTM 期權不適合用於對沖計算。"
                )
            
            if abs(option_delta) <= 0 or abs(option_delta) > 1:
                raise ValueError(f"Delta 絕對值必須在 0-1 之間: {option_delta}")
            option_delta = abs(option_delta)
            
            if calculation_date is None:
                calculation_date = datetime.now().strftime('%Y-%m-%d')
            
            # 計算持倉市值
            portfolio_value = stock_quantity * stock_price
            
            # 考慮 Delta 的對沖份數計算
            # 公式: 對沖份數 = 股數 / (實際交割股數 × Delta)
            hedge_contracts = int(stock_quantity / (multiplier * option_delta))
            
            # 實際對沖的等效股數
            equivalent_shares = hedge_contracts * multiplier * option_delta
            
            # 覆蓋率（基於等效股數）
            coverage_percentage = (equivalent_shares / stock_quantity) * 100
            
            logger.info(f"  計算結果:")
            logger.info(f"    持倉市值: ${portfolio_value:.2f}")
            logger.info(f"    對沖合約數: {hedge_contracts}張")
            logger.info(f"    等效對沖股數: {equivalent_shares:.0f}股")
            logger.info(f"    覆蓋率: {coverage_percentage:.2f}%")
            
            result = HedgeQuantityResult(
                stock_quantity=stock_quantity,
                stock_price=stock_price,
                portfolio_value=portfolio_value,
                underlying_shares_per_contract=multiplier,
                hedge_contracts=hedge_contracts,
                coverage_percentage=coverage_percentage,
                calculation_date=calculation_date
            )
            
            logger.info(f"* 對沖量計算完成（含 Delta）")
            return result
            
        except Exception as e:
            logger.error(f"x 對沖量計算失敗（含 Delta）: {e}")
            raise
    
    @staticmethod
    def _validate_inputs(stock_quantity: int, stock_price: float) -> bool:
        """驗證輸入參數"""
        logger.info("驗證輸入參數...")
        
        if not isinstance(stock_quantity, int):
            logger.error(f"x 正股數量必須是整數")
            return False
        
        if stock_quantity <= 0:
            logger.error(f"x 正股數量必須大於0")
            return False
        
        if not isinstance(stock_price, (int, float)):
            logger.error(f"x 股價必須是數字")
            return False
        
        if stock_price <= 0:
            logger.error(f"x 股價必須大於0")
            return False
        
        logger.info("* 輸入參數驗證通過")
        return True


# 使用示例
if __name__ == "__main__":
    import logging
    logging.basicConfig(level=logging.INFO)
    
    calculator = HedgeQuantityCalculator()
    
    print("\n" + "=" * 70)
    print("模塊6: 對沖量計算")
    print("=" * 70)
    
    # 例子1: 1000股，股價$100
    print("\n【例子1】1000股，股價$100")
    print("-" * 70)
    
    result1 = calculator.calculate(
        stock_quantity=1000,
        stock_price=100.0,
        underlying_shares_per_contract=100,
    )
    
    print(f"\n計算結果:")
    print(f"  正股數量: {result1.stock_quantity}股")
    print(f"  股價: ${result1.stock_price:.2f}")
    print(f"  持倉市值: ${result1.portfolio_value:.2f}")
    print(f"  對沖合約數: {result1.hedge_contracts}張")
    print(f"  覆蓋率: {result1.coverage_percentage:.2f}%")
    
    # 例子2: 5000股，股價$50
    print("\n【例子2】5000股，股價$50")
    print("-" * 70)
    
    result2 = calculator.calculate(
        stock_quantity=5000,
        stock_price=50.0
    )
    
    print(f"\n計算結果:")
    print(f"  正股數量: {result2.stock_quantity}股")
    print(f"  對沖合約數: {result2.hedge_contracts}張")
    print(f"  覆蓋率: {result2.coverage_percentage:.2f}%")
    
    print("\n" + "=" * 70)
    print("注: 對沖是用期權來保護正股的風險 (書籍理論)")
    print("=" * 70)
