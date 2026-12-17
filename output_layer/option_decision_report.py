"""User-facing option decisions rendered from saved common-model results.

This layer never fetches data, prices a contract, or changes an execution gate.
The audit Markdown remains the place for feature scores and source diagnostics.
"""
from __future__ import annotations

import math
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo


STRATEGIES = {
    "long_call": "買入認購", "long_put": "買入認沽",
    "short_call": "賣出認購", "short_put": "賣出認沽",
}


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError):
        return None


def _money(value: Any, *, signed: bool = False) -> str:
    number = _number(value)
    if number is None:
        return "未提供"
    try:
        rounded = Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        rounded = Decimal(str(number)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return f"{rounded:+,.2f} 美元" if signed else f"{rounded:,.2f} 美元"


def _percent(value: Any, *, probability: bool = False) -> str:
    number = _number(value)
    if number is None or (probability and not 0 <= number <= 1):
        return "未提供"
    try:
        rounded = (Decimal(str(value)) * 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        rounded = (Decimal(str(number)) * 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return f"{rounded:.2f}%"


def _percentage_points(value: Any) -> str:
    number = _number(value)
    return f"{number:.2f}%" if number is not None else "未提供"


def _format_open_interest_as_of(value: Any, source: Any = None) -> str:
    """Render an OI date together with the evidence source."""
    date_text = str(value).strip() if value not in (None, "") else ""
    if not date_text:
        return "日期未確認"

    source_key = str(source or "").strip().lower()
    source_labels = {
        "inferred_previous_trading_day_close": "推算：上一交易日收市",
        "saved_local_oi_history": "本機保存歷史",
    }
    source_label = source_labels.get(source_key)
    if source_label is None:
        source_label = f"來源：{source}" if source_key else "來源未提供"
    return f"{date_text}（{source_label}）"


def _et_observation_time(value: Any) -> str | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            return None
        return parsed.astimezone(ZoneInfo("America/New_York")).strftime("%H:%M:%S 美東")
    except (TypeError, ValueError):
        return None


def _strike(value: Any) -> str:
    number = _number(value)
    return f"{number:g}" if number is not None else "未提供"


def _metrics(candidate: dict) -> dict:
    metrics = candidate.get("joint_metrics") or {}
    return {} if metrics.get("status") == "unavailable" else metrics


def _find_quote(result: dict, ticker: str, expiry: str, candidate: dict) -> dict:
    """Join by contract identity, never by strike alone across adjusted series."""
    right = "C" if str(candidate.get("strategy", "")).endswith("call") else "P"
    rows = ((result.get("snapshots") or {}).get(f"{ticker}:{expiry}") or {}).get(
        "calls" if right == "C" else "puts", []
    )
    identity = candidate.get("contract_identity") or {}
    con_id = identity.get("conId") or identity.get("con_id") or candidate.get("conId") or candidate.get("con_id")
    symbol = identity.get("localSymbol") or identity.get("local_symbol") or candidate.get("localSymbol") or candidate.get("local_symbol")
    if not con_id and not symbol:
        return {}
    matches = []
    for row in rows:
        row_identity = row.get("contract_identity") or {}
        row_id = row.get("conId") or row.get("con_id") or row_identity.get("conId")
        row_symbol = row.get("localSymbol") or row.get("local_symbol") or row_identity.get("localSymbol")
        if con_id and str(row_id) != str(con_id):
            continue
        if not con_id and row_symbol != symbol:
            continue
        if symbol and row_symbol and row_symbol != symbol:
            continue
        if row.get("ticker", ticker) != ticker or row.get("expiration", expiry) != expiry:
            continue
        if row.get("right", right) != right or _number(row.get("strike")) != _number(candidate.get("strike")):
            continue
        matches.append(row)
    if len(matches) != 1:
        return {}

    # The ranking/audit row is part of the same saved candidate snapshot, but
    # older collectors did not copy OI provenance into ``snapshots``.  Merge
    # only fields belonging to this exact contract so the report cannot show a
    # different OI date in another section.  A conflicting value is retained
    # as an explicit diagnostic instead of being silently overwritten.
    quote = dict(matches[0])
    candidate_identity = candidate.get("contract_identity") or {}
    candidate_con_id = (
        candidate_identity.get("conId") or candidate_identity.get("con_id")
        or candidate.get("conId") or candidate.get("con_id")
    )
    candidate_symbol = (
        candidate_identity.get("localSymbol") or candidate_identity.get("local_symbol")
        or candidate.get("localSymbol") or candidate.get("local_symbol")
    )
    candidate_strategy = candidate.get("strategy")

    def same_candidate(row: Any) -> bool:
        if not isinstance(row, dict):
            return False
        if row.get("ticker", ticker) != ticker or row.get("expiration", expiry) != expiry:
            return False
        if row.get("strategy") and row.get("strategy") != candidate_strategy:
            return False
        row_id = row.get("conId") or row.get("con_id")
        row_symbol = row.get("localSymbol") or row.get("local_symbol")
        if candidate_con_id and row_id is not None:
            return str(row_id) == str(candidate_con_id)
        if candidate_symbol and row_symbol:
            return row_symbol == candidate_symbol
        return False

    provenance_rows = [
        row for row in result.get("candidate_audit_rows") or [] if same_candidate(row)
    ]
    provenance_rows.extend(
        row for row in result.get("ranked") or []
        if same_candidate(row) and row not in provenance_rows
    )
    provenance_rows.append(candidate)
    provenance_fields = (
        "open_interest_as_of",
        "open_interest_as_of_source",
        "open_interest_as_of_status",
        "open_interest_observed_at",
        "open_interest_age_days",
        "open_interest_age_trading_days",
        "open_interest_freshness",
        "open_interest_source",
    )

    def provenance_missing(value: Any) -> bool:
        return value is None or str(value).strip().lower() in {
            "", "none", "unknown", "unavailable", "missing", "not_provided",
        }

    conflicts = []
    candidate_oi_values = [
        _number(row.get("open_interest", row.get("openInterest")))
        for row in provenance_rows if isinstance(row, dict)
    ]
    candidate_oi_values = [value for value in candidate_oi_values if value is not None]
    snapshot_oi = _number(quote.get("open_interest", quote.get("openInterest")))
    if snapshot_oi is not None and any(value != snapshot_oi for value in candidate_oi_values):
        conflicts.append("open_interest")
    elif snapshot_oi is None and candidate_oi_values and len(set(candidate_oi_values)) == 1:
        quote["open_interest"] = candidate_oi_values[0]
    elif len(set(candidate_oi_values)) > 1:
        conflicts.append("open_interest")

    for field in provenance_fields:
        snapshot_value = quote.get(field)
        source_values = list(dict.fromkeys(
            str(row.get(field)) for row in provenance_rows
            if isinstance(row, dict) and not provenance_missing(row.get(field))
        ))
        if len(source_values) > 1:
            conflicts.append(field)
        elif provenance_missing(snapshot_value) and source_values:
            source_value = next(
                row.get(field) for row in provenance_rows
                if isinstance(row, dict) and not provenance_missing(row.get(field))
            )
            quote[field] = source_value
        elif not provenance_missing(snapshot_value) and source_values and str(snapshot_value) != source_values[0]:
            conflicts.append(field)
    if conflicts:
        quote["open_interest_provenance_conflicts"] = conflicts
    return quote


def _observation_time(result: dict) -> str:
    times = [
        row.get("observed_at")
        for group in (result.get("underlying_price_lineage") or {}).values()
        for row in group.get("calculation_prices") or []
        if row.get("observed_at")
    ]
    timestamp = min(times) if times else result.get("generated_at")
    if not timestamp:
        return "未提供"
    try:
        observed = datetime.fromisoformat(str(timestamp).replace("Z", "+00:00"))
        if observed.tzinfo is None:
            return f"{observed:%Y-%m-%d %H:%M:%S}（原資料未註明時區）"
        eastern = observed.astimezone(ZoneInfo("America/New_York"))
        macau = observed.astimezone(ZoneInfo("Asia/Macau"))
        return f"{eastern:%Y-%m-%d %H:%M:%S} 美東／{macau:%Y-%m-%d %H:%M:%S} 澳門"
    except (TypeError, ValueError):
        return "未提供可識別的資料時間"


def build_ibkr_session_metadata(result: dict) -> dict:
    """Normalize read-only IBKR session provenance for saved reports."""
    result = result if isinstance(result, dict) else {}
    context = result.get("ibkr_context") or {}
    context = context if isinstance(context, dict) else {}
    api_status = result.get("api_status") or {}
    api_status = api_status if isinstance(api_status, dict) else {}
    metadata = result.get("metadata") or {}
    metadata = metadata if isinstance(metadata, dict) else {}
    prior = metadata.get("ibkr_session") or result.get("ibkr_session") or {}
    prior = prior if isinstance(prior, dict) else {}
    revaluation = result.get("revaluation_context")
    uses_saved_snapshot = (
        isinstance(revaluation, dict) and revaluation.get("ibkr_connection_attempted") is False
    )
    stated_mode = str(
        prior.get("ibkr_session_stated_by_user")
        or context.get("ibkr_session_stated_by_user")
        or api_status.get("ibkr_session_stated_by_user")
        or result.get("ibkr_session_stated_by_user")
        or ""
    ).strip().lower()
    if uses_saved_snapshot or stated_mode not in {"live", "paper"}:
        stated_mode = None

    explicit_enabled = next(
        (value for value in (
            prior.get("ibkr_enabled"),
            api_status.get("ibkr_enabled"),
            result.get("ibkr_enabled"),
        ) if value is not None),
        None,
    )
    explicit_connected = next(
        (value for value in (
            prior.get("ibkr_connected"),
            api_status.get("ibkr_connected"),
            context.get("ibkr_connected"),
        ) if value is not None),
        None,
    )
    connection_record = str(
        context.get("connection")
        or prior.get("connection")
        or api_status.get("connection")
        or ""
    ).strip().lower()
    failed_connection = connection_record in {
        "failed", "connection_failed", "error", "disconnected",
    }
    successful_connection = (
        explicit_connected is True
        or connection_record in {"connected", "success", "ok", "verified"}
    )
    enabled = bool(
        explicit_enabled is True and successful_connection and not failed_connection and not uses_saved_snapshot
    )
    connected = bool(enabled)

    market = context.get("market_data") or context.get("market_data_type") or {}
    if not market:
        market = prior.get("market_data") or {}
    if not market:
        market = api_status.get("market_data") or {}
    if isinstance(market, dict):
        market_type = market.get("code", market.get("market_data_type", market.get("type")))
        market_label = market.get("data_type") or market.get("name")
    else:
        market_type = market
        market_label = None
    if market_label is None:
        market_label = {
            1: "Live", 2: "Frozen", 3: "Delayed", 4: "Delayed frozen",
            "1": "Live", "2": "Frozen", "3": "Delayed", "4": "Delayed frozen",
        }.get(market_type)
    if connected is not True:
        market_type = None
        market_label = None

    connected_port = context.get("port", prior.get("ibkr_port", api_status.get("ibkr_port")))
    if uses_saved_snapshot:
        connected_port = None
    connected_mode = str(
        context.get("mode") or api_status.get("ibkr_mode") or ""
    ).strip().lower()
    if connected_mode not in {"live", "paper"}:
        connected_mode = None
    port_mode = None
    try:
        from data_layer.ibkr_client import resolve_ibkr_connection_target

        host = context.get("host", prior.get("ibkr_host", api_status.get("ibkr_host")))
        if connected_port is not None:
            matches = [
                candidate
                for candidate in ("live", "paper")
                if resolve_ibkr_connection_target(mode=candidate, host=host)["port"] == int(connected_port)
            ]
            if len(matches) == 1:
                port_mode = matches[0]
                connected_mode = port_mode
    except (TypeError, ValueError):
        connected_mode = None
    if not stated_mode and not uses_saved_snapshot:
        session_mismatch = "unknown (mode not stated)"
    elif connected_port is not None and port_mode is None and not uses_saved_snapshot:
        session_mismatch = "unknown (custom port)"
    else:
        session_mismatch = bool(
            stated_mode in {"live", "paper"}
            and connected_mode in {"live", "paper"}
            and stated_mode != connected_mode
        )
    session_source = (
        "user_stated" if stated_mode else
        "inferred_from_port" if port_mode else
        "unknown"
    )
    reported_mode = stated_mode if stated_mode else "unknown"

    timestamps = []
    underlying_observations = context.get("underlying_price_observed_at") or {}
    if not isinstance(underlying_observations, dict):
        underlying_observations = {}
    for value in underlying_observations.values():
        if value:
            timestamps.append(value)
    for row in result.get("candidate_audit_rows") or result.get("ranked") or []:
        if isinstance(row, dict):
            value = row.get("quote_observed_at") or row.get("observed_at") or row.get("captured_at")
            if value:
                timestamps.append(value)
    parsed_timestamps = []
    for value in timestamps:
        try:
            parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            if parsed.tzinfo is not None:
                parsed_timestamps.append(parsed)
        except (TypeError, ValueError):
            continue
    observed_at = max(parsed_timestamps).astimezone(ZoneInfo("UTC")) if parsed_timestamps else None
    configured_opra = prior.get("opra_subscribed", api_status.get("opra_subscribed"))
    if configured_opra is None:
        configured_opra = context.get("opra_subscribed") or "unknown_verify_in_client_portal"

    return {
        "ibkr_enabled": enabled,
        "ibkr_connected": connected,
        "ibkr_mode": reported_mode,
        "ibkr_session_stated_by_user": stated_mode,
        "ibkr_session_source": session_source,
        "session_mismatch": session_mismatch,
        "session_verification_status": "UNVERIFIED" if session_mismatch else None,
        "uses_saved_snapshot": uses_saved_snapshot,
        "ibkr_host": None if uses_saved_snapshot else context.get("host", prior.get("ibkr_host", api_status.get("ibkr_host"))),
        "ibkr_port": connected_port,
        "client_id": None if uses_saved_snapshot else context.get("client_id", prior.get("client_id", api_status.get("ibkr_client_id"))),
        "market_data_type": market_type,
        "market_data_type_label": market_label,
        "market_data_type_source": (
            context.get("market_data_type_source") or prior.get("market_data_type_source")
            or api_status.get("market_data_type_source")
            or ("live_session" if connected is True and market_type is not None else "unavailable")
        ),
        "opra_subscribed": configured_opra,
        "observed_at_et": observed_at.astimezone(ZoneInfo("America/New_York")).isoformat() if observed_at else None,
        "observed_at_local": observed_at.astimezone(ZoneInfo("Asia/Macau")).isoformat() if observed_at else None,
        "provider_timestamp": "not_provided_by_ibkr_api",
    }


def _ibkr_session_lines(session: dict) -> list[str]:
    enabled = {True: "是", False: "否", None: "未提供"}.get(session.get("ibkr_enabled"), "未提供")
    connected = {True: "是", False: "否", None: "未提供"}.get(session.get("ibkr_connected"), "未提供")
    mode = {"paper": "Paper", "live": "Live", "off": "關閉", "unknown": "未提供"}.get(
        session.get("ibkr_mode"), "未提供"
    )
    market_type = session.get("market_data_type")
    market_label = session.get("market_data_type_label") or "未提供"
    opra = session.get("opra_subscribed")
    if opra in (None, "unknown_verify_in_client_portal", "unknown — verify in Client Portal"):
        opra = "未知，請於 Client Portal 核實"
    mismatch = session.get("session_mismatch")
    mismatch_text = (
        mismatch if isinstance(mismatch, str)
        else "true" if mismatch is True else "false"
    )
    lines = [
        f"IBKR 工作階段：啟用={enabled}；連線={connected}；模式={mode}；連接埠={session.get('ibkr_port') or '未提供'}；Client ID={session.get('client_id') or '未提供'}。",
        f"用戶聲明工作階段：{session.get('ibkr_session_stated_by_user') or '未提供'}；來源={session.get('ibkr_session_source') or 'unknown'}；工作階段不符={mismatch_text}。",
        f"session_mismatch: {mismatch_text}。",
        f"市場資料類型：{market_type if market_type is not None else '未提供'}（{market_label}）；來源={session.get('market_data_type_source') or '未提供'}；OPRA={opra}。",
        f"本機觀察時間：美東={session.get('observed_at_et') or '未提供'}；澳門={session.get('observed_at_local') or '未提供'}；供應商時間戳={session.get('provider_timestamp') or '未提供'}。",
    ]
    if session.get("session_mismatch"):
        lines.append("此工作階段的結果標記為 UNVERIFIED（未核實）。")
    if session.get("ibkr_enabled") is False and not session.get("uses_saved_snapshot"):
        lines.extend([
            "IBKR 已停用，因此本次無法取得期權鏈；這是系統設定狀態，並非市場數據訂閱問題。",
            "決策狀態：NO_TRADE；原因：ibkr_disabled。",
        ])
    return lines


def _candidate_lines(result: dict, ticker: str, expiry: str, strategy: str, candidate: dict, *,
                     model_spot: float | None = None) -> list[str]:
    metrics = _metrics(candidate)
    if not metrics:
        return [f"{STRATEGIES[strategy]}：缺少可比較的共同模型結果。", ""]
    debit = strategy.startswith("long")
    premium = metrics.get("entry_debit_per_contract" if debit else "entry_credit_per_contract")
    profit = metrics.get("max_profit_per_contract")
    profit_text = "理論無上限" if strategy == "long_call" and profit is None else _money(profit)
    loss_text = "無上限" if metrics.get("max_loss_is_unlimited") else _money(metrics.get("max_loss_per_contract"))
    basis = "（備兌持股加賣出認購）" if metrics.get("position_basis") == "covered_stock_plus_call" else ""
    lines = [
        f"{STRATEGIES[strategy]}{basis}｜參考行使價 {_strike(candidate.get('strike'))}",
        f"  {'支付' if debit else '收取'}權利金 {_money(premium)}／張。",
        f"  損益兩平價 {_money(metrics.get('breakeven'))}。",
        f"  最大盈利 {profit_text}；最大虧損 {loss_text}。",
        f"  模型預期損益 {_money(metrics.get('expected_value_per_contract'), signed=True)}／張。",
        f"  預測波動率 EV {_money(metrics.get('ev_forecast_vol', metrics.get('ev_forecast', metrics.get('expected_value_per_contract'))), signed=True)}／張；"
        f"市場 IV {_percent(metrics.get('market_iv_decimal'))} 下 EV {_money(metrics.get('ev_at_market_iv'), signed=True)}／張。",
        f"  預期損益／最大風險 {_percent(metrics.get('expected_return_on_max_loss'))}。",
        f"  到期獲利機率 {_percent(metrics.get('probability_of_profit_at_expiry'), probability=True)}。",
        f"  期間觸及行使價機率 {_percent(metrics.get('probability_of_touch_strike'), probability=True)}。",
    ]
    direction_assessment = metrics.get("direction_assessment")
    if direction_assessment:
        direction_label = {
            "aligned": "順勢", "against": "逆勢",
            "neutral": "中性", "unavailable": "未取得",
        }.get(direction_assessment, "待覆核")
        lines.append(f"  direction: {direction_assessment}（{direction_label}）。")
    if not debit:
        lines.extend([
            f"  模型資金需求 {_money(metrics.get('capital_required_per_contract'))}。",
            "  實際保證金及交收條件須再確認。",
        ])
    if (_number(metrics.get("expected_value_per_contract")) or 0) < 0:
        lines.append("  判讀：此模型估計的預期損益為負，不宜只因價內或觸價機率高而建倉。")
    quote = _find_quote(result, ticker, expiry, candidate)
    spot = model_spot or _number((quote.get("stock_quote_context") or {}).get("price"))
    strike = _number(candidate.get("strike"))
    if spot and strike and metrics.get("probability_of_touch_strike") == 1:
        already = spot >= strike if strategy.endswith("call") else spot <= strike
        if already:
            lines.append("  觸價解讀：現價已在該行使價的價內一側，100% 並不代表未來一定獲利。")
    lines.append("")
    return lines


def _trading_context(result: dict, ticker: str) -> dict:
    context = (result.get("trading_context_by_ticker") or {}).get(ticker) or {}
    if context.get("ticker") != ticker:
        return {}
    try:
        source = datetime.fromisoformat(str(result.get("evaluation_time") or result.get("generated_at")).replace("Z", "+00:00"))
        evaluated = datetime.fromisoformat(str(context.get("evaluation_time")).replace("Z", "+00:00"))
        if source.tzinfo is None or evaluated.tzinfo is None or abs((evaluated - source).total_seconds()) > 1800:
            return {}
    except (TypeError, ValueError):
        return {}
    return context


def _trading_context_lines(context: dict) -> list[str]:
    trend, daily = context.get("technical") or {}, context.get("daily") or {}
    lines = ["技術方向與關鍵價位"]
    if trend.get("status") != "available":
        lines.append("本次缺少可用的完整日線，暫不能確認技術方向及支撐阻力。")
    else:
        label = {"Bullish": "偏多", "Bearish": "偏空", "Neutral": "中性"}.get(trend.get("trend"), "未確認")
        basis = "本次正股報價" if trend.get("price_basis") == "observed_quote" else "最近完整交易日收市價"
        lines.append(f"日線方向：{label}；參考{basis} {_money(trend.get('price'))}。")
        lines.append(f"日線截至 {daily.get('last_session', '未提供')}，資料來源 {daily.get('source', '未提供')}。")
        rsi = _number(trend.get("rsi"))
        histogram = _number((trend.get("macd") or {}).get("histogram"))
        if rsi is not None:
            lines.append(f"相對強弱指標（14 期）：{rsi:.2f}。")
        if histogram is not None:
            momentum = "向上" if histogram > 0 else "向下" if histogram < 0 else "中性"
            lines.append(f"平滑異同移動平均線柱狀動量：{momentum}。")
        levels = context.get("levels") or {}
        if levels.get("status") == "available":
            lines.append(f"最近 20 個完整交易日區間：{_money(levels.get('range_low'))} 至 {_money(levels.get('range_high'))}。")
            support, resistance = levels.get("nearest_support"), levels.get("nearest_resistance")
            lines.append(f"近期區間及均線的最近下方參考位：{_money(support)}；上方參考位：{_money(resistance)}。")
            lines.append("上述價位來自歷史高低及均線，突破後不保證回到區間。")
        missing = trend.get("missing_sma_periods") or []
        if missing:
            lines.append("缺少 " + "、".join(str(value) for value in missing) + " 期均線，這些缺項沒有當作偏空訊號。")
    intra, entry = context.get("intraday") or {}, context.get("entry_exit") or {}
    if _number(intra.get("vwap")) is not None:
        last_bar = intra.get("last_bar_closed_at") or intra.get("last_bar")
        if last_bar:
            try:
                parsed_bar = datetime.fromisoformat(str(last_bar))
                if parsed_bar.tzinfo is None:
                    raise ValueError("intraday_bar_timezone_missing")
                observed_bar = parsed_bar.astimezone(ZoneInfo("America/New_York"))
                stamp_label = "收線時間" if intra.get("last_bar_closed_at") else "開始時間"
                lines.append(f"日內資料來源 {intra.get('source', '未提供')}；最新完整 K 線{stamp_label} "
                             f"{observed_bar:%Y-%m-%d %H:%M} 美東。")
            except (TypeError, ValueError):
                lines.append(f"日內資料來源 {intra.get('source', '未提供')}；最新完整 K 線時間未提供。")
        lines.append(f"本交易日已完成 15 分鐘 K 線估算的成交量加權均價：{_money(intra.get('vwap'))}；"
                     f"開盤首 15 分鐘區間 {_money(intra.get('opening_low'))} 至 {_money(intra.get('opening_high'))}。")
    if entry.get("status") == "conditional_observation":
        if entry.get("direction") == "Bullish":
            lines.append(f"做多觀察：正股站上 {_money(entry.get('bullish_trigger'))} 並維持，"
                         f"跌回 {_money(entry.get('bullish_invalidation'))} 下方時重估方向。")
        elif entry.get("direction") == "Bearish":
            lines.append(f"做空觀察：正股跌破 {_money(entry.get('bearish_trigger'))} 並維持，"
                         f"回升至 {_money(entry.get('bearish_invalidation'))} 上方時重估方向。")
        if entry.get("direction") in {"Bullish", "Bearish"}:
            lines.append("目前日內條件" + ("與日線同向。" if entry.get("intraday_alignment") else "尚未與日線同向。"))
        else:
            lines.append("日線方向中性，等待方向明確後再評估入場。")
    else:
        lines.append("尚無同時符合完整日內資料及新鮮報價的入場確認，暫不提供即時入場訊號。")
    lines.extend(["以上是正股觀察及方向失效條件；期權止盈／止損仍須按該合約即時報價、價差及時間價值另行設定。", ""])
    return lines


def _event_lines(context: dict, expiry: str) -> list[str]:
    event = context.get("earnings") or {}
    lines = ["期間事件"]
    try:
        in_period = event.get("date") and datetime.fromisoformat(event["date"]).date() <= datetime.fromisoformat(expiry).date()
    except (TypeError, ValueError):
        in_period = False
    if event.get("status") in {"estimated", "provider_calendar"} and in_period:
        quality = "歷史推算，尚未確認" if event["status"] == "estimated" else "供應商日曆，仍須核對公司公告"
        time_label = {"bmo": "盤前", "amc": "盤後", "dmh": "盤中"}.get(event.get("time"), "時間未確認")
        lines.append(f"財報日期：{event['date']}（{time_label}；{quality}；來源 {_status_label(event.get('source'))}）。")
        if event.get("days_until") == 0:
            lines.append("財報日期是本交易日，須先確認是否已公布；本次不能判定當日事件已消化。")
        lines.append("財報可能造成跳空及隱含波動率回落，須把持倉是否跨財報列為建倉條件。")
    elif event.get("status") in {"estimated", "provider_calendar"}:
        lines.append("已取得的下一財報日期在本到期日之後；不能據此排除其他期間事件。")
    else:
        lines.append("本次未取得可核對且符合資料時間的財報日曆，不能當作期間沒有財報。")
    lines.extend(["除息及其他重大事件尚未完整核對。", ""])
    return lines


def _fixed(value: Any, digits: int = 4) -> str:
    number = _number(value)
    if number is None:
        return "未提供"
    return f"{number:,.{digits}f}"


def _status_label(value: Any) -> str:
    labels = {
        "available": "可用",
        "High": "高", "Medium": "中", "Low": "低",
        "Live": "即時",
        "Frozen": "凍結",
        "Delayed": "延遲",
        "Delayed frozen": "延遲凍結",
        "observed_quote": "觀察到的正股報價",
        "daily_ohlcv_plus_option_chain_iv": "日線成交資料加期權鏈 IV",
        "option_chain_iv": "期權鏈隱含波動率",
        "estimated": "歷史推算",
        "strategy_scoped_diagnostic_ev_feature_rank": "各策略內 EV 與品質特徵診斷排名",
        "ibkr_authoritative": "IBKR 權威欄位",
        "unverified": "未驗證",
        "verified": "已驗證",
        "USD per volatility point": "每波動率百分點美元",
        "calendar_days": "日曆日",
        "trading_days": "交易日",
        "unavailable": "不可用",
        "blocked": "已阻擋",
        "pass": "通過",
        "fail": "失敗",
        "degraded": "降級",
        "unknown": "未知",
        "not_available_from_reqMktData": "IBKR reqMktData 未提供",
        "not_available_from_ticker": "IBKR Ticker 未提供",
        "ibkr_snapshot": "IBKR 快照",
    }
    if value is None or value == "":
        return "未提供"
    return labels.get(str(value), str(value))


def _reason_label(value: Any) -> str:
    labels = {
        "entry_price_below_intrinsic": "入場報價低於內含價值",
        "exchange_provenance_missing": "缺少報價交易所來源",
        "invalid_or_missing_entry_quote": "入場報價無效或缺失",
        "invalid_quote_value": "報價數值無效",
        "one_sided_or_missing_quote": "單邊報價或報價缺失",
        "open_interest_not_fresh": "未能確認未平倉合約數據的新鮮度",
        "open_interest_age_unavailable": "未能確認未平倉合約數據日期",
        "quote_condition_unverified": "無法驗證報價條件",
        "wide_spread": "買賣價差過闊",
        "stale_quote": "報價過時",
        "crossed_market": "買賣盤交叉",
        "outside_rth_unverified": "無法確認正常交易時段報價",
        "unlimited_loss_not_suitable": "無限損失不適合作為未覆核策略",
        "forecast_unavailable": "缺少波動率預測",
        "joint_model_unavailable": "共同模型不可用",
        "stock_and_option_model_underlying_are_different_snapshots": "正股與期權模型參照價未能通過時間及價格一致性檢查",
    }
    return labels.get(str(value), str(value))


def _quality_snapshot(result: dict, decision: dict) -> dict:
    """Return compact candidate and blocker counts for the user-facing summary."""
    quality = result.get("candidate_execution_quality") or {}
    summaries = decision.get("strategy_summary") or {}
    strategy_counts = {}
    for strategy, summary in summaries.items():
        if not isinstance(summary, dict):
            continue
        bucket = (quality.get("by_strategy") or {}).get(strategy) or {}
        candidate_count = bucket.get("candidate_count", summary.get("candidate_count", 0))
        review_count = bucket.get("review_candidate_count", summary.get("eligible_count", 0))
        diagnostic_count = bucket.get(
            "diagnostic_only_count",
            max((_number(candidate_count) or 0) - (_number(review_count) or 0), 0),
        )
        diagnostic = summary.get("diagnostic_candidate") or {}
        blockers = bucket.get("blocker_counts") or summary.get("selection_blocker_counts") or {}
        strategy_counts[strategy] = {
            "candidate_count": int(_number(candidate_count) or 0),
            "review_count": int(_number(review_count) or 0),
            "diagnostic_count": int(_number(diagnostic_count) or 0),
            "strike": diagnostic.get("strike"),
            "blockers": blockers,
        }

    candidate_count = quality.get("candidate_count")
    if candidate_count is None:
        candidate_count = result.get("candidate_count")
    if candidate_count is None:
        candidate_count = decision.get("candidate_count")
    if candidate_count is None:
        candidate_count = sum(item["candidate_count"] for item in strategy_counts.values())
    review_count = quality.get("review_candidate_count")
    if review_count is None:
        review_count = decision.get("eligible_count")
    if review_count is None:
        review_count = sum(item["review_count"] for item in strategy_counts.values())
    diagnostic_count = quality.get("diagnostic_only_count")
    if diagnostic_count is None:
        diagnostic_count = max((_number(candidate_count) or 0) - (_number(review_count) or 0), 0)
    blockers = quality.get("blocker_counts") or {}
    if not blockers:
        for item in strategy_counts.values():
            for reason, count in (item["blockers"] or {}).items():
                blockers[reason] = (_number(blockers.get(reason)) or 0) + (_number(count) or 0)
    return {
        "candidate_count": int(_number(candidate_count) or 0),
        "review_count": int(_number(review_count) or 0),
        "diagnostic_count": int(_number(diagnostic_count) or 0),
        "blockers": blockers,
        "counterfactual_review_count": quality.get(
            "counterfactual_review_candidate_count_after_removing_provider_evidence_gates"
        ),
        "by_strategy": strategy_counts,
    }


def _quality_summary_lines(result: dict, decision: dict) -> list[str]:
    """Render a short explanation of NO_TRADE before the detailed sections."""
    snapshot = _quality_snapshot(result, decision)
    blocker_rows = [
        (_reason_label(reason), _fixed(count, 0))
        for reason, count in sorted(
            snapshot["blockers"].items(),
            key=lambda item: (-(_number(item[1]) or 0), str(item[0])),
        )
        if (_number(count) or 0) > 0
    ]
    lines = [
        "候選與品質閘門",
        f"本次共計 {snapshot['candidate_count']:,} 個策略候選；可供覆核 {snapshot['review_count']:,} 個；僅供診斷 {snapshot['diagnostic_count']:,} 個。",
    ]
    if snapshot["review_count"] == 0 and snapshot["diagnostic_count"]:
        lines.append("四個策略都有計算和排名，但沒有任何合約通過建倉品質閘門，因此決策結果為 NO_TRADE（暫不建倉）。")
    elif snapshot["review_count"]:
        lines.append("部分候選已通過資料品質閘門，仍須按策略用途、方向及帳戶風險覆核。")
    else:
        lines.append("本次沒有可供比較的有效候選，未能形成策略建議。")
    if blocker_rows:
        lines.append("候選阻擋原因（同一候選可有多項，數字不可相加）：")
        lines.extend(f"  - {label}：{count} 列" for label, count in blocker_rows[:6])
    counterfactual = snapshot.get("counterfactual_review_count")
    if counterfactual is not None and snapshot["review_count"] == 0:
        lines.append(
            f"敏感度檢查：暫時排除提供者證據閘門後，仍只有 {_fixed(counterfactual, 0)} 個候選通過；"
            "此診斷不會改變實際建倉規則。"
        )
    lines.append("")
    lines.append("各策略覆核狀態")
    for strategy, label in STRATEGIES.items():
        item = snapshot["by_strategy"].get(strategy) or {
            "candidate_count": 0, "review_count": 0, "diagnostic_count": 0,
            "strike": None, "blockers": {},
        }
        strike = _strike(item.get("strike")) if item.get("strike") is not None else "未提供"
        reasons = []
        for reason, count in sorted((item.get("blockers") or {}).items(), key=lambda pair: -(_number(pair[1]) or 0)):
            if (_number(count) or 0) > 0:
                reasons.append(_reason_label(reason))
        reason_text = "、".join(dict.fromkeys(reasons[:3])) if reasons else "未提供阻擋統計"
        lines.extend([
            f"{label}：候選 {item['candidate_count']:,}；可覆核 {item['review_count']:,}；僅供診斷 {item['diagnostic_count']:,}；診斷首選行使價 K={strike}。",
            f"主要阻擋：{reason_text}。",
            "",
        ])
    return lines


def _candidate_rank_row(result: dict, ticker: str, expiry: str, candidate: dict) -> dict:
    """Find a saved ranking row by contract identity, never by strike alone."""
    identity = candidate.get("contract_identity") or {}
    con_id = identity.get("conId") or identity.get("con_id")
    local_symbol = identity.get("localSymbol") or identity.get("local_symbol")
    for row in result.get("candidate_audit_rows") or result.get("ranked") or []:
        if not isinstance(row, dict):
            continue
        if row.get("ticker", ticker) != ticker or row.get("expiration", expiry) != expiry:
            continue
        if row.get("strategy") != candidate.get("strategy"):
            continue
        row_id = row.get("conId") or row.get("con_id")
        row_symbol = row.get("localSymbol") or row.get("local_symbol")
        if con_id and str(row_id) == str(con_id):
            return row
        if not con_id and local_symbol and row_symbol == local_symbol:
            return row
    return {}


_GATE_LABELS = {
    "provider_evidence": "提供者證據",
    "quote": "入場報價",
    "execution": "執行品質",
    "liquidity": "流動性",
    "model_ev": "模型預期值",
    "direction": "技術方向",
    "risk_and_capital": "風險與資金",
}

_GATE_REASON_LABELS = {
    "exchange_provenance_missing,quote_condition_unverified": "交易所來源及報價條件未提供",
    "provider_evidence_warnings_do_not_block_execution_review": "提供者欄位缺失只作警告，不單獨阻擋覆核",
    "ranking_feature_only_no_standalone_trade_threshold": "只作排名特徵，沒有獨立交易門檻",
    "diagnostic_expected_value_available": "診斷模型預期值可計算",
    "direction_unavailable_or_not_aligned": "方向資料未取得或策略方向未對齊",
    "assignment_capital_unverified": "指派資金或備兌條件未核實",
    "valid_two_sided_entry_quote": "入場買賣價有效且雙邊齊備",
    "invalid_or_missing_entry_quote": "入場買賣價缺失、交叉或低於內含價值",
    "direction_assessment_only_not_a_selection_gate": "方向只作獨立策略評估，不作選擇閘門",
    "direction_unavailable_or_neutral": "方向資料未取得或屬中性",
}

_GATE_THRESHOLD_LABELS = {
    "provider metadata gaps are warnings and cannot prove quote execution quality": "提供者欄位缺失只可列為警告，不能證明可成交品質",
    "valid, current, two-sided executable entry quote and no hard execution blockers": "入場報價有效、最近觀察、具雙邊報價且沒有硬性執行阻擋",
    "reported as ranking inputs; no independent hard threshold configured": "只報告為排名輸入，未設定獨立硬性門檻",
    "input completeness only; expected value is a model estimate, not calibrated win rate or trade approval": "只檢查輸入完整性；預期值是模型估計，不是校準勝率或交易批准",
    "directional strategy must agree with available technical bias; neutral/unavailable is not an alignment": "方向性策略必須與可用技術方向一致；中性或未取得不算一致",
    "finite-risk structure and verified required capital/coverage for short positions": "短倉須有有限風險結構及已核實的資金／備兌條件",
}


def _gate_scalar_text(value: Any) -> str:
    if isinstance(value, bool):
        return "是" if value else "否"
    if value is None:
        return "未提供"
    if isinstance(value, float):
        if not math.isfinite(value):
            return "未提供"
        return f"{value:.4g}"
    return str(value)


def _gate_value_text(value: Any) -> str:
    if isinstance(value, dict):
        account_keys = {
            "account", "account_id", "accountid", "ibkr_account", "ibkr_account_id",
            "account_number", "accountnumber", "managed_account", "managed_accounts", "acct",
        }
        parts = []
        for key, item in value.items():
            normalized_key = str(key).lower().replace('-', '_')
            rendered = "***REDACTED***" if normalized_key in account_keys else _gate_value_text(item)
            parts.append(f"{key}={rendered}")
        return "\uFF1B".join(parts) or "\u672A\u63D0\u4F9B"
    if isinstance(value, (list, tuple)):
        return "\u3001".join(_gate_value_text(item) for item in value) or "\u672A\u63D0\u4F9B"
    text = _gate_scalar_text(value)
    return re.sub(r"\b(?:DU|DF|U|F)\d{5,}\b", "***REDACTED***", text, flags=re.IGNORECASE)

def _event_gate_text(context: dict, expiry: str) -> str:
    event = context.get("earnings") or {}
    event_date = event.get("date")
    if not event_date:
        return "未提供（本次沒有財報事件日期證據）"
    try:
        crosses = datetime.fromisoformat(str(event_date)).date() <= datetime.fromisoformat(expiry).date()
    except (TypeError, ValueError):
        return "未提供（財報日期格式無法核對）"
    status = "會跨越到期日" if crosses else "不會跨越到期日"
    source = event.get("source") or "來源未提供"
    return f"{status}；事件日={event_date}；狀態={event.get('status') or '未提供'}；來源={source}"


def _final_gate_lines(result: dict, ticker: str, expiry: str, decision: dict) -> list[str]:
    """Render the saved final-condition evidence without inventing missing gates."""
    context = _trading_context(result, ticker)
    lines = [
        "",
        "交易條件檢查（Final Gates）",
        "本段只列出同一保存快照已有的條件證據；未提供的項目不視為通過。",
        "模型 EV 閘門記錄排名引擎的預期值輸入；逐策略詳解的共用分布 EV 是另一計算口徑，兩者數值不應直接視為同一結果。",
    ]
    for strategy, label in STRATEGIES.items():
        summary = (decision.get("strategy_summary") or {}).get(strategy) or {}
        candidate = summary.get("best_candidate") or summary.get("diagnostic_candidate")
        lines.append("")
        lines.append(f"  {label}")
        if not isinstance(candidate, dict):
            lines.append("    沒有保存可供逐 gate 覆核的候選。")
            continue
        row = _candidate_rank_row(result, ticker, expiry, candidate)
        gates = row.get("gates") or []
        gate_by_name = {
            str(item.get("gate")): item for item in gates if isinstance(item, dict) and item.get("gate")
        }

        def append_gate(name: str) -> None:
            gate = gate_by_name.get(name)
            if not gate:
                lines.append(f"    {_GATE_LABELS.get(name, name)}：未提供 gate 證據。")
                return
            passed = "通過" if gate.get("passed") is True else "未通過"
            severity = {"BLOCKER": "硬性阻擋", "WARNING": "警告", "INFO": "資訊"}.get(
                str(gate.get("severity") or ""), str(gate.get("severity") or "未提供")
            )
            reason = _GATE_REASON_LABELS.get(str(gate.get("reason")), str(gate.get("reason") or "未提供"))
            threshold = _GATE_THRESHOLD_LABELS.get(
                str(gate.get("threshold")), str(gate.get("threshold") or "未提供")
            )
            lines.append(
                f"    {_GATE_LABELS.get(name, name)}：{passed}（{severity}）；"
                f"原因={reason}；實際值={_gate_value_text(gate.get('value'))}；門檻={threshold}。"
            )

        append_gate("direction")
        append_gate("provider_evidence")
        append_gate("quote")
        append_gate("execution")
        lines.append(f"    財報跨期檢查：{_event_gate_text(context, expiry)}。")
        if strategy == "short_put":
            module22 = row.get("module22_short_put_filter") or row.get("module22_filter")
            if module22 is None:
                lines.append("    Module 22 短 Put 過濾：未提供本次跨標的掃描的 Module 22 過濾證據。")
            else:
                lines.append(f"    Module 22 短 Put 過濾：{_gate_value_text(module22)}。")
        else:
            lines.append("    Module 22 短 Put 過濾：不適用此策略。")
        append_gate("risk_and_capital")
        expiry_scope = row.get("module27_expiry_scope") or row.get("expiry_scope")
        if expiry_scope is None:
            lines.append("    Module 27 到期日範圍：未執行多期限比較；本報告只覆核指定到期日。")
        else:
            lines.append(f"    Module 27 到期日範圍：{_gate_value_text(expiry_scope)}。")
        execution_gate = row.get("execution_gate")
        execution_label = {
            "pass": "通過",
            "review_required": "需要人工覆核",
            "blocked": "阻擋",
        }.get(str(execution_gate), "未提供")
        lines.append(f"    最終執行 wrapper：{execution_label}；保存狀態={execution_gate or '未提供'}。")
        account = result.get("account_evidence") or {}
        if account:
            lines.append(f"    account_context：{_gate_value_text(account.get('status') or '未提供')}。")
        else:
            lines.append("    account_context：未提供；本次沒有帳戶現金／保證金證據。")

        failed = [
            gate for gate in gates
            if isinstance(gate, dict) and gate.get("passed") is not True
            and str(gate.get("severity") or "").upper() == "BLOCKER"
            and gate.get("gate") != "provider_evidence"
        ]
        if failed:
            remaining = "、".join(_GATE_LABELS.get(str(gate.get("gate")), str(gate.get("gate"))) for gate in failed)
            lines.append(f"    排除提供者證據警告後的剩餘硬性阻擋：{remaining}。")
        else:
            lines.append("    排除提供者證據警告後：沒有保存的硬性阻擋 gate。")
    return lines


def _model_interpretation_lines(strategy: str, candidate: dict, metrics: dict, quote: dict, row: dict) -> list[str]:
    blockers = []
    blockers.extend(metrics.get("selection_blockers") or [])
    blockers.extend(candidate.get("execution_block_reasons") or [])
    blockers.extend(row.get("execution_block_reasons") or [])
    blockers = list(dict.fromkeys(_reason_label(item) for item in blockers if item))
    expected_value = _number(metrics.get("expected_value_per_contract"))
    if expected_value is None:
        expected_value = _number(row.get("diagnostic_expected_value_per_contract"))
    if blockers:
        lines = ["本模型只供診斷，因為品質或執行閘門未通過。", "主要阻擋原因："]
        lines.extend(f"      - {blocker}" for blocker in blockers)
    elif expected_value is not None and expected_value < 0:
        lines = ["模型預期損益為負，不宜只按觸價機率或價內狀態建倉。"]
    elif expected_value is not None:
        lines = ["模型預期損益為正，但仍須確認成交、帳戶風險和未校準機率。"]
    else:
        lines = ["本模型缺少可比較的預期損益，不能作出交易結論。"]
    if strategy == "short_put":
        lines.append("賣出認沽只適合願意按行使價接貨並能承擔下跌風險的使用者。")
    elif strategy == "short_call":
        lines.append("賣出認購須確認備兌持股或已核准的風險上限；裸賣損失可能無上限。")
    elif strategy.startswith("long"):
        iv = _number(quote.get("implied_volatility_percent"))
        hv = _number(row.get("realized_volatility_pct"))
        if iv is not None and hv is not None and iv > hv:
            lines.append("目前 IV 高於保存的 HV，買入權利金可能包含較高波動率成本。")
    return lines


def _strategy_rank_detail_lines(result: dict, ticker: str, expiry: str, strategy: str) -> list[str]:
    rows = [
        row for row in result.get("ranked") or []
        if isinstance(row, dict)
        and row.get("ticker", ticker) == ticker
        and row.get("expiration", expiry) == expiry
        and row.get("strategy") == strategy
    ]
    rows.sort(key=lambda row: (
        _number(row.get("strategy_rank")) if _number(row.get("strategy_rank")) is not None else math.inf,
        -(_number(row.get("ranking_score")) or 0),
    ))
    label = STRATEGIES.get(strategy, strategy)
    if not rows:
        return [f"    策略診斷排名：本次未保存 {label} 的排名列。"]
    lines = [f"    策略診斷前三名（只在此策略內比較；分數不是勝率）："]
    decision = (result.get('joint_decision_by_ticker_expiry') or {}).get(f'{ticker}:{expiry}') or {}
    common_candidates = ((decision.get('strategy_summary') or {}).get(strategy) or {}).get('diagnostic_top_candidates') or []
    for index, row in enumerate(rows[:3], start=1):
        common = next((candidate.get('joint_metrics') or {} for candidate in common_candidates
                       if (candidate.get('contract_identity') or {}).get('conId') is not None
                       and str((candidate.get('contract_identity') or {})['conId']) == str(row.get('conId') or row.get('con_id'))), {})
        common_available = common.get('status') == 'available'
        ev = common.get('expected_value_per_contract') if common_available else row.get('diagnostic_expected_value_per_contract')
        forecast_ev = common.get('ev_forecast_vol', common.get('ev_forecast', ev)) if common_available else (
            row.get('ev_forecast_vol', row.get('ev_forecast', ev))
        )
        market_iv = common.get('market_iv_decimal') if common_available else None
        market_iv_ev = common.get('ev_at_market_iv') if common_available else None
        pop = common.get('probability_of_profit_at_expiry') if common_available else row.get('diagnostic_probability_of_profit')
        model_label = '共用分布模型' if common_available else '原特徵引擎診斷'
        quote = _find_quote(result, ticker, expiry, row)
        oi_value = quote.get("open_interest") if quote.get("open_interest") is not None else row.get("open_interest")
        oi = _fixed(oi_value, 0) if _number(oi_value) is not None else "未提供"
        oi_date = _format_open_interest_as_of(
            quote.get("open_interest_as_of") or row.get("open_interest_as_of"),
            quote.get("open_interest_as_of_source") or row.get("open_interest_as_of_source"),
        )
        volume_value = quote.get("volume") if quote.get("volume") is not None else row.get("volume")
        volume = _fixed(volume_value, 0) if _number(volume_value) is not None else "未提供"
        oi_conflicts = quote.get("open_interest_provenance_conflicts") or []
        oi_warning = "；來源不一致，未核實" if oi_conflicts else ""
        quote_time = row.get("quote_observed_at") or row.get("observed_at") or "觀察時間未提供"
        gate = "受阻／僅供診斷" if row.get("execution_blocked", True) else "可供覆核"
        reasons = list(dict.fromkeys(_reason_label(value) for value in row.get("execution_block_reasons") or []))
        reason_text = "；阻擋：" + "、".join(reasons) if reasons else ""
        components = row.get("ranking_components") or {}
        component_labels = (
            ("delta_band_fit", "Delta 適配"),
            ("premium_greek_fit", "權利金 Greeks 適配"),
            ("gamma_theta_fit", "Gamma／Theta 適配"),
            ("iv_hv_fit", "IV/HV 適配"),
            ("surface_fit", "曲面適配"),
            ("liquidity", "流動性"),
            ("spread_quality", "價差品質"),
            ("capital_efficiency", "資金效率"),
            ("risk_penalty", "風險扣分"),
        )
        greek_metrics = row.get("premium_greeks") or {}
        greek_values = []
        for key, label, unit in (
            ("theta_pct_of_entry_premium_per_day", "Theta／權利金", "%／日"),
            ("vega_pct_of_entry_premium_per_vol_point", "Vega／權利金", "%／波動率百分點"),
            ("gamma_theta_breakeven_move", "Gamma 抵銷單日 Theta 所需股價變動", " 美元"),
        ):
            if _number(greek_metrics.get(key)) is not None:
                greek_values.append(f"{label} {_fixed(greek_metrics[key], 2)}{unit}")
        component_values = [
            f"{label} {_fixed(components.get(key), 2)}"
            for key, label in component_labels if _number(components.get(key)) is not None
        ]
        component_lines = [
            "、".join(component_values[offset:offset + 4])
            for offset in range(0, len(component_values), 4)
        ] or ["未提供"]
        fallback_note = (
            "（缺少排名輸入；僅供內部排序）"
            if row.get("ranking_component_fallbacks")
            else ""
            if row.get("ranking_score_input_status") == "provided_inputs"
            else "（舊報告分項基準未確認）"
        )
        lines.extend([
            f"      {index}. K={_strike(row.get('strike'))}；排名={_fixed(row.get('strategy_rank'), 0)}；"
            f"診斷分數={_fixed(row.get('ranking_score'), 2)}{fallback_note}。",
            f"         Delta={_fixed(row.get('delta'), 4)}；IV={_percentage_points(row.get('implied_volatility_percent'))}。",
            *(["         " + "；".join(greek_values) + "。"] if greek_values else []),
            f"         行情：買價/賣價={_money(row.get('bid'))}/股 / {_money(row.get('ask'))}/股。",
            f"         報價品質：價差={_percentage_points(row.get('spread_pct'))}。",
            f"         流動性：OI={oi}（{oi_date}{oi_warning}）；成交量={volume}。",
            f"         {model_label}：診斷 EV {_money(ev, signed=True)}／張；"
            f"到期獲利機率 {_percent(pop, probability=True)}。",
            f"         EV 對照：預測波動率 EV {_money(forecast_ev, signed=True)}／張；"
            f"市場 IV {_percent(market_iv)}；市場 IV EV {_money(market_iv_ev, signed=True)}／張。",
            f"         排名分項：{component_lines[0]}。",
            *[f"         {part}。" for part in component_lines[1:]],
            f"         數據來源：{_status_label(row.get('snapshot_source'))}；本機觀察 {quote_time}。",
            f"         供應商時間：{row.get('source_timestamp') or '未提供'}。",
            f"         資格：{gate}{reason_text}",
            "",
        ])
    return lines


def _model_detail_lines(result: dict, ticker: str, expiry: str, decision: dict) -> list[str]:
    """Render the legacy-style per-model detail from the same saved scan.

    The cross-ticker scan does not run the legacy fundamental modules. This
    section therefore reports only values present in the saved scan and labels
    omitted legacy modules explicitly instead of refetching or inventing data.
    """
    key = f"{ticker}:{expiry}"
    forecast = ((result.get("forecast_context") or {}).get("contexts") or {}).get(key) or {}
    forecast_components = forecast.get("components") or {}
    lineage = (result.get("underlying_price_lineage") or {}).get(key) or {}
    calculation_prices = lineage.get("calculation_prices") or []
    ranking_method = result.get("ranking_method") or decision.get("ranking_basis") or "未提供"
    quality = result.get("candidate_execution_quality") or {}
    candidate_count = quality.get("candidate_count", result.get("candidate_count"))
    review_count = quality.get("review_candidate_count", decision.get("eligible_count"))
    diagnostic_count = quality.get("diagnostic_only_count")
    if diagnostic_count is None and candidate_count is not None:
        diagnostic_count = max((_number(candidate_count) or 0) - (_number(review_count) or 0), 0)
    lines = [
        "",
        "=" * 64,
        "逐模型輸入與計算詳解",
        "=" * 64,
        "本段只使用本次同一批保存行情和計算結果，沒有再次向 IBKR 請求資料。",
        "每個模型均列出主要輸入、輸出和簡短判讀；模型機率仍不是歷史勝率。",
        "",
        "模型 1：正股技術方向模型",
    ]
    technical = ((result.get("trading_context_by_ticker") or {}).get(ticker) or {}).get("technical") or {}
    if technical.get("status") == "available":
        lines.extend([
            f"  輸入：正股價格 {_money(technical.get('price'))}；資料基準 {_status_label(technical.get('price_basis'))}。",
            f"  輸出：方向={ {'Bullish': '偏多', 'Bearish': '偏空', 'Neutral': '中性'}.get(technical.get('trend'), '未確認') }；"
            f"RSI={_fixed(technical.get('rsi'), 2)}；ADX={_fixed(technical.get('adx'), 2)}；"
            f"MACD 柱={_fixed((technical.get('macd') or {}).get('histogram'), 4)}。",
            "  判讀：技術方向只作市場背景，不會直接把模型機率調高。",
        ])
    else:
        lines.append("  本次未取得可用的完整技術方向資料。")

    lines.extend([
        "",
        "模型 2：波動率預測與 IV／HV 模型",
        f"  輸入：預測來源={_status_label(forecast.get('provenance', {}).get('source') or forecast.get('model_name'))}；"
        f"日線資料點={_fixed((forecast.get('provenance') or {}).get('daily_points'), 0)}；"
        f"期權 IV 來源={_status_label((forecast.get('provenance') or {}).get('option_iv', {}).get('source'))}。",
        f"  輸出：預測年化波動率={_percent(forecast.get('forecast_volatility'))}；"
        f"已實現波動率錨點={_percent(forecast_components.get('realized_anchor'))}；"
        f"當前 IV 錨點={_percent(forecast_components.get('current_iv'))}；"
        f"曲面狀態={_status_label(forecast_components.get('surface_fit_mode'))}。",
        f"  判讀：預測狀態={_status_label(forecast.get('status'))}；"
        "IV、HV 和曲面資料只作模型輸入，不能單獨證明期權便宜或昂貴。",
    ])
    if forecast_components.get('realized_anchor_method') == 'median_of_named_estimators_primary_once':
        inputs = forecast_components.get('realized_estimator_inputs') or {}
        lines.extend([f"  波動率錨點方法：{len(inputs)} 種具名 HV 估計的中位數，每種只計一次；與單一收市收益 HV 的數值可不同。",
                      f"  預測啟發式信心：{_status_label(forecast.get('confidence'))}；衡量估計分歧，並非準確率或勝率。"])
        original = (((result.get('source_forecast_context') or {}).get('contexts') or {}).get(key) or {})
        if original.get('forecast_volatility') != forecast.get('forecast_volatility'):
            lines.append(f"  原快照預測 {_percent(original.get('forecast_volatility'))}；本次修正收市 HV 重複計權後，重算為 {_percent(forecast.get('forecast_volatility'))}。")
    lines.extend([
        "",
        "模型 3：行使價排名與品質閘門",
        f"  輸入：掃描候選數={_fixed(candidate_count, 0)}；排名方法={_status_label(ranking_method)}。",
        f"  正股計算價格基準列數={_fixed(len(calculation_prices), 0)}。",
        f"  輸出：共同模型狀態={_status_label(decision.get('status'))}。",
        f"  可供覆核={_fixed(review_count, 0)}；僅供診斷={_fixed(diagnostic_count, 0)}。",
        f"  波動率預測={_percent(decision.get('forecast_volatility_decimal'))}。",
        "  判讀：排名只在同一策略內比較；候選若未通過報價、OI 或時間證據閘門，不能當作交易建議。",
        "",
        "模型 4：行使價診斷特徵排名（各策略獨立排名）",
    ])
    for strategy, label in STRATEGIES.items():
        lines.append(f"  {label}")
        lines.extend(_strategy_rank_detail_lines(result, ticker, expiry, strategy))

    quality = result.get("candidate_execution_quality") or {}
    blocker_counts = quality.get("blocker_counts") or {}
    market_data_type = (result.get("ibkr_context") or {}).get("market_data_type")
    if market_data_type is None:
        market_data_type = (result.get("ibkr_context") or {}).get("market_data")
    if isinstance(market_data_type, dict):
        market_data_type = market_data_type.get("data_type") or market_data_type.get("type")
    reason_labels = {
        "entry_price_below_intrinsic": "入場價低於內含價值",
        "invalid_or_missing_entry_quote": "入場報價無效或缺失",
        "invalid_quote_value": "報價數值無效",
        "one_sided_or_missing_quote": "單邊報價或報價缺失",
        "open_interest_not_fresh": "OI 新鮮度未確認",
        "open_interest_age_unavailable": "OI 日期未提供",
        "quote_condition_unverified": "報價條件未驗證",
        "wide_spread": "價差過闊",
        "stock_and_option_model_underlying_are_different_snapshots": "正股與期權模型參照價未能通過時間及價格一致性檢查",
        "exchange_provenance_missing": "交易所來源未確認",
        "stale_quote": "報價過時",
    }
    quality_rows = [
        f"  - {reason_labels.get(reason, _reason_label(reason))}：{_fixed(count, 0)} 列"
        for reason, count in sorted(blocker_counts.items()) if (_number(count) or 0) > 0
    ]
    if not quality_rows:
        quality_rows = ["  - 未提供候選阻擋統計。"]
    lines.extend([
        "",
        "模型 5：成交品質與資料證據閘門",
        f"  輸入：候選數={_fixed(quality.get('candidate_count'), 0)}；"
        f"報價類型={_status_label(market_data_type)}。",
        "  輸出：",
        *quality_rows,
        "  判讀：此閘門只判定保存行情是否具備推薦所需證據，不代表公式正確性或勝率已驗證。",
        "",
        "模型 6：四策略共同損益與概率模型",
    ])

    summaries = decision.get("strategy_summary") or {}
    for strategy, label in STRATEGIES.items():
        summary = summaries.get(strategy) or {}
        candidate = summary.get("best_candidate") or summary.get("diagnostic_candidate")
        lines.append("")
        lines.append(f"  {label}")
        if not isinstance(candidate, dict):
            reason_counts = summary.get("selection_blocker_counts") or {}
            reason = next(iter(reason_counts), "本次沒有可比較的共同模型合約")
            lines.append(f"    狀態：未產生候選；原因：{_reason_label(reason)}。")
            continue
        metrics = _metrics(candidate)
        quote = _find_quote(result, ticker, expiry, candidate)
        row = _candidate_rank_row(result, ticker, expiry, candidate)
        merged_quote = dict(row)
        merged_quote.update({key: value for key, value in quote.items() if value is not None})
        identity = candidate.get("contract_identity") or {}
        lines.extend([
            f"    合約：行使價 {_strike(candidate.get('strike'))}；conId={identity.get('conId') or identity.get('con_id') or '未提供'}；"
            f"本地合約代碼={identity.get('localSymbol') or identity.get('local_symbol') or '未提供'}。",
        ])
        if quote or row:
            lines.extend([
            f"    行情輸入：市場買價={_money(merged_quote.get('bid'))}／股；"
            f"市場賣價={_money(merged_quote.get('ask'))}／股。",
            f"    成交量={_fixed(merged_quote.get('volume'), 0) if _number(merged_quote.get('volume')) is not None else '未提供'}；"
            f"OI={_fixed(merged_quote.get('open_interest'), 0) if _number(merged_quote.get('open_interest')) is not None else '未提供'}；"
            f"OI 日期={_format_open_interest_as_of(merged_quote.get('open_interest_as_of'), merged_quote.get('open_interest_as_of_source'))}。",
                f"    波動率輸入：IV={_percentage_points(merged_quote.get('implied_volatility_percent'))}；"
                f"HV={_percentage_points(merged_quote.get('realized_volatility_pct'))}；"
                f"IV 來源={_status_label(merged_quote.get('iv_source_effective') or merged_quote.get('iv_source'))}。",
            ])
            oi_conflicts = merged_quote.get("open_interest_provenance_conflicts") or []
            if oi_conflicts:
                fields = "、".join(oi_conflicts)
                lines.append(f"    警告：同一合約的保存 OI 欄位來源不一致（{fields}），本報告不視為已核實。")
        else:
            lines.extend([
                "    行情輸入：沒有與合約身份一致的保存報價；未顯示買賣價、成交量和 OI。",
                "    波動率輸入：沒有與合約身份一致的保存 IV／HV 報價。",
            ])
        lines.extend([
            f"    希臘值：Delta={_fixed(merged_quote.get('delta'), 4)}；Gamma={_fixed(merged_quote.get('gamma'), 6)}。",
            f"    希臘值：Theta={_fixed(merged_quote.get('theta'), 6)}；Vega={_fixed(merged_quote.get('vega'), 6)}"
            f"（{_status_label(merged_quote.get('vega_unit'))}）。",
            f"    希臘值來源={_status_label(merged_quote.get('greeks_source_effective') or merged_quote.get('greeks_source'))}；"
            f"可靠度={_status_label(merged_quote.get('greeks_reliability'))}。",
            f"    Theta 基準={_status_label(merged_quote.get('theta_day_count_basis'))}。",
            f"    報價品質={_status_label(merged_quote.get('quote_quality_status') or merged_quote.get('quote_quality'))}；"
            f"報價條件={_status_label(merged_quote.get('quote_condition_status') or merged_quote.get('quote_condition'))}。",
            f"    買賣價差={_percentage_points(merged_quote.get('spread_pct'))}。",
            f"    入場{'支付' if strategy.startswith('long') else '收取'}={_money(metrics.get('entry_debit_per_contract' if strategy.startswith('long') else 'entry_credit_per_contract'))}。",
            f"    損益兩平={_money(metrics.get('breakeven'))}。",
            f"    最大盈利={'理論無上限' if strategy == 'long_call' and metrics.get('max_profit_per_contract') is None else _money(metrics.get('max_profit_per_contract'))}；"
            f"最大虧損={'無上限' if metrics.get('max_loss_is_unlimited') else _money(metrics.get('max_loss_per_contract'))}。",
            f"    共同模型輸入：年化波動率={_percent(metrics.get('forecast_volatility_decimal'))}；"
            f"期限={_fixed(metrics.get('horizon_years'), 4)} 年。",
            f"    年化預期股價回報={_percentage_points(metrics.get('expected_price_return_annual'))}。",
            f"    預期損益（EV）={_money(metrics.get('expected_value_per_contract'), signed=True)}／張。",
            f"    到期獲利機率={_percent(metrics.get('probability_of_profit_at_expiry'), probability=True)}；"
            f"期間觸價機率={_percent(metrics.get('probability_of_touch_strike'), probability=True)}。",
            f"    機率已校準={'是' if metrics.get('probability_calibrated') else '否'}。",
            "    簡短分析：",
            *[f"      {line}" for line in _model_interpretation_lines(strategy, candidate, metrics, merged_quote, row)],
            "",
        ])

    lines.extend([
        "",
        "舊版模型覆蓋狀態",
        "  本次已輸出：技術方向、波動率預測、行使價排名、四策略損益、IV、Greeks、OI、流動性和報價品質。",
        "  本次未執行：舊版單股流程的公允價值、PE 估值、利率與 PE、Put-Call Parity、持倉監察及其他基本面模組。",
        "  上述未執行模組不會從其他日期或其他報告補值；如需要，必須在同一保存快照上另行接入，避免混用時間不同的行情。",
        "",
    ])
    return lines


def _legacy_model_detail_lines(result: dict, ticker: str, expiry: str) -> list[str]:
    details = (result.get('snapshot_model_details') or {}).get(f'{ticker}:{expiry}') or {}
    if not details:
        return []
    lines = ['', '=' * 64, '舊版模組詳解（同次行情重新計算）', '=' * 64,
             '每個數字沿用本次保存行情；缺少的輸入逐項列明。金額為美元，期權損益以每張計。',
             '資料與結果可核對；價格分布的假設仍須以歷史結果驗證。', '']
    intervals = details.get('price_intervals') or {}
    lines.extend(['模組 1：價格區間與各覆蓋率',
                  '68%／80%／90%／95%／99% 是到期價格的名義覆蓋率，並非交易勝率、觸價機率或模型準確率。',
                  '本表採對數常態、零預期股價回報；下限／上限 = S × exp(-σ²T/2 ± Zσ√T)。',
                  '舊版線性近似為 S ± ZSσ√T；長期限或高波動時與對數常態分位數會有明顯差異。',
                  '區間端點不是經技術分析確認的支持／阻力；期間越界後仍可能回到區間。'])
    for name, label in (('market_iv', '市場 IV 區間'), ('forecast', '預測波動率區間')):
        model = intervals.get(name) or {}
        rows = model.get('rows') or []
        lines.extend(['', label,
                      f"  輸入：S={_money(model.get('spot'))}；年化波動率={_percent(model.get('volatility_decimal'))}；"
                      f"T={_fixed(model.get('horizon_years'), 8)} 年；期限按實際時間／365至交易所到期收市。"])
        if not rows:
            lines.append('  資料不足，未計算區間。')
            continue
        lines.append('  覆蓋率 | Z 值 | 到期價格下限～上限 | 舊版線性近似下限～上限')
        for row in rows:
            lines.append(f"  {_percent(row.get('nominal_coverage'))} | {_fixed(row.get('z_score'), 4)} | "
                         f"{_money(row.get('lower'))}～{_money(row.get('upper'))} | "
                         f"{_money(row.get('linear_approximation_lower'))}～{_money(row.get('linear_approximation_upper'))}")
    lines.extend(['  解讀：68% 約相當於一個標準差；精確 1σ 的常態覆蓋率約 68.27%。',
                  '  用途：量度目標價距離、到期損益情境及尾部風險；真實覆蓋率仍可能因跳空、偏態及波動率改變而偏離。',
                  '', '模組 7～10：四個獨立策略的到期損益情境',
                  '以下均假設持有至到期，未扣佣金、融資及稅項；提前賣出期權的盈虧需另看當時 IV、剩餘期限和可成交價。'])
    for strategy, label in STRATEGIES.items():
        model = (details.get('strategies') or {}).get(strategy) or {}
        candidate = model.get('candidate') or {}
        lines.append(f"  {label}｜K={_strike(candidate.get('strike'))}")
        for row in model.get('scenarios') or []:
            lines.append(f"    正股 {_percentage_points((row.get('stock_change') or 0) * 100)} → "
                         f"到期價 {_money(row.get('terminal_stock_price'))}；損益 {_money(row.get('payoff_per_contract'), signed=True)}／張。")
        if not model.get('scenarios'):
            lines.append('    缺少有效合約價格或身份，未提供損益情境。')
    lines.extend(['', '模組 13：成交量與未平倉合約盤點'])
    activity = details.get('option_activity') or {}
    for side, label in (('calls', '認購'), ('puts', '認沽')):
        totals = (activity.get('totals') or {}).get(side) or {}
        lines.append(f"  {label}：合約 {_fixed(totals.get('contracts'), 0)} 張；"
                     f"成交量合計 {_fixed(totals.get('volume'), 0)}（缺值 {_fixed(totals.get('volume_missing_count'), 0)}）；"
                     f"OI 合計 {_fixed(totals.get('open_interest'), 0)}（缺值 {_fixed(totals.get('open_interest_missing_count'), 0)}）；"
                     f"OI 日期未確認 {_fixed(totals.get('oi_date_unverified_count'), 0)} 張。")
    ratios = activity.get('put_call_ratios') or {}
    lines.extend([f"  Put/Call 比率：成交量 {_fixed(ratios.get('volume'), 4)}；OI {_fixed(ratios.get('open_interest'), 4)}。",
                  '  缺值不當作零；上述合計只涵蓋已提供數值的合約。OI 不能單獨證明主力方向，也不能辨別每張合約是買入或賣出。',
                  '', '模組 16：Greeks 原始輸入與部位風險'])
    for strategy, label in STRATEGIES.items():
        model = (details.get('strategies') or {}).get(strategy) or {}
        candidate, quote = model.get('candidate') or {}, model.get('quote') or {}
        greeks = model.get('greeks') or {}
        lines.append(f"  {label} K={_strike(candidate.get('strike'))}；來源 {_status_label(quote.get('greeks_source'))}；"
                     f"報價觀察 {quote.get('quote_observed_at') or '未提供'}。")
        for greek in ('delta', 'gamma', 'theta', 'vega'):
            values = greeks.get(greek) or {}
            unit = {'delta': '股', 'gamma': '股／正股變動1美元',
                    'theta': '美元／供應商Theta時間單位', 'vega': '美元／IV變動1百分點'}.get(greek)
            lines.append(f"    {greek.title()}：合約原值 {_fixed(values.get('option_quote_value'), 6)}；"
                         f"一張買／賣部位 {_fixed(values.get('position_per_contract'), 6)} {unit}。")
        if not quote.get('theta_day_count_basis_verified'):
            lines.append('    Theta 日基準未確認，因此不據此推算未來每日虧損金額。')
    lines.extend(['  上述是期權單腿部位 Greeks；如另外持有正股，須另加正股曝險。',
                  '', '模組 18：歷史波動率（HV）與估計方法'])
    historical = details.get('historical_volatility') or {}
    for window, model in (historical.get('windows') or {}).items():
        lines.append(f"  {window} 根日線：HV={_percentage_points(model.get('historical_volatility_percent'))}；"
                     f"有效收益 {_fixed(model.get('data_points'), 0)} 筆；{model.get('start_date')}～{model.get('end_date')}；"
                     f"日對數收益均值 {_fixed(model.get('mean_return'), 8)}；標準差 {_fixed(model.get('std_return'), 8)}。")
        estimators = model.get('realized_volatility_estimators') or {}
        estimator_names = {'close_to_close': '收市對收市', 'parkinson': 'Parkinson高低價',
                           'garman_klass': 'Garman-Klass', 'rogers_satchell': 'Rogers-Satchell', 'yang_zhang': 'Yang-Zhang'}
        lines.append('    估計值：' + '、'.join(f"{estimator_names.get(name, name)} {_percentage_points(value.get('historical_volatility_percent'))}"
                                               for name, value in estimators.items()) + '。')
    if not historical.get('windows'):
        lines.append('  缺少保存日線，本次無法重算 HV。')
    lines.extend(['  HV 使用日對數收益標準差乘√252；價格區間使用明確年期，沒有把日曆天直接除252。',
                  '  HV 是過去波動，IV 含風險溢價和事件預期；IV低於HV本身不能證明期權便宜。',
                  '', '模組 24：正股技術方向', '  RSI、MACD、ADX、均線與資料截止時間見前面的技術方向及逐模型明細。',
                  '', '模組 25：單期限 IV 微笑／偏斜'])
    smile = details.get('smile_near_25_delta') or {}
    for side, label in (('calls', '認購'), ('puts', '認沽')):
        quote = smile.get(side) or {}
        lines.append(f"  最接近絕對 Delta 0.25 的{label}：K={_strike(quote.get('strike'))}；"
                     f"實際 Delta={_fixed(quote.get('delta'), 4)}；IV={_percent(quote.get('implied_volatility_decimal'))}。")
    lines.extend([f"  認沽減認購 IV：{_fixed(smile.get('put_minus_call_iv_percentage_points'), 4)} 個百分點。",
                  '  此為鄰近已掛牌合約，未插值到精確0.25 Delta；同步與成交限制仍適用，不把模型偏斜當作套利。',
                  '', '模組 26：Long 成本、Delta 與彈性'])
    for strategy in ('long_call', 'long_put'):
        model = (details.get('strategies') or {}).get(strategy) or {}
        candidate = model.get('candidate') or {}
        lines.append(f"  {STRATEGIES[strategy]} K={_strike(candidate.get('strike'))}："
                     f"每股權利金 {_money(candidate.get('entry_premium_per_share'))}；"
                     f"局部彈性 |Delta|×S／權利金={_fixed(model.get('elasticity_absolute'), 4)} 倍。")
    lines.extend(['  Delta 0.3、0.5 都只是候選條件；彈性不等於預期回報，更不等於勝率。',
                  '  一併比較 Gamma、Theta／權利金、Vega、IV相對預測、目標幅度與時限、OI／成交量和買賣價差。',
                  '  高OI可協助判斷參與度；可靠的雙邊報價、價差及可成交數量更直接影響交易成本。',
                  '  現行長倉Delta理想帶0.45～0.65、工作帶0.35～0.75只是工程啟發式；不是書本統一規定，也不把0.3經驗默認成使用者偏好。',
                  '', '模組 27：到期日分析範圍',
                  f"  本組只分析 {expiry}；其他已掃描期限會分組列出，未掃描的期限不宣稱已比較。",
                  '', '模組 31：期權市場指標',
                  f"  成交量 Put/Call={_fixed(ratios.get('volume'), 4)}；OI Put/Call={_fixed(ratios.get('open_interest'), 4)}；計算覆蓋與缺項見模組13。",
                  '  Max Pain 和帶方向的造市商 GEX：OI日期、完整交割股數及造市商持倉方向未核實，本次不把推算值當成目標價或市場方向。',
                  '', '模組 22／42：行使價排名與波動率預測',
                  '  各策略前三名、分項分數、預測輸入與公式見前面的模型2～4；缺失分項採用的中性分數不代表已證實適合度。',
                  '', 'VWAP／ORB 日內模型',
                  '  以本次保存的完整日內K線為準；資料不足時只列缺項，不引用上一交易日的入場訊號。',
                  '', '其餘舊版模組的輸入／執行狀態'])
    for model in details.get('unavailable_models') or []:
        lines.append(f"  模組 {model['module']}：{model['title']}｜未完成本次重算：{model['reason']}")
    lines.extend(['', '信心數字的解讀',
                  '  價格覆蓋率：分布假設的區間面積，需另驗證歷史覆蓋率。',
                  '  技術或特徵信心：啟發式分數／等級，不能直接轉成機率。',
                  '  到期獲利機率／觸價機率：兩個不同事件的模型估計，均尚未經樣本外校準。',
                  '  實證勝率：需要可核對的入場、出場或到期結果、交易成本及足夠樣本；本報告沒有聲稱已完成。', ''])
    return lines


def render_expiry_fallback_note(result: dict, ticker: str) -> str | None:
    selection = result.get("expiry_selection") or {}
    fallback = (selection.get("fallback_by_ticker") or {}).get(ticker) or {}
    if not fallback.get("fallback_applied"):
        return None
    requested, selected = fallback.get("requested"), fallback.get("selected")
    if not requested or not selected:
        return None
    reason = {
        "requested_expiration_not_listed": "IBKR 到期日清單未列出",
        "requested_expiration_chain_empty": "未能取得期權鏈",
    }.get(fallback.get("fallback_reason"), "已改查較早到期日")
    return f"原請求到期日 {requested}（{reason}），本次改查 {selected}。"


def render_option_decision_report(result: dict, *, ticker: str, source_path: Path | None = None) -> str:
    """Present trading costs, payoffs and probabilities from one common model."""
    separator = "=" * 64
    lines = [separator, f"期權交易分析報告｜{ticker}", separator,
             f"行情觀察：{_observation_time(result)}"]
    session = build_ibkr_session_metadata(result)
    lines.extend(_ibkr_session_lines(session))
    lines.extend(["金額以每張合約美元計；以下沿用該次保存行情。", ""])
    fallback_note = render_expiry_fallback_note(result, ticker)
    if fallback_note:
        lines.extend([fallback_note, ""])
    if result.get('revaluation_context'):
        lines.extend(['本報告以原觀察時點的保存行情重新計算，未連線更新資料；不是目前即時報價。', ''])
        lost = (result.get('revaluation_context') or {}).get('source_invalid_quote_marker_unreplayable_rows') or 0
        if lost:
            lines.extend([f'原始快照有 {lost} 個策略列的無效報價標記未能從正規化 JSON 完整還原；缺報價的合約仍受阻，沒有補造可成交價。', ''])
    context = _trading_context(result, ticker)
    groups = {
        key: decision for key, decision in (result.get("joint_decision_by_ticker_expiry") or {}).items()
        if key.partition(":")[0] == ticker and isinstance(decision, dict)
    }
    if not groups:
        lines.extend(["決策摘要", "目前資料不足以完成四策略共同比較，暫不提供建倉行使價。"])
        if result.get("fetch_errors"):
            lines.append("部分行情未能取得；需要補齊報價後再分析。")
    context_rendered = False
    for key, decision in sorted(groups.items()):
        expiry = key.partition(":")[2]
        independent = decision.get('selection_scope') == 'independent_strategies'
        selected = decision.get("selected_candidate")
        eligible = _number(decision.get("eligible_count")) or 0
        if session.get("ibkr_enabled") is False:
            eligible = 0
        preferred = selected if (
            isinstance(selected, dict) and decision.get("status") == "available"
            and decision.get("action") == "MODEL_PREFERENCE" and eligible > 0
            and selected.get("execution_gate") == "pass"
            and _metrics(selected).get("status") == "available"
            and not _metrics(selected).get("selection_blockers")
            and session.get("ibkr_enabled") is not False
        ) else None
        reference = None if independent else preferred or decision.get("diagnostic_candidate")
        lines.extend([f"到期日：{expiry}", "", "決策摘要", ""])
        lines.extend(_quality_summary_lines(result, decision))
        lines.append("")
        if independent and eligible > 0:
            lines.append('結論：四策略各有獨立的條件覆核結果；建倉仍須確認方向、用途與帳戶風險。')
        elif preferred:
            lines.append("結論：有可供覆核的模型候選；仍須確認帳戶與成交條件。")
        elif independent:
            lines.append("結果：NO_TRADE；四策略均有獨立計算，但本次沒有合約通過建倉覆核條件。")
        else:
            lines.append("結論：暫不建倉；目前沒有符合比較條件的合約。")
        if independent:
            lines.append('買入認購、買入認沽、賣出認購、賣出認沽分開計算及排名，各列自己的行使價與條件；沒有跨策略優勝者。')
            lines.append('買入認購與賣出認沽是不同交易，不會因同為偏多而合併；本段四項均為獨立單腿分析。')
        if decision.get("status") != "available":
            lines.append("缺少四策略共用的有效預測，暫不能判斷哪個行使價性價比最高。")
        elif isinstance(reference, dict):
            label = STRATEGIES.get(reference.get("strategy"), "未指定策略")
            lines.append(f"{'優先覆核' if preferred else '模型觀察'}合約：{label}，行使價 {_strike(reference.get('strike'))}。")
            if not preferred:
                lines.append("此合約只供觀察，不能視為交易建議。")
        lines.append('各策略按自己的特徵分數排名，並列出共用分布下的預期損益／最大風險；分數與機率均未經績效校準。' if independent else "性價比按同一股價分布下的預期損益／最大風險比較。")
        model_spot = _number((decision.get("underlying_price_basis") or {}).get("price"))
        prices = [
            _number(row.get("price")) for row in
            ((result.get("underlying_price_lineage") or {}).get(key) or {}).get("calculation_prices") or []
        ]
        prices = [price for price in prices if price is not None and price > 0]
        if model_spot is not None and model_spot > 0:
            lines.append(f"共同模型的正股基準價為 {_money(model_spot)}。")
        elif prices:
            price_text = _money(min(prices)) if min(prices) == max(prices) else f"{min(prices):,.2f}–{max(prices):,.2f} 美元"
            lines.append(f"計算採用的正股價：{price_text}。")
        sigma = decision.get("forecast_volatility_decimal")
        if _number(sigma) is not None:
            lines.append(f"模型年化波動率預測：{_percent(sigma)}；數值不代表股價方向或獲利信心。")
        if "direction_status" in decision:
            direction_labels = {
                "bullish": "偏多", "bearish": "偏空", "neutral": "中性",
                "unavailable": "未取得",
            }
            direction_bias = str(decision.get("direction_bias") or "unavailable").lower()
            direction_label = direction_labels.get(direction_bias, "未取得")
            if decision.get("direction_status") != "available" or direction_bias == "unavailable":
                lines.append('技術方向資料未取得；保留四策略獨立分析，入場前須確認方向。' if independent else "共同決策方向評估：方向資料未取得；不提供方向性排序偏好。")
            elif direction_bias == "neutral":
                lines.append('技術方向中性；四策略獨立列示，沒有已確認的方向性入場訊號。' if independent else "共同決策方向評估：技術方向中性；不提供方向性排序偏好。")
            else:
                lines.append(f'日線技術判讀{direction_label}；只註明各策略是否順勢，保留全部四策略，不調整模型機率。' if independent else f"共同決策方向評估：日線技術判讀{direction_label}；只作候選排序背景，不調整模型機率。")
            direction_context = decision.get("direction_context") or {}
            if direction_context.get("news_sentiment_included") is False:
                lines.append('技術背景只納入日線價格資料，未納入公司新聞或消息情緒。')
        if isinstance(reference, dict):
            reference_quote = _find_quote(result, ticker, expiry, reference)
            stock_quote = reference_quote.get("stock_quote_context") or {}
            stock_price = _number(stock_quote.get("price"))
            option_model_price = _number(reference_quote.get("underlying_price"))
            if stock_price and option_model_price is not None:
                difference_pct = (option_model_price - stock_price) / stock_price
                if abs(difference_pct) > 0.0025:
                    stock_time = _et_observation_time(
                        stock_quote.get("quote_observed_at") or stock_quote.get("observed_at")
                    )
                    model_time = _et_observation_time(
                        reference_quote.get("underlying_price_captured_at")
                        or reference_quote.get("quote_observed_at")
                    )
                    time_text = (
                        f"股票報價觀察時間 {stock_time}、期權模型值本機擷取時間 {model_time}；"
                        if stock_time and model_time else ""
                    )
                    lines.append(
                        f"報價一致性阻擋：同一合約的 IBKR 股票監察價 {_money(stock_price)} 與"
                        f"期權模型正股價 {_money(option_model_price)} 相差 {_percent(abs(difference_pct))}；"
                        f"{time_text}供應商原始時間戳未提供，差距超過 0.25% 容許值。"
                        "無法據此判定哪個來源價格錯誤，"
                        "因此保留原值並封鎖候選，不把模型價格當成股票成交價。"
                    )
        if isinstance(reference, dict):
            direction = (context.get("technical") or {}).get("trend")
            strategy = reference.get("strategy")
            if ((direction == "Bearish" and strategy in {"long_call", "short_put"})
                    or (direction == "Bullish" and strategy in {"long_put", "short_call"}
                        and _metrics(reference).get("position_basis") != "covered_stock_plus_call")):
                lines.append("共同模型的觀察合約與日線方向有分歧，須先釐清持倉方向，不能只按預期回報建倉。")
        if not context_rendered:
            lines.append("")
            lines.extend(_trading_context_lines(context))
            context_rendered = True
        lines.extend(["", '四策略獨立分析（共用波動率輸入；各自持有至到期）' if independent else "四策略比較（共同模型；持有至到期）", ""])
        summaries = decision.get("strategy_summary") or {}
        for strategy, label in STRATEGIES.items():
            summary = summaries.get(strategy) or {}
            candidate = summary.get("best_candidate") or summary.get("diagnostic_candidate")
            if not isinstance(candidate, dict):
                if strategy == "short_call" and any("無上限" in reason for reason in (summary.get("selection_blocker_counts") or {})):
                    lines.extend([f"{label}：未選定行使價。裸賣損失無上限，尚無已確認的備兌方案。", ""])
                else:
                    lines.extend([f"{label}：本次沒有可比較的共同模型合約。", ""])
                continue
            lines.extend(_candidate_lines(result, ticker, expiry, strategy, candidate, model_spot=model_spot))
            if independent:
                quote = _find_quote(result, ticker, expiry, candidate)
                if quote:
                    oi_value = _number(quote.get("open_interest"))
                    volume_value = _number(quote.get("volume"))
                    oi_text = _fixed(oi_value, 0) if oi_value is not None else "未提供"
                    volume_text = _fixed(volume_value, 0) if volume_value is not None else "未提供"
                    oi_warning = (
                        "；來源不一致，未核實"
                        if quote.get("open_interest_provenance_conflicts") else ""
                    )
                    lines.extend([
                        "  合約行情",
                        f"    買價 {_money(quote.get('bid'))}／股；賣價 {_money(quote.get('ask'))}／股。",
                        f"    Delta {_fixed(quote.get('delta'), 4)}；IV {_percentage_points(quote.get('implied_volatility_percent'))}。",
                        f"    OI {oi_text}（{_format_open_interest_as_of(quote.get('open_interest_as_of'), quote.get('open_interest_as_of_source'))}{oi_warning}）；"
                        f"成交 {volume_text}。",
                    ])
                assessment = _metrics(candidate).get('direction_assessment')
                direction_note = {'aligned': '與日線方向相符', 'against': '與日線方向相反，需要反轉或對沖目的',
                                  'neutral': '日線中性，尚無方向確認', 'unavailable': '方向資料不可用'}.get(assessment, '方向尚待覆核')
                lines.append(f'  技術背景：{direction_note}。')
                lines.append('  技術判讀不會改寫此策略的損益或機率。')
                diagnostic_top = summary.get('diagnostic_top_candidates') or []
                if diagnostic_top:
                    lines.append('  此策略診斷前三名行使價：' + '、'.join(_strike(row.get('strike')) for row in diagnostic_top[:3]) + '。')
                    lines.append('  以上行使價仍須通過成交和風險條件。')
                lines.append('')
            top = [row for row in summary.get("top_candidates") or [] if (
                isinstance(row, dict) and row.get("execution_gate") == "pass"
                and not _metrics(row).get("selection_blockers")
                and (_number(summary.get("eligible_count")) or 0) > 0
            )]
            if len(top) > 1:
                lines.append("  可覆核候選前三名行使價：" + "、".join(_strike(row.get("strike")) for row in top[:3]) + "。")
                lines.append("")
        if isinstance(reference, dict):
            quote = _find_quote(result, ticker, expiry, reference)
            if quote:
                lines.extend(["觀察合約的報價與流動性",
                              f"市場買價 {_money(quote.get('bid'))}／股；市場賣價 {_money(quote.get('ask'))}／股。"])
                oi, volume = _number(quote.get("open_interest")), _number(quote.get("volume"))
                oi_date = _format_open_interest_as_of(
                    quote.get("open_interest_as_of"),
                    quote.get("open_interest_as_of_source"),
                )
                if quote.get("open_interest_provenance_conflicts"):
                    lines.append("警告：同一合約的保存 OI 欄位來源不一致，該 OI 日期不可視為已核實。")
                lines.append(
                    f"未平倉合約 {_fixed(oi, 0) if oi is not None else '未提供'}（{oi_date}）；"
                    f"當日成交 {_fixed(volume, 0) if volume is not None else '未提供'}。"
                )
                exchange_sources = (
                    quote.get("bid_exchange_venues") or quote.get("ask_exchange_venues")
                    or quote.get("bid_exchange_decoded") or quote.get("ask_exchange_decoded")
                    or quote.get("bid_exchange") or quote.get("ask_exchange")
                    or quote.get("bidExchange") or quote.get("askExchange")
                )
                if exchange_sources:
                    lines.append("交易所欄位列出可能提供買賣報價的來源，不代表未來成交場所，也不保證可成交。")
                delta, iv = _number(quote.get("delta")), _number(quote.get("implied_volatility_percent"))
                if delta is not None:
                    lines.append(f"行使價篩選用的絕對 Delta：{abs(delta):.3f}。")
                if iv is not None:
                    lines.append(f"該合約隱含波動率：{iv:.2f}%。")
                lines.append("")
            metrics = _metrics(reference)
            if reference.get("strategy") == "short_put" and metrics:
                lines.extend(["如何獲利與承擔什麼風險",
                              f"持有至到期時，股價高於 {_money(metrics.get('breakeven'))} 才有正收益；"
                              f"不低於 {_money(reference.get('strike'))} 可保留全部權利金。",
                              f"模型估計保留全部權利金的機率：{_percent(metrics.get('probability_of_max_profit_at_expiry'), probability=True)}。",
                              "賣出認沽的觸價代表下跌至行使價的風險，並非獲利目標；跌破損益兩平後仍會虧損。",
                              "只適合願意按該行使價接貨，且能承擔股價大幅下跌風險的使用者。", ""])
        lines.append("最低成本合約")
        lowest_count = 0
        for strategy, summary in (result.get("strategy_rankings") or {}).items():
            lowest = summary.get("lowest_cost_candidate") or {}
            if (lowest.get("ticker") != ticker or lowest.get("expiration") != expiry
                    or lowest.get("ranking_eligibility") != "review_candidate"
                    or lowest.get("execution_blocked") is not False):
                continue
            lowest_count += 1
            lines.append(f"{STRATEGIES.get(strategy, strategy)}：行使價 {_strike(lowest.get('strike'))}，"
                         f"{'權利金成本' if strategy.startswith('long') else '模型資金需求'} {_money(lowest.get('comparison_cost_per_contract'))}。")
        if not lowest_count:
            lines.append("目前無法確認符合資料與執行要求的最低成本合約，不能給出可靠的最低成本建倉選擇。")
        lines.append("")
        lines.extend(_event_lines(context, expiry))
        lines.extend(_model_detail_lines(result, ticker, expiry, decision))
        lines.extend(_final_gate_lines(result, ticker, expiry, decision))
        lines.extend(_legacy_model_detail_lines(result, ticker, expiry))
    lines.append("影響建倉的限制")
    blockers = (result.get("candidate_execution_quality") or {}).get("blocker_counts") or {}
    evidence = []
    if blockers.get("open_interest_not_fresh") or blockers.get("open_interest_age_unavailable"):
        evidence.append("未平倉合約生效日期")
    if blockers.get("quote_condition_unverified"):
        evidence.append("報價條件")
    if blockers.get("exchange_provenance_missing"):
        evidence.append("報價交易所來源")
    if evidence:
        lines.append("尚待核實：" + "、".join(evidence) + "；現有買賣價仍不足以確認可成交。")
    if blockers.get("wide_spread") or blockers.get("entry_price_below_intrinsic"):
        lines.append("部分行使價的價差過闊或價格不合理，已被排除於可推薦範圍。")
    model_price_blocks = _number(blockers.get("stock_and_option_model_underlying_are_different_snapshots")) or 0
    if model_price_blocks:
        total_candidates = _number((result.get("candidate_execution_quality") or {}).get("candidate_count")) or 0
        lines.append(
            f"本次 {model_price_blocks:g}/{total_candidates:g} 個策略候選觸發股票報價與期權模型正股價差異閘門；"
            "各候選按保存的股票報價與期權模型資料分別核對；時間接近或同為 IBKR 來源，均不足以裁定哪個價格正確。"
        )
    risk = ((result.get("account_evidence") or {}).get("portfolio_risk") or {})
    if "concentration_limit" in (risk.get("risk_breaches") or []):
        lines.append("帳戶現有持倉集中度超過系統限制，增加倉位前須先處理此風險。")
    elif risk.get("risk_status") == "blocked":
        lines.append("帳戶風險或資金條件尚未通過，模型候選仍需作帳戶適用性覆核。")
    audit_rows = result.get("candidate_audit_rows")
    expected_candidate_count = result.get("candidate_count")
    full_candidate_rows_saved = (
        result.get("candidate_audit_schema") == "full_ranked_candidate_rows_v1"
        and isinstance(audit_rows, list)
        and isinstance(expected_candidate_count, int)
        and not isinstance(expected_candidate_count, bool)
        and len(audit_rows) == expected_candidate_count
        and result.get("candidate_audit_row_count") == expected_candidate_count
    )
    if full_candidate_rows_saved:
        consistency_note = (
            f"本次完整候選列 {expected_candidate_count} 列已保存，供保存稽核逐列比對；"
            "是否已執行稽核須以另存的稽核結果為準。"
        )
    else:
        consistency_note = (
            "此舊格式產物未保存全量候選；稽核可由保存行情重算，但不能比對未保存的歷史列。"
        )
    lines.extend(["模型機率尚未經樣本外校準，不能當作已驗證勝率；預期損益未扣佣金、融資及稅項。",
                  "共同模型採股價平均回報為零的假設，不代表預測股價橫行；技術條件只作觀察，沒有用來調高模型機率。",
                  "回報以持有至到期計算，並非年化；提前平倉受波動率和時間價值影響，本次未提供可靠止盈／止損價。",
                  f"保存稽核若顯示通過，僅代表該次稽核明確列出的身份、數值及公式核對通過；{consistency_note}"
                  "任何通過結果都不代表供應商價格真值或樣本外機率已驗證。"])
    if source_path:
        lines.extend(["", f"詳細數據及驗收紀錄：{Path(source_path).with_suffix('.md')}"])
    forecast_records = (result.get('forecast_validation') or {}).get('records') or []
    if forecast_records:
        lines.extend(['', '後續結果驗證',
                      f'已保存 {len(forecast_records)} 個價格預測記錄，包含參照價、預測時點、到期日及各覆蓋率上下限。',
                      '到期後核對收市價格區間覆蓋率；期間觸價與期權損益分開核對。暫不建倉不會刪除價格預測記錄。',
                      '區間覆蓋率與到期損益代理值不會自動標成實際交易勝率。'])
    return "\n".join(lines).rstrip() + "\n"
