"""Module 42: HAR-RV + EWMA/GARCH(1,1) volatility forecast & VRP edge engine (Phase 2 / H-18)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from statistics import mean, median
from typing import Any, Dict, Iterable, List, Optional, Tuple

import numpy as np

from calculation_layer.event_volatility_context import build_event_volatility_context
from calculation_layer.volatility_units import decimal_vol, percent_field_to_decimal


def _coerce_float(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        numeric_value = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(numeric_value) or math.isinf(numeric_value):
        return None
    return numeric_value


def _extract_clean_close_series(historical_prices: Any) -> Optional[np.ndarray]:
    """Extract clean finite positive daily close prices as a 1D float numpy array."""
    if historical_prices is None:
        return None
    try:
        if hasattr(historical_prices, "columns") and "Close" in historical_prices.columns:
            raw = historical_prices["Close"].to_numpy(dtype=float)
        elif hasattr(historical_prices, "to_numpy"):
            raw = historical_prices.to_numpy(dtype=float).ravel()
        else:
            raw = np.asarray(list(historical_prices), dtype=float).ravel()
    except Exception:
        return None
    clean = raw[np.isfinite(raw) & (raw > 0.0)]
    return clean if len(clean) >= 30 else None


def fit_har_rv_forecast(
    daily_ann_variances: np.ndarray,
    horizon_trading_days: int = 21,
) -> Optional[Dict[str, Any]]:
    """Corsi (2009) HAR-RV(1d, 5d, 22d) ridge-stabilized linear forecast in variance space."""
    v = np.asarray(daily_ann_variances, dtype=float)
    v = v[np.isfinite(v) & (v >= 0.0)]
    n = len(v)
    if n < 45:
        return None

    h = max(1, min(int(horizon_trading_days), 63))
    # Compute 1d, 5d, 22d rolling mean annualized variances
    v_d = v.copy()
    v_w = np.convolve(v, np.ones(5) / 5.0, mode="full")[:n]
    v_m = np.convolve(v, np.ones(22) / 22.0, mode="full")[:n]

    # Build regression design matrix starting at index 21 up to n - h - 1
    start = 21
    end = n - h
    latest_d = float(v_d[-1])
    latest_w = float(v_w[-1])
    latest_m = float(v_m[-1])
    long_run_var = float(np.mean(v))

    if (end - start) >= 35:
        x_rows = []
        y_vals = []
        for t in range(start, end):
            x_rows.append([1.0, v_d[t], v_w[t], v_m[t]])
            y_vals.append(float(np.mean(v[t + 1 : t + 1 + h])))
        X = np.asarray(x_rows, dtype=float)
        y = np.asarray(y_vals, dtype=float)
        # Small ridge penalty on non-intercept coefficients for stability
        xtx = X.T @ X
        reg = np.diag([0.0, 1e-5, 1e-5, 1e-5])
        try:
            beta = np.linalg.solve(xtx + reg, X.T @ y)
            # Enforce non-negative autoregressive slopes (fallback to canonical Corsi if degenerate)
            if np.all(np.isfinite(beta)) and beta[0] >= 0.0 and beta[1] >= -0.05 and beta[2] >= -0.05 and beta[3] >= -0.05:
                b0 = max(0.0, float(beta[0]))
                bd = max(0.0, float(beta[1]))
                bw = max(0.0, float(beta[2]))
                bm = max(0.0, float(beta[3]))
                pred_var = b0 + bd * latest_d + bw * latest_w + bm * latest_m
                fit_mode = "ols_ridge_har_rv"
            else:
                b0, bd, bw, bm = 0.08 * long_run_var, 0.25, 0.35, 0.32
                pred_var = b0 + bd * latest_d + bw * latest_w + bm * latest_m
                fit_mode = "canonical_corsi_weights"
        except np.linalg.LinAlgError:
            b0, bd, bw, bm = 0.08 * long_run_var, 0.25, 0.35, 0.32
            pred_var = b0 + bd * latest_d + bw * latest_w + bm * latest_m
            fit_mode = "canonical_corsi_weights"
    else:
        b0, bd, bw, bm = 0.08 * long_run_var, 0.25, 0.35, 0.32
        pred_var = b0 + bd * latest_d + bw * latest_w + bm * latest_m
        fit_mode = "canonical_corsi_weights"

    pred_var = float(min(25.0, max(1e-4, pred_var)))
    return {
        "forecast_vol": math.sqrt(pred_var),
        "forecast_variance": pred_var,
        "fit_mode": fit_mode,
        "horizon_trading_days": h,
        "betas": {
            "beta_0": round(float(b0), 6),
            "beta_d": round(float(bd), 4),
            "beta_w": round(float(bw), 4),
            "beta_m": round(float(bm), 4),
        },
        "latest_rv_1d": round(math.sqrt(max(1e-8, latest_d)), 4),
        "latest_rv_5d": round(math.sqrt(max(1e-8, latest_w)), 4),
        "latest_rv_22d": round(math.sqrt(max(1e-8, latest_m)), 4),
    }


def fit_ewma_garch_forecast(
    daily_log_returns: np.ndarray,
    horizon_trading_days: int = 21,
) -> Optional[Dict[str, Any]]:
    """Stationary GARCH(1,1) multi-step mean-reverting variance forecast + RiskMetrics EWMA."""
    r = np.asarray(daily_log_returns, dtype=float)
    r = r[np.isfinite(r)]
    if len(r) < 30:
        return None

    r_centered = r - float(np.mean(r))
    sq = r_centered * r_centered
    long_run_daily_var = float(np.mean(sq))
    if not math.isfinite(long_run_daily_var) or long_run_daily_var <= 1e-12:
        return None

    # RiskMetrics EWMA (lambda = 0.94)
    lam = 0.94
    ewma_var = long_run_daily_var
    for r2 in sq:
        ewma_var = lam * ewma_var + (1.0 - lam) * float(r2)
    ewma_ann_vol = math.sqrt(max(1e-4, min(25.0, ewma_var * 252.0)))

    # C-03: Stationary GARCH(1,1) QML without lookahead bias:
    # Evaluate NLL at h_t in F_{t-1} BEFORE updating h_{t+1} with r_t^2.
    alpha, beta = 0.05, 0.88
    if len(sq) >= 80:
        best_nll = float("inf")
        for a_cand in (0.01, 0.03, 0.05, 0.08, 0.11, 0.14):
            for b_cand in (0.75, 0.82, 0.88, 0.92, 0.95):
                if a_cand + b_cand >= 0.985:
                    continue
                omega = (1.0 - a_cand - b_cand) * long_run_daily_var
                h_t = long_run_daily_var
                nll = 0.0
                for r2 in sq:
                    nll += math.log(h_t) + float(r2) / h_t
                    h_t = max(1e-12, omega + a_cand * float(r2) + b_cand * h_t)
                if nll < best_nll:
                    best_nll = nll
                    alpha, beta = a_cand, b_cand

    persistence = alpha + beta
    omega = (1.0 - persistence) * long_run_daily_var
    h_t = long_run_daily_var
    for r2 in sq:
        h_t = max(1e-12, omega + alpha * float(r2) + beta * h_t)
    # After iterating through all sq[0..T-1], h_t IS already the 1-step-ahead conditional variance sigma_{T+1}^2!
    h_next = h_t

    # Exact closed-form H-step average variance under GARCH(1,1)
    H = max(1, int(horizon_trading_days))
    if persistence < 0.9999:
        decay_factor = (1.0 - (persistence ** H)) / (H * (1.0 - persistence))
    else:
        decay_factor = 1.0
    avg_daily_var_h = long_run_daily_var + decay_factor * (h_next - long_run_daily_var)
    garch_ann_var = float(min(25.0, max(1e-4, avg_daily_var_h * 252.0)))

    return {
        "forecast_vol": math.sqrt(garch_ann_var),
        "forecast_variance": garch_ann_var,
        "ewma_vol": ewma_ann_vol,
        "long_run_vol": round(math.sqrt(max(1e-4, min(25.0, long_run_daily_var * 252.0))), 6),
        "alpha": alpha,
        "beta": beta,
        "persistence": round(persistence, 4),
        "horizon_trading_days": H,
    }


@dataclass
class VolatilityForecastResult:
    status: str
    forecast_horizon_days: int
    forecast_volatility: Optional[float]
    forecast_volatility_percent: Optional[float]
    confidence: Optional[str]
    model_name: str
    components: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "status": self.status,
            "forecast_horizon_days": self.forecast_horizon_days,
            "forecast_volatility": (
                round(self.forecast_volatility, 6)
                if self.forecast_volatility is not None else None
            ),
            "forecast_volatility_percent": (
                round(self.forecast_volatility_percent, 2)
                if self.forecast_volatility_percent is not None else None
            ),
            "confidence": self.confidence,
            "model_name": self.model_name,
            "vrp_edge_decimal": self.components.get("vrp_edge_decimal"),
            "vrp_edge_vol_pts": self.components.get("vrp_edge_vol_pts"),
            "vrp_ratio": self.components.get("vrp_ratio"),
            "vrp_regime": self.components.get("vrp_regime"),
            "components": self.components,
        }


class VolatilityForecastEnsemble:
    """Realized-based HAR-RV + EWMA/GARCH(1,1) volatility forecaster with variance-additive event jump & VRP."""

    def __init__(self, forecast_horizon_days: int = 30) -> None:
        self.forecast_horizon_days = max(1, int(forecast_horizon_days))

    def forecast(
        self,
        *,
        current_iv: Optional[float] = None,
        module18: Optional[Dict[str, Any]] = None,
        volatility_surface: Optional[Dict[str, Any]] = None,
        surface_context: Optional[Dict[str, Any]] = None,
        module27: Optional[Dict[str, Any]] = None,
        current_price: Optional[float] = None,
        earnings_date: Optional[str] = None,
        valuation_date: Optional[str] = None,
        underlying_type: str = "equity",
        event_volatility: Optional[Dict[str, Any]] = None,
        historical_prices: Optional[Any] = None,
        realized_variance_series: Optional[Any] = None,
        historical_earnings_moves_percent: Optional[Iterable[float]] = None,
        term_structure_points: Optional[Iterable[Tuple[float, float]]] = None,
    ) -> Dict[str, Any]:
        module18 = module18 or {}
        estimators = module18.get("realized_volatility_estimators") or module18.get("hv_results") or {}

        realized_inputs: Dict[str, float] = {}
        if isinstance(estimators, dict):
            for estimator_name, payload in estimators.items():
                value = None
                if isinstance(payload, dict):
                    value = decimal_vol(payload.get("historical_volatility"))
                    if value is None:
                        value = percent_field_to_decimal(payload.get("historical_volatility_percent"))
                else:
                    value = decimal_vol(payload)
                if value is not None and value > 0:
                    realized_inputs[str(estimator_name)] = value

        hv_primary = decimal_vol(module18.get("historical_volatility"))
        primary_name = str(module18.get("primary_estimator") or "close_to_close")
        if hv_primary is not None and hv_primary > 0 and primary_name not in realized_inputs:
            realized_inputs[primary_name] = hv_primary
        realized_values = list(realized_inputs.values())
        realized_anchor = median(realized_values) if realized_values else None

        # 1. Fit true realized time-series models (HAR-RV + EWMA/GARCH(1,1)) when price history is supplied
        h_trading = max(1, int(round(self.forecast_horizon_days * 252.0 / 365.0)))
        har_result = None
        garch_result = None
        har_rv_input_source = "unavailable"
        closes = _extract_clean_close_series(historical_prices)
        daily_rv = np.array([], dtype=float)
        log_ret = np.array([], dtype=float)
        if closes is not None:
            log_ret = np.diff(np.log(closes))
            daily_rv = (log_ret ** 2) * 252.0

        intraday_rv = np.array([], dtype=float)
        if realized_variance_series is not None:
            try:
                cand_rv = np.asarray(list(realized_variance_series), dtype=float)
                intraday_rv = cand_rv[np.isfinite(cand_rv) & (cand_rv >= 0.0)]
            except Exception:
                intraday_rv = np.array([], dtype=float)

        # R2-C02: Never let a short (e.g. 21-day) 5m RV series kill HAR-RV (requires >= 45 days).
        # Splice intraday RV onto the tail of the daily squared-return series when 0 < len < 45.
        rv_arr = np.array([], dtype=float)
        if len(intraday_rv) >= 45:
            rv_arr = intraday_rv
            har_rv_input_source = "intraday_rv_only"
        elif len(intraday_rv) > 0 and len(daily_rv) >= 45:
            rv_arr = daily_rv.copy()
            n_replace = min(len(intraday_rv), len(rv_arr))
            rv_arr[-n_replace:] = intraday_rv[-n_replace:]
            har_rv_input_source = "daily_spliced_with_intraday_rv"
        elif len(daily_rv) > 0:
            rv_arr = daily_rv
            har_rv_input_source = "daily_squared_returns"
        elif len(intraday_rv) > 0:
            rv_arr = intraday_rv
            har_rv_input_source = "intraday_rv_only"

        if len(rv_arr) >= 45:
            har_result = fit_har_rv_forecast(rv_arr, horizon_trading_days=h_trading)
        if len(log_ret) > 0:
            garch_result = fit_ewma_garch_forecast(log_ret, horizon_trading_days=h_trading)

        iv_decimal = decimal_vol(current_iv)

        smile_context = volatility_surface or {}
        curve_regime = str(
            smile_context.get("curve_regime")
            or ((module27 or {}).get("volatility_curve_context") or {}).get("curve_regime")
            or "unavailable"
        ).lower()
        smile_anchor = percent_field_to_decimal(
            smile_context.get("atm_iv_percent")
            if smile_context.get("atm_iv_percent") is not None
            else smile_context.get("atm_iv")
        )

        surface_summary = surface_context or {}
        surface_anchor = decimal_vol(surface_summary.get("atm_surface_iv"))
        if surface_anchor is None:
            surface_anchor = percent_field_to_decimal(surface_summary.get("atm_surface_iv_percent"))
        surface_fit_mode = str(surface_summary.get("fit_mode") or "unavailable").lower()
        surface_warnings = list(surface_summary.get("atm_surface_iv_warnings") or [])
        surface_query_status = str(surface_summary.get("atm_surface_iv_status") or "").lower()
        surface_query_dte = _coerce_float(surface_summary.get("atm_surface_iv_dte"))
        if (
            surface_query_status == "smile_only"
            and surface_query_dte is not None
            and not math.isclose(surface_query_dte, float(self.forecast_horizon_days), abs_tol=1.0)
        ):
            surface_warnings.append("surface_query_maturity_mismatch")
        if surface_query_status in {"unavailable", "extrapolated"} or "term_structure_unavailable_single_expiry" in surface_warnings:
            surface_anchor = None
        if "surface_query_maturity_mismatch" in surface_warnings:
            surface_anchor = None

        module27_context = module27 or {}
        expiry_recommendation = {}
        if isinstance(module27_context.get("strategy_results"), dict):
            strategy_results = module27_context.get("strategy_results") or {}
            for strategy_key in ("long_call", "long_put", "short_call", "short_put"):
                strategy_payload = strategy_results.get(strategy_key) or {}
                rec = strategy_payload.get("recommendation") or {}
                if rec.get("best_expiration"):
                    expiry_recommendation = rec
                    break

        # Diagnostic term/surface bias signals (preserved for downstream telemetry)
        expiry_bias = 0.0
        variance_ratio = _coerce_float((module18.get("iv_hv_comparison") or {}).get("iv_hv_ratio"))
        if variance_ratio is not None:
            if variance_ratio >= 1.2:
                expiry_bias -= 0.01
            elif variance_ratio <= 0.85:
                expiry_bias += 0.01

        if curve_regime == "inverted":
            expiry_bias -= 0.005
        elif curve_regime == "upward_sloping":
            expiry_bias += 0.005

        if surface_anchor is not None and iv_decimal is not None:
            surface_gap = iv_decimal - surface_anchor
            if surface_gap >= 0.04:
                expiry_bias -= 0.006
            elif surface_gap <= -0.04:
                expiry_bias += 0.006
        else:
            surface_gap = None

        # 2. Continuous realized volatility forecast (NO circular IV mixing!)
        continuous_realized_vol: Optional[float] = None
        continuous_source = "unavailable"
        if har_result is not None and garch_result is not None:
            cont_var = 0.60 * har_result["forecast_variance"] + 0.40 * garch_result["forecast_variance"]
            continuous_realized_vol = math.sqrt(max(1e-4, cont_var))
            continuous_source = "har_rv_garch11_variance_ensemble"
        elif har_result is not None:
            continuous_realized_vol = float(har_result["forecast_vol"])
            continuous_source = "har_rv"
        elif garch_result is not None:
            continuous_realized_vol = float(garch_result["forecast_vol"])
            continuous_source = "garch11_ewma"
        elif realized_anchor is not None:
            continuous_realized_vol = float(realized_anchor)
            continuous_source = "module18_realized_median"

        # 3. Event volatility context + variance-additive jump overlay
        event_module = event_volatility or {}
        event_context = event_module.get("event_context") if isinstance(event_module, dict) else None
        if not isinstance(event_context, dict) or not event_context:
            event_context = build_event_volatility_context(
                earnings_date=earnings_date,
                valuation_date=valuation_date,
                days_to_expiration=self.forecast_horizon_days,
                current_iv=iv_decimal,
                atm_iv_percent=smile_context.get("atm_iv_percent"),
                underlying_type=underlying_type,
                term_structure_points=term_structure_points,
                baseline_vol=continuous_realized_vol,
            )

        event_vol_shift = 0.0
        event_jump_variance = 0.0
        event_jump_source = "none"
        hist_quarters_count: Optional[int] = None
        hist_8q_rms_pct: Optional[float] = None
        passes_event = bool(event_context.get("passes_through_event"))
        if passes_event:
            event_vol_shift = float(event_context.get("expected_crush_bias") or 0.0)
            # Prefer empirical historical earnings move variance over implied jump (H-11: keep negative moves!)
            cleaned_hist_moves: List[float] = []
            for raw_m in (historical_earnings_moves_percent or ()):
                m_val = _coerce_float(raw_m)
                if m_val is not None:
                    cleaned_hist_moves.append(abs(m_val) / 100.0)
            if cleaned_hist_moves:
                recent = cleaned_hist_moves[-8:]
                event_jump_variance = float(mean(m * m for m in recent))
                event_jump_source = "historical_earnings_rms_variance"
                hist_quarters_count = len(recent)
                hist_8q_rms_pct = round(math.sqrt(event_jump_variance) * 100.0, 2)
                if isinstance(event_context, dict):
                    event_context = dict(event_context)
                    event_context["historical_quarters_count"] = hist_quarters_count
                    event_context["historical_8q_rms_move_percent"] = hist_8q_rms_pct
            else:
                fwd_decomp = event_context.get("forward_variance_decomposition") or {}
                fwd_jvar = _coerce_float(fwd_decomp.get("implied_jump_variance"))
                if fwd_jvar is not None and fwd_jvar > 0:
                    event_jump_variance = fwd_jvar
                    event_jump_source = "forward_variance_implied_jump"

        # 4. Combine continuous forecast + event jump via variance additivity
        t_horizon_years = max(float(self.forecast_horizon_days) / 365.0, 1.0 / 365.0)
        forecast_vol: Optional[float] = None
        model_name = "har_rv_garch_vrp_v2"
        if continuous_realized_vol is not None:
            total_ann_var = (continuous_realized_vol ** 2) + (event_jump_variance / t_horizon_years)
            forecast_vol = max(0.01, math.sqrt(max(1e-4, total_ann_var)))
        else:
            # IV-only fallback when zero realized inputs exist: strip event crush additively if present
            iv_only = iv_decimal or smile_anchor or surface_anchor
            if iv_only is not None:
                forecast_vol = max(0.01, float(iv_only) + event_vol_shift)
                continuous_source = "iv_only_fallback_no_realized"
                model_name = "iv_fallback_no_realized"

        # 5. Compute testable Volatility Risk Premium edge: VRP_edge = sigma_IV_market - sigma_hat_total
        market_iv_clean = iv_decimal if iv_decimal is not None else (surface_anchor or smile_anchor)
        vrp_edge_decimal: Optional[float] = None
        vrp_edge_vol_pts: Optional[float] = None
        vrp_ratio: Optional[float] = None
        vrp_regime = "unavailable"
        if (
            market_iv_clean is not None
            and forecast_vol is not None
            and forecast_vol > 0
            and continuous_realized_vol is not None
        ):
            vrp_edge_decimal = float(market_iv_clean) - float(forecast_vol)
            vrp_edge_vol_pts = vrp_edge_decimal * 100.0
            vrp_ratio = float(market_iv_clean) / float(forecast_vol)
            if vrp_edge_vol_pts >= 3.0 and vrp_ratio >= 1.12:
                vrp_regime = "rich_iv_sell_vol_edge"
            elif vrp_edge_vol_pts <= -2.0 and vrp_ratio <= 0.90:
                vrp_regime = "cheap_iv_buy_vol_edge"
            else:
                vrp_regime = "fair_vol"

        components = {
            "realized_anchor_method": "median_of_named_estimators_primary_once",
            "realized_estimator_inputs": dict(realized_inputs),
            "realized_anchor": round(realized_anchor, 6) if realized_anchor is not None else None,
            "continuous_realized_forecast": round(continuous_realized_vol, 6) if continuous_realized_vol is not None else None,
            "continuous_forecast_source": continuous_source,
            "har_rv": har_result,
            "garch_ewma": garch_result,
            "event_jump_variance": round(event_jump_variance, 8),
            "event_jump_source": event_jump_source,
            "historical_quarters_count": hist_quarters_count,
            "historical_8q_rms_move_percent": hist_8q_rms_pct,
            "current_iv": round(iv_decimal, 6) if iv_decimal is not None else None,
            "smile_anchor": round(smile_anchor, 6) if smile_anchor is not None else None,
            "surface_anchor": round(surface_anchor, 6) if surface_anchor is not None else None,
            "surface_fit_mode": surface_fit_mode,
            "surface_query_status": surface_query_status or None,
            "surface_query_dte": surface_query_dte,
            "surface_warnings": surface_warnings,
            "surface_gap": round(surface_gap, 6) if surface_gap is not None else None,
            "variance_ratio": round(variance_ratio, 4) if variance_ratio is not None else None,
            "curve_regime": curve_regime,
            "expiry_bias": round(expiry_bias, 6),
            "event_vol_shift": round(event_vol_shift, 6),
            "vrp_edge_decimal": round(vrp_edge_decimal, 6) if vrp_edge_decimal is not None else None,
            "vrp_edge_vol_pts": round(vrp_edge_vol_pts, 2) if vrp_edge_vol_pts is not None else None,
            "vrp_ratio": round(vrp_ratio, 4) if vrp_ratio is not None else None,
            "vrp_regime": vrp_regime,
            "har_rv_input_source": har_rv_input_source,
            "expiration_context": expiry_recommendation or None,
            "event_volatility_context": event_context,
            "event_vol_crush_module": event_module if event_module else None,
        }

        if forecast_vol is None:
            return VolatilityForecastResult(
                status="unavailable",
                forecast_horizon_days=self.forecast_horizon_days,
                forecast_volatility=None,
                forecast_volatility_percent=None,
                confidence=None,
                model_name=model_name,
                components=components,
            ).to_dict()

        # Confidence scoring based on model agreement (HAR vs GARCH / realized estimator dispersion)
        model_vols = [
            v for v in (
                har_result["forecast_vol"] if har_result else None,
                garch_result["forecast_vol"] if garch_result else None,
                realized_anchor,
            )
            if v is not None and v > 0
        ]
        confidence_score: Optional[float] = None
        if len(model_vols) >= 2:
            spread = max(model_vols) - min(model_vols)
            confidence_score = max(0.0, 1.0 - min(0.85, spread / max(median(model_vols), 1e-4)))
        elif realized_values:
            spread = max(realized_values) - min(realized_values)
            confidence_score = max(0.0, 1.0 - min(0.9, spread / max(median(realized_values), 1e-4)))

        if confidence_score is None:
            confidence = None
        elif confidence_score >= 0.75:
            confidence = "High"
        elif confidence_score >= 0.50:
            confidence = "Medium"
        else:
            confidence = "Low"

        return VolatilityForecastResult(
            status="available",
            forecast_horizon_days=self.forecast_horizon_days,
            forecast_volatility=forecast_vol,
            forecast_volatility_percent=forecast_vol * 100.0,
            confidence=confidence,
            model_name=model_name,
            components=components,
        ).to_dict()
