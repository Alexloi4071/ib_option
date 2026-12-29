"""
Module 28: 資金倉位計算器
根據總資金計算期權倉位大小和風險控制

功能：
1. 根據總資金計算單筆最大投入
2. 計算可買期權張數
3. 最大虧損金額計算
4. 風險比例建議
5. 多幣種支持 (HKD/USD)
"""

import logging
import math
from decimal import Decimal, ROUND_CEILING
from typing import Dict, Any, Optional, List
from datetime import datetime

from utils.option_contract_terms import resolve_contract_multiplier

logger = logging.getLogger(__name__)


class PositionCalculator:
    """資金倉位計算器"""
    
    # 風險管理參數
    DEFAULT_RISK_PARAMS = {
        'max_single_trade_pct': 10,      # 單筆最大投入比例 (%)
        'recommended_trade_pct': 5,       # 建議單筆投入比例 (%)
        'max_total_option_pct': 30,       # 期權總倉位最大比例 (%)
        'stop_loss_pct': 50,              # 止損比例 (%)
    }
    
    def __init__(
        self,
        total_capital: Optional[float] = None,
        currency: Optional[str] = None,
        *,
        exchange_rate_to_usd: Optional[float] = None,
    ):
        """
        初始化計算器
        
        Args:
            total_capital: 已核實的總資金
            currency: 總資金幣別
            exchange_rate_to_usd: 已核實的每單位本幣美元匯率
        """
        self.total_capital = self._positive_amount(total_capital)
        self.currency = currency.strip().upper() if isinstance(currency, str) and currency.strip() else None
        self.exchange_rate_to_usd = self._positive_amount(exchange_rate_to_usd)
        self.capital_usd = self._convert_to_usd(self.total_capital, self.currency)
        self.analysis_date = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    def _convert_to_usd(self, amount: Optional[float], currency: Optional[str]) -> Optional[float]:
        """Convert verified account capital to USD without assuming an FX rate."""
        if amount is None or currency is None:
            return None
        if currency == 'USD':
            return amount
        if self.exchange_rate_to_usd is None:
            return None
        return amount * self.exchange_rate_to_usd
    
    def _convert_from_usd(self, amount_usd: Optional[float]) -> Optional[float]:
        """Convert USD amounts only when the account-currency basis is known."""
        if amount_usd is None or self.currency is None:
            return None
        if self.currency == 'USD':
            return amount_usd
        if self.exchange_rate_to_usd is None:
            return None
        return amount_usd / self.exchange_rate_to_usd

    def _sizing_unavailable_reason(self) -> Optional[str]:
        if self.total_capital is None:
            return 'sizing_capital_unavailable'
        if self.currency is None:
            return 'sizing_currency_unavailable'
        if self.capital_usd is None:
            return 'sizing_fx_rate_unavailable'
        return None
    
    def calculate_position(
        self,
        option_premium: float,
        risk_level: str = 'moderate',  # conservative, moderate, aggressive
        strategy_type: str = 'long',
        *,
        strike_price: Optional[float] = None,
        margin_per_contract: Optional[float] = None,
        max_loss_per_contract: Optional[float] = None,
        contract_multiplier: Optional[int] = None,
        position_basis: Optional[str] = None,
        commission_per_contract: float = 0.0,
        available_buying_power: Optional[float] = None,
    ) -> Dict[str, Any]:
        """
        計算建議倉位
        
        Args:
            option_premium: 期權權利金（每股，USD）
            risk_level: 風險偏好
            strategy_type: 策略類型，例如 long_call、short_put
            strike_price: 行使價（USD）
            margin_per_contract: 已提供的每張保證金或所需資金（USD）
            max_loss_per_contract: 已提供的每張最大虧損（USD）
            contract_multiplier: 每張合約乘數
            position_basis: 已核實的持倉結構，例如 covered_stock_plus_call
        
        Returns:
            Dict: 倉位計算結果
        """
        try:
            unavailable_reason = self._sizing_unavailable_reason()
            if unavailable_reason:
                return {'status': 'unavailable', 'reason': unavailable_reason}

            # 根據風險偏好設定參數
            risk_params = self._get_risk_params(risk_level)
            
            # 計算單筆最大投入（USD）
            max_single_trade_usd = self.capital_usd * (risk_params['max_single_trade_pct'] / 100)
            recommended_trade_usd = self.capital_usd * (risk_params['recommended_trade_pct'] / 100)
            bp_insufficient = False
            if available_buying_power is not None:
                if isinstance(available_buying_power, bool):
                    return {'status': 'unavailable', 'reason': 'invalid_available_buying_power'}
                try:
                    bp_val = float(available_buying_power)
                except (TypeError, ValueError, OverflowError):
                    return {'status': 'unavailable', 'reason': 'invalid_available_buying_power'}
                if not math.isfinite(bp_val):
                    return {'status': 'unavailable', 'reason': 'invalid_available_buying_power'}
                if bp_val <= 0:
                    max_single_trade_usd = 0.0
                    recommended_trade_usd = 0.0
                    bp_insufficient = True
                else:
                    max_single_trade_usd = min(max_single_trade_usd, bp_val)
                    recommended_trade_usd = min(recommended_trade_usd, bp_val)
            comm_per_contract = 0.0
            if commission_per_contract is not None and not isinstance(commission_per_contract, bool):
                try:
                    c_val = float(commission_per_contract)
                    if math.isfinite(c_val) and c_val > 0:
                        comm_per_contract = c_val
                except (TypeError, ValueError):
                    pass

            strategy_norm = str(strategy_type or '').strip().lower().replace(' ', '_')
            is_long = strategy_norm.startswith('long')
            multiplier, multiplier_status = resolve_contract_multiplier(contract_multiplier)
            if multiplier is None:
                return {'status': 'unavailable', 'reason': f'contract_multiplier_{multiplier_status}'}
            premium = self._positive_amount(option_premium)
            if premium is None:
                return {'status': 'unavailable', 'reason': 'option_premium_unavailable'}
            premium_per_contract = premium * multiplier
            if not math.isfinite(premium_per_contract) or premium_per_contract <= 0:
                return {
                    'status': 'error',
                    'reason': '期權權利金無效'
                }

            reason = None
            stop_fraction = risk_params['stop_loss_pct'] / 100
            if is_long:
                contract_cost = contract_loss = premium_per_contract + comm_per_contract
                loss_status = 'known'
                max_contracts = int(max_single_trade_usd / contract_cost)
                recommended_contracts = int(recommended_trade_usd / contract_cost)
                stop_loss_price = round(premium * (1 - stop_fraction), 2)
                if premium >= 0.01 and stop_loss_price <= 0.0:
                    stop_loss_price = 0.01
                if bp_insufficient:
                    reason = 'insufficient_buying_power'
                elif recommended_contracts == 0:
                    reason = 'insufficient_budget'
            else:
                if self._positive_amount(self.capital_usd) is None:
                    return {'status': 'error', 'reason': 'invalid_sizing_capital'}
                contract_cost, contract_loss, loss_status = self._short_risk_terms(
                    strategy_norm, premium, multiplier, strike_price,
                    margin_per_contract, max_loss_per_contract, position_basis,
                )
                if contract_cost is not None:
                    contract_cost += comm_per_contract
                if contract_loss is not None:
                    contract_loss += comm_per_contract
                if contract_cost is None:
                    reason = (
                        'naked_short_call_unlimited_risk'
                        if loss_status == 'unlimited'
                        else 'short_sizing_requires_margin_or_max_loss'
                    )
                    max_contracts = recommended_contracts = 0
                elif bp_insufficient:
                    reason = 'insufficient_buying_power'
                    max_contracts = recommended_contracts = 0
                else:
                    max_contracts = int(max_single_trade_usd / contract_cost)
                    recommended_contracts = int(recommended_trade_usd / contract_cost)
                    if recommended_contracts == 0:
                        reason = 'insufficient_budget'
                stop_loss_price = round(premium * (1 + stop_fraction), 2)
                if stop_loss_price <= premium:
                    # Cent rounding must still put the short stop above entry.
                    stop = Decimal(str(premium)) * (1 + Decimal(str(stop_fraction)))
                    stop_loss_price = float(stop.quantize(Decimal('0.01'), rounding=ROUND_CEILING))
                loss_at_stop = stop_loss_price - premium

            actual_cost = recommended_contracts * (contract_cost or 0.0)
            max_loss = recommended_contracts * contract_loss if contract_loss is not None else None
            max_loss_pct = max_loss / self.capital_usd * 100 if max_loss is not None else None
            stop_loss_amount = (
                actual_cost * stop_fraction
                if is_long else recommended_contracts * multiplier * loss_at_stop
            )

            result = {
                'status': 'skipped' if reason else 'success',
                'analysis_date': self.analysis_date,
                'capital_info': {
                    'total_capital': self.total_capital,
                    'currency': self.currency,
                    'total_capital_usd': round(self.capital_usd, 2),
                },
                'risk_level': risk_level,
                'risk_params': risk_params,
                'option_info': {
                    'premium_per_share': premium,
                    'contract_size': multiplier,
                    'cost_per_contract': round(contract_cost, 2) if contract_cost is not None else None,
                    'sizing_basis': 'premium_debit' if is_long else 'margin_or_max_loss',
                },
                'position_recommendation': {
                    'recommended_contracts': recommended_contracts,
                    'max_contracts': max_contracts,
                    'actual_investment_usd': round(actual_cost, 2),
                    'actual_investment_local': (
                        round(self._convert_from_usd(actual_cost), 2)
                        if self._convert_from_usd(actual_cost) is not None else None
                    ),
                    'investment_pct': round(actual_cost / self.capital_usd * 100, 2),
                },
                'risk_analysis': {
                    'strategy_type': strategy_type,
                    'max_loss_usd': round(max_loss, 2) if max_loss is not None else None,
                    'max_loss_local': (
                        round(self._convert_from_usd(max_loss), 2)
                        if self._convert_from_usd(max_loss) is not None else None
                    ),
                    'max_loss_pct': round(max_loss_pct, 2) if max_loss_pct is not None else None,
                    'risk_rating': self._rate_risk(max_loss_pct) if max_loss_pct is not None else loss_status,
                },
                'stop_loss': {
                    'suggested_stop_loss_pct': risk_params['stop_loss_pct'],
                    'stop_loss_price': stop_loss_price,
                    'stop_loss_amount_usd': round(stop_loss_amount, 2),
                },
                'warnings': self._generate_warnings(max_loss_pct, recommended_contracts, contract_cost)
                if reason is None else [],
            }
            if not is_long:
                result['risk_analysis']['max_loss_status'] = loss_status
                result['risk_analysis']['max_loss_per_contract'] = contract_loss
                result['risk_analysis']['position_basis'] = position_basis or 'single_option'
                result['option_info']['credit_per_contract'] = round(premium_per_contract, 2)
            if reason:
                result['reason'] = reason
            return result
            
        except Exception as e:
            logger.error(f"倉位計算錯誤: {e}")
            return {
                'status': 'error',
                'reason': str(e)
            }
    
    @staticmethod
    def _positive_amount(value: Any) -> Optional[float]:
        if isinstance(value, bool):
            return None
        try:
            amount = float(value)
        except (TypeError, ValueError, OverflowError):
            return None
        return amount if math.isfinite(amount) and amount > 0 else None

    @classmethod
    def _short_risk_terms(
        cls, strategy, premium, multiplier, strike_price,
        margin_per_contract, max_loss_per_contract, position_basis,
    ) -> tuple[Optional[float], Optional[float], str]:
        strike = cls._positive_amount(strike_price)
        margin = cls._positive_amount(margin_per_contract)
        supplied_loss = cls._positive_amount(max_loss_per_contract)
        contract_loss = supplied_loss
        strat_norm = str(strategy or '').strip().lower().replace(' ', '_')
        unlimited = strat_norm == 'short_call' and position_basis != 'covered_stock_plus_call'
        if unlimited:
            return None, None, 'unlimited'
        elif strat_norm == 'short_put':
            contract_loss = max(0.0, (strike - premium) * multiplier) if strike is not None else None
        loss_status = 'known' if contract_loss is not None else 'unknown'
        if strike is None:
            return None, contract_loss, loss_status
        # Cash-secured put can size from verified (strike - premium) * multiplier even without separate margin input.
        if strat_norm == 'short_put' and contract_loss is not None and contract_loss > 0:
            return max(margin or 0.0, supplied_loss or 0.0, contract_loss), contract_loss, loss_status
        if margin is None and supplied_loss is None:
            return None, contract_loss, loss_status
        return max(margin or 0, supplied_loss or 0, contract_loss or 0), contract_loss, loss_status

    def _get_risk_params(self, risk_level: str) -> Dict[str, float]:
        """根據風險偏好獲取參數"""
        if risk_level == 'conservative':
            return {
                'max_single_trade_pct': 5,
                'recommended_trade_pct': 3,
                'max_total_option_pct': 15,
                'stop_loss_pct': 30,
            }
        elif risk_level == 'aggressive':
            return {
                'max_single_trade_pct': 15,
                'recommended_trade_pct': 10,
                'max_total_option_pct': 50,
                'stop_loss_pct': 70,
            }
        else:  # moderate
            return {
                'max_single_trade_pct': 10,
                'recommended_trade_pct': 5,
                'max_total_option_pct': 30,
                'stop_loss_pct': 50,
            }
    
    def _rate_risk(self, max_loss_pct: float) -> str:
        """評估風險等級"""
        if max_loss_pct <= 3:
            return "🟢 低風險"
        elif max_loss_pct <= 5:
            return "🟡 中等風險"
        elif max_loss_pct <= 10:
            return "🟠 較高風險"
        else:
            return "🔴 高風險"
    
    def _generate_warnings(
        self,
        max_loss_pct: Optional[float],
        contracts: int,
        contract_cost: Optional[float]
    ) -> List[str]:
        """生成風險警告"""
        warnings = []
        
        if max_loss_pct is not None and max_loss_pct > 10:
            warnings.append(f"⚠️ 最大虧損 {max_loss_pct:.1f}% 超過 10%，建議減少倉位")
        
        if contracts >= 5:
            warnings.append(f"⚠️ 建議張數 {contracts} 張較多，注意分散風險")
        
        if contract_cost is not None and contract_cost > self.capital_usd * 0.1:
            warnings.append("⚠️ 單張合約成本較高，注意資金管理")
        
        if self.capital_usd < 5000:
            warnings.append("💡 資金規模較小，需按完整合約成本核對可負擔張數")
        
        return warnings

    
    def calculate_multiple_positions(
        self,
        options: List[Dict[str, Any]],
        risk_level: str = 'moderate'
    ) -> Dict[str, Any]:
        """
        計算多個期權的倉位分配
        
        Args:
            options: 期權列表 [{'ticker': 'ORCL', 'premium': 5.45, 'strategy': 'long_call'}, ...]
                短倉亦須提供 strike_price、margin_per_contract 或 max_loss_per_contract。
            risk_level: 風險偏好
        """
        try:
            unavailable_reason = self._sizing_unavailable_reason()
            if unavailable_reason:
                return {'status': 'unavailable', 'reason': unavailable_reason}

            risk_params = self._get_risk_params(risk_level)
            max_total_pct = risk_params['max_total_option_pct']
            
            # 計算總期權預算
            total_option_budget_usd = self.capital_usd * (max_total_pct / 100)
            
            results = {
                'status': 'success',
                'analysis_date': self.analysis_date,
                'capital_info': {
                    'total_capital': self.total_capital,
                    'currency': self.currency,
                    'total_capital_usd': round(self.capital_usd, 2),
                    'option_budget_usd': round(total_option_budget_usd, 2),
                    'option_budget_local': round(self._convert_from_usd(total_option_budget_usd), 2),
                    'option_budget_pct': max_total_pct,
                },
                'positions': [],
                'summary': {
                    'total_positions': 0,
                    'total_investment_usd': 0,
                    'total_max_loss_usd': 0,
                    'remaining_budget_usd': total_option_budget_usd,
                }
            }
            
            remaining_budget = total_option_budget_usd
            
            for opt in options:
                premium = self._positive_amount(opt.get('premium'))
                strategy = opt.get('strategy', 'long')
                ticker = opt.get('ticker', 'N/A')
                
                if premium is None:
                    continue
                
                # 計算該期權可分配的張數
                # 每個期權最多用總預算的 1/3，且不超過風險偏好單筆上限 max_single_trade_pct
                max_single_usd = self.capital_usd * (risk_params['max_single_trade_pct'] / 100.0)
                single_option_budget = min(remaining_budget, total_option_budget_usd / 3.0, max_single_usd)
                strategy_norm = str(strategy or '').strip().lower().replace(' ', '_')
                is_long = strategy_norm.startswith('long')
                reason = None
                multiplier, multiplier_status = resolve_contract_multiplier(
                    opt.get('contract_multiplier')
                )
                if multiplier is None:
                    contract_cost = contract_loss = None
                    contracts = None
                    actual_cost = 0.0
                    max_loss = None
                    loss_status = 'unknown'
                    reason = f'contract_multiplier_{multiplier_status}'
                elif is_long:
                    contract_cost = premium * multiplier
                    if not math.isfinite(contract_cost) or contract_cost <= 0:
                        contracts = None
                        actual_cost = 0.0
                        max_loss = None
                        loss_status = 'unknown'
                        reason = 'contract_cost_unavailable'
                    else:
                        contracts = int(single_option_budget / contract_cost)
                        actual_cost = contracts * contract_cost
                        max_loss = actual_cost
                        loss_status = 'known'
                        if contracts == 0:
                            reason = 'insufficient_budget'
                else:
                    contract_cost, contract_loss, loss_status = self._short_risk_terms(
                        strategy, premium, multiplier, opt.get('strike_price', opt.get('strike')),
                        opt.get('margin_per_contract'), opt.get('max_loss_per_contract'),
                        opt.get('position_basis'),
                    )
                    if contract_cost is None:
                        contracts = 0
                        reason = 'short_sizing_requires_margin_or_max_loss'
                    else:
                        contracts = int(single_option_budget / contract_cost)
                        if contracts == 0:
                            reason = 'insufficient_budget'
                    actual_cost = contracts * contract_cost if contract_cost is not None else 0.0
                    max_loss = contracts * contract_loss if contract_loss is not None else None
                
                position = {
                    'ticker': ticker,
                    'strategy': strategy,
                    'premium': premium,
                    'contracts': contracts,
                    'investment_usd': round(actual_cost, 2),
                    'max_loss_usd': round(max_loss, 2) if max_loss is not None else None,
                    'pct_of_capital': round((actual_cost / self.capital_usd) * 100, 2),
                    'status': 'unavailable' if contracts is None else 'skipped' if reason else 'success',
                }
                if reason:
                    position['reason'] = reason
                if not is_long:
                    position['max_loss_status'] = loss_status
                results['positions'].append(position)
                if contracts is None or contracts == 0:
                    continue

                summary = results['summary']
                summary['total_positions'] += 1
                summary['total_investment_usd'] += actual_cost
                if max_loss is None:
                    summary['total_max_loss_usd'] = None
                    if summary.get('total_max_loss_status') != 'unlimited':
                        summary['total_max_loss_status'] = loss_status
                elif summary['total_max_loss_usd'] is not None:
                    summary['total_max_loss_usd'] += max_loss
                remaining_budget = max(0.0, remaining_budget - actual_cost)
            
            results['summary']['total_investment_usd'] = round(results['summary']['total_investment_usd'], 2)
            if results['summary']['total_max_loss_usd'] is not None:
                results['summary']['total_max_loss_usd'] = round(results['summary']['total_max_loss_usd'], 2)
            results['summary']['remaining_budget_usd'] = round(remaining_budget, 2)
            results['summary']['total_investment_pct'] = round(
                (results['summary']['total_investment_usd'] / self.capital_usd) * 100, 2
            )
            
            return results
            
        except Exception as e:
            logger.error(f"多倉位計算錯誤: {e}")
            return {
                'status': 'error',
                'reason': str(e)
            }
    
    def get_position_summary(self) -> Dict[str, Any]:
        """獲取資金概況"""
        unavailable_reason = self._sizing_unavailable_reason()
        if unavailable_reason:
            return {
                'status': 'unavailable',
                'reason': unavailable_reason,
                'total_capital': self.total_capital,
                'currency': self.currency,
                'total_capital_usd': None,
                'exchange_rate': self.exchange_rate_to_usd,
                'recommendations': [],
            }
        return {
            'status': 'available',
            'total_capital': self.total_capital,
            'currency': self.currency,
            'total_capital_usd': round(self.capital_usd, 2),
            'exchange_rate': 1.0 if self.currency == 'USD' else self.exchange_rate_to_usd,
            'risk_budgets': {
                'conservative': {
                    'single_trade_usd': round(self.capital_usd * 0.03, 2),
                    'single_trade_local': round(self._convert_from_usd(self.capital_usd * 0.03), 2),
                    'total_option_usd': round(self.capital_usd * 0.15, 2),
                },
                'moderate': {
                    'single_trade_usd': round(self.capital_usd * 0.05, 2),
                    'single_trade_local': round(self._convert_from_usd(self.capital_usd * 0.05), 2),
                    'total_option_usd': round(self.capital_usd * 0.30, 2),
                },
                'aggressive': {
                    'single_trade_usd': round(self.capital_usd * 0.10, 2),
                    'single_trade_local': round(self._convert_from_usd(self.capital_usd * 0.10), 2),
                    'total_option_usd': round(self.capital_usd * 0.50, 2),
                },
            },
            'recommendations': self._generate_capital_recommendations()
        }
    
    def _generate_capital_recommendations(self) -> List[str]:
        """生成資金管理建議"""
        recommendations = []
        
        if self.capital_usd < 5000:
            recommendations.append("💡 資金規模較小，需按完整合約成本核對可負擔張數")
            recommendations.append("💡 優先選擇低價股期權（股價 < $50）")
        elif self.capital_usd < 15000:
            recommendations.append("💡 資金 $5,000-$15,000：可同時持有 2-3 個期權倉位")
            recommendations.append("💡 單筆投入建議 $500-$1,500")
        elif self.capital_usd < 50000:
            recommendations.append("💡 資金 $15,000-$50,000：可考慮多元化策略")
            recommendations.append("💡 可開始嘗試 Short Put 接貨策略")
        else:
            recommendations.append("💡 資金 > $50,000：可執行完整的期權策略組合")
            recommendations.append("💡 建議分散到 5-10 個不同標的")
        
        recommendations.append(f"📊 當前資金: {self.currency} {self.total_capital:,.0f} (≈ USD {self.capital_usd:,.0f})")
        
        return recommendations

    @staticmethod
    def translate_underlying_tp_sl_to_option_premium(
        *,
        strike: float,
        option_type: str,
        strategy_type: str,
        entry_premium: float,
        remaining_days_at_exit: float,
        implied_volatility: float,
        underlying_target_price: Optional[float] = None,
        underlying_stop_price: Optional[float] = None,
        risk_free_rate: float = 0.0,
        dividend_yield: float = 0.0,
        iv_shift_decimal: float = 0.0,
        exit_slippage_pct: float = 0.0,
        contract_multiplier: Optional[int] = 100,
        use_american: bool = False,
        american_steps: int = 100,
    ) -> Dict[str, Any]:
        """Translate underlying TP/SL levels + holding time + IV shift into option premiums."""
        opt = {"c": "call", "call": "call", "p": "put", "put": "put"}.get(str(option_type or "").strip().lower())
        strat = str(strategy_type or "").strip().lower()
        if opt is None or strat not in {"long_call", "long_put", "short_call", "short_put"}:
            return {"status": "unavailable", "reason": "invalid_option_or_strategy_type"}
        strike_v = PositionCalculator._positive_amount(strike)
        entry_v = PositionCalculator._positive_amount(entry_premium)
        iv_v = PositionCalculator._positive_amount(implied_volatility)
        if strike_v is None or entry_v is None or iv_v is None:
            return {"status": "unavailable", "reason": "missing_positive_pricing_inputs"}
        try:
            rem_days = float(remaining_days_at_exit)
            iv_shift = float(iv_shift_decimal)
            exit_slip = max(0.0, min(0.5, float(exit_slippage_pct)))
            r_rate = float(risk_free_rate)
            q_yield = float(dividend_yield)
        except (TypeError, ValueError):
            return {"status": "unavailable", "reason": "invalid_numeric_scenario_inputs"}
        if not all(math.isfinite(x) for x in (rem_days, iv_shift, exit_slip, r_rate, q_yield)) or rem_days < 0:
            return {"status": "unavailable", "reason": "invalid_remaining_days_or_rates"}

        target_v = PositionCalculator._positive_amount(underlying_target_price)
        stop_v = PositionCalculator._positive_amount(underlying_stop_price)
        if target_v is None and stop_v is None:
            return {"status": "unavailable", "reason": "no_underlying_tp_or_sl_supplied"}

        multiplier, multiplier_status = resolve_contract_multiplier(contract_multiplier)
        has_mult = multiplier_status == "valid" and multiplier is not None
        t_years = rem_days / 365.0
        exit_sigma = max(0.0001, iv_v + iv_shift)
        is_long = strat.startswith("long")
        sign = 1.0 if is_long else -1.0

        def _price_at(spot_val: float) -> float:
            if t_years <= 0:
                return max(0.0, spot_val - strike_v) if opt == "call" else max(0.0, strike_v - spot_val)
            if use_american:
                from calculation_layer.american_option_pricer import AmericanOptionPricer
                pricer = AmericanOptionPricer()
                am_res = pricer.calculate_american_price(
                    stock_price=spot_val,
                    strike_price=strike_v,
                    risk_free_rate=r_rate,
                    time_to_expiration=t_years,
                    volatility=exit_sigma,
                    option_type=opt,
                    steps=max(20, int(american_steps)),
                    dividend_yield=q_yield,
                )
                return max(0.0, float(am_res.american_price))
            from calculation_layer.module15_black_scholes import BlackScholesCalculator
            bs = BlackScholesCalculator()
            return max(
                0.0,
                float(
                    bs.calculate_option_price(
                        stock_price=spot_val,
                        strike_price=strike_v,
                        time_to_expiration=t_years,
                        risk_free_rate=r_rate,
                        volatility=exit_sigma,
                        option_type=opt,
                        dividend_yield=q_yield,
                        log_validation_warnings=False,
                    ).option_price
                ),
            )

        def _scenario(label: str, spot_val: Optional[float]) -> Optional[Dict[str, Any]]:
            if spot_val is None:
                return None
            est_prem = _price_at(spot_val)
            # Long exits sell (receive less with slippage); short exits buy back (pay more with slippage).
            exec_exit_prem = max(0.0, est_prem * (1.0 - exit_slip)) if is_long else est_prem * (1.0 + exit_slip)
            pnl_per_share = sign * (exec_exit_prem - entry_v)
            return {
                "scenario": label,
                "underlying_price": round(spot_val, 4),
                "estimated_option_premium": round(est_prem, 4),
                "exit_premium_after_slippage": round(exec_exit_prem, 4),
                "pnl_per_share": round(pnl_per_share, 4),
                "pnl_per_contract": round(pnl_per_share * multiplier, 2) if has_mult else None,
                "return_pct_on_entry_premium": round(pnl_per_share / entry_v * 100.0, 2),
            }

        return {
            "status": "available",
            "pricing_model": "american_crr" if (use_american and t_years > 0) else ("expiry_intrinsic" if t_years <= 0 else "black_scholes"),
            "strategy_type": strat,
            "option_type": opt,
            "strike": strike_v,
            "entry_premium": entry_v,
            "remaining_days_at_exit": rem_days,
            "exit_volatility_decimal": round(exit_sigma, 6),
            "iv_shift_decimal": round(iv_shift, 6),
            "contract_multiplier": multiplier if has_mult else None,
            "take_profit": _scenario("take_profit", target_v),
            "stop_loss": _scenario("stop_loss", stop_v),
        }
