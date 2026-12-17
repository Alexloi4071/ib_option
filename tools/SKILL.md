# Repository governance

## Current sources of truth

- Follow `docs/README.md` for document authority and `docs/FIX_LOG_WP0.md` for
  the consolidated implementation register.
- Treat dated plans, audits, validation reports, and archived specifications as
  evidence from their stated dates unless a current task record adopts them.
- Follow the relevant `docs/FIX_LOG_Gxx.md` and
  `output/verify/final-fix-v2/G-xx.log` for V2 task scope and acceptance.

## Market-data and recommendation boundaries

- Preserve missing values as unavailable. Do not replace missing inputs with
  numeric sentinels or inferred confidence.
- Keep option contract and quote data sourced from IBKR. Do not use Yahoo or
  another external option chain as a fallback.
- Treat model probabilities and heuristic scores as uncalibrated unless the
  task record contains outcome-based, out-of-sample validation evidence.
- Treat direction as assessment context only. Do not use it as a blocker,
  ranking key, or EV drift input. Label counter-trend candidates visibly.
- Keep open-interest inference restricted to the G-06 liquidity-only policy.

## Gateway and execution safety

- A Gateway run requires exactly one explicitly stated `--paper` or `--live`
  mode. An unstated session means no connection. Do not infer mode from a port.
- Keep analysis and probes read-only. Never submit, modify, cancel, or exercise
  an order as part of this repository work.
- Preserve one-task-at-a-time scope, add the requested regression evidence, and
  record unavailable or partial acceptance results honestly.
