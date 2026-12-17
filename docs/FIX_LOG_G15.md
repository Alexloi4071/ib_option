# G-15 Freshness and cache honesty

G-15 closes the stale-data and cache-key gaps. A local observation does not masquerade as a provider timestamp, stale quotes cannot become execution prices, runtime caches expire according to their configured class, and AI results are isolated by the contract and final-gate context.

Evidence is in `output/verify/final-fix-v2/G-15.log`. No IBKR or order operation was used.
