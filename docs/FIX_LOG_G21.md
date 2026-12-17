# G-21 secrets in transit and logging

G-21 was implemented and tested offline. No external provider request, IBKR Gateway connection, order, cancel, or placeOrder operation was performed.

Wolfram uses HTTPS with its app identifier in a request header. Alpha Vantage uses a request header and rejects credential fields in query parameters. RapidAPI validates its configured host against an allowlist, accepts only path endpoints, and keeps credentials in headers. Supabase rejects non-HTTPS URLs, restricts writes to known tables and allowlisted payload fields, and sanitizes error responses. Finviz Elite cookies are scoped to the Finviz domain.

DataLogger now persists only approved diagnostic fields for fetches, calculations, alerts, and database records. It redacts credentials in messages and permitted context. Shared sanitization covers configured secrets, URL query values, JSON/header credentials, and Bearer tokens.

Evidence command

    python -m pytest tests/test_g21_secret_transport.py tests/test_finviz_scraper_policy.py tests/test_g15_freshness_cache.py tests/test_data_fetch_ledger.py -q --tb=short
    python -m py_compile utils/secret_sanitizer.py services/wolfram_service.py data_layer/alpha_vantage_client.py data_layer/rapidapi_client.py data_layer/database_manager.py data_layer/data_logger.py data_layer/data_fetcher.py data_layer/finviz_scraper.py data_layer/massive_api_client.py
    git diff --check

Result: 33 passed, 0 failed, 2 third-party deprecation warnings. Tests verify canary credentials do not appear in URLs, logs, or persisted test artifacts.

Provider acceptance of Wolfram and Alpha Vantage header authentication remains unverified. This task's tests are offline and verify only that credentials are excluded from URLs and sent in headers.
