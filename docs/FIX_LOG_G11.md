# G-11 Entry-point and exact-contract controls

G-11 fixes the normal entry points identified in the V2 specification. Manual C/P values are canonicalized before calculations, exact requested strikes are required, and non-primary session skips are preserved through the later overlay. VIX is treated as unavailable when the analysis payload does not contain it. Review artifacts remain confined to the ticker review directory.

Offline evidence is in `output/verify/final-fix-v2/G-11.log`. No Gateway or trading action was used.
