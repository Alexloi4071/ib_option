"""
交易日計算工具
"""

import logging
from datetime import datetime
from typing import Union

import pandas_market_calendars as mcal

logger = logging.getLogger(__name__)


class TradingDaysCalculator:
    """使用交易所行事曆計算交易日數量"""

    def __init__(self, exchange: str = 'NYSE'):
        self.exchange = exchange
        try:
            self.calendar = mcal.get_calendar(exchange)
            logger.info("✓ 交易日曆已載入: %s", exchange)
        except Exception as exc:
            logger.error("✗ 無法載入交易日曆 (%s): %s", exchange, exc)
            raise

    def calculate_trading_days(
        self,
        start_date: Union[str, datetime],
        end_date: Union[str, datetime]
    ) -> int:
        """
        計算兩日期之間的交易日天數（雙端皆包含：包含起始日和結束日；
        若需 start-exclusive 口徑，請使用 utils.options_calendar.trading_days_between）。
        若計算失敗，回退為日曆日差。
        """
        try:
            start_str = self._to_datestr(start_date)
            end_str = self._to_datestr(end_date)
            schedule = self.calendar.schedule(
                start_date=start_str,
                end_date=end_str
            )
            trading_days = len(schedule)
            logger.debug(
                "計算交易日: %s → %s = %d 天",
                start_str,
                end_str,
                trading_days
            )
            return trading_days
        except Exception as exc:
            logger.warning(
                "⚠ 無法計算交易日，改用日曆日估算交易日: %s", exc
            )
            start_dt = self._to_datetime(start_date)
            end_dt = self._to_datetime(end_date)
            calendar_days = max(0, (end_dt.date() - start_dt.date()).days)
            # 使用 5/7 比例估算交易日（排除週末）
            # 這比直接使用日曆日更準確
            estimated_trading_days = int(calendar_days * 5 / 7)
            logger.debug(
                "日曆日 %d 天 → 估算交易日 %d 天 (5/7 比例)",
                calendar_days,
                estimated_trading_days
            )
            return estimated_trading_days

    @staticmethod
    def _to_datestr(value: Union[str, datetime]) -> str:
        if isinstance(value, datetime):
            if value.tzinfo is not None:
                from zoneinfo import ZoneInfo
                value = value.astimezone(ZoneInfo("America/New_York"))
            return value.strftime('%Y-%m-%d')
        return str(value)

    @staticmethod
    def _to_datetime(value: Union[str, datetime]) -> datetime:
        if isinstance(value, datetime):
            if value.tzinfo is not None:
                from zoneinfo import ZoneInfo
                return value.astimezone(ZoneInfo("America/New_York"))
            return value
        return datetime.strptime(str(value), '%Y-%m-%d')


def is_third_friday(date: Union[str, datetime]) -> bool:
    """
    檢查日期是否為該月的標準月度期權到期日（第三個星期五，含耶穌受難日順延至週四處理，H-23）。
    
    參數:
        date: 日期字符串 (YYYY-MM-DD / YYYYMMDD) 或 datetime 對象
    
    返回:
        bool: True 表示是標準月度到期日
    """
    if isinstance(date, str):
        try:
            dt = datetime.strptime(date, '%Y-%m-%d')
        except ValueError:
            try:
                dt = datetime.strptime(date, '%Y%m%d')
            except ValueError:
                return False
    else:
        dt = date
        if isinstance(dt, datetime) and dt.tzinfo is not None:
            from zoneinfo import ZoneInfo
            dt = dt.astimezone(ZoneInfo("America/New_York"))

    target_date = dt.date() if isinstance(dt, datetime) else dt
    # H-06: Always check NYSE holiday calendar first so Good Friday (closed market) returns False
    # while Thursday-before-Good-Friday monthly OPEX returns True!
    if (target_date.weekday() == 4 and 15 <= target_date.day <= 21) or (
        target_date.weekday() == 3 and 14 <= target_date.day <= 20
    ):
        try:
            from utils.options_calendar import next_standard_monthly_expiration
            expected = next_standard_monthly_expiration(
                reference_date=target_date.replace(day=1)
            )
            return expected == target_date.isoformat()
        except Exception:
            return target_date.weekday() == 4 and 15 <= target_date.day <= 21
    return False


def filter_monthly_expirations(expirations: list) -> list:
    """
    過濾到期日列表，只保留標準月度期權到期日（每月第三個星期五）
    
    參數:
        expirations: 到期日列表 (日期字符串或日期對象)
    
    返回:
        list: 過濾後的到期日列表
    """
    return [exp for exp in expirations if is_third_friday(exp)]

