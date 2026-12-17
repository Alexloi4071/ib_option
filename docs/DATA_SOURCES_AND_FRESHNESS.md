# Data Sources and Freshness Policy

## Decision

Use the existing IBKR API entitlement as the primary source for US option
quotes and for underlying prices when the connection reports Live market data.
The configured default maximum quote age is 900 seconds
(`MAX_REALTIME_AGE_SECONDS`). This is an acceptance threshold, not a promise
that a free provider refreshes within 15 minutes.

Finviz is enabled by default for fundamentals and screening. Its HTML is not a
quote or option-chain source. The scraper stops and enters cooldown after
access blocks instead of changing browser fingerprints or retrying around the
block. Technical indicators used by the report are calculated from market bars
where available.

## What the Project Requires

The option-analysis path uses these data groups:

- Underlying quote and recent OHLCV bars for price context, technical direction,
  realized volatility, and strike selection.
- Option expirations and contract identity.
- Option bid/ask, last or mark, volume, open interest, IV, and Greeks.
- Fundamentals, dividends, rates, earnings/events, and selected market context.
- Source, observation/as-of times, session type, and quote-quality provenance.

These groups do not share one freshness rule. A daily fundamental or prior-day
open-interest value cannot be made intraday-current by recording when the
application downloaded it.

## Freshness Fields

| Field | Meaning |
| --- | --- |
| `source_timestamp` | Provider's as-of timestamp, when supplied |
| `observed_at` | Time this application received or captured the value |
| `freshness` | `fresh`, `observed_recent`, `stale`, `unknown`, or `invalid` |
| `data_age_seconds` | Age measured from provider time, or from the IBKR observation basis where explicitly allowed |
| `realtime_eligible` | Provider timestamp proves age is within the configured threshold |
| `quote_usable_for_execution` | Quote passes the source, session, and freshness checks used by an execution-quality path |

`fresh` requires a parseable provider timestamp no older than the configured
limit. A live IBKR snapshot may be `observed_recent` when the API has just
returned a valid current quote but exposes no provider as-of timestamp. That
classification measures the live request/observation time; it does not claim an
IBKR provider timestamp was supplied. The IBKR market-data type must be Live,
and a previous close is never eligible. Delayed, frozen, stale, unknown, or
invalid quotes remain diagnostic and cannot be passed as an executable
underlying price by the cross-ticker runner.

The option candidate comparator accepts `observed_recent` for quote freshness
only when `assess_ibkr_quote` classified the row as a live IBKR observation.
It still checks market-data type, quote values, quote conditions, exchange
provenance, and open-interest age separately. An accepted observation timestamp
does not imply that the other execution checks passed.

External quotes without a provider timestamp are `unknown`, even when the
application just downloaded them. Future, malformed, or older-than-limit
timestamps are `invalid` or `stale` and fail the realtime gate.

## Source Roles and Limits

| Source | Intended use | Freshness / access boundary |
| --- | --- | --- |
| IBKR API | Exclusive source for US option expirations, contracts, quotes, IV, broker Greeks, volume and OI; primary underlying quote | Requires TWS/Gateway and relevant market-data entitlements. Live type and a recent observation are required for execution-quality use. OI as-of and quote conditions may not be exposed by the tested API response. |
| Finnhub | Timestamped equity quote and company context | Freemium API with key, plan limits, and rate limits. Only a quote with a valid recent provider timestamp passes the external quote gate. |
| Yahoo Finance via [`yfinance`](https://github.com/ranaroussi/yfinance) | Historical bars and non-option fundamentals only | Unofficial client access can be throttled or blocked. It is not used for option expirations, contracts, quotes, IV, Greeks, volume, or OI. |
| Alpha Vantage | Historical prices and selected fundamentals | Key and plan/rate limits apply. Responses without a usable quote timestamp are not realtime evidence. |
| Finviz | Preferred fundamental enrichment and screening | Website HTML access is not a stable data contract. It is enabled by default, successful responses are cached locally (fundamentals 6 hours, screener 15 minutes), and block responses persist a 24-hour cooldown. A failed or blocked Finviz lookup falls back to yfinance company info. |
| Static watchlist | Screening fallback | Prevents a blocked screening website from stopping an analysis run; it is a symbol list, not market data. |

Historical OHLCV requests try Finnhub, connected IBKR, yfinance, then Yahoo
Finance V2 before later configured providers. yfinance requests explicitly use
unadjusted OHLC bars; returned bars are normalized to `Open`, `High`, `Low`,
`Close`, and `Volume`, sorted, deduplicated, and checked for invalid price
ranges. A malformed yfinance frame falls through to Yahoo Finance V2. These
checks improve consistency but cannot prevent upstream throttling or outages.

## GitHub Libraries Are Not Feeds

A GitHub repository such as [`yfinance`](https://github.com/ranaroussi/yfinance),
an IBKR wrapper such as [`ib_async`](https://github.com/ib-api-reloaded/ib_async),
or a multi-provider framework such as
[`OpenBB`](https://github.com/openbq-org/OpenBB) supplies code that calls
another service. It does not grant a market-data entitlement or host the full
quote surface. Swapping the scraper library cannot guarantee that Yahoo,
Finviz, or another upstream service will not block or limit requests.

Free sources can help with historical OHLCV and some fundamentals, but the
system does not use them for option data. All option fields must come from
IBKR; if IBKR cannot provide them, the report records the gap instead of
substituting another provider. The tested IBKR response does not include
provider OI-as-of or quote-condition fields. Those gaps must remain visible; a
recent download time must not be used as a substitute.

Local IV or Greek calculations are labeled as derived values and are permitted
only when their market price, strike, expiry, and underlying inputs came from
the IBKR option snapshot. They are never a replacement option feed.

The practical no-new-provider-cost path is to use the user's existing IBKR
subscription through the official API for entitled live fields, derive
technical indicators locally from OHLCV, and use free external APIs only for
fallback or slower-changing data. When an entitlement or required field is
missing, the report must show that limitation instead of switching to an
unverified scraper.

## Implementation Map

- Settings: `config/settings.py` (`MAX_REALTIME_AGE_SECONDS`,
  `ENABLE_FINVIZ`). Finviz is the fundamentals-first source; yfinance is the
  first fallback and Finnhub/Alpha Vantage are later fallbacks.
- Source-field authority and schemas: `data_layer/data_policy.py`.
- Timestamp assessment: `data_layer/freshness.py`.
- Provider routing and cache: `data_layer/data_fetcher.py`.
- IBKR market-data type and snapshots: `data_layer/ibkr_client.py`.
- Option quote execution-quality checks: `calculation_layer/ibkr_quote_quality.py`.
- Finviz cooldown, local cache, and block policy: `data_layer/finviz_scraper.py`
  (override the cache location with `FINVIZ_CACHE_DIR` if needed).
- Report and ranking governance: `calculation_layer/cross_ticker_ranker.py`,
  `scripts/run_cross_ticker_rank_scan.py`, and `scanner_service.py`.

Relevant tests include `tests/test_freshness.py`,
`tests/test_finviz_scraper_policy.py`, `tests/test_ibkr_quote_quality.py`,
`tests/test_ibkr_helpers.py`, and `tests/test_cross_ticker_rank_runner.py`.

## Free-provider fit reviewed 2026-11-05

No reviewed free plan replaces the entitled IBKR OPRA feed for executable US
option bid/ask. Alpaca's free options plan is labeled Indicative; its OPRA feed
is in a paid plan. Massive's entry options plan lists 15-minute delayed
aggregates, and Alpha Vantage labels real-time and historical options endpoints
Premium. These can be considered only for non-execution research if the plan
and data license fit; they are not fallbacks for IBKR option contracts.

For complementary non-option fields, evaluate FRED for daily interest-rate
series and SEC EDGAR for company filings. Continue calculating technical
indicators locally from timestamped OHLCV. Existing Finnhub/yfinance/Alpha
Vantage stock-history routes remain subject to provider access, rate limits,
timestamp availability and license terms; none should silently replace the
IBKR option chain.

Provider sources and current system acceptance gaps are tracked in
[`OPTION_SYSTEM_RELIABILITY_AUDIT_2026-11-05.md`](OPTION_SYSTEM_RELIABILITY_AUDIT_2026-11-05.md).

## 2026-12-17 current evidence notes

- Option-chain fields are sourced from IBKR. The standard option snapshot tested by this project does not expose an OI effective date or OPRA quote condition for every contract. A recent local receipt time cannot supply either field.
- G-06 allows a previous-trading-day-close OI date inference only for liquidity assessment, labelled `inferred_previous_trading_day_close`. It is not an IBKR-provided as-of date and is not usable for OI changes, Max Pain/GEX, or day-over-day comparison.
- Locally calculated Greeks identify their units explicitly. The local Theta path uses an actual/365 calendar-day basis. A broker Theta basis remains unverified unless its source is specifically confirmed.
- Rates, dividend forecasts, and option data have separate source and time requirements. A downloaded observation time does not confirm a provider's effective date or an issuer-announced dividend event.
- Provider access, entitlements, available fields, and timestamps must be verified for the particular run. Where evidence is missing, reports retain `None` / unavailable rather than filling a value from another field.
