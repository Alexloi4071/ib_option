"""Static book-derived rule metadata for option-analysis decisions.

The runtime consumes these compact rule records instead of reading the
local book corpus during analysis.  Source attribution is explanatory
metadata; it is not market evidence and must not raise confidence by itself.
"""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any, Dict, List, Optional


RULE_METADATA_VERSION = "book_rule_metadata_v4"

_UNVERIFIED_NATENBERG = "Option Volatility and Pricing - Sheldon Natenberg"
SOURCE_ATTRIBUTION_WARNINGS = {
    _UNVERIFIED_NATENBERG: (
        "本地標為 Natenberg 的 PDF 第 2 頁及文字實為 Jay Kaeppel 的 "
        "The Option Trader’s Guide to Probability, Volatility, and Timing；"
        "不能據此宣稱已覆讀或轉移 Natenberg 原書，相關規則歸屬待重新核實。"
    ),
}

# The corpus is intentionally represented as a coverage register.  A source
# being listed here does not mean every chapter is implemented; the status and
# missing_work fields are emitted into every report for auditability.
BOOK_COVERAGE: List[Dict[str, Any]] = [
    {
        "book": "Options, Futures, and Other Derivatives - John Hull",
        "status": "partial",
        "implemented": ["Black-Scholes", "Greeks", "American/binomial pricing", "parity"],
        "rule_ids": ["OPT_PRICING_001", "OPT_QUOTE_001", "OPT_EARLY_EXERCISE_001"],
        "runtime_modules": ["module15_black_scholes", "module16_greeks", "american_option_pricer", "module19_put_call_parity"],
        "missing_work": ["surface calibration", "portfolio VaR/ES", "stress propagation", "early-exercise lifecycle propagation"],
        "validation_status": "unit_tested_partial",
    },
    {
        "book": "Option Volatility and Pricing - Sheldon Natenberg",
        "status": "external_blocked",
        "source_text_status": "local_pdf_and_text_title_author_mismatch",
        "actual_local_title": "The Option Trader's Guide to Probability, Volatility, and Timing - Jay Kaeppel",
        "source_attribution_warning": SOURCE_ATTRIBUTION_WARNINGS[_UNVERIFIED_NATENBERG],
        "implemented": ["IV/HV comparison", "smile/skew", "event crush context", "execution gates"],
        "rule_ids": ["OPT_VOL_001", "OPT_VOL_002", "OPT_EVENT_001", "OPT_SURFACE_001", "OPT_QUOTE_001"],
        "runtime_modules": ["module23_dynamic_iv_threshold", "module25_volatility_smile", "module41_volatility_surface", "module47_event_vol_crush", "strategy_recommendation"],
        "missing_work": ["verify correct source and rule attribution", "calibrated probability/slippage model", "complete surface/term-structure acceptance"],
        "validation_status": "source_attribution_unverified",
    },
    {
        "book": "Options as a Strategic Investment - Lawrence G. McMillan",
        "status": "partial",
        "source_text_status": "pdf_present_text_extraction_unavailable",
        "review_scope": "static rules and other readable sources only; PDF not page-reviewed",
        "implemented": ["covered call", "short put assignment logic", "verticals", "iron condor"],
        "rule_ids": ["OPT_STRAT_001", "OPT_STRAT_002", "OPT_STRAT_003", "OPT_STRAT_004", "OPT_STRAT_005", "OPT_EARLY_EXERCISE_001"],
        "runtime_modules": ["strategy_recommendation", "module22_optimal_strike", "module27_multi_expiry_comparison", "module32_complex_strategies"],
        "missing_work": ["roll/repair automation", "LEAPS lifecycle", "post-entry adjustment acceptance"],
        "validation_status": "unit_tested_partial",
    },
    {
        "book": "Positional Option Trading - Euan Sinclair",
        "status": "partial",
        "implemented": ["expected value", "strike/expiry selection", "execution quality gates"],
        "rule_ids": ["OPT_EXEC_001"],
        "runtime_modules": ["expected_value_engine", "module22_optimal_strike", "entry_exit_timing", "module34_volume_profile", "module36_liquidity"],
        "missing_work": ["empirical edge decomposition", "position sizing/Kelly acceptance", "multi-session outcome evidence"],
        "validation_status": "diagnostic_only",
    },
    {
        "book": "Trading Options Greeks - Dan Passarelli",
        "status": "partial",
        "implemented": ["delta/gamma/theta/vega", "Greek reliability metadata", "execution gates"],
        "rule_ids": ["OPT_VOL_001", "OPT_EXEC_001"],
        "runtime_modules": ["module16_greeks", "module22_optimal_strike", "portfolio_risk_evaluator"],
        "missing_work": ["portfolio Greek stress/path risk", "validated Greek-based sizing"],
        "validation_status": "unit_tested_partial",
    },
    {
        "book": "Volatility Trading - Euan Sinclair",
        "status": "partial",
        "implemented": ["HV/IV relationship", "forecast overlay", "event and term context"],
        "rule_ids": ["OPT_EVENT_001", "OPT_SURFACE_001"],
        "runtime_modules": ["module18_historical_volatility", "module42_volatility_forecast", "module47_event_vol_crush", "expected_value_engine"],
        "missing_work": ["validated VRP/carry", "VIX linkage", "forecast calibration"],
        "validation_status": "heuristic_unvalidated",
    },
    {
        "book": "Python for Finance - Yves Hilpisch",
        "status": "partial",
        "implemented": ["vectorized indicators", "deterministic pricing modules", "snapshot persistence"],
        "rule_ids": ["OPT_NUMERIC_001"],
        "runtime_modules": ["module24_technical_direction", "american_option_pricer", "option_snapshot_store"],
        "missing_work": ["Monte Carlo scenario engine", "batch benchmark suite", "numerical performance acceptance"],
        "validation_status": "engineering_partial",
    },
    {
        "book": "Advances in Financial Machine Learning - Marcos Lopez de Prado",
        "status": "external_blocked",
        "implemented": ["feature store", "meta-labeling schema", "purged-CV/calibration modules"],
        "rule_ids": ["ML_VALIDATION_001"],
        "runtime_modules": ["module63_feature_store", "module64_meta_labeler", "module65_purged_cv_backtester", "module66_probability_calibration"],
        "missing_work": ["reviewed non-overlapping labels", "accepted multi-session outcomes", "validation-gate approval"],
        "validation_status": "blocked_0_labeled_records",
    },
    {
        "book": "Option Pricing: A Simplified Approach",
        "status": "partial",
        "implemented": ["binomial/American exercise intuition", "replication/parity checks"],
        "rule_ids": ["OPT_PRICING_001", "OPT_EARLY_EXERCISE_001"],
        "runtime_modules": ["american_option_pricer", "module19_put_call_parity", "module32_complex_strategies"],
        "missing_work": ["full explanation propagation into strike/ranking reports", "early-exercise acceptance tests by strategy"],
        "validation_status": "unit_tested_partial",
    },
]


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
    "OPT_PRICING_001": {
        "rule_id": "OPT_PRICING_001",
        "concept_id": "no-arbitrage-pricing-and-greek-consistency",
        "title": "Pricing and Greeks must use a consistent contract basis",
        "summary": (
            "Option value, Greeks, parity, and payoff comparisons must share the same "
            "spot, rate, dividend, volatility, multiplier, and time basis; a theoretical "
            "price is not an executable quote. Use the contract's reported multiplier; "
            "nonstandard deliverables require explicit normalization before standard-share payoff math."
        ),
        "source_books": [
            "Options, Futures, and Other Derivatives - John Hull",
            "Option Pricing: A Simplified Approach",
        ],
        "applies_to_strategies": ["All priced option structures"],
        "applies_to_modules": [
            "module15_black_scholes",
            "module16_greeks",
            "american_option_pricer",
            "module19_put_call_parity",
        ],
        "ibkr_inputs": ["underlying_price", "strike", "expiry", "rate", "dividend", "multiplier", "deliverable"],
        "confidence_effect": "none_source_only",
    },
    "OPT_QUOTE_001": {
        "rule_id": "OPT_QUOTE_001",
        "concept_id": "american-option-intrinsic-lower-bound-and-quote-synchronization",
        "title": "Sub-intrinsic option quotes cannot support trade probabilities",
        "summary": (
            "For standard American-style equity options, a bid, ask, mark, or last below "
            "current intrinsic value is an invalid model price basis. Retain it for diagnosis, "
            "but withhold POP, touch probability, EV, and ranking until contract identity and "
            "underlying/option observations are reconciled."
        ),
        "source_books": [
            "Options, Futures, and Other Derivatives - John Hull",
            "Option Volatility and Pricing - Sheldon Natenberg",
        ],
        "external_references": [
            {
                "organization": "Options Industry Council",
                "title": "Options Assignment",
                "url": "https://www.optionseducation.org/referencelibrary/faq/options-assignment",
            },
            {
                "organization": "Options Industry Council",
                "title": "Options Exercise",
                "url": "https://www.optionseducation.org/referencelibrary/faq/options-exercise",
            },
        ],
        "applies_to_strategies": ["Long Call", "Long Put", "Short Call", "Short Put"],
        "applies_to_modules": ["option_candidate_comparator", "ibkr_quote_quality", "report_generator"],
        "ibkr_inputs": ["underlying_price", "strike", "bid", "ask", "mark", "last", "quote_observed_at", "contract_identity"],
        "confidence_effect": "none_source_only",
    },
    "OPT_EARLY_EXERCISE_001": {
        "rule_id": "OPT_EARLY_EXERCISE_001",
        "concept_id": "american-early-exercise-boundary",
        "title": "American exercise and assignment risk must be surfaced",
        "summary": (
            "Early exercise and assignment can dominate a near-the-money short option "
            "around dividends or expiry; American exercise value and assignment risk must "
            "remain visible in structure comparison."
        ),
        "source_books": [
            "Options, Futures, and Other Derivatives - John Hull",
            "Option Pricing: A Simplified Approach",
            "Options as a Strategic Investment - Lawrence G. McMillan",
        ],
        "applies_to_strategies": ["Short Call", "Short Put", "Covered Call", "Vertical spreads"],
        "applies_to_modules": [
            "american_option_pricer",
            "module22_optimal_strike",
            "module32_complex_strategies",
        ],
        "ibkr_inputs": ["ex_dividend_date", "days_to_expiration", "strike", "delta", "short_position"],
        "confidence_effect": "none_source_only",
    },
    "OPT_NUMERIC_001": {
        "rule_id": "OPT_NUMERIC_001",
        "concept_id": "reproducible-vectorized-calculation",
        "title": "Numerical analysis must be reproducible and unit-consistent",
        "summary": (
            "Vectorized indicators, deterministic pricing, explicit units, and persisted "
            "provenance keep a repeated analysis comparable across providers and sessions."
        ),
        "source_books": ["Python for Finance - Yves Hilpisch"],
        "external_references": [
            {
                "organization": "Interactive Brokers",
                "title": "TWS API: Requesting Market Data",
                "url": "https://www.interactivebrokers.com/docs/tws-api/doc/quick-start/requesting-market-data",
                "accessed_date": "2026-11-04",
            },
            {
                "organization": "Interactive Brokers",
                "title": "TWS API: Delayed Market Data",
                "url": "https://www.interactivebrokers.com/docs/tws-api/doc/md/delayed-data",
                "accessed_date": "2026-11-04",
            },
            {
                "organization": "Interactive Brokers",
                "title": "TWS API: Market Data Limitations",
                "url": "https://www.interactivebrokers.com/docs/tws-api/doc/md/market-data-limitations",
                "accessed_date": "2026-11-04",
            },
        ],
        "applies_to_strategies": ["All"],
        "applies_to_modules": [
            "module18_historical_volatility",
            "module24_technical_direction",
            "american_option_pricer",
            "option_snapshot_store",
        ],
        "ibkr_inputs": ["ohlcv", "quote_timestamp", "market_data_type", "source", "unit_metadata"],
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
    "Long Call": ["OPT_PRICING_001", "OPT_VOL_001", "OPT_EVENT_001", "OPT_SURFACE_001", "OPT_EXEC_001", "OPT_QUOTE_001"],
    "Long Put": ["OPT_PRICING_001", "OPT_VOL_001", "OPT_EVENT_001", "OPT_SURFACE_001", "OPT_EXEC_001", "OPT_QUOTE_001"],
    "Long Straddle": ["OPT_PRICING_001", "OPT_VOL_001", "OPT_EVENT_001", "OPT_EXEC_001"],
    "Bull Call Spread": ["OPT_PRICING_001", "OPT_STRAT_003", "OPT_SURFACE_001", "OPT_EXEC_001"],
    "Bull Put Spread": ["OPT_PRICING_001", "OPT_VOL_002", "OPT_STRAT_001", "OPT_STRAT_003", "OPT_EVENT_001", "OPT_EXEC_001"],
    "Short Put": ["OPT_VOL_002", "OPT_STRAT_001", "OPT_EARLY_EXERCISE_001", "OPT_EXEC_001", "OPT_QUOTE_001"],
    "Short Call": ["OPT_VOL_002", "OPT_EARLY_EXERCISE_001", "OPT_EXEC_001", "OPT_QUOTE_001"],
    "Bear Call Spread": ["OPT_VOL_002", "OPT_STRAT_003", "OPT_EARLY_EXERCISE_001", "OPT_EXEC_001", "OPT_QUOTE_001"],
    "Iron Condor": ["OPT_PRICING_001", "OPT_VOL_002", "OPT_STRAT_004", "OPT_SURFACE_001", "OPT_EXEC_001"],
    "Butterfly Spread": ["OPT_PRICING_001", "OPT_STRAT_004", "OPT_EXEC_001"],
    "Calendar Spread": ["OPT_PRICING_001", "OPT_STRAT_005", "OPT_EXEC_001"],
    "Covered Call": ["OPT_STRAT_002", "OPT_EARLY_EXERCISE_001", "OPT_EXEC_001"],
    "Observe / Wait": ["OPT_EXEC_001", "ML_VALIDATION_001"],
}


def get_rule(rule_id: str) -> Optional[Dict[str, Any]]:
    rule = BOOK_RULES.get(str(rule_id or ""))
    if not rule:
        return None
    result = deepcopy(rule)
    warnings = [SOURCE_ATTRIBUTION_WARNINGS[book] for book in result.get('source_books', [])
                if book in SOURCE_ATTRIBUTION_WARNINGS]
    if warnings:
        result['source_attribution_warnings'] = warnings
    return result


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
                "external_references": list(rule.get("external_references") or [])[:2],
                "confidence_effect": rule.get("confidence_effect"),
                "source_attribution_warnings": list(rule.get("source_attribution_warnings") or []),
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
                "OPT_EARLY_EXERCISE_001",
            ],
            "analysis_use": (
                "Maps thesis, assignment tolerance, capped-risk needs, range stability, "
                "and term-structure context to option structures."
            ),
        },
        {
            "category": "Pricing and numerical integrity",
            "rule_ids": ["OPT_PRICING_001", "OPT_NUMERIC_001", "OPT_QUOTE_001"],
            "analysis_use": (
                "Keeps pricing, Greeks, parity, American exercise, units, and persisted "
                "provenance on a consistent contract and numerical basis."
            ),
        },
        {
            "category": "Execution and liquidity governance",
            "rule_ids": ["OPT_EXEC_001", "OPT_QUOTE_001"],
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
    declared_books = [item["book"] for item in BOOK_COVERAGE]
    source_books = sorted(set(source_books).union(declared_books))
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
        "source_books_covered": [book for book in source_books if book not in SOURCE_ATTRIBUTION_WARNINGS],
        "source_books_declared": source_books,
        "source_attribution_warnings": dict(SOURCE_ATTRIBUTION_WARNINGS),
        "book_coverage": deepcopy(BOOK_COVERAGE),
        "book_coverage_summary": {
            "active": sum(1 for item in BOOK_COVERAGE if item.get("status") == "active"),
            "partial": sum(1 for item in BOOK_COVERAGE if item.get("status") == "partial"),
            "external_blocked": sum(1 for item in BOOK_COVERAGE if item.get("status") == "external_blocked"),
            "not_implemented": sum(1 for item in BOOK_COVERAGE if item.get("status") == "not_implemented"),
            "declared_book_count": len(declared_books),
        },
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
        "declared_book_count": len(BOOK_COVERAGE),
        "book_coverage_status": {
            status: sum(1 for item in BOOK_COVERAGE if item.get("status") == status)
            for status in ("active", "partial", "external_blocked", "not_implemented")
        },
        "note": "Runtime uses static rule metadata; missing book corpus does not block analysis.",
    }
