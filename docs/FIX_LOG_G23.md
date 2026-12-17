# G-23 product-layer prerequisites (specification only)

G-23 is documentation-only. No product code, test behavior, strategy threshold, ranking, or report renderer was changed.

## Ranking-score display policy

- `ranking_score` is a heuristic diagnostic used only within its declared strategy/ticker/expiration ranking context. It is not EV, confidence, probability of profit, a win rate, or an empirical performance measure.
- Display the score only when required ranking inputs are present. When input fallbacks are used, display the score as diagnostic-only with the missing-input explanation. When the score is unavailable, show `未提供`; never manufacture a public fallback score.
- Do not compare scores across strategies, tickers, or expirations as if their scales were calibrated or directly comparable. Use each strategy's own candidate ordering and show EV/payoff/risk fields separately.
- Existing implementation references: G-08 rules in [FIX_LOG_G08.md](FIX_LOG_G08.md) and missing-input display in [FIX_LOG_WP0.md](FIX_LOG_WP0.md), A-1.15 and RA-04.

## Probability and confidence wording

- Model POP, touch probability, scenario EV, heuristic confidence, and diagnostic rank scores must be labelled as uncalibrated model/scenario estimates. They are not historical win rates or guaranteed outcomes.
- Empirical/calibrated wording requires same-contract outcome labels with costs, non-overlapping samples, out-of-sample validation, and the documented purged/embargo checks. With inadequate evidence, display calibration as unavailable or not calibrated.
- Book rules, Delta, IV Rank, model scores, and source citations cannot independently raise empirical confidence.

## A-1.8 record

- A-1.8 changed Module 22 and cross-ticker ranking to use executable-side premium and explicit Greek ratios, with Theta on a daily basis and volatility comparison based on contract IV versus recent HV, falling back to IV Rank when appropriate.
- The score remains a heuristic. It is not out-of-sample calibrated and is for within-strategy ranking only. Missing comparison basis stays unavailable. The accepted evidence and known limitations are recorded in `FIX_LOG_WP0.md` under A-1.8 and RA-04.

## A-1.10 record

- A-1.10 removed the unavailable PoP component from Module 29 short-strategy scoring. Delta remains a diagnostic proxy, and `pop_pct` remains empty. Remaining components are mapped to the existing score range before the early-exercise risk penalty is applied once.
- Module 29's short score does not include PoP and cannot be described as a win rate. The accepted evidence and known limitations are recorded in `FIX_LOG_WP0.md` under A-1.10 and RA-04.

## Per-direction best-strike decision

- The product question of which candidate should be the named “best value” strike for each of long call, long put, short call, and short put remains pending Alex's product decision.
- Until that decision is recorded, keep per-strategy candidates and diagnostic rankings separate. Do not infer a universal Delta target, promote ATM by default, or claim a globally best strike from a heuristic score.
- This is a product-layer prerequisite only. No ranking or display implementation was added in G-23.
