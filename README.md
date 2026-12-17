# Options Trading System

This repository contains a Python options-analysis system with data adapters,
pricing and volatility models, report generation, and a scanner. Web UI use is
deferred and the web entry points are disabled by default under G-13.
Start with the project map in [docs/README.md](docs/README.md).

## Data Policy

The current quote-age limit is 900 seconds. A limit is a validation rule; it
does not make a provider publish data at that cadence. See
[Data Sources and Freshness](docs/DATA_SOURCES_AND_FRESHNESS.md) for source
coverage, freshness fields, and execution gates. Finviz is enabled by default
for fundamentals and screening, with yfinance as the first fallback after a
missing, blocked, or invalid Finviz response.

Open-source GitHub projects are client libraries, not market-data feeds. All
US listed option expirations, contracts, quotes, IV, Greeks, volume, and open
interest in this system must come from the existing IBKR API connection and
its market-data entitlements. Free sources can support historical bars and
some fundamentals, but they are never used as an option-data fallback.

## Project Layout

| Path | Responsibility |
| --- | --- |
| `calculation_layer/` | Option pricing, Greeks, volatility, strategy evaluation, ranking, validation, and risk modules |
| `config/` | Runtime settings, source priorities, constants, and strategy profiles |
| `controllers/` | Application and analysis orchestration |
| `data_layer/` | Provider clients, IBKR integration, normalization, cache, schemas, and freshness rules |
| `database/` | Database schemas and persistence support |
| `output_layer/` | Reports, snapshots, and option-flow persistence |
| `scripts/` | Read-only probes, audits, scheduled jobs, and command-line workflows |
| `services/` | Application service layer |
| `tests/` | Unit and integration tests; test files mirror the behavior they cover |
| `utils/` | Shared utilities |
| `web_layer/`, `web_ui/` | Web routes, app, and interface |
| `docs/` | Current policies, runbooks, audits, and dated historical records |

Runtime folders such as `venv/`, `option/`, `cache/`, `logs/`, and `output/`
may exist on a developer machine. They are not source modules and should not be
used as the source of project documentation.

## Common Entry Points

- Main analysis: `main.py`
- Web UI: deferred and disabled by default under G-13; it is not a current entry point.
- CLI scanner: `run_cli_scanner.py`
- Cross-ticker read-only ranking: `python scripts/run_cross_ticker_rank_scan.py --tickers AAPL MSFT --expiration 2026-11-20 --dry-run`
- Test suite: `python -m pytest -q`

Set credentials and local Gateway settings in `.env`; do not commit secrets.
The cross-ticker ranking command is read-only and has order submission disabled.

## Document Authority

`docs/README.md` identifies the current policy documents and labels dated
reports as historical evidence. The current implementation register is
[FIX_LOG_WP0.md](docs/FIX_LOG_WP0.md), read together with the sequential
[G-01 to G-30 task records](docs/README.md). The 2026-09-09 execution plan is
historical and is not the current status register.
