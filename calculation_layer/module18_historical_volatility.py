"""
Module 18: Historical volatility and IV/HV analytics.

This module keeps the original public API used by the project while extending the
historical-volatility calculation with multiple realized-volatility estimators.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)
_ET_TZ = ZoneInfo("America/New_York")


ESTIMATOR_ORDER = [
    "close_to_close",
    "parkinson",
    "garman_klass",
    "rogers_satchell",
    "yang_zhang",
]


@dataclass
class HVResult:
    historical_volatility: float
    window_days: int
    data_points: int
    start_date: str
    end_date: str
    mean_return: float
    std_return: float
    calculation_date: str
    primary_estimator: str = "close_to_close"
    input_type: str = "close_only"
    realized_volatility_estimators: Dict[str, float] = field(default_factory=dict)
    estimator_notes: Dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> Dict:
        estimator_payload: Dict[str, Dict[str, float]] = {}

        for estimator_name, estimator_value in self.realized_volatility_estimators.items():
            estimator_payload[estimator_name] = {
                "historical_volatility": round(float(estimator_value), 6),
                "historical_volatility_percent": round(float(estimator_value) * 100, 2),
            }

        estimator_payload[self.primary_estimator] = {
            "historical_volatility": round(float(self.historical_volatility), 6),
            "historical_volatility_percent": round(float(self.historical_volatility) * 100, 2),
        }

        available_estimators = [
            estimator_name
            for estimator_name in ESTIMATOR_ORDER
            if estimator_name in estimator_payload
        ]
        unavailable_estimators = [
            estimator_name
            for estimator_name in ESTIMATOR_ORDER
            if estimator_name not in estimator_payload
        ]

        payload = {
            "historical_volatility": round(float(self.historical_volatility), 6),
            "historical_volatility_percent": round(float(self.historical_volatility) * 100, 2),
            "window_days": self.window_days,
            "data_points": self.data_points,
            "start_date": self.start_date,
            "end_date": self.end_date,
            "mean_return": round(float(self.mean_return), 8),
            "std_return": round(float(self.std_return), 8),
            "calculation_date": self.calculation_date,
            "primary_estimator": self.primary_estimator,
            "input_type": self.input_type,
            "realized_volatility_estimators": estimator_payload,
            "available_estimators": available_estimators,
            "unavailable_estimators": unavailable_estimators,
        }
        if self.estimator_notes:
            payload["estimator_notes"] = dict(self.estimator_notes)
        return payload


@dataclass
class IVHVRatioResult:
    implied_volatility: float
    historical_volatility: float
    iv_hv_ratio: float
    assessment: str
    recommendation: str
    calculation_date: str

    def to_dict(self) -> Dict:
        return {
            "implied_volatility": round(float(self.implied_volatility), 6),
            "implied_volatility_percent": round(float(self.implied_volatility) * 100, 2),
            "historical_volatility": round(float(self.historical_volatility), 6),
            "historical_volatility_percent": round(float(self.historical_volatility) * 100, 2),
            "iv_hv_ratio": round(float(self.iv_hv_ratio), 4),
            "assessment": self.assessment,
            "recommendation": self.recommendation,
            "calculation_date": self.calculation_date,
        }


class HistoricalVolatilityCalculator:
    COMMON_WINDOWS = {
        "10d": 10,
        "20d": 20,
        "30d": 30,
        "60d": 60,
        "90d": 90,
    }

    IV_HV_OVERVALUED_THRESHOLD = 1.2
    IV_HV_UNDERVALUED_THRESHOLD = 0.8

    def __init__(self, trading_days_per_year: int = 252):
        self.trading_days_per_year = trading_days_per_year
        logger.info("HistoricalVolatilityCalculator initialized with %s trading days", trading_days_per_year)

    def calculate_hv(
        self,
        price_series: pd.Series | pd.DataFrame,
        window: int = 30,
        calculation_date: Optional[str] = None,
    ) -> HVResult:
        if calculation_date is None:
            calculation_date = datetime.now().strftime("%Y-%m-%d")

        # H-22 & M-11 & R2-H07: Reject non-Series/DataFrame inputs and clean invalid Close values BEFORE tail(window + 1)
        if not isinstance(price_series, (pd.Series, pd.DataFrame)) or price_series.empty:
            raise ValueError("Invalid inputs for historical-volatility calculation")
        if not isinstance(window, int) or isinstance(window, bool) or window < 2:
            raise ValueError("Invalid inputs for historical-volatility calculation")
        normalized_all = self._normalize_price_input(price_series)
        valid_close_mask = np.isfinite(normalized_all['Close']) & (normalized_all['Close'] > 0)
        cleaned_all = normalized_all.loc[valid_close_mask]
        if not self._validate_inputs(cleaned_all, window):
            raise ValueError("Invalid inputs for historical-volatility calculation")
        normalized = cleaned_all.tail(window + 1)
        close_series = normalized['Close']
        if len(close_series) < window + 1 or not np.isfinite(close_series).all():
            raise ValueError(f"HV window {window} requires {window + 1} consecutive valid closes")
        log_returns = np.log(close_series).diff().iloc[1:]

        mean_return = float(log_returns.mean())
        std_return = float(log_returns.std(ddof=1))
        primary_hv = float(std_return * math.sqrt(self.trading_days_per_year))

        estimators = {"close_to_close": primary_hv}
        estimator_notes: Dict[str, str] = {}

        ohlc_frame = self._prepare_ohlc_frame(normalized.iloc[1:])
        min_ohlc_rows = max(2, int(math.ceil(window * 0.7)))
        if ohlc_frame is not None and len(ohlc_frame) >= min_ohlc_rows:
            previous_close = close_series.shift(1).reindex(ohlc_frame.index)
            estimator_values, estimator_notes = self._calculate_ohlc_estimators(ohlc_frame, previous_close)
            estimators.update(estimator_values)
        elif ohlc_frame is not None and len(ohlc_frame) >= 2:
            estimator_notes["ohlc_estimators"] = (
                f"Insufficient clean OHLC rows ({len(ohlc_frame)}/{window} < {min_ohlc_rows}); kept close-to-close only."
            )
        else:
            estimator_notes["ohlc_estimators"] = "Open/High/Low/Close data unavailable; kept close-to-close only."

        start_date = self._format_index_value(log_returns.index[0])
        end_date = self._format_index_value(normalized.index[-1])

        return HVResult(
            historical_volatility=primary_hv,
            window_days=window,
            data_points=len(log_returns),
            start_date=start_date,
            end_date=end_date,
            mean_return=mean_return,
            std_return=std_return,
            calculation_date=calculation_date,
            primary_estimator="close_to_close",
            input_type="ohlc" if ohlc_frame is not None else "close_only",
            realized_volatility_estimators=estimators,
            estimator_notes=estimator_notes,
        )

    def calculate_iv_hv_ratio(
        self,
        implied_volatility: float,
        historical_volatility: float,
        calculation_date: Optional[str] = None,
    ) -> IVHVRatioResult:
        if (
            implied_volatility is None
            or isinstance(implied_volatility, bool)
            or not math.isfinite(float(implied_volatility))
            or implied_volatility <= 0
        ):
            raise ValueError(f"Implied volatility must be finite and greater than 0, got {implied_volatility}")
        if (
            historical_volatility is None
            or isinstance(historical_volatility, bool)
            or not math.isfinite(float(historical_volatility))
            or historical_volatility <= 0
        ):
            raise ValueError(f"Historical volatility must be finite and greater than 0, got {historical_volatility}")

        if calculation_date is None:
            calculation_date = datetime.now().strftime("%Y-%m-%d")

        iv_hv_ratio = float(implied_volatility / historical_volatility)

        if iv_hv_ratio >= self.IV_HV_OVERVALUED_THRESHOLD:
            assessment = "IV over historical volatility"
            recommendation = "Short premium setups are more attractive than long premium setups."
        elif iv_hv_ratio <= self.IV_HV_UNDERVALUED_THRESHOLD:
            assessment = "IV below historical volatility"
            recommendation = "Long premium setups are more attractive than short premium setups."
        else:
            assessment = "IV near historical volatility"
            recommendation = "Volatility is near neutral; strategy choice should depend on direction and structure."

        return IVHVRatioResult(
            implied_volatility=implied_volatility,
            historical_volatility=historical_volatility,
            iv_hv_ratio=iv_hv_ratio,
            assessment=assessment,
            recommendation=recommendation,
            calculation_date=calculation_date,
        )

    def calculate_multiple_windows(
        self,
        price_series: pd.Series | pd.DataFrame,
        windows: Optional[List[int]] = None,
    ) -> Dict[int, HVResult]:
        if windows is None:
            windows = [10, 20, 30, 60]

        results: Dict[int, HVResult] = {}
        for window in windows:
            try:
                results[window] = self.calculate_hv(price_series, window)
            except ValueError as exc:
                logger.warning("Skipping HV window %s: %s", window, exc)
        return results

    def calculate_iv_rank(
        self,
        current_iv: float,
        historical_iv_series: pd.Series,
    ) -> Optional[float]:
        try:
            if current_iv is None or isinstance(current_iv, bool):
                return None
            curr = float(current_iv)
            if not math.isfinite(curr) or curr <= 0:
                return None
            raw = pd.to_numeric(pd.Series(historical_iv_series), errors="coerce")
            clean = raw[np.isfinite(raw) & (raw > 0)]
            if len(clean) < 2:
                return None

            iv_min = float(clean.min())
            iv_max = float(clean.max())
            if iv_max == iv_min:
                return None

            iv_rank = (curr - iv_min) / (iv_max - iv_min) * 100.0
            return round(max(0.0, min(100.0, iv_rank)), 2)
        except Exception as exc:
            logger.error("Failed to calculate IV Rank: %s", exc)
            return None

    def calculate_iv_percentile(
        self,
        current_iv: float,
        historical_iv_series: pd.Series,
    ) -> Optional[float]:
        try:
            if current_iv is None or isinstance(current_iv, bool):
                return None
            curr = float(current_iv)
            if not math.isfinite(curr) or curr <= 0:
                return None
            raw = pd.to_numeric(pd.Series(historical_iv_series), errors="coerce")
            clean = raw[np.isfinite(raw) & (raw > 0)]
            if len(clean) < 2:
                return None

            days_below = int((clean < curr).sum())
            total_days = int(len(clean))
            iv_percentile = (days_below / total_days) * 100.0
            return round(iv_percentile, 2)
        except Exception as exc:
            logger.error("Failed to calculate IV Percentile: %s", exc)
            return None

    def calculate_intraday_rv_bv(
        self,
        intraday_bars: pd.DataFrame,
        *,
        min_bars_per_day: int = 10,
    ) -> Dict[str, Any]:
        """Compute daily intraday Realized Variance (RV), Bipower Variation (BV) with BNS M/(M-1)
        finite-sample correction, and close-to-open overnight jump variance (Phase 1 / H-07).
        """
        if not isinstance(intraday_bars, pd.DataFrame) or intraday_bars.empty:
            return {"status": "unavailable", "reason": "empty_intraday_bars"}

        cols = {str(c).lower(): c for c in intraday_bars.columns}
        close_col = cols.get("close")
        open_col = cols.get("open")
        if close_col is None:
            return {"status": "unavailable", "reason": "missing_close_column"}

        use_cols = [close_col] + ([open_col] if open_col and open_col != close_col else [])
        df = intraday_bars[use_cols].copy()
        df["Close"] = pd.to_numeric(df[close_col], errors="coerce")
        if open_col:
            df["Open"] = pd.to_numeric(df[open_col], errors="coerce")
        df = df[np.isfinite(df["Close"]) & (df["Close"] > 0)]
        if len(df) < min_bars_per_day:
            return {"status": "unavailable", "reason": "insufficient_intraday_bars"}

        # H-07 & R2-H07: Convert timestamps to America/New_York (safely across mixed DST offsets), sort, and deduplicate
        if isinstance(df.index, pd.DatetimeIndex):
            valid_idx = ~df.index.isna()
            df = df.loc[valid_idx].copy()
            idx_clean = df.index
            idx_et = idx_clean.tz_convert(_ET_TZ) if idx_clean.tz is not None else idx_clean
        else:
            # Check for explicit timezone offsets in string timestamps (e.g. mixed US DST -05:00 / -04:00)
            sample_vals = [str(v) for v in df.index[: min(len(df.index), 50)]]
            has_tz_strings = any(
                (len(s) > 10 and ("+" in s[10:] or "-" in s[10:] or s.endswith("Z")))
                for s in sample_vals
            )
            if has_tz_strings:
                idx_utc = pd.to_datetime(df.index, errors="coerce", utc=True)
                valid_idx = ~idx_utc.isna()
                df = df.loc[valid_idx].copy()
                idx_et = idx_utc[valid_idx].tz_convert(_ET_TZ)
            else:
                idx_raw = pd.to_datetime(df.index, errors="coerce")
                if not isinstance(idx_raw, pd.DatetimeIndex):
                    idx_utc = pd.to_datetime(df.index, errors="coerce", utc=True)
                    valid_idx = ~idx_utc.isna()
                    df = df.loc[valid_idx].copy()
                    idx_et = idx_utc[valid_idx].tz_convert(_ET_TZ)
                else:
                    valid_idx = ~idx_raw.isna()
                    df = df.loc[valid_idx].copy()
                    idx_clean = idx_raw[valid_idx]
                    idx_et = idx_clean.tz_convert(_ET_TZ) if idx_clean.tz is not None else idx_clean
        if len(df) < min_bars_per_day:
            return {"status": "unavailable", "reason": "insufficient_intraday_bars"}
        df.index = idx_et
        df = df.sort_index()
        df = df[~df.index.duplicated(keep="last")]
        df["_session_date"] = df.index.date

        session_groups = [
            (session_day, grp)
            for session_day, grp in df.groupby("_session_date", sort=True)
            if len(grp) >= min_bars_per_day
        ]
        if not session_groups:
            return {"status": "unavailable", "reason": "no_valid_intraday_sessions"}
        median_bars = float(np.median([len(grp) for _, grp in session_groups]))
        partial_floor = max(int(min_bars_per_day), int(round(0.65 * median_bars)))
        full_groups = [(d, g) for d, g in session_groups if len(g) >= partial_floor]
        if full_groups:
            session_groups = full_groups

        daily_rv: List[float] = []
        daily_bv: List[float] = []
        daily_c: List[float] = []
        daily_j: List[float] = []
        daily_overnight_var: List[float] = []
        daily_total_var: List[float] = []
        session_dates: List[str] = []
        prev_session_close: Optional[float] = None

        for session_day, grp in session_groups:
            closes = grp["Close"].to_numpy(dtype=float)
            close_rets = np.diff(np.log(closes))
            first_open = (
                float(grp["Open"].iloc[0])
                if ("Open" in grp.columns and np.isfinite(grp["Open"].iloc[0]) and grp["Open"].iloc[0] > 0)
                else None
            )
            # R2-H07: Include the opening bar return log(Close_0 / Open_0) so 09:30-09:35 variance is never dropped
            if first_open is not None and closes[0] > 0:
                open_bar_ret = math.log(float(closes[0]) / first_open)
                rets = np.concatenate(([open_bar_ret], close_rets))
            else:
                rets = close_rets
            m = len(rets)
            if m < 2:
                continue
            rv_t = float(np.sum(rets * rets))
            # H-07: Barndorff-Nielsen & Shephard finite-sample factor M / (M - 1)
            bv_t = float((math.pi / 2.0) * (m / float(m - 1)) * np.sum(np.abs(rets[1:]) * np.abs(rets[:-1])))
            c_t = min(rv_t, bv_t)
            j_t = max(0.0, rv_t - bv_t)

            first_px = first_open if first_open is not None else float(closes[0])
            # R2-H07: Do NOT pollute Day-0 with a fake 0.0 overnight variance; only record when prev_session_close exists
            if prev_session_close is not None and prev_session_close > 0 and first_px > 0:
                overnight_ret = math.log(first_px / prev_session_close)
                ovn_var = overnight_ret * overnight_ret
                daily_overnight_var.append(ovn_var)
                daily_total_var.append(rv_t + ovn_var)
            prev_session_close = float(closes[-1])

            daily_rv.append(rv_t)
            daily_bv.append(bv_t)
            daily_c.append(c_t)
            daily_j.append(j_t)
            session_dates.append(str(session_day))

        if not daily_rv:
            return {"status": "unavailable", "reason": "no_valid_intraday_sessions"}

        mean_rv = float(np.mean(daily_rv))
        mean_bv = float(np.mean(daily_bv))
        mean_c = float(np.mean(daily_c))
        mean_j = float(np.mean(daily_j))
        mean_ovn = float(np.mean(daily_overnight_var)) if daily_overnight_var else None
        mean_total = float(np.mean(daily_total_var)) if daily_total_var else None
        ann = float(self.trading_days_per_year)
        return {
            "status": "available",
            "sessions_used": len(daily_rv),
            "overnight_sessions_used": len(daily_overnight_var),
            "start_date": session_dates[0],
            "end_date": session_dates[-1],
            "daily_realized_variance": round(mean_rv, 8),
            "daily_overnight_variance": round(mean_ovn, 8) if mean_ovn is not None else None,
            "daily_total_variance": round(mean_total, 8) if mean_total is not None else None,
            "daily_bipower_variation": round(mean_bv, 8),
            "daily_continuous_variance": round(mean_c, 8),
            "daily_jump_variance": round(mean_j, 8),
            "rv_annualized": round(math.sqrt(max(mean_rv, 0.0) * ann), 6),
            "rv_total_with_overnight_annualized": (
                round(math.sqrt(max(mean_total, 0.0) * ann), 6) if mean_total is not None else None
            ),
            "continuous_vol_annualized": round(math.sqrt(max(mean_c, 0.0) * ann), 6),
            "jump_vol_annualized": round(math.sqrt(max(mean_j, 0.0) * ann), 6),
            "jump_share": round(mean_j / mean_rv, 4) if mean_rv > 0 else 0.0,
            "daily_total_variance_annualized_series": [round(v * ann, 8) for v in daily_total_var],
        }

    def get_iv_recommendation(
        self,
        iv_rank: Optional[float],
        iv_percentile: Optional[float],
    ) -> Dict:
        if iv_rank is None or iv_percentile is None:
            return {
                "action": "Neutral",
                "reason": "IV Rank/Percentile is unavailable.",
                "confidence": "Low",
                "iv_rank": iv_rank,
                "iv_percentile": iv_percentile,
            }

        rank_high = iv_rank >= 80
        rank_mid_high = 50 <= iv_rank < 80
        rank_low = iv_rank <= 20

        percentile_high = iv_percentile >= 80
        percentile_mid_high = 70 <= iv_percentile < 80
        percentile_low = iv_percentile <= 30

        conflicting = (
            (rank_high and percentile_low)
            or (rank_low and percentile_high)
            or (abs(iv_rank - iv_percentile) > 30)
        )

        if conflicting:
            return {
                "action": "Neutral",
                "reason": f"IV signals conflict (Rank={iv_rank:.1f}%, Percentile={iv_percentile:.1f}%).",
                "confidence": "Low",
                "iv_rank": iv_rank,
                "iv_percentile": iv_percentile,
            }

        if rank_high and percentile_high:
            return {
                "action": "Short",
                "reason": "IV is historically elevated; short-volatility structures have the better edge.",
                "confidence": "High",
                "iv_rank": iv_rank,
                "iv_percentile": iv_percentile,
            }

        if rank_high or percentile_high or (rank_mid_high and percentile_mid_high):
            return {
                "action": "Short",
                "reason": "IV is above normal; short premium is favored but not extreme.",
                "confidence": "Medium",
                "iv_rank": iv_rank,
                "iv_percentile": iv_percentile,
            }

        if rank_low and percentile_low:
            return {
                "action": "Long",
                "reason": "IV is historically depressed; long premium is relatively attractive.",
                "confidence": "Medium",
                "iv_rank": iv_rank,
                "iv_percentile": iv_percentile,
            }

        return {
            "action": "Neutral",
            "reason": "IV is in a normal range; no volatility edge is strong enough on its own.",
            "confidence": "Low",
            "iv_rank": iv_rank,
            "iv_percentile": iv_percentile,
        }

    @staticmethod
    def _validate_inputs(price_series: pd.Series | pd.DataFrame, window: int) -> bool:
        if not isinstance(price_series, (pd.Series, pd.DataFrame)):
            logger.error("price_series must be a pandas Series or DataFrame")
            return False
        if len(price_series) < 2:
            logger.error("At least 2 observations are required")
            return False
        if not isinstance(window, int) or window < 2:
            logger.error("window must be an integer >= 2")
            return False

        if isinstance(price_series, pd.Series):
            series = price_series.dropna()
            if (series <= 0).any():
                logger.error("Close prices must be strictly positive")
                return False
        else:
            columns_map = {str(column).lower(): column for column in price_series.columns}
            if "close" not in columns_map:
                logger.error("DataFrame input must contain a Close column")
                return False
            close_series = price_series[columns_map["close"]].dropna()
            if (close_series <= 0).any():
                logger.error("Close prices must be strictly positive")
                return False

        return True

    @staticmethod
    def _format_index_value(index_value) -> str:
        if hasattr(index_value, "strftime"):
            return index_value.strftime("%Y-%m-%d")
        return str(index_value)

    @staticmethod
    def _normalize_price_input(price_series: pd.Series | pd.DataFrame) -> pd.DataFrame:
        if isinstance(price_series, pd.Series):
            return pd.DataFrame({"Close": price_series.astype(float)})

        columns_map = {str(column).lower(): column for column in price_series.columns}
        normalized = pd.DataFrame(index=price_series.index)

        for canonical_name in ["Open", "High", "Low", "Close"]:
            source_column = columns_map.get(canonical_name.lower())
            if source_column is not None:
                normalized[canonical_name] = pd.to_numeric(price_series[source_column], errors="coerce")

        if "Close" not in normalized.columns:
            raise ValueError("DataFrame input must contain a Close column")

        return normalized

    @staticmethod
    def _prepare_ohlc_frame(price_frame: pd.DataFrame) -> Optional[pd.DataFrame]:
        required_columns = ["Open", "High", "Low", "Close"]
        if not all(column in price_frame.columns for column in required_columns):
            return None

        ohlc = price_frame[required_columns].dropna()
        if ohlc.empty:
            return None

        valid = np.isfinite(ohlc).all(axis=1) & (ohlc > 0).all(axis=1) & (ohlc["High"] >= ohlc["Low"])
        ohlc = ohlc.loc[valid]
        if ohlc.empty:
            return None

        return ohlc.astype(float)

    def _calculate_ohlc_estimators(
        self, ohlc_frame: pd.DataFrame, previous_close: pd.Series,
    ) -> tuple[Dict[str, float], Dict[str, str]]:
        estimators: Dict[str, float] = {}
        notes: Dict[str, str] = {}

        log_hl = np.log(ohlc_frame["High"] / ohlc_frame["Low"])
        if len(log_hl) >= 1:
            parkinson_variance = (log_hl.pow(2).sum() / (4.0 * len(log_hl) * math.log(2.0))) * self.trading_days_per_year
            estimators["parkinson"] = float(math.sqrt(max(parkinson_variance, 0.0)))

        log_ho = np.log(ohlc_frame["High"] / ohlc_frame["Open"])
        log_lo = np.log(ohlc_frame["Low"] / ohlc_frame["Open"])
        log_co = np.log(ohlc_frame["Close"] / ohlc_frame["Open"])
        log_hc = np.log(ohlc_frame["High"] / ohlc_frame["Close"])
        log_lc = np.log(ohlc_frame["Low"] / ohlc_frame["Close"])

        if len(ohlc_frame) >= 1:
            gk_daily_variance = (
                0.5 * log_hl.pow(2) - (2.0 * math.log(2.0) - 1.0) * log_co.pow(2)
            ).mean()
            estimators["garman_klass"] = float(
                math.sqrt(max(gk_daily_variance, 0.0) * self.trading_days_per_year)
            )

            rs_daily_variance = (log_ho * log_hc + log_lo * log_lc).mean()
            estimators["rogers_satchell"] = float(
                math.sqrt(max(rs_daily_variance, 0.0) * self.trading_days_per_year)
            )

        yz_open = np.log(ohlc_frame['Open'] / previous_close)
        yz_close = log_co
        rs_component = log_ho * log_hc + log_lo * log_lc

        n = len(ohlc_frame)
        if n >= 2:
            open_variance = float(yz_open.var(ddof=1))
            close_variance = float(yz_close.var(ddof=1))
            rs_variance = float(rs_component.mean())
            k = 0.34 / (1.34 + (n + 1) / (n - 1))
            yz_daily_variance = open_variance + k * close_variance + (1.0 - k) * rs_variance
            estimators["yang_zhang"] = float(
                math.sqrt(max(yz_daily_variance, 0.0) * self.trading_days_per_year)
            )
        else:
            notes["yang_zhang"] = "Yang-Zhang requires enough consecutive OHLC rows."

        return estimators, notes


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    calculator = HistoricalVolatilityCalculator()
    dates = pd.date_range("2024-01-01", periods=90, freq="B")
    np.random.seed(42)
    close_returns = np.random.normal(0.0005, 0.02, len(dates))
    close_prices = 100 * np.exp(np.cumsum(close_returns))
    open_prices = np.concatenate([[close_prices[0]], close_prices[:-1]])
    highs = np.maximum(open_prices, close_prices) * 1.01
    lows = np.minimum(open_prices, close_prices) * 0.99
    price_frame = pd.DataFrame(
        {
            "Open": open_prices,
            "High": highs,
            "Low": lows,
            "Close": close_prices,
        },
        index=dates,
    )

    hv_result = calculator.calculate_hv(price_frame, window=30)
    print(hv_result.to_dict())
