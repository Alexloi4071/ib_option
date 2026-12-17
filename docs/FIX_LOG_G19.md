# G-19 snapshot, flow, and surface provenance

G-19 is implemented offline. No IBKR Gateway connection, market-data request, order, cancel, or placeOrder operation was performed.

The snapshot and flow stores preserve contract identity, explicit multiplier and deliverable state, OI effective date/source/observation time, quote observation/provenance, and executable-side premium provenance. Previous snapshots are used only when ticker, expiration, and timestamps are compatible. Identity-aware matching prevents adjusted and standard contracts or duplicate identities from being merged.

Strike-surface OI concentration, OI changes, volume/OI, and unusual activity require verified saved OI and identity-matched history. Inferred OI remains liquidity-only. Missing Delta produces an unavailable flow score and no directional bias. Module 30 uses the supplied multiplier for premium sizing and does not assume 100.

Evidence command

    python -m pytest tests/test_option_flow_history_store.py tests/test_option_snapshot_store.py tests/test_strike_surface_analyzer.py tests/test_module30_unusual_activity.py tests/test_pipeline_option_diagnostics.py -q --tb=short
    python -m py_compile output_layer/option_flow_history_store.py output_layer/option_snapshot_store.py output_layer/strike_surface_analyzer.py calculation_layer/module30_unusual_activity.py
    git diff --check

Result: 85 passed, 0 failed, 2 warnings. The warnings are existing third-party deprecations.
