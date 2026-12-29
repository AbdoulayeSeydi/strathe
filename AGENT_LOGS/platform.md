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
