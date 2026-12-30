"""Compare all quoted single-leg option candidates across selected expiries.

The comparator keeps contractual payoff, model probabilities, entry cash flow,
and execution quality in separate fields. It never treats an uncalibrated model
estimate as a historical win rate.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Mapping, Optional

from calculation_layer.expected_value_engine import ExpectedValueEngine
from calculation_layer.ibkr_quote_quality import assess_ibkr_quote
from calculation_layer.module29_short_option_analysis import ShortOptionAnalyzer
from calculation_layer.unified_contract_evaluator import UnifiedContractEvaluator
from utils.option_contract_terms import resolve_contract_multiplier


STRATEGIES = ("long_call", "long_put", "short_call", "short_put")
OPTION_SIDE_BY_STRATEGY = {
    "long_call": ("call", "calls"),
    "short_call": ("call", "calls"),
    "long_put": ("put", "puts"),
    "short_put": ("put", "puts"),
}


def resolve_canonical_candidates(
    comparison: Mapping[str, Any] | None,
    expiration_data: Iterable[Mapping[str, Any]] | None,
) -> Dict[str, Dict[str, Any]]:
    """Resolve executable comparator leaders back to their source contracts.

    The comparison result intentionally contains a compact summary rather than
    duplicating every quote row.  This resolver joins that summary to the exact
    expiry/strike row that was evaluated, so downstream modules can use the
    same contract identity and entry quote as the ranking report.  Candidates
    that are only model-eligible, reference-only, or blocked by execution
    quality are not promoted to the canonical trade context.
    """
    if not isinstance(comparison, Mapping):
        return {}

    rows_by_expiry: Dict[str, Dict[str, List[Mapping[str, Any]]]] = {}
    for expiry_payload in expiration_data or []:
        if not isinstance(expiry_payload, Mapping):
            continue
        expiration = str(expiry_payload.get("expiration") or "")[:10]
        if not expiration:
            continue
        rows_by_expiry[expiration] = {
            "calls": [row for row in OptionCandidateComparator._records(expiry_payload.get("calls"))
                      if isinstance(row, Mapping)],
            "puts": [row for row in OptionCandidateComparator._records(expiry_payload.get("puts"))
                     if isinstance(row, Mapping)],
        }

    summaries = comparison.get("strategy_summary") or {}
    resolved: Dict[str, Dict[str, Any]] = {}
    for strategy in STRATEGIES:
        summary = summaries.get(strategy) if isinstance(summaries, Mapping) else None
        if not isinstance(summary, Mapping):
            continue
        leader = summary.get("best_risk_adjusted_candidate")
        if not isinstance(leader, Mapping) or leader.get("execution_gate") != "pass":
            continue
        expiration = str(leader.get("expiration") or "")[:10]
        if not expiration:
            continue
        option_type, chain_key = OPTION_SIDE_BY_STRATEGY[strategy]
        rows = rows_by_expiry.get(expiration, {}).get(chain_key, [])
        if not rows:
            continue

        # Prefer a stable IBKR identity when it is present, then require the
        # evaluated strike as a second check.  A strike-only join is retained
        # for normalized test/snapshot rows that do not carry conId.
        identity = leader.get("contract_identity")
        identity = identity if isinstance(identity, Mapping) else {}
        nested_identity = identity.get("contract_identity")
        nested_identity = nested_identity if isinstance(nested_identity, Mapping) else {}

        def normalized_identity_value(value: Any, *, numeric: bool) -> Optional[str]:
            if value is None or (isinstance(value, str) and not value.strip()):
                return None
            if numeric:
                try:
                    number = float(value)
                    if math.isfinite(number) and number.is_integer():
                        return str(int(number))
                except (TypeError, ValueError):
                    pass
            return str(value).strip()

        identity_aliases = {
            "conId": ("conId", "con_id"),
            "localSymbol": ("localSymbol", "local_symbol"),
        }

        def values_for_identity(source: Mapping[str, Any], aliases: tuple[str, ...], *, numeric: bool) -> set[str]:
            return {
                normalized
                for key in aliases
                if (normalized := normalized_identity_value(source.get(key), numeric=numeric)) is not None
            }

        expected_identity: Dict[str, set[str]] = {}
        for canonical_key, aliases in identity_aliases.items():
            values = values_for_identity(identity, aliases, numeric=canonical_key == "conId")
            values.update(
                values_for_identity(nested_identity, aliases, numeric=canonical_key == "conId")
            )
            # Conflicting aliases in the summary are themselves an identity
            # integrity failure; do not guess which one was intended.
            if len(values) > 1:
                expected_identity[canonical_key] = values
            elif values:
                expected_identity[canonical_key] = values

        has_stable_identity = bool(expected_identity)

        def identity_match(row: Mapping[str, Any]) -> bool:
            if not has_stable_identity or any(len(values) != 1 for values in expected_identity.values()):
                return False
            for canonical_key, aliases in identity_aliases.items():
                expected_values = expected_identity.get(canonical_key)
                if not expected_values:
                    continue
                actual_values = values_for_identity(
                    row,
                    aliases,
                    numeric=canonical_key == "conId",
                )
                if len(actual_values) != 1 or actual_values != expected_values:
                    return False
            return True

        try:
            leader_strike = float(leader.get("strike"))
        except (TypeError, ValueError):
            continue
        strike_rows = []
        for row in rows:
            try:
                row_strike = float(row.get("strike", row.get("strike_price")))
            except (TypeError, ValueError):
                continue
            if math.isfinite(row_strike) and math.isclose(row_strike, leader_strike, rel_tol=0.0, abs_tol=1e-8):
                strike_rows.append(row)
        if not strike_rows:
            continue
        if has_stable_identity:
            matching_rows = [row for row in strike_rows if identity_match(row)]
            if len(matching_rows) != 1:
                # An identity-bearing leader must resolve to that exact
                # contract. Falling back by strike could substitute an
                # adjusted or otherwise distinct option with the same strike.
                continue
            contract = matching_rows[0]
        else:
            # Snapshot/test inputs without a stable IBKR identifier can be
            # joined by strike only when that join is unambiguous.
            if len(strike_rows) != 1:
                continue
            contract = strike_rows[0]
        contract_copy = dict(contract)
        contract_copy.setdefault("expiration", expiration)
        contract_copy.setdefault("option_type", option_type)
        resolved[strategy] = {
            "contract": contract_copy,
            "candidate": dict(leader),
            "selection_source": "comparator_best_risk_adjusted",
        }
    return resolved


class OptionCandidateComparator:
    """Build a cross-expiry, cross-strike comparison from normalized chains."""

    MIN_VOLUME = 10
    MIN_OPEN_INTEREST = 100
    MAX_ACTIONABLE_SPREAD_PCT = 10.0

    def __init__(
        self,
        *,
        expected_value_engine: Optional[ExpectedValueEngine] = None,
        contract_evaluator: Optional[UnifiedContractEvaluator] = None,
    ) -> None:
        self.expected_value_engine = expected_value_engine or ExpectedValueEngine()
        self.contract_evaluator = contract_evaluator or UnifiedContractEvaluator()

    def compare(
        self,
        *,
        expiration_data: Iterable[Mapping[str, Any]],
        current_price: float,
        direction_bias: str = "neutral",
        direction_strength: Optional[float] = None,
        fallback_volatility: Optional[float] = None,
        fallback_volatility_unit: str = "decimal",
        limit_per_strategy: int = 3,
        account_context: Optional[Mapping[str, Any]] = None,
        evaluation_time: Any = None,
        selection_scope: str = "independent_strategies",
        risk_free_rate: float = 0.0,
        dividend_yield: float = 0.0,
        borrow_rate: float = 0.0,
        implied_rnd: Optional[Dict[str, Any]] = None,
        implied_rnd_by_expiry: Optional[Dict[str, Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """Return all contract evaluations plus compact per-strategy leaders."""
        # Older callers used the Module 24 labels ``Call``/``Put``.  Normalize
        # once at the boundary so the scenario engine and the joint decision
        # apply the same underlying thesis instead of silently treating those
        # labels as neutral.
        from calculation_layer.joint_option_decision import normalize_direction_bias
        direction_bias = normalize_direction_bias(direction_bias)
        # Direction is reported as shared market context. It must not tilt the
        # contractual EV used to compare strikes or strategies.
        model_direction_bias = 'neutral'
        model_direction_strength = None
        comparison_time = evaluation_time or datetime.now(timezone.utc)
        price = self._positive_float(current_price)
        if price is None:
            return {"status": "unavailable", "reason": "current underlying price is unavailable"}

        candidates: List[Dict[str, Any]] = []
        # The chain is intentionally enumerated before scoring.  Keep a
        # separate, cheap inventory so the report can distinguish
        # "contracts returned by IBKR" from "contracts that passed the full
        # pricing/quality model".  This also makes missing coverage visible
        # instead of making a top-three list look like an exhaustive scan.
        raw_contract_count_by_strategy = {strategy: 0 for strategy in STRATEGIES}
        fast_scan_eligible_count_by_strategy = {strategy: 0 for strategy in STRATEGIES}
        skipped = {strategy: 0 for strategy in STRATEGIES}
        skipped_reasons = {strategy: {} for strategy in STRATEGIES}
        expiry_count = 0
        for expiry_payload in expiration_data or []:
            if not isinstance(expiry_payload, Mapping):
                continue
            expiration = str(expiry_payload.get("expiration") or "")[:10]
            if not expiration:
                continue
            expiry_count += 1
            time_years = self._positive_float(expiry_payload.get("time_to_expiration_years"))
            calendar_days = self._integer(
                expiry_payload.get("calendar_days", expiry_payload.get("days")), default=0
            )
            trading_days = self._integer(
                expiry_payload.get("trading_days", expiry_payload.get("days")), default=0
            )

            # W-05: Build strike -> corresponding Put mid/bid map for exact D > P ex-div early exercise check
            put_price_by_strike: Dict[float, float] = {}
            for _prow in self._records(expiry_payload.get("puts")):
                _pk = self._positive_float(_prow.get("strike", _prow.get("strike_price")))
                _pbid = self._nonnegative_float(_prow.get("bid"))
                _pask = self._nonnegative_float(_prow.get("ask"))
                _pmark = self._nonnegative_float(_prow.get("markPrice", _prow.get("mark_price", _prow.get("mid"))))
                _ppx = (
                    ((_pbid + _pask) / 2.0)
                    if (_pbid is not None and _pask is not None and _pask >= _pbid and _pbid > 0)
                    else (_pbid if _pbid and _pbid > 0 else _pmark)
                )
                if _pk is not None and _ppx is not None and _ppx > 0:
                    put_price_by_strike[round(_pk, 4)] = float(_ppx)

            # R2-H03: Use per-expiry RND strictly matched to this contract's expiration (never broadcast cross-expiry)
            expiry_rnd = (
                (implied_rnd_by_expiry or {}).get(expiration)
                if implied_rnd_by_expiry is not None
                else implied_rnd
            )
            for strategy in STRATEGIES:
                option_type, chain_key = OPTION_SIDE_BY_STRATEGY[strategy]
                rows = self._records(expiry_payload.get(chain_key))
                for contract in rows:
                    raw_contract_count_by_strategy[strategy] += 1
                    if self._passes_fast_scan(contract, strategy, current_price=price):
                        fast_scan_eligible_count_by_strategy[strategy] += 1
                    _multiplier, multiplier_status = resolve_contract_multiplier(
                        contract, contract.get("contract_identity")
                    )
                    if multiplier_status != "valid":
                        skipped[strategy] += 1
                        reason = f"contract_multiplier_{multiplier_status}"
                        skipped_reasons[strategy][reason] = skipped_reasons[strategy].get(reason, 0) + 1
                        continue
                    candidate = self._evaluate_candidate(
                        contract=contract,
                        strategy=strategy,
                        option_type=option_type,
                        expiration=expiration,
                        calendar_days=calendar_days,
                        trading_days=trading_days,
                        time_years=time_years,
                        current_price=price,
                        direction_bias=model_direction_bias,
                        direction_strength=model_direction_strength,
                        fallback_volatility=fallback_volatility,
                        fallback_volatility_unit=fallback_volatility_unit,
                        account_context=account_context,
                        evaluation_time=comparison_time,
                        risk_free_rate=risk_free_rate,
                        dividend_yield=dividend_yield,
                        borrow_rate=borrow_rate,
                        implied_rnd=expiry_rnd,
                        put_price_by_strike=put_price_by_strike,
                    )
                    if candidate is None:
                        skipped[strategy] += 1
                        continue
                    candidates.append(candidate)

        strategy_summary: Dict[str, Any] = {}
        for strategy in STRATEGIES:
            strategy_candidates = [item for item in candidates if item["strategy"] == strategy]
            executable = [item for item in strategy_candidates if item["execution_gate"] == "pass"]
            model_eligible = [
                item for item in strategy_candidates
                # A model candidate answers "which contract has the best
                # payoff model?".  It remains useful when the quote cannot be
                # executed at this instant, provided the entry quote is valid.
                # Only a buy-side ask below intrinsic violates the immediate-
                # exercise floor; a lower sell-side bid is an uncompetitive
                # price, not an arbitrage violation. The execution gate is
                # reported alongside it and is enforced by
                # best_risk_adjusted_candidate/overall_preferred_candidate.
                if item.get("price_validation_status") == "valid"
                and item.get("risk_adjusted_expected_value") is not None
                and item.get("expected_value_contractual_per_contract") is not None
            ]
            ranked = sorted(
                [
                    item for item in executable
                    if item.get("expected_value_contractual_per_contract") is not None
                    and item["expected_value_contractual_per_contract"] > 0
                    and item.get("risk_adjusted_expected_value") is not None
                ],
                key=self._ranking_key,
                reverse=True,
            )
            model_ranked = sorted(model_eligible, key=self._ranking_key, reverse=True)
            # Do not pre-stamp per-contract-IV strategy_rank/ranking_score before
            # build_joint_decision, otherwise joint ranking is overridden by per-contract IV (P0-09).
            quoted = [
                item for item in strategy_candidates
                if item.get("entry_price_source") in {"ask", "bid"}
                and item.get("bid") is not None
                and item.get("ask") is not None
                and item.get("ask") >= item.get("bid")
                and item.get("price_validation_status") == "valid"
            ]
            if strategy.startswith("long"):
                cost_rows = [item for item in quoted if item.get("entry_cost_per_contract") is not None]
                lowest_cost = min(cost_rows, key=lambda item: item["entry_cost_per_contract"]) if cost_rows else None
                best_cashflow = None
            else:
                credit_rows = [item for item in quoted if item.get("credit_per_contract") is not None]
                best_cashflow = max(credit_rows, key=lambda item: item["credit_per_contract"]) if credit_rows else None
                lowest_cost = None

            best = ranked[0] if ranked else None
            finite_profit_rows = [
                item for item in quoted
                if item.get("max_profit_per_contract") is not None
                and not item.get("max_profit_is_unlimited")
            ]
            max_profit_candidate = (
                max(finite_profit_rows, key=lambda item: item["max_profit_per_contract"])
                if finite_profit_rows else None
            )
            max_profit_probability_rows = [
                item for item in strategy_candidates
                if item.get("price_validation_status") == "valid"
                if item.get("probability_of_max_profit_at_expiry") is not None
            ]
            # A zero probability is a meaningful model result, but it does
            # not identify a useful strike.  Selecting the first zero-valued
            # row (the old behaviour) made the report claim that an arbitrary
            # strike had the "highest" chance of maximum profit.  Keep the
            # diagnostic maximum separately and only expose a strike when the
            # maximum is positive.
            max_profit_probability_value = (
                max(
                    float(item["probability_of_max_profit_at_expiry"])
                    for item in max_profit_probability_rows
                    if math.isfinite(float(item["probability_of_max_profit_at_expiry"]))
                )
                if max_profit_probability_rows
                else None
            )
            positive_max_profit_probability_rows = [
                item for item in max_profit_probability_rows
                if float(item["probability_of_max_profit_at_expiry"]) > 1e-9
            ]
            max_profit_probability_candidate = (
                max(
                    positive_max_profit_probability_rows,
                    key=lambda item: (
                        item["probability_of_max_profit_at_expiry"],
                        self._ranking_key(item),
                    ),
                )
                if positive_max_profit_probability_rows else None
            )
            if not max_profit_probability_rows:
                max_profit_probability_status = "unavailable"
            elif max_profit_probability_value is not None and max_profit_probability_value <= 1e-9:
                max_profit_probability_status = "zero_for_all_valid_candidates"
            else:
                max_profit_probability_status = "positive_candidate_available"
            strategy_summary[strategy] = {
                "candidate_count": len(strategy_candidates),
                "executable_quote_count": len(executable),
                "review_required_quote_count": sum(
                    item["execution_gate"] == "review_required" for item in strategy_candidates
                ),
                "skipped_count": skipped[strategy],
                "skipped_reasons": skipped_reasons[strategy],
                "best_risk_adjusted_candidate": self._summary_candidate(best),
                "best_model_candidate": self._summary_candidate(model_ranked[0]) if model_ranked else None,
                "lowest_debit_candidate": self._summary_candidate(lowest_cost),
                "highest_credit_candidate": self._summary_candidate(best_cashflow),
                "maximum_profit_candidate": self._summary_candidate(max_profit_candidate),
                "maximum_profit_probability_candidate": self._summary_candidate(
                    max_profit_probability_candidate
                ),
                "maximum_profit_probability_max": max_profit_probability_value,
                "maximum_profit_probability_status": max_profit_probability_status,
                "maximum_profit_is_unlimited": any(
                    item.get("max_profit_is_unlimited") for item in quoted
                ),
                "top_candidates": [self._summary_candidate(item) for item in ranked[:max(1, limit_per_strategy)]],
            }

        from calculation_layer.joint_option_decision import build_joint_decision
        shared_volatility = self._normalize_volatility(fallback_volatility, unit=fallback_volatility_unit)
        joint = build_joint_decision(
            candidates, current_price=price, forecast_volatility=shared_volatility,
            forecast_source="historical_volatility_input", direction_bias=direction_bias,
            selection_scope=selection_scope, limit=limit_per_strategy,
            risk_free_rate=float(risk_free_rate or 0.0),
            dividend_yield=float(dividend_yield or 0.0),
            borrow_rate=float(borrow_rate or 0.0),
            implied_rnd=implied_rnd,
            implied_rnd_by_expiry=implied_rnd_by_expiry,
        )

        def full_candidate(summary):
            if not summary:
                return None
            return next((item for item in candidates if item.get('joint_metrics') is summary.get('joint_metrics')), None)

        # The four strategies are independent. Never expose a cross-strategy
        # winner through this legacy overall field. Per-strategy summaries stay
        # available above, while incomplete rows remain diagnostics.
        overall = []
        overall_model = []

        scope = {
            "expiration_count": expiry_count,
            "expiration_dates": sorted({item["expiration"] for item in candidates}),
            "contract_candidate_count": len(candidates),
            "raw_contract_count_by_strategy": raw_contract_count_by_strategy,
            "fast_scan_eligible_count_by_strategy": fast_scan_eligible_count_by_strategy,
            "fast_scan_rule": (
                "strike, positive entry-side quote, explicit multiplier, and a non-negative two-sided quote "
                "when available; full model evaluation still runs on every returned contract"
            ),
            "skipped_candidate_count_by_strategy": skipped,
            "skipped_candidate_reasons_by_strategy": skipped_reasons,
            "probabilities_calibrated": False,
            "probability_definition": "model probability of contractual profit at expiration after entry premium",
            "probability_field_definitions": {
                "probability_of_profit_at_expiry": (
                    "model probability that the option position has positive contractual P/L at expiry "
                    "after the entry premium; it is not a calibrated historical win rate"
                ),
                "probability_of_touch_strike": (
                    "uncalibrated path estimate that the underlying reaches the strike at any time "
                    "through expiration; it is not the probability of profit"
                ),
                "probability_of_finishing_itm": (
                    "model probability that the option finishes in the money at expiration; it does not "
                    "include the premium breakeven"
                ),
            },
            "model_candidate_rule": (
                "price_validation_status=valid with finite model EV and defined risk; execution_gate may "
                "be blocked/review_required, so it is diagnostic until the quote passes execution checks"
            ),
            "execution_candidate_rule": (
                "execution_gate=pass; this is the only class eligible for an immediate trade preference"
            ),
            "cross_layer_comparison_note": (
                "Module 22/27 heuristic scores and this comparator contractual model may select different "
                "strikes because they use different ranking inputs; compare POP only when premium, volatility, "
                "direction strength, and expiry inputs are aligned"
            ),
            "touch_definition": (
                "uncalibrated path estimate: call underlying reaches or exceeds strike; "
                "put underlying reaches or falls below strike at any time through expiration"
            ),
            "maximum_profit_probability_definition": (
                "short option: expires out of the money and keeps the full entry credit; "
                "long call has no finite maximum; long put reaches its finite maximum only at zero underlying"
            ),
            "entry_quote_rule": "long enters at ask; short enters at bid; mark/last is reference only",
            "intrinsic_value_rule": (
                "an entry-side ask or bid below current intrinsic value is not used for model probability, "
                "expected value, or executable ranking; this quote alone does not prove provider error. "
                "A non-executable mark/last below intrinsic remains diagnostic; reference-only prices "
                "cannot produce probability, expected value, or ranking"
            ),
            "ranking_rule": "contractual expected value divided by maximum defined loss, then model profit probability",
            "short_call_note": "joint comparison includes verified covered stock-plus-call payoff; naked-call unlimited loss has no finite-risk ranking",
            "overall_ranking_rule": "four single-leg strategies are analyzed independently; no cross-strategy overall preference",
            "short_option_risk_gate_rule": (
                "short call requires explicit covered-share or margin authorization; short put requires explicit "
                "cash-secured/assignment-capital authorization; high assignment or early-exercise risk is blocked "
                "and medium/unknown risk remains review_required"
            ),
            "assignment_risk_is_calibrated": False,
            "transaction_costs_included": False,
            "transaction_cost_note": "broker commissions, taxes, and additional slippage are not included",
        }
        return {
            "status": "success" if candidates else "unavailable",
            "reason": None if candidates else "no option contracts had a usable reference premium",
            "current_price": price,
            "direction_bias": direction_bias,
            "direction_strength": direction_strength,
            "scope": scope,
            "strategy_summary": strategy_summary,
            "joint_decision": joint,
            "overall_preferred_candidate": self._summary_candidate(overall[0]) if overall else None,
            "overall_model_candidate": self._summary_candidate(overall_model[0]) if overall_model else None,
            "overall_top_candidates": [self._summary_candidate(item) for item in overall[:max(1, limit_per_strategy)]],
            "candidates": candidates,
        }

    @classmethod
    def _passes_fast_scan(
        cls,
        contract: Mapping[str, Any],
        strategy: str,
        *,
        current_price: float,
    ) -> bool:
        """Cheap inventory gate used for audit telemetry, not final ranking.

        It deliberately does not reject a contract from the full model: a
        missing volume/OI or a reference-only quote must remain visible as a
        skipped or review-required reason.  The method only reports how many
        rows are immediately plausible before the expensive expected-value
        calculation.
        """
        if not isinstance(contract, Mapping):
            return False
        try:
            strike = float(contract.get("strike", contract.get("strike_price")))
        except (TypeError, ValueError):
            return False
        if not math.isfinite(strike) or strike <= 0:
            return False
        multiplier, status = resolve_contract_multiplier(
            contract, contract.get("contract_identity")
        )
        if status != "valid" or multiplier is None:
            return False
        side_is_long = str(strategy).lower().startswith("long")
        quote_field = "ask" if side_is_long else "bid"
        try:
            entry = float(contract.get(quote_field))
        except (TypeError, ValueError):
            return False
        if not math.isfinite(entry) or entry <= 0:
            return False
        try:
            bid = float(contract.get("bid")) if contract.get("bid") is not None else None
            ask = float(contract.get("ask")) if contract.get("ask") is not None else None
        except (TypeError, ValueError):
            bid, ask = None, None
        if bid is not None and ask is not None and (bid < 0 or ask < bid):
            return False
        return True

    def _evaluate_candidate(
        self,
        *,
        contract: Mapping[str, Any],
        strategy: str,
        option_type: str,
        expiration: str,
        calendar_days: int,
        trading_days: int,
        time_years: Optional[float],
        current_price: float,
        direction_bias: str,
        direction_strength: Optional[float],
        fallback_volatility: Optional[float],
        fallback_volatility_unit: str,
        account_context: Optional[Mapping[str, Any]],
        evaluation_time: Any,
        risk_free_rate: float = 0.0,
        dividend_yield: float = 0.0,
        borrow_rate: float = 0.0,
        implied_rnd: Optional[Dict[str, Any]] = None,
        put_price_by_strike: Optional[Dict[float, float]] = None,
    ) -> Optional[Dict[str, Any]]:
        strike = self._positive_float(contract.get("strike", contract.get("strike_price")))
        if strike is None:
            return None
        bid = self._nonnegative_float(contract.get("bid"))
        ask = self._nonnegative_float(contract.get("ask"))
        mark = self._nonnegative_float(
            contract.get("markPrice", contract.get("mark_price", contract.get("mid")))
        )
        last = self._nonnegative_float(contract.get("lastPrice", contract.get("last_price")))
        side_is_long = strategy.startswith("long")
        executable_price = ask if side_is_long else bid
        price_source = "ask" if side_is_long else "bid"
        if executable_price is None or executable_price <= 0:
            executable_price = mark if mark and mark > 0 else last
            price_source = "mark_reference" if mark and mark > 0 else "last_reference"
        if executable_price is None or executable_price <= 0:
            return None

        scan_reference_price = current_price
        stock_context = contract.get('stock_quote_context')
        underlying_blockers = []
        if isinstance(stock_context, Mapping):
            observed_price = self._positive_float(stock_context.get('price'))
            if observed_price is not None:
                current_price = observed_price
                if abs(current_price-scan_reference_price) / scan_reference_price > .0025:
                    underlying_blockers.append('underlying_quote_differs_from_shared_scan_reference')
            else:
                underlying_blockers.append('underlying_quote_price_missing')
            if stock_context.get('quote_usable_for_execution') is not True:
                underlying_blockers.append('underlying_quote_not_usable_for_execution')

        intrinsic_value = (
            max(current_price - strike, 0.0)
            if option_type == "call"
            else max(strike - current_price, 0.0)
        )
        reference_price = mark if mark is not None and mark > 0 else last
        reference_price_source = "mark" if mark is not None and mark > 0 else (
            "last" if last is not None and last > 0 else None
        )
        # Use the executable side selected by the strategy for entry validation.
        # A displayed sell bid below intrinsic is not, by itself, proof that
        # the provider is wrong; it is still an unusable short-entry basis for
        # this model and must not receive an EV or executable recommendation.
        # Mark/last remain non-executable references and do not invalidate a
        # separately valid ask/bid entry.
        price_tolerance = 0.0002
        entry_price_raw_below_intrinsic = bool(
            executable_price < intrinsic_value
        )
        bid_below_intrinsic = bool(bid is not None and bid < intrinsic_value)
        ask_below_intrinsic = bool(ask is not None and ask < intrinsic_value)
        reference_price_raw_below_intrinsic = bool(
            reference_price is not None
            and reference_price < intrinsic_value
        )
        entry_price_below_intrinsic = bool(
            price_source in {"ask", "bid"}
            and executable_price + price_tolerance < intrinsic_value
        )
        reference_price_below_intrinsic = bool(
            reference_price is not None
            and reference_price + price_tolerance < intrinsic_value
        )

        volume = self._integer(contract.get("volume"), default=0)
        # Prefer either alias when one provider leaves the other as ``None``.
        # This keeps liquidity gates, candidate rows, and quote-quality
        # diagnostics on the same observed open-interest value.
        open_interest_value = contract.get("openInterest")
        if self._optional_float(open_interest_value) is None:
            open_interest_value = contract.get("open_interest")
        open_interest = self._integer(open_interest_value, default=0)
        has_two_sided_quote = bool(bid and bid > 0 and ask and ask > 0 and ask >= bid)
        crossed_quote = bool(bid and ask and bid > ask)
        spread = (ask - bid) if has_two_sided_quote else None
        midpoint = ((ask + bid) / 2.0) if has_two_sided_quote else None
        spread_pct = spread / midpoint * 100.0 if spread is not None and midpoint and midpoint > 0 else None

        execution_reasons: List[str] = list(underlying_blockers)
        execution_review_reasons: List[str] = []
        if price_source not in {"ask", "bid"}:
            execution_reasons.append("entry-side bid/ask unavailable; reference price only")
        if crossed_quote:
            execution_reasons.append("crossed bid/ask")
        if not has_two_sided_quote:
            execution_reasons.append("two-sided quote unavailable")
        if entry_price_below_intrinsic:
            execution_reasons.append(
                f"entry-side {price_source} ${executable_price:.4f} is below intrinsic value "
                f"${intrinsic_value:.4f}"
            )
        if reference_price_below_intrinsic:
            execution_review_reasons.append(
                f"non-executable reference {reference_price_source or 'price'} is below intrinsic value; "
                "verify synchronized stock and option observations"
            )
        if spread_pct is not None and spread_pct > self.MAX_ACTIONABLE_SPREAD_PCT:
            execution_reasons.append(
                f"spread {spread_pct:.2f}% exceeds {self.MAX_ACTIONABLE_SPREAD_PCT:.1f}% action threshold"
            )
        if volume < self.MIN_VOLUME and open_interest < self.MIN_OPEN_INTEREST:
            execution_reasons.append(
                f"volume/open interest below {self.MIN_VOLUME}/{self.MIN_OPEN_INTEREST} liquidity screen"
            )
        quote_quality = assess_ibkr_quote(dict(contract), now=evaluation_time)
        quote_warnings = set(quote_quality.get("warnings") or [])
        blocking_quality_warnings = {
            "estimated_bid_ask", "invalid_quote_value", "stale_quote",
            "invalid_quote_age", "invalid_quote_timestamp", "delayed_or_frozen_market_data",
            "outside_rth", "non_executable_quote_condition", "one_sided_or_missing_quote",
            "crossed_market", "quote_size_unavailable",
        }
        quality_blockers = sorted(quote_warnings & blocking_quality_warnings)
        source = str(contract.get("data_source") or contract.get("snapshot_source") or "").lower()
        if source and "ibkr" not in source:
            quality_blockers.append("option_quote_source_is_not_ibkr")
        elif not source:
            execution_review_reasons.append("option quote source is unavailable")

        market_data_type = contract.get("market_data_type")
        if market_data_type in (1, "1", "Live", "live") and source and "ibkr" in source:
            pass
        elif market_data_type is not None:
            quality_blockers.append("option market data is not confirmed live")
        else:
            execution_review_reasons.append("option market-data type is unavailable")

        freshness = quote_quality.get("quote_freshness")
        # IBKR's live option snapshot API may expose only a local observation
        # timestamp, not a provider as-of timestamp.  assess_ibkr_quote labels
        # that narrow case observed_recent; it is execution-eligible only
        # because the live-IBKR and age checks above/below are also enforced.
        if freshness not in {"fresh", "observed_recent"}:
            execution_review_reasons.append(
                f"quote freshness is {freshness or 'unknown'}"
            )
        if quote_quality.get("quote_condition_status") != "available":
            execution_review_reasons.append("quote-condition evidence is unavailable")
        if quote_quality.get("open_interest_freshness") != "fresh":
            execution_review_reasons.append("open-interest freshness is not confirmed")
        if quote_quality.get("exchange_provenance_status") != "present":
            execution_review_reasons.append("quote exchange provenance is unavailable")

        execution_reasons.extend(quality_blockers)

        multiplier, multiplier_status = resolve_contract_multiplier(
            contract, contract.get("contract_identity")
        )
        if multiplier_status != "valid" or multiplier is None:
            return None
        assignment = self._assess_assignment_context(
            contract=contract,
            strategy=strategy,
            stock_price=current_price,
            strike_price=strike,
            premium=executable_price,
            days_to_expiration=calendar_days,
            multiplier=multiplier,
            account_context=account_context,
            risk_free_rate=risk_free_rate,
            corresponding_put_price=(
                put_price_by_strike.get(round(strike, 4))
                if isinstance(put_price_by_strike, dict) and strategy == "short_call"
                else None
            ),
        )
        assignment_blockers = list(assignment.get("execution_blockers") or [])
        assignment_reviews = list(assignment.get("execution_review_reasons") or [])
        execution_reasons.extend(assignment_blockers)
        execution_review_reasons.extend(assignment_reviews)
        if execution_reasons:
            execution_gate = "blocked"
        elif execution_review_reasons:
            execution_gate = "review_required"
        else:
            execution_gate = "pass"
        greeks = {
            name: self._optional_float(contract.get(name))
            for name in ("delta", "gamma", "theta", "vega", "rho")
        }
        iv, iv_unit_status, iv_input_basis = self._resolve_contract_volatility(contract)
        provider_iv_source = ""
        for source_value in (
            contract.get("iv_source_effective"),
            contract.get("iv_source"),
            contract.get("iv_source_raw"),
        ):
            if source_value is None:
                continue
            source_text = str(source_value).strip()
            if source_text and source_text.lower() not in {"nan", "none", "nat"}:
                provider_iv_source = source_text.lower()
                break
        volatility_source = None
        if iv is not None:
            if provider_iv_source in {"local_calculator_fallback", "self_calculated", "local_calculation"}:
                volatility_source = "local_calculator_fallback"
            elif provider_iv_source.startswith("ibkr") or not provider_iv_source:
                # Legacy normalized IBKR chain rows did not always carry an
                # explicit IV source; the caller-provided contract IV remains
                # the best available source classification in that case.
                volatility_source = "contract_iv"
            else:
                volatility_source = provider_iv_source
        if iv is None:
            # Do not hide conflicting contract IV encodings behind an HV
            # fallback. A disagreement between the percent and decimal fields
            # is a data-lineage defect that must suppress this probability.
            if iv_unit_status != "conflict":
                iv = self._normalize_volatility(
                    fallback_volatility,
                    unit=fallback_volatility_unit,
                )
            if iv is not None:
                volatility_source = "historical_volatility_fallback"
        volatility_input_basis = iv_input_basis
        if volatility_source == "historical_volatility_fallback":
            volatility_input_basis = f"historical_volatility_{fallback_volatility_unit}"

        liquidity = {
            "volume": volume,
            "open_interest": open_interest,
            "bid_ask_spread": spread,
            "bid_ask_spread_pct": spread_pct,
        }
        payoff = self.contract_evaluator.evaluate(
            {
                "strategy": strategy,
                "strike": strike,
                "entry_premium": executable_price,
                "underlying_price": current_price,
                "current_option_price": mark or last,
                "multiplier": multiplier,
                "bid": bid,
                "ask": ask,
                "greeks": greeks,
                "iv": iv,
                "liquidity": liquidity,
                "data_quality": "two_sided_quote" if has_two_sided_quote else "reference_only",
                "expiration": expiration,
            }
        )

        probability = None
        # Model the actual entry-side quote only when its price is consistent
        # with immediate exercise value. Marks/lasts below intrinsic stay
        # visible as reference-quality diagnostics but do not replace or
        # invalidate a separately valid ask/bid used for the entry payoff.
        model_price_valid = (
            price_source in {"ask", "bid"}
            and not entry_price_below_intrinsic
        )
        if model_price_valid and iv is not None and time_years is not None and time_years > 0:
            probability = self.expected_value_engine.evaluate_option_trade(
                current_price=current_price,
                strike=strike,
                premium=executable_price,
                option_type=option_type,
                strategy_type=strategy,
                days_to_expiration=calendar_days,
                annualized_volatility=iv,
                direction_bias="neutral",
                direction_strength=None,
                contract_multiplier=multiplier,
                time_to_expiration_years=time_years,
                contractual_only=True,
                risk_free_rate=float(contract.get("risk_free_rate") if contract.get("risk_free_rate") is not None else (risk_free_rate or 0.0)),
                dividend_yield=float(contract.get("dividend_yield") if contract.get("dividend_yield") is not None else (dividend_yield or 0.0)),
                borrow_rate=float(contract.get("borrow_rate") if contract.get("borrow_rate") is not None else (borrow_rate or 0.0)),
                implied_rnd=implied_rnd,
            )
            if probability.get("status") != "available":
                probability = None
        else:
            probability = None

        unit_risk = payoff.get("max_loss")
        risk_total = payoff.get("max_loss_total")
        contractual_expected_value = (
            probability.get("contractual_expected_value_per_contract")
            if probability else None
        )
        expected_value = contractual_expected_value
        assignment_penalty = self._optional_float(assignment.get("assignment_penalty")) or 0.0
        assignment_factor = max(0.0, 1.0 - assignment_penalty / 100.0)
        if contractual_expected_value is not None and contractual_expected_value < 0:
            assignment_factor = 1.0 + assignment_penalty / 100.0
        assignment_adjusted_expected_value = (
            float(contractual_expected_value) * assignment_factor
            if contractual_expected_value is not None and strategy.startswith("short")
            else contractual_expected_value
        )
        risk_adjusted_ev = (
            float(assignment_adjusted_expected_value) / float(risk_total)
            if assignment_adjusted_expected_value is not None
            and risk_total is not None and float(risk_total) > 0
            else None
        )
        entry_cash = round(executable_price * multiplier, 2)
        return {
            "strategy": strategy,
            "option_type": option_type,
            "expiration": expiration,
            "calendar_days": calendar_days,
            "trading_days": trading_days,
            "time_to_expiration_years": time_years,
            "contract_multiplier": multiplier,
            "multiplier": multiplier,
            "strike": strike,
            "underlying_price": current_price,
            "scan_reference_underlying_price": scan_reference_price,
            "underlying_price_input_basis": 'per_contract_stock_monitor' if isinstance(stock_context, Mapping) else 'scan_reference',
            "intrinsic_value": round(intrinsic_value, 4),
            "entry_premium_per_share": round(executable_price, 4),
            "entry_price_source": price_source,
            "reference_price": round(reference_price, 4) if reference_price is not None else None,
            "reference_price_source": reference_price_source,
            "price_validation_tolerance": round(price_tolerance, 4),
            "entry_price_raw_below_intrinsic": entry_price_raw_below_intrinsic,
            "bid_below_intrinsic": bid_below_intrinsic,
            "ask_below_intrinsic": ask_below_intrinsic,
            "reference_price_raw_below_intrinsic": reference_price_raw_below_intrinsic,
            "entry_price_below_intrinsic": entry_price_below_intrinsic,
            "reference_price_below_intrinsic": reference_price_below_intrinsic,
            "price_validation_status": (
                "valid" if model_price_valid
                else "reference_only" if price_source not in {"ask", "bid"}
                else "invalid"
            ),
            "price_validation_reason": (
                f"entry-side {price_source} below intrinsic value; model probability and EV withheld"
                if entry_price_below_intrinsic
                else "reference price below intrinsic; not used as entry price" if reference_price_below_intrinsic
                else "entry-side quote unavailable; reference price is diagnostic only"
                if price_source not in {"ask", "bid"}
                else "valid"
            ),
            "entry_cost_per_contract": entry_cash if side_is_long and price_source == "ask" else None,
            "credit_per_contract": entry_cash if not side_is_long and price_source == "bid" else None,
            "breakeven": round(payoff.get("breakeven"), 4) if payoff.get("breakeven") is not None else None,
            "max_profit_per_contract": round(payoff.get("max_profit_total"), 2) if payoff.get("max_profit_total") is not None else None,
            "max_loss_per_contract": round(payoff.get("max_loss_total"), 2) if payoff.get("max_loss_total") is not None else None,
            "assignment_capital_per_contract": round(strike * multiplier, 2) if strategy == "short_put" else None,
            "assignment_risk": assignment.get("assignment_risk"),
            "assignment_risk_level": assignment.get("assignment_risk_level"),
            "assignment_risk_score": assignment.get("assignment_risk_score"),
            "assignment_penalty": assignment_penalty if strategy.startswith("short") else None,
            "assignment_adjustment_factor": assignment_factor if strategy.startswith("short") else None,
            "assignment_adjusted_expected_value_per_contract": assignment_adjusted_expected_value,
            "assignment_gate": assignment.get("assignment_gate"),
            "assignment_gate_reasons": assignment.get("assignment_gate_reasons") or [],
            "assignment_data_confidence": assignment.get("data_confidence"),
            "deliverable_status": assignment.get("deliverable_status"),
            "deliverable": assignment.get("deliverable"),
            "covered_status": assignment.get("covered_status"),
            "assignment_capital_status": assignment.get("assignment_capital_status"),
            "max_profit_is_unlimited": payoff.get("max_profit") is None and strategy == "long_call",
            "max_loss_is_unlimited": payoff.get("max_loss") is None and strategy == "short_call",
            "payoff_at_current_underlying_per_contract": payoff.get("payoff_at_underlying_total"),
            "probability_of_touch_strike": probability.get("probability_of_touch_strike") if probability else None,
            "probability_of_finishing_itm": probability.get("probability_of_finishing_itm") if probability else None,
            "probability_of_profit_at_expiry": probability.get("probability_of_profit_at_expiry") if probability else None,
            "probability_of_max_profit_at_expiry": (
                probability.get("probability_of_max_profit_at_expiry") if probability else None
            ),
            "probability_calibrated": False if probability else None,
            "probability_model": probability.get("probability_interpretation") if probability else None,
            "expected_value_per_contract": expected_value,
            "expected_value_contractual_per_contract": contractual_expected_value,
            "expected_value_with_overlays_per_contract": None,
            "expected_value_before_overlays_per_contract": (
                probability.get("expected_value_before_overlays_per_contract") if probability else None
            ),
            "expected_value_overlay_per_contract": (
                probability.get("expected_value_overlay_per_contract") if probability else None
            ),
            "implied_rnd_comparison": (
                probability.get("implied_rnd_comparison") if probability else None
            ),
            "expected_return_on_max_loss": risk_adjusted_ev,
            "risk_adjusted_expected_value": risk_adjusted_ev,
            "iv": iv,
            "volatility_source": volatility_source,
            "volatility_input_basis": volatility_input_basis,
            "volatility_unit_status": iv_unit_status,
            "probability_unavailable_reason": (
                "contract IV percent and decimal fields disagree"
                if iv_unit_status == "conflict" else None
            ),
            "bid": bid,
            "ask": ask,
            "mark_price": mark,
            "last_price": last,
            "delta": greeks.get("delta"),
            "gamma": greeks.get("gamma"),
            "theta": greeks.get("theta"),
            "vega": greeks.get("vega"),
            "volume": volume,
            "open_interest": open_interest,
            "spread_pct": spread_pct,
            "contract_identity": {
                **{
                    key: contract.get(key)
                    for key in (
                        "conId", "con_id", "localSymbol", "local_symbol",
                        "tradingClass", "trading_class",
                    )
                    if contract.get(key) is not None
                },
                "right": str(
                    contract.get("right")
                    or ("C" if option_type == "call" else "P")
                ).upper(),
                "strike": strike,
                "expiration": expiration,
                "multiplier": multiplier,
                "currency": contract.get("currency"),
            },
            "execution_gate": execution_gate,
            "execution_blockers": execution_reasons,
            "execution_review_reasons": list(dict.fromkeys(execution_review_reasons)),
            "quote_quality": quote_quality,
            "risk_gate": (
                "unlimited_loss" if strategy == "short_call"
                else "cash_secured_assignment_required" if strategy == "short_put"
                else "defined_risk"
            ),
            "model_assumptions": {
                "volatility_source": volatility_source,
                "volatility_input_basis": volatility_input_basis,
                "volatility_unit_status": iv_unit_status,
                "direction_bias": direction_bias,
                "direction_strength": direction_strength,
                "valuation_scope": "contractual",
                "probabilities_calibrated": False,
                "touch_is_path_probability": True,
                "price_basis_valid_for_model": model_price_valid,
                "direction_used_for_contractual_ev": False,
            },
        }

    @staticmethod
    def _assess_assignment_context(
        *,
        contract: Mapping[str, Any],
        strategy: str,
        stock_price: float,
        strike_price: float,
        premium: float,
        days_to_expiration: int,
        multiplier: int,
        account_context: Optional[Mapping[str, Any]],
        risk_free_rate: Optional[float] = None,
        corresponding_put_price: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Assess short-leg assignment and early-exercise readiness.

        The chain comparator has no account or corporate-action entitlement by
        default.  It therefore keeps the model row for diagnostics but does
        not silently treat a naked short call or an unverified cash-secured
        short put as executable.  Contract-level fields override the optional
        account context so a persisted IBKR contract snapshot remains the
        source of truth for deliverable and ex-dividend data.
        """
        if not str(strategy).startswith("short"):
            return {
                "assignment_gate": "not_applicable",
                "assignment_gate_reasons": [],
                "assignment_risk": None,
                "assignment_risk_level": "not_applicable",
                "assignment_risk_score": None,
                "assignment_penalty": 0.0,
                "data_confidence": "not_applicable",
                "deliverable_status": "not_applicable",
                "deliverable": None,
                "covered_status": "not_applicable",
                "assignment_capital_status": "not_applicable",
                "execution_blockers": [],
                "execution_review_reasons": [],
            }

        nested = contract.get("assignment_context")
        nested = nested if isinstance(nested, Mapping) else {}
        identity = contract.get("contract_identity")
        identity = identity if isinstance(identity, Mapping) else {}
        account = account_context if isinstance(account_context, Mapping) else {}

        def first_value(*keys: str) -> Any:
            for source in (contract, identity, nested, account):
                for key in keys:
                    value = source.get(key) if isinstance(source, Mapping) else None
                    if value is not None and not (
                        isinstance(value, str) and not value.strip()
                    ):
                        return value
            return None

        option_style = str(first_value("option_style", "optionStyle", "style") or "american").strip().lower()
        underlying_type = str(
            first_value("underlying_type", "underlyingType", "asset_type", "security_type")
            or "equity"
        ).strip().lower()
        ex_dividend_date = first_value("ex_dividend_date", "exDividendDate")
        valuation_date = first_value("valuation_date", "valuationDate", "observed_date")
        deliverable = first_value(
            "deliverable", "deliverables", "underlying_deliverable", "deliverable_description",
            "underlying_shares_per_contract", "underlyingSharesPerContract",
        )
        deliverable_source_status = first_value(
            "underlying_shares_per_contract_status", "underlyingSharesPerContractStatus",
            "deliverable_status", "deliverableStatus",
        )
        adjusted_value = first_value("is_adjusted", "isAdjusted", "adjusted", "adjusted_contract")
        adjusted = OptionCandidateComparator._coerce_bool(adjusted_value)
        if deliverable_source_status is not None and str(deliverable_source_status).strip().lower() in {
            "missing", "invalid", "conflict", "unavailable", "unknown"
        }:
            deliverable_status = "missing_for_adjusted" if adjusted is True else "unknown"
        elif deliverable_source_status is not None and str(deliverable_source_status).strip().lower() == "valid":
            deliverable_status = "present"
        elif adjusted is True and deliverable is None:
            deliverable_status = "missing_for_adjusted"
        elif deliverable is not None:
            deliverable_status = "present"
        elif adjusted is False:
            deliverable_status = "standard_declared"
        else:
            deliverable_status = "unknown"

        dividend_amount = OptionCandidateComparator._optional_float(
            first_value("dividend_amount", "next_dividend_amount", "ex_dividend_amount")
        )
        corr_put = (
            corresponding_put_price
            if corresponding_put_price is not None
            else OptionCandidateComparator._optional_float(
                first_value("corresponding_put_price", "put_mid_price")
            )
        )
        rfr_assign = (
            risk_free_rate
            if risk_free_rate is not None
            else OptionCandidateComparator._optional_float(first_value("risk_free_rate"))
        )
        risk = ShortOptionAnalyzer().assess_assignment_risk(
            stock_price=stock_price,
            strike_price=strike_price,
            premium=premium,
            days_to_expiration=max(0, int(days_to_expiration or 0)),
            option_type="call" if strategy == "short_call" else "put",
            option_style=option_style,
            underlying_type=underlying_type,
            ex_dividend_date=str(ex_dividend_date) if ex_dividend_date is not None else None,
            valuation_date=str(valuation_date) if valuation_date is not None else None,
            dividend_amount=dividend_amount,
            corresponding_put_price=corr_put,
            risk_free_rate=rfr_assign if rfr_assign is not None else 0.045,
        )
        risk_level = str(risk.get("assignment_risk_level") or risk.get("level") or "unknown")
        risk_score = OptionCandidateComparator._optional_float(risk.get("assignment_risk_score"))
        penalty = OptionCandidateComparator._optional_float(risk.get("assignment_penalty")) or 0.0
        blockers: List[str] = []
        reviews: List[str] = []
        gate_reasons: List[str] = []

        if deliverable_status == "missing_for_adjusted":
            blockers.append("adjusted_contract_deliverable_unavailable")
            gate_reasons.append("adjusted contract has no verified deliverable")
        elif deliverable_status == "unknown":
            reviews.append("standard_or_adjusted_deliverable_status_unknown")
            gate_reasons.append("contract deliverable status is not present in the snapshot")

        covered_status = "not_applicable"
        capital_status = "not_applicable"
        if strategy == "short_call":
            covered_value = OptionCandidateComparator._coerce_bool(
                first_value("covered_position", "covered", "covered_call", "shares_covered")
            )
            shares = OptionCandidateComparator._optional_float(
                first_value("shares_available", "available_shares", "underlying_shares")
            )
            margin_authorized = OptionCandidateComparator._coerce_bool(
                first_value("margin_authorized", "naked_call_authorized", "account_margin_authorized")
            )
            if underlying_type in {"index", "cash_settled_index"}:
                if margin_authorized is True:
                    covered_status = "margin_authorized"
                elif margin_authorized is False:
                    covered_status = "margin_not_authorized"
                    blockers.append("short_call_margin_authorization_false")
                    gate_reasons.append("cash-settled short call margin authorization is false")
                else:
                    covered_status = "margin_authorization_unknown"
                    reviews.append("short_call_margin_authorization_unknown")
                    gate_reasons.append("cash-settled short call margin authorization is unknown")
            elif covered_value is True or (shares is not None and shares >= multiplier):
                covered_status = "covered_authorized"
            elif covered_value is False or (shares is not None and shares < multiplier):
                covered_status = "uncovered"
                blockers.append("naked_short_call_not_authorized")
                gate_reasons.append("short call is not covered by enough underlying shares")
            else:
                covered_status = "coverage_unknown"
                reviews.append("short_call_coverage_unknown")
                gate_reasons.append("short call covered-share status is unknown")
        elif strategy == "short_put":
            capital_needed = strike_price * multiplier
            cash_secured = OptionCandidateComparator._coerce_bool(
                first_value("cash_secured", "cash_secured_put", "assignment_cash_secured")
            )
            capital_available = OptionCandidateComparator._optional_float(
                first_value(
                    "assignment_capital_available",
                    "cash_available_for_assignment",
                    "available_cash",
                )
            )
            if cash_secured is True or (capital_available is not None and capital_available >= capital_needed):
                capital_status = "authorized"
            elif cash_secured is False or (capital_available is not None and capital_available < capital_needed):
                capital_status = "insufficient"
                blockers.append("short_put_assignment_capital_insufficient")
                gate_reasons.append(
                    f"short put requires approximately ${capital_needed:.2f} assignment capital"
                )
            else:
                capital_status = "unknown"
                reviews.append("short_put_assignment_capital_unknown")
                gate_reasons.append(
                    f"short put assignment capital (approximately ${capital_needed:.2f}) is unknown"
                )

        if risk_level.lower() == "high":
            blockers.append("assignment_or_early_exercise_risk_high")
            gate_reasons.append("assignment or early-exercise risk is high")
        elif risk_level.lower() == "medium":
            reviews.append("assignment_or_early_exercise_risk_medium")
            gate_reasons.append("assignment or early-exercise risk is medium")
        if str(risk.get("data_confidence") or "").lower() not in {"high", "not_applicable"}:
            reviews.append("assignment_risk_data_incomplete")
            gate_reasons.extend(str(item) for item in (risk.get("warnings") or []))

        if blockers:
            assignment_gate = "blocked"
        elif reviews:
            assignment_gate = "review_required"
        else:
            assignment_gate = "pass"
        return {
            "assignment_gate": assignment_gate,
            "assignment_gate_reasons": list(dict.fromkeys(gate_reasons)),
            "assignment_risk": risk,
            "assignment_risk_level": risk_level,
            "assignment_risk_score": risk_score,
            "assignment_penalty": penalty,
            "data_confidence": risk.get("data_confidence"),
            "deliverable_status": deliverable_status,
            "deliverable": deliverable,
            "covered_status": covered_status,
            "assignment_capital_status": capital_status,
            "execution_blockers": list(dict.fromkeys(blockers)),
            "execution_review_reasons": list(dict.fromkeys(reviews)),
        }

    @staticmethod
    def _coerce_bool(value: Any) -> Optional[bool]:
        if value is None:
            return None
        if isinstance(value, bool):
            return value
        text = str(value).strip().lower()
        if text in {"true", "1", "yes", "y", "covered", "authorized"}:
            return True
        if text in {"false", "0", "no", "n", "uncovered", "unauthorized"}:
            return False
        return None

    @staticmethod
    def _summary_candidate(candidate: Optional[Mapping[str, Any]]) -> Optional[Dict[str, Any]]:
        if not candidate:
            return None
        keys = (
            "strategy", "option_type", "expiration", "calendar_days", "trading_days", "strike",
            "contract_multiplier",
            "underlying_price", "intrinsic_value", "reference_price", "reference_price_source",
            "entry_premium_per_share", "entry_price_source", "entry_cost_per_contract",
            "credit_per_contract", "breakeven", "max_profit_per_contract", "max_loss_per_contract",
            "assignment_capital_per_contract", "max_profit_is_unlimited", "max_loss_is_unlimited",
            "probability_of_touch_strike", "probability_of_finishing_itm", "probability_of_profit_at_expiry",
            "probability_of_max_profit_at_expiry", "probability_calibrated",
            "expected_value_per_contract", "expected_value_contractual_per_contract",
            "expected_value_before_overlays_per_contract", "expected_value_overlay_per_contract",
            "expected_return_on_max_loss", "risk_adjusted_expected_value", "probability_model",
            "volatility_input_basis", "volatility_unit_status", "probability_unavailable_reason",
            "entry_price_raw_below_intrinsic", "bid_below_intrinsic", "ask_below_intrinsic",
            "reference_price_raw_below_intrinsic", "entry_price_below_intrinsic",
            "reference_price_below_intrinsic",
            "price_validation_status", "price_validation_reason",
            "assignment_risk", "assignment_risk_level", "assignment_risk_score", "assignment_penalty",
            "assignment_adjustment_factor", "assignment_adjusted_expected_value_per_contract",
            "assignment_gate", "assignment_gate_reasons", "assignment_data_confidence",
            "deliverable_status", "deliverable", "covered_status", "assignment_capital_status",
            "iv", "volatility_source", "delta", "gamma", "theta", "vega", "spread_pct",
            "volume", "open_interest", "execution_gate", "contract_identity",
            "execution_blockers", "execution_review_reasons", "quote_quality", "risk_gate",
            "model_assumptions",
            "joint_metrics",
        )
        return {key: candidate.get(key) for key in keys}

    @staticmethod
    def _ranking_key(candidate: Mapping[str, Any]) -> tuple:
        ratio = candidate.get("risk_adjusted_expected_value")
        probability = candidate.get("probability_of_profit_at_expiry")
        return (
            float(ratio) if ratio is not None else -math.inf,
            float(probability) if probability is not None else -math.inf,
            float(candidate.get("expected_value_contractual_per_contract") or -math.inf),
        )

    @staticmethod
    def _records(value: Any) -> List[Mapping[str, Any]]:
        if value is None:
            return []
        if hasattr(value, "to_dict"):
            try:
                records = value.to_dict("records")
            except TypeError:
                try:
                    records = value.to_dict()
                except Exception:
                    records = []
        else:
            records = value
        if isinstance(records, Mapping):
            records = [records]
        return [row for row in records or [] if isinstance(row, Mapping)]

    @staticmethod
    def _optional_float(value: Any) -> Optional[float]:
        if value is None:
            return None
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        return number if math.isfinite(number) else None

    @classmethod
    def _positive_float(cls, value: Any) -> Optional[float]:
        number = cls._optional_float(value)
        return number if number is not None and number > 0 else None

    @classmethod
    def _nonnegative_float(cls, value: Any) -> Optional[float]:
        number = cls._optional_float(value)
        return number if number is not None and number >= 0 else None

    @staticmethod
    def _integer(value: Any, default: int = 0) -> int:
        try:
            number = float(value)
            return int(number) if math.isfinite(number) else default
        except (TypeError, ValueError):
            return default

    @classmethod
    def _resolve_contract_volatility(
        cls,
        contract: Mapping[str, Any],
    ) -> tuple[Optional[float], str, Optional[str]]:
        """Resolve option IV from explicit units; reject conflicting aliases.

        The normalized option-chain schema stores ``impliedVolatility`` and
        ``implied_volatility_percent`` as percentage points (30 means 30%),
        and ``implied_volatility_decimal`` as a ratio (0.30 means 30%).
        Never infer units from the magnitude of a canonical field.
        """
        decimal_value = cls._positive_float(contract.get("implied_volatility_decimal"))
        if decimal_value is not None and not 0.01 <= decimal_value <= 5.0:
            decimal_value = None

        percent_values: list[tuple[str, float]] = []
        for key in ("implied_volatility_percent", "impliedVolatility", "implied_volatility"):
            value = cls._positive_float(contract.get(key))
            if value is not None:
                percent_values.append((key, value))

        percent_decimal = None
        percent_basis = None
        if percent_values:
            reference_key, reference_percent = percent_values[0]
            if not 1.0 <= reference_percent <= 500.0:
                return None, "invalid", reference_key
            for key, value in percent_values[1:]:
                if not math.isclose(value, reference_percent, rel_tol=1e-4, abs_tol=0.01):
                    return None, "conflict", f"conflicting_percent_fields:{reference_key},{key}"
            percent_decimal = reference_percent / 100.0
            percent_basis = reference_key

        if decimal_value is not None and percent_decimal is not None:
            if not math.isclose(decimal_value, percent_decimal, rel_tol=1e-4, abs_tol=1e-4):
                return None, "conflict", "percent_decimal_mismatch"
            return decimal_value, "consistent", "percent_and_decimal_fields"
        if decimal_value is not None:
            return decimal_value, "explicit_decimal", "implied_volatility_decimal"
        if percent_decimal is not None:
            if not 0.01 <= percent_decimal <= 5.0:
                return None, "invalid", percent_basis
            return percent_decimal, "explicit_percent", percent_basis

        return None, "unavailable", None

    @classmethod
    def _normalize_volatility(cls, value: Any, *, unit: str = "decimal") -> Optional[float]:
        number = cls._positive_float(value)
        if number is None:
            return None
        normalized_unit = str(unit or "").strip().lower()
        if normalized_unit in {"percent", "percentage", "%"}:
            number /= 100.0
        elif normalized_unit not in {"decimal", "ratio"}:
            return None
        return number if 0.01 <= number <= 5.0 else None
