# G-16 Subscription ownership and cleanup

The previous stream manager tracked only ticker symbols, so shared contracts and consumers could not be paired safely. G-16 adds explicit contract/tick/account/consumer ownership and refcounted release semantics. Existing temporary requests continue to cancel in `finally` blocks, and stock monitors cancel only their own subscriptions.

Evidence is in `output/verify/final-fix-v2/G-16.log`. No IBKR connection or order operation was used.
