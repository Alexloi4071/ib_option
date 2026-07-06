"""Static book-derived rule metadata for option-analysis decisions.

The runtime consumes these compact rule records instead of reading the
local book corpus during analysis.  Source attribution is explanatory
metadata; it is not market evidence and must not raise confidence by itself.
"""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any, Dict, List, Optional


RULE_METADATA_VERSION = "book_rule_metadata_v1"


BOOK_RULES: Dict[str, Dict[str, Any]] = {
    "OPT_VOL_001": {
        "rule_id": "OPT_VOL_001",
        "concept_id": "long-premium-cheap-vol-convexity",
        "title": "Long premium needs acceptable implied-volatility cost",
        "summary": (
            "Buying calls or puts is most defensible when the directional thesis is strong "
            "and implied volatility is not already rich versus realized volatility, surface, "
            "or event risk."
        ),
        "source_books": [
            "Option Volatility and Pricing - Sheldon Natenberg",
            "Trading Options Greeks - Dan Passarelli",
        ],
        "applies_to_strategies": ["Long Call", "Long Put", "Long Straddle"],
        "applies_to_modules": ["module22_optimal_strike", "module42_volatility_forecast"],
        "ibkr_inputs": ["option_iv", "delta", "theta", "vega", "bid", "ask", "volume", "open_interest"],
        "confidence_effect": "none_source_only",
    },
    "OPT_VOL_002": {
        "rule_id": "OPT_VOL_002",
        "concept_id": "rich-vol-premium-selling-defined-risk",
        "title": "Rich IV favors premium selling only with controlled risk",
        "summary": (
            "Short-premium structures need enough implied-volatility richness to justify "
            "gap, assignment, and execution risk; defined-risk spreads are preferred when "
            "tail risk is material."
        ),
        "source_books": [
            "Option Volatility and Pricing - Sheldon Natenberg",
            "Options as a Strategic Investment - Lawrence G. McMillan",
        ],
        "applies_to_strategies": ["Bull Put Spread", "Bear Call Spread", "Iron Condor", "Short Put"],
        "applies_to_modules": ["module22_optimal_strike", "module27_multi_expiry_comparison"],
        "ibkr_inputs": ["option_iv", "bid", "ask", "delta", "open_interest", "volume", "model_greeks"],
        "confidence_effect": "none_source_only",
    },
    "OPT_STRAT_001": {
        "rule_id": "OPT_STRAT_001",
        "concept_id": "short-put-accumulation-assignment",
        "title": "Short put is an accumulation and assignment-risk trade",
        "summary": (
            "A short put is suitable only when the account can accept assignment, the strike "
            "is a desired ownership level, and liquidity/borrow/event risks do not invalidate "
            "the premium."
        ),
        "source_books": [
            "Options as a Strategic Investment - Lawrence G. McMillan",
            "Trading Options Greeks - Dan Passarelli",
        ],
        "applies_to_strategies": ["Short Put", "Bull Put Spread"],
        "applies_to_modules": ["strategy_recommendation", "module22_optimal_strike"],
        "ibkr_inputs": ["strike", "premium", "delta", "bid", "ask", "open_interest", "volume"],
        "confidence_effect": "none_source_only",
    },
    "OPT_STRAT_002": {
        "rule_id": "OPT_STRAT_002",
        "concept_id": "covered-call-stock-management",
        "title": "Covered call is stock management with capped upside",
        "summary": (
            "Covered calls monetize time value on owned shares but should use a strike where "
            "assignment of the covered shares is acceptable."
        ),
        "source_books": ["Options as a Strategic Investment - Lawrence G. McMillan"],
        "applies_to_strategies": ["Covered Call"],
        "applies_to_modules": ["strategy_recommendation"],
        "ibkr_inputs": ["shares_owned", "strike", "premium", "delta", "ex_dividend_date"],
        "confidence_effect": "none_source_only",
    },
    "OPT_STRAT_003": {
        "rule_id": "OPT_STRAT_003",
        "concept_id": "vertical-spread-cost-and-risk-control",
        "title": "Vertical spreads trade directional thesis with bounded risk",
        "summary": (
            "Vertical spreads reduce premium outlay or cap short-option tail risk; strike "
            "selection must balance directional edge, width, credit/debit, and fill quality."
        ),
        "source_books": [
            "Options as a Strategic Investment - Lawrence G. McMillan",
            "Option Volatility and Pricing - Sheldon Natenberg",
        ],
        "applies_to_strategies": ["Bull Call Spread", "Bull Put Spread", "Bear Call Spread"],
        "applies_to_modules": ["strategy_recommendation", "module27_multi_expiry_comparison"],
        "ibkr_inputs": ["bid", "ask", "strike_width", "delta", "open_interest", "volume"],
        "confidence_effect": "none_source_only",
    },
    "OPT_STRAT_004": {
        "rule_id": "OPT_STRAT_004",
        "concept_id": "neutral-range-premium-selling",
        "title": "Range trades need rich enough premium and stable boundaries",
        "summary": (
            "Iron-condor style structures require a range thesis, adequate credit, controlled "
            "wing risk, and reliable option liquidity on all legs."
        ),
        "source_books": [
            "Option Volatility and Pricing - Sheldon Natenberg",
            "Options as a Strategic Investment - Lawrence G. McMillan",
        ],
        "applies_to_strategies": ["Iron Condor", "Butterfly Spread"],
        "applies_to_modules": ["strategy_recommendation", "module22_optimal_strike"],
        "ibkr_inputs": ["bid", "ask", "delta", "strike_width", "open_interest", "volume"],
        "confidence_effect": "none_source_only",
    },
    "OPT_STRAT_005": {
        "rule_id": "OPT_STRAT_005",
        "concept_id": "calendar-term-structure-time-vol-spread",
        "title": "Calendar spreads depend on term structure and time decay",
        "summary": (
            "Calendar spreads require term-structure context, near/far IV comparison, and an "
            "underlying path that does not overwhelm the time-spread thesis."
        ),
        "source_books": [
            "Option Volatility and Pricing - Sheldon Natenberg",
            "Volatility Trading - Euan Sinclair",
        ],
        "applies_to_strategies": ["Calendar Spread"],
        "applies_to_modules": ["module27_multi_expiry_comparison", "module42_volatility_forecast"],
        "ibkr_inputs": ["expiry_chain", "option_iv", "theta", "vega", "bid", "ask"],
        "confidence_effect": "none_source_only",
    },
    "OPT_EXEC_001": {
        "rule_id": "OPT_EXEC_001",
        "concept_id": "execution-quality-and-liquidity-filter",
        "title": "Theoretical edge is invalid without executable liquidity",
        "summary": (
            "Wide spreads, thin open interest, poor volume, and short squeeze or borrow risk "
            "can invalidate a structure even when the pricing thesis appears attractive."
        ),
        "source_books": [
            "Positional Option Trading - Euan Sinclair",
            "Trading Options Greeks - Dan Passarelli",
        ],
        "applies_to_strategies": ["Long Call", "Long Put", "Short Put", "Iron Condor", "Covered Call"],
        "applies_to_modules": ["strategy_recommendation", "module22_optimal_strike"],
        "ibkr_inputs": ["bid", "ask", "volume", "open_interest", "short_interest", "borrow_status"],
        "confidence_effect": "none_source_only",
    },
    "OPT_EVENT_001": {
        "rule_id": "OPT_EVENT_001",
        "concept_id": "event-iv-crush-and-expected-move",
        "title": "Event volatility must separate expected move from IV crush",
        "summary": (
            "Pre-event premium needs expected-move context and post-event IV-crush risk; "
            "long premium and short premium react differently to the same catalyst."
        ),
        "source_books": [
            "Option Volatility and Pricing - Sheldon Natenberg",
            "Volatility Trading - Euan Sinclair",
        ],
        "applies_to_strategies": ["Long Call", "Long Put", "Bull Put Spread", "Bear Call Spread"],
        "applies_to_modules": ["module47_event_vol_crush", "module42_volatility_forecast"],
        "ibkr_inputs": ["option_iv", "expiry_chain", "straddle_mid", "bid", "ask"],
        "confidence_effect": "none_source_only",
    },
    "OPT_SURFACE_001": {
        "rule_id": "OPT_SURFACE_001",
        "concept_id": "surface-skew-dislocation",
        "title": "Strike selection should account for smile and skew dislocation",
        "summary": (
            "Relative IV by strike and expiry can reveal expensive or cheap optionality; "
            "strike ranking should not rely on delta alone when surface dislocation is material."
        ),
        "source_books": [
            "Option Volatility and Pricing - Sheldon Natenberg",
            "Volatility Trading - Euan Sinclair",
        ],
        "applies_to_strategies": ["Long Call", "Long Put", "Bull Put Spread", "Bear Call Spread", "Iron Condor"],
        "applies_to_modules": ["module41_volatility_surface", "module22_optimal_strike"],
        "ibkr_inputs": ["option_chain_by_strike", "option_iv", "delta", "bid", "ask"],
        "confidence_effect": "none_source_only",
    },
    "ML_VALIDATION_001": {
        "rule_id": "ML_VALIDATION_001",
        "concept_id": "purged-validation-and-confidence-calibration",
        "title": "Recommendation confidence needs empirical validation",
        "summary": (
            "Historical labels, purged cross-validation, and probability calibration are required "
            "before rule confidence can be treated as an empirical probability."
        ),
        "source_books": ["Advances in Financial Machine Learning - Marcos Lopez de Prado"],
        "applies_to_strategies": ["All"],
        "applies_to_modules": [
            "module63_feature_store",
            "module64_meta_labeler",
            "module65_purged_cv_backtester",
            "module66_probability_calibration",
        ],
        "ibkr_inputs": ["historical_snapshots", "realized_prices", "recommendation_labels"],
        "confidence_effect": "calibration_only_not_source_attribution",
    },
}


STRATEGY_RULE_IDS: Dict[str, List[str]] = {
    "Long Call": ["OPT_VOL_001", "OPT_EVENT_001", "OPT_SURFACE_001", "OPT_EXEC_001"],
    "Long Put": ["OPT_VOL_001", "OPT_EVENT_001", "OPT_SURFACE_001", "OPT_EXEC_001"],
    "Long Straddle": ["OPT_VOL_001", "OPT_EVENT_001", "OPT_EXEC_001"],
    "Bull Call Spread": ["OPT_STRAT_003", "OPT_SURFACE_001", "OPT_EXEC_001"],
    "Bull Put Spread": ["OPT_VOL_002", "OPT_STRAT_001", "OPT_STRAT_003", "OPT_EVENT_001", "OPT_EXEC_001"],
    "Short Put": ["OPT_VOL_002", "OPT_STRAT_001", "OPT_EXEC_001"],
    "Bear Call Spread": ["OPT_VOL_002", "OPT_STRAT_003", "OPT_EVENT_001", "OPT_EXEC_001"],
    "Iron Condor": ["OPT_VOL_002", "OPT_STRAT_004", "OPT_SURFACE_001", "OPT_EXEC_001"],
    "Butterfly Spread": ["OPT_STRAT_004", "OPT_EXEC_001"],
    "Calendar Spread": ["OPT_STRAT_005", "OPT_EXEC_001"],
    "Covered Call": ["OPT_STRAT_002", "OPT_EXEC_001"],
    "Observe / Wait": ["OPT_EXEC_001", "ML_VALIDATION_001"],
}


def get_rule(rule_id: str) -> Optional[Dict[str, Any]]:
    rule = BOOK_RULES.get(str(rule_id or ""))
    return deepcopy(rule) if rule else None


def rules_for_strategy(strategy_name: Any) -> List[Dict[str, Any]]:
    text = str(strategy_name or "")
    matched_ids: List[str] = []
    for label, rule_ids in STRATEGY_RULE_IDS.items():
        if label.lower() in text.lower():
            matched_ids.extend(rule_ids)
            break
    if not matched_ids:
        matched_ids = ["OPT_EXEC_001", "ML_VALIDATION_001"]

    rules = []
    seen = set()
    for rule_id in matched_ids:
        if rule_id in seen:
            continue
        rule = get_rule(rule_id)
        if rule:
            rules.append(rule)
            seen.add(rule_id)
    return rules


def summarize_rule_sources(rules: List[Dict[str, Any]], limit: int = 4) -> List[Dict[str, Any]]:
    summaries = []
    for rule in rules[: max(1, int(limit))]:
        summaries.append(
            {
                "rule_id": rule.get("rule_id"),
                "concept_id": rule.get("concept_id"),
                "title": rule.get("title"),
                "source_books": list(rule.get("source_books") or [])[:3],
                "ibkr_inputs": list(rule.get("ibkr_inputs") or [])[:6],
                "confidence_effect": rule.get("confidence_effect"),
            }
        )
    return summaries


def analysis_rule_context(book_root: str | Path | None = None) -> Dict[str, Any]:
    """Return a compact runtime context for book-derived option rules.

    This is intentionally O(1) static metadata.  Runtime analysis must not read
    local books, PDFs, OCR text, or developer skills to build this context.
    """
    status = registry_status(book_root)
    groups = [
        {
            "category": "Volatility and expected move",
            "rule_ids": ["OPT_VOL_001", "OPT_VOL_002", "OPT_EVENT_001", "OPT_SURFACE_001"],
            "analysis_use": (
                "Checks IV cost, rich-premium suitability, event IV-crush risk, "
                "expected-move context, and skew/surface dislocation."
            ),
        },
        {
            "category": "Strategy structure selection",
            "rule_ids": [
                "OPT_STRAT_001",
                "OPT_STRAT_002",
                "OPT_STRAT_003",
                "OPT_STRAT_004",
                "OPT_STRAT_005",
            ],
            "analysis_use": (
                "Maps thesis, assignment tolerance, capped-risk needs, range stability, "
                "and term-structure context to option structures."
            ),
        },
        {
            "category": "Execution and liquidity governance",
            "rule_ids": ["OPT_EXEC_001"],
            "analysis_use": (
                "Blocks or degrades theoretical trades when quotes, spreads, volume, "
                "open interest, or borrow/squeeze conditions are not executable."
            ),
        },
        {
            "category": "Validation and confidence governance",
            "rule_ids": ["ML_VALIDATION_001"],
            "analysis_use": (
                "Keeps confidence separate from source attribution until labeled outcomes "
                "and calibration support empirical probabilities."
            ),
        },
    ]

    source_books = sorted(
        {
            source_book
            for rule in BOOK_RULES.values()
            for source_book in rule.get("source_books", [])
        }
    )
    active_rule_groups = []
    for group in groups:
        rules = [get_rule(rule_id) for rule_id in group["rule_ids"]]
        rules = [rule for rule in rules if rule]
        active_rule_groups.append(
            {
                "category": group["category"],
                "analysis_use": group["analysis_use"],
                "rules": summarize_rule_sources(rules, limit=len(rules)),
            }
        )

    return {
        **status,
        "runtime_source": "static_rule_metadata",
        "source_books_covered": source_books,
        "active_rule_groups": active_rule_groups,
        "confidence_policy": (
            "Book-derived source attribution is explanatory metadata only; it is not "
            "live market evidence and does not raise recommendation confidence."
        ),
    }


def registry_status(book_root: str | Path | None = None) -> Dict[str, Any]:
    path = Path(book_root) if book_root else None
    return {
        "status": "available",
        "metadata_version": RULE_METADATA_VERSION,
        "runtime_book_access": False,
        "book_corpus_present": bool(path and path.exists()),
        "rule_count": len(BOOK_RULES),
        "strategy_mapping_count": len(STRATEGY_RULE_IDS),
        "note": "Runtime uses static rule metadata; missing book corpus does not block analysis.",
    }
