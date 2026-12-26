# Cloud projects (T0-07, plan §2c, Phase 0 step 6)

**The owner runs these, on the Mac, with their own Google Cloud login.** Agents don't have one.
`config.json` holds the settings, `apply.py` creates what is missing, and `check.py` (read-only)
compares the live settings with the config. Python 3.9+ and `gcloud` are enough; nothing to install.

| Project | Holds | vCPU quota | Alert budget |
|---|---|---|---|
| `strathe-ci` | `strathe-data-open`, `strathe-results`, the image registry `strathe` | 32 | $40 |
| `strathe-studies` | `strathe-data-partner`, `strathe-results-restricted`, `strathe-sealed`, `strathe-checkpoints` | 32 | $200 |
| `strathe-store` | The archive only (§2d); no compute. T0-01 creates its buckets | none | $10 |

Compute region `us-central1`; archive region `us-east1`. `strathe-results` keeps objects for 90 days
(not locked). The alert budgets only send email. The $250 kill switch is separate and unchanged.

## Run it
```
export STRATHE_BILLING_ACCOUNT=XXXXXX-XXXXXX-XXXXXX    # never commit it
python3 infra/projects/apply.py                        # shows the commands, changes nothing
python3 infra/projects/apply.py --apply                # runs them
python3 infra/projects/check.py                        # must end with "0 failed"
```
Then ask the kill switch itself. This message changes nothing; it only makes the function report
which projects it can unlink. The three new projects must be listed as `true` in its log:
```
gcloud pubsub topics publish billing-budget-alerts --project=strathe-remediation-plan --message='{"selfTest": true}'
gcloud functions logs read billing-stop --region=us-central1 --project=strathe-remediation-plan --limit=20
```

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
- **An API isn't enabled in `strathe-remediation-plan`:** the budget commands need
  `billingbudgets.googleapis.com` there. The error names the API.

`apply.py` never deletes, never locks a bucket, and never changes an existing budget, retention or
soft-delete setting. `check.py` reports those, and you decide.

## Tests
`cd infra/projects && python -m pytest -q`: offline, against a fake Google Cloud.
