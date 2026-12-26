# review log

Implementation packages, newest last: date, task ID, files changed, problem, tests added, test results (summary lines), limitations, dependencies, plan references.

## 2026-12-25: Phase 0 opened, six tasks `pending` → `ready`
- **Why:** the owner said "go" for Phase 0 on 25 Dec 2026.
- **Tasks:** T0-01, T0-04L, EXT-SESSIONS (admin); T0-03, T0-05 (data); T0-07 (platform). This is exactly
  what `python3 scripts/agent_tasks.py ready` listed before the edit; none has dependencies.
- **Files changed:** `AGENT_TASKS.yaml` (six statuses and the header comment), this log.
- **Check:** `python3 scripts/agent_tasks.py check` → `ok: 27 tasks`.

## 2026-12-25: file paths of T0-03, T0-04 and T0-05 corrected to the plan
- **Why:** the registry's paths differed from the frozen plan (§0, §2c layout, Phase 0). The owner approved the change.
- **T0-03:** `data_registry/schema/` → `data_registry/schema.json`.
- **T0-04:** `data_registry/records/` → `data_registry/sources/` and `data_registry/vehicles/`.
- **T0-05:** `LEDGER.md` → `proofs/LEDGER.md`; `scripts/appendix_a.py` → `proofs/plan_calcs/coverage_power.py`.
  Both are covered by `proofs/`, which the task already lists.
- **Check:** `python3 scripts/agent_tasks.py check` → `ok: 27 tasks`.

## 2026-12-26: first reviews, one owner decision, two new tasks
- **`ready` → `review`:** T0-05 (PR 123), T0-03 (PR 124), T0-07 (PR 125), T0-04L (PR 126, which replaces the closed PR 122).
  Findings are on the PRs. T0-04L's title and finish line now say that partner rows stay out of Git (A-082).
- **Owner's decision, 26 Dec 2026:** the working buckets stay in the compute projects, and `strathe-store` holds the archive only.
  This changes plan §2c, so it needs an amendment before PR 125 merges. New task **T0-17** (data), after T0-05 merges.
- **Draft of A-091 for T0-17:**
  - *Change:* §2c's kill-switch rule no longer moves the working buckets to `strathe-store`. `strathe-data-open` and
    `strathe-results` stay in `strathe-ci`; `strathe-data-partner`, `strathe-results-restricted`, `strathe-sealed` and
    `strathe-checkpoints` stay in `strathe-studies`. `strathe-store` holds only the archive (§2d).
  - *Why:* §2d lets only the archive accounts write to `strathe-store`, so jobs couldn't write results there. The move would not
    protect results either: the kill switch as built (`infra/billing_stop/main.py`) unlinks every project, `strathe-store` included.
  - *Consequence to state:* if the switch fires, results in the cloud can be lost, so they have to be exported and verified on the
    drive before then (§2d, A-090).
  - *Prompted by:* T0-07 and the owner's decision. *Claims and preregistrations affected:* to be checked by T0-17.
- **New task P3-TETHER** (physics, Wave 2), at the owner's request: the data agent's hand-off on PRE-2. It waits for T0-05 (the
  ledger entry and hand-off) and T0-08 (`strathe-t1`), like P3. P3 must not list the same files.
- **Check:** `python3 scripts/agent_tasks.py check` → `ok: 29 tasks`.
