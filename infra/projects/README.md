# Cloud projects (T0-07, plan §2c, Phase 0 step 6)

**The owner runs these, on the Mac, with their own Google Cloud login.** Agents don't have one.
`config.json` holds the settings, `apply.py` creates what is missing, and `check.py` (read-only)
compares the live settings with the config. Python 3.9+ and `gcloud` are enough; nothing to install.

| Project | Holds | vCPU quota | Alert budget |
|---|---|---|---|
| `strathe-ci` | `strathe-data-open`, `strathe-results`, `strathe-checkpoints-ci`, the image registry `strathe` | 32 | $40 |
| `strathe-studies` | `strathe-data-partner`, `strathe-results-restricted`, `strathe-sealed`, `strathe-checkpoints` | 32 | $200 |
| `strathe-store` | The archive only (§2d); no compute: `strathe-archive-open` and `strathe-archive-restricted`, which `apply.py` makes empty (T0-45) and T0-01 fills | none | $10 |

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
`check.py` exits 0 if everything passes, 1 if anything fails, and 2 if nothing fails but something isn't there yet: an archive
bucket (`apply.py` creates them) or a coordinator's service. Each is listed as `NOT CHECKED`. That isn't a pass.

**After a coordinator is deployed, run `apply.py --apply` again.** Only then can it make the coordinator's timer, the timer's one right,
and the alert that the timer is silent. Before that it says `LATER`.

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
In the places that it reads (the table below), anything not listed here fails, by name. A later task that adds an account or a bucket adds it to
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
  brings `containerregistry`, `iamcredentials` and `pubsub`, and two more service agents (T0-28): in both compute projects,
  never in `strathe-store`. **Batch and Firestore** may bring others too. We don't know them, so the check will name them.
- **Sources:** every entry in `google_agents` and `services_enabled_with` has a line in `sources` saying where it comes
  from, a Google page or a dated observation of the live projects. `config.json` is refused without one.
- **Google's own API service agent** (`{number}@cloudservices.gserviceaccount.com`) gets
  `roles/compute.instanceGroupManagerServiceAgent` with Compute Engine, and nothing broader: it is no longer allowed
  Editor, which the live projects showed it doesn't have (T0-22, 26 Dec 2026).
- **Bucket roles:** the defaults Cloud Storage gives the project's own Owners, Editors and Viewers, and those of
  our own accounts below.
- **Our own accounts (T0-31):** exactly those below, each with exactly its roles. Any other account, role, member, condition
  or key fails in the places that the check reads, HMAC keys for Cloud Storage included. The same goes for keys and users of Google's default Compute Engine account.
  Of Google's own roles, `config.json` may give our accounts only those on a short list (`GOOGLE_ROLES` in `common.py`): `logging.logWriter`,
  `artifactregistry.writer` and `storage.objectCreator`, each in its one place. Any other is refused.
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
  has versioning or an unlocked retention period, so the check doesn't look at either. `apply.py` makes both buckets like this, with
  neither on the open one. It never changes one that exists: a bucket's region can't be changed later. If `check.py` fails for an
  archive bucket, don't upload anything. While it is empty, you can remove it with `gcloud storage buckets delete`, which refuses a
  bucket that isn't empty, and run `apply.py --apply` again.

## The working accounts, the jobs network and Firestore (T0-31, T0-32)
`check.py` ends with a `HOLDS` line for every role that anyone has on the projects, the working buckets, the registry and the
accounts themselves. Everything comes from the identity table in plan §2c. Each permission has its Google page in `sources`.

| Account | Project | May |
|---|---|---|
| `sa-ci-submit` | ci | read objects under `results/ci/` in `strathe-results`; read the registry `strathe` |
| `sa-studies-submit` | studies | nothing yet: calling the coordinator comes with its deployment |
| `sa-coordinator-ci` | ci | create and read jobs; read Batch's record of each task; act as its project's runners; read and write Firestore records; read the registry `strathe`; read Batch's two logs, through one view; make tokens for `sa-job-storage-ci`; in `strathe-results`, read `results/` and `ledger/actual/`, and create under `results/` (**not `results/ci/`**), `ledger/spend/` and `ledger/actual/` |
| `sa-coordinator-studies` | studies | the same, with `sa-job-storage-studies`; look up a build; read `job-inputs/` in `strathe-data-partner`; in `strathe-results-restricted`, read `results/` and create under it, but not under `results/ci/` |
| `sa-job-storage-ci` | ci | the source of the jobs' tokens (A-105): read `strathe-data-open`; read and create under `results/` in `strathe-results`, but not under `results/ci/`, and under `checkpoints/` in `strathe-checkpoints-ci` |
| `sa-job-storage-studies` | studies | the same, with `strathe-checkpoints` instead, and also `strathe-data-partner`, but **not the private lists in `job-inputs/`** (A-105), and `results/` in `strathe-results-restricted` |
| `sa-coordinator-timer` | both, one each | call the coordinator of its project at one address, `/finalize` |
| `sa-watchdog` | both, one each | list, read and cancel jobs; read and write Firestore records; list VMs, disks, snapshots and addresses; delete disks; write its heartbeat |
| `sa-runner-01` to `08` (ci), `01` to `04` (studies) | both | report its state to Batch; write log entries; read the registry `strathe`. **No storage right** |

- **Why 8 and 4 runners:** the plan asks for twice the jobs that may run at once, which are 4 and 2 (decision #17). A runner
  belongs to one job at a time, and stays taken until that job's VMs are gone. Change `max_concurrent_jobs`, not the accounts.
- **Our own roles** (`roles` in `config.json`) hold only what the table needs, because Google's allow more: its
  [Storage Object User](https://docs.cloud.google.com/storage/docs/access-control/iam-roles) can also delete objects, for example. `config.json` is refused if one of ours could
  delete or replace an object, change access or start a build, or if a grant names `strathe-sealed`. One role may make a token,
  `stratheTokenMaker`, with that one permission. Only a project's coordinator gets it, and only on that project's `sa-job-storage-*`.
- **`results/ci/` is closed to everyone but `sa-build`,** because `build.json` there decides whether an image may run. `config.json` is
  refused if another account could create there.
- **`job-inputs/` in `strathe-data-partner` is open to the coordinator alone.** Listing can't be limited to a folder this way, so
  `sa-job-storage-studies` could see the names there, but a job's own token can't.
- **Who makes a token is always logged.** Google logs each `GenerateAccessToken` by itself, and a project's audit settings
  [can't turn that off](https://docs.cloud.google.com/iam/docs/audit-logging/audit-logging-iamcreds) (read 30 Dec 2026). So `apply.py` sets nothing.
  Only an exclusion on the way into the log bucket `_Default` could lose these entries, so `check.py` fails if there is one, or if the
  bucket keeps its entries for less than 30 days. **It costs nothing:** each project has 50 GiB of logs free a month, and these are a few MB.
- **The log view `strathe-batch`** shows `batch_task_logs` and `batch_agent_logs` and nothing else. The coordinators have a right on this view alone.
- **The network `strathe-jobs`** has one subnet, in the compute region, with Private Google Access. Nothing can come in, because
  [a network without rules lets nothing in](https://docs.cloud.google.com/vpc/docs/firewalls). So the check refuses every
  firewall rule or policy, every external address (reserved, or a VM's own), and every router (which Cloud NAT would need).
  Google's `default` network has rules that let traffic in. No job uses it. `apply.py` never deletes, so removing it is up to you.
- **Firestore:** one database, `(default)`, in the compute region, protected against deletion, without point-in-time recovery.

**What IAM can't express, and what holds the limit instead**

| Limit in the plan | What IAM allows | What holds it |
|---|---|---|
| A coordinator reads only the logs of the job it finalizes | Reading Batch's logs of every job of its project | The coordinator's code (A-103 h) |
| List only under `results/` or `checkpoints/` | Listing the names in the whole bucket. Google's condition for it [breaks other storage calls](https://docs.cloud.google.com/iam/docs/conditions-attribute-reference) | The coordinator's code; a job's token has its own limit |
| The watchdog doesn't change the allowance; only the coordinator charges it | Writing every record in its project's Firestore | The allowance is in the coordinator's configuration; `reservations.py` |
| The watchdog deletes only unattached disks with a job label | Deleting any disk in the two compute projects | `services/watchdog/watchdog.py` |
| The watchdog cancels jobs, but doesn't delete them | Probably both: Google documents no permission for cancelling alone | The watchdog's code; the first real cancellation (P-0.10) has to confirm the permission |
| One runner per job; a runner gets only its own job's tokens | Acting as any runner of its project | The lease in `reservations.py`; the coordinator |
| The studies coordinator reads only what a job declares | Reading all of `strathe-data-partner` | The coordinator's checks of the job |

Never overwriting an object *is* held by IAM: that needs `storage.objects.delete`, and nobody here has it.

**Cost.** Nothing here runs, and none of it has a price of its own that we found. Use is priced on these pages:
[Firestore](https://cloud.google.com/firestore/pricing) (free each day: 50,000 reads, 20,000 writes, 1 GiB stored;
[the limits](https://docs.cloud.google.com/firestore/quotas)); [network](https://cloud.google.com/vpc/pricing) (we found no line that
says a network, a subnet or Private Google Access is free, nor a price for them);
[Batch](https://docs.cloud.google.com/batch/docs/get-started) (free itself; its VMs aren't);
[Cloud Build](https://cloud.google.com/build/pricing); [Monitoring](https://cloud.google.com/products/observability/pricing) (the
heartbeat and the count of the timer's calls are one custom metric each; the first 150 MiB a month are free).
What T0-32 adds, read on 30 Dec 2026: [the search for rights](https://cloud.google.com/asset-inventory/pricing) is free
("All use of Cloud Asset Inventory is free of charge"). [Alerts](https://cloud.google.com/products/observability/pricing) cost nothing before
1 September 2027 at the earliest, then $0.35 a month for each of the three, plus $0.50 per million points.
[A timer](https://cloud.google.com/scheduler/pricing) costs $0.10 a month after the first three of the billing account.

## The three alerts (T0-32)
Each sends an email to the login that ran `apply.py`. The address isn't in Git, and `apply.py` doesn't show it.

| Alert | It fires when | What it watches |
|---|---|---|
| `kill switch had no message for a day` | `billing-stop` has answered no message for 24 hours. Cloud Billing sends [several a day](https://docs.cloud.google.com/billing/docs/how-to/budgets-programmatic-notifications), also without any cost | Cloud Run's own count of answered requests |
| `coordinator's timer had no successful call for 15 minutes`, one in each compute project | `/finalize` hasn't answered the timer for 15 minutes. Calls by others don't count | our count `strathe-timer-calls` of Cloud Scheduler's log entries |

**No data counts as silence** (`EVALUATION_MISSING_DATA_ACTIVE`). By default Google wouldn't open an alert when the data just stop.
**Not proven yet:** no page shows how Cloud Scheduler logs a successful call, so the filter is what we expect. A wrong one would leave the alert
silent for good. So `check.py` also looks in the log, with the same filter, for one real call in the last 15 minutes, and for one real
message to the kill switch in the last day. If it finds none, it fails.

## What the check reads, and what it doesn't
**First each place by itself, then a search for everything else.** Google's search for policies (`gcloud asset search-all-iam-policies`) goes through
each of the four projects. A right on anything that isn't in the first table fails, by name, whoever has it. The search can be some hours
behind, so the first table's places are read directly and judged there. It doesn't know managed folders or keys, and those are read directly too.

A right can be given on many kinds of resource. Google lists them:
[resource types with policies](https://docs.cloud.google.com/iam/docs/resource-types-with-policies) (read 29 Dec 2026).
These are the kinds that belong to the services of our four projects. **The second table says what neither the readings nor the search show.**

| Read | What may be there |
|---|---|
| Projects | the roles above |
| Folders and organizations | none: no project may have a parent, because its roles would hold in the project too |
| The billing account | you as Billing Account Administrator, and `sa-billing-stop` with `roles/billing.viewer`, which it needs to list the projects |
| Service accounts, their keys and HMAC keys | the accounts in `config.json` and Google's default ones; no key; nobody acts as them, except the coordinators as their runners; nobody makes a token, except the coordinators for `sa-job-storage-*` |
| Buckets | Google's defaults and the roles in `config.json` |
| Managed folders | none, in any bucket: the rights on a folder add to the bucket's |
| Image registries | exactly `strathe` in `strathe-ci`, in all locations. In the kill switch's project any registry, but without rights of its own |
| Pub/Sub topics and subscriptions of the kill switch's project | only Cloud Billing publishes to `billing-budget-alerts` |
| Cloud Run in `strathe-ci` and `strathe-studies` | only `strathe-coordinator`, as its project's coordinator. Only the timer may call it, only at `/finalize`. **The tasks that let the submitters and the runners call it add them here** |
| Timers in the compute region | only `strathe-coordinator-timer`. T0-12 adds the watchdog's |
| The log sink and log bucket `_Default` of the two compute projects | nothing left out, kept for 30 days |
| Log views of the two compute projects, in every log bucket | only the coordinators, on `strathe-batch` |
| Anything else that Google's search knows | no right at all |
| The function `billing-stop` and its Cloud Run service | one service, and only `sa-billing-stop` may call it. It has `roles/run.invoker` on the whole project too. That does no harm, because there is only this one service, and the check fails on a second |

In the kill switch's project nothing else may run, because it could run as `sa-billing-stop`: only the services in `config.json`
(any other fails by name), no VM, no Cloud Run job, and one Cloud Run service. The four services that the kill switch needs must be on.

And the kill switch must be able to work at all: its project is linked to billing, `sa-billing-stop` may call the service, and a subscription
of `billing-budget-alerts` brings it every message: active, without a filter, a transform or an expiry, pushed to the function's own URL as
`sa-billing-stop`. The self-test message above shows the same thing for real.

It also wants exactly one active login in `gcloud`, and VMs that run only as `sa-runner-NN` of their own project.

| Not read | Why, and what would show it |
|---|---|
| Kinds of resource that Google's search doesn't know, and changes of the last hours | the search has [a list of kinds](https://docs.cloud.google.com/asset-inventory/docs/supported-asset-types) |
| Timers in other regions | Google lists them region by region. One could call only what its account may call |
| SSH keys in the metadata of a project or a VM | not a policy, but a way into a VM. The jobs network lets nothing in |
| Whether an alert is muted for a while (a snooze) | only you could do that |
| Cloud Run worker pools and instances, and Cloud Build triggers, in the kill switch's project | they could run as an account there. Only someone with a role on the project could make one, and those roles are read |
| Cloud Run worker pools and instances, and Cloud Build triggers, in `strathe-ci` and `strathe-studies` | `nothing else runs on Cloud Run or a timer` covers only services, jobs and the timers of one region. A trigger for each project's builds is meant to be there (A-098). To run as an account, something needs the right to act as it, and those rights are read. To see them: `gcloud builds triggers list` and `gcloud beta run worker-pools list`, with `--project` |
| Workload and workforce identity pools | we use none. A role for someone from outside would show in the policies that are read |

**An answer that can't be read, is empty, or lacks a region is a FAIL,** never "nothing there".

## If something stops
`apply.py` stops at the first error, and running it again continues from there.
- **`stratheBuildStarter` can't be given in `strathe-studies`, because `{number}@cloudbuild.gserviceaccount.com` doesn't
  exist:** Google may not have made that account there yet. It is the last step, so everything else is done. Send the message to
  the statistician; don't add Google's role.
- **"The kill switch isn't as the plan describes it":** nothing was changed. Fix the kill switch first.
- **The kill switch has fired** (`check.py` says that projects are "not linked"): don't run `apply.py --apply` yet. The kill switch unlinked its
  own project last, so it is off, and anything you link now can spend without it. First find out why it fired. If you decide to go on, link
  `strathe-remediation-plan` first, send the self-test above, and only then run `apply.py`. It refuses to start before that (T0-32).
- **`Invalid choice: 'beta'`, or gcloud wants to install it:** the email channel has only a beta command. Run `gcloud components install beta`, then `apply.py --apply` again.
- **An alert is refused because Google can't find the metric `strathe-timer-calls`:** it was made seconds ago. Wait ten minutes and run `apply.py --apply` again.
- **`a message in the last day` fails:** the kill switch may be deaf. Send the self-test above. If the function doesn't log it, treat the switch as off.
- **`you can turn off: source.googleapis.com`:** this is the old API of Cloud Source Repositories, in the kill switch's project. Nothing of ours uses it,
  and none of Google's pages that we read says what brought it (30 Dec 2026). Run
  `gcloud services disable source.googleapis.com --project=strathe-remediation-plan`, **without `--force`**, then send the self-test above.
  If Google refuses because another service needs it, leave it on and send the message to the statistician: that is the source that is missing for `config.json`.
- **`no right anywhere else` fails:** the line names the resource. Something Google made, or the dataset of the billing export once it exists: send the line
  to the statistician. Anything else is a right that nobody planned.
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
  it swaps the role (A-098). The same goes for `strathe-studies`. Create the trigger only once `check.py` passes, and never add Google's role to the config.
- **`roles/cloudbuild.builds.builder was not removed`:** our role couldn't be read back as it should be, so Google's stayed and
  triggers still work. The line says what is wrong. Send it to the platform engineer; don't edit the role by hand.
- **A role is refused because an account doesn't exist:** it was made seconds ago. Run `apply.py --apply` again.
- **`strathe-remediation-plan` or `billing account` fails on something Google or you made:** don't remove it; send the line, without
  account addresses. The expected values come from Google's pages, because no agent can see the live project (T0-33).
- **An API isn't enabled in `strathe-remediation-plan`:** the budget commands need
  `billingbudgets.googleapis.com` there. The error names the API.

`apply.py` never deletes, never locks a bucket, and never changes an existing budget, retention or
soft-delete setting. `check.py` reports those, and you decide.

## Tests
`cd infra/projects && python -m pytest -q`: offline, against a fake Google Cloud.
