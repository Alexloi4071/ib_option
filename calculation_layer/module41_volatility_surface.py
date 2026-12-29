import numpy as np
import pandas as pd
from scipy.interpolate import griddata, interp1d, RectBivariateSpline
import logging
from typing import Dict, List, Tuple, Optional

from calculation_layer.volatility_units import decimal_vol

logger = logging.getLogger(__name__)

class VolatilitySurface:
    """
    Implied Volatility Surface (Volatility Smile/Skew) Model 
    Based on John Hull's Options, Futures, and Other Derivatives (Ch. 20)
    
    This module takes an empirical option chain (with varying strikes and expirations)
    and constructs a mathematical surface to interpolate the implied volatility
    for any arbitrary strike and expiration.
    """
    
    def __init__(self):
        self.surface_data = None
        self._spline = None
        self._is_fitted = False
        self.fit_mode = "unfitted"
        self._smile_interp = None
        self._single_dte = None
        self._unique_dtes = np.array([])
        self._unique_moneyness = np.array([])

    @staticmethod
    def _normalize_iv_to_decimal(value) -> Optional[float]:
        """Accept either decimal IV (0.30) or percentage IV (30.0)."""
        return decimal_vol(value)
        
    def fit_surface(self, option_chain_df: pd.DataFrame, current_stock_price: float):
        """
        Fits a 2D Volatility Surface based on the provided option chain.
        
        Args:
            option_chain_df: DataFrame containing ['strike', 'dte' (days to expiry), 'implied_volatility']
            current_stock_price: Current underlying price used for moneyness calculation.
        """
        self.surface_data = None
        self._is_fitted = False
        self.fit_mode = "unavailable"
        self._smile_interp = None
        self._single_dte = None
        self._unique_dtes = np.array([])
        self._unique_moneyness = np.array([])
        try:
            if not np.isfinite(current_stock_price) or current_stock_price <= 0:
                return False
            required = {"strike", "dte", "implied_volatility"}
            if not required.issubset(option_chain_df.columns):
                return False
            valid_df = option_chain_df.copy()
            valid_df["strike"] = pd.to_numeric(valid_df["strike"], errors="coerce")
            valid_df["dte"] = pd.to_numeric(valid_df["dte"], errors="coerce")
            valid_df['implied_volatility'] = valid_df['implied_volatility'].apply(
                self._normalize_iv_to_decimal
            )
            valid_df = valid_df[
                valid_df['implied_volatility'].notna()
                & np.isfinite(valid_df['strike'])
                & np.isfinite(valid_df['dte'])
                & (valid_df['strike'] > 0)
                & (valid_df['dte'] > 0)
            ].copy()
            
            if len(valid_df) < 5:
                logger.warning("Not enough valid data points to build Volatility Surface.")
                return False
                
            # Use log-moneyness k = log(K / S) and time T = dte / 365.0 with
            # total implied variance w = sigma^2 * T (Gatheral / Hull Ch. 20).
            # Aggregate IV by median first, then derive total_variance = iv^2 * T (ADD-01).
            valid_df['moneyness'] = valid_df['strike'] / current_stock_price
            valid_df = (
                valid_df
                .groupby(['moneyness', 'dte'], as_index=False)['implied_volatility']
                .median()
                .sort_values(['dte', 'moneyness'])
                .reset_index(drop=True)
            )
            valid_df['log_moneyness'] = np.log(valid_df['moneyness'])
            valid_df['t_years'] = valid_df['dte'] / 365.0
            valid_df['total_variance'] = (valid_df['implied_volatility'] ** 2) * valid_df['t_years']
            
            # Store data
            self.surface_data = valid_df
            
            # Prepare grid for 2D total-variance interpolation in (log(K/S), T)
            self._x_moneyness = valid_df['moneyness'].values
            self._x_log_moneyness = valid_df['log_moneyness'].values
            self._y_dte = valid_df['dte'].values
            self._y_t_years = valid_df['t_years'].values
            self._z_iv = valid_df['implied_volatility'].values
            self._z_total_var = valid_df['total_variance'].values
            self._unique_dtes = np.sort(valid_df['dte'].unique())
            self._unique_moneyness = np.sort(valid_df['moneyness'].unique())

            self._smile_interp = None
            self._single_dte = None
            self._expiry_smiles = {}
            if len(self._unique_moneyness) < 2:
                logger.warning("Volatility Surface requires at least 2 unique moneyness points.")
                self.fit_mode = 'unavailable'
                return False

            if len(self._unique_dtes) == 1:
                smile_df = valid_df.sort_values('log_moneyness')
                self._single_dte = float(self._unique_dtes[0])
                self._smile_interp = interp1d(
                    smile_df['log_moneyness'].values,
                    smile_df['total_variance'].values,
                    kind='linear',
                    bounds_error=False,
                    fill_value=(
                        float(smile_df['total_variance'].iloc[0]),
                        float(smile_df['total_variance'].iloc[-1]),
                    ),
                    assume_sorted=True,
                )
                self.fit_mode = 'smile_fallback'
            else:
                # Build per-expiry clamped total-variance smiles for continuous, Qhull-safe
                # interpolation/extrapolation across (log_moneyness, T) (P0-05).
                for dte_val, grp in valid_df.groupby('dte'):
                    g = grp.sort_values('log_moneyness')
                    ks = g['log_moneyness'].values
                    ws = g['total_variance'].values
                    t_yr = float(g['t_years'].iloc[0])
                    if len(ks) >= 2:
                        fn = interp1d(
                            ks,
                            ws,
                            kind='linear',
                            bounds_error=False,
                            fill_value=(float(ws[0]), float(ws[-1])),
                            assume_sorted=True,
                        )
                    else:
                        const_w = float(ws[0])
                        fn = lambda _k, _w=const_w: _w
                    self._expiry_smiles[float(dte_val)] = (t_yr, float(ks[0]), float(ks[-1]), fn)
                self.fit_mode = 'surface'
            
            self._is_fitted = True
            logger.info(
                "Volatility Surface fitted with %s data points (mode=%s, dtes=%s).",
                len(valid_df),
                self.fit_mode,
                len(self._unique_dtes),
            )
            return True
            
        except Exception as e:
            logger.error(f"Failed to fit Volatility Surface: {e}")
            self._is_fitted = False
            self.fit_mode = 'unavailable'
            return False

    def get_iv_with_quality(self, strike: float, time_to_expiration_days: float,
                            current_stock_price: float) -> Dict[str, object]:
        """Return an IV estimate with interpolation and extrapolation status."""
        if not self._is_fitted or self.surface_data is None:
            return {"iv": None, "status": "unavailable", "warnings": ["surface_not_fitted"]}
        try:
            if not all(np.isfinite(value) for value in (strike, time_to_expiration_days, current_stock_price)):
                raise ValueError("surface query values must be finite")
            if strike <= 0 or time_to_expiration_days <= 0 or current_stock_price <= 0:
                raise ValueError("surface query values must be positive")
            target_moneyness = strike / current_stock_price
            target_log_m = float(np.log(target_moneyness))
            target_t = time_to_expiration_days / 365.0
            if self.fit_mode == 'smile_fallback' and self._smile_interp is not None:
                warnings = []
                status = "smile_only"
                if time_to_expiration_days != self._single_dte:
                    warnings.append("term_structure_unavailable_single_expiry")
                if target_moneyness < self._unique_moneyness.min() or target_moneyness > self._unique_moneyness.max():
                    warnings.append("smile_extrapolation_clamped")
                    status = "extrapolated"
                base_t = max(float(self._single_dte) / 365.0, 1e-12)
                total_var = max(float(self._smile_interp(target_log_m)), 0.0)
                iv_est = float(np.sqrt(total_var / base_t))
                return {"iv": iv_est, "status": status, "warnings": warnings, "interpolation_space": "total_variance_log_moneyness"}

            warnings = []
            status = "interpolated"
            dtes = self._unique_dtes
            if time_to_expiration_days < float(dtes[0]):
                t_lo, k_min, k_max, fn_lo = self._expiry_smiles[float(dtes[0])]
                if target_log_m < k_min or target_log_m > k_max:
                    warnings.append("smile_extrapolation_clamped")
                warnings.append("surface_extrapolation_term_clamped")
                status = "extrapolated"
                total_var_edge = float(fn_lo(target_log_m))
                if total_var_edge <= 0 or t_lo <= 0:
                    return {"iv": None, "status": "unavailable", "warnings": warnings + ["non_positive_total_variance"]}
                iv_est = float(np.sqrt(total_var_edge / t_lo))
            elif time_to_expiration_days > float(dtes[-1]):
                t_hi, k_min, k_max, fn_hi = self._expiry_smiles[float(dtes[-1])]
                if target_log_m < k_min or target_log_m > k_max:
                    warnings.append("smile_extrapolation_clamped")
                warnings.append("surface_extrapolation_term_clamped")
                status = "extrapolated"
                total_var_edge = float(fn_hi(target_log_m))
                if total_var_edge <= 0 or t_hi <= 0:
                    return {"iv": None, "status": "unavailable", "warnings": warnings + ["non_positive_total_variance"]}
                iv_est = float(np.sqrt(total_var_edge / t_hi))
            else:
                idx = int(np.searchsorted(dtes, time_to_expiration_days, side='right')) - 1
                idx = max(0, min(idx, len(dtes) - 2))
                dte_lo = float(dtes[idx])
                dte_hi = float(dtes[idx + 1])
                t_lo, k_min_lo, k_max_lo, fn_lo = self._expiry_smiles[dte_lo]
                t_hi, k_min_hi, k_max_hi, fn_hi = self._expiry_smiles[dte_hi]
                if (
                    target_log_m < min(k_min_lo, k_min_hi)
                    or target_log_m > max(k_max_lo, k_max_hi)
                ):
                    warnings.append("smile_extrapolation_clamped")
                    status = "extrapolated"
                w_lo = float(fn_lo(target_log_m))
                w_hi = float(fn_hi(target_log_m))
                alpha = (target_t - t_lo) / (t_hi - t_lo) if (t_hi - t_lo) > 1e-12 else 0.0
                alpha = max(0.0, min(1.0, alpha))
                total_var = (1.0 - alpha) * w_lo + alpha * w_hi
                if total_var <= 0 or target_t <= 0:
                    return {"iv": None, "status": "unavailable", "warnings": warnings + ["non_positive_total_variance"]}
                iv_est = float(np.sqrt(total_var / target_t))
            return {"iv": iv_est, "status": status, "warnings": warnings, "interpolation_space": "total_variance_log_moneyness"}
        except Exception as exc:
            logger.error("Error interpolating IV from surface: %s", exc)
            return {"iv": None, "status": "unavailable", "warnings": ["surface_query_invalid"]}

    def get_iv(self, strike: float, time_to_expiration_days: float, current_stock_price: float) -> float:
        """
        Get the interpolated Implied Volatility for a specific strike and DTE.
        Uses griddata for scattered 2D interpolation.
        
        Args:
            strike: Target strike price
            time_to_expiration_days: Days to expiration
            current_stock_price: Current price of the underlying asset
            
        Returns:
            Calculated Implied Volatility (float)
        """
        result = self.get_iv_with_quality(strike, time_to_expiration_days, current_stock_price)
        if result["iv"] is not None:
            return float(result["iv"])
        logger.warning("Volatility Surface unavailable for query; returning NaN instead of a synthetic IV.")
        return float("nan")
            
    def get_volatility_smile(self, time_to_expiration_days: float, 
                             current_stock_price: float, 
                             moneyness_range: Tuple[float, float] = (0.7, 1.3),
                             steps: int = 50) -> pd.DataFrame:
        """
        Generates a 1D Volatility Smile curve for a specific expiration date.
        Useful for visualization.
        """
        if not self._is_fitted:
            return pd.DataFrame()
            
        moneyness_points = np.linspace(moneyness_range[0], moneyness_range[1], steps)
        strikes = moneyness_points * current_stock_price
        
        ivs = []
        for strike in strikes:
            ivs.append(self.get_iv(strike, time_to_expiration_days, current_stock_price))
            
        return pd.DataFrame({
            'strike': strikes,
            'moneyness': moneyness_points,
            'implied_volatility': ivs
        })

    @staticmethod
    def _norm_cdf(x: float) -> float:
        return 0.5 * (1.0 + float(np.math.erf(x / np.sqrt(2.0)))) if hasattr(np, "math") else 0.5 * (1.0 + __import__("math").erf(x / np.sqrt(2.0)))

    @classmethod
    def _normalized_bs_call(cls, log_m: float, total_var: float) -> float:
        """Dimensionless Black-Scholes call price C(k, w)/F = N(d1) - exp(k)*N(d2)."""
        k_norm = float(np.exp(log_m))
        if total_var <= 1e-14:
            return max(0.0, 1.0 - k_norm)
        sqrt_w = float(np.sqrt(total_var))
        d1 = -log_m / sqrt_w + 0.5 * sqrt_w
        d2 = d1 - sqrt_w
        return cls._norm_cdf(d1) - k_norm * cls._norm_cdf(d2)

    def check_no_arbitrage(self) -> Dict[str, int]:
        """Count static calendar-spread (dw/dT < 0) and butterfly BS-call convexity violations."""
        if not self._is_fitted or self.surface_data is None or self.surface_data.empty:
            return {"calendar_violations": 0, "butterfly_concave_violations": 0}
        cal_violations = 0
        bfly_violations = 0
        df = self.surface_data
        # Calendar check: at equal moneyness, total variance w must be non-decreasing in T.
        for _, grp in df.groupby('moneyness'):
            if len(grp) < 2:
                continue
            g = grp.sort_values('t_years')
            dw = np.diff(g['total_variance'].values)
            cal_violations += int(np.sum(dw < -1e-6))
        # Static butterfly no-arbitrage: normalized BS call price C(K)/F must be
        # convex and non-increasing in K/F = exp(log_moneyness) (Breeden-Litzenberger).
        for _, grp in df.groupby('dte'):
            if len(grp) < 3:
                continue
            g = grp.sort_values('log_moneyness')
            ks = g['log_moneyness'].values
            ws = g['total_variance'].values
            k_lin = np.exp(ks)
            calls = np.array([self._normalized_bs_call(float(km), float(wv)) for km, wv in zip(ks, ws)])
            for i in range(1, len(k_lin) - 1):
                dk1 = k_lin[i] - k_lin[i - 1]
                dk2 = k_lin[i + 1] - k_lin[i]
                if dk1 > 1e-8 and dk2 > 1e-8:
                    slope1 = (calls[i] - calls[i - 1]) / dk1
                    slope2 = (calls[i + 1] - calls[i]) / dk2
                    # Convexity requires slope2 >= slope1 (and call spread monotonicity: slopes <= 0)
                    if (slope2 - slope1) < -1e-6 or slope1 > 1e-6 or slope2 > 1e-6:
                        bfly_violations += 1
        return {
            "calendar_violations": cal_violations,
            "butterfly_concave_violations": bfly_violations,
        }

    def describe(self, current_stock_price: Optional[float] = None, dte: Optional[float] = None) -> Dict[str, Optional[float]]:
        """Return a lightweight serializable summary for downstream modules and reports."""
        summary: Dict[str, Optional[float]] = {
            'status': 'available' if self._is_fitted else 'unavailable',
            'fit_mode': self.fit_mode,
            'interpolation_space': 'total_variance_log_moneyness',
            'data_points': int(len(self.surface_data)) if self.surface_data is not None else 0,
            'unique_dtes': int(len(self._unique_dtes)),
            'unique_moneyness_points': int(len(self._unique_moneyness)),
        }
        if self._is_fitted:
            summary['arbitrage_checks'] = self.check_no_arbitrage()
        if self.surface_data is not None and not self.surface_data.empty:
            summary['min_dte'] = float(self.surface_data['dte'].min())
            summary['max_dte'] = float(self.surface_data['dte'].max())
        if (
            self._is_fitted
            and current_stock_price is not None
            and current_stock_price > 0
            and dte is not None
            and dte > 0
        ):
            try:
                quality = self.get_iv_with_quality(current_stock_price, dte, current_stock_price)
                summary['atm_surface_iv_status'] = quality['status']
                summary['atm_surface_iv_warnings'] = quality['warnings']
                summary['atm_surface_iv_dte'] = float(dte)
                if quality['iv'] is not None:
                    summary['atm_surface_iv'] = float(quality['iv'])
                    summary['atm_surface_iv_percent'] = round(summary['atm_surface_iv'] * 100.0, 2)
            except Exception as exc:
                logger.debug("Failed to describe ATM surface IV: %s", exc)
        return summary
