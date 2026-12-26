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
