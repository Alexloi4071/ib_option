"""Event-volatility helpers with forward-variance jump extraction (Phase 2 / H-17)."""

from __future__ import annotations

import math
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional, Tuple
from zoneinfo import ZoneInfo

from calculation_layer.volatility_units import decimal_vol, percent_vol

_ET_TZ = ZoneInfo("America/New_York")


def _finite_positive(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return num if (math.isfinite(num) and num > 0.0) else None


def parse_optional_date(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None

    text = str(value).strip().replace("/", "-")
    if not text:
        return None

    candidates = [text]
    if "T" in text:
        candidates.append(text.split("T", 1)[0])
    if " " in text:
        candidates.append(text.split(" ", 1)[0])
    if len(text) >= 10:
        candidates.append(text[:10])

    seen = set()
    for candidate in candidates:
        candidate = candidate.strip()
        if not candidate or candidate in seen:
            continue
        seen.add(candidate)
        try:
            return datetime.strptime(candidate, "%Y-%m-%d")
        except ValueError:
            continue
    return None


def extract_forward_variance_event_jump(
    *,
    term_structure_points: Optional[Iterable[Tuple[float, float]]] = None,
    days_to_event: int,
    target_dte: int,
    target_iv_decimal: Optional[float] = None,
    baseline_vol_decimal: Optional[float] = None,
    earnings_session: Optional[str] = None,
) -> Dict[str, Any]:
    """Extract single-event implied jump variance from bracketing expiry total variances.

    Formula (Sinclair / Gatheral):
      W(T) = sigma(T)^2 * T
      sigma_jump^2 = max(0, W_2 - W_1 - sigma_base^2 * (T_2 - T_1))
      W_post(T) = max(eps, W_pre(T) - sigma_jump^2 - sigma_base^2 * t_event)
      sigma_post(T) = sqrt(W_post(T) / (T - t_event))
    """
    pts: List[Tuple[float, float]] = []
    for item in (term_structure_points or ()):
        try:
            dte_i = _finite_positive(item[0])
            iv_i = decimal_vol(item[1])
        except (TypeError, IndexError):
            continue
        if dte_i is not None and iv_i is not None and iv_i > 0:
            pts.append((dte_i, iv_i))

    # Deduplicate by DTE (median IV if duplicate) and sort ascending
    by_dte: Dict[float, List[float]] = {}
    for dte_i, iv_i in pts:
        by_dte.setdefault(round(dte_i, 4), []).append(iv_i)
    ordered = sorted((d, sorted(vs)[len(vs) // 2]) for d, vs in by_dte.items())

    t_event = max(0.0, float(days_to_event)) / 365.0
    t_target = float(target_dte) / 365.0 if target_dte > 0 else 0.0
    if t_target <= 0 or days_to_event < 0 or days_to_event > target_dte:
        return {"status": "not_applicable", "basis": "not_applicable"}

    session_norm = str(earnings_session or "unknown").strip().lower()
    # M-03 & R2-M07: If earnings is AMC on expiration day (days_to_event == target_dte),
    # the option expires at 16:00 ET BEFORE the release, so event crush is not applicable.
    if session_norm == "amc" and abs(float(days_to_event) - float(target_dte)) <= 1e-9:
        return {"status": "not_applicable", "basis": "not_applicable"}
    if session_norm == "amc":
        pre_pts = [(d, iv) for d, iv in ordered if d <= days_to_event]
        post_pts = [(d, iv) for d, iv in ordered if d > days_to_event]
    else:
        pre_pts = [(d, iv) for d, iv in ordered if d < max(days_to_event, 0.5)]
        post_pts = [(d, iv) for d, iv in ordered if d >= max(days_to_event, 0.5)]

    base_vol = _finite_positive(baseline_vol_decimal)
    jump_variance: Optional[float] = None
    source_detail = "unavailable"

    if post_pts:
        d2, iv2 = post_pts[0]
        t2 = d2 / 365.0
        w2 = iv2 * iv2 * t2
        if pre_pts:
            d1, iv1 = pre_pts[-1]
            t1 = d1 / 365.0
            w1 = iv1 * iv1 * t1
            # Prefer diffusive variance estimated from two post-event slices if available
            if len(post_pts) >= 2:
                d3, iv3 = post_pts[1]
                t3 = d3 / 365.0
                w3 = iv3 * iv3 * t3
                fwd_var_post = (w3 - w2) / max(t3 - t2, 1e-9)
                if fwd_var_post > 1e-6:
                    base_vol = math.sqrt(fwd_var_post)
            if base_vol is None:
                base_vol = iv1
            jump_variance = max(0.0, w2 - w1 - (base_vol * base_vol) * max(0.0, t2 - t1))
            source_detail = "bracketing_pre_post_expiries"
        else:
            # Event happens before the earliest listed expiry
            if len(post_pts) >= 2:
                d3, iv3 = post_pts[1]
                t3 = d3 / 365.0
                w3 = iv3 * iv3 * t3
                fwd_var_post = (w3 - w2) / max(t3 - t2, 1e-9)
                if fwd_var_post > 1e-6:
                    base_vol = math.sqrt(fwd_var_post)
            if base_vol is not None:
                jump_variance = max(0.0, w2 - (base_vol * base_vol) * t2)
                source_detail = "post_event_term_structure_forward_variance"

    # Fallback when no multi-expiry points were supplied, but we have target_iv and baseline_vol
    target_iv = _finite_positive(target_iv_decimal)
    if jump_variance is None and target_iv is not None and base_vol is not None:
        w_target = target_iv * target_iv * t_target
        jump_variance = max(0.0, w_target - (base_vol * base_vol) * t_target)
        source_detail = "single_expiry_vs_baseline_vol"

    if jump_variance is None:
        return {"status": "unavailable", "basis": "insufficient_term_structure"}

    jump_std = math.sqrt(max(0.0, jump_variance))
    # Expected 1-day |return| ≈ sqrt(2/pi) * sigma_jump ≈ 0.7979 * sigma_jump
    implied_straddle_move = math.sqrt(2.0 / math.pi) * jump_std

    # Compute exact post-event IV for target_dte
    sigma_pre = target_iv
    if sigma_pre is None and post_pts:
        # Interpolate target total variance linearly across post_pts if available
        if len(post_pts) >= 2:
            d_arr = [d for d, _ in post_pts]
            w_arr = [iv * iv * (d / 365.0) for d, iv in post_pts]
            if target_dte <= d_arr[0]:
                w_est = w_arr[0]
            elif target_dte >= d_arr[-1]:
                w_est = w_arr[-1]
            else:
                w_est = w_arr[0]
                for i in range(len(d_arr) - 1):
                    if d_arr[i] <= target_dte <= d_arr[i + 1]:
                        alpha = (target_dte - d_arr[i]) / max(d_arr[i + 1] - d_arr[i], 1e-9)
                        w_est = (1.0 - alpha) * w_arr[i] + alpha * w_arr[i + 1]
                        break
            sigma_pre = math.sqrt(max(1e-8, w_est) / t_target)
        else:
            d2, iv2 = post_pts[0]
            sigma_pre = math.sqrt(max(1e-8, (base_vol or iv2) ** 2 * t_target + jump_variance) / t_target)

    post_iv: Optional[float] = None
    expected_crush_bias: Optional[float] = None
    post_event_remaining_negligible = False
    if sigma_pre is not None and sigma_pre > 0:
        w_pre = sigma_pre * sigma_pre * t_target
        # C-02: When days_to_event == target_dte (same-day expiry after BMO release),
        # remaining post-event time is negligible; never divide 1e-8 by 1/365 to fabricate 0.19% IV.
        if days_to_event >= target_dte:
            post_event_remaining_negligible = True
            if base_vol is not None and base_vol > 0:
                post_iv = min(sigma_pre, float(base_vol))
            else:
                post_iv = math.sqrt(max(1e-8, w_pre - min(0.80 * w_pre, jump_variance)) / t_target)
            expected_crush_bias = min(0.0, post_iv - sigma_pre)
        else:
            t_post = max(t_target - t_event, 1.0 / 365.0)
            diffusive_elapsed = ((base_vol if base_vol is not None else sigma_pre) ** 2) * min(t_event, t_target)
            w_post = max(1e-8, w_pre - jump_variance - diffusive_elapsed)
            post_iv = math.sqrt(w_post / t_post)
            if base_vol is not None and base_vol > 0:
                post_iv = max(post_iv, min(sigma_pre, base_vol * 0.5))
            expected_crush_bias = min(0.0, post_iv - sigma_pre)

    return {
        "status": "available",
        "basis": "forward_variance_term_structure",
        "extraction_method": source_detail,
        "baseline_diffusive_vol": round(base_vol, 6) if base_vol is not None else None,
        "implied_jump_variance": round(jump_variance, 8),
        "implied_jump_std_decimal": round(jump_std, 6),
        "implied_jump_std_percent": round(jump_std * 100.0, 2),
        "implied_straddle_move_percent": round(implied_straddle_move * 100.0, 2),
        "pre_event_iv_decimal": round(sigma_pre, 6) if sigma_pre is not None else None,
        "post_event_iv_decimal": round(post_iv, 6) if post_iv is not None else None,
        "post_event_remaining_time_negligible": post_event_remaining_negligible,
        "expected_crush_bias": round(expected_crush_bias, 6) if expected_crush_bias is not None else None,
    }


def build_event_volatility_context(
    *,
    earnings_date: Optional[str],
    valuation_date: Optional[str],
    days_to_expiration: Optional[int],
    current_iv: Optional[float] = None,
    atm_iv_percent: Optional[float] = None,
    underlying_type: str = "equity",
    earnings_session: Optional[str] = None,
    term_structure_points: Optional[Iterable[Tuple[float, float]]] = None,
    baseline_vol: Optional[float] = None,
) -> Dict[str, Any]:
    context: Dict[str, Any] = {
        "status": "unavailable",
        "has_event": False,
        "event_type": None,
        "earnings_date": earnings_date,
        "earnings_session": str(earnings_session or "unknown").strip().lower() or "unknown",
        "valuation_date": valuation_date,
        "days_to_event": None,
        "event_within_expiry": False,
        "passes_through_event": False,
        "pre_event_window": False,
        "event_window_severity": "none",
        "vol_crush_risk": "none",
        "event_iv_richness": None,
        "expected_crush_bias": None,
        "expected_crush_basis": "unavailable",
        "forward_variance_decomposition": None,
    }

    if underlying_type != "equity" or not earnings_date:
        return context

    earnings_dt = parse_optional_date(earnings_date)
    valuation_dt = parse_optional_date(valuation_date) or datetime.now(_ET_TZ).replace(tzinfo=None)
    if not earnings_dt:
        return context

    days_to_event = (earnings_dt.date() - valuation_dt.date()).days
    session_norm = str(earnings_session or "unknown").strip().lower()

    # H-17: Do NOT coerce days_to_expiration=None into 0
    if days_to_expiration is None or isinstance(days_to_expiration, bool):
        dte: Optional[int] = None
    else:
        try:
            dte_f = float(days_to_expiration)
            dte = int(dte_f) if (math.isfinite(dte_f) and dte_f >= 0) else None
        except (TypeError, ValueError):
            dte = None

    # H-17: Handle BMO / AMC / 0DTE timing accurately
    if dte is None:
        event_within_expiry = False
        passes_through_event = False
    elif days_to_event < 0:
        event_within_expiry = False
        passes_through_event = False
    elif days_to_event == 0 and dte == 0:
        # BMO already released before RTH open; AMC releases after 16:00 ET expiry
        event_within_expiry = session_norm not in {"bmo", "amc"}
        passes_through_event = False
    elif days_to_event == dte and session_norm == "amc":
        # Event after market close on expiry day occurs AFTER standard option expiry
        event_within_expiry = False
        passes_through_event = False
    else:
        event_within_expiry = 0 <= days_to_event <= dte
        passes_through_event = event_within_expiry and dte > 0

    if days_to_event < 0:
        severity = "past"
        crush_risk = "none"
    elif days_to_event <= 1:
        severity = "imminent"
        crush_risk = "extreme"
    elif days_to_event <= 3:
        severity = "near_term"
        crush_risk = "high"
    elif days_to_event <= 7:
        severity = "front_week"
        crush_risk = "medium"
    elif days_to_event <= 14:
        severity = "front_cycle"
        crush_risk = "moderate"
    else:
        severity = "distant"
        crush_risk = "low" if event_within_expiry else "none"

    # Strict finite/non-bool validation for IV anchor (H-17: NaN must never become 'contained')
    iv_anchor = _finite_positive(atm_iv_percent)
    iv_decimal = None
    if iv_anchor is not None:
        iv_decimal = iv_anchor / 100.0
    elif current_iv is not None and not isinstance(current_iv, bool):
        parsed_curr = _finite_positive(current_iv)
        if parsed_curr is not None:
            iv_anchor = percent_vol(parsed_curr, explicit_decimal=True)
            iv_decimal = (iv_anchor / 100.0) if iv_anchor is not None else None

    event_iv_richness = None
    expected_crush_bias = None
    expected_crush_basis = "not_applicable" if dte is not None else "unavailable"
    fwd_decomp = None

    if passes_through_event and dte is not None and dte > 0:
        if iv_anchor is not None:
            if iv_anchor >= 55:
                event_iv_richness = "very_rich"
            elif iv_anchor >= 40:
                event_iv_richness = "rich"
            elif iv_anchor >= 28:
                event_iv_richness = "moderate"
            else:
                event_iv_richness = "contained"

        # Primary engine: Forward-Variance Jump Extraction
        fwd_decomp = extract_forward_variance_event_jump(
            term_structure_points=term_structure_points,
            days_to_event=days_to_event,
            target_dte=dte,
            target_iv_decimal=iv_decimal,
            baseline_vol_decimal=decimal_vol(baseline_vol) if baseline_vol is not None else None,
            earnings_session=session_norm,
        )
        if fwd_decomp.get("status") == "available" and fwd_decomp.get("expected_crush_bias") is not None:
            expected_crush_bias = float(fwd_decomp["expected_crush_bias"])
            expected_crush_basis = "forward_variance_term_structure"
        else:
            # C-02: Variance-consistent fallback with MATCHED numerator/denominator horizon t_target:
            # sigma_post = sqrt(max(eps, w_pre - sigma_jump^2) / t_target) < sigma_pre strictly.
            t_target = float(dte) / 365.0
            fallback_jump_std = 0.055 if iv_anchor and iv_anchor >= 40 else 0.035
            fallback_jump_var = fallback_jump_std ** 2
            sigma_pre = iv_decimal if iv_decimal is not None else 0.30
            w_pre = sigma_pre * sigma_pre * t_target
            w_diffusive_only = max(1e-8, w_pre - min(0.65 * w_pre, fallback_jump_var))
            sigma_post = math.sqrt(w_diffusive_only / t_target)
            expected_crush_bias = min(0.0, sigma_post - sigma_pre)
            expected_crush_basis = (
                "event_timing_and_iv_heuristic" if iv_anchor is not None
                else "event_timing_heuristic"
            )

    context.update(
        {
            "status": "available",
            "has_event": True,
            "event_type": "earnings",
            "days_to_event": days_to_event,
            "event_within_expiry": event_within_expiry,
            "passes_through_event": passes_through_event,
            "pre_event_window": 0 <= days_to_event <= 14,
            "event_window_severity": severity,
            "vol_crush_risk": crush_risk,
            "event_iv_richness": event_iv_richness,
            "expected_crush_bias": round(expected_crush_bias, 6) if expected_crush_bias is not None else None,
            "expected_crush_basis": expected_crush_basis,
            "forward_variance_decomposition": fwd_decomp,
        }
    )
    return context
