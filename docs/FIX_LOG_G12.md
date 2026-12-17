# G-12 Single clock and exchange calendar

G-12 makes the expiration path use one shared Eastern clock and removes the unsafe calendar fail-open approximation. The NYSE schedule is required for expiration close, holidays, early close, DST, and remaining sessions. Default 30–90 day selection and explicit same-day behavior remain covered by offline tests.

Evidence is in `output/verify/final-fix-v2/G-12.log`. The RA-05 date-selection regression is included in the passing command. No IBKR or order operation was used.
