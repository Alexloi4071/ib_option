# G-25 Stale artifacts and output references

Date: 2026-12-17

## Finding

The tracked root `hot_options.json` contained 14 records generated on 2026-03-11, expirations no later than 2026-07-17, and old assumed volatility/probability/annualized-return values. Documentation also linked to historical output files absent from this worktree.

## Changes

- Removed the stale runtime file from the Git index. The operator's ignored local copy remains untouched.
- Added `output/INDEX.md` describing current V2 evidence, dated historical directories, local-only references, and the pending G-26 disposition of JSON over 1 MB.
- Replaced broken Markdown links to local output files with explicit local-only references and their SHA-256 hashes. Directory hashes use the documented deterministic tree-hash method.
- Added `output/verify/final-fix-v2/G-25-local-artifacts.json` with each affected document, original path, availability status, size, and verified hash where source bytes were found.
- Six references point to five artifacts absent from this worktree, the other active worktrees, and the available Git history. They are explicitly marked missing and unverified. No hashes were fabricated.

Old broken links and stale indexed runtime output → dated, locally scoped evidence references; stale runtime file excluded from the repository.

## Verification

See `output/verify/final-fix-v2/G-25.log` for commands, results, counts, and the exact tested commit. No Gateway or trading operation was used.
