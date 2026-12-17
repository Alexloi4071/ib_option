# G-10 Sentinel, unit and option-chain authority validation

The V2 findings were valid at the data boundary. Previous validators accepted truthy sentinels, could normalize ambiguous volatility by magnitude, and permitted a legacy external option-chain finalizer path.

The new strict boundary keeps unavailable values as `None`, rejects invalid or crossed executable quotes, requires explicit volatility units for strict conversion, and accepts option chains only when their source is IBKR. The existing Yahoo and RapidAPI clients remain available for stock and auxiliary data where allowed, while option chains cannot enter the calculation pipeline from those providers.

Evidence is in `output/verify/final-fix-v2/G-10.log`. No IBKR connection or order action was used.
