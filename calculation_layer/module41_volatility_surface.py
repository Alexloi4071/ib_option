import math
import numpy as np
import pandas as pd
from scipy.interpolate import PchipInterpolator, griddata, interp1d, RectBivariateSpline
from scipy.optimize import least_squares
import logging
from typing import Any, Dict, List, Tuple, Optional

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
        self._expiry_smiles: Dict[float, tuple] = {}
        self._svi_params: Dict[float, Dict[str, Any]] = {}
        self._risk_free_rate: float = 0.0
        self._dividend_yield: float = 0.0
        self._borrow_rate: float = 0.0
        self._interpolation_method: str = "pchip_total_variance"

    @staticmethod
    def _normalize_iv_to_decimal(value) -> Optional[float]:
        """Accept either decimal IV (0.30) or percentage IV (30.0)."""
        return decimal_vol(value)

    @staticmethod
    def evaluate_svi_total_variance(k: np.ndarray | float, params: Dict[str, float]) -> np.ndarray | float:
        """Raw SVI total implied variance w(k) = a + b * (rho * (k - m) + sqrt((k - m)^2 + sigma^2))."""
        a = float(params["a"])
        b = float(params["b"])
        rho = float(params["rho"])
        m = float(params["m"])
        sigma = float(params["sigma"])
        dk = np.asarray(k, dtype=float) - m
        val = a + b * (rho * dk + np.sqrt(dk * dk + sigma * sigma))
        return float(val) if np.ndim(k) == 0 else val

    @staticmethod
    def gatheral_g_function(k: np.ndarray | float, params: Dict[str, float]) -> np.ndarray | float:
        """Analytical Gatheral-Jacquier (2014) static butterfly density condition g(k) >= 0."""
        a = float(params["a"])
        b = float(params["b"])
        rho = float(params["rho"])
        m = float(params["m"])
        sigma = float(params["sigma"])
        k_arr = np.asarray(k, dtype=float)
        dk = k_arr - m
        rad = np.sqrt(dk * dk + sigma * sigma)
        w = np.maximum(a + b * (rho * dk + rad), 1e-12)
        wp = b * (rho + dk / rad)
        wpp = b * (sigma * sigma) / (rad ** 3)
        term1 = (1.0 - (k_arr * wp) / (2.0 * w)) ** 2
        term2 = (wp * wp / 4.0) * (1.0 / w + 0.25)
        g = term1 - term2 + 0.5 * wpp
        return float(g) if np.ndim(k) == 0 else g

    @classmethod
    def fit_svi_slice(cls, log_forward_k: np.ndarray, total_var_w: np.ndarray, t_years: float) -> Optional[Dict[str, Any]]:
        """Fit constrained Raw SVI parameters with Gatheral g(k) >= 0 and Roger Lee wing bounds."""
        ks = np.asarray(log_forward_k, dtype=float)
        ws = np.asarray(total_var_w, dtype=float)
        if len(ks) < 5 or t_years <= 0:
            return None
        if not (np.all(np.isfinite(ks)) and np.all(np.isfinite(ws)) and np.all(ws > 0)):
            return None

        w_min = float(np.min(ws))
        w_atm = float(np.interp(0.0, ks, ws))
        k_span = max(float(np.max(ks) - np.min(ks)), 0.10)
        k_grid = np.linspace(float(np.min(ks)) - 0.15, float(np.max(ks)) + 0.15, 61)

        x0 = np.array([
            max(1e-6, 0.85 * w_min),
            min(0.8, max(0.02, (float(np.max(ws)) - w_min) / k_span)),
            -0.35,
            0.0,
            max(0.05, 0.25 * k_span),
        ], dtype=float)
        lb = np.array([-0.5, 1e-5, -0.98, float(np.min(ks)) - 0.5, 1e-3], dtype=float)
        ub = np.array([max(1.0, 2.0 * float(np.max(ws))), 1.99, 0.98, float(np.max(ks)) + 0.5, 3.0], dtype=float)
        x0 = np.clip(x0, lb + 1e-6, ub - 1e-6)

        def residuals(x: np.ndarray) -> np.ndarray:
            p = {"a": x[0], "b": x[1], "rho": x[2], "m": x[3], "sigma": x[4]}
            w_hat = cls.evaluate_svi_total_variance(ks, p)
            data_res = (w_hat - ws) / max(w_atm, 1e-4)
            vertex_w = x[0] + x[1] * x[4] * math.sqrt(max(1e-8, 1.0 - x[2] * x[2]))
            pen_vertex = max(0.0, 1e-5 - vertex_w) * 1e3
            pen_lee = max(0.0, x[1] * (1.0 + abs(x[2])) - 1.98) * 50.0
            g_vals = cls.gatheral_g_function(k_grid, p)
            min_g = float(np.min(g_vals))
            pen_g = max(0.0, -min_g) * 50.0
            return np.concatenate([data_res, np.array([pen_vertex, pen_lee, pen_g])])

        try:
            sol = least_squares(residuals, x0, bounds=(lb, ub), max_nfev=300)
            a, b, rho, m, sigma = [float(v) for v in sol.x]
            params = {"a": a, "b": b, "rho": rho, "m": m, "sigma": sigma}
            w_pred = np.asarray(cls.evaluate_svi_total_variance(ks, params), dtype=float)
            vertex_w = a + b * sigma * math.sqrt(max(0.0, 1.0 - rho * rho))
            if vertex_w <= 0 or np.any(w_pred <= 0):
                return None
            iv_pred = np.sqrt(w_pred / t_years)
            iv_obs = np.sqrt(ws / t_years)
            rmse_iv = float(np.sqrt(np.mean((iv_pred - iv_obs) ** 2)))
            min_g_k = float(np.min(cls.gatheral_g_function(k_grid, params)))
            roger_lee_val = b * (1.0 + abs(rho))
            arbitrage_free = bool(min_g_k >= -1e-4 and roger_lee_val <= 2.0 and vertex_w > 0)
            return {
                "a": round(a, 8),
                "b": round(b, 8),
                "rho": round(rho, 6),
                "m": round(m, 6),
                "sigma": round(sigma, 6),
                "rmse_iv": round(rmse_iv, 6),
                "min_g_k": round(min_g_k, 6),
                "roger_lee_slope": round(roger_lee_val, 6),
                "arbitrage_free": arbitrage_free,
            }
        except Exception as exc:
            logger.debug("Raw SVI fit failed for T=%.4f: %s", t_years, exc)
            return None

    @staticmethod
    def _build_clamped_slice_interpolator(ks: np.ndarray, ws: np.ndarray):
        """Build a shape-preserving PCHIP (or linear for 2 pts) interpolator safely clamped at wings."""
        if len(ks) >= 3:
            pchip = PchipInterpolator(ks, ws, extrapolate=False)
            k_lo, k_hi = float(ks[0]), float(ks[-1])
            w_lo, w_hi = float(ws[0]), float(ws[-1])

            def _eval(k_val: float) -> float:
                kf = float(k_val)
                if kf <= k_lo:
                    return w_lo
                if kf >= k_hi:
                    return w_hi
                val = float(pchip(kf))
                return val if math.isfinite(val) and val > 0 else float(np.interp(kf, ks, ws))

            return _eval
        if len(ks) == 2:
            lin = interp1d(
                ks,
                ws,
                kind='linear',
                bounds_error=False,
                fill_value=(float(ws[0]), float(ws[-1])),
                assume_sorted=True,
            )
            return lambda k_val: float(lin(float(k_val)))
        const_w = float(ws[0])
        return lambda _k: const_w

    def _forward_price(self, spot: float, t_years: float) -> float:
        carry = float(self._risk_free_rate) - float(self._dividend_yield) - float(self._borrow_rate)
        return float(spot) * math.exp(carry * max(0.0, float(t_years)))
        
    def fit_surface(
        self,
        option_chain_df: pd.DataFrame,
        current_stock_price: float,
        *,
        risk_free_rate: float = 0.0,
        dividend_yield: float = 0.0,
        borrow_rate: float = 0.0,
        fit_svi: bool = True,
    ):
        """
        Fits a 2D Volatility Surface in log-forward moneyness k = ln(K / F(T))
        and total implied variance w = sigma^2 * T using PCHIP + constrained Raw SVI.
        """
        self.surface_data = None
        self._is_fitted = False
        self.fit_mode = "unavailable"
        self._smile_interp = None
        self._single_dte = None
        self._unique_dtes = np.array([])
        self._unique_moneyness = np.array([])
        self._expiry_smiles = {}
        self._svi_params = {}
        self._risk_free_rate = float(risk_free_rate or 0.0) if math.isfinite(float(risk_free_rate or 0.0)) else 0.0
        self._dividend_yield = float(dividend_yield or 0.0) if math.isfinite(float(dividend_yield or 0.0)) else 0.0
        self._borrow_rate = float(borrow_rate or 0.0) if math.isfinite(float(borrow_rate or 0.0)) else 0.0
        self._interpolation_method = "pchip_total_variance"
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
                
            valid_df['moneyness'] = valid_df['strike'] / current_stock_price
            valid_df = (
                valid_df
                .groupby(['moneyness', 'dte'], as_index=False)['implied_volatility']
                .median()
                .sort_values(['dte', 'moneyness'])
                .reset_index(drop=True)
            )
            valid_df['strike_eff'] = valid_df['moneyness'] * current_stock_price
            valid_df['t_years'] = valid_df['dte'] / 365.0
            carry_rate = self._risk_free_rate - self._dividend_yield - self._borrow_rate
            valid_df['forward_price'] = current_stock_price * np.exp(carry_rate * valid_df['t_years'])
            valid_df['log_moneyness'] = np.log(valid_df['strike_eff'] / valid_df['forward_price'])
            valid_df['total_variance'] = (valid_df['implied_volatility'] ** 2) * valid_df['t_years']
            
            self.surface_data = valid_df
            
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
            self._svi_params = {}
            if len(self._unique_moneyness) < 2:
                logger.warning("Volatility Surface requires at least 2 unique moneyness points.")
                self.fit_mode = 'unavailable'
                return False

            svi_active_count = 0
            for dte_val, grp in valid_df.groupby('dte'):
                g = grp.sort_values('log_moneyness')
                ks = g['log_moneyness'].values
                ws = g['total_variance'].values
                t_yr = float(g['t_years'].iloc[0])
                # Exact-node shape-preserving PCHIP total-variance interpolator preserves observed quotes
                pchip_fn = self._build_clamped_slice_interpolator(ks, ws)
                if fit_svi and len(ks) >= 5:
                    svi_fit = self.fit_svi_slice(ks, ws, t_yr)
                    if svi_fit is not None:
                        svi_fit['n_points'] = int(len(ks))
                        self._svi_params[float(dte_val)] = svi_fit
                        if self._has_active_svi(float(dte_val)):
                            svi_active_count += 1
                self._expiry_smiles[float(dte_val)] = (t_yr, float(ks[0]), float(ks[-1]), pchip_fn)

            if len(self._unique_dtes) == 1:
                self._single_dte = float(self._unique_dtes[0])
                self._smile_interp = self._expiry_smiles[self._single_dte][3]
                self.fit_mode = 'smile_fallback'
            else:
                self.fit_mode = 'surface'

            self._interpolation_method = (
                "svi_total_variance" if svi_active_count > 0 else "pchip_total_variance"
            )
            self._svi_fitted_slices = svi_active_count
            self._is_fitted = True
            logger.info(
                "Volatility Surface fitted with %s data points (mode=%s, dtes=%s, method=%s, svi_slices=%s).",
                len(valid_df),
                self.fit_mode,
                len(self._unique_dtes),
                self._interpolation_method,
                svi_active_count,
            )
            return True
            
        except Exception as e:
            logger.error(f"Failed to fit Volatility Surface: {e}")
            self._is_fitted = False
            self.fit_mode = 'unavailable'
            return False

    def _has_active_svi(self, dte_val: float) -> bool:
        """Use parametric SVI for evaluation when overdetermined (>= 6 strikes, rmse <= 1.5 vol pts)
        or exact on a 5-point slice (rmse <= 0.01 vol pts); otherwise preserve observed nodes via PCHIP.
        """
        params = self._svi_params.get(float(dte_val))
        if params is None or not params.get("arbitrage_free"):
            return False
        rmse = float(params.get("rmse_iv", 1.0))
        n_pts = int(params.get("n_points") or 0)
        if n_pts >= 6:
            return rmse <= 0.015
        return rmse <= 1e-4

    def _eval_slice_total_variance(self, dte_val: float, log_m: float) -> Tuple[float, str]:
        """Evaluate total variance w(k) for a single expiry slice, preferring arbitrage-free SVI over PCHIP."""
        d_key = float(dte_val)
        if self._has_active_svi(d_key):
            w_val = float(self.evaluate_svi_total_variance(float(log_m), self._svi_params[d_key]))
            return max(w_val, 0.0), "svi_total_variance"
        _, _, _, pchip_fn = self._expiry_smiles[d_key]
        return max(float(pchip_fn(float(log_m))), 0.0), "pchip_total_variance"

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
            target_t = time_to_expiration_days / 365.0
            fwd_target = self._forward_price(current_stock_price, target_t)
            target_log_m = float(np.log(strike / fwd_target))
            if self.fit_mode == 'smile_fallback' and self._smile_interp is not None:
                warnings = []
                status = "smile_only"
                if time_to_expiration_days != self._single_dte:
                    warnings.append("term_structure_unavailable_single_expiry")
                if target_moneyness < self._unique_moneyness.min() or target_moneyness > self._unique_moneyness.max():
                    warnings.append("smile_extrapolation_clamped")
                    status = "extrapolated"
                base_t = max(float(self._single_dte) / 365.0, 1e-12)
                total_var, used_method = self._eval_slice_total_variance(float(self._single_dte), target_log_m)
                iv_est = float(np.sqrt(max(total_var, 0.0) / base_t))
                return {
                    "iv": iv_est,
                    "status": status,
                    "warnings": warnings,
                    "interpolation_space": "total_variance_log_forward_moneyness",
                    "interpolation_method": used_method,
                }

            warnings = []
            status = "interpolated"
            dtes = self._unique_dtes
            # R2-H08: Evaluate total variance across ALL expiries at target_log_m and enforce global
            # calendar monotonicity w_mono = maximum.accumulate(w_raw) to prevent multi-expiry boundary jumps.
            w_raw_list: List[float] = []
            slice_methods: List[str] = []
            for d_val in dtes:
                w_d, m_d = self._eval_slice_total_variance(float(d_val), target_log_m)
                w_raw_list.append(w_d)
                slice_methods.append(m_d)
            w_raw = np.asarray(w_raw_list, dtype=float)
            w_mono = np.maximum.accumulate(w_raw)
            global_mono_adjusted = bool(np.any(w_mono > w_raw + 1e-9))

            if time_to_expiration_days < float(dtes[0]):
                t_lo, k_min, k_max, _ = self._expiry_smiles[float(dtes[0])]
                if target_log_m < k_min or target_log_m > k_max:
                    warnings.append("smile_extrapolation_clamped")
                warnings.append("surface_extrapolation_term_clamped")
                status = "extrapolated"
                total_var_edge = float(w_mono[0])
                used_method = slice_methods[0]
                if total_var_edge <= 0 or t_lo <= 0:
                    return {"iv": None, "status": "unavailable", "warnings": warnings + ["non_positive_total_variance"]}
                iv_est = float(np.sqrt(total_var_edge / t_lo))
            elif time_to_expiration_days > float(dtes[-1]):
                t_hi, k_min, k_max, _ = self._expiry_smiles[float(dtes[-1])]
                if target_log_m < k_min or target_log_m > k_max:
                    warnings.append("smile_extrapolation_clamped")
                warnings.append("surface_extrapolation_term_clamped")
                if global_mono_adjusted:
                    warnings.append("calendar_monotonicity_enforced")
                status = "extrapolated"
                total_var_edge = float(w_mono[-1])
                used_method = slice_methods[-1]
                if total_var_edge <= 0 or t_hi <= 0:
                    return {"iv": None, "status": "unavailable", "warnings": warnings + ["non_positive_total_variance"]}
                iv_est = float(np.sqrt(total_var_edge / t_hi))
            else:
                idx = int(np.searchsorted(dtes, time_to_expiration_days, side='right')) - 1
                idx = max(0, min(idx, len(dtes) - 2))
                dte_lo = float(dtes[idx])
                dte_hi = float(dtes[idx + 1])
                t_lo, k_min_lo, k_max_lo, _ = self._expiry_smiles[dte_lo]
                t_hi, k_min_hi, k_max_hi, _ = self._expiry_smiles[dte_hi]
                if (
                    target_log_m < min(k_min_lo, k_min_hi)
                    or target_log_m > max(k_max_lo, k_max_hi)
                ):
                    warnings.append("smile_extrapolation_clamped")
                    status = "extrapolated"
                w_lo = float(w_mono[idx])
                w_hi = float(w_mono[idx + 1])
                if w_raw[idx + 1] < w_raw[idx] - 1e-6:
                    warnings.append("calendar_total_variance_inversion_clamped")
                if global_mono_adjusted:
                    warnings.append("calendar_monotonicity_enforced")
                alpha = (target_t - t_lo) / (t_hi - t_lo) if (t_hi - t_lo) > 1e-12 else 0.0
                alpha = max(0.0, min(1.0, alpha))
                total_var = (1.0 - alpha) * w_lo + alpha * w_hi
                used_method = (
                    "svi_total_variance"
                    if "svi_total_variance" in (slice_methods[idx], slice_methods[idx + 1])
                    else "pchip_total_variance"
                )
                if total_var <= 0 or target_t <= 0:
                    return {"iv": None, "status": "unavailable", "warnings": warnings + ["non_positive_total_variance"]}
                iv_est = float(np.sqrt(total_var / target_t))
            return {
                "iv": iv_est,
                "status": status,
                "warnings": warnings,
                "interpolation_space": "total_variance_log_forward_moneyness",
                "interpolation_method": used_method,
            }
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
        # R2-H08: Calendar no-arbitrage check on a common overlapping 21-point log-forward moneyness grid
        # across adjacent expiries (robust when r != 0 shifts F(T) across expiries).
        dtes_sorted = sorted(float(d) for d in self._unique_dtes)
        for i in range(len(dtes_sorted) - 1):
            d_lo, d_hi = dtes_sorted[i], dtes_sorted[i + 1]
            _, k_min_lo, k_max_lo, _ = self._expiry_smiles[d_lo]
            _, k_min_hi, k_max_hi, _ = self._expiry_smiles[d_hi]
            k_overlap_lo = max(k_min_lo, k_min_hi)
            k_overlap_hi = min(k_max_lo, k_max_hi)
            if k_overlap_hi < k_overlap_lo:
                continue
            if (k_overlap_hi - k_overlap_lo) < 1e-8:
                k_grid = np.array([k_overlap_lo], dtype=float)
            else:
                k_grid = np.linspace(k_overlap_lo, k_overlap_hi, 21)
            for kv in k_grid:
                w_lo, _ = self._eval_slice_total_variance(d_lo, float(kv))
                w_hi, _ = self._eval_slice_total_variance(d_hi, float(kv))
                if w_hi < w_lo - 1e-5:
                    cal_violations += 1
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

    def estimate_local_iv_slope_per_dollar(
        self,
        strike: float,
        time_to_expiration_days: float,
        current_stock_price: float,
        rel_bump: float = 0.01,
    ) -> Optional[float]:
        """Estimate local sticky-moneyness slope d(sigma_decimal)/dS for Shadow Delta."""
        if not self._is_fitted or current_stock_price <= 0 or strike <= 0 or time_to_expiration_days <= 0:
            return None
        d_k = max(strike * float(rel_bump), 1e-3)
        iv_up = self.get_iv(strike + d_k, time_to_expiration_days, current_stock_price)
        iv_dn = self.get_iv(max(1e-4, strike - d_k), time_to_expiration_days, current_stock_price)
        if not (math.isfinite(iv_up) and math.isfinite(iv_dn)):
            return None
        d_sigma_dk_strike = (iv_up - iv_dn) / (2.0 * d_k)
        return float(-(strike / current_stock_price) * d_sigma_dk_strike)

    def get_svi_iv(self, strike: float, time_to_expiration_days: float, current_stock_price: float) -> Optional[float]:
        """Evaluate parametric arbitrage-free Raw SVI implied volatility (interpolating w in T across SVI slices)."""
        if not self._is_fitted or not self._svi_params or strike <= 0 or time_to_expiration_days <= 0 or current_stock_price <= 0:
            return None
        valid_dtes = sorted(
            d for d, p in self._svi_params.items()
            if p.get("arbitrage_free") and float(p.get("rmse_iv", 1.0)) <= 0.03
        )
        if not valid_dtes:
            return None
        t_target = float(time_to_expiration_days) / 365.0
        fwd = self._forward_price(current_stock_price, t_target)
        k_val = math.log(float(strike) / fwd)
        w_raw = np.array(
            [float(self.evaluate_svi_total_variance(k_val, self._svi_params[d])) for d in valid_dtes],
            dtype=float,
        )
        w_mono = np.maximum.accumulate(w_raw)
        if len(valid_dtes) == 1 or time_to_expiration_days <= valid_dtes[0]:
            d0 = valid_dtes[0]
            return math.sqrt(max(1e-10, float(w_mono[0])) / (d0 / 365.0))
        if time_to_expiration_days >= valid_dtes[-1]:
            d1 = valid_dtes[-1]
            return math.sqrt(max(1e-10, float(w_mono[-1])) / (d1 / 365.0))
        idx = int(np.searchsorted(valid_dtes, time_to_expiration_days, side='right')) - 1
        idx = max(0, min(idx, len(valid_dtes) - 2))
        d_lo, d_hi = valid_dtes[idx], valid_dtes[idx + 1]
        t_lo, t_hi = d_lo / 365.0, d_hi / 365.0
        w_lo = float(w_mono[idx])
        w_hi = float(w_mono[idx + 1])
        alpha = max(0.0, min(1.0, (t_target - t_lo) / max(t_hi - t_lo, 1e-12)))
        w_interp = (1.0 - alpha) * w_lo + alpha * w_hi
        return math.sqrt(max(1e-10, w_interp) / t_target)

    def build_implied_rnd(
        self,
        time_to_expiration_days: float,
        current_stock_price: float,
        *,
        risk_free_rate: Optional[float] = None,
        dividend_yield: Optional[float] = None,
        borrow_rate: Optional[float] = None,
        num_strikes: int = 41,
    ) -> Dict[str, Any]:
        """Connect fitted smooth SVI/PCHIP surface directly to ExpectedValueEngine.build_butterfly_rnd."""
        if not self._is_fitted or current_stock_price <= 0 or time_to_expiration_days <= 0:
            return {"status": "unavailable", "reason": "surface_not_fitted"}
        from calculation_layer.expected_value_engine import ExpectedValueEngine
        from calculation_layer.module15_black_scholes import BlackScholesCalculator

        r_val = self._risk_free_rate if risk_free_rate is None else float(risk_free_rate)
        q_val = self._dividend_yield if dividend_yield is None else float(dividend_yield)
        b_val = self._borrow_rate if borrow_rate is None else float(borrow_rate)
        t_yr = float(time_to_expiration_days) / 365.0
        lo_m = max(0.50, float(self._unique_moneyness.min()))
        hi_m = min(1.80, float(self._unique_moneyness.max()))
        if hi_m <= lo_m:
            return {"status": "unavailable", "reason": "insufficient_strike_span"}

        strikes = np.linspace(lo_m * current_stock_price, hi_m * current_stock_price, max(9, int(num_strikes)))
        bs = BlackScholesCalculator()
        call_quotes = []
        for k_val in strikes:
            iv_est = self.get_svi_iv(float(k_val), time_to_expiration_days, current_stock_price)
            if iv_est is None or not math.isfinite(iv_est) or iv_est <= 0:
                iv_est = self.get_iv(float(k_val), time_to_expiration_days, current_stock_price)
            if not math.isfinite(iv_est) or iv_est <= 0:
                continue
            c_price = bs.calculate_option_price(
                stock_price=current_stock_price,
                strike_price=float(k_val),
                risk_free_rate=r_val,
                time_to_expiration=t_yr,
                volatility=iv_est,
                option_type='call',
                dividend_yield=q_val,
                borrow_rate=b_val,
                log_validation_warnings=False,
            ).option_price
            call_quotes.append((float(k_val), float(c_price)))

        rnd = ExpectedValueEngine.build_butterfly_rnd(
            call_quotes,
            option_type="call",
            risk_free_rate=r_val,
            horizon_years=t_yr,
        )
        rnd["surface_interpolation_method"] = self._interpolation_method
        return rnd

    def describe(self, current_stock_price: Optional[float] = None, dte: Optional[float] = None) -> Dict[str, Optional[float]]:
        """Return a lightweight serializable summary for downstream modules and reports."""
        summary: Dict[str, Any] = {
            'status': 'available' if self._is_fitted else 'unavailable',
            'fit_mode': self.fit_mode,
            'interpolation_space': 'total_variance_log_forward_moneyness',
            'interpolation_method': self._interpolation_method,
            'data_points': int(len(self.surface_data)) if self.surface_data is not None else 0,
            'unique_dtes': int(len(self._unique_dtes)),
            'unique_moneyness_points': int(len(self._unique_moneyness)),
        }
        if self._is_fitted:
            summary['arbitrage_checks'] = self.check_no_arbitrage()
            if self._svi_params:
                summary['svi_slices'] = {
                    str(int(round(k))): v for k, v in sorted(self._svi_params.items())
                }
                summary['svi_arbitrage_free_slices'] = sum(
                    1 for v in self._svi_params.values() if v.get('arbitrage_free')
                )
                summary['svi_min_g_k'] = round(
                    min(float(v['min_g_k']) for v in self._svi_params.values()), 6
                )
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
                slope = self.estimate_local_iv_slope_per_dollar(current_stock_price, dte, current_stock_price)
                if slope is not None:
                    summary['atm_local_iv_slope_per_dollar'] = round(slope, 6)
            except Exception as exc:
                logger.debug("Failed to describe ATM surface IV: %s", exc)
        return summary
