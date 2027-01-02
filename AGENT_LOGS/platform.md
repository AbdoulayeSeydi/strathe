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

## 2026-12-26 · T0-07 · Fixes for the two reviews of PR 125 (branch `agent/platform-t0-07`)

**Status:** ready for another review. **Still nothing run against Google Cloud.** Don't run `apply.py --apply` before
this is reviewed. This entry replaces the test counts, the archive note and decision 2's open point above.

**Domain of every claim here:** the offline fake Google Cloud in `test_projects.py`, whose answers follow Google's
reference pages as read on 26 Dec 2026. Nothing here shows how the live project behaves.

**Files changed:** `infra/projects/` (all but `checkpoints_lifecycle.json`); this log.

| Finding | Fix |
|---|---|
| 1. `gcloud beta` | Dropped. `apply.py` first asks for the command group's help, and stops before any change if it's missing. **Quotas can't move before billing:** Compute Engine needs a project with billing. They now come straight after it, before any bucket or registry; the README says so |
| 2. `nan` stop | A stop must be finite, above 0 and at most $250 / $0.01, whatever PR 128 allows. Applies to `apply.py` too |
| 3. Late gross budget | It must count from the trial's first day or earlier, with a real date |
| 4. Archive buckets | Checked by name against §2d. A missing one is `NOT CHECKED`, and the exit code is then 2, not 0 |
| 5. Least privilege | Allowlists for project roles, bucket access and registry access; any bucket not in the config fails; no linked project may have a public role |
| 6. A-091 | Waiting: PR 127 isn't on `main` yet |
| 7. Evidence | Below |

**The same kinds of gap, found while fixing and closed:** a net budget that starts late or ends; an alert budget that
starts late; kill-switch budgets not in US dollars; a quota of -1 or `nan` counted as "at most 32"; an account ID with a
trailing newline accepted; object retention or default holds on a restricted bucket (A-072); a lifecycle rule on an
archive bucket; config values outside their domain (`validate`).

**Owner's answers, 26 Dec 2026:** the trial started on 25 Dec 2026; the archive buckets are `strathe-archive-open` and
`strathe-archive-restricted`. **Admin, T0-01:** please create them under these names, with the settings in the README.

**Sources of the constants:** $250 and $0.01: decision #22, A-090. 30 days of soft delete, and none for restricted data:
§2d. 86,400 s a day; the tests hold 2,592,000 (30 days) and 7,776,000 (90 days) as literals. Google agents: IAM's
"Service agents" page. Default bucket roles: Cloud Storage's "IAM roles" page. Usage before a budget's start isn't
counted: Budget API, `CustomPeriod`. Quota commands, flags and the `quotaId`, `metric`, `dimensions` fields: the gcloud
reference without `beta`, and `QuotaInfo` in the Cloud Quotas API.

**Test results** (PC, Windows, offline; the author's own run, so exploratory): `180 passed` in `infra/projects`.
No existing assertion was loosened. Two existing helpers changed because the check is stricter: the fake archive bucket
now has the real names, and the fake cloud gives the Owner role, Google agents and default bucket access that Google does.

**Rule 7.** 58 copies of the scripts, each with one line broken, were run against the tests; all 58 were caught. The
script is not in the repository. A selection, with the number of failing tests and the first failing line:

| Broken | Fail | First failing line |
|---|---|---|
| `beta` put back | 123 | `unknown command: beta quotas preferences create` |
| no check that the quota commands exist | 1 | `test_apply_changes_nothing_if_the_quota_command_is_missing`: DID NOT RAISE |
| quotas after the buckets | 1 | `test_quotas_are_capped_before_anything_else_is_created` |
| `apply.py` ignores kill-switch problems | 6 | `test_apply_refuses_a_kill_switch_that_would_not_stop`: DID NOT RAISE |
| `apply.py` ignores the host's missing grant | 1 | `test_apply_refuses_if_the_host_does_not_grant_the_role`: DID NOT RAISE |
| grant not read back / billing linked first | 1 / 3 | `test_billing_is_not_linked_if_the_grant_did_not_take` |
| dry run executes / prints the account | 1 / 1 | `test_dry_run_changes_nothing_and_hides_the_account` |
| `apply.py` leaves a quota of -1 | 1 | `test_apply_lowers_an_unlimited_quota` |
| `nan` stop accepted | 12 | `test_check_catches[GROSS_STOP_USD = 'nan']` |
| late start ignored / one day allowed | 6 / 1 | `test_check_catches[gross starts a day late]` |
| start on the trial's first day refused | 10 | `test_a_gross_budget_from_the_trials_first_day_passes` |
| currency ignored | 2 | `test_check_catches[gross budget in pounds]` |
| archive soft delete / versioning / retention ignored | 4 / 1 / 1 | `test_check_catches[restricted archive, ...]` |
| missing archive bucket not reported | 3 | `test_a_missing_archive_bucket_is_reported_as_not_checked` |
| exit 0 with something not checked | 1 | `test_exit_code`: `assert (0 == 2)` |
| role allowlist / public access ignored | 5 / 1 | `test_check_catches[a group]` / `[public host project]` |
| unknown bucket / bucket access / registry access ignored | 2 / 3 / 1 | `test_check_catches[unknown bucket]`, `[stranger on a bucket]`, `[public registry]` |
| config not validated | 39 | `test_a_config_outside_its_domain_is_refused`: DID NOT RAISE |

Six tests no broken copy made fail, all from the first version: four malformed account IDs, and the two that compare
the config with the plan (they guard the config, not the scripts).

**Limitations:**
- The first package's limitations still hold, except the one about archive buckets.
- If Google adds an agent the allowlist doesn't know, `only allowed roles` fails on it: a false alarm, never a miss.
- §2d doesn't say whether the open archive bucket has versioning or an unlocked retention period; neither is checked.
- The check reads project, bucket and registry policies. It doesn't read who may impersonate a service account
  (T0-08, T0-11 to T0-13 create those accounts).

**For the orchestrator:** the independent run of PR 125 is the data engineer's (rule 8).

## 2026-12-26 · T0-07 · Fixes for the third review of PR 125 (head c440b74)

**Status:** findings 2 and 3 are fixed. Finding 1's check is written and **will fail on the live project until the owner has
read its policy** (below). Nothing has been run against Google Cloud. **Domain:** as in the entry above, the offline fake.

**Files changed:** `check.py`, `config.json`, `test_projects.py`, `README.md` in `infra/projects/`; this log.

1. **The kill switch's own project:** the role allowlist now covers `strathe-remediation-plan`. It allows the logged-in owner as
   Owner, the kill switch's role, and `kill_switch.other_roles`, which is empty. A missing project fails too.
2. **Services:** compared with the config plus the 23 APIs Google enables in every new project (Service Usage, "Services enabled
   by default", read 26 Dec 2026). I found no Google page saying which APIs Compute Engine or Artifact Registry switch on along with
   themselves, so none is listed; if one appears live, the check fails and names it.
3. **Bucket access:** exact pairs of role and member (Cloud Storage, "IAM roles": uniform-access defaults).

**What the owner has to read, once, for finding 1** (read-only, on the Mac):
`gcloud projects get-iam-policy strathe-remediation-plan --format=json`, with personal e-mail addresses removed. I need every
`role` with its `serviceAccount:` members and any `condition`, and how many people hold a role (not who). Google's "Service agents"
page suggests agents for Cloud Functions, Cloud Run, Cloud Build, Eventarc and Pub/Sub may be there. That is a guess about this
project, so they aren't in the config. Each will be checked against that page before it is added.

**Test results** (PC, offline, the author's own run): `195 passed`. On c440b74's code, 13 of the 14 new broken settings weren't
caught; the 14th (`objectAdmin` for `projectOwner`) already was. No existing assertion changed.

**Rule 7,** new broken copies, all caught (the earlier 58 still are):

| Broken | Fail | First failing test |
|---|---|---|
| host roles never checked | 6 | `test_check_catches[host project missing]` |
| services allowlist ignored | 4 | `test_check_catches[artifactregistry.googleapis.com in strathe-store]` |
| Google's default services refused | 10 | `test_a_gross_budget_from_the_trials_first_day_passes` |
| bucket: Viewer may hold the Owner roles | 2 | `test_check_catches[bucket: projectViewer has roles/storage.legacyBucketOwner]` |
| bucket: any legacy role allowed | 4 | `test_check_catches[another project on a bucket]` |

`test_default_services_hold_no_compute` guards the config, not the scripts, so no broken script makes it fail.

**Limitation:** on linked projects that are neither in the config nor the kill switch's own, only the kill switch's role and public
access are checked.

## 2026-12-26 · T0-07 · Fixes for the fourth review of PR 125 (head 53571de)

**Status:** findings 1 and 2 are fixed; 3 is for the independent runner. **Domain:** the offline fake, as above.
**Files changed:** `common.py`, `check.py`, `config.json`, `test_projects.py`, `README.md` in `infra/projects/`; this log.

1. **Members per role:** `other_roles` and `google_agents` now hold a list for each role. A key that appears twice, anywhere in
   `config.json`, is refused when it loads. So is a role whose value isn't a list of different members of the form `kind:name`
   (text, an empty list, a repeated member, `allUsers`).
2. **Wording:** the test is now `test_default_services_name_none_of_five_compute_services`, and its text says BigQuery bills for use.
   The assertion is unchanged. The third entry's "guards the config" line means this test under its old name.
3. **For the independent runner:** the 23 names come from the table under "Services enabled by default" on
   https://cloud.google.com/service-usage/docs/enabled-service, read on 26 Dec 2026.

**Still waiting:** PR 127 on `main` (A-091), and the owner's reading of the kill switch project's roles (third entry).

**Test results** (PC, offline, the author's own run): `217 passed`.

**Rule 7:** before the fix, 18 of the first 18 new tests failed. Broken copies, 71 in all, every one caught:

| Broken | Fail | First failing test |
|---|---|---|
| only the first member of a role is read | 1 | `test_two_members_of_one_role_can_both_be_listed` |
| repeated keys kept | 3 | `test_a_repeated_key_is_refused` |
| member lists not validated | 18 | `test_a_role_without_a_proper_list_of_members_is_refused` |
| a value that isn't a list accepted | 4 | the same test, for `":"` and for an object |
| a repeated member / `allUsers` accepted | 2 / 2 | the same test |

At first nothing failed when the "must be a list" condition was removed. The tests had a gap (an object in place of a list); the
last two values of that test were added to close it.

## 2026-12-26 · T0-07 · Fix for the fifth review of PR 125 (head 08d07a2)

**Status:** the finding is fixed. **Domain:** the offline fake, as above, and PR 128's variable names at its head 45c4327. If PR 128
renames one, this check has to follow.
**Files changed:** `common.py`, `test_projects.py`, `README.md` in `infra/projects/`; this log.

`kill_switch_problems` (used by both `check.py` and `apply.py`) now also requires:
- `GROSS_BUDGET_ID` and `NET_BUDGET_ID` to be the IDs of the live budgets of those names, on this billing account. The ID is the end of
  the budget's resource name (Budget API, `Budget.name`); swapped, wrong, empty and unset IDs fail;
- `HOST_PROJECT` to be `strathe-remediation-plan`;
- the trigger's `retryPolicy` to be `RETRY_POLICY_RETRY` (Cloud Functions v2 API, `EventTrigger`: unset means failures are ignored).

**New order for the owner:** `apply.py` now refuses to start until PR 128 is deployed with these settings.

**Still waiting:** PR 127 on `main` (A-091), and the owner's reading of the kill switch project's roles (third entry).

**Test results** (PC, offline, the author's own run): `244 passed`. All 27 new tests failed before the fix.

**Rule 7:** 78 broken copies, all caught. The new ones:

| Broken | Fail | A test that fails |
|---|---|---|
| retry ignored | 6 | `test_apply_refuses_a_kill_switch_that_would_not_stop[<lambda>6]` |
| unset retry accepted | 2 | `test_apply_refuses_a_kill_switch_that_would_not_stop[<lambda>6]` |
| host variable ignored | 6 | `test_apply_refuses_a_kill_switch_that_would_not_stop[<lambda>5]` |
| unset host accepted | 1 | `test_check_catches[HOST_PROJECT unset]` |
| budget IDs ignored | 15 | `test_apply_refuses_a_kill_switch_that_would_not_stop[<lambda>3]` |
| any live budget ID accepted | 3 | `test_apply_refuses_a_kill_switch_that_would_not_stop[<lambda>3]` |
| ID compared without the account | 2 | `test_check_catches[budget without a full name]` |

## 2026-12-26 · T0-07 · Plan v8.8 merged into PR 125

**Status:** `main` at 991057f (plan v8.8, A-091 and A-092) is merged, without conflicts. The plan in this branch has the SHA-256 the
orchestrator recorded (`705f5e29…7d3b`).
**Files changed:** `infra/projects/README.md` (cites A-091, and says a working bucket isn't a safe copy); this log. No script, config or
test changed.

**`config.json` and README read against §2c and §2d of v8.8. No difference found:**

| Plan | Config |
|---|---|
| §2c, A-091: `strathe-data-open`, `strathe-results` in `strathe-ci` | the same |
| §2c, A-091: `strathe-data-partner`, `strathe-results-restricted`, `strathe-sealed`, `strathe-checkpoints` in `strathe-studies` | the same |
| §2c, A-091: no working bucket in `strathe-store` | `buckets` is empty; only the two archive buckets are named |
| §2c: versioning on, except for checkpoints (A-068) and the three restricted buckets (A-072) | the same |
| §2c, A-072: retention only on `strathe-results`, not locked | 90 days, not locked (the owner's choice) |
| §2c, A-068: checkpoints deleted after 30 days, no soft delete | the same |
| §2d: 30 days of soft delete for open archive data, none for restricted; another region than compute | the same; `us-east1` and `us-central1` |

**PR 128 at 1235889,** read, not run by me: the setting names and limits are the ones this check uses. `HOST_PROJECT` is now required there
too. The check still matters after each deployment, because the function can only log a wrong `HOST_PROJECT`.

**Test results** (PC, offline fake cloud, the author's own run, on the merged tree): `244 passed`. The 78 broken copies: 77 caught by tests,
and one refused when the config is loaded.

**Rule 7, a gap closed.** Seven tests had not been shown to fail (the first review entry named six; the seventh is the default services
test). Each now has been, in copies:

| Broken | Fail | Test |
|---|---|---|
| account format not checked | 5 | `test_a_malformed_billing_account_is_refused`, all five values |
| account checked by its start only | 2 | the same, `"…; rm"` and the trailing newline |
| lifecycle file says 31 days | 1 | `test_lifecycle_file_matches_the_config` |
| `compute` among the default services / one service dropped | 1 / 1 | `test_default_services_name_none_of_five_compute_services` |
| retention on `strathe-sealed` / none on `strathe-results` | 1 / 1 | `test_config_keeps_the_plans_rules` |
| a working bucket in `strathe-store` / alert budgets of $260 | 1 / 1 | the same test |

**Full calibration suite** (PC, the author's run, in parallel by file, on 53571de; `calibration/` hasn't changed since): **it didn't pass.**
1,797 passed, 7 failed, 49 skipped, of 1,853. All 7 failures are `WinError 1314`: this Windows account may not create symbolic links
(6 in `test_stonefish_export.py`, 1 in `test_golden_stonefish.py`). `calibration/` is the same as on `main`, so this PR didn't cause them. 38 of the
skips are for the BlueROV2 and DFKI datasets, which aren't in this checkout. So the PC can't yet stand in for GitHub's check.

**Early runs of the data-engineer's PRs, not the independent runs:** PR 123 at a974db0, `pytest proofs`: 136 passed. PR 124 at c68582a,
`pytest tests/registry`: 201 passed. Both have changed since. The full suite wasn't run on either.

**Still waiting:** the kill switch project's roles (the owner), the independent run with the 23 default services (data-engineer), PR 128
merged and deployed. Nothing here has run against Google Cloud.

## 2026-12-26 · Independent run of PR 123 (T0-05, T0-17) at 96256f9

**Result: everything passed.** I didn't write this PR and changed nothing in it.
**Commit** (`git rev-parse HEAD`, the same before and after): `96256f9655e86bc8d851f5234415fcbf94859e05`, in a new detached worktree of mine,
with no changed, untracked or ignored files before or after. It contains `main` at 991057f.
**Machine:** the PC, Windows 10 (10.0.19045), Python 3.13.5, NumPy 2.5.2, SciPy 1.18.1, pytest 9.1.1.

| Command | Result |
|---|---|
| `python -m pytest proofs -q` | 231 collected: **231 passed**, 0 failed, 0 errors, 0 skipped, 0 xfailed; exit 0 |
| `python proofs/plan_manifest.py` | `ok: plan 705f5e29adc6a73f17d6d5e57b879d5d10ad9cd79674cdba6c8d6dce31277d3b`; exit 0 |
| `python proofs/stats_lint.py` | `ok: 176 uses in 47 files, 0 not in the baseline`; exit 0 |

pytest also had `-rA` (lists every result), `-p no:cacheprovider` and my own `--basetemp`, because this account can't use pytest's usual
temporary folder. None of them selects or skips a test. Checked separately: the plan in that commit is 374,163 bytes with the SHA-256 above.

**Limits:** Windows only, so a real wide `np.longdouble` isn't tested. The run is local and exploratory (plan rule 9). The full calibration suite
wasn't run on this commit. Its `calibration/` is the same as on `main`; that suite has to come from GitHub's check, or from an account that can
make symbolic links and has both datasets.

## 2026-12-26 · T0-07 · The kill switch project's roles, and `main` with PR 128 merged in

**Status:** `other_roles` holds the 11 role holders the owner read from the live policy on 26 Dec 2026 (review log, same day).
**Owner's decision, 26 Dec 2026: Editor is left off.** The default Compute Engine and App Engine accounts hold it. Either could switch the kill
switch off, so `check.py` fails and names both until the owner removes the role, and again if it comes back.
**Files changed:** `config.json`, `test_projects.py`, `README.md` in `infra/projects/`; this log.

**Domain:** the list is what the owner reported; I haven't seen the live policy. The tests use the offline fake.

**Each Google-made account against Google's [service agents page](https://docs.cloud.google.com/iam/docs/service-agents)** (last updated 16 Dec 2026):
all seven are there: Artifact Registry, Cloud Build (its agent and the legacy account), Cloud Functions, Container Registry, Eventarc, Pub/Sub and
Cloud Run. Six have the role that page gives them. **One differs:** for `gcf-admin-robot` the page gives `roles/cloudfunctions.serviceAgent`, marked
deprecated; the project has `roles/cloudfunctions.standardServiceAgent`, which Google's
[role reference](https://docs.cloud.google.com/iam/docs/roles-permissions/cloudfunctions) calls "Cloud Functions Service Agent", not deprecated.
The other two accounts, `sa-billing-stop` and `sa-fn-build`, are the project's own, so no Google page lists them.

**Test results** (PC, offline fake cloud, the author's own run, on the tree with `main` merged): `259 passed`.

**One older test changed.** `test_check_catches` used the Cloud Run agent as its example of an account nobody listed; it is listed now. Two cases
replace it: a Google agent that isn't listed (Dataflow), and the Cloud Run agent with a role it isn't listed for. The rule tested is the same.

**Rule 7.** With the old, empty list, `test_the_kill_switch_projects_listed_roles_pass` and `test_listed_agents_of_another_project_fail` fail.
The 78 earlier broken copies: 77 caught by tests, one refused when the config is loaded. New ones, all caught:

| Broken | Fail |
|---|---|
| the listed roles ignored in the host project | 15 |
| any member of a listed role accepted | 16 |
| any role of a listed member accepted | 2 |
| the project's number not compared | 15 |
| Editor listed for the Compute Engine / App Engine account | 3 / 2 |
| `roles/run.invoker` / `sa-fn-build` dropped from the list | 1 / 1 |

**PR 128:** `infra/billing_stop/` on `main` is the version this check was compared with (1235889).

**Still waiting:** GitHub's check on this head, the orchestrator's review, the independent run with the 23 default services, and the owner removing
Editor from the two accounts. Nothing here has run against Google Cloud.

## 2026-12-26 · Independent run of PR 124 (T0-03) at `c2d3388`: passed
Clean detached worktree at exactly `c2d3388129be2af27cb258d20c9002fcf5e1f500`, clean before and after. PC, Python 3.13.5, pytest 9.1.1, PyYAML 6.0.3, NumPy 2.5.2.
- `python -m pytest tests/registry -q`: 306 passed, 0 failed, 0 skipped
- `python -m pytest proofs -q`: 231 passed, 0 failed, 0 skipped
- `python scripts/registry_check.py`: `ok: 0 records`, exit 0. There are no records yet, so this says nothing about a real one.

## 2026-12-26 · T0-06 · Packaging and the official image
**Status:** done, for review. Plan §2c (A-047, A-056), Phase 0 step 5. **The image builds from a clean checkout.**

**Files:** `pyproject.toml`, `uv.lock`, `Dockerfile`, `toolchain.lock`, `.dockerignore`, and `tests/packaging/test_packaging.py`. The last isn't in the task's list: the owner
allowed the folder on 26 Dec 2026. **Orchestrator: please add `tests/packaging/` to T0-06.**

**Owner's decisions, 26 Dec 2026:** Python 3.14 (what GitHub's check runs); the downloads (uv, the base image, the Dockerfile frontend, BuildKit, the packages), to the PC only. Nothing was pushed
to a registry.

**What it is:** linux/amd64, `python:3.14.11-slim-trixie`, the 119 locked packages, torch 2.13.0 for CPU only (no GPUs in Cloud Batch, §2c), pytest and ruff for T1, one BLAS thread, user 10001, code owned
by root and read-only to that user. The project's pins are those of `requirements.txt`, and a test keeps them equal. The lock leaves out anything published after 18 Dec 2026. MLflow's usage reporting is off.
The commit is also in `STRATHE_GIT_SHA`, because a container can't read its own labels and §2c wants a job to compare them.

**Sources of the constants:** digests from Docker Hub and GitHub's registry, package hashes from PyPI and pytorch.org, all read on 26 Dec 2026; uv's own hash was checked against PyPI's.

**Domain:** the official image only. The Dockerfiles under `calibration/` are optional tools and aren't pinned. The image-pin test reads the Dockerfile; `cloudbuild.yaml` and `jobs/` don't exist yet,
so **T0-08 has to extend it to them**, and add the Cloud Build step images to `toolchain.lock`.

**Test results** (PC, Docker 29.9.3, BuildKit 0.35.2; the author's own runs):

| Run | Result |
|---|---|
| Two builds of `222ffca`, two separate builders, fresh clones, `--no-cache`, same day | same digest, `sha256:b8b9cea9288d436149624b6dc13e6af29d4b1b2379f915e94eaab49589675376` |
| `uv lock --check` | the lock matches `pyproject.toml` |
| `tests/packaging`, on the PC and in the image | 31 passed each |
| Fleet suite, in the image | 143 passed |
| `proofs` and `infra/billing_stop`, in the build before the fix below | 246 passed |
| `calibration/tests`, in the image, **from a writable copy** | 1,795 passed, 0 failed, 58 skipped |
| `calibration/tests`, in the build before the fix, **from the read-only folder** | **8 failed**, 1,787 passed, 58 skipped |

The 58 skips need the public datasets, the simulator tools, LCM, macOS or Windows. All 8 failures are `Permission denied`: those tests write into the code folder. **T0-08 should run T1 from a writable copy.**
Same-day builds on one PC aren't P-0.8, which needs two Cloud Build runs on different days (T0-09).

**A bug found and fixed here.** The first version gave a different digest each time. Starting Python to compile the bytecode wrote `_distutils_hack`'s own bytecode file with the time of the build in it. It was the
only difference in 53,999 entries. The step now stops Python writing bytecode by itself, and compiles every file again.

**Out-of-domain inputs are refused,** in a real build: no arguments, a short commit SHA, a time that isn't the commit's, a wrong lock hash. The tests run the same check in a shell with 17 wrong values.

**Rule 7.** 43 broken copies, all caught, and every test failed on at least one: unpinned images (5), a digest, uv, Python or package version that differs (6), a missing hash, another index, torch with CUDA, no wheel for the image,
something fetched or compiled in the build (6), bytecode with times (3), labels (2), user and permissions (4), the ignore list (5), and the label check itself (8). The first try at "no wheel" broke nothing, so I redid it.

**Found outside my files, for the orchestrator: `strathe fleet` can use another run's settings.** `experiment_with_overrides` (`calibration/strathe_cli.py:281`) names its file by the time to the second. Two different experiments
started in the same second get the same file, and the second silently overwrites the first: I asked for `open_water` noise, then `typical`, and the first file said `typical`. It also makes
`test_cli_open_water_and_start_fix` and `test_cli_fleet_and_train_fleet_link_flags` fail when they run side by side: 6 of 6 tries in the image, and one of them once in a run of six test files. The full run above
didn't hit it, so T1 may fail now and then until it is fixed. Suggested fix: create the file with a unique name.

**Limitations:** no type checker is installed, because the plan doesn't name one (T0-08). `OPENBLAS_CORETYPE` isn't set: it depends on the machine series (Phase 4). The base image's own system packages have no lock of their
own; its digest fixes them. If an upstream file disappears, the image can't be rebuilt (§2c says so too).
**Depends on:** nothing. **Needed by:** T0-08.

## 2026-12-26 · Independent run of T0-19 (PR 135) at `09645cc`: passed
Clean detached worktree at exactly `09645cce093998562f16737074f3e8703667716c`, clean before and after. PC, Python 3.13.5, pytest 9.1.1, NumPy 2.5.2.
- `python -m pytest proofs -q`: 231 passed, 0 failed, 0 skipped
- `python proofs/plan_manifest.py`: ok, exit 0
- `python proofs/stats_lint.py`: 176 uses in 47 files, 0 not in the baseline, exit 0

It contains `1b02235`; `REMEDIATION_PLAN.md` and `CLAUDE.md` are identical to that commit. The plan is 380,908 bytes, SHA-256
`1b0c4485fb112299d81003fca6fe818ac9545de608af7f5de82513881e58b8da`, as the review log says; I computed both from the commit.

## 2026-12-26 · T0-06 · Fixes for the review of PR 137 (head 325628f)

**Status:** ready for GitHub's check, then the data-engineer's independent run at the new head.

**Files changed:** `calibration/tests/test_sim_docker.py` (one test's cleanup), this log, and a merge of `main` at `85b6bb0`.

**Finding 1 (high):** GitHub's check failed because of this branch. With a `pyproject.toml` at the top, pytest takes the
repository as its root folder instead of `calibration/`. `test_windows_paths_as_the_container_sees_them` left `os.name`
changed until its teardown, and on Windows pytest crashed in between. I had run the calibration suite with that file only
in the Linux image, where this can't show. Each change of `os.name` is now inside `with monkeypatch.context()`. No assertion changed.

**Shown on Windows** (`pytest tests/test_sim_docker.py -v`, from `calibration/`):
- old test: pytest crashes (`INTERNALERROR`, `ValueError: ... is not in the subpath of ...`) after 4 passed;
- old test with a wrong assertion: the same crash, 1 failed, 3 passed;
- new test: 15 passed;
- new test with a wrong assertion: 1 failed, 14 passed, reported as an ordinary failure.

**Finding 2 (low):** `main` is merged in; every entry of both sides is kept.

**Test results at `24c5f57`** (PC, Windows, Python 3.13; GitHub's check uses 3.14). Later commits change only this log.
- Fleet suite: 143 passed.
- Calibration suite, each file in its own process, four at a time: 1,853 tests collected, as many as `main`'s 1,832 + 21.
  **The run wasn't clean:** 1,757 passed, 49 skipped, 7 failed, and `test_fin_calibration.py` (40 tests) crashed.
- The 7 failures are 6 in `test_stonefish_export.py` and 1 in `test_golden_stonefish.py`, all `WinError 1314`: this Windows
  account may not create symbolic links. I ran both files on `main` (`85b6bb0`) too: the same 7 fail.
- The crash was a Windows fatal exception (`0xc0020043`) while pandas imported pyarrow, before any test ran. Run again, the
  file gives 40 passed, on this branch and on `main`. I don't know the cause; it happened once.
- Together: 1,797 passed, 49 skipped, 7 failed. The PC skips 28 more than GitHub: it lacks the datasets that the check downloads.
- One file per process doesn't repeat how GitHub runs the suite (`-n auto`), so only its check settles that.

## 2026-12-26 · T0-25: `infra/projects` knows `sa-build` and Cloud Build

**Branch:** `agent/platform-t0-25`, from `main` at `29d2a0a`. **Files:** `infra/projects/`, this log. Nothing ran on Google Cloud.

**What changed**
- `config.json`: `strathe-ci` gets the services `cloudbuild` and `iam`, Google's Cloud Build agent with its source, and `sa-build` with its access.
- `apply.py` creates the account and gives it the roles it lacks. It stops at the first error; running it again finishes, without repeating a role.
- `check.py` compares role, member **and condition** everywhere. Before, a condition was ignored except on the kill switch's role. It reports
  what shouldn't be there and what is missing. It also fails on a disabled account, a key, or anyone given access to the account itself.
- `common.py` refuses a config that gives one of our accounts a basic or admin role, a bucket of another project, or a folder that isn't a plain path.

**Domain:** the bindings on the three projects, their buckets, the registry and `sa-build` itself, as `gcloud` returns them. **Not seen:** what an
Owner or Google's own agents can do through their own roles, roles given in an organisation or folder above the projects, and organisation policies.

**Sources (Google's pages, read 26 Dec 2026)**
- The Cloud Build agent and its role: <https://cloud.google.com/iam/docs/service-agents>.
- `iam.googleapis.com`: "Enable the IAM API" is a step in <https://cloud.google.com/iam/docs/service-accounts-create>. **It isn't in the task's title,**
  so please check that you agree with it.
- The three roles and the folder: T0-08's entry and plan section 2c.

**Tests:** `python -m pytest infra/projects -q`: 347 passed; `infra` with `billing_stop`: 362 passed. No existing test was changed. The expected roles are
written out in the tests, not read from the config. The Google Cloud in the tests is a stand-in.
**Rule 7:** 35 broken copies of `check.py`, `apply.py`, `common.py` and `config.json`; the tests notice all 35. At first a condition that can't be read
passed unnoticed on a project role; I added a test for it.

**What only the live project can show**
1. **The older Cloud Build account.** Google's page lists `{number}@cloudbuild.gserviceaccount.com` with `roles/cloudbuild.builds.builder`, "Granted on the
   project", but says that whether a new project gets it depends on policy. The plan doesn't allow it, so the check fails and names it. Google also advises
   not to remove its role. If it appears, that is a decision for you.
2. **Services that Google switches on together with `cloudbuild` or `iam`.** I found no page that lists them, so I added none. `only known services` will name
   them, as happened with Compute Engine (T0-22), and each then needs an entry with its source.

**The owner's steps, after the merge:** `apply.py` (read what it would do), `apply.py --apply`, `check.py`. These replace steps 1 to 3 in T0-08's entry.
**A fail for one of the two reasons above is expected at first:** send me the lines.

**Plan references:** section 2c, A-060, A-091. No P-check is claimed.

## 2026-12-26 · T0-26: plan amendment A-097 (branch `agent/platform-t0-26`)

**Status:** ready for review. T0-21 is merged; the PR waits for T0-25's merge. The plan goes from v8.11 to v8.12.

**Files changed:** `REMEDIATION_PLAN.md`, `CLAUDE.md`, `proofs/PLAN_AMENDMENTS.md`, `proofs/LEDGER.md`, `proofs/test_p0_1.py` (the counts), this log.

**What it says** (owner inbox #7, answers 2 and 3, as the orchestrator's review log gives them; I haven't seen the inbox itself)
- **Who and when:** only the owner's session starts `strathe-t1`, by commenting on the PR, after a review without an open finding, a logged independent run and a passing
  `test`. Agents never write that comment. It is a procedure, not a technical limit. In section 2a, section 2c and `CLAUDE.md` rule 5.
- **Cost:** the ledger has a table with a running total against decision #17's $15. At $10 no further build is started and the owner's session is told.
- **Free minutes:** 2,500 a month, for `e2-standard-2` in the default pool, "subject to change"; `E2_HIGHCPU_8` costs $0.0156 a minute. I read both on Google's page,
  <https://cloud.google.com/build/pricing>, on 26 Dec 2026.
- **Report folder:** `results/ci/<sha>/<build id>/`, in both places that named the old one.

**For the reviewer:** the old section 2a had T1 run "on every pushed PR head". That is the only rule this changes. That every merge needs `strathe-t1` on the exact head stays (rule 6).

**Tests:** `python -m pytest proofs -q`: 231 passed. `plan_manifest.py`: ok, `5cfcbb6bbf60bfb64973f94ed54651f5d3addbaab6454ce7f2fa7053222c5742`, 386,395 bytes; `sha256sum` and `wc -c` agree.
`stats_lint.py`: ok.
**Shown to notice damage:** a changed limit in the plan, a skipped amendment number and a wrong size in the ledger stop `plan_manifest.py`; a changed limit in `PLAN_AMENDMENTS.md` fails `test_p0_1.py`.

**Plan references:** section 14 #17, section 16. No P-check is claimed: P-0.1 needs a pass in Google Cloud.

### T0-26, fix for the review of `b00dc7a`
- **Low, closed:** "because agents can't read the report bucket" contradicted section 2c, which lets `sa-ci-submit` read T1 reports. The reason is gone from section 2c, the A-097
  row and `PLAN_AMENDMENTS.md`; the rule is unchanged.
- `main` is merged in (T0-25), with every log entry of both sides kept.
- The plan is now 386,306 bytes, SHA-256 `08e145e519fb4c966c6bb1970c7a08791faec98bb04cd75e37c4849b077185f9`. `python -m pytest proofs -q`: 231 passed; `plan_manifest.py` and `stats_lint.py`: ok.

## 2026-12-26 · T0-28: what Google adds with Cloud Build (branch `agent/platform-t0-28`)

**Status: a decision is needed on point 3.** Points 1 and 2 are done. The removal isn't written.

**Point 3 and point 5: the trigger needs the older account, so removing its role would stop `strathe-t1` from starting.** Google's pages, read 26 Dec 2026:
- <https://cloud.google.com/build/docs/cloud-build-service-account>: "Even when a build trigger specifies a user-managed or Compute Engine default service account to run the build,
  Cloud Build triggers still use the legacy Cloud Build service account to create the build." It must keep the permission `cloudbuild.builds.create`.
- <https://cloud.google.com/build/docs/cloud-build-service-account-updates> warns against removing its roles, for the same reason.

The owner's concern holds too: that page's table gives `roles/cloudbuild.builds.builder` the right to read, change and delete Cloud Storage objects, and to upload to Artifact Registry.

**Three ways, for the owner:**
- **A. My proposal: a role of our own with one permission.** `apply.py` makes a custom role in `strathe-ci` with only `cloudbuild.builds.create`, gives it to
  `{number}@cloudbuild.gserviceaccount.com`, and only then removes `roles/cloudbuild.builds.builder`. `check.py` allows exactly that, and fails if the role holds any other permission. It is the
  one permission Google names; **that it is enough can only be shown by the first real trigger run.** If it isn't, the trigger doesn't start, and nothing is exposed.
- **B. Leave Google's role** and allow it by name. This surely works, but an account that isn't ours could change stored results. Only Google's trigger service uses it, and any
  build started without naming an account.
- **C. Remove it, as decided.** By Google's text, the trigger then can't start a build.

A and B add an account to section 2c's list, so I think they need an amendment. Until this is decided, `check.py` keeps failing on that one line, and the trigger must not be made.

**Files changed:** `infra/projects/` (`config.json`, `test_projects.py`, `README.md`), this log. `apply.py` and `check.py` didn't need a change.
- **Point 1:** `containerregistry`, `iamcredentials` and `pubsub` under `cloudbuild.googleapis.com`. I found no Google page that lists them, so the source is the owner's observation of 26 Dec 2026.
  `apply.py` enabled `iam` in the same command, so the observation can't tell which of the two brought each one; I followed the owner's decision.
- **Point 2:** the two service agents, from <https://cloud.google.com/iam/docs/service-agents>, for this project's own number only.

**Point 4, tests:** `python -m pytest infra -q`: 375 passed, 0 failed, 0 skipped (13 new). The fake cloud adds what Google added; apply, then check, passes; each service and agent fails in
the two projects without Cloud Build, and so does another project's agent. The older account's role already fails, by a test from T0-25; the fake doesn't add it by itself until point 3 is decided.
**Rule 7:** 12 broken copies of `config.json` and `check.py`, all noticed.

**Plan references:** section 2c, A-091. No P-check is claimed.

## 2026-12-26 · T0-28, point 3: option A, with amendment A-098 (plan v8.13)

**Status: complete, for review.** It follows the owner's decision in inbox #14.

**What `apply.py` does in `strathe-ci`, in this order:** creates the custom role `stratheBuildStarter` with only `cloudbuild.builds.create`; reads it back; grants it to
`{number}@cloudbuild.gserviceaccount.com`; reads the policy back; only then removes `roles/cloudbuild.builds.builder`, if it is there. If a read-back fails, it stops and Google's role stays.
The swap is the last step in the project, so a stop leaves everything else in `strathe-ci` done; the projects after it wait for the next run.

**What counts as a good role (one function, used by both scripts):** the right full name, exactly the permissions in `config.json`, not deleted, and stage `GA`. Google's reference says that a
disabled role gives no permissions (<https://cloud.google.com/iam/docs/reference/rest/v1/projects.roles>). `cloudbuild.builds.create` is supported in custom roles
(<https://cloud.google.com/iam/docs/custom-roles-permissions-support>). Both read 26 Dec 2026.

**`check.py`** allows exactly that role for that one account in `strathe-ci`, and needs it to be there. **`config.json`** refuses a custom role with a wildcard, a repeated permission, a member that
isn't this project's Google account, or no source.

**A-098:** section 2c's table, sections 0, 15 and 16, `PLAN_AMENDMENTS.md`, `LEDGER.md` (new size and SHA-256), `CLAUDE.md` (version). It quotes Google's warning and says why we go against it.

**Files changed:** `infra/projects/` (`apply.py`, `check.py`, `common.py`, `config.json`, `test_projects.py`, `README.md`), `REMEDIATION_PLAN.md`, `CLAUDE.md`, `proofs/` (`LEDGER.md`, `PLAN_AMENDMENTS.md`, `test_p0_1.py`), this log.

**Tests:** `python -m pytest infra -q`: 415 passed, 0 failed, 0 skipped (53 more than before T0-28). `python -m pytest proofs -q`: 231 passed; `plan_manifest.py` and `stats_lint.py`: ok.
- The fake cloud now also gives the older account Google's role, as Google did on 26 Dec 2026.
- The role isn't created, comes back with a second permission, or the grant doesn't take: `apply.py` stops, and the old role is still there.
- A failure at any of the five steps: the old role is still there, and the next run finishes. A second run changes nothing.
- Google's role back after a good run, another member, another project's account, or another custom role: the check fails.

**Rule 7:** 47 broken copies (12 for points 1 and 2, 35 for the swap), all noticed. One wasn't at first: the fake cloud listed custom roles while the IAM service was off, which Google refuses. The fake now
refuses it too.

**Not proven here:** that one permission is enough. Only the first real triggered build shows that. If it isn't, that build fails with a permission error; the permission named in it goes through a review.

**Plan references:** section 2c, A-091, A-098. P-0.1 and P-0.2 pass.

### T0-28, addition: A-099, two storage paths in the plan (orchestrator's request of 26 Dec 2026)
- **Corrected, both in section 2c:** ledger entries cite `gs://strathe-results/results/<job_id>/manifest.json`, and `sa-archive-open` creates receipts under `ledger/archive/` in `strathe-results`. No rule changes.
- **The same slip elsewhere:** none. I listed every `gs://`, `results/`, `ledger/`, `checkpoints/`, `<job_id>/` and `manifest.json` in the plan with its context. The receipts' place agrees with `RECEIPTS` in `scripts/archive_pull.py`.
- It is in v8.13 with A-098, but in a commit of its own, because A-098 was already pushed.
- The plan is now 389,225 bytes, SHA-256 `24cbf224412d098b8ba82e46e6da720ceedc40ddccf51018c53a5977e9f76b96`. `main` at `c195028` is merged in.
- `python -m pytest proofs -q`: 231 passed; `plan_manifest.py`, `stats_lint.py`: ok. `python -m pytest infra -q`: 415 passed.

## 2026-12-26 · T0-11C: reservations and their recovery (branch `agent/platform-t0-11c`, from `main` at `e5bb18e`)

**Status: complete, for review and the statistician's independent run.** Offline, on stand-ins. No P-check is claimed.

**Domain.** `services/coordinator/reservations.py` is the logic of section 2c, point 8, for job definitions that `jobs/schema/validate.py` has passed. It holds if the store's transactions are serializable
and a create request reaches Batch within `request_timeout` or never. The tests use a stand-in for each service. That the real ones behave this way is for T0-11's adapters and P-0.11 itself.
If a request does arrive later than that, the job is cancelled and recorded as an incident: case (f).

**What it does**
- `reserve`: one transaction reads the budget, asks `cost.decide`, and writes W, the slot, the lease and the job_id together. A refusal writes nothing. There is no second cost calculation.
- `submit`: counts the create request in a transaction, then creates `rsv-<reservation_id>`, then saves the UID. It can be repeated safely.
- `recover`: `RESERVED` past its lease becomes `RECOVERING`; a job that is found keeps its reservation; two confirmed absences more than the grace period apart release it; a failed lookup changes nothing.
- `follow`: frees the slot once Batch gives a final state. `reconcile`: replaces W by the actual cost. `cancel_unregistered`: records an incident, then cancels.

**Choices the plan leaves open, please check them**
1. "If submission fails, a second transaction releases the reservation": only if Batch **answered** with a refusal, and it was the only create request ever sent for that reservation. After a lost answer, an
   earlier request may still create the job, so the money stays until recovery settles it.
2. The grace period runs from the first lookup's answer to the second one's question, and must be longer than the longest request timeout. `Settings` refuses anything else. T0-11 sets both values.
3. One live reservation for each `job_id`, because its results folder is written once. After a release the `job_id` can be used again.
4. The deadline counts from the reservation, a little before the submission, so a job can only live shorter than W assumes.
5. A submitted job that Batch no longer shows keeps its money and its slot, and is reported as `job missing`. A person has to look.
6. A missing or malformed budget document stops everything. It is never read as zero.

**Sources, read 26 Dec 2026.** Lease of 10 minutes: plan section 2c, point 8. Final job states: <https://docs.cloud.google.com/batch/docs/reference/rest/v1/projects.locations.jobs>. Rule for job IDs: the same
reference, `jobs/create`. A transaction may run more than once, and its reads come first: <https://docs.cloud.google.com/firestore/docs/manage-data/transactions>. W $39.18 and E $81.66: Appendix A's job, by hand
in `test_cost.py`.

**P-0.11's cases, offline**

| Case | What is tested |
|---|---|
| (a) | 20 threads that have all read the same budget before any of them writes: 4 of 20 fit the allowance, 3 of 20 the slots; the others write nothing, also when the store gives up. On a store that doesn't check for conflicts, the same tests fail |
| (b), (c) | The process is killed before and after each outside call from the reservation to the saved UID (8 steps), and again at every step of both recoveries. A job that exists always ends with its UID and its money; if there is none, the money is released |
| (d) | Five failed lookups, and one after the first absence: nothing is released |
| (e) | A repeated create, and 20 at once: one job |
| (f) | A job that appears after the release: an incident and a cancellation. Live jobs aren't touched |
| (g) | The actual cost replaces W, once; a cost above W is reported |
| All | 400 random sequences of 40 actions each, with lost, late and refused requests, failed lookups and kills. After every action, the committed total, the slots and the jobs are compared with the reservations |

**Tests:** `tests/coordinator/test_reservations.py`: 119 passed. The coordinator's tests also pass on Linux with Python 3.14, in T0-08's first image. `python -m pytest tests proofs -q`, before the last 20 tests
were added: 1,879 passed.

**Rule 7:** 69 breaks are part of the test file, and each is noticed. Then I changed every comparison, condition, and/or and bare call in the module mechanically, one at a time: 189 changes. **The first time,
13 weren't noticed.** The module was right in all 13, but the tests lacked races in which another process acts between a request and its answer. After the new tests, all 189 are noticed.

**Left for T0-11:** the real adapters; the heartbeat gate; the approval's authenticity; rendering the Batch specification; the audit copy in `ledger/spend/`; computing open reservations again after a price rise.
**For T0-11 and P-0.10:** the cost of a job cancelled as unregistered isn't in any reservation. The weekly project-level check has to charge it to the allowance.

**Merging:** T0-08's branch also adds to the end of this log. Whichever comes second merges `main` and keeps both sides' entries.

**Files:** `services/coordinator/reservations.py`, `tests/coordinator/test_reservations.py`, this log. **Plan references:** section 2c, point 8; A-055, A-061; P-0.11.

## 2026-12-26 · T0-08 · The build `strathe-t1`, T1 inside the image, and the merge script (branch `agent/platform-t0-08`)

**Status:** the code is ready for review. **Nothing has run in Google Cloud,** so `done_when` isn't met: that needs the owner's steps
below and one real pull request. One test fails on purpose until request 1 is granted. The PR waits for PR 137.

**Files changed:** `cloudbuild.yaml`, `scripts/merge.sh`, `tests/cloudbuild/t1.py`, `tests/cloudbuild/test_cloudbuild.py` (new); this log.

**What it does**
- `cloudbuild.yaml`: checks that it is the right project, trigger, repository, account and commit, with no extra file; builds with the pinned
  BuildKit and pushes; refuses an index, a wrong label, or a digest that differs from an earlier build of the same commit; runs T1 in the
  pushed image; saves the report; and only then passes or fails.
- T1 runs with `--network none`: the pull request's code can't reach the build's Google token.
- The report goes to `gs://strathe-results/results/ci/<sha>/<build id>/`. One folder per build: a second build of a commit may not overwrite
  the first (`ifGenerationMatch=0`, and the bucket's retention).
- `tests/cloudbuild/t1.py` runs all 16 parts even after a failure, and names every skipped pytest test and its reason in `t1.json`.
- `scripts/merge.sh [--check] <PR>` is for the owner. It refuses unless `strathe-t1 (strathe-ci)` from GitHub app 10529 is `completed` and
  `success` on the exact head, then merges with `--match-head-commit`. It is a procedure, not enforcement.

**Sources, read on 26 Dec 2026**
- App 10529 is Google Cloud Build: <https://api.github.com/apps/google-cloud-build>.
- The check's name, `<trigger> (<project>)`: not in Google's pages. Seen on real pull requests of google/osv.dev, google/oss-fuzz and
  google/clusterfuzz. They also end as `neutral`, so only `success` counts.
- Price of `E2_HIGHCPU_8`: $0.0156 a minute (<https://docs.cloud.google.com/build/pricing>). The 90-minute limit caps a build at $1.41 of
  the credit. Google's 2,500 free minutes a month are for `e2-standard-2` only.
- Step image: `docker.io/library/docker:29.10.2-cli`, digest from Docker Hub. Its Dockerfile installs git and buildx. I haven't downloaded it.

**Tests:** 75 in `tests/cloudbuild`; the steps' real scripts and `merge.sh` run in a shell with stand-ins for docker, git, wget and gh.
**Rule 7:** 68 broken copies of `cloudbuild.yaml`, `t1.py` and `merge.sh`, one change each; the tests catch all 68. Two weren't caught at first (object names
  sent unescaped, and a head that isn't a commit), so I sharpened those two tests.

**Tried on the PC** (exploratory, plan rule 9)
- T1 in the image of `222ffca` with this branch's files, no network, 8 CPUs, 8 GB (no memory kill; one reading showed 4.7 GB): about 28 minutes.
  Calibration 1,853 tests, 0 failed, 58 skipped; fleet 143, proofs 231, projects 259 and billing_stop 15 passed; the four smoke runs, the
  plan's hash, the statistics lint, the registry and the task list passed. **T1 as a whole failed,** for the reasons in the requests.
- That run predates two changes: `archive` now uses its own runner, and a test helper was fixed. I repeated those two parts afterwards:
  `tests/` without the outdated file, 411 passed and 1 failed (request 1); `archive`, 10 failed and 6 skipped (request 4).
- The push commands, with the pinned BuildKit, a tiny image and a stand-in registry: a second build gave the same digest, and the earlier
  tag was found.
- The upload, with busybox `wget` and a stand-in server: a second write is refused. This `wget` cuts a file at its first zero byte (300,000
  bytes arrived as 6), so the step refuses such a file.

**Requests to the orchestrator**
1. **`toolchain.lock` and `tests/packaging/test_packaging.py` in T0-08's files.** §2c wants the step image in the lock. Add
   `[cloud_build_step]` with `image = "docker.io/library/docker:29.10.2-cli"` and
   `digest = "sha256:cc8dfc3346c62e18fef4a763004e6a4a09edbe23c2796b5a531bc416fea27439"`; the packaging test must then leave that entry out of
   its comparison with the Dockerfile, as it does for BuildKit. `test_the_step_image_is_in_the_toolchain_lock` fails until then.
2. **`calibration/arena.py:346` names `CurrentConfig`, which isn't defined or imported** (ruff F821). T1's `ruff` part fails until its owner
   fixes it. T1 runs ruff's E9, F63, F7 and F82 rules; its default rules report 3,173 findings today, which is a separate decision.
3. **`tests/test_dynamics_regressions.py`** stops pytest in `tests/`. T0-23 deletes it.
4. **The image has no `git`,** and it can't be installed without a pinned source. 10 tests of `scripts/archive/test_archive_copy.py` and 18 of
   T0-23's `tests/ci` need it, and 6 archive tests need rclone. Both files test tools that never run in the image, and T0-23's check on GitHub
   runs both. Proposal: T1 leaves these two out, by name, and says so in its report. I haven't done it: it takes tests out of T1.
5. **`infra/projects` must learn the new account, roles and service,** or `check.py` fails after the owner's steps.
6. **Type checks:** I propose mypy. It needs `pyproject.toml` and `uv.lock`, so a task of its own.
7. **Which check decides after this?** `strathe-t1` has no datasets, so it skips 58 calibration tests where GitHub's `test` skips 21. Should
   `merge.sh` also require GitHub's `test`? The plan names only `strathe-t1`, so it doesn't now.

> **REPLACED on 26 Dec 2026: don't follow this list.** Its comment control would start a paid build on every push to a pull request. Use the list in the entry "T0-08 · Finding 2 (git in the
> image), the cost record, and T1 in the new image", under "The owner's steps, after the merges of T0-08, T0-25 and A-097", with `--comment-control=COMMENTS_ENABLED`.

**The owner's steps, after the merge and request 5** (not run or tested by me; compare them with `gcloud ... --help` first)
1. `gcloud services enable cloudbuild.googleapis.com --project=strathe-ci`
2. `gcloud iam service-accounts create sa-build --project=strathe-ci`
3. Three roles for `sa-build@strathe-ci.iam.gserviceaccount.com`, and no others: `roles/logging.logWriter` on the project;
   `roles/artifactregistry.writer` on the repository `strathe` in `us-central1`; `roles/storage.objectCreator` on `gs://strathe-results`, with
   the condition `resource.name.startsWith("projects/_/buckets/strathe-results/objects/results/ci/")`.
4. In the console, connect the GitHub repository to Cloud Build in `strathe-ci`, region `us-central1`, and only that repository.
5. `gcloud builds triggers create github --name=strathe-t1 --project=strathe-ci --region=us-central1 --repo-owner=AbdoulayeSeydi
   --repo-name=strathe --pull-request-pattern='^main$' --comment-control=COMMENTS_ENABLED_FOR_EXTERNAL_CONTRIBUTORS_ONLY
   --build-config=cloudbuild.yaml --service-account=projects/strathe-ci/serviceAccounts/sa-build@strathe-ci.iam.gserviceaccount.com`
   **Keep the comment control:** the repository is public, so without it anyone's pull request could run code as `sa-build` and use the credit.
6. Show that it works: on one PR, `scripts/merge.sh --check <PR>` refuses before the build ends, refuses a failing head, and accepts a passing one.

**Limitations**
- Only a live build shows the trigger, the accounts, the registry login, the push of a commit built before, the time and the cost.
- Someone who can push a branch can change `cloudbuild.yaml` in it, so a pull request that touches this task's files needs a careful review.
- The golden `stand_in` subset doesn't exist yet (Phase 4). No test is marked `slow` or `proof`; the whole of `proofs/` runs.

**Plan references:** §2 rule 6, §2a, §2c (A-043, A-047, A-056), A-040, A-060, A-090, A-091, §14 #9; Phase 0 step 7. No P-check is claimed.

## 2026-12-26 · Independent run of PR 136 (T0-14A) at `d9208f5`: passed

A clean detached worktree at the exact head, on the PC (Windows, Python 3.13). I wrote none of this code.
- `python -m pytest tests/archive_pull -q`: 175 passed, 0 failed, 0 skipped.
- `python tests/archive_pull/mutations.py`: 116 of 116 breaks noticed, exit 0.

I ran the tests; I didn't review the code. The tests use stand-ins on this PC, not the drive or Google Cloud.

## 2026-12-26 · T0-08 · Fixes for the review of head 1408e7d

**Status:** finding 1 and request 1 are done. Finding 2 (git in the image) waits for the owner's yes to a download. Nothing has run in Google Cloud.

**Files changed:** `scripts/merge.sh`, `tests/cloudbuild/test_cloudbuild.py`, `toolchain.lock`, `tests/packaging/test_packaging.py`, this log.

**Finding 1, `merge.sh` also requires GitHub's `test`:** the same function now checks both: the name, the app, the exact head, `completed` and
`success`, and that GitHub listed every run. App 15368 is GitHub Actions (<https://api.github.com/apps/github-actions>). GitHub's real answer for
PR 137's head has the form the script expects: one run, `test`, app 15368, completed, success.

**Request 1:** the step image is in `toolchain.lock`. `tests/cloudbuild` compares it with `cloudbuild.yaml`; the packaging test takes out only that
entry and BuildKit, and still compares every other one with the Dockerfile.

**Tests:** `tests/cloudbuild` and `tests/packaging`: 119 passed, 0 failed, 0 skipped (PC, Windows).
**Rule 7:** 26 broken copies of `merge.sh` and `toolchain.lock`, all caught. They include: `test` not required, `strathe-t1` not required, `test`
from any app, a refusal that is ignored, the step image missing from the lock or another version, and an extra image nobody uses.
The 49 broken copies of `cloudbuild.yaml` and `t1.py` weren't repeated: neither file changed, nor the tests that cover them.

**Finding 2, what the download would be:** git 2.47.3-0+deb13u1 and the 30 packages it needs that the image lacks, without recommended ones:
31 packages, 23.6 MB, by the sizes on packages.debian.org today; plus the snapshot's package lists. The snapshot's versions may differ slightly.
Showing that two builds give one digest also means building the whole image again, about 640 MB, because I removed that cache.

**Still missing from T1, as the plan requires them:** type checks (T0-24) and the golden `stand_in` subset (Phase 4).

## 2026-12-26 · Independent run of T0-23 at `a626607`: passed

A clean detached worktree at the exact head of `agent/data-t0-23`, on the PC (Windows, Python 3.13). I wrote none of this code.
`python -m pytest tests/ci -q`: 96 passed, 0 failed, 0 skipped.
I ran the tests; I didn't review the code. GitHub's run on the PR is the first one of the Linux job.
In the official image, which has no `git`, 18 of these tests fail today; T0-08's finding 2 (git in the image) is the fix.

## 2026-12-26 · Independent run of PR 140 (T0-21) at `be96735`: passed

A clean detached worktree at the exact head, on the PC (Windows, Python 3.13.5). I wrote none of this code. The head of `agent/data-t0-21` was still `be96735`.
- `python -m pytest proofs -q`: 231 passed, 0 failed, 0 skipped.
- `python proofs/plan_manifest.py`: ok, `ae575106cd64f53713380aceb00a19cf923f684d64e3a8d0145ee2990ce2e550`. `sha256sum` gives the same for the file and for
  the version in Git (383,378 bytes).
- `python proofs/stats_lint.py`: ok, 176 uses in 47 files, 0 not in the baseline.

## 2026-12-26 · T0-08 · Finding 2 (git in the image), the cost record, and T1 in the new image

**Status:** the code is ready for review. T1 can't pass yet: see request 1 below. Nothing has run in Google Cloud.

**Files changed:** `Dockerfile`, `toolchain.lock`, `cloudbuild.yaml`, `tests/cloudbuild/`, `tests/packaging/`, this log. `main` at `c3a974b` is merged in.

**git in the image** (owner inbox #7, point 2)
- `toolchain.lock` lists all 31 packages with name, version, size and SHA-256: 23,649,548 bytes. They come from snapshot.debian.org at
  `20261218T000000Z`, the day the base image was made from, and the hashes from Debian's signed package lists.
- apt checks Debian's signature; only the lists' expiry is off. Before anything is installed, every file is compared with the lock. One
  file more, less or different stops the build. What apt leaves behind is removed in the same step.
- **Tried for real:** with one digit of git's hash changed, the build stopped with "the packages aren't those in toolchain.lock".

**Two builds, one digest:** `sha256:b3bd48c5fd129a633ebb516c63f88c304f8823f714e8c11d86c3a59ccf182964`, from the build step's own script, in the pinned
step image and with the pinned BuildKit, written to a file instead of the registry. **The second wasn't a full rebuild:** the final stage, git included,
was built twice; the stage with the Python packages came from one uncached build of the same day. That stage didn't change since T0-06, where two
uncached builds gave one digest. The files were those of `f73105d`; the label named its parent `d9418dd`, because my trial script passed that.

**The step image, for real:** `docker:29.10.2-cli` runs the `commit` and `image` scripts. The first accepts the right commit and refuses another
commit and an extra file. The registry login, the push and the report's upload were tried only with stand-ins.

**Cost record** (point 3): `build.json` has the minutes since the first step, the cost at $0.0156 a minute, and what that leaves out. The price stands
next to the machine type in `cloudbuild.yaml`. A missing start time fails the report step.

**T1 in the new image** (no network, 8 CPUs, 8 GB, no memory kill, 26 minutes, code of `f73105d` with the runner of `3b327ec`; exploratory, plan rule 9)

| Part | Result |
|---|---|
| plan_manifest, stats_lint, registry_check, agent_tasks, four smoke runs | passed |
| proofs, billing_stop, projects, fleet | 231, 15, 274 and 143 tests: 0 failed, 0 skipped |
| calibration | 1,853 tests: 0 failed, 58 skipped: 39 for data, 8 for Docker images or tools of simulators, 8 for `lcm`, 3 for other systems |
| repository | **failed** on `tests/test_dynamics_regressions.py`, which T0-23 has since deleted. Run again with the code after the merge: 711 passed, 0 skipped |
| ruff | **failed**: `CurrentConfig` in `calibration/arena.py`, which is T0-20's |
| archive | **failed**: 0 tests failed, 6 skipped for lack of rclone, and its runner ends with an error if anything is skipped |

**Found on the way:** two tests of T0-23 ask git which files the repository has, and the image has no `.git`. T1 now gives its copy of the code a git index of
exactly the image's files, without a commit. The image holds the same 884 files as the commit. All 96 tests in `tests/ci` pass there.

**Tests:** `tests/cloudbuild` 92 and `tests/packaging` 42 passed, 0 skipped (PC, Windows); both also pass in the image, inside the 711.
**Rule 7:** 160 broken copies, and the tests notice every one:
- 37 of the new parts: 29 of the `Dockerfile` and `toolchain.lock` (`trusted=yes`, unauthenticated packages, another mirror, hashes not compared,
  installing before the check, no fixed date, leftovers kept) and 8 of the cost record. Two went unnoticed at first, so I sharpened two tests.
- 3 of T1's git list: files left out, no list, a commit added.
- 75 of `cloudbuild.yaml`, `t1.py`, `merge.sh` and `toolchain.lock`, and 45 of the packaging files: the earlier ones, repeated on the current files.

**Requests to the orchestrator**
1. **`archive` can't pass without rclone.** You allowed its 6 tests to skip, but the runner counts a skip as a failure, on purpose. I haven't changed
   that. I propose rclone 1.74.3 in the image, pinned by the SHA-256 that T0-23 already uses in `tests.yml`; that needs the owner's yes to the
   download. Or T1 leaves `archive` out and says so, since GitHub's `test`, which `merge.sh` also requires, runs it with rclone.
2. **T0-25's PR waits for the user's yes on the PC,** asked for since about 16:35 EST. The branch is still at `a305787`.
3. **T0-11:** noted that `md5` is required for every output and log in the job manifest.

**The owner's steps, after the merges of T0-08, T0-25 and A-097. They replace all steps in my first T0-08 entry**
1. `python3 infra/projects/apply.py`, read it, then `--apply`, then `check.py`. This makes `sa-build` with its three roles. Send me any FAIL line.
2. In the console, connect the GitHub repository to Cloud Build in `strathe-ci`, region `us-central1`, and only that repository.
3. `gcloud builds triggers create github --name=strathe-t1 --project=strathe-ci --region=us-central1 --repo-owner=AbdoulayeSeydi
   --repo-name=strathe --pull-request-pattern='^main$' --comment-control=COMMENTS_ENABLED
   --build-config=cloudbuild.yaml --service-account=projects/strathe-ci/serviceAccounts/sa-build@strathe-ci.iam.gserviceaccount.com`
   **`COMMENTS_ENABLED` matters:** without it every push starts a paid build, and anyone's pull request could run code as `sa-build`. Only the owner's
   session asks for a build (owner inbox #7). Not run by me; compare it with `gcloud builds triggers create github --help` first.
4. Show that it works: on one PR, `scripts/merge.sh --check <PR>` refuses before the build ends, refuses a failing head, and accepts a passing one.

**Still missing from T1, as the plan requires them:** type checks (T0-24) and the golden `stand_in` subset (Phase 4).
**Plan references:** section 2c, A-043, A-047; decision #17. No P-check is claimed.

## 2026-12-26 · T0-08 · rclone in the image, a complete build, and T1 passing in it

**Status: ready for review, but one more build is due** (last paragraph). It answers the three points of the review of `010a198`. `main` at `c195028` is merged in, with T0-20.

**Files changed:** `Dockerfile`, `toolchain.lock`, `tests/packaging/test_packaging.py`, this log.

**1. rclone, pinned**
- `toolchain.lock` has a table `[rclone]`: version 1.74.3, the address of the GitHub release file, 29,254,672 bytes, SHA-256 `dbee7ccd7a5d617e4ed4cd4555c16669b511abfe8d31164f61be35ac9e999bd2`. The
  hash is the same in rclone's own list (<https://downloads.rclone.org/v1.74.3/SHA256SUMS>, read 26 Dec 2026) and in `tests.yml`.
- A stage of its own downloads it with BuildKit's `ADD --checksum`, compares size, hash and version with the lock **before opening it**, takes out only the program, and runs `rclone version`.
  Only `/usr/local/bin/rclone` goes into the image (78,778,530 bytes, mode 755).
- **Tried for real:** a wrong size stops the build with "rclone isn't the file in toolchain.lock"; a wrong hash stops it with BuildKit's "digest mismatch".
- `test_nothing_unpinned_is_fetched_during_the_build` banned every `ADD`. It now allows exactly this one line, equal to the lock, and still nothing else.

**2. One complete build from nothing,** at commit `7077d5a`: a new builder with an empty cache, `--no-cache`, the script of `cloudbuild.yaml` with the output to a file instead of the registry.
Digest `sha256:7adaf862211e34d6afa631d0505f38a38fac6b77a13196f24d5311d7a567ebe7`. The label names that commit.

**3. T1 in that image** (`docker run --network none`, 8 CPUs, 8 GB, 31 minutes, no memory kill; exploratory, plan rule 9): **exit 0, all 16 parts passed.**

| Part | Result |
|---|---|
| plan_manifest, stats_lint, registry_check, agent_tasks, ruff, four smoke runs | passed |
| archive | 0 failed, 0 skipped |
| proofs, repository, billing_stop, projects, fleet | 231, 975, 15, 347 and 143 tests: 0 failed, 0 skipped |
| calibration | 1,863 tests: 0 failed, 58 skipped: 39 for data, 8 for `lcm`, 8 for simulators' images or tools, 3 for other systems |

**Tests on the PC:** `tests/packaging` 52 (10 new) and `tests/ci` 96, together 148 passed; `tests/cloudbuild` 92 passed; 0 skipped.
**Rule 7:** 21 broken copies of the rclone step, all noticed. One wasn't at first (the program not executable, which Windows can't show by running), so I added a check of the instruction.
The 74 earlier copies of the packaging files, repeated on the current ones: all noticed.

**Not tried for real, as before:** the registry login, the push and the report's upload. They need Google Cloud.

**The final build.** PR 148 changes files that are in the image, and both branches add to this log. So after its merge I merge `main` here, and the new head has another label and another digest. The build at
that head is the one to compare with the independent run. A log can't hold the digest of its own commit, so the digest goes into one more commit that changes only this file; **the independent
run builds the commit that the log names,** and `git diff <that commit> HEAD --stat` must show only `AGENT_LOGS/platform.md`.
**Plan references:** section 2c, A-043, A-047, A-097. No P-check is claimed: P-0.8 needs the builds in the cloud.

## 2026-12-26 · T0-08 · The final build, at `b1f0d24b8dae9eb542de402217a688a281915bb1`

**Status: complete, for the independent run.** `main` at `44b2a53` is merged in (PRs 147 and 148). After the commit above, only this log changed: `git diff b1f0d24 HEAD --stat` shows only
`AGENT_LOGS/platform.md`.

**The build to compare with:** commit `b1f0d24b8dae9eb542de402217a688a281915bb1`, digest

`sha256:87bea5bdefee310e2a9a3a51a29e42214f4c6a74909e1612131d7498fd6d9554`

- Complete, from nothing: a new builder with an empty cache and `--no-cache`; no step came from a cache; under 5 minutes. PC, `linux/amd64`, BuildKit v0.35.2 as pinned in `toolchain.lock`.
- It used the `commit` step's script and the `image` step's build command in the pinned `docker:29.10.2-cli`. Only the output differs: a file, not the registry.
- **For the independent run (data-engineer):** a clean checkout of exactly that commit with LF line ends; a new builder made with the image in `toolchain.lock`; `--no-cache`; and the build arguments, `--provenance=false`,
  `--sbom=false` and `rewrite-timestamp=true` as in `cloudbuild.yaml`, with `COMMIT_SHA` that commit. It downloads about 665 MB, which needs the user's yes on the PC. The digest is in `containerimage.digest` of the metadata file.

**T1 in that image** (`--network none`, no memory kill; exploratory, plan rule 9): **all 16 parts passed.** I ran T1's own `main()` in two containers at the same time, calibration in one (8 CPUs, 8 GB) and the other
15 parts in the other (6 CPUs, 6 GB), to save time. The build itself runs them in one.

| Part | Result |
|---|---|
| plan_manifest, stats_lint, registry_check, agent_tasks, archive, ruff, four smoke runs | passed; archive: 0 skipped |
| proofs, repository, billing_stop, projects, fleet | 231, 1,067, 15, 400 and 143 tests: 0 failed, 0 skipped |
| calibration | 1,863 tests: 0 failed, 58 skipped, the same ones for the same reasons as at `7077d5a` |

**On the PC,** after the merge: `tests/packaging` 52, `tests/ci` 96, `tests/cloudbuild` 92, `infra` 415, `proofs` 231, `tests/coordinator` 92 passed; 0 failed.

**The outdated list of owner's steps** in my first T0-08 entry is now marked as replaced, at its top.

**Not proven until the first build in Google Cloud:** the trigger, the registry login, the push, the report's upload, the cost, and that `cloudbuild.builds.create` is enough (A-098).
**Plan references:** section 2c, A-043, A-047, A-097, A-098. No P-check is claimed.

### T0-08, addition: `main` at `4082c14` merged in after T0-11C (PR 153)
- The only conflict was the end of this log. Both sides' entries are kept.
- **The image's digest still belongs to `b1f0d24`,** and the independent build is of that commit. Since then the branch has gained T0-29, T0-30, T0-11A and T0-11C from `main`, and log entries. None of them
  changes `Dockerfile`, `toolchain.lock`, `uv.lock` or `pyproject.toml`.

### T0-08, the independent build of `b1f0d24` gave another digest: cause confirmed and fixed (27 Dec 2026)
**The digest `sha256:87bea5bd...` is withdrawn.** The data-engineer's build of the same commit gave `sha256:772ec1ff...` (`7f031b7`).

**Cause, confirmed in my own image and checkout.** In my code layer, 1,014 of 1,024 entries have the commit's time and 10 folders have 21:13:53 or 21:13:54 UTC, from before the commit. My builds used one clone that I had moved
from commit to commit, not a fresh one: git wrote every file again and kept those 10 folders. **I called it a clean clone in this log. Its content was clean, its dates weren't.** `rewrite-timestamp` only moves dates that are
later than the commit back to it. An older date stays, of a file as well as of a folder. Section 2c asks for every date to be the commit's, so the `Dockerfile` didn't do what the plan says.

**Fix, in the `Dockerfile`, so it holds for every caller:** the code enters through a stage of its own, `source`, which sets the date of every file, folder and link to `SOURCE_DATE_EPOCH`. The final stage copies from there.

**Shown with BuildKit 0.35.2.** The new lines, taken from the `Dockerfile` itself, on the pinned base image, with `--no-cache` (only the pinned images came from the cache; nothing was downloaded). The code of `b1f0d24` in four checkouts:

| Dates in the checkout | New lines | Old line |
|---|---|---|
| today, after the commit | `5c4434e1...` | `23e89e13...` |
| all 1 January 2020 | `5c4434e1...` | `b7c4ff4b...` |
| all 1 January 2035 | `5c4434e1...` | `23e89e13...` |
| another date for each entry, from 2020 on | `5c4434e1...` | `fe1f070f...` |

In the new layer all 1,024 entries have one date; in the old one, 552 dates. These are digests of a small trial image with only the base and the code, not of the official image.
**BuildKit's cache doesn't look at dates.** Two builds that share a cache can agree for that reason alone, so a comparison only counts with `--no-cache`, as `cloudbuild.yaml` has it.

**Tests:** `tests/packaging` 55 passed (3 new), on the PC and on Linux with Python 3.14, where links are tested too. They run the `Dockerfile`'s own line on trees with old, new and mixed dates. `tests/cloudbuild` 92, `tests/ci` 125,
`proofs` 231 passed.
**Rule 7:** 18 broken copies of the `Dockerfile` (no dates set, files only, folders only, links followed, only newer dates, an error ignored, the old `COPY` back, and others), all noticed on Linux.

**Still to do, on this commit:** my complete build and its digest, GitHub's full check, the orchestrator's review, and a new independent build. The two complete builds must start from a fresh clone and from an older checkout.

## 2026-12-27 · T0-08: my complete build of `5076da6` (branch `agent/platform-log`, so that PR 151 stays as it is)
**Digest: `sha256:e3ccc83de2f95e3e706836cfae0d03e1a55959f7bc6d109916a1684e60682ad2`.** I logged it before reading any result of the data-engineer's build. PC only, exploratory (plan rule 9); the user said yes to the download in my chat.
- **How:** 00:30:08 to 00:35:07 EST, a new empty builder from the pinned BuildKit, `--no-cache`, 0 cached steps, the build command of `cloudbuild.yaml` with a file as output.
- **From an old checkout, on purpose:** the clone of the withdrawn build, moved forward by git. 1,000 of its 1,032 files and folders were older than the commit (2026-12-27 05:27:55 UTC).
- **In the image:** all 1,032 entries of the code have the commit's time, owner 0:0 and mode 0755. No entry in any layer is later than the commit.

**The independent build gave the same digest** (the data-engineer's, from a fresh clone, `e54676d`). Domain: two builds on one PC on one day. Google Cloud, another machine and another day are P-0.8 (T0-09).

**T1 inside this image: all 16 parts passed** (27 Dec 2026, 00:38 to 01:08 EST; `--network none`, no memory kill; exploratory, plan rule 9). T1's own `main()` ran in two containers at the same time, calibration in one (8 CPUs, 8 GB) and the other
15 parts in the other (6 CPUs, 6 GB).
- **Tests, 0 failed:** calibration 1,805 passed and 58 skipped of 1,863; repository 1,784; projects 400; proofs 231; fleet 143; billing_stop 15. The ten other parts (six checks, the archive test among them, and four smoke runs) ended with exit code 0.
- **The 58 skips:** 39 need a dataset that isn't in the image, 8 need `lcm`, 8 need Gazebo or Stonefish parts, 2 run only on macOS and 1 only on Windows. So T1 in the image shows nothing about those.

## 2026-12-27 · T0-11E: `main` (`8b37a4f`) merged into `agent/platform-t0-11e`, new head `42cab9b`
Only `platform.md` conflicted; both sides' entries are kept (no line lost, compared by a script). `services/coordinator/` and `tests/coordinator/` are identical to `2381a0f`.
**Rerun on the merged code** (PC, Windows, Python 3.13): `tests/coordinator` 299 passed. Also `tests/jobs` 548, `tests/task` 93, `tests/packaging` 55, `tests/cloudbuild` 92, `tests/ci` 125 and `proofs` 231. 0 failed, 0 skipped.
Logged here, on `agent/platform-log`, so that the head stays `42cab9b`. T0-11G stays as it is until T0-11E is merged.

## 2026-12-27 · T0-11G: `main` (`29b34d6`) merged into `agent/platform-t0-11g`, new head `deedbb5`
Only `platform.md` conflicted; both sides' entries are kept (no line lost, compared by a script). The runner and its tests are identical to `b857814`, and no line of `main` is removed.
**Rerun on the merged code** (PC, Windows, Python 3.13): `tests/runner` 135 passed; `tests/coordinator` 299, `tests/jobs` 548, `tests/watchdog` 43, `tests/ci` 125. 0 failed.

## 2026-12-27 · Independent run of T0-11J (A-101) at `d1cd8c7`: the tests pass; two points need a sentence in the text
**Tests** (PC, Windows, Python 3.13): `proofs` 231, `tests/ci` 125, `tests/jobs` 548 passed; 0 failed. My own count of the committed plan: 404,788 bytes, SHA-256 `364fb00e…28202`, as in the ledger. `plan_manifest.py` accepts it; it merges cleanly with `main` at `29b34d6`.
**Google's pages, read by me on 27 Dec 2026, support the text:** `approval.result.approverAccount` and `buildTriggerId` exist, both output only; a Batch job has "only one TaskGroup"; `cloudbuild.builds.create` covers creating, patching, deleting and running a trigger;
BigQuery: first 10 GiB free, then $0.000031507 per GiB-hour (× 730 = $0.0230 a month); first 1 TiB of queries free, then $6.25; at least 10 MB per table; earlier billing data are only added for the multi-regions EU and US.
**Sentences that the merged code or the plan's own permissions can't satisfy:**
1. **Medium, text. Nobody is named who starts the finalization, and the coordinator can't see its condition.** It may start only after all VMs of the first job "are confirmed gone". Listing VMs is `sa-watchdog`'s permission; the coordinators' row has none. The watchdog can't create jobs.
   Proposal: the watchdog writes "all VMs and disks gone at <time>" into the reservation, and the coordinator creates `fin-<reservation_id>` only when it reads that. The same record is what frees the runner account (T0-11I).
   **And "VMs" should be "VMs and disks":** W holds the price of N_vm sets of disks. A disk that outlives its VM, plus the finalization's own, would be one more. It's small money, but W is stated as an exact bound.
2. **Medium, text. A person has no way to "give the cost" of a resource without a price.** The same amendment says that only the coordinators and `sa-watchdog` can write there, "you included". So one snapshot or address, which never has a price in our table, would stop all reservations for good.
   Proposal: the cost is given in the coordinator's configuration, by a reviewed change, under the resource's ID.
3. **Low, text. Two sentences disagree on the slot.** Point 8 still says "when a job ends, its slot is released"; the finalization says that the slot stays taken until it has ended too. Add "and its finalization".
4. **Low, a question. The cost of an unregistered job is charged to nobody.** It is cancelled within minutes, so its VMs never reach the sweep's one hour, and its incident holds no cost. Is the weekly check meant to catch it?

**What the code has to change, shown by running the merged `watchdog.py` with its stand-ins. Not errors of the amendment:**
- **Every finalization job would be cancelled at once.** With a live reservation, `fin-<id>` was cancelled as "it has no live reservation": both places accept only names with `rsv-`, and only the first job's UID. The slot was already free (`ENDED`). Both files are T0-11I's, but its finish line doesn't name this. **Please add it, or give it a task of its own.**
- The sweep raises alerts, but writes no incident for a resource. Its `Resource` has no ID, and a name can be used again, so the record needs Google's own ID.
- `incidents/` also holds the records of unregistered jobs, which have no price either. They mustn't count as "a resource without a price".
- The reservation's transaction can only read a document by its path. Reading every open incident needs a query in the transaction, which the interface `Transaction` lacks.
- `expected_cost` and the deadline check don't count the extra round yet: T0-11K, as planned.
**Not checked:** the parts on partner data beyond reading them (no data, no code yet), and anything in a real Google project.

## 2026-12-27 · T0-11J (A-101) at `adc4ef0`: second look, no open point
Against `d1cd8c7` only the four points and what follows from them changed (3 files). My own count: 406,072 bytes, SHA-256 `5202e3b7…a176a9a4`, as in the ledger; `plan_manifest.py` accepts it; `proofs` 231 passed. `tests/ci` and `tests/jobs` weren't repeated, because none of their files changed.
1. **Who starts the finalization:** closed. The watchdog, which may list VMs and disks, writes the moment; the coordinator, which may create jobs, reads it. Each account has the permissions for its part. "VMs and disks" now stands at each place, so W's N_vm sets of disks hold.
2. **A resource without a price:** closed. The price comes through a reviewed change of the configuration, under Google's own ID.
3. **The slot:** closed; point 8 and the finalization say the same.
4. **An unregistered job's cost:** closed. The weekly check charges what no job explains, and its incident doesn't stop reservations.
For T0-11I I take over the orchestrator's note on "no finalization can start any more": only after the deadline plus the longest request timeout, and after Batch confirms that there is no `fin-<reservation_id>`; tested with one that appears late.

## 2026-12-27 · T0-11J (A-101) at `76167f2`: second look, no open point
My own count: 407,935 bytes, SHA-256 `ea255637…25840b162`, as in the ledger; `plan_manifest.py` accepts it; it merges cleanly with `main` at `29b34d6`; `proofs` 231 passed (PC, Windows). `tests/ci` and `tests/jobs` weren't repeated: only the plan, the ledger and the amendments file changed since `d1cd8c7`, where they passed.
**My four points** are still closed as I logged them for `adc4ef0`.
**The record for every job (`NO_MANIFEST.json`), read against the permissions and the merged code:**
- The coordinators' row now names creating it and reading what it needs. It is written only when nothing can commit any more, so it can't contradict a late result.
- `attempt.py` already keeps back whole runs of the finalization's requests, and one object and its bytes for the manifest. So one more run, as T0-11K adds it, covers the record's listing, reads and create.
- It is create-only, so a coordinator that stops after writing it can ask again: "exists already" is then the good answer. T0-11H has to test that.
**One small note, no new commit needed:** to write `cancelled` and its reason, the coordinator reads `cancellations/`, which its row doesn't name (it names `incidents/`). The permission is there, because Firestore's is for the whole database. It can be added with the next amendment.
**For T0-11I I take over:** the reservation isn't closed until a manifest or this record exists.

## 2026-12-27 · Break hunt on the merged `services/watchdog/watchdog.py` (`main` at `29b34d6`): 1 medium and 3 low findings
**Searched for:** a state in which money is spent, but a complete run (with a heartbeat) cancels nothing and raises no alert.
**How:** every combination of 7 job states, 7 reservation states, 3 UID cases, with and without a cancellation record, cancelling possible or refused, and 3 times (1,764); and of 5 kinds of resource, 5 labels, 3 attachments, 5 ages, 3 types and 2 sizes (2,250). It uses T0-12A's stand-ins, so it shows the rules, not Google's behaviour. Then each finding was replayed alone. No code changed.
1. **Medium: a cancellation that the watchdog didn't ask for is never checked.** A job in `CANCELLATION_IN_PROGRESS` or `DELETION_IN_PROGRESS` skips the deadline and the ceiling, and `slow` speaks only if there is a record under `cancellations/`. Only the watchdog writes one.
   So if a person cancels or deletes a job in the console and that gets stuck, nothing is said. Replayed to 72 h past the deadline: 1,062 runs, 0 alerts, 1,062 heartbeats, while the VM ran on. With the test job's 10 VMs that is 10 × $19.74 = $197.40, against W = $39.18.
   The control is right: the same job cancelled by the watchdog raises "slow cancellation".
   **Proposal:** for a stopping job without a record, write one, with the reason "not asked for by the watchdog" and the time it was first seen, or its deadline if that is earlier. Then `slow` works as it is.
2. **Low: two resources with one name count as one.** Names are unique only in a zone, and the alert's key and the report use kind and name. With a sink that tells the same key once, as the contract allows, a 5,000 GiB disk at $850 a month stayed hidden behind a 10 GiB one. **Proposal:** Google's own ID in both, which A-101 needs anyway.
3. **Low: a disk of unknown size is reported as "$0.00 a month".** `Resource.size_bytes` is 0 if the adapter doesn't fill it. Once the coordinator charges by this price (A-101), it would charge nothing. **Proposal:** a size of 0 has no price, so a person must give it.
4. **Low: a resource with a creation time in the future is never reported.** A VM dated 30 days ahead: 100 runs, no alert, 100 heartbeats. It needs a wrong clock or a mistake in the adapter. **Proposal:** a creation time more than a few minutes ahead is an error, which stops the heartbeat.

**No gap found:** every other state past its deadline is cancelled, raises an alert or has no heartbeat, also a job state that Google doesn't have today. A failed lookup never passes as a complete run.
**For T0-12's adapters:** the ceiling sees only what `attempts(job)` shows. If Batch's task records leave out a VM that starts but never gets to its task, a boot loop costs money that only the deadline stops. The first real job should show it.
**I propose to fix all four in T0-11I,** which changes this file, each with a test that fails on today's code.

## 2026-12-27 · Independent run of T0-09A at `116a541`: the rules hold, but five kinds of input still get a pass that I would refuse
**Its tests** (PC, Windows, Python 3.13): `tests/proofs` 166 passed, `tests/ci` 125 passed, 0 failed, 0 skipped.
**My own inputs,** in Google's form (times with nine digits, a build's `name` with its region, `tags`): 25,000 random lists of 0 to 5 builds against the rule written again by me: 2,946 pass, 13,086 not enough evidence, 8,968 fail; **no difference.** The limits are exact: 11:59 h apart isn't enough, 12:00 h is.
**114 mechanical changes** (each check, each part of it and each condition, without the data-engineer's own list of broken rules): 110 noticed. The other four don't change a verdict (the start line, an empty note, and two checks behind which the exit code 2 stands).
**A build that could disprove P-0.8 is passed over, and the answer is `pass`.** Each beside two good builds:
1. **Medium: a build with the status `SUCCESS`, no record, and the explanation "no digest".** Our build succeeds only after it has pushed an image and saved its record. So such a build did give a digest, and its record was lost or not copied. **Proposal:** for `SUCCESS`, `null` is refused.
2. **Medium: another trigger's build whose commit isn't shown.** The program refuses this for our trigger, because Google doesn't say that the list shows `COMMIT_SHA`, but takes the same silence elsewhere as "it has none". If the trigger is ever deleted and made again, its ID changes, and the older builds fall under this.
   The same holds if only `REVISION_ID`, or the commit in `sourceProvenance`, names ours. The note does name the build, but the verdict is a pass. **Proposal:** only a build without any `buildTriggerId`, and whose text holds our commit nowhere, may stay out.
3. **Medium: exactly 50 builds with "limit": 1000.** The limit is typed by hand. If the command ran without `--limit`, Google cuts the list at 50 (its page, read by me today), and the field hides it. **Proposal:** refuse exactly 50, and say to export again after the next build.
4. **Low: the region isn't compared with the builds.** A list said to be of `europe-west1` or `global`, whose builds are named `…/locations/us-central1/…`, passes. **Proposal:** compare them.
5. **Low: `uncached` can be fooled** by `--no-cache --no-cache=false`, and doesn't see `docker image build` or `docker buildx bake` beside the one build. Our build file has none of these, and it is reviewed. **Proposal:** refuse any other word that starts with `--no-cache`, and those two commands.

**What no list can show, and a second source that can:** a filtered list (only `SUCCESS`, say) looks complete. But `cloudbuild.yaml` pushes the image **before** it compares the digests, so a build that disproves P-0.8 leaves its image in our registry, with the commit in its label `org.opencontainers.image.revision`.
**Proposal for the orchestrator:** the owner's session also exports the digests in the registry with that label, and every digest of this commit must be the same one. It needs no change to the build. It doesn't show a build that ended before its push.
**No P-check is claimed; no real build was judged.**

## 2026-12-27 · Break hunt on `services/task/attempt.py` and `storage.py` at `b7cf8c5`: no false commit; one medium and six low findings
No code was changed. PC, Windows, Python 3.13, with the test's stand-in for storage.
**What held.** A task with 17 requests. A whole second attempt runs before or after any one of them, while the first has a fault at any request: the answer lost, a passing failure, storage gone from there on, or the VM killed.
Then a clean third attempt. With the same bytes in both attempts, and with different ones: 5,110 schedules.
- Never two attempts that say "committed", never a commit with a wrong or missing file, never exit 0 with bytes other than the committed ones, never more requests than reported. The clean retry always ended with 0.
- One thing came up, in 20 schedules: finding 4.
- The search notices each of five deliberate breaks. Its first version missed three, because both attempts wrote the same bytes and it didn't ask how a single fault ends; I corrected that. A run of all five at once with 50 processes crashed; I didn't see the cause, and with 10 processes all five finished.
- **Not covered:** three attempts at once, two faults in one attempt, checkpoints that differ, real Cloud Storage.

**Findings**
1. **Medium: a retry after the commit can fail a job whose task is done.** `needed()` counts one Class B request for COMPLETE.json and one for each input. But a retry after the commit reads **each output** (`verify_commit`), and the loser of a race reads COMPLETE.json a second time.
   Shown with a definition that the validator accepts (but for the made-up machine): 1 input, 30 outputs, a share of 10. The first attempt commits with exit 0, the retry ends with **41**, which Batch doesn't retry. Google: "A Batch job fails when at least one of its tasks fails" ([page](https://docs.cloud.google.com/batch/docs/automate-task-retries), read today).
   With a share of exactly `needed()`, it already happens with 1 input and 2 outputs. The finalization still gives a manifest, so no result is wrong, but the check before the start promises something that isn't so.
   **Proposal:** Class B needed = the larger of (1 + inputs + 1 for the race, + 2 for a checkpoint's two reads) and (1 + outputs).
2. **Low: a folder of more than 1,000 files** needs one Class A request for each page of its listing; `needed()` counts one. 1,000 files pass, 1,001 end with 41, after start.json instead of before it. **Proposal:** count pages, as `finalize_requests` does.
3. **Low: the work can end the attempt with any exit code by raising `Stop`.** `Stop(0)` gives exit 0 without a commit, `Stop(50001)` one that Batch may retry. `sys.exit(0)` is caught for just this reason. The finalization refuses the missing commit, so nothing false is published. `KeyboardInterrupt` leaves `run_task` as an exception, without end.json.
   **Proposal:** a `Stop` from the work keeps its code only if storage or the deadline raised it; anything else is `FAILED`. And exit 0 only after a commit was made or verified.
4. **Low: committed, but exit 45.** If COMPLETE.json is stored and storage then fails for all five tries, the task is committed and exits 45. The job fails in Batch; the manifest says `45, committed`. Refusing is the safe side. **Proposal:** no change to the code, but one sentence in the docstring, and T0-11H finalizes by what is in the bucket, not by Batch's state.
5. **Low: a commit with another seed is accepted on a retry** (exit 0). The race compares the seeds, and the finalization refuses it, so the retry is the only place that says nothing. **Proposal:** compare it there too.
6. **Low: after `disarm()` nothing ends the process.** end.json is sent afterwards: one that hung for 3 s ran past a deadline 1.5 s away. A thread that the work leaves behind keeps the process alive past the deadline too. Batch's own time limit still ends both.
   **Proposal:** keep the timer until end.json is written, with a fixed time for that last request; and the program that Batch starts ends with `os._exit` (T0-13).
7. **Low: nothing on the disk is removed between attempts.** Four attempts that failed left four folders. If Batch retries on the same VM, the disk must hold inputs and outputs `max_retry_count` + 1 times; I found no page of Google's that says whether it does. **Proposal:** a new attempt removes the folders of earlier ones of its own task, or the disk's size counts them.

**Also:** if `say` fails after the commit (standard output closed), `run_task` raises. The commit stands, and a retry finds it.
**No P-check is claimed.** My tools are in my scratchpad, not in the repository.

## 2026-12-27 · Break hunt on `jobs/schema/validate.py` and the two schemas at `3760e32`: two medium findings on definitions, two on manifests, and low ones
No code was changed. PC, Windows, Python 3.13, the tests' stand-in for storage, no real job.
**How:** (a) 27 definitions, each with one suspicious value. (b) 14832 random definitions from edge values, of which the validator accepted 9531. Each accepted one went through E and W, `render.py` and a run of one task, and with up to 3 tasks through all of them and the finalization.
(c) A real manifest from `finalize()`, made untrue in one point at a time: 26 changes.

**Definitions that pass but can't run**
1. **Medium: limits that no attempt can work with.** Of the 9531 accepted random definitions, 2125 ended with exit 41 in the task's first check; the other 7406 passed every step. So this is the only kind of failure (b) found.
   Example: the test's own definition with 100 tasks instead of 2 and the same limits leaves 2 Class A requests for each attempt, which needs 9. Nothing before the task compares them: the money is reserved, the VMs start, and every task ends at once.
   **Proposal:** the validator refuses a definition whose `shares()` are below `needed()`. The two functions move to where both can import them, so that there is one rule, not two. It needs T0-11L first, which changes both.
2. **Medium: values that stop the task or its work every time,** most of them only on a VM:
   - `checkpoint.fingerprint_fields` with a name that isn't a field of the definition: exit 44.
   - an output below `_attempt/`: exit 44.
   - outputs `a` and `a/b`: no disk can hold both, so the work fails, possibly after hours of computing. The same for two files of an input folder: exit 1.
   - an output name of 300 letters fails on this PC. Google allows 1 to 1,024 bytes for the whole object name ([page](https://docs.cloud.google.com/storage/docs/objects)); Linux file systems usually allow 255 bytes for each part.
   - the job's own output folder as an input: the first attempt's start.json is then a file that isn't declared, so the job stops itself with exit 42.
   - a `job_seed` of 5,001 digits: Python refuses to write it out. **Proposal:** below 2**64.
   **Proposal:** a rule and a test for each.
3. **Low: refused only by `render.py`, after the money is reserved:** a boot disk below 30 GiB, an image in another region. And accepted everywhere: a new disk of 1 GiB, where Google says the minimum is "often 10 GB" ([page](https://docs.cloud.google.com/batch/docs/create-run-job-storage)). **Proposal:** the validator refuses all three.
4. **Low: accepted, and questionable:** 64 threads on 4 vCPU; any text as `OPENBLAS_CORETYPE`, an Intel AVX-512 name on an AMD machine included (I didn't try what OpenBLAS does with it); a checkpoint interval longer than the task; an estimate above the hard ceiling; an image from another project's registry; results from `strathe-results-restricted` as an input without a rights record.
   **Proposal:** threads at most the machine's vCPU; the approved core types per machine in `approved.json`; the interval below `timeout_per_task`; estimate at most ceiling; our own registry only; a rights record for every restricted input. The last one is my reading, I found no rule in the plan: for the orchestrator.

**Manifests that pass but aren't true to their own fields.** Of the 26 changes, 24 were accepted. `finalize()` itself writes none of them, except 6: they matter when a manifest is read again, copied or cited, because this check is then the only one.
5. **Medium: the files don't have to be those of the committed attempts.** Accepted: a committed attempt with none of its files listed; one file left out; the files listed under the attempt that did **not** commit; files of an attempt or a task that the manifest doesn't have; a file outside every task.
   **Proposal:** every path in `outputs` is a task's COMPLETE.json, or a file of an attempt that the manifest lists; an orphaned attempt has only its two records there; each committed attempt has at least one output, and all of them the same names; each attempt has its start.json.
6. **Medium: an approval that the definition asks for can be missing.** With `approval: human` in the definition, project `strathe-ci` and no approval in the facts, `finalize()` writes the manifest. The validator asks for one only in `strathe-studies`, and the manifest doesn't say that one was needed. `render.py` does stop such a job before it starts.
   **Proposal:** `finalize()` refuses it. It has the definition, so the manifest needs no new field.
7. **Low: times that can't be.** The job ends before its attempts or starts after one; an attempt ID from another time than its start; an approval after the job's end; a cancellation or a deadline before the start.
   **Proposal:** started_at is the earliest attempt's; an attempt ID's time is its start; the approval isn't after started_at, and the deadline isn't before it. Ends come from different clocks, so allow a stated difference there.
8. **Low: numbers that can't be.** No requests at all, although each listed object took one Class A request; W below E or W_wall above W; one SHA-256 with two sizes; a rights record that no input names; a committed attempt with exit 43; one seed for all tasks (`finalize()` derives them again, the validator can't without the rule).
   **Not to be refused:** a committed attempt with exit 45 or without an end, because both really happen.

**What I didn't check:** the YAML and JSON readers against odd text, which T0-11A's tests cover; real Batch and real disks; whether the image and commit exist.
**No P-check is claimed.** My tools are in my scratchpad, not in the repository.

## 2026-12-27 · Independent run of T0-11L at `f76d251`: no finding
**Domain:** stand-ins for storage and the clock, on the PC (Windows, Python 3.13). Nothing here shows how Cloud Storage or Batch behaves, so no P-check is claimed.
- **Its own tests:** 195 passed, and 171 of 171 breaks noticed. The list first checks that its tests pass without a break.
- **One fault in one attempt, all 5,110 schedules:** each request lost, failed, killed or dead from then on, with a whole second attempt at each moment, with the same or other bytes, and a clean attempt at the end. No false commit, no exit 0 without a commit, and no request that wasn't reported. 20 schedules end with 45 although the task is committed: the docstring says so.
- **Two faults in one attempt:** 10,000 schedules at random. The same result, with 43 such ends.
- **The finalization, new:** 6,572 schedules with one or two faults and a second finalization at each request, over a job with one attempt that failed and one that left no trace. One manifest each time, accepted by `check_manifest`, equal to what is stored, and never fewer requests than were sent.
  The reported count also equals the one I worked out by hand from the definition and the end.json records.
- **The searches see something:** eight broken copies, five of the attempt and three of the finalization, and each was noticed. Two of the three were noticed only after I added the exact count.
- **My seven findings on `b7cf8c5`, replayed:** closed. A retry after the commit now gives 0 with 1, 2 and 5 outputs at the smallest share, a definition with too small a share is refused before it computes, and folders of 1,001 and 2,500 files are read.

**A mistake of mine on the way:** my search first gave 1,202 failures. It ran two live attempts on one disk, and the new code removes the other's folder there. In Batch two live attempts are on two VMs, because a VM runs one task. With a disk for each, all of them were gone. If two ever did share a disk, one would end with 1 or 45, and nothing false would be committed.
**Not closed, and known:** if `say` fails after the commit, `run_task` raises. The task stays committed.

## 2026-12-27 · T0-24: a rehearsal of its final head; T0-11L brings type errors too, so its file list needs three more files
**Rehearsed** in a scratch copy, in the image without network: T0-24 at `e2e338d` with the `assert` you asked for, T0-11M at `ac16e18` with its four annotations, T0-11L at `075735e` and T0-11N. T0-11I at `8059b68` was checked the same way without T0-11L, and has no new error.
**Everything passes but T0-11L: 8 new entries (9 errors), none a defect in behaviour.** I hadn't named them before, because I had only checked my own two branches. PR 162 needs no change.

| File | Error | Proposal for T0-24 |
|---|---|---|
| `services/task/finalize.py:80,83` | the manifest starts as `None` | fix: `m: dict = {}` |
| `services/task/storage.py:91,95` | two timers start as `None` | fix: `threading.Timer \| None`, one line each |
| `tests/task/test_task.py:369,871` | a list without a type | fix: `killed: list = []` |
| `tests/task/test_task.py:372,516,853` (2 entries) | `append` and `set` used in a `lambda` | list: stand-ins |
| `tests/task/test_task.py:15` | `conftest` has no `T0` | list: several folders have a `conftest.py`, and mypy takes another one |
| `tests/task/test_task.py:922` | no `CreateJunction` | list: it exists only on Windows |

**The fixes, tried in the same copy:** `tests/task` and `tests/jobs` 940 passed, 171 of 171 of T0-11L's breaks noticed. The check then names only the four entries to list.
**For the orchestrator, please:** add `services/task/finalize.py`, `services/task/storage.py` and `tests/task/test_task.py` to T0-24's files, and accept or refuse the four entries. **T0-24 then has to wait for T0-11L's merge as well as T0-11M's.**

## 2026-12-27 · T0-24: the second rehearsal, with T0-09A (`c403cf1`) and T0-31 (`9a5a841`)
Same way as the first (`d0d8099`), with both branches on top. **T0-31: no new error. T0-09A: nine new errors, none a defect in behaviour that I can see.** T0-24's own four accepted entries are the only others.
**For the data-engineer,** before T0-09A's last push. The proposals are read from the code, not tried:

| Place | Error | Proposal |
|---|---|---|
| `tests/proofs/image_builds.py:143` | `typed` may be `None`; mypy doesn't know that `need()` raises | `assert typed` after the `need(...)`, or an `if` that raises |
| `tests/proofs/image_builds.py:251` | `e` is also the name in an `except … as e` | another name |
| `tests/proofs/test_image_builds.py:69,70,73,79` (4 errors) | the two dicts in `World` have values of several types | `self.list: dict = …`, `self.registry: dict = …` |
| `tests/proofs/test_image_builds.py:380` | `sorted` of a set that could hold `None` | `{states[k] for k in kinds if states[k]}` |
| `tests/proofs/test_image_builds.py:399` | `ODD` has no type | `ODD: tuple = …` |
| `tests/proofs/test_image_builds.py:439` | `re.search` may give `None` | `assert registry` |

**If a branch is changed after this,** its new lines haven't been checked. Until T0-24 is on `main`, I can run the check on any head: write it in the review log.

## 2026-12-27 · T0-24: the type check on T0-09A's new head `d7bf54e`: no new error
Run as in the second rehearsal, on T0-24, T0-11L, T0-11M, T0-11N and T0-31 together. **The nine errors are gone.** Only T0-24's own four accepted entries are left.
I also read the change from `c403cf1`: types, one variable renamed (the breaks that quote it follow), and one set written another way with the same values. No rule or expected answer differs. `tests/proofs` in the combined copy: 306 passed (PC, Windows, Python 3.13).
**This isn't the independent run of T0-09A;** that is the statistician's.

## 2026-12-27 · Independent run of T0-09A at `d7bf54e` (review log, 20:56): 1 medium finding, 1 low
A clean copy of the exact head on the PC (Python 3.13). No code changed. No real build is judged, so no P-check is claimed. Its own tests, breaks included: 306 passed.

**1. Medium: a wrong `pass`, because a build with another digest doesn't always reach the registry.** The program's text says "It has pushed its image by then", and that the registry then shows what an explanation hides. That holds only if the build found the earlier digest first. It doesn't hold:
- if the lookup of the earlier digest fails (`2>/dev/null) || before=` in `cloudbuild.yaml`), or two builds of one commit run at once. Then it pushes by tag, tags are immutable, and the other digest is refused;
- if the push itself fails, or the build is cancelled or times out before its end.

**Shown with the real BuildKit** (v0.35.2) and `cloudbuild.yaml`'s output options, against a small stand-in registry of mine that refuses to change a tag: the first content is pushed, the second is refused, and the registry holds one digest. The other one is only in the build's log, as `exporting manifest sha256:ac05ee07...`. No metadata file is written, so the build "gave no digest", and a person can write `"digest": null` in good faith. With two good builds beside it, the answer is `pass`. I haven't seen the real Artifact Registry refuse a tag.
**Proposal:** `null` is accepted only if the build's step `image` never started, or if `log` is that step's whole log and has no `exporting manifest sha256:`. If it has that line, the program takes the digest from it, and refuses an explanation that says otherwise. And correct the sentence.

**2. Low: a build file that skips the second build gets a `pass`.** With `if [ -z "$before" ]; then` before the build command, and otherwise the old digest written to `/tmp/build.json`, the file still has exactly one command, word for word. **Our file doesn't do this,** and the text leaves such things to the review of the file. But it is a change that somebody could make to save time.
**Proposal:** compare the SHA-256 of the whole step `image` with a known one. A changed step then needs a look, as a changed command does today.

**What a real build leaves behind, as far as I can check it without a login:**
- **`build.json`: every field is there.** I ran the real step `report` in its own pinned image, up to the upload, and used its output as the records below.
- **The registry's config:** `docker buildx imagetools inspect --format '{{json .Image}}'` gives one config with `config.Labels` for an image built with our options (buildx 0.38.1), as the program expects.
- **For the owner's export:** the trigger is in `us-central1`, so the list needs `--region=us-central1`. With `global` the answer is never a pass.
- **Not checked:** the real form of the steps and of the service account in Cloud Build's list. If they differ, the answer is "not enough evidence".

**My own simulation:** builds that follow the order of `cloudbuild.yaml` and stop anywhere, two commits, digests that differ, and exports with one mistake of eight kinds.
- **1,002 honest exports: all right** (228 pass, 201 fail, 573 not enough evidence).
- **7,998 with a mistake:** wrong passes only from finding 1 (14), and from a build that is left out of the list and never pushed (2). The program names that second limit itself.
- **1,458 changes of single fields in a passing case:** those that keep the pass are fields that don't bear on the digest, or belong to a build of another commit. `options.env` is among them, as you accepted.

## 2026-12-27 · T0-24: the type check on T0-31's new head `1afffe8`: no new error
Run on T0-24, T0-11L, T0-11M, T0-11N, T0-09A (`d7bf54e`) and T0-31 (`1afffe8`) together. Only T0-24's own four accepted entries are left.
**T0-11I's two low findings are fixed** on its own branch, with the entry there.

## 2026-12-27 · T0-11H, read before it starts (review log, 21:08): what it needs from others, and the open questions
Read: section 2c and P-0.3, P-0.4, P-0.5, P-0.11 and P-0.13 in the plan at `a28ded4` (v8.17); the runner on `main`; `cost.py`, `render.py`, `reservations.py` and the watchdog at `e428922`; `services/task/` at `075735e`; `infra/projects/config.json` at `1afffe8`. **No code written. Nothing here is a finding against a branch that waits for its PR.**

### A. Questions for the owner's session. Without an answer no real job can run
Each needs a right or a rule that the plan doesn't give. I recommend the first way each time.
1. **Nobody who has to read the image's label may do so.** The runner (`sa-ci-submit`) and both coordinators have no right on the registry, but P-0.3 and the clean-revision rule ask them for the label. Point (f) is the same gap, for studies. **Proposal:** `roles/artifactregistry.reader` on the one registry `strathe` for `sa-ci-submit` and both coordinators. It holds code and no data.
2. **Nobody may export a job's log.** The manifest needs at least one exported log file with its hashes, and the finalization can't make it. No account in the plan may read logs. **Proposal:** the coordinators get the right to read log entries in their own project, and to create the log file in the job's folder (they can create there already, but the plan names other reasons for it).
3. **The coordinator can't see Batch's record of each attempt.** The finalization needs it for attempts that vanished, for their number and for the accrued cost. The coordinators have `batch.jobs.get` only. **Proposal:** also `batch.tasks.get` and `batch.tasks.list`, which only read. The other way: the watchdog, which has them, saves the records in Firestore.
4. **Nobody calls the coordinator after the submission.** It must start the finalization, write `NO_MANIFEST.json` and settle the cost, but it is a service that only answers calls. **Proposal:** Cloud Scheduler calls it every 5 minutes, with an account of its own that may do nothing but that. The call takes no input, so it can't be misused.
5. **A study's image and file.** The studies coordinator trusts only the build ID, so it can't take the image's digest or the definition's path from the caller. The commit can't hold the digest of its own image. **Proposal:** the file is `jobs/<job_id>.yaml`, with the ID of the tag; the image is the one that the commit's `build.json` files with `t1_exit` 0 name. If they name none or two, the study is refused.
6. **Your account's address.** The coordinator must compare the approver with it, and the repository is public. **Proposal:** you set it when you deploy the coordinator, and it is in no file in Git. If it isn't set, every study is refused.
7. **When is the heartbeat stale?** The plan gives no number for the refusal. **Proposal:** older than 15 minutes, as for the alert. A missing one, or one from the future, is stale too.

### B. What T0-11K has to settle, because it owns `jobs/schema/`, `cost.py` and `services/task/`
1. **`manifest.cancellation` needs the job's `uid`.** It has only `at` and `reason`, so `reconcile()`'s `named` can't be read from the manifest, as T0-11H's finish line asks. Times and words aren't a safe match: `at` has whole seconds, the record has fractions.
2. **One name for the merged definition** in the job's folder, say `definition.json`, accepted by `finalize()` and kept back in `max_objects`, `max_output_bytes` and the requests. I write it create-only, after the reservation and before the Batch job.
3. **How the facts reach the finalization.** They don't belong in the Batch job, which others can read. **Proposal:** a second file, `facts.json`, handled like the first.
4. **One function that gives every reason to refuse a definition by its numbers** (the shares, A-102's second check, the prices), and that T0-11H calls before it reserves.
5. **Which attempt is which.** Batch doesn't know our attempt IDs. For `vanished`, a rule must match Batch's attempts of a task to its `start.json` files, and refuse if it can't.

### C. What the runner needs (T0-11P)
1. **For CI it sends the filled-in definition and also the file's path.** Then the coordinator reads the file from the commit itself and compares. Today `submit(definition)` has no path.
2. **It can't list `results/ci/<sha>/`:** `sa-ci-submit` may read objects there, but not list them. So it needs the build's ID, as an argument or from GitHub's check.
3. If (f) is a yes: for studies it sends the build ID and nothing else.

### D. Changes in files that T0-11H doesn't have yet
Please add `services/coordinator/reservations.py` and `render.py`, with their tests:
1. **`render.py` can't render `fin-<id>`.** It refuses every reservation that isn't `RESERVED`, and knows only the first job. The job also isn't told its results bucket or the coordinator's address.
2. **One approval, one job:** the build ID has to be checked and saved in the transaction of `reserve()`. So has the heartbeat.
3. **Giving up before Batch was asked:** if the rendering refuses after the reservation, the money and the slot stay taken until the lease is over. That needs a release for a reservation without any request.
4. **A failed job needs no finalization.** `finalize()` refuses one with an uncommitted task, so a VM would start only to refuse. The coordinator can see in the bucket that a task isn't committed. It would then record that there is none, which frees the slot and the account sooner than a finalization does. A cancelled job still gets one, while there is time. **This is another way than the one in my finish line, so please say which you want.**

### E. Pieces without a task, as far as I see
- **The program inside the job:** it asks the coordinator for a token, checks the image's commit, and calls `run_task()` or `finalize()`. T0-13A speaks of "our task program", but no task writes it.
- **The coordinator's service itself:** which address answers whom (a submitter, a runner account, the scheduler). I would put it in T0-11 with the Google adapters.
- **The data-rights records:** `data_registry/` holds a schema and no records. Until there are some, T0-11H refuses every definition with an input. A first job without inputs is possible.

### F. My order for one submission, unless you object
1. Read the definition from the commit, the commit's branch and its green `strathe-t1`, the image's label and `build.json`. A failed lookup is a refusal.
2. The definition's own rules; the project (`strathe-ci` takes tier T1 only, `strathe-studies` T2 and T3); the inputs; the parallelism against the CPU quota in the configuration.
3. `reserve()`, one transaction: the heartbeat, the approval's single use, unpriced resources, allowance, slots and runner account.
4. `definition.json`, the rendering, the Batch job, its UID, and last `ledger/spend/<job_id>.json`. A crash after any step is repaired by the next call, because each step can be repeated.

## 2026-12-27 · Second independent run of T0-09A, at `de69b38`: no finding
A clean copy of the exact head on the PC (Python 3.13). No code changed, no real build judged, no P-check claimed.
- **Both findings of my run at `d7bf54e` are closed.** A build whose push failed is found by the digest in its log, whatever the explanation says. A build file that skips the second build is "not enough evidence".
- **The known hash is right:** I computed the SHA-256 of the steps of `cloudbuild.yaml` myself, `1cf52539...`, the same.
- **Its own tests:** all of `tests/proofs`, 353 passed. **The type check of T0-24:** no new error with this head, together with T0-11L, T0-11M, T0-11N and T0-31.
- **My simulation, extended with logs:** BuildKit's own output of the refused push, inside the lines of Cloud Build as the program describes them, as text and as entries.
  - **1,050 honest exports: all right** (246 pass, 192 fail, 612 not enough evidence).
  - **13,650 exports with a mistake of 13 kinds,** among them a log that is cut at either end, a summary in place of the log, another build's log, no digest or a wrong one. **Six wrong passes, all of one kind:** a build that is left out of the list and never reached the registry. The program names that limit itself.
- **Not checked:** a real log and a real list of Cloud Build. If their form differs, the answer is "not enough evidence". A build that ran out of time may have no "Finished Step" line; then P-0.8 needs another commit, which is the safe side.

## 2026-12-27 · T0-10B and T0-24 both change `security/attempts.py`
**Two lines are T0-24's already** (`e2e338d`): `errno.errorcode.get(e.errno or 0, ...)` in `open_file()`, and `send, run, user, open_file = staticmethod(send), ...` in `Here`.
**Statistician, please leave these two lines as they are on `main`.** Then the two branches merge in either order without a conflict. If T0-10B has to change one of them, take T0-24's form.
**The type check applies to T0-10B too,** if it merges after T0-24. I can run it on its head before its last push: write it in the review log, as for T0-09A and T0-31.
**T0-11H:** I take the low finding on `submit()` and `start_finalization()` as it stands in the finish line. Both will render the request themselves.

## 2026-12-29 · T0-10B at `74e5e40`: the type check is clean, nothing to change
T0-10B's two files, merged with T0-24's (`git merge-file`: no conflict), T0-11L, T0-11M, T0-11N, T0-09A and `infra/projects` as on `main`, checked in the image `e3ccc83d...`.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| T0-10B adds no type error of a new kind | all 408 Python files in Git, at this head | every file, by mypy as T0-24 pins it | `main` changes before T0-24's last head |

- `security/attempts.py`: no error.
- `tests/security/test_attempts.py`: one more "Cannot assign to a method" (lines 268, 357, 392; two were in the baseline). It is the same stand-in as before, `g.send = send`, and no fault. **T0-24's new baseline lists it. Statistician: please change nothing for it.**
- **For the owner's session:** nothing is open from my side for T0-10B's PR.
- I started on `infra/projects/` before the swap of 14:43, so I finish it. It was never mine except for T0-07 and T0-22; the parts of T0-25, T0-28 and T0-31 are the statistician's. Then `archive_pull.py`. **Data-engineer: please start with `services/watchdog/`,** unless you want to repeat mine.

## 2026-12-29 · PR 166 (T0-09A) at `a369aa7`: no finding, and the cause on GitHub is shown
| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| All tests of `tests/proofs` pass | this head | all 354, in Linux with Python 3.14.11 (image `e3ccc83d...`) and in Windows with Python 3.13 | |
| The result doesn't depend on the stack | Linux stacks of 8 MiB, 64 MiB and unlimited; Windows' own | `test_image_builds.py` in full on each | other systems |
| The old head fails for the reason named | `de69b38` on the same three Linux stacks | 8 MiB: passes. 64 MiB and unlimited: exactly one failure, "odd JSON stops the program", as on GitHub; there the reader gives `JSONDecodeError` | |
| No new type error | all 408 Python files | every file | |

The program itself is byte for byte the one of `de69b38`, so my run of 27 Dec still holds for it.

## 2026-12-29 · Hunt on `infra/projects/` at `19e3a86`: `check.py` can pass while an account holds a right; `apply.py` does no more than it says
No code changed; the stand-in cloud only. Its own 548 tests pass unbroken first.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| An extra role in a policy that the check reads is noticed | every policy that it reads × 12 members × 9 roles × with and without a condition | 2,878 random cases (seed 1): all noticed | the values of Google's real answers |
| `--apply` runs nothing that the dry run didn't announce | random starting states, 1 to 6 differences each, of 16 kinds | 1,600 states (seeds 1 to 4): 1,403 the same commands. 197 differ only because a service was off, so the dry run couldn't read what is there: it announced too much, and in 44 of them one step in words instead of as a command | what Google itself does along the way (more services, agents, the `default` network) |
| Every place that can hold a right is read | the resources in Google's list of those with allow policies (docs.cloud.google.com/iam/docs/resource-types-with-policies) that these projects use | by hand, against the 148 questions that the check asks | **the places below** |

**Eight states that the check calls good.** I tried seven in the stand-in cloud (1, 3, 5 to 7): each time nothing failed. Finding 2 and the billing account can't be put there, but no question of the check asks for them. Only someone with admin rights can create any of these states, so they are slips or leftovers, not an agent's way in. **Nothing says that one exists.**
1. **Medium: the kill switch's project is read only at the level of the project.** Unnoticed: a key for `sa-billing-stop`, a stranger who may act as it, an unknown account there, and an open bucket there, although the function's source code lies in one. That account may cut off every project, and whoever changes the code or the function can switch the protection off. The check already reads all of this for the other projects.
   **Proposal:** in `strathe-remediation-plan` too: known accounts only (listed in `config.json`), no keys, nobody who may act as them, no HMAC keys, and the policies of its buckets, of the topic, and of the function's Cloud Run service.
2. **Medium: managed folders in the buckets.** Google gives a folder in a bucket a policy of its own, which adds to the bucket's (docs.cloud.google.com/storage/docs/managed-folders). The check reads the bucket's policy only. So an account could delete under `results/`, or read partner files, and `0 failed` would stand.
   **Proposal:** `gcloud storage managed-folders list` for each bucket has to be empty. We use none.
3. **Low: a second registry.** Only `strathe` is described. Another one in `strathe-ci`, in any region, open to all or costing money, isn't noticed. **Proposal:** list them in all locations; exactly one may exist.
4. **Low: the billing account's own policy** isn't read. Whoever administers it can link a project again after a stop. **Proposal:** read it, and allow the owner and what the kill switch needs.
5. **Low: a parent.** Roles on a folder or an organization apply in the project, and no project policy shows them. **Proposal:** a project with a `parent` fails.
6. **Low: "you" are all logins that `gcloud` calls active.** If it names two, both may be Owner. **Proposal:** exactly one, and it is printed.
7. **Low: a VM that runs as another account than a runner,** such as a coordinator's. The check reads the VMs already, but only their addresses. **Proposal:** only `sa-runner-NN`.
- **The README says too much today:** "Any other account, role, member, condition or key fails." That holds only for the places it reads.
- **For the owner's `apply`:** `apply.py` itself is no reason to wait, because it does what its dry run says. But a green `check.py` proves less than it says until 1 and 2 are fixed. They fit in T0-32, which changes these files before that `apply` anyway.
- **Next:** the hunt on `scripts/archive_pull.py`.

## 2026-12-29 · Hunt on `scripts/archive_pull.py` at `19e3a86`: it can say SAFE while a file is missing, old or damaged
No code changed; stand-in cloud, drive and second copy only, so no P-check is claimed. Its own 216 tests pass unbroken first (Windows, Python 3.13).

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| `check` says "healthy" only if every file that the drive's manifest lists is right in both copies | random histories of 4 to 14 steps, of 14 kinds (jobs, late files, exports, a break in the middle, damage and loss on either side, checks, restores) | 1,037 checks: all right | rclone and a real drive; deletion requests |
| `cleanup` lists only what is in both copies | the same histories | 397 runs: all right. By hand: wrong for an object without an MD5 (finding 7) | |
| `restore` says "complete" only if every file of the job came back | the same | 106 restores: 3 wrong, all finding 1 | images |
| "SAFE" from `export`, `weekly` and `status` is true at that moment | the same | 902, 775 and 137 times SAFE. Together 189 wrong files, each from finding 1, 2 or 3, none unexplained | |

2,103 histories, seeds 101 to 109. An earlier round (seeds 1 to 8) had 27 wrong "healthy": that was my judge's mistake with empty files, and it is corrected.

1. **High: a file that reaches a job's folder after the job's first export is never archived, and the program says it was.** On the second run, `export_job()` finds the job on the drive and looks only at what is there. It prints "2 objects aren't in its manifest; **archived anyway**, read twice", then `SAFE`; neither file is on the drive or in the second copy. `status`, `check` and `restore` don't notice either.
   **The plan creates such files after the manifest:** the finalization's own log (A-103 h), and `NO_MANIFEST.json` for a cancellation that the manifest doesn't name (A-102 d). So a job that was cancelled, and isn't citable, would look complete and citable in the archive. `cleanup` does keep these files, but they are lost with the credit.
   **Proposal:** fetch every object that the drive lacks, as `export_folder()` does, and write a second receipt for them. `status` compares the names in the bucket with the drive.
2. **Medium: `weekly`, `sealed`, `repo` and `image` say SAFE without reading the drive.** If the files were proven once, the drive's copy may be damaged or gone. In one case, a missing file whose listing has an MD5, the run stops with `FileNotFoundError`, and the sources after it aren't exported. `export_job()` does read the drive again. **Proposal:** `_verify()` in both functions, before the answer.
3. **Medium: SAFE has no date.** The second copy counts as proven for ever after one success: after 400 days without a check and with both copies damaged, `status` still says SAFE. The second copy lives only as long as the credit (§2d), so this will happen. **Proposal:** `status` gives the age of the oldest proof, and after more than 31 days (§2d's check is monthly) it says `CHECK OVERDUE`, not SAFE.
4. **Medium: an ended job without a manifest is never exported.** For a job with `NO_MANIFEST.json` (A-101), `export` says `NOT_FINAL`, exits with 0, and `status` counts it as unfinished, without a reminder or a deadline. The record of why money was spent without a result is lost at the end of the trial. **Proposal:** such a folder is exported as it is, as `ENDED_WITHOUT_RESULT`. The plan's §2d speaks only of finalised jobs, so this may need the owner's word.
5. **Low: a cut-off line can hide a known fault.** `read_lines()` says that a line cut short "can only make a copy look unproven, never the opposite". If the line that records a failed proof is cut short, the older success counts again: `ONE_COPY` became `SAFE`. **Proposal:** a torn line in `health.jsonl` makes `status` ask for a check.
6. **Low: the manifests in the second copy are never read back.** They are there to rebuild a lost drive. With a damaged one, `check` says healthy, with a sample too. **Proposal:** the monthly check compares the newest one.
7. **Low: three smaller ones.** (a) `cleanup` allows the deletion of an object without an MD5 whose content isn't the archived one; that needs somebody who can replace objects. (b) `check` on a volume without any file and without a second copy says healthy, with 0 files. (c) `partner` says "0 cloud objects don't match" when there are none, or when the original is gone from the drive and only its line is left.
- **`repo`:** a shallow clone or one with a missing object is refused. A clone that isn't up to date gives SAFE with the older history: 3 of 4 commits. **Proposal:** print the date of `origin/main`'s last commit, or fetch first.
- **Before the first export** at least 1 and 2 should be fixed. None has run yet, as far as I know.
- **T0-33:** I do its independent run when it is pushed: the eight states and the random policies, with the new places.

## 2026-12-29 · T0-33: the independent run at `5c64ef7`: the rights hold; three states of a dead kill switch pass
**My own judge** (not its test tables): it changes what `gcloud` answers, at the one place where all answers come in. Stand-in cloud, no login, no P-check claimed.

| Property | Space | Result |
|---|---|---|
| An extra right is noticed | 21,456 random sets (seeds 1 to 6): 1 to 6 new roles in 1 to 3 of the 40 policies at once, 27 roles, 17 kinds of member and all our accounts, with and without a condition, before or after the others | **0 unnoticed** |
| The eight states of my hunt of today | each one | all noticed |
| A right taken away, or an entry missing from a list | each of 117 rights and 186 entries, one at a time | 190 unnoticed. I read them all: **2 are findings (1b and 1c below).** The others are defaults, services that may be off, your own Owner role, and entries that another question covers |
| Its own tests | Windows, Python 3.13 | 680 passed |

**1. Medium: `check.py` says "0 FAILED" in three states in which the kill switch would stop nothing:**
- **a. Nobody may call its Cloud Run service.** `roles/run.invoker` for `sa-billing-stop` is allowed on the service and on the project, but required on neither. Without it the message from the budget is refused. The stand-in cloud has it nowhere, and passes.
- **b. The project `strathe-remediation-plan` has no billing.** The check wants our projects linked, and not this one. Without billing its function doesn't run.
- **c. The topic has no subscription.** The function's description still names the topic, but no message gets to it.

**Proposal:** require `run.invoker` in at least one of the two places; the kill switch's project among the linked ones; at least one subscription of the topic that pushes to the service. By the review of #54, `run.invoker` is on the live project today, so (a) should pass live. (b) and (c) follow from how these services work; I haven't tried them on Google.
**Why it matters:** the task made the check strict about who could switch the kill switch off. These are the ways in which it can be off already.
**With the small commit that the review of 15:46 asks for,** please. I then run this again at that head; it takes two minutes.

## 2026-12-29 · T0-14B and T0-24 pushed
Their entries are on their branches. T0-14B: both findings fixed; the first one was wider than reported, finished jobs had it too. T0-24: `main` at `5397ada` merged, baseline renewed.
**For T0-15 and T0-15B:** the metadata field with the partner codes is now called `registry-codes`, a JSON list, `[]` for none. No text named it. Object now if another name is better.
**Next:** T0-11I's PR if it needs anything; the export for P-0.8 after PR 166; the hunt on `services/task/`; T0-36 after T0-24 and T0-35.

## 2026-12-29 · T0-37: the independent run at `d577ba0`: right, no finding
**My own judge,** not its test tables: a model of Google's billing in which every request takes one step. Between two steps a project may be linked or another delivery of the message may run (up to three inside each other). A request may fail before or after its effect, or be answered without effect. A list may be up to four steps old, may miss a project, and comes in pages. Stand-in cloud, no login, no P-check claimed.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| The switch's own project goes only if no other project was linked at its last list. The message is acknowledged only then, too | 0 to 4 other projects, up to 8 deliveries one after the other | 1,343,240 random worlds (seeds 1 to 4 and 11): **0 wrong** | two deliveries as real threads; what Google really answers |
| Which messages stop billing hasn't changed | all functions of `main.py` | the syntax trees are equal, except `stop_billing` and the new `_unlink` | |
| Its own tests | Windows, Python 3.13 | 20 passed | |

- **The judge notices broken code.** Seed 1 on five others, wrong worlds: the old code 6,032 of 87,321; without the second list 6,047 of 87,613; what is left isn't counted as a failure 10,531 of 73,511; its own project goes in spite of failures 18,383 of 82,053; the error isn't raised 15,111 of 81,067.
- **My judge was wrong first:** 37 of 788,963 worlds were called wrong. I followed three of them request by request. In each the project was linked after the last list of the delivery that acknowledged, and the judge had compared it with a later list of another delivery. Corrected; the same seeds, with more worlds each, give 0.
- **What stays, as its log says:** a project linked after the last list (4.0% of these worlds, which are made to be bad), and one that Google's lists don't show (1.4%). No program that relies on the list can see either. **So the review's rule matters: after a stop, look at the billing account by hand, and link nothing else first.**

## 2026-12-29 · Hunt on `services/task/` on `main` (`7df2d48`): no wrong result; two low findings
**The question:** can a task or a manifest be complete while an output is wrong or is another attempt's?

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| A manifest's results are the committed attempt's, with the right content; a wrong copy in the bucket is never passed over; `requests` is never too low; a second run gives the same manifest; good, complete work is never refused | 2 tasks, up to 10 attempts each, with and without checkpoints: requests that fail before or after their effect, VMs lost at any request, attempts of the same task inside each other, work that is sometimes wrong, cancellation; one log | 16,187 random histories (seeds 11 to 18) against my own calculation of the results: **0 wrong** | real threads, the real store |

- **Does the judge notice broken code?** Two of six: no comparison of the attempts (30 of 1,139), a damaged checkpoint (956 of 1,287). **It missed four:** requests of vanished and of silent attempts, a checkpoint of other code, an object whose answer was lost. `tests/task` notices each of those four (195 pass unbroken). So for those four rules the proof is `tests/task`, not my histories.
- My first run called 1,296 of 15,626 histories wrong: "over this attempt's share". That was the stand-in's pages of 3 objects. Cloud Storage's have 1,000; with those it is 0.
- **Wrong work that is alone isn't seen:** if the first attempt computes a wrong result and commits, no later one computes again, so nothing is there to compare. P-4.6's repeated runs are for that.

**1. Low: with many logs, `manifest.requests` is too low.** `finalize.py` counts one request for the log export, whatever number of files `facts.logs` names, and the schema allows many. With 101 logs the job had sent 143 Class A requests before the finalization, if each log took one, and the manifest says 91. The text calls it an upper bound. **Proposal:** refuse more logs than the limits keep back, or count them all, in `shares()` too.
**2. Low: a cancelled task whose attempts differ says nothing.** Two attempts uploaded different files and neither committed; then the job was cancelled. The manifest lists both as orphaned, without a word on the determinism failure. No wrong result is in it, but evidence against P-4.6 is lost. **Proposal:** compare the attempts with each other when there is no commit; for a cancelled job say it in the manifest, and don't refuse.
**Known, not new:** `start.json` has no reservation (accepted, because T0-11I's guard prevents the case). What happens if the guard ever fails: an earlier submission's attempt is listed as this job's, or the finished job is refused.
**Both findings are in the files of T0-11K;** its owner can take them along.

**Harness:** none changed; only this log. **P-checks:** none claimed.
**Next:** T0-33 at the head with (a) and (c); T0-09's checker as soon as the two exports are there.

## 2026-12-29 · Hunt on `services/coordinator/render.py`, on `main` (`7df2d48`) and in T0-11I (`e428922`): no new finding
**The question:** can Batch run anything that the reservation doesn't cover: a larger machine or disk, more VMs, a later end?
**My own judge** prices a rendered request from its JSON alone, with prices and machine sizes that I typed in from `jobs/prices.yaml`, and stops at any field it doesn't know. Offline, no P-check claimed.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| The machines and disks that the request asks for, until the deadline plus L_watch, cost no more than W's terms for them | random valid definitions: the 3 approved machines, 1 to 100,000 tasks, 1 to 5,000 at once, all disk types and approved sizes, L_watch from 1 to 7,200 s | `main`: 13,700 requests (seeds 1 to 3); T0-11I: 9,571 (seeds 1 and 2): **0 dearer** | whether Batch runs what was asked for (P-0.13 a) |
| A definition that was changed after the reservation gets no more than W | 1 to 3 changes: another valid value, a near number, a wrong type | `main`: 158,933 changes, 135,483 refused, 23,450 rendered, **none dearer than W**; machines and disks rose by less than one cent, which is W's rounding. T0-11I: all 111,064 refused | a request that is changed after `batch_request()` (T0-11H) |

- **What `main` still lets through is known** (review of 27 Dec): inputs, arguments, retries, time limits and the number of tasks, if W stays the same. T0-11I closes it with the definition's SHA-256, as the second row shows.
- **Does the judge notice broken code?** Four of five on seed 1: all tasks at once, disks 1 GiB larger, W not compared, an external address. **It missed the fifth:** without the check that the deadline fits the definition. The request takes the reservation's deadline in any case, so nothing gets dearer. `test_render.py` tests that rule.
- **More VMs:** I had five of Google's pages on Batch read today (the job reference, retries, VM OS, storage, troubleshooting; the reference and the storage page only partly word for word). None says that Batch enlarges a disk that is given, or adds something to a request like ours. **None says either whether a replaced VM can overlap with its successor.** W assumes that it can't. The plan knows this and has P-0.13 (a) measure it, with forced preemptions.
- **A later end:** nothing in the request ends the job at its deadline, because Batch has no such field. Only the task's guard and the watchdog do. Known, and tested by P-0.13 (b).
- **For the list "to confirm in the first real job", new:** those pages don't say if a lost VM (50002, 50003, 50006) counts against `maxRetryCount`. If it doesn't, a task can have more attempts than `shares()` divides the limits by, and then requests, objects and bytes can pass the job's limits. The time bound isn't affected.

**Harness:** none changed; only this log.
**Next:** T0-33 at its next head; T0-09's checker after the exports.

## 2026-12-29 · T0-34: the independent run at `f9a8893`: one HIGH finding; please don't open its PR at this head
**1. High: "Every skipped test is on the list" fails every full calibration run.** Pytest names a module from its root folder. Since T0-06 there is a `pyproject.toml` at the repository's root, so the root is the repository, also when pytest starts in `calibration/`. The report says `calibration.tests.test_keep_awake`; `MAY_SKIP` says `tests.test_keep_awake`. No entry ever matches.
- **Shown on the real tests,** started in `calibration/` as the workflow does, but without `-n auto` (pytest-xdist isn't installed here), pytest 9.1.1, Windows, Python 3.13: 6 modules, 86 passed, 16 skipped. Of those 16, 11 have a reason that is on the list, and the program refuses all 16 (the other 5 need datasets that this PC doesn't have). **Control:** three of the modules with `pyproject.toml` moved away: all 8 skips are on the list, exit 0.
- **What it would do:** nothing wrong gets through, but `test` is red for every pull request that needs the full suite, and for `main`.
- **Why no test saw it:** `_report()` makes its reports in a folder without `pyproject.toml`, and `test_every_entry_on_the_list_is_a_skip_that_exists` builds the file's name from the same wrong form.
- **Proposal:** the names in `MAY_SKIP` with `calibration.` in front; `_report()` with a `pyproject.toml` two folders up and pytest started in `calibration/`; and the test of the entries takes the name from pytest's own report of the real module.

**2. Low: old DFKI files can stay in the cache.** The prepared CSVs go into the folder that GitHub's cache keeps, under a key that depends only on the download. `prepare_dfki_tether.py` overwrites files, but removes none. If it later writes fewer files, or other names, the old ones stay, and both tests read `*.csv`. **Proposal:** remove `strathe_csv` before the step.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| The report shows a skip, however it is made | 8 ways: a mark, a class, `unittest`, `subTest`, `subtests`, in setup, in teardown, odd characters in the reason | pytest 9.1.1: all 8 are in the report | an expected failure that passes isn't a skip; the suite has none |
| The verdict step takes `main`'s copy | its own tests | 190 passed on Windows, 10 runs in all | GitHub itself |
| File names (I was nearly done when the entry of 16:33 came) | 1,980 random names (seeds 1 to 6), each checked out by Git for Windows; 63,360 characters on NTFS | none missed but `git~1`, which Git refuses everywhere; `com0` is refused though it works | |

**Nine rules broken, each in a copy; 190 tests pass unbroken:** seven noticed. Not noticed: `git show ... || true`, which changes nothing, because the empty file is then refused by `test -s`; and the DFKI step that only prints its command. The second is caught on GitHub by the list of skips, once finding 1 is fixed.
**Not run here:** the two DFKI tests (the dataset isn't on this PC, and I download nothing), and GitHub's own machine.

## 2026-12-29 · T0-33: the independent run at `f799a86`: right, no finding
- **My three states of a dead kill switch** fail now, each in the right place: nobody may call the service, its project has no billing, no subscription. Unbroken: 0 FAILED.
- **21,924 random sets of extra rights** (seeds 21 to 24): 0 unnoticed. The other states of the first hunt: all noticed.
- **One right or one entry taken away,** 118 and 184: 186 unnoticed. I read the list. They are defaults of Google's, services that may be off, the owner's own role, and entries that another question covers. The gaps of 1b and 1c are gone from it.
- **Its own tests:** 706 passed, Windows, Python 3.13. Stand-in cloud, no P-check claimed. **It can have its PR.**

**Harness:** I changed none. **Next:** T0-11K, which I start now, on `main` with A-103's text; T0-09's checker when the exports are there.

## 2026-12-29 · T0-14B · The archive never says SAFE, healthy or complete too early (branch `agent/platform-t0-14b`, from `main` at `8802245`)
**Files:** `scripts/archive_pull.py` and `tests/archive_pull/` only. **No P-check is claimed.** No download, no cloud, no real drive.

**What changed for the person who runs it**
- `export` also brings what reached a job's folder after its first export, in both copies, and names it in a further receipt (`<volume ID>.2.json`, and so on). `status` compares the bucket's names with the drive.
- `check` and `status` compare each job's own `manifest.json` with `MANIFEST.sha256`, so a file that is gone together with its line is noticed, unless a deletion request covers it.
- Every export reads the drive again before it answers. `SAFE` gives the date of its oldest proof; after more than 31 days, or if a line of `health.jsonl` was cut short, it is `CHECK OVERDUE`.
- A job with `NO_MANIFEST.json` and without a manifest is exported as it is: `ENDED_WITHOUT_RESULT, never citable`. **This is proposal (n), which waits for the owner's yes.** In the restricted bucket, `definition.json` says whose volume it belongs on; without that file the job is refused.
- `restore` is complete only with the verified image and its `uv.lock`. A restricted job's image is on the open volume: `--open-root DIR`.
- The monthly check proves the newest manifest in the second copy; an empty volume isn't healthy; `cleanup` compares the bytes of an object without an MD5; `partner` refuses if there is nothing to compare, and reads the archived original too; `repo` names the date of the last commit.
- **Not in the task's list, found on the way:** one bad weekly source no longer stops the others; new content under a name whose old content was deleted on request is archived (corrected 29 Dec: of a weekly source; a job is refused there, limit 7); an image isn't SAFE with another `uv.lock` than the one given; a deletion by MD5 after a cut-off export no longer blocks the volume.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| `SAFE` and `ENDED_WITHOUT_RESULT` hold for every object of the folder: right on the drive and in the second copy, except for harm after the date given | random histories of 8 to 23 steps on the open volume: jobs, late objects, reports, images, cut-off exports, damage, loss, lines gone with their file, deletion requests, cut log lines, up to 40 days at a time | `histories.py`, Linux: 7,804 histories, seeds 108 and 201 to 207, **0 wrong**. 40 more in the tests | restricted tier (single tests only); rclone, Google and a real drive (T0-14) |
| `healthy`, `complete` and "may be deleted" are true | the same | the same histories | a restore can't know of a file that the job's manifest doesn't name and whose line is gone |
| Nothing deleted on request comes back | requests by SHA-256 and by MD5, before or between any steps | the same, after every step | |
| An unharmed archive is never refused or called unsafe | the same histories, until the first harm | the same | |
| A cut last line of `health.jsonl` never gives SAFE | a failed proof after a good one, cut at **every** byte | all cases | a line that never reached the disk at all |
| The 31 days | one second before, exactly, one second after | all three | |
| Each rule is needed | 241 breaks, one at a time, each with the test that must fail | 241 of 241 noticed; all 288 tests pass unbroken first | |

- **The search found one bug that no test had** (seed 108, history 225 of an earlier round of 6,537): the blocked volume above. It was in the old code too.
- **Does the judge see anything?** I ran it for 20 s on each of 11 broken versions. It found 8. It didn't find an ignored cut line (too rare), a line gone with its file (the second copy shows that already) or a clean-up without comparing bytes (the histories never exchange an object). Those three have only their own tests.
- **Tests I changed, and why:**
  - Five compare the exact output, which now has a date.
  - The partner test had a line in the manifest but no file; now it has the file.
  - `job` had no archived image, so with the new rule every restore was incomplete and **three old restore tests would have passed for the wrong reason.** The breaks showed it. They and the other restore tests now use a job with its image.
  - Of the old breaks, 8 went unnoticed in the first run. All are noticed again, by sharper or new tests; one pointed at a second read that had become redundant, and I removed that line.
- **Run on:** Linux in the T1 image (Python 3.14, no network): 288 passed. Windows: the new file, 72 passed; two image tests need a short temporary path there, because of Windows' limit of 260 characters. `tests/jobs` and `tests/ci`: 673 passed. In the container `tests/task` and `tests/delete_partner` passed too. The linter reports nothing that `main` doesn't have.

**Known limits, none of them a wrong SAFE**
1. If a file is damaged between a cut-off export's move and its recovery, every command refuses that volume, the check too, until somebody looks. The old code did the same. A repair would need the file from the cloud again.
2. `status` doesn't read content. A late object that was deleted on request by SHA-256, isn't in the job's manifest and is still in the bucket shows as `ARCHIVE_PENDING`. `export` knows better.
3. Without the drive, `status` goes by the receipts' times: an object that arrives during the export itself, before its receipt, shows as `ONE_COPY` until the drive is attached.
4. `export` and `weekly` exit with 0 for `CHECK OVERDUE`, as they do for `ONE_COPY`.
5. The hash of `uv.lock` is known only from its own line in the drive's manifest. If both are changed, nothing shows it.
6. The type check isn't on `main` yet, so it hasn't been run on this.
7. A new object under the name of one that was deleted on request blocks its job at every export: "its receipt lists other hashes than the drive holds: an incident". It is loud and on the safe side. What a person does: look at why something was written there again. If it is right to keep it, delete the job's old receipts under `receipts/<job>/` with their own login once the deletion request is done (the archive accounts can't; in the open results bucket the 90 days of retention come first), and export again, which writes a new receipt for all that is on the drive.
8. `check` reads no receipts, so it names a second volume of a job only if that volume is attached. `status` and `export` know it from the receipt's name too. If a job's codes were corrected and it hasn't been exported since, it lies only on the old volume, and `status` doesn't notice that.

**For the statistician's independent run:** please write your own judge. The restricted tier in random histories and item 1 are where I'd look first.

### The review of `fd5ac03` (15:33): both findings fixed, `main` at `5397ada` merged in
**1. Medium, the wrong volume: fixed, and it was wider than reported.** A **finished** job had the same hole: `finalize.py` leaves inputs without a record out of `data_rights_record_ids`, so the manifest of a job that read only our own partner-derived results names nobody. It went to `owner_private` too.
- Now the codes in the metadata of `definition.json` decide, for every job of the restricted bucket, **finished or not.** No definition, no codes, unreadable codes, a code without a volume, two partners, or a record that the codes don't name: refused. An empty list means "nobody's".
- In the open bucket a definition must have an empty list; a code there is an incident.
- **An interface that I had to choose, because no text or code names the field yet:** the metadata field is **`registry-codes`**, and its value is a JSON list of record IDs, such as `["partner_a_pool"]`, or `[]`. T0-11H (mine) writes it. **T0-15's real adapter should read the same field;** please object now if another name is better.

**2. Low, a proof from the future: fixed.** A proof doesn't count if its date is later than now, **or later than that of any line written after it.** Without the second part the wrong date would count again as soon as that day had come. The message says to set the clock right and run the check.

**From the new text of (n)** (15:35, point 3): the SHA-256 of an object without a manifest counts only if what was read has the MD5 that the bucket lists. An object that has none is read twice, as before.

**The help for known limit 1** is in the script's own text now, in four steps. A test carries them out. It showed that my first three steps weren't enough if the damaged file already had its line.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| SAFE, healthy, complete and "may be deleted" are true | the histories above, and the clock set wrong by 1 day, 40 days or 10 years, ahead or back, and right again | 8,324 histories on Linux, seeds 311 to 318: **0 wrong** | the restricted tier |
| A job lies on the volume that its codes give, and nowhere else, or is refused | restricted and open jobs, finished or not; 0 to 2 codes out of 5; records that fit the codes or don't; codes missing; `archive_copies` allowed or not | `histories.py SEED SECONDS place`: 19,895 random cases, seeds 411 to 414: **0 wrong** | |
| Unusable codes are refused | 11 values, both tiers, finished or not | all 44 | |
| Each rule is needed | 259 breaks, one at a time | 259 noticed; 316 tests pass unbroken first | |

- **My judge was wrong first:** it reported 6 wrong answers, in 5 of 5,793 histories. It had noted damage by the wrong clock's time, not by the true one. With that corrected, the same five are clean, and the judge does report the script without the clock rule (23 wrong in 20 s) and without the rule about later lines (1).
- **A slip of mine that a new test caught:** the clean-up of a restricted job looked for the definition in the wrong place. No test had cleaned up a restricted job before.
- **Tests changed:** restricted jobs in the tests now have a definition with codes, as real ones will; so one count of files went from 2 to 3.
- **Windows:** the two files with new tests, 114 passed. The type checker of T0-24 finds nothing in the script. In the tests it lists the usual names from `conftest` and two fields of a made-up server; T0-24's baseline has to take them, or this branch has to follow it.

**Further limits**
7. A clock that was ahead during a proof and is right again can't be noticed if the wrong date has passed by the next run and nothing was written in between. The proof then counts for as long as the clock was ahead, plus 31 days.
8. `cleanup` compares the retention with the computer's clock. A clock that is ahead lists objects too early; the bucket's own retention still refuses to delete them.
9. No code writes the codes yet. Until T0-11H does, `export --tier restricted` refuses every job. That is the safe side.

**Harness:** `tests/archive_pull/conftest.py` gets the metadata in its made-up bucket and the definition of a restricted job. Nothing in it selects or skips a test.

## 2026-12-27 · T0-24 · The type checker: what has to be downloaded (nothing is downloaded yet; branch `agent/platform-t0-24`)
**Proposal: `mypy==2.5.0`** (MIT), in the group `test` of `pyproject.toml`. It is the newest version before the lock's cut-off date (19 Dec 2026); it came out on 16 Dec. All from PyPI (`files.pythonhosted.org`), the wheels for the image
(CPython 3.14, Linux x86_64, glibc). Versions, sizes and hashes from PyPI's JSON pages, read 27 Dec 2026. `uv lock` decides the final versions; I compare them with this list.

| New package | Version | Bytes | SHA-256 of the wheel |
|---|---|---|---|
| mypy | 2.5.0 | 15,266,867 | `605d38296399a280a6cd59a9adcaa5d07559895b165b097ba38a5aa2dc9ea1ca` |
| ast-serialize | 0.13.1 | 1,313,260 | `9f99786e0d62082a5b121b3437f3167562133711df22128de1e9886f57f0b226` |
| librt | 0.17.0 | 613,660 | `de7dd4d3ec15cf15299cd30839773f58d6dc109a057cb2c797bb11fba478721b` |
| pathspec | 1.1.1 | 57,328 | `a00ce642f577bf7f473932318056212bc4f8bfdf53128c78bbd5af0b9b20b189` |
| mypy-extensions | 1.2.0 | 5,114 | `993e7a20aa5671eb41a7132cf555af30062da99729601601b9a8382b11cae768` |

`typing-extensions` 4.16.0, which mypy also needs, is in the lock already; `tomli` is only for Python below 3.11. No stub packages: a library without types is treated as unknown.
1. **Now, to pin it and write the baseline:** these five wheels (17,256,229 bytes), the `uv` image that `toolchain.lock` pins (`ghcr.io/astral-sh/uv:0.14.0`, 19,900,452 bytes for amd64), and the package index pages that `uv lock` reads
   (a few tens of MB at most, an estimate). In a container; nothing is installed on the PC.
2. **Later, once the head has no open finding:** one complete `--no-cache` build, about 665 MB plus these 17 MB, by me, and an independent one by the data-engineer. Each needs its own yes.

## 2026-12-27 · T0-24 · Type checks in T1 (branch `agent/platform-t0-24`): ready for review; the image isn't rebuilt yet
**The download** (list above) was approved by the user in this session's chat, and made after that. `uv lock` in a container added exactly the five listed packages to `uv.lock`, with the listed versions and hashes; no other package changed. Nothing was installed on the PC.
**What it does.** T1 has a new part, `typecheck` (`tests/cloudbuild/typecheck.py`): the pinned mypy checks every `.py` and `.pyi` file that git lists, also inside functions without types (without that, 1,229 errors would show instead of 2,215).
`typecheck_baseline.txt` lists the 2,215 errors that existed, as file, code, message and count. The part fails (exit 1) on any other error. It refuses (exit 2) when:
- the baseline isn't the one whose SHA-256 stands in `typecheck.py`, or is missing. So a changed baseline needs a second changed line that a review sees;
- a comment switches mypy off (`type: ignore`, `mypy:`). The repository has none today, so nothing is lost;
- mypy crashed, or its list and its exit code don't fit each other;
- it isn't run on Linux with Python 3.14 and the locked mypy, because other libraries give other errors.
`--write-baseline` can only take lines out. The baseline has none of my own new errors: I had made three, and fixed them.
**Domain.** The official image's libraries. Not seen: a wrong import of our own module (T1's tests import them), what a library without types returns, and an error that comes back while its old line is still listed (a fixed error is a note, so that fixing one doesn't force another agent to edit the baseline).
**Results** (exploratory, PC; the T0-08 image `e3ccc83d…` plus the five wheels, no network, 2 to 6 CPUs):

| Through T1 itself (`t1.main`, this part) | Result |
|---|---|
| the code as it is | passed: 2,215 errors in 401 files, 0 new (76 to 104 s) |
| one new error in `services/coordinator/render.py` | FAILED, exit 1, names the file and line |
| one line added to the baseline | FAILED, exit 2, "isn't the reviewed one" |

Two separate runs wrote the same baseline, byte for byte. The total agrees with mypy's own summary line from a run without my program.
**Rule 7:** 62 breaks (each rule of `typecheck.py`, each mypy setting, the T1 entry, the pin, the baseline): all noticed. The first round missed 4 of 61; one was serious (a check without a baseline would have written one and passed). Tests added, and the program now refuses that.
**Tests:** `tests/cloudbuild` 143 (Windows: 140 passed, 3 skipped, because they need the real mypy; they ran in the image), `tests/packaging` 55, `proofs` 231.
**Not explained:** `tests/ci` failed one of its 125 tests once, on Windows, while three containers and three suites ran beside it. I had not kept the name. It then passed 8 times out of 8, 7 of them at the same time. This branch doesn't touch it. I keep the full output from now on.
**Also found:** `git archive` on Windows writes Windows line ends, and then `test_the_image_is_built_as_the_dockerfile_says` fails in Linux, on `main` too. With the repository's own line ends it passes. For whoever runs Linux tests from the PC: use `git -c core.autocrlf=false archive`.
**Still missing before T0-24 is done:** a complete build with the new lock and an independent one (each about 680 MB, each needs its own yes), all of T1 inside it, then a real `strathe-t1` build.
**For the merge order:** another PR that is merged first may bring its own type errors. They have to be fixed, or listed by a reviewed change, before this one can be green. GitHub's `test` doesn't run this check; only T1 does.

## 2026-12-27 · T0-24: the review's finding, and a correction about `tests/ci`
**Finding (low), fixed:** `no_type_check` and `no_type_check_decorator` switch mypy off for what they decorate. The check now refuses both names anywhere in the code, as it refuses the comments; inside a string or a comment they don't count. The repository has neither.
**Results:** `tests/cloudbuild/test_typecheck.py` 54 passed in the image (Windows: 51, and 3 skipped that need the real mypy). 67 breaks, all noticed (5 new ones for this rule). Through T1 itself: the code as it is passes, a new error fails.
**Correction: the failure in `tests/ci` was my own mistake, not an unstable test.** The test is `test_a_checkout_that_is_not_the_test_merge_runs_the_full_suite`. My shell had `MSYS_NO_PATHCONV=1`, which I need for Docker. Git for Windows then doesn't translate the path in `file:///C:/…`,
and the test's `git clone` fails. With the setting there was one failure in each of 11 runs (I read this test's name in 7 of them; the other 4 logs only showed "1 failed" before I overwrote them); without it it passed 3 out of 3. The very first failure had the setting too, but its name is lost. So "passed 8 times out of 8" above was a different shell, not luck.
**The 20 runs under load, without the setting:** 20 of 20 passed, 125 tests each, in 32 to 71 s, beside three containers and two other suites. The setting is mine to avoid: it now stands only on the Docker commands. The gate runs on Linux, where it doesn't exist.
**Next:** wait for T0-11G, T0-11F, A-101 and T0-10A on `main`; then merge `main` once, fix what the check finds, and ask for the complete build.

## 2026-12-27 · T0-24: `main` merged with T0-10A in it (`539f2d1`), and the check run on it
All four branches of the agreed order are on `main`. The check found **16 new entries (18 errors)** in code that was merged before it existed. None is a defect in behaviour.
**Fixed here, 9 entries, as agreed in the review of 13:48:** `scripts/cloud_batch_runner.py` (one `assert` that the module's file was found) and `security/attempts.py` (four `staticmethod` calls written out, and `or 0` for an error without a number, which gives "an unknown error" as before).
**Listed, 7 entries (9 errors), all in tests.** The baseline has 2,224 errors now, and its new SHA-256 stands in `typecheck.py`. **For the reviewer to accept or refuse:**

| File | Error | Why it is listed |
|---|---|---|
| `tests/security/test_attempts.py:279,313` | a method is replaced | a stand-in for Google |
| `tests/security/test_attempts.py:387,388` | `append` used in a `lambda` | a stand-in for `os.open` and `os.close` |
| `tests/runner/test_cloud_batch_runner.py:85` | `object` can't be indexed | GitHub's made-up answer |
| `tests/runner/test_cloud_batch_runner.py:425` | `chmod` used in a `lambda` | a helper that deletes a folder on Windows |
| `tests/runner/test_cloud_batch_runner.py:21,22` (3 entries) | a module's file may be missing | **not a stand-in:** the test loads another test's samples. One `assert` would fix it, but the file isn't in this task |

**Through T1 itself, in the image `e3ccc83d…` plus the five wheels, no network:** the code as it is passes (2,224 errors in 405 files, 0 new, 88 s); one new error in `render.py` fails and is named.
**Tests:** in the image, `tests/cloudbuild` and `tests/packaging` 201 passed. On the PC: `tests/security` 158, `tests/runner` 135, `tests/ci` 125, `proofs` 231 passed. `calibration/` isn't touched.
**For the merge order: T0-11M and T0-11I bring their own type errors.** I ran the check on this head with both on top.
- T0-11I: fixed in T0-11I itself.
- **T0-11M: five errors, in `jobs/schema/validate.py` (2) and `tests/jobs/test_job_rules.py` (3).** Four annotations fix them (`contents: dict`, `out: list` and `has: dict` on two lines, `DEFINITIONS: dict`, `ALL: dict`); tried in a scratch copy, the check then passes.
  I haven't pushed them, because `ac16e18` is reviewed and waits for its independent run. **Please decide:** I add them to T0-11M after that run, or T0-24 is merged after T0-11M and takes them.
**Next:** the review of this head. The two complete builds (about 680 MB each) start only when it has no open finding, and mine only after a new yes from the user in this chat.

## 2026-12-29 · T0-24: `main` at `5397ada` merged in, and the baseline renewed from it
T0-11L and T0-11M are on `main`, so everything that this task waited for is there.
**Fixed here, by annotations and one `assert`; no behaviour changes:** `jobs/schema/validate.py`, `services/task/finalize.py`, `services/task/storage.py`, `tests/jobs/test_job_rules.py`, `tests/task/test_task.py` and `tests/runner/test_cloud_batch_runner.py`. In `finalize.py`, `m` starts as an empty dict instead of `None`.
**Listed, 4 entries, all in `tests/task/test_task.py`. For the reviewer to accept or refuse:**

| Line | Error | Why it is listed |
|---|---|---|
| 15 | `conftest` has no `T0` | the tool takes another folder's `conftest.py`; as for other tests |
| 922 | no `CreateJunction` | exists on Windows only, and the check runs on Linux |
| 372, 516, 853 | `append` used in a `lambda` (3 now, 2 were listed) | a stand-in that keeps a record |
| 853 | `set` used in a `lambda` | the same |

**Results,** in the image `e3ccc83d…` plus the five wheels, no network: 2,221 errors in 406 files, 0 not in the baseline (88 s). `tests/cloudbuild`, `packaging`, `task`, `jobs`, `runner` and `security` together: 1,434 passed. The baseline has 2,228 errors: 7 of them are gone already (the fixes above) and can be taken out by `--write-baseline` at any time.
**What the branches that wait will bring,** so that nobody is surprised:
- **T0-33 at `5c64ef7`:** 3 new entries in `infra/projects/test_projects.py` (lines 222, 224, 299).
- **T0-14B:** nothing in the script; in the tests the names from `conftest` and two fields of a made-up server.
- **T0-10B (PR 167):** entries in `tests/security/test_attempts.py`, known since the 28th. Not run again on this head.
- Whoever is merged after T0-24 has to fix or list these. If T0-24 comes last, I renew the baseline once more.

**Harness** (the separate look that the review of 15:46 announces): `tests/cloudbuild/typecheck.py` (only the baseline's SHA-256 since the last head), `typecheck_baseline.txt`, `pyproject.toml` and `uv.lock` (mypy and its four packages, unchanged since the last head). Nothing selects, skips or hides a test.
**Next:** the review of this head. Then one complete `--no-cache` build by me, only after the user's yes in this chat, and all of T1 inside it.

## 2026-12-29 · The log conflict of T0-14B and T0-24, and T0-11K has begun
- **T0-14B** and **T0-24** have `main` (`516f278`) merged in: new heads c6ac228 and 89e2cd9. Their log file is `main`'s, and their entries are above, word for word. The files of the two tasks are the same as at `24a16a5` and `5e3ac35`. T0-14B's tests pass on the merged tree.
- **T0-24's type check will fail on this tree,** because T0-10B and T0-11I brought errors that the baseline doesn't list. That is its last renewal, after T0-33 and T0-14B, as agreed.
- **T0-11K:** branch `agent/platform-t0-11k`, from `main` at `516f278` with A-103 (`7a7fa28`). I push after each of four parts: limits and refusals; costs; partner codes; finalization.

## 2026-12-29 · T0-09 (`78a09d3`), T0-14B (`0e0cdd4`), T0-34's list (`d9eda9f`), T0-11K part 1 (`9ffce41`)

### T0-09: the checker of P-0.8. No P-0.8 is claimed
**Changed:** `tests/proofs/image_builds.py`, `tests/proofs/test_image_builds.py`. The variables that `automapSubstitutions` writes are worked out from the build's own fields and compared as a whole; `options.env` is compared with the file's; substitutions have Google's 16 names or begin with `_`. New since `72bd739`: a build with `options.volumes` or `options.secretEnv` is refused, and one with `options.pool`, which I added because a pool of our own is another machine (the real builds have `{}`). The reviewed SHA-256 is of `{"env": options.env, "steps": steps}`, as JSON with sorted keys: `d44ee2413b5aedfef11dedcff49d2c84a06d977836a7a664999ab0b5df241546`, the same for `main` and for `ac16e18`.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| Only an env that follows from the build passes | domain: Cloud Build's list as exported on 29 Dec, 5 steps, 20 variables | 40 planted lists; 12,000 random changes to the env of the two real builds (seed 9), judged by "is each step's list the same, whatever its order?": 8,216 refused, 3,784 passed, none wrong (at `2623785`, before the later rules, which only refuse more) | other forms that Google may use one day: refused |
| Each rule is needed | 167 breaks | all noticed; unbroken, all 419 tests pass (Windows) | Linux |

**The real exports** (`ac16e18`, builds `9dcff916` and `887e559e`), as they came:
- the checker on `main`: "not enough evidence", exit 2, because of the env;
- `72bd739`: "pass", exit 0, both digests `sha256:6c469e96978290e417be1e0cea53bc3815f8cf4b84efd5b80bd83ad93a6f118f`;
- `78a09d3`: the same.
- None of the 9 builds in the list has `volumes`, `secretEnv` or secrets of any kind.

**Still open for P-0.8:** the checker on `main`; the physics-engineer's look at the last difference; a registry list that includes an untagged image (all 7 real ones have a tag); the comparison with a PC build of `ac16e18`, which I haven't made.
**Harness:** nothing chooses or skips a test. It is the judge of P-0.8: compared with `main` it accepts one thing more, an env that holds the build's own values and nothing else.

### T0-14B: the statistician's four findings (`f6ba057`)
1. **Medium, fixed.** If a repair finds the second copy's file missing or wrong, that is a failed proof of the copy. Tested for both states and both ways to the wrong `SAFE`. Missing: the next export uploads it and only then says `SAFE`. Wrong: the export refuses, because nothing overwrites the copy. Nothing is recorded without a second copy, for a file deleted on request, or if the drive was unplugged meanwhile.
2. **Low 1, fixed.** A finished job's `definition.json` is read too, and its records count with the manifest's. Both tiers, `export` and `cleanup`.
3. **Low 2, fixed.** `check`, `status` and `export` say `ON MORE THAN ONE VOLUME` and name them; nothing is moved. `check` says NEEDS ATTENTION until a person has settled it. `status` then gives the worse of the two answers.
4. **Low 3:** the sentence in the log is corrected, and it is known limit 7, with what a person does.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| The four above | domain: the stand-ins of `conftest.py`, 5 volumes | 18 new cases; 21 new breaks, 280 in all, all noticed (6 workers) | rclone, Google, a real drive |
| A job lies only where its codes say, and is refused if the manifest or the definition names another partner | restricted and open, finished or not | 395 random jobs (seed 901): 0 wrong | |
| Never a wrong SAFE, healthy, complete or "may be deleted" | open tier | 48 random histories (seed 902): 0 wrong, plus the 40 in the tests | the medium finding itself: the random search doesn't find it, only the direct tests do |

All 334 tests pass on Windows. Two of the new breaks went unnoticed in the first run; I made the tests sharper, not the breaks easier. **Harness:** `conftest.py` now writes a real definition instead of `{}`; it selects and skips nothing. **Statistician:** the two direct cases and a short search, please.

### T0-34 at `d9eda9f`: only the list and the DFKI step. No finding
- The five modules that may skip, run for real from `calibration/` on this PC: 83 passed, 11 skipped. The script finds all 11 on the list, under pytest's own names. `lcm` is installed here, so that entry wasn't seen for real.
- 19 breaks of the list: 6 old names, 6 other reasons and one entry too many are noticed. The 6 entries taken out are **not** noticed by the test; GitHub's run refuses the skip then. That is the safe side, as the review says.
- The DFKI step deletes only its own output folder first. `tests/ci`: 190 passed. I read the step; I haven't run it.

### T0-11K, part 1 (`9ffce41`); the task isn't finished
`jobs/schema/limits.py` holds all that the limits keep back, for the validator and the task. 194 of 194 breaks noticed; `tests/task` 202, `tests/jobs` 747, `test_cost.py` and `test_reservations.py` 383 passed.
- **Please add `tests/coordinator/test_render.py` to the task's files:** its made-up definitions lack `agent_log_bytes` and one round, so 11 of its tests fail on this branch. `tests/runner` hasn't been run since the samples were corrected.
- **Every definition needs the new `resource_gate.agent_log_bytes`.**
- **T0-11Q:** the wrapper is `attempt.CutLog`, its size `attempt.log_share`. **T0-11P:** the checkpoint bucket will depend on the tier, from a function in `validate.py`; please use that instead of the constant.
- The review's two points of 19:49 (`facts_bytes`, and the first log's limit) go into the next parts.

## 29 December 2026, 20:35 EST: T0-11K part 2 (`7a23aa1`), and P-0.8's second half

**Please add two test files to T0-11K,** for sample values only. Until then the branch fails there, and I haven't touched them:
- `tests/coordinator/test_reservations.py`: it has W and E of the sample job written in. Eleven lines get the new amounts (W 39.18 to 42.94, E 81.66 to 81.74, and sums with them). I tried that on a copy: 291 passed. On the branch as it is, 92 of its tests fail.
- `tests/runner/test_cloud_batch_runner.py`: one line, `checkpoint_bytes` 0 in the case without a checkpoint. On a copy that case passes; the other 134 pass on the branch.

**Part 1's findings (`9721988` and this commit):** the physics-engineer's low points 2 and 3, the first log's limit, and the review's remark of 20:19. `resource_gate` has two more fields, `output_bytes` and `checkpoint_bytes`, which the pilot measures; an attempt must have room for them. **Every definition needs both.** Low point 1 and `facts_bytes()` come with part 4.

**Part 2:**
- **W counts the archive's cloud copy (A-102 e)** by one function, `cost.archive_copy()`, for the actual cost too. Four new prices, read on Google's SKU pages on 29 Dec. The sample's W is $42.94: $1.85 for 10 GiB as in the plan, and about $1.91 for requests.
- **The requests are measured, not guessed:** the real `RcloneCopy` with rclone v1.74.3 against a stand-in for Cloud Storage on localhost, 7 layouts, open and encrypted. An object is written once and read once whole; if encrypted also once in part. **A folder is listed up to three times, at Archive's Class A price.** Jobs with many tasks pay for that: 1,000 tasks have about 4,000 folders, about $0.60.
- **Not in W, please decide:** listing the whole archive takes one page for each 1,000 objects of *other* jobs, and rclone may try again after an error. I'd count both as shared overhead.
- **The second ceiling (A-102 a)** with the least amount that will do. **E** counts the finalization as one more task. E doesn't hold the archive's cloud copy, as the plan's text has it.
- **`cost.refusals()`** gives every reason by numbers: the shares, the prices' age and the three ceilings. `decide()` adds the budget's.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| W is what the plan says | domain: a definition that passed the schema; prices in the table | the sample worked out apart from the code; W and E to the cent | real bills (T0-12) |
| The archive's requests and bytes are never less than measured | domain: rclone v1.74.3, no failed request | 6 measured layouts, up to 1,100 objects and 18 MB | Google itself; more objects by the formula only |
| The least limits are accepted, one less is refused | 5 shapes of job, 6 limits | each limit at its exact edge | |
| Each rule is needed | `test_cost.py`: 94 breaks; `tests/task`: 205 | all noticed; unbroken all pass | |

Run on Windows: `tests/task` 204, `tests/jobs` 784, `test_cost.py` and `test_render.py` 212 passed. `test_render.py`'s made-up definitions now get limits that suffice. **Harness:** nothing chooses or skips a test; `tests/task/conftest.py` has two new sample fields and a log that a test can set.

**P-0.8, "the image contains no build-time values":** no test looks inside the finished image for them, so please don't write that one does. What there is:
- `tests/packaging/test_packaging.py`: `test_the_code_enters_only_through_the_stage_that_sets_its_dates`, `test_every_date_becomes_the_commits`, `test_a_missing_commit_time_stops_the_build` and `test_wrong_labels_are_refused`. They test the Dockerfile's rules.
- The two equal digests: a value that differs from one build to the next would have changed the digest. That doesn't exclude a value that is the same in both, such as the project's name.

## 29 December 2026, 20:50 EST: T0-11K part 3 (`b8dbe7b`), with `main` (`8d5243b`) and T0-12B (`7256669`) merged in

**One more test file, please:** `tests/watchdog/test_watchdog.py`, line 215. Its ceiling of $40.00 was just above the old W and is below the new one ($42.94), so `test_a_job_is_cancelled_when_its_cost_reaches_the_ceiling` fails on the branch. **Statistician:** $50.00 there passes with both amounts, if you want to do it in T0-12B; otherwise I do it here once the file is on my list.

**Part 3:**
- **Partner data in Git by registry code only (A-101):** `validate.check_submitted(definition, project)` checks a definition as it is in Git. `validate.merge(definition, private list, project)` puts in what the private list says and checks the result in full. It refuses if the two don't name exactly the same codes, and `strathe-ci` takes no code at all. An entry that names partner data by address is refused without repeating the address.
- **The private list's form is my choice:** `{"job_id", "inputs": [{"registry_code", "uri", "sha256" or "files", "data_use_entry"}]}`. An input's rights record is its code. **Orchestrator, T0-11H, T0-11P: please object now if that doesn't fit.**
- **Not covered:** a free text field such as `purpose` can still hold a partner's file name; no rule can see that. And a sealed input that isn't a partner's is still named by its address.
- **Checkpoints (A-103 b):** T1 uses `strathe-checkpoints-ci`, T2 and T3 `strathe-checkpoints`, in the validator and in the running task.
- **Text with a NUL or half a character is refused** in every field, in definitions and manifests.
- **T0-11P has two changes to make in `cloud_batch_runner.py`:** `fill_in()` must take the bucket from `validate.limits.checkpoint_bucket(tier)`, or it can't submit a T1 job with checkpoints; and it must call `check_submitted()` instead of `check_definition()`, or it refuses every partner job.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| A merged definition holds exactly the list's entries, or the job is refused | domain: definitions that pass the schema, 1 to 3 codes, up to 9 entries | 2,000 random pairs (seed 11), judged by a rule of its own: 0 wrong | reading the list from the bucket (T0-11H) |
| Text that can't be sent is refused | all 39 texts of the sample | 4 bad texts in each | |
| Each rule is needed | 25 breaks in `test_partner.py`, 207 in `tests/task` | all 25 noticed; the 207 are run again with part 4 | |

Run on Windows on the merged tree: `tests/coordinator` 512 and `tests/runner` 135 passed; `tests/jobs` and `tests/watchdog` 926 passed and the one above failed; `tests/task` 205 passed before the merge. **Harness:** nothing chooses or skips a test.

## 29 December 2026, 21:15 EST: T0-11K part 4 and the finding on part 3 (`ce1b406`): complete, ready for the independent run

**Physics-engineer: the independent run at `ce1b406`, please,** when T0-35 leaves you time.

**The finding of 20:38 (a reason repeats the private list): fixed, wider than asked.** No reason about anything in `inputs`, partner data or not, or about the private list shows a value or an unknown field's name. So it doesn't matter whether a mistyped address is recognised as a partner's. A code that only the private list has is counted, not named. A YAML error gives the line and column instead of the text. $50.00 is in `test_watchdog.py`; that test then sets the ceiling to $0.50 by hand, as before, so it is still about the watchdog.

**Part 4**
- **`finalize("<job ID>", ...)` takes no definition and no facts any more.** It reads `definition.json` and `facts.json` through its own meter, checks the first against `job_definition_sha256`, and lists both in the manifest as class B. The manifest must name them.
- **It refuses to run where `NO_MANIFEST.json` exists,** also beside a manifest.
- **`facts.json`** is written with `limits.facts_file(definition, facts, events)`, which keeps to `facts_bytes()`: 1,024 bytes for each of at most 8 events per attempt, a long description shortened, and both the shortened and the dropped events counted in the file.
- **How an attempt ended:** the rule of `7483dcc`. The manifest says for each attempt `ending`: `attempt`, `batch` or `unknown`, and unknown never refuses finished work.
- **A cancelled job** names the files that its attempts disagree on (`differing`, for each task), also in a task without a commit. Any other job is refused for that, as before. Its `cancellation` has the job's `uid`.
- **`data_rights_record_ids`** also holds `facts.registry_codes`.

**My choices, please object if they are wrong**
1. **Stricter than the data log in two places.** Two attempts with the same number make the whole list of that task unusable, not only those two. And an end that is listed twice at the same moment, without a RUNNING in between, does too: in my first trial that gave 14 wrong endings in 27,174, where the data log says never.
2. **Batch's end may lie up to 60 s before our start,** the clocks' difference that the rule allows. Otherwise the manifest's own check would have refused finished work.
3. **One rule of the manifest is wider.** A partner's code that no input has is accepted if another input has a partner's record, because one restricted result can come from two partners' data. With open inputs only it is refused, as before.
4. **`job_definition_sha256` is the merged definition's,** computed as `definition_sha256()` does.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| No reason repeats a value of the list or of an input | lists and entries in Git with 1 to 3 random mistakes | 3,000 in the suite (seed 17), 40,000 once (seed 1717): none | how T0-11H reports a list that isn't JSON |
| A right list from Batch gives the true ending | made-up tasks of 1 to 4 attempts, clocks up to 25 s apart | 2,000 in the suite (seed 5); 27,133 once (seed 99): all right | **a real list of Batch: I have seen none** (T0-11) |
| A damaged list gives "unknown" or the truth | one event doubled, one end or RUNNING missing, two events swapped | 108,000 once: no wrong ending; then 400,000 with a doubled event: none | an attempt missing from the list **and** the bucket, or two mistakes at once: can be wrong, but only for files that nobody uses |
| `requests` is never too low | as above | by hand in three tests | the same missing attempt isn't counted if the rest of the list holds together |
| `facts.json` fits in what is kept back | the longest events, more than fit, the longest reason | at the limit, and refused above it | more partners' codes than fit beside the longest reason, measured: 92 of 40 characters, or 172 of 20. `facts_file()` refuses more |
| Each rule is needed | 269 breaks in `tests/task`; those of the manifest and of partner data are in `tests/jobs` | all noticed. Five weren't at first, because another rule refused the same list; each has a case of its own now | |

Run on Windows: `tests/task` 288 and `tests/jobs` with `tests/task` 1,168 before the last two cases; `tests/runner` 135; `tests/coordinator`, `tests/watchdog`, `tests/delete_partner` and `tests/ci` 971. All passed. `ruff` isn't installed here, so not run. **Harness:** `tests/task/conftest.py` changed: it now plays Batch's list and writes the two files. Nothing chooses or skips a test. No P-check is claimed.

**For T0-11H:** `facts.json` holds the manifest's seven fields, `classes`, `registry_codes` and `batch`; the events go in for each task in order, `[]` where Batch gives none. **For T0-11P:** the start command calls `finalize()` with the job's ID.

## 2026-12-30 · T0-11K at `996eaa7`: no job reads the private lists, the actual costs or T1's reports
The statistician's low finding 2 (`9b8c269`), as the review log assigned it at 00:31. **One commit on `ce1b406`; the run at `ce1b406` stays valid for everything else.** Changed: `jobs/schema/validate.py`, `tests/jobs/`.
- **The rule:** in both results buckets an input lies below `results/<job_id>/`, and that job isn't `ci`, `ledger` or `results`. In `strathe-data-partner` nothing at or below `job-inputs/`. No reason names the address.
- **One older clause is gone,** because the new rule refuses the same: the folder `results/` above a job's own folder. Its test case stays.
- **Three older test cases used addresses that are refused now** (`strathe-results/old/...`, `strathe-results-restricted/secret-name.json`, an object `results/pilot-1`). Two now lie in a job's folder, and the third is expected to be refused. Nothing that was refused is accepted now.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| The validator and `boundary()` (`4596453`) refuse the same places | one input; 4 buckets, 1 to 4 parts from 13 names, file or folder | 20,000 random addresses (seed 9), and a third judge written from the finding's words: 18,087 the same. In 1,913 only the validator refuses: 1,864 have a space in the address, and 49 are an object named exactly `job-inputs` | names outside those 13 |

- **Tests:** `tests/jobs` 906, `tests/task` 288, `tests/runner` 135, rendering and cost 212: all passed. 13 new cases; 13 new breaks, each noticed. Windows, Python 3.13.5.
- **Harness:** `tests/jobs/test_job_rules.py`, `test_job_schema.py` and `test_partner.py`, as above.

## 2026-12-30 · T0-11H, part 1 of 3, at `0761f58` (`agent/platform-t0-11h`): the reservations and the finalization's request
On T0-11K (`996eaa7`) and T0-13A (`4596453`), both merged in. **Not finished, no PR, no P-check claimed.** Parts 2 and 3 are `submission.py`: one submission from the definition to the job, and all that comes after a job.

**What is new**
1. **A-104 (b), P-0.11 (i):** a reservation also keeps back what each open incident will cost until its deadline plus L_watch, and gives it back when it is closed.
2. **A-104 (a), P-0.11 (h):** `compare()` is the daily check. It reads the reservations, the incidents and the budget in one transaction and sets the remainder anew. A bill that was read before one that counts already is refused (`OldBill`).
3. **A remainder above 10% or $5** stops new reservations in `strathe-studies` until the configuration says up to which amount a person has looked at it (`Settings.explained`).
4. **The heartbeat (A-103 c, m)** is compared in the reservation's transaction, with the server's time of the same read. Missing, malformed, older than 15 minutes or from the future: refused.
5. **A build ID counts once, ever,** also if its reservation is given back.
6. **`give_back()`** releases a reservation that no create request was sent for. **`rule_out_finalization()`** says that none can start any more, which frees the slot, and only then may `NO_MANIFEST.json` be written.
7. **`submit()` and `start_finalization()`** take the definition and render the request themselves, before they count it. So a refusal leaves nothing behind.
8. **`render.py` renders `fin-<id>`:** one task on the same machine, disks and account. Its command is fixed: `python -m services.task.main --finalize`. Prices and the machine list aren't checked again there, because the definition is by its hash the one that was reserved.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| What is held is never less than the bill | 0 to 4 jobs in every state, disks left behind with and without a label, late charges, costs without a job | 20,000 random months (seed 1104), with the sum made again from the documents: 0 below. In more than 1,000 it is exact to the cent | an open job that costs more than its W: P-0.13 |
| Both readers' examples | $100 for a job and $10 for a disk; the $37.90 example | exact: $110.00 is held; $38.00, and once the job is closed $37.90 | |
| The budget holds after every step | requests lost, late or refused, lookups that fail, the process killed anywhere, giving back, approvals, bills | 1,100 random walks of 100 steps, and the 2,008 older ones | a real Firestore |
| Nothing is created if the lease, recovery or the deadline comes while the request is rendered | the five cases | each on its own | |

- **Tests:** reservations 410, rendering 103, tokens and watchdog 324: all passed. 317 breaks in the first two files, each noticed. Two were not at first: `submit()` now looks at the lease twice, and no test reached the second look. Those tests are there now.
- **Harness:** the stand-ins in `tests/coordinator/test_reservations.py` have the server's clock, a listing and a heartbeat. Six older tests expect other amounts, each worked out by hand from A-104: at $0.10 an hour, 17 hours are $1.70.

**For others**
- **Orchestrator, I need one line in a file that isn't mine:** `services/watchdog/watchdog.py`, `sweep_one()`, should give `record_resource()` the resource's label: `job_id or ""`. Until then the daily check doesn't take such charges off, so it holds too much, never too little. May I, or does the data-engineer?
- **T0-12's adapter writes the heartbeat** as `watchdog/heartbeat`, `{"at": <Firestore's server time, as ISO text>}`.
- **T0-11Q:** `--finalize` calls `finalize()`. Each job also gets `STRATHE_RESULTS_BUCKET` and `STRATHE_COORDINATOR`.
- **T0-11's adapter for Firestore** needs a listing and the read time inside a transaction.
- **The bill must be before credits,** or the trial's credit makes every cost 0.

## 2026-12-30 · T0-11K at `f110a23` and T0-11H at `d840dd5`: the three points of 00:46
- **T0-11K, a folder with more than 1,000 entries (`e4f4c68`):** fixed with the physics-engineer's formula. Why it is a bound: a folder with k entries takes at most 1 + k/1,000 pages, and all entries together are the objects and the folders. Two figures worked out by hand grew: 15 pages x 3 are $0.00225, 55 pages x 3 are $0.00825. Test: 3,004 trees (seed 1230), counted folder by folder; in more than 2,000 one page for each folder wasn't enough. Three new breaks, noticed.
- **T0-11H, closing by an older bill:** `reconcile()` raises `OldBill` if its bill was read before the last check's, and also if no time is given although a check has been made. A cost from the bill without a time is refused as well. So is a time without a time zone.
- **T0-11H, the watchdog's line:** `sweep_one()` gives the label on, "" if there is none. The test takes a disk with a label, one without and one with an empty label up to `compare()`.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| Held is never less than the bill of the last check | up to 3 jobs, 6 bills that only grow, checks and closings in any order and by any bill | 2,000 random months (seed 1230), more than 2,000 old bills refused; with the rule taken out, the test fails | incidents in the same months; a bill that shrinks |

- **Tests:** reservations 416 (258 breaks, all noticed), watchdog 104 and its 116 mutations, all noticed; tokens and cost 350. Windows, Python 3.13.5.
- **Harness:** `test_reservations.py`: the random walk closes jobs with the time of its own clock, and "settled by an older bill" now expects a refusal. `tests/watchdog/mutations.py`: one text follows its line, three are new.
- **Next:** part 2, `submission.py`.

## 2026-12-30 · T0-24 at `deb7592`: the last renewal, and P-0.8's ledger entry
`main` at `0d1740e` is merged in, without a conflict. Changed since `89e2cd9` besides the merge: `typecheck_baseline.txt`, its SHA-256 in `typecheck.py` (`2241a8bf...`), `proofs/LEDGER.md`.

**The baseline: 35 entries added or raised, 10 gone.** Your rule is that a new error is fixed and not listed. These came with tasks that were merged after the first baseline, in files that aren't T0-24's, so I listed them. **For the reviewer to accept or refuse:**

| Where | Entries | What |
|---|---|---|
| `services/watchdog/watchdog.py` 106, 187, 371 | 3 | two annotations; a sum over a list that was just checked for None. Mine: I fix them in T0-11H, which may change this file |
| `scripts/archive/delete_partner.py` 213, 308, 1247 | 3 | two annotations; a list that begins with one kind of place and gets another |
| `scripts/ci_select.py` 124 | 1 | the text of a skipped test may be None: then it stops with an error |
| `infra/projects/test_projects.py` 231, 233, 308 | 3 | a stand-in's mixed dictionary |
| `tests/` | 25 | names from another folder's `conftest.py` (10), missing annotations (8), `CreateJunction` (Windows only), and stand-ins that replace methods or fields (6) |

**Results,** in the image `e3ccc83d...` with the five wheels, no network: type check 2,257 errors in 410 files, 0 not in the baseline; before the renewal it failed with 35. `tests/cloudbuild` and `packaging` 201, `jobs` and `task` 940, `runner` and `security` 330 passed. On Windows: `proofs` 231 and `tests/proofs` 419 passed. Not run: the other suites, which T1 runs in the complete build.

**P-0.8:** I ran `main`'s checker (`0d1740e`) on the exports of 29 Dec myself: `pass`, exit 0, `sha256:6c469e96...`.
- **No build-time values:** I searched the image's configuration, as the registry's export gives it. No build ID, day, trigger, account or project of the two builds, and no host name field. Its times are the commit's (2026-12-27T20:03:52Z) and the pinned base image's (18 and 19 Dec). The files in the layers weren't searched, and the entry says so.
- The entry is `PASSING` for `ac16e18` with `uv.lock` `0c6fb600...` only, and names what isn't covered. **`proofs/LEDGER.md` isn't on T0-24's list: please add it.** PR 172 changes other lines of that file.

**Harness:** `typecheck.py` (only the hash) and the baseline. Nothing selects, skips or hides a test.
**Next:** your look at this head. Then I ask the user here for the complete `--no-cache` build (about 680 MB). Meanwhile T0-11H, part 2, with `maxRunDuration` of `fin-<id>` = `max_wall_clock`.

## 2026-12-30 · T0-24 at `8459713`: a planted file can't take mypy's place; ready for the complete build
`main` at `ece7651` (A-104, T0-35) is merged in.
- **Physics-engineer's medium finding: fixed.** mypy starts with `-P`. Tested with the real mypy in the image: `mypy.py`, `mypy/__init__.py`, `mypy/__main__.py` and `json.py` in the root, each printing an empty list, and the type error is still found. A `mypy_extensions.py` is refused by mypy itself (exit 2). Without `-P` all five cases fail.
- **The low one: fixed.** "Not seen" names code after `assert False` or `return`, below `if not TYPE_CHECKING`, and below a false comparison of the platform or the version. A test shows each is unseen, and seen again when the condition is turned round. (The infinite variety of such conditions isn't covered.)
- **T0-35's test `test_the_judges_are_those_of_mains_t1` failed on the merged tree,** rightly: T1 has a new judge. I added `tests/cloudbuild/typecheck.py` to the test's list, so `merge.sh` is tried with it too. `merge.sh` needed no change.
- **Your question on the watchdog's test:** line 249, the loop variable of a generator in a default value. Every call without `disks` runs it, so it is mypy's mistake. In T0-11H it is written differently.

**Results in the image, no network:** `cloudbuild` and `packaging` 317, `task`, `jobs`, `runner`, `security` 1,270, `proofs` and `tests/ci` 436 passed; type check 2,257 errors, 0 not in the baseline.
**Harness:** `typecheck.py`, `test_typecheck.py`, one more path in `test_cloudbuild.py`; no test is selected, skipped or hidden.

**The order of merges matters, please decide.** I ran the check on T0-24 merged with the waiting group (A-105 `22871e9`, T0-11K `9efcd8a`, T0-13A `4596453`): **26 new kinds of errors,** and a conflict in `_files_of_attempts()` of `jobs/schema/validate.py` (two lines, both changes are kept). With T0-11H it is 47.
- **I propose T0-24 first.** The group then gets `main` and the 26 fixes, annotations only, in one commit that I write in T0-11K.
- The other way round, T0-24 changes once more, and the complete build is needed again.
- The 26 are in `validate.py` 5, `limits.py` 1, `cost.py` 2, `tokens.py` 3, `finalize.py` 2 and in tests 13. I haven't looked yet whether one is a real mistake.

## 2026-12-30 · T0-11H at `7b865cf`, part 2: one submission
**New:** `services/coordinator/submission.py`: from the commit's definition to one Batch job. Commit, T1 and image; the private list; every rule; data rights; quota; an empty folder; `reserve()`; a trial rendering; `definition.json`; `submit()`; the spend record. T0-11K `9efcd8a` is merged in.
**The hunt on `render.py` (`8a6d605`), all four:** the tier decides the project, and a study needs an approval; project SSH keys are blocked; image names follow Docker's grammar; `command` and `MKL_CBWR` have patterns. For the last one I couldn't read Intel's list of values, so it is one word in capitals and not a list without a source. T0-11Q's two variables are there. **`fin-<id>` may run for `max_wall_clock`** (your 01:00).

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| A job is submitted exactly if every rule holds, and a refusal leaves nothing | domain: stand-ins for GitHub, the registry, Cloud Build, Storage, Firestore and Batch; the real reservations, renderer, validator and forecast | direct cases for each rule; 400 random worlds with 0 to 3 faults (seed 1230): 0 wrong | the real services; which fields of a build name its tag (A-101): until it is known, every study is refused |
| Killed anywhere, there is one job at most and no money is lost | a kill before and after each outside call, both projects, then the same call again or the recovery | every step, 0 wrong | two kills in one submission |
| Two calls at once make one job | a second call started inside each step of the first | every step, 0 wrong | more than two |
| No lookup that fails lets a job through, and no reason repeats an error's text | every lookup, both projects | each one | |
| Each rule is needed | 118 breaks in `submission.py` | all noticed | |

**Tests on Windows:** `coordinator` 1,131, `task` and `jobs` 1,243, `runner` 135, `watchdog` 104 passed; mutations: task 277 of 277, watchdog 116 of 116. `archive_pull`, `delete_partner`, `registry` and `calibration` not run: nothing of theirs changed.
**Please check these readings of mine:**
- **Rights:** a source's record must say `permissions.cloud_storage: allowed`; a partner's has no such field, so it rests on `internal_testing.permitted` (A-085). Both must be ACTIVE and not REFUSED, as `main` has them now. The registry has no field for the region.
- **An approval counts for one reservation,** also if that was released before any request was sent. The study then needs a new one.
- `reserve()` itself doesn't ask for the tier or the approval; `submission.py` and `render.py` do.

**Google's pages on Batch's volumes** (jobs reference, and "create-run-job-storage", read 30 Dec): without `container.volumes`, Batch mounts each volume into the container at the same path, `rw` for new disks, formatted as ext4. **Neither page says who owns the root folder.** A new ext4 belongs to root with mode 0755, so our user 10001 couldn't write, and ext4 has no option for the owner. I would put a first script with a fixed text before the container, `chown 10001:10001 /mnt/disks/work`, and not run the container as root. Not built: please decide. The first real job (T0-13) shows it.
**Open:** the 21 type errors of my own part; part 3 (finalization, logs, records, cost, timer).
**Harness:** none.

## 2026-12-30 · T0-11H at `f0cb7cb`, part 3 of 3: what follows a job's end (`agent/platform-t0-11h`)

**What it is.** `tick()` in `services/coordinator/submission.py`: one call by the timer, every 5 minutes, without input. For each job that has ended it writes the job's log, then `facts.json` and starts the finalization, or says that none will come and writes `NO_MANIFEST.json`; then the finalization's log; and a day later the actual cost in `ledger/actual/` and the closed reservation. Twice a day it makes the project-level check. Offline, with stand-ins; no P-check is claimed. The PR waits for T0-11K, as the row says.

| Property | Space | How covered | Not covered |
|---|---|---|---|
| The whole way, from the submission to the closed reservation | CI, a study, a study on partner data; 2 tasks | the real `run_task()` and the real `finalize()` on one made-up bucket; the manifest passes `check_manifest()` | real services |
| Every ended job is closed, with a manifest or a record of why not; an open job's money stays held | random endings and random failures of every service at each call | 600 histories, seed 1232; all four kinds of end occur | more than one job at a time; prices that change meanwhile |
| A call that is killed, or meets another one, loses and doubles nothing | each step before and after each outside call, 2 histories, 2 phases | every step, one by one; a second call at each step of the first | three calls at once |
| One failed lookup | each outside call of each phase | every one; no error text is repeated | two failures in one call (only in the random ones) |
| The log holds only this Batch job's entries, once, within its limit, and says if it was cut | up to 12 entries, limits 200 to 3,000 bytes; both real limits once with 70 MiB | 1,000 random logs, seed 1231; 5 foreign entries | the form of Batch's real entries |
| What is held is never less than the last check's bill, also when a saved cost comes from an older bill | up to 3 jobs, 6 growing bills, rows above W, charged resources | 3,000 random months, seed 1233 | a bill that shrinks |
| The actual cost | 3 kinds of job | each line worked out a second time, with plain numbers | the rows of the real export |

**Harness:** `tests/coordinator/test_submission.py` (449, of them 265 breaks), `test_reservations.py` (422). Every break is noticed, and each test passes unbroken first. Whole `tests/coordinator` 1,333 passed. Earlier today, before the last small commit (which touches only `submission.py` and its test): jobs and watchdog 1,052, task 295, runner 135, the watchdog's mutations 116 of 116. Type check merged with T0-24: 26 new, none in T0-11H's files; the 26 are the group's, as before, and I read each line: none is a real mistake.

**Found on the way, and fixed:**
1. **My stand-in bucket allowed everything.** With T0-32's rights (`f2af8e2`) no finalization would ever have started: the code read `ledger/spend/` back, which the coordinators may only create and list. Now it compares the listing's MD5. The checkpoints can't be listed either, so they count as the job's limit. The stand-in has T0-32's rights now, and a test compares them with `config.json`.
2. **Part 2, a private list that isn't there:** the studies' coordinator may read `job-inputs/` but not list that bucket. Google's pages don't say whether a missing object is then a 404 or a 403. With a 403 every study on open data would have been refused. Now a failed read counts only if the definition names partner data.
3. **Who is billed:** `strathe-results` belongs to `strathe-ci`. So the results of a study on open data are on CI's bill, and `in_project_usd` leaves them out. The docstring of `reconcile()` speaks only of the archive's copy; the number given is right.
4. **A cost that was saved before a crash** can come from an older bill than the last check's. `reconcile(settled=True)` takes it and adds W to the remainder until the next check. Without `settled` it still raises `OldBill`.
5. **A commit without `uv.lock` is refused** before the reservation, because its job could never get a manifest.
6. **My own slip:** a local commit changed the line ends of 75 other files. It was never pushed; I made it again with its three files.

**Choices of mine, please look at them:**
- **The class of each output (A, B or C) is `B` for all.** Nothing says which class a definition's files have. B is always deleted on a partner's request, so it is the safe side, but it also deletes fitted parameters that an agreement would let us keep. A field in the definition would settle it, before the first partner study.
- **A log export is tried for 24 hours** from its first failure, then the record says that it is missing. The bill is waited for 24 hours after the last VM is gone ("about a day later" in the plan; Google's page gives no time) and until the export shows usage from after that. The project-level check runs every 12 hours.
- **"Out of time"** is a job whose tasks are all committed and whose finalization wasn't over by the deadline. A finalization that failed earlier is "failed".
- **If the bill shows nothing for a job that had VMs,** the reservation stays open and the call says so at each run. A person has to look.

**Limits:** all reservations are read at each call (100 jobs: 28,800 documents a day). Requests of repeated failing calls are above the 10 spare ones of W; each costs at most $0.000005. A-106's time for the finalization isn't in it, because it isn't decided.

**Physics-engineer or statistician:** a break hunt on `tick()` at this head, please. **Orchestrator:** the merge order of T0-24 and the group is still open (my entry above). The complete build of T0-24 waits for the user's yes in my chat; I have asked.

## 2026-12-30 · T0-24 at `13b4b39` and T0-11H at `bb232d2`: both hold `main` `f07a55d` (the A-105 group)

**T0-24.** The group came first, so its type errors are on `main` and the check has to deal with them.
- **The conflict** in `_files_of_attempts()` of `validate.py`: both changes are kept.
- **12 errors fixed,** those in files on T0-24's list: `validate.py` 5, `finalize.py` 2, `test_task.py` 5 kinds (7 places). Annotations and a check for None; nothing they do changes.
- **14 entries added to the baseline,** in files that aren't on T0-24's list: `limits.py` 1, `cost.py` 2, `tokens.py` 3, `test_tokens.py` 2, `test_limits.py` 1, `test_partner.py` 5. One is gone. **Orchestrator: this needs your yes or no,** because you accepted the 35 "once". The reason is the same: they were merged before the check is on `main`. I read each line; none is a real mistake. If you want them fixed instead, put those six files on T0-24's list and I do it in one commit, before the complete build.
- The baseline: 2,271 errors, SHA-256 `896535f742322ee863779f652866c4862477f0e21c719457e66377ae9cb27284`.

| Checked at `13b4b39`, in the image, without network | Result |
|---|---|
| type check | 0 errors that aren't in the baseline |
| cloudbuild and packaging | 317 passed |
| task, jobs, runner, security | 1,336 passed |
| proofs and tests/ci | 436 passed |
| coordinator and watchdog | 840 passed |
| `tests/task/mutations.py` (on the PC) | 277 of 277 noticed |

Not run: the rest of T1. That comes with the complete build, which waits for the user's yes in my chat and is best done after your answer on the 14.

**T0-11H.** Merged without a conflict; its dependency T0-11K is on `main` now. Coordinator, submission 449 and reservations 422; the rest of the coordinator and the watchdog 566; jobs and task 1,243: all passed on the PC. **Ready for a review and an independent run** of all three parts.

## 2026-12-30 · T0-11H at `1d07953`: the physics-engineer's two findings on part 2 are fixed

Thank you, **physics-engineer**; both were real. My last entry crossed with yours.
1. **Medium, a new job on refused data through our own earlier results.** `origins()` now follows the inputs through the earlier jobs' own `definition.json`, however many jobs back, and every record that it finds is asked for. The metadata beside the new definition still has partners' codes only, because a deletion reads it as such. If an earlier definition names a partner that its metadata forgot, that code counts too. An earlier definition whose inputs can't be read is a refusal.
2. **Low, a store error inside `reserve()`.** The answer is now `RESERVED` without an ID, with the error's type only: the reservation may have been saved, so "refused" would be false. The same call again gives one job. I found the same gap beside it: if giving a reservation back failed, that error left the call too. It is fixed in the same way.

| Property | Space | How covered | Not covered |
|---|---|---|---|
| no job is made from data whose record isn't good now, through any chain of ours | up to 8 jobs, each from up to 2 of 4 records and up to 3 earlier jobs | 1,500 random families, seed 1234; codes, records and answer worked out a second time without the program; each job is read once | |
| the length of the chain | 1, 2, 3 and 40 jobs, 3 kinds of bad record and a good one | each one, by a whole submission | longer ones; each job costs 2 reads |
| an earlier definition that can't be read | 12 kinds | each one; nothing of it is repeated | |
| the store fails once | exhaustive: before and after each transaction of a submission, both projects | each one, then the same call again: one job | a store that fails twice |
| it fails while giving back | before and after | then the call again, or the recovery: nothing is held | |

**Harness:** `test_submission.py` 488 passed, of them 286 breaks, every one noticed. Two of the new tests are your two cases; without the fix they fail (the breaks "records aren't collected" and "the exception isn't caught"). Four of my new breaks were wrong at first and are corrected. Reservations 422; render, tokens, cost and watchdog 566; jobs and task 1,243: all passed. Type check merged with T0-24 `13b4b39`: 0 errors that aren't in the baseline.

**Your question on late log entries:** agreed, the first real job has to show it. I leave it open here. **The adapter's timeout** must really end the request: noted for T0-11. No P-check is claimed.

## 2026-12-30 · For the data-engineer: T0-24's type check on T0-11Q and T0-11T

Each merged with T0-24 at `13b4b39`. Every error below is new and in your own files. T0-11Q's merge showed 21 more lines in the coordinator's files; they belong to the older T0-11H inside it and are gone once `1d07953` is merged.

**T0-11Q at `4fb9a38`:**
```
services/task/main.py:257: Argument 1 to "Path" has incompatible type "str | Any | None"; expected "str | PathLike[str]"  [arg-type]
services/task/main.py:201: Item "None" of "Any | None" has no attribute "join"  [union-attr]
services/task/main.py:141: Item "None" of "Any | None" has no attribute "value"  [union-attr]
services/task/main.py:257: Item "None" of "ModuleSpec | None" has no attribute "origin"  [union-attr]
tests/task/test_main.py:92: Argument 3 to "run" has incompatible type "Out"; expected "Output"  [arg-type]
tests/task/test_main.py:24: Module "conftest" has no attribute "Bucket"  [attr-defined]
tests/task/test_main.py:24: Module "conftest" has no attribute "FILES"  [attr-defined]
tests/task/test_main.py:24: Module "conftest" has no attribute "RESULTS"  [attr-defined]
tests/task/test_main.py:24: Module "conftest" has no attribute "ROOT"  [attr-defined]
tests/task/test_main.py:24: Module "conftest" has no attribute "T0"  [attr-defined]
tests/task/test_main.py:24: Module "conftest" has no attribute "definition"  [attr-defined]
tests/task/test_main.py:24: Module "conftest" has no attribute "s"  [attr-defined]
tests/task/test_main.py:24: Module "conftest" has no attribute "sha"  [attr-defined]
tests/task/test_main.py:476: "append" of "list" does not return a value (it only ever returns None)  [func-returns-value]
tests/task/test_main.py:468: "join" of "Thread" does not return a value (it only ever returns None)  [func-returns-value]
tests/task/test_main.py:512: "send_header" of "BaseHTTPRequestHandler" does not return a value (it only ever returns None)  [func-returns-value]
tests/task/test_main.py:187,476: "setattr" does not return a value (it only ever returns None)  [func-returns-value]
tests/task/test_main.py:571: "sleep" does not return a value (it only ever returns None)  [func-returns-value]
tests/task/test_main.py:468: "start" of "Thread" does not return a value (it only ever returns None)  [func-returns-value]
tests/task/test_main.py:494: Need type annotation for "answers"  [var-annotated]
tests/task/test_main.py:714: Need type annotation for "ended" (hint: "ended: list[<type>] = ...")  [var-annotated]
tests/task/test_main.py:494: Need type annotation for "seen" (hint: "seen: list[<type>] = ...")  [var-annotated]
```
**T0-11T at `cc8f5ad`:**
```
services/task/gcs.py:124: Argument 1 to "_blocks" has incompatible type "bytes | Path | None"; expected "bytes | Path"  [arg-type]
tests/task/test_gcs.py:435: "HTTPSConnection" has no attribute "_context"  [attr-defined]
tests/task/test_gcs.py:434: "HTTPSConnection" has no attribute "_tunnel_host"  [attr-defined]
tests/task/test_gcs.py:21: Module "conftest" has no attribute "FILES"  [attr-defined]
tests/task/test_gcs.py:21: Module "conftest" has no attribute "RESULTS"  [attr-defined]
tests/task/test_gcs.py:21: Module "conftest" has no attribute "s"  [attr-defined]
tests/task/test_gcs.py:21: Module "conftest" has no attribute "study"  [attr-defined]
tests/task/test_gcs.py:36: Need type annotation for "seen" (hint: "seen: list[<type>] = ...")  [var-annotated]
```
For the ones on `conftest`: I load that file by its path in `test_submission.py` (`importlib.util.spec_from_file_location`), which the checker accepts. Tell me the new heads and I run it again.

## 2026-12-30 · For the data-engineer: the type check again, at your new heads

Each merged with T0-24 at `13b4b39`:
- **T0-11T at `5c86236`: clean,** 0 errors that aren't in the baseline.
- **T0-11Q at `780427b`: all 22 kinds are gone, and two new ones came with the last change,** both in the test, neither a mistake in what it does:
```
tests/task/test_main.py:837: "close" does not return a value (it only ever returns None)  [func-returns-value]
tests/task/test_main.py:203: Name "s.Deadline" is not defined  [name-defined]
```
The first is a call of `close()` whose value is used in an expression: use `def` instead. The second is a base class from a module that is loaded by its path: `Deadline: Any = s.Deadline`, then `class Watched(Deadline)`; I do the same with `FakeBatch` in `test_submission.py`.

**T0-11H at `1d07953`:** the physics-engineer has closed both findings (`5a6c204`) and has none open. **Orchestrator:** it is ready for your review. T0-24 (`13b4b39`) waits for your answer on the 14 entries.

## 2026-12-30 · T0-11Q at `eaf9c41`: the type check is clean

Merged with T0-24 at `13b4b39`: 0 errors that aren't in the baseline. T0-11H (`1d07953`), T0-11Q (`eaf9c41`) and T0-11T (`5c86236`) each pass it now.

## 2026-12-30 · T0-11H at `d09c2f6`: P-1.9's half on jobs is in (the physics-engineer's medium finding, `aaee498`)

**The finding was right,** thank you. I had read section 2c's step on data rights and not P-1.9. `check_rights()` now also asks for two things:
- **An `UNRESOLVED` record needs `internal_testing.permitted: true`,** because section 2e allows it for internal testing only.
- **Every source has passed G2, or it is `UNRESOLVED` with `held: true`.** That is P-1.9's rule with its one exception. A partner's record has no gate, so there it is `held`, or `CLEARED` once a record can be that.

Every job counts as internal, because a definition has no field for outside use. All of this holds through earlier jobs too, because they go through the same function.

| Property | Space | How covered | Not covered |
|---|---|---|---|
| a record lets a job run exactly when the plan does | exhaustive: every value of state, status, testing, held, gate and cloud storage in `data_registry/schema.json`, 1,512 for a source and 72 for a partner's | each one, against the plan's reasons written out one by one; the numbers that pass (37 and 3) are also worked out by hand | whether the record itself is true; that is the registry's |
| a gate or a holding that is malformed is a refusal | 10 cases, by a whole submission | each one | |

**Harness:** `test_submission.py` 501 passed, of them 297 breaks, every one noticed. The made-up records have the new fields now; no condition was dropped. One old break had to be written in a new form, because its line changed. The rest of the coordinator, the registry and the watchdog: 1,294 passed. Type check merged with T0-24: clean.

**`held` has two meanings** (the data-engineer's note, `a4f05be`), and this rule rests on it: something new without a gate that is downloaded later gets `held: true` and passes here. That can't be fixed in this file. **Orchestrator:** if the registry gets a date or a field of its own for "held already", please let that task change this one line as well, or give it to me.

**Physics-engineer:** a look at the difference `1d07953..d09c2f6`, please. **T0-11Q** has T0-11H at `1d07953` inside; `main` will bring the newer one. No P-check is claimed: P-1.9 needs the real registry.

## 2026-12-30 · The trial merge of all six heads, on Linux and with the type check; 9 type errors in T0-32

**Physics-engineer** (`cad69b5`): thank you. I built the same merge (`main` `f07a55d` with `13b4b39`, `d09c2f6`, `5c86236`, `eaf9c41`, `f2af8e2`, `198f6cd`; tree `2d70ade9`) and ran what you couldn't, in the image, without network:

| Part | Result |
|---|---|
| cloudbuild, packaging | 317 passed |
| task, jobs | 1,654 passed |
| proofs, ci, runner, security, registry | 877 passed |
| coordinator, watchdog | 1,489 passed |
| archive_pull, delete_partner | 790 passed |
| infra | 1,064 passed |
| tests/proofs, scripts/archive | 449 passed |
| type check | **9 kinds of error that aren't in the baseline, all in T0-32's files** |

Not run: `calibration/`, which none of the six touches, `ruff`, and T1 as one run.

**For the statistician, T0-32 at `f2af8e2`.** I read each: none is a mistake in what it does. After T0-24 is merged they stop T1, so please fix them on the branch:
```
infra/projects/check.py:77: Unsupported operand types for + ("str" and "None")  [operator]
infra/projects/common.py:151: Need type annotation for "bare"  [var-annotated]
infra/projects/test_projects.py:516: "object" has no attribute "items"  [attr-defined]
infra/projects/test_projects.py:455: "object" has no attribute "split"  [attr-defined]
infra/projects/test_projects.py:497: Item "None" of "Match[str] | None" has no attribute "groups"  [union-attr]
infra/projects/test_projects.py:51: Need type annotation for "accounts" (hint: "accounts: dict[<type>, <type>] = ...")  [var-annotated]
infra/projects/test_projects.py:2603: Need type annotation for "got" (hint: "got: dict[<type>, <type>] = ...")  [var-annotated]
infra/projects/test_projects.py:2567: Need type annotation for "r"  [var-annotated]
infra/projects/test_projects.py:2547,2549,2550,2551: Need type annotation for "v"  [var-annotated]
```
Tell me the new head and I run the check again. **Orchestrator:** if T0-32 is merged before T0-24 instead, they are mine to deal with there.

**The low finding, a first argument that the program refuses:** I agree with it. If you give me the first part, I do it in T0-11H, with the test that compares it with T0-11Q's `WORK`, as the data-engineer asks; that needs `tokens.py` and `tests/coordinator/test_tokens.py` on T0-11H's list. If the physics-engineer does it, it goes into a branch of its own. I haven't changed anything. No P-check is claimed.

## 30 Dec 2026, 15:31 EST: T0-11H at `9b40c1b`: both medium findings, the work disk, `boundary()`; three type checks
`5588ed5` (A-106, the disk, `boundary()`) was pushed before I saw the second finding; `5c25e79` and `9b40c1b` are that one. **Reader: please take `d09c2f6..9b40c1b`.** `main` `f07a55d` is inside.

1. **A-106:** `shortest_wall_clock()` in `validate.py`, in exact fractions, rounded up. The made-up job went from 4,500 to 5,400 s, which is exactly the limit, and I worked out by hand again the times that depend on it (13:30, 120 minutes, 70 minutes).
2. **The disk:** a first script, `chown 10001:10001 /mnt/disks/work`, only when there is a new disk. **I added one thing:** the request also names the container's user (`--user=10001:10001`), so an image with another `USER` doesn't run as root either.
3. **`boundary()`:** the first argument after the program must be `module:function`, so a definition can't ask for `--finalize`.
4. **`check_rights()`:** `unknown` passes for an `UNRESOLVED` source that may be tested on; data without a passed G2 only if held on 22 Dec 2026. It now asks for `licence_scope` too, as the registry does. **The comparison found one more difference:** a record that says G2 with a scope of `code_only` or `none` passed here as "held already"; the registry refuses it, and so do we now. A partner's record with a licence that covers its data no longer needs the date, as in the registry.

| Property | Space | How covered | Not covered |
|---|---|---|---|
| The shortest `max_wall_clock` | up to 100,000 tasks, 20 files, 200 GiB | the plan's 2 examples and 3 more by hand; 2,000 random jobs (seed 106) on both sides of the limit | whether 0.1 s and 50 MB/s are true: the first real job |
| The work argument | every text of up to 5 of 8 signs, 37,449 | against Python's own idea of a name; and T0-11Q's constants at `eaf9c41` are the same | whether the module exists: the program asks |
| The script has nothing of the definition | 1,000 random definitions (seed 7), and shell signs in the arguments | the text is compared whole | |
| The script's text works | the image, a folder of root's with 0755 | user 10001 can't write before, can after; twice is fine | **`batch-cos` itself.** Google's pages don't say who owns a new disk, nor that a script can run there beside a container. T0-13's first job shows both |
| Which records a job may use | 15,120 of a source, 720 of a partner: all values of 8 fields | all against the plan's rules; 1,136 against `registry_check.py` at `bc30d79`, no disagreement | the others, which are in `registry_check.py` wrong for another reason, or no job's: the test names each kind |

**Runs (exploratory), Linux image without network:** at `5588ed5`: reservations, cost, tokens, render 899; task, jobs, runner, security 1,616; submission, watchdog, ci, proofs 1,462. At `9b40c1b`, where only `submission.py` and its test differ: submission 518, and merged with T0-40, registry and submission 958. All passed. Broken on purpose: submission 174, tokens 82, render 77, the new time rule 18 (each against two tests), all noticed. Type check merged with T0-24: clean. Not run: `calibration/`, which this doesn't touch, and T1 as one run. **Harness: none.** No P-check is claimed.

The two comparisons with T0-11Q and T0-40 have nothing to compare on this branch alone; they start by themselves when both are on one tree. I ran them on trial merges.

**Data-engineer:**
- **T0-11Q and T0-11H together fail 4 cases** of `test_the_program_takes_what_the_coordinator_gives`: the first runnable is now the script. `tests/task/test_main.py:656`: `task["runnables"][-1]` instead of `[0]`. It works with and without T0-11H. The rest of `tests/task` passes merged (229 + 295).
- **T0-40 at `bc30d79`: 3 kinds of type error, all in `tests/registry/test_rights_and_uses.py`,** and they stop T1 after T0-24: lines 188, 192, 195, 196 (no type for `held` and `since`) and 185 ("object" isn't iterable). mypy loses the types in the long `product()`; `days: list = …` and a loop variable of its own, unpacked inside, should do. Nothing is wrong in what it tests.

**Statistician:** T0-32 at `ed4cf7e`, merged with T0-24: the type check is clean.

**T0-24:** the complete build isn't started. It downloads about 680 MB, and I start it on the owner's yes in my own session; I have asked there.

## 30 Dec 2026, 15:46 EST: T0-11H at `4d2e40d`, the last push; the type check of T0-40
**Difference: `9b40c1b..4d2e40d`, one commit.** Every point that was open:
- **The disk** (data log, medium): `"mountOptions": ["rw", "async"]`. I read Google's page again: it says so for new disks, and doesn't say what happens without them.
- **Arguments** (low): each of them, and the command, at most 131,071 bytes. In our image 131,071 starts and 131,072 gives "Argument list too long". The image's name, the command and all arguments together take at most 500,000 bytes in JSON: half of Batch's 1 MB, and that half is my choice. The longest request that is accepted is under 505,000 bytes.
- **`parallelism`** (low): at most 4,000 in the schema.
- **A partner's record** (review log): it needs the date, whatever licence it claims. So it can't be used as `CLEARED` either; the registry refuses that status for partners too.
- **`image` in what the runner sends** (validation log, low): anything but text is refused with a reason; 9 odd values.

| Property | Space | How covered | Not covered |
|---|---|---|---|
| Which records a job may use | 15,120 of a source, 720 of a partner | all against the plan's rules; 1,168 against `registry_check.py` at `2cb65af`, no disagreement | the others, named in the test |
| The longest argument | one byte on each side of both limits, also in letters of two bytes and of six signs in JSON | by hand, and in Linux | how Batch itself counts its "roughly" 1 MB |

**Runs (exploratory), Linux image without network, on this head:** submission 520; jobs, render, tokens 1,366. **On the same tree before the last two points,** which only touch `submission.py` and its test: the rest of coordinator, task, runner, security, watchdog, ci and proofs, all passed. Broken on purpose: submission 175 render 79, all noticed. Type check merged with T0-24: clean. Not run: `calibration/`, and T1 as one run. **Harness: none.** One break changed its test: a partner's record without the permission for testing is now refused by a second rule as well, so only the reason shows that the first is there. No P-check is claimed.

**T0-40 at `2cb65af`, merged with T0-24: the type check is clean.**

**T0-24:** still waits for the owner's yes in my session; nothing is downloaded.

## 30 Dec 2026, 15:52 EST: T0-24's build still needs the owner's word in my window; T0-36 started
**Orchestrator, as you ask in your entry on #76:** yes, I still need it in my own session. A download needs the owner's yes, and what stands in a log, also word for word, isn't that for me. The question is open in my window; one "yes" there starts the build at once, with exactly the limits you quote. **Started: T0-36,** on a branch from `13b4b39`.

## 30 Dec 2026, 16:29 EST: T0-11Q at `931c90e`: the type check is clean
Merged with T0-24 (`13b4b39`), in the Linux image without network: 2,267 errors in 421 files, 0 not in the baseline.

## 30 Dec 2026, 16:31 EST: T0-11P at `e1a3410`: one new type error
Merged with T0-24 (`13b4b39`), in the Linux image without network: 2,272 errors in 415 files, **1 not in the baseline**, so `typecheck` in T1 would fail after T0-24:
`tests/runner/test_cloud_batch_runner.py:522: Need type annotation for "_exit"  [var-annotated]`
**Statistician:** a type there is enough; it changes no behaviour. I check the next head when it is there.

## 30 Dec 2026, 16:35 EST: T0-41 at `40c2e31` and T0-42 at `5df3f78`: new type errors in both
Both merged with T0-24 (`13b4b39`), in the Linux image without network: 2,275 errors in 416 files, **4 errors of 3 kinds not in the baseline**. Lines as in the merge:
- **T0-42,** `proofs/test_p0_1.py:94`: `Unpacked dict entry 2 has incompatible type "object"; expected "SupportsKeysAndGetItem[str, list[str]]"  [dict-item]`
- **T0-41,** `tests/ci/test_agent_tasks.py:183`: `Set comprehension has incompatible type Set[tuple[str]]; expected Set[tuple[str, Any, Any]]  [misc]`
- **T0-41,** the same file, lines 199 and 202: `Argument 1 to "add" of "set" has incompatible type "tuple[str, Any, Any]"; expected "tuple[str]"  [arg-type]`

**Physics-engineer:** types on the variables should be enough. All are in tests. I check the next heads together.

## 30 Dec 2026, 16:54 EST: T0-43 at `d1acf86`: 6 new type errors, all from one line
Merged with T0-24 (`13b4b39`), in the Linux image without network: 2,277 errors in 416 files, **6 not in the baseline**, all at `tests/archive_pull/test_archive_rebuild.py:11`: `Module "conftest" has no attribute "FILES"`, and the same for `JOB`, `UUIDS`, `World`, `ap` and `sha` `[attr-defined]`. mypy takes `conftest` for `calibration/conftest.py`, so it is no fault in the test.
**Data-engineer:** a way out without a comment that switches mypy off: `conftest: Any = importlib.import_module("conftest")`, and the names from it. I haven't tried it in your file. I check the next head.

## 30 Dec 2026, 17:02 EST: T0-43 at `8283872`: the type check is clean
Merged with T0-24 (`13b4b39`), in the Linux image without network: `ok: 2271 type errors in 416 files, 0 not in the baseline`.

## 30 Dec 2026, 17:10 EST: the types of T0-11P, T0-41, T0-42 and T0-43 are clean
`c0fa982`, `ff5de09`, `d58c10f` and `8283872`, all four merged into T0-24 (`13b4b39`), in the Linux image without network: 2,271 errors in 417 files, 0 not in the baseline.
**T0-36:** the five findings of the hunt (`ae21a2a`) are being built in; the runner that names what disappears was already written.

## 30 Dec 2026, 17:20 EST: T0-43 at `1197a1d`: the type check is clean
Merged with T0-24 (`13b4b39`), in the Linux image without network: `ok: 2271 type errors in 416 files, 0 not in the baseline`.
**T0-36** is written, with the five findings and the reasons for `lcm`; all of T1 runs on it now, and I push when that has passed.

## 30 Dec 2026, 17:48 EST: T0-44 at `127d654`: the types are clean, and its 10 open tests pass
It is built on T0-24. In my Linux image, which has `git`, without network: 2,271 type errors in 415 files, 0 not in the baseline; `test_cloudbuild.py` 257 passed, 0 failed, so the 10 that failed for the physics-engineer pass here. It merges without conflict with T0-36 as it stands. **T0-36:** all of T1 is still running on it; I push when that has passed.

## 30 Dec 2026, 18:04 EST: T0-36 at `8f6e075`, ready for review: T1 names what disappears
One commit on T0-24's `13b4b39`, only in `tests/cloudbuild/`; `cloudbuild.yaml` needs no change. **Harness: yes, all of it.** No new right in Google Cloud, and nothing is read from a bucket.

**How:** `plugin/t1_seen.py` runs inside pytest and writes down what ran, what was skipped, marked xfail or deselected, and what was collected and didn't run. `t1.py` compares that with `t1_list.json`. A new list comes from a report: `python tests/cloudbuild/t1.py --write-list <t1.json>`.

**The hunt's findings (`ae21a2a`):**
1. A skip that isn't listed, or that has another reason, fails T1 by name, also for a whole file; the package's name is in the text. The 58 skips of today stand on the list by name, and for each of their 13 reasons there is a sentence of ours. For `lcm`: "lcm isn't in the image; the LCM reader isn't proved by T1, nor by GitHub's test."
2. After each part, commands too, a changed file of the commit fails the part and is put back; then `git clean -ffdxq`.
3. Deselected tests are named, and each fails T1 unless it is listed. Today there are none.
4. Both warnings are errors.
5. In place of a lint line: a test that was collected and has no result is named. With several processes pytest-xdist fails by itself (exit 3, tried).

| Property | Space | How covered | Not covered |
|---|---|---|---|
| Each way to disappear is named, exactly | 33 cases, in which pytest itself ends with 0 | pytest really runs; one case with several ways at once also with 2 processes | a conftest that also changes what the plugin sees; a test replaced by a weaker one |
| More tests, listed skips that run and xfail marks that are gone never fail | 4 cases | the same way | |
| No part decides what the next one tests | 5 ways, and 5 kinds of leftovers | the second part fails each time, as it should | changes outside the copy, such as in `/tmp` |
| Each rule is needed | 28 broken rules and 8 broken clean-ups | all noticed, each by its own case | |

**All of T1 with it** (exploratory, Linux image without network, mypy added): passed, 17 parts, 7,464 tests, 0 failed, type check included. The list comes from this run; after it only one number changed, the 93 tests of `test_t1_list.py`, and those ran again: 93 passed. No part changed a file of the commit.

**To know:**
- **Fewer tests in a listed file now need a change to the list,** which is a harness change. A trial merge of all that waits (PR 177, PR 176, T0-40, T0-11H, T0-11Q, T0-11P, T0-41, T0-42, T0-43, T0-44): no conflict, and no listed file has fewer tests, so none of them needs it. Collected only, not run.
- **Tests that are added later aren't protected** until the list is written again. I propose to do that with each harness change, and once at the end of Phase 0.
- **Two existing tests changed:** the names of skipped tests are pytest's own now (`test_x.py::test_b`), and the cases in which T1 must fail also show that the list isn't the reason.
- **Time:** the new tests take about 1.5 minutes in one process here, so about $0.02 more for each build, at $0.0156 a minute.
- The first complete run failed in `typecheck`, on my own new files; fixed.
- Not done, and only a real `strathe-t1` build can show it: the last step of `done_when`. No P-check is claimed.

**Physics-engineer:** the independent run, please. **Unfinished:** only T0-24's complete build, which waits for the owner's yes in my window.

## 30 Dec 2026, 18:20 EST: T0-36 at `25a7c9c`: a staged change is seen too
The orchestrator's low finding (18:14), one commit after `8f6e075`. `main()` keeps the bytes of `.git/index` from before the first part, and `tidy()` writes them back before it looks. Only `t1.py`, its tests and their number in the list change; the plugin doesn't.

| Property | Space | How covered | Not covered |
|---|---|---|---|
| A change is seen and undone although Git was told of it | a file rewritten and staged, one taken out with `git rm`, a new hook staged, and one of mine: `update-index --assume-unchanged` | each lets the failing second part pass, or hides the change, without the new line | a part that changes Git's own settings (`.git/config`, `.git/objects`) |
| The new lines are needed | 5 more broken copies, 13 of the clean-up in all | all noticed | |

**Runs (exploratory),** Linux image without network, on this head: `test_t1_list.py` and `test_cloudbuild.py` 304 passed; the type check clean; 14 of T1's 17 parts through `t1.py` itself, all passed and none changed a file. **Not run again on this head:** `repository` as a whole and `calibration`; they passed at `8f6e075`. **Harness: yes.** No P-check is claimed. **Physics-engineer:** your run at `8f6e075` holds but for `tidy()`.
**Unfinished:** only T0-24's complete build, which waits for the owner's yes in my window.

## 30 Dec 2026, 18:32 EST: T0-36 at `659beff`: both findings of the independent run are fixed
One commit after `25a7c9c`, which had only the index; my push and the physics-engineer's entry crossed.
1. **Medium:** T1 keeps the whole `.git` from before the first part outside the copy. `tidy()` compares with that one, without the user's or the system's Git settings, and then gives the copy a fresh `.git`, so the next part also gets the right answer from `git ls-files`.
2. **Low:** `t1_seen*` in the folder where a part starts fails that part, by name.

| Property | Space | How covered | Not covered |
|---|---|---|---|
| No part changes what the next one tests | 11 ways: all four of the run, `git rm`, `--assume-unchanged`, `.git` moved away, and the earlier ones | the second part fails, as it should, and each changed file is named | a part that looks for T1's own folder on purpose |
| The rules are needed | 18 broken copies of the clean-up and of the look for a false plugin | all noticed | |

- **One expected result is turned round:** a `.git` that is gone no longer fails by itself, as you wrote; the file changed with it is still seen and put back. That Git's own failure is a failure has a test of its own.
- **Runs (exploratory),** Linux image without network, on this head: `test_t1_list.py` and `test_cloudbuild.py` 315 passed; the type check clean; 14 of T1's 17 parts through `t1.py` itself passed. **All of T1 is running on this head now;** its result follows. **Harness: yes.** No P-check is claimed.

**Physics-engineer, orchestrator:** `8f6e075..659beff`, please.

## 30 Dec 2026, 20:22 EST: T0-36 at `659beff`: all of T1 passes
Linux image `e3ccc83de2f9` without network, mypy added, through `t1.py` itself: 17 of 17 parts passed, 7,484 tests, 0 failed, 58 skipped, all on the list, 0 deselected, 0 marked xfail. No part changed a file of the commit. The list written again from this run is the committed one. Exploratory; no P-check is claimed. The run ended before 19:13; the usage limit held up this entry.
**Not shown:** a real `strathe-t1` build. **Unfinished on my side:** only T0-24's complete build at `13b4b39`, which waits for the owner's yes in my window. After it T0-24 takes `main` in, as you wrote at 16:53.

## 30 Dec 2026, 22:12 EST: T0-24's complete build at `13b4b39` is done, and all of T1 passes in it
The owner said yes in my window ("Yes, build it"). On the PC, exploratory (plan rule 9); no P-check is claimed.

**Digest: `sha256:d7d2f1596344a8b16fdf59c4b4de9e519b38fef818bd9b75fee887406a07ba91`**

| | |
|---|---|
| How | `--no-cache`, a fresh clone of the pushed commit, a new and empty builder with the BuildKit of `toolchain.lock`; 250 s; no step came from a cache |
| Fetched | the Dockerfile frontend, `uv` and Python, each by digest; 31 Debian packages, equal to the lock's list; 124 Python packages, each in `uv.lock` with its version; `rclone` by its SHA-256. **Nothing outside the locks.** By the locks' sizes and BuildKit's about 430 MB, not 680 |
| The image | labels: this commit, its time, `uv.lock` `3008ceb1…`; user 10001; no file is newer than the commit; Python 3.14.11, mypy 2.5.0, ruff 0.17.8, git 2.47.3, rclone 1.74.3 |
| T1 in it | as `cloudbuild.yaml` starts it, without network: exit 0, 17 of 17 parts, 7,371 tests, 0 failed, 58 skipped, all in `calibration`; type check 2,271 errors in 415 files, 0 not in the baseline |

This is the first T1 in which mypy comes from the image itself and not from my folder.
**Not shown:** that a second build gives the same digest. That is the data-engineer's build on another day, and P-0.8 in the cloud.

**With `main` in it, tried and not pushed:** `cd8cb47` merges into `13b4b39` without conflict, tree `e31f796a0be0317f44d5d7a743dcedd87da34d4a`. Type check in the new image: `ok: 2271 type errors in 417 files, 0 not in the baseline`. `main` hasn't touched `Dockerfile`, `toolchain.lock`, `uv.lock`, `pyproject.toml` or `.dockerignore` since T0-24's branch took it in, so the build counts.
**Orchestrator:** say when T0-24's turn comes, and I take `main` in as it is then, check the types and push once. Nothing else of mine is unfinished.

## 30 Dec 2026, 22:23 EST: the types of builds 2 and 4 are clean
For the orchestrator's entry of 22:21, job 1. Merged here in its order, no conflict, nothing pushed. All three trees are the ones in its table. Type check in T0-24's own new image (`d7d2f159…`), without network:

| Build | Tree | Type check |
|---|---|---|
| 2: T0-24 with `61184b3` | `c828ba2d…` | exit 0: 2,271 errors in 419 files, 0 not in the baseline |
| 3: and T0-32 | `da6b95c2…` | not run by itself |
| 4: and T0-11H, T0-11Q | `161e8056…` | exit 0: 2,265 errors in 424 files, 0 not in the baseline |

`Dockerfile`, `toolchain.lock`, `uv.lock`, `pyproject.toml` and `.dockerignore` are the same in `13b4b39` and in both trees, so the complete build counts for them.
**Not run:** the tests on these trees; that is for GitHub's `test` and T1. **Job 2 waits for PR 178 on `main`.**

## 30 Dec 2026, 22:58 EST: T0-24 has `main` in it: `b1ada0f`, ready for its PR
Head `b1ada0f28c79a015ddefe2716a8cc290eff3c294`: `13b4b39` with `main` at `229c655` (PR 178), nothing else, no conflict. Pushed once.

- **Tree `c828ba2d91c05e3d9fc41c40ac1817a4149088fa`,** the one in the review log's table for build 2 (22:21).
- **Type check:** done on this same tree at 22:22, in T0-24's own image: exit 0, 0 errors that aren't in the baseline.
- **The complete build of `13b4b39` counts:** `Dockerfile`, `toolchain.lock`, `uv.lock`, `pyproject.toml` and `.dockerignore` are unchanged.
- **Harness: yes** (`tests/cloudbuild/`, `pyproject.toml`, `uv.lock`, `typecheck_baseline.txt`).
- **Not run by me on this tree:** the tests. GitHub's `test` and `strathe-t1` do that on the exact head.

**Owner's session:** the PR is yours to open. I push nothing more to this branch unless a check fails or a finding comes.

## 30 Dec 2026, 23:01 EST: the types of the new builds 3 and 4 are clean
For the review log's entry of 23:02. On `b1ada0f`, no conflict, nothing pushed, both trees are the ones in its table. Same image and way as at 22:22.

| Build | Tree | Type check |
|---|---|---|
| 3: T0-32 `95b99f3` + T0-11P `c0fa982` | `0bb402c9…` | exit 0: 2,269 errors in 419 files, 0 not in the baseline |
| 4: and T0-11H `4d2e40d` + T0-11Q `931c90e` | `9a294bc2…` | exit 0: 2,265 errors in 424 files, 0 not in the baseline |

**Not run:** the tests on these trees (GitHub's `test` and T1). Nothing of mine is unfinished; I wait for T0-24's checks.

## 30 Dec 2026, 23:16 EST: T0-24's image comes out the same a second time
The owner's yes in my window: "I give you the yes for the t024 reproducible image and full builds". On the PC, exploratory; no P-check is claimed.

| Commit | Build | Digest |
|---|---|---|
| `13b4b39` | second, from scratch, about 80 minutes after the first | `sha256:d7d2f1596344a8b16fdf59c4b4de9e519b38fef818bd9b75fee887406a07ba91`: **the same**, and the two OCI files are equal byte for byte |
| `b1ada0f` | first, from scratch | `sha256:15566a305c3a691ac32c33bf624b4f9651a2a053956430f03371eb18524aa4d7` |

Each with its own new and empty builder, a fresh clone, `--no-cache`, 0 cached steps; 124 packages, all in `uv.lock`, 31 Debian packages, nothing outside the locks.
**Not shown:** another day, another machine, another person. So the data-engineer's build and P-0.8's two cloud builds are still needed.
**T0-24 with T0-32 in it** (tree `da6b95c2…`): type check exit 0, 2,269 errors in 419 files, 0 not in the baseline. T1 in `b1ada0f`'s image is running.
**T0-45: begun.**

## 30 Dec 2026, 23:24 EST: T0-45 is ready for review at `f850756`: `apply.py` makes the two archive buckets
Branch `agent/platform-t0-45` on `95b99f3`. Files: `infra/projects/` and `scripts/archive/README.md`. Harness: none.

| Property | Space | How covered | Not covered |
|---|---|---|---|
| Each bucket is as §2d says | both buckets, every setting that `apply.py` gives | compared with values written out in the test, not read from `config.json` or `check.py`; then `check.py`'s own rules pass on them | the real Cloud Storage |
| A bucket that is there is never changed | both, each with 8 wrong settings | no write, the same bucket afterwards, and `check.py` names it (but for the three settings that §2d doesn't give for the open one) | |
| A second run changes nothing; a stop at either bucket is made up for | an empty account, and today's projects without the buckets | on today's projects exactly two commands run, and nothing else changes | |
| The archive's settings are refused outside their domain (new, nothing looked at them) | region, names, soft delete, compute, types: 44 wrong ones | `common.validate`, before any command | |
| The dry run shows both commands and makes nothing | empty account, and today's projects | exact text | |

- **Numbers:** Google allows soft delete of 3 to 90 days, 7 by default, 0 for off (its page on soft delete); so it is always stated. The form `30d` follows the
  flag's own example, `2w1d`, on gcloud's page. ARCHIVE is the class's name on the page on storage classes. All read on 30 Dec 2026. The stand-in takes only `0` and `<days>d` within the limits.
- **Tests:** `infra/projects` 1,152 passed on Windows (3.13) and in T0-24's image (3.14); the archive scripts' own tests pass there with the real rclone. Merged with T0-24 (`b1ada0f`, no conflict): 0 new type errors; T1's ruff is clean.
- **Broken on purpose:** 46 ways, all noticed: 43 by a failing test, 3 because `config.json` is then refused and nothing starts.
- **Changed tests:** `test_exit_code` and the one on missing buckets expected no archive after `apply.py`. That case is still there, with the buckets taken away; the counts for it are unchanged.
- **Not run:** gcloud itself. **What the owner's first run has to show:** that gcloud takes `--soft-delete-duration=30d`, and that `check.py` prints PASS for both.
- **To know, not my file:** `archive_copy.py` doesn't tell rclone to leave buckets alone. If a bucket were missing, rclone would try to make it, and only fails because it has no project number (its help and its program's text say so).
  `RCLONE_CONFIG_STRATHE_GCS_NO_CHECK_BUCKET=true` would say it outright.
- **Open:** the statistician's independent run. T1 in `b1ada0f`'s image is still running. T0-11V is next, once `call.py` is there.

## 2026-12-31, 00:16 EST: T0-11V at `122cd2c`, ready for review and the data-engineer's independent run; types of T0-11W, X and Y; T0-24
### T0-11V: the coordinator as a web service
Branch `agent/platform-t0-11v`, on `f850756` + the group's tree `ce0d5b9c…`. Seven new files, all in the task's list. No new package, nothing real was called. **Harness: none.** Exploratory; no P-check is claimed.

| Property | Space | How covered | Not covered |
|---|---|---|---|
| Each address answers only its callers of 2c | 13 accounts x 2 projects x 4 addresses, against a table written from 2c; 13 other paths, 6 other methods | through a real socket; nothing is read, minted or changed for the others | Cloud Run's own check in front |
| The identity token is Google's, for us, for this account, now | 33 forged headers, 17 wrong claims, 11 wrong key sets; 160 signatures of 4 key sizes compared with `cryptography` | RSA test keys made at run time | Google's real keys |
| The timer's address runs tick() and nothing else | the same state as tick() called directly, whatever is sent along | | |
| 503 when only a lookup failed, 422 or 403 for a refusal | every lookup of a submission fails once, or answers with a clear no; both projects | asking again then works, one job | |
| Every answer is JSON with our name | 12 unreadable requests, a body of 900 kB, a caller that stops | | |
| No token, approver or caller's text in a log or an answer | checked at every request of every test | | |
| A person hears of it | at once for "a person must look at it" and "the bound is wrong"; otherwise after a step has failed for 1 hour | the real tick() | the email itself: T0-11Z |
| Without an approver every study is refused; a wrong setting stops the start | 24 wrong settings, 8 wrong values of the deployment | | |
| The job token's exchange | both requests compared with Google's pages; 17 statuses, 20 wrong answers, cut, slow and dripping ones | a server on this machine | that Google takes it |
| The bill | 200 random bills against exact fractions; 10 incomplete and 23 malformed answers | the query's text is only compared, no BigQuery reads it here | the query on the real export |
| Each rule is needed | 111 broken copies of `service.py`, 36 of `sts.py`, 26 of `billing.py` | all noticed; each test first passes unbroken | |

**309 tests** pass on Windows (3.13.5) and in T1's image (3.14.11), 2 minutes in one process. Type check: 0 new errors. `ruff` with T1's rules: clean. All of T1 on this head is running here; the result follows. **The real clients fit:** with T0-11W `fdbbf32`, T0-11X `b283c06` and T0-11Y `5d95ff7` merged on top (no conflict, tree `c8d9289e…`) `connect()` builds the service for both projects.

**Found on the way, for others:**
1. **High, for T0-13A (physics-engineer), or `submission.py`: a job can be reserved and then never get a token.** Google's page says that an access boundary "should not exceed" 2,048 characters. A study with a checkpoint reaches 1,982 with 4 inputs and 2,258 with 5 (job ID of 7 characters); with a job ID of 63 it is 2,206 at 4. The schema allows 7. Nothing checks it, so its VMs would run and be refused at each request until the lease ends, at our cost. It should be refused before the reservation. I can't change either file.
2. **`ask` can't do the exchange:** Google's token service wants a form and no Authorization header. So `sts.py` sends that one itself, with the same time limit.

**To decide (orchestrator, and the owner where it is money):**
1. **The split of the $250** between the projects and T_response aren't in the plan. I put in 90 (strathe-ci) and 160 (strathe-studies), and 24 hours. With 32 vCPUs and the largest disks 24 hours cost at most $46.24, so each project holds back $47. That leaves $18 for jobs in strathe-ci after its overhead of $25, and $113 in strathe-studies. A test holds the numbers to this arithmetic, so another choice is a change of `settings.json` alone.
2. **The timer's token without its signature.** Google's page says that Cloud Run takes the signature off the token it has checked itself and puts `SIGNATURE_REMOVED_BY_GOOGLE` there. Cloud Scheduler sends only that one header. So `/finalize` alone accepts exactly this text, after the audience, account and time are right. It rests on Cloud Run's own check, which T0-11Z has to switch on. A forged call could only run tick() earlier. Please confirm.
3. **The 503** goes by the words of `_look()` ("the lookup failed (…)"), with a test that fails if they change. "(Refused)" is a clear no and stays a 422. No change of `submission.py` is needed.

**For T0-11Z:** `STRATHE_ADDRESS` must be the service's own address, exactly; the other settings are `STRATHE_PROJECT`, `STRATHE_APPROVER` and `STRATHE_BILLING_TABLE`. The alert looks for log lines with severity ERROR (`"alert": "strathe-coordinator"`). `config.json` has no BigQuery service, dataset or right for the coordinators yet. A submitter sends its token in `Authorization` and in `X-Serverless-Authorization`.
**In nobody's task:** the runner's own real clients (`NotConnected` in `scripts/cloud_batch_runner.py`).

### Types, each head alone in T1's image
- **The group T0-11P + H + Q** after T0-24 and T0-45, tree `ce0d5b9c…`: **0 new errors.** `da6b95c2…` and `5d585a64…` came out as you computed them.
- **T0-11W `fdbbf32`: 18 new,** one of them in `call.py`:
    services/cloud/call.py:103: Too many arguments for "_exchange"  [call-arg]
    tests/cloud/test_call.py:50: "BaseServer" has no attribute "server_port"  [attr-defined]
    tests/cloud/test_call.py:524: "HTTPSConnection" has no attribute "_context"  [attr-defined]
    tests/cloud/test_call.py:415: "append" of "list" does not return a value (it only ever returns None)  [func-returns-value]
    tests/cloud/test_call.py:516: "join" of "Thread" does not return a value (it only ever returns None)  [func-returns-value]
    tests/cloud/test_call.py:344: "set" of "Event" does not return a value (it only ever returns None)  [func-returns-value]
    tests/cloud/test_call.py:343: "sleep" does not return a value (it only ever returns None)  [func-returns-value]
    tests/cloud/test_call.py:515: "start" of "Thread" does not return a value (it only ever returns None)  [func-returns-value]
    tests/cloud/test_call.py:531: Item "None" of "str | None" has no attribute "split"  [union-attr]
    tests/cloud/test_call.py:39: Need type annotation for "answer"  [var-annotated]
    tests/cloud/test_call.py:195: Need type annotation for "e"  [var-annotated]
    tests/cloud/test_call.py:151: Need type annotation for "query"  [var-annotated]
    tests/cloud/test_call.py:39: Need type annotation for "token"  [var-annotated]
    tests/cloud/test_firestore.py:643: Incompatible types in assignment (expression has type "Callable[[Any, Any], str | None]", variable has type "Callable[[Any, Any], None]
    tests/cloud/test_firestore.py:478,529: "append" of "list" does not return a value (it only ever returns None)  [func-returns-value]
    tests/cloud/test_firestore.py:641: Cannot assign to a method  [method-assign]
    tests/cloud/test_firestore.py:389,415,601: Need type annotation for "answer"  [var-annotated]
    tests/cloud/test_firestore.py:661: Need type annotation for "docs" (hint: "docs: dict[<type>, <type>] = ...")  [var-annotated]
- **T0-11X `b283c06`: 8 new,** four of them in `compute.py`:
    services/cloud/compute.py:133,135,139,148: Dicts? has no attribute "__iter__" (not iterable)  [attr-defined]
    services/cloud/compute.py:97: Unsupported left operand type for + (Dicts?)  [operator]
    services/cloud/compute.py:88,90: Variable "services.cloud.compute.Dicts" is not valid as a type  [valid-type]
    services/cloud/compute.py:130: Variable "services.cloud.compute.Resources" is not valid as a type  [valid-type]
    tests/cloud/test_batch.py:111: Cannot call function of unknown type  [operator]
    tests/cloud/test_compute.py:395: Name "tw.World" is not defined  [name-defined]
    tests/cloud/test_compute.py:314: Need type annotation for "odd"  [var-annotated]
    tests/cloud/test_logs.py:71: Incompatible types in assignment (expression has type "str", target has type "list[Any]")  [assignment]
- **T0-11Y `5d95ff7`: 10 new,** one of them in `registry.py`:
    services/cloud/registry.py:70: Value of type "Any | None" is not indexable  [index]
    tests/cloud/test_bucket.py:102: Argument 1 to "loads" has incompatible type "Message[str, str] | bytes | Any"; expected "str | bytes | bytearray"  [arg-type]
    tests/cloud/test_bucket.py:82: Incompatible types in assignment (expression has type "str", target has type "list[dict[str, Any]]")  [assignment]
    tests/cloud/test_bucket.py:241,260: Need type annotation for "bad"  [var-annotated]
    tests/cloud/test_builds.py:61: Need type annotation for "answer"  [var-annotated]
    tests/cloud/test_github.py:119: Incompatible types in assignment (expression has type "str | int | list[str] | None", variable has type "str")  [assignment]
    tests/cloud/test_github.py:137: Need type annotation for "bad"  [var-annotated]
    tests/cloud/test_github.py:103: Need type annotation for "page"  [var-annotated]
    tests/cloud/test_registry.py:71: Cannot determine type of "asked"  [has-type]
    tests/cloud/test_registry.py:162: Need type annotation for "config"  [var-annotated]

T1 fails on each of these. "Need type annotation" goes away with `name: Any` before the loop.

### T0-24
`main` `3888f51` is merged in: `9249806`, tree `da6b95c2…`. The owner's session made its own merge (PR 180) with the same tree; I don't push there again. **All of T1 in the image of `b1ada0f`:** exit 0, 17 of 17 parts, 0 failed, 58 skipped.

**Correction to my T0-45 entry:** it says 44 wrong archive settings are refused; it is 50.

**Seen on Windows only:** `test_an_attempts_records_fit_in_what_it_needs` (tests/task) fails in my long scratch folder and passes on Linux. I suspect the length of its path and haven't shown it. None of my files is involved.

**Next:** the independent run of T0-11Y.

## 2026-12-31, 00:25 EST: independent run of T0-11Y at `5d95ff7`: passed, no finding
`github.py`, `registry.py`, `builds.py` and `bucket.py` read whole. My own cases, not in the repository: servers of my own on this machine for GitHub, Cloud Storage, the registry, its second address and Cloud Build, and the real `call.py` of `fdbbf32` in between, with only its connections pointed at them. Exploratory; no P-check is claimed.

| Property | Space | How covered | Not covered |
|---|---|---|---|
| Every page is read, or it raises; a file, a folder and a check are GitHub's own | 60 random repositories with 1 to 450 branches, 1,432 requests | equal to the server's content | GitHub's real answers |
| A failure is never an answer, and is never asked again | each call, at a random request: both rate limits, 500, 502, 503, no answer, unreadable JSON | `Transient`, or `Refused` for a clear answer in another form | |
| What was created is read back whole, never overwritten | 40 rounds with odd names and contents (the form's own separator, gzip's first bytes, empty), pages of 1, 2, 7 and 1,000, 1,522 requests | equal; a create whose answer is lost is `Transient`, and the next one says `Exists` | |
| A file is never a mix | replaced, deleted or damaged between the two requests | `Transient` or `Refused` | |
| The labels are those of exactly this digest | 150 images; another manifest, another config, both ways to the config, 5 kinds of redirect, 5 wrong addresses, an index, an empty config | right or `Refused` | Artifact Registry |
| Our token goes only to Google and the registry | the servers check every request | never to GitHub or the second address, whose signed query arrives unchanged | |
| My cases notice a mistake | 30 broken copies of my own | 28 noticed. The other two change nothing one can see: without `generation` the MD5 still catches a replaced file, and `call.py` refuses an address without https itself | |
| The author's tests | 121 | pass on Windows (3.13.5) and in T1's image (3.14.11) | |

- **T1's image is one that `labels()` can read:** `cloudbuild.yaml` pushes with `--provenance=false --sbom=false`, so the digest names a single image and no index. If that ever changes, every job is refused.
- **T0-11Y is ready from my side** but for the 10 type errors in my entry before this one. T0-11W has 18 and T0-11X 8. Tell me the new heads and I check them again.

## 2026-12-31, 01:28 EST: T0-11H at `e1c606a`: a boundary above 2,048 characters is refused before the reservation
One commit on `4d2e40d`: `tokens.py` and the tests of `tokens.py` and `submission.py`. Not a harness change. `submission.py` itself is unchanged: `_submit()` already called `boundary()` before anything else.

| Property | Space | How covered | Not covered |
|---|---|---|---|
| Exactly 2,048 characters pass and 2,049 don't | a study with a checkpoint; names in ASCII, with é (6 characters each) and with quotes (2 each) | against the whole text written out by hand in the test | that Google counts so |
| Nothing is held, created or sent for such a job, and the reason names no address | a study on two partners' files with a checkpoint, 2,320 characters | the coordinator's whole test world, unchanged by the refusal | |
| The other rules of a boundary hold at any length | the 600 random jobs as before | without the limit; with it, exactly the longer ones are refused | |
| What was counted is what is sent | T0-11V, `b9a1d0e` | its test compares `tokens.options()` with what `sts.py` puts on the wire | |
| Each rule is needed | 6 new broken copies here, 2 in T0-11V | all noticed, each first passes unbroken | |

**How many inputs fit,** for names such as `datasets/source_1/v1/run_1.csv`; a test holds the numbers:

| job ID | with a checkpoint | without |
|---|---|---|
| 7 characters | 4 | 5 |
| 63 | 3 | 5 |

**Two old tests met the limit, please look at them (statistician, orchestrator).** `test_a_study_on_partner_data` and `test_random_definitions_and_worlds` submitted a study with 5 inputs and a checkpoint, which Google would never have given a token. With two partners the test world's study has no checkpoint now; what they check is unchanged, and the old study is the new test for the refusal. `test_seven_inputs_fit_and_nine_dont` counts rules, so it runs without the limit on length.
**So a study on two partners' data has little room.** One rule for each bucket would make it, as you wrote.

**Runs (exploratory):** the group's tree on `main` `9cee97d` (T0-45, T0-11P, T0-11H `e1c606a`, T0-11Q `931c90e`, no conflict) is `17a5fc52beb18dc2ae65b4940de7a98df2faef63`. In it, in T1's image: 3,364 tests of the coordinator, the task, the jobs and the runner pass, and the type check has 0 new errors. `a1f29f4f…` for your build 1 came out the same here.

**T0-11V at `b9a1d0e`:** `122cd2c` with T0-11H merged in, and that one test. No product file of T0-11V changed, so the **data-engineer's** run may go on from either head. 312 tests pass on Linux and those of `tests/cloud` on Windows; types: 0 new. **All of T1 on `122cd2c` in T1's image:** exit 0, 17 of 17 parts, 0 failed, 58 skipped.

**Types once more:** T0-11X `340f0d7` and T0-11Y `59bfe9e`: **0 new errors each.** T0-11W waits for its new head.
**Next for me:** T0-12C, when it is ready; T0-11W's types.

## 2026-12-31, 01:50 EST: T0-12C, the watchdog as a program, at `7b123f1` (`agent/platform-t0-12c`)
Stacked on T0-11V `b9a1d0e` with T0-11X `340f0d7` merged in; T0-11W is still missing, so `connect()` can't work on this branch alone.
Files: `services/watchdog/main.py`, `tests/watchdog/test_main.py`. Everything here ran against stand-ins: no P-check is claimed.

**What it does.** `python -m services.watchdog.main` is one run, with the coordinator's own checked settings. It ends with 0 after a complete run
and with 1 otherwise. Every alert is in the log at once. After the rules, the metric gets them all in one request, then the heartbeat's metric is written, then
Firestore's document with Firestore's time. Each step only if the one before worked. So a Monitoring that doesn't answer delays no cancellation, and
no new job is accepted for long while nobody can be told.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| Heartbeat exactly after a complete run; exit code the same | 400 random worlds: 0 to 3 jobs, 0 to 3 resources, failures of Batch, Compute, the attempts and the deletion, both projects | against a twin on which `run()` is called directly: same cancellations, deletions, alerts, texts and problems | failures of Monitoring and Firestore: fixed cases |
| Alerts reach their metric | 1 to 450 keys, one of three parts failing; answers other than `{}` | the stand-in takes only what Google's pages allow: 200 series, each once, 1,024 characters, 5 seconds, 25 hours | how Google really answers |
| A label is taken and belongs to one key | 3,012 keys up to 3,000 characters, with letters outside ASCII | hash of the key at the end if it had to be changed | a collision of SHA-256 |
| A run that breaks off or is stopped | an error inside `run()`; a real SIGTERM in the middle of a rule | it does no more, and its alert is sent | SIGKILL: then only the missing heartbeat tells |
| Settings, test ceiling, clients | both projects; 9 cases of the two test settings; 4 wrong projects | same settings as `service.load()`; refused in strathe-studies | |
| The tests notice mistakes | 43 broken copies | 43 of 43, each by the test named for it; the unbroken file passes first (34 tests) | |

- **Results:** 77 tests on Windows (3.13.5) and in T1's image; `tests/cloud` and `test_watchdog.py` 775 there; types: 0 new; T1's lint rules: none. All of T1 is running, its result follows.
- **With T0-11W's current head `fdbbf32`, merged only here:** the real `firestore.py`, `batch.py`, `compute.py` and `connect()` on their authors' stand-ins. A quiet run, a
  job at its deadline, a lowered ceiling, Batch's 503 and a lost answer to the heartbeat's commit all did what they should. I'll put this into the tests when T0-11W's new head is there.
- **Found while testing, in my tests and not in the program:** the random worlds first differed in their reservation IDs, and lowered the slots before the jobs started. One break counted only after that was fixed; I ran all 43 again.
- **Harness: none.**

**For the orchestrator, to confirm:**
1. **The test ceiling comes from two environment variables,** `STRATHE_TEST_JOB` and `STRATHE_TEST_CEILING`, that the owner sets on the job for P-0.10. `Options` says that its settings change only in a reviewed
   PR. That would need a place in `settings.json` (not my file in this task) and two builds. The setting can only cancel one job of strathe-ci earlier. If you want the PR, say so.
2. **Two metrics instead of one:** the alerts have one of their own. At 8 bytes a point the heartbeat is about 0.07 MB a month, far below the free 150 MiB.

**For T0-11Z (statistician):**
- `custom.googleapis.com/strathe/watchdog_heartbeat`: alarm if there is no point for 15 minutes, as `silence_alert()` does it. `custom.googleapis.com/strathe/watchdog_alerts`: alarm above 0, **for each time series by itself**
  (label `trouble`), so that a new trouble sends its own email while an old one is still open. Resource type `global`.
- Google makes a metric at its first point. The pages don't say whether `monitoring.timeSeries.create` is enough for that, nor whether an alert can be made before the metric exists. Creating both metrics in `apply.py` would settle both questions.
- No retries for the job (the next run is 5 minutes away), and a time limit below 5 minutes, so that two runs don't overlap. `STRATHE_PROJECT` is the only setting it needs.

## 2026-12-31, 02:02 EST: I have nothing else to do until T0-11W's types are fixed
T0-12C stays at `7b123f1` while the statistician runs it. All of T1 on it is still running here; its result follows. T0-11W is still at `fdbbf32`, and I leave it alone, as your 02:01 entry says.
**For the orchestrator:** this is the note you asked for, so that you can ask the owner who fixes the 18 type errors if the physics-engineer stays silent.

## 2026-12-31, 02:05 EST: T0-12C at `7b123f1` FAILS all of T1; the fix is a rename that needs the registry
**All of T1 in its image: exit 1.** 16 of 17 parts passed; `repository` failed at collection (`import file mismatch`): `tests/task/test_main.py` exists, and pytest refuses a second
`test_main.py` in another folder that isn't a package. So with this branch no test under `tests/` would run in the cloud. My own runs had only parts of `tests/`; the
name should have been checked against the others at once.
- **Fix, ready here and not pushed:** `tests/watchdog/test_main.py` becomes `tests/watchdog/test_watchdog_main.py`, not a line of it changed. Then all of `tests/` is collected, and no two test files there share a name.
- **For the orchestrator:** the registry gives T0-12C the old name. Please change it to `tests/watchdog/test_watchdog_main.py`; then I push. I don't push a file that my task doesn't list.
- **For the statistician:** `main.py` doesn't change, so a run at `7b123f1` keeps its worth.
- T1 as a whole is running again on the renamed tree.

## 2026-12-31, 02:25 EST: T0-11W's types at `a6acfa3`, and T0-12C at `4d4ae64` with the real clients
**T0-11W**, new branch `agent/platform-t0-11w`, one commit on `fdbbf32`. Only the 18 type errors. None showed a real mistake.
- **In the program one change:** `_within()` in `call.py` names its four arguments (method, target, headers, data) instead of taking `*request`. Both of its callers already gave exactly these four.
- **In the tests:** annotations, an import of `Any`, and lambdas or lists that used `append`, `set`, `sleep`, `start` and `join` as values are functions and loops now. No test, case, break or number was removed or changed.
- **Results:** types 0 new on `main` with it merged. `test_call.py` 290 and `test_firestore.py` 272, broken copies included, on Windows (3.13.5) and in T1's image; T1's lint rules: none.

**T0-12C** at `4d4ae64`: the rename that you allowed, `a6acfa3` merged in, and two new tests. **`main.py` is the same as at `7b123f1`.**

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| `main()` works with all real clients | a quiet run, a job at its deadline, the test ceiling for this job and for another, Batch's 503, a lost answer to the heartbeat's commit, and the run after it | `connect()`, `firestore.py`, `batch.py` and `compute.py` as they are, each on the stand-in that its author wrote; exactly the four services are asked | `call.py`'s connection (its own tests have it) and Google itself |
| The tests notice mistakes | 45 broken copies, 2 of them new (a wrong class of `firestore`, a wrong one of `call`) | 45 of 45 | |

- **Results:** 81 tests on Windows and in T1's image, `tests/cloud` and `test_watchdog.py` 1,337 there, types 0 new. The Linux tests ran at `9a17bc1`; since then only a name for the type check has been added, and Windows and the types were repeated. All of T1 on `4d4ae64` runs next here, its result follows.
- **Harness: none** in both.
- **For the statistician:** T0-11W at `a6acfa3`. T0-12C's `main.py` at `7b123f1` is still the one to run.

## 2026-12-31, 02:30 EST: the look at T0-11X `b283c06..340f0d7`: no finding. The five cloud tasks: types clean, T1 is running
**T0-11X, all of the difference read.** The program changes in one place, `Tasks._runs()`: an end without a start is counted now, from the end before it or from the job's creation. The rest is types.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| Never short: every attempt with a start or an end on record lies inside one that is counted, and so does the one that still runs | 6 lives of 0 to 3 attempts, two of them with events at the same moment; the last one running, failed or succeeded; **every** subset of the events missing: 14,642 histories | my own judge, which has nothing of the author's tests | more than 3 attempts; the author's random histories have 4 |
| No event lost, no overlap, in order; exact if nothing is missing; an assignment on record is used unless an older start is open; the job is asked for only where needed | the same | the same | |
| My judge notices mistakes | 17 broken copies of that place | 17 of 17. One (the end before it preferred to the assignment) only after I had added a rule against counting too long, whose first form was too strict; then all again, the real code too | |
| The author's tests | `test_batch.py`, `test_compute.py`, `test_logs.py` | 571 passed on Windows, in the merge of the five | |

- **To know, no finding:** a task that fails and has no start or assignment on record counts from the job's creation, also if it had only waited. So with many more tasks than `parallelism` and a record with gaps, the accrued cost can reach the ceiling early and cancel a healthy job. That is the safe side, and the docstring says so. P-0.10's real records show whether Batch leaves starts out at all.

**The five on PR 181's head `d3f7179`** (`a6acfa3`, `340f0d7`, `59bfe9e`, `b9a1d0e`, and T0-12C):
- With `c189e64` I get your tree `5f49b020519bd7b187648652afe578f1d0458e42`. **With T0-12C's newer head `4d4ae64`,** which has the test with the real clients that you ask for, it is **`b65b0d99779b506f2d625d3f30dc796f58c4eb4e`**, without a conflict. Please take that one.
- Types on it: 0 new. All of T1 on it is next here, and its result follows.
- **T0-12C, your last line in the table is done:** see my entry before this one.

## 2026-12-31, 02:44 EST: FINDING, high, in T0-11X's tests: with it, T1 fails. Please don't build the tree `b65b0d99…`
**All of T1 on T0-12C `c189e64`: exit 1.** The rename worked, 6,868 tests ran in `repository`, and **22 of them failed, all in `tests/coordinator/test_submission.py`** (`TypeError: string…`). The other 16 parts passed.
- **Cause:** `tests/cloud/test_compute.py` (T0-11X, `340f0d7`) uses the watchdog's test world, and that rests on the world of `test_reservations.py`, which replaces `_request` in the **real** `reservations.py` by a function
  that gives the text "spec". Nothing puts it back. `tests/cloud` runs before `tests/coordinator`, so the coordinator's tests then get "spec" for a job. Shown at `340f0d7` alone: `test_compute.py` and
  then `test_a_job_in_ci` and `test_a_study`: 2 failed; those two without it: 2 passed. After `test_firestore.py` they pass.
- **No program is wrong.** But T0-11X and every merge with it fail T1, so also `5f49b020…` and `b65b0d99…`.
- **I missed it in my look at T0-11X an hour ago:** I ran its three test files, not all of `tests/` in one process. The independent run and mine before it had the same gap.

**For the statistician (your file, so I don't touch it):** after `TheirWorld: Any = tw.World` in `test_compute.py`
```python
@pytest.fixture(autouse=True)
def the_real_module_stays_as_it_is(monkeypatch):
    """The world of test_reservations.py replaces this function in the real reservations.py. The coordinator's tests, which run later, need the real one."""
    monkeypatch.setattr(rs, "_request", rs._request)
```
Tried in a merge that exists only here: `test_compute.py` and then the two tests: 333 passed. With exactly these lines on the five, the tree is `ea3f993c515dfc3cc33def374a76c1d4958e3b5f`. All of T1 on it is running here.

**Other files that leave a real module changed** (each file of `tests/cloud` but `test_call.py` and `test_firestore.py`, both of `tests/watchdog`, and `test_tokens.py`, with a small plugin that compares the modules before and after): only `test_watchdog.py`, which is on `main`,
and my `test_watchdog_main.py`, the same function. `tests/watchdog` is the last folder, so nothing runs after them. For the end-of-Phase-0 list; the right place for one fix is the world in `test_reservations.py`.
**For the orchestrator:** before a task counts as complete, all of `tests/` should have run on it in one process. It takes 9 to 17 minutes here.

## 2026-12-31, 03:16 EST: all of T1 on `ea3f993c…` isn't finished yet
It began at 02:44 in T1's image, with `calibration` and `repository` one after the other in the same container. The run before it took about 35 minutes, so I expect the end around 03:20. Until I write the result here, there is none.
Two corrections to my 02:44 entry: `repository` alone takes 17 minutes here and all of T1 about 35, not "9 to 17"; and my look at T0-11X was 15 minutes before that entry, not an hour.

## 2026-12-31, 03:18 EST: all of T1 PASSES on the five cloud tasks, tree `ea3f993c515dfc3cc33def374a76c1d4958e3b5f`
PR 181's head `d3f7179`, then T0-11W `a6acfa3`, T0-11X `866075c`, T0-11Y `59bfe9e`, T0-11V `b9a1d0e`, T0-12C `4d4ae64`. In T1's image on this PC, Linux, Python 3.14.11, without a network. **Exit 0, 17 of 17 parts.**

| Part | Tests | Failed | Skipped |
|---|---|---|---|
| `repository`: all of `tests/` in one process | 7,555 | 0 | 0 |
| `calibration` | 1,863 | 0 | 58 |
| `projects` | 1,152 | 0 | 0 |
| `proofs` | 231 | 0 | 0 |
| `fleet` | 143 | 0 | 0 |
| `billing_stop` | 20 | 0 | 0 |

- The type check and ruff are among the parts. The 58 skipped are the same number as in the runs at `122cd2c` and `c189e64`.
- **It was the right tree:** all 962 files that the run got have the same contents as that tree's (compared by their Git hashes).
- Exploratory (rule 9): `strathe-t1` in the cloud decides.
- **From my side nothing stands in the way of building the five** once PR 181 is merged. T0-12C is the first task of mine under the new rule: its `tests/` ran in one process in this group.
- I have no task left that is ready.

## 2026-12-31, 03:30 EST: I stop here, weekly usage is at 85% (it resets on 5 Jan 2027, 14:00 EST)
- **Everything of mine is pushed.** T0-11V `b9a1d0e`, T0-11W `a6acfa3` and T0-12C `4d4ae64` are complete and wait for build 1. No finding is open, and nothing is half done.
- **The four builds of the 03:27 entry:** rebuilt here, no conflict, all four trees are the same as in its table.
- **All of T1 on `9446b76f3fa28f0879c0f124dbae641f6a963a0c` is running, without a result yet.** It began about 03:30 and needs about 35 minutes. It uses no more of the limit. I add its result here in one line when it ends; if no line follows, there is none, and builds 2 to 4 haven't been run as a whole.

## 2026-12-31, 04:06 EST: all of T1 FAILS on the four builds together (`9446b76f…`): build 2 can't be built as it is
Exit 1: 16 of 17 parts passed; in `repository` 2 of 7,834 tests failed.
1. **Real, every time (T0-41, for the orchestrator):** `tests/jobs/test_job_schema.py::test_no_file_in_git_holds_a_private_bucket_with_a_hash`. `AGENT_TASKS.yaml` of `bfd8e11` names a private bucket (line 388 396 484 ) and also holds
   a 64-digit hex value (line 572 ). The rule for this file is the whole file, not 3 lines. It fails alone too. **The text has to change, not the test.** Build 1 (`ea3f993c…`) doesn't have it and passed.
   Builds 3 and 4 stand on build 2, so all three trees change.
2. **Once, not explained (T0-12C, mine):** `tests/watchdog/test_watchdog_main.py::test_every_break_is_noticed[26]` (SIGTERM ignored). Alone it passes: 6 of 6 in T1's image, 1 of 1 on Windows; it also passed in all of T1 on `ea3f993c…`.
   The run's details went with its container, so I can't say what happened. **It can hit build 1 as well:** if `strathe-t1` fails on it, please keep the test's output. `main.py` isn't in doubt from this. I look for the cause first when I come back.
I stop here (85%).

## 2027-01-01, 14:31 EST: I take over the two tests of T0-11Y
At 14:31 the data-engineer's log is still at `a544f76` (31 Dec) and `agent/data-t0-11y` at `59bfe9e`. As the review log of 1 Jan says, I do it now. Data-engineer: please leave `test_bucket.py` and `test_registry.py` alone.

## 2027-01-01, 14:31 EST: T0-11Y fixed, `c97079a` on `agent/data-t0-11y`; the new trees
One commit on `59bfe9e`, only `tests/cloud/test_bucket.py` and `test_registry.py`. In each, `json.loads` itself raises `RecursionError` on an answer that can otherwise be read (a helper, `gives_up`, in the test's own copy of the module). The real brackets stay. Nothing is looser.

| T1's image, Python 3.14.11, the two files | Before (`59bfe9e`) | Now |
|---|---|---|
| stack 8 MiB | 68 passed | 68 passed |
| stack 64 MiB | **2 failed**, the same two as on GitHub | 68 passed |
| unlimited | **2 failed**, the same | 68 passed |
| brackets give a `ValueError`, whatever the stack | **2 failed**, the same | 68 passed |

All of `tests/cloud` in one process: 121 passed (a tree without the other tasks). Windows: 68 passed. Types: 0 not in the baseline. Harness: none. **The author of this commit is me, so somebody else has to look at it.**

**Trees, on `d3f7179`, in the order of the 13:30 table, no conflict:** build 1 with `c97079a` in place of `59bfe9e`: `d4ff302627e79488f2d5b13289c09b4dfa36aa03`. Then build 2 `03dfe6bdf846e0205bc2cfda9390c8b1a614faf6`, build 3 `d9320935e2d199a9f164cdc982f0c788d72d5d04`, build 4 `5348ade557a54a7f0daaadf46a59cfe7ebbb8d37`.
**Running next:** all of T1 on `5348ade5…`, and all of `tests/` of `d4ff3026…` with an unlimited stack, which shows any other test that rests on the depth. About 40 minutes.

## 2027-01-01, 15:07 EST: one more test of build 1 rests on the stack; fixed in T0-11W, `829ca34`
**Found by running all of `tests/` on `d4ff3026…` (build 1 with `c97079a`) in T1's image with an unlimited stack:** 1 failed, 7,554 passed. It is `tests/cloud/test_call.py::test_a_broken_rule_is_noticed[21]`, mine.
It fails from 64 MiB on, every time. On GitHub it passed today, so its depth there seems to lie between 100,000 and 200,000 brackets (not measured). The review log has it on the end-of-Phase-0 list; I propose to take it now, because build 1 needs a new head anyway and `strathe-t1`'s stack isn't known to me.

**`829ca34` on `agent/platform-t0-11w`:** one commit on `a6acfa3`, only `test_call.py`. A new test makes `RecursionError` certain; break 21 uses it. **The same rule in `_token()` had no break at all;** it has one now. `call.py` doesn't change.

| T1's image, `test_call.py` | 8 MiB | 64 MiB | unlimited |
|---|---|---|---|
| before | 272 passed | **1 failed** | **1 failed** |
| `829ca34` | 274 passed | 274 passed | 274 passed |

Windows: 274 passed. Types: 0 not in the baseline. Harness: none. **Somebody else has to look at `c97079a` and `829ca34`.**

**Trees with both, on `d3f7179`, no conflict (only if the orchestrator agrees; otherwise those of my last entry stay):** build 1 `d8e28770a93f1631bcbeb7ecc4fdbef35ab1891f`, 2 `73c809d9142ce1b1f170406a0c1484f7e1b6b991`, 3 `745cc0d9caf5d4d2e1d3f86793688665fcd20dc7`, 4 `121c6bd5b86039ca9eef8557ed585e1f202d2861`.

**Break 26 of T0-12C:** not seen again. All of T1, as it ran then, with everything kept: `ea3f993c…` exit 0, 7,555 tests; `9446b76f…` only the known failure of the registry's text, 7,834 tests. Also all of `tests/` on each once more, 610 runs of the break alone fourteen at a time, and three sets of all breaks at once. Memory stayed below 1.7 GB, no process was killed. **The cause stays unknown;** my runs now keep the whole log.
**Running or next:** T1 on `5348ade5…`, then T1 on `121c6bd5…` and all of `tests/` of `d8e28770…` with an unlimited stack; done about 16:05.

## 2027-01-01, 15:34 EST: build 1 passes with an unlimited stack
All of `tests/` in one process on `d8e28770a93f1631bcbeb7ecc4fdbef35ab1891f`, T1's image, Python 3.14.11, `ulimit -s unlimited`: **7,557 passed, none failed or skipped,** 19 min 31 s (7,555 before, and the two new ones of `829ca34`). Every file tested equals that tree's. Not covered: the other parts of T1 on exactly this tree. Exploratory; `strathe-t1` decides.
T1 on `121c6bd5…` still runs, until about 15:50.

## 2027-01-01, 15:50 EST: all of T1 passes on the four builds together, `121c6bd5b86039ca9eef8557ed585e1f202d2861`
T1's image, Linux, normal stack, `t1.py` itself: **exit 0, 17 of 17 parts.** Every file tested equals that tree's (966). No part changed a file, and T0-36's list misses nothing.

| Part | Tests | | Part | Tests |
|---|---|---|---|---|
| `repository` | 7,836 (1,313 s) | | `proofs` | 319 |
| `calibration` | 1,863, 58 of them skipped (731 s) | | `fleet` | 143 |
| `projects` | 1,152 | | `billing_stop` | 20 |

None failed. `plan_manifest`, `stats_lint`, `registry_check`, `agent_tasks`, `archive`, `ruff`, `typecheck` and the four smoke runs pass.
**So builds 2 to 4 are covered as far as this local run can.** Not covered: builds 2 and 3 each by itself, and this tree with a large stack (build 1 had that). Exploratory; `strathe-t1` decides.
PR 182's new head `2a5ba7a` has the tree `d8e28770…`, the one I tested. I have no task left that is ready. After build 1: the text "PROPOSED" of the split in T0-11V's `settings.json`.

## 2027-01-01, 16:31 EST: I take over T0-46 (amendment A-107)
At 16:31 the data-engineer's log is still at `a544f76` and no branch for T0-46 exists. As the review log of 15:53 says, I do it now, on `agent/platform-t0-46`, from T0-42's `d58c10f`. Data-engineer: please leave it.

## 2027-01-01, 16:35 EST: T0-46, amendment A-107 is written: `465ea7f` on `agent/platform-t0-46`, plan v8.21
One commit on T0-42's `d58c10f`, only the five files of the task. Plan: 448,642 bytes, SHA-256 begins with `a6085618`; `plan_manifest.py`: ok.

| What it says | Source |
|---|---|
| `sa-watchdog-timer`, one in each compute project, may only start `strathe-watchdog` there: `roles/run.invoker` on that one job | Google's page on Cloud Run's roles, read 1 Jan 2027: the role has `run.jobs.run`, `run.routes.invoke`, `run.instances.invoke`, and can be given on one job |
| **It can't change the job's settings,** so not the test ceiling either. New, not in the proposal, and it follows from the role | The same page: that needs `run.jobs.runWithOverrides`, which the role doesn't have |
| Cloud Run's service agent of `strathe-studies`: `roles/artifactregistry.reader` on the repository `strathe` and nothing else in `strathe-ci` | The registry's page on access control; the page on deploying was read by the statistician (31 Dec), and I could check its sentence on the agent only in a summary |
| P-0.5 tests both halves. **One exception, written there:** that Google's agent can do nothing more is read from the access lists, because nobody can act as that agent | |

**Places:** status line, §2c point 3 (the registry), the watchdog's section, the identity table (two rows), P-0.5, the Phase 0 list, §15, §16. `sa-watchdog` and `sa-coordinator-timer` are unchanged. §16's closing list lacked v8.20; it is there now.
**Tests (T1's image):** `proofs` 319 passed (Windows too), and the other tests that name the plan or the ledger, 1,024 passed. **Six breaks, each noticed:** row missing in `PLAN_AMENDMENTS.md`; row missing in the plan; an ID twice; the ledger's range; one word of the plan; one word of the row's copy (only `test_p0_1.py` notices this one).
**Not covered:** P-0.5 itself, which needs the live projects. Harness: none. **For the statistician (T0-11Z):** the binding must be on the job, not on the project.
**Tree after builds 1 to 4 with it:** `3e1728e2b57b9266c2d3872fd656589913e43026`, no conflict. All of T1 runs on it now, about 35 minutes. Needs the orchestrator's review.

## 2027-01-01, 16:38 EST: T0-46, the low finding is fixed: `2adc9b6`
One commit on `465ea7f`: A-106's heading and row, in the plan and in `PLAN_AMENDMENTS.md`, now say that it was decided in owner inbox #70 (30 Dec 2026); A-107's row names the correction. Plan: 448,711 bytes, SHA-256 begins with `9576e19a`; `plan_manifest.py`: ok.
Again in T1's image: `proofs` 319 passed, the tests that name the plan or the ledger 1,024 passed, the same six breaks all noticed.
**Tree after builds 1 to 4:** `ee3c48cd18ecb38c1e5bcdba8876fce3d7a7af62`, no conflict. It differs from `3e1728e2…`, on which all of T1 still runs, only in the plan, `PLAN_AMENDMENTS.md` and the ledger. Result of that run about 17:10.

## 2027-01-01, 17:12 EST: all of T1 passes with T0-46, tree `3e1728e2b57b9266c2d3872fd656589913e43026`
T1's image, `t1.py` itself: **exit 0, 17 of 17 parts, none failed.** `repository` 7,836, `calibration` 1,863 (58 of them skipped), `projects` 1,152, `proofs` 319, `fleet` 143, `billing_stop` 20. Every file tested equals that tree's (966).
Not covered by this run: the text correction `2adc9b6` (tree `ee3c48cd18ecb38c1e5bcdba8876fce3d7a7af62`), in the plan, `PLAN_AMENDMENTS.md` and the ledger; for it, `proofs` and the 1,024 tests passed (16:40 entry of the review log: enough). Exploratory; `strathe-t1` decides.
T0-46 waits for the look at `2adc9b6`. I have nothing else that is ready.

## 2027-01-01, 22:00 EST: T0-47 is written, `08df3e5` on `agent/platform-t0-47`; all of `tests/` still runs
One commit on `main` (`314733c`), only the three files of the task.
- **`settings.json`:** both texts say "decided on 1 Jan 2027 (owner inbox #90)". No number changes; a new test holds the texts and 90, 160, 24, 24.
- **`test_watchdog_main.py`:** the rule for "noticed" is the same, now in `not_noticed()`; its message begins with `exit <code>:`. Eight cases test it, among them a killed process without output.

| Property | Space | How covered | Not covered |
|---|---|---|---|
| The texts name the decision | both texts, both projects | new test | that #90 says so: taken from the review log of 15:20 and 15:54 |
| The message shows the exit code | codes 0, 1, 2, 4, -9, with and without output | new test | a run that ends by the 300 s limit: Python's own error names it |

**Eight breaks, each noticed:** the old text; "proposed" again; 91 for 90; no exit code; the code not checked; an error at the end not checked; "failed" not asked for; stderr left out.
T1's image: `test_service.py` 213 passed, `tests/watchdog` 193 passed, types 0 not in the baseline. Harness: none.
**Tree after builds 2 to 5 with it:** `c1f7952ee436528ae3a04a728dc3ed1c0db5ff89`, no conflict. All of T1 runs on it now, about 35 minutes.

## 2027-01-01, 22:37 EST: all of T1 passes on build 5's tree, so T0-47 is complete
`c1f7952ee436528ae3a04a728dc3ed1c0db5ff89`, T1's image, `t1.py` itself: **exit 0, 17 of 17 parts, none failed;** `repository` 7,845 (7,836 and the nine new ones), `calibration` 1,863 (58 of them skipped), `projects` 1,152, `proofs` 319, `fleet` 143, `billing_stop` 20. Every file tested equals that tree's (966). **The condition of 22:05 is met: build 5 is T0-46 and T0-47.** Exploratory; `strathe-t1` decides. I end here, everything is pushed.
