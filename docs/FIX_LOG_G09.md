# G-09 Meta-labeling and lookahead

V2 G-09 is implemented in the labeling, quote replay, manual label CLI, and momentum paths.

Old behavior allowed a short option label to use long-leg PnL sign, blank CSV selectors to match every snapshot, partial outcomes to look complete, and supplied momentum history to include rows after `as_of_date`.

New behavior records short entry minus exit PnL, retains unknown suitability when outcome PnL is unavailable, marks horizon completion explicitly, requires consistent replay identity when identity fields are present, skips blank selectors, atomically writes backups, and truncates momentum inputs at the requested date.

Offline evidence is in `output/verify/final-fix-v2/G-09.log`. No IBKR connection or trading operation was used.
