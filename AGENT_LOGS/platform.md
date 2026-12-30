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

## 2026-12-27 · T0-11E: the Batch request (branch `agent/platform-t0-11e`, from `main` at `4082c14`)

**Status: complete, for review and the statistician's independent run.** Offline. No P-check is claimed.

**Domain.** `services/coordinator/render.py` turns a definition that `validate.py` accepts, its unused reservation and the project's settings (`Place`: project, leased runner account, network, subnetwork) into
the parent, the job ID and the body of `projects.locations.jobs/create`. Everything else is refused with a reason. It shows what we **ask** for. What Batch then creates is for P-0.13.

**Where the fields come from.** Reference: <https://docs.cloud.google.com/batch/docs/reference/rest/v1/projects.locations.jobs>, read 26 Dec 2026.

| Source | Fields |
|---|---|
| Definition | image, command, args, threads, machine type, minimum CPU platform, vCPU and memory (the whole machine), disks, task count, parallelism, time limit per attempt, retries and their exit codes, Spot or standard, region, labels |
| Reservation | the job ID `rsv-<reservation_id>`; the deadline, as `STRATHE_DEADLINE` |
| Place | parent, runner account, network, subnetwork |
| Fixed rules | one task on each VM; no external address; `NO_RESERVATION`, because by default a VM uses any reservation that fits; retries only on the listed codes; boot image `batch-cos`; logs to Cloud Logging, because by default they are lost; the new disk at `/mnt/disks/work` |

**Refused, besides what `validate.py` refuses**
- **A definition that isn't the one reserved:** W is computed again with `cost.py` and must be the reservation's, to the cent; so must the `job_id` and the deadline.
- **A boot disk below 30 GiB,** Batch's minimum (<https://docs.cloud.google.com/batch/docs/vm-os-environment-overview>).
- **An image outside the job's region:** W has no price for traffic between regions.
- **A runner account that isn't one of the project's `sa-runner-NN`.** Without an account Batch would take the project's default one.
- **`approval: human` without an approval in the reservation.**
- **Anything that looks like a credential.** Only known forms are recognised (Google, GitHub and AWS keys and tokens, JSON web tokens, private keys). A secret in another form isn't.

**What the plan wants and Batch has no field for**
1. **The job's own deadline.** Batch limits each attempt. The guard in the task and the watchdog do the rest.
2. **"Declared region only" for traffic.** The VMs are in the region and have no external address, but no field stops a call to a Google service elsewhere. The job's token is what limits it.
3. **`autoDelete`.** Google says that new disks are deleted with their VM; P-0.13 checks it.
4. **A limit on log volume.** `max_log_bytes` needs the log wrapper in the task.

**For the orchestrator**
1. **A gap in my T0-11C, already merged:** `reserve` asks for an approval record only above the cost threshold. A cheaper job with `approval: human`, which every job on partner data has, gets a reservation without one.
   Confirmed by running it. This module refuses to render it, so it can't start, but the money is held until recovery. `reserve` should refuse it. `reservations.py` isn't in this task's files.
2. **The reservation holds no runner account and no hash of the definition.** A-067 wants the account leased in the same transaction. A changed image or argument with the same W isn't noticed here; a hash would show it. Both are for T0-11.
3. **No network exists in `infra/projects/`.** The jobs need a subnetwork in `us-central1` with Private Google Access on, and nothing there creates or checks one.
4. **The definition's command starts directly.** The deadline guard only works if that command is our task program. T0-13 has to make sure of it.
5. **The VM's own system isn't pinned.** `batch-cos` is the newest image of its family, and Google supports each for 60 days at least. The container is pinned. Each manifest records the CPU model, not the VM image.

**To confirm in the first real job:** that the container's user (10001) can write to the new disk; that the same labels on the job and on its resources are accepted; that the log entries carry them.

**Tests:** `tests/coordinator/test_render.py`: 83 passed.
- One whole request, written by hand.
- 300 random definitions: machines and disks are priced again from the request alone, with the test's own arithmetic, and equal W's terms exactly. The request holds no field outside a fixed list.
- 22 of Batch's own fields, each at the top of a definition and in six of its parts: refused.
- A reservation made by `reservations.py` is rendered and submitted on the stand-in.
- All suites on the PC (`tests`, `proofs`, `infra`): 2,397 passed. The coordinator's 294 also pass on Linux with Python 3.14.

**Rule 7:** 49 breaks are in the test file, and each is noticed. Then 117 mechanical changes (conditions, numbers, and each field left out): 115 noticed. The other two changed no behaviour: `frozen` on `Place`, and an
option of `json.dumps` that wasn't needed and is gone.

**Files:** `services/coordinator/render.py`, `tests/coordinator/test_render.py`, this log. **Plan references:** section 2c; A-060, A-062, A-067, A-068; P-0.13 d.

### T0-11E, review of 27 Dec 2026, 00:01 EST: both findings fixed
1. **Retries: Google's pages disagree, and the comment now says so.** <https://docs.cloud.google.com/batch/docs/automate-task-retries> (read 27 Dec 2026) says that with `RETRY_TASK` "any unspecified exit
   codes are not retried", and so does the reference under `Action`. Under `lifecyclePolicies[]` the same reference says that the default policy then applies, which retries every failure. The request is unchanged.
   **To confirm in the first real job, in addition:** a task that ends with exit code 1 runs only once. If it is retried, the plan's rule against retrying a failed test is broken, and T0-11 can't rely on Batch for it.
2. **`reserve` now refuses a definition that asks for a person's approval and has no complete record, whatever it costs,** and writes nothing. Only `approval: none` says that nobody is needed; a missing or
   unknown value is refused too. Point 1 under "For the orchestrator" above is settled by this.

**Tests:** the coordinator's 297 pass on the PC and on Linux with Python 3.14; `tests/jobs` 548. **Rule 7:** 71 breaks for `reservations.py` (3 for the new rule, in place of 1) and 49 for `render.py`, all noticed. The
mechanical changes again, on both modules: 193 of 193, and 115 of 116; the last is `frozen` on `Place`, which changes no behaviour.
3. **Third finding, from the statistician's run (`3082034`): fixed.** A test now has reservations at +05:30 and -05:00; the task's deadline must be the same moment in UTC. Its break, leaving out the conversion, is
   noticed. The code is unchanged. The coordinator's tests: 299 passed on the PC and on Linux; 50 breaks for `render.py`.

## 2026-12-27 · T0-11G · The job runner's checks before anything is submitted (branch `agent/platform-t0-11g`)
**Files:** `scripts/cloud_batch_runner.py`, `tests/runner/test_cloud_batch_runner.py`. **No P-check is claimed:** GitHub's checks, the registry and the coordinator are stand-ins. Nothing was submitted, and nothing can be:
until T0-11 connects the adapters, the command refuses every job.

**What it refuses,** each with its reason, all reasons at once:
- **A dirty tree.** An untracked file counts, unless Git ignores it. The local settings that hide changes don't help: `status.showUntrackedFiles`, a submodule's `ignore`, a file monitor, `assume-unchanged` and `skip-worktree`.
  So a sparse checkout is refused too.
- **A commit that isn't pushed.** The remote is asked now (`git ls-remote` on the repository's address, not on `origin`). Only branches count, not tags or pull requests. A branch whose last commit isn't in this clone can't be
  searched: the reason then says to run `git fetch`. The runner itself fetches nothing and changes nothing; every case compares all files of `.git` before and after.
- **A commit without a green `strathe-t1`:** the check's name, app 10529, this commit, `completed` and `success`, for every run in a complete answer. The same rule as `scripts/merge.sh` (T0-08).
- **An image** whose `org.opencontainers.image.revision` isn't the full SHA.
- **A definition** that `validate.py` refuses. It is read from the commit, because the file on disk can differ from it in line ends.
- **A failed lookup,** whatever its error. The coordinator is called once, never again after a lost answer.

**A choice to confirm (reviewer): which commit.** A file can't hold the SHA of its own commit, so the committed definition leaves out `git_sha`, `image` and `labels.job_id`, and the runner fills them in, as the data-engineer's
log proposes. It also fills in `outputs.prefix` and `checkpoint.uri_prefix`, which `validate.py` ties to the job's ID. A file that sets one of the five is refused. So one commit counts everywhere, HEAD, as section 2c says.

**Domain:** Git 2.55 (Windows, Python 3.13) and 2.47.3 (Linux, Python 3.14). Whoever controls the computer can go around all of this; the coordinator repeats what it can, and the docstring says so.
**For T0-11, not checked here:** the label proves nothing if anybody else can push the image, and `validate.py` accepts any Artifact Registry address. The coordinator should accept images from our own repository only.
**Not tested:** `GIT_TERMINAL_PROMPT=0` (no password question) needs a remote that asks for one.

**Tests:** 112 passed on Windows and on Linux (in the image of T0-08, without a network). `tests/jobs` 548, `tests/ci` 125, `proofs` 231, `tests/coordinator/test_cost.py` 92 passed. `ruff` (E9, F) is clean.
**Rule 7:** 43 broken copies in `BREAKS`, each noticed by its named case. A second check changed every condition, filter and result by a script: 79 of 80 noticed; the last replaces `[]` by `[]`.
**Failures on the way:** a definition that is only a list got misleading reasons (fixed in the code). The first run on Linux used an image without Git: all tests ended in errors, so its "78 noticed" was worthless and I
repeated it. The first valid run missed 9 of 80; new tests cover them.

### T0-11G, after the statistician's run (`a9412b5`): two low findings fixed (27 Dec 2026)
1. **The docstring of `tree_errors` promised too much.** It said "every difference, whatever the local settings say", and so did my entry above in effect. It now names what can't hide a change and what still can: a clean filter,
   `core.worktree`, an unchanged size and date, a rename by case only with `core.ignorecase=true`, and a hidden file mode. The docstring of `pushed_errors` now names `.git/info/grafts` and `url.*.insteadOf`. Nothing depends on
   these: the job runs the image, and the coordinator asks GitHub itself.
2. **No test had a check that ended as `neutral`.** Now every conclusion and status on GitHub's page has a case and a break: 7 conclusions other than `success`, 5 statuses other than `completed`
   (<https://docs.github.com/en/rest/checks/runs>, read 27 Dec 2026).

**The code is unchanged:** without docstrings, the syntax tree is the same as at `dc3cea2` (compared by a script). **Tests:** `tests/runner` 135 passed on Windows and on Linux (12 new cases; 54 breaks, 11 more than before, all noticed).

## 2026-12-27 · T0-11M: the validator refuses definitions that can't run and manifests that contradict themselves (plan section 2c, P-0.4). Needs one change outside its files
**Domain:** a job definition or a manifest as a document. Whether the image, commit, inputs and records exist isn't checked here. The limits on requests, objects and bytes (finding 1) are T0-11K's, an approval that is missing (finding 6) is T0-11L's.
**Files:** `jobs/schema/validate.py`, `approved.json`, the two schemas (`job_seed` at most 2**64 - 1), `tests/jobs/`.

**Stopped here, for the orchestrator: six tests of `tests/coordinator/test_render.py` fail on this branch, and that file isn't mine.** (`test_threads_reach_the_task`, `test_a_broken_rule_is_noticed` 1, 3, 4, 46 and 47.)
- Three breaks (1, 3, 4) are of `render.py`'s own checks on the boot disk and the image's region. The validator refuses both before them now, so they can't be reached, and breaking them changes nothing.
- Three use the core type `Zen`, which is refused now (reason below).
- **Proposal, tried in a scratch copy (83 passed):** the two checks leave `render.py`; `Zen` becomes `Haswell`; the four breaks of the two checks become two that remove the call of the validator. The two tests stay as they are and still pass. That is 4 lines more and 10 fewer in the two files.
  Please add both files to T0-11M, or say that T0-11I takes them: I own it, and `render.py` is in its files. **T0-11M shouldn't be merged before one of the two.**

**The rules for definitions**
| Rule | Number and source |
|---|---|
| Fingerprint fields are fields of the definition; no output below `_attempt/`; no file that is also a folder, for outputs (ignoring case) and for an input folder | the task's code |
| At most 255 bytes for each part of a name, 1,024 for an object's whole name | Linux's NAME_MAX; [Google](https://docs.cloud.google.com/storage/docs/objects) |
| No input that holds the job's own results: below its prefix, or a folder above it | |
| New disk: at least 10 GiB, for each of the three types | [the table of zonal sizes](https://docs.cloud.google.com/compute/docs/disks/add-persistent-disk) |
| Boot disk: at least 30 GiB | Batch's, as in `render.py` |
| Image from `us-central1-docker.pkg.dev/strathe-ci/strathe/` only | a test compares it with `infra/projects/config.json` |
| Threads at most the vCPUs; the checkpoint interval below `timeout_per_task`; a rights record for every restricted input | the review log |
| `OPENBLAS_CORETYPE`: only `Haswell`, for all three machines | below |

**The core types, tried in our image** (`e3ccc83d`, OpenBLAS 0.3.33) on this PC's i9-9900K, which has no AVX-512: `Haswell` is used as asked. `Zen`, `SapphireRapids` and a made-up name are **ignored without a word**, and OpenBLAS chooses by itself. `SkylakeX` and `Cooperlake` crash with an illegal instruction.
So `Zen` fixes nothing in our image, and on Ice Lake OpenBLAS would choose by itself. Haswell needs AVX2, which Ice Lake and Milan have; I couldn't try it on either. `SkylakeX` may be added for `n2` when a real run there has shown it.

**The rules for manifests:** every output is a task's COMPLETE.json or a file of an attempt that is listed; an attempt that wasn't committed has only its two records; every attempt has its start.json; committed attempts have the same files, at least one. `started_at` is the earliest attempt's, and an attempt ID's time is its start.
No attempt ends after the job, and no approval comes after the start, with 60 s for the difference between two machines' clocks (a choice, named `CLOCKS`). The deadline isn't before the start. At least one Class A request for each output; one SHA-256 has one size and one MD5; W_wall at most W; no committed attempt with exit 43.
- **A record that no input names is refused only if every input has a record.** An own result without one may pass on the records of its inputs, and a test of T0-11A says so on purpose.
- **Not refused, because it can be true:** W below E, exit 45 or no known end for a committed attempt, a cancellation before the first attempt started.
- **`finalize()`:** all 100 tests of `tests/task` pass unchanged, so every manifest it writes there is still accepted.

**Tests** (PC, Windows, Python 3.13): `tests/jobs` 734 passed (548 before). 105 cases, each one change to an example that is accepted: 65 refusals, **none of which the old code gives**, and 40 that must stay accepted, most of them at the exact edge.
- 74 named breaks, each noticed by its case. A sweep over every new check, condition, part of a condition and edge: 115 changes, all noticed. Its first run found 12 that weren't: nine missing cases, now added, and two needless conditions, now gone.
- Half a character and the first and last year of the calendar don't stop the check with an error, and ten times the tasks take ten times the work. All three were wrong or untested in my first version.
- **Merged with `main` at `60446fe` (clean):** task 100, proofs 231, packaging 55, cloudbuild 92, delete_partner 231 passed. On the branch itself: jobs 734 passed; `tests/coordinator` 293 passed, **6 failed** as said above. `tests/runner` 135 passed.
- **Changed in `test_job_schema.py`:** the made-up manifest now has the files of its attempts and starts with the first of them, and the made-up disks have sizes that Google can make. No assertion was loosened.
**No P-check is claimed.** Independent run: the statistician.

## 2026-12-27 · T0-11M, second part: the review's finding (14:58), and `render.py`
**The finding was right.** An input with a rights record and no data use was accepted, and the manifest of that job would have been refused after the work was paid for. **Now an input has both, or neither, and neither only in `strathe-results`.** The rule for manifests hasn't changed.
**The test for the whole class:** for each of my cases whose definition is accepted, the manifest that `finalize()` would write from it is checked too. It takes over the inputs, records, uses, machine, threads, provisioning, seeds, commit, image and the output files' names. On `8c5782d` it names two cases: the one you found, and the same in the open bucket.
**Its limit:** the test builds that manifest itself, after `finalize.py`. If `finalize()` later copies another field, the test won't know.
**`render.py` and its test:** changed as proposed. The two checks that can't be reached are gone, and three breaks remove the call of the validator, one for each kind of refusal. All tests of `tests/coordinator` pass, so the six failures of the entry above are gone.
**Tests** (PC, Windows, Python 3.13, with `main` at `60446fe` merged in): jobs 745, coordinator 297, task 100, runner 135, proofs 231, packaging 55, cloudbuild 92, delete_partner 231 and watchdog 43 passed.
- 110 cases now: 69 refusals and 41 that must stay accepted. **One refusal is an old rule** (open data with neither record), kept as a case because the new code could have lost it. 78 named breaks, each noticed.
- The sweep over every changed check, condition and edge: 117 changes, all noticed.
- On `8c5782d`, four of the new cases and the class test fail.
**No P-check is claimed.**

## 2026-12-27 · T0-11I: reservations, runner accounts, the finalization's job, forgotten resources, and the watchdog (plan section 2c; A-067, A-068, A-101, A-102 b)
Branch `agent/platform-t0-11i`, on top of T0-11M (`ac16e18`), so **T0-11M merges first**. Files: `reservations.py`, `render.py`, `watchdog.py`, their three test files and `tests/watchdog/mutations.py`.
**Domain:** the decisions, with stand-ins for Firestore, Batch and Compute Engine. Nothing here shows how Google's services behave. **No P-check is claimed.**

**The reservation**
- **A job ID is used again only if its reservation was released and no create request was ever sent for it.** Before, a refusal by Batch or two absences were enough. The old test for that asserted a reuse after a refusal, which A-101 forbids, so it was rewritten.
- It holds the definition's SHA-256 (JSON in ASCII, sorted keys, no spaces), machine, disks, overhead, hard ceiling and runner account. `render.py` refuses another definition and another account.
- **Runner accounts are leased in the reservation's own transaction.** `Settings` lists them: this project's only, each once, and at least twice as many as job slots (plan section 2c).
  An account returns only when Batch says that the job has ended, a list of VMs and disks **asked for after that** shows none with its job_id, and the last token has expired. A released reservation whose create request may still arrive keeps its account until its deadline and the longest request have passed.
- `grant_token()` saves the token's end before the token is made: 15 minutes (A-067) and one request timeout. It refuses another account, a job that has ended, and anything from the deadline on.

**The finalization, `fin-<id>`**
- `follow()` records when the job ended and when its VMs and disks were gone. `start_finalization()` works only after that and before the same deadline, and can be repeated.
- The slot is free once the finalization has ended, or once none can start any more: the deadline and the longest request have passed and Batch shows no such job. One that still appears later is cancelled as unregistered.
- `reconcile()` needs to be told which record closes the job, `manifest.json` or `NO_MANIFEST.json`, and refuses the second while something may still run. **It doesn't look into the bucket;** that is T0-11H's.

**Forgotten resources** are recorded under Google's ID (a uint64 in digits, [Compute Engine](https://docs.cloud.google.com/compute/docs/reference/rest/v1/instances)). `reserve()` charges each hour once, from the resource's creation, and only if it accepts the job. Cents are rounded up on each resource's total, not at each charge.
One without a price stops every reservation until a person gives its price in `Settings.given_prices`. An unregistered job is another kind of incident and stops nothing.

**One failure doesn't stop the others:** any error with one reservation or one job is reported for that one, and the rest are still cancelled, recovered and followed. The sweep is different on purpose: if any leased reservation can't be read, it deletes nothing in that run.

**The watchdog**
- It works out costs from the reservation, so the `definition` adapter is gone, and with it the test that a definition was another job's. The first job and its finalization share one ceiling and one deadline.
- W pays for a job's VMs and disks until L_watch after its end, or after its deadline if that is earlier. Then they are swept, **whether or not the slot is free**. The order of the sweep and the settling therefore no longer matters, and the break that swapped them is gone.
- **The setting for a test (A-102 b)** names one job and one amount. It can only lower the ceiling. Outside `strathe-ci`, or if it is incomplete, it is reported and ignored, the rules go on, and there is no heartbeat.

**The four findings of 7d77f6c are fixed.** Replayed as four small tests: all four fail on `ac16e18` and pass here.
| Finding | Now |
|---|---|
| A cancellation that the watchdog didn't ask for | gets a record, so "slow cancellation" is raised |
| Two resources with one name | Google's ID in the alert's key and in the report |
| A disk of size 0 cost $0.00 | it has no price |
| A resource from the future | more than 5 minutes ahead is an error (5 minutes is our choice) |

**Tests** (PC, Windows, Python 3.13): coordinator 442 (297 before), watchdog 70 (43 before), jobs 745, runner 135, task 100, proofs 231, packaging 55, cloudbuild 92, delete_partner 231, registry 306, ci 125, archive_pull 216: all passed. `calibration/` isn't touched, so its tests weren't run.
- **Named breaks, each noticed by its test:** 161 of the reservations, 50 of `render.py`, 88 of the watchdog. `mutations.py` now first runs every test in a copy without a break and checks that each named test exists.
- **A sweep** over every new or changed condition, part of a condition, edge and bare call: 238 changes in `reservations.py` and 60 in `watchdog.py`. The first run found 16 that no test noticed. New tests cover eleven of them.
  Five remain, and none changes a result: two only save a needless write, one saves the same UID again, one compares two equal prices, one changes only the text of an error.
- **At random:** 400 runs of 100 actions on the reservations and 60 runs of 16 steps on the watchdog, with lost, late and refused requests, failed lookups and disks that stay. After every step the sum, the slots and the accounts are worked out again from the documents.
- The new test files can't run as a whole on the old code, because `Settings` has a new field: there, 344 of the coordinator's 436 tests at that time fail, which says little. The named breaks are the evidence for each rule.

**For others**
- **T0-11H:** the request for `fin-<id>`, the check that the record is in the bucket, calling `grant_token()` before a token is made, `all_gone()` before `NO_MANIFEST.json`.
- **The owner's scripts:** `infra/projects/` doesn't make the `sa-runner-NN` accounts yet. Each project needs at least twice its job slots.
- **T0-12's adapters:** `attempts` must also answer for a job that has ended; `Resource.id` is Google's `id`; a list that isn't complete must raise.
Independent run: the statistician.

## 2026-12-27 · T0-11I, second part: ready for the type check of T0-24
T0-24's check, run on `main` at `539f2d1` with T0-11M and T0-11I on top, named twelve new errors in this task's files. All are fixed with annotations, small rewrites in tests, and one early `return None` in `owner()`. No rule and no assertion changed.
Coordinator 442 and watchdog 70 passed. The errors in T0-11M's files are in T0-24's log entry.

## 2026-12-27 · T0-11I, third part: the two findings of the review (20:31), fixed
**Both were right.** Domain as above: the rules, against stand-ins. No P-check is claimed.
1. **Medium: closing a reservation beside a cancellation.** `reconcile()` reads the cancellations of the job and of its finalization in its own transaction. `named` is new: the UIDs whose cancellation the manifest names. With `manifest.json` and any other cancellation it refuses and asks for `NO_MANIFEST.json`.
   The watchdog reads the reservation in the transaction that writes a cancellation, and writes none for one that is closed. It cancels the job all the same and raises the alert "cancelled after its end". The same holds for a job that somebody else stops after the closing.
   **The two orders are tested:** each transaction is committed while the other one runs, and one of the two then gives way. In a store that doesn't notice conflicts both orders end wrong, so the races are real.
2. **Low: a cancellation that was over between two runs.** `follow()` writes the record in the transaction that saves the end, for both jobs, if there is none.

**Also changed:** a repeated `reconcile()` with the same cost but the other record is refused; before, it was accepted without a word.
**For T0-11H:** give `named` from the manifest that is in the bucket, never from memory.
**Tests** (PC, Windows, Python 3.13): coordinator 462, watchdog 79, jobs and task 845 passed. On `fb31e95`, seven of the new watchdog tests fail, and so does the random run, because the audit now also checks both rules after every step.
Named breaks, all noticed: 176 of the reservations, 50 of `render.py`, 88 of the watchdog. The sweep: 261 changes in `reservations.py` and 70 in `watchdog.py`. Eight weren't noticed at first; two needed a new test each, and the other six change no result (five as before, and one skips a job without a UID).

## 2026-12-27 · T0-11I, fourth part: the two low findings of the independent run (`41086fb`), fixed
**Both were right.** The domain is as above: the rules, against stand-ins. No P-check is claimed.
1. **Two watchdog runs at once.** `gone()` in `follow()` stops if the runner account is back already. **The test runs a whole second run before each transaction of the first one,** in turn, with one reservation or two about to change: both runs have no problem and give a heartbeat, and the stand-in's audit holds. The same for `follow()` alone.
2. **An unregistered job that is stopping already** gets no further request. Its answer is "stopping": the incident is recorded, and the alert comes at every run until the job has ended. `STOPPING` is in `reservations.py` now, beside `FINAL`, and the watchdog uses it from there.

**Tests** (PC, Windows, Python 3.13): coordinator and watchdog 552 passed, jobs and task 845. Six of the new test cases fail on `8059b68`, with the message that the run reported.
Named breaks, all noticed: 181 of the reservations, 50 of `render.py`, 88 of the watchdog. The sweep: 270 changes in `reservations.py` and 72 in `watchdog.py`; the six that aren't noticed are those that change no result, as before. The type check of T0-24 has no new error with this branch.
