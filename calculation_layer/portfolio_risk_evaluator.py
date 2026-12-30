"""Portfolio exposure aggregation for read-only trade review."""
import math
from typing import Any, Dict, Iterable
from utils.option_contract_terms import resolve_contract_multiplier


def apply_ibkr_margin_snapshot(risk: Dict[str, Any], snapshot: Dict[str, Any] | None) -> Dict[str, Any]:
    """Attach read-only broker margin context and conservative headroom math."""
    result = dict(risk or {})
    result['ibkr_margin_snapshot'] = snapshot if isinstance(snapshot, dict) else {
        'status': 'unavailable', 'warnings': ['margin_snapshot_missing'], 'read_only': True,
    }
    values = (result['ibkr_margin_snapshot'].get('values') or {}) if isinstance(result['ibkr_margin_snapshot'], dict) else {}

    def value(tag: str):
        raw = values.get(tag)
        raw = raw.get('value') if isinstance(raw, dict) else raw
        try:
            return float(raw) if raw is not None else None
        except (TypeError, ValueError):
            return None

    available = value('AvailableFunds')
    excess = value('ExcessLiquidity')
    buying_power = value('BuyingPower')
    init_margin = value('InitMarginReq')
    result['broker_margin_context'] = {
        'status': 'available' if values else 'unavailable',
        'available_funds': available,
        'excess_liquidity': excess,
        'buying_power': buying_power,
        'initial_margin_requirement': init_margin,
        'source': (result['ibkr_margin_snapshot'] or {}).get('source'),
        'base_currency': (result['ibkr_margin_snapshot'] or {}).get('base_currency'),
        'read_only': True,
    }
    result.setdefault('broker_margin_delta', {
        'status': 'unavailable',
        'source': 'ibkr_what_if_order',
        'read_only': True,
        'order_submitted': False,
        'warnings': ['broker_margin_delta_not_requested'],
    })
    headroom_base = excess if excess is not None else available
    if headroom_base is not None:
        try:
            headroom_base = float(headroom_base)
        except (TypeError, ValueError):
            headroom_base = float("nan")
        if not math.isfinite(headroom_base):
            result['margin_headroom_before_estimate'] = None
            result['margin_headroom_after_estimate'] = None
            result['margin_headroom_status'] = 'blocked'
            breaches = list(result.get('risk_breaches') or [])
            if 'margin_headroom_invalid' not in breaches:
                breaches.append('margin_headroom_invalid')
            result['risk_breaches'] = breaches
            result['risk_status'] = 'blocked'
            return result
        raw_estimated = result.get('estimated_margin_requirement')
        try:
            estimated = float(raw_estimated) if raw_estimated is not None else None
            if estimated is not None and not math.isfinite(estimated):
                estimated = None
        except (TypeError, ValueError):
            estimated = None
        headroom_value = values.get('ExcessLiquidity') or values.get('AvailableFunds')
        headroom_currency = (
            headroom_value.get('currency') if isinstance(headroom_value, dict) else None
        )
        estimate_currency = result.get('assignment_capital_currency')
        result['margin_headroom_currency'] = headroom_currency
        result['margin_headroom_before_estimate'] = headroom_base
        currencies_match = (
            estimated is not None
            and (
            estimated == 0
            or (headroom_currency and estimate_currency
                and str(headroom_currency).upper() == str(estimate_currency).upper()
                and str(headroom_currency).upper() not in {'BASE', 'UNKNOWN'})
            )
        )
        if estimated is None:
            result['margin_headroom_after_estimate'] = None
            result['margin_headroom_status'] = 'unavailable'
            warning = 'estimated_margin_requirement_unavailable'
            warnings = result.setdefault('risk_warnings', [])
            if warning not in warnings:
                warnings.append(warning)
        elif not currencies_match:
            result['margin_headroom_after_estimate'] = None
            # The system only evaluates USD US-equity/options risk. IBKR may
            # expose account headroom in a different base currency (for
            # example HKD); without an FX contract it is informational only.
            informational_scope = (
                result.get('risk_scope') == 'us_equity_options_usd'
                and str(estimate_currency or '').upper() == str(result.get('scope_currency') or 'USD').upper()
            )
            result['margin_headroom_status'] = (
                'informational_currency_mismatch' if informational_scope else 'currency_mismatch'
            )
            warning = (
                'broker_margin_currency_mismatch_informational'
                if informational_scope else 'margin_estimate_currency_mismatch'
            )
            warnings = result.setdefault('risk_warnings', [])
            if warning not in warnings:
                warnings.append(warning)
            if not informational_scope:
                breaches = list(result.get('risk_breaches') or [])
                if 'margin_currency_unresolved' not in breaches:
                    breaches.append('margin_currency_unresolved')
                result['risk_breaches'] = breaches
                result['risk_status'] = 'blocked'
        else:
            headroom_after = headroom_base - estimated
            result['margin_headroom_after_estimate'] = headroom_after if math.isfinite(headroom_after) else None
            result['margin_headroom_status'] = (
                'blocked'
                if (not math.isfinite(headroom_base) or not math.isfinite(estimated) or headroom_after < 0)
                else 'within_limits'
            )
            if result['margin_headroom_status'] == 'blocked':
                breaches = list(result.get('risk_breaches') or [])
                if 'margin_headroom_limit' not in breaches:
                    breaches.append('margin_headroom_limit')
                result['risk_breaches'] = breaches
                result['risk_status'] = 'blocked'
    else:
        result['margin_headroom_before_estimate'] = None
        result['margin_headroom_after_estimate'] = None
        result['margin_headroom_status'] = 'unavailable'
        warnings = result.setdefault('risk_warnings', [])
        warnings.append('broker_margin_headroom_unavailable')
        snapshot_warnings = (result['ibkr_margin_snapshot'] or {}).get('warnings') or []
        warnings.extend(item for item in snapshot_warnings if item not in warnings)
    return result


def apply_ibkr_margin_delta(risk: Dict[str, Any], delta: Dict[str, Any] | None) -> Dict[str, Any]:
    """Apply a broker what-if margin change while preserving estimate provenance."""
    result = dict(risk or {})
    payload = delta if isinstance(delta, dict) else {
        'status': 'unavailable', 'source': 'ibkr_what_if_order',
        'read_only': True, 'order_submitted': False,
        'warnings': ['broker_margin_delta_missing'],
    }
    result['broker_margin_delta'] = payload
    result['broker_margin_delta_status'] = payload.get('status', 'unavailable')
    if payload.get('status') != 'available':
        return result
    values = payload.get('values') or {}
    raw_margin_change = values.get('init_margin_change')
    if raw_margin_change is None:
        result['broker_margin_delta_status'] = 'unavailable'
        return result
    try:
        margin_change = float(raw_margin_change) if not isinstance(raw_margin_change, bool) else float("nan")
    except (TypeError, ValueError):
        margin_change = float("nan")
    # R2-M08: Fail-closed when broker explicitly supplies a non-finite/invalid init_margin_change
    if not math.isfinite(margin_change):
        result['broker_margin_delta_status'] = 'unavailable'
        result['risk_status'] = 'blocked'
        breaches = list(result.get('risk_breaches') or [])
        if 'invalid_broker_margin_delta' not in breaches:
            breaches.append('invalid_broker_margin_delta')
        result['risk_breaches'] = breaches
        return result
    result['broker_initial_margin_change'] = margin_change
    if result.get('margin_headroom_status') == 'informational_currency_mismatch':
        result['margin_headroom_after_broker_delta'] = None
        warnings = result.setdefault('risk_warnings', [])
        warning = 'broker_margin_delta_currency_mismatch_informational'
        if warning not in warnings:
            warnings.append(warning)
        return result
    headroom = result.get('margin_headroom_before_estimate')
    if headroom is not None:
        try:
            headroom_f = float(headroom)
        except (TypeError, ValueError):
            headroom_f = float("nan")
        # H-03: Fail-closed when broker headroom or delta is non-finite (NaN / Inf)
        if not math.isfinite(headroom_f) or not math.isfinite(margin_change):
            result['margin_headroom_after_broker_delta'] = None
            result['risk_status'] = 'blocked'
            breaches = list(result.get('risk_breaches') or [])
            if 'broker_margin_headroom_invalid' not in breaches:
                breaches.append('broker_margin_headroom_invalid')
            result['risk_breaches'] = breaches
            return result
        result['margin_headroom_after_broker_delta'] = headroom_f - margin_change
        if result['margin_headroom_after_broker_delta'] < 0:
            result['risk_status'] = 'blocked'
            breaches = list(result.get('risk_breaches') or [])
            if 'broker_margin_headroom_limit' not in breaches:
                breaches.append('broker_margin_headroom_limit')
            result['risk_breaches'] = breaches
    return result

def normalize_ibkr_positions(positions: Iterable[Any], portfolio_items: Iterable[Any] | None = None,
                             option_greeks_by_con_id: Dict[str, Dict[str, Any]] | None = None) -> list[Dict[str, Any]]:
    portfolio_by_con_id = {}
    for item in portfolio_items or []:
        contract = getattr(item, "contract", None)
        con_id = getattr(contract, "conId", None)
        if con_id is not None:
            portfolio_by_con_id[str(con_id)] = item
    result = []
    for item in positions or []:
        contract = getattr(item, "contract", None)
        portfolio_item = portfolio_by_con_id.get(str(getattr(contract, "conId", "")))
        model_greeks = getattr(item, "modelGreeks", None) or getattr(contract, "modelGreeks", None)
        snapshot = (option_greeks_by_con_id or {}).get(str(getattr(contract, "conId", ""))) or {}
        if snapshot.get('greeks'):
            greeks = snapshot['greeks']
            greek_source = snapshot.get('greeks_source') or 'ibkr_snapshot_unknown'
            greek_reliability = snapshot.get('greeks_reliability') or 'degraded'
        elif model_greeks is not None:
            greeks = {
                name: getattr(model_greeks, name, None)
                for name in ("delta", "gamma", "vega", "theta", "rho")
                if getattr(model_greeks, name, None) is not None
            }
            greek_source = 'ibkr_position_model_greeks'
            greek_reliability = 'timestamp_unverified'
        else:
            greeks = {
                name: getattr(item, name, None)
                for name in ("delta", "gamma", "vega", "theta", "rho")
                if getattr(item, name, None) is not None
            }
            greek_source = 'unavailable'
            greek_reliability = 'unavailable'
        multiplier, multiplier_status = _position_multiplier(contract)
        result.append({
            "symbol": getattr(contract, "symbol", None),
            "quantity": getattr(item, "position", 0),
            "market_value": getattr(portfolio_item, "marketValue", getattr(item, "marketValue", 0)) if portfolio_item else getattr(item, "marketValue", 0),
            "average_cost": getattr(portfolio_item, "averageCost", getattr(item, "avgCost", None)) if portfolio_item else getattr(item, "avgCost", None),
            "market_price": getattr(portfolio_item, "marketPrice", getattr(item, "marketPrice", None)) if portfolio_item else getattr(item, "marketPrice", None),
            "con_id": getattr(contract, "conId", None),
            "strike": getattr(contract, "strike", None),
            "expiration": getattr(contract, "lastTradeDateOrContractMonth", None),
            "option_type": getattr(contract, "right", None),
            "security_type": getattr(contract, "secType", None),
            "currency": getattr(contract, "currency", None),
            "multiplier": multiplier,
            "multiplier_status": multiplier_status,
            "greeks_source": greek_source,
            "greeks_reliability": greek_reliability,
            "greeks_timestamp": snapshot.get('greeks_timestamp'),
            "market_data_type": snapshot.get('market_data_type'),
            "greeks": greeks,
        })
    return result


def _position_multiplier(contract: Any) -> tuple[int | None, str]:
    if str(getattr(contract, "secType", "") or "").upper() != "OPT":
        return 1, "valid"
    return resolve_contract_multiplier(getattr(contract, "multiplier", None))


def _safe_float(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number and number not in (float("inf"), float("-inf")) else None


def _normalize_fx_conversion(
    context: Dict[str, Any] | None,
    currencies: set[str],
) -> Dict[str, Any]:
    """Normalize an explicit currency-to-base conversion contract.

    ``rates`` may use ``{"USD": 7.8}`` (currency to base) or pair keys such
    as ``{"USD/HKD": 7.8}``.  No provider lookup is performed here.
    """
    source_context = context if isinstance(context, dict) else {}
    base_currency = str(
        source_context.get("base_currency")
        or source_context.get("target_currency")
        or ""
    ).strip().upper() or None
    requested = {str(item or "UNKNOWN").strip().upper() for item in currencies}
    raw_rates = source_context.get("rates") or source_context.get("fx_rates") or {}
    rates: Dict[str, float] = {}
    if isinstance(raw_rates, dict):
        for raw_key, raw_value in raw_rates.items():
            number = _safe_float(raw_value)
            if number is None or number <= 0:
                continue
            key = str(raw_key or "").strip().upper().replace("-", "/").replace("_", "/")
            if "/" in key:
                left, right = [part.strip() for part in key.split("/", 1)]
                if base_currency and right == base_currency:
                    rates[left] = number
                elif base_currency and left == base_currency:
                    rates[right] = 1.0 / number
                else:
                    rates[key] = number
            elif key:
                rates[key] = number

    if base_currency is None and len(requested) <= 1:
        base_currency = next(iter(requested), None)
    factors: Dict[str, float] = {}
    missing: list[str] = []
    if base_currency:
        for currency in sorted(requested):
            if currency == base_currency:
                factors[currency] = 1.0
                continue
            factor = rates.get(currency)
            if factor is None:
                for key in (f"{currency}/{base_currency}", f"{currency}{base_currency}"):
                    factor = rates.get(key)
                    if factor is not None:
                        break
            if factor is not None and factor > 0 and _safe_float(factor) is not None:
                factors[currency] = float(factor)
            else:
                missing.append(currency)
    else:
        missing = sorted(requested)

    if not requested:
        status = "not_required"
        warnings = []
    elif len(requested) <= 1 and base_currency:
        status = "not_required"
        warnings: list[str] = []
    elif base_currency and not missing:
        status = "available"
        warnings = []
    else:
        status = "unavailable"
        warnings = ["fx_rate_missing:" + currency for currency in missing]
    return {
        "status": status,
        "base_currency": base_currency,
        "rates": factors,
        "requested_currencies": sorted(requested),
        "missing_currencies": missing,
        "source": source_context.get("source"),
        "as_of": source_context.get("as_of") or source_context.get("timestamp"),
        "provider_as_of_status": source_context.get("provider_as_of_status") or (
            "available" if source_context.get("as_of") else "unavailable"
        ),
        "observed_at": source_context.get("observed_at"),
        "rate_metadata": source_context.get("rate_metadata") or {},
        "market_data_type": source_context.get("market_data_type"),
        "outside_rth": source_context.get("outside_rth"),
        "reference": source_context.get("reference"),
        "warnings": warnings,
        "explicit": bool(context),
    }


def evaluate_portfolio_risk(
    positions: Iterable[Dict[str, Any]],
    candidate: Dict[str, Any] | None = None,
    limits: Dict[str, float] | None = None,
    fx_conversion: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    rows = list(positions or [])
    # Product scope is deliberately fixed to USD US-equity/options. Non-USD
    # account holdings are retained as informational rows and never trigger an
    # FX lookup or a cross-currency risk blocker.
    risk_scope = 'us_equity_options_usd'
    scope_currency = 'USD'

    def normalized_currency(row: Dict[str, Any]) -> str:
        # H-03: Never silently coerce missing currency into 'USD' (prevents HKD/JPY stocks merging into USD Delta).
        raw_ccy = str(row.get('currency') or '').strip().upper()
        return raw_ccy if raw_ccy else 'UNKNOWN'

    in_scope_rows = [row for row in rows if normalized_currency(row) == scope_currency]
    out_of_scope_rows = [
        row for row in rows if normalized_currency(row) != scope_currency
    ]
    out_of_scope_currencies = sorted({normalized_currency(row) for row in out_of_scope_rows})
    greek_names = ("delta", "gamma", "vega", "theta")
    option_rows = [
        row for row in in_scope_rows
        if str(row.get("option_type") or "").upper() in {"C", "P", "CALL", "PUT"}
        or str(row.get("security_type") or "").upper() == "OPT"
        or (row.get("security_type") in (None, "") and row.get("strike") is not None)
    ]
    greek_coverage = {
        name: {
            "available_count": sum(1 for row in option_rows if (row.get("greeks") or {}).get(name) is not None),
            "total_option_positions": len(option_rows),
        }
        for name in greek_names
    }
    for item in greek_coverage.values():
        item["coverage_pct"] = round(
            (item["available_count"] / item["total_option_positions"] * 100.0)
            if item["total_option_positions"] else 100.0,
            2,
        )
    currencies = {normalized_currency(row) for row in rows}
    candidate_currency = str((candidate or {}).get("currency") or "").strip().upper()
    if candidate and not candidate_currency:
        candidate_currency = 'UNKNOWN'
    if candidate:
        currencies.add(candidate_currency)

    def scaled_greeks(row: Dict[str, Any], *, candidate_row: bool = False) -> Dict[str, float]:
        is_option = candidate_row or row in option_rows or str(row.get("security_type") or "").upper() == "OPT"
        if is_option:
            multiplier, multiplier_status = resolve_contract_multiplier(row.get("multiplier"))
            if multiplier_status != "valid" or multiplier is None:
                return {name: 0.0 for name in greek_names}
        else:
            multiplier = 1
        multiplier = float(multiplier)
        quantity = float(row.get("quantity") or (1 if candidate_row else 0))
        if not math.isfinite(quantity):
            quantity = 0.0
        # P0-14 & L-02: negate candidate option Greeks when candidate is a short strategy or covered_call.
        if candidate_row:
            cand_strat = str(row.get("strategy") or "").strip().lower().replace(" ", "_")
            cand_side = str(row.get("side") or "").strip().lower()
            if cand_strat.startswith("short") or cand_strat == "covered_call" or cand_side == "short":
                quantity = -abs(quantity)
        is_stock = (not is_option) and str(row.get("security_type") or "").upper() == "STK"
        scaled: Dict[str, float] = {}
        for name in greek_names:
            raw_g = (row.get("greeks") or {}).get(name)
            try:
                if raw_g is None and is_stock and name == "delta":
                    # P0-15 / FIX-02: STK linear delta = 1.0 applied only here (preserve normalize_ibkr_positions provenance).
                    g_val = 1.0
                else:
                    g_val = float(raw_g) if raw_g is not None else 0.0
            except (TypeError, ValueError):
                g_val = float("nan")
            scaled[name] = (g_val * quantity * multiplier) if math.isfinite(g_val) else float("nan")
        return scaled

    before_by_currency: Dict[str, Dict[str, float]] = {}
    after_by_currency: Dict[str, Dict[str, float]] = {}
    for row in rows:
        currency = normalized_currency(row)
        exposure = before_by_currency.setdefault(currency, {name: 0.0 for name in greek_names})
        for name, value in scaled_greeks(row).items():
            exposure[name] += value
    after_by_currency = {currency: dict(values) for currency, values in before_by_currency.items()}
    if candidate:
        exposure = after_by_currency.setdefault(candidate_currency, {name: 0.0 for name in greek_names})
        for name, value in scaled_greeks(candidate, candidate_row=True).items():
            exposure[name] += value
    fx_context = {
        'status': 'not_required',
        'base_currency': scope_currency,
        'rates': {scope_currency: 1.0},
        'requested_currencies': [scope_currency],
        'missing_currencies': [],
        'source': 'system_us_options_scope',
        'as_of': None,
        'provider_as_of_status': 'not_required',
        'warnings': [],
        'explicit': False,
        'ignored_input': bool(fx_conversion),
    }
    currency_conversion_available = True
    before = {name: before_by_currency.get(scope_currency, {}).get(name, 0.0) for name in greek_names}
    after = {name: after_by_currency.get(scope_currency, {}).get(name, 0.0) for name in greek_names}
    assignment = 0.0
    notional_by_currency: Dict[str, float] = {}
    for row in rows:
        currency = normalized_currency(row)
        notional_by_currency[currency] = notional_by_currency.get(currency, 0.0) + abs(
            float(row.get("market_value") or row.get("notional") or 0)
        )
    assignment_currency = candidate_currency
    assignment_multiplier, assignment_multiplier_status = resolve_contract_multiplier(
        (candidate or {}).get("multiplier")
    )
    if assignment_multiplier_status != "valid":
        assignment_multiplier = None
    if candidate:
        qty_raw = float(candidate.get("quantity") or 1)
        qty = abs(qty_raw) if math.isfinite(qty_raw) else 0.0
        cand_strat = str(candidate.get("strategy") or "").strip().lower().replace(" ", "_")
        if cand_strat.startswith("short") and assignment_multiplier is not None:
            strike_val = float(candidate.get("strike") or 0)
            if math.isfinite(strike_val) and strike_val > 0:
                assignment = max(0.0, strike_val * assignment_multiplier * qty)
            if cand_strat == "short_call":
                candidate = dict(candidate)
                candidate["unlimited_risk"] = True
    candidate_notional = abs(float((candidate or {}).get("market_value") or (candidate or {}).get("notional") or 0))
    if candidate and candidate_notional:
        notional_by_currency[candidate_currency] = notional_by_currency.get(candidate_currency, 0.0) + candidate_notional
    concentration_by_currency = {}
    for currency, currency_total in notional_by_currency.items():
        currency_rows = [
            abs(float(row.get("market_value") or row.get("notional") or 0))
            for row in rows if normalized_currency(row) == currency
        ]
        if candidate and candidate_currency == currency and candidate_notional:
            currency_rows.append(candidate_notional)
        concentration_by_currency[currency] = max(currency_rows, default=0.0) / currency_total if currency_total else 0.0
    notional_by_currency_base = {
        currency: (value if currency == scope_currency else None)
        for currency, value in notional_by_currency.items()
    }
    before_total_notional = sum(
        abs(float(row.get("market_value") or row.get("notional") or 0))
        for row in in_scope_rows
    )
    total_notional = notional_by_currency_base.get(scope_currency, 0.0) or 0.0
    candidate_base_notional = candidate_notional if candidate_currency == scope_currency else 0.0
    position_base_notionals = [
        abs(float(row.get("market_value") or row.get("notional") or 0))
        for row in in_scope_rows
    ]
    if candidate and candidate_currency == scope_currency and candidate_notional:
        position_base_notionals.append(candidate_base_notional)
    concentration = max(position_base_notionals, default=0.0) / total_notional if total_notional else 0.0
    cand_strat_norm = str((candidate or {}).get("strategy") or "").strip().lower().replace(" ", "_")
    candidate_short = bool(candidate and cand_strat_norm.startswith("short"))
    margin = assignment * 0.2 if assignment else (None if candidate_short and assignment_multiplier is None else 0.0)
    limits = limits or {"max_abs_delta": 100.0, "max_concentration": 0.5, "max_assignment_capital": float("inf")}
    breaches = []
    after_delta = after.get("delta")
    if currency_conversion_available and after_delta is not None:
        if not math.isfinite(float(after_delta)) or abs(float(after_delta)) > limits.get("max_abs_delta", float("inf")):
            breaches.append("delta_limit")
    if currency_conversion_available and (
        not math.isfinite(float(concentration))
        or concentration > limits.get("max_concentration", float("inf"))
    ):
        breaches.append("concentration_limit")
    if candidate and candidate_currency != scope_currency:
        breaches.append('candidate_currency_out_of_scope')
    if assignment > limits.get("max_assignment_capital", float("inf")): breaches.append("assignment_capital_limit")
    risk_warnings = []
    if candidate and cand_strat_norm == "short_call" and candidate.get("unlimited_risk"):
        risk_warnings.append("short_call_unlimited_upside_risk")
    unresolved_position_multipliers = [
        row for row in option_rows
        if resolve_contract_multiplier(row.get("multiplier"))[1] != "valid"
    ]
    candidate_multiplier_missing = bool(
        candidate
        and resolve_contract_multiplier(candidate.get("multiplier"))[1] != "valid"
    )
    if unresolved_position_multipliers:
        risk_warnings.extend([
            "option_contract_multiplier_unresolved",
            "option_greek_exposure_incomplete_due_to_multiplier",
        ])
        before = {name: None for name in greek_names}
        after = {name: None for name in greek_names}
        for currency in before_by_currency:
            before_by_currency[currency] = {name: None for name in greek_names}
        for currency in after_by_currency:
            after_by_currency[currency] = {name: None for name in greek_names}
    if candidate_multiplier_missing:
        risk_warnings.extend([
            "candidate_contract_multiplier_unresolved",
            "candidate_risk_incomplete_due_to_multiplier",
        ])
        if candidate_short:
            risk_warnings.append("assignment_capital_unavailable_due_to_multiplier")
        after = {name: None for name in greek_names}
        for currency in after_by_currency:
            after_by_currency[currency] = {name: None for name in greek_names}
    if out_of_scope_currencies:
        risk_warnings.append('out_of_scope_positions:' + ','.join(out_of_scope_currencies))
        risk_warnings.append('out_of_scope_positions_informational_only')
    if fx_conversion:
        risk_warnings.append('fx_conversion_ignored_us_options_scope')
    if option_rows:
        missing_fields = [name for name, item in greek_coverage.items() if item["available_count"] < len(option_rows)]
        if missing_fields:
            risk_warnings.append("option_greeks_missing:" + ",".join(missing_fields))
        if any(row.get('market_data_type') in (2, 3, 4) for row in option_rows):
            risk_warnings.append('option_greeks_delayed_or_frozen')
        if any(row.get('greeks_reliability') not in (None, 'ibkr_authoritative') for row in option_rows):
            risk_warnings.append('option_greeks_source_unverified')
    candidate_greeks = (candidate or {}).get("greeks") or {}
    if candidate and any(candidate_greeks.get(name) is None for name in greek_names):
        risk_warnings.append("candidate_greeks_incomplete")
    missing_option_greeks = sum(
        1 for row in option_rows
        if any((row.get("greeks") or {}).get(name) is None for name in greek_names)
    )
    delayed_option_greeks = sum(
        1 for row in option_rows
        if row.get("market_data_type") in (2, 3, 4)
    )
    zero_quantity_option_positions = sum(
        1 for row in option_rows if _safe_float(row.get("quantity")) == 0
    )
    if not option_rows:
        greek_status = "no_option_positions"
        greek_coverage_status = "not_applicable"
    elif delayed_option_greeks:
        greek_status = "delayed_or_frozen"
        greek_coverage_status = "degraded"
    elif missing_option_greeks:
        greek_status = "partial"
        greek_coverage_status = "partial"
    elif unresolved_position_multipliers:
        greek_status = "partial"
        greek_coverage_status = "partial"
    else:
        greek_status = "available"
        greek_coverage_status = "complete"
    assignment_base = assignment if assignment and assignment_currency == scope_currency else None
    risk_blocked = bool(breaches or unresolved_position_multipliers or candidate_multiplier_missing)
    return {"status": "available", "before": before, "after": after,
            "change": {name: (after[name] - before[name]) if after[name] is not None and before[name] is not None else None for name in before},
            "assignment_capital_required": None if candidate_short and assignment_multiplier is None else assignment,
            "assignment_capital_currency": candidate_currency if assignment else None,
            "assignment_capital_base": assignment_base,
            "assignment_capital_base_currency": fx_context.get("base_currency"),
            "estimated_margin_requirement": margin,
            "largest_position_concentration": concentration,
            "concentration_by_currency": concentration_by_currency,
            "notional_by_currency": notional_by_currency,
            "notional_by_currency_base": notional_by_currency_base,
            "before_total_notional": before_total_notional,
            "after_total_notional": total_notional,
            "candidate_notional": candidate_notional,
            "option_position_count": len(option_rows),
            "greek_status": greek_status,
            "position_greek_status": greek_status,
            "greek_coverage_status": greek_coverage_status,
            "partial_option_greek_position_count": missing_option_greeks,
            "delayed_or_frozen_option_position_count": delayed_option_greeks,
            "zero_quantity_option_position_count": zero_quantity_option_positions,
            "greek_coverage": greek_coverage,
            "greek_source_counts": {
                source: sum(1 for row in option_rows if row.get('greeks_source') == source)
                for source in sorted({str(row.get('greeks_source') or 'unknown') for row in option_rows})
            },
            "greek_exposure_by_currency": {
                currency: {
                    "before": before_by_currency.get(currency, {name: 0.0 for name in greek_names}),
                    "after": values,
                    "change": {
                        name: (
                            values[name] - before_by_currency.get(currency, {}).get(name, 0.0)
                            if values.get(name) is not None
                            and before_by_currency.get(currency, {}).get(name, 0.0) is not None
                            else None
                        )
                        for name in greek_names
                    },
                }
                for currency, values in after_by_currency.items()
            },
            "risk_scope": risk_scope,
            "scope_currency": scope_currency,
            "out_of_scope_position_count": len(out_of_scope_rows),
            "out_of_scope_currencies": out_of_scope_currencies,
            "currency_conversion_available": currency_conversion_available,
            "greek_currency": scope_currency,
            "base_currency": scope_currency,
            "fx_conversion": fx_context,
            "greek_exposure_base": {
                "before": before,
                "after": after,
                "change": {
                    name: (
                        after[name] - before[name]
                        if after[name] is not None and before[name] is not None
                        else None
                    )
                    for name in greek_names
                },
            },
            "risk_warnings": risk_warnings,
            "risk_breaches": breaches, "risk_status": "blocked" if risk_blocked else "within_limits",
            "position_count": len(rows), "read_only": True, "manual_review_required": True}
