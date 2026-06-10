import numpy as np
import pandas as pd
from scipy.interpolate import griddata, interp1d, RectBivariateSpline
import logging
from typing import Dict, List, Tuple, Optional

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
        try:
            iv = float(value)
        except (TypeError, ValueError):
            return None
        if not np.isfinite(iv) or iv <= 0:
            return None
        if iv >= 3.0:
            iv = iv / 100.0
        if iv <= 0 or iv >= 3.0:
            return None
        return iv
        
    def fit_surface(self, option_chain_df: pd.DataFrame, current_stock_price: float):
        """
        Fits a 2D Volatility Surface based on the provided option chain.
        
        Args:
            option_chain_df: DataFrame containing ['strike', 'dte' (days to expiry), 'implied_volatility']
            current_stock_price: Current underlying price used for moneyness calculation.
        """
        try:
            valid_df = option_chain_df.copy()
            valid_df['implied_volatility'] = valid_df['implied_volatility'].apply(
                self._normalize_iv_to_decimal
            )
            valid_df = valid_df[
                valid_df['implied_volatility'].notna()
            ].copy()
            
            if len(valid_df) < 5:
                logger.warning("Not enough valid data points to build Volatility Surface.")
                return False
                
            # Use Moneyness (K / S) instead of absolute strike for better interpolation
            valid_df['moneyness'] = valid_df['strike'] / current_stock_price
            valid_df = (
                valid_df
                .groupby(['moneyness', 'dte'], as_index=False)['implied_volatility']
                .median()
                .sort_values(['dte', 'moneyness'])
                .reset_index(drop=True)
            )
            
            # Store data
            self.surface_data = valid_df
            
            # Prepare grid for 2D interpolation
            # We use moneyness and 'dte' (days to expiry)
            self._x_moneyness = valid_df['moneyness'].values
            self._y_dte = valid_df['dte'].values
            self._z_iv = valid_df['implied_volatility'].values
            self._unique_dtes = np.sort(valid_df['dte'].unique())
            self._unique_moneyness = np.sort(valid_df['moneyness'].unique())

            self._smile_interp = None
            self._single_dte = None
            if len(self._unique_dtes) == 1 and len(self._unique_moneyness) >= 2:
                smile_df = (
                    valid_df
                    .groupby('moneyness', as_index=False)['implied_volatility']
                    .median()
                    .sort_values('moneyness')
                )
                self._single_dte = float(self._unique_dtes[0])
                self._smile_interp = interp1d(
                    smile_df['moneyness'].values,
                    smile_df['implied_volatility'].values,
                    kind='linear',
                    bounds_error=False,
                    fill_value=(
                        float(smile_df['implied_volatility'].iloc[0]),
                        float(smile_df['implied_volatility'].iloc[-1]),
                    ),
                    assume_sorted=True,
                )
                self.fit_mode = 'smile_fallback'
            elif len(self._unique_dtes) >= 2:
                self.fit_mode = 'surface'
            else:
                logger.warning("Volatility Surface requires at least 2 unique moneyness points.")
                self.fit_mode = 'unavailable'
                return False
            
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
        if not self._is_fitted or self.surface_data is None:
            logger.warning("Volatility Surface is not fitted. Returning default IV.")
            return 0.20 # Fallback default
            
        try:
            target_moneyness = strike / current_stock_price

            if self.fit_mode == 'smile_fallback' and self._smile_interp is not None:
                return float(self._smile_interp(target_moneyness))
            
            # griddata expects points as (N, 2) array and xi as (1, 2)
            points = np.column_stack((self._x_moneyness, self._y_dte))
            xi = np.array([[target_moneyness, time_to_expiration_days]])
            
            # Perform unstructured 2D interpolation
            interpolated_iv = griddata(
                points=points,
                values=self._z_iv,
                xi=xi,
                method='linear'
            )
            
            # If the point is outside the convex hull, griddata returns nan, fallback to nearest
            if np.isnan(interpolated_iv[0]):
                interpolated_iv = griddata(
                    points=points,
                    values=self._z_iv,
                    xi=xi,
                    method='nearest'
                )
                
            return float(interpolated_iv[0])
        except Exception as e:
            logger.error(f"Error interpolating IV from surface: {e}")
            return float(np.median(self._z_iv)) # Fallback to median IV if error occurs
            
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

    def describe(self, current_stock_price: Optional[float] = None, dte: Optional[float] = None) -> Dict[str, Optional[float]]:
        """Return a lightweight serializable summary for downstream modules and reports."""
        summary: Dict[str, Optional[float]] = {
            'status': 'available' if self._is_fitted else 'unavailable',
            'fit_mode': self.fit_mode,
            'data_points': int(len(self.surface_data)) if self.surface_data is not None else 0,
            'unique_dtes': int(len(self._unique_dtes)),
            'unique_moneyness_points': int(len(self._unique_moneyness)),
        }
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
                summary['atm_surface_iv'] = float(self.get_iv(current_stock_price, dte, current_stock_price))
                summary['atm_surface_iv_percent'] = round(summary['atm_surface_iv'] * 100.0, 2)
            except Exception as exc:
                logger.debug("Failed to describe ATM surface IV: %s", exc)
        return summary
