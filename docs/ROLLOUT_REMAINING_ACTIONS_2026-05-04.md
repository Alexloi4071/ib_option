# Option Trading System Rollout Remaining Actions

Date: 2026-05-04
Related file: `docs/CHANGE_AUDIT_AND_ROLLOUT_2026-04-29.md`
Purpose: Record what is still not done, what still needs a live rerun, and what remains to fully land the current change set.

## 0. 2026-05-05 Local Update

Completed after this note was first written:

- The local offline gate was re-run on 2026-05-05.
- `git diff --check` passed on 2026-05-05.
- The full non-exploration pytest suite passed again on 2026-05-05: `186 passed, 1 warning`.
- The uncommitted rollout batch was packaged and committed on 2026-05-05.
- The original planned 5-commit split was consolidated into 2 commits because `main.py` and `output_layer/report_generator.py` carried tightly coupled cross-cutting changes:
  - `9902926` `chore: clean repo hygiene and externalize AI API key`
  - `08b5748` `feat: harden option analysis pipeline, provider fallbacks, and reporting`

Still open after the 2026-05-05 local packaging work:

- One live paper rerun that forces `coverage_audit.overall.ranking_ready == False`.
- Final user sign-off on live report quality.
- Confirm whether the old NVIDIA key was ever committed or shared, and rotate it if needed.

Local helper files intentionally left uncommitted:

- `run_batch_resume.ps1`
- `docs/book_option_knowledge_audit.txt`

## 1. Not Fully Landed Yet

These items are not finished yet and should not be treated as 100% closed:

- Hard live validation case for `Module 22 ranking blocked due to insufficient coverage` has not been hit yet.
- Commit split has not been staged.
- The 5 planned commits have not been created.
- Per-commit validation after staging has not been executed.
- Final full non-exploration pytest rerun after commit split has not been executed.
- Final user sign-off on live report quality has not been collected.
- Old NVIDIA key rotation has not been confirmed if the old key was ever committed or shared.

## 2. What Still Needs A Live Re-Run

### 2.1 Required Live Case

Still needed:

- One live paper run that forces `coverage_audit.overall.ranking_ready == False`.
- The report must clearly show that Module 22 executable ranking is withheld or blocked because chain coverage is insufficient.

Pass condition:

- `execution_mode` becomes `quote_only` or `unavailable`.
- The report summary or trade reason explicitly states that executable ranking is withheld or blocked.
- Module 22 does not behave like a normal ranked executable setup.

Why this is still open:

- The completed `QQQ`, `VZ`, and `META` paper reruns validated `premarket` / `frozen_provisional`.
- Those reruns did not hit a true insufficient-coverage no-rank case.

### 2.2 Suggested Live Targeting Strategy

Use one of these approaches during paper live validation:

- A lower-liquidity equity with a sparse option chain.
- A less-traded expiration on a lower-liquidity name.
- A chain where ATM-near contracts do not have executable bid/ask coverage.
- A case where market price coverage drops enough to push diagnostics into `quote_only` or `unavailable`.

Suggested validation outcome to capture:

- Live log file.
- Generated TXT report.
- The exact lines showing `execution_mode`, `coverage_audit` reasons, and the final trade blocker text.

## 3. What Still Needs To Be Re-Run

### 3.1 After Commit Split

These are still pending because no staging / commit split has happened yet:

- Re-run the full non-exploration pytest suite after final hunk staging.
- Re-run `git diff --check` after final staging.
- Re-run the repo secret grep after final staging.
- Confirm `git status` still does not show accidental `output/`, `logs/`, or `cache/` artifacts.

### 3.2 Per-Commit Validation

The planned 5 commits still need their own targeted validation runs:

- Commit 1 validation
- Commit 2 validation
- Commit 3 validation
- Commit 4 validation
- Commit 5 validation

## 4. Commit Split And Staging Plan

This plan exists but has not been executed yet.

### Commit 1

Scope:

- Repo hygiene
- `.env` / AI key externalization
- `.gitignore`
- Web UI AI configuration handling
- `requirements-dev.txt`
- `help.txt`
- rollout docs

Suggested message:

```text
chore: clean repo hygiene and externalize AI API key
```

### Commit 2

Scope:

- Provider degradation handling
- IBKR connection target handling
- option / stock mapping resilience
- fallback governance

Suggested message:

```text
fix: improve provider degradation and IBKR data mapping
```

### Commit 3

Scope:

- pipeline option diagnostics
- option snapshot storage
- strike surface diagnostics
- related `main.py` / `report_generator.py` hunks

Suggested message:

```text
feat: add option pipeline diagnostics and snapshot tracking
```

### Commit 4

Scope:

- assignment risk
- structure-aware strike ranking
- book logic upgrades
- related report rendering hunks

Suggested message:

```text
feat: add assignment risk and structure-aware strike ranking
```

### Commit 5

Scope:

- realized volatility estimators
- multi-expiry comparison
- advanced metrics
- report consistency
- JSON stability

Suggested message:

```text
feat: enhance volatility estimators and report consistency
```

## 5. Five-Commit Sequence Still To Execute

This is the actual remaining delivery sequence:

1. Stage Commit 1 and run Commit 1 validation.
2. Stage Commit 2 and run Commit 2 validation.
3. Stage Commit 3 and run Commit 3 validation.
4. Stage Commit 4 and run Commit 4 validation.
5. Stage Commit 5 and run Commit 5 validation.
6. Re-run the full non-exploration pytest suite after the final staged split.
7. Re-run `git diff --check`.
8. Re-run repo secret grep.
9. Confirm live report quality with the user.

## 6. Optional But Useful Follow-Up

These are not the main blockers for the current rollout, but they may still be worth doing:

- Add one regular-session rerun to contrast with the current `premarket` / `reference-only` evidence.
- Tighten partial-OI handling in `module31_advanced_metrics.py` so some degraded numeric outputs become `unavailable` instead of low-confidence numbers.
- Decide whether `requirements.txt` changes belong in this batch or should be isolated.

## 7. Definition Of 100% Landing For This Batch

Treat the current batch as fully landed only after all of the following are true:

- The hard `Module 22 insufficient coverage` live case has been captured.
- The 5 commit split has been staged and committed cleanly.
- Per-commit validation has passed.
- Final full non-exploration pytest rerun has passed after the split.
- `git diff --check` passes.
- Repo secret grep passes.
- `git status` has no accidental tracked output artifacts.
- User confirms live report quality.

## 8. Immediate Next Actions

If continuing now, the next practical sequence is:

1. Run one hard coverage-block paper live case and save the log + report.
2. Build the commit split and stage files/hunks into the planned 5 commits.
3. Run the per-commit validations.
4. Run final full-suite validation.
5. Prepare the final commit sequence for submission.
