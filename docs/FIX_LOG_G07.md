# G-07 Fix Log

Date: 2026-12-17
Base commit: `3f5b563`

## Finding

The audit finding was valid. Several unavailable provider paths still produced numeric substitutes, including 30% IV, 20% forecast volatility, neutral 0.5 momentum, 100/100 health, 62/52/42% sparse calibration priors, and a fixed 90-day earnings date.

## Changes

- DataFetcher preserves missing PE, Beta, OHLC, volume, dividend, quote timestamp, earnings and IV values as `None`.
- Module 42 returns `unavailable` with no forecast or confidence when it has no verified volatility input.
- Module 66 exposes sparse buckets as `unavailable` with `calibrated_probability=None`.
- Module 21 returns unavailable scores when historical data is insufficient.
- Main no longer supplies VIX, ATR, Delta, IV, capital, or earnings-date substitutes.
- ReportGenerator displays missing health and momentum values as `未提供` and uses provider provenance for source timestamps.

Old numeric substitute → new state: numeric fallback → `None` / `unavailable` / `未提供`.

## Verification

Offline only. No Gateway connection, market-data subscription, order, or `placeOrder` call.

Command:

```text
$env:IBKR_ENABLED='False'; $env:RUN_IBKR_INTEGRATION_TESTS='0'; python -m pytest tests/test_module42_surface_integration.py tests/test_module47_event_vol_crush.py tests/test_probability_calibration.py tests/test_yfinance_resilience.py tests/test_g07_no_fabricated_defaults.py tests/test_option_calculation_units.py tests/test_provider_degradation_governance.py -q
```

Result: `73 passed, 1 warning`. The warning is the existing eventkit asyncio deprecation.

The dedicated G-07 regression also passed `1 passed, 1 warning`. `compileall` passed.

The broader affected collection has one unrelated pre-existing date-calendar failure in `tests/test_data_fetcher_default_expiry_integration.py`. The fixed date is rejected by the current US options session calendar before the test's observation hook. It is not counted as a G-07 fallback failure.
