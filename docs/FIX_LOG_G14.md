# G-14 Maths corrections

The V2 maths findings were valid. G-14 now keeps dividend inputs explicit, uses calendar-day Theta, reports signed one-percent GEX with verified deliverables, rejects non-converged IV as a usable value, and keeps event-volatility decimal and percentage units separate.

The execution quote policy from G-02 remains in force. Legacy tests that depended on last-price or mark-only fallback are not evidence for executable pricing and are superseded by the V2 policy.

Evidence is in `output/verify/final-fix-v2/G-14.log`. No IBKR or order operation was used.
