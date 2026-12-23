"""Read-only Paper/RTH snapshot collector for empirical validation."""
from copy import deepcopy
from datetime import datetime, timezone
from collections import Counter
import math
from typing import Any, Dict
from pathlib import Path
import json
from calculation_layer.paper_rth_scheduler import load_collection_batch, merge_collection_batches
from calculation_layer.ibkr_quote_quality import is_degraded_market_data
from output_layer.output_manager import write_text_atomic
from utils.option_contract_terms import resolve_contract_multiplier


def collect_ranking_observations(ranking_result: Dict[str, Any], *,
                                 analysis_id_prefix: str | None = None,
                                 collection_reason: str | None = None) -> Dict[str, Any]:
    """Convert diagnostic ranking rows into immutable Paper observations.

    These rows are deliberately separate from ``paper_rth_snapshot_v1``:
    ranking output is not an executable quote or a fill.  Keeping it in the
    daily collection format allows later quote replay to join on the stable
    analysis id without making an empirical outcome claim at collection time.
    """
    result = ranking_result if isinstance(ranking_result, dict) else {}
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    prefix = str(analysis_id_prefix or f"rank_{stamp}")
    mode = str(result.get("mode") or "paper").strip().lower() or "paper"
    resolved_collection_reason = str(collection_reason or f"cross_ticker_rank_{mode}")
    # ``ranked`` is intentionally a compact display view.  A replay dataset
    # must retain every strategy/strike row so that a later session can be
    # joined by contract identity instead of silently selecting only the
    # current top-N rows.  Keep the compact fallback for legacy scan files.
    full_rows = result.get("candidate_audit_rows")
    use_full_rows = (
        result.get("candidate_audit_schema") == "full_ranked_candidate_rows_v1"
        and isinstance(full_rows, list)
        and bool(full_rows)
    )
    source_rows = full_rows if use_full_rows else (result.get("ranked") or [])
    source_observation_scope = "full_candidate_universe" if use_full_rows else "compact_ranked_view"
    source_candidate_count = result.get("candidate_count")
    if source_candidate_count is None:
        source_candidate_count = len(source_rows)
    batch_captured_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    captured = []
    for index, row in enumerate(source_rows):
        if not isinstance(row, dict) or not row.get("ticker"):
            continue
        ticker = str(row.get("ticker")).upper()
        expiry = str(row.get("expiration") or "unknown")
        strategy = str(row.get("strategy") or "unknown")
        analysis_id = f"{prefix}_{ticker}_{expiry}_{strategy}_{index}"
        # Prefer the provider observation timestamp carried by the candidate;
        # use one batch timestamp only when the source does not expose one.
        captured_at = (
            row.get("quote_observed_at")
            or row.get("observed_at")
            or row.get("captured_at")
            or result.get("generated_at")
            or batch_captured_at
        )
        captured.append({
            "schema_version": "paper_ranking_observation_v1",
            "analysis_id": analysis_id,
            "ticker": ticker,
            "captured_at": str(captured_at),
            "expiration": expiry,
            "strike": row.get("strike"),
            "contract_identity": deepcopy(row.get("contract_identity") or {
                "conId": row.get("conId", row.get("con_id")),
                "localSymbol": row.get("localSymbol", row.get("local_symbol")),
                "tradingClass": row.get("tradingClass", row.get("trading_class")),
                "currency": row.get("currency") or "USD",
                "multiplier": row.get("multiplier"),
                "ticker": ticker,
                "expiration": expiry,
                "strike": row.get("strike"),
                "right": row.get("right"),
            }),
            "multiplier": row.get("multiplier"),
            "strategy": strategy,
            "ranking_score": row.get("ranking_score"),
            "ranking_components": deepcopy(row.get("ranking_components") or {}),
            "quote": deepcopy(row),
            "snapshot_source": row.get("snapshot_source"),
            "market_data_type": row.get("market_data_type"),
            "outside_rth": row.get("outside_rth"),
            "data_quality": row.get("data_quality"),
             "iv_source": row.get("iv_source"),
             "iv_reliability": row.get("iv_reliability"),
             "greeks_source": row.get("greeks_source"),
             "greeks_reliability": row.get("greeks_reliability"),
             "open_interest_source": row.get("open_interest_source"),
             "open_interest_as_of": row.get("open_interest_as_of"),
             "open_interest_as_of_status": row.get("open_interest_as_of_status"),
             "open_interest_as_of_source": row.get("open_interest_as_of_source"),
             "open_interest_observed_at": row.get("open_interest_observed_at"),
             "open_interest_age_days": row.get("open_interest_age_days"),
             "open_interest_age_trading_days": row.get("open_interest_age_trading_days"),
             "open_interest_freshness": row.get("open_interest_freshness"),
             "open_interest_age_severity": row.get("open_interest_age_severity"),
             "exchange_provenance_status": row.get("exchange_provenance_status"),
             "quote_condition_status": row.get("quote_condition_status"),
             "quote_condition_limitation": row.get("quote_condition_limitation"),
            "quote_quality_warnings": deepcopy(row.get("quote_quality_warnings") or []),
            "ranking_eligibility": row.get("ranking_eligibility"),
            "execution_blocked": bool(row.get("execution_blocked", True)),
            "entry_exit_timing": deepcopy(row.get("entry_exit_timing")) if isinstance(row.get("entry_exit_timing"), dict) else None,
            "mode": mode,
            "read_only": True,
            "order_submitted": False,
            "label_status": "unlabeled",
            "collection_reason": resolved_collection_reason,
            "outcome": None,
        })
    return {
        "schema_version": "paper_ranking_collection_v1",
        "status": "collected",
        "captured": captured,
        "errors": [],
        "read_only": True,
        "order_submitted": False,
        "execution_blocked": True,
        "collection_reason": resolved_collection_reason,
        "observation_scope": source_observation_scope,
        "source_candidate_count": source_candidate_count,
        "source_row_count": len(source_rows),
        "captured_count": len(captured),
        "source_candidate_audit_schema": result.get("candidate_audit_schema"),
        "screening": deepcopy(result.get("screening") or {}),
        "ibkr_context": deepcopy(result.get("ibkr_context") or {}),
        "forecast_validation": deepcopy(result.get('forecast_validation') or {'records': [], 'skipped': []}),
    }


def find_ranking_exit_observation(entry: Dict[str, Any], observations: list[Dict[str, Any]], *,
                                  minimum_elapsed_days: float = 1.0) -> Dict[str, Any] | None:
    """Find the first later observation matching ticker/expiry/strategy."""
    matches = _matching_later_ranking_observations(
        entry, observations, minimum_elapsed_days=minimum_elapsed_days,
    )
    return matches[0] if matches else None


def _matching_later_ranking_observations(
    entry: Dict[str, Any], observations: list[Dict[str, Any]], *,
    minimum_elapsed_days: float,
) -> list[Dict[str, Any]]:
    if not isinstance(entry, dict):
        return []
    entry_time = _parse_observation_time(entry.get("captured_at"))
    if entry_time is None:
        return []
    key = _ranking_match_key(entry)
    candidates = []
    for item in observations or []:
        if not isinstance(item, dict) or item is entry:
            continue
        item_key = _ranking_match_key(item)
        if item_key != key:
            continue
        item_time = _parse_observation_time(item.get("captured_at"))
        if item_time is None or item_time <= entry_time:
            continue
        elapsed_days = (item_time - entry_time).total_seconds() / 86400.0
        if elapsed_days < float(minimum_elapsed_days):
            continue
        candidates.append((item_time, item))
    return [item for _, item in sorted(candidates, key=lambda pair: pair[0])]


def _quote_replay_block_reason(
    observation: Dict[str, Any], *, contract_multiplier: float | None = None
) -> str | None:
    """Reject observations already known to be unsuitable for execution replay."""
    if not isinstance(observation, dict):
        return "invalid_observation"
    if observation.get("execution_blocked") is True:
        execution_reasons = observation.get("execution_block_reasons") or []
        if isinstance(execution_reasons, str):
            execution_reasons = [execution_reasons]
        hard_reasons = {
            str(item).strip()
            for item in execution_reasons
            if str(item).strip() not in {
                "open_interest_not_fresh",
                "stale_open_interest",
            }
        }
        if hard_reasons:
            return "execution_blocked"
        if not execution_reasons:
            return "execution_blocked"
    if str(observation.get("ranking_eligibility") or "").lower() == "diagnostic_only":
        return "diagnostic_only"
    quote = observation.get("quote") if isinstance(observation.get("quote"), dict) else {}
    market_data_type = observation.get("market_data_type")
    if market_data_type is None:
        market_data_type = quote.get("market_data_type")
    if is_degraded_market_data(market_data_type):
        return "delayed_or_frozen_market_data"
    try:
        numeric_market_data_type = int(market_data_type)
    except (TypeError, ValueError):
        numeric_market_data_type = None
    if numeric_market_data_type != 1:
        return "market_data_type_unverified"
    for source in (observation, quote):
        quality = str(source.get("data_quality") or "").lower()
        if quality in {"poor", "low_liquidity", "invalid"}:
            return "unacceptable_quote_quality"

    blocked_warnings = {
        "crossed_market",
        "delayed_or_frozen_market_data",
        "exchange_provenance_missing",
        "invalid_quote_value",
        "non_executable_quote_condition",
        "one_sided_or_missing_quote",
        "outside_rth",
        "stale_quote",
        "wide_spread",
    }
    warning_values = list(observation.get("quote_quality_warnings") or [])
    warning_values.extend(quote.get("quote_quality_warnings") or [])
    warning_values.extend(quote.get("warnings") or [])
    normalized_warnings = {str(value).strip().lower() for value in warning_values}
    blocking_warning = next((value for value in blocked_warnings if value in normalized_warnings), None)
    if blocking_warning:
        return blocking_warning
    bid = _positive_number(quote.get("bid"))
    ask = _positive_number(quote.get("ask"))
    if bid is None or ask is None:
        return "one_sided_or_missing_quote"
    if ask < bid:
        return "crossed_market"
    shared_exchange = _present_text(quote.get("exchange")) or _present_text(quote.get("primaryExchange"))
    if not shared_exchange and (not _present_text(quote.get("bid_exchange")) or not _present_text(quote.get("ask_exchange"))):
        return "exchange_provenance_missing"
    outside_rth_values = (observation.get("outside_rth"), quote.get("outside_rth"))
    if any(value is True for value in outside_rth_values):
        return "outside_rth"
    if not any(value is False for value in outside_rth_values):
        return "outside_rth_unverified"
    condition_available = observation.get("quote_condition_available")
    if condition_available is None:
        condition_available = quote.get("quote_condition_available")
    if condition_available is not True:
        return "quote_condition_unverified"
    oi_freshness = observation.get("open_interest_freshness")
    if oi_freshness is None:
        oi_freshness = quote.get("open_interest_freshness")
    # OI freshness is a provenance warning.  It can limit the interpretation
    # of liquidity and OI-derived diagnostics, but it is never an execution
    # replay blocker by itself.
    quote_terms = observation.get("quote") if isinstance(observation.get("quote"), dict) else {}
    _multiplier, multiplier_status = resolve_contract_multiplier(
        observation.get("contract_identity"), observation, quote_terms,
        contract_multiplier,
    )
    if multiplier_status != "valid":
        return f"contract_multiplier_{multiplier_status}"
    return None


def _present_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return None if text.lower() in {"", "nan", "none", "nat"} else text


def _ranking_match_key(item: Dict[str, Any]) -> tuple[str, str, str, Any, str]:
    """Identify one broker contract across observations for conservative replay."""
    strike = item.get("strike")
    quote = item.get("quote") if isinstance(item.get("quote"), dict) else {}
    identity = item.get("contract_identity")
    if not isinstance(identity, dict):
        identity = quote.get("contract_identity") if isinstance(quote.get("contract_identity"), dict) else {}
    if strike is None:
        strike = quote.get("strike")
    try:
        strike = round(float(strike), 8) if strike is not None else None
    except (TypeError, ValueError):
        strike = str(strike) if strike is not None else None
    con_id = identity.get("conId", identity.get("con_id"))
    local_symbol = identity.get("localSymbol", identity.get("local_symbol"))
    # Prefer broker identity when available. If older observations have no
    # identity, fall back to strike/right so legacy Paper batches remain
    # auditable without matching different strikes.
    if _present_text(con_id) is not None:
        contract_key = f"conId:{_present_text(con_id)}"
    elif _present_text(local_symbol) is not None:
        contract_key = f"localSymbol:{_present_text(local_symbol)}"
    else:
        right = identity.get("right") or quote.get("right") or quote.get("option_type")
        contract_key = f"strike:{strike}:right:{str(right or '').lower()}"
    return (str(item.get("ticker") or "").upper(), str(item.get("expiration") or ""),
            contract_key, strike, str(item.get("strategy") or "").lower())


def label_ranking_observation_pair(entry: Dict[str, Any], exit_observation: Dict[str, Any], *,
                                   exited_at: str | None = None, contract_multiplier: float | None = None,
                                   fees: float | None = None, slippage: float | None = None) -> Dict[str, Any]:
    """Return a labeled copy using executable bid/ask replay prices only."""
    if not isinstance(entry, dict) or not isinstance(exit_observation, dict):
        return {"status": "not_labeled", "reason": "invalid_observation"}
    if entry.get("label_status") == "labeled":
        return {"status": "not_labeled", "reason": "already_labeled"}
    entry_time = _parse_observation_time(entry.get("captured_at"))
    exit_time = _parse_observation_time(exit_observation.get("captured_at"))
    if entry_time is None or exit_time is None or exit_time <= entry_time:
        return {"status": "not_labeled", "reason": "missing_outcome_horizon"}
    entry_quality_reason = _quote_replay_block_reason(
        entry, contract_multiplier=contract_multiplier,
    )
    if entry_quality_reason:
        return {"status": "not_labeled", "reason": "entry_quote_not_executable",
                "quality_reason": entry_quality_reason}
    exit_quality_reason = _quote_replay_block_reason(
        exit_observation, contract_multiplier=contract_multiplier,
    )
    if exit_quality_reason:
        return {"status": "not_labeled", "reason": "exit_quote_not_executable",
                "quality_reason": exit_quality_reason}
    holding_horizon_days = (exit_time - entry_time).total_seconds() / 86400.0
    strategy = str(entry.get("strategy") or "").lower()
    entry_quote = entry.get("quote") if isinstance(entry.get("quote"), dict) else {}
    exit_quote = exit_observation.get("quote") if isinstance(exit_observation.get("quote"), dict) else {}
    resolved_multiplier, multiplier_status = resolve_contract_multiplier(
        entry.get("contract_identity"), entry, entry_quote, contract_multiplier,
        exit_observation.get("contract_identity"), exit_observation, exit_quote,
    )
    if multiplier_status != "valid" or resolved_multiplier is None:
        return {"status": "not_labeled", "reason": f"contract_multiplier_{multiplier_status}"}
    is_short = strategy.startswith("short_")
    entry_key, exit_key = (("bid", "ask") if is_short else ("ask", "bid"))
    entry_bid = _positive_number(entry_quote.get("bid"))
    entry_ask = _positive_number(entry_quote.get("ask"))
    exit_bid = _positive_number(exit_quote.get("bid"))
    exit_ask = _positive_number(exit_quote.get("ask"))
    if None in (entry_bid, entry_ask, exit_bid, exit_ask):
        return {"status": "not_labeled", "reason": "missing_executable_quote",
                "entry_basis": entry_key, "exit_basis": exit_key,
                "required_quote_sides": "two_sided_entry_and_exit"}
    if entry_ask < entry_bid or exit_ask < exit_bid:
        return {"status": "not_labeled", "reason": "non_executable_quote",
                "quality_reason": "crossed_market"}
    entry_price = _positive_number(entry_quote.get(entry_key))
    exit_price = _positive_number(exit_quote.get(exit_key))
    if entry_price is None or exit_price is None:
        return {"status": "not_labeled", "reason": "missing_executable_quote",
                "entry_basis": entry_key, "exit_basis": exit_key}
    gross_pnl = ((entry_price - exit_price) if is_short else (exit_price - entry_price)) * resolved_multiplier
    net_pnl = (
        gross_pnl - float(fees or 0.0) - float(slippage or 0.0)
        if (fees is not None or slippage is not None)
        else None
    )
    labeled = deepcopy(entry)
    labeled["label_status"] = "labeled"
    labeled["outcome"] = {
        "exit_quote": deepcopy(exit_quote), "exited_at": str(exited_at or exit_observation.get("captured_at") or ""),
        "entry_captured_at": entry.get("captured_at"),
        "exit_captured_at": exit_observation.get("captured_at"),
        "holding_horizon_days": holding_horizon_days,
        "entry_price": entry_price, "exit_price": exit_price,
        "entry_basis": entry_key, "exit_basis": exit_key,
        "gross_pnl": gross_pnl, "pnl": net_pnl,
        "fees": fees, "slippage": slippage,
        "cost_basis": "round_trip_per_contract",
        "label": "quote_replay", "source_analysis_id": exit_observation.get("analysis_id"),
    }
    return {"status": "labeled", "snapshot": labeled}


def label_ranking_collection_batch(batch: Dict[str, Any], *, minimum_elapsed_days: float = 1.0,
                                   contract_multiplier: float | None = None,
                                   fees: float | None = None,
                                   slippage: float | None = None) -> Dict[str, Any]:
    """Preview/apply quote-replay labels across one collection batch.

    The returned batch is always a deep copy. Callers decide whether to write
    it, so a dry run cannot mutate the source artifact.
    """
    source = batch if isinstance(batch, dict) else {}
    result = deepcopy(source)
    observations = [item for item in (source.get("captured") or []) if isinstance(item, dict)]
    labeled_rows = []
    statuses = []
    for index, entry in enumerate(observations):
        if entry.get("label_status") == "labeled":
            statuses.append({"index": index, "analysis_id": entry.get("analysis_id"), "status": "already_labeled"})
            labeled_rows.append(deepcopy(entry))
            continue
        entry_quality_reason = _quote_replay_block_reason(
            entry, contract_multiplier=contract_multiplier,
        )
        if entry_quality_reason:
            statuses.append({"index": index, "analysis_id": entry.get("analysis_id"),
                             "status": "not_labeled", "reason": "entry_quote_not_executable",
                             "quality_reason": entry_quality_reason})
            labeled_rows.append(deepcopy(entry))
            continue
        matching_rows = _matching_later_ranking_observations(
            entry, observations, minimum_elapsed_days=minimum_elapsed_days,
        )
        exit_row = next(
            (
                item for item in matching_rows
                if _quote_replay_block_reason(
                    item, contract_multiplier=contract_multiplier,
                ) is None
            ),
            None,
        )
        if exit_row is None and matching_rows:
            exit_quality_reason = _quote_replay_block_reason(
                matching_rows[0], contract_multiplier=contract_multiplier,
            )
            statuses.append({"index": index, "analysis_id": entry.get("analysis_id"),
                             "status": "not_labeled", "reason": "exit_quote_not_executable",
                             "quality_reason": exit_quality_reason,
                             "exit_analysis_id": matching_rows[0].get("analysis_id")})
            labeled_rows.append(deepcopy(entry))
            continue
        if exit_row is None:
            statuses.append({"index": index, "analysis_id": entry.get("analysis_id"), "status": "not_labeled", "reason": "no_matching_exit_observation"})
            labeled_rows.append(deepcopy(entry))
            continue
        replay = label_ranking_observation_pair(
            entry, exit_row, contract_multiplier=contract_multiplier,
            fees=fees, slippage=slippage,
        )
        status = {"index": index, "analysis_id": entry.get("analysis_id"), "status": replay.get("status"),
                  "reason": replay.get("reason"), "exit_analysis_id": exit_row.get("analysis_id")}
        statuses.append(status)
        labeled_rows.append(replay.get("snapshot") if replay.get("status") == "labeled" else deepcopy(entry))
    result["captured"] = labeled_rows
    result["labeling"] = {
        "method": "ranking_quote_replay",
        "minimum_elapsed_days": float(minimum_elapsed_days),
        "contract_multiplier": contract_multiplier,
        "fees": fees, "slippage": slippage,
        "matched_count": sum(1 for item in statuses if item.get("status") == "labeled"),
        "unlabeled_count": sum(1 for item in statuses if item.get("status") == "not_labeled"),
        "statuses": statuses,
        "status_summary": summarize_ranking_label_statuses(statuses),
        "read_only": True,
    }
    return result


def summarize_ranking_label_statuses(statuses: list[Dict[str, Any]] | None) -> Dict[str, Any]:
    """Return compact, deterministic counts for a potentially large label preview."""
    rows = [item for item in (statuses or []) if isinstance(item, dict)]

    def counts(field: str) -> Dict[str, int]:
        values = Counter()
        for item in rows:
            value = item.get(field)
            if value is None or str(value).strip() == "":
                continue
            values[str(value)] += 1
        return dict(sorted(values.items()))

    return {
        "observation_count": len(rows),
        "status_counts": counts("status"),
        "reason_counts": counts("reason"),
        "quality_reason_counts": counts("quality_reason"),
        "matched_pair_count": sum(1 for item in rows if item.get("exit_analysis_id")),
    }


def _parse_observation_time(value: Any):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed
    except (TypeError, ValueError):
        return None


def _positive_number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 and math.isfinite(number) else None

def collect_paper_snapshot(*, ticker: str, quote: Dict[str, Any], analysis_id: str, market_data_type: Any = None, outside_rth: Any = None, collection_reason: str = "scheduled_rth_snapshot", strategy: str | None = None, entry_basis: str | None = None, holding_horizon_days: float | None = None, entry_exit_timing: Dict[str, Any] | None = None) -> Dict[str, Any]:
    normalized_quote = deepcopy(quote or {})
    contract_identity = deepcopy(normalized_quote.get("contract_identity") or {
        "conId": normalized_quote.get("conId", normalized_quote.get("con_id")),
        "localSymbol": normalized_quote.get("localSymbol", normalized_quote.get("local_symbol")),
        "tradingClass": normalized_quote.get("tradingClass", normalized_quote.get("trading_class")),
        "currency": normalized_quote.get("currency") or "USD",
        "multiplier": normalized_quote.get("multiplier"),
        "ticker": str(ticker).upper(),
        "strike": normalized_quote.get("strike"),
        "right": normalized_quote.get("right"),
    })
    return {"schema_version": "paper_rth_snapshot_v1", "analysis_id": str(analysis_id), "ticker": str(ticker).upper(),
            "captured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "quote": normalized_quote,
            "contract_identity": contract_identity,
            "market_data_type": market_data_type, "outside_rth": outside_rth, "mode": "paper", "read_only": True,
            "order_submitted": False, "label_status": "unlabeled",
            "collection_reason": str(collection_reason), "strategy": strategy,
            "entry_basis": entry_basis, "holding_horizon_days": holding_horizon_days,
            "entry_exit_timing": deepcopy(entry_exit_timing) if isinstance(entry_exit_timing, dict) else None,
            "outcome": None}

def label_paper_snapshot(snapshot: Dict[str, Any], *, exit_quote: Dict[str, Any], exited_at: str, pnl: float | None = None, label: str | None = None, fees: float | None = None, slippage: float | None = None, exit_basis: str | None = None, holding_horizon_days: float | None = None) -> Dict[str, Any]:
    """Return a labeled copy of a Paper snapshot without mutating the original."""
    if not isinstance(snapshot, dict):
        raise TypeError("snapshot must be a mapping")
    if snapshot.get("label_status") not in {"unlabeled", None}:
        raise ValueError("snapshot is already labeled")
    result = deepcopy(snapshot)
    result["outcome"] = {"exit_quote": deepcopy(exit_quote or {}), "exited_at": str(exited_at), "pnl": pnl,
                          "gross_pnl": pnl if fees is None and slippage is None else None,
                          "fees": fees, "slippage": slippage, "exit_basis": exit_basis,
                          "holding_horizon_days": holding_horizon_days if holding_horizon_days is not None else snapshot.get("holding_horizon_days"),
                          "label": label}
    result["label_status"] = "labeled"
    return result

def save_paper_snapshot(snapshot: Dict[str, Any], path: str | Path) -> str:
    target = Path(path)
    write_text_atomic(
        target,
        json.dumps(deepcopy(snapshot), indent=2, ensure_ascii=False) + "\n",
        backup_existing=True,
    )
    return str(target)

def load_paper_snapshot(path: str | Path) -> Dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))

def build_labeled_dataset(snapshots: list[Dict[str, Any]]) -> list[Dict[str, Any]]:
    """Return immutable training/evaluation rows from labeled snapshots only."""
    rows = []
    for snapshot in snapshots or []:
        if not isinstance(snapshot, dict) or snapshot.get("label_status") != "labeled":
            continue
        rows.append({"analysis_id": snapshot.get("analysis_id"), "ticker": snapshot.get("ticker"),
                     "captured_at": snapshot.get("captured_at"), "quote": deepcopy(snapshot.get("quote") or {}),
                     "outcome": deepcopy(snapshot.get("outcome") or {}), "mode": snapshot.get("mode", "paper"),
                     "strategy": snapshot.get("strategy"), "entry_basis": snapshot.get("entry_basis"),
                     "holding_horizon_days": snapshot.get("holding_horizon_days"),
                     "entry_exit_timing": deepcopy(snapshot.get("entry_exit_timing") or {})})
    return rows

def summarize_labeled_dataset(rows: list[Dict[str, Any]]) -> Dict[str, Any]:
    """Descriptive outcome counts; no calibration or performance claim."""
    profits = losses = flat = 0
    for row in rows or []:
        pnl = (row.get("outcome") or {}).get("pnl")
        if isinstance(pnl, (int, float)):
            if pnl > 0: profits += 1
            elif pnl < 0: losses += 1
            else: flat += 1
    total = profits + losses + flat
    horizons = [((row.get("outcome") or {}).get("holding_horizon_days")) for row in (rows or [])]
    horizons = [float(value) for value in horizons if isinstance(value, (int, float))]
    timing_rows = [row.get("entry_exit_timing") or {} for row in (rows or [])]
    timing_rows = [item for item in timing_rows if isinstance(item, dict) and item]
    timing_statuses = [str(item.get("status")) for item in timing_rows]
    triggers = [item.get("entry_trigger") for item in timing_rows]
    return {"sample_count": total, "profit_count": profits, "loss_count": losses,
            "flat_count": flat, "label_coverage": "labeled_only", "calibration_status": "not_calibrated",
            "horizon_observation_count": len(horizons),
            "average_holding_horizon_days": round(sum(horizons) / len(horizons), 4) if horizons else None,
            "cost_observation_count": sum(1 for row in (rows or []) if any((row.get("outcome") or {}).get(key) is not None for key in ("fees", "slippage"))),
            "gross_pnl_available_count": sum(1 for row in (rows or []) if (row.get("outcome") or {}).get("gross_pnl") is not None),
            "timing_observation_count": len(timing_rows),
            "timing_ready_count": timing_statuses.count("ready"),
            "timing_wait_count": timing_statuses.count("wait"),
            "timing_trigger_available_count": sum(1 for item in triggers if isinstance(item, dict) and item.get("status") != "not_available"),
            "timing_roll_rule_count": sum(1 for item in timing_rows if item.get("roll_conditions")),
            }

def calibration_readiness(rows: list[Dict[str, Any]], *, minimum_samples: int = 100) -> Dict[str, Any]:
    summary = summarize_labeled_dataset(rows)
    ready = summary["sample_count"] >= int(minimum_samples) and summary["profit_count"] > 0 and summary["loss_count"] > 0
    return {"ready": ready, "status": "ready_for_calibration" if ready else "insufficient_labeled_samples",
            "minimum_samples": int(minimum_samples), "summary": summary}

def summarize_timing_coverage(observations: list[Dict[str, Any]]) -> Dict[str, int]:
    """Describe timing-field coverage across labeled and unlabeled observations."""
    timing_rows = [item.get("entry_exit_timing") for item in (observations or [])]
    timing_rows = [item for item in timing_rows if isinstance(item, dict) and item]
    triggers = [item.get("entry_trigger") for item in timing_rows]
    exit_rules = [item.get("exit_rules") for item in timing_rows]
    return {
        "observation_count": len(observations or []),
        "timing_observation_count": len(timing_rows),
        "timing_missing_count": max(0, len(observations or []) - len(timing_rows)),
        "timing_ready_count": sum(1 for item in timing_rows if item.get("status") == "ready"),
        "timing_wait_count": sum(1 for item in timing_rows if item.get("status") == "wait"),
        "entry_trigger_available_count": sum(
            1 for item in triggers if isinstance(item, dict) and item.get("status") not in {None, "not_available"}
        ),
        "stop_loss_reference_count": sum(
            1 for item in exit_rules if isinstance(item, dict) and item.get("stop_loss") is not None
        ),
        "target_reference_count": sum(
            1 for item in exit_rules if isinstance(item, dict) and item.get("target_price") is not None
        ),
        "theta_exit_rule_count": sum(
            1 for item in exit_rules if isinstance(item, dict) and item.get("theta_exit") is not None
        ),
        "iv_crush_exit_rule_count": sum(
            1 for item in exit_rules if isinstance(item, dict) and item.get("iv_crush_exit") is not None
        ),
        "roll_rule_count": sum(1 for item in timing_rows if item.get("roll_conditions")),
    }

def build_empirical_validation_report(snapshots: list[Dict[str, Any]], *, minimum_samples: int = 100) -> Dict[str, Any]:
    """Build descriptive Paper outcomes; never claims calibration or improvement."""
    observations = [item for item in (snapshots or []) if isinstance(item, dict)]
    rows = build_labeled_dataset(observations)
    summary = summarize_labeled_dataset(rows)
    readiness = calibration_readiness(rows, minimum_samples=minimum_samples)
    collection_summary = {
        "observation_count": len(observations),
        "labeled_observation_count": sum(1 for item in observations if item.get("label_status") == "labeled"),
        "unlabeled_observation_count": sum(1 for item in observations if item.get("label_status") != "labeled"),
        "ranking_observation_count": sum(1 for item in observations if item.get("schema_version") == "paper_ranking_observation_v1"),
        "option_snapshot_count": sum(1 for item in observations if item.get("schema_version") == "paper_rth_snapshot_v1"),
        "timing_coverage": summarize_timing_coverage(observations),
    }
    return {"schema_version": "paper_empirical_validation_v1", "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "collection": collection_summary, "dataset": summary, "readiness": readiness, "calibration_status": "not_calibrated",
            "rows": rows, "read_only": True}

def build_report_from_collection_batches(paths: list[str | Path], *, minimum_samples: int = 100) -> Dict[str, Any]:
    """Load daily collection files, deduplicate observations, and report outcomes."""
    batches = [load_collection_batch(path) for path in (paths or [])]
    merged = merge_collection_batches(batches)
    report = build_empirical_validation_report(merged.get("captured", []), minimum_samples=minimum_samples)
    report["batch_count"] = merged.get("batch_count", 0)
    report["duplicate_analysis_ids"] = merged.get("duplicate_analysis_ids", [])
    report["collection_errors"] = merged.get("errors", [])
    return report

def write_empirical_validation_report(report: Dict[str, Any], output_path: str | Path) -> str:
    """Persist a Paper empirical report as JSON or concise Markdown."""
    target = Path(output_path)
    if target.suffix.lower() == ".json":
        write_text_atomic(target, json.dumps(deepcopy(report), indent=2, ensure_ascii=False) + "\n")
    else:
        dataset = report.get("dataset", {})
        collection = report.get("collection", {})
        timing = collection.get("timing_coverage", {})
        readiness = report.get("readiness", {})
        lines = ["# Paper Empirical Validation", "", f"- Observations: {collection.get('observation_count', 0)}",
                 f"- Unlabeled observations: {collection.get('unlabeled_observation_count', 0)}",
                 f"- Ranking observations: {collection.get('ranking_observation_count', 0)}",
                 f"- Samples: {dataset.get('sample_count', 0)}",
                 f"- Profit: {dataset.get('profit_count', 0)}", f"- Loss: {dataset.get('loss_count', 0)}",
                 f"- Timing observations: {dataset.get('timing_observation_count', 0)}",
                 f"- Timing ready/wait: {dataset.get('timing_ready_count', 0)}/{dataset.get('timing_wait_count', 0)}",
                 f"- Timing coverage (all observations): {timing.get('timing_observation_count', 0)}/{timing.get('observation_count', 0)}",
                 f"- Trigger/stop/target coverage: {timing.get('entry_trigger_available_count', 0)}/{timing.get('stop_loss_reference_count', 0)}/{timing.get('target_reference_count', 0)}",
                 f"- Theta/IV-crush/roll coverage: {timing.get('theta_exit_rule_count', 0)}/{timing.get('iv_crush_exit_rule_count', 0)}/{timing.get('roll_rule_count', 0)}",
                 f"- Calibration: {report.get('calibration_status', 'not_calibrated')}",
                 f"- Readiness: {readiness.get('status', 'unknown')}"]
        write_text_atomic(target, "\n".join(lines) + "\n")
    return str(target)
