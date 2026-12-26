# platform log

Implementation packages, newest last: date, task ID, files changed, problem, tests added, test results (summary lines), limitations, dependencies, plan references.

## 2026-12-25 · T0-07 · Cloud projects, budgets, quotas, buckets, registry (branch `agent/platform-t0-07`)

**Status:** code ready for review. **Nothing has been run against Google Cloud.** `done_when` is met only
when the owner has run `apply.py --apply` and `check.py` ends with 0 failed.

**Files changed:** `infra/projects/` (new: `config.json`, `checkpoints_lifecycle.json`, `common.py`,
`apply.py`, `check.py`, `test_projects.py`, `README.md`); this log.

**Problem:** plan §2c's projects existed only as text. They are now a config, a script the owner applies
(dry run by default), and a read-only check that fails on anything different or unreadable.
- The kill switch's role is granted and read back **before** billing is linked.
- The check covers **every** project linked to the billing account, not only the new ones (A-090).
- It also checks the kill switch: function active, its account, topic, stop values, and both budgets. The
  gross budget must not restart each month, or $250 wouldn't be a limit on the whole trial.
- `apply.py` refuses to start if the kill switch isn't as the plan describes it.

**Owner's decisions, 25 Dec 2026** (asked because the plan doesn't settle them):
1. Regions: compute `us-central1`, archive `us-east1`.
2. Working buckets stay in the compute projects; `strathe-store` is archive only. **This departs from
   §2c**, which moves them to `strathe-store` once the kill switch is adopted; §2d allows only the archive
   accounts to write there. The split between the projects follows the identity table: `sa-ci-submit` reads
   `results/ci/` but may reach nothing in `strathe-studies`, so `strathe-results` is in `strathe-ci`.
3. vCPU quota 32 in each compute project; alert budgets $40 / $200 / $10.
4. `strathe-results` retention: 90 days, not locked.

**My own choices, for review:** the registry is one repository, `strathe`, in `strathe-ci`, with immutable
tags and no clean-up policy; `apply.py` removes Editor from the default Compute Engine account in the new
projects, because it could delete results (§2c least privilege); the alert budgets exclude credits,
because otherwise the trial credit holds them at $0.

**Tests added:** `infra/projects/test_projects.py`: apply then check passes, a second apply changes nothing,
a dry run and the check write nothing, grant before link, recovery after a failure, and 52 settings broken
one at a time that the check must name.

**Test results:** `69 passed in 0.23s` (PC, Windows, offline).
The calibration suite wasn't run: nothing under `calibration/` changed.

**Limitations:**
- The tests use a fake Google Cloud. Flags and response fields were compared with Google's reference pages,
  not with live answers.
- Not known until the owner runs it: whether the project and bucket names are free, whether the billing
  account accepts three more projects, and whether the Free Trial lets a quota be lowered.
- The quota check reads the all-regions quota and the regional quotas Compute Engine lists. Newer machine
  families have a separate per-family quota it doesn't read; the all-regions quota is what bounds them.
- Not included: service accounts and their bindings, the allowance and `max_concurrent_jobs` (T0-08, T0-11
  to T0-13), and the archive buckets (T0-01; the check audits any it finds in `strathe-store`).
- The BigQuery billing export (Phase 0, "Storage") is in no task's title. T0-11 needs it to reconcile costs.

**Dependencies on other agents:** orchestrator: an amendment for decision 2, and an owner for the billing
export. Admin: T0-01 can use `strathe-store` once `apply.py` has created it; its buckets need `us-east1`,
the ARCHIVE class, uniform access and public-access prevention, or the check fails.

**Plan references:** §2c (cost controls, storage and integrity, identity), §2d (A-084), §14 #17 and #22,
A-068, A-071, A-072, A-087, A-090; Phase 0 step 6. No P-check is claimed.
