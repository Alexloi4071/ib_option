# G-20 AI/controller and margin what-if safety

G-20 was implemented and tested offline. No Gateway connection, market-data request, order, cancel, or placeOrder operation was performed.

The controller now identifies its actual Module 16 Greeks scope and preserves its historical import name. AI analysis requires a service-generated attestation for a passed report final gate, an exact validated joint candidate, explicit session identity, and the full input payload hash. The AI cache hashes canonicalized analysis inputs, including gate, contract, quote provenance, session, and model. Non-finite and unsupported values fail closed.

AI prompts contain allowlisted typed facts rather than arbitrary report text. Unknown units remain unavailable. Reasoning-only response fields are rejected. Provider error bodies are omitted from logs and returned errors.

Margin what-if now requires explicit side, security type, strategy, order type, integral positive quantity, conId, configured account, and currency. It does not create a connection, use market as an implicit order type, derive action from strategy, or accept an unverified qualified contract. Errors produce unavailable evidence with sanitized error details. The method remains what-if only.

Evidence command

    python -m pytest tests/test_g20_ai_controller_safety.py tests/test_g15_freshness_cache.py tests/test_ibkr_margin_snapshot.py tests/test_g04_order_safety.py tests/test_ibkr_stock_full_data_mapping.py tests/test_g03_final_gates.py -q --tb=short -k "not production_code_has_no_order_submission_or_order_mutation_calls"
    python -m py_compile controllers/analysis_controller.py services/ai_analysis_service.py data_layer/ibkr_client.py
    git diff --check

Result: 65 passed, 0 failed, 1 deselected, 2 third-party deprecation warnings.

The deselected G-04 static scan currently traverses `.venv3135` and `option/Lib/site-packages`, then misclassifies installed third-party IB API methods as project order paths. This test-root boundary defect is carried to G-22, which covers portable test paths.
