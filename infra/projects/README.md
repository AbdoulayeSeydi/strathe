# Cloud projects (T0-07, plan §2c, Phase 0 step 6)

**The owner runs these, on the Mac, with their own Google Cloud login.** Agents don't have one.
`config.json` holds the settings, `apply.py` creates what is missing, and `check.py` (read-only)
compares the live settings with the config. Python 3.9+ and `gcloud` are enough; nothing to install.

| Project | Holds | vCPU quota | Alert budget |
|---|---|---|---|
| `strathe-ci` | `strathe-data-open`, `strathe-results`, the image registry `strathe` | 32 | $40 |
| `strathe-studies` | `strathe-data-partner`, `strathe-results-restricted`, `strathe-sealed`, `strathe-checkpoints` | 32 | $200 |
| `strathe-store` | The archive only (§2d); no compute. T0-01 creates `strathe-archive-open` and `strathe-archive-restricted` | none | $10 |

Compute region `us-central1`; archive region `us-east1`. `strathe-results` keeps objects for 90 days
(not locked). The alert budgets only send email. The $250 kill switch is separate and unchanged.

**The working buckets stay in the two compute projects (A-091).** The kill switch cuts off all three projects,
`strathe-store` included, so a file that is only in a working bucket isn't a safe copy (§2d).

## Run it
```
export STRATHE_BILLING_ACCOUNT=XXXXXX-XXXXXX-XXXXXX    # never commit it
python3 infra/projects/apply.py                        # shows the commands, changes nothing
python3 infra/projects/apply.py --apply                # runs them
python3 infra/projects/check.py                        # must end with "0 failed"
```
`check.py` exits 0 if everything passes, 1 if anything fails, and 2 if nothing fails but an archive
bucket doesn't exist yet. Until T0-01 creates them, both are listed as `NOT CHECKED`. That isn't a pass.

**Quotas come after billing.** `apply.py` can't lower a vCPU quota before it links billing, because
Compute Engine needs a project with billing. It lowers them straight afterwards, before it creates any
bucket or registry. If it stops in between, the project is linked with Google's default quota. It holds
nothing that runs, and the kill switch already covers it. Run `apply.py --apply` again.

Then ask the kill switch itself. This message changes nothing; it only makes the function report
which projects it can unlink. The three new projects must be listed as `true` in its log:
```
gcloud pubsub topics publish billing-budget-alerts --project=strathe-remediation-plan --message='{"selfTest": true}'
gcloud functions logs read billing-stop --region=us-central1 --project=strathe-remediation-plan --limit=20
```

## What the check allows
Anything not listed here fails, by name. A later task that adds an account or a bucket adds it to
`config.json` and to the check in the same pull request.
- **Project roles:** you (the account logged in to `gcloud`) as Owner, the kill switch, and the agents
  Google creates for the enabled services (`google_agents`, from Google's
  [service agents page](https://cloud.google.com/iam/docs/service-agents)).
- **Roles in `strathe-remediation-plan`,** where the kill switch lives: you as Owner, the kill switch's own role, and
  the 11 role holders in `other_roles` (a list of members for each role), which the owner read from the live policy on
  26 Dec 2026. The Google-made ones are on the service agents page above. **Editor is left out on purpose:** the default
  Compute Engine and App Engine accounts could use it to switch the kill switch off. So the check fails and names them
  until the owner removes that role.
- **Services:** those in the config, and the 23 that Google enables in every new project
  ([its list](https://cloud.google.com/service-usage/docs/enabled-service)). An API that Google switches on along
  with another one isn't on that list, so it fails by name until it is reviewed, then goes in
  `services_enabled_with` under the service that brings it. **Compute Engine** brings `backupdr`, `oslogin` and
  `servicenetworking` (T0-22): they pass only in a project with Compute Engine, never in `strathe-store`. **Cloud Build**
  brings `containerregistry`, `iamcredentials` and `pubsub`, and two more service agents (T0-28): only in `strathe-ci`.
- **Sources:** every entry in `google_agents` and `services_enabled_with` has a line in `sources` saying where it comes
  from, a Google page or a dated observation of the live projects. `config.json` is refused without one.
- **Google's own API service agent** (`{number}@cloudservices.gserviceaccount.com`) gets
  `roles/compute.instanceGroupManagerServiceAgent` with Compute Engine, and nothing broader: it is no longer allowed
  Editor, which the live projects showed it doesn't have (T0-22, 26 Dec 2026).
- **Bucket roles:** the defaults Cloud Storage gives the project's own Owners, Editors and Viewers, and in
  `strathe-results` the one role of `sa-build` below.
- **`sa-build` (T0-25)** is the account Cloud Build uses in `strathe-ci`. `apply.py` creates it and gives it exactly three
  roles: `roles/logging.logWriter` on the project, `roles/artifactregistry.writer` on the registry `strathe`, and
  `roles/storage.objectCreator` on `strathe-results`, only under `results/ci/`. That last role can create files but not
  read, replace or delete them. The check fails if one is missing, if there is any other role, member or condition, if
  the account has a key, or if anyone was given access to the account itself.
- **Conditions:** a role with a condition that isn't in `config.json` fails, whoever has it.
- **The older Cloud Build account** (`{number}@cloudbuild.gserviceaccount.com`): in some projects Google also gives it
  `roles/cloudbuild.builds.builder`, and it did in `strathe-ci` (26 Dec 2026). Triggers need this account to create a build, so `apply.py` gives it our own
  role `stratheBuildStarter`, which can only create builds, reads it back, and then removes Google's role (A-098). Don't do this by hand.
- **The kill switch's stop amounts:** above $0, at most $250 before credits and $0.01 after them (A-090).
  Its budgets must be in US dollars and count from the trial's first day, 25 Dec 2026 (`trial_start_date`,
  given by the owner on 26 Dec 2026).
- **The kill switch's settings (PR 128):** `GROSS_BUDGET_ID` and `NET_BUDGET_ID` are the live budgets' own IDs,
  `HOST_PROJECT` is `strathe-remediation-plan`, and the trigger retries failed runs. **Deploy PR 128 with these
  before `apply.py`:** without them `apply.py` refuses to start.
- **Archive buckets (§2d):** `us-east1`, the ARCHIVE class, no lifecycle rule, never locked. Open: 30 days of
  soft delete. Restricted: no soft delete, versioning, retention or holds. §2d doesn't say whether the open one
  has versioning or an unlocked retention period, so the check doesn't look at either.

## If something stops
`apply.py` stops at the first error, and running it again continues from there.
- **"The kill switch isn't as the plan describes it":** nothing was changed. Fix the kill switch first.
- **A project or bucket name is taken:** these names are shared by all of Google Cloud. Don't pick
  another one; the plan names them, so a new name needs a decision.
- **Billing can't be linked:** Google limits how many projects a billing account can have, and this adds
  three. The project stays unlinked and can't spend anything. Decide what to unlink; the Free Trial
  can't be relied on for an increase.
- **A quota still fails the check:** Google may take a while to put a lower quota in force. Run the
  check again later. If `apply.py` printed `NOTE`, lower it on the console's Quotas page.
- **"config.json is refused":** a value would switch a protection off. Nothing was run.
- **`only allowed roles` or `only known services` fails on something Google added:** don't remove it; send the
  line to the platform engineer.
- **`roles/cloudbuild.builds.builder` fails in `strathe-ci`:** Google switched the older account on. Run `apply.py --apply` again:
  it swaps the role (A-098). Create the trigger only once `check.py` passes, and never add Google's role to the config.
- **`roles/cloudbuild.builds.builder was not removed`:** our role couldn't be read back as it should be, so Google's stayed and
  triggers still work. The line says what is wrong. Send it to the platform engineer; don't edit the role by hand.
- **A role for `sa-build` is refused because the account doesn't exist:** it was made seconds ago. Run `apply.py --apply` again.
- **An API isn't enabled in `strathe-remediation-plan`:** the budget commands need
  `billingbudgets.googleapis.com` there. The error names the API.

`apply.py` never deletes, never locks a bucket, and never changes an existing budget, retention or
soft-delete setting. `check.py` reports those, and you decide.

## Tests
`cd infra/projects && python -m pytest -q`: offline, against a fake Google Cloud.
