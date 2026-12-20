"""Auditable rates and dividend inputs; no option quotes are fetched here.

Treasury constant-maturity yields are a pricing proxy, not a bootstrapped OIS
zero curve. Keep that limitation and the original observation date explicit.
"""

from __future__ import annotations

import csv
import io
import math
from datetime import date, datetime, timedelta, timezone
from typing import Any, Mapping

import requests


TREASURY_TENORS = {"DGS1MO": 1 / 12, "DGS3MO": 1 / 4, "DGS6MO": 1 / 2,
                   "DGS1": 1.0, "DGS2": 2.0, "DGS5": 5.0, "DGS10": 10.0}
FRED_CURVE_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"
US_TREASURY_CSV_URL_TEMPLATE = (
    "https://home.treasury.gov/resource-center/data-chart-center/"
    "interest-rates/daily-treasury-rates.csv/{year}/all"
)
US_TREASURY_COLUMN_MAP = {
    "1 Mo": "DGS1MO",
    "3 Mo": "DGS3MO",
    "6 Mo": "DGS6MO",
    "1 Yr": "DGS1",
    "2 Yr": "DGS2",
    "5 Yr": "DGS5",
    "10 Yr": "DGS10",
}


def explicit_option_rate(rate_percent: float, *, expiration: str) -> dict[str, Any]:
    """A user override has explicit percentage-point units, not source freshness."""
    value = float(rate_percent)
    if not math.isfinite(value) or not -10 < value < 50:
        raise ValueError("使用者利率須為有限的百分點數值，例如 4.5 代表 4.5%")
    return {"status": "user_override", "rate_decimal": value / 100,
            "rate_percent": value, "source": "user_override_percent",
            "expiration": expiration, "as_of": None, "term_matched": False,
            "pricing_eligible": True, "compounding": "continuous",
            "limitation": "User-supplied continuous rate; market observation date is unverified"}


def fetch_us_treasury_curve(*, as_of: date, get=requests.get) -> dict[str, Any]:
    """Fetch official US Treasury Daily Par Yield Curve CSV (free, no API key).

    Official upstream source mirrored by FRED H.15. Fetches the current year
    (and prior year when the 14-day lookback window crosses Jan 1).
    """
    window_start = as_of - timedelta(days=14)
    years = sorted({window_start.year, as_of.year})
    observations: list[dict[str, Any]] = []
    source_urls: list[str] = []
    for year in years:
        url = US_TREASURY_CSV_URL_TEMPLATE.format(year=year)
        source_urls.append(url)
        response = get(url, params={
            "type": "daily_treasury_yield_curve",
            "field_tdr_date_value": str(year),
            "_format": "csv",
        }, timeout=(5, 15))
        response.raise_for_status()
        for row in csv.DictReader(io.StringIO(response.text.lstrip("\ufeff"))):
            raw_date = (row.get("Date") or "").strip()
            if not raw_date:
                continue
            try:
                obs_date = datetime.strptime(raw_date, "%m/%d/%Y").date()
            except ValueError:
                continue
            if obs_date < window_start or obs_date > as_of:
                continue
            values: dict[str, float] = {}
            for col, series in US_TREASURY_COLUMN_MAP.items():
                try:
                    value = float((row.get(col) or "").strip())
                except (TypeError, ValueError):
                    continue
                if math.isfinite(value) and -10 < value < 50:
                    values[series] = value
            if values:
                observations.append({"as_of": obs_date.isoformat(), "yields_percent": values})
    if not observations:
        raise ValueError("US Treasury response has no dated yield curve observations")
    observations.sort(key=lambda item: item["as_of"])
    return {
        "source": "US_Treasury_Daily_Par_Yield_Curve",
        "source_url": source_urls[-1],
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "observations": observations,
    }


def fetch_treasury_curve(*, as_of: date, get=requests.get) -> dict[str, Any]:
    """Fetch all maturities once (FRED primary, official US Treasury CSV fallback)."""
    fred_error: Exception | None = None
    try:
        response = get(FRED_CURVE_URL, params={
            "id": ",".join(TREASURY_TENORS),
            "cosd": (as_of - timedelta(days=14)).isoformat(), "coed": as_of.isoformat(),
        }, timeout=(4, 10))
        response.raise_for_status()
        observations = []
        for row in csv.DictReader(io.StringIO(response.text.lstrip("\ufeff"))):
            observation_date = row.get("observation_date") or row.get("DATE")
            if not observation_date:
                continue
            values = {}
            for series in TREASURY_TENORS:
                try:
                    value = float(row.get(series, ""))
                except (TypeError, ValueError):
                    continue
                if math.isfinite(value) and -10 < value < 50:
                    values[series] = value
            observations.append({"as_of": observation_date, "yields_percent": values})
        if not observations:
            raise ValueError("FRED response has no dated Treasury yields")
        return {"source": "FRED_H15_Treasury_CMT", "source_url": FRED_CURVE_URL,
                "observed_at": datetime.now(timezone.utc).isoformat(),
                "observations": observations}
    except Exception as exc:
        fred_error = exc

    try:
        curve = fetch_us_treasury_curve(as_of=as_of, get=get)
        curve["fallback_from"] = "FRED_H15_Treasury_CMT"
        curve["fallback_reason"] = f"{type(fred_error).__name__}: {fred_error}"
        return curve
    except Exception as treasury_exc:
        raise RuntimeError(
            f"Treasury curve fetch failed (FRED: {fred_error}; US Treasury: {treasury_exc})"
        ) from treasury_exc


def match_treasury_rate(curve: Mapping[str, Any], *, horizon_years: float,
                        valuation_date: date, max_age_days: int = 7) -> dict[str, Any]:
    """Interpolate log discounts from bracketing tenors on one source date.

    Short Treasury investment yields use a declared simple ACT/365 proxy;
    longer par yields use a semiannual proxy. Neither is an exact zero yield.
    There is no nearest-10Y fallback, extrapolation, or local-as-of substitution.
    """
    base = {"status": "unavailable", "rate_decimal": None, "rate_percent": None,
            "source": curve.get("source", "FRED_H15_Treasury_CMT"),
            "as_of": None, "horizon_years": horizon_years,
            "compounding": "continuous", "day_count": "ACT/365",
            "is_zero_curve": False, "term_matched": False,
            "pricing_eligible": False, "source_observed_at": curve.get("observed_at")}
    if not math.isfinite(horizon_years) or horizon_years <= 0:
        return {**base, "reason": "invalid_option_horizon"}
    tenors = sorted(TREASURY_TENORS.items(), key=lambda item: item[1])
    lower = [item for item in tenors if item[1] <= horizon_years + 1e-12]
    upper = [item for item in tenors if item[1] >= horizon_years - 1e-12]
    if not upper:
        return {**base, "reason": "horizon_outside_supported_curve"}
    lo, hi = (lower[-1] if lower else tenors[0]), upper[0]
    usable = []
    for row in curve.get("observations") or []:
        try:
            day = date.fromisoformat(str(row["as_of"])[:10])
            values = row["yields_percent"]
            yields = [float(values[lo[0]]), float(values[hi[0]])]
        except (KeyError, TypeError, ValueError):
            continue
        if day <= valuation_date and all(math.isfinite(v) and -10 < v < 50 for v in yields):
            usable.append((day, yields))
    if not usable:
        return {**base, "reason": "no_common_nonfuture_observation_for_bracket",
                "series": list(dict.fromkeys([lo[0], hi[0]]))}
    day, yields = max(usable, key=lambda item: item[0])
    age = (valuation_date - day).days
    if age > max_age_days:
        return {**base, "reason": "treasury_observation_stale", "as_of": day.isoformat(),
                "age_days": age}

    def log_discount(tenor, yield_percent):
        maturity = tenor[1]
        y = yield_percent / 100.0
        return (-math.log1p(y * maturity) if maturity <= 0.5
                else -2 * maturity * math.log1p(y / 2))

    ld_lo, ld_hi = log_discount(lo, yields[0]), log_discount(hi, yields[1])
    weight = 0.0 if hi[1] == lo[1] else (horizon_years - lo[1]) / (hi[1] - lo[1])
    log_df = ld_lo + weight * (ld_hi - ld_lo)
    if not lower:
        # Between today (DF=1) and the first tenor, use its flat continuous
        # short rate. This is explicitly a front-tenor proxy, not a 10Y rate.
        log_df = ld_hi * horizon_years / hi[1]
    rate = -log_df / horizon_years
    return {**base, "status": "term_matched_treasury_proxy", "reason": None,
            "rate_decimal": rate, "rate_percent": rate * 100,
            "as_of": day.isoformat(), "age_days": age, "term_matched": True,
            "pricing_eligible": True, "discount_factor": math.exp(log_df),
            "interpolation": "linear_in_log_discount_factor" if lower else "flat_front_tenor_to_today",
            "bracket": [{"series": t[0], "maturity_years": t[1], "yield_percent": y}
                        for t, y in zip((lo, hi), yields)],
            "conversion": "<=6M: simple investment ACT/365 proxy; >=1Y: semiannual par-yield proxy",
            "limitation": "Treasury CMT proxy; not a bootstrapped zero/OIS curve or broker funding rate"}


def select_dividend_inputs(events: list[Mapping[str, Any]], *, valuation_time: datetime,
                           horizon_years: float) -> dict[str, Any]:
    """Select only explicitly dated provider events; never invent frequency.

    A provider-reported next date/amount is not an issuer-confirmed schedule.
    Projection and history rows remain diagnostic and never enter the pricer.
    """
    from calculation_layer.intraday_session import EASTERN
    now = valuation_time.replace(tzinfo=EASTERN) if valuation_time.tzinfo is None else valuation_time.astimezone(EASTERN)
    selected, rejected, seen = [], [], set()
    conflicting_dates = set()
    amounts_by_date = {}
    for event in events or []:
        if not isinstance(event, Mapping) or event.get('status') not in {'provider_reported_next', 'issuer_confirmed'}:
            continue
        try:
            ex_day = date.fromisoformat(str(event.get('ex_date'))[:10]).isoformat()
            amount = float(event.get('amount'))
        except (TypeError, ValueError):
            continue
        if math.isfinite(amount) and amount >= 0:
            if ex_day in amounts_by_date and not math.isclose(amounts_by_date[ex_day], amount, abs_tol=1e-9):
                conflicting_dates.add(ex_day)
            amounts_by_date[ex_day] = amount
    for event in events or []:
        if not isinstance(event, Mapping):
            rejected.append({'reason': 'invalid_event'})
            continue
        try:
            ex_day = date.fromisoformat(str(event.get("ex_date"))[:10])
            amount = float(event.get("amount"))
            event_time = datetime.combine(ex_day, datetime.min.time(), tzinfo=EASTERN)
            years = (event_time.astimezone(timezone.utc) - now.astimezone(timezone.utc)).total_seconds() / (365 * 86400)
        except (TypeError, ValueError):
            rejected.append({"reason": "invalid_date_or_amount", "event": dict(event)})
            continue
        status = str(event.get("status") or "unknown")
        if ex_day.isoformat() in conflicting_dates:
            rejected.append({'reason': 'conflicting_amounts_for_same_ex_date', 'event': dict(event)})
            continue
        if not math.isfinite(amount) or amount < 0 or status not in {"provider_reported_next", "issuer_confirmed"}:
            rejected.append({"reason": "unverified_or_projected_event", "event": dict(event)})
            continue
        identity = (ex_day.isoformat(), amount)
        if identity in seen or not 0 < years < horizon_years:
            continue
        seen.add(identity)
        selected.append({**dict(event), "time_years": years, "amount": amount})
    return {"events": sorted(selected, key=lambda e: e["time_years"]),
            "schedule": [(e["time_years"], e["amount"]) for e in sorted(selected, key=lambda e: e["time_years"])],
            "schedule_status": "provider_events_only_in_horizon" if selected else "unavailable_not_confirmed_zero",
            "complete_schedule_confirmed": False,
            "projection_used": False, "day_count": "ACT/365", "rejected_events": rejected,
            "limitation": "Next provider event is not proof of all future declared dividends; empty is not confirmed zero"}
